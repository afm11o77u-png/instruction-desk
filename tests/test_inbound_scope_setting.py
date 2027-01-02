"""顧客ごとの入荷の仕分け設定と、入荷画面での固定（ダミーデータのみ）。"""
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'stock-desk'))
sys.path.insert(0, str(ROOT))

import cleaning_sort
import rental_management
import web_request_organizations as organizations
import web_requests
import web_request_site_details as details
from rental_management import service as rental
import stock


class InboundScopeSettingTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.sort = self.root / 'cleaning_sort.sqlite3'
        self.rental = self.root / 'rental.sqlite3'
        self.stock = self.root / 'stock.sqlite3'
        self.desk = self.root / 'desk.sqlite3'
        cleaning_sort.initialize(self.sort)
        rental.initialize(self.rental)
        with sqlite3.connect(self.stock) as stock_db:
            stock_db.executescript("""
            CREATE TABLE customers(id INTEGER, name TEXT, active INTEGER, kana TEXT DEFAULT '', address TEXT DEFAULT '',
              phone TEXT DEFAULT '', contact TEXT DEFAULT '', created_at TEXT DEFAULT 't', updated_at TEXT DEFAULT 't', office_code TEXT DEFAULT '');
            CREATE TABLE products(id INTEGER, code TEXT, name TEXT, color TEXT, active INTEGER, merged_into_id INTEGER, category TEXT);
            CREATE TABLE product_sizes(id INTEGER, product_id INTEGER, label TEXT, sort_order INTEGER);
            CREATE TABLE customer_products(id INTEGER, customer_id INTEGER, product_id INTEGER, embroidery TEXT, active INTEGER);
            INSERT INTO customers(id, name, active) VALUES(1, '顧客A', 1);
            INSERT INTO customers(id, name, active) VALUES(2, '顧客B', 1);
            INSERT INTO products VALUES(1, 'A01', '白衣', '白', 1, NULL, '制服');
            INSERT INTO product_sizes VALUES(1, 1, 'M', 1);
            INSERT INTO customer_products VALUES(10, 1, 1, '', 1);
            """)
        with closing(stock.connect(self.stock)) as stock_db, stock_db:
            stock.ensure_customer_profile_columns(stock_db)
        self.desk_conn = sqlite3.connect(self.desk)
        self.desk_conn.row_factory = sqlite3.Row
        self.desk_conn.execute('CREATE TABLE users(id INTEGER,name TEXT,active INTEGER,role TEXT,manage INTEGER)')
        self.desk_conn.execute("INSERT INTO users VALUES(1,'検証者',1,'owner',0)")
        web_requests.schema(self.desk_conn)
        self.desk_conn.execute('CREATE TABLE IF NOT EXISTS customer_accounts(id INTEGER,customer_id INTEGER,active INTEGER,name TEXT,email TEXT)')
        self.desk_conn.execute(
            "UPDATE web_request_org_settings SET payload=? WHERE id=1",
            (json.dumps({
                'nodes': [
                    {'id': 'co1', 'kind': 'company', 'name': '顧客A', 'customer_id': 1, 'parent_id': None},
                    {'id': 'site1', 'kind': 'site', 'name': '札幌店', 'customer_id': 1, 'parent_id': 'co1'},
                    {'id': 'co2', 'kind': 'company', 'name': '顧客B', 'customer_id': 2, 'parent_id': None},
                ],
                'customer_scopes': [],
                'staff_scopes': [],
            }, ensure_ascii=False),),
        )
        self.desk_conn.commit()
        self.owner = dict(id=1, name='検証者', role='owner', manage=0, must_change=0)
        self.floor = dict(id=2, name='現場担当', role='floor', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='顧客A'), dict(id=2, name='顧客B')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='')],
            sites=[dict(id='site1', customer_id=1, name='札幌店')],
            presets=[],
        )

    def tearDown(self):
        self.desk_conn.close()
        self.temp.cleanup()

    def save_unit(self, barcode='UNIT001', department='営業', site_id='site1', employee_code='EMP01'):
        contract = rental.save(self.rental, self.data, self.owner, dict(
            entity='contract', customer_id=1, name='通常契約', kind='個人レンタル',
            start_date='2026-01-01', end_date='', active=True, service_type='レンタル',
            lines=[dict(customer_product_id=10, quantity=3)],
        ))['id']
        wearer = rental.save(self.rental, self.data, self.owner, dict(
            entity='wearer', customer_id=1, employee_code=employee_code, name='着用者A',
            status='在籍', contract_id=contract, site_id=site_id, department=department,
        ))['id']
        unit = rental.save(self.rental, self.data, self.owner, dict(
            entity='unit', customer_id=1, barcode=barcode, customer_product_id=10, size='M', status='待機',
        ))['id']
        rental.save(self.rental, self.data, self.owner, dict(
            entity='loan', action='issue', unit_id=unit, wearer_id=wearer, contract_id=contract, issued_date='2026-11-01',
        ))
        return barcode

    def set_scope(self, customer_id, level):
        payload = json.loads(self.desk_conn.execute('SELECT payload FROM web_request_org_settings WHERE id=1').fetchone()['payload'])
        for node in payload['nodes']:
            if node.get('kind') == 'company' and node.get('customer_id') == customer_id:
                if level:
                    node['inbound_scope_level'] = level
                else:
                    node.pop('inbound_scope_level', None)
        self.desk_conn.execute(
            'UPDATE web_request_org_settings SET payload=? WHERE id=1',
            (json.dumps(payload, ensure_ascii=False),),
        )
        self.desk_conn.commit()

    def record(self, barcode):
        return cleaning_sort.record(
            self.sort, self.rental, self.stock, self.desk_conn, self.floor, '入荷', barcode,
        )

    def test_existing_org_without_field_stays_unset(self):
        loaded = details.load(self.desk_conn, self.stock, 1)
        company = next(n for n in loaded['nodes'] if n['kind'] == 'company')
        self.assertNotIn('inbound_scope_level', company)
        selected = cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock, self.desk_conn)
        self.assertEqual(selected['inbound_scope_level'], 'customer')
        self.assertEqual(selected['inbound_scope_locked'], '')

    def test_company_save_and_org_validate_keep_inbound_scope(self):
        loaded = details.load(self.desk_conn, self.stock, 1)
        saved = details.save(self.desk_conn, self.stock, dict(
            action='save_site_details', customer_id=1, node_id='co1',
            orgVersion=loaded['orgVersion'], customerUpdatedAt=loaded['customerUpdatedAt'],
            customerCode=loaded['customer']['customerCode'],
            officialName='顧客A', kana='', postalCode='', address='',
            phone='', fax='', contact='', email='', memo='',
            inboundScopeLevel='site',
        ), self.owner, 1, web_requests.state(self.desk_conn, self.stock, self.owner))
        company = next(n for n in saved['nodes'] if n['kind'] == 'company')
        self.assertEqual(company.get('inbound_scope_level'), 'site')
        kept = organizations.validate(
            organizations.read(self.desk_conn),
            {1, 2},
            {1},
            set(),
        )
        self.assertEqual(next(n for n in kept['nodes'] if n['id'] == 'co1').get('inbound_scope_level'), 'site')
        cleared = details.save(self.desk_conn, self.stock, dict(
            action='save_site_details', customer_id=1, node_id='co1',
            orgVersion=saved['orgVersion'], customerUpdatedAt=saved['customerUpdatedAt'],
            customerCode=saved['customer']['customerCode'],
            officialName='顧客A', kana='', postalCode='', address='',
            phone='', fax='', contact='', email='', memo='',
            inboundScopeLevel='',
        ), self.owner, 1, web_requests.state(self.desk_conn, self.stock, self.owner))
        self.assertNotIn('inbound_scope_level', next(n for n in cleared['nodes'] if n['kind'] == 'company'))

    def test_company_without_sites_ignores_inbound_scope(self):
        loaded = details.load(self.desk_conn, self.stock, 2)
        saved = details.save(self.desk_conn, self.stock, dict(
            action='save_site_details', customer_id=2, node_id='co2',
            orgVersion=loaded['orgVersion'], customerUpdatedAt=loaded['customerUpdatedAt'],
            customerCode=loaded['customer']['customerCode'],
            officialName='顧客B', kana='', postalCode='', address='',
            phone='', fax='', contact='', email='', memo='',
            inboundScopeLevel='department',
        ), self.owner, 2, web_requests.state(self.desk_conn, self.stock, self.owner))
        company = next(n for n in saved['nodes'] if n['kind'] == 'company')
        self.assertNotIn('inbound_scope_level', company)
        selected = cleaning_sort.select_inbound_customer(self.sort, self.floor, 2, self.stock, self.desk_conn)
        self.assertEqual(selected['inbound_scope_level'], 'customer')
        self.assertEqual(selected['inbound_scope_locked'], '')

    def test_site_setting_locks_inbound_and_rejects_other_levels(self):
        barcode = self.save_unit()
        self.set_scope(1, 'site')
        selected = cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock, self.desk_conn)
        self.assertEqual(selected['inbound_scope_level'], 'site')
        self.assertEqual(selected['inbound_scope_locked'], 'site')
        recorded_without_pick = self.record(barcode)
        self.assertEqual(recorded_without_pick['scope_level'], 'site')
        cleaning_sort.cancel(self.sort, self.floor, recorded_without_pick['id'])
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock, self.desk_conn)
        cleaning_sort.select_inbound_site(self.sort, self.floor, 'site1', self.stock, self.desk_conn)
        with self.assertRaises(ValueError) as clear_site:
            cleaning_sort.clear_inbound_site(self.sort, self.floor, self.stock, self.desk_conn)
        self.assertEqual(str(clear_site.exception), cleaning_sort.LOCKED_INBOUND_SCOPE)
        with self.assertRaises(ValueError) as department:
            cleaning_sort.select_inbound_department(self.sort, self.floor, '営業', self.stock, self.desk_conn, self.rental)
        self.assertEqual(str(department.exception), cleaning_sort.LOCKED_INBOUND_SCOPE)
        recorded = self.record(barcode)
        self.assertEqual(recorded['scope_level'], 'site')
        self.assertEqual(recorded['inbound_scope_locked'], 'site')

    def test_department_setting_requires_department(self):
        barcode = self.save_unit()
        self.set_scope(1, 'department')
        selected = cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock, self.desk_conn)
        self.assertEqual(selected['inbound_scope_level'], 'department')
        cleaning_sort.select_inbound_site(self.sort, self.floor, 'site1', self.stock, self.desk_conn)
        state = cleaning_sort.inbound_customer_state(self.sort, self.floor, self.stock, self.desk_conn)
        self.assertEqual(state['inbound_scope_level'], 'department')
        recorded_without_department = self.record(barcode)
        self.assertEqual(recorded_without_department['scope_level'], 'department')
        cleaning_sort.cancel(self.sort, self.floor, recorded_without_department['id'])
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock, self.desk_conn)
        cleaning_sort.select_inbound_site(self.sort, self.floor, 'site1', self.stock, self.desk_conn)
        cleaning_sort.select_inbound_department(self.sort, self.floor, '営業', self.stock, self.desk_conn, self.rental)
        with self.assertRaises(ValueError) as clear_department:
            cleaning_sort.clear_inbound_department(self.sort, self.floor, self.stock, self.desk_conn)
        self.assertEqual(str(clear_department.exception), cleaning_sort.LOCKED_INBOUND_SCOPE)
        recorded = self.record(barcode)
        self.assertEqual(recorded['scope_level'], 'department')

    def test_barcode_first_uses_customer_setting(self):
        barcode = self.save_unit()
        self.set_scope(1, 'department')
        recorded = self.record(barcode)
        self.assertEqual(recorded['scope_level'], 'department')
        self.assertEqual(recorded['inbound_department'], '営業')
        self.assertEqual(recorded['inbound_scope_locked'], 'department')

    def test_existing_inbound_record_is_unchanged(self):
        barcode = self.save_unit()
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock, self.desk_conn)
        recorded = self.record(barcode)
        self.assertEqual(recorded['scope_level'], 'customer')
        self.set_scope(1, 'site')
        with sqlite3.connect(self.sort) as conn:
            row = conn.execute(
                "SELECT scope_level FROM records WHERE barcode=? AND direction='入荷' AND cancelled=0",
                (barcode,),
            ).fetchone()
        self.assertEqual(row[0], 'customer')
        duplicate = self.record(barcode)
        self.assertTrue(duplicate['duplicate'])
        with sqlite3.connect(self.sort) as conn:
            again = conn.execute(
                "SELECT scope_level FROM records WHERE barcode=? AND direction='入荷' AND cancelled=0",
                (barcode,),
            ).fetchone()
        self.assertEqual(again[0], 'customer')

    def test_department_setting_falls_back_when_item_has_no_department(self):
        barcode = self.save_unit(department='')
        self.set_scope(1, 'department')
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock, self.desk_conn)
        recorded = self.record(barcode)
        self.assertEqual(recorded['scope_level'], 'site')
        self.assertEqual(recorded['inbound_scope_locked'], 'department')

    def test_site_or_department_setting_falls_back_when_item_has_no_site(self):
        no_site = self.save_unit(barcode='UNITNOSITE', site_id='', department='', employee_code='EMP02')
        self.set_scope(1, 'site')
        cleaning_sort.select_inbound_customer(self.sort, self.floor, 1, self.stock, self.desk_conn)
        recorded = self.record(no_site)
        self.assertEqual(recorded['scope_level'], 'customer')
        cleaning_sort.cancel(self.sort, self.floor, recorded['id'])
        cleaning_sort.clear_inbound_customer(self.sort, self.floor)
        self.set_scope(1, 'department')
        recorded = self.record(no_site)
        self.assertEqual(recorded['scope_level'], 'customer')
        cleaning_sort.select_inbound_site(self.sort, self.floor, 'site1', self.stock, self.desk_conn)
        with_site = self.save_unit(barcode='UNITWITHSITE', employee_code='EMP03')
        with self.assertRaises(ValueError) as mismatch:
            self.record(no_site)
        self.assertEqual(str(mismatch.exception), cleaning_sort.RANGE_MISMATCH)
        site_recorded = self.record(with_site)
        self.assertEqual(site_recorded['scope_level'], 'department')


if __name__ == '__main__':
    unittest.main()
