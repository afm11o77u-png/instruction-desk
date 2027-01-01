"""管理担当持込と在庫管理・ユニフォーム個体の連携。出庫計算は stock.plan_outbound / register_outbound だけを使う。"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STOCK_ROOT = ROOT / 'stock-desk'


def data_dir():
    return Path(os.environ.get('INSTRUCTION_DATA', str(ROOT / 'data')))


def stock_db():
    return data_dir() / 'stock.sqlite3'


def rental_db():
    return data_dir() / 'rental.sqlite3'


def _stock():
    if str(STOCK_ROOT) not in sys.path:
        sys.path.insert(0, str(STOCK_ROOT))
    import stock
    return stock


def stock_connect():
    stock = _stock()
    path = stock_db()
    if not path.exists():
        raise ValueError('在庫データが見つかりません。')
    c = stock.connect(path)
    return c


def rental_connect():
    path = rental_db()
    if not path.exists():
        raise ValueError('ユニフォーム管理データが見つかりません。')
    c = sqlite3.connect(path, timeout=15)
    c.row_factory = sqlite3.Row
    return c


def _user_dict(user):
    if not user:
        return None
    if isinstance(user, dict):
        return user
    return {k: user[k] for k in user.keys()}


def can_outbound(user):
    from auth import has_owner_power, stock_can_write
    user = _user_dict(user)
    if not user:
        return False
    listed = user['role'] in ('owner', 'sales') or has_owner_power(user)
    return listed and stock_can_write(user)


def _int_id(value):
    if isinstance(value, bool) or value in (None, ''):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, str) and value.isdigit():
        n = int(value)
        return n if n > 0 else None
    return None


def product_info(stock_c, cp_id):
    stock = _stock()
    cp = stock.resolve_customer_product(stock_c, cp_id)
    product = stock_c.execute('SELECT * FROM products WHERE id=?', (cp['product_id'],)).fetchone()
    supplier = ''
    if product['supplier_id']:
        row = stock_c.execute('SELECT name FROM suppliers WHERE id=?', (product['supplier_id'],)).fetchone()
        supplier = (row['name'] if row else '') or ''
    sizes = [r['label'] for r in stock_c.execute(
        'SELECT label FROM product_sizes WHERE product_id=? ORDER BY sort_order, id',
        (product['id'],),
    )]
    name = cp['product_name'] or ''
    color = cp['color'] or ''
    if color and color not in name:
        name = f'{name} {color}'.strip()
    embroidery = stock.embroidery_label(cp['embroidery'])
    if embroidery and embroidery not in ('加工なし', ''):
        name = f'{name}（{embroidery}）'
    return {
        'customerProductId': cp['id'],
        'customerId': cp['customer_id'],
        'customer': cp['customer_name'] or '',
        'name': name,
        'maker': supplier,
        'sku': stock.maker_code_of(product),
        'productId': product['id'],
        'sizes': sizes,
        'embroidery': cp['embroidery'] or '',
    }


def fill_linked_row(item, raw):
    cp_id = _int_id(raw.get('customerProductId') if isinstance(raw, dict) else None)
    if not cp_id:
        item['customerProductId'] = None
        return item
    with stock_connect() as stock_c:
        info = product_info(stock_c, cp_id)
        size = (item.get('size') or '').strip()
        if size:
            size = _stock().resolve_size_label(stock_c, info['productId'], size)
        elif info['sizes']:
            raise ValueError('サイズを選んでください。')
    item.update(
        customerProductId=info['customerProductId'],
        customerId=info['customerId'],
        customer=info['customer'],
        name=info['name'],
        maker=info['maker'],
        sku=info['sku'],
        size=size,
        productId=info['productId'],
    )
    barcode = ''
    if isinstance(raw, dict):
        barcode = str(raw.get('barcode') or '').strip()[:150]
    if barcode:
        item['barcode'] = barcode
    return item


def lookup_barcode(barcode):
    code = str(barcode or '').strip()
    if not code:
        return {'found': False, 'error': 'バーコードを入れてください。'}
    try:
        rental = rental_connect()
    except ValueError as e:
        return {'found': False, 'error': str(e)}
    try:
        unit = rental.execute(
            'SELECT * FROM units WHERE barcode=? AND IFNULL(deleted,0)=0',
            (code,),
        ).fetchone()
    finally:
        rental.close()
    if not unit:
        return {'found': False, 'error': 'このバーコードは見つかりません。'}
    cp_id = int(unit['customer_product_id'] or 0)
    if cp_id <= 0:
        return {'found': False, 'error': 'このバーコードは在庫の商品と結びついていません。'}
    try:
        with stock_connect() as stock_c:
            info = product_info(stock_c, cp_id)
            size = (unit['size'] or '').strip()
            if size:
                try:
                    size = _stock().resolve_size_label(stock_c, info['productId'], size)
                except ValueError:
                    pass
    except ValueError as e:
        return {'found': False, 'error': str(e) or 'このバーコードの商品を確認できません。'}
    info.update(found=True, barcode=code, size=size, condition='中古')
    return info


def catalog_customers():
    with stock_connect() as stock_c:
        rows = stock_c.execute(
            "SELECT id, name FROM customers WHERE active=1 ORDER BY name"
        ).fetchall()
        return {'customers': [{'id': r['id'], 'name': r['name']} for r in rows]}


def catalog_products(customer_id):
    cid = _int_id(customer_id)
    if not cid:
        raise ValueError('顧客を選んでください。')
    stock = _stock()
    with stock_connect() as stock_c:
        rows = stock_c.execute(
            '''SELECT cp.id, cp.embroidery, p.id AS product_id, p.name, p.color, p.code, p.maker_code,
                      s.name AS supplier_name
               FROM customer_products cp
               JOIN products p ON p.id=cp.product_id
               LEFT JOIN suppliers s ON s.id=p.supplier_id
               WHERE cp.customer_id=? AND cp.active=1 AND p.active=1
               ORDER BY p.name, p.color, cp.id''',
            (cid,),
        ).fetchall()
        products = []
        for r in rows:
            sizes = [x['label'] for x in stock_c.execute(
                'SELECT label FROM product_sizes WHERE product_id=? ORDER BY sort_order, id',
                (r['product_id'],),
            )]
            name = r['name'] or ''
            color = r['color'] or ''
            if color and color not in name:
                name = f'{name} {color}'.strip()
            embroidery = stock.embroidery_label(r['embroidery'])
            label = name if not embroidery or embroidery == '加工なし' else f'{name}（{embroidery}）'
            products.append({
                'customerProductId': r['id'],
                'productId': r['product_id'],
                'name': label,
                'maker': r['supplier_name'] or '',
                'sku': stock.maker_code_of(r),
                'sizes': sizes,
            })
        return {'customerId': cid, 'products': products}


def outbound_records(c, day):
    return {
        r['row_key']: dict(r)
        for r in c.execute('SELECT * FROM carry_outbounds WHERE day=?', (day,))
    }


def annotate_row(row, records):
    rec = records.get(row.get('key') or '')
    linked = bool(_int_id(row.get('customerProductId')))
    row['stockLinked'] = linked
    row['outbound'] = bool(rec)
    row['outboundBatchId'] = rec['batch_id'] if rec else None
    row['canSelectOutbound'] = linked and not rec
    return row


def _carry_condition(value):
    raw = str(value or '').strip()
    if raw in ('中古', 'used'):
        return '中古'
    return '新品'


def _locations_for(stock_c, cp_id, size, condition):
    stock = _stock()
    cond = stock.parse_condition(condition)
    rows = stock_c.execute(
        '''SELECT l.location_id, COALESCE(SUM(l.qty_remaining),0) AS qty,
                  loc.name, loc.parent_id, loc.active
           FROM lots l
           JOIN locations loc ON loc.id=l.location_id
           WHERE l.customer_product_id=? AND l.size_label=? AND l.condition=?
           GROUP BY l.location_id, loc.name, loc.parent_id, loc.active''',
        (cp_id, size, cond),
    ).fetchall()
    with_stock = []
    any_lots = []
    for r in rows:
        if not r['active']:
            continue
        item = {
            'id': r['location_id'],
            'label': stock.location_label(stock_c, r),
            'qty': int(r['qty']),
        }
        any_lots.append(item)
        if item['qty'] > 0:
            with_stock.append(item)
    return with_stock, any_lots


def _active_locations(stock_c):
    stock = _stock()
    items = []
    for r in stock_c.execute('SELECT * FROM locations WHERE active=1 ORDER BY parent_id IS NOT NULL, name, id'):
        parent = r['parent_id']
        if parent:
            p = stock_c.execute('SELECT active FROM locations WHERE id=?', (parent,)).fetchone()
            if not p or not p['active']:
                continue
        items.append({'id': r['id'], 'label': stock.location_label(stock_c, r), 'qty': 0})
    return items


def _row_target(c, day, key):
    if key.startswith('carry:'):
        row = c.execute('SELECT payload FROM carry_inputs WHERE day=?', (day,)).fetchone()
        if not row:
            return None
        for item in json.loads(row['payload']).get('rows') or []:
            if item.get('key') == key:
                return item
        return None
    if key.startswith('order:'):
        parts = key.split(':')
        if len(parts) != 3 or not parts[1].isdigit() or not parts[2].isdigit():
            return None
        order = c.execute('SELECT payload FROM orders WHERE id=?', (int(parts[1]),)).fetchone()
        if not order:
            return None
        payload = json.loads(order['payload'])
        items = payload.get('items') or []
        idx = int(parts[2])
        if idx < 0 or idx >= len(items):
            return None
        item = dict(items[idx])
        item['customer'] = payload.get('customer') or item.get('customer') or ''
        item['key'] = key
        if not item.get('customerProductId') and item.get('customer_product_id'):
            item['customerProductId'] = item.get('customer_product_id')
        return item
    return None


def _plan_line(stock_c, row, location_id=None):
    stock = _stock()
    cp_id = _int_id(row.get('customerProductId') or row.get('customer_product_id'))
    if not cp_id:
        raise ValueError('在庫と結びついていない行は出庫できません。')
    size = str(row.get('size') or '').strip()
    qty = row.get('quantity')
    condition = _carry_condition(row.get('condition'))
    info = product_info(stock_c, cp_id)
    size = stock.resolve_size_label(stock_c, info['productId'], size)
    with_stock, any_lots = _locations_for(stock_c, cp_id, size, condition)
    choices = with_stock or any_lots or _active_locations(stock_c)
    chosen = _int_id(location_id)
    needs_location = False
    if chosen:
        if not any(x['id'] == chosen for x in choices) and not stock_c.execute(
            'SELECT 1 FROM locations WHERE id=? AND active=1', (chosen,)
        ).fetchone():
            raise ValueError('保管場所を選んでください。')
    elif len(with_stock) == 1:
        chosen = with_stock[0]['id']
    else:
        needs_location = True
        chosen = None
    plan = None
    if chosen:
        plan = stock.plan_outbound(stock_c, {
            'customerProductId': cp_id,
            'size': size,
            'locationId': chosen,
            'qty': qty,
            'condition': condition,
        })
    loc_label = ''
    if chosen:
        loc = stock_c.execute('SELECT * FROM locations WHERE id=?', (chosen,)).fetchone()
        loc_label = stock.location_label(stock_c, loc) if loc else ''
    return {
        'key': row.get('key'),
        'customer': row.get('customer') or info['customer'],
        'name': row.get('name') or info['name'],
        'sku': row.get('sku') or info['sku'],
        'size': size,
        'quantity': int(qty or 0),
        'condition': condition,
        'customerProductId': cp_id,
        'locationId': chosen,
        'locationLabel': loc_label,
        'needsLocation': needs_location,
        'locations': choices if needs_location or not chosen else with_stock or choices,
        'currentQty': plan['currentQty'] if plan else None,
        'shortfall': plan['shortfall'] if plan else None,
        'afterQty': plan['afterQty'] if plan else None,
        'fingerprint': plan['fingerprint'] if plan else '',
        'needsShortageConfirm': bool(plan and plan['shortfall'] > 0),
        'shortageMessage': plan['shortageMessage'] if plan else '',
        'plan': plan,
    }


def preview_outbound(c, user, body):
    if not can_outbound(user):
        return 403, {'error': '在庫から減らす操作は、出力を使える人で、かつ在庫を更新できる人だけです。'}
    day = str((body or {}).get('date') or '').strip()
    try:
        date.fromisoformat(day)
    except ValueError:
        raise ValueError('日付を確認してください。')
    keys = (body or {}).get('keys')
    if not isinstance(keys, list) or not keys:
        raise ValueError('出庫する行を選んでください。')
    locations = (body or {}).get('locations') or {}
    if not isinstance(locations, dict):
        locations = {}
    records = outbound_records(c, day)
    lines = []
    with stock_connect() as stock_c:
        for key in keys:
            key = str(key or '')
            if key in records:
                raise ValueError('すでに出庫した行があります。選び直してください。')
            row = _row_target(c, day, key)
            if not row:
                raise ValueError('明細が見つかりません。')
            lines.append(_plan_line(stock_c, row, locations.get(key)))
    needs_location = any(x['needsLocation'] for x in lines)
    needs_shortage = any(x['needsShortageConfirm'] for x in lines)
    return 200, {
        'date': day,
        'lines': lines,
        'needsLocation': needs_location,
        'needsShortageConfirm': needs_shortage,
        'canOutbound': True,
    }


def _token_for(day, key):
    token = f'carryout:{day}:{key}'
    if len(token) > 80:
        import hashlib
        token = 'carryout:' + hashlib.sha256(f'{day}:{key}'.encode()).hexdigest()[:32]
    if len(token) < 8:
        token = (token + '00000000')[:8]
    return token


def register_outbound_rows(c, user, body):
    if not can_outbound(user):
        return 403, {'error': '在庫から減らす操作は、出力を使える人で、かつ在庫を更新できる人だけです。'}
    day = str((body or {}).get('date') or '').strip()
    try:
        date.fromisoformat(day)
    except ValueError:
        raise ValueError('日付を確認してください。')
    lines_in = (body or {}).get('lines')
    if not isinstance(lines_in, list) or not lines_in:
        raise ValueError('出庫する行を選んでください。')
    confirm_shortage = (body or {}).get('confirmShortage') in (True, 1, '1')
    records = outbound_records(c, day)
    stock = _stock()
    planned = []
    with stock_connect() as stock_c:
        stock_c.execute('BEGIN IMMEDIATE')
        try:
            for raw in lines_in:
                if not isinstance(raw, dict):
                    raise ValueError('出庫する行を確認してください。')
                key = str(raw.get('key') or '')
                if key in records:
                    raise ValueError('すでに出庫した行があります。選び直してください。')
                row = _row_target(c, day, key)
                if not row:
                    raise ValueError('明細が見つかりません。')
                line = _plan_line(stock_c, row, raw.get('locationId'))
                if line['needsLocation'] or not line['locationId']:
                    raise ValueError('保管場所を選んでください。')
                expected = str(raw.get('fingerprint') or '')
                if expected and expected != line['fingerprint'] and raw.get('confirmChanged') not in (True, 1, '1'):
                    stock_c.rollback()
                    return 409, {
                        'error': '確認中に在庫の内訳が変わりました。内容を確認し直してください。',
                        'needsReconfirm': True,
                        'line': line,
                    }
                if line['needsShortageConfirm'] and not confirm_shortage and raw.get('confirmShortage') not in (True, 1, '1'):
                    raise ValueError(line['shortageMessage'] or '不足があります。確認してから出庫してください。')
                planned.append((key, line, raw))
            results = []
            now = datetime.now().isoformat(timespec='seconds')
            for key, line, raw in planned:
                payload = {
                    '_canWrite': True,
                    '_actor': {'id': _user_dict(user).get('id'), 'name': _user_dict(user).get('name')},
                    'token': _token_for(day, key),
                    'customerProductId': line['customerProductId'],
                    'size': line['size'],
                    'locationId': line['locationId'],
                    'qty': line['quantity'],
                    'condition': line['condition'],
                    'fingerprint': line['fingerprint'],
                    'confirmShortage': True if line['needsShortageConfirm'] else False,
                    'businessOn': day,
                    'note': f'管理担当持込 {day}',
                }
                try:
                    result = stock.register_outbound(stock_c, payload)
                except stock.StockConflict as e:
                    stock_c.rollback()
                    return 409, e.payload
                batch_id = result.get('batchId')
                c.execute(
                    '''INSERT INTO carry_outbounds(day,row_key,batch_id,location_id,at,by_name)
                       VALUES(?,?,?,?,?,?)
                       ON CONFLICT(day,row_key) DO NOTHING''',
                    (day, key, batch_id, line['locationId'], now, _user_dict(user).get('name') or ''),
                )
                results.append({
                    'key': key,
                    'batchId': batch_id,
                    'already': bool(result.get('already')),
                    'currentQtyAfter': result.get('currentQtyAfter'),
                })
            stock_c.commit()
        except Exception:
            stock_c.rollback()
            raise
    from auth import log
    log(c, user, '管理担当持込：出庫', day)
    return 200, {'date': day, 'rows': results}


def handle_input_lookup(path, body):
    if path.endswith('/barcode'):
        return 200, lookup_barcode((body or {}).get('barcode'))
    if path.endswith('/catalog'):
        return 200, catalog_customers()
    if path.endswith('/products'):
        return 200, catalog_products((body or {}).get('customerId'))
    return None
