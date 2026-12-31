"""レンタル料金の顧客確認: 対象顧客・締め日・請求済（ダミーデータのみ）。"""
from __future__ import annotations

import json
import sqlite3
import tempfile
import threading
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from http.server import ThreadingHTTPServer

import rental_management
import server
import test_web_request_settings as fixtures
from rental_management import rental_fees as fees
from rental_management import service as r


def _now():
    return datetime.now().isoformat(timespec='seconds')


class RentalFeeCustomersServiceTest(unittest.TestCase):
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
                dict(id=3, name='ダミー顧客丙'),
            ],
            sites=[
                dict(id='site-a', customer_id=1, name='本店', parent_id='region-a'),
                dict(id='site-b', customer_id=1, name='札幌店', parent_id='region-a'),
            ],
            nodes=[
                dict(id='co-1', parent_id=None, kind='company', name='甲会社', customer_id=1),
                dict(id='region-a', parent_id='co-1', kind='region', name='北海道', customer_id=1),
                dict(id='site-a', parent_id='region-a', kind='site', name='本店', customer_id=1),
                dict(id='site-b', parent_id='region-a', kind='site', name='札幌店', customer_id=1),
                dict(id='co-2', parent_id=None, kind='company', name='乙会社', customer_id=2),
                dict(id='co-3', parent_id=None, kind='company', name='丙会社', customer_id=3),
            ],
            canWrite=True,
        )

    def tearDown(self):
        self.temp.cleanup()

    def add_contract(self, customer_id, name, service_type):
        now = _now()
        with sqlite3.connect(self.path) as c:
            cur = c.execute(
                'INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,'
                'created_at,updated_at,service_type,default_ownership) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                (customer_id, name, '個人レンタル', '2026-01-01', '', '', 1, now, now, service_type, '自社所有'),
            )
            return cur.lastrowid

    def add_wearer(self, customer_id, name, site_id):
        now = _now()
        with sqlite3.connect(self.path) as c:
            c.execute(
                'INSERT INTO wearers(customer_id,employee_code,name,status,site_id,created_at,updated_at) '
                'VALUES(?,?,?,?,?,?,?)',
                (customer_id, name, name, '在籍', site_id, now, now),
            )

    def state(self, month='2026-12'):
        return fees.rental_fee_customers_state(self.path, self.data, dict(month=month))

    def test_only_rental_or_lease_customers_are_listed(self):
        self.add_contract(1, '夏レンタル', 'レンタル')
        self.add_contract(2, 'CL契約', 'CL')
        self.add_contract(3, 'リース契約', 'リース')
        payload = self.state()
        names = [row['name'] for row in payload['customers']]
        self.assertEqual(names, ['丙会社', '乙会社', '甲会社'])
        ids = {row['customer_id'] for row in payload['customers']}
        self.assertEqual(ids, {1, 2, 3})

    def test_site_closing_day_falls_back_to_company(self):
        self.add_contract(1, '夏レンタル', 'レンタル')
        self.add_wearer(1, '本店太郎', 'site-a')
        fees.save_rental_fee_customers(self.path, self.data, self.owner, dict(
            action='save_closing_day', customer_id=1, site_id='', closing_day=20, month='2026-12',
        ))
        fees.save_rental_fee_customers(self.path, self.data, self.owner, dict(
            action='save_closing_day', customer_id=1, site_id='site-b', closing_day=31, month='2026-12',
        ))
        company = next(row for row in self.state()['customers'] if row['customer_id'] == 1)
        self.assertEqual(company['closing_day'], 20)
        sites = {row['site_id']: row for row in company['sites']}
        self.assertEqual(sites['site-a']['closing_day'], 20)
        self.assertTrue(sites['site-a']['closing_inherited'])
        self.assertEqual(sites['site-a']['category_name'], '北海道')
        self.assertEqual(sites['site-b']['closing_day'], 31)
        self.assertFalse(sites['site-b']['closing_inherited'])

    def test_billed_status_is_saved_per_month_and_company_requires_all_sites(self):
        self.add_contract(1, '夏レンタル', 'レンタル')
        self.add_wearer(1, '本店太郎', 'site-a')
        self.add_wearer(1, '未設定花子', '')
        fees.save_rental_fee_customers(self.path, self.data, self.owner, dict(
            action='save_billed', customer_id=1, site_id='site-a', month='2026-12', billed=True,
        ))
        december = next(row for row in self.state('2026-12')['customers'] if row['customer_id'] == 1)
        sites = {row['site_id']: row for row in december['sites']}
        self.assertTrue(sites['site-a']['billed'])
        self.assertFalse(sites['site-b']['billed'])
        self.assertFalse(sites['__unassigned__']['billed'])
        self.assertEqual(december['sites'][-1]['site_id'], '__unassigned__')
        self.assertEqual(december['sites'][-1]['name'], '拠点未設定')
        self.assertFalse(december['billed'])

        january = next(row for row in self.state('2027-01')['customers'] if row['customer_id'] == 1)
        self.assertFalse(january['billed'])
        self.assertFalse(any(site['billed'] for site in january['sites']))

        fees.save_rental_fee_customers(self.path, self.data, self.owner, dict(
            action='save_billed', customer_id=1, month='2026-12', billed=True,
        ))
        billed_all = next(row for row in self.state('2026-12')['customers'] if row['customer_id'] == 1)
        self.assertTrue(billed_all['billed'])
        self.assertTrue(all(site['billed'] for site in billed_all['sites']))

        fees.save_rental_fee_customers(self.path, self.data, self.owner, dict(
            action='save_billed', customer_id=1, site_id='site-b', month='2026-12', billed=False,
        ))
        partial = next(row for row in self.state('2026-12')['customers'] if row['customer_id'] == 1)
        self.assertFalse(partial['billed'])

    def test_new_tables_keep_existing_fee_rows(self):
        self.add_contract(1, '夏レンタル', 'レンタル')
        with sqlite3.connect(self.path) as c:
            c.execute('INSERT INTO rental_fee_settings(customer_id, divisor) VALUES(?,?)', (1, 'thirty'))
            c.execute('DROP TABLE rental_fee_closing_days')
            c.execute('DROP TABLE rental_fee_billing_status')
            c.commit()
        fees.ensure_tables(self.path)
        with sqlite3.connect(self.path) as c:
            tables = {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            divisor = c.execute('SELECT divisor FROM rental_fee_settings WHERE customer_id=1').fetchone()[0]
            contract_name = c.execute('SELECT name FROM contracts WHERE customer_id=1').fetchone()[0]
        self.assertIn('rental_fee_closing_days', tables)
        self.assertIn('rental_fee_billing_status', tables)
        self.assertEqual(divisor, 'thirty')
        self.assertEqual(contract_name, '夏レンタル')

    def test_write_and_scope_guards(self):
        self.add_contract(1, '夏レンタル', 'レンタル')
        self.add_contract(2, 'CL契約', 'CL')
        with self.assertRaises(PermissionError):
            fees.save_rental_fee_customers(self.path, self.data, self.warehouse, dict(
                action='save_closing_day', customer_id=1, site_id='', closing_day=15, month='2026-12',
            ))
        hidden = dict(self.data, customers=[dict(id=1, name='ダミー顧客甲')])
        with self.assertRaises(PermissionError):
            fees.save_rental_fee_customers(self.path, hidden, self.owner, dict(
                action='save_billed', customer_id=3, month='2026-12', billed=True,
            ))
        saved_cl = fees.save_rental_fee_customers(self.path, self.data, self.owner, dict(
            action='save_billed', customer_id=2, month='2026-12', billed=True,
        ))
        cl_company = next(row for row in saved_cl['customers'] if row['customer_id'] == 2)
        self.assertTrue(cl_company['billed'])
        with self.assertRaises(ValueError):
            fees.save_rental_fee_customers(self.path, self.data, self.owner, dict(
                action='save_closing_day', customer_id=1, site_id='', closing_day=29, month='2026-12',
            ))


class RentalFeeCustomersHttpTest(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.SettingsTest()
        self.fixture.setUp()
        self.root = Path(self.fixture.tmp.name)
        self.desk = self.root / 'desk.sqlite3'
        target = sqlite3.connect(self.desk)
        self.fixture.c.backup(target)
        target.close()
        self.rental = self.root / 'rental.sqlite3'
        rental_management.initialize(self.rental)
        now = _now()
        with sqlite3.connect(self.rental) as c:
            c.execute(
                'INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,'
                'created_at,updated_at,service_type,default_ownership) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                (1, '夏レンタル', '個人レンタル', '2026-01-01', '', '', 1, now, now, 'レンタル', '自社所有'),
            )
            c.execute(
                'INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,'
                'created_at,updated_at,service_type,default_ownership) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                (2, 'CL契約', '個人レンタル', '2026-01-01', '', '', 1, now, now, 'CL', '顧客所有'),
            )
            c.commit()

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

    def test_page_list_and_write_permission(self):
        self.assertEqual(self.request('/api/rental/rental_fee_customers?month=2026-12', None)[0], 401)
        code, body = self.request('/rental/rental-fees?embed=1', 'owner')
        self.assertEqual(code, 200)
        html = body.decode()
        self.assertIn('id="rental-fees-customers-btn"', html)
        self.assertIn('id="rental-fees-customers"', html)
        selected = html.split('id="customer-selected"', 1)[1]
        self.assertNotIn('id="rental-fees-customers"', selected.split('id="rental-fees-customers"', 1)[0])
        code, body = self.request('/api/rental/rental_fee_customers?month=2026-12', 'warehouse')
        self.assertEqual(code, 200, body)
        payload = json.loads(body)
        self.assertEqual(payload['month'], '2026-12')
        self.assertFalse(payload['can_write'])
        ids = {row['customer_id'] for row in payload['customers']}
        self.assertIn(1, ids)
        self.assertIn(2, ids)
        code, _ = self.request('/api/rental/rental_fee_customers', 'warehouse', dict(
            action='save_billed', customer_id=1, month='2026-12', billed=True,
        ))
        self.assertEqual(code, 403)
        code, body = self.request('/api/rental/rental_fee_customers', 'owner', dict(
            action='save_closing_day', customer_id=1, site_id='', closing_day=31, month='2026-12',
        ))
        self.assertEqual(code, 200, body)
        saved = json.loads(body)
        company = next(row for row in saved['customers'] if row['customer_id'] == 1)
        self.assertEqual(company['closing_day'], 31)
