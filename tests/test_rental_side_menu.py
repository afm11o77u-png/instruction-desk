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
        code, body = self.request('/rental?embed=1')
        self.assertEqual(code, 200)
        html = body.decode()
        self.assertNotIn('id="tabs"', html)
        self.assertNotIn('customer-tabs', html)
        self.assertIn('class="rental-menu"', html)
        self.assertIn('id="customer-nav"', html)
        self.assertIn('<a data-tab="home" href="/rental">概要</a>', html)
        self.assertNotIn('data-tab="contracts"', html)
        self.assertNotIn('tab=contracts', html)
        self.assertIn('<a data-tab="uniforms" href="/rental/uniforms" hidden>バーコード発行</a>', html)
        self.assertNotIn('契約とバーコード発行・着用者一覧', html)
        self.assertIn('契約と着用者一覧を確認します。', html)
        self.assertIn('<a data-tab="wearers_roster" href="/rental/wearers">着用者一覧</a>', html)
        self.assertIn('<button type="button" id="menu-customer-name"', html)
        self.assertNotIn('id="menu-change-customer"', html)
        self.assertNotIn('id="pick-customer"', html)
        self.assertNotIn('id="change-customer"', html)
        self.assertNotIn('id="customer-pick"', html)
        self.assertNotIn('<button data-tab="home"', html)
        self.assertNotIn('この顧客の登録を始める', html)
        self.assertNotIn('この土台でできること', html)
        self.assertNotIn('start-cards', html)
        css = (Path(__file__).resolve().parents[1] / 'rental_management' / 'style.css').read_text(encoding='utf-8')
        self.assertIn('.rental-side-nav button,.rental-side-nav a', css)
        self.assertNotIn('.start-cards', css)
        self.assertRegex(css, r'#menu-customer-name\{[^}]*cursor:pointer')
        self.assertIn('#menu-customer-name:hover,#menu-customer-name:focus', css)
        self.assertIn('/rental/style.css?v=20270101_exchange_pending_btn', html)
        self.assertIn('.rental-side-nav a[hidden]{display:none!important}', css)
        self.assertIn('.rental-layout{display:flex;flex-direction:column', css)
        self.assertIn('.rental-menu{position:sticky;top:0;z-index:40', css)
        self.assertNotIn('grid-template-columns:230px', css)
        self.assertNotIn('grid-template-columns:205px', css)
        self.assertIn('box-shadow:inset 0 -3px #1e4937', css)
        self.assertNotIn('inset 4px 0 #93c4a3', css)
        self.assertEqual(html.count('data-workspace-switch'), 1)
        self.assertEqual(html.count('業務を切り替える'), 1)
        switch_at = html.index('業務を切り替える')
        import_at = html.index('id="menu-legacy-import"')
        nav_at = html.index('class="rental-side-nav"')
        self.assertLess(switch_at, import_at)
        self.assertLess(import_at, nav_at)
        self.assertNotIn('id="menu-legacy-import"', html.split('class="rental-side-nav"', 1)[1].split('</nav>', 1)[0])
        self.assertRegex(css, r'#menu-legacy-import\{[^}]*order:2')
        self.assertRegex(css, r'#menu-legacy-import\{[^}]*margin-left:8px')
        self.assertRegex(css, r'#menu-legacy-import\{[^}]*padding:6px 10px 6px 18px')
        self.assertIn('20261212_idcode_pick_target', html)
        self.assertNotIn('<header>', html.split('<main>', 1)[0])
        self.assertIn('id="user-name"', html)
        self.assertIn('class="menu-title"', html)
        self.assertRegex(css, r'\.rental-side-nav\{[^}]*order:1')
        self.assertRegex(css, r'\.rental-side-nav\{[^}]*justify-content:flex-start')
        self.assertRegex(css, r'\.rental-side-nav\{[^}]*margin:0 auto 0 0')
        self.assertRegex(css, r'\.rental-brand \.workspace-back\{[^}]*order:2')
        self.assertRegex(css, r'\.rental-brand \.workspace-back\{[^}]*margin-left:auto')
        self.assertRegex(css, r'\.rental-brand \.brandrow\{[^}]*order:3')
        self.assertRegex(css, r'\.menu-title\{[^}]*display:none')
        self.assertRegex(css, r'\.menu-user\{[^}]*display:none')
        self.assertNotIn('.rental-side-nav{order:4', css)
        self.assertNotIn('justify-content:flex-end', css.split('.rental-side-nav{', 1)[1].split('}', 1)[0])
        self.assertNotIn('.menu-user{order:3;margin-left:auto}', css)


if __name__ == '__main__':
    unittest.main()
