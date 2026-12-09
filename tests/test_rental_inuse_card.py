"""概要の「使用中」カード集計（取引区分内訳・ダミーデータ）。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from rental_management import service as r


class InUseCardTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='顧客A'), dict(id=2, name='顧客B')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[
                dict(id=10, customer_id=1, product_id=1, embroidery=''),
                dict(id=20, customer_id=2, product_id=1, embroidery=''),
            ],
            sites=[dict(id='s1', customer_id=1, name='本店')],
            presets=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body):
        return r.save(self.path, self.data, self.owner, body)

    def contract(self, name, service_type, handle=10, cid=1):
        return self.save(dict(
            entity='contract', customer_id=cid, name=name, kind='個人レンタル',
            service_type=service_type, start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=handle, quantity=1)],
        ))['id']

    def wearer(self, code, contracts):
        return self.save(dict(
            entity='wearer', customer_id=1, employee_code=code, name='着用' + code,
            status='在籍', contract_ids=contracts,
        ))['id']

    def unit(self, barcode, ownership='自社所有'):
        return self.save(dict(
            entity='unit', customer_id=1, barcode=barcode, customer_product_id=10,
            size='M', status='待機', ownership=ownership,
        ))['id']

    def test_in_use_total_and_service_breakdown(self):
        rental = self.contract('レンタル契約', 'レンタル')
        lease = self.contract('リース契約', 'リース')
        cl = self.contract('CL契約', 'CL')
        w = self.wearer('E1', [rental, lease, cl])
        # レンタル×2（貸与）、リース×1（貸与）、CL×1（着用登録）
        for i, (contract, action, barcode, ownership) in enumerate([
            (rental, 'issue', 'R1', '自社所有'),
            (rental, 'issue', 'R2', '自社所有'),
            (lease, 'issue', 'L1', '自社所有'),
            (cl, 'assign', 'C1', '顧客所有'),
        ], start=1):
            unit = self.unit(barcode, ownership)
            self.save(dict(
                entity='loan', action=action, unit_id=unit, wearer_id=w,
                contract_id=contract, issued_date='2026-11-0' + str(i),
            ))

        summary = r.get(self.path, self.data, dict(entity='summary', customer_id=1))
        self.assertEqual(summary['loaned'], 3)
        self.assertEqual(summary['assigned'], 1)
        self.assertEqual(summary['in_use'], 4)
        self.assertEqual(
            summary['in_use_by_service'],
            [
                dict(service_type='レンタル', count=2),
                dict(service_type='リース', count=1),
                dict(service_type='CL', count=1),
            ],
        )
        # クリーニングのみ・その他は0件なら出ない
        types = [x['service_type'] for x in summary['in_use_by_service']]
        self.assertNotIn('クリーニングのみ', types)
        self.assertNotIn('その他', types)

        overall = r.get(self.path, self.data, dict(entity='summary'))
        self.assertEqual(overall['in_use'], 4)
        self.assertEqual(overall['in_use_by_service'][0]['service_type'], 'レンタル')

    def test_always_shows_rental_lease_cl_zeros(self):
        # 使用中0件でもレンタル／リース／CLは0で出し、クリーニングのみ・その他は出さない
        summary = r.get(self.path, self.data, dict(entity='summary', customer_id=2))
        self.assertEqual(summary['in_use'], 0)
        self.assertEqual(
            summary['in_use_by_service'],
            [
                dict(service_type='レンタル', count=0),
                dict(service_type='リース', count=0),
                dict(service_type='CL', count=0),
            ],
        )
        types = [x['service_type'] for x in summary['in_use_by_service']]
        self.assertNotIn('クリーニングのみ', types)
        self.assertNotIn('その他', types)

    def test_zero_optional_services_omitted_with_always_rows(self):
        rental = self.contract('レンタル契約', 'レンタル')
        w = self.wearer('E2', [rental])
        unit = self.unit('ONLY1')
        self.save(dict(
            entity='loan', action='issue', unit_id=unit, wearer_id=w,
            contract_id=rental, issued_date='2026-11-01',
        ))
        summary = r.get(self.path, self.data, dict(entity='summary', customer_id=1))
        self.assertEqual(summary['in_use'], 1)
        self.assertEqual(
            summary['in_use_by_service'],
            [
                dict(service_type='レンタル', count=1),
                dict(service_type='リース', count=0),
                dict(service_type='CL', count=0),
            ],
        )

    def test_rental_issue_creates_loan_not_assign(self):
        rental = self.contract('レンタル契約', 'レンタル')
        w = self.wearer('E3', [rental])
        unit = self.unit('RENT1')
        loan_id = self.save(dict(
            entity='loan', action='issue', unit_id=unit, wearer_id=w,
            contract_id=rental, issued_date='2026-11-01',
        ))['id']
        row = r.get(self.path, self.data, dict(entity='loans', id=loan_id))['rows'][0]
        self.assertEqual(row['relation_type'], '貸与')
        with self.assertRaises(ValueError):
            self.save(dict(
                entity='loan', action='assign', unit_id=self.unit('RENT2'),
                wearer_id=w, contract_id=rental, issued_date='2026-11-02',
            ))
        # issue_new もレンタルなら貸与
        created = self.save(dict(
            entity='loan', action='issue_new', customer_id=1, wearer_id=w,
            contract_id=rental, customer_product_id=10, size='M',
            ownership='自社所有', issued_date='2026-11-03',
        ))
        loan2 = r.get(self.path, self.data, dict(entity='loans', id=created['id']))['rows'][0]
        self.assertEqual(loan2['relation_type'], '貸与')


if __name__ == '__main__':
    unittest.main()
