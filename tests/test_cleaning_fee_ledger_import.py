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
        self.assertIn('顧客台帳から料金を取り込む', js)
        self.assertIn('cleaning_fees_import_preview', js)
        self.assertIn('チェックした行を入力欄に反映', js)
        self.assertIn('importBtn.hidden=!admin', js)
        self.assertIn('20261212_cleaning_fee_ledger_import', server)
        self.assertNotIn('cleaning-fee-import-open', html)
        self.assertNotIn('20261212_cleaning_fee_ledger_import', html)
        subprocess.run(['node', '--check', str(ROOT / 'request-web.js')], check=True)
        start = js.index('function cleaningFeeImportInitialChecked')
        end = js.index('function openCleaningFeeImport')
        script = js[start:end] + r'''
const draft={departments:[{id:'d',contracts:[
  {id:'lease',service_type:'リース',uniforms:[{id:'u-new'},{id:'u-upd',cleaning_fee:100}]},
  {id:'rent',service_type:'レンタル',uniforms:[{id:'u-rent',cleaning_fee:999}]}
]}]};
if(!cleaningFeeImportInitialChecked('new')) process.exit(2);
for (const status of ['update','same','conflict','unmatched']) {
  if (cleaningFeeImportInitialChecked(status)) process.exit(3);
}
if (!cleaningFeeImportRowEnabled('update', null)) process.exit(4);
if (cleaningFeeImportRowEnabled('conflict', '')) process.exit(5);
if (!cleaningFeeImportRowEnabled('conflict', '250')) process.exit(6);
if (cleaningFeeImportRowEnabled('unmatched', '10')) process.exit(7);
const applied = applyCleaningFeePreviewRows(draft, [
  {department_id:'d', contract_id:'lease', uniform_id:'u-new', unit_price:300},
  {department_id:'d', contract_id:'lease', uniform_id:'u-upd', unit_price:450},
  {department_id:'d', contract_id:'rent', uniform_id:'u-rent', unit_price:777}
]);
if (applied.join(',') !== 'u-new,u-upd') process.exit(8);
if (draft.departments[0].contracts[0].uniforms[0].cleaning_fee !== 300) process.exit(9);
if (draft.departments[0].contracts[0].uniforms[1].cleaning_fee !== 450) process.exit(10);
if (draft.departments[0].contracts[1].uniforms[0].cleaning_fee !== 999) process.exit(11);
if (applyCleaningFeePreviewRows(draft, [{department_id:'d', contract_id:'lease', uniform_id:'u-new', unit_price:0}]).length) process.exit(12);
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
        self.assertEqual(self.http.rental.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
