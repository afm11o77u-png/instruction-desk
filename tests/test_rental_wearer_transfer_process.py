"""異動一覧の異動処理（ダミーデータのみ）。"""
from __future__ import annotations

import copy
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_web_request_settings as fixture
import web_request_organizations as org
import web_requests as web
from rental_management import service as r
from rental_management import wearer_move as move


class WearerTransferProcessTest(unittest.TestCase):
    def setUp(self):
        self.f = fixture.SettingsTest()
        self.f.setUp()
        self.owner = dict(self.f.owner, name='主管理者')
        self.other = dict(self.f.other, name='担当B')
        self.warehouse = dict(id=9, name='倉庫', role='warehouse', manage=0, must_change=0)
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.save_org([
            dict(id='company', kind='company', name='顧客A社', parent_id=None, customer_id=1),
            dict(id='site-a', kind='site', name='本店', parent_id='company', customer_id=1, site_type='店舗'),
            dict(id='site-b', kind='site', name='札幌店', parent_id='company', customer_id=1, site_type='店舗'),
        ])
        cfg = copy.deepcopy(self.f.cfg)
        cfg['departments'] = [
            dict(id='dep-eigyo', name='営業部', contracts=[copy.deepcopy(self.f.cfg['departments'][0]['contracts'][0])]),
            dict(id='dep-soumu', name='総務部', contracts=[]),
        ]
        web.save(self.f.c, self.f.path, dict(
            action='department_library', customer_id=1, version=0, config=cfg, confirmed=True,
        ), self.owner)
        self.assign('site-a', ('dep-eigyo',))
        self.assign('site-b', ('dep-soumu',))
        self.data = r.catalog(self.f.c, self.f.path, self.owner)
        self.data['sharedContracts'] = False

    def tearDown(self):
        self.temp.cleanup()
        self.f.tearDown()

    def save_org(self, nodes):
        current = org.read(self.f.c)
        org.save(
            self.f.c,
            dict(nodes=nodes, customer_scopes=[], staff_scopes=[]),
            current['version'],
            {1, 2},
            {1, 2, 3},
            self.owner,
        )

    def assign(self, node, deps):
        lib = web.state(self.f.c, self.f.path, self.owner)
        library = next(x for x in lib['departmentLibraries'] if x['customer_id'] == 1)
        version = next((a['version'] for a in lib['departmentAssignments'] if a['node_id'] == node), 0)
        web.save(self.f.c, self.f.path, dict(
            action='assign_department', customer_id=1, department_ids=list(deps),
            operation='add', library_version=library['version'],
            targets=[dict(node_id=node, version=version)],
        ), self.owner)

    def save(self, body, user=None):
        return r.save(self.path, self.data, user or self.owner, body)

    def seed(self, name, code, site_id='site-a', department='営業部'):
        contract = self.save(dict(
            entity='contract', customer_id=1, name='夏契約'+code, kind='個人レンタル',
            service_type='レンタル', start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=5)],
        ))['id']
        wearer = self.save(dict(
            entity='wearer', customer_id=1, employee_code=code, name=name,
            status='在籍', contract_ids=[contract], site_id=site_id, department=department,
        ))['id']
        unit = self.save(dict(
            entity='unit', customer_id=1, barcode='BC-'+code, customer_product_id=10,
            size='M', status='待機',
        ))['id']
        self.save(dict(
            entity='loan', action='issue', unit_id=unit, wearer_id=wearer,
            contract_id=contract, issued_date='2026-11-01',
        ))
        row = r.get(self.path, self.data, dict(entity='wearers', customer_id=1, id=wearer))['rows'][0]
        return dict(contract=contract, wearer=wearer, unit=unit, version=row['version'])

    def wearer_row(self, wearer_id):
        return r.get(self.path, self.data, dict(entity='wearers', customer_id=1, id=wearer_id))['rows'][0]

    def unit_row(self, unit_id):
        return r.get(self.path, self.data, dict(entity='units', customer_id=1, id=unit_id))['rows'][0]

    def process(self, items, user=None):
        self.data = r.catalog(self.f.c, self.f.path, user or self.owner)
        self.data['sharedContracts'] = False
        return move.wearer_transfer_process(
            self.path, self.data, user or self.owner, dict(customer_id=1, items=items), desk=self.f.c,
        )

    def test_batch_transfer_sets_relabel_and_department(self):
        first = self.seed('異動一郎', 'P1')
        second = self.seed('異動二郎', 'P2')
        result = self.process([
            dict(wearer_id=first['wearer'], version=first['version'], to_site_id='site-b',
                 to_department='総務部', contract_mode='carry'),
            dict(wearer_id=second['wearer'], version=second['version'], to_site_id='site-b',
                 to_department='総務部', contract_mode='carry'),
        ])
        self.assertEqual(result['count'], 2)
        self.assertEqual(self.wearer_row(first['wearer'])['site_id'], 'site-b')
        self.assertEqual(self.wearer_row(first['wearer'])['department'], '総務部')
        self.assertEqual(self.wearer_row(second['wearer'])['site_id'], 'site-b')
        self.assertEqual(int(self.unit_row(first['unit'])['relabel_needed'] or 0), 1)
        self.assertEqual(int(self.unit_row(second['unit'])['relabel_needed'] or 0), 1)
        listed = r.wearer_transfer_list(self.path, self.data, dict(kind='applied'))
        self.assertEqual(listed['total'], 2)

    def test_carry_keeps_contract_and_select_replaces_it(self):
        carried = self.seed('契約持越', 'C1')
        other = self.save(dict(
            entity='contract', customer_id=1, name='冬契約', kind='個人レンタル',
            service_type='レンタル', start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=2)],
        ))['id']
        self.process([
            dict(wearer_id=carried['wearer'], version=carried['version'], to_site_id='site-b',
                 to_department='総務部', contract_mode='carry'),
        ])
        kept = self.wearer_row(carried['wearer'])
        self.assertEqual(kept['contract_ids'], [carried['contract']])
        selected = self.seed('契約変更', 'C2')
        self.process([
            dict(wearer_id=selected['wearer'], version=selected['version'], to_site_id='site-b',
                 to_department='総務部', contract_mode='select', contract_ids=[other]),
        ])
        changed = self.wearer_row(selected['wearer'])
        self.assertEqual(changed['contract_ids'], [other])

    def test_provisional_site_and_department(self):
        person = self.seed('仮配置', 'K1')
        self.process([
            dict(wearer_id=person['wearer'], version=person['version'],
                 to_site_name='旭川仮店', to_department='仮部署', contract_mode='carry'),
        ])
        moved = self.wearer_row(person['wearer'])
        self.assertEqual(moved['department'], '仮部署')
        self.assertTrue(moved['site_id'])
        self.assertNotEqual(moved['site_id'], 'site-a')
        nodes = org.read(self.f.c)['nodes']
        site = next(n for n in nodes if n['id'] == moved['site_id'])
        self.assertEqual(site['name'], '旭川仮店')
        self.assertEqual(site.get('memo'), '仮登録')
        with sqlite3.connect(self.path) as conn:
            rows = list(conn.execute(
                "SELECT kind,name FROM rental_provisional_places WHERE customer_id=1 ORDER BY kind,name"
            ))
        self.assertEqual(rows, [('department', '仮部署'), ('site', '旭川仮店')])

    def test_plan_is_per_user_and_clears_after_transfer(self):
        person = self.seed('予定太郎', 'Y1')
        saved = move.wearer_transfer_plan_save(self.path, self.data, self.owner, dict(
            customer_id=1,
            rows=[dict(wearer_id=person['wearer'], wearer_name='予定太郎', to_site_name='旭川仮店',
                       to_department='仮部署', site_provisional=True, department_provisional=True)],
        ))
        self.assertEqual(saved['plan']['customer_id'], 1)
        mine = move.wearer_transfer_plan_get(self.path, self.data, self.owner)
        self.assertEqual(mine['plan']['rows'][0]['wearer_name'], '予定太郎')
        other = move.wearer_transfer_plan_get(self.path, self.data, self.other)
        self.assertIsNone(other['plan'])
        move.wearer_transfer_plan_save(self.path, self.data, self.owner, dict(action='cancel'))
        self.assertIsNone(move.wearer_transfer_plan_get(self.path, self.data, self.owner)['plan'])
        move.wearer_transfer_plan_save(self.path, self.data, self.owner, dict(
            customer_id=1,
            rows=[dict(wearer_id=person['wearer'], wearer_name='予定太郎', to_site_id='site-b',
                       to_department='総務部')],
        ))
        self.process([
            dict(wearer_id=person['wearer'], version=person['version'], to_site_id='site-b',
                 to_department='総務部', contract_mode='carry'),
        ])
        self.assertIsNone(move.wearer_transfer_plan_get(self.path, self.data, self.owner)['plan'])

    def test_failure_rolls_back_all_changes(self):
        first = self.seed('戻し一郎', 'R1')
        second = self.seed('戻し二郎', 'R2')
        original = r._write_wearer_transfer
        calls = {'n': 0}

        def flaky(*args, **kwargs):
            calls['n'] += 1
            if calls['n'] >= 2:
                raise RuntimeError('途中失敗')
            return original(*args, **kwargs)

        with patch.object(r, '_write_wearer_transfer', side_effect=flaky):
            with self.assertRaises(RuntimeError):
                self.process([
                    dict(wearer_id=first['wearer'], version=first['version'],
                         to_site_name='仮の店', to_department='仮部署', contract_mode='carry'),
                    dict(wearer_id=second['wearer'], version=second['version'],
                         to_site_id='site-b', to_department='総務部', contract_mode='carry'),
                ])
        self.assertEqual(self.wearer_row(first['wearer'])['site_id'], 'site-a')
        self.assertEqual(self.wearer_row(second['wearer'])['site_id'], 'site-a')
        self.assertEqual(int(self.unit_row(first['unit'])['relabel_needed'] or 0), 0)
        names = [n['name'] for n in org.read(self.f.c)['nodes'] if n['kind'] == 'site']
        self.assertNotIn('仮の店', names)
        with sqlite3.connect(self.path) as conn:
            count = conn.execute('SELECT COUNT(*) FROM rental_provisional_places').fetchone()[0]
        self.assertEqual(count, 0)

    def test_warehouse_cannot_process(self):
        person = self.seed('権限', 'W1')
        with self.assertRaises(PermissionError):
            self.process([
                dict(wearer_id=person['wearer'], version=person['version'], to_site_id='site-b',
                     to_department='総務部', contract_mode='carry'),
            ], user=self.warehouse)

    def test_process_state_includes_current_site_and_department(self):
        placed = self.seed('本店太郎', 'S1', site_id='site-a', department='営業部')
        other = self.seed('札幌花子', 'S2', site_id='site-b', department='総務部')
        unset = self.save(dict(
            entity='wearer', customer_id=1, employee_code='S3', name='未設定次郎',
            status='在籍', contract_ids=[placed['contract']], site_id='', department='',
        ))['id']
        state = move.wearer_transfer_process_state(
            self.path, self.data, self.owner, dict(customer_id='1'), desk=self.f.c,
        )
        by_id = {row['id']: row for row in state['wearers']}
        self.assertEqual(by_id[placed['wearer']]['site_id'], 'site-a')
        self.assertEqual(by_id[placed['wearer']]['site_name'], '本店')
        self.assertEqual(by_id[placed['wearer']]['department'], '営業部')
        self.assertEqual(by_id[other['wearer']]['site_id'], 'site-b')
        self.assertEqual(by_id[other['wearer']]['site_name'], '札幌店')
        self.assertEqual(by_id[other['wearer']]['department'], '総務部')
        self.assertEqual(by_id[unset]['site_id'], '')
        self.assertEqual(by_id[unset]['site_name'], '')
        self.assertEqual(by_id[unset]['department'], '')
        warehouse_state = move.wearer_transfer_process_state(
            self.path, self.data, self.warehouse, dict(customer_id='1'), desk=self.f.c,
        )
        self.assertTrue(warehouse_state['ok'])
        self.assertEqual(
            {row['id'] for row in warehouse_state['wearers']},
            {row['id'] for row in state['wearers']},
        )
        floor = dict(id=10, name='現場', role='floor', manage=0, must_change=0)
        with self.assertRaises(PermissionError):
            move.wearer_transfer_process_state(
                self.path, self.data, floor, dict(customer_id='1'), desk=self.f.c,
            )


if __name__ == '__main__':
    unittest.main()
