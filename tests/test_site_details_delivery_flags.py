"""④拠点の詳細の担当下請け先・納品書複写フラグ（ダミーデータのみ）。"""
from contextlib import closing
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]

import auth
import cleaning_sort
import server
import subcontractors
import web_request_organizations as organizations
import web_requests
from rental_management import service as rental

sys.path.append(str(ROOT / 'stock-desk'))
import stock  # noqa: E402

USERS = {
    'owner': dict(id=1, name='ダミー主管理者', role='owner', manage=0, must_change=0, factory_auth_code=''),
    'manager': dict(id=2, name='ダミー管理者', role='sales', manage=1, must_change=0, factory_auth_code=''),
    'sales': dict(id=3, name='ダミー担当', role='sales', manage=0, must_change=0, factory_auth_code=''),
    'fa': dict(id=4, name='ダミー工場A', role='floor', manage=0, must_change=0, factory_auth_code='FA'),
    'fb': dict(id=5, name='ダミー工場B', role='floor', manage=0, must_change=0, factory_auth_code='FB'),
}


for _key, _user in USERS.items():
    _user["login"] = _key + "@example.test"


class SiteDetailsDeliveryFlagsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.sort, self.rental, self.stock, self.desk = (root / n for n in ('sort.db', 'rental.db', 'stock.db', 'desk.db'))
        cleaning_sort.initialize(self.sort)
        rental.initialize(self.rental)
        with closing(sqlite3.connect(self.stock)) as s, s:
            s.executescript("""
            CREATE TABLE customers(id INTEGER, name TEXT, active INTEGER, kana TEXT DEFAULT '', address TEXT DEFAULT '',
              phone TEXT DEFAULT '', contact TEXT DEFAULT '', created_at TEXT DEFAULT 't', updated_at TEXT DEFAULT 't', office_code TEXT DEFAULT '');
            CREATE TABLE products(id INTEGER, code TEXT, name TEXT, color TEXT, active INTEGER, merged_into_id INTEGER, category TEXT);
            CREATE TABLE product_sizes(id INTEGER, product_id INTEGER, label TEXT, sort_order INTEGER);
            CREATE TABLE customer_products(id INTEGER, customer_id INTEGER, product_id INTEGER, embroidery TEXT, active INTEGER);
            INSERT INTO customers(id, name, active) VALUES(1, 'ダミー会社A', 1), (2, 'ダミー会社B', 1);
            INSERT INTO products VALUES(1, 'A01', '白衣', '白', 1, NULL, '制服');
            INSERT INTO product_sizes VALUES(1, 1, 'M', 1);
            INSERT INTO customer_products VALUES(10, 1, 1, '', 1), (20, 2, 1, '', 1);
            """)
        with closing(stock.connect(self.stock)) as s, s:
            stock.ensure_customer_profile_columns(s)
        self.c = sqlite3.connect(self.desk)
        self.c.row_factory = sqlite3.Row
        self.c.execute('CREATE TABLE history (id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL, at TEXT NOT NULL, action TEXT NOT NULL)')
        auth.schema(self.c)
        web_requests.schema(self.c)
        self.c.execute('CREATE TABLE IF NOT EXISTS customer_accounts(id INTEGER,customer_id INTEGER,active INTEGER,name TEXT,email TEXT)')
        for key in ('owner', 'manager', 'sales'):
            u = USERS[key]
            self.c.execute(
                "INSERT INTO users(id,login,name,password,role,manage,overview,active,must_change,version) VALUES(?,?,?,'hash',?,?,0,1,0,1)",
                (u['id'], key + '@example.test', u['name'], u['role'], u['manage']),
            )
        subcontractors.create(self.c, USERS['owner'], {'auth_code': 'FA', 'name': 'ダミー工場A'})
        subcontractors.create(self.c, USERS['owner'], {'auth_code': 'FB', 'name': 'ダミー工場B'})
        self.c.commit()
        nodes = [
            dict(id='co1', kind='company', name='ダミー会社A', customer_id=1, parent_id=None),
            dict(id='site1', kind='site', name='ダミー拠点1', customer_id=1, parent_id='co1', site_type='店舗'),
            dict(id='site2', kind='site', name='ダミー拠点2', customer_id=1, parent_id='co1', site_type='店舗'),
            dict(id='co2', kind='company', name='ダミー会社B', customer_id=2, parent_id=None),
            dict(id='site3', kind='site', name='ダミー拠点3', customer_id=2, parent_id='co2', site_type='店舗'),
        ]
        web_requests.save(self.c, self.stock, dict(
            action='organization', organization=dict(nodes=nodes, customer_scopes=[], staff_scopes=[]),
            version=organizations.read(self.c)['version']), USERS['owner'])
        self.c.commit()

        class Handler(server.Handler):
            def session_user(self, c, apply_view_as=True):
                user = dict(USERS[self.headers.get('X-Test-User')])
                self.real_user, self.view_as = user, None
                return user

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        host = '127.0.0.1:' + str(self.http.server_address[1])
        self.url = 'http://' + host
        self.patches = [patch.object(server, k, v) for k, v in dict(
            DB=self.desk, STOCK_DB=self.stock, RENTAL_DB=self.rental, CLEANING_SORT_DB=self.sort,
            ALLOWED_HOSTS={host}, ALLOWED_ORIGINS={self.url}).items()]
        for item in self.patches:
            item.start()
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        for item in reversed(self.patches):
            item.stop()
        self.c.close()
        self.temp.cleanup()

    def request(self, path, who='owner', body=None):
        headers = {'X-Test-User': who}
        data = None
        if body is not None:
            headers.update({'Content-Type': 'application/json', 'X-Desk-Request': '1'})
            data = json.dumps(body).encode()
        try:
            with urlopen(Request(self.url + path, data=data, headers=headers), timeout=10) as r:
                raw = r.read()
                status = r.status
        except HTTPError as err:
            status, raw = err.code, err.read()
        try:
            return status, json.loads(raw)
        except ValueError:
            return status, raw.decode('utf-8', 'replace')

    def flags(self, who='owner'):
        status, body = self.request('/api/web-request/settings', who)
        self.assertEqual(status, 200, body)
        return body['deliveryFlags']

    def save_flag(self, node_id, flag, who='owner', cid=1):
        _, loaded = self.request('/api/web-request/settings', 'owner', dict(action='load_site_details', customer_id=cid))
        node = next(n for n in loaded['nodes'] if n['id'] == node_id)
        body = dict(action='save_site_details', customer_id=cid, node_id=node_id, orgVersion=loaded['orgVersion'],
                    customerUpdatedAt=loaded['customerUpdatedAt'], officialName=node['name'], deliveryFlag=flag)
        if node['kind'] == 'company':
            body['customerCode'] = loaded['customer']['customerCode']
        return self.request('/api/web-request/settings', who, body)

    def map_code(self, code, cid, site_id):
        with closing(sqlite3.connect(self.rental)) as r, r:
            r.execute('INSERT OR REPLACE INTO legacy_import_customer_map(old_code,customer_id,site_id,updated_at) VALUES(?,?,?,?)',
                      (code, cid, site_id, '2026-12-01'))

    def test_import_saves_each_site_and_ignores_customer_name(self):
        self.map_code('D001', 1, 'site1')
        self.map_code('D002', 1, 'site2')
        self.map_code('D003', 2, 'site3')
        csv = ('顧客コード,顧客名,認証コード_顧客,納品書複写フラグ\n'
               'D001,ダミー秘密名,fa,1\nD002,ダミー秘密名,empire,0\nD003,ダミー秘密名,,1\n')
        status, body = self.request('/api/cleaning-sort/customer-delivery-flags', 'manager', {'csv': csv, 'filename': 'dummy.csv'})
        self.assertEqual(status, 200, body)
        self.assertNotIn('ダミー秘密名', json.dumps(body, ensure_ascii=False))
        flags = self.flags()
        self.assertEqual(flags['sites']['1'], {
            'site1': {'factory_auth_code': 'FA', 'copy_flag': 1},
            'site2': {'factory_auth_code': '', 'copy_flag': 0},
        })
        self.assertEqual(flags['sites']['2'], {'site3': {'factory_auth_code': '', 'copy_flag': 1}})
        self.assertNotIn('ダミー秘密名'.encode(), self.sort.read_bytes())

    def test_admins_save_company_and_site_flags(self):
        status, body = self.save_flag('co1', {'factory_auth_code': 'FA', 'copy_flag': 1})
        self.assertEqual(status, 200, body)
        status, body = self.save_flag('site1', {'factory_auth_code': 'FB', 'copy_flag': 0}, 'manager')
        self.assertEqual(status, 200, body)
        flags = self.flags('manager')
        self.assertTrue(flags['canEdit'])
        self.assertEqual({f['auth_code']: f['name'] for f in flags['factories']}, {'FA': 'ダミー工場A', 'FB': 'ダミー工場B'})
        self.assertEqual(flags['companies']['1'], {'factory_auth_code': 'FA', 'copy_flag': 1})
        self.assertEqual(flags['sites']['1']['site1'], {'factory_auth_code': 'FB', 'copy_flag': 0})
        with closing(sqlite3.connect(self.sort)) as conn:
            self.assertEqual(conn.execute('SELECT factory_auth_code, copy_flag FROM site_delivery_flags').fetchall(), [('FB', 0)])
        self.assertEqual(self.save_flag('site1', {'factory_auth_code': 'ZZ', 'copy_flag': 1})[0], 400)
        self.assertEqual(self.save_flag('site1', {'factory_auth_code': 'FA', 'copy_flag': 5})[0], 400)
        self.assertEqual(self.save_flag('site1', None)[0], 200)
        self.assertNotIn('1', self.flags()['sites'])
        cleaning_sort.remap_factory_auth_code(self.sort, 'FA', 'FX')
        self.assertEqual(self.flags()['companies']['1']['factory_auth_code'], 'FX')

    def test_other_users_can_view_but_not_change(self):
        self.assertEqual(self.save_flag('co1', {'factory_auth_code': 'FA', 'copy_flag': 1})[0], 200)
        flags = self.flags('sales')
        self.assertFalse(flags['canEdit'])
        self.assertEqual(flags['companies']['1'], {'factory_auth_code': 'FA', 'copy_flag': 1})
        self.assertEqual(flags['factories'], [{'auth_code': 'FA', 'name': 'ダミー工場A'}])
        for node in ('co1', 'site1'):
            self.assertEqual(self.save_flag(node, {'factory_auth_code': 'FB', 'copy_flag': 0}, 'sales')[0], 403)
            self.assertEqual(self.save_flag(node, None, 'sales')[0], 403)
        status, _ = self.request('/api/cleaning-sort/customer-delivery-flags', 'sales',
                                 {'csv': '顧客コード,認証コード_顧客,納品書複写フラグ\nD001,FB,1\n'})
        self.assertEqual(status, 403)
        after = self.flags()
        self.assertEqual(after['companies']['1'], {'factory_auth_code': 'FA', 'copy_flag': 1})
        self.assertEqual(after['sites'], {})
        self.assertEqual(after['customers'], {})

    def test_removed_apis_and_delivery_slip_page(self):
        self.assertNotEqual(self.request('/api/cleaning-sort/site-delivery-setting?customer_id=1&site_id=site1')[0], 200)
        self.assertNotEqual(self.request('/api/cleaning-sort/site-delivery-setting', 'owner', {'customer_id': 1, 'site_id': 'site1'})[0], 200)
        self.assertNotEqual(self.request('/api/cleaning-sort/subcontractor-options')[0], 200)
        status, html = self.request('/cleaning-sort/delivery-slips')
        self.assertEqual(status, 200)
        for text in ('担当工場', 'cs-delivery-import', 'cs-delivery-customer', 'cs-delivery-factory', 'cs-delivery-copy-flag'):
            self.assertNotIn(text, html)
        self.assertIn('cleaning-sort-delivery-slips.js?v=20270102_receipt_slip', html)

    def confirm(self, cid, handle, sites):
        data = dict(
            customers=[dict(id=1, name='ダミー会社A'), dict(id=2, name='ダミー会社B')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery=''), dict(id=20, customer_id=2, product_id=1, embroidery='')],
            sites=[dict(id='site1', customer_id=1, name='ダミー拠点1'), dict(id='site2', customer_id=1, name='ダミー拠点2'),
                   dict(id='site3', customer_id=2, name='ダミー拠点3')],
            presets=[],
        )
        owner = USERS['owner']
        save = lambda **b: rental.save(self.rental, data, owner, b)['id']
        contract = save(entity='contract', customer_id=cid, name='ダミー契約', kind='個人レンタル', start_date='2026-01-01',
                        end_date='', active=True, service_type='レンタル', lines=[dict(customer_product_id=handle, quantity=3)])
        cleaning_sort.set_outbound_level(self.sort, owner, 'customer', self.stock)
        cleaning_sort.clear_inbound_customer(self.sort, owner)
        cleaning_sort.select_inbound_customer(self.sort, owner, cid, self.stock)
        cleaning_sort.clear_outbound_customer(self.sort, owner)
        cleaning_sort.select_outbound_customer(self.sort, owner, cid, self.stock)
        for site in sites:
            wearer = save(entity='wearer', customer_id=cid, employee_code='E' + site, name='ダミー着用者', status='在籍',
                          contract_id=contract, site_id=site, department='ダミー部署')
            unit = save(entity='unit', customer_id=cid, barcode='U' + site, customer_product_id=handle, size='M', status='待機')
            rental.save(self.rental, data, owner, dict(entity='loan', action='issue', unit_id=unit, wearer_id=wearer,
                                                       contract_id=contract, issued_date='2026-11-01'))
            cleaning_sort.clear_outbound_customer(self.sort, owner)
            for direction in ('入荷', '出荷'):
                cleaning_sort.record(self.sort, self.rental, self.stock, self.c, owner, direction, 'U' + site)
        cleaning_sort.confirm(self.sort, owner, cid, self.rental, self.stock, self.c, '2026-12-30')

    def slips(self, who):
        rows = cleaning_sort.delivery_slips(self.sort, USERS[who], '2026-12-30', self.rental)['copy_rows']
        return sorted(r['site_id'] for r in rows)

    def test_slip_split_uses_site_then_company_then_customer(self):
        self.map_code('D100', 1, '')
        self.map_code('D200', 2, '')
        cleaning_sort.save_customer_delivery_flag(self.sort, 'D100', '', 1, 1, self.rental)
        cleaning_sort.save_customer_delivery_flag(self.sort, 'D200', 'FB', 1, 2, self.rental)
        self.assertEqual(self.save_flag('co1', {'factory_auth_code': 'FA', 'copy_flag': 1})[0], 200)
        self.assertEqual(self.save_flag('site1', {'factory_auth_code': 'FB', 'copy_flag': 1})[0], 200)
        self.confirm(1, 10, ['site1', 'site2'])
        self.confirm(2, 20, ['site3'])
        self.assertEqual(self.slips('fa'), ['site2'])
        self.assertEqual(self.slips('fb'), ['site1', 'site3'])
        self.assertEqual(self.slips('owner'), [])
        self.assertEqual(self.save_flag('co1', {'factory_auth_code': 'FA', 'copy_flag': 0})[0], 200)
        fa_listed = cleaning_sort.delivery_slips(self.sort, USERS['fa'], '2026-12-30', self.rental)
        self.assertEqual(sorted(row['site_id'] for row in fa_listed['rows']), ['site2'])
        self.assertEqual(fa_listed['rows'][0]['copy_flag'], 0)
        self.assertEqual(fa_listed['copy_rows'], [])
        self.assertEqual(self.save_flag('co1', None)[0], 200)
        self.assertEqual(self.slips('owner'), ['site2'])


if __name__ == '__main__':
    unittest.main()
