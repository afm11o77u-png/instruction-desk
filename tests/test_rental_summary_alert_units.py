"""概要カードの内訳一覧が集計件数と一致すること（ダミーデータのみ）。"""
from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

from rental_management import service as r


class SummaryAlertUnitsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='顧客A'), dict(id=2, name='顧客B')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M', 'L'])],
            handles=[
                dict(id=10, customer_id=1, product_id=1, embroidery=''),
                dict(id=20, customer_id=2, product_id=1, embroidery=''),
            ],
            sites=[
                dict(id='s1', customer_id=1, name='本店', parent_id='c1', kind='site'),
                dict(id='s2', customer_id=1, name='支店', parent_id='r1', kind='site'),
                dict(id='s3', customer_id=2, name='乙本店', parent_id='c2', kind='site'),
            ],
            org_nodes=[
                dict(id='c1', parent_id=None, kind='company', name='顧客A', customer_id=1),
                dict(id='s1', parent_id='c1', kind='site', name='本店', customer_id=1),
                dict(id='r1', parent_id='c1', kind='region', name='地方', customer_id=1),
                dict(id='s2', parent_id='r1', kind='site', name='支店', customer_id=1),
                dict(id='c2', parent_id=None, kind='company', name='顧客B', customer_id=2),
                dict(id='s3', parent_id='c2', kind='site', name='乙本店', customer_id=2),
            ],
            presets=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body, data=None):
        return r.save(self.path, data or self.data, self.owner, body)['id']

    def get(self, entity, **kwargs):
        return r.get(self.path, self.data, dict(entity=entity, **kwargs))

    def seed(self):
        rental = self.save(dict(
            entity='contract', customer_id=1, name='レンタル契約', kind='個人レンタル',
            service_type='レンタル', start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=4)],
        ))
        home = self.save(dict(
            entity='wearer', customer_id=1, employee_code='H1', staff_code='S001',
            name='本店太郎', department='営業', status='在籍', site_id='s1',
            contract_ids=[rental],
        ))
        retired = self.save(dict(
            entity='wearer', customer_id=1, employee_code='H2', staff_code='S002',
            name='退職花子', department='管理', status='在籍', site_id='s1',
            contract_ids=[rental],
        ))
        branch = self.save(dict(
            entity='wearer', customer_id=1, employee_code='B1', staff_code='S003',
            name='支店次郎', department='倉庫', status='在籍', site_id='s2',
            contract_ids=[rental],
        ))
        issued = [
            (home, 'R1', 'M', 0),
            (retired, 'R2', 'LL', 1),
            (branch, 'R3', 'M', 0),
        ]
        units = {}
        for i, (wearer_id, barcode, size, off) in enumerate(issued, start=1):
            body = dict(
                entity='unit', customer_id=1, barcode=barcode, customer_product_id=10,
                size=size, status='待機', ownership='自社所有',
            )
            if off:
                body['allow_off_master_size'] = 1
            unit = self.save(body)
            units[barcode] = unit
            self.save(dict(
                entity='loan', action='issue', unit_id=unit, wearer_id=wearer_id,
                contract_id=rental, issued_date='2026-11-0' + str(i),
            ))
        retired_row = self.get('wearers', id=retired)['rows'][0]
        self.save(dict(retired_row, entity='wearer', status='退職', left_date='2026-11-20', contract_ids=[rental]))
        stock = self.save(dict(
            entity='unit', customer_id=1, barcode='OFF-STOCK', customer_product_id=10,
            size='LL', status='待機', ownership='自社所有', allow_off_master_size=1,
        ))
        other_k = self.save(dict(
            entity='contract', customer_id=2, name='乙契約', kind='個人レンタル',
            service_type='レンタル', start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=20, quantity=1)],
        ))
        other_w = self.save(dict(
            entity='wearer', customer_id=2, employee_code='C1', name='乙着用',
            status='在籍', site_id='s3', contract_ids=[other_k],
        ))
        other_u = self.save(dict(
            entity='unit', customer_id=2, barcode='OTHER', customer_product_id=20,
            size='LL', status='待機', ownership='自社所有', allow_off_master_size=1,
        ))
        self.save(dict(
            entity='loan', action='issue', unit_id=other_u, wearer_id=other_w,
            contract_id=other_k, issued_date='2026-11-04',
        ))
        other_row = self.get('wearers', id=other_w)['rows'][0]
        self.save(dict(other_row, entity='wearer', status='退職', left_date='2026-11-21', contract_ids=[other_k]))
        return dict(retired=retired, units=units, stock=stock)

    def assert_list_matches(self, summary_kwargs, kind):
        summary = self.get('summary', **summary_kwargs)
        listing = self.get('summary_units', kind=kind, **summary_kwargs)
        expected = summary['return_pending'] if kind == 'return_pending' else summary['off_master_size']
        self.assertEqual(listing['total'], expected)
        self.assertEqual(len(listing['rows']), expected)
        self.assertEqual(listing['kind'], kind)
        return listing

    def test_alert_lists_match_summary_counts_and_scope(self):
        seeded = self.seed()
        company_pending = self.assert_list_matches(dict(customer_id=1), 'return_pending')
        company_off = self.assert_list_matches(dict(customer_id=1), 'off_master_size')
        self.assertEqual(company_pending['total'], 1)
        self.assertEqual(company_off['total'], 2)
        pending = company_pending['rows'][0]
        self.assertEqual(pending['wearer_id'], seeded['retired'])
        self.assertEqual(pending['staff_code'], 'S002')
        self.assertEqual(pending['wearer_name'], '退職花子')
        self.assertEqual(pending['department'], '管理')
        self.assertEqual(pending['site_id'], 's1')
        self.assertEqual(pending['barcode'], 'R2')
        self.assertEqual(pending['size'], 'LL')
        self.assertEqual(pending['left_date'], '2026-11-20')
        barcodes = {row['barcode'] for row in company_off['rows']}
        self.assertEqual(barcodes, {'R2', 'OFF-STOCK'})
        stock = next(row for row in company_off['rows'] if row['barcode'] == 'OFF-STOCK')
        self.assertIsNone(stock['wearer_id'])

        home_pending = self.assert_list_matches(dict(customer_id=1, site_id='s1'), 'return_pending')
        home_off = self.assert_list_matches(dict(customer_id=1, site_id='s1'), 'off_master_size')
        self.assertEqual(home_pending['total'], 1)
        self.assertEqual(home_off['total'], 1)
        self.assertEqual(home_off['rows'][0]['barcode'], 'R2')

        branch_pending = self.assert_list_matches(dict(customer_id=1, site_id='s2'), 'return_pending')
        branch_off = self.assert_list_matches(dict(customer_id=1, site_id='s2'), 'off_master_size')
        self.assertEqual(branch_pending['total'], 0)
        self.assertEqual(branch_off['total'], 0)

        region_pending = self.assert_list_matches(dict(customer_id=1, category_id='r1'), 'return_pending')
        region_off = self.assert_list_matches(dict(customer_id=1, category_id='r1'), 'off_master_size')
        self.assertEqual(region_pending['total'], 0)
        self.assertEqual(region_off['total'], 0)

        other = self.assert_list_matches(dict(customer_id=2), 'return_pending')
        self.assertEqual(other['total'], 1)
        self.assertEqual(other['rows'][0]['barcode'], 'OTHER')

        scoped = copy.deepcopy(self.data)
        scoped['customers'] = [dict(id=2, name='顧客B')]
        with self.assertRaises(PermissionError):
            r.get(self.path, scoped, dict(entity='summary_units', kind='return_pending', customer_id=1))
        allowed = r.get(self.path, scoped, dict(entity='summary_units', kind='off_master_size', customer_id=2))
        self.assertEqual(allowed['total'], 1)
        self.assertEqual(allowed['rows'][0]['barcode'], 'OTHER')

        with self.assertRaisesRegex(ValueError, '内訳の種類'):
            self.get('summary_units', customer_id=1, kind='unknown')


if __name__ == '__main__':
    unittest.main()
