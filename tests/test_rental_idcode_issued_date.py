"""識別コード取込の貸与開始日を登録年月日にする（ダミーデータのみ）。"""
from __future__ import annotations

import base64
import io
import tempfile
import unittest
from datetime import date
from pathlib import Path

from openpyxl import Workbook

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


class IdcodeIssuedDateTest(unittest.TestCase):
    def setUp(self):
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
            self.contract_id = c.execute('SELECT id FROM contracts').fetchone()[0]
            c.execute(
                'INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)',
                (self.contract_id, 10, 1, 5),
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

    def _apply(self, rows, expected_new=None, expected_update=0):
        blob = _xlsx(rows)
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10}, size_map={'1|OP1|M': 'M'},
        ))
        if expected_new is None:
            expected_new = plan['counts']['import_new']
        self.assertEqual(plan['counts']['errors'], 0)
        self.assertEqual(plan['counts']['import_new'], expected_new)
        self.assertEqual(plan['counts']['import_update'], expected_update)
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
        self.assertEqual(result['saved'], expected_new + expected_update)
        return plan

    def _loan_by_barcode(self, barcode):
        with r.connection(self.path) as c:
            row = c.execute(
                'SELECT l.*, u.acquired_date, u.external_key, u.id AS unit_id, u.status AS unit_status '
                'FROM loans l JOIN units u ON u.id=l.unit_id WHERE u.barcode=? ORDER BY l.id',
                (barcode,),
            ).fetchall()
        return [dict(item) for item in row]

    def _clear_fix_mark(self):
        with r.connection(self.path) as c:
            c.execute(
                'DELETE FROM rental_meta WHERE key=?',
                (r.IDCODE_LOAN_ISSUED_FROM_ACQUIRED,),
            )
            c.commit()

    def _fix_mark(self):
        with r.connection(self.path) as c:
            row = c.execute(
                'SELECT value FROM rental_meta WHERE key=?',
                (r.IDCODE_LOAN_ISSUED_FROM_ACQUIRED,),
            ).fetchone()
        return None if row is None else row[0]

    def test_new_import_uses_acquired_date_not_last_shipment(self):
        self._apply([
            _id_row(
                MasterCode='NEW1', KID='K1', 商品コード='OP1', サイズ='M',
                登録年月日='2024-01-15', 最終出荷日='2024-06-20',
            ),
        ], expected_new=1)
        loans = self._loan_by_barcode('NEW1')
        self.assertEqual(len(loans), 1)
        self.assertEqual(loans[0]['acquired_date'], '2024-01-15')
        self.assertEqual(loans[0]['issued_date'], '2024-01-15')
        self.assertNotEqual(loans[0]['issued_date'], '2024-06-20')

    def test_blank_acquired_date_leaves_issued_date_empty(self):
        today = date.today().isoformat()
        self._apply([
            _id_row(
                MasterCode='BLANK1', KID='K1', 商品コード='OP1', サイズ='M',
                登録年月日='', 最終出荷日='2024-06-20',
            ),
        ], expected_new=1)
        loans = self._loan_by_barcode('BLANK1')
        self.assertEqual(len(loans), 1)
        self.assertEqual(loans[0]['acquired_date'], '')
        self.assertEqual(loans[0]['issued_date'], '')
        self.assertNotEqual(loans[0]['issued_date'], '2024-06-20')
        self.assertNotEqual(loans[0]['issued_date'], today)

    def test_screen_issue_keeps_entered_start_date(self):
        unit_id = r.save(self.path, self.data, self.owner, dict(
            entity='unit', customer_id=1, barcode='UI001', customer_product_id=10,
            size='M', status='待機',
        ))['id']
        loan_id = r.save(self.path, self.data, self.owner, dict(
            entity='loan', action='issue', unit_id=unit_id, wearer_id=self.wearer_id,
            contract_id=self.contract_id, issued_date='2026-11-01',
        ))['id']
        with r.connection(self.path) as c:
            issued = c.execute('SELECT issued_date FROM loans WHERE id=?', (loan_id,)).fetchone()[0]
        self.assertEqual(issued, '2026-11-01')

    def test_reimport_does_not_rewrite_issued_date(self):
        self._apply([
            _id_row(
                MasterCode='RE1', KID='K1', 商品コード='OP1', サイズ='M',
                登録年月日='2024-01-15', 最終出荷日='2024-06-20', 返却フラグ='',
            ),
        ], expected_new=1)
        with r.connection(self.path) as c:
            c.execute(
                "UPDATE loans SET issued_date='2024-03-03' WHERE unit_id=("
                "SELECT id FROM units WHERE barcode='RE1')"
            )
            c.commit()
        self._apply([
            _id_row(
                MasterCode='RE1', KID='K1', 商品コード='OP1', サイズ='M',
                登録年月日='2024-02-01', 最終出荷日='2024-07-01', 返却フラグ='1',
            ),
        ], expected_new=0, expected_update=1)
        loans = self._loan_by_barcode('RE1')
        self.assertEqual(loans[0]['issued_date'], '2024-03-03')

    def test_one_time_fix_sets_imported_loans_from_acquired_date(self):
        self._apply([
            _id_row(
                MasterCode='FIX1', KID='K1', 商品コード='OP1', サイズ='M',
                登録年月日='2024-01-15', 最終出荷日='2024-06-20', 返却フラグ='',
            ),
            _id_row(
                MasterCode='FIX2', KID='K1', 商品コード='OP1', サイズ='M',
                登録年月日='', 最終出荷日='2024-06-21', 返却フラグ='1',
            ),
            _id_row(
                MasterCode='FIX3', KID='K1', 商品コード='OP1', サイズ='M',
                登録年月日='2024-01-17', 最終出荷日='2024-06-22', 返却フラグ='2',
                最終入荷日='2024-02-01',
            ),
            _id_row(
                MasterCode='FIX4', KID='K1', 商品コード='OP1', サイズ='M',
                登録年月日='2024-01-18', 最終出荷日='2024-06-23', 廃棄日='2024-03-01',
            ),
        ], expected_new=4)
        with r.connection(self.path) as c:
            c.execute("UPDATE loans SET issued_date='2024-06-20' WHERE unit_id=(SELECT id FROM units WHERE barcode='FIX1')")
            c.execute("UPDATE loans SET issued_date='2024-06-21' WHERE unit_id=(SELECT id FROM units WHERE barcode='FIX2')")
            c.execute("UPDATE loans SET issued_date='2024-06-22' WHERE unit_id=(SELECT id FROM units WHERE barcode='FIX3')")
            c.execute("UPDATE loans SET issued_date='2024-06-23' WHERE unit_id=(SELECT id FROM units WHERE barcode='FIX4')")
            c.commit()
        self._clear_fix_mark()
        r.initialize(self.path)
        self.assertEqual(self._loan_by_barcode('FIX1')[0]['issued_date'], '2024-01-15')
        self.assertEqual(self._loan_by_barcode('FIX2')[0]['issued_date'], '')
        self.assertEqual(self._loan_by_barcode('FIX3')[0]['issued_date'], '2024-01-17')
        self.assertEqual(self._loan_by_barcode('FIX4')[0]['issued_date'], '2024-01-18')
        self.assertEqual(self._fix_mark(), '1')
        backups = list((Path(self.temp.name) / 'backups').glob('rental-before-idcode-issued-date-*.sqlite3'))
        self.assertTrue(backups)

        imported = self._loan_by_barcode('FIX1')[0]
        r.save(self.path, self.data, self.owner, dict(
            entity='loan', action='return', id=imported['id'], version=imported['version'],
            returned_date='2026-11-11',
        ))
        later_id = r.save(self.path, self.data, self.owner, dict(
            entity='loan', action='issue', unit_id=imported['unit_id'], wearer_id=self.wearer_id,
            contract_id=self.contract_id, issued_date='2026-11-12',
        ))['id']
        other_unit = r.save(self.path, self.data, self.owner, dict(
            entity='unit', customer_id=1, barcode='UI002', customer_product_id=10,
            size='M', status='待機',
        ))['id']
        other_loan = r.save(self.path, self.data, self.owner, dict(
            entity='loan', action='issue', unit_id=other_unit, wearer_id=self.wearer_id,
            contract_id=self.contract_id, issued_date='2026-11-13',
        ))['id']
        with r.connection(self.path) as c:
            c.execute("UPDATE loans SET issued_date='1999-01-01' WHERE id=?", (imported['id'],))
            c.commit()
        r.initialize(self.path)
        self.assertEqual(self._loan_by_barcode('FIX1')[0]['issued_date'], '1999-01-01')
        with r.connection(self.path) as c:
            later = c.execute('SELECT issued_date FROM loans WHERE id=?', (later_id,)).fetchone()[0]
            other = c.execute('SELECT issued_date FROM loans WHERE id=?', (other_loan,)).fetchone()[0]
        self.assertEqual(later, '2026-11-12')
        self.assertEqual(other, '2026-11-13')
        backups_after = list((Path(self.temp.name) / 'backups').glob('rental-before-idcode-issued-date-*.sqlite3'))
        self.assertEqual(len(backups_after), len(backups))

    def test_later_screen_issue_is_not_rewritten_by_one_time_fix(self):
        self._apply([
            _id_row(
                MasterCode='LATER1', KID='K1', 商品コード='OP1', サイズ='M',
                登録年月日='2024-01-15', 最終出荷日='2024-06-20',
            ),
        ], expected_new=1)
        imported = self._loan_by_barcode('LATER1')[0]
        r.save(self.path, self.data, self.owner, dict(
            entity='loan', action='return', id=imported['id'], version=imported['version'],
            returned_date='2026-11-11',
        ))
        later_id = r.save(self.path, self.data, self.owner, dict(
            entity='loan', action='issue', unit_id=imported['unit_id'], wearer_id=self.wearer_id,
            contract_id=self.contract_id, issued_date='2026-11-12',
        ))['id']
        with r.connection(self.path) as c:
            c.execute("UPDATE loans SET issued_date='2024-06-20' WHERE id=?", (imported['id'],))
            c.commit()
        self._clear_fix_mark()
        r.initialize(self.path)
        loans = self._loan_by_barcode('LATER1')
        by_id = {row['id']: row for row in loans}
        self.assertEqual(by_id[imported['id']]['issued_date'], '2024-01-15')
        self.assertEqual(by_id[later_id]['issued_date'], '2026-11-12')


if __name__ == '__main__':
    unittest.main()
