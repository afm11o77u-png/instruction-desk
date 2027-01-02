"""識別コード取込の「取り込まない」行を記録し、一覧・全消去できること（ダミーデータのみ）。"""
import base64
import csv
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

from rental_management import idcode_import as idcode
from rental_management import service as r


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


def _csv(rows, headers):
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\n')
    writer.writerow(headers)
    for row in rows:
        writer.writerow([row.get(h, '') for h in headers])
    return buf.getvalue().encode('utf-8')


def _b64(blob):
    return base64.b64encode(blob).decode()


def _id_row(**kw):
    base = {h: '' for h in ID_HEADERS}
    base.update(kw)
    return base


class IdcodeSkippedRecordTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        self.backup = Path(self.temp.name) / 'backups'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.data = dict(
            customers=[
                dict(id=1, name='会社A', customerCode='A'),
                dict(id=2, name='会社B', customerCode='B'),
            ],
            products=[dict(id=1, code='P1', name='白衣在庫', color='白', sizes=['M', 'L'])],
            handles=[
                dict(id=10, customer_id=1, product_id=1, embroidery=''),
                dict(id=20, customer_id=2, product_id=1, embroidery=''),
            ],
            sites=[dict(id='site-a', customer_id=1, name='本店')],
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
                "INSERT INTO wearers(customer_id,employee_code,name,status,site_id,version,created_at,updated_at,external_key) "
                "VALUES(1,'E1','山田','在籍','site-a',1,?,?,?)",
                (now, now, 'oldkid:K1'),
            )
            wid = c.execute('SELECT id FROM wearers').fetchone()[0]
            c.execute('INSERT INTO wearer_contracts VALUES(?,?)', (wid, cid))
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(2,'契約B','個人レンタル','2026-01-01','','',1,NULL,1,?,?,NULL,'レンタル')",
                (now, now),
            )
            cid_b = c.execute("SELECT id FROM contracts WHERE customer_id=2").fetchone()[0]
            c.execute(
                'INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)',
                (cid_b, 20, 1, 1),
            )
            c.execute(
                "INSERT INTO wearers(customer_id,employee_code,name,status,version,created_at,updated_at,external_key) "
                "VALUES(2,'E2','佐藤','在籍',1,?,?,?)",
                (now, now, 'oldkid:K2'),
            )
            wid_b = c.execute("SELECT id FROM wearers WHERE customer_id=2").fetchone()[0]
            c.execute('INSERT INTO wearer_contracts VALUES(?,?)', (wid_b, cid_b))
            c.commit()
        self.wearer_id = wid
        self.wearer_b_id = wid_b

    def tearDown(self):
        self.temp.cleanup()

    def _apply(self, blob, product_map, size_map=None, product_file=None, product_filename=''):
        body = dict(
            file=_b64(blob), filename='id.xlsx',
            product_map=product_map, size_map=size_map or {},
        )
        if product_file:
            body['product_file'] = _b64(product_file)
            body['product_filename'] = product_filename
        plan = idcode.preview(self.path, self.data, body)
        apply_body = dict(
            confirm=True, file=body['file'], filename='id.xlsx',
            file_hash=plan['file_hash'], product_file_hash=plan.get('product_file_hash') or '',
            product_map=plan['product_map'], size_map=plan['size_map'],
            expected=dict(
                import_new=plan['counts']['import_new'],
                import_update=0,
                errors=plan['counts']['errors'],
            ),
        )
        if product_file:
            apply_body['product_file'] = body['product_file']
            apply_body['product_filename'] = product_filename
        result = idcode.apply(
            self.path, self.data, self.owner, apply_body, backup_dir=self.backup,
        )
        return plan, result

    def _skipped_rows(self, customer_id=None):
        with r.connection(self.path) as c:
            if customer_id is None:
                rows = c.execute(
                    'SELECT * FROM legacy_idcode_skipped_records ORDER BY barcode'
                ).fetchall()
            else:
                rows = c.execute(
                    'SELECT * FROM legacy_idcode_skipped_records WHERE customer_id=? ORDER BY barcode',
                    (customer_id,),
                ).fetchall()
        return [dict(row) for row in rows]

    def test_initialize_creates_skipped_table(self):
        with r.connection(self.path) as c:
            cols = {row[1] for row in c.execute('PRAGMA table_info(legacy_idcode_skipped_records)')}
        for name in (
            'id', 'customer_id', 'wearer_id', 'wearer_name', 'employee_code', 'site_name',
            'kid', 'service_label', 'barcode', 'old_product_code', 'old_product_name',
            'old_size', 'imported_at',
        ):
            self.assertIn(name, cols)

    def test_only_explicit_skip_rows_are_saved(self):
        rows = [
            _id_row(MasterCode='KEEP1', KID='K1', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
            _id_row(MasterCode='SKIP1', KID='K1', 商品コード='OPOLD', サイズ='LL', 登録年月日='2024-01-02'),
            _id_row(MasterCode='ERR1', KID='MISSING', 商品コード='OPOLD', サイズ='LL', 登録年月日='2024-01-03'),
        ]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        product_blob = _csv(
            [dict(商品コード='OPOLD', 商品名='旧ジャンパー', 削除フラグ='')],
            PROD_HEADERS,
        )
        plan, result = self._apply(
            blob,
            {'1|OP1': 10, '1|OPOLD': '__skip__'},
            {'1|OP1|M': 'M'},
            product_file=product_blob,
            product_filename='dbo_M_商品マスタ.csv',
        )
        self.assertEqual(plan['counts']['import_new'], 1)
        self.assertEqual(plan['counts']['skip_excluded'], 1)
        self.assertGreaterEqual(plan['counts']['errors'], 1)
        self.assertTrue(plan['can_apply'])
        self.assertFalse(plan['can_commit'])
        self.assertEqual(result['saved'], 1)
        saved = self._skipped_rows()
        self.assertEqual([row['barcode'] for row in saved], ['SKIP1'])
        row = saved[0]
        self.assertEqual(row['customer_id'], 1)
        self.assertEqual(row['wearer_id'], self.wearer_id)
        self.assertEqual(row['wearer_name'], '山田')
        self.assertEqual(row['employee_code'], 'E1')
        self.assertEqual(row['site_name'], '本店')
        self.assertEqual(row['kid'], 'K1')
        self.assertEqual(row['old_product_code'], 'OPOLD')
        self.assertEqual(row['old_product_name'], '旧ジャンパー')
        self.assertEqual(row['old_size'], 'LL')
        self.assertTrue(row['imported_at'])
        with r.connection(self.path) as c:
            barcodes = {item[0] for item in c.execute('SELECT barcode FROM units')}
            mapped = {
                item['old_product_code']: dict(item)
                for item in c.execute(
                    'SELECT old_product_code, customer_product_id, custom_item_key FROM legacy_idcode_product_map'
                )
            }
        self.assertEqual(barcodes, {'KEEP1'})
        self.assertIn('OP1', mapped)
        self.assertEqual(mapped['OPOLD']['customer_product_id'], 0)
        self.assertEqual(mapped['OPOLD']['custom_item_key'], idcode.SKIP_PRODUCT)

    def test_all_skip_can_commit_and_records_rows(self):
        rows = [
            _id_row(MasterCode='ALL1', KID='K1', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
            _id_row(MasterCode='ALL2', KID='K1', 商品コード='OPOLD', サイズ='LL', 登録年月日='2024-01-02'),
        ]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        plan, result = self._apply(blob, {'1|OP1': '__skip__', '1|OPOLD': '__skip__'})
        self.assertEqual(plan['counts']['import_new'], 0)
        self.assertEqual(plan['counts']['skip_excluded'], 2)
        self.assertTrue(plan['can_apply'])
        self.assertTrue(plan['can_commit'])
        self.assertEqual(result['saved'], 0)
        self.assertEqual([row['barcode'] for row in self._skipped_rows()], ['ALL1', 'ALL2'])
        with r.connection(self.path) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM units').fetchone()[0], 0)
            mapped = {
                item['old_product_code']: item['custom_item_key']
                for item in c.execute('SELECT old_product_code, custom_item_key FROM legacy_idcode_product_map')
            }
        self.assertEqual(mapped, {'OP1': idcode.SKIP_PRODUCT, 'OPOLD': idcode.SKIP_PRODUCT})

    def test_same_customer_barcode_upserts_without_duplicate(self):
        first = _xlsx([
            _id_row(MasterCode='UP1', KID='K1', 商品コード='OPOLD', サイズ='LL', 登録年月日='2024-01-01'),
        ], idcode.IDCODE_SHEET, ID_HEADERS)
        self._apply(first, {'1|OPOLD': '__skip__'})
        first_row = self._skipped_rows()[0]
        second = _xlsx([
            _id_row(MasterCode='UP1', KID='K1', 商品コード='OPNEW', サイズ='3L', 登録年月日='2024-02-01'),
        ], idcode.IDCODE_SHEET, ID_HEADERS)
        self._apply(second, {'1|OPNEW': '__skip__'})
        saved = self._skipped_rows()
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]['barcode'], 'UP1')
        self.assertEqual(saved[0]['old_product_code'], 'OPNEW')
        self.assertEqual(saved[0]['old_size'], '3L')
        self.assertGreaterEqual(saved[0]['imported_at'], first_row['imported_at'])

    def test_list_api_filters_customer_and_search(self):
        now = '2026-06-01T12:00:00'
        with r.connection(self.path) as c:
            c.execute(
                "INSERT INTO legacy_idcode_skipped_records("
                "customer_id,wearer_id,wearer_name,employee_code,site_name,kid,service_label,"
                "barcode,old_product_code,old_product_name,old_size,imported_at) VALUES"
                "(1,?,'山田','E1','本店','K1','レンタル','BC-A1','OPA','旧上着','M',?),"
                "(1,?,'山田','E1','本店','K1','レンタル','BC-A2','OPB','旧ズボン','L',?),"
                "(2,?,'佐藤','E2','','K2','レンタル','BC-B1','OPC','旧帽子','F',?)",
                (self.wearer_id, now, self.wearer_id, now, self.wearer_b_id, now),
            )
            c.commit()
        listed = r.get(self.path, self.data, dict(entity='idcode_skipped', customer_id='1'))
        self.assertEqual(listed['total'], 2)
        self.assertEqual({row['barcode'] for row in listed['rows']}, {'BC-A1', 'BC-A2'})
        searched = r.get(
            self.path, self.data,
            dict(entity='idcode_skipped', customer_id='1', q='ズボン'),
        )
        self.assertEqual(searched['total'], 2)
        self.assertEqual([row['barcode'] for row in searched['rows']], ['BC-A2'])
        by_site = r.get(
            self.path, self.data,
            dict(entity='idcode_skipped', customer_id='1', q='本店'),
        )
        self.assertEqual(len(by_site['rows']), 2)
        other = r.get(self.path, self.data, dict(entity='idcode_skipped', customer_id='2'))
        self.assertEqual(other['total'], 1)
        self.assertEqual(other['rows'][0]['barcode'], 'BC-B1')
        all_rows = r.get(self.path, self.data, dict(entity='idcode_skipped'))
        self.assertEqual(all_rows['total'], 3)
        self.assertEqual({item['customer_id']: item['count'] for item in all_rows['customers']}, {1: 2, 2: 1})
        self.assertEqual({row['customer_name'] for row in all_rows['rows']}, {'会社A', '会社B'})
        with self.assertRaises(PermissionError):
            r.get(self.path, dict(self.data, customers=[dict(id=1, name='会社A')]), dict(
                entity='idcode_skipped', customer_id='2',
            ))

    def test_reset_wearers_units_clears_skipped_records(self):
        blob = _xlsx([
            _id_row(MasterCode='RS1', KID='K1', 商品コード='OPOLD', サイズ='LL', 登録年月日='2024-01-01'),
        ], idcode.IDCODE_SHEET, ID_HEADERS)
        self._apply(blob, {'1|OPOLD': '__skip__'})
        self.assertEqual(len(self._skipped_rows()), 1)
        r.reset_wearers_units(
            self.path, {'confirm': '全消去'}, backup_dir=self.backup, user=self.owner,
        )
        self.assertEqual(self._skipped_rows(), [])
        with sqlite3.connect(self.path) as c:
            self.assertEqual(
                c.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='legacy_idcode_skipped_records'").fetchone()[0],
                1,
            )


if __name__ == '__main__':
    unittest.main()
