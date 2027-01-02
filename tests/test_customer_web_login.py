"""顧客WEB依頼ログイン・範囲・許可リスト（ダミーデータのみ）。"""
from __future__ import annotations

import json
import re
import sqlite3
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import auth
import customer_accounts
import customer_portal
import server
import web_request_organizations as org
import web_requests
from rental_management import service as rental

ROOT = Path(__file__).resolve().parents[1]
PASSWORD = 'customer-pass-12'
OWNER_PASSWORD = 'owner-password-12'


class CustomerAccountsScopeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.stock = self.root / 'stock.sqlite3'
        with sqlite3.connect(self.stock) as stock:
            stock.executescript(
                "CREATE TABLE customers(id INTEGER, name TEXT, active INTEGER);"
                "INSERT INTO customers VALUES(1,'顧客A',1),(2,'顧客B',1),(3,'拠点なし社',1);"
            )
        self.c = sqlite3.connect(':memory:')
        self.c.row_factory = sqlite3.Row
        self.c.execute('CREATE TABLE history (id INTEGER PRIMARY KEY)')
        auth.schema(self.c)
        customer_accounts.schema(self.c)
        web_requests.schema(self.c)
        org.save(
            self.c,
            dict(
                nodes=[
                    dict(id='co1', parent_id=None, kind='company', name='顧客A', customer_id=1),
                    dict(id='site1', parent_id='co1', kind='site', name='本店', customer_id=1),
                    dict(id='site2', parent_id='co1', kind='site', name='支店', customer_id=1),
                    dict(id='co2', parent_id=None, kind='company', name='顧客B', customer_id=2),
                    dict(id='siteb', parent_id='co2', kind='site', name='B店', customer_id=2),
                    dict(id='co3', parent_id=None, kind='company', name='拠点なし社', customer_id=3),
                ],
                staff_scopes=[],
                customer_scopes=[],
            ),
            0,
            {1, 2, 3},
            set(),
            dict(id=1, role='owner', manage=0),
        )
        self.actor = dict(id=1, name='管理者', login='owner@example.test')

    def tearDown(self):
        self.c.close()
        self.tmp.cleanup()

    def test_legacy_schema_defaults_to_all_sites(self):
        legacy = sqlite3.connect(':memory:')
        legacy.row_factory = sqlite3.Row
        legacy.execute(
            'CREATE TABLE customer_accounts (id INTEGER PRIMARY KEY, email TEXT, name TEXT, customer_id INTEGER, notification_email TEXT, password TEXT, active INTEGER, version INTEGER, updated_at TEXT)'
        )
        customer_accounts.schema(legacy)
        cols = {r['name'] for r in legacy.execute('PRAGMA table_info(customer_accounts)')}
        self.assertIn('scope_all', cols)
        legacy.execute(
            "INSERT INTO customer_accounts(email,name,customer_id,notification_email,password,active) VALUES('a@example.test','担当A',1,'',?,1)",
            (auth.password_hash(PASSWORD),),
        )
        row = legacy.execute('SELECT * FROM customer_accounts').fetchone()
        self.assertEqual(int(row['scope_all']), 1)
        allowed = customer_accounts.allowed_node_ids(legacy, row, org.read(self.c))
        self.assertIn('site1', allowed)
        self.assertIn('site2', allowed)
        legacy.close()

    def test_all_scope_includes_later_sites(self):
        saved = customer_accounts.save(
            self.c, self.stock,
            dict(action='create', email='all@example.test', name='全体担当', customer_id=1,
                 notification_email='', password=PASSWORD, active=True, scope_all=True, site_ids=[]),
            self.actor,
        )
        account = self.c.execute('SELECT * FROM customer_accounts WHERE id=?', (saved['id'],)).fetchone()
        payload = json.loads(self.c.execute('SELECT payload FROM web_request_org_settings WHERE id=1').fetchone()[0])
        payload['nodes'].append(dict(id='site3', parent_id='co1', kind='site', name='新店', customer_id=1))
        self.c.execute('UPDATE web_request_org_settings SET payload=? WHERE id=1', (json.dumps(payload, ensure_ascii=False),))
        allowed = customer_accounts.allowed_node_ids(self.c, account, org.read(self.c))
        self.assertIn('site3', allowed)
        self.assertIn('site1', allowed)

    def test_individual_sites_and_company_without_sites(self):
        saved = customer_accounts.save(
            self.c, self.stock,
            dict(action='create', email='pick@example.test', name='本店担当', customer_id=1,
                 notification_email='', password=PASSWORD, active=True, scope_all=False, site_ids=['site1']),
            self.actor,
        )
        account = self.c.execute('SELECT * FROM customer_accounts WHERE id=?', (saved['id'],)).fetchone()
        allowed = customer_accounts.allowed_node_ids(self.c, account, org.read(self.c))
        self.assertEqual(allowed, {'site1'})
        none = customer_accounts.save(
            self.c, self.stock,
            dict(action='create', email='none@example.test', name='会社担当', customer_id=3,
                 notification_email='', password=PASSWORD, active=True, scope_all=False, site_ids=[]),
            self.actor,
        )
        company = self.c.execute('SELECT * FROM customer_accounts WHERE id=?', (none['id'],)).fetchone()
        self.assertEqual(int(company['scope_all']), 1)
        self.assertEqual(customer_accounts.allowed_node_ids(self.c, company, org.read(self.c)), {'co3'})

    def test_notice_text_updated(self):
        html = (ROOT / 'customer-accounts.html').read_text(encoding='utf-8')
        js = (ROOT / 'customer-accounts.js').read_text(encoding='utf-8')
        self.assertNotIn('WEB依頼へのログイン・注文に接続していません', html)
        self.assertNotIn('WEB依頼へのログイン連携はまだ行いません', js)
        self.assertIn('見られる範囲', html)


class CustomerWebLoginHttpTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.data = self.root / 'data'
        self.data.mkdir()
        self.desk = self.data / 'instructions.sqlite3'
        self.stock = self.data / 'stock.sqlite3'
        self.rental = self.data / 'rental.sqlite3'
        self.sort = self.data / 'cleaning_sort.sqlite3'
        self.inbound = self.data / 'inbound_outbound.sqlite3'
        with sqlite3.connect(self.stock) as stock:
            stock.executescript("""
            CREATE TABLE customers(id INTEGER, name TEXT, active INTEGER, kana TEXT DEFAULT '');
            CREATE TABLE products(id INTEGER, code TEXT, name TEXT, color TEXT, active INTEGER, merged_into_id INTEGER, category TEXT);
            CREATE TABLE product_sizes(id INTEGER, product_id INTEGER, label TEXT, sort_order INTEGER);
            CREATE TABLE customer_products(id INTEGER, customer_id INTEGER, product_id INTEGER, embroidery TEXT, active INTEGER);
            INSERT INTO customers(id, name, active) VALUES(1, '顧客A', 1), (2, '顧客B', 1);
            INSERT INTO products VALUES(1, 'A01', '白衣', '白', 1, NULL, '制服'), (2, 'B01', '帽子', '青', 1, NULL, '制服');
            INSERT INTO product_sizes VALUES(1, 1, 'M', 1), (2, 2, 'M', 1);
            INSERT INTO customer_products VALUES(10, 1, 1, '刺繍', 1), (20, 2, 2, '', 1);
            """)
        self.patches = [
            patch.object(server, 'DATA', self.data),
            patch.object(server, 'DB', self.desk),
            patch.object(server, 'STOCK_DB', self.stock),
            patch.object(server, 'RENTAL_DB', self.rental),
            patch.object(server, 'CLEANING_SORT_DB', self.sort),
            patch.object(server, 'INBOUND_OUTBOUND_DB', self.inbound),
        ]
        for p in self.patches:
            p.start()
        server.initialize()
        with server.connect() as c:
            c.execute(
                "INSERT INTO users(login,name,password,role,manage,must_change) VALUES(?,?,?,'owner',1,0)",
                ('owner@example.test', '管理者', auth.password_hash(OWNER_PASSWORD)),
            )
            c.commit()
            org.save(
                c,
                dict(
                    nodes=[
                        dict(id='co1', parent_id=None, kind='company', name='顧客A', customer_id=1),
                        dict(id='site1', parent_id='co1', kind='site', name='本店', customer_id=1),
                        dict(id='site2', parent_id='co1', kind='site', name='支店', customer_id=1),
                        dict(id='co2', parent_id=None, kind='company', name='顧客B', customer_id=2),
                        dict(id='siteb', parent_id='co2', kind='site', name='B店', customer_id=2),
                    ],
                    staff_scopes=[],
                    customer_scopes=[],
                ),
                0, {1, 2}, {1}, dict(id=1, role='owner', manage=1),
            )
            actor = dict(id=1, name='管理者', login='owner@example.test')
            self.all_id = customer_accounts.save(
                c, self.stock,
                dict(action='create', email='all@example.test', name='全体担当', customer_id=1,
                     notification_email='', password=PASSWORD, active=True, scope_all=True),
                actor,
            )['id']
            self.pick_id = customer_accounts.save(
                c, self.stock,
                dict(action='create', email='pick@example.test', name='本店担当', customer_id=1,
                     notification_email='', password=PASSWORD, active=True, scope_all=False, site_ids=['site1']),
                actor,
            )['id']
            customer_accounts.save(
                c, self.stock,
                dict(action='create', email='stop@example.test', name='停止担当', customer_id=1,
                     notification_email='', password=PASSWORD, active=False, scope_all=True),
                actor,
            )
            customer_accounts.save(
                c, self.stock,
                dict(action='create', email='b@example.test', name='B担当', customer_id=2,
                     notification_email='', password=PASSWORD, active=True, scope_all=True),
                actor,
            )
            c.commit()
        self.owner = dict(id=1, name='管理者', role='owner', manage=1, must_change=0)
        self.data_rental = dict(
            customers=[dict(id=1, name='顧客A'), dict(id=2, name='顧客B')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M']), dict(id=2, code='B01', name='帽子', color='青', sizes=['M'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='刺繍'), dict(id=20, customer_id=2, product_id=2, embroidery='')],
            sites=[dict(id='site1', customer_id=1, name='本店'), dict(id='site2', customer_id=1, name='支店'), dict(id='siteb', customer_id=2, name='B店')],
            presets=[],
        )
        self._issue(1, 10, 'site1', '本店太郎', 'BC-A-001')
        self._issue(1, 10, 'site2', '支店花子', 'BC-A-002')
        self._issue(1, 10, '', '拠点なし', 'BC-A-000')
        self._issue(2, 20, 'siteb', '他社次郎', 'BC-B-001')

        class Handler(server.Handler):
            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.host = '127.0.0.1:' + str(self.http.server_address[1])
        self.patches.append(patch.object(server, 'ALLOWED_HOSTS', {self.host}))
        self.patches.append(patch.object(server, 'ALLOWED_ORIGINS', {'http://' + self.host}))
        self.patches[-2].start()
        self.patches[-1].start()
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def _issue(self, cid, handle, site, name, barcode):
        save = lambda body: rental.save(self.rental, self.data_rental, self.owner, body)['id']
        contract = save(dict(entity='contract', customer_id=cid, name='通常契約', kind='個人レンタル', start_date='2026-01-01', end_date='', active=True, service_type='レンタル', lines=[dict(customer_product_id=handle, quantity=3)]))
        wearer = save(dict(entity='wearer', customer_id=cid, employee_code=barcode, name=name, status='在籍', contract_id=contract, site_id=site, department='製造'))
        unit = save(dict(entity='unit', customer_id=cid, barcode=barcode, customer_product_id=handle, size='M', status='待機'))
        save(dict(entity='loan', action='issue', unit_id=unit, wearer_id=wearer, contract_id=contract, issued_date='2026-11-01'))

    def request(self, method, path, body=None, cookie=None, desk=True):
        conn = HTTPConnection('127.0.0.1', self.http.server_address[1], timeout=8)
        headers = {'Host': self.host}
        if cookie:
            headers['Cookie'] = cookie
        if method == 'POST' and desk:
            headers['X-Desk-Request'] = '1'
            headers['Content-Type'] = 'application/json'
        payload = json.dumps(body).encode() if body is not None else None
        conn.request(method, path, body=payload, headers=headers)
        resp = conn.getresponse()
        data = resp.read()
        cookies = resp.headers.get_all('Set-Cookie') or []
        result = dict(status=resp.status, body=data, cookies=cookies, location=resp.getheader('Location'))
        conn.close()
        return result

    def cookie_from(self, response, name):
        for raw in response.get('cookies') or []:
            if raw.startswith(name + '='):
                value = raw.split(';', 1)[0]
                if value != name + '=':
                    return value
        return ''

    def login_customer(self, email, password=PASSWORD):
        res = self.request('POST', '/api/customer-login', {'login': email, 'password': password})
        cookie = self.cookie_from(res, 'desk_customer_session')
        self.assertTrue(cookie, res)
        return res, cookie

    def login_owner(self):
        res = self.request('POST', '/api/login', {'login': 'owner@example.test', 'password': OWNER_PASSWORD})
        self.assertEqual(res['status'], 200, res['body'])
        return self.cookie_from(res, 'desk_session')

    def test_inactive_and_bad_password_share_message(self):
        bad = self.request('POST', '/api/customer-login', {'login': 'all@example.test', 'password': 'wrong-password'})
        stopped = self.request('POST', '/api/customer-login', {'login': 'stop@example.test', 'password': PASSWORD})
        self.assertEqual(bad['status'], 401)
        self.assertEqual(stopped['status'], 401)
        self.assertEqual(json.loads(bad['body'])['error'], json.loads(stopped['body'])['error'])
        self.assertEqual(json.loads(stopped['body'])['error'], customer_accounts.LOGIN_ERROR)

    def test_customer_session_allowlist_blocks_internal_routes(self):
        login, cookie = self.login_customer('all@example.test')
        self.assertEqual(login['status'], 200, login['body'])
        self.assertTrue(cookie)
        page = self.request('GET', '/request-web', cookie=cookie)
        self.assertEqual(page['status'], 200)
        self.assertIn(b'data-customer-session="1"', page['body'])
        self.assertNotIn(b'view-as-banner.js', page['body'])
        routes = set(re.findall(r"'(/[^']*)'", (ROOT / 'server.py').read_text(encoding='utf-8')))
        routes.update('/' + p.name for p in ROOT.glob('*.html'))
        routes.update('/' + p.name for p in ROOT.glob('*.js'))
        routes.update({'/', '/api/me', '/api/orders', '/api/users', '/customer-contracts', '/general-admin', '/rental', '/inventory'})
        blocked = 0
        for path in sorted(routes):
            if not path.startswith('/') or ' ' in path or path.endswith('/') or not path.isascii():
                continue
            if customer_portal.path_allowed(path, 'GET', True):
                continue
            res = self.request('GET', path, cookie=cookie)
            self.assertIn(res['status'], (302, 403, 404), path)
            if res['status'] == 302:
                self.assertEqual(res['location'], '/request-web', path)
            if path.startswith('/api/') or path in ('/', '/customer-contracts', '/general-admin', '/api/me'):
                self.assertIn(res['status'], (302, 403), path)
            blocked += 1
        self.assertGreater(blocked, 30)
        for path in ('/api/me', '/api/orders', '/api/web-request/settings', '/api/customer-accounts'):
            if path == '/api/web-request/settings':
                res = self.request('POST', path, {'action': 'save'}, cookie=cookie)
            else:
                res = self.request('POST', path, {'x': 1}, cookie=cookie)
            self.assertEqual(res['status'], 403, path)

    def test_scope_and_cross_customer_data(self):
        _, all_cookie = self.login_customer('all@example.test')
        _, pick_cookie = self.login_customer('pick@example.test')
        settings = json.loads(self.request('GET', '/api/web-request/settings?preview_customer=2&customer_id=2', cookie=pick_cookie)['body'])
        self.assertEqual([c['id'] for c in settings['customers']], [1])
        self.assertEqual(settings['allowedNodeIds'], ['site1'])
        self.assertNotIn('staff', settings)
        all_status = json.loads(self.request('GET', '/api/web-request/rental-status?customer_id=1', cookie=all_cookie)['body'])
        all_names = [w['name'] for w in all_status['wearers']]
        self.assertIn('本店太郎', all_names)
        self.assertIn('支店花子', all_names)
        self.assertIn('拠点なし', all_names)
        pick_status = json.loads(self.request('GET', '/api/web-request/rental-status?customer_id=1', cookie=pick_cookie)['body'])
        pick_names = [w['name'] for w in pick_status['wearers']]
        self.assertEqual(pick_names, ['本店太郎'])
        self.assertNotIn('拠点なし', pick_names)
        other = self.request('GET', '/api/web-request/rental-status?customer_id=2', cookie=pick_cookie)
        self.assertEqual(other['status'], 403)
        site = self.request('GET', '/api/web-request/rental-status?customer_id=1&site_id=site2', cookie=pick_cookie)
        self.assertEqual(site['status'], 403)
        barcode = self.request('GET', '/api/web-request/rental-status?barcode=BC-B-001', cookie=pick_cookie)
        self.assertEqual(barcode['status'], 403)
        created = self.request('POST', '/api/web-request/requests', {
            'action': 'create',
            'request': dict(customerId=2, nodeId='site1', department='製造', requestType='新規', wearer='本店太郎',
                            items=[dict(name='白衣', size='M', qty=1, product_id=1, customer_product_id=10)]),
        }, cookie=pick_cookie)
        self.assertEqual(created['status'], 200, created['body'])
        body = json.loads(created['body'])
        self.assertEqual(body['customerId'], 1)
        denied = self.request('POST', '/api/web-request/requests', {
            'action': 'create',
            'request': dict(customerId=1, nodeId='site2', department='製造', requestType='サイズ交換', wearer='支店花子',
                            items=[dict(name='白衣', size='M', qty=1, product_id=1, customer_product_id=10)]),
        }, cookie=pick_cookie)
        self.assertEqual(denied['status'], 403)
        listed = json.loads(self.request('GET', '/api/web-request/requests', cookie=pick_cookie)['body'])
        self.assertEqual([r['id'] for r in listed['requests']], [body['id']])

    def test_staff_preview_flow_unchanged(self):
        cookie = self.login_owner()
        page = self.request('GET', '/request-web', cookie=cookie)
        self.assertEqual(page['status'], 200)
        self.assertIn('社内確認用プレビュー'.encode(), page['body'])
        settings = json.loads(self.request('GET', '/api/web-request/settings', cookie=cookie)['body'])
        self.assertGreaterEqual(len(settings['customers']), 2)
        preview = json.loads(self.request('GET', '/api/web-request/settings?preview_customer=1', cookie=cookie)['body'])
        self.assertEqual(preview.get('previewCustomerId'), 1)
        contracts = self.request('GET', '/customer-contracts', cookie=cookie)
        self.assertEqual(contracts['status'], 200)
        customer_page = self.request('GET', '/request-web')
        self.assertEqual(customer_page['status'], 302)
        self.assertEqual(customer_page['location'], '/request-web-login')


if __name__ == '__main__':
    unittest.main()
