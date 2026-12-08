"""大名前ラベル行の追加（ダミーデータのみ）。"""
from __future__ import annotations

import json
import sqlite3
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import names
import name_source


def _db():
    c = sqlite3.connect(':memory:')
    c.row_factory = sqlite3.Row
    c.execute('CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)')
    c.execute('CREATE TABLE orders (id INTEGER PRIMARY KEY, payload TEXT NOT NULL DEFAULT "{}")')
    c.execute('CREATE TABLE users (id INTEGER PRIMARY KEY, login TEXT, name TEXT, role TEXT, active INTEGER DEFAULT 1, must_change INTEGER DEFAULT 0)')
    names.schema(c)
    name_source.schema(c)
    return c


def _h(role='owner'):
    return SimpleNamespace(
        user={'id': 1, 'name': 'テスト', 'role': role, 'active': 1, 'must_change': 0},
        path='/api/name-source/add-bigname',
        headers={},
    )


class BigNameAddTest(unittest.TestCase):
    def test_add_bigname_appends_without_touching_existing(self):
        c = _db()
        c.execute(
            "INSERT INTO name_source_rows(position, kind, customer, form_name, dims, updated_at, updated_by) "
            "VALUES(1,'row','既存顧客','既存形式','50×24','t','u')"
        )
        existing_id = c.execute('SELECT id FROM name_source_rows').fetchone()[0]
        code, row = name_source.add_bigname_row(_h(), c, {})
        self.assertEqual(code, 200)
        self.assertEqual(row['kind'], 'row')
        self.assertEqual(row['customer'], '')
        self.assertEqual(row['form_name'], '大名前ラベル')
        self.assertEqual(row['dims'], '200×100')
        self.assertEqual(row['spec']['label']['layout'], 'BigName')
        self.assertEqual(row['spec']['app']['kind'], 4)
        self.assertEqual(row['nameId'], '4')
        kept = c.execute('SELECT * FROM name_source_rows WHERE id=?', (existing_id,)).fetchone()
        self.assertEqual(kept['customer'], '既存顧客')
        self.assertEqual(kept['form_name'], '既存形式')
        self.assertEqual(c.execute('SELECT COUNT(*) FROM name_source_rows').fetchone()[0], 2)

    def test_kind_is_max_plus_one_and_at_least_four(self):
        c = _db()
        # kind=2 しか無い → 次は 4
        c.execute(
            "INSERT INTO name_source_rows(position, kind, customer, spec, name_id, updated_at, updated_by) "
            "VALUES(1,'row','A',?,?, 't','u')",
            (json.dumps({'app': {'kind': 2}}, ensure_ascii=False), '2'),
        )
        code, row = name_source.add_bigname_row(_h(), c, {})
        self.assertEqual(code, 200)
        self.assertEqual(row['spec']['app']['kind'], 4)
        self.assertEqual(row['nameId'], '4')
        # 次は 5
        code2, row2 = name_source.add_bigname_row(_h(), c, {})
        self.assertEqual(code2, 200)
        self.assertEqual(row2['spec']['app']['kind'], 5)
        self.assertEqual(row2['nameId'], '5')
        db_nid = c.execute('SELECT name_id FROM name_source_rows WHERE id=?', (row2['id'],)).fetchone()[0]
        self.assertEqual(db_nid, '5')

    def test_v1_rows_returns_bigname_spec(self):
        c = _db()
        code, issued = name_source.create_api_key(_h(), c, {'pcName': 'TEST-PC'})
        self.assertEqual(code, 200)
        _, added = name_source.add_bigname_row(_h(), c, {})
        handler = SimpleNamespace(
            user=None,
            headers={'Authorization': f"Bearer {issued['key']}"},
            path='/api/name-source/v1/rows',
        )
        status, body, _hdrs = name_source.api_v1_rows(handler, c)
        self.assertEqual(status, 200)
        match = next(r for r in body['rows'] if r.get('form_name') == '大名前ラベル')
        self.assertEqual(match['kind'], 'row')
        self.assertEqual(match['spec'], added['spec'])
        self.assertEqual(match['nameId'], added['nameId'])

    def test_save_spec_updates_name_id(self):
        c = _db()
        c.execute(
            "INSERT INTO name_source_rows(position, kind, customer, updated_at, updated_by) "
            "VALUES(1,'row','A','t','u')"
        )
        rid = c.execute('SELECT id FROM name_source_rows').fetchone()[0]
        spec = {'app': {'kind': 9}, 'label': {'layout': 'BigName'}}
        code, saved = name_source.save_cell(_h(), c, {'id': rid, 'field': 'spec', 'value': spec})
        self.assertEqual(code, 200)
        self.assertEqual(saved['nameId'], '9')
        self.assertEqual(c.execute('SELECT name_id FROM name_source_rows WHERE id=?', (rid,)).fetchone()[0], '9')


if __name__ == '__main__':
    unittest.main()
