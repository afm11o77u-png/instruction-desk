"""着用者一覧のまとめて退社・まとめて異動（ダミーデータのみ）。"""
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


ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')
APP = (ROOT / 'rental_management' / 'app.js').read_text(encoding='utf-8')
APP_VERSION = '20261229_roster_dialog_product_name'
STYLE_VERSION = '20261227_qty_site_inseam_merged'


class WearerCheckBatchServiceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.warehouse = dict(id=2, name='倉庫', role='warehouse', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='ダミー顧客甲')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M', 'L'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='')],
            sites=[
                dict(id='site-a', customer_id=1, name='本店'),
                dict(id='site-b', customer_id=1, name='札幌店'),
            ],
            presets=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body, user=None):
        return r.save(self.path, self.data, user or self.owner, body)

    def get(self, entity, **params):
        return r.get(self.path, self.data, dict(entity=entity, customer_id=1, **params))

    def wearer_row(self, wearer_id):
        return self.get('wearers', id=wearer_id)['rows'][0]

    def unit_row(self, unit_id):
        return self.get('units', id=unit_id)['rows'][0]

    def loan_row(self, loan_id):
        return self.get('loans', id=loan_id)['rows'][0]

    def seed(self, name='着用太郎', code='W1', site_id='site-a'):
        contract = self.save(dict(
            entity='contract', customer_id=1, name='夏契約', kind='個人レンタル',
            service_type='レンタル', start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=5)],
        ))['id']
        wearer = self.save(dict(
            entity='wearer', customer_id=1, employee_code=code, name=name,
            status='在籍', contract_ids=[contract], site_id=site_id,
        ))['id']
        return contract, wearer

    def issue(self, wearer, contract, barcode):
        unit = self.save(dict(
            entity='unit', customer_id=1, barcode=barcode, customer_product_id=10,
            size='M', status='待機',
        ))['id']
        loan = self.save(dict(
            entity='loan', action='issue', unit_id=unit, wearer_id=wearer,
            contract_id=contract, issued_date='2026-11-01',
        ))['id']
        return unit, loan

    def items_for(self, wearer_ids):
        items = []
        for wearer_id in wearer_ids:
            row = self.wearer_row(wearer_id)
            items.append(dict(id=row['id'], version=row['version']))
        return items

    def test_batch_leave_today_marks_unreturned(self):
        contract_a, wearer_a = self.seed(name='退社甲', code='L1')
        contract_b, wearer_b = self.seed(name='退社乙', code='L2')
        unit_a, loan_a = self.issue(wearer_a, contract_a, 'BC-LA')
        unit_b, loan_b = self.issue(wearer_b, contract_b, 'BC-LB')
        today = date.today().isoformat()
        result = r.wearer_leave_batch(self.path, self.data, self.owner, dict(
            customer_id=1, left_date=today, wearers=self.items_for([wearer_a, wearer_b]),
        ))
        self.assertTrue(result['ok'])
        self.assertEqual(result['count'], 2)
        for wearer_id, unit_id, loan_id in ((wearer_a, unit_a, loan_a), (wearer_b, unit_b, loan_b)):
            row = self.wearer_row(wearer_id)
            self.assertEqual(row['status'], '退職')
            self.assertEqual(row['left_date'], today)
            self.assertEqual(row.get('leave_scheduled_date') or '', '')
            self.assertEqual(int(self.unit_row(unit_id)['unreturned'] or 0), 1)
            self.assertIsNone(self.loan_row(loan_id)['returned_date'])

    def test_batch_leave_future_only_saves_schedule(self):
        _contract_a, wearer_a = self.seed(name='予定甲', code='F1')
        _contract_b, wearer_b = self.seed(name='予定乙', code='F2')
        future = (date.today() + timedelta(days=8)).isoformat()
        result = r.wearer_leave_batch(self.path, self.data, self.owner, dict(
            customer_id=1, left_date=future, wearers=self.items_for([wearer_a, wearer_b]),
        ))
        self.assertEqual(result['leave_scheduled_date'], future)
        for wearer_id in (wearer_a, wearer_b):
            row = self.wearer_row(wearer_id)
            self.assertEqual(row['status'], '在籍')
            self.assertEqual(row['leave_scheduled_date'], future)
            self.assertEqual(row.get('left_date') or '', '')

    def test_batch_leave_one_failure_changes_none(self):
        contract_a, wearer_a = self.seed(name='残る甲', code='N1')
        _contract_b, wearer_b = self.seed(name='退職乙', code='N2')
        unit_a, _loan_a = self.issue(wearer_a, contract_a, 'BC-NA')
        retired = self.wearer_row(wearer_b)
        self.save(dict(retired, entity='wearer', status='退職', left_date='2026-11-01'))
        with self.assertRaises(r.WearerLeaveBatchError) as raised:
            r.wearer_leave_batch(self.path, self.data, self.owner, dict(
                customer_id=1, left_date=date.today().isoformat(),
                wearers=self.items_for([wearer_a, wearer_b]),
            ))
        message = str(raised.exception)
        self.assertIn('1人も変更していません', message)
        self.assertIn('退職乙', message)
        self.assertIn('すでに退職している着用者です。', message)
        self.assertEqual(self.wearer_row(wearer_a)['status'], '在籍')
        self.assertEqual(int(self.unit_row(unit_a)['unreturned'] or 0), 0)

    def test_batch_leave_stale_version_changes_none(self):
        _contract_a, wearer_a = self.seed(name='版甲', code='V1')
        _contract_b, wearer_b = self.seed(name='版乙', code='V2')
        stale = self.wearer_row(wearer_b)['version']
        current = self.wearer_row(wearer_b)
        self.save(dict(current, entity='wearer', name='版乙更新', contract_ids=current.get('contract_ids') or []))
        with self.assertRaises(r.WearerLeaveBatchError) as raised:
            r.wearer_leave_batch(self.path, self.data, self.owner, dict(
                customer_id=1, left_date=date.today().isoformat(),
                wearers=[
                    dict(id=wearer_a, version=self.wearer_row(wearer_a)['version']),
                    dict(id=wearer_b, version=stale),
                ],
            ))
        self.assertIn('版乙更新', str(raised.exception))
        self.assertIn('別の画面で変更されています', str(raised.exception))
        self.assertEqual(self.wearer_row(wearer_a)['status'], '在籍')
        self.assertEqual(self.wearer_row(wearer_b)['status'], '在籍')

    def test_batch_transfer_today_and_future(self):
        contract_a, wearer_a = self.seed(name='異動甲', code='T1')
        _contract_b, wearer_b = self.seed(name='異動乙', code='T2')
        unit_a, _loan_a = self.issue(wearer_a, contract_a, 'BC-TA')
        today = date.today().isoformat()
        applied = r.wearer_transfer_batch(self.path, self.data, self.owner, dict(
            customer_id=1, transfer_date=today, to_site_id='site-b',
            wearers=self.items_for([wearer_a, wearer_b]),
        ))
        self.assertEqual(applied['status'], 'applied')
        self.assertEqual(self.wearer_row(wearer_a)['site_id'], 'site-b')
        self.assertEqual(self.wearer_row(wearer_b)['site_id'], 'site-b')
        self.assertEqual(int(self.unit_row(unit_a)['relabel_needed'] or 0), 1)

        _contract_c, wearer_c = self.seed(name='予定異動甲', code='T3')
        _contract_d, wearer_d = self.seed(name='予定異動乙', code='T4')
        future = (date.today() + timedelta(days=6)).isoformat()
        scheduled = r.wearer_transfer_batch(self.path, self.data, self.owner, dict(
            customer_id=1, transfer_date=future, to_site_id='site-b',
            wearers=self.items_for([wearer_c, wearer_d]),
        ))
        self.assertEqual(scheduled['status'], 'scheduled')
        self.assertEqual(self.wearer_row(wearer_c)['site_id'], 'site-a')
        self.assertEqual(self.wearer_row(wearer_d)['site_id'], 'site-a')
        listed = r.wearer_transfer_list(self.path, self.data, dict(kind='scheduled'))
        names = {row['wearer_name'] for row in listed['rows']}
        self.assertTrue({'予定異動甲', '予定異動乙'} <= names)

    def test_batch_transfer_one_failure_changes_none(self):
        _contract_a, wearer_a = self.seed(name='異動残る', code='X1')
        _contract_b, wearer_b = self.seed(name='同じ拠点', code='X2', site_id='site-b')
        with self.assertRaises(r.WearerTransferBatchError) as raised:
            r.wearer_transfer_batch(self.path, self.data, self.owner, dict(
                customer_id=1, transfer_date=date.today().isoformat(), to_site_id='site-b',
                wearers=self.items_for([wearer_a, wearer_b]),
            ))
        message = str(raised.exception)
        self.assertIn('1人も変更していません', message)
        self.assertIn('同じ拠点', message)
        self.assertIn('現在の所属拠点以外を選んでください。', message)
        self.assertEqual(self.wearer_row(wearer_a)['site_id'], 'site-a')
        self.assertEqual(self.wearer_row(wearer_b)['site_id'], 'site-b')

        future = (date.today() + timedelta(days=4)).isoformat()
        r.wearer_transfer(self.path, self.data, self.owner, dict(
            action='transfer', customer_id=1, wearer_id=wearer_a,
            version=self.wearer_row(wearer_a)['version'],
            transfer_date=future, to_site_id='site-b',
        ))
        _contract_c, wearer_c = self.seed(name='予定あり以外', code='X3')
        with self.assertRaises(r.WearerTransferBatchError) as scheduled:
            r.wearer_transfer_batch(self.path, self.data, self.owner, dict(
                customer_id=1, transfer_date=date.today().isoformat(), to_site_id='site-b',
                wearers=self.items_for([wearer_c, wearer_a]),
            ))
        self.assertIn('すでに異動予定があります。先に取り消してください。', str(scheduled.exception))
        self.assertEqual(self.wearer_row(wearer_c)['site_id'], 'site-a')
        self.assertEqual(self.wearer_row(wearer_a)['site_id'], 'site-a')

    def test_empty_selection_and_warehouse_are_rejected(self):
        _contract, wearer = self.seed()
        with self.assertRaises(ValueError) as empty:
            r.wearer_leave_batch(self.path, self.data, self.owner, dict(
                customer_id=1, left_date=date.today().isoformat(), wearers=[],
            ))
        self.assertIn('対象の着用者を選んでください。', str(empty.exception))
        with self.assertRaises(PermissionError):
            r.wearer_leave_batch(self.path, self.data, self.warehouse, dict(
                customer_id=1, left_date=date.today().isoformat(),
                wearers=self.items_for([wearer]),
            ))
        with self.assertRaises(PermissionError):
            r.wearer_transfer_batch(self.path, self.data, self.warehouse, dict(
                customer_id=1, transfer_date=date.today().isoformat(), to_site_id='site-b',
                wearers=self.items_for([wearer]),
            ))
        self.assertEqual(self.wearer_row(wearer)['status'], '在籍')

    def test_single_leave_and_transfer_still_work(self):
        contract, wearer = self.seed(name='単独操作', code='S1')
        unit, loan = self.issue(wearer, contract, 'BC-S1')
        r.wearer_leave(self.path, self.data, self.owner, dict(
            action='leave', customer_id=1, wearer_id=wearer,
            version=self.wearer_row(wearer)['version'],
            left_date=date.today().isoformat(),
        ))
        self.assertEqual(self.wearer_row(wearer)['status'], '退職')
        self.assertEqual(int(self.unit_row(unit)['unreturned'] or 0), 1)
        self.assertIsNone(self.loan_row(loan)['returned_date'])

        _contract2, wearer2 = self.seed(name='単独異動', code='S2')
        r.wearer_transfer(self.path, self.data, self.owner, dict(
            action='transfer', customer_id=1, wearer_id=wearer2,
            version=self.wearer_row(wearer2)['version'],
            transfer_date=date.today().isoformat(), to_site_id='site-b',
        ))
        self.assertEqual(self.wearer_row(wearer2)['site_id'], 'site-b')

    def test_cache_and_batch_markup(self):
        self.assertIn(f'/rental/app.js?v={APP_VERSION}', HTML)
        self.assertIn(f'/rental/style.css?v={STYLE_VERSION}', HTML)
        self.assertIn('id="wearers-batch-leave"', HTML)
        self.assertIn('id="wearers-batch-transfer"', HTML)
        self.assertIn('id="wearer-roster-batch-transfer"', HTML)
        self.assertIn('id="wearer-roster-batch-return"', HTML)
        self.assertIn('/api/rental/wearer_leave_batch', APP)
        self.assertIn('/api/rental/wearer_transfer_batch', APP)
        self.assertIn('対象の着用者を選んでください。', APP)
        self.assertIn('対象のバーコードを選んでください。', APP)
        self.assertNotIn('id="wearers-check-all"', HTML)


class WearerCheckBatchHttpTest(unittest.TestCase):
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
            self.version = rental_management.get(self.rental, data, dict(
                entity='wearers', id=self.wearer, customer_id=1,
            ))['rows'][0]['version']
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

    def test_warehouse_cannot_write_batch_leave(self):
        code, _body = self.request('/api/rental/wearer_leave_batch', 'warehouse', dict(
            customer_id=1, left_date=date.today().isoformat(),
            wearers=[dict(id=self.wearer, version=self.version)],
        ))
        self.assertEqual(code, 403)

    def test_owner_can_batch_leave(self):
        code, body = self.request('/api/rental/wearer_leave_batch', 'owner', dict(
            customer_id=1, left_date=date.today().isoformat(),
            wearers=[dict(id=self.wearer, version=self.version)],
        ))
        self.assertEqual(code, 200, body)
        payload = json.loads(body)
        self.assertTrue(payload['ok'])
        self.assertEqual(payload['count'], 1)


if __name__ == '__main__':
    unittest.main()
