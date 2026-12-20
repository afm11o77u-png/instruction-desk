"""識別コード取込プレビューのパース済みキャッシュ（ダミーデータのみ）。"""
from __future__ import annotations

import base64
import csv
import io
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

from rental_management import idcode_import as idcode
from rental_management import legacy_import as legacy
from rental_management import service as r


ID_HEADERS = list(idcode.REQUIRED_HEADERS)
PROD_HEADERS = ['商品コード', '商品名', '削除フラグ']
CONTRACT_HEADERS = ['KID', '契約区分', '削除フラグ']
LEDGER_HEADERS = ['台帳コード', '顧客コード', '商品コード', '単価1', '単価2', '削除フラグ']


def _xlsx(rows, sheet, headers):
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    ws.append(headers)
    for row in rows:
        ws.append([row.get(h, '') for h in headers])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _b64(blob):
    return base64.b64encode(blob).decode()


def _id_row(**kw):
    base = {h: '' for h in ID_HEADERS}
    base.update(kw)
    return base


def _ledger_csv(rows):
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\n')
    writer.writerow(LEDGER_HEADERS)
    for row in rows:
        writer.writerow([row.get(h, '') for h in LEDGER_HEADERS])
    return buf.getvalue().encode('utf-8')


class IdcodePreviewCacheTest(unittest.TestCase):
    def setUp(self):
        idcode.clear_preview_parse_cache()
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        self.backup = Path(self.temp.name) / 'backups'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='会社A', customerCode='A')],
            products=[dict(id=1, code='P1', name='白衣在庫', color='白', sizes=['M', 'L'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='')],
            sites=[],
            presets=[],
            productDisplay={'1': dict(display_name='白衣WEB', photo_version=0)},
        )
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,'契約','個人レンタル','2026-01-01','','',1,NULL,1,?,?,NULL,'レンタル')",
                (now, now),
            )
            cid = c.execute('SELECT id FROM contracts').fetchone()[0]
            c.execute(
                'INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)',
                (cid, 10, 1, 3),
            )
            c.execute(
                "INSERT INTO wearers(customer_id,employee_code,name,status,version,created_at,updated_at,external_key) "
                "VALUES(1,'E1','山田','在籍',1,?,?,?)",
                (now, now, 'oldkid:K1'),
            )
            wid = c.execute('SELECT id FROM wearers').fetchone()[0]
            c.execute('INSERT INTO wearer_contracts VALUES(?,?)', (wid, cid))
            c.commit()
        self.contract_id = cid

    def tearDown(self):
        idcode.clear_preview_parse_cache()
        self.temp.cleanup()

    def _files(self):
        id_blob = _xlsx([
            _id_row(
                MasterCode='MC-CACHE', KID='K1', 商品コード='OP1', サイズ='M',
                台帳コード='LD1', 顧客コード='C1', 登録年月日='2024-01-01', 総丈='78',
            ),
        ], idcode.IDCODE_SHEET, ID_HEADERS)
        product_blob = _xlsx([
            {'商品コード': 'OP1', '商品名': '旧白衣', '削除フラグ': ''},
        ], idcode.PRODUCT_SHEET, PROD_HEADERS)
        contract_blob = _xlsx([
            {'KID': 'K1', '契約区分': 'P', '削除フラグ': ''},
        ], legacy.CONTRACT_SHEET, CONTRACT_HEADERS)
        ledger_blob = _ledger_csv([
            {
                '台帳コード': 'LD1', '顧客コード': 'C1', '商品コード': 'OP1',
                '単価1': '240', '単価2': '110', '削除フラグ': '0',
            },
        ])
        return id_blob, product_blob, contract_blob, ledger_blob

    def _preview_body(self, files, **extra):
        id_blob, product_blob, contract_blob, ledger_blob = files
        body = dict(
            file=_b64(id_blob), filename='id.xlsx',
            product_file=_b64(product_blob), product_filename='product.xlsx',
            contract_file=_b64(contract_blob), contract_filename='contract.xlsx',
            ledger_file=_b64(ledger_blob), ledger_filename='ledger.csv',
            product_map={'1|レンタル|OP1': 10},
            size_map={'1|OP1|M': 'M'},
        )
        body.update(extra)
        return body

    def test_second_preview_hits_hash_only_cache(self):
        files = self._files()
        first = idcode.preview(self.path, self.data, self._preview_body(files))
        self.assertTrue(first['file_hash'])
        self.assertTrue(first['product_file_hash'])
        self.assertTrue(first['contract_file_hash'])
        self.assertTrue(first['ledger_file_hash'])
        self.assertTrue(first['ledger_loaded'])
        self.assertEqual(first['counts']['import_new'], 1)

        second = idcode.preview(self.path, self.data, dict(
            file='', filename='id.xlsx',
            product_file='', product_filename='product.xlsx',
            contract_file='', contract_filename='contract.xlsx',
            ledger_file='', ledger_filename='ledger.csv',
            file_hash=first['file_hash'],
            product_file_hash=first['product_file_hash'],
            contract_file_hash=first['contract_file_hash'],
            ledger_file_hash=first['ledger_file_hash'],
            product_map={'1|レンタル|OP1': 10},
            size_map={'1|OP1|M': 'M'},
        ))
        self.assertNotIn('cache_miss', second)
        self.assertEqual(second['file_hash'], first['file_hash'])
        self.assertEqual(second['product_file_hash'], first['product_file_hash'])
        self.assertEqual(second['contract_file_hash'], first['contract_file_hash'])
        self.assertEqual(second['ledger_file_hash'], first['ledger_file_hash'])
        self.assertEqual(second['counts'], first['counts'])
        self.assertEqual(second['product_map'], first['product_map'])
        self.assertEqual(second['size_map'], first['size_map'])
        self.assertEqual(second['can_apply'], first['can_apply'])
        self.assertEqual(
            second['product_groups'][0]['old_product_name'],
            first['product_groups'][0]['old_product_name'],
        )
        self.assertTrue(second['ledger_loaded'])

        result = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True,
                file=_b64(files[0]), filename='id.xlsx',
                product_file=_b64(files[1]), product_filename='product.xlsx',
                contract_file=_b64(files[2]), contract_filename='contract.xlsx',
                file_hash=second['file_hash'],
                product_file_hash=second['product_file_hash'],
                contract_file_hash=second['contract_file_hash'],
                product_map=second['product_map'],
                size_map=second['size_map'],
                expected=dict(import_new=1, import_update=0, errors=0),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], 1)

    def test_unknown_hash_returns_cache_miss(self):
        files = self._files()
        first = idcode.preview(self.path, self.data, self._preview_body(files))
        missed = idcode.preview(self.path, self.data, dict(
            file='', filename='id.xlsx',
            file_hash='0' * 64,
            product_map={'1|レンタル|OP1': 10},
            size_map={'1|OP1|M': 'M'},
        ))
        self.assertEqual(missed, {'cache_miss': True})

        missed_aux = idcode.preview(self.path, self.data, dict(
            file='', filename='id.xlsx',
            file_hash=first['file_hash'],
            product_file='', product_filename='product.xlsx',
            product_file_hash='1' * 64,
        ))
        self.assertEqual(missed_aux, {'cache_miss': True})


if __name__ == '__main__':
    unittest.main()
