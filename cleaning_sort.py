"""クリーニング仕分け。ユニフォーム管理のバーコードを参照し、入荷・出荷だけを別DBへ記録する。"""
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
SCHEMA = """
CREATE TABLE IF NOT EXISTS records(
  id INTEGER PRIMARY KEY,
  barcode TEXT NOT NULL,
  direction TEXT NOT NULL,
  recorded_at TEXT NOT NULL,
  user_id INTEGER,
  user_name TEXT NOT NULL,
  customer_name TEXT NOT NULL DEFAULT '',
  wearer_name TEXT NOT NULL DEFAULT '',
  product_name TEXT NOT NULL DEFAULT '',
  size TEXT NOT NULL DEFAULT '',
  site_name TEXT NOT NULL DEFAULT '',
  cancelled INTEGER NOT NULL DEFAULT 0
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
        return dict(
            barcode=unit.get('barcode') or code,
            customer_name=_stock_name(stock_path, 'customers', unit.get('customer_id')),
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
        user_id=row['user_id'],
        user_name=row['user_name'],
        customer_name=row['customer_name'],
        wearer_name=row['wearer_name'] or NO_WEARER,
        product_name=row['product_name'],
        size=row['size'],
        site_name=row['site_name'],
    )


def history(path):
    with closing(_connect(path)) as c:
        rows = c.execute(
            'SELECT * FROM records WHERE cancelled=0 ORDER BY recorded_at DESC, id DESC'
        ).fetchall()
        return [_record_payload(row) for row in rows]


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
    now = _now()
    with closing(_connect(path)) as c:
        cur = c.execute(
            'INSERT INTO records(barcode,direction,recorded_at,user_id,user_name,customer_name,wearer_name,product_name,size,site_name,cancelled) '
            'VALUES(?,?,?,?,?,?,?,?,?,?,0)',
            (
                found['barcode'],
                kind,
                now,
                _user_field(user, 'id', None),
                _text(_user_field(user, 'name')),
                found['customer_name'],
                found['wearer_name'],
                found['product_name'],
                found['size'],
                found['site_name'],
            ),
        )
        c.commit()
        row = c.execute('SELECT * FROM records WHERE id=?', (cur.lastrowid,)).fetchone()
        payload = _record_payload(row)
    payload['ok'] = True
    return payload


def cancel(path, user, record_id):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    try:
        ident = int(record_id)
    except (TypeError, ValueError):
        raise ValueError('取り消す記録を確認してください。')
    now = _now()
    with closing(_connect(path)) as c:
        row = c.execute('SELECT * FROM records WHERE id=?', (ident,)).fetchone()
        if not row or int(row['cancelled'] or 0):
            raise ValueError('この記録は見つかりません。')
        c.execute('UPDATE records SET cancelled=1 WHERE id=?', (ident,))
        c.execute(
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
        c.commit()
    return dict(ok=True, id=ident)


def cancellation_history(path):
    with closing(_connect(path)) as c:
        rows = c.execute('SELECT * FROM cancellations ORDER BY id DESC').fetchall()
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
