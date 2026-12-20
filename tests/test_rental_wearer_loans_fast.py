"""着用者1人の貸与一覧取得を軽量化する（ダミーデータのみ）。"""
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

import common_contracts
import rental_management
import server
import test_web_request_settings as fixtures
from rental_management import service as r


class WearerLoansFastHTTPTest(unittest.TestCase):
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
        owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        desk = sqlite3.connect(self.desk)
        desk.row_factory = sqlite3.Row
        try:
            data = rental_management.catalog(desk, self.fixture.path, owner)
            common_contracts.synchronize(self.rental, data)
            writable = dict(data, sharedContracts=False)
            rental_management.save(self.rental, writable, owner, dict(
                entity='contract', customer_id=1, name='通常契約', kind='個人レンタル',
                start_date='2026-01-01', end_date='', active=True,
                lines=[dict(customer_product_id=10, quantity=3)],
            ))
            self.contract = rental_management.get(self.rental, data, dict(entity='contracts', customer_id=1))['rows'][0]['id']
            self.wearer = rental_management.save(self.rental, data, owner, dict(
                entity='wearer', customer_id=1, employee_code='E1', staff_code='S001',
                name='ダミー太郎', status='在籍', contract_ids=[self.contract],
            ))['id']
            unit = rental_management.save(self.rental, data, owner, dict(
                entity='unit', customer_id=1, barcode='BC-FAST', customer_product_id=10,
                size='M', status='待機',
            ))['id']
            rental_management.save(self.rental, data, owner, dict(
                entity='loan', action='issue', unit_id=unit, wearer_id=self.wearer,
                contract_id=self.contract, issued_date='2026-11-01',
            ))
            rental_management.save(self.rental, writable, owner, dict(
                entity='contract', customer_id=2, name='乙契約', kind='個人レンタル',
                start_date='2026-01-01', end_date='', active=True,
                lines=[dict(customer_product_id=20, quantity=1)],
            ))
            other_contract = rental_management.get(self.rental, data, dict(entity='contracts', customer_id=2))['rows'][0]['id']
            self.other_wearer = rental_management.save(self.rental, data, owner, dict(
                entity='wearer', customer_id=2, employee_code='E2', name='ダミー花子',
                status='在籍', contract_ids=[other_contract],
            ))['id']
            self.full_data = data
        finally:
            desk.close()

        class Handler(server.Handler):
            def session_user(self, c, apply_view_as=True):
                self.real_user = None
                self.view_as = None
                role = self.headers.get('X-Test-Role')
                ids = {'owner': 1, 'sales': 2, 'other': 3, 'warehouse': 4, 'floor': 5}
                mapped = 'sales' if role == 'other' else role
                user = dict(id=ids.get(role, 1), name='検証者', role=mapped, manage=0, must_change=0) if role else None
                self.real_user = user
                return user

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
        for p in self.patches:
            p.start()
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        for p in reversed(self.patches):
            p.stop()
        self.fixture.tearDown()

    def request(self, path, role='owner'):
        headers = {'X-Test-Role': role} if role else {}
        req = Request(self.url + path, headers=headers)
        try:
            with urlopen(req, timeout=5) as response:
                return response.status, response.read()
        except HTTPError as e:
            return e.code, e.read()

    def loans_path(self, wearer_id=None, customer_id=1):
        wearer_id = self.wearer if wearer_id is None else wearer_id
        return '/api/rental/records?entity=loans&customer_id=%s&wearer_id=%s&page=1' % (customer_id, wearer_id)

    def test_wearer_loans_skip_catalog_and_synchronize(self):
        with patch.object(rental_management, 'catalog', wraps=rental_management.catalog) as catalog, \
                patch.object(common_contracts, 'synchronize', wraps=common_contracts.synchronize) as sync, \
                patch.object(server.common_contracts, 'synchronize', wraps=common_contracts.synchronize) as server_sync:
            code, body = self.request(self.loans_path())
            self.assertEqual(code, 200)
            payload = json.loads(body)
            self.assertEqual(payload['total'], 1)
            self.assertEqual(payload['rows'][0]['barcode'], 'BC-FAST')
            self.assertEqual(payload['pageSize'], 500)
            catalog.assert_not_called()
            sync.assert_not_called()
            server_sync.assert_not_called()

    def test_other_records_still_use_catalog_and_synchronize(self):
        with patch.object(rental_management, 'catalog', wraps=rental_management.catalog) as catalog, \
                patch.object(server.common_contracts, 'synchronize', wraps=common_contracts.synchronize) as sync:
            code, _ = self.request('/api/rental/records?entity=wearers&customer_id=1')
            self.assertEqual(code, 200)
            self.assertTrue(catalog.called)
            self.assertTrue(sync.called)
            catalog.reset_mock()
            sync.reset_mock()
            code, _ = self.request('/api/rental/records?entity=loans&customer_id=1')
            self.assertEqual(code, 200)
            self.assertTrue(catalog.called)
            self.assertTrue(sync.called)

    def test_response_matches_full_catalog_path(self):
        expected = r.get(self.rental, self.full_data, dict(
            entity='loans', customer_id=1, wearer_id=self.wearer, page=1,
        ))
        code, body = self.request(self.loans_path())
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body), expected)
        self.assertIn('contract_display_name', expected['rows'][0])
        self.assertIn('barcode', expected['rows'][0])
        self.assertIn('rows', expected)
        self.assertIn('total', expected)
        self.assertIn('page', expected)
        self.assertIn('pageSize', expected)

    def test_auth_and_customer_scope(self):
        path = self.loans_path()
        self.assertEqual(self.request(path, None)[0], 401)
        self.assertEqual(self.request(path, 'floor')[0], 403)
        code, body = self.request(path, 'warehouse')
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)['rows'][0]['barcode'], 'BC-FAST')
        code, body = self.request(path, 'sales')
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)['total'], 1)
        denied = self.loans_path(customer_id=1)
        self.assertEqual(self.request(denied, 'other')[0], 403)
        other = self.loans_path(wearer_id=self.other_wearer, customer_id=2)
        code, body = self.request(other, 'owner')
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)['total'], 0)
        self.assertEqual(self.request(self.loans_path(customer_id=2), 'sales')[0], 200)


if __name__ == '__main__':
    unittest.main()
