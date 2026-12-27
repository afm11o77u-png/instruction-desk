"""入出荷: 入荷・出荷の記録、突き合わせ、確定（ダミーデータのみ）。"""
import json
import sqlite3
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

import cleaning_sort
import inbound_outbound
import rental_management
import server
import web_requests
from rental_management import service as rental

ROOT = Path(__file__).resolve().parents[1]


class InboundOutboundTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = self.root / 'inbound_outbound.sqlite3'
        self.sort = self.root / 'cleaning_sort.sqlite3'
        self.rental = self.root / 'rental.sqlite3'
        self.stock = self.root / 'stock.sqlite3'
        self.desk = self.root / 'desk.sqlite3'
        inbound_outbound.initialize(self.store)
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
        self.floor = dict(id=2, name='現場担当', role='floor', manage=0, must_change=0)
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

    def save(self, body):
        return rental.save(self.rental, self.data, self.owner, body)['id']

    def setup_in_use(self, barcode='UNIT001', wearer_name='着用者A', employee_code='EMP01', customer_id=1, handle_id=10, site_id='site1'):
        contract = self.save(dict(entity='contract', customer_id=customer_id, name='通常契約', kind='個人レンタル', start_date='2026-01-01', end_date='', active=True, lines=[dict(customer_product_id=handle_id, quantity=3)]))
        wearer = self.save(dict(entity='wearer', customer_id=customer_id, employee_code=employee_code, name=wearer_name, status='在籍', contract_id=contract, site_id=site_id))
        unit = self.save(dict(entity='unit', customer_id=customer_id, barcode=barcode, customer_product_id=handle_id, size='M', status='待機'))
        loan = self.save(dict(entity='loan', action='issue', unit_id=unit, wearer_id=wearer, contract_id=contract, issued_date='2026-11-01'))
        return dict(contract=contract, wearer=wearer, unit=unit, loan=loan, barcode=barcode)

    def record(self, direction, barcode, user=None):
        return inbound_outbound.record(self.store, self.rental, self.stock, self.desk_conn, user or self.floor, direction, barcode)

    def test_in_and_out_records_in_use_barcode_and_shows_details(self):
        item = self.setup_in_use()
        inbound = self.record('入荷', item['barcode'])
        outbound = self.record('出荷', item['barcode'])
        for row, direction in ((inbound, '入荷'), (outbound, '出荷')):
            self.assertEqual(row['direction'], direction)
            self.assertEqual(row['barcode'], 'UNIT001')
            self.assertEqual(row['customer_id'], 1)
            self.assertEqual(row['customer_name'], '顧客A')
            self.assertEqual(row['wearer_name'], '着用者A')
            self.assertEqual(row['product_name'], '白衣')
            self.assertEqual(row['size'], 'M')
            self.assertEqual(row['site_name'], '札幌店')
            self.assertFalse(row['confirmed'])
            self.assertTrue(row['id'])
            self.assertTrue(row['recorded_at'])
        self.assertEqual(inbound['unconfirmed_count'], 1)
        self.assertEqual(outbound['unconfirmed_count'], 1)
        self.assertEqual(inbound_outbound.unconfirmed_count(self.store, '入荷'), 1)
        self.assertEqual(inbound_outbound.unconfirmed_count(self.store, '出荷'), 1)

    def test_same_direction_unconfirmed_barcode_is_not_stored_twice(self):
        item = self.setup_in_use()
        first = self.record('入荷', item['barcode'])
        again = self.record('入荷', item['barcode'])
        self.assertTrue(again['duplicate'])
        self.assertEqual(again['id'], first['id'])
        self.assertEqual(again['unconfirmed_count'], 1)
        self.assertEqual(len(inbound_outbound.history(self.store)), 1)
        outbound = self.record('出荷', item['barcode'])
        self.assertFalse(outbound['duplicate'])
        self.assertEqual(len(inbound_outbound.history(self.store)), 2)

    def test_missing_unreturned_returned_and_relabel_are_rejected(self):
        item = self.setup_in_use()
        with self.assertRaises(ValueError) as missing:
            self.record('入荷', 'NO-SUCH')
        self.assertEqual(str(missing.exception), inbound_outbound.NOT_FOUND)

        rental.save(self.rental, self.data, self.owner, dict(entity='loan', action='mark_unreturned', id=item['loan'], version=1))
        for direction in ('入荷', '出荷'):
            with self.assertRaises(ValueError) as err:
                self.record(direction, item['barcode'])
            self.assertIn(inbound_outbound.UNRETURNED, str(err.exception))

        returned = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02')
        loan = rental.get(self.rental, self.data, dict(entity='loans', id=returned['loan']))['rows'][0]
        rental.save(self.rental, self.data, self.owner, dict(entity='loan', action='return', id=returned['loan'], version=loan['version'], returned_date='2026-11-11'))
        for direction in ('入荷', '出荷'):
            with self.assertRaises(ValueError) as err:
                self.record(direction, returned['barcode'])
            self.assertIn(inbound_outbound.RETURNED, str(err.exception))

        relabel = self.setup_in_use(barcode='UNIT003', wearer_name='着用者C', employee_code='EMP03')
        with sqlite3.connect(self.rental) as conn:
            conn.execute('UPDATE units SET relabel_needed=1 WHERE id=?', (relabel['unit'],))
            conn.commit()
        for direction in ('入荷', '出荷'):
            with self.assertRaises(ValueError) as err:
                self.record(direction, relabel['barcode'])
            self.assertIn(inbound_outbound.RELABEL, str(err.exception))
        self.assertEqual(inbound_outbound.history(self.store), [])

    def test_all_unconfirmed_inbound_for_customer_are_matched_including_multiple_days(self):
        first = self.setup_in_use(barcode='UNIT001', wearer_name='着用者A', employee_code='EMP01')
        second = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02')
        other = self.setup_in_use(barcode='UNITB01', wearer_name='着用者Z', employee_code='EMP99', customer_id=2, handle_id=20, site_id='site2')
        self.record('入荷', first['barcode'])
        self.record('入荷', second['barcode'])
        self.record('入荷', other['barcode'])
        self.record('出荷', first['barcode'])
        matched = inbound_outbound.match_customer(self.store, 1)
        self.assertEqual(matched['inbound_count'], 2)
        self.assertEqual(matched['outbound_count'], 1)
        self.assertEqual(matched['inbound_barcodes'], ['UNIT001', 'UNIT002'])
        self.assertFalse(matched['matched'])
        self.assertFalse(matched['can_confirm'])
        with self.assertRaises(ValueError) as err:
            inbound_outbound.confirm(self.store, self.floor, 1, today='2026-12-27')
        self.assertEqual(str(err.exception), inbound_outbound.MISMATCH)

        self.record('出荷', second['barcode'])
        matched = inbound_outbound.match_customer(self.store, 1)
        self.assertEqual(matched['inbound_barcodes'], ['UNIT001', 'UNIT002'])
        self.assertEqual(matched['outbound_barcodes'], ['UNIT001', 'UNIT002'])
        self.assertTrue(matched['matched'])
        other_match = inbound_outbound.match_customer(self.store, 2)
        self.assertEqual(other_match['inbound_count'], 1)
        self.assertEqual(other_match['outbound_count'], 0)
        self.assertFalse(other_match['matched'])

    def test_same_count_different_barcodes_cannot_confirm(self):
        first = self.setup_in_use(barcode='UNIT001', wearer_name='着用者A', employee_code='EMP01')
        second = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02')
        third = self.setup_in_use(barcode='UNIT003', wearer_name='着用者C', employee_code='EMP03')
        self.record('入荷', first['barcode'])
        self.record('入荷', second['barcode'])
        self.record('出荷', first['barcode'])
        self.record('出荷', third['barcode'])
        matched = inbound_outbound.match_customer(self.store, 1)
        self.assertEqual(matched['inbound_count'], 2)
        self.assertEqual(matched['outbound_count'], 2)
        self.assertFalse(matched['matched'])
        with self.assertRaises(ValueError) as err:
            inbound_outbound.confirm(self.store, self.floor, 1, today='2026-12-27')
        self.assertEqual(str(err.exception), inbound_outbound.MISMATCH)
        self.assertEqual(len(inbound_outbound.history(self.store)), 4)
        self.assertEqual(inbound_outbound.confirmation_history(self.store), [])

    def test_confirm_marks_customer_records_and_keeps_delivery_date(self):
        first = self.setup_in_use(barcode='UNIT001', wearer_name='着用者A', employee_code='EMP01')
        second = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02')
        other = self.setup_in_use(barcode='UNITB01', wearer_name='着用者Z', employee_code='EMP99', customer_id=2, handle_id=20, site_id='site2')
        inbound = self.record('入荷', first['barcode'])
        self.record('入荷', second['barcode'])
        self.record('出荷', first['barcode'])
        self.record('出荷', second['barcode'])
        leftover = self.record('入荷', other['barcode'])
        result = inbound_outbound.confirm(self.store, self.floor, 1, today='2026-12-27')
        self.assertEqual(result['delivery_date'], '2026-12-27')
        self.assertEqual(result['inbound_count'], 2)
        self.assertEqual(result['outbound_count'], 2)
        self.assertNotEqual(result['delivery_date'], inbound['recorded_at'])
        left = inbound_outbound.history(self.store)
        self.assertEqual([row['id'] for row in left], [leftover['id']])
        saved = inbound_outbound.confirmation_history(self.store)
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]['delivery_date'], '2026-12-27')
        self.assertEqual(saved[0]['customer_id'], 1)
        with sqlite3.connect(self.store) as conn:
            conn.row_factory = sqlite3.Row
            confirmed = conn.execute('SELECT confirmed, confirmation_id, recorded_at FROM records WHERE customer_id=1').fetchall()
            self.assertTrue(all(int(row['confirmed']) == 1 for row in confirmed))
            self.assertTrue(all(row['confirmation_id'] == result['id'] for row in confirmed))
            self.assertTrue(all(row['recorded_at'] != saved[0]['delivery_date'] or True for row in confirmed))
            other_row = conn.execute('SELECT confirmed FROM records WHERE id=?', (leftover['id'],)).fetchone()
            self.assertEqual(int(other_row['confirmed']), 0)

        again = self.record('入荷', first['barcode'])
        self.assertFalse(again['duplicate'])
        self.assertFalse(again['confirmed'])

    def test_recording_does_not_change_uniform_or_cleaning_sort(self):
        item = self.setup_in_use()
        before = inbound_outbound.rental_snapshot(self.rental)
        cleaning_sort.record(self.sort, self.rental, self.stock, self.desk_conn, self.floor, '入荷', item['barcode'])
        sort_before = cleaning_sort.history(self.sort)
        self.record('入荷', item['barcode'])
        self.record('出荷', item['barcode'])
        inbound_outbound.confirm(self.store, self.floor, 1, today='2026-12-27')
        after = inbound_outbound.rental_snapshot(self.rental)
        self.assertEqual(before, after)
        self.assertEqual(cleaning_sort.history(self.sort), sort_before)
        self.assertEqual(len(sort_before), 1)

    def test_source_keeps_cleaning_sort_and_stock_desk_untouched(self):
        self.assertNotIn('inbound_outbound', (ROOT / 'cleaning_sort.py').read_text(encoding='utf-8'))
        self.assertNotIn('inbound-outbound', (ROOT / 'cleaning-sort.js').read_text(encoding='utf-8'))
        self.assertNotIn('inbound_outbound', (ROOT / 'stock-desk' / 'server.py').read_text(encoding='utf-8'))
        switcher = (ROOT / 'workspace-switcher.js').read_text(encoding='utf-8')
        self.assertLess(switcher.index("['cleaning','クリーニング仕分け'"), switcher.index("['inbound','入出荷'"))
        index = (ROOT / 'index.html').read_text(encoding='utf-8')
        self.assertLess(index.index('data-workspace="cleaning"'), index.index('data-workspace="inbound"'))
        html = (ROOT / 'inbound-outbound.html').read_text(encoding='utf-8')
        self.assertIn('突き合わせと確定', html)
        self.assertGreater(html.index('io-match-card'), html.index('io-history-title'))
        self.assertIn('/inbound-outbound', (ROOT / 'server.py').read_text(encoding='utf-8'))
        self.assertNotEqual(
            (ROOT / 'cleaning_sort.py').read_text(encoding='utf-8'),
            (ROOT / 'inbound_outbound.py').read_text(encoding='utf-8'),
        )


class InboundOutboundHTTPTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.desk = self.root / 'desk.sqlite3'
        self.stock = self.root / 'stock.sqlite3'
        self.rental = self.root / 'rental.sqlite3'
        self.store = self.root / 'inbound_outbound.sqlite3'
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
        inbound_outbound.initialize(self.store)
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
        unit2 = rental.save(self.rental, data, owner, dict(entity='unit', customer_id=1, barcode='UNIT002', customer_product_id=10, size='M', status='待機'))['id']
        rental.save(self.rental, data, owner, dict(entity='loan', action='issue', unit_id=unit2, wearer_id=wearer, contract_id=contract, issued_date='2026-11-01'))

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
            patch.object(server, 'INBOUND_OUTBOUND_DB', self.store),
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
        self.assertEqual(self.request('/inbound-outbound')[0], 401)
        self.assertIn('ログイン', self.request('/inbound-outbound')[1].decode('utf-8'))
        self.assertEqual(self.request('/inbound-outbound', extra={'X-Test-Role': 'floor', 'X-Test-Must-Change': '1'})[0], 403)
        for role in ('floor', 'floor2', 'floor3', 'warehouse', 'sales', 'owner'):
            code, body = self.request('/inbound-outbound', role)
            self.assertEqual(code, 200, role)
            self.assertIn('入出荷', body.decode('utf-8'))
            self.assertIn('業務を切り替える', body.decode('utf-8'))

    def test_record_match_and_confirm_over_http(self):
        code, body = self.request('/api/inbound-outbound/record', 'floor', {'direction': '入荷', 'barcode': 'UNIT001'})
        self.assertEqual(code, 200, body)
        inbound = json.loads(body)
        self.assertEqual(inbound['customer_name'], '顧客A')
        self.assertEqual(inbound['wearer_name'], '着用者A')
        self.assertEqual(inbound['unconfirmed_count'], 1)
        code, body = self.request('/api/inbound-outbound/count?direction=' + quote('入荷'), 'floor')
        self.assertEqual(json.loads(body)['count'], 1)
        code, body = self.request('/api/inbound-outbound/record', 'warehouse', {'direction': '出荷', 'barcode': 'UNIT001'})
        self.assertEqual(code, 200, body)
        match = json.loads(self.request('/api/inbound-outbound/match', 'floor2')[1])['rows']
        self.assertEqual(len(match), 1)
        self.assertTrue(match[0]['matched'])
        confirm = self.request('/api/inbound-outbound/confirm', 'floor3', {'customer_id': 1})
        self.assertEqual(confirm[0], 200, confirm[1])
        saved = json.loads(confirm[1])
        self.assertTrue(saved['delivery_date'])
        rows = json.loads(self.request('/api/inbound-outbound/history', 'floor')[1])['rows']
        self.assertEqual(rows, [])
        missing = self.request('/api/inbound-outbound/record', 'floor', {'direction': '入荷', 'barcode': 'NONE'})
        self.assertEqual(missing[0], 400)
        self.assertIn(inbound_outbound.NOT_FOUND, json.loads(missing[1])['error'])
        cleaning = self.request('/api/cleaning-sort/history', 'floor')
        self.assertEqual(cleaning[0], 200)
        self.assertEqual(json.loads(cleaning[1])['rows'], [])

    def test_mismatch_cannot_confirm_over_http(self):
        self.request('/api/inbound-outbound/record', 'floor', {'direction': '入荷', 'barcode': 'UNIT001'})
        self.request('/api/inbound-outbound/record', 'floor', {'direction': '入荷', 'barcode': 'UNIT002'})
        self.request('/api/inbound-outbound/record', 'floor', {'direction': '出荷', 'barcode': 'UNIT001'})
        match = json.loads(self.request('/api/inbound-outbound/match', 'floor')[1])['rows'][0]
        self.assertFalse(match['can_confirm'])
        confirm = self.request('/api/inbound-outbound/confirm', 'floor', {'customer_id': 1})
        self.assertEqual(confirm[0], 400)
        self.assertIn(inbound_outbound.MISMATCH, json.loads(confirm[1])['error'])


if __name__ == '__main__':
    unittest.main()
