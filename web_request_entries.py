"""WEB依頼の依頼本体（サーバー保存）と、指示書とのひも付け。

依頼は customer_id ごとに、WEB依頼の設定で見られる顧客（web_requests.state の customers）だけ読み書きできる。
指示書とのひも付けは web_request_sheet_links（1依頼に複数の指示書）。進み具合の連動は後の段階で、
links から orders を引けば作業状況を出せるようにしてある。
"""
import json
from datetime import datetime

GENDERS = ('', '男性', '女性')  # 着用者の性別：空も可（過去データ互換）。不正な値は拒否する
STATUSES = ('受付待ち', '受付済み', '差し戻し', '取消済み')
ITEM_KEYS = ('id', 'name', 'stock_name', 'code', 'color', 'size', 'old_size', 'qty', 'customer_product_id', 'product_id', 'embroidery',
             'default_qty', 'hem_processing', 'processing_days', 'hem_length', 'manual', 'note', 'maker', 'processing', 'barcode')


def ensure(c):
    c.execute('''CREATE TABLE IF NOT EXISTS web_request_entries(
      id TEXT PRIMARY KEY, customer_id INTEGER NOT NULL, node_id TEXT, payload TEXT NOT NULL,
      status TEXT NOT NULL DEFAULT '受付待ち', created_at TEXT NOT NULL, created_by INTEGER,
      updated_at TEXT, updated_by INTEGER, version INTEGER NOT NULL DEFAULT 1)''')
    c.execute('''CREATE TABLE IF NOT EXISTS web_request_sheet_links(
      request_id TEXT NOT NULL, order_id INTEGER NOT NULL, created_at TEXT NOT NULL, created_by INTEGER,
      PRIMARY KEY(request_id, order_id))''')


def _text(v, limit=200):
    return v.strip()[:limit] if isinstance(v, str) else ''


def _visible(c, path, user, account_id=None, page_id=None, customer_account=None):
    import web_requests
    data = web_requests.state(c, path, user, account_id, page_id, customer_account=customer_account)
    return data, {x['id'] for x in data['customers']}


def _names(data):
    return ({x['id']: x for x in data['customers']}, {n['id']: n.get('name') or '' for n in data['organizations']['nodes']})


def _row(c, r, names=None):
    p = json.loads(r['payload'])
    links = []
    for l in c.execute('SELECT l.order_id,l.created_at,o.payload FROM web_request_sheet_links l LEFT JOIN orders o ON o.id=l.order_id WHERE l.request_id=? ORDER BY l.created_at', (r['id'],)):
        op = json.loads(l['payload']) if l['payload'] else {}
        links.append(dict(
            orderId=l['order_id'],
            number=op.get('number') or '',
            orderStatus=op.get('status') or ('削除済み' if not l['payload'] else ''),
            markShipDate=op.get('markShipDate') or '',
            shippedAt=op.get('shippedAt') or '',
            linkedAt=l['created_at'],
        ))
    cust, nodes = names or ({}, {})
    k = cust.get(r['customer_id']) or {}
    return dict(p, customerName=k.get('name') or '', customerCode=k.get('customer_code') or '', nodeName=nodes.get(r['node_id']) or '', id=r['id'], customerId=r['customer_id'], nodeId=r['node_id'], status=r['status'], createdAt=r['created_at'], version=r['version'], sheets=links)


def _customer_node_ok(data, row, customer_account):
    if not customer_account:
        return True
    allowed_nodes = set(data.get('allowedNodeIds') or [])
    node = row['node_id'] or ''
    if node:
        return node in allowed_nodes
    import customer_accounts
    return customer_accounts._scope_all(customer_account)


def listing(c, path, user, customer_account=None):
    ensure(c)
    data, allowed = _visible(c, path, user, customer_account=customer_account)
    rows = [r for r in c.execute('SELECT * FROM web_request_entries ORDER BY created_at, id') if r['customer_id'] in allowed and _customer_node_ok(data, r, customer_account)]
    names = _names(data)
    return dict(
        requests=[_row(c, r, names) for r in rows],
        assignedCustomerIds=data.get('assignedCustomerIds', []),
    )


def get(c, path, user, rid, customer_account=None):
    ensure(c)
    data, allowed = _visible(c, path, user, customer_account=customer_account)
    r = c.execute('SELECT * FROM web_request_entries WHERE id=?', (rid,)).fetchone()
    if not r or r['customer_id'] not in allowed or not _customer_node_ok(data, r, customer_account): raise PermissionError('この依頼を確認できません。')
    return _row(c, r, _names(data))


def create(c, path, user, d, customer_account=None):
    ensure(c)
    if customer_account is None and d.get('previewCustomerId') is not None:
        raise ValueError('この画面は確認専用です。依頼は送信できません。')
    if customer_account is not None:
        d = dict(d)
        d['customerId'] = int(customer_account['customer_id'])
        d['requesterAccountId'] = None
        d['requestPageId'] = None
        d['previewCustomerId'] = None
        d['requesterName'] = customer_account['name']
        account = None
        page = None
    else:
        account = d.get('requesterAccountId') if type(d.get('requesterAccountId')) is int else None
        page = d.get('requestPageId') if isinstance(d.get('requestPageId'), str) and d.get('requestPageId') and account is None else None
    data, allowed = _visible(c, path, user, account, page, customer_account=customer_account)
    cid = d.get('customerId')
    if type(cid) is not int or cid not in allowed: raise PermissionError('この顧客へ依頼できません。')
    node = d.get('nodeId') or None
    nodes = {n['id']: n for n in data['organizations']['nodes']}
    if node is not None and (node not in nodes or nodes[node]['customer_id'] != cid or node not in data['allowedNodeIds']):
        if customer_account is not None:
            raise PermissionError('依頼先の店舗を確認してください。')
        raise ValueError('依頼先の店舗を確認してください。')
    if customer_account is not None:
        sites = [n for n in data['organizations']['nodes'] if n.get('customer_id') == cid and n.get('kind') == 'site' and n['id'] in set(data.get('allowedNodeIds') or [])]
        if sites and (not node or node not in data['allowedNodeIds']):
            raise PermissionError('依頼先の店舗を確認してください。')
    items = d.get('items')
    if not isinstance(items, list) or not 1 <= len(items) <= 100: raise ValueError('制服を1つ以上選んでください。')
    clean = []
    for x in items:
        if not isinstance(x, dict): raise ValueError('制服の内容を確認してください。')
        qty = x.get('qty')
        if type(qty) is not int or not 1 <= qty <= 99999: raise ValueError('枚数を確認してください。')
        y = {k: x[k] for k in ITEM_KEYS if k in x and isinstance(x[k], (str, int, float, bool))}
        for k, v in list(y.items()):
            if isinstance(v, str): y[k] = v[:300]
        if not _text(y.get('name')): raise ValueError('制服名を確認してください。')
        clean.append(y)
    gender = d.get('wearerGender') or ''
    if gender not in GENDERS: raise ValueError('着用者の性別を確認してください。')
    now = datetime.now()
    seq = c.execute("SELECT COUNT(*) FROM web_request_entries WHERE id LIKE ?", ('WR-' + now.strftime('%Y%m%d') + '-%',)).fetchone()[0] + 1
    rid = 'WR-%s-%03d' % (now.strftime('%Y%m%d'), seq)
    while c.execute('SELECT 1 FROM web_request_entries WHERE id=?', (rid,)).fetchone():
        seq += 1; rid = 'WR-%s-%03d' % (now.strftime('%Y%m%d'), seq)
    payload = dict(department=_text(d.get('department')), departmentId=_text(d.get('departmentId'), 80), contract=_text(d.get('contract')),
                   requestType=_text(d.get('requestType'), 40), wearer=_text(d.get('wearer'), 100), wearerGender=gender, delivery=_text(d.get('delivery'), 10),
                   returnOld=_text(d.get('returnOld'), 40),
                   notes=_text(d.get('notes'), 1000), organizationPath=_text(d.get('organizationPath'), 300), requesterName=_text(d.get('requesterName'), 100),
                   requesterAccountId=account, requestPageId=page, items=clean)
    created_by = None if customer_account is not None else (user['id'] if user else None)
    c.execute('INSERT INTO web_request_entries(id,customer_id,node_id,payload,status,created_at,created_by) VALUES(?,?,?,?,?,?,?)',
              (rid, cid, node, json.dumps(payload, ensure_ascii=False), '受付待ち', now.isoformat(timespec='seconds'), created_by))
    c.commit()
    return get(c, path, user, rid, customer_account=customer_account)


def set_status(c, path, user, d, rental_path=None):
    ensure(c)
    r = get(c, path, user, d.get('id') if isinstance(d.get('id'), str) else '')
    if r.get('status') == '取消済み':
        raise ValueError('取消済みの依頼は変更できません。')
    st = d.get('status')
    if st not in ('受付済み', '差し戻し'): raise ValueError('状態を確認してください。')
    now = datetime.now().isoformat(timespec='seconds')
    row = c.execute('SELECT payload FROM web_request_entries WHERE id=?', (r['id'],)).fetchone()
    payload = json.loads(row['payload'])
    if st == '差し戻し':
        # 差し戻しは理由必須。理由は依頼側の依頼履歴に表示する（受付済みに戻しても記録は残す）
        reason = _text(d.get('reason'), 300)
        if not reason: raise ValueError('差し戻しの理由を入力してください。')
        try: by = _text(user['name'], 80) if user else ''
        except (KeyError, IndexError, TypeError): by = ''
        payload.update(returnReason=reason, returnedAt=now, returnedBy=by)
    try:
        c.execute('BEGIN IMMEDIATE')
    except Exception:
        pass
    try:
        c.execute('UPDATE web_request_entries SET status=?,payload=?,updated_at=?,updated_by=?,version=version+1 WHERE id=?',
                  (st, json.dumps(payload, ensure_ascii=False), now, user['id'] if user else None, r['id']))
        if rental_path:
            import web_request_rental_status as rental_status
            result = rental_status.sync_holds_on_status(c, rental_path, r, st, user) or {}
            warnings = result.get('warnings') or []
            if warnings:
                payload['exchangeHoldWarnings'] = warnings
                c.execute('UPDATE web_request_entries SET payload=? WHERE id=?',
                          (json.dumps(payload, ensure_ascii=False), r['id']))
            elif st == '受付済み' and payload.get('exchangeHoldWarnings'):
                payload.pop('exchangeHoldWarnings', None)
                c.execute('UPDATE web_request_entries SET payload=? WHERE id=?',
                          (json.dumps(payload, ensure_ascii=False), r['id']))
        c.commit()
    except Exception:
        c.rollback()
        raise
    return get(c, path, user, r['id'])


def cancel(c, path, user, d, customer_account=None):
    ensure(c)
    r = get(c, path, user, d.get('id') if isinstance(d.get('id'), str) else '', customer_account=customer_account)
    if r.get('status') != '受付待ち':
        raise ValueError('受付待ちの依頼だけ取り消せます。')
    if r.get('sheets'):
        raise ValueError('すでに指示書が作成されているため取り消せません。')
    now = datetime.now().isoformat(timespec='seconds')
    row = c.execute('SELECT payload FROM web_request_entries WHERE id=?', (r['id'],)).fetchone()
    payload = json.loads(row['payload'])
    try: by = _text(customer_account['name'], 80) if customer_account else (_text(user['name'], 80) if user else '')
    except (KeyError, IndexError, TypeError): by = ''
    payload.update(cancelledAt=now, cancelledBy=by)
    updated_by = None if customer_account is not None else (user['id'] if user else None)
    c.execute('UPDATE web_request_entries SET status=?,payload=?,updated_at=?,updated_by=?,version=version+1 WHERE id=?',
              ('取消済み', json.dumps(payload, ensure_ascii=False), now, updated_by, r['id']))
    c.commit()
    return get(c, path, user, r['id'], customer_account=customer_account)


def link(c, request_id, order_id, user, rental_path=None):
    """指示書の保存（同じトランザクション内）から呼ぶ。依頼がなければ保存自体を止める（誤ったひも付けを防ぐ）。"""
    ensure(c)
    row = c.execute('SELECT * FROM web_request_entries WHERE id=?', (request_id,)).fetchone() if isinstance(request_id, str) else None
    if not row:
        raise ValueError('ひも付けるWEB依頼が見つかりません。依頼番号を確認してください。')
    now = datetime.now().isoformat(timespec='seconds')
    uid = user['id'] if user else None
    c.execute('INSERT OR IGNORE INTO web_request_sheet_links(request_id,order_id,created_at,created_by) VALUES(?,?,?,?)',
              (request_id, order_id, now, uid))
    if row['status'] == '受付待ち':
        c.execute("UPDATE web_request_entries SET status='受付済み',updated_at=?,updated_by=?,version=version+1 WHERE id=? AND status='受付待ち'",
                  (now, uid, request_id))
        if rental_path:
            import web_request_rental_status as rental_status
            payload = json.loads(row['payload'])
            result = rental_status.sync_holds_on_status(
                c, rental_path,
                dict(id=row['id'], status='受付待ち', customer_id=row['customer_id'], node_id=row['node_id'], payload=payload),
                '受付済み', user,
            ) or {}
            warnings = result.get('warnings') or []
            if warnings:
                payload['exchangeHoldWarnings'] = warnings
                c.execute('UPDATE web_request_entries SET payload=? WHERE id=?',
                          (json.dumps(payload, ensure_ascii=False), row['id']))
