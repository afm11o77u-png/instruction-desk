"""識別コード再取込の工場フラグ・返却フラグ上書き（ダミーデータのみ）。"""
from __future__ import annotations

import base64
import io
import json
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path

from openpyxl import Workbook

import cleaning_sort
from rental_management import idcode_import as idcode
from rental_management import service as r


ID_HEADERS = list(idcode.REQUIRED_HEADERS)


def _xlsx(rows):
    wb = Workbook()
    ws = wb.active
    ws.title = idcode.IDCODE_SHEET
    ws.append(ID_HEADERS)
    for row in rows:
        base = {h: '' for h in ID_HEADERS}
        base.update(row)
        ws.append([base.get(h, '') for h in ID_HEADERS])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _b64(blob):
    return base64.b64encode(blob).decode()


def _id_row(**kw):
    return kw


class IdcodeReimportOverwriteTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.path = self.root / 'rental.sqlite3'
        self.sort = self.root / 'cleaning_sort.sqlite3'
        self.backup = self.root / 'backups'
        r.initialize(self.path)
        cleaning_sort.initialize(self.sort)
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
            self.contract_id = c.execute('SELECT id FROM contracts').fetchone()[0]
            c.execute(
                'INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)',
                (self.contract_id, 10, 1, 8),
            )
            c.execute(
                "INSERT INTO wearers(customer_id,employee_code,name,status,version,created_at,updated_at,external_key) "
                "VALUES(1,'E1','山田','在籍',1,?,?,?)",
                (now, now, 'oldkid:K1'),
            )
            self.wearer_id = c.execute('SELECT id FROM wearers').fetchone()[0]
            c.execute('INSERT INTO wearer_contracts VALUES(?,?)', (self.wearer_id, self.contract_id))
            c.commit()

    def tearDown(self):
        self.temp.cleanup()

    def _preview(self, rows):
        blob = _xlsx(rows)
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10}, size_map={'1|OP1|M': 'M'},
        ))
        return blob, plan

    def _apply(self, rows, expected_new=None, expected_update=None):
        blob, plan = self._preview(rows)
        if expected_new is None:
            expected_new = plan['counts']['import_new']
        if expected_update is None:
            expected_update = plan['counts']['import_update']
        self.assertEqual(plan['counts']['errors'], 0, plan.get('errors'))
        result = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                file_hash=plan['file_hash'], product_file_hash='',
                product_map=plan['product_map'], size_map=plan['size_map'],
                expected=dict(import_new=expected_new, import_update=expected_update, errors=0),
            ),
            backup_dir=self.backup,
        )
        return plan, result

    def _unit(self, barcode):
        with r.connection(self.path) as c:
            unit = dict(c.execute('SELECT * FROM units WHERE barcode=?', (barcode,)).fetchone())
            loan = c.execute(
                'SELECT * FROM loans WHERE unit_id=? ORDER BY id DESC LIMIT 1',
                (unit['id'],),
            ).fetchone()
        return unit, dict(loan) if loan else None

    def _flag(self, barcode):
        with sqlite3.connect(self.sort) as c:
            row = c.execute('SELECT status FROM factory_flags WHERE barcode=?', (barcode,)).fetchone()
        return None if not row else row[0]

    def _set_flag(self, barcode, status):
        with sqlite3.connect(self.sort) as c:
            c.execute(
                'INSERT INTO factory_flags(barcode, status, product_name, updated_at, page_set_at) VALUES(?,?,?,?,?) '
                'ON CONFLICT(barcode) DO UPDATE SET status=excluded.status, page_set_at=excluded.page_set_at',
                (barcode, status, '', '2026-01-02 00:00:00', '2026-01-02 00:00:00'),
            )
            c.commit()

    def test_new_import_behavior_unchanged(self):
        plan, result = self._apply([
            _id_row(MasterCode='N0', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='', 登録年月日='2024-01-01', 状態フラグ='1'),
            _id_row(MasterCode='N1', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='1', 登録年月日='2024-01-02', 状態フラグ='2'),
            _id_row(MasterCode='N2', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='2', 登録年月日='2024-01-03', 最終入荷日='2024-02-01', 状態フラグ='0'),
            _id_row(MasterCode='N3', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='3', 登録年月日='2024-01-04', 状態フラグ='5'),
            _id_row(MasterCode='N5', KID='K1', 商品コード='OP1', サイズ='M', 廃棄日='2024-03-01', 登録年月日='2024-01-05', 状態フラグ='7'),
        ], expected_new=5, expected_update=0)
        self.assertEqual(result['saved'], 5)
        self.assertEqual(plan['counts']['factory_flag_changes'], 0)
        u0, l0 = self._unit('N0')
        u1, l1 = self._unit('N1')
        u2, l2 = self._unit('N2')
        u3, l3 = self._unit('N3')
        u5, l5 = self._unit('N5')
        self.assertEqual(u0['unreturned'], 0)
        self.assertIsNone(l0['returned_date'])
        self.assertEqual(u1['unreturned'], 1)
        self.assertIsNone(l1['returned_date'])
        self.assertEqual(l2['returned_date'], '2024-02-01')
        self.assertEqual(u3['relabel_needed'], 1)
        self.assertIsNone(l3['returned_date'])
        self.assertEqual(u5['status'], '廃棄')
        self.assertEqual(l5['returned_date'], '2024-03-01')
        self.assertEqual(self._flag('N0'), '工場入荷')
        self.assertEqual(self._flag('N1'), '客先')
        self.assertEqual(self._flag('N3'), '修理中')

    def test_reimport_overwrites_factory_flags_only_for_file_barcodes(self):
        self._apply([
            _id_row(MasterCode='IN1', KID='K1', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01', 状態フラグ='1'),
            _id_row(MasterCode='OUT1', KID='K1', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01', 状態フラグ='2'),
        ], expected_new=2, expected_update=0)
        self._set_flag('IN1', '客先')
        self._set_flag('OUT1', '修理完了')
        plan, _result = self._apply([
            _id_row(MasterCode='IN1', KID='K1', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01', 状態フラグ='5'),
        ])
        self.assertEqual(plan['counts']['factory_flag_changes'], 1)
        self.assertEqual(plan['counts']['errors'], 0)
        self.assertEqual(self._flag('IN1'), '修理中')
        self.assertEqual(self._flag('OUT1'), '修理完了')
        with sqlite3.connect(self.sort) as c:
            history = c.execute(
                "SELECT user_name, factory_flag, before_json FROM scan_undo WHERE kind='factory' AND barcode='IN1' ORDER BY id DESC LIMIT 1"
            ).fetchone()
        self.assertIsNotNone(history)
        self.assertEqual(history[0], '主管理者')
        self.assertEqual(history[1], '修理中')
        before = json.loads(history[2])
        self.assertEqual(before.get('source'), 'idcode_import')
        saved = cleaning_sort.backfill_factory_flags_from_legacy(self.sort, self.path)
        self.assertEqual(saved, 0)
        self.assertEqual(self._flag('IN1'), '修理中')
        self.assertEqual(self._flag('OUT1'), '修理完了')

    def test_reimport_overwrites_return_flags_and_counts_unchanged(self):
        self._apply([
            _id_row(MasterCode='R0', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='0', 登録年月日='2024-01-01'),
            _id_row(MasterCode='R1', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='0', 登録年月日='2024-01-01'),
            _id_row(MasterCode='R2', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='0', 登録年月日='2024-01-01'),
            _id_row(MasterCode='R3', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='0', 登録年月日='2024-01-01'),
            _id_row(MasterCode='RD', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='0', 登録年月日='2024-01-01'),
        ], expected_new=5, expected_update=0)
        plan, _result = self._apply([
            _id_row(MasterCode='R0', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='0', 登録年月日='2024-01-01'),
            _id_row(MasterCode='R1', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='1', 登録年月日='2024-01-01'),
            _id_row(MasterCode='R2', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='2', 登録年月日='2024-01-01', 最終入荷日='2024-04-01'),
            _id_row(MasterCode='R3', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='3', 登録年月日='2024-01-01'),
            _id_row(MasterCode='RD', KID='K1', 商品コード='OP1', サイズ='M', 廃棄日='2024-05-01', 登録年月日='2024-01-01'),
        ])
        self.assertEqual(plan['counts']['errors'], 0)
        self.assertEqual(plan['counts']['skip_unchanged'], 1)
        self.assertEqual(plan['counts']['return_to_unreturned'], 1)
        self.assertEqual(plan['counts']['return_to_returned'], 1)
        self.assertEqual(plan['counts']['return_to_relabel'], 1)
        self.assertEqual(plan['counts']['return_to_discard'], 1)
        u0, l0 = self._unit('R0')
        u1, l1 = self._unit('R1')
        u2, l2 = self._unit('R2')
        u3, l3 = self._unit('R3')
        ud, ld = self._unit('RD')
        self.assertEqual(u0['unreturned'], 0)
        self.assertIsNone(l0['returned_date'])
        self.assertEqual(u1['unreturned'], 1)
        self.assertIsNone(l1['returned_date'])
        self.assertEqual(l2['returned_date'], '2024-04-01')
        self.assertEqual(u2['unreturned'], 0)
        self.assertEqual(u3['relabel_needed'], 1)
        self.assertIsNone(l3['returned_date'])
        self.assertEqual(ud['status'], '廃棄')
        self.assertEqual(ld['returned_date'], '2024-05-01')

        _, again = self._preview([
            _id_row(MasterCode='R0', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='0', 登録年月日='2024-01-01'),
            _id_row(MasterCode='R1', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='1', 登録年月日='2024-01-01'),
            _id_row(MasterCode='R2', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='2', 登録年月日='2024-01-01', 最終入荷日='2024-04-01'),
            _id_row(MasterCode='R3', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='3', 登録年月日='2024-01-01'),
            _id_row(MasterCode='RD', KID='K1', 商品コード='OP1', サイズ='M', 廃棄日='2024-05-01', 登録年月日='2024-01-01'),
        ])
        self.assertEqual(again['counts']['errors'], 0)
        self.assertEqual(again['counts']['skip_conflict'], 0)
        self.assertEqual(again['counts']['skip_unchanged'], 5)
        self.assertEqual(again['counts']['import_update'], 0)

        plan_back, _ = self._apply([
            _id_row(MasterCode='R1', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='0', 登録年月日='2024-01-01'),
        ])
        self.assertEqual(plan_back['counts']['return_to_loaned'], 1)
        u1b, l1b = self._unit('R1')
        self.assertEqual(u1b['unreturned'], 0)
        self.assertIsNone(l1b['returned_date'])

    def test_legacy_loaned_does_not_reopen_returned_or_discarded(self):
        self._apply([
            _id_row(MasterCode='CL1', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='2', 登録年月日='2024-01-01', 最終入荷日='2024-02-01'),
            _id_row(MasterCode='CL2', KID='K1', 商品コード='OP1', サイズ='M', 廃棄日='2024-03-01', 登録年月日='2024-01-01'),
        ], expected_new=2, expected_update=0)
        with r.connection(self.path) as c:
            unit = c.execute("SELECT id FROM units WHERE barcode='CL1'").fetchone()[0]
            loan = c.execute('SELECT id FROM loans WHERE unit_id=?', (unit,)).fetchone()[0]
            c.execute(
                'INSERT INTO web_exchange_holds(request_id,unit_id,barcode,customer_id,loan_id,accepted_at,accepted_by) '
                'VALUES(?,?,?,?,?,?,?)',
                ('req-keep', unit, 'CL1', 1, loan, '2026-01-01T00:00:00', '主管理者'),
            )
            c.commit()
        _, plan = self._preview([
            _id_row(MasterCode='CL1', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='0', 登録年月日='2024-01-01'),
            _id_row(MasterCode='CL2', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='1', 登録年月日='2024-01-01'),
        ])
        self.assertEqual(plan['counts']['keep_closed'], 2)
        self.assertEqual(plan['counts']['return_to_loaned'], 0)
        self.assertEqual(plan['counts']['errors'], 0)
        if plan['counts']['import_update']:
            self._apply([
                _id_row(MasterCode='CL1', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='0', 登録年月日='2024-01-01'),
                _id_row(MasterCode='CL2', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='1', 登録年月日='2024-01-01'),
            ])
        _u1, l1 = self._unit('CL1')
        u2, l2 = self._unit('CL2')
        self.assertEqual(l1['returned_date'], '2024-02-01')
        self.assertEqual(u2['status'], '廃棄')
        self.assertEqual(l2['returned_date'], '2024-03-01')
        with r.connection(self.path) as c:
            holds = c.execute("SELECT count(*) FROM web_exchange_holds WHERE barcode='CL1'").fetchone()[0]
            loans = c.execute(
                "SELECT count(*) FROM loans WHERE unit_id=(SELECT id FROM units WHERE barcode='CL1') AND returned_date IS NULL"
            ).fetchone()[0]
        self.assertEqual(holds, 1)
        self.assertEqual(loans, 0)

    def test_existing_return_date_not_before_issued_date(self):
        self._apply([
            _id_row(MasterCode='DT1', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='0', 登録年月日='2024-06-01'),
        ], expected_new=1, expected_update=0)
        self._apply([
            _id_row(
                MasterCode='DT1', KID='K1', 商品コード='OP1', サイズ='M',
                返却フラグ='2', 登録年月日='2024-06-01', 最終入荷日='2024-01-15',
            ),
        ])
        _unit, loan = self._unit('DT1')
        self.assertEqual(loan['issued_date'], '2024-06-01')
        self.assertEqual(loan['returned_date'], '2024-06-01')

    def test_return_overwrite_clears_web_exchange_hold(self):
        self._apply([
            _id_row(MasterCode='H1', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='0', 登録年月日='2024-01-01'),
        ], expected_new=1, expected_update=0)
        with r.connection(self.path) as c:
            unit = c.execute("SELECT id FROM units WHERE barcode='H1'").fetchone()[0]
            loan = c.execute('SELECT id FROM loans WHERE unit_id=?', (unit,)).fetchone()[0]
            c.execute(
                'INSERT INTO web_exchange_holds(request_id,unit_id,barcode,customer_id,loan_id,accepted_at,accepted_by) '
                'VALUES(?,?,?,?,?,?,?)',
                ('req-h1', unit, 'H1', 1, loan, '2026-01-01T00:00:00', '主管理者'),
            )
            c.commit()
        self._apply([
            _id_row(MasterCode='H1', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='2', 登録年月日='2024-01-01'),
        ])
        _unit, loan = self._unit('H1')
        self.assertEqual(loan['returned_date'], date.today().isoformat())
        with r.connection(self.path) as c:
            holds = c.execute("SELECT count(*) FROM web_exchange_holds WHERE barcode='H1'").fetchone()[0]
        self.assertEqual(holds, 0)


if __name__ == '__main__':
    unittest.main()
