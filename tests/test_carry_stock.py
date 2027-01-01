"""管理担当持込と在庫出庫の連携。ダミーデータのみ。"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.modules.setdefault('winreg', types.ModuleType('winreg'))

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))
stock_root = str(ROOT / 'stock-desk')
if stock_root not in sys.path:
    sys.path.append(stock_root)

import picking
import carry_stock
import stock
import rental_management


OWNER = {'id': 1, 'name': '主管理者ダミー', 'login': 'owner', 'role': 'owner', 'manage': 0, 'must_change': 0}
SALES = {'id': 2, 'name': '営業ダミー', 'login': 'sales', 'role': 'sales', 'manage': 0, 'must_change': 0}
ADMIN = {'id': 3, 'name': '管理者ダミー', 'login': 'admin', 'role': 'sales', 'manage': 1, 'must_change': 0}
FLOOR = {'id': 4, 'name': '現場ダミー', 'login': 'floor', 'role': 'floor', 'manage': 0, 'must_change': 0}


class Handler:
    def __init__(self, user):
        self.user = user

    def session_user(self, c):
        return self.user


class CarryStockTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)
        os.environ['INSTRUCTION_DATA'] = str(self.data)
        self.desk = sqlite3.connect(self.data / 'instructions.sqlite3')
        self.desk.row_factory = sqlite3.Row
        self.desk.execute('CREATE TABLE audit (at TEXT, actor_id INTEGER, actor TEXT, action TEXT, target TEXT)')
        self.desk.execute('CREATE TABLE orders (id INTEGER PRIMARY KEY AUTOINCREMENT, version INTEGER NOT NULL, payload TEXT NOT NULL)')
        picking.initialize(self.desk)
        self.stock_path = self.data / 'stock.sqlite3'
        self.stock = stock.connect(self.stock_path)
        stock.initialize(self.stock)
        rental_management.initialize(self.data / 'rental.sqlite3')
        self.rental = sqlite3.connect(self.data / 'rental.sqlite3')
        self.rental.row_factory = sqlite3.Row
        self._seed()

    def tearDown(self):
        self.rental.close()
        self.stock.close()
        self.desk.close()
        self.tmp.cleanup()

    def _seed(self):
        cu = stock.save_customer(self.stock, {'name': 'ダミー商事', 'active': True})
        other = stock.save_customer(self.stock, {'name': '別顧客ダミー', 'active': True})
        su = stock.save_supplier(self.stock, {'name': 'ダミー仕入先', 'active': True})
        pr = stock.save_product(self.stock, {
            'code': 'DM-01', 'makerCode': 'MK-01', 'name': 'ダミー上着', 'color': '紺',
            'supplierId': su['id'], 'active': True, 'sizes': ['M', 'L'],
            'links': [
                {'customerId': cu['id'], 'embroidery': '', 'isStandard': True, 'active': True},
                {'customerId': other['id'], 'embroidery': '', 'isStandard': True, 'active': True},
            ],
        })
        loc_a = stock.save_location(self.stock, {'siteName': '石狩倉庫ダミー', 'active': True})
        loc_b = stock.save_location(self.stock, {'siteName': '発寒支店ダミー', 'active': True})
        self.customer_id = cu['id']
        self.other_customer_id = other['id']
        self.cp_id = pr['links'][0]['id']
        self.other_cp_id = pr['links'][1]['id']
        self.loc_a = loc_a['id']
        self.loc_b = loc_b['id']
        self.product_id = pr['id']
        stock.register_inbound(self.stock, {
            'token': 'in-carry-a-01', 'customerProductId': self.cp_id, 'size': 'M',
            'locationId': self.loc_a, 'qty': 5, 'unitCost': 1000, 'receivedOn': '2026-12-01',
        })
        self.stock.commit()
        now = '2026-12-01T00:00:00'
        self.rental.execute(
            '''INSERT INTO units(customer_id,asset_code,barcode,customer_product_id,product_id,size,status,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?)''',
            (self.customer_id, 'A-001', 'BC-CARRY-001', self.cp_id, self.product_id, 'M', '待機', now, now),
        )
        self.rental.commit()
        self.desk.commit()

    def handle(self, user, path, body):
        return picking.handle(Handler(user), self.desk, path, body, lambda u, d: True)

    def test_barcode_fills_customer_product_sku_size(self):
        hit = carry_stock.lookup_barcode('BC-CARRY-001')
        self.assertTrue(hit['found'])
        self.assertEqual(hit['customer'], 'ダミー商事')
        self.assertEqual(hit['sku'], 'MK-01')
        self.assertEqual(hit['size'], 'M')
        self.assertEqual(hit['customerProductId'], self.cp_id)
        missing = carry_stock.lookup_barcode('NO-SUCH')
        self.assertFalse(missing['found'])
        self.assertIn('見つかりません', missing['error'])

    def test_select_row_saves_customer_product_size_condition(self):
        day = '2026-12-10'
        code, saved = self.handle(FLOOR, '/api/carry-input/save', {
            'day': day, 'version': 0,
            'rows': [{
                'key': 'carry:2026-12-10:aaaaaaaaaaaa',
                'customerProductId': self.cp_id,
                'size': 'M',
                'condition': '新品',
                'quantity': 2,
                'note': '',
            }],
        })
        self.assertEqual(code, 200)
        row = saved['rows'][0]
        self.assertEqual(row['customerProductId'], self.cp_id)
        self.assertEqual(row['customer'], 'ダミー商事')
        self.assertEqual(row['sku'], 'MK-01')
        self.assertEqual(row['size'], 'M')
        self.assertEqual(row['condition'], '新品')
        self.assertEqual(row['quantity'], 2)
        self.desk.commit()

    def test_legacy_text_row_still_saves_without_stock_link(self):
        day = '2026-12-11'
        code, saved = self.handle(FLOOR, '/api/carry-input/save', {
            'day': day, 'version': 0,
            'rows': [{
                'key': 'carry:2026-12-11:bbbbbbbbbbbb',
                'customer': '昔の顧客',
                'name': '昔の商品',
                'maker': '',
                'sku': '',
                'size': 'L',
                'condition': '未指定',
                'quantity': 1,
            }],
        })
        self.assertEqual(code, 200)
        self.assertFalse(saved['rows'][0].get('customerProductId'))
        self.assertEqual(saved['rows'][0]['customer'], '昔の顧客')

    def _save_linked(self, day, key, qty=2):
        code, saved = self.handle(FLOOR, '/api/carry-input/save', {
            'day': day, 'version': 0,
            'rows': [{
                'key': key,
                'customerProductId': self.cp_id,
                'size': 'M',
                'condition': '新品',
                'quantity': qty,
            }],
        })
        self.assertEqual(code, 200)
        self.desk.commit()
        return saved

    def test_selected_rows_outbound_reduce_stock_only(self):
        day = '2026-12-12'
        key_a = 'carry:2026-12-12:cccccccccccc'
        key_b = 'carry:2026-12-12:dddddddddddd'
        self.handle(FLOOR, '/api/carry-input/save', {
            'day': day, 'version': 0,
            'rows': [
                {'key': key_a, 'customerProductId': self.cp_id, 'size': 'M', 'condition': '新品', 'quantity': 2},
                {'key': key_b, 'customer': '文字だけ', 'name': '対象外', 'size': 'M', 'condition': '新品', 'quantity': 1},
            ],
        })
        self.desk.commit()
        before = stock.current_qty_for_target(self.stock, self.cp_id, 'M', self.loc_a, '新品')
        code, preview = self.handle(OWNER, '/api/picking/carry-outbound/preview', {'date': day, 'keys': [key_a]})
        self.assertEqual(code, 200)
        self.assertEqual(preview['lines'][0]['locationId'], self.loc_a)
        self.assertFalse(preview['needsLocation'])
        line = preview['lines'][0]
        code, result = self.handle(OWNER, '/api/picking/carry-outbound', {
            'date': day,
            'lines': [{'key': key_a, 'locationId': line['locationId'], 'fingerprint': line['fingerprint']}],
        })
        self.assertEqual(code, 200)
        self.desk.commit()
        after = stock.current_qty_for_target(self.stock, self.cp_id, 'M', self.loc_a, '新品')
        self.assertEqual(after, before - 2)
        rec = self.desk.execute('SELECT batch_id FROM carry_outbounds WHERE day=? AND row_key=?', (day, key_a)).fetchone()
        self.assertTrue(rec['batch_id'])
        leftover = self.desk.execute('SELECT 1 FROM carry_outbounds WHERE row_key=?', (key_b,)).fetchone()
        self.assertIsNone(leftover)

    def test_double_outbound_is_blocked(self):
        day = '2026-12-13'
        key = 'carry:2026-12-13:eeeeeeeeeeee'
        self._save_linked(day, key, 1)
        code, preview = self.handle(ADMIN, '/api/picking/carry-outbound/preview', {'date': day, 'keys': [key]})
        line = preview['lines'][0]
        body = {'date': day, 'lines': [{'key': key, 'locationId': line['locationId'], 'fingerprint': line['fingerprint']}]}
        code, first = self.handle(ADMIN, '/api/picking/carry-outbound', body)
        self.assertEqual(code, 200)
        self.desk.commit()
        qty = stock.current_qty_for_target(self.stock, self.cp_id, 'M', self.loc_a, '新品')
        with self.assertRaises(ValueError):
            self.handle(ADMIN, '/api/picking/carry-outbound', body)
        self.assertEqual(stock.current_qty_for_target(self.stock, self.cp_id, 'M', self.loc_a, '新品'), qty)

    def test_location_auto_and_choice(self):
        day = '2026-12-14'
        key = 'carry:2026-12-14:ffffffffffff'
        self._save_linked(day, key, 1)
        code, preview = self.handle(OWNER, '/api/picking/carry-outbound/preview', {'date': day, 'keys': [key]})
        self.assertEqual(preview['lines'][0]['locationId'], self.loc_a)
        stock.register_inbound(self.stock, {
            'token': 'in-carry-b-01', 'customerProductId': self.cp_id, 'size': 'M',
            'locationId': self.loc_b, 'qty': 3, 'unitCost': 1000, 'receivedOn': '2026-12-02',
        })
        self.stock.commit()
        code, preview = self.handle(OWNER, '/api/picking/carry-outbound/preview', {'date': day, 'keys': [key]})
        self.assertTrue(preview['needsLocation'])
        self.assertIsNone(preview['lines'][0]['locationId'])
        code, preview = self.handle(OWNER, '/api/picking/carry-outbound/preview', {
            'date': day, 'keys': [key], 'locations': {key: self.loc_b},
        })
        self.assertEqual(preview['lines'][0]['locationId'], self.loc_b)
        self.assertFalse(preview['needsLocation'])

    def test_outbound_permissions(self):
        day = '2026-12-15'
        key = 'carry:2026-12-15:111111111111'
        self._save_linked(day, key, 1)
        code, denied_floor = self.handle(FLOOR, '/api/picking/carry-outbound/preview', {'date': day, 'keys': [key]})
        self.assertEqual(code, 403)
        code, sales_preview = self.handle(SALES, '/api/picking/carry-outbound/preview', {'date': day, 'keys': [key]})
        self.assertEqual(code, 200)
        self.assertTrue(sales_preview['lines'])
        code, ok_owner = self.handle(OWNER, '/api/picking/carry-day', {'date': day})
        self.assertEqual(code, 200)
        self.assertTrue(ok_owner['canOutbound'])
        code, sales_list = self.handle(SALES, '/api/picking/carry-day', {'date': day})
        self.assertEqual(code, 200)
        self.assertTrue(sales_list['canOutbound'])
        code, admin_ok = self.handle(ADMIN, '/api/picking/carry-outbound/preview', {'date': day, 'keys': [key]})
        self.assertEqual(code, 200)

    def test_outbound_row_cannot_be_edited(self):
        day = '2026-12-16'
        key = 'carry:2026-12-16:222222222222'
        saved = self._save_linked(day, key, 1)
        code, preview = self.handle(OWNER, '/api/picking/carry-outbound/preview', {'date': day, 'keys': [key]})
        line = preview['lines'][0]
        self.handle(OWNER, '/api/picking/carry-outbound', {
            'date': day,
            'lines': [{'key': key, 'locationId': line['locationId'], 'fingerprint': line['fingerprint']}],
        })
        self.desk.commit()
        code, again = self.handle(FLOOR, '/api/carry-input/save', {
            'day': day, 'version': saved['version'],
            'rows': [{'key': key, 'customerProductId': self.cp_id, 'size': 'L', 'condition': '新品', 'quantity': 9}],
        })
        self.assertEqual(code, 200)
        self.assertEqual(again['rows'][0]['size'], 'M')
        self.assertEqual(again['rows'][0]['quantity'], 1)

    def test_catalog_filters_products_by_customer(self):
        customers = carry_stock.catalog_customers()['customers']
        names = [c['name'] for c in customers]
        self.assertIn('ダミー商事', names)
        products = carry_stock.catalog_products(self.customer_id)['products']
        self.assertEqual(len(products), 1)
        self.assertEqual(products[0]['sku'], 'MK-01')
        self.assertEqual(products[0]['sizes'], ['M', 'L'])
        other = carry_stock.catalog_products(self.other_customer_id)['products']
        self.assertEqual(other[0]['customerProductId'], self.other_cp_id)

    def test_same_product_rows_outbound_together(self):
        day = '2026-12-17'
        key_a = 'carry:2026-12-17:aaaaaaaaaaaa'
        key_b = 'carry:2026-12-17:bbbbbbbbbbbb'
        self.handle(FLOOR, '/api/carry-input/save', {
            'day': day, 'version': 0,
            'rows': [
                {'key': key_a, 'customerProductId': self.cp_id, 'size': 'M', 'condition': '新品', 'quantity': 2},
                {'key': key_b, 'customerProductId': self.cp_id, 'size': 'M', 'condition': '新品', 'quantity': 1},
            ],
        })
        self.desk.commit()
        before = stock.current_qty_for_target(self.stock, self.cp_id, 'M', self.loc_a, '新品')
        code, preview = self.handle(OWNER, '/api/picking/carry-outbound/preview', {'date': day, 'keys': [key_a, key_b]})
        self.assertEqual(code, 200)
        self.assertEqual(preview['lines'][0]['fingerprint'], preview['lines'][1]['fingerprint'])
        self.assertEqual(preview['lines'][0]['shortfall'], 0)
        lines = [{
            'key': line['key'],
            'locationId': line['locationId'],
            'fingerprint': line['fingerprint'],
        } for line in preview['lines']]
        code, result = self.handle(OWNER, '/api/picking/carry-outbound', {'date': day, 'lines': lines})
        self.assertEqual(code, 200)
        self.desk.commit()
        after = stock.current_qty_for_target(self.stock, self.cp_id, 'M', self.loc_a, '新品')
        self.assertEqual(after, before - 3)
        batches = {
            r['batch_id']
            for r in self.desk.execute(
                'SELECT batch_id FROM carry_outbounds WHERE day=? AND IFNULL(undone,0)=0',
                (day,),
            )
        }
        self.assertEqual(len(batches), 1)
        self.assertEqual(
            self.desk.execute(
                'SELECT COUNT(*) AS n FROM carry_outbounds WHERE day=? AND IFNULL(undone,0)=0',
                (day,),
            ).fetchone()['n'],
            2,
        )

    def test_failed_outbound_leaves_no_row_records(self):
        day = '2026-12-18'
        key_a = 'carry:2026-12-18:cccccccccccc'
        key_b = 'carry:2026-12-18:dddddddddddd'
        stock.register_inbound(self.stock, {
            'token': 'in-carry-l-01', 'customerProductId': self.cp_id, 'size': 'L',
            'locationId': self.loc_a, 'qty': 4, 'unitCost': 1000, 'receivedOn': '2026-12-03',
        })
        self.stock.commit()
        self.handle(FLOOR, '/api/carry-input/save', {
            'day': day, 'version': 0,
            'rows': [
                {'key': key_a, 'customerProductId': self.cp_id, 'size': 'M', 'condition': '新品', 'quantity': 1},
                {'key': key_b, 'customerProductId': self.cp_id, 'size': 'L', 'condition': '新品', 'quantity': 1},
            ],
        })
        self.desk.commit()
        before_m = stock.current_qty_for_target(self.stock, self.cp_id, 'M', self.loc_a, '新品')
        before_l = stock.current_qty_for_target(self.stock, self.cp_id, 'L', self.loc_a, '新品')
        code, preview = self.handle(OWNER, '/api/picking/carry-outbound/preview', {'date': day, 'keys': [key_a, key_b]})
        self.assertEqual(code, 200)
        lines = []
        for line in preview['lines']:
            fingerprint = line['fingerprint'] if line['key'] == key_a else 'changed-fingerprint'
            lines.append({'key': line['key'], 'locationId': line['locationId'], 'fingerprint': fingerprint})
        code, result = self.handle(OWNER, '/api/picking/carry-outbound', {'date': day, 'lines': lines})
        self.assertEqual(code, 409)
        self.desk.rollback()
        from unittest import mock
        real = stock.register_outbound
        calls = {'n': 0}

        def flaky(conn, payload):
            calls['n'] += 1
            if calls['n'] > 1:
                raise ValueError('途中で出庫を止めました。')
            return real(conn, payload)

        lines = [{
            'key': line['key'],
            'locationId': line['locationId'],
            'fingerprint': line['fingerprint'],
        } for line in preview['lines']]
        with mock.patch.object(stock, 'register_outbound', side_effect=flaky):
            with self.assertRaises(ValueError):
                self.handle(OWNER, '/api/picking/carry-outbound', {'date': day, 'lines': lines})
        self.desk.rollback()
        self.assertEqual(stock.current_qty_for_target(self.stock, self.cp_id, 'M', self.loc_a, '新品'), before_m)
        self.assertEqual(stock.current_qty_for_target(self.stock, self.cp_id, 'L', self.loc_a, '新品'), before_l)
        self.assertIsNone(self.desk.execute('SELECT 1 FROM carry_outbounds WHERE day=?', (day,)).fetchone())

    def test_undo_outbound_restores_stock_and_row(self):
        day = '2026-12-19'
        key = 'carry:2026-12-19:eeeeeeeeeeee'
        saved = self._save_linked(day, key, 2)
        before = stock.current_qty_for_target(self.stock, self.cp_id, 'M', self.loc_a, '新品')
        code, preview = self.handle(OWNER, '/api/picking/carry-outbound/preview', {'date': day, 'keys': [key]})
        line = preview['lines'][0]
        self.handle(OWNER, '/api/picking/carry-outbound', {
            'date': day,
            'lines': [{'key': key, 'locationId': line['locationId'], 'fingerprint': line['fingerprint']}],
        })
        self.desk.commit()
        code, denied = self.handle(FLOOR, '/api/picking/carry-outbound/undo', {'date': day, 'key': key})
        self.assertEqual(code, 403)
        code, undone = self.handle(OWNER, '/api/picking/carry-outbound/undo', {'date': day, 'key': key})
        self.assertEqual(code, 200)
        self.desk.commit()
        self.assertEqual(stock.current_qty_for_target(self.stock, self.cp_id, 'M', self.loc_a, '新品'), before)
        code, loaded = self.handle(FLOOR, '/api/carry-input/load', {'day': day})
        self.assertFalse(loaded['rows'][0]['outbound'])
        code, edited = self.handle(FLOOR, '/api/carry-input/save', {
            'day': day, 'version': saved['version'],
            'rows': [{'key': key, 'customerProductId': self.cp_id, 'size': 'M', 'condition': '新品', 'quantity': 1}],
        })
        self.assertEqual(code, 200)
        self.assertEqual(edited['rows'][0]['quantity'], 1)
        self.desk.commit()
        code, preview = self.handle(OWNER, '/api/picking/carry-outbound/preview', {'date': day, 'keys': [key]})
        line = preview['lines'][0]
        code, again = self.handle(OWNER, '/api/picking/carry-outbound', {
            'date': day,
            'lines': [{'key': key, 'locationId': line['locationId'], 'fingerprint': line['fingerprint']}],
        })
        self.assertEqual(code, 200)
        self.desk.commit()
        self.assertEqual(stock.current_qty_for_target(self.stock, self.cp_id, 'M', self.loc_a, '新品'), before - 1)

    def test_sales_outbound_records_login_on_carry_and_stock(self):
        day = '2026-12-21'
        key = 'carry:2026-12-21:ffffffffffff'
        self._save_linked(day, key, 1)
        code, preview = self.handle(SALES, '/api/picking/carry-outbound/preview', {'date': day, 'keys': [key]})
        self.assertEqual(code, 200)
        line = preview['lines'][0]
        code, result = self.handle(SALES, '/api/picking/carry-outbound', {
            'date': day,
            'lines': [{'key': key, 'locationId': line['locationId'], 'fingerprint': line['fingerprint']}],
        })
        self.assertEqual(code, 200)
        self.desk.commit()
        rec = self.desk.execute(
            'SELECT by_name, at, undone FROM carry_outbounds WHERE day=? AND row_key=?',
            (day, key),
        ).fetchone()
        self.assertEqual(rec['by_name'], 'sales')
        self.assertTrue(rec['at'])
        self.assertEqual(rec['undone'], 0)
        batch = self.stock.execute(
            'SELECT actor_name FROM move_batches WHERE id=?',
            (result['rows'][0]['batchId'],),
        ).fetchone()
        self.assertEqual(batch['actor_name'], 'sales')
        actors = {
            r['actor_name']
            for r in self.stock.execute(
                'SELECT actor_name FROM moves WHERE move_batch_id=?',
                (result['rows'][0]['batchId'],),
            )
        }
        self.assertEqual(actors, {'sales'})
        code, listed = self.handle(SALES, '/api/picking/carry-day', {'date': day})
        row = next(r for r in listed['manual'] if r['key'] == key)
        self.assertTrue(row['outbound'])
        self.assertEqual(row['outboundBy'], 'sales')
        self.assertEqual(row['outboundAt'], rec['at'])
        code, undone = self.handle(SALES, '/api/picking/carry-outbound/undo', {'date': day, 'key': key})
        self.assertEqual(code, 200)
        self.desk.commit()
        after = self.desk.execute(
            'SELECT by_name, at, undone, undo_by, undo_at FROM carry_outbounds WHERE day=? AND row_key=?',
            (day, key),
        ).fetchone()
        self.assertEqual(after['by_name'], 'sales')
        self.assertEqual(after['at'], rec['at'])
        self.assertEqual(after['undone'], 1)
        self.assertEqual(after['undo_by'], 'sales')
        self.assertTrue(after['undo_at'])
        void_actors = {
            r['actor_name']
            for r in self.stock.execute("SELECT actor_name FROM moves WHERE kind='move_void'")
        }
        self.assertEqual(void_actors, {'sales'})
        code, listed = self.handle(SALES, '/api/picking/carry-day', {'date': day})
        row = next(r for r in listed['manual'] if r['key'] == key)
        self.assertFalse(row['outbound'])
        self.assertEqual(row['undoBy'], 'sales')
        self.assertEqual(row['undoAt'], after['undo_at'])
        code, denied = self.handle(FLOOR, '/api/picking/carry-outbound', {
            'date': day,
            'lines': [{'key': key, 'locationId': line['locationId'], 'fingerprint': line['fingerprint']}],
        })
        self.assertEqual(code, 403)

    def test_repeat_outbound_after_undo_reduces_stock_each_time(self):
        day = '2026-12-22'
        key = 'carry:2026-12-22:abababababab'
        self._save_linked(day, key, 1)
        start = stock.current_qty_for_target(self.stock, self.cp_id, 'M', self.loc_a, '新品')
        tokens = []
        for step in range(3):
            code, preview = self.handle(OWNER, '/api/picking/carry-outbound/preview', {'date': day, 'keys': [key]})
            self.assertEqual(code, 200)
            line = preview['lines'][0]
            code, result = self.handle(OWNER, '/api/picking/carry-outbound', {
                'date': day,
                'lines': [{'key': key, 'locationId': line['locationId'], 'fingerprint': line['fingerprint']}],
            })
            self.assertEqual(code, 200)
            self.assertFalse(result['rows'][0]['already'])
            self.desk.commit()
            self.assertEqual(
                stock.current_qty_for_target(self.stock, self.cp_id, 'M', self.loc_a, '新品'),
                start - 1,
            )
            rec = self.desk.execute(
                'SELECT batch_id, undone, attempt FROM carry_outbounds WHERE day=? AND row_key=?',
                (day, key),
            ).fetchone()
            self.assertEqual(rec['undone'], 0)
            self.assertEqual(rec['attempt'], step + 1)
            token = self.stock.execute(
                'SELECT client_token FROM move_batches WHERE id=?',
                (rec['batch_id'],),
            ).fetchone()['client_token']
            self.assertNotIn(token, tokens)
            tokens.append(token)
            if step == 2:
                break
            code, undone = self.handle(OWNER, '/api/picking/carry-outbound/undo', {'date': day, 'key': key})
            self.assertEqual(code, 200)
            self.desk.commit()
            self.assertEqual(
                stock.current_qty_for_target(self.stock, self.cp_id, 'M', self.loc_a, '新品'),
                start,
            )
            listed = self.handle(OWNER, '/api/picking/carry-day', {'date': day})[1]
            row = next(r for r in listed['manual'] if r['key'] == key)
            self.assertFalse(row['outbound'])

    def test_skipped_stock_registration_does_not_mark_outbound(self):
        day = '2026-12-23'
        key = 'carry:2026-12-23:cdcdcdcdcdcd'
        self._save_linked(day, key, 1)
        before = stock.current_qty_for_target(self.stock, self.cp_id, 'M', self.loc_a, '新品')
        code, preview = self.handle(OWNER, '/api/picking/carry-outbound/preview', {'date': day, 'keys': [key]})
        line = preview['lines'][0]
        from unittest import mock

        def skipped(conn, payload):
            return {'already': True, 'batchId': 1, 'currentQtyAfter': before}

        with mock.patch.object(stock, 'register_outbound', side_effect=skipped):
            with self.assertRaises(ValueError):
                self.handle(OWNER, '/api/picking/carry-outbound', {
                    'date': day,
                    'lines': [{'key': key, 'locationId': line['locationId'], 'fingerprint': line['fingerprint']}],
                })
        self.desk.rollback()
        self.assertEqual(stock.current_qty_for_target(self.stock, self.cp_id, 'M', self.loc_a, '新品'), before)
        self.assertIsNone(self.desk.execute('SELECT 1 FROM carry_outbounds WHERE day=?', (day,)).fetchone())


if __name__ == '__main__':
    unittest.main()
