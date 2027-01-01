"""出荷情報一覧は顧客・契約管理①の集配曜日・担当を表示する。保存済み出荷情報は消さない。"""
import dummy_local_terms  # noqa: F401
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

import shipment_org
import shipping
import web_request_organizations as organizations
import web_requests


class H:
    def __init__(self, path, user):
        self.path = path
        self.user = user


OWNER = dict(id=1, name='主管理者', login='o', role='owner', manage=0, must_change=0)
SALES = dict(id=2, name='営業A', login='s', role='sales', manage=0, must_change=0)
OTHER = dict(id=3, name='営業B', login='t', role='sales', manage=0, must_change=0)
FLOOR = dict(id=4, name='現場', login='f', role='floor', manage=0, must_change=0)
ADMIN = dict(id=5, name='管理者', login='a', role='sales', manage=1, must_change=0)


def row_user(user_id):
    c = sqlite3.connect(':memory:')
    c.row_factory = sqlite3.Row
    c.execute('CREATE TABLE session_users(id INTEGER, name TEXT, login TEXT, role TEXT, manage INTEGER, must_change INTEGER)')
    c.execute(
        'INSERT INTO session_users VALUES (?,?,?,?,?,?)',
        (user_id, 'dummy', 'd', {2: 'sales', 4: 'floor', 5: 'sales'}[user_id], 1 if user_id == 5 else 0, 0),
    )
    return c.execute('SELECT * FROM session_users WHERE id=?', (user_id,)).fetchone()


def setup():
    c = sqlite3.connect(':memory:')
    c.row_factory = sqlite3.Row
    c.execute('CREATE TABLE users(id INTEGER, name TEXT, active INTEGER, role TEXT, manage INTEGER)')
    c.execute("INSERT INTO users VALUES(1,'主管理者',1,'owner',0),(2,'営業A',1,'sales',0),(3,'営業B',1,'sales',0)")
    c.execute('CREATE TABLE orders (id INTEGER PRIMARY KEY, version INTEGER NOT NULL, payload TEXT NOT NULL)')
    shipping.schema(c)
    web_requests.schema(c)
    payload = dict(
        nodes=[
            dict(id='co1', parent_id=None, kind='company', name='ダミー商事', customer_id=1, delivery_method='自社集配', collection_days=['月', '木']),
            dict(id='si1', parent_id='co1', kind='site', name='駅前店', customer_id=1, site_type='店舗', delivery_method='自社集配', collection_days=['火', '金'], office_code='OFF1'),
            dict(id='si2', parent_id='co1', kind='site', name='駅裏店', customer_id=1, site_type='店舗', delivery_method='自社集配', collection_days=[]),
            dict(id='co2', parent_id=None, kind='company', name='秘密工業', customer_id=2, delivery_method='自社集配', collection_days=['水']),
        ],
        customer_scopes=[],
        staff_scopes=[dict(user_id=2, node_id='co1')],
        request_pages=[],
        staff_scope_settings=[],
    )
    c.execute('UPDATE web_request_org_settings SET payload=?, version=1 WHERE id=1', (json.dumps(payload, ensure_ascii=False),))
    c.execute("INSERT INTO shipment_list(source_id,customer,weekday,time_band,car,manager,sales) VALUES(900001,'ダミー商事 駅前店','月・木','9:00～10:00','5号車','旧担当','旧営業')")
    c.execute("INSERT INTO shipment_contract(source_id,customer,manager,sales,contract_type) VALUES(800001,'秘密工業','残す担当','残す営業','リース')")
    c.execute("INSERT INTO shipments(source_id,customer,time_band,car,sales) VALUES(1,'秘密工業','8:00～9:00','1号車','旧出荷営業')")
    c.commit()
    return c


class ShipmentOrgTest(unittest.TestCase):
    def test_list_reads_organization_not_shipment_list(self):
        c = setup()
        status, body = shipment_org.search(H('/api/shipment-org?customer=', OWNER), c)
        self.assertEqual(status, 200)
        names = [x['customer'] for x in body['items']]
        self.assertIn('ダミー商事 駅前店', names)
        self.assertIn('秘密工業', names)
        site = next(x for x in body['items'] if x['nodeId'] == 'si1')
        self.assertEqual(site['weekday'], '火・金')
        self.assertEqual(site['manager'], '営業A')
        self.assertEqual(site['car'], '5号車')
        self.assertEqual(site['timeBand'], '9:00～10:00')
        self.assertEqual(c.execute('SELECT weekday FROM shipment_list').fetchone()[0], '月・木')
        self.assertEqual(c.execute('SELECT COUNT(*) FROM shipment_contract').fetchone()[0], 1)

    def test_sales_sees_only_assigned_customers(self):
        c = setup()
        web_requests.save  # keep import used
        cfg = web_requests.default_config()
        cfg['primary_user_id'] = 2
        c.execute('INSERT INTO web_request_customer_settings(customer_id,version,draft,status) VALUES(1,1,?,?)', (json.dumps(cfg), 'draft'))
        cfg2 = web_requests.default_config()
        cfg2['primary_user_id'] = 3
        c.execute('INSERT INTO web_request_customer_settings(customer_id,version,draft,status) VALUES(2,1,?,?)', (json.dumps(cfg2), 'draft'))
        c.commit()
        status, body = shipment_org.search(H('/api/shipment-org?customer=', SALES), c)
        self.assertEqual(status, 200)
        names = [x['customer'] for x in body['items']]
        self.assertTrue(any('ダミー商事' in n for n in names))
        self.assertFalse(any('秘密工業' in n for n in names))

    def test_barcode_unit_order_code_and_hidden_customer(self):
        c = setup()
        tmp = tempfile.TemporaryDirectory()
        rental = Path(tmp.name) / 'rental.sqlite3'
        r = sqlite3.connect(rental)
        r.executescript('''
        CREATE TABLE units(id INTEGER PRIMARY KEY, customer_id INTEGER, barcode TEXT);
        CREATE TABLE loans(id INTEGER PRIMARY KEY, unit_id INTEGER, wearer_id INTEGER, returned_date TEXT);
        CREATE TABLE wearers(id INTEGER PRIMARY KEY, site_id TEXT);
        INSERT INTO units VALUES(1,1,'UNIT-1');
        INSERT INTO wearers VALUES(9,'si1');
        INSERT INTO loans VALUES(1,1,9,NULL);
        ''')
        r.commit(); r.close()
        hit = shipment_org.lookup_barcode(H('/api/shipment-org/barcode', OWNER), c, rental, None, 'UNIT-1')[1]
        self.assertTrue(hit['found'])
        self.assertEqual(hit['customer'], 'ダミー商事 駅前店')
        self.assertEqual(hit['weekday'], '火・金')
        self.assertEqual(hit['manager'], '営業A')
        c.execute("INSERT INTO orders VALUES(12,1,?)", (json.dumps({'customer': '秘密工業', 'status': '未着手', 'authorId': 1}),))
        order = shipment_org.lookup_barcode(H('/api/shipment-org/barcode', OWNER), c, rental, None, 'SI-12')[1]
        self.assertTrue(order['found'])
        self.assertEqual(order['customer'], '秘密工業')
        code = shipment_org.lookup_barcode(H('/api/shipment-org/barcode', OWNER), c, rental, None, 'OFF1')[1]
        self.assertTrue(code['found'])
        miss = shipment_org.lookup_barcode(H('/api/shipment-org/barcode', OWNER), c, rental, None, 'NOPE')[1]
        self.assertEqual(miss['found'], False)
        self.assertEqual(miss['message'], '見つかりません')
        cfg = web_requests.default_config(); cfg['primary_user_id'] = 2
        c.execute('INSERT INTO web_request_customer_settings(customer_id,version,draft,status) VALUES(1,1,?,?)', (json.dumps(cfg), 'draft'))
        cfg2 = web_requests.default_config(); cfg2['primary_user_id'] = 3
        c.execute('INSERT INTO web_request_customer_settings(customer_id,version,draft,status) VALUES(2,1,?,?)', (json.dumps(cfg2), 'draft'))
        c.commit()
        hidden = shipment_org.lookup_barcode(H('/api/shipment-org/barcode', SALES), c, rental, None, 'SI-12')[1]
        self.assertFalse(hidden['found'])
        self.assertNotIn('秘密工業', json.dumps(hidden, ensure_ascii=False))
        tmp.cleanup()

    def test_row_users_can_open_list_options_export_and_barcode(self):
        c = setup()
        for uid in (2, 4, 5):
            user = row_user(uid)
            self.assertEqual(shipment_org.search(H('/api/shipment-org?customer=', user), c)[0], 200)
            self.assertEqual(shipment_org.options(H('/api/shipment-org/options', user), c)[0], 200)
            self.assertEqual(shipment_org.export_book(H('/api/shipment-org/xlsx', user), c)[0], 200)
            self.assertEqual(shipment_org.lookup_barcode(H('/api/shipment-org/barcode', user), c, None, None, 'OFF1')[0], 200)

    def test_legacy_shipments_extras_only_for_owner_power(self):
        c = setup()
        owner_row = next(x for x in shipment_org.list_rows(c, OWNER) if x['customer'] == '秘密工業')
        self.assertEqual(owner_row['timeBand'], '8:00～9:00')
        self.assertEqual(owner_row['car'], '1号車')
        floor_row = next(x for x in shipment_org.list_rows(c, row_user(4)) if x['customer'] == '秘密工業')
        self.assertEqual(floor_row['timeBand'], '')
        self.assertEqual(floor_row['car'], '')
        self.assertNotEqual(floor_row['sales'], '旧出荷営業')
        admin_row = next(x for x in shipment_org.list_rows(c, row_user(5)) if x['customer'] == '秘密工業')
        self.assertEqual(admin_row['car'], '1号車')

    def test_barcode_without_site_lists_each_site(self):
        c = setup()
        tmp = tempfile.TemporaryDirectory()
        rental = Path(tmp.name) / 'rental.sqlite3'
        r = sqlite3.connect(rental)
        r.executescript('''
        CREATE TABLE units(id INTEGER PRIMARY KEY, customer_id INTEGER, barcode TEXT);
        CREATE TABLE loans(id INTEGER PRIMARY KEY, unit_id INTEGER, wearer_id INTEGER, returned_date TEXT);
        CREATE TABLE wearers(id INTEGER PRIMARY KEY, site_id TEXT);
        INSERT INTO units VALUES(2,1,'UNIT-NOSITE');
        INSERT INTO wearers VALUES(8,'');
        INSERT INTO loans VALUES(2,2,8,NULL);
        ''')
        r.commit(); r.close()
        hit = shipment_org.lookup_barcode(H('/api/shipment-org/barcode', OWNER), c, rental, None, 'UNIT-NOSITE')[1]
        self.assertTrue(hit['found'])
        names = [s['name'] for s in hit['sites']]
        self.assertEqual(names, ['駅前店', '駅裏店'])
        self.assertEqual(hit['sites'][0]['collectionDays'], ['火', '金'])
        self.assertEqual(hit['sites'][1]['weekday'], '未登録')
        tmp.cleanup()


if __name__ == '__main__':
    unittest.main()
