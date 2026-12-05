"""ユニフォーム管理: 顧客選択起点の API（customer_counts / 退職者の返却待ち）。"""
import copy
import tempfile
import unittest
from pathlib import Path
from rental_management import service as r


class RentalCustomerFirstApiTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='顧客A'), dict(id=2, name='顧客B'), dict(id=3, name='顧客C')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['S', 'M']),
                      dict(id=2, code='B01', name='パンツ', color='白', sizes=['L'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='刺繍'),
                     dict(id=20, customer_id=2, product_id=2, embroidery='')],
            sites=[dict(id='site1', customer_id=1, name='札幌店')],
            presets=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body, user=None, data=None):
        return r.save(self.path, data or self.data, user or self.owner, body)['id']

    def get(self, entity, **kwargs):
        return r.get(self.path, self.data, dict(entity=entity, **kwargs))

    def test_customer_counts_scoped_and_grouped(self):
        k1 = self.save(dict(entity='contract', customer_id=1, name='契約A', kind='個人レンタル',
                            start_date='2026-01-01', end_date='', active=True,
                            lines=[dict(customer_product_id=10, quantity=3)]))
        self.save(dict(entity='wearer', customer_id=1, employee_code='E1', name='着用A',
                       status='在籍', contract_ids=[k1]))
        self.save(dict(entity='unit', customer_id=1, barcode='U1', customer_product_id=10,
                       size='M', status='待機'))
        k2 = self.save(dict(entity='contract', customer_id=2, name='契約B', kind='個人レンタル',
                            start_date='2026-01-01', end_date='', active=True,
                            lines=[dict(customer_product_id=20, quantity=2)]))
        self.save(dict(entity='wearer', customer_id=2, employee_code='E2', name='着用B',
                       status='在籍', contract_ids=[k2]))

        rows = {x['customer_id']: x for x in self.get('customer_counts')['rows']}
        self.assertEqual(set(rows), {1, 2, 3})
        self.assertEqual(rows[1]['contracts'], 1)
        self.assertEqual(rows[1]['wearers'], 1)
        self.assertEqual(rows[1]['units'], 1)
        self.assertEqual(rows[2]['contracts'], 1)
        self.assertEqual(rows[2]['wearers'], 1)
        self.assertEqual(rows[3]['contracts'], 0)
        self.assertEqual(rows[3]['wearers'], 0)

        sales_only = copy.deepcopy(self.data)
        sales_only['customers'] = [dict(id=2, name='顧客B')]
        scoped = {x['customer_id']: x for x in r.get(self.path, sales_only, dict(entity='customer_counts'))['rows']}
        self.assertEqual(set(scoped), {2})
        self.assertEqual(scoped[2]['contracts'], 1)
        with self.assertRaises(PermissionError):
            r.get(self.path, sales_only, dict(entity='customer_counts', customer_id='1'))

    def test_loans_return_pending_status_filter(self):
        k = self.save(dict(entity='contract', customer_id=1, name='契約A', kind='個人レンタル',
                           start_date='2026-01-01', end_date='', active=True,
                           lines=[dict(customer_product_id=10, quantity=3)]))
        w_active = self.save(dict(entity='wearer', customer_id=1, employee_code='ACT', name='在籍者',
                                  status='在籍', contract_ids=[k]))
        w_left = self.save(dict(entity='wearer', customer_id=1, employee_code='LEFT', name='退職者',
                                status='在籍', contract_ids=[k]))
        u1 = self.save(dict(entity='unit', customer_id=1, barcode='UA', customer_product_id=10,
                            size='M', status='待機'))
        u2 = self.save(dict(entity='unit', customer_id=1, barcode='UB', customer_product_id=10,
                            size='M', status='待機'))
        loan_active = self.save(dict(entity='loan', action='issue', unit_id=u1, wearer_id=w_active,
                                     contract_id=k, issued_date='2026-11-01'))
        loan_left = self.save(dict(entity='loan', action='issue', unit_id=u2, wearer_id=w_left,
                                   contract_id=k, issued_date='2026-11-01'))
        old = self.get('wearers', id=w_left)['rows'][0]
        self.save(dict(old, entity='wearer', status='退職', left_date='2026-11-10'))

        pending = self.get('loans', status='退職者の返却待ち')
        self.assertEqual(pending['total'], 1)
        self.assertEqual(pending['rows'][0]['id'], loan_left)
        active = self.get('loans', status='貸与中')
        self.assertEqual(active['total'], 2)
        self.assertEqual(self.get('summary')['return_pending'], 1)
        # returned loan must not appear
        before = self.get('loans', id=loan_left)['rows'][0]
        self.save(dict(entity='loan', action='return', id=loan_left, version=before['version'],
                       returned_date='2026-11-12'))
        self.assertEqual(self.get('loans', status='退職者の返却待ち')['total'], 0)
        self.assertEqual(self.get('summary')['return_pending'], 0)
        self.assertEqual(self.get('loans', status='貸与中')['total'], 1)
        self.assertEqual(self.get('loans', status='貸与中')['rows'][0]['id'], loan_active)


if __name__ == '__main__':
    unittest.main()
