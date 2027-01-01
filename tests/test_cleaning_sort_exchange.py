"""クリーニング仕分け・ユニフォーム管理の交換（ダミーデータのみ）。"""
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
import server
import web_requests
from rental_management import rental_fees as fees
from rental_management import service as rental


class CleaningSortExchangeTest(unittest.TestCase):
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
        cleaning_sort.set_outbound_level(self.sort, self.floor, 'customer', self.stock)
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
        return rental.save(self.rental, self.data, self.owner, body)

    def save_id(self, body):
        return self.save(body)['id']

    def setup_in_use(self, barcode='UNIT001', inseam=72, employee_code=None):
        contract = self.save_id(dict(
            entity='contract', customer_id=1, name='通常契約', kind='個人レンタル',
            start_date='2026-01-01', end_date='', active=True, service_type='レンタル',
            lines=[dict(customer_product_id=10, quantity=3)],
        ))
        wearer = self.save_id(dict(
            entity='wearer', customer_id=1, employee_code=employee_code or barcode, name='着用者A',
            status='在籍', contract_id=contract, site_id='site1', department='営業',
            service_start_date='2026-01-01',
        ))
        unit = self.save_id(dict(
            entity='unit', customer_id=1, barcode=barcode, customer_product_id=10,
            size='M', status='待機', inseam_cm=inseam,
        ))
        loan = self.save_id(dict(
            entity='loan', action='issue', unit_id=unit, wearer_id=wearer,
            contract_id=contract, issued_date='2026-11-01',
        ))
        return dict(contract=contract, wearer=wearer, unit=unit, loan=loan, barcode=barcode)

    def unit_row(self, barcode):
        with sqlite3.connect(self.rental) as conn:
            conn.row_factory = sqlite3.Row
            return dict(conn.execute('SELECT * FROM units WHERE barcode=?', (barcode,)).fetchone())

    def loan_row(self, loan_id):
        with sqlite3.connect(self.rental) as conn:
            conn.row_factory = sqlite3.Row
            return dict(conn.execute('SELECT * FROM loans WHERE id=?', (loan_id,)).fetchone())

    def record(self, direction, barcode):
        return cleaning_sort.record(
            self.sort, self.rental, self.stock, self.desk_conn, self.floor, direction, barcode,
        )

    def accept(self, barcode, page='出荷'):
        return cleaning_sort.accept_exchange(
            self.sort, self.rental, self.stock, self.desk_conn, self.floor, barcode, page,
        )

    def fee_total(self):
        fees.save_rental_fees(self.rental, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=self.contract_id, monthly_fee=3100, month='2026-12',
        ))
        return fees.rental_fees_state(self.rental, self.data, dict(customer_id=1, month='2026-12'))['total']

    def test_accept_marks_returned_and_rejects_pending_deleted_returned(self):
        item = self.setup_in_use()
        saved = self.accept(item['barcode'], '入荷')
        self.assertEqual(saved['status'], '交換待ち')
        self.assertEqual(saved['old_barcode'], item['barcode'])
        self.assertEqual(saved['page'], '入荷')
        self.assertEqual(saved['wearer_name'], '着用者A')
        self.assertEqual(saved['product_name'], '白衣')
        self.assertEqual(saved['size'], 'M')
        self.assertEqual(saved['inseam_cm'], '72')
        loan = self.loan_row(item['loan'])
        unit = self.unit_row(item['barcode'])
        self.assertTrue(loan['returned_date'])
        self.assertEqual(int(unit['unreturned'] or 0), 0)
        with self.assertRaises(ValueError) as pending:
            self.accept(item['barcode'])
        self.assertEqual(str(pending.exception), cleaning_sort.EXCHANGE_ALREADY_PENDING)

        other = self.setup_in_use(barcode='UNIT002')
        cleaning_sort.mark_deleted(self.sort, self.rental, self.stock, self.desk_conn, self.floor, other['barcode'])
        with self.assertRaises(ValueError) as deleted:
            self.accept(other['barcode'])
        self.assertEqual(str(deleted.exception), cleaning_sort.RETURN_DELETED)

        returned = self.setup_in_use(barcode='UNIT003')
        cleaning_sort.mark_returned(self.sort, self.rental, self.stock, self.desk_conn, self.floor, returned['barcode'])
        with self.assertRaises(ValueError) as already:
            self.accept(returned['barcode'])
        self.assertEqual(str(already.exception), cleaning_sort.ALREADY_RETURNED)

    def test_pending_exchange_is_not_missing_in_match(self):
        item = self.setup_in_use()
        self.record('入荷', item['barcode'])
        self.accept(item['barcode'], '出荷')
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock)
        status = cleaning_sort.match_customers(self.sort, self.rental, self.stock, self.desk_conn)['customers'][0]
        self.assertTrue(status['matched'])
        compare = cleaning_sort.outbound_compare(self.sort, self.floor, self.rental, self.stock, self.desk_conn)
        self.assertTrue(compare['matched'])
        self.assertEqual(compare['remaining_inbound_count'], 0)
        confirmed = cleaning_sort.confirm(self.sort, self.floor, 1, self.rental, self.stock, self.desk_conn)
        self.assertEqual(confirmed['confirmation']['inbound_count'], 1)
        self.assertEqual(confirmed['confirmation']['outbound_count'], 0)
        self.assertEqual(confirmed['confirmation']['exchange_count'], 1)
        self.assertEqual(confirmed['confirmation']['exchanges'][0]['old_barcode'], item['barcode'])
        self.assertEqual(confirmed['confirmation']['exchanges'][0]['status'], '交換待ち')

    def test_issue_links_barcodes_and_confirm_keeps_exchange_count(self):
        item = self.setup_in_use()
        self.contract_id = item['contract']
        self.record('入荷', item['barcode'])
        pending = self.accept(item['barcode'])
        issued = self.save(dict(
            entity='loan', action='issue_new', customer_id=1, wearer_id=item['wearer'],
            customer_product_id=10, size='M', issued_date='2026-12-01', exchange_id=pending['id'],
        ))
        self.assertTrue(issued['barcode'])
        self.assertNotEqual(issued['barcode'], item['barcode'])
        listed = cleaning_sort.list_exchanges(self.sort, self.floor)['rows'][0]
        self.assertEqual(listed['status'], '発行済み')
        self.assertEqual(listed['new_barcode'], issued['barcode'])
        new_loan = rental.get(self.rental, self.data, dict(entity='loans', id=issued['id']))['rows'][0]
        self.assertEqual(new_loan['wearer_id'], item['wearer'])
        self.assertFalse(new_loan.get('returned_date'))
        new_unit = self.unit_row(issued['barcode'])
        self.assertEqual(new_unit['size'], 'M')
        self.assertEqual(float(new_unit['inseam_cm']), 72.0)
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock)
        self.record('出荷', issued['barcode'])
        status = cleaning_sort.match_customers(self.sort, self.rental, self.stock, self.desk_conn)['customers'][0]
        self.assertTrue(status['matched'])
        confirmed = cleaning_sort.confirm(self.sort, self.floor, 1, self.rental, self.stock, self.desk_conn)
        self.assertEqual(confirmed['confirmation']['exchange_count'], 1)
        mapping = confirmed['confirmation']['exchanges'][0]
        self.assertEqual(mapping['old_barcode'], item['barcode'])
        self.assertEqual(mapping['new_barcode'], issued['barcode'])
        self.assertEqual(mapping['status'], '発行済み')
        saved = cleaning_sort.confirmations(self.sort)[0]
        self.assertEqual(saved['exchange_count'], 1)
        self.assertEqual(saved['exchanges'][0]['new_barcode'], issued['barcode'])

    def test_cancel_restores_returned_state_and_issued_cannot_cancel(self):
        item = self.setup_in_use()
        before_loan = self.loan_row(item['loan'])
        before_unit = self.unit_row(item['barcode'])
        pending = self.accept(item['barcode'])
        cleaning_sort.cancel_exchange(self.sort, self.rental, self.floor, pending['id'])
        loan = self.loan_row(item['loan'])
        unit = self.unit_row(item['barcode'])
        self.assertEqual(loan['returned_date'], before_loan['returned_date'])
        self.assertEqual(int(unit['unreturned'] or 0), int(before_unit['unreturned'] or 0))
        again = self.accept(item['barcode'])
        self.assertEqual(again['status'], '交換待ち')

        issued_item = self.setup_in_use(barcode='UNIT009')
        issued_pending = self.accept(issued_item['barcode'])
        self.save(dict(
            entity='loan', action='issue_new', customer_id=1, wearer_id=issued_item['wearer'],
            customer_product_id=10, size='M', issued_date='2026-12-01', exchange_id=issued_pending['id'],
        ))
        with self.assertRaises(ValueError) as locked:
            cleaning_sort.cancel_exchange(self.sort, self.rental, self.floor, issued_pending['id'])
        self.assertEqual(str(locked.exception), cleaning_sort.EXCHANGE_ISSUED_LOCKED)

        later = self.setup_in_use(barcode='UNIT008')
        later_pending = self.accept(later['barcode'])
        cleaning_sort.mark_deleted(self.sort, self.rental, self.stock, self.desk_conn, self.floor, later['barcode'])
        with self.assertRaises(ValueError) as blocked:
            cleaning_sort.cancel_exchange(self.sort, self.rental, self.floor, later_pending['id'])
        self.assertEqual(str(blocked.exception), cleaning_sort.EXCHANGE_LATER_ACTION)

    def test_pending_exchange_does_not_change_rental_fee(self):
        item = self.setup_in_use()
        self.contract_id = item['contract']
        before = self.fee_total()
        self.accept(item['barcode'])
        after = fees.rental_fees_state(self.rental, self.data, dict(customer_id=1, month='2026-12'))['total']
        self.assertEqual(after, before)
        self.assertGreater(before, 0)

    def test_accept_rolls_back_both_databases_when_sort_write_fails(self):
        item = self.setup_in_use()
        before_loan = self.loan_row(item['loan'])
        before_unit = self.unit_row(item['barcode'])
        with sqlite3.connect(self.sort) as conn:
            conn.execute(
                "CREATE TRIGGER fail_exchange BEFORE INSERT ON exchanges "
                "BEGIN SELECT RAISE(ABORT, 'fail'); END"
            )
        with self.assertRaises(Exception):
            self.accept(item['barcode'])
        loan = self.loan_row(item['loan'])
        unit = self.unit_row(item['barcode'])
        self.assertEqual(loan['returned_date'], before_loan['returned_date'])
        self.assertEqual(int(unit['unreturned'] or 0), int(before_unit['unreturned'] or 0))
        with sqlite3.connect(self.sort) as conn:
            count = conn.execute('SELECT COUNT(*) FROM exchanges').fetchone()[0]
        self.assertEqual(count, 0)

    def test_cancel_after_confirm_is_rejected(self):
        item = self.setup_in_use()
        self.record('入荷', item['barcode'])
        pending = self.accept(item['barcode'])
        cleaning_sort.confirm(self.sort, self.floor, 1, self.rental, self.stock, self.desk_conn)
        with self.assertRaises(ValueError) as locked:
            cleaning_sort.cancel_exchange(self.sort, self.rental, self.floor, pending['id'])
        self.assertEqual(str(locked.exception), cleaning_sort.EXCHANGE_CONFIRMED_LOCKED)
        loan = self.loan_row(item['loan'])
        unit = self.unit_row(item['barcode'])
        self.assertTrue(loan['returned_date'])
        self.assertEqual(int(unit['unreturned'] or 0), 0)
        listed = cleaning_sort.list_exchanges(self.sort, self.floor)['rows']
        self.assertEqual(listed[0]['status'], '交換待ち')

    def test_confirm_counts_exchange_without_inbound_once(self):
        item = self.setup_in_use()
        pending = self.accept(item['barcode'])
        confirmed = cleaning_sort.confirm(self.sort, self.floor, 1, self.rental, self.stock, self.desk_conn)
        self.assertEqual(confirmed['confirmation']['inbound_count'], 0)
        self.assertEqual(confirmed['confirmation']['outbound_count'], 0)
        self.assertEqual(confirmed['confirmation']['exchange_count'], 1)
        self.assertEqual(confirmed['confirmation']['exchanges'], [
            dict(old_barcode=item['barcode'], new_barcode='', status='交換待ち'),
        ])
        with self.assertRaises(ValueError):
            cleaning_sort.confirm(self.sort, self.floor, 1, self.rental, self.stock, self.desk_conn)
        saved = cleaning_sort.confirmations(self.sort)
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]['exchange_count'], 1)
        self.assertEqual(saved[0]['exchanges'][0]['old_barcode'], pending['old_barcode'])

    def add_pants(self):
        with sqlite3.connect(self.stock) as stock:
            stock.execute("INSERT INTO products VALUES(2, 'A02', 'ズボン', '紺', 1, NULL, '制服')")
            stock.execute("INSERT INTO product_sizes VALUES(2, 2, 'M', 1)")
            stock.execute("INSERT INTO customer_products VALUES(11, 1, 2, '', 1)")
            stock.commit()
        self.data['products'].append(dict(id=2, code='A02', name='ズボン', color='紺', sizes=['M']))
        self.data['handles'].append(dict(id=11, customer_id=1, product_id=2, embroidery=''))

    def setup_pants(self, barcode, employee_code):
        contract = self.save_id(dict(
            entity='contract', customer_id=1, name='ズボン契約', kind='個人レンタル',
            start_date='2026-01-01', end_date='', active=True, service_type='レンタル',
            lines=[dict(customer_product_id=11, quantity=3)],
        ))
        wearer = self.save_id(dict(
            entity='wearer', customer_id=1, employee_code=employee_code, name='着用者P',
            status='在籍', contract_id=contract, site_id='site1', department='営業',
            service_start_date='2026-01-01',
        ))
        unit = self.save_id(dict(
            entity='unit', customer_id=1, barcode=barcode, customer_product_id=11,
            size='M', status='待機', inseam_cm=72,
        ))
        loan = self.save_id(dict(
            entity='loan', action='issue', unit_id=unit, wearer_id=wearer,
            contract_id=contract, issued_date='2026-11-01',
        ))
        return dict(contract=contract, wearer=wearer, unit=unit, loan=loan, barcode=barcode)

    def test_unrelated_product_keeps_count_match_when_exchange_pending(self):
        self.add_pants()
        shirt = self.setup_in_use(barcode='UNIT001')
        pants_in = self.setup_pants('UNITP01', 'PANTS1')
        pants_out = self.setup_pants('UNITP02', 'PANTS2')
        self.record('入荷', shirt['barcode'])
        self.record('入荷', pants_in['barcode'])
        self.accept(shirt['barcode'])
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock, self.rental)
        with self.assertRaises(ValueError) as missing:
            self.record('出荷', pants_out['barcode'])
        self.assertEqual(str(missing.exception), cleaning_sort.NO_INBOUND_SCOPE)
        self.record('出荷', pants_in['barcode'])
        status = cleaning_sort.match_customers(self.sort, self.rental, self.stock, self.desk_conn)['customers'][0]
        products = {row['product_name']: row for row in status['products']}
        self.assertTrue(products['白衣']['matched'])
        self.assertEqual(products['ズボン']['inbound_count'], 1)
        self.assertEqual(products['ズボン']['outbound_count'], 1)
        self.assertTrue(products['ズボン']['matched'])
        self.assertTrue(cleaning_sort._count_products_from_rows(
            [
                dict(direction='入荷', barcode='UNITP01', product_name='ズボン'),
                dict(direction='出荷', barcode='UNITP02', product_name='ズボン'),
            ],
            [dict(old_barcode='UNIT001', new_barcode='')],
        )[0]['matched'])


class CleaningSortExchangeHttpTest(unittest.TestCase):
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
            INSERT INTO customers(id, name, active) VALUES(1, '顧客A', 1);
            """)
        with sqlite3.connect(self.desk) as desk:
            web_requests.schema(desk)

        class Handler(server.Handler):
            def session_user(self, c, apply_view_as=True):
                role = self.headers.get('X-Test-Role')
                if not role:
                    return None
                user = dict(id=1, name='検証者', role=role, manage=0, must_change=0)
                if self.headers.get('X-Test-Factory'):
                    user['factory_auth_code'] = self.headers.get('X-Test-Factory')
                return user

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.host = '127.0.0.1:' + str(self.http.server_address[1])
        self.url = 'http://' + self.host
        self.patches = [
            patch.object(server, 'DB', str(self.desk)),
            patch.object(server, 'STOCK_DB', str(self.stock)),
            patch.object(server, 'RENTAL_DB', str(self.rental)),
            patch.object(server, 'CLEANING_SORT_DB', str(self.sort)),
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

    def request(self, path, body=None, factory=False):
        headers = {'X-Test-Role': 'floor'}
        if factory:
            headers['X-Test-Factory'] = 'F001'
        if body is not None:
            headers['Content-Type'] = 'application/json'
            headers['X-Desk-Request'] = '1'
        req = Request(
            self.url + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers=headers,
        )
        try:
            with urlopen(req, timeout=5) as response:
                return response.status, response.read()
        except HTTPError as err:
            return err.code, err.read()

    def test_subcontractor_cannot_list_or_cancel_exchanges(self):
        source = Path(server.__file__).read_text(encoding='utf-8')
        allow = source[source.index("if subcontractors.is_subcontractor_user(user)"):source.index("if path=='/cleaning-sort':")]
        self.assertNotIn('/api/cleaning-sort/exchanges', allow)
        self.assertNotIn('/api/cleaning-sort/exchange-cancel', allow)
        self.assertEqual(self.request('/api/cleaning-sort/exchanges')[0], 200)
        self.assertEqual(self.request('/api/cleaning-sort/exchanges', factory=True)[0], 403)
        self.assertEqual(self.request('/api/cleaning-sort/exchanges', {'barcode': 'UNIT001', 'page': '出荷'}, factory=True)[0], 403)
        self.assertEqual(self.request('/api/cleaning-sort/exchange-cancel', {'id': 1}, factory=True)[0], 403)


if __name__ == '__main__':
    unittest.main()
