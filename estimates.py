"""見積管理モジュール（主管理者・管理者・営業担当専用）。DB保存・一覧・自動採番を担当。"""
from __future__ import annotations

import json
import math
from datetime import datetime, timedelta

MAX_ITEMS = 200
MAX_TEXT = 200
VALID_MODES = ('sales', 'rental')
VALID_STATUSES = ('作成中', '提出済', '受注', '失注')
VALID_ROUNDING = ('floor', 'round')


def can_open(user) -> bool:
    if not user or user['must_change']:
        return False
    if user['role'] == 'owner':
        return True
    try:
        if user['manage']:
            return True
    except (KeyError, IndexError, TypeError):
        pass
    try:
        return bool(user['sales_manager'])
    except (KeyError, IndexError, TypeError):
        return False


def _require(user):
    if not user or user['must_change']:
        return 401, {'error': 'ログインし直してください。'}
    if not can_open(user):
        return 403, {'error': '見積管理は主管理者・営業管理者だけが利用できます。'}
    return None


def schema(c):
    c.execute(
        '''CREATE TABLE IF NOT EXISTS estimates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            estimate_no TEXT NOT NULL DEFAULT '',
            mode TEXT NOT NULL DEFAULT 'sales',
            status TEXT NOT NULL DEFAULT '作成中',
            title TEXT NOT NULL DEFAULT '',
            customer TEXT NOT NULL DEFAULT '',
            department TEXT NOT NULL DEFAULT '',
            contact TEXT NOT NULL DEFAULT '',
            issue_date TEXT NOT NULL DEFAULT '',
            valid_until TEXT NOT NULL DEFAULT '',
            delivery_note TEXT NOT NULL DEFAULT '',
            payment_note TEXT NOT NULL DEFAULT '',
            rental_term TEXT NOT NULL DEFAULT '',
            issuer_staff TEXT NOT NULL DEFAULT '',
            tax_rate INTEGER NOT NULL DEFAULT 10,
            tax_rounding TEXT NOT NULL DEFAULT 'floor',
            discount INTEGER NOT NULL DEFAULT 0,
            note TEXT NOT NULL DEFAULT '',
            items_json TEXT NOT NULL DEFAULT '[]',
            subtotal INTEGER NOT NULL DEFAULT 0,
            tax_amount INTEGER NOT NULL DEFAULT 0,
            total_amount INTEGER NOT NULL DEFAULT 0,
            cost_total INTEGER NOT NULL DEFAULT 0,
            profit_total INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT '',
            updated_by TEXT NOT NULL DEFAULT ''
        )'''
    )


def _clean(val, limit=MAX_TEXT) -> str:
    if val is None:
        return ''
    return str(val).replace('\u3000', ' ').replace('\u00a0', ' ').strip()[:limit]


def _to_num(val, default=0.0) -> float:
    if val is None or val == '':
        return default
    try:
        n = float(str(val).replace(',', '').strip())
        return n if math.isfinite(n) else default
    except (TypeError, ValueError):
        return default


def _to_int(val, default=0) -> int:
    return int(round(_to_num(val, float(default))))


def _parse_json(text, fallback):
    try:
        return json.loads(text or '')
    except (TypeError, json.JSONDecodeError):
        return fallback


def _normalize_items(raw) -> list[dict]:
    out = []
    if not isinstance(raw, list):
        return out
    for entry in raw[:MAX_ITEMS]:
        if not isinstance(entry, dict):
            continue
        kind = _clean(entry.get('kind'), 30) or '商品'
        maker = _clean(entry.get('maker'), 60)
        sku = _clean(entry.get('sku'), 60)
        name = _clean(entry.get('name'), 120)
        size = _clean(entry.get('size'), 40)
        qty = _to_num(entry.get('qty'), 0)
        unit = _clean(entry.get('unit'), 20) or '着'
        list_price = _to_int(entry.get('listPrice'), 0)
        rate = _to_num(entry.get('rate'), 0)
        unit_price = _to_int(entry.get('unitPrice'), 0)
        cost_price = _to_int(entry.get('costPrice'), 0)
        note = _clean(entry.get('note'), 160)
        if not any([maker, sku, name, size, qty, unit_price, cost_price, note]):
            continue
        amount = int(round(qty * unit_price))
        cost_amount = int(round(qty * cost_price))
        out.append({
            'kind': kind,
            'maker': maker,
            'sku': sku,
            'name': name,
            'size': size,
            'qty': qty,
            'unit': unit,
            'listPrice': list_price,
            'rate': rate,
            'unitPrice': unit_price,
            'amount': amount,
            'costPrice': cost_price,
            'costAmount': cost_amount,
            'note': note,
        })
    return out


def _calc_totals(items: list[dict], discount: int, tax_rate: int, tax_rounding: str) -> dict:
    subtotal = sum(int(item.get('amount') or 0) for item in items)
    cost_total = sum(int(item.get('costAmount') or 0) for item in items)
    taxable = max(0, subtotal - max(0, discount))
    raw_tax = taxable * (tax_rate / 100.0)
    if tax_rounding == 'round':
        tax_amount = int(math.floor(raw_tax + 0.5))
    else:
        tax_amount = int(math.floor(raw_tax))
    total_amount = taxable + tax_amount
    profit_total = taxable - cost_total
    return {
        'subtotal': subtotal,
        'tax_amount': tax_amount,
        'total_amount': total_amount,
        'cost_total': cost_total,
        'profit_total': profit_total,
    }


def _next_estimate_no(c, issue_date: str) -> str:
    ymd = ''.join(ch for ch in (issue_date or '') if ch.isdigit())
    if len(ymd) != 8:
        ymd = datetime.now().strftime('%Y%m%d')
    prefix = f'Q-{ymd}-'
    rows = c.execute(
        'SELECT estimate_no FROM estimates WHERE estimate_no LIKE ?',
        (prefix + '%',),
    ).fetchall()
    max_seq = 0
    for r in rows:
        tail = str(r['estimate_no'] or '')[len(prefix):]
        if tail.isdigit():
            max_seq = max(max_seq, int(tail))
    return f'{prefix}{max_seq + 1:03d}'


def _row_to_summary(r) -> dict:
    return {
        'id': r['id'],
        'estimateNo': r['estimate_no'],
        'mode': r['mode'],
        'status': r['status'],
        'title': r['title'],
        'customer': r['customer'],
        'department': r['department'],
        'issueDate': r['issue_date'],
        'validUntil': r['valid_until'],
        'subtotal': r['subtotal'],
        'taxAmount': r['tax_amount'],
        'totalAmount': r['total_amount'],
        'costTotal': r['cost_total'],
        'profitTotal': r['profit_total'],
        'updatedAt': r['updated_at'],
        'updatedBy': r['updated_by'],
    }


def list_estimates(handler, c):
    blocked = _require(handler.user)
    if blocked:
        return blocked
    schema(c)
    rows = c.execute(
        'SELECT id, estimate_no, mode, status, title, customer, department, issue_date, valid_until, '
        'subtotal, tax_amount, total_amount, cost_total, profit_total, updated_at, updated_by '
        'FROM estimates ORDER BY updated_at DESC, id DESC'
    ).fetchall()
    return 200, {'estimates': [_row_to_summary(r) for r in rows]}


def get_estimate(handler, c, est_id: int):
    blocked = _require(handler.user)
    if blocked:
        return blocked
    schema(c)
    r = c.execute('SELECT * FROM estimates WHERE id=?', (int(est_id),)).fetchone()
    if not r:
        return 404, {'error': '見積書が見つかりません。'}
    items = _parse_json(r['items_json'], [])
    return 200, {
        'id': r['id'],
        'estimateNo': r['estimate_no'],
        'mode': r['mode'],
        'status': r['status'],
        'title': r['title'],
        'customer': r['customer'],
        'department': r['department'],
        'contact': r['contact'],
        'issueDate': r['issue_date'],
        'validUntil': r['valid_until'],
        'deliveryNote': r['delivery_note'],
        'paymentNote': r['payment_note'],
        'rentalTerm': r['rental_term'],
        'issuerStaff': r['issuer_staff'],
        'taxRate': r['tax_rate'],
        'taxRounding': r['tax_rounding'],
        'discount': r['discount'],
        'note': r['note'],
        'items': items if isinstance(items, list) else [],
        'subtotal': r['subtotal'],
        'taxAmount': r['tax_amount'],
        'totalAmount': r['total_amount'],
        'costTotal': r['cost_total'],
        'profitTotal': r['profit_total'],
        'createdAt': r['created_at'],
        'updatedAt': r['updated_at'],
        'updatedBy': r['updated_by'],
    }


def save_estimate(handler, c, d):
    blocked = _require(handler.user)
    if blocked:
        return blocked
    schema(c)
    if not isinstance(d, dict):
        return 400, {'error': '保存内容を確認してください。'}
    title = _clean(d.get('title'), 120)
    customer = _clean(d.get('customer'), 100)
    if not title and not customer:
        return 400, {'error': '顧客名または件名を入力してください。'}
    if not title:
        title = 'ユニフォームお見積り'

    mode = _clean(d.get('mode'), 20)
    if mode not in VALID_MODES:
        mode = 'sales'
    status = _clean(d.get('status'), 20)
    if status not in VALID_STATUSES:
        status = '作成中'

    today = datetime.now()
    issue_date = _clean(d.get('issueDate'), 20) or today.strftime('%Y-%m-%d')
    valid_until = _clean(d.get('validUntil'), 20) or (today + timedelta(days=30)).strftime('%Y-%m-%d')
    estimate_no = _clean(d.get('estimateNo'), 40)
    department = _clean(d.get('department'), 100)
    contact = _clean(d.get('contact'), 80)
    delivery_note = _clean(d.get('deliveryNote'), 120)
    payment_note = _clean(d.get('paymentNote'), 120)
    rental_term = _clean(d.get('rentalTerm'), 160)
    issuer_staff = _clean(d.get('issuerStaff'), 80) or _clean(handler.user['name'] or handler.user['login'], 80)
    tax_rate = max(0, min(30, _to_int(d.get('taxRate'), 10)))
    tax_rounding = _clean(d.get('taxRounding'), 10)
    if tax_rounding not in VALID_ROUNDING:
        tax_rounding = 'floor'
    discount = max(0, _to_int(d.get('discount'), 0))
    note = _clean(d.get('note'), 1000)

    items = _normalize_items(d.get('items'))
    totals = _calc_totals(items, discount, tax_rate, tax_rounding)
    items_json = json.dumps(items, ensure_ascii=False)
    now = today.isoformat(timespec='seconds')
    actor = _clean(handler.user['name'] or handler.user['login'], 80)

    eid = d.get('id')
    if eid:
        try:
            eid = int(eid)
        except (TypeError, ValueError):
            return 400, {'error': '見積IDが不正です。'}
        exists = c.execute('SELECT id, estimate_no FROM estimates WHERE id=?', (eid,)).fetchone()
        if not exists:
            return 404, {'error': '見積書が見つかりません。'}
        if not estimate_no:
            estimate_no = exists['estimate_no'] or _next_estimate_no(c, issue_date)
        c.execute(
            '''UPDATE estimates SET
                estimate_no=?, mode=?, status=?, title=?, customer=?, department=?, contact=?,
                issue_date=?, valid_until=?, delivery_note=?, payment_note=?, rental_term=?,
                issuer_staff=?, tax_rate=?, tax_rounding=?, discount=?, note=?, items_json=?,
                subtotal=?, tax_amount=?, total_amount=?, cost_total=?, profit_total=?,
                updated_at=?, updated_by=?
               WHERE id=?''',
            (
                estimate_no, mode, status, title, customer, department, contact,
                issue_date, valid_until, delivery_note, payment_note, rental_term,
                issuer_staff, tax_rate, tax_rounding, discount, note, items_json,
                totals['subtotal'], totals['tax_amount'], totals['total_amount'],
                totals['cost_total'], totals['profit_total'],
                now, actor, eid,
            ),
        )
    else:
        if not estimate_no:
            estimate_no = _next_estimate_no(c, issue_date)
        cur = c.execute(
            '''INSERT INTO estimates(
                estimate_no, mode, status, title, customer, department, contact,
                issue_date, valid_until, delivery_note, payment_note, rental_term,
                issuer_staff, tax_rate, tax_rounding, discount, note, items_json,
                subtotal, tax_amount, total_amount, cost_total, profit_total,
                created_at, updated_at, updated_by
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (
                estimate_no, mode, status, title, customer, department, contact,
                issue_date, valid_until, delivery_note, payment_note, rental_term,
                issuer_staff, tax_rate, tax_rounding, discount, note, items_json,
                totals['subtotal'], totals['tax_amount'], totals['total_amount'],
                totals['cost_total'], totals['profit_total'],
                now, now, actor,
            ),
        )
        eid = cur.lastrowid
    return get_estimate(handler, c, eid)


def delete_estimate(handler, c, d):
    blocked = _require(handler.user)
    if blocked:
        return blocked
    schema(c)
    try:
        eid = int((d or {}).get('id'))
    except (TypeError, ValueError):
        return 400, {'error': '削除する見積書を選んでください。'}
    row = c.execute('SELECT id FROM estimates WHERE id=?', (eid,)).fetchone()
    if not row:
        return 404, {'error': '見積書が見つかりません。'}
    c.execute('DELETE FROM estimates WHERE id=?', (eid,))
    return 200, {'ok': True}
