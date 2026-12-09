"""概要カード: 拠点数と在籍着用者のみ（ダミーデータ）。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from rental_management import service as r


class SummaryCountsTest(unittest.TestCase):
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
            sites=[
                dict(id='s1', customer_id=1, name='札幌'),
                dict(id='s2', customer_id=1, name='旭川'),
                dict(id='s3', customer_id=2, name='函館'),
            ],
            presets=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body):
        return r.save(self.path, self.data, self.owner, body)

    def test_sites_and_active_wearers(self):
        k = self.save(dict(
            entity='contract', customer_id=1, name='通常', kind='個人レンタル',
            start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=1)],
        ))['id']
        self.save(dict(
            entity='wearer', customer_id=1, employee_code='A1', name='在籍者',
            status='在籍', contract_ids=[k],
        ))
        self.save(dict(
            entity='wearer', customer_id=1, employee_code='A2', name='退職者',
            status='退職', contract_ids=[k],
        ))
        self.save(dict(
            entity='wearer', customer_id=1, employee_code='A3', name='休止者',
            status='休止', contract_ids=[k],
        ))
        scoped = r.get(self.path, self.data, dict(entity='summary', customer_id=1))
        self.assertEqual(scoped['sites'], 2)
        self.assertEqual(scoped['active_wearers'], 1)
        self.assertEqual(scoped['wearers'], 3)
        self.assertIn('contracts', scoped)
        overall = r.get(self.path, self.data, dict(entity='summary'))
        self.assertEqual(overall['sites'], 3)
        self.assertEqual(overall['active_wearers'], 1)


if __name__ == '__main__':
    unittest.main()
