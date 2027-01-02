"""Customer WEB依頼 session: allowlist, scoped state, and request writes."""
import re

import customer_accounts
import web_request_entries
import web_requests

LOGIN_PATH = '/request-web-login'

GET_EXACT = {
    LOGIN_PATH,
    '/request-web-login.html',
    '/request-web-login.js',
    '/request-web-login.css',
    '/request-web',
    '/request-web.html',
    '/request-web.css',
    '/request-web.js',
    '/request-web-rental-status.js',
    '/web-request-extras.js',
    '/desk-history.js',
    '/customer-data.js',
    '/customer-directory.js',
    '/request-organizations.js',
    '/workspace-switcher.js',
    '/workspace-switcher.css',
    '/fonts.css',
    '/logo.jpg',
    '/favicon.png',
    '/mascots.png',
    '/request-building.png',
    '/api/customer-me',
    '/api/web-request/settings',
    '/api/web-request/requests',
    '/api/web-request/rental-status',
}

POST_EXACT = {
    '/api/customer-login',
    '/api/customer-logout',
    '/api/web-request/settings',
    '/api/web-request/requests',
}

PUBLIC_GET = {
    LOGIN_PATH,
    '/request-web-login.html',
    '/request-web-login.js',
    '/request-web-login.css',
    '/fonts.css',
    '/logo.jpg',
    '/favicon.png',
}

PUBLIC_POST = {
    '/api/customer-login',
}

CUSTOMER_SETTINGS_ACTIONS = {'cleaning_fees_customer'}
CUSTOMER_REQUEST_ACTIONS = {'create', 'cancel'}

STRIP_KEYS = (
    'staff', 'organizationStaff', 'departmentLibraries', 'departmentAssignments',
    'manageCommonCustomerIds', 'assignedCustomerIds', 'deliveryFlags',
)


def font_file(path):
    if not path.startswith('/fonts/'):
        return False
    name = path[len('/fonts/'):]
    return bool(name) and '/' not in name and '..' not in name and name.endswith('.woff2')


def photo_path(path):
    return bool(re.fullmatch(r'/api/web-request/product-photo/\d+', path or ''))


def path_allowed(path, method='GET', logged_in=True):
    path = (path or '').split('?')[0]
    method = (method or 'GET').upper()
    if method == 'GET' and font_file(path):
        return True
    if not logged_in:
        if method == 'GET':
            return path in PUBLIC_GET or font_file(path)
        return path in PUBLIC_POST
    if method == 'GET':
        return path in GET_EXACT or photo_path(path)
    if method == 'POST':
        return path in POST_EXACT
    return False


def dummy_user():
    return dict(id=-1, name='', role='sales', manage=0, must_change=0)


def public_state(data):
    out = dict(data)
    for key in STRIP_KEYS:
        out.pop(key, None)
    org = dict(out.get('organizations') or {})
    org['accounts'] = []
    org['customer_scopes'] = []
    org['staff_scopes'] = []
    org['request_pages'] = []
    org['staff_scope_settings'] = []
    out['organizations'] = org
    out['isAdmin'] = False
    out['customerSession'] = True
    out['previewCanRequest'] = True
    return out


def scoped_state(c, path, account):
    return public_state(web_requests.state(c, path, dummy_user(), customer_account=account))


def listing(c, path, account):
    data = web_request_entries.listing(c, path, dummy_user(), customer_account=account)
    data.pop('assignedCustomerIds', None)
    return data


def get_request(c, path, account, rid):
    return web_request_entries.get(c, path, dummy_user(), rid, customer_account=account)


def create_request(c, path, account, payload):
    return web_request_entries.create(c, path, dummy_user(), payload if isinstance(payload, dict) else {}, customer_account=account)


def cancel_request(c, path, account, payload):
    return web_request_entries.cancel(c, path, dummy_user(), payload if isinstance(payload, dict) else {}, customer_account=account)


def settings_post(c, path, account, payload):
    action = (payload or {}).get('action')
    if action not in CUSTOMER_SETTINGS_ACTIONS:
        raise PermissionError('この操作は利用できません。')
    import web_request_cleaning_fees as cleaning_fees
    node_id = payload.get('node_id') or None
    data = scoped_state(c, path, account)
    allowed_nodes = set(data.get('allowedNodeIds') or [])
    if node_id and node_id not in allowed_nodes:
        raise PermissionError('この拠点の料金表を見る権限がありません。')
    return cleaning_fees.customer_live_fees(
        c, path, dummy_user(),
        node_id=node_id,
        customer_account=account,
    )


def photo_allowed(c, path, account, product_id):
    data = scoped_state(c, path, account)
    return any(p['id'] == product_id for p in data.get('products') or [])
