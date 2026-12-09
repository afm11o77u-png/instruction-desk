"""ネーム情報ソースの補足行追加（ダミーデータのみ）。"""
from __future__ import annotations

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


def _h(role='owner', path='/api/name-source/add'):
    return SimpleNamespace(
        user={'id': 1, 'name': 'テスト', 'role': role, 'active': 1, 'must_change': 0, 'manage': 0},
        path=path,
        headers={},
    )


class NameSourceNoteAddTest(unittest.TestCase):
    def test_add_note_inserts_below_and_copies_customer(self):
        c = _db()
        c.execute(
            "INSERT INTO name_source_rows(position, kind, customer, form_name, dims, updated_at, updated_by) "
            "VALUES(1,'row','顧客A','形式A','50×24','t','u')"
        )
        c.execute(
            "INSERT INTO name_source_rows(position, kind, customer, form_name, dims, updated_at, updated_by) "
            "VALUES(3,'row','顧客B','形式B','50×24','t','u')"
        )
        first_id = c.execute("SELECT id FROM name_source_rows WHERE customer='顧客A'").fetchone()[0]
        second = c.execute("SELECT * FROM name_source_rows WHERE customer='顧客B'").fetchone()
        code, note = name_source.add_row(_h(), c, {'afterId': first_id, 'kind': 'note'})
        self.assertEqual(code, 200)
        self.assertEqual(note['kind'], 'note')
        self.assertEqual(note['customer'], '顧客A')
        rows = c.execute('SELECT id, kind, customer, position FROM name_source_rows ORDER BY position, id').fetchall()
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]['id'], first_id)
        self.assertEqual(rows[1]['id'], note['id'])
        self.assertEqual(rows[1]['kind'], 'note')
        self.assertEqual(rows[2]['customer'], '顧客B')
        kept = c.execute('SELECT * FROM name_source_rows WHERE id=?', (second['id'],)).fetchone()
        self.assertEqual(kept['customer'], '顧客B')
        self.assertEqual(kept['form_name'], '形式B')
        self.assertEqual(kept['position'], second['position'])

    def test_save_note_appears_in_v1_rows(self):
        c = _db()
        c.execute(
            "INSERT INTO name_source_rows(position, kind, customer, updated_at, updated_by) "
            "VALUES(1,'note','顧客A','t','u')"
        )
        rid = c.execute('SELECT id FROM name_source_rows').fetchone()[0]
        text = '部署: ダミー部署A、ダミー部署B'
        code, saved = name_source.save_cell(_h(path='/api/name-source/save'), c, {'id': rid, 'field': 'note', 'value': text})
        self.assertEqual(code, 200)
        self.assertEqual(saved['note'], text)
        db_note = c.execute('SELECT note, placement FROM name_source_rows WHERE id=?', (rid,)).fetchone()
        self.assertEqual(db_note['note'], text)
        self.assertEqual(db_note['placement'], '')
        issued_code, issued = name_source.create_api_key(_h(), c, {'pcName': 'TEST-PC'})
        self.assertEqual(issued_code, 200)
        handler = SimpleNamespace(
            user=None,
            headers={'Authorization': f"Bearer {issued['key']}"},
            path='/api/name-source/v1/rows',
        )
        status, body, _hdrs = name_source.api_v1_rows(handler, c)
        self.assertEqual(status, 200)
        match = next(r for r in body['rows'] if r.get('kind') == 'note' and r.get('note') == text)
        self.assertEqual(match['customer'], '顧客A')
        self.assertEqual(match['note'], text)

    def test_non_owner_forbidden(self):
        c = _db()
        c.execute(
            "INSERT INTO name_source_rows(position, kind, customer, updated_at, updated_by) "
            "VALUES(1,'row','顧客A','t','u')"
        )
        rid = c.execute('SELECT id FROM name_source_rows').fetchone()[0]
        code, body = name_source.add_row(_h(role='sales'), c, {'afterId': rid, 'kind': 'note'})
        self.assertEqual(code, 403)
        code2, body2 = name_source.save_cell(
            _h(role='floor', path='/api/name-source/save'),
            c,
            {'id': rid, 'field': 'note', 'value': '部署: X'},
        )
        self.assertEqual(code2, 403)


if __name__ == '__main__':
    unittest.main()
