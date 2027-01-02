"""料金: レンタル／リースの月額と、リース／CLのクリーニング料金。既存の着用者・契約・貸与は変更しない。"""
from calendar import monthrange
from contextlib import contextmanager
from datetime import date, datetime
import json
import sqlite3

DIVISOR_MONTH_DAYS = 'month_days'
DIVISOR_THIRTY = 'thirty'
DIVISORS = (DIVISOR_MONTH_DAYS, DIVISOR_THIRTY)
FEE_MAX = 99_999_999
UNSET_LABEL = '料金未設定'
CLEANING_UNSET_LABEL = '単価未設定'
EMPTY_DEPARTMENT = '部署未設定'
SITE_ALL = 'all'
SITE_UNASSIGNED = '__unassigned__'
DEPARTMENT_ALL = 'all'
DEPARTMENT_EMPTY = '__empty__'
FEE_SERVICE_TYPES = ('レンタル', 'リース')
KIND_RENTAL = 'レンタル'
KIND_LEASE = 'リース'
KIND_CL = 'CL'
KINDS = (KIND_RENTAL, KIND_LEASE, KIND_CL)
CONFIRM_SERVICE_TYPES = ('レンタル', 'リース', 'CL', 'クリーニングのみ')
_FEE_SERVICE_SQL = ','.join('?' for _ in FEE_SERVICE_TYPES)
_CONFIRM_SERVICE_SQL = ','.join('?' for _ in CONFIRM_SERVICE_TYPES)


def is_fee_service_type(value):
    return str(value or '') in FEE_SERVICE_TYPES


KIND_ALL = 'all'


def parse_kind(value):
    raw = '' if value is None else str(value).strip()
    if not raw:
        return KIND_RENTAL
    if raw in ('all', 'すべて'):
        return KIND_ALL
    if raw in ('CL', 'クリーニングのみ'):
        return KIND_CL
    if raw in KINDS:
        return raw
    raise ValueError('区分を確認してください。')


def monthly_service_types(kind):
    if kind == KIND_LEASE:
        return ('リース',)
    if kind == KIND_RENTAL:
        return ('レンタル',)
    return ()


FEE_SCHEMA = """
CREATE TABLE IF NOT EXISTS rental_fee_settings(
    customer_id INTEGER PRIMARY KEY,
    divisor TEXT NOT NULL DEFAULT 'month_days'
);
CREATE TABLE IF NOT EXISTS rental_contract_fees(
    contract_id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL,
    monthly_fee INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS rental_contract_fees_customer ON rental_contract_fees(customer_id, contract_id);
CREATE TABLE IF NOT EXISTS rental_wearer_fees(
    wearer_id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL,
    monthly_fee INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS rental_wearer_fees_customer ON rental_wearer_fees(customer_id, wearer_id);
CREATE TABLE IF NOT EXISTS rental_fee_periods(
    customer_id INTEGER NOT NULL,
    wearer_id INTEGER NOT NULL,
    month TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    PRIMARY KEY(wearer_id, month)
);
CREATE INDEX IF NOT EXISTS rental_fee_periods_customer ON rental_fee_periods(customer_id, month, wearer_id);
CREATE TABLE IF NOT EXISTS rental_fee_closing_days(
    customer_id INTEGER NOT NULL,
    site_id TEXT NOT NULL DEFAULT '',
    closing_day INTEGER NOT NULL,
    PRIMARY KEY(customer_id, site_id)
);
CREATE TABLE IF NOT EXISTS rental_fee_billing_status(
    customer_id INTEGER NOT NULL,
    site_id TEXT NOT NULL DEFAULT '',
    month TEXT NOT NULL,
    billed INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT '',
    PRIMARY KEY(customer_id, site_id, month)
);
CREATE TABLE IF NOT EXISTS rental_fee_invoices(
    customer_id INTEGER NOT NULL,
    month TEXT NOT NULL,
    kind TEXT NOT NULL,
    scope TEXT NOT NULL,
    site_id TEXT NOT NULL DEFAULT '',
    payload TEXT NOT NULL,
    confirmed_at TEXT NOT NULL DEFAULT '',
    confirmed_by INTEGER,
    PRIMARY KEY(customer_id, month, kind, scope, site_id)
);
"""


@contextmanager
def connection(path):
    c = sqlite3.connect(path, timeout=15)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    try:
        yield c
    finally:
        c.close()


def can_write(user):
    # sqlite3.Row（実ログイン）と辞書のどちらでも同じ判定にする。
    return bool(user and not user['must_change'] and (user['role'] in ('owner', 'sales') or user['manage']))


def scope(data, cid):
    if type(cid) is not int or cid < 1:
        raise ValueError('顧客を確認してください。')
    if cid not in {x['id'] for x in data.get('customers') or []}:
        raise PermissionError('この顧客を扱う権限がありません。')
    return cid


def integer(value, label, minimum=1, maximum=2147483647):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(label + 'を確認してください。')
    return value


def ensure_tables(path):
    c = sqlite3.connect(path, timeout=15)
    try:
        existing = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        needed = {
            'rental_fee_settings', 'rental_contract_fees', 'rental_wearer_fees', 'rental_fee_periods',
            'rental_fee_closing_days', 'rental_fee_billing_status', 'rental_fee_invoices',
        }
        if needed <= existing:
            return
        c.executescript(FEE_SCHEMA)
        c.commit()
    finally:
        c.close()


def parse_month(value, *, required=False):
    raw = '' if value is None else str(value).strip()
    if not raw:
        if required:
            raise ValueError('対象月を確認してください。')
        today = date.today()
        return f'{today.year:04d}-{today.month:02d}'
    if len(raw) != 7 or raw[4] != '-':
        raise ValueError('対象月を確認してください。')
    try:
        year = int(raw[:4])
        month = int(raw[5:])
        date(year, month, 1)
    except ValueError:
        raise ValueError('対象月を確認してください。')
    return f'{year:04d}-{month:02d}'


def month_bounds(month):
    month = parse_month(month, required=True)
    year = int(month[:4])
    mon = int(month[5:])
    last = monthrange(year, mon)[1]
    return date(year, mon, 1), date(year, mon, last), last


def parse_iso_day(value):
    raw = str(value or '').strip()
    if not raw:
        return None
    try:
        parsed = date.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.isoformat() != raw:
        return None
    return parsed


def in_month(day, month_start, month_end):
    return bool(day and month_start <= day <= month_end)


def wearer_start_date(wearer):
    return parse_iso_day(wearer.get('service_start_date')) or parse_iso_day(wearer.get('joined_date'))


def inclusive_days(start, end):
    if not start or not end or end < start:
        return 0
    return (end - start).days + 1


def divisor_days(divisor, month_day_count):
    if divisor == DIVISOR_THIRTY:
        return 30
    return month_day_count


def prorate_amount(monthly_fee, days, divisor, *, full_month):
    if monthly_fee is None:
        return None
    fee = int(monthly_fee)
    if full_month:
        return fee
    if days <= 0 or divisor <= 0:
        return 0
    if days > divisor:
        return fee
    return (fee * days) // divisor


def tax_amount(subtotal):
    return (int(subtotal) * 10) // 100


def auto_period(wearer, month_start, month_end):
    start = wearer_start_date(wearer)
    left = parse_iso_day(wearer.get('left_date'))
    scheduled = parse_iso_day(wearer.get('leave_scheduled_date'))
    start_in = in_month(start, month_start, month_end)
    left_in = in_month(left, month_start, month_end)
    scheduled_in = in_month(scheduled, month_start, month_end)
    if left and left > month_end:
        if start_in:
            return start, month_end
        return month_start, month_end
    if start_in and left_in:
        return start, left
    if start_in and scheduled_in and not left_in:
        return start, scheduled
    if start_in:
        return start, month_end
    if left_in:
        return month_start, left
    if scheduled_in:
        return month_start, scheduled
    return month_start, month_end


def is_full_month(period_start, period_end, month_start, month_end):
    return period_start == month_start and period_end == month_end


def rental_contract_ids(contracts, kind=None):
    ids = []
    wanted = monthly_service_types(kind) if kind else FEE_SERVICE_TYPES
    for contract in contracts or []:
        if str(contract.get('service_type') or '') not in wanted:
            continue
        ident = contract.get('id')
        if isinstance(ident, int):
            ids.append(ident)
    return ids


def is_eligible_wearer(wearer, month_start, month_end, kind=None):
    if not rental_contract_ids(wearer.get('contracts'), kind):
        return False
    status = str(wearer.get('status') or '')
    if status == '休止':
        return False
    start = wearer_start_date(wearer)
    if start and start > month_end:
        return False
    if status == '在籍':
        return True
    if status == '退職':
        left = parse_iso_day(wearer.get('left_date'))
        if not left:
            return False
        return left >= month_start
    return False


def resolve_monthly_fee(wearer_fee, contract_fees):
    if wearer_fee is not None:
        return int(wearer_fee), False
    if not contract_fees:
        return None, True
    if any(fee is None for fee in contract_fees):
        return None, True
    unique = set(int(fee) for fee in contract_fees)
    if len(unique) != 1:
        return None, True
    return unique.pop(), False


RENTAL_SERVICE_TYPE = 'レンタル'
LEASE_SERVICE_TYPE = 'リース'
_FEE_TABLES = ('rental_contract_fees', 'rental_wearer_fees')


def contract_ids_with_service(contracts, service_type):
    ids = []
    wanted = str(service_type or '')
    for contract in contracts or []:
        if str(contract.get('service_type') or '') != wanted:
            continue
        ident = contract.get('id')
        if isinstance(ident, bool) or ident in (None, ''):
            continue
        try:
            ids.append(int(ident))
        except (TypeError, ValueError):
            continue
    return ids


def roster_monthly_fee_cell(contracts, service_type, contract_fee_map, wearer_fee=None, *, use_wearer_fee=False):
    """着用者一覧Excel用の月額。契約がなければ空欄、決まらなければ料金未設定。"""
    ids = contract_ids_with_service(contracts, service_type)
    if not ids:
        return ''
    if contract_fee_map is None:
        return UNSET_LABEL
    wearer = wearer_fee if use_wearer_fee else None
    monthly, unset = resolve_monthly_fee(wearer, [contract_fee_map.get(cid) for cid in ids])
    if unset or monthly is None:
        return UNSET_LABEL
    return int(monthly)


def load_customer_monthly_fee_maps(path, customer_id):
    """対象顧客の契約月額・着用者月額をまとめて返す。料金表がなければ (None, None)。表は作らない。"""
    with connection(path) as c:
        names = {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if any(name not in names for name in _FEE_TABLES):
            return None, None
        return _contract_fee_map(c, customer_id), _wearer_fee_map(c, customer_id)


def parse_optional_fee(value, label):
    if value is None:
        return None
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        if not raw.isdigit():
            raise ValueError(label + 'を確認してください。')
        value = int(raw)
    if type(value) is not int or value < 0 or value > FEE_MAX:
        raise ValueError(label + 'を確認してください。')
    return value


def parse_required_day(value, label):
    raw = str(value or '').strip()
    parsed = parse_iso_day(raw)
    if not parsed:
        raise ValueError(label + 'は正しい日付を入力してください。')
    return parsed.isoformat()


def _department_label(name):
    text_name = str(name or '').strip()
    return text_name or EMPTY_DEPARTMENT


def _contract_departments(c, data, customer_id):
    refs = {
        int(row['id']): row['source_ref']
        for row in c.execute(
            'SELECT id, source_ref FROM contracts WHERE customer_id=?',
            (customer_id,),
        )
    }
    by_ref = {}
    for entry in list(data.get('common_contracts') or []) + list(data.get('contract_masters') or []):
        entry_cid = entry.get('customer_id')
        if entry_cid not in (None, customer_id):
            continue
        ref = entry.get('ref') or entry.get('source_ref')
        if ref:
            by_ref[str(ref)] = str(entry.get('department') or '').strip()
    return {cid: by_ref.get(str(ref or ''), '') for cid, ref in refs.items()}


def parse_site_id(value):
    raw = '' if value is None else str(value).strip()
    if not raw or raw == SITE_ALL:
        return ''
    if len(raw) > 200:
        raise ValueError('拠点を確認してください。')
    return raw


def wearer_matches_site(wearer, site_id):
    if not site_id:
        return True
    current = str(wearer.get('site_id') or '').strip()
    if site_id == SITE_UNASSIGNED:
        return not current
    return current == site_id


def parse_department(value):
    raw = '' if value is None else str(value).strip()
    if not raw or raw in (DEPARTMENT_ALL, 'すべて'):
        return ''
    if len(raw) > 200:
        raise ValueError('部署を確認してください。')
    return raw


def _department_key(name):
    text_name = str(name or '').strip()
    if not text_name or text_name == EMPTY_DEPARTMENT:
        return ''
    return text_name


def matches_department(name, wanted):
    if not wanted:
        return True
    current = _department_key(name)
    if wanted in (DEPARTMENT_EMPTY, EMPTY_DEPARTMENT, '未設定'):
        return not current
    return current == wanted


def department_choices(names):
    found = []
    seen = set()
    unassigned = 0
    for name in names:
        key = _department_key(name)
        if not key:
            unassigned += 1
            continue
        if key in seen:
            continue
        seen.add(key)
        found.append(key)
    found.sort()
    return found, unassigned


def _merge_department_names(parts):
    names = []
    seen = set()
    for part in parts:
        for name in part.get('departments') or []:
            if name in seen:
                continue
            seen.add(name)
            names.append(name)
    names.sort()
    return names


def _site_unassigned_count(wearers):
    return sum(1 for wearer in wearers if not str(wearer.get('site_id') or '').strip())


def _load_wearers(c, customer_id):
    wearers = [dict(row) for row in c.execute(
        'SELECT id, customer_id, name, employee_code, department, status, site_id, joined_date, '
        'service_start_date, left_date, leave_scheduled_date FROM wearers WHERE customer_id=? ORDER BY id',
        (customer_id,),
    )]
    contracts_by = {}
    for row in c.execute(
        'SELECT w.wearer_id, k.id, k.name, k.service_type FROM wearer_contracts w '
        'JOIN contracts k ON k.id=w.contract_id WHERE k.customer_id=? ORDER BY k.id',
        (customer_id,),
    ):
        contracts_by.setdefault(int(row['wearer_id']), []).append(dict(
            id=int(row['id']), name=row['name'], service_type=row['service_type'],
        ))
    for wearer in wearers:
        wearer['contracts'] = contracts_by.get(int(wearer['id']), [])
    return wearers


def _load_rental_contracts(c, customer_id, service_types=None):
    types = tuple(service_types or FEE_SERVICE_TYPES)
    placeholders = ','.join('?' for _ in types)
    return [dict(row) for row in c.execute(
        "SELECT id, name, service_type, source_ref FROM contracts "
        f"WHERE customer_id=? AND service_type IN ({placeholders}) ORDER BY id",
        (customer_id, *types),
    )]


def _settings_divisor(c, customer_id):
    row = c.execute(
        'SELECT divisor FROM rental_fee_settings WHERE customer_id=?',
        (customer_id,),
    ).fetchone()
    divisor = (row['divisor'] if row else DIVISOR_MONTH_DAYS) or DIVISOR_MONTH_DAYS
    return divisor if divisor in DIVISORS else DIVISOR_MONTH_DAYS


def _contract_fee_map(c, customer_id):
    return {
        int(row['contract_id']): int(row['monthly_fee'])
        for row in c.execute(
            'SELECT contract_id, monthly_fee FROM rental_contract_fees WHERE customer_id=?',
            (customer_id,),
        )
    }


def _wearer_fee_map(c, customer_id):
    return {
        int(row['wearer_id']): int(row['monthly_fee'])
        for row in c.execute(
            'SELECT wearer_id, monthly_fee FROM rental_wearer_fees WHERE customer_id=?',
            (customer_id,),
        )
    }


def _period_map(c, customer_id, month):
    return {
        int(row['wearer_id']): (row['start_date'], row['end_date'])
        for row in c.execute(
            'SELECT wearer_id, start_date, end_date FROM rental_fee_periods WHERE customer_id=? AND month=?',
            (customer_id, month),
        )
    }


def _person_payload(wearer, *, month_start, month_end, divisor, contract_fee_map, wearer_fee_map, period_map, kind=None):
    rental_ids = rental_contract_ids(wearer.get('contracts'), kind)
    wearer_fee = wearer_fee_map.get(int(wearer['id']))
    contract_fees = [contract_fee_map.get(cid) for cid in rental_ids]
    monthly, unset = resolve_monthly_fee(wearer_fee, contract_fees)
    manual = period_map.get(int(wearer['id']))
    if manual:
        period_start = parse_iso_day(manual[0])
        period_end = parse_iso_day(manual[1])
        manual_period = True
    else:
        period_start, period_end = auto_period(wearer, month_start, month_end)
        manual_period = False
    days = inclusive_days(period_start, period_end)
    full_month = is_full_month(period_start, period_end, month_start, month_end)
    amount = None if unset else prorate_amount(monthly, days, divisor, full_month=full_month)
    adjustment = 0 if unset or amount is None or monthly is None else amount - monthly
    show_detail = (not full_month) or wearer_fee is not None or unset
    wanted = monthly_service_types(kind) if kind else FEE_SERVICE_TYPES
    rental_contracts = [
        dict(id=item['id'], name=item.get('name') or '')
        for item in wearer.get('contracts') or []
        if str(item.get('service_type') or '') in wanted
    ]
    return dict(
        id=int(wearer['id']),
        name=wearer.get('name') or '',
        employee_code=wearer.get('employee_code') or '',
        department=_department_label(wearer.get('department')),
        status=wearer.get('status') or '',
        rental_contract_ids=rental_ids,
        rental_contracts=rental_contracts,
        wearer_monthly_fee=wearer_fee,
        monthly_fee=monthly,
        fee_unset=unset,
        period_start=period_start.isoformat() if period_start else '',
        period_end=period_end.isoformat() if period_end else '',
        manual_period=manual_period,
        days=days,
        full_month=full_month,
        prorated=not full_month,
        amount=amount,
        adjustment=adjustment,
        show_detail=show_detail,
        billing_contract_id=min(rental_ids) if rental_ids else None,
    )


def _sort_db_path(rental_path, sort_path=None):
    if sort_path:
        return sort_path
    try:
        import cleaning_sort
        return cleaning_sort.sort_db_beside_rental(rental_path)
    except Exception:
        return None


def _cleaning_price_maps(data):
    from rental_management.idcode_import import _common_contract_prices
    return _common_contract_prices(data)


def _fallback_cleaning_prices(data, customer_id, kind):
    from rental_management.service import custom_item_key
    wanted = ('リース',) if kind == KIND_LEASE else ('CL', 'クリーニングのみ')
    found = {}
    conflicts = set()
    for entry in data.get('common_contracts') or []:
        if not isinstance(entry, dict):
            continue
        entry_cid = entry.get('customer_id')
        if entry_cid not in (None, customer_id):
            continue
        contract = entry.get('contract') if isinstance(entry.get('contract'), dict) else {}
        service = str(contract.get('service_type') or entry.get('service_type') or '')
        if service not in wanted:
            continue
        for uniform in contract.get('uniforms') or []:
            if not isinstance(uniform, dict) or 'cleaning_fee' not in uniform:
                continue
            fee = uniform.get('cleaning_fee')
            if isinstance(fee, bool) or not isinstance(fee, int):
                continue
            keys = []
            hid = uniform.get('customer_product_id')
            if hid not in (None, ''):
                try:
                    keys.append(int(hid))
                except (TypeError, ValueError):
                    pass
            name = str(uniform.get('display_name') or '').strip()
            custom = custom_item_key(name) if name else ''
            if custom:
                keys.append(custom)
            for key in keys:
                if key in conflicts:
                    continue
                if key in found and found[key] != fee:
                    conflicts.add(key)
                    found.pop(key, None)
                    continue
                found[key] = fee
    return found


def _item_cleaning_fee(item, prices_by_ref, fallback, name_keys=None):
    from rental_management.service import custom_item_key
    ref = str(item.get('source_ref') or '').strip()
    bucket = prices_by_ref.get(ref) if ref else None
    hid = item.get('customer_product_id')
    product_key = None
    if hid not in (None, ''):
        try:
            product_key = int(hid)
        except (TypeError, ValueError):
            product_key = None
    product_name = item.get('product_name') or ''
    if name_keys is not None:
        name_key = name_keys.get(product_name)
        if name_key is None:
            name_key = custom_item_key(product_name)
            name_keys[product_name] = name_key
    else:
        name_key = custom_item_key(product_name)
    if isinstance(bucket, dict):
        if product_key is not None and product_key in bucket:
            return bucket[product_key]
        if name_key and name_key in bucket:
            return bucket[name_key]
        return None
    if product_key is not None and product_key in fallback:
        return fallback[product_key]
    if name_key and name_key in fallback:
        return fallback[name_key]
    return None


def _matches_cleaning_site(item_site, wanted):
    if not wanted:
        return True
    current = str(item_site or '').strip()
    if wanted == SITE_UNASSIGNED:
        return not current
    return current == wanted


def cleaning_fee_rows(sort_path, rental_path, data, customer_id, month, kind, site_id, department='', cache=None):
    from rental_management.delivery_view import collect_delivery_items
    cache_key = ('cleaning_items', str(sort_path or ''), str(rental_path or ''), int(customer_id), str(month))
    if cache is not None and cache_key in cache:
        items = cache[cache_key]
    else:
        items, _month_days = collect_delivery_items(
            sort_path, rental_path, customer_id, month, slim=True,
        )
        if cache is not None:
            cache[cache_key] = items
    wanted = KIND_LEASE if kind == KIND_LEASE else KIND_CL
    matched = [item for item in items if item.get('service_type') == wanted]
    site_unassigned = sum(1 for item in matched if not str(item.get('site_id') or '').strip())
    site_filtered = [item for item in matched if _matches_cleaning_site(item.get('site_id'), site_id)]
    departments, department_unassigned = department_choices(item.get('department') for item in site_filtered)
    filtered = [item for item in site_filtered if matches_department(item.get('department'), department)]
    prices_by_ref = _cleaning_price_maps(data)
    fallback = _fallback_cleaning_prices(data, customer_id, kind)
    name_keys = {}
    groups = {}
    for item in filtered:
        fee = _item_cleaning_fee(item, prices_by_ref, fallback, name_keys)
        key = (item.get('product_name') or '', fee)
        row = groups.setdefault(key, dict(
            product_name=item.get('product_name') or '',
            quantity=0,
            unit_price=fee,
            fee_unset=fee is None,
            amount=0,
        ))
        row['quantity'] += 1
        if fee is not None:
            row['amount'] = int(fee) * int(row['quantity'])
    rows = list(groups.values())
    rows.sort(key=lambda row: (row['product_name'], 1 if row['fee_unset'] else 0, row['unit_price'] or 0))
    unset_count = sum(int(row['quantity']) for row in rows if row['fee_unset'])
    subtotal = sum(int(row['amount'] or 0) for row in rows if not row['fee_unset'])
    return dict(
        rows=rows,
        quantity=sum(int(row['quantity']) for row in rows),
        unset_count=unset_count,
        subtotal=subtotal,
        site_unassigned=site_unassigned,
        departments=departments,
        department_unassigned=department_unassigned,
    )


def _monthly_fees_payload(path, data, customer_id, month, site_id, kind, department='', cache=None):
    month_start, month_end, month_day_count = month_bounds(month)
    service_types = monthly_service_types(kind)
    base_key = ('monthly_base', str(path or ''), int(customer_id), str(month), tuple(service_types))
    cached_base = cache.get(base_key) if cache is not None else None
    if cached_base is not None:
        divisor_key = cached_base['divisor_key']
        divisor = cached_base['divisor']
        contract_fee_map = cached_base['contract_fee_map']
        wearer_fee_map = cached_base['wearer_fee_map']
        period_map = cached_base['period_map']
        contracts = cached_base['contracts']
        contract_by_id = cached_base['contract_by_id']
        contract_departments = cached_base['contract_departments']
        wearers = cached_base['wearers']
        site_unassigned = cached_base['site_unassigned']
        month_day_count = cached_base['month_day_count']
    else:
        with connection(path) as c:
            divisor_key = _settings_divisor(c, customer_id)
            divisor = divisor_days(divisor_key, month_day_count)
            contract_fee_map = _contract_fee_map(c, customer_id)
            wearer_fee_map = _wearer_fee_map(c, customer_id)
            period_map = _period_map(c, customer_id, month)
            contracts = _load_rental_contracts(c, customer_id, service_types)
            contract_by_id = {int(row['id']): row for row in contracts}
            contract_departments = _contract_departments(c, data, customer_id)
            wearers = _load_wearers(c, customer_id)
            site_unassigned = _site_unassigned_count(wearers)
        if cache is not None:
            cache[base_key] = dict(
                divisor_key=divisor_key,
                divisor=divisor,
                contract_fee_map=contract_fee_map,
                wearer_fee_map=wearer_fee_map,
                period_map=period_map,
                contracts=contracts,
                contract_by_id=contract_by_id,
                contract_departments=contract_departments,
                wearers=wearers,
                site_unassigned=site_unassigned,
                month_day_count=month_day_count,
            )
    site_people = []
    for wearer in wearers:
        if not is_eligible_wearer(wearer, month_start, month_end, kind):
            continue
        if not wearer_matches_site(wearer, site_id):
            continue
        site_people.append(_person_payload(
            wearer,
            month_start=month_start,
            month_end=month_end,
            divisor=divisor,
            contract_fee_map=contract_fee_map,
            wearer_fee_map=wearer_fee_map,
            period_map=period_map,
            kind=kind,
        ))
    departments, department_unassigned = department_choices(person.get('department') for person in site_people)
    people = [person for person in site_people if matches_department(person.get('department'), department)]

    groups = {}
    for person in people:
        dept_name = person['department']
        for contract_id in person['rental_contract_ids']:
            key = (dept_name, contract_id)
            groups.setdefault(key, []).append(person)

    used_contracts = {
        contract_id
        for person in site_people
        for contract_id in person['rental_contract_ids']
    }
    if not site_id:
        unused_departments = []
        for contract in contracts:
            cid = int(contract['id'])
            if cid in used_contracts:
                continue
            dept_name = _department_label(contract_departments.get(cid))
            unused_departments.append(dept_name)
            if not matches_department(dept_name, department):
                continue
            groups.setdefault((dept_name, cid), [])
        extra, extra_unassigned = department_choices(unused_departments)
        for name in extra:
            if name not in departments:
                departments.append(name)
        departments.sort()
        department_unassigned += extra_unassigned

    rows = []
    billed_ids = set()
    tax_base = 0
    for (department, contract_id), members in groups.items():
        contract = contract_by_id.get(contract_id) or {}
        billed = [
            person for person in members
            if person['billing_contract_id'] == contract_id and not person['fee_unset']
        ]
        for person in billed:
            if person['id'] not in billed_ids:
                billed_ids.add(person['id'])
                tax_base += int(person['amount'] or 0)
        details = [person for person in members if person['show_detail']]
        monthly = contract_fee_map.get(contract_id)
        rows.append(dict(
            department=department,
            contract_id=contract_id,
            contract_name=contract.get('name') or '',
            service_type=contract.get('service_type') or '',
            monthly_fee=monthly,
            headcount=len(members),
            adjustment=sum(int(person['adjustment'] or 0) for person in billed),
            subtotal=sum(int(person['amount'] or 0) for person in billed),
            people=details,
            members=members,
        ))

    def sort_key(row):
        department = row['department']
        empty = 1 if department == EMPTY_DEPARTMENT else 0
        return (empty, department, row['contract_name'], row['contract_id'])

    rows.sort(key=sort_key)
    return dict(
        month_days=month_day_count,
        divisor=divisor_key,
        divisor_days=divisor,
        site_unassigned=site_unassigned,
        departments=departments,
        department_unassigned=department_unassigned,
        rows=rows,
        people=people,
        subtotal=tax_base,
    )


def rental_fees_state(path, data, params, sort_path=None, cache=None):
    customer_id = scope(data, int(params.get('customer_id')))
    month = parse_month(params.get('month'))
    site_id = parse_site_id(params.get('site_id'))
    department = parse_department(params.get('department'))
    kind = parse_kind(params.get('kind') or params.get('service_type'))
    if kind == KIND_ALL:
        return rental_fees_all_state(path, data, params, sort_path=sort_path, cache=cache)
    ensure_tables(path)
    monthly = dict(
        month_days=month_bounds(month)[2],
        divisor=DIVISOR_MONTH_DAYS,
        divisor_days=month_bounds(month)[2],
        site_unassigned=0,
        departments=[],
        department_unassigned=0,
        rows=[],
        people=[],
        subtotal=0,
    )
    if kind in (KIND_RENTAL, KIND_LEASE):
        monthly = _monthly_fees_payload(path, data, customer_id, month, site_id, kind, department, cache=cache)
    cleaning = dict(
        rows=[], quantity=0, unset_count=0, subtotal=0, site_unassigned=0,
        departments=[], department_unassigned=0,
    )
    if kind in (KIND_LEASE, KIND_CL):
        cleaning = cleaning_fee_rows(
            _sort_db_path(path, sort_path), path, data, customer_id, month, kind, site_id, department, cache=cache,
        )
    departments = list(monthly.get('departments') or [])
    for name in cleaning.get('departments') or []:
        if name not in departments:
            departments.append(name)
    departments.sort()
    department_unassigned = max(
        int(monthly.get('department_unassigned') or 0),
        int(cleaning.get('department_unassigned') or 0),
    )
    monthly_subtotal = int(monthly['subtotal'] or 0)
    cleaning_subtotal = int(cleaning['subtotal'] or 0)
    tax_base = monthly_subtotal + cleaning_subtotal
    tax = tax_amount(tax_base)
    site_unassigned = int(monthly['site_unassigned'] or 0)
    if kind in (KIND_LEASE, KIND_CL):
        site_unassigned = max(site_unassigned, int(cleaning['site_unassigned'] or 0))
        if kind == KIND_CL:
            site_unassigned = int(cleaning['site_unassigned'] or 0)
    return dict(
        customer_id=customer_id,
        month=month,
        kind=kind,
        month_days=monthly['month_days'],
        divisor=monthly['divisor'],
        divisor_days=monthly['divisor_days'],
        site_id=site_id or SITE_ALL,
        site_unassigned=site_unassigned,
        department=department or DEPARTMENT_ALL,
        departments=departments,
        department_unassigned=department_unassigned,
        rows=monthly['rows'],
        people=monthly['people'],
        monthly_subtotal=monthly_subtotal,
        cleaning_rows=cleaning['rows'],
        cleaning_quantity=cleaning['quantity'],
        cleaning_unset_count=cleaning['unset_count'],
        cleaning_subtotal=cleaning_subtotal,
        subtotal=tax_base,
        tax=tax,
        total=tax_base + tax,
        can_write=bool(data.get('canWrite')),
    )


def rental_fees_all_state(path, data, params, sort_path=None, cache=None):
    parts = []
    for kind in KINDS:
        next_params = dict(params or {})
        next_params['kind'] = kind
        parts.append(rental_fees_state(path, data, next_params, sort_path=sort_path, cache=cache))
    monthly_subtotal = sum(int(part.get('monthly_subtotal') or 0) for part in parts)
    cleaning_subtotal = sum(int(part.get('cleaning_subtotal') or 0) for part in parts)
    tax_base = monthly_subtotal + cleaning_subtotal
    tax = tax_amount(tax_base)
    first = parts[0]
    return dict(
        customer_id=first['customer_id'],
        month=first['month'],
        kind=KIND_ALL,
        month_days=first['month_days'],
        divisor=first['divisor'],
        divisor_days=first['divisor_days'],
        site_id=first['site_id'],
        site_unassigned=max(int(part.get('site_unassigned') or 0) for part in parts),
        department=first.get('department') or DEPARTMENT_ALL,
        departments=_merge_department_names(parts),
        department_unassigned=max(int(part.get('department_unassigned') or 0) for part in parts),
        rows=[row for part in parts for row in (part.get('rows') or [])],
        people=[person for part in parts for person in (part.get('people') or [])],
        monthly_subtotal=monthly_subtotal,
        cleaning_rows=_merge_cleaning_rows(parts),
        cleaning_quantity=sum(int(part.get('cleaning_quantity') or 0) for part in parts),
        cleaning_unset_count=sum(int(part.get('cleaning_unset_count') or 0) for part in parts),
        cleaning_subtotal=cleaning_subtotal,
        subtotal=tax_base,
        tax=tax,
        total=tax_base + tax,
        can_write=bool(data.get('canWrite')),
        kinds={part['kind']: part for part in parts},
    )


def _merge_cleaning_rows(parts):
    groups = {}
    for part in parts:
        for row in part.get('cleaning_rows') or []:
            key = (row.get('product_name') or '', row.get('unit_price'), bool(row.get('fee_unset')))
            found = groups.setdefault(key, dict(
                product_name=row.get('product_name') or '',
                quantity=0,
                unit_price=row.get('unit_price'),
                fee_unset=bool(row.get('fee_unset')),
                amount=0,
            ))
            found['quantity'] += int(row.get('quantity') or 0)
            if not found['fee_unset']:
                found['amount'] = int(found['unit_price'] or 0) * int(found['quantity'])
    rows = list(groups.values())
    rows.sort(key=lambda row: (row['product_name'], 1 if row['fee_unset'] else 0, row['unit_price'] or 0))
    return rows


def _require_write(user):
    if not can_write(user):
        raise PermissionError('登録・貸与を行う権限がありません。')


def _wearer_row(c, customer_id, wearer_id):
    row = c.execute(
        'SELECT id, customer_id FROM wearers WHERE id=?',
        (wearer_id,),
    ).fetchone()
    if not row or int(row['customer_id']) != customer_id:
        raise ValueError('着用者を確認してください。')
    return row


def _contract_fallback_fee(c, customer_id, wearer_id):
    rental_ids = [
        int(row['id'])
        for row in c.execute(
            "SELECT k.id FROM wearer_contracts w "
            "JOIN contracts k ON k.id=w.contract_id "
            f"WHERE w.wearer_id=? AND k.customer_id=? AND k.service_type IN ({_FEE_SERVICE_SQL}) "
            "ORDER BY k.id",
            (wearer_id, customer_id, *FEE_SERVICE_TYPES),
        )
    ]
    fee_map = _contract_fee_map(c, customer_id)
    monthly, _unset = resolve_monthly_fee(None, [fee_map.get(cid) for cid in rental_ids])
    return monthly


def _apply_wearer_fee(c, customer_id, wearer_id, fee):
    current = c.execute(
        'SELECT monthly_fee FROM rental_wearer_fees WHERE wearer_id=? AND customer_id=?',
        (wearer_id, customer_id),
    ).fetchone()
    current_fee = int(current['monthly_fee']) if current else None
    fallback = _contract_fallback_fee(c, customer_id, wearer_id)
    if fee is None:
        if current_fee is None:
            return
        c.execute(
            'DELETE FROM rental_wearer_fees WHERE wearer_id=? AND customer_id=?',
            (wearer_id, customer_id),
        )
        return
    if fallback is not None and fee == fallback:
        if current_fee is None:
            return
        c.execute(
            'DELETE FROM rental_wearer_fees WHERE wearer_id=? AND customer_id=?',
            (wearer_id, customer_id),
        )
        return
    if current_fee == fee:
        return
    c.execute(
        'INSERT INTO rental_wearer_fees(wearer_id, customer_id, monthly_fee) VALUES(?,?,?) '
        'ON CONFLICT(wearer_id) DO UPDATE SET monthly_fee=excluded.monthly_fee, customer_id=excluded.customer_id',
        (wearer_id, customer_id, fee),
    )


def _apply_period(c, customer_id, wearer_id, month, start_raw, end_raw):
    start_empty = start_raw in (None, '')
    end_empty = end_raw in (None, '')
    if start_empty and end_empty:
        c.execute(
            'DELETE FROM rental_fee_periods WHERE wearer_id=? AND month=? AND customer_id=?',
            (wearer_id, month, customer_id),
        )
        return
    start = parse_required_day(start_raw, '開始日')
    end = parse_required_day(end_raw, '終了日')
    if end < start:
        raise ValueError('期間の開始日と終了日を確認してください。')
    c.execute(
        'INSERT INTO rental_fee_periods(customer_id, wearer_id, month, start_date, end_date) '
        'VALUES(?,?,?,?,?) ON CONFLICT(wearer_id, month) DO UPDATE SET '
        'start_date=excluded.start_date, end_date=excluded.end_date, customer_id=excluded.customer_id',
        (customer_id, wearer_id, month, start, end),
    )


def save_rental_fees(path, data, user, body, sort_path=None):
    _require_write(user)
    if not isinstance(body, dict):
        raise ValueError('送信する内容を確認してください。')
    customer_id = scope(data, body.get('customer_id'))
    action = str(body.get('action') or '')
    now = datetime.now().isoformat(timespec='seconds')
    ensure_tables(path)
    with connection(path) as c:
        c.execute('BEGIN IMMEDIATE')
        try:
            if action == 'save_divisor':
                divisor = str(body.get('divisor') or '')
                if divisor not in DIVISORS:
                    raise ValueError('日割りの割り方を確認してください。')
                c.execute(
                    'INSERT INTO rental_fee_settings(customer_id, divisor) VALUES(?,?) '
                    'ON CONFLICT(customer_id) DO UPDATE SET divisor=excluded.divisor',
                    (customer_id, divisor),
                )
            elif action == 'save_contract_fee':
                contract_id = integer(body.get('contract_id'), '契約')
                row = c.execute(
                    'SELECT id, customer_id, service_type FROM contracts WHERE id=?',
                    (contract_id,),
                ).fetchone()
                if not row or int(row['customer_id']) != customer_id:
                    raise ValueError('契約を確認してください。')
                if not is_fee_service_type(row['service_type']):
                    raise ValueError('レンタル・リース契約の月額だけ登録できます。')
                fee = parse_optional_fee(body.get('monthly_fee'), '月額')
                if fee is None:
                    c.execute(
                        'DELETE FROM rental_contract_fees WHERE contract_id=? AND customer_id=?',
                        (contract_id, customer_id),
                    )
                else:
                    c.execute(
                        'INSERT INTO rental_contract_fees(contract_id, customer_id, monthly_fee) VALUES(?,?,?) '
                        'ON CONFLICT(contract_id) DO UPDATE SET monthly_fee=excluded.monthly_fee, customer_id=excluded.customer_id',
                        (contract_id, customer_id, fee),
                    )
            elif action == 'save_wearer_fee':
                wearer_id = integer(body.get('wearer_id'), '着用者')
                _wearer_row(c, customer_id, wearer_id)
                fee = parse_optional_fee(body.get('monthly_fee'), '着用者の月額')
                _apply_wearer_fee(c, customer_id, wearer_id, fee)
            elif action == 'save_period':
                wearer_id = integer(body.get('wearer_id'), '着用者')
                month = parse_month(body.get('month'), required=True)
                _wearer_row(c, customer_id, wearer_id)
                _apply_period(c, customer_id, wearer_id, month, body.get('start_date'), body.get('end_date'))
            elif action == 'save_people':
                month = parse_month(body.get('month'), required=True)
                people = body.get('people')
                if not isinstance(people, list):
                    raise ValueError('着用者を確認してください。')
                for item in people:
                    if not isinstance(item, dict):
                        raise ValueError('着用者を確認してください。')
                    wearer_id = integer(item.get('wearer_id'), '着用者')
                    _wearer_row(c, customer_id, wearer_id)
                    if item.get('fee_changed'):
                        fee = parse_optional_fee(item.get('monthly_fee'), '着用者の月額')
                        _apply_wearer_fee(c, customer_id, wearer_id, fee)
                    if item.get('period_changed'):
                        _apply_period(
                            c, customer_id, wearer_id, month,
                            item.get('start_date'), item.get('end_date'),
                        )
            else:
                raise ValueError('操作を確認してください。')
            c.commit()
        except Exception:
            c.rollback()
            raise
    month = parse_month(body.get('month'))
    state = rental_fees_state(path, data, dict(
        customer_id=customer_id, month=month, site_id=body.get('site_id'),
        department=body.get('department'),
        kind=body.get('kind') or body.get('service_type'),
    ), sort_path=sort_path)
    state['saved_at'] = now
    return state


UNASSIGNED_SITE_NAME = '拠点未設定'
CLOSING_DAYS = frozenset(list(range(1, 29)) + [31])


def _org_nodes(data):
    nodes = data.get('nodes')
    if isinstance(nodes, list):
        return [n for n in nodes if isinstance(n, dict)]
    organization = data.get('organization')
    if isinstance(organization, dict) and isinstance(organization.get('nodes'), list):
        return [n for n in organization['nodes'] if isinstance(n, dict)]
    return []


def _visible_customers(data):
    customers = []
    for item in data.get('customers') or []:
        if not isinstance(item, dict):
            continue
        cid = item.get('id')
        if type(cid) is int and cid >= 1:
            customers.append(item)
    return customers


def _fee_contract_customer_ids(c):
    return {
        int(row['customer_id'])
        for row in c.execute(
            f'SELECT DISTINCT customer_id FROM contracts WHERE service_type IN ({_CONFIRM_SERVICE_SQL})',
            CONFIRM_SERVICE_TYPES,
        )
    }


def _company_node(nodes, customer_id):
    for node in nodes:
        if node.get('kind') == 'company' and node.get('customer_id') == customer_id:
            return node
    return None


def _company_name(customer, nodes):
    company = _company_node(nodes, int(customer['id']))
    if company and str(company.get('name') or '').strip():
        return str(company.get('name')).strip()
    return str(customer.get('name') or '').strip()


def _category_name(nodes, site, company):
    parent_id = site.get('parent_id')
    by_id = {str(node.get('id')): node for node in nodes if node.get('id') is not None}
    seen = set()
    current = by_id.get(str(parent_id)) if parent_id is not None else None
    while current and str(current.get('id')) not in seen:
        seen.add(str(current.get('id')))
        if current.get('kind') == 'region':
            return str(current.get('name') or '').strip()
        if current.get('kind') == 'company':
            break
        parent = current.get('parent_id')
        current = by_id.get(str(parent)) if parent is not None else None
    if company:
        return str(company.get('direct_group_name') or '').strip()
    return ''


def _customer_sites(data, customer_id, nodes):
    sites = []
    seen = set()
    source = [n for n in nodes if n.get('kind') == 'site' and n.get('customer_id') == customer_id]
    if not source:
        source = [
            n for n in (data.get('sites') or [])
            if isinstance(n, dict) and n.get('customer_id') == customer_id
        ]
    company = _company_node(nodes, customer_id)
    for site in source:
        site_id = str(site.get('id') or '').strip()
        if not site_id or site_id in seen:
            continue
        seen.add(site_id)
        sites.append(dict(
            site_id=site_id,
            name=str(site.get('name') or '').strip(),
            category_name=_category_name(nodes, site, company),
        ))
    return sites


def _has_unassigned_wearer(c, customer_id):
    row = c.execute(
        "SELECT 1 FROM wearers WHERE customer_id=? AND TRIM(IFNULL(site_id,''))='' LIMIT 1",
        (customer_id,),
    ).fetchone()
    return bool(row)


def _closing_day_map(c, customer_ids):
    if not customer_ids:
        return {}
    placeholders = ','.join('?' for _ in customer_ids)
    result = {}
    for row in c.execute(
        f'SELECT customer_id, site_id, closing_day FROM rental_fee_closing_days WHERE customer_id IN ({placeholders})',
        tuple(customer_ids),
    ):
        result[(int(row['customer_id']), str(row['site_id'] or ''))] = int(row['closing_day'])
    return result


def _billed_map(c, customer_ids, month):
    if not customer_ids:
        return {}
    placeholders = ','.join('?' for _ in customer_ids)
    result = {}
    for row in c.execute(
        f'SELECT customer_id, site_id, billed FROM rental_fee_billing_status '
        f'WHERE month=? AND customer_id IN ({placeholders})',
        (month, *customer_ids),
    ):
        result[(int(row['customer_id']), str(row['site_id'] or ''))] = bool(row['billed'])
    return result


def _site_rows_for_customer(c, data, customer_id, nodes):
    sites = _customer_sites(data, customer_id, nodes)
    rows = list(sites)
    if sites and _has_unassigned_wearer(c, customer_id):
        rows.append(dict(site_id=SITE_UNASSIGNED, name=UNASSIGNED_SITE_NAME, category_name=''))
    if not sites:
        rows.append(dict(site_id='', name='', category_name=''))
    return rows


def _effective_closing_day(closing_map, customer_id, site_id, company_day):
    if site_id:
        own = closing_map.get((customer_id, site_id))
        if own is not None:
            return own, False
        return company_day, company_day is not None
    return company_day, False


def rental_fee_customers_state(path, data, params):
    month = parse_month((params or {}).get('month'))
    ensure_tables(path)
    customers = _visible_customers(data)
    nodes = _org_nodes(data)
    with connection(path) as c:
        fee_ids = _fee_contract_customer_ids(c)
        eligible = [item for item in customers if int(item['id']) in fee_ids]
        customer_ids = [int(item['id']) for item in eligible]
        closing_map = _closing_day_map(c, customer_ids)
        billed_map = _billed_map(c, customer_ids, month)
        companies = []
        for customer in eligible:
            customer_id = int(customer['id'])
            company_day = closing_map.get((customer_id, ''))
            site_defs = _site_rows_for_customer(c, data, customer_id, nodes)
            sites = []
            for site in site_defs:
                site_id = site['site_id']
                closing_day, inherited = _effective_closing_day(closing_map, customer_id, site_id, company_day)
                billed = bool(billed_map.get((customer_id, site_id)))
                sites.append(dict(
                    site_id=site_id,
                    name=site['name'] if site_id else '',
                    category_name=site['category_name'],
                    closing_day=closing_day,
                    closing_inherited=inherited,
                    billed=billed,
                ))
            billed = bool(sites) and all(item['billed'] for item in sites)
            companies.append(dict(
                customer_id=customer_id,
                name=_company_name(customer, nodes),
                closing_day=company_day,
                billed=billed,
                sites=sites,
            ))
    companies.sort(key=lambda row: (row['name'], row['customer_id']))
    return dict(
        month=month,
        customers=companies,
        can_write=bool(data.get('canWrite')),
    )


def parse_closing_day(value):
    if value is None or value == '':
        return None
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        if not raw.isdigit():
            raise ValueError('締め日を確認してください。')
        value = int(raw)
    if type(value) is not int or value not in CLOSING_DAYS:
        raise ValueError('締め日を確認してください。')
    return value


def parse_billed_flag(value):
    if value in (True, 1, '1'):
        return 1
    if value in (False, 0, '0'):
        return 0
    raise ValueError('請求を確認してください。')


def _require_fee_customer(c, data, customer_id):
    cid = scope(data, customer_id)
    row = c.execute(
        f'SELECT 1 FROM contracts WHERE customer_id=? AND service_type IN ({_CONFIRM_SERVICE_SQL}) LIMIT 1',
        (cid, *CONFIRM_SERVICE_TYPES),
    ).fetchone()
    if not row:
        raise ValueError('レンタル・リース・CL契約のある顧客を選んでください。')
    return cid


def _allowed_site_ids(c, data, customer_id):
    nodes = _org_nodes(data)
    return {item['site_id'] for item in _site_rows_for_customer(c, data, customer_id, nodes)}


def _parse_customer_site_id(value, *, allow_missing=False):
    if value is None:
        if allow_missing:
            return None
        return ''
    raw = str(value).strip()
    if len(raw) > 200:
        raise ValueError('拠点を確認してください。')
    return raw


def _save_closing_day(c, customer_id, site_id, closing_day):
    if closing_day is None:
        c.execute(
            'DELETE FROM rental_fee_closing_days WHERE customer_id=? AND site_id=?',
            (customer_id, site_id),
        )
        return
    c.execute(
        'INSERT INTO rental_fee_closing_days(customer_id, site_id, closing_day) VALUES(?,?,?) '
        'ON CONFLICT(customer_id, site_id) DO UPDATE SET closing_day=excluded.closing_day',
        (customer_id, site_id, closing_day),
    )


def _save_billed_row(c, customer_id, site_id, month, billed, now):
    c.execute(
        'INSERT INTO rental_fee_billing_status(customer_id, site_id, month, billed, updated_at) '
        'VALUES(?,?,?,?,?) ON CONFLICT(customer_id, site_id, month) DO UPDATE SET '
        'billed=excluded.billed, updated_at=excluded.updated_at',
        (customer_id, site_id, month, billed, now),
    )


def save_rental_fee_customers(path, data, user, body):
    _require_write(user)
    if not isinstance(body, dict):
        raise ValueError('送信する内容を確認してください。')
    action = str(body.get('action') or '')
    month = parse_month(body.get('month'), required=(action == 'save_billed'))
    now = datetime.now().isoformat(timespec='seconds')
    ensure_tables(path)
    with connection(path) as c:
        c.execute('BEGIN IMMEDIATE')
        try:
            customer_id = _require_fee_customer(c, data, body.get('customer_id'))
            allowed_sites = _allowed_site_ids(c, data, customer_id)
            if action == 'save_closing_day':
                site_id = _parse_customer_site_id(body.get('site_id'))
                if site_id not in allowed_sites and site_id != '':
                    raise ValueError('拠点を確認してください。')
                closing_day = parse_closing_day(body.get('closing_day'))
                _save_closing_day(c, customer_id, site_id, closing_day)
            elif action == 'save_billed':
                billed = parse_billed_flag(body.get('billed'))
                if 'site_id' not in body or body.get('site_id') is None:
                    targets = sorted(allowed_sites)
                else:
                    site_id = _parse_customer_site_id(body.get('site_id'))
                    if site_id not in allowed_sites:
                        raise ValueError('拠点を確認してください。')
                    targets = [site_id]
                for site_id in targets:
                    _save_billed_row(c, customer_id, site_id, month, billed, now)
            else:
                raise ValueError('操作を確認してください。')
            c.commit()
        except Exception:
            c.rollback()
            raise
    state = rental_fee_customers_state(path, data, dict(month=month))
    state['saved_at'] = now
    return state


INVOICE_SCOPE_SITE = 'site'
INVOICE_SCOPE_COMPANY = 'company'
INVOICE_SCOPES = (INVOICE_SCOPE_SITE, INVOICE_SCOPE_COMPANY)


def parse_invoice_scope(value):
    raw = '' if value is None else str(value).strip()
    if not raw or raw in ('site', '拠点', '拠点ごと'):
        return INVOICE_SCOPE_SITE
    if raw in ('company', '会社', '会社でまとめる'):
        return INVOICE_SCOPE_COMPANY
    raise ValueError('請求のまとめ方を確認してください。')


def parse_invoice_kind(value):
    raw = '' if value is None else str(value).strip()
    if not raw:
        return KIND_RENTAL
    return parse_kind(raw)


def _invoice_customer_name(data, customer_id):
    nodes = _org_nodes(data)
    for item in data.get('customers') or []:
        if item.get('id') == customer_id:
            return _company_name(item, nodes) or str(item.get('name') or '').strip() or '顧客'
    return '顧客'


def _invoice_site_name(data, site_id):
    if not site_id or site_id == SITE_ALL:
        return 'すべて'
    if site_id == SITE_UNASSIGNED:
        return UNASSIGNED_SITE_NAME
    for item in data.get('sites') or []:
        if str(item.get('id') or '') == str(site_id):
            return str(item.get('name') or '').strip() or site_id
    nodes = _org_nodes(data)
    for node in nodes:
        if node.get('kind') == 'site' and str(node.get('id') or '') == str(site_id):
            return str(node.get('name') or '').strip() or site_id
    return site_id


def _invoice_people_lines(fees_payload):
    lines = []
    seen = set()
    for person in fees_payload.get('people') or []:
        ident = int(person.get('id') or 0)
        if ident in seen:
            continue
        seen.add(ident)
        lines.append(dict(
            wearer_id=ident,
            name=person.get('name') or '',
            employee_code=person.get('employee_code') or '',
            department=person.get('department') or '',
            monthly_fee=person.get('monthly_fee'),
            fee_unset=bool(person.get('fee_unset')),
            days=int(person.get('days') or 0),
            amount=None if person.get('fee_unset') else person.get('amount'),
        ))
    return lines


def _invoice_cleaning_lines(fees_payload):
    lines = []
    for row in fees_payload.get('cleaning_rows') or []:
        lines.append(dict(
            product_name=row.get('product_name') or '',
            quantity=int(row.get('quantity') or 0),
            unit_price=row.get('unit_price'),
            fee_unset=bool(row.get('fee_unset')),
            amount=0 if row.get('fee_unset') else int(row.get('amount') or 0),
        ))
    return lines


def _site_invoice_block(path, data, customer_id, month, kind, site_id, sort_path, cache=None):
    params = dict(customer_id=customer_id, month=month, kind=kind, site_id=site_id or SITE_ALL)
    fees_payload = rental_fees_state(path, data, params, sort_path=sort_path, cache=cache)
    subtotal = int(fees_payload.get('subtotal') or 0)
    tax = tax_amount(subtotal)
    return dict(
        site_id=site_id or '',
        site_name=_invoice_site_name(data, site_id),
        kind=fees_payload.get('kind') or kind,
        people=_invoice_people_lines(fees_payload),
        cleaning_rows=_invoice_cleaning_lines(fees_payload),
        monthly_subtotal=int(fees_payload.get('monthly_subtotal') or 0),
        cleaning_subtotal=int(fees_payload.get('cleaning_subtotal') or 0),
        cleaning_unset_count=int(fees_payload.get('cleaning_unset_count') or 0),
        subtotal=subtotal,
        tax=tax,
        total=subtotal + tax,
        billed=False,
    )


def _invoice_sites_for_customer(path, data, customer_id):
    nodes = _org_nodes(data)
    with connection(path) as c:
        return _site_rows_for_customer(c, data, customer_id, nodes)


def _confirmed_invoice_row(c, customer_id, month, kind, invoice_scope, site_id):
    return c.execute(
        'SELECT payload, confirmed_at, confirmed_by FROM rental_fee_invoices '
        'WHERE customer_id=? AND month=? AND kind=? AND scope=? AND site_id=?',
        (customer_id, month, kind, invoice_scope, site_id),
    ).fetchone()


def _billed_flag(c, customer_id, site_id, month):
    row = c.execute(
        'SELECT billed FROM rental_fee_billing_status WHERE customer_id=? AND site_id=? AND month=?',
        (customer_id, site_id, month),
    ).fetchone()
    return bool(row and row['billed'])


def _attach_billed(path, payload):
    customer_id = int(payload['customer_id'])
    month = payload['month']
    with connection(path) as c:
        if payload.get('scope') == INVOICE_SCOPE_COMPANY:
            sites = payload.get('sites') or []
            billed_all = True
            for site in sites:
                site['billed'] = _billed_flag(c, customer_id, site.get('site_id') or '', month)
                billed_all = billed_all and site['billed']
            payload['billed'] = bool(sites) and billed_all
        elif payload.get('split_by_site'):
            invoices = payload.get('invoices') or []
            billed_all = True
            for invoice in invoices:
                invoice['billed'] = _billed_flag(c, customer_id, invoice.get('site_id') or '', month)
                billed_all = billed_all and invoice['billed']
            payload['billed'] = bool(invoices) and billed_all
            legacy = payload.get('legacy_invoice')
            if isinstance(legacy, dict):
                legacy['billed'] = _billed_flag(c, customer_id, '', month)
        else:
            payload['billed'] = _billed_flag(c, customer_id, payload.get('site_id') or '', month)
            for site in payload.get('sites') or []:
                site['billed'] = payload['billed']
    return payload


def compute_invoice_payload(path, data, customer_id, month, kind, invoice_scope, site_id, sort_path=None, cache=None):
    customer_name = _invoice_customer_name(data, customer_id)
    if cache is None:
        cache = {}
    if invoice_scope == INVOICE_SCOPE_COMPANY:
        site_defs = _invoice_sites_for_customer(path, data, customer_id)
        blocks = []
        for site in site_defs:
            block = _site_invoice_block(
                path, data, customer_id, month, kind, site.get('site_id') or '', sort_path, cache=cache,
            )
            if site.get('name'):
                block['site_name'] = site['name']
            blocks.append(block)
        if not blocks:
            blocks.append(_site_invoice_block(path, data, customer_id, month, kind, '', sort_path, cache=cache))
        subtotal = sum(int(block['subtotal'] or 0) for block in blocks)
        tax = tax_amount(subtotal)
        return dict(
            customer_id=customer_id,
            customer_name=customer_name,
            month=month,
            kind=kind,
            scope=invoice_scope,
            site_id='',
            site_name='会社',
            sites=blocks,
            people=[],
            cleaning_rows=[],
            monthly_subtotal=sum(int(block['monthly_subtotal'] or 0) for block in blocks),
            cleaning_subtotal=sum(int(block['cleaning_subtotal'] or 0) for block in blocks),
            cleaning_unset_count=sum(int(block['cleaning_unset_count'] or 0) for block in blocks),
            subtotal=subtotal,
            tax=tax,
            total=subtotal + tax,
            status='draft',
            confirmed_at='',
            issuer='',
        )
    wanted = '' if not site_id or site_id == SITE_ALL else site_id
    block = _site_invoice_block(path, data, customer_id, month, kind, wanted, sort_path, cache=cache)
    return dict(
        customer_id=customer_id,
        customer_name=customer_name,
        month=month,
        kind=kind,
        scope=invoice_scope,
        site_id=wanted,
        site_name=block['site_name'] if wanted else 'すべて',
        sites=[block],
        people=block['people'],
        cleaning_rows=block['cleaning_rows'],
        monthly_subtotal=block['monthly_subtotal'],
        cleaning_subtotal=block['cleaning_subtotal'],
        cleaning_unset_count=block['cleaning_unset_count'],
        subtotal=block['subtotal'],
        tax=block['tax'],
        total=block['total'],
        status='draft',
        confirmed_at='',
        issuer='',
    )


def _payload_from_confirmed_row(row, data):
    payload = json.loads(row['payload'])
    payload['status'] = 'confirmed'
    payload['confirmed_at'] = row['confirmed_at'] or payload.get('confirmed_at') or ''
    payload['can_write'] = bool(data.get('canWrite'))
    return payload


def _invoice_payload_for_site(path, data, customer_id, month, kind, invoice_scope, site_id, sort_path=None, cache=None):
    stored_site = '' if invoice_scope == INVOICE_SCOPE_COMPANY else (site_id or '')
    with connection(path) as c:
        row = _confirmed_invoice_row(c, customer_id, month, kind, invoice_scope, stored_site)
    if row:
        return _payload_from_confirmed_row(row, data)
    payload = compute_invoice_payload(
        path, data, customer_id, month, kind, invoice_scope, site_id, sort_path=sort_path, cache=cache,
    )
    payload['can_write'] = bool(data.get('canWrite'))
    return payload


def _named_invoice_sites(path, data, customer_id):
    return [
        site for site in _invoice_sites_for_customer(path, data, customer_id)
        if site.get('site_id') and site.get('site_id') != SITE_UNASSIGNED
    ]


def _include_unassigned_invoice(path, data, customer_id, month, kind, sort_path=None, cache=None):
    with connection(path) as c:
        if _has_unassigned_wearer(c, customer_id):
            return True
        if _confirmed_invoice_row(c, customer_id, month, kind, INVOICE_SCOPE_SITE, SITE_UNASSIGNED):
            return True
    if kind in (KIND_LEASE, KIND_CL):
        cleaning = cleaning_fee_rows(
            _sort_db_path(path, sort_path), path, data, customer_id, month, kind, SITE_UNASSIGNED, cache=cache,
        )
        if int(cleaning.get('quantity') or 0) or cleaning.get('rows'):
            return True
    return False


def _split_invoice_site_defs(path, data, customer_id, month, kind, sort_path=None, cache=None):
    named = _named_invoice_sites(path, data, customer_id)
    if not named:
        return _invoice_sites_for_customer(path, data, customer_id)
    rows = list(named)
    if _include_unassigned_invoice(path, data, customer_id, month, kind, sort_path=sort_path, cache=cache):
        rows.append(dict(site_id=SITE_UNASSIGNED, name=UNASSIGNED_SITE_NAME, category_name=''))
    return rows


def _split_site_invoices_state(path, data, customer_id, month, kind, sort_path=None, cache=None):
    invoices = []
    for site in _split_invoice_site_defs(path, data, customer_id, month, kind, sort_path=sort_path, cache=cache):
        site_id = site.get('site_id') or ''
        invoice = _invoice_payload_for_site(
            path, data, customer_id, month, kind, INVOICE_SCOPE_SITE, site_id, sort_path=sort_path, cache=cache,
        )
        if site.get('name'):
            invoice['site_name'] = site['name']
        invoices.append(invoice)
    legacy = None
    with connection(path) as c:
        row = _confirmed_invoice_row(c, customer_id, month, kind, INVOICE_SCOPE_SITE, '')
    if row:
        legacy = _payload_from_confirmed_row(row, data)
        legacy['legacy_all'] = True
    return dict(
        customer_id=customer_id,
        customer_name=_invoice_customer_name(data, customer_id),
        month=month,
        kind=kind,
        scope=INVOICE_SCOPE_SITE,
        site_id='',
        site_name='すべて',
        split_by_site=True,
        invoices=invoices,
        legacy_invoice=legacy,
        sites=[],
        people=[],
        cleaning_rows=[],
        status='confirmed' if invoices and all(item.get('status') == 'confirmed' for item in invoices) else 'draft',
        can_write=bool(data.get('canWrite')),
    )


def rental_invoice_state(path, data, params, sort_path=None):
    customer_id = scope(data, int(params.get('customer_id')))
    month = parse_month(params.get('month'))
    kind = parse_invoice_kind(params.get('kind') or params.get('service_type'))
    scope_name = parse_invoice_scope(params.get('scope'))
    site_id = parse_site_id(params.get('site_id'))
    if scope_name == INVOICE_SCOPE_COMPANY:
        site_id = ''
    ensure_tables(path)
    cache = {}
    if scope_name == INVOICE_SCOPE_SITE and not site_id and _named_invoice_sites(path, data, customer_id):
        return _attach_billed(path, _split_site_invoices_state(
            path, data, customer_id, month, kind, sort_path=sort_path, cache=cache,
        ))
    payload = _invoice_payload_for_site(
        path, data, customer_id, month, kind, scope_name, site_id, sort_path=sort_path, cache=cache,
    )
    return _attach_billed(path, payload)


def save_rental_invoice(path, data, user, body, sort_path=None):
    _require_write(user)
    if not isinstance(body, dict):
        raise ValueError('送信する内容を確認してください。')
    customer_id = scope(data, body.get('customer_id'))
    month = parse_month(body.get('month'), required=True)
    kind = parse_invoice_kind(body.get('kind') or body.get('service_type'))
    scope_name = parse_invoice_scope(body.get('scope'))
    site_id = parse_site_id(body.get('site_id'))
    if scope_name == INVOICE_SCOPE_COMPANY:
        site_id = ''
    stored_site = site_id or ''
    action = str(body.get('action') or '')
    now = datetime.now().isoformat(timespec='seconds')
    ensure_tables(path)
    data = dict(data)
    data['canWrite'] = True
    if (
        action == 'confirm'
        and scope_name == INVOICE_SCOPE_SITE
        and not stored_site
        and _named_invoice_sites(path, data, customer_id)
    ):
        raise ValueError('拠点ごとに確定してください。')
    if action == 'confirm':
        snapshot = compute_invoice_payload(
            path, data, customer_id, month, kind, scope_name, site_id, sort_path=sort_path,
        )
        snapshot['status'] = 'confirmed'
        snapshot['confirmed_at'] = now
        snapshot['issuer'] = str(body.get('issuer') or '')[:200]
        with connection(path) as c:
            c.execute('BEGIN IMMEDIATE')
            try:
                existing = _confirmed_invoice_row(c, customer_id, month, kind, scope_name, stored_site)
                if existing:
                    raise ValueError('この請求書はすでに確定しています。')
                c.execute(
                    'INSERT INTO rental_fee_invoices('
                    'customer_id, month, kind, scope, site_id, payload, confirmed_at, confirmed_by'
                    ') VALUES(?,?,?,?,?,?,?,?)',
                    (
                        customer_id, month, kind, scope_name, stored_site,
                        json.dumps(snapshot, ensure_ascii=False), now, user['id'] if user else None,
                    ),
                )
                c.commit()
            except Exception:
                c.rollback()
                raise
    elif action == 'cancel':
        with connection(path) as c:
            c.execute('BEGIN IMMEDIATE')
            try:
                existing = _confirmed_invoice_row(c, customer_id, month, kind, scope_name, stored_site)
                if not existing:
                    raise ValueError('確定済みの請求書がありません。')
                c.execute(
                    'DELETE FROM rental_fee_invoices '
                    'WHERE customer_id=? AND month=? AND kind=? AND scope=? AND site_id=?',
                    (customer_id, month, kind, scope_name, stored_site),
                )
                c.commit()
            except Exception:
                c.rollback()
                raise
    else:
        raise ValueError('操作を確認してください。')
    state = rental_invoice_state(path, data, dict(
        customer_id=customer_id, month=month, kind=kind, scope=scope_name, site_id=stored_site or SITE_ALL,
    ), sort_path=sort_path)
    state['saved_at'] = now
    return state
