"""着用者一覧の拠点絞り込み（ダミーデータのみ）。"""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from rental_management import service as r


class WearerSiteFilterTest(unittest.TestCase):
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

    def test_site_id_status_and_unassigned_filter(self):
        self.wearer(employee_code='A1', name='本店在籍', site_id='site-a', status='在籍')
        self.wearer(employee_code='A2', name='本店退職', site_id='site-a', status='退職')
        self.wearer(employee_code='B1', name='札幌在籍', site_id='site-b', status='在籍')
        self.wearer(employee_code='B2', name='札幌休止', site_id='site-b', status='休止')
        self.wearer(employee_code='U1', name='未設定在籍', status='在籍')
        blank = self.wearer(employee_code='U2', name='空欄休止', status='休止')
        self.wearer(customer_id=2, employee_code='C1', name='他顧客', site_id='site-d', status='在籍')
        with sqlite3.connect(self.path) as conn:
            conn.execute("UPDATE wearers SET site_id='' WHERE id=?", (blank,))

        everyone = self.listed()
        self.assertEqual(everyone['total'], 6)
        self.assertEqual(
            {row['name'] for row in everyone['rows']},
            {'本店在籍', '本店退職', '札幌在籍', '札幌休止', '未設定在籍', '空欄休止'},
        )

        site_a = self.listed(site_id='site-a')
        self.assertEqual({row['name'] for row in site_a['rows']}, {'本店在籍', '本店退職'})
        active_a = self.listed(site_id='site-a', status='在籍')
        self.assertEqual([row['name'] for row in active_a['rows']], ['本店在籍'])

        missing = self.listed(site_id='__unassigned__')
        self.assertEqual({row['name'] for row in missing['rows']}, {'未設定在籍', '空欄休止'})
        active_missing = self.listed(site_id='__unassigned__', status='在籍')
        self.assertEqual([row['name'] for row in active_missing['rows']], ['未設定在籍'])

        self.assertEqual(self.listed(site_id='site-d')['total'], 0)
        self.assertEqual(self.listed(site_id='  ')['total'], 6)
        self.assertEqual(self.listed(site_id="' OR 1=1")['total'], 0)
        self.assertNotIn('site_counts', r.get(self.path, self.data, dict(entity='units', customer_id=1)))

        counts = active_a['site_counts']
        active = {item['site_id']: item['active'] for item in counts['sites']}
        self.assertEqual(active, {'site-a': 1, 'site-b': 1})
        self.assertEqual(counts['unassigned'], 2)
        self.assertEqual(everyone['site_counts'], counts)
        self.assertEqual(self.listed(site_id='__unassigned__', status='休止')['site_counts'], counts)


if __name__ == '__main__':
    unittest.main()
