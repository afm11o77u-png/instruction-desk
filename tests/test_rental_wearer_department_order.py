"""着用者の部署候補を概要の部署一覧順に並べる（ダミーデータのみ）。"""
from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

import test_web_request_settings as fixture
import web_request_organizations as org
import web_requests as web
from rental_management import service as r


class WearerDepartmentOrderTest(unittest.TestCase):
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

    def test_overview_order_beats_alphabetical_and_appends_unknown(self):
        self.assertEqual(self.data['department_orders'][1]['all'], ['総務部', '営業部', '製造部'])
        self.assertEqual(self.data['department_orders'][1]['sites']['site-a'], ['総務部', '営業部', '製造部'])
        self.assertEqual(self.data['department_orders'][1]['sites']['site-b'], ['総務部', '製造部'])

        self.wearer(employee_code='A1', name='営業', department='営業部', site_id='site-a')
        self.wearer(employee_code='A2', name='総務', department='総務部', site_id='site-a')
        self.wearer(employee_code='A3', name='臨時', department='臨時班', site_id='site-a')
        self.wearer(employee_code='A4', name='未設定', department='', site_id='site-a')
        self.wearer(employee_code='B1', name='製造', department='製造部', site_id='site-b')
        self.wearer(employee_code='B2', name='総務札幌', department='総務部', site_id='site-b')

        listed = r.get(self.path, self.data, dict(entity='wearers', customer_id=1, site_id='site-a'))
        self.assertEqual(listed['departments'], ['総務部', '営業部', '臨時班'])
        self.assertEqual(listed['department_unassigned_count'], 1)

        roster = r.wearer_roster(self.path, self.data, dict(customer_id=1, site_id='site-a'))
        self.assertEqual(roster['departments'], listed['departments'])
        self.assertEqual(roster['department_unassigned_count'], 1)

        site_b = r.get(self.path, self.data, dict(entity='wearers', customer_id=1, site_id='site-b'))
        self.assertEqual(site_b['departments'], ['総務部', '製造部'])

        all_sites = r.get(self.path, self.data, dict(entity='wearers', customer_id=1))
        self.assertEqual(all_sites['departments'], ['総務部', '営業部', '製造部', '臨時班'])

        alpha_only = dict(self.data)
        alpha_only.pop('department_orders', None)
        fallback = r.get(self.path, alpha_only, dict(entity='wearers', customer_id=1, site_id='site-a'))
        self.assertEqual(fallback['departments'], ['営業部', '総務部', '臨時班'])


if __name__ == '__main__':
    unittest.main()
