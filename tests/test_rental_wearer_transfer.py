"""着用者の拠点異動・予定・取消（ダミーデータのみ）。"""
from __future__ import annotations

import http.client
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


class WearerTransferServiceTest(unittest.TestCase):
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
                dict(id='site-c', customer_id=1, name='旭川店'),
                dict(id='site-d', customer_id=2, name='函館店'),
                dict(id='site-e', customer_id=2, name='釧路店'),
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

    def roster(self, customer_id=1, **params):
        return r.wearer_roster(self.path, self.data, dict(customer_id=customer_id, **params))

    def wearer_row(self, wearer_id, customer_id=1):
        return self.get('wearers', customer_id=customer_id, id=wearer_id)['rows'][0]

    def unit_row(self, unit_id, customer_id=1):
        return self.get('units', customer_id=customer_id, id=unit_id)['rows'][0]

    def loan_row(self, loan_id, customer_id=1):
        return self.get('loans', customer_id=customer_id, id=loan_id)['rows'][0]

    def backups(self, prefix):
        folder = Path(self.temp.name) / 'backups'
        if not folder.is_dir():
            return []
        return sorted(folder.glob(prefix + '-*.sqlite3'))

    def seed(self, customer_id=1, name='異動太郎', code='T1', site_id='site-a', handle_id=10):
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

    def transfer(self, wearer_id, transfer_date, to_site_id, customer_id=1):
        row = self.wearer_row(wearer_id, customer_id=customer_id)
        return r.wearer_transfer(self.path, self.data, self.owner, dict(
            action='transfer', customer_id=customer_id, wearer_id=wearer_id,
            version=row['version'], transfer_date=transfer_date, to_site_id=to_site_id,
        ))

    def cancel(self, transfer_id):
        return r.wearer_transfer(self.path, self.data, self.owner, dict(
            action='cancel', transfer_id=transfer_id,
        ))

    def test_transfer_today_changes_site_and_marks_in_use_barcodes(self):
        contract, wearer = self.seed()
        unit_in_use, loan_in_use = self.issue(wearer, contract, 'BC-IN')
        unit_returned, loan_returned = self.issue(wearer, contract, 'BC-RET')
        unit_unreturned, loan_unreturned = self.issue(wearer, contract, 'BC-UNRET')
        unit_already, loan_already = self.issue(wearer, contract, 'BC-ALREADY')
        returned = self.loan_row(loan_returned)
        self.save(dict(
            entity='loan', action='return', id=loan_returned,
            version=returned['version'], returned_date='2026-11-20',
        ))
        with sqlite3.connect(self.path) as conn:
            conn.execute('UPDATE units SET unreturned=1 WHERE id=?', (unit_unreturned,))
            conn.execute('UPDATE units SET relabel_needed=1 WHERE id=?', (unit_already,))
            conn.commit()
        today = date.today().isoformat()
        result = self.transfer(wearer, today, 'site-b')
        self.assertEqual(result['status'], 'applied')
        self.assertEqual(self.wearer_row(wearer)['site_id'], 'site-b')
        self.assertEqual(int(self.unit_row(unit_in_use)['relabel_needed'] or 0), 1)
        self.assertIsNone(self.loan_row(loan_in_use)['returned_date'])
        self.assertEqual(int(self.unit_row(unit_returned)['relabel_needed'] or 0), 0)
        self.assertEqual(int(self.unit_row(unit_unreturned)['relabel_needed'] or 0), 0)
        self.assertEqual(int(self.unit_row(unit_already)['relabel_needed'] or 0), 1)
        self.assertIsNone(self.loan_row(loan_unreturned)['returned_date'])
        self.assertIsNone(self.loan_row(loan_already)['returned_date'])
        self.assertEqual(result['relabel_unit_ids'], [unit_in_use])
        listed = r.wearer_transfer_list(self.path, self.data, dict(kind='applied'))
        self.assertEqual(listed['total'], 1)
        self.assertEqual(listed['rows'][0]['from_site_name'], '本店')
        self.assertEqual(listed['rows'][0]['to_site_name'], '札幌店')
        self.assertTrue(self.backups('rental-before-wearer-transfer'))

    def test_future_transfer_only_saves_schedule_and_applies_when_due(self):
        contract, wearer = self.seed()
        unit, loan = self.issue(wearer, contract, 'BC-FUT')
        future = (date.today() + timedelta(days=10)).isoformat()
        result = self.transfer(wearer, future, 'site-b')
        self.assertEqual(result['status'], 'scheduled')
        self.assertEqual(self.wearer_row(wearer)['site_id'], 'site-a')
        self.assertEqual(int(self.unit_row(unit)['relabel_needed'] or 0), 0)
        self.assertIsNone(self.loan_row(loan)['returned_date'])
        listed = next(item for item in self.roster()['rows'] if item['id'] == wearer)
        self.assertEqual(listed['transfer_scheduled_date'], future)
        scheduled = r.wearer_transfer_list(self.path, self.data, dict(kind='scheduled'))
        self.assertEqual(scheduled['total'], 1)
        self.assertEqual(r.wearer_transfer_list(self.path, self.data, dict(kind='applied'))['total'], 0)
        with self.assertRaises(ValueError) as raised:
            self.transfer(wearer, future, 'site-c')
        self.assertIn('先に取り消してください', str(raised.exception))

        due = (date.today() - timedelta(days=1)).isoformat()
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                "UPDATE wearer_transfers SET transfer_date=? WHERE wearer_id=? AND status='scheduled'",
                (due, wearer),
            )
            conn.commit()
        r.initialize(self.path)
        self.assertEqual(self.wearer_row(wearer)['site_id'], 'site-b')
        self.assertEqual(int(self.unit_row(unit)['relabel_needed'] or 0), 1)
        after = next(item for item in self.roster()['rows'] if item['id'] == wearer)
        self.assertEqual(after.get('transfer_scheduled_date') or '', '')
        self.assertEqual(r.wearer_transfer_list(self.path, self.data, dict(kind='scheduled'))['total'], 0)
        self.assertEqual(r.wearer_transfer_list(self.path, self.data, dict(kind='applied'))['total'], 1)
        self.assertTrue(self.backups('rental-before-scheduled-transfer'))

    def test_lists_cover_all_visible_customers(self):
        _c1, wearer1 = self.seed()
        _c2, wearer2 = self.seed(customer_id=2, name='乙異動', code='T2', site_id='site-d', handle_id=20)
        future = (date.today() + timedelta(days=4)).isoformat()
        today = date.today().isoformat()
        self.transfer(wearer1, future, 'site-b')
        self.transfer(wearer2, today, 'site-e', customer_id=2)
        scheduled = r.wearer_transfer_list(self.path, self.data, dict(kind='scheduled'))
        applied = r.wearer_transfer_list(self.path, self.data, dict(kind='applied'))
        self.assertEqual({row['customer_name'] for row in scheduled['rows']}, {'ダミー顧客甲'})
        self.assertEqual({row['customer_name'] for row in applied['rows']}, {'ダミー顧客乙'})
        self.assertEqual(scheduled['rows'][0]['wearer_name'], '異動太郎')
        self.assertEqual(applied['rows'][0]['wearer_name'], '乙異動')
        limited = dict(self.data, customers=[dict(id=1, name='ダミー顧客甲')])
        self.assertEqual(r.wearer_transfer_list(self.path, limited, dict(kind='applied'))['total'], 0)
        self.assertEqual(r.wearer_transfer_list(self.path, limited, dict(kind='scheduled'))['total'], 1)

    def test_cancel_schedule_keeps_site_and_relabel(self):
        contract, wearer = self.seed()
        unit, _loan = self.issue(wearer, contract, 'BC-SCH')
        future = (date.today() + timedelta(days=6)).isoformat()
        saved = self.transfer(wearer, future, 'site-b')
        self.cancel(saved['id'])
        self.assertEqual(self.wearer_row(wearer)['site_id'], 'site-a')
        self.assertEqual(int(self.unit_row(unit)['relabel_needed'] or 0), 0)
        self.assertEqual(r.wearer_transfer_list(self.path, self.data, dict(kind='scheduled'))['total'], 0)
        listed = next(item for item in self.roster()['rows'] if item['id'] == wearer)
        self.assertEqual(listed.get('transfer_scheduled_date') or '', '')

    def test_cancel_applied_restores_site_and_unreissued_relabel(self):
        contract, wearer = self.seed()
        unit_keep, _loan_keep = self.issue(wearer, contract, 'BC-KEEP')
        unit_reissue, _loan_reissue = self.issue(wearer, contract, 'BC-RE')
        unit_already, _loan_already = self.issue(wearer, contract, 'BC-OLD')
        with sqlite3.connect(self.path) as conn:
            conn.execute('UPDATE units SET relabel_needed=1 WHERE id=?', (unit_already,))
            conn.commit()
        saved = self.transfer(wearer, date.today().isoformat(), 'site-b')
        unit = self.unit_row(unit_reissue)
        self.save(dict(
            entity='unit', id=unit_reissue, customer_id=1, version=unit['version'],
            barcode='BC-RE-NEW', customer_product_id=10, size='M', status='待機',
            acquired_date=unit.get('acquired_date') or '', notes=unit.get('notes') or '',
            ownership=unit.get('ownership') or '未確認',
            relabel_needed=1,
        ))
        self.assertEqual(int(self.unit_row(unit_reissue)['relabel_needed'] or 0), 0)
        self.assertEqual(self.unit_row(unit_reissue)['barcode'], 'BC-RE-NEW')
        self.cancel(saved['id'])
        self.assertEqual(self.wearer_row(wearer)['site_id'], 'site-a')
        self.assertEqual(int(self.unit_row(unit_keep)['relabel_needed'] or 0), 0)
        self.assertEqual(int(self.unit_row(unit_reissue)['relabel_needed'] or 0), 0)
        self.assertEqual(self.unit_row(unit_reissue)['barcode'], 'BC-RE-NEW')
        self.assertEqual(int(self.unit_row(unit_already)['relabel_needed'] or 0), 1)
        self.assertEqual(r.wearer_transfer_list(self.path, self.data, dict(kind='applied'))['total'], 0)

    def test_cannot_cancel_when_later_applied_transfer_exists(self):
        _contract, wearer = self.seed()
        first = self.transfer(wearer, date.today().isoformat(), 'site-b')
        second = self.transfer(wearer, date.today().isoformat(), 'site-c')
        with self.assertRaises(ValueError) as raised:
            self.cancel(first['id'])
        self.assertIn('先に後の異動を取り消してください', str(raised.exception))
        self.assertEqual(self.wearer_row(wearer)['site_id'], 'site-c')
        self.cancel(second['id'])
        self.assertEqual(self.wearer_row(wearer)['site_id'], 'site-b')
        self.cancel(first['id'])
        self.assertEqual(self.wearer_row(wearer)['site_id'], 'site-a')

    def test_cannot_cancel_when_site_was_changed_by_hand(self):
        _contract, wearer = self.seed()
        saved = self.transfer(wearer, date.today().isoformat(), 'site-b')
        with sqlite3.connect(self.path) as conn:
            conn.execute('UPDATE wearers SET site_id=? WHERE id=?', ('site-c', wearer))
            conn.commit()
        with self.assertRaises(ValueError) as raised:
            self.cancel(saved['id'])
        self.assertIn('所属拠点が異動先と違うため取り消せません', str(raised.exception))
        self.assertEqual(self.wearer_row(wearer)['site_id'], 'site-c')

    def test_retired_before_due_cancels_schedule_without_applying(self):
        contract, wearer = self.seed()
        unit, loan = self.issue(wearer, contract, 'BC-LEAVE')
        future = (date.today() + timedelta(days=8)).isoformat()
        self.transfer(wearer, future, 'site-b')
        row = self.wearer_row(wearer)
        r.wearer_leave(self.path, self.data, self.owner, dict(
            action='leave', customer_id=1, wearer_id=wearer,
            version=row['version'], left_date=date.today().isoformat(),
        ))
        self.assertEqual(r.wearer_transfer_list(self.path, self.data, dict(kind='scheduled'))['total'], 0)
        due = date.today().isoformat()
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                "UPDATE wearer_transfers SET transfer_date=?, status='scheduled' WHERE wearer_id=?",
                (due, wearer),
            )
            conn.commit()
        r.apply_due_wearer_transfers(self.path)
        after = self.wearer_row(wearer)
        self.assertEqual(after['status'], '退職')
        self.assertEqual(after['site_id'], 'site-a')
        self.assertEqual(int(self.unit_row(unit)['relabel_needed'] or 0), 0)
        self.assertEqual(int(self.unit_row(unit)['unreturned'] or 0), 1)
        self.assertIsNone(self.loan_row(loan)['returned_date'])
        self.assertEqual(r.wearer_transfer_list(self.path, self.data, dict(kind='scheduled'))['total'], 0)
        self.assertEqual(r.wearer_transfer_list(self.path, self.data, dict(kind='applied'))['total'], 0)

    def test_warehouse_cannot_transfer(self):
        _contract, wearer = self.seed()
        row = self.wearer_row(wearer)
        with self.assertRaises(PermissionError):
            r.wearer_transfer(self.path, self.data, self.warehouse, dict(
                action='transfer', customer_id=1, wearer_id=wearer,
                version=row['version'], transfer_date=date.today().isoformat(),
                to_site_id='site-b',
            ))

    def test_leave_and_edit_still_work_after_transfer_feature(self):
        contract, wearer = self.seed()
        unit, loan = self.issue(wearer, contract, 'BC-KEEP-LEAVE')
        row = self.wearer_row(wearer)
        self.save(dict(row, entity='wearer', name='編集後', contract_ids=row.get('contract_ids') or [contract]))
        edited = self.wearer_row(wearer)
        self.assertEqual(edited['name'], '編集後')
        self.assertEqual(edited['site_id'], 'site-a')
        r.wearer_leave(self.path, self.data, self.owner, dict(
            action='leave', customer_id=1, wearer_id=wearer,
            version=edited['version'], left_date=date.today().isoformat(),
        ))
        left = self.wearer_row(wearer)
        self.assertEqual(left['status'], '退職')
        self.assertEqual(int(self.unit_row(unit)['unreturned'] or 0), 1)
        self.assertIsNone(self.loan_row(loan)['returned_date'])


class WearerTransferHttpTest(unittest.TestCase):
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
            self.version = rental_management.get(self.rental, data, dict(entity='wearers', id=self.wearer, customer_id=1))['rows'][0]['version']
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

    def request_raw(self, path, role=None):
        conn = http.client.HTTPConnection(self.host, timeout=5)
        headers = {'X-Test-Role': role} if role else {}
        conn.request('GET', path, headers=headers)
        resp = conn.getresponse()
        status, location, body = resp.status, resp.getheader('Location'), resp.read()
        conn.close()
        return status, location, body

    def test_transfer_pages_and_list_api_open_without_customer(self):
        for path, dest in (
            ('/rental/transfer-schedules', '/?module=desk&view=rental-transfers'),
            ('/rental/transfers', '/?module=desk&view=rental-transfers'),
        ):
            code, location, _ = self.request_raw(path, 'owner')
            self.assertEqual(code, 302, path)
            self.assertEqual(location, dest, path)
        for path in ('/rental/transfer-schedules?embed=1', '/rental/transfers?embed=1'):
            code, body = self.request(path, 'owner')
            self.assertEqual(code, 200, path)
            html = body.decode()
            self.assertIn('異動予定', html)
            self.assertIn('異動一覧', html)
            self.assertIn('id="transfer-kind-tabs"', html)
            menu = html.split('id="customer-nav"', 1)[1].split('</div>', 1)[0]
            self.assertNotIn('異動予定', menu)
            self.assertEqual(menu.count('異動一覧'), 1)
            self.assertIn('href="/rental/transfer-schedules">異動一覧</a>', menu)
            self.assertLess(menu.index('バーコード発行'), menu.index('異動一覧'))
            self.assertLess(menu.index('異動一覧'), menu.index('>料金・請求</a>'))
        code, body = self.request('/api/rental/wearer_transfers?kind=scheduled', 'warehouse')
        self.assertEqual(code, 200, body)
        payload = json.loads(body)
        self.assertEqual(payload['kind'], 'scheduled')
        self.assertEqual(payload['rows'], [])
        code, _body = self.request('/api/rental/wearer_transfer', 'warehouse', dict(
            action='transfer', customer_id=1, wearer_id=self.wearer,
            version=self.version, transfer_date=date.today().isoformat(), to_site_id='site-b',
        ))
        self.assertEqual(code, 403)
        self.assertEqual(self.request('/rental/transfers', None)[0], 401)


if __name__ == '__main__':
    unittest.main()
