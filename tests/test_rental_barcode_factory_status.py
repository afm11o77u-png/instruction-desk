"""バーコード一覧の工場フラグ表示と、取り込み控え・新規発行の保存（ダミーデータのみ）。"""
from __future__ import annotations

import base64
import io
import json
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

import cleaning_sort
import web_requests
from rental_management import idcode_import as idcode
from rental_management import service as r


ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')
APP = (ROOT / 'rental_management' / 'app.js').read_text(encoding='utf-8')
DOM_JS = ROOT / 'tests' / 'test_rental_barcode_factory_status_dom.js'
APP_VERSION = '20261229_roster_dialog_product_name'
ID_HEADERS = list(idcode.REQUIRED_HEADERS)
STATUS_NAMES = {
    '0': '履歴無し',
    '1': '工場入荷',
    '2': '客先',
    '3': '染み抜き',
    '4': '染み抜き完了',
    '5': '修理中',
    '6': '修理完了',
    '7': '破損交換',
}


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


class BarcodeFactoryStatusTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.path = self.root / 'rental.sqlite3'
        self.sort = self.root / 'cleaning_sort.sqlite3'
        self.stock = self.root / 'stock.sqlite3'
        self.desk = self.root / 'desk.sqlite3'
        self.backup = self.root / 'backups'
        r.initialize(self.path)
        cleaning_sort.initialize(self.sort, self.path)
        with sqlite3.connect(self.stock) as stock:
            stock.executescript("""
            CREATE TABLE customers(id INTEGER, name TEXT, active INTEGER, kana TEXT DEFAULT '');
            CREATE TABLE products(id INTEGER, code TEXT, name TEXT, color TEXT, active INTEGER, merged_into_id INTEGER, category TEXT);
            CREATE TABLE product_sizes(id INTEGER, product_id INTEGER, label TEXT, sort_order INTEGER);
            CREATE TABLE customer_products(id INTEGER, customer_id INTEGER, product_id INTEGER, embroidery TEXT, active INTEGER);
            INSERT INTO customers(id, name, active) VALUES(1, 'ダミー顧客甲', 1);
            INSERT INTO products VALUES(1, 'A01', '白衣', '白', 1, NULL, '制服');
            INSERT INTO product_sizes VALUES(1, 1, 'M', 1);
            INSERT INTO customer_products VALUES(10, 1, 1, '', 1);
            """)
        self.desk_conn = sqlite3.connect(self.desk)
        self.desk_conn.row_factory = sqlite3.Row
        web_requests.schema(self.desk_conn)
        self.desk_conn.execute(
            "UPDATE web_request_org_settings SET payload=? WHERE id=1",
            (json.dumps({
                'nodes': [
                    {'id': 'co1', 'kind': 'company', 'name': 'ダミー顧客甲', 'customer_id': 1, 'parent_id': None},
                    {'id': 's1', 'kind': 'site', 'name': '本店', 'customer_id': 1, 'parent_id': 'co1'},
                ],
                'customer_scopes': [],
                'staff_scopes': [],
            }, ensure_ascii=False),),
        )
        self.desk_conn.commit()
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.floor = dict(id=2, name='現場担当', role='floor', manage=0, must_change=0)
        cleaning_sort.set_inbound_level(self.sort, self.floor, 'customer', self.stock)
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock)
        cleaning_sort.set_outbound_level(self.sort, self.floor, 'customer', self.stock)
        cleaning_sort.select_outbound_customer(self.sort, self.floor, 1, self.stock)
        self.data = dict(
            customers=[dict(id=1, name='ダミー顧客甲', customerCode='A')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='')],
            sites=[dict(id='s1', customer_id=1, name='本店')],
            presets=[],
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
                (cid, 10, 1, 8),
            )
            c.execute(
                "INSERT INTO wearers(customer_id,employee_code,name,status,site_id,version,created_at,updated_at,external_key) "
                "VALUES(1,'E1','ダミー太郎','在籍','s1',1,?,?,?)",
                (now, now, 'oldkid:K1'),
            )
            wid = c.execute('SELECT id FROM wearers').fetchone()[0]
            c.execute('INSERT INTO wearer_contracts VALUES(?,?)', (wid, cid))
            c.commit()
        self.contract_id = cid
        self.wearer_id = wid

    def tearDown(self):
        self.desk_conn.close()
        self.temp.cleanup()

    def save(self, body):
        return r.save(self.path, self.data, self.owner, body)

    def loans(self):
        return r.get(self.path, self.data, dict(entity='loans', customer_id=1, wearer_id=self.wearer_id))['rows']

    def flag(self, barcode):
        return cleaning_sort.factory_flag_of(self.sort, barcode)

    def stored_flag(self, barcode):
        with sqlite3.connect(self.sort) as c:
            row = c.execute('SELECT status FROM factory_flags WHERE barcode=?', (barcode,)).fetchone()
        return None if not row else row[0]

    def import_rows(self, rows):
        blob = _xlsx(rows)
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10}, size_map={'1|OP1|M': 'M'},
        ))
        result = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                file_hash=plan['file_hash'], product_file_hash='',
                product_map=plan['product_map'], size_map=plan['size_map'],
                expected=dict(
                    import_new=plan['counts']['import_new'],
                    import_update=plan['counts']['import_update'],
                    errors=plan['counts']['errors'],
                ),
            ),
            backup_dir=self.backup,
        )
        return plan, result

    def test_legacy_status_codes_map_to_display_names(self):
        for code, name in STATUS_NAMES.items():
            self.assertEqual(cleaning_sort.factory_flag_from_legacy_status(code), name)
            self.assertEqual(cleaning_sort.factory_flag_from_legacy_status(int(code)), name)
        self.assertEqual(cleaning_sort.factory_flag_from_legacy_status(''), '履歴無し')
        self.assertEqual(cleaning_sort.factory_flag_from_legacy_status('客先'), '客先')

    def test_idcode_import_saves_legacy_status_as_factory_flag(self):
        rows = [
            _id_row(MasterCode='BC0', KID='K1', 商品コード='OP1', サイズ='M', 状態フラグ='0', 返却フラグ='', 登録年月日='2024-01-01'),
            _id_row(MasterCode='BC1', KID='K1', 商品コード='OP1', サイズ='M', 状態フラグ='1', 返却フラグ='', 登録年月日='2024-01-02'),
            _id_row(MasterCode='BC2', KID='K1', 商品コード='OP1', サイズ='M', 状態フラグ='2', 返却フラグ='', 登録年月日='2024-01-03'),
            _id_row(MasterCode='BC7', KID='K1', 商品コード='OP1', サイズ='M', 状態フラグ='7', 返却フラグ='1', 登録年月日='2024-01-04'),
            _id_row(MasterCode='BCRET', KID='K1', 商品コード='OP1', サイズ='M', 状態フラグ='4', 返却フラグ='2', 登録年月日='2024-01-05'),
        ]
        plan, result = self.import_rows(rows)
        self.assertEqual(plan['counts']['import_new'], 5)
        self.assertEqual(result['saved'], 5)
        self.assertEqual(self.stored_flag('BC0'), '履歴無し')
        self.assertEqual(self.stored_flag('BC1'), '工場入荷')
        self.assertEqual(self.stored_flag('BC2'), '客先')
        self.assertEqual(self.stored_flag('BC7'), '破損交換')
        self.assertEqual(self.stored_flag('BCRET'), '染み抜き完了')
        by_barcode = {row['barcode']: row['factory_flag'] for row in self.loans()}
        self.assertEqual(by_barcode['BC0'], '履歴無し')
        self.assertEqual(by_barcode['BC1'], '工場入荷')
        self.assertEqual(by_barcode['BC2'], '客先')
        self.assertEqual(by_barcode['BC7'], '破損交換')
        self.assertEqual(by_barcode['BCRET'], '染み抜き完了')

    def test_already_imported_legacy_status_is_backfilled_without_overwrite(self):
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute(
                "INSERT INTO units(customer_id,asset_code,barcode,customer_product_id,product_id,size,status,"
                "acquired_date,notes,version,created_at,updated_at,external_key,ownership,wash_count,branch_no,"
                "relabel_needed,unreturned) VALUES(1,'RU-00000001','OLD1',10,1,'M','貸与中','','',1,?,?,?,'未確認',0,'',0,0)",
                (now, now, 'oldmc:OLD1'),
            )
            unit_id = c.execute("SELECT id FROM units WHERE barcode='OLD1'").fetchone()[0]
            c.execute(
                'INSERT INTO unit_legacy(unit_id,payload,created_at,updated_at) VALUES(?,?,?,?)',
                (unit_id, json.dumps({'状態フラグ': '5'}, ensure_ascii=False), now, now),
            )
            c.execute(
                "INSERT INTO units(customer_id,asset_code,barcode,customer_product_id,product_id,size,status,"
                "acquired_date,notes,version,created_at,updated_at,external_key,ownership,wash_count,branch_no,"
                "relabel_needed,unreturned) VALUES(1,'RU-00000002','OLD2',10,1,'M','貸与中','','',1,?,?,?,'未確認',0,'',0,0)",
                (now, now, 'oldmc:OLD2'),
            )
            unit2 = c.execute("SELECT id FROM units WHERE barcode='OLD2'").fetchone()[0]
            c.execute(
                'INSERT INTO unit_legacy(unit_id,payload,created_at,updated_at) VALUES(?,?,?,?)',
                (unit2, json.dumps({'状態フラグ': '2'}, ensure_ascii=False), now, now),
            )
            c.execute(
                'INSERT INTO loans(customer_id,unit_id,wearer_id,contract_id,issued_date,issued_snapshot,created_at,updated_at,relation_type) '
                'VALUES(1,?,?,?,?,?,?,?,?)',
                (unit_id, self.wearer_id, self.contract_id, '2026-01-01', '{}', now, now, '貸与'),
            )
            c.execute(
                'INSERT INTO loans(customer_id,unit_id,wearer_id,contract_id,issued_date,issued_snapshot,created_at,updated_at,relation_type) '
                'VALUES(1,?,?,?,?,?,?,?,?)',
                (unit2, self.wearer_id, self.contract_id, '2026-01-01', '{}', now, now, '貸与'),
            )
            c.commit()
        cleaning_sort.factory_flag_set(
            self.sort, self.path, self.stock, self.desk_conn, self.floor, 'OLD2', '修理完了',
        )
        self.assertIsNone(self.stored_flag('OLD1'))
        saved = cleaning_sort.backfill_factory_flags_from_legacy(self.sort, self.path)
        self.assertGreaterEqual(saved, 1)
        self.assertEqual(self.stored_flag('OLD1'), '修理中')
        self.assertEqual(self.stored_flag('OLD2'), '修理完了')
        cleaning_sort.initialize(self.sort, self.path)
        self.assertEqual(self.stored_flag('OLD1'), '修理中')
        self.assertEqual(self.stored_flag('OLD2'), '修理完了')
        by_barcode = {row['barcode']: row['factory_flag'] for row in self.loans()}
        self.assertEqual(by_barcode['OLD1'], '修理中')
        self.assertEqual(by_barcode['OLD2'], '修理完了')

    def test_issue_new_saves_no_history_flag(self):
        issued = self.save(dict(
            entity='loan', action='issue_new', customer_id=1, wearer_id=self.wearer_id,
            customer_product_id=10, size='M', issued_date='2026-11-01',
        ))
        self.assertEqual(self.stored_flag(issued['barcode']), '履歴無し')
        loan = next(row for row in self.loans() if row['barcode'] == issued['barcode'])
        self.assertEqual(loan['factory_flag'], '履歴無し')

    def test_inbound_outbound_and_manual_flag_update_list_status(self):
        self.import_rows([
            _id_row(MasterCode='FLOW1', KID='K1', 商品コード='OP1', サイズ='M', 状態フラグ='0', 返却フラグ='', 登録年月日='2024-01-01'),
        ])
        self.assertEqual(self.flag('FLOW1'), '履歴無し')
        cleaning_sort.record(self.sort, self.path, self.stock, self.desk_conn, self.floor, '入荷', 'FLOW1')
        self.assertEqual(self.flag('FLOW1'), '工場入荷')
        self.assertEqual(next(row['factory_flag'] for row in self.loans() if row['barcode'] == 'FLOW1'), '工場入荷')
        cleaning_sort.factory_flag_set(
            self.sort, self.path, self.stock, self.desk_conn, self.floor, 'FLOW1', '染み抜き',
        )
        self.assertEqual(next(row['factory_flag'] for row in self.loans() if row['barcode'] == 'FLOW1'), '染み抜き')
        cleaning_sort.record(self.sort, self.path, self.stock, self.desk_conn, self.floor, '出荷', 'FLOW1')
        self.assertEqual(self.flag('FLOW1'), '客先')
        self.assertEqual(next(row['factory_flag'] for row in self.loans() if row['barcode'] == 'FLOW1'), '客先')
        cleaning_sort.backfill_factory_flags_from_legacy(self.sort, self.path)
        self.assertEqual(self.stored_flag('FLOW1'), '客先')

    def test_barcode_without_flag_or_legacy_shows_no_history(self):
        unit = self.save(dict(
            entity='unit', customer_id=1, barcode='PLAIN1', customer_product_id=10,
            size='M', status='待機', ownership='自社所有',
        ))['id']
        self.save(dict(
            entity='loan', action='issue', unit_id=unit, wearer_id=self.wearer_id,
            contract_id=self.contract_id, issued_date='2026-11-01',
        ))
        self.assertIsNone(self.stored_flag('PLAIN1'))
        loan = next(row for row in self.loans() if row['barcode'] == 'PLAIN1')
        self.assertEqual(loan['factory_flag'], '履歴無し')

    def test_source_hooks_and_cache_version(self):
        self.assertIn(f'/rental/app.js?v={APP_VERSION}', HTML)
        self.assertIn('function loanFactoryFlagLabel', APP)
        self.assertIn('`<th>状態</th>`', APP)
        self.assertIn('loanFactoryFlagLabel(l)', APP)

    def test_barcode_factory_status_dom(self):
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
