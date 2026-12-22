"""サイズ表の変更ログ（ダミーデータ・ダミー利用者のみ）。"""
from __future__ import annotations

import sqlite3
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import size_sheets

FORBIDDEN = '主管理者・現場２・現場３だけが利用できます。'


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


def _user(role, uid=1, name=None, login=None):
    return {
        'id': uid,
        'login': login if login is not None else f'{role}@example.test',
        'name': name or f'{role}ダミー',
        'role': role,
        'must_change': 0,
        'active': 1,
        'manage': 0,
        'overview': 0,
    }


def _handler(role, uid=1, name=None, login=None):
    return SimpleNamespace(user=_user(role, uid, name=name, login=login), path='/api/size-sheets')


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
    }
    base.update(kwargs)
    return base


def _payload(**kwargs):
    data = {
        'title': '〇〇様 初回',
        'customer': 'ダミー商事',
        'products': ['上着'],
        'rows': [_row()],
    }
    data.update(kwargs)
    return data


def _logs(c, handler=None, sheet_id=None):
    h = handler or _handler('owner', 1, name='山田', login='yamada@example.test')
    code, body = size_sheets.list_logs(h, c, sheet_id)
    return code, body


def _places(log):
    return [item['place'] for item in log['changes']]


def _find(log, place):
    for item in log['changes']:
        if item['place'] == place:
            return item
    return None


class SizeSheetLogsTest(unittest.TestCase):
    def test_create_records_actor_name_and_login(self):
        c = _db()
        h = _handler('floor3', 33, name='山田', login='yamada@example.test')
        code, saved = size_sheets.save_sheet(h, c, _payload())
        self.assertEqual(code, 200, saved)
        code, body = _logs(c, h, saved['id'])
        self.assertEqual(code, 200)
        self.assertEqual(len(body['logs']), 1)
        log = body['logs'][0]
        self.assertEqual(log['action'], 'create')
        self.assertEqual(log['actionLabel'], '新規作成')
        self.assertEqual(log['actorName'], '山田')
        self.assertEqual(log['actorLogin'], 'yamada@example.test')
        self.assertEqual(log['sheetTitle'], '〇〇様 初回')
        self.assertGreater(log['changeCount'], 0)
        title = _find(log, 'シート名')
        self.assertEqual(title['before'], '')
        self.assertEqual(title['after'], '〇〇様 初回')
        name = _find(log, '1行目（管理番号 001 山田）の 氏名')
        self.assertEqual(name['before'], '')
        self.assertEqual(name['after'], '山田')

    def test_name_only_user_records_name_without_login(self):
        c = _db()
        h = _handler('floor2', 22, name='現場花子', login='*name:dummy-token')
        code, saved = size_sheets.save_sheet(h, c, _payload(title='氏名のみ'))
        self.assertEqual(code, 200, saved)
        log = _logs(c, h, saved['id'])[1]['logs'][0]
        self.assertEqual(log['actorName'], '現場花子')
        self.assertEqual(log['actorLogin'], '')

    def test_update_records_only_changed_fields(self):
        c = _db()
        h = _handler('owner', 1, name='山田', login='yamada@example.test')
        code, saved = size_sheets.save_sheet(h, c, _payload())
        self.assertEqual(code, 200, saved)

        updated = _payload(
            id=saved['id'],
            title='〇〇様 更新',
            products=['上着', 'ズボン'],
            rows=[
                _row(name='山田太郎', items=['L', 'M'], qtys=['2', '1']),
                _row(managementNo='002', name='佐藤', items=['S', ''], qtys=['1', '']),
            ],
        )
        code, body = size_sheets.save_sheet(h, c, updated)
        self.assertEqual(code, 200, body)
        logs = _logs(c, h, saved['id'])[1]['logs']
        self.assertEqual(logs[0]['action'], 'update')
        log = logs[0]
        self.assertEqual(_find(log, 'シート名'), {'place': 'シート名', 'before': '〇〇様 初回', 'after': '〇〇様 更新'})
        self.assertEqual(
            _find(log, '1行目（管理番号 001 山田太郎）の 氏名'),
            {'place': '1行目（管理番号 001 山田太郎）の 氏名', 'before': '山田', 'after': '山田太郎'},
        )
        self.assertEqual(_find(log, '1行目の 上着 サイズ')['before'], 'M')
        self.assertEqual(_find(log, '1行目の 上着 サイズ')['after'], 'L')
        self.assertEqual(_find(log, '1行目の 上着 数量')['before'], '1')
        self.assertEqual(_find(log, '1行目の 上着 数量')['after'], '2')
        self.assertEqual(_find(log, '商品列 2 を追加')['after'], 'ズボン')
        self.assertIsNotNone(_find(log, '2行目を追加'))
        self.assertIsNone(_find(log, '1行目（管理番号 001 山田太郎）の 部署'))
        self.assertIsNone(_find(log, '顧客名'))

        renamed = _payload(
            id=saved['id'],
            title='〇〇様 更新',
            products=['ジャケット'],
            rows=[_row(name='山田太郎', items=['L'], qtys=['2'])],
        )
        code, body = size_sheets.save_sheet(h, c, renamed)
        self.assertEqual(code, 200, body)
        log = _logs(c, h, saved['id'])[1]['logs'][0]
        self.assertEqual(_find(log, '商品列 1 の列名')['before'], '上着')
        self.assertEqual(_find(log, '商品列 1 の列名')['after'], 'ジャケット')
        self.assertEqual(_find(log, '商品列 2 を削除')['before'], 'ズボン')
        self.assertIsNotNone(_find(log, '2行目を削除'))

    def test_unchanged_save_does_not_write_log(self):
        c = _db()
        h = _handler('owner', 1, name='山田', login='yamada@example.test')
        code, saved = size_sheets.save_sheet(h, c, _payload())
        self.assertEqual(code, 200, saved)
        again = _payload(id=saved['id'])
        code, body = size_sheets.save_sheet(h, c, again)
        self.assertEqual(code, 200, body)
        logs = _logs(c, h, saved['id'])[1]['logs']
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]['action'], 'create')

    def test_delete_keeps_log_after_sheet_removed(self):
        c = _db()
        h = _handler('floor2', 22, name='現場花子', login='floor2@example.test')
        code, saved = size_sheets.save_sheet(h, c, _payload())
        self.assertEqual(code, 200, saved)
        code, deleted = size_sheets.delete_sheet(h, c, {'id': saved['id']})
        self.assertEqual(code, 200)
        self.assertEqual(deleted, {'ok': True})
        self.assertIsNone(c.execute('SELECT id FROM size_sheets WHERE id=?', (saved['id'],)).fetchone())
        logs = _logs(c, h, saved['id'])[1]['logs']
        self.assertEqual(logs[0]['action'], 'delete')
        self.assertEqual(logs[0]['actionLabel'], '削除')
        self.assertEqual(logs[0]['sheetTitle'], '〇〇様 初回')
        self.assertEqual(_find(logs[0], 'シート名')['before'], '〇〇様 初回')
        self.assertEqual(_find(logs[0], '行数')['before'], '1')
        all_logs = _logs(c, h)[1]['logs']
        self.assertTrue(any(item['action'] == 'delete' and item['sheetId'] == saved['id'] for item in all_logs))

    def test_failed_save_does_not_write_log(self):
        c = _db()
        h = _handler('owner', 1, name='山田', login='yamada@example.test')
        code, body = size_sheets.save_sheet(h, c, _payload(title=''))
        self.assertEqual(code, 400)
        self.assertEqual(_logs(c, h)[1]['logs'], [])

        code, saved = size_sheets.save_sheet(h, c, _payload())
        self.assertEqual(code, 200, saved)
        before = len(_logs(c, h)[1]['logs'])

        c.commit()
        c.execute('BEGIN IMMEDIATE')
        with patch.object(size_sheets, '_append_log', side_effect=RuntimeError('log failed')):
            with self.assertRaises(RuntimeError):
                size_sheets.save_sheet(h, c, _payload(id=saved['id'], title='失敗する更新'))
        c.rollback()
        after_row = c.execute('SELECT title FROM size_sheets WHERE id=?', (saved['id'],)).fetchone()
        self.assertEqual(after_row['title'], '〇〇様 初回')
        self.assertEqual(len(_logs(c, h)[1]['logs']), before)

        code, missing = size_sheets.save_sheet(h, c, _payload(id=9999, title='ない'))
        self.assertEqual(code, 404)
        self.assertEqual(len(_logs(c, h)[1]['logs']), before)

    def test_log_retention_keeps_latest_global_limit(self):
        c = _db()
        h = _handler('owner', 1, name='山田', login='yamada@example.test')
        with patch.object(size_sheets, 'MAX_LOGS', 3):
            ids = []
            for i in range(4):
                code, saved = size_sheets.save_sheet(h, c, _payload(title=f'シート{i}'))
                self.assertEqual(code, 200, saved)
                ids.append(saved['id'])
            logs = _logs(c, h)[1]['logs']
            self.assertEqual(len(logs), 3)
            titles = [item['sheetTitle'] for item in logs]
            self.assertEqual(titles, ['シート3', 'シート2', 'シート1'])

    def test_permissions_match_size_sheets(self):
        c = _db()
        owner = _handler('owner', 1, name='山田', login='yamada@example.test')
        code, saved = size_sheets.save_sheet(owner, c, _payload())
        self.assertEqual(code, 200, saved)
        for role, uid in (('owner', 1), ('floor2', 22), ('floor3', 33)):
            code, body = size_sheets.list_logs(_handler(role, uid), c, saved['id'])
            self.assertEqual(code, 200, role)
            self.assertTrue(body['logs'])
        for role, uid in (('sales', 11), ('floor', 12), ('warehouse', 13)):
            code, body = size_sheets.list_logs(_handler(role, uid), c, saved['id'])
            self.assertEqual(code, 403, role)
            self.assertEqual(body['error'], FORBIDDEN)
            code, body = size_sheets.list_logs(_handler(role, uid), c)
            self.assertEqual(code, 403, role)

    def test_logs_jsdom(self):
        _ensure_jsdom()
        r = subprocess.run(
            ['node', str(ROOT / 'tests' / 'test_size_sheet_logs.js')],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('ok', r.stdout)

    def test_syntax(self):
        r = subprocess.run(['node', '--check', str(ROOT / 'size-sheets.js')], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = subprocess.run([sys.executable, '-m', 'py_compile', str(ROOT / 'size_sheets.py'), str(ROOT / 'server.py')], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == '__main__':
    unittest.main()
