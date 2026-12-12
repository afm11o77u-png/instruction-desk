"""識別コードマスタ取り込み・スキーマ7（ダミーデータのみ）。"""
import base64
import csv
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

from rental_management import service as r
from rental_management import idcode_import as idcode
from rental_management import legacy_import as legacy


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


class Schema7AndIdcodeTest(unittest.TestCase):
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
            cid = c.execute('SELECT id FROM contracts').fetchone()[0]
            c.execute('INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)', (cid, 10, 1, 3))
            c.execute(
                "INSERT INTO wearers(customer_id,employee_code,name,status,version,created_at,updated_at,external_key) "
                "VALUES(1,'E1','山田','在籍',1,?,?,?)",
                (now, now, 'oldkid:K1'),
            )
            wid = c.execute('SELECT id FROM wearers').fetchone()[0]
            c.execute('INSERT INTO wearer_contracts VALUES(?,?)', (wid, cid))
            c.commit()
        self.contract_id = cid
        self.wearer_id = wid

    def tearDown(self):
        self.temp.cleanup()

    def test_schema7_migrate_with_child_rows_and_backup(self):
        legacy_path = Path(self.temp.name) / 'from6.sqlite3'
        with sqlite3.connect(legacy_path) as c:
            c.execute('PRAGMA foreign_keys=ON')
            c.executescript("""
                CREATE TABLE rental_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                INSERT INTO rental_meta VALUES('schema_version','6');
                CREATE TABLE contracts(id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL,name TEXT NOT NULL,kind TEXT NOT NULL,start_date TEXT NOT NULL,end_date TEXT NOT NULL DEFAULT '',notes TEXT NOT NULL DEFAULT '',active INTEGER NOT NULL DEFAULT 1,source_ref TEXT UNIQUE,version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,external_key TEXT UNIQUE,service_type TEXT NOT NULL DEFAULT 'レンタル',default_ownership TEXT NOT NULL DEFAULT '自社所有',barcode_color TEXT NOT NULL DEFAULT '',name_color TEXT NOT NULL DEFAULT '');
                CREATE TABLE wearers(id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL,employee_code TEXT NOT NULL DEFAULT '',name TEXT NOT NULL,kana TEXT NOT NULL DEFAULT '',site_id TEXT,department TEXT NOT NULL DEFAULT '',contract_id INTEGER REFERENCES contracts(id),status TEXT NOT NULL DEFAULT '在籍',joined_date TEXT NOT NULL DEFAULT '',left_date TEXT NOT NULL DEFAULT '',size_notes TEXT NOT NULL DEFAULT '',notes TEXT NOT NULL DEFAULT '',version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,external_key TEXT UNIQUE,staff_code TEXT NOT NULL DEFAULT '',barcode_color TEXT NOT NULL DEFAULT '',name_color TEXT NOT NULL DEFAULT '',name_label TEXT NOT NULL DEFAULT '',service_start_date TEXT NOT NULL DEFAULT '');
                CREATE TABLE units(id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL,asset_code TEXT NOT NULL UNIQUE,barcode TEXT NOT NULL UNIQUE,customer_product_id INTEGER NOT NULL,product_id INTEGER NOT NULL,size TEXT NOT NULL,status TEXT NOT NULL DEFAULT '待機',acquired_date TEXT NOT NULL DEFAULT '',notes TEXT NOT NULL DEFAULT '',version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,external_key TEXT UNIQUE,ownership TEXT NOT NULL DEFAULT '未確認');
                CREATE TABLE loans(id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL,unit_id INTEGER NOT NULL REFERENCES units(id),wearer_id INTEGER NOT NULL REFERENCES wearers(id),contract_id INTEGER NOT NULL REFERENCES contracts(id),issued_date TEXT NOT NULL,returned_date TEXT,issued_snapshot TEXT NOT NULL,return_notes TEXT NOT NULL DEFAULT '',version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,relation_type TEXT NOT NULL DEFAULT '貸与');
                CREATE TABLE wearer_contracts(wearer_id INTEGER NOT NULL REFERENCES wearers(id),contract_id INTEGER NOT NULL REFERENCES contracts(id),PRIMARY KEY(wearer_id,contract_id));
                CREATE TABLE wearer_legacy(wearer_id INTEGER PRIMARY KEY REFERENCES wearers(id),kid TEXT UNIQUE,old_customer_code TEXT NOT NULL DEFAULT '',set_code TEXT NOT NULL DEFAULT '',move_to TEXT NOT NULL DEFAULT '',personal_code TEXT NOT NULL DEFAULT '',created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
                CREATE TABLE events(id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL,entity TEXT NOT NULL,entity_id INTEGER NOT NULL,action TEXT NOT NULL,actor TEXT NOT NULL,at TEXT NOT NULL,payload TEXT NOT NULL);
                INSERT INTO contracts(id,customer_id,name,kind,start_date,created_at,updated_at) VALUES(1,1,'C','個人レンタル','2020-01-01','t','t');
                INSERT INTO wearers(id,customer_id,employee_code,name,created_at,updated_at) VALUES(1,1,'E','人','t','t');
                INSERT INTO units(id,customer_id,asset_code,barcode,customer_product_id,product_id,size,created_at,updated_at) VALUES(1,1,'RU-1','BC1',10,1,'M','t','t');
                INSERT INTO loans(id,customer_id,unit_id,wearer_id,contract_id,issued_date,issued_snapshot,created_at,updated_at) VALUES(1,1,1,1,1,'2020-01-01','{}','t','t');
                INSERT INTO wearer_contracts VALUES(1,1);
                INSERT INTO wearer_legacy(wearer_id,kid,created_at,updated_at) VALUES(1,'K','t','t');
            """)
            self.assertEqual(list(c.execute('PRAGMA foreign_key_check')), [])
            c.commit()
        r.initialize(legacy_path)
        backups = list((Path(self.temp.name) / 'backups').glob('rental-before-schema7-*.sqlite3'))
        self.assertTrue(backups)
        with r.connection(legacy_path) as c:
            self.assertEqual(c.execute("SELECT value FROM rental_meta WHERE key='schema_version'").fetchone()[0], '7')
            cols = {row[1] for row in c.execute('PRAGMA table_info(units)')}
            for name in ('inseam_cm', 'wash_count', 'branch_no', 'relabel_needed'):
                self.assertIn(name, cols)
            self.assertEqual(list(c.execute('PRAGMA foreign_key_check')), [])
            self.assertEqual(c.execute('SELECT barcode FROM units WHERE id=1').fetchone()[0], 'BC1')
            self.assertEqual(c.execute('SELECT wearer_id FROM loans WHERE id=1').fetchone()[0], 1)

    def test_return_flags_and_errors(self):
        rows = [
            _id_row(MasterCode='MC1', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='', 登録年月日='2024-01-01', 洗濯回数='2', 総丈='78'),
            _id_row(MasterCode='MC2', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='1', 登録年月日='2024-01-02'),
            _id_row(MasterCode='MC3', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='2', 登録年月日='2024-01-03', 最終入荷日='2024-02-01'),
            _id_row(MasterCode='MC4', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='3', 登録年月日='2024-01-04'),
            _id_row(MasterCode='MC5', KID='K1', 商品コード='OP1', サイズ='M', 廃棄日='2024-03-01', 登録年月日='2024-01-05'),
            _id_row(MasterCode='MC6', KID='K1', 商品コード='OP1', サイズ='M', 削除フラグ='1'),
            _id_row(MasterCode='MC7', KID='MISSING', 商品コード='OP1', サイズ='M'),
            _id_row(MasterCode='DUP', KID='K1', 商品コード='OP1', サイズ='M'),
            _id_row(MasterCode='DUP', KID='K1', 商品コード='OP1', サイズ='M'),
        ]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10}, size_map={'1|OP1|M': 'M'},
        ))
        self.assertEqual(plan['counts']['deleted'], 1)
        self.assertGreaterEqual(plan['counts']['errors'], 3)  # missing kid + 2 dups
        self.assertEqual(plan['counts']['import_new'], 5)
        by_reason = {item['reason']: item for item in plan['error_summary']}
        self.assertEqual(by_reason['KIDに対応する着用者がありません']['count'], 1)
        self.assertEqual(by_reason['KIDに対応する着用者がありません']['customer_name'], '')
        self.assertEqual(by_reason['KIDに対応する着用者がありません']['contract_names'], [])
        self.assertEqual(by_reason['KIDに対応する着用者がありません']['product_label'], '')
        self.assertEqual(by_reason['ファイル内でMasterCodeが重複しています']['count'], 2)
        self.assertEqual(sum(item['count'] for item in plan['error_summary']), plan['counts']['errors'])
        self.assertTrue(plan['can_apply'])
        result = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                file_hash=plan['file_hash'], product_file_hash='',
                product_map=plan['product_map'], size_map=plan['size_map'],
                expected=dict(import_new=5, import_update=0, errors=plan['counts']['errors']),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], 5)
        with r.connection(self.path) as c:
            by_bc = {row['barcode']: dict(row) for row in c.execute('SELECT * FROM units')}
            self.assertEqual(by_bc['MC1']['wash_count'], 2)
            self.assertEqual(by_bc['MC1']['inseam_cm'], 78)
            self.assertEqual(by_bc['MC4']['relabel_needed'], 1)
            self.assertEqual(by_bc['MC5']['status'], '廃棄')
            loans = {row['unit_id']: dict(row) for row in c.execute('SELECT * FROM loans')}
            closed = [u for u in by_bc.values() if u['barcode'] in ('MC3', 'MC5')]
            for u in closed:
                self.assertIsNotNone(loans[u['id']]['returned_date'])
            active = [u for u in by_bc.values() if u['barcode'] in ('MC1', 'MC2', 'MC4')]
            for u in active:
                self.assertIsNone(loans[u['id']]['returned_date'])

    def test_product_map_persists(self):
        rows = [_id_row(MasterCode='MX1', KID='K1', 商品コード='OPZ', サイズ='L', 登録年月日='2024-01-01')]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OPZ': 10}, size_map={'1|OPZ|L': 'L'},
        ))
        idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                file_hash=plan['file_hash'], product_file_hash='',
                product_map={'1|OPZ': 10}, size_map={'1|OPZ|L': 'L'},
                expected=dict(import_new=1, import_update=0, errors=0),
            ),
            backup_dir=self.backup,
        )
        again = idcode.preview(self.path, self.data, dict(file=_b64(blob), filename='id.xlsx'))
        self.assertEqual(again['product_map'].get('1|OPZ'), 10)
        self.assertEqual(again['size_map'].get('1|OPZ|L'), 'L')
        # existing barcode conflict
        self.assertEqual(again['counts']['skip_conflict'], 1)

    def test_unresolved_size_rows_list_source_line_numbers(self):
        rows = [
            _id_row(MasterCode='R1', KID='K1', 商品コード='OP1', サイズ='LL', 登録年月日='2024-01-01'),
            _id_row(MasterCode='R2', KID='K1', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-02'),
            _id_row(MasterCode='R3', KID='K1', 商品コード='OP1', サイズ='LL', 登録年月日='2024-01-03'),
            _id_row(MasterCode='R4', KID='K1', 商品コード='OP1', サイズ='LL', 登録年月日='2024-01-04'),
        ]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10},
        ))
        group = next(g for g in plan['product_groups'] if g['old_product_code'] == 'OP1')
        by_old = {s['old_size']: s for s in group['sizes']}
        self.assertTrue(by_old['LL']['needs_pick'])
        self.assertEqual(by_old['LL']['size'], idcode.KEEP_OLD_SIZE)
        self.assertIn(idcode.KEEP_OLD_SIZE, by_old['LL']['options'])
        self.assertEqual(by_old['LL']['rows'], [2, 4, 5])
        self.assertFalse(by_old['M']['needs_pick'])
        self.assertEqual(by_old['M']['size'], 'M')
        self.assertEqual(by_old['M']['rows'], [3])
        self.assertEqual(plan['counts']['off_master_size'], 3)
        self.assertEqual(plan['counts']['unresolved_sizes'], 0)
        self.assertEqual(plan['counts']['import_new'], 4)
        self.assertTrue(plan['can_apply'])

    def test_keep_old_size_imports_and_persists(self):
        rows = [
            _id_row(MasterCode='KOLD1', KID='K1', 商品コード='OP1', サイズ='LL', 登録年月日='2024-01-01'),
            _id_row(MasterCode='KOLD2', KID='K1', 商品コード='OP1', サイズ='m', 登録年月日='2024-01-02'),
        ]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10},
        ))
        self.assertEqual(plan['size_map'].get('1|OP1|LL'), idcode.KEEP_OLD_SIZE)
        self.assertEqual(plan['size_map'].get('1|OP1|m'), 'M')
        self.assertEqual(plan['counts']['off_master_size'], 1)
        result = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                file_hash=plan['file_hash'], product_file_hash='',
                product_map=plan['product_map'], size_map=plan['size_map'],
                expected=dict(import_new=2, import_update=0, errors=0),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], 2)
        with r.connection(self.path) as c:
            by_bc = {row['barcode']: dict(row) for row in c.execute('SELECT barcode,size FROM units')}
            self.assertEqual(by_bc['KOLD1']['size'], 'LL')
            self.assertEqual(by_bc['KOLD2']['size'], 'M')
            stored = c.execute(
                'SELECT size FROM legacy_idcode_size_map WHERE customer_id=1 AND old_product_code=? AND old_size=?',
                ('OP1', 'LL'),
            ).fetchone()[0]
            self.assertEqual(stored, idcode.KEEP_OLD_SIZE)
        again = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10},
        ))
        self.assertEqual(again['size_map'].get('1|OP1|LL'), idcode.KEEP_OLD_SIZE)
        # New barcodes so size choices appear with the saved keep-old selection.
        rows2 = [
            _id_row(MasterCode='KOLD3', KID='K1', 商品コード='OP1', サイズ='LL', 登録年月日='2024-02-01'),
        ]
        blob2 = _xlsx(rows2, idcode.IDCODE_SHEET, ID_HEADERS)
        plan2 = idcode.preview(self.path, self.data, dict(
            file=_b64(blob2), filename='id2.xlsx',
            product_map={'1|OP1': 10},
        ))
        group = next(g for g in plan2['product_groups'] if g['old_product_code'] == 'OP1')
        by_old = {s['old_size']: s for s in group['sizes']}
        self.assertEqual(by_old['LL']['size'], idcode.KEEP_OLD_SIZE)
        self.assertTrue(by_old['LL']['needs_pick'])

    def test_product_not_on_wearer_contract_errors_only_that_row(self):
        self.data['products'].append(dict(id=2, code='P2', name='パンツ在庫', color='紺', sizes=['M']))
        self.data['handles'].append(dict(id=20, customer_id=1, product_id=2, embroidery=''))
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,'夏契約','個人レンタル','2026-01-01','','',1,NULL,1,?,?,NULL,'レンタル')",
                (now, now),
            )
            extra = c.execute("SELECT id FROM contracts WHERE name='夏契約'").fetchone()[0]
            c.execute('INSERT INTO wearer_contracts VALUES(?,?)', (self.wearer_id, extra))
            c.commit()
        rows = [
            _id_row(MasterCode='OK1', KID='K1', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
            _id_row(MasterCode='BAD1', KID='K1', 商品コード='OP2', サイズ='M', 登録年月日='2024-01-02'),
        ]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10, '1|OP2': 20},
            size_map={'1|OP1|M': 'M', '1|OP2|M': 'M'},
        ))
        reasons = [e['reason'] for e in plan['errors']]
        self.assertEqual(reasons, ['この顧客の契約に登録された商品ではありません'])
        self.assertNotIn('customer_name', plan['errors'][0])
        summary = plan['error_summary']
        self.assertEqual(len(summary), 1)
        self.assertEqual(summary[0]['reason'], 'この顧客の契約に登録された商品ではありません')
        self.assertEqual(summary[0]['customer_name'], '会社A')
        self.assertEqual(summary[0]['contract_names'], [])
        self.assertEqual(summary[0]['product_label'], 'OP2 → P2 / パンツ在庫')
        self.assertEqual(summary[0]['count'], 1)
        self.assertEqual(sum(item['count'] for item in summary), plan['counts']['errors'])
        self.assertEqual(plan['counts']['import_new'], 1)
        self.assertEqual(plan['counts']['errors'], 1)
        result = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                file_hash=plan['file_hash'], product_file_hash='',
                product_map=plan['product_map'], size_map=plan['size_map'],
                expected=dict(import_new=1, import_update=0, errors=1),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], 1)
        with r.connection(self.path) as c:
            barcodes = {row[0] for row in c.execute('SELECT barcode FROM units')}
            self.assertIn('OK1', barcodes)
            self.assertNotIn('BAD1', barcodes)

    def test_error_summary_when_wearer_has_no_contract(self):
        self.data['customers'].append(dict(id=2, name='会社B', customerCode='B'))
        self.data['handles'].append(dict(id=30, customer_id=2, product_id=1, embroidery=''))
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute(
                "INSERT INTO wearers(customer_id,employee_code,name,status,version,created_at,updated_at,external_key) "
                "VALUES(1,'E2','佐藤','在籍',1,?,?,?)",
                (now, now, 'oldkid:K2'),
            )
            c.execute(
                "INSERT INTO wearers(customer_id,employee_code,name,status,version,created_at,updated_at,external_key) "
                "VALUES(2,'E9','鈴木','在籍',1,?,?,?)",
                (now, now, 'oldkid:K9'),
            )
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,'空契約','個人レンタル','2026-01-01','','',1,NULL,1,?,?,NULL,'レンタル')",
                (now, now),
            )
            empty_contract = c.execute("SELECT id FROM contracts WHERE name='空契約'").fetchone()[0]
            c.execute(
                "INSERT INTO wearers(customer_id,employee_code,name,status,version,created_at,updated_at,external_key) "
                "VALUES(1,'E3','空井','在籍',1,?,?,?)",
                (now, now, 'oldkid:K3'),
            )
            empty_wearer = c.execute("SELECT id FROM wearers WHERE external_key='oldkid:K3'").fetchone()[0]
            c.execute('INSERT INTO wearer_contracts VALUES(?,?)', (empty_wearer, empty_contract))
            c.commit()
        rows = [
            _id_row(MasterCode='NC1', KID='K2', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
            _id_row(MasterCode='NC2', KID='K2', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-02'),
            _id_row(MasterCode='NB1', KID='K9', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-03'),
            _id_row(MasterCode='EL1', KID='K3', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-04'),
            _id_row(MasterCode='NOKID', KID='', 商品コード='OP1', サイズ='M'),
            _id_row(MasterCode='BADFLAG', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='9'),
        ]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10, '2|OP1': 30},
            size_map={'1|OP1|M': 'M', '2|OP1|M': 'M'},
        ))
        # 契約が1件に決まる行は、着用者に事前の紐づけがなくても取り込む。
        self.assertEqual(plan['counts']['errors'], 3)
        self.assertEqual(plan['counts']['import_new'], 3)
        reasons = [e['reason'] for e in plan['errors']]
        self.assertNotIn('着用者に契約が紐づいていません', reasons)
        self.assertNotIn('対応商品が着用者の契約にありません', reasons)
        self.assertEqual(reasons.count('この顧客の契約に登録された商品ではありません'), 1)
        summary = plan['error_summary']
        self.assertEqual([item['count'] for item in summary], sorted((item['count'] for item in summary), reverse=True))
        self.assertEqual(sum(item['count'] for item in summary), plan['counts']['errors'])
        missing = next(item for item in summary if item['reason'] == 'この顧客の契約に登録された商品ではありません')
        self.assertEqual(missing['customer_name'], '会社B')
        self.assertEqual(missing['contract_names'], [])
        self.assertEqual(missing['product_label'], 'OP1 → P1 / 白衣WEB')
        self.assertEqual(missing['count'], 1)
        for reason in ('KIDが空です', '返却フラグの値が解釈できません'):
            item = next(row for row in summary if row['reason'] == reason)
            self.assertEqual(item['count'], 1)
            self.assertEqual(item['customer_name'], '')
            self.assertEqual(item['contract_names'], [])
            self.assertEqual(item['product_label'], '')
        idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                file_hash=plan['file_hash'], product_file_hash='',
                product_map=plan['product_map'], size_map=plan['size_map'],
                expected=dict(import_new=3, import_update=0, errors=3),
            ),
            backup_dir=self.backup,
        )
        with r.connection(self.path) as c:
            loans = {
                row['barcode']: row['contract_id']
                for row in c.execute(
                    'SELECT u.barcode, l.contract_id FROM loans l JOIN units u ON u.id=l.unit_id'
                )
            }
            self.assertEqual(set(loans), {'NC1', 'NC2', 'EL1'})
            self.assertTrue(all(contract_id == self.contract_id for contract_id in loans.values()))

    def test_error_summary_totals_match_when_errors_exceed_preview_cap(self):
        rows = [_id_row(MasterCode='', KID='K1', 商品コード='OP1', サイズ='M')]
        rows += [
            _id_row(MasterCode=f'M{i:04d}', KID='NOBODY', 商品コード='OP1', サイズ='M')
            for i in range(205)
        ]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        plan = idcode.preview(self.path, self.data, dict(file=_b64(blob), filename='id.xlsx'))
        self.assertEqual(plan['counts']['errors'], 206)
        self.assertEqual(len(plan['errors']), 200)
        self.assertEqual(plan['error_overflow'], 6)
        self.assertEqual(set(plan['errors'][0]), {'row', 'reason'})
        summary = plan['error_summary']
        self.assertEqual(sum(item['count'] for item in summary), plan['counts']['errors'])
        self.assertEqual([item['count'] for item in summary], sorted((item['count'] for item in summary), reverse=True))
        by_reason = {item['reason']: item['count'] for item in summary}
        self.assertEqual(by_reason['KIDに対応する着用者がありません'], 205)
        self.assertEqual(by_reason['MasterCodeが空です'], 1)
        self.assertGreater(summary[0]['count'], summary[-1]['count'])

    def _contract_file(self, rows):
        return _xlsx(rows, legacy.CONTRACT_SHEET, ['KID', '契約区分', '削除フラグ'])

    def _add_contract(self, name, service_type, customer_product_id, product_id):
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,?,?,'2026-01-01','','',1,NULL,1,?,?,NULL,?)",
                (name, 'その他', now, now, service_type),
            )
            cid = c.execute('SELECT id FROM contracts WHERE name=?', (name,)).fetchone()[0]
            c.execute(
                'INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)',
                (cid, customer_product_id, product_id, 1),
            )
            c.commit()
        return cid

    def test_contract_master_imports_matching_contract_without_prior_link(self):
        self.data['products'].append(dict(id=2, code='P2', name='CL衣', color='', sizes=['M']))
        self.data['handles'].append(dict(id=20, customer_id=1, product_id=2, embroidery=''))
        cl = self._add_contract('CL契約', 'クリーニングのみ', 20, 2)
        lease = self._add_contract('リース契約', 'リース', 10, 1)
        with r.connection(self.path) as c:
            c.execute('DELETE FROM wearer_contracts')
            c.execute('UPDATE wearers SET contract_id=NULL')
            c.execute('INSERT INTO wearer_contracts VALUES(?,?)', (self.wearer_id, lease))
            c.commit()
        rows = [_id_row(MasterCode='MR1', KID='K1', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01')]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        contract = self._contract_file([
            dict(KID='K1', 契約区分='P', 削除フラグ=''),
            dict(KID='GONE', 契約区分='P', 削除フラグ='1'),
            dict(KID='LEASED', 契約区分='R', 削除フラグ=''),
        ])
        bare = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            contract_file=_b64(contract), contract_filename='contract.xlsx',
            product_map={'1|OP1': 10}, size_map={'1|OP1|M': 'M'},
        ))
        group = bare['product_groups'][0]
        self.assertEqual(group['service_label'], 'レンタル')
        self.assertEqual(group['customer_product_id'], 10)
        self.assertNotIn('contract_id', group)
        self.assertEqual(bare['errors'], [])
        self.assertEqual(bare['product_map']['1|OP1'], 10)
        self.assertNotIsInstance(bare['product_map']['1|OP1'], dict)
        by_product = {h['customer_product_id']: h for h in bare['handles'] if h['customer_id'] == 1}
        self.assertEqual(set(by_product), {10, 20})
        self.assertEqual(by_product[10]['service_types'], ['レンタル', 'リース'])
        self.assertEqual(by_product[10]['label'], 'P1 ／ 白衣WEB ／ 白')
        self.assertNotIn('contract_id', by_product[10])
        self.assertEqual(by_product[20]['service_types'], ['CL'])
        self.assertEqual(by_product[20]['color'], '')
        self.assertEqual(by_product[20]['embroidery'], '')
        self.assertEqual(by_product[20]['label'], 'P2 ／ CL衣')
        self.assertNotIn('／ ／', by_product[20]['label'])
        self.assertEqual(by_product[20]['search'], 'P2 CL衣')
        mismatch = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            contract_file=_b64(contract), contract_filename='contract.xlsx',
            product_map={'1|レンタル|OP1': dict(contract_id=cl, customer_product_id=20)},
            size_map={'1|OP1|M': 'M'},
        ))
        self.assertEqual([e['reason'] for e in mismatch['errors']], ['この顧客の契約に登録された商品ではありません'])
        self.assertEqual(mismatch['error_summary'][0]['customer_name'], '会社A')
        self.assertEqual(mismatch['error_summary'][0]['contract_names'], [])
        self.assertEqual(mismatch['product_map']['1|レンタル|OP1'], 20)
        ignored = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            contract_file=_b64(contract), contract_filename='contract.xlsx',
            product_map={'1|レンタル|OP1': dict(contract_id=cl, customer_product_id=10)},
            size_map={'1|OP1|M': 'M'},
        ))
        self.assertEqual(ignored['counts']['errors'], 0)
        self.assertEqual(ignored['counts']['import_new'], 1)
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            contract_file=_b64(contract), contract_filename='contract.xlsx',
            product_map={'1|レンタル|OP1': 10},
            size_map={'1|OP1|M': 'M'},
        ))
        self.assertTrue(plan['can_apply'])
        self.assertEqual(plan['counts']['import_new'], 1)
        self.assertEqual(plan['product_groups'][0]['selected_label'], 'P1 ／ 白衣WEB ／ 白')
        result = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                contract_file=_b64(contract), contract_filename='contract.xlsx',
                file_hash=plan['file_hash'], product_file_hash='', contract_file_hash=plan['contract_file_hash'],
                product_map={'1|レンタル|OP1': dict(contract_id=cl, customer_product_id=10)},
                size_map=plan['size_map'],
                expected=dict(import_new=1, import_update=0, errors=0),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], 1)
        with r.connection(self.path) as c:
            loan = dict(c.execute('SELECT contract_id,relation_type,wearer_id FROM loans').fetchone())
            self.assertEqual(loan['relation_type'], '貸与')
            self.assertEqual(loan['contract_id'], self.contract_id)
            self.assertNotEqual(loan['contract_id'], lease)
            self.assertNotEqual(loan['contract_id'], cl)
            self.assertEqual(loan['wearer_id'], self.wearer_id)
            links = [row[0] for row in c.execute('SELECT contract_id FROM wearer_contracts WHERE wearer_id=?', (self.wearer_id,))]
            self.assertEqual(set(links), {lease, self.contract_id})

    def test_one_wearer_keeps_rental_and_cl_barcodes(self):
        self.data['products'].append(dict(id=2, code='P2', name='CL衣', color='', sizes=['M']))
        self.data['handles'].append(dict(id=20, customer_id=1, product_id=2, embroidery=''))
        cl = self._add_contract('CL契約', 'クリーニングのみ', 20, 2)
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute('DELETE FROM wearer_contracts')
            c.execute('UPDATE wearers SET contract_id=NULL')
            # 同じ着用者を、レンタル側KID（external_key）とCL側KID（legacy）の両方から引く。
            c.execute(
                'INSERT INTO wearer_legacy(wearer_id,kid,old_customer_code,set_code,move_to,personal_code,created_at,updated_at) '
                'VALUES(?,?,?,?,?,?,?,?)',
                (self.wearer_id, 'KO', '', '', '', '', now, now),
            )
            c.commit()
        rows = [
            _id_row(MasterCode='MR1', KID='K1', 商品コード='OP-R', サイズ='M', 登録年月日='2024-01-01'),
            _id_row(MasterCode='MC1', KID='KO', 商品コード='OP-C', サイズ='M', 登録年月日='2024-01-02'),
        ]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        contract = self._contract_file([
            dict(KID='K1', 契約区分='P', 削除フラグ=''),
            dict(KID='KO', 契約区分='O', 削除フラグ=''),
        ])
        product_map = {
            '1|レンタル|OP-R': dict(contract_id=self.contract_id, customer_product_id=10),
            '1|CL|OP-C': dict(contract_id=cl, customer_product_id=20),
        }
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            contract_file=_b64(contract), contract_filename='contract.xlsx',
            product_map=product_map,
            size_map={'1|OP-R|M': 'M', '1|OP-C|M': 'M'},
        ))
        by_code = {g['old_product_code']: g['service_label'] for g in plan['product_groups']}
        self.assertEqual(by_code, {'OP-C': 'CL', 'OP-R': 'レンタル'})
        self.assertEqual(plan['counts']['errors'], 0)
        self.assertEqual(plan['counts']['import_new'], 2)
        self.assertTrue(plan['can_apply'])
        idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                contract_file=_b64(contract), contract_filename='contract.xlsx',
                file_hash=plan['file_hash'], product_file_hash='', contract_file_hash=plan['contract_file_hash'],
                product_map=plan['product_map'], size_map=plan['size_map'],
                expected=dict(import_new=2, import_update=0, errors=0),
            ),
            backup_dir=self.backup,
        )
        wearers = r.get(self.path, self.data, dict(entity='wearers'))['rows']
        self.assertEqual(len(wearers), 1)
        self.assertEqual(set(wearers[0]['contract_ids']), {self.contract_id, cl})
        with r.connection(self.path) as c:
            loans = {
                row['barcode']: dict(row)
                for row in c.execute(
                    'SELECT u.barcode, l.contract_id, l.relation_type, l.wearer_id '
                    'FROM loans l JOIN units u ON u.id=l.unit_id'
                )
            }
            self.assertEqual(loans['MR1']['relation_type'], '貸与')
            self.assertEqual(loans['MR1']['contract_id'], self.contract_id)
            self.assertEqual(loans['MC1']['relation_type'], '着用登録')
            self.assertEqual(loans['MC1']['contract_id'], cl)
            self.assertEqual(loans['MR1']['wearer_id'], self.wearer_id)
            self.assertEqual(loans['MC1']['wearer_id'], self.wearer_id)

    def test_preview_handles_only_products_on_customer_contracts(self):
        self.data['customers'].append(dict(id=2, name='会社B', customerCode='B'))
        self.data['products'].extend([
            dict(id=2, code='P2', name='パンツ在庫', color='紺', sizes=['M']),
            dict(id=3, code='P3', name='帽子在庫', color='黒', sizes=['F']),
        ])
        self.data['handles'].extend([
            dict(id=20, customer_id=1, product_id=2, embroidery=''),
            dict(id=30, customer_id=1, product_id=3, embroidery='ネーム'),
            dict(id=40, customer_id=2, product_id=1, embroidery=''),
            dict(id=41, customer_id=2, product_id=2, embroidery=''),
        ])
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,'夏契約','個人レンタル','2026-01-01','','',1,NULL,1,?,?,NULL,'レンタル')",
                (now, now),
            )
            summer = c.execute("SELECT id FROM contracts WHERE name='夏契約'").fetchone()[0]
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,'契約','個人レンタル','2026-01-01','','',1,NULL,1,?,?,NULL,'レンタル')",
                (now, now),
            )
            duplicate = c.execute(
                "SELECT id FROM contracts WHERE name='契約' AND id!=?",
                (self.contract_id,),
            ).fetchone()[0]
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(2,'B契約','個人レンタル','2026-01-01','','',1,NULL,1,?,?,NULL,'レンタル')",
                (now, now),
            )
            other = c.execute("SELECT id FROM contracts WHERE name='B契約'").fetchone()[0]
            c.execute('INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)', (self.contract_id, 30, 3, 1))
            c.execute('INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)', (summer, 30, 3, 1))
            c.execute('INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)', (duplicate, 30, 3, 1))
            c.execute('INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)', (other, 40, 1, 1))
            c.commit()
        rows = [_id_row(MasterCode='MX1', KID='K1', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01')]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        with r.connection(self.path) as c:
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,'CL帽子','その他','2026-01-01','','',1,NULL,1,?,?,NULL,'クリーニングのみ')",
                (now, now),
            )
            cleaning = c.execute("SELECT id FROM contracts WHERE name='CL帽子'").fetchone()[0]
            c.execute('INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)', (cleaning, 30, 3, 1))
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,'停止契約','個人レンタル','2026-01-01','','',0,NULL,1,?,?,NULL,'レンタル')",
                (now, now),
            )
            stopped = c.execute("SELECT id FROM contracts WHERE name='停止契約'").fetchone()[0]
            c.execute('INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)', (stopped, 20, 2, 1))
            c.commit()
        plan = idcode.preview(self.path, self.data, dict(file=_b64(blob), filename='id.xlsx'))
        self.assertEqual(
            [(h['customer_id'], h['customer_product_id']) for h in plan['handles']],
            [(1, 10), (2, 40), (1, 30)],
        )
        by_product = {(h['customer_id'], h['customer_product_id']): h for h in plan['handles']}
        coat = by_product[(1, 10)]
        self.assertEqual(coat['code'], 'P1')
        self.assertEqual(coat['name'], '白衣WEB')
        self.assertEqual(coat['color'], '白')
        self.assertEqual(coat['embroidery'], '')
        self.assertEqual(coat['service_types'], ['レンタル'])
        self.assertEqual(coat['label'], 'P1 ／ 白衣WEB ／ 白')
        self.assertEqual(coat['search'], 'P1 白衣WEB 白')
        self.assertNotIn('contract_id', coat)
        self.assertNotIn('contract_name', coat)
        hat = by_product[(1, 30)]
        self.assertEqual(hat['code'], 'P3')
        self.assertEqual(hat['color'], '黒')
        self.assertEqual(hat['embroidery'], 'ネーム')
        self.assertEqual(hat['service_types'], ['レンタル', 'CL'])
        self.assertEqual(hat['label'], 'P3 ／ 帽子在庫 ／ 黒 ／ ネーム')
        self.assertEqual(hat['search'], 'P3 帽子在庫 黒 ネーム')
        self.assertEqual(sum(1 for h in plan['handles'] if h['customer_product_id'] == 30), 1)
        branch = by_product[(2, 40)]
        self.assertEqual(branch['color'], '白')
        self.assertEqual(branch['embroidery'], '')
        self.assertEqual(branch['label'], 'P1 ／ 白衣WEB ／ 白')
        self.assertEqual(branch['search'], 'P1 白衣WEB 白')
        self.assertEqual(branch['service_types'], ['レンタル'])
        on_contract = {h['customer_product_id'] for h in plan['handles']}
        self.assertNotIn(20, on_contract)
        self.assertNotIn(41, on_contract)
        self.assertLess(plan['handles'].index(coat), plan['handles'].index(branch))
        self.assertLess(plan['handles'].index(branch), plan['handles'].index(hat))

    def test_auto_contract_follows_site_then_link_then_smallest_and_memory(self):
        now = '2026-01-01T00:00:00'
        org = dict(
            version=1,
            nodes=[
                dict(id='co', kind='company', name='会社A', customer_id=1, parent_id=None),
                dict(id='site-a', kind='site', name='札幌', customer_id=1, parent_id='co'),
                dict(id='site-b', kind='site', name='函館', customer_id=1, parent_id='co'),
                dict(id='site-c', kind='site', name='旭川', customer_id=1, parent_id='co'),
                dict(id='area', kind='area', name='道東', customer_id=1, parent_id='co'),
                dict(id='site-d', kind='site', name='帯広', customer_id=1, parent_id='area'),
            ],
        )
        self.data['common_contracts'] = [
            dict(ref='scope:site-a:r', customer_id=1, node_id='site-a', department='営業部',
                 contract=dict(active=True, service_type='レンタル')),
            dict(ref='scope:site-b:r', customer_id=1, node_id='site-b', department='営業部',
                 contract=dict(active=True, service_type='レンタル')),
            dict(ref='scope:site-c:miss', customer_id=1, node_id='site-c', department='総務部',
                 contract=dict(active=True, service_type='レンタル')),
            dict(ref='scope:area:r', customer_id=1, node_id='area', department='営業部',
                 contract=dict(active=True, service_type='レンタル')),
            dict(ref='scope:site-off:r', customer_id=1, node_id='site-a', department='営業部',
                 contract=dict(active=False, service_type='レンタル')),
        ]
        self.data['products'].append(dict(id=2, code='P2', name='対象外', color='', sizes=['M']))
        self.data['handles'].append(dict(id=20, customer_id=1, product_id=2, embroidery=''))

        def add_contract(c, name, service, ref, active, hid):
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,?,?,'2026-01-01','','',?,?,1,?,?,?,?)",
                (name, '個人レンタル', active, ref, now, now, 'common:' + ref, service),
            )
            cid = c.execute('SELECT id FROM contracts WHERE source_ref=?', (ref,)).fetchone()[0]
            if hid:
                c.execute(
                    'INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)',
                    (cid, hid, 1, 1),
                )
            return cid

        def add_wearer(c, code, name, kid, site, department):
            c.execute(
                "INSERT INTO wearers(customer_id,employee_code,name,site_id,department,status,version,created_at,updated_at,external_key) "
                "VALUES(1,?,?,?,?,'在籍',1,?,?,?)",
                (code, name, site, department, now, now, 'oldkid:' + kid),
            )
            return c.execute("SELECT id FROM wearers WHERE external_key=?", ('oldkid:' + kid,)).fetchone()[0]

        with r.connection(self.path) as c:
            site_a = add_contract(c, '札幌レンタル', 'レンタル', 'scope:site-a:r', 1, 10)
            site_b = add_contract(c, '函館レンタル', 'レンタル', 'scope:site-b:r', 1, 10)
            add_contract(c, '旭川レンタル', 'レンタル', 'scope:site-c:miss', 1, None)
            area = add_contract(c, '道東レンタル', 'レンタル', 'scope:area:r', 1, 10)
            inactive = add_contract(c, '停止札幌', 'レンタル', 'scope:site-off:r', 0, 10)
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,'リース重複','リース','2026-01-01','','',1,NULL,1,?,?,NULL,'リース')",
                (now, now),
            )
            lease = c.execute("SELECT id FROM contracts WHERE name='リース重複'").fetchone()[0]
            c.execute('INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)', (lease, 10, 1, 1))
            c.execute('UPDATE wearers SET site_id=?, department=? WHERE id=?', ('site-a', '営業部', self.wearer_id))
            k2 = add_wearer(c, 'E2', '佐藤', 'K2', 'site-b', '営業部')
            k3 = add_wearer(c, 'E3', '鈴木', 'K3', 'site-c', '総務部')
            k4 = add_wearer(c, 'E4', '高橋', 'K4', None, '')
            k5 = add_wearer(c, 'E5', '伊藤', 'K5', 'site-a', '営業部')
            k6 = add_wearer(c, 'E6', '渡辺', 'K6', 'site-d', '営業部')
            c.execute('INSERT INTO wearer_contracts VALUES(?,?)', (k3, site_b))
            c.execute('INSERT INTO wearer_contracts VALUES(?,?)', (k4, lease))
            c.execute('INSERT INTO wearer_contracts VALUES(?,?)', (k4, site_a))
            c.commit()
        self.assertGreater(site_a, self.contract_id)
        self.assertGreater(inactive, self.contract_id)
        rows = [
            _id_row(MasterCode='MA1', KID='K1', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
            _id_row(MasterCode='MB1', KID='K2', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-02'),
            _id_row(MasterCode='MC1', KID='K3', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-03'),
            _id_row(MasterCode='MD1', KID='K4', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-04'),
            _id_row(MasterCode='ME1', KID='K5', 商品コード='OPX', サイズ='M', 登録年月日='2024-01-05'),
            _id_row(MasterCode='MF1', KID='K6', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-06'),
        ]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        contract = self._contract_file([
            dict(KID=kid, 契約区分='P', 削除フラグ='') for kid in ('K1', 'K2', 'K3', 'K4', 'K5', 'K6')
        ])
        product_map = {'1|レンタル|OP1': 10, '1|レンタル|OPX': 20}
        size_map = {'1|OP1|M': 'M', '1|OPX|M': 'M'}
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            contract_file=_b64(contract), contract_filename='contract.xlsx',
            product_map=product_map, size_map=size_map,
        ), org=org)
        self.assertEqual(plan['counts']['import_new'], 5)
        self.assertEqual(plan['counts']['errors'], 1)
        self.assertEqual(plan['errors'][0]['reason'], 'この顧客の契約に登録された商品ではありません')
        self.assertEqual(plan['product_map']['1|レンタル|OP1'], 10)
        idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                contract_file=_b64(contract), contract_filename='contract.xlsx',
                file_hash=plan['file_hash'], product_file_hash='', contract_file_hash=plan['contract_file_hash'],
                product_map=product_map, size_map=size_map,
                expected=dict(import_new=5, import_update=0, errors=1),
            ),
            backup_dir=self.backup, org=org,
        )
        with r.connection(self.path) as c:
            loans = {
                row['barcode']: row['contract_id']
                for row in c.execute('SELECT u.barcode, l.contract_id FROM loans l JOIN units u ON u.id=l.unit_id')
            }
        self.assertEqual(loans['MA1'], site_a)
        self.assertEqual(loans['MB1'], site_b)
        self.assertEqual(loans['MC1'], site_b)
        self.assertEqual(loans['MD1'], site_a)
        self.assertEqual(loans['MF1'], area)
        self.assertNotIn('ME1', loans)
        self.assertNotIn(inactive, loans.values())
        self.assertNotIn(lease, loans.values())
        self.assertNotIn(self.contract_id, (loans['MA1'], loans['MB1'], loans['MC1'], loans['MF1']))
        blob2 = _xlsx([
            _id_row(MasterCode='MG1', KID='K1', 商品コード='OP1', サイズ='M', 登録年月日='2024-02-01'),
        ], idcode.IDCODE_SHEET, ID_HEADERS)
        remembered = idcode.preview(self.path, self.data, dict(
            file=_b64(blob2), filename='id2.xlsx',
            contract_file=_b64(contract), contract_filename='contract.xlsx',
        ), org=org)
        self.assertEqual(remembered['product_map'].get('1|OP1'), 10)
        self.assertEqual(remembered['counts']['errors'], 0)
        self.assertEqual(remembered['counts']['import_new'], 1)
        idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob2), filename='id2.xlsx',
                contract_file=_b64(contract), contract_filename='contract.xlsx',
                file_hash=remembered['file_hash'], product_file_hash='',
                contract_file_hash=remembered['contract_file_hash'],
                size_map=remembered['size_map'],
                expected=dict(import_new=1, import_update=0, errors=0),
            ),
            backup_dir=self.backup, org=org,
        )
        with r.connection(self.path) as c:
            remembered_contract = c.execute(
                'SELECT l.contract_id FROM loans l JOIN units u ON u.id=l.unit_id WHERE u.barcode=?',
                ('MG1',),
            ).fetchone()[0]
        self.assertEqual(remembered_contract, site_a)


class BarcodeLabelExtrasTest(unittest.TestCase):
    def test_wrap_and_inseam_in_js_and_layout(self):
        import barcode_label_layout as layout
        js = (Path(__file__).resolve().parents[1] / 'barcode-label.js').read_text(encoding='utf-8')
        self.assertIn('inseam', layout.TEXT_FIELDS)
        self.assertIn("inseam: '股下'", js)
        self.assertIn('2行まで折り返す', js)
        self.assertIn('resolveCustomerProductName', js)
        normalized = layout.normalize({
            'version': 1, 'template': 'emp', 'size': '50x24',
            'rows': [{'type': 'text', 'cells': [{'field': 'product_name', 'bold': False, 'size_pt': 8, 'align': 'left', 'wrap': True}]}],
        })
        self.assertTrue(normalized['rows'][0]['cells'][0]['wrap'])


if __name__ == '__main__':
    unittest.main()
