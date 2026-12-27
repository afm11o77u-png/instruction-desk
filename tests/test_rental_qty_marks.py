"""契約枚数と所持枚数の差（ダミーデータのみ）。"""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from rental_management import service as r


class QtyMarksServiceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='ダミー顧客甲')],
            products=[
                dict(id=1, code='A01', name='白衣', color='白', sizes=['M']),
                dict(id=2, code='B01', name='パンツ', color='紺', sizes=['M']),
                dict(id=3, code='C01', name='帽子', color='黒', sizes=['F']),
            ],
            handles=[
                dict(id=10, customer_id=1, product_id=1, embroidery=''),
                dict(id=11, customer_id=1, product_id=2, embroidery=''),
                dict(id=12, customer_id=1, product_id=3, embroidery=''),
            ],
            sites=[dict(id='site-a', customer_id=1, name='本店')],
            presets=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body):
        return r.save(self.path, self.data, self.owner, body)

    def issue(self, wearer, contract, barcode, hid=10, size='M', action='issue'):
        unit = self.save(dict(
            entity='unit', customer_id=1, barcode=barcode, customer_product_id=hid,
            size=size, status='待機',
        ))['id']
        self.save(dict(
            entity='loan', action=action, unit_id=unit, wearer_id=wearer,
            contract_id=contract, issued_date='2026-11-01',
        ))
        return unit

    def marks_by_key(self, row):
        return {item['key']: item['mark'] for item in row.get('qty_marks') or []}

    def test_over_under_match_unreturned_and_cl_skip(self):
        rental = self.save(dict(
            entity='contract', customer_id=1, name='夏契約', kind='個人レンタル',
            service_type='レンタル', start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=2), dict(customer_product_id=11, quantity=1)],
        ))['id']
        extra = self.save(dict(
            entity='contract', customer_id=1, name='追加契約', kind='個人レンタル',
            service_type='レンタル', start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=1)],
        ))['id']
        cleaning = self.save(dict(
            entity='contract', customer_id=1, name='CL契約', kind='個人レンタル',
            service_type='CL', start_date='2026-01-01', end_date='', active=True,
            default_ownership='顧客所有',
            lines=[dict(customer_product_id=12, quantity=1)],
        ))['id']

        over = self.save(dict(
            entity='wearer', customer_id=1, employee_code='E1', name='多い太郎',
            site_id='site-a', status='在籍', contract_ids=[rental],
        ))['id']
        under = self.save(dict(
            entity='wearer', customer_id=1, employee_code='E2', name='少ない花子',
            site_id='site-a', status='在籍', contract_ids=[rental],
        ))['id']
        matched = self.save(dict(
            entity='wearer', customer_id=1, employee_code='E3', name='一致次郎',
            site_id='site-a', status='在籍', contract_ids=[rental],
        ))['id']
        summed = self.save(dict(
            entity='wearer', customer_id=1, employee_code='E4', name='合算三郎',
            site_id='site-a', status='在籍', contract_ids=[rental, extra],
        ))['id']
        cleaning_wearer = self.save(dict(
            entity='wearer', customer_id=1, employee_code='E5', name='CL四郎',
            site_id='site-a', status='在籍', contract_ids=[cleaning],
        ))['id']
        extra_product = self.save(dict(
            entity='wearer', customer_id=1, employee_code='E6', name='契約外五郎',
            site_id='site-a', status='在籍', contract_ids=[rental],
        ))['id']

        self.issue(over, rental, 'BC-O1', hid=10)
        self.issue(over, rental, 'BC-O2', hid=10)
        self.issue(over, rental, 'BC-O3', hid=10)
        self.issue(over, rental, 'BC-O4', hid=11)

        self.issue(under, rental, 'BC-U1', hid=10)

        self.issue(matched, rental, 'BC-M1', hid=10)
        self.issue(matched, rental, 'BC-M2', hid=10)
        self.issue(matched, rental, 'BC-M3', hid=11)
        unreturned = self.issue(matched, rental, 'BC-M4', hid=10)
        with sqlite3.connect(self.path) as conn:
            conn.execute('UPDATE units SET unreturned=1 WHERE id=?', (unreturned,))
        returned = self.issue(matched, rental, 'BC-M5', hid=10)
        with sqlite3.connect(self.path) as conn:
            conn.row_factory = sqlite3.Row
            loan = conn.execute(
                'SELECT l.id, l.version FROM loans l WHERE l.unit_id=?',
                (returned,),
            ).fetchone()
        self.save(dict(
            entity='loan', action='return', id=loan['id'],
            version=loan['version'], returned_date='2026-12-02',
        ))

        self.issue(summed, rental, 'BC-S1', hid=10)
        self.issue(summed, rental, 'BC-S2', hid=10)
        self.issue(summed, rental, 'BC-S3', hid=10)
        self.issue(summed, rental, 'BC-S4', hid=11)

        self.issue(cleaning_wearer, cleaning, 'BC-C1', hid=12, size='F', action='assign')

        self.issue(extra_product, rental, 'BC-X1', hid=10)
        self.issue(extra_product, rental, 'BC-X2', hid=10)
        self.issue(extra_product, rental, 'BC-X3', hid=11)
        extra_unit = self.save(dict(
            entity='unit', customer_id=1, barcode='BC-X4', customer_product_id=12,
            size='F', status='待機',
        ))['id']
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                'INSERT INTO loans(customer_id,unit_id,wearer_id,contract_id,issued_date,issued_snapshot,'
                'created_at,updated_at,relation_type) VALUES(?,?,?,?,?,?,?,?,?)',
                (1, extra_unit, extra_product, rental, '2026-11-01', '{}', '2026-11-01', '2026-11-01', '貸与'),
            )
            conn.execute("UPDATE units SET status='貸与中' WHERE id=?", (extra_unit,))

        roster = r.wearer_roster(self.path, self.data, dict(customer_id=1))
        by_name = {row['name']: row for row in roster['rows']}

        over_marks = self.marks_by_key(by_name['多い太郎'])
        self.assertEqual(over_marks.get('h:10'), 'over')
        self.assertNotIn('h:11', over_marks)
        self.assertTrue(by_name['多い太郎']['qty_over'])
        self.assertFalse(by_name['多い太郎']['qty_under'])

        under_marks = self.marks_by_key(by_name['少ない花子'])
        self.assertEqual(under_marks.get('h:10'), 'under')
        self.assertEqual(under_marks.get('h:11'), 'under')
        self.assertTrue(by_name['少ない花子']['qty_under'])
        self.assertFalse(by_name['少ない花子']['qty_over'])
        self.assertNotIn('h:11', {item['key'] for item in by_name['少ない花子']['items']})

        matched_marks = self.marks_by_key(by_name['一致次郎'])
        self.assertEqual(matched_marks, {})
        self.assertFalse(by_name['一致次郎']['qty_over'])
        self.assertFalse(by_name['一致次郎']['qty_under'])
        coat = next(item for item in by_name['一致次郎']['items'] if item['key'] == 'h:10')
        self.assertEqual(coat['count'], 2)

        summed_marks = self.marks_by_key(by_name['合算三郎'])
        self.assertEqual(summed_marks, {})

        cl_marks = self.marks_by_key(by_name['CL四郎'])
        self.assertEqual(cl_marks, {})

        extra_marks = self.marks_by_key(by_name['契約外五郎'])
        self.assertEqual(extra_marks.get('h:12'), 'over')
        self.assertNotIn('h:10', extra_marks)
        self.assertNotIn('h:11', extra_marks)

        listed = r.get(self.path, self.data, dict(entity='wearers', customer_id=1, site_id='site-a'))
        listed_by_name = {row['name']: row for row in listed['rows']}
        self.assertTrue(listed_by_name['多い太郎']['qty_over'])
        self.assertFalse(listed_by_name['多い太郎']['qty_under'])
        self.assertTrue(listed_by_name['少ない花子']['qty_under'])
        self.assertFalse(listed_by_name['一致次郎']['qty_over'])
        self.assertFalse(listed_by_name['一致次郎']['qty_under'])
        self.assertTrue(listed_by_name['契約外五郎']['qty_over'])
        self.assertFalse(listed_by_name['CL四郎']['qty_over'])
        self.assertFalse(listed_by_name['CL四郎']['qty_under'])


if __name__ == '__main__':
    unittest.main()
