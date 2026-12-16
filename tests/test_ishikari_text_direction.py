"""見取図ブロックの文字の向き。ダミー配置だけを使う（実データは読まない）。"""
import io
import sqlite3
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import openpyxl

import ishikari_shelves as m

DOM_JS = ROOT / 'tests' / 'test_ishikari_text_direction_dom.js'
MISSING = Path('/tmp/ishikari-text-direction-no-real-seed.json')


def _ensure_jsdom():
    check = subprocess.run(['node', '-e', "require('jsdom')"], cwd=ROOT, capture_output=True, text=True)
    if check.returncode == 0:
        return
    install = subprocess.run(['npm', 'install', '--no-save', 'jsdom@24'], cwd=ROOT, capture_output=True, text=True)
    if install.returncode != 0:
        raise RuntimeError(install.stdout + install.stderr)


def _block(bid, text='ダミー', col=1, **extra):
    block = dict(id=bid, r=1, c=col, rs=1, cs=1, text=text, size=12,
                 bg='#DCECDF', fg='#173A30', border='trbl', vertical=False)
    block.update(extra)
    return block


def _data(blocks):
    return dict(columns=[36] * 8, rows=[27] * 8, blocks=blocks, items=[], route=[])


class TextDirectionTest(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(':memory:', isolation_level=None)
        self.patches = [
            mock.patch.object(m, 'SEED_PATH', MISSING),
            mock.patch.object(m, 'TEMPLATE_XLSX', MISSING.with_suffix('.xlsx')),
        ]
        for item in self.patches:
            item.start()
        self.addCleanup(self.c.close)
        for item in self.patches:
            self.addCleanup(item.stop)

    def test_legacy_vertical_keeps_orientation_through_save(self):
        left = _block('old-l', '旧縦\n書き', vertical=True)
        horiz = _block('old-h', '旧横', col=2, vertical=False)
        self.assertNotIn('dir', left)
        self.assertNotIn('dir', horiz)
        clean = m.validate(_data([left, horiz]), _data([left, horiz]))
        self.assertEqual([(b['dir'], b['vertical']) for b in clean['blocks']], [('l', True), ('h', False)])
        self.assertEqual(m.validate(clean, clean)['blocks'], clean['blocks'])
        saved = m.save(self.c, _data([left, horiz]), 0, '検証者')
        self.assertEqual([(b['dir'], b['vertical']) for b in saved['data']['blocks']], [('l', True), ('h', False)])
        again = m.save(self.c, saved['data'], saved['version'], '検証者')
        self.assertEqual([(b['dir'], b['vertical']) for b in again['data']['blocks']], [('l', True), ('h', False)])
        # 旧データは vertical のときの 90 / 0 のまま。向きは変わらない。
        for source in (_data([left, horiz]), again['data']):
            book = openpyxl.load_workbook(io.BytesIO(m.build_xlsx(source, use_template=False)))
            ws = book.worksheets[0]
            self.assertEqual(ws.cell(1, 1).alignment.textRotation, 90)
            self.assertEqual(ws.cell(1, 2).alignment.textRotation, 0)
            self.assertEqual(ws.cell(1, 1).value, '旧縦\n書き')
            self.assertTrue(ws.cell(1, 1).alignment.wrap_text)

    def test_explicit_null_dir_follows_vertical(self):
        block = _block('nil', 'ダミー', vertical=True)
        block['dir'] = None
        clean = m.validate(_data([block]), _data([block]))
        self.assertEqual((clean['blocks'][0]['dir'], clean['blocks'][0]['vertical']), ('l', True))

    def test_four_dirs_roundtrip_and_excel_rotation(self):
        blocks = [
            _block('bh', '横\n書き', col=1, dir='h', vertical=True),
            _block('bv', '縦\n書き', col=2, dir='v', vertical=False),
            _block('bl', '左\n回転', col=3, dir='l'),
            _block('br', '右\n回転', col=4, dir='r'),
        ]
        clean = m.validate(_data(blocks), _data(blocks))
        self.assertEqual([(b['dir'], b['vertical']) for b in clean['blocks']], [
            ('h', False), ('v', True), ('l', True), ('r', True),
        ])
        saved = m.save(self.c, clean, 0, '検証者')
        loaded = m.read(self.c)['data']
        self.assertEqual(saved['version'], 1)
        self.assertEqual([(b['dir'], b['vertical'], b['text']) for b in loaded['blocks']],
                         [(b['dir'], b['vertical'], b['text']) for b in clean['blocks']])
        book = openpyxl.load_workbook(io.BytesIO(m.build_xlsx(loaded, use_template=False)))
        ws = book.worksheets[0]
        expect = {'h': 0, 'v': 255, 'l': 90, 'r': 180}
        for block in loaded['blocks']:
            cell = ws.cell(block['r'], block['c'])
            self.assertEqual(cell.value, block['text'])
            self.assertIn('\n', cell.value)
            self.assertTrue(cell.alignment.wrap_text)
            self.assertEqual(cell.alignment.textRotation, expect[block['dir']], block['dir'])

    def test_invalid_dir_is_rejected_and_not_saved(self):
        for bad in ('x', 'H', 'vertical', '', ' ', 0, 1, True, False, ['v'], {'v': 1}):
            with self.assertRaisesRegex(ValueError, '文字の向き'):
                m.validate(_data([_block('bad', dir=bad)]), _data([_block('bad', dir=bad)]))
        with self.assertRaisesRegex(ValueError, '文字の向き'):
            m.save(self.c, _data([_block('bad', dir='nope')]), 0, '検証者')
        self.assertEqual(m.read(self.c)['version'], 0)


class TextDirectionPageTest(unittest.TestCase):
    def test_dom_direction_select_and_pre_line(self):
        _ensure_jsdom()
        result = subprocess.run(['node', str(DOM_JS)], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('ok', result.stdout)


if __name__ == '__main__':
    unittest.main()
