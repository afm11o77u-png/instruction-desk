"""入出荷。クリーニング仕分けとは別画面・別DBで、入荷と出荷を記録し、顧客ごとに突き合わせて確定する。"""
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
MISMATCH = '点数とバーコードの中身が一致していないため、確定できません。'
NO_TARGET = '確定できる未確定の入荷と出荷がありません。'
SCHEMA = """
CREATE TABLE IF NOT EXISTS records(
  id INTEGER PRIMARY KEY,
  barcode TEXT NOT NULL,
  direction TEXT NOT NULL,
  recorded_at TEXT NOT NULL,
  customer_id INTEGER,
  customer_name TEXT NOT NULL DEFAULT '',
  confirmed INTEGER NOT NULL DEFAULT 0,
  confirmation_id INTEGER,
  wearer_name TEXT NOT NULL DEFAULT '',
  product_name TEXT NOT NULL DEFAULT '',
  size TEXT NOT NULL DEFAULT '',
  site_name TEXT NOT NULL DEFAULT '',
  user_id INTEGER,
  user_name TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS records_open ON records(confirmed, direction, customer_id, id);
CREATE UNIQUE INDEX IF NOT EXISTS records_open_barcode
  ON records(barcode, direction) WHERE confirmed=0;
CREATE TABLE IF NOT EXISTS confirmations(
  id INTEGER PRIMARY KEY,
  customer_id INTEGER,
  customer_name TEXT NOT NULL DEFAULT '',
  delivery_date TEXT NOT NULL,
  confirmed_at TEXT NOT NULL,
  user_id INTEGER,
  user_name TEXT NOT NULL DEFAULT '',
  inbound_count INTEGER NOT NULL,
  outbound_count INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS confirmations_customer ON confirmations(customer_id, id);
"""


def can_open(user):
    return bool(user and not user['must_change'])


def initialize(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=15)) as c:
        c.execute('PRAGMA journal_mode=WAL')
        c.executescript(SCHEMA)
        c.commit()


def _connect(path):
    c = sqlite3.connect(path, timeout=15)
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
        customer_id = unit.get('customer_id')
        return dict(
            barcode=unit.get('barcode') or code,
            customer_id=int(customer_id) if customer_id not in (None, '') else None,
            customer_name=_stock_name(stock_path, 'customers', customer_id),
            wearer_name=wearer_name,
            product_name=_product_name(unit, stock_path),
            size=_text(unit.get('size')),
            site_name=_site_name(desk, wearer.get('site_id') if wearer else ''),
            reasons=reasons,
            unit_id=unit['id'],
        )
    finally:
        conn.close()


def _record_payload(row):
    return dict(
        id=row['id'],
        barcode=row['barcode'],
        direction=row['direction'],
        recorded_at=row['recorded_at'],
        customer_id=row['customer_id'],
        customer_name=row['customer_name'],
        confirmed=bool(int(row['confirmed'] or 0)),
        confirmation_id=row['confirmation_id'],
        wearer_name=row['wearer_name'] or NO_WEARER,
        product_name=row['product_name'],
        size=row['size'],
        site_name=row['site_name'],
        user_id=row['user_id'],
        user_name=row['user_name'],
    )


def history(path):
    with closing(_connect(path)) as c:
        rows = c.execute(
            'SELECT * FROM records WHERE confirmed=0 ORDER BY recorded_at DESC, id DESC'
        ).fetchall()
        return [_record_payload(row) for row in rows]


def unconfirmed_count(path, direction):
    kind = _text(direction)
    if kind not in DIRECTIONS:
        raise ValueError('入荷か出荷を選んでください。')
    with closing(_connect(path)) as c:
        row = c.execute(
            'SELECT COUNT(*) AS n FROM records WHERE confirmed=0 AND direction=?',
            (kind,),
        ).fetchone()
        return int(row['n'] if row else 0)


def _open_rows(conn, customer_id, direction):
    return conn.execute(
        'SELECT * FROM records WHERE confirmed=0 AND customer_id=? AND direction=? ORDER BY id',
        (customer_id, direction),
    ).fetchall()


def _match_payload(customer_id, customer_name, inbound_rows, outbound_rows):
    inbound_barcodes = sorted(row['barcode'] for row in inbound_rows)
    outbound_barcodes = sorted(row['barcode'] for row in outbound_rows)
    inbound_count = len(inbound_barcodes)
    outbound_count = len(outbound_barcodes)
    matched = inbound_count > 0 and inbound_count == outbound_count and inbound_barcodes == outbound_barcodes
    return dict(
        customer_id=customer_id,
        customer_name=customer_name,
        inbound_count=inbound_count,
        outbound_count=outbound_count,
        inbound_barcodes=inbound_barcodes,
        outbound_barcodes=outbound_barcodes,
        matched=matched,
        can_confirm=matched,
    )


def matches(path):
    with closing(_connect(path)) as c:
        customers = c.execute(
            'SELECT customer_id, MAX(customer_name) AS customer_name FROM records '
            'WHERE confirmed=0 AND customer_id IS NOT NULL '
            'GROUP BY customer_id ORDER BY customer_name, customer_id'
        ).fetchall()
        result = []
        for item in customers:
            inbound_rows = _open_rows(c, item['customer_id'], '入荷')
            outbound_rows = _open_rows(c, item['customer_id'], '出荷')
            if not inbound_rows and not outbound_rows:
                continue
            result.append(_match_payload(
                item['customer_id'],
                item['customer_name'],
                inbound_rows,
                outbound_rows,
            ))
        return result


def match_customer(path, customer_id):
    try:
        ident = int(customer_id)
    except (TypeError, ValueError):
        raise ValueError('顧客を確認してください。')
    with closing(_connect(path)) as c:
        inbound_rows = _open_rows(c, ident, '入荷')
        outbound_rows = _open_rows(c, ident, '出荷')
        name = ''
        if inbound_rows:
            name = inbound_rows[0]['customer_name']
        elif outbound_rows:
            name = outbound_rows[0]['customer_name']
        return _match_payload(ident, name, inbound_rows, outbound_rows)


def record(path, rental_path, stock_path, desk, user, direction, barcode):
    if not can_open(user):
        raise PermissionError('ログインしてから入出荷を開いてください。')
    kind = _text(direction)
    if kind not in DIRECTIONS:
        raise ValueError('入荷か出荷を選んでください。')
    found = lookup_barcode(rental_path, stock_path, desk, barcode)
    if not found:
        raise ValueError(NOT_FOUND)
    if found['reasons']:
        raise ValueError('\n'.join(found['reasons']))
    now = _now()
    with closing(_connect(path)) as c:
        existing = c.execute(
            'SELECT * FROM records WHERE confirmed=0 AND barcode=? AND direction=?',
            (found['barcode'], kind),
        ).fetchone()
        if existing:
            payload = _record_payload(existing)
            payload['ok'] = True
            payload['duplicate'] = True
            payload['message'] = DUPLICATE
            payload['unconfirmed_count'] = unconfirmed_count(path, kind)
            return payload
        try:
            cur = c.execute(
                'INSERT INTO records(barcode,direction,recorded_at,customer_id,customer_name,confirmed,'
                'wearer_name,product_name,size,site_name,user_id,user_name) '
                'VALUES(?,?,?,?,?,0,?,?,?,?,?,?)',
                (
                    found['barcode'],
                    kind,
                    now,
                    found['customer_id'],
                    found['customer_name'],
                    found['wearer_name'],
                    found['product_name'],
                    found['size'],
                    found['site_name'],
                    _user_field(user, 'id', None),
                    _text(_user_field(user, 'name')),
                ),
            )
            c.commit()
        except sqlite3.IntegrityError:
            existing = c.execute(
                'SELECT * FROM records WHERE confirmed=0 AND barcode=? AND direction=?',
                (found['barcode'], kind),
            ).fetchone()
            if not existing:
                raise
            payload = _record_payload(existing)
            payload['ok'] = True
            payload['duplicate'] = True
            payload['message'] = DUPLICATE
            payload['unconfirmed_count'] = unconfirmed_count(path, kind)
            return payload
        row = c.execute('SELECT * FROM records WHERE id=?', (cur.lastrowid,)).fetchone()
        payload = _record_payload(row)
    payload['ok'] = True
    payload['duplicate'] = False
    payload['unconfirmed_count'] = unconfirmed_count(path, kind)
    return payload


def confirm(path, user, customer_id, today=None):
    if not can_open(user):
        raise PermissionError('ログインしてから入出荷を開いてください。')
    try:
        ident = int(customer_id)
    except (TypeError, ValueError):
        raise ValueError('顧客を確認してください。')
    delivery_date = _text(today) or _today()
    now = _now()
    with closing(_connect(path)) as c:
        inbound_rows = _open_rows(c, ident, '入荷')
        outbound_rows = _open_rows(c, ident, '出荷')
        if not inbound_rows and not outbound_rows:
            raise ValueError(NO_TARGET)
        payload = _match_payload(
            ident,
            (inbound_rows[0]['customer_name'] if inbound_rows else outbound_rows[0]['customer_name']),
            inbound_rows,
            outbound_rows,
        )
        if not payload['matched']:
            raise ValueError(MISMATCH)
        cur = c.execute(
            'INSERT INTO confirmations(customer_id,customer_name,delivery_date,confirmed_at,user_id,user_name,inbound_count,outbound_count) '
            'VALUES(?,?,?,?,?,?,?,?)',
            (
                ident,
                payload['customer_name'],
                delivery_date,
                now,
                _user_field(user, 'id', None),
                _text(_user_field(user, 'name')),
                payload['inbound_count'],
                payload['outbound_count'],
            ),
        )
        confirmation_id = cur.lastrowid
        ids = [row['id'] for row in inbound_rows + outbound_rows]
        c.execute(
            f'UPDATE records SET confirmed=1, confirmation_id=? WHERE id IN ({",".join("?" * len(ids))})',
            [confirmation_id, *ids],
        )
        c.commit()
        confirmation = c.execute('SELECT * FROM confirmations WHERE id=?', (confirmation_id,)).fetchone()
    return dict(
        ok=True,
        id=confirmation['id'],
        customer_id=confirmation['customer_id'],
        customer_name=confirmation['customer_name'],
        delivery_date=confirmation['delivery_date'],
        confirmed_at=confirmation['confirmed_at'],
        inbound_count=confirmation['inbound_count'],
        outbound_count=confirmation['outbound_count'],
        record_ids=ids,
    )


def confirmation_history(path):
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
