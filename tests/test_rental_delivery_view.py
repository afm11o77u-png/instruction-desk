"""データ閲覧: 確定済み出荷の日別集計（ダミーデータのみ）。"""
from __future__ import annotations

import json
import sqlite3
import tempfile
import threading
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from http.server import ThreadingHTTPServer
from openpyxl import load_workbook

import cleaning_sort
import rental_management
import server
import test_web_request_settings as fixtures
from rental_management import delivery_view as view
from rental_management import service as r


class DeliveryViewCalcTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.path = self.root / 'rental.sqlite3'
        self.sort = self.root / 'cleaning_sort.sqlite3'
        r.initialize(self.path)
        cleaning_sort.initialize(self.sort)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='ダミー顧客甲'), dict(id=2, name='ダミー顧客乙')],
            products=[
                dict(id=1, code='A01', name='白衣', color='白', sizes=['M']),
                dict(id=2, code='A02', name='ズボン', color='紺', sizes=['M']),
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
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body):
        return r.save(self.path, self.data, self.owner, body)['id']

    def setup_unit(self, barcode, wearer_name, employee_code, service_type='レンタル',
                   department='営業部', site_id='site-a', handle=10, issued_date='2026-01-01'):
        contract = self.save(dict(
            entity='contract', customer_id=1, name=service_type + '契約', kind='個人レンタル',
            service_type=service_type, start_date='2026-01-01', end_date='', active=True,
            default_ownership='顧客所有' if service_type in ('CL', 'クリーニングのみ') else '自社所有',
            lines=[dict(customer_product_id=handle, quantity=3)],
        ))
        wearer = self.save(dict(
            entity='wearer', customer_id=1, employee_code=employee_code, name=wearer_name,
            status='在籍', contract_ids=[contract], site_id=site_id, department=department,
        ))
        unit = self.save(dict(
            entity='unit', customer_id=1, barcode=barcode, customer_product_id=handle, size='M', status='待機',
        ))
        action = 'assign' if service_type in ('CL', 'クリーニングのみ') else 'issue'
        loan = self.save(dict(
            entity='loan', action=action, unit_id=unit, wearer_id=wearer,
            contract_id=contract, issued_date=issued_date,
        ))
        return dict(contract=contract, wearer=wearer, unit=unit, loan=loan, barcode=barcode)

    def add_confirmation(self, delivery_date, customer_id=1):
        with sqlite3.connect(self.sort) as conn:
            cur = conn.execute(
                'INSERT INTO confirmations(customer_id,customer_name,delivery_date,confirmed_at,inbound_count,outbound_count,user_id,user_name) '
                'VALUES(?,?,?,?,?,?,?,?)',
                (customer_id, 'ダミー顧客甲', delivery_date, delivery_date + ' 18:00:00', 1, 1, 1, '検証者'),
            )
            conn.commit()
            return cur.lastrowid

    def add_record(self, *, barcode, delivery_date, confirmation_id, product_name='白衣',
                   wearer_name='着用者A', department='営業部', site_id='site-a',
                   direction='出荷', cancelled=0, confirmed=1, customer_id=1):
        with sqlite3.connect(self.sort) as conn:
            conn.execute(
                'INSERT INTO records(barcode,direction,recorded_at,user_id,user_name,customer_id,customer_name,'
                'wearer_name,product_name,size,site_name,site_id,department,cancelled,confirmed,confirmation_id) '
                'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                (
                    barcode, direction, delivery_date + ' 10:00:00', 1, '検証者', customer_id, 'ダミー顧客甲',
                    wearer_name, product_name, 'M', '本店' if site_id == 'site-a' else '支店', site_id, department,
                    cancelled, confirmed, confirmation_id if confirmed else None,
                ),
            )
            conn.commit()

    def state(self, **params):
        query = dict(customer_id=1, month='2026-12')
        query.update(params)
        return view.delivery_view_state(self.sort, self.path, self.data, query)

    def test_month_day_counts(self):
        self.assertEqual(view.month_bounds('2026-02')[2], 28)
        self.assertEqual(view.month_bounds('2024-02')[2], 29)
        self.assertEqual(view.month_bounds('2026-04')[2], 30)
        self.assertEqual(view.month_bounds('2026-12')[2], 31)

    def test_counts_confirmed_outbound_by_delivery_date_and_skips_others(self):
        first = self.setup_unit('DV0001', '着用者A', 'A1')
        second = self.setup_unit('DV0002', '着用者B', 'B2', department='総務部', handle=11)
        conf_a = self.add_confirmation('2026-12-03')
        conf_b = self.add_confirmation('2026-12-31')
        self.add_record(barcode=first['barcode'], delivery_date='2026-12-03', confirmation_id=conf_a)
        self.add_record(barcode=first['barcode'], delivery_date='2026-12-31', confirmation_id=conf_b)
        self.add_record(
            barcode=second['barcode'], delivery_date='2026-12-03', confirmation_id=conf_a,
            product_name='ズボン', wearer_name='着用者B', department='総務部',
        )
        other_month = self.add_confirmation('2026-11-30')
        self.add_record(barcode=first['barcode'], delivery_date='2026-11-30', confirmation_id=other_month)
        self.add_record(
            barcode='DV0099', delivery_date='2026-12-03', confirmation_id=conf_a,
            confirmed=0, cancelled=0,
        )
        self.add_record(
            barcode='DV0098', delivery_date='2026-12-03', confirmation_id=conf_a,
            cancelled=1, confirmed=1,
        )
        inbound_conf = self.add_confirmation('2026-12-03')
        self.add_record(
            barcode=first['barcode'], delivery_date='2026-12-03', confirmation_id=inbound_conf,
            direction='入荷',
        )

        payload = self.state()
        self.assertEqual(payload['month_days'], 31)
        self.assertEqual(payload['days'][-1], 31)
        products = {row['product_name']: row for row in payload['product_rows']}
        self.assertEqual(products['白衣']['counts'][2], 1)
        self.assertEqual(products['白衣']['counts'][30], 1)
        self.assertEqual(products['白衣']['total'], 2)
        self.assertEqual(products['ズボン']['counts'][2], 1)
        self.assertEqual(payload['daily_totals'][2], 2)
        self.assertEqual(payload['daily_totals'][30], 1)
        self.assertEqual(payload['grand_total'], 3)
        departments = {group['department']: group for group in payload['person_groups']}
        self.assertEqual(set(departments), {'営業部', '総務部'})
        sales = departments['営業部']
        self.assertEqual(sales['wearers'][0]['wearer_label'], 'A1 着用者A')
        self.assertEqual(sales['wearers'][0]['total'], 2)
        self.assertEqual(sales['total'], 2)
        self.assertEqual(departments['総務部']['total'], 1)

        april = self.state(month='2026-04')
        self.assertEqual(april['month_days'], 30)
        self.assertEqual(april['grand_total'], 0)
        leap = self.state(month='2024-02')
        self.assertEqual(leap['month_days'], 29)
        feb = self.state(month='2026-02')
        self.assertEqual(feb['month_days'], 28)

    def test_same_day_multiple_confirmations_still_count(self):
        first = self.setup_unit('DV0001', '着用者A', 'A1')
        second = self.setup_unit('DV0002', '着用者B', 'B2', department='総務部', handle=11)
        conf_a = self.add_confirmation('2026-12-03')
        conf_b = self.add_confirmation('2026-12-03')
        self.add_record(barcode=first['barcode'], delivery_date='2026-12-03', confirmation_id=conf_a)
        self.add_record(
            barcode=second['barcode'], delivery_date='2026-12-03', confirmation_id=conf_b,
            product_name='ズボン', wearer_name='着用者B', department='総務部',
        )
        payload = self.state()
        products = {row['product_name']: row for row in payload['product_rows']}
        self.assertEqual(products['白衣']['counts'][2], 1)
        self.assertEqual(products['ズボン']['counts'][2], 1)
        self.assertEqual(payload['daily_totals'][2], 2)
        self.assertEqual(payload['grand_total'], 2)

    def test_service_type_from_loan_on_delivery_date_and_unknown_only_in_all(self):
        rental = self.setup_unit('DV1001', 'レンタル太郎', 'R1', service_type='レンタル')
        lease = self.setup_unit('DV1002', 'リース花子', 'L1', service_type='リース')
        cleaning = self.setup_unit('DV1003', 'CL次郎', 'C1', service_type='CL')
        unknown = self.setup_unit('DV1004', '返却済', 'U1', service_type='レンタル')
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                "UPDATE loans SET returned_date=? WHERE id=?",
                ('2026-12-01', unknown['loan']),
            )
            conn.commit()
        conf = self.add_confirmation('2026-12-10')
        self.add_record(barcode=rental['barcode'], delivery_date='2026-12-10', confirmation_id=conf, wearer_name='レンタル太郎')
        self.add_record(barcode=lease['barcode'], delivery_date='2026-12-10', confirmation_id=conf, wearer_name='リース花子')
        self.add_record(barcode=cleaning['barcode'], delivery_date='2026-12-10', confirmation_id=conf, wearer_name='CL次郎')
        self.add_record(barcode=unknown['barcode'], delivery_date='2026-12-10', confirmation_id=conf, wearer_name='返却済')
        self.add_record(barcode='NOUNIT', delivery_date='2026-12-10', confirmation_id=conf, wearer_name='不明')

        all_rows = self.state()
        self.assertEqual(all_rows['grand_total'], 5)
        rental_only = self.state(service_type='レンタル')
        self.assertEqual(rental_only['grand_total'], 1)
        self.assertEqual(rental_only['person_groups'][0]['wearers'][0]['wearer_name'], 'レンタル太郎')
        self.assertEqual(self.state(service_type='リース')['grand_total'], 1)
        self.assertEqual(self.state(service_type='CL')['grand_total'], 1)
        names = {
            wearer['wearer_name']
            for group in all_rows['person_groups']
            for wearer in group['wearers']
        }
        self.assertIn('返却済', names)
        self.assertIn('不明', names)

    def test_site_filter_and_permission(self):
        home = self.setup_unit('DV2001', '本店太郎', 'H1', site_id='site-a')
        branch = self.setup_unit('DV2002', '支店花子', 'H2', site_id='site-b')
        conf = self.add_confirmation('2026-12-05')
        self.add_record(barcode=home['barcode'], delivery_date='2026-12-05', confirmation_id=conf, site_id='site-a')
        self.add_record(
            barcode=branch['barcode'], delivery_date='2026-12-05', confirmation_id=conf,
            site_id='site-b', wearer_name='支店花子',
        )
        self.assertEqual(self.state()['grand_total'], 2)
        self.assertEqual(self.state(site_id='site-a')['grand_total'], 1)
        self.assertEqual(self.state(site_id='site-b')['grand_total'], 1)
        with self.assertRaises(PermissionError):
            view.delivery_view_state(self.sort, self.path, self.data, dict(customer_id=99, month='2026-12'))

    def test_department_filter_is_applied_on_server(self):
        home = self.setup_unit('DV2101', '本店営業', 'H1', site_id='site-a', department='営業部')
        office = self.setup_unit('DV2102', '本店総務', 'H2', site_id='site-a', department='総務部')
        branch = self.setup_unit('DV2103', '支店経理', 'H3', site_id='site-b', department='経理部')
        conf = self.add_confirmation('2026-12-05')
        self.add_record(barcode=home['barcode'], delivery_date='2026-12-05', confirmation_id=conf, site_id='site-a', department='営業部')
        self.add_record(
            barcode=office['barcode'], delivery_date='2026-12-05', confirmation_id=conf,
            site_id='site-a', wearer_name='本店総務', department='総務部',
        )
        self.add_record(
            barcode=branch['barcode'], delivery_date='2026-12-05', confirmation_id=conf,
            site_id='site-b', wearer_name='支店経理', department='経理部',
        )
        home_all = self.state(site_id='site-a')
        self.assertEqual(home_all['grand_total'], 2)
        self.assertEqual(set(home_all['departments']), {'営業部', '総務部'})
        sales = self.state(site_id='site-a', department='営業部')
        self.assertEqual(sales['department'], '営業部')
        self.assertEqual(sales['grand_total'], 1)
        self.assertEqual(sales['person_groups'][0]['department'], '営業部')
        self.assertEqual(set(sales['departments']), {'営業部', '総務部'})

    def test_excel_export_uses_openpyxl_layout(self):
        item = self.setup_unit('DV3001', '着用者A', 'A1')
        conf = self.add_confirmation('2026-12-08')
        self.add_record(barcode=item['barcode'], delivery_date='2026-12-08', confirmation_id=conf)
        code, blob, ctype, headers = view.delivery_view_xlsx(
            self.sort, self.path, self.data, dict(customer_id=1, month='2026-12', view='person'),
        )
        self.assertEqual(code, 200)
        self.assertIn('spreadsheetml', ctype)
        self.assertIn('filename', headers['Content-Disposition'])
        wb = load_workbook(BytesIO(blob))
        ws = wb.active
        self.assertEqual(ws['A1'].value, '商品別納品実績一覧（個人）')
        self.assertEqual(ws['A4'].value, '部署')
        self.assertEqual(ws['D4'].value, '1')
        self.assertEqual(ws.cell(4, 34).value, '31')
        self.assertEqual(ws.cell(4, 35).value, '合計')


class DeliveryViewHttpTest(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.SettingsTest()
        self.fixture.setUp()
        self.root = Path(self.fixture.tmp.name)
        self.desk = self.root / 'desk.sqlite3'
        target = sqlite3.connect(self.desk)
        self.fixture.c.backup(target)
        target.close()
        self.rental = self.root / 'rental.sqlite3'
        self.sort = self.root / 'cleaning_sort.sqlite3'
        rental_management.initialize(self.rental)
        cleaning_sort.initialize(self.sort)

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
            patch.object(server, 'CLEANING_SORT_DB', self.sort),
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

    def request(self, path, role=None):
        headers = {}
        if role:
            headers['X-Test-Role'] = role
        headers['X-Desk-Request'] = '1'
        req = Request(self.url + path, headers=headers)
        try:
            with urlopen(req, timeout=5) as response:
                return response.status, response.read()
        except HTTPError as err:
            return err.code, err.read()

    def test_page_menu_and_warehouse_can_read(self):
        self.assertEqual(self.request('/rental/data-view', None)[0], 401)
        code, body = self.request('/rental/data-view?embed=1', 'owner')
        self.assertEqual(code, 200)
        html = body.decode()
        self.assertIn('料金・請求', html)
        self.assertIn('data-tab="rental_fees"', html)
        menu = html.split('id="customer-nav"', 1)[1].split('</div>', 1)[0]
        self.assertIn('料金・請求', menu)
        self.assertNotIn('データ閲覧', menu)
        code, body = self.request('/api/rental/delivery_view?customer_id=1&month=2026-02', 'warehouse')
        self.assertEqual(code, 200, body)
        payload = json.loads(body)
        self.assertEqual(payload['month_days'], 28)
        self.assertEqual(payload['grand_total'], 0)


class OutboundCategorySaveTest(unittest.TestCase):
    def test_outbound_record_saves_category_without_changing_existing_rows(self):
        source = Path(__file__).resolve().parents[1] / 'cleaning_sort.py'
        text = source.read_text(encoding='utf-8')
        self.assertIn("kind in DIRECTIONS and _text(category) in GROUP_CATEGORIES", text)
        self.assertIn("category=found.get('category') or ''", text)
