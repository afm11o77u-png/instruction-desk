"""クリーニング仕分け。ユニフォーム管理のバーコードを参照し、入荷・出荷を記録して同じ顧客の未確定分を突き合わせて確定する。"""
from collections import Counter
from contextlib import closing
from datetime import datetime
from pathlib import Path
import sqlite3

DIRECTIONS = ('入荷', '出荷')
NOT_FOUND = 'このバーコードは見つかりません。'
UNRETURNED = 'このバーコードは未返却のため、入荷・出荷を記録できません。'
RETURNED = 'このバーコードは返却済のため、入荷・出荷を記録できません。'
RELABEL = 'このバーコードはラベル替えのため、入荷・出荷を記録できません。'
NO_WEARER = '着用者なし'
DUPLICATE = 'このバーコードは、同じ向きの未確定記録にすでにあります。'
GROUP_MISMATCH = '現在読み込み中のグループの商品ではありません'
CUSTOMER_MISMATCH = '現在読み込み中の顧客の商品ではありません'
MISMATCH = '点数とバーコードの中身が一致していないため、確定できません。'
CONFIRMED_CANCEL = '確定済みの記録は取り消せません。'
MIGRATION_KEY = 'inbound_outbound'
GROUP_CATEGORIES = ('レンタル', 'リース', 'CL')
SCHEMA = """
CREATE TABLE IF NOT EXISTS records(
  id INTEGER PRIMARY KEY,
  barcode TEXT NOT NULL,
  direction TEXT NOT NULL,
  recorded_at TEXT NOT NULL,
  user_id INTEGER,
  user_name TEXT NOT NULL,
  customer_id INTEGER,
  customer_name TEXT NOT NULL DEFAULT '',
  wearer_name TEXT NOT NULL DEFAULT '',
  product_name TEXT NOT NULL DEFAULT '',
  size TEXT NOT NULL DEFAULT '',
  site_name TEXT NOT NULL DEFAULT '',
  cancelled INTEGER NOT NULL DEFAULT 0,
  confirmed INTEGER NOT NULL DEFAULT 0,
  confirmation_id INTEGER
);
CREATE INDEX IF NOT EXISTS records_active ON records(cancelled, recorded_at, id);
CREATE TABLE IF NOT EXISTS cancellations(
  id INTEGER PRIMARY KEY,
  record_id INTEGER NOT NULL,
  cancelled_at TEXT NOT NULL,
  user_id INTEGER,
  user_name TEXT NOT NULL,
  barcode TEXT NOT NULL,
  direction TEXT NOT NULL,
  recorded_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS cancellations_record ON cancellations(record_id, id);
CREATE TABLE IF NOT EXISTS confirmations(
  id INTEGER PRIMARY KEY,
  customer_id INTEGER,
  customer_name TEXT NOT NULL DEFAULT '',
  delivery_date TEXT NOT NULL,
  confirmed_at TEXT NOT NULL,
  inbound_count INTEGER NOT NULL,
  outbound_count INTEGER NOT NULL,
  user_id INTEGER,
  user_name TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS confirmations_customer ON confirmations(customer_id, id);
CREATE TABLE IF NOT EXISTS migrations(
  name TEXT PRIMARY KEY,
  migrated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS imported_inbound_records(
  source_id INTEGER PRIMARY KEY,
  record_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS imported_inbound_confirmations(
  source_id INTEGER PRIMARY KEY,
  confirmation_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS group_inbound(
  user_id INTEGER PRIMARY KEY,
  active INTEGER NOT NULL DEFAULT 0,
  customer_id INTEGER,
  customer_name TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS inbound_customer(
  user_id INTEGER PRIMARY KEY,
  customer_id INTEGER,
  customer_name TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS outbound_customer(
  user_id INTEGER PRIMARY KEY,
  customer_id INTEGER,
  customer_name TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL DEFAULT ''
);
"""


def can_open(user):
    return bool(user and not user['must_change'])


def initialize(path, rental_path=None, inbound_path=None):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=15)) as c:
        c.row_factory = sqlite3.Row
        c.execute('PRAGMA journal_mode=WAL')
        c.executescript(SCHEMA)
        _upgrade_records(c)
        c.execute(
            'CREATE INDEX IF NOT EXISTS records_open ON records(cancelled, confirmed, direction, customer_id, id)'
        )
        _ensure_open_unique_index(c)
        c.commit()
    if rental_path:
        fill_customer_ids(path, rental_path)
    if inbound_path:
        migrate_inbound_outbound(path, inbound_path, rental_path)


def _connect(path):
    c = sqlite3.connect(path, timeout=15)
    c.row_factory = sqlite3.Row
    return c


def _connect_immediate(path):
    c = sqlite3.connect(path, timeout=15, isolation_level=None)
    c.row_factory = sqlite3.Row
    return c


def _readonly(path):
    target = Path(path)
    if not target.exists():
        return None
    c = sqlite3.connect(target.resolve().as_uri() + '?mode=ro', uri=True, timeout=15)
    c.row_factory = sqlite3.Row
    return c


def _user_field(user, key, default=''):
    try:
        value = user[key]
    except (KeyError, IndexError, TypeError):
        value = getattr(user, key, default)
    return default if value is None else value


def _now():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def _today():
    return datetime.now().strftime('%Y-%m-%d')


def _text(value):
    return '' if value is None else str(value).strip()


def _int_or_none(value):
    if value in (None, ''):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def group_category(service_type):
    value = _text(service_type)
    if value in ('CL', 'クリーニングのみ'):
        return 'CL'
    if value in ('レンタル', 'リース'):
        return value
    return None


def _user_id(user):
    return _int_or_none(_user_field(user, 'id', None))


def _empty_group_state():
    return dict(active=False, customer_id=None, customer_name='', category='')


def _empty_inbound_customer():
    return dict(customer_id=None, customer_name='')


def _empty_outbound_customer():
    return dict(customer_id=None, customer_name='')


def _group_payload(state):
    state = state or _empty_group_state()
    return dict(
        group_inbound=bool(state.get('active')),
        group_customer_id=state.get('customer_id'),
        group_customer_name=state.get('customer_name') or '',
        group_category=state.get('category') or '',
    )


def _inbound_customer_payload(state):
    state = state or _empty_inbound_customer()
    return dict(
        inbound_customer_id=state.get('customer_id'),
        inbound_customer_name=state.get('customer_name') or '',
    )


def _outbound_customer_payload(state):
    state = state or _empty_outbound_customer()
    return dict(
        outbound_customer_id=state.get('customer_id'),
        outbound_customer_name=state.get('customer_name') or '',
    )


def _session_payload(group, inbound_customer):
    payload = _group_payload(group)
    payload.update(_inbound_customer_payload(inbound_customer))
    return payload


def _read_group_state(conn, user_id):
    if user_id is None:
        return _empty_group_state()
    row = conn.execute(
        'SELECT active, customer_id, customer_name, category FROM group_inbound WHERE user_id=?',
        (user_id,),
    ).fetchone()
    if not row or not int(row['active'] or 0):
        return _empty_group_state()
    category = _text(row['category'])
    customer_id = _int_or_none(row['customer_id'])
    if customer_id is None:
        return dict(active=True, customer_id=None, customer_name='', category='')
    if category not in GROUP_CATEGORIES:
        return dict(
            active=True,
            customer_id=customer_id,
            customer_name=_text(row['customer_name']),
            category='',
        )
    return dict(
        active=True,
        customer_id=customer_id,
        customer_name=_text(row['customer_name']),
        category=category,
    )


def _write_group_state(conn, user_id, active, customer_id=None, customer_name='', category=''):
    if user_id is None:
        return
    conn.execute(
        'INSERT INTO group_inbound(user_id,active,customer_id,customer_name,category,updated_at) '
        'VALUES(?,?,?,?,?,?) '
        'ON CONFLICT(user_id) DO UPDATE SET active=excluded.active, customer_id=excluded.customer_id, '
        'customer_name=excluded.customer_name, category=excluded.category, updated_at=excluded.updated_at',
        (
            user_id,
            1 if active else 0,
            customer_id,
            _text(customer_name),
            _text(category),
            _now(),
        ),
    )


def _group_state_for_user(path, user):
    user_id = _user_id(user)
    with closing(_connect(path)) as c:
        return _read_group_state(c, user_id)


def _read_inbound_customer(conn, user_id):
    if user_id is None:
        return _empty_inbound_customer()
    row = conn.execute(
        'SELECT customer_id, customer_name FROM inbound_customer WHERE user_id=?',
        (user_id,),
    ).fetchone()
    if not row:
        return _empty_inbound_customer()
    customer_id = _int_or_none(row['customer_id'])
    if customer_id is None:
        return _empty_inbound_customer()
    return dict(customer_id=customer_id, customer_name=_text(row['customer_name']))


def _write_inbound_customer(conn, user_id, customer_id=None, customer_name=''):
    if user_id is None:
        return
    conn.execute(
        'INSERT INTO inbound_customer(user_id,customer_id,customer_name,updated_at) '
        'VALUES(?,?,?,?) '
        'ON CONFLICT(user_id) DO UPDATE SET customer_id=excluded.customer_id, '
        'customer_name=excluded.customer_name, updated_at=excluded.updated_at',
        (user_id, customer_id, _text(customer_name) if customer_id is not None else '', _now()),
    )


def _inbound_customer_for_user(path, user):
    user_id = _user_id(user)
    with closing(_connect(path)) as c:
        return _read_inbound_customer(c, user_id)


def _read_outbound_customer(conn, user_id):
    if user_id is None:
        return _empty_outbound_customer()
    row = conn.execute(
        'SELECT customer_id, customer_name FROM outbound_customer WHERE user_id=?',
        (user_id,),
    ).fetchone()
    if not row:
        return _empty_outbound_customer()
    customer_id = _int_or_none(row['customer_id'])
    if customer_id is None:
        return _empty_outbound_customer()
    return dict(customer_id=customer_id, customer_name=_text(row['customer_name']))


def _write_outbound_customer(conn, user_id, customer_id=None, customer_name=''):
    if user_id is None:
        return
    conn.execute(
        'INSERT INTO outbound_customer(user_id,customer_id,customer_name,updated_at) '
        'VALUES(?,?,?,?) '
        'ON CONFLICT(user_id) DO UPDATE SET customer_id=excluded.customer_id, '
        'customer_name=excluded.customer_name, updated_at=excluded.updated_at',
        (user_id, customer_id, _text(customer_name) if customer_id is not None else '', _now()),
    )


def _outbound_customer_for_user(path, user):
    user_id = _user_id(user)
    with closing(_connect(path)) as c:
        return _read_outbound_customer(c, user_id)


def _refresh_customer_name(stock_path, state):
    customer_id = _int_or_none((state or {}).get('customer_id'))
    if customer_id is None:
        return _empty_inbound_customer()
    name = _stock_name(stock_path, 'customers', customer_id) if stock_path else ''
    return dict(customer_id=customer_id, customer_name=name or _text(state.get('customer_name')))


def _assert_group_inbound(found, group):
    customer_id = _int_or_none(found.get('customer_id'))
    category = group_category(found.get('category')) or (
        found.get('category') if found.get('category') in GROUP_CATEGORIES else None
    )
    if customer_id is None or not category:
        raise ValueError(GROUP_MISMATCH)
    baseline_id = _int_or_none(group.get('customer_id'))
    baseline_category = group.get('category') if group.get('category') in GROUP_CATEGORIES else None
    if baseline_id is None:
        return
    if customer_id != baseline_id:
        raise ValueError(GROUP_MISMATCH)
    if baseline_category and category != baseline_category:
        raise ValueError(GROUP_MISMATCH)


def _assert_inbound_customer(found, inbound_customer):
    baseline_id = _int_or_none((inbound_customer or {}).get('customer_id'))
    if baseline_id is None:
        return
    customer_id = _int_or_none(found.get('customer_id'))
    if customer_id is None or customer_id != baseline_id:
        raise ValueError(CUSTOMER_MISMATCH)


def _assert_outbound_customer(found, outbound_customer):
    baseline_id = _int_or_none((outbound_customer or {}).get('customer_id'))
    if baseline_id is None:
        return
    customer_id = _int_or_none(found.get('customer_id'))
    if customer_id is None or customer_id != baseline_id:
        raise ValueError(CUSTOMER_MISMATCH)


def _columns(conn, table):
    return {row['name'] for row in conn.execute(f'PRAGMA table_info({table})')}


def _upgrade_records(conn):
    columns = _columns(conn, 'records')
    if 'customer_id' not in columns:
        conn.execute('ALTER TABLE records ADD COLUMN customer_id INTEGER')
    if 'confirmed' not in columns:
        conn.execute('ALTER TABLE records ADD COLUMN confirmed INTEGER NOT NULL DEFAULT 0')
    if 'confirmation_id' not in columns:
        conn.execute('ALTER TABLE records ADD COLUMN confirmation_id INTEGER')
    conn.execute('UPDATE records SET confirmed=0 WHERE confirmed IS NULL')


def _ensure_open_unique_index(conn):
    try:
        conn.execute(
            'CREATE UNIQUE INDEX IF NOT EXISTS records_open_barcode_direction '
            'ON records(barcode, direction) WHERE cancelled=0 AND confirmed=0'
        )
    except sqlite3.IntegrityError:
        pass


def _stock_name(stock_path, table, ident):
    if ident in (None, ''):
        return ''
    conn = _readonly(stock_path)
    if conn is None:
        return ''
    try:
        row = conn.execute(f'SELECT name FROM {table} WHERE id=?', (ident,)).fetchone()
        return _text(row['name'] if row else '')
    except sqlite3.Error:
        return ''
    finally:
        conn.close()


def _site_name(desk, site_id):
    key = _text(site_id)
    if not key or desk is None:
        return ''
    try:
        import web_request_organizations as org
        nodes = org.read(desk).get('nodes') or []
    except Exception:
        return ''
    for node in nodes:
        if str(node.get('id') or '') == key:
            return _text(node.get('name'))
    return ''


def _product_name(unit, stock_path):
    custom = _text(unit.get('custom_item_name'))
    if custom:
        return custom
    return _stock_name(stock_path, 'products', unit.get('product_id'))


def _stock_products(stock_path, product_ids):
    ids = []
    for raw in product_ids or []:
        ident = _int_or_none(raw)
        if ident and ident not in ids:
            ids.append(ident)
    if not ids or not stock_path:
        return []
    conn = _readonly(stock_path)
    if conn is None:
        return []
    try:
        placeholders = ','.join('?' for _ in ids)
        rows = conn.execute(
            f'SELECT id, name FROM products WHERE id IN ({placeholders})',
            tuple(ids),
        ).fetchall()
        return [dict(id=row['id'], name=_text(row['name'])) for row in rows]
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def _units_by_barcodes(rental_path, barcodes):
    codes = []
    for raw in barcodes or []:
        code = _text(raw)
        if code and code not in codes:
            codes.append(code)
    if not codes or not rental_path:
        return {}
    conn = _readonly(rental_path)
    if conn is None:
        return {}
    try:
        placeholders = ','.join('?' for _ in codes)
        rows = conn.execute(
            f'SELECT * FROM units WHERE barcode IN ({placeholders})',
            tuple(codes),
        ).fetchall()
        return {_text(row['barcode']): dict(row) for row in rows}
    except sqlite3.Error:
        return {}
    finally:
        conn.close()


def _display_catalog(desk, stock_path, customer_ids, product_ids):
    """着用者一覧と同じ表示名マップを、指示書DBと在庫DBから用意する。"""
    if desk is None:
        return None
    ids = []
    for raw in customer_ids or []:
        ident = _int_or_none(raw)
        if ident and ident not in ids:
            ids.append(ident)
    try:
        from rental_management import service as rental
        import web_request_product_display as product_display
        customers = [dict(id=cid) for cid in ids]
        data = dict(
            customers=customers,
            products=_stock_products(stock_path, product_ids),
            common_contracts=[],
            presets=[],
            productDisplay={},
        )
        if customers:
            data['common_contracts'], data['presets'] = rental._contract_display_sources(desk, customers)
        rental._attach_product_display_maps(desk, data, ids)
        product_display.schema(desk)
        wanted = [_int_or_none(item.get('id')) for item in data['products']]
        data['productDisplay'] = product_display.read_map(desk, [pid for pid in wanted if pid] or None)
        return data
    except Exception:
        return None


def _resolved_display_name(unit, catalog, stock_path, fallback=''):
    stored = _text(fallback) or _product_name(unit or {}, stock_path)
    if not unit or catalog is None:
        return stored
    try:
        from rental_management import service as rental
        name = rental.roster_product_name(
            catalog,
            unit.get('product_id'),
            unit.get('custom_item_name'),
            unit.get('customer_product_id'),
            unit.get('customer_id'),
        )
    except Exception:
        return stored
    name = _text(name)
    if not name or name.startswith('商品 #'):
        return stored
    return name


def _rows_with_display_names(rows, rental_path, stock_path, desk):
    items = [dict(row) for row in rows or []]
    if not items or desk is None or not rental_path:
        return items
    units = _units_by_barcodes(rental_path, [item.get('barcode') for item in items])
    customer_ids = []
    product_ids = []
    for item in items:
        unit = units.get(_text(item.get('barcode')))
        customer_ids.append((unit or {}).get('customer_id') or item.get('customer_id'))
        if unit:
            product_ids.append(unit.get('product_id'))
    catalog = _display_catalog(desk, stock_path, customer_ids, product_ids)
    for item in items:
        unit = units.get(_text(item.get('barcode')))
        item['product_name'] = _resolved_display_name(
            unit,
            catalog,
            stock_path,
            item.get('product_name') or '',
        )
    return items


def _payload_with_display_name(payload, rental_path, stock_path, desk):
    if not payload:
        return payload
    rows = _rows_with_display_names([payload], rental_path, stock_path, desk)
    if not rows:
        return payload
    updated = dict(payload)
    updated['product_name'] = rows[0].get('product_name') or payload.get('product_name') or ''
    return updated


def _unit_customer_id(rental_path, barcode):
    code = _text(barcode)
    if not code or not rental_path:
        return None
    conn = _readonly(rental_path)
    if conn is None:
        return None
    try:
        row = conn.execute('SELECT customer_id FROM units WHERE barcode=?', (code,)).fetchone()
        return _int_or_none(row['customer_id'] if row else None)
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def lookup_barcode(rental_path, stock_path, desk, barcode):
    code = _text(barcode)
    if not code:
        raise ValueError('バーコードを入力してください。')
    conn = _readonly(rental_path)
    if conn is None:
        return None
    try:
        unit_row = conn.execute('SELECT * FROM units WHERE barcode=?', (code,)).fetchone()
        if not unit_row:
            return None
        unit = dict(unit_row)
        active = conn.execute(
            'SELECT * FROM loans WHERE unit_id=? AND returned_date IS NULL ORDER BY id DESC LIMIT 1',
            (unit['id'],),
        ).fetchone()
        latest = conn.execute(
            'SELECT * FROM loans WHERE unit_id=? ORDER BY id DESC LIMIT 1',
            (unit['id'],),
        ).fetchone()
        wearer = None
        if active:
            wearer_row = conn.execute('SELECT * FROM wearers WHERE id=?', (active['wearer_id'],)).fetchone()
            wearer = dict(wearer_row) if wearer_row else None
        reasons = []
        if int(unit.get('unreturned') or 0) == 1:
            reasons.append(UNRETURNED)
        if not active and latest and _text(latest['returned_date']):
            reasons.append(RETURNED)
        if int(unit.get('relabel_needed') or 0) == 1:
            reasons.append(RELABEL)
        wearer_name = _text(wearer.get('name')) if wearer else NO_WEARER
        if not wearer_name:
            wearer_name = NO_WEARER
        customer_id = _int_or_none(unit.get('customer_id'))
        category = None
        if active:
            try:
                contract_row = conn.execute(
                    'SELECT service_type FROM contracts WHERE id=?',
                    (active['contract_id'],),
                ).fetchone()
            except sqlite3.Error:
                contract_row = None
            if contract_row:
                category = group_category(contract_row['service_type'])
        return dict(
            barcode=unit.get('barcode') or code,
            customer_id=customer_id,
            customer_name=_stock_name(stock_path, 'customers', customer_id),
            wearer_name=wearer_name,
            product_name=_product_name(unit, stock_path),
            size=_text(unit.get('size')),
            site_name=_site_name(desk, wearer.get('site_id') if wearer else ''),
            reasons=reasons,
            unit_id=unit['id'],
            category=category,
        )
    finally:
        conn.close()


def fill_customer_ids(path, rental_path):
    if not rental_path:
        return
    with closing(_connect(path)) as c:
        rows = c.execute(
            'SELECT id, barcode, customer_id FROM records WHERE cancelled=0'
        ).fetchall()
        changed = False
        for row in rows:
            current = _unit_customer_id(rental_path, row['barcode'])
            if current is None:
                continue
            if _int_or_none(row['customer_id']) != current:
                c.execute('UPDATE records SET customer_id=? WHERE id=?', (current, row['id']))
                changed = True
        if changed:
            c.commit()


def _migrated(conn):
    row = conn.execute('SELECT name FROM migrations WHERE name=?', (MIGRATION_KEY,)).fetchone()
    return bool(row)


def migrate_inbound_outbound(path, inbound_path, rental_path=None):
    source = Path(inbound_path) if inbound_path else None
    if source is None or not source.exists():
        return dict(migrated=False, records=0, confirmations=0)
    with closing(_connect(path)) as dest:
        dest.execute('BEGIN IMMEDIATE')
        if _migrated(dest):
            dest.execute('COMMIT')
            return dict(migrated=False, records=0, confirmations=0)
        src = _readonly(source)
        copied_records = 0
        copied_confirmations = 0
        confirmation_map = {}
        try:
            if src is not None:
                tables = {row['name'] for row in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if 'confirmations' in tables:
                    for row in src.execute('SELECT * FROM confirmations ORDER BY id'):
                        existing = dest.execute(
                            'SELECT confirmation_id FROM imported_inbound_confirmations WHERE source_id=?',
                            (row['id'],),
                        ).fetchone()
                        if existing:
                            confirmation_map[row['id']] = existing['confirmation_id']
                            continue
                        cur = dest.execute(
                            'INSERT INTO confirmations(customer_id,customer_name,delivery_date,confirmed_at,inbound_count,outbound_count,user_id,user_name) '
                            'VALUES(?,?,?,?,?,?,?,?)',
                            (
                                row['customer_id'],
                                row['customer_name'],
                                row['delivery_date'],
                                row['confirmed_at'],
                                row['inbound_count'],
                                row['outbound_count'],
                                row['user_id'],
                                row['user_name'],
                            ),
                        )
                        confirmation_map[row['id']] = cur.lastrowid
                        dest.execute(
                            'INSERT INTO imported_inbound_confirmations(source_id, confirmation_id) VALUES(?,?)',
                            (row['id'], cur.lastrowid),
                        )
                        copied_confirmations += 1
                if 'records' in tables:
                    src_columns = {item['name'] for item in src.execute('PRAGMA table_info(records)')}
                    for row in src.execute('SELECT * FROM records ORDER BY id'):
                        existing = dest.execute(
                            'SELECT record_id FROM imported_inbound_records WHERE source_id=?',
                            (row['id'],),
                        ).fetchone()
                        if existing:
                            continue
                        confirmed = int(row['confirmed'] or 0) if 'confirmed' in src_columns else 0
                        if not confirmed:
                            duplicate = dest.execute(
                                'SELECT id FROM records WHERE barcode=? AND direction=? AND cancelled=0 AND confirmed=0',
                                (row['barcode'], row['direction']),
                            ).fetchone()
                            if duplicate:
                                dest.execute(
                                    'INSERT INTO imported_inbound_records(source_id, record_id) VALUES(?,?)',
                                    (row['id'], duplicate['id']),
                                )
                                continue
                        customer_id = _int_or_none(row['customer_id'] if 'customer_id' in src_columns else None)
                        current = _unit_customer_id(rental_path, row['barcode']) if rental_path else None
                        if current is not None:
                            customer_id = current
                        source_confirmation = row['confirmation_id'] if 'confirmation_id' in src_columns else None
                        confirmation_id = confirmation_map.get(source_confirmation) if source_confirmation else None
                        try:
                            cur = dest.execute(
                                'INSERT INTO records(barcode,direction,recorded_at,user_id,user_name,customer_id,customer_name,wearer_name,product_name,size,site_name,cancelled,confirmed,confirmation_id) '
                                'VALUES(?,?,?,?,?,?,?,?,?,?,?,0,?,?)',
                                (
                                    row['barcode'],
                                    row['direction'],
                                    row['recorded_at'],
                                    row['user_id'] if 'user_id' in src_columns else None,
                                    _text(row['user_name'] if 'user_name' in src_columns else ''),
                                    customer_id,
                                    row['customer_name'] if 'customer_name' in src_columns else '',
                                    row['wearer_name'] if 'wearer_name' in src_columns else '',
                                    row['product_name'] if 'product_name' in src_columns else '',
                                    row['size'] if 'size' in src_columns else '',
                                    row['site_name'] if 'site_name' in src_columns else '',
                                    confirmed,
                                    confirmation_id,
                                ),
                            )
                        except sqlite3.IntegrityError:
                            duplicate = dest.execute(
                                'SELECT id FROM records WHERE barcode=? AND direction=? AND cancelled=0 AND confirmed=0',
                                (row['barcode'], row['direction']),
                            ).fetchone()
                            if not duplicate:
                                raise
                            dest.execute(
                                'INSERT INTO imported_inbound_records(source_id, record_id) VALUES(?,?)',
                                (row['id'], duplicate['id']),
                            )
                            continue
                        dest.execute(
                            'INSERT INTO imported_inbound_records(source_id, record_id) VALUES(?,?)',
                            (row['id'], cur.lastrowid),
                        )
                        copied_records += 1
        finally:
            if src is not None:
                src.close()
        dest.execute(
            'INSERT INTO migrations(name, migrated_at) VALUES(?,?)',
            (MIGRATION_KEY, _now()),
        )
        dest.execute('COMMIT')
        return dict(migrated=True, records=copied_records, confirmations=copied_confirmations)


def _record_payload(row):
    keys = row.keys()
    return dict(
        id=row['id'],
        barcode=row['barcode'],
        direction=row['direction'],
        recorded_at=row['recorded_at'],
        customer_id=row['customer_id'] if 'customer_id' in keys else None,
        customer_name=row['customer_name'],
        wearer_name=row['wearer_name'] or NO_WEARER,
        product_name=row['product_name'],
        size=row['size'],
        site_name=row['site_name'],
        confirmed=bool(int(row['confirmed'] or 0)) if 'confirmed' in keys else False,
        confirmation_id=row['confirmation_id'] if 'confirmation_id' in keys else None,
        user_id=row['user_id'],
        user_name=row['user_name'],
    )


def _counts(conn):
    inbound = conn.execute(
        "SELECT COUNT(*) AS n FROM records WHERE cancelled=0 AND confirmed=0 AND direction='入荷'"
    ).fetchone()['n']
    outbound = conn.execute(
        "SELECT COUNT(*) AS n FROM records WHERE cancelled=0 AND confirmed=0 AND direction='出荷'"
    ).fetchone()['n']
    return dict(unconfirmed_inbound=int(inbound), unconfirmed_outbound=int(outbound))


def history_from_conn(conn, rental_path=None, stock_path=None, desk=None):
    rows = conn.execute(
        'SELECT * FROM records WHERE cancelled=0 AND confirmed=0 ORDER BY recorded_at DESC, id DESC'
    ).fetchall()
    payload = dict(rows=[_record_payload(row) for row in _rows_with_display_names(rows, rental_path, stock_path, desk)])
    payload.update(_counts(conn))
    return payload


def history(path, rental_path=None, stock_path=None, desk=None):
    with closing(_connect(path)) as c:
        return history_from_conn(c, rental_path, stock_path, desk)


def _open_duplicate(conn, barcode, direction):
    return conn.execute(
        'SELECT * FROM records WHERE barcode=? AND direction=? AND cancelled=0 AND confirmed=0',
        (barcode, direction),
    ).fetchone()


def _insert_record(conn, user, found, kind, now):
    cur = conn.execute(
        'INSERT INTO records(barcode,direction,recorded_at,user_id,user_name,customer_id,customer_name,wearer_name,product_name,size,site_name,cancelled,confirmed) '
        'VALUES(?,?,?,?,?,?,?,?,?,?,?,0,0)',
        (
            found['barcode'],
            kind,
            now,
            _user_field(user, 'id', None),
            _text(_user_field(user, 'name')),
            found['customer_id'],
            found['customer_name'],
            found['wearer_name'],
            found['product_name'],
            found['size'],
            found['site_name'],
        ),
    )
    return conn.execute('SELECT * FROM records WHERE id=?', (cur.lastrowid,)).fetchone()


def _duplicate_payload(conn, existing, group, inbound_customer):
    payload = _record_payload(existing)
    payload.update(ok=True, stored=False, duplicate=True)
    payload.update(_counts(conn))
    payload.update(_session_payload(group, inbound_customer))
    return payload


def _stored_payload(conn, row, group, inbound_customer):
    payload = _record_payload(row)
    payload.update(ok=True, stored=True, duplicate=False)
    payload.update(_counts(conn))
    payload.update(_session_payload(group, inbound_customer))
    return payload


def _set_inbound_customer_from_found(conn, user_id, found, inbound_customer):
    if inbound_customer.get('customer_id') is not None:
        return inbound_customer
    customer_id = _int_or_none(found.get('customer_id'))
    if customer_id is None:
        return inbound_customer
    _write_inbound_customer(conn, user_id, customer_id, found.get('customer_name') or '')
    return _read_inbound_customer(conn, user_id)


def _record_inbound(path, user, found):
    now = _now()
    user_id = _user_id(user)
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        group = _read_group_state(conn, user_id)
        inbound_customer = _read_inbound_customer(conn, user_id)
        if group['active']:
            _assert_group_inbound(found, group)
        else:
            _assert_inbound_customer(found, inbound_customer)
        existing = _open_duplicate(conn, found['barcode'], '入荷')
        if existing:
            payload = _duplicate_payload(conn, existing, group, inbound_customer)
            conn.execute('COMMIT')
            return payload
        try:
            row = _insert_record(conn, user, found, '入荷', now)
        except sqlite3.IntegrityError:
            existing = _open_duplicate(conn, found['barcode'], '入荷')
            if not existing:
                raise
            payload = _duplicate_payload(conn, existing, group, inbound_customer)
            conn.execute('COMMIT')
            return payload
        inbound_customer = _set_inbound_customer_from_found(conn, user_id, found, inbound_customer)
        if group['active']:
            customer_id = _int_or_none(found.get('customer_id'))
            category = found.get('category') if found.get('category') in GROUP_CATEGORIES else None
            needs_baseline = group['customer_id'] is None or not group['category']
            if needs_baseline and customer_id is not None and category:
                if group['customer_id'] is None or group['customer_id'] == customer_id:
                    _write_group_state(
                        conn,
                        user_id,
                        True,
                        customer_id,
                        found.get('customer_name') or '',
                        category,
                    )
                    group = _read_group_state(conn, user_id)
        payload = _stored_payload(conn, row, group, inbound_customer)
        conn.execute('COMMIT')
        return payload
    except Exception:
        try:
            conn.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def _record_outbound(path, user, found):
    now = _now()
    user_id = _user_id(user)
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        group = _read_group_state(conn, user_id)
        inbound_customer = _read_inbound_customer(conn, user_id)
        outbound_customer = _read_outbound_customer(conn, user_id)
        _assert_outbound_customer(found, outbound_customer)
        existing = _open_duplicate(conn, found['barcode'], '出荷')
        if existing:
            payload = _duplicate_payload(conn, existing, group, inbound_customer)
            payload.update(_outbound_customer_payload(outbound_customer))
            conn.execute('COMMIT')
            return payload
        try:
            row = _insert_record(conn, user, found, '出荷', now)
        except sqlite3.IntegrityError:
            existing = _open_duplicate(conn, found['barcode'], '出荷')
            if not existing:
                raise
            payload = _duplicate_payload(conn, existing, group, inbound_customer)
            payload.update(_outbound_customer_payload(outbound_customer))
            conn.execute('COMMIT')
            return payload
        payload = _stored_payload(conn, row, group, inbound_customer)
        payload.update(_outbound_customer_payload(outbound_customer))
        conn.execute('COMMIT')
        return payload
    except Exception:
        try:
            conn.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def record(path, rental_path, stock_path, desk, user, direction, barcode):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    kind = _text(direction)
    if kind not in DIRECTIONS:
        raise ValueError('入荷か出荷を選んでください。')
    found = lookup_barcode(rental_path, stock_path, desk, barcode)
    if not found:
        raise ValueError(NOT_FOUND)
    if found['reasons']:
        raise ValueError('\n'.join(found['reasons']))
    if kind == '入荷':
        payload = _record_inbound(path, user, found)
    else:
        payload = _record_outbound(path, user, found)
    return _payload_with_display_name(payload, rental_path, stock_path, desk)


def group_inbound_state(path, user, stock_path=None):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    group = _group_state_for_user(path, user)
    inbound_customer = _refresh_customer_name(stock_path, _inbound_customer_for_user(path, user))
    return _session_payload(group, inbound_customer)


def start_group_inbound(path, user, stock_path=None):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    user_id = _user_id(user)
    if user_id is None:
        raise ValueError('利用者を確認してください。')
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        inbound_customer = _read_inbound_customer(conn, user_id)
        if inbound_customer['customer_id'] is not None:
            _write_group_state(
                conn,
                user_id,
                True,
                inbound_customer['customer_id'],
                inbound_customer['customer_name'],
                '',
            )
        else:
            _write_group_state(conn, user_id, True)
        state = _read_group_state(conn, user_id)
        inbound_customer = _refresh_customer_name(stock_path, inbound_customer)
        conn.execute('COMMIT')
        return _session_payload(state, inbound_customer)
    except Exception:
        try:
            conn.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def clear_group_inbound(path, user, stock_path=None):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    user_id = _user_id(user)
    if user_id is None:
        raise ValueError('利用者を確認してください。')
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        _write_group_state(conn, user_id, False)
        state = _read_group_state(conn, user_id)
        inbound_customer = _refresh_customer_name(stock_path, _read_inbound_customer(conn, user_id))
        conn.execute('COMMIT')
        return _session_payload(state, inbound_customer)
    except Exception:
        try:
            conn.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def inbound_customer_state(path, user, stock_path=None):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    inbound_customer = _refresh_customer_name(stock_path, _inbound_customer_for_user(path, user))
    return _session_payload(_group_state_for_user(path, user), inbound_customer)


def _stock_customer(stock_path, customer_id):
    ident = _int_or_none(customer_id)
    if ident is None or not stock_path:
        return None
    conn = _readonly(stock_path)
    if conn is None:
        return None
    try:
        row = conn.execute('SELECT id, name, active FROM customers WHERE id=?', (ident,)).fetchone()
        if not row:
            return None
        if 'active' in row.keys() and int(row['active'] or 0) != 1:
            return None
        return dict(id=_int_or_none(row['id']), name=_text(row['name']))
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def list_customers(stock_path, user):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    conn = _readonly(stock_path)
    if conn is None:
        return dict(customers=[])
    try:
        columns = {row['name'] for row in conn.execute('PRAGMA table_info(customers)')}
        kana_sql = ', kana' if 'kana' in columns else ''
        active_sql = ' WHERE active=1' if 'active' in columns else ''
        rows = conn.execute(
            f'SELECT id, name{kana_sql} FROM customers{active_sql} ORDER BY name, id'
        ).fetchall()
        customers = []
        for row in rows:
            item = dict(id=_int_or_none(row['id']), name=_text(row['name']))
            if 'kana' in columns:
                item['kana'] = _text(row['kana'])
            if item['id'] is not None:
                customers.append(item)
        return dict(customers=customers)
    except sqlite3.Error:
        return dict(customers=[])
    finally:
        conn.close()


def select_inbound_customer(path, user, customer_id, stock_path):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    user_id = _user_id(user)
    if user_id is None:
        raise ValueError('利用者を確認してください。')
    found = _stock_customer(stock_path, customer_id)
    if not found:
        raise ValueError('顧客を確認してください。')
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        group = _read_group_state(conn, user_id)
        if group['active']:
            raise ValueError('グループ入荷中は顧客を変更できません。')
        _write_inbound_customer(conn, user_id, found['id'], found['name'])
        inbound_customer = _read_inbound_customer(conn, user_id)
        conn.execute('COMMIT')
        return _session_payload(group, inbound_customer)
    except Exception:
        try:
            conn.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def outbound_customer_state(path, user, stock_path=None):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    outbound_customer = _refresh_customer_name(stock_path, _outbound_customer_for_user(path, user))
    return _outbound_customer_payload(outbound_customer)


def select_outbound_customer(path, user, customer_id, stock_path):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    user_id = _user_id(user)
    if user_id is None:
        raise ValueError('利用者を確認してください。')
    found = _stock_customer(stock_path, customer_id)
    if not found:
        raise ValueError('顧客を確認してください。')
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        _write_outbound_customer(conn, user_id, found['id'], found['name'])
        outbound_customer = _read_outbound_customer(conn, user_id)
        conn.execute('COMMIT')
        return _outbound_customer_payload(outbound_customer)
    except Exception:
        try:
            conn.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def clear_outbound_customer(path, user):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    user_id = _user_id(user)
    if user_id is None:
        raise ValueError('利用者を確認してください。')
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        _write_outbound_customer(conn, user_id, None, '')
        outbound_customer = _read_outbound_customer(conn, user_id)
        conn.execute('COMMIT')
        return _outbound_customer_payload(outbound_customer)
    except Exception:
        try:
            conn.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def clear_inbound_customer(path, user):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    user_id = _user_id(user)
    if user_id is None:
        raise ValueError('利用者を確認してください。')
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        group = _read_group_state(conn, user_id)
        if group['active']:
            raise ValueError('グループ入荷中は顧客を変更できません。')
        _write_inbound_customer(conn, user_id, None, '')
        inbound_customer = _read_inbound_customer(conn, user_id)
        conn.execute('COMMIT')
        return _session_payload(group, inbound_customer)
    except Exception:
        try:
            conn.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def cancel(path, user, record_id):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    try:
        ident = int(record_id)
    except (TypeError, ValueError):
        raise ValueError('取り消す記録を確認してください。')
    now = _now()
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        row = conn.execute('SELECT * FROM records WHERE id=?', (ident,)).fetchone()
        if not row or int(row['cancelled'] or 0):
            raise ValueError('この記録は見つかりません。')
        if int(row['confirmed'] or 0):
            raise ValueError(CONFIRMED_CANCEL)
        updated = conn.execute(
            'UPDATE records SET cancelled=1 WHERE id=? AND cancelled=0 AND confirmed=0',
            (ident,),
        )
        if updated.rowcount != 1:
            current = conn.execute('SELECT cancelled, confirmed FROM records WHERE id=?', (ident,)).fetchone()
            if current and int(current['confirmed'] or 0) and not int(current['cancelled'] or 0):
                raise ValueError(CONFIRMED_CANCEL)
            raise ValueError('この記録は見つかりません。')
        conn.execute(
            'INSERT INTO cancellations(record_id,cancelled_at,user_id,user_name,barcode,direction,recorded_at) VALUES(?,?,?,?,?,?,?)',
            (
                ident,
                now,
                _user_field(user, 'id', None),
                _text(_user_field(user, 'name')),
                row['barcode'],
                row['direction'],
                row['recorded_at'],
            ),
        )
        conn.execute('COMMIT')
        payload = dict(ok=True, id=ident)
        payload.update(_counts(conn))
        return payload
    except Exception:
        try:
            conn.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def cancellation_history(path):
    with closing(_connect(path)) as c:
        rows = c.execute('SELECT * FROM cancellations ORDER BY id DESC').fetchall()
        return [dict(row) for row in rows]


def _resolved_customer_id(row, rental_path):
    current = _unit_customer_id(rental_path, row['barcode']) if rental_path else None
    if current is not None:
        return current
    return _int_or_none(row['customer_id'] if 'customer_id' in row.keys() else None)


def _open_records(conn, customer_id, rental_path=None):
    rows = conn.execute(
        'SELECT * FROM records WHERE cancelled=0 AND confirmed=0 ORDER BY id'
    ).fetchall()
    matched = []
    for row in rows:
        resolved = _resolved_customer_id(row, rental_path)
        if resolved is None:
            continue
        if rental_path and _int_or_none(row['customer_id']) != resolved:
            conn.execute('UPDATE records SET customer_id=? WHERE id=?', (resolved, row['id']))
        if resolved == customer_id:
            matched.append(row)
    return matched


def _match_from_rows(customer_id, customer_name, rows):
    inbound = [row['barcode'] for row in rows if row['direction'] == '入荷']
    outbound = [row['barcode'] for row in rows if row['direction'] == '出荷']
    inbound.sort()
    outbound.sort()
    matched = bool(inbound) and Counter(inbound) == Counter(outbound)
    return dict(
        customer_id=customer_id,
        customer_name=customer_name,
        inbound_count=len(inbound),
        outbound_count=len(outbound),
        inbound_barcodes=inbound,
        outbound_barcodes=outbound,
        matched=matched,
        record_ids=[row['id'] for row in rows],
    )


def _latest_customer_name(rows, customer_id):
    if not rows:
        return ''
    latest = max(rows, key=lambda row: row['id'])
    return latest['customer_name'] or ''


def match_customers(path, rental_path=None):
    """未確定の入荷・出荷を顧客IDごとに突き合わせる。記録の保存とは別処理。"""
    with closing(_connect(path)) as c:
        rows = c.execute(
            'SELECT * FROM records WHERE cancelled=0 AND confirmed=0 ORDER BY id'
        ).fetchall()
        grouped = {}
        for row in rows:
            customer_id = _resolved_customer_id(row, rental_path)
            if customer_id is None:
                continue
            if rental_path and _int_or_none(row['customer_id']) != customer_id:
                c.execute('UPDATE records SET customer_id=? WHERE id=?', (customer_id, row['id']))
            grouped.setdefault(customer_id, []).append(row)
        c.commit()
        customers = []
        for customer_id, items in grouped.items():
            customers.append(_match_from_rows(customer_id, _latest_customer_name(items, customer_id), items))
        customers.sort(key=lambda item: (item['customer_name'] or '', item['customer_id'] or 0))
        return dict(customers=customers)


def _barcode_list_row(row):
    return dict(
        barcode=row['barcode'],
        wearer_name=row['wearer_name'] or NO_WEARER,
        product_name=row['product_name'] or '',
        size=row['size'] or '',
    )


def _product_key(row):
    return _text(row['product_name']) or '—'


def _barcodes_matched(inbound, outbound):
    return bool(inbound) and Counter(inbound) == Counter(outbound)


def _empty_outbound_compare():
    return dict(
        products=[],
        inbound_count=0,
        outbound_count=0,
        matched=False,
        inbound_barcodes=[],
        outbound_barcodes=[],
    )


def _compare_from_rows(rows):
    inbound_rows = [row for row in rows if row['direction'] == '入荷']
    outbound_rows = [row for row in rows if row['direction'] == '出荷']
    inbound_barcodes = [row['barcode'] for row in inbound_rows]
    outbound_barcodes = [row['barcode'] for row in outbound_rows]
    products = {}
    for row in inbound_rows:
        key = _product_key(row)
        products.setdefault(key, dict(inbound=[], outbound=[]))
        products[key]['inbound'].append(row['barcode'])
    for row in outbound_rows:
        key = _product_key(row)
        products.setdefault(key, dict(inbound=[], outbound=[]))
        products[key]['outbound'].append(row['barcode'])
    product_rows = []
    for name in sorted(products):
        inbound = products[name]['inbound']
        outbound = products[name]['outbound']
        product_rows.append(dict(
            product_name=name,
            inbound_count=len(inbound),
            outbound_count=len(outbound),
            matched=_barcodes_matched(inbound, outbound),
        ))
    return dict(
        products=product_rows,
        inbound_count=len(inbound_barcodes),
        outbound_count=len(outbound_barcodes),
        matched=_barcodes_matched(inbound_barcodes, outbound_barcodes),
        inbound_barcodes=[_barcode_list_row(row) for row in inbound_rows],
        outbound_barcodes=[_barcode_list_row(row) for row in outbound_rows],
    )


def outbound_compare(path, user, rental_path=None, stock_path=None, desk=None):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    outbound_customer = _refresh_customer_name(stock_path, _outbound_customer_for_user(path, user))
    payload = _outbound_customer_payload(outbound_customer)
    customer_id = _int_or_none(outbound_customer.get('customer_id'))
    if customer_id is None:
        payload.update(_empty_outbound_compare())
        return payload
    with closing(_connect(path)) as c:
        rows = _open_records(c, customer_id, rental_path)
        c.commit()
        payload.update(_compare_from_rows(_rows_with_display_names(rows, rental_path, stock_path, desk)))
        return payload


def _records_by_ids(conn, record_ids):
    if not record_ids:
        return []
    placeholders = ','.join('?' for _ in record_ids)
    return conn.execute(
        f'SELECT * FROM records WHERE id IN ({placeholders}) ORDER BY id',
        tuple(record_ids),
    ).fetchall()


def confirm(path, user, customer_id, rental_path=None, stock_path=None, desk=None):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    try:
        ident = int(customer_id)
    except (TypeError, ValueError):
        raise ValueError('確定する顧客を確認してください。')
    now = _now()
    delivery_date = _today()
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        open_rows = _open_records(conn, ident, rental_path)
        if not open_rows:
            conn.execute('ROLLBACK')
            raise ValueError('この顧客の未確定記録はありません。')
        status = _match_from_rows(ident, _latest_customer_name(open_rows, ident), open_rows)
        if not status['matched']:
            conn.execute('ROLLBACK')
            raise ValueError(MISMATCH)
        matched_ids = list(status['record_ids'])
        rechecked_rows = _records_by_ids(conn, matched_ids)
        if (
            len(rechecked_rows) != len(matched_ids)
            or any(
                int(row['cancelled'] or 0)
                or int(row['confirmed'] or 0)
                or _resolved_customer_id(row, rental_path) != ident
                for row in rechecked_rows
            )
        ):
            conn.execute('ROLLBACK')
            raise ValueError('この顧客の未確定記録はありません。')
        rechecked = _match_from_rows(ident, status['customer_name'], rechecked_rows)
        if not rechecked['matched']:
            conn.execute('ROLLBACK')
            raise ValueError(MISMATCH)
        cur = conn.execute(
            'INSERT INTO confirmations(customer_id,customer_name,delivery_date,confirmed_at,inbound_count,outbound_count,user_id,user_name) '
            'VALUES(?,?,?,?,?,?,?,?)',
            (
                ident,
                rechecked['customer_name'],
                delivery_date,
                now,
                rechecked['inbound_count'],
                rechecked['outbound_count'],
                _user_field(user, 'id', None),
                _text(_user_field(user, 'name')),
            ),
        )
        confirmation_id = cur.lastrowid
        placeholders = ','.join('?' for _ in matched_ids)
        updated = conn.execute(
            f'UPDATE records SET confirmed=1, confirmation_id=? WHERE cancelled=0 AND confirmed=0 AND id IN ({placeholders})',
            (confirmation_id, *matched_ids),
        )
        if updated.rowcount != len(matched_ids):
            conn.execute('ROLLBACK')
            raise ValueError('この顧客の未確定記録はありません。')
        conn.execute('COMMIT')
        confirmation = conn.execute('SELECT * FROM confirmations WHERE id=?', (confirmation_id,)).fetchone()
        remaining = history_from_conn(conn, rental_path, stock_path, desk)
    except Exception:
        try:
            conn.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()
    return dict(
        ok=True,
        confirmation=dict(
            id=confirmation['id'],
            customer_id=confirmation['customer_id'],
            customer_name=confirmation['customer_name'],
            delivery_date=confirmation['delivery_date'],
            confirmed_at=confirmation['confirmed_at'],
            inbound_count=confirmation['inbound_count'],
            outbound_count=confirmation['outbound_count'],
        ),
        **remaining,
    )


def confirmations(path):
    with closing(_connect(path)) as c:
        rows = c.execute('SELECT * FROM confirmations ORDER BY id DESC').fetchall()
        return [dict(row) for row in rows]


def rental_snapshot(rental_path):
    """テスト用。ユニフォーム管理の着用者・貸与・バーコード状態を読む。"""
    conn = _readonly(rental_path)
    if conn is None:
        return dict(units=[], loans=[], wearers=[])
    try:
        return dict(
            units=[dict(r) for r in conn.execute('SELECT id,barcode,status,unreturned,relabel_needed,version FROM units ORDER BY id')],
            loans=[dict(r) for r in conn.execute('SELECT id,unit_id,wearer_id,returned_date,version FROM loans ORDER BY id')],
            wearers=[dict(r) for r in conn.execute('SELECT id,name,status,site_id,version FROM wearers ORDER BY id')],
        )
    finally:
        conn.close()
