"""旧契約マスタからの着用者取り込み（ダミーデータのみ）。"""
import base64
import csv
import hashlib
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook

from rental_management import service as r
from rental_management import legacy_import as legacy


HEADERS = [
    'KID', '顧客コード', '契約区分', '部署名', 'セットコード', '個人コード', '個人名',
    'データ作成日', 'データ更新日', 'レンタル開始日', 'レンタル終了日', '契約金額',
    'ネームラベル出力名', '納品場所', 'ロッカー列', 'ロッカーNo', '退社フラグ', '特記事項',
    '移動先', '請求フラグ', 'レンタル当月金額', 'レンタル請求対象FLG', 'レンタル期間FLG',
    'レンタル日数', '請求特記事項', '削除フラグ',
]


def _xlsx(rows, sheet='dbo_M_契約マスタ'):
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    ws.append(HEADERS)
    for row in rows:
        ws.append([row.get(h, '') for h in HEADERS])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _csv(rows):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=HEADERS, extrasaction='ignore')
    writer.writeheader()
    for row in rows:
        writer.writerow({h: row.get(h, '') for h in HEADERS})
    return buf.getvalue().encode('utf-8-sig')


def _b64(blob):
    return base64.b64encode(blob).decode()


class LegacyImportTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        self.backup = Path(self.temp.name) / 'backups'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.sales = dict(id=2, name='営業', role='sales', manage=0, must_change=0)
        self.warehouse = dict(id=3, name='倉庫', role='warehouse', manage=0, must_change=0)
        self.admin = dict(id=4, name='管理者', role='sales', manage=1, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='会社A', customerCode='C001'), dict(id=2, name='会社B', customerCode='C002')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='')],
            sites=[],
            presets=[],
            common_contracts=[
                dict(
                    ref='1:dep1:k1', customer_id=1, node_id=None, department='営業部',
                    contract=dict(id='k1', name='レンタル契約', kind='個人レンタル', active=True, service_type='レンタル', uniforms=[]),
                ),
                dict(
                    ref='1:dep1:k2', customer_id=1, node_id=None, department='営業部',
                    contract=dict(id='k2', name='リース契約', kind='リース', active=True, service_type='リース', uniforms=[]),
                ),
            ],
        )
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,'営業部 / レンタル契約','個人レンタル','2026-01-01','','',1,'1:dep1:k1',1,?,?, 'common:1:dep1:k1','レンタル')",
                (now, now),
            )
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,'営業部 / リース契約','リース','2026-01-01','','',1,'1:dep1:k2',1,?,?, 'common:1:dep1:k2','リース')",
                (now, now),
            )
            c.commit()

    def tearDown(self):
        self.temp.cleanup()

    def sample_rows(self):
        return [
            dict(KID='K1', 顧客コード='C001', 契約区分='P', 部署名='営業部', 個人コード='1406山田', 個人名='山田',
                 レンタル開始日='2024-04-01', 特記事項='12345', 削除フラグ=''),
            dict(KID='K2', 顧客コード='C001', 契約区分='R', 部署名='営業部', 個人コード='1407佐藤', 個人名='佐藤',
                 レンタル開始日='2024-04-01', 特記事項='バーコード：白 ネーム：青 その他', 削除フラグ=''),
            dict(KID='K3', 顧客コード='C001', 契約区分='Z', 部署名='営業部', 個人コード='1408鈴木', 個人名='鈴木',
                 レンタル開始日='2024-04-01', 特記事項='', 削除フラグ=''),
            dict(KID='K4', 顧客コード='C001', 契約区分='P', 部署名='営業部', 個人コード='1409削除', 個人名='削除行',
                 レンタル開始日='2024-04-01', 削除フラグ='1'),
        ]

    def test_can_import_roles(self):
        self.assertTrue(legacy.can_import(self.owner))
        self.assertTrue(legacy.can_import(self.admin))
        self.assertFalse(legacy.can_import(self.sales))
        self.assertFalse(legacy.can_import(self.warehouse))
        self.assertFalse(legacy.can_import(self.owner, view_as='sales'))

    def test_preview_does_not_write(self):
        blob = _xlsx(self.sample_rows())
        before = self.path.read_bytes()
        plan = legacy.preview(self.path, self.data, dict(file=_b64(blob), filename='dummy.xlsx'))
        self.assertEqual(plan['counts']['deleted'], 1)
        self.assertEqual(plan['counts']['import_new'], 3)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(plan['file_hash'], hashlib.sha256(blob).hexdigest())
        text = json.dumps(plan, ensure_ascii=False)
        self.assertNotIn('山田', text)
        self.assertNotIn('佐藤', text)
        self.assertNotIn('1406', text)

    def test_notes_and_service_types(self):
        blob = _xlsx(self.sample_rows())
        plan = legacy.preview(self.path, self.data, dict(file=_b64(blob), filename='dummy.xlsx'))
        self.assertEqual(plan['notes_split'].get('staff_code'), 1)
        self.assertEqual(plan['notes_split'].get('barcode_color'), 1)
        self.assertEqual(plan['notes_split'].get('name_color'), 1)
        self.assertEqual(plan['unknown_service_types'], [{'value': 'Z', 'count': 1}])
        self.assertGreaterEqual(plan['contract_miss'].get('unknown_type', 0), 1)

    def test_apply_requires_confirm_and_matching_hash(self):
        blob = _xlsx(self.sample_rows())
        raw = _b64(blob)
        plan = legacy.preview(self.path, self.data, dict(file=raw, filename='dummy.xlsx'))
        with self.assertRaises(ValueError):
            legacy.apply(self.path, self.data, self.owner, dict(file=raw, filename='dummy.xlsx', file_hash=plan['file_hash'], customer_map=plan['customer_map'], expected=plan['counts']), backup_dir=self.backup)
        other = _xlsx(self.sample_rows()[:1])
        with self.assertRaises(ValueError):
            legacy.apply(
                self.path, self.data, self.owner,
                dict(
                    file=_b64(other), filename='dummy.xlsx', confirm=True, file_hash=plan['file_hash'],
                    customer_map=plan['customer_map'], existing_kid_policy='skip',
                    expected=dict(import_new=plan['counts']['import_new'], import_update=0, errors=0),
                ),
                backup_dir=self.backup,
            )
        self.assertEqual(r.get(self.path, self.data, dict(entity='wearers'))['total'], 0)

    def test_import_transaction_and_kid_skip(self):
        blob = _xlsx(self.sample_rows())
        raw = _b64(blob)
        plan = legacy.preview(self.path, self.data, dict(file=raw, filename='dummy.xlsx'))
        result = legacy.apply(
            self.path, self.data, self.owner,
            dict(
                file=raw, filename='dummy.xlsx', confirm=True, file_hash=plan['file_hash'],
                customer_map=plan['customer_map'], existing_kid_policy='skip',
                expected=dict(import_new=plan['counts']['import_new'], import_update=0, errors=plan['counts']['errors']),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], 3)
        self.assertTrue(list(self.backup.glob('rental-before-legacy-import-*.sqlite3')))
        wearers = r.get(self.path, self.data, dict(entity='wearers'))['rows']
        by_code = {w['employee_code']: w for w in wearers}
        self.assertEqual(by_code['1406']['staff_code'], '12345')
        self.assertEqual(by_code['1407']['barcode_color'], '白')
        self.assertEqual(by_code['1407']['name_color'], '青')
        self.assertIn('その他', by_code['1407']['notes'])
        self.assertEqual(by_code['1408']['contract_ids'], [])
        self.assertTrue(by_code['1406']['contract_ids'])

        again = legacy.preview(self.path, self.data, dict(file=raw, filename='dummy.xlsx', existing_kid_policy='skip'))
        self.assertEqual(again['counts']['skip_existing_kid'], 3)
        self.assertEqual(again['counts']['import_new'], 0)

    def test_employee_collision_rolls_back(self):
        r.import_wearer(
            self.path, self.data, self.owner,
            dict(customer_id=1, employee_code='1406', name='既存', status='在籍', contract_ids=[]),
            legacy=dict(kid='OTHER', old_customer_code='C001'),
        )
        rows = [
            dict(KID='KNEW', 顧客コード='C001', 契約区分='P', 部署名='営業部', 個人コード='1406衝突', 個人名='衝突',
                 レンタル開始日='2024-04-01'),
            dict(KID='KOK', 顧客コード='C001', 契約区分='P', 部署名='営業部', 個人コード='9999別', 個人名='別',
                 レンタル開始日='2024-04-01'),
        ]
        blob = _xlsx(rows)
        raw = _b64(blob)
        plan = legacy.preview(self.path, self.data, dict(file=raw, filename='dummy.xlsx'))
        self.assertEqual(plan['counts']['errors'], 1)
        self.assertEqual(plan['counts']['import_new'], 1)
        # Force apply with mismatched expected to ensure no partial write via direct build+connection is covered by apply expected check.
        # Import only the good row by mapping; collision stays as error and is not in actions.
        result = legacy.apply(
            self.path, self.data, self.owner,
            dict(
                file=raw, filename='dummy.xlsx', confirm=True, file_hash=plan['file_hash'],
                customer_map=plan['customer_map'], existing_kid_policy='skip',
                expected=dict(import_new=1, import_update=0, errors=1),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], 1)
        codes = {w['employee_code'] for w in r.get(self.path, self.data, dict(entity='wearers'))['rows']}
        self.assertIn('9999', codes)
        self.assertEqual(sum(1 for c in codes if c == '1406'), 1)

    def test_csv_and_schema_personal_code(self):
        blob = _csv([dict(KID='KC', 顧客コード='C001', 契約区分='P', 部署名='営業部', 個人コード='1500検証', 個人名='検証',
                          レンタル開始日='2024-05-01', 特記事項='')])
        raw = _b64(blob)
        plan = legacy.preview(self.path, self.data, dict(file=raw, filename='dummy.csv'))
        legacy.apply(
            self.path, self.data, self.owner,
            dict(file=raw, filename='dummy.csv', confirm=True, file_hash=plan['file_hash'], customer_map=plan['customer_map'],
                 existing_kid_policy='skip', expected=dict(import_new=1, import_update=0, errors=0)),
            backup_dir=self.backup,
        )
        with r.connection(self.path) as c:
            self.assertEqual(c.execute("SELECT value FROM rental_meta WHERE key='schema_version'").fetchone()[0], '4')
            leg = dict(c.execute('SELECT personal_code,kid FROM wearer_legacy').fetchone())
            self.assertEqual(leg['kid'], 'KC')
            self.assertEqual(leg['personal_code'], '1500検証')

    def test_duplicate_kid_marks_all_rows_and_writes_none(self):
        rows = [
            dict(KID='KDUP', 顧客コード='C001', 契約区分='P', 部署名='営業部', 個人コード='2101甲', 個人名='甲野',
                 レンタル開始日='2024-04-01'),
            dict(KID='KDUP', 顧客コード='C001', 契約区分='P', 部署名='営業部', 個人コード='2102乙', 個人名='乙野',
                 レンタル開始日='2024-04-01'),
            dict(KID='KOK1', 顧客コード='C001', 契約区分='P', 部署名='営業部', 個人コード='2103丙', 個人名='丙野',
                 レンタル開始日='2024-04-01'),
        ]
        blob = _xlsx(rows)
        raw = _b64(blob)
        plan = legacy.preview(self.path, self.data, dict(file=raw, filename='dummy.xlsx'))
        self.assertEqual(plan['counts']['errors'], 2)
        self.assertEqual(plan['counts']['import_new'], 1)
        reasons = {e['reason'] for e in plan['errors']}
        self.assertEqual(reasons, {'ファイル内でKIDが重複しています'})
        self.assertEqual({e['row'] for e in plan['errors']}, {2, 3})
        text = json.dumps(plan, ensure_ascii=False)
        self.assertNotIn('甲野', text)
        self.assertNotIn('2101', text)
        result = legacy.apply(
            self.path, self.data, self.owner,
            dict(
                file=raw, filename='dummy.xlsx', confirm=True, file_hash=plan['file_hash'],
                customer_map=plan['customer_map'], existing_kid_policy='skip',
                expected=dict(import_new=1, import_update=0, errors=2),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], 1)
        codes = {w['employee_code'] for w in r.get(self.path, self.data, dict(entity='wearers'))['rows']}
        self.assertEqual(codes, {'2103'})
        with r.connection(self.path) as c:
            self.assertIsNone(c.execute("SELECT 1 FROM wearer_legacy WHERE kid='KDUP'").fetchone())

    def test_duplicate_employee_in_file_marks_all_rows_and_writes_none(self):
        rows = [
            dict(KID='KE1', 顧客コード='C001', 契約区分='P', 部署名='営業部', 個人コード='3100丁', 個人名='丁野',
                 レンタル開始日='2024-04-01'),
            dict(KID='KE2', 顧客コード='C001', 契約区分='P', 部署名='営業部', 個人コード='3100戊', 個人名='戊野',
                 レンタル開始日='2024-04-01'),
            dict(KID='KE3', 顧客コード='C001', 契約区分='P', 部署名='営業部', 個人コード='3101己', 個人名='己野',
                 レンタル開始日='2024-04-01'),
        ]
        blob = _xlsx(rows)
        raw = _b64(blob)
        plan = legacy.preview(self.path, self.data, dict(file=raw, filename='dummy.xlsx'))
        self.assertEqual(plan['counts']['errors'], 2)
        self.assertEqual(plan['counts']['import_new'], 1)
        self.assertEqual({e['reason'] for e in plan['errors']}, {'同じ会社内で管理番号が重複しています'})
        self.assertEqual({e['row'] for e in plan['errors']}, {2, 3})
        text = json.dumps(plan, ensure_ascii=False)
        self.assertNotIn('丁野', text)
        self.assertNotIn('3100', text)
        result = legacy.apply(
            self.path, self.data, self.owner,
            dict(
                file=raw, filename='dummy.xlsx', confirm=True, file_hash=plan['file_hash'],
                customer_map=plan['customer_map'], existing_kid_policy='skip',
                expected=dict(import_new=1, import_update=0, errors=2),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], 1)
        wearers = r.get(self.path, self.data, dict(entity='wearers'))['rows']
        self.assertEqual({w['employee_code'] for w in wearers}, {'3101'})
        self.assertEqual(sum(1 for w in wearers if w['employee_code'] == '3100'), 0)

    def test_personal_code_without_leading_digits_is_error(self):
        rows = [
            dict(KID='KN1', 顧客コード='C001', 契約区分='P', 部署名='営業部', 個人コード='氏名のみ', 個人名='仮名',
                 レンタル開始日='2024-04-01'),
            dict(KID='KN2', 顧客コード='C001', 契約区分='P', 部署名='営業部', 個人コード='4200実', 個人名='実名',
                 レンタル開始日='2024-04-01'),
        ]
        blob = _xlsx(rows)
        raw = _b64(blob)
        plan = legacy.preview(self.path, self.data, dict(file=raw, filename='dummy.xlsx'))
        self.assertEqual(plan['counts']['errors'], 1)
        self.assertEqual(plan['counts']['import_new'], 1)
        self.assertEqual(plan['errors'][0]['reason'], '個人コードから管理番号を取れません')
        text = json.dumps(plan, ensure_ascii=False)
        self.assertNotIn('仮名', text)
        self.assertNotIn('氏名のみ', text)
        result = legacy.apply(
            self.path, self.data, self.owner,
            dict(
                file=raw, filename='dummy.xlsx', confirm=True, file_hash=plan['file_hash'],
                customer_map=plan['customer_map'], existing_kid_policy='skip',
                expected=dict(import_new=1, import_update=0, errors=1),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], 1)
        self.assertEqual({w['employee_code'] for w in r.get(self.path, self.data, dict(entity='wearers'))['rows']}, {'4200'})


class LegacyImportHTTPTest(unittest.TestCase):
    def setUp(self):
        import test_web_request_settings as fixtures
        import server
        import rental_management
        import threading
        from http.server import ThreadingHTTPServer
        from urllib.request import Request, urlopen
        from urllib.error import HTTPError
        self.fixtures = fixtures
        self.server = server
        self.Request = Request
        self.urlopen = urlopen
        self.HTTPError = HTTPError
        self.fixture = fixtures.SettingsTest()
        self.fixture.setUp()
        self.root = Path(self.fixture.tmp.name)
        self.desk = self.root / 'desk.sqlite3'
        target = sqlite3.connect(self.desk)
        self.fixture.c.backup(target)
        target.close()
        self.rental = self.root / 'rental.sqlite3'
        rental_management.initialize(self.rental)

        class Handler(server.Handler):
            def session_user(self, c, apply_view_as=True):
                role = self.headers.get('X-Test-Role')
                manage = int(self.headers.get('X-Test-Manage') or '0')
                user = dict(id=1, name='検証者', role=role, manage=manage, must_change=0) if role else None
                self.real_user = user
                self.view_as = self.headers.get('X-Test-View-As') or None
                if apply_view_as and self.view_as and user:
                    from auth import mask_for_view_as
                    return mask_for_view_as(user, self.view_as)
                return user

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.host = '127.0.0.1:' + str(self.http.server_address[1])
        self.url = 'http://' + self.host
        self.patches = [
            patch.object(server, 'DB', self.desk),
            patch.object(server, 'STOCK_DB', self.fixture.path),
            patch.object(server, 'RENTAL_DB', self.rental),
            patch.object(server, 'ALLOWED_HOSTS', {self.host}),
            patch.object(server, 'ALLOWED_ORIGINS', {self.url}),
            patch.object(server, 'ROOT', self.root),
        ]
        for p in self.patches:
            p.start()
        (self.root / 'data' / 'backups').mkdir(parents=True, exist_ok=True)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        for p in reversed(self.patches):
            p.stop()
        self.fixture.tearDown()

    def request(self, path, role=None, body=None, manage=0, view_as=None):
        headers = {'X-Desk-Request': '1', 'Origin': self.url}
        if role:
            headers['X-Test-Role'] = role
        headers['X-Test-Manage'] = str(manage)
        if view_as:
            headers['X-Test-View-As'] = view_as
        if body is not None:
            headers['Content-Type'] = 'application/json'
        req = self.Request(self.url + path, data=json.dumps(body).encode() if body is not None else None, headers=headers)
        try:
            with self.urlopen(req, timeout=10) as response:
                return response.status, json.loads(response.read().decode())
        except self.HTTPError as e:
            try:
                payload = json.loads(e.read().decode())
            except Exception:
                payload = {}
            return e.code, payload

    def test_catalog_can_import_and_forbidden_roles(self):
        code, body = self.request('/api/rental/catalog', 'owner')
        self.assertEqual(code, 200)
        self.assertTrue(body.get('canImport'))
        code, body = self.request('/api/rental/catalog', 'sales')
        self.assertEqual(code, 200)
        self.assertFalse(body.get('canImport'))
        code, body = self.request('/api/rental/catalog', 'owner', view_as='sales')
        self.assertEqual(code, 200)
        self.assertFalse(body.get('canImport'))
        blob = _xlsx([dict(KID='K1', 顧客コード='C001', 契約区分='P', 部署名='x', 個人コード='1A', 個人名='A', レンタル開始日='2024-01-01')])
        code, _ = self.request('/api/rental/legacy_import_preview', 'sales', dict(file=_b64(blob), filename='d.xlsx'))
        self.assertEqual(code, 403)
        code, _ = self.request('/api/rental/legacy_import_preview', 'warehouse', dict(file=_b64(blob), filename='d.xlsx'))
        self.assertEqual(code, 403)

    def test_asset_version_marker(self):
        html = (Path(__file__).resolve().parents[1] / 'rental_management/index.html').read_text(encoding='utf-8')
        self.assertIn('20261206_legacyimp', html)
        self.assertIn('legacy-import', html)


if __name__ == '__main__':
    unittest.main()
