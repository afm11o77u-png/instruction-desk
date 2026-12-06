"""Company and site contact details, plus customer codes, for 顧客・契約管理."""
from contextlib import closing
from pathlib import Path
import sys
import web_requests as w
import web_request_organizations as organizations
import web_request_site_profile as site_profile

_STOCK = Path(__file__).resolve().parent / 'stock-desk'
if str(_STOCK) not in sys.path:
    sys.path.insert(0, str(_STOCK))


KEY_COMPANY_FIELDS = ('customerCode', 'name', 'postalCode', 'address')
KEY_SITE_FIELDS = ('name', 'postalCode', 'address')


def handle(c, path, d, user):
    if not organizations.admin(user):
        raise PermissionError('拠点の詳細は管理者が編集してください。')
    cid = w.number(d.get('customer_id'), '顧客', 1, 2147483647)
    data = w.state(c, path, user)
    if cid not in {x['id'] for x in data['customers']}:
        raise PermissionError('この会社の詳細を変更する権限がありません。')
    action = d.get('action')
    if action == 'load_site_details':
        return load(c, path, cid, data)
    if action == 'bulk_site_trade_slip':
        return bulk_site_trade_slip(c, path, d, user, cid, data)
    return save(c, path, d, user, cid, data)


def _customer_row(path, cid):
    import stock
    with closing(stock.connect(path)) as s, s:
        stock.ensure_customer_profile_columns(s)
        row = s.execute('SELECT * FROM customers WHERE id=?', (cid,)).fetchone()
        if not row:
            raise ValueError('顧客が見つかりません。')
        profile = stock.customer_row(s, cid)
        profile['updatedAt'] = row['updated_at']
        return profile


def load(c, path, cid, data=None):
    org = organizations.read(c)
    customer = _customer_row(path, cid)
    nodes = [n for n in org['nodes'] if n.get('customer_id') == cid and n['kind'] in ('company', 'site')]
    return dict(
        customer=customer,
        nodes=nodes,
        orgVersion=org['version'],
        customerUpdatedAt=customer['updatedAt'],
    )


def incomplete(kind, customer, node):
    if kind == 'company':
        return not all((customer.get('customerCode') or '').strip(), (customer.get('name') or '').strip(), (customer.get('postalCode') or '').strip(), (customer.get('address') or '').strip())
    postal = (node.get('postal_code') or '').strip()
    address = (node.get('address') or '').strip()
    name = (node.get('official_name') or node.get('name') or '').strip()
    return not (name and postal and address)


def _apply_site_trade_slip(node, d):
    import stock
    if 'tradeTypesSource' in d:
        source = d.get('tradeTypesSource')
        if source == 'company':
            node.pop('trade_types', None)
        elif source == 'custom':
            stored = stock.normalize_trade_types(d.get('tradeTypes') if 'tradeTypes' in d else [])
            if stored is None:
                stored = ''
            node['trade_types'] = stock.parse_trade_types(stored)
        else:
            raise ValueError('取引の種類の指定を確認してください。')
    if 'deliverySlipFormatSource' in d:
        source = d.get('deliverySlipFormatSource')
        if source == 'company':
            node.pop('delivery_slip_format', None)
        elif source == 'custom':
            value = stock.normalize_delivery_slip_format(
                d.get('deliverySlipFormat') if 'deliverySlipFormat' in d else ''
            )
            if value is None:
                value = ''
            node['delivery_slip_format'] = value
        else:
            raise ValueError('納品書の形式の指定を確認してください。')


def save(c, path, d, user, cid, data):
    import stock
    org = organizations.read(c)
    nid = w.text(d.get('node_id', ''), '組織', 80, True)
    node = next((n for n in org['nodes'] if n['id'] == nid and n.get('customer_id') == cid), None)
    if not node or node['kind'] not in ('company', 'site'):
        raise ValueError('会社または拠点を選んでください。')
    if type(d.get('orgVersion')) is not int or d['orgVersion'] != org['version']:
        raise ValueError('組織構成が更新されています。再読込してください。')
    official = w.text(d.get('officialName', ''), '正式名称', 100, True)
    kana = w.text(d.get('kana', ''), 'フリガナ', 80)
    postal = w.text(d.get('postalCode', ''), '郵便番号', 20)
    address = w.text(d.get('address', ''), '住所', 200)
    phone = w.text(d.get('phone', ''), '電話', 40)
    fax = w.text(d.get('fax', ''), 'FAX', 40)
    contact = w.text(d.get('contact', ''), '先方担当者', 80)
    email = w.text(d.get('email', ''), 'メール', 120)
    memo = w.text(d.get('memo', ''), 'メモ', 2000)

    if node['kind'] == 'company':
        with closing(stock.connect(path)) as s, s:
            s.execute('BEGIN IMMEDIATE')
            stock.ensure_customer_profile_columns(s)
            current = s.execute('SELECT updated_at FROM customers WHERE id=?', (cid,)).fetchone()
            if not current:
                raise ValueError('顧客が見つかりません。')
            if d.get('customerUpdatedAt') != current['updated_at']:
                raise ValueError('別の画面で変更されています。再読込してください。')
            body = dict(
                id=cid,
                name=official,
                kana=kana,
                address=address,
                phone=phone,
                contact=contact,
                postalCode=postal,
                fax=fax,
                email=email,
                memo=memo,
                updatedAt=current['updated_at'],
            )
            if 'customerCode' in d:
                body['customerCode'] = d.get('customerCode')
            if 'tradeTypes' in d:
                body['tradeTypes'] = d.get('tradeTypes')
            if 'counterpartyCode' in d:
                body['counterpartyCode'] = d.get('counterpartyCode')
            if 'deliverySlipFormat' in d:
                body['deliverySlipFormat'] = d.get('deliverySlipFormat')
            if 'deliverySlipNote' in d:
                body['deliverySlipNote'] = d.get('deliverySlipNote')
            if 'barcodeLabelLayout' in d:
                body['barcodeLabelLayout'] = d.get('barcodeLabelLayout')
            stock.save_customer(s, body)
        node['name'] = official
        node['official_name'] = official
        node['kana'] = kana
        node['postal_code'] = postal
        node['address'] = address
        node['phone'] = phone
        node['fax'] = fax
        node['contact'] = contact
        node['email'] = email
        node['memo'] = memo
        if 'deliveryMethod' in d:
            node['delivery_method'] = d.get('deliveryMethod') if d.get('deliveryMethod') is not None else ''
        if 'collectionDays' in d:
            days = d.get('collectionDays') or []
            if not isinstance(days, list):
                raise ValueError('集配曜日を確認してください。')
            node['collection_days'] = days
        organizations.save(c, org, d['orgVersion'], {x['id'] for x in data['customers']}, {x['id'] for x in data.get('organizationStaff', data['staff'])}, user)
    else:
        node['name'] = official
        node['official_name'] = official
        node['kana'] = kana
        node['postal_code'] = postal
        node['address'] = address
        node['phone'] = phone
        node['fax'] = fax
        node['contact'] = contact
        node['email'] = email
        node['memo'] = memo
        _apply_site_trade_slip(node, d)
        organizations.save(c, org, d['orgVersion'], {x['id'] for x in data['customers']}, {x['id'] for x in data.get('organizationStaff', data['staff'])}, user)
    return load(c, path, cid)


def bulk_site_trade_slip(c, path, d, user, cid, data):
    """会社画面から、選んだ拠点の取引・納品書形式を一括更新する。confirmed 必須。"""
    import stock
    if not d.get('confirmed'):
        raise ValueError('内容を確認してから実行してください。')
    org = organizations.read(c)
    if type(d.get('orgVersion')) is not int or d['orgVersion'] != org['version']:
        raise ValueError('組織構成が更新されています。再読込してください。')
    site_ids = d.get('siteIds')
    if not isinstance(site_ids, list) or not site_ids:
        raise ValueError('反映する拠点を選んでください。')
    if len(site_ids) > 500 or len(set(site_ids)) != len(site_ids) or any(not isinstance(x, str) or not x for x in site_ids):
        raise ValueError('反映する拠点を確認してください。')
    sites = [n for n in org['nodes'] if n.get('customer_id') == cid and n['kind'] == 'site' and n['id'] in set(site_ids)]
    if len(sites) != len(site_ids):
        raise ValueError('反映する拠点を確認してください。')

    trade_action = d.get('tradeAction') or 'keep'
    slip_action = d.get('slipAction') or 'keep'
    if trade_action not in ('keep', 'overwrite', 'inherit'):
        raise ValueError('取引の種類の操作を確認してください。')
    if slip_action not in ('keep', 'overwrite', 'inherit'):
        raise ValueError('納品書の形式の操作を確認してください。')
    if trade_action == 'keep' and slip_action == 'keep':
        raise ValueError('変える項目を選んでください。')

    overwrite_trades = None
    overwrite_slip = None
    if trade_action == 'overwrite':
        stored = stock.normalize_trade_types(d.get('tradeTypes') if 'tradeTypes' in d else [])
        if stored is None:
            stored = ''
        overwrite_trades = stock.parse_trade_types(stored)
    if slip_action == 'overwrite':
        overwrite_slip = stock.normalize_delivery_slip_format(
            d.get('deliverySlipFormat') if 'deliverySlipFormat' in d else ''
        )
        if overwrite_slip is None:
            overwrite_slip = ''

    customer = _customer_row(path, cid)
    changed = False
    for node in sites:
        if trade_action == 'inherit':
            if 'trade_types' in node:
                node.pop('trade_types', None)
                changed = True
        elif trade_action == 'overwrite':
            before = node.get('trade_types') if 'trade_types' in node else None
            if before != overwrite_trades:
                node['trade_types'] = list(overwrite_trades)
                changed = True
        if slip_action == 'inherit':
            if 'delivery_slip_format' in node:
                node.pop('delivery_slip_format', None)
                changed = True
        elif slip_action == 'overwrite':
            before = node.get('delivery_slip_format') if 'delivery_slip_format' in node else None
            if before != overwrite_slip:
                node['delivery_slip_format'] = overwrite_slip
                changed = True

    if not changed:
        raise ValueError('今の値と違いがないため、保存しません。')

    organizations.save(
        c, org, d['orgVersion'],
        {x['id'] for x in data['customers']},
        {x['id'] for x in data.get('organizationStaff', data['staff'])},
        user,
    )
    # customers 行は触らない
    _ = customer
    return load(c, path, cid)


# Keep helper names imported by tests if needed
__all__ = ['handle', 'load', 'save', 'incomplete', 'bulk_site_trade_slip']
