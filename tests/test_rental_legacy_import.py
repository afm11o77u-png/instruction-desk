"""旧契約マスタ＋顧客マスタからの着用者取り込み（ダミーデータのみ）。"""
import base64
import csv
import hashlib
import io
import json
import sqlite3
import sys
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
CUST_HEADERS = ['顧客コード', '顧客名', '請求先コード', '削除フラグ']


def _xlsx(rows, sheet='dbo_M_契約マスタ', headers=HEADERS):
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    ws.append(headers)
    for row in rows:
        ws.append([row.get(h, '') for h in headers])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _csv(rows, headers=HEADERS):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=headers, extrasaction='ignore')
    writer.writeheader()
    for row in rows:
        writer.writerow({h: row.get(h, '') for h in headers})
    return buf.getvalue().encode('utf-8-sig')


def _b64(blob):
    return base64.b64encode(blob).decode()


def _cust(rows):
    return _xlsx(rows, sheet='dbo_M_顧客マスタ', headers=CUST_HEADERS)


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
        self.org = dict(
            version=1,
            nodes=[
                dict(id='co1', kind='company', name='会社A', customer_id=1, parent_id=None),
                dict(id='site-sap', kind='site', name='札幌店', customer_id=1, parent_id='co1', office_code='S001'),
                dict(id='site-hak', kind='site', name='函館店', customer_id=1, parent_id='co1', office_code=''),
                dict(id='co2', kind='company', name='会社B', customer_id=2, parent_id=None),
                dict(id='site-sap-b', kind='site', name='札幌店', customer_id=2, parent_id='co2', office_code=''),
            ],
            staff_scopes=[], customer_scopes=[], request_pages=[],
        )
        self.data = dict(
            customers=[
                dict(id=1, name='会社A', customerCode='COMP-A'),
                dict(id=2, name='会社B', customerCode='COMP-B'),
            ],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='')],
            sites=[n for n in self.org['nodes'] if n['kind'] == 'site'],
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
                dict(
                    ref='scope:site-sap:1:dep1:k3', customer_id=1, node_id='site-sap', department='営業部',
                    contract=dict(id='k3', name='札幌レンタル', kind='個人レンタル', active=True, service_type='レンタル', uniforms=[]),
                ),
            ],
        )
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            for ref, name, st in (
                ('1:dep1:k1', '営業部 / レンタル契約', 'レンタル'),
                ('1:dep1:k2', '営業部 / リース契約', 'リース'),
                ('scope:site-sap:1:dep1:k3', '札幌店 / 営業部 / 札幌レンタル', 'レンタル'),
            ):
                c.execute(
                    "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                    "VALUES(1,?,?, '2026-01-01','','',1,?,1,?,?,?,?)",
                    (name, '個人レンタル' if st == 'レンタル' else 'リース', ref, now, now, 'common:' + ref, st),
                )
            c.commit()

    def tearDown(self):
        self.temp.cleanup()

    def sample_contract_rows(self):
        return [
            dict(KID='K1', 顧客コード='OLD1', 契約区分='P', 部署名='営業部', 個人コード='1406山田', 個人名='山田',
                 レンタル開始日='2024-04-01', 特記事項='12345', 削除フラグ=''),
            dict(KID='K2', 顧客コード='OLD1', 契約区分='R', 部署名='営業部', 個人コード='1407佐藤', 個人名='佐藤',
                 レンタル開始日='2024-04-01', 特記事項='バーコード：白 ネーム：青 その他', 削除フラグ=''),
            dict(KID='K3', 顧客コード='OLD1', 契約区分='Z', 部署名='営業部', 個人コード='1408鈴木', 個人名='鈴木',
                 レンタル開始日='2024-04-01', 特記事項='', 削除フラグ=''),
            dict(KID='K4', 顧客コード='OLD1', 契約区分='P', 部署名='営業部', 個人コード='1409削除', 個人名='削除行',
                 レンタル開始日='2024-04-01', 削除フラグ='1'),
        ]

    def sample_customer_rows(self):
        return [
            # 両社に「札幌店」があるため、請求先で会社Aに絞る（店の「店」落ちも確認）
            dict(顧客コード='OLD1', 顧客名='札幌', 請求先コード='COMP-A', 削除フラグ=''),
            dict(顧客コード='OLD2', 顧客名='函館店', 請求先コード='', 削除フラグ=''),
            dict(顧客コード='GONE', 顧客名='閉店', 請求先コード='', 削除フラグ='1'),
        ]

    def contract_id(self, source_ref):
        with r.connection(self.path) as c:
            return c.execute('SELECT id FROM contracts WHERE source_ref=?', (source_ref,)).fetchone()[0]

    def sales_department_contract_ids(self):
        # 札幌店の営業部は、拠点レンタルと会社共通リース。会社共通レンタルは拠点契約に負ける。
        return sorted([
            self.contract_id('scope:site-sap:1:dep1:k3'),
            self.contract_id('1:dep1:k2'),
        ])

    def add_common_contract(self, ref, department, name, service_type, *, node_id=None, active=True):
        self.data['common_contracts'].append(dict(
            ref=ref, customer_id=1, node_id=node_id, department=department,
            contract=dict(id=ref, name=name, kind='個人レンタル', active=active, service_type=service_type, uniforms=[]),
        ))
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,?,?, '2026-01-01','','',?,?,1,?,?,?,?)",
                (name, '個人レンタル', 1 if active else 0, ref, now, now, 'common:' + ref, service_type),
            )
            cid = c.execute('SELECT id FROM contracts WHERE source_ref=?', (ref,)).fetchone()[0]
            c.commit()
        return cid

    def apply_preview(self, plan, body, **extra):
        payload = dict(
            body, confirm=True, file_hash=plan['file_hash'], customer_file_hash=plan['customer_file_hash'],
            site_map=plan['site_map'], existing_kid_policy=extra.pop('existing_kid_policy', 'skip'),
            expected=dict(
                import_new=plan['counts']['import_new'],
                import_update=plan['counts']['import_update'],
                errors=plan['counts']['errors'],
            ),
            **extra,
        )
        return legacy.apply(
            self.path, self.data, self.owner, payload, backup_dir=self.backup, org=self.org,
        )

    def preview(self, contract_rows=None, customer_rows=None, **extra):
        cblob = _xlsx(contract_rows if contract_rows is not None else self.sample_contract_rows())
        mblob = _cust(customer_rows if customer_rows is not None else self.sample_customer_rows())
        body = dict(
            file=_b64(cblob), filename='contract.xlsx',
            customer_file=_b64(mblob), customer_filename='customer.xlsx',
            **extra,
        )
        return legacy.preview(self.path, self.data, body, org=self.org), cblob, mblob, body

    def test_can_import_roles(self):
        self.assertTrue(legacy.can_import(self.owner))
        self.assertFalse(legacy.can_import(self.admin))
        self.assertFalse(legacy.can_import(self.sales))
        self.assertFalse(legacy.can_import(self.warehouse))
        self.assertFalse(legacy.can_import(self.owner, view_as='sales'))

    def test_request_limit_fits_two_8mb_files(self):
        # 各ファイル8MBを Base64（4/3）で載せるため、旧12MB制限では足りない。
        self.assertEqual(legacy.MAX_BYTES, 8_000_000)
        needed = int(2 * legacy.MAX_BYTES * 4 / 3) + 200_000
        self.assertGreater(needed, 12_000_000)
        self.assertGreaterEqual(legacy.MAX_REQUEST_BYTES, 24_000_000)
        self.assertGreaterEqual(legacy.MAX_REQUEST_BYTES, needed)
        three = int(3 * legacy.MAX_BYTES * 4 / 3) + 500_000
        self.assertGreaterEqual(legacy.MAX_REQUEST_BYTES, three)
        server = (Path(__file__).resolve().parents[1] / 'server.py').read_text(encoding='utf-8')
        self.assertIn('MAX_REQUEST_BYTES', server)
        self.assertIn("<=200000", server)  # /api/rental/save は据え置き

    def test_requires_customer_master(self):
        cblob = _xlsx(self.sample_contract_rows())
        with self.assertRaises(ValueError) as ctx:
            legacy.preview(self.path, self.data, dict(file=_b64(cblob), filename='c.xlsx'), org=self.org)
        self.assertIn('顧客マスタ', str(ctx.exception))

    def test_preview_does_not_write_and_matches_store_name(self):
        before = self.path.read_bytes()
        plan, cblob, mblob, _ = self.preview()
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(plan['counts']['deleted'], 1)
        self.assertEqual(plan['counts']['import_new'], 3)
        self.assertEqual(plan['file_hash'], hashlib.sha256(cblob).hexdigest())
        self.assertEqual(plan['customer_file_hash'], hashlib.sha256(mblob).hexdigest())
        dest = plan['site_map']['OLD1']
        self.assertEqual(dest['customer_id'], 1)
        self.assertEqual(dest['site_id'], 'site-sap')
        text = json.dumps(plan, ensure_ascii=False)
        self.assertNotIn('山田', text)
        codes = {x['employee_code'] for x in plan.get('employee_codes') or []}
        self.assertEqual(codes, {'1406', '1407', '1408'})
        self.assertEqual(plan['counts'].get('employee_code_empty'), 0)

    def test_hash_mismatch_and_confirm(self):
        plan, _c, _m, body = self.preview()
        with self.assertRaises(ValueError):
            legacy.apply(self.path, self.data, self.owner, dict(body, file_hash=plan['file_hash'], customer_file_hash=plan['customer_file_hash'], site_map=plan['site_map'], expected=plan['counts']), backup_dir=self.backup, org=self.org)
        other = _xlsx(self.sample_contract_rows()[:1])
        with self.assertRaises(ValueError):
            legacy.apply(
                self.path, self.data, self.owner,
                dict(
                    file=_b64(other), filename='contract.xlsx',
                    customer_file=body['customer_file'], customer_filename='customer.xlsx',
                    confirm=True, file_hash=plan['file_hash'], customer_file_hash=plan['customer_file_hash'],
                    site_map=plan['site_map'], existing_kid_policy='skip',
                    expected=dict(import_new=plan['counts']['import_new'], import_update=0, errors=0),
                ),
                backup_dir=self.backup, org=self.org,
            )
        self.assertEqual(r.get(self.path, self.data, dict(entity='wearers'))['total'], 0)

    def test_import_sets_site_and_department_contracts(self):
        plan, _c, _m, body = self.preview()
        result = self.apply_preview(plan, body)
        self.assertEqual(result['saved'], 3)
        wearers = r.get(self.path, self.data, dict(entity='wearers'))['rows']
        by_code = {w['employee_code']: w for w in wearers}
        expected = self.sales_department_contract_ids()
        self.assertEqual(by_code['1406']['site_id'], 'site-sap')
        self.assertEqual(by_code['1406']['staff_code'], '12345')
        self.assertEqual(by_code['1407']['barcode_color'], '白')
        self.assertEqual(by_code['1406']['contract_ids'], expected)
        self.assertEqual(by_code['1406']['contract_id'], expected[0])
        self.assertEqual(by_code['1407']['contract_ids'], expected)
        self.assertEqual(by_code['1408']['contract_ids'], expected)
        js = (Path(__file__).resolve().parents[1] / 'rental_management' / 'app.js').read_text(encoding='utf-8')
        self.assertNotIn('契約未結', js)

    def test_update_replaces_existing_contracts_with_department_match(self):
        plan, _c, _m, body = self.preview()
        self.apply_preview(plan, body)
        wearers = r.get(self.path, self.data, dict(entity='wearers'))['rows']
        target = next(w for w in wearers if w['employee_code'] == '1406')
        other_dept = self.add_common_contract('1:dep-other:k9', '総務部', '総務レンタル', 'レンタル')
        with r.connection(self.path) as c:
            c.execute('DELETE FROM wearer_contracts WHERE wearer_id=?', (target['id'],))
            c.execute('INSERT INTO wearer_contracts VALUES(?,?)', (target['id'], other_dept))
            c.execute('UPDATE wearers SET contract_id=? WHERE id=?', (other_dept, target['id']))
            c.commit()
        rows = self.sample_contract_rows()
        rows[0] = dict(rows[0], 部署名='総務部')
        plan, _c, _m, body = self.preview(contract_rows=rows, existing_kid_policy='update')
        self.assertEqual(plan['counts']['import_update'], 1)
        self.assertEqual(plan['counts']['skip_existing_kid'], 2)
        self.assertEqual(plan['counts']['import_new'], 0)
        self.apply_preview(plan, body, existing_kid_policy='update')
        again = {w['employee_code']: w for w in r.get(self.path, self.data, dict(entity='wearers'))['rows']}
        expected_sales = self.sales_department_contract_ids()
        self.assertEqual(again['1406']['department'], '総務部')
        self.assertEqual(again['1406']['contract_ids'], [other_dept])
        self.assertEqual(again['1406']['contract_id'], other_dept)
        self.assertEqual(again['1407']['contract_ids'], expected_sales)
        self.assertEqual(again['1408']['contract_ids'], expected_sales)

    def test_reimport_lists_existing_wearers_whose_contracts_changed(self):
        plan, _c, _m, body = self.preview()
        first = self.apply_preview(plan, body)
        self.assertEqual(first.get('contract_changes') or [], [])
        other_dept = self.add_common_contract('1:dep-other:k9', '総務部', '総務レンタル', 'レンタル')
        rows = self.sample_contract_rows()
        rows[0] = dict(rows[0], 部署名='総務部')
        plan, _c, _m, body = self.preview(contract_rows=rows, existing_kid_policy='update')
        result = self.apply_preview(plan, body, existing_kid_policy='update')
        changes = result.get('contract_changes') or []
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]['name'], '山田')
        self.assertEqual(changes[0]['after_contracts'], ['総務レンタル'])
        self.assertTrue(changes[0]['before_contracts'])
        self.assertNotEqual(changes[0]['before_contracts'], changes[0]['after_contracts'])
        wearers = {w['employee_code']: w for w in r.get(self.path, self.data, dict(entity='wearers'))['rows']}
        self.assertEqual(wearers['1406']['department'], '総務部')
        self.assertEqual(wearers['1406']['contract_ids'], [other_dept])
        self.assertEqual(wearers['1407']['department'], '営業部')

    def test_new_import_assigns_single_department_contract(self):
        only = self.add_common_contract('1:dep-one:k-one', '製造部', '製造レンタル', 'レンタル')
        rows = [dict(KID='KONE', 顧客コード='OLD1', 契約区分='P', 部署名='製造部',
                     個人コード='1701製造', 個人名='製造', レンタル開始日='2024-04-01')]
        plan, _c, _m, body = self.preview(contract_rows=rows)
        self.apply_preview(plan, body)
        wearer = next(w for w in r.get(self.path, self.data, dict(entity='wearers'))['rows'] if w['employee_code'] == '1701')
        self.assertEqual(wearer['contract_ids'], [only])
        self.assertEqual(wearer['contract_id'], only)
        with r.connection(self.path) as c:
            linked = [row[0] for row in c.execute(
                'SELECT contract_id FROM wearer_contracts WHERE wearer_id=? ORDER BY contract_id',
                (wearer['id'],),
            )]
            primary = c.execute('SELECT contract_id FROM wearers WHERE id=?', (wearer['id'],)).fetchone()[0]
        self.assertEqual(linked, [only])
        self.assertEqual(primary, only)

    def test_new_import_assigns_two_department_contracts_and_skips_other_department(self):
        first = self.add_common_contract('1:dep-two:k-a', '品質部', '品質レンタル', 'レンタル')
        second = self.add_common_contract('1:dep-two:k-b', '品質部', '品質リース', 'リース')
        other = self.add_common_contract('1:dep-two:k-c', '総務部', '総務レンタル', 'レンタル')
        rows = [
            dict(KID='KTWO', 顧客コード='OLD1', 契約区分='P', 部署名='品質部',
                 個人コード='1702品質', 個人名='品質', レンタル開始日='2024-04-01'),
            dict(KID='KOTH', 顧客コード='OLD1', 契約区分='P', 部署名='総務部',
                 個人コード='1703総務', 個人名='総務', レンタル開始日='2024-04-01'),
        ]
        plan, _c, _m, body = self.preview(contract_rows=rows)
        self.apply_preview(plan, body)
        by_code = {w['employee_code']: w for w in r.get(self.path, self.data, dict(entity='wearers'))['rows']}
        expected = sorted([first, second])
        self.assertEqual(by_code['1702']['contract_ids'], expected)
        self.assertEqual(by_code['1702']['contract_id'], expected[0])
        self.assertNotIn(other, by_code['1702']['contract_ids'])
        self.assertEqual(by_code['1703']['contract_ids'], [other])
        self.assertEqual(by_code['1703']['contract_id'], other)

    def test_reimport_replaces_wrong_other_department_contracts(self):
        plan, _c, _m, body = self.preview()
        self.apply_preview(plan, body)
        wearers = {w['employee_code']: w for w in r.get(self.path, self.data, dict(entity='wearers'))['rows']}
        other = self.add_common_contract('1:dep-wrong:k-w', '総務部', '総務レンタル', 'レンタル')
        sales = self.sales_department_contract_ids()
        with r.connection(self.path) as c:
            for code in ('1406', '1407'):
                wearer_id = wearers[code]['id']
                c.execute('DELETE FROM wearer_contracts WHERE wearer_id=?', (wearer_id,))
                c.execute('INSERT INTO wearer_contracts VALUES(?,?)', (wearer_id, other))
                c.execute('UPDATE wearers SET contract_id=? WHERE id=?', (other, wearer_id))
            c.commit()
        rows = self.sample_contract_rows()
        rows[0] = dict(rows[0], 特記事項='再取込')
        rows[1] = dict(rows[1], 部署名='存在しない部署', 特記事項='バーコード：白 ネーム：青 その他')
        plan, _c, _m, body = self.preview(contract_rows=rows, existing_kid_policy='update')
        self.assertEqual(plan['counts']['import_update'], 2)
        self.apply_preview(plan, body, existing_kid_policy='update')
        again = {w['employee_code']: w for w in r.get(self.path, self.data, dict(entity='wearers'))['rows']}
        self.assertEqual(again['1406']['contract_ids'], sales)
        self.assertEqual(again['1406']['contract_id'], sales[0])
        self.assertNotIn(other, again['1406']['contract_ids'])
        self.assertEqual(again['1407']['department'], '存在しない部署')
        self.assertEqual(again['1407']['contract_ids'], [])
        self.assertIsNone(again['1407']['contract_id'])
        self.assertEqual(again['1408']['contract_ids'], sales)

    def test_reimport_keeps_active_cl_loan_and_drops_returned_cl_and_other_rental(self):
        plan, _c, _m, body = self.preview()
        self.apply_preview(plan, body)
        wearer = next(
            w for w in r.get(self.path, self.data, dict(entity='wearers'))['rows']
            if w['employee_code'] == '1406'
        )
        other_rental = self.add_common_contract('1:dep-wrong:k-clkeep', '総務部', '総務レンタル', 'レンタル')
        active_cl = self.add_common_contract('1:dep-cl:k-active', 'クリーニング部', '使用中CL', 'CL')
        returned_cl = self.add_common_contract('1:dep-cl:k-returned', 'クリーニング部', '返却済CL', 'クリーニングのみ')
        sales = self.sales_department_contract_ids()
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute('DELETE FROM wearer_contracts WHERE wearer_id=?', (wearer['id'],))
            for contract_id in (other_rental, active_cl, returned_cl):
                c.execute('INSERT INTO wearer_contracts VALUES(?,?)', (wearer['id'], contract_id))
            c.execute('UPDATE wearers SET contract_id=? WHERE id=?', (other_rental, wearer['id']))
            c.execute(
                'INSERT INTO units(customer_id,asset_code,barcode,customer_product_id,product_id,size,created_at,updated_at) '
                'VALUES(1,?,?,?,?,?,?,?)',
                ('RU-CL-ACTIVE', 'BC-CL-ACTIVE', 10, 1, 'M', now, now),
            )
            active_unit = c.execute("SELECT id FROM units WHERE barcode='BC-CL-ACTIVE'").fetchone()[0]
            c.execute(
                'INSERT INTO units(customer_id,asset_code,barcode,customer_product_id,product_id,size,created_at,updated_at) '
                'VALUES(1,?,?,?,?,?,?,?)',
                ('RU-CL-RETURNED', 'BC-CL-RETURNED', 10, 1, 'M', now, now),
            )
            returned_unit = c.execute("SELECT id FROM units WHERE barcode='BC-CL-RETURNED'").fetchone()[0]
            c.execute(
                'INSERT INTO loans(customer_id,unit_id,wearer_id,contract_id,issued_date,returned_date,issued_snapshot,created_at,updated_at) '
                'VALUES(1,?,?,?,?,NULL,?,?,?)',
                (active_unit, wearer['id'], active_cl, '2024-04-01', '{}', now, now),
            )
            c.execute(
                'INSERT INTO loans(customer_id,unit_id,wearer_id,contract_id,issued_date,returned_date,issued_snapshot,created_at,updated_at) '
                'VALUES(1,?,?,?,?,?,?,?,?)',
                (returned_unit, wearer['id'], returned_cl, '2024-04-01', '2024-06-01', '{}', now, now),
            )
            c.commit()
        rows = self.sample_contract_rows()
        rows[0] = dict(rows[0], 特記事項='再取込CL')
        plan, _c, _m, body = self.preview(contract_rows=rows, existing_kid_policy='update')
        self.assertEqual(plan['counts']['import_update'], 1)
        self.apply_preview(plan, body, existing_kid_policy='update')
        again = next(
            w for w in r.get(self.path, self.data, dict(entity='wearers'))['rows']
            if w['employee_code'] == '1406'
        )
        expected = set(sales + [active_cl])
        self.assertEqual(set(again['contract_ids']), expected)
        self.assertEqual(again['contract_id'], sales[0])
        self.assertNotIn(other_rental, again['contract_ids'])
        self.assertNotIn(returned_cl, again['contract_ids'])
        with r.connection(self.path) as c:
            linked = {
                row[0] for row in c.execute(
                    'SELECT contract_id FROM wearer_contracts WHERE wearer_id=?',
                    (wearer['id'],),
                )
            }
            primary = c.execute('SELECT contract_id FROM wearers WHERE id=?', (wearer['id'],)).fetchone()[0]
        self.assertEqual(linked, expected)
        self.assertEqual(primary, sales[0])

    def test_ambiguous_store_without_billing_stays_unmapped(self):
        rows = [dict(顧客コード='DUP', 顧客名='札幌店', 請求先コード='', 削除フラグ='')]
        contract = [dict(KID='KX', 顧客コード='DUP', 契約区分='P', 部署名='営業部', 個人コード='5000甲', 個人名='甲',
                         レンタル開始日='2024-04-01')]
        plan, *_ = self.preview(contract_rows=contract, customer_rows=rows)
        self.assertIsNone(plan['site_map']['DUP']['customer_id'])
        self.assertEqual(plan['counts']['import_new'], 0)
        self.assertEqual(plan['counts']['skip_unmapped_customer'], 1)
        self.assertEqual(plan['old_customers'][0]['source'], 'ambiguous')

    def test_billing_narrows_ambiguous_store(self):
        rows = [dict(顧客コード='DUP', 顧客名='札幌店', 請求先コード='COMP-A', 削除フラグ='')]
        contract = [dict(KID='KY', 顧客コード='DUP', 契約区分='P', 部署名='営業部', 個人コード='5001乙', 個人名='乙',
                         レンタル開始日='2024-04-01')]
        plan, cblob, mblob, body = self.preview(contract_rows=contract, customer_rows=rows)
        self.assertEqual(plan['site_map']['DUP']['site_id'], 'site-sap')
        self.assertEqual(plan['site_map']['DUP']['customer_id'], 1)
        legacy.apply(
            self.path, self.data, self.owner,
            dict(body, confirm=True, file_hash=plan['file_hash'], customer_file_hash=plan['customer_file_hash'],
                 site_map=plan['site_map'], existing_kid_policy='skip',
                 expected=dict(import_new=1, import_update=0, errors=0)),
            backup_dir=self.backup, org=self.org,
        )
        self.assertEqual(r.get(self.path, self.data, dict(entity='wearers'))['rows'][0]['site_id'], 'site-sap')

    def test_partial_name_similarity_does_not_auto_match(self):
        rows = [dict(顧客コード='SIM', 顧客名='札幌中央', 請求先コード='', 削除フラグ='')]
        contract = [dict(KID='KS', 顧客コード='SIM', 契約区分='P', 部署名='営業部', 個人コード='5002丙', 個人名='丙',
                         レンタル開始日='2024-04-01')]
        plan, *_ = self.preview(contract_rows=contract, customer_rows=rows)
        self.assertIsNone(plan['site_map']['SIM']['site_id'])
        self.assertEqual(plan['old_customers'][0]['source'], 'none')

    def test_office_code_exact_match(self):
        rows = [dict(顧客コード='S001', 顧客名='別名でもよい', 請求先コード='', 削除フラグ='')]
        contract = [dict(KID='KO', 顧客コード='S001', 契約区分='P', 部署名='営業部', 個人コード='5003丁', 個人名='丁',
                         レンタル開始日='2024-04-01')]
        plan, *_ = self.preview(contract_rows=contract, customer_rows=rows)
        self.assertEqual(plan['site_map']['S001']['site_id'], 'site-sap')
        self.assertEqual(plan['old_customers'][0]['source'], 'auto_code')

    def test_fuzzy_site_matches_count_as_auto(self):
        self.org['nodes'].extend([
            dict(id='site-num', kind='site', name='番号店', customer_id=1, parent_id='co1', office_code='1234店'),
            dict(id='site-test', kind='site', name='テスト札幌', customer_id=1, parent_id='co1', office_code='ZZ9'),
        ])
        customers = [
            dict(顧客コード='1234', 顧客名='無関係な名前ZZZ', 請求先コード='', 削除フラグ=''),
            dict(顧客コード='NAME1', 顧客名='株式会社テスト札幌店', 請求先コード='', 削除フラグ=''),
            dict(顧客コード='SPACED', 顧客名='株式会社テスト 札幌店', 請求先コード='', 削除フラグ=''),
        ]
        contract = [
            dict(KID='KF1', 顧客コード='1234', 契約区分='P', 部署名='営業部', 個人コード='6001あ', 個人名='あ',
                 レンタル開始日='2024-04-01'),
            dict(KID='KF2', 顧客コード='NAME1', 契約区分='P', 部署名='営業部', 個人コード='6002い', 個人名='い',
                 レンタル開始日='2024-04-01'),
            dict(KID='KF3', 顧客コード='SPACED', 契約区分='P', 部署名='営業部', 個人コード='6003う', 個人名='う',
                 レンタル開始日='2024-04-01'),
        ]
        plan, *_ = self.preview(contract_rows=contract, customer_rows=customers)
        by_code = {row['old_code']: row for row in plan['old_customers']}
        self.assertEqual(by_code['1234']['source'], 'auto_code_fuzzy')
        self.assertEqual(by_code['1234']['site_id'], 'site-num')
        self.assertEqual(by_code['NAME1']['source'], 'auto_name_fuzzy')
        self.assertEqual(by_code['NAME1']['site_id'], 'site-test')
        self.assertEqual(by_code['NAME1']['resolved_department'], '営業部')
        self.assertEqual(by_code['SPACED']['resolved_department'], '札幌店')
        self.assertEqual(by_code['SPACED']['department_origin'], '顧客名')
        self.assertIsNone(by_code['SPACED']['site_id'])
        self.assertEqual(plan['counts']['assign_auto_codes'], 2)
        self.assertEqual(plan['counts']['assign_auto_wearers'], 2)
        self.assertEqual(plan['counts']['assign_none_codes'], 1)

    def test_last_space_honten_splits_like_main(self):
        store, department = legacy.split_customer_name('テスト商事 本店')
        self.assertEqual(store, 'テスト商事')
        self.assertEqual(department, '本店')
        self.org['nodes'].append(
            dict(id='site-shoji', kind='site', name='テスト商事', customer_id=1, parent_id='co1', office_code=''),
        )
        customers = [dict(顧客コード='HONTEN', 顧客名='テスト商事 本店', 請求先コード='', 削除フラグ='')]
        contract = [dict(
            KID='KH1', 顧客コード='HONTEN', 契約区分='P', 部署名='列の部署',
            個人コード='6101本', 個人名='本', レンタル開始日='2024-04-01',
        )]
        plan, *_ = self.preview(contract, customers)
        row = plan['old_customers'][0]
        self.assertEqual(row['site_id'], 'site-shoji')
        self.assertEqual(row['source'], 'auto_name')
        self.assertEqual(row['resolved_department'], '本店')
        self.assertEqual(row['department_origin'], '顧客名')

    def test_customer_master_deleted_not_used(self):
        rows = [
            dict(顧客コード='GONE', 顧客名='札幌', 請求先コード='', 削除フラグ='1'),
            dict(顧客コード='OLD2', 顧客名='函館店', 請求先コード='', 削除フラグ=''),
        ]
        contract = [dict(KID='KG', 顧客コード='GONE', 契約区分='P', 部署名='営業部', 個人コード='5004戊', 個人名='戊',
                         レンタル開始日='2024-04-01')]
        plan, *_ = self.preview(contract_rows=contract, customer_rows=rows)
        self.assertEqual(plan['counts']['customer_master_deleted'], 1)
        self.assertIsNone(plan['site_map']['GONE']['site_id'])
        self.assertEqual(plan['old_customers'][0]['source'], 'no_master')

    def test_same_customer_code_does_not_auto_pick_company(self):
        # 旧コードが今の会社コード COMP-A と同じでも、店名一致が無ければ振り分けない
        rows = [dict(顧客コード='COMP-A', 顧客名='存在しない店XYZ', 請求先コード='', 削除フラグ='')]
        contract = [dict(KID='KC', 顧客コード='COMP-A', 契約区分='P', 部署名='営業部', 個人コード='5005己', 個人名='己',
                         レンタル開始日='2024-04-01')]
        plan, *_ = self.preview(contract_rows=contract, customer_rows=rows)
        self.assertIsNone(plan['site_map']['COMP-A']['customer_id'])

    def test_notes_and_service_types(self):
        plan, *_ = self.preview()
        self.assertEqual(plan['notes_split'].get('staff_code'), 1)
        self.assertEqual(plan['notes_split'].get('barcode_color'), 1)
        self.assertEqual(plan['unknown_service_types'], [{'value': 'Z', 'count': 1}])

    def test_duplicate_kid_marks_all_rows(self):
        rows = [
            dict(KID='KDUP', 顧客コード='OLD1', 契約区分='P', 部署名='営業部', 個人コード='2101甲', 個人名='甲野',
                 レンタル開始日='2024-04-01'),
            dict(KID='KDUP', 顧客コード='OLD1', 契約区分='P', 部署名='営業部', 個人コード='2102乙', 個人名='乙野',
                 レンタル開始日='2024-04-01'),
            dict(KID='KOK1', 顧客コード='OLD1', 契約区分='P', 部署名='営業部', 個人コード='2103丙', 個人名='丙野',
                 レンタル開始日='2024-04-01'),
        ]
        plan, _c, _m, body = self.preview(contract_rows=rows)
        self.assertEqual(plan['counts']['errors'], 2)
        self.assertEqual(plan['counts']['import_new'], 1)
        by_row = {e['row']: e for e in plan['errors']}
        self.assertEqual(by_row[2]['name'], '甲野')
        self.assertEqual(by_row[2]['kid'], 'KDUP')
        self.assertEqual(by_row[2]['detail'], 'KID: KDUP')
        self.assertEqual(by_row[2]['employee_code'], '')
        self.assertEqual(by_row[2]['personal_code'], '2101甲')
        text = json.dumps(plan, ensure_ascii=False)
        self.assertNotIn('丙野', text)
        result = legacy.apply(
            self.path, self.data, self.owner,
            dict(body, confirm=True, file_hash=plan['file_hash'], customer_file_hash=plan['customer_file_hash'],
                 site_map=plan['site_map'], existing_kid_policy='skip',
                 expected=dict(import_new=1, import_update=0, errors=2)),
            backup_dir=self.backup, org=self.org,
        )
        self.assertEqual(result['saved'], 1)
        self.assertEqual({w['employee_code'] for w in r.get(self.path, self.data, dict(entity='wearers'))['rows']}, {'2103'})

    def test_duplicate_employee_in_file_marks_all(self):
        rows = [
            dict(KID='KE1', 顧客コード='OLD1', 契約区分='P', 部署名='営業部', 個人コード='3100丁', 個人名='丁野',
                 レンタル開始日='2024-04-01'),
            dict(KID='KE2', 顧客コード='OLD1', 契約区分='P', 部署名='営業部', 個人コード='3100戊', 個人名='戊野',
                 レンタル開始日='2024-04-01'),
            dict(KID='KE3', 顧客コード='OLD1', 契約区分='P', 部署名='営業部', 個人コード='3101己', 個人名='己野',
                 レンタル開始日='2024-04-01'),
        ]
        plan, _c, _m, body = self.preview(contract_rows=rows)
        self.assertEqual(plan['counts']['errors'], 2)
        by_row = {e['row']: e for e in plan['errors']}
        self.assertEqual(by_row[2]['name'], '丁野')
        self.assertEqual(by_row[2]['employee_code'], '3100')
        self.assertIn('3100丁', by_row[2]['detail'])
        text = json.dumps(plan, ensure_ascii=False)
        self.assertNotIn('己野', text)
        legacy.apply(
            self.path, self.data, self.owner,
            dict(body, confirm=True, file_hash=plan['file_hash'], customer_file_hash=plan['customer_file_hash'],
                 site_map=plan['site_map'], existing_kid_policy='skip',
                 expected=dict(import_new=1, import_update=0, errors=2)),
            backup_dir=self.backup, org=self.org,
        )
        self.assertEqual({w['employee_code'] for w in r.get(self.path, self.data, dict(entity='wearers'))['rows']}, {'3101'})

    def test_personal_code_without_code_imports_empty(self):
        rows = [
            dict(KID='KN1', 顧客コード='OLD1', 契約区分='P', 部署名='営業部', 個人コード='氏名のみ', 個人名='仮名',
                 レンタル開始日='2024-04-01'),
            dict(KID='KN2', 顧客コード='OLD1', 契約区分='P', 部署名='営業部', 個人コード='4200実', 個人名='実名',
                 レンタル開始日='2024-04-01'),
        ]
        plan, _c, _m, body = self.preview(contract_rows=rows)
        self.assertEqual(plan['counts']['errors'], 0)
        self.assertEqual(plan['counts']['employee_code_empty'], 1)
        self.assertEqual(plan['counts']['import_new'], 2)
        text = json.dumps(plan, ensure_ascii=False)
        self.assertNotIn('仮名', text)
        self.assertNotIn('氏名のみ', text)
        legacy.apply(
            self.path, self.data, self.owner,
            dict(body, confirm=True, file_hash=plan['file_hash'], customer_file_hash=plan['customer_file_hash'],
                 site_map=plan['site_map'], existing_kid_policy='skip',
                 expected=dict(import_new=2, import_update=0, errors=0)),
            backup_dir=self.backup, org=self.org,
        )
        codes = {w['employee_code'] for w in r.get(self.path, self.data, dict(entity='wearers'))['rows']}
        self.assertEqual(codes, {'', '4200'})

    def test_employee_from_personal_patterns(self):
        self.assertEqual(legacy.employee_from_personal('A123山田太郎', '山田太郎'), 'A123')
        self.assertEqual(legacy.employee_from_personal('1500 山田太郎', '山田太郎'), '1500')
        self.assertEqual(legacy.employee_from_personal('山田太郎', '山田太郎'), '')
        self.assertEqual(legacy.employee_from_personal('\ufeff山田太郎', '山田太郎'), '')
        self.assertEqual(legacy.employee_from_personal('Ａ１２３\u3000山田太郎', '山田太郎'), 'A123')
        self.assertEqual(legacy.employee_from_personal('1500\u3000山田太郎', '山田太郎'), '1500')
        with self.assertRaises(ValueError):
            legacy.employee_from_personal('X' * 81 + '名前', '名前')

    def test_same_name_personal_code_imports_empty(self):
        rows = [
            dict(KID='KS1', 顧客コード='OLD1', 契約区分='P', 部署名='営業部', 個人コード='山田太郎', 個人名='山田太郎',
                 レンタル開始日='2024-04-01'),
            dict(KID='KS2', 顧客コード='OLD1', 契約区分='P', 部署名='営業部', 個人コード='佐藤花子', 個人名='佐藤花子',
                 レンタル開始日='2024-04-01'),
            dict(KID='KS3', 顧客コード='OLD1', 契約区分='P', 部署名='営業部', 個人コード='A123山田太郎', 個人名='山田太郎',
                 レンタル開始日='2024-04-01'),
        ]
        plan, _c, _m, body = self.preview(contract_rows=rows)
        self.assertEqual(plan['counts']['errors'], 0)
        self.assertEqual(plan['counts']['employee_code_empty'], 2)
        self.assertEqual(plan['counts']['import_new'], 3)
        by_row = {x['row']: x['employee_code'] for x in plan['employee_codes']}
        self.assertEqual(by_row[2], '')
        self.assertEqual(by_row[3], '')
        self.assertEqual(by_row[4], 'A123')
        legacy.apply(
            self.path, self.data, self.owner,
            dict(body, confirm=True, file_hash=plan['file_hash'], customer_file_hash=plan['customer_file_hash'],
                 site_map=plan['site_map'], existing_kid_policy='skip',
                 expected=dict(import_new=3, import_update=0, errors=0)),
            backup_dir=self.backup, org=self.org,
        )
        wearers = r.get(self.path, self.data, dict(entity='wearers'))['rows']
        self.assertEqual(sum(1 for w in wearers if w['employee_code'] == ''), 2)
        self.assertEqual({w['employee_code'] for w in wearers}, {'', 'A123'})

    def test_empty_employee_codes_can_coexist_and_nonempty_dup_errors(self):
        a = r.save(self.path, self.data, self.owner, dict(
            entity='wearer', customer_id=1, employee_code='', name='空欄1', status='在籍',
        ))
        b = r.save(self.path, self.data, self.owner, dict(
            entity='wearer', customer_id=1, employee_code='', name='空欄2', status='在籍',
        ))
        self.assertNotEqual(a['id'], b['id'])
        r.save(self.path, self.data, self.owner, dict(
            entity='wearer', customer_id=1, employee_code='DUP1', name='有番1', status='在籍',
        ))
        with self.assertRaises(ValueError):
            r.save(self.path, self.data, self.owner, dict(
                entity='wearer', customer_id=1, employee_code='DUP1', name='有番2', status='在籍',
            ))

    def test_schema6_migrates_optional_employee_unique(self):
        legacy_path = Path(self.temp.name) / 'legacy-schema5.sqlite3'
        with r.connection(legacy_path) as c:
            c.executescript("""
                CREATE TABLE rental_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                INSERT INTO rental_meta VALUES('schema_version','5');
                CREATE TABLE contracts(id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL,name TEXT NOT NULL,kind TEXT NOT NULL,start_date TEXT NOT NULL,end_date TEXT NOT NULL DEFAULT '',notes TEXT NOT NULL DEFAULT '',active INTEGER NOT NULL DEFAULT 1,source_ref TEXT UNIQUE,version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,external_key TEXT UNIQUE,service_type TEXT NOT NULL DEFAULT 'レンタル',default_ownership TEXT NOT NULL DEFAULT '自社所有',barcode_color TEXT NOT NULL DEFAULT '',name_color TEXT NOT NULL DEFAULT '');
                CREATE TABLE wearers(
                    id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL,employee_code TEXT NOT NULL DEFAULT '',
                    name TEXT NOT NULL,kana TEXT NOT NULL DEFAULT '',site_id TEXT,department TEXT NOT NULL DEFAULT '',
                    contract_id INTEGER,status TEXT NOT NULL DEFAULT '在籍',joined_date TEXT NOT NULL DEFAULT '',
                    left_date TEXT NOT NULL DEFAULT '',size_notes TEXT NOT NULL DEFAULT '',notes TEXT NOT NULL DEFAULT '',
                    version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,
                    external_key TEXT UNIQUE,staff_code TEXT NOT NULL DEFAULT '',barcode_color TEXT NOT NULL DEFAULT '',
                    name_color TEXT NOT NULL DEFAULT '',name_label TEXT NOT NULL DEFAULT '',service_start_date TEXT NOT NULL DEFAULT '',
                    UNIQUE(customer_id,employee_code)
                );
                CREATE TABLE units(id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL,asset_code TEXT NOT NULL UNIQUE,barcode TEXT NOT NULL UNIQUE,customer_product_id INTEGER NOT NULL,product_id INTEGER NOT NULL,size TEXT NOT NULL,status TEXT NOT NULL DEFAULT '待機',acquired_date TEXT NOT NULL DEFAULT '',notes TEXT NOT NULL DEFAULT '',version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,external_key TEXT UNIQUE,ownership TEXT NOT NULL DEFAULT '未確認');
                CREATE TABLE loans(id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL,unit_id INTEGER NOT NULL,wearer_id INTEGER NOT NULL,contract_id INTEGER NOT NULL,issued_date TEXT NOT NULL,returned_date TEXT,issued_snapshot TEXT NOT NULL,return_notes TEXT NOT NULL DEFAULT '',version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,relation_type TEXT NOT NULL DEFAULT '貸与');
                CREATE TABLE events(id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL,entity TEXT NOT NULL,entity_id INTEGER NOT NULL,action TEXT NOT NULL,actor TEXT NOT NULL,at TEXT NOT NULL,payload TEXT NOT NULL);
                INSERT INTO wearers(customer_id,employee_code,name,created_at,updated_at) VALUES(1,'KEEP','残す人','2020-01-01T00:00:00','2020-01-01T00:00:00');
            """)
            c.commit()
        r.initialize(legacy_path)
        with r.connection(legacy_path) as c:
            self.assertEqual(c.execute("SELECT value FROM rental_meta WHERE key='schema_version'").fetchone()[0], '7')
            sql = c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='wearers'").fetchone()[0]
            self.assertNotIn('UNIQUE(customer_id,employee_code)', sql.replace(' ', ''))
            idx = c.execute(
                "SELECT sql FROM sqlite_master WHERE type='index' AND name='wearers_customer_employee_code'"
            ).fetchone()[0]
            self.assertIn("WHERE", idx.upper())
            self.assertIn("employee_code", idx)
            self.assertEqual(c.execute("SELECT employee_code,name FROM wearers").fetchone()[0], 'KEEP')
            c.execute(
                "INSERT INTO wearers(customer_id,employee_code,name,created_at,updated_at) VALUES(1,'','空1','2020-01-01T00:00:00','2020-01-01T00:00:00')"
            )
            c.execute(
                "INSERT INTO wearers(customer_id,employee_code,name,created_at,updated_at) VALUES(1,'','空2','2020-01-01T00:00:00','2020-01-01T00:00:00')"
            )
            c.commit()
            self.assertEqual(c.execute("SELECT COUNT(*) FROM wearers WHERE employee_code=''").fetchone()[0], 2)

    def test_schema6_migrate_keeps_child_foreign_keys(self):
        legacy_path = Path(self.temp.name) / 'legacy-schema5-fk.sqlite3'
        with sqlite3.connect(legacy_path) as c:
            c.execute('PRAGMA foreign_keys=ON')
            c.executescript("""
                CREATE TABLE rental_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                INSERT INTO rental_meta VALUES('schema_version','5');
                CREATE TABLE contracts(
                    id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL,name TEXT NOT NULL,kind TEXT NOT NULL,
                    start_date TEXT NOT NULL,end_date TEXT NOT NULL DEFAULT '',notes TEXT NOT NULL DEFAULT '',
                    active INTEGER NOT NULL DEFAULT 1,source_ref TEXT UNIQUE,version INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,updated_at TEXT NOT NULL,external_key TEXT UNIQUE,
                    service_type TEXT NOT NULL DEFAULT 'レンタル',default_ownership TEXT NOT NULL DEFAULT '自社所有',
                    barcode_color TEXT NOT NULL DEFAULT '',name_color TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE wearers(
                    id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL,employee_code TEXT NOT NULL DEFAULT '',
                    name TEXT NOT NULL,kana TEXT NOT NULL DEFAULT '',site_id TEXT,department TEXT NOT NULL DEFAULT '',
                    contract_id INTEGER REFERENCES contracts(id),status TEXT NOT NULL DEFAULT '在籍',
                    joined_date TEXT NOT NULL DEFAULT '',left_date TEXT NOT NULL DEFAULT '',
                    size_notes TEXT NOT NULL DEFAULT '',notes TEXT NOT NULL DEFAULT '',
                    version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,
                    external_key TEXT UNIQUE,staff_code TEXT NOT NULL DEFAULT '',barcode_color TEXT NOT NULL DEFAULT '',
                    name_color TEXT NOT NULL DEFAULT '',name_label TEXT NOT NULL DEFAULT '',
                    service_start_date TEXT NOT NULL DEFAULT '',
                    UNIQUE(customer_id,employee_code)
                );
                CREATE TABLE units(
                    id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL,asset_code TEXT NOT NULL UNIQUE,
                    barcode TEXT NOT NULL UNIQUE,customer_product_id INTEGER NOT NULL,product_id INTEGER NOT NULL,
                    size TEXT NOT NULL,status TEXT NOT NULL DEFAULT '待機',acquired_date TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,external_key TEXT UNIQUE,ownership TEXT NOT NULL DEFAULT '未確認'
                );
                CREATE TABLE loans(
                    id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL,
                    unit_id INTEGER NOT NULL REFERENCES units(id),
                    wearer_id INTEGER NOT NULL REFERENCES wearers(id),
                    contract_id INTEGER NOT NULL REFERENCES contracts(id),
                    issued_date TEXT NOT NULL,returned_date TEXT,issued_snapshot TEXT NOT NULL,
                    return_notes TEXT NOT NULL DEFAULT '',version INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,updated_at TEXT NOT NULL,relation_type TEXT NOT NULL DEFAULT '貸与'
                );
                CREATE TABLE wearer_contracts(
                    wearer_id INTEGER NOT NULL REFERENCES wearers(id),
                    contract_id INTEGER NOT NULL REFERENCES contracts(id),
                    PRIMARY KEY(wearer_id,contract_id)
                );
                CREATE TABLE wearer_legacy(
                    wearer_id INTEGER PRIMARY KEY REFERENCES wearers(id),
                    kid TEXT UNIQUE,old_customer_code TEXT NOT NULL DEFAULT '',
                    set_code TEXT NOT NULL DEFAULT '',move_to TEXT NOT NULL DEFAULT '',
                    personal_code TEXT NOT NULL DEFAULT '',created_at TEXT NOT NULL,updated_at TEXT NOT NULL
                );
                CREATE TABLE events(
                    id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL,entity TEXT NOT NULL,entity_id INTEGER NOT NULL,
                    action TEXT NOT NULL,actor TEXT NOT NULL,at TEXT NOT NULL,payload TEXT NOT NULL
                );
                INSERT INTO contracts(id,customer_id,name,kind,start_date,created_at,updated_at)
                VALUES(10,1,'旧契約','個人レンタル','2020-01-01','2020-01-01T00:00:00','2020-01-01T00:00:00');
                INSERT INTO wearers(id,customer_id,employee_code,name,contract_id,created_at,updated_at)
                VALUES(7,1,'KEEP','残す人',10,'2020-01-01T00:00:00','2020-01-01T00:00:00');
                INSERT INTO units(id,customer_id,asset_code,barcode,customer_product_id,product_id,size,created_at,updated_at)
                VALUES(3,1,'RU-00000003','BC-3',10,1,'M','2020-01-01T00:00:00','2020-01-01T00:00:00');
                INSERT INTO loans(id,customer_id,unit_id,wearer_id,contract_id,issued_date,issued_snapshot,created_at,updated_at)
                VALUES(5,1,3,7,10,'2020-02-01','{}','2020-02-01T00:00:00','2020-02-01T00:00:00');
                INSERT INTO wearer_contracts(wearer_id,contract_id) VALUES(7,10);
                INSERT INTO wearer_legacy(wearer_id,kid,old_customer_code,personal_code,created_at,updated_at)
                VALUES(7,'K-LEG','OLD1','KEEP残す人','2020-01-01T00:00:00','2020-01-01T00:00:00');
            """)
            self.assertEqual(c.execute('PRAGMA foreign_keys').fetchone()[0], 1)
            self.assertEqual(list(c.execute('PRAGMA foreign_key_check')), [])
            c.commit()
        r.initialize(legacy_path)
        with r.connection(legacy_path) as c:
            self.assertEqual(c.execute("SELECT value FROM rental_meta WHERE key='schema_version'").fetchone()[0], '7')
            self.assertEqual(list(c.execute('PRAGMA foreign_key_check')), [])
            wearer = dict(c.execute(
                'SELECT id,employee_code,name,contract_id FROM wearers WHERE id=7'
            ).fetchone())
            self.assertEqual(wearer, dict(id=7, employee_code='KEEP', name='残す人', contract_id=10))
            self.assertEqual(
                dict(c.execute('SELECT wearer_id,contract_id FROM wearer_contracts').fetchone()),
                dict(wearer_id=7, contract_id=10),
            )
            leg = dict(c.execute(
                'SELECT wearer_id,kid,personal_code FROM wearer_legacy WHERE wearer_id=7'
            ).fetchone())
            self.assertEqual(leg, dict(wearer_id=7, kid='K-LEG', personal_code='KEEP残す人'))
            loan = dict(c.execute(
                'SELECT id,unit_id,wearer_id,contract_id FROM loans WHERE id=5'
            ).fetchone())
            self.assertEqual(loan, dict(id=5, unit_id=3, wearer_id=7, contract_id=10))
            c.execute(
                "INSERT INTO wearers(customer_id,employee_code,name,created_at,updated_at) "
                "VALUES(1,'','空1','2020-01-01T00:00:00','2020-01-01T00:00:00')"
            )
            c.execute(
                "INSERT INTO wearers(customer_id,employee_code,name,created_at,updated_at) "
                "VALUES(1,'','空2','2020-01-01T00:00:00','2020-01-01T00:00:00')"
            )
            c.commit()
            self.assertEqual(c.execute("SELECT COUNT(*) FROM wearers WHERE employee_code=''").fetchone()[0], 2)
            self.assertEqual(list(c.execute('PRAGMA foreign_key_check')), [])

    def test_error_overflow_reports_remaining(self):
        rows = [
            dict(KID=f'KE{i}', 顧客コード='OLD1', 契約区分='P', 部署名='営業部',
                 個人コード=f'{1000 + (i % 50)}重複', 個人名=f'名前{i}', レンタル開始日='2024-04-01')
            for i in range(1, 251)
        ]
        plan, *_ = self.preview(contract_rows=rows)
        self.assertGreater(plan['counts']['errors'], 200)
        self.assertEqual(len(plan['errors']), 200)
        self.assertEqual(plan['error_overflow'], plan['counts']['errors'] - 200)

    def test_duplicate_employee_detail_and_reason_summary(self):
        rows = [
            dict(KID='D%d' % i, 顧客コード='OLD1', 契約区分='P', 部署名='営業部',
                 個人コード='5500人%d' % i, 個人名='人%d' % i, レンタル開始日='2024-04-01')
            for i in range(1, 7)
        ]
        rows.append(dict(
            KID='DBAD', 顧客コード='OLD1', 契約区分='P', 部署名='営業部',
            個人コード='5600別', 個人名='別人', レンタル開始日='2024/13/40',
        ))
        plan, *_ = self.preview(contract_rows=rows)
        dup = [e for e in plan['errors'] if e['reason'] == '同じ会社内で管理番号が重複しています']
        self.assertEqual(len(dup), 6)
        first = dup[0]
        self.assertEqual(first['employee_code'], '5500')
        self.assertEqual(first['personal_code'], '5500人1')
        self.assertEqual(first['name'], '人1')
        self.assertEqual(first['old_customer_code'], 'OLD1')
        self.assertEqual(first['customer_name'], '札幌')
        self.assertEqual(
            first['detail'],
            '管理番号「5500」（個人コード: 5500人1／重複行: 2行目, 3行目, 4行目, 5行目, 6行目ほか1件）',
        )
        summary = plan['error_summary']
        self.assertEqual([item['reason'] for item in summary], [
            '同じ会社内で管理番号が重複しています',
            'レンタル開始日が日付として解釈できません',
        ])
        self.assertEqual([item['count'] for item in summary], [6, 1])
        self.assertEqual(sum(item['count'] for item in summary), plan['counts']['errors'])
        self.assertEqual(plan['counts']['import_new'], 0)

    def test_employee_code_mode_none_blanks_duplicates(self):
        rows = [
            dict(KID='M1', 顧客コード='OLD1', 契約区分='P', 部署名='営業部',
                 個人コード='営山田', 個人名='山田', レンタル開始日='2024-04-01'),
            dict(KID='M2', 顧客コード='OLD1', 契約区分='P', 部署名='営業部',
                 個人コード='営佐藤', 個人名='佐藤', レンタル開始日='2024-04-01'),
        ]
        with self.assertRaises(ValueError) as bad:
            self.preview(contract_rows=rows, employee_code_mode='blank')
        self.assertIn('管理番号', str(bad.exception))

        auto, *_ = self.preview(contract_rows=rows)
        self.assertEqual(auto['employee_code_mode'], 'auto')
        dup = [e for e in auto['errors'] if e['reason'] == '同じ会社内で管理番号が重複しています']
        self.assertEqual(len(dup), 2)
        self.assertEqual({e['employee_code'] for e in dup}, {'営'})
        self.assertEqual(
            dup[0]['detail'],
            '管理番号「営」（個人コード: 営山田／重複行: 2行目, 3行目）',
        )
        self.assertEqual(auto['counts']['import_new'], 0)
        self.assertEqual(auto['employee_codes'], [])
        explicit, *_ = self.preview(contract_rows=rows, employee_code_mode='auto')
        self.assertEqual(explicit['counts']['errors'], auto['counts']['errors'])
        self.assertEqual(explicit['employee_code_mode'], 'auto')

        none_plan, _c, _m, body = self.preview(contract_rows=rows, employee_code_mode='none')
        self.assertEqual(none_plan['employee_code_mode'], 'none')
        self.assertEqual(none_plan['counts']['errors'], 0)
        self.assertEqual(none_plan['counts']['import_new'], 2)
        self.assertEqual(none_plan['counts']['employee_code_empty'], 2)
        self.assertEqual([x['employee_code'] for x in none_plan['employee_codes']], ['', ''])
        self.assertFalse(any(e['reason'] == '同じ会社内で管理番号が重複しています' for e in none_plan['errors']))
        with self.assertRaises(ValueError) as apply_bad:
            legacy.apply(
                self.path, self.data, self.owner,
                dict(
                    body, confirm=True, file_hash=none_plan['file_hash'],
                    customer_file_hash=none_plan['customer_file_hash'],
                    site_map=none_plan['site_map'], employee_code_mode='blank',
                    expected=dict(import_new=2, import_update=0, errors=0),
                ),
                backup_dir=self.backup, org=self.org,
            )
        self.assertIn('管理番号', str(apply_bad.exception))
        self.assertEqual(r.get(self.path, self.data, dict(entity='wearers'))['total'], 0)

        created = legacy.apply(
            self.path, self.data, self.owner,
            dict(
                body, confirm=True, file_hash=none_plan['file_hash'],
                customer_file_hash=none_plan['customer_file_hash'],
                site_map=none_plan['site_map'], existing_kid_policy='skip',
                employee_code_mode='none',
                expected=dict(import_new=2, import_update=0, errors=0),
            ),
            backup_dir=self.backup, org=self.org,
        )
        self.assertEqual(created['saved'], 2)
        wearers = r.get(self.path, self.data, dict(entity='wearers'))['rows']
        by_name = {w['name']: w for w in wearers}
        self.assertEqual(set(by_name), {'山田', '佐藤'})
        self.assertEqual(by_name['山田']['employee_code'], '')
        self.assertEqual(by_name['佐藤']['employee_code'], '')
        self.assertEqual(by_name['山田']['external_key'], 'oldkid:M1')

        with r.connection(self.path) as c:
            c.execute("UPDATE wearers SET employee_code='KEEP' WHERE external_key='oldkid:M1'")
            c.commit()
        updated, _c, _m, update_body = self.preview(
            contract_rows=rows, employee_code_mode='none', existing_kid_policy='update',
        )
        self.assertEqual(updated['employee_code_mode'], 'none')
        self.assertEqual(updated['counts']['errors'], 0)
        self.assertEqual(updated['counts']['import_new'], 0)
        self.assertEqual(updated['counts']['import_update'], 1)
        self.assertEqual(updated['counts']['skip_existing_kid'], 1)
        self.assertEqual([x['employee_code'] for x in updated['employee_codes']], [''])
        refreshed = legacy.apply(
            self.path, self.data, self.owner,
            dict(
                update_body, confirm=True, file_hash=updated['file_hash'],
                customer_file_hash=updated['customer_file_hash'],
                site_map=updated['site_map'], existing_kid_policy='update',
                employee_code_mode='none',
                expected=dict(import_new=0, import_update=1, errors=0),
            ),
            backup_dir=self.backup, org=self.org,
        )
        self.assertEqual(refreshed['saved'], 1)
        again = r.get(self.path, self.data, dict(entity='wearers'))['rows']
        self.assertEqual(len(again), 2)
        self.assertTrue(all(w['employee_code'] == '' for w in again))

    def test_date_and_left_flag_errors_keep_source_text(self):
        long_personal = ('X' * 81) + '長名'
        rows = [
            dict(KID='LF1', 顧客コード='OLD1', 契約区分='P', 部署名='営業部',
                 個人コード='7100旗', 個人名='旗', レンタル開始日='2024-04-01', 退社フラグ='未定フラグ'),
            dict(KID='LF2', 顧客コード='OLD1', 契約区分='P', 部署名='営業部',
                 個人コード='7101始', 個人名='始', レンタル開始日='2024/13/40'),
            dict(KID='LF3', 顧客コード='OLD1', 契約区分='P', 部署名='営業部',
                 個人コード='7102終', 個人名='終', レンタル開始日='2024-04-01', レンタル終了日='来月'),
            dict(KID='LF4', 顧客コード='OLD1', 契約区分='P', 部署名='営業部',
                 個人コード='7103日', 個人名='日', レンタル開始日='2024-04-01',
                 データ作成日=10 ** 20, データ更新日='あした'),
            dict(KID='LF5', 顧客コード='OLD1', 契約区分='P', 部署名='営業部',
                 個人コード=long_personal, 個人名='長名', レンタル開始日='2024-04-01'),
            dict(KID='', 顧客コード='OLD1', 個人コード='7104空', 個人名='空番', レンタル開始日='2024-04-01'),
            dict(KID='LF6', 顧客コード='OLD1', 個人コード='', 個人名='', レンタル開始日='2024-04-01'),
        ]
        plan, *_ = self.preview(contract_rows=rows)
        by_kid = {e['kid']: e for e in plan['errors']}
        self.assertEqual(by_kid['LF1']['detail'], '退社フラグ: 未定フラグ')
        self.assertEqual(by_kid['LF1']['employee_code'], '7100')
        self.assertEqual(by_kid['LF2']['detail'], 'レンタル開始日: 2024/13/40')
        self.assertEqual(by_kid['LF2']['personal_code'], '7101始')
        self.assertEqual(by_kid['LF3']['detail'], 'レンタル終了日: 来月')
        self.assertEqual(
            by_kid['LF4']['detail'],
            '作成日: 100000000000000000000 ／ 更新日: あした',
        )
        self.assertEqual(by_kid['LF5']['detail'], '個人コード: ' + long_personal)
        self.assertEqual(by_kid['LF5']['employee_code'], '')
        empty_kid = next(e for e in plan['errors'] if e['reason'] == 'KIDが空です')
        self.assertEqual(empty_kid['detail'], '個人コード: 7104空')
        self.assertEqual(empty_kid['employee_code'], '')
        empty_name = by_kid['LF6']
        self.assertEqual(empty_name['reason'], '個人名が空です')
        self.assertEqual(empty_name['detail'], '')
        self.assertEqual(plan['counts']['import_new'], 0)
        self.assertEqual(sum(item['count'] for item in plan['error_summary']), plan['counts']['errors'])

    def test_clash_and_customer_mismatch_details(self):
        r.save(self.path, self.data, self.owner, dict(
            entity='wearer', customer_id=1, employee_code='8800', name='既存番', status='在籍',
        ))
        r.save(self.path, self.data, self.owner, dict(
            entity='wearer', customer_id=2, employee_code='8801', name='別会社', status='在籍',
        ))
        with r.connection(self.path) as c:
            c.execute('UPDATE wearers SET external_key=? WHERE employee_code=?', ('oldkid:KEEP', '8800'))
            c.execute('UPDATE wearers SET external_key=? WHERE employee_code=?', ('oldkid:OTHER', '8801'))
            c.commit()
        rows = [
            dict(KID='NEW1', 顧客コード='OLD1', 契約区分='P', 部署名='営業部',
                 個人コード='8800衝突', 個人名='衝突', レンタル開始日='2024-04-01'),
            dict(KID='OTHER', 顧客コード='OLD1', 契約区分='P', 部署名='営業部',
                 個人コード='8900他', 個人名='他社', レンタル開始日='2024-04-01'),
        ]
        plan, *_ = self.preview(contract_rows=rows)
        by_reason = {e['reason']: e for e in plan['errors']}
        self.assertEqual(
            by_reason['既存の着用者と管理番号が衝突しています']['detail'],
            '管理番号「8800」（個人コード: 8800衝突／既存KID: oldkid:KEEP）',
        )
        self.assertEqual(by_reason['既存の着用者と管理番号が衝突しています']['employee_code'], '8800')
        self.assertEqual(
            by_reason['既存の着用者と顧客が一致しません']['detail'],
            'KID: OTHER',
        )
        self.assertEqual(by_reason['既存の着用者と顧客が一致しません']['kid'], 'OTHER')
        self.assertEqual(plan['counts']['import_new'], 0)

    def test_error_summary_counts_every_error_before_truncation(self):
        rows = [
            dict(KID='', 顧客コード='OLD1', 契約区分='P', 部署名='営業部',
                 個人コード='P%d' % i, 個人名='名%d' % i, レンタル開始日='2024-04-01')
            for i in range(190)
        ]
        rows.extend(
            dict(KID='KF%d' % i, 顧客コード='OLD1', 契約区分='P', 部署名='営業部',
                 個人コード='%d人' % (8000 + i), 個人名='人',
                 レンタル開始日='2024-04-01', 退社フラグ='不明%d' % i)
            for i in range(25)
        )
        plan, *_ = self.preview(contract_rows=rows)
        self.assertEqual(plan['counts']['errors'], 215)
        self.assertEqual(len(plan['errors']), 200)
        self.assertEqual(plan['error_overflow'], 15)
        summary = {item['reason']: item['count'] for item in plan['error_summary']}
        self.assertEqual(summary['KIDが空です'], 190)
        self.assertEqual(summary['退社フラグの値が解釈できません'], 25)
        self.assertEqual(sum(summary.values()), plan['counts']['errors'])
        self.assertEqual(plan['error_summary'][0]['reason'], 'KIDが空です')
        shown_flags = [e for e in plan['errors'] if e['reason'] == '退社フラグの値が解釈できません']
        self.assertEqual(len(shown_flags), 10)
        self.assertEqual(
            next(e['detail'] for e in plan['errors'] if e['row'] == 192),
            '退社フラグ: 不明0',
        )
        self.assertEqual(plan['counts']['import_new'], 0)

    def test_csv_and_schema_personal_code(self):
        cblob = _csv([dict(KID='KC', 顧客コード='OLD1', 契約区分='P', 部署名='営業部', 個人コード='1500検証', 個人名='検証',
                           レンタル開始日='2024-05-01')])
        mblob = _csv([dict(顧客コード='OLD1', 顧客名='函館店', 請求先コード='', 削除フラグ='')], headers=CUST_HEADERS)
        body = dict(file=_b64(cblob), filename='c.csv', customer_file=_b64(mblob), customer_filename='m.csv')
        plan = legacy.preview(self.path, self.data, body, org=self.org)
        legacy.apply(
            self.path, self.data, self.owner,
            dict(body, confirm=True, file_hash=plan['file_hash'], customer_file_hash=plan['customer_file_hash'],
                 site_map=plan['site_map'], existing_kid_policy='skip',
                 expected=dict(import_new=1, import_update=0, errors=0)),
            backup_dir=self.backup, org=self.org,
        )
        with r.connection(self.path) as c:
            self.assertEqual(c.execute("SELECT value FROM rental_meta WHERE key='schema_version'").fetchone()[0], '7')
            leg = dict(c.execute('SELECT personal_code,kid FROM wearer_legacy').fetchone())
            self.assertEqual(leg['personal_code'], '1500検証')
            mapped = dict(c.execute('SELECT customer_id,site_id FROM legacy_import_customer_map WHERE old_code=?', ('OLD1',)).fetchone())
            self.assertEqual(mapped['site_id'], 'site-hak')

    def _apply_plan(self, plan, body, policy='skip'):
        return legacy.apply(
            self.path, self.data, self.owner,
            dict(
                body, confirm=True,
                file_hash=plan['file_hash'], customer_file_hash=plan['customer_file_hash'],
                site_map=plan['site_map'], existing_kid_policy=policy,
                expected=dict(
                    import_new=plan['counts']['import_new'],
                    import_update=plan['counts']['import_update'],
                    errors=plan['counts']['errors'],
                ),
            ),
            backup_dir=self.backup, org=self.org,
        )

    def test_department_source_column_uses_contract_column(self):
        column = '契約列の部署'
        contract = [dict(
            KID='KC1', 顧客コード='OLDH', 契約区分='P', 部署名=column,
            個人コード='9101山田', 個人名='山田', レンタル開始日='2024-04-01',
        )]
        customers = [dict(顧客コード='OLDH', 顧客名='函館店', 請求先コード='', 削除フラグ='')]
        plan, _c, _m, body = self.preview(contract, customers)
        self.assertNotIn('department_source', plan)
        self.assertEqual(plan['old_customers'][0]['resolved_department'], column)
        self.assertEqual(plan['old_customers'][0]['department_origin'], '部署名列')
        self.assertEqual(plan['site_map']['OLDH']['site_id'], 'site-hak')
        self._apply_plan(plan, body)
        wearer = r.get(self.path, self.data, dict(entity='wearers'))['rows'][0]
        self.assertEqual(wearer['department'], column)
        self.assertEqual(wearer['site_id'], 'site-hak')

        explicit, _c, _m, explicit_body = self.preview(contract, customers, department_source='branch')
        self.assertNotIn('department_source', explicit)
        self.assertEqual(explicit['counts']['skip_existing_kid'], 1)
        self.assertEqual(explicit['old_customers'][0]['resolved_department'], column)

        named = [dict(contract[0], KID='KC2', 個人コード='9102佐藤', 個人名='佐藤')]
        split, _c, _m, split_body = self.preview(named, customers, department_source='customer_name')
        self.assertEqual(split['old_customers'][0]['resolved_department'], column)
        self.assertEqual(split['old_customers'][0]['department_origin'], '部署名列')
        self.assertEqual(split['site_map']['OLDH']['site_id'], 'site-hak')
        self._apply_plan(split, split_body)
        by_code = {w['employee_code']: w for w in r.get(self.path, self.data, dict(entity='wearers'))['rows']}
        self.assertEqual(by_code['9102']['department'], column)
        self.assertEqual(by_code['9102']['site_id'], 'site-hak')
        self.assertEqual(by_code['9101']['department'], column)

    def test_department_source_customer_name_splits_registered_names(self):
        self.org['nodes'].extend([
            dict(id='site-asahi', kind='site', name='旭川店', customer_id=1, parent_id='co1', office_code=''),
            dict(id='site-city', kind='site', name='シティ あばしり店', customer_id=1, parent_id='co1', office_code=''),
            dict(id='site-kita', kind='site', name='北見店', customer_id=1, parent_id='co1', office_code=''),
            dict(id='site-obi', kind='site', name='帯広店', customer_id=1, parent_id='co1', office_code=''),
            dict(id='site-kush', kind='site', name='釧路店', customer_id=1, parent_id='co1', office_code=''),
            dict(id='site-aba', kind='site', name='網走店', customer_id=1, parent_id='co1', office_code=''),
        ])
        self.data['sites'] = [n for n in self.org['nodes'] if n['kind'] == 'site']
        self.data['departmentLibraries'] = [dict(
            customer_id=1,
            draft=dict(departments=[
                dict(name='営業部'),
                dict(name='総務部'),
                dict(name='ベーカリー'),
                dict(name='ベーカリー２'),
                dict(name='第１営業'),
                dict(name='第一営業'),
            ]),
        )]
        column = '契約列の部署'
        cases = [
            # 半角スペース。同名の札幌店が2社にあるので請求先で会社Aに寄る。
            ('SP', '札幌店 営業部', 'COMP-A', 'site-sap', '営業部', 'auto_name'),
            # 全角スペース
            ('FW', '函館店　総務部', '', 'site-hak', '総務部', 'auto_name'),
            # スペースなし・半角カナ。登録表記「ベーカリー」に揃う。
            ('NS', '旭川店ﾍﾞｰｶﾘｰ', '', 'site-asahi', 'ベーカリー', 'auto_name'),
            # 登録済みの拠点名（空白を含む）＋部署。半角数字は正式表記の全角数字に揃う。
            ('RG', 'シティ あばしり店 第1営業', '', 'site-city', '第１営業', 'auto_name'),
            # スペースなし連結。別の登録部署「第一営業」。
            ('RC', 'シティあばしり店第一営業', '', 'site-city', '第一営業', 'auto_name'),
            # 拠点名「北見店」は先頭一致しない。末尾の登録部署で分ける。
            ('SF', '北見 ベーカリー', '', 'site-kita', 'ベーカリー', 'auto_name'),
            ('SFC', '北見ベーカリー', '', 'site-kita', 'ベーカリー', 'auto_name'),
            # 長い登録部署を、短い「ベーカリー」より優先する。
            ('LONG', '帯広店ベーカリー2', '', 'site-obi', 'ベーカリー２', 'auto_name'),
            # 登録部署に無い既知の語尾（管理・精肉）。スペースありと連結。
            ('SUF', '網走店 管理', '', 'site-aba', '管理', 'auto_name'),
            ('SUFC', '網走店精肉', '', 'site-aba', '精肉', 'auto_name'),
            # 拠点名が先頭一致せず、登録部署でも語尾でもないときは最後の空白で分ける。
            ('LAST', '北見 新しい課', '', 'site-kita', '新しい課', 'auto_name'),
            # 拠点名だけ。顧客名から部署は取れないので、部署名列を使う。
            ('ONLY', '釧路店', '', 'site-kush', None, 'auto_name'),
            ('CITY', 'シティ　あばしり店', '', 'site-city', None, 'auto_name'),
            # 営業所コードが先に拠点を決める。顧客名の先頭は拠点名ではない。
            ('S001', '本社営業部', '', 'site-sap', '営業部', 'auto_code'),
        ]
        contract = []
        customers = []
        for index, (code, customer_name, billing, _site, _dept, _source) in enumerate(cases, start=1):
            contract.append(dict(
                KID=f'KN{index}', 顧客コード=code, 契約区分='P', 部署名=column,
                個人コード=f'{8000 + index}名', 個人名='名', レンタル開始日='2024-04-01',
            ))
            customers.append(dict(顧客コード=code, 顧客名=customer_name, 請求先コード=billing, 削除フラグ=''))
        with r.connection(self.path) as c:
            c.execute(
                "INSERT INTO legacy_import_customer_map(old_code,customer_id,site_id,updated_at) VALUES('MEM',1,'site-kush','2026-01-01')"
            )
            c.commit()
        contract.append(dict(
            KID='KMEM', 顧客コード='MEM', 契約区分='P', 部署名=column,
            個人コード='8099名', 個人名='名', レンタル開始日='2024-04-01',
        ))
        customers.append(dict(顧客コード='MEM', 顧客名='函館店 総務部', 請求先コード='', 削除フラグ=''))
        cases.append(('MEM', '函館店 総務部', '', 'site-kush', '総務部', 'memory'))

        plan, _c, _m, body = self.preview(contract, customers, department_source='customer_name')
        self.assertNotIn('department_source', plan)
        self.assertEqual(plan['counts']['import_new'], len(cases))
        self.assertEqual(plan['counts']['errors'], 0)
        self.assertEqual(plan['counts']['skip_unmapped_customer'], 0)
        by_code = {row['old_code']: row for row in plan['old_customers']}
        for code, _name, _billing, site_id, department, source in cases:
            row = by_code[code]
            expected = column if department is None else department
            self.assertEqual(row['site_id'], site_id, code)
            self.assertEqual(row['resolved_department'], expected, code)
            self.assertEqual(row['source'], source, code)
            if department is not None:
                self.assertNotEqual(row['resolved_department'], column)
                self.assertEqual(row['department_origin'], '顧客名', code)
            else:
                self.assertEqual(row['department_origin'], '部署名列', code)
        self._apply_plan(plan, body)
        wearers = {w['employee_code']: w for w in r.get(self.path, self.data, dict(entity='wearers'))['rows']}
        for index, (code, _name, _billing, site_id, department, _source) in enumerate(cases, start=1):
            employee = '8099' if code == 'MEM' else str(8000 + index)
            wearer = wearers[employee]
            expected = column if department is None else department
            self.assertEqual(wearer['site_id'], site_id, code)
            self.assertEqual(wearer['department'], expected, code)
            if department is not None:
                self.assertNotEqual(wearer['department'], column)

        updated = [dict(row, 部署名='更新列') for row in contract]
        again, _c, _m, again_body = self.preview(
            updated, customers, department_source='customer_name', existing_kid_policy='update',
        )
        self.assertEqual(again['counts']['import_update'], again['existing_kid_summary']['changed'])
        self.assertEqual(again['counts']['skip_existing_kid'], again['existing_kid_summary']['same'])
        self.assertGreater(again['existing_kid_summary']['same'], 0)
        self.assertGreater(again['counts']['import_update'], 0)
        self.assertEqual(again['counts']['import_new'], 0)
        self._apply_plan(again, again_body, policy='update')
        wearers = {w['employee_code']: w for w in r.get(self.path, self.data, dict(entity='wearers'))['rows']}
        for index, (code, _name, _billing, site_id, department, _source) in enumerate(cases, start=1):
            employee = '8099' if code == 'MEM' else str(8000 + index)
            expected = '更新列' if department is None else department
            self.assertEqual(wearers[employee]['department'], expected, code)
            if department is not None:
                self.assertNotEqual(wearers[employee]['department'], '更新列')

        manual_contract = [dict(
            KID='KMAN', 顧客コード='MAN', 契約区分='P', 部署名=column,
            個人コード='8300手', 個人名='手', レンタル開始日='2024-04-01',
        )]
        manual_customers = [dict(顧客コード='MAN', 顧客名='倉庫 ベーカリー', 請求先コード='', 削除フラグ='')]
        manual, _c, _m, manual_body = self.preview(
            manual_contract, manual_customers, department_source='customer_name',
            site_map={'MAN': dict(customer_id=1, site_id='site-asahi')},
        )
        self.assertEqual(manual['old_customers'][0]['source'], 'manual')
        self.assertEqual(manual['old_customers'][0]['site_id'], 'site-asahi')
        self.assertEqual(manual['old_customers'][0]['resolved_department'], 'ベーカリー')
        self._apply_plan(manual, manual_body)
        picked = next(w for w in r.get(self.path, self.data, dict(entity='wearers'))['rows'] if w['employee_code'] == '8300')
        self.assertEqual(picked['site_id'], 'site-asahi')
        self.assertEqual(picked['department'], 'ベーカリー')

    def test_mixed_name_and_column_departments(self):
        column_other = '列だけの部署'
        customers = [
            dict(顧客コード='NAME', 顧客名='札幌店 営業部', 請求先コード='COMP-A', 削除フラグ=''),
            dict(顧客コード='COL', 顧客名='函館店', 請求先コード='', 削除フラグ=''),
            dict(顧客コード='COL2', 顧客名='函館店', 請求先コード='', 削除フラグ=''),
        ]
        contract = [
            dict(KID='KM1', 顧客コード='NAME', 契約区分='P', 部署名=column_other,
                 個人コード='9201名', 個人名='名', レンタル開始日='2024-04-01'),
            dict(KID='KC1', 顧客コード='COL', 契約区分='P', 部署名='製造',
                 個人コード='9202列', 個人名='列', レンタル開始日='2024-04-01'),
            dict(KID='KC2', 顧客コード='COL', 契約区分='P', 部署名='営業',
                 個人コード='9203列', 個人名='列二', レンタル開始日='2024-04-01'),
            dict(KID='KC3', 顧客コード='COL2', 契約区分='P', 部署名='品質',
                 個人コード='9204列', 個人名='列三', レンタル開始日='2024-04-01'),
        ]
        plan, _c, _m, _body = self.preview(contract, customers)
        by_code = {row['old_code']: row for row in plan['old_customers']}
        self.assertEqual(by_code['NAME']['resolved_department'], '営業部')
        self.assertEqual(by_code['NAME']['department_origin'], '顧客名')
        self.assertEqual(by_code['NAME']['site_id'], 'site-sap')
        self.assertEqual(
            [(item['name'], item['source']) for item in by_code['COL']['departments']],
            [('製造', '部署名列'), ('営業', '部署名列')],
        )
        self.assertEqual(by_code['COL2']['resolved_department'], '品質')
        self.assertEqual(by_code['COL2']['department_origin'], '部署名列')
        self.assertEqual(
            [(item['name'], item['source']) for item in by_code['NAME']['departments']],
            [('営業部', '顧客名')],
        )

    def test_renamed_department_is_registered_and_remembered(self):
        import web_requests as w
        desk = sqlite3.connect(Path(self.temp.name) / 'desk.sqlite3')
        desk.row_factory = sqlite3.Row
        try:
            w.schema(desk)
            payload = {
                'nodes': self.org['nodes'],
                'customer_scopes': [],
                'staff_scopes': [],
                'request_pages': [],
            }
            desk.execute(
                'UPDATE web_request_org_settings SET payload=?, version=3 WHERE id=1',
                (json.dumps(payload, ensure_ascii=False),),
            )
            kept = w.default_config()
            kept['departments'] = [dict(
                id='dep-keep', name='残す部署',
                contracts=[dict(
                    id='k1', name='残す契約', kind='個人レンタル', default_qty=2,
                    active=True, service_type='レンタル', uniforms=[],
                )],
            )]
            desk.execute(
                'INSERT INTO web_request_department_library(customer_id,version,config) VALUES(1,0,?)',
                (json.dumps(kept, ensure_ascii=False),),
            )
            desk.commit()
            self.org['version'] = 3
            customers = [
                dict(顧客コード='NEW', 顧客名='札幌店', 請求先コード='COMP-A', 削除フラグ=''),
                dict(顧客コード='EMPTY', 顧客名='函館店', 請求先コード='', 削除フラグ=''),
            ]
            contract = [
                dict(KID='KR1', 顧客コード='NEW', 契約区分='P', 部署名='品質',
                     個人コード='9301改', 個人名='改', レンタル開始日='2024-04-01'),
                dict(KID='KR2', 顧客コード='EMPTY', 契約区分='P', 部署名='総務',
                     個人コード='9302空', 個人名='空', レンタル開始日='2024-04-01'),
            ]
            cblob = _xlsx(contract)
            mblob = _cust(customers)
            body = dict(
                file=_b64(cblob), filename='contract.xlsx',
                customer_file=_b64(mblob), customer_filename='customer.xlsx',
            )
            plan = legacy.preview(self.path, self.data, body, org=self.org, desk=desk)
            self.assertIn('versions', plan)
            names = {
                (row['site_id'], item['original'], item.get('old_code') or ''): item['name']
                for row in plan['department_groups']
                for item in row['rows']
            }
            self.assertEqual(names[('site-sap', '品質', '')], '品質')
            self.assertEqual(names[('site-hak', '総務', '')], '総務')
            edited = [
                dict(site_id='site-sap', old_code='', original='品質', name='品質保証'),
                dict(site_id='site-hak', old_code='', original='総務', name=''),
            ]
            again = legacy.preview(
                self.path, self.data, dict(body, department_names=edited), org=self.org, desk=desk,
            )
            shown = {
                (row['site_id'], item['original']): item
                for row in again['department_groups']
                for item in row['rows']
            }
            self.assertEqual(shown[('site-sap', '品質')]['name'], '品質保証')
            self.assertEqual(shown[('site-sap', '品質')]['status'], '新規部署')
            self.assertTrue(shown[('site-sap', '品質')]['editable'])
            self.assertEqual(shown[('site-hak', '総務')]['name'], '')
            self.assertTrue(shown[('site-hak', '総務')]['editable'])
            legacy.apply(
                self.path, self.data, self.owner,
                dict(
                    body, confirm=True, department_names=edited,
                    file_hash=again['file_hash'], customer_file_hash=again['customer_file_hash'],
                    site_map=again['site_map'], versions=again['versions'],
                    expected=dict(
                        import_new=again['counts']['import_new'],
                        import_update=again['counts']['import_update'],
                        errors=again['counts']['errors'],
                    ),
                ),
                backup_dir=self.backup, org=self.org, desk=desk,
            )
            wearers = {wrow['employee_code']: wrow for wrow in r.get(self.path, self.data, dict(entity='wearers'))['rows']}
            self.assertEqual(wearers['9301']['department'], '品質保証')
            self.assertEqual(wearers['9302']['department'], '')
            import web_request_department_registry as registry
            saved = {dep['name']: dep for dep in registry.library(desk, w.read_config(desk, 1))['draft']['departments']}
            self.assertEqual(set(saved), {'残す部署', '品質保証'})
            kept_contracts = saved['残す部署']['contracts']
            self.assertEqual(len(kept_contracts), 1)
            self.assertEqual(kept_contracts[0]['id'], 'k1')
            self.assertEqual(kept_contracts[0]['name'], '残す契約')
            self.assertEqual(saved['品質保証']['contracts'], [])
            remembered = legacy.preview(self.path, self.data, body, org=self.org, desk=desk)
            remembered_names = {
                (row['site_id'], item['original']): item['name']
                for row in remembered['department_groups']
                for item in row['rows']
            }
            self.assertEqual(remembered_names[('site-sap', '品質')], '品質保証')
            self.assertEqual(remembered_names[('site-hak', '総務')], '')
        finally:
            desk.close()

    def test_skipped_wearers_still_register_department_and_memory(self):
        import web_requests as w
        desk = sqlite3.connect(Path(self.temp.name) / 'desk-skip.sqlite3')
        desk.row_factory = sqlite3.Row
        try:
            w.schema(desk)
            payload = {
                'nodes': self.org['nodes'],
                'customer_scopes': [],
                'staff_scopes': [],
                'request_pages': [],
            }
            desk.execute(
                'UPDATE web_request_org_settings SET payload=?, version=3 WHERE id=1',
                (json.dumps(payload, ensure_ascii=False),),
            )
            desk.commit()
            self.org['version'] = 3
            customers = [dict(顧客コード='OLDH', 顧客名='函館店', 請求先コード='', 削除フラグ='')]
            contract = [dict(
                KID='KS1', 顧客コード='OLDH', 契約区分='P', 部署名='品質',
                個人コード='9401省', 個人名='省', レンタル開始日='2024-04-01',
            )]
            cblob = _xlsx(contract)
            mblob = _cust(customers)
            body = dict(
                file=_b64(cblob), filename='contract.xlsx',
                customer_file=_b64(mblob), customer_filename='customer.xlsx',
            )
            first = legacy.preview(self.path, self.data, body, org=self.org)
            legacy.apply(
                self.path, self.data, self.owner,
                dict(
                    body, confirm=True,
                    file_hash=first['file_hash'], customer_file_hash=first['customer_file_hash'],
                    site_map=first['site_map'],
                    expected=dict(import_new=1, import_update=0, errors=0),
                ),
                backup_dir=self.backup, org=self.org,
            )
            edited = [dict(site_id='site-hak', old_code='', original='品質', name='品質保証')]
            again = legacy.preview(
                self.path, self.data, dict(body, department_names=edited), org=self.org, desk=desk,
            )
            self.assertEqual(again['counts']['import_new'], 0)
            self.assertEqual(again['counts']['skip_existing_kid'], 1)
            result = legacy.apply(
                self.path, self.data, self.owner,
                dict(
                    body, confirm=True, department_names=edited,
                    file_hash=again['file_hash'], customer_file_hash=again['customer_file_hash'],
                    site_map=again['site_map'], versions=again['versions'],
                    existing_kid_policy='skip',
                    expected=dict(import_new=0, import_update=0, errors=0),
                ),
                backup_dir=self.backup, org=self.org, desk=desk,
            )
            self.assertEqual(result['saved'], 0)
            import web_request_department_registry as registry
            saved = {dep['name']: dep for dep in registry.library(desk, w.read_config(desk, 1))['draft']['departments']}
            self.assertEqual(set(saved), {'品質保証'})
            self.assertEqual(saved['品質保証']['contracts'], [])
            remembered = legacy.preview(self.path, self.data, body, org=self.org, desk=desk)
            shown = {
                (row['site_id'], item['original']): item['name']
                for row in remembered['department_groups']
                for item in row['rows']
            }
            self.assertEqual(shown[('site-hak', '品質')], '品質保証')
        finally:
            desk.close()

    def test_department_source_rejects_unknown_value(self):
        with self.assertRaises(ValueError) as preview_error:
            legacy.preview(self.path, self.data, dict(department_source='branch'), org=self.org)
        self.assertIn('顧客マスタ', str(preview_error.exception))
        self.assertNotIn('部署の取り込み元', str(preview_error.exception))
        with self.assertRaises(ValueError) as apply_error:
            legacy.apply(
                self.path, self.data, self.owner,
                dict(department_source='branch', confirm=True),
                backup_dir=self.backup, org=self.org,
            )
        self.assertIn('顧客マスタ', str(apply_error.exception))
        self.assertNotIn('部署の取り込み元', str(apply_error.exception))

    def test_existing_kid_diff_lists_changes_for_skip_and_update(self):
        rows = [dict(
            KID='KDIFF', 顧客コード='OLD1', 契約区分='P', 部署名='営業部',
            個人コード='1406山田', 個人名='山田',
            レンタル開始日='2024-04-01', ネームラベル出力名='ヤマダ',
            特記事項='111', 削除フラグ='',
        )]
        customers = [dict(顧客コード='OLD1', 顧客名='札幌', 請求先コード='COMP-A', 削除フラグ='')]
        plan, _c, _m, body = self.preview(contract_rows=rows, customer_rows=customers)
        self.assertEqual(plan['existing_kid_summary'], {'total': 0, 'changed': 0, 'same': 0})
        self._apply_plan(plan, body)
        with r.connection(self.path) as c:
            c.execute("UPDATE wearers SET site_id=? WHERE external_key=?", ('site-hak', 'oldkid:KDIFF'))
            c.commit()
        changed_rows = [dict(
            rows[0],
            部署名='総務部',
            個人コード='1406山田太郎',
            個人名='山田太郎',
            レンタル開始日='2024-05-01',
            ネームラベル出力名='タロウ',
            特記事項='222',
        )]
        expected = {
            '拠点': ('函館店', '札幌店'),
            '部署': ('営業部', '総務部'),
            '個人名': ('山田', '山田太郎'),
            '開始日': ('2024-04-01', '2024-05-01'),
            'ネームラベル': ('ヤマダ', 'タロウ'),
            '社員番号': ('111', '222'),
        }
        for policy, skip_count, update_count in (('skip', 1, 0), ('update', 0, 1)):
            preview, *_ = self.preview(
                contract_rows=changed_rows, customer_rows=customers, existing_kid_policy=policy,
            )
            self.assertEqual(preview['counts']['skip_existing_kid'], skip_count, policy)
            self.assertEqual(preview['counts']['import_update'], update_count, policy)
            self.assertEqual(preview['counts']['import_new'], 0, policy)
            self.assertEqual(preview['existing_kid_overflow'], 0, policy)
            self.assertEqual(preview['existing_kid_summary'], {'total': 1, 'changed': 1, 'same': 0}, policy)
            shown = preview['existing_kid_rows']
            self.assertEqual(len(shown), 1, policy)
            row = shown[0]
            self.assertEqual(row['row'], 2, policy)
            self.assertEqual(row['kid'], 'KDIFF', policy)
            self.assertEqual(row['customer_name'], '会社A', policy)
            self.assertEqual(row['site_name'], '札幌店', policy)
            self.assertEqual(row['existing_name'], '山田', policy)
            self.assertEqual(row['new_name'], '山田太郎', policy)
            self.assertTrue(row['changed'], policy)
            self.assertEqual(row['action'], policy, policy)
            self.assertEqual([item['field'] for item in row['changes']], list(expected), policy)
            self.assertEqual(
                {item['field']: (item['before'], item['after']) for item in row['changes']},
                expected,
                policy,
            )

    def test_existing_kid_same_fields_count_as_unchanged(self):
        plan, _c, _m, body = self.preview()
        self._apply_plan(plan, body)
        for policy in ('skip', 'update'):
            again, *_ = self.preview(existing_kid_policy=policy)
            self.assertEqual(again['existing_kid_summary'], {'total': 3, 'changed': 0, 'same': 3}, policy)
            self.assertEqual(again['existing_kid_overflow'], 0, policy)
            self.assertEqual(len(again['existing_kid_rows']), 3, policy)
            self.assertEqual(again['counts']['import_update'], 0, policy)
            self.assertEqual(again['counts']['skip_existing_kid'], 3, policy)
            for row in again['existing_kid_rows']:
                self.assertFalse(row['changed'], policy)
                self.assertEqual(row['action'], 'skip', policy)
                self.assertEqual(row['changes'], [], policy)
                self.assertEqual(row['existing_name'], row['new_name'], policy)
        forced, *_ = self.preview(existing_kid_actions={'K1': 'update', 'K2': 'update', 'K3': 'update'})
        self.assertEqual(forced['counts']['import_update'], 0)
        self.assertEqual(forced['counts']['skip_existing_kid'], 3)
        self.assertTrue(all(row['action'] == 'skip' for row in forced['existing_kid_rows']))

    def test_existing_kid_summary_counts_every_match_past_the_preview_limit(self):
        contract = []
        stored = []
        now = '2026-01-01T00:00:00'
        changed_count = 201
        same_count = 201
        total = changed_count + same_count
        for index in range(total):
            kid = 'K%04d' % index
            name = '人%d' % index
            code = str(10000 + index)
            changed = index < changed_count
            department = '別部署' if changed else '営業部'
            contract.append(dict(
                KID=kid, 顧客コード='OLD1', 契約区分='P', 部署名='営業部',
                個人コード=code + name, 個人名=name, レンタル開始日='2024-04-01',
            ))
            stored.append((
                1, code, name, 'site-sap', department, '在籍', '', '',
                now, now, 'oldkid:' + kid, '', '', '', '', '2024-04-01',
            ))
        with r.connection(self.path) as c:
            c.executemany(
                'INSERT INTO wearers(customer_id,employee_code,name,site_id,department,status,'
                'left_date,notes,created_at,updated_at,external_key,staff_code,barcode_color,'
                'name_color,name_label,service_start_date) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                stored,
            )
            c.commit()
        customers = [dict(顧客コード='OLD1', 顧客名='札幌', 請求先コード='COMP-A', 削除フラグ='')]
        expected = {'total': total, 'changed': changed_count, 'same': same_count}
        for policy in ('skip', 'update'):
            plan, *_ = self.preview(contract_rows=contract, customer_rows=customers, existing_kid_policy=policy)
            self.assertEqual(plan['existing_kid_summary'], expected, policy)
            self.assertEqual(len(plan['existing_kid_rows']), changed_count + 200, policy)
            self.assertEqual(plan['existing_kid_overflow'], same_count - 200, policy)
            self.assertEqual(plan['existing_kid_rows'][0]['kid'], 'K0000', policy)
            self.assertTrue(plan['existing_kid_rows'][0]['changed'], policy)
            self.assertEqual(plan['existing_kid_rows'][0]['action'], policy, policy)
            self.assertEqual(
                plan['existing_kid_rows'][0]['changes'],
                [dict(field='部署', before='別部署', after='営業部')],
                policy,
            )
            # 変更ありは200件を超えても欠けない。K0200 は201件目の変更あり。
            kept = plan['existing_kid_rows'][200]
            self.assertEqual(kept['kid'], 'K0200', policy)
            self.assertTrue(kept['changed'], policy)
            same = plan['existing_kid_rows'][changed_count]
            self.assertEqual(same['kid'], 'K%04d' % changed_count, policy)
            self.assertFalse(same['changed'], policy)
            self.assertEqual(same['changes'], [], policy)
            self.assertEqual(same['action'], 'skip', policy)
            shown = {row['kid'] for row in plan['existing_kid_rows']}
            self.assertNotIn('K%04d' % (total - 1), shown, policy)
            self.assertTrue(all(
                row['action'] == 'skip' for row in plan['existing_kid_rows'] if not row['changed']
            ), policy)
            if policy == 'skip':
                self.assertEqual(plan['counts']['skip_existing_kid'], total)
                self.assertEqual(plan['counts']['import_update'], 0)
            else:
                self.assertEqual(plan['counts']['skip_existing_kid'], same_count)
                self.assertEqual(plan['counts']['import_update'], changed_count)

    def test_existing_kid_actions_update_one_changed_row_and_skip_the_other(self):
        rows = [
            dict(KID='KU1', 顧客コード='OLD1', 契約区分='P', 部署名='営業部',
                 個人コード='1601甲', 個人名='甲', レンタル開始日='2024-04-01'),
            dict(KID='KU2', 顧客コード='OLD1', 契約区分='P', 部署名='営業部',
                 個人コード='1602乙', 個人名='乙', レンタル開始日='2024-04-01'),
            dict(KID='KSAME', 顧客コード='OLD1', 契約区分='P', 部署名='営業部',
                 個人コード='1603丙', 個人名='丙', レンタル開始日='2024-04-01'),
        ]
        customers = [dict(顧客コード='OLD1', 顧客名='札幌', 請求先コード='COMP-A', 削除フラグ='')]
        plan, _c, _m, body = self.preview(contract_rows=rows, customer_rows=customers)
        self._apply_plan(plan, body)
        changed_rows = [
            dict(rows[0], 部署名='総務部'),
            dict(rows[1], 部署名='品質部'),
            rows[2],
        ]
        actions = {'KU1': 'update', 'KU2': 'skip', 'KSAME': 'update'}
        preview, _c, _m, again_body = self.preview(
            contract_rows=changed_rows, customer_rows=customers, existing_kid_actions=actions,
        )
        self.assertEqual(preview['counts']['import_new'], 0)
        self.assertEqual(preview['counts']['import_update'], 1)
        self.assertEqual(preview['counts']['skip_existing_kid'], 2)
        self.assertEqual([row['kid'] for row in preview['existing_kid_rows']], ['KU1', 'KU2', 'KSAME'])
        by_kid = {row['kid']: row for row in preview['existing_kid_rows']}
        self.assertTrue(by_kid['KU1']['changed'])
        self.assertEqual(by_kid['KU1']['action'], 'update')
        self.assertEqual(by_kid['KU1']['changes'], [dict(field='部署', before='営業部', after='総務部')])
        self.assertTrue(by_kid['KU2']['changed'])
        self.assertEqual(by_kid['KU2']['action'], 'skip')
        self.assertFalse(by_kid['KSAME']['changed'])
        self.assertEqual(by_kid['KSAME']['action'], 'skip')
        # 方針が更新でも、行の指定と変更なしが勝つ。
        overridden, *_ = self.preview(
            contract_rows=changed_rows, customer_rows=customers,
            existing_kid_policy='update', existing_kid_actions=actions,
        )
        self.assertEqual(overridden['counts']['import_update'], 1)
        self.assertEqual(overridden['counts']['skip_existing_kid'], 2)
        with self.assertRaises(ValueError) as bad_preview:
            self.preview(contract_rows=changed_rows, customer_rows=customers, existing_kid_actions={'KU1': 'merge'})
        self.assertIn('既存KID', str(bad_preview.exception))
        with self.assertRaises(ValueError) as bad_apply:
            legacy.apply(
                self.path, self.data, self.owner,
                dict(
                    again_body, confirm=True, file_hash=preview['file_hash'],
                    customer_file_hash=preview['customer_file_hash'],
                    site_map=preview['site_map'], existing_kid_actions=['update'],
                    expected=dict(import_new=0, import_update=1, errors=0),
                ),
                backup_dir=self.backup, org=self.org,
            )
        self.assertIn('既存KID', str(bad_apply.exception))
        before = {w['external_key']: w['department'] for w in r.get(self.path, self.data, dict(entity='wearers'))['rows']}
        self.assertEqual(before, {'oldkid:KU1': '営業部', 'oldkid:KU2': '営業部', 'oldkid:KSAME': '営業部'})
        result = legacy.apply(
            self.path, self.data, self.owner,
            dict(
                again_body, confirm=True, file_hash=preview['file_hash'],
                customer_file_hash=preview['customer_file_hash'],
                site_map=preview['site_map'], existing_kid_actions=actions,
                expected=dict(import_new=0, import_update=1, errors=0),
            ),
            backup_dir=self.backup, org=self.org,
        )
        self.assertEqual(result['saved'], 1)
        after = {w['external_key']: w['department'] for w in r.get(self.path, self.data, dict(entity='wearers'))['rows']}
        self.assertEqual(after['oldkid:KU1'], '総務部')
        self.assertEqual(after['oldkid:KU2'], '営業部')
        self.assertEqual(after['oldkid:KSAME'], '営業部')

    def test_department_source_ui_syntax_and_jsdom(self):
        import py_compile
        import subprocess
        root = Path(__file__).resolve().parents[1]
        py_compile.compile(str(root / 'rental_management' / 'legacy_import.py'), doraise=True)
        html = (root / 'rental_management' / 'index.html').read_text(encoding='utf-8')
        app = (root / 'rental_management' / 'app.js').read_text(encoding='utf-8')
        self.assertNotIn('name="legacy-department-source"', html)
        self.assertNotIn('legacy-dept-source', html)
        self.assertIn('/rental/app.js?v=20261231_import_contract_changes', html)
        self.assertIn('/rental/style.css?v=20261231_import_contract_changes', html)
        self.assertIn('/org-diagram-height.js?v=20261212_idcode_pick_target', html)
        self.assertNotIn('legacyDepartmentSource', app)
        self.assertNotIn('department_source:', app)
        self.assertIn('部署：', app)
        self.assertIn('部署なし', app)
        self.assertIn('department_names', app)
        wearer = html.split('id="legacy-import"', 1)[1].split('id="idcode-import-file"', 1)[0]
        self.assertNotIn('id="legacy-kid-policy"', wearer)
        self.assertNotIn('同じKIDが既にあるとき', wearer)
        self.assertLess(wearer.index('id="legacy-import-preview"'), wearer.index('id="legacy-employee-code-mode"'))
        self.assertLess(wearer.index('id="legacy-employee-code-mode"'), wearer.index('id="legacy-import-result"'))
        self.assertIn('個人コードから取り出す', wearer)
        self.assertIn('取り込まない（空欄にする）', wearer)
        self.assertNotIn('id="legacy-kid-policy"', app)
        self.assertNotIn('id="legacy-employee-code-mode"', app)
        self.assertIn('existing_kid_actions', app)
        self.assertIn('employee_code_mode:', app)
        check = subprocess.run(['node', '--check', str(root / 'rental_management' / 'app.js')], capture_output=True, text=True)
        self.assertEqual(check.returncode, 0, check.stderr)
        probe = subprocess.run(['node', '-e', "require('jsdom')"], cwd=root, capture_output=True, text=True)
        if probe.returncode != 0:
            install = subprocess.run(['npm', 'install', '--no-save', 'jsdom@24'], cwd=root, capture_output=True, text=True)
            self.assertEqual(install.returncode, 0, install.stdout + install.stderr)
        dom = subprocess.run(
            ['node', str(root / 'tests' / 'test_rental_legacy_dept_source_dom.js')],
            cwd=root, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(dom.returncode, 0, dom.stdout + dom.stderr)
        self.assertIn('ok', dom.stdout)


class LegacyImportHTTPTest(unittest.TestCase):
    def setUp(self):
        import test_web_request_settings as fixtures
        import server
        import rental_management
        import threading
        from http.server import ThreadingHTTPServer
        from urllib.request import Request, urlopen
        from urllib.error import HTTPError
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
        self.assertFalse(body.get('canImport'))
        code, body = self.request('/api/rental/catalog', 'sales', manage=1)
        self.assertEqual(code, 200)
        self.assertFalse(body.get('canImport'))
        blob = _xlsx([dict(KID='K1', 顧客コード='C001', 契約区分='P', 部署名='x', 個人コード='1A', 個人名='A', レンタル開始日='2024-01-01')])
        code, _ = self.request('/api/rental/legacy_import_preview', 'sales', dict(file=_b64(blob), filename='d.xlsx'))
        self.assertEqual(code, 403)
        code, body = self.request('/api/rental/legacy_import_preview', 'sales', dict(file=_b64(blob), filename='d.xlsx'), manage=1)
        self.assertEqual(code, 403)
        self.assertIn('主管理者', body.get('error', ''))

    def test_invalid_department_source_is_400(self):
        code, body = self.request('/api/rental/legacy_import_preview', 'owner', dict(department_source='branch'))
        self.assertEqual(code, 400, body)
        self.assertIn('顧客マスタ', body.get('error', ''))
        self.assertNotIn('部署の取り込み元', body.get('error', ''))
        code, body = self.request(
            '/api/rental/legacy_import', 'owner', dict(department_source='branch', confirm=True),
        )
        self.assertEqual(code, 400, body)
        self.assertIn('顧客マスタ', body.get('error', ''))
        self.assertNotIn('部署の取り込み元', body.get('error', ''))

    def test_department_import_forbidden_and_contract_only(self):
        code, body = self.request('/api/rental/legacy_department_import_preview', 'sales', {})
        self.assertEqual(code, 403, body)
        self.assertIn('旧データ', body.get('error', ''))
        code, body = self.request('/api/rental/legacy_department_import', 'sales', dict(confirm=True))
        self.assertEqual(code, 403, body)
        blob = _xlsx([dict(顧客コード='C1', 部署名='営業部')], headers=['顧客コード', '部署名'])
        code, body = self.request(
            '/api/rental/legacy_department_import_preview', 'owner',
            dict(file=_b64(blob), filename='contract.xlsx'),
        )
        self.assertEqual(code, 400, body)
        self.assertIn('顧客マスタ', body.get('error', ''))
        code, body = self.request(
            '/api/rental/legacy_department_import', 'owner',
            dict(file=_b64(blob), filename='contract.xlsx', confirm=True),
        )
        self.assertEqual(code, 400, body)
        self.assertIn('顧客マスタ', body.get('error', ''))

    def test_invalid_department_excluded_is_400(self):
        code, body = self.request(
            '/api/rental/legacy_department_import', 'owner',
            dict(confirm=True, excluded='nope'),
        )
        self.assertEqual(code, 400, body)
        self.assertIn('外す行', body.get('error', ''))
        code, body = self.request(
            '/api/rental/legacy_department_import', 'owner',
            dict(confirm=True, excluded=[1, 'x']),
        )
        self.assertEqual(code, 400, body)
        self.assertIn('外す行', body.get('error', ''))
        code, body = self.request(
            '/api/rental/legacy_department_import', 'owner',
            dict(confirm=True, excluded=['k'] * 5001),
        )
        self.assertEqual(code, 400, body)
        self.assertIn('5000', body.get('error', ''))
        code, body = self.request(
            '/api/rental/legacy_department_import', 'sales',
            dict(confirm=True, excluded=['k']),
        )
        self.assertEqual(code, 403, body)

    def test_department_import_customer_only_route(self):
        blob = _cust([dict(顧客コード='C1', 顧客名='札幌店 営業部', 請求先コード='', 削除フラグ='')])
        code, body = self.request(
            '/api/rental/legacy_department_import_preview', 'owner',
            dict(customer_file=_b64(blob), customer_filename='customer.xlsx'),
        )
        self.assertEqual(code, 200, body)
        self.assertEqual(body.get('department_source'), 'customer_name')
        self.assertIn('customer_file_hash', body)
        self.assertIn('versions', body)

    def test_asset_version_marker(self):
        html = (Path(__file__).resolve().parents[1] / 'rental_management/index.html').read_text(encoding='utf-8')
        self.assertIn('20261212_idcode_pick_target', html)
        self.assertIn('legacy-customer-file', html)


class LooseSiteMatchTest(unittest.TestCase):
    def customers(self):
        return [
            dict(id=1, name='会社A', customerCode='COMP-A'),
            dict(id=2, name='会社B', customerCode='COMP-B'),
        ]

    def org(self, sites):
        nodes = [
            dict(id='co1', kind='company', name='会社A', customer_id=1, parent_id=None),
            dict(id='co2', kind='company', name='会社B', customer_id=2, parent_id=None),
        ]
        for site in sites:
            node = dict(site)
            node.setdefault('kind', 'site')
            node.setdefault('customer_id', 1)
            node.setdefault('parent_id', 'co1' if node['customer_id'] == 1 else 'co2')
            node.setdefault('office_code', '')
            nodes.append(node)
        return dict(nodes=nodes)

    def match(self, old_code, name, sites, billing='', *, master=True):
        org = self.org(sites)
        pool = [node for node in org['nodes'] if node['kind'] == 'site']
        row = dict(name=name, billing=billing) if master else None
        return legacy.auto_match_site(
            old_code, row, pool, legacy._company_of_builder(org), self.customers(),
            {old_code: row} if row else {},
        )

    def test_loose_code_keeps_letters_and_strips_leading_zeros(self):
        self.assertEqual(legacy._loose_code('1234店'), '1234')
        self.assertEqual(legacy._loose_code('01234'), '1234')
        self.assertEqual(legacy._loose_code('A-12 支店'), 'a12')
        self.assertEqual(legacy._loose_code('店'), '')
        self.assertEqual(legacy._loose_code('000'), '0')
        self.assertEqual(legacy._loose_code('１２３４店'), '1234')
        self.assertEqual(legacy._loose_code('1234.0'), '1234')

    def test_loose_name_drops_company_marks_and_shop_suffix(self):
        self.assertEqual(legacy._loose_name('株式会社テスト 札幌店'), 'テスト札幌')
        self.assertEqual(legacy._loose_name('テスト札幌'), 'テスト札幌')
        self.assertEqual(legacy._loose_name('(株)テスト支店'), 'テスト')
        self.assertEqual(legacy._loose_name('㈱テスト営業所'), 'テスト')
        self.assertEqual(legacy._loose_name('有明店'), '有明')
        self.assertEqual(legacy._loose_name('店'), '')

    def test_store_name_wins_over_fuzzy_code(self):
        node, source, similar = self.match('1234', '札幌店', [
            dict(id='named', name='札幌店', customer_id=1, office_code=''),
            dict(id='coded', name='別拠点', customer_id=1, office_code='1234店'),
        ])
        self.assertEqual((node['id'], source, similar), ('named', 'auto_name', []))
        node, source, similar = self.match('1234', '札幌店', [
            dict(id='named', name='札幌店', customer_id=1, office_code='1234店'),
            dict(id='other', name='函館店', customer_id=1, office_code='01234'),
        ])
        self.assertEqual((node['id'], source, similar), ('named', 'auto_name', []))

    def test_fuzzy_code_runs_only_after_name_misses(self):
        node, source, similar = self.match('1234', '無関係な名前ZZZ', [
            dict(id='s1', name='番号店', customer_id=1, office_code='1234店'),
        ])
        self.assertEqual((node['id'], source, similar), ('s1', 'auto_code_fuzzy', []))
        node, source, similar = self.match('1234', '無関係な名前ZZZ', [
            dict(id='s1', name='番号店', customer_id=1, office_code='1234店'),
            dict(id='s2', name='別の店', customer_id=1, office_code='01234'),
        ])
        self.assertIsNone(node)
        self.assertEqual(source, 'ambiguous')
        self.assertEqual(similar, ['番号店', '別の店'])
        node, source, similar = self.match('1234', '', [
            dict(id='s1', name='番号店', customer_id=1, office_code='1234店'),
        ], master=False)
        self.assertEqual((node['id'], source, similar), ('s1', 'auto_code_fuzzy', []))
        node, source, similar = self.match('9999', '', [
            dict(id='s1', name='番号店', customer_id=1, office_code='1234店'),
        ], master=False)
        self.assertEqual((node, source, similar), (None, 'no_master', []))

    def test_exact_code_wins_before_fuzzy(self):
        node, source, similar = self.match('1234', '別名でもよい', [
            dict(id='exact', name='番号店', customer_id=1, office_code='1234'),
            dict(id='fuzzy', name='別の店', customer_id=1, office_code='1234店'),
        ])
        self.assertEqual((node['id'], source, similar), ('exact', 'auto_code', []))

    def test_fuzzy_name_needs_a_clear_best(self):
        node, source, _similar = self.match('N1', '株式会社テスト 札幌店', [
            dict(id='s1', name='テスト札幌', customer_id=1, office_code='X1'),
            dict(id='far', name='函館店', customer_id=1, office_code='X2'),
        ])
        self.assertEqual((node['id'], source), ('s1', 'auto_name_fuzzy'))
        store = legacy._loose_name('株式会社テスト 札幌店')
        near = legacy._loose_name('テスト札幌')
        close = legacy._loose_name('テスト札幌北')
        import difflib
        best = difflib.SequenceMatcher(None, store, near).ratio()
        second = difflib.SequenceMatcher(None, store, close).ratio()
        self.assertGreaterEqual(best, 0.85)
        self.assertGreaterEqual(second, 0.85)
        self.assertLess(best - second, 0.10)
        node, source, similar = self.match('N1', '株式会社テスト 札幌店', [
            dict(id='s1', name='テスト札幌', customer_id=1, office_code='X1'),
            dict(id='s2', name='テスト札幌北', customer_id=1, office_code='X2'),
        ])
        self.assertIsNone(node)
        self.assertEqual(source, 'none')
        self.assertLessEqual(len(similar), 5)

    def test_fuzzy_name_stays_inside_billing_company(self):
        node, source, _similar = self.match('N1', '株式会社テスト 札幌店', [
            dict(id='a', name='テスト札幌', customer_id=1, office_code='X1'),
            dict(id='b', name='テスト札幌', customer_id=2, office_code='X2'),
        ], billing='COMP-A')
        self.assertEqual((node['id'], source), ('a', 'auto_name_fuzzy'))

    def test_short_loose_name_is_not_used(self):
        sites = [dict(id='s1', name='A店', customer_id=1, office_code='X1')]
        self.assertIsNone(legacy._name_fuzzy_site('A', sites, dict(name='A', billing=''), self.customers(), {}))
        self.assertEqual(legacy._loose_name('A'), 'a')

    def test_ambiguous_fuzzy_code_lists_at_most_five(self):
        sites = [
            dict(id='s%d' % i, name='店%d' % i, customer_id=1, office_code='1234店')
            for i in range(6)
        ]
        node, source, similar = self.match('1234', '無関係な名前ZZZ', sites)
        self.assertIsNone(node)
        self.assertEqual(source, 'ambiguous')
        self.assertEqual(len(similar), 5)

    def test_memory_and_manual_still_win(self):
        org = self.org([
            dict(id='remembered', name='記憶店', customer_id=1, office_code=''),
            dict(id='fuzzy', name='番号店', customer_id=1, office_code='1234店'),
        ])
        master = dict(by_code={'1234': dict(name='無関係な名前ZZZ', billing='')}, conflict_codes=[])
        remembered = {'1234': dict(customer_id=1, site_id='remembered')}
        result, _sites = legacy.resolve_assignments(['1234'], master, org, self.customers(), remembered)
        self.assertEqual(result['1234']['source'], 'memory')
        self.assertEqual(result['1234']['site_id'], 'remembered')
        manual, _sites = legacy.resolve_assignments(
            ['1234'], master, org, self.customers(), {},
            site_map={'1234': dict(customer_id=1, site_id='remembered')},
        )
        self.assertEqual(manual['1234']['source'], 'manual')
        self.assertEqual(manual['1234']['site_id'], 'remembered')


class LegacyCreateSiteDeptTest(LegacyImportTest):
    """未登録の拠点・部署を、プレビューの指定どおり取り込みと同時に作る。"""

    def setUp(self):
        super().setUp()
        import web_requests as w
        stock_root = Path(__file__).resolve().parents[1] / 'stock-desk'
        if str(stock_root) not in sys.path:
            sys.path.append(str(stock_root))
        import stock
        self.stock = stock
        self.desk = sqlite3.connect(Path(self.temp.name) / 'desk.sqlite3')
        self.desk.row_factory = sqlite3.Row
        w.schema(self.desk)
        self.desk.execute('CREATE TABLE IF NOT EXISTS customer_accounts(id INTEGER PRIMARY KEY)')
        payload = dict(
            nodes=self.org['nodes'],
            customer_scopes=[],
            staff_scopes=[],
            request_pages=[],
        )
        self.desk.execute(
            'UPDATE web_request_org_settings SET payload=?, version=1 WHERE id=1',
            (json.dumps(payload, ensure_ascii=False),),
        )
        self.desk.commit()
        self.org['version'] = 1
        self.stock_path = Path(self.temp.name) / 'stock.sqlite3'
        with self.stock.connect(self.stock_path) as connection:
            self.stock.initialize(connection)
            self.stock.save_customer(connection, dict(name='会社A', active=True))
            self.stock.save_customer(connection, dict(name='会社B', active=True))

    def tearDown(self):
        self.desk.close()
        super().tearDown()

    def preview_with(self, contract, customers, **extra):
        body = dict(
            file=_b64(_xlsx(contract)), filename='contract.xlsx',
            customer_file=_b64(_cust(customers)), customer_filename='customer.xlsx',
            **extra,
        )
        return legacy.preview(self.path, self.data, body, org=self.org, desk=self.desk), body

    def apply_plan(self, body, plan):
        return legacy.apply(
            self.path, self.data, self.owner,
            dict(
                body, confirm=True,
                file_hash=plan['file_hash'],
                customer_file_hash=plan['customer_file_hash'],
                site_map=plan['site_map'],
                versions=plan['versions'],
                existing_kid_policy='skip',
                expected=dict(
                    import_new=plan['counts']['import_new'],
                    import_update=plan['counts']['import_update'],
                    errors=plan['counts']['errors'],
                ),
            ),
            backup_dir=self.backup, org=self.org, desk=self.desk, stock_path=self.stock_path,
        )

    def org_nodes(self):
        import web_request_organizations as organizations
        return organizations.read(self.desk)['nodes']

    def library_names(self, customer_id):
        import web_request_department_registry as registry
        import web_requests as w
        lib = registry.library(self.desk, w.read_config(self.desk, customer_id))
        return [dep['name'] for dep in lib['draft']['departments']]

    def target_ids(self, node_id):
        row = self.desk.execute(
            'SELECT department_ids FROM web_request_department_targets WHERE node_id=?',
            (node_id,),
        ).fetchone()
        if row is None:
            return []
        return json.loads(row['department_ids'])

    def wearer(self, employee_code):
        with r.connection(self.path) as connection:
            row = connection.execute(
                'SELECT customer_id, site_id, department FROM wearers WHERE employee_code=?',
                (employee_code,),
            ).fetchone()
        return dict(row) if row else None

    def saved_site(self, old_code):
        with r.connection(self.path) as connection:
            row = connection.execute(
                'SELECT customer_id, site_id FROM legacy_import_customer_map WHERE old_code=?',
                (old_code,),
            ).fetchone()
        return dict(row) if row else None

    def snapshot(self):
        org = self.desk.execute(
            'SELECT version, payload FROM web_request_org_settings WHERE id=1'
        ).fetchone()
        with self.stock.connect(self.stock_path) as connection:
            customers = connection.execute('SELECT COUNT(*) FROM customers').fetchone()[0]
        return org['version'], org['payload'], customers

    def contract_row(self, kid, code, department, personal, name):
        return dict(
            KID=kid, 顧客コード=code, 契約区分='P', 部署名=department,
            個人コード=personal, 個人名=name, レンタル開始日='2024-04-01',
        )

    def test_new_site_under_existing_company_registers_site_department_and_wearer(self):
        contract = [self.contract_row('N1', 'NEW1', '総務', '1501帯広', '帯広')]
        customers = [dict(顧客コード='NEW1', 顧客名='帯広店', 請求先コード='', 削除フラグ='')]
        site_map = {'NEW1': dict(create='site', customer_id=1, site_name='帯広店', office_code='NEW1')}
        before = self.snapshot()
        plan, body = self.preview_with(contract, customers, site_map=site_map)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(plan['creates'], dict(companies=0, sites=1, departments=1))
        self.assertEqual(plan['counts']['import_new'], 1)
        self.assertEqual(plan['counts']['errors'], 0)
        self.assertEqual(plan['old_customers'][0]['source'], 'create_site')
        self.assertEqual(plan['site_map']['NEW1']['create'], 'site')
        self.assertEqual(plan['site_map']['NEW1']['site_name'], '帯広店')
        self.assertEqual(plan['site_map']['NEW1']['company_name'], '会社A')
        self.apply_plan(body, plan)
        site = next(node for node in self.org_nodes() if node['kind'] == 'site' and node['name'] == '帯広店')
        self.assertEqual(site['parent_id'], 'co1')
        self.assertEqual(site['customer_id'], 1)
        self.assertEqual(site['office_code'], 'NEW1')
        self.assertEqual(site['site_type'], '事業所')
        self.assertIn('総務', self.library_names(1))
        self.assertTrue(self.target_ids(site['id']))
        wearer = self.wearer('1501')
        self.assertEqual(wearer['customer_id'], 1)
        self.assertEqual(wearer['site_id'], site['id'])
        self.assertEqual(wearer['department'], '総務')
        self.assertEqual(self.saved_site('NEW1'), dict(customer_id=1, site_id=site['id']))

    def test_new_company_and_site_register_together(self):
        contract = [self.contract_row('NC', 'NEWC', '営業', '1601北見', '北見')]
        customers = [dict(顧客コード='NEWC', 顧客名='北見店', 請求先コード='', 削除フラグ='')]
        site_map = {
            'NEWC': dict(create='company', company_name='北見商事', site_name='北見店', office_code='NEWC'),
        }
        before = self.snapshot()
        plan, body = self.preview_with(contract, customers, site_map=site_map)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(plan['creates'], dict(companies=1, sites=1, departments=1))
        self.assertEqual(plan['old_customers'][0]['source'], 'create_company')
        self.assertEqual(plan['site_map']['NEWC']['company_name'], '北見商事')
        self.apply_plan(body, plan)
        nodes = self.org_nodes()
        company = next(node for node in nodes if node['kind'] == 'company' and node['name'] == '北見商事')
        site = next(node for node in nodes if node['kind'] == 'site' and node['name'] == '北見店')
        self.assertNotIn(company['customer_id'], (1, 2))
        self.assertEqual(site['parent_id'], company['id'])
        self.assertEqual(site['customer_id'], company['customer_id'])
        self.assertEqual(site['office_code'], 'NEWC')
        self.assertEqual(site['site_type'], '事業所')
        with self.stock.connect(self.stock_path) as connection:
            row = connection.execute('SELECT id FROM customers WHERE name=?', ('北見商事',)).fetchone()
        self.assertEqual(row['id'], company['customer_id'])
        self.assertEqual(self.library_names(company['customer_id']), ['営業'])
        self.assertTrue(self.target_ids(site['id']))
        wearer = self.wearer('1601')
        self.assertEqual(wearer['customer_id'], company['customer_id'])
        self.assertEqual(wearer['site_id'], site['id'])
        self.assertEqual(wearer['department'], '営業')
        self.assertEqual(
            self.saved_site('NEWC'),
            dict(customer_id=company['customer_id'], site_id=site['id']),
        )

    def test_fold_unregistered_department_into_existing_department(self):
        import web_requests as w
        kept = w.default_config()
        kept['departments'] = [dict(id='dep-sales', name='営業部', contracts=[])]
        self.desk.execute(
            'INSERT INTO web_request_department_library(customer_id,version,config) VALUES(1,1,?)',
            (json.dumps(kept, ensure_ascii=False),),
        )
        self.desk.execute(
            'INSERT INTO web_request_department_targets(node_id,customer_id,version,department_ids) VALUES(?,?,?,?)',
            ('site-sap', 1, 1, json.dumps(['dep-sales'])),
        )
        self.desk.commit()
        contract = [self.contract_row('NF', 'OLD1', '製造', '1701札幌', '札幌')]
        customers = [dict(顧客コード='OLD1', 顧客名='札幌店', 請求先コード='', 削除フラグ='')]
        site_map = {'OLD1': dict(customer_id=1, site_id='site-sap')}
        edited = [dict(site_id='site-sap', old_code='', original='製造', name='営業部')]
        plan, body = self.preview_with(
            contract, customers, site_map=site_map, department_names=edited,
        )
        self.assertEqual(plan['creates'], dict(companies=0, sites=0, departments=0))
        shown = plan['department_groups'][0]['rows'][0]
        self.assertEqual(shown['name'], '営業部')
        self.assertEqual(shown['status'], '割当済み')
        self.assertEqual(plan['department_groups'][0]['existing_departments'], ['営業部'])
        self.apply_plan(body, plan)
        self.assertEqual(self.library_names(1), ['営業部'])
        self.assertEqual(self.target_ids('site-sap'), ['dep-sales'])
        wearer = self.wearer('1701')
        self.assertEqual(wearer['site_id'], 'site-sap')
        self.assertEqual(wearer['department'], '営業部')
        self.assertEqual(self.saved_site('OLD1'), dict(customer_id=1, site_id='site-sap'))

    def test_preview_create_counts_dedupe_companies_sites_and_departments(self):
        import web_requests as w
        kept = w.default_config()
        kept['departments'] = [dict(id='dep-sales', name='営業部', contracts=[])]
        self.desk.execute(
            'INSERT INTO web_request_department_library(customer_id,version,config) VALUES(1,1,?)',
            (json.dumps(kept, ensure_ascii=False),),
        )
        self.desk.execute(
            'INSERT INTO web_request_department_targets(node_id,customer_id,version,department_ids) VALUES(?,?,?,?)',
            ('site-sap', 1, 1, json.dumps(['dep-sales'])),
        )
        self.desk.commit()
        rows = [
            ('A1', '帯広店', '総務', '1801帯', '帯一'),
            ('A7', '帯広店', '総務', '1807帯', '帯七'),
            ('A2', '北見店', '営業', '1802北', '北二'),
            ('A3', '北見店', '経理', '1803北', '北三'),
            ('A4', '網走店', '製造', '1804網', '網四'),
            ('A5', '札幌店', '品質', '1805札', '札五'),
            ('A6', '札幌店', '経理', '1806札', '札六'),
            ('SKIP', '対象外店', '総務', '1808外', '外八'),
        ]
        contract = [
            self.contract_row('K' + code, code, department, personal, name)
            for code, _store, department, personal, name in rows
        ]
        customers = [
            dict(顧客コード=code, 顧客名=store, 請求先コード='', 削除フラグ='')
            for code, store, _department, _personal, _name in rows
        ]
        site_map = {
            'A1': dict(create='site', customer_id=1, site_name='帯広店', office_code='A1'),
            'A7': dict(create='site', customer_id=1, site_name='帯広店', office_code='A1'),
            'A2': dict(create='company', company_name='北見商事', site_name='北見店', office_code='A2'),
            'A3': dict(create='company', company_name='北見商事', site_name='北見店', office_code='A2'),
            'A4': dict(create='company', company_name='北見商事', site_name='網走店', office_code='A4'),
            'A5': dict(customer_id=1, site_id='site-sap'),
            'A6': dict(customer_id=1, site_id='site-sap'),
            'SKIP': None,
        }
        edited = [dict(site_id='site-sap', old_code='', original='経理', name='営業部')]
        before = self.snapshot()
        plan, _body = self.preview_with(
            contract, customers, site_map=site_map, department_names=edited,
        )
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(plan['creates'], dict(companies=1, sites=3, departments=5))
        self.assertEqual(plan['counts']['import_new'], 7)
        self.assertEqual(plan['counts']['skip_unmapped_customer'], 1)
        by_code = {row['old_code']: row for row in plan['old_customers']}
        self.assertEqual(by_code['A1']['site_id'], by_code['A7']['site_id'])
        self.assertEqual(by_code['A2']['site_id'], by_code['A3']['site_id'])
        self.assertNotEqual(by_code['A2']['site_id'], by_code['A4']['site_id'])
        self.assertEqual(by_code['A2']['customer_id'], by_code['A4']['customer_id'])
        self.assertLess(by_code['A2']['customer_id'], 0)
        names = {
            (row['site_id'], item['name'], item['status'])
            for row in plan['department_groups']
            for item in row['rows']
        }
        self.assertIn((by_code['A2']['site_id'], '営業', '新規部署'), names)
        self.assertIn((by_code['A2']['site_id'], '経理', '新規部署'), names)
        self.assertIn(('site-sap', '営業部', '割当済み'), names)
        self.assertNotIn(('site-sap', '経理', '新規部署'), names)

    def desk_records(self):
        nodes = [
            (node['id'], node['kind'], node['name'], node.get('customer_id'))
            for node in self.org_nodes()
        ]
        libraries = [
            (row['customer_id'], row['config'])
            for row in self.desk.execute(
                'SELECT customer_id, config FROM web_request_department_library ORDER BY customer_id'
            )
        ]
        targets = [
            (row['node_id'], row['customer_id'], row['department_ids'])
            for row in self.desk.execute(
                'SELECT node_id, customer_id, department_ids FROM web_request_department_targets ORDER BY node_id'
            )
        ]
        with self.stock.connect(self.stock_path) as connection:
            customers = [
                row['name'] for row in connection.execute('SELECT name FROM customers ORDER BY id')
            ]
        with r.connection(self.path) as connection:
            wearers = connection.execute('SELECT COUNT(*) FROM wearers').fetchone()[0]
        return nodes, libraries, targets, customers, wearers

    def assert_wearer_failure_leaves_nothing(self, plan, body, employee_code, old_code):
        before = self.desk_records()
        with patch(
            'rental_management.legacy_import.rental.import_wearer_on_connection',
            side_effect=ValueError('着用者の書き込みに失敗しました'),
        ) as failed:
            with self.assertRaises(ValueError) as ctx:
                self.apply_plan(body, plan)
        self.assertIn('着用者の書き込みに失敗しました', str(ctx.exception))
        self.assertTrue(failed.called)
        self.assertEqual(self.desk_records(), before)
        self.assertIsNone(self.wearer(employee_code))
        self.assertIsNone(self.saved_site(old_code))

    def test_wearer_failure_drops_new_site_and_department(self):
        contract = [self.contract_row('NF1', 'FAIL1', '総務', '1901帯広', '帯広')]
        customers = [dict(顧客コード='FAIL1', 顧客名='帯広店', 請求先コード='', 削除フラグ='')]
        site_map = {'FAIL1': dict(create='site', customer_id=1, site_name='帯広店', office_code='FAIL1')}
        plan, body = self.preview_with(contract, customers, site_map=site_map)
        self.assertEqual(plan['creates'], dict(companies=0, sites=1, departments=1))
        self.assert_wearer_failure_leaves_nothing(plan, body, '1901', 'FAIL1')
        self.assertFalse(any(node['name'] == '帯広店' for node in self.org_nodes()))
        self.assertEqual(self.library_names(1), [])

    def test_wearer_failure_drops_new_company_site_and_department(self):
        contract = [self.contract_row('NF2', 'FAIL2', '営業', '1902北見', '北見')]
        customers = [dict(顧客コード='FAIL2', 顧客名='北見店', 請求先コード='', 削除フラグ='')]
        site_map = {
            'FAIL2': dict(create='company', company_name='北見商事', site_name='北見店', office_code='FAIL2'),
        }
        plan, body = self.preview_with(contract, customers, site_map=site_map)
        self.assertEqual(plan['creates'], dict(companies=1, sites=1, departments=1))
        self.assert_wearer_failure_leaves_nothing(plan, body, '1902', 'FAIL2')
        names = {node['name'] for node in self.org_nodes()}
        self.assertNotIn('北見商事', names)
        self.assertNotIn('北見店', names)
        with self.stock.connect(self.stock_path) as connection:
            row = connection.execute('SELECT id FROM customers WHERE name=?', ('北見商事',)).fetchone()
        self.assertIsNone(row)


if __name__ == '__main__':
    unittest.main()
