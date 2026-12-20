"""在庫にないサイズでの制服登録（ダミーデータのみ）。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from rental_management import service as r


class OffMasterSizeTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='顧客A')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M', 'L'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='')],
            sites=[],
            presets=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body):
        return r.save(self.path, self.data, self.owner, body)

    def test_rejects_without_flag(self):
        with self.assertRaisesRegex(ValueError, '在庫にないサイズ'):
            self.save(dict(
                entity='unit', customer_id=1, barcode='OFF-1', customer_product_id=10,
                size='LL', status='待機', ownership='自社所有',
            ))

    def test_saves_with_flag(self):
        saved = self.save(dict(
            entity='unit', customer_id=1, barcode='OFF-2', customer_product_id=10,
            size='LL', status='待機', ownership='自社所有', allow_off_master_size=1,
        ))
        row = r.get(self.path, self.data, dict(entity='units', id=saved['id']))['rows'][0]
        self.assertEqual(row['size'], 'LL')
        self.assertTrue(r.is_off_master_size(self.data, 10, 'LL'))
        self.assertFalse(r.is_off_master_size(self.data, 10, 'M'))
        self.assertTrue(r.is_off_master_size(self.data, 10, ''))
        self.assertFalse(r.is_off_master_size(self.data, 0, ''))

    def test_summary_counts_off_master_size(self):
        self.save(dict(
            entity='unit', customer_id=1, barcode='OFF-3', customer_product_id=10,
            size='LL', status='待機', ownership='自社所有', allow_off_master_size=1,
        ))
        self.save(dict(
            entity='unit', customer_id=1, barcode='ON-1', customer_product_id=10,
            size='M', status='待機', ownership='自社所有',
        ))
        summary = r.get(self.path, self.data, dict(entity='summary', customer_id=1))
        self.assertEqual(summary['off_master_size'], 1)
        self.assertEqual(summary['units'], 2)
        counts = r.get(self.path, self.data, dict(entity='customer_counts'))['rows']
        mine = next(x for x in counts if x['customer_id'] == 1)
        self.assertEqual(mine['off_master_size'], 1)

    def test_edit_keeps_existing_off_master_size(self):
        saved = self.save(dict(
            entity='unit', customer_id=1, barcode='OFF-4', customer_product_id=10,
            size='LL', status='待機', ownership='自社所有', allow_off_master_size=1,
        ))
        row = r.get(self.path, self.data, dict(entity='units', id=saved['id']))['rows'][0]
        updated = self.save(dict(
            row, entity='unit', notes='修正', allow_off_master_size=0,
        ))
        after = r.get(self.path, self.data, dict(entity='units', id=updated['id']))['rows'][0]
        self.assertEqual(after['size'], 'LL')
        self.assertEqual(after['notes'], '修正')
        self.assertTrue(r.is_off_master_size(self.data, 10, after['size']))

    def test_registered_unit_size_can_change(self):
        saved = self.save(dict(
            entity='unit', customer_id=1, barcode='SZ-1', customer_product_id=10,
            size='M', status='待機', ownership='自社所有',
        ))
        row = r.get(self.path, self.data, dict(entity='units', id=saved['id']))['rows'][0]
        updated = self.save(dict(row, entity='unit', size='L'))
        after = r.get(self.path, self.data, dict(entity='units', id=updated['id']))['rows'][0]
        self.assertEqual(after['size'], 'L')
        self.assertEqual(after['barcode'], 'SZ-1')
        events = r.get(self.path, self.data, dict(entity='events', record_type='unit', record_id=after['id']))
        change = next(x for x in events['rows'] if x['action'] == '変更')
        detail = r.get(self.path, self.data, dict(entity='events', id=change['id']))['rows'][0]
        self.assertEqual(detail['payload']['size_before'], 'M')
        self.assertEqual(detail['payload']['size_after'], 'L')

    def test_registered_unit_off_master_size_needs_flag(self):
        saved = self.save(dict(
            entity='unit', customer_id=1, barcode='SZ-2', customer_product_id=10,
            size='M', status='待機', ownership='自社所有',
        ))
        row = r.get(self.path, self.data, dict(entity='units', id=saved['id']))['rows'][0]
        with self.assertRaisesRegex(ValueError, '在庫にないサイズ'):
            self.save(dict(row, entity='unit', size='LL'))
        updated = self.save(dict(row, entity='unit', size='LL', allow_off_master_size=1))
        after = r.get(self.path, self.data, dict(entity='units', id=updated['id']))['rows'][0]
        self.assertEqual(after['size'], 'LL')

    def test_registered_unit_product_and_barcode_locked(self):
        saved = self.save(dict(
            entity='unit', customer_id=1, barcode='SZ-3', customer_product_id=10,
            size='M', status='待機', ownership='自社所有',
        ))
        row = r.get(self.path, self.data, dict(entity='units', id=saved['id']))['rows'][0]
        with self.assertRaisesRegex(ValueError, '商品・バーコード'):
            self.save(dict(row, entity='unit', barcode='SZ-3-CHANGED'))
        other = dict(self.data)
        other['handles'] = list(self.data['handles']) + [
            dict(id=11, customer_id=1, product_id=1, embroidery='他'),
        ]
        with self.assertRaisesRegex(ValueError, '商品・バーコード'):
            r.save(self.path, other, self.owner, dict(row, entity='unit', customer_product_id=11, size='M'))

    def test_loaned_unit_size_can_change(self):
        k = self.save(dict(
            entity='contract', customer_id=1, name='通常', kind='個人レンタル',
            start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=3)],
        ))['id']
        w = self.save(dict(
            entity='wearer', customer_id=1, employee_code='E1', name='山田',
            status='在籍', contract_ids=[k],
        ))['id']
        unit = self.save(dict(
            entity='unit', customer_id=1, barcode='SZ-4', customer_product_id=10,
            size='M', status='待機', ownership='自社所有',
        ))
        loan = self.save(dict(
            entity='loan', action='issue', unit_id=unit['id'], wearer_id=w,
            contract_id=k, issued_date='2026-11-01',
        ))
        row = r.get(self.path, self.data, dict(entity='units', id=unit['id']))['rows'][0]
        self.save(dict(row, entity='unit', size='L'))
        after = r.get(self.path, self.data, dict(entity='units', id=unit['id']))['rows'][0]
        self.assertEqual(after['size'], 'L')
        active = r.get(self.path, self.data, dict(entity='loans', id=loan['id']))['rows'][0]
        self.assertIsNone(active.get('returned_date'))
        self.assertEqual(active['size'], 'L')


if __name__ == '__main__':
    unittest.main()
