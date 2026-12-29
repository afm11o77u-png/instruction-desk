"""管理者＝主管理者相当（管理メニュー除く）と、主管理者の表示確認モード。"""
from __future__ import annotations

import sqlite3
import time
import unittest
from pathlib import Path

import auth
import kintai
import name_source
import shipping


ROOT = Path(__file__).resolve().parents[1]


class H:
    def __init__(self, path='/api/shipments', user=None, headers=None, cookie=''):
        self.path = path
        self.user = user or dict(id=1, name='主管理者', login='o@example.com', role='owner', manage=1, overview=1, must_change=0)
        self.headers = headers or {}
        if cookie:
            self.headers = dict(self.headers)
            self.headers['Cookie'] = cookie
        self.real_user = self.user
        self.view_as = None


def row(**kw):
    c = sqlite3.connect(':memory:')
    c.row_factory = sqlite3.Row
    cols = ','.join(f'? AS {k}' for k in kw)
    return c.execute(f'SELECT {cols}', tuple(kw.values())).fetchone()


def prep_db():
    c = sqlite3.connect(':memory:')
    c.row_factory = sqlite3.Row
    c.execute('CREATE TABLE history (id INTEGER PRIMARY KEY)')
    auth.schema(c)
    owner_hash = auth.password_hash('password12345')
    c.execute(
        "INSERT INTO users(login,name,password,role,manage,overview,active,must_change) VALUES(?,?,?,'owner',1,1,1,0)",
        ('o@example.com', '主管理者', owner_hash),
    )
    c.execute(
        "INSERT INTO users(login,name,password,role,manage,overview,active,must_change) VALUES(?,?,?,'sales',1,1,1,0)",
        ('a@example.com', '管理者', owner_hash),
    )
    c.execute(
        "INSERT INTO users(login,name,password,role,manage,overview,active,must_change) VALUES(?,?,?,'sales',0,0,1,0)",
        ('s@example.com', '営業', owner_hash),
    )
    c.commit()
    return c


def make_session(c, user_id, view_as=''):
    token = 'tok-' + str(user_id) + '-' + (view_as or 'none')
    c.execute(
        'INSERT INTO sessions(token,user_id,expires,view_as) VALUES(?,?,?,?)',
        (auth.digest(token), user_id, time.time() + 3600, view_as),
    )
    c.commit()
    return f'desk_session={token}'


class AdminOwnerPowerTest(unittest.TestCase):
    def test_admin_can_edit_shipment_like_owner(self):
        c = sqlite3.connect(':memory:')
        c.row_factory = sqlite3.Row
        shipping.schema(c)
        admin = H('/api/shipment-list', dict(id=2, name='管理者', login='a@example.com', role='sales', manage=1, overview=1, must_change=0))
        status, created = shipping.create(admin, c, dict(customer='ダミー顧客', weekday='火・金'))
        self.assertEqual(status, 200)
        self.assertEqual(created['customer'], 'ダミー顧客')
        staff = H('/api/shipment-list', dict(id=3, name='営業', login='s@example.com', role='sales', manage=0, overview=0, must_change=0))
        self.assertEqual(shipping.create(staff, c, dict(customer='別顧客', weekday='月・木'))[0], 403)

    def test_admin_cannot_use_repair_menu_api(self):
        import repair
        admin = dict(id=2, name='管理者', login='a@example.com', role='sales', manage=1, overview=1, must_change=0)
        c = sqlite3.connect(':memory:')
        c.row_factory = sqlite3.Row
        handler = H(user=admin)
        handler.session_user = lambda _c, apply_view_as=True: admin
        status, body = repair.handle(handler, c, '/api/templates/admin')
        self.assertEqual(status, 403)
        self.assertIn('主管理者', body['error'])

    def test_admin_menu_nav_stays_owner_only_in_account_js(self):
        acct = (ROOT / 'account.js').read_text(encoding='utf-8')
        switcher = (ROOT / 'workspace-switcher.js').read_text(encoding='utf-8')
        self.assertIn("'general-admin':owner||manage", switcher)
        admin = (ROOT / 'general-admin.js').read_text(encoding='utf-8')
        self.assertIn("['repair','管理・修正',u=>u.role==='owner']", admin)
        self.assertIn("['memo','構想メモ',u=>u.role==='owner']", admin)
        self.assertIn("['customer-data','顧客・契約のデータ管理',u=>u.role==='owner']", admin)
        self.assertIn("return role==='owner'&&['repair','stockmemo','memo','procedure','olddata'].includes(key)", acct)
        self.assertIn("nsNav.hidden=!hasOwnerPower(currentUser)", acct)


class ViewAsModeTest(unittest.TestCase):
    def test_mask_sales_hides_owner_power(self):
        owner = dict(id=1, name='主管理者', login='o@example.com', role='owner', manage=1, overview=1, must_change=0, mark_kintai=1, sales_manager=0)
        masked = auth.mask_for_view_as(owner, 'sales')
        self.assertEqual(masked['role'], 'sales')
        self.assertFalse(auth.has_owner_power(masked))
        self.assertTrue(auth.is_primary_owner(owner))
        self.assertFalse(auth.is_primary_owner(masked))
        self.assertFalse(kintai.can_use_kintai(masked))

    def test_view_as_mutation_rejected_for_owner(self):
        c = prep_db()
        owner = c.execute("SELECT * FROM users WHERE role='owner'").fetchone()
        cookie = make_session(c, owner['id'], 'sales')

        class Handler(auth.AuthMixin):
            def __init__(self):
                self.headers = {'Cookie': cookie}
                self.real_user = None
                self.view_as = None

        h = Handler()
        blocked = h.reject_view_as_mutation('/api/orders', c)
        self.assertEqual(blocked[0], 403)
        self.assertIsNone(h.reject_view_as_mutation('/api/logout', c))
        self.assertIsNone(h.reject_view_as_mutation('/api/view-as', c))
        self.assertIsNone(h.reject_view_as_mutation('/api/login-cancel', c))

    def test_non_owner_cannot_set_view_as(self):
        c = prep_db()
        admin = c.execute("SELECT * FROM users WHERE login='a@example.com'").fetchone()
        cookie = make_session(c, admin['id'], '')

        class Handler(auth.AuthMixin):
            def __init__(self):
                self.headers = {'Cookie': cookie}

        status, body = Handler().set_session_view_as(c, 'floor')
        self.assertEqual(status, 403)
        self.assertIsNone(Handler().reject_view_as_mutation('/api/orders', c))

    def test_me_reports_view_as_options_only_for_owner(self):
        c = prep_db()
        owner = c.execute("SELECT * FROM users WHERE role='owner'").fetchone()
        admin = c.execute("SELECT * FROM users WHERE login='a@example.com'").fetchone()
        owner_cookie = make_session(c, owner['id'], '')
        admin_cookie = make_session(c, admin['id'], '')

        class OwnerHandler(auth.AuthMixin):
            def __init__(self):
                self.headers = {'Cookie': owner_cookie}

        class AdminHandler(auth.AuthMixin):
            def __init__(self):
                self.headers = {'Cookie': admin_cookie}

        status, body = OwnerHandler().auth_get('/api/me', c)
        self.assertEqual(status, 200)
        self.assertTrue(body['viewAsOptions'])
        self.assertEqual(body['viewAsOptions'][0]['key'], 'sales')
        self.assertEqual(body['user']['role'], 'owner')
        self.assertEqual(body['realUser']['role'], 'owner')

        status, body = AdminHandler().auth_get('/api/me', c)
        self.assertEqual(status, 200)
        self.assertEqual(body['viewAsOptions'], [])
        self.assertIsNone(body['viewAs'])
        self.assertIsNone(body['realUser'])

    def test_session_view_as_masks_me_and_blocks_module_posts(self):
        c = prep_db()
        owner = c.execute("SELECT * FROM users WHERE role='owner'").fetchone()
        cookie = make_session(c, owner['id'], 'sales')

        class Handler(auth.AuthMixin):
            def __init__(self):
                self.headers = {'Cookie': cookie}

        h = Handler()
        status, body = h.auth_get('/api/me', c)
        self.assertEqual(status, 200)
        self.assertEqual(body['viewAs'], 'sales')
        self.assertEqual(body['user']['role'], 'sales')
        self.assertFalse(body['user']['manage'])
        self.assertEqual(body['realUser']['role'], 'owner')
        self.assertFalse(kintai.can_use_kintai(body['user']))

        self.assertEqual(h.reject_view_as_mutation('/api/kintai/daily/work-days', c)[0], 403)
        self.assertEqual(h.reject_view_as_mutation('/api/picking/save', c)[0], 403)
        self.assertEqual(h.reject_view_as_mutation('/inventory/api/inbound', c)[0], 403)

    def test_ui_has_view_as_controls(self):
        acct = (ROOT / 'account.js').read_text(encoding='utf-8')
        app = (ROOT / 'app.js').read_text(encoding='utf-8')
        banner = (ROOT / 'view-as-banner.js').read_text(encoding='utf-8')
        css = (ROOT / 'view-as.css').read_text(encoding='utf-8')
        self.assertIn('表示を確認', acct)
        self.assertIn('/api/view-as', acct)
        self.assertIn('viewas-banner', banner)
        self.assertIn('元に戻す', banner)
        self.assertNotIn('X-Desk-View-As', app)
        self.assertNotIn('desk-view-as', app)
        self.assertIn('#viewas-banner', css)
        self.assertNotIn('pointer-events:none', css)
        self.assertIn('view-as-banner.js', (ROOT / 'picking.html').read_text(encoding='utf-8'))
        self.assertIn('view-as-banner.js', (ROOT / 'stock-desk/static/index.html').read_text(encoding='utf-8'))


class ApiKeyOwnerOnlyTest(unittest.TestCase):
    def test_create_rejected_for_admin_allowed_for_owner(self):
        c = prep_db()
        name_source.schema(c)
        owner = dict(c.execute("SELECT * FROM users WHERE role='owner'").fetchone())
        admin = dict(c.execute("SELECT * FROM users WHERE login='a@example.com'").fetchone())
        status, _ = name_source.create_api_key(H(user=admin), c, {'pcName': 'PC-A'})
        self.assertEqual(status, 403)
        status, body = name_source.create_api_key(H(user=owner), c, {'pcName': 'PC-O'})
        self.assertEqual(status, 200)
        self.assertTrue(body.get('key'))


class ViewAsCompatAndStartupTest(unittest.TestCase):
    def test_session_user_works_without_view_as_column(self):
        c = sqlite3.connect(':memory:')
        c.row_factory = sqlite3.Row
        c.execute('CREATE TABLE users (id INTEGER PRIMARY KEY, login TEXT, name TEXT, password TEXT DEFAULT "", role TEXT, manage INTEGER DEFAULT 0, overview INTEGER DEFAULT 0, active INTEGER DEFAULT 1, must_change INTEGER DEFAULT 0, version INTEGER DEFAULT 1)')
        c.execute('CREATE TABLE sessions (token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires REAL NOT NULL)')
        c.execute("INSERT INTO users(id,login,name,role,active,must_change) VALUES(1,'o@example.com','主管理者','owner',1,0)")
        token = 'legacy-tok'
        c.execute('INSERT INTO sessions VALUES(?,?,?)', (auth.digest(token), 1, time.time() + 3600))
        c.commit()

        class Handler(auth.AuthMixin):
            def __init__(self):
                self.headers = {'Cookie': f'desk_session={token}'}

        h = Handler()
        user = h.session_user(c)
        self.assertIsNotNone(user)
        self.assertEqual(user['role'], 'owner')
        self.assertIsNone(h.view_as)
        self.assertFalse(auth.sessions_have_view_as(c))

    def test_request_web_html_response_injects_view_as_banner(self):
        import server
        html = (ROOT / 'request-web.html').read_bytes()
        self.assertNotIn(b'view-as-banner.js', html)
        out = server.inject_view_as_assets(html)
        text = out.decode('utf-8')
        self.assertIn('view-as-banner.js', text)
        self.assertIn('view-as.css', text)
        self.assertIn('</body>', text.lower())
        self.assertLess(text.lower().index('view-as-banner.js'), text.lower().rindex('</body>'))
        # ファイル本体は変えない
        self.assertNotIn('view-as-banner.js', (ROOT / 'request-web.html').read_text(encoding='utf-8'))
        self.assertIn("files[path]=='request-web.html'", (ROOT / 'server.py').read_text(encoding='utf-8'))

    def test_initialize_clears_session_view_as(self):
        c = prep_db()
        owner = c.execute("SELECT * FROM users WHERE role='owner'").fetchone()
        make_session(c, owner['id'], 'sales')
        self.assertEqual(c.execute("SELECT view_as FROM sessions").fetchone()[0], 'sales')
        # initialize() と同じクリア処理
        if 'view_as' in {r['name'] for r in c.execute('PRAGMA table_info(sessions)')}:
            c.execute("UPDATE sessions SET view_as=''")
        c.commit()
        self.assertEqual(c.execute("SELECT view_as FROM sessions").fetchone()[0], '')
        src = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn("UPDATE sessions SET view_as=''", src)


if __name__ == '__main__':
    unittest.main()
