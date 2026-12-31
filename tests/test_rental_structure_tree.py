"""ユニフォーム管理の構成図API（組織ノードの読み取り専用・ダミーデータのみ）。"""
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

import server
import rental_management
import test_web_request_settings as fixtures
import web_request_organizations as org
import web_requests as web_requests


ORG_WITH_SITES = dict(
    nodes=[
        dict(id='c1', parent_id=None, kind='company', name='顧客A社', customer_id=1, direct_group_name='直下'),
        dict(id='r1', parent_id='c1', kind='region', name='北海道', customer_id=1),
        dict(id='s1', parent_id='r1', kind='site', name='札幌店', customer_id=1, site_type='店舗'),
        dict(id='s2', parent_id='c1', kind='site', name='本社', customer_id=1, site_type='事業所'),
        dict(id='c2', parent_id=None, kind='company', name='顧客B社', customer_id=2),
    ],
    customer_scopes=[],
    staff_scopes=[dict(user_id=2, node_id='c1')],
)


class RentalStructureTreeTest(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.SettingsTest()
        self.fixture.setUp()
        self.root = Path(self.fixture.tmp.name)
        self.desk = self.root / 'desk.sqlite3'
        target = sqlite3.connect(self.desk)
        self.fixture.c.backup(target)
        target.close()
        self.rental = self.root / 'rental.sqlite3'
        rental_management.initialize(self.rental)
        self._write_org(ORG_WITH_SITES)
        # 担当未設定だと営業が全顧客を見られるため、顧客Bは別担当にして範囲外にする
        self._assign_primary(1, 1)
        self._assign_primary(2, 1)

        class Handler(server.Handler):
            def session_user(self, c, apply_view_as=True):
                self.real_user = None
                self.view_as = None
                role = self.headers.get('X-Test-Role')
                if not role:
                    return None
                uid = int(self.headers.get('X-Test-User-Id') or '1')
                user = dict(id=uid, name='検証者', role=role, manage=0, must_change=0)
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
        web_requests.schema(c)
        cfg = web_requests.default_config()
        cfg['primary_user_id'] = user_id
        with c:
            c.execute(
                'INSERT OR REPLACE INTO web_request_customer_settings(customer_id,version,draft,publication,status) VALUES(?,?,?,?,?)',
                (customer_id, 1, json.dumps(cfg, ensure_ascii=False), None, 'draft'),
            )
        c.close()

    def request(self, path, role=None, user_id=None):
        headers = {}
        if role:
            headers['X-Test-Role'] = role
        if user_id is not None:
            headers['X-Test-User-Id'] = str(user_id)
        req = Request(self.url + path, headers=headers)
        try:
            with urlopen(req, timeout=5) as response:
                return response.status, response.read(), dict(response.headers)
        except HTTPError as e:
            return e.code, e.read(), dict(e.headers)

    def test_returns_organization_nodes_for_customer_with_sites(self):
        code, body, headers = self.request('/api/rental/organization?customer_id=1', 'owner')
        self.assertEqual(code, 200)
        self.assertEqual(headers.get('Cache-Control'), 'no-store')
        data = json.loads(body)
        self.assertEqual(data['customer_id'], 1)
        kinds = {n['id']: n['kind'] for n in data['nodes']}
        self.assertEqual(kinds['c1'], 'company')
        self.assertEqual(kinds['r1'], 'region')
        self.assertEqual(kinds['s1'], 'site')
        self.assertEqual(kinds['s2'], 'site')
        self.assertNotIn('c2', kinds)
        site = next(n for n in data['nodes'] if n['id'] == 's1')
        self.assertEqual(site['name'], '札幌店')
        self.assertEqual(site['site_type'], '店舗')

    def test_customer_without_sites_has_no_site_nodes(self):
        code, body, _ = self.request('/api/rental/organization?customer_id=2', 'owner')
        self.assertEqual(code, 200)
        data = json.loads(body)
        self.assertEqual(data['customer_id'], 2)
        self.assertTrue(all(n['kind'] != 'site' for n in data['nodes']))
        self.assertEqual([n['id'] for n in data['nodes']], ['c2'])

    def test_requires_login_and_rental_permission(self):
        self.assertEqual(self.request('/api/rental/organization?customer_id=1')[0], 401)
        self.assertEqual(self.request('/api/rental/organization?customer_id=1', 'floor')[0], 403)
        self.assertEqual(self.request('/api/rental/organization?customer_id=1', 'warehouse')[0], 200)

    def test_other_customer_is_forbidden_for_scoped_sales(self):
        code, body, _ = self.request('/api/rental/organization?customer_id=1', 'sales', user_id=2)
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)['customer_id'], 1)
        code2, body2, _ = self.request('/api/rental/organization?customer_id=2', 'sales', user_id=2)
        self.assertEqual(code2, 403)
        self.assertIn('権限', json.loads(body2)['error'])

    def test_structure_image_route_removed(self):
        code, _body, _headers = self.request('/rental/structure-image', 'owner')
        self.assertNotEqual(code, 200)
        self.assertIn(code, (404, 400, 405))

    def test_page_has_structure_panel_not_image(self):
        code, body, _ = self.request('/rental?embed=1', 'owner')
        self.assertEqual(code, 200)
        html = body.decode()
        self.assertIn('id="structure-panel"', html)
        self.assertIn('構成図', html)
        self.assertNotIn('id="structure-diagram"', html)
        self.assertNotIn('/rental/structure-image', html)
        self.assertIn('20261212_idcode_pick_target', html)
        self.assertIn('structure-diagram-height', html)
        self.assertIn('org-diagram-height.js', html)
        self.assertIn('structure-diagram-size', html)
        self.assertIn('id="structure-body"', html)
        app = (Path(__file__).resolve().parents[1] / 'rental_management' / 'app.js').read_text(encoding='utf-8')
        self.assertIn('placeStructureHeightInFrame', app)
        self.assertIn('function syncStructurePanel', app)
        self.assertIn("addEventListener('pageshow'", app)
        self.assertIn('event.persisted', app)
        self.assertIn('ensureStructureVisibleAndLoaded', app)
        self.assertIn('data-structure-reload', app)


if __name__ == '__main__':
    unittest.main()
