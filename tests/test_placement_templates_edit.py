"""貼付け位置：制服見本の静的ファイル、画像編集の保存と復元、権限。ダミー画像のみ。"""
from __future__ import annotations

import base64
import io
import json
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import migration
import placement

TEMPLATES = ROOT / 'uniform-templates'
SERVER = (ROOT / 'server.py').read_text(encoding='utf-8')
INDEX = (ROOT / 'index.html').read_text(encoding='utf-8')
JS = (ROOT / 'placement.js').read_text(encoding='utf-8')


def _connect(db_path):
    c = sqlite3.connect(str(db_path))
    c.row_factory = sqlite3.Row
    return c


def _user(role='floor2', uid=1, name='現場', login='floor2@example.co.jp'):
    return {'id': uid, 'name': name, 'login': login, 'role': role, 'must_change': 0}


def _handler(user=None):
    return SimpleNamespace(user=user or _user(), path='/api/placements/edit')


def _png_bytes(color, size=(12, 10)):
    buf = io.BytesIO()
    Image.new('RGB', size, color).save(buf, format='PNG')
    return buf.getvalue()


def _png_b64(color, size=(12, 10)):
    return base64.b64encode(_png_bytes(color, size)).decode()


def _jpeg_b64(color):
    buf = io.BytesIO()
    Image.new('RGB', (8, 8), color).save(buf, format='JPEG')
    return base64.b64encode(buf.getvalue()).decode()


class PlacementTemplateFilesTest(unittest.TestCase):
    def test_manifest_and_svg_are_static_templates(self):
        man = json.loads((TEMPLATES / 'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(len(man), 48)
        colorable = [x for x in man if x.get('colorable')]
        self.assertEqual(len(colorable), 12)
        for item in man:
            self.assertTrue((TEMPLATES / item['front']).is_file())
            self.assertTrue((TEMPLATES / item['back']).is_file())
            svg = (TEMPLATES / item['front']).read_text(encoding='utf-8')
            self.assertIn('<svg', svg)
        self.assertFalse((ROOT / 'data' / 'uniform-templates').exists())
        self.assertNotIn('preview_all.png', [p.name for p in TEMPLATES.iterdir()])

    def test_server_serves_templates_and_edit_routes(self):
        self.assertIn("path.startswith('/uniform-templates/')", SERVER)
        self.assertIn('serve_uniform_template', SERVER)
        self.assertIn('/api/placements/edit', SERVER)
        self.assertIn('/api/placements/restore-image', SERVER)
        self.assertIn('/original', SERVER)
        self.assertIn('id="placementsampleopen"', INDEX)
        self.assertIn('見本から選ぶ', INDEX)
        self.assertIn('placementcardedit', JS)
        self.assertIn('data-editor-dash="1"', JS)
        self.assertIn("setPlacementEditorDash", JS)
        self.assertIn('paintPlacementEditorCanvas(canvas, false)', JS)
        self.assertIn('PLACEMENT_SAMPLE_SCALE=3', JS)
        self.assertIn('placementEditorScale', JS)
        self.assertIn('PLACEMENT_EDITOR_REF=400', JS)
        self.assertIn('placementEditorFontSize', JS)
        self.assertIn('openPlacementTextEditor', JS)
        self.assertIn('保存していない内容を破棄して閉じますか？', JS)
        self.assertIn('別の画像に差し替えますか？', JS)
        ga = (ROOT / 'general-admin.html').read_text(encoding='utf-8')
        self.assertIn('/style.css?v=20270101_delay_shortage_rows', INDEX)
        self.assertIn('/style.css?v=20270101_delay_shortage_rows', ga)
        self.assertIn('/placement.js?v=20270101_carry_stock', INDEX)
        self.assertIn('id="placementeditorwidth"', JS)
        self.assertIn('id="placementeditorwidthrange"', JS)


class PlacementSchemaEditTest(unittest.TestCase):
    def test_schema_adds_columns_without_dropping_rows(self):
        with tempfile.TemporaryDirectory(prefix='place-schema-') as tmp:
            db = Path(tmp) / 'instructions.sqlite3'
            with _connect(db) as c:
                c.execute('''CREATE TABLE placements (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_id INTEGER UNIQUE,
                    original_name TEXT NOT NULL DEFAULT '',
                    relative_path TEXT NOT NULL DEFAULT '',
                    thumb_path TEXT NOT NULL DEFAULT '',
                    customer TEXT NOT NULL DEFAULT '',
                    part TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    created_by_id INTEGER,
                    updated_by_id INTEGER,
                    version INTEGER NOT NULL DEFAULT 1
                )''')
                c.execute(
                    '''INSERT INTO placements(original_name,relative_path,thumb_path,customer,part,created_at,updated_at,version)
                       VALUES('a.png','images/placement/a.png','images/placement/thumbs/a.jpg','会社A','胸','2026-01-01','2026-01-01',1)'''
                )
                placement.schema(c)
                cols = {r[1] for r in c.execute('PRAGMA table_info(placements)')}
                self.assertIn('original_relative_path', cols)
                self.assertIn('original_thumb_path', cols)
                self.assertIn('overlay_json', cols)
                row = c.execute('SELECT customer, overlay_json FROM placements').fetchone()
                self.assertEqual(row['customer'], '会社A')
                self.assertEqual(row['overlay_json'], '')
                c.commit()


class PlacementOverlayEditTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix='place-edit-')
        self.data = Path(self._tmp.name)
        self.db = self.data / 'instructions.sqlite3'
        placement.bind(self.data)
        with _connect(self.db) as c:
            placement.schema(c)
            c.commit()

    def tearDown(self):
        self._tmp.cleanup()

    def _create(self, color=(10, 20, 30), filename='sample.png'):
        with _connect(self.db) as c:
            status, row = placement.create(
                _handler(),
                c,
                dict(customer='会社A', part='胸', filename=filename, data=_png_b64(color)),
            )
            c.commit()
        self.assertEqual(status, 200)
        return row

    def test_register_from_dummy_png_like_sample(self):
        created = self._create((240, 240, 240), '白衣（長袖）-正面.png')
        self.assertTrue(created['hasImage'])
        self.assertEqual(created['originalName'], '白衣（長袖）-正面.png')
        with _connect(self.db) as c:
            status, payload, kind = placement.send_file(_handler(), c, created['id'], thumb=False)
        self.assertEqual(status, 200)
        self.assertEqual(kind, 'image/png')
        with Image.open(io.BytesIO(payload)) as im:
            self.assertEqual(im.getpixel((0, 0))[:3], (240, 240, 240))

    def test_edit_keeps_original_and_updates_display_thumb(self):
        created = self._create((10, 20, 30))
        overlay = {
            'shapes': [
                {'id': 'a', 'type': 'rect', 'dash': True, 'color': '#cc0000', 'width': 4, 'x1': 1, 'y1': 1, 'x2': 8, 'y2': 8},
                {'id': 'b', 'type': 'arrow', 'dash': True, 'color': '#1a4db3', 'width': 2, 'x1': 0, 'y1': 0, 'x2': 6, 'y2': 6},
            ]
        }
        with _connect(self.db) as c:
            before = dict(c.execute('SELECT * FROM placements WHERE id=?', (created['id'],)).fetchone())
            status, saved = placement.save_overlay(
                _handler(),
                c,
                dict(
                    id=created['id'],
                    version=created['version'],
                    filename='placement-edit.png',
                    data=_png_b64((200, 10, 10)),
                    overlay=overlay,
                ),
            )
            c.commit()
            after = dict(c.execute('SELECT * FROM placements WHERE id=?', (created['id'],)).fetchone())
            hist = c.execute(
                'SELECT action FROM placement_history WHERE placement_id=? ORDER BY id DESC LIMIT 1',
                (created['id'],),
            ).fetchone()
        self.assertEqual(status, 200)
        self.assertTrue(saved['hasEdit'])
        self.assertEqual(saved['version'], created['version'] + 1)
        self.assertEqual(hist['action'], '画像を編集')
        self.assertEqual(after['original_relative_path'], before['relative_path'])
        self.assertNotEqual(after['relative_path'], before['relative_path'])
        self.assertTrue(placement._safe_file(self.data, after['original_relative_path']).is_file())
        self.assertTrue(placement._safe_file(self.data, after['relative_path']).is_file())
        self.assertTrue(placement._safe_file(self.data, after['thumb_path']).is_file())
        stored = json.loads(after['overlay_json'])
        self.assertTrue(stored['shapes'][0]['dash'])
        with _connect(self.db) as c:
            _, display, _ = placement.send_file(_handler(), c, created['id'], thumb=False)
            _, original, _ = placement.send_file(_handler(), c, created['id'], thumb=False, original=True)
            _, thumb, thumb_kind = placement.send_file(_handler(), c, created['id'], thumb=True)
        with Image.open(io.BytesIO(display)) as im:
            self.assertEqual(im.getpixel((0, 0))[:3], (200, 10, 10))
        with Image.open(io.BytesIO(original)) as im:
            self.assertEqual(im.getpixel((0, 0))[:3], (10, 20, 30))
        self.assertEqual(thumb_kind, 'image/jpeg')
        self.assertTrue(thumb)

    def test_restore_original_image(self):
        created = self._create((11, 22, 33))
        with _connect(self.db) as c:
            _, edited = placement.save_overlay(
                _handler(),
                c,
                dict(
                    id=created['id'],
                    version=created['version'],
                    filename='placement-edit.png',
                    data=_png_b64((90, 90, 90)),
                    overlay={'shapes': [{'id': 't', 'type': 'text', 'dash': False, 'color': '#000000', 'width': 2, 'x1': 1, 'y1': 8, 'x2': 1, 'y2': 8, 'text': '名前', 'font': 'Yu Gothic', 'fontSize': 24}]},
                ),
            )
            c.commit()
        with _connect(self.db) as c:
            status, restored = placement.restore_image(
                _handler(),
                c,
                dict(id=edited['id'], version=edited['version']),
            )
            c.commit()
            row = c.execute('SELECT * FROM placements WHERE id=?', (created['id'],)).fetchone()
            _, payload, _ = placement.send_file(_handler(), c, created['id'], thumb=False)
        self.assertEqual(status, 200)
        self.assertFalse(restored['hasEdit'])
        self.assertEqual(row['overlay_json'], '')
        self.assertEqual(row['original_relative_path'], '')
        with Image.open(io.BytesIO(payload)) as im:
            self.assertEqual(im.getpixel((0, 0))[:3], (11, 22, 33))

    def test_edit_requires_edit_role(self):
        created = self._create()
        sales = _handler(_user(role='sales', uid=2, name='営業', login='sales@example.co.jp'))
        with _connect(self.db) as c:
            status, body = placement.save_overlay(
                sales,
                c,
                dict(id=created['id'], version=created['version'], filename='x.png', data=_png_b64((1, 1, 1)), overlay={'shapes': []}),
            )
            self.assertEqual(status, 403)
            status, body = placement.restore_image(sales, c, dict(id=created['id'], version=created['version']))
            self.assertEqual(status, 403)

    def test_rejects_non_image_and_oversize(self):
        created = self._create()
        with _connect(self.db) as c:
            with self.assertRaises(ValueError):
                placement.save_overlay(
                    _handler(),
                    c,
                    dict(id=created['id'], version=created['version'], filename='x.gif', data=base64.b64encode(b'GIF89a-not-an-image').decode(), overlay={'shapes': []}),
                )
            huge = b'\x89PNG\r\n\x1a\n' + b'0' * (placement.MAX_BYTES + 10)
            with self.assertRaises(ValueError) as ctx:
                placement.save_overlay(
                    _handler(),
                    c,
                    dict(id=created['id'], version=created['version'], filename='x.png', data=base64.b64encode(huge).decode(), overlay={'shapes': []}),
                )
            self.assertIn('10MB', str(ctx.exception))

    def test_backup_includes_edited_image(self):
        created = self._create((3, 4, 5))
        with _connect(self.db) as c:
            placement.save_overlay(
                _handler(),
                c,
                dict(id=created['id'], version=created['version'], filename='placement-edit.png', data=_png_b64((7, 8, 9)), overlay={'shapes': []}),
            )
            c.commit()
            row = c.execute('SELECT * FROM placements WHERE id=?', (created['id'],)).fetchone()
            edited_name = Path(row['relative_path']).name
            original_name = Path(row['original_relative_path']).name

        def connect():
            return _connect(self.db)

        dest = placement.make_backup(connect, self.data)
        with zipfile.ZipFile(dest) as zf:
            names = zf.namelist()
        self.assertTrue(any(n.endswith(edited_name) for n in names))
        self.assertTrue(any(n.endswith(original_name) for n in names))

    def test_replace_image_clears_edit(self):
        created = self._create((1, 2, 3))
        with _connect(self.db) as c:
            _, edited = placement.save_overlay(
                _handler(),
                c,
                dict(id=created['id'], version=created['version'], filename='placement-edit.png', data=_png_b64((4, 5, 6)), overlay={'shapes': []}),
            )
            status, saved = placement.update(
                _handler(),
                c,
                dict(id=edited['id'], version=edited['version'], customer='会社A', part='胸', filename='new.jpg', data=_jpeg_b64((9, 9, 9))),
            )
            c.commit()
            row = c.execute('SELECT overlay_json, original_relative_path FROM placements WHERE id=?', (created['id'],)).fetchone()
        self.assertEqual(status, 200)
        self.assertFalse(saved['hasEdit'])
        self.assertEqual(row['overlay_json'], '')
        self.assertEqual(row['original_relative_path'], '')

    def test_float_font_size_rejected_by_server(self):
        created = self._create()
        with _connect(self.db) as c:
            with self.assertRaises(ValueError):
                placement.save_overlay(
                    _handler(),
                    c,
                    dict(
                        id=created['id'],
                        version=created['version'],
                        filename='placement-edit.png',
                        data=_png_b64((1, 2, 3)),
                        overlay={'shapes': [{'id': 't', 'type': 'text', 'dash': False, 'color': '#000000', 'width': 2, 'x1': 1, 'y1': 8, 'x2': 1, 'y2': 8, 'text': '名前', 'font': 'Yu Gothic', 'fontSize': 24.5}]},
                    ),
                )

    def test_large_image_accepts_scaled_width_and_font(self):
        with _connect(self.db) as c:
            status, created = placement.create(
                _handler(),
                c,
                dict(customer='会社A', part='胸', filename='large.png', data=_png_b64((20, 30, 40), (1200, 1440))),
            )
            c.commit()
        self.assertEqual(status, 200)
        with _connect(self.db) as c:
            status, saved = placement.save_overlay(
                _handler(),
                c,
                dict(
                    id=created['id'],
                    version=created['version'],
                    filename='placement-edit.png',
                    data=_png_b64((50, 60, 70), (1200, 1440)),
                    overlay={'shapes': [
                        {'id': 'r', 'type': 'rect', 'dash': True, 'color': '#cc0000', 'width': 12, 'x1': 10, 'y1': 10, 'x2': 80, 'y2': 80},
                        {'id': 't', 'type': 'text', 'dash': False, 'color': '#000000', 'width': 12, 'x1': 20, 'y1': 40, 'x2': 20, 'y2': 40, 'text': '名前', 'font': 'Yu Gothic', 'fontSize': 72},
                    ]},
                ),
            )
            c.commit()
            row = c.execute('SELECT overlay_json FROM placements WHERE id=?', (created['id'],)).fetchone()
        self.assertEqual(status, 200)
        stored = json.loads(row['overlay_json'])
        self.assertEqual(stored['shapes'][0]['width'], 12)
        self.assertEqual(stored['shapes'][1]['fontSize'], 72)
        with _connect(self.db) as c:
            with self.assertRaises(ValueError):
                placement.save_overlay(
                    _handler(),
                    c,
                    dict(
                        id=saved['id'],
                        version=saved['version'],
                        filename='placement-edit.png',
                        data=_png_b64((1, 2, 3), (1200, 1440)),
                        overlay={'shapes': [{'id': 't', 'type': 'text', 'dash': False, 'color': '#000000', 'width': 12, 'x1': 1, 'y1': 8, 'x2': 1, 'y2': 8, 'text': '名前', 'font': 'Yu Gothic', 'fontSize': 400}]},
                    ),
                )

    def test_half_pixel_rounding_matches_javascript(self):
        self.assertEqual(placement._js_round(8.5), 9)
        self.assertEqual(placement._js_round(10.5), 11)
        min_width, max_width, min_font, max_font = placement._overlay_limits((425, 425))
        self.assertLessEqual(min_width, 9)
        self.assertGreaterEqual(max_width, 9)
        self.assertEqual(max_font, 102)
        min420, max420, min_font420, _ = placement._overlay_limits((420, 420))
        self.assertEqual(min_font420, 10)
        self.assertLessEqual(min420, placement._js_round(8 * 1.05))
        self.assertGreaterEqual(max420, placement._js_round(8 * 1.05))
        self.assertGreaterEqual(max_width, placement._js_round(20 * 1.0625))
        with _connect(self.db) as c:
            status, created = placement.create(
                _handler(),
                c,
                dict(customer='会社A', part='胸', filename='half.png', data=_png_b64((20, 30, 40), (425, 425))),
            )
            c.commit()
        self.assertEqual(status, 200)
        with _connect(self.db) as c:
            status, saved = placement.save_overlay(
                _handler(),
                c,
                dict(
                    id=created['id'],
                    version=created['version'],
                    filename='placement-edit.png',
                    data=_png_b64((50, 60, 70), (425, 425)),
                    overlay={'shapes': [
                        {'id': 'r', 'type': 'rect', 'dash': False, 'color': '#cc0000', 'width': 9, 'x1': 10, 'y1': 10, 'x2': 80, 'y2': 80},
                        {'id': 't', 'type': 'text', 'dash': False, 'color': '#000000', 'width': 9, 'x1': 20, 'y1': 40, 'x2': 20, 'y2': 40, 'text': '名前', 'font': 'Yu Gothic', 'fontSize': 102},
                    ]},
                ),
            )
            c.commit()
        self.assertEqual(status, 200)
        self.assertTrue(saved['hasEdit'])

    def test_width_range_and_legacy_overlay(self):
        created = self._create()
        overlay_ok = {
            'shapes': [
                {'id': 'a', 'type': 'line', 'dash': False, 'color': '#cc0000', 'width': 1, 'x1': 1, 'y1': 1, 'x2': 8, 'y2': 8},
                {'id': 'b', 'type': 'rect', 'dash': True, 'color': '#1a4db3', 'width': 20, 'x1': 1, 'y1': 1, 'x2': 8, 'y2': 8},
                {'id': 'c', 'type': 'ellipse', 'dash': False, 'color': '#000000', 'width': 7, 'x1': 1, 'y1': 1, 'x2': 8, 'y2': 8},
            ]
        }
        with _connect(self.db) as c:
            status, saved = placement.save_overlay(
                _handler(),
                c,
                dict(
                    id=created['id'],
                    version=created['version'],
                    filename='placement-edit.png',
                    data=_png_b64((9, 9, 9)),
                    overlay=overlay_ok,
                ),
            )
            c.commit()
        self.assertEqual(status, 200)
        self.assertEqual([s['width'] for s in saved['overlay']['shapes']], [1, 20, 7])
        with _connect(self.db) as c:
            for bad in (0, 21, 4.5):
                with self.assertRaises(ValueError):
                    placement.save_overlay(
                        _handler(),
                        c,
                        dict(
                            id=saved['id'],
                            version=saved['version'],
                            filename='placement-edit.png',
                            data=_png_b64((8, 8, 8)),
                            overlay={'shapes': [{'id': 'x', 'type': 'arrow', 'dash': False, 'color': '#cc0000', 'width': bad, 'x1': 0, 'y1': 0, 'x2': 4, 'y2': 4}]},
                        ),
                    )
        with _connect(self.db) as c:
            status, created_large = placement.create(
                _handler(),
                c,
                dict(customer='会社A', part='袖', filename='large.png', data=_png_b64((20, 30, 40), (1200, 1440))),
            )
            c.commit()
        self.assertEqual(status, 200)
        min_width, max_width, _, _ = placement._overlay_limits((1200, 1440))
        self.assertEqual(min_width, 1)
        self.assertEqual(max_width, 60)
        with _connect(self.db) as c:
            status, saved_large = placement.save_overlay(
                _handler(),
                c,
                dict(
                    id=created_large['id'],
                    version=created_large['version'],
                    filename='placement-edit.png',
                    data=_png_b64((50, 60, 70), (1200, 1440)),
                    overlay={'shapes': [
                        {'id': 'legacy', 'type': 'rect', 'dash': False, 'color': '#cc0000', 'width': 4, 'x1': 10, 'y1': 10, 'x2': 80, 'y2': 80},
                        {'id': 'scaled', 'type': 'arrow', 'dash': True, 'color': '#1a4db3', 'width': 21, 'x1': 0, 'y1': 0, 'x2': 40, 'y2': 10},
                    ]},
                ),
            )
            c.commit()
            _, loaded = placement.get(_handler(), c, created_large['id'])
        self.assertEqual(status, 200)
        self.assertEqual(saved_large['overlay']['shapes'][0]['width'], 4)
        self.assertEqual(loaded['overlay']['shapes'][1]['width'], 21)
        with _connect(self.db) as c:
            with self.assertRaises(ValueError):
                placement.save_overlay(
                    _handler(),
                    c,
                    dict(
                        id=saved_large['id'],
                        version=saved_large['version'],
                        filename='placement-edit.png',
                        data=_png_b64((1, 2, 3), (1200, 1440)),
                        overlay={'shapes': [{'id': 'x', 'type': 'line', 'dash': False, 'color': '#cc0000', 'width': 61, 'x1': 0, 'y1': 0, 'x2': 4, 'y2': 4}]},
                    ),
                )
        parsed = placement._parse_overlay(
            json.dumps({'shapes': [
                {'id': 'a', 'type': 'line', 'dash': False, 'color': '#cc0000', 'width': 2, 'x1': 0, 'y1': 0, 'x2': 4, 'y2': 4},
                {'id': 'b', 'type': 'rect', 'dash': True, 'color': '#000000', 'width': 8, 'x1': 1, 'y1': 1, 'x2': 5, 'y2': 5},
            ]}),
            image_size=(1200, 1440),
        )
        self.assertEqual([s['width'] for s in parsed['shapes']], [2, 8])

    def test_jpeg_edit_save_accepted(self):
        created = self._create()
        with _connect(self.db) as c:
            status, saved = placement.save_overlay(
                _handler(),
                c,
                dict(
                    id=created['id'],
                    version=created['version'],
                    filename='placement-edit.jpg',
                    data=_jpeg_b64((12, 34, 56)),
                    overlay={'shapes': []},
                ),
            )
            c.commit()
            _, payload, kind = placement.send_file(_handler(), c, created['id'], thumb=False)
        self.assertEqual(status, 200)
        self.assertTrue(saved['hasEdit'])
        self.assertEqual(kind, 'image/jpeg')
        with Image.open(io.BytesIO(payload)) as im:
            self.assertEqual(im.format, 'JPEG')


class PlacementOriginalPathMigrationTest(unittest.TestCase):
    def test_restore_check_includes_original_image_paths(self):
        with tempfile.TemporaryDirectory(prefix='place-mig-') as tmp:
            db = Path(tmp) / 'instructions.sqlite3'
            with _connect(db) as c:
                placement.schema(c)
                c.execute(
                    '''INSERT INTO placements(original_name,relative_path,thumb_path,original_relative_path,original_thumb_path,customer,part,created_at,updated_at,version)
                       VALUES('a.png','images/placement/a.png','images/placement/thumbs/a.jpg','/tmp/evil.png','images/placement/thumbs/a.jpg','会社A','胸','2026-01-01','2026-01-01',1)'''
                )
                c.commit()
            with self.assertRaises(migration.MigrationError):
                migration._assert_relative_image_paths(db)


if __name__ == '__main__':
    unittest.main()
