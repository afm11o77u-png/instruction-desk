"""見取図ブロック内の顧客。ダミー配置だけを使う（実データは読まない）。"""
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

DOM_JS = ROOT / 'tests' / 'test_ishikari_block_customers_dom.js'
MISSING = Path('/tmp/ishikari-block-customers-no-real-seed.json')


def _ensure_jsdom():
    check = subprocess.run(['node', '-e', "require('jsdom')"], cwd=ROOT, capture_output=True, text=True)
    if check.returncode == 0:
        return
    install = subprocess.run(['npm', 'install', '--no-save', 'jsdom@24'], cwd=ROOT, capture_output=True, text=True)
    if install.returncode != 0:
        raise RuntimeError(install.stdout + install.stderr)


def _block(bid, text='ダミー', col=1, **extra):
    block = dict(id=bid, r=1, c=col, rs=1, cs=1, text=text, size=12,
                 bg='#DCECDF', fg='#173A30', border='trbl', vertical=False, dir='h')
    block.update(extra)
    return block


def _customer(cid='c1', name='顧客1', **extra):
    cust = dict(id=cid, name=name, dir='h', size=12, rot=0, x=0.5, y=0.5)
    cust.update(extra)
    return cust


def _data(blocks, items=None):
    return dict(columns=[36] * 8, rows=[27] * 8, blocks=blocks, items=items or [], route=[])


class BlockCustomersTest(unittest.TestCase):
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

    def test_customers_roundtrip_and_empty_is_omitted(self):
        raw = [
            _customer('c1', '  顧客1  ', dir='l', size=10.26, rot=-1.24, x=0.3334, y=0.6666, extra=True),
            _customer('c2', '顧客2', dir='v', size=6, rot=-180, x=0, y=1),
            _customer('c3', '顧客3', dir='r', size=40, rot=180, x=1, y=0),
        ]
        block = _block('b', '区画', customers=raw)
        plain = _block('plain', 'そのまま', col=2)
        empty = _block('empty', '空', col=3, customers=[])
        none = _block('none', '無し', col=4, customers=None)
        base = _data([block, plain, empty, none])
        clean = m.validate(base, base)
        saved = m.save(self.c, base, 0, '検証者')
        again = m.validate(saved['data'], saved['data'])
        loaded = m.read(self.c)['data']
        expect = [
            dict(id='c1', name='顧客1', dir='l', size=10.3, rot=-1.2, x=0.333, y=0.667),
            dict(id='c2', name='顧客2', dir='v', size=6, rot=-180, x=0, y=1),
            dict(id='c3', name='顧客3', dir='r', size=40, rot=180, x=1, y=0),
        ]
        for source in (clean, saved['data'], loaded, again):
            self.assertEqual(source['blocks'][0]['customers'], expect)
            self.assertEqual(list(source['blocks'][0]['customers'][0]), ['id', 'name', 'dir', 'size', 'rot', 'x', 'y'])
            for other in source['blocks'][1:]:
                self.assertNotIn('customers', other)
        wh = m.save_warehouse(self.c, base, 0, '検証者')
        self.assertEqual(m.read_warehouse(self.c, m.WAREHOUSE2)['data']['blocks'][0]['customers'], expect)
        self.assertNotIn('customers', wh['data']['blocks'][1])
        thirty = _block('many', '多', customers=[_customer(f'c{i}', f'名{i}', y=i / 30) for i in range(30)])
        self.assertEqual(len(m.validate(_data([thirty]), _data([thirty]))['blocks'][0]['customers']), 30)

    def test_invalid_customers_are_rejected(self):
        cases = [
            ({'customers': 'ダミー'}, '読めませんでした'),
            ({'customers': [_customer(f'c{i}', f'名{i}') for i in range(31)]}, '30件まで'),
            ({'customers': ['ダミー']}, '件目の顧客'),
            ({'customers': [_customer('', 'ダミー')]}, 'ID'),
            ({'customers': [_customer('c' * 41, 'ダミー')]}, 'ID'),
            ({'customers': [_customer('same', 'A'), _customer('same', 'B')]}, 'ID'),
            ({'customers': [_customer('c1', '  ')]}, '顧客名'),
            ({'customers': [_customer('c1', '')]}, '顧客名'),
            ({'customers': [_customer('c1', 'あ' * 61)]}, '顧客名'),
            ({'customers': [_customer('c1', 'ダミー\n名')]}, '顧客名'),
            ({'customers': [_customer('c1', name=1)]}, '顧客名'),
            ({'customers': [_customer('c1', dir='x')]}, '文字の向き'),
            ({'customers': [_customer('c1', size=True)]}, '文字の大きさ'),
            ({'customers': [_customer('c1', size=5.9)]}, '文字の大きさ'),
            ({'customers': [_customer('c1', size=40.1)]}, '文字の大きさ'),
            ({'customers': [_customer('c1', size='12')]}, '文字の大きさ'),
            ({'customers': [_customer('c1', rot=False)]}, '回転'),
            ({'customers': [_customer('c1', rot=180.1)]}, '回転'),
            ({'customers': [_customer('c1', rot=-180.1)]}, '回転'),
            ({'customers': [_customer('c1', x=True)]}, '位置'),
            ({'customers': [_customer('c1', x=-0.001)]}, '位置'),
            ({'customers': [_customer('c1', y=1.001)]}, '位置'),
        ]
        for extra, pattern in cases:
            block = _block('bad', '区画', **extra)
            with self.assertRaisesRegex(ValueError, pattern):
                m.validate(_data([block]), _data([block]))
        with self.assertRaisesRegex(ValueError, '30件まで'):
            m.save(self.c, _data([_block('bad', customers=[_customer(f'c{i}', f'名{i}') for i in range(31)])]), 0, '検証者')
        self.assertEqual(m.read(self.c)['version'], 0)

    def test_excel_lists_customer_names_and_leaves_plain_blocks(self):
        blocks = [
            _block('named', 'ブロック名', col=1, dir='h', customers=[_customer('c1', '顧客1', y=0.3), _customer('c2', '顧客2', y=0.7)]),
            _block('blank', '   ', col=2, dir='v', vertical=True, customers=[_customer('c3', '顧客1'), _customer('c4', '顧客2')]),
            _block('plain', 'そのまま\n改行', col=3, dir='l', vertical=True),
            _block('empty', '空配列', col=4, customers=[]),
        ]
        data = m.validate(_data(blocks), _data(blocks))
        self.assertNotIn('customers', data['blocks'][2])
        self.assertNotIn('customers', data['blocks'][3])
        for use_template in (False, True):
            book = openpyxl.load_workbook(io.BytesIO(m.build_xlsx(data, use_template=use_template)))
            ws = book.worksheets[0]
            named, blank, plain, empty = (ws.cell(1, col) for col in (1, 2, 3, 4))
            self.assertEqual(named.value, 'ブロック名\n顧客1\n顧客2')
            self.assertEqual(blank.value, '顧客1\n顧客2')
            self.assertEqual(plain.value, 'そのまま\n改行')
            self.assertEqual(empty.value, '空配列')
            self.assertEqual(named.alignment.textRotation, 0)
            self.assertEqual(blank.alignment.textRotation, 255)
            self.assertEqual(plain.alignment.textRotation, 90)
            self.assertEqual(empty.alignment.textRotation, 0)
            for cell in (named, blank, plain, empty):
                self.assertTrue(cell.alignment.wrap_text)


class BlockCustomersPageTest(unittest.TestCase):
    def test_dom_places_customers_and_adds_list_rows(self):
        _ensure_jsdom()
        result = subprocess.run(['node', str(DOM_JS)], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('ok', result.stdout)


if __name__ == '__main__':
    unittest.main()
