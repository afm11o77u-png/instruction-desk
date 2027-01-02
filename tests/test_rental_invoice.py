"""料金・請求: リース／CL計算、会社まとめ、確定固定、取り消し、権限（ダミーデータのみ）。"""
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

import cleaning_sort
import rental_management
import server
import test_web_request_settings as fixtures
from rental_management import rental_fees as fees
from rental_management import service as r


class RentalInvoiceCalcTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.path = self.root / 'rental.sqlite3'
        self.sort = self.root / 'cleaning_sort.sqlite3'
        r.initialize(self.path)
        cleaning_sort.initialize(self.sort)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.warehouse = dict(id=2, name='倉庫', role='warehouse', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='ダミー顧客甲')],
            products=[
                dict(id=1, code='A01', name='白衣', color='白', sizes=['M']),
                dict(id=2, code='A02', name='帽子', color='白', sizes=['M']),
            ],
            handles=[
                dict(id=10, customer_id=1, product_id=1, embroidery=''),
                dict(id=11, customer_id=1, product_id=2, embroidery=''),
            ],
            sites=[
                dict(id='site-a', customer_id=1, name='本店'),
                dict(id='site-b', customer_id=1, name='支店'),
            ],
            presets=[],
            canWrite=True,
            common_contracts=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body):
        return r.save(self.path, self.data, self.owner, body)['id']

    def setup_unit(self, barcode, wearer_name, employee_code, service_type, site_id, handle=10):
        contract = self.save(dict(
            entity='contract', customer_id=1, name=service_type + site_id, kind='個人レンタル',
            service_type=service_type, start_date='2026-01-01', end_date='', active=True,
            default_ownership='顧客所有' if service_type in ('CL', 'クリーニングのみ') else '自社所有',
            lines=[dict(customer_product_id=handle, quantity=3)],
        ))
        wearer = self.save(dict(
            entity='wearer', customer_id=1, employee_code=employee_code, name=wearer_name,
            status='在籍', contract_ids=[contract], site_id=site_id, department='営業部',
            service_start_date='2026-01-01',
        ))
        unit = self.save(dict(
            entity='unit', customer_id=1, barcode=barcode, customer_product_id=handle, size='M', status='待機',
        ))
        action = 'assign' if service_type in ('CL', 'クリーニングのみ') else 'issue'
        self.save(dict(
            entity='loan', action=action, unit_id=unit, wearer_id=wearer,
            contract_id=contract, issued_date='2026-01-01',
        ))
        return dict(contract=contract, wearer=wearer, barcode=barcode)

    def set_source_ref(self, contract_id, ref):
        with sqlite3.connect(self.path) as conn:
            conn.execute('UPDATE contracts SET source_ref=? WHERE id=?', (ref, contract_id))
            conn.commit()

    def add_common_contract(self, ref, service_type, uniforms):
        self.data['common_contracts'].append(dict(
            ref=ref, customer_id=1, contract=dict(service_type=service_type, uniforms=uniforms),
        ))

    def add_confirmation(self, delivery_date):
        with sqlite3.connect(self.sort) as conn:
            cur = conn.execute(
                'INSERT INTO confirmations(customer_id,customer_name,delivery_date,confirmed_at,inbound_count,outbound_count,user_id,user_name) '
                'VALUES(?,?,?,?,?,?,?,?)',
                (1, 'ダミー顧客甲', delivery_date, delivery_date + ' 18:00:00', 1, 1, 1, '検証者'),
            )
            conn.commit()
            return cur.lastrowid

    def add_record(self, *, barcode, delivery_date, confirmation_id, product_name='白衣', site_id='site-a'):
        with sqlite3.connect(self.sort) as conn:
            conn.execute(
                'INSERT INTO records(barcode,direction,recorded_at,user_id,user_name,customer_id,customer_name,'
                'wearer_name,product_name,size,site_name,site_id,department,cancelled,confirmed,confirmation_id) '
                'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                (
                    barcode, '出荷', delivery_date + ' 10:00:00', 1, '検証者', 1, 'ダミー顧客甲',
                    '着用者', product_name, 'M', '本店', site_id, '営業部',
                    0, 1, confirmation_id,
                ),
            )
            conn.commit()

    def invoice(self, **params):
        query = dict(customer_id=1, month='2026-12', kind='リース', scope='site', site_id='site-a')
        query.update(params)
        return fees.rental_invoice_state(self.path, self.data, query, self.sort)

    def test_lease_and_cl_invoice_amounts_and_unset_price(self):
        lease = self.setup_unit('IV1001', 'リース花子', 'L1', 'リース', 'site-a', handle=10)
        hat = self.setup_unit('IV1002', '帽子次郎', 'L2', 'リース', 'site-a', handle=11)
        self.set_source_ref(lease['contract'], '1:dep:lease')
        self.set_source_ref(hat['contract'], '1:dep:hat')
        self.add_common_contract('1:dep:lease', 'リース', [
            dict(customer_product_id=10, display_name='白衣', cleaning_fee=200),
        ])
        self.add_common_contract('1:dep:hat', 'リース', [
            dict(customer_product_id=11, display_name='帽子'),
        ])
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=lease['contract'],
            monthly_fee=10000, month='2026-12', kind='リース',
        ), self.sort)
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=hat['contract'],
            monthly_fee=10000, month='2026-12', kind='リース',
        ), self.sort)
        conf = self.add_confirmation('2026-12-10')
        self.add_record(barcode=lease['barcode'], delivery_date='2026-12-10', confirmation_id=conf, product_name='白衣')
        self.add_record(barcode=lease['barcode'], delivery_date='2026-12-10', confirmation_id=conf, product_name='白衣')
        self.add_record(barcode=hat['barcode'], delivery_date='2026-12-10', confirmation_id=conf, product_name='帽子')

        lease_fees = fees.rental_fees_state(
            self.path, self.data, dict(customer_id=1, month='2026-12', kind='リース', site_id='site-a'), self.sort,
        )
        self.assertEqual(lease_fees['monthly_subtotal'], 20000)
        products = {row['product_name']: row for row in lease_fees['cleaning_rows']}
        self.assertEqual(products['白衣']['amount'], 400)
        self.assertTrue(products['帽子']['fee_unset'])
        self.assertEqual(lease_fees['subtotal'], 20400)
        self.assertEqual(lease_fees['tax'], fees.tax_amount(20400))

        invoice = self.invoice()
        self.assertEqual(invoice['status'], 'draft')
        self.assertEqual(invoice['subtotal'], 20400)
        self.assertEqual(invoice['tax'], fees.tax_amount(20400))
        self.assertEqual(invoice['total'], 20400 + invoice['tax'])
        self.assertTrue(any(row['fee_unset'] for row in invoice['cleaning_rows']))

        cl = self.setup_unit('IV2001', 'CL太郎', 'C1', 'CL', 'site-a', handle=10)
        self.set_source_ref(cl['contract'], '1:dep:cl')
        self.add_common_contract('1:dep:cl', 'CL', [
            dict(customer_product_id=10, display_name='白衣', cleaning_fee=150),
        ])
        self.add_record(barcode=cl['barcode'], delivery_date='2026-12-10', confirmation_id=conf, product_name='白衣')
        cl_fees = fees.rental_fees_state(
            self.path, self.data, dict(customer_id=1, month='2026-12', kind='CL', site_id='site-a'), self.sort,
        )
        self.assertEqual(cl_fees['monthly_subtotal'], 0)
        self.assertEqual(cl_fees['cleaning_subtotal'], 150)
        cl_invoice = self.invoice(kind='CL')
        self.assertEqual(cl_invoice['subtotal'], 150)
        self.assertEqual(cl_invoice['people'], [])

    def test_company_invoice_site_subtotals_and_total(self):
        a = self.setup_unit('IV3001', '本店花子', 'A1', 'リース', 'site-a')
        b = self.setup_unit('IV3002', '支店次郎', 'B1', 'リース', 'site-b')
        self.set_source_ref(a['contract'], '1:dep:a')
        self.set_source_ref(b['contract'], '1:dep:b')
        self.add_common_contract('1:dep:a', 'リース', [
            dict(customer_product_id=10, display_name='白衣', cleaning_fee=100),
        ])
        self.add_common_contract('1:dep:b', 'リース', [
            dict(customer_product_id=10, display_name='白衣', cleaning_fee=100),
        ])
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=a['contract'],
            monthly_fee=8000, month='2026-12', kind='リース',
        ), self.sort)
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=b['contract'],
            monthly_fee=5000, month='2026-12', kind='リース',
        ), self.sort)
        conf = self.add_confirmation('2026-12-08')
        self.add_record(barcode=a['barcode'], delivery_date='2026-12-08', confirmation_id=conf, site_id='site-a')
        self.add_record(barcode=b['barcode'], delivery_date='2026-12-08', confirmation_id=conf, site_id='site-b')
        self.add_record(barcode=b['barcode'], delivery_date='2026-12-08', confirmation_id=conf, site_id='site-b')

        company = self.invoice(scope='company', site_id='all')
        sites = {row['site_id']: row for row in company['sites']}
        self.assertEqual(sites['site-a']['subtotal'], 8100)
        self.assertEqual(sites['site-b']['subtotal'], 5200)
        self.assertEqual(company['subtotal'], 13300)
        self.assertEqual(company['tax'], fees.tax_amount(13300))
        self.assertEqual(company['total'], 13300 + company['tax'])
        self.assertEqual(company['scope'], 'company')

    def test_confirm_freezes_amount_and_cancel_returns_draft(self):
        lease = self.setup_unit('IV4001', 'リース花子', 'L1', 'リース', 'site-a')
        self.set_source_ref(lease['contract'], '1:dep:lease')
        self.add_common_contract('1:dep:lease', 'リース', [
            dict(customer_product_id=10, display_name='白衣', cleaning_fee=200),
        ])
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=lease['contract'],
            monthly_fee=10000, month='2026-12', kind='リース',
        ), self.sort)
        conf = self.add_confirmation('2026-12-10')
        self.add_record(barcode=lease['barcode'], delivery_date='2026-12-10', confirmation_id=conf)
        draft = self.invoice()
        self.assertEqual(draft['subtotal'], 10200)

        confirmed = fees.save_rental_invoice(self.path, self.data, self.owner, dict(
            action='confirm', customer_id=1, month='2026-12', kind='リース', scope='site', site_id='site-a',
        ), self.sort)
        self.assertEqual(confirmed['status'], 'confirmed')
        self.assertEqual(confirmed['subtotal'], 10200)

        self.add_record(barcode=lease['barcode'], delivery_date='2026-12-10', confirmation_id=conf)
        frozen = self.invoice()
        self.assertEqual(frozen['status'], 'confirmed')
        self.assertEqual(frozen['subtotal'], 10200)
        live = fees.rental_fees_state(
            self.path, self.data, dict(customer_id=1, month='2026-12', kind='リース', site_id='site-a'), self.sort,
        )
        self.assertEqual(live['subtotal'], 10400)

        cancelled = fees.save_rental_invoice(self.path, self.data, self.owner, dict(
            action='cancel', customer_id=1, month='2026-12', kind='リース', scope='site', site_id='site-a',
        ), self.sort)
        self.assertEqual(cancelled['status'], 'draft')
        self.assertEqual(cancelled['subtotal'], 10400)

        with self.assertRaises(PermissionError):
            fees.save_rental_invoice(self.path, self.data, self.warehouse, dict(
                action='confirm', customer_id=1, month='2026-12', kind='リース', scope='site', site_id='site-a',
            ), self.sort)

    def test_site_all_splits_invoices_and_confirms_per_site(self):
        a = self.setup_unit('IV5001', '本店花子', 'A1', 'リース', 'site-a')
        b = self.setup_unit('IV5002', '支店次郎', 'B1', 'リース', 'site-b')
        self.set_source_ref(a['contract'], '1:dep:a')
        self.set_source_ref(b['contract'], '1:dep:b')
        self.add_common_contract('1:dep:a', 'リース', [
            dict(customer_product_id=10, display_name='白衣', cleaning_fee=100),
        ])
        self.add_common_contract('1:dep:b', 'リース', [
            dict(customer_product_id=10, display_name='白衣', cleaning_fee=100),
        ])
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=a['contract'],
            monthly_fee=8000, month='2026-12', kind='リース',
        ), self.sort)
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=b['contract'],
            monthly_fee=5000, month='2026-12', kind='リース',
        ), self.sort)
        unassigned = self.save(dict(
            entity='wearer', customer_id=1, employee_code='U1', name='未設定三郎',
            status='在籍', contract_ids=[a['contract']], site_id='', department='営業部',
            service_start_date='2026-01-01',
        ))
        self.assertTrue(unassigned)
        conf = self.add_confirmation('2026-12-08')
        self.add_record(barcode=a['barcode'], delivery_date='2026-12-08', confirmation_id=conf, site_id='site-a')
        self.add_record(barcode=b['barcode'], delivery_date='2026-12-08', confirmation_id=conf, site_id='site-b')

        split = self.invoice(site_id='all')
        self.assertTrue(split['split_by_site'])
        names = [row['site_name'] for row in split['invoices']]
        self.assertEqual(names, ['本店', '支店', '拠点未設定'])
        by_site = {row['site_id']: row for row in split['invoices']}
        self.assertEqual(by_site['site-a']['subtotal'], 8100)
        self.assertEqual(by_site['site-b']['subtotal'], 5100)
        self.assertEqual(by_site['__unassigned__']['site_name'], '拠点未設定')
        self.assertEqual(split['legacy_invoice'], None)

        with self.assertRaises(ValueError):
            fees.save_rental_invoice(self.path, self.data, self.owner, dict(
                action='confirm', customer_id=1, month='2026-12', kind='リース', scope='site', site_id='all',
            ), self.sort)

        confirmed = fees.save_rental_invoice(self.path, self.data, self.owner, dict(
            action='confirm', customer_id=1, month='2026-12', kind='リース', scope='site', site_id='site-a',
        ), self.sort)
        self.assertEqual(confirmed['status'], 'confirmed')
        self.assertEqual(confirmed['site_id'], 'site-a')
        self.assertEqual(confirmed['subtotal'], 8100)

        self.add_record(barcode=a['barcode'], delivery_date='2026-12-08', confirmation_id=conf, site_id='site-a')
        frozen = self.invoice(site_id='all')
        frozen_sites = {row['site_id']: row for row in frozen['invoices']}
        self.assertEqual(frozen_sites['site-a']['status'], 'confirmed')
        self.assertEqual(frozen_sites['site-a']['subtotal'], 8100)
        self.assertEqual(frozen_sites['site-b']['status'], 'draft')
        self.assertEqual(frozen_sites['site-b']['subtotal'], 5100)

        cancelled = fees.save_rental_invoice(self.path, self.data, self.owner, dict(
            action='cancel', customer_id=1, month='2026-12', kind='リース', scope='site', site_id='site-a',
        ), self.sort)
        self.assertEqual(cancelled['status'], 'draft')
        self.assertEqual(cancelled['subtotal'], 8200)

        company = self.invoice(scope='company', site_id='all')
        self.assertEqual(company['scope'], 'company')
        self.assertFalse(company.get('split_by_site'))
        self.assertEqual(company['site_name'], '会社')

    def test_legacy_all_confirmed_invoice_still_loads(self):
        lease = self.setup_unit('IV6001', 'リース花子', 'L1', 'リース', 'site-a')
        self.set_source_ref(lease['contract'], '1:dep:lease')
        self.add_common_contract('1:dep:lease', 'リース', [
            dict(customer_product_id=10, display_name='白衣', cleaning_fee=200),
        ])
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=lease['contract'],
            monthly_fee=10000, month='2026-12', kind='リース',
        ), self.sort)
        snapshot = fees.compute_invoice_payload(
            self.path, self.data, 1, '2026-12', 'リース', 'site', '', sort_path=self.sort,
        )
        snapshot['status'] = 'confirmed'
        snapshot['site_name'] = 'すべて'
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                'INSERT INTO rental_fee_invoices('
                'customer_id, month, kind, scope, site_id, payload, confirmed_at, confirmed_by'
                ') VALUES(?,?,?,?,?,?,?,?)',
                (1, '2026-12', 'リース', 'site', '', json.dumps(snapshot, ensure_ascii=False), '2026-12-31T00:00:00', 1),
            )
            conn.commit()
        split = self.invoice(site_id='all')
        self.assertTrue(split['split_by_site'])
        self.assertEqual(split['legacy_invoice']['status'], 'confirmed')
        self.assertEqual(split['legacy_invoice']['site_name'], 'すべて')
        self.assertEqual(split['legacy_invoice']['subtotal'], snapshot['subtotal'])
        cancelled = fees.save_rental_invoice(self.path, self.data, self.owner, dict(
            action='cancel', customer_id=1, month='2026-12', kind='リース', scope='site', site_id='all',
        ), self.sort)
        self.assertTrue(cancelled['split_by_site'])
        self.assertIsNone(cancelled['legacy_invoice'])


class RentalInvoiceHttpTest(unittest.TestCase):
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
        headers = {'X-Desk-Request': '1'}
        if role:
            headers['X-Test-Role'] = role
        if body is not None:
            headers['Content-Type'] = 'application/json'
            headers['Origin'] = self.url
        req = Request(self.url + path, data=json.dumps(body).encode() if body is not None else None, headers=headers)
        try:
            with urlopen(req, timeout=5) as response:
                return response.status, response.read()
        except HTTPError as err:
            return err.code, err.read()

    def test_page_menu_and_write_permission(self):
        code, body = self.request('/rental/rental-fees?embed=1', 'owner')
        self.assertEqual(code, 200)
        html = body.decode()
        self.assertIn('>料金・請求</a>', html)
        self.assertNotIn('>料金</a>', html)
        self.assertNotIn('データ閲覧', html)
        self.assertIn('/rental/app.js?v=20270102_barcode_issue_merge2', html)
        self.assertIn('/rental/style.css?v=20270102_barcode_issue_merge2', html)
        code, _ = self.request('/api/rental/rental_invoice', 'warehouse', dict(
            action='confirm', customer_id=1, month='2026-12', kind='レンタル', scope='site',
        ))
        self.assertEqual(code, 403)


if __name__ == '__main__':
    unittest.main()
