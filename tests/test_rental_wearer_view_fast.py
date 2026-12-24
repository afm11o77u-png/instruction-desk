"""着用者1人分の取得を軽量化する（ダミーデータのみ）。"""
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


class WearerViewFastHTTPTest(unittest.TestCase):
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
                barcode_color='青', name_color='黒',
                lines=[dict(customer_product_id=10, quantity=3)],
            ))
            self.contract = rental_management.get(self.rental, data, dict(entity='contracts', customer_id=1))['rows'][0]['id']
            self.wearer = rental_management.save(self.rental, data, owner, dict(
                entity='wearer', customer_id=1, employee_code='E1', staff_code='S001',
                name='ダミー太郎', kana='ダミータロウ', status='在籍', contract_ids=[self.contract],
                barcode_color='青', name_color='黒', name_label='ダミー太郎',
                joined_date='2024-04-01', service_start_date='2024-04-15',
                size_notes='白衣M', notes='特記メモ', department='営業部',
            ))['id']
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
            rental = sqlite3.connect(self.rental)
            rental.execute("UPDATE wearers SET joined_date='2024-04-01' WHERE id=?", (self.wearer,))
            rental.commit()
            rental.close()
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

    def wearer_path(self, wearer_id=None, customer_id=1):
        wearer_id = self.wearer if wearer_id is None else wearer_id
        return '/api/rental/records?entity=wearers&customer_id=%s&id=%s' % (customer_id, wearer_id)

    def test_wearer_by_id_skips_catalog_synchronize_and_list_extras(self):
        with patch.object(rental_management, 'catalog', wraps=rental_management.catalog) as catalog, \
                patch.object(common_contracts, 'synchronize', wraps=common_contracts.synchronize) as sync, \
                patch.object(server.common_contracts, 'synchronize', wraps=common_contracts.synchronize) as server_sync, \
                patch.object(r, 'wearer_site_counts', wraps=r.wearer_site_counts) as site_counts, \
                patch.object(r, 'wearer_department_candidates', wraps=r.wearer_department_candidates) as departments:
            code, body = self.request(self.wearer_path())
            self.assertEqual(code, 200)
            payload = json.loads(body)
            self.assertEqual(payload['total'], 1)
            self.assertEqual(payload['rows'][0]['name'], 'ダミー太郎')
            self.assertEqual(payload['rows'][0]['effective_barcode_color'], '青')
            self.assertEqual(payload['rows'][0]['effective_name_color'], '黒')
            self.assertNotIn('site_counts', payload)
            self.assertNotIn('departments', payload)
            catalog.assert_not_called()
            sync.assert_not_called()
            server_sync.assert_not_called()
            site_counts.assert_not_called()
            departments.assert_not_called()

    def test_wearer_list_still_uses_catalog_and_synchronize(self):
        with patch.object(rental_management, 'catalog', wraps=rental_management.catalog) as catalog, \
                patch.object(server.common_contracts, 'synchronize', wraps=common_contracts.synchronize) as sync:
            code, body = self.request('/api/rental/records?entity=wearers&customer_id=1')
            self.assertEqual(code, 200)
            payload = json.loads(body)
            self.assertIn('site_counts', payload)
            self.assertIn('departments', payload)
            self.assertTrue(catalog.called)
            self.assertTrue(sync.called)

    def test_response_row_matches_full_catalog_path(self):
        expected = r.get(self.rental, self.full_data, dict(
            entity='wearers', customer_id=1, id=self.wearer,
        ))
        code, body = self.request(self.wearer_path())
        self.assertEqual(code, 200)
        payload = json.loads(body)
        self.assertEqual(payload['rows'], expected['rows'])
        self.assertEqual(payload['total'], expected['total'])
        self.assertEqual(payload['page'], expected['page'])
        self.assertEqual(payload['pageSize'], expected['pageSize'])
        row = payload['rows'][0]
        self.assertEqual(row['name'], 'ダミー太郎')
        self.assertEqual(row['kana'], 'ダミータロウ')
        self.assertEqual(row['size_notes'], '白衣M')
        self.assertEqual(row['joined_date'], '2024-04-01')
        self.assertEqual(row['service_start_date'], '2024-04-15')
        self.assertEqual(row['contracts'][0]['name'], '通常契約')

    def test_auth_and_customer_scope(self):
        path = self.wearer_path()
        self.assertEqual(self.request(path, None)[0], 401)
        self.assertEqual(self.request(path, 'floor')[0], 403)
        code, body = self.request(path, 'warehouse')
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)['rows'][0]['name'], 'ダミー太郎')
        code, body = self.request(path, 'sales')
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)['total'], 1)
        self.assertEqual(self.request(path, 'other')[0], 403)
        hidden = self.wearer_path(wearer_id=self.other_wearer, customer_id=1)
        code, body = self.request(hidden, 'owner')
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)['rows'], [])
        self.assertEqual(json.loads(body)['total'], 0)
        other = self.wearer_path(wearer_id=self.other_wearer, customer_id=2)
        code, body = self.request(other, 'owner')
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)['rows'][0]['name'], 'ダミー花子')
        self.assertEqual(self.request(other, 'sales')[0], 200)


if __name__ == '__main__':
    unittest.main()
