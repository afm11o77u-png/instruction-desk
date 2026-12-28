"""チェックしたバーコードのまとめて返却（ダミーデータのみ）。"""
from __future__ import annotations

import json
import sqlite3
import tempfile
import threading
import unittest
from datetime import date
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


class UnitReturnBatchServiceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.warehouse = dict(id=2, name='倉庫担当', role='warehouse', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='ダミー顧客甲')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='')],
            sites=[dict(id='s1', customer_id=1, name='本店')],
            presets=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body, user=None):
        return r.save(self.path, self.data, user or self.owner, body)

    def get(self, entity, **kwargs):
        return r.get(self.path, self.data, dict(entity=entity, customer_id=1, **kwargs))

    def _seed_rental(self):
        contract = self.save(dict(
            entity='contract', customer_id=1, name='ダミー契約', kind='個人レンタル',
            service_type='レンタル', start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=3)],
        ))['id']
        wearer = self.save(dict(
            entity='wearer', customer_id=1, employee_code='E1', name='ダミー太郎',
            status='在籍', contract_ids=[contract],
        ))['id']
        return contract, wearer

    def _seed_cleaning(self):
        contract = self.save(dict(
            entity='contract', customer_id=1, name='洗濯契約', kind='その他',
            service_type='クリーニングのみ', start_date='2026-01-01', active=True,
            lines=[dict(customer_product_id=10, quantity=2)],
        ))['id']
        wearer = self.save(dict(
            entity='wearer', customer_id=1, employee_code='E2', name='ダミー花子',
            status='在籍', contract_ids=[contract],
        ))['id']
        return contract, wearer

    def _issue(self, contract, wearer, barcode, action='issue', ownership='自社所有'):
        unit = self.save(dict(
            entity='unit', customer_id=1, barcode=barcode, customer_product_id=10,
            size='M', status='待機', ownership=ownership,
        ))['id']
        loan = self.save(dict(
            entity='loan', action=action, unit_id=unit, wearer_id=wearer,
            contract_id=contract, issued_date='2026-11-01',
        ))['id']
        return unit, loan

    def _loan(self, loan_id):
        return self.get('loans', id=loan_id)['rows'][0]

    def _unit(self, unit_id):
        return self.get('units', id=unit_id)['rows'][0]

    def batch(self, loans, expected_status, user=None):
        items = []
        for loan_id in loans:
            row = self._loan(loan_id)
            items.append(dict(id=row['id'], version=row['version'], barcode=row['barcode']))
        return r.unit_return_batch(self.path, self.data, user or self.owner, dict(
            customer_id=1, expected_status=expected_status, items=items,
        ))

    def test_batch_mark_unreturned_matches_single_action(self):
        contract, wearer = self._seed_rental()
        unit_a, loan_a = self._issue(contract, wearer, 'BC-A')
        unit_b, loan_b = self._issue(contract, wearer, 'BC-B')
        result = self.batch([loan_a, loan_b], 'in_use')
        self.assertTrue(result['ok'])
        self.assertEqual(result['count'], 2)
        for loan_id, unit_id in ((loan_a, unit_a), (loan_b, unit_b)):
            after = self._loan(loan_id)
            self.assertIsNone(after['returned_date'])
            self.assertEqual(after['unreturned'], 1)
            self.assertEqual(self._unit(unit_id)['unreturned'], 1)

    def test_batch_return_and_unassign_from_unreturned(self):
        rental_contract, rental_wearer = self._seed_rental()
        cleaning_contract, cleaning_wearer = self._seed_cleaning()
        unit_r, loan_r = self._issue(rental_contract, rental_wearer, 'BC-RET')
        unit_c, loan_c = self._issue(
            cleaning_contract, cleaning_wearer, 'BC-CL', action='assign', ownership='顧客所有',
        )
        self.batch([loan_r], 'in_use')
        self.batch([loan_c], 'in_use')
        today = date.today().isoformat()
        result = r.unit_return_batch(self.path, self.data, self.owner, dict(
            customer_id=1,
            expected_status='unreturned',
            items=[
                dict(id=loan_r, version=self._loan(loan_r)['version'], barcode='BC-RET'),
                dict(id=loan_c, version=self._loan(loan_c)['version'], barcode='BC-CL'),
            ],
        ))
        self.assertTrue(result['ok'])
        self.assertEqual(self._loan(loan_r)['returned_date'], today)
        self.assertEqual(self._loan(loan_r)['return_notes'], '')
        self.assertEqual(self._loan(loan_c)['returned_date'], today)
        self.assertEqual(self._unit(unit_r)['unreturned'], 0)
        self.assertEqual(self._unit(unit_c)['unreturned'], 0)

    def test_one_failure_changes_none(self):
        contract, wearer = self._seed_rental()
        unit_ok, loan_ok = self._issue(contract, wearer, 'BC-OK')
        unit_bad, loan_bad = self._issue(contract, wearer, 'BC-BAD')
        self.save(dict(
            entity='loan', action='return', id=loan_bad,
            version=self._loan(loan_bad)['version'], returned_date='2026-11-11',
        ))
        with self.assertRaises(r.UnitReturnBatchError) as raised:
            r.unit_return_batch(self.path, self.data, self.owner, dict(
                customer_id=1,
                expected_status='in_use',
                items=[
                    dict(id=loan_ok, version=self._loan(loan_ok)['version'], barcode='BC-OK'),
                    dict(id=loan_bad, version=self._loan(loan_bad)['version'], barcode='BC-BAD'),
                ],
            ))
        message = str(raised.exception)
        self.assertIn('1件も変更していません', message)
        self.assertIn('BC-BAD', message)
        self.assertEqual(self._loan(loan_ok)['unreturned'], 0)
        self.assertIsNone(self._loan(loan_ok)['returned_date'])
        self.assertEqual(self._unit(unit_ok)['unreturned'], 0)
        self.assertEqual(self._loan(loan_bad)['returned_date'], '2026-11-11')
        self.assertEqual(self._unit(unit_bad)['status'], '待機')

    def test_stale_version_changes_none(self):
        contract, wearer = self._seed_rental()
        unit_a, loan_a = self._issue(contract, wearer, 'BC-VA')
        unit_b, loan_b = self._issue(contract, wearer, 'BC-VB')
        stale = self._loan(loan_b)['version']
        self.save(dict(
            entity='loan', action='mark_unreturned', id=loan_b, version=stale,
        ))
        with self.assertRaises(r.UnitReturnBatchError) as raised:
            r.unit_return_batch(self.path, self.data, self.owner, dict(
                customer_id=1,
                expected_status='in_use',
                items=[
                    dict(id=loan_a, version=self._loan(loan_a)['version'], barcode='BC-VA'),
                    dict(id=loan_b, version=stale, barcode='BC-VB'),
                ],
            ))
        self.assertIn('BC-VB', str(raised.exception))
        self.assertIn('別の画面で変更されています', str(raised.exception))
        self.assertEqual(self._loan(loan_a)['unreturned'], 0)
        self.assertEqual(self._unit(unit_a)['unreturned'], 0)
        self.assertEqual(self._loan(loan_b)['unreturned'], 1)
        self.assertEqual(self._unit(unit_b)['unreturned'], 1)

    def test_warehouse_cannot_batch_return(self):
        contract, wearer = self._seed_rental()
        _unit, loan = self._issue(contract, wearer, 'BC-WH')
        with self.assertRaises(PermissionError):
            self.batch([loan], 'in_use', user=self.warehouse)

    def test_cache_and_batch_markup(self):
        self.assertIn(f'/rental/app.js?v={APP_VERSION}', HTML)
        self.assertIn(f'/rental/style.css?v={STYLE_VERSION}', HTML)
        self.assertIn('id="units-batch-transfer"', HTML)
        self.assertIn('id="units-batch-return"', HTML)
        self.assertIn('/api/rental/unit_return_batch', APP)
        self.assertIn('対象のバーコードを選んでください。', APP)


class UnitReturnBatchHttpTest(unittest.TestCase):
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
            wearer = rental_management.save(self.rental, data, owner, dict(
                entity='wearer', customer_id=1, employee_code='E1', name='ダミー太郎',
                status='在籍', contract_ids=[contract],
            ))['id']
            unit = rental_management.save(self.rental, data, owner, dict(
                entity='unit', customer_id=1, barcode='BC-HTTP', customer_product_id=10,
                size='M', status='待機',
            ))['id']
            self.loan = rental_management.save(self.rental, data, owner, dict(
                entity='loan', action='issue', unit_id=unit, wearer_id=wearer,
                contract_id=contract, issued_date='2026-11-01',
            ))['id']
            self.version = rental_management.get(self.rental, data, dict(
                entity='loans', customer_id=1, id=self.loan,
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

    def test_warehouse_cannot_write_unit_return_batch(self):
        code, _body = self.request('/api/rental/unit_return_batch', 'warehouse', dict(
            customer_id=1, expected_status='in_use',
            items=[dict(id=self.loan, version=self.version, barcode='BC-HTTP')],
        ))
        self.assertEqual(code, 403)

    def test_owner_can_batch_mark_unreturned(self):
        code, body = self.request('/api/rental/unit_return_batch', 'owner', dict(
            customer_id=1, expected_status='in_use',
            items=[dict(id=self.loan, version=self.version, barcode='BC-HTTP')],
        ))
        self.assertEqual(code, 200)
        payload = json.loads(body)
        self.assertTrue(payload['ok'])
        self.assertEqual(payload['count'], 1)


if __name__ == '__main__':
    unittest.main()
