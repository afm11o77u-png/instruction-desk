"""ユニフォーム管理のサイドメニュー化（HTML・ダミーHTTP）。"""
from __future__ import annotations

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


class RentalSideMenuTest(unittest.TestCase):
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

        class Handler(server.Handler):
            def session_user(self, c, apply_view_as=True):
                self.real_user = None
                self.view_as = None
                role = self.headers.get('X-Test-Role')
                user = dict(id=1, name='検証者', role=role, manage=0, must_change=0) if role else None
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

    def request(self, path, role='owner'):
        headers = {'X-Test-Role': role} if role else {}
        req = Request(self.url + path, headers=headers)
        try:
            with urlopen(req, timeout=5) as response:
                return response.status, response.read()
        except HTTPError as e:
            return e.code, e.read()

    def test_side_menu_without_horizontal_tabs(self):
        code, body = self.request('/rental')
        self.assertEqual(code, 200)
        html = body.decode()
        self.assertNotIn('id="tabs"', html)
        self.assertNotIn('customer-tabs', html)
        self.assertIn('class="rental-menu"', html)
        self.assertIn('id="customer-nav"', html)
        self.assertIn('data-tab="home"', html)
        self.assertIn('data-tab="contracts"', html)
        self.assertIn('data-tab="uniforms"', html)
        self.assertIn('概要', html)
        self.assertIn('契約', html)
        self.assertIn('着用者・制服', html)
        self.assertIn('id="menu-change-customer"', html)
        self.assertEqual(html.count('data-workspace-switch'), 1)
        self.assertEqual(html.count('業務を切り替える'), 1)
        self.assertIn('20261210_structure_category', html)
        self.assertNotIn('<header>', html.split('<main>', 1)[0])


if __name__ == '__main__':
    unittest.main()
