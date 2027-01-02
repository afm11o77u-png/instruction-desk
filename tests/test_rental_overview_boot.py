"""概要起動の organization / summary / catalog 応答が従来と同じこと（ダミーデータのみ）。"""
from __future__ import annotations

import json
import sqlite3
import unittest
from unittest.mock import patch

import common_contracts
import rental_management
import server
from rental_management import service as r
from test_rental_home_summary import HomeSummaryHTTPTest, ORG


OWNER = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)


def _jsonable(value):
    return json.loads(json.dumps(value, ensure_ascii=False))


class OverviewBootEquivalenceTest(unittest.TestCase):
    setUp = HomeSummaryHTTPTest.setUp
    tearDown = HomeSummaryHTTPTest.tearDown
    _write_org = HomeSummaryHTTPTest._write_org
    _assign_primary = HomeSummaryHTTPTest._assign_primary
    request = HomeSummaryHTTPTest.request
    json = HomeSummaryHTTPTest.json

    def _full_catalog(self, user=None):
        desk = sqlite3.connect(self.desk)
        desk.row_factory = sqlite3.Row
        try:
            data = rental_management.catalog(desk, self.fixture.path, user or OWNER, can_import=True)
            return rental_management.attach_product_inseams(self.rental, data)
        finally:
            desk.close()

    def test_organization_matches_target_customer_nodes(self):
        payload = self.json('/api/rental/organization?customer_id=1')
        expected_nodes = []
        for node in ORG['nodes']:
            if node.get('customer_id') != 1:
                continue
            expected_nodes.append(dict(
                id=node['id'],
                parent_id=node.get('parent_id'),
                kind=node['kind'],
                name=node.get('name') or '',
                site_type=node.get('site_type') or '',
                direct_group_name=node.get('direct_group_name') or '',
            ))
        self.assertEqual(payload, dict(customer_id=1, nodes=expected_nodes))
        other = self.json('/api/rental/organization?customer_id=2')
        self.assertEqual(other['customer_id'], 2)
        self.assertEqual([n['id'] for n in other['nodes']], ['c2', 's3'])

    def test_organization_does_not_build_full_catalog(self):
        with patch.object(r, 'catalog', wraps=r.catalog) as catalog:
            self.json('/api/rental/organization?customer_id=1')
            catalog.assert_not_called()

    def test_organization_permission_errors_stay_the_same(self):
        code, body = self.request('/api/rental/organization?customer_id=1', None)
        self.assertEqual(code, 401)
        self.assertEqual(json.loads(body)['error'], 'ログインしてからレンタル管理を開いてください。')
        code, body = self.request('/api/rental/organization?customer_id=1', 'floor')
        self.assertEqual(code, 403)
        self.assertEqual(json.loads(body)['error'], 'レンタル管理を利用する権限がありません。')
        code, body = self.request('/api/rental/organization?customer_id=2', 'sales')
        self.assertEqual(code, 403)
        self.assertEqual(json.loads(body)['error'], 'この顧客を扱う権限がありません。')
        code, body = self.request('/api/rental/organization?customer_id=1', 'sales')
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)['customer_id'], 1)

    def test_summary_matches_full_catalog_for_company_site_and_include_sites(self):
        full = self._full_catalog()
        common_contracts.synchronize(self.rental, full)
        company = r.get(self.rental, full, dict(entity='summary', customer_id=1))
        site = r.get(self.rental, full, dict(entity='summary', customer_id=1, site_id='s1'))
        bundled = r.get(self.rental, full, dict(entity='summary', customer_id=1, include_sites=1))
        self.assertEqual(self.json('/api/rental/records?entity=summary&customer_id=1'), company)
        self.assertEqual(self.json('/api/rental/records?entity=summary&customer_id=1&site_id=s1'), site)
        self.assertEqual(self.json('/api/rental/records?entity=summary&customer_id=1&include_sites=1'), bundled)
        self.assertEqual(site['departments'], len(r.overview_department_names(full, 1, 's1')))
        self.assertEqual(
            bundled['site_summaries']['s1']['departments'],
            site['departments'],
        )
        self.assertEqual(
            bundled['site_summaries']['s2']['departments'],
            r.get(self.rental, full, dict(entity='summary', customer_id=1, site_id='s2'))['departments'],
        )

    def test_summary_catalog_keeps_sync_and_size_inputs(self):
        desk = sqlite3.connect(self.desk)
        desk.row_factory = sqlite3.Row
        try:
            light = r.summary_catalog(desk, self.fixture.path, OWNER, department_customer_ids=[1])
            full = rental_management.catalog(desk, self.fixture.path, OWNER)
        finally:
            desk.close()
        self.assertEqual([x['id'] for x in light['customers']], [x['id'] for x in full['customers']])
        self.assertEqual(light['handles'], full['handles'])
        self.assertEqual(light['products'], full['products'])
        self.assertTrue(all('sizes' in p for p in light['products']))
        self.assertEqual(light['sites'], full['sites'])
        self.assertEqual(light['common_contracts'], full['common_contracts'])
        self.assertEqual(light['department_orders'][1], full['department_orders'][1])
        self.assertNotIn(2, light['department_orders'])
        self.assertNotIn('contract_masters', light)
        self.assertNotIn('presets', light)
        self.assertNotIn('personnelTargets', light)
        self.assertNotIn('productDisplay', light)

    def test_summary_still_synchronizes_including_sites(self):
        with patch.object(server.common_contracts, 'synchronize', wraps=common_contracts.synchronize) as sync:
            self.json('/api/rental/records?entity=summary&customer_id=1')
            self.assertTrue(sync.called)
            sync.reset_mock()
            self.json('/api/rental/records?entity=summary&customer_id=1&site_id=s1')
            self.assertTrue(sync.called)
            sync.reset_mock()
            self.json('/api/rental/records?entity=summary&customer_id=1&include_sites=1')
            self.assertTrue(sync.called)

    def test_catalog_without_params_matches_full_catalog(self):
        payload = self.json('/api/rental/catalog')
        expected = _jsonable(self._full_catalog())
        expected['user'] = dict(name='検証者', role='owner', manage=False, canImport=True)
        self.assertEqual(payload, expected)
        self.assertNotIn('home_summary', payload)
        self.assertEqual({str(k) for k in payload['department_orders']}, {'1', '2'})

    def _seed_customer_two_contracts(self):
        import web_requests
        cfg = web_requests.default_config()
        cfg['primary_user_id'] = 1
        cfg['departments'] = [dict(
            id='dep2',
            name='乙部署',
            contracts=[
                dict(
                    id='k-b', name='乙契約', kind='個人レンタル', default_qty=1, active=True,
                    service_type='レンタル',
                    uniforms=[dict(
                        id='u-b', customer_product_id=20, display_name='帽子', description='',
                        default_qty=1, sort_order=1, photo='', active=True,
                    )],
                ),
                dict(
                    id='k-b-stop', name='乙停止契約', kind='個人レンタル', default_qty=1, active=False,
                    service_type='レンタル',
                    uniforms=[dict(
                        id='u-b-stop', customer_product_id=20, display_name='帽子', description='',
                        default_qty=1, sort_order=1, photo='', active=True,
                    )],
                ),
            ],
        )]
        desk = sqlite3.connect(self.desk)
        desk.row_factory = sqlite3.Row
        try:
            with desk:
                desk.execute(
                    'INSERT OR REPLACE INTO web_request_customer_settings(customer_id,version,draft,publication,status) VALUES(?,?,?,?,?)',
                    (2, 1, json.dumps(cfg, ensure_ascii=False), None, 'draft'),
                )
        finally:
            desk.close()

    def test_include_summary_catalog_keeps_selected_customer_department_orders(self):
        plain = self.json('/api/rental/catalog')
        bundled = self.json('/api/rental/catalog?customer_id=1&include_summary=1')
        summary = self.json('/api/rental/records?entity=summary&customer_id=1')
        self.assertEqual(bundled['home_summary'], summary)
        self.assertEqual(bundled['department_orders']['1'], plain['department_orders']['1'])
        self.assertEqual(set(bundled['department_orders']), {'1'})
        skip = {'department_orders', 'home_summary', 'contract_masters'}
        self.assertEqual(
            {k: bundled[k] for k in bundled if k not in skip},
            {k: plain[k] for k in plain if k not in skip},
        )
        self.assertEqual(
            bundled['contract_masters'],
            [row for row in plain['contract_masters'] if row['customer_id'] == 1],
        )
        with patch.object(r, 'customer_department_orders', wraps=r.customer_department_orders) as orders:
            self.json('/api/rental/catalog?customer_id=1&include_summary=1')
            called = [call.args[1] for call in orders.call_args_list]
            self.assertEqual(called, [1])
            orders.reset_mock()
            self.json('/api/rental/catalog')
            called = [call.args[1] for call in orders.call_args_list]
            self.assertEqual(sorted(called), [1, 2])

    def test_include_summary_catalog_masters_match_selected_customer_slice(self):
        self._seed_customer_two_contracts()
        plain = self.json('/api/rental/catalog')
        bundled = self.json('/api/rental/catalog?customer_id=1&include_summary=1')
        other = self.json('/api/rental/catalog?customer_id=2&include_summary=1')
        self.assertTrue(any(row['customer_id'] == 1 for row in plain['contract_masters']))
        self.assertTrue(any(row['customer_id'] == 2 for row in plain['contract_masters']))
        self.assertEqual(
            bundled['contract_masters'],
            [row for row in plain['contract_masters'] if row['customer_id'] == 1],
        )
        self.assertEqual(
            other['contract_masters'],
            [row for row in plain['contract_masters'] if row['customer_id'] == 2],
        )
        self.assertFalse(any(row['customer_id'] != 1 for row in bundled['contract_masters']))
        skip = {'department_orders', 'home_summary', 'contract_masters'}
        self.assertEqual(
            {k: bundled[k] for k in bundled if k not in skip},
            {k: plain[k] for k in plain if k not in skip},
        )
        self.assertEqual(bundled['home_summary'], self.json('/api/rental/records?entity=summary&customer_id=1'))
        self.assertEqual(self.json('/api/rental/catalog?include_summary=1')['contract_masters'], plain['contract_masters'])
        self.assertEqual(self.json('/api/rental/catalog?customer_id=1')['contract_masters'], plain['contract_masters'])
        with patch.object(common_contracts, 'master_records', wraps=common_contracts.master_records) as masters:
            self.json('/api/rental/catalog?customer_id=1&include_summary=1')
            called = [set(call.args[1]) for call in masters.call_args_list]
            self.assertEqual(called, [{1}])
            masters.reset_mock()
            self.json('/api/rental/catalog')
            called = [set(call.args[1]) for call in masters.call_args_list]
            self.assertEqual(called, [{1, 2}])

    def test_include_summary_catalog_still_synchronizes(self):
        with patch.object(server.common_contracts, 'synchronize', wraps=common_contracts.synchronize) as sync:
            self.json('/api/rental/catalog?customer_id=1&include_summary=1')
            self.assertTrue(sync.called)

    def test_catalog_permission_errors_stay_the_same(self):
        for path in (
            '/api/rental/catalog',
            '/api/rental/catalog?customer_id=1&include_summary=1',
            '/api/rental/catalog?customer_id=2&include_summary=1',
        ):
            code, body = self.request(path, None)
            self.assertEqual(code, 401)
            self.assertEqual(json.loads(body)['error'], 'ログインしてからレンタル管理を開いてください。')
            code, body = self.request(path, 'floor')
            self.assertEqual(code, 403)
            self.assertEqual(json.loads(body)['error'], 'レンタル管理を利用する権限がありません。')

    def test_sales_cannot_read_invisible_customer_masters(self):
        self._seed_customer_two_contracts()
        sales = self.json('/api/rental/catalog?customer_id=1&include_summary=1', 'sales')
        self.assertEqual({row['customer_id'] for row in sales['contract_masters']}, {1})
        hidden = self.json('/api/rental/catalog?customer_id=2&include_summary=1', 'sales')
        self.assertNotIn('home_summary', hidden)
        self.assertEqual(hidden['contract_masters'], [])
        self.assertFalse(any(row['customer_id'] == 2 for row in hidden['contract_masters']))
        self.assertEqual([x['id'] for x in hidden['customers']], [1])
        plain = self.json('/api/rental/catalog', 'sales')
        self.assertEqual({row['customer_id'] for row in plain['contract_masters']}, {1})
        self.assertEqual(self.request('/api/rental/records?entity=summary&customer_id=2', 'sales')[0], 403)


if __name__ == '__main__':
    unittest.main()
