"""部署・氏名2段の追加と形式切替（ダミーデータのみ）。"""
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


def _h(role='owner', path='/api/name-source/add-dept-name-pair'):
    return SimpleNamespace(
        user={'id': 1, 'name': 'テスト', 'role': role, 'active': 1, 'must_change': 0, 'manage': 0},
        path=path,
        headers={},
    )


class DeptNamePairTest(unittest.TestCase):
    def test_add_dept_pair_appends_without_touching_existing(self):
        c = _db()
        c.execute(
            "INSERT INTO name_source_rows(position, kind, customer, form_name, dims, updated_at, updated_by) "
            "VALUES(1,'row','既存顧客','既存形式','50×24','t','u')"
        )
        existing_id = c.execute('SELECT id FROM name_source_rows').fetchone()[0]
        code, row = name_source.add_dept_name_pair_row(_h(), c, {})
        self.assertEqual(code, 200)
        self.assertEqual(row['kind'], 'row')
        self.assertEqual(row['customer'], '')
        self.assertEqual(row['form_name'], '部署・氏名2段（左右50×24）')
        self.assertEqual(row['dims'], '100×24（50×24を左右に2枚）')
        self.assertEqual(row['lines'], '2段（上は部署名と役職、下は氏名）、または1段')
        self.assertEqual(row['spec']['label']['layout'], 'DeptNamePair')
        self.assertEqual(row['spec']['app']['kind'], 4)
        self.assertEqual(row['nameId'], '4')
        kept = c.execute('SELECT * FROM name_source_rows WHERE id=?', (existing_id,)).fetchone()
        self.assertEqual(kept['customer'], '既存顧客')
        self.assertEqual(kept['form_name'], '既存形式')
        self.assertEqual(c.execute('SELECT COUNT(*) FROM name_source_rows').fetchone()[0], 2)
        hist = c.execute("SELECT action, detail FROM name_source_history ORDER BY id DESC LIMIT 1").fetchone()
        self.assertEqual(hist['action'], '行追加')
        self.assertEqual(json.loads(hist['detail']).get('via'), 'dept_name_pair')

    def test_switch_bigname_to_dept_pair_keeps_kind_and_other_spec(self):
        c = _db()
        spec = {
            'label': {'layout': 'BigName', 'size': 'large', 'renderer': 'catalog'},
            'colors': {'white': True},
            'input': {'needsName': True},
            'text': {'showNoteBand': False},
            'app': {'kind': 7, 'pending': 'x', 'hiddenCustomer': False, 'customerIndex': 3},
        }
        c.execute(
            "INSERT INTO name_source_rows(position, kind, customer, form_name, dims, spec, name_id, updated_at, updated_by) "
            "VALUES(1,'row','顧客A','大名前ラベル','200×100',?,?, 't','u')",
            (json.dumps(spec, ensure_ascii=False), '7'),
        )
        rid = c.execute('SELECT id FROM name_source_rows').fetchone()[0]
        code, saved = name_source.set_layout(_h(path='/api/name-source/set-layout'), c, {'id': rid, 'layout': 'DeptNamePair'})
        self.assertEqual(code, 200)
        self.assertEqual(saved['spec']['label']['layout'], 'DeptNamePair')
        self.assertEqual(saved['spec']['label']['size'], 'large')
        self.assertEqual(saved['spec']['app']['kind'], 7)
        self.assertEqual(saved['spec']['app']['customerIndex'], 3)
        self.assertEqual(saved['spec']['colors']['white'], True)
        self.assertEqual(saved['customer'], '顧客A')
        self.assertEqual(saved['form_name'], '部署・氏名2段（左右50×24）')
        self.assertEqual(saved['dims'], '100×24（50×24を左右に2枚）')
        self.assertEqual(saved['nameId'], '7')
        hist = c.execute("SELECT action, detail FROM name_source_history ORDER BY id DESC LIMIT 1").fetchone()
        self.assertEqual(hist['action'], '形式変更')
        detail = json.loads(hist['detail'])
        self.assertEqual(detail['before'], 'BigName')
        self.assertEqual(detail['after'], 'DeptNamePair')

    def test_custom_form_name_and_dims_preserved_on_switch(self):
        c = _db()
        spec = {'label': {'layout': 'BigName'}, 'app': {'kind': 5}}
        c.execute(
            "INSERT INTO name_source_rows(position, kind, customer, form_name, dims, spec, name_id, updated_at, updated_by) "
            "VALUES(1,'row','B','手書き形式','99×88',?,?, 't','u')",
            (json.dumps(spec, ensure_ascii=False), '5'),
        )
        rid = c.execute('SELECT id FROM name_source_rows').fetchone()[0]
        code, saved = name_source.set_layout(_h(path='/api/name-source/set-layout'), c, {'id': rid, 'layout': 'DeptNamePair'})
        self.assertEqual(code, 200)
        self.assertEqual(saved['form_name'], '手書き形式')
        self.assertEqual(saved['dims'], '99×88')
        self.assertEqual(saved['spec']['label']['layout'], 'DeptNamePair')

    def test_other_layout_rejected(self):
        c = _db()
        spec = {'label': {'layout': 'Name'}, 'app': {'kind': 2}}
        c.execute(
            "INSERT INTO name_source_rows(position, kind, customer, form_name, dims, spec, name_id, updated_at, updated_by) "
            "VALUES(1,'row','C','通常','50×24',?,?, 't','u')",
            (json.dumps(spec, ensure_ascii=False), '2'),
        )
        rid = c.execute('SELECT id FROM name_source_rows').fetchone()[0]
        code, body = name_source.set_layout(_h(path='/api/name-source/set-layout'), c, {'id': rid, 'layout': 'DeptNamePair'})
        self.assertEqual(code, 400)
        self.assertIn('変えられません', body['error'])

    def test_non_owner_forbidden(self):
        c = _db()
        code, body = name_source.add_dept_name_pair_row(_h(role='sales'), c, {})
        self.assertEqual(code, 403)
        c.execute(
            "INSERT INTO name_source_rows(position, kind, customer, form_name, dims, updated_at, updated_by) "
            "VALUES(1,'row','D','大名前ラベル','200×100','t','u')"
        )
        rid = c.execute('SELECT id FROM name_source_rows').fetchone()[0]
        code2, body2 = name_source.set_layout(_h(role='floor', path='/api/name-source/set-layout'), c, {'id': rid, 'layout': 'DeptNamePair'})
        self.assertEqual(code2, 403)

    def test_v1_rows_returns_dept_pair_layout(self):
        c = _db()
        code, issued = name_source.create_api_key(_h(), c, {'pcName': 'TEST-PC'})
        self.assertEqual(code, 200)
        _, added = name_source.add_dept_name_pair_row(_h(), c, {})
        handler = SimpleNamespace(
            user=None,
            headers={'Authorization': f"Bearer {issued['key']}"},
            path='/api/name-source/v1/rows',
        )
        status, body, _hdrs = name_source.api_v1_rows(handler, c)
        self.assertEqual(status, 200)
        match = next(r for r in body['rows'] if r.get('form_name') == '部署・氏名2段（左右50×24）')
        self.assertEqual(match['kind'], 'row')
        self.assertEqual(match['spec']['label']['layout'], 'DeptNamePair')
        self.assertEqual(match['spec'], added['spec'])
        self.assertEqual(match['nameId'], added['nameId'])


if __name__ == '__main__':
    unittest.main()
