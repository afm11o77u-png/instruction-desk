"""契約制服のクリーニング料金（uniforms[].cleaning_fee）と変更履歴。

保存先は部署ライブラリの JSON のみ。請求計算はしない。
"""
from __future__ import annotations

import copy
import json

FEE_SERVICE_TYPES = ('リース', 'CL', 'クリーニングのみ')
FEE_MAX = 1_000_000
FEE_LABEL = 'クリーニング料金'


def schema(c):
    c.executescript('''
    CREATE TABLE IF NOT EXISTS web_request_cleaning_fee_history (
      id INTEGER PRIMARY KEY,
      at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
      actor_id INTEGER,
      actor TEXT NOT NULL,
      customer_id INTEGER NOT NULL,
      department_id TEXT NOT NULL,
      department_name TEXT NOT NULL DEFAULT '',
      contract_id TEXT NOT NULL,
      contract_name TEXT NOT NULL DEFAULT '',
      uniform_id TEXT NOT NULL,
      customer_product_id INTEGER,
      product_label TEXT NOT NULL DEFAULT '',
      old_fee INTEGER,
      new_fee INTEGER
    );
    CREATE INDEX IF NOT EXISTS idx_cleaning_fee_history_customer
      ON web_request_cleaning_fee_history(customer_id, id DESC);
    ''')


def eligible(service_type):
    return service_type in FEE_SERVICE_TYPES


def normalize_fee(value):
    """未設定は None。0 以上 FEE_MAX 以下の整数のみ。"""
    if value is None or value == '':
        return None
    if type(value) is bool or isinstance(value, bool):
        raise ValueError('%sを確認してください。' % FEE_LABEL)
    if type(value) is float or (isinstance(value, str) and ('.' in value or 'e' in value.lower())):
        raise ValueError('%sは整数で入力してください。' % FEE_LABEL)
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        if not raw.isdigit() and not (raw.startswith('-') and raw[1:].isdigit()):
            raise ValueError('%sを確認してください。' % FEE_LABEL)
        value = int(raw)
    if type(value) is not int:
        raise ValueError('%sを確認してください。' % FEE_LABEL)
    if value < 0 or value > FEE_MAX:
        raise ValueError('%sは0〜%s円で入力してください。' % (FEE_LABEL, format(FEE_MAX, ',')))
    return value


def apply_uniform_fee(row, raw_uniform, service_type):
    """validate_config 用。対象区分以外・キーなしは料金を付けない。"""
    if not eligible(service_type):
        return
    if not isinstance(raw_uniform, dict) or 'cleaning_fee' not in raw_uniform:
        return
    fee = normalize_fee(raw_uniform.get('cleaning_fee'))
    if fee is not None:
        row['cleaning_fee'] = fee


def fee_index(cfg):
    """{(department_id, contract_id, uniform_id): fee|None}。対象区分のみ。"""
    out = {}
    for dep in (cfg or {}).get('departments') or []:
        if not isinstance(dep, dict):
            continue
        for contract in dep.get('contracts') or []:
            if not isinstance(contract, dict) or not eligible(contract.get('service_type')):
                continue
            for uniform in contract.get('uniforms') or []:
                if not isinstance(uniform, dict) or not uniform.get('id'):
                    continue
                key = (dep.get('id'), contract.get('id'), uniform.get('id'))
                out[key] = uniform['cleaning_fee'] if 'cleaning_fee' in uniform else None
    return out


def restore_fees(new_cfg, old_cfg):
    """非管理者が送った料金変更を捨て、保存済みの料金を維持する。"""
    old = fee_index(old_cfg)
    for dep in new_cfg.get('departments') or []:
        for contract in dep.get('contracts') or []:
            for uniform in contract.get('uniforms') or []:
                key = (dep.get('id'), contract.get('id'), uniform.get('id'))
                uniform.pop('cleaning_fee', None)
                if key not in old:
                    continue
                if old[key] is not None:
                    uniform['cleaning_fee'] = old[key]
    return new_cfg


def fee_diffs(old_cfg, new_cfg):
    """料金が変わった行の一覧（メタ付き）。"""
    old = fee_index(old_cfg)
    new = fee_index(new_cfg)
    keys = set(old) | set(new)
    meta = {}
    for dep in (new_cfg or {}).get('departments') or []:
        for contract in dep.get('contracts') or []:
            if not eligible(contract.get('service_type')):
                continue
            for uniform in contract.get('uniforms') or []:
                meta[(dep.get('id'), contract.get('id'), uniform.get('id'))] = dict(
                    department_id=dep.get('id') or '',
                    department_name=dep.get('name') or '',
                    contract_id=contract.get('id') or '',
                    contract_name=contract.get('name') or '',
                    service_type=contract.get('service_type') or '',
                    uniform_id=uniform.get('id') or '',
                    customer_product_id=uniform.get('customer_product_id'),
                    display_name=uniform.get('display_name') or '',
                    product_id=uniform.get('product_id'),
                )
    for dep in (old_cfg or {}).get('departments') or []:
        for contract in dep.get('contracts') or []:
            if not eligible(contract.get('service_type')):
                continue
            for uniform in contract.get('uniforms') or []:
                key = (dep.get('id'), contract.get('id'), uniform.get('id'))
                meta.setdefault(key, dict(
                    department_id=dep.get('id') or '',
                    department_name=dep.get('name') or '',
                    contract_id=contract.get('id') or '',
                    contract_name=contract.get('name') or '',
                    service_type=contract.get('service_type') or '',
                    uniform_id=uniform.get('id') or '',
                    customer_product_id=uniform.get('customer_product_id'),
                    display_name=uniform.get('display_name') or '',
                    product_id=uniform.get('product_id'),
                ))
    changes = []
    for key in sorted(keys, key=lambda x: tuple(str(p) for p in x)):
        before = old.get(key, None) if key in old else None
        after = new.get(key, None) if key in new else None
        # 制服削除でキーが消えた場合は料金変更履歴にしない（契約編集の別話）
        if key not in new:
            continue
        if before == after:
            continue
        info = meta.get(key) or dict(
            department_id=key[0] or '', contract_id=key[1] or '', uniform_id=key[2] or '',
            department_name='', contract_name='', service_type='', customer_product_id=None,
            display_name='', product_id=None,
        )
        changes.append(dict(info, old_fee=before, new_fee=after))
    return changes


def product_label(data, customer_product_id, display_name='', product_id=None):
    handles = {h['id']: h for h in (data or {}).get('handles') or []}
    products = {p['id']: p for p in (data or {}).get('products') or []}
    handle = handles.get(customer_product_id) if customer_product_id is not None else None
    product = products.get(handle['product_id']) if handle else products.get(product_id)
    stock_name = (product or {}).get('name') or ''
    code = (product or {}).get('code') or ''
    shown = (display_name or '').strip()
    if shown and stock_name and shown != stock_name:
        base = '%s（%s）' % (stock_name, shown)
    else:
        base = shown or stock_name or '商品'
    if code:
        return '%s / %s' % (base, code)
    return base


def write_history(c, user, customer_id, changes, data):
    actor_id = user.get('id') if user else None
    if user:
        name = user.get('name') or user.get('login') or '利用者'
        login = user.get('login') or ''
        actor = '%s (%s)' % (name, login) if login else str(name)
    else:
        actor = 'システム'
    for row in changes:
        c.execute(
            '''INSERT INTO web_request_cleaning_fee_history(
                 actor_id,actor,customer_id,department_id,department_name,
                 contract_id,contract_name,uniform_id,customer_product_id,product_label,old_fee,new_fee
               ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',
            (
                actor_id, actor, customer_id,
                row.get('department_id') or '', row.get('department_name') or '',
                row.get('contract_id') or '', row.get('contract_name') or '',
                row.get('uniform_id') or '', row.get('customer_product_id'),
                product_label(data, row.get('customer_product_id'), row.get('display_name') or '', row.get('product_id')),
                row.get('old_fee'), row.get('new_fee'),
            ),
        )


def list_history(c, customer_id, limit=200):
    limit = max(1, min(int(limit or 200), 500))
    rows = c.execute(
        '''SELECT id,at,actor_id,actor,customer_id,department_id,department_name,
                  contract_id,contract_name,uniform_id,customer_product_id,product_label,old_fee,new_fee
           FROM web_request_cleaning_fee_history
           WHERE customer_id=? ORDER BY id DESC LIMIT ?''',
        (customer_id, limit),
    ).fetchall()
    return [dict(r) for r in rows]


def format_fee(value):
    if value is None:
        return '未設定'
    return '%s円' % format(int(value), ',')


def rows_from_config(cfg, data, customer_id):
    """料金表表示用の行。"""
    rows = []
    for dep in (cfg or {}).get('departments') or []:
        for contract in dep.get('contracts') or []:
            if not eligible(contract.get('service_type')):
                continue
            for uniform in contract.get('uniforms') or []:
                fee = uniform['cleaning_fee'] if 'cleaning_fee' in uniform else None
                rows.append(dict(
                    customer_id=customer_id,
                    department_id=dep.get('id') or '',
                    department_name=dep.get('name') or '',
                    contract_id=contract.get('id') or '',
                    contract_name=contract.get('name') or '',
                    service_type=contract.get('service_type') or '',
                    uniform_id=uniform.get('id') or '',
                    customer_product_id=uniform.get('customer_product_id'),
                    product_label=product_label(
                        data, uniform.get('customer_product_id'),
                        uniform.get('display_name') or '', uniform.get('product_id'),
                    ),
                    display_name=uniform.get('display_name') or '',
                    cleaning_fee=fee,
                    cleaning_fee_label=format_fee(fee),
                    active=bool(uniform.get('active')),
                    contract_active=bool(contract.get('active')),
                ))
    return rows


def library_config_for_nodes(c, path, user, customer_id, node_ids=None):
    """営業用：ライブラリ正本。node_ids があれば割り当て部署で絞る。"""
    import web_requests as w
    import web_request_organizations as organizations
    import web_request_department_registry as department_registry
    data = w.state(c, path, user)
    if customer_id not in {x['id'] for x in data['customers']}:
        raise PermissionError('この会社の料金表を見る権限がありません。')
    base = w.read_config(c, customer_id)
    org = organizations.read(c)
    lib = department_registry.library(c, base)
    cfg = copy.deepcopy(lib['draft'])
    if node_ids is not None:
        if not isinstance(node_ids, list):
            raise ValueError('拠点を確認してください。')
        if len(node_ids) > 500 or len(set(node_ids)) != len(node_ids) or any(not isinstance(x, str) for x in node_ids):
            raise ValueError('拠点を確認してください。')
        allowed = set()
        for nid in node_ids:
            node = next((n for n in org['nodes'] if n['id'] == nid and n.get('customer_id') == customer_id), None)
            if not node or nid not in data['allowedNodeIds']:
                raise PermissionError('この拠点の料金表を見る権限がありません。')
            if not organizations.personnel_enabled(org, node):
                continue
            allowed.update(department_registry.selection(c, base, org, node)['department_ids'])
        cfg['departments'] = [d for d in cfg.get('departments') or [] if d.get('id') in allowed]
    return dict(config=cfg, version=lib['version'], data=data, customer_id=customer_id)


def customer_live_fees(c, path, user, preview_account_id=None, preview_page_id=None, preview_customer_id=None, node_id=None):
    """お客さん／プレビュー用：live_config と同じ範囲。履歴なし。"""
    import web_requests as w
    import web_request_organizations as organizations
    import web_request_department_registry as department_registry
    data = w.state(
        c, path, user,
        preview_account_id=preview_account_id,
        preview_page_id=preview_page_id,
        preview_customer_id=preview_customer_id,
    )
    if not data.get('customers'):
        raise PermissionError('料金表を見る権限がありません。')
    cid = data['customers'][0]['id']
    org = organizations.read(c)
    base = w.read_config(c, cid)
    nodes = {n['id']: n for n in org['nodes'] if n.get('customer_id') == cid}
    products = {p['id']: p for p in data['products']}
    handles = {h['id']: h['product_id'] for h in data['handles'] if h['customer_id'] == cid}
    node = None
    if node_id:
        node = nodes.get(node_id)
        if not node or (data.get('allowedNodeIds') and node_id not in data['allowedNodeIds']):
            raise PermissionError('この拠点の料金表を見る権限がありません。')
        live = w.live_config(c, base, org, node, handles, products)
        cfg = live.get('config')
        status = live.get('status')
    elif data.get('allowedNodeIds') and not preview_customer_id:
        # ページ／利用者プレビュー：見える拠点の割り当て部署を合算（会社全体プレビューは下の else）
        allowed = set()
        status = 'published'
        for nid in data['allowedNodeIds']:
            n = nodes.get(nid)
            if not n or not organizations.personnel_enabled(org, n):
                continue
            live = w.live_config(c, base, org, n, handles, products)
            if live.get('status') == 'paused':
                status = 'paused'
            allowed.update(d['id'] for d in (live.get('config') or {}).get('departments') or [])
        lib = department_registry.library(c, base)['draft']
        cfg = copy.deepcopy(lib)
        cfg['departments'] = [d for d in cfg.get('departments') or [] if d.get('id') in allowed]
        cfg = w.offerable(cfg, handles, products)
    else:
        live = w.live_config(c, base, org, None, handles, products)
        cfg = live.get('config')
        status = live.get('status')
    rows = rows_from_config(cfg, data, cid)
    return dict(
        customer_id=cid,
        customer_name=next((x['name'] for x in data['customers'] if x['id'] == cid), ''),
        status=status,
        paused=status == 'paused',
        rows=rows,
    )


def desk_fees(c, path, user, customer_id, node_ids=None):
    import web_requests as w
    if not w.can_open(user):
        raise PermissionError('料金表を見る権限がありません。')
    packed = library_config_for_nodes(c, path, user, customer_id, node_ids)
    rows = rows_from_config(packed['config'], packed['data'], customer_id)
    history = list_history(c, customer_id)
    customer_name = next((x['name'] for x in packed['data']['customers'] if x['id'] == customer_id), '')
    import web_request_organizations as organizations
    org_nodes = organizations.read(c)['nodes']
    allowed = packed['data'].get('allowedNodeIds')
    sites = [
        dict(id=n['id'], name=n['name'])
        for n in org_nodes
        if n.get('kind') == 'site' and n.get('customer_id') == customer_id
        and (not allowed or n['id'] in allowed)
    ]
    return dict(
        customer_id=customer_id,
        customer_name=customer_name,
        version=packed['version'],
        rows=rows,
        history=[{
            **h,
            'old_fee_label': format_fee(h.get('old_fee')),
            'new_fee_label': format_fee(h.get('new_fee')),
        } for h in history],
        sites=sites,
    )


def handle(c, path, d, user):
    """web_requests.save から呼ばれる読み取り系アクション。"""
    action = d.get('action')
    if action == 'cleaning_fees_desk':
        cid = d.get('customer_id')
        if type(cid) is not int:
            raise ValueError('顧客を選んでください。')
        return desk_fees(c, path, user, cid, d.get('node_ids'))
    if action == 'cleaning_fees_customer':
        return customer_live_fees(
            c, path, user,
            preview_account_id=d.get('preview_account_id') or d.get('account_id'),
            preview_page_id=d.get('preview_page_id') or d.get('page_id'),
            preview_customer_id=d.get('preview_customer_id') or d.get('preview_customer'),
            node_id=d.get('node_id') or None,
        )
    if action == 'cleaning_fees_history':
        import web_requests as w
        import web_request_organizations as organizations
        if not organizations.admin(user) and not w.can_open(user):
            raise PermissionError('履歴を見る権限がありません。')
        cid = d.get('customer_id')
        if type(cid) is not int:
            raise ValueError('顧客を選んでください。')
        data = w.state(c, path, user)
        if cid not in {x['id'] for x in data['customers']}:
            raise PermissionError('この会社の履歴を見る権限がありません。')
        history = list_history(c, cid)
        return dict(customer_id=cid, history=[{
            **h,
            'old_fee_label': format_fee(h.get('old_fee')),
            'new_fee_label': format_fee(h.get('new_fee')),
        } for h in history])
    raise ValueError('操作を確認してください。')
