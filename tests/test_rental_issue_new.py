"""着用者からの個体＋貸与一括（issue_new）とバーコード自動採番。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from rental_management import service as r


class IssueNewTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.warehouse = dict(id=2, name='倉庫', role='warehouse', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='顧客A'), dict(id=2, name='顧客B')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M', 'L'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery=''), dict(id=20, customer_id=2, product_id=1, embroidery='')],
            sites=[],
            presets=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body, user=None):
        return r.save(self.path, self.data, user or self.owner, body)

    def get(self, entity, **kwargs):
        return r.get(self.path, self.data, dict(entity=entity, **kwargs))

    def seed_rental(self):
        k = self.save(dict(
            entity='contract', customer_id=1, name='通常', kind='個人レンタル',
            start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=3)],
        ))['id']
        w = self.save(dict(
            entity='wearer', customer_id=1, employee_code='E1', name='山田',
            status='在籍', contract_ids=[k],
        ))['id']
        return k, w

    def test_issue_new_auto_barcode_and_loan(self):
        k, w = self.seed_rental()
        res = self.save(dict(
            entity='loan', action='issue_new', customer_id=1, wearer_id=w, contract_id=k,
            customer_product_id=10, size='M', ownership='自社所有', issued_date='2026-11-01', barcode='',
        ))
        self.assertEqual(res['barcode'], '50000001')
        self.assertTrue(res['asset_code'].startswith('RU-'))
        self.assertNotEqual(res['barcode'], res['asset_code'])
        self.assertEqual(self.get('loans', status='使用中', wearer_id=w)['total'], 1)
        unit = self.get('units', id=res['unit_id'])['rows'][0]
        self.assertEqual(unit['barcode'], res['barcode'])
        self.assertEqual(unit['asset_code'], res['asset_code'])

    def test_issue_new_rolls_back_on_loan_failure(self):
        k = self.save(dict(
            entity='contract', customer_id=1, name='CL契約', kind='その他', service_type='CL',
            start_date='2026-01-01', active=True, lines=[dict(customer_product_id=10, quantity=2)],
        ))['id']
        w = self.save(dict(
            entity='wearer', customer_id=1, employee_code='E2', name='佐藤',
            status='在籍', contract_ids=[k],
        ))['id']
        before = self.get('units')['total']
        with self.assertRaises(ValueError):
            self.save(dict(
                entity='loan', action='issue_new', customer_id=1, wearer_id=w, contract_id=k,
                customer_product_id=10, size='M', ownership='未確認', issued_date='2026-11-01',
            ))
        self.assertEqual(self.get('units')['total'], before)
        self.assertEqual(self.get('loans')['total'], 0)

    def test_issue_new_rejects_out_of_period(self):
        k, w = self.seed_rental()
        before = self.get('units')['total']
        with self.assertRaises(ValueError):
            self.save(dict(
                entity='loan', action='issue_new', customer_id=1, wearer_id=w, contract_id=k,
                customer_product_id=10, size='M', ownership='自社所有', issued_date='2025-01-01',
            ))
        self.assertEqual(self.get('units')['total'], before)

    def test_unit_empty_barcode_auto(self):
        self.seed_rental()
        res = self.save(dict(
            entity='unit', customer_id=1, barcode='', customer_product_id=10, size='M',
            status='待機', ownership='自社所有',
        ))
        row = self.get('units', id=res['id'])['rows'][0]
        self.assertEqual(row['barcode'], '50000001')
        self.assertTrue(row['asset_code'].startswith('RU-'))
        self.assertNotEqual(row['barcode'], row['asset_code'])

    def test_auto_barcode_increments_from_existing_five_digit(self):
        self.seed_rental()
        self.save(dict(
            entity='unit', customer_id=1, barcode='50000007', customer_product_id=10, size='M',
            status='待機', ownership='自社所有',
        ))
        # non-pattern barcodes must not affect the sequence
        self.save(dict(
            entity='unit', customer_id=1, barcode='UNIT-X', customer_product_id=10, size='L',
            status='待機', ownership='自社所有',
        ))
        res = self.save(dict(
            entity='unit', customer_id=1, barcode='', customer_product_id=10, size='M',
            status='待機', ownership='自社所有',
        ))
        self.assertEqual(res['barcode'], '50000008')
        self.assertTrue(res['asset_code'].startswith('RU-'))

    def test_lookup_and_issue_existing(self):
        k, w = self.seed_rental()
        u = self.save(dict(
            entity='unit', customer_id=1, barcode='EXIST-1', customer_product_id=10, size='M',
            status='待機', ownership='自社所有',
        ))['id']
        hit = self.get('units', customer_id=1, code='EXIST-1')
        self.assertEqual(hit['total'], 1)
        self.save(dict(entity='loan', action='issue', unit_id=u, wearer_id=w, contract_id=k, issued_date='2026-11-01'))
        with self.assertRaises(ValueError):
            self.save(dict(entity='loan', action='issue', unit_id=u, wearer_id=w, contract_id=k, issued_date='2026-11-02'))

    def test_warehouse_cannot_issue_new(self):
        k, w = self.seed_rental()
        with self.assertRaises(PermissionError):
            self.save(dict(
                entity='loan', action='issue_new', customer_id=1, wearer_id=w, contract_id=k,
                customer_product_id=10, size='M', ownership='自社所有', issued_date='2026-11-01',
            ), user=self.warehouse)


if __name__ == '__main__':
    unittest.main()
