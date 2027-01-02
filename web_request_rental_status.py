"""WEB依頼の顧客向け貸与状況（閲覧専用）と、交換依頼了承時の未返却（交換）。

着用者一覧と同じ貸与中データを返す。単価・社内メモは含めない。
units.unreturned（退職者の返却待ち）とは別テーブルで持ち、貸与点数・料金計算は変えない。
"""
from contextlib import closing
from datetime import datetime
from pathlib import Path
import json
import sqlite3

import cleaning_sort
from rental_management import service as rental

HOLD_TABLE = 'web_exchange_holds'
STATUS_LOANED = '貸与中'
STATUS_CLEANING = 'クリーニング中'
STATUS_EXCHANGE = '未返却（交換）'
CLEANING_FLAGS = frozenset({
    '工場入荷', '染み抜き', '染み抜き完了', '修理中', '修理完了', '破損交換',
})
EXCHANGE_TYPES = frozenset({'サイズ交換', '破損交換'})
SECRET_KEYS = (
    'notes', 'unit_price', 'price', 'fee', 'rental_fee', 'cleaning_fee',
    'monthly_fee', 'internal_notes', 'size_notes',
)


def _text(value, limit=200):
    return value.strip()[:limit] if isinstance(value, str) else ''


def _int(value):
    try:
        if value in (None, ''):
            return None
        return int(value)
    except (TypeError, ValueError):
        return None


def _now():
    return datetime.now().isoformat(timespec='seconds')


def _actor_name(user):
    try:
        return _text(user['name'], 80) if user else ''
    except (KeyError, IndexError, TypeError):
        return ''


def _actor_id(user):
    try:
        return int(user['id']) if user and user.get('id') is not None else None
    except (TypeError, ValueError, KeyError):
        return None


def ensure_holds(path):
    """既存レンタルDBへ交換未返却テーブルを足す。追加のみ。"""
    if path in (None, ''):
        raise ValueError('貸与台帳を確認してください。')
    target = Path(path)
    rental.initialize(target)
    with closing(sqlite3.connect(target, timeout=15)) as c:
        _ensure_hold_table(c)
        c.commit()


def _hold_pk_columns(c):
    return [r[1] for r in c.execute('PRAGMA table_info(' + HOLD_TABLE + ')') if r[5]]


def _ensure_hold_table(c):
    tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    create_sql = '''CREATE TABLE IF NOT EXISTS web_exchange_holds(
          request_id TEXT NOT NULL,
          unit_id INTEGER NOT NULL,
          barcode TEXT NOT NULL,
          customer_id INTEGER NOT NULL,
          loan_id INTEGER,
          accepted_at TEXT NOT NULL,
          accepted_by TEXT NOT NULL DEFAULT '',
          accepted_by_id INTEGER,
          PRIMARY KEY(request_id, unit_id)
        )'''
    if HOLD_TABLE not in tables:
        c.execute(create_sql)
    elif _hold_pk_columns(c) == ['unit_id']:
        c.execute(create_sql.replace(HOLD_TABLE, 'web_exchange_holds_v2', 1))
        c.execute(
            'INSERT OR IGNORE INTO web_exchange_holds_v2'
            '(request_id,unit_id,barcode,customer_id,loan_id,accepted_at,accepted_by,accepted_by_id) '
            'SELECT request_id,unit_id,barcode,customer_id,loan_id,accepted_at,accepted_by,accepted_by_id '
            'FROM web_exchange_holds'
        )
        c.execute('DROP TABLE web_exchange_holds')
        c.execute('ALTER TABLE web_exchange_holds_v2 RENAME TO web_exchange_holds')
    c.execute('CREATE INDEX IF NOT EXISTS web_exchange_holds_request ON web_exchange_holds(request_id)')
    c.execute('CREATE INDEX IF NOT EXISTS web_exchange_holds_barcode ON web_exchange_holds(barcode)')
    c.execute('CREATE INDEX IF NOT EXISTS web_exchange_holds_unit ON web_exchange_holds(unit_id)')


def _holds_ready(c, schema=''):
    table = (schema + '.' + HOLD_TABLE) if schema else HOLD_TABLE
    try:
        c.execute('SELECT 1 FROM ' + table + ' LIMIT 1')
        return True
    except sqlite3.Error:
        return False


def _rel(schema, table):
    return (schema + '.' + table) if schema else table


def attach_rental(desk, rental_path):
    ensure_holds(rental_path)
    attached = {row[1] for row in desk.execute('PRAGMA database_list')}
    if 'rentaldb' not in attached:
        desk.execute('ATTACH DATABASE ? AS rentaldb', (str(Path(rental_path)),))
    return 'rentaldb'


def clear_hold_for_unit(c, unit_id, schema=''):
    if not unit_id or not _holds_ready(c, schema):
        return
    c.execute('DELETE FROM ' + _rel(schema, HOLD_TABLE) + ' WHERE unit_id=?', (int(unit_id),))


def clear_hold_for_barcode(c, barcode, schema=''):
    code = _text(barcode, 80)
    if not code or not _holds_ready(c, schema):
        return
    c.execute('DELETE FROM ' + _rel(schema, HOLD_TABLE) + ' WHERE barcode=?', (code,))


def hold_barcodes(c, schema=''):
    if not _holds_ready(c, schema):
        return set()
    return {str(r[0]) for r in c.execute('SELECT barcode FROM ' + _rel(schema, HOLD_TABLE))}


def has_hold(c, barcode=None, unit_id=None, schema=''):
    if not _holds_ready(c, schema):
        return False
    table = _rel(schema, HOLD_TABLE)
    if unit_id not in (None, ''):
        return bool(c.execute('SELECT 1 FROM ' + table + ' WHERE unit_id=?', (int(unit_id),)).fetchone())
    code = _text(barcode, 80)
    if not code:
        return False
    return bool(c.execute('SELECT 1 FROM ' + table + ' WHERE barcode=?', (code,)).fetchone())


def _preview_ids(params):
    account = _int((params or {}).get('account_id') or (params or {}).get('preview_account'))
    page = (params or {}).get('page_id') or (params or {}).get('preview_page')
    page = page if isinstance(page, str) and page.strip() else None
    customer = _int((params or {}).get('preview_customer'))
    return account, page, customer


def visible_scope(desk, stock, user, params=None, customer_account=None):
    import web_requests
    if customer_account is not None:
        state = web_requests.state(desk, stock, user, customer_account=customer_account)
    else:
        account, page, preview_customer = _preview_ids(params)
        state = web_requests.state(desk, stock, user, account, page, preview_customer)
    customers = {int(x['id']): x for x in state.get('customers') or []}
    nodes = {n['id']: n for n in (state.get('organizations') or {}).get('nodes') or []}
    allowed_nodes = set(state.get('allowedNodeIds') or [])
    sites = []
    for node_id in allowed_nodes:
        node = nodes.get(node_id)
        if not node:
            continue
        if node.get('kind') in ('site', 'company') and node.get('customer_id') in customers:
            sites.append(dict(
                id=node['id'],
                name=node.get('name') or '',
                kind=node.get('kind'),
                customer_id=int(node['customer_id']),
            ))
    sites.sort(key=lambda x: (x['customer_id'], 0 if x['kind'] == 'company' else 1, x['name'], x['id']))
    return dict(
        state=state,
        customers=customers,
        nodes=nodes,
        allowed_nodes=allowed_nodes,
        sites=sites,
        can_request=state.get('previewCanRequest', True) is not False,
    )


def _site_allowed(scope, customer_id, site_id):
    cid = int(customer_id)
    if cid not in scope['customers']:
        return False
    key = '' if site_id in (None, '') else str(site_id)
    if not key:
        return any(
            n.get('customer_id') == cid and n.get('kind') == 'company' and n['id'] in scope['allowed_nodes']
            for n in scope['nodes'].values()
        )
    return key in scope['allowed_nodes']


def _catalog_data(desk, stock, scope):
    import web_requests
    import product_display as customer_product_display
    import web_request_product_display as product_display
    data = web_requests.catalog(stock)
    allowed = set(scope['customers'])
    data['customers'] = [x for x in data['customers'] if x['id'] in allowed]
    with closing(sqlite3.connect(Path(stock).resolve().as_uri() + '?mode=ro', uri=True)) as s:
        s.row_factory = sqlite3.Row
        handles = [dict(r) for r in s.execute(
            'SELECT id,customer_id,product_id,embroidery FROM customer_products WHERE active=1'
        )]
    data['handles'] = [x for x in handles if x['customer_id'] in allowed]
    pids = {x['product_id'] for x in data['handles']}
    data['products'] = [x for x in data['products'] if x['id'] in pids]
    data['productDisplay'] = product_display.read_map(desk, [p['id'] for p in data['products']])
    data['customerProductDisplay'] = customer_product_display.read_map(desk, list(allowed))
    return data


def _open_rental(path):
    target = Path(path)
    if not target.exists():
        return None
    conn = sqlite3.connect(target.resolve().as_uri() + '?mode=ro', uri=True, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def _factory_flags(sort_path, rental_path, barcodes):
    if not barcodes:
        return {}
    try:
        return cleaning_sort.current_factory_flags_for_barcodes(sort_path, rental_path, barcodes) or {}
    except Exception:
        return {}


def _item_status(factory_flag, held):
    cleaning = factory_flag in CLEANING_FLAGS
    if held:
        status = STATUS_EXCHANGE
    elif cleaning:
        status = STATUS_CLEANING
    else:
        status = STATUS_LOANED
    return status, cleaning


def listing(desk, stock, rental_path, sort_path, user, params=None, customer_account=None):
    params = params or {}
    scope = visible_scope(desk, stock, user, params, customer_account=customer_account)
    customer_id = _int(params.get('customer_id'))
    if customer_id is None:
        if len(scope['customers']) == 1:
            customer_id = next(iter(scope['customers']))
        else:
            raise ValueError('顧客を選んでください。')
    if customer_id not in scope['customers']:
        raise PermissionError('この顧客の貸与状況は確認できません。')
    site_id = params.get('site_id')
    site_id = '' if site_id in (None, '') else str(site_id)
    customer_sites = [s for s in scope['sites'] if s['customer_id'] == customer_id and s['kind'] == 'site']
    if site_id and site_id not in scope['allowed_nodes']:
        raise PermissionError('この拠点の貸与状況は確認できません。')
    if site_id:
        node = scope['nodes'].get(site_id)
        if not node or int(node.get('customer_id') or 0) != customer_id:
            raise PermissionError('この拠点の貸与状況は確認できません。')
    data = _catalog_data(desk, stock, scope)
    ensure_holds(rental_path)
    conn = _open_rental(rental_path)
    wearers = []
    items_by = {}
    if conn is not None:
        try:
            holds = hold_barcodes(conn)
            rows = [dict(r) for r in conn.execute(
                'SELECT id,customer_id,name,department,site_id,status FROM wearers WHERE customer_id=? ORDER BY id',
                (customer_id,),
            )]
            visible = []
            for row in rows:
                if not _site_allowed(scope, customer_id, row.get('site_id')):
                    continue
                if site_id and str(row.get('site_id') or '') != site_id:
                    continue
                visible.append(row)
            ids = [r['id'] for r in visible]
            loans = []
            if ids:
                ph = ','.join('?' for _ in ids)
                loans = [dict(r) for r in conn.execute(
                    'SELECT l.id AS loan_id,l.wearer_id,l.issued_date,u.id AS unit_id,u.barcode,u.size,'
                    'u.customer_product_id,u.product_id,u.custom_item_key,u.custom_item_name,u.unreturned,u.deleted '
                    'FROM loans l JOIN units u ON u.id=l.unit_id '
                    'WHERE l.wearer_id IN (' + ph + ') AND l.returned_date IS NULL AND IFNULL(u.deleted,0)=0 '
                    'AND IFNULL(u.unreturned,0)=0',
                    ids,
                )]
            flags = _factory_flags(sort_path, rental_path, [x.get('barcode') for x in loans])
            for loan in loans:
                barcode = str(loan.get('barcode') or '')
                held = barcode in holds
                flag = flags.get(barcode) or cleaning_sort.FACTORY_FLAG_NONE
                status, cleaning = _item_status(flag, held)
                item = dict(
                    barcode=barcode,
                    product_name=rental.roster_product_name(
                        data, loan.get('product_id'), loan.get('custom_item_name'),
                        loan.get('customer_product_id'), customer_id,
                    ),
                    size=str(loan.get('size') or ''),
                    issued_date=str(loan.get('issued_date') or '')[:10],
                    status=status,
                    cleaning=cleaning,
                    exchange_unreturned=held,
                    customer_product_id=loan.get('customer_product_id'),
                    product_id=loan.get('product_id'),
                    loan_id=loan.get('loan_id'),
                    unit_id=loan.get('unit_id'),
                )
                items_by.setdefault(int(loan['wearer_id']), []).append(item)
            for row in visible:
                items = items_by.get(int(row['id']), [])
                if not items:
                    continue
                wearers.append(dict(
                    id=int(row['id']),
                    name=row.get('name') or '',
                    department=row.get('department') or '',
                    site_id=row.get('site_id') or '',
                    loan_count=len(items),
                    items=items,
                ))
        finally:
            conn.close()
    wearers.sort(key=lambda x: ((x['department'] or '未設定'), x['name'], x['id']))
    loan_total = sum(w['loan_count'] for w in wearers)
    site_choices = customer_sites
    if not site_choices:
        site_choices = [s for s in scope['sites'] if s['customer_id'] == customer_id]
    return dict(
        customer_id=customer_id,
        customer_name=(scope['customers'].get(customer_id) or {}).get('name') or '',
        sites=site_choices,
        site_id=site_id,
        wearer_count=len(wearers),
        loan_count=loan_total,
        wearers=wearers,
        can_request=scope['can_request'],
    )


def lookup_barcode(desk, stock, rental_path, sort_path, user, params=None, customer_account=None):
    params = params or {}
    code = _text(params.get('barcode'), 80)
    if not code:
        raise ValueError('バーコード番号を入力してください。')
    scope = visible_scope(desk, stock, user, params, customer_account=customer_account)
    data = _catalog_data(desk, stock, scope)
    ensure_holds(rental_path)
    found = cleaning_sort.lookup_barcode(rental_path, stock, desk, code)
    if not found:
        raise ValueError('このバーコードは見つかりません。')
    customer_id = _int(found.get('customer_id'))
    if customer_id not in scope['customers']:
        raise PermissionError('このバーコードは確認できません。')
    site_id = found.get('site_id') or ''
    if not _site_allowed(scope, customer_id, site_id):
        raise PermissionError('このバーコードは確認できません。')
    conn = _open_rental(rental_path)
    unit = None
    loan = None
    held = False
    try:
        if conn is not None:
            unit = conn.execute('SELECT * FROM units WHERE barcode=?', (code,)).fetchone()
            if unit:
                loan = conn.execute(
                    'SELECT * FROM loans WHERE unit_id=? AND returned_date IS NULL ORDER BY id DESC LIMIT 1',
                    (unit['id'],),
                ).fetchone()
                held = has_hold(conn, barcode=code)
    finally:
        if conn is not None:
            conn.close()
    if not unit or int(unit['deleted'] or 0) == 1:
        raise ValueError('このバーコードは見つかりません。')
    if not loan or int(unit['unreturned'] or 0) == 1:
        raise ValueError('貸与中のバーコードではありません。')
    flags = _factory_flags(sort_path, rental_path, [code])
    flag = flags.get(code) or cleaning_sort.FACTORY_FLAG_NONE
    status, cleaning = _item_status(flag, held)
    product_name = rental.roster_product_name(
        data, unit['product_id'], unit['custom_item_name'] if 'custom_item_name' in unit.keys() else '',
        unit['customer_product_id'], customer_id,
    )
    return dict(
        barcode=code,
        customer_id=customer_id,
        site_id=site_id,
        department=found.get('department') or '',
        wearer_name=found.get('wearer_name') or '',
        wearer_id=loan['wearer_id'],
        product_name=product_name,
        product_id=unit['product_id'],
        customer_product_id=unit['customer_product_id'],
        size=str(unit['size'] or ''),
        issued_date=str(loan['issued_date'] or '')[:10],
        status=status,
        cleaning=cleaning,
        exchange_unreturned=held,
        can_request=scope['can_request'],
    )


def _request_barcodes(payload):
    codes = []
    seen = set()
    for item in payload.get('items') or []:
        if not isinstance(item, dict):
            continue
        code = _text(item.get('barcode'), 80)
        if code and code not in seen:
            seen.add(code)
            codes.append(code)
    extra = _text(payload.get('barcode'), 80)
    if extra and extra not in seen:
        codes.append(extra)
    return codes


def _wearer_site(rental_conn, wearer_id, schema=''):
    if not wearer_id:
        return ''
    row = rental_conn.execute(
        'SELECT site_id FROM ' + _rel(schema, 'wearers') + ' WHERE id=?',
        (wearer_id,),
    ).fetchone()
    return '' if not row else str(row['site_id'] or '')


def apply_holds_for_request(rental_conn, payload, request_id, customer_id, user, schema='', node_id=None):
    if (payload or {}).get('requestType') not in EXCHANGE_TYPES:
        return dict(applied=[], warnings=[])
    codes = _request_barcodes(payload or {})
    if not codes:
        return dict(applied=[], warnings=[])
    units = _rel(schema, 'units')
    loans = _rel(schema, 'loans')
    holds = _rel(schema, HOLD_TABLE)
    events = _rel(schema, 'events')
    now = _now()
    actor = _actor_name(user)
    actor_id = _actor_id(user)
    applied = []
    warnings = []
    request_site = '' if node_id in (None, '') else str(node_id)
    for code in codes:
        unit = rental_conn.execute('SELECT * FROM ' + units + ' WHERE barcode=?', (code,)).fetchone()
        if not unit:
            raise ValueError('交換対象のバーコードが見つかりません。')
        if int(unit['customer_id']) != int(customer_id):
            raise ValueError('交換対象のバーコードがこの顧客のものではありません。')
        if int(unit['deleted'] or 0) == 1:
            raise ValueError('削除済みのバーコードは交換できません。')
        loan = rental_conn.execute(
            'SELECT * FROM ' + loans + ' WHERE unit_id=? AND returned_date IS NULL ORDER BY id DESC LIMIT 1',
            (unit['id'],),
        ).fetchone()
        if not loan:
            raise ValueError('貸与中でないバーコードは交換できません。')
        wearer_site = _wearer_site(rental_conn, loan['wearer_id'], schema)
        if wearer_site != request_site:
            warnings.append('バーコード ' + code + ' は依頼の拠点と一致しないため、未返却（交換）にしていません。')
            continue
        rental_conn.execute(
            'INSERT OR REPLACE INTO ' + holds +
            '(request_id,unit_id,barcode,customer_id,loan_id,accepted_at,accepted_by,accepted_by_id) '
            'VALUES(?,?,?,?,?,?,?,?)',
            (request_id, unit['id'], code, int(customer_id), loan['id'], now, actor, actor_id),
        )
        rental_conn.execute(
            'INSERT INTO ' + events +
            '(customer_id,entity,entity_id,action,actor,at,payload) VALUES(?,?,?,?,?,?,?)',
            (
                int(customer_id), 'unit', unit['id'], STATUS_EXCHANGE, actor or 'WEB依頼受付', now,
                json.dumps(dict(request_id=request_id, barcode=code, loan_id=loan['id']), ensure_ascii=False),
            ),
        )
        applied.append(code)
    return dict(applied=applied, warnings=warnings)


def revert_holds_for_request(rental_conn, request_id, user, schema=''):
    holds = _rel(schema, HOLD_TABLE)
    events = _rel(schema, 'events')
    rows = list(rental_conn.execute('SELECT * FROM ' + holds + ' WHERE request_id=?', (request_id,)))
    now = _now()
    actor = _actor_name(user) or 'WEB依頼受付'
    for row in rows:
        rental_conn.execute(
            'DELETE FROM ' + holds + ' WHERE request_id=? AND unit_id=?',
            (request_id, row['unit_id']),
        )
        rental_conn.execute(
            'INSERT INTO ' + events +
            '(customer_id,entity,entity_id,action,actor,at,payload) VALUES(?,?,?,?,?,?,?)',
            (
                int(row['customer_id']), 'unit', row['unit_id'], '未返却（交換）取消', actor, now,
                json.dumps(dict(request_id=request_id, barcode=row['barcode']), ensure_ascii=False),
            ),
        )
    return [r['barcode'] for r in rows]


def sync_holds_on_status(desk, rental_path, request_row, new_status, user):
    """了承（受付済み）で未返却（交換）にし、了承が外れたら戻す。呼び出し側のトランザクション内で使う。"""
    schema = attach_rental(desk, rental_path)
    payload = request_row.get('payload')
    if isinstance(payload, str):
        payload = json.loads(payload)
    elif payload is None:
        payload = {k: request_row.get(k) for k in ('requestType', 'items', 'barcode') if k in request_row}
    prev = request_row.get('status')
    rid = request_row.get('id')
    cid = request_row.get('customerId') or request_row.get('customer_id')
    node_id = request_row.get('nodeId') or request_row.get('node_id')
    if new_status == '受付済み' and prev != '受付済み':
        return apply_holds_for_request(desk, payload or {}, rid, cid, user, schema=schema, node_id=node_id)
    if prev == '受付済み' and new_status != '受付済み':
        revert_holds_for_request(desk, rid, user, schema=schema)
    return dict(applied=[], warnings=[])


def public_payload_ok(payload):
    """テスト用。顧客向け応答に内部項目が混ざっていないこと。"""
    blob = json.dumps(payload, ensure_ascii=False)
    for key in SECRET_KEYS:
        if '"' + key + '"' in blob:
            return False
    return True
