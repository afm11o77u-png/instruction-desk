"""料金ページ: リース月額＋クリーニング、CL単価×点数（ダミーデータのみ）。"""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

import cleaning_sort
from rental_management import rental_fees as fees
from rental_management import service as r


class RentalFeeKindsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.path = self.root / 'rental.sqlite3'
        self.sort = self.root / 'cleaning_sort.sqlite3'
        r.initialize(self.path)
        cleaning_sort.initialize(self.sort)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.data = dict(
            customers=[
                dict(id=1, name='ダミー顧客甲'),
                dict(id=2, name='ダミー顧客乙'),
            ],
            products=[
                dict(id=1, code='A01', name='白衣', color='白', sizes=['M']),
                dict(id=2, code='A02', name='帽子', color='白', sizes=['M']),
                dict(id=3, code='A03', name='ズボン', color='紺', sizes=['M']),
            ],
            handles=[
                dict(id=10, customer_id=1, product_id=1, embroidery=''),
                dict(id=11, customer_id=1, product_id=2, embroidery=''),
                dict(id=12, customer_id=1, product_id=3, embroidery=''),
            ],
            sites=[dict(id='site-a', customer_id=1, name='本店')],
            presets=[],
            canWrite=True,
            common_contracts=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body):
        return r.save(self.path, self.data, self.owner, body)['id']

    def setup_unit(self, barcode, wearer_name, employee_code, service_type, handle=10):
        contract = self.save(dict(
            entity='contract', customer_id=1, name=service_type + '契約', kind='個人レンタル',
            service_type=service_type, start_date='2026-01-01', end_date='', active=True,
            default_ownership='顧客所有' if service_type in ('CL', 'クリーニングのみ') else '自社所有',
            lines=[dict(customer_product_id=handle, quantity=3)],
        ))
        wearer = self.save(dict(
            entity='wearer', customer_id=1, employee_code=employee_code, name=wearer_name,
            status='在籍', contract_ids=[contract], site_id='site-a', department='営業部',
            service_start_date='2026-01-01',
        ))
        unit = self.save(dict(
            entity='unit', customer_id=1, barcode=barcode, customer_product_id=handle, size='M', status='待機',
        ))
        action = 'assign' if service_type in ('CL', 'クリーニングのみ') else 'issue'
        self.save(dict(
            entity='loan', action=action, unit_id=unit, wearer_id=wearer,
            contract_id=contract, issued_date='2026-01-01',
        ))
        return dict(contract=contract, wearer=wearer, barcode=barcode)

    def set_source_ref(self, contract_id, ref):
        with sqlite3.connect(self.path) as conn:
            conn.execute('UPDATE contracts SET source_ref=? WHERE id=?', (ref, contract_id))
            conn.commit()

    def add_common_contract(self, ref, service_type, uniforms):
        self.data['common_contracts'].append(dict(
            ref=ref,
            customer_id=1,
            contract=dict(service_type=service_type, uniforms=uniforms),
        ))

    def add_confirmation(self, delivery_date):
        with sqlite3.connect(self.sort) as conn:
            cur = conn.execute(
                'INSERT INTO confirmations(customer_id,customer_name,delivery_date,confirmed_at,inbound_count,outbound_count,user_id,user_name) '
                'VALUES(?,?,?,?,?,?,?,?)',
                (1, 'ダミー顧客甲', delivery_date, delivery_date + ' 18:00:00', 1, 1, 1, '検証者'),
            )
            conn.commit()
            return cur.lastrowid

    def add_record(self, *, barcode, delivery_date, confirmation_id, product_name='白衣',
                   cancelled=0, confirmed=1, direction='出荷'):
        with sqlite3.connect(self.sort) as conn:
            conn.execute(
                'INSERT INTO records(barcode,direction,recorded_at,user_id,user_name,customer_id,customer_name,'
                'wearer_name,product_name,size,site_name,site_id,department,cancelled,confirmed,confirmation_id) '
                'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                (
                    barcode, direction, delivery_date + ' 10:00:00', 1, '検証者', 1, 'ダミー顧客甲',
                    '着用者', product_name, 'M', '本店', 'site-a', '営業部',
                    cancelled, confirmed, confirmation_id if confirmed else None,
                ),
            )
            conn.commit()

    def state(self, kind, month='2026-12'):
        return fees.rental_fees_state(
            self.path, self.data, dict(customer_id=1, month=month, kind=kind), self.sort,
        )

    def test_lease_adds_monthly_and_cleaning_and_zero_fee_counts(self):
        lease = self.setup_unit('FK1001', 'リース花子', 'L1', 'リース', handle=10)
        hat = self.setup_unit('FK1002', '帽子次郎', 'L2', 'リース', handle=11)
        pants = self.setup_unit('FK1003', 'ズボン三郎', 'L3', 'リース', handle=12)
        self.set_source_ref(lease['contract'], '1:dep:lease')
        self.set_source_ref(hat['contract'], '1:dep:hat')
        self.set_source_ref(pants['contract'], '1:dep:pants')
        self.add_common_contract('1:dep:lease', 'リース', [
            dict(customer_product_id=10, display_name='白衣', cleaning_fee=200),
        ])
        self.add_common_contract('1:dep:hat', 'リース', [
            dict(customer_product_id=11, display_name='帽子', cleaning_fee=0),
        ])
        self.add_common_contract('1:dep:pants', 'リース', [
            dict(customer_product_id=12, display_name='ズボン'),
        ])
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=lease['contract'],
            monthly_fee=10000, month='2026-12', kind='リース',
        ), self.sort)
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=hat['contract'],
            monthly_fee=10000, month='2026-12', kind='リース',
        ), self.sort)
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=pants['contract'],
            monthly_fee=10000, month='2026-12', kind='リース',
        ), self.sort)
        conf = self.add_confirmation('2026-12-10')
        self.add_record(barcode=lease['barcode'], delivery_date='2026-12-10', confirmation_id=conf, product_name='白衣')
        self.add_record(barcode=lease['barcode'], delivery_date='2026-12-10', confirmation_id=conf, product_name='白衣')
        self.add_record(barcode=hat['barcode'], delivery_date='2026-12-10', confirmation_id=conf, product_name='帽子')
        self.add_record(barcode=pants['barcode'], delivery_date='2026-12-10', confirmation_id=conf, product_name='ズボン')
        self.add_record(
            barcode=lease['barcode'], delivery_date='2026-12-10', confirmation_id=conf,
            product_name='白衣', cancelled=1,
        )
        self.add_record(
            barcode=lease['barcode'], delivery_date='2026-12-10', confirmation_id=conf,
            product_name='白衣', confirmed=0,
        )
        self.add_record(
            barcode=lease['barcode'], delivery_date='2026-12-10', confirmation_id=conf,
            product_name='白衣', direction='入荷',
        )

        payload = self.state('リース')
        self.assertEqual(payload['kind'], 'リース')
        self.assertEqual(payload['monthly_subtotal'], 30000)
        products = {row['product_name']: row for row in payload['cleaning_rows']}
        self.assertEqual(products['白衣']['quantity'], 2)
        self.assertEqual(products['白衣']['unit_price'], 200)
        self.assertEqual(products['白衣']['amount'], 400)
        self.assertFalse(products['白衣']['fee_unset'])
        self.assertEqual(products['帽子']['quantity'], 1)
        self.assertEqual(products['帽子']['unit_price'], 0)
        self.assertEqual(products['帽子']['amount'], 0)
        self.assertFalse(products['帽子']['fee_unset'])
        self.assertEqual(products['ズボン']['quantity'], 1)
        self.assertTrue(products['ズボン']['fee_unset'])
        self.assertIsNone(products['ズボン']['unit_price'])
        self.assertEqual(payload['cleaning_unset_count'], 1)
        self.assertEqual(payload['cleaning_subtotal'], 400)
        self.assertEqual(payload['subtotal'], 30400)
        self.assertEqual(payload['tax'], fees.tax_amount(30400))
        self.assertEqual(payload['total'], 30400 + payload['tax'])

        rental = self.state('レンタル')
        self.assertEqual(rental['people'], [])
        self.assertEqual(rental['cleaning_rows'], [])

    def test_cl_uses_unit_price_times_quantity_only(self):
        cleaning = self.setup_unit('FK2001', 'CL太郎', 'C1', 'CL', handle=10)
        only = self.setup_unit('FK2002', 'CL花子', 'C2', 'クリーニングのみ', handle=11)
        self.set_source_ref(cleaning['contract'], '1:dep:cl')
        self.set_source_ref(only['contract'], '1:dep:only')
        self.add_common_contract('1:dep:cl', 'CL', [
            dict(customer_product_id=10, display_name='白衣', cleaning_fee=150),
        ])
        self.add_common_contract('1:dep:only', 'クリーニングのみ', [
            dict(customer_product_id=11, display_name='帽子', cleaning_fee=80),
        ])
        conf = self.add_confirmation('2026-12-08')
        self.add_record(barcode=cleaning['barcode'], delivery_date='2026-12-08', confirmation_id=conf, product_name='白衣')
        self.add_record(barcode=cleaning['barcode'], delivery_date='2026-12-08', confirmation_id=conf, product_name='白衣')
        self.add_record(barcode=only['barcode'], delivery_date='2026-12-08', confirmation_id=conf, product_name='帽子')
        payload = self.state('CL')
        self.assertEqual(payload['kind'], 'CL')
        self.assertEqual(payload['rows'], [])
        self.assertEqual(payload['people'], [])
        self.assertEqual(payload['monthly_subtotal'], 0)
        products = {row['product_name']: row for row in payload['cleaning_rows']}
        self.assertEqual(products['白衣']['quantity'], 2)
        self.assertEqual(products['白衣']['amount'], 300)
        self.assertEqual(products['帽子']['quantity'], 1)
        self.assertEqual(products['帽子']['amount'], 80)
        self.assertEqual(payload['cleaning_subtotal'], 380)
        self.assertEqual(payload['subtotal'], 380)
        self.assertEqual(payload['tax'], fees.tax_amount(380))
        self.assertEqual(payload['total'], 380 + payload['tax'])

    def test_cl_only_customer_appears_in_confirmation_list(self):
        now = '2026-12-01T00:00:00'
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                'INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,'
                'created_at,updated_at,service_type,default_ownership) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                (2, 'CL契約', '個人レンタル', '2026-01-01', '', '', 1, now, now, 'CL', '顧客所有'),
            )
            conn.commit()
        payload = fees.rental_fee_customers_state(self.path, self.data, dict(month='2026-12'))
        ids = {row['customer_id'] for row in payload['customers']}
        self.assertIn(2, ids)


if __name__ == '__main__':
    unittest.main()
