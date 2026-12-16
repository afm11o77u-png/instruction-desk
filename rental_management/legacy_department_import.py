"""旧データから拠点ごとの部署枠だけを、会社の部署ライブラリへ追記マージする。

顧客マスタだけなら顧客名から部署名を分ける。契約マスタもあるときは部署名列を使う。
既存の部署・契約・拠点割り当ては消さず、未登録の部署と未割り当ての拠点だけを足す。
"""
from __future__ import annotations

import copy
import re
import sqlite3
import unicodedata
import uuid

import department_excel as excel
import department_excel_assignment as assignment
import web_request_department_registry as registry
import web_requests
from rental_management.legacy_import import (
    CONTRACT_SHEET,
    _compact_key,
    _resolved_customer_departments,
    _same_customer,
    cell_text,
    file_hash,
    is_deleted,
    parse_customer_master,
    read_table,
    remembered_map,
    resolve_assignments,
)

STATUS_NEW = '新規部署'
STATUS_ASSIGN = '既存部署を拠点へ割当'
STATUS_DONE = '割当済み'
CONTRACT_REQUIRED = ('顧客コード', '部署名')
CONTRACT_OPTIONAL = ('削除フラグ', '退社フラグ')
NAME_LIMIT = 80
DEPARTMENT_LIMIT = 100
EXCLUDED_LIMIT = 5000


def _present(value):
    return isinstance(value, str) and bool(value.strip())


def _item_key(customer_id, site_id, key):
    return '%s|%s|%s' % (customer_id, site_id, key)


def _excluded_set(body):
    """外す行。無指定は全件。文字列の配列以外、または上限超過は拒否する。"""
    if not isinstance(body, dict) or 'excluded' not in body:
        return set()
    raw = body.get('excluded')
    if not isinstance(raw, list) or any(not isinstance(item, str) for item in raw):
        raise ValueError('外す行の指定を確認してください。')
    if len(raw) > EXCLUDED_LIMIT:
        raise ValueError('外す行は5000件までです。')
    return set(raw)


def detect_source(body):
    """添付の有無で取り込み形式を決める。契約マスタだけでは拠点を特定できない。"""
    if not isinstance(body, dict):
        raise ValueError('取り込み内容を確認してください。')
    has_customer = _present(body.get('customer_file'))
    has_contract = _present(body.get('file'))
    if has_contract and not has_customer:
        raise ValueError('契約マスタだけでは拠点を特定できません。顧客マスタも選んでください。')
    if not has_customer:
        raise ValueError('顧客マスタ（Excel／CSV）を選んでください。')
    return 'column' if has_contract else 'customer_name'


def _site_map_of(body):
    if not isinstance(body, dict) or 'site_map' not in body or body.get('site_map') is None:
        return None
    site_map = body.get('site_map')
    if not isinstance(site_map, dict):
        raise ValueError('拠点の対応を確認してください。')
    return site_map


def _checked_name(value):
    text = excel.normalized(value)
    if text and len(text) > NAME_LIMIT:
        raise ValueError('部署名は80文字以内にしてください。')
    return text


# 1900〜2099年、区切り（. / - 年）、月1〜12。「年」のときだけ末尾の「月」を許す。
_YEAR_MONTH = re.compile(
    r'^(?:19|20)\d{2}(?:[./-](?P<num>\d{1,2})|年(?P<kanji>\d{1,2})月?)$'
)


def _is_year_month(text):
    """年月だけの文字列か。前後の空白を除き、全角数字・全角記号を半角にしてから判定する。"""
    folded = unicodedata.normalize('NFKC', str(text or '')).strip()
    match = _YEAR_MONTH.fullmatch(folded)
    if match is None:
        return False
    month = int(match.group('num') or match.group('kanji'))
    return 1 <= month <= 12


def _is_numeric_only(text):
    """数字と空白・記号だけの文字列か。前後の空白を除き、全角数字・全角記号を半角にしてから判定する。

    数字（0-9）を1文字以上含み、それ以外が数字・空白・記号
    （unicodedata.category が N* / P* / S* / Z*）だけのとき True。
    記号だけで数字が無いものは False。
    """
    folded = unicodedata.normalize('NFKC', str(text or '')).strip()
    for ch in folded:
        if not unicodedata.category(ch).startswith(('N', 'P', 'S', 'Z')):
            return False
    return any('0' <= ch <= '9' for ch in folded)


def _staff(desk):
    try:
        return [
            dict(id=row['id'], name=row['name'])
            for row in desk.execute(
                "SELECT id,name FROM users WHERE active=1 AND (role IN ('owner','sales') OR manage=1) ORDER BY name"
            )
        ]
    except sqlite3.Error:
        return []


def _validation_data(desk, data, org):
    payload = dict(data or {})
    payload['handles'] = list(payload.get('handles') or [])
    payload['products'] = list(payload.get('products') or [])
    if not isinstance(payload.get('staff'), list):
        payload['staff'] = _staff(desk)
    payload['allowedNodeIds'] = [
        node['id'] for node in (org.get('nodes') or [])
        if isinstance(node, dict) and node.get('id')
    ]
    return payload


def _customer_name(customers, customer_id):
    for customer in customers:
        if isinstance(customer, dict) and _same_customer(customer.get('id'), customer_id):
            return customer.get('name') or ''
    return ''


def _library_state(desk, org, customer_id):
    base = web_requests.read_config(desk, customer_id)
    lib = registry.library(desk, base)
    by_key = {}
    for dep in (lib.get('draft') or {}).get('departments') or []:
        if not isinstance(dep, dict):
            continue
        key = _compact_key(dep.get('name'))
        if key and key not in by_key:
            by_key[key] = dep
    selections = {}
    for node in org.get('nodes') or []:
        if not isinstance(node, dict) or node.get('kind') != 'site':
            continue
        if not _same_customer(node.get('customer_id'), customer_id):
            continue
        selections[node['id']] = registry.selection(desk, base, org, node)
    return base, lib, by_key, selections


def _versions_for(desk, org, customers):
    versions = {}
    for customer in customers:
        if not isinstance(customer, dict) or customer.get('id') is None:
            continue
        cid = customer['id']
        _base, lib, _by_key, selections = _library_state(desk, org, cid)
        versions[str(cid)] = dict(
            version=lib['version'],
            organization_version=org.get('version'),
            target_versions={node_id: sel['version'] for node_id, sel in selections.items()},
        )
    return versions


def _canon(raw, by_key, pending):
    text = _checked_name(raw)
    key = _compact_key(text)
    if not key:
        return '', ''
    existing = by_key.get(key)
    if existing is not None:
        return str(existing.get('name') or text).strip() or text, key
    if key in pending:
        return pending[key], key
    pending[key] = text
    return text, key


def _check_limits(lib, new_keys):
    current = len((lib.get('draft') or {}).get('departments') or [])
    if current + len(new_keys) > DEPARTMENT_LIMIT:
        raise ValueError('部署は1社あたり100件までです。')


def _dry_run_validate(desk, data, org, customer_id, lib, new_names):
    if not new_names:
        return
    cfg = copy.deepcopy(lib['draft'])
    known = {_compact_key(dep.get('name')) for dep in cfg.get('departments') or [] if isinstance(dep, dict)}
    for name in new_names:
        key = _compact_key(name)
        if not key or key in known:
            continue
        cfg.setdefault('departments', []).append(dict(id=str(uuid.uuid4()), name=name, contracts=[]))
        known.add(key)
    web_requests.validate_config(cfg, _validation_data(desk, data, org), customer_id)


def _collect(rental_path, data, body, org, source, master, table, site_map):
    customers = [c for c in (data.get('customers') or []) if isinstance(c, dict)]
    remembered = remembered_map(rental_path)
    skip = 0
    pending = []
    if source == 'customer_name':
        codes = list((master.get('by_code') or {}).keys())
        assignments, _sites = resolve_assignments(
            codes, master, org, customers, remembered, site_map=site_map,
            department_source='customer_name', data=data,
        )
        resolved = _resolved_customer_departments(codes, assignments, master, org, data)
        for code in codes:
            department = _checked_name(resolved.get(code) or '')
            if not department or _is_year_month(department) or _is_numeric_only(department):
                skip += 1
                continue
            pending.append((code, department, assignments.get(code) or {}))
    else:
        codes = []
        seen = set()
        raw_rows = []
        for _row_no, cells in table:
            if is_deleted(cells.get('削除フラグ')):
                continue
            code = cell_text(cells.get('顧客コード'))
            department = _checked_name(cells.get('部署名'))
            if not code or not department or _is_year_month(department) or _is_numeric_only(department):
                skip += 1
                continue
            raw_rows.append((code, department))
            if code not in seen:
                seen.add(code)
                codes.append(code)
        assignments, _sites = resolve_assignments(
            codes, master, org, customers, remembered, site_map=site_map,
            department_source='column', data=data,
        )
        for code, department in raw_rows:
            pending.append((code, department, assignments.get(code) or {}))
    return customers, skip, pending


def _build(desk, rental_path, data, body, org):
    source = detect_source(body)
    from rental_management.legacy_import import attach_department_libraries
    attach_department_libraries(data, desk)
    site_map = _site_map_of(body)
    customer_blob, master = parse_customer_master(body.get('customer_file'), body.get('customer_filename') or '')
    contract_blob = b''
    table = []
    if source == 'column':
        contract_blob, _sheet, table = read_table(
            body.get('file'), body.get('filename') or '',
            required=CONTRACT_REQUIRED, optional=CONTRACT_OPTIONAL,
            preferred_sheet=CONTRACT_SHEET, label='契約マスタ',
        )
    customers, skip, pending = _collect(
        rental_path, data, body, org, source, master, table, site_map,
    )
    states = {}
    pending_names = {}
    items = []
    unmapped = []
    site_map_out = {}
    seen_unmapped = set()
    seen_items = set()
    for code, department, assign in pending:
        customer_id = assign.get('customer_id')
        site_id = assign.get('site_id')
        if customer_id is None or not site_id:
            if code not in seen_unmapped:
                seen_unmapped.add(code)
                unmapped.append(dict(
                    old_code=code,
                    master_name=assign.get('master_name') or '',
                    department=department,
                    source=assign.get('source') or 'none',
                    similar=assign.get('similar') or [],
                ))
                site_map_out[code] = None
            continue
        if customer_id not in states:
            states[customer_id] = _library_state(desk, org, customer_id)
            pending_names[customer_id] = {}
        _base, _lib, by_key, selections = states[customer_id]
        name, key = _canon(department, by_key, pending_names[customer_id])
        if not key:
            continue
        token = (customer_id, site_id, key)
        if token in seen_items:
            site_map_out.setdefault(code, dict(customer_id=customer_id, site_id=site_id))
            continue
        seen_items.add(token)
        chosen = set((selections.get(site_id) or {}).get('department_ids') or [])
        existing = by_key.get(key)
        if existing is None:
            status = STATUS_NEW
        elif existing.get('id') in chosen:
            status = STATUS_DONE
        else:
            status = STATUS_ASSIGN
        items.append(dict(
            customer_id=customer_id,
            site_id=site_id,
            name=name,
            key=key,
            status=status,
            department_id=existing.get('id') if existing else '',
        ))
        site_map_out[code] = dict(customer_id=customer_id, site_id=site_id)

    new_names = {}
    for customer_id, state in states.items():
        _base, lib, _by_key, _selections = state
        names = []
        keys = set()
        for item in items:
            if item['customer_id'] != customer_id or item['status'] != STATUS_NEW or item['key'] in keys:
                continue
            keys.add(item['key'])
            names.append(item['name'])
        new_names[customer_id] = names
        _check_limits(lib, keys)
        _dry_run_validate(desk, data, org, customer_id, lib, names)

    nodes = {n.get('id'): n for n in (org.get('nodes') or []) if isinstance(n, dict)}
    grouped = {}
    for item in items:
        bucket = grouped.setdefault(item['site_id'], dict(
            customer_id=item['customer_id'],
            customer_name=_customer_name(customers, item['customer_id']),
            site_id=item['site_id'],
            site_name=(nodes.get(item['site_id']) or {}).get('name') or '',
            departments=[],
        ))
        bucket['departments'].append(dict(
            name=item['name'],
            status=item['status'],
            item_key=_item_key(item['customer_id'], item['site_id'], item['key']),
        ))
    site_departments = sorted(
        grouped.values(),
        key=lambda row: (row['customer_name'], row['site_name'], row['site_id']),
    )
    for row in site_departments:
        row['departments'].sort(key=lambda dep: dep['name'])
    unmapped.sort(key=lambda row: row['old_code'])
    added = sum(len(names) for names in new_names.values())
    assigned = sum(1 for item in items if item['status'] != STATUS_DONE)
    allowed_ids = {c['id'] for c in customers}
    return dict(
        department_source=source,
        site_departments=site_departments,
        unmapped=unmapped,
        counts=dict(skip_no_department=skip, added=added, assigned=assigned),
        customer_file_hash=file_hash(customer_blob),
        file_hash=file_hash(contract_blob) if source == 'column' else '',
        versions=_versions_for(desk, org, customers),
        site_map=site_map_out,
        customers=[
            dict(id=c['id'], name=c.get('name') or '', customerCode=c.get('customerCode') or '')
            for c in customers
        ],
        sites=[
            dict(
                id=n['id'], name=n.get('name') or '', customer_id=n.get('customer_id'),
                office_code=n.get('office_code') or '',
            )
            for n in (org.get('nodes') or [])
            if isinstance(n, dict) and n.get('kind') == 'site' and n.get('customer_id') in allowed_ids
        ],
        _items=items,
    )


def preview(desk, rental_path, data, body, *, org):
    plan = _build(desk, rental_path, data, body, org)
    plan.pop('_items', None)
    return plan


def _version_block(versions, customer_id):
    if not isinstance(versions, dict):
        return None
    block = versions.get(str(customer_id))
    if block is None:
        block = versions.get(customer_id)
    return block if isinstance(block, dict) else None


def _require_versions(desk, org, versions, customer_ids):
    for customer_id in customer_ids:
        block = _version_block(versions, customer_id)
        if block is None:
            raise ValueError('部署・組織が更新されています。もう一度プレビューしてください。')
        _base, lib, _by_key, selections = _library_state(desk, org, customer_id)
        if type(block.get('version')) is not int or block.get('version') != lib['version']:
            raise ValueError('部署・組織が更新されています。もう一度プレビューしてください。')
        if block.get('organization_version') != org.get('version'):
            raise ValueError('部署・組織が更新されています。もう一度プレビューしてください。')
        targets = block.get('target_versions')
        if not isinstance(targets, dict):
            raise ValueError('割り当てが更新されています。もう一度プレビューしてください。')
        for node_id, selection in selections.items():
            if targets.get(node_id) != selection['version']:
                raise ValueError('割り当てが更新されています。もう一度プレビューしてください。')
        yield customer_id, block


def apply(desk, rental_path, data, user, body, *, org):
    if not isinstance(body, dict) or body.get('confirm') is not True:
        raise ValueError('プレビューを確認してから取り込んでください。')
    excluded = _excluded_set(body)
    plan = _build(desk, rental_path, data, body, org)
    if not isinstance(body.get('customer_file_hash'), str) or body.get('customer_file_hash') != plan['customer_file_hash']:
        raise ValueError('顧客マスタがプレビュー時と違います。もう一度プレビューしてください。')
    if plan['department_source'] == 'column':
        if not isinstance(body.get('file_hash'), str) or body.get('file_hash') != plan['file_hash']:
            raise ValueError('契約マスタがプレビュー時と違います。もう一度プレビューしてください。')
    rows_by_customer = {}
    order = []
    seen = set()
    for item in plan.get('_items') or []:
        if item['status'] == STATUS_DONE:
            continue
        if _item_key(item['customer_id'], item['site_id'], item['key']) in excluded:
            continue
        token = (item['customer_id'], item['site_id'], item['key'])
        if token in seen:
            continue
        seen.add(token)
        if item['customer_id'] not in rows_by_customer:
            order.append(item['customer_id'])
        rows_by_customer.setdefault(item['customer_id'], []).append(dict(name=item['name'], node_id=item['site_id']))
    if not rows_by_customer:
        return dict(
            ok=True, added=0, assigned=0,
            counts=dict(plan['counts'], added=0, assigned=0),
            department_source=plan['department_source'],
        )
    blocks = dict(_require_versions(desk, org, body.get('versions'), order))
    validation = _validation_data(desk, data, org)
    added = 0
    assigned = 0
    for customer_id in order:
        block = blocks[customer_id]
        base = web_requests.read_config(desk, customer_id)
        result = assignment.apply(
            desk,
            dict(
                rows=rows_by_customer[customer_id],
                version=block['version'],
                organization_version=block['organization_version'],
                target_versions=block['target_versions'],
            ),
            validation,
            base,
            user,
            web_requests.validate_config,
            web_requests.text,
        )
        added += result.get('added') or 0
        assigned += result.get('assigned') or 0
    return dict(
        ok=True,
        added=added,
        assigned=assigned,
        counts=dict(plan['counts'], added=added, assigned=assigned),
        department_source=plan['department_source'],
        customer_file_hash=plan['customer_file_hash'],
        file_hash=plan['file_hash'],
    )
