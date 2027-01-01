"""出荷情報一覧：顧客・契約管理①の組織・集配曜日・社内担当を表示する。

shipment_list / shipment_contract の保存データは消さない。
①に無い列（集配号車・集配時間など）は、顧客名が一致する既存の出荷情報を参照専用で載せる。
"""
import json
import re
import sqlite3
import unicodedata
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import shipping
import web_request_organizations as organizations
import web_requests

PAGE = 40
WEEKDAY_JA = '月火水木金土日'
NOT_FOUND = '見つかりません'
ORG_COLUMNS = [
    ('顧客名', 'customer'),
    ('集配曜日', 'weekday'),
    ('集配時間', 'timeBand'),
    ('集配号車', 'car'),
    ('管理担当', 'manager'),
    ('営業担当', 'sales'),
]


def _require_view(user):
    return shipping._require_view(user)


def _norm(value):
    text = unicodedata.normalize('NFKC', str(value or '')).strip().lower()
    return re.sub(r'[\s\u3000]+', '', text)


def _staff_names(c):
    try:
        rows = c.execute('SELECT id, name FROM users').fetchall()
    except sqlite3.Error:
        return {}
    return {r['id']: r['name'] for r in rows}


def _user_flag(user, key):
    from auth import _flag
    return _flag(user, key)


def _can_see_legacy_shipments(user):
    from auth import has_owner_power
    return bool(user) and has_owner_power(user)


def _allowed_customer_ids(c, user, org):
    ids = {n['customer_id'] for n in org['nodes'] if n.get('customer_id') is not None}
    if not user:
        return set()
    if user['role'] == 'owner' or _user_flag(user, 'manage') or user['role'] in ('floor', 'floor2', 'floor3'):
        return ids
    assigned = organizations.staff_ids(org, user['id'])
    allowed = set()
    for cid in ids:
        if cid in assigned:
            allowed.add(cid)
            continue
        try:
            if web_requests.permitted(web_requests.read_config(c, cid), user):
                allowed.add(cid)
        except Exception:
            pass
    return allowed


def _company_of(org, node):
    byid = {n['id']: n for n in org['nodes']}
    cur = node
    while cur and cur.get('kind') != 'company':
        cur = byid.get(cur.get('parent_id'))
    return cur


def _staff_label(org, node, names):
    from web_request_site_details import covering_staff_ids
    ids = covering_staff_ids(org, node)
    return '、'.join(names[i] for i in ids if i in names)


def _weekday_text(node):
    method = (node.get('delivery_method') or '').strip()
    days = [d for d in organizations.COLLECTION_DAYS if d in (node.get('collection_days') or [])]
    if days:
        return '・'.join(days)
    if method and method != '自社集配':
        return method
    return ''


def _legacy_index(c, include_legacy_shipments=False):
    """既存の出荷情報一覧の保存値。顧客名で参照するだけで書き換えない。
    旧 shipments は主管理者・管理権限の人だけが参照する。
    """
    shipping.schema(c)
    found = {}
    tables = ['shipment_list', 'shipment_contract']
    if include_legacy_shipments:
        tables.append('shipments')
    for table in tables:
        try:
            rows = c.execute(f'SELECT * FROM {table}').fetchall()
        except sqlite3.Error:
            continue
        for row in rows:
            key = _norm(row['customer'])
            if not key:
                continue
            slot = found.setdefault(key, {})
            for src, dest in (
                ('time_band', 'timeBand'),
                ('car', 'car'),
                ('sales', 'sales'),
                ('method', 'method'),
                ('pack', 'pack'),
                ('mark_pack', 'markPack'),
                ('contract_start', 'contractStart'),
                ('contract_end', 'contractEnd'),
            ):
                if dest not in slot and row[src]:
                    slot[dest] = row[src]
            if 'customer_code' in row.keys() and row['customer_code'] and 'customer_code' not in slot:
                slot['customer_code'] = row['customer_code']
    return found


def _customer_codes(stock_path):
    codes = {}
    if not stock_path:
        return codes
    path = Path(stock_path)
    if not path.is_file():
        return codes
    try:
        with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as s:
            s.row_factory = sqlite3.Row
            cols = {r[1] for r in s.execute('PRAGMA table_info(customers)')}
            if 'customer_code' not in cols:
                return codes
            for row in s.execute('SELECT id, customer_code FROM customers'):
                if row['customer_code']:
                    codes[row['id']] = str(row['customer_code']).strip()
    except sqlite3.Error:
        return codes
    return codes


def _primary_sales(c, cid, names):
    try:
        cfg = web_requests.read_config(c, cid)['draft']
    except Exception:
        return ''
    uid = cfg.get('primary_user_id')
    return names.get(uid, '') if uid else ''


def _row_name(company, node):
    company_name = (company or {}).get('name') or ''
    if node['kind'] == 'company':
        return company_name or node.get('name') or ''
    site = node.get('official_name') or node.get('name') or ''
    if company_name and site and company_name not in site:
        return f'{company_name} {site}'
    return site or company_name


def list_rows(c, user, stock_path=None):
    org = organizations.read(c)
    allowed = _allowed_customer_ids(c, user, org)
    names = _staff_names(c)
    legacy = _legacy_index(c, include_legacy_shipments=_can_see_legacy_shipments(user))
    codes = _customer_codes(stock_path)
    rows = []
    companies = [n for n in org['nodes'] if n['kind'] == 'company' and n.get('customer_id') in allowed]
    companies.sort(key=lambda n: (n.get('name') or '', n['id']))
    for company in companies:
        cid = company['customer_id']
        sites = [n for n in org['nodes'] if n['kind'] == 'site' and n.get('customer_id') == cid]
        sites.sort(key=lambda n: (n.get('name') or '', n['id']))
        targets = []
        if organizations.personnel_enabled(org, company) or not sites:
            targets.append(company)
        targets.extend(sites)
        sales = _primary_sales(c, cid, names)
        code = codes.get(cid, '')
        for node in targets:
            customer = _row_name(company, node)
            extra = legacy.get(_norm(customer)) or legacy.get(_norm(node.get('name'))) or legacy.get(_norm(company.get('name'))) or {}
            rows.append({
                'id': node['id'],
                'customerId': cid,
                'nodeId': node['id'],
                'kind': node['kind'],
                'customer': customer,
                'company': company.get('name') or '',
                'site': '' if node['kind'] == 'company' else (node.get('name') or ''),
                'weekday': _weekday_text(node),
                'collectionDays': list(node.get('collection_days') or []),
                'deliveryMethod': node.get('delivery_method') or '',
                'timeBand': extra.get('timeBand') or '',
                'car': extra.get('car') or '',
                'manager': _staff_label(org, node, names),
                'sales': sales or extra.get('sales') or '',
                'method': extra.get('method') or '',
                'pack': extra.get('pack') or '',
                'markPack': extra.get('markPack') or '',
                'mark_pack': extra.get('markPack') or '',
                'contractStart': extra.get('contractStart') or '',
                'contractEnd': extra.get('contractEnd') or '',
                'contract_start': extra.get('contractStart') or '',
                'contract_end': extra.get('contractEnd') or '',
                'time_band': extra.get('timeBand') or '',
                'officeCode': node.get('office_code') or '',
                'customerCode': code,
                'legacyCustomerCode': extra.get('customer_code') or '',
                'number': '',
                'version': org['version'],
            })
    rows.sort(key=lambda r: (r['customer'], r['id']))
    return rows


def search(handler, c, stock_path=None):
    blocked = _require_view(handler.user)
    if blocked:
        return blocked
    q = parse_qs(urlparse(handler.path).query)
    customer = (q.get('customer') or [''])[0].strip()
    try:
        offset = max(0, int((q.get('offset') or ['0'])[0]))
    except ValueError:
        offset = 0
    rows = list_rows(c, handler.user, stock_path)
    if customer:
        rows = [r for r in rows if customer in r['customer'] or customer in r['company'] or customer in r['site']]
    total = len(rows)
    items = rows[offset:offset + PAGE]
    return 200, {'total': total, 'offset': offset, 'limit': PAGE, 'items': items, 'source': 'organization'}


def options(handler, c, stock_path=None):
    blocked = _require_view(handler.user)
    if blocked:
        return blocked
    rows = list_rows(c, handler.user, stock_path)
    names = []
    seen = set()
    for row in rows:
        if row['customer'] and row['customer'] not in seen:
            seen.add(row['customer'])
            names.append(row['customer'])
    return 200, {'customers': names, 'source': 'organization'}


def export_book(handler, c, stock_path=None):
    blocked = _require_view(handler.user)
    if blocked:
        return blocked
    rows = list_rows(c, handler.user, stock_path)
    fake = []
    for i, row in enumerate(rows, 1):
        fake.append({
            'source_id': i,
            'id': i,
            'customer': row['customer'],
            'method': row['method'],
            'pack': row['pack'],
            'mark_pack': row['markPack'],
            'weekday': row['weekday'],
            'time_band': row['timeBand'],
            'car': row['car'],
            'manager': row['manager'],
            'sales': row['sales'],
            'contract_start': row['contractStart'],
            'contract_end': row['contractEnd'],
        })
    cols = [('登録番号', 'number')] + ORG_COLUMNS
    return 200, shipping._workbook(fake, cols), shipping.XLSX


def _today_mark():
    return WEEKDAY_JA[date.today().weekday()]


def _public_hit(row, sites=None):
    days = row.get('collectionDays') or []
    today = _today_mark()
    body = {
        'found': True,
        'customer': row['customer'],
        'company': row['company'],
        'site': row['site'],
        'weekday': row['weekday'] or ('未登録' if not days else ''),
        'collectionDays': days,
        'today': today,
        'todayIsCollectionDay': today in days,
        'timeBand': row.get('timeBand') or '',
        'car': row.get('car') or '',
        'manager': row.get('manager') or '',
        'sales': row.get('sales') or '',
        'deliveryMethod': row.get('deliveryMethod') or '',
    }
    if sites:
        body['sites'] = [{
            'name': s['site'] or s['customer'],
            'weekday': s['weekday'] or ('未登録' if not (s.get('collectionDays') or []) else ''),
            'collectionDays': s.get('collectionDays') or [],
            'todayIsCollectionDay': today in (s.get('collectionDays') or []),
            'manager': s.get('manager') or '',
        } for s in sites]
        body['site'] = ''
        body['customer'] = row['company'] or row['customer']
    return body


def _miss():
    return 200, {'found': False, 'error': NOT_FOUND, 'message': NOT_FOUND}


def _sites_of(rows, customer_id):
    return [r for r in rows if r['customerId'] == customer_id and r['kind'] == 'site']


def _match_row(rows, customer_id=None, site_id='', customer_name=''):
    if site_id:
        hit = next((r for r in rows if r['nodeId'] == site_id), None)
        if hit:
            return hit, None
    if customer_id is not None:
        sites = _sites_of(rows, customer_id)
        company = next((r for r in rows if r['customerId'] == customer_id and r['kind'] == 'company'), None)
        if len(sites) > 1:
            head = company or sites[0]
            return head, sites
        if len(sites) == 1:
            return sites[0], None
        if company:
            return company, None
        return None, None
    name = _norm(customer_name)
    if not name:
        return None, None
    exact = [r for r in rows if _norm(r['customer']) == name or _norm(r['site']) == name or _norm(r['company']) == name]
    if len(exact) == 1:
        hit = exact[0]
        sites = _sites_of(rows, hit['customerId'])
        if not hit['site'] and len(sites) > 1:
            return hit, sites
        return hit, None
    if exact:
        customer_ids = {r['customerId'] for r in exact}
        if len(customer_ids) == 1:
            cid = next(iter(customer_ids))
            sites = _sites_of(rows, cid)
            if len(sites) > 1 and all(not r['site'] or r in sites for r in exact):
                company = next((r for r in rows if r['customerId'] == cid and r['kind'] == 'company'), exact[0])
                return company, sites
        return exact[0], None
    partial = [r for r in rows if name in _norm(r['customer']) or _norm(r['customer']) in name]
    if len(partial) == 1:
        return partial[0], None
    if partial:
        customer_ids = {r['customerId'] for r in partial}
        if len(customer_ids) == 1:
            cid = next(iter(customer_ids))
            sites = _sites_of(rows, cid)
            if len(sites) > 1:
                company = next((r for r in rows if r['customerId'] == cid and r['kind'] == 'company'), partial[0])
                return company, sites
    return None, None


def _hit_response(matched):
    row, sites = matched
    if not row:
        return _miss()
    return 200, _public_hit(row, sites)


def _unit_hit(rental_path, code):
    if not rental_path:
        return None
    path = Path(rental_path)
    if not path.is_file():
        return None
    try:
        with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as conn:
            conn.row_factory = sqlite3.Row
            unit = conn.execute('SELECT * FROM units WHERE barcode=?', (code,)).fetchone()
            if not unit:
                return None
            loan = conn.execute(
                'SELECT * FROM loans WHERE unit_id=? AND returned_date IS NULL ORDER BY id DESC LIMIT 1',
                (unit['id'],),
            ).fetchone()
            if not loan:
                loan = conn.execute(
                    'SELECT * FROM loans WHERE unit_id=? ORDER BY id DESC LIMIT 1',
                    (unit['id'],),
                ).fetchone()
            wearer = None
            if loan:
                wearer = conn.execute('SELECT * FROM wearers WHERE id=?', (loan['wearer_id'],)).fetchone()
            return {
                'customer_id': unit['customer_id'],
                'site_id': (wearer['site_id'] if wearer and 'site_id' in wearer.keys() else '') or '',
            }
    except sqlite3.Error:
        return None


def _order_customer(c, user, raw):
    text = unicodedata.normalize('NFKC', str(raw or '')).strip().upper().replace(' ', '')
    text = re.sub(r'[\u2010-\u2015\u2212\u30fc\uff0d\uff70]', '-', text).strip('*')
    if not (re.fullmatch(r'SI-\d{1,6}', text) or re.fullmatch(r'SI-\d{8}-\d{3,4}', text)):
        return None
    old = re.fullmatch(r'SI-(\d{1,6})', text)
    row = None
    if old:
        row = c.execute('SELECT * FROM orders WHERE id=?', (int(old.group(1)),)).fetchone()
    else:
        for item in c.execute('SELECT * FROM orders'):
            if str(json.loads(item['payload']).get('number') or '') == text:
                row = item
                break
    if not row:
        return ''
    payload = json.loads(row['payload'])
    if not _order_visible(user, payload):
        return ''
    return str(payload.get('customer') or '')


def _order_visible(user, payload):
    from auth import has_owner_power
    if not user:
        return False
    if user['role'] in ('floor2', 'floor3', 'warehouse'):
        return False
    if has_owner_power(user):
        return True
    if user['role'] == 'floor':
        return payload.get('status') != '下書き'
    return user['id'] in (payload.get('authorId'), payload.get('assigneeId'))


def lookup_barcode(handler, c, rental_path, stock_path, code):
    blocked = _require_view(handler.user)
    if blocked:
        return blocked
    raw = unicodedata.normalize('NFKC', str(code or '')).strip()
    if not raw:
        return 400, {'error': 'バーコードを入力してください。', 'found': False}
    rows = list_rows(c, handler.user, stock_path)
    unit = _unit_hit(rental_path, raw)
    if unit:
        return _hit_response(_match_row(rows, customer_id=unit['customer_id'], site_id=unit['site_id']))
    order_name = _order_customer(c, handler.user, raw)
    if order_name is not None:
        return _hit_response(_match_row(rows, customer_name=order_name) if order_name else (None, None))
    key = _norm(raw)
    code_hits = [
        r for r in rows
        if key and key in {_norm(r.get('officeCode')), _norm(r.get('customerCode')), _norm(r.get('legacyCustomerCode'))}
    ]
    if len(code_hits) == 1:
        hit = code_hits[0]
        sites = _sites_of(rows, hit['customerId'])
        if not hit.get('officeCode') and len(sites) > 1:
            return 200, _public_hit(hit, sites)
        return 200, _public_hit(hit)
    if len(code_hits) > 1:
        customer_ids = {r['customerId'] for r in code_hits}
        if len(customer_ids) == 1:
            cid = next(iter(customer_ids))
            sites = _sites_of(rows, cid)
            company = next((r for r in code_hits if r['kind'] == 'company'), code_hits[0])
            if len(sites) > 1:
                return 200, _public_hit(company, sites)
        company = next((r for r in code_hits if r['kind'] == 'company'), code_hits[0])
        return 200, _public_hit(company)
    return _miss()
