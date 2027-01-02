"""画面表示フォント（Inter / Noto Sans JP）の同梱・配信と、印刷用指定の維持。"""
from __future__ import annotations

import sys
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import server

FONT_LINK = '/fonts.css?v=20270101_ui_fonts'
PAGES = (
    'index.html',
    'request-web.html',
    'rental_management/index.html',
    'picking.html',
    'picking-board.html',
    'picking-history.html',
    'mark-guide.html',
    'desk-guide.html',
    'estimates.html',
    'factory-flags.html',
    'general-admin.html',
    'cleaning-sort.html',
    'cleaning-sort-outbound.html',
    'cleaning-sort-returns.html',
    'cleaning-sort-barcode-delete.html',
    'cleaning-sort-delivery-slips.html',
    'customer-accounts.html',
    'request-web-login.html',
    'users.html',
    'stock-desk/static/index.html',
    'stock-desk/static/ishikari-2f.html',
    'stock-desk/static/qr-mobile.html',
)
PRINT_FONTS = {
    'style.css': 'font-family:"BIZ UDPGothic","Yu Gothic UI","Yu Gothic",Meiryo,sans-serif',
    'sheet.css': 'font-family:"BIZ UDPGothic","Yu Gothic UI","Yu Gothic",Meiryo,sans-serif',
    'estimates.css': 'font-family:"BIZ UDPGothic","Yu Gothic UI","Meiryo",sans-serif',
    'size-sheets.css': 'font-family:"BIZ UDPGothic","Yu Gothic UI","Meiryo",sans-serif',
    'sheet.js': 'font-family:"BIZ UDPGothic","Yu Gothic UI","Yu Gothic",Meiryo,sans-serif',
    'box_ticket.js': 'font-family:"Yu Gothic",Meiryo,sans-serif',
    'barcode-label.js': 'font-family:"Yu Gothic","YuGothic",Meiryo,"Hiragino Kaku Gothic ProN",sans-serif',
    'fixed_label.js': 'font-family:"Yu Gothic","YuGothic",Meiryo,"MS Gothic"',
    'handwrite_label.js': 'font-family:"Yu Gothic","YuGothic","Hiragino Kaku Gothic ProN",Meiryo,sans-serif',
    'placement.js': 'font-family:"BIZ UDPGothic","Yu Gothic UI","Yu Gothic",Meiryo,sans-serif',
}


class UiFontsTest(unittest.TestCase):
    def test_pages_load_fonts_css(self):
        for name in PAGES:
            html = (ROOT / name).read_text(encoding='utf-8')
            self.assertIn(FONT_LINK, html, name)

    def test_fonts_css_self_hosted(self):
        css = (ROOT / 'fonts.css').read_text(encoding='utf-8')
        self.assertIn('--font-ui:"Inter","Noto Sans JP"', css)
        self.assertIn('font-display:swap', css)
        self.assertIn('unicode-range:', css)
        self.assertNotIn('fonts.googleapis.com', css)
        self.assertNotIn('fonts.gstatic.com', css)
        self.assertTrue((ROOT / 'fonts' / 'inter-latin.woff2').is_file())
        self.assertTrue((ROOT / 'fonts' / 'OFL-Inter.txt').is_file())
        self.assertTrue((ROOT / 'fonts' / 'OFL-NotoSansJP.txt').is_file())
        self.assertGreaterEqual(len(list((ROOT / 'fonts').glob('noto-sans-jp-*.woff2'))), 20)

    def test_print_font_family_unchanged(self):
        for name, needle in PRINT_FONTS.items():
            text = (ROOT / name).read_text(encoding='utf-8')
            self.assertIn(needle, text, name)
        fonts = (ROOT / 'fonts.css').read_text(encoding='utf-8')
        self.assertNotIn('@media print', fonts)
        self.assertIn('font:16px/1.5 "Yu Gothic UI",Meiryo,sans-serif', (ROOT / 'mark-guide.html').read_text(encoding='utf-8'))
        self.assertIn('font: 16px/1.6 "Yu Gothic UI", Meiryo, sans-serif;', (ROOT / 'desk-guide.html').read_text(encoding='utf-8'))
        ishikari = (ROOT / 'stock-desk/static/ishikari-2f.html').read_text(encoding='utf-8')
        self.assertIn('font:15px/1.55 "Meiryo",sans-serif', ishikari)
        self.assertLess(ishikari.find('/fonts.css?v=20270101_ui_fonts'), ishikari.find('<style>'))
        self.assertIn('font-family:sans-serif;', (ROOT / 'kintai.js').read_text(encoding='utf-8'))
        self.assertNotIn('font-family:var(--font-ui', (ROOT / 'kintai.js').read_text(encoding='utf-8'))
        placement = (ROOT / 'placement.js').read_text(encoding='utf-8')
        self.assertIn("PLACEMENT_EDITOR_FONTS=['Yu Gothic','Meiryo','MS Gothic','MS Mincho','BIZ UDGothic']", placement)

    def test_subcontractor_can_load_fonts(self):
        import subcontractors
        self.assertTrue(subcontractors.factory_path_allowed('/fonts.css', 'GET'))
        self.assertTrue(subcontractors.factory_path_allowed('/fonts/inter-latin.woff2', 'GET'))
        self.assertTrue(subcontractors.factory_path_allowed('/fonts/noto-sans-jp-120.woff2', 'GET'))
        self.assertFalse(subcontractors.factory_path_allowed('/fonts/inter-latin.woff2', 'POST'))
        self.assertFalse(subcontractors.factory_path_allowed('/fonts/../server.py', 'GET'))
        css = (ROOT / 'cleaning-sort.css').read_text(encoding='utf-8')
        self.assertIn('var(--font-ui,"Yu Gothic UI",Meiryo,sans-serif)', css)

    def test_server_serves_fonts_with_long_cache(self):
        class Handler(server.Handler):
            def log_message(self, *args):
                pass

        http = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        host = '127.0.0.1:' + str(http.server_address[1])
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        with patch.object(server, 'ALLOWED_HOSTS', {host}):
            thread.start()
            try:
                conn = HTTPConnection('127.0.0.1', http.server_address[1], timeout=10)
                conn.request('GET', '/fonts.css?v=20270101_ui_fonts', headers={'Host': host})
                css = conn.getresponse()
                css_body = css.read()
                self.assertEqual(css.status, 200)
                self.assertIn('text/css', css.getheader('Content-Type'))
                self.assertEqual(css.getheader('Cache-Control'), 'public, max-age=31536000, immutable')
                self.assertIn(b'@font-face', css_body)
                conn.close()

                conn = HTTPConnection('127.0.0.1', http.server_address[1], timeout=10)
                conn.request('GET', '/fonts/inter-latin.woff2?v=20270101_ui_fonts', headers={'Host': host})
                font = conn.getresponse()
                body = font.read()
                self.assertEqual(font.status, 200)
                self.assertEqual(font.getheader('Content-Type'), 'font/woff2')
                self.assertEqual(font.getheader('Cache-Control'), 'public, max-age=31536000, immutable')
                self.assertGreater(len(body), 1000)
                conn.close()
            finally:
                http.shutdown()
                http.server_close()
                thread.join()


if __name__ == '__main__':
    unittest.main()
