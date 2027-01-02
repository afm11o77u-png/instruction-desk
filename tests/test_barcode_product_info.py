"""バーコード発行の商品情報照会と操作（ダミーデータのみ）。"""
from __future__ import annotations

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

import cleaning_sort
import rental_management
import server
import web_requests
from rental_management import barcode_product
from rental_management import service as rental

ROOT = Path(__file__).resolve().parents[1]


class BarcodeProductInfoTest(unittest.TestCase):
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
        self.owner = dict(id=1, name='検証者', role='owner', manage=0, must_change=0)
        self.warehouse = dict(id=3, name='倉庫', role='warehouse', manage=0, must_change=0)
        self.sales = dict(id=4, name='営業', role='sales', manage=0, must_change=0)
        self.data = dict(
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

    def tearDown(self):
        self.desk_conn.close()
        self.temp.cleanup()

    def save(self, body, user=None):
        return rental.save(self.rental, self.data, user or self.owner, body)

    def setup_in_use(self, barcode='UNIT001', customer_id=1, handle=10, site_id='site1', wearer_name='着用者A', employee_code='EMP01', department='営業'):
        contract = self.save(dict(entity='contract', customer_id=customer_id, name='通常契約', kind='個人レンタル', start_date='2026-01-01', end_date='', active=True, service_type='レンタル', lines=[dict(customer_product_id=handle, quantity=3)]))['id']
        wearer = self.save(dict(entity='wearer', customer_id=customer_id, employee_code=employee_code, name=wearer_name, status='在籍', contract_id=contract, site_id=site_id, department=department))['id']
        unit = self.save(dict(entity='unit', customer_id=customer_id, barcode=barcode, customer_product_id=handle, size='M', status='待機', acquired_date='2026-04-01', inseam_cm=78, wash_count=4))['id']
        loan = self.save(dict(entity='loan', action='issue', unit_id=unit, wearer_id=wearer, contract_id=contract, issued_date='2026-11-01'))['id']
        return dict(contract=contract, wearer=wearer, unit=unit, loan=loan, barcode=barcode)

    def lookup(self, barcode, user=None, data=None):
        return barcode_product.lookup(self.rental, self.sort, self.stock, self.desk_conn, data or self.data, user or self.owner, barcode)

    def act(self, body, user=None, data=None):
        return barcode_product.apply_action(self.rental, self.sort, self.stock, self.desk_conn, data or self.data, user or self.owner, body)

    def unit_row(self, barcode):
        with sqlite3.connect(self.rental) as conn:
            conn.row_factory = sqlite3.Row
            return dict(conn.execute('SELECT * FROM units WHERE barcode=?', (barcode,)).fetchone())

    def unit_count(self):
        with sqlite3.connect(self.rental) as conn:
            return conn.execute('SELECT COUNT(*) FROM units').fetchone()[0]

    def loan_row(self, loan_id):
        with sqlite3.connect(self.rental) as conn:
            conn.row_factory = sqlite3.Row
            return dict(conn.execute('SELECT * FROM loans WHERE id=?', (loan_id,)).fetchone())

    def exchange_rows(self, barcode):
        with sqlite3.connect(self.sort) as conn:
            conn.row_factory = sqlite3.Row
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if 'exchanges' not in tables:
                return []
            return [dict(row) for row in conn.execute('SELECT * FROM exchanges WHERE old_barcode=? ORDER BY id', (barcode,))]

    def assert_exchange_unchanged(self, item, before_units):
        self.assertEqual(self.unit_count(), before_units)
        unit = self.unit_row(item['barcode'])
        self.assertEqual(int(unit['deleted'] or 0), 0)
        self.assertIsNone(self.loan_row(item['loan'])['returned_date'])
        pending = [row for row in self.exchange_rows(item['barcode']) if not int(row.get('cancelled') or 0)]
        self.assertEqual(pending, [])

    def test_lookup_fields_and_dates(self):
        item = self.setup_in_use()
        cleaning_sort.factory_flag_set(self.sort, self.rental, self.stock, self.desk_conn, self.owner, item['barcode'], '工場入荷')
        cleaning_sort.record(self.sort, self.rental, self.stock, self.desk_conn, self.owner, '入荷', item['barcode'], '2026-12-01')
        info = self.lookup(item['barcode'])
        self.assertEqual(info['customer_name'], '顧客A')
        self.assertEqual(info['site_name'], '札幌店')
        self.assertEqual(info['department'], '営業')
        self.assertEqual(info['wearer_name'], '着用者A')
        self.assertEqual(info['size'], 'M')
        self.assertEqual(float(info['inseam_cm']), 78)
        self.assertEqual(info['factory_flag'], '工場入荷')
        self.assertIn('工場入荷', info['status_flag'])
        self.assertEqual(info['return_flag'], '貸与中')
        self.assertEqual(info['acquired_date'], '2026-04-01')
        self.assertEqual(info['wash_count'], 4)
        self.assertEqual(info['deleted_flag'], 'なし')
        self.assertEqual(info['last_inbound_date'], '2026-12-01')
        self.assertEqual(info['last_outbound_date'], '2026-11-01')
        self.assertEqual(info['factory_flag_choices'], list(cleaning_sort.FACTORY_FLAG_STATES))
        self.assertEqual(info['return_flag_choices'], ['返却済', '貸与中'])
        self.assertTrue(info['permissions']['can_exchange'])
        self.assertEqual(info['wearer_id'], item['wearer'])

    def test_lookup_blank_wearer_when_not_loaned(self):
        self.save(dict(entity='unit', customer_id=1, barcode='FREE001', customer_product_id=10, size='M', status='待機'))
        info = self.lookup('FREE001')
        self.assertEqual(info['wearer_name'], '')
        self.assertIsNone(info['wearer_id'])
        self.assertFalse(info['permissions']['can_wearer'])
        self.assertFalse(info['permissions']['can_exchange'])

    def test_lookup_hides_other_customer(self):
        item = self.setup_in_use(barcode='OTHER1', customer_id=2, handle=20, site_id='site2', wearer_name='着用者B', employee_code='EMP02')
        limited = dict(self.data, customers=[dict(id=1, name='顧客A')])
        with self.assertRaises(PermissionError):
            self.lookup(item['barcode'], data=limited)

    def test_factory_and_return_flag_use_existing_logic(self):
        item = self.setup_in_use()
        flagged = self.act(dict(action='factory_flag', barcode=item['barcode'], status='染み抜き'))
        self.assertEqual(flagged['factory_flag'], '染み抜き')
        self.assertEqual(cleaning_sort.factory_flag_of(self.sort, item['barcode']), '染み抜き')
        returned = self.act(dict(action='return_flag', barcode=item['barcode'], status='返却済'))
        self.assertEqual(returned['return_flag'], '返却済')
        restored = self.act(dict(action='return_flag', barcode=item['barcode'], status='貸与中'))
        self.assertEqual(restored['return_flag'], '貸与中')

    def test_reissue_does_not_create_unit(self):
        item = self.setup_in_use()
        before = self.unit_count()
        saved = self.act(dict(action='reissue', barcode=item['barcode']))
        self.assertFalse(saved['created'])
        self.assertEqual(saved['barcode'], item['barcode'])
        self.assertEqual(self.unit_count(), before)
        self.assertEqual(saved['print_unit']['barcode'], item['barcode'])

    def test_exchange_issue_new_failure_changes_nothing(self):
        item = self.setup_in_use()
        before = self.unit_count()
        with patch.object(rental, 'save', side_effect=ValueError('発行できません')):
            with self.assertRaises(ValueError):
                self.act(dict(action='exchange', barcode=item['barcode']))
        self.assert_exchange_unchanged(item, before)

    def test_exchange_cancel_failure_leaves_no_partial_state(self):
        item = self.setup_in_use()
        before = self.unit_count()
        with patch.object(rental, 'save', side_effect=ValueError('発行できません')):
            with patch.object(cleaning_sort, 'cancel_exchange', side_effect=RuntimeError('取消できません')):
                with self.assertRaises(ValueError):
                    self.act(dict(action='exchange', barcode=item['barcode']))
        self.assert_exchange_unchanged(item, before)

    def test_exchange_success(self):
        item = self.setup_in_use()
        before = self.unit_count()
        saved = self.act(dict(action='exchange', barcode=item['barcode']))
        self.assertNotEqual(saved['barcode'], item['barcode'])
        self.assertEqual(self.unit_count(), before + 1)
        old_loan = rental.get(self.rental, self.data, dict(entity='loans', id=item['loan']))['rows'][0]
        self.assertTrue(old_loan['returned_date'])
        new_info = self.lookup(saved['barcode'])
        self.assertEqual(new_info['wearer_id'], item['wearer'])
        self.assertEqual(new_info['size'], 'M')
        self.assertEqual(float(new_info['inseam_cm']), 78)
        self.assertEqual(new_info['customer_product_id'], 10)
        issued = [row for row in self.exchange_rows(item['barcode']) if row.get('new_barcode') == saved['barcode']]
        self.assertEqual(len(issued), 1)
        self.assertEqual(issued[0]['status'], cleaning_sort.EXCHANGE_ISSUED)

    def test_soft_delete_keeps_row_and_can_restore(self):
        item = self.setup_in_use()
        deleted = self.act(dict(action='delete', barcode=item['barcode']))
        self.assertEqual(deleted['deleted_flag'], 'あり')
        unit = self.unit_row(item['barcode'])
        self.assertEqual(int(unit['deleted'] or 0), 1)
        self.assertTrue(unit['deleted_at'])
        undo_id = cleaning_sort.latest_scan_undo_id(self.sort, item['barcode'], 'delete')
        self.assertTrue(undo_id)
        cleaning_sort.undo_scan_action(self.sort, self.rental, self.owner, 'delete', undo_id)
        restored = self.unit_row(item['barcode'])
        self.assertEqual(int(restored['deleted'] or 0), 0)
        self.assertEqual(self.lookup(item['barcode'])['deleted_flag'], 'なし')

    def test_warehouse_cannot_exchange(self):
        item = self.setup_in_use()
        info = self.lookup(item['barcode'], user=self.warehouse)
        self.assertFalse(info['permissions']['can_exchange'])
        with self.assertRaises(PermissionError):
            self.act(dict(action='exchange', barcode=item['barcode']), user=self.warehouse)


class BarcodeProductInfoHTTPTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.desk = self.root / 'desk.sqlite3'
        self.stock = self.root / 'stock.sqlite3'
        self.rental = self.root / 'rental.sqlite3'
        self.sort = self.root / 'cleaning_sort.sqlite3'
        with sqlite3.connect(self.desk) as desk:
            desk.row_factory = sqlite3.Row
            desk.execute('CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY, x TEXT)')
            import auth
            auth.schema(desk)
            web_requests.schema(desk)
            desk.commit()
        with sqlite3.connect(self.stock) as stock:
            stock.executescript("""
            CREATE TABLE customers(id INTEGER, name TEXT, active INTEGER, kana TEXT DEFAULT '');
            CREATE TABLE products(id INTEGER, code TEXT, name TEXT, color TEXT, active INTEGER, merged_into_id INTEGER, category TEXT);
            CREATE TABLE product_sizes(id INTEGER, product_id INTEGER, label TEXT, sort_order INTEGER);
            CREATE TABLE customer_products(id INTEGER, customer_id INTEGER, product_id INTEGER, embroidery TEXT, active INTEGER);
            INSERT INTO customers(id, name, active) VALUES(1, '顧客A', 1);
            INSERT INTO products VALUES(1, 'A01', '白衣', '白', 1, NULL, '制服');
            INSERT INTO product_sizes VALUES(1, 1, 'M', 1);
            INSERT INTO customer_products VALUES(10, 1, 1, '', 1);
            """)
        rental_management.initialize(self.rental)
        cleaning_sort.initialize(self.sort)
        owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        data = dict(
            customers=[dict(id=1, name='顧客A')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='')],
            sites=[dict(id='site1', customer_id=1, name='札幌店')],
            presets=[],
        )
        contract = rental.save(self.rental, data, owner, dict(entity='contract', customer_id=1, name='通常契約', kind='個人レンタル', start_date='2026-01-01', active=True, service_type='レンタル', lines=[dict(customer_product_id=10, quantity=2)]))['id']
        wearer = rental.save(self.rental, data, owner, dict(entity='wearer', customer_id=1, employee_code='EMP01', name='着用者A', status='在籍', contract_id=contract, site_id='site1'))['id']
        unit = rental.save(self.rental, data, owner, dict(entity='unit', customer_id=1, barcode='UNIT001', customer_product_id=10, size='M', status='待機'))['id']
        rental.save(self.rental, data, owner, dict(entity='loan', action='issue', unit_id=unit, wearer_id=wearer, contract_id=contract, issued_date='2026-11-01'))

        class Handler(server.Handler):
            def session_user(self, c, apply_view_as=True):
                self.real_user = None
                self.view_as = None
                role = self.headers.get('X-Test-Role')
                user = dict(id=1, name='検証者', role=role, manage=0, must_change=0) if role else None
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
        for item in self.patches:
            item.stop()
        self.temp.cleanup()

    def get(self, path, role='owner'):
        req = Request(self.url + path, headers={'X-Test-Role': role} if role else {})
        with urlopen(req) as res:
            return res.status, json.loads(res.read().decode('utf-8'))

    def test_http_lookup_and_floor_denied(self):
        status, body = self.get('/api/rental/barcode-product?barcode=UNIT001')
        self.assertEqual(status, 200)
        self.assertEqual(body['barcode'], 'UNIT001')
        self.assertEqual(body['customer_name'], '顧客A')
        with self.assertRaises(HTTPError) as err:
            self.get('/api/rental/barcode-product?barcode=UNIT001', role='floor')
        self.assertEqual(err.exception.code, 403)

    def test_assets_and_button_markup(self):
        html = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')
        self.assertIn('/barcode-product-info.js?v=20270102_barcode_issue_merge2', html)
        self.assertIn('/barcode-product-info.css?v=20270102_barcode_issue_merge2', html)
        js = (ROOT / 'barcode-product-info.js').read_text(encoding='utf-8')
        self.assertIn('商品情報', js)
        self.assertIn('洗濯回数', js)
        self.assertNotIn('選択回数', js)


if __name__ == '__main__':
    unittest.main()
