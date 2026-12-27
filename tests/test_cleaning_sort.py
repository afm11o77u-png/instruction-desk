"""クリーニング仕分け: 入荷・出荷の記録と、ユニフォーム管理を変えないこと（ダミーデータのみ）。"""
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
from rental_management import service as rental

ROOT = Path(__file__).resolve().parents[1]


class CleaningSortTest(unittest.TestCase):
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
            INSERT INTO products VALUES(1, 'A01', '白衣', '白', 1, NULL, '制服');
            INSERT INTO product_sizes VALUES(1, 1, 'M', 1);
            INSERT INTO customer_products VALUES(10, 1, 1, '刺繍', 1);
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
                ],
                'customer_scopes': [],
                'staff_scopes': [],
            }, ensure_ascii=False),),
        )
        self.desk_conn.commit()
        self.owner = dict(id=1, name='検証者', role='owner', manage=0, must_change=0)
        self.floor = dict(id=2, name='現場担当', role='floor', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='顧客A')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='刺繍')],
            sites=[dict(id='site1', customer_id=1, name='札幌店')],
            presets=[],
        )

    def tearDown(self):
        self.desk_conn.close()
        self.temp.cleanup()

    def save(self, body):
        return rental.save(self.rental, self.data, self.owner, body)['id']

    def setup_in_use(self, barcode='UNIT001', wearer_name='着用者A', employee_code='EMP01'):
        contract = self.save(dict(entity='contract', customer_id=1, name='通常契約', kind='個人レンタル', start_date='2026-01-01', end_date='', active=True, lines=[dict(customer_product_id=10, quantity=3)]))
        wearer = self.save(dict(entity='wearer', customer_id=1, employee_code=employee_code, name=wearer_name, status='在籍', contract_id=contract, site_id='site1'))
        unit = self.save(dict(entity='unit', customer_id=1, barcode=barcode, customer_product_id=10, size='M', status='待機'))
        loan = self.save(dict(entity='loan', action='issue', unit_id=unit, wearer_id=wearer, contract_id=contract, issued_date='2026-11-01'))
        return dict(contract=contract, wearer=wearer, unit=unit, loan=loan, barcode=barcode)

    def record(self, direction, barcode, user=None):
        return cleaning_sort.record(self.sort, self.rental, self.stock, self.desk_conn, user or self.floor, direction, barcode)

    def test_in_and_out_records_in_use_barcode_and_shows_details(self):
        item = self.setup_in_use()
        inbound = self.record('入荷', item['barcode'])
        outbound = self.record('出荷', item['barcode'])
        for row, direction in ((inbound, '入荷'), (outbound, '出荷')):
            self.assertEqual(row['direction'], direction)
            self.assertEqual(row['barcode'], 'UNIT001')
            self.assertEqual(row['customer_name'], '顧客A')
            self.assertEqual(row['wearer_name'], '着用者A')
            self.assertEqual(row['product_name'], '白衣')
            self.assertEqual(row['size'], 'M')
            self.assertEqual(row['site_name'], '札幌店')
            self.assertEqual(row['user_name'], '現場担当')
            self.assertTrue(row['recorded_at'])
        again = self.record('入荷', item['barcode'])
        self.assertEqual(again['barcode'], 'UNIT001')

    def test_missing_unreturned_returned_and_relabel_are_rejected(self):
        item = self.setup_in_use()
        with self.assertRaises(ValueError) as missing:
            self.record('入荷', 'NO-SUCH')
        self.assertEqual(str(missing.exception), cleaning_sort.NOT_FOUND)

        rental.save(self.rental, self.data, self.owner, dict(entity='loan', action='mark_unreturned', id=item['loan'], version=1))
        for direction in ('入荷', '出荷'):
            with self.assertRaises(ValueError) as err:
                self.record(direction, item['barcode'])
            self.assertIn(cleaning_sort.UNRETURNED, str(err.exception))

        returned = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02')
        loan = rental.get(self.rental, self.data, dict(entity='loans', id=returned['loan']))['rows'][0]
        rental.save(self.rental, self.data, self.owner, dict(entity='loan', action='return', id=returned['loan'], version=loan['version'], returned_date='2026-11-11'))
        for direction in ('入荷', '出荷'):
            with self.assertRaises(ValueError) as err:
                self.record(direction, returned['barcode'])
            self.assertIn(cleaning_sort.RETURNED, str(err.exception))

        relabel = self.setup_in_use(barcode='UNIT003', wearer_name='着用者C', employee_code='EMP03')
        with sqlite3.connect(self.rental) as conn:
            conn.execute('UPDATE units SET relabel_needed=1 WHERE id=?', (relabel['unit'],))
            conn.commit()
        for direction in ('入荷', '出荷'):
            with self.assertRaises(ValueError) as err:
                self.record(direction, relabel['barcode'])
            self.assertIn(cleaning_sort.RELABEL, str(err.exception))

        with sqlite3.connect(self.rental) as conn:
            conn.execute('UPDATE units SET unreturned=1, relabel_needed=1 WHERE id=?', (returned['unit'],))
            conn.commit()
        with self.assertRaises(ValueError) as overlap:
            self.record('入荷', returned['barcode'])
        message = str(overlap.exception)
        self.assertIn(cleaning_sort.UNRETURNED, message)
        self.assertIn(cleaning_sort.RETURNED, message)
        self.assertIn(cleaning_sort.RELABEL, message)
        self.assertEqual(cleaning_sort.history(self.sort), [])

    def test_history_is_newest_first_and_cancel_hides_row(self):
        item = self.setup_in_use()
        first = self.record('入荷', item['barcode'])
        second = self.record('出荷', item['barcode'])
        rows = cleaning_sort.history(self.sort)
        self.assertEqual([row['id'] for row in rows], [second['id'], first['id']])
        cleaning_sort.cancel(self.sort, self.floor, first['id'])
        left = cleaning_sort.history(self.sort)
        self.assertEqual([row['id'] for row in left], [second['id']])
        cancelled = cleaning_sort.cancellation_history(self.sort)
        self.assertEqual(len(cancelled), 1)
        self.assertEqual(cancelled[0]['record_id'], first['id'])
        self.assertEqual(cancelled[0]['barcode'], item['barcode'])

    def test_recording_does_not_change_uniform_state(self):
        item = self.setup_in_use()
        before = cleaning_sort.rental_snapshot(self.rental)
        self.record('入荷', item['barcode'])
        self.record('出荷', item['barcode'])
        after = cleaning_sort.rental_snapshot(self.rental)
        self.assertEqual(before, after)

    def test_unit_without_wearer_shows_no_wearer_label(self):
        self.save(dict(entity='unit', customer_id=1, barcode='WAIT001', customer_product_id=10, size='M', status='待機'))
        row = self.record('入荷', 'WAIT001')
        self.assertEqual(row['wearer_name'], '着用者なし')
        self.assertEqual(row['customer_name'], '顧客A')
        self.assertEqual(row['product_name'], '白衣')

    def test_roles_can_open_after_password_change(self):
        for role in ('owner', 'sales', 'floor', 'floor2', 'floor3', 'warehouse'):
            self.assertTrue(cleaning_sort.can_open(dict(role=role, manage=0, must_change=0)))
        self.assertFalse(cleaning_sort.can_open(None))
        self.assertFalse(cleaning_sort.can_open(dict(role='floor', manage=0, must_change=1)))

    def test_source_keeps_stock_desk_and_existing_flows_untouched(self):
        self.assertNotIn('cleaning_sort', (ROOT / 'barcode_delivery.py').read_text(encoding='utf-8'))
        self.assertNotIn('cleaning-sort', (ROOT / 'shipping.py').read_text(encoding='utf-8'))
        switcher = (ROOT / 'workspace-switcher.js').read_text(encoding='utf-8')
        self.assertIn("['cleaning','クリーニング仕分け'", switcher)
        index = (ROOT / 'index.html').read_text(encoding='utf-8')
        self.assertIn('data-workspace="cleaning"', index)
        self.assertIn('クリーニング仕分け', index)
        html = (ROOT / 'cleaning-sort.html').read_text(encoding='utf-8')
        self.assertIn('data-workspace-switch', html)
        self.assertIn('/cleaning-sort', (ROOT / 'server.py').read_text(encoding='utf-8'))


class CleaningSortHTTPTest(unittest.TestCase):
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
            sites=[],
            presets=[],
        )
        contract = rental.save(self.rental, data, owner, dict(entity='contract', customer_id=1, name='通常契約', kind='個人レンタル', start_date='2026-01-01', active=True, lines=[dict(customer_product_id=10, quantity=1)]))['id']
        wearer = rental.save(self.rental, data, owner, dict(entity='wearer', customer_id=1, employee_code='EMP01', name='着用者A', status='在籍', contract_id=contract))['id']
        unit = rental.save(self.rental, data, owner, dict(entity='unit', customer_id=1, barcode='UNIT001', customer_product_id=10, size='M', status='待機'))['id']
        rental.save(self.rental, data, owner, dict(entity='loan', action='issue', unit_id=unit, wearer_id=wearer, contract_id=contract, issued_date='2026-11-01'))

        class Handler(server.Handler):
            def session_user(self, c, apply_view_as=True):
                self.real_user = None
                self.view_as = None
                role = self.headers.get('X-Test-Role')
                must_change = 1 if self.headers.get('X-Test-Must-Change') == '1' else 0
                user = dict(id=1, name='検証者', role=role, manage=0, must_change=must_change) if role else None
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

    def test_login_and_roles(self):
        self.assertEqual(self.request('/cleaning-sort')[0], 401)
        self.assertIn('ログイン', self.request('/cleaning-sort')[1].decode('utf-8'))
        self.assertEqual(self.request('/cleaning-sort', extra={'X-Test-Role': 'floor', 'X-Test-Must-Change': '1'})[0], 403)
        for role in ('floor', 'floor2', 'floor3', 'warehouse', 'sales', 'owner'):
            code, body = self.request('/cleaning-sort', role)
            self.assertEqual(code, 200, role)
            self.assertIn('クリーニング仕分け', body.decode('utf-8'))
            self.assertIn('業務を切り替える', body.decode('utf-8'))

    def test_record_history_and_cancel_over_http(self):
        code, body = self.request('/api/cleaning-sort/record', 'floor', {'direction': '入荷', 'barcode': 'UNIT001'})
        self.assertEqual(code, 200, body)
        inbound = json.loads(body)
        self.assertEqual(inbound['customer_name'], '顧客A')
        self.assertEqual(inbound['wearer_name'], '着用者A')
        self.assertEqual(inbound['product_name'], '白衣')
        self.assertEqual(inbound['size'], 'M')
        code, body = self.request('/api/cleaning-sort/record', 'warehouse', {'direction': '出荷', 'barcode': 'UNIT001'})
        self.assertEqual(code, 200, body)
        outbound = json.loads(body)
        code, body = self.request('/api/cleaning-sort/history', 'floor2')
        self.assertEqual(code, 200)
        rows = json.loads(body)['rows']
        self.assertEqual([row['id'] for row in rows], [outbound['id'], inbound['id']])
        code, body = self.request('/api/cleaning-sort/cancel', 'floor3', {'id': inbound['id']})
        self.assertEqual(code, 200, body)
        rows = json.loads(self.request('/api/cleaning-sort/history', 'floor')[1])['rows']
        self.assertEqual([row['id'] for row in rows], [outbound['id']])
        missing = self.request('/api/cleaning-sort/record', 'floor', {'direction': '入荷', 'barcode': 'NONE'})
        self.assertEqual(missing[0], 400)
        self.assertIn(cleaning_sort.NOT_FOUND, json.loads(missing[1])['error'])


if __name__ == '__main__':
    unittest.main()
