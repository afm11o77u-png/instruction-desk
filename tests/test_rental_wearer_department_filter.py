"""着用者一覧の部署絞り込みと部署候補（ダミーデータのみ）。"""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from rental_management import service as r


class WearerDepartmentFilterTest(unittest.TestCase):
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
                dict(id='site-a', customer_id=1, name='本店'),
                dict(id='site-b', customer_id=1, name='札幌店'),
                dict(id='site-d', customer_id=2, name='函館店'),
            ],
            presets=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body):
        return r.save(self.path, self.data, self.owner, body)

    def wearer(self, **kwargs):
        body = dict(entity='wearer', customer_id=1, name='ダミー', status='在籍', employee_code='E', contract_ids=[])
        body.update(kwargs)
        return self.save(body)['id']

    def listed(self, **params):
        return r.get(self.path, self.data, dict(entity='wearers', customer_id=1, **params))

    def test_department_filter_and_candidates(self):
        self.wearer(employee_code='A1', name='営業在籍', department='営業部', site_id='site-a', status='在籍')
        self.wearer(employee_code='A2', name='営業退職', department='営業部', site_id='site-a', status='退職')
        padded = self.wearer(employee_code='A3', name='総務在籍', department='総務部', site_id='site-a', status='在籍')
        self.wearer(employee_code='B1', name='製造在籍', department='製造部', site_id='site-b', status='在籍')
        self.wearer(employee_code='U1', name='未設定在籍', department='', site_id='site-a', status='在籍')
        blank = self.wearer(employee_code='U2', name='空白休止', department='仮', site_id='site-a', status='休止')
        self.wearer(customer_id=2, employee_code='C1', name='他顧客', department='営業部', site_id='site-d', status='在籍')
        with sqlite3.connect(self.path) as conn:
            conn.execute("UPDATE wearers SET department='  総務部  ' WHERE id=?", (padded,))
            conn.execute("UPDATE wearers SET department='   ' WHERE id=?", (blank,))

        everyone = self.listed()
        self.assertEqual(everyone['total'], 6)
        self.assertEqual(
            {row['name'] for row in everyone['rows']},
            {'営業在籍', '営業退職', '総務在籍', '製造在籍', '未設定在籍', '空白休止'},
        )
        self.assertEqual(everyone['departments'], ['営業部', '総務部', '製造部'])
        self.assertEqual(everyone['department_unassigned_count'], 2)
        self.assertNotIn('departments', r.get(self.path, self.data, dict(entity='units', customer_id=1)))

        self.assertEqual(self.listed(department='')['total'], 6)
        self.assertEqual(self.listed(department='all')['total'], 6)
        self.assertEqual(self.listed(department='  ')['total'], 6)

        sales = self.listed(department='営業部')
        self.assertEqual({row['name'] for row in sales['rows']}, {'営業在籍', '営業退職'})
        self.assertEqual(sales['departments'], ['営業部', '総務部', '製造部'])
        self.assertEqual(sales['department_unassigned_count'], 2)

        padded_hit = self.listed(department='  総務部  ')
        self.assertEqual([row['name'] for row in padded_hit['rows']], ['総務在籍'])

        missing = self.listed(department='__empty__')
        self.assertEqual({row['name'] for row in missing['rows']}, {'未設定在籍', '空白休止'})
        self.assertEqual(missing['departments'], ['営業部', '総務部', '製造部'])

        site_a = self.listed(site_id='site-a')
        self.assertEqual({row['name'] for row in site_a['rows']}, {'営業在籍', '営業退職', '総務在籍', '未設定在籍', '空白休止'})
        self.assertEqual(site_a['departments'], ['営業部', '総務部'])
        self.assertEqual(site_a['department_unassigned_count'], 2)

        active_a = self.listed(site_id='site-a', status='在籍')
        self.assertEqual({row['name'] for row in active_a['rows']}, {'営業在籍', '総務在籍', '未設定在籍'})
        self.assertEqual(active_a['departments'], ['営業部', '総務部'])
        self.assertEqual(active_a['department_unassigned_count'], 1)
        sales_active = self.listed(site_id='site-a', status='在籍', department='営業部')
        self.assertEqual([row['name'] for row in sales_active['rows']], ['営業在籍'])
        self.assertEqual(sales_active['departments'], ['営業部', '総務部'])
        self.assertEqual(sales_active['department_unassigned_count'], 1)

        self.assertEqual(self.listed(department="' OR 1=1")['total'], 0)
        self.assertEqual(self.listed(site_id='site-b')['departments'], ['製造部'])
        self.assertEqual(self.listed(site_id='site-b')['department_unassigned_count'], 0)


if __name__ == '__main__':
    unittest.main()
