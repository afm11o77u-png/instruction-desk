"""幹部会議報告：サイズ表登録顧客の読み取り（ダミーデータのみ）。"""
from __future__ import annotations

import json
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import kintai
import kintai_exec_report as report
import size_sheets


def _db():
    c = sqlite3.connect(':memory:')
    c.row_factory = sqlite3.Row
    size_sheets.schema(c)
    report.ensure_schema(c)
    return c


def _insert(c, *, title, customer, rows, created_at='', updated_at=''):
    cur = c.execute(
        'INSERT INTO size_sheets(title, customer, products_json, rows_json, created_at, updated_at, updated_by) '
        'VALUES(?,?,?,?,?,?,?)',
        (
            title,
            customer,
            json.dumps(['商品1'], ensure_ascii=False),
            json.dumps(rows, ensure_ascii=False),
            created_at,
            updated_at,
            'tester',
        ),
    )
    return cur.lastrowid


def _filled(name='太郎', customer=''):
    return {
        'customer': customer,
        'department': '',
        'managementNo': '',
        'name': name,
        'items': ['M'],
        'qtys': ['1'],
        'employeeCode': '',
        'note': '',
    }


class ExecSizeSheetCustomersTest(unittest.TestCase):
    def test_filters_merges_and_sums_people(self):
        c = _db()
        _insert(c, title='A-1', customer='会社A', rows=[_filled('一'), _filled('二')], created_at='2026-11-05T10:00:00')
        _insert(c, title='A-2', customer='会社A', rows=[_filled('三')], created_at='2026-11-20T09:00:00')
        _insert(c, title='B', customer='会社B', rows=[_filled('四')], created_at='2026-10-01T00:00:00')
        _insert(c, title='C', customer='会社C', rows=[_filled('五')], created_at='2026-12-01T00:00:00')
        code, body = report.size_sheet_customers(c, '2026-11', '2026-11')
        self.assertEqual(code, 200)
        self.assertEqual(body['customers'], [
            {'customer': '会社A', 'people': 3},
        ])

    def test_empty_customer_sheets_are_not_merged(self):
        c = _db()
        _insert(
            c, title='空1', customer='', rows=[_filled('一', customer=''), _filled('二', customer='')],
            created_at='2026-11-02T00:00:00',
        )
        _insert(
            c, title='空2', customer='', rows=[_filled('三', customer='')],
            created_at='2026-11-03T00:00:00',
        )
        _insert(c, title='有名', customer='会社D', rows=[_filled('四')], created_at='2026-11-01T00:00:00')
        code, body = report.size_sheet_customers(c, '2026-11', '2026-11')
        self.assertEqual(code, 200)
        self.assertEqual(body['customers'], [
            {'customer': '会社D', 'people': 1},
            {'customer': '', 'people': 2},
            {'customer': '', 'people': 1},
        ])

    def test_fallback_to_updated_at_when_created_at_empty(self):
        c = _db()
        _insert(c, title='更新のみ', customer='会社E', rows=[_filled('一')], created_at='', updated_at='2026-09-15T12:00:00')
        _insert(c, title='古い', customer='会社F', rows=[_filled('二')], created_at='', updated_at='2026-08-01T00:00:00')
        code, body = report.size_sheet_customers(c, '2026-09', '2026-09')
        self.assertEqual(code, 200)
        self.assertEqual(body['customers'], [{'customer': '会社E', 'people': 1}])

    def test_invalid_range_returns_400(self):
        c = _db()
        code, body = report.size_sheet_customers(c, '2026/11', '2026-11')
        self.assertEqual(code, 400)
        self.assertTrue(body.get('error'))
        code2, body2 = report.size_sheet_customers(c, '2026-12', '2026-11')
        self.assertEqual(code2, 400)
        self.assertTrue(body2.get('error'))

    def test_forbidden_without_kintai_permission(self):
        c = _db()
        h = SimpleNamespace(user={'id': 2, 'role': 'sales', 'manage': 0, 'overview': 0, 'mark_kintai': 0, 'must_change': 0, 'name': '営業'})
        h.path = '/api/kintai/exec-report/size-sheet-customers?from=2026-11&to=2026-11'
        h.headers = {}
        # handle_get は query を path から取るため、_query_map を差し替える
        with patch.object(kintai, '_query_map', return_value={'from': '2026-11', 'to': '2026-11'}):
            status, body = kintai.handle_get(h, c, '/api/kintai/exec-report/size-sheet-customers')
        self.assertEqual(status, 403)
        self.assertIn('権限', body['error'])

    def test_import_api_does_not_mutate_size_sheets(self):
        c = _db()
        sid = _insert(
            c, title='固定', customer='会社G',
            rows=[_filled('一'), _filled('二')],
            created_at='2026-11-10T08:00:00',
        )
        before = c.execute('SELECT customer, rows_json, created_at, updated_at FROM size_sheets WHERE id=?', (sid,)).fetchone()
        code, body = report.size_sheet_customers(c, '2026-11', '2026-11')
        self.assertEqual(code, 200)
        self.assertEqual(body['customers'][0]['people'], 2)
        after = c.execute('SELECT customer, rows_json, created_at, updated_at FROM size_sheets WHERE id=?', (sid,)).fetchone()
        self.assertEqual(dict(after), dict(before))


if __name__ == '__main__':
    unittest.main()
