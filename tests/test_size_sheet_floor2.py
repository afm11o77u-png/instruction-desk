"""サイズ表作成を現場２でも使えること（ダミー利用者のみ）。"""
from __future__ import annotations

import sqlite3
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import size_sheets

FORBIDDEN = '主管理者・現場２・現場３だけが利用できます。'
OLD_FORBIDDEN = '主管理者・現場３だけが利用できます。'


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


def _user(role, uid=1, name=None):
    return {
        'id': uid,
        'login': f'{role}@example.test',
        'name': name or f'{role}ダミー',
        'role': role,
        'must_change': 0,
        'active': 1,
        'manage': 0,
        'overview': 0,
    }


def _handler(role, uid=1):
    return SimpleNamespace(user=_user(role, uid), path='/api/size-sheets')


def _payload(title='現場２サイズ表', name='テスト太郎'):
    return {
        'title': title,
        'customer': 'ダミー商事',
        'products': ['商品1'],
        'rows': [{
            'customer': 'ダミー商事',
            'department': '',
            'managementNo': '',
            'name': name,
            'items': ['M'],
            'qtys': ['1'],
            'employeeCode': '',
            'note': '',
        }],
    }


class SizeSheetFloor2AccessTest(unittest.TestCase):
    def test_floor2_can_list_get_save_delete_and_export(self):
        c = _db()
        h = _handler('floor2', 22)

        code, listed = size_sheets.list_sheets(h, c)
        self.assertEqual(code, 200)
        self.assertEqual(listed['sheets'], [])
        self.assertNotIn('error', listed)
        self.assertNotEqual(listed.get('error'), FORBIDDEN)
        self.assertNotEqual(listed.get('error'), OLD_FORBIDDEN)

        code, created = size_sheets.save_sheet(h, c, _payload())
        self.assertEqual(code, 200, created)
        self.assertTrue(created['id'])
        self.assertEqual(created['title'], '現場２サイズ表')
        self.assertEqual(created['updatedBy'], 'floor2ダミー')
        self.assertNotIn('error', created)

        code, listed = size_sheets.list_sheets(h, c)
        self.assertEqual(code, 200)
        self.assertEqual(len(listed['sheets']), 1)
        self.assertEqual(listed['sheets'][0]['id'], created['id'])

        code, got = size_sheets.get_sheet(h, c, created['id'])
        self.assertEqual(code, 200)
        self.assertEqual(got['title'], '現場２サイズ表')
        self.assertEqual(got['rows'][0]['name'], 'テスト太郎')

        updated_body = _payload(title='現場２サイズ表・更新', name='テスト次郎')
        updated_body['id'] = created['id']
        code, updated = size_sheets.save_sheet(h, c, updated_body)
        self.assertEqual(code, 200, updated)
        self.assertEqual(updated['id'], created['id'])
        self.assertEqual(updated['title'], '現場２サイズ表・更新')
        self.assertEqual(updated['rows'][0]['name'], 'テスト次郎')

        exported = size_sheets.export_xlsx(h, c, updated_body)
        self.assertEqual(exported[0], 200)
        self.assertIsInstance(exported[1], (bytes, bytearray))
        self.assertGreater(len(exported[1]), 20)
        self.assertTrue(exported[1].startswith(b'PK'))

        code, deleted = size_sheets.delete_sheet(h, c, {'id': created['id']})
        self.assertEqual(code, 200)
        self.assertEqual(deleted, {'ok': True})
        code, listed = size_sheets.list_sheets(h, c)
        self.assertEqual(code, 200)
        self.assertEqual(listed['sheets'], [])

    def test_owner_and_floor3_still_allowed(self):
        c = _db()
        for role, uid in (('owner', 1), ('floor3', 3)):
            h = _handler(role, uid)
            code, created = size_sheets.save_sheet(h, c, _payload(title=f'{role}サイズ表'))
            self.assertEqual(code, 200, created)
            code, listed = size_sheets.list_sheets(h, c)
            self.assertEqual(code, 200)
            self.assertTrue(any(item['id'] == created['id'] for item in listed['sheets']))
            code, got = size_sheets.get_sheet(h, c, created['id'])
            self.assertEqual(code, 200)
            exported = size_sheets.export_xlsx(h, c, _payload(title=f'{role}サイズ表'))
            self.assertEqual(exported[0], 200)
            self.assertTrue(exported[1].startswith(b'PK'))
            code, deleted = size_sheets.delete_sheet(h, c, {'id': created['id']})
            self.assertEqual(code, 200)

    def test_sales_floor_warehouse_still_forbidden(self):
        c = _db()
        owner = _handler('owner', 1)
        code, created = size_sheets.save_sheet(owner, c, _payload(title='残すサイズ表'))
        self.assertEqual(code, 200)

        for role, uid in (('sales', 11), ('floor', 12), ('warehouse', 13)):
            h = _handler(role, uid)
            for result in (
                size_sheets.list_sheets(h, c),
                size_sheets.get_sheet(h, c, created['id']),
                size_sheets.save_sheet(h, c, _payload(title=f'{role}不可')),
                size_sheets.delete_sheet(h, c, {'id': created['id']}),
                size_sheets.export_xlsx(h, c, _payload()),
            ):
                self.assertEqual(result[0], 403, role)
                self.assertEqual(result[1]['error'], FORBIDDEN)
                self.assertNotEqual(result[1]['error'], OLD_FORBIDDEN)

        code, listed = size_sheets.list_sheets(owner, c)
        self.assertEqual(code, 200)
        self.assertEqual(len(listed['sheets']), 1)

    def test_floor2_ui_jsdom(self):
        _ensure_jsdom()
        r = subprocess.run(
            ['node', str(ROOT / 'tests' / 'test_size_sheet_floor2.js')],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('ok', r.stdout)


if __name__ == '__main__':
    unittest.main()
