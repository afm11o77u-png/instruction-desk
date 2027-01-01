"""確認用データ作成スクリプト（ダミーDBのみ）。"""
import contextlib
import io
import random
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))

import seed_cleaning_sort_demo as demo  # noqa: E402
import auth  # noqa: E402
import cleaning_sort  # noqa: E402
import customer_accounts  # noqa: E402
import stock  # noqa: E402
import web_request_organizations as orgs  # noqa: E402
import web_requests  # noqa: E402
from rental_management import service as rental  # noqa: E402

HIDDEN = ('秘匿顧客', '秘匿拠点', '秘匿部署', '秘匿着用者', '秘匿商品', 'REAL0001')


def dump(path):
    with closing(sqlite3.connect(path)) as conn:
        return list(conn.iterdump())


def capture(fn, *args, **kwargs):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = fn(*args, **kwargs)
    return code, out.getvalue()


class SeedCleaningSortDemoTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name)
        self.sort = self.folder / 'cleaning_sort.sqlite3'
        self.rental = self.folder / 'rental.sqlite3'
        self.stock = self.folder / 'stock.sqlite3'
        self.desk = self.folder / 'instructions.sqlite3'
        rental.initialize(self.rental)
        cleaning_sort.initialize(self.sort, self.rental)
        with closing(stock.connect(self.stock)) as conn, conn:
            stock.initialize(conn)
            self.cid = stock.save_customer(conn, dict(name='秘匿顧客'))['id']
            pid = stock.save_product(conn, dict(code='R01', name='秘匿商品', category='制服', sizes=['M'],
                                                links=[dict(customerId=self.cid)]))['id']
            hid = stock.ensure_customer_product(conn, dict(customerId=self.cid, productId=pid))['id']
        with closing(sqlite3.connect(self.desk)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute('CREATE TABLE history (id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL, at TEXT NOT NULL, action TEXT NOT NULL)')
            auth.schema(conn)
            web_requests.schema(conn)
            customer_accounts.schema(conn)
            conn.commit()
            orgs.save(conn, dict(nodes=[
                dict(id='co', parent_id=None, kind='company', name='秘匿顧客', customer_id=self.cid),
                dict(id='site', parent_id='co', kind='site', name='秘匿拠点', customer_id=self.cid),
            ]), 0, {self.cid}, set(), demo.USER)
        data = dict(customers=[dict(id=self.cid, name='秘匿顧客')],
                    products=[dict(id=pid, code='R01', name='秘匿商品', sizes=['M'])],
                    handles=[dict(id=hid, customer_id=self.cid, product_id=pid, embroidery='')],
                    sites=[dict(id='site', customer_id=self.cid, name='秘匿拠点')], presets=[])

        def save(body):
            return rental.save(self.rental, data, demo.USER, body)['id']

        contract = save(dict(entity='contract', customer_id=self.cid, name='契約', kind='個人レンタル',
                             start_date='2026-01-01', active=True, lines=[dict(customer_product_id=hid, quantity=5)]))
        wearer = save(dict(entity='wearer', customer_id=self.cid, name='秘匿着用者', status='在籍',
                           contract_id=contract, site_id='site', department='秘匿部署'))
        for n in range(1, 5):
            unit = save(dict(entity='unit', customer_id=self.cid, barcode='REAL%04d' % n,
                             customer_product_id=hid, size='M', status='待機'))
            save(dict(entity='loan', action='issue', unit_id=unit, wearer_id=wearer,
                      contract_id=contract, issued_date='2026-01-02'))

    def tearDown(self):
        self.temp.cleanup()

    def seed(self, inbound=3, outbound=2, **counts):
        small = dict(demo_flags=2, demo_returns=2, demo_deletes=2, demo_inbound_customers=0, demo_delivery=0)
        small.update(counts)
        return capture(demo.seed, self.folder, inbound, outbound, random.Random(1), **small)

    def demo_lists(self):
        with closing(sqlite3.connect(self.desk)) as desk:
            desk.row_factory = sqlite3.Row
            flags = cleaning_sort.factory_flag_list(self.sort, self.rental, self.stock, desk, demo.USER)['rows']
        if hasattr(cleaning_sort, 'returned_history'):
            returns = cleaning_sort.returned_history(self.sort, demo.USER)['rows']
            deletes = cleaning_sort.deleted_history(self.sort, demo.USER)['rows']
            self.assertTrue(all(row['returned_at'] for row in returns))
            self.assertTrue(all(row['deleted_at'] for row in deletes))
        else:
            rows = cleaning_sort.deleted_data(self.sort, demo.USER)['rows']
            with closing(sqlite3.connect(self.rental)) as conn:
                gone = {code for code, in conn.execute('SELECT barcode FROM units WHERE deleted=1')}
            returns = [row for row in rows if row['barcode'] not in gone]
            deletes = [row for row in rows if row['barcode'] in gone]
        return flags, [row['barcode'] for row in returns], [row['barcode'] for row in deletes]

    def snapshot(self, folder=None):
        return {name: dump((folder or self.folder) / name) for name in demo.DB_NAMES}

    def test_backup_is_made_before_writes(self):
        before = self.snapshot()
        seen = []
        original = demo.Seeder.prepare

        def prepare(seeder):
            found = demo.backups(self.folder)
            seen.append(self.snapshot(found[-1]) == before and self.snapshot() == before)
            return original(seeder)

        with patch.object(demo.Seeder, 'prepare', prepare):
            code, out = self.seed()
        self.assertEqual(code, 0, out)
        self.assertEqual(seen, [True])

        after = self.snapshot()
        with patch.object(demo, 'copy_database', side_effect=OSError('秘匿顧客')):
            code, out = self.seed()
        self.assertEqual(code, 1)
        self.assertNotIn('秘匿顧客', out)
        self.assertEqual(self.snapshot(), after)
        self.assertEqual(len(demo.backups(self.folder)), 1)

    def test_existing_names_are_not_printed(self):
        code, out = self.seed()
        self.assertEqual(code, 0, out)
        self.assertIn('テスト顧客', out)
        for value in HIDDEN:
            self.assertNotIn(value, out)
        self.assertNotIn('REAL', out)
        with patch.object(cleaning_sort, 'record', side_effect=ValueError('秘匿顧客 REAL0001')):
            code, out = self.seed()
        self.assertEqual(code, 1)
        self.assertIn('ValueError', out)
        for value in HIDDEN:
            self.assertNotIn(value, out)

    def test_demo_states_and_rerun(self):
        code, out = capture(demo.seed, self.folder, 3, 2, random.Random(1), demo_inbound_customers=0, demo_delivery=0)
        self.assertEqual(code, 0, out)
        flags, returns, deletes = self.demo_lists()
        self.assertEqual((len(flags), len(returns), len(deletes)), (60, 60, 60))
        flag_codes = [row['barcode'] for row in flags]
        self.assertEqual(len(set(flag_codes + returns + deletes)), 180)
        self.assertEqual([row['factory_flag'] for row in flags], [demo.FLAG_STATES[i % 8] for i in range(60)])
        self.assertEqual({row['site_name'] for row in flags}, {'テスト拠点A', 'テスト拠点B'})
        self.assertEqual({row['department'] for row in flags}, {'テスト部署A', 'テスト部署B'})
        for c in returns:
            self.assertIn(cleaning_sort.RETURNED, cleaning_sort.lookup_barcode(self.rental, self.stock, None, c)['reasons'])
        for c in deletes:
            self.assertTrue(cleaning_sort.lookup_barcode(self.rental, self.stock, None, c)['deleted'])
        today = date.today().isoformat()
        slips = cleaning_sort.delivery_slips(self.sort, demo.USER, today, self.rental)['rows']
        self.assertTrue(slips)
        self.assertEqual({row['customer_name'] for row in slips}, {'テスト顧客'})
        confirmations = cleaning_sort.confirmations(self.sort)
        real = [row for row in confirmations if row['customer_id'] == self.cid]
        self.assertEqual([(row['outbound_count'], row['delivery_date']) for row in real], [(2, today)])
        self.assertIn('TEST-DEMO', {row['customer_code'] for row in confirmations})
        open_rows = cleaning_sort.history(self.sort)['rows']
        self.assertEqual(sum(row['customer_id'] == self.cid for row in open_rows), 1)

        code, out = capture(demo.seed, self.folder, 1, 0, random.Random(1), demo_inbound_customers=0, demo_delivery=0)
        self.assertEqual(code, 0, out)
        units = [u['barcode'] for u in cleaning_sort.rental_snapshot(self.rental)['units']]
        self.assertEqual(sorted(u for u in units if u.startswith('DEMO')),
                         sorted(flag_codes + returns + deletes + demo.FIXED_CODES))
        again = self.demo_lists()
        self.assertEqual(tuple(map(len, again)), (60, 60, 60))
        names = [c['name'] for c in web_requests.catalog(self.stock)['customers']]
        self.assertEqual(names.count('テスト顧客'), 1)
        self.assertEqual(len(cleaning_sort.deleted_data(self.sort, demo.USER)['rows']), 120)
        open_rows = cleaning_sort.history(self.sort)['rows']
        self.assertEqual(sum(row['customer_id'] == self.cid for row in open_rows), 2)

    def test_demo_counts_add_only_the_shortfall(self):
        with patch.object(demo, 'data_dir', return_value=self.folder):
            code, out = capture(demo.main, ['seed', '--inbound', '0', '--outbound', '0',
                                            '--demo-flags', '3', '--demo-returns', '2', '--demo-deletes', '1',
                                            '--demo-inbound-customers', '0', '--demo-delivery', '0'])
        self.assertEqual(code, 0, out)
        self.assertEqual(tuple(map(len, self.demo_lists())), (3, 2, 1))
        code, out = self.seed(0, 0, demo_flags=5, demo_returns=1, demo_deletes=4)
        self.assertEqual(code, 0, out)
        flags, returns, deletes = self.demo_lists()
        self.assertEqual((len(flags), len(returns), len(deletes)), (5, 2, 4))
        self.assertEqual(len({row['barcode'] for row in flags} | set(returns) | set(deletes)), 11)

    def inbound_rows(self):
        with closing(sqlite3.connect(self.sort)) as conn:
            conn.row_factory = sqlite3.Row
            return [dict(row) for row in conn.execute(
                "SELECT * FROM records WHERE barcode LIKE 'DEMOIN%' AND cancelled=0 ORDER BY id")]

    def test_demo_inbound_defaults(self):
        code, out = self.seed(0, 0, demo_inbound_customers=demo.INBOUND_CUSTOMERS, demo_delivery=0)
        self.assertEqual(code, 0, out)
        for value in HIDDEN:
            self.assertNotIn(value, out)
        today = date.today()
        days = {(today - timedelta(days=n)).isoformat() for n in range(3)}
        rows = self.inbound_rows()
        by_name = {}
        for row in rows:
            by_name.setdefault(row['customer_name'], []).append(row)
        names = ['デモ商事' + letter for letter in 'ABCDE']
        self.assertEqual(sorted(by_name), names)
        for name in names:
            inbound = [r for r in by_name[name] if r['direction'] == '入荷']
            self.assertEqual(Counter(r['recorded_at'][:10] for r in inbound), {d: 30 for d in days})
            self.assertEqual(len({r['site_id'] for r in inbound}), 2)
            self.assertEqual(len({r['department'] for r in inbound}), 2)
            self.assertEqual(len({r['wearer_name'] for r in inbound}), 10)
            self.assertGreater(len({r['product_name'] for r in inbound}), 1)
            self.assertGreater(len({r['size'] for r in inbound}), 1)
        self.assertIn('DEMOIN00001', {r['barcode'] for r in rows})

        matches = {m['customer_name']: m for m in cleaning_sort.match_customers(self.sort, self.rental)['customers']}
        self.assertEqual((matches[names[0]]['outbound_count'], matches[names[0]]['matched']), (90, True))
        self.assertEqual((matches[names[1]]['outbound_count'], matches[names[1]]['matched']), (45, False))
        self.assertNotIn(names[2], matches)
        confirmed = [c for c in cleaning_sort.confirmations(self.sort) if c['customer_name'] == names[2]]
        self.assertTrue(confirmed)
        self.assertEqual({c['customer_code'] for c in confirmed}, {'DEMO-C03'})
        self.assertEqual({c['delivery_date'] for c in confirmed}, {today.isoformat()})
        self.assertEqual(sum(c['outbound_count'] for c in confirmed), 90)
        slips = cleaning_sort.delivery_slips(self.sort, demo.USER, today.isoformat(), self.rental)['rows']
        self.assertEqual(sum(r['outbound_count'] for r in slips if r['customer_name'] == names[2]), 90)
        pending = cleaning_sort.unconfirmed_inbound(self.sort, demo.USER, self.rental, self.stock)['rows']
        for name in names[3:]:
            self.assertEqual(matches[name]['outbound_count'], 0)
            self.assertEqual({r['inbound_date'] for r in pending if r['customer_name'] == name}, days)

    def test_no_existing_and_rerun(self):
        before = self.snapshot()
        args = ['seed', '--no-existing', '--demo-flags', '0', '--demo-returns', '0', '--demo-deletes', '0',
                '--demo-inbound-customers', '4', '--demo-inbound-points', '3', '--demo-inbound-days', '2',
                '--demo-delivery', '0']

        def totals():
            snap = cleaning_sort.rental_snapshot(self.rental)
            return (len(web_requests.catalog(self.stock)['customers']), len(snap['wearers']),
                    len(snap['units']), len(snap['loans']), len(self.inbound_rows()))

        with patch.object(demo, 'data_dir', return_value=self.folder):
            code, out = capture(demo.main, args)
            self.assertEqual(code, 0, out)
            for value in HIDDEN:
                self.assertNotIn(value, out)
            first = totals()
            self.assertEqual(first[-1], 24 + 6 + 3 + 6)
            code, out = capture(demo.main, args)
            self.assertEqual(code, 0, out)
        self.assertEqual(totals(), first)
        with closing(sqlite3.connect(self.sort)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM records WHERE barcode LIKE 'REAL%'").fetchone()[0], 0)
        self.assertIn('--no-existing', (ROOT / 'プレゼン用データ作成.cmd').read_text(encoding='utf-8'))
        demo.restore_files(self.folder, demo.backups(self.folder)[0])
        self.assertEqual(self.snapshot(), before)

    def test_restore_returns_backup_contents(self):
        before = self.snapshot()
        self.seed()
        changed = self.snapshot()
        self.assertNotEqual(changed, before)
        calls = []
        with patch.object(demo, 'server_running', return_value=True), \
                patch.object(demo, 'stop_server', side_effect=lambda: calls.append('stop')), \
                patch.object(demo, 'start_server', side_effect=lambda: calls.append('start')):
            code, _out = capture(demo.restore, self.folder, lambda _p: 'n')
            self.assertEqual(code, 1)
            self.assertEqual(self.snapshot(), changed)
            code, out = capture(demo.restore, self.folder, lambda _p: 'y')
        self.assertEqual(code, 0, out)
        self.assertEqual(calls, ['stop', 'start'])
        self.assertEqual(self.snapshot(), before)

    def delivery_seed(self, **counts):
        small = dict(demo_flags=0, demo_returns=0, demo_deletes=0, demo_inbound_customers=0, demo_delivery=1)
        small.update(counts)
        return capture(demo.seed, self.folder, 0, 0, random.Random(1), **small)

    def test_demo_delivery_patterns_off_and_restore(self):
        before = self.snapshot()
        code, out = self.delivery_seed(demo_delivery=0)
        self.assertEqual(code, 0, out)
        names = [c['name'] for c in web_requests.catalog(self.stock)['customers']]
        self.assertFalse(any(name.startswith('デモ納品') for name in names))
        with closing(sqlite3.connect(self.rental)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM units WHERE barcode LIKE 'DEMODL%'").fetchone()[0], 0)
        self.assertNotIn('納品書用の架空データ', out)

        code, out = self.delivery_seed()
        self.assertEqual(code, 0, out)
        for value in HIDDEN + ('デモ納品A', 'デモ納品B', 'デモ工場1', 'DEMODL', 'DEMOF1'):
            self.assertNotIn(value, out)
        self.assertRegex(out, r'納品書用の架空データ: 会社 \d+ / 拠点 \d+ / 確定 \d+ / 納品日 \d+')

        customers = {c['name']: c['id'] for c in web_requests.catalog(self.stock)['customers']}
        for name in ('デモ納品A', 'デモ納品B', 'デモ納品C', 'デモ納品D'):
            self.assertIn(name, customers)
        desk = sqlite3.connect(self.desk)
        desk.row_factory = sqlite3.Row
        try:
            org = orgs.read(desk)
        finally:
            desk.close()
        sites_a = [n for n in org['nodes'] if n.get('customer_id') == customers['デモ納品A'] and n.get('kind') == 'site']
        sites_c = [n for n in org['nodes'] if n.get('customer_id') == customers['デモ納品C'] and n.get('kind') == 'site']
        self.assertGreaterEqual(len(sites_a), 2)
        self.assertEqual(sites_c, [])

        today = date.today()
        days = [(today - timedelta(days=n)).isoformat() for n in range(4)]
        confirmed = [row for row in cleaning_sort.confirmations(self.sort) if str(row['customer_name']).startswith('デモ納品')]
        self.assertEqual({row['delivery_date'] for row in confirmed}, set(days))
        self.assertGreaterEqual(len(confirmed), 4)

        with closing(sqlite3.connect(self.sort)) as conn:
            conn.row_factory = sqlite3.Row
            records = [dict(row) for row in conn.execute(
                "SELECT * FROM records WHERE barcode LIKE 'DEMODL%' AND cancelled=0 AND confirmed=1")]
            flags = cleaning_sort.delivery_flags_snapshot(self.sort, list(customers.values()))
        self.assertTrue(any(row['department'] for row in records))
        self.assertTrue(any(not row['site_id'] for row in records))
        self.assertTrue(any(row['site_id'] for row in records))

        cid_a = customers['デモ納品A']
        cid_b = customers['デモ納品B']
        cid_d = customers['デモ納品D']
        self.assertEqual(flags['companies'][str(cid_a)]['copy_flag'], 1)
        self.assertNotIn(str(cid_d), flags['companies'])
        site_flags = flags['sites'][str(cid_a)]
        factories = {row['factory_auth_code'] for row in site_flags.values()}
        self.assertIn('DEMOF1', factories)
        self.assertIn('DEMOF2', factories)
        self.assertTrue(any(row['copy_flag'] == 0 for row in site_flags.values()))
        self.assertTrue(any(row['copy_flag'] == 1 for row in site_flags.values()))
        inherit_sites = [n['id'] for n in sites_a if n['id'] not in site_flags]
        self.assertTrue(inherit_sites)
        self.assertEqual(flags['companies'][str(cid_b)]['factory_auth_code'], 'DEMOF1')

        with closing(sqlite3.connect(self.rental)) as conn:
            services = {row[0] for row in conn.execute(
                "SELECT DISTINCT k.service_type FROM loans l JOIN units u ON u.id=l.unit_id "
                "JOIN contracts k ON k.id=l.contract_id WHERE u.barcode LIKE 'DEMODL%'")}
        self.assertTrue({'レンタル', 'リース', 'CL'} <= services)

        owner_rows = []
        for day in days:
            owner_rows.extend(cleaning_sort.delivery_slips(self.sort, demo.USER, day, self.rental)['rows'])
        self.assertTrue(any(row['customer_name'] == 'デモ納品A' and row['outbound_count'] >= demo.DELIVERY_PAGE_ITEMS
                            for row in owner_rows))
        self.assertTrue(any(row['customer_name'] == 'デモ納品C' and not row['site_id'] for row in owner_rows))
        self.assertFalse(any(row['customer_name'] == 'デモ納品D' for row in owner_rows))
        factory_user = dict(demo.USER, factory_auth_code='DEMOF1')
        factory_rows = []
        for day in days:
            factory_rows.extend(cleaning_sort.delivery_slips(self.sort, factory_user, day, self.rental)['rows'])
        self.assertTrue(factory_rows)
        self.assertTrue(all(row['customer_name'].startswith('デモ納品') for row in factory_rows))

        first_units = None
        with closing(sqlite3.connect(self.rental)) as conn:
            first_units = conn.execute("SELECT COUNT(*) FROM units WHERE barcode LIKE 'DEMODL%'").fetchone()[0]
        code, out = self.delivery_seed()
        self.assertEqual(code, 0, out)
        with closing(sqlite3.connect(self.rental)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM units WHERE barcode LIKE 'DEMODL%'").fetchone()[0], first_units)
        names = [c['name'] for c in web_requests.catalog(self.stock)['customers']]
        self.assertEqual(names.count('デモ納品A'), 1)

        demo.restore_files(self.folder, demo.backups(self.folder)[0])
        self.assertEqual(self.snapshot(), before)


if __name__ == '__main__':
    unittest.main()
