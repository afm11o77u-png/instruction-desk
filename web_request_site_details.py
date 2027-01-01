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
    if action == 'bulk_site_profile':
        return bulk_site_profile(c, path, d, user, cid, data)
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


def covering_staff_ids(org, node):
    ancestors = {node['id']}
    parent = node.get('parent_id')
    byid = {n['id']: n for n in org['nodes']}
    while parent:
        ancestors.add(parent)
        parent = (byid.get(parent) or {}).get('parent_id')
    return sorted({s['user_id'] for s in org.get('staff_scopes') or [] if s.get('node_id') in ancestors})


def _company_sites(org, company):
    return [n for n in org['nodes'] if n['kind'] == 'site' and n.get('customer_id') == company.get('customer_id')]


def set_node_staff(org, node, wanted, allowed_staff):
    """①と同じ staff_scopes に、この会社／拠点の管理担当を書く。"""
    if not isinstance(wanted, list) or any(type(x) is not int for x in wanted) or len(set(wanted)) != len(wanted):
        raise ValueError('担当者を確認してください。')
    if any(uid not in allowed_staff for uid in wanted):
        raise ValueError('担当者を確認してください。')
    wanted_ids = set(wanted)
    current = set(covering_staff_ids(org, node))
    byid = {n['id']: n for n in org['nodes']}
    company = node if node['kind'] == 'company' else None
    parent = node
    while parent and parent.get('kind') != 'company':
        parent = byid.get(parent.get('parent_id'))
    company = parent
    scopes = list(org.get('staff_scopes') or [])

    for uid in sorted(current - wanted_ids):
        next_scopes = []
        for scope in scopes:
            if scope['user_id'] != uid:
                next_scopes.append(scope)
                continue
            covered = organizations.descendant_ids(org, [scope['node_id']])
            if node['id'] not in covered:
                next_scopes.append(scope)
                continue
            if scope['node_id'] == node['id']:
                continue
            # 上位の担当範囲からこの拠点だけ外す
            remain = []
            if company:
                for site in _company_sites(org, company):
                    if site['id'] != node['id'] and site['id'] in covered:
                        remain.append(site['id'])
                if node['kind'] != 'company' and organizations.personnel_enabled(org, company) and company['id'] in covered and company['id'] != node['id']:
                    remain.append(company['id'])
            for nid in remain:
                next_scopes.append(dict(user_id=uid, node_id=nid))
        scopes = next_scopes
    for uid in sorted(wanted_ids - current):
        scopes.append(dict(user_id=uid, node_id=node['id']))
    # 重複を除く
    seen = set()
    cleaned = []
    for scope in scopes:
        key = (scope['user_id'], scope['node_id'])
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(dict(user_id=scope['user_id'], node_id=scope['node_id']))
    org['staff_scopes'] = cleaned
    settings = [s for s in (org.get('staff_scope_settings') or []) if not (s.get('customer_id') == node.get('customer_id') and s.get('user_id') in (current | wanted_ids))]
    for uid in sorted(wanted_ids | current):
        settings.append(dict(user_id=uid, customer_id=node['customer_id']))
    org['staff_scope_settings'] = settings
    return covering_staff_ids(org, node)


def load(c, path, cid, data=None):
    org = organizations.read(c)
    customer = _customer_row(path, cid)
    nodes = [n for n in org['nodes'] if n.get('customer_id') == cid and n['kind'] in ('company', 'site')]
    staff = {n['id']: covering_staff_ids(org, n) for n in nodes}
    return dict(
        customer=customer,
        nodes=nodes,
        orgVersion=org['version'],
        customerUpdatedAt=customer['updatedAt'],
        staffByNode=staff,
    )


def incomplete(kind, customer, node):
    if kind == 'company':
        return not all((customer.get('customerCode') or '').strip(), (customer.get('name') or '').strip(), (customer.get('postalCode') or '').strip(), (customer.get('address') or '').strip())
    postal = (node.get('postal_code') or '').strip()
    address = (node.get('address') or '').strip()
    name = (node.get('official_name') or node.get('name') or '').strip()
    return not (name and postal and address)


def company_is_destination(org_nodes, cid):
    """会社自身が届け先か（personnel_enabled と同じ条件）。"""
    nodes = [n for n in org_nodes if n.get('customer_id') == cid]
    root = next((n for n in nodes if n['kind'] == 'company'), None)
    if not root:
        return False
    return organizations.personnel_enabled({'nodes': nodes}, root)


def _apply_site_slip_and_barcode(node, d):
    import stock
    import barcode_label_layout as bll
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
    if 'barcodeLabelLayoutSource' in d:
        source = d.get('barcodeLabelLayoutSource')
        if source == 'company':
            node.pop('barcode_label_layout', None)
        elif source == 'custom':
            layout = d.get('barcodeLabelLayout')
            normalized = bll.normalize(layout)
            if normalized is None:
                raise ValueError('バーコードラベルの設定を確認してください。')
            node['barcode_label_layout'] = normalized
        else:
            raise ValueError('バーコードラベルの指定を確認してください。')


def _apply_delivery_fields(node, d):
    if 'deliveryMethod' not in d and 'collectionDays' not in d:
        return
    method = d.get('deliveryMethod') if 'deliveryMethod' in d else node.get('delivery_method', '')
    if method is None:
        method = ''
    if method not in organizations.DELIVERY_METHODS:
        raise ValueError('配送方法を確認してください。')
    node['delivery_method'] = method
    if 'collectionDays' in d or method != '自社集配':
        days = d.get('collectionDays') or []
        if not isinstance(days, list):
            raise ValueError('集配曜日を確認してください。')
        if method != '自社集配':
            days = []
        if len(days) > len(organizations.COLLECTION_DAYS) or len(set(days)) != len(days) or any(
            x not in organizations.COLLECTION_DAYS for x in days
        ):
            raise ValueError('集配曜日を確認してください。')
        node['collection_days'] = [x for x in organizations.COLLECTION_DAYS if x in days]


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
            # tradeTypes は渡さない（契約台帳が正）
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
        if company_is_destination(org['nodes'], cid):
            _apply_delivery_fields(node, d)
        if 'staffUserIds' in d:
            set_node_staff(org, node, d.get('staffUserIds') or [], {x['id'] for x in data.get('organizationStaff', data['staff'])})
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
        _apply_site_slip_and_barcode(node, d)
        _apply_delivery_fields(node, d)
        if 'staffUserIds' in d:
            set_node_staff(org, node, d.get('staffUserIds') or [], {x['id'] for x in data.get('organizationStaff', data['staff'])})
        organizations.save(c, org, d['orgVersion'], {x['id'] for x in data['customers']}, {x['id'] for x in data.get('organizationStaff', data['staff'])}, user)
    result = load(c, path, cid)
    return result


def _delivery_label(node):
    method = (node.get('delivery_method') or '').strip()
    if not method:
        return '未設定'
    if method != '自社集配':
        return method
    days = [d for d in organizations.COLLECTION_DAYS if d in (node.get('collection_days') or [])]
    return '自社集配・' + ''.join(days) if days else '自社集配（曜日未設定）'


def bulk_site_profile(c, path, d, user, cid, data):
    """会社画面から選んだ拠点へ納品書・バーコード・配送を一括反映。confirmed 必須。"""
    import stock
    import barcode_label_layout as bll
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

    slip_action = d.get('slipAction') or 'keep'
    barcode_action = d.get('barcodeAction') or 'keep'
    delivery_action = d.get('deliveryAction') or 'keep'
    if slip_action not in ('keep', 'overwrite', 'inherit'):
        raise ValueError('納品書の形式の操作を確認してください。')
    if barcode_action not in ('keep', 'overwrite', 'inherit'):
        raise ValueError('バーコードラベルの操作を確認してください。')
    if delivery_action not in ('keep', 'overwrite'):
        raise ValueError('配送方法の操作を確認してください。')
    if slip_action == 'keep' and barcode_action == 'keep' and delivery_action == 'keep':
        raise ValueError('変える項目を選んでください。')

    overwrite_slip = None
    overwrite_barcode = None
    overwrite_method = None
    overwrite_days = None
    if slip_action == 'overwrite':
        overwrite_slip = stock.normalize_delivery_slip_format(
            d.get('deliverySlipFormat') if 'deliverySlipFormat' in d else ''
        )
        if overwrite_slip is None:
            overwrite_slip = ''
    if barcode_action == 'overwrite':
        overwrite_barcode = bll.normalize(d.get('barcodeLabelLayout'))
        if overwrite_barcode is None:
            raise ValueError('バーコードラベルの設定を確認してください。')
    if delivery_action == 'overwrite':
        overwrite_method = d.get('deliveryMethod') if d.get('deliveryMethod') is not None else ''
        if overwrite_method not in organizations.DELIVERY_METHODS:
            raise ValueError('配送方法を確認してください。')
        days = d.get('collectionDays') or []
        if not isinstance(days, list):
            raise ValueError('集配曜日を確認してください。')
        if overwrite_method != '自社集配':
            days = []
        if len(days) > len(organizations.COLLECTION_DAYS) or len(set(days)) != len(days) or any(
            x not in organizations.COLLECTION_DAYS for x in days
        ):
            raise ValueError('集配曜日を確認してください。')
        overwrite_days = [x for x in organizations.COLLECTION_DAYS if x in days]

    changed = False
    for node in sites:
        if slip_action == 'inherit':
            if 'delivery_slip_format' in node:
                node.pop('delivery_slip_format', None)
                changed = True
        elif slip_action == 'overwrite':
            before = node.get('delivery_slip_format') if 'delivery_slip_format' in node else None
            if before != overwrite_slip:
                node['delivery_slip_format'] = overwrite_slip
                changed = True
        if barcode_action == 'inherit':
            if 'barcode_label_layout' in node:
                node.pop('barcode_label_layout', None)
                changed = True
        elif barcode_action == 'overwrite':
            before = node.get('barcode_label_layout') if 'barcode_label_layout' in node else None
            if before != overwrite_barcode:
                node['barcode_label_layout'] = overwrite_barcode
                changed = True
        if delivery_action == 'overwrite':
            before_m = node.get('delivery_method', '') or ''
            before_d = [x for x in organizations.COLLECTION_DAYS if x in (node.get('collection_days') or [])] if before_m == '自社集配' else []
            if before_m != overwrite_method or before_d != overwrite_days:
                node['delivery_method'] = overwrite_method
                node['collection_days'] = list(overwrite_days)
                changed = True

    if not changed:
        raise ValueError('今の値と違いがないため、保存しません。')

    organizations.save(
        c, org, d['orgVersion'],
        {x['id'] for x in data['customers']},
        {x['id'] for x in data.get('organizationStaff', data['staff'])},
        user,
    )
    return load(c, path, cid)


# Keep helper names imported by tests if needed
__all__ = ['handle', 'load', 'save', 'incomplete', 'bulk_site_profile', 'company_is_destination']
