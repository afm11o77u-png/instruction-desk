"""着用者の拠点・部署・利用契約の固定と、ずれの注意書き（ダミーデータのみ）。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from rental_management import service as r


class WearerContractAffiliationTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='ダミー顧客甲')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='')],
            sites=[
                dict(id='site-a', customer_id=1, name='本店'),
                dict(id='site-b', customer_id=1, name='支店'),
            ],
            presets=[],
            common_contracts=[],
        )
        self.sales = self.add_contract('1:dep-sales:k-rent', '営業部', '営業レンタル', 'レンタル')
        self.office = self.add_contract('1:dep-office:k-rent', '総務部', '総務レンタル', 'レンタル')

    def tearDown(self):
        self.temp.cleanup()

    def add_contract(self, ref, department, name, service_type):
        self.data['common_contracts'].append(dict(
            ref=ref, customer_id=1, node_id=None, department=department,
            contract=dict(id=ref, name=name, kind='個人レンタル', active=True, service_type=service_type, uniforms=[]),
        ))
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,?,?, '2026-01-01','','',1,?,1,?,?,?,?)",
                (name, '個人レンタル', ref, now, now, 'common:' + ref, service_type),
            )
            cid = c.execute('SELECT id FROM contracts WHERE source_ref=?', (ref,)).fetchone()[0]
            c.commit()
        return cid

    def wearer_row(self, wearer_id):
        return r.get(self.path, self.data, dict(entity='wearers', id=wearer_id, customer_id=1))['rows'][0]

    def test_new_wearer_can_choose_affiliation_and_contracts(self):
        wearer_id = r.save(self.path, self.data, self.owner, dict(
            entity='wearer', customer_id=1, name='新規太郎', status='在籍',
            site_id='site-a', department='営業部', contract_ids=[self.sales],
        ))['id']
        row = self.wearer_row(wearer_id)
        self.assertEqual(row['site_id'], 'site-a')
        self.assertEqual(row['department'], '営業部')
        self.assertEqual(row['contract_ids'], [self.sales])

    def test_existing_wearer_save_keeps_site_department_and_contracts(self):
        wearer_id = r.save(self.path, self.data, self.owner, dict(
            entity='wearer', customer_id=1, name='既存太郎', status='在籍',
            site_id='site-a', department='営業部', contract_ids=[self.sales],
        ))['id']
        row = self.wearer_row(wearer_id)
        r.save(self.path, self.data, self.owner, dict(
            row, entity='wearer', name='既存次郎',
            site_id='site-b', department='総務部', contract_ids=[self.office],
        ))
        after = self.wearer_row(wearer_id)
        self.assertEqual(after['name'], '既存次郎')
        self.assertEqual(after['site_id'], 'site-a')
        self.assertEqual(after['department'], '営業部')
        self.assertEqual(after['contract_ids'], [self.sales])

    def test_import_warns_when_moved_wearer_keeps_unmatched_contract(self):
        wearer_id = r.save(self.path, self.data, self.owner, dict(
            entity='wearer', customer_id=1, name='取込太郎', status='在籍',
            site_id='site-a', department='営業部', contract_ids=[self.sales],
        ))['id']
        row = self.wearer_row(wearer_id)
        result = r.import_wearer(self.path, self.data, self.owner, dict(
            row, entity='wearer', department='総務部', contract_ids=[self.sales],
        ))
        mismatch = result.get('contract_mismatch') or {}
        self.assertEqual(mismatch.get('name'), '取込太郎')
        self.assertEqual(mismatch.get('contracts'), ['営業レンタル'])
        after = self.wearer_row(wearer_id)
        self.assertEqual(after['department'], '総務部')
        self.assertEqual(after['contract_ids'], [self.sales])

    def test_import_rewrite_leaves_no_mismatch_warning(self):
        wearer_id = r.save(self.path, self.data, self.owner, dict(
            entity='wearer', customer_id=1, name='付替太郎', status='在籍',
            site_id='site-a', department='営業部', contract_ids=[self.sales],
        ))['id']
        row = self.wearer_row(wearer_id)
        result = r.import_wearer(self.path, self.data, self.owner, dict(
            row, entity='wearer', department='総務部', contract_ids=[self.office],
        ))
        self.assertNotIn('contract_mismatch', result)
        after = self.wearer_row(wearer_id)
        self.assertEqual(after['department'], '総務部')
        self.assertEqual(after['contract_ids'], [self.office])

    def test_contract_target_change_lists_wearers_who_fall_out(self):
        r.save(self.path, self.data, self.owner, dict(
            entity='wearer', customer_id=1, name='対象太郎', status='在籍',
            site_id='site-a', department='営業部', contract_ids=[self.sales],
        ))
        before = r.wearers_outside_contract_targets(self.path, self.data, 1)
        self.assertEqual(before['count'], 0)
        self.data['common_contracts'][0]['department'] = '総務部'
        after = r.wearers_outside_contract_targets(self.path, self.data, 1)
        self.assertEqual(after['count'], 1)
        self.assertEqual(after['names'], ['対象太郎'])
        row = r.get(self.path, self.data, dict(entity='wearers', customer_id=1))['rows'][0]
        self.assertEqual(row['contract_ids'], [self.sales])
        self.assertEqual(row['department'], '営業部')


if __name__ == '__main__':
    unittest.main()
