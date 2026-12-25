"""サイズ表の手動横線と空白行（ダミーデータのみ）。"""
from __future__ import annotations

import io
import sqlite3
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree as ET

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import size_sheets


def _ensure_jsdom() -> None:
    check = subprocess.run(['node', '-e', "require('jsdom')"], cwd=ROOT, capture_output=True, text=True)
    if check.returncode == 0:
        return
    install = subprocess.run(
        ['npm', 'install', '--no-save', 'jsdom@24'],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if install.returncode != 0:
        raise RuntimeError(install.stdout + install.stderr)


def _db():
    c = sqlite3.connect(':memory:')
    c.row_factory = sqlite3.Row
    size_sheets.schema(c)
    return c


def _user():
    return {
        'id': 1,
        'login': 'owner@example.test',
        'name': 'ownerダミー',
        'role': 'owner',
        'must_change': 0,
        'active': 1,
        'manage': 0,
        'overview': 0,
    }


def _handler():
    return SimpleNamespace(user=_user(), path='/api/size-sheets')


def _row(**kwargs):
    base = {
        'customer': 'ダミー商事',
        'department': '営業',
        'managementNo': '001',
        'name': '山田',
        'items': ['M'],
        'qtys': ['1'],
        'employeeCode': 'E01',
        'note': '',
        'strike': False,
    }
    base.update(kwargs)
    return base


def _empty_row():
    return {
        'customer': '',
        'department': '',
        'managementNo': '',
        'name': '',
        'items': [''],
        'qtys': [''],
        'employeeCode': '',
        'note': '',
        'strike': False,
    }


def _export_xlsx_bytes(payload):
    exported = size_sheets.export_xlsx(_handler(), None, payload)
    if exported[0] != 200:
        raise AssertionError(exported)
    return exported[1]


def _load_xlsx(payload):
    return load_workbook(io.BytesIO(_export_xlsx_bytes(payload))).active


def _strike_line_anchors(xlsx_bytes):
    with zipfile.ZipFile(io.BytesIO(xlsx_bytes)) as zf:
        names = zf.namelist()
        if 'xl/drawings/drawing1.xml' not in names:
            return []
        root = ET.fromstring(zf.read('xl/drawings/drawing1.xml'))
    ns = {
        'xdr': 'http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing',
        'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    }
    anchors = []
    for anchor in root.findall('xdr:twoCellAnchor', ns):
        frm = anchor.find('xdr:from', ns)
        to = anchor.find('xdr:to', ns)
        path = anchor.find('.//a:path', ns)
        pts = path.findall('a:moveTo/a:pt', ns) + path.findall('a:lnTo/a:pt', ns) if path is not None else []
        anchors.append({
            'editAs': anchor.get('editAs'),
            'from_col': int(frm.find('xdr:col', ns).text),
            'from_row': int(frm.find('xdr:row', ns).text),
            'from_col_off': int(frm.find('xdr:colOff', ns).text),
            'from_row_off': int(frm.find('xdr:rowOff', ns).text),
            'to_col': int(to.find('xdr:col', ns).text),
            'to_row': int(to.find('xdr:row', ns).text),
            'to_col_off': int(to.find('xdr:colOff', ns).text),
            'to_row_off': int(to.find('xdr:rowOff', ns).text),
            'points': [(int(pt.get('x')), int(pt.get('y'))) for pt in pts],
        })
    return anchors


def _assert_no_font_strike(testcase, ws, row, last_col):
    for col in range(1, last_col + 1):
        testcase.assertFalse(bool(ws.cell(row, col).font.strike), f'strike font at r{row}c{col}')


class SizeSheetLeaveBlankTest(unittest.TestCase):
    def test_syntax(self):
        r = subprocess.run(['node', '--check', str(ROOT / 'size-sheets.js')], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = subprocess.run(
            [sys.executable, '-m', 'py_compile', str(ROOT / 'size_sheets.py')],
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_save_keeps_middle_blank_strike_and_trims_trailing(self):
        c = _db()
        h = _handler()
        payload = {
            'title': '空白保持',
            'customer': 'ダミー商事',
            'products': ['上着'],
            'rows': [
                _row(name='山田', strike=True),
                _empty_row(),
                _row(managementNo='002', name='佐藤', note='退社 12月'),
                _empty_row(),
                _empty_row(),
            ],
        }
        code, saved = size_sheets.save_sheet(h, c, payload)
        self.assertEqual(code, 200, saved)
        self.assertEqual(len(saved['rows']), 3)
        self.assertEqual(saved['rows'][0]['name'], '山田')
        self.assertTrue(saved['rows'][0]['strike'])
        self.assertEqual(saved['rows'][1]['name'], '')
        self.assertFalse(size_sheets._is_filled_row(saved['rows'][1]))
        self.assertEqual(saved['rows'][2]['name'], '佐藤')
        self.assertEqual(saved['rows'][2]['note'], '退社 12月')
        self.assertFalse(saved['rows'][2]['strike'])

        code, got = size_sheets.get_sheet(h, c, saved['id'])
        self.assertEqual(code, 200)
        self.assertEqual(len(got['rows']), 3)
        self.assertTrue(got['rows'][0]['strike'])
        self.assertEqual(got['rows'][1]['name'], '')
        self.assertEqual(got['rows'][2]['note'], '退社 12月')
        self.assertFalse(got['rows'][2]['strike'])

    def test_note_leave_does_not_auto_strike(self):
        c = _db()
        h = _handler()
        payload = {
            'title': '備考のみ',
            'customer': 'ダミー商事',
            'products': ['上着'],
            'rows': [
                _row(name='山田', note='退社'),
            ],
        }
        code, saved = size_sheets.save_sheet(h, c, payload)
        self.assertEqual(code, 200, saved)
        self.assertEqual(saved['rows'][0]['note'], '退社')
        self.assertFalse(saved['rows'][0]['strike'])

        raw = _export_xlsx_bytes(payload)
        ws = load_workbook(io.BytesIO(raw)).active
        self.assertEqual(ws['F3'].value, '山田')
        self.assertEqual(ws['J3'].value, '退社')
        _assert_no_font_strike(self, ws, 3, 10)
        self.assertEqual(_strike_line_anchors(raw), [])

    def test_xlsx_manual_strike_and_blank_rows(self):
        raw = _export_xlsx_bytes({
            'title': '出力確認',
            'products': ['上着'],
            'rows': [
                _row(name='山田', note='退社', strike=True),
                _empty_row(),
                _row(managementNo='002', name='佐藤', note='退社 12月', strike=True),
                _row(managementNo='003', name='鈴木', note='在籍'),
                _empty_row(),
            ],
        })
        ws = load_workbook(io.BytesIO(raw)).active
        self.assertEqual(ws['A1'].value, '出力確認（3名）')
        self.assertEqual(ws.max_row, 6)

        self.assertEqual(ws['A3'].value, 1)
        self.assertEqual(ws['F3'].value, '山田')
        _assert_no_font_strike(self, ws, 3, 10)
        self.assertTrue(ws['E3'].font.bold)
        self.assertEqual(ws['I3'].value, 'E01')
        self.assertEqual(ws['J3'].value, '退社')

        self.assertIsNone(ws['A4'].value)
        self.assertFalse(ws['F4'].value)
        _assert_no_font_strike(self, ws, 4, 10)

        self.assertEqual(ws['A5'].value, 2)
        self.assertEqual(ws['F5'].value, '佐藤')
        _assert_no_font_strike(self, ws, 5, 10)
        self.assertEqual(ws['J5'].value, '退社 12月')

        self.assertEqual(ws['A6'].value, 3)
        self.assertEqual(ws['F6'].value, '鈴木')
        _assert_no_font_strike(self, ws, 6, 10)
        self.assertTrue(ws['E6'].font.bold)
        self.assertEqual(ws['J6'].value, '在籍')

        anchors = _strike_line_anchors(raw)
        self.assertEqual(len(anchors), 2)
        self.assertEqual([a['from_row'] for a in anchors], [2, 4])
        for anchor, excel_row in zip(anchors, (3, 5)):
            self.assertEqual(anchor['editAs'], 'twoCell')
            self.assertEqual(anchor['from_col'], 0)
            self.assertEqual(anchor['from_col_off'], 0)
            self.assertEqual(anchor['from_row'], excel_row - 1)
            self.assertEqual(anchor['from_row_off'], 0)
            self.assertEqual(anchor['to_col'], 9)
            self.assertEqual(anchor['to_col_off'], 0)
            self.assertEqual(anchor['to_row'], excel_row)
            self.assertEqual(anchor['to_row_off'], 0)
            self.assertEqual(anchor['points'], [(0, 500), (1000, 500)])

    def test_xlsx_sorted_payload_has_strike_without_blank_rows(self):
        raw = _export_xlsx_bytes({
            'title': '出力確認（サイズ順）',
            'products': ['上着'],
            'rows': [
                _row(managementNo='003', name='鈴木', items=['S'], note='在籍'),
                _row(name='山田', items=['M'], note='退社', strike=True),
            ],
        })
        ws = load_workbook(io.BytesIO(raw)).active
        self.assertEqual(ws['A1'].value, '出力確認（サイズ順）（2名）')
        self.assertEqual(ws.max_row, 4)
        self.assertEqual(ws['A3'].value, 1)
        self.assertEqual(ws['F3'].value, '鈴木')
        _assert_no_font_strike(self, ws, 3, 10)
        self.assertEqual(ws['A4'].value, 2)
        self.assertEqual(ws['F4'].value, '山田')
        _assert_no_font_strike(self, ws, 4, 10)
        self.assertEqual(ws['J4'].value, '退社')

        anchors = _strike_line_anchors(raw)
        self.assertEqual(len(anchors), 1)
        self.assertEqual(anchors[0]['from_row'], 3)
        self.assertEqual(anchors[0]['to_col'], 9)
        self.assertEqual(anchors[0]['editAs'], 'twoCell')
        self.assertEqual(anchors[0]['points'], [(0, 500), (1000, 500)])

    def test_leave_blank_jsdom(self):
        _ensure_jsdom()
        r = subprocess.run(
            ['node', str(ROOT / 'tests' / 'test_size_sheet_leave_blank.js')],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('ok', r.stdout)


if __name__ == '__main__':
    unittest.main()
