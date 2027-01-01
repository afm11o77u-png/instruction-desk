"""営業デスクへの統合: トップ、旧URL、embed 配信。"""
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
SWITCHER = (ROOT / 'workspace-switcher.js').read_text(encoding='utf-8')
APP = (ROOT / 'app.js').read_text(encoding='utf-8')
PLACEMENT = (ROOT / 'placement.js').read_text(encoding='utf-8')
RENTAL_APP = (ROOT / 'rental_management' / 'app.js').read_text(encoding='utf-8')
RENTAL_HTML = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')


class SalesDeskUnifySourceTest(unittest.TestCase):
    def test_top_card_renamed_and_rental_entry_removed(self):
        home = INDEX[INDEX.index('workspace-home-grid'):INDEX.index('workspace-home-note')]
        self.assertIn('<h2>営業デスク</h2>', home)
        self.assertIn('指示書とユニフォーム管理（着用者・異動・料金）を扱います。', home)
        self.assertIn('営業デスクを開く', home)
        self.assertNotIn('data-workspace="rental"', home)
        self.assertNotIn('href="/rental"', home)
        self.assertIn('data-workspace="info"', home)
        self.assertIn('data-workspace="stock"', home)
        self.assertIn('data-workspace="cleaning"', home)
        self.assertIn('data-workspace="mark"', home)
        self.assertNotIn("['rental','ユニフォーム管理'", SWITCHER)

    def test_desk_menu_groups_and_embed_hooks(self):
        desk = INDEX[INDEX.index('id="desknav"'):INDEX.index('id="markopsnav"')]
        self.assertIn('data-subgroup="desk-orders"', desk)
        self.assertIn('data-subgroup="desk-rental"', desk)
        self.assertNotIn('<details class="navsubgroup" data-subgroup="desk-orders"', desk)
        self.assertNotIn('<summary>指示書</summary>', desk)
        self.assertIn('navsubgroup-heading', desk)
        self.assertIn('data-view="all"', desk)
        self.assertIn('data-view="web-requests"', desk)
        self.assertIn('id="personalformatsopen"', desk)
        orders = desk[desk.index('data-subgroup="desk-orders"'):desk.index('data-subgroup="desk-rental"')]
        self.assertIn('data-view="carry-out"', orders)
        self.assertGreater(orders.index('管理担当持込（一覧・出庫）'), orders.index('自分の書式'))
        for view in ('rental-home', 'rental-wearers', 'rental-transfers', 'rental-fees'):
            self.assertIn(f'data-view="{view}"', desk)
        self.assertNotIn('バーコード発行', desk)
        self.assertIn('id="rentalframe"', INDEX)
        self.assertIn("/rental/uniforms?embed=1", APP)
        self.assertIn("embed:'1'", APP)
        self.assertIn("rental-embed-nav", PLACEMENT)
        self.assertIn("rental-embed-nav", RENTAL_APP)
        self.assertIn('function followRentalEmbedNav', APP)
        self.assertIn("searchParams.set('embed', '1')", RENTAL_APP)
        self.assertIn("dataset.rentalEmbed='1'", RENTAL_HTML)
        self.assertIn('function rentalDeskReturnUrl', RENTAL_APP)
        self.assertIn("back.searchParams.set('module', 'desk')", RENTAL_APP)
        self.assertNotIn("back.searchParams.set('embed', '1')", RENTAL_APP)
        css = (ROOT / 'rental_management' / 'style.css').read_text(encoding='utf-8')
        self.assertIn('html[data-rental-embed="1"] .rental-brand .brandrow', css)
        self.assertNotIn('html[data-rental-embed="1"] .rental-brand,', css)
        self.assertIn('id="menu-legacy-import"', RENTAL_HTML)


class SalesDeskUnifyHttpTest(unittest.TestCase):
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
        for item in self.patches:
            item.start()
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        for item in reversed(self.patches):
            item.stop()
        self.fixture.tearDown()

    def request_raw(self, path, role=None):
        conn = http.client.HTTPConnection(self.host, timeout=5)
        headers = {'X-Test-Role': role} if role else {}
        conn.request('GET', path, headers=headers)
        resp = conn.getresponse()
        status, location, body = resp.status, resp.getheader('Location'), resp.read()
        conn.close()
        return status, location, body

    def test_old_rental_urls_redirect_to_sales_desk(self):
        cases = [
            ('/rental?customer_id=1', '/?module=desk&view=rental-home&customer_id=1'),
            ('/rental/wearers?customer_id=7', '/?module=desk&view=rental-wearers&customer_id=7'),
            ('/rental/transfer-schedules', '/?module=desk&view=rental-transfers'),
            ('/rental/rental-fees?customer_id=3&month=2026-12', '/?module=desk&view=rental-fees&customer_id=3&month=2026-12'),
            ('/rental/data-view?customer_id=3&month=2026-11', '/?module=desk&view=rental-fees&customer_id=3&month=2026-11#delivery-view'),
        ]
        for path, location in cases:
            code, got, _ = self.request_raw(path, 'owner')
            self.assertEqual(code, 302, path)
            self.assertEqual(got, location, path)
        code, location, body = self.request_raw('/rental/uniforms?customer_id=1', 'owner')
        self.assertEqual(code, 302)
        self.assertEqual(location, '/?module=info&view=barcode-issue')

    def test_embed_keeps_rental_pages_and_barcode_issue(self):
        for path in (
            '/rental?embed=1&customer_id=1',
            '/rental/wearers?embed=1',
            '/rental/transfer-schedules?embed=1',
            '/rental/rental-fees?embed=1',
            '/rental/uniforms?embed=1',
        ):
            code, location, body = self.request_raw(path, 'sales')
            self.assertEqual(code, 200, path)
            self.assertIsNone(location, path)
            self.assertIn('ユニフォーム管理'.encode(), body)
        code, location, _ = self.request_raw('/rental/data-view?embed=1', 'sales')
        self.assertEqual(code, 302)
        self.assertEqual(location, '/rental/rental-fees?embed=1#delivery-view')

    def test_redirect_still_requires_rental_permission(self):
        self.assertEqual(self.request_raw('/rental', None)[0], 401)
        self.assertEqual(self.request_raw('/rental/wearers', 'floor')[0], 403)
        self.assertEqual(self.request_raw('/rental?embed=1', 'floor')[0], 403)


if __name__ == '__main__':
    unittest.main()
