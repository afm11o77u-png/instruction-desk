"""顧客×商品ハンドル単位の共通商品表示名。ユニフォーム管理とWEB依頼で共有する。
在庫DBは読み取り専用のため、指示書DBに保存する。"""
from datetime import datetime

MAX_NAME = 100


def schema(c):
    c.execute('''CREATE TABLE IF NOT EXISTS customer_product_display_names (
      customer_id INTEGER NOT NULL,
      customer_product_id INTEGER NOT NULL,
      display_name TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      PRIMARY KEY (customer_id, customer_product_id)
    )''')


def clean_name(value):
    if value is None:
        return ''
    if not isinstance(value, str):
        raise ValueError(f'表示名は{MAX_NAME}文字以内で入力してください。')
    name = ' '.join(value.split())
    if len(name) > MAX_NAME:
        raise ValueError(f'表示名は{MAX_NAME}文字以内で入力してください。')
    return name


def resolve_name(shared_name, contract_display_name, product_display_name, stock_name):
    """共通表示名 → 契約別表示名 → 全顧客共通WEB表示名 → 在庫商品名。"""
    for value in (shared_name, contract_display_name, product_display_name, stock_name):
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ''


def _as_customer_ids(customer_id_or_ids):
    if customer_id_or_ids is None:
        return None
    if isinstance(customer_id_or_ids, (list, tuple, set)):
        ids = []
        for item in customer_id_or_ids:
            if type(item) is int:
                ids.append(item)
            elif isinstance(item, str) and item.isdigit():
                ids.append(int(item))
        return ids
    if type(customer_id_or_ids) is int:
        return [customer_id_or_ids]
    if isinstance(customer_id_or_ids, str) and customer_id_or_ids.isdigit():
        return [int(customer_id_or_ids)]
    raise ValueError('顧客を確認してください。')


def read_map(c, customer_id_or_ids=None):
    """顧客ID（または顧客ID一覧）から {customer_product_id: display_name} を返す。

    顧客IDが1件ならフラットなマップ、一覧なら {customer_id: {customer_product_id: display_name}}。
    """
    schema(c)
    ids = _as_customer_ids(customer_id_or_ids)
    if ids is not None and not ids:
        return {} if not isinstance(customer_id_or_ids, (list, tuple, set)) else {}
    rows = c.execute(
        'SELECT customer_id, customer_product_id, display_name FROM customer_product_display_names'
    ).fetchall()
    keep = set(ids) if ids is not None else None
    nested = {}
    for row in rows:
        cid = int(row[0])
        hid = int(row[1])
        name = str(row[2] or '').strip()
        if not name:
            continue
        if keep is not None and cid not in keep:
            continue
        nested.setdefault(cid, {})[hid] = name
    if isinstance(customer_id_or_ids, (list, tuple, set)) or customer_id_or_ids is None:
        return {str(cid): {str(hid): name for hid, name in names.items()} for cid, names in nested.items()}
    only = ids[0]
    return {str(hid): name for hid, name in (nested.get(only) or {}).items()}


def read_nested(c, customer_ids=None):
    """常に {customer_id: {customer_product_id: display_name}} で返す。キーは文字列。"""
    if customer_ids is None:
        return read_map(c, None)
    if isinstance(customer_ids, (list, tuple, set)):
        return read_map(c, list(customer_ids))
    flat = read_map(c, customer_ids)
    cid = int(customer_ids)
    return {str(cid): flat} if flat else {}


def lookup(maps, customer_id, customer_product_id):
    """catalog のネスト／フラットどちらでも共通表示名を引く。"""
    if not maps or not customer_product_id:
        return ''
    hid = str(int(customer_product_id))
    if customer_id not in (None, ''):
        bucket = maps.get(str(int(customer_id)))
        if bucket is None:
            bucket = maps.get(int(customer_id))
        if isinstance(bucket, dict):
            value = bucket.get(hid)
            if value is None:
                value = bucket.get(int(customer_product_id))
            return str(value or '').strip()
    value = maps.get(hid)
    if value is None:
        value = maps.get(int(customer_product_id))
    if isinstance(value, dict):
        return ''
    return str(value or '').strip()


def save_map(c, customer_id, names):
    """顧客ID＋{customer_product_id: display_name} を保存する。空文字は削除して未設定にする。"""
    schema(c)
    if type(customer_id) is not int:
        if isinstance(customer_id, str) and customer_id.isdigit():
            customer_id = int(customer_id)
        else:
            raise ValueError('顧客を確認してください。')
    if not isinstance(names, dict):
        raise ValueError('表示名を確認してください。')
    now = datetime.now().isoformat(timespec='seconds')
    for raw_hid, raw_name in names.items():
        try:
            hid = int(raw_hid)
        except (TypeError, ValueError) as e:
            raise ValueError('商品ハンドルを確認してください。') from e
        if hid <= 0:
            continue
        name = clean_name(raw_name if raw_name is not None else '')
        if not name:
            c.execute(
                'DELETE FROM customer_product_display_names WHERE customer_id=? AND customer_product_id=?',
                (customer_id, hid),
            )
            continue
        c.execute(
            '''INSERT INTO customer_product_display_names(customer_id, customer_product_id, display_name, updated_at)
               VALUES(?,?,?,?)
               ON CONFLICT(customer_id, customer_product_id) DO UPDATE SET
                 display_name=excluded.display_name,
                 updated_at=excluded.updated_at''',
            (customer_id, hid, name, now),
        )
    return read_map(c, customer_id)


def save_nested(c, nested):
    """{customer_id: {customer_product_id: display_name}} をまとめて保存する。"""
    if not nested:
        return {}
    if not isinstance(nested, dict):
        raise ValueError('表示名を確認してください。')
    out = {}
    for raw_cid, names in nested.items():
        try:
            cid = int(raw_cid)
        except (TypeError, ValueError) as e:
            raise ValueError('顧客を確認してください。') from e
        out[str(cid)] = save_map(c, cid, names or {})
    return out


def _shared_name_of(names, hid):
    if hid in (None, '', 0) or not names:
        return ''
    try:
        key = str(int(hid))
    except (TypeError, ValueError):
        return ''
    shared = names.get(key)
    if shared is None:
        shared = names.get(int(hid)) if str(hid).isdigit() else None
    return shared.strip() if isinstance(shared, str) else ''


def fill_empty_uniform_names(cfg, names):
    """uniforms[].display_name が空欄のときだけ共通表示名を補完する。既存入力は残す。"""
    if not isinstance(cfg, dict) or not names:
        return cfg
    def fill_contract(contract):
        if not isinstance(contract, dict):
            return
        for uniform in contract.get('uniforms') or []:
            if not isinstance(uniform, dict):
                continue
            current = uniform.get('display_name')
            if isinstance(current, str) and current.strip():
                continue
            shared = _shared_name_of(names, uniform.get('customer_product_id'))
            if shared:
                uniform['display_name'] = shared
    for contract in cfg.get('company_contracts') or []:
        fill_contract(contract)
    for dep in cfg.get('departments') or []:
        if not isinstance(dep, dict):
            continue
        for contract in dep.get('contracts') or []:
            fill_contract(contract)
    return cfg


def apply_shared_uniform_names(cfg, names):
    """共通表示名がある制服は、既存の display_name があってもレスポンス上で上書きする。"""
    if not isinstance(cfg, dict) or not names:
        return cfg
    def apply_contract(contract):
        if not isinstance(contract, dict):
            return
        for uniform in contract.get('uniforms') or []:
            if not isinstance(uniform, dict):
                continue
            shared = _shared_name_of(names, uniform.get('customer_product_id'))
            if shared:
                uniform['display_name'] = shared
    for contract in cfg.get('company_contracts') or []:
        apply_contract(contract)
    for dep in cfg.get('departments') or []:
        if not isinstance(dep, dict):
            continue
        for contract in dep.get('contracts') or []:
            apply_contract(contract)
    return cfg


def save_customer_request(c, user, d, handles):
    """③の表示名保存。customer_id と display_name があるとき顧客別共通表示名へ書く。"""
    # session_user() は sqlite3.Row を返す。Row には .get がないので辞書に揃える。
    u = dict(user) if user is not None else {}
    if not (u.get('role') == 'owner' or u.get('manage')):
        raise PermissionError('表示名・写真の設定は主管理者・管理者が行ってください。')
    raw_cid = d.get('customer_id')
    if type(raw_cid) is int:
        cid = raw_cid
    elif isinstance(raw_cid, str) and raw_cid.isdigit():
        cid = int(raw_cid)
    else:
        raise ValueError('会社を選んでください。')
    name = clean_name(d.get('display_name'))
    customer_handles = [h for h in (handles or []) if h.get('customer_id') == cid]
    hid = d.get('customer_product_id')
    pid = d.get('product_id')
    if hid not in (None, ''):
        try:
            hid = int(hid)
        except (TypeError, ValueError) as e:
            raise ValueError('商品ハンドルを確認してください。') from e
        if not any(h.get('id') == hid for h in customer_handles):
            raise ValueError('この顧客の制服を選んでください。')
        targets = [hid]
    elif pid not in (None, ''):
        try:
            pid = int(pid)
        except (TypeError, ValueError) as e:
            raise ValueError('商品を選んでください。') from e
        targets = [h['id'] for h in customer_handles if h.get('product_id') == pid]
        if not targets:
            raise ValueError('この顧客の制服を選んでください。')
    else:
        raise ValueError('商品を選んでください。')
    save_map(c, cid, {target: name for target in targets})
    c.commit()
    nested = read_nested(c, cid)
    if str(cid) not in nested:
        nested[str(cid)] = {}
    return nested
