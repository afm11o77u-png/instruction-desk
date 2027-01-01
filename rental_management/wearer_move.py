"""異動一覧からの着用者異動。拠点・ラベル替え・履歴は既存の着用者異動を使う。"""
from __future__ import annotations

from datetime import datetime
import copy
import json
import sqlite3
import uuid

from rental_management import service as r


PLAN_TABLE = 'wearer_transfer_plans'
PROVISIONAL_TABLE = 'rental_provisional_places'
PROVISIONAL_MEMO = '仮登録'


def ensure_tables(path):
    """異動予定・仮登録の表と、異動記録の追加列を足す。"""
    with r.connection(path) as c:
        tables = {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'wearers' not in tables:
            return
        missing_transfer_cols = False
        if 'wearer_transfers' in tables:
            cols = {row[1] for row in c.execute('PRAGMA table_info(wearer_transfers)')}
            missing_transfer_cols = any(
                name not in cols
                for name in ('from_department', 'to_department', 'from_contract_ids', 'to_contract_ids')
            )
        need_plans = PLAN_TABLE not in tables
        need_provisional = PROVISIONAL_TABLE not in tables
        if not (missing_transfer_cols or need_plans or need_provisional):
            _create_tables(c)
            return
    r._backup_rental(path, 'rental-before-wearer-transfer-process')
    with r.connection(path) as c:
        _create_tables(c)
        c.commit()


def _create_tables(c):
    c.execute(
        'CREATE TABLE IF NOT EXISTS wearer_transfer_plans('
        'id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL,customer_id INTEGER NOT NULL,'
        'payload TEXT NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL)'
    )
    c.execute(
        'CREATE UNIQUE INDEX IF NOT EXISTS wearer_transfer_plans_user ON wearer_transfer_plans(user_id)'
    )
    c.execute(
        'CREATE TABLE IF NOT EXISTS rental_provisional_places('
        'customer_id INTEGER NOT NULL,kind TEXT NOT NULL,ref_id TEXT NOT NULL,'
        'name TEXT NOT NULL,created_at TEXT NOT NULL,'
        'PRIMARY KEY(customer_id,kind,ref_id))'
    )
    tables = {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'wearer_transfers' not in tables:
        return
    cols = {row[1] for row in c.execute('PRAGMA table_info(wearer_transfers)')}
    extras = {
        'from_department': "TEXT NOT NULL DEFAULT ''",
        'to_department': "TEXT NOT NULL DEFAULT ''",
        'from_contract_ids': "TEXT NOT NULL DEFAULT '[]'",
        'to_contract_ids': "TEXT NOT NULL DEFAULT '[]'",
    }
    for name, definition in extras.items():
        if name not in cols:
            c.execute('ALTER TABLE wearer_transfers ADD COLUMN '+name+' '+definition)


def _user_id(user):
    """ログイン中の利用者ID。dict でも sqlite3.Row でも読む。Row には .get がない。"""
    try:
        raw = user['id']
    except (KeyError, IndexError, TypeError, AttributeError):
        raise PermissionError('登録・貸与を行う権限がありません。')
    if raw is None:
        raise PermissionError('登録・貸与を行う権限がありません。')
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise PermissionError('登録・貸与を行う権限がありません。')


def _name_key(value):
    import unicodedata
    return ' '.join(unicodedata.normalize('NFKC', str(value or '')).lower().split())


def _provisional_rows(c, customer_id):
    _create_tables(c)
    return [dict(row) for row in c.execute(
        'SELECT kind,ref_id,name FROM rental_provisional_places WHERE customer_id=? ORDER BY kind,name,ref_id',
        (customer_id,),
    )]


def _mark_provisional(c, customer_id, kind, ref_id, name, now):
    c.execute(
        'INSERT OR REPLACE INTO rental_provisional_places(customer_id,kind,ref_id,name,created_at) VALUES(?,?,?,?,?)',
        (customer_id, kind, str(ref_id), name, now),
    )


def _plan_row(c, user_id):
    _create_tables(c)
    row = c.execute('SELECT * FROM wearer_transfer_plans WHERE user_id=?', (user_id,)).fetchone()
    return dict(row) if row else None


def _parse_plan_payload(raw):
    try:
        payload = json.loads(raw or '{}')
    except (TypeError, ValueError, json.JSONDecodeError):
        return dict(customer_id=None, rows=[])
    if not isinstance(payload, dict):
        return dict(customer_id=None, rows=[])
    rows = payload.get('rows') if isinstance(payload.get('rows'), list) else []
    return dict(customer_id=payload.get('customer_id'), rows=rows)


def wearer_transfer_plan_get(path, data, user):
    """ログイン中の利用者の異動予定だけを返す。"""
    if not r.can_open(user):
        raise PermissionError('レンタル管理を開く権限がありません。')
    uid = _user_id(user)
    with r.connection(path) as c:
        row = _plan_row(c, uid)
    if not row:
        return dict(ok=True, plan=None)
    payload = _parse_plan_payload(row.get('payload'))
    cid = payload.get('customer_id') or row.get('customer_id')
    try:
        r.scope(data, cid)
    except (PermissionError, ValueError):
        return dict(ok=True, plan=None)
    return dict(
        ok=True,
        plan=dict(
            id=row['id'],
            customer_id=int(cid),
            rows=payload.get('rows') or [],
            updated_at=row.get('updated_at') or '',
        ),
    )


def wearer_transfer_plan_save(path, data, user, body):
    """入力中の異動を利用者IDごとに保存する。取り消しは action=cancel。"""
    if not r.can_write(user):
        raise PermissionError('登録・貸与を行う権限がありません。')
    if not isinstance(body, dict):
        raise ValueError('入力を確認してください。')
    uid = _user_id(user)
    action = body.get('action') or 'save'
    if action not in ('save', 'cancel'):
        raise ValueError('操作を確認してください。')
    now = datetime.now().isoformat(timespec='seconds')
    with r.connection(path) as c:
        c.execute('BEGIN IMMEDIATE')
        try:
            _create_tables(c)
            if action == 'cancel':
                c.execute('DELETE FROM wearer_transfer_plans WHERE user_id=?', (uid,))
                c.commit()
                return dict(ok=True, plan=None)
            cid = r.scope(data, body.get('customer_id'))
            rows = body.get('rows')
            if not isinstance(rows, list) or not rows:
                raise ValueError('異動の内容を入力してください。')
            if len(rows) > 50:
                raise ValueError('一度に保存できる異動は50件までです。')
            cleaned = [_clean_plan_row(item) for item in rows]
            payload = json.dumps(dict(customer_id=cid, rows=cleaned), ensure_ascii=False)
            existing = _plan_row(c, uid)
            if existing:
                c.execute(
                    'UPDATE wearer_transfer_plans SET customer_id=?,payload=?,updated_at=? WHERE user_id=?',
                    (cid, payload, now, uid),
                )
            else:
                c.execute(
                    'INSERT INTO wearer_transfer_plans(user_id,customer_id,payload,created_at,updated_at) VALUES(?,?,?,?,?)',
                    (uid, cid, payload, now, now),
                )
            c.commit()
        except Exception:
            c.rollback()
            raise
    return wearer_transfer_plan_get(path, data, user)


def _clean_plan_row(item):
    if not isinstance(item, dict):
        raise ValueError('異動の内容を確認してください。')
    wearer_id = item.get('wearer_id')
    try:
        wearer_id = int(wearer_id) if wearer_id not in (None, '') else None
    except (TypeError, ValueError):
        wearer_id = None
    contract_ids = []
    for raw in item.get('contract_ids') or []:
        try:
            contract_ids.append(int(raw))
        except (TypeError, ValueError):
            continue
    return dict(
        wearer_id=wearer_id,
        wearer_name=str(item.get('wearer_name') or ''),
        to_site_id=str(item.get('to_site_id') or ''),
        to_site_name=str(item.get('to_site_name') or ''),
        site_provisional=bool(item.get('site_provisional')),
        to_department=str(item.get('to_department') or ''),
        to_department_id=str(item.get('to_department_id') or ''),
        department_provisional=bool(item.get('department_provisional')),
        contract_mode=str(item.get('contract_mode') or ''),
        contract_ids=contract_ids,
        contract_names=str(item.get('contract_names') or ''),
    )


def _query_customer_id(value):
    """GETクエリの顧客ID。ASCII数字のみ・長さ10以下なら整数にする。"""
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) <= 10:
        return int(value)
    return value


def _wearer_contracts_payloads(c, wearer_ids):
    """着用者ごとの契約。1人ずつ問い合わせず、一覧と同じ内容をまとめて返す。"""
    ids = [int(x) for x in wearer_ids or []]
    result = {wid: [] for wid in ids}
    if not ids:
        return result
    rows = []
    for i in range(0, len(ids), 400):
        chunk = ids[i:i + 400]
        placeholders = ','.join('?' for _ in chunk)
        rows.extend(dict(row) for row in c.execute(
            'SELECT w.wearer_id,k.id,k.name,k.service_type,k.barcode_color,k.name_color,k.default_ownership '
            'FROM wearer_contracts w JOIN contracts k ON k.id=w.contract_id '
            'WHERE w.wearer_id IN (' + placeholders + ') ORDER BY k.id',
            chunk,
        ))
    rows.sort(key=lambda row: int(row['id']))
    contract_ids = sorted({int(row['id']) for row in rows})
    lines_by = {cid: [] for cid in contract_ids}
    if contract_ids:
        for i in range(0, len(contract_ids), 400):
            chunk = contract_ids[i:i + 400]
            contract_ph = ','.join('?' for _ in chunk)
            for row in c.execute(
                'SELECT contract_id, customer_product_id FROM contract_lines WHERE contract_id IN (' + contract_ph + ') ORDER BY id',
                chunk,
            ):
                lines_by.setdefault(int(row['contract_id']), []).append(row['customer_product_id'])
    for row in rows:
        payload = dict(
            id=row['id'],
            name=row['name'],
            service_type=row['service_type'],
            barcode_color=row['barcode_color'],
            name_color=row['name_color'],
            default_ownership=row['default_ownership'],
            customer_product_ids=list(lines_by.get(int(row['id']), [])),
        )
        result.setdefault(int(row['wearer_id']), []).append(payload)
    return result


def wearer_transfer_process_state(path, data, user, params, desk=None):
    """異動処理ブロック用。選択中顧客の着用者・拠点・部署・契約と、自分の異動予定。"""
    if not r.can_open(user):
        raise PermissionError('レンタル管理を開く権限がありません。')
    r.apply_due_wearer_leaves(path)
    r.apply_due_transfers(path)
    cid = r.scope(data, _query_customer_id((params or {}).get('customer_id')))
    sites = [
        dict(
            id=str(site.get('id')),
            name=site.get('name') or '',
            provisional=False,
        )
        for site in (data.get('sites') or [])
        if site.get('customer_id') == cid
    ]
    departments = _department_choices(data, cid, desk)
    contracts = []
    wearers = []
    with r.connection(path) as c:
        provisional = {(row['kind'], row['ref_id']): row for row in _provisional_rows(c, cid)}
        for site in sites:
            if ('site', site['id']) in provisional:
                site['provisional'] = True
                site['name'] = site['name'] + '（仮）'
        for dep in departments:
            if ('department', dep['id']) in provisional or ('department', dep['name']) in provisional:
                dep['provisional'] = True
                if not str(dep['name']).endswith('（仮）'):
                    dep['name'] = dep['name'] + '（仮）'
        wearer_rows = [dict(row) for row in c.execute(
            'SELECT id,name,employee_code,site_id,department,status,version FROM wearers '
            'WHERE customer_id=? AND status!=? ORDER BY name,id',
            (cid, '退職'),
        )]
        contracts_by = _wearer_contracts_payloads(c, [int(row['id']) for row in wearer_rows])
        site_names = {}
        for site in data.get('sites') or []:
            key = r._site_key(site.get('id'))
            if key and key not in site_names:
                site_names[key] = str(site.get('name') or '')
        for row in wearer_rows:
            wearer = dict(row)
            wearer['site_id'] = str(wearer.get('site_id') or '')
            site_key = r._site_key(wearer.get('site_id'))
            wearer['site_name'] = site_names.get(site_key, '') if site_key else ''
            wearer['department'] = str(wearer.get('department') or '')
            wearer['contracts'] = contracts_by.get(int(wearer['id']), [])
            wearer['contract_ids'] = [item['id'] for item in wearer['contracts']]
            wearers.append(wearer)
        for row in c.execute(
            'SELECT id,name,service_type,active FROM contracts WHERE customer_id=? AND active=1 ORDER BY id',
            (cid,),
        ):
            contracts.append(dict(row))
        plan = None
        if r.can_write(user):
            saved = _plan_row(c, _user_id(user))
            if saved:
                payload = _parse_plan_payload(saved.get('payload'))
                plan_cid = payload.get('customer_id') or saved.get('customer_id')
                if int(plan_cid or 0) == cid:
                    plan = dict(
                        id=saved['id'],
                        customer_id=cid,
                        rows=payload.get('rows') or [],
                        updated_at=saved.get('updated_at') or '',
                    )
    return dict(
        ok=True,
        customer_id=cid,
        wearers=wearers,
        sites=sites,
        departments=departments,
        contracts=contracts,
        plan=plan,
        can_write=bool(r.can_write(user)),
    )


def _department_choices(data, cid, desk):
    names = []
    seen = set()
    orders = ((data.get('department_orders') or {}).get(cid) or {}).get('all') or []
    for name in orders:
        label = str(name or '').strip()
        key = _name_key(label)
        if not label or key in seen:
            continue
        seen.add(key)
        names.append(dict(id=label, name=label, provisional=False))
    if desk is not None:
        for dep in _library_departments(desk, cid):
            label = str(dep.get('name') or '').strip()
            key = _name_key(label)
            if not label or key in seen:
                continue
            seen.add(key)
            names.append(dict(id=str(dep.get('id') or label), name=label, provisional=False))
    return names


def _library_departments(desk, cid):
    import web_requests
    import web_request_department_registry as registry
    try:
        base = web_requests.read_config(desk, cid)
        return list((registry.library(desk, base).get('draft') or {}).get('departments') or [])
    except Exception:
        return []


def _company_node(org, cid):
    roots = [n for n in org.get('nodes') or [] if n.get('kind') == 'company' and n.get('customer_id') == cid]
    if len(roots) != 1:
        raise ValueError('会社の組織が見つかりません。顧客・契約管理で会社を登録してください。')
    return roots[0]


def _find_site(org, cid, site_id=None, site_name=None):
    if site_id:
        found = next(
            (n for n in org.get('nodes') or []
             if n.get('kind') == 'site' and n.get('customer_id') == cid and str(n.get('id')) == str(site_id)),
            None,
        )
        if found:
            return found
    key = _name_key(site_name)
    if not key:
        return None
    matches = [
        n for n in org.get('nodes') or []
        if n.get('kind') == 'site' and n.get('customer_id') == cid and _name_key(n.get('name')) == key
    ]
    return matches[0] if len(matches) == 1 else None


def _desk_snapshot(desk, cid):
    import web_request_organizations as organizations
    org = organizations.read(desk)
    library = desk.execute(
        'SELECT version,config FROM web_request_department_library WHERE customer_id=?',
        (cid,),
    ).fetchone() if desk.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='web_request_department_library'"
    ).fetchone() else None
    targets = []
    if desk.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='web_request_department_targets'"
    ).fetchone():
        targets = [dict(row) for row in desk.execute(
            'SELECT node_id,customer_id,version,department_ids FROM web_request_department_targets WHERE customer_id=?',
            (cid,),
        )]
    return dict(
        org_version=org['version'],
        org_payload={k: copy.deepcopy(v) for k, v in org.items() if k != 'version'},
        library=dict(library) if library else None,
        targets=targets,
    )


def _restore_desk(desk, cid, snapshot):
    desk.execute('BEGIN IMMEDIATE')
    try:
        desk.execute(
            'UPDATE web_request_org_settings SET version=?,payload=? WHERE id=1',
            (snapshot['org_version'], json.dumps(snapshot['org_payload'], ensure_ascii=False)),
        )
        if snapshot['library'] is None:
            desk.execute('DELETE FROM web_request_department_library WHERE customer_id=?', (cid,))
        else:
            desk.execute(
                'INSERT INTO web_request_department_library(customer_id,version,config) VALUES(?,?,?) '
                'ON CONFLICT(customer_id) DO UPDATE SET version=excluded.version,config=excluded.config',
                (cid, snapshot['library']['version'], snapshot['library']['config']),
            )
        desk.execute('DELETE FROM web_request_department_targets WHERE customer_id=?', (cid,))
        for row in snapshot['targets']:
            desk.execute(
                'INSERT INTO web_request_department_targets(node_id,customer_id,version,department_ids) VALUES(?,?,?,?)',
                (row['node_id'], row['customer_id'], row['version'], row['department_ids']),
            )
        desk.commit()
    except Exception:
        desk.rollback()
        raise


def _write_org(desk, payload, customers, staff):
    import web_request_organizations as organizations
    old = organizations.read(desk)
    accounts = {row[0] for row in desk.execute('SELECT id FROM customer_accounts')}
    config = organizations.validate(payload, customers, staff, accounts)
    desk.execute(
        'UPDATE web_request_org_settings SET version=version+1,payload=? WHERE id=1',
        (json.dumps(config, ensure_ascii=False),),
    )


def _ensure_library(desk, cid):
    import web_requests
    import web_request_department_registry as registry
    import web_request_company_contracts as company
    base = web_requests.read_config(desk, cid)
    lib = registry.library(desk, base)
    cfg = copy.deepcopy(lib['draft'])
    if company.uses_company_contracts(cfg):
        company.expand_company_contracts(cfg)
    return base, lib, cfg


def _save_library(desk, cid, lib, cfg):
    import web_request_company_contracts as company
    stored = copy.deepcopy(cfg)
    if company.uses_company_contracts(stored):
        company.collapse_company_contracts(stored)
    desk.execute(
        'INSERT INTO web_request_department_library(customer_id,version,config) VALUES(?,?,?) '
        'ON CONFLICT(customer_id) DO UPDATE SET version=excluded.version,config=excluded.config',
        (cid, int(lib.get('version') or 0) + 1, json.dumps(stored, ensure_ascii=False)),
    )


def _assign_department_to_site(desk, cid, site_id, department_id):
    import web_requests
    import web_request_department_registry as registry
    import web_request_organizations as organizations
    base = web_requests.read_config(desk, cid)
    org = organizations.read(desk)
    node = next((n for n in org['nodes'] if n['id'] == site_id), None)
    if not node:
        raise ValueError('異動先の拠点を選択してください。')
    current = registry.selection(desk, base, org, node)
    ids = list(current.get('department_ids') or [])
    if department_id not in ids:
        ids.append(department_id)
        desk.execute(
            'INSERT INTO web_request_department_targets(node_id,customer_id,version,department_ids) VALUES(?,?,?,?) '
            'ON CONFLICT(node_id) DO UPDATE SET version=excluded.version,department_ids=excluded.department_ids',
            (site_id, cid, int(current.get('version') or 0) + 1, json.dumps(ids)),
        )


def _staff_ids(desk):
    try:
        return {row[0] for row in desk.execute('SELECT id FROM users')}
    except sqlite3.Error:
        return set()


def _customer_ids(data):
    return {x['id'] for x in (data.get('customers') or [])}


def _ensure_site(desk, data, cid, item, created, now_places):
    import web_request_organizations as organizations
    org = organizations.read(desk)
    site = _find_site(org, cid, item.get('to_site_id'), item.get('to_site_name'))
    if site:
        return site, False
    name = r.text(item.get('to_site_name') or '', '拠点名', 100, True)
    existing = _find_site(org, cid, None, name)
    if existing:
        return existing, False
    company = _company_node(org, cid)
    site_id = str(uuid.uuid4())
    payload = {k: copy.deepcopy(v) for k, v in org.items() if k != 'version'}
    payload.setdefault('nodes', [])
    payload['nodes'].append(dict(
        id=site_id, parent_id=company['id'], kind='site', name=name,
        customer_id=cid, site_type='事業所', memo=PROVISIONAL_MEMO,
    ))
    _write_org(desk, payload, _customer_ids(data), _staff_ids(desk))
    created.append(('site', site_id, name))
    now_places.append(('site', site_id, name))
    return dict(id=site_id, name=name, customer_id=cid, kind='site'), True


def _ensure_department(desk, data, cid, item, created, now_places):
    name = r.text(item.get('to_department') or item.get('to_department_name') or '', '部署', 80, True)
    _base, lib, cfg = _ensure_library(desk, cid)
    found = next((d for d in cfg.get('departments') or [] if _name_key(d.get('name')) == _name_key(name)), None)
    if found:
        return found, False
    dep_id = str(uuid.uuid4())
    row = dict(id=dep_id, name=name, contracts=[])
    if isinstance(cfg.get('company_contracts'), list):
        row['contract_ids'] = []
    cfg.setdefault('departments', []).append(row)
    _save_library(desk, cid, lib, cfg)
    created.append(('department', dep_id, name))
    now_places.append(('department', dep_id, name))
    return row, True


def _contract_source_key(source_ref):
    text = str(source_ref or '')
    parts = text.split(':')
    if len(parts) >= 3 and parts[1] == 'company':
        return parts[2]
    if text.startswith('scope:'):
        parts = text.split(':')
        return parts[-1] if parts else ''
    if len(parts) >= 3:
        return parts[-1]
    return ''


def _carry_contracts(desk, rental, cid, wearer_id, site_id, department_id):
    import web_request_company_contracts as company
    refs = []
    for contract_id in r.wearer_contract_ids(rental, wearer_id):
        row = rental.execute('SELECT source_ref FROM contracts WHERE id=?', (contract_id,)).fetchone()
        if row and row['source_ref']:
            refs.append(row['source_ref'])
    if not refs:
        return
    _base, lib, cfg = _ensure_library(desk, cid)
    changed = False
    for ref in refs:
        kid = _contract_source_key(ref)
        if not kid:
            continue
        if company.uses_company_contracts(cfg):
            if company.assign_contract_to_department(cfg, department_id, kid):
                changed = True
        else:
            dep = next((d for d in cfg.get('departments') or [] if d.get('id') == department_id), None)
            source_dep = None
            parts = str(ref).split(':')
            dep_key = parts[1] if len(parts) >= 3 and parts[0].isdigit() else ''
            if dep_key:
                source_dep = next((d for d in cfg.get('departments') or [] if d.get('id') == dep_key), None)
            if dep is not None and source_dep is not None:
                known = {str(k.get('id')) for k in dep.get('contracts') or [] if isinstance(k, dict)}
                for contract in source_dep.get('contracts') or []:
                    if isinstance(contract, dict) and str(contract.get('id')) == kid and kid not in known:
                        dep.setdefault('contracts', []).append(copy.deepcopy(contract))
                        changed = True
    if changed:
        _save_library(desk, cid, lib, cfg)
    _assign_department_to_site(desk, cid, site_id, department_id)


def _refresh_sites(data, desk, cid):
    import web_request_organizations as organizations
    sites = [n for n in organizations.read(desk)['nodes'] if n.get('kind') == 'site']
    others = [s for s in (data.get('sites') or []) if s.get('customer_id') != cid]
    data['sites'] = others + [n for n in sites if n.get('customer_id') == cid]


def _prepare_items(c, data, cid, items):
    prepared = []
    failures = []
    seen = set()
    for item in items:
        name = ''
        try:
            if not isinstance(item, dict):
                raise ValueError('異動の内容を確認してください。')
            wearer = r.existing(c, 'wearers', item.get('wearer_id'), data)
            name = wearer.get('name') or ''
            r.version(wearer, item)
            if wearer['customer_id'] != cid:
                raise ValueError('登録後の顧客は変更できません。')
            if wearer.get('status') == '退職':
                raise ValueError('すでに退職している着用者です。')
            if r._scheduled_transfer_row(c, wearer['id']):
                raise ValueError('すでに異動予定があります。先に取り消してください。')
            if wearer['id'] in seen:
                raise ValueError('同じ着用者が重複しています。')
            seen.add(wearer['id'])
            mode = item.get('contract_mode') or 'carry'
            if mode not in ('carry', 'select'):
                raise ValueError('契約の扱いを確認してください。')
            contract_ids = []
            if mode == 'select':
                raw_ids = item.get('contract_ids') or []
                if not isinstance(raw_ids, list) or not raw_ids:
                    raise ValueError('契約を選んでください。')
                contract_ids = list(dict.fromkeys(r.integer(k, '契約') for k in raw_ids))
                for contract_id in contract_ids:
                    contract = r.existing(c, 'contracts', contract_id, data)
                    if contract['customer_id'] != cid:
                        raise ValueError('同じ顧客の契約を選択してください。')
                    if not int(contract.get('active') or 0):
                        raise ValueError('停止中の契約は選べません。')
            prepared.append(dict(wearer=wearer, item=item, mode=mode, contract_ids=contract_ids))
        except (ValueError, PermissionError) as e:
            failures.append(dict(
                wearer_id=item.get('wearer_id') if isinstance(item, dict) else None,
                name=name or str((item or {}).get('wearer_id') if isinstance(item, dict) else ''),
                reason=str(e),
            ))
    return prepared, failures


def _record_transfer_details(c, transfer_id, from_department, to_department, from_contracts, to_contracts):
    cols = {row[1] for row in c.execute('PRAGMA table_info(wearer_transfers)')}
    if 'to_department' not in cols:
        return
    c.execute(
        'UPDATE wearer_transfers SET from_department=?,to_department=?,from_contract_ids=?,to_contract_ids=? WHERE id=?',
        (from_department or '', to_department or '', json.dumps(from_contracts), json.dumps(to_contracts), transfer_id),
    )


def wearer_transfer_process(path, data, user, body, desk=None):
    """異動一覧の異動処理。1件でも失敗したら全部戻す。"""
    if not r.can_write(user):
        raise PermissionError('登録・貸与を行う権限がありません。')
    if not isinstance(body, dict):
        raise ValueError('入力を確認してください。')
    if desk is None:
        raise ValueError('組織の情報を確認してください。')
    r.apply_due_wearer_leaves(path)
    r.apply_due_transfers(path)
    ensure_tables(path)
    items = body.get('items')
    if not isinstance(items, list) or not items:
        raise ValueError('対象の着用者を選んでください。')
    if len(items) > 50:
        raise ValueError('一度に異動できるのは50人までです。')
    cid = r.scope(data, body.get('customer_id'))
    with r.connection(path) as c:
        prepared, failures = _prepare_items(c, data, cid, items)
        if failures:
            raise r.WearerTransferBatchError(failures)
        if not prepared:
            raise ValueError('対象の着用者を選んでください。')
    snapshot = _desk_snapshot(desk, cid)
    created = []
    places = []
    try:
        desk.execute('BEGIN IMMEDIATE')
        try:
            resolved = []
            for row in prepared:
                item = row['item']
                site, _site_new = _ensure_site(desk, data, cid, item, created, places)
                dep, _dep_new = _ensure_department(desk, data, cid, item, created, places)
                _assign_department_to_site(desk, cid, site['id'], dep['id'])
                resolved.append(dict(row, site=site, department=dep))
            desk.commit()
        except Exception:
            desk.rollback()
            raise
        _refresh_sites(data, desk, cid)
        today = r._today_iso()
        r._backup_rental(path, 'rental-before-wearer-transfer')
        now = datetime.now().isoformat(timespec='seconds')
        results = []
        with r.connection(path) as c:
            c.execute('BEGIN IMMEDIATE')
            try:
                _create_tables(c)
                prepared, failures = _prepare_items(c, data, cid, items)
                if failures:
                    raise r.WearerTransferBatchError(failures)
                for row, resolved_row in zip(prepared, resolved):
                    wearer = row['wearer']
                    site = resolved_row['site']
                    dep = resolved_row['department']
                    to_site = r._customer_site_id(data, cid, site['id'])
                    to_department = dep.get('name') or ''
                    from_department = wearer.get('department') or ''
                    from_contracts = r.wearer_contract_ids(c, wearer['id'])
                    if r._site_key(wearer.get('site_id')) == to_site and _name_key(from_department) == _name_key(to_department):
                        raise ValueError('現在の所属拠点・部署以外を選んでください。')
                    if row['mode'] == 'carry':
                        _carry_contracts(desk, c, cid, wearer['id'], to_site, dep['id'])
                    written = r._write_wearer_transfer(c, user, now, today, wearer, today, to_site)
                    c.execute(
                        'UPDATE wearers SET department=?,version=version+1,updated_at=? WHERE id=?',
                        (to_department, now, wearer['id']),
                    )
                    if row['mode'] == 'select':
                        r.replace_wearer_contracts(c, wearer['id'], row['contract_ids'], now)
                    to_contracts = r.wearer_contract_ids(c, wearer['id'])
                    _record_transfer_details(
                        c, written['id'], from_department, to_department, from_contracts, to_contracts,
                    )
                    written['department'] = to_department
                    written['contract_ids'] = to_contracts
                    results.append(written)
                for kind, ref_id, name in places:
                    _mark_provisional(c, cid, kind, ref_id, name, now)
                c.execute('DELETE FROM wearer_transfer_plans WHERE user_id=?', (_user_id(user),))
                desk.commit()
                c.commit()
            except Exception:
                c.rollback()
                raise
        return dict(ok=True, count=len(results), results=results, created=created)
    except Exception:
        _restore_desk(desk, cid, snapshot)
        raise


def restore_transfer_details(c, wearer, transfer, now):
    """異動処理で記録した部署・契約があれば戻す。既存の異動は何もしない。"""
    to_department = str(transfer.get('to_department') or '')
    from_department = str(transfer.get('from_department') or '')
    if to_department:
        c.execute(
            'UPDATE wearers SET department=?,version=version+1,updated_at=? WHERE id=?',
            (from_department, now, wearer['id']),
        )
    raw_from = transfer.get('from_contract_ids')
    raw_to = transfer.get('to_contract_ids')
    if raw_from in (None, '', '[]') and raw_to in (None, '', '[]'):
        return
    if not to_department and raw_from in (None, '', '[]'):
        return
    try:
        from_ids = json.loads(raw_from or '[]')
    except (TypeError, ValueError, json.JSONDecodeError):
        return
    if not isinstance(from_ids, list):
        return
    ids = []
    for item in from_ids:
        try:
            ids.append(int(item))
        except (TypeError, ValueError):
            continue
    if ids or raw_to not in (None, '', '[]'):
        r.replace_wearer_contracts(c, wearer['id'], ids, now)
