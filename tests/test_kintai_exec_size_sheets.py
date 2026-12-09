"""幹部会議報告がサイズ表の顧客名と人数だけを読むことを、メモリ上のダミーで確認する。"""
import json
import sqlite3
import unittest

import kintai
import kintai_exec_report as report


def _row(name='', **extra):
    row = {
        'customer': '',
        'department': '',
        'managementNo': '',
        'name': name,
        'employeeCode': '',
        'note': '',
        'items': [],
        'qtys': [],
    }
    row.update(extra)
    return row


class Handler:
    def __init__(self, user, path):
        self.user = user
        self.path = path


class SizeSheetCustomersTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(':memory:')
        self.conn.row_factory = sqlite3.Row
        report.size_sheets.schema(self.conn)
        sheets = [
            ('c1', [_row('n1')], '2026-03-20T09:00:00', '2026-06-01T00:00:00'),
            ('  c1  ', [_row('n2'), _row('n3'), _row()], '2026-03-02T09:00:00', '2026-03-02T09:00:00'),
            ('c2', [_row('n4')], '2026-04-01T09:00:00', '2026-04-01T09:00:00'),
            ('c9', [_row('n5')], '2026-02-01T09:00:00', '2026-03-15T09:00:00'),
            ('', [_row('n6')], '2026-03-10T09:00:00', '2026-03-10T09:00:00'),
            ('', [_row('n7'), _row('n8'), _row('n9'), _row('n10')], '2026-03-10T08:00:00', '2026-03-10T08:00:00'),
            ('c3', [_row('n11')], '', '2026-04-15T09:00:00'),
            ('c4', [_row('n12')], '', '2026-01-01T09:00:00'),
            ('c5', [_row('n13')], '', ''),
            ('c6', [_row('n14')], '2026-05-01T09:00:00', '2026-03-01T09:00:00'),
            ('', [_row('n15', customer='  c7  '), _row('n16', customer='c8')], '2026-03-18T09:00:00', '2026-03-18T09:00:00'),
            ('z', [_row('n17')], '2026-04-20T09:00:00', '2026-04-20T09:00:00'),
            ('a', [_row('n18')], '2026-04-20T09:00:00', '2026-04-20T09:00:00'),
        ]
        for customer, rows, created_at, updated_at in sheets:
            self.conn.execute(
                '''INSERT INTO size_sheets(
                    title, customer, products_json, rows_json, created_at, updated_at, updated_by
                ) VALUES(?, ?, ?, ?, ?, ?, ?)''',
                ('t', customer, '[]', json.dumps(rows), created_at, updated_at, ''),
            )
        self.before = self._snapshot()

    def tearDown(self):
        self.conn.close()

    def _snapshot(self):
        return [
            tuple(row)
            for row in self.conn.execute(
                'SELECT id, title, customer, products_json, rows_json, created_at, updated_at, updated_by '
                'FROM size_sheets ORDER BY id'
            )
        ]

    def test_range_groups_customers_and_keeps_blank_names_separate(self):
        rows = report.size_sheet_customers(self.conn, '2026-03', '2026-04')
        self.assertEqual(rows, [
            {'customer': 'c1', 'people': 3},
            {'customer': '', 'people': 4},
            {'customer': '', 'people': 1},
            {'customer': 'c7', 'people': 2},
            {'customer': 'c2', 'people': 1},
            {'customer': 'c3', 'people': 1},
            {'customer': 'z', 'people': 1},
            {'customer': 'a', 'people': 1},
        ])
        for row in rows:
            self.assertEqual(set(row), {'customer', 'people'})
        dumped = json.dumps(rows)
        for token in ('n1', 'n2', 'n6', 'n15'):
            self.assertNotIn(token, dumped)
        self.assertEqual(self._snapshot(), self.before)

    def test_empty_created_at_uses_updated_at(self):
        rows = report.size_sheet_customers(self.conn, '2026-01', '2026-01')
        self.assertEqual(rows, [{'customer': 'c4', 'people': 1}])
        self.assertEqual(self._snapshot(), self.before)

    def test_bad_range_is_400_and_sheets_stay_unchanged(self):
        owner = {'role': 'owner'}
        cases = [
            '/api/kintai/exec-report/size-sheet-customers?from=2026-13&to=2026-04',
            '/api/kintai/exec-report/size-sheet-customers?from=2026/03&to=2026-04',
            '/api/kintai/exec-report/size-sheet-customers?from=2026-3&to=2026-04',
            '/api/kintai/exec-report/size-sheet-customers?to=2026-04',
            '/api/kintai/exec-report/size-sheet-customers?from=2026-05&to=2026-03',
        ]
        for path in cases:
            with self.subTest(path=path):
                status, body = kintai.handle_get(
                    Handler(owner, path),
                    self.conn,
                    '/api/kintai/exec-report/size-sheet-customers',
                )
                self.assertEqual(status, 400)
                self.assertTrue(body.get('error'))
                self.assertLess(len(body['error']), 80)
                self.assertNotIn('n1', body['error'])
        self.assertEqual(self._snapshot(), self.before)

    def test_without_mark_permission_is_403(self):
        status, body = kintai.handle_get(
            Handler({'role': 'sales'}, '/api/kintai/exec-report/size-sheet-customers?from=2026-03&to=2026-04'),
            self.conn,
            '/api/kintai/exec-report/size-sheet-customers',
        )
        self.assertEqual(status, 403)
        self.assertEqual(body['error'], 'マーク管理の権限がありません。')
        allowed, rows = kintai.handle_get(
            Handler({'role': 'sales', 'mark_kintai': 1}, '/api/kintai/exec-report/size-sheet-customers?from=2026-03&to=2026-03'),
            self.conn,
            '/api/kintai/exec-report/size-sheet-customers',
        )
        self.assertEqual(allowed, 200)
        self.assertTrue(rows)
        self.assertEqual(self._snapshot(), self.before)
