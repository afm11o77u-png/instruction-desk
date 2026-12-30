"""クリーニング仕分け: 工場フラグ・返却・削除の取り消し（ダミーデータのみ）。"""
import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

import cleaning_sort
import web_requests
from rental_management import service as rental

ROOT = Path(__file__).resolve().parents[1]


class CleaningSortScanUndoTest(unittest.TestCase):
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
        return rental.save(self.rental, self.data, self.owner, body)['id']

    def setup_in_use(self, barcode='UNIT001'):
        suffix = barcode[-3:]
        contract = self.save(dict(entity='contract', customer_id=1, name='通常契約' + suffix, kind='個人レンタル', start_date='2026-01-01', end_date='', active=True, service_type='レンタル', lines=[dict(customer_product_id=10, quantity=3)]))
        wearer = self.save(dict(entity='wearer', customer_id=1, employee_code='EMP' + suffix, name='着用者' + suffix, status='在籍', contract_id=contract, site_id='site1', department=''))
        unit = self.save(dict(entity='unit', customer_id=1, barcode=barcode, customer_product_id=10, size='M', status='待機'))
        loan = self.save(dict(entity='loan', action='issue', unit_id=unit, wearer_id=wearer, contract_id=contract, issued_date='2026-11-01'))
        return dict(contract=contract, wearer=wearer, unit=unit, loan=loan, barcode=barcode)

    def unit_row(self, barcode):
        with sqlite3.connect(self.rental) as conn:
            conn.row_factory = sqlite3.Row
            return dict(conn.execute('SELECT * FROM units WHERE barcode=?', (barcode,)).fetchone())

    def loan_row(self, loan_id):
        with sqlite3.connect(self.rental) as conn:
            conn.row_factory = sqlite3.Row
            return dict(conn.execute('SELECT * FROM loans WHERE id=?', (loan_id,)).fetchone())

    def flag_row(self, barcode):
        with sqlite3.connect(self.sort) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute('SELECT * FROM factory_flags WHERE barcode=?', (barcode,)).fetchone()
            return dict(row) if row else None

    def scan_undo_count(self):
        with sqlite3.connect(self.sort) as conn:
            return conn.execute('SELECT COUNT(*) FROM scan_undo').fetchone()[0]

    def deleted_count(self):
        with sqlite3.connect(self.sort) as conn:
            return conn.execute('SELECT COUNT(*) FROM deleted_records').fetchone()[0]

    def latest_undo_id(self, kind):
        with sqlite3.connect(self.sort) as conn:
            return conn.execute(
                'SELECT id FROM scan_undo WHERE kind=? ORDER BY id DESC LIMIT 1',
                (kind,),
            ).fetchone()[0]

    def set_flag(self, barcode, status):
        return cleaning_sort.factory_flag_set(self.sort, self.rental, self.stock, self.desk_conn, self.floor, barcode, status)

    def test_undo_restores_previous_factory_flag_return_and_delete(self):
        item = self.setup_in_use()
        self.set_flag(item['barcode'], '修理中')
        first = self.flag_row(item['barcode'])
        self.assertEqual(first['status'], '修理中')
        self.assertTrue(first['page_set_at'])
        self.set_flag(item['barcode'], '染み抜き')
        undo_id = self.latest_undo_id(cleaning_sort.SCAN_KIND_FACTORY)
        cleaning_sort.undo_factory_flag(self.sort, self.rental, self.stock, self.desk_conn, self.floor, undo_id)
        restored = self.flag_row(item['barcode'])
        self.assertEqual(restored['status'], '修理中')
        self.assertEqual(restored['product_name'], first['product_name'])
        self.assertEqual(restored['page_set_at'], first['page_set_at'])
        history = cleaning_sort.factory_flag_history(self.sort, self.floor)['rows']
        self.assertEqual(history[0]['undone'], 1)
        with self.assertRaises(ValueError):
            cleaning_sort.undo_factory_flag(self.sort, self.rental, self.stock, self.desk_conn, self.floor, undo_id)

        before_unit = self.unit_row(item['barcode'])
        before_loan = self.loan_row(item['loan'])
        cleaning_sort.mark_returned(self.sort, self.rental, self.stock, self.desk_conn, self.floor, item['barcode'])
        returned_unit = self.unit_row(item['barcode'])
        self.assertGreater(int(returned_unit['version']), int(before_unit['version']))
        return_id = self.latest_undo_id(cleaning_sort.SCAN_KIND_RETURN)
        cleaning_sort.undo_returned(self.sort, self.rental, self.stock, self.desk_conn, self.floor, return_id)
        unit = self.unit_row(item['barcode'])
        loan = self.loan_row(item['loan'])
        self.assertIsNone(loan['returned_date'])
        self.assertEqual(int(unit['unreturned'] or 0), int(before_unit['unreturned'] or 0))
        self.assertGreater(int(unit['version']), int(returned_unit['version']))
        self.assertGreater(int(loan['version']), int(before_loan['version']))
        self.assertEqual(self.deleted_count(), 0)
        with self.assertRaises(ValueError):
            cleaning_sort.undo_returned(self.sort, self.rental, self.stock, self.desk_conn, self.floor, return_id)

        before_delete = self.unit_row(item['barcode'])
        cleaning_sort.mark_deleted(self.sort, self.rental, self.stock, self.desk_conn, self.floor, item['barcode'])
        deleted_unit = self.unit_row(item['barcode'])
        self.assertEqual(int(deleted_unit['deleted'] or 0), 1)
        delete_id = self.latest_undo_id(cleaning_sort.SCAN_KIND_DELETE)
        cleaning_sort.undo_deleted(self.sort, self.rental, self.stock, self.desk_conn, self.floor, delete_id)
        unit = self.unit_row(item['barcode'])
        self.assertEqual(int(unit['deleted'] or 0), int(before_delete['deleted'] or 0))
        self.assertEqual(unit['deleted_at'], before_delete['deleted_at'])
        self.assertGreater(int(unit['version']), int(deleted_unit['version']))
        self.assertEqual(self.deleted_count(), 0)
        with self.assertRaises(ValueError):
            cleaning_sort.undo_deleted(self.sort, self.rental, self.stock, self.desk_conn, self.floor, delete_id)

    def test_later_action_blocks_undo(self):
        item = self.setup_in_use()
        self.set_flag(item['barcode'], '修理中')
        first_id = self.latest_undo_id(cleaning_sort.SCAN_KIND_FACTORY)
        self.set_flag(item['barcode'], '染み抜き')
        with self.assertRaises(ValueError) as later_flag:
            cleaning_sort.undo_factory_flag(self.sort, self.rental, self.stock, self.desk_conn, self.floor, first_id)
        self.assertEqual(str(later_flag.exception), cleaning_sort.LATER_SCAN_ACTION)
        self.assertEqual(cleaning_sort.factory_flag_of(self.sort, item['barcode']), '染み抜き')

        other = self.setup_in_use(barcode='UNIT002')
        self.set_flag(other['barcode'], '修理完了')
        flag_id = self.latest_undo_id(cleaning_sort.SCAN_KIND_FACTORY)
        cleaning_sort.record(self.sort, self.rental, self.stock, self.desk_conn, self.floor, '入荷', other['barcode'])
        with self.assertRaises(ValueError) as later_inbound:
            cleaning_sort.undo_factory_flag(self.sort, self.rental, self.stock, self.desk_conn, self.floor, flag_id)
        self.assertEqual(str(later_inbound.exception), cleaning_sort.LATER_SCAN_ACTION)

        third = self.setup_in_use(barcode='UNIT003')
        cleaning_sort.mark_returned(self.sort, self.rental, self.stock, self.desk_conn, self.floor, third['barcode'])
        return_id = self.latest_undo_id(cleaning_sort.SCAN_KIND_RETURN)
        cleaning_sort.mark_deleted(self.sort, self.rental, self.stock, self.desk_conn, self.floor, third['barcode'])
        with self.assertRaises(ValueError) as later_delete:
            cleaning_sort.undo_returned(self.sort, self.rental, self.stock, self.desk_conn, self.floor, return_id)
        self.assertEqual(str(later_delete.exception), cleaning_sort.LATER_SCAN_ACTION)
        self.assertIsNotNone(self.loan_row(third['loan'])['returned_date'])
        self.assertEqual(int(self.unit_row(third['barcode'])['deleted'] or 0), 1)

    def test_expired_history_is_removed_but_results_remain(self):
        item = self.setup_in_use()
        self.set_flag(item['barcode'], '修理中')
        cleaning_sort.mark_returned(self.sort, self.rental, self.stock, self.desk_conn, self.floor, item['barcode'])
        cleaning_sort.mark_deleted(self.sort, self.rental, self.stock, self.desk_conn, self.floor, item['barcode'])
        old = (datetime.now() - timedelta(days=31)).strftime('%Y-%m-%d %H:%M:%S')
        with sqlite3.connect(self.sort) as conn:
            conn.execute('UPDATE scan_undo SET acted_at=?', (old,))
            conn.execute('UPDATE deleted_records SET acted_at=?', (old,))
            conn.commit()
        self.assertEqual(cleaning_sort.factory_flag_history(self.sort, self.floor)['rows'], [])
        self.assertEqual(cleaning_sort.returned_history(self.sort, self.floor)['rows'], [])
        self.assertEqual(cleaning_sort.deleted_history(self.sort, self.floor)['rows'], [])
        self.assertEqual(self.scan_undo_count(), 0)
        self.assertEqual(cleaning_sort.factory_flag_of(self.sort, item['barcode']), '修理中')
        self.assertTrue(self.flag_row(item['barcode'])['page_set_at'])
        self.assertIsNotNone(self.loan_row(item['loan'])['returned_date'])
        unit = self.unit_row(item['barcode'])
        self.assertEqual(int(unit['deleted'] or 0), 1)
        self.assertTrue(unit['deleted_at'])
        self.assertEqual(self.deleted_count(), 2)
        listed = cleaning_sort.deleted_data(self.sort, self.floor)['rows']
        self.assertEqual(len(listed), 2)

    def test_legacy_history_within_30_days_stays_listed_without_undo_id(self):
        acted = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        with sqlite3.connect(self.sort) as conn:
            conn.execute(
                'INSERT INTO deleted_records(barcode, customer_name, product_name, discarded_on, action, acted_at) '
                "VALUES('OLDRET', '顧客A', '白衣', ?, 'return', ?)",
                (acted[:10], acted),
            )
            conn.commit()
        rows = cleaning_sort.returned_history(self.sort, self.floor)['rows']
        self.assertEqual([row['barcode'] for row in rows], ['OLDRET'])
        self.assertFalse(rows[0].get('id'))
        self.assertEqual(self.deleted_count(), 1)

    def test_pages_keep_existing_cancel_and_backup_covers_sort_db(self):
        source = (ROOT / 'cleaning_sort.py').read_text(encoding='utf-8')
        self.assertIn('def cancel(path, user, record_id):', source)
        backup = (ROOT / 'split_backup.py').read_text(encoding='utf-8')
        self.assertIn("db': 'cleaning_sort.sqlite3'", backup)
        self.assertFalse((ROOT / 'stock-desk' / 'cleaning_sort.py').exists())


if __name__ == '__main__':
    unittest.main()
