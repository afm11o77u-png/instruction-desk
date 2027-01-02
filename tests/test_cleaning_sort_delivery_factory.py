"""納品書発行: 担当工場・複写フラグ・工場ログイン（ダミーデータのみ）。"""
import json
import sqlite3
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import auth
import cleaning_sort
import rental_management
import server
import web_requests
from rental_management import service as rental

ROOT = Path(__file__).resolve().parents[1]


class _AuthHandler(auth.AuthMixin):
    def __init__(self, user):
        self._u = user

    def session_user(self, c, apply_view_as=True):
        return self._u


class CleaningSortDeliveryFactoryTest(unittest.TestCase):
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
            INSERT INTO customers(id, name, active) VALUES(3, '顧客C', 1);
            INSERT INTO products VALUES(1, 'A01', '白衣', '白', 1, NULL, '制服');
            INSERT INTO product_sizes VALUES(1, 1, 'M', 1);
            INSERT INTO customer_products VALUES(10, 1, 1, '刺繍', 1);
            INSERT INTO customer_products VALUES(20, 2, 1, '刺繍', 1);
            INSERT INTO customer_products VALUES(30, 3, 1, '刺繍', 1);
            """)
        self.desk_conn = sqlite3.connect(self.desk)
        self.desk_conn.row_factory = sqlite3.Row
        web_requests.schema(self.desk_conn)
        self.desk_conn.execute('CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL, at TEXT NOT NULL, action TEXT NOT NULL)')
        auth.schema(self.desk_conn)
        self.desk_conn.execute(
            "INSERT INTO users(login,name,password,role,manage,overview,active,must_change,version) VALUES(?,?,?,?,?,?,1,0,1)",
            ('owner@example.com', '検証者', 'hash', 'owner', 1, 1),
        )
        self.desk_conn.commit()
        self.owner = dict(id=1, login='owner@example.com', name='検証者', role='owner', manage=1, must_change=0, factory_auth_code='')
        self.branch = dict(id=2, name='我支店担当', role='floor', manage=0, must_change=0)
        self.factory_a = dict(id=3, name='工場A', role='floor', manage=0, must_change=0, factory_auth_code='FA')
        self.factory_b = dict(id=4, name='工場B', role='floor', manage=0, must_change=0, factory_auth_code='FB')
        for user in (self.owner, self.branch, self.factory_a, self.factory_b):
            cleaning_sort.set_outbound_level(self.sort, user, 'customer', self.stock)
        self.data = dict(
            customers=[dict(id=1, name='顧客A'), dict(id=2, name='顧客B'), dict(id=3, name='顧客C')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[
                dict(id=10, customer_id=1, product_id=1, embroidery='刺繍'),
                dict(id=20, customer_id=2, product_id=1, embroidery='刺繍'),
                dict(id=30, customer_id=3, product_id=1, embroidery='刺繍'),
            ],
            sites=[
                dict(id='site1', customer_id=1, name='札幌店'),
                dict(id='site2', customer_id=2, name='函館店'),
                dict(id='site3', customer_id=3, name='旭川店'),
            ],
            presets=[],
        )
        with sqlite3.connect(self.rental) as rental_db:
            rental_db.execute(
                "INSERT OR REPLACE INTO legacy_import_customer_map(old_code,customer_id,site_id,updated_at) VALUES('C001',1,'','2026-12-01')"
            )
            rental_db.execute(
                "INSERT OR REPLACE INTO legacy_import_customer_map(old_code,customer_id,site_id,updated_at) VALUES('C002',2,'','2026-12-01')"
            )
            rental_db.execute(
                "INSERT OR REPLACE INTO legacy_import_customer_map(old_code,customer_id,site_id,updated_at) VALUES('C003',3,'','2026-12-01')"
            )

    def tearDown(self):
        self.desk_conn.close()
        self.temp.cleanup()

    def save(self, body):
        return rental.save(self.rental, self.data, self.owner, body)['id']

    def setup_in_use(self, barcode, customer_id, handle, site_id, wearer_name, employee_code, department):
        contract = self.save(dict(entity='contract', customer_id=customer_id, name='通常契約', kind='個人レンタル', start_date='2026-01-01', end_date='', active=True, service_type='レンタル', lines=[dict(customer_product_id=handle, quantity=3)]))
        wearer = self.save(dict(entity='wearer', customer_id=customer_id, employee_code=employee_code, name=wearer_name, status='在籍', contract_id=contract, site_id=site_id, department=department))
        unit = self.save(dict(entity='unit', customer_id=customer_id, barcode=barcode, customer_product_id=handle, size='M', status='待機'))
        rental.save(self.rental, self.data, self.owner, dict(entity='loan', action='issue', unit_id=unit, wearer_id=wearer, contract_id=contract, issued_date='2026-11-01'))
        return barcode

    def confirm_customer(self, customer_id, barcode, handle, site_id, wearer_name, employee_code, department, delivery_date='2026-12-30', user=None):
        actor = user or self.branch
        self.setup_in_use(barcode, customer_id, handle, site_id, wearer_name, employee_code, department)
        cleaning_sort.clear_inbound_customer(self.sort, actor)
        cleaning_sort.select_inbound_customer(self.sort, actor, customer_id, self.stock)
        cleaning_sort.clear_outbound_customer(self.sort, actor)
        cleaning_sort.select_outbound_customer(self.sort, actor, customer_id, self.stock)
        cleaning_sort.record(self.sort, self.rental, self.stock, self.desk_conn, actor, '入荷', barcode)
        cleaning_sort.record(self.sort, self.rental, self.stock, self.desk_conn, actor, '出荷', barcode)
        return cleaning_sort.confirm(self.sort, actor, customer_id, self.rental, self.stock, self.desk_conn, delivery_date)

    def write_dummy_csv(self, rows, extra_header=False):
        path = self.root / 'dummy_customer_flags.csv'
        header = '顧客コード,認証コード_顧客,納品書複写フラグ'
        if extra_header:
            header = '顧客コード,顧客名,認証コード_顧客,納品書複写フラグ'
        lines = [header]
        for row in rows:
            if extra_header:
                lines.append(','.join([row[0], row[1], row[2], row[3]]))
            else:
                lines.append(','.join(row))
        path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        return path

    def test_empty_customer_auth_code_belongs_to_own_branch(self):
        saved = cleaning_sort.save_customer_delivery_flag(self.sort, 'C001', '', 1, 1, self.rental)
        self.assertEqual(saved['factory_auth_code'], '')
        self.assertTrue(saved['own_branch'])
        self.assertEqual(cleaning_sort.responsible_factory(''), '')
        self.assertEqual(cleaning_sort.factory_auth_of(self.branch), '')
        self.assertEqual(cleaning_sort.factory_auth_of({'id': 9, 'role': 'floor', 'must_change': 0}), '')

    def test_import_uses_only_code_auth_and_copy_flag(self):
        dummy = self.write_dummy_csv(
            [('C001', '秘密の顧客名', '', '1'), ('C002', '別の名前', 'FA', '1')],
            extra_header=True,
        )
        before_users = self.desk_conn.execute('SELECT COUNT(*) FROM users').fetchone()[0]
        result = cleaning_sort.import_customer_delivery_flags(
            self.sort, self.owner, dummy.read_text(encoding='utf-8'), self.rental
        )
        self.assertEqual(result['count'], 2)
        self.assertNotIn('秘密の顧客名', json.dumps(result, ensure_ascii=False))
        self.assertNotIn('別の名前', json.dumps(result, ensure_ascii=False))
        with sqlite3.connect(self.sort) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                'SELECT customer_code, factory_auth_code, copy_flag, customer_id FROM customer_delivery_flags ORDER BY customer_code'
            ).fetchall()
            columns = {row[1] for row in conn.execute('PRAGMA table_info(customer_delivery_flags)')}
        self.assertEqual([row['customer_code'] for row in rows], ['C001', 'C002'])
        self.assertEqual(rows[0]['factory_auth_code'], '')
        self.assertEqual(rows[1]['factory_auth_code'], 'FA')
        self.assertEqual(rows[0]['copy_flag'], 1)
        self.assertEqual(rows[0]['customer_id'], 1)
        self.assertNotIn('customer_name', columns)
        self.assertNotIn('顧客名', columns)
        after_users = self.desk_conn.execute('SELECT COUNT(*) FROM users').fetchone()[0]
        self.assertEqual(after_users, before_users)
        source = (ROOT / 'cleaning_sort.py').read_text(encoding='utf-8')
        import_src = source[source.index('def import_customer_delivery_flags('):source.index('def _flag_for_confirmation(')]
        self.assertNotIn('INSERT INTO users', import_src)
        self.assertNotIn('password', import_src)
        self.assertNotIn('FROM customers', import_src)

    def test_list_filters_by_date_factory_and_copy_flag(self):
        cleaning_sort.import_customer_delivery_flags(
            self.sort,
            self.owner,
            {
                'rows': [
                    {'顧客コード': 'C001', '認証コード_顧客': '', '納品書複写フラグ': '1'},
                    {'顧客コード': 'C002', '認証コード_顧客': 'FA', '納品書複写フラグ': '1'},
                    {'顧客コード': 'C003', '認証コード_顧客': '', '納品書複写フラグ': '0'},
                ]
            },
            self.rental,
        )
        own = self.confirm_customer(1, 'UNIT001', 10, 'site1', '着用者A', 'EMP01', '営業')
        factory = self.confirm_customer(2, 'UNITB01', 20, 'site2', '着用者B', 'EMP02', '製造')
        no_copy = self.confirm_customer(3, 'UNITC01', 30, 'site3', '着用者C', 'EMP03', '総務')
        other_day = self.confirm_customer(1, 'UNIT002', 10, 'site1', '着用者D', 'EMP04', '営業', '2026-12-29')
        branch_listed = cleaning_sort.delivery_slips(self.sort, self.branch, '2026-12-30', self.rental)
        branch_rows = branch_listed['rows']
        self.assertEqual(
            sorted(row['confirmation_id'] for row in branch_rows),
            sorted([own['confirmation']['id'], no_copy['confirmation']['id']]),
        )
        copy_flags = {row['confirmation_id']: row['copy_flag'] for row in branch_rows}
        self.assertEqual(copy_flags[own['confirmation']['id']], 1)
        self.assertEqual(copy_flags[no_copy['confirmation']['id']], 0)
        self.assertEqual([row['confirmation_id'] for row in branch_listed['copy_rows']], [own['confirmation']['id']])
        factory_rows = cleaning_sort.delivery_slips(self.sort, self.factory_a, '2026-12-30', self.rental)['rows']
        self.assertEqual([row['confirmation_id'] for row in factory_rows], [factory['confirmation']['id']])
        other_factory = cleaning_sort.delivery_slips(self.sort, self.factory_b, '2026-12-30', self.rental)['rows']
        self.assertEqual(other_factory, [])
        self.assertEqual(cleaning_sort.delivery_slips(self.sort, self.branch, '2026-12-29', self.rental)['rows'][0]['confirmation_id'], other_day['confirmation']['id'])

    def test_subcontractor_does_not_see_other_factory_customers(self):
        cleaning_sort.save_customer_delivery_flag(self.sort, 'C001', 'FA', 1, 1, self.rental)
        cleaning_sort.save_customer_delivery_flag(self.sort, 'C002', 'FB', 1, 2, self.rental)
        first = self.confirm_customer(1, 'UNIT001', 10, 'site1', '着用者A', 'EMP01', '営業')
        second = self.confirm_customer(2, 'UNITB01', 20, 'site2', '着用者B', 'EMP02', '製造')
        rows = cleaning_sort.delivery_slips(self.sort, self.factory_a, '2026-12-30', self.rental)['rows']
        ids = [row['confirmation_id'] for row in rows]
        self.assertEqual(ids, [first['confirmation']['id']])
        self.assertNotIn(second['confirmation']['id'], ids)
        with self.assertRaises(ValueError) as err:
            cleaning_sort.delivery_slip_detail(self.sort, self.factory_a, second['confirmation']['id'], self.rental)
        self.assertEqual(str(err.exception), cleaning_sort.SLIP_NOT_ALLOWED)

    def test_ineligible_customer_cannot_be_printed(self):
        cleaning_sort.save_customer_delivery_flag(self.sort, 'C001', '', 1, 1, self.rental)
        cleaning_sort.save_customer_delivery_flag(self.sort, 'C002', 'FA', 0, 2, self.rental)
        allowed = self.confirm_customer(1, 'UNIT001', 10, 'site1', '着用者A', 'EMP01', '営業')
        blocked = self.confirm_customer(2, 'UNITB01', 20, 'site2', '着用者B', 'EMP02', '製造')
        detail = cleaning_sort.delivery_slip_detail(self.sort, self.branch, allowed['confirmation']['id'], self.rental)
        self.assertEqual(detail['confirmation_id'], allowed['confirmation']['id'])
        self.assertEqual(detail['copy_flag'], 1)
        factory_detail = cleaning_sort.delivery_slip_detail(self.sort, self.factory_a, blocked['confirmation']['id'], self.rental)
        self.assertEqual(factory_detail['confirmation_id'], blocked['confirmation']['id'])
        self.assertEqual(factory_detail['copy_flag'], 0)
        with self.assertRaises(ValueError) as err:
            cleaning_sort.delivery_slip_detail(self.sort, self.branch, blocked['confirmation']['id'], self.rental)
        self.assertEqual(str(err.exception), cleaning_sort.SLIP_NOT_ALLOWED)
        with self.assertRaises(ValueError):
            cleaning_sort.delivery_slip_detail(self.sort, self.factory_a, allowed['confirmation']['id'], self.rental)
        js = (ROOT / 'cleaning-sort-delivery-slips.js').read_text(encoding='utf-8')
        self.assertIn("printRows(listMode === 'search' ? copyRowsFor(visibleRows()) : copyRows, 'copy')", js)
        self.assertIn("printRows(listMode === 'search' ? visibleRows() : listRows, 'receipt')", js)
        self.assertIn("printRows(copyRowsFor(listRows.filter((row) => keys.has(rowKey(row)))), 'copy')", js)
        self.assertIn("printRows(listRows.filter((row) => keys.has(rowKey(row))), 'receipt')", js)

    def test_user_management_can_set_factory_assignment(self):
        handler = _AuthHandler(self.owner)
        code, created = handler.auth_post('/api/users/create', {
            'login': 'staff@example.com',
            'name': '現場花子',
            'role': 'floor',
            'factory_auth_code': 'FA',
        }, self.desk_conn)
        self.assertEqual(code, 200, created)
        self.desk_conn.commit()
        listed = handler.auth_get('/api/users', self.desk_conn)[1]
        staff = next(row for row in listed if row['login'] == 'staff@example.com')
        self.assertEqual(staff['factory_auth_code'], '')
        import subcontractors
        created_sub = subcontractors.create(self.desk_conn, self.owner, {
            'name': '工場A',
            'auth_code': 'fa',
            'login': 'FACTORYA',
            'password': 'factory-pass-1',
            'permission': 'slips',
        })
        self.desk_conn.commit()
        self.assertEqual(created_sub['auth_code'], 'FA')
        self.assertNotIn('password', created_sub)
        listed = handler.auth_get('/api/users', self.desk_conn)[1]
        self.assertFalse(any(row['login'] == 'FACTORYA' for row in listed))
        stored = self.desk_conn.execute('SELECT password, factory_auth_code FROM users WHERE login=?', ('FACTORYA',)).fetchone()
        self.assertEqual(stored['factory_auth_code'], 'FA')
        self.assertNotEqual(stored['password'], 'factory-pass-1')
        audit = ' '.join(row['action'] + row['target'] for row in self.desk_conn.execute('SELECT action, target FROM audit'))
        self.assertNotIn('factory-pass-1', audit)
        account = (ROOT / 'users-admin.js').read_text(encoding='utf-8')
        self.assertNotIn('所属工場', account)
        self.assertNotIn('/api/users/create-factory', account)
        self.assertIn('下請け先', account)

    def test_previous_delivery_slip_shape_remains(self):
        html = (ROOT / 'cleaning-sort-delivery-slips.html').read_text(encoding='utf-8')
        js = (ROOT / 'cleaning-sort-delivery-slips.js').read_text(encoding='utf-8')
        outbound = (ROOT / 'cleaning-sort-outbound.html').read_text(encoding='utf-8')
        self.assertIn('id="cs-delivery-date"', outbound)
        self.assertIn('id="cs-delivery-slip-date"', html)
        self.assertIn('id="cs-delivery-search"', html)
        self.assertIn('id="cs-delivery-print-all"', html)
        self.assertIn('id="cs-delivery-print-checked"', html)
        self.assertIn('id="cs-delivery-print-one"', html)
        self.assertIn('id="cs-delivery-print-all-receipt"', html)
        self.assertIn('id="cs-delivery-print-checked-receipt"', html)
        self.assertIn('id="cs-delivery-print-one-receipt"', html)
        self.assertIn('納品書(三枚複写)', html)
        self.assertIn('内訳', html)
        self.assertIn('売上伝票', js)
        self.assertIn('受領書', js)
        self.assertIn('納品書', js)
        self.assertIn('@page{size:A4 portrait;margin:0}', (ROOT / 'cleaning-sort.css').read_text(encoding='utf-8'))


class CleaningSortDeliveryFactoryHttpTest(unittest.TestCase):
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
                    {'id': 'co2', 'kind': 'company', 'name': '顧客B', 'customer_id': 2, 'parent_id': None},
                    {'id': 'site2', 'kind': 'site', 'name': '函館店', 'customer_id': 2, 'parent_id': 'co2'},
                ],
                'customer_scopes': [],
                'staff_scopes': [],
            }, ensure_ascii=False),),
        )
        self.desk_conn.commit()
        owner = dict(id=1, name='検証者', role='owner', manage=1, must_change=0)
        data = dict(
            customers=[dict(id=1, name='顧客A'), dict(id=2, name='顧客B')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[
                dict(id=10, customer_id=1, product_id=1, embroidery='刺繍'),
                dict(id=20, customer_id=2, product_id=1, embroidery='刺繍'),
            ],
            sites=[
                dict(id='site1', customer_id=1, name='札幌店'),
                dict(id='site2', customer_id=2, name='函館店'),
            ],
            presets=[],
        )
        for customer_id, handle, site_id, barcode, wearer, emp in (
            (1, 10, 'site1', 'UNIT001', '着用者A', 'EMP01'),
            (2, 20, 'site2', 'UNITB01', '着用者B', 'EMP02'),
        ):
            contract = rental.save(self.rental, data, owner, dict(entity='contract', customer_id=customer_id, name='通常契約', kind='個人レンタル', start_date='2026-01-01', end_date='', active=True, service_type='レンタル', lines=[dict(customer_product_id=handle, quantity=3)]))['id']
            wearer_id = rental.save(self.rental, data, owner, dict(entity='wearer', customer_id=customer_id, employee_code=emp, name=wearer, status='在籍', contract_id=contract, site_id=site_id, department='営業'))['id']
            unit = rental.save(self.rental, data, owner, dict(entity='unit', customer_id=customer_id, barcode=barcode, customer_product_id=handle, size='M', status='待機'))['id']
            rental.save(self.rental, data, owner, dict(entity='loan', action='issue', unit_id=unit, wearer_id=wearer_id, contract_id=contract, issued_date='2026-11-01'))
        with sqlite3.connect(self.rental) as rental_db:
            rental_db.execute("INSERT OR REPLACE INTO legacy_import_customer_map(old_code,customer_id,site_id,updated_at) VALUES('C001',1,'','2026-12-01')")
            rental_db.execute("INSERT OR REPLACE INTO legacy_import_customer_map(old_code,customer_id,site_id,updated_at) VALUES('C002',2,'','2026-12-01')")
        cleaning_sort.save_customer_delivery_flag(self.sort, 'C001', '', 1, 1, self.rental)
        cleaning_sort.save_customer_delivery_flag(self.sort, 'C002', 'FA', 1, 2, self.rental)
        floor = dict(id=1, name='検証者', role='floor', manage=0, must_change=0)
        cleaning_sort.set_outbound_level(self.sort, floor, 'customer', self.stock)

        class Handler(server.Handler):
            def session_user(self, c, apply_view_as=True):
                self.real_user = None
                self.view_as = None
                role = self.headers.get('X-Test-Role')
                factory = self.headers.get('X-Test-Factory') or ''
                manage = 1 if self.headers.get('X-Test-Manage') == '1' else 0
                user = dict(id=1, name='検証者', role=role, manage=manage, must_change=0, factory_auth_code=factory) if role else None
                self.real_user = user
                return user

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.host = '127.0.0.1:' + str(self.http.server_address[1])
        self.url = 'http://' + self.host
        self.patches = [
            patch.object(server, 'DB', self.desk),
            patch.object(server, 'STOCK_DB', self.stock),
            patch.object(server, 'RENTAL_DB', self.rental),
            patch.object(server, 'CLEANING_SORT_DB', self.sort),
            patch.object(server, 'ALLOWED_HOSTS', {self.host}),
            patch.object(server, 'ALLOWED_ORIGINS', {self.url}),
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
        self.desk_conn.close()
        self.temp.cleanup()

    def request(self, path, role=None, body=None, extra=None):
        headers = {}
        if role:
            headers['X-Test-Role'] = role
        if extra:
            headers.update(extra)
        if body is not None:
            headers['Content-Type'] = 'application/json'
            headers['X-Desk-Request'] = '1'
        req = Request(self.url + path, data=json.dumps(body).encode() if body is not None else None, headers=headers)
        try:
            with urlopen(req, timeout=5) as response:
                return response.status, response.read()
        except HTTPError as err:
            return err.code, err.read()

    def confirm_http(self, customer_id, barcode):
        self.request('/api/cleaning-sort/inbound-customer', 'floor', {'action': 'clear'})
        self.request('/api/cleaning-sort/inbound-customer', 'floor', {'action': 'select', 'customer_id': customer_id})
        self.request('/api/cleaning-sort/outbound-customer', 'floor', {'action': 'clear'})
        self.request('/api/cleaning-sort/outbound-customer', 'floor', {'action': 'select', 'customer_id': customer_id})
        self.request('/api/cleaning-sort/record', 'floor', {'direction': '入荷', 'barcode': barcode})
        self.request('/api/cleaning-sort/record', 'floor', {'direction': '出荷', 'barcode': barcode})
        return json.loads(self.request('/api/cleaning-sort/confirm', 'floor', {'customer_id': customer_id, 'delivery_date': '2026-12-30'})[1])

    def test_http_list_and_print_follow_logged_in_factory(self):
        first = self.confirm_http(1, 'UNIT001')
        second = self.confirm_http(2, 'UNITB01')
        branch = json.loads(self.request('/api/cleaning-sort/delivery-slips?delivery_date=2026-12-30', 'floor')[1])
        self.assertEqual([row['confirmation_id'] for row in branch['rows']], [first['confirmation']['id']])
        factory = json.loads(self.request(
            '/api/cleaning-sort/delivery-slips?delivery_date=2026-12-30',
            'floor',
            extra={'X-Test-Factory': 'FA'},
        )[1])
        self.assertEqual([row['confirmation_id'] for row in factory['rows']], [second['confirmation']['id']])
        blocked = self.request(
            '/api/cleaning-sort/delivery-slip?confirmation_id=' + str(second['confirmation']['id']),
            'floor',
        )
        self.assertEqual(blocked[0], 400)
        self.assertIn(cleaning_sort.SLIP_NOT_ALLOWED, json.loads(blocked[1])['error'])
        dummy = '顧客コード,顧客名,認証コード_顧客,納品書複写フラグ\nC001,秘密の顧客名,,1\n'
        imported = self.request(
            '/api/cleaning-sort/customer-delivery-flags',
            'owner',
            {'csv': dummy},
            extra={'X-Test-Manage': '1'},
        )
        self.assertEqual(imported[0], 200, imported[1])
        payload = json.loads(imported[1])
        self.assertNotIn('秘密の顧客名', json.dumps(payload, ensure_ascii=False))


if __name__ == '__main__':
    unittest.main()
