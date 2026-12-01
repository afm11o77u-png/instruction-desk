import csv
import sqlite3
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

import kintai
import kintai_tot_staff_extract as extract
import kintai_touch_on_time as tot


class TouchOnTimeTest(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(':memory:')
        tot.schema(self.c)
        self.c.executemany(
            'INSERT INTO kintai_tot_staff(name, employee_code, end_time, break_minutes, sort_order) '
            'VALUES(?,?,?,?,?)',
            [
                ('テスト太郎', '00001800', '17:40', 70, 1),
                ('テスト花子', '99000001', '15:00', 0, 2),
            ],
        )

    def tearDown(self):
        self.c.close()

    def payload(self):
        return {'year': 2026, 'month': 11, 'people': [
            {'key': 'regular:1', 'displayName': 'テスト 太郎'},
            {'key': 'part:2', 'displayName': 'テスト 花子'},
            {'key': 'regular:3', 'displayName': '対象外 次郎'},
        ], 'cells': {'regular:1': {
            '1': {'kind': 'off'}, '2': {'kind': 'off'},
            '3': {'kind': 'unknown'}, '4': {'kind': 'time', 'text': '15:00まで'},
        }}}

    def test_rules_and_leading_zero_from_db(self):
        _, blob, mime, _ = tot.export_view(self.payload(), self.c)
        parsed = list(csv.reader(StringIO(blob.decode('cp932'))))
        self.assertEqual(parsed[0], tot.HEADER)
        rows = parsed[1:]
        taro = {r[1]: r for r in rows if r[0] == '00001800'}
        self.assertEqual(taro['20261101'][3:], ['', '', '', '2'])
        self.assertNotIn('20261102', taro)
        self.assertNotIn('20261103', taro)
        self.assertEqual(taro['20261104'][3:], ['09:00', '70', '15:00', '1'])
        self.assertEqual(taro['20261105'][3:], ['09:00', '70', '17:40', '1'])
        self.assertTrue(any(r[0] == '99000001' and r[4] == '0' for r in rows))
        self.assertEqual({r[0] for r in rows}, {'00001800', '99000001'})
        self.assertIn('Shift_JIS', mime)

    def test_empty_table_does_not_fail(self):
        empty_conn = sqlite3.connect(':memory:')
        tot.schema(empty_conn)
        try:
            code, summary = tot.preview(self.payload(), empty_conn)
            self.assertEqual(code, 200)
            self.assertEqual(summary['members'], [])
            self.assertEqual(summary['records'], 0)
            self.assertEqual(summary['excluded'], ['テスト 太郎', 'テスト 花子', '対象外 次郎'])

            code2, blob, _, _ = tot.export_view(self.payload(), empty_conn)
            self.assertEqual(code2, 200)
            parsed = list(csv.reader(StringIO(blob.decode('cp932'))))
            self.assertEqual(parsed, [tot.HEADER])
        finally:
            empty_conn.close()

    def test_preview_exclusions_duplicate_and_invalid_time(self):
        p = self.payload()
        summary = tot.preview(p, self.c)[1]
        self.assertEqual(summary['excluded'], ['対象外 次郎'])
        self.assertEqual(summary['members'][0]['unknown'], 1)
        p['people'].append({'key': 'regular:4', 'displayName': 'テスト太郎'})
        with self.assertRaisesRegex(ValueError, '重複'):
            tot.build(p, self.c)
        p = self.payload()
        p['cells']['regular:1']['4']['text'] = '未定'
        with self.assertRaises(ValueError):
            tot.build(p, self.c)

    def test_migrate_does_not_overwrite_and_handles_missing_commit(self):
        entries = [
            ('テスト太郎', '00001800', '17:40', 70, 1),
            ('テスト花子', '99000001', '15:00', 0, 2),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'instructions.sqlite3'
            conn = sqlite3.connect(db)
            try:
                with conn:
                    tot.schema(conn)
                    conn.execute(
                        'INSERT INTO kintai_tot_staff(name, employee_code, end_time, break_minutes, sort_order) '
                        'VALUES(?,?,?,?,?)',
                        ('テスト太郎', '00009999', '16:30', 60, 1),
                    )
            finally:
                conn.close()

            check = extract.migrate(write=False, db=db, entries=entries)
            self.assertEqual(check['source'], 2)
            self.assertEqual(check['present'], 1)
            self.assertEqual(check['added'], 0)
            self.assertEqual(check['missing'], 1)
            self.assertEqual(check['backup'], '')

            res = extract.migrate(write=True, db=db, entries=entries)
            self.assertEqual(res['added'], 1)
            self.assertEqual(res['missing'], 0)
            self.assertTrue(res['backup'])
            self.assertTrue((Path(tmp) / 'backups' / res['backup']).is_file())

            conn = sqlite3.connect(db)
            try:
                rows = dict((r[0], r[1:]) for r in conn.execute(
                    'SELECT name, employee_code, end_time, break_minutes FROM kintai_tot_staff'
                ))
            finally:
                conn.close()
            # 既存行は上書きされないこと
            self.assertEqual(rows['テスト太郎'], ('00009999', '16:30', 60))
            self.assertEqual(rows['テスト花子'], ('99000001', '15:00', 0))

            # 履歴にないコミットなら何もせず 0 件で終わる
            no_commit = extract.migrate(write=True, db=db, source='0000000000000000000000000000000000000000')
            self.assertEqual(no_commit['source'], 0)
            self.assertEqual(no_commit['added'], 0)

    def test_api_permissions_and_no_writes(self):
        owner = SimpleNamespace(user={'role': 'owner'})
        self.assertEqual(kintai.handle_post(owner, self.c, '/api/kintai/shift/touch-on-time/preview', self.payload())[0], 200)
        self.assertEqual(kintai.handle_post(owner, self.c, '/api/kintai/shift/touch-on-time/csv', self.payload())[0], 200)
        user = SimpleNamespace(user={'role': 'user', 'manage': 0, 'overview': 0, 'mark_kintai': 0})
        self.assertEqual(kintai.handle_post(user, self.c, '/api/kintai/shift/touch-on-time/csv', self.payload())[0], 403)


if __name__ == '__main__':
    unittest.main()
