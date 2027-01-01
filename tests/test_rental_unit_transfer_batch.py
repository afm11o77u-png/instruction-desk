"""バーコードのまとめて異動（ダミーデータのみ）。"""
from __future__ import annotations

import json
import sqlite3
import tempfile
import threading
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from http.server import ThreadingHTTPServer

import rental_management
import server
import test_web_request_settings as fixtures
from rental_management import service as r


class UnitTransferBatchServiceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.warehouse = dict(id=2, name='倉庫', role='warehouse', manage=0, must_change=0)
        self.data = dict(
            customers=[
                dict(id=1, name='ダミー顧客甲'),
                dict(id=2, name='ダミー顧客乙'),
            ],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M', 'L'])],
            handles=[
                dict(id=10, customer_id=1, product_id=1, embroidery=''),
                dict(id=20, customer_id=2, product_id=1, embroidery=''),
            ],
            sites=[
                dict(id='site-a', customer_id=1, name='本店'),
                dict(id='site-b', customer_id=1, name='札幌店'),
                dict(id='site-d', customer_id=2, name='函館店'),
            ],
            presets=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body, user=None):
        return r.save(self.path, self.data, user or self.owner, body)

    def get(self, entity, customer_id=1, **params):
        query = dict(entity=entity, customer_id=customer_id, **params)
        return r.get(self.path, self.data, query)

    def unit_row(self, unit_id, customer_id=1):
        return self.get('units', customer_id=customer_id, id=unit_id)['rows'][0]

    def loan_row(self, loan_id, customer_id=1):
        return self.get('loans', customer_id=customer_id, id=loan_id)['rows'][0]

    def seed_wearer(self, customer_id=1, name='異動太郎', code='T1', site_id='site-a', handle_id=10):
        contract = self.save(dict(
            entity='contract', customer_id=customer_id, name='夏契約', kind='個人レンタル',
            service_type='レンタル', start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=handle_id, quantity=5)],
        ))['id']
        wearer = self.save(dict(
            entity='wearer', customer_id=customer_id, employee_code=code, name=name,
            status='在籍', contract_ids=[contract], site_id=site_id,
        ))['id']
        return contract, wearer

    def issue(self, wearer, contract, barcode, customer_id=1, handle_id=10, issued='2026-11-01'):
        unit = self.save(dict(
            entity='unit', customer_id=customer_id, barcode=barcode, customer_product_id=handle_id,
            size='M', status='待機',
        ))['id']
        loan = self.save(dict(
            entity='loan', action='issue', unit_id=unit, wearer_id=wearer,
            contract_id=contract, issued_date=issued,
        ))['id']
        return unit, loan

    def batch(self, barcodes, transfer_date, to_site_id, to_wearer_id, customer_id=1):
        return r.unit_transfer_batch(self.path, self.data, self.owner, dict(
            customer_id=customer_id, barcodes=barcodes, transfer_date=transfer_date,
            to_site_id=to_site_id, to_wearer_id=to_wearer_id,
        ))

    def test_lookup_still_rejects_unused_other_customer_and_missing(self):
        contract_a, wearer_a = self.seed_wearer()
        self.issue(wearer_a, contract_a, 'BC-IN')
        self.save(dict(
            entity='unit', customer_id=1, barcode='BC-IDLE', customer_product_id=10,
            size='M', status='待機',
        ))
        _c2, other = self.seed_wearer(customer_id=2, name='乙着用', code='T8', site_id='site-d', handle_id=20)
        self.issue(other, _c2, 'BC-OTHER', customer_id=2, handle_id=20)
        with self.assertRaises(ValueError) as missing:
            r.unit_transfer_lookup(self.path, self.data, dict(customer_id=1, barcode='BC-NONE'))
        self.assertIn('見つからない番号です', str(missing.exception))
        with self.assertRaises(ValueError) as idle:
            r.unit_transfer_lookup(self.path, self.data, dict(customer_id=1, barcode='BC-IDLE'))
        self.assertIn('使用中でない番号です', str(idle.exception))
        with self.assertRaises(ValueError) as other_err:
            r.unit_transfer_lookup(self.path, self.data, dict(customer_id=1, barcode='BC-OTHER'))
        self.assertIn('この顧客のバーコードではありません', str(other_err.exception))

    def test_today_batch_applies_all_and_marks_relabel(self):
        contract_a, wearer_a = self.seed_wearer()
        _contract_b, wearer_b = self.seed_wearer(name='異動花子', code='T2', site_id='site-b')
        unit1, loan1 = self.issue(wearer_a, contract_a, 'BC-IN')
        unit2, loan2 = self.issue(wearer_a, contract_a, 'BC-IN2')
        today = date.today().isoformat()
        result = self.batch(['BC-IN', 'BC-IN2'], today, 'site-b', wearer_b)
        self.assertEqual(result['status'], 'applied')
        self.assertEqual(result['count'], 2)
        self.assertEqual(self.loan_row(loan1)['wearer_id'], wearer_b)
        self.assertEqual(self.loan_row(loan2)['wearer_id'], wearer_b)
        self.assertEqual(self.unit_row(unit1)['barcode'], 'BC-IN')
        self.assertEqual(self.unit_row(unit2)['barcode'], 'BC-IN2')
        self.assertEqual(int(self.unit_row(unit1)['relabel_needed'] or 0), 1)
        self.assertEqual(int(self.unit_row(unit2)['relabel_needed'] or 0), 1)
        listed = r.wearer_transfer_list(self.path, self.data, dict(kind='applied'))
        self.assertEqual(listed['total'], 2)
        self.assertEqual({row['barcode'] for row in listed['rows']}, {'BC-IN', 'BC-IN2'})
        self.assertTrue(all(row['kind'] == 'unit' for row in listed['rows']))

    def test_future_batch_only_saves_schedules(self):
        contract_a, wearer_a = self.seed_wearer()
        _contract_b, wearer_b = self.seed_wearer(name='異動花子', code='T2', site_id='site-b')
        unit1, loan1 = self.issue(wearer_a, contract_a, 'BC-F1')
        unit2, loan2 = self.issue(wearer_a, contract_a, 'BC-F2')
        future = (date.today() + timedelta(days=9)).isoformat()
        result = self.batch(['BC-F1', 'BC-F2'], future, 'site-b', wearer_b)
        self.assertEqual(result['status'], 'scheduled')
        self.assertEqual(self.loan_row(loan1)['wearer_id'], wearer_a)
        self.assertEqual(self.loan_row(loan2)['wearer_id'], wearer_a)
        self.assertEqual(int(self.unit_row(unit1)['relabel_needed'] or 0), 0)
        self.assertEqual(int(self.unit_row(unit2)['relabel_needed'] or 0), 0)
        self.assertEqual(self.unit_row(unit1)['barcode'], 'BC-F1')
        scheduled = r.wearer_transfer_list(self.path, self.data, dict(kind='scheduled'))
        self.assertEqual(scheduled['total'], 2)
        self.assertEqual({row['barcode'] for row in scheduled['rows']}, {'BC-F1', 'BC-F2'})
        self.assertEqual(r.wearer_transfer_list(self.path, self.data, dict(kind='applied'))['total'], 0)

    def test_one_blocked_barcode_saves_none(self):
        contract_a, wearer_a = self.seed_wearer()
        _contract_b, wearer_b = self.seed_wearer(name='異動花子', code='T2', site_id='site-b')
        unit1, loan1 = self.issue(wearer_a, contract_a, 'BC-OK')
        unit2, loan2 = self.issue(wearer_a, contract_a, 'BC-SCH')
        future = (date.today() + timedelta(days=5)).isoformat()
        r.unit_transfer(self.path, self.data, self.owner, dict(
            action='transfer', customer_id=1, barcode='BC-SCH',
            transfer_date=future, to_site_id='site-b', to_wearer_id=wearer_b,
        ))
        today = date.today().isoformat()
        with self.assertRaises(r.UnitTransferBatchError) as raised:
            self.batch(['BC-OK', 'BC-SCH'], today, 'site-b', wearer_b)
        message = str(raised.exception)
        self.assertIn('1枚も保存していません', message)
        self.assertIn('BC-SCH', message)
        self.assertIn('すでに異動予定があります', message)
        self.assertEqual(self.loan_row(loan1)['wearer_id'], wearer_a)
        self.assertEqual(self.loan_row(loan2)['wearer_id'], wearer_a)
        self.assertEqual(int(self.unit_row(unit1)['relabel_needed'] or 0), 0)
        self.assertEqual(r.wearer_transfer_list(self.path, self.data, dict(kind='applied'))['total'], 0)
        self.assertEqual(r.wearer_transfer_list(self.path, self.data, dict(kind='scheduled'))['total'], 1)

        returned = self.loan_row(loan2)
        r.unit_transfer(self.path, self.data, self.owner, dict(
            action='cancel',
            transfer_id=r.wearer_transfer_list(self.path, self.data, dict(kind='scheduled'))['rows'][0]['id'],
        ))
        self.save(dict(
            entity='loan', action='return', id=loan2,
            version=returned['version'], returned_date=today,
        ))
        with self.assertRaises(r.UnitTransferBatchError) as unused:
            self.batch(['BC-OK', 'BC-SCH'], today, 'site-b', wearer_b)
        self.assertIn('BC-SCH', str(unused.exception))
        self.assertIn('使用中でない番号です', str(unused.exception))
        self.assertEqual(self.loan_row(loan1)['wearer_id'], wearer_a)

        unit3, loan3 = self.issue(wearer_b, _contract_b, 'BC-SELF')
        with self.assertRaises(r.UnitTransferBatchError) as same:
            self.batch(['BC-OK', 'BC-SELF'], today, 'site-b', wearer_b)
        self.assertIn('BC-SELF', str(same.exception))
        self.assertIn('今の着用者以外を選んでください', str(same.exception))
        self.assertEqual(self.loan_row(loan1)['wearer_id'], wearer_a)
        self.assertEqual(self.loan_row(loan3)['wearer_id'], wearer_b)
        self.assertEqual(self.unit_row(unit3)['barcode'], 'BC-SELF')

    def test_single_unit_transfer_still_moves_one_barcode(self):
        contract_a, wearer_a = self.seed_wearer()
        _contract_b, wearer_b = self.seed_wearer(name='異動花子', code='T2', site_id='site-b')
        unit1, loan1 = self.issue(wearer_a, contract_a, 'BC-ONE')
        _unit2, loan2 = self.issue(wearer_a, contract_a, 'BC-TWO')
        saved = r.unit_transfer(self.path, self.data, self.owner, dict(
            action='transfer', customer_id=1, barcode='BC-ONE', unit_id=unit1,
            transfer_date=date.today().isoformat(), to_site_id='site-b', to_wearer_id=wearer_b,
        ))
        self.assertEqual(saved['status'], 'applied')
        self.assertEqual(self.loan_row(loan1)['wearer_id'], wearer_b)
        self.assertEqual(self.loan_row(loan2)['wearer_id'], wearer_a)

    def test_warehouse_cannot_batch_transfer(self):
        contract_a, wearer_a = self.seed_wearer()
        _contract_b, wearer_b = self.seed_wearer(name='異動花子', code='T2', site_id='site-b')
        self.issue(wearer_a, contract_a, 'BC-WH')
        with self.assertRaises(PermissionError):
            r.unit_transfer_batch(self.path, self.data, self.warehouse, dict(
                customer_id=1, barcodes=['BC-WH'], transfer_date=date.today().isoformat(),
                to_site_id='site-b', to_wearer_id=wearer_b,
            ))

    def test_missing_barcode_saves_none(self):
        contract_a, wearer_a = self.seed_wearer()
        _contract_b, wearer_b = self.seed_wearer(name='異動花子', code='T2', site_id='site-b')
        unit1, loan1 = self.issue(wearer_a, contract_a, 'BC-OK')
        today = date.today().isoformat()
        with self.assertRaises(r.UnitTransferBatchError) as raised:
            self.batch(['BC-OK', 'BC-NONE'], today, 'site-b', wearer_b)
        message = str(raised.exception)
        self.assertIn('1枚も保存していません', message)
        self.assertIn('BC-NONE', message)
        self.assertIn('見つからない番号です', message)
        self.assertEqual(self.loan_row(loan1)['wearer_id'], wearer_a)
        self.assertEqual(int(self.unit_row(unit1)['relabel_needed'] or 0), 0)
        self.assertEqual(r.wearer_transfer_list(self.path, self.data, dict(kind='applied'))['total'], 0)
        self.assertEqual(r.wearer_transfer_list(self.path, self.data, dict(kind='scheduled'))['total'], 0)

    def test_batch_records_operator_and_time(self):
        contract_a, wearer_a = self.seed_wearer()
        _contract_b, wearer_b = self.seed_wearer(name='異動花子', code='T2', site_id='site-b')
        unit1, _loan1 = self.issue(wearer_a, contract_a, 'BC-OP1')
        unit2, _loan2 = self.issue(wearer_a, contract_a, 'BC-OP2')
        today = date.today().isoformat()
        self.batch(['BC-OP1', 'BC-OP2'], today, 'site-b', wearer_b)
        with sqlite3.connect(self.path) as conn:
            conn.row_factory = sqlite3.Row
            transfers = [dict(row) for row in conn.execute(
                'SELECT barcode, created_at, updated_at, applied_at FROM unit_transfers ORDER BY id'
            )]
            events = [dict(row) for row in conn.execute(
                "SELECT entity_id, action, actor, at FROM events WHERE entity='unit' AND action='異動' ORDER BY id"
            )]
        self.assertEqual({row['barcode'] for row in transfers}, {'BC-OP1', 'BC-OP2'})
        self.assertTrue(all(row['created_at'] for row in transfers))
        self.assertTrue(all(row['applied_at'] for row in transfers))
        self.assertEqual({row['entity_id'] for row in events}, {unit1, unit2})
        self.assertTrue(all(row['actor'] == '主管理者' for row in events))
        self.assertTrue(all(row['at'] for row in events))


class UnitTransferBatchHttpTest(unittest.TestCase):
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
            writable = dict(data, sharedContracts=False)
            rental_management.save(self.rental, writable, owner, dict(
                entity='contract', customer_id=1, name='通常契約', kind='個人レンタル',
                start_date='2026-01-01', end_date='', active=True,
                lines=[dict(customer_product_id=10, quantity=3)],
            ))
            contract = rental_management.get(self.rental, data, dict(entity='contracts', customer_id=1))['rows'][0]['id']
            self.wearer = rental_management.save(self.rental, data, owner, dict(
                entity='wearer', customer_id=1, employee_code='E1', name='ダミー太郎',
                status='在籍', contract_ids=[contract],
            ))['id']
        finally:
            desk.close()

        class Handler(server.Handler):
            def session_user(self, c, apply_view_as=True):
                self.real_user = None
                self.view_as = None
                role = self.headers.get('X-Test-Role')
                user = dict(id=1, name='検証者', role=role, manage=0, must_change=0) if role else None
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
        req = Request(self.url + path, data=json.dumps(body).encode() if body is not None else None, headers=headers)
        try:
            with urlopen(req, timeout=5) as response:
                return response.status, response.read()
        except HTTPError as err:
            return err.code, err.read()

    def test_warehouse_cannot_write_unit_transfer_batch(self):
        code, _body = self.request('/api/rental/unit_transfer_batch', 'warehouse', dict(
            customer_id=1, barcodes=['BC-NONE'],
            transfer_date=date.today().isoformat(), to_site_id='site-b', to_wearer_id=self.wearer,
        ))
        self.assertEqual(code, 403)


if __name__ == '__main__':
    unittest.main()
