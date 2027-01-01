"""サイズ表からバーコードを一括発行する。登録・貸与は rental_management.save を再利用する。"""
from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from datetime import date, datetime

import size_sheets
from rental_management import service as rental

ISSUE_TABLE = 'size_sheet_barcode_issues'


def _user_field(user, key, default=None):
    """sqlite3.Row と dict のどちらでも項目を読む。Row には .get がない。"""
    if user is None:
        return default
    if isinstance(user, dict):
        value = user.get(key, default)
        return default if value is None else value
    try:
        value = user[key]
    except (KeyError, IndexError, TypeError):
        return default
    return default if value is None else value


def can_issue(user):
    return bool(user and rental.can_write(user))


def can_read_sheets(user):
    if not user or _user_field(user, 'must_change'):
        return False
    if can_issue(user):
        return True
    return _user_field(user, 'role') in ('owner', 'floor2', 'floor3')


def _deny_issue(user):
    if not user or _user_field(user, 'must_change'):
        return 401, {'error': 'ログインし直してください。'}
    if not rental.can_open(user):
        return 403, {'error': 'レンタル管理を利用する権限がありません。'}
    if not rental.can_write(user):
        return 403, {'error': '登録・貸与を行う権限がありません。'}
    return None


def _deny_read(user):
    blocked = _deny_issue(user)
    if blocked:
        return blocked
    if not can_read_sheets(user):
        return 403, {'error': 'サイズ表を閲覧する権限がありません。'}
    return None


def ensure_issue_table(rental_conn):
    rental_conn.execute(
        'CREATE TABLE IF NOT EXISTS size_sheet_barcode_issues('
        'sheet_id INTEGER NOT NULL,'
        'row_id TEXT NOT NULL,'
        'wearer_id INTEGER,'
        "barcodes_json TEXT NOT NULL DEFAULT '[]',"
        "issued_at TEXT NOT NULL DEFAULT '',"
        "issued_by TEXT NOT NULL DEFAULT '',"
        'PRIMARY KEY(sheet_id, row_id))'
    )
    cols = {row[1] for row in rental_conn.execute('PRAGMA table_info(size_sheet_barcode_issues)')}
    extras = {
        'customer_id': 'INTEGER',
        'fingerprint': "TEXT NOT NULL DEFAULT ''",
        'person_key': "TEXT NOT NULL DEFAULT ''",
        'items_json': "TEXT NOT NULL DEFAULT '[]'",
    }
    for name, decl in extras.items():
        if name not in cols:
            rental_conn.execute(f'ALTER TABLE size_sheet_barcode_issues ADD COLUMN {name} {decl}')
    rental_conn.execute(
        'CREATE TABLE IF NOT EXISTS size_sheet_barcode_issue_events('
        'id INTEGER PRIMARY KEY AUTOINCREMENT,'
        'sheet_id INTEGER NOT NULL,'
        'row_id TEXT NOT NULL,'
        'wearer_id INTEGER,'
        'customer_id INTEGER,'
        "barcodes_json TEXT NOT NULL DEFAULT '[]',"
        "items_json TEXT NOT NULL DEFAULT '[]',"
        "fingerprint TEXT NOT NULL DEFAULT '',"
        "issued_at TEXT NOT NULL DEFAULT '',"
        "issued_by TEXT NOT NULL DEFAULT '')"
    )
    rental_conn.execute(
        'CREATE INDEX IF NOT EXISTS size_sheet_barcode_issue_events_row '
        'ON size_sheet_barcode_issue_events(sheet_id, row_id, id)'
    )
    existing = rental_conn.execute('SELECT COUNT(*) FROM size_sheet_barcode_issue_events').fetchone()[0]
    if not existing:
        for row in rental_conn.execute('SELECT * FROM size_sheet_barcode_issues'):
            keys = row.keys()
            rental_conn.execute(
                'INSERT INTO size_sheet_barcode_issue_events('
                'sheet_id, row_id, wearer_id, customer_id, barcodes_json, items_json, fingerprint, issued_at, issued_by'
                ') VALUES(?,?,?,?,?,?,?,?,?)',
                (
                    row['sheet_id'],
                    row['row_id'],
                    row['wearer_id'],
                    row['customer_id'] if 'customer_id' in keys else None,
                    row['barcodes_json'],
                    row['items_json'] if 'items_json' in keys else '[]',
                    row['fingerprint'] if 'fingerprint' in keys else '',
                    row['issued_at'],
                    row['issued_by'],
                ),
            )


def nfkc(value) -> str:
    return unicodedata.normalize('NFKC', str(value or ''))


def norm_text(value) -> str:
    text = nfkc(value).replace('\u3000', ' ').replace('\u00a0', ' ')
    return re.sub(r'\s+', ' ', text).strip()


def norm_name(value) -> str:
    return re.sub(r'\s+', '', norm_text(value))


def names_equal(a, b) -> bool:
    return bool(norm_text(a)) and norm_text(a) == norm_text(b)


def _parse_qty(raw, has_size: bool):
    text = norm_text(raw)
    if not text:
        return 1 if has_size else 0
    if not re.fullmatch(r'\d+', text):
        return None
    qty = int(text)
    if qty < 1 or qty > 99:
        return None
    return qty


def expand_row_items(products, row):
    items = []
    unresolved = []
    items_raw = row.get('items') or []
    qtys_raw = row.get('qtys') or []
    for i, product_name in enumerate(products or []):
        size = norm_text(items_raw[i] if i < len(items_raw) else '')
        qty_raw = qtys_raw[i] if i < len(qtys_raw) else ''
        qty = _parse_qty(qty_raw, bool(size))
        if not size and not norm_text(qty_raw):
            continue
        label = product_name or f'商品{i + 1}'
        if not size or qty is None:
            unresolved.append({'product': label, 'size': size, 'qty': qty_raw, 'reason': 'サイズまたは枚数を確認してください。'})
            continue
        items.append({'product': label, 'size': size, 'qty': qty, 'index': i})
    return items, unresolved


def _sheet_person_fields(sheet_row):
    return (
        ('managementNo', norm_text(sheet_row.get('managementNo')), False),
        ('name', norm_name(sheet_row.get('name')), True),
        ('employeeCode', norm_text(sheet_row.get('employeeCode')), False),
        ('department', norm_text(sheet_row.get('department')), False),
    )


def _wearer_person_fields(wearer):
    return {
        'managementNo': norm_text(wearer.get('employee_code')),
        'name': norm_name(wearer.get('name')),
        'employeeCode': norm_text(wearer.get('staff_code')),
        'department': norm_text(wearer.get('department')),
    }


def classify_wearer_match(sheet_row, wearer) -> str:
    """exact / partial / none。サイズ表が空の項目は見ない。"""
    wearer_fields = _wearer_person_fields(wearer)
    compared = 0
    missing = 0
    for key, left, _is_name in _sheet_person_fields(sheet_row):
        if not left:
            continue
        compared += 1
        right = wearer_fields[key]
        if not right:
            missing += 1
            continue
        if left != right:
            return 'none'
    if compared == 0:
        return 'none'
    if missing:
        return 'partial'
    return 'exact'


def person_fields_match(sheet_row, wearer) -> bool:
    return classify_wearer_match(sheet_row, wearer) == 'exact'


def match_wearers(sheet_row, wearers):
    exact = []
    partial = []
    for wearer in wearers:
        kind = classify_wearer_match(sheet_row, wearer)
        if kind == 'exact':
            exact.append(wearer)
        elif kind == 'partial':
            partial.append(wearer)
    return exact, partial


def _wearer_brief(wearer):
    return {
        'id': wearer['id'],
        'name': wearer.get('name') or '',
        'employeeCode': wearer.get('employee_code') or '',
        'staffCode': wearer.get('staff_code') or '',
        'department': wearer.get('department') or '',
        'siteId': wearer.get('site_id') or '',
        'siteName': wearer.get('site_name') or '',
    }


def person_issue_key(row):
    return '|'.join((
        norm_text(row.get('managementNo')),
        norm_name(row.get('name')),
        norm_text(row.get('employeeCode')),
        norm_text(row.get('department')),
    ))


def resolved_item_key(item):
    customer_product_id = item.get('customerProductId') or item.get('customer_product_id') or ''
    product_id = item.get('productId') or item.get('product_id') or ''
    size = norm_text(item.get('size'))
    return f'{customer_product_id}|{product_id}|{size}'


def item_issue_keys(uniforms):
    keys = []
    for item in uniforms or []:
        if item.get('resolved') is False:
            continue
        keys.append(resolved_item_key(item))
    return keys


def _issued_item_records(items_json):
    raw = size_sheets._parse_json(items_json, [])
    records = []
    if not isinstance(raw, list):
        return records
    for item in raw:
        if isinstance(item, dict):
            records.append({
                'key': resolved_item_key(item),
                'qty': int(item.get('qty') or 1),
            })
        elif item:
            records.append({'key': str(item), 'qty': 1})
    return records


def _attach_duplicate_warnings(rental_path, customer_id, rows_out):
    if not customer_id:
        return
    with rental.connection(rental_path) as rc:
        ensure_issue_table(rc)
        issued_rows = rc.execute(
            'SELECT sheet_id, row_id, wearer_id, items_json FROM size_sheet_barcode_issue_events WHERE customer_id=?',
            (int(customer_id),),
        ).fetchall()
    issued_index = []
    for row in issued_rows:
        issued_index.append({
            'sheetId': row['sheet_id'],
            'rowId': row['row_id'],
            'wearerId': row['wearer_id'],
            'items': {rec['key'] for rec in _issued_item_records(row['items_json'])},
        })
    seen_batch = []
    for row in rows_out:
        if row.get('issued') and not row.get('contentChanged'):
            continue
        wearer_id = row.get('wearerId')
        items = set(item_issue_keys(row.get('uniforms')))
        if not items:
            continue
        hits = []
        if wearer_id:
            hits = [
                item for item in issued_index
                if item['wearerId'] == wearer_id and item['items'] & items
                and item['rowId'] != row.get('rowId')
            ]
        batch_hits = [
            item for item in seen_batch
            if item['items'] & items and (
                (wearer_id and item['wearerId'] == wearer_id)
                or (not wearer_id and not item['wearerId'] and item['personKey'] == person_issue_key(row))
            )
        ]
        if hits or batch_hits:
            row['duplicateWarning'] = '発行済みの可能性'
            if not row.get('skipReason'):
                row['canIssue'] = False
                row['skipReason'] = '発行済みの可能性があるため、確認して選んでください。'
        seen_batch.append({
            'wearerId': wearer_id,
            'personKey': person_issue_key(row),
            'items': items,
        })


def row_fingerprint(row, products):
    payload = {
        'managementNo': row.get('managementNo') or '',
        'name': row.get('name') or '',
        'employeeCode': row.get('employeeCode') or '',
        'department': row.get('department') or '',
        'items': list(row.get('items') or []),
        'qtys': list(row.get('qtys') or []),
        'products': list(products or []),
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def _product_names(data, handle):
    names = set()
    product = next((p for p in data.get('products') or [] if p.get('id') == handle.get('product_id')), None)
    if product:
        for key in ('name', 'code'):
            val = norm_text(product.get(key))
            if val:
                names.add(val)
        color = norm_text(product.get('color'))
        if product.get('name') and color:
            names.add(norm_text(f"{product.get('name')} {color}"))
            names.add(norm_text(f"{product.get('name')}/{color}"))
    display = (data.get('productDisplay') or {}).get(str(handle.get('product_id'))) or {}
    disp = norm_text(display.get('display_name') if isinstance(display, dict) else display)
    if disp:
        names.add(disp)
    fallback_maps = data.get('customerProductDisplayFallback') or data.get('customerProductDisplay') or {}
    if isinstance(fallback_maps, dict):
        fb = fallback_maps.get(str(handle.get('id'))) or fallback_maps.get(handle.get('id'))
        if isinstance(fb, dict):
            fb = fb.get('display_name')
        fb = norm_text(fb)
        if fb:
            names.add(fb)
    embroidery = norm_text(handle.get('embroidery'))
    extra = set()
    if embroidery:
        for name in list(names):
            extra.add(norm_text(f'{name} {embroidery}'))
    names.update(extra)
    return names


def match_product(data, customer_id, product_name, size, product_maps=None):
    product_maps = product_maps or {}
    mapped = product_maps.get(product_name)
    if mapped in (None, ''):
        mapped = product_maps.get(norm_text(product_name))
    handles = [h for h in data.get('handles') or [] if h.get('customer_id') == customer_id]
    chosen = None
    if mapped not in (None, ''):
        try:
            hid = int(mapped)
        except (TypeError, ValueError):
            return None, '商品の選択を確認してください。'
        chosen = next((h for h in handles if h.get('id') == hid), None)
        if not chosen:
            return None, 'この顧客の有効な制服を選択してください。'
    else:
        want = norm_text(product_name)
        hits = [h for h in handles if want and want in _product_names(data, h)]
        if len(hits) == 1:
            chosen = hits[0]
        elif len(hits) > 1:
            return None, '同じ名前の商品が複数あります。'
        else:
            return None, '登録済み商品に結びつきません。'
    product = next((p for p in data.get('products') or [] if p.get('id') == chosen.get('product_id')), None)
    sizes = [norm_text(s) for s in (product.get('sizes') or [])] if product else []
    if norm_text(size) not in sizes:
        return None, '登録済みサイズに結びつきません。'
    return {
        'customer_product_id': chosen['id'],
        'product_id': chosen['product_id'],
        'product_name': product.get('name') if product else product_name,
        'size': norm_text(size),
    }, None


def _sheet_customer_name(sheet):
    name = norm_text(sheet.get('customer'))
    if name:
        return name
    for row in sheet.get('rows') or []:
        name = norm_text(row.get('customer'))
        if name:
            return name
    return ''


def _auto_customer(data, sheet):
    want = _sheet_customer_name(sheet)
    if not want:
        return None
    hits = [c for c in data.get('customers') or [] if names_equal(c.get('name'), want)]
    return hits[0] if len(hits) == 1 else None


def _auto_site(data, customer_id, sheet):
    want = norm_text(sheet.get('site'))
    if not want or not customer_id:
        return None
    hits = [
        s for s in data.get('sites') or []
        if s.get('customer_id') == customer_id and names_equal(s.get('name'), want)
    ]
    return hits[0] if len(hits) == 1 else None


def _site_departments(data, customer_id, site_id):
    return rental.overview_department_names(data, customer_id, site_id)


def resolve_department(data, customer_id, site_id, department):
    raw = norm_text(department)
    if not raw:
        return ''
    for name in _site_departments(data, customer_id, site_id):
        if names_equal(name, raw):
            return name
    return raw


def _persist_missing_row_ids(desk_conn, sheet_id, rows, products):
    raw = desk_conn.execute('SELECT rows_json FROM size_sheets WHERE id=?', (int(sheet_id),)).fetchone()
    if not raw:
        return rows
    stored = size_sheets._parse_json(raw['rows_json'] if isinstance(raw, sqlite3.Row) else raw[0], [])
    needs = False
    if isinstance(stored, list):
        seen = set()
        for item in stored:
            if not isinstance(item, dict):
                continue
            rid = size_sheets._clean(item.get('rowId') or item.get('row_id'), 40)
            if not rid or rid in seen:
                needs = True
                break
            seen.add(rid)
    if needs:
        desk_conn.execute(
            'UPDATE size_sheets SET rows_json=? WHERE id=?',
            (json.dumps(rows, ensure_ascii=False), int(sheet_id)),
        )
    return rows


def _load_sheet(desk_conn, sheet_id, persist_ids=False):
    size_sheets.schema(desk_conn)
    row = desk_conn.execute('SELECT * FROM size_sheets WHERE id=?', (int(sheet_id),)).fetchone()
    if not row:
        return None
    products = size_sheets._normalize_products(size_sheets._parse_json(row['products_json'], []))
    rows = size_sheets._normalize_rows(
        size_sheets._parse_json(row['rows_json'], []),
        len(products),
        assign_ids=False,
    )
    used = set()
    for index, item in enumerate(rows):
        rid = size_sheets._clean(item.get('rowId') or item.get('row_id'), 40)
        if not rid or rid in used:
            rid = f'legacy-{int(sheet_id)}-{index + 1}'
        item['rowId'] = rid
        used.add(rid)
    if persist_ids:
        _persist_missing_row_ids(desk_conn, sheet_id, rows, products)
    site = ''
    try:
        site = row['site'] or ''
    except (KeyError, IndexError):
        site = ''
    return {
        'id': row['id'],
        'title': row['title'] or '',
        'customer': row['customer'] or '',
        'site': site,
        'products': products,
        'rows': rows,
    }


def _issued_map(rental_conn, sheet_id):
    ensure_issue_table(rental_conn)
    out = {}
    events = rental_conn.execute(
        'SELECT * FROM size_sheet_barcode_issue_events WHERE sheet_id=? ORDER BY id',
        (int(sheet_id),),
    ).fetchall()
    source = events or rental_conn.execute(
        'SELECT * FROM size_sheet_barcode_issues WHERE sheet_id=?',
        (int(sheet_id),),
    ).fetchall()
    for row in source:
        keys = row.keys()
        prev = out.get(row['row_id']) or {'barcodes': [], 'items': []}
        barcodes = list(prev.get('barcodes') or [])
        barcodes.extend(size_sheets._parse_json(row['barcodes_json'], []))
        items = list(prev.get('items') or [])
        items.extend(size_sheets._parse_json(row['items_json'] if 'items_json' in keys else '[]', []))
        out[row['row_id']] = {
            'wearerId': row['wearer_id'],
            'barcodes': barcodes,
            'issuedAt': row['issued_at'] or '',
            'fingerprint': row['fingerprint'] if 'fingerprint' in keys else '',
            'personKey': row['person_key'] if 'person_key' in keys else '',
            'items': items,
        }
    return out


def _wearers_for_customer(rental_conn, customer_id):
    rows = rental_conn.execute(
        "SELECT id, name, employee_code, staff_code, department, site_id, status FROM wearers "
        "WHERE customer_id=? AND status='在籍' ORDER BY id",
        (int(customer_id),),
    ).fetchall()
    return [dict(r) for r in rows]


def _active_contracts(rental_conn, customer_id):
    contracts = [
        dict(r) for r in rental_conn.execute(
            'SELECT id, name, service_type FROM contracts WHERE customer_id=? AND active=1 ORDER BY id',
            (int(customer_id),),
        )
    ]
    for contract in contracts:
        contract['customer_product_ids'] = [
            r[0] for r in rental_conn.execute(
                'SELECT customer_product_id FROM contract_lines WHERE contract_id=? ORDER BY id',
                (contract['id'],),
            )
        ]
    return contracts


def _contracts_for_products(contracts, product_ids):
    needed = set(product_ids)
    chosen = []
    covered = set()
    for contract in contracts:
        ids = set(contract.get('customer_product_ids') or [])
        hit = ids & needed
        if hit:
            chosen.append(contract['id'])
            covered.update(hit)
    missing = needed - covered
    return chosen, missing


def _choice_map(raw):
    out = {}
    if isinstance(raw, dict):
        items = raw.items()
    elif isinstance(raw, list):
        items = []
        for item in raw:
            if isinstance(item, dict):
                items.append((item.get('rowId') or item.get('row_id'), item.get('wearerId') or item.get('choice')))
    else:
        items = []
    for key, val in items:
        rid = str(key or '').strip()
        if rid:
            out[rid] = val
    return out


def _product_maps(raw):
    out = {}
    if not isinstance(raw, dict):
        return out
    for key, val in raw.items():
        name = str(key or '')
        if name:
            out[name] = val
    return out


def _allowed_customer_names(catalog):
    return {norm_text(c.get('name')) for c in (catalog.get('customers') or []) if norm_text(c.get('name'))}


def _restricts_customers(user):
    if not user:
        return True
    if _user_field(user, 'role') == 'owner' or _user_field(user, 'manage'):
        return False
    return True


def _sheet_customer_allowed(sheet, catalog, user=None):
    if not _restricts_customers(user):
        return True
    name = _sheet_customer_name(sheet)
    if not name:
        return False
    return name in _allowed_customer_names(catalog)


def _deny_sheet_customer(sheet, catalog, user=None):
    if _sheet_customer_allowed(sheet, catalog, user):
        return None
    return 403, {'error': 'このサイズ表の顧客を扱う権限がありません。'}


def _row_customer_allowed(row, catalog, user):
    if not _restricts_customers(user):
        return True
    name = norm_text(row.get('customer'))
    if not name:
        return True
    return name in _allowed_customer_names(catalog)


def list_sheets(handler, desk_conn, catalog=None):
    blocked = _deny_read(handler.user)
    if blocked:
        return blocked
    size_sheets.schema(desk_conn)
    rows = desk_conn.execute(
        'SELECT id, title, customer, site, products_json, rows_json, updated_at, updated_by '
        'FROM size_sheets ORDER BY updated_at DESC, id DESC'
    ).fetchall()
    result = []
    allowed = _allowed_customer_names(catalog or {})
    for r in rows:
        data_rows = size_sheets._parse_json(r['rows_json'], [])
        if not isinstance(data_rows, list):
            data_rows = []
        filled = sum(1 for item in data_rows if isinstance(item, dict) and size_sheets._is_filled_row(item))
        site = ''
        try:
            site = r['site'] or ''
        except (KeyError, IndexError):
            site = ''
        customer = r['customer'] or ''
        if not customer:
            for item in data_rows:
                if isinstance(item, dict) and item.get('customer'):
                    customer = item.get('customer')
                    break
        if _restricts_customers(handler.user):
            if not norm_text(customer) or norm_text(customer) not in allowed:
                continue
        result.append({
            'id': r['id'],
            'title': r['title'],
            'customer': r['customer'],
            'site': site,
            'rowCount': filled,
            'updatedAt': r['updated_at'],
            'updatedBy': r['updated_by'],
        })
    return 200, {'sheets': result}


def preview(handler, desk_conn, rental_path, catalog, payload):
    blocked = _deny_read(handler.user)
    if blocked:
        return blocked
    payload = payload or {}
    try:
        sheet_id = int(payload.get('sheet_id') or payload.get('sheetId'))
    except (TypeError, ValueError):
        return 400, {'error': 'サイズ表を選んでください。'}
    sheet = _load_sheet(desk_conn, sheet_id, persist_ids=False)
    if not sheet:
        return 404, {'error': 'サイズ表が見つかりません。'}
    denied = _deny_sheet_customer(sheet, catalog, handler.user)
    if denied:
        return denied

    customer_id = payload.get('customer_id') or payload.get('customerId')
    site_id = payload.get('site_id') or payload.get('siteId')
    auto_customer = _auto_customer(catalog, sheet)
    if customer_id in (None, ''):
        customer_id = auto_customer['id'] if auto_customer else None
    else:
        try:
            customer_id = int(customer_id)
        except (TypeError, ValueError):
            return 400, {'error': '顧客を確認してください。'}
        if not any(c.get('id') == customer_id for c in catalog.get('customers') or []):
            return 400, {'error': '顧客を確認してください。'}

    auto_site = _auto_site(catalog, customer_id, sheet) if customer_id else None
    if site_id in (None, ''):
        site_id = auto_site['id'] if auto_site else None
    elif customer_id:
        site_id = str(site_id)
        if not any(str(s.get('id')) == site_id and s.get('customer_id') == customer_id for s in catalog.get('sites') or []):
            return 400, {'error': 'この顧客の拠点を選択してください。'}

    product_maps = _product_maps(payload.get('product_maps') or payload.get('productMaps'))
    person_choices = _choice_map(payload.get('person_choices') or payload.get('personChoices'))

    with rental.connection(rental_path) as rc:
        issued = _issued_map(rc, sheet_id)
        wearers = _wearers_for_customer(rc, customer_id) if customer_id else []
        site_names = {
            str(s.get('id')): s.get('name') or ''
            for s in catalog.get('sites') or []
            if not customer_id or s.get('customer_id') == customer_id
        }
        for wearer in wearers:
            wearer['site_name'] = site_names.get(str(wearer.get('site_id') or ''), '')

    products_needed = []
    seen_products = set()
    rows_out = []
    for row in sheet['rows']:
        if not size_sheets._is_filled_row(row) or size_sheets._row_has_strike(row):
            continue
        if not _row_customer_allowed(row, catalog, handler.user):
            continue
        row_id = row.get('rowId') or ''
        expanded, bad_qty = expand_row_items(sheet['products'], row)
        uniforms = []
        unresolved = list(bad_qty)
        for item in expanded:
            if item['product'] not in seen_products:
                seen_products.add(item['product'])
                products_needed.append(item['product'])
            mapped = None
            err = None
            if customer_id:
                mapped, err = match_product(catalog, customer_id, item['product'], item['size'], product_maps)
            else:
                err = '顧客を選んでください。'
            uniforms.append({
                'product': item['product'],
                'size': item['size'],
                'qty': item['qty'],
                'resolved': bool(mapped),
                'customerProductId': mapped['customer_product_id'] if mapped else None,
                'productId': mapped['product_id'] if mapped else None,
                'matchedName': mapped['product_name'] if mapped else '',
                'reason': err or '',
            })
            if err:
                unresolved.append({'product': item['product'], 'size': item['size'], 'qty': item['qty'], 'reason': err})

        issued_info = issued.get(row_id)
        exact, partial = match_wearers(row, wearers) if customer_id else ([], [])
        matches = exact + [w for w in partial if w['id'] not in {x['id'] for x in exact}]
        choice = person_choices.get(row_id)
        wearer_kind = 'new'
        wearer_id = None
        candidates = []
        needs_person_choice = False
        match_kind = 'none'
        fingerprint = row_fingerprint(row, sheet['products'])
        content_changed = False
        if issued_info:
            wearer_kind = 'issued'
            wearer_id = issued_info.get('wearerId')
            stored_fp = issued_info.get('fingerprint') or ''
            if stored_fp and stored_fp != fingerprint:
                content_changed = True
        if (not issued_info or content_changed) and choice not in (None, ''):
            if str(choice) == 'new':
                wearer_kind = 'new'
                wearer_id = None
            else:
                try:
                    wearer_id = int(choice)
                except (TypeError, ValueError):
                    wearer_id = None
                chosen = next((w for w in matches if w['id'] == wearer_id), None)
                if chosen:
                    wearer_kind = 'existing'
                    match_kind = classify_wearer_match(row, chosen)
                else:
                    wearer_kind = 'choice'
                    needs_person_choice = True
        elif not issued_info or content_changed:
            if len(exact) == 1 and not partial:
                wearer_kind = 'existing'
                wearer_id = exact[0]['id']
                match_kind = 'exact'
            elif exact or partial:
                wearer_kind = 'choice'
                needs_person_choice = True
                match_kind = 'partial' if partial else 'choice'
                candidates = [_wearer_brief(w) for w in matches]
            else:
                wearer_kind = 'new'
                wearer_id = None

        department = resolve_department(catalog, customer_id, site_id, row.get('department')) if customer_id else (row.get('department') or '')
        barcode_count = sum(u['qty'] for u in uniforms)
        reissue_barcode_count = barcode_count
        if issued_info and content_changed:
            prev_wearer_id = issued_info.get('wearerId')
            same_person = wearer_id and prev_wearer_id and int(wearer_id) == int(prev_wearer_id)
            if same_person or (not wearer_id and not prev_wearer_id):
                reissue_barcode_count = _remaining_issue_count(uniforms, issued_info.get('items'))
        skip_reason = ''
        if not (row.get('name') or '').strip():
            skip_reason = '氏名がありません。'
        elif unresolved:
            skip_reason = unresolved[0].get('reason') or '商品またはサイズが未解決です。'
        elif needs_person_choice:
            skip_reason = '着用者を選んでください。'
        elif barcode_count <= 0:
            skip_reason = '発行する制服がありません。'
        elif not customer_id or not site_id:
            skip_reason = '顧客と拠点を選んでください。'
        can_issue_row = (not skip_reason) and ((not issued_info) or content_changed)
        status = '未発行'
        if issued_info and content_changed:
            status = '発行済みの後で内容が変わった'
        elif issued_info:
            status = '発行済み'
        rows_out.append({
            'rowId': row_id,
            'department': department,
            'departmentRaw': row.get('department') or '',
            'managementNo': row.get('managementNo') or '',
            'name': row.get('name') or '',
            'employeeCode': row.get('employeeCode') or '',
            'wearerKind': wearer_kind,
            'wearerId': wearer_id,
            'candidates': candidates,
            'needsPersonChoice': needs_person_choice,
            'matchKind': match_kind,
            'uniforms': uniforms,
            'barcodeCount': barcode_count,
            'reissueBarcodeCount': reissue_barcode_count,
            'unresolved': unresolved,
            'issued': bool(issued_info) and not content_changed,
            'contentChanged': content_changed,
            'duplicateWarning': '',
            'fingerprint': fingerprint,
            'skipReason': skip_reason,
            'status': status,
            'canIssue': can_issue_row,
        })

    product_choices = []
    for handle in catalog.get('handles') or []:
        if customer_id and handle.get('customer_id') != customer_id:
            continue
        product = next((p for p in catalog.get('products') or [] if p.get('id') == handle.get('product_id')), None)
        product_choices.append({
            'id': handle['id'],
            'name': (product or {}).get('name') or '',
            'code': (product or {}).get('code') or '',
            'sizes': list((product or {}).get('sizes') or []),
            'embroidery': handle.get('embroidery') or '',
        })

    unresolved_products = []
    for name in products_needed:
        mapped_id = product_maps.get(name)
        auto_ok = False
        if customer_id:
            sample_size = ''
            for row in rows_out:
                for uni in row['uniforms']:
                    if uni['product'] == name:
                        sample_size = uni['size']
                        break
                if sample_size:
                    break
            mapped, err = match_product(catalog, customer_id, name, sample_size or 'F', product_maps)
            auto_ok = bool(mapped) or (mapped_id not in (None, ''))
            if not auto_ok:
                # サイズ不一致でも商品自体が結びついていれば商品選択は不要
                handles = [h for h in catalog.get('handles') or [] if h.get('customer_id') == customer_id]
                want = norm_text(name)
                hits = [h for h in handles if want and want in _product_names(catalog, h)]
                auto_ok = len(hits) == 1 or mapped_id not in (None, '')
        unresolved_products.append({
            'product': name,
            'resolved': bool(auto_ok),
            'customerProductId': int(mapped_id) if str(mapped_id or '').isdigit() else None,
        })

    _attach_duplicate_warnings(rental_path, customer_id, rows_out)
    return 200, {
        'sheet': {
            'id': sheet['id'],
            'title': sheet['title'],
            'customer': sheet['customer'] or _sheet_customer_name(sheet),
            'site': sheet['site'],
            'products': sheet['products'],
        },
        'customerId': customer_id,
        'siteId': site_id,
        'autoCustomerId': auto_customer['id'] if auto_customer else None,
        'autoSiteId': auto_site['id'] if auto_site else None,
        'customers': [{'id': c['id'], 'name': c.get('name') or ''} for c in catalog.get('customers') or []],
        'sites': [
            {'id': s['id'], 'name': s.get('name') or '', 'customerId': s.get('customer_id')}
            for s in catalog.get('sites') or []
            if not customer_id or s.get('customer_id') == customer_id
        ],
        'products': unresolved_products,
        'productChoices': product_choices,
        'rows': rows_out,
        'canWrite': rental.can_write(handler.user),
        'ready': bool(customer_id and site_id),
    }


def _claim_row(rental_conn, sheet_id, row_id, actor, reissue=False):
    existing = rental_conn.execute(
        'SELECT row_id FROM size_sheet_barcode_issues WHERE sheet_id=? AND row_id=?',
        (int(sheet_id), row_id),
    ).fetchone()
    if existing and not reissue:
        raise ValueError('この行はすでに発行済みです。')
    if existing:
        return
    try:
        rental_conn.execute(
            'INSERT INTO size_sheet_barcode_issues(sheet_id, row_id, wearer_id, barcodes_json, issued_at, issued_by) '
            'VALUES(?,?,?,?,?,?)',
            (int(sheet_id), row_id, None, '[]', '', actor or ''),
        )
    except sqlite3.IntegrityError as exc:
        raise ValueError('この行はすでに発行済みです。') from exc


def _issued_qty_by_key(rental_conn, sheet_id, row_id):
    qty = {}
    for row in rental_conn.execute(
        'SELECT items_json FROM size_sheet_barcode_issue_events WHERE sheet_id=? AND row_id=?',
        (int(sheet_id), row_id),
    ):
        for rec in _issued_item_records(row['items_json']):
            qty[rec['key']] = qty.get(rec['key'], 0) + rec['qty']
    return qty


def _remaining_issue_count(uniforms, issued_items):
    already = {}
    for rec in _issued_item_records(json.dumps(issued_items or [], ensure_ascii=False)):
        already[rec['key']] = already.get(rec['key'], 0) + rec['qty']
    remain = 0
    for item in uniforms or []:
        if item.get('resolved') is False:
            continue
        key = resolved_item_key(item)
        qty = int(item.get('qty') or 0)
        remain += max(0, qty - int(already.get(key, 0)))
    return remain


def _wearer_has_issued_items(rental_conn, customer_id, wearer_id, items, sheet_id, row_id):
    if not wearer_id:
        return False
    keys = {resolved_item_key(mapped) for mapped, _qty in items}
    if not keys:
        return False
    for row in rental_conn.execute(
        'SELECT sheet_id, row_id, items_json FROM size_sheet_barcode_issue_events '
        'WHERE customer_id=? AND wearer_id=?',
        (int(customer_id), int(wearer_id)),
    ):
        if int(row['sheet_id']) == int(sheet_id) and row['row_id'] == row_id:
            continue
        issued = {rec['key'] for rec in _issued_item_records(row['items_json'])}
        if issued & keys:
            return True
    return False


def _issue_one_row(rental_path, rental_conn, catalog, user, *, customer_id, site_id, sheet_id, row, product_maps, person_choice, reissue=False, allow_duplicate=False):
    if not (row.get('name') or '').strip():
        raise ValueError('氏名がない行は発行できません。')
    expanded, bad_qty = expand_row_items(row['_products'], row)
    if bad_qty:
        raise ValueError('サイズまたは枚数を確認してください。')
    resolved_items = []
    for item in expanded:
        mapped, err = match_product(catalog, customer_id, item['product'], item['size'], product_maps)
        if err:
            raise ValueError(f"{item['product']}：{err}")
        resolved_items.append((mapped, item['qty']))
    if not resolved_items:
        raise ValueError('発行する制服がありません。')

    wearers = _wearers_for_customer(rental_conn, customer_id)
    exact, partial = match_wearers(row, wearers)
    matches = exact + [w for w in partial if w['id'] not in {x['id'] for x in exact}]
    wearer_id = None
    if person_choice not in (None, ''):
        if str(person_choice) != 'new':
            wearer_id = int(person_choice)
            if not any(w['id'] == wearer_id for w in matches):
                raise ValueError('着用者の選択を確認してください。')
    elif len(exact) == 1 and not partial:
        wearer_id = exact[0]['id']
    elif exact or partial:
        raise ValueError('着用者を選んでください。')
    prev_wearer_id = None
    if reissue:
        prev = rental_conn.execute(
            'SELECT wearer_id FROM size_sheet_barcode_issues WHERE sheet_id=? AND row_id=?',
            (int(sheet_id), row.get('rowId')),
        ).fetchone()
        if prev and prev['wearer_id']:
            prev_wearer_id = prev['wearer_id']
            if wearer_id is None and str(person_choice) != 'new':
                prev_wearer = next((w for w in wearers if w['id'] == prev['wearer_id']), None)
                if prev_wearer and classify_wearer_match(row, prev_wearer) != 'none':
                    wearer_id = prev['wearer_id']
        same_person = wearer_id is not None and prev_wearer_id is not None and int(wearer_id) == int(prev_wearer_id)
        if same_person or (wearer_id is None and prev_wearer_id is None):
            already = _issued_qty_by_key(rental_conn, sheet_id, row.get('rowId'))
            delta = []
            for mapped, qty in resolved_items:
                remain = int(qty) - int(already.get(resolved_item_key(mapped), 0))
                if remain > 0:
                    delta.append((mapped, remain))
            resolved_items = delta
            if not resolved_items:
                raise ValueError('追加・変更された品目がありません。')

    actor = ''
    try:
        actor = user['name'] or user['login'] or ''
    except Exception:
        actor = ''
    _claim_row(rental_conn, sheet_id, row.get('rowId'), actor, reissue=reissue)

    if wearer_id is None:
        contracts = _active_contracts(rental_conn, customer_id)
        product_ids = [mapped['customer_product_id'] for mapped, _qty in resolved_items]
        contract_ids, missing = _contracts_for_products(contracts, product_ids)
        if missing:
            raise ValueError('発行する商品を含む利用契約がありません。')
        department = resolve_department(catalog, customer_id, site_id, row.get('department'))
        created = rental.save(
            rental_path,
            catalog,
            user,
            dict(
                entity='wearer',
                customer_id=customer_id,
                name=row.get('name') or '',
                employee_code=row.get('managementNo') or '',
                staff_code=row.get('employeeCode') or '',
                site_id=site_id,
                department=department,
                status='在籍',
                contract_ids=contract_ids,
                kana='',
                notes='',
                size_notes='',
                barcode_color='',
                name_color='',
                name_label=row.get('name') or '',
                service_start_date='',
                left_date='',
            ),
            conn=rental_conn,
            own_tx=False,
        )
        wearer_id = created['id']

    if not allow_duplicate and _wearer_has_issued_items(
        rental_conn, customer_id, wearer_id, resolved_items, sheet_id, row.get('rowId')
    ):
        raise ValueError('発行済みの可能性があるため、確認して選んでください。')

    issued_date = date.today().isoformat()
    barcodes = []
    units = []
    for mapped, qty in resolved_items:
        for _ in range(qty):
            result = rental.save(
                rental_path,
                catalog,
                user,
                dict(
                    entity='loan',
                    action='issue_new',
                    customer_id=customer_id,
                    wearer_id=wearer_id,
                    customer_product_id=mapped['customer_product_id'],
                    size=mapped['size'],
                    issued_date=issued_date,
                    notes='',
                ),
                conn=rental_conn,
                own_tx=False,
            )
            barcodes.append(result.get('barcode'))
            units.append({'unitId': result.get('unit_id'), 'barcode': result.get('barcode')})

    now = datetime.now().isoformat(timespec='seconds')
    issued_items = [
        {
            'customer_product_id': mapped['customer_product_id'],
            'product_id': mapped['product_id'],
            'size': mapped['size'],
            'qty': qty,
        }
        for mapped, qty in resolved_items
    ]
    rental_conn.execute(
        'INSERT INTO size_sheet_barcode_issue_events('
        'sheet_id, row_id, wearer_id, customer_id, barcodes_json, items_json, fingerprint, issued_at, issued_by'
        ') VALUES(?,?,?,?,?,?,?,?,?)',
        (
            int(sheet_id),
            row.get('rowId'),
            wearer_id,
            int(customer_id),
            json.dumps(barcodes, ensure_ascii=False),
            json.dumps(issued_items, ensure_ascii=False),
            row_fingerprint(row, row.get('_products') or []),
            now,
            actor,
        ),
    )
    rental_conn.execute(
        'UPDATE size_sheet_barcode_issues SET wearer_id=?, barcodes_json=?, issued_at=?, issued_by=?, '
        'customer_id=?, fingerprint=?, person_key=?, items_json=? '
        'WHERE sheet_id=? AND row_id=?',
        (
            wearer_id,
            json.dumps(barcodes, ensure_ascii=False),
            now,
            actor,
            int(customer_id),
            row_fingerprint(row, row.get('_products') or []),
            person_issue_key(row),
            json.dumps(issued_items, ensure_ascii=False),
            int(sheet_id),
            row.get('rowId'),
        ),
    )
    return {
        'rowId': row.get('rowId'),
        'wearerId': wearer_id,
        'barcodes': barcodes,
        'units': units,
        'barcodeCount': len(barcodes),
        'name': row.get('name') or '',
    }


def issue_next(handler, desk_conn, rental_path, catalog, payload):
    blocked = _deny_issue(handler.user)
    if blocked:
        return blocked
    payload = payload or {}
    code, preview_body = preview(handler, desk_conn, rental_path, catalog, payload)
    if code != 200:
        return code, preview_body
    if not preview_body.get('customerId') or not preview_body.get('siteId'):
        return 400, {'error': '顧客と拠点を選んでください。'}
    confirmed = payload.get('row_ids') or payload.get('rowIds') or []
    if not isinstance(confirmed, list) or not confirmed:
        return 400, {'error': '確認した行を送ってください。'}
    fingerprints = payload.get('fingerprints') or {}
    if not isinstance(fingerprints, dict):
        fingerprints = {}
    reissue_ids = set(str(x) for x in (payload.get('reissue_row_ids') or payload.get('reissueRowIds') or []))
    dup_ok = set(str(x) for x in (payload.get('duplicate_ok_row_ids') or payload.get('duplicateOkRowIds') or []))

    sheet = _load_sheet(desk_conn, preview_body['sheet']['id'], persist_ids=True)
    denied = _deny_sheet_customer(sheet, catalog, handler.user)
    if denied:
        return denied
    product_maps = _product_maps(payload.get('product_maps') or payload.get('productMaps'))
    person_choices = _choice_map(payload.get('person_choices') or payload.get('personChoices'))
    preview_by_id = {r.get('rowId'): r for r in preview_body['rows']}
    row_by_id = {r.get('rowId'): r for r in sheet['rows']}
    planned = []
    skipped = []
    for raw_id in confirmed:
        row_id = str(raw_id or '')
        target = preview_by_id.get(row_id)
        src = dict(row_by_id.get(row_id) or {})
        if not target or not src:
            return 409, {'error': 'サイズ表の行が変わっています。もう一度確認してください。'}
        if not _row_customer_allowed(src, catalog, handler.user):
            return 403, {'error': 'このサイズ表の顧客を扱う権限がありません。'}
        current_fp = row_fingerprint(src, sheet['products'])
        sent_fp = fingerprints.get(row_id) or fingerprints.get(str(row_id))
        if sent_fp and sent_fp != current_fp:
            return 409, {'error': 'サイズ表の行が変わっています。もう一度確認してください。'}
        if target.get('fingerprint') and target.get('fingerprint') != current_fp:
            return 409, {'error': 'サイズ表の行が変わっています。もう一度確認してください。'}
        if target.get('duplicateWarning') and row_id not in dup_ok:
            skipped.append({'rowId': row_id, 'name': target.get('name') or '', 'reason': target.get('duplicateWarning')})
            continue
        if target.get('contentChanged') and row_id not in reissue_ids:
            skipped.append({'rowId': row_id, 'name': target.get('name') or '', 'reason': '発行済みの後で内容が変わったため、再発行を選んでください。'})
            continue
        if target.get('issued') and not target.get('contentChanged'):
            skipped.append({'rowId': row_id, 'name': target.get('name') or '', 'reason': 'すでに発行済みです。'})
            continue
        if not target.get('canIssue') and not (
            (target.get('duplicateWarning') and row_id in dup_ok)
            or (target.get('contentChanged') and row_id in reissue_ids)
        ):
            skipped.append({
                'rowId': row_id,
                'name': target.get('name') or '',
                'reason': target.get('skipReason') or 'この行はまだ発行できません。',
            })
            continue
        src['_products'] = sheet['products']
        planned.append((row_id, target, src))
    succeeded = []
    printed_units = []
    with rental.connection(rental_path) as rc:
        ensure_issue_table(rc)
        for row_id, target, src in planned:
            rc.execute('BEGIN IMMEDIATE')
            try:
                result = _issue_one_row(
                    rental_path,
                    rc,
                    catalog,
                    handler.user,
                    customer_id=preview_body['customerId'],
                    site_id=preview_body['siteId'],
                    sheet_id=sheet['id'],
                    row=src,
                    product_maps=product_maps,
                    person_choice=person_choices.get(row_id),
                    reissue=bool(target.get('contentChanged') and row_id in reissue_ids),
                    allow_duplicate=row_id in dup_ok,
                )
                rc.commit()
                for unit in result.get('units') or []:
                    if unit.get('barcode'):
                        try:
                            rental._seed_issued_factory_flag(rental_path, unit['barcode'])
                        except Exception:
                            pass
                succeeded.append(result)
                printed_units.extend(result.get('units') or [])
            except Exception as exc:
                rc.rollback()
                skipped.append({
                    'rowId': row_id,
                    'name': target.get('name') or src.get('name') or '',
                    'reason': str(exc) or '発行できませんでした。',
                })

    return 200, {
        'ok': not skipped,
        'requested': len(confirmed),
        'issuedPeople': len(succeeded),
        'issuedBarcodes': sum(item['barcodeCount'] for item in succeeded),
        'succeeded': succeeded,
        'skipped': skipped,
        'failed': skipped[0] if skipped else None,
        'units': printed_units,
        'stoppedAt': skipped[0] if skipped else None,
    }
