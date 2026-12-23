"""ユニフォーム管理の読み込み高速化（ダミーデータのみ）。"""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from rental_management import service as r


def _legacy_product_sizes(data, customer_product_id):
    handle = next((x for x in data['handles'] if x['id'] == customer_product_id), None)
    product = next((x for x in data['products'] if handle and x['id'] == handle['product_id']), None)
    return list(product.get('sizes') or []) if product else []


def _legacy_is_off_master_size(data, customer_product_id, size):
    size = (size or '').strip()
    if not size:
        try:
            return int(customer_product_id or 0) > 0
        except (TypeError, ValueError):
            return False
    return size not in _legacy_product_sizes(data, customer_product_id)


def _legacy_counts_as_off_master_size(data, row):
    if (row['custom_item_key'] or '').strip():
        return False
    return _legacy_is_off_master_size(data, row['customer_product_id'], row['size'])


class ProductSizeLookupTest(unittest.TestCase):
    def setUp(self):
        self.data = dict(
            customers=[dict(id=1, name='顧客A')],
            products=[
                dict(id=1, code='A01', name='白衣', color='白', sizes=['M', 'L']),
                dict(id=2, code='B01', name='パンツ', color='紺'),
                dict(id=1, code='DUP', name='重複商品', color='黒', sizes=['S']),
                dict(id=3, code='C01', name='帽子', color='白', sizes=['F']),
            ],
            handles=[
                dict(id=10, customer_id=1, product_id=1, embroidery=''),
                dict(id=11, customer_id=1, product_id=2, embroidery=''),
                dict(id=12, customer_id=1, product_id=99, embroidery=''),
                dict(id=10, customer_id=1, product_id=3, embroidery='重複'),
                dict(id=13, customer_id=1, product_id=3, embroidery=''),
            ],
            sites=[],
            presets=[],
        )

    def test_product_sizes_matches_legacy_lookup(self):
        cases = [10, 11, 12, 13, 99, 0, None, '10']
        before_keys = set(self.data)
        for customer_product_id in cases:
            self.assertEqual(
                r.product_sizes(self.data, customer_product_id),
                _legacy_product_sizes(self.data, customer_product_id),
            )
        self.assertEqual(r.product_sizes(self.data, 10), ['M', 'L'])
        self.assertEqual(r.product_sizes(self.data, 11), [])
        self.assertEqual(r.product_sizes(self.data, 12), [])
        self.assertEqual(r.product_sizes(self.data, 13), ['F'])
        self.assertEqual(r.product_sizes(self.data, 99), [])
        copied = r.product_sizes(self.data, 10)
        copied.append('LL')
        self.assertEqual(self.data['products'][0]['sizes'], ['M', 'L'])
        self.assertEqual(set(self.data), before_keys)

    def test_off_master_helpers_match_legacy(self):
        rows = [
            dict(customer_product_id=10, size='M', custom_item_key=''),
            dict(customer_product_id=10, size='LL', custom_item_key=''),
            dict(customer_product_id=11, size='M', custom_item_key=''),
            dict(customer_product_id=12, size='M', custom_item_key=''),
            dict(customer_product_id=99, size='M', custom_item_key=''),
            dict(customer_product_id=10, size='', custom_item_key=''),
            dict(customer_product_id=0, size='', custom_item_key=''),
            dict(customer_product_id=10, size='LL', custom_item_key='cl:白衣'),
            dict(customer_product_id=13, size='F', custom_item_key=''),
        ]
        for size in ['M', 'L', 'LL', '', '  ', None]:
            for customer_product_id in [10, 11, 12, 13, 99, 0, None]:
                self.assertEqual(
                    r.is_off_master_size(self.data, customer_product_id, size),
                    _legacy_is_off_master_size(self.data, customer_product_id, size),
                )
        for row in rows:
            self.assertEqual(
                r.counts_as_off_master_size(self.data, row),
                _legacy_counts_as_off_master_size(self.data, row),
            )

    def test_handle_judgment_unchanged(self):
        handle, product = r.handle(self.data, 1, 10, 'M')
        self.assertEqual(handle['id'], 10)
        self.assertEqual(product['id'], 1)
        with self.assertRaisesRegex(ValueError, '在庫にないサイズ'):
            r.handle(self.data, 1, 10, 'LL')
        allowed, _ = r.handle(self.data, 1, 10, 'LL', allow_off_master_size=True)
        self.assertEqual(allowed['id'], 10)
        with self.assertRaisesRegex(ValueError, 'この顧客の有効な制服'):
            r.handle(self.data, 1, 99, 'M')
        with self.assertRaisesRegex(ValueError, 'この顧客の有効な制服'):
            r.handle(self.data, 2, 10, 'M')

    def test_rebuilds_maps_when_catalog_lists_are_replaced(self):
        self.assertEqual(r.product_sizes(self.data, 10), ['M', 'L'])
        replaced = dict(self.data)
        replaced['handles'] = [dict(id=10, customer_id=1, product_id=3, embroidery='')]
        replaced['products'] = [dict(id=3, code='C01', name='帽子', color='白', sizes=['F'])]
        self.assertEqual(r.product_sizes(replaced, 10), ['F'])
        self.assertEqual(r.product_sizes(self.data, 10), ['M', 'L'])


class SummaryAndLoansUnchangedTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='顧客A'), dict(id=2, name='顧客B')],
            products=[
                dict(id=1, code='A01', name='白衣', color='白', sizes=['M', 'L']),
                dict(id=2, code='B01', name='パンツ', color='紺', sizes=[]),
            ],
            handles=[
                dict(id=10, customer_id=1, product_id=1, embroidery=''),
                dict(id=11, customer_id=1, product_id=2, embroidery=''),
                dict(id=20, customer_id=2, product_id=1, embroidery=''),
            ],
            sites=[
                dict(id='s1', customer_id=1, name='本店'),
                dict(id='s2', customer_id=1, name='支店'),
                dict(id='s3', customer_id=2, name='他店'),
            ],
            presets=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body):
        return r.save(self.path, self.data, self.owner, body)

    def _seed(self):
        rental = self.save(dict(
            entity='contract', customer_id=1, name='レンタル契約', kind='個人レンタル',
            service_type='レンタル', start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=3)],
        ))['id']
        other = self.save(dict(
            entity='contract', customer_id=2, name='乙契約', kind='個人レンタル',
            start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=20, quantity=1)],
        ))['id']
        home = self.save(dict(
            entity='wearer', customer_id=1, employee_code='H1', name='本店太郎',
            status='在籍', site_id='s1', contract_ids=[rental],
        ))['id']
        branch = self.save(dict(
            entity='wearer', customer_id=1, employee_code='B1', name='支店花子',
            status='在籍', site_id='s2', contract_ids=[rental],
        ))['id']
        other_wearer = self.save(dict(
            entity='wearer', customer_id=2, employee_code='O1', name='他店次郎',
            status='在籍', site_id='s3', contract_ids=[other],
        ))['id']
        unit_m = self.save(dict(
            entity='unit', customer_id=1, barcode='U-M', customer_product_id=10,
            size='M', status='待機', ownership='自社所有',
        ))['id']
        unit_ll = self.save(dict(
            entity='unit', customer_id=1, barcode='U-LL', customer_product_id=10,
            size='LL', status='待機', ownership='自社所有', allow_off_master_size=1,
        ))['id']
        unit_nosize = self.save(dict(
            entity='unit', customer_id=1, barcode='U-NS', customer_product_id=11,
            size='M', status='待機', ownership='自社所有', allow_off_master_size=1,
        ))['id']
        unit_branch = self.save(dict(
            entity='unit', customer_id=1, barcode='U-BR', customer_product_id=10,
            size='L', status='待機', ownership='自社所有',
        ))['id']
        unit_stock = self.save(dict(
            entity='unit', customer_id=1, barcode='U-ST', customer_product_id=10,
            size='M', status='待機', ownership='自社所有',
        ))['id']
        unit_other = self.save(dict(
            entity='unit', customer_id=2, barcode='U-OT', customer_product_id=20,
            size='M', status='待機', ownership='自社所有',
        ))['id']
        loan_home_m = self.save(dict(
            entity='loan', action='issue', unit_id=unit_m, wearer_id=home,
            contract_id=rental, issued_date='2026-11-01',
        ))['id']
        loan_home_ll = self.save(dict(
            entity='loan', action='issue', unit_id=unit_ll, wearer_id=home,
            contract_id=rental, issued_date='2026-11-02',
        ))['id']
        loan_branch = self.save(dict(
            entity='loan', action='issue', unit_id=unit_branch, wearer_id=branch,
            contract_id=rental, issued_date='2026-11-03',
        ))['id']
        returned = r.get(self.path, self.data, dict(entity='loans', id=loan_home_m))['rows'][0]
        self.save(dict(
            entity='loan', action='return', id=loan_home_m, version=returned['version'],
            returned_date='2026-11-10',
        ))
        loan_home_again = self.save(dict(
            entity='loan', action='issue', unit_id=unit_m, wearer_id=home,
            contract_id=rental, issued_date='2026-11-11',
        ))['id']
        self.save(dict(
            entity='loan', action='issue', unit_id=unit_other, wearer_id=other_wearer,
            contract_id=other, issued_date='2026-11-04',
        ))
        return dict(
            rental=rental, home=home, branch=branch, other_wearer=other_wearer,
            unit_m=unit_m, unit_ll=unit_ll, unit_nosize=unit_nosize, unit_branch=unit_branch,
            unit_stock=unit_stock, loan_home_m=loan_home_m, loan_home_ll=loan_home_ll,
            loan_branch=loan_branch, loan_home_again=loan_home_again,
        )

    def test_summary_and_customer_counts_match_legacy_off_master(self):
        ids = self._seed()
        units = r.get(self.path, self.data, dict(entity='units', customer_id=1))['rows']
        expected_off = sum(1 for u in units if _legacy_counts_as_off_master_size(self.data, u))
        summary = r.get(self.path, self.data, dict(entity='summary', customer_id=1))
        self.assertEqual(summary['units'], 5)
        self.assertEqual(summary['off_master_size'], expected_off)
        self.assertEqual(summary['off_master_size'], 2)
        bundled = r.get(self.path, self.data, dict(entity='summary', customer_id=1, include_sites=1))
        self.assertEqual({k: bundled[k] for k in summary}, summary)
        home_sum = r.get(self.path, self.data, dict(entity='summary', customer_id=1, site_id='s1'))
        branch_sum = r.get(self.path, self.data, dict(entity='summary', customer_id=1, site_id='s2'))
        self.assertEqual(bundled['site_summaries']['s1'], home_sum)
        self.assertEqual(bundled['site_summaries']['s2'], branch_sum)
        issued_home = [
            u for u in r.get(self.path, self.data, dict(entity='units', customer_id=1))['rows']
            if u.get('loan_id') and u.get('wearer_site_id') == 's1'
        ]
        self.assertEqual(
            home_sum['off_master_size'],
            sum(1 for u in issued_home if _legacy_counts_as_off_master_size(self.data, u)),
        )
        self.assertEqual(home_sum['units'], 2)
        self.assertEqual(home_sum['off_master_size'], 1)
        self.assertEqual(branch_sum['units'], 1)
        self.assertEqual(branch_sum['off_master_size'], 0)
        counts = r.get(self.path, self.data, dict(entity='customer_counts'))['rows']
        self.assertEqual([row['customer_id'] for row in counts], [1, 2])
        mine = next(x for x in counts if x['customer_id'] == 1)
        other = next(x for x in counts if x['customer_id'] == 2)
        self.assertEqual(mine['units'], 5)
        self.assertEqual(mine['off_master_size'], expected_off)
        self.assertEqual(other['units'], 1)
        self.assertEqual(other['off_master_size'], 0)
        self.assertGreater(ids['unit_stock'], 0)

    def _loan_ids(self, payload):
        return [row['id'] for row in payload['rows']]

    def test_loans_filters_keep_rows_total_and_order(self):
        ids = self._seed()
        wearer_only = r.get(self.path, self.data, dict(entity='loans', wearer_id=ids['home']))
        wearer_customer = r.get(self.path, self.data, dict(
            entity='loans', customer_id=1, wearer_id=ids['home'],
        ))
        wearer_status = r.get(self.path, self.data, dict(
            entity='loans', customer_id=1, wearer_id=ids['home'], status='貸与中',
        ))
        expected_home = [ids['loan_home_again'], ids['loan_home_ll'], ids['loan_home_m']]
        self.assertEqual(self._loan_ids(wearer_only), expected_home)
        self.assertEqual(wearer_only['total'], 3)
        self.assertEqual(self._loan_ids(wearer_customer), expected_home)
        self.assertEqual(wearer_customer['total'], 3)
        self.assertEqual(self._loan_ids(wearer_status), expected_home[:2])
        self.assertEqual(wearer_status['total'], 2)
        returned = r.get(self.path, self.data, dict(
            entity='loans', wearer_id=ids['home'], status='返却済み',
        ))
        self.assertEqual(self._loan_ids(returned), [ids['loan_home_m']])
        self.assertEqual(returned['total'], 1)
        by_unit = r.get(self.path, self.data, dict(entity='loans', unit_id=ids['unit_m']))
        self.assertEqual(self._loan_ids(by_unit), [ids['loan_home_again'], ids['loan_home_m']])
        self.assertEqual(by_unit['total'], 2)
        by_id = r.get(self.path, self.data, dict(entity='loans', id=ids['loan_home_ll']))
        self.assertEqual(self._loan_ids(by_id), [ids['loan_home_ll']])
        self.assertEqual(by_id['total'], 1)
        all_loans = r.get(self.path, self.data, dict(entity='loans', customer_id=1))
        self.assertEqual(all_loans['total'], 4)
        self.assertEqual(
            self._loan_ids(all_loans),
            [ids['loan_home_again'], ids['loan_branch'], ids['loan_home_ll'], ids['loan_home_m']],
        )
        with self.assertRaises(ValueError):
            r.get(self.path, self.data, dict(entity='loans', wearer_id='abc'))

    def test_wearer_loans_sql_uses_loans_wearer_index(self):
        ids = self._seed()
        with r.connection(self.path) as c:
            count_plan = ' '.join(
                str(row[-1]) for row in c.execute(
                    'EXPLAIN QUERY PLAN SELECT count(*) FROM loans t INDEXED BY loans_wearer '
                    'WHERE t.customer_id IN (?) AND t.wearer_id=?',
                    (1, ids['home']),
                )
            )
            row_plan = ' '.join(
                str(row[-1]) for row in c.execute(
                    'EXPLAIN QUERY PLAN SELECT t.* FROM loans t INDEXED BY loans_wearer '
                    'JOIN units u ON u.id=t.unit_id JOIN wearers w ON w.id=t.wearer_id '
                    'JOIN contracts k ON k.id=t.contract_id '
                    'WHERE t.customer_id IN (?) AND t.wearer_id=? ORDER BY t.id DESC LIMIT ? OFFSET ?',
                    (1, ids['home'], 500, 0),
                )
            )
        self.assertIn('loans_wearer', count_plan)
        self.assertIn('loans_wearer', row_plan)


class LoansUnitIndexTest(unittest.TestCase):
    def test_initialize_creates_loans_unit_index(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / 'rental.sqlite3'
        r.initialize(path)
        with sqlite3.connect(path) as c:
            names = {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='index'")}
            version = c.execute("SELECT value FROM rental_meta WHERE key='schema_version'").fetchone()[0]
            sql = c.execute("SELECT sql FROM sqlite_master WHERE type='index' AND name='loans_unit'").fetchone()[0]
        self.assertIn('loans_unit', names)
        self.assertIn('unit_id', sql)
        self.assertEqual(version, '7')

    def test_existing_db_gets_loans_unit_on_next_initialize(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / 'old.sqlite3'
        old_schema = r.SCHEMA.replace('CREATE INDEX IF NOT EXISTS loans_unit ON loans(unit_id, id);\n', '')
        with sqlite3.connect(path) as c:
            c.executescript(old_schema)
            c.execute("UPDATE rental_meta SET value='7' WHERE key='schema_version'")
            c.execute(
                "INSERT INTO contracts(id,customer_id,name,kind,start_date,created_at,updated_at) "
                "VALUES(1,1,'既存契約','個人レンタル','2026-01-01','','')"
            )
            before = c.execute('SELECT id,name FROM contracts').fetchall()
        r.initialize(path)
        with sqlite3.connect(path) as c:
            names = {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='index'")}
            version = c.execute("SELECT value FROM rental_meta WHERE key='schema_version'").fetchone()[0]
            after = c.execute('SELECT id,name FROM contracts').fetchall()
        self.assertIn('loans_unit', names)
        self.assertEqual(version, '7')
        self.assertEqual(after, before)


if __name__ == '__main__':
    unittest.main()
