"""着用者制服の使用中／未返却／返却済切替と未返却フラグ（ダミーデータのみ）。"""
from __future__ import annotations

import base64
import io
import sqlite3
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
CSS = (ROOT / 'rental_management' / 'style.css').read_text(encoding='utf-8')
DOM_JS = ROOT / 'tests' / 'test_rental_uniform_status_tabs_dom.js'
APP_VERSION = '20270102_barcode_issue_merge2'
STYLE_VERSION = '20270102_barcode_issue_merge2'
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


class UniformStatusTabsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        self.backup = Path(self.temp.name) / 'backups'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='ダミー顧客甲')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='')],
            sites=[dict(id='s1', customer_id=1, name='本店')],
            presets=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body):
        return r.save(self.path, self.data, self.owner, body)

    def get(self, entity, **kwargs):
        return r.get(self.path, self.data, dict(entity=entity, customer_id=1, **kwargs))

    def _seed_contract_wearer(self):
        contract = self.save(dict(
            entity='contract', customer_id=1, name='ダミー契約', kind='個人レンタル',
            service_type='レンタル', start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=3)],
        ))['id']
        wearer = self.save(dict(
            entity='wearer', customer_id=1, employee_code='E1', name='ダミー太郎',
            status='在籍', contract_ids=[contract],
        ))['id']
        return contract, wearer

    def _issue(self, contract, wearer, barcode, unreturned=0):
        unit = self.save(dict(
            entity='unit', customer_id=1, barcode=barcode, customer_product_id=10,
            size='M', status='待機', ownership='自社所有', unreturned=unreturned,
        ))['id']
        loan = self.save(dict(
            entity='loan', action='issue', unit_id=unit, wearer_id=wearer,
            contract_id=contract, issued_date='2026-11-01',
        ))['id']
        return unit, loan

    def test_schema_adds_unreturned_column_on_existing_db(self):
        legacy_path = Path(self.temp.name) / 'legacy.sqlite3'
        with sqlite3.connect(legacy_path) as c:
            c.executescript("""
                CREATE TABLE rental_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                INSERT INTO rental_meta VALUES('schema_version','7');
                CREATE TABLE units(id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL,asset_code TEXT NOT NULL UNIQUE,barcode TEXT NOT NULL UNIQUE,customer_product_id INTEGER NOT NULL,product_id INTEGER NOT NULL,size TEXT NOT NULL,status TEXT NOT NULL DEFAULT '待機',acquired_date TEXT NOT NULL DEFAULT '',notes TEXT NOT NULL DEFAULT '',version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,external_key TEXT UNIQUE,inseam_cm REAL,wash_count INTEGER NOT NULL DEFAULT 0,branch_no TEXT NOT NULL DEFAULT '',relabel_needed INTEGER NOT NULL DEFAULT 0);
            """)
            c.execute(
                "INSERT INTO units(id,customer_id,asset_code,barcode,customer_product_id,product_id,size,created_at,updated_at) "
                "VALUES(1,1,'RU-1','BC1',10,1,'M','t','t')"
            )
            c.commit()
        r.initialize(legacy_path)
        with r.connection(legacy_path) as c:
            cols = {row[1] for row in c.execute('PRAGMA table_info(units)')}
            self.assertIn('unreturned', cols)
            self.assertEqual(c.execute('SELECT unreturned FROM units WHERE id=1').fetchone()[0], 0)

    def test_save_unit_unreturned_and_return_clears_flag(self):
        contract, wearer = self._seed_contract_wearer()
        unit, loan = self._issue(contract, wearer, 'U-RET', unreturned=1)
        saved = self.get('units', id=unit)['rows'][0]
        self.assertEqual(saved['unreturned'], 1)
        omitted = self.save(dict(
            entity='unit', id=unit, version=saved['version'], customer_id=1,
            barcode='U-RET', customer_product_id=10, size='M', status='待機',
            ownership='自社所有',
        ))
        self.assertTrue(omitted['ok'])
        self.assertEqual(self.get('units', id=unit)['rows'][0]['unreturned'], 1)
        loan_row = self.get('loans', id=loan)['rows'][0]
        self.assertEqual(loan_row['unreturned'], 1)
        self.assertEqual(loan_row['unit_status'], '待機')
        returned = self.save(dict(
            entity='loan', action='return', id=loan, version=loan_row['version'],
            returned_date='2026-11-11',
        ))
        self.assertTrue(returned['ok'])
        self.assertEqual(self.get('units', id=unit)['rows'][0]['unreturned'], 0)
        self.assertEqual(self.get('loans', id=loan)['rows'][0]['unreturned'], 0)

    def test_wearer_loan_count_excludes_unreturned(self):
        contract, wearer = self._seed_contract_wearer()
        self._issue(contract, wearer, 'U-IN', unreturned=0)
        self._issue(contract, wearer, 'U-OUT', unreturned=1)
        row = self.get('wearers', id=wearer)['rows'][0]
        self.assertEqual(row['loan_count'], 1)
        listed = self.get('loans', wearer_id=wearer)
        self.assertEqual(listed['total'], 2)
        self.assertEqual(listed['pageSize'], 500)
        flags = {item['barcode']: item['unreturned'] for item in listed['rows']}
        self.assertEqual(flags['U-IN'], 0)
        self.assertEqual(flags['U-OUT'], 1)

    def test_idcode_return_flag_sets_and_overwrites_unreturned(self):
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

        rows = [
            _id_row(MasterCode='F0', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='0', 登録年月日='2024-01-01'),
            _id_row(MasterCode='F1', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='1', 登録年月日='2024-01-02'),
            _id_row(MasterCode='F2', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='2', 登録年月日='2024-01-03', 最終入荷日='2024-02-01'),
            _id_row(MasterCode='F3', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='3', 登録年月日='2024-01-04'),
        ]
        blob = _xlsx(rows)
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10}, size_map={'1|OP1|M': 'M'},
        ))
        self.assertEqual(plan['counts']['import_new'], 4)
        result = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                file_hash=plan['file_hash'], product_file_hash='',
                product_map=plan['product_map'], size_map=plan['size_map'],
                expected=dict(import_new=4, import_update=0, errors=plan['counts']['errors']),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], 4)
        with r.connection(self.path) as c:
            flags = {row['barcode']: row['unreturned'] for row in c.execute('SELECT barcode, unreturned FROM units')}
        self.assertEqual(flags['F0'], 0)
        self.assertEqual(flags['F1'], 1)
        self.assertEqual(flags['F2'], 0)
        self.assertEqual(flags['F3'], 0)

        again_rows = [
            _id_row(MasterCode='F0', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='1', 登録年月日='2024-01-01'),
            _id_row(MasterCode='F1', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='0', 登録年月日='2024-01-02'),
            _id_row(MasterCode='F2', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='1', 登録年月日='2024-01-03'),
            _id_row(MasterCode='F3', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='1', 登録年月日='2024-01-04'),
        ]
        again_blob = _xlsx(again_rows)
        again = idcode.preview(self.path, self.data, dict(file=_b64(again_blob), filename='id2.xlsx'))
        self.assertEqual(again['counts']['import_new'], 0)
        self.assertEqual(again['counts']['import_update'], 3)
        self.assertEqual(again['counts']['skip_conflict'], 0)
        self.assertEqual(again['counts']['keep_closed'], 1)
        self.assertEqual(again['counts']['errors'], 0)
        updated = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(again_blob), filename='id2.xlsx',
                file_hash=again['file_hash'], product_file_hash='',
                product_map=again['product_map'], size_map=again['size_map'],
                expected=dict(import_new=0, import_update=3, errors=again['counts']['errors']),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(updated['saved'], 3)
        with r.connection(self.path) as c:
            flags = {row['barcode']: row['unreturned'] for row in c.execute('SELECT barcode, unreturned FROM units')}
        self.assertEqual(flags['F0'], 1)
        self.assertEqual(flags['F1'], 0)
        self.assertEqual(flags['F2'], 0)
        self.assertEqual(flags['F3'], 1)

        same = idcode.preview(self.path, self.data, dict(file=_b64(again_blob), filename='id2.xlsx'))
        self.assertEqual(same['counts']['import_update'], 0)
        self.assertEqual(same['counts']['skip_conflict'], 0)
        self.assertEqual(same['counts']['keep_closed'], 1)
        self.assertEqual(same['counts']['skip_unchanged'], 3)

    def test_idcode_reimport_overwrites_relabel_and_unreturned_for_same_customer(self):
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
            c.execute(
                "INSERT INTO units(customer_id,asset_code,barcode,customer_product_id,product_id,size,status,acquired_date,notes,"
                "version,created_at,updated_at,external_key,ownership,wash_count,branch_no,relabel_needed,unreturned) "
                "VALUES(2,'RU-OTHER','OTHER1',10,1,'M','修理','','',1,?,?,?,'自社所有',0,'',1,0)",
                (now, now, 'oldmaster:OTHER1'),
            )
            c.commit()

        blob = _xlsx([
            _id_row(MasterCode='KEEP1', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='3', 登録年月日='2024-01-01'),
        ])
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10}, size_map={'1|OP1|M': 'M'},
        ))
        idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                file_hash=plan['file_hash'], product_file_hash='',
                product_map=plan['product_map'], size_map=plan['size_map'],
                expected=dict(import_new=1, import_update=0, errors=plan['counts']['errors']),
            ),
            backup_dir=self.backup,
        )
        with r.connection(self.path) as c:
            c.execute("UPDATE units SET status='修理' WHERE barcode='KEEP1'")
            c.commit()
            before = dict(c.execute("SELECT status, relabel_needed, unreturned FROM units WHERE barcode='KEEP1'").fetchone())
        self.assertEqual(before['status'], '修理')
        self.assertEqual(before['relabel_needed'], 1)
        self.assertEqual(before['unreturned'], 0)

        changed = _xlsx([
            _id_row(MasterCode='KEEP1', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='1', 登録年月日='2024-01-01'),
        ])
        update_plan = idcode.preview(self.path, self.data, dict(file=_b64(changed), filename='id2.xlsx'))
        self.assertEqual(update_plan['counts']['import_update'], 1)
        idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(changed), filename='id2.xlsx',
                file_hash=update_plan['file_hash'], product_file_hash='',
                product_map=update_plan['product_map'], size_map=update_plan['size_map'],
                expected=dict(import_new=0, import_update=1, errors=update_plan['counts']['errors']),
            ),
            backup_dir=self.backup,
        )
        with r.connection(self.path) as c:
            after = dict(c.execute("SELECT status, relabel_needed, unreturned FROM units WHERE barcode='KEEP1'").fetchone())
        self.assertEqual(after['status'], '修理')
        self.assertEqual(after['relabel_needed'], 0)
        self.assertEqual(after['unreturned'], 1)

        other = _xlsx([
            _id_row(MasterCode='OTHER1', KID='K1', 商品コード='OP1', サイズ='M', 返却フラグ='1', 登録年月日='2024-01-01'),
        ])
        other_plan = idcode.preview(self.path, self.data, dict(
            file=_b64(other), filename='other.xlsx',
            product_map={'1|OP1': 10}, size_map={'1|OP1|M': 'M'},
        ))
        self.assertEqual(other_plan['counts']['skip_conflict'], 1)
        self.assertEqual(other_plan['counts']['import_update'], 0)
        self.assertEqual(other_plan['counts']['import_new'], 0)
        with r.connection(self.path) as c:
            other_row = dict(c.execute("SELECT customer_id, status, relabel_needed, unreturned FROM units WHERE barcode='OTHER1'").fetchone())
        self.assertEqual(other_row['customer_id'], 2)
        self.assertEqual(other_row['status'], '修理')
        self.assertEqual(other_row['relabel_needed'], 1)
        self.assertEqual(other_row['unreturned'], 0)

    def test_cache_version_and_hidden_unassigned_panel(self):
        self.assertIn(f'/rental/app.js?v={APP_VERSION}', HTML)
        self.assertIn(f'/rental/style.css?v={STYLE_VERSION}', HTML)
        self.assertIn('/org-diagram-height.js?v=20261212_idcode_pick_target', HTML)
        self.assertIn('id="uniforms-status-tabs"', HTML)
        self.assertIn('id="unassigned-panel"', HTML)
        self.assertIn('unassigned.hidden = true', APP)
        self.assertIn("records('loans', { wearer_id: wearerId, page: 1 })", APP)
        self.assertNotIn("status: '使用中'", APP)
        self.assertIn("['未返却', r.unreturned ? 'あり' : 'なし']", APP)
        self.assertIn('.uniforms-status-tabs', CSS)
        self.assertIn('.uniform-row-muted', CSS)

    def test_uniform_status_tabs_dom(self):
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
