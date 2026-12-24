"""着用者一覧を部署がすべてのとき概要の部署順でまとめる（ダミーデータのみ）。"""
from __future__ import annotations

import copy
import io
import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

import test_web_request_settings as fixture
import web_request_organizations as org
import web_requests as web
from rental_management import service as r


class WearerRosterDepartmentOrderTest(unittest.TestCase):
    def setUp(self):
        self.f = fixture.SettingsTest()
        self.f.setUp()
        self.user = dict(self.f.owner, name='管理者')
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
            dict(id='dep-soumu', name='総務部', contracts=[]),
            dict(id='dep-eigyo', name='営業部', contracts=[]),
            dict(id='dep-seizo', name='製造部', contracts=[]),
        ]
        web.save(self.f.c, self.f.path, dict(
            action='department_library', customer_id=1, version=0, config=cfg, confirmed=True,
        ), self.user)
        self.assign('site-a', ('dep-soumu', 'dep-eigyo', 'dep-seizo'))
        self.assign('site-b', ('dep-seizo', 'dep-soumu'))
        self.data = r.catalog(self.f.c, self.f.path, self.user)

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
            self.user,
        )

    def assign(self, node, deps):
        lib = web.state(self.f.c, self.f.path, self.user)
        library = next(x for x in lib['departmentLibraries'] if x['customer_id'] == 1)
        version = next((a['version'] for a in lib['departmentAssignments'] if a['node_id'] == node), 0)
        web.save(self.f.c, self.f.path, dict(
            action='assign_department', customer_id=1, department_ids=list(deps),
            operation='add', library_version=library['version'],
            targets=[dict(node_id=node, version=version)],
        ), self.user)

    def wearer(self, **kwargs):
        body = dict(entity='wearer', customer_id=1, name='ダミー', status='在籍', employee_code='E', contract_ids=[])
        body.update(kwargs)
        return r.save(self.path, self.data, self.user, body)['id']

    def roster(self, **params):
        return r.wearer_roster(self.path, self.data, dict(customer_id=1, **params))

    def names(self, **params):
        return [row['name'] for row in self.roster(**params)['rows']]

    def seed_mixed_departments(self):
        self.wearer(employee_code='A1', name='青木', kana='アオキ', department='製造部', site_id='site-a')
        self.wearer(employee_code='A2', name='伊藤', kana='イトウ', department='営業部', site_id='site-a')
        self.wearer(employee_code='A3', name='加藤', kana='カトウ', department='総務部', site_id='site-a')
        self.wearer(employee_code='A4', name='鈴木', kana='スズキ', department='総務部', site_id='site-a')
        self.wearer(employee_code='A5', name='山田', kana='ヤマダ', department='総務部', site_id='site-a')
        self.wearer(employee_code='A6', name='佐藤', kana='サトウ', department='臨時班', site_id='site-a')
        self.wearer(employee_code='A7', name='高橋', kana='タカハシ', department='あいう班', site_id='site-a')
        self.wearer(employee_code='A8', name='中村', kana='ナカムラ', department='', site_id='site-a')
        self.wearer(employee_code='B1', name='小林', kana='コバヤシ', department='製造部', site_id='site-b')
        self.wearer(employee_code='B2', name='渡辺', kana='ワタナベ', department='総務部', site_id='site-b')

    def test_all_departments_follow_overview_order_not_name_or_character_order(self):
        self.assertEqual(self.data['department_orders'][1]['all'], ['総務部', '営業部', '製造部'])
        self.seed_mixed_departments()

        expected_all = ['加藤', '鈴木', '山田', '渡辺', '伊藤', '青木', '小林', '高橋', '佐藤', '中村']
        name_order = ['青木', '伊藤', '加藤', '小林', '佐藤', '鈴木', '高橋', '中村', '山田', '渡辺']
        character_dept_order = ['あいう班', '営業部', '製造部', '総務部', '臨時班']

        for params in ({}, dict(department=''), dict(department='all'), dict(department='  ')):
            rows = self.roster(**params)['rows']
            self.assertEqual([row['name'] for row in rows], expected_all, params)
            self.assertNotEqual([row['name'] for row in rows], name_order)
            self.assertEqual(
                [row['department'] for row in rows if row['department']],
                ['総務部', '総務部', '総務部', '総務部', '営業部', '製造部', '製造部', 'あいう班', '臨時班'],
            )
            self.assertNotEqual(
                [name for name in dict.fromkeys(row['department'] for row in rows if row['department'])],
                character_dept_order,
            )

        self.assertEqual(self.roster()['rows'][-1]['department'], '')
        self.assertEqual(self.names(department='総務部'), ['加藤', '鈴木', '山田', '渡辺'])
        self.assertEqual(self.names(department='__empty__'), ['中村'])

    def test_same_department_keeps_reading_order(self):
        self.seed_mixed_departments()
        soumu = [row['name'] for row in self.roster()['rows'] if row['department'] == '総務部']
        self.assertEqual(soumu, ['加藤', '鈴木', '山田', '渡辺'])
        self.assertEqual(self.names(department='総務部'), soumu)

    def test_selected_site_uses_that_site_department_order(self):
        self.assertEqual(self.data['department_orders'][1]['sites']['site-b'], ['総務部', '製造部'])
        self.seed_mixed_departments()

        site_b = self.names(site_id='site-b')
        self.assertEqual(site_b, ['渡辺', '小林'])
        self.assertNotEqual(site_b, ['小林', '渡辺'])

        reversed_site = copy.deepcopy(self.data)
        reversed_site['department_orders'][1]['sites']['site-b'] = ['製造部', '総務部']
        reversed_rows = r.wearer_roster(
            self.path, reversed_site, dict(customer_id=1, site_id='site-b'),
        )['rows']
        self.assertEqual([row['name'] for row in reversed_rows], ['小林', '渡辺'])
        company_rows = r.wearer_roster(self.path, reversed_site, dict(customer_id=1))['rows']
        self.assertEqual(
            [row['name'] for row in company_rows if row['site_id'] == 'site-b'],
            ['渡辺', '小林'],
        )

        site_a = self.names(site_id='site-a')
        self.assertEqual(site_a, ['加藤', '鈴木', '山田', '伊藤', '青木', '高橋', '佐藤', '中村'])

        company = self.names()
        self.assertEqual(company[:4], ['加藤', '鈴木', '山田', '渡辺'])
        self.assertEqual(self.names(site_id=''), company)
        self.assertEqual(self.names(site_id='  '), company)

    def test_specific_department_and_unset_keep_reading_order(self):
        self.wearer(employee_code='S1', name='鈴木', kana='スズキ', department='営業部', site_id='site-a')
        self.wearer(employee_code='S2', name='青木', kana='アオキ', department='営業部', site_id='site-a')
        self.wearer(employee_code='S3', name='伊藤', kana='イトウ', department='営業部', site_id='site-a')
        self.wearer(employee_code='E1', name='山田', kana='ヤマダ', department='', site_id='site-a')
        self.wearer(employee_code='E2', name='加藤', kana='カトウ', department='', site_id='site-a')
        self.wearer(employee_code='E3', name='佐藤', kana='サトウ', department='', site_id='site-a')

        self.assertEqual(self.names(department='営業部'), ['青木', '伊藤', '鈴木'])
        self.assertEqual(self.names(department='__empty__'), ['加藤', '佐藤', '山田'])
        self.assertEqual(self.names(department='営業部', site_id='site-a'), ['青木', '伊藤', '鈴木'])

    def test_excel_matches_roster_rows_when_department_is_all(self):
        self.seed_mixed_departments()
        roster = self.roster()
        code, blob, *_ = r.wearer_roster_xlsx(self.path, self.data, dict(customer_id=1))
        self.assertEqual(code, 200)
        sheet = load_workbook(io.BytesIO(blob)).active
        excel_names = [sheet.cell(row, 2).value for row in range(3, 3 + len(roster['rows']))]
        self.assertEqual(excel_names, [row['name'] for row in roster['rows']])
        self.assertEqual(excel_names, ['加藤', '鈴木', '山田', '渡辺', '伊藤', '青木', '小林', '高橋', '佐藤', '中村'])

        site_roster = self.roster(site_id='site-b', department='all')
        code, blob, *_ = r.wearer_roster_xlsx(
            self.path, self.data, dict(customer_id=1, site_id='site-b', department='all'),
        )
        self.assertEqual(code, 200)
        sheet = load_workbook(io.BytesIO(blob)).active
        excel_names = [sheet.cell(row, 2).value for row in range(3, 3 + len(site_roster['rows']))]
        self.assertEqual(excel_names, [row['name'] for row in site_roster['rows']])
        self.assertEqual(excel_names, ['渡辺', '小林'])


if __name__ == '__main__':
    unittest.main()
