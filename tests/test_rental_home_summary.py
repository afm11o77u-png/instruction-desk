"""概要の home_summary と summary 軽量化（ダミーデータのみ）。"""
from __future__ import annotations

import json
import sqlite3
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from http.server import ThreadingHTTPServer

import common_contracts
import rental_management
import server
import test_web_request_settings as fixtures
import web_request_organizations as org
from rental_management import service as r


ORG = dict(
    nodes=[
        dict(id='c1', parent_id=None, kind='company', name='顧客A社', customer_id=1, direct_group_name='直下'),
        dict(id='s1', parent_id='c1', kind='site', name='本店', customer_id=1, site_type='事業所'),
        dict(id='s2', parent_id='c1', kind='site', name='支店', customer_id=1, site_type='店舗'),
        dict(id='c2', parent_id=None, kind='company', name='顧客B社', customer_id=2),
        dict(id='s3', parent_id='c2', kind='site', name='乙本店', customer_id=2, site_type='店舗'),
    ],
    customer_scopes=[],
    staff_scopes=[dict(user_id=2, node_id='c1')],
)


class HomeSummaryHTTPTest(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.SettingsTest()
        self.fixture.setUp()
        self.fixture.save()
        self.root = Path(self.fixture.tmp.name)
        self.desk = self.root / 'desk.sqlite3'
        target = sqlite3.connect(self.desk)
        self.fixture.c.backup(target)
        target.close()
        self._write_org(ORG)
        self._assign_primary(2, 1)
        self.rental = self.root / 'rental.sqlite3'
        rental_management.initialize(self.rental)
        owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        desk = sqlite3.connect(self.desk)
        desk.row_factory = sqlite3.Row
        try:
            data = rental_management.catalog(desk, self.fixture.path, owner)
            common_contracts.synchronize(self.rental, data)
            writable = dict(data, sharedContracts=False)
            rental_management.save(self.rental, writable, owner, dict(
                entity='contract', customer_id=1, name='通常契約', kind='個人レンタル',
                start_date='2026-01-01', end_date='', active=True,
                lines=[dict(customer_product_id=10, quantity=3)],
            ))
            self.contract = rental_management.get(self.rental, data, dict(entity='contracts', customer_id=1))['rows'][0]['id']
            home = rental_management.save(self.rental, data, owner, dict(
                entity='wearer', customer_id=1, employee_code='E1', name='本店太郎',
                status='在籍', site_id='s1', contract_ids=[self.contract],
            ))['id']
            branch = rental_management.save(self.rental, data, owner, dict(
                entity='wearer', customer_id=1, employee_code='E2', name='支店花子',
                status='在籍', site_id='s2', contract_ids=[self.contract],
            ))['id']
            unit_home = rental_management.save(self.rental, data, owner, dict(
                entity='unit', customer_id=1, barcode='BC-HOME', customer_product_id=10,
                size='M', status='待機',
            ))['id']
            unit_branch = rental_management.save(self.rental, data, owner, dict(
                entity='unit', customer_id=1, barcode='BC-BRANCH', customer_product_id=10,
                size='M', status='待機',
            ))['id']
            rental_management.save(self.rental, data, owner, dict(
                entity='loan', action='issue', unit_id=unit_home, wearer_id=home,
                contract_id=self.contract, issued_date='2026-11-01',
            ))
            rental_management.save(self.rental, data, owner, dict(
                entity='loan', action='issue', unit_id=unit_branch, wearer_id=branch,
                contract_id=self.contract, issued_date='2026-11-02',
            ))
            rental_management.save(self.rental, writable, owner, dict(
                entity='contract', customer_id=2, name='乙契約', kind='個人レンタル',
                start_date='2026-01-01', end_date='', active=True,
                lines=[dict(customer_product_id=20, quantity=1)],
            ))
            self.full_data = data
        finally:
            desk.close()

        class Handler(server.Handler):
            def session_user(self, c, apply_view_as=True):
                self.real_user = None
                self.view_as = None
                role = self.headers.get('X-Test-Role')
                ids = {'owner': 1, 'sales': 2, 'other': 3, 'warehouse': 4, 'floor': 5}
                mapped = 'sales' if role == 'other' else role
                user = dict(id=ids.get(role, 1), name='検証者', role=mapped, manage=0, must_change=0) if role else None
                self.real_user = user
                return user

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.host = '127.0.0.1:' + str(self.http.server_address[1])
        self.url = 'http://' + self.host
        self.patches = [
            patch.object(server, 'DB', self.desk),
            patch.object(server, 'STOCK_DB', self.fixture.path),
            patch.object(server, 'RENTAL_DB', self.rental),
            patch.object(server, 'ALLOWED_HOSTS', {self.host}),
            patch.object(server, 'ALLOWED_ORIGINS', {self.url}),
        ]
        for p in self.patches:
            p.start()
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        for p in reversed(self.patches):
            p.stop()
        self.fixture.tearDown()

    def _write_org(self, payload):
        c = sqlite3.connect(self.desk)
        c.row_factory = sqlite3.Row
        org.schema(c)
        with c:
            c.execute(
                'UPDATE web_request_org_settings SET payload=?, version=version+1 WHERE id=1',
                (json.dumps(payload, ensure_ascii=False),),
            )
        c.close()

    def _assign_primary(self, customer_id, user_id):
        c = sqlite3.connect(self.desk)
        c.row_factory = sqlite3.Row
        import web_requests
        web_requests.schema(c)
        cfg = web_requests.default_config()
        cfg['primary_user_id'] = user_id
        with c:
            c.execute(
                'INSERT OR REPLACE INTO web_request_customer_settings(customer_id,version,draft,publication,status) VALUES(?,?,?,?,?)',
                (customer_id, 1, json.dumps(cfg, ensure_ascii=False), None, 'draft'),
            )
        c.close()

    def request(self, path, role='owner'):
        headers = {'X-Test-Role': role} if role else {}
        req = Request(self.url + path, headers=headers)
        try:
            with urlopen(req, timeout=5) as response:
                return response.status, response.read()
        except HTTPError as e:
            return e.code, e.read()

    def json(self, path, role='owner'):
        code, body = self.request(path, role)
        self.assertEqual(code, 200, body)
        return json.loads(body)

    def test_catalog_without_params_stays_the_same(self):
        payload = self.json('/api/rental/catalog')
        self.assertNotIn('home_summary', payload)
        self.assertIn('department_orders', payload)
        self.assertIn('1', {str(k) for k in payload['department_orders']})
        self.assertIn('2', {str(k) for k in payload['department_orders']})

    def test_home_summary_matches_company_summary(self):
        catalog = self.json('/api/rental/catalog?customer_id=1&include_summary=1')
        summary = self.json('/api/rental/records?entity=summary&customer_id=1')
        self.assertEqual(catalog['home_summary'], summary)
        self.assertEqual(summary['sites'], 2)
        self.assertEqual(summary['active_wearers'], 2)
        self.assertEqual(summary['in_use'], 2)
        self.assertEqual(
            summary['in_use_by_service'],
            [
                dict(service_type='レンタル', count=2),
                dict(service_type='リース', count=0),
                dict(service_type='CL', count=0),
            ],
        )

    def test_home_summary_omitted_for_out_of_scope_customer(self):
        catalog = self.json('/api/rental/catalog?customer_id=2&include_summary=1', 'sales')
        self.assertNotIn('home_summary', catalog)
        self.assertEqual(self.request('/api/rental/records?entity=summary&customer_id=2', 'sales')[0], 403)

    def test_include_sites_matches_individual_site_summaries(self):
        company = self.json('/api/rental/records?entity=summary&customer_id=1')
        bundled = self.json('/api/rental/records?entity=summary&customer_id=1&include_sites=1')
        self.assertEqual({k: bundled[k] for k in company}, company)
        home = self.json('/api/rental/records?entity=summary&customer_id=1&site_id=s1')
        branch = self.json('/api/rental/records?entity=summary&customer_id=1&site_id=s2')
        self.assertEqual(bundled['site_summaries']['s1'], home)
        self.assertEqual(bundled['site_summaries']['s2'], branch)
        self.assertEqual(home['active_wearers'], 1)
        self.assertEqual(branch['units'], 1)
        self.assertNotIn('s3', bundled['site_summaries'])

    def test_summary_reads_only_target_customer_department_orders(self):
        with patch.object(r, 'customer_department_orders', wraps=r.customer_department_orders) as orders:
            self.json('/api/rental/records?entity=summary&customer_id=1')
            called = [call.args[1] for call in orders.call_args_list]
            self.assertEqual(called, [1])
            orders.reset_mock()
            self.json('/api/rental/records?entity=summary&customer_id=1&site_id=s1')
            called = [call.args[1] for call in orders.call_args_list]
            self.assertEqual(called, [1])
            orders.reset_mock()
            self.json('/api/rental/records?entity=summary&customer_id=1&include_sites=1')
            called = [call.args[1] for call in orders.call_args_list]
            self.assertEqual(called, [1])

    def test_summary_still_synchronizes_contracts(self):
        with patch.object(server.common_contracts, 'synchronize', wraps=common_contracts.synchronize) as sync:
            self.json('/api/rental/records?entity=summary&customer_id=1')
            self.assertTrue(sync.called)
            sync.reset_mock()
            self.json('/api/rental/records?entity=summary&customer_id=1&site_id=s1')
            self.assertTrue(sync.called)

    def test_light_summary_matches_full_catalog_numbers(self):
        desk = sqlite3.connect(self.desk)
        desk.row_factory = sqlite3.Row
        try:
            full = rental_management.catalog(
                desk, self.fixture.path,
                dict(id=1, name='主管理者', role='owner', manage=0, must_change=0),
            )
            company = r.get(self.rental, full, dict(entity='summary', customer_id=1))
            site = r.get(self.rental, full, dict(entity='summary', customer_id=1, site_id='s1'))
        finally:
            desk.close()
        self.assertEqual(self.json('/api/rental/records?entity=summary&customer_id=1'), company)
        self.assertEqual(self.json('/api/rental/records?entity=summary&customer_id=1&site_id=s1'), site)


if __name__ == '__main__':
    unittest.main()
