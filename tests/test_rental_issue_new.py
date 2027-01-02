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
            products=[
                dict(id=1, code='A01', name='白衣', color='白', sizes=['M', 'L']),
                dict(id=2, code='A02', name='帽子', color='白', sizes=['F']),
            ],
            handles=[
                dict(id=10, customer_id=1, product_id=1, embroidery=''),
                dict(id=11, customer_id=1, product_id=2, embroidery=''),
                dict(id=20, customer_id=2, product_id=1, embroidery=''),
            ],
            sites=[],
            presets=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body, user=None):
        return r.save(self.path, self.data, user or self.owner, body)

    def get(self, entity, **kwargs):
        return r.get(self.path, self.data, dict(entity=entity, **kwargs))

    def contract(self, name, handle=10, cid=1, service_type='レンタル', default_ownership=None):
        body = dict(
            entity='contract', customer_id=cid, name=name, kind='個人レンタル',
            service_type=service_type, start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=handle, quantity=3)],
        )
        if default_ownership is not None:
            body['default_ownership'] = default_ownership
        return self.save(body)['id']

    def wearer(self, code, contracts, cid=1):
        return self.save(dict(
            entity='wearer', customer_id=cid, employee_code=code, name='着用' + code,
            status='在籍', contract_ids=contracts,
        ))['id']

    def seed_rental(self):
        k = self.contract('通常')
        w = self.wearer('E1', [k])
        return k, w

    def issue_new(self, wearer, handle=10, cid=1, **extra):
        body = dict(
            entity='loan', action='issue_new', customer_id=cid, wearer_id=wearer,
            customer_product_id=handle, size='M' if handle != 11 else 'F',
            issued_date='2026-11-01',
        )
        body.update(extra)
        return self.save(body)

    def test_issue_new_auto_barcode_and_loan(self):
        k, w = self.seed_rental()
        res = self.issue_new(w)
        self.assertEqual(res['barcode'], '80000001')
        self.assertTrue(res['asset_code'].startswith('RU-'))
        self.assertNotEqual(res['barcode'], res['asset_code'])
        self.assertEqual(self.get('loans', status='使用中', wearer_id=w)['total'], 1)
        loan = self.get('loans', id=res['id'])['rows'][0]
        self.assertEqual(loan['contract_id'], k)
        unit = self.get('units', id=res['unit_id'])['rows'][0]
        self.assertEqual(unit['barcode'], res['barcode'])
        self.assertEqual(unit['asset_code'], res['asset_code'])
        self.assertEqual(unit['ownership'], '自社所有')

    def test_issue_new_without_contract_id_or_ownership_or_barcode(self):
        k, w = self.seed_rental()
        other = self.contract('別契約', handle=11)
        res = self.save(dict(
            entity='loan', action='issue_new', customer_id=1, wearer_id=w,
            customer_product_id=10, size='M', issued_date='2026-11-01',
            contract_id=other, ownership='その他', barcode='MANUAL-1',
        ))
        loan = self.get('loans', id=res['id'])['rows'][0]
        self.assertEqual(loan['contract_id'], k)
        self.assertEqual(res['barcode'], '80000001')
        unit = self.get('units', id=res['unit_id'])['rows'][0]
        self.assertEqual(unit['ownership'], '自社所有')

    def test_issue_new_picks_smallest_contract_id_for_shared_product(self):
        later = self.contract('後契約', service_type='CL')
        earlier = self.contract('先契約', service_type='レンタル')
        self.assertLess(later, earlier)
        w = self.wearer('E9', [later, earlier])
        res = self.issue_new(w)
        loan = self.get('loans', id=res['id'])['rows'][0]
        self.assertEqual(loan['contract_id'], later)

    def test_issue_new_rejects_product_outside_wearer_contracts(self):
        k, w = self.seed_rental()
        before = self.get('units')['total']
        with self.assertRaisesRegex(ValueError, '利用契約の対象'):
            self.issue_new(w, handle=11)
        self.assertEqual(self.get('units')['total'], before)
        self.assertEqual(self.get('loans')['total'], 0)

    def test_issue_new_requires_wearer_contract(self):
        w = self.wearer('E0', [])
        with self.assertRaisesRegex(ValueError, '先に着用者へ利用契約を付けてください。'):
            self.issue_new(w)

    def test_issue_new_rolls_back_on_loan_failure(self):
        k = self.contract('CL契約', service_type='CL')
        w = self.wearer('E2', [k])
        before = self.get('units')['total']
        with self.assertRaises(ValueError):
            self.issue_new(w, issued_date='2025-01-01')
        self.assertEqual(self.get('units')['total'], before)
        self.assertEqual(self.get('loans')['total'], 0)

    def test_issue_new_cl_unconfirmed_default_ownership_still_assigns(self):
        k = self.contract('CL契約', service_type='CL', default_ownership='未確認')
        w = self.wearer('E3', [k])
        res = self.issue_new(w)
        unit = self.get('units', id=res['unit_id'])['rows'][0]
        self.assertNotEqual(unit['ownership'], '未確認')
        loan = self.get('loans', id=res['id'])['rows'][0]
        self.assertEqual(loan['relation_type'], '着用登録')
        self.assertEqual(loan['contract_id'], k)

    def test_issue_new_uses_contract_default_ownership(self):
        k = self.contract('顧客契約', default_ownership='顧客所有')
        w = self.wearer('E4', [k])
        res = self.issue_new(w, ownership='自社所有')
        unit = self.get('units', id=res['unit_id'])['rows'][0]
        self.assertEqual(unit['ownership'], '顧客所有')

    def test_issue_new_rejects_out_of_period(self):
        k, w = self.seed_rental()
        before = self.get('units')['total']
        with self.assertRaises(ValueError):
            self.issue_new(w, issued_date='2025-01-01')
        self.assertEqual(self.get('units')['total'], before)

    def test_issue_new_barcode_increments_and_ignores_five_start(self):
        k, w = self.seed_rental()
        self.save(dict(
            entity='unit', customer_id=1, barcode='50000099', customer_product_id=10, size='M',
            status='待機', ownership='自社所有',
        ))
        first = self.issue_new(w)
        self.assertEqual(first['barcode'], '80000001')
        second = self.issue_new(w, issued_date='2026-11-02')
        self.assertEqual(second['barcode'], '80000002')

    def test_issue_new_barcode_is_global_and_skips_used(self):
        k1, w1 = self.seed_rental()
        k2 = self.contract('顧客B契約', handle=20, cid=2)
        w2 = self.wearer('B1', [k2], cid=2)
        first = self.issue_new(w1)
        self.assertEqual(first['barcode'], '80000001')
        self.save(dict(
            entity='unit', customer_id=2, barcode='80000002', customer_product_id=20, size='M',
            status='待機', ownership='自社所有',
        ))
        second = self.issue_new(w2, handle=20, cid=2)
        self.assertEqual(second['barcode'], '80000003')

    def test_issue_new_continues_from_existing_eight_digit(self):
        k, w = self.seed_rental()
        self.save(dict(
            entity='unit', customer_id=1, barcode='80000007', customer_product_id=10, size='L',
            status='待機', ownership='自社所有',
        ))
        res = self.issue_new(w)
        self.assertEqual(res['barcode'], '80000008')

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

    def test_unit_auto_barcode_ignores_issue_sequence(self):
        k, w = self.seed_rental()
        issued = self.issue_new(w)
        self.assertEqual(issued['barcode'], '80000001')
        res = self.save(dict(
            entity='unit', customer_id=1, barcode='', customer_product_id=10, size='M',
            status='待機', ownership='自社所有',
        ))
        self.assertEqual(res['barcode'], '50000001')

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

    def test_wearer_contracts_include_product_ids(self):
        k, w = self.seed_rental()
        row = self.get('wearers', id=w)['rows'][0]
        self.assertEqual(row['contracts'][0]['id'], k)
        self.assertEqual(row['contracts'][0]['customer_product_ids'], [10])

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

    def test_issue_new_quantity_is_atomic(self):
        k, w = self.seed_rental()
        res = self.issue_new(w, quantity=3)
        self.assertEqual(len(res['rows']), 3)
        barcodes = [row['barcode'] for row in res['rows']]
        self.assertEqual(barcodes, ['80000001', '80000002', '80000003'])
        self.assertEqual(self.get('loans', status='使用中', wearer_id=w)['total'], 3)
        with self.assertRaises(ValueError):
            self.issue_new(w, quantity=0)
        self.assertEqual(self.get('loans', status='使用中', wearer_id=w)['total'], 3)

    def test_warehouse_cannot_issue_new(self):
        k, w = self.seed_rental()
        with self.assertRaises(PermissionError):
            self.save(dict(
                entity='loan', action='issue_new', customer_id=1, wearer_id=w, contract_id=k,
                customer_product_id=10, size='M', ownership='自社所有', issued_date='2026-11-01',
            ), user=self.warehouse)


if __name__ == '__main__':
    unittest.main()
