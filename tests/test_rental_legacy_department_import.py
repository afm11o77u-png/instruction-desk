"""旧データから部署枠だけを追記マージする（ダミーデータのみ）。"""
import base64
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

import web_request_department_registry as registry
import web_requests as w
from rental_management import legacy_department_import as dept
from rental_management import service as rental
from rental_management.legacy_import import _compact_key


CUST_HEADERS = ['顧客コード', '顧客名', '請求先コード', '削除フラグ']
CONTRACT_HEADERS = ['顧客コード', '部署名', '削除フラグ', '退社フラグ']


def _xlsx(rows, sheet, headers):
    book = Workbook()
    ws = book.active
    ws.title = sheet
    ws.append(headers)
    for row in rows:
        ws.append([row.get(header, '') for header in headers])
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue()


def _b64(blob):
    return base64.b64encode(blob).decode()


def _customer_file(rows):
    return _b64(_xlsx(rows, 'dbo_M_顧客マスタ', CUST_HEADERS))


def _contract_file(rows):
    return _b64(_xlsx(rows, 'dbo_M_契約マスタ', CONTRACT_HEADERS))


def _contract(name='残す契約'):
    return dict(
        id='k1', name=name, kind='個人レンタル', default_qty=2, active=True,
        service_type='レンタル', uniforms=[],
    )


class DepartmentImportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.rental = root / 'rental.sqlite3'
        rental.initialize(self.rental)
        self.desk = sqlite3.connect(root / 'desk.sqlite3')
        self.desk.row_factory = sqlite3.Row
        self.desk.execute(
            "CREATE TABLE users(id INTEGER,name TEXT,active INTEGER,role TEXT,manage INTEGER)"
        )
        self.desk.execute("INSERT INTO users VALUES(1,'管理者',1,'owner',0),(2,'担当',1,'sales',0)")
        w.schema(self.desk)
        payload = dict(
            nodes=[
                dict(id='co1', parent_id=None, kind='company', name='会社A', customer_id=1),
                dict(id='site-sap', parent_id='co1', kind='site', name='札幌店', customer_id=1, office_code='S001'),
                dict(id='site-hak', parent_id='co1', kind='site', name='函館店', customer_id=1, office_code=''),
            ],
            customer_scopes=[], staff_scopes=[], request_pages=[],
        )
        self.desk.execute(
            'UPDATE web_request_org_settings SET payload=?, version=4 WHERE id=1',
            (json.dumps(payload, ensure_ascii=False),),
        )
        self.desk.commit()
        self.org = json.loads(json.dumps(payload))
        self.org['version'] = 4
        self.data = dict(
            customers=[dict(id=1, name='会社A', customerCode='COMP-A')],
            handles=[], products=[],
        )
        self.owner = dict(id=1, name='管理者', role='owner', manage=0)

    def tearDown(self):
        self.desk.close()
        self.tmp.cleanup()

    def preview(self, body):
        return dept.preview(self.desk, self.rental, self.data, body, org=self.org)

    def apply(self, body, plan):
        payload = dict(
            body, confirm=True, customer_file_hash=plan['customer_file_hash'],
            versions=plan['versions'], site_map=plan['site_map'],
        )
        if plan['department_source'] == 'column':
            payload['file_hash'] = plan['file_hash']
        return dept.apply(self.desk, self.rental, self.data, self.owner, payload, org=self.org)

    def library(self):
        return registry.library(self.desk, w.read_config(self.desk, 1))

    def names(self):
        return [dep['name'] for dep in self.library()['draft']['departments']]

    def target_ids(self, node_id):
        row = self.desk.execute(
            'SELECT version, department_ids FROM web_request_department_targets WHERE node_id=?',
            (node_id,),
        ).fetchone()
        if row is None:
            return None, []
        return row['version'], json.loads(row['department_ids'])

    def test_customer_name_merges_split_departments_and_skips_site_only(self):
        body = dict(
            customer_file=_customer_file([
                dict(顧客コード='A1', 顧客名='札幌店 営業部', 請求先コード='', 削除フラグ=''),
                dict(顧客コード='A2', 顧客名='札幌店　営業部', 請求先コード='', 削除フラグ=''),
                dict(顧客コード='A3', 顧客名='函館店', 請求先コード='', 削除フラグ=''),
                dict(顧客コード='A4', 顧客名='函館店 総務', 請求先コード='', 削除フラグ=''),
                dict(顧客コード='A5', 顧客名='函館店 精肉', 請求先コード='', 削除フラグ='1'),
            ]),
            customer_filename='customer.xlsx',
        )
        before = self.desk.execute(
            'SELECT config FROM web_request_department_library WHERE customer_id=1'
        ).fetchone()
        plan = self.preview(body)
        after = self.desk.execute(
            'SELECT config FROM web_request_department_library WHERE customer_id=1'
        ).fetchone()
        self.assertEqual(before, after)
        self.assertEqual(plan['department_source'], 'customer_name')
        self.assertEqual(plan['file_hash'], '')
        self.assertEqual(plan['counts']['skip_no_department'], 1)
        self.assertEqual(plan['counts']['added'], 2)
        self.assertEqual(plan['counts']['assigned'], 2)
        listed = {
            (row['site_name'], dep['name'], dep['status'])
            for row in plan['site_departments']
            for dep in row['departments']
        }
        self.assertEqual(listed, {
            ('札幌店', '営業部', '新規部署'),
            ('函館店', '総務', '新規部署'),
        })
        self.assertNotIn('精肉', json.dumps(plan['site_departments'], ensure_ascii=False))
        self.assertEqual(plan['unmapped'], [])
        result = self.apply(body, plan)
        self.assertEqual((result['added'], result['assigned']), (2, 2))
        saved = {dep['name']: dep for dep in self.library()['draft']['departments']}
        self.assertEqual(set(saved), {'営業部', '総務'})
        self.assertEqual(saved['営業部']['contracts'], [])
        self.assertEqual(saved['総務']['contracts'], [])
        _version, sapporo = self.target_ids('site-sap')
        _version, hakodate = self.target_ids('site-hak')
        self.assertEqual(sapporo, [saved['営業部']['id']])
        self.assertEqual(hakodate, [saved['総務']['id']])

    def test_column_uses_contract_department_and_keeps_retired_rows(self):
        body = dict(
            customer_file=_customer_file([
                dict(顧客コード='B1', 顧客名='札幌店', 請求先コード='', 削除フラグ=''),
                dict(顧客コード='B2', 顧客名='函館店', 請求先コード='', 削除フラグ=''),
            ]),
            customer_filename='customer.xlsx',
            file=_contract_file([
                dict(顧客コード='B1', 部署名='製造', 削除フラグ='', 退社フラグ=''),
                dict(顧客コード='B1', 部署名='', 削除フラグ='', 退社フラグ=''),
                dict(顧客コード='B1', 部署名='営業', 削除フラグ='', 退社フラグ='1'),
                dict(顧客コード='B1', 部署名='消す部署', 削除フラグ='1', 退社フラグ=''),
                dict(顧客コード='B2', 部署名='製造', 削除フラグ='', 退社フラグ='2'),
            ]),
            filename='contract.xlsx',
        )
        plan = self.preview(body)
        self.assertEqual(plan['department_source'], 'column')
        self.assertTrue(plan['file_hash'])
        self.assertEqual(plan['counts']['skip_no_department'], 1)
        self.assertEqual(plan['counts']['added'], 2)
        self.assertEqual(plan['counts']['assigned'], 3)
        listed = {
            (row['site_name'], dep['name'])
            for row in plan['site_departments']
            for dep in row['departments']
        }
        self.assertEqual(listed, {('札幌店', '製造'), ('札幌店', '営業'), ('函館店', '製造')})
        self.assertNotIn('消す部署', json.dumps(plan, ensure_ascii=False))
        result = self.apply(body, plan)
        self.assertEqual((result['added'], result['assigned']), (2, 3))
        saved = {dep['name']: dep['id'] for dep in self.library()['draft']['departments']}
        self.assertEqual(set(saved), {'製造', '営業'})
        _version, sapporo = self.target_ids('site-sap')
        _version, hakodate = self.target_ids('site-hak')
        self.assertEqual(set(sapporo), {saved['製造'], saved['営業']})
        self.assertEqual(hakodate, [saved['製造']])

    def test_is_year_month(self):
        year_months = (
            '2022.10',
            '2022.1',
            '2022/10',
            '2022-04',
            '2022年10月',
            '2022年10',
            '２０２２．１０',
            '２０２２／１０',
            '２０２２－０４',
            ' 2022.10 ',
            '　２０２２．１０　',
        )
        for text in year_months:
            with self.subTest(text=text):
                self.assertTrue(dept._is_year_month(text))
        others = (
            '2022.10 営業部',
            '営業部2022',
            '第2課',
            '2022',
            '13.10',
            '2022.13',
            '2022.10.01',
            '2022.10月',
            '2022.00',
            '1899.12',
            '2100.01',
        )
        for text in others:
            with self.subTest(text=text):
                self.assertFalse(dept._is_year_month(text))

    def test_is_numeric_only(self):
        numeric_only = (
            '2021,11',
            '2021, 11',
            '２０２１，１１',
            '2021、11',
            '2022.10',
            '2021・11',
            '12-3',
            '101',
            '(2021)',
        )
        for text in numeric_only:
            with self.subTest(text=text):
                self.assertTrue(dept._is_numeric_only(text))
        others = (
            '2021,11 営業部',
            '営業部2021',
            '第2課',
            '2F',
            'A-1',
            '2022年10月',
            '-',
            '・',
        )
        for text in others:
            with self.subTest(text=text):
                self.assertFalse(dept._is_numeric_only(text))
        self.assertTrue(dept._is_year_month('2022年10月'))

    def test_column_skips_year_month_department(self):
        body = dict(
            customer_file=_customer_file([
                dict(顧客コード='B1', 顧客名='札幌店', 請求先コード='', 削除フラグ=''),
                dict(顧客コード='B2', 顧客名='函館店', 請求先コード='', 削除フラグ=''),
            ]),
            customer_filename='customer.xlsx',
            file=_contract_file([
                dict(顧客コード='B1', 部署名='2022.10', 削除フラグ='', 退社フラグ=''),
                dict(顧客コード='B1', 部署名='営業', 削除フラグ='', 退社フラグ=''),
                dict(顧客コード='B2', 部署名='総務', 削除フラグ='', 退社フラグ=''),
            ]),
            filename='contract.xlsx',
        )
        plan = self.preview(body)
        self.assertEqual(plan['department_source'], 'column')
        self.assertEqual(plan['counts']['skip_no_department'], 1)
        listed = {
            (row['site_name'], dep['name'])
            for row in plan['site_departments']
            for dep in row['departments']
        }
        self.assertEqual(listed, {('札幌店', '営業'), ('函館店', '総務')})
        shown = json.dumps(
            dict(site_departments=plan['site_departments'], unmapped=plan['unmapped']),
            ensure_ascii=False,
        )
        self.assertNotIn('2022.10', shown)
        result = self.apply(body, plan)
        self.assertEqual(result['counts']['skip_no_department'], 1)
        self.assertEqual(set(self.names()), {'営業', '総務'})
        self.assertNotIn('2022.10', self.names())

    def test_column_skips_numeric_only_department(self):
        body = dict(
            customer_file=_customer_file([
                dict(顧客コード='B1', 顧客名='札幌店', 請求先コード='', 削除フラグ=''),
            ]),
            customer_filename='customer.xlsx',
            file=_contract_file([
                dict(顧客コード='B1', 部署名='2021,11', 削除フラグ='', 退社フラグ=''),
                dict(顧客コード='B1', 部署名='営業', 削除フラグ='', 退社フラグ=''),
            ]),
            filename='contract.xlsx',
        )
        plan = self.preview(body)
        self.assertEqual(plan['department_source'], 'column')
        self.assertEqual(plan['counts']['skip_no_department'], 1)
        listed = {
            (row['site_name'], dep['name'])
            for row in plan['site_departments']
            for dep in row['departments']
        }
        self.assertEqual(listed, {('札幌店', '営業')})
        shown = json.dumps(
            dict(site_departments=plan['site_departments'], unmapped=plan['unmapped']),
            ensure_ascii=False,
        )
        self.assertNotIn('2021,11', shown)
        result = self.apply(body, plan)
        self.assertEqual(result['counts']['skip_no_department'], 1)
        self.assertEqual(self.names(), ['営業'])
        self.assertNotIn('2021,11', self.names())

    def test_customer_name_skips_year_month_department(self):
        body = dict(
            customer_file=_customer_file([
                dict(顧客コード='A1', 顧客名='札幌店 2022.10', 請求先コード='', 削除フラグ=''),
                dict(顧客コード='A2', 顧客名='札幌店 営業部', 請求先コード='', 削除フラグ=''),
            ]),
            customer_filename='customer.xlsx',
        )
        plan = self.preview(body)
        self.assertEqual(plan['department_source'], 'customer_name')
        self.assertEqual(plan['counts']['skip_no_department'], 1)
        listed = {
            (row['site_name'], dep['name'])
            for row in plan['site_departments']
            for dep in row['departments']
        }
        self.assertEqual(listed, {('札幌店', '営業部')})
        shown = json.dumps(
            dict(site_departments=plan['site_departments'], unmapped=plan['unmapped']),
            ensure_ascii=False,
        )
        self.assertNotIn('2022.10', shown)
        result = self.apply(body, plan)
        self.assertEqual(self.names(), ['営業部'])

    def test_mixed_name_and_column_and_rejected_names(self):
        body = dict(
            customer_file=_customer_file([
                dict(顧客コード='A1', 顧客名='札幌店 営業部', 請求先コード='', 削除フラグ=''),
                dict(顧客コード='B1', 顧客名='札幌店', 請求先コード='', 削除フラグ=''),
                dict(顧客コード='C1', 顧客名='函館店 2022.10', 請求先コード='', 削除フラグ=''),
                dict(顧客コード='D1', 顧客名='函館店 999', 請求先コード='', 削除フラグ=''),
            ]),
            customer_filename='customer.xlsx',
            file=_contract_file([
                dict(顧客コード='A1', 部署名='製造', 削除フラグ='', 退社フラグ=''),
                dict(顧客コード='B1', 部署名='品質', 削除フラグ='', 退社フラグ=''),
                dict(顧客コード='B1', 部署名='総務', 削除フラグ='', 退社フラグ=''),
                dict(顧客コード='C1', 部署名='経理', 削除フラグ='', 退社フラグ=''),
                dict(顧客コード='D1', 部署名='2022.10', 削除フラグ='', 退社フラグ=''),
            ]),
            filename='contract.xlsx',
        )
        plan = self.preview(body)
        self.assertEqual(plan['department_source'], 'column')
        listed = {
            (row['site_name'], dep['name'], dep['source'])
            for row in plan['site_departments']
            for dep in row['departments']
        }
        self.assertEqual(listed, {
            ('札幌店', '営業部', '顧客名'),
            ('札幌店', '品質', '部署名列'),
            ('札幌店', '総務', '部署名列'),
            ('函館店', '経理', '部署名列'),
        })
        self.assertEqual(plan['counts']['skip_no_department'], 1)
        self.assertNotIn('2022.10', json.dumps(plan['site_departments'], ensure_ascii=False))
        self.assertNotIn('製造', json.dumps(plan['site_departments'], ensure_ascii=False))

    def test_renamed_department_registers_without_new_contracts_and_is_remembered(self):
        cfg = w.default_config()
        cfg['departments'] = [dict(id='dep-keep', name='残す部署', contracts=[_contract('残す契約')])]
        self.desk.execute(
            'INSERT INTO web_request_department_library(customer_id,version,config) VALUES(1,0,?)',
            (json.dumps(cfg, ensure_ascii=False),),
        )
        self.desk.commit()
        body = dict(
            customer_file=_customer_file([
                dict(顧客コード='B1', 顧客名='札幌店', 請求先コード='', 削除フラグ=''),
                dict(顧客コード='B2', 顧客名='函館店', 請求先コード='', 削除フラグ=''),
            ]),
            customer_filename='customer.xlsx',
            file=_contract_file([
                dict(顧客コード='B1', 部署名='品質', 削除フラグ='', 退社フラグ=''),
                dict(顧客コード='B2', 部署名='総務', 削除フラグ='', 退社フラグ=''),
            ]),
            filename='contract.xlsx',
        )
        edited = [
            dict(site_id='site-sap', old_code='', original='品質', name='品質保証'),
            dict(site_id='site-hak', old_code='', original='総務', name=''),
        ]
        plan = self.preview(dict(body, department_names=edited))
        shown = {
            (row['site_name'], dep['original']): dep
            for row in plan['site_departments']
            for dep in row['departments']
        }
        self.assertEqual(shown[('札幌店', '品質')]['name'], '品質保証')
        self.assertEqual(shown[('札幌店', '品質')]['status'], '新規部署')
        self.assertEqual(shown[('札幌店', '品質')]['item_key'], dept._item_key(1, 'site-sap', _compact_key('品質')))
        self.assertTrue(shown[('札幌店', '品質')]['editable'])
        self.assertEqual(shown[('函館店', '総務')]['name'], '')
        self.assertEqual(shown[('函館店', '総務')]['item_key'], dept._item_key(1, 'site-hak', _compact_key('総務')))
        result = self.apply(dict(body, department_names=edited), plan)
        self.assertEqual(result['added'], 1)
        saved = {dep['name']: dep for dep in self.library()['draft']['departments']}
        self.assertEqual(set(saved), {'残す部署', '品質保証'})
        kept_contracts = saved['残す部署']['contracts']
        self.assertEqual(len(kept_contracts), 1)
        self.assertEqual(kept_contracts[0]['id'], 'k1')
        self.assertEqual(kept_contracts[0]['name'], '残す契約')
        self.assertEqual(saved['品質保証']['contracts'], [])
        _version, sapporo = self.target_ids('site-sap')
        _version, hakodate = self.target_ids('site-hak')
        self.assertEqual(sapporo, [saved['品質保証']['id']])
        self.assertEqual(hakodate, [])
        remembered = self.preview(body)
        again = {
            (row['site_name'], dep['original']): dep['name']
            for row in remembered['site_departments']
            for dep in row['departments']
        }
        self.assertEqual(again[('札幌店', '品質')], '品質保証')
        self.assertEqual(again[('函館店', '総務')], '')

    def test_missing_only_name_is_registered(self):
        body = dict(
            customer_file=_customer_file([
                dict(顧客コード='B1', 顧客名='札幌店', 請求先コード='', 削除フラグ=''),
            ]),
            customer_filename='customer.xlsx',
        )
        empty = self.preview(body)
        self.assertEqual(empty['site_departments'], [])
        self.assertEqual(len(empty['missing_departments']), 1)
        self.assertEqual(empty['missing_departments'][0]['name'], '')
        self.assertTrue(empty['missing_departments'][0]['editable'])
        edited = [dict(site_id='site-sap', old_code='B1', original='', name='品質')]
        plan = self.preview(dict(body, department_names=edited))
        row = plan['missing_departments'][0]
        self.assertEqual(row['name'], '品質')
        self.assertEqual(row['status'], '新規部署')
        self.assertTrue(row['editable'])
        self.assertEqual(plan['counts']['added'], 1)
        result = self.apply(dict(body, department_names=edited), plan)
        self.assertEqual(result['added'], 1)
        saved = {dep['name']: dep for dep in self.library()['draft']['departments']}
        self.assertEqual(set(saved), {'品質'})
        self.assertEqual(saved['品質']['contracts'], [])
        _version, sapporo = self.target_ids('site-sap')
        self.assertEqual(sapporo, [saved['品質']['id']])

    def test_missing_name_already_assigned_is_display_only(self):
        cfg = w.default_config()
        cfg['departments'] = [dict(id='dep-exist', name='製造', contracts=[_contract('残す契約')])]
        self.desk.execute(
            'INSERT INTO web_request_department_library(customer_id,version,config) VALUES(1,4,?)',
            (json.dumps(cfg, ensure_ascii=False),),
        )
        self.desk.execute(
            'INSERT INTO web_request_department_targets(node_id,customer_id,version,department_ids) VALUES(?,?,?,?)',
            ('site-sap', 1, 2, json.dumps(['dep-exist'])),
        )
        self.desk.commit()
        body = dict(
            customer_file=_customer_file([
                dict(顧客コード='B1', 顧客名='札幌店', 請求先コード='', 削除フラグ=''),
            ]),
            customer_filename='customer.xlsx',
        )
        edited = [dict(site_id='site-sap', old_code='B1', original='', name='製造')]
        plan = self.preview(dict(body, department_names=edited))
        row = plan['missing_departments'][0]
        self.assertEqual(row['status'], '割当済み')
        self.assertFalse(row['editable'])
        self.assertEqual(plan['counts']['added'], 0)
        self.assertEqual(plan['counts']['assigned'], 0)
        before = self.names()
        result = self.apply(dict(body, department_names=edited), plan)
        self.assertEqual(result['added'], 0)
        self.assertEqual(self.names(), before)

    def test_contract_file_without_customer_master_is_rejected(self):
        body = dict(file=_contract_file([dict(顧客コード='B1', 部署名='製造', 削除フラグ='', 退社フラグ='')]), filename='c.xlsx')
        with self.assertRaises(ValueError) as preview_error:
            self.preview(body)
        self.assertIn('顧客マスタ', str(preview_error.exception))
        with self.assertRaises(ValueError) as apply_error:
            dept.apply(self.desk, self.rental, self.data, self.owner, dict(body, confirm=True), org=self.org)
        self.assertIn('顧客マスタ', str(apply_error.exception))

    def test_existing_contracts_assignments_and_spacing_are_kept(self):
        cfg = w.default_config()
        cfg['departments'] = [dict(id='dep-exist', name='製造', contracts=[_contract('残す契約')])]
        self.desk.execute(
            'INSERT INTO web_request_department_library(customer_id,version,config) VALUES(1,7,?)',
            (json.dumps(cfg, ensure_ascii=False),),
        )
        self.desk.execute(
            'INSERT INTO web_request_department_targets(node_id,customer_id,version,department_ids) VALUES(?,?,?,?)',
            ('site-sap', 1, 3, json.dumps(['dep-exist'])),
        )
        self.desk.commit()
        body = dict(
            customer_file=_customer_file([
                dict(顧客コード='P1', 顧客名='札幌店 製 造', 請求先コード='', 削除フラグ=''),
                dict(顧客コード='P2', 顧客名='札幌店 総務', 請求先コード='', 削除フラグ=''),
                dict(顧客コード='P3', 顧客名='函館店 製造', 請求先コード='', 削除フラグ=''),
            ]),
            customer_filename='customer.xlsx',
        )
        plan = self.preview(body)
        listed = {
            (row['site_name'], dep['name'], dep['status'])
            for row in plan['site_departments']
            for dep in row['departments']
        }
        self.assertEqual(listed, {
            ('札幌店', '製造', '割当済み'),
            ('札幌店', '総務', '新規部署'),
            ('函館店', '製造', '既存部署を拠点へ割当'),
        })
        self.assertEqual(plan['counts']['added'], 1)
        self.assertEqual(plan['counts']['assigned'], 2)
        self.apply(body, plan)
        saved = self.library()['draft']['departments']
        by_name = {dep['name']: dep for dep in saved}
        self.assertEqual([dep['name'] for dep in saved], ['製造', '総務'])
        self.assertEqual(by_name['製造']['id'], 'dep-exist')
        self.assertEqual(by_name['製造']['contracts'][0]['name'], '残す契約')
        self.assertEqual(by_name['製造']['contracts'][0]['default_qty'], 2)
        self.assertEqual(by_name['総務']['contracts'], [])
        _version, sapporo = self.target_ids('site-sap')
        _version, hakodate = self.target_ids('site-hak')
        self.assertEqual(sapporo[0], 'dep-exist')
        self.assertIn(by_name['総務']['id'], sapporo)
        self.assertEqual(hakodate, ['dep-exist'])

    def test_first_library_write_keeps_existing_contracts_and_targets(self):
        cfg = w.default_config()
        cfg['departments'] = [dict(id='dep-exist', name='製造', contracts=[_contract('残す契約')])]
        raw = json.dumps(cfg, ensure_ascii=False)
        self.desk.execute(
            'INSERT INTO web_request_customer_settings(customer_id,version,draft,publication,status) VALUES(1,3,?,NULL,?)',
            (raw, 'draft'),
        )
        self.desk.execute(
            'INSERT INTO web_request_department_targets(node_id,customer_id,version,department_ids) VALUES(?,?,?,?)',
            ('site-sap', 1, 4, json.dumps(['dep-exist'])),
        )
        self.desk.commit()
        self.assertIsNone(self.desk.execute(
            'SELECT 1 FROM web_request_department_library WHERE customer_id=1'
        ).fetchone())
        body = dict(
            customer_file=_customer_file([
                dict(顧客コード='F1', 顧客名='函館店 総務', 請求先コード='', 削除フラグ=''),
            ]),
            customer_filename='customer.xlsx',
        )
        plan = self.preview(body)
        self.assertEqual(plan['counts']['added'], 1)
        self.assertEqual(plan['versions']['1']['version'], 0)
        self.apply(body, plan)
        saved = self.library()['draft']['departments']
        by_name = {dep['name']: dep for dep in saved}
        self.assertEqual([dep['name'] for dep in saved], ['製造', '総務'])
        self.assertEqual(by_name['製造']['contracts'][0]['name'], '残す契約')
        self.assertEqual(by_name['製造']['contracts'][0]['id'], 'k1')
        self.assertEqual(by_name['総務']['contracts'], [])
        version, sapporo = self.target_ids('site-sap')
        _hak_version, hakodate = self.target_ids('site-hak')
        self.assertEqual(version, 4)
        self.assertEqual(sapporo, ['dep-exist'])
        self.assertEqual(hakodate, [by_name['総務']['id']])
        stored = self.desk.execute(
            'SELECT draft FROM web_request_customer_settings WHERE customer_id=1'
        ).fetchone()['draft']
        self.assertEqual(stored, raw)

    def test_name_length_and_department_cap(self):
        body = dict(
            customer_file=_customer_file([
                dict(顧客コード='L1', 顧客名='札幌店 ' + ('あ' * 81), 請求先コード='', 削除フラグ=''),
            ]),
            customer_filename='customer.xlsx',
        )
        with self.assertRaises(ValueError) as length_error:
            self.preview(body)
        self.assertIn('80', str(length_error.exception))
        cfg = w.default_config()
        cfg['departments'] = [dict(id='d%03d' % i, name='部署%03d' % i, contracts=[]) for i in range(100)]
        self.desk.execute(
            'INSERT INTO web_request_department_library(customer_id,version,config) VALUES(1,2,?)',
            (json.dumps(cfg, ensure_ascii=False),),
        )
        self.desk.commit()
        capped = dict(
            customer_file=_customer_file([
                dict(顧客コード='L2', 顧客名='札幌店 追加部署', 請求先コード='', 削除フラグ=''),
            ]),
            customer_filename='customer.xlsx',
        )
        with self.assertRaises(ValueError) as cap_error:
            self.preview(capped)
        self.assertIn('100', str(cap_error.exception))
        self.assertEqual(len(self.names()), 100)
        self.assertNotIn('追加部署', self.names())

    def test_stale_version_does_not_write(self):
        body = dict(
            customer_file=_customer_file([
                dict(顧客コード='V1', 顧客名='札幌店 営業部', 請求先コード='', 削除フラグ=''),
            ]),
            customer_filename='customer.xlsx',
        )
        plan = self.preview(body)
        cfg = w.default_config()
        self.desk.execute(
            'INSERT INTO web_request_department_library(customer_id,version,config) VALUES(1,9,?)',
            (json.dumps(cfg, ensure_ascii=False),),
        )
        self.desk.commit()
        with self.assertRaises(ValueError) as ctx:
            self.apply(body, plan)
        self.assertIn('更新', str(ctx.exception))
        self.assertEqual(self.names(), [])
        self.assertEqual(self.library()['version'], 9)

    def two_site_body(self):
        return dict(
            customer_file=_customer_file([
                dict(顧客コード='A1', 顧客名='札幌店 営業部', 請求先コード='', 削除フラグ=''),
                dict(顧客コード='A2', 顧客名='函館店 営業部', 請求先コード='', 削除フラグ=''),
                dict(顧客コード='A3', 顧客名='札幌店 総務', 請求先コード='', 削除フラグ=''),
                dict(顧客コード='A4', 顧客名='函館店', 請求先コード='', 削除フラグ=''),
            ]),
            customer_filename='customer.xlsx',
        )

    def indexed(self, plan):
        found = {}
        for row in plan['site_departments']:
            for dep in row['departments']:
                item_key = '%s|%s|%s' % (row['customer_id'], row['site_id'], _compact_key(dep['name']))
                self.assertEqual(dep.get('item_key'), item_key)
                found[(row['site_name'], dep['name'])] = dep
        return found

    def assert_all_two_sites(self, result):
        self.assertEqual((result['added'], result['assigned']), (2, 3))
        self.assertEqual(result['counts']['added'], 2)
        self.assertEqual(result['counts']['assigned'], 3)
        self.assertEqual(result['counts']['skip_no_department'], 1)
        saved = {dep['name']: dep['id'] for dep in self.library()['draft']['departments']}
        self.assertEqual(set(saved), {'営業部', '総務'})
        _version, sapporo = self.target_ids('site-sap')
        _version, hakodate = self.target_ids('site-hak')
        self.assertEqual(set(sapporo), {saved['営業部'], saved['総務']})
        self.assertEqual(hakodate, [saved['営業部']])

    def test_excluded_rows_are_skipped_and_unused_departments_are_not_created(self):
        body = self.two_site_body()
        plan = self.preview(body)
        keys = self.indexed(plan)
        self.assertEqual(plan['counts']['added'], 2)
        self.assertEqual(plan['counts']['assigned'], 3)
        result = self.apply(dict(body, excluded=[
            keys[('札幌店', '営業部')]['item_key'],
            keys[('函館店', '営業部')]['item_key'],
            keys[('函館店', '営業部')]['item_key'],
            'not-in-plan',
        ]), plan)
        self.assertEqual((result['added'], result['assigned']), (1, 1))
        self.assertEqual(result['counts']['added'], 1)
        self.assertEqual(result['counts']['assigned'], 1)
        self.assertEqual(result['counts']['skip_no_department'], 1)
        self.assertEqual(self.names(), ['総務'])
        saved = {dep['name']: dep for dep in self.library()['draft']['departments']}
        self.assertEqual(saved['総務']['contracts'], [])
        _version, sapporo = self.target_ids('site-sap')
        _version, hakodate = self.target_ids('site-hak')
        self.assertEqual(sapporo, [saved['総務']['id']])
        self.assertEqual(hakodate, [])

    def test_shared_new_department_stays_when_one_site_remains(self):
        body = self.two_site_body()
        plan = self.preview(body)
        keys = self.indexed(plan)
        result = self.apply(dict(body, excluded=[keys[('函館店', '営業部')]['item_key'], 'missing']), plan)
        self.assertEqual((result['added'], result['assigned']), (2, 2))
        self.assertEqual((result['counts']['added'], result['counts']['assigned']), (2, 2))
        saved = {dep['name']: dep['id'] for dep in self.library()['draft']['departments']}
        self.assertEqual(set(saved), {'営業部', '総務'})
        _version, sapporo = self.target_ids('site-sap')
        _version, hakodate = self.target_ids('site-hak')
        self.assertEqual(set(sapporo), {saved['営業部'], saved['総務']})
        self.assertEqual(hakodate, [])

    def test_excluded_does_not_remove_existing_department_or_assignment(self):
        cfg = w.default_config()
        cfg['departments'] = [dict(id='dep-exist', name='製造', contracts=[_contract('残す契約')])]
        self.desk.execute(
            'INSERT INTO web_request_department_library(customer_id,version,config) VALUES(1,7,?)',
            (json.dumps(cfg, ensure_ascii=False),),
        )
        self.desk.execute(
            'INSERT INTO web_request_department_targets(node_id,customer_id,version,department_ids) VALUES(?,?,?,?)',
            ('site-sap', 1, 3, json.dumps(['dep-exist'])),
        )
        self.desk.commit()
        body = dict(
            customer_file=_customer_file([
                dict(顧客コード='P1', 顧客名='札幌店 製 造', 請求先コード='', 削除フラグ=''),
                dict(顧客コード='P2', 顧客名='札幌店 総務', 請求先コード='', 削除フラグ=''),
                dict(顧客コード='P3', 顧客名='函館店 製造', 請求先コード='', 削除フラグ=''),
            ]),
            customer_filename='customer.xlsx',
        )
        plan = self.preview(body)
        keys = self.indexed(plan)
        self.assertEqual(keys[('札幌店', '製造')]['status'], '割当済み')
        self.assertEqual(keys[('函館店', '製造')]['status'], '既存部署を拠点へ割当')
        result = self.apply(dict(body, excluded=[
            keys[('函館店', '製造')]['item_key'],
            keys[('札幌店', '製造')]['item_key'],
            'nope',
        ]), plan)
        self.assertEqual((result['added'], result['assigned']), (1, 1))
        self.assertEqual((result['counts']['added'], result['counts']['assigned']), (1, 1))
        saved = self.library()['draft']['departments']
        by_name = {dep['name']: dep for dep in saved}
        self.assertEqual([dep['name'] for dep in saved], ['製造', '総務'])
        self.assertEqual(by_name['製造']['id'], 'dep-exist')
        self.assertEqual(by_name['製造']['contracts'][0]['name'], '残す契約')
        self.assertEqual(by_name['製造']['contracts'][0]['default_qty'], 2)
        self.assertEqual(by_name['総務']['contracts'], [])
        _version, sapporo = self.target_ids('site-sap')
        _version, hakodate = self.target_ids('site-hak')
        self.assertEqual(sapporo[0], 'dep-exist')
        self.assertEqual(sapporo, ['dep-exist', by_name['総務']['id']])
        self.assertEqual(hakodate, [])

    def test_excluding_every_row_writes_nothing(self):
        body = self.two_site_body()
        plan = self.preview(body)
        excluded = [dep['item_key'] for row in plan['site_departments'] for dep in row['departments']]
        excluded.append('unknown')
        result = self.apply(dict(body, excluded=excluded), plan)
        self.assertEqual((result['added'], result['assigned']), (0, 0))
        self.assertEqual((result['counts']['added'], result['counts']['assigned']), (0, 0))
        self.assertEqual(result['counts']['skip_no_department'], 1)
        self.assertEqual(self.names(), [])
        self.assertEqual(self.target_ids('site-sap')[1], [])
        self.assertEqual(self.target_ids('site-hak')[1], [])

    def test_omitted_and_empty_excluded_import_all_rows(self):
        body = self.two_site_body()
        plan = self.preview(body)
        self.assert_all_two_sites(self.apply(body, plan))

    def test_empty_excluded_imports_all_rows(self):
        body = self.two_site_body()
        plan = self.preview(body)
        self.assert_all_two_sites(self.apply(dict(body, excluded=[]), plan))

    def test_invalid_excluded_is_rejected(self):
        body = self.two_site_body()
        samples = (
            '1|site-sap|営業部',
            {'1|site-sap|営業部': True},
            None,
            1,
            True,
            [1],
            ['ok', None],
            ['ok', 1],
            ['k'] * (dept.EXCLUDED_LIMIT + 1),
        )
        for bad in samples:
            with self.subTest(bad=bad if not isinstance(bad, list) else 'list:%s' % len(bad)):
                with self.assertRaises(ValueError) as ctx:
                    dept.apply(
                        self.desk, self.rental, self.data, self.owner,
                        dict(body, confirm=True, excluded=bad), org=self.org,
                    )
                if isinstance(bad, list) and len(bad) > dept.EXCLUDED_LIMIT:
                    self.assertIn('5000', str(ctx.exception))
                else:
                    self.assertIn('外す行', str(ctx.exception))
        with self.assertRaises(ValueError) as confirm_error:
            dept.apply(
                self.desk, self.rental, self.data, self.owner,
                dict(body, excluded=[]), org=self.org,
            )
        self.assertIn('プレビュー', str(confirm_error.exception))
        self.assertEqual(self.names(), [])
        plan = self.preview(body)
        stale = dict(
            body, confirm=True, customer_file_hash='stale', versions=plan['versions'],
            site_map=plan['site_map'],
            excluded=[dep['item_key'] for row in plan['site_departments'] for dep in row['departments']],
        )
        with self.assertRaises(ValueError) as hash_error:
            dept.apply(self.desk, self.rental, self.data, self.owner, stale, org=self.org)
        self.assertIn('顧客マスタ', str(hash_error.exception))
        self.assertEqual(self.names(), [])
        kept = self.apply(dict(body, excluded=['missing'] * dept.EXCLUDED_LIMIT), plan)
        self.assert_all_two_sites(kept)

    def test_partial_exclusion_still_rejects_stale_version(self):
        body = self.two_site_body()
        plan = self.preview(body)
        keys = self.indexed(plan)
        cfg = w.default_config()
        self.desk.execute(
            'INSERT INTO web_request_department_library(customer_id,version,config) VALUES(1,9,?)',
            (json.dumps(cfg, ensure_ascii=False),),
        )
        self.desk.commit()
        with self.assertRaises(ValueError) as ctx:
            self.apply(dict(body, excluded=[keys[('函館店', '営業部')]['item_key']]), plan)
        self.assertIn('更新', str(ctx.exception))
        self.assertEqual(self.names(), [])
        self.assertEqual(self.library()['version'], 9)

    def test_fuzzy_match_is_stored_on_department_rows(self):
        self.org['nodes'].extend([
            dict(id='site-num', parent_id='co1', kind='site', name='番号店', customer_id=1, office_code='1234店'),
            dict(id='site-test', parent_id='co1', kind='site', name='テスト札幌', customer_id=1, office_code='ZZ9'),
        ])
        body = dict(
            customer_file=_customer_file([
                dict(顧客コード='1234', 顧客名='無関係な名前ZZZ', 請求先コード='', 削除フラグ=''),
                dict(顧客コード='NAME1', 顧客名='株式会社テスト札幌店', 請求先コード='', 削除フラグ=''),
                dict(顧客コード='SPACED', 顧客名='株式会社テスト 札幌店', 請求先コード='', 削除フラグ=''),
                dict(顧客コード='S001', 顧客名='別名でもよい', 請求先コード='', 削除フラグ=''),
                dict(顧客コード='QQ99', 顧客名='カカカカカ', 請求先コード='', 削除フラグ=''),
            ]),
            customer_filename='customer.xlsx',
            file=_contract_file([
                dict(顧客コード='1234', 部署名='製造', 削除フラグ='', 退社フラグ=''),
                dict(顧客コード='NAME1', 部署名='品質', 削除フラグ='', 退社フラグ=''),
                dict(顧客コード='SPACED', 部署名='品質', 削除フラグ='', 退社フラグ=''),
                dict(顧客コード='S001', 部署名='経理', 削除フラグ='', 退社フラグ=''),
                dict(顧客コード='QQ99', 部署名='庶務', 削除フラグ='', 退社フラグ=''),
            ]),
            filename='contract.xlsx',
        )
        plan = self.preview(body)
        found = {
            (row['site_name'], dep['name']): dep['match']
            for row in plan['site_departments']
            for dep in row['departments']
        }
        self.assertEqual(found[('番号店', '製造')], 'auto_code_fuzzy')
        self.assertEqual(found[('テスト札幌', '品質')], 'auto_name_fuzzy')
        self.assertEqual(found[('札幌店', '経理')], 'auto_code')
        names = [dep['name'] for row in plan['site_departments'] for dep in row['departments']]
        self.assertNotIn('庶務', names)
        unmapped = {row['old_code']: row for row in plan['unmapped']}
        self.assertEqual(set(unmapped), {'QQ99', 'SPACED'})
        self.assertEqual(unmapped['QQ99']['source'], 'none')
        self.assertEqual(unmapped['SPACED']['department'], '札幌店')
        self.assertEqual(unmapped['SPACED']['source'], 'none')

    def test_ui_syntax_and_jsdom(self):
        import py_compile
        import subprocess
        root = Path(__file__).resolve().parents[1]
        py_compile.compile(str(root / 'rental_management' / 'legacy_department_import.py'), doraise=True)
        py_compile.compile(str(root / 'server.py'), doraise=True)
        html = (root / 'rental_management' / 'index.html').read_text(encoding='utf-8')
        app = (root / 'rental_management' / 'app.js').read_text(encoding='utf-8')
        self.assertLess(html.index('id="legacy-dept-import"'), html.index('id="legacy-import-file"'))
        self.assertIn('id="legacy-dept-customer-file"', html)
        self.assertIn('id="legacy-dept-contract-file"', html)
        self.assertIn('id="legacy-dept-preview"', html)
        self.assertIn('/rental/app.js?v=20261220_idcode_size_keep_picker_card', html)
        self.assertIn('/rental/style.css?v=20261220_idcode_size_keep_picker_card', html)
        self.assertIn('/org-diagram-height.js?v=20261212_idcode_pick_target', html)
        self.assertIn('legacy_department_import_preview', app)
        self.assertIn('確認して部署を取り込む', app)
        check = subprocess.run(['node', '--check', str(root / 'rental_management' / 'app.js')], capture_output=True, text=True)
        self.assertEqual(check.returncode, 0, check.stderr)
        probe = subprocess.run(['node', '-e', "require('jsdom')"], cwd=root, capture_output=True, text=True)
        if probe.returncode != 0:
            install = subprocess.run(['npm', 'install', '--no-save', 'jsdom@24'], cwd=root, capture_output=True, text=True)
            self.assertEqual(install.returncode, 0, install.stdout + install.stderr)
        dom = subprocess.run(
            ['node', str(root / 'tests' / 'test_rental_legacy_department_import_dom.js')],
            cwd=root, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(dom.returncode, 0, dom.stdout + dom.stderr)
        self.assertIn('ok', dom.stdout)


if __name__ == '__main__':
    unittest.main()
