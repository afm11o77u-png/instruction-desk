"""旧データから拠点ごとの部署枠だけを、会社の部署ライブラリへ追記マージする。

顧客名から部署が取れればそれを使い、取れなければ契約マスタの部署名列を使う。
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
    DEPARTMENT_FROM_NAME,
    _compact_key,
    _resolved_customer_departments,
    _same_customer,
    cell_text,
    department_name_changed,
    department_name_key,
    effective_department_name,
    file_hash,
    is_deleted,
    parse_customer_master,
    parse_department_names,
    read_table,
    remembered_department_names,
    remembered_map,
    resolve_assignments,
    resolve_department,
    save_department_name_map,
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
    """どのファイルが付いているかだけを確認する。部署の取り方は決めない。"""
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
    """数字と記号・空白だけか。前後の空白を除き、全角を半角にしてから判定する。数字が無ければ False。"""
    folded = unicodedata.normalize('NFKC', str(text or '')).strip()
    if not any('0' <= ch <= '9' for ch in folded):
        return False
    return all(unicodedata.category(ch)[0] in 'NPSZ' for ch in folded)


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


def classify_site_department(desk, org, customer_id, site_id, name, states, pending_names):
    """拠点の部署枠に対する正式表記と状態。空なら ('', '', '')。"""
    if customer_id not in states:
        states[customer_id] = _library_state(desk, org, customer_id)
        pending_names[customer_id] = {}
    _base, _lib, by_key, selections = states[customer_id]
    canon, key = _canon(name, by_key, pending_names[customer_id])
    if not key:
        return '', '', ''
    chosen = set((selections.get(site_id) or {}).get('department_ids') or [])
    existing = by_key.get(key)
    if existing is None:
        status = STATUS_NEW
    elif existing.get('id') in chosen:
        status = STATUS_DONE
    else:
        status = STATUS_ASSIGN
    return canon, key, status


def _reject_department_name(text):
    return _is_year_month(text) or _is_numeric_only(text)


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


def _collect(rental_path, data, body, org, master, table, site_map):
    """顧客マスタの全部署候補と、顧客マスタに無い契約マスタのコードを集める。

    顧客名から部署が取れればそのコードは1件。年月だけ・数字と記号だけは見つからなかったとみなし、列を見る。
    列も同じなら飛ばして skip_no_department に数える。戻り値の pending は (code, original, source, assign)。
    missing は部署が無かったコード。
    """
    customers = [c for c in (data.get('customers') or []) if isinstance(c, dict)]
    remembered = remembered_map(rental_path)
    master_codes = list((master.get('by_code') or {}).keys())
    rows_by_code = {}
    extra = []
    seen = set(master_codes)
    skip = 0
    if table is not None:
        for _row_no, cells in table:
            if is_deleted(cells.get('削除フラグ')):
                continue
            code = cell_text(cells.get('顧客コード'))
            if not code:
                skip += 1
                continue
            rows_by_code.setdefault(code, []).append(cells.get('部署名'))
            if code not in seen:
                seen.add(code)
                extra.append(code)
    codes = master_codes + extra
    assignments, _sites = resolve_assignments(
        codes, master, org, customers, remembered, site_map=site_map, data=data,
    )
    resolved = _resolved_customer_departments(codes, assignments, master, org, data)
    pending = []
    missing = []
    for code in codes:
        assign = assignments.get(code) or {}
        raw_name = _checked_name(resolved.get(code) or '')
        chosen, origin = resolve_department(
            raw_name, None, reject=_reject_department_name,
        )
        if chosen and origin == DEPARTMENT_FROM_NAME:
            pending.append((code, chosen, origin, assign))
            continue
        columns = rows_by_code.get(code)
        if not columns:
            skip += 1
            missing.append((code, assign))
            continue
        found = False
        for raw in columns:
            column = _checked_name(raw) if str(raw or '').strip() else ''
            column_chosen, column_origin = resolve_department(
                '', column, reject=_reject_department_name,
            )
            if not column_chosen:
                skip += 1
                continue
            found = True
            pending.append((code, column_chosen, column_origin, assign))
        if not found:
            missing.append((code, assign))
    return customers, skip, pending, missing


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
    customers, skip, pending, missing = _collect(
        rental_path, data, body, org, master, table if source == 'column' else None, site_map,
    )
    overrides = parse_department_names(body)
    name_memory = remembered_department_names(rental_path)
    states = {}
    pending_names = {}
    items = []
    cleared = []
    unmapped = []
    site_map_out = {}
    seen_unmapped = set()
    seen_items = set()
    name_edits = []

    def remember(site_id, original, old_code, shown):
        name_edits.append(dict(
            site_id=site_id, old_code=old_code, original=original, name=shown,
        ))

    for code, department, origin, assign in pending:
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
        shown = effective_department_name(site_id, department, '', overrides, name_memory)
        item_key = _item_key(customer_id, site_id, _compact_key(department))
        token = (customer_id, site_id, _compact_key(department))
        site_map_out.setdefault(code, dict(customer_id=customer_id, site_id=site_id))
        if not shown:
            if token not in seen_items:
                seen_items.add(token)
                cleared.append(dict(
                    customer_id=customer_id,
                    site_id=site_id,
                    name='',
                    original=department,
                    source=origin,
                    key='',
                    status='',
                    department_id='',
                    match=assign.get('source') or '',
                    item_key=item_key,
                    old_code='',
                    editable=True,
                ))
                remember(site_id, department, '', '')
            continue
        canon, key, status = classify_site_department(
            desk, org, customer_id, site_id, shown, states, pending_names,
        )
        if not key:
            continue
        changed = department_name_changed(department, canon)
        editable = not (status == STATUS_DONE and not changed)
        if token in seen_items:
            continue
        seen_items.add(token)
        items.append(dict(
            customer_id=customer_id,
            site_id=site_id,
            name=canon,
            original=department,
            source=origin,
            key=key,
            status=status,
            department_id='',
            match=assign.get('source') or '',
            item_key=item_key,
            old_code='',
            editable=editable,
        ))
        remember(site_id, department, '', canon)

    missing_departments = []
    seen_missing = set()
    for code, assign in missing:
        customer_id = assign.get('customer_id')
        site_id = assign.get('site_id')
        if customer_id is None or not site_id or code in seen_missing:
            continue
        seen_missing.add(code)
        shown = effective_department_name(site_id, '', code, overrides, name_memory)
        status = ''
        if shown:
            shown, _key, status = classify_site_department(
                desk, org, customer_id, site_id, shown, states, pending_names,
            )
        changed = department_name_changed('', shown)
        if not shown:
            status = ''
            editable = True
        elif status == STATUS_DONE and not changed:
            editable = False
        else:
            editable = True
        missing_departments.append(dict(
            old_code=code,
            master_name=assign.get('master_name') or '',
            customer_id=customer_id,
            customer_name=_customer_name(customers, customer_id),
            site_id=site_id,
            site_name='',
            original='',
            name=shown,
            status=status,
            editable=editable,
        ))
        remember(site_id, '', code, shown)
        site_map_out.setdefault(code, dict(customer_id=customer_id, site_id=site_id))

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
        for miss in missing_departments:
            key = _compact_key(miss.get('name'))
            if miss['customer_id'] != customer_id or miss['status'] != STATUS_NEW or not key or key in keys:
                continue
            keys.add(key)
            names.append(miss['name'])
        new_names[customer_id] = names
        _check_limits(lib, keys)
        _dry_run_validate(desk, data, org, customer_id, lib, names)

    nodes = {n.get('id'): n for n in (org.get('nodes') or []) if isinstance(n, dict)}
    grouped = {}
    for item in items + cleared:
        bucket = grouped.setdefault(item['site_id'], dict(
            customer_id=item['customer_id'],
            customer_name=_customer_name(customers, item['customer_id']),
            site_id=item['site_id'],
            site_name=(nodes.get(item['site_id']) or {}).get('name') or '',
            departments=[],
        ))
        bucket['departments'].append(dict(
            name=item['name'],
            original=item.get('original') or '',
            source=item.get('source') or '',
            status=item['status'],
            item_key=item.get('item_key') or _item_key(item['customer_id'], item['site_id'], item['key']),
            match=item.get('match') or '',
            editable=bool(item.get('editable')),
            old_code=item.get('old_code') or '',
        ))
    for miss in missing_departments:
        miss['site_name'] = (nodes.get(miss['site_id']) or {}).get('name') or ''
        miss['customer_name'] = miss.get('customer_name') or _customer_name(customers, miss['customer_id'])
    site_departments = sorted(
        grouped.values(),
        key=lambda row: (row['customer_name'], row['site_name'], row['site_id']),
    )
    for row in site_departments:
        row['departments'].sort(key=lambda dep: (dep.get('original') or dep.get('name') or ''))
    unmapped.sort(key=lambda row: row['old_code'])
    missing_departments.sort(key=lambda row: (row.get('customer_name') or '', row.get('site_name') or '', row['old_code']))
    added = sum(len(names) for names in new_names.values())
    assigned = sum(1 for item in items if item['status'] != STATUS_DONE)
    assigned += sum(1 for miss in missing_departments if miss['name'] and miss['status'] != STATUS_DONE)
    register = []
    for item in items:
        if not item['name'] or item['status'] == STATUS_DONE:
            continue
        register.append(dict(
            customer_id=item['customer_id'], site_id=item['site_id'], name=item['name'],
            item_key=item['item_key'],
        ))
    for miss in missing_departments:
        if not miss['name'] or miss['status'] == STATUS_DONE:
            continue
        register.append(dict(
            customer_id=miss['customer_id'], site_id=miss['site_id'], name=miss['name'],
            item_key='',
        ))
    allowed_ids = {c['id'] for c in customers}
    return dict(
        department_source=source,
        site_departments=site_departments,
        missing_departments=missing_departments,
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
        _register=register,
        _name_edits=name_edits,
    )


def preview(desk, rental_path, data, body, *, org):
    plan = _build(desk, rental_path, data, body, org)
    plan.pop('_items', None)
    plan.pop('_register', None)
    plan.pop('_name_edits', None)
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


def _save_name_edits(rental_path, edits):
    if not edits:
        return
    from rental_management import service as rental
    with rental.connection(rental_path) as c:
        save_department_name_map(c, edits)
        c.commit()


def prepare_department_registration(desk, data, org, versions, rows):
    """部署枠へ足す行を、書き込む前に検証する。rows は customer_id / site_id / name。"""
    if not rows:
        return None
    by_customer = {}
    order = []
    for row in rows:
        customer_id = row['customer_id']
        if customer_id not in by_customer:
            order.append(customer_id)
            by_customer[customer_id] = []
        by_customer[customer_id].append(dict(name=row['name'], node_id=row['site_id']))
    for customer_id in order:
        _base, lib, by_key, _selections = _library_state(desk, org, customer_id)
        names = []
        keys = set()
        pending = {}
        for row in by_customer[customer_id]:
            _canon_name, key = _canon(row['name'], by_key, pending)
            if not key or key in by_key or key in keys:
                continue
            keys.add(key)
            names.append(_canon_name)
        _check_limits(lib, keys)
        _dry_run_validate(desk, data, org, customer_id, lib, names)
    blocks = dict(_require_versions(desk, org, versions, order))
    return dict(order=order, rows=by_customer, blocks=blocks)


def write_department_registration(desk, data, org, user, prepared):
    """検証済みの部署を、ライブラリと拠点の部署枠へ足す。契約は作らない。"""
    validation = _validation_data(desk, data, org)
    added = 0
    assigned = 0
    for customer_id in prepared['order']:
        block = prepared['blocks'][customer_id]
        base = web_requests.read_config(desk, customer_id)
        result = assignment.apply(
            desk,
            dict(
                rows=prepared['rows'][customer_id],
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
    return added, assigned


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
    rows = []
    seen = set()
    for item in plan.get('_register') or []:
        if item.get('item_key') and item['item_key'] in excluded:
            continue
        token = (item['customer_id'], item['site_id'], _compact_key(item['name']))
        if token in seen:
            continue
        seen.add(token)
        rows.append(item)
    if not rows:
        _save_name_edits(rental_path, plan.get('_name_edits') or [])
        return dict(
            ok=True, added=0, assigned=0,
            counts=dict(plan['counts'], added=0, assigned=0),
            department_source=plan['department_source'],
        )
    prepared = prepare_department_registration(desk, data, org, body.get('versions'), rows)
    added, assigned = write_department_registration(desk, data, org, user, prepared)
    _save_name_edits(rental_path, plan.get('_name_edits') or [])
    return dict(
        ok=True,
        added=added,
        assigned=assigned,
        counts=dict(plan['counts'], added=added, assigned=assigned),
        department_source=plan['department_source'],
        customer_file_hash=plan['customer_file_hash'],
        file_hash=plan['file_hash'],
    )
