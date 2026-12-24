"""着用者利用契約の再同期（ダミーデータのみ）。"""
from __future__ import annotations

import json
import sqlite3
import tempfile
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
from rental_management import service as r


class SyncWearerContractsServiceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.warehouse = dict(id=4, name='倉庫', role='warehouse', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='ダミー顧客甲')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='')],
            sites=[dict(id='site-a', customer_id=1, name='本店')],
            presets=[],
            common_contracts=[],
        )
        self.sales = self.add_contract('1:dep-sales:k-rent', '営業部', '営業レンタル', 'レンタル')
        self.other = self.add_contract('1:dep-other:k-rent', '総務部', '総務レンタル', 'レンタル')
        self.active_cl = self.add_contract('1:dep-cl:k-active', 'クリーニング部', '使用中CL', 'CL')
        self.returned_cl = self.add_contract('1:dep-cl:k-returned', 'クリーニング部', '返却済CL', 'クリーニングのみ')
        self.wearer_id = self.add_wearer('営業太郎', '営業部', [self.other, self.active_cl, self.returned_cl])
        self.stable_id = self.add_wearer('営業次郎', '営業部', [self.sales, self.active_cl])
        self.add_unit_loan(self.wearer_id, self.active_cl, 'BC-CL-ACTIVE', returned=False)
        self.add_unit_loan(self.wearer_id, self.returned_cl, 'BC-CL-RETURNED', returned=True)
        self.add_unit_loan(self.stable_id, self.active_cl, 'BC-CL-STABLE', returned=False)

    def tearDown(self):
        self.temp.cleanup()

    def add_contract(self, ref, department, name, service_type):
        self.data['common_contracts'].append(dict(
            ref=ref, customer_id=1, node_id=None, department=department,
            contract=dict(id=ref, name=name, kind='個人レンタル', active=True, service_type=service_type, uniforms=[]),
        ))
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,?,?, '2026-01-01','','',1,?,1,?,?,?,?)",
                (name, '個人レンタル', ref, now, now, 'common:' + ref, service_type),
            )
            cid = c.execute('SELECT id FROM contracts WHERE source_ref=?', (ref,)).fetchone()[0]
            c.commit()
        return cid

    def add_wearer(self, name, department, contract_ids):
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            ident = c.execute(
                'INSERT INTO wearers(customer_id,employee_code,name,department,site_id,contract_id,status,created_at,updated_at) '
                'VALUES(1,?,?,?,?,?,?,?,?)',
                (name, name, department, 'site-a', contract_ids[0], '在籍', now, now),
            ).lastrowid
            c.executemany('INSERT INTO wearer_contracts VALUES(?,?)', [(ident, k) for k in contract_ids])
            c.commit()
        return ident

    def add_unit_loan(self, wearer_id, contract_id, barcode, *, returned):
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute(
                'INSERT INTO units(customer_id,asset_code,barcode,customer_product_id,product_id,size,created_at,updated_at) '
                'VALUES(1,?,?,?,?,?,?,?)',
                ('RU-' + barcode, barcode, 10, 1, 'M', now, now),
            )
            unit_id = c.execute('SELECT id FROM units WHERE barcode=?', (barcode,)).fetchone()[0]
            c.execute(
                'INSERT INTO loans(customer_id,unit_id,wearer_id,contract_id,issued_date,returned_date,issued_snapshot,created_at,updated_at) '
                'VALUES(1,?,?,?,?,?,?,?,?)',
                (unit_id, wearer_id, contract_id, '2024-04-01', '2024-06-01' if returned else None, '{}', now, now),
            )
            c.commit()

    def links(self, wearer_id):
        with r.connection(self.path) as c:
            return [row[0] for row in c.execute(
                'SELECT contract_id FROM wearer_contracts WHERE wearer_id=? ORDER BY contract_id',
                (wearer_id,),
            )]

    def wearer_stamp(self, wearer_id):
        with r.connection(self.path) as c:
            row = c.execute('SELECT contract_id,updated_at,version FROM wearers WHERE id=?', (wearer_id,)).fetchone()
            events = c.execute("SELECT COUNT(*) FROM events WHERE entity='wearer' AND entity_id=?", (wearer_id,)).fetchone()[0]
        return dict(row), events

    def test_preview_does_not_write_and_returns_before_after(self):
        before_links = self.links(self.wearer_id)
        before_stamp, before_events = self.wearer_stamp(self.wearer_id)
        result = r.sync_wearer_contracts(self.path, self.data, self.owner, 1, dict(dry_run=True))
        self.assertTrue(result['dry_run'])
        self.assertEqual(result['total_wearers'], 2)
        self.assertEqual(result['changed_count'], 1)
        self.assertEqual(result['unchanged_count'], 1)
        self.assertEqual(result['added_links'], 1)
        self.assertEqual(result['removed_links'], 2)
        self.assertEqual(len(result['changes']), 1)
        change = result['changes'][0]
        self.assertEqual(change['wearer_id'], self.wearer_id)
        self.assertEqual(change['name'], '営業太郎')
        self.assertEqual(change['department'], '営業部')
        self.assertEqual(change['before_contracts'], ['総務レンタル', '使用中CL', '返却済CL'])
        self.assertEqual(change['after_contracts'], ['営業レンタル', '使用中CL'])
        self.assertEqual(self.links(self.wearer_id), before_links)
        after_stamp, after_events = self.wearer_stamp(self.wearer_id)
        self.assertEqual(after_stamp, before_stamp)
        self.assertEqual(after_events, before_events)

    def test_execute_keeps_department_and_active_cl_only(self):
        result = r.sync_wearer_contracts(self.path, self.data, self.owner, 1, dict(dry_run=False))
        self.assertFalse(result['dry_run'])
        self.assertEqual(result['changed_count'], 1)
        expected = sorted([self.sales, self.active_cl])
        self.assertEqual(self.links(self.wearer_id), expected)
        self.assertNotIn(self.other, self.links(self.wearer_id))
        self.assertNotIn(self.returned_cl, self.links(self.wearer_id))
        stamp, events = self.wearer_stamp(self.wearer_id)
        self.assertEqual(stamp['contract_id'], self.sales)
        self.assertGreater(stamp['version'], 1)
        self.assertEqual(events, 1)
        self.assertEqual(self.links(self.stable_id), sorted([self.sales, self.active_cl]))

    def test_write_permission_required(self):
        with self.assertRaises(PermissionError):
            r.sync_wearer_contracts(self.path, self.data, self.warehouse, 1, dict(dry_run=True))
        self.assertEqual(self.links(self.wearer_id), sorted([self.other, self.active_cl, self.returned_cl]))


class SyncWearerContractsHttpTest(unittest.TestCase):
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

        class Handler(server.Handler):
            def session_user(self, c, apply_view_as=True):
                self.real_user = None
                self.view_as = None
                role = self.headers.get('X-Test-Role')
                ids = {'owner': 1, 'sales': 2, 'warehouse': 4, 'floor': 5}
                user = dict(id=ids.get(role, 1), name='検証者', role=role, manage=0, must_change=0) if role else None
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

    def request(self, path, role='owner', body=None):
        headers = {'X-Test-Role': role, 'X-Desk-Request': '1'} if role else {'X-Desk-Request': '1'}
        data = None
        if body is not None:
            headers['Content-Type'] = 'application/json'
            data = json.dumps(body).encode()
        req = Request(self.url + path, data=data, headers=headers)
        try:
            with urlopen(req, timeout=5) as response:
                return response.status, response.read()
        except HTTPError as e:
            return e.code, e.read()

    def test_preview_and_execute_http_and_forbidden_without_write(self):
        path = '/api/rental/customers/1/sync-wearer-contracts'
        code, body = self.request(path, 'warehouse', dict(dry_run=True))
        self.assertEqual(code, 403)
        self.assertIn('権限', json.loads(body)['error'])
        code, body = self.request(path, 'owner', dict(dry_run=True))
        self.assertEqual(code, 200, body)
        preview = json.loads(body)
        self.assertTrue(preview['dry_run'])
        self.assertIn('total_wearers', preview)
        self.assertIn('changed_count', preview)
        self.assertIn('changes', preview)
        code, body = self.request(path, 'sales', dict(dry_run=False))
        self.assertEqual(code, 200, body)
        executed = json.loads(body)
        self.assertFalse(executed['dry_run'])
        html = self.request('/rental/wearers?customer_id=1', 'owner')[1].decode()
        self.assertIn('利用契約を再同期', html)
        self.assertIn('/rental/app.js?v=20261225_issue_new_contract_products', html)
        self.assertIn('/org-diagram-height.js?v=20261212_idcode_pick_target', html)


if __name__ == '__main__':
    unittest.main()
