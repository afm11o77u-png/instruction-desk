"""クリーニング仕分け: 入荷・出荷の記録、突き合わせ、確定、入出荷からの移行（ダミーデータのみ）。"""
import json
import sqlite3
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import cleaning_sort
import rental_management
import server
import subcontractors
import web_requests
from rental_management import service as rental

ROOT = Path(__file__).resolve().parents[1]

INBOUND_SCHEMA = """
CREATE TABLE records(
  id INTEGER PRIMARY KEY,
  barcode TEXT NOT NULL,
  direction TEXT NOT NULL,
  recorded_at TEXT NOT NULL,
  customer_id INTEGER,
  customer_name TEXT NOT NULL DEFAULT '',
  wearer_name TEXT NOT NULL DEFAULT '',
  product_name TEXT NOT NULL DEFAULT '',
  size TEXT NOT NULL DEFAULT '',
  site_name TEXT NOT NULL DEFAULT '',
  confirmed INTEGER NOT NULL DEFAULT 0,
  confirmation_id INTEGER,
  user_id INTEGER,
  user_name TEXT NOT NULL DEFAULT ''
);
CREATE TABLE confirmations(
  id INTEGER PRIMARY KEY,
  customer_id INTEGER,
  customer_name TEXT NOT NULL DEFAULT '',
  delivery_date TEXT NOT NULL,
  confirmed_at TEXT NOT NULL,
  inbound_count INTEGER NOT NULL,
  outbound_count INTEGER NOT NULL,
  user_id INTEGER,
  user_name TEXT NOT NULL DEFAULT ''
);
"""


class CleaningSortTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.sort = self.root / 'cleaning_sort.sqlite3'
        self.inbound = self.root / 'inbound_outbound.sqlite3'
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

    def setup_in_use(self, barcode='UNIT001', wearer_name='着用者A', employee_code='EMP01', customer_id=1, handle=10, site_id='site1', service_type='レンタル', department=''):
        contract = self.save(dict(entity='contract', customer_id=customer_id, name='通常契約', kind='個人レンタル', start_date='2026-01-01', end_date='', active=True, service_type=service_type, lines=[dict(customer_product_id=handle, quantity=3)]))
        wearer = self.save(dict(entity='wearer', customer_id=customer_id, employee_code=employee_code, name=wearer_name, status='在籍', contract_id=contract, site_id=site_id, department=department))
        unit = self.save(dict(entity='unit', customer_id=customer_id, barcode=barcode, customer_product_id=handle, size='M', status='待機'))
        action = 'assign' if service_type in ('CL', 'クリーニングのみ') else 'issue'
        loan = self.save(dict(entity='loan', action=action, unit_id=unit, wearer_id=wearer, contract_id=contract, issued_date='2026-11-01'))
        return dict(contract=contract, wearer=wearer, unit=unit, loan=loan, barcode=barcode)

    def record(self, direction, barcode, user=None, recorded_date=None):
        return cleaning_sort.record(
            self.sort,
            self.rental,
            self.stock,
            self.desk_conn,
            user or self.floor,
            direction,
            barcode,
            recorded_date,
        )

    def match(self):
        return cleaning_sort.match_customers(self.sort, self.rental, self.stock, self.desk_conn)

    def confirm(self, customer_id=1, delivery_date=None):
        return cleaning_sort.confirm(self.sort, self.floor, customer_id, self.rental, self.stock, self.desk_conn, delivery_date)

    def history_rows(self):
        return cleaning_sort.history(self.sort, self.rental, self.stock, self.desk_conn)['rows']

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
            self.assertEqual(row['user_name'], '現場担当')
            self.assertTrue(row['recorded_at'])
            self.assertFalse(row['confirmed'])
            self.assertTrue(row['stored'])
        self.assertEqual(inbound['unconfirmed_inbound'], 1)
        self.assertEqual(outbound['unconfirmed_outbound'], 1)
        history = cleaning_sort.history(self.sort)
        self.assertEqual(history['unconfirmed_inbound'], 1)
        self.assertEqual(history['unconfirmed_outbound'], 1)

    def test_duplicate_same_direction_unconfirmed_is_not_stored_twice(self):
        item = self.setup_in_use()
        first = self.record('入荷', item['barcode'])
        again = self.record('入荷', item['barcode'])
        self.assertFalse(again['stored'])
        self.assertTrue(again['duplicate'])
        self.assertEqual(again['id'], first['id'])
        self.assertEqual(again['unconfirmed_inbound'], 1)
        self.assertEqual(len(self.history_rows()), 1)
        outbound = self.record('出荷', item['barcode'])
        self.assertTrue(outbound['stored'])
        self.assertEqual(outbound['unconfirmed_outbound'], 1)

    def test_missing_unreturned_returned_and_relabel_are_rejected(self):
        item = self.setup_in_use()
        with self.assertRaises(ValueError) as missing:
            self.record('入荷', 'NO-SUCH')
        self.assertEqual(str(missing.exception), cleaning_sort.NOT_FOUND)

        rental.save(self.rental, self.data, self.owner, dict(entity='loan', action='mark_unreturned', id=item['loan'], version=1))
        outbound_blocked = self.setup_in_use(barcode='UNIT009', wearer_name='着用者E', employee_code='EMP05')
        rental.save(self.rental, self.data, self.owner, dict(entity='loan', action='mark_unreturned', id=outbound_blocked['loan'], version=1))
        with self.assertRaises(ValueError) as inbound_unreturned:
            self.record('入荷', item['barcode'])
        self.assertEqual(str(inbound_unreturned.exception), cleaning_sort.PULL_OR_DISCARD)
        self.assertNotIn(cleaning_sort.UNRETURNED, str(inbound_unreturned.exception))
        with self.assertRaises(ValueError) as outbound_unreturned:
            self.record('出荷', outbound_blocked['barcode'])
        self.assertEqual(str(outbound_unreturned.exception), cleaning_sort.PULL_OR_DISCARD)
        self.assertNotIn(cleaning_sort.UNRETURNED, str(outbound_unreturned.exception))
        self.assertEqual(self.history_rows(), [])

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
        self.assertEqual(self.history_rows(), [])

    def test_history_is_newest_first_and_cancel_hides_row(self):
        item = self.setup_in_use()
        first = self.record('入荷', item['barcode'])
        second = self.record('出荷', item['barcode'])
        rows = self.history_rows()
        self.assertEqual([row['id'] for row in rows], [second['id'], first['id']])
        cleaning_sort.cancel(self.sort, self.floor, first['id'])
        left = self.history_rows()
        self.assertEqual([row['id'] for row in left], [second['id']])
        cancelled = cleaning_sort.cancellation_history(self.sort)
        self.assertEqual(len(cancelled), 1)
        self.assertEqual(cancelled[0]['record_id'], first['id'])
        self.assertEqual(cancelled[0]['barcode'], item['barcode'])
        history = cleaning_sort.history(self.sort)
        self.assertEqual(history['unconfirmed_inbound'], 0)
        self.assertEqual(history['unconfirmed_outbound'], 1)
        matched = self.match()['customers']
        self.assertEqual(matched[0]['inbound_count'], 0)
        self.assertEqual(matched[0]['outbound_count'], 1)

    def test_recording_does_not_change_uniform_state(self):
        item = self.setup_in_use()
        before = cleaning_sort.rental_snapshot(self.rental)
        self.record('入荷', item['barcode'])
        self.record('出荷', item['barcode'])
        after = cleaning_sort.rental_snapshot(self.rental)
        self.assertEqual(before, after)

    def test_unit_without_wearer_shows_no_wearer_label(self):
        self.save(dict(entity='unit', customer_id=1, barcode='WAIT001', customer_product_id=10, size='M', status='待機'))
        self.select_customer(1)
        row = self.record('入荷', 'WAIT001')
        self.assertEqual(row['wearer_name'], '着用者なし')
        self.assertEqual(row['customer_name'], '顧客A')
        self.assertEqual(row['product_name'], '白衣')

    def test_roles_can_open_after_password_change(self):
        for role in ('owner', 'sales', 'floor', 'floor2', 'floor3', 'warehouse'):
            self.assertTrue(cleaning_sort.can_open(dict(role=role, manage=0, must_change=0)))
        self.assertFalse(cleaning_sort.can_open(None))
        self.assertFalse(cleaning_sort.can_open(dict(role='floor', manage=0, must_change=1)))

    def test_match_includes_all_unconfirmed_inbound_for_same_customer(self):
        first = self.setup_in_use(barcode='UNIT001')
        second = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02')
        third = self.setup_in_use(barcode='UNIT003', wearer_name='着用者C', employee_code='EMP03')
        other = self.setup_in_use(barcode='UNITB01', wearer_name='着用者D', employee_code='EMP04', customer_id=2, handle=20, site_id='site2')
        self.record('入荷', first['barcode'])
        self.record('入荷', second['barcode'])
        self.record('出荷', first['barcode'])
        unmatched = self.match()
        customer_a = next(row for row in unmatched['customers'] if row['customer_id'] == 1)
        self.assertEqual(customer_a['inbound_count'], 2)
        self.assertEqual(customer_a['outbound_count'], 1)
        self.assertFalse(customer_a['matched'])
        self.assertEqual(sorted(customer_a['inbound_barcodes']), ['UNIT001', 'UNIT002'])

        self.record('入荷', third['barcode'])
        self.record('出荷', second['barcode'])
        still = next(row for row in self.match()['customers'] if row['customer_id'] == 1)
        self.assertEqual(still['inbound_count'], 3)
        self.assertEqual(still['outbound_count'], 2)
        self.assertFalse(still['matched'])

        self.record('出荷', third['barcode'])
        matched = next(row for row in self.match()['customers'] if row['customer_id'] == 1)
        self.assertTrue(matched['matched'])
        self.assertEqual(matched['inbound_count'], 3)
        self.assertEqual(matched['outbound_count'], 3)
        self.assertEqual(sorted(matched['inbound_barcodes']), ['UNIT001', 'UNIT002', 'UNIT003'])
        self.assertEqual(sorted(matched['outbound_barcodes']), ['UNIT001', 'UNIT002', 'UNIT003'])

        self.record('入荷', other['barcode'], self.owner)
        customers = {row['customer_id']: row for row in self.match()['customers']}
        self.assertTrue(customers[1]['matched'])
        self.assertFalse(customers[2]['matched'])

    def test_same_count_different_barcodes_does_not_match(self):
        first = self.setup_in_use(barcode='UNIT001')
        second = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02')
        self.record('入荷', first['barcode'])
        self.record('入荷', second['barcode'])
        self.record('出荷', second['barcode'])
        cleaning_sort.cancel(self.sort, self.floor, next(row['id'] for row in self.history_rows() if row['barcode'] == 'UNIT002' and row['direction'] == '入荷'))
        status = self.match()['customers'][0]
        self.assertEqual(status['inbound_count'], 1)
        self.assertEqual(status['outbound_count'], 1)
        self.assertFalse(status['matched'])
        self.assertEqual(status['products'][0]['product_name'], '白衣')
        self.assertEqual(status['products'][0]['inbound_count'], 1)
        self.assertEqual(status['products'][0]['outbound_count'], 1)
        self.assertTrue(status['products'][0]['matched'])
        with self.assertRaises(ValueError) as err:
            self.confirm(1)
        self.assertEqual(str(err.exception), cleaning_sort.MISMATCH)
        self.assertEqual(cleaning_sort.confirmations(self.sort), [])
        self.assertEqual(len(self.history_rows()), 2)

    def test_confirm_only_when_matched_and_keeps_delivery_date(self):
        first = self.setup_in_use(barcode='UNIT001')
        second = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02')
        self.record('入荷', first['barcode'])
        self.record('入荷', second['barcode'])
        self.record('出荷', first['barcode'])
        with self.assertRaises(ValueError):
            self.confirm(1)
        self.record('出荷', second['barcode'])
        result = self.confirm(1)
        self.assertTrue(result['ok'])
        self.assertTrue(result['confirmation']['delivery_date'])
        self.assertEqual(result['confirmation']['customer_name'], '顧客A')
        self.assertEqual(result['confirmation']['inbound_count'], 2)
        self.assertEqual(result['confirmation']['outbound_count'], 2)
        self.assertEqual(result['rows'], [])
        saved = cleaning_sort.confirmations(self.sort)
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]['delivery_date'], result['confirmation']['delivery_date'])
        with sqlite3.connect(self.sort) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute('SELECT confirmed, confirmation_id, recorded_at FROM records').fetchall()
            self.assertEqual(len(rows), 4)
            self.assertTrue(all(int(row['confirmed']) == 1 for row in rows))
            self.assertTrue(all(row['confirmation_id'] == saved[0]['id'] for row in rows))
            self.assertTrue(all(row['recorded_at'] for row in rows))
        confirmed_id = rows[0]['confirmation_id']
        record_id = sqlite3.connect(self.sort).execute('SELECT id FROM records LIMIT 1').fetchone()[0]
        with self.assertRaises(ValueError) as err:
            cleaning_sort.cancel(self.sort, self.floor, record_id)
        self.assertEqual(str(err.exception), cleaning_sort.CONFIRMED_CANCEL)
        self.assertEqual(cleaning_sort.cancellation_history(self.sort), [])
        with sqlite3.connect(self.sort) as conn:
            still = conn.execute('SELECT cancelled, confirmed FROM records WHERE id=?', (record_id,)).fetchone()
        self.assertEqual(still, (0, 1))
        self.assertEqual(saved[0]['id'], confirmed_id)
        again = self.record('入荷', first['barcode'])
        self.assertTrue(again['stored'])
        self.assertEqual(again['unconfirmed_inbound'], 1)

    def test_confirm_source_locks_before_match_and_updates_matched_ids_only(self):
        source = (ROOT / 'cleaning_sort.py').read_text(encoding='utf-8')
        confirm_fn = source[source.index('def confirm('):source.index('def confirmations(')]
        locked_fn = source[source.index('def _confirm_batch_locked('):source.index('def _confirm_exchange_only_locked(')]
        self.assertIn('BEGIN IMMEDIATE', confirm_fn)
        self.assertIn('_match_from_rows', locked_fn)
        self.assertIn('_confirm_batch_locked', confirm_fn)
        self.assertIn('WHERE cancelled=0 AND confirmed=0 AND id IN', locked_fn)
        self.assertNotIn('WHERE confirmed=0 AND customer_id=?', confirm_fn)

    def test_cancel_source_locks_before_read_and_updates_only_unconfirmed(self):
        source = (ROOT / 'cleaning_sort.py').read_text(encoding='utf-8')
        cancel_fn = source[source.index('def cancel('):source.index('def cancellation_history(')]
        self.assertIn('BEGIN IMMEDIATE', cancel_fn)
        self.assertLess(cancel_fn.index('BEGIN IMMEDIATE'), cancel_fn.index('SELECT * FROM records WHERE id=?'))
        self.assertIn('WHERE id=? AND cancelled=0 AND confirmed=0', cancel_fn)
        self.assertNotIn("UPDATE records SET cancelled=1 WHERE id=?'", cancel_fn)
        self.assertLess(cancel_fn.index('WHERE id=? AND cancelled=0 AND confirmed=0'), cancel_fn.index('INSERT INTO cancellations'))

    def test_cancel_after_read_does_not_cancel_if_confirm_finishes_first(self):
        item = self.setup_in_use()
        inbound = self.record('入荷', item['barcode'])
        outbound = self.record('出荷', item['barcode'])
        read_done = threading.Event()
        proceed = threading.Event()
        original_connect = cleaning_sort._connect_immediate
        cancel_errors = []
        confirm_result = []
        confirm_errors = []

        class PausingConnection:
            def __init__(self, conn):
                self._conn = conn
                self._paused = False

            def execute(self, sql, params=()):
                result = self._conn.execute(sql, params)
                if (not self._paused) and 'SELECT * FROM records WHERE id=?' in sql:
                    self._paused = True
                    read_done.set()
                    proceed.wait(timeout=5)
                return result

            def close(self):
                self._conn.close()

        def connect_for_cancel(path):
            return PausingConnection(original_connect(path))

        def cancel_worker():
            try:
                cleaning_sort.cancel(self.sort, self.floor, inbound['id'])
            except Exception as err:
                cancel_errors.append(err)

        def confirm_worker():
            read_done.wait(timeout=5)
            try:
                confirm_result.append(self.confirm(1))
            except Exception as err:
                confirm_errors.append(err)

        with patch.object(cleaning_sort, '_connect_immediate', side_effect=connect_for_cancel):
            cancel_thread = threading.Thread(target=cancel_worker)
            confirm_thread = threading.Thread(target=confirm_worker)
            cancel_thread.start()
            self.assertTrue(read_done.wait(timeout=5))
            confirm_thread.start()
            confirm_thread.join(timeout=0.3)
            self.assertTrue(confirm_thread.is_alive())
            self.assertEqual(confirm_result, [])
            proceed.set()
            cancel_thread.join(timeout=10)
            confirm_thread.join(timeout=10)
        self.assertFalse(cancel_thread.is_alive())
        self.assertFalse(confirm_thread.is_alive())
        self.assertEqual(cancel_errors, [])
        self.assertEqual(len(confirm_errors), 1)
        self.assertEqual(confirm_result, [])
        self.assertEqual(cleaning_sort.confirmations(self.sort), [])
        with sqlite3.connect(self.sort) as conn:
            conn.row_factory = sqlite3.Row
            inbound_row = conn.execute('SELECT cancelled, confirmed, confirmation_id FROM records WHERE id=?', (inbound['id'],)).fetchone()
            outbound_row = conn.execute('SELECT cancelled, confirmed, confirmation_id FROM records WHERE id=?', (outbound['id'],)).fetchone()
            cancelled_confirmed = conn.execute(
                'SELECT COUNT(*) FROM records WHERE cancelled=1 AND confirmed=1'
            ).fetchone()[0]
        self.assertEqual(int(inbound_row['cancelled']), 1)
        self.assertEqual(int(inbound_row['confirmed']), 0)
        self.assertIsNone(inbound_row['confirmation_id'])
        self.assertEqual(int(outbound_row['cancelled']), 0)
        self.assertEqual(int(outbound_row['confirmed']), 0)
        self.assertEqual(cancelled_confirmed, 0)
        self.assertEqual(len(cleaning_sort.cancellation_history(self.sort)), 1)

    def test_confirm_then_cancel_keeps_confirmed_batch(self):
        item = self.setup_in_use()
        inbound = self.record('入荷', item['barcode'])
        self.record('出荷', item['barcode'])
        matched = threading.Event()
        proceed = threading.Event()
        original = cleaning_sort._match_from_rows
        calls = {'n': 0}
        cancel_errors = []
        confirm_result = []
        confirm_errors = []

        def wrapped(customer_id, customer_name, rows, exchanges=None):
            status = original(customer_id, customer_name, rows, exchanges)
            calls['n'] += 1
            if calls['n'] == 1:
                matched.set()
                proceed.wait(timeout=5)
            return status

        def confirm_worker():
            try:
                confirm_result.append(self.confirm(1))
            except Exception as err:
                confirm_errors.append(err)

        def cancel_worker():
            matched.wait(timeout=5)
            try:
                cleaning_sort.cancel(self.sort, self.floor, inbound['id'])
            except Exception as err:
                cancel_errors.append(err)

        with patch.object(cleaning_sort, '_match_from_rows', side_effect=wrapped):
            confirm_thread = threading.Thread(target=confirm_worker)
            cancel_thread = threading.Thread(target=cancel_worker)
            confirm_thread.start()
            self.assertTrue(matched.wait(timeout=5))
            cancel_thread.start()
            cancel_thread.join(timeout=0.3)
            self.assertTrue(cancel_thread.is_alive())
            proceed.set()
            confirm_thread.join(timeout=10)
            cancel_thread.join(timeout=10)
        self.assertFalse(confirm_thread.is_alive())
        self.assertFalse(cancel_thread.is_alive())
        self.assertEqual(confirm_errors, [])
        self.assertEqual(len(confirm_result), 1)
        self.assertEqual(len(cancel_errors), 1)
        self.assertEqual(str(cancel_errors[0]), cleaning_sort.CONFIRMED_CANCEL)
        saved = cleaning_sort.confirmations(self.sort)
        self.assertEqual(len(saved), 1)
        self.assertEqual(cleaning_sort.cancellation_history(self.sort), [])
        with sqlite3.connect(self.sort) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute('SELECT cancelled, confirmed, confirmation_id FROM records ORDER BY id').fetchall()
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(int(row['cancelled']) == 0 for row in rows))
        self.assertTrue(all(int(row['confirmed']) == 1 for row in rows))
        self.assertTrue(all(row['confirmation_id'] == saved[0]['id'] for row in rows))
        self.assertEqual(cleaning_sort.history(self.sort)['rows'], [])

    def test_concurrent_cancel_and_confirm_never_cancels_confirmed_records(self):
        item = self.setup_in_use()
        inbound = self.record('入荷', item['barcode'])
        self.record('出荷', item['barcode'])
        barrier = threading.Barrier(2)
        cancel_errors = []
        confirm_errors = []
        confirm_result = []

        def cancel_worker():
            barrier.wait()
            try:
                cleaning_sort.cancel(self.sort, self.floor, inbound['id'])
            except Exception as err:
                cancel_errors.append(err)

        def confirm_worker():
            barrier.wait()
            try:
                confirm_result.append(self.confirm(1))
            except Exception as err:
                confirm_errors.append(err)

        threads = [threading.Thread(target=cancel_worker), threading.Thread(target=confirm_worker)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        with sqlite3.connect(self.sort) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute('SELECT id, cancelled, confirmed, confirmation_id FROM records ORDER BY id').fetchall()
            cancelled_confirmed = [row for row in rows if int(row['cancelled']) and int(row['confirmed'])]
        self.assertEqual(cancelled_confirmed, [])
        saved = cleaning_sort.confirmations(self.sort)
        cancellations = cleaning_sort.cancellation_history(self.sort)
        if saved:
            self.assertEqual(len(saved), 1)
            self.assertEqual(len(confirm_result), 1)
            self.assertEqual(cancellations, [])
            self.assertEqual(len(cancel_errors), 1)
            self.assertEqual(str(cancel_errors[0]), cleaning_sort.CONFIRMED_CANCEL)
            self.assertTrue(all(int(row['confirmed']) == 1 and int(row['cancelled']) == 0 for row in rows))
            self.assertTrue(all(row['confirmation_id'] == saved[0]['id'] for row in rows))
        else:
            self.assertEqual(confirm_result, [])
            self.assertEqual(len(confirm_errors), 1)
            self.assertEqual(len(cancellations), 1)
            self.assertEqual(cancellations[0]['record_id'], inbound['id'])
            inbound_row = next(row for row in rows if row['id'] == inbound['id'])
            self.assertEqual(int(inbound_row['cancelled']), 1)
            self.assertEqual(int(inbound_row['confirmed']), 0)
            self.assertTrue(all(int(row['confirmed']) == 0 for row in rows))

    def test_legacy_unconfirmed_duplicates_can_be_cancelled(self):
        item = self.setup_in_use()
        first = self.record('入荷', item['barcode'])
        with sqlite3.connect(self.sort) as conn:
            conn.execute('DROP INDEX IF EXISTS records_open_barcode_direction')
            conn.execute(
                'INSERT INTO records(barcode,direction,recorded_at,user_id,user_name,customer_id,customer_name,wearer_name,product_name,size,site_name,cancelled,confirmed) '
                'SELECT barcode,direction,recorded_at,user_id,user_name,customer_id,customer_name,wearer_name,product_name,size,site_name,0,0 FROM records WHERE id=?',
                (first['id'],),
            )
            conn.commit()
            extra_id = conn.execute('SELECT MAX(id) FROM records').fetchone()[0]
        cleaning_sort.initialize(self.sort, self.rental)
        with sqlite3.connect(self.sort) as conn:
            indexes = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
            open_rows = conn.execute(
                "SELECT id FROM records WHERE barcode=? AND direction='入荷' AND cancelled=0 AND confirmed=0 ORDER BY id",
                (item['barcode'],),
            ).fetchall()
        self.assertNotIn('records_open_barcode_direction', indexes)
        self.assertEqual([row[0] for row in open_rows], [first['id'], extra_id])
        history = cleaning_sort.history(self.sort)
        self.assertEqual(sorted(row['id'] for row in history['rows']), [first['id'], extra_id])
        self.assertEqual(history['unconfirmed_inbound'], 2)
        self.assertTrue(all(not row['confirmed'] for row in history['rows']))
        self.record('出荷', item['barcode'])
        unmatched = next(row for row in self.match()['customers'] if row['customer_id'] == 1)
        self.assertEqual(unmatched['inbound_count'], 2)
        self.assertEqual(unmatched['outbound_count'], 1)
        self.assertFalse(unmatched['matched'])
        cleaning_sort.cancel(self.sort, self.floor, extra_id)
        left = cleaning_sort.history(self.sort)
        self.assertEqual([row['id'] for row in left['rows'] if row['direction'] == '入荷'], [first['id']])
        self.assertEqual(left['unconfirmed_inbound'], 1)
        cancelled = cleaning_sort.cancellation_history(self.sort)
        self.assertEqual(len(cancelled), 1)
        self.assertEqual(cancelled[0]['record_id'], extra_id)
        matched = next(row for row in self.match()['customers'] if row['customer_id'] == 1)
        self.assertTrue(matched['matched'])
        with sqlite3.connect(self.sort) as conn:
            extra = conn.execute('SELECT cancelled, confirmed FROM records WHERE id=?', (extra_id,)).fetchone()
            kept = conn.execute('SELECT cancelled, confirmed FROM records WHERE id=?', (first['id'],)).fetchone()
        self.assertEqual(extra, (1, 0))
        self.assertEqual(kept, (0, 0))

    def test_concurrent_confirm_creates_only_one_batch(self):
        item = self.setup_in_use()
        self.record('入荷', item['barcode'])
        self.record('出荷', item['barcode'])
        barrier = threading.Barrier(2)
        results = []
        errors = []

        def worker():
            barrier.wait()
            try:
                results.append(self.confirm(1))
            except Exception as err:
                errors.append(err)

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        saved = cleaning_sort.confirmations(self.sort)
        self.assertEqual(len(saved), 1)
        self.assertEqual(len(results), 1)
        self.assertEqual(len(errors), 1)
        with sqlite3.connect(self.sort) as conn:
            confirmed = conn.execute('SELECT COUNT(*) FROM records WHERE confirmed=1').fetchone()[0]
            open_rows = conn.execute('SELECT COUNT(*) FROM records WHERE confirmed=0 AND cancelled=0').fetchone()[0]
        self.assertEqual(confirmed, 2)
        self.assertEqual(open_rows, 0)
        with self.assertRaises(ValueError):
            self.confirm(1)
        self.assertEqual(len(cleaning_sort.confirmations(self.sort)), 1)

    def test_inbound_added_after_match_stays_unconfirmed(self):
        first = self.setup_in_use(barcode='UNIT001')
        extra = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02')
        self.record('入荷', first['barcode'])
        self.record('出荷', first['barcode'])
        self.match()
        matched = threading.Event()
        insert_started = threading.Event()
        original = cleaning_sort._match_from_rows
        calls = {'n': 0}

        def wrapped(customer_id, customer_name, rows, exchanges=None):
            status = original(customer_id, customer_name, rows, exchanges)
            calls['n'] += 1
            if calls['n'] == 1:
                matched.set()
                insert_started.wait(timeout=5)
            return status

        insert_error = []

        def inserter():
            matched.wait(timeout=5)
            insert_started.set()
            try:
                self.record('入荷', extra['barcode'])
            except Exception as err:
                insert_error.append(err)

        thread = threading.Thread(target=inserter)
        thread.start()
        with patch.object(cleaning_sort, '_match_from_rows', side_effect=wrapped):
            result = self.confirm(1)
        thread.join(timeout=10)
        self.assertFalse(thread.is_alive())
        self.assertEqual(insert_error, [])
        self.assertTrue(result['ok'])
        history = cleaning_sort.history(self.sort)
        self.assertEqual([row['barcode'] for row in history['rows']], ['UNIT002'])
        self.assertEqual(history['rows'][0]['direction'], '入荷')
        self.assertFalse(history['rows'][0]['confirmed'])
        with sqlite3.connect(self.sort) as conn:
            conn.row_factory = sqlite3.Row
            extra_row = conn.execute("SELECT confirmed, confirmation_id FROM records WHERE barcode='UNIT002'").fetchone()
            confirmed_codes = [row['barcode'] for row in conn.execute('SELECT barcode FROM records WHERE confirmed=1 ORDER BY id')]
        self.assertEqual(int(extra_row['confirmed']), 0)
        self.assertIsNone(extra_row['confirmation_id'])
        self.assertEqual(confirmed_codes, ['UNIT001', 'UNIT001'])
        self.assertEqual(len(cleaning_sort.confirmations(self.sort)), 1)

    def test_inbound_added_after_match_before_confirm_is_not_confirmed(self):
        first = self.setup_in_use(barcode='UNIT001')
        extra = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02')
        self.record('入荷', first['barcode'])
        self.record('出荷', first['barcode'])
        status = self.match()['customers'][0]
        self.assertTrue(status['matched'])
        self.record('入荷', extra['barcode'])
        with self.assertRaises(ValueError) as err:
            self.confirm(1)
        self.assertEqual(str(err.exception), cleaning_sort.MISMATCH)
        history = cleaning_sort.history(self.sort)
        self.assertEqual(len(history['rows']), 3)
        self.assertTrue(all(not row['confirmed'] for row in history['rows']))
        self.assertEqual(cleaning_sort.confirmations(self.sort), [])

    def test_match_rows_stay_one_per_customer_when_name_changes(self):
        item = self.setup_in_use()
        self.record('入荷', item['barcode'])
        with sqlite3.connect(self.stock) as stock:
            stock.execute("UPDATE customers SET name='顧客A改' WHERE id=1")
            stock.commit()
        with sqlite3.connect(self.sort) as conn:
            conn.execute("UPDATE records SET customer_name='顧客A旧' WHERE customer_id=1")
            conn.commit()
        self.record('出荷', item['barcode'])
        customers = self.match()['customers']
        same = [row for row in customers if row['customer_id'] == 1]
        self.assertEqual(len(same), 1)
        self.assertEqual(same[0]['inbound_count'], 1)
        self.assertEqual(same[0]['outbound_count'], 1)
        self.assertTrue(same[0]['matched'])
        self.assertEqual(same[0]['customer_name'], '顧客A改')

    def test_record_does_not_run_match(self):
        item = self.setup_in_use()
        with patch.object(cleaning_sort, 'match_customers', side_effect=AssertionError('record must not match')):
            row = self.record('入荷', item['barcode'])
        self.assertTrue(row['stored'])
        source = (ROOT / 'cleaning_sort.py').read_text(encoding='utf-8')
        record_fn = source[source.index('def record('):source.index('def cancel(')]
        self.assertNotIn('match_customers', record_fn)
        self.assertNotIn('confirm(', record_fn)

    def test_existing_records_without_customer_id_use_current_barcode_customer(self):
        item = self.setup_in_use()
        self.record('入荷', item['barcode'])
        with sqlite3.connect(self.sort) as conn:
            conn.execute('UPDATE records SET customer_id=NULL')
            conn.commit()
        cleaning_sort.fill_customer_ids(self.sort, self.rental)
        with sqlite3.connect(self.sort) as conn:
            customer_id = conn.execute('SELECT customer_id FROM records').fetchone()[0]
        self.assertEqual(customer_id, 1)
        self.record('出荷', item['barcode'])
        matched = self.match()['customers']
        self.assertEqual(len(matched), 1)
        self.assertTrue(matched[0]['matched'])

    def test_unknown_barcode_customer_is_excluded_from_match(self):
        item = self.setup_in_use()
        self.record('入荷', item['barcode'])
        with sqlite3.connect(self.sort) as conn:
            conn.execute("UPDATE records SET barcode='GONE001', customer_id=NULL")
            conn.commit()
        self.assertEqual(self.match()['customers'], [])
        history = cleaning_sort.history(self.sort)
        self.assertEqual(history['unconfirmed_inbound'], 1)

    def test_legacy_cleaning_sort_schema_keeps_uncancelled_as_unconfirmed(self):
        legacy = self.root / 'legacy_cleaning_sort.sqlite3'
        with sqlite3.connect(legacy) as conn:
            conn.executescript("""
            CREATE TABLE records(
              id INTEGER PRIMARY KEY,
              barcode TEXT NOT NULL,
              direction TEXT NOT NULL,
              recorded_at TEXT NOT NULL,
              user_id INTEGER,
              user_name TEXT NOT NULL,
              customer_name TEXT NOT NULL DEFAULT '',
              wearer_name TEXT NOT NULL DEFAULT '',
              product_name TEXT NOT NULL DEFAULT '',
              size TEXT NOT NULL DEFAULT '',
              site_name TEXT NOT NULL DEFAULT '',
              cancelled INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE cancellations(
              id INTEGER PRIMARY KEY,
              record_id INTEGER NOT NULL,
              cancelled_at TEXT NOT NULL,
              user_id INTEGER,
              user_name TEXT NOT NULL,
              barcode TEXT NOT NULL,
              direction TEXT NOT NULL,
              recorded_at TEXT NOT NULL
            );
            INSERT INTO records(barcode,direction,recorded_at,user_id,user_name,customer_name,wearer_name,product_name,size,site_name,cancelled)
            VALUES('UNIT001','入荷','2026-12-01 10:00:00',2,'現場担当','顧客A','着用者A','白衣','M','札幌店',0);
            INSERT INTO records(barcode,direction,recorded_at,user_id,user_name,customer_name,wearer_name,product_name,size,site_name,cancelled)
            VALUES('UNIT009','出荷','2026-12-01 11:00:00',2,'現場担当','顧客A','着用者A','白衣','M','札幌店',1);
            """)
        item = self.setup_in_use()
        cleaning_sort.initialize(legacy, self.rental)
        history = cleaning_sort.history(legacy)
        self.assertEqual(len(history['rows']), 1)
        self.assertEqual(history['rows'][0]['barcode'], item['barcode'])
        self.assertFalse(history['rows'][0]['confirmed'])
        self.assertEqual(history['rows'][0]['customer_id'], 1)
        with sqlite3.connect(legacy) as conn:
            cancelled = conn.execute('SELECT cancelled, confirmed FROM records WHERE barcode=?', ('UNIT009',)).fetchone()
        self.assertEqual(cancelled[0], 1)

    def test_legacy_confirmations_gain_site_columns_and_still_list(self):
        legacy = self.root / 'legacy_confirmations.sqlite3'
        with sqlite3.connect(legacy) as conn:
            conn.executescript("""
            CREATE TABLE confirmations(
              id INTEGER PRIMARY KEY,
              customer_id INTEGER,
              customer_name TEXT NOT NULL DEFAULT '',
              delivery_date TEXT NOT NULL,
              confirmed_at TEXT NOT NULL,
              inbound_count INTEGER NOT NULL,
              outbound_count INTEGER NOT NULL,
              user_id INTEGER,
              user_name TEXT NOT NULL DEFAULT ''
            );
            INSERT INTO confirmations(customer_id,customer_name,delivery_date,confirmed_at,inbound_count,outbound_count,user_id,user_name)
            VALUES(1,'顧客A','2026-12-20','2026-12-20 18:00:00',1,1,2,'現場担当');
            """)
        cleaning_sort.initialize(legacy, self.rental)
        saved = cleaning_sort.confirmations(legacy)
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]['customer_name'], '顧客A')
        self.assertEqual(saved[0]['delivery_date'], '2026-12-20')
        self.assertEqual(saved[0]['site_name'], '')
        self.assertEqual(saved[0]['department'], '')
        with sqlite3.connect(legacy) as conn:
            columns = {row[1] for row in conn.execute('PRAGMA table_info(confirmations)')}
        self.assertTrue({'site_id', 'site_name', 'department', 'inbound_date', 'category'} <= columns)

    def _write_inbound_db(self, records, confirmations=()):
        with sqlite3.connect(self.inbound) as conn:
            conn.executescript(INBOUND_SCHEMA)
            for row in records:
                conn.execute(
                    'INSERT INTO records(id,barcode,direction,recorded_at,customer_id,customer_name,wearer_name,product_name,size,site_name,confirmed,confirmation_id,user_id,user_name) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    row,
                )
            for row in confirmations:
                conn.execute(
                    'INSERT INTO confirmations(id,customer_id,customer_name,delivery_date,confirmed_at,inbound_count,outbound_count,user_id,user_name) '
                    'VALUES(?,?,?,?,?,?,?,?,?)',
                    row,
                )
            conn.commit()

    def test_inbound_outbound_records_migrate_once(self):
        item = self.setup_in_use()
        self.record('入荷', item['barcode'])
        existing = self.record('出荷', item['barcode'])
        self._write_inbound_db(
            records=[
                (1, 'UNIT001', '入荷', '2026-12-20 09:00:00', 1, '顧客A', '着用者A', '白衣', 'M', '札幌店', 0, None, 2, '現場担当'),
                (2, 'UNIT001', '出荷', '2026-12-20 10:00:00', 1, '顧客A', '着用者A', '白衣', 'M', '札幌店', 1, 1, 2, '現場担当'),
                (3, 'UNIT001', '入荷', '2026-12-20 08:00:00', 1, '顧客A', '着用者A', '白衣', 'M', '札幌店', 1, 1, 2, '現場担当'),
            ],
            confirmations=[
                (1, 1, '顧客A', '2026-12-20', '2026-12-20 18:00:00', 1, 1, 2, '現場担当'),
            ],
        )
        first = cleaning_sort.migrate_inbound_outbound(self.sort, self.inbound, self.rental)
        self.assertTrue(first['migrated'])
        history = cleaning_sort.history(self.sort)
        barcodes = sorted((row['barcode'], row['direction']) for row in history['rows'])
        self.assertEqual(barcodes, [('UNIT001', '入荷'), ('UNIT001', '出荷')])
        self.assertEqual(history['unconfirmed_inbound'], 1)
        self.assertEqual(history['unconfirmed_outbound'], 1)
        saved = cleaning_sort.confirmations(self.sort)
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]['delivery_date'], '2026-12-20')
        self.assertTrue(self.inbound.exists())
        second = cleaning_sort.migrate_inbound_outbound(self.sort, self.inbound, self.rental)
        self.assertFalse(second['migrated'])
        again = cleaning_sort.history(self.sort)
        self.assertEqual(len(again['rows']), 2)
        self.assertEqual(len(cleaning_sort.confirmations(self.sort)), 1)
        self.assertEqual(existing['direction'], '出荷')
        with sqlite3.connect(self.inbound) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM records').fetchone()[0], 3)

    def test_source_keeps_stock_desk_and_existing_flows_untouched(self):
        self.assertNotIn('cleaning_sort', (ROOT / 'barcode_delivery.py').read_text(encoding='utf-8'))
        self.assertNotIn('cleaning-sort', (ROOT / 'shipping.py').read_text(encoding='utf-8'))
        switcher = (ROOT / 'workspace-switcher.js').read_text(encoding='utf-8')
        self.assertIn("['cleaning','クリーニング仕分け'", switcher)
        self.assertNotIn("['factory','工場フラグ'", switcher)
        self.assertNotIn("['inbound','入出荷'", switcher)
        self.assertNotIn('/inbound-outbound', switcher)
        index = (ROOT / 'index.html').read_text(encoding='utf-8')
        self.assertIn('data-workspace="cleaning"', index)
        self.assertIn('クリーニング仕分け', index)
        self.assertNotIn('data-workspace="factory"', index)
        self.assertNotIn('06　工場フラグ', index)
        self.assertNotIn('data-workspace="inbound"', index)
        self.assertNotIn('>入出荷<', index)
        self.assertNotIn('06　入出荷', index)
        html = (ROOT / 'cleaning-sort.html').read_text(encoding='utf-8')
        outbound = (ROOT / 'cleaning-sort-outbound.html').read_text(encoding='utf-8')
        factory = (ROOT / 'factory-flags.html').read_text(encoding='utf-8')
        self.assertIn('data-workspace-switch', html)
        self.assertNotIn('id="cs-match-rows"', html)
        self.assertNotIn('id="cs-confirm-rows"', html)
        self.assertNotIn('同じ顧客の未確定分を突き合わせて確定する', html)
        self.assertNotIn('確定したまとまり', html)
        self.assertNotIn('<h1>入荷</h1>', html)
        self.assertNotIn('<h1>出荷</h1>', outbound)
        self.assertNotIn('<h2 id="cs-scan-title">バーコードを記録する</h2>', html)
        self.assertNotIn('<h2 id="cs-scan-title">バーコードを記録する</h2>', outbound)
        self.assertNotIn('id="cs-scan-title"', html)
        self.assertNotIn('id="cs-scan-title"', outbound)
        self.assertNotIn('id="cs-direction-mark"', html)
        self.assertNotIn('id="cs-direction-mark"', outbound)
        self.assertNotIn('class="cs-heading"', html)
        self.assertNotIn('class="cs-heading"', outbound)
        self.assertNotIn('class="cs-eyebrow"', html)
        self.assertIn('<h2 id="cs-scan-heading" class="cs-scan-heading">入荷処理</h2>', html)
        self.assertLess(html.index('id="cs-scan-heading"'), html.index('cs-scan-card'))
        self.assertLess(html.index('id="cs-scan-heading"'), html.index('class="cs-scan-top"'))
        self.assertNotIn('入荷処理', outbound)
        self.assertIn('<h2 id="cs-scan-heading" class="cs-scan-heading">出荷処理</h2>', outbound)
        self.assertLess(outbound.index('id="cs-scan-heading"'), outbound.index('cs-scan-card'))
        self.assertLess(outbound.index('id="cs-scan-heading"'), outbound.index('class="cs-scan-top"'))
        self.assertNotIn('出荷処理', html)
        self.assertIn('/cleaning-sort.css?v=20270102_unconfirmed_outbound', html)
        self.assertIn('/cleaning-sort.css?v=20270102_unconfirmed_outbound', outbound)
        self.assertIn('/cleaning-sort.js?v=20270102_unconfirmed_outbound', html)
        self.assertIn('/cleaning-sort.js?v=20270102_unconfirmed_outbound', outbound)
        self.assertIn('id="cs-barcode"', html)
        self.assertIn('id="cs-barcode"', outbound)
        self.assertIn('<span class="cs-sr-only">バーコード</span>', html)
        self.assertIn('<span class="cs-sr-only">バーコード</span>', outbound)
        self.assertIn('class="cs-scan-top"', html)
        self.assertIn('class="cs-scan-top"', outbound)
        self.assertIn('class="cs-topbar"', html)
        self.assertIn('class="cs-split"', html)
        self.assertIn('class="cs-pane cs-pane-scan"', html)
        self.assertIn('class="cs-pane cs-pane-side"', html)
        self.assertNotIn('class="cs-sidebar"', html)
        self.assertNotIn('class="cs-sidebar"', outbound)
        self.assertLess(html.index('id="cs-record-date"'), html.index('id="cs-barcode"'))
        self.assertLess(html.index('id="cs-barcode"'), html.index('id="cs-record"'))
        self.assertLess(html.index('id="cs-record"'), html.index('id="cs-customer-name"'))
        self.assertLess(html.index('id="cs-customer-name"'), html.index('id="cs-customer-pick"'))
        self.assertLess(html.index('id="cs-customer-pick"'), html.index('id="cs-customer-clear"'))
        self.assertLess(html.index('id="cs-customer-clear"'), html.index('id="cs-site-pick"'))
        self.assertLess(html.index('id="cs-site-pick"'), html.index('id="cs-site-clear"'))
        self.assertLess(html.index('id="cs-site-clear"'), html.index('id="cs-department-pick"'))
        self.assertLess(html.index('id="cs-department-pick"'), html.index('id="cs-department-clear"'))
        self.assertLess(html.index('id="cs-department-clear"'), html.index('id="cs-category-pick"'))
        self.assertLess(html.index('id="cs-category-pick"'), html.index('id="cs-category-value"'))
        self.assertIn('class="cs-category cs-category-end"', html)
        self.assertNotIn('cs-scope-clears', html)
        self.assertNotIn('id="cs-category-pick"', outbound)
        self.assertLess(html.index('id="cs-category-value"'), html.index('id="cs-scope-note"'))
        self.assertLess(html.index('id="cs-scope-note"'), html.index('id="cs-result"'))
        self.assertLess(html.index('id="cs-result"'), html.index('id="cs-count"'))
        self.assertLess(html.index('id="cs-count"'), html.index('id="cs-message"'))
        self.assertLess(html.index('id="cs-message"'), html.index('記録した履歴'))
        self.assertLess(html.index('id="cs-record-date"'), html.index('id="cs-count"'))
        self.assertLess(outbound.index('id="cs-record-date"'), outbound.index('id="cs-barcode"'))
        self.assertLess(outbound.index('id="cs-barcode"'), outbound.index('id="cs-record"'))
        self.assertLess(outbound.index('id="cs-record"'), outbound.index('id="cs-customer-pick"'))
        self.assertLess(outbound.index('id="cs-customer-pick"'), outbound.index('id="cs-customer-name"'))
        self.assertLess(outbound.index('id="cs-customer-name"'), outbound.index('id="cs-customer-clear"'))
        self.assertLess(outbound.index('id="cs-customer-clear"'), outbound.index('id="cs-inbound-scope"'))
        self.assertLess(outbound.index('id="cs-inbound-scope"'), outbound.index('id="cs-result"'))
        self.assertLess(outbound.index('id="cs-result"'), outbound.index('id="cs-count"'))
        self.assertLess(outbound.index('id="cs-count"'), outbound.index('id="cs-message"'))
        self.assertLess(outbound.index('id="cs-message"'), outbound.index('未出荷'))
        self.assertNotIn('記録した履歴', outbound)
        self.assertLess(outbound.index('id="cs-record-date"'), outbound.index('id="cs-count"'))
        css = (ROOT / 'cleaning-sort.css').read_text(encoding='utf-8')
        self.assertIn('.cs-split{display:grid;grid-template-columns:minmax(280px,0.9fr) minmax(0,1.1fr)', css)
        self.assertIn('body.cs-inbound .cs-split{grid-template-columns:minmax(240px,1fr) minmax(0,3fr)}', css)
        self.assertIn('body.cs-outbound .cs-split{grid-template-columns:minmax(280px,1fr) minmax(0,2fr)}', css)
        self.assertLess(css.index('minmax(240px,1fr) minmax(0,3fr)'), css.index('@media(max-width:800px)'))
        self.assertIn('.cs-history-table th,.cs-history-table td{border:1px solid #cfc8bc;', css)
        self.assertIn('.cs-scope-picks,.cs-scope-levels{display:flex;gap:8px;flex-wrap:wrap;align-items:center}', css)
        self.assertIn('.cs-category-end{margin-left:auto}', css)
        self.assertIn('.cs-scope-note{margin:10px 0 0;font-size:13px;color:#5c574f}', css)
        self.assertIn('.cs-main{flex:1;min-width:0;padding:16px 20px 32px}', css)
        self.assertIn('.cs-split{grid-template-columns:1fr}', css)
        self.assertIn('body.cs-inbound .cs-split,\n  body.cs-outbound .cs-split{grid-template-columns:1fr}', css)
        self.assertIn('.cs-card{background:transparent;border:0;border-radius:0;padding:0;margin:0;box-shadow:none}', css)
        self.assertIn('.cs-scan-heading{margin:0 0 10px;font-size:13px;font-weight:600;line-height:1.3;letter-spacing:.04em;text-align:left;color:#2c2a27}', css)
        self.assertIn('.cs-topbar{position:sticky;top:0;z-index:40;display:flex;flex-flow:row wrap;align-items:center;gap:6px 12px;padding:6px 16px;background:#2c2a27;color:#f7f5f1}', css)
        self.assertIn('body{margin:0;background:#eceae6;color:#2c2a27;', css)
        self.assertIn('.cs-count{margin:12px 0 0;font-weight:600}', css)
        self.assertIn('button.cs-count{display:inline;padding:0;border:0;background:transparent;', css)
        self.assertIn('body.cs-outbound #cs-pending-inbound .cs-pending-inbound-filters{display:flex;flex-wrap:nowrap;align-items:center;', css)
        self.assertIn('body.cs-outbound #cs-pending-inbound .cs-pending-inbound-search{flex:1 1 auto;min-width:0}', css)
        self.assertIn('body.cs-outbound #cs-pending-inbound .cs-pending-inbound-date input{width:11em;padding:2px 6px;font-size:12px;line-height:1.2}', css)
        self.assertIn('#cs-message,#cs-match-message,#ff-message{min-height:1.5em;white-space:pre-wrap}', css)
        self.assertIn('body.cs-inbound .cs-scan-card #cs-message,\nbody.cs-outbound .cs-scan-card #cs-message,\nbody.cs-returns .cs-scan-card #cs-message,\nbody.cs-barcode-delete .cs-scan-card #cs-message{margin:8px 0 0;min-height:0}', css)
        self.assertIn('.cs-heading h1{margin:0 0 10px;font-size:18px;line-height:1.3;font-weight:600;letter-spacing:.02em}', css)
        self.assertIn('.cs-nav-link.is-current{border-bottom-color:#f7f5f1}', css)
        self.assertIn('.brandlogo{height:28px;width:auto;background:#fff;border-radius:4px;padding:2px 4px}', css)
        returns = (ROOT / 'cleaning-sort-returns.html').read_text(encoding='utf-8')
        barcode_delete = (ROOT / 'cleaning-sort-barcode-delete.html').read_text(encoding='utf-8')
        self.assertNotIn('入荷処理', returns)
        self.assertNotIn('入荷処理', barcode_delete)
        self.assertNotIn('入荷処理', factory)
        self.assertIn('<h1>返却済にする</h1>', returns)
        self.assertIn('<h1>バーコード削除</h1>', barcode_delete)
        self.assertIn('<h1>工場フラグ</h1>', factory)
        self.assertIn('href="/cleaning-sort"', html)
        self.assertIn('href="/cleaning-sort/outbound"', html)
        self.assertIn('href="/factory-flags"', html)
        self.assertIn('href="/cleaning-sort"', outbound)
        self.assertIn('href="/cleaning-sort/outbound"', outbound)
        self.assertIn('href="/factory-flags"', outbound)
        inbound_nav = html[html.index('<nav class="cs-nav"'):html.index('</nav>')]
        outbound_nav = outbound[outbound.index('<nav class="cs-nav"'):outbound.index('</nav>')]
        factory_nav = factory[factory.index('<nav class="cs-nav"'):factory.index('</nav>')]
        for nav in (inbound_nav, outbound_nav, factory_nav):
            self.assertLess(nav.index('入荷'), nav.index('出荷'))
            self.assertLess(nav.index('出荷'), nav.index('工場フラグ'))
            self.assertLess(nav.index('工場フラグ'), nav.index('返却済にする'))
            self.assertLess(nav.index('返却済にする'), nav.index('バーコード削除'))
            self.assertLess(nav.index('バーコード削除'), nav.index('納品書発行'))
            self.assertNotIn('削除したデータ', nav)
        self.assertNotIn('id="brandtitle"', factory)
        self.assertIn('<h1>工場フラグ</h1>', factory)
        self.assertIn('href="/factory-flags"', factory)
        self.assertNotIn('name="cs-direction"', html)
        self.assertNotIn('name="cs-direction"', outbound)
        self.assertNotIn('type="radio"', html)
        self.assertNotIn('type="radio"', outbound)
        self.assertNotIn('グループ入荷', html)
        self.assertNotIn('data-scope-level', html)
        self.assertNotIn('>顧客まで<', html)
        self.assertNotIn('>拠点まで<', html)
        self.assertNotIn('>部署まで<', html)
        self.assertIn('顧客を選んでから、必要なら拠点、部署の順に選びます。選んだところまでが範囲になります。', html)
        self.assertNotIn('範囲が決まっていないときにバーコードを読むと、そのバーコードの拠点までが範囲になります。', html)
        self.assertIn('顧客を選ぶ', html)
        self.assertIn('部署を解除', html)
        self.assertIn('拠点を解除', html)
        self.assertIn('入荷: —', html)
        self.assertNotIn('グループ入荷', outbound)
        self.assertNotIn('顧客まで', outbound)
        self.assertNotIn('拠点まで', outbound)
        self.assertNotIn('部署まで', outbound)
        self.assertNotIn('顧客を選んでから、必要なら拠点、部署の順に選びます。選んだところまでが範囲になります。', outbound)
        self.assertIn('未確定の出荷: —', outbound)
        self.assertIn('<button type="button" id="cs-count" class="cs-count">未確定の出荷: —</button>', outbound)
        self.assertIn('id="cs-unconfirmed-outbound-popup"', outbound)
        self.assertIn('id="cs-unconfirmed-outbound-rows"', outbound)
        self.assertIn('<th>バーコード</th>', outbound[outbound.index('id="cs-unconfirmed-outbound-popup"'):outbound.index('id="cs-outbound-barcodes-popup"')])
        self.assertIn('<th>顧客</th>', outbound[outbound.index('id="cs-unconfirmed-outbound-popup"'):outbound.index('id="cs-outbound-barcodes-popup"')])
        self.assertIn('<th>拠点</th>', outbound[outbound.index('id="cs-unconfirmed-outbound-popup"'):outbound.index('id="cs-outbound-barcodes-popup"')])
        self.assertIn('<th>部署</th>', outbound[outbound.index('id="cs-unconfirmed-outbound-popup"'):outbound.index('id="cs-outbound-barcodes-popup"')])
        self.assertIn('<th>商品</th>', outbound[outbound.index('id="cs-unconfirmed-outbound-popup"'):outbound.index('id="cs-outbound-barcodes-popup"')])
        self.assertIn('<th>サイズ</th>', outbound[outbound.index('id="cs-unconfirmed-outbound-popup"'):outbound.index('id="cs-outbound-barcodes-popup"')])
        self.assertIn('<th>出荷日</th>', outbound[outbound.index('id="cs-unconfirmed-outbound-popup"'):outbound.index('id="cs-outbound-barcodes-popup"')])
        self.assertIn('<th>操作</th>', outbound[outbound.index('id="cs-unconfirmed-outbound-popup"'):outbound.index('id="cs-outbound-barcodes-popup"')])
        self.assertNotIn('id="cs-unconfirmed-outbound-popup"', html)
        self.assertIn('<p id="cs-count" class="cs-count">入荷: —</p>', html)
        self.assertIn('顧客を選ぶ', outbound)
        self.assertNotIn('拠点を選ぶ', outbound)
        self.assertNotIn('部署を選ぶ', outbound)
        self.assertIn('id="cs-customer-pick"', outbound)
        self.assertIn('id="cs-outbound-remaining-count"', outbound)
        self.assertIn('id="cs-customer-clear"', outbound)
        self.assertIn('id="cs-inbound-scope"', outbound)
        self.assertIn('id="cs-outbound-compare"', outbound)
        self.assertIn('未出荷', outbound)
        self.assertNotIn('出荷済み', outbound)
        self.assertIn('id="cs-outbound-product-rows"', outbound)
        self.assertIn('<th>商品名</th>', outbound)
        self.assertIn('<th>入荷点数</th>', outbound)
        self.assertIn('<th>出荷点数</th>', outbound)
        self.assertIn('<th>判定</th>', outbound)
        self.assertIn('出荷したバーコード', outbound)
        self.assertIn('id="cs-pending-inbound-search"', outbound)
        self.assertIn('id="cs-confirm"', outbound)
        self.assertNotIn('id="cs-match-card"', outbound)
        self.assertNotIn('入荷枚数', outbound)
        self.assertNotIn('同じ顧客の未確定分を突き合わせて確定する', outbound)
        self.assertLess(outbound.index('id="cs-barcode"'), outbound.index('id="cs-customer-clear"'))
        self.assertLess(outbound.index('id="cs-scan-form"'), outbound.index('id="cs-outbound-compare"'))
        self.assertLess(outbound.index('id="cs-outbound-product-rows"'), outbound.index('id="cs-outbound-remaining-count"'))
        self.assertLess(outbound.index('id="cs-outbound-remaining-count"'), outbound.index('id="cs-outbound-barcodes-open"'))
        self.assertLess(outbound.index('id="cs-outbound-barcodes-open"'), outbound.index('id="cs-delivery-date"'))
        self.assertLess(outbound.index('id="cs-delivery-date"'), outbound.index('id="cs-confirm"'))
        self.assertNotIn('id="brandtitle"', html)
        self.assertNotIn('id="brandtitle"', outbound)
        self.assertLess(html.index('data-workspace-switch'), html.index('<nav class="cs-nav"'))
        self.assertLess(html.index('</nav>'), html.index('id="cs-user-name"'))
        self.assertLess(html.index('id="cs-user-name"'), html.index('class="brandlogo"'))
        self.assertLess(outbound.index('data-workspace-switch'), outbound.index('<nav class="cs-nav"'))
        self.assertLess(outbound.index('id="cs-pending-inbound"'), outbound.index('class="cs-pane cs-pane-side"'))
        self.assertIn('id="cs-pending-inbound-date"', outbound)
        self.assertIn('class="cs-pending-inbound-filters"', outbound)
        self.assertLess(outbound.index('id="cs-pending-inbound-title"'), outbound.index('class="cs-pending-inbound-filters"'))
        self.assertLess(outbound.index('class="cs-pending-inbound-filters"'), outbound.index('id="cs-pending-inbound-date"'))
        self.assertLess(outbound.index('id="cs-pending-inbound-date"'), outbound.index('id="cs-pending-inbound-search"'))
        self.assertNotIn('id="cs-pending-inbound-date"', html)
        self.assertNotIn('id="cs-group-start"', outbound)
        self.assertNotIn('id="cs-match-rows"', outbound)
        self.assertIn('id="cs-confirm-rows"', outbound)
        self.assertIn('<th>拠点</th>', outbound[outbound.index('id="cs-confirm-title"'):])
        self.assertIn('<th>部署</th>', outbound[outbound.index('id="cs-confirm-title"'):])
        server_src = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn('/cleaning-sort', server_src)
        self.assertIn('/cleaning-sort/outbound', server_src)
        self.assertIn("Location': '/cleaning-sort'", server_src)
        self.assertFalse((ROOT / 'inbound-outbound.html').exists())
        self.assertFalse((ROOT / 'inbound_outbound.py').exists())
        self.assertNotIn('cleaning_sort', (ROOT / 'stock-desk' / 'server.py').read_text(encoding='utf-8'))

    def start_group(self, user=None):
        return cleaning_sort.start_group_inbound(self.sort, user or self.floor)

    def clear_group(self, user=None):
        return cleaning_sort.clear_group_inbound(self.sort, user or self.floor)

    def group_state(self, user=None):
        return cleaning_sort.group_inbound_state(self.sort, user or self.floor, self.stock)

    def inbound_customer(self, user=None):
        return cleaning_sort.inbound_customer_state(self.sort, user or self.floor, self.stock)

    def select_customer(self, customer_id, user=None):
        return cleaning_sort.select_inbound_customer(self.sort, user or self.floor, customer_id, self.stock)

    def select_category(self, category, user=None):
        return cleaning_sort.select_inbound_category(self.sort, user or self.floor, category, self.stock)

    def clear_customer(self, user=None):
        return cleaning_sort.clear_inbound_customer(self.sort, user or self.floor)

    def outbound_customer(self, user=None):
        return cleaning_sort.outbound_customer_state(self.sort, user or self.floor, self.stock)

    def select_outbound_customer(self, customer_id, user=None):
        return cleaning_sort.select_outbound_customer(self.sort, user or self.floor, customer_id, self.stock, self.rental)

    def clear_outbound_customer(self, user=None):
        return cleaning_sort.clear_outbound_customer(self.sort, user or self.floor)

    def outbound_compare(self, user=None):
        return cleaning_sort.outbound_compare(self.sort, user or self.floor, self.rental, self.stock, self.desk_conn)

    def add_pants(self):
        with sqlite3.connect(self.stock) as stock:
            stock.execute("INSERT INTO products VALUES(2, 'A02', 'パンツ', '紺', 1, NULL, '制服')")
            stock.execute("INSERT INTO product_sizes VALUES(2, 2, 'M', 1)")
            stock.execute("INSERT INTO customer_products VALUES(11, 1, 2, '刺繍', 1)")
            stock.commit()
        self.data['products'].append(dict(id=2, code='A02', name='パンツ', color='紺', sizes=['M']))
        self.data['handles'].append(dict(id=11, customer_id=1, product_id=2, embroidery='刺繍'))

    def test_normal_scan_records_same_customer_mixed_categories(self):
        rental_item = self.setup_in_use(barcode='UNIT001', service_type='レンタル')
        lease_item = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02', service_type='リース')
        cl_item = self.setup_in_use(barcode='UNIT003', wearer_name='着用者C', employee_code='EMP03', service_type='CL')
        other = self.setup_in_use(barcode='UNITB01', wearer_name='着用者D', employee_code='EMP04', customer_id=2, handle=20, site_id='site2', service_type='CL')
        first = self.record('入荷', rental_item['barcode'])
        second = self.record('入荷', lease_item['barcode'])
        third = self.record('入荷', cl_item['barcode'])
        self.assertTrue(first['stored'])
        self.assertTrue(second['stored'])
        self.assertTrue(third['stored'])
        self.assertEqual(first['inbound_customer_id'], 1)
        self.assertEqual(first['inbound_customer_name'], '顧客A')
        with self.assertRaises(ValueError) as err:
            self.record('入荷', other['barcode'])
        self.assertEqual(str(err.exception), cleaning_sort.RANGE_MISMATCH)
        self.assertEqual(sorted(row['barcode'] for row in self.history_rows()), ['UNIT001', 'UNIT002', 'UNIT003'])
        self.assertFalse(self.group_state()['group_inbound'])

    def test_selected_category_rejects_other_categories(self):
        rental_item = self.setup_in_use(barcode='UNIT001', service_type='レンタル')
        lease_item = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02', service_type='リース')
        self.save(dict(entity='unit', customer_id=1, barcode='WAIT001', customer_product_id=10, size='M', status='待機'))
        self.assertEqual(self.inbound_customer()['inbound_category'], '')
        self.select_category('レンタル')
        for barcode in (lease_item['barcode'], 'WAIT001'):
            with self.assertRaises(ValueError) as err:
                self.record('入荷', barcode)
            self.assertEqual(str(err.exception), '選んだ区分の商品ではありません')
        self.assertIsNone(self.inbound_customer()['inbound_customer_id'])
        self.assertTrue(self.record('入荷', rental_item['barcode'])['stored'])
        self.assertEqual([row['barcode'] for row in self.history_rows()], ['UNIT001'])
        self.select_category('すべて')
        self.assertTrue(self.record('入荷', lease_item['barcode'])['stored'])

    def test_selected_category_is_kept_per_user(self):
        self.select_category('リース', self.floor)
        cleaning_sort.initialize(self.sort)
        self.assertEqual(self.inbound_customer(self.floor)['inbound_category'], 'リース')
        self.assertEqual(self.inbound_customer(self.owner)['inbound_category'], '')
        self.assertEqual(self.select_customer(1)['inbound_category'], 'リース')
        with self.assertRaises(ValueError):
            self.select_category('不明')

    def test_saved_group_inbound_state_is_ignored(self):
        first = self.setup_in_use(barcode='UNIT001', service_type='レンタル')
        lease_item = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02', service_type='リース')
        with sqlite3.connect(self.sort) as conn:
            conn.execute(
                "INSERT INTO group_inbound(user_id,active,customer_id,customer_name,category) VALUES(?,1,2,'顧客B','CL')",
                (self.floor['id'],),
            )
            conn.commit()
        self.assertTrue(self.record('入荷', first['barcode'])['stored'])
        self.assertTrue(self.record('入荷', lease_item['barcode'])['stored'])
        self.assertIsNone(self.clear_customer()['inbound_customer_id'])
        self.assertEqual(self.select_customer(1)['inbound_customer_id'], 1)

    def test_group_inbound_does_not_restrict_outbound(self):
        first = self.setup_in_use(barcode='UNIT001', service_type='レンタル')
        other = self.setup_in_use(barcode='UNITB01', wearer_name='着用者D', employee_code='EMP04', customer_id=2, handle=20, site_id='site2', service_type='CL')
        self.start_group()
        self.record('入荷', first['barcode'])
        self.record('入荷', other['barcode'], self.owner)
        outbound = self.record('出荷', other['barcode'])
        self.assertTrue(outbound['stored'])
        self.assertEqual(outbound['direction'], '出荷')
        self.assertEqual(self.inbound_customer()['inbound_customer_id'], 1)
        with self.assertRaises(ValueError):
            self.record('入荷', other['barcode'])
        self.assertEqual(sorted((row['barcode'], row['direction']) for row in self.history_rows()), [('UNIT001', '入荷'), ('UNITB01', '入荷'), ('UNITB01', '出荷')])

    def test_cleaning_only_counts_as_cl_and_customer_id_is_used(self):
        with sqlite3.connect(self.stock) as stock:
            stock.execute("INSERT INTO customers(id, name, active) VALUES(3, '顧客A', 1)")
            stock.execute("INSERT INTO customer_products VALUES(30, 3, 1, '刺繍', 1)")
            stock.commit()
        self.data['customers'].append(dict(id=3, name='顧客A'))
        self.data['handles'].append(dict(id=30, customer_id=3, product_id=1, embroidery='刺繍'))
        self.data['sites'].append(dict(id='site3', customer_id=3, name='旭川店'))
        first = self.setup_in_use(barcode='UNITCL1', service_type='CL')
        same = self.setup_in_use(barcode='UNITCL2', wearer_name='着用者B', employee_code='EMP02', service_type='クリーニングのみ')
        same_name = self.setup_in_use(barcode='UNITC01', wearer_name='着用者C', employee_code='EMP03', customer_id=3, handle=30, site_id='site3', service_type='CL')
        found_cl = cleaning_sort.lookup_barcode(self.rental, self.stock, self.desk_conn, first['barcode'])
        found_only = cleaning_sort.lookup_barcode(self.rental, self.stock, self.desk_conn, same['barcode'])
        self.assertEqual(found_cl['category'], 'CL')
        self.assertEqual(found_only['category'], 'CL')
        self.select_category('CL')
        baseline = self.record('入荷', first['barcode'])
        self.assertEqual(baseline['inbound_category'], 'CL')
        matched = self.record('入荷', same['barcode'])
        self.assertTrue(matched['stored'])
        with self.assertRaises(ValueError) as err:
            self.record('入荷', same_name['barcode'])
        self.assertEqual(str(err.exception), cleaning_sort.RANGE_MISMATCH)
        self.assertEqual(sorted(row['barcode'] for row in self.history_rows()), ['UNITCL1', 'UNITCL2'])

    def test_inbound_category_source_checks_on_server_without_blocking_match(self):
        source = (ROOT / 'cleaning_sort.py').read_text(encoding='utf-8')
        record_fn = source[source.index('def record('):source.index('def group_inbound_state(')]
        inbound_fn = source[source.index('def _record_inbound('):source.index('def record(')]
        self.assertIn('_assert_inbound_category', inbound_fn)
        self.assertNotIn('_assert_group_inbound', source)
        self.assertIn('BEGIN IMMEDIATE', inbound_fn)
        self.assertNotIn('match_customers', record_fn)
        html = (ROOT / 'cleaning-sort.html').read_text(encoding='utf-8')
        for removed in ('グループ入荷', 'id="cs-group-start"', 'id="cs-group-clear"', 'id="cs-group"', 'グループ設定'):
            self.assertNotIn(removed, html)
        self.assertNotIn('group-inbound', (ROOT / 'cleaning-sort.js').read_text(encoding='utf-8'))

    def test_first_successful_inbound_sets_customer(self):
        first = self.setup_in_use(barcode='UNIT001', service_type='レンタル')
        same = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02', service_type='リース')
        self.assertIsNone(self.inbound_customer()['inbound_customer_id'])
        recorded = self.record('入荷', first['barcode'])
        self.assertTrue(recorded['stored'])
        self.assertEqual(recorded['inbound_customer_id'], 1)
        self.assertEqual(self.inbound_customer()['inbound_customer_id'], 1)
        matched = self.record('入荷', same['barcode'])
        self.assertTrue(matched['stored'])
        self.assertEqual(self.inbound_customer()['inbound_customer_id'], 1)

    def test_selected_customer_rejects_other_customer_inbound(self):
        first = self.setup_in_use(barcode='UNIT001', service_type='レンタル')
        other = self.setup_in_use(barcode='UNITB01', wearer_name='着用者D', employee_code='EMP04', customer_id=2, handle=20, site_id='site2', service_type='レンタル')
        selected = self.select_customer(2)
        self.assertEqual(selected['inbound_customer_id'], 2)
        self.assertEqual(selected['inbound_customer_name'], '顧客B')
        with self.assertRaises(ValueError) as err:
            self.record('入荷', first['barcode'])
        self.assertEqual(str(err.exception), cleaning_sort.RANGE_MISMATCH)
        recorded = self.record('入荷', other['barcode'])
        self.assertTrue(recorded['stored'])
        self.assertEqual([row['barcode'] for row in self.history_rows()], ['UNITB01'])

    def test_rejected_inbound_does_not_set_customer(self):
        first = self.setup_in_use(barcode='UNIT001', service_type='レンタル')
        blocked = self.setup_in_use(barcode='UNIT009', wearer_name='着用者E', employee_code='EMP05')
        rental.save(self.rental, self.data, self.owner, dict(entity='loan', action='mark_unreturned', id=blocked['loan'], version=1))
        with self.assertRaises(ValueError) as missing:
            self.record('入荷', 'NO-SUCH')
        self.assertEqual(str(missing.exception), cleaning_sort.NOT_FOUND)
        with self.assertRaises(ValueError) as unreturned:
            self.record('入荷', blocked['barcode'])
        self.assertEqual(str(unreturned.exception), cleaning_sort.PULL_OR_DISCARD)
        self.assertIsNone(self.inbound_customer()['inbound_customer_id'])
        recorded = self.record('入荷', first['barcode'])
        self.assertEqual(recorded['inbound_customer_id'], 1)
        duplicate = self.record('入荷', first['barcode'])
        self.assertTrue(duplicate['duplicate'])
        self.clear_customer()
        again = self.record('入荷', first['barcode'])
        self.assertTrue(again['duplicate'])
        self.assertIsNone(self.inbound_customer()['inbound_customer_id'])

    def test_unknown_customer_barcode_does_not_set_or_pass_lock(self):
        known = self.setup_in_use(barcode='UNIT001', service_type='レンタル')
        unknown_item = self.setup_in_use(barcode='NOCUST1', wearer_name='着用者E', employee_code='EMP05')
        original = cleaning_sort.lookup_barcode

        def wrapped(rental_path, stock_path, desk, barcode):
            found = original(rental_path, stock_path, desk, barcode)
            if found and found['barcode'] == unknown_item['barcode']:
                found = dict(found)
                found['customer_id'] = None
                found['customer_name'] = ''
            return found

        with patch.object(cleaning_sort, 'lookup_barcode', side_effect=wrapped):
            with self.assertRaises(ValueError) as unknown:
                self.record('入荷', unknown_item['barcode'])
            self.assertEqual(str(unknown.exception), cleaning_sort.NEED_CUSTOMER)
            self.assertIsNone(self.inbound_customer()['inbound_customer_id'])
            recorded = self.record('入荷', known['barcode'])
            self.assertEqual(recorded['inbound_customer_id'], 1)
            with self.assertRaises(ValueError) as locked:
                self.record('入荷', unknown_item['barcode'])
            self.assertEqual(str(locked.exception), cleaning_sort.NEED_CUSTOMER)
        self.assertEqual([row['barcode'] for row in self.history_rows()], ['UNIT001'])

    def test_clear_inbound_customer_allows_reset(self):
        first = self.setup_in_use(barcode='UNIT001', service_type='レンタル')
        other = self.setup_in_use(barcode='UNITB01', wearer_name='着用者D', employee_code='EMP04', customer_id=2, handle=20, site_id='site2', service_type='レンタル')
        self.record('入荷', first['barcode'])
        cleared = self.clear_customer()
        self.assertIsNone(cleared['inbound_customer_id'])
        recorded = self.record('入荷', other['barcode'])
        self.assertTrue(recorded['stored'])
        self.assertEqual(recorded['inbound_customer_id'], 2)
        self.select_customer(1)
        with self.assertRaises(ValueError) as err:
            self.record('入荷', other['barcode'])
        self.assertEqual(str(err.exception), cleaning_sort.RANGE_MISMATCH)

    def test_outbound_does_not_require_or_set_customer(self):
        first = self.setup_in_use(barcode='UNIT001', service_type='レンタル')
        other = self.setup_in_use(barcode='UNITB01', wearer_name='着用者D', employee_code='EMP04', customer_id=2, handle=20, site_id='site2', service_type='CL')
        self.record('入荷', other['barcode'])
        outbound = self.record('出荷', other['barcode'])
        self.assertTrue(outbound['stored'])
        self.assertEqual(self.inbound_customer()['inbound_customer_id'], 2)
        self.assertEqual(self.outbound_customer()['outbound_customer_id'], 2)
        self.clear_customer()
        inbound = self.record('入荷', first['barcode'])
        self.assertEqual(inbound['inbound_customer_id'], 1)
        self.assertEqual(self.outbound_customer()['outbound_customer_id'], 2)
        other_out = self.record('出荷', other['barcode'])
        self.assertTrue(other_out['duplicate'])
        self.assertEqual(other_out['direction'], '出荷')
        self.assertEqual(self.inbound_customer()['inbound_customer_id'], 1)
        self.assertEqual(self.outbound_customer()['outbound_customer_id'], 2)

    def test_inbound_customer_state_is_kept_per_user(self):
        first = self.setup_in_use(barcode='UNIT001', service_type='レンタル')
        other = self.setup_in_use(barcode='UNITB01', wearer_name='着用者D', employee_code='EMP04', customer_id=2, handle=20, site_id='site2', service_type='リース')
        recorded = self.record('入荷', first['barcode'], self.floor)
        self.assertEqual(recorded['inbound_customer_id'], 1)
        other_user = self.record('入荷', other['barcode'], self.owner)
        self.assertTrue(other_user['stored'])
        self.assertEqual(self.inbound_customer(self.owner)['inbound_customer_id'], 2)
        self.assertEqual(self.inbound_customer(self.floor)['inbound_customer_id'], 1)
        with self.assertRaises(ValueError):
            self.record('入荷', other['barcode'], self.floor)

    def test_customer_list_reads_active_stock_customers(self):
        with sqlite3.connect(self.stock) as stock:
            stock.execute("INSERT INTO customers(id, name, active, kana) VALUES(3, '顧客C', 0, 'コキャクシー')")
            stock.execute("UPDATE customers SET kana='コキャクエー' WHERE id=1")
            stock.commit()
        listed = cleaning_sort.list_customers(self.stock, self.floor)
        names = [row['name'] for row in listed['customers']]
        self.assertEqual(names, ['顧客A', '顧客B'])
        self.assertEqual(listed['customers'][0]['kana'], 'コキャクエー')
        source = (ROOT / 'cleaning_sort.py').read_text(encoding='utf-8')
        inbound_fn = source[source.index('def _record_inbound('):source.index('def _record_outbound(')]
        outbound_fn = source[source.index('def _record_outbound('):source.index('def _needs_unreturned_return(')]
        decide_fn = source[source.index('def _decide_outbound_range('):source.index('def _normalize_factory_flag(')]
        self.assertIn('RANGE_MISMATCH', source)
        self.assertIn('_assert_inbound_customer', inbound_fn)
        self.assertIn('BEGIN IMMEDIATE', inbound_fn)
        self.assertIn('_decide_outbound_range', outbound_fn)
        self.assertIn('BATCH_MISMATCH', decide_fn)
        self.assertIn('RANGE_MISMATCH', decide_fn)
        self.assertIn('BEGIN IMMEDIATE', outbound_fn)
        self.assertIn('NO_INBOUND_SCOPE', decide_fn)
        html = (ROOT / 'cleaning-sort.html').read_text(encoding='utf-8')
        self.assertIn('id="cs-customer-pick"', html)
        self.assertIn('id="cs-customer-popup"', html)
        self.assertIn('id="cs-customer-search"', html)
        self.assertNotIn('id="cs-customer-rows"', html)

    def test_outbound_customer_is_separate_from_inbound_and_kept_per_user(self):
        first = self.setup_in_use(barcode='UNIT001', service_type='レンタル')
        other = self.setup_in_use(barcode='UNITB01', wearer_name='着用者D', employee_code='EMP04', customer_id=2, handle=20, site_id='site2', service_type='レンタル')
        self.select_customer(1)
        self.assertEqual(self.inbound_customer()['inbound_customer_id'], 1)
        self.assertIsNone(self.outbound_customer()['outbound_customer_id'])
        selected = self.select_outbound_customer(2)
        self.assertEqual(selected['outbound_customer_id'], 2)
        self.assertEqual(selected['outbound_customer_name'], '顧客B')
        self.assertEqual(self.inbound_customer()['inbound_customer_id'], 1)
        self.assertEqual(self.outbound_customer(self.owner)['outbound_customer_id'], None)
        self.select_outbound_customer(1, self.owner)
        self.assertEqual(self.outbound_customer()['outbound_customer_id'], 2)
        self.assertEqual(self.outbound_customer(self.owner)['outbound_customer_id'], 1)
        self.assertEqual(selected['outbound_scope_level'], '')
        inbound_other = self.record('入荷', other['barcode'], self.owner)
        self.assertTrue(inbound_other['stored'])
        recorded = self.record('出荷', other['barcode'])
        self.assertTrue(recorded['stored'])
        self.assertEqual(self.outbound_customer()['outbound_customer_id'], 2)
        self.assertEqual(self.inbound_customer()['inbound_customer_id'], 1)
        with self.assertRaises(ValueError) as err:
            self.record('出荷', first['barcode'])
        self.assertEqual(str(err.exception), cleaning_sort.RANGE_MISMATCH)
        self.assertEqual(self.inbound_customer(self.owner)['inbound_customer_id'], 2)
        self.assertEqual(self.outbound_customer()['outbound_customer_id'], 2)

    def test_outbound_scan_does_not_choose_customer(self):
        first = self.setup_in_use(barcode='UNIT001', service_type='レンタル')
        self.record('入荷', first['barcode'])
        recorded = self.record('出荷', first['barcode'])
        self.assertTrue(recorded['stored'])
        self.assertEqual(recorded.get('outbound_customer_id'), 1)
        self.assertEqual(self.outbound_customer()['outbound_customer_id'], 1)
        compare = self.outbound_compare()
        self.assertEqual(compare['outbound_customer_id'], 1)
        self.assertEqual([row['barcode'] for row in compare['inbound_barcodes']], ['UNIT001'])
        self.assertEqual([row['barcode'] for row in compare['outbound_barcodes']], ['UNIT001'])
        self.assertEqual(compare['remaining_inbound_count'], 0)
        self.assertEqual(compare['remaining_inbound_barcodes'], [])

    def test_selected_outbound_customer_rejects_other_customer_by_id(self):
        with sqlite3.connect(self.stock) as stock:
            stock.execute("INSERT INTO customers(id, name, active) VALUES(3, '顧客A', 1)")
            stock.execute("INSERT INTO customer_products VALUES(30, 3, 1, '刺繍', 1)")
            stock.commit()
        self.data['customers'].append(dict(id=3, name='顧客A'))
        self.data['handles'].append(dict(id=30, customer_id=3, product_id=1, embroidery='刺繍'))
        self.data['sites'].append(dict(id='site3', customer_id=3, name='旭川店'))
        first = self.setup_in_use(barcode='UNIT001', service_type='レンタル')
        same_name = self.setup_in_use(barcode='UNITC01', wearer_name='着用者C', employee_code='EMP03', customer_id=3, handle=30, site_id='site3', service_type='レンタル')
        other = self.setup_in_use(barcode='UNITB01', wearer_name='着用者D', employee_code='EMP04', customer_id=2, handle=20, site_id='site2', service_type='レンタル')
        self.record('入荷', first['barcode'])
        self.select_outbound_customer(1)
        recorded = self.record('出荷', first['barcode'])
        self.assertTrue(recorded['stored'])
        with self.assertRaises(ValueError) as same_name_err:
            self.record('出荷', same_name['barcode'])
        self.assertEqual(str(same_name_err.exception), cleaning_sort.RANGE_MISMATCH)
        with self.assertRaises(ValueError) as other_err:
            self.record('出荷', other['barcode'])
        self.assertEqual(str(other_err.exception), cleaning_sort.RANGE_MISMATCH)
        self.assertEqual(sorted((row['barcode'], row['direction']) for row in self.history_rows()), [
            ('UNIT001', '入荷'),
            ('UNIT001', '出荷'),
        ])
        cleared = self.clear_outbound_customer()
        self.assertIsNone(cleared['outbound_customer_id'])
        self.record('入荷', other['barcode'], self.owner)
        mixed = self.record('出荷', other['barcode'])
        self.assertTrue(mixed['stored'])

    def test_outbound_compare_matches_barcodes_per_product_and_total(self):
        self.add_pants()
        shirt = self.setup_in_use(barcode='UNIT001')
        pants = self.setup_in_use(barcode='UNITP01', wearer_name='着用者B', employee_code='EMP02', handle=11)
        other_shirt = self.setup_in_use(barcode='UNIT002', wearer_name='着用者C', employee_code='EMP03')
        self.record('入荷', shirt['barcode'])
        self.record('入荷', pants['barcode'])
        self.select_outbound_customer(1)
        empty_out = self.outbound_compare()
        self.assertEqual(empty_out['inbound_count'], 2)
        self.assertEqual(empty_out['outbound_count'], 0)
        self.assertFalse(empty_out['matched'])
        self.assertEqual([row['barcode'] for row in empty_out['inbound_barcodes']], ['UNIT001', 'UNITP01'])
        self.assertEqual(empty_out['remaining_inbound_count'], 2)
        self.assertEqual([row['barcode'] for row in empty_out['remaining_inbound_barcodes']], ['UNIT001', 'UNITP01'])
        self.assertEqual(empty_out['inbound_barcodes'][0]['wearer_name'], '着用者A')
        self.assertEqual(empty_out['inbound_barcodes'][0]['product_name'], '白衣')
        self.assertEqual(empty_out['inbound_barcodes'][0]['size'], 'M')
        products = {row['product_name']: row for row in empty_out['products']}
        self.assertEqual(products['白衣']['inbound_count'], 1)
        self.assertEqual(products['パンツ']['inbound_count'], 1)
        self.assertFalse(products['白衣']['matched'])
        inbound_other = self.record('入荷', other_shirt['barcode'])
        self.record('出荷', other_shirt['barcode'])
        same_count = self.outbound_compare()
        self.assertEqual(same_count['inbound_count'], 3)
        self.assertEqual(same_count['outbound_count'], 1)
        self.assertFalse(same_count['matched'])
        products = {row['product_name']: row for row in same_count['products']}
        self.assertEqual(products['白衣']['inbound_count'], 2)
        self.assertEqual(products['白衣']['outbound_count'], 1)
        self.assertFalse(products['白衣']['matched'])
        self.assertEqual([row['barcode'] for row in same_count['inbound_barcodes']], ['UNIT001', 'UNITP01', 'UNIT002'])
        self.assertEqual(same_count['remaining_inbound_count'], 2)
        self.assertEqual([row['barcode'] for row in same_count['remaining_inbound_barcodes']], ['UNIT001', 'UNITP01'])
        outbound_mismatch = next(row for row in self.history_rows() if row['barcode'] == 'UNIT002' and row['direction'] == '出荷')
        cleaning_sort.cancel(self.sort, self.floor, outbound_mismatch['id'])
        cleaning_sort.cancel(self.sort, self.floor, inbound_other['id'])
        restored = self.outbound_compare()
        self.assertEqual(restored['remaining_inbound_count'], 2)
        self.record('出荷', shirt['barcode'])
        partial = self.outbound_compare()
        products = {row['product_name']: row for row in partial['products']}
        self.assertTrue(products['白衣']['matched'])
        self.assertFalse(products['パンツ']['matched'])
        self.assertFalse(partial['matched'])
        self.assertEqual([row['barcode'] for row in partial['inbound_barcodes']], ['UNIT001', 'UNITP01'])
        self.assertEqual(partial['remaining_inbound_count'], 1)
        self.assertEqual([row['barcode'] for row in partial['remaining_inbound_barcodes']], ['UNITP01'])
        self.record('出荷', pants['barcode'])
        matched = self.outbound_compare()
        self.assertTrue(matched['matched'])
        self.assertEqual(matched['inbound_count'], 2)
        self.assertEqual(matched['outbound_count'], 2)
        self.assertEqual(matched['remaining_inbound_count'], 0)
        self.assertEqual(matched['remaining_inbound_barcodes'], [])
        products = {row['product_name']: row for row in matched['products']}
        self.assertTrue(products['白衣']['matched'])
        self.assertTrue(products['パンツ']['matched'])
        self.assertEqual(sorted(row['barcode'] for row in matched['outbound_barcodes']), ['UNIT001', 'UNITP01'])
        self.assertEqual([row['barcode'] for row in matched['inbound_barcodes']], ['UNIT001', 'UNITP01'])

    def test_unconfirmed_inbound_groups_by_customer_and_date(self):
        first = self.setup_in_use(barcode='UNIT001')
        second = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02')
        third = self.setup_in_use(barcode='UNIT003', wearer_name='着用者C', employee_code='EMP03')
        other = self.setup_in_use(barcode='UNITB01', wearer_name='着用者D', employee_code='EMP04', customer_id=2, handle=20, site_id='site2')
        self.record('入荷', third['barcode'], recorded_date='2026-12-03')
        self.record('入荷', first['barcode'], recorded_date='2026-12-01')
        self.record('入荷', second['barcode'], recorded_date='2026-12-01')
        self.clear_customer()
        self.record('入荷', other['barcode'], recorded_date='2026-12-01')
        shipped = self.record('出荷', other['barcode'])

        def listed():
            return cleaning_sort.unconfirmed_inbound(self.sort, self.floor, self.rental, self.stock)['rows']

        self.assertEqual([(row['customer_name'], row['count'], row['inbound_date']) for row in listed()], [
            ('顧客A', 2, '2026-12-01'),
            ('顧客B', 1, '2026-12-01'),
            ('顧客A', 1, '2026-12-03'),
        ])
        row = self.outbound_compare()['outbound_barcodes'][0]
        self.assertEqual(row['id'], shipped['id'])
        self.assertFalse(row['confirmed'])
        self.confirm(2, '2026-12-05')
        self.assertEqual([item['customer_id'] for item in listed()], [1, 1])
        with sqlite3.connect(self.stock) as stock:
            stock.execute('UPDATE customers SET active=0 WHERE id=1')
        self.assertEqual(listed(), [])
        with self.assertRaises(PermissionError):
            cleaning_sort.unconfirmed_inbound(self.sort, dict(self.floor, must_change=1), self.rental, self.stock)

    def test_unconfirmed_inbound_filters_by_inbound_date(self):
        first = self.setup_in_use(barcode='UNIT001')
        second = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02')
        third = self.setup_in_use(barcode='UNIT003', wearer_name='着用者C', employee_code='EMP03')
        other = self.setup_in_use(barcode='UNITB01', wearer_name='着用者D', employee_code='EMP04', customer_id=2, handle=20, site_id='site2')
        self.record('入荷', first['barcode'], recorded_date='2026-12-01')
        self.record('入荷', second['barcode'], recorded_date='2026-12-01')
        self.record('入荷', third['barcode'], recorded_date='2026-12-03')
        self.clear_customer()
        self.record('入荷', other['barcode'], recorded_date='2026-12-01')

        all_rows = cleaning_sort.unconfirmed_inbound(self.sort, self.floor, self.rental, self.stock)['rows']
        self.assertEqual([(row['customer_name'], row['count'], row['inbound_date']) for row in all_rows], [
            ('顧客A', 2, '2026-12-01'),
            ('顧客B', 1, '2026-12-01'),
            ('顧客A', 1, '2026-12-03'),
        ])
        one_day = cleaning_sort.unconfirmed_inbound(self.sort, self.floor, self.rental, self.stock, '2026-12-01')['rows']
        self.assertEqual([(row['customer_name'], row['count'], row['inbound_date']) for row in one_day], [
            ('顧客A', 2, '2026-12-01'),
            ('顧客B', 1, '2026-12-01'),
        ])
        self.assertEqual(cleaning_sort.unconfirmed_inbound(self.sort, self.floor, self.rental, self.stock, '2026-12-02')['rows'], [])
        self.assertEqual(
            [(row['customer_name'], row['inbound_date']) for row in cleaning_sort.unconfirmed_inbound(self.sort, self.floor, self.rental, self.stock, '')['rows']],
            [('顧客A', '2026-12-01'), ('顧客B', '2026-12-01'), ('顧客A', '2026-12-03')],
        )
        with self.assertRaises(ValueError):
            cleaning_sort.unconfirmed_inbound(self.sort, self.floor, self.rental, self.stock, '2026-02-30')

    def pending_inbound_rows(self):
        return cleaning_sort.unconfirmed_inbound(self.sort, self.floor, self.rental, self.stock)['rows']

    def stored_category(self, barcode):
        with sqlite3.connect(self.sort) as conn:
            row = conn.execute(
                "SELECT category FROM records WHERE barcode=? AND direction='入荷' AND cancelled=0 AND confirmed=0",
                (barcode,),
            ).fetchone()
        return row[0] if row else None

    def test_unconfirmed_inbound_groups_by_inbound_scope(self):
        self.add_second_site()
        sapporo_sales = self.setup_in_use(barcode='UNIT001', site_id='site1', department='営業')
        sapporo_make = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02', site_id='site1', department='製造')
        asahikawa = self.setup_in_use(barcode='UNIT003', wearer_name='着用者C', employee_code='EMP03', site_id='site1b', department='営業')
        company_a = self.setup_in_use(barcode='UNIT004', wearer_name='着用者E', employee_code='EMP05', site_id='site1', department='営業')
        company_b = self.setup_in_use(barcode='UNITS2', wearer_name='着用者S', employee_code='EMP06', site_id='site1b', department='製造')
        company_plain_a = self.setup_in_use(barcode='UNIT005', wearer_name='着用者F', employee_code='EMP08', site_id='site1')
        company_plain_b = self.setup_in_use(barcode='UNIT006', wearer_name='着用者G', employee_code='EMP09', site_id='site1b')

        self.select_customer(1)
        cleaning_sort.select_inbound_site(self.sort, self.floor, 'site1', self.stock, self.desk_conn)
        cleaning_sort.select_inbound_department(self.sort, self.floor, '営業', self.stock, self.desk_conn, self.rental)
        self.record('入荷', sapporo_sales['barcode'], recorded_date='2026-12-01')
        cleaning_sort.select_inbound_department(self.sort, self.floor, '製造', self.stock, self.desk_conn, self.rental)
        self.record('入荷', sapporo_make['barcode'], recorded_date='2026-12-01')
        cleaning_sort.select_inbound_site(self.sort, self.floor, 'site1b', self.stock, self.desk_conn)
        self.record('入荷', asahikawa['barcode'], recorded_date='2026-12-01')

        self.clear_customer()
        self.select_customer(1)
        self.record('入荷', company_a['barcode'], recorded_date='2026-12-01')
        self.record('入荷', company_b['barcode'], recorded_date='2026-12-01')
        self.record('入荷', company_plain_a['barcode'], recorded_date='2026-12-01')
        self.record('入荷', company_plain_b['barcode'], recorded_date='2026-12-01')

        listed = [
            (row['customer_name'], row['site_name'], row['department'], row['category'], row['count'], row['inbound_date'])
            for row in self.pending_inbound_rows()
        ]
        self.assertEqual(listed, [
            ('顧客A', '旭川店', '', '', 1, '2026-12-01'),
            ('顧客A', '旭川店', '営業', '', 1, '2026-12-01'),
            ('顧客A', '旭川店', '製造', '', 1, '2026-12-01'),
            ('顧客A', '札幌店', '', '', 1, '2026-12-01'),
            ('顧客A', '札幌店', '営業', '', 2, '2026-12-01'),
            ('顧客A', '札幌店', '製造', '', 1, '2026-12-01'),
        ])
        self.assertEqual(
            sorted((row['site_id'], row['site_name'], row['department'], row['count']) for row in self.pending_inbound_rows()),
            [
                ('site1', '札幌店', '', 1),
                ('site1', '札幌店', '営業', 2),
                ('site1', '札幌店', '製造', 1),
                ('site1b', '旭川店', '', 1),
                ('site1b', '旭川店', '営業', 1),
                ('site1b', '旭川店', '製造', 1),
            ],
        )

    def test_inbound_saves_selected_category_and_groups_legacy_blank(self):
        rental_item = self.setup_in_use(barcode='UNIT001', service_type='レンタル')
        lease_item = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02', service_type='リース')
        legacy = self.setup_in_use(barcode='UNIT003', wearer_name='着用者C', employee_code='EMP03', service_type='レンタル')

        self.select_category('レンタル')
        recorded = self.record('入荷', rental_item['barcode'], recorded_date='2026-12-02')
        self.assertTrue(recorded['stored'])
        self.assertEqual(self.stored_category('UNIT001'), 'レンタル')
        self.select_category('リース')
        self.record('入荷', lease_item['barcode'], recorded_date='2026-12-02')
        self.assertEqual(self.stored_category('UNIT002'), 'リース')
        self.select_category('すべて')
        self.record('入荷', legacy['barcode'], recorded_date='2026-12-02')
        self.assertEqual(self.stored_category('UNIT003'), '')

        with sqlite3.connect(self.sort) as conn:
            conn.execute("UPDATE records SET category='' WHERE barcode='UNIT003'")
            conn.commit()
        listed = [
            (row['category'], row['count'], row['inbound_date'])
            for row in self.pending_inbound_rows()
        ]
        self.assertEqual(listed, [
            ('', 1, '2026-12-02'),
            ('リース', 1, '2026-12-02'),
            ('レンタル', 1, '2026-12-02'),
        ])
        self.assertEqual(self.stored_category('UNIT003'), '')

        old = self.root / 'legacy_category.sqlite3'
        with sqlite3.connect(old) as conn:
            conn.executescript("""
            CREATE TABLE records(
              id INTEGER PRIMARY KEY,
              barcode TEXT NOT NULL,
              direction TEXT NOT NULL,
              recorded_at TEXT NOT NULL,
              user_id INTEGER,
              user_name TEXT NOT NULL,
              customer_id INTEGER,
              customer_name TEXT NOT NULL DEFAULT '',
              wearer_name TEXT NOT NULL DEFAULT '',
              product_name TEXT NOT NULL DEFAULT '',
              size TEXT NOT NULL DEFAULT '',
              site_name TEXT NOT NULL DEFAULT '',
              site_id TEXT NOT NULL DEFAULT '',
              department TEXT NOT NULL DEFAULT '',
              scope_level TEXT NOT NULL DEFAULT '',
              cancelled INTEGER NOT NULL DEFAULT 0,
              confirmed INTEGER NOT NULL DEFAULT 0
            );
            INSERT INTO records(barcode,direction,recorded_at,user_id,user_name,customer_id,customer_name,wearer_name,product_name,size,site_name,site_id,department,scope_level,cancelled,confirmed)
            VALUES('UNIT001','入荷','2026-12-02 10:00:00',2,'現場担当',1,'顧客A','着用者A','白衣','M','札幌店','site1','営業','customer',0,0);
            """)
        cleaning_sort.initialize(old, self.rental)
        with sqlite3.connect(old) as conn:
            columns = {row[1] for row in conn.execute('PRAGMA table_info(records)')}
            saved = conn.execute("SELECT category FROM records WHERE barcode='UNIT001'").fetchone()[0]
        self.assertIn('category', columns)
        self.assertEqual(saved, '')
        legacy_rows = cleaning_sort.unconfirmed_inbound(old, self.floor, self.rental, self.stock)['rows']
        self.assertEqual([(row['category'], row['count'], row['site_name'], row['department']) for row in legacy_rows], [('', 1, '札幌店', '営業')])

    def test_unconfirmed_inbound_keeps_customer_level_site_and_confirm_scope(self):
        self.add_second_site()
        sapporo = self.setup_in_use(barcode='UNIT001', site_id='site1', department='営業')
        asahikawa = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02', site_id='site1b', department='製造')
        no_site = self.setup_in_use(barcode='UNIT003', wearer_name='着用者C', employee_code='EMP03', site_id='', department='総務')
        self.select_customer(1)
        inbound_sapporo = self.record('入荷', sapporo['barcode'], recorded_date='2026-12-01')
        inbound_asahikawa = self.record('入荷', asahikawa['barcode'], recorded_date='2026-12-01')
        inbound_none = self.record('入荷', no_site['barcode'], recorded_date='2026-12-01')
        self.assertEqual(inbound_sapporo['scope_level'], 'customer')
        self.assertEqual(inbound_asahikawa['scope_level'], 'customer')
        self.assertEqual(inbound_none['scope_level'], 'customer')

        listed = [
            (row['site_id'], row['site_name'], row['department'], row['count'])
            for row in self.pending_inbound_rows()
        ]
        self.assertEqual(listed, [
            ('', '拠点未設定', '総務', 1),
            ('site1b', '旭川店', '製造', 1),
            ('site1', '札幌店', '営業', 1),
        ])
        self.assertEqual([row['site_name'] for row in self.pending_inbound_rows()], ['拠点未設定', '旭川店', '札幌店'])

        with sqlite3.connect(self.sort) as conn:
            saved = conn.execute(
                "SELECT barcode, site_id, site_name, department, scope_level FROM records "
                "WHERE direction='入荷' AND cancelled=0 ORDER BY barcode"
            ).fetchall()
        self.assertEqual(saved, [
            ('UNIT001', 'site1', '札幌店', '営業', 'customer'),
            ('UNIT002', 'site1b', '旭川店', '製造', 'customer'),
            ('UNIT003', '', '', '総務', 'customer'),
        ])

        matched = next(row for row in self.match()['customers'] if row['customer_id'] == 1)
        self.assertEqual(sorted(matched['inbound_barcodes']), ['UNIT001', 'UNIT002', 'UNIT003'])
        self.assertEqual(matched['inbound_count'], 3)
        self.record('出荷', sapporo['barcode'])
        self.clear_outbound_customer()
        self.record('出荷', asahikawa['barcode'])
        self.clear_outbound_customer()
        self.record('出荷', no_site['barcode'])
        confirmed = self.confirm(1, '2026-12-05')
        self.assertEqual(len(confirmed['confirmations']), 3)
        self.assertEqual(sum(row['inbound_count'] for row in confirmed['confirmations']), 3)
        self.assertEqual(sum(row['outbound_count'] for row in confirmed['confirmations']), 3)
        self.assertEqual(sorted(row['site_name'] for row in confirmed['confirmations']), ['拠点未設定', '旭川店', '札幌店'])
        self.assertEqual(self.pending_inbound_rows(), [])
        with sqlite3.connect(self.sort) as conn:
            confirmed_barcodes = [
                row[0] for row in conn.execute(
                    "SELECT barcode FROM records WHERE confirmed=1 AND cancelled=0 ORDER BY barcode"
                )
            ]
        self.assertEqual(confirmed_barcodes, ['UNIT001', 'UNIT001', 'UNIT002', 'UNIT002', 'UNIT003', 'UNIT003'])

    def test_outbound_compare_without_inbound_is_not_matched(self):
        first = self.setup_in_use(barcode='UNIT001')
        second = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02')
        self.record('入荷', second['barcode'])
        self.select_outbound_customer(1)
        empty = self.outbound_compare()
        self.assertEqual(empty['inbound_count'], 1)
        self.assertEqual(empty['outbound_count'], 0)
        self.assertFalse(empty['matched'])
        with self.assertRaises(ValueError) as missing:
            self.record('出荷', first['barcode'])
        self.assertEqual(str(missing.exception), cleaning_sort.NO_INBOUND_SCOPE)
        self.record('出荷', second['barcode'])
        only_out = self.outbound_compare()
        self.assertEqual(only_out['inbound_count'], 1)
        self.assertEqual(only_out['outbound_count'], 1)
        self.assertTrue(only_out['matched'])

    def test_outbound_popup_lists_selected_customer_unconfirmed_outbound(self):
        first = self.setup_in_use(barcode='UNIT001')
        second = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02')
        other = self.setup_in_use(barcode='UNITB01', wearer_name='着用者D', employee_code='EMP04', customer_id=2, handle=20, site_id='site2')
        self.record('入荷', other['barcode'], self.owner)
        self.record('出荷', other['barcode'])
        self.clear_outbound_customer()
        self.record('入荷', first['barcode'])
        before = self.record('出荷', first['barcode'])
        cleaning_sort.set_outbound_level(self.sort, self.floor, 'customer', self.stock)
        self.select_outbound_customer(1)
        listed = self.outbound_compare()
        self.assertEqual([row['barcode'] for row in listed['outbound_barcodes']], ['UNIT001'])
        self.assertEqual(listed['outbound_barcodes'][0]['wearer_name'], '着用者A')
        self.assertEqual(listed['outbound_barcodes'][0]['product_name'], '白衣')
        self.assertEqual(listed['outbound_barcodes'][0]['size'], 'M')
        duplicate = self.record('出荷', first['barcode'])
        self.assertTrue(duplicate['duplicate'])
        again = self.outbound_compare()
        self.assertEqual([row['barcode'] for row in again['outbound_barcodes']], ['UNIT001'])
        with self.assertRaises(ValueError) as missing_second:
            self.record('出荷', second['barcode'])
        self.assertEqual(str(missing_second.exception), cleaning_sort.NO_INBOUND_SCOPE)
        after = self.outbound_compare()
        self.assertEqual([row['barcode'] for row in after['outbound_barcodes']], ['UNIT001'])
        cleaning_sort.cancel(self.sort, self.floor, before['id'])
        cancelled = self.outbound_compare()
        self.assertEqual(cancelled['outbound_barcodes'], [])
        self.clear_outbound_customer()
        cleared = self.outbound_compare()
        self.assertIsNone(cleared['outbound_customer_id'])
        self.assertEqual(cleared['inbound_barcodes'], [])
        self.assertEqual(cleared['products'], [])
        self.assertEqual(sorted((row['barcode'], row['direction']) for row in self.history_rows()), [
            ('UNIT001', '入荷'),
            ('UNITB01', '入荷'),
            ('UNITB01', '出荷'),
        ])

    def test_clear_outbound_customer_keeps_recorded_outbound(self):
        first = self.setup_in_use(barcode='UNIT001')
        self.record('入荷', first['barcode'])
        self.select_outbound_customer(1)
        self.record('出荷', first['barcode'])
        self.clear_outbound_customer()
        self.assertIsNone(self.outbound_customer()['outbound_customer_id'])
        self.assertEqual(sorted((row['barcode'], row['direction']) for row in self.history_rows()), [
            ('UNIT001', '入荷'),
            ('UNIT001', '出荷'),
        ])
        compare = self.outbound_compare()
        self.assertEqual(compare['products'], [])
        self.assertEqual(compare['inbound_barcodes'], [])

    def save_shared_name(self, customer_id, handle_id, name):
        import product_display as shared
        shared.save_map(self.desk_conn, customer_id, {handle_id: name})
        self.desk_conn.commit()

    def save_contract_name(self, customer_id, handle_id, name):
        cfg = web_requests.default_config()
        cfg['departments'] = [dict(
            id='dep1',
            name='製造',
            contracts=[dict(
                id='k1',
                name='通常契約',
                kind='個人レンタル',
                default_qty=3,
                active=True,
                uniforms=[dict(
                    id='u1',
                    customer_product_id=handle_id,
                    display_name=name,
                    description='',
                    default_qty=3,
                    sort_order=1,
                    photo='',
                    active=True,
                )],
            )],
        )]
        self.desk_conn.execute(
            'INSERT OR REPLACE INTO web_request_customer_settings(customer_id, version, draft, publication, status) VALUES(?,?,?,?,?)',
            (customer_id, 1, json.dumps(cfg, ensure_ascii=False), None, 'draft'),
        )
        self.desk_conn.commit()

    def save_web_name(self, product_id, name):
        import web_request_product_display as web_display
        web_display.schema(self.desk_conn)
        self.desk_conn.execute(
            'INSERT OR REPLACE INTO web_request_product_display(product_id, display_name) VALUES(?,?)',
            (product_id, name),
        )
        self.desk_conn.commit()

    def stored_product_name(self, barcode, direction):
        with sqlite3.connect(self.sort) as conn:
            row = conn.execute(
                'SELECT product_name FROM records WHERE barcode=? AND direction=? AND cancelled=0 AND confirmed=0',
                (barcode, direction),
            ).fetchone()
        return row[0] if row else None

    def test_shared_display_name_shows_on_inbound_outbound_scan_and_history(self):
        item = self.setup_in_use()
        other = self.setup_in_use(barcode='UNITB01', wearer_name='着用者D', employee_code='EMP04', customer_id=2, handle=20, site_id='site2')
        self.save_shared_name(1, 10, '顧客Aの白衣')
        self.save_shared_name(2, 20, '顧客Bの白衣')
        other_inbound = self.record('入荷', other['barcode'])
        self.clear_customer()
        inbound = self.record('入荷', item['barcode'])
        outbound = self.record('出荷', item['barcode'])
        self.assertEqual(inbound['product_name'], '顧客Aの白衣')
        self.assertEqual(outbound['product_name'], '顧客Aの白衣')
        self.assertEqual(other_inbound['product_name'], '顧客Bの白衣')
        self.assertNotEqual(inbound['product_name'], '顧客Bの白衣')
        self.assertEqual(self.stored_product_name('UNIT001', '入荷'), '白衣')
        self.assertEqual(self.stored_product_name('UNIT001', '出荷'), '白衣')
        history = { (row['barcode'], row['direction']): row['product_name'] for row in self.history_rows() }
        self.assertEqual(history[('UNIT001', '入荷')], '顧客Aの白衣')
        self.assertEqual(history[('UNIT001', '出荷')], '顧客Aの白衣')
        self.assertEqual(history[('UNITB01', '入荷')], '顧客Bの白衣')
        cleaning_sort.set_outbound_level(self.sort, self.floor, 'customer', self.stock)
        self.select_outbound_customer(1)
        compare = self.outbound_compare()
        self.assertEqual(compare['products'][0]['product_name'], '顧客Aの白衣')
        self.assertEqual(compare['inbound_barcodes'][0]['product_name'], '顧客Aの白衣')
        self.assertEqual(compare['outbound_barcodes'][0]['product_name'], '顧客Aの白衣')
        self.assertNotIn('顧客Bの白衣', [row['product_name'] for row in compare['products']])

    def test_display_name_falls_back_contract_then_web_then_stock(self):
        item = self.setup_in_use()
        self.save_web_name(1, 'WEB共通白衣')
        web_row = self.record('入荷', item['barcode'])
        self.assertEqual(web_row['product_name'], 'WEB共通白衣')
        cleaning_sort.cancel(self.sort, self.floor, web_row['id'])
        self.save_contract_name(1, 10, '契約の作業白衣')
        contract_row = self.record('入荷', item['barcode'])
        self.assertEqual(contract_row['product_name'], '契約の作業白衣')
        cleaning_sort.cancel(self.sort, self.floor, contract_row['id'])
        self.save_shared_name(1, 10, '顧客Aの白衣')
        self.record('入荷', item['barcode'])
        shared_row = self.record('出荷', item['barcode'])
        self.assertEqual(shared_row['product_name'], '顧客Aの白衣')
        self.assertEqual(self.history_rows()[0]['product_name'], '顧客Aの白衣')

    def test_recorded_unconfirmed_rows_show_display_name_without_rewriting_storage(self):
        item = self.setup_in_use()
        inbound = self.record('入荷', item['barcode'])
        self.assertEqual(inbound['product_name'], '白衣')
        self.save_shared_name(1, 10, '顧客Aの白衣')
        self.assertEqual(self.stored_product_name('UNIT001', '入荷'), '白衣')
        history = self.history_rows()
        self.assertEqual(history[0]['product_name'], '顧客Aの白衣')
        self.select_outbound_customer(1)
        compare = self.outbound_compare()
        self.assertEqual(compare['inbound_barcodes'][0]['product_name'], '顧客Aの白衣')
        self.assertEqual(compare['products'][0]['product_name'], '顧客Aの白衣')
        outbound = self.record('出荷', item['barcode'])
        self.assertEqual(outbound['product_name'], '顧客Aの白衣')
        self.assertEqual(self.stored_product_name('UNIT001', '出荷'), '白衣')

    def test_display_name_does_not_change_recording_or_customer_range(self):
        first = self.setup_in_use(barcode='UNIT001')
        other = self.setup_in_use(barcode='UNITB01', wearer_name='着用者D', employee_code='EMP04', customer_id=2, handle=20, site_id='site2')
        self.save_shared_name(1, 10, '顧客Aの白衣')
        self.save_shared_name(2, 20, '顧客Bの白衣')
        self.select_customer(1)
        recorded = self.record('入荷', first['barcode'])
        self.assertTrue(recorded['stored'])
        self.assertEqual(recorded['customer_id'], 1)
        with self.assertRaises(ValueError) as caught:
            self.record('入荷', other['barcode'])
        self.assertEqual(str(caught.exception), cleaning_sort.RANGE_MISMATCH)
        self.select_outbound_customer(1)
        outbound = self.record('出荷', first['barcode'])
        self.assertTrue(outbound['stored'])
        with self.assertRaises(ValueError) as outbound_caught:
            self.record('出荷', other['barcode'])
        self.assertEqual(str(outbound_caught.exception), cleaning_sort.RANGE_MISMATCH)
        matched = self.match()
        self.assertTrue(matched['customers'][0]['matched'])
        confirmed = self.confirm(1)
        self.assertTrue(confirmed['ok'])
        self.assertEqual(self.history_rows(), [])

    def test_match_lists_unconfirmed_counts_by_product(self):
        self.add_pants()
        shirt = self.setup_in_use(barcode='UNIT001')
        pants = self.setup_in_use(barcode='UNITP01', wearer_name='着用者B', employee_code='EMP02', handle=11)
        self.record('入荷', shirt['barcode'])
        before = next(row for row in self.match()['customers'] if row['customer_id'] == 1)
        products = {row['product_name']: row for row in before['products']}
        self.assertEqual(products['白衣']['inbound_count'], 1)
        self.assertEqual(products['白衣']['outbound_count'], 0)
        self.assertFalse(products['白衣']['matched'])
        self.assertNotIn('パンツ', products)
        self.record('出荷', shirt['barcode'])
        after_shirt = next(row for row in self.match()['customers'] if row['customer_id'] == 1)
        products = {row['product_name']: row for row in after_shirt['products']}
        self.assertEqual(products['白衣']['inbound_count'], 1)
        self.assertEqual(products['白衣']['outbound_count'], 1)
        self.assertTrue(products['白衣']['matched'])
        self.assertTrue(after_shirt['matched'])
        self.record('入荷', pants['barcode'])
        with_pants = next(row for row in self.match()['customers'] if row['customer_id'] == 1)
        products = {row['product_name']: row for row in with_pants['products']}
        self.assertEqual(products['パンツ']['inbound_count'], 1)
        self.assertEqual(products['パンツ']['outbound_count'], 0)
        self.assertFalse(products['パンツ']['matched'])
        self.assertEqual(products['白衣']['outbound_count'], 1)
        self.record('出荷', pants['barcode'])
        matched_counts = next(row for row in self.match()['customers'] if row['customer_id'] == 1)
        products = {row['product_name']: row for row in matched_counts['products']}
        self.assertEqual(products['パンツ']['inbound_count'], 1)
        self.assertEqual(products['パンツ']['outbound_count'], 1)
        self.assertTrue(products['パンツ']['matched'])
        self.assertTrue(matched_counts['matched'])
        pants_out = next(row for row in self.history_rows() if row['barcode'] == 'UNITP01' and row['direction'] == '出荷')
        cleaning_sort.cancel(self.sort, self.floor, pants_out['id'])
        cancelled = next(row for row in self.match()['customers'] if row['customer_id'] == 1)
        products = {row['product_name']: row for row in cancelled['products']}
        self.assertEqual(products['パンツ']['outbound_count'], 0)
        self.assertFalse(products['パンツ']['matched'])
        self.assertEqual(products['白衣']['outbound_count'], 1)

    def test_match_shows_outbound_only_product_as_mismatch(self):
        self.add_pants()
        shirt = self.setup_in_use(barcode='UNIT001')
        pants = self.setup_in_use(barcode='UNITP01', wearer_name='着用者B', employee_code='EMP02', handle=11)
        self.record('入荷', shirt['barcode'])
        self.record('出荷', shirt['barcode'])
        with self.assertRaises(ValueError) as missing_pants:
            self.record('出荷', pants['barcode'])
        self.assertEqual(str(missing_pants.exception), cleaning_sort.NO_INBOUND_SCOPE)
        status = next(row for row in self.match()['customers'] if row['customer_id'] == 1)
        products = {row['product_name']: row for row in status['products']}
        self.assertEqual(products['白衣']['inbound_count'], 1)
        self.assertEqual(products['白衣']['outbound_count'], 1)
        self.assertTrue(products['白衣']['matched'])
        self.assertNotIn('パンツ', products)
        self.assertTrue(status['matched'])

    def test_match_products_use_company_display_name_without_rewriting_storage(self):
        self.add_pants()
        shirt = self.setup_in_use(barcode='UNIT001')
        pants = self.setup_in_use(barcode='UNITP01', wearer_name='着用者B', employee_code='EMP02', handle=11)
        self.save_shared_name(1, 10, '作業着')
        self.save_shared_name(1, 11, '作業着')
        self.record('入荷', shirt['barcode'])
        self.record('入荷', pants['barcode'])
        status = next(row for row in self.match()['customers'] if row['customer_id'] == 1)
        self.assertEqual([row['product_name'] for row in status['products']], ['作業着'])
        self.assertEqual(status['products'][0]['inbound_count'], 2)
        self.assertEqual(status['products'][0]['outbound_count'], 0)
        self.assertFalse(status['products'][0]['matched'])
        self.assertEqual(self.stored_product_name('UNIT001', '入荷'), '白衣')
        self.assertEqual(self.stored_product_name('UNITP01', '入荷'), 'パンツ')
        self.record('出荷', shirt['barcode'])
        after = next(row for row in self.match()['customers'] if row['customer_id'] == 1)
        self.assertEqual(after['products'][0]['product_name'], '作業着')
        self.assertEqual(after['products'][0]['outbound_count'], 1)
        self.assertFalse(after['products'][0]['matched'])
        self.assertEqual(self.stored_product_name('UNIT001', '出荷'), '白衣')

    def test_match_products_ignore_outbound_site_scope(self):
        self.add_second_site()
        first = self.setup_in_use(barcode='UNIT001', site_id='site1', department='営業')
        other_site = self.setup_in_use(barcode='UNITS2', wearer_name='着用者S', employee_code='EMP06', site_id='site1b', department='営業')
        self.select_customer(1)
        self.record('入荷', first['barcode'])
        self.record('入荷', other_site['barcode'])
        selected = cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock, self.rental)
        self.assertEqual(selected['matching_batch_count'], 2)
        self.assertFalse(selected['outbound_batch_selected'])
        scoped = self.outbound_compare()
        self.assertEqual(scoped['inbound_count'], 0)
        status = next(row for row in self.match()['customers'] if row['customer_id'] == 1)
        self.assertEqual(status['inbound_count'], 2)
        self.assertEqual(status['products'][0]['inbound_count'], 2)
        self.assertEqual(status['products'][0]['outbound_count'], 0)

    def test_same_display_name_groups_outbound_products_into_one_row(self):
        self.add_pants()
        shirt = self.setup_in_use(barcode='UNIT001')
        pants = self.setup_in_use(barcode='UNITP01', wearer_name='着用者B', employee_code='EMP02', handle=11)
        self.save_shared_name(1, 10, '作業着')
        self.save_shared_name(1, 11, '作業着')
        self.record('入荷', shirt['barcode'])
        self.record('入荷', pants['barcode'])
        self.select_outbound_customer(1)
        compare = self.outbound_compare()
        self.assertEqual([row['product_name'] for row in compare['products']], ['作業着'])
        self.assertEqual(compare['products'][0]['inbound_count'], 2)
        self.assertEqual(compare['inbound_count'], 2)
        self.assertFalse(compare['matched'])
        self.record('出荷', shirt['barcode'])
        self.record('出荷', pants['barcode'])
        matched = self.outbound_compare()
        self.assertEqual([row['product_name'] for row in matched['products']], ['作業着'])
        self.assertTrue(matched['products'][0]['matched'])
        self.assertTrue(matched['matched'])
        confirmed = self.confirm(1)
        self.assertTrue(confirmed['ok'])

    def add_second_site(self):
        payload = json.loads(self.desk_conn.execute('SELECT payload FROM web_request_org_settings WHERE id=1').fetchone()['payload'])
        payload['nodes'].append({'id': 'site1b', 'kind': 'site', 'name': '旭川店', 'customer_id': 1, 'parent_id': 'co1'})
        self.desk_conn.execute('UPDATE web_request_org_settings SET payload=? WHERE id=1', (json.dumps(payload, ensure_ascii=False),))
        self.desk_conn.commit()
        self.data['sites'].append(dict(id='site1b', customer_id=1, name='旭川店'))

    def test_undecided_inbound_barcode_sets_site_range(self):
        self.add_second_site()
        first = self.setup_in_use(barcode='UNIT001', site_id='site1', department='営業')
        same_site = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02', site_id='site1', department='製造')
        other_site = self.setup_in_use(barcode='UNIT003', wearer_name='着用者C', employee_code='EMP03', site_id='site1b')
        other = self.setup_in_use(barcode='UNITB01', wearer_name='着用者D', employee_code='EMP04', customer_id=2, handle=20, site_id='site2')
        self.select_category('レンタル')
        recorded = self.record('入荷', first['barcode'])
        self.assertTrue(recorded['stored'])
        self.assertEqual(recorded['scope_level'], 'site')
        self.assertEqual(recorded['inbound_site_name'], '札幌店')
        state = self.inbound_customer()
        self.assertEqual(state['inbound_scope_level'], 'site')
        self.assertEqual(state['inbound_customer_id'], 1)
        self.assertEqual(state['inbound_customer_name'], '顧客A')
        self.assertEqual(state['inbound_site_id'], 'site1')
        self.assertEqual(state['inbound_site_name'], '札幌店')
        self.assertEqual(state['inbound_department'], '')
        self.assertEqual(self.record('入荷', same_site['barcode'])['scope_level'], 'site')
        for item in (other_site, other):
            with self.assertRaises(ValueError) as err:
                self.record('入荷', item['barcode'])
            self.assertEqual(str(err.exception), cleaning_sort.RANGE_MISMATCH)
        outbound = self.record('出荷', first['barcode'])
        self.assertEqual(outbound['outbound_site_id'], 'site1')
        cleared = self.clear_customer()
        self.assertIsNone(cleared['inbound_customer_id'])
        self.assertEqual(cleared['inbound_site_id'], '')
        self.assertEqual(cleared['inbound_category'], '')
        self.assertEqual(self.inbound_customer()['inbound_category'], '')

    def test_subcontractor_does_not_auto_select_unselectable_customer(self):
        factory = dict(id=3, name='工場担当', role='floor', manage=0, must_change=0, factory_auth_code='FA')
        first = self.setup_in_use(barcode='UNIT001')
        other = self.setup_in_use(barcode='UNITB01', wearer_name='着用者D', employee_code='EMP04', customer_id=2, handle=20, site_id='site2')
        with sqlite3.connect(self.stock) as stock:
            stock.execute('UPDATE customers SET active=0 WHERE id=2')
            stock.commit()
        self.assertEqual([row['id'] for row in cleaning_sort.list_customers(self.stock, factory)['customers']], [1])
        with self.assertRaises(ValueError):
            self.select_customer(2, factory)
        self.record('入荷', other['barcode'], factory)
        self.assertIsNone(self.inbound_customer(factory)['inbound_customer_id'])
        self.assertEqual(self.inbound_customer(factory)['inbound_site_id'], '')
        recorded = self.record('入荷', first['barcode'], factory)
        self.assertEqual(recorded['inbound_customer_id'], 1)
        self.assertEqual(recorded['inbound_site_id'], 'site1')
        with self.assertRaises(ValueError) as err:
            self.record('入荷', other['barcode'], factory)
        self.assertEqual(str(err.exception), cleaning_sort.RANGE_MISMATCH)

    def test_subcontractor_does_not_auto_select_unselectable_site(self):
        factory = dict(id=3, name='工場担当', role='floor', manage=0, must_change=0, factory_auth_code='FA')
        item = self.setup_in_use(barcode='UNIT001')
        with sqlite3.connect(self.rental) as conn:
            conn.execute("UPDATE wearers SET site_id='site2' WHERE id=?", (item['wearer'],))
            conn.commit()
        self.assertEqual([row['id'] for row in cleaning_sort.list_sites(self.desk_conn, factory, 1)['sites']], ['site1'])
        recorded = self.record('入荷', item['barcode'], factory)
        self.assertEqual(recorded['scope_level'], 'customer')
        self.assertEqual(recorded['inbound_customer_id'], 1)
        self.assertEqual(recorded['inbound_site_id'], '')
        with self.assertRaises(ValueError):
            cleaning_sort.select_inbound_site(self.sort, factory, 'site2', self.stock, self.desk_conn)

    def test_undecided_inbound_without_site_sets_customer(self):
        self.save(dict(entity='unit', customer_id=1, barcode='WAIT001', customer_product_id=10, size='M', status='待機'))
        recorded = self.record('入荷', 'WAIT001')
        self.assertEqual(recorded['scope_level'], 'customer')
        self.assertEqual(self.inbound_customer()['inbound_customer_id'], 1)
        self.clear_customer()
        no_site = self.setup_in_use(barcode='UNIT001', site_id='')
        with_site = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02')
        other = self.setup_in_use(barcode='UNITB01', wearer_name='着用者D', employee_code='EMP04', customer_id=2, handle=20, site_id='site2')
        recorded = self.record('入荷', no_site['barcode'])
        self.assertEqual(recorded['scope_level'], 'customer')
        self.assertEqual(recorded['inbound_scope_level'], 'customer')
        self.assertEqual(recorded['inbound_customer_id'], 1)
        self.assertEqual(recorded['inbound_site_id'], '')
        self.assertEqual(self.record('入荷', with_site['barcode'])['scope_level'], 'customer')
        with self.assertRaises(ValueError) as err:
            self.record('入荷', other['barcode'])
        self.assertEqual(str(err.exception), cleaning_sort.RANGE_MISMATCH)
        outbound = self.record('出荷', no_site['barcode'])
        self.assertEqual(outbound['outbound_scope_level'], 'customer')
        self.assertEqual(outbound['outbound_site_id'], '')

    def test_customer_level_records_same_customer_across_sites(self):
        self.add_second_site()
        first = self.setup_in_use(barcode='UNIT001', site_id='site1', department='営業')
        other_site = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02', site_id='site1b', department='製造')
        other_customer = self.setup_in_use(barcode='UNITB01', wearer_name='着用者D', employee_code='EMP04', customer_id=2, handle=20, site_id='site2')
        self.select_customer(1)
        self.record('入荷', first['barcode'])
        recorded = self.record('入荷', other_site['barcode'])
        self.assertTrue(recorded['stored'])
        with self.assertRaises(ValueError) as err:
            self.record('入荷', other_customer['barcode'])
        self.assertEqual(str(err.exception), cleaning_sort.RANGE_MISMATCH)
        self.assertEqual(sorted(row['barcode'] for row in self.history_rows()), ['UNIT001', 'UNIT002'])

    def test_site_level_from_list_and_barcode(self):
        self.add_second_site()
        first = self.setup_in_use(barcode='UNIT001', site_id='site1', department='営業')
        same_site = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02', site_id='site1', department='製造')
        other_site = self.setup_in_use(barcode='UNIT003', wearer_name='着用者C', employee_code='EMP03', site_id='site1b', department='営業')
        listed = cleaning_sort.list_sites(self.desk_conn, self.floor, 1)
        self.assertEqual(sorted(row['id'] for row in listed['sites']), ['site1', 'site1b'])
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock)
        customer_only = self.record('入荷', first['barcode'])
        self.assertTrue(customer_only['stored'])
        self.assertEqual(customer_only['scope_level'], 'customer')
        self.assertEqual(self.inbound_customer()['inbound_site_id'], '')
        cleaning_sort.cancel(self.sort, self.floor, customer_only['id'])
        cleaning_sort.clear_inbound_customer(self.sort, self.floor)
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock)
        cleaning_sort.select_inbound_site(self.sort, self.floor, 'site1', self.stock, self.desk_conn)
        recorded = self.record('入荷', first['barcode'])
        self.assertTrue(recorded['stored'])
        same = self.record('入荷', same_site['barcode'])
        self.assertTrue(same['stored'])
        with self.assertRaises(ValueError) as err:
            self.record('入荷', other_site['barcode'])
        self.assertEqual(str(err.exception), cleaning_sort.RANGE_MISMATCH)
        cleaning_sort.clear_inbound_customer(self.sort, self.floor)
        from_barcode = self.record('入荷', other_site['barcode'])
        self.assertTrue(from_barcode['stored'])
        state = self.inbound_customer()
        self.assertEqual(state['inbound_customer_id'], 1)
        self.assertEqual(state['inbound_site_id'], 'site1b')
        self.assertEqual(state['inbound_department'], '')

    def test_department_level_matches_site_and_department(self):
        self.add_second_site()
        sales = self.setup_in_use(barcode='UNIT001', site_id='site1', department='営業')
        factory = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02', site_id='site1', department='製造')
        other_site_sales = self.setup_in_use(barcode='UNIT003', wearer_name='着用者C', employee_code='EMP03', site_id='site1b', department='営業')
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock)
        cleaning_sort.select_inbound_site(self.sort, self.floor, 'site1', self.stock, self.desk_conn)
        departments = cleaning_sort.list_departments(self.desk_conn, self.rental, self.floor, 1, 'site1')
        names = [row['name'] for row in departments['departments']]
        self.assertIn('営業', names)
        self.assertIn('製造', names)
        cleaning_sort.select_inbound_department(self.sort, self.floor, '営業', self.stock, self.desk_conn, self.rental)
        recorded = self.record('入荷', sales['barcode'])
        self.assertTrue(recorded['stored'])
        with self.assertRaises(ValueError) as factory_err:
            self.record('入荷', factory['barcode'])
        self.assertEqual(str(factory_err.exception), cleaning_sort.RANGE_MISMATCH)
        with self.assertRaises(ValueError) as site_err:
            self.record('入荷', other_site_sales['barcode'])
        self.assertEqual(str(site_err.exception), cleaning_sort.RANGE_MISMATCH)
        cleaning_sort.clear_inbound_customer(self.sort, self.floor)
        from_barcode = self.record('入荷', factory['barcode'])
        self.assertTrue(from_barcode['stored'])
        self.assertEqual(from_barcode['scope_level'], 'site')
        self.assertEqual(self.inbound_customer()['inbound_site_id'], 'site1')
        self.assertEqual(self.inbound_customer()['inbound_department'], '')

    def test_barcode_does_not_narrow_beyond_selected_level(self):
        first = self.setup_in_use(barcode='UNIT001', site_id='site1', department='営業')
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock)
        recorded = self.record('入荷', first['barcode'])
        self.assertEqual(recorded['inbound_customer_id'], 1)
        self.assertEqual(recorded['scope_level'], 'customer')
        self.assertEqual(recorded['inbound_site_id'], '')
        self.assertEqual(recorded['inbound_department'], '')
        cleaning_sort.clear_inbound_customer(self.sort, self.floor)
        filled = self.record('入荷', first['barcode'])
        self.assertTrue(filled['duplicate'])
        self.assertEqual(self.inbound_customer()['inbound_site_id'], '')
        cleaning_sort.cancel(self.sort, self.floor, recorded['id'])
        filled = self.record('入荷', first['barcode'])
        self.assertEqual(filled['scope_level'], 'site')
        self.assertEqual(filled['inbound_site_id'], 'site1')
        self.assertEqual(filled['inbound_department'], '')

    def test_rejected_barcodes_do_not_set_scope(self):
        first = self.setup_in_use(barcode='UNIT001')
        blocked = self.setup_in_use(barcode='UNIT009', wearer_name='着用者E', employee_code='EMP05')
        rental.save(self.rental, self.data, self.owner, dict(entity='loan', action='mark_unreturned', id=blocked['loan'], version=1))
        with self.assertRaises(ValueError):
            self.record('入荷', 'NO-SUCH')
        with self.assertRaises(ValueError) as unreturned:
            self.record('入荷', blocked['barcode'])
        self.assertEqual(str(unreturned.exception), cleaning_sort.PULL_OR_DISCARD)
        self.assertIsNone(self.inbound_customer()['inbound_customer_id'])
        recorded = self.record('入荷', first['barcode'])
        self.assertEqual(recorded['inbound_customer_id'], 1)
        duplicate = self.record('入荷', first['barcode'])
        self.assertTrue(duplicate['duplicate'])
        cleaning_sort.clear_inbound_customer(self.sort, self.floor)
        again = self.record('入荷', first['barcode'])
        self.assertTrue(again['duplicate'])
        self.assertIsNone(self.inbound_customer()['inbound_customer_id'])

    def test_inbound_and_outbound_scopes_are_separate(self):
        first = self.setup_in_use(barcode='UNIT001')
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock)
        cleaning_sort.set_outbound_level(self.sort, self.floor, 'site', self.stock)
        self.record('入荷', first['barcode'])
        self.assertEqual(self.inbound_customer()['inbound_scope_level'], 'customer')
        self.assertEqual(self.inbound_customer()['inbound_customer_id'], 1)
        self.assertEqual(self.outbound_customer()['outbound_scope_level'], 'site')
        self.assertIsNone(self.outbound_customer()['outbound_customer_id'])
        self.record('出荷', first['barcode'])
        self.assertEqual(self.outbound_customer()['outbound_customer_id'], 1)
        self.assertTrue(self.outbound_customer()['outbound_batch_selected'])
        self.assertEqual(self.inbound_customer()['inbound_scope_level'], 'customer')
        self.assertEqual(self.inbound_customer()['inbound_site_id'], '')

    def test_scope_level_can_switch_without_clearing(self):
        self.add_second_site()
        first = self.setup_in_use(barcode='UNIT001', site_id='site1', department='営業')
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock)
        cleaning_sort.select_inbound_site(self.sort, self.floor, 'site1', self.stock, self.desk_conn)
        cleaning_sort.select_inbound_department(self.sort, self.floor, '営業', self.stock, self.desk_conn, self.rental)
        recorded = self.record('入荷', first['barcode'])
        self.assertTrue(recorded['stored'])
        self.assertEqual(recorded['scope_level'], 'department')
        before = self.history_rows()
        switched = cleaning_sort.clear_inbound_department(self.sort, self.floor, self.stock)
        self.assertEqual(switched['inbound_scope_level'], 'site')
        self.assertEqual(switched['inbound_customer_id'], 1)
        self.assertEqual(switched['inbound_site_id'], 'site1')
        self.assertEqual(switched['inbound_department'], '')
        self.assertEqual(self.history_rows(), before)
        customer_level = cleaning_sort.clear_inbound_site(self.sort, self.floor, self.stock)
        self.assertEqual(customer_level['inbound_scope_level'], 'customer')
        self.assertEqual(customer_level['inbound_customer_id'], 1)
        self.assertEqual(customer_level['inbound_site_id'], '')
        self.assertEqual(customer_level['inbound_department'], '')
        cleaning_sort.select_inbound_site(self.sort, self.floor, 'site1', self.stock, self.desk_conn)
        cleaning_sort.select_inbound_department(self.sort, self.floor, '営業', self.stock, self.desk_conn, self.rental)
        site_cleared = cleaning_sort.clear_inbound_site(self.sort, self.floor, self.stock)
        self.assertEqual(site_cleared['inbound_scope_level'], 'customer')
        self.assertEqual(site_cleared['inbound_customer_id'], 1)
        self.assertEqual(site_cleared['inbound_site_id'], '')
        self.assertEqual(site_cleared['inbound_department'], '')
        cleared = cleaning_sort.clear_inbound_customer(self.sort, self.floor)
        self.assertEqual(cleared['inbound_scope_level'], '')
        self.assertIsNone(cleared['inbound_customer_id'])
        self.assertEqual(cleared['inbound_site_id'], '')
        self.assertEqual(cleared['inbound_department'], '')

        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock)
        cleaning_sort.set_outbound_level(self.sort, self.floor, 'department', self.stock)
        cleaning_sort.select_outbound_site(self.sort, self.floor, 'site1', self.stock, self.desk_conn)
        cleaning_sort.select_outbound_department(self.sort, self.floor, '営業', self.stock, self.desk_conn, self.rental)
        outbound_switched = cleaning_sort.set_outbound_level(self.sort, self.floor, 'customer', self.stock)
        self.assertEqual(outbound_switched['outbound_scope_level'], 'customer')
        self.assertEqual(outbound_switched['outbound_customer_id'], 1)
        self.assertEqual(outbound_switched['outbound_site_id'], '')
        self.assertEqual(outbound_switched['outbound_department'], '')
        self.assertEqual(self.inbound_customer()['inbound_scope_level'], '')
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock)
        self.assertEqual(self.outbound_customer()['outbound_scope_level'], 'customer')
        self.assertEqual(self.outbound_customer()['outbound_customer_id'], 1)

    def test_group_inbound_still_checks_site_when_decided(self):
        self.add_second_site()
        first = self.setup_in_use(barcode='UNIT001', site_id='site1', department='営業')
        other_site = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02', site_id='site1b', department='営業')
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock)
        cleaning_sort.select_inbound_site(self.sort, self.floor, 'site1', self.stock, self.desk_conn)
        self.start_group()
        recorded = self.record('入荷', first['barcode'])
        self.assertTrue(recorded['stored'])
        with self.assertRaises(ValueError) as err:
            self.record('入荷', other_site['barcode'])
        self.assertEqual(str(err.exception), cleaning_sort.RANGE_MISMATCH)

    def test_outbound_compare_filters_to_selected_site(self):
        self.add_second_site()
        first = self.setup_in_use(barcode='UNIT001', site_id='site1')
        other_site = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02', site_id='site1b')
        self.select_customer(1)
        self.record('入荷', first['barcode'])
        self.record('入荷', other_site['barcode'])
        selected = cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock, self.rental)
        self.assertEqual(selected['matching_batch_count'], 2)
        self.assertFalse(selected['outbound_batch_selected'])
        before = self.outbound_compare()
        self.assertEqual(before['inbound_barcodes'], [])
        outbound = self.record('出荷', first['barcode'])
        self.assertEqual(outbound['outbound_site_id'], 'site1')
        compare = self.outbound_compare()
        self.assertEqual([row['barcode'] for row in compare['inbound_barcodes']], ['UNIT001'])
        self.assertEqual(compare['remaining_inbound_barcodes'], [])
        with self.assertRaises(ValueError) as err:
            self.record('出荷', other_site['barcode'])
        self.assertEqual(str(err.exception), cleaning_sort.BATCH_MISMATCH)

    def blank_record_scope(self, barcode):
        with sqlite3.connect(self.sort) as conn:
            conn.execute(
                "UPDATE records SET site_id='', site_name='', department='' WHERE barcode=? AND cancelled=0 AND confirmed=0",
                (barcode,),
            )
            conn.commit()

    def test_outbound_compare_fills_blank_site_and_department_from_barcode(self):
        self.add_second_site()
        first = self.setup_in_use(barcode='UNIT001', site_id='site1', department='営業')
        other_site = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02', site_id='site1b', department='営業')
        other_dept = self.setup_in_use(barcode='UNIT003', wearer_name='着用者C', employee_code='EMP03', site_id='site1', department='製造')
        self.select_customer(1)
        self.record('入荷', first['barcode'])
        self.record('入荷', other_site['barcode'])
        self.record('入荷', other_dept['barcode'])
        self.blank_record_scope('UNIT001')
        self.blank_record_scope('UNIT002')
        self.blank_record_scope('UNIT003')
        selected = cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock, self.rental)
        self.assertTrue(selected['outbound_batch_selected'])
        customer_compare = self.outbound_compare()
        self.assertEqual(sorted(row['barcode'] for row in customer_compare['inbound_barcodes']), ['UNIT001', 'UNIT002', 'UNIT003'])
        outbound = self.record('出荷', first['barcode'])
        self.assertTrue(outbound['outbound_batch_selected'])
        after_customer = self.outbound_compare()
        self.assertEqual(sorted(row['barcode'] for row in after_customer['inbound_barcodes']), ['UNIT001', 'UNIT002', 'UNIT003'])
        cleaning_sort.cancel(self.sort, self.floor, outbound['id'])
        cleaning_sort.clear_outbound_customer(self.sort, self.floor)
        with sqlite3.connect(self.sort) as conn:
            conn.execute(
                "UPDATE records SET scope_level='site', site_id='site1', site_name='札幌店', department='営業' WHERE barcode='UNIT001' AND direction='入荷' AND cancelled=0",
            )
            conn.commit()
        site_out = self.record('出荷', first['barcode'])
        self.assertEqual(site_out['outbound_site_id'], 'site1')
        site_compare = self.outbound_compare()
        self.assertEqual([row['barcode'] for row in site_compare['inbound_barcodes']], ['UNIT001'])
        self.assertEqual(site_compare['inbound_count'], 1)

    def test_outbound_compare_keeps_stored_site_and_department(self):
        self.add_second_site()
        first = self.setup_in_use(barcode='UNIT001', site_id='site1', department='営業')
        self.select_customer(1)
        cleaning_sort.select_inbound_site(self.sort, self.floor, 'site1', self.stock, self.desk_conn)
        self.record('入荷', first['barcode'])
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock, self.rental)
        stored = self.outbound_compare()
        self.assertEqual([row['barcode'] for row in stored['inbound_barcodes']], ['UNIT001'])
        outbound = self.record('出荷', first['barcode'])
        self.assertEqual(outbound['outbound_department'], '営業')
        with sqlite3.connect(self.rental) as conn:
            conn.execute("UPDATE wearers SET site_id='site1b', department='製造' WHERE id=?", (first['wearer'],))
            conn.commit()
        after = self.outbound_compare()
        self.assertEqual([row['barcode'] for row in after['inbound_barcodes']], ['UNIT001'])
        cleaning_sort.cancel(self.sort, self.floor, outbound['id'])
        cleaning_sort.clear_outbound_customer(self.sort, self.floor)
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock)
        moved = self.outbound_compare()
        self.assertEqual([row['barcode'] for row in moved['inbound_barcodes']], ['UNIT001'])

    def test_blank_scope_lookup_does_not_need_stock_path(self):
        first = self.setup_in_use(barcode='UNIT001', site_id='site1', department='営業')
        site_id, department = cleaning_sort._barcode_site_department(self.rental, first['barcode'])
        self.assertEqual(site_id, 'site1')
        self.assertEqual(department, '営業')
        found = cleaning_sort.lookup_barcode(self.rental, None, None, first['barcode'])
        self.assertEqual(found['site_id'], 'site1')
        self.assertEqual(found['department'], '営業')

    def rental_unit(self, unit_id):
        with sqlite3.connect(self.rental) as conn:
            conn.row_factory = sqlite3.Row
            return dict(conn.execute('SELECT * FROM units WHERE id=?', (unit_id,)).fetchone())

    def rental_loan(self, loan_id):
        with sqlite3.connect(self.rental) as conn:
            conn.row_factory = sqlite3.Row
            return dict(conn.execute('SELECT * FROM loans WHERE id=?', (loan_id,)).fetchone())

    def mark_unreturned(self, item):
        rental.save(self.rental, self.data, self.owner, dict(entity='loan', action='mark_unreturned', id=item['loan'], version=1))

    def assert_returned_today(self, item, relabel=0):
        unit = self.rental_unit(item['unit'])
        loan = self.rental_loan(item['loan'])
        self.assertEqual(loan['returned_date'], cleaning_sort._today())
        self.assertEqual(unit['unreturned'], 0)
        self.assertNotEqual(unit['status'], '廃棄')
        self.assertEqual(int(unit['relabel_needed'] or 0), relabel)
        found = cleaning_sort.lookup_barcode(self.rental, self.stock, self.desk_conn, item['barcode'])
        self.assertNotIn(cleaning_sort.UNRETURNED, found['reasons'])
        self.assertIn(cleaning_sort.RETURNED, found['reasons'])

    def test_unreturned_inbound_and_outbound_are_returned_without_recording(self):
        inbound_item = self.setup_in_use(barcode='UNIT010', wearer_name='着用者F', employee_code='EMP10')
        outbound_item = self.setup_in_use(barcode='UNIT011', wearer_name='着用者G', employee_code='EMP11')
        self.mark_unreturned(inbound_item)
        self.mark_unreturned(outbound_item)
        inbound_status = self.rental_unit(inbound_item['unit'])['status']
        outbound_status = self.rental_unit(outbound_item['unit'])['status']
        before_history = cleaning_sort.history(self.sort)
        before_inbound_scope = self.inbound_customer()
        before_outbound_scope = self.outbound_customer()
        before_group = self.group_state()
        before_flag_in = cleaning_sort.factory_flag_of(self.sort, inbound_item['barcode'])
        before_flag_out = cleaning_sort.factory_flag_of(self.sort, outbound_item['barcode'])

        with self.assertRaises(ValueError) as inbound_err:
            self.record('入荷', inbound_item['barcode'])
        self.assertEqual(str(inbound_err.exception), cleaning_sort.PULL_OR_DISCARD)
        self.assertNotIn(cleaning_sort.UNRETURNED, str(inbound_err.exception))
        self.assert_returned_today(inbound_item)
        self.assertEqual(self.rental_unit(inbound_item['unit'])['status'], inbound_status)

        with self.assertRaises(ValueError) as outbound_err:
            self.record('出荷', outbound_item['barcode'])
        self.assertEqual(str(outbound_err.exception), cleaning_sort.PULL_OR_DISCARD)
        self.assertNotIn(cleaning_sort.UNRETURNED, str(outbound_err.exception))
        self.assert_returned_today(outbound_item)
        self.assertEqual(self.rental_unit(outbound_item['unit'])['status'], outbound_status)

        after_history = cleaning_sort.history(self.sort)
        self.assertEqual(after_history['rows'], [])
        self.assertEqual(after_history['unconfirmed_inbound'], before_history['unconfirmed_inbound'])
        self.assertEqual(after_history['unconfirmed_outbound'], before_history['unconfirmed_outbound'])
        self.assertEqual(self.inbound_customer(), before_inbound_scope)
        self.assertEqual(self.outbound_customer(), before_outbound_scope)
        self.assertEqual(self.group_state(), before_group)
        self.assertEqual(cleaning_sort.factory_flag_of(self.sort, inbound_item['barcode']), before_flag_in)
        self.assertEqual(cleaning_sort.factory_flag_of(self.sort, outbound_item['barcode']), before_flag_out)

        returned_date = self.rental_loan(inbound_item['loan'])['returned_date']
        with self.assertRaises(ValueError) as again:
            self.record('入荷', inbound_item['barcode'])
        self.assertEqual(str(again.exception), cleaning_sort.RETURNED)
        self.assertEqual(self.rental_loan(inbound_item['loan'])['returned_date'], returned_date)
        self.assertEqual(self.history_rows(), [])

    def test_returned_and_relabel_barcodes_keep_current_rejection(self):
        returned = self.setup_in_use(barcode='UNIT012', wearer_name='着用者H', employee_code='EMP12')
        loan = rental.get(self.rental, self.data, dict(entity='loans', id=returned['loan']))['rows'][0]
        rental.save(self.rental, self.data, self.owner, dict(entity='loan', action='return', id=returned['loan'], version=loan['version'], returned_date='2026-11-11'))
        before_returned = cleaning_sort.rental_snapshot(self.rental)
        for direction in ('入荷', '出荷'):
            with self.assertRaises(ValueError) as err:
                self.record(direction, returned['barcode'])
            self.assertEqual(str(err.exception), cleaning_sort.RETURNED)
        self.assertEqual(self.rental_loan(returned['loan'])['returned_date'], '2026-11-11')
        self.assertEqual(cleaning_sort.rental_snapshot(self.rental)['units'], before_returned['units'])

        relabel = self.setup_in_use(barcode='UNIT013', wearer_name='着用者I', employee_code='EMP13')
        with sqlite3.connect(self.rental) as conn:
            conn.execute('UPDATE units SET relabel_needed=1 WHERE id=?', (relabel['unit'],))
            conn.commit()
        before_relabel = self.rental_unit(relabel['unit'])
        before_relabel_loan = self.rental_loan(relabel['loan'])
        for direction in ('入荷', '出荷'):
            with self.assertRaises(ValueError) as err:
                self.record(direction, relabel['barcode'])
            self.assertEqual(str(err.exception), cleaning_sort.RELABEL)
        after_relabel = self.rental_unit(relabel['unit'])
        after_relabel_loan = self.rental_loan(relabel['loan'])
        self.assertEqual(after_relabel['unreturned'], before_relabel['unreturned'])
        self.assertEqual(after_relabel['relabel_needed'], 1)
        self.assertIsNone(after_relabel_loan['returned_date'])
        self.assertEqual(after_relabel_loan['returned_date'], before_relabel_loan['returned_date'])
        self.assertEqual(self.history_rows(), [])

    def test_unreturned_relabel_is_returned_and_keeps_relabel(self):
        item = self.setup_in_use(barcode='UNIT014', wearer_name='着用者J', employee_code='EMP14')
        self.mark_unreturned(item)
        with sqlite3.connect(self.rental) as conn:
            conn.execute('UPDATE units SET relabel_needed=1 WHERE id=?', (item['unit'],))
            conn.commit()
        with self.assertRaises(ValueError) as err:
            self.record('入荷', item['barcode'])
        self.assertEqual(str(err.exception), cleaning_sort.PULL_OR_DISCARD)
        self.assert_returned_today(item, relabel=1)
        with self.assertRaises(ValueError) as again:
            self.record('出荷', item['barcode'])
        message = str(again.exception)
        self.assertIn(cleaning_sort.RETURNED, message)
        self.assertIn(cleaning_sort.RELABEL, message)
        self.assertEqual(self.rental_unit(item['unit'])['relabel_needed'], 1)
        self.assertEqual(self.history_rows(), [])

    def test_unreturned_assign_loan_gets_return_date(self):
        item = self.setup_in_use(barcode='UNIT015', wearer_name='着用者K', employee_code='EMP15', service_type='CL')
        self.mark_unreturned(item)
        with self.assertRaises(ValueError) as err:
            self.record('出荷', item['barcode'])
        self.assertEqual(str(err.exception), cleaning_sort.PULL_OR_DISCARD)
        self.assert_returned_today(item)
        self.assertEqual(self.rental_loan(item['loan'])['relation_type'], '着用登録')

    def test_unreturned_scan_returns_even_without_scope_or_in_group(self):
        first = self.setup_in_use(barcode='UNIT001')
        blocked = self.setup_in_use(barcode='UNIT016', wearer_name='着用者L', employee_code='EMP16')
        other = self.setup_in_use(barcode='UNITB01', wearer_name='着用者D', employee_code='EMP04', customer_id=2, handle=20, site_id='site2')
        self.mark_unreturned(blocked)
        cleaning_sort.clear_inbound_customer(self.sort, self.floor)
        with sqlite3.connect(self.sort) as conn:
            conn.execute("UPDATE inbound_customer SET level='' WHERE user_id=?", (self.floor['id'],))
            conn.execute("UPDATE outbound_customer SET level='' WHERE user_id=?", (self.floor['id'],))
            conn.commit()
        with self.assertRaises(ValueError) as no_scope:
            self.record('入荷', blocked['barcode'])
        self.assertEqual(str(no_scope.exception), cleaning_sort.PULL_OR_DISCARD)
        self.assert_returned_today(blocked)
        self.assertEqual(self.inbound_customer()['inbound_scope_level'], '')
        self.assertIsNone(self.inbound_customer()['inbound_customer_id'])

        outside = self.setup_in_use(barcode='UNIT017', wearer_name='着用者M', employee_code='EMP17')
        self.mark_unreturned(outside)
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 2, self.stock)
        with self.assertRaises(ValueError) as ranged:
            self.record('入荷', outside['barcode'])
        self.assertEqual(str(ranged.exception), cleaning_sort.PULL_OR_DISCARD)
        self.assert_returned_today(outside)
        self.assertEqual(self.inbound_customer()['inbound_customer_id'], 2)

        grouped = self.setup_in_use(barcode='UNIT018', wearer_name='着用者N', employee_code='EMP18')
        self.mark_unreturned(grouped)
        cleaning_sort.clear_inbound_customer(self.sort, self.floor)
        self.start_group()
        with self.assertRaises(ValueError) as group_err:
            self.record('入荷', grouped['barcode'])
        self.assertEqual(str(group_err.exception), cleaning_sort.PULL_OR_DISCARD)
        self.assert_returned_today(grouped)
        self.assertIsNone(self.group_state()['group_customer_id'])
        recorded = self.record('入荷', other['barcode'])
        self.assertTrue(recorded['stored'])
        self.assertEqual(recorded['inbound_customer_id'], 2)
        with self.assertRaises(ValueError) as mismatch:
            self.record('入荷', first['barcode'])
        self.assertEqual(str(mismatch.exception), cleaning_sort.RANGE_MISMATCH)
        self.assertEqual([row['barcode'] for row in self.history_rows()], ['UNITB01'])

        outbound_blocked = self.setup_in_use(barcode='UNIT019', wearer_name='着用者O', employee_code='EMP19')
        self.mark_unreturned(outbound_blocked)
        cleaning_sort.set_outbound_level(self.sort, self.floor, 'customer', self.stock)
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 2, self.stock)
        with self.assertRaises(ValueError) as outbound_range:
            self.record('出荷', outbound_blocked['barcode'])
        self.assertEqual(str(outbound_range.exception), cleaning_sort.PULL_OR_DISCARD)
        self.assert_returned_today(outbound_blocked)
        self.assertEqual(self.outbound_customer()['outbound_customer_id'], 2)

    def test_failed_unreturned_return_does_not_look_returned(self):
        item = self.setup_in_use(barcode='UNIT020', wearer_name='着用者P', employee_code='EMP20')
        self.mark_unreturned(item)
        with patch.object(cleaning_sort, '_complete_unreturned_return', side_effect=RuntimeError('locked')):
            with self.assertRaises(ValueError) as err:
                self.record('入荷', item['barcode'])
        self.assertEqual(str(err.exception), cleaning_sort.RETURN_FAILED)
        self.assertNotEqual(str(err.exception), cleaning_sort.PULL_OR_DISCARD)
        unit = self.rental_unit(item['unit'])
        loan = self.rental_loan(item['loan'])
        self.assertEqual(unit['unreturned'], 1)
        self.assertIsNone(loan['returned_date'])
        self.assertEqual(self.history_rows(), [])

    def test_factory_flag_lookup_does_not_return_unreturned_barcode(self):
        item = self.setup_in_use(barcode='UNIT021', wearer_name='着用者Q', employee_code='EMP21')
        self.mark_unreturned(item)
        found = cleaning_sort.factory_flag_lookup(self.sort, self.rental, self.stock, self.desk_conn, self.floor, item['barcode'])
        self.assertEqual(found['barcode'], item['barcode'])
        unit = self.rental_unit(item['unit'])
        loan = self.rental_loan(item['loan'])
        self.assertEqual(unit['unreturned'], 1)
        self.assertIsNone(loan['returned_date'])
        cleaning_sort.factory_flag_set(self.sort, self.rental, self.stock, self.desk_conn, self.floor, item['barcode'], '修理中')
        unit = self.rental_unit(item['unit'])
        loan = self.rental_loan(item['loan'])
        self.assertEqual(unit['unreturned'], 1)
        self.assertIsNone(loan['returned_date'])

    def test_unchanged_record_date_keeps_recorded_timestamp(self):
        inbound_item = self.setup_in_use(barcode='UNIT030', wearer_name='着用者R', employee_code='EMP30')
        outbound_item = self.setup_in_use(barcode='UNIT031', wearer_name='着用者S', employee_code='EMP31')
        with patch.object(cleaning_sort, '_now', return_value='2026-12-28 15:04:05'):
            omitted = self.record('入荷', inbound_item['barcode'])
            self.record('入荷', outbound_item['barcode'])
            same_day = self.record('出荷', outbound_item['barcode'], recorded_date='2026-12-28')
        self.assertEqual(omitted['recorded_at'], '2026-12-28 15:04:05')
        self.assertEqual(same_day['recorded_at'], '2026-12-28 15:04:05')
        history = {(row['barcode'], row['direction']): row['recorded_at'] for row in self.history_rows()}
        self.assertEqual(history[('UNIT030', '入荷')], '2026-12-28 15:04:05')
        self.assertEqual(history[('UNIT031', '出荷')], '2026-12-28 15:04:05')

    def test_changed_inbound_date_keeps_recorded_time(self):
        first = self.setup_in_use(barcode='UNIT032', wearer_name='着用者T', employee_code='EMP32')
        second = self.setup_in_use(barcode='UNIT033', wearer_name='着用者U', employee_code='EMP33')
        with patch.object(cleaning_sort, '_now', return_value='2026-12-28 15:04:05'):
            inbound = self.record('入荷', first['barcode'], recorded_date='2026-12-20')
            later = self.record('入荷', second['barcode'], recorded_date='2026-12-20')
        self.assertEqual(inbound['recorded_at'], '2026-12-20 15:04:05')
        self.assertEqual(later['recorded_at'], '2026-12-20 15:04:05')
        history = {row['barcode']: row['recorded_at'] for row in self.history_rows()}
        self.assertEqual(history['UNIT032'], '2026-12-20 15:04:05')
        self.assertEqual(history['UNIT033'], '2026-12-20 15:04:05')

    def test_changed_outbound_date_keeps_recorded_time(self):
        first = self.setup_in_use(barcode='UNIT034', wearer_name='着用者V', employee_code='EMP34')
        second = self.setup_in_use(barcode='UNIT035', wearer_name='着用者W', employee_code='EMP35')
        with patch.object(cleaning_sort, '_now', return_value='2026-12-28 16:07:08'):
            self.record('入荷', first['barcode'])
            self.record('入荷', second['barcode'])
            outbound = self.record('出荷', first['barcode'], recorded_date='2026-12-21')
            later = self.record('出荷', second['barcode'], recorded_date='2026-12-21')
        self.assertEqual(outbound['recorded_at'], '2026-12-21 16:07:08')
        self.assertEqual(later['recorded_at'], '2026-12-21 16:07:08')
        history = {(row['barcode'], row['direction']): row['recorded_at'] for row in self.history_rows()}
        self.assertEqual(history[('UNIT034', '出荷')], '2026-12-21 16:07:08')
        self.assertEqual(history[('UNIT035', '出荷')], '2026-12-21 16:07:08')

    def test_inbound_and_outbound_dates_are_independent(self):
        item = self.setup_in_use(barcode='UNIT036', wearer_name='着用者X', employee_code='EMP36')
        with patch.object(cleaning_sort, '_now', return_value='2026-12-28 15:04:05'):
            inbound = self.record('入荷', item['barcode'], recorded_date='2026-12-20')
            outbound = self.record('出荷', item['barcode'], recorded_date='2026-12-21')
        self.assertEqual(inbound['recorded_at'], '2026-12-20 15:04:05')
        self.assertEqual(outbound['recorded_at'], '2026-12-21 15:04:05')
        history = {(row['barcode'], row['direction']): row['recorded_at'] for row in self.history_rows()}
        self.assertEqual(history[('UNIT036', '入荷')], '2026-12-20 15:04:05')
        self.assertEqual(history[('UNIT036', '出荷')], '2026-12-21 15:04:05')

    def test_invalid_record_date_does_not_store(self):
        item = self.setup_in_use(barcode='UNIT037', wearer_name='着用者Y', employee_code='EMP37')
        for bad in ('', 'abc', '2026-13-01', '2026-02-30', '2026/12/20', '2026-12-2'):
            with self.assertRaises(ValueError) as err:
                self.record('入荷', item['barcode'], recorded_date=bad)
            self.assertEqual(str(err.exception), cleaning_sort.INVALID_DATE)
            with self.assertRaises(ValueError) as outbound_err:
                self.record('出荷', item['barcode'], recorded_date=bad)
            self.assertEqual(str(outbound_err.exception), cleaning_sort.INVALID_DATE)
        self.assertEqual(self.history_rows(), [])

    def test_unreturned_return_date_stays_today_when_record_date_changes(self):
        inbound_item = self.setup_in_use(barcode='UNIT038', wearer_name='着用者Z', employee_code='EMP38')
        outbound_item = self.setup_in_use(barcode='UNIT039', wearer_name='着用者AA', employee_code='EMP39')
        self.mark_unreturned(inbound_item)
        self.mark_unreturned(outbound_item)
        with patch.object(cleaning_sort, '_now', return_value='2026-12-28 15:04:05'), patch.object(cleaning_sort, '_today', return_value='2026-12-28'):
            with self.assertRaises(ValueError) as inbound_err:
                self.record('入荷', inbound_item['barcode'], recorded_date='2026-12-20')
            self.assertEqual(str(inbound_err.exception), cleaning_sort.PULL_OR_DISCARD)
            with self.assertRaises(ValueError) as outbound_err:
                self.record('出荷', outbound_item['barcode'], recorded_date='2026-12-21')
            self.assertEqual(str(outbound_err.exception), cleaning_sort.PULL_OR_DISCARD)
        self.assertEqual(self.rental_loan(inbound_item['loan'])['returned_date'], '2026-12-28')
        self.assertEqual(self.rental_loan(outbound_item['loan'])['returned_date'], '2026-12-28')
        self.assertEqual(self.history_rows(), [])

    def test_changed_record_date_does_not_change_confirm_delivery_date(self):
        first = self.setup_in_use(barcode='UNIT040', wearer_name='着用者AB', employee_code='EMP40')
        second = self.setup_in_use(barcode='UNIT041', wearer_name='着用者AC', employee_code='EMP41')
        with patch.object(cleaning_sort, '_now', return_value='2026-12-28 15:04:05'), patch.object(cleaning_sort, '_today', return_value='2026-12-28'):
            self.record('入荷', first['barcode'], recorded_date='2026-12-20')
            self.record('入荷', second['barcode'], recorded_date='2026-12-20')
            self.record('出荷', first['barcode'], recorded_date='2026-12-21')
            self.record('出荷', second['barcode'], recorded_date='2026-12-21')
            result = self.confirm(1)
        self.assertEqual(result['confirmation']['delivery_date'], '2026-12-28')
        self.assertEqual(cleaning_sort.confirmations(self.sort)[0]['delivery_date'], '2026-12-28')

    def stored_scope_level(self, barcode, direction='入荷'):
        with sqlite3.connect(self.sort) as conn:
            row = conn.execute(
                'SELECT scope_level FROM records WHERE barcode=? AND direction=? AND cancelled=0 AND confirmed=0',
                (barcode, direction),
            ).fetchone()
        return row[0] if row else None

    def test_inbound_saves_selected_scope_level_on_new_record(self):
        first = self.setup_in_use(barcode='UNIT001', site_id='site1', department='営業')
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock)
        recorded = self.record('入荷', first['barcode'])
        self.assertTrue(recorded['stored'])
        self.assertEqual(recorded['scope_level'], 'customer')
        self.assertEqual(self.stored_scope_level('UNIT001'), 'customer')
        cleaning_sort.cancel(self.sort, self.floor, recorded['id'])
        cleaning_sort.select_inbound_site(self.sort, self.floor, 'site1', self.stock, self.desk_conn)
        site_row = self.record('入荷', first['barcode'])
        self.assertEqual(site_row['scope_level'], 'site')
        self.assertEqual(self.stored_scope_level('UNIT001'), 'site')
        cleaning_sort.cancel(self.sort, self.floor, site_row['id'])
        cleaning_sort.select_inbound_department(self.sort, self.floor, '営業', self.stock, self.desk_conn, self.rental)
        department_row = self.record('入荷', first['barcode'])
        self.assertEqual(department_row['scope_level'], 'department')
        self.assertEqual(self.stored_scope_level('UNIT001'), 'department')

    def test_legacy_inbound_scope_is_not_guessed(self):
        first = self.setup_in_use(barcode='UNIT001')
        recorded = self.record('入荷', first['barcode'])
        with sqlite3.connect(self.sort) as conn:
            conn.execute("UPDATE records SET scope_level='' WHERE id=?", (recorded['id'],))
            conn.commit()
        cleaning_sort.initialize(self.sort)
        self.assertEqual(self.stored_scope_level('UNIT001'), '')
        shipped = self.record('出荷', first['barcode'])
        self.assertTrue(shipped['stored'])
        self.assertEqual(sorted(row['direction'] for row in self.history_rows()), ['入荷', '出荷'])

    def test_outbound_uses_unconfirmed_inbound_scope(self):
        self.add_second_site()
        first = self.setup_in_use(barcode='UNIT001', site_id='site1', department='営業')
        same_site = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02', site_id='site1', department='製造')
        other_site = self.setup_in_use(barcode='UNITS2', wearer_name='着用者S', employee_code='EMP06', site_id='site1b', department='営業')
        other_customer = self.setup_in_use(barcode='UNITB01', wearer_name='着用者D', employee_code='EMP04', customer_id=2, handle=20, site_id='site2')
        cleaning_sort.set_outbound_level(self.sort, self.floor, 'department', self.stock)
        self.select_customer(1)
        cleaning_sort.select_inbound_site(self.sort, self.floor, 'site1', self.stock, self.desk_conn)
        inbound = self.record('入荷', first['barcode'])
        self.assertEqual(inbound['scope_level'], 'site')
        outbound = self.record('出荷', first['barcode'])
        self.assertTrue(outbound['stored'])
        self.assertEqual(outbound['outbound_customer_id'], 1)
        self.assertEqual(outbound['outbound_site_id'], 'site1')
        self.assertEqual(outbound['outbound_department'], '営業')
        with self.assertRaises(ValueError) as dept_err:
            self.record('出荷', same_site['barcode'])
        self.assertEqual(str(dept_err.exception), cleaning_sort.NO_INBOUND_SCOPE)
        with self.assertRaises(ValueError) as site_err:
            self.record('出荷', other_site['barcode'])
        self.assertEqual(str(site_err.exception), cleaning_sort.NO_INBOUND_SCOPE)
        with self.assertRaises(ValueError) as customer_err:
            self.record('出荷', other_customer['barcode'])
        self.assertEqual(str(customer_err.exception), cleaning_sort.RANGE_MISMATCH)
        compare = self.outbound_compare()
        self.assertEqual([row['barcode'] for row in compare['inbound_barcodes']], ['UNIT001'])
        self.assertEqual([row['barcode'] for row in compare['outbound_barcodes']], ['UNIT001'])
        self.assertEqual(compare['remaining_inbound_barcodes'], [])

    def test_outbound_without_inbound_scope_is_rejected_until_range_is_decided(self):
        first = self.setup_in_use(barcode='UNIT001')
        second = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02')
        with self.assertRaises(ValueError) as missing:
            self.record('出荷', first['barcode'])
        self.assertEqual(str(missing.exception), cleaning_sort.NO_INBOUND_SCOPE)
        inbound = self.record('入荷', first['barcode'])
        with sqlite3.connect(self.sort) as conn:
            conn.execute("UPDATE records SET scope_level='' WHERE id=?", (inbound['id'],))
            conn.commit()
        decided = self.record('出荷', first['barcode'])
        self.assertTrue(decided['stored'])
        with self.assertRaises(ValueError) as missing_second:
            self.record('出荷', second['barcode'])
        self.assertEqual(str(missing_second.exception), cleaning_sort.NO_INBOUND_SCOPE)
        self.assertEqual(self.outbound_customer()['outbound_customer_id'], 1)

    def test_clear_outbound_range_uses_next_inbound_scope(self):
        first = self.setup_in_use(barcode='UNIT001', site_id='site1', department='営業')
        other = self.setup_in_use(barcode='UNITB01', wearer_name='着用者D', employee_code='EMP04', customer_id=2, handle=20, site_id='site2', department='営業')
        self.record('入荷', first['barcode'])
        self.record('出荷', first['barcode'])
        self.assertEqual(self.outbound_customer()['outbound_customer_id'], 1)
        cleared = self.clear_outbound_customer()
        self.assertIsNone(cleared['outbound_customer_id'])
        self.assertEqual(cleared['outbound_scope_level'], '')
        self.record('入荷', other['barcode'], self.owner)
        recorded = self.record('出荷', other['barcode'])
        self.assertTrue(recorded['stored'])
        self.assertEqual(recorded['outbound_customer_id'], 2)
        self.assertEqual(recorded['outbound_department'], '営業')

    def test_department_inbound_scope_limits_outbound_compare(self):
        sales = self.setup_in_use(barcode='UNIT001', site_id='site1', department='営業')
        factory = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02', site_id='site1', department='製造')
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock)
        cleaning_sort.select_inbound_site(self.sort, self.floor, 'site1', self.stock, self.desk_conn)
        cleaning_sort.select_inbound_department(self.sort, self.floor, '営業', self.stock, self.desk_conn, self.rental)
        self.record('入荷', sales['barcode'])
        cleaning_sort.clear_inbound_customer(self.sort, self.floor)
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock)
        cleaning_sort.select_inbound_site(self.sort, self.floor, 'site1', self.stock, self.desk_conn)
        cleaning_sort.select_inbound_department(self.sort, self.floor, '製造', self.stock, self.desk_conn, self.rental)
        self.record('入荷', factory['barcode'])
        outbound = self.record('出荷', sales['barcode'])
        self.assertEqual(outbound['outbound_scope_level'], 'department')
        self.assertEqual(outbound['outbound_department'], '営業')
        compare = self.outbound_compare()
        self.assertEqual([row['barcode'] for row in compare['inbound_barcodes']], ['UNIT001'])
        self.assertEqual(compare['remaining_inbound_barcodes'], [])
        with self.assertRaises(ValueError) as err:
            self.record('出荷', factory['barcode'])
        self.assertEqual(str(err.exception), cleaning_sort.BATCH_MISMATCH)
        after = self.outbound_compare()
        self.assertEqual(after['remaining_inbound_barcodes'], [])

    def test_selected_outbound_customer_does_not_lock_customer_scope(self):
        self.add_second_site()
        first = self.setup_in_use(barcode='UNIT001', site_id='site1', department='営業')
        other_site = self.setup_in_use(barcode='UNITS2', wearer_name='着用者S', employee_code='EMP06', site_id='site1b', department='営業')
        self.select_customer(1)
        cleaning_sort.select_inbound_site(self.sort, self.floor, 'site1', self.stock, self.desk_conn)
        inbound = self.record('入荷', first['barcode'])
        self.assertEqual(inbound['scope_level'], 'site')
        self.clear_customer()
        self.select_customer(1)
        cleaning_sort.select_inbound_site(self.sort, self.floor, 'site1b', self.stock, self.desk_conn)
        self.record('入荷', other_site['barcode'])
        selected = cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock, self.rental)
        self.assertEqual(selected['outbound_customer_id'], 1)
        self.assertEqual(selected['matching_batch_count'], 2)
        before = self.outbound_compare()
        self.assertEqual(before['remaining_inbound_barcodes'], [])
        outbound = self.record('出荷', first['barcode'])
        self.assertEqual(outbound['outbound_site_id'], 'site1')
        after = self.outbound_compare()
        self.assertEqual([row['barcode'] for row in after['inbound_barcodes']], ['UNIT001'])
        self.assertEqual(after['remaining_inbound_barcodes'], [])
        with self.assertRaises(ValueError) as err:
            self.record('出荷', other_site['barcode'])
        self.assertEqual(str(err.exception), cleaning_sort.BATCH_MISMATCH)

    def test_customer_level_inbound_allows_same_customer_outbound(self):
        self.add_second_site()
        first = self.setup_in_use(barcode='UNIT001', site_id='site1', department='営業')
        other_site = self.setup_in_use(barcode='UNITS2', wearer_name='着用者S', employee_code='EMP06', site_id='site1b', department='営業')
        other_customer = self.setup_in_use(barcode='UNITB01', wearer_name='着用者D', employee_code='EMP04', customer_id=2, handle=20, site_id='site2')
        self.select_customer(1)
        inbound = self.record('入荷', first['barcode'])
        self.assertEqual(inbound['scope_level'], 'customer')
        self.record('入荷', other_site['barcode'])
        outbound = self.record('出荷', first['barcode'])
        self.assertEqual(outbound['outbound_site_id'], 'site1')
        with self.assertRaises(ValueError) as batch_err:
            self.record('出荷', other_site['barcode'])
        self.assertEqual(str(batch_err.exception), cleaning_sort.BATCH_MISMATCH)
        self.clear_outbound_customer()
        same_customer = self.record('出荷', other_site['barcode'])
        self.assertTrue(same_customer['stored'])
        with self.assertRaises(ValueError) as err:
            self.record('出荷', other_customer['barcode'])
        self.assertEqual(str(err.exception), cleaning_sort.RANGE_MISMATCH)
        compare = self.outbound_compare()
        self.assertEqual([row['barcode'] for row in compare['inbound_barcodes']], ['UNITS2'])
        self.assertEqual(compare['remaining_inbound_barcodes'], [])

    def test_outbound_remaining_inbound_hides_shipped_and_restores_on_cancel(self):
        first = self.setup_in_use(barcode='UNIT001')
        second = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02')
        self.record('入荷', first['barcode'])
        self.record('入荷', second['barcode'])
        self.select_outbound_customer(1)
        before = self.outbound_compare()
        self.assertEqual(before['remaining_inbound_count'], 2)
        shipped = self.record('出荷', first['barcode'])
        hidden = self.outbound_compare()
        self.assertEqual(hidden['remaining_inbound_count'], 1)
        self.assertEqual([row['barcode'] for row in hidden['remaining_inbound_barcodes']], ['UNIT002'])
        cleaning_sort.cancel(self.sort, self.floor, shipped['id'])
        restored = self.outbound_compare()
        self.assertEqual(restored['remaining_inbound_count'], 2)
        self.assertEqual(sorted(row['barcode'] for row in restored['remaining_inbound_barcodes']), ['UNIT001', 'UNIT002'])

    def test_history_includes_wearer_code_and_inbound_date(self):
        item = self.setup_in_use(barcode='UNIT040', wearer_name='着用者Z', employee_code='EMP40', department='営業')
        inbound = self.record('入荷', item['barcode'], recorded_date='2026-12-18')
        outbound = self.record('出荷', item['barcode'], recorded_date='2026-12-19')
        self.assertEqual(inbound['employee_code'], 'EMP40')
        self.assertEqual(inbound['department'], '営業')
        self.assertEqual(outbound['employee_code'], 'EMP40')
        self.assertEqual(outbound['department'], '営業')
        self.assertEqual(outbound['inbound_date'], '2026-12-18')
        history = {(row['barcode'], row['direction']): row for row in self.history_rows()}
        self.assertEqual(history[('UNIT040', '入荷')]['employee_code'], 'EMP40')
        self.assertEqual(history[('UNIT040', '入荷')]['department'], '営業')
        self.assertEqual(history[('UNIT040', '入荷')]['customer_name'], '顧客A')
        self.assertEqual(history[('UNIT040', '入荷')]['site_name'], '札幌店')
        self.assertEqual(history[('UNIT040', '出荷')]['inbound_date'], '2026-12-18')
        self.assertEqual(history[('UNIT040', '出荷')]['recorded_at'][:10], '2026-12-19')

        bare = self.setup_in_use(barcode='UNIT041', wearer_name='着用者Y', employee_code='', department='')
        inbound_bare = self.record('入荷', bare['barcode'])
        self.assertEqual(inbound_bare['employee_code'], '')
        self.assertEqual(inbound_bare['department'], '')

    def test_unconfirmed_outbound_history_matches_count(self):
        first = self.setup_in_use(barcode='UNIT001')
        other = self.setup_in_use(barcode='UNITB01', wearer_name='着用者D', employee_code='EMP04', customer_id=2, handle=20, site_id='site2')
        cancelled_item = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02')
        confirmed_item = self.setup_in_use(barcode='UNIT004', wearer_name='着用者E', employee_code='EMP05')
        self.record('入荷', confirmed_item['barcode'], recorded_date='2026-12-18')
        confirmed = self.record('出荷', confirmed_item['barcode'], recorded_date='2026-12-19')
        self.confirm(customer_id=1, delivery_date='2026-12-24')
        self.clear_outbound_customer()
        self.clear_customer()
        self.record('入荷', first['barcode'], recorded_date='2026-12-20')
        older = self.record('出荷', first['barcode'], recorded_date='2026-12-21')
        self.clear_outbound_customer()
        self.clear_customer()
        self.record('入荷', other['barcode'], recorded_date='2026-12-22')
        newer = self.record('出荷', other['barcode'], recorded_date='2026-12-23')
        self.clear_outbound_customer()
        self.clear_customer()
        self.record('入荷', cancelled_item['barcode'], recorded_date='2026-12-20')
        cancelled = self.record('出荷', cancelled_item['barcode'], recorded_date='2026-12-21')
        cleaning_sort.cancel(self.sort, self.floor, cancelled['id'])
        history = cleaning_sort.history(self.sort, self.rental, self.stock, self.desk_conn)
        outbound_rows = [row for row in history['rows'] if row['direction'] == '出荷']
        inbound_rows = [row for row in history['rows'] if row['direction'] == '入荷']
        self.assertEqual(history['unconfirmed_outbound'], 2)
        self.assertEqual(len(outbound_rows), history['unconfirmed_outbound'])
        self.assertEqual(sorted(row['barcode'] for row in outbound_rows), ['UNIT001', 'UNITB01'])
        self.assertEqual(sorted(row['customer_name'] for row in outbound_rows), ['顧客A', '顧客B'])
        self.assertNotIn(cancelled['id'], [row['id'] for row in history['rows']])
        self.assertNotIn(confirmed['id'], [row['id'] for row in history['rows']])
        self.assertTrue(inbound_rows)
        self.assertEqual({row['id'] for row in outbound_rows}, {older['id'], newer['id']})
        cleaning_sort.cancel(self.sort, self.floor, newer['id'])
        after = cleaning_sort.history(self.sort, self.rental, self.stock, self.desk_conn)
        after_outbound = [row for row in after['rows'] if row['direction'] == '出荷']
        self.assertEqual(after['unconfirmed_outbound'], 1)
        self.assertEqual([row['barcode'] for row in after_outbound], ['UNIT001'])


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
            desk.execute(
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
            desk.commit()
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
            INSERT INTO customer_products VALUES(10, 1, 1, '', 1);
            INSERT INTO customer_products VALUES(20, 2, 1, '', 1);
            """)
        rental_management.initialize(self.rental)
        cleaning_sort.initialize(self.sort)
        owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        cleaning_sort.set_outbound_level(self.sort, owner, 'customer', self.stock)
        data = dict(
            customers=[dict(id=1, name='顧客A'), dict(id=2, name='顧客B')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[
                dict(id=10, customer_id=1, product_id=1, embroidery=''),
                dict(id=20, customer_id=2, product_id=1, embroidery=''),
            ],
            sites=[
                dict(id='site1', customer_id=1, name='札幌店'),
                dict(id='site2', customer_id=2, name='函館店'),
            ],
            presets=[],
        )
        contract = rental.save(self.rental, data, owner, dict(entity='contract', customer_id=1, name='通常契約', kind='個人レンタル', start_date='2026-01-01', active=True, service_type='レンタル', lines=[dict(customer_product_id=10, quantity=2)]))['id']
        wearer = rental.save(self.rental, data, owner, dict(entity='wearer', customer_id=1, employee_code='EMP01', name='着用者A', status='在籍', contract_id=contract, site_id='site1'))['id']
        unit = rental.save(self.rental, data, owner, dict(entity='unit', customer_id=1, barcode='UNIT001', customer_product_id=10, size='M', status='待機'))['id']
        rental.save(self.rental, data, owner, dict(entity='loan', action='issue', unit_id=unit, wearer_id=wearer, contract_id=contract, issued_date='2026-11-01'))
        unit2 = rental.save(self.rental, data, owner, dict(entity='unit', customer_id=1, barcode='UNIT002', customer_product_id=10, size='M', status='待機'))['id']
        wearer2 = rental.save(self.rental, data, owner, dict(entity='wearer', customer_id=1, employee_code='EMP02', name='着用者B', status='在籍', contract_id=contract, site_id='site1'))['id']
        rental.save(self.rental, data, owner, dict(entity='loan', action='issue', unit_id=unit2, wearer_id=wearer2, contract_id=contract, issued_date='2026-11-01'))
        lease = rental.save(self.rental, data, owner, dict(entity='contract', customer_id=1, name='リース契約', kind='リース', start_date='2026-01-01', active=True, service_type='リース', lines=[dict(customer_product_id=10, quantity=2)]))['id']
        wearer3 = rental.save(self.rental, data, owner, dict(entity='wearer', customer_id=1, employee_code='EMP03', name='着用者C', status='在籍', contract_id=lease, site_id='site1'))['id']
        unit3 = rental.save(self.rental, data, owner, dict(entity='unit', customer_id=1, barcode='UNIT003', customer_product_id=10, size='M', status='待機'))['id']
        rental.save(self.rental, data, owner, dict(entity='loan', action='issue', unit_id=unit3, wearer_id=wearer3, contract_id=lease, issued_date='2026-11-01'))
        other = rental.save(self.rental, data, owner, dict(entity='contract', customer_id=2, name='顧客B契約', kind='個人レンタル', start_date='2026-01-01', active=True, service_type='レンタル', lines=[dict(customer_product_id=20, quantity=2)]))['id']
        wearer_b = rental.save(self.rental, data, owner, dict(entity='wearer', customer_id=2, employee_code='EMP04', name='着用者D', status='在籍', contract_id=other, site_id='site2'))['id']
        unit_b = rental.save(self.rental, data, owner, dict(entity='unit', customer_id=2, barcode='UNITB01', customer_product_id=20, size='M', status='待機'))['id']
        rental.save(self.rental, data, owner, dict(entity='loan', action='issue', unit_id=unit_b, wearer_id=wearer_b, contract_id=other, issued_date='2026-11-01'))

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
        self.assertEqual(self.request('/cleaning-sort/outbound')[0], 401)
        self.assertIn('ログイン', self.request('/cleaning-sort/outbound')[1].decode('utf-8'))
        self.assertEqual(self.request('/cleaning-sort', extra={'X-Test-Role': 'floor', 'X-Test-Must-Change': '1'})[0], 403)
        self.assertEqual(self.request('/cleaning-sort/outbound', extra={'X-Test-Role': 'floor', 'X-Test-Must-Change': '1'})[0], 403)
        for role in ('floor', 'floor2', 'floor3', 'warehouse', 'sales', 'owner'):
            code, body = self.request('/cleaning-sort', role)
            self.assertEqual(code, 200, role)
            page = body.decode('utf-8')
            self.assertIn('クリーニング仕分け', page)
            self.assertIn('業務を切り替える', page)
            self.assertNotIn('<h1>入荷</h1>', page)
            self.assertIn('id="cs-barcode"', page)
            self.assertIn('<span class="cs-sr-only">バーコード</span>', page)
            self.assertNotIn('グループ入荷', page)
            self.assertIn('入荷日', page)
            self.assertIn('id="cs-record-date"', page)
            self.assertNotIn('data-scope-level', page)
            self.assertIn('顧客を選ぶ', page)
            self.assertIn('入荷: —', page)
            self.assertNotIn('同じ顧客の未確定分を突き合わせて確定する', page)
            self.assertNotIn('確定したまとまり', page)
            self.assertNotIn('name="cs-direction"', page)
            code, body = self.request('/cleaning-sort/outbound', role)
            self.assertEqual(code, 200, role)
            outbound = body.decode('utf-8')
            self.assertIn('クリーニング仕分け', outbound)
            self.assertIn('業務を切り替える', outbound)
            self.assertNotIn('<h1>出荷</h1>', outbound)
            self.assertIn('id="cs-barcode"', outbound)
            self.assertIn('<span class="cs-sr-only">バーコード</span>', outbound)
            self.assertNotIn('グループ入荷', outbound)
            self.assertIn('出荷日', outbound)
            self.assertIn('id="cs-record-date"', outbound)
            self.assertNotIn('顧客まで', outbound)
            self.assertIn('顧客を選ぶ', outbound)
            self.assertIn('出荷処理', outbound)
            self.assertIn('解除', outbound)
            self.assertIn('未出荷', outbound)
            self.assertNotIn('出荷済み', outbound)
            self.assertIn('id="cs-outbound-product-rows"', outbound)
            self.assertNotIn('同じ顧客の未確定分を突き合わせて確定する', outbound)
            self.assertIn('確定したまとまり', outbound)
            self.assertNotIn('name="cs-direction"', outbound)

    def test_inbound_outbound_redirects_to_cleaning_sort(self):
        conn = HTTPConnection('127.0.0.1', self.http.server_address[1], timeout=5)
        conn.request('GET', '/inbound-outbound')
        response = conn.getresponse()
        self.assertEqual(response.status, 302)
        self.assertEqual(response.getheader('Location'), '/cleaning-sort')
        conn.close()

    def test_record_history_cancel_match_and_confirm_over_http(self):
        code, body = self.request('/api/cleaning-sort/record', 'floor', {'direction': '入荷', 'barcode': 'UNIT001'})
        self.assertEqual(code, 200, body)
        inbound = json.loads(body)
        self.assertTrue(inbound['recorded_at'])
        self.assertEqual(inbound['customer_name'], '顧客A')
        self.assertEqual(inbound['wearer_name'], '着用者A')
        self.assertEqual(inbound['product_name'], '白衣')
        self.assertEqual(inbound['size'], 'M')
        self.assertEqual(inbound['unconfirmed_inbound'], 1)
        code, body = self.request('/api/cleaning-sort/record', 'warehouse', {'direction': '入荷', 'barcode': 'UNIT001'})
        self.assertEqual(code, 200, body)
        duplicate = json.loads(body)
        self.assertTrue(duplicate['duplicate'])
        self.assertEqual(duplicate['unconfirmed_inbound'], 1)
        code, body = self.request('/api/cleaning-sort/record', 'warehouse', {'direction': '入荷', 'barcode': 'UNIT002'})
        self.assertEqual(code, 200, body)
        code, body = self.request('/api/cleaning-sort/record', 'floor2', {'direction': '出荷', 'barcode': 'UNIT001'})
        self.assertEqual(code, 200, body)
        outbound = json.loads(body)
        match = json.loads(self.request('/api/cleaning-sort/match', 'floor')[1])
        self.assertFalse(match['customers'][0]['matched'])
        self.assertEqual(match['customers'][0]['products'][0]['product_name'], '白衣')
        self.assertEqual(match['customers'][0]['products'][0]['inbound_count'], 2)
        self.assertEqual(match['customers'][0]['products'][0]['outbound_count'], 1)
        blocked = self.request('/api/cleaning-sort/confirm', 'floor', {'customer_id': 1})
        self.assertEqual(blocked[0], 400)
        self.assertIn(cleaning_sort.MISMATCH, json.loads(blocked[1])['error'])
        code, body = self.request('/api/cleaning-sort/history', 'floor2')
        self.assertEqual(code, 200)
        rows = json.loads(body)['rows']
        self.assertEqual(len(rows), 3)
        code, body = self.request('/api/cleaning-sort/cancel', 'floor3', {'id': inbound['id']})
        self.assertEqual(code, 200, body)
        rows = json.loads(self.request('/api/cleaning-sort/history', 'floor')[1])['rows']
        self.assertEqual(len(rows), 2)
        self.assertNotIn(inbound['id'], [row['id'] for row in rows])
        self.assertIn(outbound['id'], [row['id'] for row in rows])
        code, body = self.request('/api/cleaning-sort/record', 'floor', {'direction': '入荷', 'barcode': 'UNIT001'})
        self.assertEqual(code, 200, body)
        code, body = self.request('/api/cleaning-sort/record', 'floor3', {'direction': '出荷', 'barcode': 'UNIT002'})
        self.assertEqual(code, 200, body)
        match = json.loads(self.request('/api/cleaning-sort/match', 'floor')[1])
        self.assertTrue(match['customers'][0]['matched'])
        code, body = self.request('/api/cleaning-sort/confirm', 'owner', {'customer_id': 1})
        self.assertEqual(code, 200, body)
        confirmed = json.loads(body)
        self.assertTrue(confirmed['confirmation']['delivery_date'])
        saved = json.loads(self.request('/api/cleaning-sort/confirmations', 'floor')[1])['rows']
        self.assertEqual(saved[0]['delivery_date'], confirmed['confirmation']['delivery_date'])
        history = json.loads(self.request('/api/cleaning-sort/history', 'floor')[1])
        self.assertEqual(history['rows'], [])
        missing = self.request('/api/cleaning-sort/record', 'floor', {'direction': '入荷', 'barcode': 'NONE'})
        self.assertEqual(missing[0], 400)
        self.assertIn(cleaning_sort.NOT_FOUND, json.loads(missing[1])['error'])
        confirmed_cancel = self.request('/api/cleaning-sort/cancel', 'floor', {'id': outbound['id']})
        self.assertEqual(confirmed_cancel[0], 400)
        self.assertIn(cleaning_sort.CONFIRMED_CANCEL, json.loads(confirmed_cancel[1])['error'])

    def test_inbound_category_over_http_is_enforced_on_server(self):
        chosen = json.loads(self.request('/api/cleaning-sort/inbound-customer', 'floor', {'action': 'select_category', 'category': 'レンタル'})[1])
        self.assertEqual(chosen['inbound_category'], 'レンタル')
        state = json.loads(self.request('/api/cleaning-sort/inbound-customer', 'floor')[1])
        self.assertEqual(state['inbound_category'], 'レンタル')
        code, body = self.request('/api/cleaning-sort/record', 'floor', {'direction': '入荷', 'barcode': 'UNIT001'})
        self.assertEqual(code, 200, body)
        self.assertEqual(json.loads(body)['inbound_customer_id'], 1)
        other_category = self.request('/api/cleaning-sort/record', 'floor', {'direction': '入荷', 'barcode': 'UNIT003'})
        self.assertEqual(other_category[0], 400)
        self.assertIn(cleaning_sort.CATEGORY_MISMATCH, json.loads(other_category[1])['error'])
        cleared = json.loads(self.request('/api/cleaning-sort/inbound-customer', 'floor', {'action': 'clear'})[1])
        self.assertIsNone(cleared['inbound_customer_id'])
        self.assertEqual(cleared['inbound_category'], '')
        mixed = self.request('/api/cleaning-sort/record', 'floor', {'direction': '入荷', 'barcode': 'UNIT003'})
        self.assertEqual(mixed[0], 200, mixed[1])
        rows = json.loads(self.request('/api/cleaning-sort/history', 'floor')[1])['rows']
        self.assertEqual(sorted(row['barcode'] for row in rows), ['UNIT001', 'UNIT003'])

    def test_inbound_customer_over_http_is_enforced_on_server(self):
        listed = json.loads(self.request('/api/cleaning-sort/customers', 'floor')[1])
        self.assertEqual([row['name'] for row in listed['customers']], ['顧客A', '顧客B'])
        selected = json.loads(self.request('/api/cleaning-sort/inbound-customer', 'floor', {'action': 'select', 'customer_id': 1})[1])
        self.assertEqual(selected['inbound_customer_id'], 1)
        other = self.request('/api/cleaning-sort/record', 'floor', {'direction': '入荷', 'barcode': 'UNITB01'})
        self.assertEqual(other[0], 400)
        self.assertIn(cleaning_sort.RANGE_MISMATCH, json.loads(other[1])['error'])
        same = self.request('/api/cleaning-sort/record', 'floor', {'direction': '入荷', 'barcode': 'UNIT001'})
        self.assertEqual(same[0], 200, same[1])
        lease = self.request('/api/cleaning-sort/record', 'floor', {'direction': '入荷', 'barcode': 'UNIT003'})
        self.assertEqual(lease[0], 200, lease[1])
        outbound = self.request('/api/cleaning-sort/record', 'floor', {'direction': '出荷', 'barcode': 'UNITB01'})
        self.assertEqual(outbound[0], 400, outbound[1])
        self.assertIn(cleaning_sort.NO_INBOUND_SCOPE, json.loads(outbound[1])['error'])
        started = json.loads(self.request('/api/cleaning-sort/group-inbound', 'floor', {'action': 'start'})[1])
        self.assertEqual(started['group_customer_id'], 1)
        self.assertEqual(started['group_category'], '')
        baseline = self.request('/api/cleaning-sort/record', 'floor', {'direction': '入荷', 'barcode': 'UNIT002'})
        self.assertEqual(baseline[0], 200, baseline[1])
        self.assertEqual(json.loads(baseline[1])['group_category'], '')
        other_category = self.request('/api/cleaning-sort/record', 'floor', {'direction': '入荷', 'barcode': 'UNIT003'})
        self.assertEqual(other_category[0], 200, other_category[1])

    def test_scope_level_switch_over_http_keeps_customer(self):
        selected = json.loads(self.request('/api/cleaning-sort/inbound-customer', 'floor', {'action': 'select', 'customer_id': 1})[1])
        self.assertEqual(selected['inbound_customer_id'], 1)
        self.assertEqual(selected['inbound_scope_level'], 'customer')
        switched = json.loads(self.request('/api/cleaning-sort/inbound-customer', 'floor', {'action': 'select_site', 'site_id': 'site1'})[1])
        self.assertEqual(switched['inbound_scope_level'], 'site')
        self.assertEqual(switched['inbound_customer_id'], 1)
        self.assertEqual(switched['inbound_site_id'], 'site1')
        cleared_site = json.loads(self.request('/api/cleaning-sort/inbound-customer', 'floor', {'action': 'clear_site'})[1])
        self.assertEqual(cleared_site['inbound_scope_level'], 'customer')
        self.assertEqual(cleared_site['inbound_customer_id'], 1)
        self.assertEqual(cleared_site['inbound_site_id'], '')
        outbound = json.loads(self.request('/api/cleaning-sort/outbound-customer', 'floor')[1])
        self.assertIsNone(outbound['outbound_customer_id'])

    def test_unconfirmed_inbound_over_http_requires_access(self):
        path = '/api/cleaning-sort/unconfirmed-inbound'
        self.assertEqual(self.request(path)[0], 401)
        self.assertEqual(self.request(path, extra={'X-Test-Role': 'floor', 'X-Test-Must-Change': '1'})[0], 403)
        self.assertEqual(self.request('/api/cleaning-sort/record', 'floor', {'direction': '入荷', 'barcode': 'UNIT001'})[0], 200)
        code, body = self.request(path, 'floor')
        self.assertEqual(code, 200, body)
        self.assertEqual([(row['customer_id'], row['count']) for row in json.loads(body)['rows']], [(1, 1)])
        self.assertTrue(subcontractors.factory_path_allowed(path))
        self.assertEqual(self.request('/api/cleaning-sort/record', 'floor', {'direction': '入荷', 'barcode': 'UNIT002', 'recorded_date': '2020-01-03'})[0], 200)
        all_code, all_body = self.request(path, 'floor')
        self.assertEqual(all_code, 200, all_body)
        self.assertEqual(sorted(row['inbound_date'] for row in json.loads(all_body)['rows']), sorted([
            json.loads(body)['rows'][0]['inbound_date'],
            '2020-01-03',
        ]))
        dated = json.loads(self.request(path + '?inbound_date=2020-01-03', 'floor')[1])
        self.assertEqual([(row['count'], row['inbound_date']) for row in dated['rows']], [(1, '2020-01-03')])
        missing = json.loads(self.request(path + '?inbound_date=2020-01-04', 'floor')[1])
        self.assertEqual(missing['rows'], [])
        empty = json.loads(self.request(path + '?inbound_date=', 'floor')[1])
        self.assertEqual(len(empty['rows']), 2)
        bad = self.request(path + '?inbound_date=2026-02-30', 'floor')
        self.assertEqual(bad[0], 400)

    def test_outbound_customer_over_http_is_enforced_on_server(self):
        selected_inbound = json.loads(self.request('/api/cleaning-sort/inbound-customer', 'floor', {'action': 'select', 'customer_id': 1})[1])
        self.assertEqual(selected_inbound['inbound_customer_id'], 1)
        selected = json.loads(self.request('/api/cleaning-sort/outbound-customer', 'floor', {'action': 'select', 'customer_id': 1})[1])
        self.assertEqual(selected['outbound_customer_id'], 1)
        self.assertEqual(selected['outbound_scope_level'], '')
        inbound_state = json.loads(self.request('/api/cleaning-sort/inbound-customer', 'floor')[1])
        self.assertEqual(inbound_state['inbound_customer_id'], 1)
        other = self.request('/api/cleaning-sort/record', 'floor', {'direction': '出荷', 'barcode': 'UNITB01'})
        self.assertEqual(other[0], 400)
        self.assertIn(cleaning_sort.RANGE_MISMATCH, json.loads(other[1])['error'])
        inbound = self.request('/api/cleaning-sort/record', 'floor', {'direction': '入荷', 'barcode': 'UNIT001'})
        self.assertEqual(inbound[0], 200, inbound[1])
        same = self.request('/api/cleaning-sort/record', 'floor', {'direction': '出荷', 'barcode': 'UNIT001'})
        self.assertEqual(same[0], 200, same[1])
        compare = json.loads(self.request('/api/cleaning-sort/outbound-compare', 'floor')[1])
        self.assertEqual(compare['outbound_customer_id'], 1)
        self.assertEqual(compare['inbound_count'], 1)
        self.assertEqual(compare['outbound_count'], 1)
        self.assertTrue(compare['matched'])
        self.assertEqual(compare['products'][0]['product_name'], '白衣')
        self.assertTrue(compare['products'][0]['matched'])
        self.assertEqual(compare['inbound_barcodes'][0]['barcode'], 'UNIT001')
        self.assertEqual(compare['outbound_barcodes'][0]['barcode'], 'UNIT001')
        cleared = json.loads(self.request('/api/cleaning-sort/outbound-customer', 'floor', {'action': 'clear'})[1])
        self.assertIsNone(cleared['outbound_customer_id'])
        inbound_after = json.loads(self.request('/api/cleaning-sort/inbound-customer', 'floor')[1])
        self.assertEqual(inbound_after['inbound_customer_id'], 1)
        mixed = self.request('/api/cleaning-sort/record', 'floor', {'direction': '出荷', 'barcode': 'UNITB01'})
        self.assertEqual(mixed[0], 400, mixed[1])
        self.assertIn(cleaning_sort.NO_INBOUND_SCOPE, json.loads(mixed[1])['error'])
        inbound_other = self.request('/api/cleaning-sort/record', 'floor', {'direction': '入荷', 'barcode': 'UNITB01'})
        self.assertEqual(inbound_other[0], 400, inbound_other[1])
        self.assertIn(cleaning_sort.RANGE_MISMATCH, json.loads(inbound_other[1])['error'])
        cleared_inbound = json.loads(self.request('/api/cleaning-sort/inbound-customer', 'floor', {'action': 'clear'})[1])
        self.assertIsNone(cleared_inbound['inbound_customer_id'])
        inbound_other = self.request('/api/cleaning-sort/record', 'floor', {'direction': '入荷', 'barcode': 'UNITB01'})
        self.assertEqual(inbound_other[0], 200, inbound_other[1])
        mixed = self.request('/api/cleaning-sort/record', 'floor', {'direction': '出荷', 'barcode': 'UNITB01'})
        self.assertEqual(mixed[0], 200, mixed[1])
        rows = json.loads(self.request('/api/cleaning-sort/history', 'floor')[1])['rows']
        self.assertEqual(sorted((row['barcode'], row['direction']) for row in rows), [
            ('UNIT001', '入荷'),
            ('UNIT001', '出荷'),
            ('UNITB01', '入荷'),
            ('UNITB01', '出荷'),
        ])

    def test_display_name_over_http_uses_customer_shared_name(self):
        import product_display as shared
        with sqlite3.connect(self.desk) as desk:
            desk.row_factory = sqlite3.Row
            shared.schema(desk)
            shared.save_map(desk, 1, {10: '顧客Aの白衣'})
            shared.save_map(desk, 2, {20: '顧客Bの白衣'})
            desk.commit()
        other = json.loads(self.request('/api/cleaning-sort/record', 'floor', {'direction': '入荷', 'barcode': 'UNITB01'})[1])
        self.assertEqual(other['product_name'], '顧客Bの白衣')
        cleared = json.loads(self.request('/api/cleaning-sort/inbound-customer', 'floor', {'action': 'clear'})[1])
        self.assertIsNone(cleared['inbound_customer_id'])
        inbound = json.loads(self.request('/api/cleaning-sort/record', 'floor', {'direction': '入荷', 'barcode': 'UNIT001'})[1])
        self.assertEqual(inbound['product_name'], '顧客Aの白衣')
        history = json.loads(self.request('/api/cleaning-sort/history', 'floor')[1])['rows']
        names = {(row['barcode'], row['direction']): row['product_name'] for row in history}
        self.assertEqual(names[('UNIT001', '入荷')], '顧客Aの白衣')
        self.assertEqual(names[('UNITB01', '入荷')], '顧客Bの白衣')
        self.assertNotEqual(names[('UNIT001', '入荷')], '顧客Bの白衣')
        with sqlite3.connect(self.sort) as conn:
            stored = conn.execute(
                "SELECT product_name FROM records WHERE barcode='UNIT001' AND direction='入荷' AND cancelled=0"
            ).fetchone()[0]
        self.assertEqual(stored, '白衣')
        selected = json.loads(self.request('/api/cleaning-sort/outbound-customer', 'floor', {'action': 'select', 'customer_id': 1})[1])
        self.assertEqual(selected['outbound_customer_id'], 1)
        outbound = json.loads(self.request('/api/cleaning-sort/record', 'floor', {'direction': '出荷', 'barcode': 'UNIT001'})[1])
        self.assertEqual(outbound['product_name'], '顧客Aの白衣')
        compare = json.loads(self.request('/api/cleaning-sort/outbound-compare', 'floor')[1])
        self.assertEqual(compare['products'][0]['product_name'], '顧客Aの白衣')
        self.assertEqual(compare['inbound_barcodes'][0]['product_name'], '顧客Aの白衣')
        self.assertEqual(compare['outbound_barcodes'][0]['product_name'], '顧客Aの白衣')

    def test_record_date_over_http(self):
        with patch.object(cleaning_sort, '_now', return_value='2026-12-28 15:04:05'):
            code, body = self.request(
                '/api/cleaning-sort/record',
                'floor',
                {'direction': '入荷', 'barcode': 'UNIT001', 'recorded_date': '2026-12-20'},
            )
            self.assertEqual(code, 200, body)
            inbound = json.loads(body)
            self.assertEqual(inbound['recorded_at'], '2026-12-20 15:04:05')
            code, body = self.request(
                '/api/cleaning-sort/record',
                'floor',
                {'direction': '出荷', 'barcode': 'UNIT001', 'recorded_date': '2026-12-21'},
            )
            self.assertEqual(code, 200, body)
            outbound = json.loads(body)
            self.assertEqual(outbound['recorded_at'], '2026-12-21 15:04:05')
        history = json.loads(self.request('/api/cleaning-sort/history', 'floor')[1])['rows']
        stamps = {(row['barcode'], row['direction']): row['recorded_at'] for row in history}
        self.assertEqual(stamps[('UNIT001', '入荷')], '2026-12-20 15:04:05')
        self.assertEqual(stamps[('UNIT001', '出荷')], '2026-12-21 15:04:05')
        bad = self.request(
            '/api/cleaning-sort/record',
            'floor',
            {'direction': '入荷', 'barcode': 'UNIT002', 'recorded_date': ''},
        )
        self.assertEqual(bad[0], 400)
        self.assertEqual(json.loads(bad[1])['error'], cleaning_sort.INVALID_DATE)
        rows = json.loads(self.request('/api/cleaning-sort/history', 'floor')[1])['rows']
        self.assertNotIn('UNIT002', [row['barcode'] for row in rows])


if __name__ == '__main__':
    unittest.main()
