"""ユニフォーム管理のバーコード発行メニュー非表示と直接アクセス時の移動。"""
from __future__ import annotations

import http.client
import sqlite3
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from http.server import ThreadingHTTPServer

import server
import rental_management
import test_web_request_settings as fixtures


ROOT = Path(__file__).resolve().parents[1]
INDEX = (ROOT / 'index.html').read_text(encoding='utf-8')
ACCOUNT = (ROOT / 'account.js').read_text(encoding='utf-8')
APP = (ROOT / 'app.js').read_text(encoding='utf-8')
PLACEMENT = (ROOT / 'placement.js').read_text(encoding='utf-8')
RENTAL_HTML = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')


class RentalBarcodeIssueHiddenTest(unittest.TestCase):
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
        self.patches = [
            patch.object(server, 'DB', self.desk),
            patch.object(server, 'STOCK_DB', self.fixture.path),
            patch.object(server, 'RENTAL_DB', self.rental),
            patch.object(server, 'ALLOWED_HOSTS', {self.host}),
            patch.object(server, 'ALLOWED_ORIGINS', {'http://' + self.host}),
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

    def request_raw(self, path, role=None):
        conn = http.client.HTTPConnection(self.host, timeout=5)
        headers = {'X-Test-Role': role} if role else {}
        conn.request('GET', path, headers=headers)
        resp = conn.getresponse()
        status, location, body = resp.status, resp.getheader('Location'), resp.read()
        conn.close()
        return status, location, body

    def test_menu_hidden_and_copy_updated(self):
        self.assertIn('<a data-tab="uniforms" href="/rental/uniforms" hidden>バーコード発行</a>', RENTAL_HTML)
        self.assertIn('契約と着用者一覧を確認します。', RENTAL_HTML)
        self.assertNotIn('契約とバーコード発行・着用者一覧', RENTAL_HTML)
        self.assertIn("location.replace('/?module=info&view=barcode-issue')", RENTAL_HTML)
        self.assertIn("q.get('embed') !== '1'", RENTAL_HTML)

    def test_top_barcode_issue_view_still_accepted(self):
        self.assertIn('data-view="barcode-issue"', INDEX)
        self.assertIn("requested==='info'", ACCOUNT)
        self.assertIn("route.get('view')", PLACEMENT)
        self.assertIn("want='/rental/uniforms?embed=1'", APP)

    def test_direct_uniforms_redirects_and_embed_still_opens(self):
        code, location, _ = self.request_raw('/rental/uniforms', 'owner')
        self.assertEqual(code, 302)
        self.assertEqual(location, '/?module=info&view=barcode-issue')
        code, location, _ = self.request_raw('/rental/uniforms?customer_id=1', 'owner')
        self.assertEqual(code, 302)
        self.assertEqual(location, '/?module=info&view=barcode-issue')
        code, location, body = self.request_raw('/rental/uniforms?embed=1', 'owner')
        self.assertEqual(code, 200)
        self.assertIsNone(location)
        html = body.decode()
        self.assertIn('id="uniforms-panel"', html)
        self.assertIn('data-tab="uniforms"', html)
        code, location, body = self.request_raw('/rental/wearers', 'owner')
        self.assertEqual(code, 302)
        self.assertEqual(location, '/?module=desk&view=rental-wearers')
        code, location, _ = self.request_raw('/rental', 'owner')
        self.assertEqual(code, 302)
        self.assertEqual(location, '/?module=desk&view=rental-home')
        code, location, body = self.request_raw('/rental/wearers?embed=1', 'owner')
        self.assertEqual(code, 200)
        self.assertIsNone(location)
        self.assertIn('着用者一覧', body.decode())


if __name__ == '__main__':
    unittest.main()
