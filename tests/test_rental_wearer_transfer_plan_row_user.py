"""異動一覧: session_user が sqlite3.Row でも予定の取得・保存ができること。"""
from __future__ import annotations

import json
import sqlite3
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from http.server import ThreadingHTTPServer

import rental_management
import server
import test_web_request_settings as fixtures
from rental_management import legacy_import as legacy
from rental_management import service as r
from rental_management import wearer_move as move


def _users_row(conn, user_id):
    """本番の session_user と同じく、users 相当テーブルから fetchone した Row。"""
    conn.row_factory = sqlite3.Row
    row = conn.execute('SELECT * FROM users WHERE id=?', (user_id,)).fetchone()
    if row is None:
        raise AssertionError('users 行がありません: %s' % user_id)
    return row


class WearerTransferPlanRowUserTest(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.SettingsTest()
        self.fixture.setUp()
        self.fixture.save()
        self.root = Path(self.fixture.tmp.name)
        self.desk = self.root / 'desk.sqlite3'
        target = sqlite3.connect(self.desk)
        self.fixture.c.backup(target)
        target.close()
        self.rental = self.root / 'rental.sqlite3'
        rental_management.initialize(self.rental)
        desk = sqlite3.connect(self.desk)
        desk.row_factory = sqlite3.Row
        try:
            cols = {row[1] for row in desk.execute('PRAGMA table_info(users)')}
            if 'must_change' not in cols:
                desk.execute('ALTER TABLE users ADD COLUMN must_change INTEGER NOT NULL DEFAULT 0')
            desk.execute(
                "INSERT OR IGNORE INTO users(id,name,active,role,manage,must_change) "
                "VALUES(9,'倉庫',1,'warehouse',0,0),(10,'現場',1,'floor',0,0)"
            )
            desk.commit()
            owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
            data = rental_management.catalog(desk, self.fixture.path, owner)
            writable = dict(data, sharedContracts=False)
            rental_management.save(self.rental, writable, owner, dict(
                entity='contract', customer_id=1, name='通常契約', kind='個人レンタル',
                start_date='2026-01-01', end_date='', active=True,
                lines=[dict(customer_product_id=10, quantity=3)],
            ))
            contract = rental_management.get(
                self.rental, data, dict(entity='contracts', customer_id=1),
            )['rows'][0]['id']
            self.wearer = rental_management.save(self.rental, data, owner, dict(
                entity='wearer', customer_id=1, employee_code='E1', name='ダミー太郎',
                status='在籍', contract_ids=[contract],
            ))['id']
            self.data = data
        finally:
            desk.close()

        users = sqlite3.connect(self.desk)
        users.row_factory = sqlite3.Row
        self.owner_row = _users_row(users, 1)
        self.sales_row = _users_row(users, 2)
        self.warehouse_row = _users_row(users, 9)
        self.floor_row = _users_row(users, 10)
        users.close()
        self.assertIsInstance(self.owner_row, sqlite3.Row)
        self.assertFalse(hasattr(self.owner_row, 'get'))

        class Handler(server.Handler):
            def session_user(self, c, apply_view_as=True):
                self.real_user = None
                self.view_as = None
                role = self.headers.get('X-Test-Role')
                if not role:
                    return None
                row = c.execute(
                    'SELECT * FROM users WHERE role=? ORDER BY id LIMIT 1', (role,),
                ).fetchone()
                self.real_user = row
                return row

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.host = '127.0.0.1:' + str(self.http.server_address[1])
        self.url = 'http://' + self.host
        self.patches = [
            patch.object(server, 'DB', self.desk),
            patch.object(server, 'STOCK_DB', self.fixture.path),
            patch.object(server, 'RENTAL_DB', self.rental),
            patch.object(server, 'ALLOWED_HOSTS', {self.host}),
            patch.object(server, 'ALLOWED_ORIGINS', {self.url}),
        ]
        for item in self.patches:
            item.start()
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        for item in reversed(self.patches):
            item.stop()
        self.fixture.tearDown()

    def request(self, path, role=None, body=None):
        headers = {}
        if role:
            headers['X-Test-Role'] = role
        headers['X-Desk-Request'] = '1'
        if body is not None:
            headers['Content-Type'] = 'application/json'
            headers['Origin'] = self.url
        req = Request(
            self.url + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers=headers,
        )
        try:
            with urlopen(req, timeout=5) as response:
                return response.status, response.read()
        except HTTPError as err:
            return err.code, err.read()

    def test_user_id_reads_dict_and_sqlite_row(self):
        self.assertEqual(move._user_id(dict(id=1)), 1)
        self.assertEqual(move._user_id(self.owner_row), 1)
        self.assertEqual(move._user_id(self.sales_row), 2)
        with self.assertRaises(PermissionError):
            move._user_id(dict(id=None))
        with self.assertRaises(PermissionError):
            move._user_id(dict(id='abc'))
        with self.assertRaises(PermissionError):
            move._user_id({})
        with self.assertRaises(PermissionError):
            move._user_id(None)

    def test_plan_get_and_save_accept_sqlite_row_user(self):
        empty = move.wearer_transfer_plan_get(self.rental, self.data, self.owner_row)
        self.assertTrue(empty['ok'])
        self.assertIsNone(empty['plan'])
        saved = move.wearer_transfer_plan_save(self.rental, self.data, self.owner_row, dict(
            customer_id=1,
            rows=[dict(wearer_id=self.wearer, wearer_name='ダミー太郎', to_site_name='札幌店',
                       to_department='営業部')],
        ))
        self.assertEqual(saved['plan']['customer_id'], 1)
        self.assertEqual(saved['plan']['rows'][0]['wearer_name'], 'ダミー太郎')
        loaded = move.wearer_transfer_plan_get(self.rental, self.data, self.owner_row)
        self.assertEqual(loaded['plan']['rows'][0]['wearer_id'], self.wearer)
        state = move.wearer_transfer_process_state(
            self.rental, self.data, self.owner_row, dict(customer_id='1'),
        )
        self.assertTrue(state['ok'])
        self.assertEqual(state['plan']['rows'][0]['wearer_name'], 'ダミー太郎')
        with self.assertRaises(PermissionError):
            move.wearer_transfer_plan_save(self.rental, self.data, self.warehouse_row, dict(
                customer_id=1,
                rows=[dict(wearer_id=self.wearer, wearer_name='ダミー太郎')],
            ))

    def test_http_row_user_can_open_transfer_gets_and_save_plan(self):
        code, body = self.request('/api/rental/wearer_transfer_plan', 'owner')
        self.assertEqual(code, 200, body)
        payload = json.loads(body)
        self.assertTrue(payload['ok'])
        self.assertIsNone(payload['plan'])

        code, body = self.request('/api/rental/wearer_transfer_process?customer_id=1', 'owner')
        self.assertEqual(code, 200, body)
        process = json.loads(body)
        self.assertTrue(process['ok'])
        self.assertEqual(process['customer_id'], 1)

        code, body = self.request('/api/rental/wearer_transfer_plan', 'owner', dict(
            customer_id=1,
            rows=[dict(wearer_id=self.wearer, wearer_name='ダミー太郎', to_site_name='札幌店',
                       to_department='営業部')],
        ))
        self.assertEqual(code, 200, body)
        saved = json.loads(body)
        self.assertEqual(saved['plan']['customer_id'], 1)
        self.assertEqual(saved['plan']['rows'][0]['wearer_name'], 'ダミー太郎')

        code, body = self.request('/api/rental/wearer_transfer_plan', 'sales')
        self.assertEqual(code, 200, body)
        code, body = self.request('/api/rental/wearer_transfer_process?customer_id=1', 'sales')
        self.assertEqual(code, 200, body)

    def test_http_roles_without_permission_stay_forbidden(self):
        for path in (
            '/api/rental/wearer_transfer_plan',
            '/api/rental/wearer_transfer_process?customer_id=1',
        ):
            code, body = self.request(path, 'floor')
            self.assertEqual(code, 403, path)
            self.assertIn('権限', json.loads(body)['error'])
        code, body = self.request('/api/rental/wearer_transfer_plan', 'warehouse', dict(
            customer_id=1,
            rows=[dict(wearer_id=self.wearer, wearer_name='ダミー太郎')],
        ))
        self.assertEqual(code, 403, body)
        self.assertEqual(json.loads(body)['error'], '登録・貸与を行う権限がありません。')
        code, body = self.request('/api/rental/wearer_transfer_process', 'warehouse', dict(
            customer_id=1, items=[],
        ))
        self.assertEqual(code, 403, body)

    def test_staff_allow_includes_sqlite_row_user_id(self):
        org = dict(staff_scopes=[])
        self.assertEqual(legacy._staff_allow(org, self.owner_row), {1})
        self.assertEqual(legacy._staff_allow(org, dict(id=2)), {2})
        self.assertEqual(legacy._staff_allow(org, dict(id=True)), set())


if __name__ == '__main__':
    unittest.main()
