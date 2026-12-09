"""構成図画像の配信（ダミーPNG・一時フォルダーのみ）。"""
from __future__ import annotations

import tempfile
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

# 1x1 PNG
PNG = (
    b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01'
    b'\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00'
    b'\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82'
)


class RentalStructureImageTest(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.SettingsTest()
        self.fixture.setUp()
        self.root = Path(self.fixture.tmp.name)
        self.data = Path(tempfile.mkdtemp(dir=self.root))
        self.image = self.data / 'rental_structure.png'
        self.rental = self.data / 'rental.sqlite3'
        rental_management.initialize(self.rental)

        import sqlite3
        self.desk = self.root / 'desk.sqlite3'
        target = sqlite3.connect(self.desk)
        self.fixture.c.backup(target)
        target.close()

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
            patch.object(server, 'DATA', self.data),
            patch.object(server, 'RENTAL_DB', self.rental),
            patch.object(server, 'RENTAL_STRUCTURE_IMAGE', self.image),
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

    def request(self, path, role=None):
        headers = {}
        if role:
            headers['X-Test-Role'] = role
        req = Request(self.url + path, headers=headers)
        try:
            with urlopen(req, timeout=5) as response:
                return response.status, response.read(), dict(response.headers)
        except HTTPError as e:
            return e.code, e.read(), dict(e.headers)

    def test_returns_image_when_present(self):
        self.image.write_bytes(PNG)
        code, body, headers = self.request('/rental/structure-image', 'owner')
        self.assertEqual(code, 200)
        self.assertEqual(body, PNG)
        self.assertIn('image/png', headers.get('Content-Type', ''))
        self.assertEqual(headers.get('Cache-Control'), 'no-store')

    def test_missing_file_is_404(self):
        if self.image.exists():
            self.image.unlink()
        code, body, _headers = self.request('/rental/structure-image', 'owner')
        self.assertEqual(code, 404)
        self.assertEqual(body, b'')

    def test_path_query_cannot_choose_file(self):
        other = self.data / 'other.png'
        other.write_bytes(PNG + b'x')
        self.image.write_bytes(PNG)
        code, body, _ = self.request('/rental/structure-image?file=other.png', 'owner')
        self.assertEqual(code, 200)
        self.assertEqual(body, PNG)
        code2, body2, _ = self.request('/rental/structure-image/../other.png', 'owner')
        self.assertNotEqual(code2, 200)

    def test_requires_rental_permission(self):
        self.image.write_bytes(PNG)
        self.assertEqual(self.request('/rental/structure-image')[0], 401)
        self.assertEqual(self.request('/rental/structure-image', 'floor')[0], 403)
        self.assertEqual(self.request('/rental/structure-image', 'warehouse')[0], 200)


if __name__ == '__main__':
    unittest.main()
