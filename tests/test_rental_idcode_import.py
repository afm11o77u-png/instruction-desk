"""識別コードマスタ取り込み・スキーマ7（ダミーデータのみ）。"""
import base64
import csv
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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


LEDGER_HEADERS = ['台帳コード', '顧客コード', '商品コード', '単価1', '単価2', '削除フラグ']


def _ledger_row(**kw):
    base = {h: '' for h in LEDGER_HEADERS}
    base.update(kw)
    return base


def _ledger_csv(rows, encoding='utf-8', delimiter=',', bom=False):
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=delimiter, lineterminator='\n')
    writer.writerow(LEDGER_HEADERS)
    for row in rows:
        writer.writerow([row.get(h, '') for h in LEDGER_HEADERS])
    text = buf.getvalue()
    if bom:
        return text.encode('utf-8-sig')
    return text.encode(encoding)


def _ledger_b64(rows, **kwargs):
    return _b64(_ledger_csv(rows, **kwargs))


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
            map_cols = {row[1] for row in c.execute('PRAGMA table_info(legacy_idcode_product_map)')}
            self.assertIn('contract_id', map_cols)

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
        # same barcode with unchanged flags is counted as 変更なし
        self.assertEqual(again['counts']['skip_conflict'], 0)
        self.assertEqual(again['counts']['skip_unchanged'], 1)
        self.assertEqual(again['counts']['import_update'], 0)
        self.assertEqual(again['counts']['errors'], 0)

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
        self.assertEqual(by_old['LL']['count'], 3)
        self.assertEqual([line['master_code'] for line in by_old['LL']['lines']], ['R1', 'R3', 'R4'])
        self.assertTrue(all(line['size'] == 'LL' for line in by_old['LL']['lines']))
        self.assertNotIn('R2', [line['master_code'] for line in by_old['LL']['lines']])
        self.assertNotIn('count', by_old['M'])
        self.assertNotIn('lines', by_old['M'])
        self.assertEqual([line['master_code'] for line in group['lines']], ['R1', 'R2', 'R3', 'R4'])

    def test_needs_pick_size_lines_are_not_cut_by_group_detail_limit(self):
        self.assertEqual(idcode.DETAIL_LIMIT, 200)
        rows = []
        for i in range(1, 202):
            rows.append(_id_row(
                MasterCode=f'M{i:04d}', KID='K1', 商品コード='OP1', サイズ='M',
                登録年月日='2024-01-01',
            ))
        rows.extend([
            _id_row(MasterCode='LL0001', KID='K1', 商品コード='OP1', サイズ='LL', 登録年月日='2024-01-02'),
            _id_row(MasterCode='LL0002', KID='K1', 商品コード='OP1', サイズ='LL', 登録年月日='2024-01-03'),
        ])
        for i in range(3, 202):
            rows.append(_id_row(
                MasterCode=f'LL{i:04d}', KID='K1', 商品コード='OP1', サイズ='LL',
                登録年月日='2024-01-04',
            ))
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10},
        ))
        group = next(g for g in plan['product_groups'] if g['old_product_code'] == 'OP1')
        by_old = {s['old_size']: s for s in group['sizes']}
        self.assertEqual(group['count'], 402)
        self.assertEqual(len(group['lines']), 200)
        self.assertTrue(all(line['size'] == 'M' for line in group['lines']))
        self.assertNotIn('LL0001', [line['master_code'] for line in group['lines']])
        self.assertTrue(by_old['LL']['needs_pick'])
        self.assertEqual(by_old['LL']['count'], 201)
        self.assertEqual(len(by_old['LL']['lines']), 200)
        self.assertEqual(by_old['LL']['lines'][0]['master_code'], 'LL0001')
        self.assertEqual(by_old['LL']['lines'][-1]['master_code'], 'LL0200')
        self.assertNotIn('LL0201', [line['master_code'] for line in by_old['LL']['lines']])
        self.assertTrue(all(line['size'] == 'LL' for line in by_old['LL']['lines']))
        self.assertFalse(by_old['M']['needs_pick'])
        self.assertNotIn('lines', by_old['M'])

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
        self.assertEqual(plan['errors'][0]['customer_name'], '会社A')
        self.assertEqual(plan['errors'][0]['barcode'], 'BAD1')
        self.assertEqual(plan['errors'][0]['kid'], 'K1')
        self.assertEqual(plan['errors'][0]['old_product_code'], 'OP2')
        self.assertEqual(plan['errors'][0]['old_size'], 'M')
        self.assertEqual(plan['errors'][0]['wearer_name'], '山田')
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
        for reason in ('KIDが空です', '返却フラグの値が解釈できません（値: 9）'):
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
        self.assertEqual(len(plan['errors']), 206)
        self.assertEqual(plan['error_overflow'], 0)
        self.assertEqual(plan['errors'][0]['reason'], 'MasterCodeが空です')
        self.assertEqual(plan['errors'][0]['barcode'], '')
        self.assertEqual(plan['errors'][0]['kid'], 'K1')
        self.assertEqual(plan['errors'][0]['old_product_code'], 'OP1')
        self.assertEqual(plan['errors'][0]['old_size'], 'M')
        self.assertIn('lines', plan['error_summary'][0])
        summary = plan['error_summary']
        self.assertEqual(sum(item['count'] for item in summary), plan['counts']['errors'])
        self.assertEqual([item['count'] for item in summary], sorted((item['count'] for item in summary), reverse=True))
        by_reason = {item['reason']: item['count'] for item in summary}
        self.assertEqual(by_reason['KIDに対応する着用者がありません'], 205)
        self.assertEqual(by_reason['MasterCodeが空です'], 1)
        self.assertGreater(summary[0]['count'], summary[-1]['count'])

    def test_invalid_inseam_error_keeps_original_value(self):
        rows = [
            _id_row(
                MasterCode='INS1', KID='K1', 商品コード='OP1', サイズ='M',
                総丈=' 78cm ', 登録年月日='2024-01-01',
            ),
        ]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10}, size_map={'1|OP1|M': 'M'},
        ))
        self.assertEqual(plan['counts']['errors'], 1)
        self.assertEqual(plan['errors'][0]['reason'], '総丈が数値ではありません')
        self.assertEqual(plan['errors'][0]['inseam'], '78cm')
        self.assertEqual(plan['errors'][0]['barcode'], 'INS1')
        self.assertEqual(plan['error_summary'][0]['lines'][0]['inseam'], '78cm')

    def test_ignored_kids_skip_missing_wearer_and_can_be_removed(self):
        with r.connection(self.path) as c:
            cols = {row[1] for row in c.execute('PRAGMA table_info(legacy_idcode_ignored_kids)')}
        self.assertEqual(cols, {'kid', 'created_at'})
        rows = [
            _id_row(MasterCode='IG1', KID='NOBODY', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
            _id_row(MasterCode='IG2', KID='NOBODY', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-02'),
            _id_row(MasterCode='IG3', KID='K1', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-03'),
        ]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        before = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10}, size_map={'1|OP1|M': 'M'},
        ))
        self.assertEqual(before['counts']['errors'], 2)
        self.assertEqual(before['counts']['ignored_missing_kid'], 0)
        self.assertEqual(before['ignored_kids'], [])
        self.assertEqual(idcode.add_ignored_kid(self.path, ' NOBODY '), ['NOBODY'])
        self.assertEqual(idcode.list_ignored_kids(self.path), ['NOBODY'])
        ignored = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10}, size_map={'1|OP1|M': 'M'},
        ))
        self.assertEqual(ignored['counts']['errors'], 0)
        self.assertEqual(ignored['counts']['ignored_missing_kid'], 2)
        self.assertEqual(ignored['counts']['import_new'], 1)
        self.assertEqual(ignored['ignored_kids'], ['NOBODY'])
        self.assertEqual(ignored['errors'], [])
        self.assertEqual(idcode.remove_ignored_kid(self.path, 'NOBODY'), [])
        restored = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10}, size_map={'1|OP1|M': 'M'},
        ))
        self.assertEqual(restored['counts']['errors'], 2)
        self.assertEqual(restored['counts']['ignored_missing_kid'], 0)
        self.assertEqual([e['reason'] for e in restored['errors']], [
            'KIDに対応する着用者がありません',
            'KIDに対応する着用者がありません',
        ])

    def test_add_ignored_kids_normalizes_dedupes_and_ignores_empty(self):
        self.assertEqual(idcode.add_ignored_kid(self.path, 'KEEP'), ['KEEP'])
        added = idcode.add_ignored_kids(self.path, [
            ' NOBODY ',
            '',
            '  ',
            None,
            'OTHER',
            'NOBODY',
            'KEEP',
            'OTHER',
        ])
        self.assertEqual(added, ['KEEP', 'NOBODY', 'OTHER'])
        self.assertEqual(idcode.list_ignored_kids(self.path), ['KEEP', 'NOBODY', 'OTHER'])
        self.assertEqual(idcode.add_ignored_kids(self.path, ['', '  ', None]), ['KEEP', 'NOBODY', 'OTHER'])
        with self.assertRaises(ValueError):
            idcode.add_ignored_kids(self.path, 'NOBODY')

    def test_inseam_override_numeric_value_imports_and_invalid_stays_error(self):
        rows = [
            _id_row(
                MasterCode='INS1', KID='K1', 商品コード='OP1', サイズ='M',
                総丈='78cm', 登録年月日='2024-01-01',
            ),
        ]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        unfixed = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10}, size_map={'1|OP1|M': 'M'},
        ))
        self.assertEqual(unfixed['counts']['errors'], 1)
        self.assertEqual(unfixed['errors'][0]['reason'], '総丈が数値ではありません')
        text_override = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10}, size_map={'1|OP1|M': 'M'},
            inseam_overrides={'INS1': {'target': 'inseam', 'value': '78cm'}},
        ))
        self.assertEqual(text_override['counts']['errors'], 0)
        self.assertEqual(text_override['counts']['import_new'], 1)
        self.assertEqual(text_override['inseam_overrides']['INS1'], {'target': 'inseam', 'value': '78cm'})
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10}, size_map={'1|OP1|M': 'M'},
            inseam_overrides={'INS1': {'target': 'inseam', 'value': '78'}},
        ))
        self.assertEqual(plan['counts']['errors'], 0)
        self.assertEqual(plan['counts']['import_new'], 1)
        self.assertEqual(plan['inseam_overrides']['INS1'], {'target': 'inseam', 'value': '78'})
        result = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                file_hash=plan['file_hash'], product_file_hash='',
                product_map=plan['product_map'], size_map=plan['size_map'],
                inseam_overrides={'INS1': {'target': 'inseam', 'value': '78'}},
                expected=dict(import_new=1, import_update=0, errors=0),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], 1)
        with r.connection(self.path) as c:
            unit = dict(c.execute("SELECT inseam_cm, notes FROM units WHERE barcode='INS1'").fetchone())
        self.assertEqual(unit['inseam_cm'], 78)
        self.assertEqual(unit['notes'], '')

    def test_inseam_override_notes_imports_without_inseam(self):
        rows = [
            _id_row(
                MasterCode='NOTE1', KID='K1', 商品コード='OP1', サイズ='M',
                総丈='78cm', 登録年月日='2024-01-01',
            ),
        ]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10}, size_map={'1|OP1|M': 'M'},
            inseam_overrides={'NOTE1': {'target': 'notes', 'value': '  78cm  '}},
        ))
        self.assertEqual(plan['counts']['errors'], 0)
        self.assertEqual(plan['counts']['import_new'], 1)
        self.assertEqual(plan['inseam_overrides']['NOTE1'], {'target': 'notes', 'value': '  78cm  '})
        result = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                file_hash=plan['file_hash'], product_file_hash='',
                product_map=plan['product_map'], size_map=plan['size_map'],
                inseam_overrides={'NOTE1': {'target': 'notes', 'value': '  78cm  '}},
                expected=dict(import_new=1, import_update=0, errors=0),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], 1)
        with r.connection(self.path) as c:
            unit = dict(c.execute("SELECT inseam_cm, notes FROM units WHERE barcode='NOTE1'").fetchone())
        self.assertIsNone(unit['inseam_cm'])
        self.assertEqual(unit['notes'], '78cm')

    def test_inseam_override_text_value_imports_as_string(self):
        rows = [
            _id_row(
                MasterCode='TXT1', KID='K1', 商品コード='OP1', サイズ='M',
                総丈='袖10丈3詰', 登録年月日='2024-01-01',
            ),
        ]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        unfixed = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10}, size_map={'1|OP1|M': 'M'},
        ))
        self.assertEqual(unfixed['counts']['errors'], 1)
        self.assertEqual(unfixed['errors'][0]['reason'], '総丈が数値ではありません')
        self.assertEqual(unfixed['errors'][0]['inseam'], '袖10丈3詰')
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10}, size_map={'1|OP1|M': 'M'},
            inseam_overrides={'TXT1': {'target': 'inseam', 'value': '袖10丈3詰'}},
        ))
        self.assertEqual(plan['counts']['errors'], 0)
        self.assertEqual(plan['counts']['import_new'], 1)
        result = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                file_hash=plan['file_hash'], product_file_hash='',
                product_map=plan['product_map'], size_map=plan['size_map'],
                inseam_overrides={'TXT1': {'target': 'inseam', 'value': '袖10丈3詰'}},
                expected=dict(import_new=1, import_update=0, errors=0),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], 1)
        with r.connection(self.path) as c:
            unit = dict(c.execute("SELECT inseam_cm, notes FROM units WHERE barcode='TXT1'").fetchone())
        self.assertEqual(unit['inseam_cm'], '袖10丈3詰')
        self.assertEqual(unit['notes'], '')

    def test_invalid_return_flag_reason_includes_actual_value(self):
        rows = [
            _id_row(MasterCode='FLAG4', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='4', 登録年月日='2024-01-01'),
            _id_row(MasterCode='FLAG4B', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='4', 登録年月日='2024-01-02'),
            _id_row(MasterCode='FLAGX', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='X', 登録年月日='2024-01-03'),
        ]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10}, size_map={'1|OP1|M': 'M'},
        ))
        self.assertEqual(plan['counts']['errors'], 3)
        reasons = [item['reason'] for item in plan['errors']]
        self.assertEqual(reasons.count('返却フラグの値が解釈できません（値: 4）'), 2)
        self.assertEqual(reasons.count('返却フラグの値が解釈できません（値: X）'), 1)
        summary = {item['reason']: item for item in plan['error_summary']}
        self.assertEqual(summary['返却フラグの値が解釈できません（値: 4）']['count'], 2)
        self.assertEqual(summary['返却フラグの値が解釈できません（値: X）']['count'], 1)
        self.assertEqual(summary['返却フラグの値が解釈できません（値: 4）']['lines'][0]['reason'], '返却フラグの値が解釈できません（値: 4）')

    def test_error_rows_truncate_at_error_detail_limit(self):
        self.assertEqual(idcode.ERROR_DETAIL_LIMIT, 500)
        self.assertEqual(idcode.DETAIL_LIMIT, 200)
        rows = [
            _id_row(MasterCode=f'M{i:04d}', KID='NOBODY', 商品コード='OP1', サイズ='M')
            for i in range(505)
        ]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        plan = idcode.preview(self.path, self.data, dict(file=_b64(blob), filename='id.xlsx'))
        self.assertEqual(plan['counts']['errors'], 505)
        self.assertEqual(len(plan['errors']), 500)
        self.assertEqual(plan['error_overflow'], 5)
        self.assertEqual(plan['errors'][0]['barcode'], 'M0000')
        self.assertEqual(plan['errors'][-1]['barcode'], 'M0499')
        self.assertNotIn('M0500', [item['barcode'] for item in plan['errors']])
        self.assertEqual(sum(item['count'] for item in plan['error_summary']), 505)
        self.assertEqual(len(plan['error_summary'][0]['lines']), idcode.ERROR_DETAIL_LIMIT)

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
        self.assertEqual([e['reason'] for e in mismatch['errors']], ['選んだ契約が区分と一致しません'])
        self.assertEqual(mismatch['error_summary'][0]['customer_name'], '会社A')
        self.assertEqual(mismatch['error_summary'][0]['contract_names'], ['CL契約'])
        self.assertEqual(mismatch['product_map']['1|レンタル|OP1'], f'{cl}|20')
        ignored = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            contract_file=_b64(contract), contract_filename='contract.xlsx',
            product_map={'1|レンタル|OP1': dict(contract_id=cl, customer_product_id=10)},
            size_map={'1|OP1|M': 'M'},
        ))
        self.assertEqual([e['reason'] for e in ignored['errors']], ['選んだ契約が区分と一致しません'])
        self.assertEqual(ignored['counts']['import_new'], 0)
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
                product_map={'1|レンタル|OP1': dict(contract_id=self.contract_id, customer_product_id=10)},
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
            self.assertEqual(set(links), {lease})
            primary = c.execute('SELECT contract_id FROM wearers WHERE id=?', (self.wearer_id,)).fetchone()[0]
            self.assertIsNone(primary)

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
        self.assertEqual(set(wearers[0]['contract_ids']), {cl})
        self.assertEqual(wearers[0]['contract_id'], cl)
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
        self.assertEqual(remembered['product_map'].get('1|レンタル|OP1'), 10)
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

    def test_custom_cl_item_imports_excel_size_and_survives_edit_and_assign(self):
        self.assertEqual(idcode.parse_choice('cl:白衣'), (None, 'cl:白衣'))
        self.assertEqual(idcode.parse_choice({'custom_item_key': 'cl:白衣', 'contract_id': 4}), (4, 'cl:白衣'))
        self.assertEqual(idcode.parse_choice(10), (None, 10))
        self.assertIsNone(idcode.parse_choice(0))
        self.assertIsNone(idcode.parse_choice('cl:'))
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,'CL白衣','その他','2026-01-01','','',1,NULL,1,?,?,NULL,'CL')",
                (now, now),
            )
            cl_id = c.execute("SELECT id FROM contracts WHERE name='CL白衣'").fetchone()[0]
            c.execute(
                'INSERT INTO contract_custom_lines(contract_id,item_key,display_name) VALUES(?,?,?)',
                (cl_id, 'cl:白衣', '白衣'),
            )
            c.commit()
        rows = [
            _id_row(MasterCode='CL1', KID='K1', 商品コード='OPCL', サイズ='LL', 登録年月日='2026-02-01'),
            _id_row(MasterCode='CL2', KID='K1', 商品コード='OPCL', サイズ='', 登録年月日='2026-02-02'),
        ]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OPCL': 'cl:白衣'},
        ))
        self.assertEqual(plan['counts']['import_new'], 2)
        self.assertEqual(plan['counts']['unresolved_products'], 0)
        self.assertEqual(plan['counts']['unresolved_sizes'], 0)
        self.assertEqual(plan['counts']['off_master_size'], 0)
        self.assertEqual(plan['counts']['errors'], 0)
        self.assertTrue(plan['can_apply'])
        self.assertEqual(plan['product_map']['1|OPCL'], 'cl:白衣')
        group = plan['product_groups'][0]
        self.assertTrue(group['is_custom'])
        self.assertEqual(group['custom_item_key'], 'cl:白衣')
        self.assertEqual(group['selected_label'], '白衣')
        self.assertEqual({item['old_size']: item['size'] for item in group['sizes']}, {'LL': 'LL', '': ''})
        self.assertTrue(all(item['needs_pick'] is False for item in group['sizes']))
        custom_handles = [item for item in plan['handles'] if item.get('is_custom')]
        self.assertEqual(len(custom_handles), 1)
        self.assertEqual(custom_handles[0]['custom_item_key'], 'cl:白衣')
        self.assertEqual(custom_handles[0]['display_name'], '白衣')
        self.assertEqual(custom_handles[0]['sizes'], [])
        self.assertEqual(custom_handles[0]['customer_product_id'], 0)
        self.assertIn('CL', custom_handles[0]['service_types'])
        result = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                file_hash=plan['file_hash'], product_file_hash='', contract_file_hash='',
                product_map=plan['product_map'], size_map=plan['size_map'],
                expected=dict(import_new=2, import_update=0, errors=0),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], 2)
        with r.connection(self.path) as c:
            self.assertEqual(c.execute("SELECT value FROM rental_meta WHERE key='schema_version'").fetchone()[0], '7')
            by_bc = {row['barcode']: dict(row) for row in c.execute('SELECT * FROM units')}
            self.assertEqual(by_bc['CL1']['size'], 'LL')
            self.assertEqual(by_bc['CL2']['size'], '')
            for code in ('CL1', 'CL2'):
                self.assertEqual(by_bc[code]['customer_product_id'], 0)
                self.assertEqual(by_bc[code]['product_id'], 0)
                self.assertEqual(by_bc[code]['custom_item_key'], 'cl:白衣')
                self.assertEqual(by_bc[code]['custom_item_name'], '白衣')
            mapped = dict(c.execute(
                'SELECT customer_product_id,custom_item_key FROM legacy_idcode_product_map WHERE old_product_code=?',
                ('OPCL',),
            ).fetchone())
            self.assertEqual(mapped['customer_product_id'], 0)
            self.assertEqual(mapped['custom_item_key'], 'cl:白衣')
            relations = {
                row['barcode']: row['relation_type']
                for row in c.execute('SELECT u.barcode,l.relation_type FROM loans l JOIN units u ON u.id=l.unit_id')
            }
            self.assertEqual(relations['CL1'], '着用登録')
            self.assertEqual(relations['CL2'], '着用登録')
        self.assertEqual(r.get(self.path, self.data, dict(entity='summary'))['off_master_size'], 0)
        contracts = r.get(self.path, self.data, dict(entity='contracts'))['rows']
        cl = next(row for row in contracts if row['name'] == 'CL白衣')
        self.assertEqual(cl['lines'][0]['display_name'], '白衣')
        self.assertEqual(cl['lines'][0]['custom_item_key'], 'cl:白衣')
        units = r.get(self.path, self.data, dict(entity='units'))['rows']
        blank = next(row for row in units if row['barcode'] == 'CL2')
        self.assertEqual(blank['custom_item_name'], '白衣')
        self.assertEqual(blank['contract_display_name'], '白衣')
        edited = r.save(self.path, self.data, self.owner, dict(
            entity='unit', id=blank['id'], version=blank['version'], customer_id=1,
            barcode=blank['barcode'], size='', status='待機', ownership='顧客所有', notes='',
        ))
        self.assertTrue(edited['ok'])
        blank = r.get(self.path, self.data, dict(entity='units', id=blank['id']))['rows'][0]
        self.assertEqual(blank['size'], '')
        self.assertEqual(blank['custom_item_key'], 'cl:白衣')
        self.assertEqual(blank['ownership'], '顧客所有')
        renamed = r.save(self.path, self.data, self.owner, dict(
            entity='unit', id=blank['id'], version=blank['version'], customer_id=1,
            barcode=blank['barcode'], size='FREE', status='待機', ownership='顧客所有', notes='',
        ))
        self.assertTrue(renamed['ok'])
        loans = r.get(self.path, self.data, dict(entity='loans'))['rows']
        loan = next(row for row in loans if row['barcode'] == 'CL2')
        self.assertEqual(loan['custom_item_name'], '白衣')
        r.save(self.path, self.data, self.owner, dict(
            entity='loan', action='unassign', id=loan['id'], version=loan['version'],
            returned_date='2026-03-01', return_notes='',
        ))
        again = r.save(self.path, self.data, self.owner, dict(
            entity='loan', action='assign', unit_id=blank['id'], wearer_id=self.wearer_id,
            contract_id=cl_id, issued_date='2026-03-02',
        ))
        self.assertTrue(again['ok'])
        active = r.get(self.path, self.data, dict(entity='loans', id=again['id']))['rows'][0]
        self.assertIsNone(active['returned_date'])
        self.assertEqual(active['relation_type'], '着用登録')
        self.assertEqual(active['custom_item_name'], '白衣')
        self.assertEqual(r.get(self.path, self.data, dict(entity='summary'))['off_master_size'], 0)
        blob2 = _xlsx([
            _id_row(MasterCode='CL3', KID='K1', 商品コード='OPCL', サイズ='M', 登録年月日='2026-04-01'),
        ], idcode.IDCODE_SHEET, ID_HEADERS)
        restored = idcode.preview(self.path, self.data, dict(file=_b64(blob2), filename='id2.xlsx'))
        self.assertEqual(restored['product_map'].get('1|OPCL'), 'cl:白衣')
        self.assertTrue(restored['product_groups'][0]['is_custom'])
        self.assertEqual(restored['product_groups'][0]['sizes'][0]['size'], 'M')
        self.assertFalse(restored['product_groups'][0]['sizes'][0]['needs_pick'])
        self.assertEqual(restored['counts']['off_master_size'], 0)
        self.assertEqual(restored['counts']['unresolved_sizes'], 0)
        self.assertEqual(restored['counts']['unresolved_products'], 0)
        self.assertEqual(restored['counts']['import_new'], 1)

    def _set_department(self):
        with r.connection(self.path) as c:
            c.execute("UPDATE wearers SET department=? WHERE id=?", ('第一営業', self.wearer_id))
            c.commit()

    def _preview_id(self, rows, ledger_rows=None, filename='ledger.csv', encoding='utf-8', delimiter=',', bom=False):
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        body = dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP-MIX': 10, '1|OP-ZERO': 10, '1|OP-ONE': 10, '1|OP1': 10},
            size_map={
                '1|OP-MIX|M': 'M', '1|OP-ZERO|M': 'M', '1|OP-ONE|M': 'M', '1|OP1|M': 'M',
            },
        )
        if ledger_rows is not None:
            raw = _ledger_csv(ledger_rows, encoding=encoding, delimiter=delimiter, bom=bom)
            body['ledger_file'] = _b64(raw)
            body['ledger_filename'] = filename
        return idcode.preview(self.path, self.data, body), blob

    def test_ledger_price_match_summaries_do_not_change_import(self):
        self._set_department()
        rows = [
            _id_row(MasterCode='M1', KID='K1', 商品コード='OP-MIX', サイズ='M', 台帳コード='LD-ZERO', 顧客コード='C1', 登録年月日='2024-01-01'),
            _id_row(MasterCode='M2', KID='K1', 商品コード='OP-MIX', サイズ='M', 台帳コード='NO-SUCH', 顧客コード='C1', 登録年月日='2024-01-01'),
            _id_row(MasterCode='M3', KID='K1', 商品コード='OP-MIX', サイズ='M', 台帳コード='', 顧客コード='C1', 登録年月日='2024-01-01'),
            _id_row(MasterCode='M4', KID='K1', 商品コード='OP-MIX', サイズ='M', 台帳コード='LD-GONE', 顧客コード='NOPE', 登録年月日='2024-01-01'),
            _id_row(MasterCode='M7', KID='K1', 商品コード='OP-MIX', サイズ='M', 台帳コード='LD-BLANK', 顧客コード='Q', 登録年月日='2024-01-01'),
            _id_row(MasterCode='M5', KID='K1', 商品コード='OP-ZERO', サイズ='M', 台帳コード='', 顧客コード='C0', 登録年月日='2024-01-01'),
            _id_row(MasterCode='M6', KID='K1', 商品コード='OP-ONE', サイズ='M', 台帳コード='LD-ONE', 顧客コード='X', 登録年月日='2024-01-01'),
        ]
        ledger_rows = [
            _ledger_row(台帳コード='LD-BAD', 顧客コード='C1', 商品コード='OP-MIX', 単価1='888', 単価2='888', 削除フラグ='1'),
            _ledger_row(台帳コード='LD-GONE', 顧客コード='NOPE', 商品コード='OP-MIX', 単価1='999', 単価2='999', 削除フラグ='1'),
            _ledger_row(台帳コード='LD-ZERO', 顧客コード='Z', 商品コード='Z', 単価1='0', 単価2='0', 削除フラグ='0'),
            _ledger_row(台帳コード='LD-PAID', 顧客コード='C1', 商品コード='OP-MIX', 単価1='240', 単価2='110', 削除フラグ='0'),
            _ledger_row(台帳コード='LD-BLANK', 顧客コード='Q', 商品コード='Q', 単価1='', 単価2='5', 削除フラグ='0'),
            _ledger_row(台帳コード='LD-Z', 顧客コード='C0', 商品コード='OP-ZERO', 単価1='0', 単価2='0.0', 削除フラグ='0'),
            _ledger_row(台帳コード='LD-ONE', 顧客コード='X', 商品コード='OP-ONE', 単価1='２４０', 単価2='15', 削除フラグ='0'),
        ]
        bare, _bare_blob = self._preview_id(rows)
        plan, blob = self._preview_id(rows, ledger_rows, bom=True)
        self.assertFalse(bare['ledger_loaded'])
        self.assertEqual(bare['ledger_file_hash'], '')
        self.assertTrue(plan['ledger_loaded'])
        self.assertTrue(plan['ledger_file_hash'])
        self.assertEqual(bare['counts']['import_new'], plan['counts']['import_new'])
        self.assertEqual(bare['counts']['errors'], plan['counts']['errors'])
        self.assertEqual(bare['can_apply'], plan['can_apply'])
        self.assertTrue(plan['can_apply'])
        bare_group = next(g for g in bare['product_groups'] if g['old_product_code'] == 'OP-MIX')
        self.assertNotIn('unit_price1_summary', bare_group)
        self.assertEqual(bare_group['lines'][0]['department'], '第一営業')
        self.assertEqual(bare_group['lines'][0]['wearer_name'], '山田')
        self.assertEqual(bare_group['lines'][0]['employee_code'], 'E1')
        self.assertIsNone(bare_group['lines'][0]['unit_price1'])
        self.assertFalse(bare_group['lines'][0]['ledger_matched'])

        mix = next(g for g in plan['product_groups'] if g['old_product_code'] == 'OP-MIX')
        by_master = {line['master_code']: line for line in mix['lines']}
        self.assertEqual(mix['count'], 5)
        self.assertEqual(by_master['M1']['unit_price1'], 0)
        self.assertEqual(by_master['M1']['unit_price2'], 0)
        self.assertTrue(by_master['M1']['ledger_matched'])
        self.assertEqual(by_master['M1']['ledger_code'], 'LD-ZERO')
        self.assertEqual(by_master['M1']['kid'], 'K1')
        self.assertEqual(by_master['M1']['size'], 'M')
        self.assertEqual(by_master['M2']['unit_price1'], 240)
        self.assertEqual(by_master['M2']['unit_price2'], 110)
        self.assertEqual(by_master['M2']['ledger_code'], 'NO-SUCH')
        self.assertEqual(by_master['M3']['unit_price1'], 240)
        self.assertEqual(by_master['M3']['ledger_code'], 'LD-PAID')
        self.assertFalse(by_master['M4']['ledger_matched'])
        self.assertIsNone(by_master['M4']['unit_price1'])
        self.assertIsNone(by_master['M4']['unit_price2'])
        self.assertEqual(by_master['M4']['ledger_code'], 'LD-GONE')
        self.assertTrue(by_master['M7']['ledger_matched'])
        self.assertIsNone(by_master['M7']['unit_price1'])
        self.assertEqual(by_master['M7']['unit_price2'], 5)
        self.assertEqual(mix['unit_price1_summary'], '0円 / 240円 / 空 / 未一致')
        self.assertEqual(mix['unit_price2_summary'], '0円 / 5円 / 110円 / 未一致')
        zero = next(g for g in plan['product_groups'] if g['old_product_code'] == 'OP-ZERO')
        one = next(g for g in plan['product_groups'] if g['old_product_code'] == 'OP-ONE')
        self.assertEqual(zero['unit_price1_summary'], '0円')
        self.assertEqual(zero['unit_price2_summary'], '0円')
        self.assertEqual(one['unit_price1_summary'], '240円')
        self.assertEqual(one['unit_price2_summary'], '15円')
        self.assertEqual(one['lines'][0]['unit_price1'], 240)
        seen = []
        for group in plan['product_groups']:
            seen.extend((group['unit_price1_summary'], group['unit_price2_summary']))
            for line in group['lines']:
                seen.extend((line['unit_price1'], line['unit_price2']))
        self.assertNotIn(888, seen)
        self.assertNotIn(999, seen)
        self.assertNotIn('888円', seen)
        self.assertNotIn('999円', seen)

        result = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                ledger_file=_ledger_b64(ledger_rows, bom=True),
                ledger_filename='ledger.csv',
                file_hash=plan['file_hash'], product_file_hash='',
                product_map=plan['product_map'], size_map=plan['size_map'],
                expected=dict(import_new=plan['counts']['import_new'], import_update=0, errors=plan['counts']['errors']),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], plan['counts']['import_new'])

    def test_ledger_cp932_shift_jis_and_tsv(self):
        rows = [_id_row(MasterCode='MC1', KID='K1', 商品コード='OP1', サイズ='M', 顧客コード='C1', 登録年月日='2024-01-01')]
        ledger_rows = [_ledger_row(台帳コード='L1', 顧客コード='C1', 商品コード='OP1', 単価1='240', 単価2='15', 削除フラグ='0')]
        cases = (
            ('cp932', 'ledger.csv', ','),
            ('shift_jis', 'ledger.csv', ','),
            ('utf-8', 'ledger.tsv', '\t'),
        )
        for encoding, filename, delimiter in cases:
            plan, _blob = self._preview_id(
                rows, ledger_rows, filename=filename, encoding=encoding, delimiter=delimiter,
            )
            group = plan['product_groups'][0]
            self.assertEqual(group['unit_price1_summary'], '240円', encoding)
            self.assertEqual(group['unit_price2_summary'], '15円', encoding)
            self.assertEqual(group['lines'][0]['unit_price1'], 240)
            self.assertTrue(group['lines'][0]['ledger_matched'])

    def test_ledger_underscore_price_columns_csv_tsv_xlsx(self):
        rows = [_id_row(MasterCode='MC1', KID='K1', 商品コード='OP1', サイズ='M', 顧客コード='C1', 登録年月日='2024-01-01')]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        headers = ['台帳コード', '顧客コード', '商品コード', '単価_1', '単価_2', '単価_3', '削除フラグ']
        for kind in ('csv', 'tsv', 'xlsx'):
            if kind == 'xlsx':
                ledger = _xlsx(
                    [dict(台帳コード='L1', 顧客コード='C1', 商品コード='OP1', 単価_1=240, 単価_2=15, 単価_3=9, 削除フラグ=0)],
                    idcode.LEDGER_SHEET, headers,
                )
                filename = 'dbo_M_顧客台帳.xlsx'
            else:
                delimiter = '\t' if kind == 'tsv' else ','
                text = delimiter.join(headers) + '\n' + delimiter.join(['L1', 'C1', 'OP1', '240', '15', '9', '0']) + '\n'
                ledger = text.encode('utf-8')
                filename = 'dbo_M_顧客台帳.tsv' if kind == 'tsv' else 'dbo_M_顧客台帳.csv'
            plan = idcode.preview(self.path, self.data, dict(
                file=_b64(blob), filename='id.xlsx',
                ledger_file=_b64(ledger), ledger_filename=filename,
                product_map={'1|OP1': 10},
                size_map={'1|OP1|M': 'M'},
            ))
            group = plan['product_groups'][0]
            self.assertEqual(group['unit_price1_summary'], '240円', kind)
            self.assertEqual(group['unit_price2_summary'], '15円', kind)
            self.assertEqual(group['lines'][0]['unit_price1'], 240, kind)
            self.assertEqual(group['lines'][0]['unit_price2'], 15, kind)
            self.assertTrue(group['lines'][0]['ledger_matched'], kind)
            self.assertTrue(plan['ledger_loaded'], kind)

    def test_ledger_missing_columns_are_rejected(self):
        rows = [_id_row(MasterCode='MC1', KID='K1', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01')]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        bad = '台帳コード,顧客コード\nA,B\n'.encode('utf-8')
        with self.assertRaises(ValueError) as ctx:
            idcode.preview(self.path, self.data, dict(
                file=_b64(blob), filename='id.xlsx',
                ledger_file=_b64(bad), ledger_filename='bad.csv',
            ))
        self.assertIn('単価1', str(ctx.exception))

    def test_group_lines_capped_at_200_and_summary_uses_all_rows(self):
        self._set_department()
        self.assertEqual(idcode.DETAIL_LIMIT, 200)
        rows = []
        ledger_rows = []
        for i in range(1, 202):
            code = f'L{i:04d}'
            rows.append(_id_row(
                MasterCode=f'MC{i:04d}', KID='K1', 商品コード='OP1', サイズ='M',
                台帳コード=code, 登録年月日='2024-01-01',
            ))
            ledger_rows.append(_ledger_row(
                台帳コード=code, 顧客コード='C', 商品コード='OP1',
                単価1='240' if i == 201 else '0',
                単価2='50' if i == 201 else '0',
                削除フラグ='0',
            ))
        bare, _blob = self._preview_id(rows)
        plan, _blob = self._preview_id(rows, ledger_rows)
        self.assertEqual(bare['counts']['import_new'], 201)
        self.assertEqual(plan['counts']['import_new'], 201)
        self.assertEqual(plan['counts']['errors'], bare['counts']['errors'])
        self.assertTrue(plan['can_apply'])
        group = plan['product_groups'][0]
        self.assertEqual(group['count'], 201)
        self.assertEqual(len(group['lines']), 200)
        self.assertEqual(group['lines'][0]['master_code'], 'MC0001')
        self.assertEqual(group['lines'][0]['department'], '第一営業')
        self.assertEqual(group['lines'][0]['wearer_name'], '山田')
        self.assertEqual(group['lines'][0]['employee_code'], 'E1')
        self.assertEqual(group['lines'][-1]['master_code'], 'MC0200')
        self.assertNotIn('MC0201', [line['master_code'] for line in group['lines']])
        self.assertTrue(all(line['unit_price1'] == 0 for line in group['lines']))
        self.assertEqual(group['unit_price1_summary'], '0円 / 240円')
        self.assertEqual(group['unit_price2_summary'], '0円 / 50円')

    def test_idcode_request_fits_optional_ledger(self):
        four = int(4 * legacy.MAX_BYTES * 4 / 3) + 500_000
        self.assertGreaterEqual(idcode.MAX_REQUEST_BYTES, four)
        self.assertGreater(idcode.MAX_REQUEST_BYTES, legacy.MAX_REQUEST_BYTES)
        server = (Path(__file__).resolve().parents[1] / 'server.py').read_text(encoding='utf-8')
        self.assertIn('rental_idcode.MAX_REQUEST_BYTES', server)
        self.assertIn("path in ('/api/rental/idcode_import_preview','/api/rental/idcode_import')", server)

    def test_preview_lists_active_contracts_and_their_products(self):
        self.data['products'].append(dict(id=2, code='P2', name='夏衣', color='紺', sizes=['M']))
        self.data['handles'].append(dict(id=20, customer_id=1, product_id=2, embroidery='ネーム'))
        lease = self._add_contract('リース契約', 'リース', 10, 1)
        summer = self._add_contract('夏契約', 'レンタル', 20, 2)
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,'停止契約','個人レンタル','2026-01-01','','',0,NULL,1,?,?,NULL,'レンタル')",
                (now, now),
            )
            stopped = c.execute("SELECT id FROM contracts WHERE name='停止契約'").fetchone()[0]
            c.execute(
                'INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)',
                (stopped, 10, 1, 1),
            )
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,'CL白衣','その他','2026-01-01','','',1,'lease-cl',1,?,?,NULL,'CL')",
                (now, now),
            )
            cl_id = c.execute("SELECT id FROM contracts WHERE name='CL白衣'").fetchone()[0]
            c.execute(
                'INSERT INTO contract_custom_lines(contract_id,item_key,display_name) VALUES(?,?,?)',
                (cl_id, 'cl:白衣', '白衣'),
            )
            c.commit()
        self.data['common_contracts'] = [
            dict(
                ref='lease-cl',
                customer_id=1,
                contract=dict(uniforms=[
                    dict(customer_product_id=None, display_name='白衣', cleaning_fee=180),
                ]),
            ),
        ]
        rows = [_id_row(MasterCode='MX1', KID='K1', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01')]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        plan = idcode.preview(self.path, self.data, dict(file=_b64(blob), filename='id.xlsx'))
        by_id = {item['contract_id']: item for item in plan['contracts']}
        self.assertIn(self.contract_id, by_id)
        self.assertIn(lease, by_id)
        self.assertIn(summer, by_id)
        self.assertIn(cl_id, by_id)
        self.assertNotIn(stopped, by_id)
        rental_contract = by_id[self.contract_id]
        self.assertEqual(rental_contract['customer_id'], 1)
        self.assertEqual(rental_contract['name'], '契約')
        self.assertEqual(rental_contract['kind'], '個人レンタル')
        self.assertEqual(rental_contract['service_label'], 'レンタル')
        coat = rental_contract['products'][0]
        self.assertEqual(coat['customer_product_id'], 10)
        self.assertEqual(coat['code'], 'P1')
        self.assertEqual(coat['name'], '白衣WEB')
        self.assertEqual(coat['color'], '白')
        self.assertEqual(coat['sizes'], ['M', 'L'])
        self.assertFalse(coat['is_custom'])
        summer_item = by_id[summer]['products'][0]
        self.assertEqual(summer_item['customer_product_id'], 20)
        self.assertEqual(summer_item['embroidery'], 'ネーム')
        custom = by_id[cl_id]['products'][0]
        self.assertTrue(custom['is_custom'])
        self.assertEqual(custom['custom_item_key'], 'cl:白衣')
        self.assertEqual(custom['display_name'], '白衣')
        self.assertEqual(custom['unit_price'], 180)
        same_product = [
            item['contract_id']
            for item in plan['contracts']
            for product in item['products']
            if product.get('customer_product_id') == 10
        ]
        self.assertEqual(set(same_product), {self.contract_id, lease})

    def test_specified_contract_overrides_auto_resolve_and_persists(self):
        lease = self._add_contract('リース契約', 'リース', 10, 1)
        spare = self._add_contract('予備契約', 'レンタル', 10, 1)
        rows = [_id_row(MasterCode='MX1', KID='K1', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01')]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': f'{spare}|10'},
            size_map={'1|OP1|M': 'M'},
        ))
        self.assertEqual(plan['counts']['errors'], 0)
        self.assertEqual(plan['counts']['import_new'], 1)
        self.assertTrue(plan['can_apply'])
        self.assertEqual(plan['product_map']['1|OP1'], f'{spare}|10')
        group = plan['product_groups'][0]
        self.assertEqual(group['contract_id'], spare)
        self.assertEqual(group['selected_label'], '予備契約 ／ P1 ／ 白衣WEB ／ 白')
        result = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                file_hash=plan['file_hash'], product_file_hash='',
                product_map={'1|OP1': f'{spare}|10'}, size_map=plan['size_map'],
                expected=dict(import_new=1, import_update=0, errors=0),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], 1)
        with r.connection(self.path) as c:
            loan = c.execute(
                'SELECT l.contract_id FROM loans l JOIN units u ON u.id=l.unit_id WHERE u.barcode=?',
                ('MX1',),
            ).fetchone()[0]
            self.assertEqual(loan, spare)
            self.assertNotEqual(loan, self.contract_id)
            self.assertNotEqual(loan, lease)
            mapped = dict(c.execute(
                'SELECT customer_product_id, contract_id FROM legacy_idcode_product_map WHERE old_product_code=?',
                ('OP1',),
            ).fetchone())
            self.assertEqual(mapped['customer_product_id'], 10)
            self.assertEqual(mapped['contract_id'], spare)
        blob2 = _xlsx([
            _id_row(MasterCode='MX2', KID='K1', 商品コード='OP1', サイズ='M', 登録年月日='2024-02-01'),
        ], idcode.IDCODE_SHEET, ID_HEADERS)
        restored = idcode.preview(self.path, self.data, dict(file=_b64(blob2), filename='id2.xlsx'))
        self.assertEqual(restored['product_map'].get('1|OP1'), f'{spare}|10')
        self.assertEqual(restored['product_groups'][0]['contract_id'], spare)
        self.assertEqual(restored['counts']['import_new'], 1)
        idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob2), filename='id2.xlsx',
                file_hash=restored['file_hash'], product_file_hash='',
                product_map=restored['product_map'], size_map=restored['size_map'],
                expected=dict(import_new=1, import_update=0, errors=0),
            ),
            backup_dir=self.backup,
        )
        with r.connection(self.path) as c:
            remembered = c.execute(
                'SELECT l.contract_id FROM loans l JOIN units u ON u.id=l.unit_id WHERE u.barcode=?',
                ('MX2',),
            ).fetchone()[0]
        self.assertEqual(remembered, spare)

    def test_legacy_product_map_without_contract_id_still_resolves(self):
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute(
                'INSERT INTO legacy_idcode_product_map(customer_id,old_product_code,customer_product_id,custom_item_key,contract_id,updated_at) '
                'VALUES(?,?,?,?,?,?)',
                (1, 'OP1', 10, '', None, now),
            )
            c.commit()
        rows = [_id_row(MasterCode='MX1', KID='K1', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01')]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx', size_map={'1|OP1|M': 'M'},
        ))
        self.assertEqual(plan['product_map'].get('1|OP1'), 10)
        self.assertNotIn('contract_id', plan['product_groups'][0])
        self.assertEqual(plan['product_groups'][0]['selected_label'], 'P1 ／ 白衣WEB ／ 白')
        self.assertEqual(plan['counts']['errors'], 0)
        self.assertEqual(plan['counts']['import_new'], 1)
        idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                file_hash=plan['file_hash'], product_file_hash='',
                product_map=plan['product_map'], size_map=plan['size_map'],
                expected=dict(import_new=1, import_update=0, errors=0),
            ),
            backup_dir=self.backup,
        )
        with r.connection(self.path) as c:
            loan = c.execute(
                'SELECT l.contract_id FROM loans l JOIN units u ON u.id=l.unit_id WHERE u.barcode=?',
                ('MX1',),
            ).fetchone()[0]
            mapped = dict(c.execute(
                'SELECT customer_product_id, contract_id FROM legacy_idcode_product_map WHERE old_product_code=?',
                ('OP1',),
            ).fetchone())
        self.assertEqual(loan, self.contract_id)
        self.assertEqual(mapped['customer_product_id'], 10)
        self.assertIsNone(mapped['contract_id'])

    def test_contract_id_column_migrates_without_losing_rows(self):
        path = Path(self.temp.name) / 'legacy-map.sqlite3'
        r.initialize(path)
        with sqlite3.connect(path) as c:
            c.execute('ALTER TABLE legacy_idcode_product_map RENAME TO legacy_idcode_product_map_old')
            c.execute(
                'CREATE TABLE legacy_idcode_product_map('
                'customer_id INTEGER NOT NULL, old_product_code TEXT NOT NULL, '
                'customer_product_id INTEGER NOT NULL, custom_item_key TEXT NOT NULL DEFAULT \'\', '
                'updated_at TEXT NOT NULL, PRIMARY KEY(customer_id, old_product_code))'
            )
            c.execute(
                'INSERT INTO legacy_idcode_product_map(customer_id,old_product_code,customer_product_id,custom_item_key,updated_at) '
                'VALUES(1,?,?,?,?)',
                ('OP-OLD', 10, '', '2026-01-01T00:00:00'),
            )
            c.execute('DROP TABLE legacy_idcode_product_map_old')
            c.commit()
        r.initialize(path)
        with r.connection(path) as c:
            cols = {row[1] for row in c.execute('PRAGMA table_info(legacy_idcode_product_map)')}
            self.assertIn('contract_id', cols)
            row = dict(c.execute(
                'SELECT customer_product_id, contract_id FROM legacy_idcode_product_map WHERE old_product_code=?',
                ('OP-OLD',),
            ).fetchone())
            loaded = idcode.load_product_map(c)
        self.assertEqual(row['customer_product_id'], 10)
        self.assertIsNone(row['contract_id'])
        self.assertEqual(loaded[(1, 'OP-OLD')], (None, 10))

    def _wearer_contract_state(self):
        with r.connection(self.path) as c:
            links = [
                row[0] for row in c.execute(
                    'SELECT contract_id FROM wearer_contracts WHERE wearer_id=? ORDER BY contract_id',
                    (self.wearer_id,),
                )
            ]
            primary = c.execute('SELECT contract_id FROM wearers WHERE id=?', (self.wearer_id,)).fetchone()[0]
        return links, primary

    def _apply_idcode_rows(self, rows, product_map, size_map, contract_rows, expected_new):
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        contract = self._contract_file(contract_rows)
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            contract_file=_b64(contract), contract_filename='contract.xlsx',
            product_map=product_map, size_map=size_map,
        ))
        self.assertEqual(plan['counts']['errors'], 0)
        self.assertEqual(plan['counts']['import_new'], expected_new)
        result = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                contract_file=_b64(contract), contract_filename='contract.xlsx',
                file_hash=plan['file_hash'], product_file_hash='', contract_file_hash=plan['contract_file_hash'],
                product_map=plan['product_map'], size_map=plan['size_map'],
                expected=dict(import_new=expected_new, import_update=0, errors=0),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], expected_new)
        return plan

    def test_rental_and_lease_barcodes_do_not_change_wearer_contracts(self):
        lease = self._add_contract('リース契約', 'リース', 10, 1)
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute('DELETE FROM wearer_contracts')
            c.execute('UPDATE wearers SET contract_id=NULL WHERE id=?', (self.wearer_id,))
            c.execute(
                "INSERT INTO wearers(customer_id,employee_code,name,status,version,created_at,updated_at,external_key) "
                "VALUES(1,'E2','佐藤','在籍',1,?,?,?)",
                (now, now, 'oldkid:K2'),
            )
            lease_wearer = c.execute("SELECT id FROM wearers WHERE external_key='oldkid:K2'").fetchone()[0]
            c.commit()
        before_links, before_primary = self._wearer_contract_state()
        self.assertEqual(before_links, [])
        self.assertIsNone(before_primary)
        self._apply_idcode_rows(
            [
                _id_row(MasterCode='RL1', KID='K1', 商品コード='OP-R', サイズ='M', 登録年月日='2024-01-01'),
                _id_row(MasterCode='LS1', KID='K2', 商品コード='OP-L', サイズ='M', 登録年月日='2024-01-02'),
            ],
            {
                '1|レンタル|OP-R': dict(contract_id=self.contract_id, customer_product_id=10),
                '1|リース|OP-L': dict(contract_id=lease, customer_product_id=10),
            },
            {'1|OP-R|M': 'M', '1|OP-L|M': 'M'},
            [
                dict(KID='K1', 契約区分='P', 削除フラグ=''),
                dict(KID='K2', 契約区分='R', 削除フラグ=''),
            ],
            2,
        )
        links, primary = self._wearer_contract_state()
        self.assertEqual(links, [])
        self.assertIsNone(primary)
        with r.connection(self.path) as c:
            lease_links = [
                row[0] for row in c.execute(
                    'SELECT contract_id FROM wearer_contracts WHERE wearer_id=?', (lease_wearer,),
                )
            ]
            lease_primary = c.execute('SELECT contract_id FROM wearers WHERE id=?', (lease_wearer,)).fetchone()[0]
        self.assertEqual(lease_links, [])
        self.assertIsNone(lease_primary)
        with r.connection(self.path) as c:
            loans = {
                row['barcode']: dict(row)
                for row in c.execute(
                    'SELECT u.barcode, l.contract_id, l.relation_type FROM loans l JOIN units u ON u.id=l.unit_id'
                )
            }
        self.assertEqual(loans['RL1']['contract_id'], self.contract_id)
        self.assertEqual(loans['RL1']['relation_type'], '貸与')
        self.assertEqual(loans['LS1']['contract_id'], lease)
        self.assertEqual(loans['LS1']['relation_type'], '貸与')

    def test_active_cl_barcode_appends_contract_returned_or_discarded_does_not(self):
        self.data['products'].append(dict(id=2, code='P2', name='CL衣', color='', sizes=['M']))
        self.data['handles'].append(dict(id=20, customer_id=1, product_id=2, embroidery=''))
        cl = self._add_contract('CL契約', 'CL', 20, 2)
        with r.connection(self.path) as c:
            c.execute('DELETE FROM wearer_contracts')
            c.execute('UPDATE wearers SET contract_id=NULL WHERE id=?', (self.wearer_id,))
            c.commit()
        self._apply_idcode_rows(
            [_id_row(MasterCode='CLRET', KID='K1', 商品コード='OP-C', サイズ='M', 返却フラグ='2',
                     登録年月日='2024-01-01', 最終入荷日='2024-02-01')],
            {'1|CL|OP-C': dict(contract_id=cl, customer_product_id=20)},
            {'1|OP-C|M': 'M'},
            [dict(KID='K1', 契約区分='O', 削除フラグ='')],
            1,
        )
        links, primary = self._wearer_contract_state()
        self.assertEqual(links, [])
        self.assertIsNone(primary)
        self._apply_idcode_rows(
            [_id_row(MasterCode='CLDIS', KID='K1', 商品コード='OP-C', サイズ='M', 廃棄日='2024-03-01',
                     登録年月日='2024-01-02')],
            {'1|CL|OP-C': dict(contract_id=cl, customer_product_id=20)},
            {'1|OP-C|M': 'M'},
            [dict(KID='K1', 契約区分='O', 削除フラグ='')],
            1,
        )
        links, primary = self._wearer_contract_state()
        self.assertEqual(links, [])
        self.assertIsNone(primary)
        self._apply_idcode_rows(
            [_id_row(MasterCode='CLACT', KID='K1', 商品コード='OP-C', サイズ='M', 登録年月日='2024-01-03')],
            {'1|CL|OP-C': dict(contract_id=cl, customer_product_id=20)},
            {'1|OP-C|M': 'M'},
            [dict(KID='K1', 契約区分='O', 削除フラグ='')],
            1,
        )
        links, primary = self._wearer_contract_state()
        self.assertEqual(links, [cl])
        self.assertEqual(primary, cl)
        with r.connection(self.path) as c:
            loans = {
                row['barcode']: dict(row)
                for row in c.execute(
                    'SELECT u.barcode, l.contract_id, l.relation_type, l.returned_date '
                    'FROM loans l JOIN units u ON u.id=l.unit_id'
                )
            }
            statuses = {row['barcode']: row['status'] for row in c.execute('SELECT barcode, status FROM units')}
        self.assertEqual(loans['CLRET']['contract_id'], cl)
        self.assertIsNotNone(loans['CLRET']['returned_date'])
        self.assertEqual(loans['CLDIS']['contract_id'], cl)
        self.assertEqual(statuses['CLDIS'], '廃棄')
        self.assertEqual(loans['CLACT']['contract_id'], cl)
        self.assertEqual(loans['CLACT']['relation_type'], '着用登録')
        self.assertIsNone(loans['CLACT']['returned_date'])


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


def _id_csv_bytes(n):
    """識別コードマスタの最小CSV。同じMasterCodeを繰り返し、行数上限だけを見る。"""
    cells = [''] * len(ID_HEADERS)
    cells[ID_HEADERS.index('MasterCode')] = 'MC1'
    cells[ID_HEADERS.index('KID')] = 'K1'
    line = ','.join(cells)
    return (','.join(ID_HEADERS) + '\n' + (line + '\n') * n).encode('utf-8')


def _importable_id_csv():
    cells = [''] * len(ID_HEADERS)
    cells[ID_HEADERS.index('MasterCode')] = 'MC-SIZE'
    cells[ID_HEADERS.index('KID')] = 'K1'
    cells[ID_HEADERS.index('商品コード')] = 'OP1'
    cells[ID_HEADERS.index('サイズ')] = 'M'
    cells[ID_HEADERS.index('登録年月日')] = '2024-01-01'
    return (','.join(ID_HEADERS) + '\n' + ','.join(cells) + '\n').encode('utf-8')


def _padded_id_csv(size):
    """取り込み可能な1行のあとに空白行を足して、指定バイト数のCSVにする。"""
    prefix = _importable_id_csv()
    if len(prefix) >= size:
        raise AssertionError('prefix exceeds target size')
    line = b' ' * 1000 + b'\n'
    need = size - len(prefix)
    reps, rem = divmod(need, len(line))
    blob = prefix + line * reps + (b'\n' * rem)
    if len(blob) != size:
        raise AssertionError(len(blob))
    return blob


class IdcodeImportLimitTest(unittest.TestCase):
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

    def tearDown(self):
        self.temp.cleanup()

    def _preview_csv(self, blob, filename='id.csv'):
        return idcode.preview(self.path, self.data, dict(file=_b64(blob), filename=filename))

    def _apply_csv(self, blob, plan, filename='id.csv'):
        counts = plan['counts']
        return idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename=filename,
                file_hash=plan['file_hash'], product_file_hash='',
                expected=dict(import_new=counts['import_new'], import_update=0, errors=counts['errors']),
            ),
            backup_dir=self.backup,
        )

    def test_request_limit_fits_15mb_masters_and_8mb_contract(self):
        import server
        four = int(4 * legacy.MAX_BYTES * 4 / 3) + 500_000
        bundle = int((3 * idcode.MASTER_FILE_MAX_BYTES + legacy.MAX_BYTES) * 4 / 3) + 500_000
        self.assertEqual(legacy.MAX_BYTES, 8_000_000)
        self.assertEqual(legacy.MAX_ROWS, 20_000)
        self.assertEqual(idcode.MASTER_FILE_MAX_BYTES, 15_000_000)
        self.assertEqual(idcode.IDCODE_MAX_ROWS, 40_000)
        self.assertGreater(bundle, four)
        self.assertEqual(idcode.MAX_REQUEST_BYTES, max(legacy.MAX_REQUEST_BYTES, four, bundle))
        self.assertGreaterEqual(idcode.MAX_REQUEST_BYTES, bundle)
        self.assertGreater(idcode.MAX_REQUEST_BYTES, legacy.MAX_REQUEST_BYTES)
        limit = server.web_request_body_limit()
        self.assertGreaterEqual(limit, idcode.MAX_REQUEST_BYTES)
        self.assertGreaterEqual(limit, bundle)

    def test_default_row_cap_stays_20000(self):
        raw = _b64(_id_csv_bytes(1))
        real = legacy._csv_table

        def inflate(blob, required, optional, label):
            sheet, table = real(blob, required, optional, label)
            return sheet, [table[0]] * 20_001

        with mock.patch.object(legacy, '_csv_table', inflate):
            with self.assertRaises(ValueError) as ctx:
                legacy.read_table(
                    raw, 'id.csv',
                    required=idcode.REQUIRED_HEADERS, optional=(),
                    preferred_sheet=idcode.IDCODE_SHEET, label='識別コードマスタ',
                )
        self.assertEqual(str(ctx.exception), '取り込みは2万行以内のファイルで行ってください。')
        product = '商品コード,商品名,削除フラグ\nP,作業着,0\n'.encode('utf-8')
        with mock.patch.object(legacy, '_csv_table', inflate):
            with self.assertRaises(ValueError) as product_ctx:
                idcode.parse_product_master(_b64(product), 'dbo_M_商品マスタ.csv')
        self.assertEqual(str(product_ctx.exception), '取り込みは2万行以内のファイルで行ってください。')

    def test_idcode_preview_and_apply_accept_20001_and_40000_rows(self):
        for n in (20_001, 40_000):
            blob = _id_csv_bytes(n)
            plan = self._preview_csv(blob)
            self.assertEqual(plan['counts']['rows'], n)
            self.assertEqual(plan['counts']['errors'], n)
            self.assertEqual(plan['error_summary'][0]['reason'], 'ファイル内でMasterCodeが重複しています')
            self.assertEqual(plan['max_bytes'], idcode.MASTER_FILE_MAX_BYTES)
            result = self._apply_csv(blob, plan)
            self.assertEqual(result['saved'], 0)
            self.assertEqual(result['counts']['rows'], n)

    def test_idcode_rejects_40001_rows(self):
        blob = _id_csv_bytes(40_001)
        with self.assertRaises(ValueError) as preview_ctx:
            self._preview_csv(blob)
        self.assertEqual(str(preview_ctx.exception), '取り込みは4万行以内のファイルで行ってください。')
        with self.assertRaises(ValueError) as apply_ctx:
            idcode.apply(
                self.path, self.data, self.owner,
                dict(confirm=True, file=_b64(blob), filename='id.csv', file_hash='x'),
                backup_dir=self.backup,
            )
        self.assertEqual(str(apply_ctx.exception), '取り込みは4万行以内のファイルで行ってください。')

    def _preview_importable(self, blob):
        return idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='dbo_M_識別コードマスタ.csv',
            product_map={'1|OP1': 10}, size_map={'1|OP1|M': 'M'},
        ))

    def test_idcode_master_accepts_over_8mb_through_15mb(self):
        over_old = _padded_id_csv(legacy.MAX_BYTES + 1)
        self.assertGreater(len(over_old), legacy.MAX_BYTES)
        self.assertLess(len(over_old), idcode.MASTER_FILE_MAX_BYTES)
        plan = self._preview_importable(over_old)
        self.assertEqual(plan['counts']['rows'], 1)
        self.assertEqual(plan['counts']['import_new'], 1)
        self.assertEqual(plan['max_bytes'], idcode.MASTER_FILE_MAX_BYTES)
        exact = _padded_id_csv(idcode.MASTER_FILE_MAX_BYTES)
        self.assertEqual(len(exact), idcode.MASTER_FILE_MAX_BYTES)
        plan = self._preview_importable(exact)
        self.assertEqual(plan['counts']['rows'], 1)
        self.assertEqual(plan['counts']['import_new'], 1)
        self.assertTrue(plan['can_apply'])
        counts = plan['counts']
        result = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(exact), filename='dbo_M_識別コードマスタ.csv',
                file_hash=plan['file_hash'], product_file_hash='',
                product_map={'1|OP1': 10}, size_map={'1|OP1|M': 'M'},
                expected=dict(import_new=counts['import_new'], import_update=0, errors=counts['errors']),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], 1)

    def test_skip_product_choice_is_remembered_after_apply(self):
        self.assertEqual(idcode.SKIP_PRODUCT, '__skip__')
        self.assertTrue(idcode.is_skip_choice('__skip__'))
        self.assertTrue(idcode.is_skip_choice((None, '__skip__')))
        self.assertFalse(idcode.is_skip_choice(10))
        self.assertEqual(idcode.parse_choice('__skip__'), (None, '__skip__'))
        self.assertEqual(idcode.parse_choice((None, '__skip__')), (None, '__skip__'))
        self.assertEqual(idcode.serialize_choice((None, '__skip__')), '__skip__')
        self.assertEqual(
            idcode.normalize_product_map({'1|OPOLD': '__skip__'}),
            {(1, '', 'OPOLD'): (None, '__skip__')},
        )

        rows = [
            _id_row(MasterCode='SK1', KID='K1', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
            _id_row(MasterCode='SK2', KID='K1', 商品コード='OPOLD', サイズ='LL', 登録年月日='2024-01-02'),
            _id_row(MasterCode='SK3', KID='K1', 商品コード='OPOLD', サイズ='3L', 登録年月日='2024-01-03'),
        ]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10, '1|OPOLD': '__skip__'},
            size_map={'1|OP1|M': 'M'},
        ))
        self.assertEqual(plan['counts']['skip_excluded'], 2)
        self.assertEqual(plan['counts']['unresolved_products'], 0)
        self.assertEqual(plan['counts']['unresolved_sizes'], 0)
        self.assertEqual(plan['counts']['errors'], 0)
        self.assertEqual(plan['counts']['import_new'], 1)
        self.assertTrue(plan['can_apply'])
        self.assertEqual(plan['product_map'].get('1|OPOLD'), '__skip__')
        skipped = next(g for g in plan['product_groups'] if g['old_product_code'] == 'OPOLD')
        self.assertTrue(skipped['excluded'])
        self.assertEqual(skipped['sizes'], [])
        self.assertEqual(skipped['selected_label'], '取り込まない')
        kept = next(g for g in plan['product_groups'] if g['old_product_code'] == 'OP1')
        self.assertFalse(kept.get('excluded'))

        all_skip = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': '__skip__', '1|OPOLD': '__skip__'},
        ))
        self.assertEqual(all_skip['counts']['skip_excluded'], 3)
        self.assertEqual(all_skip['counts']['import_new'], 0)
        self.assertTrue(all_skip['can_apply'])
        self.assertTrue(all_skip['can_commit'])

        result = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                file_hash=plan['file_hash'], product_file_hash='',
                product_map=plan['product_map'], size_map=plan['size_map'],
                expected=dict(import_new=1, import_update=0, errors=0),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], 1)
        with r.connection(self.path) as c:
            barcodes = {row[0] for row in c.execute('SELECT barcode FROM units')}
            self.assertEqual(barcodes, {'SK1'})
            self.assertEqual(c.execute('SELECT COUNT(*) FROM loans').fetchone()[0], 1)
            mapped = {
                row['old_product_code']: dict(row)
                for row in c.execute(
                    'SELECT old_product_code, customer_product_id, custom_item_key, contract_id '
                    'FROM legacy_idcode_product_map'
                )
            }
            self.assertEqual(mapped.get('OP1', {}).get('customer_product_id'), 10)
            self.assertEqual(mapped.get('OPOLD', {}).get('customer_product_id'), 0)
            self.assertEqual(mapped.get('OPOLD', {}).get('custom_item_key'), idcode.SKIP_PRODUCT)
            self.assertIsNone(mapped.get('OPOLD', {}).get('contract_id'))
            loaded = idcode.load_product_map(c)
            self.assertEqual(loaded.get((1, 'OPOLD')), (None, idcode.SKIP_PRODUCT))

        again = idcode.preview(self.path, self.data, dict(
            file=_b64(_xlsx([
                _id_row(MasterCode='SK4', KID='K1', 商品コード='OPOLD', サイズ='M', 登録年月日='2024-01-04'),
            ], idcode.IDCODE_SHEET, ID_HEADERS)),
            filename='id.xlsx',
        ))
        self.assertEqual(again['counts']['unresolved_products'], 0)
        self.assertEqual(again['product_map'].get('1|OPOLD'), '__skip__')
        self.assertTrue(again['product_groups'][0].get('excluded'))

    def test_skip_product_overrides_saved_map_without_changing_it(self):
        rows = [_id_row(MasterCode='SV1', KID='K1', 商品コード='OPZ', サイズ='L', 登録年月日='2024-01-01')]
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
        later_rows = [
            _id_row(MasterCode='SV2', KID='K1', 商品コード='OP1', サイズ='M', 登録年月日='2024-02-01'),
            _id_row(MasterCode='SV3', KID='K1', 商品コード='OPZ', サイズ='L', 登録年月日='2024-02-02'),
        ]
        later_blob = _xlsx(later_rows, idcode.IDCODE_SHEET, ID_HEADERS)
        skipped = idcode.preview(self.path, self.data, dict(
            file=_b64(later_blob), filename='id.xlsx',
            product_map={'1|OP1': 10, '1|OPZ': '__skip__'},
            size_map={'1|OP1|M': 'M'},
        ))
        self.assertEqual(skipped['counts']['skip_excluded'], 1)
        self.assertEqual(skipped['counts']['import_new'], 1)
        self.assertEqual(skipped['counts']['unresolved_products'], 0)
        self.assertTrue(skipped['can_apply'])
        self.assertEqual(skipped['product_map'].get('1|OPZ'), '__skip__')
        group = next(g for g in skipped['product_groups'] if g['old_product_code'] == 'OPZ')
        self.assertTrue(group['excluded'])
        self.assertEqual(group['selected_label'], '取り込まない')
        self.assertEqual(group['sizes'], [])
        with r.connection(self.path) as c:
            stored_before_apply = c.execute(
                'SELECT customer_product_id FROM legacy_idcode_product_map WHERE old_product_code=?',
                ('OPZ',),
            ).fetchone()
            self.assertEqual(stored_before_apply[0], 10)

        result = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(later_blob), filename='id.xlsx',
                file_hash=skipped['file_hash'], product_file_hash='',
                product_map=skipped['product_map'], size_map=skipped['size_map'],
                expected=dict(import_new=1, import_update=0, errors=0),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], 1)
        with r.connection(self.path) as c:
            barcodes = {row[0] for row in c.execute('SELECT barcode FROM units')}
            self.assertEqual(barcodes, {'SV1', 'SV2'})
            self.assertNotIn('SV3', barcodes)
            stored = dict(c.execute(
                'SELECT customer_product_id, custom_item_key, contract_id '
                'FROM legacy_idcode_product_map WHERE old_product_code=?',
                ('OPZ',),
            ).fetchone())
            self.assertEqual(stored['customer_product_id'], 0)
            self.assertEqual(stored['custom_item_key'], idcode.SKIP_PRODUCT)
            self.assertIsNone(stored['contract_id'])

        remembered = idcode.preview(self.path, self.data, dict(
            file=_b64(_xlsx([
                _id_row(MasterCode='SV4', KID='K1', 商品コード='OPZ', サイズ='L', 登録年月日='2024-03-01'),
            ], idcode.IDCODE_SHEET, ID_HEADERS)),
            filename='id.xlsx',
        ))
        self.assertEqual(remembered['product_map'].get('1|OPZ'), '__skip__')
        self.assertEqual(remembered['counts']['skip_excluded'], 1)
        self.assertEqual(remembered['counts']['import_new'], 0)
        self.assertTrue(remembered['product_groups'][0].get('excluded'))

    def _map_snapshot(self):
        with r.connection(self.path) as c:
            products = [
                dict(row) for row in c.execute(
                    'SELECT customer_id, old_product_code, customer_product_id, custom_item_key, contract_id '
                    'FROM legacy_idcode_product_map ORDER BY customer_id, old_product_code'
                )
            ]
            sizes = [
                dict(row) for row in c.execute(
                    'SELECT customer_id, old_product_code, old_size, size '
                    'FROM legacy_idcode_size_map ORDER BY customer_id, old_product_code, old_size'
                )
            ]
        return products, sizes

    def test_preview_save_maps_persists_product_skip_custom_and_size(self):
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,'CL白衣','その他','2026-01-01','','',1,NULL,1,?,?,NULL,'CL')",
                (now, now),
            )
            cl_id = c.execute("SELECT id FROM contracts WHERE name='CL白衣'").fetchone()[0]
            c.execute(
                'INSERT INTO contract_custom_lines(contract_id,item_key,display_name) VALUES(?,?,?)',
                (cl_id, 'cl:白衣', '白衣'),
            )
            c.commit()
        rows = [
            _id_row(MasterCode='SM1', KID='K1', 商品コード='OP1', サイズ='LL', 登録年月日='2024-01-01'),
            _id_row(MasterCode='SM2', KID='K1', 商品コード='OPOLD', サイズ='3L', 登録年月日='2024-01-02'),
            _id_row(MasterCode='SM3', KID='K1', 商品コード='OPCL', サイズ='LL', 登録年月日='2024-01-03'),
        ]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        before = self._map_snapshot()
        unsaved = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10, '1|OPOLD': '__skip__', '1|OPCL': 'cl:白衣'},
            size_map={'1|OP1|LL': 'L', '1|OPCL|LL': idcode.KEEP_OLD_SIZE},
        ))
        self.assertEqual(unsaved['counts']['unresolved_products'], 0)
        self.assertEqual(self._map_snapshot(), before)

        saved = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10, '1|OPOLD': '__skip__', '1|OPCL': 'cl:白衣'},
            size_map={'1|OP1|LL': 'L', '1|OPCL|LL': idcode.KEEP_OLD_SIZE},
            save_maps=True,
        ))
        self.assertEqual(saved['product_map'].get('1|OP1'), 10)
        self.assertEqual(saved['product_map'].get('1|OPOLD'), '__skip__')
        self.assertEqual(saved['product_map'].get('1|OPCL'), 'cl:白衣')
        self.assertEqual(saved['size_map'].get('1|OP1|LL'), 'L')
        with r.connection(self.path) as c:
            loaded = idcode.load_product_map(c)
            self.assertEqual(loaded.get((1, 'OP1')), (None, 10))
            self.assertEqual(loaded.get((1, 'OPOLD')), (None, idcode.SKIP_PRODUCT))
            self.assertEqual(loaded.get((1, 'OPCL')), (None, 'cl:白衣'))
            skip_row = dict(c.execute(
                'SELECT customer_product_id, custom_item_key, contract_id '
                'FROM legacy_idcode_product_map WHERE old_product_code=?',
                ('OPOLD',),
            ).fetchone())
            self.assertEqual(skip_row['customer_product_id'], 0)
            self.assertEqual(skip_row['custom_item_key'], idcode.SKIP_PRODUCT)
            self.assertIsNone(skip_row['contract_id'])
            sizes = {
                (row['old_product_code'], row['old_size']): row['size']
                for row in c.execute('SELECT old_product_code, old_size, size FROM legacy_idcode_size_map')
            }
            self.assertEqual(sizes.get(('OP1', 'LL')), 'L')
            self.assertEqual(sizes.get(('OPCL', 'LL')), idcode.KEEP_OLD_SIZE)

        restored = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
        ))
        self.assertEqual(restored['product_map'].get('1|OP1'), 10)
        self.assertEqual(restored['product_map'].get('1|OPOLD'), '__skip__')
        self.assertEqual(restored['product_map'].get('1|OPCL'), 'cl:白衣')
        self.assertEqual(restored['size_map'].get('1|OP1|LL'), 'L')
        self.assertEqual(restored['size_map'].get('1|OPCL|LL'), idcode.KEEP_OLD_SIZE)
        self.assertEqual(restored['counts']['unresolved_products'], 0)
        self.assertEqual(restored['counts']['unresolved_sizes'], 0)
        self.assertEqual(restored['counts']['skip_excluded'], 1)
        skip_group = next(g for g in restored['product_groups'] if g['old_product_code'] == 'OPOLD')
        self.assertTrue(skip_group.get('excluded'))

    def test_preview_save_maps_overwrites_remembered_skip(self):
        rows = [
            _id_row(MasterCode='OW1', KID='K1', 商品コード='OPOLD', サイズ='M', 登録年月日='2024-01-01'),
        ]
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        skipped = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OPOLD': '__skip__'},
            save_maps=True,
        ))
        self.assertEqual(skipped['product_map'].get('1|OPOLD'), '__skip__')
        with r.connection(self.path) as c:
            self.assertEqual(idcode.load_product_map(c).get((1, 'OPOLD')), (None, idcode.SKIP_PRODUCT))

        chosen = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OPOLD': 10},
            size_map={'1|OPOLD|M': 'M'},
            save_maps=True,
        ))
        self.assertEqual(chosen['product_map'].get('1|OPOLD'), 10)
        self.assertFalse(chosen['product_groups'][0].get('excluded'))
        with r.connection(self.path) as c:
            loaded = idcode.load_product_map(c)
            self.assertEqual(loaded.get((1, 'OPOLD')), (None, 10))
            row = dict(c.execute(
                'SELECT customer_product_id, custom_item_key FROM legacy_idcode_product_map WHERE old_product_code=?',
                ('OPOLD',),
            ).fetchone())
            self.assertEqual(row['customer_product_id'], 10)
            self.assertEqual(row['custom_item_key'], '')

        restored = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
        ))
        self.assertEqual(restored['product_map'].get('1|OPOLD'), 10)
        self.assertFalse(restored['product_groups'][0].get('excluded'))
        self.assertEqual(restored['counts']['unresolved_products'], 0)

    def test_idcode_master_rejects_over_15mb(self):
        raw = base64.b64encode(b'x' * (idcode.MASTER_FILE_MAX_BYTES + 1)).decode('ascii')
        self.assertLessEqual(len(raw), idcode.master_upload_text_limit())
        with self.assertRaises(ValueError) as preview_ctx:
            idcode.preview(self.path, self.data, dict(file=raw, filename='id.csv'))
        self.assertEqual(str(preview_ctx.exception), '識別コードマスタは15MB以下のファイルを選んでください。')
        with self.assertRaises(ValueError) as apply_ctx:
            idcode.apply(
                self.path, self.data, self.owner,
                dict(confirm=True, file=raw, filename='id.csv', file_hash='x'),
                backup_dir=self.backup,
            )
        self.assertEqual(str(apply_ctx.exception), '識別コードマスタは15MB以下のファイルを選んでください。')

    def test_client_checks_idcode_master_at_15mb(self):
        import subprocess
        root = Path(__file__).resolve().parents[1]
        app = (root / 'rental_management' / 'app.js').read_text(encoding='utf-8')
        html = (root / 'rental_management' / 'index.html').read_text(encoding='utf-8')
        self.assertIn('/rental/app.js?v=20270102_barcode_issue_merge2', html)
        self.assertIn('/org-diagram-height.js?v=20261212_idcode_pick_target', html)
        self.assertIn('idcodeFile.size > 15000000', app)
        self.assertIn('識別コードマスタは15MB以下にしてください。', app)
        self.assertIn('file.size > 8000000', app)
        self.assertIn('は8MB以下にしてください。', app)
        check = subprocess.run(['node', '--check', str(root / 'rental_management' / 'app.js')], capture_output=True, text=True)
        self.assertEqual(check.returncode, 0, check.stderr)


class IdcodeCompanyContractPickTest(unittest.TestCase):
    """識別コード取込の契約選択で、同じ内容の拠点契約を会社共通1件へまとめる。"""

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
            sites=[
                dict(id='sapporo', customer_id=1, name='札幌店'),
                dict(id='hakodate', customer_id=1, name='函館店'),
            ],
            presets=[],
            productDisplay={'1': dict(display_name='白衣WEB', photo_version=0)},
        )
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            self.company_id = self._insert_contract(
                c, '営業 / 通常契約', '1:dep1:k1', now,
            )
            self.sapporo_id = self._insert_contract(
                c, '札幌店 / 営業 / 通常契約', 'scope:sapporo:1:dep1:k1', now,
            )
            self.hakodate_id = self._insert_contract(
                c, '函館店 / 営業 / 通常契約', 'scope:hakodate:1:dep1:k1', now,
            )
            self.custom_id = self._insert_contract(
                c, '札幌店 / 営業 / 拠点専用', 'scope:sapporo:1:dep1:k-site', now,
            )
            self.manual_id = self._insert_contract(c, '手入力契約', None, now)
            self.wearer_sap = self._insert_wearer(c, 'K-SAP', '札幌太郎', 'sapporo', now)
            self.wearer_hak = self._insert_wearer(c, 'K-HAK', '函館花子', 'hakodate', now)
            self.wearer_none = self._insert_wearer(c, 'K-NONE', '本社次郎', '', now)
            c.commit()
        self.data['contract_masters'] = [
            dict(
                ref='1:dep1:k1',
                source_ref='1:dep1:k1',
                customer_id=1,
                department_id='dep1',
                department='営業',
                contract_key='k1',
                origin='company',
                applies=[
                    dict(node_id='sapporo', name='札幌店'),
                    dict(node_id='hakodate', name='函館店'),
                ],
                contract=dict(name='通常契約'),
            ),
            dict(
                ref='scope:sapporo:1:dep1:k-site',
                source_ref='scope:sapporo:1:dep1:k-site',
                customer_id=1,
                department_id='dep1',
                department='営業',
                contract_key='k-site',
                origin='site_custom',
                node_id='sapporo',
                applies=[dict(node_id='sapporo', name='札幌店')],
                contract=dict(name='拠点専用'),
            ),
        ]

    def tearDown(self):
        self.temp.cleanup()

    def _insert_contract(self, c, name, source_ref, now):
        c.execute(
            "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
            "VALUES(1,?,'個人レンタル','2026-01-01','','',1,?,1,?,?,NULL,'レンタル')",
            (name, source_ref, now, now),
        )
        cid = c.execute('SELECT id FROM contracts WHERE name=?', (name,)).fetchone()[0]
        c.execute(
            'INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)',
            (cid, 10, 1, 1),
        )
        return cid

    def _insert_wearer(self, c, kid, name, site_id, now):
        c.execute(
            "INSERT INTO wearers(customer_id,employee_code,name,status,site_id,version,created_at,updated_at,external_key) "
            "VALUES(1,?,?, '在籍',?,1,?,?,?)",
            (kid, name, site_id or None, now, now, 'oldkid:' + kid),
        )
        return c.execute('SELECT id FROM wearers WHERE employee_code=?', (kid,)).fetchone()[0]

    def _preview(self, rows, **extra):
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        body = dict(file=_b64(blob), filename='id.xlsx')
        body.update(extra)
        return idcode.preview(self.path, self.data, body), blob

    def test_preview_collapses_same_company_contracts_and_keeps_others(self):
        rows = [_id_row(MasterCode='MX1', KID='K-SAP', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01')]
        plan, _blob = self._preview(rows)
        by_id = {item['contract_id']: item for item in plan['contracts']}
        self.assertIn(self.company_id, by_id)
        self.assertNotIn(self.sapporo_id, by_id)
        self.assertNotIn(self.hakodate_id, by_id)
        self.assertEqual(by_id[self.company_id]['name'], '営業 / 通常契約')
        self.assertIn(self.custom_id, by_id)
        self.assertEqual(by_id[self.custom_id]['name'], '札幌店 / 営業 / 拠点専用')
        self.assertIn(self.manual_id, by_id)
        self.assertEqual(by_id[self.manual_id]['name'], '手入力契約')
        same_product = [
            item['contract_id']
            for item in plan['contracts']
            if any(product.get('customer_product_id') == 10 for product in item['products'])
        ]
        self.assertEqual(set(same_product), {self.company_id, self.custom_id, self.manual_id})

        bare = dict(self.data)
        bare.pop('contract_masters')
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        legacy_plan = idcode.preview(self.path, bare, dict(file=_b64(blob), filename='id.xlsx'))
        legacy_ids = {item['contract_id'] for item in legacy_plan['contracts']}
        self.assertEqual(
            legacy_ids,
            {self.company_id, self.sapporo_id, self.hakodate_id, self.custom_id, self.manual_id},
        )

    def test_company_representative_falls_back_to_first_site_contract(self):
        with r.connection(self.path) as c:
            c.execute('UPDATE contracts SET active=0 WHERE id=?', (self.company_id,))
            c.commit()
        rows = [_id_row(MasterCode='MX1', KID='K-SAP', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01')]
        plan, _blob = self._preview(rows)
        by_id = {item['contract_id']: item for item in plan['contracts']}
        first_site = min(self.sapporo_id, self.hakodate_id)
        other_site = max(self.sapporo_id, self.hakodate_id)
        self.assertIn(first_site, by_id)
        self.assertNotIn(other_site, by_id)
        self.assertNotIn(self.company_id, by_id)
        self.assertEqual(by_id[first_site]['name'], '営業 / 通常契約')
        self.assertNotIn('札幌店', by_id[first_site]['name'])
        self.assertNotIn('函館店', by_id[first_site]['name'])

    def test_preview_and_apply_bind_wearer_site_or_representative(self):
        rows = [
            _id_row(MasterCode='SAP1', KID='K-SAP', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
            _id_row(MasterCode='HAK1', KID='K-HAK', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
            _id_row(MasterCode='NONE1', KID='K-NONE', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
        ]
        plan, blob = self._preview(
            rows,
            product_map={'1|OP1': f'{self.company_id}|10'},
            size_map={'1|OP1|M': 'M'},
        )
        self.assertEqual(plan['counts']['errors'], 0)
        self.assertEqual(plan['counts']['import_new'], 3)
        self.assertTrue(plan['can_apply'])
        self.assertEqual(plan['product_map']['1|OP1'], f'{self.company_id}|10')
        self.assertEqual(plan['product_groups'][0]['contract_id'], self.company_id)
        self.assertEqual(plan['product_groups'][0]['selected_label'], '営業 / 通常契約 ／ P1 ／ 白衣WEB ／ 白')
        result = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                file_hash=plan['file_hash'], product_file_hash='',
                product_map={'1|OP1': f'{self.company_id}|10'}, size_map=plan['size_map'],
                expected=dict(import_new=3, import_update=0, errors=0),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], 3)
        with r.connection(self.path) as c:
            loans = {
                row['barcode']: row['contract_id']
                for row in c.execute(
                    'SELECT u.barcode, l.contract_id FROM loans l JOIN units u ON u.id=l.unit_id'
                )
            }
            mapped = c.execute(
                'SELECT contract_id FROM legacy_idcode_product_map WHERE old_product_code=?',
                ('OP1',),
            ).fetchone()[0]
        self.assertEqual(loans['SAP1'], self.sapporo_id)
        self.assertEqual(loans['HAK1'], self.hakodate_id)
        self.assertEqual(loans['NONE1'], self.company_id)
        self.assertEqual(mapped, self.company_id)

    def test_site_custom_choice_is_not_remapped_to_other_sites(self):
        rows = [_id_row(MasterCode='HAK2', KID='K-HAK', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01')]
        plan, blob = self._preview(
            rows,
            product_map={'1|OP1': f'{self.custom_id}|10'},
            size_map={'1|OP1|M': 'M'},
        )
        self.assertEqual(plan['counts']['errors'], 0)
        self.assertEqual(plan['product_map']['1|OP1'], f'{self.custom_id}|10')
        self.assertEqual(plan['product_groups'][0]['contract_id'], self.custom_id)
        idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                file_hash=plan['file_hash'], product_file_hash='',
                product_map=plan['product_map'], size_map=plan['size_map'],
                expected=dict(import_new=1, import_update=0, errors=0),
            ),
            backup_dir=self.backup,
        )
        with r.connection(self.path) as c:
            loan = c.execute(
                'SELECT l.contract_id FROM loans l JOIN units u ON u.id=l.unit_id WHERE u.barcode=?',
                ('HAK2',),
            ).fetchone()[0]
        self.assertEqual(loan, self.custom_id)

    def test_saved_site_contract_memory_normalizes_to_representative(self):
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute(
                'INSERT INTO legacy_idcode_product_map(customer_id,old_product_code,customer_product_id,custom_item_key,contract_id,updated_at) '
                'VALUES(?,?,?,?,?,?)',
                (1, 'OP1', 10, '', self.sapporo_id, now),
            )
            c.commit()
        rows = [_id_row(MasterCode='SAP9', KID='K-SAP', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01')]
        plan, blob = self._preview(rows, size_map={'1|OP1|M': 'M'})
        self.assertEqual(plan['product_map'].get('1|OP1'), f'{self.company_id}|10')
        self.assertEqual(plan['product_groups'][0]['contract_id'], self.company_id)
        self.assertEqual(plan['product_groups'][0]['selected_label'], '営業 / 通常契約 ／ P1 ／ 白衣WEB ／ 白')
        submitted, _blob = self._preview(
            rows,
            product_map={'1|OP1': f'{self.hakodate_id}|10'},
            size_map={'1|OP1|M': 'M'},
        )
        self.assertEqual(submitted['product_map'].get('1|OP1'), f'{self.company_id}|10')
        self.assertEqual(submitted['product_groups'][0]['contract_id'], self.company_id)
        self.assertEqual(submitted['counts']['import_new'], 1)
        idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                file_hash=plan['file_hash'], product_file_hash='',
                product_map=plan['product_map'], size_map=plan['size_map'],
                expected=dict(import_new=1, import_update=0, errors=0),
            ),
            backup_dir=self.backup,
        )
        with r.connection(self.path) as c:
            loan = c.execute(
                'SELECT l.contract_id FROM loans l JOIN units u ON u.id=l.unit_id WHERE u.barcode=?',
                ('SAP9',),
            ).fetchone()[0]
            mapped = c.execute(
                'SELECT contract_id FROM legacy_idcode_product_map WHERE old_product_code=?',
                ('OP1',),
            ).fetchone()[0]
        self.assertEqual(loan, self.sapporo_id)
        self.assertEqual(mapped, self.company_id)


class IdcodeDepartmentContractPickTest(unittest.TestCase):
    """識別コード取込の契約選択で、同じ内容の部署契約を1件へまとめる。"""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        self.backup = Path(self.temp.name) / 'backups'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='会社A', customerCode='A')],
            products=[
                dict(id=1, code='P1', name='白衣在庫', color='白', sizes=['M', 'L']),
                dict(id=2, code='P2', name='帽子在庫', color='紺', sizes=['F']),
            ],
            handles=[
                dict(id=10, customer_id=1, product_id=1, embroidery=''),
                dict(id=20, customer_id=1, product_id=2, embroidery=''),
            ],
            sites=[
                dict(id='sapporo', customer_id=1, name='札幌店'),
                dict(id='hakodate', customer_id=1, name='函館店'),
            ],
            presets=[],
            productDisplay={'1': dict(display_name='白衣WEB', photo_version=0)},
        )
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            self.mfg_id = self._insert_contract(c, '製造部 / レンタル契約A', '1:dep-mfg:kA', now, hid=10)
            self.sales_id = self._insert_contract(c, '営業部 / レンタル契約A', '1:dep-sales:kA', now, hid=10)
            self.office_id = self._insert_contract(c, '事務所 / レンタル契約A', '1:dep-office:kA', now, hid=10)
            self.wearer_mfg = self._insert_wearer(c, 'K-MFG', '製造太郎', '', '製造部', now)
            self.wearer_sales = self._insert_wearer(c, 'K-SALES', '営業花子', '', '営業部', now)
            self.wearer_office = self._insert_wearer(c, 'K-OFFICE', '事務所次郎', '', '事務所', now)
            c.commit()
        self.data['contract_masters'] = [
            self._master('1:dep-mfg:kA', 'dep-mfg', '製造部', 'レンタル契約A'),
            self._master('1:dep-sales:kA', 'dep-sales', '営業部', 'レンタル契約A'),
            self._master('1:dep-office:kA', 'dep-office', '事務所', 'レンタル契約A'),
        ]
        self.representative_id = min(self.mfg_id, self.sales_id, self.office_id)

    def tearDown(self):
        self.temp.cleanup()

    def _master(self, ref, department_id, department, name, *, node_id=None, scope_name='顧客共通', origin='company', applies=None):
        return dict(
            ref=ref,
            source_ref=ref,
            customer_id=1,
            department_id=department_id,
            department=department,
            contract_key='kA',
            origin=origin,
            node_id=node_id,
            scope_name=scope_name,
            applies=list(applies or []),
            contract=dict(name=name),
        )

    def _insert_contract(self, c, name, source_ref, now, *, hid=10, product_id=1, service_type='レンタル'):
        c.execute(
            "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
            "VALUES(1,?,'個人レンタル','2026-01-01','','',1,?,1,?,?,NULL,?)",
            (name, source_ref, now, now, service_type),
        )
        cid = c.execute('SELECT id FROM contracts WHERE name=?', (name,)).fetchone()[0]
        c.execute(
            'INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)',
            (cid, hid, product_id, 1),
        )
        return cid

    def _insert_wearer(self, c, kid, name, site_id, department, now):
        c.execute(
            "INSERT INTO wearers(customer_id,employee_code,name,status,site_id,department,version,created_at,updated_at,external_key) "
            "VALUES(1,?,?, '在籍',?,?,1,?,?,?)",
            (kid, name, site_id or None, department, now, now, 'oldkid:' + kid),
        )
        return c.execute('SELECT id FROM wearers WHERE employee_code=?', (kid,)).fetchone()[0]

    def _preview(self, rows, **extra):
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        body = dict(file=_b64(blob), filename='id.xlsx')
        body.update(extra)
        return idcode.preview(self.path, self.data, body), blob

    def test_preview_collapses_same_department_contracts_to_body_name(self):
        rows = [_id_row(MasterCode='MX1', KID='K-MFG', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01')]
        plan, _blob = self._preview(rows)
        by_id = {item['contract_id']: item for item in plan['contracts']}
        self.assertIn(self.representative_id, by_id)
        self.assertEqual(len([item for item in plan['contracts'] if item['customer_id'] == 1]), 1)
        self.assertEqual(by_id[self.representative_id]['name'], 'レンタル契約A')
        self.assertNotIn(self.mfg_id if self.mfg_id != self.representative_id else self.sales_id, by_id)
        self.assertNotIn('製造部', by_id[self.representative_id]['name'])
        self.assertNotIn('営業部', by_id[self.representative_id]['name'])
        self.assertNotIn('事務所', by_id[self.representative_id]['name'])

    def test_apply_routes_representative_to_wearer_department(self):
        rows = [
            _id_row(MasterCode='MFG1', KID='K-MFG', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
            _id_row(MasterCode='SAL1', KID='K-SALES', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
            _id_row(MasterCode='OFF1', KID='K-OFFICE', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
        ]
        plan, blob = self._preview(
            rows,
            product_map={'1|OP1': f'{self.representative_id}|10'},
            size_map={'1|OP1|M': 'M'},
        )
        self.assertEqual(plan['counts']['errors'], 0)
        self.assertEqual(plan['counts']['import_new'], 3)
        self.assertTrue(plan['can_apply'])
        self.assertEqual(plan['product_map']['1|OP1'], f'{self.representative_id}|10')
        self.assertEqual(plan['product_groups'][0]['contract_id'], self.representative_id)
        self.assertEqual(plan['product_groups'][0]['selected_label'], 'レンタル契約A ／ P1 ／ 白衣WEB ／ 白')
        result = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                file_hash=plan['file_hash'], product_file_hash='',
                product_map={'1|OP1': f'{self.representative_id}|10'}, size_map=plan['size_map'],
                expected=dict(import_new=3, import_update=0, errors=0),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], 3)
        with r.connection(self.path) as c:
            loans = {
                row['barcode']: row['contract_id']
                for row in c.execute(
                    'SELECT u.barcode, l.contract_id FROM loans l JOIN units u ON u.id=l.unit_id'
                )
            }
            mapped = c.execute(
                'SELECT contract_id FROM legacy_idcode_product_map WHERE old_product_code=?',
                ('OP1',),
            ).fetchone()[0]
        self.assertEqual(loans['MFG1'], self.mfg_id)
        self.assertEqual(loans['SAL1'], self.sales_id)
        self.assertEqual(loans['OFF1'], self.office_id)
        self.assertEqual(mapped, self.representative_id)

    def test_same_name_different_products_stay_separate(self):
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute('DELETE FROM contract_lines WHERE contract_id=?', (self.office_id,))
            c.execute(
                'INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)',
                (self.office_id, 20, 2, 1),
            )
            c.commit()
        rows = [_id_row(MasterCode='MX2', KID='K-MFG', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01')]
        plan, _blob = self._preview(rows)
        by_id = {item['contract_id']: item for item in plan['contracts']}
        shared_id = min(self.mfg_id, self.sales_id)
        other_id = max(self.mfg_id, self.sales_id)
        self.assertIn(shared_id, by_id)
        self.assertNotIn(other_id, by_id)
        self.assertIn(self.office_id, by_id)
        self.assertEqual(by_id[shared_id]['name'], 'レンタル契約A')
        self.assertEqual(by_id[self.office_id]['name'], '事務所 / レンタル契約A')

    def test_same_name_different_prices_stay_separate(self):
        self.data['common_contracts'] = [
            dict(ref='1:dep-mfg:kA', customer_id=1, department='製造部', contract=dict(
                name='レンタル契約A',
                uniforms=[dict(customer_product_id=10, cleaning_fee=100, active=True)],
            )),
            dict(ref='1:dep-sales:kA', customer_id=1, department='営業部', contract=dict(
                name='レンタル契約A',
                uniforms=[dict(customer_product_id=10, cleaning_fee=100, active=True)],
            )),
            dict(ref='1:dep-office:kA', customer_id=1, department='事務所', contract=dict(
                name='レンタル契約A',
                uniforms=[dict(customer_product_id=10, cleaning_fee=200, active=True)],
            )),
        ]
        rows = [_id_row(MasterCode='MX3', KID='K-MFG', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01')]
        plan, _blob = self._preview(rows)
        by_id = {item['contract_id']: item for item in plan['contracts']}
        shared_id = min(self.mfg_id, self.sales_id)
        other_id = max(self.mfg_id, self.sales_id)
        self.assertIn(shared_id, by_id)
        self.assertNotIn(other_id, by_id)
        self.assertIn(self.office_id, by_id)
        self.assertEqual(by_id[shared_id]['name'], 'レンタル契約A')
        self.assertEqual(by_id[self.office_id]['name'], '事務所 / レンタル契約A')
        prices = {
            item['contract_id']: next(product.get('unit_price') for product in item['products'] if product.get('customer_product_id') == 10)
            for item in plan['contracts']
        }
        self.assertEqual(prices[shared_id], 100)
        self.assertEqual(prices[self.office_id], 200)

    def test_apply_prefers_site_and_department_contract(self):
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            sap_mfg = self._insert_contract(c, '札幌店 / 製造部 / レンタル契約A', 'scope:sapporo:1:dep-mfg:kA', now)
            sap_sales = self._insert_contract(c, '札幌店 / 営業部 / レンタル契約A', 'scope:sapporo:1:dep-sales:kA', now)
            hak_sales = self._insert_contract(c, '函館店 / 営業部 / レンタル契約A', 'scope:hakodate:1:dep-sales:kA', now)
            self._insert_wearer(c, 'K-SAP-SALES', '札幌営業', 'sapporo', '営業部', now)
            c.commit()
        self.data['contract_masters'] = [
            self._master(
                '1:dep-mfg:kA', 'dep-mfg', '製造部', 'レンタル契約A',
                applies=[dict(node_id='sapporo', name='札幌店')],
            ),
            self._master(
                '1:dep-sales:kA', 'dep-sales', '営業部', 'レンタル契約A',
                applies=[
                    dict(node_id='sapporo', name='札幌店'),
                    dict(node_id='hakodate', name='函館店'),
                ],
            ),
            self._master('1:dep-office:kA', 'dep-office', '事務所', 'レンタル契約A'),
        ]
        representative = min(self.mfg_id, self.sales_id, self.office_id)
        rows = [_id_row(MasterCode='SAPS1', KID='K-SAP-SALES', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01')]
        plan, blob = self._preview(
            rows,
            product_map={'1|OP1': f'{representative}|10'},
            size_map={'1|OP1|M': 'M'},
        )
        self.assertEqual(plan['counts']['errors'], 0)
        self.assertEqual(len(plan['contracts']), 1)
        self.assertEqual(plan['contracts'][0]['name'], 'レンタル契約A')
        self.assertEqual(plan['product_groups'][0]['selected_label'], 'レンタル契約A ／ P1 ／ 白衣WEB ／ 白')
        idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                file_hash=plan['file_hash'], product_file_hash='',
                product_map=plan['product_map'], size_map=plan['size_map'],
                expected=dict(import_new=1, import_update=0, errors=0),
            ),
            backup_dir=self.backup,
        )
        with r.connection(self.path) as c:
            loan = c.execute(
                'SELECT l.contract_id FROM loans l JOIN units u ON u.id=l.unit_id WHERE u.barcode=?',
                ('SAPS1',),
            ).fetchone()[0]
        self.assertEqual(loan, sap_sales)
        self.assertNotEqual(loan, sap_mfg)
        self.assertNotEqual(loan, hak_sales)


class IdcodeSizeResolveTest(unittest.TestCase):
    """識別コード取込のサイズ解決。ダミーデータのみ。"""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.data = dict(
            customers=[dict(id=1, name='会社A', customerCode='A')],
            products=[
                dict(id=1, code='P1', name='白衣在庫', color='白', sizes=['M', 'L']),
                dict(id=2, code='P2', name='別商品在庫', color='紺', sizes=['S', 'XL']),
            ],
            handles=[
                dict(id=10, customer_id=1, product_id=1, embroidery=''),
                dict(id=20, customer_id=1, product_id=2, embroidery=''),
            ],
            sites=[],
            presets=[],
            productDisplay={},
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
            c.execute('INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)', (cid, 20, 2, 3))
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

    def _table(self, rows):
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        _raw, _sheet, table = legacy.read_table(
            _b64(blob), 'id.xlsx',
            required=idcode.REQUIRED_HEADERS, optional=(),
            preferred_sheet=idcode.IDCODE_SHEET, label='識別コードマスタ',
        )
        return table

    def test_resolve_size_keep_old_or_foreign_size_rematches_stock(self):
        product = dict(sizes=['M', 'L'])
        self.assertEqual(idcode.resolve_size(product, 'M', idcode.KEEP_OLD_SIZE), 'M')
        self.assertEqual(idcode.resolve_size(product, 'Ｍ', idcode.KEEP_OLD_SIZE), 'M')
        self.assertEqual(idcode.resolve_size(product, ' m ', idcode.KEEP_OLD_SIZE), 'M')
        self.assertEqual(idcode.resolve_size(product, 'M', 'S'), 'M')
        self.assertEqual(idcode.resolve_size(product, 'Ｍ', 'XL'), 'M')
        self.assertEqual(idcode.resolve_size(product, 'M', ''), 'M')
        self.assertEqual(idcode.resolve_size(product, 'M', None), 'M')

    def test_resolve_size_keeps_explicit_stock_assignment(self):
        product = dict(sizes=['M', 'L'])
        self.assertEqual(idcode.resolve_size(product, 'M', 'L'), 'L')
        self.assertEqual(idcode.resolve_size(product, 'Ｍ', 'L'), 'L')

    def test_resolve_size_unmatched_keeps_old(self):
        product = dict(sizes=['M', 'L'])
        self.assertEqual(idcode.resolve_size(product, 'LL', idcode.KEEP_OLD_SIZE), idcode.KEEP_OLD_SIZE)
        self.assertEqual(idcode.resolve_size(product, 'LL', 'S'), idcode.KEEP_OLD_SIZE)
        self.assertEqual(idcode.resolve_size(product, 'LL', ''), idcode.KEEP_OLD_SIZE)
        self.assertEqual(idcode.resolve_size(product, '', idcode.KEEP_OLD_SIZE), idcode.KEEP_OLD_SIZE)
        self.assertEqual(idcode.resolve_size(product, '', ''), '')
        self.assertEqual(idcode.resolve_size(product, '', None), '')
        self.assertEqual(idcode.resolve_size(product, '', 'S'), '')

    def test_build_plan_stale_keep_old_or_foreign_size_resolves_to_stock(self):
        table = self._table([
            _id_row(MasterCode='SZ1', KID='K1', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
            _id_row(MasterCode='SZ2', KID='K1', 商品コード='OP1', サイズ='Ｍ', 登録年月日='2024-01-02'),
            _id_row(MasterCode='SZ3', KID='K1', 商品コード='OP1', サイズ='m', 登録年月日='2024-01-03'),
        ])
        for mapped in (idcode.KEEP_OLD_SIZE, 'S', 'XL'):
            plan = idcode.build_plan(
                self.path, self.data, table, {},
                product_map={'1|OP1': 10},
                size_map={'1|OP1|M': mapped, '1|OP1|m': mapped},
            )
            group = next(g for g in plan['product_groups'] if g['old_product_code'] == 'OP1')
            by_old = {s['old_size']: s for s in group['sizes']}
            self.assertEqual(by_old['M']['size'], 'M', mapped)
            self.assertFalse(by_old['M']['needs_pick'], mapped)
            self.assertEqual(by_old['m']['size'], 'M', mapped)
            self.assertFalse(by_old['m']['needs_pick'], mapped)
            self.assertEqual(plan['counts']['unresolved_sizes'], 0, mapped)
            self.assertEqual(plan['counts']['off_master_size'], 0, mapped)
            self.assertEqual(plan['size_map'].get('1|OP1|M'), 'M', mapped)
            self.assertEqual(plan['size_map'].get('1|OP1|m'), 'M', mapped)

    def test_build_plan_keeps_explicit_other_stock_size(self):
        table = self._table([
            _id_row(MasterCode='SZL', KID='K1', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
        ])
        plan = idcode.build_plan(
            self.path, self.data, table, {},
            product_map={'1|OP1': 10},
            size_map={'1|OP1|M': 'L'},
        )
        group = next(g for g in plan['product_groups'] if g['old_product_code'] == 'OP1')
        by_old = {s['old_size']: s for s in group['sizes']}
        self.assertEqual(by_old['M']['size'], 'L')
        self.assertFalse(by_old['M']['needs_pick'])
        self.assertEqual(plan['size_map'].get('1|OP1|M'), 'L')
        self.assertEqual(plan['actions'][0]['payload']['size'], 'L')

    def test_build_plan_unmatched_size_still_needs_pick(self):
        table = self._table([
            _id_row(MasterCode='SZX', KID='K1', 商品コード='OP1', サイズ='LL', 登録年月日='2024-01-01'),
        ])
        plan = idcode.build_plan(
            self.path, self.data, table, {},
            product_map={'1|OP1': 10},
            size_map={'1|OP1|LL': 'S'},
        )
        group = next(g for g in plan['product_groups'] if g['old_product_code'] == 'OP1')
        by_old = {s['old_size']: s for s in group['sizes']}
        self.assertEqual(by_old['LL']['size'], idcode.KEEP_OLD_SIZE)
        self.assertTrue(by_old['LL']['needs_pick'])
        self.assertEqual(plan['size_map'].get('1|OP1|LL'), idcode.KEEP_OLD_SIZE)
        self.assertEqual(plan['counts']['off_master_size'], 1)

    def test_old_size_matches_stock_uses_normalized_inventory_sizes(self):
        product = dict(sizes=['M', 'L'])
        self.assertTrue(idcode.old_size_matches_stock(product, 'M'))
        self.assertTrue(idcode.old_size_matches_stock(product, 'Ｍ'))
        self.assertTrue(idcode.old_size_matches_stock(product, ' m '))
        self.assertFalse(idcode.old_size_matches_stock(product, 'LL'))
        self.assertFalse(idcode.old_size_matches_stock(product, ''))
        self.assertFalse(idcode.old_size_matches_stock(None, 'M'))

    def test_assigned_off_master_size_keeps_picker_and_is_not_counted(self):
        table = self._table([
            _id_row(MasterCode='SZM', KID='K1', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
            _id_row(MasterCode='SZLL1', KID='K1', 商品コード='OP1', サイズ='LL', 登録年月日='2024-01-02'),
            _id_row(MasterCode='SZLL2', KID='K1', 商品コード='OP1', サイズ='LL', 登録年月日='2024-01-03'),
        ])
        plan = idcode.build_plan(
            self.path, self.data, table, {},
            product_map={'1|OP1': 10},
            size_map={'1|OP1|LL': 'L'},
        )
        group = next(g for g in plan['product_groups'] if g['old_product_code'] == 'OP1')
        by_old = {s['old_size']: s for s in group['sizes']}
        self.assertEqual(by_old['M']['size'], 'M')
        self.assertFalse(by_old['M']['needs_pick'])
        self.assertNotIn('count', by_old['M'])
        self.assertNotIn('lines', by_old['M'])
        self.assertEqual(by_old['LL']['size'], 'L')
        self.assertTrue(by_old['LL']['needs_pick'])
        self.assertIn('L', by_old['LL']['options'])
        self.assertIn(idcode.KEEP_OLD_SIZE, by_old['LL']['options'])
        self.assertEqual(by_old['LL']['rows'], [3, 4])
        self.assertEqual(by_old['LL']['count'], 2)
        self.assertEqual([line['master_code'] for line in by_old['LL']['lines']], ['SZLL1', 'SZLL2'])
        self.assertEqual(plan['size_map'].get('1|OP1|LL'), 'L')
        self.assertEqual(plan['counts']['unresolved_sizes'], 0)
        self.assertEqual(plan['counts']['off_master_size'], 0)
        self.assertEqual(plan['counts']['import_new'], 3)
        self.assertTrue(plan['can_apply'])
        sizes = {action['payload']['barcode']: action['payload']['size'] for action in plan['actions']}
        self.assertEqual(sizes['SZM'], 'M')
        self.assertEqual(sizes['SZLL1'], 'L')
        self.assertEqual(sizes['SZLL2'], 'L')
        again = idcode.build_plan(
            self.path, self.data, table, {},
            product_map={'1|OP1': 10},
            size_map=plan['size_map'],
        )
        again_group = next(g for g in again['product_groups'] if g['old_product_code'] == 'OP1')
        again_by_old = {s['old_size']: s for s in again_group['sizes']}
        self.assertEqual(again_by_old['LL']['size'], 'L')
        self.assertTrue(again_by_old['LL']['needs_pick'])
        self.assertFalse(again_by_old['M']['needs_pick'])
        self.assertEqual(again['counts']['off_master_size'], 0)

    def test_build_plan_skip_and_custom_item_unchanged(self):
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,'CL白衣','その他','2026-01-01','','',1,NULL,1,?,?,NULL,'CL')",
                (now, now),
            )
            cl_id = c.execute("SELECT id FROM contracts WHERE name='CL白衣'").fetchone()[0]
            c.execute(
                'INSERT INTO contract_custom_lines(contract_id,item_key,display_name) VALUES(?,?,?)',
                (cl_id, 'cl:白衣', '白衣'),
            )
            c.commit()
        table = self._table([
            _id_row(MasterCode='SK1', KID='K1', 商品コード='OPSKIP', サイズ='M', 登録年月日='2024-01-01'),
            _id_row(MasterCode='CL1', KID='K1', 商品コード='OPCL', サイズ='LL', 登録年月日='2024-01-02'),
        ])
        skipped = idcode.build_plan(
            self.path, self.data, table, {},
            product_map={'1|OPSKIP': idcode.SKIP_PRODUCT, '1|OPCL': 'cl:白衣'},
            size_map={'1|OPSKIP|M': idcode.KEEP_OLD_SIZE, '1|OPCL|LL': idcode.KEEP_OLD_SIZE},
        )
        skip_group = next(g for g in skipped['product_groups'] if g['old_product_code'] == 'OPSKIP')
        self.assertTrue(skip_group.get('excluded'))
        self.assertEqual(skip_group['selected_label'], '取り込まない')
        custom_group = next(g for g in skipped['product_groups'] if g['old_product_code'] == 'OPCL')
        self.assertTrue(custom_group['is_custom'])
        self.assertEqual(custom_group['sizes'][0]['size'], 'LL')
        self.assertFalse(custom_group['sizes'][0]['needs_pick'])
        self.assertEqual(skipped['counts']['skip_excluded'], 1)
        self.assertEqual(skipped['counts']['import_new'], 1)


if __name__ == '__main__':
    unittest.main()
