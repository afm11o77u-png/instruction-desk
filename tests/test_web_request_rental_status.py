"""WEB依頼の貸与状況APIと、交換了承時の未返却（交換）（ダミーデータのみ）。"""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

import cleaning_sort
import web_request_entries as entries
import web_request_organizations as org
import web_request_rental_status as rental_status
import web_requests
from rental_management import service as rental


class RentalStatusTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.stock = self.root / 'stock.sqlite3'
        self.desk_path = self.root / 'desk.sqlite3'
        self.rental = self.root / 'rental.sqlite3'
        self.sort = self.root / 'cleaning_sort.sqlite3'
        with sqlite3.connect(self.stock) as stock:
            stock.executescript("""
            CREATE TABLE customers(id INTEGER, name TEXT, active INTEGER, kana TEXT DEFAULT '');
            CREATE TABLE products(id INTEGER, code TEXT, name TEXT, color TEXT, active INTEGER, merged_into_id INTEGER, category TEXT);
            CREATE TABLE product_sizes(id INTEGER, product_id INTEGER, label TEXT, sort_order INTEGER);
            CREATE TABLE customer_products(id INTEGER, customer_id INTEGER, product_id INTEGER, embroidery TEXT, active INTEGER);
            INSERT INTO customers(id, name, active) VALUES(1, '顧客A', 1), (2, '顧客B', 1);
            INSERT INTO products VALUES(1, 'A01', '白衣', '白', 1, NULL, '制服'), (2, 'B01', '帽子', '青', 1, NULL, '制服');
            INSERT INTO product_sizes VALUES(1, 1, 'M', 1), (2, 2, 'F', 1);
            INSERT INTO customer_products VALUES(10, 1, 1, '刺繍', 1), (20, 2, 2, '', 1);
            """)
        self.desk = sqlite3.connect(self.desk_path)
        self.desk.row_factory = sqlite3.Row
        self.desk.executescript(
            "CREATE TABLE users(id INTEGER, name TEXT, active INTEGER, role TEXT, manage INTEGER);"
            "INSERT INTO users VALUES(1, '管理者', 1, 'owner', 0);"
            "CREATE TABLE customer_accounts(id INTEGER, customer_id INTEGER, active INTEGER, name TEXT, email TEXT);"
            "INSERT INTO customer_accounts VALUES(10, 1, 1, '顧客A担当', 'a@example.test'), (20, 2, 1, '顧客B担当', 'b@example.test');"
        )
        web_requests.schema(self.desk)
        self.desk.execute('CREATE TABLE orders(id INTEGER PRIMARY KEY, version INTEGER, payload TEXT)')
        self.desk.commit()
        org.save(
            self.desk,
            dict(
                nodes=[
                    dict(id='co1', parent_id=None, kind='company', name='顧客A', customer_id=1),
                    dict(id='site1', parent_id='co1', kind='site', name='本店', customer_id=1),
                    dict(id='site2', parent_id='co1', kind='site', name='支店', customer_id=1),
                    dict(id='co2', parent_id=None, kind='company', name='顧客B', customer_id=2),
                    dict(id='siteb', parent_id='co2', kind='site', name='B店', customer_id=2),
                ],
                staff_scopes=[],
                customer_scopes=[
                    dict(account_id=10, node_ids=['site1'], can_request=True),
                    dict(account_id=20, node_ids=['siteb'], can_request=True),
                ],
            ),
            0,
            {1, 2},
            {1, 2, 3},
            dict(id=1, role='owner', manage=0),
        )
        rental.initialize(self.rental)
        cleaning_sort.initialize(self.sort)
        self.owner = dict(id=1, name='管理者', role='owner', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='顧客A'), dict(id=2, name='顧客B')],
            products=[
                dict(id=1, code='A01', name='白衣', color='白', sizes=['M']),
                dict(id=2, code='B01', name='帽子', color='青', sizes=['F']),
            ],
            handles=[
                dict(id=10, customer_id=1, product_id=1, embroidery='刺繍'),
                dict(id=20, customer_id=2, product_id=2, embroidery=''),
            ],
            sites=[
                dict(id='site1', customer_id=1, name='本店'),
                dict(id='site2', customer_id=1, name='支店'),
                dict(id='siteb', customer_id=2, name='B店'),
            ],
            presets=[],
        )
        self.a = self._issue(1, 10, 'site1', '製造', '山田太郎', 'BC-A-001', 'M', notes='社内メモA')
        self.a2 = self._issue(1, 10, 'site2', '営業', '佐藤花子', 'BC-A-002', 'M')
        self.b = self._issue(2, 20, 'siteb', '販売', '他社次郎', 'BC-B-001', 'F', notes='社内メモB')

    def tearDown(self):
        self.desk.close()
        self.tmp.cleanup()

    def _issue(self, cid, handle, site, dept, name, barcode, size, notes=''):
        save = lambda body: rental.save(self.rental, self.data, self.owner, body)['id']
        contract = save(dict(
            entity='contract', customer_id=cid, name='通常契約', kind='個人レンタル',
            start_date='2026-01-01', end_date='', active=True, service_type='レンタル',
            lines=[dict(customer_product_id=handle, quantity=3)],
        ))
        wearer = save(dict(
            entity='wearer', customer_id=cid, employee_code=barcode, name=name,
            status='在籍', contract_id=contract, site_id=site, department=dept,
            notes=notes, size_notes='内部サイズメモ',
        ))
        unit = save(dict(
            entity='unit', customer_id=cid, barcode=barcode, customer_product_id=handle,
            size=size, status='待機', notes='個体メモ',
        ))
        loan = save(dict(
            entity='loan', action='issue', unit_id=unit, wearer_id=wearer,
            contract_id=contract, issued_date='2026-11-01',
        ))
        return dict(contract=contract, wearer=wearer, unit=unit, loan=loan, barcode=barcode)

    def listing(self, **params):
        return rental_status.listing(
            self.desk, self.stock, self.rental, self.sort, self.owner, params,
        )

    def test_account_scope_hides_other_customers_and_sites(self):
        data = self.listing(customer_id=1, account_id=10)
        names = [w['name'] for w in data['wearers']]
        barcodes = [item['barcode'] for w in data['wearers'] for item in w['items']]
        self.assertEqual(names, ['山田太郎'])
        self.assertEqual(barcodes, ['BC-A-001'])
        self.assertNotIn('佐藤花子', names)
        self.assertNotIn('他社次郎', names)
        self.assertNotIn('BC-B-001', barcodes)
        self.assertTrue(rental_status.public_payload_ok(data))
        blob = json.dumps(data, ensure_ascii=False)
        self.assertNotIn('社内メモ', blob)
        self.assertNotIn('内部サイズメモ', blob)
        self.assertNotIn('個体メモ', blob)
        with self.assertRaises(PermissionError):
            self.listing(customer_id=2, account_id=10)
        with self.assertRaises(PermissionError):
            rental_status.lookup_barcode(
                self.desk, self.stock, self.rental, self.sort, self.owner,
                dict(account_id=10, barcode='BC-B-001'),
            )
        with self.assertRaises(PermissionError):
            rental_status.lookup_barcode(
                self.desk, self.stock, self.rental, self.sort, self.owner,
                dict(account_id=10, barcode='BC-A-002'),
            )

    def test_submit_does_not_mark_exchange_unreturned(self):
        entries.ensure(self.desk)
        created = entries.create(self.desk, self.stock, self.owner, dict(
            customerId=1, nodeId='site1', department='製造', requestType='サイズ交換',
            wearer='山田太郎', items=[dict(
                name='白衣', size='M', old_size='M', qty=1, barcode='BC-A-001',
                customer_product_id=10, product_id=1,
            )],
        ))
        self.assertEqual(created['items'][0]['barcode'], 'BC-A-001')
        listed = self.listing(customer_id=1, account_id=10)
        item = listed['wearers'][0]['items'][0]
        self.assertEqual(item['status'], '貸与中')
        self.assertFalse(item['exchange_unreturned'])
        with sqlite3.connect(self.rental) as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM web_exchange_holds').fetchone()[0], 0)
            loaned = rental.get(self.rental, self.data, dict(entity='summary', customer_id=1))
        self.assertEqual(loaned['loaned'], 2)

    def test_accept_marks_exchange_and_cancel_reverts_without_changing_loan_count(self):
        entries.ensure(self.desk)
        created = entries.create(self.desk, self.stock, self.owner, dict(
            customerId=1, nodeId='site1', department='製造', requestType='サイズ交換',
            wearer='山田太郎', items=[dict(
                name='白衣', size='M', old_size='M', qty=1, barcode='BC-A-001',
                customer_product_id=10, product_id=1,
            )],
        ))
        before = rental.get(self.rental, self.data, dict(entity='summary', customer_id=1))
        accepted = entries.set_status(
            self.desk, self.stock, self.owner,
            dict(id=created['id'], status='受付済み'),
            rental_path=self.rental,
        )
        self.assertEqual(accepted['status'], '受付済み')
        listed = self.listing(customer_id=1, account_id=10)
        item = listed['wearers'][0]['items'][0]
        self.assertEqual(item['status'], '未返却（交換）')
        self.assertTrue(item['exchange_unreturned'])
        self.assertEqual(listed['loan_count'], 1)
        after = rental.get(self.rental, self.data, dict(entity='summary', customer_id=1))
        self.assertEqual(after['loaned'], before['loaned'])
        with sqlite3.connect(self.rental) as conn:
            conn.row_factory = sqlite3.Row
            unit = dict(conn.execute('SELECT unreturned FROM units WHERE barcode=?', ('BC-A-001',)).fetchone())
            hold = dict(conn.execute('SELECT * FROM web_exchange_holds WHERE barcode=?', ('BC-A-001',)).fetchone())
            loan = dict(conn.execute('SELECT returned_date FROM loans WHERE id=?', (self.a['loan'],)).fetchone())
        self.assertEqual(unit['unreturned'], 0)
        self.assertIsNone(loan['returned_date'])
        self.assertEqual(hold['accepted_by'], '管理者')
        self.assertTrue(hold['accepted_at'])
        entries.set_status(
            self.desk, self.stock, self.owner,
            dict(id=created['id'], status='差し戻し', reason='内容を確認してください'),
            rental_path=self.rental,
        )
        reverted = self.listing(customer_id=1, account_id=10)
        self.assertEqual(reverted['wearers'][0]['items'][0]['status'], '貸与中')
        with sqlite3.connect(self.rental) as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM web_exchange_holds').fetchone()[0], 0)

    def test_inbound_returns_exchange_hold(self):
        entries.ensure(self.desk)
        created = entries.create(self.desk, self.stock, self.owner, dict(
            customerId=1, nodeId='site1', department='製造', requestType='サイズ交換',
            wearer='山田太郎', items=[dict(
                name='白衣', size='M', old_size='M', qty=1, barcode='BC-A-001',
                customer_product_id=10, product_id=1,
            )],
        ))
        entries.set_status(
            self.desk, self.stock, self.owner,
            dict(id=created['id'], status='受付済み'),
            rental_path=self.rental,
        )
        floor = dict(id=2, name='現場担当', role='floor', manage=0, must_change=0)
        inbound = cleaning_sort.record(self.sort, self.rental, self.stock, self.desk, floor, '入荷', 'BC-A-001')
        self.assertEqual(inbound['direction'], '入荷')
        self.assertEqual(inbound['barcode'], 'BC-A-001')
        self.assertTrue(inbound.get('stored', True))
        history = cleaning_sort.history(self.sort)
        inbound_rows = [row for row in history['rows'] if row['direction'] == '入荷' and row['barcode'] == 'BC-A-001']
        self.assertEqual(len(inbound_rows), 1)
        self.assertEqual(history['unconfirmed_inbound'], 1)
        with sqlite3.connect(self.rental) as conn:
            conn.row_factory = sqlite3.Row
            loan = dict(conn.execute('SELECT returned_date FROM loans WHERE id=?', (self.a['loan'],)).fetchone())
            holds = conn.execute('SELECT count(*) FROM web_exchange_holds WHERE barcode=?', ('BC-A-001',)).fetchone()[0]
        self.assertTrue(loan['returned_date'])
        self.assertEqual(holds, 0)
        listed = self.listing(customer_id=1, account_id=10)
        self.assertEqual(listed['wearers'], [])
        rental.save(self.rental, self.data, self.owner, dict(
            entity='loan', action='issue', unit_id=self.a['unit'], wearer_id=self.a['wearer'],
            contract_id=self.a['contract'], issued_date='2026-12-01',
        ))
        again = self.listing(customer_id=1, account_id=10)
        self.assertNotEqual(again['wearers'][0]['items'][0]['status'], '未返却（交換）')
        self.assertFalse(again['wearers'][0]['items'][0]['exchange_unreturned'])

    def test_overlapping_holds_survive_later_reject(self):
        entries.ensure(self.desk)
        first = entries.create(self.desk, self.stock, self.owner, dict(
            customerId=1, nodeId='site1', department='製造', requestType='サイズ交換',
            wearer='山田太郎', items=[dict(
                name='白衣', size='M', old_size='M', qty=1, barcode='BC-A-001',
                customer_product_id=10, product_id=1,
            )],
        ))
        second = entries.create(self.desk, self.stock, self.owner, dict(
            customerId=1, nodeId='site1', department='製造', requestType='サイズ交換',
            wearer='山田太郎', items=[dict(
                name='白衣', size='M', old_size='M', qty=1, barcode='BC-A-001',
                customer_product_id=10, product_id=1,
            )],
        ))
        entries.set_status(self.desk, self.stock, self.owner, dict(id=first['id'], status='受付済み'), rental_path=self.rental)
        entries.set_status(self.desk, self.stock, self.owner, dict(id=second['id'], status='受付済み'), rental_path=self.rental)
        entries.set_status(
            self.desk, self.stock, self.owner,
            dict(id=second['id'], status='差し戻し', reason='後の依頼を戻す'),
            rental_path=self.rental,
        )
        listed = self.listing(customer_id=1, account_id=10)
        self.assertEqual(listed['wearers'][0]['items'][0]['status'], '未返却（交換）')
        with sqlite3.connect(self.rental) as conn:
            rows = list(conn.execute('SELECT request_id FROM web_exchange_holds WHERE barcode=?', ('BC-A-001',)))
        self.assertEqual([r[0] for r in rows], [first['id']])

    def test_empty_site_hidden_from_site_limited_account(self):
        save = lambda body: rental.save(self.rental, self.data, self.owner, body)['id']
        wearer = save(dict(
            entity='wearer', customer_id=1, employee_code='NOSITE', name='拠点なし',
            status='在籍', contract_id=self.a['contract'], department='製造',
        ))
        unit = save(dict(
            entity='unit', customer_id=1, barcode='BC-A-NOSITE', customer_product_id=10,
            size='M', status='待機',
        ))
        save(dict(
            entity='loan', action='issue', unit_id=unit, wearer_id=wearer,
            contract_id=self.a['contract'], issued_date='2026-11-01',
        ))
        limited = self.listing(customer_id=1, account_id=10)
        self.assertNotIn('拠点なし', [w['name'] for w in limited['wearers']])
        company = self.listing(customer_id=1)
        self.assertIn('拠点なし', [w['name'] for w in company['wearers']])

    def test_site_mismatch_skips_hold_and_warns(self):
        entries.ensure(self.desk)
        created = entries.create(self.desk, self.stock, self.owner, dict(
            customerId=1, nodeId='site1', department='製造', requestType='サイズ交換',
            wearer='佐藤花子', items=[dict(
                name='白衣', size='M', old_size='M', qty=1, barcode='BC-A-002',
                customer_product_id=10, product_id=1,
            )],
        ))
        accepted = entries.set_status(
            self.desk, self.stock, self.owner,
            dict(id=created['id'], status='受付済み'),
            rental_path=self.rental,
        )
        self.assertEqual(accepted['status'], '受付済み')
        self.assertTrue(accepted.get('exchangeHoldWarnings'))
        self.assertIn('拠点と一致しない', accepted['exchangeHoldWarnings'][0])
        with sqlite3.connect(self.rental) as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM web_exchange_holds').fetchone()[0], 0)
        listed = self.listing(customer_id=1)
        item = next(i for w in listed['wearers'] for i in w['items'] if i['barcode'] == 'BC-A-002')
        self.assertEqual(item['status'], '貸与中')

    def test_company_request_warns_when_wearer_has_site(self):
        entries.ensure(self.desk)
        created = entries.create(self.desk, self.stock, self.owner, dict(
            customerId=1, department='製造', requestType='サイズ交換',
            wearer='山田太郎', items=[dict(
                name='白衣', size='M', old_size='M', qty=1, barcode='BC-A-001',
                customer_product_id=10, product_id=1,
            )],
        ))
        accepted = entries.set_status(
            self.desk, self.stock, self.owner,
            dict(id=created['id'], status='受付済み'),
            rental_path=self.rental,
        )
        self.assertEqual(accepted['status'], '受付済み')
        self.assertTrue(accepted.get('exchangeHoldWarnings'))
        with sqlite3.connect(self.rental) as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM web_exchange_holds').fetchone()[0], 0)

        save = lambda body: rental.save(self.rental, self.data, self.owner, body)['id']
        wearer = save(dict(
            entity='wearer', customer_id=1, employee_code='NOSITE2', name='拠点なし2',
            status='在籍', contract_id=self.a['contract'], department='製造',
        ))
        unit = save(dict(
            entity='unit', customer_id=1, barcode='BC-A-NOSITE2', customer_product_id=10,
            size='M', status='待機',
        ))
        save(dict(
            entity='loan', action='issue', unit_id=unit, wearer_id=wearer,
            contract_id=self.a['contract'], issued_date='2026-11-01',
        ))
        company_ok = entries.create(self.desk, self.stock, self.owner, dict(
            customerId=1, department='製造', requestType='サイズ交換',
            wearer='拠点なし2', items=[dict(
                name='白衣', size='M', old_size='M', qty=1, barcode='BC-A-NOSITE2',
                customer_product_id=10, product_id=1,
            )],
        ))
        ok = entries.set_status(
            self.desk, self.stock, self.owner,
            dict(id=company_ok['id'], status='受付済み'),
            rental_path=self.rental,
        )
        self.assertFalse(ok.get('exchangeHoldWarnings'))
        with sqlite3.connect(self.rental) as conn:
            hold = conn.execute('SELECT request_id FROM web_exchange_holds WHERE barcode=?', ('BC-A-NOSITE2',)).fetchone()
        self.assertEqual(hold[0], company_ok['id'])

    def test_exchange_after_inbound_can_be_cancelled(self):
        entries.ensure(self.desk)
        created = entries.create(self.desk, self.stock, self.owner, dict(
            customerId=1, nodeId='site1', department='製造', requestType='サイズ交換',
            wearer='山田太郎', items=[dict(
                name='白衣', size='M', old_size='M', qty=1, barcode='BC-A-001',
                customer_product_id=10, product_id=1,
            )],
        ))
        entries.set_status(
            self.desk, self.stock, self.owner,
            dict(id=created['id'], status='受付済み'),
            rental_path=self.rental,
        )
        floor = dict(id=2, name='現場担当', role='floor', manage=0, must_change=0)
        cleaning_sort.record(self.sort, self.rental, self.stock, self.desk, floor, '入荷', 'BC-A-001')
        pending = cleaning_sort.accept_exchange(
            self.sort, self.rental, self.stock, self.desk, floor, 'BC-A-001', '入荷',
        )
        with sqlite3.connect(self.sort) as conn:
            conn.row_factory = sqlite3.Row
            row = dict(conn.execute('SELECT loan_version_after FROM exchanges WHERE id=?', (pending['id'],)).fetchone())
        self.assertIsNotNone(row['loan_version_after'])
        cleaning_sort.cancel_exchange(self.sort, self.rental, floor, pending['id'])
        with sqlite3.connect(self.sort) as conn:
            cancelled = conn.execute('SELECT cancelled FROM exchanges WHERE id=?', (pending['id'],)).fetchone()[0]
        self.assertEqual(int(cancelled), 1)


class RentalStatusWiringTest(unittest.TestCase):
    def test_assets_and_approval_timing(self):
        root = Path(__file__).resolve().parents[1]
        html = (root / 'request-web.html').read_text(encoding='utf-8')
        js = (root / 'request-web.js').read_text(encoding='utf-8')
        status_js = (root / 'request-web-rental-status.js').read_text(encoding='utf-8')
        server = (root / 'server.py').read_text(encoding='utf-8')
        entries_py = (root / 'web_request_entries.py').read_text(encoding='utf-8')
        self.assertIn('data-tab="rental-status"', html)
        self.assertIn('id="rental-status"', html)
        self.assertIn('request-web-rental-status.js?v=20270102_customer_login', html)
        self.assertIn('/api/web-request/rental-status', server)
        self.assertIn('rental_path', entries_py)
        self.assertNotIn('apply_holds_for_request', entries_py.split('def create')[1].split('def set_status')[0])
        self.assertIn('sync_holds_on_status', entries_py)
        self.assertIn('data-rental-exchange', status_js)
        self.assertIn('サイズ交換', status_js)
        self.assertIn('barcode-pick-input', status_js)
        self.assertIn("'rental-status'", js)


if __name__ == '__main__':
    unittest.main()
