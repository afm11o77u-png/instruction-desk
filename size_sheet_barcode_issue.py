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


def can_issue(user):
    return bool(user and rental.can_write(user))


def can_read_sheets(user):
    if not user or user.get('must_change'):
        return False
    if can_issue(user):
        return True
    return user.get('role') in ('owner', 'floor2', 'floor3')


def _deny_issue(user):
    if not user or user.get('must_change'):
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


def person_fields_match(sheet_row, wearer) -> bool:
    pairs = (
        (norm_text(sheet_row.get('managementNo')), norm_text(wearer.get('employee_code')), False),
        (norm_name(sheet_row.get('name')), norm_name(wearer.get('name')), True),
        (norm_text(sheet_row.get('employeeCode')), norm_text(wearer.get('staff_code')), False),
        (norm_text(sheet_row.get('department')), norm_text(wearer.get('department')), False),
    )
    compared = 0
    for left, right, _is_name in pairs:
        if not left or not right:
            continue
        compared += 1
        if left != right:
            return False
    return compared > 0


def match_wearers(sheet_row, wearers):
    return [w for w in wearers if person_fields_match(sheet_row, w)]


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


def _load_sheet(desk_conn, sheet_id):
    size_sheets.schema(desk_conn)
    row = desk_conn.execute('SELECT * FROM size_sheets WHERE id=?', (int(sheet_id),)).fetchone()
    if not row:
        return None
    products = size_sheets._normalize_products(size_sheets._parse_json(row['products_json'], []))
    rows = size_sheets._normalize_rows(size_sheets._parse_json(row['rows_json'], []), len(products))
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
    for row in rental_conn.execute(
        'SELECT row_id, wearer_id, barcodes_json, issued_at FROM size_sheet_barcode_issues WHERE sheet_id=?',
        (int(sheet_id),),
    ):
        out[row['row_id']] = {
            'wearerId': row['wearer_id'],
            'barcodes': size_sheets._parse_json(row['barcodes_json'], []),
            'issuedAt': row['issued_at'] or '',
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


def list_sheets(handler, desk_conn):
    blocked = _deny_read(handler.user)
    if blocked:
        return blocked
    size_sheets.schema(desk_conn)
    rows = desk_conn.execute(
        'SELECT id, title, customer, site, products_json, rows_json, updated_at, updated_by '
        'FROM size_sheets ORDER BY updated_at DESC, id DESC'
    ).fetchall()
    result = []
    for r in rows:
        data_rows = size_sheets._parse_json(r['rows_json'], [])
        filled = sum(1 for item in data_rows if isinstance(item, dict) and size_sheets._is_filled_row(item))
        site = ''
        try:
            site = r['site'] or ''
        except (KeyError, IndexError):
            site = ''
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
    sheet = _load_sheet(desk_conn, sheet_id)
    if not sheet:
        return 404, {'error': 'サイズ表が見つかりません。'}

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

    products_needed = []
    seen_products = set()
    rows_out = []
    for row in sheet['rows']:
        if not size_sheets._is_filled_row(row) or size_sheets._row_has_strike(row):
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
                'matchedName': mapped['product_name'] if mapped else '',
                'reason': err or '',
            })
            if err:
                unresolved.append({'product': item['product'], 'size': item['size'], 'qty': item['qty'], 'reason': err})

        issued_info = issued.get(row_id)
        matches = match_wearers(row, wearers) if customer_id else []
        choice = person_choices.get(row_id)
        wearer_kind = 'new'
        wearer_id = None
        candidates = []
        needs_person_choice = False
        if issued_info:
            wearer_kind = 'issued'
            wearer_id = issued_info.get('wearerId')
        elif choice not in (None, ''):
            if str(choice) == 'new':
                wearer_kind = 'new'
            else:
                try:
                    wearer_id = int(choice)
                except (TypeError, ValueError):
                    wearer_id = None
                if wearer_id and any(w['id'] == wearer_id for w in wearers):
                    wearer_kind = 'existing'
                else:
                    wearer_kind = 'choice'
                    needs_person_choice = True
        elif len(matches) == 1:
            wearer_kind = 'existing'
            wearer_id = matches[0]['id']
        elif len(matches) > 1:
            wearer_kind = 'choice'
            needs_person_choice = True
            candidates = [
                {
                    'id': w['id'],
                    'name': w.get('name') or '',
                    'employeeCode': w.get('employee_code') or '',
                    'staffCode': w.get('staff_code') or '',
                    'department': w.get('department') or '',
                }
                for w in matches
            ]
        else:
            wearer_kind = 'new'

        department = resolve_department(catalog, customer_id, site_id, row.get('department')) if customer_id else (row.get('department') or '')
        barcode_count = sum(u['qty'] for u in uniforms)
        can_issue_row = bool(
            customer_id and site_id and not issued_info and not unresolved and not needs_person_choice
            and (row.get('name') or '').strip() and barcode_count > 0
        )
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
            'uniforms': uniforms,
            'barcodeCount': barcode_count,
            'unresolved': unresolved,
            'issued': bool(issued_info),
            'status': '発行済み' if issued_info else '未発行',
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


def _claim_row(rental_conn, sheet_id, row_id, actor):
    try:
        rental_conn.execute(
            'INSERT INTO size_sheet_barcode_issues(sheet_id, row_id, wearer_id, barcodes_json, issued_at, issued_by) '
            'VALUES(?,?,?,?,?,?)',
            (int(sheet_id), row_id, None, '[]', '', actor or ''),
        )
    except sqlite3.IntegrityError as exc:
        raise ValueError('この行はすでに発行済みです。') from exc


def _issue_one_row(rental_path, rental_conn, catalog, user, *, customer_id, site_id, sheet_id, row, product_maps, person_choice):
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
    matches = match_wearers(row, wearers)
    wearer_id = None
    if person_choice not in (None, ''):
        if str(person_choice) != 'new':
            wearer_id = int(person_choice)
            if not any(w['id'] == wearer_id for w in matches):
                raise ValueError('着用者の選択を確認してください。')
    elif len(matches) == 1:
        wearer_id = matches[0]['id']
    elif len(matches) > 1:
        raise ValueError('同じ人の候補が複数あります。着用者を選んでください。')

    actor = ''
    try:
        actor = user['name'] or user['login'] or ''
    except Exception:
        actor = ''
    _claim_row(rental_conn, sheet_id, row.get('rowId'), actor)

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
    rental_conn.execute(
        'UPDATE size_sheet_barcode_issues SET wearer_id=?, barcodes_json=?, issued_at=?, issued_by=? '
        'WHERE sheet_id=? AND row_id=?',
        (wearer_id, json.dumps(barcodes, ensure_ascii=False), now, actor, int(sheet_id), row.get('rowId')),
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
    try:
        count = int(payload.get('count') or payload.get('n') or 0)
    except (TypeError, ValueError):
        return 400, {'error': '発行する人数を確認してください。'}
    if count < 1 or count > 200:
        return 400, {'error': '発行する人数を確認してください。'}

    sheet = _load_sheet(desk_conn, preview_body['sheet']['id'])
    product_maps = _product_maps(payload.get('product_maps') or payload.get('productMaps'))
    person_choices = _choice_map(payload.get('person_choices') or payload.get('personChoices'))
    pending = [r for r in preview_body['rows'] if not r['issued']]
    targets = pending[:count]
    if not targets:
        return 400, {'error': '発行できる未発行の行がありません。'}

    row_by_id = {r.get('rowId'): r for r in sheet['rows']}
    succeeded = []
    failed = None
    printed_units = []
    with rental.connection(rental_path) as rc:
        ensure_issue_table(rc)
        for target in targets:
            if not target.get('canIssue'):
                failed = {
                    'rowId': target.get('rowId'),
                    'name': target.get('name') or '',
                    'error': 'この行はまだ発行できません。',
                }
                break
            src = dict(row_by_id.get(target['rowId']) or {})
            src['_products'] = sheet['products']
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
                    person_choice=person_choices.get(target['rowId']),
                )
                rc.commit()
                for unit in result.get('units') or []:
                    if unit.get('barcode'):
                        rental._seed_issued_factory_flag(rental_path, unit['barcode'])
                succeeded.append(result)
                printed_units.extend(result.get('units') or [])
            except Exception as exc:
                rc.rollback()
                failed = {
                    'rowId': target.get('rowId'),
                    'name': target.get('name') or src.get('name') or '',
                    'error': str(exc) or '発行できませんでした。',
                }
                break

    return 200, {
        'ok': failed is None,
        'requested': count,
        'issuedPeople': len(succeeded),
        'issuedBarcodes': sum(item['barcodeCount'] for item in succeeded),
        'succeeded': succeeded,
        'failed': failed,
        'units': printed_units,
        'stoppedAt': failed,
    }
