"""識別コード取込プレビューのエラー行詳細と集計内訳（ダミーデータのみ）。"""
from __future__ import annotations

import base64
import io
import subprocess
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

from rental_management import idcode_import as idcode
from rental_management import service as r

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')
APP = (ROOT / 'rental_management' / 'app.js').read_text(encoding='utf-8')
DOM_JS = ROOT / 'tests' / 'test_rental_idcode_error_detail.js'
APP_VERSION = '20261219_idcode_error_inseam'
ID_HEADERS = list(idcode.REQUIRED_HEADERS)
PROD_HEADERS = ['商品コード', '商品名', '削除フラグ']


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
        raise RuntimeError(install.stdout + install.stderr)


class IdcodeErrorDetailTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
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

    def tearDown(self):
        self.temp.cleanup()

    def _preview(self, rows, **extra):
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        body = dict(file=_b64(blob), filename='id.xlsx')
        body.update(extra)
        return idcode.preview(self.path, self.data, body)

    def test_error_rows_keep_available_detail_fields(self):
        product_blob = _xlsx(
            [dict(商品コード='OP1', 商品名='作業上衣', 削除フラグ='')],
            idcode.PRODUCT_SHEET,
            PROD_HEADERS,
        )
        rows = [
            _id_row(MasterCode='MISS1', KID='NOBODY', 商品コード='OP1', サイズ='LL', 登録年月日='2024-01-01'),
            _id_row(MasterCode='FLAG1', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='9', 登録年月日='2024-01-02'),
            _id_row(MasterCode='', KID='K1', 商品コード='OP1', サイズ='L'),
            _id_row(MasterCode='NOKID', KID='', 商品コード='OP1', サイズ='S'),
        ]
        plan = self._preview(
            rows,
            product_file=_b64(product_blob),
            product_filename='prod.xlsx',
            product_map={'1|OP1': 10},
            size_map={'1|OP1|M': 'M'},
        )
        by_reason = {item['reason']: item for item in plan['errors']}
        missing = by_reason['KIDに対応する着用者がありません']
        self.assertEqual(missing['barcode'], 'MISS1')
        self.assertEqual(missing['kid'], 'NOBODY')
        self.assertEqual(missing['old_product_code'], 'OP1')
        self.assertEqual(missing['old_product_name'], '作業上衣')
        self.assertEqual(missing['old_size'], 'LL')
        self.assertEqual(missing['wearer_name'], '')
        self.assertEqual(missing['employee_code'], '')
        self.assertEqual(missing['customer_name'], '')
        flagged = by_reason['返却フラグの値が解釈できません']
        self.assertEqual(flagged['barcode'], 'FLAG1')
        self.assertEqual(flagged['kid'], 'K1')
        self.assertEqual(flagged['wearer_name'], '山田')
        self.assertEqual(flagged['employee_code'], 'E1')
        self.assertEqual(flagged['customer_name'], '会社A')
        self.assertEqual(flagged['old_product_code'], 'OP1')
        self.assertEqual(flagged['old_product_name'], '作業上衣')
        self.assertEqual(flagged['old_size'], 'M')
        empty_master = by_reason['MasterCodeが空です']
        self.assertEqual(empty_master['barcode'], '')
        self.assertEqual(empty_master['kid'], 'K1')
        self.assertEqual(empty_master['wearer_name'], '山田')
        self.assertEqual(empty_master['old_product_code'], 'OP1')
        self.assertEqual(empty_master['old_size'], 'L')
        empty_kid = by_reason['KIDが空です']
        self.assertEqual(empty_kid['barcode'], 'NOKID')
        self.assertEqual(empty_kid['kid'], '')
        self.assertEqual(empty_kid['wearer_name'], '')
        self.assertEqual(empty_kid['old_product_code'], 'OP1')
        self.assertEqual(empty_kid['old_size'], 'S')
        for item in plan['errors']:
            for field in (
                'row', 'reason', 'barcode', 'kid', 'customer_name', 'wearer_name',
                'employee_code', 'service_label', 'old_product_code', 'old_product_name', 'old_size',
                'inseam',
            ):
                self.assertIn(field, item)

    def test_invalid_inseam_error_keeps_raw_value(self):
        rows = [
            _id_row(
                MasterCode='INS1', KID='K1', 商品コード='OP1', サイズ='M',
                登録年月日='2024-01-01', 総丈='約78cm',
            ),
        ]
        plan = self._preview(rows, product_map={'1|OP1': 10}, size_map={'1|OP1|M': 'M'})
        self.assertEqual(plan['counts']['errors'], 1)
        error = plan['errors'][0]
        self.assertEqual(error['reason'], '総丈が数値ではありません')
        self.assertEqual(error['barcode'], 'INS1')
        self.assertEqual(error['inseam'], '約78cm')
        summary = {item['reason']: item for item in plan['error_summary']}
        group = summary['総丈が数値ではありません']
        self.assertEqual(group['count'], 1)
        self.assertEqual(group['lines'][0]['inseam'], '約78cm')
        self.assertEqual(group['lines'][0]['reason'], '総丈が数値ではありません')

    def test_error_summary_lines_match_group_and_detail_limit(self):
        self.assertEqual(idcode.DETAIL_LIMIT, 200)
        rows = [
            _id_row(MasterCode='', KID='K1', 商品コード='OP1', サイズ='M'),
            _id_row(MasterCode='FLAG1', KID='K1', 商品コード='OP1', サイズ='L', 返却フラグ='9'),
        ]
        rows += [
            _id_row(MasterCode=f'M{i:04d}', KID='NOBODY', 商品コード='OP1', サイズ='LL')
            for i in range(201)
        ]
        plan = self._preview(rows, product_map={'1|OP1': 10}, size_map={'1|OP1|L': 'L'})
        summary = {item['reason']: item for item in plan['error_summary']}
        missing = summary['KIDに対応する着用者がありません']
        self.assertEqual(missing['count'], 201)
        self.assertEqual(len(missing['lines']), idcode.DETAIL_LIMIT)
        self.assertTrue(all(line['reason'] == 'KIDに対応する着用者がありません' for line in missing['lines']))
        self.assertEqual(missing['lines'][0]['barcode'], 'M0000')
        self.assertEqual(missing['lines'][0]['kid'], 'NOBODY')
        self.assertEqual(missing['lines'][0]['old_product_code'], 'OP1')
        self.assertEqual(missing['lines'][0]['old_size'], 'LL')
        self.assertEqual(missing['lines'][-1]['barcode'], 'M0199')
        self.assertNotIn('M0200', [line['barcode'] for line in missing['lines']])
        flagged = summary['返却フラグの値が解釈できません']
        self.assertEqual(flagged['count'], 1)
        self.assertEqual(len(flagged['lines']), 1)
        self.assertEqual(flagged['lines'][0]['barcode'], 'FLAG1')
        self.assertEqual(flagged['lines'][0]['wearer_name'], '山田')
        self.assertEqual(flagged['reason'], '返却フラグの値が解釈できません')
        self.assertEqual(flagged['customer_name'], '')
        self.assertEqual(flagged['contract_names'], [])
        self.assertEqual(flagged['product_label'], '')
        empty_master = summary['MasterCodeが空です']
        self.assertEqual(len(empty_master['lines']), 1)
        self.assertEqual(empty_master['lines'][0]['kid'], 'K1')
        self.assertEqual(sum(item['count'] for item in plan['error_summary']), plan['counts']['errors'])

    def test_error_detail_markup_and_cache_version(self):
        self.assertIn(f'/rental/app.js?v={APP_VERSION}', HTML)
        self.assertIn('/org-diagram-height.js?v=20261212_idcode_pick_target', HTML)
        self.assertIn('data-idcode-error-detail', APP)
        self.assertIn('function openIdcodeErrorDetail(idx)', APP)
        self.assertIn('data-idcode-detail=', APP)
        self.assertIn('data-idcode-size-detail', APP)

    def test_error_detail_button_opens_only_that_group(self):
        _ensure_jsdom()
        result = subprocess.run(
            ['node', str(DOM_JS)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('ok', result.stdout)


if __name__ == '__main__':
    unittest.main()
