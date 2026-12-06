"""ユニフォーム管理 再構築1回目: 着用者欄・色優先・通常saveの日時無視。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from rental_management import service as r


class RestructurePhase1Test(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='顧客A')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='')],
            sites=[],
            presets=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body):
        return r.save(self.path, self.data, self.owner, body)

    def get(self, entity, **kwargs):
        return r.get(self.path, self.data, dict(entity=entity, **kwargs))

    def test_schema_version_and_employee_code_kept(self):
        ver = r.connection(self.path)
        with r.connection(self.path) as c:
            self.assertEqual(c.execute("SELECT value FROM rental_meta WHERE key='schema_version'").fetchone()[0], '4')
            cols = {row[1] for row in c.execute('PRAGMA table_info(wearers)')}
            for name in ('staff_code', 'barcode_color', 'name_color', 'name_label', 'service_start_date'):
                self.assertIn(name, cols)
            self.assertTrue(c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='wearer_legacy'").fetchone())
        k = self.save(dict(
            entity='contract', customer_id=1, name='通常', kind='個人レンタル',
            start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=3)],
            barcode_color='白', name_color='青',
        ))['id']
        # simulate pre-v3 row (service_start empty, joined set) then re-run migration
        with r.connection(self.path) as c:
            c.execute('BEGIN IMMEDIATE')
            c.execute(
                "INSERT INTO wearers(customer_id,employee_code,name,status,joined_date,left_date,size_notes,notes,version,created_at,updated_at,staff_code,barcode_color,name_color,name_label,service_start_date) VALUES(1,'LEGACY01','旧着用者','在籍','2020-01-01','','','',1,'2020-01-01T00:00:00','2020-01-01T00:00:00','','','','','')"
            )
            wid = c.execute('SELECT last_insert_rowid()').fetchone()[0]
            c.execute('INSERT INTO wearer_contracts VALUES(?,?)', (wid, k))
            c.execute("UPDATE rental_meta SET value='2' WHERE key='schema_version'")
            c.commit()
        r.initialize(self.path)
        row = self.get('wearers', id=wid)['rows'][0]
        self.assertEqual(row['employee_code'], 'LEGACY01')
        self.assertEqual(row['service_start_date'], '2020-01-01')
        # employee_code remains the management number after rename
        kept = self.save(dict(row, entity='wearer', staff_code=''))
        self.assertEqual(self.get('wearers', id=kept['id'])['rows'][0]['employee_code'], 'LEGACY01')

    def test_staff_code_optional_and_color_priority(self):
        k = self.save(dict(
            entity='contract', customer_id=1, name='通常', kind='個人レンタル',
            start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=3)],
            barcode_color='契約白', name_color='契約青',
        ))['id']
        # force contract colors via direct update (rental contract save may not expose new cols through shared path)
        with r.connection(self.path) as c:
            c.execute("UPDATE contracts SET barcode_color='契約白', name_color='契約青' WHERE id=?", (k,))
            c.commit()
        w = self.save(dict(
            entity='wearer', customer_id=1, employee_code='M01', name='山田', status='在籍',
            contract_ids=[k], staff_code='', barcode_color='', name_color='',
        ))['id']
        row = self.get('wearers', id=w)['rows'][0]
        self.assertEqual(row['staff_code'], '')
        self.assertEqual(row['effective_barcode_color'], '契約白')
        self.assertEqual(row['effective_barcode_color_source'], '契約初期値')
        self.save(dict(row, entity='wearer', barcode_color='個人赤', name_color=''))
        row = self.get('wearers', id=w)['rows'][0]
        self.assertEqual(row['effective_barcode_color'], '個人赤')
        self.assertEqual(row['effective_barcode_color_source'], '個人')
        self.assertEqual(row['effective_name_color'], '契約青')

    def test_normal_save_ignores_client_created_at(self):
        k = self.save(dict(
            entity='contract', customer_id=1, name='通常', kind='個人レンタル',
            start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=3)],
        ))['id']
        w = self.save(dict(
            entity='wearer', customer_id=1, employee_code='M02', name='佐藤', status='在籍',
            contract_ids=[k], created_at='1999-01-01T00:00:00', updated_at='1999-01-01T00:00:00',
        ))['id']
        row = self.get('wearers', id=w)['rows'][0]
        self.assertFalse(row['created_at'].startswith('1999'))

    def test_import_wearer_sets_timestamps_and_legacy(self):
        k = self.save(dict(
            entity='contract', customer_id=1, name='通常', kind='個人レンタル',
            start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=3)],
        ))['id']
        res = r.import_wearer(
            self.path, self.data, self.owner,
            dict(customer_id=1, employee_code='IMP01', name='取込', status='在籍', contract_ids=[k], joined_date='2018-05-01', service_start_date='2018-05-01'),
            created_at='2018-05-01T10:00:00', updated_at='2019-06-01T11:00:00',
            legacy=dict(kid='K-1', old_customer_code='C9', set_code='S1', move_to=''),
        )
        row = self.get('wearers', id=res['id'])['rows'][0]
        self.assertEqual(row['created_at'], '2018-05-01T10:00:00')
        self.assertEqual(row['updated_at'], '2019-06-01T11:00:00')
        with r.connection(self.path) as c:
            leg = dict(c.execute('SELECT * FROM wearer_legacy WHERE wearer_id=?', (res['id'],)).fetchone())
        self.assertEqual(leg['kid'], 'K-1')
        # normal save must not wipe legacy
        self.save(dict(row, entity='wearer', name='取込改'))
        with r.connection(self.path) as c:
            self.assertEqual(c.execute('SELECT kid FROM wearer_legacy WHERE wearer_id=?', (res['id'],)).fetchone()[0], 'K-1')


if __name__ == '__main__':
    unittest.main()
