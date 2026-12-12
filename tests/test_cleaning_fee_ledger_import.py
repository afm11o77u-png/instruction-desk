"""顧客台帳からクリーニング料金をプレビューする（ダミーのみ。DBへは書かない）。"""
from __future__ import annotations

import base64
import io
import json
import sqlite3
import subprocess
import unittest
from contextlib import closing
from pathlib import Path

import test_web_request_settings as fixture
import web_request_cleaning_fees as fees
import web_request_department_registry as registry
import web_requests as w
from rental_management import idcode_import as idcode

ROOT = Path(__file__).resolve().parents[1]
LEDGER_HEADER = '台帳コード,顧客コード,商品コード,単価1,単価2,削除フラグ'


def _b64(text, encoding='utf-8'):
    return base64.b64encode(text.encode(encoding)).decode('ascii')


def _csv(rows):
    lines = [LEDGER_HEADER]
    for row in rows:
        lines.append(','.join(str(row.get(name, '')) for name in LEDGER_HEADER.split(',')))
    return '\n'.join(lines) + '\n'


def _uniform(hid, product_id, **extra):
    row = dict(
        id='u-%s' % hid, customer_product_id=hid, product_id=product_id,
        display_name='', description='', default_qty=3, sort_order=1,
        photo='', active=True, hem_processing=False, processing_days=0,
    )
    row.update(extra)
    return row


class LedgerParseTest(unittest.TestCase):
    def _index(self, text, filename='dbo_M_顧客台帳.csv', encoding='utf-8'):
        _blob, ledger = idcode.parse_customer_ledger(_b64(text, encoding), filename)
        return ledger

    def test_keeps_first_pair_for_idcode_and_lists_positive_prices(self):
        text = _csv([
            dict(台帳コード='A', 顧客コード='C1', 商品コード='P', 単価1='0', 単価2='9', 削除フラグ='0'),
            dict(台帳コード='B', 顧客コード='C1', 商品コード='P', 単価1='', 単価2='8', 削除フラグ='0'),
            dict(台帳コード='C', 顧客コード='C1', 商品コード='P', 単価1='100', 単価2='40', 削除フラグ='0'),
            dict(台帳コード='D', 顧客コード='C1', 商品コード='P', 単価1='100', 単価2='40', 削除フラグ='0'),
            dict(台帳コード='E', 顧客コード='C1', 商品コード='P', 単価1='250', 単価2='55', 削除フラグ='0'),
            dict(台帳コード='F', 顧客コード='C1', 商品コード='P', 単価1='9999', 単価2='1', 削除フラグ='1'),
            dict(台帳コード='G', 顧客コード='OTHER', 商品コード='P', 単価1='500', 単価2='1', 削除フラグ='0'),
            dict(台帳コード='H', 顧客コード='C1', 商品コード='Q', 単価1='1.5', 単価2='1', 削除フラグ='0'),
            dict(台帳コード='I', 顧客コード='C1', 商品コード='R', 単価1='２４０', 単価2='15', 削除フラグ='0'),
        ])
        ledger = self._index(text)
        self.assertEqual(ledger['by_pair'][('C1', 'P')]['unit_price1'], 0)
        self.assertEqual(ledger['deleted'], 1)
        self.assertEqual(idcode.ledger_customer_codes(ledger), ['C1', 'OTHER'])
        prices = idcode.fee_price_index(ledger, 'C1')
        self.assertEqual(set(prices['P']), {100, 250})
        self.assertNotIn('Q', prices)
        self.assertEqual(set(prices['R']), {240})
        self.assertEqual(set(idcode.fee_price_index(ledger, 'OTHER')['P']), {500})
        self.assertEqual(idcode.fee_price_index(ledger, 'MISSING'), {})

    def test_cp932_shift_jis_tsv_and_xlsx(self):
        rows = [dict(台帳コード='L1', 顧客コード='C1', 商品コード='P1', 単価1='240', 単価2='15', 削除フラグ='0')]
        for encoding in ('cp932', 'shift_jis'):
            prices = idcode.fee_price_index(self._index(_csv(rows), encoding=encoding), 'C1')
            self.assertEqual(set(prices['P1']), {240}, encoding)
        tsv = _csv(rows).replace(',', '\t')
        prices = idcode.fee_price_index(self._index(tsv, filename='dbo_M_顧客台帳.tsv'), 'C1')
        self.assertEqual(set(prices['P1']), {240})
        from openpyxl import Workbook
        book = Workbook()
        sheet = book.active
        sheet.title = 'dbo_M_顧客台帳'
        sheet.append(LEDGER_HEADER.split(','))
        sheet.append(['L1', 'C1', 'P1', 240, 15, 0])
        buf = io.BytesIO()
        book.save(buf)
        raw = base64.b64encode(buf.getvalue()).decode('ascii')
        _blob, ledger = idcode.parse_customer_ledger(raw, 'dbo_M_顧客台帳.xlsx')
        self.assertEqual(set(idcode.fee_price_index(ledger, 'C1')['P1']), {240})

    def test_product_master_tsv_and_cheatsheet_rows(self):
        text = '商品コード\t商品名\t削除フラグ\nP1\tワイシャツ\t0\nP2\t削除品\t1\n'
        _blob, info = idcode.parse_product_master(_b64(text), 'dbo_M_商品マスタ.tsv')
        self.assertEqual(info['names'].get('P1'), 'ワイシャツ')
        self.assertNotIn('P2', info['names'])
        self.assertEqual(info['deleted'], 1)
        sjis = '商品コード\t商品名\nＡ\t作業着\n'
        _blob, info = idcode.parse_product_master(_b64(sjis, 'cp932'), 'dbo_M_商品マスタ.tsv')
        self.assertEqual(info['names'].get('A'), '作業着')
        ledger = self._index(_csv([
            dict(台帳コード='L10', 顧客コード='C1', 商品コード='10', 単価1='20', 単価2='3', 削除フラグ='0'),
            dict(台帳コード='L2', 顧客コード='C1', 商品コード='2', 単価1='50', 単価2='1', 削除フラグ='0'),
            dict(台帳コード='A', 顧客コード='C1', 商品コード='P', 単価1='100', 単価2='40', 削除フラグ='0'),
            dict(台帳コード='B', 顧客コード='C1', 商品コード='P', 単価1='100', 単価2='55', 削除フラグ='0'),
            dict(台帳コード='C', 顧客コード='C1', 商品コード='P', 単価1='100', 単価2='', 削除フラグ='0'),
            dict(台帳コード='D', 顧客コード='C1', 商品コード='P', 単価1='250', 単価2='9', 削除フラグ='0'),
            dict(台帳コード='E', 顧客コード='C1', 商品コード='P', 単価1='0', 単価2='8', 削除フラグ='0'),
            dict(台帳コード='F', 顧客コード='C1', 商品コード='P', 単価1='', 単価2='1', 削除フラグ='0'),
            dict(台帳コード='G', 顧客コード='C1', 商品コード='P', 単価1='999', 単価2='1', 削除フラグ='1'),
            dict(台帳コード='H', 顧客コード='OTHER', 商品コード='P', 単価1='500', 単価2='1', 削除フラグ='0'),
            dict(台帳コード='I', 顧客コード='C1', 商品コード='Q', 単価1='1.5', 単価2='1', 削除フラグ='0'),
        ]))
        items = idcode.fee_ledger_items(ledger, 'C1', {'names': {'2': 'ズボン', 'P': 'ワイシャツ'}, 'deleted': 0})
        self.assertEqual([(row['old_product_code'], row['price1']) for row in items], [
            ('2', 50), ('10', 20), ('P', 100), ('P', 250),
        ])
        self.assertEqual(items[0]['old_product_name'], 'ズボン')
        self.assertEqual(items[0]['price2'], 1)
        self.assertEqual(items[0]['台帳コード'], 'L2')
        self.assertEqual(items[2]['old_product_name'], 'ワイシャツ')
        self.assertEqual(items[2]['price2'], [40, 55])
        self.assertEqual(items[2]['台帳コード'], 'A（3件）')
        self.assertEqual(items[3]['price2'], 9)
        self.assertEqual(items[3]['台帳コード'], 'D')
        bare = idcode.fee_ledger_items(ledger, 'C1', None)
        self.assertTrue(all(row['old_product_name'] == '' for row in bare))
        self.assertEqual(
            [(row['old_product_code'], row['price1']) for row in bare],
            [(row['old_product_code'], row['price1']) for row in items],
        )


class CleaningFeeImportPreviewTest(unittest.TestCase):
    def setUp(self):
        self.f = fixture.SettingsTest()
        self.f.setUp()
        self.c, self.path, self.owner = self.f.c, self.f.path, self.f.owner
        with closing(sqlite3.connect(self.path)) as stock:
            stock.execute("ALTER TABLE customers ADD COLUMN office_code TEXT NOT NULL DEFAULT ''")
            stock.execute("INSERT INTO products VALUES(3,'C03','ズボン','紺',1,NULL,'制服')")
            stock.execute(
                "INSERT INTO customer_products VALUES(12,1,3,'',1),(13,1,1,'裾',1),(14,1,3,'無',1),(15,1,1,'貸',1)"
            )
            stock.commit()
        self.rental = self.path.parent / 'rental.sqlite3'
        with closing(sqlite3.connect(self.rental)) as rental:
            rental.executescript('''
                CREATE TABLE legacy_import_customer_map(
                  old_code TEXT PRIMARY KEY, customer_id INTEGER NOT NULL,
                  site_id TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL);
                CREATE TABLE legacy_idcode_product_map(
                  customer_id INTEGER NOT NULL, old_product_code TEXT NOT NULL,
                  customer_product_id INTEGER NOT NULL, updated_at TEXT NOT NULL,
                  PRIMARY KEY(customer_id, old_product_code));
            ''')
            rental.execute(
                "INSERT INTO legacy_import_customer_map VALUES('C-OPEN',1,'', '2026-01-01')"
            )
            rental.executemany(
                'INSERT INTO legacy_idcode_product_map VALUES(1,?,?,?)',
                [('OLD-A', 10, '2026-01-01'), ('OLD-B', 11, '2026-01-01'),
                 ('OLD-C', 12, '2026-01-01'), ('OLD-D', 14, '2026-01-01'),
                 ('OLD-E', 15, '2026-01-01')],
            )
            rental.commit()
        cfg = w.default_config()
        cfg['departments'] = [dict(id='dep1', name='本社', contracts=[
            dict(id='con-lease', name='リース契約', kind='リース', default_qty=3, active=True,
                 service_type='リース', default_ownership='自社所有', start_date='', end_date='', notes='',
                 uniforms=[
                     _uniform(10, 1),
                     _uniform(14, 3, id='u-14'),
                     _uniform(13, 1, id='u-13'),
                 ]),
            dict(id='con-cl', name='CL契約', kind='その他', default_qty=None, active=True,
                 service_type='CL', default_ownership='顧客所有', start_date='', end_date='', notes='',
                 uniforms=[_uniform(11, 1, id='u-11', default_qty=None, cleaning_fee=300)]),
            dict(id='con-clean', name='クリーニング契約', kind='その他', default_qty=None, active=True,
                 service_type='クリーニングのみ', default_ownership='顧客所有', start_date='', end_date='', notes='',
                 uniforms=[_uniform(12, 3, id='u-12', default_qty=None, cleaning_fee=100)]),
            dict(id='con-rent', name='レンタル契約', kind='個人レンタル', default_qty=3, active=True,
                 service_type='レンタル', default_ownership='自社所有', start_date='', end_date='', notes='',
                 uniforms=[_uniform(15, 1, id='u-15', cleaning_fee=999)]),
        ])]
        cfg = w.validate_config(cfg, w.state(self.c, self.path, self.owner), 1)
        w.save(self.c, self.path, dict(
            action='department_library', customer_id=1, version=0, config=cfg, confirmed=True,
        ), self.owner)
        self.ledger = _csv([
            dict(台帳コード='L1', 顧客コード='C-OPEN', 商品コード='OLD-A', 単価1='300', 単価2='80', 削除フラグ='0'),
            dict(台帳コード='L2', 顧客コード='C-OPEN', 商品コード='OLD-A', 単価1='0', 単価2='10', 削除フラグ='0'),
            dict(台帳コード='L3', 顧客コード='C-OPEN', 商品コード='OLD-A', 単価1='', 単価2='5', 削除フラグ='0'),
            dict(台帳コード='L4', 顧客コード='C-OPEN', 商品コード='OLD-A', 単価1='9999', 単価2='1', 削除フラグ='1'),
            dict(台帳コード='L5', 顧客コード='OTHER', 商品コード='OLD-A', 単価1='500', 単価2='1', 削除フラグ='0'),
            dict(台帳コード='L6', 顧客コード='C-OPEN', 商品コード='OLD-B', 単価1='300', 単価2='70', 削除フラグ='0'),
            dict(台帳コード='L7', 顧客コード='C-OPEN', 商品コード='OLD-C', 単価1='450', 単価2='90', 削除フラグ='0'),
            dict(台帳コード='L8', 顧客コード='C-OPEN', 商品コード='OLD-D', 単価1='100', 単価2='40', 削除フラグ='0'),
            dict(台帳コード='L9', 顧客コード='C-OPEN', 商品コード='OLD-D', 単価1='250', 単価2='55', 削除フラグ='0'),
            dict(台帳コード='L10', 顧客コード='C-OPEN', 商品コード='OLD-E', 単価1='777', 単価2='12', 削除フラグ='0'),
        ])

    def tearDown(self):
        self.f.tearDown()

    def _body(self, **extra):
        body = dict(
            action='cleaning_fees_import_preview', customer_id=1,
            file=_b64(self.ledger), filename='dbo_M_顧客台帳.csv',
        )
        body.update(extra)
        return body

    def _map_counts(self):
        uri = self.rental.resolve().as_uri() + '?mode=ro'
        con = sqlite3.connect(uri, uri=True)
        try:
            customers = con.execute('SELECT COUNT(*) FROM legacy_import_customer_map').fetchone()[0]
            products = con.execute('SELECT COUNT(*) FROM legacy_idcode_product_map').fetchone()[0]
            return customers, products
        finally:
            con.close()

    def test_matches_lease_cl_cleaning_and_skips_rental(self):
        before_changes = self.c.total_changes
        before_history = [row['id'] for row in fees.list_history(self.c, 1)]
        before_rental = self.rental.read_bytes()
        before_stock = self.path.read_bytes()
        before_maps = self._map_counts()
        result = w.save(self.c, self.path, self._body(), self.owner)
        self.assertFalse(result['needs_customer_code'])
        self.assertEqual(result['old_customer_code'], 'C-OPEN')
        self.assertEqual([row['code'] for row in result['old_customer_codes']], ['C-OPEN', 'OTHER'])
        by_id = {row['uniform_id']: row for row in result['rows']}
        self.assertNotIn('u-15', by_id)
        self.assertTrue(all(row['service_type'] in fees.FEE_SERVICE_TYPES for row in result['rows']))
        self.assertEqual(by_id['u-10']['status'], 'new')
        self.assertTrue(by_id['u-10']['initial_checked'])
        self.assertEqual(by_id['u-10']['unit_price'], 300)
        self.assertEqual(by_id['u-10']['factory_price'], 80)
        self.assertEqual(by_id['u-10']['current_fee'], None)
        self.assertEqual(by_id['u-11']['status'], 'same')
        self.assertFalse(by_id['u-11']['initial_checked'])
        self.assertEqual(by_id['u-11']['unit_price'], 300)
        self.assertEqual(by_id['u-12']['status'], 'update')
        self.assertFalse(by_id['u-12']['initial_checked'])
        self.assertEqual(by_id['u-12']['unit_price'], 450)
        self.assertEqual(by_id['u-12']['current_fee'], 100)
        self.assertEqual(by_id['u-14']['status'], 'conflict')
        self.assertFalse(by_id['u-14']['initial_checked'])
        self.assertIsNone(by_id['u-14']['unit_price'])
        self.assertEqual([item['unit_price'] for item in by_id['u-14']['candidates']], [100, 250])
        self.assertEqual(by_id['u-13']['status'], 'unmatched')
        self.assertFalse(by_id['u-13']['initial_checked'])
        self.assertEqual([row['old_product_code'] for row in result['unmatched_products']], ['OLD-E'])
        self.assertNotIn(500, [row.get('unit_price') for row in result['rows']])
        self.assertNotIn(9999, [item['unit_price'] for row in result['rows'] for item in row['candidates']])
        stored = registry.library(self.c, w.read_config(self.c, 1))['draft']
        lease = stored['departments'][0]['contracts'][0]['uniforms'][0]
        self.assertNotIn('cleaning_fee', lease)
        self.assertEqual([row['id'] for row in fees.list_history(self.c, 1)], before_history)
        self.assertEqual(self.c.total_changes, before_changes)
        self.assertEqual(self.rental.read_bytes(), before_rental)
        self.assertEqual(self.path.read_bytes(), before_stock)
        self.assertEqual(self._map_counts(), before_maps)

    def test_manual_customer_code_product_and_screen_fee(self):
        with closing(sqlite3.connect(self.path)) as stock:
            stock.execute("UPDATE customers SET office_code='C2' WHERE id=1")
            stock.commit()
        with closing(sqlite3.connect(self.rental)) as rental:
            rental.execute("DELETE FROM legacy_import_customer_map")
            rental.execute(
                "INSERT INTO legacy_import_customer_map VALUES('C1',1,'','2026-01-01')"
            )
            rental.execute("DELETE FROM legacy_idcode_product_map WHERE old_product_code='OLD-A'")
            rental.commit()
        ambiguous = _csv([
            dict(台帳コード='1', 顧客コード='C1', 商品コード='OLD-B', 単価1='300', 単価2='1', 削除フラグ='0'),
            dict(台帳コード='2', 顧客コード='C2', 商品コード='OLD-A', 単価1='180', 単価2='20', 削除フラグ='0'),
        ])
        pending = w.save(self.c, self.path, dict(
            action='cleaning_fees_import_preview', customer_id=1,
            file=_b64(ambiguous), filename='ledger.csv',
        ), self.owner)
        self.assertTrue(pending['needs_customer_code'])
        self.assertEqual(pending['rows'], [])
        self.assertEqual(pending['suggested_customer_codes'], ['C1', 'C2'])
        chosen = w.save(self.c, self.path, dict(
            action='cleaning_fees_import_preview', customer_id=1,
            file=_b64(ambiguous), filename='ledger.csv', old_customer_code='C2',
            product_map={'OLD-A': 10},
            current_fees={'dep1|con-lease|u-10': 180},
        ), self.owner)
        self.assertEqual(chosen['old_customer_code'], 'C2')
        self.assertEqual(pending['ledger_items'], [])
        self.assertEqual(
            [(item['old_product_code'], item['price1'], item['old_product_name']) for item in chosen['ledger_items']],
            [('OLD-A', 180, '')],
        )
        row = next(item for item in chosen['rows'] if item['uniform_id'] == 'u-10')
        self.assertEqual(row['status'], 'same')
        self.assertEqual(row['unit_price'], 180)
        self.assertFalse(row['initial_checked'])
        with self.assertRaises(ValueError):
            w.save(self.c, self.path, dict(
                action='cleaning_fees_import_preview', customer_id=1,
                file=_b64(ambiguous), filename='ledger.csv', old_customer_code='NOPE',
            ), self.owner)
        with self.assertRaises(ValueError):
            w.save(self.c, self.path, dict(
                action='cleaning_fees_import_preview', customer_id=1,
                file=_b64(self.ledger), filename='ledger.csv',
                product_map={'OLD-E': 15},
            ), self.owner)
        moved = w.save(self.c, self.path, self._body(old_customer_code='C-OPEN', product_map={'OLD-E': 13}), self.owner)
        target = next(item for item in moved['rows'] if item['uniform_id'] == 'u-13')
        self.assertEqual(target['status'], 'new')
        self.assertEqual(target['unit_price'], 777)
        self.assertNotIn('OLD-E', [row['old_product_code'] for row in moved['unmatched_products']])

    def test_ledger_items_names_exclusions_and_no_writes(self):
        products = '\n'.join([
            '商品コード,商品名,削除フラグ',
            'OLD-A,ワイシャツ,0',
            'OLD-B,ズボン,0',
            'OLD-D,スカート,0',
            'OLD-E,貸与品,1',
            'OLD-Z,未出,0',
        ]) + '\n'
        before_changes = self.c.total_changes
        before_history = [row['id'] for row in fees.list_history(self.c, 1)]
        before_rental = self.rental.read_bytes()
        before_stock = self.path.read_bytes()
        before_maps = self._map_counts()
        result = w.save(self.c, self.path, self._body(
            product_file=_b64(products), product_filename='dbo_M_商品マスタ.csv',
        ), self.owner)
        pairs = [(item['old_product_code'], item['price1']) for item in result['ledger_items']]
        self.assertEqual(pairs, [
            ('OLD-A', 300), ('OLD-B', 300), ('OLD-C', 450),
            ('OLD-D', 100), ('OLD-D', 250), ('OLD-E', 777),
        ])
        by_key = {(item['old_product_code'], item['price1']): item for item in result['ledger_items']}
        self.assertEqual(by_key[('OLD-A', 300)]['old_product_name'], 'ワイシャツ')
        self.assertEqual(by_key[('OLD-A', 300)]['price2'], 80)
        self.assertEqual(by_key[('OLD-A', 300)]['台帳コード'], 'L1')
        self.assertEqual(by_key[('OLD-B', 300)]['old_product_name'], 'ズボン')
        self.assertEqual(by_key[('OLD-B', 300)]['price2'], 70)
        self.assertEqual(by_key[('OLD-C', 450)]['old_product_name'], '')
        self.assertEqual(by_key[('OLD-C', 450)]['price2'], 90)
        self.assertEqual(by_key[('OLD-D', 100)]['old_product_name'], 'スカート')
        self.assertEqual(by_key[('OLD-D', 100)]['price2'], 40)
        self.assertEqual(by_key[('OLD-D', 250)]['price2'], 55)
        self.assertEqual(by_key[('OLD-E', 777)]['old_product_name'], '')
        self.assertNotIn(500, [item['price1'] for item in result['ledger_items']])
        self.assertNotIn(9999, [item['price1'] for item in result['ledger_items']])
        bare = w.save(self.c, self.path, self._body(), self.owner)
        self.assertEqual(
            [(item['old_product_code'], item['price1'], item['price2']) for item in bare['ledger_items']],
            [(item['old_product_code'], item['price1'], item['price2']) for item in result['ledger_items']],
        )
        self.assertTrue(all(item['old_product_name'] == '' for item in bare['ledger_items']))
        stored = registry.library(self.c, w.read_config(self.c, 1))['draft']
        lease = stored['departments'][0]['contracts'][0]['uniforms'][0]
        self.assertNotIn('cleaning_fee', lease)
        self.assertEqual([row['id'] for row in fees.list_history(self.c, 1)], before_history)
        self.assertEqual(self.c.total_changes, before_changes)
        self.assertEqual(self.rental.read_bytes(), before_rental)
        self.assertEqual(self.path.read_bytes(), before_stock)
        self.assertEqual(self._map_counts(), before_maps)

    def test_non_admin_is_forbidden(self):
        sales = dict(id=2, role='sales', manage=0, must_change=0, name='担当', login='s@example.test')
        manager = dict(id=2, role='sales', manage=1, must_change=0, name='管理', login='m@example.test')
        with self.assertRaises(PermissionError):
            w.save(self.c, self.path, self._body(), sales)
        preview = w.save(self.c, self.path, self._body(), manager)
        self.assertEqual(preview['old_customer_code'], 'C-OPEN')

    def test_screen_hooks_and_syntax(self):
        js = (ROOT / 'request-web.js').read_text(encoding='utf-8')
        html = (ROOT / 'request-web.html').read_text(encoding='utf-8')
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn('顧客台帳カンペ', js)
        self.assertIn('cleaning-fee-cheatsheet', js)
        self.assertIn('一覧を表示', js)
        self.assertIn('cleaning_fees_import_preview', js)
        self.assertIn('cheatBtn.hidden=!admin', js)
        self.assertNotIn('チェックした行を入力欄に反映', js)
        self.assertNotIn('cleaning-fee-import-dialog', js)
        self.assertIn('20261213_cleaning_fee_ledger_cheatsheet', server)
        self.assertNotIn('cleaning-fee-cheatsheet-open', html)
        self.assertNotIn('20261213_cleaning_fee_ledger_cheatsheet', html)
        subprocess.run(['node', '--check', str(ROOT / 'request-web.js')], check=True)
        start = js.index('function cleaningFeeCheatsheetVisible')
        end = js.index('function toggleCleaningFeeCheatsheet')
        script = js[start:end] + r'''
const items=[
  {old_product_code:'OLD-A', old_product_name:'ワイシャツ', price1:300, price2:80},
  {old_product_code:'10', old_product_name:'ズボン', price1:100, price2:[40,55]}
];
const all=cleaningFeeCheatsheetVisible(items,'');
if(all.length!==2) process.exit(2);
const byCode=cleaningFeeCheatsheetVisible(items,'old-a');
if(byCode.length!==1||byCode[0].old_product_code!=='OLD-A') process.exit(3);
const byName=cleaningFeeCheatsheetVisible(items,' ズボン ');
if(byName.length!==1||byName[0].old_product_code!=='10') process.exit(4);
if(cleaningFeeCheatsheetVisible(items,'ない').length) process.exit(5);
if(cleaningFeeCheatsheetPrice2Text('')!=='') process.exit(6);
if(cleaningFeeCheatsheetPrice2Text(null)!=='') process.exit(7);
if(cleaningFeeCheatsheetPrice2Text(80)!=='80円') process.exit(8);
if(cleaningFeeCheatsheetPrice2Text([40,55])!=='40円 / 55円') process.exit(9);
process.stdout.write('ok');
'''
        result = subprocess.run(['node', '-e', script], check=True, capture_output=True, text=True)
        self.assertEqual(result.stdout.strip(), 'ok')


class CleaningFeeImportHttpTest(unittest.TestCase):
    def setUp(self):
        import test_rental_http as rental_http
        self.http = rental_http.RentalHTTPTest()
        self.http.setUp()

    def tearDown(self):
        self.http.tearDown()

    def test_sales_is_403_and_owner_preview_does_not_write(self):
        before = self.http.rental.read_bytes()
        sales, sales_body = self.http.request(
            '/api/web-request/settings', 'sales',
            dict(action='cleaning_fees_import_preview', customer_id=1, file=_b64(_csv([
                dict(台帳コード='L', 顧客コード='C', 商品コード='P', 単価1='100', 単価2='10', 削除フラグ='0'),
            ])), filename='ledger.csv'),
            origin=self.http.url,
        )
        self.assertEqual(sales, 403, sales_body)
        self.assertIn('管理者', json.loads(sales_body)['error'])
        code, body = self.http.request(
            '/api/web-request/settings', 'owner',
            dict(action='cleaning_fees_import_preview', customer_id=1),
            origin=self.http.url,
        )
        self.assertEqual(code, 400, body)
        ok, raw = self.http.request(
            '/api/web-request/settings', 'owner',
            dict(action='cleaning_fees_import_preview', customer_id=1, file=_b64(_csv([
                dict(台帳コード='L', 顧客コード='C', 商品コード='P', 単価1='100', 単価2='10', 削除フラグ='0'),
            ])), filename='ledger.csv'),
            origin=self.http.url,
        )
        self.assertEqual(ok, 200, raw)
        payload = json.loads(raw)
        self.assertTrue(payload['needs_customer_code'])
        self.assertEqual(payload['rows'], [])
        self.assertEqual(payload['ledger_items'], [])
        named, named_raw = self.http.request(
            '/api/web-request/settings', 'owner',
            dict(action='cleaning_fees_import_preview', customer_id=1, old_customer_code='C', file=_b64(_csv([
                dict(台帳コード='L', 顧客コード='C', 商品コード='P', 単価1='100', 単価2='10', 削除フラグ='0'),
                dict(台帳コード='Z', 顧客コード='C', 商品コード='P', 単価1='0', 単価2='9', 削除フラグ='0'),
                dict(台帳コード='D', 顧客コード='C', 商品コード='Q', 単価1='200', 単価2='1', 削除フラグ='1'),
            ])), filename='dbo_M_顧客台帳.csv', product_file=_b64('商品コード,商品名\nP,作業着\n'), product_filename='dbo_M_商品マスタ.csv'),
            origin=self.http.url,
        )
        self.assertEqual(named, 200, named_raw)
        item = json.loads(named_raw)['ledger_items']
        self.assertEqual(len(item), 1)
        self.assertEqual(item[0]['old_product_code'], 'P')
        self.assertEqual(item[0]['old_product_name'], '作業着')
        self.assertEqual(item[0]['price1'], 100)
        self.assertEqual(item[0]['price2'], 10)
        self.assertEqual(self.http.rental.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
