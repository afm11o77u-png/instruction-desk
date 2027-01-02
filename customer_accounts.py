"""Customer credentials prepared separately from staff login and WEB requests."""
import json
import re
import sqlite3
import time
from contextlib import closing
from http.cookies import SimpleCookie

from auth import SESSION_IDLE_SECONDS, SESSION_REFRESH_SECONDS, digest, password_hash, verify, log
import secrets

COOKIE = 'desk_customer_session'
LOGIN_ERROR = 'ログインIDまたはパスワードが違うか、利用停止されています。'


def schema(c):
    c.execute('''CREATE TABLE IF NOT EXISTS customer_accounts (
        id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE COLLATE NOCASE,
        name TEXT NOT NULL, customer_id INTEGER NOT NULL, notification_email TEXT NOT NULL DEFAULT '',
        password TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, version INTEGER NOT NULL DEFAULT 1,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
    cols = {r['name'] for r in c.execute('PRAGMA table_info(customer_accounts)')}
    if 'scope_all' not in cols:
        c.execute('ALTER TABLE customer_accounts ADD COLUMN scope_all INTEGER NOT NULL DEFAULT 1')
    c.execute('''CREATE TABLE IF NOT EXISTS customer_account_sites (
        account_id INTEGER NOT NULL, node_id TEXT NOT NULL,
        PRIMARY KEY(account_id, node_id))''')
    c.execute('''CREATE TABLE IF NOT EXISTS customer_sessions (
        token TEXT PRIMARY KEY, account_id INTEGER NOT NULL, expires REAL NOT NULL)''')


def customers(path):
    with closing(sqlite3.connect(f'{path.as_uri()}?mode=ro', uri=True)) as s:
        return [dict(id=r[0], name=r[1]) for r in s.execute('SELECT id,name FROM customers WHERE active=1 ORDER BY name')]


def _org_nodes(c):
    try:
        row = c.execute('SELECT payload FROM web_request_org_settings WHERE id=1').fetchone()
    except sqlite3.Error:
        return []
    if not row:
        return []
    try:
        payload = json.loads(row['payload'] if isinstance(row, sqlite3.Row) else row[0])
    except (TypeError, ValueError, KeyError):
        return []
    return [n for n in payload.get('nodes') or [] if isinstance(n, dict)]


def sites_for_state(c):
    sites = []
    for n in _org_nodes(c):
        if n.get('kind') == 'site' and n.get('customer_id') is not None and n.get('id'):
            sites.append(dict(id=str(n['id']), name=n.get('name') or '', customer_id=int(n['customer_id'])))
    sites.sort(key=lambda x: (x['customer_id'], x['name'], x['id']))
    return sites


def _account_sites(c, account_id):
    return [r['node_id'] for r in c.execute(
        'SELECT node_id FROM customer_account_sites WHERE account_id=? ORDER BY node_id', (account_id,))]


def _scope_all(row):
    try:
        return int(row['scope_all']) != 0
    except (KeyError, IndexError, TypeError):
        return True


def public_account(c, row):
    data = dict(
        id=row['id'], email=row['email'], name=row['name'], customer_id=row['customer_id'],
        notification_email=row['notification_email'], active=row['active'], version=row['version'],
        updated_at=row['updated_at'], scope_all=_scope_all(row),
        site_ids=[] if _scope_all(row) else _account_sites(c, row['id']),
    )
    return data


def state(c, path):
    schema(c)
    accounts = [public_account(c, r) for r in c.execute(
        'SELECT id,email,name,customer_id,notification_email,active,version,updated_at,scope_all FROM customer_accounts ORDER BY id DESC')]
    return {'customers': customers(path), 'sites': sites_for_state(c), 'accounts': accounts}


def email(value, optional=False):
    value = str(value or '').strip().lower()
    if optional and not value: return ''
    if len(value)>254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', value):
        raise ValueError('メールアドレスを確認してください。')
    return value


def _parse_scope(c, customer, d):
    sites = [s for s in sites_for_state(c) if s['customer_id'] == customer]
    site_ids = {s['id'] for s in sites}
    if not sites:
        return 1, []
    raw_all = d.get('scope_all')
    if raw_all is True or raw_all == 1 or raw_all == '1':
        return 1, []
    chosen = d.get('site_ids')
    if not isinstance(chosen, list):
        raise ValueError('見られる拠点を選んでください。')
    picked = []
    for item in chosen:
        node = str(item or '').strip()
        if not node:
            continue
        if node not in site_ids:
            raise ValueError('この会社の拠点を選んでください。')
        if node not in picked:
            picked.append(node)
    if not picked:
        raise ValueError('見られる拠点を1つ以上選んでください。')
    return 0, picked


def _replace_sites(c, account_id, site_ids):
    c.execute('DELETE FROM customer_account_sites WHERE account_id=?', (account_id,))
    for node in site_ids:
        c.execute('INSERT INTO customer_account_sites(account_id, node_id) VALUES(?,?)', (account_id, node))


def save(c, path, d, actor):
    schema(c)
    action=d.get('action')
    if action not in ('create','update','reset'): raise ValueError('操作を確認してください。')
    uid=int(d.get('id') or 0)
    old=c.execute('SELECT * FROM customer_accounts WHERE id=?',(uid,)).fetchone()
    if action!='create' and (not old or old['version']!=int(d.get('version') or 0)):
        raise ValueError('他の操作で更新されています。再読み込みしてください。')
    if action=='reset':
        hashed=password_hash(d.get('password'))
        c.execute('UPDATE customer_accounts SET password=?,version=version+1,updated_at=CURRENT_TIMESTAMP WHERE id=?',(hashed,uid))
        c.execute('DELETE FROM customer_sessions WHERE account_id=?', (uid,))
    else:
        address=email(d.get('email')); notification=email(d.get('notification_email'),True)
        name=str(d.get('name') or '').strip(); customer=int(d.get('customer_id') or 0)
        if not name or len(name)>80: raise ValueError('担当者名を80文字以内で入力してください。')
        if customer not in {x['id'] for x in customers(path)}: raise ValueError('有効な顧客を選んでください。')
        active=1 if d.get('active') is True else 0
        scope_all, site_ids = _parse_scope(c, customer, d)
        if action=='create':
            hashed=password_hash(d.get('password'))
            uid=c.execute('INSERT INTO customer_accounts(email,name,customer_id,notification_email,password,active,scope_all) VALUES(?,?,?,?,?,?,?)',
                (address,name,customer,notification,hashed,active,scope_all)).lastrowid
        else:
            c.execute('UPDATE customer_accounts SET email=?,name=?,customer_id=?,notification_email=?,active=?,scope_all=?,version=version+1,updated_at=CURRENT_TIMESTAMP WHERE id=?',
                (address,name,customer,notification,active,scope_all,uid))
            if not active or (old and (old['customer_id'] != customer or old['email'] != address)):
                c.execute('DELETE FROM customer_sessions WHERE account_id=?', (uid,))
        _replace_sites(c, uid, site_ids)
    log(c,actor,{'create':'顧客ID作成','update':'顧客ID更新','reset':'顧客パスワード再設定'}[action],str(uid))
    return {'ok':True,'id':uid}


def allowed_node_ids(c, account, org=None):
    """Return node ids this account may see. scope_all includes sites added later."""
    schema(c)
    cid = int(account['customer_id'])
    nodes = (org or {}).get('nodes') if org else _org_nodes(c)
    company_nodes = [n for n in nodes if n.get('customer_id') == cid]
    if _scope_all(account):
        return {n['id'] for n in company_nodes if n.get('id')}
    picked = set(_account_sites(c, account['id']))
    site_ids = {n['id'] for n in company_nodes if n.get('kind') == 'site'}
    return {nid for nid in picked if nid in site_ids}


def session_cookie(token):
    return f'{COOKIE}={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={SESSION_IDLE_SECONDS}'


def clear_cookie():
    return f'{COOKIE}=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0'


def _cookie_token(handler):
    try:
        cookie = SimpleCookie(handler.headers.get('Cookie', ''))
        return cookie[COOKIE].value
    except (KeyError, Exception):
        return None


def session_account(handler, c):
    schema(c)
    token = _cookie_token(handler)
    if not token:
        return None
    now = time.time()
    row = c.execute(
        '''SELECT a.*, s.expires AS session_expires FROM customer_sessions s
           JOIN customer_accounts a ON a.id=s.account_id
           WHERE s.token=? AND s.expires>? AND a.active=1''',
        (digest(token), now),
    ).fetchone()
    if not row:
        return None
    if row['session_expires'] < now + SESSION_IDLE_SECONDS - SESSION_REFRESH_SECONDS:
        c.execute('UPDATE customer_sessions SET expires=? WHERE token=?', (now + SESSION_IDLE_SECONDS, digest(token)))
        c.commit()
        if not getattr(handler, 'cookie', None):
            handler.cookie = session_cookie(token)
    return row


def new_session(handler, c, account_id):
    token = secrets.token_urlsafe(32)
    c.execute('DELETE FROM customer_sessions WHERE expires<=?', (time.time(),))
    c.execute(
        'INSERT INTO customer_sessions(token,account_id,expires) VALUES(?,?,?)',
        (digest(token), account_id, time.time() + SESSION_IDLE_SECONDS),
    )
    handler.cookie = [session_cookie(token), 'desk_session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0',
                      'desk_gate=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0']


def login(handler, c, d):
    schema(c)
    from auth import limited, failure
    key = 'customer-login:' + handler.client_address[0]
    if limited(c, key):
        return 429, {'error': '試行回数が上限に達しました。5分待ってからやり直してください。'}
    address = str(d.get('login') or d.get('email') or '').strip().lower()[:254]
    password = d.get('password', '')
    row = c.execute('SELECT * FROM customer_accounts WHERE email=?', (address,)).fetchone() if address else None
    ok = False
    if row and row['active']:
        try:
            ok = verify(password, row['password'])
        except (ValueError, TypeError):
            ok = False
    if not ok:
        failure(c, key)
        return 401, {'error': LOGIN_ERROR}
    c.execute('DELETE FROM auth_attempts WHERE key=?', (key,))
    new_session(handler, c, row['id'])
    log(c, {'id': None, 'name': row['name'], 'login': row['email']}, '顧客ログイン', row['email'])
    return 200, public_session(row)


def logout(handler, c):
    token = _cookie_token(handler)
    if token:
        c.execute('DELETE FROM customer_sessions WHERE token=?', (digest(token),))
    handler.cookie = clear_cookie()
    return 200, {'ok': True}


def public_session(account):
    return {
        'customerSession': True,
        'id': account['id'],
        'name': account['name'],
        'email': account['email'],
        'customer_id': account['customer_id'],
        'scope_all': _scope_all(account),
    }
