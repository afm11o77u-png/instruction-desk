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
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import test_web_request_settings as fixture
import web_request_cleaning_fees as fees
import web_request_department_registry as registry
import web_requests as w
from rental_management import idcode_import as idcode

ROOT = Path(__file__).resolve().parents[1]
LEDGER_HEADER = '台帳コード,顧客コード,商品コード,単価1,単価2,削除フラグ'


def _ensure_jsdom() -> None:
    check = subprocess.run(
        ['node', '-e', "require('jsdom')"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if check.returncode == 0:
        return
    install = subprocess.run(
        ['npm', 'install', '--no-save', 'jsdom@24'],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if install.returncode != 0:
        raise RuntimeError('jsdom を入れられませんでした:\n' + install.stdout + install.stderr)


def _b64(text, encoding='utf-8'):
    return base64.b64encode(text.encode(encoding)).decode('ascii')


def _csv(rows):
    lines = [LEDGER_HEADER]
    for row in rows:
        lines.append(','.join(str(row.get(name, '')) for name in LEDGER_HEADER.split(',')))
    return '\n'.join(lines) + '\n'


def _repeat_until(header, line, min_bytes, limit=19_000):
    """1セルは csv の既定上限より短く、行数は取込上限より少なくしてファイル全体を大きくする。"""
    size = len(line.encode('utf-8'))
    count = max(1, (min_bytes + size - 1) // size)
    if count > limit:
        raise AssertionError('1行が短すぎて、行数上限の中で必要な容量に届きません。')
    return header + (line * count)


def _padded_ledger(min_bytes):
    line = 'L,C,P,100,10,0,' + ('x' * 2000) + '\n'
    return _repeat_until(LEDGER_HEADER + ',余白\n', line, min_bytes)


def _padded_product(min_bytes):
    line = 'P,作業着,' + ('x' * 2000) + '\n'
    return _repeat_until('商品コード,商品名,余白\n', line, min_bytes)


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

    def _alias_ledger(self, kind, price1='240', price2='15'):
        """見出しが 単価_1 / 単価_2 のダミー台帳。単価_3 は読まない。"""
        header = ['台帳コード', '顧客コード', '商品コード', '単価_1', '単価_2', '単価_3', '削除フラグ']
        row = ['L1', 'C1', 'P1', price1, price2, '9', '0']
        if kind == 'xlsx':
            from openpyxl import Workbook
            book = Workbook()
            sheet = book.active
            sheet.title = 'dbo_M_顧客台帳'
            sheet.append(header)
            sheet.append(['L1', 'C1', 'P1', int(price1), int(price2), 9, 0])
            buf = io.BytesIO()
            book.save(buf)
            return base64.b64encode(buf.getvalue()).decode('ascii'), 'dbo_M_顧客台帳.xlsx'
        delimiter = '\t' if kind == 'tsv' else ','
        text = delimiter.join(header) + '\n' + delimiter.join(row) + '\n'
        filename = 'dbo_M_顧客台帳.tsv' if kind == 'tsv' else 'dbo_M_顧客台帳.csv'
        return _b64(text), filename

    def test_underscore_price_columns_feed_cheatsheet(self):
        for kind in ('csv', 'tsv', 'xlsx'):
            raw, filename = self._alias_ledger(kind)
            _blob, ledger = idcode.parse_customer_ledger(raw, filename)
            items = idcode.fee_ledger_items(ledger, 'C1', {'names': {'P1': 'ワイシャツ'}, 'deleted': 0})
            self.assertEqual(
                [(row['old_product_code'], row['old_product_name'], row['price1'], row['price2'], row['台帳コード']) for row in items],
                [('P1', 'ワイシャツ', 240, 15, 'L1')],
                kind,
            )
            self.assertEqual(set(idcode.fee_price_index(ledger, 'C1')['P1']), {240}, kind)

    def test_canonical_price_columns_win_when_alias_is_also_present(self):
        both_orders = (
            '台帳コード,顧客コード,商品コード,単価_1,単価1,単価_2,単価2,削除フラグ\nL1,C1,P1,999,240,888,15,0\n',
            '台帳コード,顧客コード,商品コード,単価1,単価_1,単価2,単価_2,削除フラグ\nL1,C1,P1,240,999,15,888,0\n',
            '台帳コード,顧客コード,商品コード,単価1,単価_1,単価2,単価_2,削除フラグ\nL1,C1,P1,,999,,888,0\n',
        )
        expected = ((240, 15), (240, 15), (None, None))
        for text, prices in zip(both_orders, expected):
            ledger = self._index(text)
            entry = ledger['by_pair'][('C1', 'P1')]
            self.assertEqual((entry['unit_price1'], entry['unit_price2']), prices)
        missing = '台帳コード,顧客コード,商品コード,単価_1,削除フラグ\nL1,C1,P1,240,0\n'
        with self.assertRaises(ValueError) as ctx:
            idcode.parse_customer_ledger(_b64(missing), 'dbo_M_顧客台帳.csv')
        self.assertIn('単価2', str(ctx.exception))

    def test_all_codes_keeps_positive_prices_and_customer_code(self):
        text = _csv([
            dict(台帳コード='1', 顧客コード='C10', 商品コード='B', 単価1='30', 単価2='3', 削除フラグ='0'),
            dict(台帳コード='2', 顧客コード='C2', 商品コード='A', 単価1='20', 単価2='2', 削除フラグ='0'),
            dict(台帳コード='3', 顧客コード='C2', 商品コード='A', 単価1='5', 単価2='1', 削除フラグ='0'),
            dict(台帳コード='4', 顧客コード='C2', 商品コード='A', 単価1='0', 単価2='9', 削除フラグ='0'),
            dict(台帳コード='5', 顧客コード='C2', 商品コード='A', 単価1='', 単価2='9', 削除フラグ='0'),
            dict(台帳コード='6', 顧客コード='C2', 商品コード='', 単価1='40', 単価2='1', 削除フラグ='0'),
            dict(台帳コード='7', 顧客コード='', 商品コード='A', 単価1='40', 単価2='1', 削除フラグ='0'),
            dict(台帳コード='8', 顧客コード='C2', 商品コード='Z', 単価1='99', 単価2='1', 削除フラグ='1'),
            dict(台帳コード='9', 顧客コード='C10', 商品コード='B', 単価1='30', 単価2='4', 削除フラグ='0'),
            dict(台帳コード='10', 顧客コード='C2', 商品コード='10', 単価1='8', 単価2='', 削除フラグ='0'),
            dict(台帳コード='11', 顧客コード='C2', 商品コード='Q', 単価1='1.5', 単価2='1', 削除フラグ='0'),
            dict(台帳コード='12', 顧客コード='C3', 商品コード='B', 単価1='0', 単価2='1', 削除フラグ='0'),
            dict(台帳コード='13', 顧客コード='C3', 商品コード='B', 単価1='30', 単価2='1', 削除フラグ='1'),
            dict(台帳コード='14', 顧客コード='C2', 商品コード='B', 単価1='30', 単価2='9', 削除フラグ='0'),
            dict(台帳コード='15', 顧客コード='c2', 商品コード='B', 単価1='30', 単価2='8', 削除フラグ='0'),
        ])
        ledger = self._index(text)
        self.assertEqual(ledger['deleted'], 2)
        self.assertEqual(idcode.fee_ledger_items(ledger, '', None), [])
        items = idcode.fee_ledger_items(
            ledger, '', {'names': {'A': 'ワイシャツ', 'B': 'ズボン'}, 'deleted': 0},
            all_codes=True, location_names={'c2': '二番'},
        )
        self.assertEqual(
            [(row['old_product_code'], row['price1'], row['price2'], row['old_product_name'],
              tuple((loc['code'], loc['name']) for loc in row['locations'])) for row in items],
            [
                ('10', 8, '', '', (('C2', '二番'),)),
                ('A', 5, 1, 'ワイシャツ', (('C2', '二番'),)),
                ('A', 20, 2, 'ワイシャツ', (('C2', '二番'),)),
                ('B', 30, [3, 4, 9, 8], 'ズボン', (('C2', '二番'), ('C10', ''))),
            ],
        )
        self.assertEqual(items[3]['台帳コード'], '1（4件）')
        self.assertNotIn('C3', [loc['code'] for row in items for loc in row['locations']])
        self.assertNotIn(99, [row['price1'] for row in items])
        self.assertNotIn(0, [row['price1'] for row in items])
        self.assertNotIn('old_customer_code', items[0])
        one = idcode.fee_ledger_items(ledger, 'C2', None)
        self.assertEqual(
            [(row['old_customer_code'], row['old_product_code'], row['price1']) for row in one],
            [('C2', '10', 8), ('C2', 'A', 5), ('C2', 'A', 20), ('C2', 'B', 30)],
        )
        self.assertTrue(all('locations' not in row for row in one))
        alias = '台帳コード,顧客コード,商品コード,単価_1,単価_2,削除フラグ\nL1,C2,P,10,1,0\nL2,C10,P,20,2,0\nL3,C2,P,0,9,0\n'
        _blob, alias_ledger = idcode.parse_customer_ledger(_b64(alias), 'dbo_M_顧客台帳.csv')
        alias_items = idcode.fee_ledger_items(alias_ledger, '', None, all_codes=True)
        self.assertEqual(
            [(row['old_product_code'], row['price1'], row['price2'], tuple(loc['code'] for loc in row['locations'])) for row in alias_items],
            [('P', 10, 1, ('C2',)), ('P', 20, 2, ('C10',))],
        )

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

    def test_accepts_csv_larger_than_old_8mb_file_cap(self):
        text = _padded_ledger(9_000_000)
        encoded = _b64(text)
        self.assertGreater(len(text.encode('utf-8')), 8_000_000)
        self.assertGreater(len(encoded), 11_000_000)
        self.assertLess(len(text.encode('utf-8')), idcode.MASTER_FILE_MAX_BYTES)
        _blob, ledger = idcode.parse_customer_ledger(encoded, 'dbo_M_顧客台帳.csv')
        items = idcode.fee_ledger_items(ledger, 'C', None)
        self.assertEqual([(row['old_product_code'], row['price1'], row['price2']) for row in items], [('P', 100, 10)])
        product = _padded_product(9_000_000)
        _blob, info = idcode.parse_product_master(_b64(product), 'dbo_M_商品マスタ.csv')
        self.assertEqual(info['names'].get('P'), '作業着')
        _blob, info = idcode.parse_product_master(_b64(product.replace(',', '\t')), 'dbo_M_商品マスタ.tsv')
        self.assertEqual(info['names'].get('P'), '作業着')

    def test_rejects_file_over_15mb_with_japanese_message(self):
        raw = base64.b64encode(b'x' * (idcode.MASTER_FILE_MAX_BYTES + 1)).decode('ascii')
        self.assertLessEqual(len(raw), idcode.master_upload_text_limit())
        cases = (
            (idcode.parse_customer_ledger, 'dbo_M_顧客台帳.csv', '顧客台帳'),
            (idcode.parse_product_master, 'dbo_M_商品マスタ.csv', '商品マスタ'),
            (idcode.parse_product_master, 'dbo_M_商品マスタ.tsv', '商品マスタ'),
        )
        for parse, filename, label in cases:
            with self.assertRaises(ValueError) as ctx:
                parse(raw, filename)
            self.assertIn(label, str(ctx.exception))
            self.assertIn('15MB', str(ctx.exception))
        with self.assertRaises(ValueError) as broken:
            idcode.parse_customer_ledger('!!!', 'dbo_M_顧客台帳.csv')
        self.assertIn('形式', str(broken.exception))
        self.assertNotIn('15MB', str(broken.exception))

    def test_request_limit_fits_two_15mb_files(self):
        import server
        from rental_management import legacy_import as legacy
        limit = server.web_request_body_limit()
        two = int(2 * idcode.MASTER_FILE_MAX_BYTES * 4 / 3) + 500_000
        self.assertEqual(legacy.MAX_BYTES, 8_000_000)
        self.assertEqual(idcode.MASTER_FILE_MAX_BYTES, 15_000_000)
        self.assertGreaterEqual(limit, 45_000_000)
        self.assertGreaterEqual(limit, idcode.MAX_REQUEST_BYTES)
        self.assertGreaterEqual(limit, two)
        self.assertGreater(two, 12_000_000)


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

    def test_underscore_price_columns_preview_csv_tsv_xlsx(self):
        header = ['台帳コード', '顧客コード', '商品コード', '単価_1', '単価_2', '単価_3', '削除フラグ']
        for kind in ('csv', 'tsv', 'xlsx'):
            if kind == 'xlsx':
                from openpyxl import Workbook
                book = Workbook()
                sheet = book.active
                sheet.title = 'dbo_M_顧客台帳'
                sheet.append(header)
                sheet.append(['L1', 'C-OPEN', 'OLD-A', 300, 80, 9, 0])
                buf = io.BytesIO()
                book.save(buf)
                raw = base64.b64encode(buf.getvalue()).decode('ascii')
                filename = 'dbo_M_顧客台帳.xlsx'
            else:
                delimiter = '\t' if kind == 'tsv' else ','
                cells = ['L1', 'C-OPEN', 'OLD-A', '300', '80', '9', '0']
                text = delimiter.join(header) + '\n' + delimiter.join(cells) + '\n'
                raw = _b64(text)
                filename = 'dbo_M_顧客台帳.tsv' if kind == 'tsv' else 'dbo_M_顧客台帳.csv'
            result = w.save(self.c, self.path, dict(
                action='cleaning_fees_import_preview', customer_id=1,
                file=raw, filename=filename,
            ), self.owner)
            self.assertEqual(
                [(item['old_product_code'], item['price1'], item['price2']) for item in result['ledger_items']],
                [('OLD-A', 300, 80)],
                kind,
            )
            row = next(item for item in result['rows'] if item['uniform_id'] == 'u-10')
            self.assertEqual(row['unit_price'], 300, kind)
            self.assertEqual(row['factory_price'], 80, kind)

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

    def test_location_names_prefer_map_then_office_code(self):
        names = fees.location_name_index(
            [
                dict(id=1, name='顧客A', office_code='OFF-A'),
                dict(id=2, name='顧客B', office_code='C10'),
                dict(id=True, name='無視', office_code='NO'),
            ],
            [
                dict(old_code='C-OPEN', customer_id=1, site_id='site-1'),
                dict(old_code='MAP-ONLY', customer_id=2, site_id=''),
            ],
            [
                dict(id='site-1', kind='site', name='札幌店', office_code='C2'),
                dict(id='co', kind='company', name='本社', office_code='HQ'),
            ],
        )
        self.assertEqual(names['c-open'], '札幌店')
        self.assertEqual(names['map-only'], '顧客B')
        self.assertEqual(names['c2'], '札幌店')
        self.assertEqual(names['c10'], '顧客B')
        self.assertEqual(names['hq'], '本社')
        self.assertEqual(names['off-a'], '顧客A')
        self.assertNotIn('no', names)

    def test_all_codes_preview_lists_every_customer_without_writes(self):
        with closing(sqlite3.connect(self.path)) as stock:
            stock.execute("UPDATE customers SET office_code='OTHER' WHERE id=2")
            stock.commit()
        before_changes = self.c.total_changes
        before_history = [row['id'] for row in fees.list_history(self.c, 1)]
        before_rental = self.rental.read_bytes()
        before_stock = self.path.read_bytes()
        before_maps = self._map_counts()
        result = w.save(self.c, self.path, self._body(all_codes=True), self.owner)
        self.assertFalse(result['needs_customer_code'])
        self.assertEqual(result['old_customer_code'], 'C-OPEN')
        self.assertTrue(result['rows'])
        self.assertNotIn(500, [row.get('unit_price') for row in result['rows']])
        pairs = [
            (item['old_product_code'], item['price1'], tuple((loc['code'], loc['name']) for loc in item['locations']))
            for item in result['ledger_items']
        ]
        self.assertEqual(pairs, [
            ('OLD-A', 300, (('C-OPEN', '顧客A'),)),
            ('OLD-A', 500, (('OTHER', '顧客B'),)),
            ('OLD-B', 300, (('C-OPEN', '顧客A'),)),
            ('OLD-C', 450, (('C-OPEN', '顧客A'),)),
            ('OLD-D', 100, (('C-OPEN', '顧客A'),)),
            ('OLD-D', 250, (('C-OPEN', '顧客A'),)),
            ('OLD-E', 777, (('C-OPEN', '顧客A'),)),
        ])
        self.assertNotIn(0, [item['price1'] for item in result['ledger_items']])
        self.assertNotIn(9999, [item['price1'] for item in result['ledger_items']])
        self.assertNotIn('旧顧客コードを選んでください。', result['message'])
        chosen = w.save(self.c, self.path, self._body(all_codes=True, old_customer_code='C-OPEN'), self.owner)
        self.assertTrue(all(item['old_customer_code'] == 'C-OPEN' for item in chosen['ledger_items']))
        self.assertNotIn(500, [item['price1'] for item in chosen['ledger_items']])
        ambiguous = _csv([
            dict(台帳コード='1', 顧客コード='C1', 商品コード='OLD-B', 単価1='300', 単価2='1', 削除フラグ='0'),
            dict(台帳コード='2', 顧客コード='C2', 商品コード='OLD-A', 単価1='180', 単価2='20', 削除フラグ='0'),
            dict(台帳コード='3', 顧客コード='C2', 商品コード='OLD-A', 単価1='0', 単価2='9', 削除フラグ='0'),
            dict(台帳コード='4', 顧客コード='C2', 商品コード='OLD-A', 単価1='', 単価2='8', 削除フラグ='0'),
            dict(台帳コード='5', 顧客コード='C1', 商品コード='GONE', 単価1='50', 単価2='1', 削除フラグ='1'),
        ])
        pending = w.save(self.c, self.path, dict(
            action='cleaning_fees_import_preview', customer_id=1, all_codes=True,
            file=_b64(ambiguous), filename='ledger.csv',
        ), self.owner)
        self.assertTrue(pending['needs_customer_code'])
        self.assertEqual(pending['rows'], [])
        self.assertEqual(pending['message'], '')
        self.assertEqual(
            [(item['old_product_code'], item['price1'], [loc['code'] for loc in item['locations']]) for item in pending['ledger_items']],
            [('OLD-A', 180, ['C2']), ('OLD-B', 300, ['C1'])],
        )
        self.assertTrue(all(loc['name'] == '' for item in pending['ledger_items'] for loc in item['locations']))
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

    def _login_row(self, **fields):
        """session_user と同じく、row_factory=sqlite3.Row で取った行。"""
        conn = sqlite3.connect(':memory:')
        conn.row_factory = sqlite3.Row
        columns = ', '.join('? AS %s' % name for name in fields)
        row = conn.execute('SELECT %s' % columns, tuple(fields.values())).fetchone()
        self.addCleanup(conn.close)
        return row

    def test_import_preview_accepts_sqlite_row_user(self):
        owner = self._login_row(
            id=1, role='owner', manage=0, must_change=0, name='主管理者', login='o@example.test',
        )
        manager = self._login_row(
            id=2, role='sales', manage=1, must_change=0, name='管理者', login='m@example.test',
        )
        sales = self._login_row(
            id=3, role='sales', manage=0, must_change=0, name='担当', login='s@example.test',
        )
        self.assertIsInstance(owner, sqlite3.Row)
        self.assertIsInstance(manager, sqlite3.Row)
        self.assertIsInstance(sales, sqlite3.Row)
        for user in (owner, manager):
            preview = w.save(self.c, self.path, self._body(), user)
            self.assertEqual(preview['old_customer_code'], 'C-OPEN')
            self.assertTrue(preview['ledger_items'])
        with self.assertRaises(PermissionError) as caught:
            w.save(self.c, self.path, self._body(), sales)
        self.assertIn('管理者', str(caught.exception))

    def test_preview_rejects_base64_longer_than_15mb(self):
        huge = 'A' * (idcode.master_upload_text_limit() + 1)
        with self.assertRaises(ValueError) as ledger:
            w.save(self.c, self.path, self._body(file=huge), self.owner)
        self.assertEqual(str(ledger.exception), '顧客台帳は15MB以下のファイルを選んでください。')
        with self.assertRaises(ValueError) as product:
            w.save(
                self.c, self.path,
                self._body(product_file=huge, product_filename='dbo_M_商品マスタ.csv'),
                self.owner,
            )
        self.assertEqual(str(product.exception), '商品マスタは15MB以下のファイルを選んでください。')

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
        self.assertIn('cleaningFeeUploadLimitError', js)
        self.assertIn('encodeCleaningFeeFile', js)
        self.assertIn("cleaningFeeUploadLimitError(ledgerFile,'dbo_M_顧客台帳')", js)
        self.assertIn('15MB以下のファイルを選んでください', js)
        self.assertIn('送信できませんでした。顧客台帳と商品マスタは、それぞれ15MB以下にしてください。', js)
        self.assertNotIn('encodeExcel(ledgerFile)', js)
        self.assertNotIn('encodeExcel(productFile)', js)
        self.assertIn('20261227_contract_diagram_compact', server)
        self.assertIn('def web_request_body_limit()', server)
        self.assertIn('max(45_000_000, rental_idcode.MAX_REQUEST_BYTES)', server)
        settings = server[server.index("if route == '/api/web-request/settings':"):server.index("if route=='/api/name-labels/exe':")]
        self.assertIn('web_request_body_limit()', settings)
        self.assertNotIn('12000000', settings)
        self.assertIn('送信内容が大きすぎます。顧客台帳と商品マスタは、それぞれ15MB以下のファイルを選んでください。', settings)
        self.assertNotIn('cleaning-fee-cheatsheet-open', html)
        self.assertIn('request-web.js?v=20261227_contract_diagram_compact', html)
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
if(cleaningFeeUploadLimitError({size:15000000},'dbo_M_顧客台帳')!=='') process.exit(10);
if(cleaningFeeUploadLimitError({size:15000001},'dbo_M_顧客台帳')!=='dbo_M_顧客台帳は15MB以下のファイルを選んでください。') process.exit(11);
if(cleaningFeeUploadLimitError({size:16000000},'dbo_M_商品マスタ')!=='dbo_M_商品マスタは15MB以下のファイルを選んでください。') process.exit(12);
if(cleaningFeeUploadLimitError(null,'dbo_M_顧客台帳')!=='') process.exit(13);
process.stdout.write('ok');
'''
        result = subprocess.run(['node', '-e', script], check=True, capture_output=True, text=True)
        self.assertEqual(result.stdout.strip(), 'ok')

    def test_cheatsheet_popup_lists_all_codes_without_dirtying_fees(self):
        js = (ROOT / 'request-web.js').read_text(encoding='utf-8')
        css = (ROOT / 'request-web.css').read_text(encoding='utf-8')
        self.assertIn('all_codes:true', js)
        self.assertNotIn('cleaning-fee-cheatsheet-code', js)
        self.assertNotIn('cleaningFeeCheatsheet.items=[]', js)
        self.assertNotIn('0円・空欄・削除行は除いています', js)
        self.assertIn('function bindCleaningFeeCheatsheetDrag', js)
        self.assertIn('document.body.append(panel)', js)
        self.assertIn('if(!cleaningFeeCheatsheetAffectsFeeDraft(e.target))return', js)
        self.assertIn('<th>商品コード</th><th>商品名</th><th>単価1</th><th>単価2</th><th>登録先</th>', js)
        self.assertIn('data-cheatsheet-locations', js)
        handler = js[js.index('function onCleaningFeeCheatsheetLocations'):js.index('function toggleCleaningFeeCheatsheet')]
        self.assertNotIn('touch(', handler)
        self.assertNotIn('pendingEditors', handler)
        table = js[js.index('function renderCompanyFeeTable'):js.index('let cleaningFeeCheatsheet')]
        self.assertNotIn('cleaningFeeCheatsheet.items', table)
        self.assertIn('syncCleaningFeeCheatsheetVisibility()', table)
        tab = js[js.index('function tab('):js.index("window.addEventListener('popstate'")]
        self.assertIn('syncCleaningFeeCheatsheetVisibility()', tab)
        self.assertIn('.cleaning-fee-cheatsheet{position:fixed', css)
        self.assertIn('resize:both', css)
        self.assertNotIn('cleaning-fee-cheatsheet-overlay', css)
        self.assertNotIn('cleaning-fee-cheatsheet-backdrop', css)
        start = js.index('function cleaningFeeCheatsheetVisible')
        end = js.index('function toggleCleaningFeeCheatsheet')
        script = js[start:end] + r'''
const items=[
  {old_customer_code:'C10', old_product_code:'B', old_product_name:'ズボン', price1:30, price2:3},
  {old_customer_code:'C2', old_product_code:'A', old_product_name:'ワイシャツ', price1:5, price2:1}
];
const byCustomer=cleaningFeeCheatsheetVisible(items,'c2');
if(byCustomer.length!==1||byCustomer[0].old_customer_code!=='C2') process.exit(2);
const byProduct=cleaningFeeCheatsheetVisible(items,'b');
if(byProduct.length!==1||byProduct[0].old_product_code!=='B') process.exit(3);
const byName=cleaningFeeCheatsheetVisible(items,'ワイ');
if(byName.length!==1||byName[0].old_product_name!=='ワイシャツ') process.exit(4);
if(cleaningFeeCheatsheetVisible(items,'').length!==2) process.exit(5);
if(cleaningFeeCheatsheetCountLabel(2,2,'')!=='2件') process.exit(6);
if(cleaningFeeCheatsheetCountLabel(1,2,'c2')!=='1 / 2件') process.exit(7);
if(cleaningFeeCheatsheetCountLabel(0,2,'ない')!=='0 / 2件') process.exit(8);
if(!cleaningFeeCheatsheetAllowed('fees', true)) process.exit(9);
if(cleaningFeeCheatsheetAllowed('organization', true)||cleaningFeeCheatsheetAllowed('settings', true)) process.exit(10);
if(cleaningFeeCheatsheetAllowed('fees', false)) process.exit(11);
const inside={id:'cleaning-fee-cheatsheet-filter', closest(sel){return sel==='#cleaning-fee-cheatsheet'?{}:null}};
const file={id:'cleaning-fee-ledger-file', closest(){return null}};
const fee={id:'fee', closest(){return null}};
if(cleaningFeeCheatsheetAffectsFeeDraft(inside)) process.exit(12);
if(cleaningFeeCheatsheetAffectsFeeDraft(file)) process.exit(13);
if(!cleaningFeeCheatsheetAffectsFeeDraft(fee)) process.exit(14);
let touched=0;
const pending=new Set();
function onInput(target){
  if(!cleaningFeeCheatsheetAffectsFeeDraft(target))return;
  touched++;
  pending.add('fee-form');
}
onInput(inside);
onInput(file);
onInput({id:'cleaning-fee-product-file', closest(sel){return sel==='#cleaning-fee-cheatsheet'?{}:null}});
if(touched||pending.size) process.exit(15);
onInput(fee);
if(touched!==1||!pending.has('fee-form')) process.exit(16);
const html=cleaningFeeCheatsheetMarkup();
if(html.indexOf('閉じる')<0||html.indexOf('一覧を表示')<0||html.indexOf('cleaning-fee-cheatsheet-filter')<0) process.exit(17);
if(html.indexOf('<select')>=0||html.indexOf('旧顧客コード')>=0) process.exit(18);
if(cleaningFeeCheatsheetHeadHtml()!=='<tr><th>商品コード</th><th>商品名</th><th>単価1</th><th>単価2</th><th>登録先</th></tr>') process.exit(19);
const grouped=[
  {old_product_code:'A', old_product_name:'ワイシャツ', price1:5, price2:1, locations:[{code:'C2', name:'二番'},{code:'C10', name:''}]},
  {old_product_code:'A', old_product_name:'ワイシャツ', price1:20, price2:2, locations:[{code:'C2', name:'二番'}]},
  {old_product_code:'B', old_product_name:'ズボン', price1:30, price2:3, locations:[{code:'C10', name:'十番'}]}
];
const byCust=cleaningFeeCheatsheetVisible(grouped,'c10');
if(byCust.length!==2||byCust.some(row=>row.old_product_code==='A'&&row.price1===20)) process.exit(20);
const byLocName=cleaningFeeCheatsheetVisible(grouped,'二番');
if(byLocName.length!==2||byLocName[0].price1!==5||byLocName[1].price1!==20) process.exit(21);
if(cleaningFeeCheatsheetLocationButton(grouped[0])!=='確認 (2)') process.exit(22);
if(cleaningFeeCheatsheetLocationButton(grouped[2])!=='確認 (1)') process.exit(23);
if(cleaningFeeCheatsheetVisible(grouped,'十番').length!==1) process.exit(24);
if(cleaningFeeCheatsheetVisible(grouped,'ワイ').length!==2) process.exit(25);
process.stdout.write('ok');
'''
        result = subprocess.run(['node', '-e', script], check=True, capture_output=True, text=True)
        self.assertEqual(result.stdout.strip(), 'ok')

    def test_cheatsheet_popout_window(self):
        js = (ROOT / 'request-web.js').read_text(encoding='utf-8')
        css = (ROOT / 'request-web.css').read_text(encoding='utf-8')
        html = (ROOT / 'request-web.html').read_text(encoding='utf-8')
        section = js[js.index('let cleaningFeeCheatsheet='):js.index('function saveContract(update)')]
        self.assertIn('id="cleaning-fee-cheatsheet-popout"', section)
        self.assertIn('別ウィンドウ', section)
        self.assertLess(section.index('別ウィンドウ'), section.index('id="cleaning-fee-cheatsheet-close"'))
        self.assertIn(
            "window.documentPictureInPicture && typeof window.documentPictureInPicture.requestWindow === 'function'",
            section,
        )
        self.assertIn('requestWindow({width:760,height:560})', section)
        self.assertIn(
            "window.open('', 'cleaning-fee-cheatsheet', 'popup=yes,width=760,height=560,resizable=yes,scrollbars=yes')",
            section,
        )
        self.assertIn("win.addEventListener('pagehide'", section)
        self.assertIn("win.addEventListener('unload'", section)
        self.assertIn('panel.querySelector', section)
        self.assertNotIn("$('#cleaning-fee-cheatsheet", section)
        self.assertNotIn("$('#cleaning-fee-ledger-file'", section)
        self.assertNotIn("$('#cleaning-fee-product-file'", section)
        self.assertNotIn('touch(', section)
        self.assertNotIn('pendingEditors', section)
        self.assertIn('html.cleaning-fee-cheatsheet-host .cleaning-fee-cheatsheet{position:static', css)
        self.assertNotIn('cleaning-fee-cheatsheet-overlay', css)
        self.assertNotIn('cleaning-fee-cheatsheet-backdrop', css)
        self.assertNotIn('cleaning-fee-cheatsheet-popout', html)
        _ensure_jsdom()
        completed = subprocess.run(
            ['node', str(ROOT / 'tests' / 'test_cleaning_fee_cheatsheet_popout.js')],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertIn('ok', completed.stdout)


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

    def _post(self, body, timeout=60):
        data = json.dumps(body).encode()
        headers = {
            'X-Test-Role': 'owner',
            'X-Desk-Request': '1',
            'Origin': self.http.url,
            'Content-Type': 'application/json',
        }
        req = Request(self.http.url + '/api/web-request/settings', data=data, headers=headers)
        try:
            with urlopen(req, timeout=timeout) as response:
                return response.status, response.read(), len(data)
        except HTTPError as error:
            return error.code, error.read(), len(data)

    def test_accepts_payload_over_old_12mb_limit(self):
        import server
        text = _padded_ledger(9_000_000)
        code, raw, size = self._post(dict(
            action='cleaning_fees_import_preview', customer_id=1, old_customer_code='C',
            file=_b64(text), filename='dbo_M_顧客台帳.csv',
        ))
        self.assertGreater(size, 12_000_000)
        self.assertLess(size, server.web_request_body_limit())
        self.assertEqual(code, 200, raw[:300])
        item = json.loads(raw)['ledger_items']
        self.assertEqual(len(item), 1)
        self.assertEqual(item[0]['old_product_code'], 'P')
        self.assertEqual(item[0]['price1'], 100)

    def test_body_over_limit_returns_japanese_error(self):
        import server
        with patch.object(server, 'web_request_body_limit', lambda: 100):
            code, raw, size = self._post(dict(
                action='cleaning_fees_import_preview', customer_id=1,
                file=_b64(_csv([
                    dict(台帳コード='L', 顧客コード='C', 商品コード='P', 単価1='100', 単価2='10', 削除フラグ='0'),
                ])),
                filename='dbo_M_顧客台帳.csv',
            ))
        self.assertGreater(size, 100)
        self.assertEqual(code, 400, raw)
        self.assertIn('それぞれ15MB以下', json.loads(raw)['error'])


if __name__ == '__main__':
    unittest.main()
