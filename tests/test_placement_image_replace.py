"""貼付け位置：同じ元ファイル名での画像差し替え（ダミーJPEG/PNGのみ）。"""
from __future__ import annotations

import base64
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import placement


def _connect(db_path):
    c = sqlite3.connect(str(db_path))
    c.row_factory = sqlite3.Row
    return c


def _handler(user=None):
    return SimpleNamespace(
        user=user or {'id': 1, 'name': '現場', 'login': 'floor2@example.co.jp', 'role': 'floor2', 'must_change': 0},
        path='/api/placements/save',
    )


def _jpeg_b64(color):
    buf = io.BytesIO()
    Image.new('RGB', (8, 8), color).save(buf, format='JPEG')
    return base64.b64encode(buf.getvalue()).decode()


def _png_b64(color):
    buf = io.BytesIO()
    Image.new('RGB', (8, 8), color).save(buf, format='PNG')
    return base64.b64encode(buf.getvalue()).decode()


class PlacementImageReplaceTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix='place-img-')
        self.data = Path(self._tmp.name)
        self.db = self.data / 'instructions.sqlite3'
        placement.bind(self.data)
        with _connect(self.db) as c:
            placement.schema(c)
            c.commit()

    def tearDown(self):
        self._tmp.cleanup()

    def _create(self, filename, color, customer='会社A', part='胸'):
        with _connect(self.db) as c:
            status, row = placement.create(
                _handler(),
                c,
                dict(customer=customer, part=part, filename=filename, data=_jpeg_b64(color)),
            )
            c.commit()
        self.assertEqual(status, 200)
        return row

    def test_same_original_name_replaces_image_and_bumps_version(self):
        created = self._create('same.jpg', (10, 20, 30))
        with _connect(self.db) as c:
            before = c.execute('SELECT * FROM placements WHERE id=?', (created['id'],)).fetchone()
            old_rel = before['relative_path']
            old_thumb = before['thumb_path']
            old_path = placement._safe_file(self.data, old_rel)
            self.assertTrue(old_path and old_path.is_file())
            status, saved = placement.update(
                _handler(),
                c,
                dict(
                    id=created['id'],
                    version=created['version'],
                    customer=created['customer'],
                    part=created['part'],
                    filename='same.jpg',
                    data=_jpeg_b64((200, 100, 50)),
                ),
            )
            c.commit()
        self.assertEqual(status, 200)
        self.assertEqual(saved['version'], created['version'] + 1)
        self.assertEqual(saved['originalName'], 'same.jpg')
        with _connect(self.db) as c:
            row = c.execute('SELECT * FROM placements WHERE id=?', (created['id'],)).fetchone()
            self.assertNotEqual(row['relative_path'], old_rel)
            self.assertTrue(placement._safe_file(self.data, row['relative_path']).is_file())
            self.assertFalse(old_path.is_file())
            if old_thumb:
                old_thumb_path = placement._safe_file(self.data, old_thumb)
                self.assertTrue(old_thumb_path is None or not old_thumb_path.is_file())
            hist = c.execute(
                'SELECT changes FROM placement_history WHERE placement_id=? ORDER BY id DESC LIMIT 1',
                (created['id'],),
            ).fetchone()
            changes = json.loads(hist['changes'])
            self.assertIn('image', changes)
            self.assertEqual(changes['image']['after'], '差し替え')
            status, payload, kind = placement.send_file(_handler(), c, created['id'], thumb=False)
        self.assertEqual(status, 200)
        self.assertIn(kind, ('image/jpeg', 'image/png'))
        with Image.open(io.BytesIO(payload)) as im:
            self.assertEqual(im.getpixel((0, 0))[:3], (200, 100, 50))

    def test_different_filename_replace_still_works(self):
        created = self._create('old.png', (1, 2, 3))
        with _connect(self.db) as c:
            status, saved = placement.update(
                _handler(),
                c,
                dict(
                    id=created['id'],
                    version=created['version'],
                    customer=created['customer'],
                    part=created['part'],
                    filename='new.png',
                    data=_png_b64((9, 8, 7)),
                ),
            )
            c.commit()
        self.assertEqual(status, 200)
        self.assertEqual(saved['version'], created['version'] + 1)
        self.assertEqual(saved['originalName'], 'new.png')

    def test_no_image_no_field_change_keeps_version(self):
        created = self._create('keep.jpg', (40, 40, 40))
        with _connect(self.db) as c:
            before = dict(c.execute('SELECT * FROM placements WHERE id=?', (created['id'],)).fetchone())
            status, saved = placement.update(
                _handler(),
                c,
                dict(
                    id=created['id'],
                    version=created['version'],
                    customer=created['customer'],
                    part=created['part'],
                ),
            )
            c.commit()
            after = dict(c.execute('SELECT * FROM placements WHERE id=?', (created['id'],)).fetchone())
        self.assertEqual(status, 200)
        self.assertEqual(saved['version'], created['version'])
        self.assertEqual(after['relative_path'], before['relative_path'])
        self.assertEqual(after['version'], before['version'])


if __name__ == '__main__':
    unittest.main()
