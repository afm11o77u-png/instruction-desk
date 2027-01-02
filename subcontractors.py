"""下請け先（他支店・クリーニング工場）の登録。ログインは users とつなぐ。"""
from __future__ import annotations

import base64
import csv
import io
import secrets
import sqlite3

from auth import factory_login_value, log, password_hash

PERMISSION_ASSIGNED = 'assigned'
PERMISSION_SLIPS = 'slips'
PERMISSIONS = {
    PERMISSION_ASSIGNED: '割り当てた顧客の閲覧・編集あり',
    PERMISSION_SLIPS: '入荷・出荷・納品書のみ',
}
OWN_BRANCH_CODE = 'EMPIRE'
AUTH_COLUMN = '認証コード_顧客'


def normalize_auth_code(value):
    text = '' if value is None else str(value).strip()
    return text.upper()


def is_own_branch_code(value):
    code = normalize_auth_code(value)
    return code == '' or code == OWN_BRANCH_CODE


def responsible_factory(value):
    return '' if is_own_branch_code(value) else normalize_auth_code(value)


def permission_value(value):
    text = '' if value is None else str(value).strip()
    if text in PERMISSIONS:
        return text
    for key, label in PERMISSIONS.items():
        if text == label:
            return key
    raise ValueError('権限を選択してください。')


def permission_label(value):
    return PERMISSIONS.get(value, PERMISSIONS[PERMISSION_SLIPS])


def schema(c):
    c.execute(
        '''CREATE TABLE IF NOT EXISTS subcontractors(
          id INTEGER PRIMARY KEY,
          name TEXT NOT NULL DEFAULT '',
          auth_code TEXT NOT NULL,
          login TEXT NOT NULL DEFAULT '',
          user_id INTEGER,
          permission TEXT NOT NULL DEFAULT 'slips',
          active INTEGER NOT NULL DEFAULT 1,
          version INTEGER NOT NULL DEFAULT 1
        )'''
    )
    c.execute(
        'CREATE UNIQUE INDEX IF NOT EXISTS subcontractors_auth_code '
        'ON subcontractors(auth_code COLLATE NOCASE)'
    )
    migrate_factory_users(c)


def migrate_factory_users(c):
    cols = {row['name'] if isinstance(row, sqlite3.Row) else row[1] for row in c.execute('PRAGMA table_info(users)')}
    if 'factory_auth_code' not in cols:
        return
    rows = c.execute(
        "SELECT id, login, name, factory_auth_code, active FROM users "
        "WHERE TRIM(COALESCE(factory_auth_code, '')) != ''"
    ).fetchall()
    for row in rows:
        code = normalize_auth_code(row['factory_auth_code'])
        if not code or code == OWN_BRANCH_CODE:
            c.execute("UPDATE users SET factory_auth_code='' WHERE id=?", (row['id'],))
            continue
        existing = c.execute(
            'SELECT id, user_id FROM subcontractors WHERE auth_code=? COLLATE NOCASE',
            (code,),
        ).fetchone()
        login = '' if row['login'] is None else str(row['login'])
        name = '' if row['name'] is None else str(row['name'])
        if existing:
            if existing['user_id'] in (None, row['id']):
                c.execute(
                    'UPDATE subcontractors SET name=?, login=?, user_id=?, active=? WHERE id=?',
                    (name, login, row['id'], int(row['active'] or 0), existing['id']),
                )
        else:
            c.execute(
                'INSERT INTO subcontractors(name,auth_code,login,user_id,permission,active,version) '
                'VALUES(?,?,?,?,?,?,1)',
                (name, code, login, row['id'], PERMISSION_SLIPS, int(row['active'] or 0)),
            )
        if str(row['factory_auth_code'] or '') != code:
            c.execute('UPDATE users SET factory_auth_code=? WHERE id=?', (code, row['id']))


def public_row(row):
    return dict(
        id=row['id'],
        name=row['name'] or '',
        auth_code=row['auth_code'] or '',
        login=row['login'] or '',
        permission=row['permission'] or PERMISSION_SLIPS,
        permission_label=permission_label(row['permission'] or PERMISSION_SLIPS),
        active=int(row['active'] or 0),
        version=int(row['version'] or 1),
        user_id=row['user_id'],
    )


def listing(c):
    migrate_factory_users(c)
    rows = c.execute('SELECT * FROM subcontractors ORDER BY auth_code, id').fetchall()
    return [public_row(row) for row in rows]


def options(c):
    return [
        dict(id=row['id'], name=row['name'] or row['auth_code'], auth_code=row['auth_code'])
        for row in c.execute(
            'SELECT id, name, auth_code FROM subcontractors WHERE active=1 ORDER BY name, auth_code, id'
        )
    ]


def _auth_taken(c, code, exclude_id=None):
    row = c.execute(
        'SELECT id FROM subcontractors WHERE auth_code=? COLLATE NOCASE',
        (code,),
    ).fetchone()
    return bool(row) and (exclude_id is None or row['id'] != exclude_id)


def _login_taken(c, login, exclude_user_id=None):
    if not login:
        return False
    row = c.execute('SELECT id FROM users WHERE login=? COLLATE NOCASE', (login,)).fetchone()
    return bool(row) and (exclude_user_id is None or row['id'] != exclude_user_id)


def _ensure_user(c, actor, login, name, password, auth_code, active, existing_user_id=None):
    if not login:
        if existing_user_id:
            c.execute('UPDATE users SET active=0, version=version+1 WHERE id=?', (existing_user_id,))
            c.execute('DELETE FROM sessions WHERE user_id=?', (existing_user_id,))
        return existing_user_id
    display = name or login
    if existing_user_id:
        target = c.execute('SELECT * FROM users WHERE id=?', (existing_user_id,)).fetchone()
        if not target:
            existing_user_id = None
        else:
            hashed = password_hash(password) if password else None
            if hashed:
                c.execute(
                    'UPDATE users SET login=?, name=?, password=?, factory_auth_code=?, active=?, '
                    'must_change=0, version=version+1 WHERE id=?',
                    (login, display, hashed, auth_code, int(bool(active)), existing_user_id),
                )
            else:
                c.execute(
                    'UPDATE users SET login=?, name=?, factory_auth_code=?, active=?, version=version+1 WHERE id=?',
                    (login, display, auth_code, int(bool(active)), existing_user_id),
                )
            if login != target['login'] or int(bool(active)) != int(target['active'] or 0) or hashed:
                c.execute('DELETE FROM sessions WHERE user_id=?', (existing_user_id,))
            return existing_user_id
    if not password:
        raise ValueError('パスワードは12～128文字で入力してください。')
    hashed = password_hash(password)
    try:
        uid = c.execute(
            'INSERT INTO users(login,name,password,role,manage,overview,active,must_change,mark_kintai,'
            'sales_manager,factory_auth_code) VALUES(?,?,?,?,0,0,?,0,0,0,?)',
            (login, display, hashed, 'floor', int(bool(active)), auth_code),
        ).lastrowid
    except sqlite3.IntegrityError:
        raise ValueError('そのログインIDはすでに登録されています。')
    log(c, actor, '下請け先を追加', login)
    return uid


def create(c, actor, data):
    name = str(data.get('name') or '').strip()
    if len(name) > 80:
        raise ValueError('工場名を80文字以内で入力してください。')
    code = normalize_auth_code(data.get('auth_code') or data.get('factory_auth_code'))
    if not code or code == OWN_BRANCH_CODE:
        raise ValueError('認証コードを確認してください。')
    if len(code) > 80:
        raise ValueError('認証コードを確認してください。')
    if _auth_taken(c, code):
        raise ValueError('その認証コードはすでに登録されています。')
    login_raw = str(data.get('login') or '').strip()
    login = factory_login_value(login_raw) if login_raw else ''
    if login and _login_taken(c, login):
        raise ValueError('そのログインIDはすでに登録されています。')
    permission = permission_value(data.get('permission') or PERMISSION_SLIPS)
    active = 1 if data.get('active', True) not in (0, '0', False, 'false') else 0
    password = data.get('password') or ''
    user_id = _ensure_user(c, actor, login, name, password, code, active) if login else None
    try:
        ident = c.execute(
            'INSERT INTO subcontractors(name,auth_code,login,user_id,permission,active,version) '
            'VALUES(?,?,?,?,?,?,1)',
            (name, code, login, user_id, permission, active),
        ).lastrowid
    except sqlite3.IntegrityError:
        raise ValueError('その認証コードはすでに登録されています。')
    log(c, actor, '下請け先を追加', code)
    return public_row(c.execute('SELECT * FROM subcontractors WHERE id=?', (ident,)).fetchone())


def update(c, actor, data, remap_auth=None):
    ident = int(data.get('id') or 0)
    target = c.execute('SELECT * FROM subcontractors WHERE id=?', (ident,)).fetchone()
    if not target:
        raise ValueError('下請け先が見つかりません。')
    if data.get('version') != target['version']:
        raise ValueError('下請け先の情報が更新されています。一覧を開き直してください。')
    name = str(data.get('name') if 'name' in data else target['name'] or '').strip()
    if len(name) > 80:
        raise ValueError('工場名を80文字以内で入力してください。')
    prev_code = normalize_auth_code(target['auth_code'])
    if 'auth_code' in data or 'factory_auth_code' in data:
        code = normalize_auth_code(data.get('auth_code') or data.get('factory_auth_code'))
    else:
        code = prev_code
    if not code or code == OWN_BRANCH_CODE:
        raise ValueError('認証コードを確認してください。')
    if _auth_taken(c, code, ident):
        raise ValueError('その認証コードはすでに登録されています。')
    login_raw = str(data.get('login') if 'login' in data else target['login'] or '').strip()
    login = factory_login_value(login_raw) if login_raw else ''
    if login and _login_taken(c, login, target['user_id']):
        raise ValueError('そのログインIDはすでに登録されています。')
    permission = permission_value(data.get('permission') if 'permission' in data else target['permission'])
    if 'active' in data:
        active = 1 if data.get('active') not in (0, '0', False, 'false') else 0
    else:
        active = int(target['active'] or 0)
    password = data.get('password') or ''
    user_id = target['user_id']
    if login or user_id:
        user_id = _ensure_user(c, actor, login, name, password, code, active, user_id)
    c.execute(
        'UPDATE subcontractors SET name=?, auth_code=?, login=?, user_id=?, permission=?, active=?, '
        'version=version+1 WHERE id=?',
        (name, code, login, user_id, permission, active, ident),
    )
    if code != prev_code and remap_auth:
        remap_auth(prev_code, code)
    log(c, actor, '下請け先を変更', code)
    return public_row(c.execute('SELECT * FROM subcontractors WHERE id=?', (ident,)).fetchone())


def reset_password(c, actor, data):
    ident = int(data.get('id') or 0)
    target = c.execute('SELECT * FROM subcontractors WHERE id=?', (ident,)).fetchone()
    if not target:
        raise ValueError('下請け先が見つかりません。')
    if data.get('version') != target['version']:
        raise ValueError('下請け先の情報が更新されています。一覧を開き直してください。')
    if not target['login'] or not target['user_id']:
        raise ValueError('ログインIDを保存してからパスワードを再発行してください。')
    password = data.get('password') or secrets.token_urlsafe(15)
    hashed = password_hash(password)
    c.execute(
        'UPDATE users SET password=?, must_change=0, version=version+1 WHERE id=?',
        (hashed, target['user_id']),
    )
    c.execute('DELETE FROM sessions WHERE user_id=?', (target['user_id'],))
    c.execute('UPDATE subcontractors SET version=version+1 WHERE id=?', (ident,))
    log(c, actor, '下請け先のパスワードを再発行', target['login'])
    row = public_row(c.execute('SELECT * FROM subcontractors WHERE id=?', (ident,)).fetchone())
    row['temporary'] = password
    return row


def _decode_import_text(blob):
    if isinstance(blob, str):
        return blob
    data = bytes(blob or b'')
    for encoding in ('utf-8-sig', 'cp932', 'utf-8'):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode('utf-8', errors='replace')


def _header_key(value):
    return str(value or '').replace('\ufeff', '').strip()


def _auth_values_from_csv(text):
    sample = text.lstrip('\ufeff')
    if not sample.strip():
        raise ValueError('取り込むファイルを確認してください。')
    dialect = csv.excel
    try:
        dialect = csv.Sniffer().sniff(sample.splitlines()[0], delimiters=',\t')
    except csv.Error:
        dialect = csv.excel_tab if '\t' in sample.splitlines()[0] else csv.excel
    reader = csv.DictReader(io.StringIO(sample), dialect=dialect)
    if not reader.fieldnames:
        raise ValueError('取り込むファイルを確認してください。')
    headers = {_header_key(name): name for name in reader.fieldnames if name is not None}
    if AUTH_COLUMN not in headers:
        raise ValueError('取り込むファイルを確認してください。')
    return [raw.get(headers[AUTH_COLUMN], '') for raw in reader]


def _auth_values_from_xlsx(blob):
    from openpyxl import load_workbook
    book = load_workbook(io.BytesIO(blob), read_only=True, data_only=True)
    try:
        sheet = book[book.sheetnames[0]]
        values = list(sheet.iter_rows(values_only=True))
    finally:
        book.close()
    if not values:
        raise ValueError('取り込むファイルを確認してください。')
    headers = {_header_key(cell): index for index, cell in enumerate(values[0] or [])}
    if AUTH_COLUMN not in headers:
        raise ValueError('取り込むファイルを確認してください。')
    index = headers[AUTH_COLUMN]
    found = []
    for raw in values[1:]:
        cells = list(raw or [])
        found.append(cells[index] if index < len(cells) else '')
    return found


def parse_auth_import(payload):
    if isinstance(payload, dict):
        if payload.get('xlsx_base64'):
            values = _auth_values_from_xlsx(base64.b64decode(payload.get('xlsx_base64')))
        elif payload.get('csv') is not None:
            values = _auth_values_from_csv(_decode_import_text(payload.get('csv')))
        elif payload.get('text') is not None:
            values = _auth_values_from_csv(_decode_import_text(payload.get('text')))
        elif payload.get('values') is not None:
            values = payload.get('values')
        else:
            raise ValueError('取り込むファイルを確認してください。')
    elif isinstance(payload, (bytes, bytearray)):
        data = bytes(payload)
        values = _auth_values_from_xlsx(data) if data[:2] == b'PK' else _auth_values_from_csv(_decode_import_text(data))
    else:
        values = _auth_values_from_csv(_decode_import_text(payload))
    return values


def _default_excluded(code):
    if not code:
        return True
    if code == OWN_BRANCH_CODE:
        return True
    if code.endswith('-'):
        return True
    if 'TEST' in code:
        return True
    return False


def preview_import(c, payload):
    values = parse_auth_import(payload)
    grouped = {}
    for raw in values:
        original = '' if raw is None else str(raw).strip()
        key = original.upper()
        current = grouped.get(key)
        if current is None:
            grouped[key] = original
            continue
        if original == key:
            grouped[key] = original
        elif current != key and original.isupper() and not current.isupper():
            grouped[key] = original
    existing = {
        normalize_auth_code(row['auth_code'])
        for row in c.execute('SELECT auth_code FROM subcontractors')
    }
    rows = []
    for key, display in grouped.items():
        code = key
        already = code in existing
        excluded = _default_excluded(code) or already
        rows.append(dict(
            auth_code=code,
            source=display,
            excluded=excluded,
            existing=already,
        ))
    rows.sort(key=lambda row: row['auth_code'])
    return dict(rows=rows)


def import_codes(c, actor, payload):
    preview = preview_import(c, payload)
    selected = payload.get('auth_codes') if isinstance(payload, dict) else None
    if selected is None:
        chosen = [row['auth_code'] for row in preview['rows'] if not row['excluded']]
    else:
        chosen = [normalize_auth_code(item) for item in selected]
    added = []
    existing = {
        normalize_auth_code(row['auth_code'])
        for row in c.execute('SELECT auth_code FROM subcontractors')
    }
    allowed = {row['auth_code'] for row in preview['rows']}
    for code in chosen:
        if not code or code not in allowed or code in existing or is_own_branch_code(code):
            continue
        c.execute(
            'INSERT INTO subcontractors(name,auth_code,login,user_id,permission,active,version) '
            'VALUES(?,?,?,?,?,?,1)',
            ('', code, '', None, PERMISSION_SLIPS, 1),
        )
        existing.add(code)
        added.append(code)
        log(c, actor, '下請け先の認証コードを取り込み', code)
    return dict(ok=True, count=len(added), auth_codes=added)


def is_subcontractor_user(user):
    if not user:
        return False
    try:
        code = user['factory_auth_code']
    except (KeyError, IndexError, TypeError):
        return False
    return bool(normalize_auth_code(code))


FACTORY_PAGE_PATHS = {
    '/cleaning-sort',
    '/cleaning-sort/outbound',
    '/cleaning-sort/delivery-slips',
}
FACTORY_ASSET_PATHS = {
    '/cleaning-sort.js',
    '/cleaning-sort.css',
    '/cleaning-sort-delivery-slips.js',
    '/workspace-switcher.js',
    '/workspace-switcher.css',
    '/view-as.css',
    '/view-as-banner.js',
    '/logo.jpg',
    '/favicon.png',
    '/workspace-config.js',
    '/local-terms.js',
    '/fonts.css',
}
FACTORY_API_GET = {
    '/api/me',
    '/api/cleaning-sort/history',
    '/api/cleaning-sort/match',
    '/api/cleaning-sort/confirmations',
    '/api/cleaning-sort/group-inbound',
    '/api/cleaning-sort/inbound-customer',
    '/api/cleaning-sort/outbound-customer',
    '/api/cleaning-sort/outbound-compare',
    '/api/cleaning-sort/unconfirmed-inbound',
    '/api/cleaning-sort/customers',
    '/api/cleaning-sort/sites',
    '/api/cleaning-sort/departments',
    '/api/cleaning-sort/delivery-slips',
    '/api/cleaning-sort/delivery-slip',
    '/api/cleaning-sort/delivery-slip-override',
}
FACTORY_API_POST = {
    '/api/logout',
    '/api/password',
    '/api/cleaning-sort/record',
    '/api/cleaning-sort/cancel',
    '/api/cleaning-sort/confirm',
    '/api/cleaning-sort/group-inbound',
    '/api/cleaning-sort/inbound-customer',
    '/api/cleaning-sort/outbound-customer',
    '/api/cleaning-sort/delivery-slip-override',
}
FACTORY_AUTH_PATHS = {
    '/api/login',
    '/api/login-cancel',
    '/api/login-gate',
    '/api/setup',
    '/api/recover',
}


def factory_font_file(path):
    if not path.startswith('/fonts/') or not path.endswith('.woff2'):
        return False
    name = path[len('/fonts/'):]
    return bool(name) and '/' not in name and name not in ('.', '..') and '..' not in name


def factory_path_allowed(path, method='GET', must_change=False):
    if path in FACTORY_AUTH_PATHS or path in FACTORY_ASSET_PATHS:
        return True
    if method == 'GET' and factory_font_file(path):
        return True
    if path in ('/api/me', '/api/logout', '/api/password'):
        return True
    if must_change:
        return path in ('/', '/account.js', '/account.css', '/style.css', '/fonts.css', '/api/me', '/api/password', '/api/logout') or (method == 'GET' and factory_font_file(path))
    if method == 'GET':
        return path in FACTORY_PAGE_PATHS or path in FACTORY_API_GET
    return path in FACTORY_API_POST
