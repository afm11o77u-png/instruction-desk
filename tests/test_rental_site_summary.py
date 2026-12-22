"""概要の拠点別集計（ダミーデータのみ）。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from rental_management import service as r


class SiteSummaryTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='顧客A')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M', 'L'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='')],
            sites=[
                dict(id='s1', customer_id=1, name='本店'),
                dict(id='s2', customer_id=1, name='支店'),
            ],
            department_orders={
                1: dict(all=['営業', '管理', '倉庫'], sites={'s1': ['営業', '管理'], 's2': ['倉庫']}),
            },
            presets=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body):
        return r.save(self.path, self.data, self.owner, body)

    def contract(self, name, service_type):
        return self.save(dict(
            entity='contract', customer_id=1, name=name, kind='個人レンタル',
            service_type=service_type, start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=1)],
        ))['id']

    def wearer(self, code, site_id, contracts, status='在籍'):
        return self.save(dict(
            entity='wearer', customer_id=1, employee_code=code, name='着用' + code,
            status=status, site_id=site_id, contract_ids=contracts,
        ))['id']

    def unit(self, barcode, size='M', allow_off_master_size=0, ownership='自社所有'):
        body = dict(
            entity='unit', customer_id=1, barcode=barcode, customer_product_id=10,
            size=size, status='待機', ownership=ownership,
        )
        if allow_off_master_size:
            body['allow_off_master_size'] = 1
        return self.save(body)['id']

    def test_site_summary_uses_same_loan_rules_and_issued_units_only(self):
        rental = self.contract('レンタル契約', 'レンタル')
        lease = self.contract('リース契約', 'リース')
        cl = self.contract('CL契約', 'CL')
        home = self.wearer('H1', 's1', [rental, lease, cl])
        retired = self.wearer('H2', 's1', [rental])
        branch = self.wearer('B1', 's2', [rental])

        issued = [
            (home, rental, 'issue', 'R1', 'M', 0, '自社所有'),
            (home, lease, 'issue', 'L1', 'M', 0, '自社所有'),
            (home, cl, 'assign', 'C1', 'M', 0, '顧客所有'),
            (retired, rental, 'issue', 'R2', 'LL', 1, '自社所有'),
            (branch, rental, 'issue', 'R3', 'M', 0, '自社所有'),
        ]
        for i, (wearer_id, contract, action, barcode, size, off, ownership) in enumerate(issued, start=1):
            unit = self.unit(barcode, size=size, allow_off_master_size=off, ownership=ownership)
            self.save(dict(
                entity='loan', action=action, unit_id=unit, wearer_id=wearer_id,
                contract_id=contract, issued_date='2026-11-0' + str(i),
            ))
        retired_row = r.get(self.path, self.data, dict(entity='wearers', id=retired))['rows'][0]
        self.save(dict(retired_row, entity='wearer', status='退職', contract_ids=[rental]))
        self.unit('STOCK')
        self.unit('OFF-STOCK', size='LL', allow_off_master_size=1)

        company = r.get(self.path, self.data, dict(entity='summary', customer_id=1))
        self.assertEqual(company['sites'], 2)
        self.assertEqual(company['active_wearers'], 2)
        self.assertEqual(company['units'], 7)
        self.assertEqual(company['in_use'], 5)
        self.assertEqual(company['return_pending'], 1)
        self.assertEqual(company['off_master_size'], 2)
        self.assertNotIn('departments', company)
        self.assertNotIn('site_id', company)

        home_sum = r.get(self.path, self.data, dict(entity='summary', customer_id=1, site_id='s1'))
        self.assertEqual(home_sum['departments'], 2)
        self.assertEqual(home_sum['active_wearers'], 1)
        self.assertEqual(home_sum['units'], 4)
        self.assertEqual(home_sum['loaned'], 3)
        self.assertEqual(home_sum['assigned'], 1)
        self.assertEqual(home_sum['in_use'], 4)
        self.assertEqual(
            home_sum['in_use_by_service'],
            [
                dict(service_type='レンタル', count=2),
                dict(service_type='リース', count=1),
                dict(service_type='CL', count=1),
            ],
        )
        self.assertEqual(home_sum['return_pending'], 1)
        self.assertEqual(home_sum['off_master_size'], 1)
        self.assertEqual(home_sum['site_id'], 's1')

        branch_sum = r.get(self.path, self.data, dict(entity='summary', customer_id=1, site_id='s2'))
        self.assertEqual(branch_sum['departments'], 1)
        self.assertEqual(branch_sum['active_wearers'], 1)
        self.assertEqual(branch_sum['units'], 1)
        self.assertEqual(branch_sum['in_use'], 1)
        self.assertEqual(branch_sum['return_pending'], 0)
        self.assertEqual(branch_sum['off_master_size'], 0)

        again = r.get(self.path, self.data, dict(entity='summary', customer_id=1))
        self.assertEqual(again['sites'], company['sites'])
        self.assertEqual(again['units'], company['units'])
        self.assertEqual(again['in_use'], company['in_use'])

        bundled = r.get(self.path, self.data, dict(entity='summary', customer_id=1, include_sites=1))
        self.assertEqual({k: bundled[k] for k in company}, company)
        self.assertEqual(bundled['site_summaries']['s1'], home_sum)
        self.assertEqual(bundled['site_summaries']['s2'], branch_sum)


if __name__ == '__main__':
    unittest.main()
