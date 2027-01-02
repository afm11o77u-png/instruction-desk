"""クリーニング仕分け: 確定時の納品日と納品書発行（ダミーデータのみ）。"""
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


class CleaningSortDeliverySlipsTest(unittest.TestCase):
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
        self.floor = dict(id=2, name='現場担当', role='floor', manage=0, must_change=0)
        for user in (self.owner, self.floor):
            cleaning_sort.set_outbound_level(self.sort, user, 'customer', self.stock)
        self.enable_own_branch_slips()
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

    def enable_own_branch_slips(self):
        with sqlite3.connect(self.rental) as rental_db:
            rental_db.execute(
                "INSERT OR REPLACE INTO legacy_import_customer_map(old_code,customer_id,site_id,updated_at) VALUES('C001',1,'','2026-12-01')"
            )
            rental_db.execute(
                "INSERT OR REPLACE INTO legacy_import_customer_map(old_code,customer_id,site_id,updated_at) VALUES('C002',2,'','2026-12-01')"
            )
        cleaning_sort.save_customer_delivery_flag(self.sort, 'C001', '', 1, 1, self.rental)
        cleaning_sort.save_customer_delivery_flag(self.sort, 'C002', '', 1, 2, self.rental)

    def save(self, body):
        return rental.save(self.rental, self.data, self.owner, body)['id']

    def setup_in_use(self, barcode='UNIT001', wearer_name='着用者A', employee_code='EMP01', customer_id=1, handle=10, site_id='site1', department='営業'):
        contract = self.save(dict(entity='contract', customer_id=customer_id, name='通常契約', kind='個人レンタル', start_date='2026-01-01', end_date='', active=True, service_type='レンタル', lines=[dict(customer_product_id=handle, quantity=3)]))
        wearer = self.save(dict(entity='wearer', customer_id=customer_id, employee_code=employee_code, name=wearer_name, status='在籍', contract_id=contract, site_id=site_id, department=department))
        unit = self.save(dict(entity='unit', customer_id=customer_id, barcode=barcode, customer_product_id=handle, size='M', status='待機'))
        loan = self.save(dict(entity='loan', action='issue', unit_id=unit, wearer_id=wearer, contract_id=contract, issued_date='2026-11-01'))
        return dict(contract=contract, wearer=wearer, unit=unit, loan=loan, barcode=barcode)

    def record(self, direction, barcode):
        return cleaning_sort.record(self.sort, self.rental, self.stock, self.desk_conn, self.floor, direction, barcode)

    def confirm(self, customer_id=1, delivery_date=None):
        return cleaning_sort.confirm(self.sort, self.floor, customer_id, self.rental, self.stock, self.desk_conn, delivery_date)

    def confirm_pair(self, barcode, customer_id=1, wearer_name='着用者A', employee_code='EMP01', handle=10, site_id='site1', department='営業', delivery_date=None):
        item = self.setup_in_use(
            barcode=barcode,
            wearer_name=wearer_name,
            employee_code=employee_code,
            customer_id=customer_id,
            handle=handle,
            site_id=site_id,
            department=department,
        )
        cleaning_sort.clear_inbound_customer(self.sort, self.floor)
        cleaning_sort.select_inbound_customer(self.sort, self.floor, customer_id, self.stock)
        cleaning_sort.clear_outbound_customer(self.sort, self.floor)
        cleaning_sort.select_outbound_customer(self.sort, self.floor, customer_id, self.stock)
        self.record('入荷', item['barcode'])
        self.record('出荷', item['barcode'])
        return self.confirm(customer_id, delivery_date)

    def test_confirm_saves_specified_delivery_date(self):
        result = self.confirm_pair('UNIT001', delivery_date='2026-12-30')
        self.assertEqual(result['confirmation']['delivery_date'], '2026-12-30')
        saved = cleaning_sort.confirmations(self.sort)
        self.assertEqual(saved[0]['delivery_date'], '2026-12-30')

    def test_invalid_delivery_date_does_not_confirm(self):
        item = self.setup_in_use()
        self.record('入荷', item['barcode'])
        self.record('出荷', item['barcode'])
        for value in ('', '2026-02-30', '12/30/2026', 'not-a-date'):
            with self.assertRaises(ValueError) as err:
                self.confirm(1, value)
            self.assertEqual(str(err.exception), cleaning_sort.INVALID_DATE)
        self.assertEqual(cleaning_sort.confirmations(self.sort), [])
        self.assertEqual(len(cleaning_sort.history(self.sort)['rows']), 2)

    def test_existing_confirmation_delivery_date_is_not_rewritten(self):
        first = self.confirm_pair('UNIT001', delivery_date='2026-12-20')
        cleaning_sort.initialize(self.sort)
        saved = cleaning_sort.confirmations(self.sort)
        self.assertEqual(saved[0]['id'], first['confirmation']['id'])
        self.assertEqual(saved[0]['delivery_date'], '2026-12-20')
        listed = cleaning_sort.delivery_slips(self.sort, self.floor, '2026-12-20')
        self.assertEqual(listed['rows'][0]['delivery_date'], '2026-12-20')

    def test_confirm_does_not_block_later_shipping(self):
        self.confirm_pair('UNIT001', delivery_date='2026-12-30')
        again = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02')
        inbound = self.record('入荷', again['barcode'])
        outbound = self.record('出荷', again['barcode'])
        self.assertEqual(inbound['direction'], '入荷')
        self.assertEqual(outbound['direction'], '出荷')
        self.assertFalse(outbound['confirmed'])

    def test_delivery_slip_list_only_selected_date(self):
        first = self.confirm_pair('UNIT001', delivery_date='2026-12-30')
        second = self.confirm_pair('UNIT002', wearer_name='着用者B', employee_code='EMP02', delivery_date='2026-12-30')
        other = self.confirm_pair(
            'UNITB01',
            customer_id=2,
            wearer_name='着用者D',
            employee_code='EMP04',
            handle=20,
            site_id='site2',
            department='製造',
            delivery_date='2026-12-29',
        )
        listed = cleaning_sort.delivery_slips(self.sort, self.floor, '2026-12-30')
        ids = [row['confirmation_id'] for row in listed['rows']]
        self.assertEqual(len(listed['rows']), 1)
        self.assertEqual(listed['rows'][0]['customer_name'], '顧客A')
        self.assertEqual(listed['rows'][0]['outbound_count'], 2)
        self.assertEqual(
            set(listed['rows'][0]['confirmation_ids']),
            {first['confirmation']['id'], second['confirmation']['id']},
        )
        self.assertNotIn(other['confirmation']['id'], listed['rows'][0]['confirmation_ids'])
        empty = cleaning_sort.delivery_slips(self.sort, self.floor, '2026-12-28')
        self.assertEqual(empty['rows'], [])

    def test_same_customer_same_day_two_batches_make_two_slips(self):
        first = self.confirm_pair('UNIT001', delivery_date='2026-12-30')
        cleaning_sort.clear_inbound_customer(self.sort, self.floor)
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock)
        item = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02')
        self.record('入荷', item['barcode'])
        self.record('出荷', item['barcode'])
        second = self.confirm(1, '2026-12-30')
        listed = cleaning_sort.delivery_slips(self.sort, self.floor, '2026-12-30')
        self.assertEqual(len(listed['rows']), 1)
        self.assertEqual(listed['rows'][0]['outbound_count'], 2)
        self.assertEqual(
            set(listed['rows'][0]['confirmation_ids']),
            {first['confirmation']['id'], second['confirmation']['id']},
        )

    def test_delivery_slip_detail_uses_confirmation_records(self):
        result = self.confirm_pair('UNIT001', delivery_date='2026-12-30')
        detail = cleaning_sort.delivery_slip_detail(self.sort, self.floor, result['confirmation']['id'])
        self.assertEqual(detail['customer_name'], '顧客A')
        self.assertEqual(detail['delivery_date'], '2026-12-30')
        self.assertEqual(detail['outbound_count'], 1)
        self.assertEqual(len(detail['rows']), detail['outbound_count'])
        self.assertEqual(
            [(row['barcode'], row['site_name'], row['department'], row['wearer_name'], row['product_name'], row['size']) for row in detail['rows']],
            [('UNIT001', '札幌店', '営業', '着用者A', '白衣', 'M')],
        )
        self.assertNotIn('direction', detail['rows'][0])

    def test_source_does_not_read_customer_master_or_stock_desk(self):
        source = (ROOT / 'cleaning_sort.py').read_text(encoding='utf-8')
        slips = source[source.index('def delivery_slips('):source.index('def factory_flag_of(')]
        self.assertNotIn('stock-desk', slips)
        self.assertNotIn('list_customers', slips)
        html = (ROOT / 'cleaning-sort-delivery-slips.html').read_text(encoding='utf-8')
        js = (ROOT / 'cleaning-sort-delivery-slips.js').read_text(encoding='utf-8')
        self.assertIn('売上伝票', js)
        self.assertIn('受領書', js)
        self.assertIn('納品書', js)
        self.assertIn('株式会社　エンパイアー　札幌発寒支店', js)
        self.assertIn('札幌市西区発寒16条2丁目3番30　TEL(011)215-5703', js)
        self.assertIn('左記の通り納品しますので御引合わせ願います。', js)
        self.assertIn('金額（円）：税別', js)
        self.assertIn('品　　名', js)
        self.assertIn('合　計', js)
        self.assertIn('@page{size:A4 portrait;margin:0}', (ROOT / 'cleaning-sort.css').read_text(encoding='utf-8'))
        self.assertIn('id="cs-delivery-print-all"', html)
        self.assertIn('id="cs-delivery-print-checked"', html)
        self.assertIn('id="cs-delivery-print-all-receipt"', html)
        self.assertIn('納品書(三枚複写)', html)
        self.assertIn('㈱エンパイアー札幌発寒支店', js)
        self.assertIn('〒 063-0836', js)
        self.assertIn('札幌市西区発寒１６条２丁目３-３０', js)
        self.assertIn('TEL：011-215-5703', js)
        outbound = (ROOT / 'cleaning-sort-outbound.html').read_text(encoding='utf-8')
        self.assertIn('id="cs-delivery-date"', outbound)
        self.assertLess(outbound.index('id="cs-outbound-compare-title"'), outbound.index('id="cs-delivery-date"'))
        self.assertLess(outbound.index('id="cs-delivery-date"'), outbound.index('id="cs-confirm"'))


class CleaningSortDeliverySlipsHttpTest(unittest.TestCase):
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
        owner = dict(id=1, name='検証者', role='owner', manage=0, must_change=0)
        data = dict(
            customers=[dict(id=1, name='顧客A')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='刺繍')],
            sites=[dict(id='site1', customer_id=1, name='札幌店')],
            presets=[],
        )
        contract = rental.save(self.rental, data, owner, dict(entity='contract', customer_id=1, name='通常契約', kind='個人レンタル', start_date='2026-01-01', end_date='', active=True, service_type='レンタル', lines=[dict(customer_product_id=10, quantity=3)]))['id']
        wearer = rental.save(self.rental, data, owner, dict(entity='wearer', customer_id=1, employee_code='EMP01', name='着用者A', status='在籍', contract_id=contract, site_id='site1', department='営業'))['id']
        unit = rental.save(self.rental, data, owner, dict(entity='unit', customer_id=1, barcode='UNIT001', customer_product_id=10, size='M', status='待機'))['id']
        rental.save(self.rental, data, owner, dict(entity='loan', action='issue', unit_id=unit, wearer_id=wearer, contract_id=contract, issued_date='2026-11-01'))
        cleaning_sort.set_outbound_level(self.sort, dict(id=1, name='検証者', role='floor', manage=0, must_change=0), 'customer', self.stock)
        with sqlite3.connect(self.rental) as rental_db:
            rental_db.execute(
                "INSERT OR REPLACE INTO legacy_import_customer_map(old_code,customer_id,site_id,updated_at) VALUES('C001',1,'','2026-12-01')"
            )
        cleaning_sort.save_customer_delivery_flag(self.sort, 'C001', '', 1, 1, self.rental)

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

    def test_page_and_confirm_delivery_date_over_http(self):
        self.assertEqual(self.request('/cleaning-sort/delivery-slips')[0], 401)
        self.assertEqual(self.request('/api/cleaning-sort/delivery-slips')[0], 401)
        code, body = self.request('/cleaning-sort/delivery-slips', 'floor')
        self.assertEqual(code, 200, body)
        page = body.decode('utf-8')
        self.assertIn('納品書発行', page)
        self.assertIn('id="cs-delivery-slip-date"', page)
        self.assertNotIn('href="/cleaning-sort/deleted-data"', page)
        self.assertNotIn('削除したデータ', page)
        self.assertEqual(self.request('/cleaning-sort-delivery-slips.js', 'floor')[0], 200)
        self.request('/api/cleaning-sort/record', 'floor', {'direction': '入荷', 'barcode': 'UNIT001'})
        self.request('/api/cleaning-sort/record', 'floor', {'direction': '出荷', 'barcode': 'UNIT001'})
        bad = self.request('/api/cleaning-sort/confirm', 'floor', {'customer_id': 1, 'delivery_date': ''})
        self.assertEqual(bad[0], 400)
        self.assertIn(cleaning_sort.INVALID_DATE, json.loads(bad[1])['error'])
        code, body = self.request('/api/cleaning-sort/confirm', 'floor', {'customer_id': 1, 'delivery_date': '2026-12-30'})
        self.assertEqual(code, 200, body)
        confirmed = json.loads(body)
        self.assertEqual(confirmed['confirmation']['delivery_date'], '2026-12-30')
        listed = json.loads(self.request('/api/cleaning-sort/delivery-slips?delivery_date=2026-12-30', 'floor')[1])
        self.assertEqual(len(listed['rows']), 1)
        self.assertEqual(listed['rows'][0]['customer_name'], '顧客A')
        self.assertEqual(listed['rows'][0]['outbound_count'], 1)
        other = json.loads(self.request('/api/cleaning-sort/delivery-slips?delivery_date=2026-12-29', 'floor')[1])
        self.assertEqual(other['rows'], [])
        detail = json.loads(self.request('/api/cleaning-sort/delivery-slip?confirmation_id=' + str(listed['rows'][0]['confirmation_id']), 'floor')[1])
        self.assertEqual(detail['rows'][0]['barcode'], 'UNIT001')
        self.assertEqual(detail['rows'][0]['department'], '営業')
        self.assertEqual(detail['rows'][0]['wearer_name'], '着用者A')
        self.assertEqual(detail['rows'][0]['product_name'], '白衣')
        self.assertEqual(detail['rows'][0]['size'], 'M')
        self.assertEqual(detail['rows'][0]['site_name'], '札幌店')
        self.assertEqual(len(detail['rows']), detail['outbound_count'])
        self.assertNotIn('direction', detail['rows'][0])
        self.assertEqual(detail['lines'][0]['product_name'], '白衣')
        self.assertEqual(detail['lines'][0]['quantity'], 1)


class CleaningSortDeliverySlipPrintDataTest(CleaningSortDeliverySlipsTest):
    def setUp(self):
        super().setUp()
        with sqlite3.connect(self.stock) as stock:
            stock.execute("ALTER TABLE customers ADD COLUMN address TEXT DEFAULT ''")
            stock.execute("ALTER TABLE customers ADD COLUMN counterparty_code TEXT DEFAULT ''")
            stock.execute("UPDATE customers SET address='顧客住所A', counterparty_code='CP-A' WHERE id=1")
            stock.execute("UPDATE customers SET address='顧客住所B', counterparty_code='CP-B' WHERE id=2")
            stock.execute("INSERT INTO products VALUES(2, 'A02', '帽子', '白', 1, NULL, '制服')")
            stock.execute("INSERT INTO product_sizes VALUES(2, 2, 'M', 1)")
            stock.execute("INSERT INTO customer_products VALUES(11, 1, 2, '刺繍', 1)")
        self.data['products'].append(dict(id=2, code='A02', name='帽子', color='白', sizes=['M']))
        self.data['handles'].append(dict(id=11, customer_id=1, product_id=2, embroidery='刺繍'))
        payload = json.loads(self.desk_conn.execute('SELECT payload FROM web_request_org_settings WHERE id=1').fetchone()[0])
        for node in payload['nodes']:
            if node['id'] == 'co1':
                node['address'] = '会社住所A'
                node['delivery_car'] = '3号車'
            if node['id'] == 'site1':
                node['address'] = '拠点住所A'
                node['delivery_car'] = '5号車'
        self.desk_conn.execute(
            'UPDATE web_request_org_settings SET payload=? WHERE id=1',
            (json.dumps(payload, ensure_ascii=False),),
        )
        self.desk_conn.execute(
            'INSERT OR REPLACE INTO web_request_customer_settings(customer_id, version, draft, publication, status) VALUES(?,?,?,?,?)',
            (1, 1, json.dumps({
                'departments': [{
                    'id': 'dep1',
                    'name': '営業',
                    'contracts': [{
                        'id': 'ct1',
                        'name': 'CL契約',
                        'active': True,
                        'service_type': 'CL',
                        'uniforms': [
                            {'id': 'u1', 'customer_product_id': 10, 'display_name': '白衣', 'cleaning_fee': 120, 'active': True},
                            {'id': 'u2', 'customer_product_id': 11, 'display_name': '帽子', 'cleaning_fee': 0, 'active': True},
                        ],
                    }],
                }],
            }, ensure_ascii=False), None, 'draft'),
        )
        self.desk_conn.commit()

    def listed(self, day='2026-12-30'):
        return cleaning_sort.delivery_slips(
            self.sort, self.floor, day, self.rental, self.desk_conn, self.stock
        )

    def test_print_lines_use_outbound_qty_and_registered_price(self):
        self.confirm_pair('UNIT001', delivery_date='2026-12-30')
        row = self.listed()['rows'][0]
        self.assertEqual(row['customer_code'], 'CP-A')
        self.assertEqual(row['vehicle_no'], '3号車')
        self.assertEqual(row['address'], '顧客住所A')
        self.assertEqual(row['lines'], [dict(product_name='白衣', quantity=1, unit_price=120, amount=120)])
        self.assertEqual(row['quantity_total'], 1)
        self.assertEqual(row['amount_total'], 120)

    def test_blank_address_and_company_vehicle_fallback(self):
        payload = json.loads(self.desk_conn.execute('SELECT payload FROM web_request_org_settings WHERE id=1').fetchone()[0])
        for node in payload['nodes']:
            if node['id'] == 'site1':
                node['address'] = ''
                node['delivery_car'] = ''
        self.desk_conn.execute(
            'UPDATE web_request_org_settings SET payload=? WHERE id=1',
            (json.dumps(payload, ensure_ascii=False),),
        )
        self.desk_conn.commit()
        with sqlite3.connect(self.stock) as stock:
            stock.execute("UPDATE customers SET address='' WHERE id=1")
        self.confirm_pair('UNIT001', delivery_date='2026-12-30')
        row = self.listed()['rows'][0]
        self.assertEqual(row['address'], '会社住所A')
        self.assertEqual(row['vehicle_no'], '3号車')
        payload = json.loads(self.desk_conn.execute('SELECT payload FROM web_request_org_settings WHERE id=1').fetchone()[0])
        for node in payload['nodes']:
            if node['id'] == 'co1':
                node['address'] = ''
                node['delivery_car'] = ''
        self.desk_conn.execute(
            'UPDATE web_request_org_settings SET payload=? WHERE id=1',
            (json.dumps(payload, ensure_ascii=False),),
        )
        self.desk_conn.commit()
        row = self.listed()['rows'][0]
        self.assertEqual(row['address'], '')
        self.assertEqual(row['vehicle_no'], '')

    def test_department_scope_splits_slips_and_party_name(self):
        cleaning_sort.set_inbound_level(self.sort, self.floor, 'department', self.stock)
        first = self.setup_in_use(barcode='UNIT001', department='営業')
        second = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02', department='製造')
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock)
        cleaning_sort.select_inbound_site(self.sort, self.floor, 'site1', self.stock, self.desk_conn)
        cleaning_sort.select_inbound_department(self.sort, self.floor, '営業', self.stock, self.desk_conn, self.rental)
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock)
        self.record('入荷', first['barcode'])
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock)
        self.record('出荷', first['barcode'])
        cleaning_sort.select_inbound_department(self.sort, self.floor, '製造', self.stock, self.desk_conn, self.rental)
        self.record('入荷', second['barcode'])
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock)
        self.record('出荷', second['barcode'])
        self.confirm(1, '2026-12-30')
        rows = self.listed()['rows']
        self.assertEqual(sorted(row['department'] for row in rows), ['営業', '製造'])
        names = sorted(row['party_name'] for row in rows)
        self.assertEqual(names, ['顧客A　札幌店　営業', '顧客A　札幌店　製造'])
        self.assertTrue(all(row['scope_level'] == 'department' for row in rows))

    def test_site_scope_keeps_one_slip_per_site(self):
        cleaning_sort.set_inbound_level(self.sort, self.floor, 'site', self.stock)
        first = self.setup_in_use(barcode='UNIT001', department='営業')
        second = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02', department='製造')
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock)
        cleaning_sort.select_inbound_site(self.sort, self.floor, 'site1', self.stock, self.desk_conn)
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock)
        self.record('入荷', first['barcode'])
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock)
        self.record('出荷', first['barcode'])
        self.record('入荷', second['barcode'])
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock)
        self.record('出荷', second['barcode'])
        self.confirm(1, '2026-12-30')
        rows = self.listed()['rows']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['scope_level'], 'site')
        self.assertEqual(rows[0]['party_name'], '顧客A　札幌店')
        self.assertEqual(rows[0]['outbound_count'], 2)
        self.assertEqual(rows[0]['department'], '')

    def test_unregistered_price_prints_zero(self):
        self.confirm_pair('UNIT001', delivery_date='2026-12-30')
        self.desk_conn.execute('DELETE FROM web_request_customer_settings WHERE customer_id=1')
        self.desk_conn.commit()
        row = self.listed()['rows'][0]
        self.assertEqual(row['lines'][0]['unit_price'], 0)
        self.assertEqual(row['lines'][0]['amount'], 0)

    def test_customer_scope_keeps_one_slip_when_sites_mix(self):
        payload = json.loads(self.desk_conn.execute('SELECT payload FROM web_request_org_settings WHERE id=1').fetchone()[0])
        payload['nodes'].append({'id': 'site1b', 'kind': 'site', 'name': '函館店', 'customer_id': 1, 'parent_id': 'co1', 'address': '拠点住所B', 'delivery_car': '9号車'})
        self.desk_conn.execute(
            'UPDATE web_request_org_settings SET payload=? WHERE id=1',
            (json.dumps(payload, ensure_ascii=False),),
        )
        self.desk_conn.commit()
        self.data['sites'].append(dict(id='site1b', customer_id=1, name='函館店'))
        first = self.setup_in_use(barcode='UNIT001', site_id='site1', department='営業')
        second = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02', site_id='site1b', department='製造')
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock)
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock)
        self.record('入荷', first['barcode'])
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock)
        self.record('出荷', first['barcode'])
        self.record('入荷', second['barcode'])
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock)
        self.record('出荷', second['barcode'])
        self.confirm(1, '2026-12-30')
        rows = self.listed()['rows']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['scope_level'], 'customer')
        self.assertEqual(rows[0]['party_name'], '顧客A')
        self.assertEqual(rows[0]['outbound_count'], 2)
        self.assertEqual(rows[0]['address'], '顧客住所A')
        self.assertEqual(rows[0]['vehicle_no'], '3号車')

    def test_site_scope_uses_site_address_and_vehicle(self):
        cleaning_sort.set_inbound_level(self.sort, self.floor, 'site', self.stock)
        item = self.setup_in_use(barcode='UNIT001', site_id='site1')
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock)
        cleaning_sort.select_inbound_site(self.sort, self.floor, 'site1', self.stock, self.desk_conn)
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock)
        self.record('入荷', item['barcode'])
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock)
        self.record('出荷', item['barcode'])
        self.confirm(1, '2026-12-30')
        row = self.listed()['rows'][0]
        self.assertEqual(row['scope_level'], 'site')
        self.assertEqual(row['address'], '拠点住所A')
        self.assertEqual(row['vehicle_no'], '5号車')

    def test_company_address_falls_back_after_customer_master(self):
        with sqlite3.connect(self.stock) as stock:
            stock.execute("UPDATE customers SET address='' WHERE id=1")
        self.confirm_pair('UNIT001', delivery_date='2026-12-30')
        row = self.listed()['rows'][0]
        self.assertEqual(row['address'], '会社住所A')

    def test_current_draft_price_wins_over_publication_and_zero_stays_zero(self):
        self.desk_conn.execute(
            'UPDATE web_request_customer_settings SET publication=? WHERE customer_id=1',
            (json.dumps({
                'config': {
                    'departments': [{
                        'id': 'dep1',
                        'name': '営業',
                        'contracts': [{
                            'id': 'ct1',
                            'name': 'CL契約',
                            'service_type': 'CL',
                            'uniforms': [
                                {'id': 'u1', 'customer_product_id': 10, 'display_name': '白衣', 'cleaning_fee': 999},
                            ],
                        }],
                    }],
                },
            }, ensure_ascii=False),),
        )
        self.desk_conn.commit()
        self.confirm_pair('UNIT001', delivery_date='2026-12-30')
        row = self.listed()['rows'][0]
        self.assertEqual(row['lines'][0]['unit_price'], 120)
        hat = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02', handle=11)
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock)
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock)
        self.record('入荷', hat['barcode'])
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock)
        self.record('出荷', hat['barcode'])
        self.confirm(1, '2026-12-30')
        lines = { (item['product_name'], item['unit_price']): item for item in self.listed()['rows'][0]['lines'] }
        self.assertEqual(lines[('帽子', 0)]['amount'], 0)

    def test_same_product_different_department_prices_stay_separate_rows(self):
        self.desk_conn.execute(
            'UPDATE web_request_customer_settings SET draft=? WHERE customer_id=1',
            (json.dumps({
                'departments': [
                    {
                        'id': 'dep1',
                        'name': '営業',
                        'contracts': [{
                            'id': 'ct1',
                            'name': 'CL契約',
                            'active': True,
                            'service_type': 'CL',
                            'uniforms': [
                                {'id': 'u1', 'customer_product_id': 10, 'display_name': '白衣', 'cleaning_fee': 100, 'active': True},
                            ],
                        }],
                    },
                    {
                        'id': 'dep2',
                        'name': '製造',
                        'contracts': [{
                            'id': 'ct2',
                            'name': 'CL契約',
                            'active': True,
                            'service_type': 'CL',
                            'uniforms': [
                                {'id': 'u2', 'customer_product_id': 10, 'display_name': '白衣', 'cleaning_fee': 250, 'active': True},
                            ],
                        }],
                    },
                ],
            }, ensure_ascii=False),),
        )
        self.desk_conn.commit()
        first = self.setup_in_use(barcode='UNIT001', department='営業')
        second = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02', department='製造')
        with sqlite3.connect(self.rental) as rental_db:
            rental_db.execute("UPDATE contracts SET source_ref='1:dep1:ct1' WHERE id=?", (first['contract'],))
            rental_db.execute("UPDATE contracts SET source_ref='1:dep2:ct2' WHERE id=?", (second['contract'],))
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock)
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock)
        self.record('入荷', first['barcode'])
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock)
        self.record('出荷', first['barcode'])
        self.record('入荷', second['barcode'])
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock)
        self.record('出荷', second['barcode'])
        self.confirm(1, '2026-12-30')
        lines = sorted(self.listed()['rows'][0]['lines'], key=lambda item: item['unit_price'])
        self.assertEqual(
            [(item['product_name'], item['quantity'], item['unit_price'], item['amount']) for item in lines],
            [('白衣', 1, 100, 100), ('白衣', 1, 250, 250)],
        )
        self.assertEqual(self.listed()['rows'][0]['amount_total'], 350)

    def test_receipt_lines_count_inbound_and_outbound_by_product(self):
        first = self.setup_in_use(barcode='UNIT001', handle=10)
        second = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02', handle=11)
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock)
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock)
        self.record('入荷', first['barcode'])
        self.record('入荷', second['barcode'])
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock)
        self.record('出荷', first['barcode'])
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock)
        self.record('出荷', second['barcode'])
        self.confirm(1, '2026-12-30')
        row = self.listed()['rows'][0]
        lines = {item['product_name']: item for item in row['receipt_lines']}
        self.assertEqual(lines['白衣'], dict(product_name='白衣', inbound_count=1, outbound_count=1))
        self.assertEqual(lines['帽子'], dict(product_name='帽子', inbound_count=1, outbound_count=1))
        self.assertEqual(row['copy_flag'], 1)
        self.assertEqual(
            cleaning_sort._receipt_lines(
                [
                    dict(product_name='白衣', direction='入荷', barcode='UNIT001'),
                    dict(product_name='帽子', direction='入荷', barcode='UNIT002'),
                    dict(product_name='白衣', direction='出荷', barcode='UNIT001'),
                ],
                None,
                None,
                None,
            ),
            [
                dict(product_name='白衣', inbound_count=1, outbound_count=1),
                dict(product_name='帽子', inbound_count=1, outbound_count=0),
            ],
        )
        self.assertEqual(
            sorted((item['product_name'], item['quantity']) for item in row['lines']),
            [('帽子', 1), ('白衣', 1)],
        )

    def test_copy_flag_zero_still_lists_receipt_and_site_flag_wins(self):
        cleaning_sort.save_customer_delivery_flag(self.sort, 'C001', '', 1, 1, self.rental)
        cleaning_sort.save_site_delivery_setting(self.sort, self.owner, 1, 'site1', '', 0)
        self.confirm_pair('UNIT001', delivery_date='2026-12-30')
        row = self.listed()['rows'][0]
        self.assertEqual(row['copy_flag'], 0)
        self.assertEqual(row['receipt_lines'][0]['inbound_count'], 1)
        self.assertEqual(row['receipt_lines'][0]['outbound_count'], 1)
        cleaning_sort.save_site_delivery_setting(self.sort, self.owner, 1, 'site1', '', 1)
        self.assertEqual(self.listed()['rows'][0]['copy_flag'], 1)

    def test_slip_override_save_reset_and_period_search(self):
        self.confirm_pair('UNIT001', delivery_date='2026-12-30')
        row = self.listed()['rows'][0]
        before = cleaning_sort.history(self.sort)['rows']
        saved = cleaning_sort.save_delivery_slip_override(
            self.sort,
            self.floor,
            dict(
                action='save',
                format='receipt',
                delivery_date=row['delivery_date'],
                customer_id=row['customer_id'],
                scope_level=row['scope_level'],
                site_id=row['site_id'],
                department=row['department'],
                lines=[dict(product_name='作業着', inbound_count=3, outbound_count=2)],
                note='手修正',
            ),
            self.rental,
            self.desk_conn,
            self.stock,
        )
        self.assertTrue(saved['ok'])
        edited = self.listed()['rows'][0]
        self.assertTrue(edited['receipt_edited'])
        self.assertEqual(edited['note'], '手修正')
        self.assertEqual(edited['receipt_lines'], [dict(product_name='作業着', inbound_count=3, outbound_count=2)])
        self.assertEqual(edited['outbound_count'], 1)
        self.assertEqual(edited['lines'][0]['product_name'], '白衣')
        for bad in (
            dict(product_name='', inbound_count=1, outbound_count=1),
            dict(product_name='作業着', inbound_count=-1, outbound_count=1),
            dict(product_name='作業着', inbound_count=1.5, outbound_count=1),
        ):
            with self.assertRaises(ValueError):
                cleaning_sort.save_delivery_slip_override(
                    self.sort, self.floor,
                    dict(action='save', format='receipt', delivery_date=row['delivery_date'], customer_id=row['customer_id'], scope_level=row['scope_level'], site_id=row['site_id'], department=row['department'], lines=[bad], note=''),
                    self.rental, self.desk_conn, self.stock,
                )
        with self.assertRaises(ValueError):
            cleaning_sort.save_delivery_slip_override(
                self.sort, self.floor,
                dict(action='save', format='copy', delivery_date=row['delivery_date'], customer_id=row['customer_id'], scope_level=row['scope_level'], site_id=row['site_id'], department=row['department'], lines=[dict(product_name='作業着', quantity=1, unit_price=float('inf'))], note=''),
                self.rental, self.desk_conn, self.stock,
            )
        with self.assertRaises(ValueError):
            cleaning_sort.save_delivery_slip_override(
                self.sort, self.floor,
                dict(action='save', format='copy', delivery_date=row['delivery_date'], customer_id=row['customer_id'], scope_level=row['scope_level'], site_id=row['site_id'], department=row['department'], lines=[dict(product_name='作業着', quantity=1, unit_price=10 ** 400)], note=''),
                self.rental, self.desk_conn, self.stock,
            )
        with self.assertRaises(ValueError):
            cleaning_sort.save_delivery_slip_override(
                self.sort, self.floor,
                dict(action='save', format='copy', delivery_date=row['delivery_date'], customer_id=row['customer_id'], scope_level=row['scope_level'], site_id=row['site_id'], department=row['department'], lines=[dict(product_name='作業着', quantity='', unit_price=50)], note=''),
                self.rental, self.desk_conn, self.stock,
            )
        with self.assertRaises(ValueError):
            cleaning_sort.save_delivery_slip_override(
                self.sort, self.floor,
                dict(action='save', format='receipt', delivery_date=row['delivery_date'], customer_id=row['customer_id'], scope_level=row['scope_level'], site_id=row['site_id'], department=row['department'], note=''),
                self.rental, self.desk_conn, self.stock,
            )
        cleaning_sort.save_delivery_slip_override(
            self.sort,
            self.floor,
            dict(
                action='save',
                format='copy',
                delivery_date=row['delivery_date'],
                customer_id=row['customer_id'],
                scope_level=row['scope_level'],
                site_id=row['site_id'],
                department=row['department'],
                lines=[dict(product_name='作業着', quantity=2, unit_price=50)],
                note='摘要修正',
            ),
            self.rental,
            self.desk_conn,
            self.stock,
        )
        copy_row = self.listed()['copy_rows'][0]
        self.assertEqual(copy_row['lines'], [dict(product_name='作業着', quantity=2, unit_price=50, amount=100)])
        self.assertEqual(copy_row['amount_total'], 100)
        self.assertEqual(copy_row['note'], '摘要修正')
        self.assertEqual(cleaning_sort.history(self.sort)['rows'], before)
        cleaning_sort.save_delivery_slip_override(
            self.sort,
            self.floor,
            dict(
                action='reset',
                format='receipt',
                delivery_date=row['delivery_date'],
                customer_id=row['customer_id'],
                scope_level=row['scope_level'],
                site_id=row['site_id'],
                department=row['department'],
            ),
            self.rental,
            self.desk_conn,
            self.stock,
        )
        restored = self.listed()['rows'][0]
        self.assertFalse(restored['receipt_edited'])
        self.assertEqual(restored['receipt_lines'][0]['product_name'], '白衣')
        found = cleaning_sort.delivery_slips(
            self.sort, self.floor, None, self.rental, self.desk_conn, self.stock,
            '2026-12-01', '2026-12-31', '顧客A', '', '',
        )
        self.assertEqual(len(found['rows']), 1)
        self.assertEqual(found['rows'][0]['customer_name'], '顧客A')
        missed = cleaning_sort.delivery_slips(
            self.sort, self.floor, None, self.rental, self.desk_conn, self.stock,
            '2026-12-01', '2026-12-31', 'いない顧客', '', '',
        )
        self.assertEqual(missed['rows'], [])


if __name__ == '__main__':
    unittest.main()
