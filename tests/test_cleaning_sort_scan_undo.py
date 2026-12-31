"""クリーニング仕分け: 工場フラグ・返却・削除の取り消しと履歴絞り込み（ダミーデータのみ）。"""
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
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
            INSERT INTO customers(id, name, active) VALUES(2, '顧客B', 1);
            INSERT INTO products VALUES(1, 'A01', '白衣', '白', 1, NULL, '制服');
            INSERT INTO product_sizes VALUES(1, 1, 'M', 1);
            INSERT INTO customer_products VALUES(10, 1, 1, '刺繍', 1);
            INSERT INTO customer_products VALUES(20, 2, 1, '', 1);
            """)
        self.desk_conn = sqlite3.connect(self.desk)
        self.desk_conn.row_factory = sqlite3.Row
        web_requests.schema(self.desk_conn)
        self.desk_conn.commit()
        self.owner = dict(id=1, name='検証者', role='owner', manage=0, must_change=0)
        self.floor = dict(id=2, name='現場担当', role='floor', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='顧客A'), dict(id=2, name='顧客B')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[
                dict(id=10, customer_id=1, product_id=1, embroidery='刺繍'),
                dict(id=20, customer_id=2, product_id=1, embroidery=''),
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

    def setup_in_use(self, barcode='UNIT001', customer_id=1, handle_id=10, site_id='site1', wearer_name='着用者A', employee_code='EMP01'):
        contract = self.save(dict(entity='contract', customer_id=customer_id, name='通常契約', kind='個人レンタル', start_date='2026-01-01', end_date='', active=True, service_type='レンタル', lines=[dict(customer_product_id=handle_id, quantity=3)]))
        wearer = self.save(dict(entity='wearer', customer_id=customer_id, employee_code=employee_code, name=wearer_name, status='在籍', contract_id=contract, site_id=site_id, department=''))
        unit = self.save(dict(entity='unit', customer_id=customer_id, barcode=barcode, customer_product_id=handle_id, size='M', status='待機'))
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

    def history_id(self, kind, barcode):
        with sqlite3.connect(self.sort) as conn:
            row = conn.execute(
                'SELECT id FROM scan_undo WHERE kind=? AND barcode=? ORDER BY id DESC LIMIT 1',
                (kind, barcode),
            ).fetchone()
        return row[0]

    def insert_history(self, kind, barcode, acted_at, customer_id=1, customer_name='顧客A'):
        with sqlite3.connect(self.sort) as conn:
            conn.execute(
                'INSERT INTO scan_undo(kind,barcode,acted_at,customer_id,customer_name,product_name,size,inseam_cm,discarded_on,factory_flag,before_json) '
                'VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                (kind, barcode, acted_at, customer_id, customer_name, '白衣', 'M', '76', acted_at[:10], '修理中' if kind == 'factory' else '', '{}'),
            )
            conn.commit()

    def test_pages_keep_history_and_drop_deleted_data_page(self):
        pages = {
            'factory-flags.html': '設定した工場フラグ',
            'cleaning-sort-returns.html': '返却済にしたバーコード',
            'cleaning-sort-barcode-delete.html': '削除の印を付けたバーコード',
        }
        for name, title in pages.items():
            html = (ROOT / name).read_text(encoding='utf-8')
            self.assertIn(title, html)
            self.assertIn('id="cs-history-from"', html)
            self.assertIn('id="cs-history-to"', html)
            self.assertIn('id="cs-history-customer-pick"', html)
            self.assertIn('id="cs-customer-popup"', html)
            self.assertIn('id="cs-history-more"', html)
            self.assertIn('＋200件', html)
            self.assertNotIn('削除したデータ', html)
            self.assertNotIn('30日を過ぎたら', html)
            self.assertNotIn('30日を過ぎた記録は一覧から消え', html)
        delete_html = (ROOT / 'cleaning-sort-barcode-delete.html').read_text(encoding='utf-8')
        for label in ('バーコード番号', '顧客名', '商品名', 'サイズ', '総丈', '廃棄日'):
            self.assertIn(label, delete_html)
        self.assertFalse((ROOT / 'cleaning-sort-deleted-data.html').exists())
        self.assertFalse((ROOT / 'cleaning-sort-deleted-data.js').exists())
        source = (ROOT / 'cleaning_sort.py').read_text(encoding='utf-8') + (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertNotIn('30日を過ぎ', source)
        self.assertNotIn('purge_scan', source)
        self.assertNotIn('/api/cleaning-sort/deleted-data', (ROOT / 'server.py').read_text(encoding='utf-8'))

    def test_undo_restores_factory_return_and_delete(self):
        item = self.setup_in_use()
        cleaning_sort.factory_flag_set(self.sort, self.rental, self.stock, self.desk_conn, self.floor, item['barcode'], '修理中')
        factory_id = self.history_id('factory', item['barcode'])
        self.assertEqual(cleaning_sort.factory_flag_of(self.sort, item['barcode']), '修理中')
        cleaning_sort.undo_scan_action(self.sort, self.rental, self.floor, 'factory', factory_id)
        self.assertEqual(cleaning_sort.factory_flag_of(self.sort, item['barcode']), '履歴無し')
        self.assertTrue(cleaning_sort.factory_flag_history(self.sort, self.floor)['rows'][0]['undone'])

        cleaning_sort.mark_returned(self.sort, self.rental, self.stock, self.desk_conn, self.floor, item['barcode'])
        self.assertEqual(int(self.unit_row(item['barcode'])['unreturned'] or 0), 0)
        self.assertTrue(self.loan_row(item['loan'])['returned_date'])
        return_id = self.history_id('return', item['barcode'])
        cleaning_sort.undo_scan_action(self.sort, self.rental, self.floor, 'return', return_id)
        self.assertEqual(int(self.unit_row(item['barcode'])['unreturned'] or 0), 0)
        self.assertIsNone(self.loan_row(item['loan'])['returned_date'])

        cleaning_sort.mark_deleted(self.sort, self.rental, self.stock, self.desk_conn, self.floor, item['barcode'])
        deleted = cleaning_sort.deleted_history(self.sort, self.floor)['rows'][0]
        self.assertEqual(deleted['barcode'], item['barcode'])
        self.assertEqual(deleted['customer_name'], '顧客A')
        self.assertEqual(deleted['product_name'], '白衣')
        self.assertEqual(deleted['size'], 'M')
        self.assertTrue(deleted['discarded_on'])
        self.assertEqual(int(self.unit_row(item['barcode'])['deleted'] or 0), 1)
        cleaning_sort.undo_scan_action(self.sort, self.rental, self.floor, 'delete', deleted['id'])
        self.assertEqual(int(self.unit_row(item['barcode'])['deleted'] or 0), 0)
        self.assertTrue(cleaning_sort.deleted_history(self.sort, self.floor)['rows'][0]['undone'])
        with sqlite3.connect(self.sort) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM deleted_records WHERE action=?', ('delete',)).fetchone()[0], 0)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM scan_undo WHERE kind=?', ('delete',)).fetchone()[0], 1)

    def test_later_action_blocks_undo_and_second_undo_fails(self):
        item = self.setup_in_use()
        cleaning_sort.mark_returned(self.sort, self.rental, self.stock, self.desk_conn, self.floor, item['barcode'])
        return_id = self.history_id('return', item['barcode'])
        cleaning_sort.mark_deleted(self.sort, self.rental, self.stock, self.desk_conn, self.floor, item['barcode'])
        with self.assertRaises(ValueError) as blocked:
            cleaning_sort.undo_scan_action(self.sort, self.rental, self.floor, 'return', return_id)
        self.assertEqual(str(blocked.exception), cleaning_sort.LATER_ACTION)
        self.assertEqual(int(self.unit_row(item['barcode'])['deleted'] or 0), 1)

        other = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02')
        cleaning_sort.factory_flag_set(self.sort, self.rental, self.stock, self.desk_conn, self.floor, other['barcode'], '修理中')
        factory_id = self.history_id('factory', other['barcode'])
        cleaning_sort.undo_scan_action(self.sort, self.rental, self.floor, 'factory', factory_id)
        with self.assertRaises(ValueError) as missing:
            cleaning_sort.undo_scan_action(self.sort, self.rental, self.floor, 'factory', factory_id)
        self.assertEqual(str(missing.exception), cleaning_sort.UNDO_MISSING)

    def test_old_history_stays_without_cleanup(self):
        old = (date.today() - timedelta(days=40)).isoformat() + ' 10:00:00'
        self.insert_history('return', 'OLD001', old)
        cleaning_sort.initialize(self.sort)
        rows = cleaning_sort.returned_history(self.sort, self.floor)['rows']
        self.assertEqual([row['barcode'] for row in rows], ['OLD001'])
        self.assertEqual(rows[0]['returned_at'], old)
        with sqlite3.connect(self.sort) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM scan_undo WHERE barcode=?', ('OLD001',)).fetchone()[0], 1)

    def test_history_filters_and_pages_on_server(self):
        self.insert_history('return', 'UNIT001', '2026-12-10 10:00:00', 1, '顧客A')
        self.insert_history('return', 'UNITB01', '2026-12-11 10:00:00', 2, '顧客B')
        self.insert_history('return', 'UNITNOV', '2026-11-20 10:00:00', 1, '顧客A')
        all_rows = cleaning_sort.returned_history(self.sort, self.floor, stock_path=self.stock)['rows']
        self.assertEqual([row['barcode'] for row in all_rows], ['UNITB01', 'UNIT001', 'UNITNOV'])
        from_only = cleaning_sort.returned_history(self.sort, self.floor, date_from='2026-12-01', stock_path=self.stock)['rows']
        self.assertEqual([row['barcode'] for row in from_only], ['UNITB01', 'UNIT001'])
        to_only = cleaning_sort.returned_history(self.sort, self.floor, date_to='2026-11-30', stock_path=self.stock)['rows']
        self.assertEqual([row['barcode'] for row in to_only], ['UNITNOV'])
        customer_b = cleaning_sort.returned_history(self.sort, self.floor, customer_id=2, stock_path=self.stock)['rows']
        self.assertEqual([row['barcode'] for row in customer_b], ['UNITB01'])
        with self.assertRaises(ValueError) as missing:
            cleaning_sort.returned_history(self.sort, self.floor, customer_id=99, stock_path=self.stock)
        self.assertEqual(str(missing.exception), '顧客を確認してください。')

        self.insert_history('delete', 'DEL001', '2026-12-12 09:00:00')
        deleted = cleaning_sort.deleted_history(self.sort, self.floor, date_from='2026-12-01', customer_id=1, stock_path=self.stock)['rows']
        self.assertEqual(deleted[0]['barcode'], 'DEL001')
        self.assertEqual(deleted[0]['inseam_cm'], '76')
        self.assertEqual(deleted[0]['discarded_on'], '2026-12-12')

        self.insert_history('factory', 'FAC001', '2026-12-13 08:00:00')
        factory = cleaning_sort.factory_flag_history(self.sort, self.floor, date_from='2026-12-13', date_to='2026-12-13', stock_path=self.stock)['rows']
        self.assertEqual([row['barcode'] for row in factory], ['FAC001'])

        for index in range(201):
            self.insert_history('return', f'PAGE{index:03d}', f'2026-12-20 10:{index // 60:02d}:{index % 60:02d}')
        first = cleaning_sort.returned_history(self.sort, self.floor, date_from='2026-12-20', date_to='2026-12-20', stock_path=self.stock)
        self.assertEqual(len(first['rows']), 200)
        self.assertTrue(first['has_more'])
        second = cleaning_sort.returned_history(self.sort, self.floor, date_from='2026-12-20', date_to='2026-12-20', offset=200, stock_path=self.stock)
        self.assertEqual(len(second['rows']), 1)
        self.assertFalse(second['has_more'])
        self.assertEqual(second['rows'][0]['barcode'], 'PAGE000')


if __name__ == '__main__':
    unittest.main()
