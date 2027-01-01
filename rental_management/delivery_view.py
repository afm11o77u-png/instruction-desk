"""データ閲覧: 確定済み出荷を納品日ごとに集計する。料金計算・請求はしない。"""
from calendar import monthrange
from contextlib import closing
from datetime import date
from pathlib import Path
from urllib.parse import quote
import io
import sqlite3

SERVICE_ALL = 'all'
SERVICE_UNKNOWN = '区分不明'
SERVICES = ('レンタル', 'リース', 'CL')
SITE_ALL = 'all'
SITE_UNASSIGNED = '__unassigned__'
DEPARTMENT_ALL = 'all'
DEPARTMENT_EMPTY = '__empty__'
EMPTY_DEPARTMENT = '部署未設定'
EMPTY_PRODUCT = '商品未設定'
EMPTY_WEARER = '着用者なし'
VIEW_PRODUCT = 'product'
VIEW_PERSON = 'person'


def scope(data, cid):
    if type(cid) is not int or cid < 1:
        raise ValueError('顧客を確認してください。')
    if cid not in {x['id'] for x in data.get('customers') or []}:
        raise PermissionError('この顧客を扱う権限がありません。')
    return cid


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
        parsed = date.fromisoformat(raw[:10])
    except ValueError:
        return None
    if parsed.isoformat() != raw[:10]:
        return None
    return parsed


def parse_site_id(value):
    raw = '' if value is None else str(value).strip()
    if not raw or raw == SITE_ALL:
        return ''
    if len(raw) > 200:
        raise ValueError('拠点を確認してください。')
    return raw


def parse_department(value):
    raw = '' if value is None else str(value).strip()
    if not raw or raw in (DEPARTMENT_ALL, 'すべて'):
        return ''
    if len(raw) > 200:
        raise ValueError('部署を確認してください。')
    return raw


def parse_service_type(value):
    raw = '' if value is None else str(value).strip()
    if not raw or raw == SERVICE_ALL or raw == 'すべて':
        return SERVICE_ALL
    if raw not in SERVICES:
        raise ValueError('区分を確認してください。')
    return raw


def parse_view(value):
    raw = '' if value is None else str(value).strip()
    if raw in (VIEW_PERSON, '個人別', 'person'):
        return VIEW_PERSON
    return VIEW_PRODUCT


def group_category(service_type):
    value = str(service_type or '').strip()
    if value in ('CL', 'クリーニングのみ'):
        return 'CL'
    if value in ('レンタル', 'リース'):
        return value
    return SERVICE_UNKNOWN


def _connect(path):
    target = Path(path)
    if not target.exists():
        return None
    conn = sqlite3.connect(str(target), timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def _text(value):
    return '' if value is None else str(value).strip()


def _customer_name(data, customer_id):
    for item in data.get('customers') or []:
        if item.get('id') == customer_id:
            return _text(item.get('name')) or '顧客'
    return '顧客'


def _site_name(data, site_id):
    if not site_id:
        return ''
    for item in data.get('sites') or []:
        if str(item.get('id') or '') == str(site_id):
            return _text(item.get('name'))
    return ''


def loan_covers_day(loan, day):
    issued = parse_iso_day(loan.get('issued_date') if isinstance(loan, dict) else loan['issued_date'])
    returned_raw = loan.get('returned_date') if isinstance(loan, dict) else loan['returned_date']
    returned = parse_iso_day(returned_raw)
    if issued and issued > day:
        return False
    if returned and returned < day:
        return False
    return True


def pick_loan_as_of(loans, day):
    covering = [loan for loan in loans if loan_covers_day(loan, day)]
    if not covering:
        return None
    covering.sort(key=lambda loan: (
        parse_iso_day(loan['issued_date'] if not isinstance(loan, dict) else loan.get('issued_date')) or date.min,
        int(loan['id'] if not isinstance(loan, dict) else loan.get('id') or 0),
    ))
    return covering[-1]


def _prepare_loans_for_pick(loans):
    prepared = []
    for loan in loans or []:
        issued = parse_iso_day(loan.get('issued_date') if isinstance(loan, dict) else loan['issued_date'])
        returned_raw = loan.get('returned_date') if isinstance(loan, dict) else loan['returned_date']
        returned = parse_iso_day(returned_raw)
        ident = int(loan['id'] if not isinstance(loan, dict) else loan.get('id') or 0)
        prepared.append((issued or date.min, ident, issued, returned, loan))
    prepared.sort(key=lambda item: (item[0], item[1]))
    return prepared


def _pick_prepared_loan(prepared, day):
    chosen = None
    for _issued_key, _ident, issued, returned, loan in prepared:
        if issued and issued > day:
            continue
        if returned and returned < day:
            continue
        chosen = loan
    return chosen


def _load_units_by_barcode(rental_conn, barcodes):
    if not rental_conn or not barcodes:
        return {}
    found = {}
    codes = list(barcodes)
    for i in range(0, len(codes), 400):
        chunk = codes[i:i + 400]
        placeholders = ','.join('?' for _ in chunk)
        rows = rental_conn.execute(
            f'SELECT id, barcode, customer_id, customer_product_id FROM units WHERE barcode IN ({placeholders})',
            chunk,
        ).fetchall()
        for row in rows:
            found[_text(row['barcode'])] = dict(row)
    return found


def _load_loans_by_unit(rental_conn, unit_ids):
    if not rental_conn or not unit_ids:
        return {}
    found = {int(uid): [] for uid in unit_ids}
    ids = list(found)
    for i in range(0, len(ids), 400):
        chunk = ids[i:i + 400]
        placeholders = ','.join('?' for _ in chunk)
        rows = rental_conn.execute(
            'SELECT l.id, l.unit_id, l.wearer_id, l.contract_id, l.issued_date, l.returned_date, '
            'k.service_type, k.source_ref, w.employee_code, w.name AS wearer_name, w.department, w.site_id '
            'FROM loans l '
            'LEFT JOIN contracts k ON k.id=l.contract_id '
            'LEFT JOIN wearers w ON w.id=l.wearer_id '
            f'WHERE l.unit_id IN ({placeholders}) ORDER BY l.id',
            chunk,
        ).fetchall()
        for row in rows:
            found.setdefault(int(row['unit_id']), []).append(dict(row))
    return found


def _confirmed_outbound_rows(sort_conn, customer_id, month_start, month_end):
    if not sort_conn:
        return []
    start = month_start.isoformat()
    end = month_end.isoformat()
    try:
        rows = sort_conn.execute(
            'SELECT r.id, r.barcode, r.customer_id, r.wearer_name, r.product_name, r.size, '
            'r.site_id, r.site_name, r.department, r.cancelled, r.confirmed, r.confirmation_id, '
            'c.delivery_date '
            'FROM records r '
            'JOIN confirmations c ON c.id=r.confirmation_id '
            'WHERE r.direction=? AND r.cancelled=0 AND r.confirmed=1 '
            'AND r.customer_id=? AND c.delivery_date>=? AND c.delivery_date<=?',
            ('出荷', customer_id, start, end),
        ).fetchall()
    except sqlite3.Error:
        return []
    rows = list(rows)
    rows.sort(key=lambda row: (row['delivery_date'] or '', int(row['id'] or 0)))
    return rows


def _empty_counts(month_days):
    return [0] * month_days


def _add_count(counts, day_index):
    counts[day_index] += 1


def _row_total(counts):
    return sum(counts)


def _matches_site(site_id, wanted):
    if not wanted:
        return True
    current = _text(site_id)
    if wanted == SITE_UNASSIGNED:
        return not current
    return current == wanted


def _department_key(name):
    text_name = _text(name)
    if not text_name or text_name == EMPTY_DEPARTMENT:
        return ''
    return text_name


def _matches_department(name, wanted):
    if not wanted:
        return True
    current = _department_key(name)
    if wanted in (DEPARTMENT_EMPTY, EMPTY_DEPARTMENT, '未設定'):
        return not current
    return current == wanted


def _department_choices(items):
    found = []
    seen = set()
    unassigned = 0
    for item in items:
        key = _department_key(item.get('department'))
        if not key:
            unassigned += 1
            continue
        if key in seen:
            continue
        seen.add(key)
        found.append(key)
    found.sort()
    return found, unassigned


def _matches_service(category, wanted):
    if wanted == SERVICE_ALL:
        return True
    return category == wanted


def _wearer_label(employee_code, wearer_name):
    code = _text(employee_code)
    name = _text(wearer_name) or EMPTY_WEARER
    return (code + ' ' + name).strip() if code else name


def _row_get(row, key):
    if isinstance(row, dict):
        return row.get(key)
    return row[key]


def _confirmed_outbound_slim_rows(sort_conn, customer_id, month_start, month_end):
    if not sort_conn:
        return []
    start = month_start.isoformat()
    end = month_end.isoformat()
    try:
        rows = sort_conn.execute(
            'SELECT r.id, r.barcode, r.product_name, r.site_id, r.department, c.delivery_date '
            'FROM records r '
            'JOIN confirmations c ON c.id=r.confirmation_id '
            'WHERE r.direction=? AND r.cancelled=0 AND r.confirmed=1 '
            'AND r.customer_id=? AND c.delivery_date>=? AND c.delivery_date<=?',
            ('出荷', customer_id, start, end),
        ).fetchall()
    except sqlite3.Error:
        return []
    rows = list(rows)
    rows.sort(key=lambda row: (row['delivery_date'] or '', int(row['id'] or 0)))
    return rows


def _load_loans_for_cleaning(rental_conn, unit_ids):
    if not rental_conn or not unit_ids:
        return {}
    found = {int(uid): [] for uid in unit_ids}
    ids = list(found)
    for i in range(0, len(ids), 400):
        chunk = ids[i:i + 400]
        placeholders = ','.join('?' for _ in chunk)
        rows = rental_conn.execute(
            'SELECT l.id, l.unit_id, l.issued_date, l.returned_date, k.service_type, k.source_ref, w.site_id, w.department '
            'FROM loans l '
            'LEFT JOIN contracts k ON k.id=l.contract_id '
            'LEFT JOIN wearers w ON w.id=l.wearer_id '
            f'WHERE l.unit_id IN ({placeholders}) ORDER BY l.id',
            chunk,
        ).fetchall()
        for row in rows:
            found.setdefault(int(row['unit_id']), []).append(dict(row))
    return found


def collect_delivery_items(sort_path, rental_path, customer_id, month, *, slim=False):
    month = parse_month(month, required=True)
    month_start, month_end, month_days = month_bounds(month)
    sort_conn = _connect(sort_path)
    rental_conn = _connect(rental_path)
    try:
        records = (
            _confirmed_outbound_slim_rows(sort_conn, customer_id, month_start, month_end)
            if slim else
            _confirmed_outbound_rows(sort_conn, customer_id, month_start, month_end)
        )
        barcodes = {_text(_row_get(row, 'barcode')) for row in records if _text(_row_get(row, 'barcode'))}
        units = _load_units_by_barcode(rental_conn, barcodes)
        unit_ids = {int(unit['id']) for unit in units.values()}
        loans_by_unit = (
            _load_loans_for_cleaning(rental_conn, unit_ids)
            if slim else
            _load_loans_by_unit(rental_conn, unit_ids)
        )
        prepared_loans = {
            unit_id: _prepare_loans_for_pick(loans)
            for unit_id, loans in loans_by_unit.items()
        }
        items = []
        month_start_iso = month_start.isoformat()
        month_end_iso = month_end.isoformat()
        day_cache = {}
        loan_cache = {}
        for row in records:
            delivery_raw = _row_get(row, 'delivery_date') or ''
            day = day_cache.get(delivery_raw)
            if delivery_raw not in day_cache:
                day = parse_iso_day(delivery_raw)
                day_cache[delivery_raw] = day
            if not day:
                continue
            day_iso = day.isoformat()
            if day_iso < month_start_iso or day_iso > month_end_iso:
                continue
            barcode = _text(_row_get(row, 'barcode'))
            unit = units.get(barcode)
            loan = None
            if unit:
                cache_key = (int(unit['id']), day_iso)
                if cache_key in loan_cache:
                    loan = loan_cache[cache_key]
                else:
                    loan = _pick_prepared_loan(prepared_loans.get(int(unit['id']), []), day)
                    loan_cache[cache_key] = loan
            category = group_category(loan.get('service_type') if loan else '')
            site_id = _text(_row_get(row, 'site_id'))
            if not site_id and loan:
                site_id = _text(loan.get('site_id'))
            product_name = _text(_row_get(row, 'product_name')) or EMPTY_PRODUCT
            customer_product_id = None
            if unit and unit.get('customer_product_id') not in (None, ''):
                try:
                    customer_product_id = int(unit['customer_product_id'])
                except (TypeError, ValueError):
                    customer_product_id = None
            source_ref = _text(loan.get('source_ref')) if loan else ''
            department = _text(_row_get(row, 'department'))
            if not department and loan:
                department = _text(loan.get('department'))
            if not department:
                department = EMPTY_DEPARTMENT
            if slim:
                items.append(dict(
                    product_name=product_name,
                    site_id=site_id,
                    department=department,
                    service_type=category,
                    customer_product_id=customer_product_id,
                    source_ref=source_ref,
                ))
                continue
            employee_code = _text(loan.get('employee_code')) if loan else ''
            wearer_name = _text(loan.get('wearer_name')) if loan else ''
            if not wearer_name:
                wearer_name = _text(_row_get(row, 'wearer_name')) or EMPTY_WEARER
            items.append(dict(
                record_id=int(_row_get(row, 'id')),
                barcode=barcode,
                delivery_date=day_iso,
                day=day.day,
                product_name=product_name,
                department=department,
                employee_code=employee_code,
                wearer_name=wearer_name,
                wearer_label=_wearer_label(employee_code, wearer_name),
                site_id=site_id,
                site_name=_text(_row_get(row, 'site_name')),
                service_type=category,
                customer_product_id=customer_product_id,
                contract_id=int(loan['contract_id']) if loan and loan.get('contract_id') not in (None, '') else None,
                source_ref=source_ref,
            ))
        return items, month_days
    finally:
        if sort_conn:
            sort_conn.close()
        if rental_conn:
            rental_conn.close()


def _build_views(items, month_days):
    product_map = {}
    person_map = {}
    daily = _empty_counts(month_days)
    for item in items:
        day_index = int(item['day']) - 1
        if day_index < 0 or day_index >= month_days:
            continue
        _add_count(daily, day_index)
        product = item['product_name']
        product_counts = product_map.setdefault(product, _empty_counts(month_days))
        _add_count(product_counts, day_index)
        dept = item['department']
        wearer_key = (item['employee_code'], item['wearer_name'], item['wearer_label'])
        wearers = person_map.setdefault(dept, {})
        products = wearers.setdefault(wearer_key, {})
        wearer_counts = products.setdefault(product, _empty_counts(month_days))
        _add_count(wearer_counts, day_index)

    product_rows = []
    for name in sorted(product_map):
        counts = product_map[name]
        product_rows.append(dict(product_name=name, counts=counts, total=_row_total(counts)))

    person_groups = []
    for department in sorted(person_map):
        wearers = []
        dept_counts = _empty_counts(month_days)
        for wearer_key in sorted(person_map[department], key=lambda key: (key[0], key[1], key[2])):
            products = []
            wearer_counts = _empty_counts(month_days)
            product_map_for_wearer = person_map[department][wearer_key]
            for product_name in sorted(product_map_for_wearer):
                counts = product_map_for_wearer[product_name]
                products.append(dict(product_name=product_name, counts=counts, total=_row_total(counts)))
                for i, n in enumerate(counts):
                    wearer_counts[i] += n
                    dept_counts[i] += n
            wearers.append(dict(
                employee_code=wearer_key[0],
                wearer_name=wearer_key[1],
                wearer_label=wearer_key[2],
                products=products,
                counts=wearer_counts,
                total=_row_total(wearer_counts),
            ))
        person_groups.append(dict(
            department=department,
            wearers=wearers,
            counts=dept_counts,
            total=_row_total(dept_counts),
        ))
    return product_rows, person_groups, daily, _row_total(daily)


def delivery_view_state(sort_path, rental_path, data, params):
    customer_id = scope(data, int(params.get('customer_id')))
    month = parse_month(params.get('month'))
    site_id = parse_site_id(params.get('site_id'))
    department = parse_department(params.get('department'))
    service_type = parse_service_type(params.get('service_type'))
    items, month_days = collect_delivery_items(
        sort_path, rental_path, customer_id, month,
    )
    service_filtered = [item for item in items if _matches_service(item['service_type'], service_type)]
    site_unassigned = sum(1 for item in service_filtered if not _text(item.get('site_id')))
    site_filtered = [item for item in service_filtered if _matches_site(item['site_id'], site_id)]
    departments, department_unassigned = _department_choices(site_filtered)
    filtered = [item for item in site_filtered if _matches_department(item.get('department'), department)]
    product_rows, person_groups, daily, grand_total = _build_views(filtered, month_days)
    month_start, month_end, _ = month_bounds(month)
    payload = dict(
        customer_id=customer_id,
        customer_name=_customer_name(data, customer_id),
        month=month,
        month_days=month_days,
        days=list(range(1, month_days + 1)),
        period_start=month_start.isoformat(),
        period_end=month_end.isoformat(),
        site_id=site_id or SITE_ALL,
        site_name=_site_name(data, site_id) if site_id and site_id != SITE_UNASSIGNED else (
            '拠点未設定' if site_id == SITE_UNASSIGNED else 'すべて'
        ),
        service_type=service_type,
        site_unassigned=site_unassigned,
        department=department or DEPARTMENT_ALL,
        departments=departments,
        department_unassigned=department_unassigned,
        product_rows=product_rows,
        person_groups=person_groups,
        daily_totals=daily,
        grand_total=grand_total,
    )
    billing = str(params.get('billing') or '') in ('1', 'true', 'person_bill')
    if billing:
        kind = str(params.get('kind') or service_type or '')
        payload = _attach_billing_prices(payload, data, rental_path, customer_id, kind)
    return payload


def _xlsx_count(value):
    return int(value) if value else None


def _attach_billing_prices(payload, data, rental_path, customer_id, kind):
    from rental_management.rental_fees import (
        KIND_CL, KIND_LEASE, _cleaning_price_maps, _fallback_cleaning_prices, _item_cleaning_fee,
    )
    if kind not in (KIND_LEASE, KIND_CL, 'all'):
        return payload
    prices_by_ref = _cleaning_price_maps(data)
    fallback = {}
    if kind in (KIND_LEASE, KIND_CL):
        fallback = _fallback_cleaning_prices(data, customer_id, kind)
    else:
        fallback.update(_fallback_cleaning_prices(data, customer_id, KIND_LEASE))
        fallback.update(_fallback_cleaning_prices(data, customer_id, KIND_CL))
    name_keys = {}

    def price_for(product_name):
        item = dict(product_name=product_name, customer_product_id=None, source_ref='')
        return _item_cleaning_fee(item, prices_by_ref, fallback, name_keys)

    def with_price(row):
        fee = price_for(row.get('product_name') or '')
        total = int(row.get('total') or 0)
        row = dict(row)
        row['unit_price'] = fee
        row['fee_unset'] = fee is None
        row['amount'] = None if fee is None else int(fee) * total
        return row

    payload = dict(payload)
    payload['product_rows'] = [with_price(row) for row in payload.get('product_rows') or []]
    groups = []
    for group in payload.get('person_groups') or []:
        wearers = []
        dept_amount = 0
        dept_unset = False
        for wearer in group.get('wearers') or []:
            products = [with_price(product) for product in wearer.get('products') or []]
            amount = 0
            unset = False
            for product in products:
                if product['fee_unset']:
                    unset = True
                else:
                    amount += int(product['amount'] or 0)
            wearer = dict(wearer)
            wearer['products'] = products
            wearer['amount'] = amount
            wearer['fee_unset'] = unset
            wearer['tax'] = 0 if unset else (amount * 10) // 100
            wearers.append(wearer)
            dept_amount += amount
            dept_unset = dept_unset or unset
        group = dict(group)
        group['wearers'] = wearers
        group['amount'] = dept_amount
        group['fee_unset'] = dept_unset
        group['tax'] = 0 if dept_unset else (dept_amount * 10) // 100
        groups.append(group)
    payload['person_groups'] = groups
    payload['billing'] = True
    return payload


def delivery_view_xlsx(sort_path, rental_path, data, params):
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    payload = delivery_view_state(sort_path, rental_path, data, params)
    view = parse_view(params.get('view'))
    billing = str(params.get('billing') or '') in ('1', 'true', 'person_bill')
    kind = str(params.get('kind') or params.get('service_type') or '')
    if billing:
        payload = _attach_billing_prices(payload, data, rental_path, payload['customer_id'], kind or payload.get('service_type'))
        view = VIEW_PERSON
    month_days = int(payload['month_days'])
    customer_name = payload['customer_name']
    if billing:
        title = '商品別納品実績一覧（個人請求資料）'
    else:
        title = '商品別納品実績一覧（個人）' if view == VIEW_PERSON else 'マスタ商品別納品実績一覧'
    period = payload['period_start'].replace('-', '/') + '～' + payload['period_end'].replace('-', '/')

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = '個人' if view == VIEW_PERSON else '商品別'

    thin = Border(
        left=Side(style='thin', color='B7C9BE'),
        right=Side(style='thin', color='B7C9BE'),
        top=Side(style='thin', color='B7C9BE'),
        bottom=Side(style='thin', color='B7C9BE'),
    )
    head_fill = PatternFill('solid', fgColor='EAF2ED')
    total_fill = PatternFill('solid', fgColor='F4F7F5')
    name_font = Font(name='Yu Gothic', size=10)
    head_font = Font(name='Yu Gothic', size=10, bold=True, color='184E2C')
    title_font = Font(name='Yu Gothic', size=13, bold=True, color='184E2C')

    name_cols = 3 if view == VIEW_PERSON else 1
    total_col = name_cols + month_days + 1
    price_col = total_col + 1 if billing else None
    amount_col = total_col + 2 if billing else None
    last_col = amount_col or total_col
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max(1, last_col - 1))
    cell = ws.cell(1, 1, title)
    cell.font = title_font
    ws.cell(1, last_col, period).font = name_font
    ws.cell(2, 1, customer_name).font = Font(name='Yu Gothic', size=11, bold=True)
    bits = []
    if payload['service_type'] != SERVICE_ALL:
        bits.append(payload['service_type'])
    if payload['site_id'] != SITE_ALL:
        bits.append(payload['site_name'])
    if payload.get('department') and payload.get('department') != DEPARTMENT_ALL:
        bits.append('部署未設定' if payload['department'] == DEPARTMENT_EMPTY else payload['department'])
    if bits:
        ws.cell(2, 2, ' / '.join(bits)).font = name_font

    header_row = 4
    if view == VIEW_PERSON:
        headers = ['部署', '着用者', '商品']
    else:
        headers = ['商品']
    headers.extend(str(day) for day in payload['days'])
    headers.append('合計')
    if billing:
        headers.extend(['単価', '金額'])
    for col, label in enumerate(headers, 1):
        item = ws.cell(header_row, col, label)
        item.font = head_font
        item.fill = head_fill
        item.alignment = Alignment(horizontal='center', vertical='center')
        item.border = thin

    def write_counts(row_idx, counts, total, fill=None):
        for i, n in enumerate(counts):
            item = ws.cell(row_idx, name_cols + 1 + i, _xlsx_count(n))
            item.font = name_font
            item.alignment = Alignment(horizontal='center')
            item.border = thin
            if fill:
                item.fill = fill
        item = ws.cell(row_idx, total_col, int(total or 0))
        item.font = Font(name='Yu Gothic', size=10, bold=True)
        item.alignment = Alignment(horizontal='center')
        item.border = thin
        if fill:
            item.fill = fill
        if billing:
            for col in (price_col, amount_col):
                extra = ws.cell(row_idx, col, '')
                extra.border = thin
                if fill:
                    extra.fill = fill

    def write_billing(row_idx, unit_price, amount, fee_unset=False, fill=None):
        if not billing:
            return
        price_text = '単価未設定' if fee_unset else ('' if unit_price is None else int(unit_price))
        amount_text = '' if fee_unset or amount is None else int(amount)
        for col, value in ((price_col, price_text), (amount_col, amount_text)):
            item = ws.cell(row_idx, col, value)
            item.font = name_font
            item.alignment = Alignment(horizontal='center')
            item.border = thin
            if fill:
                item.fill = fill

    def write_name_cells(row_idx, values, fill=None, bold=False):
        for col in range(1, name_cols + 1):
            value = values[col - 1] if col - 1 < len(values) else ''
            item = ws.cell(row_idx, col, value)
            item.font = Font(name='Yu Gothic', size=10, bold=bold)
            item.alignment = Alignment(horizontal='left', vertical='center')
            item.border = thin
            if fill:
                item.fill = fill

    row_idx = header_row + 1
    if view == VIEW_PERSON:
        for group in payload['person_groups']:
            write_name_cells(row_idx, [group['department'], '', ''], fill=head_fill, bold=True)
            for col in range(name_cols + 1, last_col + 1):
                item = ws.cell(row_idx, col, '')
                item.fill = head_fill
                item.border = thin
            row_idx += 1
            for wearer in group['wearers']:
                write_name_cells(row_idx, ['', wearer['wearer_label'], ''], bold=True)
                for col in range(name_cols + 1, last_col + 1):
                    ws.cell(row_idx, col, '').border = thin
                row_idx += 1
                for product in wearer['products']:
                    write_name_cells(row_idx, ['', '', product['product_name']])
                    write_counts(row_idx, product['counts'], product['total'])
                    write_billing(
                        row_idx, product.get('unit_price'), product.get('amount'),
                        fee_unset=bool(product.get('fee_unset')),
                    )
                    row_idx += 1
                write_name_cells(row_idx, ['', '', '個人計' if billing else '個人合計'], fill=total_fill, bold=True)
                write_counts(row_idx, wearer['counts'], wearer['total'], fill=total_fill)
                write_billing(row_idx, None, wearer.get('amount'), fee_unset=bool(wearer.get('fee_unset')), fill=total_fill)
                row_idx += 1
                if billing:
                    tax = int(wearer.get('tax') or 0)
                    amount = int(wearer.get('amount') or 0)
                    write_name_cells(row_idx, ['', '', '消費税'], fill=total_fill, bold=True)
                    write_counts(row_idx, [0] * month_days, 0, fill=total_fill)
                    write_billing(row_idx, None, tax, fill=total_fill)
                    row_idx += 1
                    write_name_cells(row_idx, ['', '', '消費税込'], fill=total_fill, bold=True)
                    write_counts(row_idx, [0] * month_days, 0, fill=total_fill)
                    write_billing(row_idx, None, amount + tax, fill=total_fill)
                    row_idx += 1
            write_name_cells(row_idx, ['', '', '部署計' if billing else '部署合計'], fill=total_fill, bold=True)
            write_counts(row_idx, group['counts'], group['total'], fill=total_fill)
            write_billing(row_idx, None, group.get('amount'), fee_unset=bool(group.get('fee_unset')), fill=total_fill)
            row_idx += 1
            if billing:
                tax = int(group.get('tax') or 0)
                amount = int(group.get('amount') or 0)
                write_name_cells(row_idx, ['', '', '消費税'], fill=total_fill, bold=True)
                write_counts(row_idx, [0] * month_days, 0, fill=total_fill)
                write_billing(row_idx, None, tax, fill=total_fill)
                row_idx += 1
                write_name_cells(row_idx, ['', '', '消費税込'], fill=total_fill, bold=True)
                write_counts(row_idx, [0] * month_days, 0, fill=total_fill)
                write_billing(row_idx, None, amount + tax, fill=total_fill)
                row_idx += 1
    else:
        for product in payload['product_rows']:
            write_name_cells(row_idx, [product['product_name']])
            write_counts(row_idx, product['counts'], product['total'])
            row_idx += 1

    write_name_cells(row_idx, (['', '', '日別合計'] if view == VIEW_PERSON else ['日別合計']), fill=total_fill, bold=True)
    write_counts(row_idx, payload['daily_totals'], payload['grand_total'], fill=total_fill)

    ws.freeze_panes = 'B5' if view == VIEW_PRODUCT else 'D5'
    ws.auto_filter.ref = None
    widths = [18, 22, 24] if view == VIEW_PERSON else [28]
    for i, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = width
    for i in range(name_cols + 1, total_col):
        ws.column_dimensions[get_column_letter(i)].width = 4.2
    ws.column_dimensions[get_column_letter(total_col)].width = 8
    if billing:
        ws.column_dimensions[get_column_letter(price_col)].width = 10
        ws.column_dimensions[get_column_letter(amount_col)].width = 10
        ws.title = '個人請求'
    ws.page_setup.orientation = 'landscape'
    ws.page_setup.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_title_rows = '1:4'
    ws.sheet_properties.pageSetUpPr.fitToPage = True

    buf = io.BytesIO()
    wb.save(buf)
    safe_name = ''.join(ch for ch in customer_name if ch not in '\\/:*?"<>|')[:60] or '顧客'
    kind_label = '個人請求' if billing else ('個人別' if view == VIEW_PERSON else '商品別')
    fname = f'{safe_name}_{payload["month"]}_{kind_label}納品実績.xlsx'
    return (
        200,
        buf.getvalue(),
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        {'Content-Disposition': "attachment; filename*=UTF-8''" + quote(fname)},
    )
