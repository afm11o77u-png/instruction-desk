"""管理者＝主管理者相当（管理メニュー除く）と、主管理者の表示確認モード。"""
from __future__ import annotations

import sqlite3
import unittest
from pathlib import Path

import auth
import shipping


ROOT = Path(__file__).resolve().parents[1]


class H:
    def __init__(self, path='/api/shipments', user=None, headers=None):
        self.path = path
        self.user = user or dict(id=1, name='主管理者', login='o@example.com', role='owner', manage=1, overview=1, must_change=0)
        self.headers = headers or {}
        self.real_user = self.user
        self.view_as = None


def row(**kw):
    c = sqlite3.connect(':memory:')
    c.row_factory = sqlite3.Row
    cols = ','.join(f'? AS {k}' for k in kw)
    return c.execute(f'SELECT {cols}', tuple(kw.values())).fetchone()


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
        handler.session_user = lambda _c: admin
        status, body = repair.handle(handler, c, '/api/templates/admin')
        self.assertEqual(status, 403)
        self.assertIn('主管理者', body['error'])

    def test_admin_menu_nav_stays_owner_only_in_account_js(self):
        acct = (ROOT / 'account.js').read_text(encoding='utf-8')
        self.assertIn("repairNav.hidden=role!=='owner'", acct)
        self.assertIn("memoNav.hidden=role!=='owner'", acct)
        self.assertIn("customerData.hidden=role!=='owner'", acct)
        self.assertIn("nsNav.hidden=!hasOwnerPower(currentUser)", acct)


class ViewAsModeTest(unittest.TestCase):
    def test_mask_sales_hides_owner_power(self):
        owner = dict(id=1, name='主管理者', login='o@example.com', role='owner', manage=1, overview=1, must_change=0, mark_kintai=1, sales_manager=0)
        masked = auth.mask_for_view_as(owner, 'sales')
        self.assertEqual(masked['role'], 'sales')
        self.assertFalse(auth.has_owner_power(masked))
        self.assertTrue(auth.is_primary_owner(owner))
        self.assertFalse(auth.is_primary_owner(masked))

    def test_view_as_mutation_rejected_for_owner(self):
        owner = row(id=1, name='主管理者', login='o@example.com', role='owner', manage=1, overview=1, active=1, must_change=0, version=1)
        class Handler(auth.AuthMixin):
            def __init__(self):
                self.headers = {auth.VIEW_AS_HEADER: 'sales'}
                self.real_user = owner
                self.view_as = 'sales'
        h = Handler()
        blocked = h.reject_view_as_mutation('/api/orders')
        self.assertEqual(blocked[0], 403)
        self.assertIsNone(h.reject_view_as_mutation('/api/logout'))

    def test_non_owner_view_as_header_ignored(self):
        admin = row(id=2, name='管理者', login='a@example.com', role='sales', manage=1, overview=1, active=1, must_change=0, version=1)
        class Handler(auth.AuthMixin):
            def __init__(self):
                self.headers = {auth.VIEW_AS_HEADER: 'floor'}
                self.real_user = admin
        h = Handler()
        self.assertIsNone(h.reject_view_as_mutation('/api/orders'))
        self.assertIsNone(auth.parse_view_as(h, admin))

    def test_me_reports_view_as_options_only_for_owner(self):
        c = sqlite3.connect(':memory:')
        c.row_factory = sqlite3.Row
        c.execute('CREATE TABLE users (id INTEGER PRIMARY KEY, login TEXT, name TEXT, password TEXT, role TEXT, manage INTEGER, overview INTEGER, active INTEGER, must_change INTEGER, version INTEGER DEFAULT 1)')
        c.execute('CREATE TABLE history (id INTEGER PRIMARY KEY)')
        auth.schema(c)
        c.execute("INSERT INTO users(login,name,password,role,manage,overview,active,must_change) VALUES(?,?,?,?,1,1,1,0)",
                  ('o@example.com', '主管理者', auth.password_hash('password12345'), 'owner'))
        c.execute("INSERT INTO users(login,name,password,role,manage,overview,active,must_change) VALUES(?,?,?,?,1,1,1,0)",
                  ('a@example.com', '管理者', auth.password_hash('password12345'), 'sales'))
        c.commit()
        owner = c.execute("SELECT * FROM users WHERE role='owner'").fetchone()
        admin = c.execute("SELECT * FROM users WHERE role='sales'").fetchone()

        class OwnerHandler(auth.AuthMixin):
            def __init__(self):
                self.headers = {}
            def session_user(self, _c, apply_view_as=True):
                self.real_user = owner
                self.view_as = None
                return owner

        class AdminHandler(auth.AuthMixin):
            def __init__(self):
                self.headers = {auth.VIEW_AS_HEADER: 'floor'}
            def session_user(self, _c, apply_view_as=True):
                self.real_user = admin
                self.view_as = None
                return admin

        status, body = OwnerHandler().auth_get('/api/me', c)
        self.assertEqual(status, 200)
        self.assertTrue(body['viewAsOptions'])
        self.assertEqual(body['viewAsOptions'][0]['key'], 'sales')
        self.assertEqual(body['viewAsOptions'][0]['label'], '営業')

        status, body = AdminHandler().auth_get('/api/me', c)
        self.assertEqual(status, 200)
        self.assertEqual(body['viewAsOptions'], [])
        self.assertIsNone(body['viewAs'])

    def test_ui_has_view_as_controls(self):
        acct = (ROOT / 'account.js').read_text(encoding='utf-8')
        app = (ROOT / 'app.js').read_text(encoding='utf-8')
        css = (ROOT / 'account.css').read_text(encoding='utf-8')
        self.assertIn('表示を確認', acct)
        self.assertIn('viewas-banner', acct)
        self.assertIn('元に戻す', acct)
        self.assertIn('X-Desk-View-As', app)
        self.assertIn('desk-view-as', app)
        self.assertIn('#viewas-banner', css)


if __name__ == '__main__':
    unittest.main()
