"""下請け先の登録・認証コード取り込み・拠点ごとの納品書（ダミーデータのみ）。"""
import base64
import io
import json
import sqlite3
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import auth
import cleaning_sort
import rental_management
import server
import subcontractors
import web_requests
from openpyxl import Workbook
from rental_management import service as rental

ROOT = Path(__file__).resolve().parents[1]


class SubcontractorRegistryTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.desk = self.root / 'desk.sqlite3'
        self.sort = self.root / 'cleaning_sort.sqlite3'
        self.conn = sqlite3.connect(self.desk)
        self.conn.row_factory = sqlite3.Row
        web_requests.schema(self.conn)
        self.conn.execute('CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL, at TEXT NOT NULL, action TEXT NOT NULL)')
        auth.schema(self.conn)
        self.conn.execute(
            "INSERT INTO users(login,name,password,role,manage,overview,active,must_change,version) VALUES(?,?,?,?,?,?,1,0,1)",
            ('owner@example.com', '検証者', 'hash', 'owner', 1, 1),
        )
        self.conn.commit()
        self.owner = dict(id=1, login='owner@example.com', name='検証者', role='owner', manage=1, must_change=0)
        cleaning_sort.initialize(self.sort)

    def tearDown(self):
        self.conn.close()
        self.temp.cleanup()

    def test_factory_login_moves_to_subcontractor_list(self):
        self.conn.execute(
            "INSERT INTO users(login,name,password,role,manage,overview,active,must_change,version,factory_auth_code) "
            "VALUES(?,?,?,?,0,0,1,0,1,?)",
            ('FACTORYA', '工場A', 'hash', 'floor', 'fa'),
        )
        self.conn.commit()
        subcontractors.migrate_factory_users(self.conn)
        self.conn.commit()
        rows = subcontractors.listing(self.conn)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['auth_code'], 'FA')
        self.assertEqual(rows[0]['login'], 'FACTORYA')
        self.assertEqual(rows[0]['name'], '工場A')
        self.assertNotIn('password', rows[0])
        employees = [dict(row) for row in self.conn.execute(
            "SELECT login FROM users WHERE TRIM(COALESCE(factory_auth_code,''))=''"
        )]
        self.assertEqual([row['login'] for row in employees], ['owner@example.com'])

    def test_auth_code_is_unique_ignoring_case_and_spaces(self):
        subcontractors.create(self.conn, self.owner, {
            'name': '工場A', 'auth_code': ' fa ', 'login': 'FACTORYA', 'password': 'factory-pass-1',
        })
        with self.assertRaises(ValueError):
            subcontractors.create(self.conn, self.owner, {
                'name': '工場A2', 'auth_code': 'FA', 'login': 'FACTORYA2', 'password': 'factory-pass-2',
            })
        self.assertEqual(subcontractors.normalize_auth_code(' fa '), 'FA')

    def test_import_preview_groups_case_and_defaults(self):
        subcontractors.create(self.conn, self.owner, {'auth_code': 'KEEP', 'name': '', 'login': ''})
        csv_text = (
            '顧客名,認証コード_顧客\n'
            '秘密の顧客, fa \n'
            '別の名前,FA\n'
            '空欄用,\n'
            '我支店,EMPIRE\n'
            '枝番,EMP-\n'
            '試験,xxTESTyy\n'
            '既存,keep\n'
            '新規,fb\n'
        )
        preview = subcontractors.preview_import(self.conn, {'csv': csv_text})
        by_code = {row['auth_code']: row for row in preview['rows']}
        self.assertEqual(by_code['FA']['source'], 'FA')
        self.assertFalse(by_code['FA']['excluded'])
        self.assertTrue(by_code['']['excluded'])
        self.assertTrue(by_code['EMPIRE']['excluded'])
        self.assertTrue(by_code['EMP-']['excluded'])
        self.assertTrue(by_code['XXTESTYY']['excluded'])
        self.assertTrue(by_code['KEEP']['excluded'])
        self.assertTrue(by_code['KEEP']['existing'])
        self.assertFalse(by_code['FB']['excluded'])
        dumped = json.dumps(preview, ensure_ascii=False)
        self.assertNotIn('秘密の顧客', dumped)
        self.assertNotIn('別の名前', dumped)
        imported = subcontractors.import_codes(self.conn, self.owner, {
            'csv': csv_text,
            'auth_codes': ['FA', 'FB', 'KEEP', 'EMPIRE', ''],
        })
        self.assertEqual(imported['auth_codes'], ['FA', 'FB'])
        codes = [row['auth_code'] for row in subcontractors.listing(self.conn)]
        self.assertEqual(sorted(codes), ['FA', 'FB', 'KEEP'])
        again = subcontractors.import_codes(self.conn, self.owner, {'csv': csv_text})
        self.assertEqual(again['count'], 0)
        source = (ROOT / 'subcontractors.py').read_text(encoding='utf-8')
        self.assertNotIn('FROM customers', source)
        self.assertNotIn('顧客名', source[source.index('def parse_auth_import'):source.index('def preview_import')])

    def test_xlsx_import_reads_only_auth_column(self):
        book = Workbook()
        sheet = book.active
        sheet.append(['顧客名', '認証コード_顧客', '住所'])
        sheet.append(['秘密の顧客', 'fc', '札幌'])
        sheet.append(['別の名前', 'FC', '函館'])
        blob = io.BytesIO()
        book.save(blob)
        preview = subcontractors.preview_import(self.conn, {
            'xlsx_base64': base64.b64encode(blob.getvalue()).decode('ascii'),
        })
        self.assertEqual([row['auth_code'] for row in preview['rows']], ['FC'])
        self.assertEqual(preview['rows'][0]['source'], 'FC')
        self.assertNotIn('秘密の顧客', json.dumps(preview, ensure_ascii=False))

    def test_auth_code_change_remaps_site_settings(self):
        created = subcontractors.create(self.conn, self.owner, {'auth_code': 'FA', 'name': '工場A'})
        cleaning_sort.save_site_delivery_setting(self.sort, self.owner, 1, 'site1', 'FA', 1)
        updated = subcontractors.update(
            self.conn,
            self.owner,
            {
                'id': created['id'],
                'version': created['version'],
                'name': '工場A',
                'auth_code': 'fx',
                'login': '',
                'permission': 'assigned',
                'active': 1,
            },
            remap_auth=lambda old, new: cleaning_sort.remap_factory_auth_code(self.sort, old, new),
        )
        self.assertEqual(updated['auth_code'], 'FX')
        self.assertEqual(updated['permission'], 'assigned')
        setting = cleaning_sort.site_delivery_setting(self.sort, self.owner, 1, 'site1')
        self.assertEqual(setting['factory_auth_code'], 'FX')


class SiteDeliverySlipTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.sort = self.root / 'cleaning_sort.sqlite3'
        self.rental = self.root / 'rental.sqlite3'
        self.stock = self.root / 'stock.sqlite3'
        self.desk = self.root / 'desk.sqlite3'
        cleaning_sort.initialize(self.sort)
        rental.initialize(self.rental)
        with sqlite3.connect(self.stock) as stock:
            stock.executescript("""
            CREATE TABLE customers(id INTEGER, name TEXT, active INTEGER, kana TEXT DEFAULT '');
            CREATE TABLE products(id INTEGER, code TEXT, name TEXT, color TEXT, active INTEGER, merged_into_id INTEGER, category TEXT);
            CREATE TABLE product_sizes(id INTEGER, product_id INTEGER, label TEXT, sort_order INTEGER);
            CREATE TABLE customer_products(id INTEGER, customer_id INTEGER, product_id INTEGER, embroidery TEXT, active INTEGER);
            INSERT INTO customers(id, name, active) VALUES(1, '顧客A', 1);
            INSERT INTO customers(id, name, active) VALUES(2, '顧客B', 1);
            INSERT INTO products VALUES(1, 'A01', '白衣', '白', 1, NULL, '制服');
            INSERT INTO product_sizes VALUES(1, 1, 'M', 1);
            INSERT INTO customer_products VALUES(10, 1, 1, '刺繍', 1);
            INSERT INTO customer_products VALUES(20, 2, 1, '刺繍', 1);
            """)
        self.desk_conn = sqlite3.connect(self.desk)
        self.desk_conn.row_factory = sqlite3.Row
        web_requests.schema(self.desk_conn)
        self.desk_conn.execute(
            "UPDATE web_request_org_settings SET payload=? WHERE id=1",
            (json.dumps({
                'nodes': [
                    {'id': 'co1', 'kind': 'company', 'name': '顧客A', 'customer_id': 1, 'parent_id': None},
                    {'id': 'site1', 'kind': 'site', 'name': '札幌店', 'customer_id': 1, 'parent_id': 'co1'},
                    {'id': 'site1b', 'kind': 'site', 'name': '函館店', 'customer_id': 1, 'parent_id': 'co1'},
                    {'id': 'co2', 'kind': 'company', 'name': '顧客B', 'customer_id': 2, 'parent_id': None},
                    {'id': 'site2', 'kind': 'site', 'name': '旭川店', 'customer_id': 2, 'parent_id': 'co2'},
                ],
                'customer_scopes': [],
                'staff_scopes': [],
            }, ensure_ascii=False),),
        )
        self.desk_conn.commit()
        self.owner = dict(id=1, name='検証者', role='owner', manage=1, must_change=0, factory_auth_code='')
        self.branch = dict(id=2, name='我支店担当', role='floor', manage=0, must_change=0)
        self.factory_a = dict(id=3, name='工場A', role='floor', manage=0, must_change=0, factory_auth_code='FA')
        self.factory_b = dict(id=4, name='工場B', role='floor', manage=0, must_change=0, factory_auth_code='FB')
        for user in (self.owner, self.branch, self.factory_a, self.factory_b):
            cleaning_sort.set_outbound_level(self.sort, user, 'customer', self.stock)
        self.data = dict(
            customers=[dict(id=1, name='顧客A'), dict(id=2, name='顧客B')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[
                dict(id=10, customer_id=1, product_id=1, embroidery='刺繍'),
                dict(id=20, customer_id=2, product_id=1, embroidery='刺繍'),
            ],
            sites=[
                dict(id='site1', customer_id=1, name='札幌店'),
                dict(id='site1b', customer_id=1, name='函館店'),
                dict(id='site2', customer_id=2, name='旭川店'),
            ],
            presets=[],
        )

    def tearDown(self):
        self.desk_conn.close()
        self.temp.cleanup()

    def save(self, body):
        return rental.save(self.rental, self.data, self.owner, body)['id']

    def setup_in_use(self, barcode, customer_id, handle, site_id, wearer_name, employee_code):
        contract = self.save(dict(
            entity='contract', customer_id=customer_id, name='通常契約', kind='個人レンタル',
            start_date='2026-01-01', end_date='', active=True, service_type='レンタル',
            lines=[dict(customer_product_id=handle, quantity=3)],
        ))
        wearer = self.save(dict(
            entity='wearer', customer_id=customer_id, employee_code=employee_code, name=wearer_name,
            status='在籍', contract_id=contract, site_id=site_id, department='営業',
        ))
        unit = self.save(dict(
            entity='unit', customer_id=customer_id, barcode=barcode, customer_product_id=handle,
            size='M', status='待機',
        ))
        rental.save(self.rental, self.data, self.owner, dict(
            entity='loan', action='issue', unit_id=unit, wearer_id=wearer, contract_id=contract, issued_date='2026-11-01',
        ))
        return barcode

    def record_pair(self, customer_id, barcode):
        cleaning_sort.clear_inbound_customer(self.sort, self.branch)
        cleaning_sort.select_inbound_customer(self.sort, self.branch, customer_id, self.stock)
        cleaning_sort.clear_outbound_customer(self.sort, self.branch)
        cleaning_sort.record(self.sort, self.rental, self.stock, self.desk_conn, self.branch, '入荷', barcode)
        cleaning_sort.record(self.sort, self.rental, self.stock, self.desk_conn, self.branch, '出荷', barcode)

    def confirm_customer(self, customer_id, delivery_date='2026-12-30'):
        return cleaning_sort.confirm(
            self.sort, self.branch, customer_id, self.rental, self.stock, self.desk_conn, delivery_date
        )

    def map_code(self, old_code, customer_id, site_id):
        with sqlite3.connect(self.rental) as rental_db:
            rental_db.execute(
                'INSERT OR REPLACE INTO legacy_import_customer_map(old_code,customer_id,site_id,updated_at) VALUES(?,?,?,?)',
                (old_code, customer_id, site_id, '2026-12-01'),
            )

    def test_same_customer_sites_go_to_assigned_factory_only(self):
        cleaning_sort.save_site_delivery_setting(self.sort, self.owner, 1, 'site1', 'FA', 1)
        cleaning_sort.save_site_delivery_setting(self.sort, self.owner, 1, 'site1b', 'FB', 1)
        self.setup_in_use('UNIT001', 1, 10, 'site1', '着用者A', 'EMP01')
        self.setup_in_use('UNIT002', 1, 10, 'site1b', '着用者B', 'EMP02')
        self.record_pair(1, 'UNIT001')
        self.record_pair(1, 'UNIT002')
        confirmed = self.confirm_customer(1)
        factory_a = cleaning_sort.delivery_slips(self.sort, self.factory_a, '2026-12-30', self.rental)['rows']
        factory_b = cleaning_sort.delivery_slips(self.sort, self.factory_b, '2026-12-30', self.rental)['rows']
        branch = cleaning_sort.delivery_slips(self.sort, self.branch, '2026-12-30', self.rental)['rows']
        self.assertEqual([(row['site_id'], row['site_name'], row['outbound_count']) for row in factory_a], [('site1', '札幌店', 1)])
        self.assertEqual([(row['site_id'], row['site_name'], row['outbound_count']) for row in factory_b], [('site1b', '函館店', 1)])
        self.assertEqual(branch, [])
        self.assertEqual(len(confirmed['confirmations']), 2)
        confirmed_ids = {item['id'] for item in confirmed['confirmations']}
        self.assertIn(factory_a[0]['confirmation_id'], confirmed_ids)
        self.assertIn(factory_b[0]['confirmation_id'], confirmed_ids)
        self.assertNotEqual(factory_a[0]['confirmation_id'], factory_b[0]['confirmation_id'])
        detail_a = cleaning_sort.delivery_slip_detail(
            self.sort, self.factory_a, factory_a[0]['confirmation_id'], self.rental, 'site1'
        )
        self.assertEqual([row['barcode'] for row in detail_a['rows']], ['UNIT001'])
        self.assertEqual(len(detail_a['rows']), detail_a['outbound_count'])
        with self.assertRaises(ValueError):
            cleaning_sort.delivery_slip_detail(
                self.sort, self.factory_a, factory_a[0]['confirmation_id'], self.rental, 'site1b'
            )

    def test_own_branch_sees_only_own_sites_and_copy_flag(self):
        cleaning_sort.save_site_delivery_setting(self.sort, self.owner, 1, 'site1', '', 1)
        cleaning_sort.save_site_delivery_setting(self.sort, self.owner, 1, 'site1b', 'EMPIRE', 0)
        cleaning_sort.save_site_delivery_setting(self.sort, self.owner, 2, 'site2', 'FA', 1)
        self.setup_in_use('UNIT001', 1, 10, 'site1', '着用者A', 'EMP01')
        self.setup_in_use('UNIT002', 1, 10, 'site1b', '着用者B', 'EMP02')
        self.record_pair(1, 'UNIT001')
        self.record_pair(1, 'UNIT002')
        self.confirm_customer(1)
        self.setup_in_use('UNITB01', 2, 20, 'site2', '着用者C', 'EMP03')
        self.record_pair(2, 'UNITB01')
        self.confirm_customer(2)
        listed = cleaning_sort.delivery_slips(self.sort, self.branch, '2026-12-30', self.rental)
        branch = listed['rows']
        self.assertEqual([(row['customer_name'], row['copy_flag']) for row in branch], [('顧客A', 1)])
        self.assertEqual([(row['customer_name'], row['site_name']) for row in listed['copy_rows']], [('顧客A', '札幌店')])
        factory = cleaning_sort.delivery_slips(self.sort, self.factory_a, '2026-12-30', self.rental)['rows']
        self.assertEqual([(row['customer_name'], row['site_name']) for row in factory], [('顧客B', '旭川店')])

    def test_one_confirmation_splits_by_site(self):
        cleaning_sort.save_site_delivery_setting(self.sort, self.owner, 1, 'site1', '', 1)
        cleaning_sort.save_site_delivery_setting(self.sort, self.owner, 1, 'site1b', '', 1)
        self.setup_in_use('UNIT001', 1, 10, 'site1', '着用者A', 'EMP01')
        self.setup_in_use('UNIT002', 1, 10, 'site1b', '着用者B', 'EMP02')
        self.record_pair(1, 'UNIT001')
        self.record_pair(1, 'UNIT002')
        confirmed = self.confirm_customer(1)
        rows = cleaning_sort.delivery_slips(self.sort, self.branch, '2026-12-30', self.rental)['rows']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['scope_level'], 'customer')
        self.assertEqual(rows[0]['outbound_count'], 2)
        self.assertEqual({item['id'] for item in confirmed['confirmations']}, set(rows[0]['confirmation_ids']))

    def test_old_customer_flags_migrate_to_sites_or_remain_fallback(self):
        self.map_code('C001', 1, 'site1')
        self.map_code('C009', 2, '')
        with sqlite3.connect(self.sort) as conn:
            conn.execute(
                'INSERT INTO customer_delivery_flags(customer_code,factory_auth_code,copy_flag,customer_id) VALUES(?,?,?,?)',
                ('C001', 'fa', 1, 1),
            )
            conn.execute(
                'INSERT INTO customer_delivery_flags(customer_code,factory_auth_code,copy_flag,customer_id) VALUES(?,?,?,?)',
                ('C009', '', 1, 2),
            )
            conn.commit()
        cleaning_sort.initialize(self.sort, self.rental)
        with sqlite3.connect(self.sort) as conn:
            conn.row_factory = sqlite3.Row
            site = conn.execute(
                'SELECT factory_auth_code, copy_flag FROM site_delivery_flags WHERE customer_id=1 AND site_id=?',
                ('site1',),
            ).fetchone()
            leftover = conn.execute(
                'SELECT customer_code, factory_auth_code, copy_flag FROM customer_delivery_flags ORDER BY customer_code'
            ).fetchall()
        self.assertEqual(site['factory_auth_code'], 'FA')
        self.assertEqual(site['copy_flag'], 1)
        self.assertEqual([row['customer_code'] for row in leftover], ['C009'])
        self.setup_in_use('UNIT001', 1, 10, 'site1', '着用者A', 'EMP01')
        self.record_pair(1, 'UNIT001')
        self.confirm_customer(1)
        self.setup_in_use('UNITB01', 2, 20, 'site2', '着用者C', 'EMP03')
        self.record_pair(2, 'UNITB01')
        self.confirm_customer(2)
        factory = cleaning_sort.delivery_slips(self.sort, self.factory_a, '2026-12-30', self.rental)['rows']
        branch = cleaning_sort.delivery_slips(self.sort, self.branch, '2026-12-30', self.rental)['rows']
        self.assertEqual([row['site_id'] for row in factory], ['site1'])
        self.assertEqual([row['site_id'] for row in branch], ['site2'])

    def test_factory_import_maps_old_code_to_site(self):
        self.map_code('C001', 1, 'site1')
        result = cleaning_sort.import_customer_delivery_flags(
            self.sort,
            self.owner,
            {'rows': [{'顧客コード': 'C001', '認証コード_顧客': 'empire', '納品書複写フラグ': '1'}]},
            self.rental,
        )
        self.assertEqual(result['rows'][0]['factory_auth_code'], '')
        self.assertEqual(result['rows'][0]['site_id'], 'site1')
        setting = cleaning_sort.site_delivery_setting(self.sort, self.owner, 1, 'site1', self.rental)
        self.assertTrue(setting['own_branch'])
        self.assertEqual(setting['copy_flag'], 1)


class SubcontractorHttpTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.sort = self.root / 'cleaning_sort.sqlite3'
        self.rental = self.root / 'rental.sqlite3'
        self.stock = self.root / 'stock.sqlite3'
        self.desk = self.root / 'desk.sqlite3'
        cleaning_sort.initialize(self.sort)
        rental.initialize(self.rental)
        with sqlite3.connect(self.stock) as stock:
            stock.execute('CREATE TABLE customers(id INTEGER, name TEXT, active INTEGER, kana TEXT DEFAULT "")')
            stock.execute("INSERT INTO customers(id, name, active) VALUES(1, '顧客A', 1)")
        desk = sqlite3.connect(self.desk)
        desk.row_factory = sqlite3.Row
        web_requests.schema(desk)
        desk.execute('CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL, at TEXT NOT NULL, action TEXT NOT NULL)')
        auth.schema(desk)
        desk.commit()
        desk.close()

        class Handler(server.Handler):
            def session_user(self, c, apply_view_as=True):
                self.real_user = None
                self.view_as = None
                role = self.headers.get('X-Test-Role')
                factory = self.headers.get('X-Test-Factory') or ''
                manage = 1 if self.headers.get('X-Test-Manage') == '1' else 0
                user = dict(
                    id=1, name='検証者', role=role, manage=manage, must_change=0, factory_auth_code=factory
                ) if role else None
                self.real_user = user
                return user

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.host = '127.0.0.1:' + str(self.http.server_address[1])
        self.patches = [
            patch.object(server, 'DB', self.desk),
            patch.object(server, 'STOCK_DB', self.stock),
            patch.object(server, 'RENTAL_DB', self.rental),
            patch.object(server, 'CLEANING_SORT_DB', self.sort),
            patch.object(server, 'ALLOWED_HOSTS', {self.host}),
            patch.object(server, 'ALLOWED_ORIGINS', {'http://' + self.host}),
        ]
        for item in self.patches:
            item.start()
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def request(self, method, path, role=None, body=None, extra=None):
        conn = HTTPConnection('127.0.0.1', self.http.server_address[1], timeout=5)
        headers = {'Host': self.host}
        if role:
            headers['X-Test-Role'] = role
        if extra:
            headers.update(extra)
        payload = None
        if body is not None:
            payload = json.dumps(body).encode()
            headers['Content-Type'] = 'application/json'
            headers['X-Desk-Request'] = '1'
            headers['Origin'] = 'http://' + self.host
        conn.request(method, path, body=payload, headers=headers)
        response = conn.getresponse()
        data = response.read()
        status = response.status
        location = response.getheader('Location')
        conn.close()
        return status, data, location

    def test_customer_accounts_redirects_and_menu_has_no_customer_ids(self):
        status, _body, location = self.request('GET', '/customer-accounts', 'owner', extra={'X-Test-Manage': '1'})
        self.assertEqual(status, 302)
        self.assertEqual(location, '/general-admin?page=users&tab=customers')
        switcher = (ROOT / 'workspace-switcher.js').read_text(encoding='utf-8')
        admin = (ROOT / 'general-admin.js').read_text(encoding='utf-8')
        self.assertNotIn('顧客ID管理', switcher)
        self.assertNotIn('customerids', switcher)
        self.assertNotIn('顧客ID管理', admin)
        self.assertNotIn('customerids', admin)

    def test_subcontractor_login_allows_only_cleaning_sort_slips(self):
        extra = {'X-Test-Factory': 'FA'}
        status, _body, location = self.request('GET', '/', 'floor', extra=extra)
        self.assertEqual(status, 302)
        self.assertEqual(location, '/cleaning-sort')
        for path in ('/cleaning-sort', '/cleaning-sort/outbound', '/cleaning-sort/delivery-slips'):
            self.assertEqual(self.request('GET', path, 'floor', extra=extra)[0], 200, path)
        for path in (
            '/factory-flags',
            '/cleaning-sort/returns',
            '/cleaning-sort/barcode-delete',
            '/cleaning-sort/deleted-data',
            '/rental',
            '/users',
            '/estimates',
            '/general-admin',
        ):
            self.assertEqual(self.request('GET', path, 'floor', extra=extra)[0], 403, path)
        self.assertEqual(self.request('GET', '/api/cleaning-sort/delivery-slips?delivery_date=2026-12-30', 'floor', extra=extra)[0], 200)
        self.assertEqual(self.request('GET', '/api/users', 'floor', extra=extra)[0], 403)
        self.assertEqual(self.request('GET', '/api/factory-flags', 'floor', extra=extra)[0], 403)
        self.assertEqual(self.request('GET', '/api/rental/catalog', 'floor', extra=extra)[0], 403)
        blocked = self.request(
            'POST',
            '/api/cleaning-sort/customer-delivery-flags',
            'floor',
            {'csv': '顧客コード,認証コード_顧客,納品書複写フラグ\nC001,,1\n'},
            extra=extra,
        )
        self.assertEqual(blocked[0], 403)


if __name__ == '__main__':
    unittest.main()
