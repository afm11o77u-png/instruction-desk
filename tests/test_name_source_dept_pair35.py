"""部署・氏名2段（左右50×35）の追加と形式切替（ダミーデータのみ）。"""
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


def _h(role='owner', path='/api/name-source/add-dept-name-pair35'):
    return SimpleNamespace(
        user={'id': 1, 'name': 'テスト', 'role': role, 'active': 1, 'must_change': 0, 'manage': 0},
        path=path,
        headers={},
    )


class DeptNamePair35Test(unittest.TestCase):
    def test_add_dept_pair35_row(self):
        c = _db()
        code, row = name_source.add_dept_name_pair35_row(_h(), c, {})
        self.assertEqual(code, 200)
        self.assertEqual(row['form_name'], '部署・氏名2段（左右50×35）')
        self.assertEqual(row['dims'], '100×35（50×35を左右に2枚）')
        self.assertEqual(row['font'], '')
        self.assertEqual(row['spec']['label']['layout'], 'DeptNamePair35')
        self.assertEqual(row['nameId'], '4')

    def test_switch_to_dept_pair35_sets_dims_and_clears_font(self):
        c = _db()
        spec = {
            'label': {'layout': 'BigName', 'size': 'large', 'renderer': 'catalog'},
            'app': {'kind': 6, 'pending': '', 'hiddenCustomer': False},
        }
        c.execute(
            "INSERT INTO name_source_rows(position, kind, customer, form_name, dims, font, spec, name_id, updated_at, updated_by) "
            "VALUES(1,'row','顧客A','大名前ラベル','200×100','明朝',?,?, 't','u')",
            (json.dumps(spec, ensure_ascii=False), '6'),
        )
        rid = c.execute('SELECT id FROM name_source_rows').fetchone()[0]
        code, saved = name_source.set_layout(_h(path='/api/name-source/set-layout'), c, {'id': rid, 'layout': 'DeptNamePair35'})
        self.assertEqual(code, 200)
        self.assertEqual(saved['spec']['label']['layout'], 'DeptNamePair35')
        self.assertEqual(saved['form_name'], '部署・氏名2段（左右50×35）')
        self.assertEqual(saved['dims'], '100×35（50×35を左右に2枚）')
        self.assertEqual(saved['font'], '')
        self.assertEqual(saved['spec']['app']['kind'], 6)
        self.assertEqual(saved['customer'], '顧客A')


if __name__ == '__main__':
    unittest.main()
