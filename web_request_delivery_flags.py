"""④拠点の詳細の担当下請け先・納品書複写フラグ。"""
import cleaning_sort
import subcontractors
import web_request_organizations as organizations
import web_requests as w

DENIED = '担当下請け先と納品書複写フラグは主管理者・管理者が変更してください。'


def can_edit(user):
    return bool(user) and cleaning_sort.can_manage_delivery_flags(user) and not subcontractors.is_subcontractor_user(user)


def _factories(c):
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='subcontractors'").fetchone():
        return []
    return [dict(auth_code=row['auth_code'], name=row['name']) for row in subcontractors.options(c)]


def state(c, sort_path, user, data):
    ids = [x['id'] for x in data.get('customers') or []]
    snapshot = cleaning_sort.delivery_flags_snapshot(sort_path, ids)
    editable = can_edit(user)
    factories = _factories(c)
    if not editable:
        used = {row['factory_auth_code'] for row in snapshot['companies'].values()}
        used |= {row['factory_auth_code'] for row in snapshot['customers'].values()}
        used |= {row['factory_auth_code'] for sites in snapshot['sites'].values() for row in sites.values()}
        factories = [row for row in factories if row['auth_code'] in used]
    return dict(snapshot, canEdit=editable, factories=factories)


def prepare(c, sort_path, user, d):
    if not can_edit(user):
        raise PermissionError(DENIED)
    cid = w.number(d.get('customer_id'), '顧客', 1, 2147483647)
    nid = w.text(d.get('node_id', ''), '組織', 80, True)
    node = next((n for n in organizations.read(c)['nodes'] if n['id'] == nid and n.get('customer_id') == cid), None)
    if not node or node['kind'] not in ('company', 'site'):
        raise ValueError('会社または拠点を選んでください。')
    site_id = nid if node['kind'] == 'site' else ''
    raw = d.get('deliveryFlag')
    if raw is None:
        return cid, site_id, None
    if not isinstance(raw, dict):
        raise ValueError('担当下請け先を確認してください。')
    code = raw.get('factory_auth_code', '')
    if not isinstance(code, str):
        raise ValueError('担当下請け先を確認してください。')
    factory = cleaning_sort.responsible_factory(code)
    if factory and factory not in {row['auth_code'] for row in _factories(c)}:
        current = cleaning_sort.delivery_flags_snapshot(sort_path, [cid])
        stored = current['sites'].get(str(cid), {}).get(site_id) if site_id else current['companies'].get(str(cid))
        if not stored or stored['factory_auth_code'] != factory:
            raise ValueError('担当下請け先を確認してください。')
    flag = raw.get('copy_flag')
    if isinstance(flag, bool) or str(flag) not in ('0', '1'):
        raise ValueError('納品書複写フラグを確認してください。')
    return cid, site_id, dict(factory_auth_code=factory, copy_flag=int(flag))


def save(c, stock_path, sort_path, d, user):
    cid, site_id, setting = prepare(c, sort_path, user, d)
    body = {k: v for k, v in d.items() if k != 'deliveryFlag'}
    result = w.save(c, stock_path, body, user)
    cleaning_sort.save_node_delivery_flag(sort_path, user, cid, site_id, setting)
    result['deliveryFlag'] = setting
    return result
