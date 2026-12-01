import hashlib
import json
import sqlite3
import unittest

import name_source


class _DummyHandler:
    def __init__(self, headers=None, user=None):
        self.headers = headers or {}
        self.user = user


class TestNameSourceApi(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(':memory:')
        self.c.row_factory = sqlite3.Row
        name_source.schema(self.c)
        self.owner = {'id': 1, 'name': 'owner', 'role': 'owner', 'must_change': 0}
        self.sample_spec = {
            'specVersion': 1,
            'app': {'kind': 10},
            'label': {'widthMm': 50, 'heightMm': 18},
            'colors': ['黒'],
        }
        self.c.execute(
            '''INSERT INTO name_source_rows
               (position, kind, format_id, customer, placement, size, color, font,
                font_size, bold, lines, name_rule, fixed_text, band, note, memo,
                assignee, form_name, dims, updated_at, updated_by, spec, name_id)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (
                1.0, 'row', 1, 'サンプル商事', '左胸', '標準', '黒', 'ゴシック',
                '24', '○', '1', '姓のみ', '', '', '', '',
                '', 'サンプル形式A', '50x18', '2026-12-01T00:00:00', 'owner',
                json.dumps(self.sample_spec, ensure_ascii=False), '10',
            ),
        )
        self.c.execute(
            '''INSERT INTO name_source_rows
               (position, kind, customer, placement, updated_at, updated_by)
               VALUES (?,?,?,?,?,?)''',
            (2.0, 'note', 'サンプル商事', '部署A / 部署B', '2026-12-01T00:00:00', 'owner'),
        )
        code, issued = name_source.create_api_key(_DummyHandler(user=self.owner), self.c, {'pcName': 'TEST-PC-01'})
        self.assertEqual(code, 200)
        self.key_id = issued['id']
        self.raw_key = issued['key']

    def tearDown(self):
        self.c.close()

    def test_401_without_or_wrong_key(self):
        code, body, _ = name_source.api_v1_rows(_DummyHandler(), self.c)
        self.assertEqual(code, 401)
        self.assertIn('error', body)

        code, body, _ = name_source.api_v1_rows(
            _DummyHandler({'Authorization': 'Bearer wrong-key-value'}),
            self.c,
        )
        self.assertEqual(code, 401)
        self.assertIn('error', body)

        # DB には平文キーではなく SHA-256 ハッシュのみ保存されていること
        row = self.c.execute('SELECT key_hash FROM name_source_api_keys WHERE id=?', (self.key_id,)).fetchone()
        self.assertEqual(row['key_hash'], hashlib.sha256(self.raw_key.encode('utf-8')).hexdigest())
        self.assertNotEqual(row['key_hash'], self.raw_key)

    def test_200_format_and_spec_passthrough(self):
        code, body, headers = name_source.api_v1_rows(
            _DummyHandler({'Authorization': f'Bearer {self.raw_key}'}),
            self.c,
        )
        self.assertEqual(code, 200)
        self.assertEqual(body['schemaVersion'], 1)
        self.assertTrue(body['revision'])
        self.assertTrue(body['generatedAt'])
        self.assertEqual(headers.get('ETag'), f'"{body["revision"]}"')

        rows = body['rows']
        self.assertEqual(len(rows), 2)
        expected_keys = {
            'kind', 'customer', 'placement', 'size', 'color', 'font', 'font_size',
            'bold', 'lines', 'name_rule', 'fixed_text', 'band', 'note', 'memo',
            'assignee', 'form_name', 'dims', 'name_id', 'nameId', 'spec',
        }
        self.assertEqual(set(rows[0].keys()), expected_keys)
        self.assertEqual(rows[0]['customer'], 'サンプル商事')
        self.assertEqual(rows[0]['name_id'], 'NM-000001')
        self.assertEqual(rows[0]['nameId'], '10')
        self.assertEqual(rows[0]['spec'], self.sample_spec)
        self.assertEqual(rows[1]['kind'], 'note')
        self.assertEqual(rows[1]['nameId'], '')
        self.assertEqual(rows[1]['spec'], {})

    def test_304_when_if_none_match_matches(self):
        code, body, headers = name_source.api_v1_rows(
            _DummyHandler({'Authorization': f'Bearer {self.raw_key}'}),
            self.c,
        )
        self.assertEqual(code, 200)
        etag = headers['ETag']

        code304, body304, headers304 = name_source.api_v1_rows(
            _DummyHandler({'Authorization': f'Bearer {self.raw_key}', 'If-None-Match': etag}),
            self.c,
        )
        self.assertEqual(code304, 304)
        self.assertEqual(body304, b'')
        self.assertEqual(headers304.get('ETag'), etag)

    def test_401_after_revoke(self):
        code, res = name_source.revoke_api_key(_DummyHandler(user=self.owner), self.c, {'id': self.key_id})
        self.assertEqual(code, 200)
        self.assertTrue(res['ok'])

        code, body, _ = name_source.api_v1_rows(
            _DummyHandler({'Authorization': f'Bearer {self.raw_key}'}),
            self.c,
        )
        self.assertEqual(code, 401)
        self.assertIn('error', body)

    def test_json_import_sets_name_id_and_empty_without_spec(self):
        self.c.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)')
        old_data_dir = name_source.DATA_DIR
        name_source.DATA_DIR = None
        try:
            payload = {
                'schemaVersion': 1,
                'rows': [
                    {
                        'kind': 'row',
                        'customer': 'サンプル商事',
                        'placement': '左胸',
                        'form_name': '形式ゼロ',
                        'spec': {'specVersion': 1, 'app': {'kind': 0}},
                    },
                    {
                        'kind': 'note',
                        'customer': 'サンプル商事',
                        'note': '部署: 製造部',
                        'spec': {},
                    },
                    {
                        'kind': 'row',
                        'customer': 'サンプル商事',
                        'placement': '右胸',
                        'form_name': 'specなし形式',
                    },
                ],
            }
            code, res = name_source.import_json(
                _DummyHandler(user=self.owner),
                self.c,
                {'data': payload, 'filename': 'dummy.json', 'confirm': True},
            )
            self.assertEqual(code, 200)
            self.assertIn('done', res)

            db_rows = self.c.execute(
                'SELECT form_name, kind, name_id, spec FROM name_source_rows ORDER BY position'
            ).fetchall()
            self.assertEqual(db_rows[0]['name_id'], '0')
            self.assertIsNone(db_rows[1]['name_id'])
            self.assertIsNone(db_rows[2]['name_id'])

            # 既存 spec 行の name_id を空にして backfill_name_ids で埋まること（spec 不変）
            orig_spec = db_rows[0]['spec']
            self.c.execute('UPDATE name_source_rows SET name_id=NULL')
            bf = name_source.backfill_name_ids(self.c)
            self.assertEqual(bf['updated'], 1)
            after = self.c.execute(
                'SELECT name_id, spec FROM name_source_rows ORDER BY position'
            ).fetchall()
            self.assertEqual(after[0]['name_id'], '0')
            self.assertEqual(after[0]['spec'], orig_spec)
            self.assertIsNone(after[1]['name_id'])
            self.assertIsNone(after[2]['name_id'])

            # API に nameId が出ること
            code_api, body_api, _ = name_source.api_v1_rows(
                _DummyHandler({'Authorization': f'Bearer {self.raw_key}'}),
                self.c,
            )
            self.assertEqual(code_api, 200)
            self.assertEqual([r['nameId'] for r in body_api['rows']], ['0', '', ''])
        finally:
            name_source.DATA_DIR = old_data_dir


if __name__ == '__main__':
    unittest.main()
