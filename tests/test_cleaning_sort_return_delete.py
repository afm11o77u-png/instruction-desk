"""クリーニング仕分け: 返却済にする・バーコード削除（ダミーデータのみ）。"""
import json
import sqlite3
import tempfile
import threading
import unittest
from datetime import date
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from http.client import HTTPConnection
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import cleaning_sort
import rental_management
import server
import web_requests
from rental_management import service as rental

ROOT = Path(__file__).resolve().parents[1]
NAV = ['入荷', '出荷', '工場フラグ', '返却済にする', 'バーコード削除', '納品書発行']


class CleaningSortReturnDeleteTest(unittest.TestCase):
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
        for user in (self.owner, self.floor):
            cleaning_sort.set_outbound_level(self.sort, user, 'customer', self.stock)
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

    def setup_in_use(self, barcode='UNIT001', wearer_name='着用者A', employee_code='EMP01', service_type='レンタル'):
        contract = self.save(dict(entity='contract', customer_id=1, name='通常契約', kind='個人レンタル', start_date='2026-01-01', end_date='', active=True, service_type=service_type, lines=[dict(customer_product_id=10, quantity=3)]))
        wearer = self.save(dict(entity='wearer', customer_id=1, employee_code=employee_code, name=wearer_name, status='在籍', contract_id=contract, site_id='site1', department=''))
        unit = self.save(dict(entity='unit', customer_id=1, barcode=barcode, customer_product_id=10, size='M', status='待機'))
        action = 'assign' if service_type in ('CL', 'クリーニングのみ') else 'issue'
        loan = self.save(dict(entity='loan', action=action, unit_id=unit, wearer_id=wearer, contract_id=contract, issued_date='2026-11-01'))
        return dict(contract=contract, wearer=wearer, unit=unit, loan=loan, barcode=barcode)

    def unit_row(self, barcode):
        with sqlite3.connect(self.rental) as conn:
            conn.row_factory = sqlite3.Row
            return dict(conn.execute('SELECT * FROM units WHERE barcode=?', (barcode,)).fetchone())

    def loan_row(self, loan_id):
        with sqlite3.connect(self.rental) as conn:
            conn.row_factory = sqlite3.Row
            return dict(conn.execute('SELECT * FROM loans WHERE id=?', (loan_id,)).fetchone())

    def history_count(self):
        return len(cleaning_sort.history(self.sort)['rows'])

    def mark_returned(self, barcode, user=None):
        return cleaning_sort.mark_returned(self.sort, self.rental, self.stock, self.desk_conn, user or self.floor, barcode)

    def mark_deleted(self, barcode, user=None):
        return cleaning_sort.mark_deleted(self.sort, self.rental, self.stock, self.desk_conn, user or self.floor, barcode)

    def test_menu_pages_and_no_new_workspace(self):
        switcher = (ROOT / 'workspace-switcher.js').read_text(encoding='utf-8')
        index = (ROOT / 'index.html').read_text(encoding='utf-8')
        self.assertIn("['cleaning','クリーニング仕分け'", switcher)
        self.assertNotIn("['returns','返却済にする'", switcher)
        self.assertNotIn("['barcode-delete','バーコード削除'", switcher)
        self.assertNotIn('data-workspace="returns"', index)
        self.assertNotIn('data-workspace="barcode-delete"', index)
        pages = {
            'cleaning-sort.html': '入荷',
            'cleaning-sort-outbound.html': '出荷',
            'factory-flags.html': '工場フラグ',
            'cleaning-sort-returns.html': '返却済にする',
            'cleaning-sort-barcode-delete.html': 'バーコード削除',
            'cleaning-sort-delivery-slips.html': '納品書発行',
        }
        for name, current in pages.items():
            html = (ROOT / name).read_text(encoding='utf-8')
            nav = html[html.index('<nav class="cs-nav"'):html.index('</nav>')]
            labels = [part.split('>')[-1] for part in nav.split('</a>') if 'cs-nav-link' in part]
            self.assertEqual(labels, NAV, name)
            self.assertIn('href="/cleaning-sort/returns"', html)
            self.assertIn('href="/cleaning-sort/barcode-delete"', html)
            self.assertNotIn('href="/cleaning-sort/deleted-data"', html)
            self.assertNotIn('削除したデータ', html)
            self.assertIn('href="/cleaning-sort/delivery-slips"', html)
            self.assertIn('>' + current + '</a>', nav)
        self.assertFalse((ROOT / 'cleaning-sort-deleted-data.html').exists())
        self.assertFalse((ROOT / 'cleaning-sort-deleted-data.js').exists())
        returns = (ROOT / 'cleaning-sort-returns.html').read_text(encoding='utf-8')
        deleted = (ROOT / 'cleaning-sort-barcode-delete.html').read_text(encoding='utf-8')
        self.assertIn('<h1>返却済にする</h1>', returns)
        self.assertIn('<h1>バーコード削除</h1>', deleted)
        self.assertNotIn('バーコードを読む', returns)
        self.assertNotIn('バーコードを読む', deleted)
        self.assertIn('class="cs-topbar"', returns)
        self.assertIn('class="cs-topbar"', deleted)
        self.assertNotIn('id="brandtitle"', returns)
        self.assertNotIn('id="brandtitle"', deleted)
        self.assertLess(returns.index('data-workspace-switch'), returns.index('<nav class="cs-nav"'))
        self.assertLess(deleted.index('data-workspace-switch'), deleted.index('<nav class="cs-nav"'))
        self.assertNotIn('class="cs-sidebar"', returns)
        self.assertNotIn('class="cs-sidebar"', deleted)
        self.assertIn('<label for="cs-barcode">バーコード', returns)
        self.assertIn('<label for="cs-barcode">バーコード', deleted)
        self.assertNotIn('まとめて抹消', returns)
        self.assertNotIn('まとめて抹消', deleted)
        source = (ROOT / 'cleaning_sort.py').read_text(encoding='utf-8')
        self.assertNotIn('purge_deleted', source)
        self.assertNotIn('3か月', source)
        self.assertFalse((ROOT / 'stock-desk' / 'cleaning-sort-returns.html').exists())
        self.assertNotIn('mark_returned', (ROOT / 'stock-desk' / 'server.py').read_text(encoding='utf-8'))

    def test_in_use_barcode_becomes_returned(self):
        item = self.setup_in_use()
        cleaning_sort.factory_flag_set(self.sort, self.rental, self.stock, self.desk_conn, self.floor, item['barcode'], '修理中')
        with sqlite3.connect(self.rental) as conn:
            conn.execute('UPDATE units SET relabel_needed=1 WHERE id=?', (item['unit'],))
            conn.commit()
        before_history = self.history_count()
        saved = self.mark_returned(item['barcode'])
        self.assertEqual(saved['message'], '返却済にしました。')
        self.assertEqual(saved['barcode'], 'UNIT001')
        self.assertEqual(saved['product_name'], '白衣')
        unit = self.unit_row(item['barcode'])
        loan = self.loan_row(item['loan'])
        self.assertEqual(loan['returned_date'], date.today().isoformat())
        self.assertEqual(int(unit['unreturned'] or 0), 0)
        self.assertEqual(unit['status'], '待機')
        self.assertEqual(int(unit['relabel_needed'] or 0), 1)
        self.assertEqual(int(unit['deleted'] or 0), 0)
        self.assertEqual(cleaning_sort.factory_flag_of(self.sort, item['barcode']), '修理中')
        self.assertEqual(self.history_count(), before_history)

    def test_unreturned_barcode_gets_return_date_and_clears_flag(self):
        item = self.setup_in_use()
        rental.save(self.rental, self.data, self.owner, dict(entity='loan', action='mark_unreturned', id=item['loan'], version=1))
        self.assertEqual(int(self.unit_row(item['barcode'])['unreturned'] or 0), 1)
        saved = self.mark_returned(item['barcode'])
        self.assertEqual(saved['message'], '返却済にしました。')
        unit = self.unit_row(item['barcode'])
        loan = self.loan_row(item['loan'])
        self.assertEqual(loan['returned_date'], date.today().isoformat())
        self.assertEqual(int(unit['unreturned'] or 0), 0)
        found = cleaning_sort.lookup_barcode(self.rental, self.stock, self.desk_conn, item['barcode'])
        self.assertIn(cleaning_sort.RETURNED, found['reasons'])
        self.assertNotIn(cleaning_sort.UNRETURNED, found['reasons'])

    def test_wearer_assignment_is_returned_like_loan(self):
        item = self.setup_in_use(barcode='UNITCL1', service_type='CL')
        saved = self.mark_returned(item['barcode'])
        self.assertEqual(saved['message'], '返却済にしました。')
        loan = self.loan_row(item['loan'])
        self.assertEqual(loan['returned_date'], date.today().isoformat())
        self.assertEqual(int(self.unit_row(item['barcode'])['unreturned'] or 0), 0)

    def test_already_returned_is_unchanged(self):
        item = self.setup_in_use()
        loan = rental.get(self.rental, self.data, dict(entity='loans', id=item['loan']))['rows'][0]
        rental.save(self.rental, self.data, self.owner, dict(entity='loan', action='return', id=item['loan'], version=loan['version'], returned_date='2026-11-11'))
        before_unit = self.unit_row(item['barcode'])
        before_loan = self.loan_row(item['loan'])
        with self.assertRaises(ValueError) as err:
            self.mark_returned(item['barcode'])
        self.assertEqual(str(err.exception), 'すでに返却済です')
        self.assertEqual(self.unit_row(item['barcode']), before_unit)
        self.assertEqual(self.loan_row(item['loan']), before_loan)

    def test_missing_and_deleted_barcodes_are_not_returned(self):
        item = self.setup_in_use()
        with self.assertRaises(ValueError) as missing:
            self.mark_returned('NO-SUCH')
        self.assertEqual(str(missing.exception), cleaning_sort.NOT_FOUND)
        self.mark_deleted(item['barcode'])
        before_unit = self.unit_row(item['barcode'])
        before_loan = self.loan_row(item['loan'])
        with self.assertRaises(ValueError) as deleted:
            self.mark_returned(item['barcode'])
        self.assertEqual(str(deleted.exception), '削除済みです')
        self.assertEqual(self.unit_row(item['barcode']), before_unit)
        self.assertEqual(self.loan_row(item['loan']), before_loan)
        self.assertIsNone(before_loan['returned_date'])

    def test_delete_marks_without_removing_row_or_return_state(self):
        item = self.setup_in_use()
        rental.save(self.rental, self.data, self.owner, dict(entity='loan', action='mark_unreturned', id=item['loan'], version=1))
        with sqlite3.connect(self.rental) as conn:
            conn.execute('UPDATE units SET relabel_needed=1 WHERE id=?', (item['unit'],))
            conn.commit()
        cleaning_sort.factory_flag_set(self.sort, self.rental, self.stock, self.desk_conn, self.floor, item['barcode'], '染み抜き')
        saved = self.mark_deleted(item['barcode'])
        self.assertEqual(saved['message'], '削除の印を付けました。')
        self.assertEqual(saved['barcode'], 'UNIT001')
        self.assertEqual(saved['product_name'], '白衣')
        unit = self.unit_row(item['barcode'])
        loan = self.loan_row(item['loan'])
        self.assertEqual(int(unit['deleted'] or 0), 1)
        self.assertTrue(unit['deleted_at'])
        self.assertEqual(unit['barcode'], 'UNIT001')
        self.assertEqual(int(unit['unreturned'] or 0), 1)
        self.assertIsNone(loan['returned_date'])
        self.assertEqual(int(unit['relabel_needed'] or 0), 1)
        self.assertEqual(unit['status'], '待機')
        self.assertEqual(cleaning_sort.factory_flag_of(self.sort, item['barcode']), '染み抜き')
        listed = rental.get(self.rental, self.data, dict(entity='units', customer_id=1))
        self.assertIn('UNIT001', [row['barcode'] for row in listed['rows']])

    def test_already_deleted_keeps_timestamp(self):
        item = self.setup_in_use()
        first = self.mark_deleted(item['barcode'])
        stamped = self.unit_row(item['barcode'])['deleted_at']
        self.assertEqual(first['deleted_at'], stamped)
        with self.assertRaises(ValueError) as err:
            self.mark_deleted(item['barcode'])
        self.assertEqual(str(err.exception), 'すでに削除済みです')
        again = self.unit_row(item['barcode'])
        self.assertEqual(int(again['deleted'] or 0), 1)
        self.assertEqual(again['deleted_at'], stamped)

    def test_missing_barcode_is_not_deleted(self):
        with self.assertRaises(ValueError) as err:
            self.mark_deleted('NO-SUCH')
        self.assertEqual(str(err.exception), cleaning_sort.NOT_FOUND)

    def test_inbound_outbound_unreturned_still_returns_and_asks_pull_or_discard(self):
        inbound = self.setup_in_use(barcode='UNIT040')
        rental.save(self.rental, self.data, self.owner, dict(entity='loan', action='mark_unreturned', id=inbound['loan'], version=1))
        with self.assertRaises(ValueError) as inbound_err:
            cleaning_sort.record(self.sort, self.rental, self.stock, self.desk_conn, self.floor, '入荷', inbound['barcode'])
        self.assertEqual(str(inbound_err.exception), cleaning_sort.PULL_OR_DISCARD)
        self.assertEqual(self.loan_row(inbound['loan'])['returned_date'], date.today().isoformat())
        self.assertEqual(int(self.unit_row(inbound['barcode'])['unreturned'] or 0), 0)
        outbound = self.setup_in_use(barcode='UNIT041', wearer_name='着用者B', employee_code='EMP02')
        rental.save(self.rental, self.data, self.owner, dict(entity='loan', action='mark_unreturned', id=outbound['loan'], version=1))
        with self.assertRaises(ValueError) as outbound_err:
            cleaning_sort.record(self.sort, self.rental, self.stock, self.desk_conn, self.floor, '出荷', outbound['barcode'])
        self.assertEqual(str(outbound_err.exception), cleaning_sort.PULL_OR_DISCARD)
        self.assertEqual(self.loan_row(outbound['loan'])['returned_date'], date.today().isoformat())
        self.assertEqual(int(self.unit_row(outbound['barcode'])['unreturned'] or 0), 0)
        self.assertEqual(self.history_count(), 0)

    def test_deleted_unreturned_is_not_returned_by_inbound(self):
        item = self.setup_in_use(barcode='UNIT042')
        rental.save(self.rental, self.data, self.owner, dict(entity='loan', action='mark_unreturned', id=item['loan'], version=1))
        self.mark_deleted(item['barcode'])
        with self.assertRaises(ValueError) as err:
            cleaning_sort.record(self.sort, self.rental, self.stock, self.desk_conn, self.floor, '入荷', item['barcode'])
        self.assertEqual(str(err.exception), cleaning_sort.DELETED)
        self.assertIsNone(self.loan_row(item['loan'])['returned_date'])
        self.assertEqual(int(self.unit_row(item['barcode'])['unreturned'] or 0), 1)
        self.assertEqual(self.history_count(), 0)

    def test_deleted_barcode_cannot_be_recorded_inbound_or_outbound(self):
        item = self.setup_in_use()
        self.mark_deleted(item['barcode'])
        with self.assertRaises(ValueError) as inbound:
            cleaning_sort.record(self.sort, self.rental, self.stock, self.desk_conn, self.floor, '入荷', item['barcode'])
        self.assertEqual(str(inbound.exception), 'このバーコードは削除済みのため、入荷・出荷を記録できません。')
        with self.assertRaises(ValueError) as outbound:
            cleaning_sort.record(self.sort, self.rental, self.stock, self.desk_conn, self.floor, '出荷', item['barcode'])
        self.assertEqual(str(outbound.exception), 'このバーコードは削除済みのため、入荷・出荷を記録できません。')
        self.assertEqual(self.history_count(), 0)
        self.assertEqual(cleaning_sort.factory_flag_of(self.sort, item['barcode']), '履歴無し')

    def test_factory_flag_scan_does_not_mark_deleted(self):
        item = self.setup_in_use()
        cleaning_sort.factory_flag_set(self.sort, self.rental, self.stock, self.desk_conn, self.floor, item['barcode'], '修理完了')
        unit = self.unit_row(item['barcode'])
        self.assertEqual(int(unit['deleted'] or 0), 0)
        self.assertEqual(unit['deleted_at'], '')

    def test_returned_and_relabel_can_be_deleted(self):
        returned = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02')
        loan = rental.get(self.rental, self.data, dict(entity='loans', id=returned['loan']))['rows'][0]
        rental.save(self.rental, self.data, self.owner, dict(entity='loan', action='return', id=returned['loan'], version=loan['version'], returned_date='2026-11-11'))
        self.mark_deleted(returned['barcode'])
        self.assertEqual(self.loan_row(returned['loan'])['returned_date'], '2026-11-11')
        relabel = self.setup_in_use(barcode='UNIT003', wearer_name='着用者C', employee_code='EMP03')
        with sqlite3.connect(self.rental) as conn:
            conn.execute('UPDATE units SET relabel_needed=1 WHERE id=?', (relabel['unit'],))
            conn.commit()
        self.mark_deleted(relabel['barcode'])
        unit = self.unit_row(relabel['barcode'])
        self.assertEqual(int(unit['deleted'] or 0), 1)
        self.assertEqual(int(unit['relabel_needed'] or 0), 1)
        self.assertIsNone(self.loan_row(relabel['loan'])['returned_date'])

    def set_inseam(self, barcode, value):
        with sqlite3.connect(self.rental) as conn:
            conn.execute('UPDATE units SET inseam_cm=? WHERE barcode=?', (value, barcode))
            conn.commit()

    def deleted_rows(self, month=None, customer_id=None):
        return cleaning_sort.deleted_data(self.sort, self.floor, month, customer_id)['rows']

    def deleted_count(self):
        with sqlite3.connect(self.sort) as conn:
            return conn.execute('SELECT COUNT(*) FROM deleted_records').fetchone()[0]

    def test_return_records_deleted_data_snapshot(self):
        item = self.setup_in_use()
        self.set_inseam(item['barcode'], 76)
        with patch.object(cleaning_sort, '_today', return_value='2026-12-28'):
            self.mark_returned(item['barcode'])
        rows = self.deleted_rows('2026-12')
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['barcode'], 'UNIT001')
        self.assertEqual(rows[0]['customer_name'], '顧客A')
        self.assertEqual(rows[0]['product_name'], '白衣')
        self.assertEqual(rows[0]['size'], 'M')
        self.assertEqual(rows[0]['inseam_cm'], '76')
        self.assertEqual(rows[0]['discarded_on'], '2026-12-28')
        self.assertNotIn(':', rows[0]['discarded_on'])
        self.assertEqual(len(rows[0]['discarded_on']), 10)

    def test_barcode_delete_records_deleted_data_snapshot(self):
        item = self.setup_in_use()
        self.set_inseam(item['barcode'], 81.5)
        with patch.object(cleaning_sort, '_today', return_value='2026-12-15'):
            self.mark_deleted(item['barcode'])
        rows = self.deleted_rows('2026-12')
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['barcode'], 'UNIT001')
        self.assertEqual(rows[0]['customer_name'], '顧客A')
        self.assertEqual(rows[0]['product_name'], '白衣')
        self.assertEqual(rows[0]['size'], 'M')
        self.assertEqual(rows[0]['inseam_cm'], '81.5')
        self.assertEqual(rows[0]['discarded_on'], '2026-12-15')
        self.assertNotIn(' ', rows[0]['discarded_on'])

    def test_failed_scans_are_not_recorded(self):
        item = self.setup_in_use()
        with self.assertRaises(ValueError):
            self.mark_returned('NO-SUCH')
        with self.assertRaises(ValueError):
            self.mark_deleted('NO-SUCH')
        self.mark_returned(item['barcode'])
        with self.assertRaises(ValueError) as returned:
            self.mark_returned(item['barcode'])
        self.assertEqual(str(returned.exception), 'すでに返却済です')
        self.mark_deleted(item['barcode'])
        with self.assertRaises(ValueError) as deleted:
            self.mark_deleted(item['barcode'])
        self.assertEqual(str(deleted.exception), 'すでに削除済みです')
        with self.assertRaises(ValueError) as already_deleted:
            self.mark_returned(item['barcode'])
        self.assertEqual(str(already_deleted.exception), '削除済みです')
        self.assertEqual(self.deleted_count(), 2)

    def test_recorded_snapshot_stays_after_unit_changes(self):
        item = self.setup_in_use()
        self.set_inseam(item['barcode'], 74)
        self.mark_returned(item['barcode'])
        with sqlite3.connect(self.rental) as conn:
            conn.execute("UPDATE units SET size='L', inseam_cm=90, custom_item_name='変更後商品' WHERE barcode=?", (item['barcode'],))
            conn.commit()
        with sqlite3.connect(self.stock) as conn:
            conn.execute("UPDATE customers SET name='変更後顧客' WHERE id=1")
            conn.execute("UPDATE products SET name='変更後白衣' WHERE id=1")
            conn.commit()
        rows = self.deleted_rows()
        self.assertEqual(rows[0]['customer_name'], '顧客A')
        self.assertEqual(rows[0]['product_name'], '白衣')
        self.assertEqual(rows[0]['size'], 'M')
        self.assertEqual(rows[0]['inseam_cm'], '74')

    def test_deleted_data_filters_by_month_and_customer(self):
        first = self.setup_in_use()
        self.set_inseam(first['barcode'], 70)
        with sqlite3.connect(self.stock) as conn:
            conn.execute("INSERT INTO customers(id, name, active) VALUES(2, '顧客B', 1)")
            conn.execute("INSERT INTO customer_products VALUES(20, 2, 1, '', 1)")
            conn.commit()
        self.data['customers'].append(dict(id=2, name='顧客B'))
        self.data['handles'].append(dict(id=20, customer_id=2, product_id=1, embroidery=''))
        contract = self.save(dict(entity='contract', customer_id=2, name='通常契約B', kind='個人レンタル', start_date='2026-01-01', end_date='', active=True, service_type='レンタル', lines=[dict(customer_product_id=20, quantity=1)]))
        wearer = self.save(dict(entity='wearer', customer_id=2, employee_code='EMPB', name='着用者B', status='在籍', contract_id=contract, site_id='', department=''))
        unit = self.save(dict(entity='unit', customer_id=2, barcode='UNITB01', customer_product_id=20, size='M', status='待機'))
        self.save(dict(entity='loan', action='issue', unit_id=unit, wearer_id=wearer, contract_id=contract, issued_date='2026-11-01'))
        self.set_inseam('UNITB01', 88)
        with patch.object(cleaning_sort, '_today', return_value='2026-11-20'):
            self.mark_returned(first['barcode'])
        with patch.object(cleaning_sort, '_today', return_value='2026-12-05'):
            self.mark_deleted('UNITB01')
        with patch.object(cleaning_sort, '_today', return_value='2026-12-28'):
            current = cleaning_sort.deleted_data(self.sort, self.floor)
        self.assertEqual(current['month'], '2026-12')
        self.assertEqual([row['barcode'] for row in current['rows']], ['UNITB01'])
        november = cleaning_sort.deleted_data(self.sort, self.floor, '2026-11')
        self.assertEqual([row['barcode'] for row in november['rows']], ['UNIT001'])
        only_b = cleaning_sort.deleted_data(self.sort, self.floor, '2026-12', 2)
        self.assertEqual([row['barcode'] for row in only_b['rows']], ['UNITB01'])
        only_a_december = cleaning_sort.deleted_data(self.sort, self.floor, '2026-12', 1)
        self.assertEqual(only_a_december['rows'], [])
        all_december = cleaning_sort.deleted_data(self.sort, self.floor, '2026-12')
        self.assertEqual([row['customer_name'] for row in all_december['rows']], ['顧客B'])
        self.assertEqual(sorted(item['name'] for item in current['customers']), ['顧客A', '顧客B'])

    def test_previously_deleted_units_are_not_backfilled(self):
        item = self.setup_in_use()
        with sqlite3.connect(self.rental) as conn:
            conn.execute("UPDATE units SET deleted=1, deleted_at='2026-10-01 12:00:00' WHERE barcode=?", (item['barcode'],))
            conn.commit()
        cleaning_sort.initialize(self.sort)
        self.assertEqual(self.deleted_count(), 0)
        self.assertEqual(self.deleted_rows('2026-10'), [])
        self.assertEqual(self.deleted_rows(), [])

    def test_inbound_outbound_factory_do_not_write_deleted_data(self):
        inbound = self.setup_in_use(barcode='UNIT050')
        cleaning_sort.record(self.sort, self.rental, self.stock, self.desk_conn, self.floor, '入荷', inbound['barcode'])
        cleaning_sort.record(self.sort, self.rental, self.stock, self.desk_conn, self.floor, '出荷', inbound['barcode'])
        cleaning_sort.factory_flag_set(self.sort, self.rental, self.stock, self.desk_conn, self.floor, inbound['barcode'], '修理中')
        self.assertEqual(self.deleted_count(), 0)
        self.assertEqual(self.history_count(), 2)
        self.assertEqual(cleaning_sort.factory_flag_of(self.sort, inbound['barcode']), '修理中')

    def test_return_and_delete_history_lists_newest_first(self):
        first = self.setup_in_use()
        second = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02')
        for item in (first, second):
            self.mark_returned(item['barcode'])
        returned = cleaning_sort.returned_history(self.sort, self.floor)['rows']
        self.assertEqual([row['barcode'] for row in returned], ['UNIT002', 'UNIT001'])
        self.assertEqual(returned[0]['customer_name'], '顧客A')
        self.assertEqual(returned[0]['site_name'], '札幌店')
        self.assertEqual(returned[0]['wearer_name'], '着用者B')
        self.assertEqual(returned[0]['product_name'], '白衣')
        self.assertEqual(returned[0]['size'], 'M')
        self.assertRegex(returned[0]['returned_at'], r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$')
        self.assertEqual(cleaning_sort.deleted_history(self.sort, self.floor)['rows'], [])
        for item in (first, second):
            self.mark_deleted(item['barcode'])
        deleted = cleaning_sort.deleted_history(self.sort, self.floor)['rows']
        self.assertEqual([row['barcode'] for row in deleted], ['UNIT002', 'UNIT001'])
        self.assertEqual(deleted[0]['deleted_at'], self.unit_row('UNIT002')['deleted_at'].replace('T', ' '))
        self.assertEqual(deleted[0]['wearer_name'], '着用者なし')

    def test_history_works_on_existing_db_without_time_column(self):
        legacy = self.root / 'legacy_sort.sqlite3'
        with sqlite3.connect(legacy) as conn:
            conn.executescript("""
            CREATE TABLE deleted_records(
              id INTEGER PRIMARY KEY, barcode TEXT NOT NULL, customer_id INTEGER,
              customer_name TEXT NOT NULL DEFAULT '', product_name TEXT NOT NULL DEFAULT '',
              size TEXT NOT NULL DEFAULT '', inseam_cm TEXT NOT NULL DEFAULT '', discarded_on TEXT NOT NULL
            );
            INSERT INTO deleted_records(barcode, discarded_on) VALUES('OLD001', '2026-12-01');
            """)
        cleaning_sort.initialize(legacy, self.rental)
        self.assertEqual(cleaning_sort.returned_history(legacy, self.floor)['rows'], [])
        self.assertEqual(cleaning_sort.deleted_history(legacy, self.floor)['rows'], [])
        with sqlite3.connect(legacy) as conn:
            self.assertIsNone(conn.execute("SELECT acted_at FROM deleted_records WHERE barcode='OLD001'").fetchone()[0])
        self.sort = legacy
        self.mark_returned(self.setup_in_use()['barcode'])
        self.assertEqual([row['barcode'] for row in cleaning_sort.returned_history(legacy, self.floor)['rows']], ['UNIT001'])


class CleaningSortReturnDeleteHTTPTest(unittest.TestCase):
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

    def test_login_roles_and_pages(self):
        self.assertEqual(self.request('/cleaning-sort/returns')[0], 401)
        self.assertIn('クリーニング仕分け', self.request('/cleaning-sort/returns')[1].decode('utf-8'))
        self.assertEqual(self.request('/cleaning-sort/barcode-delete')[0], 401)
        self.assertEqual(self.request('/cleaning-sort/returns', extra={'X-Test-Role': 'floor', 'X-Test-Must-Change': '1'})[0], 403)
        self.assertEqual(self.request('/cleaning-sort/barcode-delete', extra={'X-Test-Role': 'floor', 'X-Test-Must-Change': '1'})[0], 403)
        for role in ('floor', 'floor2', 'floor3', 'warehouse', 'sales', 'owner'):
            code, body = self.request('/cleaning-sort/returns', role)
            self.assertEqual(code, 200, role)
            page = body.decode('utf-8')
            self.assertIn('返却済にする', page)
            self.assertIn('href="/cleaning-sort/barcode-delete"', page)
            code, body = self.request('/cleaning-sort/barcode-delete', role)
            self.assertEqual(code, 200, role)
            delete_page = body.decode('utf-8')
            self.assertIn('バーコード削除', delete_page)
            self.assertIn('href="/cleaning-sort/returns"', delete_page)
            conn = HTTPConnection('127.0.0.1', self.http.server_address[1], timeout=5)
            conn.request('GET', '/cleaning-sort/deleted-data', headers={'X-Test-Role': role})
            response = conn.getresponse()
            self.assertEqual(response.status, 302, role)
            self.assertEqual(response.getheader('Location'), '/cleaning-sort/barcode-delete')
            response.read()
            conn.close()

        self.assertEqual(self.request('/cleaning-sort/deleted-data')[0], 401)
        self.assertEqual(self.request('/api/cleaning-sort/deleted-data', 'floor')[0], 404)

    def test_return_and_delete_over_http(self):
        code, body = self.request('/api/cleaning-sort/returns', 'floor', {'barcode': 'UNIT001'})
        self.assertEqual(code, 200, body)
        saved = json.loads(body)
        self.assertEqual(saved['message'], '返却済にしました。')
        self.assertEqual(saved['barcode'], 'UNIT001')
        self.assertEqual(saved['product_name'], '白衣')
        code, body = self.request('/api/cleaning-sort/returns', 'floor', {'barcode': 'UNIT001'})
        self.assertEqual(code, 400, body)
        self.assertEqual(json.loads(body)['error'], 'すでに返却済です')
        code, body = self.request('/api/cleaning-sort/barcode-delete', 'floor', {'barcode': 'UNIT001'})
        self.assertEqual(code, 200, body)
        deleted = json.loads(body)
        self.assertEqual(deleted['message'], '削除の印を付けました。')
        code, body = self.request('/api/cleaning-sort/barcode-delete', 'floor', {'barcode': 'UNIT001'})
        self.assertEqual(code, 400, body)
        self.assertEqual(json.loads(body)['error'], 'すでに削除済みです')
        code, body = self.request('/api/cleaning-sort/record', 'floor', {'direction': '入荷', 'barcode': 'UNIT001'})
        self.assertEqual(code, 400, body)
        self.assertEqual(json.loads(body)['error'], 'このバーコードは削除済みのため、入荷・出荷を記録できません。')
        code, body = self.request('/api/factory-flags/set', 'floor', {'barcode': 'UNIT001', 'status': '修理中'})
        self.assertEqual(code, 200, body)
        with sqlite3.connect(self.rental) as conn:
            row = conn.execute('SELECT deleted FROM units WHERE barcode=?', ('UNIT001',)).fetchone()
            self.assertEqual(int(row[0]), 1)
        listed = cleaning_sort.deleted_data(self.sort, dict(id=1, name='検証者', role='floor', manage=0, must_change=0))
        self.assertEqual([row['barcode'] for row in listed['rows']], ['UNIT001', 'UNIT001'])
        self.assertEqual(listed['rows'][0]['customer_name'], '顧客A')
        self.assertEqual(listed['rows'][0]['product_name'], '白衣')
        self.assertEqual(listed['rows'][0]['size'], 'M')
        self.assertEqual(listed['rows'][0]['discarded_on'], date.today().isoformat())
        self.assertNotIn(':', listed['rows'][0]['discarded_on'])
        for path, key in (('/api/cleaning-sort/returns', 'returned_at'), ('/api/cleaning-sort/barcode-delete', 'deleted_at')):
            self.assertEqual(self.request(path)[0], 401)
            code, body = self.request(path, 'floor')
            self.assertEqual(code, 200, body)
            rows = json.loads(body)['rows']
            self.assertEqual([row['barcode'] for row in rows], ['UNIT001'])
            self.assertTrue(rows[0][key])


if __name__ == '__main__':
    unittest.main()
