"""工場フラグ: バーコードごとの工場作業状態（ダミーデータのみ）。"""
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
STATES = (
    '工場入荷',
    '染み抜き',
    '染み抜き完了',
    '修理中',
    '修理完了',
    '破損交換',
    '履歴無し',
    '客先',
)


class FactoryFlagsTest(unittest.TestCase):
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

    def setup_in_use(self, barcode='UNIT001', wearer_name='着用者A', employee_code='EMP01', customer_id=1, handle=10, site_id='site1', service_type='レンタル'):
        contract = self.save(dict(entity='contract', customer_id=customer_id, name='通常契約', kind='個人レンタル', start_date='2026-01-01', end_date='', active=True, service_type=service_type, lines=[dict(customer_product_id=handle, quantity=3)]))
        wearer = self.save(dict(entity='wearer', customer_id=customer_id, employee_code=employee_code, name=wearer_name, status='在籍', contract_id=contract, site_id=site_id, department=''))
        unit = self.save(dict(entity='unit', customer_id=customer_id, barcode=barcode, customer_product_id=handle, size='M', status='待機'))
        action = 'assign' if service_type in ('CL', 'クリーニングのみ') else 'issue'
        loan = self.save(dict(entity='loan', action=action, unit_id=unit, wearer_id=wearer, contract_id=contract, issued_date='2026-11-01'))
        return dict(contract=contract, wearer=wearer, unit=unit, loan=loan, barcode=barcode)

    def record(self, direction, barcode, user=None):
        return cleaning_sort.record(self.sort, self.rental, self.stock, self.desk_conn, user or self.floor, direction, barcode)

    def flag(self, barcode):
        return cleaning_sort.factory_flag_of(self.sort, barcode)

    def lookup(self, barcode):
        return cleaning_sort.factory_flag_lookup(self.sort, self.rental, self.stock, self.desk_conn, self.floor, barcode)

    def listed(self):
        return cleaning_sort.factory_flag_list(self.sort, self.rental, self.stock, self.desk_conn, self.floor)

    def set_flag(self, barcode, status):
        return cleaning_sort.factory_flag_set(self.sort, self.rental, self.stock, self.desk_conn, self.floor, barcode, status)

    def test_unset_barcode_is_no_history(self):
        item = self.setup_in_use()
        self.assertEqual(self.flag(item['barcode']), '履歴無し')
        found = self.lookup(item['barcode'])
        self.assertEqual(found['factory_flag'], '履歴無し')
        self.assertEqual(found['product_name'], '白衣')
        self.assertNotIn('customer_name', found)
        listed = self.listed()
        self.assertEqual(listed['rows'], [])
        self.assertEqual(listed['states'], list(STATES))

    def test_new_inbound_sets_factory_inbound(self):
        item = self.setup_in_use()
        inbound = self.record('入荷', item['barcode'])
        self.assertTrue(inbound['stored'])
        self.assertEqual(self.flag(item['barcode']), '工場入荷')
        self.assertEqual(cleaning_sort.factory_flag_before(self.sort, inbound['id']), '履歴無し')
        self.assertEqual(self.listed()['rows'], [])
        self.set_flag(item['barcode'], '工場入荷')
        listed = self.listed()
        self.assertEqual([row['barcode'] for row in listed['rows']], ['UNIT001'])
        self.assertEqual(listed['rows'][0]['factory_flag'], '工場入荷')
        self.assertEqual(listed['rows'][0]['product_name'], '白衣')
        self.assertEqual(listed['rows'][0]['customer_name'], '顧客A')
        self.assertEqual(listed['rows'][0]['site_name'], '札幌店')
        self.assertEqual(listed['rows'][0]['department'], '')
        self.assertEqual(listed['rows'][0]['wearer_name'], '着用者A')
        self.assertEqual(listed['rows'][0]['size'], 'M')

    def test_new_outbound_sets_customer(self):
        item = self.setup_in_use()
        self.record('入荷', item['barcode'])
        outbound = self.record('出荷', item['barcode'])
        self.assertTrue(outbound['stored'])
        self.assertEqual(self.flag(item['barcode']), '客先')
        self.assertEqual(cleaning_sort.factory_flag_before(self.sort, outbound['id']), '工場入荷')

    def test_duplicate_and_rejected_scans_do_not_change_flag(self):
        item = self.setup_in_use()
        other = self.setup_in_use(barcode='UNITB01', wearer_name='着用者D', employee_code='EMP04', customer_id=2, handle=20, site_id='site2')
        blocked = self.setup_in_use(barcode='UNIT009', wearer_name='着用者E', employee_code='EMP05')
        inbound = self.record('入荷', item['barcode'])
        self.assertEqual(self.flag(item['barcode']), '工場入荷')
        again = self.record('入荷', item['barcode'])
        self.assertTrue(again['duplicate'])
        self.assertFalse(again['stored'])
        self.assertEqual(self.flag(item['barcode']), '工場入荷')
        self.assertEqual(cleaning_sort.factory_flag_before(self.sort, inbound['id']), '履歴無し')

        with self.assertRaises(ValueError) as missing:
            self.record('入荷', 'NO-SUCH')
        self.assertEqual(str(missing.exception), cleaning_sort.NOT_FOUND)

        with self.assertRaises(ValueError) as ranged:
            self.record('入荷', other['barcode'])
        self.assertEqual(str(ranged.exception), cleaning_sort.RANGE_MISMATCH)
        self.assertEqual(self.flag(other['barcode']), '履歴無し')
        self.assertNotIn('UNITB01', [row['barcode'] for row in self.listed()['rows']])

        rental.save(self.rental, self.data, self.owner, dict(entity='loan', action='mark_unreturned', id=blocked['loan'], version=1))
        with self.assertRaises(ValueError) as unreturned:
            self.record('入荷', blocked['barcode'])
        self.assertEqual(str(unreturned.exception), cleaning_sort.PULL_OR_DISCARD)
        self.assertEqual(self.flag(blocked['barcode']), '履歴無し')

        returned = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02')
        loan = rental.get(self.rental, self.data, dict(entity='loans', id=returned['loan']))['rows'][0]
        rental.save(self.rental, self.data, self.owner, dict(entity='loan', action='return', id=returned['loan'], version=loan['version'], returned_date='2026-11-11'))
        with self.assertRaises(ValueError) as returned_err:
            self.record('出荷', returned['barcode'])
        self.assertIn(cleaning_sort.RETURNED, str(returned_err.exception))
        self.assertEqual(self.flag(returned['barcode']), '履歴無し')

        relabel = self.setup_in_use(barcode='UNIT003', wearer_name='着用者C', employee_code='EMP03')
        with sqlite3.connect(self.rental) as conn:
            conn.execute('UPDATE units SET relabel_needed=1 WHERE id=?', (relabel['unit'],))
            conn.commit()
        with self.assertRaises(ValueError) as relabel_err:
            self.record('入荷', relabel['barcode'])
        self.assertIn(cleaning_sort.RELABEL, str(relabel_err.exception))
        self.assertEqual(self.flag(relabel['barcode']), '履歴無し')

    def test_group_inbound_only_updates_recorded_barcodes(self):
        first = self.setup_in_use(barcode='UNIT001', service_type='レンタル')
        same = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02', service_type='レンタル')
        other = self.setup_in_use(barcode='UNITB01', wearer_name='着用者D', employee_code='EMP04', customer_id=2, handle=20, site_id='site2', service_type='レンタル')
        cleaning_sort.start_group_inbound(self.sort, self.floor)
        self.record('入荷', first['barcode'])
        self.record('入荷', same['barcode'])
        with self.assertRaises(ValueError) as err:
            self.record('入荷', other['barcode'])
        self.assertEqual(str(err.exception), cleaning_sort.RANGE_MISMATCH)
        self.assertEqual(self.flag(first['barcode']), '工場入荷')
        self.assertEqual(self.flag(same['barcode']), '工場入荷')
        self.assertEqual(self.flag(other['barcode']), '履歴無し')
        self.assertEqual(self.listed()['rows'], [])

    def page_set_at(self, barcode):
        with sqlite3.connect(self.sort) as c:
            return c.execute('SELECT page_set_at FROM factory_flags WHERE barcode=?', (barcode,)).fetchone()[0]

    def test_backfilled_rows_are_not_listed(self):
        item = self.setup_in_use()
        now = '2026-01-01T00:00:00'
        with sqlite3.connect(self.rental) as c:
            c.execute(
                'INSERT INTO unit_legacy(unit_id,payload,created_at,updated_at) VALUES(?,?,?,?)',
                (item['unit'], json.dumps({'状態フラグ': '5'}, ensure_ascii=False), now, now),
            )
        self.assertEqual(cleaning_sort.backfill_factory_flags_from_legacy(self.sort, self.rental), 1)
        self.assertIsNone(self.page_set_at(item['barcode']))
        listed = self.listed()
        self.assertEqual(listed['rows'], [])
        self.assertEqual(listed['groups']['修理中'], [])
        self.assertEqual(self.lookup(item['barcode'])['factory_flag'], '修理中')

    def test_other_writes_keep_page_set_at(self):
        item = self.setup_in_use()
        with patch.object(cleaning_sort, '_now', return_value='2026-01-02 03:04:05'):
            self.set_flag(item['barcode'], '修理中')
        self.assertEqual(self.page_set_at(item['barcode']), '2026-01-02 03:04:05')
        inbound = self.record('入荷', item['barcode'])
        self.assertEqual(self.flag(item['barcode']), '工場入荷')
        self.assertEqual(self.page_set_at(item['barcode']), '2026-01-02 03:04:05')
        cleaning_sort.cancel(self.sort, self.floor, inbound['id'])
        self.assertEqual(self.flag(item['barcode']), '修理中')
        self.assertEqual(self.page_set_at(item['barcode']), '2026-01-02 03:04:05')
        self.assertEqual(self.listed()['rows'][0]['factory_flag'], '修理中')

    def test_existing_db_gets_page_set_at_column(self):
        old = self.root / 'old_sort.sqlite3'
        with sqlite3.connect(old) as c:
            c.execute(
                "CREATE TABLE factory_flags(barcode TEXT PRIMARY KEY, status TEXT NOT NULL, "
                "product_name TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL DEFAULT '')"
            )
            c.execute("INSERT INTO factory_flags VALUES('UNIT001', '修理中', '白衣', '2026-01-01 00:00:00')")
        cleaning_sort.initialize(old)
        cleaning_sort.initialize(old)
        with sqlite3.connect(old) as c:
            self.assertEqual(c.execute('SELECT status, page_set_at FROM factory_flags').fetchall(), [('修理中', None)])
        self.assertEqual(cleaning_sort.factory_flag_list(old)['rows'], [])

    def test_manual_set_accepts_any_of_eight_states(self):
        item = self.setup_in_use()
        for status in STATES:
            saved = self.set_flag(item['barcode'], status)
            self.assertEqual(saved['factory_flag'], status)
            self.assertEqual(self.flag(item['barcode']), status)
        with self.assertRaises(ValueError) as err:
            self.set_flag(item['barcode'], '別の状態')
        self.assertEqual(str(err.exception), cleaning_sort.INVALID_FACTORY_FLAG)
        self.assertEqual(self.flag(item['barcode']), '客先')

    def test_manual_set_does_not_overwrite_saved_previous_state(self):
        item = self.setup_in_use()
        inbound = self.record('入荷', item['barcode'])
        self.set_flag(item['barcode'], '染み抜き')
        self.assertEqual(cleaning_sort.factory_flag_before(self.sort, inbound['id']), '履歴無し')
        self.assertEqual(self.flag(item['barcode']), '染み抜き')

    def test_cancel_inbound_restores_previous_or_no_history(self):
        item = self.setup_in_use()
        inbound = self.record('入荷', item['barcode'])
        cleaning_sort.cancel(self.sort, self.floor, inbound['id'])
        self.assertEqual(self.flag(item['barcode']), '履歴無し')

        self.set_flag(item['barcode'], '修理完了')
        inbound = self.record('入荷', item['barcode'])
        self.assertEqual(cleaning_sort.factory_flag_before(self.sort, inbound['id']), '修理完了')
        cleaning_sort.cancel(self.sort, self.floor, inbound['id'])
        self.assertEqual(self.flag(item['barcode']), '修理完了')

    def test_cancel_outbound_restores_previous_state(self):
        item = self.setup_in_use()
        self.record('入荷', item['barcode'])
        self.set_flag(item['barcode'], '修理中')
        outbound = self.record('出荷', item['barcode'])
        self.assertEqual(self.flag(item['barcode']), '客先')
        self.assertEqual(cleaning_sort.factory_flag_before(self.sort, outbound['id']), '修理中')
        cleaning_sort.cancel(self.sort, self.floor, outbound['id'])
        self.assertEqual(self.flag(item['barcode']), '修理中')

    def test_cancel_inbound_after_manual_change_keeps_manual_state(self):
        item = self.setup_in_use()
        inbound = self.record('入荷', item['barcode'])
        self.set_flag(item['barcode'], '染み抜き完了')
        cleaning_sort.cancel(self.sort, self.floor, inbound['id'])
        self.assertEqual(self.flag(item['barcode']), '染み抜き完了')
        self.assertEqual(cleaning_sort.factory_flag_before(self.sort, inbound['id']), '履歴無し')

    def test_cancel_outbound_after_manual_change_keeps_manual_state(self):
        item = self.setup_in_use()
        self.record('入荷', item['barcode'])
        outbound = self.record('出荷', item['barcode'])
        self.set_flag(item['barcode'], '破損交換')
        cleaning_sort.cancel(self.sort, self.floor, outbound['id'])
        self.assertEqual(self.flag(item['barcode']), '破損交換')
        self.assertEqual(cleaning_sort.factory_flag_before(self.sort, outbound['id']), '工場入荷')

    def test_failed_cancel_does_not_change_factory_flag(self):
        first = self.setup_in_use(barcode='UNIT001')
        second = self.setup_in_use(barcode='UNIT002', wearer_name='着用者B', employee_code='EMP02')
        inbound = self.record('入荷', first['barcode'])
        self.record('入荷', second['barcode'])
        self.record('出荷', first['barcode'])
        self.record('出荷', second['barcode'])
        cleaning_sort.confirm(self.sort, self.floor, 1, self.rental, self.stock, self.desk_conn)
        self.assertEqual(self.flag(first['barcode']), '客先')
        with self.assertRaises(ValueError) as err:
            cleaning_sort.cancel(self.sort, self.floor, inbound['id'])
        self.assertEqual(str(err.exception), cleaning_sort.CONFIRMED_CANCEL)
        self.assertEqual(self.flag(first['barcode']), '客先')

    def test_return_flags_are_unchanged(self):
        item = self.setup_in_use()
        before = cleaning_sort.rental_snapshot(self.rental)
        self.record('入荷', item['barcode'])
        self.set_flag(item['barcode'], '修理中')
        self.record('出荷', item['barcode'])
        after = cleaning_sort.rental_snapshot(self.rental)
        self.assertEqual(before, after)
        blocked = self.setup_in_use(barcode='UNIT009', wearer_name='着用者E', employee_code='EMP05')
        rental.save(self.rental, self.data, self.owner, dict(entity='loan', action='mark_unreturned', id=blocked['loan'], version=1))
        self.lookup(blocked['barcode'])
        snapshot = cleaning_sort.rental_snapshot(self.rental)
        unit = next(row for row in snapshot['units'] if row['id'] == blocked['unit'])
        loan = next(row for row in snapshot['loans'] if row['id'] == blocked['loan'])
        self.assertEqual(unit['unreturned'], 1)
        self.assertIsNone(loan['returned_date'])
        source = (ROOT / 'cleaning_sort.py').read_text(encoding='utf-8')
        lookup = source[source.index('def lookup_barcode('):source.index('def fill_customer_ids(')]
        self.assertIn('UNRETURNED', lookup)
        self.assertIn('RETURNED', lookup)
        self.assertIn('RELABEL', lookup)
        self.assertNotIn('factory_flag', lookup)

    def test_menu_and_untouched_flows(self):
        switcher = (ROOT / 'workspace-switcher.js').read_text(encoding='utf-8')
        index = (ROOT / 'index.html').read_text(encoding='utf-8')
        self.assertIn("['cleaning','クリーニング仕分け'", switcher)
        self.assertNotIn("['factory','工場フラグ'", switcher)
        self.assertNotIn("'/factory-flags','06'", switcher)
        self.assertNotIn("['inbound','入出荷'", switcher)
        self.assertNotIn('data-workspace="factory"', index)
        self.assertNotIn('06　工場フラグ', index)
        self.assertIn('data-workspace="cleaning"', index)
        self.assertIn('クリーニング仕分け', index)
        self.assertNotIn('06　入出荷', index)
        self.assertNotIn('>入出荷<', index)
        html = (ROOT / 'factory-flags.html').read_text(encoding='utf-8')
        inbound = (ROOT / 'cleaning-sort.html').read_text(encoding='utf-8')
        outbound = (ROOT / 'cleaning-sort-outbound.html').read_text(encoding='utf-8')
        self.assertIn('履歴無し → 工場入荷 → 染み抜き → 染み抜き完了 → 修理中 → 修理完了または破損交換 → 客先', html)
        self.assertNotIn('バーコード一覧', html)
        self.assertNotIn('id="ff-groups"', html)
        self.assertIn('設定した工場フラグ', html)
        self.assertNotIn('状態ごとのバーコード', html)
        self.assertNotIn('id="brandtitle"', html)
        self.assertLess(html.index('data-workspace-switch'), html.index('<nav class="cs-nav"'))
        self.assertIn('<h1>工場フラグ</h1>', html)
        self.assertIn('/factory-flags.css?v=20261229_barcode_list', html)
        self.assertIn('/cleaning-sort.css?v=20270102_unconfirmed_outbound', html)
        css = (ROOT / 'factory-flags.css').read_text(encoding='utf-8')
        shared = (ROOT / 'cleaning-sort.css').read_text(encoding='utf-8')
        self.assertIn('.ff-heading h1{margin:0 0 10px;font-size:18px;line-height:1.3;letter-spacing:.02em;color:#2c2a27;font-weight:600}', css)
        self.assertIn('#ff-message{margin:8px 0 0;min-height:0;white-space:pre-wrap}', css)
        self.assertIn('.cs-topbar{position:sticky;top:0;z-index:40;display:flex;flex-flow:row wrap;align-items:center;gap:6px 12px;padding:6px 16px;background:#2c2a27;color:#f7f5f1}', shared)
        self.assertIn('class="cs-topbar"', html)
        self.assertNotIn('class="ff-sidebar"', html)
        self.assertIn('id="cs-user-name"', html)
        self.assertIn('バーコードを読む', html)
        self.assertIn('<label for="ff-barcode">バーコード', html)
        self.assertIn('href="/factory-flags"', inbound)
        self.assertIn('href="/factory-flags"', outbound)
        self.assertIn('href="/factory-flags"', html)
        nav = html[html.index('<nav class="cs-nav"'):html.index('</nav>')]
        self.assertLess(nav.index('入荷'), nav.index('出荷'))
        self.assertLess(nav.index('出荷'), nav.index('工場フラグ'))
        self.assertLess(nav.index('工場フラグ'), nav.index('返却済にする'))
        self.assertLess(nav.index('返却済にする'), nav.index('バーコード削除'))
        self.assertLess(nav.index('バーコード削除'), nav.index('納品書発行'))
        self.assertNotIn('削除したデータ', nav)
        self.assertFalse((ROOT / 'stock-desk' / 'factory-flags.html').exists())
        self.assertNotIn('factory_flag', (ROOT / 'stock-desk' / 'server.py').read_text(encoding='utf-8'))


class FactoryFlagsHTTPTest(unittest.TestCase):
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

    def test_login_roles_and_page(self):
        self.assertEqual(self.request('/factory-flags')[0], 401)
        self.assertIn('工場フラグ', self.request('/factory-flags')[1].decode('utf-8'))
        self.assertEqual(self.request('/factory-flags', extra={'X-Test-Role': 'floor', 'X-Test-Must-Change': '1'})[0], 403)
        for role in ('floor', 'floor2', 'floor3', 'warehouse', 'sales', 'owner'):
            code, body = self.request('/factory-flags', role)
            self.assertEqual(code, 200, role)
            page = body.decode('utf-8')
            self.assertIn('工場フラグ', page)
            self.assertIn('クリーニング仕分け', page)
            self.assertIn('業務を切り替える', page)
            self.assertIn('履歴無し → 工場入荷 → 染み抜き → 染み抜き完了 → 修理中 → 修理完了または破損交換 → 客先', page)
            self.assertNotIn('バーコード一覧', page)
            self.assertIn('設定した工場フラグ', page)
            self.assertNotIn('状態ごとのバーコード', page)
            self.assertIn('href="/cleaning-sort"', page)
            self.assertIn('href="/cleaning-sort/outbound"', page)
            self.assertIn('href="/factory-flags"', page)

    def test_lookup_set_and_list_over_http(self):
        code, body = self.request('/api/factory-flags/lookup?barcode=UNIT001', 'floor')
        self.assertEqual(code, 200, body)
        found = json.loads(body)
        self.assertEqual(found['factory_flag'], '履歴無し')
        self.assertEqual(found['product_name'], '白衣')
        self.assertNotIn('customer_name', found)
        code, body = self.request('/api/cleaning-sort/record', 'floor', {'direction': '入荷', 'barcode': 'UNIT001'})
        self.assertEqual(code, 200, body)
        code, body = self.request('/api/factory-flags/lookup?barcode=UNIT001', 'floor')
        self.assertEqual(json.loads(body)['factory_flag'], '工場入荷')
        self.assertEqual(json.loads(self.request('/api/factory-flags', 'floor')[1])['rows'], [])
        code, body = self.request('/api/factory-flags/set', 'floor', {'barcode': 'UNIT001', 'status': '修理中'})
        self.assertEqual(code, 200, body)
        self.assertEqual(json.loads(body)['factory_flag'], '修理中')
        code, body = self.request('/api/factory-flags', 'floor')
        listed = json.loads(body)
        self.assertEqual(listed['rows'][0]['barcode'], 'UNIT001')
        self.assertEqual(listed['rows'][0]['factory_flag'], '修理中')
        self.assertEqual(listed['rows'][0]['customer_name'], '顧客A')
        self.assertEqual(listed['rows'][0]['wearer_name'], '着用者A')
        self.assertEqual(listed['rows'][0]['size'], 'M')
        self.assertEqual([row['barcode'] for row in listed['groups']['修理中']], ['UNIT001'])


if __name__ == '__main__':
    unittest.main()
