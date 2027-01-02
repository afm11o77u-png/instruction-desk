"""クリーニング仕分け。ユニフォーム管理のバーコードを参照し、入荷・出荷を記録して入荷のまとまり単位で確定する。"""
from collections import Counter
from contextlib import closing
from datetime import datetime
from pathlib import Path
import base64
import csv
import io
import json
import math
import re
import sqlite3

DIRECTIONS = ('入荷', '出荷')
NOT_FOUND = 'このバーコードは見つかりません。'
UNRETURNED = 'このバーコードは未返却のため、入荷・出荷を記録できません。'
RETURNED = 'このバーコードは返却済のため、入荷・出荷を記録できません。'
RELABEL = 'このバーコードはラベル替えのため、入荷・出荷を記録できません。'
DELETED = 'このバーコードは削除済みのため、入荷・出荷を記録できません。'
ALREADY_RETURNED = 'すでに返却済です'
ALREADY_DELETED = 'すでに削除済みです'
RETURN_DELETED = '削除済みです'
RETURN_DONE = '返却済にしました。'
DELETE_DONE = '削除の印を付けました。'
PULL_OR_DISCARD = '引き上げ洗いか廃棄してください'
RETURN_FAILED = 'このバーコードを返却済にできませんでした。'
LATER_ACTION = 'この後に別の操作があるため取り消せません。'
UNDO_MISSING = 'この記録は見つかりません。'
HISTORY_PAGE_SIZE = 200
SCAN_UNDO_KINDS = ('factory', 'return', 'delete')
NO_WEARER = '着用者なし'
UNSET_SITE_NAME = '拠点未設定'
DUPLICATE = 'このバーコードは、同じ向きの未確定記録にすでにあります。'
CATEGORY_MISMATCH = '選んだ区分の商品ではありません'
CUSTOMER_MISMATCH = '現在読み込み中の顧客の商品ではありません'
RANGE_MISMATCH = '現在読み込み中の範囲の商品ではありません'
NEED_SCOPE = '範囲を選んでください。'
NEED_CUSTOMER = '顧客が決まっていません。'
INVALID_DATE = '日付を確認してください。'
INVALID_MONTH = '月を確認してください。'
NO_INBOUND_SCOPE = '入荷時の区分けは残っていません'
MISMATCH = '点数とバーコードの中身が一致していないため、確定できません。'
NEED_BATCH = '出荷するまとまりを選んでください。'
BATCH_MISMATCH = '選択中のまとまりのバーコードではありません。'
BATCH_MISSING = 'このまとまりの未確定の入荷はありません。'
EXCHANGE_PENDING = '交換待ち'
EXCHANGE_ISSUED = '発行済み'
EXCHANGE_ALREADY_PENDING = 'すでに交換待ちです'
EXCHANGE_ALREADY_ISSUED = 'すでに発行済みです'
EXCHANGE_NOT_PENDING = '交換待ちではありません。'
EXCHANGE_ISSUED_LOCKED = '発行済みの交換は取り消せません。'
EXCHANGE_LATER_ACTION = 'この番号はそのあと別の操作があったため、取り消せません。'
EXCHANGE_CONFIRMED_LOCKED = '確定済みの交換は取り消せません。'
EXCHANGE_CANCEL_CONFIRM = 'この交換を取り消しますか？'
EXCHANGE_PAGES = ('入荷', '出荷')
SCOPE_LEVELS = ('customer', 'site', 'department')
INBOUND_SCOPE_SETTINGS = ('site', 'department')
LOCKED_INBOUND_SCOPE = 'この顧客の入荷の仕分けは変更できません。'
CONFIRMED_CANCEL = '確定済みの記録は取り消せません。'
FACTORY_FLAG_STATES = (
    '工場入荷',
    '染み抜き',
    '染み抜き完了',
    '修理中',
    '修理完了',
    '破損交換',
    '履歴無し',
    '客先',
)
FACTORY_FLAG_NONE = '履歴無し'
FACTORY_FLAG_INBOUND = '工場入荷'
FACTORY_FLAG_CUSTOMER = '客先'
LEGACY_FACTORY_FLAG_BY_CODE = {
    '0': '履歴無し',
    '1': '工場入荷',
    '2': '客先',
    '3': '染み抜き',
    '4': '染み抜き完了',
    '5': '修理中',
    '6': '修理完了',
    '7': '破損交換',
}
FACTORY_FLAG_FLOW = '履歴無し → 工場入荷 → 染み抜き → 染み抜き完了 → 修理中 → 修理完了または破損交換 → 客先'
INVALID_FACTORY_FLAG = '工場フラグの状態を確認してください。'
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
  site_id TEXT NOT NULL DEFAULT '',
  department TEXT NOT NULL DEFAULT '',
  scope_level TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL DEFAULT '',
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
  user_name TEXT NOT NULL DEFAULT '',
  customer_code TEXT NOT NULL DEFAULT '',
  site_id TEXT NOT NULL DEFAULT '',
  site_name TEXT NOT NULL DEFAULT '',
  department TEXT NOT NULL DEFAULT '',
  inbound_date TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL DEFAULT ''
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
  level TEXT NOT NULL DEFAULT '',
  site_id TEXT NOT NULL DEFAULT '',
  site_name TEXT NOT NULL DEFAULT '',
  department TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS outbound_customer(
  user_id INTEGER PRIMARY KEY,
  customer_id INTEGER,
  customer_name TEXT NOT NULL DEFAULT '',
  level TEXT NOT NULL DEFAULT '',
  site_id TEXT NOT NULL DEFAULT '',
  site_name TEXT NOT NULL DEFAULT '',
  department TEXT NOT NULL DEFAULT '',
  inbound_date TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS factory_flags(
  barcode TEXT PRIMARY KEY,
  status TEXT NOT NULL,
  product_name TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL DEFAULT '',
  page_set_at TEXT
);
CREATE TABLE IF NOT EXISTS deleted_records(
  id INTEGER PRIMARY KEY,
  barcode TEXT NOT NULL,
  customer_id INTEGER,
  customer_name TEXT NOT NULL DEFAULT '',
  product_name TEXT NOT NULL DEFAULT '',
  size TEXT NOT NULL DEFAULT '',
  inseam_cm TEXT NOT NULL DEFAULT '',
  discarded_on TEXT NOT NULL,
  action TEXT NOT NULL DEFAULT '',
  acted_at TEXT,
  site_name TEXT NOT NULL DEFAULT '',
  department TEXT NOT NULL DEFAULT '',
  wearer_name TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS deleted_records_month ON deleted_records(discarded_on, customer_id, id);
CREATE TABLE IF NOT EXISTS scan_undo(
  id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL,
  barcode TEXT NOT NULL,
  acted_at TEXT NOT NULL,
  user_id INTEGER,
  user_name TEXT NOT NULL DEFAULT '',
  customer_id INTEGER,
  customer_name TEXT NOT NULL DEFAULT '',
  site_name TEXT NOT NULL DEFAULT '',
  department TEXT NOT NULL DEFAULT '',
  wearer_name TEXT NOT NULL DEFAULT '',
  product_name TEXT NOT NULL DEFAULT '',
  size TEXT NOT NULL DEFAULT '',
  inseam_cm TEXT NOT NULL DEFAULT '',
  discarded_on TEXT NOT NULL DEFAULT '',
  factory_flag TEXT NOT NULL DEFAULT '',
  deleted_record_id INTEGER,
  undone INTEGER NOT NULL DEFAULT 0,
  undone_at TEXT,
  before_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS scan_undo_kind_acted ON scan_undo(kind, acted_at, id);
CREATE INDEX IF NOT EXISTS scan_undo_barcode ON scan_undo(barcode, id);
CREATE TABLE IF NOT EXISTS customer_delivery_flags(
  customer_code TEXT PRIMARY KEY,
  factory_auth_code TEXT NOT NULL DEFAULT '',
  copy_flag INTEGER NOT NULL DEFAULT 0,
  customer_id INTEGER
);
CREATE INDEX IF NOT EXISTS customer_delivery_flags_customer ON customer_delivery_flags(customer_id);
CREATE TABLE IF NOT EXISTS site_delivery_flags(
  customer_id INTEGER NOT NULL,
  site_id TEXT NOT NULL,
  factory_auth_code TEXT NOT NULL DEFAULT '',
  copy_flag INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(customer_id, site_id)
);
CREATE TABLE IF NOT EXISTS company_delivery_flags(
  customer_id INTEGER PRIMARY KEY,
  factory_auth_code TEXT NOT NULL DEFAULT '',
  copy_flag INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS exchanges(
  id INTEGER PRIMARY KEY,
  old_barcode TEXT NOT NULL,
  new_barcode TEXT NOT NULL DEFAULT '',
  customer_id INTEGER,
  customer_name TEXT NOT NULL DEFAULT '',
  site_id TEXT NOT NULL DEFAULT '',
  site_name TEXT NOT NULL DEFAULT '',
  department TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL DEFAULT '',
  wearer_id INTEGER,
  wearer_name TEXT NOT NULL DEFAULT '',
  customer_product_id INTEGER,
  product_name TEXT NOT NULL DEFAULT '',
  size TEXT NOT NULL DEFAULT '',
  inseam_cm TEXT NOT NULL DEFAULT '',
  contract_id INTEGER,
  accepted_at TEXT NOT NULL,
  user_id INTEGER,
  user_name TEXT NOT NULL DEFAULT '',
  page TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT '交換待ち',
  loan_id INTEGER,
  returned_date_before TEXT,
  unreturned_before INTEGER NOT NULL DEFAULT 0,
  returned_date_after TEXT NOT NULL DEFAULT '',
  unit_version_after INTEGER,
  loan_version_after INTEGER,
  confirmation_id INTEGER,
  replacement_shipped INTEGER NOT NULL DEFAULT 0,
  cancelled INTEGER NOT NULL DEFAULT 0,
  cancelled_at TEXT NOT NULL DEFAULT '',
  issued_at TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS exchanges_status ON exchanges(cancelled, status, customer_id, id);
CREATE INDEX IF NOT EXISTS exchanges_old_barcode ON exchanges(old_barcode, cancelled, id);
CREATE TABLE IF NOT EXISTS confirmation_exchanges(
  id INTEGER PRIMARY KEY,
  confirmation_id INTEGER NOT NULL,
  exchange_id INTEGER NOT NULL,
  old_barcode TEXT NOT NULL,
  new_barcode TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT '交換待ち'
);
CREATE INDEX IF NOT EXISTS confirmation_exchanges_confirmation ON confirmation_exchanges(confirmation_id, id);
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
        _upgrade_scope_tables(c)
        _upgrade_factory_flags(c)
        _upgrade_deleted_records(c)
        _upgrade_scan_undo(c)
        _upgrade_delivery_flags(c, rental_path)
        _upgrade_slip_overrides(c)
        _upgrade_exchanges(c)
        _upgrade_confirmations(c)
        _upgrade_outbound_batch(c)
        c.execute(
            'CREATE INDEX IF NOT EXISTS records_open ON records(cancelled, confirmed, direction, customer_id, id)'
        )
        c.execute(
            'CREATE INDEX IF NOT EXISTS records_barcode_open ON records(barcode, direction, cancelled, confirmed, id)'
        )
        c.execute(
            'CREATE INDEX IF NOT EXISTS records_confirmation ON records(confirmation_id, cancelled, confirmed, direction, id)'
        )
        c.execute(
            'CREATE INDEX IF NOT EXISTS confirmations_customer_date ON confirmations(customer_id, delivery_date, id)'
        )
        _ensure_open_unique_index(c)
        c.commit()
    if rental_path:
        ensure_unit_delete_columns(rental_path)
        fill_customer_ids(path, rental_path)
        backfill_factory_flags_from_legacy(path, rental_path)
    if inbound_path:
        migrate_inbound_outbound(path, inbound_path, rental_path)


_READONLY_URI = {}


def _connect(path):
    c = sqlite3.connect(path, timeout=15)
    c.row_factory = sqlite3.Row
    return c


def _connect_immediate(path):
    c = sqlite3.connect(path, timeout=15, isolation_level=None)
    c.row_factory = sqlite3.Row
    return c


def ensure_unit_delete_columns(rental_path):
    if rental_path in (None, ''):
        return
    target = Path(rental_path)
    if not target.exists():
        return
    with closing(sqlite3.connect(target, timeout=15)) as c:
        cols = {row[1] for row in c.execute('PRAGMA table_info(units)')}
        if not cols:
            return
        if 'deleted' not in cols:
            c.execute('ALTER TABLE units ADD COLUMN deleted INTEGER NOT NULL DEFAULT 0')
        if 'deleted_at' not in cols:
            c.execute("ALTER TABLE units ADD COLUMN deleted_at TEXT NOT NULL DEFAULT ''")
        c.commit()


def _readonly(path):
    if path in (None, ''):
        return None
    target = Path(path)
    if not target.exists():
        return None
    key = str(target)
    uri = _READONLY_URI.get(key)
    if uri is None:
        uri = target.resolve().as_uri() + '?mode=ro'
        _READONLY_URI[key] = uri
    c = sqlite3.connect(uri, uri=True, timeout=15)
    c.row_factory = sqlite3.Row
    return c


def _chunks(values, size=500):
    items = list(values or [])
    for start in range(0, len(items), size):
        yield items[start:start + size]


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


def _parse_record_date(value):
    text = _text(value)
    if not text:
        raise ValueError(INVALID_DATE)
    try:
        parsed = datetime.strptime(text, '%Y-%m-%d')
    except ValueError:
        raise ValueError(INVALID_DATE)
    if parsed.strftime('%Y-%m-%d') != text:
        raise ValueError(INVALID_DATE)
    return text


def _recorded_at(recorded_date=None):
    now = _now()
    if recorded_date is None:
        return now
    day = _parse_record_date(recorded_date)
    if day == now[:10]:
        return now
    return day + now[10:]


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


def _empty_scope():
    return dict(
        level='',
        customer_id=None,
        customer_name='',
        site_id='',
        site_name='',
        department='',
    )


def _empty_inbound_customer():
    state = _empty_scope()
    state['category'] = ''
    return state


def _empty_outbound_customer():
    state = _empty_scope()
    state['inbound_date'] = ''
    state['category'] = ''
    return state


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
        inbound_scope_level=state.get('level') or '',
        inbound_customer_id=state.get('customer_id'),
        inbound_customer_name=state.get('customer_name') or '',
        inbound_site_id=state.get('site_id') or '',
        inbound_site_name=state.get('site_name') or '',
        inbound_department=state.get('department') or '',
        inbound_category=state.get('category') or '',
        inbound_scope_locked=state.get('locked') or '',
    )


def _outbound_customer_payload(state):
    state = state or _empty_outbound_customer()
    return dict(
        outbound_scope_level=state.get('level') or '',
        outbound_customer_id=state.get('customer_id'),
        outbound_customer_name=state.get('customer_name') or '',
        outbound_site_id=state.get('site_id') or '',
        outbound_site_name=state.get('site_name') or '',
        outbound_department=state.get('department') or '',
        outbound_inbound_date=state.get('inbound_date') or '',
        outbound_category=state.get('category') or '',
        outbound_batch_selected=_outbound_batch_selected(state),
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


def _scope_from_row(row):
    if not row:
        return _empty_scope()
    keys = row.keys()
    level = _text(row['level']) if 'level' in keys else ''
    if level not in SCOPE_LEVELS:
        level = ''
    customer_id = _int_or_none(row['customer_id'])
    site_id = _text(row['site_id']) if 'site_id' in keys else ''
    department = _text(row['department']) if 'department' in keys else ''
    if customer_id is None:
        site_id = ''
        department = ''
    if not site_id:
        department = ''
    if level == 'customer':
        site_id = ''
        department = ''
    elif level == 'site':
        department = ''
    return dict(
        level=level,
        customer_id=customer_id,
        customer_name=_text(row['customer_name']) if customer_id is not None else '',
        site_id=site_id,
        site_name=_text(row['site_name']) if site_id and 'site_name' in keys else '',
        department=department,
    )


def _read_scope(conn, table, user_id):
    if user_id is None:
        return _empty_scope()
    row = conn.execute(f'SELECT * FROM {table} WHERE user_id=?', (user_id,)).fetchone()
    return _scope_from_row(row)


def _write_scope(conn, table, user_id, state):
    if user_id is None:
        return
    state = state or _empty_scope()
    customer_id = _int_or_none(state.get('customer_id'))
    conn.execute(
        f'INSERT INTO {table}(user_id,customer_id,customer_name,level,site_id,site_name,department,updated_at) '
        'VALUES(?,?,?,?,?,?,?,?) '
        'ON CONFLICT(user_id) DO UPDATE SET customer_id=excluded.customer_id, '
        'customer_name=excluded.customer_name, level=excluded.level, site_id=excluded.site_id, '
        'site_name=excluded.site_name, department=excluded.department, updated_at=excluded.updated_at',
        (
            user_id,
            customer_id,
            _text(state.get('customer_name')) if customer_id is not None else '',
            state.get('level') if state.get('level') in SCOPE_LEVELS else '',
            _text(state.get('site_id')) if customer_id is not None else '',
            _text(state.get('site_name')) if customer_id is not None and _text(state.get('site_id')) else '',
            _text(state.get('department')) if customer_id is not None and _text(state.get('site_id')) else '',
            _now(),
        ),
    )


def _read_inbound_customer(conn, user_id):
    if user_id is None:
        return _empty_inbound_customer()
    row = conn.execute('SELECT * FROM inbound_customer WHERE user_id=?', (user_id,)).fetchone()
    state = _scope_from_row(row)
    category = _text(row['category']) if row and 'category' in row.keys() else ''
    state['category'] = category if category in GROUP_CATEGORIES else ''
    return state


def _write_inbound_category(conn, user_id, category):
    conn.execute('INSERT OR IGNORE INTO inbound_customer(user_id) VALUES(?)', (user_id,))
    conn.execute(
        'UPDATE inbound_customer SET category=?, updated_at=? WHERE user_id=?',
        (category, _now(), user_id),
    )


def _write_inbound_customer(conn, user_id, customer_id=None, customer_name='', state=None):
    if state is None:
        current = _read_inbound_customer(conn, user_id)
        current['customer_id'] = customer_id
        current['customer_name'] = customer_name if customer_id is not None else ''
        if customer_id is None:
            current['site_id'] = ''
            current['site_name'] = ''
            current['department'] = ''
        state = current
    _write_scope(conn, 'inbound_customer', user_id, state)


def _inbound_customer_for_user(path, user):
    user_id = _user_id(user)
    with closing(_connect(path)) as c:
        return _read_inbound_customer(c, user_id)


def _outbound_batch_selected(scope):
    scope = scope or {}
    return _int_or_none(scope.get('customer_id')) is not None and bool(_text(scope.get('inbound_date')))


def _outbound_state_from_row(row):
    state = _empty_outbound_customer()
    if not row:
        return state
    keys = row.keys()
    customer_id = _int_or_none(row['customer_id'])
    if customer_id is None:
        state['level'] = _text(row['level']) if 'level' in keys and _text(row['level']) in SCOPE_LEVELS else ''
        return state
    category = _text(row['category']) if 'category' in keys else ''
    if category not in GROUP_CATEGORIES:
        category = ''
    state.update(
        level=_text(row['level']) if 'level' in keys and _text(row['level']) in SCOPE_LEVELS else '',
        customer_id=customer_id,
        customer_name=_text(row['customer_name']),
        site_id=_text(row['site_id']) if 'site_id' in keys else '',
        site_name=_text(row['site_name']) if 'site_name' in keys else '',
        department=_text(row['department']) if 'department' in keys else '',
        inbound_date=_text(row['inbound_date']) if 'inbound_date' in keys else '',
        category=category,
    )
    return state


def _read_outbound_customer(conn, user_id):
    if user_id is None:
        return _empty_outbound_customer()
    row = conn.execute('SELECT * FROM outbound_customer WHERE user_id=?', (user_id,)).fetchone()
    return _outbound_state_from_row(row)


def _write_outbound_customer(conn, user_id, customer_id=None, customer_name='', state=None):
    if user_id is None:
        return
    if state is None:
        current = _read_outbound_customer(conn, user_id)
        current['customer_id'] = customer_id
        current['customer_name'] = customer_name if customer_id is not None else ''
        if customer_id is None:
            current = _empty_outbound_customer()
        state = current
    state = state or _empty_outbound_customer()
    customer_id = _int_or_none(state.get('customer_id'))
    category = _text(state.get('category'))
    if category not in GROUP_CATEGORIES:
        category = ''
    conn.execute(
        'INSERT INTO outbound_customer(user_id,customer_id,customer_name,level,site_id,site_name,department,inbound_date,category,updated_at) '
        'VALUES(?,?,?,?,?,?,?,?,?,?) '
        'ON CONFLICT(user_id) DO UPDATE SET customer_id=excluded.customer_id, '
        'customer_name=excluded.customer_name, level=excluded.level, site_id=excluded.site_id, '
        'site_name=excluded.site_name, department=excluded.department, inbound_date=excluded.inbound_date, '
        'category=excluded.category, updated_at=excluded.updated_at',
        (
            user_id,
            customer_id,
            _text(state.get('customer_name')) if customer_id is not None else '',
            state.get('level') if state.get('level') in SCOPE_LEVELS else '',
            _text(state.get('site_id')) if customer_id is not None else '',
            _text(state.get('site_name')) if customer_id is not None else '',
            _text(state.get('department')) if customer_id is not None else '',
            _text(state.get('inbound_date')) if customer_id is not None else '',
            category if customer_id is not None else '',
            _now(),
        ),
    )


def _outbound_customer_for_user(path, user):
    user_id = _user_id(user)
    with closing(_connect(path)) as c:
        return _read_outbound_customer(c, user_id)


def _refresh_customer_name(stock_path, state):
    state = dict(state or _empty_scope())
    customer_id = _int_or_none(state.get('customer_id'))
    if customer_id is None:
        refreshed = _empty_scope()
        refreshed['level'] = state.get('level') if state.get('level') in SCOPE_LEVELS else ''
        if 'category' in state:
            refreshed['category'] = state['category']
        return refreshed
    name = _stock_name(stock_path, 'customers', customer_id) if stock_path else ''
    state['customer_id'] = customer_id
    state['customer_name'] = name or _text(state.get('customer_name'))
    return state


def _assert_inbound_category(found, inbound_customer):
    chosen = (inbound_customer or {}).get('category')
    if chosen not in GROUP_CATEGORIES:
        return
    category = group_category(found.get('category')) or (
        found.get('category') if found.get('category') in GROUP_CATEGORIES else None
    )
    if category != chosen:
        raise ValueError(CATEGORY_MISMATCH)


def _scope_complete(scope):
    scope = scope or _empty_scope()
    level = scope.get('level') if scope.get('level') in SCOPE_LEVELS else ''
    if not level or _int_or_none(scope.get('customer_id')) is None:
        return False
    if level in ('site', 'department') and not _text(scope.get('site_id')):
        return False
    if level == 'department' and not _text(scope.get('department')):
        return False
    return True


def _inbound_range_undecided(scope):
    return _int_or_none((scope or {}).get('customer_id')) is None


def _inbound_record_level(scope, site=None):
    if _inbound_range_undecided(scope):
        return 'site' if site else 'customer'
    level = (scope or {}).get('level')
    return level if level in SCOPE_LEVELS else 'customer'


def _assert_scope_level(scope):
    level = (scope or {}).get('level')
    if level not in SCOPE_LEVELS:
        raise ValueError(NEED_SCOPE)


def _assert_scope(found, scope, require_complete_fields=True):
    _assert_scope_level(scope)
    customer_id = _int_or_none(found.get('customer_id'))
    if customer_id is None:
        raise ValueError(NEED_CUSTOMER)
    baseline_id = _int_or_none((scope or {}).get('customer_id'))
    if baseline_id is not None and customer_id != baseline_id:
        raise ValueError(RANGE_MISMATCH)
    level = scope.get('level')
    site_id = _text(found.get('site_id'))
    department = _text(found.get('department'))
    selected_site = _text((scope or {}).get('site_id'))
    selected_department = _text((scope or {}).get('department'))
    if level in ('site', 'department'):
        if require_complete_fields and not site_id:
            raise ValueError(RANGE_MISMATCH)
        if selected_site and site_id != selected_site:
            raise ValueError(RANGE_MISMATCH)
    if level == 'department':
        if require_complete_fields and not department:
            raise ValueError(RANGE_MISMATCH)
        if selected_department and (site_id != selected_site or department != selected_department):
            raise ValueError(RANGE_MISMATCH)


def _assert_inbound_customer(found, inbound_customer):
    _assert_scope(found, inbound_customer)


def _assert_outbound_customer(found, outbound_customer):
    _assert_scope(found, outbound_customer)


def _outbound_customer_selected(scope):
    return _int_or_none((scope or {}).get('customer_id')) is not None


def _fill_scope_from_found(scope, found, site=None, setting=''):
    scope = dict(scope or _empty_scope())
    if not _inbound_range_undecided(scope):
        return scope
    customer_id = _int_or_none(found.get('customer_id'))
    if customer_id is None:
        return scope
    if setting in INBOUND_SCOPE_SETTINGS:
        level = _effective_inbound_level(setting, found, site)
        scope['level'] = setting
        scope['customer_id'] = customer_id
        scope['customer_name'] = _text(found.get('customer_name'))
        scope['site_id'] = site['id'] if site and level in ('site', 'department') else ''
        scope['site_name'] = site['name'] if site and level in ('site', 'department') else ''
        scope['department'] = _text(found.get('department')) if level == 'department' else ''
        scope['locked'] = setting
        return scope
    scope['level'] = 'site' if site else 'customer'
    scope['customer_id'] = customer_id
    scope['customer_name'] = _text(found.get('customer_name'))
    scope['site_id'] = site['id'] if site else ''
    scope['site_name'] = site['name'] if site else ''
    scope['department'] = ''
    return scope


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
    if 'site_id' not in columns:
        conn.execute("ALTER TABLE records ADD COLUMN site_id TEXT NOT NULL DEFAULT ''")
    if 'department' not in columns:
        conn.execute("ALTER TABLE records ADD COLUMN department TEXT NOT NULL DEFAULT ''")
    if 'scope_level' not in columns:
        conn.execute("ALTER TABLE records ADD COLUMN scope_level TEXT NOT NULL DEFAULT ''")
    if 'category' not in columns:
        conn.execute("ALTER TABLE records ADD COLUMN category TEXT NOT NULL DEFAULT ''")
    if 'factory_flag_before' not in columns:
        conn.execute('ALTER TABLE records ADD COLUMN factory_flag_before TEXT')
    conn.execute('UPDATE records SET confirmed=0 WHERE confirmed IS NULL')


def _upgrade_scope_tables(conn):
    for table in ('inbound_customer', 'outbound_customer'):
        columns = _columns(conn, table)
        if 'level' not in columns:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN level TEXT NOT NULL DEFAULT ''")
        if 'site_id' not in columns:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN site_id TEXT NOT NULL DEFAULT ''")
        if 'site_name' not in columns:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN site_name TEXT NOT NULL DEFAULT ''")
        if 'department' not in columns:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN department TEXT NOT NULL DEFAULT ''")
        conn.execute(
            f"UPDATE {table} SET level='customer' WHERE customer_id IS NOT NULL AND (level IS NULL OR level='')"
        )
    if 'category' not in _columns(conn, 'inbound_customer'):
        conn.execute("ALTER TABLE inbound_customer ADD COLUMN category TEXT NOT NULL DEFAULT ''")


def _upgrade_confirmations(conn):
    columns = _columns(conn, 'confirmations')
    if not columns:
        return
    if 'site_id' not in columns:
        conn.execute("ALTER TABLE confirmations ADD COLUMN site_id TEXT NOT NULL DEFAULT ''")
    if 'site_name' not in columns:
        conn.execute("ALTER TABLE confirmations ADD COLUMN site_name TEXT NOT NULL DEFAULT ''")
    if 'department' not in columns:
        conn.execute("ALTER TABLE confirmations ADD COLUMN department TEXT NOT NULL DEFAULT ''")
    if 'inbound_date' not in columns:
        conn.execute("ALTER TABLE confirmations ADD COLUMN inbound_date TEXT NOT NULL DEFAULT ''")
    if 'category' not in columns:
        conn.execute("ALTER TABLE confirmations ADD COLUMN category TEXT NOT NULL DEFAULT ''")


def _upgrade_outbound_batch(conn):
    columns = _columns(conn, 'outbound_customer')
    if not columns:
        return
    if 'inbound_date' not in columns:
        conn.execute("ALTER TABLE outbound_customer ADD COLUMN inbound_date TEXT NOT NULL DEFAULT ''")
    if 'category' not in columns:
        conn.execute("ALTER TABLE outbound_customer ADD COLUMN category TEXT NOT NULL DEFAULT ''")


def _upgrade_factory_flags(conn):
    if 'page_set_at' not in _columns(conn, 'factory_flags'):
        conn.execute('ALTER TABLE factory_flags ADD COLUMN page_set_at TEXT')


def _upgrade_deleted_records(conn):
    columns = _columns(conn, 'deleted_records')
    if 'acted_at' not in columns:
        conn.execute('ALTER TABLE deleted_records ADD COLUMN acted_at TEXT')
    for name in ('action', 'site_name', 'department', 'wearer_name'):
        if name not in columns:
            conn.execute(f"ALTER TABLE deleted_records ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")
    conn.execute(
        'CREATE INDEX IF NOT EXISTS deleted_records_action ON deleted_records(action, acted_at, id)'
    )


def _upgrade_exchanges(conn):
    conn.executescript(
        '''CREATE TABLE IF NOT EXISTS exchanges(
          id INTEGER PRIMARY KEY,
          old_barcode TEXT NOT NULL,
          new_barcode TEXT NOT NULL DEFAULT '',
          customer_id INTEGER,
          customer_name TEXT NOT NULL DEFAULT '',
          site_id TEXT NOT NULL DEFAULT '',
          site_name TEXT NOT NULL DEFAULT '',
          department TEXT NOT NULL DEFAULT '',
          category TEXT NOT NULL DEFAULT '',
          wearer_id INTEGER,
          wearer_name TEXT NOT NULL DEFAULT '',
          customer_product_id INTEGER,
          product_name TEXT NOT NULL DEFAULT '',
          size TEXT NOT NULL DEFAULT '',
          inseam_cm TEXT NOT NULL DEFAULT '',
          contract_id INTEGER,
          accepted_at TEXT NOT NULL,
          user_id INTEGER,
          user_name TEXT NOT NULL DEFAULT '',
          page TEXT NOT NULL DEFAULT '',
          status TEXT NOT NULL DEFAULT '交換待ち',
          loan_id INTEGER,
          returned_date_before TEXT,
          unreturned_before INTEGER NOT NULL DEFAULT 0,
          returned_date_after TEXT NOT NULL DEFAULT '',
          unit_version_after INTEGER,
          loan_version_after INTEGER,
          confirmation_id INTEGER,
          replacement_shipped INTEGER NOT NULL DEFAULT 0,
          cancelled INTEGER NOT NULL DEFAULT 0,
          cancelled_at TEXT NOT NULL DEFAULT '',
          issued_at TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS exchanges_status ON exchanges(cancelled, status, customer_id, id);
        CREATE INDEX IF NOT EXISTS exchanges_old_barcode ON exchanges(old_barcode, cancelled, id);
        CREATE TABLE IF NOT EXISTS confirmation_exchanges(
          id INTEGER PRIMARY KEY,
          confirmation_id INTEGER NOT NULL,
          exchange_id INTEGER NOT NULL,
          old_barcode TEXT NOT NULL,
          new_barcode TEXT NOT NULL DEFAULT '',
          status TEXT NOT NULL DEFAULT '交換待ち'
        );
        CREATE INDEX IF NOT EXISTS confirmation_exchanges_confirmation ON confirmation_exchanges(confirmation_id, id);'''
    )
    columns = _columns(conn, 'confirmations')
    if columns and 'exchange_count' not in columns:
        conn.execute('ALTER TABLE confirmations ADD COLUMN exchange_count INTEGER NOT NULL DEFAULT 0')
    exchange_columns = _columns(conn, 'exchanges')
    if exchange_columns and 'replacement_shipped' not in exchange_columns:
        conn.execute('ALTER TABLE exchanges ADD COLUMN replacement_shipped INTEGER NOT NULL DEFAULT 0')


def _upgrade_scan_undo(conn):
    conn.execute(
        '''CREATE TABLE IF NOT EXISTS scan_undo(
          id INTEGER PRIMARY KEY,
          kind TEXT NOT NULL,
          barcode TEXT NOT NULL,
          acted_at TEXT NOT NULL,
          user_id INTEGER,
          user_name TEXT NOT NULL DEFAULT '',
          customer_id INTEGER,
          customer_name TEXT NOT NULL DEFAULT '',
          site_name TEXT NOT NULL DEFAULT '',
          department TEXT NOT NULL DEFAULT '',
          wearer_name TEXT NOT NULL DEFAULT '',
          product_name TEXT NOT NULL DEFAULT '',
          size TEXT NOT NULL DEFAULT '',
          inseam_cm TEXT NOT NULL DEFAULT '',
          discarded_on TEXT NOT NULL DEFAULT '',
          factory_flag TEXT NOT NULL DEFAULT '',
          deleted_record_id INTEGER,
          undone INTEGER NOT NULL DEFAULT 0,
          undone_at TEXT,
          before_json TEXT NOT NULL DEFAULT '{}'
        )'''
    )
    conn.execute('CREATE INDEX IF NOT EXISTS scan_undo_kind_acted ON scan_undo(kind, acted_at, id)')
    conn.execute('CREATE INDEX IF NOT EXISTS scan_undo_barcode ON scan_undo(barcode, id)')
    conn.execute(
        'CREATE INDEX IF NOT EXISTS scan_undo_kind_customer_acted ON scan_undo(kind, customer_id, acted_at, id)'
    )
    conn.execute(
        'CREATE INDEX IF NOT EXISTS deleted_records_action_customer ON deleted_records(action, customer_id, acted_at, id)'
    )


def _scan_undo_ready(conn):
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'scan_undo' not in tables or 'deleted_records' not in tables:
        return False
    indexes = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    needed = {
        'scan_undo_kind_acted',
        'scan_undo_barcode',
        'scan_undo_kind_customer_acted',
        'deleted_records_action_customer',
    }
    return needed <= indexes


def _upgrade_slip_overrides(conn):
    conn.execute(
        '''CREATE TABLE IF NOT EXISTS delivery_slip_overrides(
          delivery_date TEXT NOT NULL,
          customer_id INTEGER NOT NULL,
          scope_level TEXT NOT NULL,
          site_id TEXT NOT NULL DEFAULT '',
          department TEXT NOT NULL DEFAULT '',
          format TEXT NOT NULL,
          lines_json TEXT NOT NULL DEFAULT '[]',
          note TEXT NOT NULL DEFAULT '',
          updated_at TEXT NOT NULL,
          user_id INTEGER,
          user_name TEXT NOT NULL DEFAULT '',
          PRIMARY KEY(delivery_date, customer_id, scope_level, site_id, department, format)
        )'''
    )


def _upgrade_delivery_flags(conn, rental_path=None):
    conn.execute(
        '''CREATE TABLE IF NOT EXISTS customer_delivery_flags(
          customer_code TEXT PRIMARY KEY,
          factory_auth_code TEXT NOT NULL DEFAULT '',
          copy_flag INTEGER NOT NULL DEFAULT 0,
          customer_id INTEGER
        )'''
    )
    conn.execute(
        'CREATE INDEX IF NOT EXISTS customer_delivery_flags_customer ON customer_delivery_flags(customer_id)'
    )
    conn.execute(
        '''CREATE TABLE IF NOT EXISTS site_delivery_flags(
          customer_id INTEGER NOT NULL,
          site_id TEXT NOT NULL,
          factory_auth_code TEXT NOT NULL DEFAULT '',
          copy_flag INTEGER NOT NULL DEFAULT 0,
          PRIMARY KEY(customer_id, site_id)
        )'''
    )
    conn.execute(
        '''CREATE TABLE IF NOT EXISTS company_delivery_flags(
          customer_id INTEGER PRIMARY KEY,
          factory_auth_code TEXT NOT NULL DEFAULT '',
          copy_flag INTEGER NOT NULL DEFAULT 0
        )'''
    )
    columns = _columns(conn, 'confirmations')
    if columns and 'customer_code' not in columns:
        conn.execute("ALTER TABLE confirmations ADD COLUMN customer_code TEXT NOT NULL DEFAULT ''")
    if rental_path:
        _migrate_customer_flags_to_sites(conn, rental_path)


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


def _org_nodes(desk):
    if desk is None:
        return []
    try:
        import web_request_organizations as org
        return org.read(desk).get('nodes') or []
    except Exception:
        return []


def _site_name(desk, site_id):
    key = _text(site_id)
    if not key or desk is None:
        return ''
    for node in _org_nodes(desk):
        if str(node.get('id') or '') == key:
            return _text(node.get('name'))
    return ''


def _customer_site(desk, customer_id, site_id):
    ident = _int_or_none(customer_id)
    key = _text(site_id)
    if ident is None or not key:
        return None
    for node in _org_nodes(desk):
        if str(node.get('id') or '') != key:
            continue
        if node.get('kind') != 'site':
            continue
        if _int_or_none(node.get('customer_id')) != ident:
            continue
        return dict(id=key, name=_text(node.get('name')), customer_id=ident)
    return None


def _customer_has_sites(desk, customer_id):
    ident = _int_or_none(customer_id)
    if ident is None or desk is None:
        return False
    return any(
        node.get('kind') == 'site' and _int_or_none(node.get('customer_id')) == ident
        for node in _org_nodes(desk)
    )


def _customer_inbound_scope_setting(desk, customer_id):
    if desk is None or not _customer_has_sites(desk, customer_id):
        return ''
    for node in _org_nodes(desk):
        if node.get('kind') != 'company':
            continue
        if _int_or_none(node.get('customer_id')) != _int_or_none(customer_id):
            continue
        level = _text(node.get('inbound_scope_level'))
        return level if level in INBOUND_SCOPE_SETTINGS else ''
    return ''


def _with_inbound_lock(state, desk):
    next_state = dict(state or _empty_inbound_customer())
    setting = _customer_inbound_scope_setting(desk, next_state.get('customer_id'))
    next_state['locked'] = setting
    if setting and _int_or_none(next_state.get('customer_id')) is not None:
        next_state['level'] = setting
        if setting == 'site':
            next_state['department'] = ''
    return next_state


def _effective_inbound_level(setting, found, site=None):
    site_id = _text((site or {}).get('id')) or _text((found or {}).get('site_id'))
    department = _text((found or {}).get('department'))
    if setting == 'department':
        if site_id and department:
            return 'department'
        if site_id:
            return 'site'
        return 'customer'
    if setting == 'site':
        return 'site' if site_id else 'customer'
    return ''


def _assert_locked_inbound_item(found, scope, setting):
    if not setting:
        return
    customer_id = _int_or_none((found or {}).get('customer_id'))
    if customer_id is None:
        raise ValueError(NEED_CUSTOMER)
    baseline_id = _int_or_none((scope or {}).get('customer_id'))
    if baseline_id is not None and customer_id != baseline_id:
        raise ValueError(RANGE_MISMATCH)
    selected_site = _text((scope or {}).get('site_id'))
    selected_department = _text((scope or {}).get('department'))
    site_id = _text((found or {}).get('site_id'))
    department = _text((found or {}).get('department'))
    if selected_site and site_id != selected_site:
        raise ValueError(RANGE_MISMATCH)
    if selected_department and (site_id != selected_site or department != selected_department):
        raise ValueError(RANGE_MISMATCH)


def _assert_locked_inbound_ready(scope, setting):
    if not setting:
        return
    if (scope or {}).get('level') != setting:
        raise ValueError(LOCKED_INBOUND_SCOPE)


def _reject_locked_inbound_change(desk, customer_id, allowed=''):
    setting = _customer_inbound_scope_setting(desk, customer_id)
    if setting and setting != allowed:
        raise ValueError(LOCKED_INBOUND_SCOPE)
    return setting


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
    seen = set()
    for raw in barcodes or []:
        code = _text(raw)
        if code and code not in seen:
            seen.add(code)
            codes.append(code)
    if not codes or not rental_path:
        return {}
    conn = _readonly(rental_path)
    if conn is None:
        return {}
    found = {}
    try:
        for chunk in _chunks(codes):
            placeholders = ','.join('?' for _ in chunk)
            rows = conn.execute(
                f'SELECT * FROM units WHERE barcode IN ({placeholders})',
                tuple(chunk),
            ).fetchall()
            for row in rows:
                found[_text(row['barcode'])] = dict(row)
        return found
    except sqlite3.Error:
        return {}
    finally:
        conn.close()


def _barcode_site_department(rental_path, barcode):
    code = _text(barcode)
    if not code or not rental_path:
        return '', ''
    conn = _readonly(rental_path)
    if conn is None:
        return '', ''
    try:
        unit_row = conn.execute('SELECT id FROM units WHERE barcode=?', (code,)).fetchone()
        if not unit_row:
            return '', ''
        active = conn.execute(
            'SELECT wearer_id FROM loans WHERE unit_id=? AND returned_date IS NULL ORDER BY id DESC LIMIT 1',
            (unit_row['id'],),
        ).fetchone()
        if not active:
            return '', ''
        wearer = conn.execute(
            'SELECT site_id, department FROM wearers WHERE id=?',
            (active['wearer_id'],),
        ).fetchone()
        if not wearer:
            return '', ''
        return _text(wearer['site_id']), _text(wearer['department'])
    except sqlite3.Error:
        return '', ''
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
    found = _unit_customer_ids(rental_path, [code])
    return found.get(code)


def _unit_customer_ids(rental_path, barcodes):
    units = _units_by_barcodes(rental_path, barcodes)
    return {
        code: _int_or_none(unit.get('customer_id'))
        for code, unit in units.items()
    }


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
        deleted = int(unit.get('deleted') or 0) == 1
        if deleted:
            reasons.append(DELETED)
        else:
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
        site_id = _text(wearer.get('site_id') if wearer else '')
        department = _text(wearer.get('department') if wearer else '')
        return dict(
            barcode=unit.get('barcode') or code,
            customer_id=customer_id,
            customer_name=_stock_name(stock_path, 'customers', customer_id),
            wearer_name=wearer_name,
            product_name=_product_name(unit, stock_path),
            size=_text(unit.get('size')),
            site_id=site_id,
            site_name=_site_name(desk, site_id),
            department=department,
            reasons=reasons,
            unit_id=unit['id'],
            category=category,
            deleted=deleted,
            deleted_at=_text(unit.get('deleted_at')),
            unreturned=int(unit.get('unreturned') or 0),
            relabel_needed=int(unit.get('relabel_needed') or 0),
            status=_text(unit.get('status')),
            active_loan=bool(active),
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
        site_id=_text(row['site_id']) if 'site_id' in keys else '',
        department=_text(row['department']) if 'department' in keys else '',
        scope_level=_text(row['scope_level']) if 'scope_level' in keys else '',
        confirmed=bool(int(row['confirmed'] or 0)) if 'confirmed' in keys else False,
        confirmation_id=row['confirmation_id'] if 'confirmation_id' in keys else None,
        user_id=row['user_id'],
        user_name=row['user_name'],
        employee_code=_text(row['employee_code']) if 'employee_code' in keys else '',
        inbound_date=_text(row['inbound_date']) if 'inbound_date' in keys else '',
    )


def _date_only(value):
    text = _text(value)
    if len(text) >= 10 and text[4:5] == '-' and text[7:8] == '-':
        return text[:10]
    return ''


def _inbound_date_for_barcode(conn, barcode):
    row = _open_unconfirmed_inbound(conn, barcode)
    if not row:
        return ''
    return _date_only(row['recorded_at'])


def _inbound_dates_for_barcodes(conn, barcodes):
    codes = []
    seen = set()
    for raw in barcodes or []:
        code = _text(raw)
        if code and code not in seen:
            seen.add(code)
            codes.append(code)
    found = {}
    if not codes:
        return found
    for chunk in _chunks(codes):
        placeholders = ','.join('?' for _ in chunk)
        rows = conn.execute(
            "SELECT barcode, recorded_at FROM records "
            "WHERE cancelled=0 AND confirmed=0 AND direction='入荷' "
            f"AND barcode IN ({placeholders})",
            tuple(chunk),
        ).fetchall()
        for row in rows:
            code = _text(row['barcode'])
            if code not in found:
                found[code] = _date_only(row['recorded_at'])
    return found


def _wearer_history_fields(rental_path, barcode):
    code = _text(barcode)
    if not code:
        return dict(employee_code='', department='')
    return _wearer_history_fields_map(rental_path, [code]).get(
        code, dict(employee_code='', department='')
    )


def _wearer_history_fields_map(rental_path, barcodes):
    empty = dict(employee_code='', department='')
    codes = []
    seen = set()
    for raw in barcodes or []:
        code = _text(raw)
        if code and code not in seen:
            seen.add(code)
            codes.append(code)
    result = {code: dict(empty) for code in codes}
    if not codes or not rental_path:
        return result
    conn = _readonly(rental_path)
    if conn is None:
        return result
    try:
        units = {}
        for chunk in _chunks(codes):
            placeholders = ','.join('?' for _ in chunk)
            for row in conn.execute(
                f'SELECT id, barcode FROM units WHERE barcode IN ({placeholders})',
                tuple(chunk),
            ):
                units[int(row['id'])] = _text(row['barcode'])
        if not units:
            return result
        loans = {}
        unit_ids = list(units)
        for chunk in _chunks(unit_ids):
            placeholders = ','.join('?' for _ in chunk)
            for row in conn.execute(
                f'SELECT unit_id, wearer_id, id FROM loans '
                f'WHERE unit_id IN ({placeholders}) AND returned_date IS NULL '
                f'ORDER BY id DESC',
                tuple(chunk),
            ):
                unit_id = int(row['unit_id'])
                if unit_id not in loans:
                    loans[unit_id] = row['wearer_id']
        if not loans:
            return result
        wearers = {}
        wearer_ids = []
        seen_wearers = set()
        for wearer_id in loans.values():
            ident = _int_or_none(wearer_id)
            if ident is not None and ident not in seen_wearers:
                seen_wearers.add(ident)
                wearer_ids.append(ident)
        for chunk in _chunks(wearer_ids):
            placeholders = ','.join('?' for _ in chunk)
            for row in conn.execute(
                f'SELECT id, employee_code, department FROM wearers WHERE id IN ({placeholders})',
                tuple(chunk),
            ):
                keys = row.keys()
                wearers[int(row['id'])] = dict(
                    employee_code=_text(row['employee_code']) if 'employee_code' in keys else '',
                    department=_text(row['department']) if 'department' in keys else '',
                )
        for unit_id, barcode in units.items():
            wearer_id = _int_or_none(loans.get(unit_id))
            if wearer_id is None:
                continue
            found = wearers.get(wearer_id)
            if found:
                result[barcode] = dict(found)
        return result
    except sqlite3.Error:
        return result
    finally:
        conn.close()


def _with_history_fields(payload, rental_path, conn=None, path=None):
    if not payload:
        return payload
    updated = dict(payload)
    wearer = _wearer_history_fields(rental_path, updated.get('barcode'))
    updated['employee_code'] = wearer.get('employee_code') or _text(updated.get('employee_code'))
    if wearer.get('department'):
        updated['department'] = wearer['department']
    else:
        updated['department'] = _text(updated.get('department'))
    inbound_date = ''
    if updated.get('direction') == '出荷':
        if conn is not None:
            inbound_date = _inbound_date_for_barcode(conn, updated.get('barcode'))
        elif path:
            with closing(_connect(path)) as opened:
                inbound_date = _inbound_date_for_barcode(opened, updated.get('barcode'))
        else:
            inbound_date = _date_only(updated.get('inbound_date'))
    updated['inbound_date'] = inbound_date
    return updated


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
    payloads = [
        _record_payload(row)
        for row in _rows_with_display_names(rows, rental_path, stock_path, desk)
    ]
    wearers = _wearer_history_fields_map(rental_path, [item.get('barcode') for item in payloads])
    inbound_dates = _inbound_dates_for_barcodes(
        conn,
        [item.get('barcode') for item in payloads if item.get('direction') == '出荷'],
    )
    empty_wearer = dict(employee_code='', department='')
    items = []
    for payload in payloads:
        updated = dict(payload)
        wearer = wearers.get(_text(updated.get('barcode')), empty_wearer)
        updated['employee_code'] = wearer.get('employee_code') or _text(updated.get('employee_code'))
        if wearer.get('department'):
            updated['department'] = wearer['department']
        else:
            updated['department'] = _text(updated.get('department'))
        if updated.get('direction') == '出荷':
            updated['inbound_date'] = inbound_dates.get(_text(updated.get('barcode')), '')
        else:
            updated['inbound_date'] = ''
        items.append(updated)
    result = dict(rows=items)
    result.update(_counts(conn))
    return result


def history(path, rental_path=None, stock_path=None, desk=None):
    with closing(_connect(path)) as c:
        return history_from_conn(c, rental_path, stock_path, desk)


def _open_duplicate(conn, barcode, direction):
    return conn.execute(
        'SELECT * FROM records WHERE barcode=? AND direction=? AND cancelled=0 AND confirmed=0',
        (barcode, direction),
    ).fetchone()


def _insert_record(conn, user, found, kind, now, scope_level='', category=''):
    level = scope_level if scope_level in SCOPE_LEVELS else ''
    saved_category = _text(category) if kind in DIRECTIONS and _text(category) in GROUP_CATEGORIES else ''
    cur = conn.execute(
        'INSERT INTO records(barcode,direction,recorded_at,user_id,user_name,customer_id,customer_name,wearer_name,product_name,size,site_name,site_id,department,scope_level,category,cancelled,confirmed) '
        'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,0)',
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
            _text(found.get('site_id')),
            _text(found.get('department')),
            level if kind == '入荷' else '',
            saved_category,
        ),
    )
    return conn.execute('SELECT * FROM records WHERE id=?', (cur.lastrowid,)).fetchone()


def _duplicate_payload(conn, existing, group, inbound_customer, outbound_customer=None):
    payload = _record_payload(existing)
    payload.update(ok=True, stored=False, duplicate=True)
    payload.update(_counts(conn))
    payload.update(_session_payload(group, inbound_customer))
    if outbound_customer is not None:
        payload.update(_outbound_customer_payload(outbound_customer))
    return payload


def _stored_payload(conn, row, group, inbound_customer, outbound_customer=None):
    payload = _record_payload(row)
    payload.update(ok=True, stored=True, duplicate=False)
    payload.update(_counts(conn))
    payload.update(_session_payload(group, inbound_customer))
    if outbound_customer is not None:
        payload.update(_outbound_customer_payload(outbound_customer))
    return payload


def _set_inbound_customer_from_found(conn, user, found, inbound_customer, stock_path, site=None, setting=''):
    if not _inbound_range_undecided(inbound_customer):
        return inbound_customer
    if not _selectable_customer(stock_path, user, found.get('customer_id')):
        return inbound_customer
    user_id = _user_id(user)
    filled = _fill_scope_from_found(inbound_customer, found, site, setting)
    if filled != inbound_customer:
        _write_scope(conn, 'inbound_customer', user_id, filled)
        return _read_inbound_customer(conn, user_id)
    return inbound_customer


def _open_unconfirmed_inbound(conn, barcode):
    return conn.execute(
        "SELECT * FROM records WHERE barcode=? AND direction='入荷' AND cancelled=0 AND confirmed=0",
        (_text(barcode),),
    ).fetchone()


def _scope_from_inbound_record(row):
    if not row:
        return None
    keys = row.keys()
    level = _text(row['scope_level']) if 'scope_level' in keys else ''
    if level not in SCOPE_LEVELS:
        return None
    customer_id = _int_or_none(row['customer_id'] if 'customer_id' in keys else None)
    if customer_id is None:
        return None
    scope = _empty_scope()
    scope['level'] = level
    scope['customer_id'] = customer_id
    scope['customer_name'] = _text(row['customer_name'])
    if level in ('site', 'department'):
        site_id = _text(row['site_id']) if 'site_id' in keys else ''
        if not site_id:
            return None
        scope['site_id'] = site_id
        scope['site_name'] = _text(row['site_name'])
    if level == 'department':
        department = _text(row['department']) if 'department' in keys else ''
        if not department:
            return None
        scope['department'] = department
    if not _scope_complete(scope):
        return None
    return scope


def _scope_from_replacement_exchange(conn, found):
    code = _text((found or {}).get('barcode'))
    if not code:
        return None
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'exchanges' not in tables:
        return None
    exchange = conn.execute(
        "SELECT old_barcode FROM exchanges WHERE cancelled=0 AND status=? AND new_barcode=? "
        "AND IFNULL(replacement_shipped,0)=0 ORDER BY id DESC LIMIT 1",
        (EXCHANGE_ISSUED, code),
    ).fetchone()
    if not exchange:
        return None
    inbound = _open_unconfirmed_inbound(conn, exchange['old_barcode'])
    derived = _scope_from_inbound_record(inbound)
    if derived:
        return derived
    latest = conn.execute(
        "SELECT * FROM records WHERE barcode=? AND direction='入荷' AND cancelled=0 ORDER BY id DESC LIMIT 1",
        (_text(exchange['old_barcode']),),
    ).fetchone()
    return _scope_from_inbound_record(latest)


def _outbound_range_decided(scope):
    return _scope_complete(scope)


def _inbound_row_for_outbound_barcode(conn, barcode):
    inbound = _open_unconfirmed_inbound(conn, barcode)
    if inbound:
        return inbound
    code = _text(barcode)
    if not code:
        return None
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'exchanges' not in tables:
        return None
    exchange = conn.execute(
        "SELECT old_barcode FROM exchanges WHERE cancelled=0 AND status=? AND new_barcode=? "
        "AND IFNULL(replacement_shipped,0)=0 ORDER BY id DESC LIMIT 1",
        (EXCHANGE_ISSUED, code),
    ).fetchone()
    if not exchange:
        return None
    inbound = _open_unconfirmed_inbound(conn, exchange['old_barcode'])
    if inbound:
        return inbound
    return conn.execute(
        "SELECT * FROM records WHERE barcode=? AND direction='入荷' AND cancelled=0 ORDER BY id DESC LIMIT 1",
        (_text(exchange['old_barcode']),),
    ).fetchone()


def _batch_from_inbound_row(row, customer_id, customer_name=''):
    if not row:
        return None
    scope = _pending_inbound_scope(row)
    ident = _int_or_none(customer_id)
    if ident is None:
        ident = _int_or_none(row['customer_id'] if 'customer_id' in row.keys() else None)
    if ident is None:
        return None
    return dict(
        customer_id=ident,
        customer_name=_text(customer_name) or _text(row['customer_name']),
        inbound_date=_date_only(row['recorded_at']),
        site_id=scope['site_id'],
        site_name=scope['site_name'],
        department=scope['department'],
        category=scope['category'],
    )


def _batch_from_outbound_state(scope):
    if not _outbound_batch_selected(scope):
        return None
    return inbound_batch_from_mapping(dict(
        customer_id=scope.get('customer_id'),
        customer_name=scope.get('customer_name'),
        inbound_date=scope.get('inbound_date'),
        site_id=scope.get('site_id'),
        site_name=scope.get('site_name'),
        department=scope.get('department'),
        category=scope.get('category'),
    ))


def _batches_match(left, right):
    if not left or not right:
        return False
    return inbound_batch_key_from_mapping(left) == inbound_batch_key_from_mapping(right)


def _write_outbound_batch(conn, user_id, batch, customer_name=''):
    batch = inbound_batch_from_mapping(batch)
    state = _empty_outbound_customer()
    state['customer_id'] = batch['customer_id']
    state['customer_name'] = _text(customer_name) or batch['customer_name']
    state['site_id'] = batch['site_id']
    state['site_name'] = batch['site_name']
    state['department'] = batch['department']
    state['inbound_date'] = batch['inbound_date']
    state['category'] = batch['category']
    if batch['department']:
        state['level'] = 'department'
    elif batch['site_id']:
        state['level'] = 'site'
    else:
        state['level'] = 'customer'
    _write_outbound_customer(conn, user_id, state=state)
    return _read_outbound_customer(conn, user_id)


def _decide_outbound_range(conn, user_id, found, outbound_customer, rental_path=None):
    selected_id = _int_or_none((outbound_customer or {}).get('customer_id'))
    found_id = _int_or_none(found.get('customer_id'))
    if selected_id is not None and found_id is not None and found_id != selected_id:
        raise ValueError(RANGE_MISMATCH)
    inbound = _inbound_row_for_outbound_barcode(conn, found.get('barcode'))
    if not inbound:
        raise ValueError(NO_INBOUND_SCOPE)
    units = _units_for_rows(rental_path, [inbound])
    customer_id = _resolved_inbound_customer_id(inbound, units)
    if customer_id is None:
        customer_id = _int_or_none(found.get('customer_id'))
    selected_id = _int_or_none((outbound_customer or {}).get('customer_id'))
    found_id = _int_or_none(found.get('customer_id'))
    if selected_id is not None and found_id is not None and found_id != selected_id:
        raise ValueError(RANGE_MISMATCH)
    derived = _batch_from_inbound_row(inbound, customer_id, found.get('customer_name'))
    if not derived or not derived.get('inbound_date'):
        raise ValueError(NO_INBOUND_SCOPE)
    if selected_id is not None and derived['customer_id'] != selected_id:
        raise ValueError(RANGE_MISMATCH)
    selected_batch = _batch_from_outbound_state(outbound_customer)
    if selected_batch and not _batches_match(selected_batch, derived):
        raise ValueError(BATCH_MISMATCH)
    if selected_batch:
        return outbound_customer
    return _write_outbound_batch(conn, user_id, derived, found.get('customer_name'))


def _normalize_factory_flag(value):
    status = _text(value)
    return status if status in FACTORY_FLAG_STATES else FACTORY_FLAG_NONE


def _factory_flag_of(conn, barcode):
    row = conn.execute(
        'SELECT status FROM factory_flags WHERE barcode=?',
        (_text(barcode),),
    ).fetchone()
    if not row:
        return FACTORY_FLAG_NONE
    return _normalize_factory_flag(row['status'])


def _write_factory_flag(conn, barcode, status, product_name=''):
    code = _text(barcode)
    next_status = _normalize_factory_flag(status)
    name = _text(product_name)
    conn.execute(
        'INSERT INTO factory_flags(barcode, status, product_name, updated_at) VALUES(?,?,?,?) '
        'ON CONFLICT(barcode) DO UPDATE SET '
        'status=excluded.status, '
        "product_name=CASE WHEN excluded.product_name!='' THEN excluded.product_name ELSE factory_flags.product_name END, "
        'updated_at=excluded.updated_at',
        (code, next_status, name, _now()),
    )


def factory_flag_from_legacy_status(value):
    """識別コード控えの状態フラグを、工場フラグの表示名へ揃える。"""
    text = _text(value)
    if text in FACTORY_FLAG_STATES:
        return text
    if text in LEGACY_FACTORY_FLAG_BY_CODE:
        return LEGACY_FACTORY_FLAG_BY_CODE[text]
    try:
        number = float(text)
    except (TypeError, ValueError):
        return FACTORY_FLAG_NONE
    if number.is_integer():
        mapped = LEGACY_FACTORY_FLAG_BY_CODE.get(str(int(number)))
        if mapped:
            return mapped
    return FACTORY_FLAG_NONE


def sort_db_beside_rental(rental_path):
    return str(Path(rental_path).resolve().parent / 'cleaning_sort.sqlite3')


def _ensure_factory_flags_table(path):
    target = Path(path)
    if not target.exists():
        initialize(path)
        return
    with closing(_connect(path)) as c:
        row = c.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='factory_flags'"
        ).fetchone()
        if row:
            return
    initialize(path)


def seed_factory_flag_if_missing(path, barcode, status, product_name=''):
    """工場フラグがまだないバーコードだけ、指定した状態を保存する。"""
    code = _text(barcode)
    if not code:
        return False
    _ensure_factory_flags_table(path)
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        existing = conn.execute(
            'SELECT 1 FROM factory_flags WHERE barcode=?',
            (code,),
        ).fetchone()
        if existing:
            conn.execute('COMMIT')
            return False
        _write_factory_flag(conn, code, factory_flag_from_legacy_status(status), product_name)
        conn.execute('COMMIT')
        return True
    except Exception:
        try:
            conn.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def _legacy_status_from_payload(payload):
    if not payload:
        return ''
    if isinstance(payload, dict):
        data = payload
    else:
        try:
            data = json.loads(payload)
        except (TypeError, ValueError, json.JSONDecodeError):
            return ''
    if not isinstance(data, dict):
        return ''
    return data.get('状態フラグ', '')


def overwrite_factory_flags_for_import(conn, rows, user=None, schema=''):
    """識別コード取り込み用。指定バーコードの工場フラグを旧システムの状態で上書きする。

    呼び出し側が BEGIN 済みの接続を渡す。ファイルにないバーコードは触らない。
    起動時補完の「未保存だけ入れる」動きは変えない。
    """
    flags = _schema_table(schema, 'factory_flags')
    undo = _schema_table(schema, 'scan_undo')
    now = _now()
    changed = 0
    seen = set()
    for raw_barcode, legacy_status in rows or []:
        code = _text(raw_barcode)
        if not code or code in seen:
            continue
        seen.add(code)
        next_status = factory_flag_from_legacy_status(legacy_status)
        previous = conn.execute(
            'SELECT status, product_name, page_set_at FROM ' + flags + ' WHERE barcode=?',
            (code,),
        ).fetchone()
        current = _normalize_factory_flag(previous['status']) if previous else None
        if previous is not None and current == next_status:
            continue
        product_name = _text(previous['product_name']) if previous else ''
        page_set_at = previous['page_set_at'] if previous else None
        conn.execute(
            'INSERT INTO ' + flags + '(barcode, status, product_name, updated_at, page_set_at) VALUES(?,?,?,?,?) '
            'ON CONFLICT(barcode) DO UPDATE SET status=excluded.status, updated_at=excluded.updated_at',
            (code, next_status, product_name, now, page_set_at),
        )
        last_record = None
        try:
            last_record = conn.execute(
                'SELECT MAX(id) FROM ' + _schema_table(schema, 'records') + ' WHERE barcode=?',
                (code,),
            ).fetchone()
        except sqlite3.Error:
            last_record = None
        unit = None
        try:
            unit = conn.execute(
                'SELECT customer_id, size FROM units WHERE barcode=?',
                (code,),
            ).fetchone()
        except sqlite3.Error:
            unit = None
        conn.execute(
            'INSERT INTO ' + undo + '(kind,barcode,acted_at,user_id,user_name,customer_id,customer_name,site_name,department,'
            'wearer_name,product_name,size,inseam_cm,discarded_on,factory_flag,deleted_record_id,before_json) '
            'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
            (
                'factory',
                code,
                now,
                _user_id(user),
                _text(_user_field(user, 'name')) if user else '識別コード取込',
                _int_or_none(unit['customer_id']) if unit else None,
                '',
                '',
                '',
                '',
                product_name,
                _text(unit['size']) if unit else '',
                '',
                _today(),
                next_status,
                None,
                json.dumps(dict(
                    existed=bool(previous),
                    status=current if previous else FACTORY_FLAG_NONE,
                    product_name=product_name,
                    page_set_at=_text(page_set_at) if page_set_at else '',
                    last_record_id=_int_or_none(last_record[0]) if last_record else None,
                    after_status=next_status,
                    after_page_set_at=_text(page_set_at) if page_set_at else '',
                    source='idcode_import',
                ), ensure_ascii=False),
            ),
        )
        changed += 1
    return changed


def backfill_factory_flags_from_legacy(path, rental_path):
    """取り込み控えがあるバーコードのうち、工場フラグ未保存のものだけ控えの状態を入れる。"""
    if rental_path in (None, ''):
        return 0
    rental = Path(rental_path)
    if not rental.exists():
        return 0
    _ensure_factory_flags_table(path)
    try:
        rental_conn = sqlite3.connect(rental.resolve().as_uri() + '?mode=ro', uri=True, timeout=15)
    except sqlite3.Error:
        return 0
    rental_conn.row_factory = sqlite3.Row
    try:
        tables = {
            row[0]
            for row in rental_conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if 'units' not in tables or 'unit_legacy' not in tables:
            return 0
        rows = rental_conn.execute(
            'SELECT u.barcode, l.payload FROM units u JOIN unit_legacy l ON l.unit_id=u.id'
        ).fetchall()
    except sqlite3.Error:
        return 0
    finally:
        rental_conn.close()
    pending = []
    seen = set()
    for row in rows:
        barcode = _text(row['barcode'])
        if not barcode or barcode in seen:
            continue
        seen.add(barcode)
        pending.append((barcode, _legacy_status_from_payload(row['payload'])))
    if not pending:
        return 0
    with closing(_connect(path)) as c:
        existing = {
            _text(row['barcode'])
            for row in c.execute('SELECT barcode FROM factory_flags')
        }
    missing = [(barcode, status) for barcode, status in pending if barcode not in existing]
    if not missing:
        return 0
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        existing_now = {
            _text(row['barcode'])
            for row in conn.execute('SELECT barcode FROM factory_flags')
        }
        now = _now()
        saved = 0
        for barcode, status in missing:
            if barcode in existing_now:
                continue
            conn.execute(
                'INSERT INTO factory_flags(barcode, status, product_name, updated_at) VALUES(?,?,?,?)',
                (barcode, factory_flag_from_legacy_status(status), '', now),
            )
            existing_now.add(barcode)
            saved += 1
        conn.execute('COMMIT')
        return saved
    except Exception:
        try:
            conn.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def current_factory_flags_for_barcodes(path, rental_path, barcodes):
    """一覧表示用。工場フラグがあればその値、なければ控え、どちらもなければ履歴無し。"""
    codes = []
    seen = set()
    for raw in barcodes or []:
        code = _text(raw)
        if code and code not in seen:
            seen.add(code)
            codes.append(code)
    result = {code: FACTORY_FLAG_NONE for code in codes}
    if not codes:
        return result
    stored = {}
    sort_path = Path(path) if path not in (None, '') else None
    if sort_path and sort_path.exists():
        try:
            with closing(_connect(sort_path)) as c:
                tables = {
                    row[0]
                    for row in c.execute("SELECT name FROM sqlite_master WHERE type='table'")
                }
                if 'factory_flags' in tables:
                    placeholders = ','.join('?' for _ in codes)
                    for row in c.execute(
                        'SELECT barcode, status FROM factory_flags WHERE barcode IN (' + placeholders + ')',
                        codes,
                    ):
                        stored[_text(row['barcode'])] = _normalize_factory_flag(row['status'])
        except sqlite3.Error:
            stored = {}
    missing = [code for code in codes if code not in stored]
    legacy = {}
    if missing and rental_path not in (None, '') and Path(rental_path).exists():
        try:
            rental_conn = sqlite3.connect(
                Path(rental_path).resolve().as_uri() + '?mode=ro',
                uri=True,
                timeout=15,
            )
            rental_conn.row_factory = sqlite3.Row
            try:
                tables = {
                    row[0]
                    for row in rental_conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
                }
                if 'units' in tables and 'unit_legacy' in tables:
                    placeholders = ','.join('?' for _ in missing)
                    for row in rental_conn.execute(
                        'SELECT u.barcode, l.payload FROM units u '
                        'JOIN unit_legacy l ON l.unit_id=u.id '
                        'WHERE u.barcode IN (' + placeholders + ')',
                        missing,
                    ):
                        legacy[_text(row['barcode'])] = factory_flag_from_legacy_status(
                            _legacy_status_from_payload(row['payload'])
                        )
            finally:
                rental_conn.close()
        except sqlite3.Error:
            legacy = {}
    for code in codes:
        if code in stored:
            result[code] = stored[code]
        elif code in legacy:
            result[code] = legacy[code]
    return result


def _apply_factory_flag_on_new_record(conn, row, found):
    previous = _factory_flag_of(conn, row['barcode'])
    conn.execute(
        'UPDATE records SET factory_flag_before=? WHERE id=?',
        (previous, row['id']),
    )
    next_status = FACTORY_FLAG_INBOUND if row['direction'] == '入荷' else FACTORY_FLAG_CUSTOMER
    _write_factory_flag(
        conn,
        row['barcode'],
        next_status,
        (found or {}).get('product_name') or row['product_name'],
    )


def _restore_factory_flag_on_cancel(conn, row):
    keys = row.keys()
    previous = _normalize_factory_flag(row['factory_flag_before'] if 'factory_flag_before' in keys else '')
    current = _factory_flag_of(conn, row['barcode'])
    if row['direction'] == '入荷' and current == FACTORY_FLAG_INBOUND:
        _write_factory_flag(conn, row['barcode'], previous, row['product_name'])
    elif row['direction'] == '出荷' and current == FACTORY_FLAG_CUSTOMER:
        _write_factory_flag(conn, row['barcode'], previous, row['product_name'])


def _record_inbound(path, user, found, now=None, stock_path=None, desk=None):
    now = now or _now()
    user_id = _user_id(user)
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        group = _read_group_state(conn, user_id)
        inbound_customer = _read_inbound_customer(conn, user_id)
        undecided = _inbound_range_undecided(inbound_customer)
        setting = ''
        if undecided:
            if _int_or_none(found.get('customer_id')) is None:
                raise ValueError(NEED_CUSTOMER)
            setting = _customer_inbound_scope_setting(desk, found.get('customer_id'))
        else:
            setting = _customer_inbound_scope_setting(desk, inbound_customer.get('customer_id'))
            if setting:
                inbound_customer = _with_inbound_lock(inbound_customer, desk)
                _write_scope(conn, 'inbound_customer', user_id, inbound_customer)
                inbound_customer = _read_inbound_customer(conn, user_id)
                inbound_customer['locked'] = setting
                _assert_locked_inbound_ready(inbound_customer, setting)
                _assert_locked_inbound_item(found, inbound_customer, setting)
            else:
                _assert_inbound_customer(found, inbound_customer)
        _assert_inbound_category(found, inbound_customer)
        existing = _open_duplicate(conn, found['barcode'], '入荷')
        if existing:
            payload = _duplicate_payload(conn, existing, group, _with_inbound_lock(inbound_customer, desk))
            conn.execute('COMMIT')
            return payload
        site = None
        if undecided:
            site = _selectable_site(desk, user, found.get('customer_id'), found.get('site_id'))
        elif _text(inbound_customer.get('site_id')):
            site = dict(
                id=_text(inbound_customer.get('site_id')),
                name=_text(inbound_customer.get('site_name')),
            )
        elif setting:
            site = _selectable_site(desk, user, found.get('customer_id'), found.get('site_id'))
        if setting:
            record_level = _effective_inbound_level(setting, found, site)
        else:
            record_level = _inbound_record_level(inbound_customer, site)
        try:
            row = _insert_record(
                conn,
                user,
                found,
                '入荷',
                now,
                record_level,
                inbound_customer.get('category'),
            )
        except sqlite3.IntegrityError:
            existing = _open_duplicate(conn, found['barcode'], '入荷')
            if not existing:
                raise
            payload = _duplicate_payload(conn, existing, group, _with_inbound_lock(inbound_customer, desk))
            conn.execute('COMMIT')
            return payload
        _apply_factory_flag_on_new_record(conn, row, found)
        inbound_customer = _set_inbound_customer_from_found(
            conn, user, found, inbound_customer, stock_path, site, setting
        )
        payload = _stored_payload(conn, row, group, _with_inbound_lock(inbound_customer, desk))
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


def _record_outbound(path, user, found, now=None, rental_path=None):
    now = now or _now()
    user_id = _user_id(user)
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        group = _read_group_state(conn, user_id)
        inbound_customer = _read_inbound_customer(conn, user_id)
        outbound_customer = _read_outbound_customer(conn, user_id)
        outbound_customer = _decide_outbound_range(conn, user_id, found, outbound_customer, rental_path)
        existing = _open_duplicate(conn, found['barcode'], '出荷')
        if existing:
            payload = _duplicate_payload(conn, existing, group, inbound_customer, outbound_customer)
            conn.execute('COMMIT')
            return payload
        try:
            row = _insert_record(conn, user, found, '出荷', now, category=found.get('category') or '')
        except sqlite3.IntegrityError:
            existing = _open_duplicate(conn, found['barcode'], '出荷')
            if not existing:
                raise
            payload = _duplicate_payload(conn, existing, group, inbound_customer, outbound_customer)
            conn.execute('COMMIT')
            return payload
        _apply_factory_flag_on_new_record(conn, row, found)
        payload = _stored_payload(conn, row, group, inbound_customer, outbound_customer)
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


def _needs_unreturned_return(found):
    reasons = found.get('reasons') or []
    return UNRETURNED in reasons and RETURNED not in reasons


def _needs_exchange_hold_return(rental_path, found):
    if not found or found.get('deleted'):
        return False
    reasons = found.get('reasons') or []
    if RETURNED in reasons or UNRETURNED in reasons:
        return False
    try:
        import web_request_rental_status as rental_status
        rental_status.ensure_holds(rental_path)
        conn = _readonly_rental(rental_path)
        if conn is None:
            return False
        try:
            return rental_status.has_hold(conn, barcode=found.get('barcode'))
        finally:
            conn.close()
    except Exception:
        return False


def _readonly_rental(path):
    target = Path(path) if path not in (None, '') else None
    if target is None or not target.exists():
        return None
    conn = sqlite3.connect(target.resolve().as_uri() + '?mode=ro', uri=True, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def _complete_exchange_hold_return(rental_path, barcode, user):
    """未返却（交換）のバーコードが入荷・返却で読まれたら、貸与を返却済みにする。"""
    code = _text(barcode)
    if not code:
        raise ValueError(RETURN_FAILED)
    today = _today()
    now = datetime.now().isoformat(timespec='seconds')
    conn = _rental_write(rental_path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        unit_row = conn.execute('SELECT * FROM units WHERE barcode=?', (code,)).fetchone()
        if not unit_row:
            raise ValueError(RETURN_FAILED)
        unit = dict(unit_row)
        loan_row = conn.execute(
            'SELECT * FROM loans WHERE unit_id=? AND returned_date IS NULL ORDER BY id DESC LIMIT 1',
            (unit['id'],),
        ).fetchone()
        if not loan_row:
            raise ValueError(RETURN_FAILED)
        loan = dict(loan_row)
        issued = _text(loan.get('issued_date'))
        if issued and today < issued:
            raise ValueError(RETURN_FAILED)
        conn.execute(
            'UPDATE loans SET returned_date=?,return_notes=?,version=version+1,updated_at=? WHERE id=? AND returned_date IS NULL',
            (today, '未返却（交換）', now, loan['id']),
        )
        try:
            import web_request_rental_status as rental_status
            rental_status.clear_hold_for_unit(conn, unit['id'])
        except Exception:
            pass
        relation = _text(loan.get('relation_type')) or '貸与'
        _emit_rental_event(
            conn,
            loan.get('customer_id') or unit.get('customer_id'),
            unit['id'],
            '着用解除' if relation == '着用登録' else '返却',
            user,
            dict(loan_id=loan['id'], wearer_id=loan.get('wearer_id'), date=today, notes='未返却（交換）'),
        )
        conn.execute('COMMIT')
    except Exception:
        try:
            conn.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def _rental_write(path):
    if path in (None, ''):
        raise ValueError(RETURN_FAILED)
    target = Path(path)
    if not target.exists():
        raise ValueError(RETURN_FAILED)
    conn = sqlite3.connect(target, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    return conn


def _emit_rental_event(conn, customer_id, unit_id, action, user, payload):
    try:
        conn.execute(
            'INSERT INTO events(customer_id,entity,entity_id,action,actor,at,payload) VALUES(?,?,?,?,?,?,?)',
            (
                customer_id,
                'unit',
                unit_id,
                action,
                _text(_user_field(user, 'name')),
                datetime.now().isoformat(timespec='seconds'),
                json.dumps(payload, ensure_ascii=False),
            ),
        )
    except sqlite3.Error:
        pass


def _complete_unreturned_return(rental_path, barcode, user):
    code = _text(barcode)
    if not code:
        raise ValueError(RETURN_FAILED)
    today = _today()
    now = datetime.now().isoformat(timespec='seconds')
    conn = _rental_write(rental_path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        unit_row = conn.execute('SELECT * FROM units WHERE barcode=?', (code,)).fetchone()
        if not unit_row:
            raise ValueError(RETURN_FAILED)
        unit = dict(unit_row)
        if int(unit.get('unreturned') or 0) != 1:
            raise ValueError(RETURN_FAILED)
        loan_row = conn.execute(
            'SELECT * FROM loans WHERE unit_id=? AND returned_date IS NULL ORDER BY id DESC LIMIT 1',
            (unit['id'],),
        ).fetchone()
        if not loan_row:
            raise ValueError(RETURN_FAILED)
        loan = dict(loan_row)
        issued = _text(loan.get('issued_date'))
        if issued and today < issued:
            raise ValueError(RETURN_FAILED)
        status_before = unit.get('status')
        relabel_before = int(unit.get('relabel_needed') or 0)
        conn.execute(
            'UPDATE loans SET returned_date=?,return_notes=?,version=version+1,updated_at=? WHERE id=? AND returned_date IS NULL',
            (today, '', now, loan['id']),
        )
        conn.execute(
            'UPDATE units SET unreturned=0,version=version+1,updated_at=? WHERE id=?',
            (now, unit['id']),
        )
        try:
            import web_request_rental_status as rental_status
            rental_status.clear_hold_for_unit(conn, unit['id'])
        except Exception:
            pass
        relation = _text(loan.get('relation_type')) or '貸与'
        _emit_rental_event(
            conn,
            loan.get('customer_id') or unit.get('customer_id'),
            unit['id'],
            '着用解除' if relation == '着用登録' else '返却',
            user,
            dict(loan_id=loan['id'], wearer_id=loan.get('wearer_id'), date=today, notes=''),
        )
        after_unit = dict(conn.execute('SELECT * FROM units WHERE id=?', (unit['id'],)).fetchone())
        after_loan = dict(conn.execute('SELECT * FROM loans WHERE id=?', (loan['id'],)).fetchone())
        active = conn.execute(
            'SELECT id FROM loans WHERE unit_id=? AND returned_date IS NULL LIMIT 1',
            (unit['id'],),
        ).fetchone()
        if (
            int(after_unit.get('unreturned') or 0) != 0
            or not _text(after_loan.get('returned_date'))
            or after_loan.get('returned_date') != today
            or active
            or after_unit.get('status') != status_before
            or int(after_unit.get('relabel_needed') or 0) != relabel_before
        ):
            raise ValueError(RETURN_FAILED)
        conn.execute('COMMIT')
    except Exception:
        try:
            conn.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def record(path, rental_path, stock_path, desk, user, direction, barcode, recorded_date=None):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    kind = _text(direction)
    if kind not in DIRECTIONS:
        raise ValueError('入荷か出荷を選んでください。')
    found = lookup_barcode(rental_path, stock_path, desk, barcode)
    if not found:
        raise ValueError(NOT_FOUND)
    if found.get('deleted'):
        raise ValueError(DELETED)
    if _needs_unreturned_return(found):
        try:
            _complete_unreturned_return(rental_path, found['barcode'], user)
        except ValueError as err:
            if str(err) == RETURN_FAILED:
                raise
            raise ValueError(RETURN_FAILED) from err
        except Exception as err:
            raise ValueError(RETURN_FAILED) from err
        after = lookup_barcode(rental_path, stock_path, desk, found['barcode'])
        after_reasons = (after or {}).get('reasons') or []
        if not after or UNRETURNED in after_reasons or RETURNED not in after_reasons:
            raise ValueError(RETURN_FAILED)
        raise ValueError(PULL_OR_DISCARD)
    exchange_hold = kind == '入荷' and _needs_exchange_hold_return(rental_path, found)
    if found['reasons']:
        raise ValueError('\n'.join(found['reasons']))
    now = _recorded_at(recorded_date)
    if kind == '入荷':
        payload = _record_inbound(path, user, found, now, stock_path, desk)
    else:
        payload = _record_outbound(path, user, found, now, rental_path)
    if exchange_hold:
        try:
            _complete_exchange_hold_return(rental_path, found['barcode'], user)
        except ValueError as err:
            if str(err) == RETURN_FAILED:
                raise
            raise ValueError(RETURN_FAILED) from err
        except Exception as err:
            raise ValueError(RETURN_FAILED) from err
        after = lookup_barcode(rental_path, stock_path, desk, found['barcode'])
        after_reasons = (after or {}).get('reasons') or []
        if not after or RETURNED not in after_reasons:
            raise ValueError(RETURN_FAILED)
    return _with_history_fields(
        _payload_with_display_name(payload, rental_path, stock_path, desk),
        rental_path,
        path=path,
    )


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


def inbound_customer_state(path, user, stock_path=None, desk=None):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    inbound_customer = _with_inbound_lock(
        _refresh_customer_name(stock_path, _inbound_customer_for_user(path, user)),
        desk,
    )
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


def _selectable_customer(stock_path, user, customer_id):
    if not can_open(user):
        return None
    return _stock_customer(stock_path, customer_id)


def _selectable_site(desk, user, customer_id, site_id):
    if not can_open(user):
        return None
    return _customer_site(desk, customer_id, site_id)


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


def _require_scope_level(scope):
    if (scope or {}).get('level') not in SCOPE_LEVELS:
        raise ValueError(NEED_SCOPE)


def _clear_scope_range(scope):
    cleared = dict(scope or _empty_scope())
    cleared['level'] = ''
    cleared['customer_id'] = None
    cleared['customer_name'] = ''
    cleared['site_id'] = ''
    cleared['site_name'] = ''
    cleared['department'] = ''
    return cleared


def _retarget_scope_level(scope, chosen):
    next_scope = dict(scope or _empty_scope())
    current = next_scope.get('level') if next_scope.get('level') in SCOPE_LEVELS else ''
    if current == chosen:
        return next_scope
    next_scope['level'] = chosen
    if chosen == 'customer':
        next_scope['site_id'] = ''
        next_scope['site_name'] = ''
        next_scope['department'] = ''
    elif chosen == 'site':
        next_scope['department'] = ''
    return next_scope


def set_inbound_level(path, user, level, stock_path=None, desk=None):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    user_id = _user_id(user)
    if user_id is None:
        raise ValueError('利用者を確認してください。')
    chosen = _text(level)
    if chosen not in SCOPE_LEVELS:
        raise ValueError(NEED_SCOPE)
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        group = _read_group_state(conn, user_id)
        current = _read_inbound_customer(conn, user_id)
        _reject_locked_inbound_change(desk, current.get('customer_id'), chosen)
        inbound_customer = _retarget_scope_level(current, chosen)
        _write_scope(conn, 'inbound_customer', user_id, inbound_customer)
        inbound_customer = _with_inbound_lock(
            _refresh_customer_name(stock_path, _read_inbound_customer(conn, user_id)),
            desk,
        )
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


def select_inbound_customer(path, user, customer_id, stock_path, desk=None):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    user_id = _user_id(user)
    if user_id is None:
        raise ValueError('利用者を確認してください。')
    found = _selectable_customer(stock_path, user, customer_id)
    if not found:
        raise ValueError('顧客を確認してください。')
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        group = _read_group_state(conn, user_id)
        inbound_customer = _read_inbound_customer(conn, user_id)
        setting = _customer_inbound_scope_setting(desk, found['id'])
        inbound_customer['level'] = setting or 'customer'
        inbound_customer['customer_id'] = found['id']
        inbound_customer['customer_name'] = found['name']
        inbound_customer['site_id'] = ''
        inbound_customer['site_name'] = ''
        inbound_customer['department'] = ''
        _write_scope(conn, 'inbound_customer', user_id, inbound_customer)
        inbound_customer = _with_inbound_lock(_read_inbound_customer(conn, user_id), desk)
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


def select_inbound_site(path, user, site_id, stock_path, desk):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    user_id = _user_id(user)
    if user_id is None:
        raise ValueError('利用者を確認してください。')
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        group = _read_group_state(conn, user_id)
        inbound_customer = _read_inbound_customer(conn, user_id)
        if inbound_customer.get('customer_id') is None:
            raise ValueError('顧客を選んでください。')
        found = _selectable_site(desk, user, inbound_customer['customer_id'], site_id)
        if not found:
            raise ValueError('拠点を確認してください。')
        setting = _customer_inbound_scope_setting(desk, inbound_customer['customer_id'])
        inbound_customer['level'] = setting or 'site'
        inbound_customer['site_id'] = found['id']
        inbound_customer['site_name'] = found['name']
        inbound_customer['department'] = ''
        _write_scope(conn, 'inbound_customer', user_id, inbound_customer)
        inbound_customer = _with_inbound_lock(
            _refresh_customer_name(stock_path, _read_inbound_customer(conn, user_id)),
            desk,
        )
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


def select_inbound_department(path, user, department, stock_path, desk, rental_path):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    user_id = _user_id(user)
    if user_id is None:
        raise ValueError('利用者を確認してください。')
    chosen = _text(department)
    if not chosen:
        raise ValueError('部署を確認してください。')
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        group = _read_group_state(conn, user_id)
        inbound_customer = _read_inbound_customer(conn, user_id)
        if inbound_customer.get('customer_id') is None or not _text(inbound_customer.get('site_id')):
            raise ValueError('拠点を選んでください。')
        allowed = {
            row['name']
            for row in list_departments(desk, rental_path, user, inbound_customer['customer_id'], inbound_customer['site_id'])['departments']
        }
        if chosen not in allowed:
            raise ValueError('部署を確認してください。')
        setting = _customer_inbound_scope_setting(desk, inbound_customer['customer_id'])
        if setting == 'site':
            raise ValueError(LOCKED_INBOUND_SCOPE)
        inbound_customer['level'] = 'department'
        inbound_customer['department'] = chosen
        _write_scope(conn, 'inbound_customer', user_id, inbound_customer)
        inbound_customer = _with_inbound_lock(
            _refresh_customer_name(stock_path, _read_inbound_customer(conn, user_id)),
            desk,
        )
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


def set_outbound_level(path, user, level, stock_path=None):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    user_id = _user_id(user)
    if user_id is None:
        raise ValueError('利用者を確認してください。')
    chosen = _text(level)
    if chosen not in SCOPE_LEVELS:
        raise ValueError(NEED_SCOPE)
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        outbound_customer = _retarget_scope_level(_read_outbound_customer(conn, user_id), chosen)
        _write_scope(conn, 'outbound_customer', user_id, outbound_customer)
        outbound_customer = _refresh_customer_name(stock_path, _read_outbound_customer(conn, user_id))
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


def select_outbound_customer(path, user, customer_id, stock_path, rental_path=None):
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
        batches = _unconfirmed_inbound_batches(conn, user, rental_path, stock_path, customer_id=found['id'])
        if len(batches) == 1:
            outbound_customer = _write_outbound_batch(conn, user_id, batches[0], found['name'])
        else:
            outbound_customer = _empty_outbound_customer()
            outbound_customer['customer_id'] = found['id']
            outbound_customer['customer_name'] = found['name']
            _write_outbound_customer(conn, user_id, state=outbound_customer)
            outbound_customer = _read_outbound_customer(conn, user_id)
        conn.execute('COMMIT')
        payload = _outbound_customer_payload(outbound_customer)
        payload['matching_batch_count'] = len(batches)
        return payload
    except Exception:
        try:
            conn.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def select_outbound_site(path, user, site_id, stock_path, desk):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    user_id = _user_id(user)
    if user_id is None:
        raise ValueError('利用者を確認してください。')
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        outbound_customer = _read_outbound_customer(conn, user_id)
        _require_scope_level(outbound_customer)
        if outbound_customer.get('level') not in ('site', 'department'):
            raise ValueError('拠点を選べる範囲ではありません。')
        if outbound_customer.get('customer_id') is None:
            raise ValueError('顧客を選んでください。')
        found = _customer_site(desk, outbound_customer['customer_id'], site_id)
        if not found:
            raise ValueError('拠点を確認してください。')
        outbound_customer['site_id'] = found['id']
        outbound_customer['site_name'] = found['name']
        outbound_customer['department'] = ''
        _write_scope(conn, 'outbound_customer', user_id, outbound_customer)
        outbound_customer = _refresh_customer_name(stock_path, _read_outbound_customer(conn, user_id))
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


def select_outbound_department(path, user, department, stock_path, desk, rental_path):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    user_id = _user_id(user)
    if user_id is None:
        raise ValueError('利用者を確認してください。')
    chosen = _text(department)
    if not chosen:
        raise ValueError('部署を確認してください。')
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        outbound_customer = _read_outbound_customer(conn, user_id)
        _require_scope_level(outbound_customer)
        if outbound_customer.get('level') != 'department':
            raise ValueError('部署を選べる範囲ではありません。')
        if outbound_customer.get('customer_id') is None or not _text(outbound_customer.get('site_id')):
            raise ValueError('拠点を選んでください。')
        allowed = {
            row['name']
            for row in list_departments(desk, rental_path, user, outbound_customer['customer_id'], outbound_customer['site_id'])['departments']
        }
        if chosen not in allowed:
            raise ValueError('部署を確認してください。')
        outbound_customer['department'] = chosen
        _write_scope(conn, 'outbound_customer', user_id, outbound_customer)
        outbound_customer = _refresh_customer_name(stock_path, _read_outbound_customer(conn, user_id))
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


def select_outbound_batch(path, user, batch, stock_path=None, rental_path=None):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    user_id = _user_id(user)
    if user_id is None:
        raise ValueError('利用者を確認してください。')
    wanted = inbound_batch_from_mapping(batch)
    if wanted['customer_id'] is None or not wanted['inbound_date']:
        raise ValueError(NEED_BATCH)
    found = _stock_customer(stock_path, wanted['customer_id']) if stock_path else None
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        batches = _unconfirmed_inbound_batches(conn, user, rental_path, stock_path)
        match = next((item for item in batches if inbound_batch_key_from_mapping(item) == inbound_batch_key_from_mapping(wanted)), None)
        if not match:
            raise ValueError(BATCH_MISSING)
        outbound_customer = _write_outbound_batch(conn, user_id, match, (found or {}).get('name') or match.get('customer_name'))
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
        outbound_customer = _empty_outbound_customer()
        _write_outbound_customer(conn, user_id, state=outbound_customer)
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
        inbound_customer = _clear_scope_range(_read_inbound_customer(conn, user_id))
        _write_scope(conn, 'inbound_customer', user_id, inbound_customer)
        _write_inbound_category(conn, user_id, '')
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


def select_inbound_category(path, user, category, stock_path=None, desk=None):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    user_id = _user_id(user)
    if user_id is None:
        raise ValueError('利用者を確認してください。')
    chosen = _text(category)
    if chosen == 'すべて':
        chosen = ''
    if chosen and chosen not in GROUP_CATEGORIES:
        raise ValueError('区分を確認してください。')
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        group = _read_group_state(conn, user_id)
        _write_inbound_category(conn, user_id, chosen)
        inbound_customer = _with_inbound_lock(
            _refresh_customer_name(stock_path, _read_inbound_customer(conn, user_id)),
            desk,
        )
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


def clear_inbound_department(path, user, stock_path=None, desk=None):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    user_id = _user_id(user)
    if user_id is None:
        raise ValueError('利用者を確認してください。')
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        group = _read_group_state(conn, user_id)
        inbound_customer = _read_inbound_customer(conn, user_id)
        if not _text(inbound_customer.get('department')):
            raise ValueError('部署が選ばれていません。')
        _reject_locked_inbound_change(desk, inbound_customer.get('customer_id'), 'site')
        inbound_customer['department'] = ''
        inbound_customer['level'] = 'site'
        _write_scope(conn, 'inbound_customer', user_id, inbound_customer)
        inbound_customer = _with_inbound_lock(
            _refresh_customer_name(stock_path, _read_inbound_customer(conn, user_id)),
            desk,
        )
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


def clear_inbound_site(path, user, stock_path=None, desk=None):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    user_id = _user_id(user)
    if user_id is None:
        raise ValueError('利用者を確認してください。')
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        group = _read_group_state(conn, user_id)
        inbound_customer = _read_inbound_customer(conn, user_id)
        if inbound_customer.get('customer_id') is None or not _text(inbound_customer.get('site_id')):
            raise ValueError('拠点が選ばれていません。')
        _reject_locked_inbound_change(desk, inbound_customer.get('customer_id'))
        inbound_customer['site_id'] = ''
        inbound_customer['site_name'] = ''
        inbound_customer['department'] = ''
        inbound_customer['level'] = 'customer'
        _write_scope(conn, 'inbound_customer', user_id, inbound_customer)
        inbound_customer = _with_inbound_lock(
            _refresh_customer_name(stock_path, _read_inbound_customer(conn, user_id)),
            desk,
        )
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


def list_sites(desk, user, customer_id):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    ident = _int_or_none(customer_id)
    if ident is None:
        return dict(sites=[])
    sites = []
    for node in _org_nodes(desk):
        if node.get('kind') != 'site':
            continue
        if _int_or_none(node.get('customer_id')) != ident:
            continue
        site_id = _text(node.get('id'))
        if not site_id:
            continue
        sites.append(dict(id=site_id, name=_text(node.get('name'))))
    sites.sort(key=lambda row: (row['name'], row['id']))
    return dict(sites=sites)


def list_departments(desk, rental_path, user, customer_id, site_id):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    ident = _int_or_none(customer_id)
    site_key = _text(site_id)
    if ident is None or not site_key:
        return dict(departments=[])
    names = []
    seen = set()
    try:
        from rental_management.service import customer_department_orders
        orders = customer_department_orders(desk, ident)
        for name in (orders.get('sites') or {}).get(site_key) or orders.get('all') or []:
            label = _text(name)
            if label and label not in seen:
                seen.add(label)
                names.append(label)
    except Exception:
        pass
    conn = _readonly(rental_path)
    if conn is not None:
        try:
            rows = conn.execute(
                'SELECT DISTINCT department FROM wearers WHERE customer_id=? AND site_id=? ORDER BY department',
                (ident, site_key),
            ).fetchall()
            extras = []
            for row in rows:
                label = _text(row['department'])
                if label and label not in seen:
                    seen.add(label)
                    extras.append(label)
            names.extend(sorted(extras))
        except sqlite3.Error:
            pass
        finally:
            conn.close()
    return dict(departments=[dict(name=name) for name in names])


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
        _restore_factory_flag_on_cancel(conn, row)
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


def _resolved_customer_ids_for_rows(rows, rental_path):
    units = _unit_customer_ids(rental_path, [row['barcode'] for row in rows]) if rental_path else {}
    resolved = {}
    for row in rows:
        current = units.get(_text(row['barcode'])) if rental_path else None
        if current is None:
            current = _int_or_none(row['customer_id'] if 'customer_id' in row.keys() else None)
        resolved[row['id']] = current
    return resolved


def _open_records(conn, customer_id, rental_path=None):
    rows = conn.execute(
        'SELECT * FROM records WHERE cancelled=0 AND confirmed=0 ORDER BY id'
    ).fetchall()
    resolved_ids = _resolved_customer_ids_for_rows(rows, rental_path)
    matched = []
    for row in rows:
        resolved = resolved_ids.get(row['id'])
        if resolved is None:
            continue
        if rental_path and _int_or_none(row['customer_id']) != resolved:
            conn.execute('UPDATE records SET customer_id=? WHERE id=?', (resolved, row['id']))
        if resolved == customer_id:
            matched.append(row)
    return matched


def _exchange_rows_for_match(conn, customer_id):
    if 'exchanges' not in {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}:
        return []
    return [
        dict(row)
        for row in conn.execute(
            "SELECT * FROM exchanges WHERE cancelled=0 AND customer_id=? AND status IN (?, ?) "
            "AND IFNULL(replacement_shipped,0)=0 ORDER BY id",
            (customer_id, EXCHANGE_PENDING, EXCHANGE_ISSUED),
        )
    ]


def _exchange_rows_for_match_by_customer(conn):
    if 'exchanges' not in {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}:
        return {}
    grouped = {}
    for row in conn.execute(
        "SELECT * FROM exchanges WHERE cancelled=0 AND status IN (?, ?) "
        "AND IFNULL(replacement_shipped,0)=0 ORDER BY id",
        (EXCHANGE_PENDING, EXCHANGE_ISSUED),
    ):
        grouped.setdefault(_int_or_none(row['customer_id']), []).append(dict(row))
    return grouped


def _adjust_barcodes_for_exchanges(inbound, outbound, exchanges):
    inbound_left = list(inbound)
    outbound_left = list(outbound)
    adjusted = False

    def remove_one(items, code):
        try:
            items.remove(code)
            return True
        except ValueError:
            return False

    for exchange in exchanges or []:
        old = _text(exchange.get('old_barcode'))
        new = _text(exchange.get('new_barcode'))
        if old and old in inbound_left and old not in outbound_left:
            if remove_one(inbound_left, old):
                adjusted = True
            if new and new in outbound_left and new not in inbound_left:
                remove_one(outbound_left, new)
        elif new and new in outbound_left and new not in inbound_left and old not in inbound_left:
            if remove_one(outbound_left, new):
                adjusted = True
    return inbound_left, outbound_left, adjusted


def _matched_after_exchanges(inbound, outbound, exchanges):
    adjusted_in, adjusted_out, adjusted = _adjust_barcodes_for_exchanges(inbound, outbound, exchanges)
    if Counter(adjusted_in) == Counter(adjusted_out) and (bool(adjusted_in) or adjusted):
        return True
    return bool(inbound) and Counter(inbound) == Counter(outbound) and not adjusted


def _match_from_rows(customer_id, customer_name, rows, exchanges=None):
    inbound = [row['barcode'] for row in rows if row['direction'] == '入荷']
    outbound = [row['barcode'] for row in rows if row['direction'] == '出荷']
    inbound.sort()
    outbound.sort()
    matched = _matched_after_exchanges(inbound, outbound, exchanges)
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


def match_customers(path, rental_path=None, stock_path=None, desk=None):
    """未確定の入荷・出荷を顧客IDごとに突き合わせる。記録の保存とは別処理。"""
    with closing(_connect(path)) as c:
        rows = c.execute(
            'SELECT * FROM records WHERE cancelled=0 AND confirmed=0 ORDER BY id'
        ).fetchall()
        resolved_ids = _resolved_customer_ids_for_rows(rows, rental_path)
        grouped = {}
        for row in rows:
            customer_id = resolved_ids.get(row['id'])
            if customer_id is None:
                continue
            if rental_path and _int_or_none(row['customer_id']) != customer_id:
                c.execute('UPDATE records SET customer_id=? WHERE id=?', (customer_id, row['id']))
            grouped.setdefault(customer_id, []).append(row)
        c.commit()
        named = {
            item.get('id'): item
            for item in _rows_with_display_names(rows, rental_path, stock_path, desk)
        }
        exchanges_by_customer = _exchange_rows_for_match_by_customer(c)
        customers = []
        for customer_id, items in grouped.items():
            exchanges = exchanges_by_customer.get(customer_id, [])
            status = _match_from_rows(customer_id, _latest_customer_name(items, customer_id), items, exchanges)
            status['products'] = _count_products_from_rows(
                [named.get(item['id'], dict(item)) for item in items],
                exchanges,
            )
            customers.append(status)
        customers.sort(key=lambda item: (item['customer_name'] or '', item['customer_id'] or 0))
        return dict(customers=customers)


def _barcode_list_row(row):
    return dict(
        barcode=row['barcode'],
        wearer_name=row['wearer_name'] or NO_WEARER,
        product_name=row['product_name'] or '',
        size=row['size'] or '',
    )


def _outbound_barcode_row(row):
    item = _barcode_list_row(row)
    keys = row.keys()
    item['id'] = row['id']
    item['confirmed'] = bool(int(row['confirmed'] or 0)) if 'confirmed' in keys else False
    item['confirmation_id'] = row['confirmation_id'] if 'confirmation_id' in keys else None
    return item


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
        remaining_inbound_count=0,
        remaining_inbound_barcodes=[],
    )


def _exchanges_for_product(barcodes, exchanges):
    codes = {_text(code) for code in barcodes or [] if _text(code)}
    related = []
    for item in exchanges or []:
        old = _text(item.get('old_barcode'))
        new = _text(item.get('new_barcode'))
        if (old and old in codes) or (new and new in codes):
            related.append(item)
    return related


def _count_products_from_rows(rows, exchanges=None):
    inbound_rows = [row for row in rows if row['direction'] == '入荷']
    outbound_rows = [row for row in rows if row['direction'] == '出荷']
    products = {}
    for row in inbound_rows:
        key = _product_key(row)
        products.setdefault(key, dict(inbound=0, outbound=0, inbound_barcodes=[], outbound_barcodes=[]))
        products[key]['inbound'] += 1
        products[key]['inbound_barcodes'].append(row['barcode'])
    for row in outbound_rows:
        key = _product_key(row)
        products.setdefault(key, dict(inbound=0, outbound=0, inbound_barcodes=[], outbound_barcodes=[]))
        products[key]['outbound'] += 1
        products[key]['outbound_barcodes'].append(row['barcode'])
    product_rows = []
    for name in sorted(products):
        inbound = products[name]['inbound']
        outbound = products[name]['outbound']
        related = _exchanges_for_product(
            products[name]['inbound_barcodes'] + products[name]['outbound_barcodes'],
            exchanges,
        )
        product_rows.append(dict(
            product_name=name,
            inbound_count=inbound,
            outbound_count=outbound,
            matched=_matched_after_exchanges(
                products[name]['inbound_barcodes'],
                products[name]['outbound_barcodes'],
                related,
            ) if related else inbound == outbound,
        ))
    return product_rows


def _compare_from_rows(rows, exchanges=None):
    inbound_rows = [row for row in rows if row['direction'] == '入荷']
    outbound_rows = [row for row in rows if row['direction'] == '出荷']
    inbound_barcodes = [row['barcode'] for row in inbound_rows]
    outbound_barcodes = [row['barcode'] for row in outbound_rows]
    shipped = set(outbound_barcodes)
    covered_old = {
        _text(item.get('old_barcode'))
        for item in (exchanges or [])
        if _text(item.get('old_barcode'))
    }
    remaining_rows = [
        row for row in inbound_rows
        if row['barcode'] not in shipped and row['barcode'] not in covered_old
    ]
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
        related = _exchanges_for_product(inbound + outbound, exchanges)
        product_rows.append(dict(
            product_name=name,
            inbound_count=len(inbound),
            outbound_count=len(outbound),
            matched=_matched_after_exchanges(inbound, outbound, related) if related else _barcodes_matched(inbound, outbound),
        ))
    matched = (
        _matched_after_exchanges(inbound_barcodes, outbound_barcodes, exchanges)
        if exchanges else _barcodes_matched(inbound_barcodes, outbound_barcodes)
    )
    return dict(
        products=product_rows,
        inbound_count=len(inbound_barcodes),
        outbound_count=len(outbound_barcodes),
        matched=matched,
        inbound_barcodes=[_barcode_list_row(row) for row in inbound_rows],
        outbound_barcodes=[_outbound_barcode_row(row) for row in outbound_rows],
        remaining_inbound_count=len(remaining_rows),
        remaining_inbound_barcodes=[_barcode_list_row(row) for row in remaining_rows],
    )


def _row_site_id(row, rental_path=None):
    keys = row.keys()
    stored = _text(row['site_id']) if 'site_id' in keys else ''
    if stored:
        return stored
    try:
        site_id, _department = _barcode_site_department(rental_path, row['barcode'])
    except Exception:
        return ''
    return site_id


def _row_department(row, rental_path=None):
    keys = row.keys()
    stored = _text(row['department']) if 'department' in keys else ''
    if stored:
        return stored
    try:
        _site_id, department = _barcode_site_department(rental_path, row['barcode'])
    except Exception:
        return ''
    return department


def _rows_in_scope(rows, scope, rental_path=None):
    level = (scope or {}).get('level')
    site_id = _text((scope or {}).get('site_id'))
    department = _text((scope or {}).get('department'))
    if level not in ('site', 'department') or not site_id:
        return list(rows)
    matched = []
    for row in rows:
        row_site = _row_site_id(row, rental_path)
        if row_site != site_id:
            continue
        if level == 'department':
            if not department or _row_department(row, rental_path) != department:
                continue
        matched.append(row)
    return matched


def _open_batch_records(conn, batch, rental_path=None):
    batch = inbound_batch_from_mapping(batch)
    wanted = inbound_batch_key_from_mapping(batch)
    inbound_rows = _open_inbound_rows(conn)
    units = _units_for_rows(rental_path, inbound_rows)
    matched_inbound = []
    inbound_codes = set()
    for row in inbound_rows:
        customer_id = _resolved_inbound_customer_id(row, units)
        if inbound_batch_key_from_row(row, customer_id) != wanted:
            continue
        matched_inbound.append(row)
        inbound_codes.add(_text(row['barcode']))
    replacement_codes = set()
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'exchanges' in tables and inbound_codes:
        placeholders = ','.join('?' for _ in inbound_codes)
        for row in conn.execute(
            f"SELECT old_barcode, new_barcode FROM exchanges WHERE cancelled=0 AND old_barcode IN ({placeholders}) "
            "AND IFNULL(new_barcode,'')!=''",
            tuple(sorted(inbound_codes)),
        ):
            new_code = _text(row['new_barcode'])
            if new_code:
                replacement_codes.add(new_code)
    outbound_rows = []
    if inbound_codes or replacement_codes:
        codes = inbound_codes | replacement_codes
        placeholders = ','.join('?' for _ in codes)
        outbound_rows = conn.execute(
            f"SELECT * FROM records WHERE cancelled=0 AND confirmed=0 AND direction='出荷' "
            f"AND barcode IN ({placeholders}) ORDER BY id",
            tuple(sorted(codes)),
        ).fetchall()
    return matched_inbound + list(outbound_rows)


def _exchanges_for_batch(conn, batch, inbound_codes):
    customer_id = _int_or_none((batch or {}).get('customer_id'))
    codes = {_text(code) for code in inbound_codes or [] if _text(code)}
    related = []
    for item in _exchange_rows_for_match(conn, customer_id):
        old = _text(item.get('old_barcode'))
        new = _text(item.get('new_barcode'))
        if (old and old in codes) or (new and new in codes):
            related.append(item)
    return related


def outbound_compare(path, user, rental_path=None, stock_path=None, desk=None):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    outbound_customer = _refresh_customer_name(stock_path, _outbound_customer_for_user(path, user))
    payload = _outbound_customer_payload(outbound_customer)
    batch = _batch_from_outbound_state(outbound_customer)
    if not batch:
        payload.update(_empty_outbound_compare())
        return payload
    with closing(_connect(path)) as c:
        rows = _open_batch_records(c, batch, rental_path)
        inbound_codes = [_text(row['barcode']) for row in rows if row['direction'] == '入荷']
        exchanges = _exchanges_for_batch(c, batch, inbound_codes)
        payload.update(_compare_from_rows(_rows_with_display_names(rows, rental_path, stock_path, desk), exchanges))
        payload['batch'] = batch
        return payload


def _pending_inbound_site(row):
    """保存済みの拠点。顧客単位でも記録の拠点を残し、未記録は拠点未設定にする。"""
    keys = row.keys()
    site_id = _text(row['site_id']) if 'site_id' in keys else ''
    site_name = _text(row['site_name']) if 'site_name' in keys else ''
    if not site_id and not site_name:
        site_name = UNSET_SITE_NAME
    return site_id, site_name


def _pending_inbound_scope(row):
    """未確定の入荷の表示用範囲。拠点は記録どおり、部署と区分は記録があれば分ける。"""
    keys = row.keys()
    site_id, site_name = _pending_inbound_site(row)
    department = _text(row['department']) if 'department' in keys else ''
    category = _text(row['category']) if 'category' in keys else ''
    if category not in GROUP_CATEGORIES:
        category = ''
    return dict(
        site_id=site_id,
        site_name=site_name,
        department=department,
        category=category,
    )


def inbound_batch_key(customer_id, inbound_date, site_id='', site_name='', department='', category=''):
    """未確定の入荷一覧の1行と同じまとまりキー。顧客・入荷日・拠点・部署・区分。"""
    ident = _int_or_none(customer_id)
    day = _text(inbound_date)
    site_id = _text(site_id)
    site_name = _text(site_name)
    department = _text(department)
    category = _text(category)
    if category not in GROUP_CATEGORIES:
        category = ''
    return (ident, day, site_id or site_name, department, category)


def inbound_batch_key_from_row(row, customer_id):
    scope = _pending_inbound_scope(row)
    return inbound_batch_key(
        customer_id,
        _date_only(row['recorded_at']),
        scope['site_id'],
        scope['site_name'],
        scope['department'],
        scope['category'],
    )


def inbound_batch_from_mapping(data):
    data = data or {}
    category = _text(data.get('category'))
    if category not in GROUP_CATEGORIES:
        category = ''
    site_id = _text(data.get('site_id'))
    site_name = _text(data.get('site_name'))
    if not site_id and not site_name:
        site_name = UNSET_SITE_NAME
    return dict(
        customer_id=_int_or_none(data.get('customer_id')),
        customer_name=_text(data.get('customer_name')),
        inbound_date=_text(data.get('inbound_date')),
        site_id=site_id,
        site_name=site_name,
        department=_text(data.get('department')),
        category=category,
    )


def inbound_batch_key_from_mapping(data):
    batch = inbound_batch_from_mapping(data)
    return inbound_batch_key(
        batch['customer_id'],
        batch['inbound_date'],
        batch['site_id'],
        batch['site_name'],
        batch['department'],
        batch['category'],
    )


def _resolved_inbound_customer_id(row, units):
    unit = (units or {}).get(_text(row['barcode']))
    customer_id = _int_or_none(unit.get('customer_id')) if unit else None
    if customer_id is None:
        customer_id = _int_or_none(row['customer_id'] if 'customer_id' in row.keys() else None)
    return customer_id


def _units_for_rows(rental_path, rows):
    codes = list(dict.fromkeys(_text(row['barcode']) for row in rows))
    units = {}
    for start in range(0, len(codes), 500):
        units.update(_units_by_barcodes(rental_path, codes[start:start + 500]))
    return units


def _group_unconfirmed_inbound_rows(rows, units, customers, day_filter=None):
    grouped = {}
    for row in rows:
        customer_id = _resolved_inbound_customer_id(row, units)
        if customer_id not in customers:
            continue
        day = _date_only(row['recorded_at'])
        if day_filter and day != day_filter:
            continue
        scope = _pending_inbound_scope(row)
        key = inbound_batch_key_from_row(row, customer_id)
        item = grouped.get(key)
        if item is None:
            grouped[key] = dict(
                customer_id=customer_id,
                customer_name=customers[customer_id],
                site_id=scope['site_id'],
                site_name=scope['site_name'],
                department=scope['department'],
                category=scope['category'],
                count=1,
                inbound_date=day,
            )
            continue
        item['count'] += 1
        if not item['site_name'] and scope['site_name']:
            item['site_name'] = scope['site_name']
    result = list(grouped.values())
    result.sort(key=lambda item: (
        item['inbound_date'],
        item['customer_name'],
        item['site_name'],
        item['department'],
        item['category'],
        item['customer_id'],
        item['site_id'],
    ))
    return result


def _open_inbound_rows(conn):
    return conn.execute(
        "SELECT * FROM records "
        "WHERE cancelled=0 AND confirmed=0 AND direction='入荷' ORDER BY id"
    ).fetchall()


def _unconfirmed_inbound_batches(conn, user, rental_path=None, stock_path=None, inbound_date=None, customer_id=None):
    day_filter = None
    if inbound_date not in (None, ''):
        day_filter = _parse_record_date(inbound_date)
    customers = {item['id']: item['name'] for item in list_customers(stock_path, user)['customers']}
    rows = _open_inbound_rows(conn)
    units = _units_for_rows(rental_path, rows)
    batches = _group_unconfirmed_inbound_rows(rows, units, customers, day_filter)
    wanted = _int_or_none(customer_id)
    if wanted is None:
        return batches
    return [item for item in batches if item['customer_id'] == wanted]


def unconfirmed_inbound(path, user, rental_path=None, stock_path=None, inbound_date=None):
    """未確定の入荷を会社、保存済みの拠点、部署、区分、入荷日ごとに集計する。顧客は顧客選択と同じ範囲に限る。
    inbound_date を指定したときは、その入荷日の未確定だけを返す。指定がなければ全件。"""
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    if inbound_date not in (None, ''):
        _parse_record_date(inbound_date)
    with closing(_connect(path)) as c:
        return dict(rows=_unconfirmed_inbound_batches(c, user, rental_path, stock_path, inbound_date))


def _records_by_ids(conn, record_ids):
    if not record_ids:
        return []
    placeholders = ','.join('?' for _ in record_ids)
    return conn.execute(
        f'SELECT * FROM records WHERE id IN ({placeholders}) ORDER BY id',
        tuple(record_ids),
    ).fetchall()


def _normalize_confirm_batches(batches, customer_id=None):
    if batches in (None, ''):
        return None
    if isinstance(batches, dict):
        batches = [batches]
    if not isinstance(batches, (list, tuple)):
        raise ValueError(NEED_BATCH)
    normalized = []
    seen = set()
    for item in batches:
        batch = inbound_batch_from_mapping(item)
        if batch['customer_id'] is None and customer_id is not None:
            batch['customer_id'] = _int_or_none(customer_id)
        if batch['customer_id'] is None or not batch['inbound_date']:
            raise ValueError(NEED_BATCH)
        key = inbound_batch_key_from_mapping(batch)
        if key in seen:
            continue
        seen.add(key)
        normalized.append(batch)
    if not normalized:
        raise ValueError(NEED_BATCH)
    return normalized


def _confirmation_payload(path, confirmation):
    keys = confirmation.keys()
    return dict(
        id=confirmation['id'],
        customer_id=confirmation['customer_id'],
        customer_name=confirmation['customer_name'],
        delivery_date=confirmation['delivery_date'],
        confirmed_at=confirmation['confirmed_at'],
        inbound_count=confirmation['inbound_count'],
        outbound_count=confirmation['outbound_count'],
        exchange_count=int(confirmation['exchange_count'] or 0) if 'exchange_count' in keys else 0,
        exchanges=_confirmation_exchanges_for(path, confirmation['id']),
        customer_code=_text(confirmation['customer_code']) if 'customer_code' in keys else '',
        site_id=_text(confirmation['site_id']) if 'site_id' in keys else '',
        site_name=_text(confirmation['site_name']) if 'site_name' in keys else '',
        department=_text(confirmation['department']) if 'department' in keys else '',
        inbound_date=_text(confirmation['inbound_date']) if 'inbound_date' in keys else '',
        category=_text(confirmation['category']) if 'category' in keys else '',
    )


def _confirm_batch_locked(conn, user, batch, rental_path, delivery_date, now):
    batch = inbound_batch_from_mapping(batch)
    ident = batch['customer_id']
    open_rows = _open_batch_records(conn, batch, rental_path)
    inbound_codes = [_text(row['barcode']) for row in open_rows if row['direction'] == '入荷']
    exchanges = _exchanges_for_batch(conn, batch, inbound_codes)
    pending_for_confirm = [
        item for item in _exchanges_for_confirmation(conn, ident, open_rows)
        if _text(item.get('old_barcode')) in set(inbound_codes)
        or _text(item.get('new_barcode')) in set(inbound_codes)
    ]
    if not open_rows and not pending_for_confirm:
        raise ValueError(BATCH_MISSING)
    status = _match_from_rows(ident, batch.get('customer_name') or _latest_customer_name(open_rows, ident), open_rows, exchanges)
    if open_rows and not status['matched']:
        raise ValueError(MISMATCH)
    if not open_rows and pending_for_confirm:
        status = dict(status, matched=True, customer_name=status['customer_name'] or _text(pending_for_confirm[0].get('customer_name')))
    matched_ids = list(status['record_ids'])
    rechecked_rows = _records_by_ids(conn, matched_ids) if matched_ids else []
    if matched_ids and (
        len(rechecked_rows) != len(matched_ids)
        or any(int(row['cancelled'] or 0) or int(row['confirmed'] or 0) for row in rechecked_rows)
    ):
        raise ValueError(BATCH_MISSING)
    rechecked = _match_from_rows(ident, status['customer_name'], rechecked_rows, exchanges)
    if rechecked_rows and not rechecked['matched']:
        raise ValueError(MISMATCH)
    customer_code = _customer_code_for_id(rental_path, ident)
    exchange_payload = _confirmation_exchange_payload(pending_for_confirm)
    cur = conn.execute(
        'INSERT INTO confirmations(customer_id,customer_name,delivery_date,confirmed_at,inbound_count,outbound_count,exchange_count,user_id,user_name,customer_code,site_id,site_name,department,inbound_date,category) '
        'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
        (
            ident,
            rechecked['customer_name'] or status['customer_name'] or batch.get('customer_name') or '',
            delivery_date,
            now,
            rechecked['inbound_count'],
            rechecked['outbound_count'],
            len(exchange_payload),
            _user_field(user, 'id', None),
            _text(_user_field(user, 'name')),
            customer_code,
            batch['site_id'],
            batch['site_name'],
            batch['department'],
            batch['inbound_date'],
            batch['category'],
        ),
    )
    confirmation_id = cur.lastrowid
    if matched_ids:
        placeholders = ','.join('?' for _ in matched_ids)
        updated = conn.execute(
            f'UPDATE records SET confirmed=1, confirmation_id=? WHERE cancelled=0 AND confirmed=0 AND id IN ({placeholders})',
            (confirmation_id, *matched_ids),
        )
        if updated.rowcount != len(matched_ids):
            raise ValueError(BATCH_MISSING)
    outbound_barcodes = {row['barcode'] for row in rechecked_rows if row['direction'] == '出荷'}
    for item in exchange_payload:
        conn.execute(
            'INSERT INTO confirmation_exchanges(confirmation_id,exchange_id,old_barcode,new_barcode,status) VALUES(?,?,?,?,?)',
            (confirmation_id, item['exchange_id'], item['old_barcode'], item['new_barcode'], item['status']),
        )
        shipped = 1 if item['new_barcode'] and item['new_barcode'] in outbound_barcodes else 0
        conn.execute(
            'UPDATE exchanges SET confirmation_id=?, replacement_shipped=CASE WHEN ?=1 THEN 1 ELSE replacement_shipped END WHERE id=?',
            (confirmation_id, shipped, item['exchange_id']),
        )
    if outbound_barcodes:
        placeholders = ','.join('?' for _ in outbound_barcodes)
        conn.execute(
            f'UPDATE exchanges SET replacement_shipped=1 WHERE cancelled=0 AND customer_id=? '
            f'AND IFNULL(replacement_shipped,0)=0 AND new_barcode IN ({placeholders})',
            (ident, *sorted(outbound_barcodes)),
        )
    return confirmation_id


def _confirm_exchange_only_locked(conn, user, ident, pending_for_confirm, rental_path, delivery_date, now):
    customer_name = _text(pending_for_confirm[0].get('customer_name'))
    customer_code = _customer_code_for_id(rental_path, ident)
    exchange_payload = _confirmation_exchange_payload(pending_for_confirm)
    cur = conn.execute(
        'INSERT INTO confirmations(customer_id,customer_name,delivery_date,confirmed_at,inbound_count,outbound_count,exchange_count,user_id,user_name,customer_code,site_id,site_name,department,inbound_date,category) '
        'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
        (
            ident,
            customer_name,
            delivery_date,
            now,
            0,
            0,
            len(exchange_payload),
            _user_field(user, 'id', None),
            _text(_user_field(user, 'name')),
            customer_code,
            '',
            '',
            '',
            '',
            '',
        ),
    )
    confirmation_id = cur.lastrowid
    for item in exchange_payload:
        conn.execute(
            'INSERT INTO confirmation_exchanges(confirmation_id,exchange_id,old_barcode,new_barcode,status) VALUES(?,?,?,?,?)',
            (confirmation_id, item['exchange_id'], item['old_barcode'], item['new_barcode'], item['status']),
        )
        conn.execute(
            'UPDATE exchanges SET confirmation_id=? WHERE id=?',
            (confirmation_id, item['exchange_id']),
        )
    return confirmation_id


def confirm(path, user, customer_id=None, rental_path=None, stock_path=None, desk=None, delivery_date=None, batches=None):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    ident = None
    if customer_id not in (None, ''):
        try:
            ident = int(customer_id)
        except (TypeError, ValueError):
            raise ValueError('確定する顧客を確認してください。')
    requested = _normalize_confirm_batches(batches, ident)
    now = _now()
    if delivery_date is None:
        delivery_date = _today()
    else:
        delivery_date = _parse_record_date(delivery_date)
    conn = _connect_immediate(path)
    confirmation_ids = []
    try:
        conn.execute('BEGIN IMMEDIATE')
        if requested is None:
            if ident is None:
                raise ValueError(NEED_BATCH)
            available = _unconfirmed_inbound_batches(conn, user, rental_path, stock_path, customer_id=ident)
            if not available:
                pending_for_confirm = _exchanges_for_confirmation(conn, ident, [])
                if not pending_for_confirm:
                    raise ValueError('この顧客の未確定記録はありません。')
                confirmation_ids.append(_confirm_exchange_only_locked(conn, user, ident, pending_for_confirm, rental_path, delivery_date, now))
                requested = []
                require_all = True
            else:
                requested = available
                require_all = False
        else:
            require_all = True
        unmatched = False
        for batch in requested:
            try:
                confirmation_ids.append(_confirm_batch_locked(conn, user, batch, rental_path, delivery_date, now))
            except ValueError as err:
                if require_all or str(err) not in (MISMATCH, BATCH_MISSING):
                    raise
                unmatched = True
        if not confirmation_ids:
            raise ValueError(MISMATCH if unmatched else BATCH_MISSING)
        conn.execute('COMMIT')
        remaining = history_from_conn(conn, rental_path, stock_path, desk)
    except Exception:
        try:
            conn.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()
    saved = []
    with closing(_connect(path)) as c:
        for confirmation_id in confirmation_ids:
            row = c.execute('SELECT * FROM confirmations WHERE id=?', (confirmation_id,)).fetchone()
            saved.append(_confirmation_payload(path, row))
    return dict(
        ok=True,
        confirmation=saved[-1],
        confirmations=saved,
        **remaining,
    )


def confirmations(path):
    with closing(_connect(path)) as c:
        rows = c.execute('SELECT * FROM confirmations ORDER BY id DESC').fetchall()
        has_exchanges = 'confirmation_exchanges' in {
            name[0] for name in c.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        result = []
        for row in rows:
            item = dict(row)
            item['exchange_count'] = int(item.get('exchange_count') or 0)
            item['site_id'] = _text(item.get('site_id'))
            item['site_name'] = _text(item.get('site_name'))
            item['department'] = _text(item.get('department'))
            item['inbound_date'] = _text(item.get('inbound_date'))
            item['category'] = _text(item.get('category'))
            item['exchanges'] = [
                dict(
                    old_barcode=_text(detail['old_barcode']),
                    new_barcode=_text(detail['new_barcode']),
                    status=_text(detail['status']) or EXCHANGE_PENDING,
                )
                for detail in c.execute(
                    'SELECT old_barcode, new_barcode, status FROM confirmation_exchanges WHERE confirmation_id=? ORDER BY id',
                    (row['id'],),
                )
            ] if has_exchanges else []
            result.append(item)
        return result


OWN_BRANCH_FACTORY = ''
SLIP_NOT_ALLOWED = 'この納品書は印刷できません。'
IMPORT_COLUMNS = ('顧客コード', '認証コード_顧客', '納品書複写フラグ')


def factory_auth_of(user):
    import subcontractors
    return subcontractors.responsible_factory(_user_field(user, 'factory_auth_code', ''))


def responsible_factory(factory_auth_code):
    import subcontractors
    return subcontractors.responsible_factory(factory_auth_code)


def can_manage_delivery_flags(user):
    if not can_open(user):
        return False
    role = _text(_user_field(user, 'role'))
    return role == 'owner' or bool(_user_field(user, 'manage', 0))


def _copy_flag_value(value):
    text = _text(value)
    if text in ('1', '１'):
        return 1
    try:
        return 1 if int(float(text)) == 1 else 0
    except (TypeError, ValueError):
        return 0


def _decode_import_text(blob):
    if isinstance(blob, str):
        return blob
    data = bytes(blob or b'')
    for encoding in ('utf-8-sig', 'cp932', 'utf-8'):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode('utf-8', errors='replace')


def _header_key(value):
    return _text(value).replace('\ufeff', '')


def _rows_from_csv_text(text):
    sample = text.lstrip('\ufeff')
    if not sample.strip():
        raise ValueError('取り込むファイルを確認してください。')
    dialect = csv.excel
    try:
        dialect = csv.Sniffer().sniff(sample.splitlines()[0], delimiters=',\t')
    except csv.Error:
        dialect = csv.excel_tab if '\t' in sample.splitlines()[0] else csv.excel
    reader = csv.DictReader(io.StringIO(sample), dialect=dialect)
    if not reader.fieldnames:
        raise ValueError('取り込むファイルを確認してください。')
    headers = {_header_key(name): name for name in reader.fieldnames if name is not None}
    missing = [name for name in IMPORT_COLUMNS if name not in headers]
    if missing:
        raise ValueError('取り込むファイルを確認してください。')
    rows = []
    for raw in reader:
        rows.append({
            '顧客コード': raw.get(headers['顧客コード'], ''),
            '認証コード_顧客': raw.get(headers['認証コード_顧客'], ''),
            '納品書複写フラグ': raw.get(headers['納品書複写フラグ'], ''),
        })
    return rows


def _rows_from_xlsx_bytes(blob):
    from openpyxl import load_workbook
    book = load_workbook(io.BytesIO(blob), read_only=True, data_only=True)
    try:
        sheet = book[book.sheetnames[0]]
        values = list(sheet.iter_rows(values_only=True))
    finally:
        book.close()
    if not values:
        raise ValueError('取り込むファイルを確認してください。')
    headers = {_header_key(cell): index for index, cell in enumerate(values[0] or [])}
    missing = [name for name in IMPORT_COLUMNS if name not in headers]
    if missing:
        raise ValueError('取り込むファイルを確認してください。')
    rows = []
    for raw in values[1:]:
        cells = list(raw or [])
        def cell(name):
            index = headers[name]
            return cells[index] if index < len(cells) else ''
        rows.append({
            '顧客コード': cell('顧客コード'),
            '認証コード_顧客': cell('認証コード_顧客'),
            '納品書複写フラグ': cell('納品書複写フラグ'),
        })
    return rows


def parse_customer_delivery_import(payload):
    if isinstance(payload, list):
        rows = payload
    elif isinstance(payload, dict):
        if payload.get('rows') is not None:
            rows = payload.get('rows')
        elif payload.get('xlsx_base64'):
            rows = _rows_from_xlsx_bytes(base64.b64decode(payload.get('xlsx_base64')))
        elif payload.get('csv') is not None:
            rows = _rows_from_csv_text(_decode_import_text(payload.get('csv')))
        elif payload.get('text') is not None:
            rows = _rows_from_csv_text(_decode_import_text(payload.get('text')))
        else:
            raise ValueError('取り込むファイルを確認してください。')
    elif isinstance(payload, (bytes, bytearray)):
        data = bytes(payload)
        if data[:2] == b'PK':
            rows = _rows_from_xlsx_bytes(data)
        else:
            rows = _rows_from_csv_text(_decode_import_text(data))
    else:
        rows = _rows_from_csv_text(_decode_import_text(payload))
    parsed = []
    for raw in rows or []:
        if not isinstance(raw, dict):
            continue
        code = _text(raw.get('顧客コード') if '顧客コード' in raw else raw.get('customer_code'))
        if not code:
            continue
        parsed.append(dict(
            customer_code=code,
            factory_auth_code=responsible_factory(raw.get('認証コード_顧客') if '認証コード_顧客' in raw else raw.get('factory_auth_code')),
            copy_flag=_copy_flag_value(raw.get('納品書複写フラグ') if '納品書複写フラグ' in raw else raw.get('copy_flag')),
        ))
    return parsed


def _rental_code_maps(rental_path):
    by_id = {}
    by_code = {}
    conn = _readonly(rental_path)
    if conn is None:
        return by_id, by_code
    try:
        names = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'legacy_import_customer_map' in names:
            cols = {row[1] for row in conn.execute('PRAGMA table_info(legacy_import_customer_map)')}
            site_sql = ', site_id' if 'site_id' in cols else ", '' AS site_id"
            for row in conn.execute('SELECT old_code, customer_id' + site_sql + ' FROM legacy_import_customer_map'):
                code = _text(row['old_code'])
                ident = _int_or_none(row['customer_id'])
                if not code or ident is None:
                    continue
                by_code[code] = ident
                by_id.setdefault(ident, code)
        if 'wearer_legacy' in names and 'wearers' in names:
            for row in conn.execute(
                'SELECT w.customer_id AS customer_id, l.old_customer_code AS old_customer_code '
                'FROM wearer_legacy l JOIN wearers w ON w.id=l.wearer_id'
            ):
                code = _text(row['old_customer_code'])
                ident = _int_or_none(row['customer_id'])
                if not code or ident is None:
                    continue
                by_code.setdefault(code, ident)
                by_id.setdefault(ident, code)
    except sqlite3.Error:
        return by_id, by_code
    finally:
        conn.close()
    return by_id, by_code


def _rental_code_sites(rental_path):
    found = {}
    conn = _readonly(rental_path)
    if conn is None:
        return found
    try:
        names = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'legacy_import_customer_map' in names:
            cols = {row[1] for row in conn.execute('PRAGMA table_info(legacy_import_customer_map)')}
            site_sql = ', site_id' if 'site_id' in cols else ", '' AS site_id"
            for row in conn.execute('SELECT old_code, customer_id' + site_sql + ' FROM legacy_import_customer_map'):
                code = _text(row['old_code'])
                ident = _int_or_none(row['customer_id'])
                if not code or ident is None:
                    continue
                found[code] = (ident, _text(row['site_id']) if 'site_id' in row.keys() else '')
        if 'wearer_legacy' in names and 'wearers' in names:
            wearer_cols = {row[1] for row in conn.execute('PRAGMA table_info(wearers)')}
            site_sql = ', w.site_id AS site_id' if 'site_id' in wearer_cols else ", '' AS site_id"
            for row in conn.execute(
                'SELECT w.customer_id AS customer_id, l.old_customer_code AS old_customer_code' + site_sql +
                ' FROM wearer_legacy l JOIN wearers w ON w.id=l.wearer_id'
            ):
                code = _text(row['old_customer_code'])
                ident = _int_or_none(row['customer_id'])
                if not code or ident is None:
                    continue
                current = found.get(code)
                site_id = _text(row['site_id']) if 'site_id' in row.keys() else ''
                if current is None:
                    found[code] = (ident, site_id)
                elif not current[1] and site_id:
                    found[code] = (current[0] or ident, site_id)
    except sqlite3.Error:
        return found
    finally:
        conn.close()
    return found


def _save_site_delivery_flag(conn, customer_id, site_id, factory_auth_code, copy_flag):
    ident = _int_or_none(customer_id)
    site = _text(site_id)
    if ident is None or not site:
        return
    conn.execute(
        'INSERT INTO site_delivery_flags(customer_id,site_id,factory_auth_code,copy_flag) VALUES(?,?,?,?) '
        'ON CONFLICT(customer_id, site_id) DO UPDATE SET '
        'factory_auth_code=excluded.factory_auth_code, copy_flag=excluded.copy_flag',
        (ident, site, responsible_factory(factory_auth_code), 1 if _copy_flag_value(copy_flag) == 1 else 0),
    )


def _migrate_customer_flags_to_sites(conn, rental_path):
    targets = _rental_code_sites(rental_path)
    if not targets:
        _attach_flag_customer_ids(conn, rental_path)
        return
    rows = conn.execute(
        'SELECT customer_code, factory_auth_code, copy_flag, customer_id FROM customer_delivery_flags'
    ).fetchall()
    for row in rows:
        code = _text(row['customer_code'])
        mapped = targets.get(code)
        ident = mapped[0] if mapped else _int_or_none(row['customer_id'])
        site_id = mapped[1] if mapped else ''
        factory = responsible_factory(row['factory_auth_code'])
        flag = 1 if int(row['copy_flag'] or 0) == 1 else 0
        if ident is not None and _int_or_none(row['customer_id']) != ident:
            conn.execute(
                'UPDATE customer_delivery_flags SET customer_id=? WHERE customer_code=?',
                (ident, code),
            )
        if ident is not None and site_id:
            existing = conn.execute(
                'SELECT customer_id FROM site_delivery_flags WHERE customer_id=? AND site_id=?',
                (ident, site_id),
            ).fetchone()
            if not existing:
                _save_site_delivery_flag(conn, ident, site_id, factory, flag)
            conn.execute('DELETE FROM customer_delivery_flags WHERE customer_code=?', (code,))
        else:
            conn.execute(
                'UPDATE customer_delivery_flags SET factory_auth_code=?, copy_flag=? WHERE customer_code=?',
                (factory, flag, code),
            )


def remap_factory_auth_code(path, old_code, new_code):
    previous = responsible_factory(old_code)
    nxt = responsible_factory(new_code)
    if not previous or previous == nxt:
        return
    with closing(_connect(path)) as conn:
        _upgrade_delivery_flags(conn)
        conn.execute(
            'UPDATE site_delivery_flags SET factory_auth_code=? WHERE factory_auth_code=?',
            (nxt, previous),
        )
        conn.execute(
            'UPDATE company_delivery_flags SET factory_auth_code=? WHERE factory_auth_code=?',
            (nxt, previous),
        )
        conn.execute(
            'UPDATE customer_delivery_flags SET factory_auth_code=? WHERE factory_auth_code=?',
            (nxt, previous),
        )
        conn.commit()


def _customer_code_for_id(rental_path, customer_id):
    ident = _int_or_none(customer_id)
    if ident is None:
        return ''
    by_id, _by_code = _rental_code_maps(rental_path)
    return _text(by_id.get(ident))


def _attach_flag_customer_ids(conn, rental_path):
    _by_id, by_code = _rental_code_maps(rental_path)
    if not by_code:
        return
    rows = conn.execute('SELECT customer_code, customer_id FROM customer_delivery_flags').fetchall()
    for row in rows:
        ident = by_code.get(_text(row['customer_code']))
        if ident is None:
            continue
        if _int_or_none(row['customer_id']) != ident:
            conn.execute(
                'UPDATE customer_delivery_flags SET customer_id=? WHERE customer_code=?',
                (ident, row['customer_code']),
            )


def save_customer_delivery_flag(path, customer_code, factory_auth_code='', copy_flag=0, customer_id=None, rental_path=None):
    code = _text(customer_code)
    if not code:
        raise ValueError('顧客コードを確認してください。')
    factory = responsible_factory(factory_auth_code)
    flag = 1 if _copy_flag_value(copy_flag) == 1 else 0
    ident = _int_or_none(customer_id)
    site_id = ''
    with closing(_connect(path)) as conn:
        _upgrade_delivery_flags(conn, rental_path)
        mapped = _rental_code_sites(rental_path).get(code) if rental_path else None
        if mapped:
            ident = ident or mapped[0]
            site_id = mapped[1]
        elif ident is None and rental_path:
            ident = _rental_code_maps(rental_path)[1].get(code)
        if ident is not None and site_id:
            _save_site_delivery_flag(conn, ident, site_id, factory, flag)
            conn.execute('DELETE FROM customer_delivery_flags WHERE customer_code=?', (code,))
            conn.commit()
            return dict(
                customer_code=code,
                factory_auth_code=factory,
                copy_flag=flag,
                customer_id=ident,
                site_id=site_id,
                own_branch=factory == OWN_BRANCH_FACTORY,
            )
        conn.execute(
            'INSERT INTO customer_delivery_flags(customer_code,factory_auth_code,copy_flag,customer_id) '
            'VALUES(?,?,?,?) '
            'ON CONFLICT(customer_code) DO UPDATE SET '
            'factory_auth_code=excluded.factory_auth_code, copy_flag=excluded.copy_flag, '
            'customer_id=COALESCE(excluded.customer_id, customer_delivery_flags.customer_id)',
            (code, factory, flag, ident),
        )
        conn.commit()
        row = conn.execute(
            'SELECT customer_code, factory_auth_code, copy_flag, customer_id FROM customer_delivery_flags WHERE customer_code=?',
            (code,),
        ).fetchone()
        return dict(
            customer_code=_text(row['customer_code']),
            factory_auth_code=_text(row['factory_auth_code']),
            copy_flag=int(row['copy_flag'] or 0),
            customer_id=_int_or_none(row['customer_id']),
            site_id='',
            own_branch=responsible_factory(row['factory_auth_code']) == OWN_BRANCH_FACTORY,
        )


def import_customer_delivery_flags(path, user, payload, rental_path=None):
    if not can_manage_delivery_flags(user):
        raise PermissionError('利用者管理の権限が必要です。')
    rows = parse_customer_delivery_import(payload)
    saved = []
    with closing(_connect(path)) as conn:
        _upgrade_delivery_flags(conn, rental_path)
        targets = _rental_code_sites(rental_path)
        _by_id, by_code = _rental_code_maps(rental_path)
        for row in rows:
            factory = responsible_factory(row['factory_auth_code'])
            mapped = targets.get(row['customer_code'])
            ident = mapped[0] if mapped else by_code.get(row['customer_code'])
            site_id = mapped[1] if mapped else ''
            if ident is not None and site_id:
                _save_site_delivery_flag(conn, ident, site_id, factory, row['copy_flag'])
                conn.execute('DELETE FROM customer_delivery_flags WHERE customer_code=?', (row['customer_code'],))
            else:
                conn.execute(
                    'INSERT INTO customer_delivery_flags(customer_code,factory_auth_code,copy_flag,customer_id) '
                    'VALUES(?,?,?,?) '
                    'ON CONFLICT(customer_code) DO UPDATE SET '
                    'factory_auth_code=excluded.factory_auth_code, copy_flag=excluded.copy_flag, '
                    'customer_id=COALESCE(excluded.customer_id, customer_delivery_flags.customer_id)',
                    (row['customer_code'], factory, row['copy_flag'], ident),
                )
            saved.append(dict(
                customer_code=row['customer_code'],
                factory_auth_code=factory,
                copy_flag=row['copy_flag'],
                customer_id=ident,
                site_id=site_id,
                own_branch=factory == OWN_BRANCH_FACTORY,
            ))
        _attach_flag_customer_ids(conn, rental_path)
        conn.commit()
    return dict(ok=True, count=len(saved), rows=saved)


def _flag_for_site(conn, customer_id, site_id, rental_path=None, customer_code=''):
    ident = _int_or_none(customer_id)
    site = _text(site_id)
    if ident is not None and site:
        row = conn.execute(
            'SELECT customer_id, site_id, factory_auth_code, copy_flag FROM site_delivery_flags '
            'WHERE customer_id=? AND site_id=?',
            (ident, site),
        ).fetchone()
        if row:
            return row
    if ident is not None:
        row = conn.execute(
            'SELECT customer_id, factory_auth_code, copy_flag FROM company_delivery_flags WHERE customer_id=?',
            (ident,),
        ).fetchone()
        if row:
            return row
    code = _text(customer_code)
    if not code and ident is not None:
        mapped = conn.execute(
            'SELECT customer_code FROM customer_delivery_flags WHERE customer_id=? ORDER BY customer_code LIMIT 1',
            (ident,),
        ).fetchone()
        if mapped:
            code = _text(mapped['customer_code'])
    if not code:
        code = _customer_code_for_id(rental_path, ident)
    if code:
        row = conn.execute(
            'SELECT customer_code, factory_auth_code, copy_flag, customer_id FROM customer_delivery_flags WHERE customer_code=?',
            (code,),
        ).fetchone()
        if row:
            return row
    if ident is not None:
        return conn.execute(
            'SELECT customer_code, factory_auth_code, copy_flag, customer_id FROM customer_delivery_flags '
            'WHERE customer_id=? ORDER BY customer_code LIMIT 1',
            (ident,),
        ).fetchone()
    return None


def _flag_for_confirmation(conn, confirmation, rental_path=None, site_id=''):
    ident = _int_or_none(confirmation['customer_id'])
    code = _text(confirmation['customer_code']) if 'customer_code' in confirmation.keys() else ''
    return _flag_for_site(conn, ident, site_id, rental_path, code)


def _slip_factory_of(flag_row):
    if not flag_row:
        return OWN_BRANCH_FACTORY
    return responsible_factory(flag_row['factory_auth_code'])


def _slip_copy_flag_of(flag_row):
    if not flag_row:
        return 0
    return 1 if int(flag_row['copy_flag'] or 0) == 1 else 0


def _slip_visible_for_user(user, flag_row):
    return _slip_factory_of(flag_row) == factory_auth_of(user)


def _slip_allowed_for_user(user, flag_row):
    if not _slip_visible_for_user(user, flag_row):
        return False
    return _slip_copy_flag_of(flag_row) == 1


def _confirmation_sites(conn, confirmation_id):
    rows = conn.execute(
        'SELECT site_id, site_name, direction FROM records '
        'WHERE confirmation_id=? AND cancelled=0 ORDER BY id',
        (confirmation_id,),
    ).fetchall()
    grouped = []
    seen = {}
    for row in rows:
        site_id = _text(row['site_id']) if 'site_id' in row.keys() else ''
        site_name = _text(row['site_name']) if 'site_name' in row.keys() else ''
        if site_id not in seen:
            seen[site_id] = dict(site_id=site_id, site_name=site_name, outbound_count=0)
            grouped.append(seen[site_id])
        elif site_name and not seen[site_id]['site_name']:
            seen[site_id]['site_name'] = site_name
        if _text(row['direction']) == '出荷':
            seen[site_id]['outbound_count'] += 1
    if not grouped:
        grouped.append(dict(site_id='', site_name='', outbound_count=0))
    return grouped


SLIP_FULLWIDTH_SPACE = '\u3000'


def _record_text(row, key):
    return _text(row[key]) if key in row.keys() else ''


def _confirmation_records(conn, confirmation_id):
    return conn.execute(
        'SELECT barcode, department, wearer_name, product_name, size, direction, site_id, site_name, scope_level '
        'FROM records WHERE confirmation_id=? AND cancelled=0 ORDER BY id',
        (confirmation_id,),
    ).fetchall()


def _inbound_scope_level(records):
    levels = []
    for row in records:
        if _record_text(row, 'direction') != '入荷':
            continue
        level = _record_text(row, 'scope_level')
        if level in SCOPE_LEVELS:
            levels.append(level)
    if 'department' in levels:
        return 'department'
    if 'site' in levels:
        return 'site'
    if 'customer' in levels:
        return 'customer'
    if any(_record_text(row, 'site_id') or _record_text(row, 'site_name') for row in records):
        return 'site'
    return 'customer'


def _site_keys(records):
    keys = []
    seen = set()
    for row in records:
        site_id = _record_text(row, 'site_id')
        site_name = _record_text(row, 'site_name')
        key = site_id or site_name
        if key in seen:
            continue
        seen.add(key)
        keys.append(key)
    return keys


def _mixed_sites(records):
    keys = [key for key in _site_keys(records) if key]
    return len(keys) > 1


def _slip_unit_key(customer_id, scope, site_id, department, mixed_sites):
    ident = _int_or_none(customer_id)
    site = _text(site_id)
    dept = _text(department)
    if scope == 'department':
        return (ident, 'department', site, dept)
    if scope == 'site':
        return (ident, 'site', site, '')
    return (ident, 'customer', '', '')


def _slip_party_name(customer_name, site_name, department, scope, mixed_sites):
    parts = [_text(customer_name)]
    site = _text(site_name)
    if site == UNSET_SITE_NAME:
        site = ''
    if site and scope in ('site', 'department'):
        parts.append(site)
    if scope == 'department' and _text(department):
        parts.append(_text(department))
    return SLIP_FULLWIDTH_SPACE.join(part for part in parts if part)


def _org_node_for_customer(desk, customer_id, kind, site_id=''):
    ident = _int_or_none(customer_id)
    wanted_site = _text(site_id)
    if ident is None:
        return None
    for node in _org_nodes(desk):
        if node.get('kind') != kind:
            continue
        if _int_or_none(node.get('customer_id')) != ident:
            continue
        if kind == 'site' and str(node.get('id') or '') != wanted_site:
            continue
        return node
    return None


def _stock_customer_slip_fields(stock_path, customer_id):
    ident = _int_or_none(customer_id)
    empty = dict(address='', counterparty_code='')
    if ident is None or not stock_path:
        return empty
    conn = _readonly(stock_path)
    if conn is None:
        return empty
    try:
        cols = {row[1] for row in conn.execute('PRAGMA table_info(customers)')}
        address_sql = 'address' if 'address' in cols else "'' AS address"
        code_sql = 'counterparty_code' if 'counterparty_code' in cols else "'' AS counterparty_code"
        row = conn.execute(
            f'SELECT {address_sql}, {code_sql} FROM customers WHERE id=?',
            (ident,),
        ).fetchone()
        if not row:
            return empty
        return dict(
            address=_text(row['address']),
            counterparty_code=_text(row['counterparty_code']),
        )
    except sqlite3.Error:
        return empty
    finally:
        conn.close()


def _company_form_address(desk, stock_path, customer_id):
    master = _stock_customer_slip_fields(stock_path, customer_id)['address']
    if master:
        return master
    company = _org_node_for_customer(desk, customer_id, 'company')
    return _text((company or {}).get('address'))


def _slip_address(desk, stock_path, customer_id, site_id, scope_level=''):
    if scope_level != 'customer' and site_id:
        site = _org_node_for_customer(desk, customer_id, 'site', site_id)
        site_address = _text((site or {}).get('address'))
        if site_address:
            return site_address
    return _company_form_address(desk, stock_path, customer_id)


def _slip_vehicle(desk, customer_id, site_id, scope_level=''):
    if scope_level != 'customer' and site_id:
        site = _org_node_for_customer(desk, customer_id, 'site', site_id)
        site_car = _text((site or {}).get('delivery_car'))
        if site_car:
            return site_car
    company = _org_node_for_customer(desk, customer_id, 'company')
    return _text((company or {}).get('delivery_car'))


def _slip_code(stock_path, customer_id):
    return _stock_customer_slip_fields(stock_path, customer_id)['counterparty_code']


def _slip_fee_catalog(desk, customer_id):
    ident = _int_or_none(customer_id)
    if desk is None or ident is None:
        return None
    try:
        from common_contracts import records
        return dict(customers=[dict(id=ident)], common_contracts=records(desk, {ident}) or [])
    except Exception:
        return None


def _source_refs_by_barcodes(rental_path, barcodes):
    units = _units_by_barcodes(rental_path, barcodes)
    found = {}
    if not units or not rental_path:
        return found
    conn = _readonly(rental_path)
    if conn is None:
        return found
    try:
        for barcode, unit in units.items():
            unit_id = _int_or_none(unit.get('id'))
            source_ref = ''
            if unit_id is not None:
                loan = conn.execute(
                    'SELECT k.source_ref AS source_ref FROM loans l '
                    'LEFT JOIN contracts k ON k.id=l.contract_id '
                    'WHERE l.unit_id=? ORDER BY l.id DESC LIMIT 1',
                    (unit_id,),
                ).fetchone()
                if loan:
                    source_ref = _text(loan['source_ref'])
            found[barcode] = dict(
                customer_product_id=unit.get('customer_product_id'),
                source_ref=source_ref,
                product_id=unit.get('product_id'),
            )
        return found
    except sqlite3.Error:
        return found
    finally:
        conn.close()


def _unit_price_for_slip_item(catalog, customer_id, item):
    from rental_management.rental_fees import (
        KIND_CL,
        KIND_LEASE,
        _cleaning_price_maps,
        _fallback_cleaning_prices,
        _item_cleaning_fee,
    )
    if not catalog:
        return 0
    prices_by_ref = _cleaning_price_maps(catalog)
    fallback = {}
    fallback.update(_fallback_cleaning_prices(catalog, customer_id, KIND_LEASE))
    fallback.update(_fallback_cleaning_prices(catalog, customer_id, KIND_CL))
    fee = _item_cleaning_fee(item, prices_by_ref, fallback)
    if fee is None:
        return 0
    return int(fee)


def _receipt_lines(records, rental_path, stock_path, desk):
    named = _rows_with_display_names(records, rental_path, stock_path, desk) if records else []
    grouped = []
    seen = {}
    for row in named:
        name = _text(row.get('product_name'))
        if name not in seen:
            seen[name] = dict(product_name=name, inbound_count=0, outbound_count=0)
            grouped.append(seen[name])
        direction = _text(row.get('direction'))
        if direction == '入荷':
            seen[name]['inbound_count'] += 1
        elif direction == '出荷':
            seen[name]['outbound_count'] += 1
    return grouped


def _slip_lines(records, rental_path, stock_path, desk, customer_id):
    outbound = [row for row in records if _record_text(row, 'direction') == '出荷']
    named = _rows_with_display_names(outbound, rental_path, stock_path, desk) if outbound else []
    barcodes = [_record_text(row, 'barcode') for row in named]
    units = _source_refs_by_barcodes(rental_path, barcodes) if named else {}
    catalog = _slip_fee_catalog(desk, customer_id)
    grouped = []
    seen = {}
    for row in named:
        name = _text(row.get('product_name'))
        unit = units.get(_text(row.get('barcode'))) or {}
        price = _unit_price_for_slip_item(
            catalog,
            customer_id,
            dict(
                product_name=name,
                customer_product_id=unit.get('customer_product_id'),
                source_ref=unit.get('source_ref') or '',
            ),
        )
        key = (name, price)
        if key not in seen:
            seen[key] = dict(product_name=name, quantity=0, unit_price=price, amount=0)
            grouped.append(seen[key])
        item = seen[key]
        item['quantity'] += 1
        item['amount'] = int(item['unit_price']) * int(item['quantity'])
    quantity_total = sum(int(item['quantity']) for item in grouped)
    amount_total = sum(int(item['amount']) for item in grouped)
    return grouped, quantity_total, amount_total


def _detail_rows_from_records(records, rental_path, stock_path, desk):
    outbound = [row for row in records if _record_text(row, 'direction') == '出荷']
    named = _rows_with_display_names(outbound, rental_path, stock_path, desk) if outbound else []
    rows = []
    for row in named:
        rows.append(
            dict(
                barcode=_text(row.get('barcode')),
                site_name=_text(row.get('site_name')),
                department=_text(row.get('department')),
                wearer_name=_text(row.get('wearer_name')),
                product_name=_text(row.get('product_name')),
                size=_text(row.get('size')),
            )
        )
    return rows


def _empty_slip_unit(customer_id, customer_name, delivery_date, confirmation_id):
    return dict(
        confirmation_id=confirmation_id,
        confirmation_ids=[confirmation_id] if confirmation_id is not None else [],
        customer_id=_int_or_none(customer_id),
        customer_name=_text(customer_name),
        site_id='',
        site_name='',
        department='',
        scope_level='customer',
        mixed_sites=False,
        delivery_date=_text(delivery_date),
        records=[],
    )


def _units_from_confirmation(confirmation, records):
    ident = confirmation['id']
    customer_id = _int_or_none(confirmation['customer_id'])
    customer_name = _text(confirmation['customer_name'])
    delivery_date = _text(confirmation['delivery_date'])
    if not records:
        return [_empty_slip_unit(customer_id, customer_name, delivery_date, ident)]
    scope = _inbound_scope_level(records)
    mixed = _mixed_sites(records)
    grouped = []
    seen = {}
    for row in records:
        site_id = _record_text(row, 'site_id')
        site_name = _record_text(row, 'site_name')
        department = _record_text(row, 'department')
        key = _slip_unit_key(customer_id, scope, site_id, department, mixed)
        item = seen.get(key)
        if item is None:
            item = dict(
                confirmation_id=ident,
                confirmation_ids=[ident],
                customer_id=customer_id,
                customer_name=customer_name,
                site_id=site_id,
                site_name=site_name,
                department=department if scope == 'department' else '',
                scope_level=scope,
                mixed_sites=mixed,
                delivery_date=delivery_date,
                records=[],
            )
            seen[key] = item
            grouped.append(item)
        elif site_name and not item['site_name'] and key[1] != 'customer':
            item['site_name'] = site_name
        item['records'].append(row)
    return grouped


def _merge_slip_units(units):
    merged = []
    seen = {}
    for unit in units:
        key = _slip_unit_key(
            unit['customer_id'],
            unit['scope_level'],
            unit['site_id'],
            unit['department'],
            unit['mixed_sites'],
        )
        current = seen.get(key)
        if current is None:
            seen[key] = unit
            merged.append(unit)
            continue
        for confirmation_id in unit['confirmation_ids']:
            if confirmation_id not in current['confirmation_ids']:
                current['confirmation_ids'].append(confirmation_id)
        current['records'].extend(unit['records'])
        if unit['site_name'] and not current['site_name']:
            current['site_name'] = unit['site_name']
        if unit['customer_name'] and not current['customer_name']:
            current['customer_name'] = unit['customer_name']
    return merged


def _slip_payload(unit, rental_path, stock_path, desk, include_rows=False):
    records = unit['records']
    lines, quantity_total, amount_total = _slip_lines(
        records, rental_path, stock_path, desk, unit['customer_id']
    )
    outbound_count = sum(1 for row in records if _record_text(row, 'direction') == '出荷')
    inbound_count = sum(1 for row in records if _record_text(row, 'direction') == '入荷')
    payload = dict(
        confirmation_id=unit['confirmation_id'],
        confirmation_ids=list(unit['confirmation_ids']),
        customer_id=unit['customer_id'],
        customer_name=unit['customer_name'],
        party_name=_slip_party_name(
            unit['customer_name'],
            unit['site_name'],
            unit['department'],
            unit['scope_level'],
            unit['mixed_sites'],
        ),
        site_id=unit['site_id'],
        site_name=unit['site_name'],
        department=unit['department'],
        scope_level=unit['scope_level'],
        delivery_date=unit['delivery_date'],
        outbound_count=outbound_count,
        inbound_count=inbound_count,
        address=_slip_address(desk, stock_path, unit['customer_id'], unit['site_id'], unit['scope_level']),
        customer_code=_slip_code(stock_path, unit['customer_id']),
        vehicle_no=_slip_vehicle(desk, unit['customer_id'], unit['site_id'], unit['scope_level']),
        lines=lines,
        receipt_lines=_receipt_lines(records, rental_path, stock_path, desk),
        quantity_total=quantity_total,
        amount_total=amount_total,
        copy_flag=1 if int(unit.get('copy_flag') or 0) == 1 else 0,
        slip_key=':'.join((
            str(unit['customer_id'] or ''),
            unit['scope_level'],
            unit['site_id'] or '',
            unit['department'] or '',
            str(unit['confirmation_id'] or ''),
        )),
    )
    if include_rows:
        payload['rows'] = _detail_rows_from_records(records, rental_path, stock_path, desk)
    return payload


def _slip_group_id(unit):
    return _slip_unit_key(
        unit['customer_id'],
        unit['scope_level'],
        unit['site_id'],
        unit['department'],
        unit['mixed_sites'],
    )


def _visible_slip_units(conn, user, day, rental_path, copy_only=False):
    rows = conn.execute(
        'SELECT id, customer_id, customer_name, delivery_date, outbound_count, customer_code '
        'FROM confirmations WHERE delivery_date=? ORDER BY id',
        (day,),
    ).fetchall()
    units = []
    for row in rows:
        records = _confirmation_records(conn, row['id'])
        for unit in _units_from_confirmation(row, records):
            flag_row = _flag_for_confirmation(conn, row, rental_path, unit['site_id'])
            allowed = _slip_allowed_for_user(user, flag_row) if copy_only else _slip_visible_for_user(user, flag_row)
            if not allowed:
                continue
            unit['copy_flag'] = _slip_copy_flag_of(flag_row)
            units.append(unit)
    return _merge_slip_units(units)


SLIP_OVERRIDE_FORMATS = ('receipt', 'copy')
SLIP_NOTE_LIMIT = 200
SLIP_LINE_LIMIT = 200
SLIP_COUNT_LIMIT = 999999
SLIP_PRICE_LIMIT = 9999999
SLIP_NAME_LIMIT = 80


def _slip_override_parts(unit_or_payload):
    scope = _text(unit_or_payload.get('scope_level') if isinstance(unit_or_payload, dict) else unit_or_payload['scope_level'])
    if scope not in SCOPE_LEVELS:
        scope = 'customer'
    customer_id = _int_or_none(unit_or_payload.get('customer_id') if isinstance(unit_or_payload, dict) else unit_or_payload['customer_id'])
    site_id = _text(unit_or_payload.get('site_id') if isinstance(unit_or_payload, dict) else unit_or_payload['site_id'])
    department = _text(unit_or_payload.get('department') if isinstance(unit_or_payload, dict) else unit_or_payload['department'])
    if scope == 'customer':
        site_id = ''
        department = ''
    elif scope == 'site':
        department = ''
    return dict(
        delivery_date=_text(unit_or_payload.get('delivery_date') if isinstance(unit_or_payload, dict) else unit_or_payload['delivery_date']),
        customer_id=customer_id,
        scope_level=scope,
        site_id=site_id,
        department=department,
    )


def _slip_override_row(conn, parts, format_name):
    if parts['customer_id'] is None:
        return None
    return conn.execute(
        'SELECT lines_json, note FROM delivery_slip_overrides '
        'WHERE delivery_date=? AND customer_id=? AND scope_level=? AND site_id=? AND department=? AND format=?',
        (
            parts['delivery_date'],
            parts['customer_id'],
            parts['scope_level'],
            parts['site_id'],
            parts['department'],
            format_name,
        ),
    ).fetchone()


def _strict_nonneg_int(value, label):
    if isinstance(value, bool) or value is None or value == '':
        raise ValueError(label + 'を確認してください。')
    if isinstance(value, int):
        number = value
    elif isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            raise ValueError(label + 'を確認してください。')
        number = int(value)
    elif isinstance(value, str) and re.fullmatch(r'0|[1-9]\d*', value.strip()):
        number = int(value.strip())
    else:
        raise ValueError(label + 'を確認してください。')
    if number < 0 or number > SLIP_COUNT_LIMIT:
        raise ValueError(label + 'を確認してください。')
    return number


def _strict_nonneg_price(value):
    if isinstance(value, bool) or value is None or value == '':
        raise ValueError('単価を確認してください。')
    if isinstance(value, (int, float)):
        try:
            number = float(value)
        except OverflowError:
            raise ValueError('単価を確認してください。')
    elif isinstance(value, str):
        try:
            number = float(value.strip())
        except (OverflowError, ValueError):
            raise ValueError('単価を確認してください。')
    else:
        raise ValueError('単価を確認してください。')
    if not math.isfinite(number) or number < 0 or number > SLIP_PRICE_LIMIT:
        raise ValueError('単価を確認してください。')
    if number.is_integer():
        return int(number)
    return number


def _parse_override_lines(items, format_name):
    if not isinstance(items, list):
        raise ValueError('明細を確認してください。')
    if len(items) > SLIP_LINE_LIMIT:
        raise ValueError('明細の行数を確認してください。')
    lines = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError('明細を確認してください。')
        name = _text(item.get('product_name'))
        if not name or len(name) > SLIP_NAME_LIMIT:
            raise ValueError('品名を確認してください。')
        if format_name == 'receipt':
            lines.append(dict(
                product_name=name,
                inbound_count=_strict_nonneg_int(item.get('inbound_count'), '預り数'),
                outbound_count=_strict_nonneg_int(item.get('outbound_count'), '納品数'),
            ))
        else:
            quantity = _strict_nonneg_int(item.get('quantity'), '数量')
            price = _strict_nonneg_price(item.get('unit_price'))
            lines.append(dict(
                product_name=name,
                quantity=quantity,
                unit_price=price,
                amount=quantity * price,
            ))
    return lines


def _load_override_lines(raw, format_name):
    try:
        items = json.loads(raw or '[]')
        return _parse_override_lines(items, format_name)
    except (TypeError, ValueError, json.JSONDecodeError):
        return None


def _apply_slip_override(conn, payload, format_name):
    parts = _slip_override_parts(payload)
    row = _slip_override_row(conn, parts, format_name)
    payload['edited'] = bool(row)
    payload['note'] = _text(row['note']) if row else ''
    if not row:
        return payload
    lines = _load_override_lines(row['lines_json'], format_name)
    if lines is None:
        payload['edited'] = False
        payload['note'] = ''
        return payload
    if format_name == 'receipt':
        payload['receipt_lines'] = lines
    else:
        payload['lines'] = lines
        payload['quantity_total'] = sum(item['quantity'] for item in lines)
        payload['amount_total'] = sum(item['amount'] for item in lines)
    return payload


def _day_slip_lists(conn, user, day, rental_path, stock_path, desk):
    visible_units = _visible_slip_units(conn, user, day, rental_path)
    copy_units = _visible_slip_units(conn, user, day, rental_path, copy_only=True)
    copy_keys = {_slip_group_id(unit) for unit in copy_units}
    visible = []
    for unit in visible_units:
        payload = _slip_payload(unit, rental_path, stock_path, desk)
        payload['copy_flag'] = 1 if _slip_group_id(unit) in copy_keys else 0
        _apply_slip_override(conn, payload, 'receipt')
        copy_override = _slip_override_row(conn, _slip_override_parts(payload), 'copy')
        payload['copy_edited'] = bool(copy_override)
        payload['receipt_edited'] = bool(payload.get('edited'))
        visible.append(payload)
    copy_rows = []
    for unit in copy_units:
        payload = _slip_payload(unit, rental_path, stock_path, desk)
        payload['copy_flag'] = 1
        _apply_slip_override(conn, payload, 'copy')
        payload['copy_edited'] = bool(payload.get('edited'))
        copy_rows.append(payload)
    return visible, copy_rows


def _slip_matches_search(payload, customer_name, site_name, department):
    if customer_name and customer_name not in _text(payload.get('customer_name')) and customer_name not in _text(payload.get('party_name')):
        return False
    if site_name and site_name not in _text(payload.get('site_name')):
        return False
    if department and department not in _text(payload.get('department')):
        return False
    return True


def delivery_slips(path, user, delivery_date=None, rental_path=None, desk=None, stock_path=None, date_from=None, date_to=None, customer_name='', site_name='', department=''):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    search = date_from not in (None, '') or date_to not in (None, '')
    with closing(_connect(path)) as conn:
        _upgrade_delivery_flags(conn, rental_path)
        _upgrade_slip_overrides(conn)
        _attach_flag_customer_ids(conn, rental_path)
        conn.commit()
        if search:
            start = _parse_record_date(date_from or date_to)
            end = _parse_record_date(date_to or date_from)
            if start > end:
                raise ValueError(INVALID_DATE)
            days = [
                _text(row['delivery_date'])
                for row in conn.execute(
                    'SELECT DISTINCT delivery_date FROM confirmations WHERE delivery_date>=? AND delivery_date<=? ORDER BY delivery_date',
                    (start, end),
                )
            ]
            customer_q = _text(customer_name)
            site_q = _text(site_name)
            dept_q = _text(department)
            rows = []
            copy_rows = []
            for day in days:
                visible, copies = _day_slip_lists(conn, user, day, rental_path, stock_path, desk)
                rows.extend(item for item in visible if _slip_matches_search(item, customer_q, site_q, dept_q))
                copy_rows.extend(item for item in copies if _slip_matches_search(item, customer_q, site_q, dept_q))
            return dict(
                delivery_date='',
                date_from=start,
                date_to=end,
                today=_today(),
                rows=rows,
                copy_rows=copy_rows,
            )
        day = _today() if delivery_date in (None, '') else _parse_record_date(delivery_date)
        visible, copy_rows = _day_slip_lists(conn, user, day, rental_path, stock_path, desk)
        return dict(
            delivery_date=day,
            today=_today(),
            rows=visible,
            copy_rows=copy_rows,
        )


def delivery_slip_detail(path, user, confirmation_id, rental_path=None, site_id=None, desk=None, stock_path=None, department=None):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    ident = _int_or_none(confirmation_id)
    if ident is None:
        raise ValueError('確定を確認してください。')
    site = None if site_id is None else _text(site_id)
    dept = None if department is None else _text(department)
    with closing(_connect(path)) as conn:
        _upgrade_delivery_flags(conn, rental_path)
        _upgrade_slip_overrides(conn)
        confirmation = conn.execute('SELECT * FROM confirmations WHERE id=?', (ident,)).fetchone()
        if not confirmation:
            raise ValueError('確定を確認してください。')
        day = _text(confirmation['delivery_date'])
        units = _visible_slip_units(conn, user, day, rental_path)
        copy_units = _visible_slip_units(conn, user, day, rental_path, copy_only=True)
        matched = [
            unit for unit in units
            if ident in unit['confirmation_ids']
            and (site is None or unit['site_id'] == site)
            and (dept is None or unit['department'] == dept or unit['scope_level'] != 'department')
        ]
        if site is None and len(matched) > 1:
            raise ValueError('拠点を確認してください。')
        if not matched:
            sites = _confirmation_sites(conn, ident)
            if site is None:
                site = sites[0]['site_id'] if len(sites) == 1 else None
            if site is None:
                raise ValueError('拠点を確認してください。')
            flag_row = _flag_for_confirmation(conn, confirmation, rental_path, site)
            if not _slip_visible_for_user(user, flag_row):
                raise ValueError(SLIP_NOT_ALLOWED)
            raise ValueError(SLIP_NOT_ALLOWED)
        chosen = matched[0]
        if site is not None and chosen['site_id'] != site and chosen['scope_level'] != 'customer':
            raise ValueError(SLIP_NOT_ALLOWED)
        payload = _slip_payload(chosen, rental_path, stock_path, desk, include_rows=True)
        copy_match = [
            unit for unit in copy_units
            if _slip_group_id(unit) == _slip_group_id(chosen)
        ]
        payload['copy_flag'] = 1 if copy_match else 0
        _apply_slip_override(conn, payload, 'receipt')
        payload['receipt_edited'] = bool(payload.get('edited'))
        if copy_match:
            copy_payload = _slip_payload(copy_match[0], rental_path, stock_path, desk, include_rows=True)
            copy_payload['copy_flag'] = 1
            _apply_slip_override(conn, copy_payload, 'copy')
            copy_payload['copy_edited'] = bool(copy_payload.get('edited'))
            payload['copy_slip'] = copy_payload
            payload['copy_edited'] = copy_payload['copy_edited']
        else:
            payload['copy_slip'] = None
            payload['copy_edited'] = False
        return payload


def save_delivery_slip_override(path, user, body, rental_path=None, desk=None, stock_path=None):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    data = body if isinstance(body, dict) else {}
    action = _text(data.get('action') or 'save')
    format_name = _text(data.get('format'))
    if format_name not in SLIP_OVERRIDE_FORMATS:
        raise ValueError('伝票の形式を確認してください。')
    day = _parse_record_date(data.get('delivery_date'))
    parts = _slip_override_parts(dict(
        delivery_date=day,
        customer_id=data.get('customer_id'),
        scope_level=data.get('scope_level'),
        site_id=data.get('site_id'),
        department=data.get('department'),
    ))
    if parts['customer_id'] is None:
        raise ValueError('顧客を確認してください。')
    with closing(_connect(path)) as conn:
        _upgrade_delivery_flags(conn, rental_path)
        _upgrade_slip_overrides(conn)
        visible, copy_rows = _day_slip_lists(conn, user, day, rental_path, stock_path, desk)
        pool = copy_rows if format_name == 'copy' else visible
        matched = [
            row for row in pool
            if _slip_override_parts(row) == parts
        ]
        if not matched:
            raise ValueError(SLIP_NOT_ALLOWED)
        if action == 'reset':
            conn.execute(
                'DELETE FROM delivery_slip_overrides '
                'WHERE delivery_date=? AND customer_id=? AND scope_level=? AND site_id=? AND department=? AND format=?',
                (parts['delivery_date'], parts['customer_id'], parts['scope_level'], parts['site_id'], parts['department'], format_name),
            )
            conn.commit()
            return dict(ok=True, reset=True)
        if action != 'save':
            raise ValueError('修正の操作を確認してください。')
        if 'lines' not in data:
            raise ValueError('明細を確認してください。')
        lines = _parse_override_lines(data.get('lines'), format_name)
        note = _text(data.get('note'))
        if len(note) > SLIP_NOTE_LIMIT:
            raise ValueError('備考を確認してください。')
        conn.execute(
            'INSERT INTO delivery_slip_overrides('
            'delivery_date, customer_id, scope_level, site_id, department, format, lines_json, note, updated_at, user_id, user_name'
            ') VALUES(?,?,?,?,?,?,?,?,?,?,?) '
            'ON CONFLICT(delivery_date, customer_id, scope_level, site_id, department, format) DO UPDATE SET '
            'lines_json=excluded.lines_json, note=excluded.note, updated_at=excluded.updated_at, '
            'user_id=excluded.user_id, user_name=excluded.user_name',
            (
                parts['delivery_date'],
                parts['customer_id'],
                parts['scope_level'],
                parts['site_id'],
                parts['department'],
                format_name,
                json.dumps(lines, ensure_ascii=False),
                note,
                _now(),
                _user_id(user),
                _text(_user_field(user, 'name')),
            ),
        )
        conn.commit()
        return dict(ok=True, lines=lines, note=note)


def save_site_delivery_setting(path, user, customer_id, site_id, factory_auth_code='', copy_flag=0):
    if not can_manage_delivery_flags(user):
        raise PermissionError('利用者管理の権限が必要です。')
    ident = _int_or_none(customer_id)
    site = _text(site_id)
    if ident is None or not site:
        raise ValueError('顧客と拠点を確認してください。')
    factory = responsible_factory(factory_auth_code)
    flag = 1 if _copy_flag_value(copy_flag) == 1 else 0
    with closing(_connect(path)) as conn:
        _upgrade_delivery_flags(conn)
        _save_site_delivery_flag(conn, ident, site, factory, flag)
        conn.commit()
        row = conn.execute(
            'SELECT customer_id, site_id, factory_auth_code, copy_flag FROM site_delivery_flags '
            'WHERE customer_id=? AND site_id=?',
            (ident, site),
        ).fetchone()
        return dict(
            customer_id=ident,
            site_id=site,
            factory_auth_code=_text(row['factory_auth_code']),
            copy_flag=int(row['copy_flag'] or 0),
            own_branch=responsible_factory(row['factory_auth_code']) == OWN_BRANCH_FACTORY,
        )


def site_delivery_setting(path, user, customer_id, site_id, rental_path=None):
    if not can_manage_delivery_flags(user):
        raise PermissionError('利用者管理の権限が必要です。')
    ident = _int_or_none(customer_id)
    site = _text(site_id)
    if ident is None or not site:
        raise ValueError('顧客と拠点を確認してください。')
    with closing(_connect(path)) as conn:
        _upgrade_delivery_flags(conn, rental_path)
        flag_row = _flag_for_site(conn, ident, site, rental_path)
        factory = responsible_factory(flag_row['factory_auth_code']) if flag_row else ''
        copy_flag = int(flag_row['copy_flag'] or 0) if flag_row else 0
        return dict(
            customer_id=ident,
            site_id=site,
            factory_auth_code=factory,
            copy_flag=copy_flag,
            own_branch=factory == OWN_BRANCH_FACTORY,
        )


def delivery_flags_snapshot(path, customer_ids):
    allowed = {ident for ident in (_int_or_none(x) for x in customer_ids) if ident is not None}
    result = dict(companies={}, sites={}, customers={})
    conn = _readonly(path)
    if conn is None:
        return result

    def value(row):
        return dict(
            factory_auth_code=responsible_factory(row['factory_auth_code']),
            copy_flag=1 if int(row['copy_flag'] or 0) == 1 else 0,
        )

    try:
        names = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'company_delivery_flags' in names:
            for row in conn.execute('SELECT customer_id, factory_auth_code, copy_flag FROM company_delivery_flags'):
                ident = _int_or_none(row['customer_id'])
                if ident in allowed:
                    result['companies'][str(ident)] = value(row)
        if 'site_delivery_flags' in names:
            for row in conn.execute('SELECT customer_id, site_id, factory_auth_code, copy_flag FROM site_delivery_flags'):
                ident = _int_or_none(row['customer_id'])
                if ident in allowed:
                    result['sites'].setdefault(str(ident), {})[_text(row['site_id'])] = value(row)
        if 'customer_delivery_flags' in names:
            for row in conn.execute(
                'SELECT customer_id, factory_auth_code, copy_flag FROM customer_delivery_flags '
                'WHERE customer_id IS NOT NULL ORDER BY customer_code'
            ):
                ident = _int_or_none(row['customer_id'])
                if ident in allowed:
                    result['customers'].setdefault(str(ident), value(row))
    finally:
        conn.close()
    return result


def save_node_delivery_flag(path, user, customer_id, site_id, setting):
    """site_id が空なら会社の設定。setting が None なら設定を外す。"""
    if not can_manage_delivery_flags(user):
        raise PermissionError('担当下請け先と納品書複写フラグは主管理者・管理者が変更してください。')
    ident = _int_or_none(customer_id)
    if ident is None:
        raise ValueError('会社を確認してください。')
    site = _text(site_id)
    with closing(_connect(path)) as conn:
        _upgrade_delivery_flags(conn)
        if setting is None:
            if site:
                conn.execute('DELETE FROM site_delivery_flags WHERE customer_id=? AND site_id=?', (ident, site))
            else:
                conn.execute('DELETE FROM company_delivery_flags WHERE customer_id=?', (ident,))
        elif site:
            _save_site_delivery_flag(conn, ident, site, setting['factory_auth_code'], setting['copy_flag'])
        else:
            conn.execute(
                'INSERT INTO company_delivery_flags(customer_id,factory_auth_code,copy_flag) VALUES(?,?,?) '
                'ON CONFLICT(customer_id) DO UPDATE SET '
                'factory_auth_code=excluded.factory_auth_code, copy_flag=excluded.copy_flag',
                (ident, responsible_factory(setting['factory_auth_code']), _copy_flag_value(setting['copy_flag'])),
            )
        conn.commit()


def factory_flag_of(path, barcode):
    with closing(_connect(path)) as c:
        return _factory_flag_of(c, barcode)


def factory_flag_before(path, record_id):
    with closing(_connect(path)) as c:
        row = c.execute('SELECT factory_flag_before FROM records WHERE id=?', (int(record_id),)).fetchone()
        if not row:
            return None
        return row['factory_flag_before']


def factory_flag_lookup(path, rental_path, stock_path, desk, user, barcode):
    if not can_open(user):
        raise PermissionError('ログインしてから工場フラグを開いてください。')
    found = lookup_barcode(rental_path, stock_path, desk, barcode)
    if not found:
        raise ValueError(NOT_FOUND)
    payload = dict(
        barcode=found['barcode'],
        product_name=found['product_name'],
        factory_flag=_factory_flag_from_path(path, found['barcode']),
    )
    return _payload_with_display_name(payload, rental_path, stock_path, desk)


def _factory_flag_from_path(path, barcode):
    with closing(_connect(path)) as c:
        return _factory_flag_of(c, barcode)


def _factory_flag_barcode_info(rental_path, stock_path, desk, barcode):
    if not rental_path:
        return None
    try:
        return lookup_barcode(rental_path, stock_path, desk, barcode)
    except ValueError:
        return None


def factory_flag_list(path, rental_path=None, stock_path=None, desk=None, user=None):
    if user is not None and not can_open(user):
        raise PermissionError('ログインしてから工場フラグを開いてください。')
    with closing(_connect(path)) as c:
        rows = c.execute(
            'SELECT barcode, status, product_name FROM factory_flags WHERE page_set_at IS NOT NULL ORDER BY barcode'
        ).fetchall()
    items = [
        dict(
            barcode=row['barcode'],
            product_name=row['product_name'],
            factory_flag=_normalize_factory_flag(row['status']),
        )
        for row in rows
    ]
    items = _rows_with_display_names(items, rental_path, stock_path, desk)
    groups = {status: [] for status in FACTORY_FLAG_STATES}
    cleaned = []
    for item in items:
        found = _factory_flag_barcode_info(rental_path, stock_path, desk, item.get('barcode'))
        row = dict(
            barcode=item.get('barcode') or '',
            customer_name=(found or {}).get('customer_name') or '',
            site_name=(found or {}).get('site_name') or '',
            department=(found or {}).get('department') or '',
            wearer_name=(found or {}).get('wearer_name') or '',
            product_name=item.get('product_name') or '',
            size=(found or {}).get('size') or '',
            factory_flag=_normalize_factory_flag(item.get('factory_flag')),
        )
        cleaned.append(row)
        groups[row['factory_flag']].append(row)
    cleaned.sort(key=lambda row: row['barcode'])
    return dict(rows=cleaned, groups=groups, states=list(FACTORY_FLAG_STATES), flow=FACTORY_FLAG_FLOW)


def factory_flag_set(path, rental_path, stock_path, desk, user, barcode, status):
    if not can_open(user):
        raise PermissionError('ログインしてから工場フラグを開いてください。')
    next_status = _text(status)
    if next_status not in FACTORY_FLAG_STATES:
        raise ValueError(INVALID_FACTORY_FLAG)
    found = lookup_barcode(rental_path, stock_path, desk, barcode)
    if not found:
        raise ValueError(NOT_FOUND)
    now = _now()
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        previous = conn.execute(
            'SELECT status, product_name, page_set_at FROM factory_flags WHERE barcode=?',
            (_text(found['barcode']),),
        ).fetchone()
        last_record = conn.execute(
            'SELECT MAX(id) FROM records WHERE barcode=?',
            (_text(found['barcode']),),
        ).fetchone()
        _write_factory_flag(conn, found['barcode'], next_status, found.get('product_name') or '')
        conn.execute(
            'UPDATE factory_flags SET page_set_at=? WHERE barcode=?',
            (now, _text(found['barcode'])),
        )
        _insert_scan_undo(
            conn,
            kind='factory',
            barcode=found['barcode'],
            acted_at=now,
            user=user,
            found=found,
            factory_flag=next_status,
            before=dict(
                existed=bool(previous),
                status=_normalize_factory_flag(previous['status']) if previous else FACTORY_FLAG_NONE,
                product_name=_text(previous['product_name']) if previous else '',
                page_set_at=_text(previous['page_set_at']) if previous and previous['page_set_at'] else '',
                last_record_id=_int_or_none(last_record[0]) if last_record else None,
                after_status=next_status,
                after_page_set_at=now,
            ),
        )
        conn.execute('COMMIT')
    except Exception:
        try:
            conn.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()
    payload = dict(
        ok=True,
        barcode=found['barcode'],
        product_name=found['product_name'],
        factory_flag=next_status,
    )
    return _payload_with_display_name(payload, rental_path, stock_path, desk)


def mark_returned(path, rental_path, stock_path, desk, user, barcode):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    code = _text(barcode)
    if not code:
        raise ValueError('バーコードを入力してください。')
    ensure_unit_delete_columns(rental_path)
    found = lookup_barcode(rental_path, stock_path, desk, code)
    if not found:
        raise ValueError(NOT_FOUND)
    if found.get('deleted'):
        raise ValueError(RETURN_DELETED)
    conn = _rental_write(rental_path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        unit = conn.execute('SELECT * FROM units WHERE barcode=?', (code,)).fetchone()
        if not unit:
            conn.execute('ROLLBACK')
            raise ValueError(NOT_FOUND)
        if int(unit['deleted'] or 0) == 1:
            conn.execute('ROLLBACK')
            raise ValueError(RETURN_DELETED)
        loan = conn.execute(
            'SELECT * FROM loans WHERE unit_id=? AND returned_date IS NULL ORDER BY id DESC LIMIT 1',
            (unit['id'],),
        ).fetchone()
        unreturned = int(unit['unreturned'] or 0)
        if not loan and unreturned == 0:
            conn.execute('ROLLBACK')
            raise ValueError(ALREADY_RETURNED)
        before_return = dict(
            loan_id=loan['id'] if loan else None,
            returned_date=_text(loan['returned_date']) if loan else '',
            unreturned=unreturned,
        )
        today = _today()
        now = datetime.now().isoformat(timespec='seconds')
        if loan:
            conn.execute(
                'UPDATE loans SET returned_date=?, version=version+1, updated_at=? WHERE id=?',
                (today, now, loan['id']),
            )
        conn.execute(
            'UPDATE units SET unreturned=0, version=version+1, updated_at=? WHERE id=?',
            (now, unit['id']),
        )
        action = '着用解除' if loan and _text(loan['relation_type'] if 'relation_type' in loan.keys() else '') == '着用登録' else '返却'
        _emit_rental_event(
            conn,
            unit['customer_id'],
            unit['id'],
            action,
            user,
            dict(loan_id=loan['id'] if loan else None, wearer_id=loan['wearer_id'] if loan else None, date=today, notes=''),
        )
        conn.execute('COMMIT')
    except Exception:
        try:
            conn.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()
    deleted_id = _record_deleted_item(path, rental_path, stock_path, desk, found, 'return', now)
    _write_scan_undo_row(
        path,
        kind='return',
        barcode=found['barcode'],
        acted_at=now,
        user=user,
        found=found,
        rental_path=rental_path,
        deleted_record_id=deleted_id,
        before=dict(
            loan_id=before_return['loan_id'],
            returned_date=before_return['returned_date'],
            unreturned=before_return['unreturned'],
            after_returned_date=today,
            after_unreturned=0,
            last_record_id=_last_record_id(path, found['barcode']),
        ),
    )
    payload = dict(
        ok=True,
        message=RETURN_DONE,
        barcode=found['barcode'],
        product_name=found['product_name'],
    )
    return _payload_with_display_name(payload, rental_path, stock_path, desk)


def mark_deleted(path, rental_path, stock_path, desk, user, barcode):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    code = _text(barcode)
    if not code:
        raise ValueError('バーコードを入力してください。')
    ensure_unit_delete_columns(rental_path)
    found = lookup_barcode(rental_path, stock_path, desk, code)
    if not found:
        raise ValueError(NOT_FOUND)
    conn = _rental_write(rental_path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        unit = conn.execute('SELECT * FROM units WHERE barcode=?', (code,)).fetchone()
        if not unit:
            conn.execute('ROLLBACK')
            raise ValueError(NOT_FOUND)
        if int(unit['deleted'] or 0) == 1:
            conn.execute('ROLLBACK')
            raise ValueError(ALREADY_DELETED)
        before_delete = dict(
            deleted=int(unit['deleted'] or 0),
            deleted_at=_text(unit['deleted_at'] if 'deleted_at' in unit.keys() else ''),
        )
        now = datetime.now().isoformat(timespec='seconds')
        conn.execute(
            'UPDATE units SET deleted=1, deleted_at=?, version=version+1, updated_at=? WHERE id=?',
            (now, now, unit['id']),
        )
        conn.execute('COMMIT')
    except Exception:
        try:
            conn.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()
    deleted_id = _record_deleted_item(path, rental_path, stock_path, desk, found, 'delete', now)
    _write_scan_undo_row(
        path,
        kind='delete',
        barcode=found['barcode'],
        acted_at=now,
        user=user,
        found=found,
        rental_path=rental_path,
        deleted_record_id=deleted_id,
        before=dict(
            deleted=before_delete['deleted'],
            deleted_at=before_delete['deleted_at'],
            after_deleted=1,
            after_deleted_at=now,
            last_record_id=_last_record_id(path, found['barcode']),
        ),
    )
    payload = dict(
        ok=True,
        message=DELETE_DONE,
        barcode=found['barcode'],
        product_name=found['product_name'],
        deleted_at=now,
    )
    return _payload_with_display_name(payload, rental_path, stock_path, desk)


def _inseam_text(value):
    if value is None or value == '':
        return ''
    if isinstance(value, bool):
        return ''
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return str(value)
    return _text(value)


def _unit_inseam_cm(rental_path, barcode):
    code = _text(barcode)
    if not code or not rental_path:
        return None
    conn = _readonly(rental_path)
    if conn is None:
        return None
    try:
        row = conn.execute('SELECT inseam_cm FROM units WHERE barcode=?', (code,)).fetchone()
        if not row:
            return None
        return row['inseam_cm']
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def _deleted_item_snapshot(rental_path, stock_path, desk, found):
    payload = _payload_with_display_name(
        dict(
            barcode=found.get('barcode') or '',
            product_name=found.get('product_name') or '',
        ),
        rental_path,
        stock_path,
        desk,
    )
    return dict(
        barcode=_text(found.get('barcode')),
        customer_id=_int_or_none(found.get('customer_id')),
        customer_name=_text(found.get('customer_name')),
        product_name=_text((payload or {}).get('product_name') or found.get('product_name')),
        size=_text(found.get('size')),
        inseam_cm=_inseam_text(_unit_inseam_cm(rental_path, found.get('barcode'))),
        discarded_on=_today(),
    )


def _record_deleted_item(path, rental_path, stock_path, desk, found, action, acted_at):
    snapshot = _deleted_item_snapshot(rental_path, stock_path, desk, found)
    discarded_on = snapshot['discarded_on']
    if len(discarded_on) != 10 or discarded_on[4] != '-' or discarded_on[7] != '-':
        discarded_on = _today()
    with closing(_connect(path)) as conn:
        conn.execute(
            'INSERT INTO deleted_records(barcode,customer_id,customer_name,product_name,size,inseam_cm,discarded_on,'
            'action,acted_at,site_name,department,wearer_name) '
            'VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
            (
                snapshot['barcode'],
                snapshot['customer_id'],
                snapshot['customer_name'],
                snapshot['product_name'],
                snapshot['size'],
                snapshot['inseam_cm'],
                discarded_on,
                action,
                _text(acted_at).replace('T', ' '),
                _text(found.get('site_name')),
                _text(found.get('department')),
                _text(found.get('wearer_name')),
            ),
        )
        conn.commit()
        return conn.execute('SELECT last_insert_rowid()').fetchone()[0]


def _last_record_id(path, barcode):
    with closing(_connect(path)) as conn:
        row = conn.execute('SELECT MAX(id) FROM records WHERE barcode=?', (_text(barcode),)).fetchone()
        return _int_or_none(row[0]) if row else None


def _insert_scan_undo(conn, kind, barcode, acted_at, user, found, before, factory_flag='', rental_path=None, deleted_record_id=None):
    snapshot = dict(
        barcode=_text((found or {}).get('barcode') or barcode),
        customer_id=_int_or_none((found or {}).get('customer_id')),
        customer_name=_text((found or {}).get('customer_name')),
        product_name=_text((found or {}).get('product_name')),
        size=_text((found or {}).get('size')),
        inseam_cm=_inseam_text(_unit_inseam_cm(rental_path, barcode)) if rental_path else '',
        discarded_on=_today(),
        site_name=_text((found or {}).get('site_name')),
        department=_text((found or {}).get('department')),
        wearer_name=_text((found or {}).get('wearer_name')),
    )
    conn.execute(
        'INSERT INTO scan_undo(kind,barcode,acted_at,user_id,user_name,customer_id,customer_name,site_name,department,'
        'wearer_name,product_name,size,inseam_cm,discarded_on,factory_flag,deleted_record_id,before_json) '
        'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
        (
            kind,
            snapshot['barcode'],
            _text(acted_at).replace('T', ' '),
            _user_id(user),
            _text(_user_field(user, 'name')),
            snapshot['customer_id'],
            snapshot['customer_name'],
            snapshot['site_name'],
            snapshot['department'],
            snapshot['wearer_name'],
            snapshot['product_name'],
            snapshot['size'],
            snapshot['inseam_cm'],
            snapshot['discarded_on'],
            _text(factory_flag),
            _int_or_none(deleted_record_id),
            json.dumps(before or {}, ensure_ascii=False),
        ),
    )


def _write_scan_undo_row(path, kind, barcode, acted_at, user, found, before, rental_path=None, deleted_record_id=None, factory_flag=''):
    with closing(_connect(path)) as conn:
        _insert_scan_undo(
            conn,
            kind=kind,
            barcode=barcode,
            acted_at=acted_at,
            user=user,
            found=found,
            before=before,
            factory_flag=factory_flag,
            rental_path=rental_path,
            deleted_record_id=deleted_record_id,
        )
        conn.commit()


def _parse_history_date(value):
    text = _text(value)
    if not text:
        return ''
    return _parse_record_date(text)


def _history_offset(value):
    if value in (None, ''):
        return 0
    try:
        offset = int(value)
    except (TypeError, ValueError):
        raise ValueError('表示する位置を確認してください。')
    if offset < 0:
        raise ValueError('表示する位置を確認してください。')
    return offset


def _history_customer_id(stock_path, user, customer_id):
    ident = _int_or_none(customer_id)
    if ident is None:
        return None
    if stock_path:
        if not can_open(user):
            raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
        if _stock_customer(stock_path, ident) is None:
            raise ValueError('顧客を確認してください。')
    return ident


def _scan_undo_history(path, user, kind, time_key, date_from=None, date_to=None, customer_id=None, offset=0, stock_path=None):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    if kind not in SCAN_UNDO_KINDS:
        raise ValueError('記録の種類を確認してください。')
    start = _parse_history_date(date_from)
    end = _parse_history_date(date_to)
    ident = _history_customer_id(stock_path, user, customer_id)
    skip = _history_offset(offset)
    action = 'return' if kind == 'return' else ('delete' if kind == 'delete' else '')
    filters = []
    params = []
    if start:
        filters.append('acted_at>=?')
        params.append(start + ' 00:00:00')
    if end:
        filters.append('acted_at<=?')
        params.append(end + ' 23:59:59')
    if ident is not None:
        filters.append('customer_id=?')
        params.append(ident)
    extra = (' AND ' + ' AND '.join(filters)) if filters else ''
    with closing(_connect(path)) as conn:
        if not _scan_undo_ready(conn):
            _upgrade_scan_undo(conn)
        sql = (
            'SELECT id, barcode, customer_id, customer_name, site_name, department, wearer_name, product_name, size, '
            'inseam_cm, discarded_on, factory_flag, acted_at, undone FROM scan_undo WHERE kind=?' + extra
        )
        query_params = [kind] + params
        if action:
            sql += (
                ' UNION ALL SELECT NULL AS id, barcode, customer_id, customer_name, site_name, department, wearer_name, '
                'product_name, size, inseam_cm, discarded_on, \'\' AS factory_flag, acted_at, 0 AS undone '
                "FROM deleted_records WHERE action=? AND acted_at IS NOT NULL AND acted_at<>'' "
                'AND id NOT IN (SELECT deleted_record_id FROM scan_undo WHERE kind=? AND deleted_record_id IS NOT NULL)'
                + extra
            )
            query_params.extend([action, kind] + params)
        sql += ' ORDER BY acted_at DESC, id DESC LIMIT ? OFFSET ?'
        query_params.extend([HISTORY_PAGE_SIZE + 1, skip])
        rows = conn.execute(sql, query_params).fetchall()
    has_more = len(rows) > HISTORY_PAGE_SIZE
    items = []
    for row in rows[:HISTORY_PAGE_SIZE]:
        item = dict(
            id=_int_or_none(row['id']),
            barcode=_text(row['barcode']),
            customer_id=_int_or_none(row['customer_id']),
            customer_name=_text(row['customer_name']),
            site_name=_text(row['site_name']),
            department=_text(row['department']),
            wearer_name=_text(row['wearer_name']),
            product_name=_text(row['product_name']),
            size=_text(row['size']),
            inseam_cm=_text(row['inseam_cm']),
            discarded_on=_text(row['discarded_on']),
            factory_flag=_text(row['factory_flag']),
            undone=bool(int(row['undone'] or 0)),
        )
        item[time_key] = _text(row['acted_at'])
        item['can_undo'] = bool(item['id']) and not item['undone']
        items.append(item)
    return dict(rows=items, has_more=has_more, offset=skip, limit=HISTORY_PAGE_SIZE)


def factory_flag_history(path, user, date_from=None, date_to=None, customer_id=None, offset=0, stock_path=None):
    return _scan_undo_history(path, user, 'factory', 'acted_at', date_from, date_to, customer_id, offset, stock_path)


def returned_history(path, user, date_from=None, date_to=None, customer_id=None, offset=0, stock_path=None):
    return _scan_undo_history(path, user, 'return', 'returned_at', date_from, date_to, customer_id, offset, stock_path)


def deleted_history(path, user, date_from=None, date_to=None, customer_id=None, offset=0, stock_path=None):
    return _scan_undo_history(path, user, 'delete', 'deleted_at', date_from, date_to, customer_id, offset, stock_path)


def _load_before(row):
    try:
        data = json.loads(row['before_json'] or '{}')
    except (TypeError, ValueError, json.JSONDecodeError):
        data = {}
    return data if isinstance(data, dict) else {}


def _later_scan_action(conn, barcode, undo_id):
    later = conn.execute(
        'SELECT 1 FROM scan_undo WHERE barcode=? AND id>? AND undone=0 LIMIT 1',
        (_text(barcode), int(undo_id)),
    ).fetchone()
    return bool(later)


def _later_sort_record(conn, barcode, last_record_id):
    if last_record_id is None:
        row = conn.execute('SELECT 1 FROM records WHERE barcode=? LIMIT 1', (_text(barcode),)).fetchone()
    else:
        row = conn.execute(
            'SELECT 1 FROM records WHERE barcode=? AND id>? LIMIT 1',
            (_text(barcode), int(last_record_id)),
        ).fetchone()
    return bool(row)


def _rental_snapshot_unit(conn, barcode):
    unit = conn.execute('SELECT * FROM units WHERE barcode=?', (_text(barcode),)).fetchone()
    if not unit:
        return None
    loans = [dict(row) for row in conn.execute('SELECT * FROM loans WHERE unit_id=? ORDER BY id', (unit['id'],))]
    return dict(unit=dict(unit), loans=loans)


def _restore_rental_snapshot(conn, snapshot):
    if not snapshot:
        return
    unit = snapshot['unit']
    conn.execute(
        'UPDATE units SET unreturned=?, deleted=?, deleted_at=?, version=?, updated_at=? WHERE id=?',
        (
            unit.get('unreturned'),
            unit.get('deleted'),
            unit.get('deleted_at'),
            unit.get('version'),
            unit.get('updated_at'),
            unit['id'],
        ),
    )
    for loan in snapshot.get('loans') or []:
        conn.execute(
            'UPDATE loans SET returned_date=?, version=?, updated_at=? WHERE id=?',
            (loan.get('returned_date'), loan.get('version'), loan.get('updated_at'), loan['id']),
        )


def undo_scan_action(path, rental_path, user, kind, undo_id):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    if kind not in SCAN_UNDO_KINDS:
        raise ValueError('記録の種類を確認してください。')
    ident = _int_or_none(undo_id)
    if ident is None:
        raise ValueError(UNDO_MISSING)
    with closing(_connect(path)) as conn:
        _upgrade_scan_undo(conn)
        row = conn.execute('SELECT * FROM scan_undo WHERE id=? AND kind=?', (ident, kind)).fetchone()
        if not row or int(row['undone'] or 0):
            raise ValueError(UNDO_MISSING)
        before = _load_before(row)
        barcode = _text(row['barcode'])
        if _later_scan_action(conn, barcode, ident) or _later_sort_record(conn, barcode, before.get('last_record_id')):
            raise ValueError(LATER_ACTION)
        if kind == 'factory':
            current = conn.execute(
                'SELECT status, page_set_at FROM factory_flags WHERE barcode=?',
                (barcode,),
            ).fetchone()
            after_status = _normalize_factory_flag(before.get('after_status') or row['factory_flag'])
            after_page = _text(before.get('after_page_set_at'))
            if not current or _normalize_factory_flag(current['status']) != after_status:
                raise ValueError(LATER_ACTION)
            if after_page and _text(current['page_set_at']) != after_page:
                raise ValueError(LATER_ACTION)
    if kind == 'factory':
        return _undo_factory_flag(path, user, ident, barcode, before)
    return _undo_rental_scan(path, rental_path, user, kind, ident, barcode, before, row['deleted_record_id'])


def _undo_factory_flag(path, user, ident, barcode, before):
    conn = _connect_immediate(path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        row = conn.execute('SELECT * FROM scan_undo WHERE id=? AND kind=?', (ident, 'factory')).fetchone()
        if not row or int(row['undone'] or 0):
            raise ValueError(UNDO_MISSING)
        if _later_scan_action(conn, barcode, ident) or _later_sort_record(conn, barcode, before.get('last_record_id')):
            raise ValueError(LATER_ACTION)
        if before.get('existed'):
            conn.execute(
                'UPDATE factory_flags SET status=?, product_name=?, page_set_at=?, updated_at=? WHERE barcode=?',
                (
                    _normalize_factory_flag(before.get('status')),
                    _text(before.get('product_name')),
                    _text(before.get('page_set_at')) or None,
                    _now(),
                    barcode,
                ),
            )
        else:
            conn.execute('DELETE FROM factory_flags WHERE barcode=?', (barcode,))
        conn.execute(
            'UPDATE scan_undo SET undone=1, undone_at=? WHERE id=? AND undone=0',
            (_now(), ident),
        )
        conn.execute('COMMIT')
    except Exception:
        try:
            conn.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()
    return dict(ok=True, id=ident, barcode=barcode)


def _undo_rental_scan(path, rental_path, user, kind, ident, barcode, before, deleted_record_id):
    ensure_unit_delete_columns(rental_path)
    rental = _rental_write(rental_path)
    snapshot = None
    try:
        rental.execute('BEGIN IMMEDIATE')
        snapshot = _rental_snapshot_unit(rental, barcode)
        if not snapshot:
            rental.execute('ROLLBACK')
            raise ValueError(NOT_FOUND)
        unit = snapshot['unit']
        now = datetime.now().isoformat(timespec='seconds')
        if kind == 'return':
            if int(unit.get('unreturned') or 0) != int(before.get('after_unreturned') or 0):
                rental.execute('ROLLBACK')
                raise ValueError(LATER_ACTION)
            loan_id = _int_or_none(before.get('loan_id'))
            if loan_id is not None:
                loan = rental.execute('SELECT * FROM loans WHERE id=?', (loan_id,)).fetchone()
                if not loan or _text(loan['returned_date']) != _text(before.get('after_returned_date')):
                    rental.execute('ROLLBACK')
                    raise ValueError(LATER_ACTION)
                previous_date = _text(before.get('returned_date')) or None
                rental.execute(
                    'UPDATE loans SET returned_date=?, version=version+1, updated_at=? WHERE id=?',
                    (previous_date, now, loan_id),
                )
            rental.execute(
                'UPDATE units SET unreturned=?, version=version+1, updated_at=? WHERE id=?',
                (int(before.get('unreturned') or 0), now, unit['id']),
            )
        else:
            if int(unit.get('deleted') or 0) != 1:
                rental.execute('ROLLBACK')
                raise ValueError(LATER_ACTION)
            previous_deleted_at = _text(before.get('deleted_at'))
            rental.execute(
                'UPDATE units SET deleted=?, deleted_at=?, version=version+1, updated_at=? WHERE id=?',
                (int(before.get('deleted') or 0), previous_deleted_at, now, unit['id']),
            )
        sort = _connect_immediate(path)
        sort_done = False
        current = None
        try:
            sort.execute('BEGIN IMMEDIATE')
            current = sort.execute('SELECT * FROM scan_undo WHERE id=? AND kind=?', (ident, kind)).fetchone()
            if not current or int(current['undone'] or 0):
                raise ValueError(UNDO_MISSING)
            if _later_scan_action(sort, barcode, ident) or _later_sort_record(sort, barcode, before.get('last_record_id')):
                raise ValueError(LATER_ACTION)
            record_id = _int_or_none(deleted_record_id)
            if record_id is not None:
                sort.execute('DELETE FROM deleted_records WHERE id=?', (record_id,))
            sort.execute(
                'UPDATE scan_undo SET undone=1, undone_at=? WHERE id=? AND undone=0',
                (_now(), ident),
            )
            sort.execute('COMMIT')
            sort_done = True
        except Exception:
            try:
                sort.execute('ROLLBACK')
            except sqlite3.Error:
                pass
            raise
        finally:
            sort.close()
        try:
            rental.execute('COMMIT')
        except Exception:
            if sort_done:
                _revert_sort_undo(path, ident, kind, deleted_record_id, current)
            raise
    except Exception:
        try:
            rental.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        raise
    finally:
        rental.close()
    return dict(ok=True, id=ident, barcode=barcode)


def _revert_sort_undo(path, ident, kind, deleted_record_id, current):
    with closing(_connect(path)) as conn:
        conn.execute(
            'UPDATE scan_undo SET undone=0, undone_at=NULL WHERE id=? AND kind=?',
            (ident, kind),
        )
        record_id = _int_or_none(deleted_record_id)
        if record_id is not None and current is not None:
            conn.execute(
                'INSERT OR IGNORE INTO deleted_records(id,barcode,customer_id,customer_name,product_name,size,inseam_cm,'
                'discarded_on,action,acted_at,site_name,department,wearer_name) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                (
                    record_id,
                    _text(current['barcode']),
                    _int_or_none(current['customer_id']),
                    _text(current['customer_name']),
                    _text(current['product_name']),
                    _text(current['size']),
                    _text(current['inseam_cm']),
                    _text(current['discarded_on']) or _today(),
                    'return' if kind == 'return' else 'delete',
                    _text(current['acted_at']),
                    _text(current['site_name']),
                    _text(current['department']),
                    _text(current['wearer_name']),
                ),
            )
        conn.commit()


def _parse_month(value):
    text = _text(value)
    if not text:
        return _today()[:7]
    try:
        parsed = datetime.strptime(text + '-01', '%Y-%m-%d')
    except ValueError:
        raise ValueError(INVALID_MONTH)
    month = parsed.strftime('%Y-%m')
    if month != text:
        raise ValueError(INVALID_MONTH)
    return month


def deleted_data(path, user, month=None, customer_id=None):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    selected_month = _parse_month(month)
    ident = _int_or_none(customer_id)
    with closing(_connect(path)) as conn:
        customers = []
        seen = set()
        for row in conn.execute(
            'SELECT customer_id, customer_name FROM deleted_records ORDER BY customer_name, customer_id, id'
        ):
            key = (_int_or_none(row['customer_id']), _text(row['customer_name']))
            if key in seen:
                continue
            seen.add(key)
            customers.append(dict(id=key[0], name=key[1]))
        sql = (
            'SELECT barcode, customer_id, customer_name, product_name, size, inseam_cm, discarded_on '
            'FROM deleted_records WHERE discarded_on LIKE ?'
        )
        params = [selected_month + '-%']
        if ident is not None:
            sql += ' AND customer_id=?'
            params.append(ident)
        sql += ' ORDER BY discarded_on DESC, id DESC'
        rows = [
            dict(
                barcode=_text(row['barcode']),
                customer_id=_int_or_none(row['customer_id']),
                customer_name=_text(row['customer_name']),
                product_name=_text(row['product_name']),
                size=_text(row['size']),
                inseam_cm=_text(row['inseam_cm']),
                discarded_on=_text(row['discarded_on']),
            )
            for row in conn.execute(sql, params)
        ]
    return dict(month=selected_month, today=_today(), customers=customers, rows=rows)


def _exchanges_for_confirmation(conn, customer_id, open_rows):
    matched = []
    seen = set()
    for row in conn.execute(
        'SELECT * FROM exchanges WHERE cancelled=0 AND customer_id=? AND confirmation_id IS NULL '
        'AND status IN (?, ?) ORDER BY id',
        (customer_id, EXCHANGE_PENDING, EXCHANGE_ISSUED),
    ):
        item = dict(row)
        if item['id'] in seen:
            continue
        seen.add(item['id'])
        matched.append(item)
    return matched


def _confirmation_exchange_payload(rows):
    payload = []
    for row in rows or []:
        new_barcode = _text(row.get('new_barcode'))
        status = EXCHANGE_ISSUED if new_barcode else EXCHANGE_PENDING
        payload.append(dict(
            exchange_id=row['id'],
            old_barcode=_text(row.get('old_barcode')),
            new_barcode=new_barcode,
            status=status,
        ))
    return payload


def _confirmation_exchanges_for(path, confirmation_id):
    with closing(_connect(path)) as conn:
        return [
            dict(
                old_barcode=_text(row['old_barcode']),
                new_barcode=_text(row['new_barcode']),
                status=_text(row['status']) or EXCHANGE_PENDING,
            )
            for row in conn.execute(
                'SELECT old_barcode, new_barcode, status FROM confirmation_exchanges WHERE confirmation_id=? ORDER BY id',
                (confirmation_id,),
            )
        ]


def _connect_sort_and_rental(sort_path, rental_path):
    if rental_path in (None, ''):
        raise ValueError(RETURN_FAILED)
    rental_target = Path(rental_path)
    if not rental_target.exists():
        raise ValueError(RETURN_FAILED)
    conn = sqlite3.connect(sort_path, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    conn.execute('ATTACH DATABASE ? AS rentaldb', (str(rental_target),))
    return conn


def _active_exchange_for_barcode(conn, barcode):
    return conn.execute(
        'SELECT * FROM exchanges WHERE old_barcode=? AND cancelled=0 ORDER BY id DESC LIMIT 1',
        (barcode,),
    ).fetchone()


def _exchange_list_row(row):
    item = dict(row)
    status = _text(item.get('status')) or EXCHANGE_PENDING
    new_barcode = _text(item.get('new_barcode'))
    return dict(
        id=item['id'],
        old_barcode=_text(item.get('old_barcode')),
        new_barcode=new_barcode,
        customer_id=_int_or_none(item.get('customer_id')),
        customer_name=_text(item.get('customer_name')),
        wearer_id=_int_or_none(item.get('wearer_id')),
        wearer_name=_text(item.get('wearer_name')) or NO_WEARER,
        site_id=_text(item.get('site_id')),
        site_name=_text(item.get('site_name')),
        department=_text(item.get('department')),
        category=_text(item.get('category')),
        customer_product_id=_int_or_none(item.get('customer_product_id')),
        product_name=_text(item.get('product_name')),
        size=_text(item.get('size')),
        inseam_cm=_text(item.get('inseam_cm')),
        contract_id=_int_or_none(item.get('contract_id')),
        accepted_at=_text(item.get('accepted_at')),
        page=_text(item.get('page')),
        status=status,
        can_cancel=status == EXCHANGE_PENDING and not int(item.get('cancelled') or 0),
    )


def list_exchanges(path, user, customer_id=None, pending_only=False):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    ident = _int_or_none(customer_id)
    with closing(_connect(path)) as conn:
        sql = 'SELECT * FROM exchanges WHERE cancelled=0'
        args = []
        if pending_only:
            sql += ' AND status=?'
            args.append(EXCHANGE_PENDING)
        if ident is not None:
            sql += ' AND customer_id=?'
            args.append(ident)
        sql += ' ORDER BY id DESC'
        return dict(rows=[_exchange_list_row(row) for row in conn.execute(sql, args)])


def pending_exchanges(path, customer_id=None):
    ident = _int_or_none(customer_id)
    target = Path(path)
    if not target.exists():
        return dict(rows=[])
    with closing(_connect(path)) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'exchanges' not in tables:
            return dict(rows=[])
        sql = 'SELECT * FROM exchanges WHERE cancelled=0 AND status=?'
        args = [EXCHANGE_PENDING]
        if ident is not None:
            sql += ' AND customer_id=?'
            args.append(ident)
        sql += ' ORDER BY id DESC'
        return dict(rows=[_exchange_list_row(row) for row in conn.execute(sql, args)])


def _schema_table(schema, name):
    return (schema + '.' + name) if schema else name


def accept_exchange_on_conn(conn, rental_path, stock_path, desk, user, barcode, page, found=None, rental_schema='', sort_schema=''):
    """同一接続・同一トランザクション内で交換受付する。呼び出し側が BEGIN/COMMIT する。"""
    code = _text(barcode)
    kind = _text(page)
    if kind not in EXCHANGE_PAGES:
        raise ValueError('入荷か出荷を選んでください。')
    if found is None:
        found = lookup_barcode(rental_path, stock_path, desk, code)
    if not found:
        raise ValueError(NOT_FOUND)
    if found.get('deleted'):
        raise ValueError(RETURN_DELETED)
    now = _now()
    today = _today()
    units = _schema_table(rental_schema, 'units')
    loans = _schema_table(rental_schema, 'loans')
    wearers = _schema_table(rental_schema, 'wearers')
    contracts = _schema_table(rental_schema, 'contracts')
    exchanges = _schema_table(sort_schema, 'exchanges')
    existing = conn.execute(
        'SELECT * FROM ' + exchanges + ' WHERE old_barcode=? AND cancelled=0 ORDER BY id DESC LIMIT 1',
        (code,),
    ).fetchone()
    if existing and _text(existing['status']) == EXCHANGE_PENDING:
        raise ValueError(EXCHANGE_ALREADY_PENDING)
    if existing and _text(existing['status']) == EXCHANGE_ISSUED:
        raise ValueError(EXCHANGE_ALREADY_ISSUED)
    unit = conn.execute('SELECT * FROM ' + units + ' WHERE barcode=?', (code,)).fetchone()
    if not unit:
        raise ValueError(NOT_FOUND)
    if int(unit['deleted'] or 0) == 1:
        raise ValueError(RETURN_DELETED)
    loan = conn.execute(
        'SELECT * FROM ' + loans + ' WHERE unit_id=? AND returned_date IS NULL ORDER BY id DESC LIMIT 1',
        (unit['id'],),
    ).fetchone()
    unreturned = int(unit['unreturned'] or 0)
    held = False
    try:
        import web_request_rental_status as rental_status
        held = rental_status.has_hold(conn, unit_id=unit['id'], schema=rental_schema)
    except Exception:
        held = False
    latest = conn.execute(
        'SELECT * FROM ' + loans + ' WHERE unit_id=? ORDER BY id DESC LIMIT 1',
        (unit['id'],),
    ).fetchone()
    exchange_returned = bool(
        latest and _text(latest['returned_date']) and _text(latest['return_notes']) == '未返却（交換）'
    )
    if not loan and unreturned == 0 and not held and not exchange_returned:
        raise ValueError(ALREADY_RETURNED)
    info_loan = loan or latest
    wearer = None
    contract = None
    if info_loan:
        wearer = conn.execute('SELECT * FROM ' + wearers + ' WHERE id=?', (info_loan['wearer_id'],)).fetchone()
        try:
            contract = conn.execute('SELECT * FROM ' + contracts + ' WHERE id=?', (info_loan['contract_id'],)).fetchone()
        except sqlite3.Error:
            contract = None
    returned_before = info_loan['returned_date'] if info_loan else None
    stamp = datetime.now().isoformat(timespec='seconds')
    if loan:
        conn.execute(
            'UPDATE ' + loans + ' SET returned_date=?, version=version+1, updated_at=? WHERE id=? AND returned_date IS NULL',
            (today, stamp, loan['id']),
        )
    conn.execute(
        'UPDATE ' + units + ' SET unreturned=0, version=version+1, updated_at=? WHERE id=?',
        (stamp, unit['id']),
    )
    try:
        import web_request_rental_status as rental_status
        rental_status.clear_hold_for_unit(conn, unit['id'], schema=rental_schema)
    except Exception:
        pass
    after_unit = conn.execute('SELECT * FROM ' + units + ' WHERE id=?', (unit['id'],)).fetchone()
    after_loan = conn.execute('SELECT * FROM ' + loans + ' WHERE id=?', (info_loan['id'],)).fetchone() if info_loan else None
    if int(after_unit['unreturned'] or 0) != 0 or (loan and not _text(after_loan['returned_date'])):
        raise ValueError(RETURN_FAILED)
    site_id = _text(wearer['site_id']) if wearer else _text(found.get('site_id'))
    department = _text(wearer['department']) if wearer else _text(found.get('department'))
    category = ''
    if contract:
        category = group_category(contract['service_type']) or ''
    elif found.get('category'):
        category = _text(found.get('category'))
    wearer_name = _text(wearer['name']) if wearer else (_text(found.get('wearer_name')) or NO_WEARER)
    cur = conn.execute(
        'INSERT INTO ' + exchanges + '(old_barcode,new_barcode,customer_id,customer_name,site_id,site_name,department,category,'
        'wearer_id,wearer_name,customer_product_id,product_name,size,inseam_cm,contract_id,accepted_at,user_id,user_name,page,status,'
        'loan_id,returned_date_before,unreturned_before,returned_date_after,unit_version_after,loan_version_after) '
        'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
        (
            code,
            '',
            _int_or_none(unit['customer_id']),
            _text(found.get('customer_name')),
            site_id,
            _site_name(desk, site_id),
            department,
            category,
            info_loan['wearer_id'] if info_loan else None,
            wearer_name or NO_WEARER,
            _int_or_none(unit['customer_product_id']),
            _text(found.get('product_name')),
            _text(unit['size']),
            _inseam_text(unit['inseam_cm'] if 'inseam_cm' in unit.keys() else None),
            info_loan['contract_id'] if info_loan else None,
            now,
            _user_field(user, 'id', None),
            _text(_user_field(user, 'name')),
            kind,
            EXCHANGE_PENDING,
            info_loan['id'] if info_loan else None,
            returned_before,
            unreturned,
            today,
            int(after_unit['version'] or 0),
            int(after_loan['version'] or 0) if after_loan else None,
        ),
    )
    saved = conn.execute('SELECT * FROM ' + exchanges + ' WHERE id=?', (cur.lastrowid,)).fetchone()
    payload = _exchange_list_row(saved)
    payload['ok'] = True
    payload['message'] = EXCHANGE_PENDING
    return payload


def accept_exchange(path, rental_path, stock_path, desk, user, barcode, page):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    code = _text(barcode)
    if not code:
        raise ValueError('バーコードを入力してください。')
    kind = _text(page)
    if kind not in EXCHANGE_PAGES:
        raise ValueError('入荷か出荷を選んでください。')
    ensure_unit_delete_columns(rental_path)
    found = lookup_barcode(rental_path, stock_path, desk, code)
    if not found:
        raise ValueError(NOT_FOUND)
    if found.get('deleted'):
        raise ValueError(RETURN_DELETED)
    conn = _connect_sort_and_rental(path, rental_path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        payload = accept_exchange_on_conn(
            conn, rental_path, stock_path, desk, user, code, kind,
            found=found, rental_schema='rentaldb', sort_schema='',
        )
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


def cancel_exchange(path, rental_path, user, exchange_id):
    if not can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')
    try:
        ident = int(exchange_id)
    except (TypeError, ValueError):
        raise ValueError(EXCHANGE_NOT_PENDING)
    now = _now()
    conn = _connect_sort_and_rental(path, rental_path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        row = conn.execute('SELECT * FROM exchanges WHERE id=?', (ident,)).fetchone()
        if not row or int(row['cancelled'] or 0):
            raise ValueError(EXCHANGE_NOT_PENDING)
        if row['confirmation_id']:
            raise ValueError(EXCHANGE_CONFIRMED_LOCKED)
        if _text(row['status']) == EXCHANGE_ISSUED or _text(row['new_barcode']):
            raise ValueError(EXCHANGE_ISSUED_LOCKED)
        if _text(row['status']) != EXCHANGE_PENDING:
            raise ValueError(EXCHANGE_NOT_PENDING)
        unit = conn.execute('SELECT * FROM rentaldb.units WHERE barcode=?', (row['old_barcode'],)).fetchone()
        if not unit or int(unit['deleted'] or 0) == 1:
            raise ValueError(EXCHANGE_LATER_ACTION)
        loan = None
        if row['loan_id']:
            loan = conn.execute('SELECT * FROM rentaldb.loans WHERE id=?', (row['loan_id'],)).fetchone()
        active = conn.execute(
            'SELECT id FROM rentaldb.loans WHERE unit_id=? AND returned_date IS NULL LIMIT 1',
            (unit['id'],),
        ).fetchone()
        if (
            int(unit['unreturned'] or 0) != 0
            or int(unit['version'] or 0) != int(row['unit_version_after'] or 0)
            or (loan and _text(loan['returned_date']) != _text(row['returned_date_after']))
            or (loan and int(loan['version'] or 0) != int(row['loan_version_after'] or 0))
            or active
        ):
            raise ValueError(EXCHANGE_LATER_ACTION)
        stamp = datetime.now().isoformat(timespec='seconds')
        if loan:
            conn.execute(
                'UPDATE rentaldb.loans SET returned_date=?, version=version+1, updated_at=? WHERE id=?',
                (row['returned_date_before'], stamp, loan['id']),
            )
        conn.execute(
            'UPDATE rentaldb.units SET unreturned=?, version=version+1, updated_at=? WHERE id=?',
            (int(row['unreturned_before'] or 0), stamp, unit['id']),
        )
        conn.execute(
            'UPDATE exchanges SET cancelled=1, cancelled_at=?, status=? WHERE id=? AND cancelled=0 AND status=?',
            (now, EXCHANGE_PENDING, ident, EXCHANGE_PENDING),
        )
        conn.execute('COMMIT')
    except Exception:
        try:
            conn.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()
    return dict(ok=True, id=ident)


def exchange_issue_target(path, exchange_id, conn=None, schema=''):
    try:
        ident = int(exchange_id)
    except (TypeError, ValueError):
        raise ValueError(EXCHANGE_NOT_PENDING)
    table = _schema_table(schema, 'exchanges')
    if conn is not None:
        row = conn.execute('SELECT * FROM ' + table + ' WHERE id=?', (ident,)).fetchone()
        if not row or int(row['cancelled'] or 0) or _text(row['status']) != EXCHANGE_PENDING or _text(row['new_barcode']):
            raise ValueError(EXCHANGE_NOT_PENDING)
        return _exchange_list_row(row)
    target = Path(path)
    if not target.exists():
        raise ValueError(EXCHANGE_NOT_PENDING)
    with closing(_connect(path)) as own:
        row = own.execute('SELECT * FROM exchanges WHERE id=?', (ident,)).fetchone()
        if not row or int(row['cancelled'] or 0) or _text(row['status']) != EXCHANGE_PENDING or _text(row['new_barcode']):
            raise ValueError(EXCHANGE_NOT_PENDING)
        return _exchange_list_row(row)


def mark_exchange_issued(conn, exchange_id, new_barcode, issued_at=None, schema=''):
    ident = int(exchange_id)
    code = _text(new_barcode)
    if not code:
        raise ValueError(EXCHANGE_NOT_PENDING)
    stamp = issued_at or _now()
    table = (schema + '.exchanges') if schema else 'exchanges'
    updated = conn.execute(
        f"UPDATE {table} SET new_barcode=?, status=?, issued_at=? WHERE id=? AND cancelled=0 AND status=? AND IFNULL(new_barcode,'')=''",
        (code, EXCHANGE_ISSUED, stamp, ident, EXCHANGE_PENDING),
    )
    if updated.rowcount != 1:
        raise ValueError(EXCHANGE_NOT_PENDING)
    return True


def _day_text(value):
    text = _text(value)
    if not text:
        return ''
    if len(text) >= 10 and text[4] == '-' and text[7] == '-':
        return text[:10]
    digits = ''.join(ch for ch in text if ch.isdigit())
    if len(digits) >= 8:
        return digits[:4] + '-' + digits[4:6] + '-' + digits[6:8]
    return ''


def _later_day(current, candidate):
    day = _day_text(candidate)
    if not day:
        return current
    if not current or day > current:
        return day
    return current


def last_move_dates_for_barcode(sort_path, rental_path, barcode):
    """最終入荷日・最終出荷日。工場の入出荷記録、貸与の開始・返却日、取込控えを使う。"""
    code = _text(barcode)
    last_in = ''
    last_out = ''
    if not code:
        return dict(last_inbound_date='', last_outbound_date='')
    sort_file = Path(sort_path) if sort_path not in (None, '') else None
    if sort_file and sort_file.exists():
        try:
            with closing(_connect(sort_path)) as conn:
                tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if 'records' in tables:
                    for row in conn.execute(
                        'SELECT direction, recorded_at FROM records WHERE barcode=? AND cancelled=0',
                        (code,),
                    ):
                        if row['direction'] == '入荷':
                            last_in = _later_day(last_in, row['recorded_at'])
                        elif row['direction'] == '出荷':
                            last_out = _later_day(last_out, row['recorded_at'])
        except sqlite3.Error:
            pass
    rental_file = Path(rental_path) if rental_path not in (None, '') else None
    if rental_file and rental_file.exists():
        conn = _readonly(rental_path)
        if conn is not None:
            try:
                unit = conn.execute('SELECT id FROM units WHERE barcode=?', (code,)).fetchone()
                if unit:
                    for row in conn.execute(
                        'SELECT issued_date, returned_date FROM loans WHERE unit_id=?',
                        (unit['id'],),
                    ):
                        last_out = _later_day(last_out, row['issued_date'])
                        last_in = _later_day(last_in, row['returned_date'])
                    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                    if 'unit_legacy' in tables:
                        legacy = conn.execute(
                            'SELECT payload FROM unit_legacy WHERE unit_id=?',
                            (unit['id'],),
                        ).fetchone()
                        if legacy:
                            try:
                                payload = json.loads(legacy['payload'] or '{}')
                            except (TypeError, ValueError, json.JSONDecodeError):
                                payload = {}
                            if isinstance(payload, dict):
                                last_in = _later_day(last_in, payload.get('最終入荷日'))
                                last_out = _later_day(last_out, payload.get('最終出荷日'))
            except sqlite3.Error:
                pass
            finally:
                conn.close()
    return dict(last_inbound_date=last_in, last_outbound_date=last_out)


def latest_scan_undo_id(path, barcode, kind):
    code = _text(barcode)
    if not code or kind not in SCAN_UNDO_KINDS:
        return None
    target = Path(path) if path not in (None, '') else None
    if not target or not target.exists():
        return None
    try:
        with closing(_connect(path)) as conn:
            _upgrade_scan_undo(conn)
            row = conn.execute(
                'SELECT id FROM scan_undo WHERE barcode=? AND kind=? AND undone=0 ORDER BY id DESC LIMIT 1',
                (code, kind),
            ).fetchone()
            return int(row['id']) if row else None
    except sqlite3.Error:
        return None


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
