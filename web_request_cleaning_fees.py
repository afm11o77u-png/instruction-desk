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


def _company_mode(cfg):
    return isinstance(cfg, dict) and isinstance(cfg.get('company_contracts'), list)


def _fee_contracts(cfg):
    """料金の正本。会社契約があるときは会社契約を1件として扱う。"""
    if _company_mode(cfg):
        for contract in cfg.get('company_contracts') or []:
            if isinstance(contract, dict):
                yield dict(id='', name=''), contract
        return
    for dep in (cfg or {}).get('departments') or []:
        if not isinstance(dep, dict):
            continue
        for contract in dep.get('contracts') or []:
            if isinstance(contract, dict):
                yield dep, contract


def fee_index(cfg):
    """{(department_id, contract_id, uniform_id): fee|None}。対象区分のみ。"""
    out = {}
    for dep, contract in _fee_contracts(cfg):
        if not eligible(contract.get('service_type')):
            continue
        for uniform in contract.get('uniforms') or []:
            if not isinstance(uniform, dict) or not uniform.get('id'):
                continue
            key = (dep.get('id'), contract.get('id'), uniform.get('id'))
            out[key] = uniform['cleaning_fee'] if 'cleaning_fee' in uniform else None
    return out


def _cfg_for_fee_compare(cfg, other):
    """古い部署契約から会社契約へ切り替えるとき、料金キーを会社契約側に揃える。"""
    if _company_mode(other) and not _company_mode(cfg):
        cfg = copy.deepcopy(cfg or {})
        cfg['company_contracts'] = list(cfg.get('company_contracts') or [])
        import web_request_company_contracts as company_contracts
        company_contracts.promote_legacy_department_contracts(cfg)
    return cfg


def restore_fees(new_cfg, old_cfg):
    """非管理者が送った料金変更を捨て、保存済みの料金を維持する。"""
    old_cfg = _cfg_for_fee_compare(old_cfg, new_cfg)
    old = fee_index(old_cfg)
    targets = []
    if _company_mode(new_cfg):
        targets = [('', contract) for contract in new_cfg.get('company_contracts') or [] if isinstance(contract, dict)]
    else:
        for dep in new_cfg.get('departments') or []:
            for contract in dep.get('contracts') or []:
                targets.append((dep.get('id'), contract))
    for dep_id, contract in targets:
        for uniform in contract.get('uniforms') or []:
            key = (dep_id, contract.get('id'), uniform.get('id'))
            uniform.pop('cleaning_fee', None)
            fee = old[key] if key in old else None
            if key not in old:
                for old_key, old_fee in old.items():
                    if old_key[1] == contract.get('id') and old_key[2] == uniform.get('id'):
                        fee = old_fee
                        break
            if fee is not None:
                uniform['cleaning_fee'] = fee
    return new_cfg


def fee_diffs(old_cfg, new_cfg):
    """料金が変わった行の一覧（メタ付き）。"""
    old_cfg = _cfg_for_fee_compare(old_cfg, new_cfg)
    old = fee_index(old_cfg)
    new = fee_index(new_cfg)
    keys = set(old) | set(new)
    meta = {}
    def remember(cfg, overwrite):
        for dep, contract in _fee_contracts(cfg):
            if not eligible(contract.get('service_type')):
                continue
            for uniform in contract.get('uniforms') or []:
                key = (dep.get('id'), contract.get('id'), uniform.get('id'))
                row = dict(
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
                if overwrite or key not in meta:
                    meta[key] = row
    remember(new_cfg, True)
    remember(old_cfg, False)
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


def _user_fields(user):
    """ログイン中の利用者は sqlite3.Row。Row には .get がないので辞書に揃える。"""
    if not user:
        return None
    if isinstance(user, dict):
        return user
    return dict(user)


def write_history(c, user, customer_id, changes, data):
    fields = _user_fields(user)
    actor_id = fields.get('id') if fields else None
    if fields:
        name = fields.get('name') or fields.get('login') or '利用者'
        login = fields.get('login') or ''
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
    seen = set()
    for dep, contract in _fee_contracts(cfg):
            if not eligible(contract.get('service_type')):
                continue
            for uniform in contract.get('uniforms') or []:
                fee = uniform['cleaning_fee'] if 'cleaning_fee' in uniform else None
                mark = (contract.get('id'), uniform.get('id'))
                if _company_mode(cfg):
                    if mark in seen:
                        continue
                    seen.add(mark)
                rows.append(dict(
                    customer_id=customer_id,
                    department_id=dep.get('id') or '',
                    department_name=dep.get('name') or ('会社' if _company_mode(cfg) else ''),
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


def customer_live_fees(c, path, user, preview_account_id=None, preview_page_id=None, preview_customer_id=None, node_id=None, customer_account=None):
    """お客さん／プレビュー用：live_config と同じ範囲。履歴なし。"""
    import web_requests as w
    import web_request_organizations as organizations
    import web_request_department_registry as department_registry
    data = w.state(
        c, path, user,
        preview_account_id=preview_account_id,
        preview_page_id=preview_page_id,
        preview_customer_id=preview_customer_id,
        customer_account=customer_account,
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


FEE_IMPORT_STATUS = {
    'new': '新規設定',
    'update': '変更あり',
    'same': '同額',
    'conflict': '複数単価あり',
    'unmatched': '未一致',
}


def _fee_admin(user):
    fields = _user_fields(user)
    return bool(fields) and (fields.get('role') == 'owner' or bool(fields.get('manage')))


def _read_only_maps(rental_path, customer_id):
    """legacy_import_customer_map と legacy_idcode_product_map を読むだけ。"""
    import sqlite3
    from pathlib import Path
    path = Path(rental_path)
    if not path.is_file():
        return [], {}
    uri = path.resolve().as_uri() + '?mode=ro'
    try:
        con = sqlite3.connect(uri, uri=True)
    except sqlite3.Error:
        return [], {}
    try:
        con.row_factory = sqlite3.Row
        names = {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        codes = []
        if 'legacy_import_customer_map' in names:
            for row in con.execute(
                'SELECT old_code FROM legacy_import_customer_map WHERE customer_id=? ORDER BY old_code',
                (customer_id,),
            ):
                codes.append(row['old_code'] or '')
        products = {}
        if 'legacy_idcode_product_map' in names:
            for row in con.execute(
                'SELECT old_product_code, customer_product_id FROM legacy_idcode_product_map WHERE customer_id=?',
                (customer_id,),
            ):
                products[row['old_product_code'] or ''] = int(row['customer_product_id'])
        return codes, products
    except sqlite3.Error:
        return [], {}
    finally:
        con.close()


def _office_code(stock_path, customer_id):
    import sqlite3
    from pathlib import Path
    path = Path(stock_path)
    if not path.is_file():
        return ''
    uri = path.resolve().as_uri() + '?mode=ro'
    con = sqlite3.connect(uri, uri=True)
    try:
        cols = {row[1] for row in con.execute('PRAGMA table_info(customers)')}
        if 'office_code' not in cols:
            return ''
        row = con.execute('SELECT office_code FROM customers WHERE id=?', (customer_id,)).fetchone()
        return (row[0] or '') if row else ''
    finally:
        con.close()


def _company_office_code(org, customer_id):
    for node in (org or {}).get('nodes') or []:
        if node.get('kind') == 'company' and node.get('customer_id') == customer_id:
            return node.get('office_code') or ''
    return ''


def _parse_import_product_map(raw, allowed):
    from rental_management import idcode_import as idcode
    if raw in (None, '', {}):
        return {}
    pairs = []
    if isinstance(raw, dict):
        pairs = list(raw.items())
    elif isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                raise ValueError('旧商品コードの対応を確認してください。')
            pairs.append((item.get('old_product_code', item.get('code')), item.get('customer_product_id')))
    else:
        raise ValueError('旧商品コードの対応を確認してください。')
    if len(pairs) > 2000:
        raise ValueError('旧商品コードの対応を確認してください。')
    out = {}
    for code, hid in pairs:
        text = idcode.normalize_text(code)
        if not text:
            raise ValueError('旧商品コードの対応を確認してください。')
        if isinstance(hid, str) and hid.strip().isdigit():
            hid = int(hid.strip())
        if type(hid) is not int or hid not in allowed:
            raise ValueError('この顧客の契約商品を選んでください。')
        out[text.casefold()] = hid
    return out


def _reject_oversized_master_file(raw, label):
    """顧客台帳・商品マスタの Base64 が 15MB 相当を超えたら、解析前に返す。"""
    from rental_management import idcode_import as idcode
    if isinstance(raw, str) and len(raw) > idcode.master_upload_text_limit():
        mb = idcode.MASTER_FILE_MAX_BYTES // 1_000_000
        raise ValueError('%sは%dMB以下のファイルを選んでください。' % (label, mb))


def _parse_import_product_names(d):
    """任意の dbo_M_商品マスタ。未指定なら空。読み取りだけで、DBには書かない。"""
    from rental_management import idcode_import as idcode
    raw = d.get('product_file')
    if raw in (None, ''):
        raw = d.get('product_master')
    if raw in (None, ''):
        raw = d.get('product_master_file')
    if raw in (None, ''):
        return {}
    _reject_oversized_master_file(raw, '商品マスタ')
    filename = d.get('product_filename') or d.get('product_master_filename') or ''
    _blob, info = idcode.parse_product_master(raw, filename)
    names = (info or {}).get('names') if isinstance(info, dict) else None
    return names or {}


def _parse_import_current_fees(raw):
    if raw is None:
        return None
    if not isinstance(raw, dict) or len(raw) > 5000:
        raise ValueError('現在の料金を確認してください。')
    out = {}
    for key, value in raw.items():
        if not isinstance(key, str) or key.count('|') != 2 or len(key) > 400:
            raise ValueError('現在の料金を確認してください。')
        out[key] = normalize_fee(value)
    return out


def _fee_candidates(prices):
    candidates = []
    for unit in sorted(prices):
        factories = sorted({value for value in prices[unit] if isinstance(value, int)})
        candidates.append(dict(
            unit_price=int(unit),
            factory_price=factories[0] if len(factories) == 1 else None,
            factory_prices=factories,
        ))
    return candidates


def _merge_fee_prices(price_index, product_codes):
    merged = {}
    for code in product_codes:
        for unit, factories in (price_index.get(code) or {}).items():
            merged.setdefault(unit, set()).update(factories)
    return merged


def location_name_index(customers, maps, nodes):
    """旧顧客コードの表示名。DBは触らない。

    あとから入れた方が優先される。顧客の事業所コード、会社の事業所コード、
    拠点の事業所コード、旧顧客コード対応（拠点があればその名前、なければ顧客名）。
    キーは顧客コードの casefold。
    """
    from rental_management import idcode_import as idcode
    by_customer = {}
    names = {}

    def remember(code, name):
        key = idcode.normalize_text(code).casefold()
        label = idcode.normalize_text(name)
        if key and label:
            names[key] = label

    for row in customers or []:
        if not isinstance(row, dict):
            continue
        cid = row.get('id')
        if type(cid) is not int:
            continue
        by_customer[cid] = row.get('name') or ''
        remember(row.get('office_code'), row.get('name'))
    nodes_by_id = {}
    for node in nodes or []:
        if not isinstance(node, dict):
            continue
        nid = node.get('id') or ''
        if nid:
            nodes_by_id[nid] = node
        if node.get('kind') == 'company':
            remember(node.get('office_code'), node.get('name'))
    for node in nodes or []:
        if isinstance(node, dict) and node.get('kind') == 'site':
            remember(node.get('office_code'), node.get('name'))
    for row in maps or []:
        if not isinstance(row, dict):
            continue
        site = nodes_by_id.get(row.get('site_id') or '')
        if site and (site.get('name') or ''):
            remember(row.get('old_code'), site.get('name'))
            continue
        cid = row.get('customer_id')
        if type(cid) is int and cid in by_customer:
            remember(row.get('old_code'), by_customer[cid])
    return names


def _read_customer_labels(stock_path):
    """顧客名と事業所コードを読むだけ。"""
    import sqlite3
    from pathlib import Path
    path = Path(stock_path)
    if not path.is_file():
        return []
    uri = path.resolve().as_uri() + '?mode=ro'
    try:
        con = sqlite3.connect(uri, uri=True)
    except sqlite3.Error:
        return []
    try:
        cols = {row[1] for row in con.execute('PRAGMA table_info(customers)')}
        if 'name' not in cols:
            return []
        office = 'office_code' if 'office_code' in cols else "''"
        rows = []
        for row in con.execute('SELECT id, name, %s AS office_code FROM customers' % office):
            rows.append(dict(id=row[0], name=row[1] or '', office_code=row[2] or ''))
        return rows
    except sqlite3.Error:
        return []
    finally:
        con.close()


def _read_legacy_customer_map(rental_path):
    """legacy_import_customer_map を全件読むだけ。"""
    import sqlite3
    from pathlib import Path
    path = Path(rental_path)
    if not path.is_file():
        return []
    uri = path.resolve().as_uri() + '?mode=ro'
    try:
        con = sqlite3.connect(uri, uri=True)
    except sqlite3.Error:
        return []
    try:
        names = {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'legacy_import_customer_map' not in names:
            return []
        cols = {row[1] for row in con.execute('PRAGMA table_info(legacy_import_customer_map)')}
        site = 'site_id' if 'site_id' in cols else "''"
        rows = []
        for row in con.execute(
            'SELECT old_code, customer_id, %s AS site_id FROM legacy_import_customer_map' % site
        ):
            rows.append(dict(old_code=row[0] or '', customer_id=row[1], site_id=row[2] or ''))
        return rows
    except sqlite3.Error:
        return []
    finally:
        con.close()


def _location_names(stock_path, rental_path, org):
    return location_name_index(
        _read_customer_labels(stock_path),
        _read_legacy_customer_map(rental_path),
        (org or {}).get('nodes') or [],
    )


def _preview_wants_all_codes(d):
    """全顧客のカンペ一覧。旧顧客コードを指定した呼び出しは従来の1件に留める。"""
    if d.get('old_customer_code') not in (None, ''):
        return False
    value = d.get('all_codes')
    if value is True or value == 1:
        return True
    if isinstance(value, str) and value.strip().lower() in ('1', 'true', 'yes'):
        return True
    return False


def import_preview(c, stock_path, d, user, rental_path=None):
    """顧客台帳の 1円以上の単価をカンペとして返す。DBには書かない。

    料金表への突き合わせ（rows）も残す。画面のカンペは ledger_items を見る。
    all_codes が真で旧顧客コード未指定のときは、削除行・空欄・0円以下を除いた
    1円以上を (旧商品コード, 単価1) ごとに1行へまとめる。locations に登録先の
    顧客コードと、対応表・事業所コードから分かった名称を入れる。
    """
    from pathlib import Path
    import web_requests as w
    import web_request_department_registry as department_registry
    import web_request_organizations as organizations
    from rental_management import idcode_import as idcode
    if not _fee_admin(user):
        raise PermissionError('顧客台帳カンペは主管理者・管理者が利用できます。')
    cid = w.number(d.get('customer_id'), '顧客', 1, 2147483647)
    data = w.state(c, stock_path, user)
    if cid not in {row['id'] for row in data['customers']}:
        raise PermissionError('この会社の料金を取り込む権限がありません。')
    raw = d.get('file') if d.get('file') not in (None, '') else d.get('ledger_file')
    filename = d.get('filename') or d.get('ledger_filename') or ''
    if not raw:
        raise ValueError('顧客台帳のファイルを選んでください。')
    _reject_oversized_master_file(raw, '顧客台帳')
    _blob, ledger = idcode.parse_customer_ledger(raw, filename)
    product_names = _parse_import_product_names(d)
    file_codes = idcode.ledger_customer_codes(ledger)
    if not file_codes:
        raise ValueError('取り込める旧顧客コードがありません。削除された行は対象外です。')
    if rental_path is None:
        rental_path = Path(stock_path).parent / 'rental.sqlite3'
    remembered, stored_products = _read_only_maps(rental_path, cid)
    org = organizations.read(c)
    inferred = []
    for code in list(remembered) + [_office_code(stock_path, cid), _company_office_code(org, cid)]:
        text = idcode.normalize_text(code)
        if text and text not in inferred:
            inferred.append(text)
    by_fold = {}
    for code in file_codes:
        by_fold.setdefault(code.casefold(), code)
    hits = []
    for code in inferred:
        found = by_fold.get(code.casefold())
        if found and found not in hits:
            hits.append(found)
    requested = d.get('old_customer_code')
    if requested not in (None, ''):
        found = by_fold.get(idcode.normalize_text(requested).casefold())
        if not found:
            raise ValueError('ファイルにその旧顧客コードがありません。')
        selected = found
        needs_code = False
    elif len(hits) == 1:
        selected = hits[0]
        needs_code = False
    else:
        selected = ''
        needs_code = True
    base = w.read_config(c, cid)
    cfg = department_registry.library(c, base)['draft']
    current_fees = _parse_import_current_fees(d.get('current_fees'))
    targets = []
    allowed_products = set()
    for dep, contract in _fee_contracts(cfg):
            if not eligible(contract.get('service_type')):
                continue
            for uniform in contract.get('uniforms') or []:
                hid = uniform.get('customer_product_id')
                if type(hid) is int:
                    allowed_products.add(hid)
                targets.append((dep, contract, uniform))
    manual = _parse_import_product_map(d.get('product_map'), allowed_products)
    auto = {}
    for code, hid in stored_products.items():
        text = idcode.normalize_text(code)
        if not text:
            continue
        auto.setdefault(text.casefold(), hid)
    price_index = idcode.fee_price_index(ledger, selected) if selected else {}
    by_product = {}
    used = set()
    for code, prices in price_index.items():
        key = code.casefold()
        hid = manual[key] if key in manual else auto.get(key)
        if type(hid) is int and hid in allowed_products:
            by_product.setdefault(hid, []).append(code)
            used.add(key)
    unmatched_products = []
    for code, prices in price_index.items():
        if code.casefold() in used:
            continue
        candidates = _fee_candidates(prices)
        unmatched_products.append(dict(
            old_product_code=code,
            unit_price=candidates[0]['unit_price'] if len(candidates) == 1 else None,
            factory_price=candidates[0]['factory_price'] if len(candidates) == 1 else None,
            factory_prices=candidates[0]['factory_prices'] if len(candidates) == 1 else [],
            candidates=candidates,
            status='conflict' if len(candidates) > 1 else 'priced',
        ))
    unmatched_products.sort(key=lambda row: row['old_product_code'])
    rows = []
    if selected:
        for dep, contract, uniform in targets:
            hid = uniform.get('customer_product_id')
            fee_key = '%s|%s|%s' % (dep.get('id') or '', contract.get('id') or '', uniform.get('id') or '')
            if current_fees is not None and fee_key in current_fees:
                current = current_fees[fee_key]
            else:
                current = uniform['cleaning_fee'] if 'cleaning_fee' in uniform else None
            linked = by_product.get(hid) or []
            merged = _merge_fee_prices(price_index, linked)
            candidates = _fee_candidates(merged)
            if not candidates:
                status = 'unmatched'
                unit_price = None
                factory_price = None
                factory_prices = []
            elif len(candidates) > 1:
                status = 'conflict'
                unit_price = None
                factory_price = None
                factory_prices = []
            else:
                unit_price = candidates[0]['unit_price']
                factory_price = candidates[0]['factory_price']
                factory_prices = candidates[0]['factory_prices']
                if current is None:
                    status = 'new'
                elif current == unit_price:
                    status = 'same'
                else:
                    status = 'update'
            rows.append(dict(
                department_id=dep.get('id') or '',
                department_name=dep.get('name') or '',
                contract_id=contract.get('id') or '',
                contract_name=contract.get('name') or '',
                service_type=contract.get('service_type') or '',
                uniform_id=uniform.get('id') or '',
                customer_product_id=hid if type(hid) is int else None,
                product_label=product_label(
                    data, hid if type(hid) is int else None,
                    uniform.get('display_name') or '', uniform.get('product_id'),
                ),
                current_fee=current,
                current_fee_label=format_fee(current),
                unit_price=unit_price,
                factory_price=factory_price,
                factory_prices=factory_prices,
                candidates=candidates,
                old_product_code=linked[0] if len(linked) == 1 else '',
                old_product_codes=linked,
                status=status,
                status_label=FEE_IMPORT_STATUS[status],
                initial_checked=status == 'new',
            ))
    wants_all = _preview_wants_all_codes(d)
    if wants_all:
        ledger_items = idcode.fee_ledger_items(
            ledger, '', product_names, all_codes=True,
            location_names=_location_names(stock_path, rental_path, org),
        )
    elif selected:
        ledger_items = idcode.fee_ledger_items(ledger, selected, product_names)
    else:
        ledger_items = []
    if wants_all:
        message = '' if ledger_items else '1円以上の単価1がありません。'
    elif needs_code:
        message = '旧顧客コードを選んでください。'
    elif not ledger_items:
        message = 'この旧顧客コードに、1円以上の単価1がありません。'
    else:
        message = '旧顧客コード %s の1円以上の単価です。料金の入力は上の料金表で行います。' % selected
    return dict(
        customer_id=cid,
        needs_customer_code=needs_code,
        old_customer_code=selected,
        old_customer_codes=[dict(code=code) for code in file_codes],
        suggested_customer_codes=hits,
        rows=rows,
        unmatched_products=unmatched_products if selected else [],
        ledger_items=ledger_items,
        message=message,
        deleted=ledger.get('deleted') or 0,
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
    if action == 'cleaning_fees_import_preview':
        return import_preview(c, path, d, user)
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
