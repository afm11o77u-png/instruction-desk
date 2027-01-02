"""タブ読み込み高速化後も集計結果が変わらないこと（ダミーデータのみ）。"""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

import cleaning_sort
from rental_management import rental_fees as fees
from rental_management import service as r
from tools.time_rental_tab_apis import build_dummy


class TabLoadSpeedCorrectnessTest(unittest.TestCase):
    def setUp(self):
        self.temp, self.rental, self.sort, self.data = build_dummy(
            wearers=240,
            units=720,
            sites=4,
            transfers=40,
            deliveries=360,
            other_customers=2,
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_include_sites_matches_individual_site_summaries(self):
        bundled = r.get(self.rental, self.data, dict(entity='summary', customer_id=1, include_sites=1))
        company = r.get(self.rental, self.data, dict(entity='summary', customer_id=1))
        self.assertEqual({k: bundled[k] for k in company}, company)
        for site in self.data['sites']:
            if site['customer_id'] != 1:
                continue
            individual = r.get(self.rental, self.data, dict(entity='summary', customer_id=1, site_id=site['id']))
            self.assertEqual(bundled['site_summaries'][site['id']], individual)

    def test_invoice_company_matches_sum_of_site_blocks(self):
        company = fees.rental_invoice_state(
            self.rental, self.data, dict(customer_id=1, month='2026-12', kind='リース', scope='company'), self.sort,
        )
        split = fees.rental_invoice_state(
            self.rental, self.data, dict(customer_id=1, month='2026-12', kind='リース', scope='site'), self.sort,
        )
        site_totals = [int(block.get('total') or 0) for block in company.get('sites') or []]
        self.assertEqual(company['total'], sum(int(block.get('subtotal') or 0) for block in company.get('sites') or []) + company['tax'])
        self.assertEqual(
            [int(item.get('total') or 0) for item in split.get('invoices') or []],
            site_totals[:len(split.get('invoices') or [])],
        )
        rental = fees.rental_invoice_state(
            self.rental, self.data, dict(customer_id=1, month='2026-12', kind='レンタル', scope='site'), self.sort,
        )
        rental_sum = sum(int(item.get('subtotal') or 0) for item in rental.get('invoices') or [])
        self.assertEqual(rental_sum, sum(int(item.get('monthly_subtotal') or 0) + int(item.get('cleaning_subtotal') or 0) for item in rental.get('invoices') or []))

    def test_roster_and_fees_are_stable_across_repeated_reads(self):
        first = r.wearer_roster(self.rental, self.data, dict(customer_id=1, department='all'))
        second = r.wearer_roster(self.rental, self.data, dict(customer_id=1, department='all'))
        self.assertEqual(first['total'], 240)
        self.assertEqual(first['total'], second['total'])
        self.assertEqual(
            [(row['id'], row['unreturned_count'], len(row['items'])) for row in first['rows']],
            [(row['id'], row['unreturned_count'], len(row['items'])) for row in second['rows']],
        )
        fees_a = fees.rental_fees_state(
            self.rental, self.data, dict(customer_id=1, month='2026-12', kind='レンタル', site_id='all'), self.sort,
        )
        fees_b = fees.rental_fees_state(
            self.rental, self.data, dict(customer_id=1, month='2026-12', kind='レンタル', site_id='all'), self.sort,
        )
        self.assertEqual(fees_a['subtotal'], fees_b['subtotal'])
        self.assertEqual(fees_a['people'], fees_b['people'])
        self.assertGreater(fees_a['subtotal'], 0)

    def test_site_summary_counts_loans_without_units_like_legacy(self):
        with sqlite3.connect(self.rental) as c:
            c.execute('PRAGMA foreign_keys=OFF')
            wearer = c.execute('SELECT id, site_id FROM wearers WHERE customer_id=1 ORDER BY id LIMIT 1').fetchone()
            contract = c.execute('SELECT id FROM contracts WHERE customer_id=1 ORDER BY id LIMIT 1').fetchone()
            c.execute(
                'INSERT INTO loans(customer_id,unit_id,wearer_id,contract_id,issued_date,returned_date,issued_snapshot,return_notes,version,created_at,updated_at,relation_type) '
                'VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                (1, 999999, wearer[0], contract[0], '2026-01-01', None, '{}', '', 1, '2026-01-01T00:00:00', '2026-01-01T00:00:00', '貸与'),
            )
            c.commit()
        bundled = r.get(self.rental, self.data, dict(entity='summary', customer_id=1, include_sites=1))
        individual = r.get(self.rental, self.data, dict(entity='summary', customer_id=1, site_id=wearer[1]))
        self.assertEqual(bundled['site_summaries'][wearer[1]], individual)
        self.assertGreaterEqual(individual['loaned'], 1)

    def test_speed_indexes_are_additive(self):
        with sqlite3.connect(self.rental) as c:
            names = {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        self.assertIn('wearers_customer_site', names)
        r._ensure_list_speed_indexes(self.rental)
        with sqlite3.connect(self.rental) as c:
            again = {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        self.assertEqual(names, again)


class ExistingDbIndexMigrationTest(unittest.TestCase):
    def test_ensure_adds_site_index_without_dropping_rows(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / 'rental.sqlite3'
        r.initialize(path)
        with sqlite3.connect(path) as c:
            c.execute('DROP INDEX IF EXISTS wearers_customer_site')
            c.execute(
                'INSERT INTO wearers(customer_id,employee_code,name,site_id,department,status,joined_date,version,created_at,updated_at) '
                'VALUES(1,?,?,?,?,?,?,1,?,?)',
                ('E1', '着用者1', 's1', '部署A', '在籍', '2026-01-01', '2026-01-01T00:00:00', '2026-01-01T00:00:00'),
            )
            c.commit()
            before = c.execute('SELECT count(*) FROM wearers').fetchone()[0]
        r._ensure_list_speed_indexes(path)
        with sqlite3.connect(path) as c:
            names = {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='index'")}
            after = c.execute('SELECT count(*) FROM wearers').fetchone()[0]
        self.assertIn('wearers_customer_site', names)
        self.assertEqual(before, after)
        self.assertEqual(after, 1)


if __name__ == '__main__':
    unittest.main()
