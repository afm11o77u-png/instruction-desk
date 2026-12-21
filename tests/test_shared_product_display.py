"""顧客×商品ハンドルの共通表示名（ダミーデータのみ）。"""
from __future__ import annotations

import io
import sqlite3
import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

import product_display as shared
import web_requests as w
from rental_management import idcode_import as idcode
from rental_management import service as r
import test_web_request_settings as fixtures
from test_rental_idcode_import import ID_HEADERS, _b64, _id_row, _xlsx


def _desk():
    c = sqlite3.connect(':memory:')
    c.row_factory = sqlite3.Row
    w.schema(c)
    shared.schema(c)
    c.commit()
    return c


def _login_row(**fields):
    """session_user と同じく、row_factory=sqlite3.Row で取った行。"""
    conn = sqlite3.connect(':memory:')
    conn.row_factory = sqlite3.Row
    columns = ', '.join('? AS %s' % name for name in fields)
    row = conn.execute('SELECT %s' % columns, tuple(fields.values())).fetchone()
    conn.close()
    return row


class SharedProductDisplayStoreTest(unittest.TestCase):
    def setUp(self):
        self.c = _desk()

    def tearDown(self):
        self.c.close()

    def test_customers_keep_separate_names_for_same_product(self):
        shared.save_map(self.c, 1, {10: '顧客Aの白衣'})
        shared.save_map(self.c, 2, {20: '顧客Bの白衣'})
        self.c.commit()
        self.assertEqual(shared.read_map(self.c, 1), {'10': '顧客Aの白衣'})
        self.assertEqual(shared.read_map(self.c, 2), {'20': '顧客Bの白衣'})
        nested = shared.read_map(self.c, [1, 2])
        self.assertEqual(nested['1']['10'], '顧客Aの白衣')
        self.assertEqual(nested['2']['20'], '顧客Bの白衣')
        self.assertNotIn('20', nested['1'])
        self.assertNotIn('10', nested['2'])

    def test_blank_name_clears_and_limit_is_100(self):
        shared.save_map(self.c, 1, {'10': '  作業  白衣  '})
        self.assertEqual(shared.read_map(self.c, 1)['10'], '作業 白衣')
        shared.save_map(self.c, 1, {10: '   '})
        self.assertEqual(shared.read_map(self.c, 1), {})
        with self.assertRaises(ValueError):
            shared.save_map(self.c, 1, {10: 'あ' * 101})


class SharedProductDisplayRosterAndIdcodeTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        self.backup = Path(self.temp.name) / 'backups'
        r.initialize(self.path)
        self.desk = _desk()
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='ダミー顧客甲'), dict(id=2, name='ダミー顧客乙')],
            products=[
                dict(id=1, code='A01', name='白衣在庫', color='白', sizes=['M', 'L']),
                dict(id=2, code='B01', name='パンツ在庫', color='紺', sizes=['M']),
            ],
            handles=[
                dict(id=10, customer_id=1, product_id=1, embroidery=''),
                dict(id=20, customer_id=2, product_id=1, embroidery=''),
            ],
            sites=[],
            presets=[],
            productDisplay={'1': dict(display_name='WEB共通白衣')},
            customerProductDisplay={},
            customerProductDisplayFallback={},
        )
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            for cid, hid, kid_name in ((1, 10, 'K1'), (2, 20, 'K2')):
                c.execute(
                    "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                    "VALUES(?,?, '個人レンタル','2026-01-01','','',1,NULL,1,?,?,NULL,'レンタル')",
                    (cid, '契約'+str(cid), now, now),
                )
                contract_id = c.execute('SELECT id FROM contracts WHERE customer_id=?', (cid,)).fetchone()[0]
                c.execute(
                    'INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)',
                    (contract_id, hid, 1, 3),
                )
                c.execute(
                    "INSERT INTO wearers(customer_id,employee_code,name,status,version,created_at,updated_at,external_key) "
                    "VALUES(?,?,?,'在籍',1,?,?,?)",
                    (cid, 'E'+str(cid), '着用者'+str(cid), now, now, 'oldkid:'+kid_name),
                )
                wearer_id = c.execute('SELECT id FROM wearers WHERE customer_id=?', (cid,)).fetchone()[0]
                c.execute('INSERT INTO wearer_contracts VALUES(?,?)', (wearer_id, contract_id))
            c.commit()

    def tearDown(self):
        self.desk.close()
        self.temp.cleanup()

    def _issue(self, customer_id, hid, barcode):
        data = dict(self.data, sharedContracts=False)
        contract = r.get(self.path, data, dict(entity='contracts', customer_id=customer_id))['rows'][0]['id']
        wearer = r.get(self.path, data, dict(entity='wearers', customer_id=customer_id))['rows'][0]['id']
        unit = r.save(self.path, data, self.owner, dict(
            entity='unit', customer_id=customer_id, barcode=barcode, customer_product_id=hid,
            size='M', status='待機',
        ))['id']
        r.save(self.path, data, self.owner, dict(
            entity='loan', action='issue', unit_id=unit, wearer_id=wearer,
            contract_id=contract, issued_date='2026-11-01',
        ))

    def test_shared_name_beats_web_and_stock_on_roster_and_excel(self):
        shared.save_map(self.desk, 1, {10: '甲の共通白衣'})
        shared.save_map(self.desk, 2, {20: '乙の共通白衣'})
        self.desk.commit()
        self.data['customerProductDisplay'] = shared.read_nested(self.desk, [1, 2])
        self._issue(1, 10, 'BC-A')
        roster = r.wearer_roster(self.path, self.data, dict(customer_id=1))
        self.assertEqual([p['name'] for p in roster['products']], ['甲の共通白衣'])
        self.assertEqual(roster['rows'][0]['items'][0]['name'], '甲の共通白衣')
        code, blob, _, _ = r.wearer_roster_xlsx(self.path, self.data, dict(customer_id=1))
        self.assertEqual(code, 200)
        headers = [cell.value for cell in load_workbook(io.BytesIO(blob)).active[2]]
        self.assertIn('甲の共通白衣', headers)
        self.assertNotIn('乙の共通白衣', headers)
        self.assertEqual(
            r.roster_product_name(self.data, 1, '', 10, 1),
            '甲の共通白衣',
        )

    def test_contract_display_name_fallback_on_roster_and_idcode(self):
        self.data['customerProductDisplayFallback'] = {'1': {'10': '契約の作業白衣'}}
        self._issue(1, 10, 'BC-C')
        roster = r.wearer_roster(self.path, self.data, dict(customer_id=1))
        self.assertEqual(roster['products'][0]['name'], '契約の作業白衣')
        blob = _xlsx([
            _id_row(MasterCode='MC1', KID='K1', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
        ], idcode.IDCODE_SHEET, ID_HEADERS)
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10}, size_map={'1|OP1|M': 'M'},
        ), desk=self.desk)
        self.assertIn('契約の作業白衣', plan['product_groups'][0]['selected_label'])
        coat = next(h for h in plan['handles'] if h['customer_id'] == 1 and h['customer_product_id'] == 10)
        self.assertIn('契約の作業白衣', coat['name'])

    def test_idcode_save_maps_persists_shared_name(self):
        blob = _xlsx([
            _id_row(MasterCode='MC1', KID='K1', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
            _id_row(MasterCode='MC2', KID='K1', 商品コード='OP2', サイズ='M', 登録年月日='2024-01-02'),
        ], idcode.IDCODE_SHEET, ID_HEADERS)
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10, '1|OP2': 10},
            size_map={'1|OP1|M': 'M', '1|OP2|M': 'M'},
            save_maps=True,
            display_names={'1': {'10': '取込で付けた白衣'}},
        ), desk=self.desk)
        self.assertEqual(shared.read_map(self.desk, 1), {'10': '取込で付けた白衣'})
        self.assertEqual(plan['customerProductDisplay']['1']['10'], '取込で付けた白衣')
        self.data['customerProductDisplay'] = shared.read_nested(self.desk, [1])
        self.assertTrue(all('取込で付けた白衣' in g['selected_label'] for g in plan['product_groups']))
        again = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10, '1|OP2': 10},
            size_map={'1|OP1|M': 'M', '1|OP2|M': 'M'},
        ), desk=self.desk)
        labels = [g['selected_label'] for g in again['product_groups']]
        self.assertTrue(all('取込で付けた白衣' in label for label in labels))
        self._issue(1, 10, 'BC-S')
        roster = r.wearer_roster(self.path, self.data, dict(customer_id=1))
        self.assertEqual(roster['products'][0]['name'], '取込で付けた白衣')


class SharedProductDisplayCustomerRequestRowUserTest(unittest.TestCase):
    """ログイン利用者は sqlite3.Row。表示名保存の権限チェックで .get すると接続が切れる。"""

    def setUp(self):
        self.c = _desk()
        self.handles = [
            dict(id=10, customer_id=1, product_id=1, embroidery=''),
            dict(id=11, customer_id=1, product_id=1, embroidery=''),
            dict(id=20, customer_id=2, product_id=2, embroidery=''),
        ]
        self.body = dict(customer_id=1, product_id=1, display_name='甲の共通白衣')

    def tearDown(self):
        self.c.close()

    def test_owner_row_can_save_display_name(self):
        owner = _login_row(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.assertIsInstance(owner, sqlite3.Row)
        nested = shared.save_customer_request(self.c, owner, self.body, self.handles)
        self.assertEqual(nested['1']['10'], '甲の共通白衣')
        self.assertEqual(nested['1']['11'], '甲の共通白衣')
        self.assertEqual(shared.read_map(self.c, 1)['10'], '甲の共通白衣')
        self.assertEqual(shared.read_map(self.c, 2), {})

    def test_manager_row_can_save_display_name(self):
        manager = _login_row(id=2, name='管理者', role='sales', manage=1, must_change=0)
        self.assertIsInstance(manager, sqlite3.Row)
        nested = shared.save_customer_request(self.c, manager, self.body, self.handles)
        self.assertEqual(nested['1']['10'], '甲の共通白衣')

    def test_sales_row_is_forbidden(self):
        sales = _login_row(id=3, name='担当', role='sales', manage=0, must_change=0)
        self.assertIsInstance(sales, sqlite3.Row)
        with self.assertRaises(PermissionError) as caught:
            shared.save_customer_request(self.c, sales, self.body, self.handles)
        self.assertIn('主管理者・管理者', str(caught.exception))
        self.assertEqual(shared.read_map(self.c, 1), {})

    def test_dict_owner_still_saves(self):
        owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        nested = shared.save_customer_request(self.c, owner, self.body, self.handles)
        self.assertEqual(nested['1']['10'], '甲の共通白衣')


class SharedProductDisplayWebRequestTest(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.SettingsTest()
        self.fixture.setUp()
        self.fixture.save()

    def tearDown(self):
        self.fixture.tearDown()

    def _uniform(self, state, customer_id=1):
        profile = next(p for p in state['profiles'] if p['customer_id'] == customer_id)
        return profile['draft']['departments'][0]['contracts'][0]['uniforms'][0]

    def test_shared_name_overwrites_contract_display_name_on_read(self):
        shared.save_map(self.fixture.c, 1, {10: '共通の作業白衣', 11: '共通の別白衣'})
        self.fixture.c.commit()
        state = w.state(self.fixture.c, self.fixture.path, self.fixture.owner)
        named = self._uniform(state)
        self.assertEqual(named['display_name'], '共通の作業白衣')
        self.assertEqual(state['customerProductDisplay']['1']['10'], '共通の作業白衣')
        stored = w.read_config(self.fixture.c, 1)['draft']['departments'][0]['contracts'][0]['uniforms']
        self.assertEqual(stored[0]['display_name'], '作業白衣')

        cfg = self.fixture.cfg
        cfg['departments'][0]['contracts'][0]['uniforms'][0]['display_name'] = ''
        cfg['departments'][0]['contracts'][0]['uniforms'].append(dict(
            id='u2', customer_product_id=11, display_name='', description='',
            default_qty=1, sort_order=2, photo='', active=True,
        ))
        self.fixture.save(cfg)
        filled = w.state(self.fixture.c, self.fixture.path, self.fixture.owner)
        uniforms = filled['profiles'][0]['draft']['departments'][0]['contracts'][0]['uniforms']
        by_hid = {u['customer_product_id']: u['display_name'] for u in uniforms}
        self.assertEqual(by_hid[10], '共通の作業白衣')
        self.assertEqual(by_hid[11], '共通の別白衣')
        stored = w.read_config(self.fixture.c, 1)['draft']['departments'][0]['contracts'][0]['uniforms']
        self.assertEqual(stored[0]['display_name'], '')

        library = next(x for x in filled['departmentLibraries'] if x['customer_id'] == 1)
        lib_uniforms = library['draft']['departments'][0]['contracts'][0]['uniforms']
        self.assertEqual(lib_uniforms[0]['display_name'], '共通の作業白衣')

        self.fixture.save(action='publish')
        published = w.state(self.fixture.c, self.fixture.path, self.fixture.owner)
        pub = published['profiles'][0]['publication']['config']['departments'][0]['contracts'][0]['uniforms']
        self.assertEqual(pub[0]['display_name'], '共通の作業白衣')

    def test_save_does_not_write_shared_name_back_to_contract(self):
        self.fixture.save()
        shared.save_map(self.fixture.c, 1, {10: '共通の作業白衣'})
        self.fixture.c.commit()
        filled = w.state(self.fixture.c, self.fixture.path, self.fixture.owner)
        draft = filled['profiles'][0]['draft']
        self.assertEqual(draft['departments'][0]['contracts'][0]['uniforms'][0]['display_name'], '共通の作業白衣')
        self.fixture.save(draft)
        stored = w.read_config(self.fixture.c, 1)['draft']['departments'][0]['contracts'][0]['uniforms']
        self.assertEqual(stored[0]['display_name'], '作業白衣')
        again = w.state(self.fixture.c, self.fixture.path, self.fixture.owner)
        self.assertEqual(self._uniform(again)['display_name'], '共通の作業白衣')

        cfg = self.fixture.cfg
        cfg['departments'][0]['contracts'][0]['uniforms'].append(dict(
            id='u-new', customer_product_id=11, display_name='共通の別白衣', description='',
            default_qty=1, sort_order=2, photo='', active=True,
        ))
        shared.save_map(self.fixture.c, 1, {11: '共通の別白衣'})
        self.fixture.c.commit()
        self.fixture.save(cfg)
        stored = w.read_config(self.fixture.c, 1)['draft']['departments'][0]['contracts'][0]['uniforms']
        by_hid = {u['customer_product_id']: u['display_name'] for u in stored}
        self.assertEqual(by_hid[10], '作業白衣')
        self.assertEqual(by_hid[11], '')

    def test_live_empty_name_is_filled(self):
        import test_web_request_live_departments as live_tests
        live = live_tests.LiveDepartmentTest()
        live.setUp()
        try:
            live.save()
            live.save_org()
            live.library()
            live.assign('sapporo')
            shared.save_map(live.c, 1, {10: 'ライブ共通白衣'})
            live.c.commit()
            cfg = live.cfg
            cfg['departments'][0]['contracts'][0]['uniforms'][0]['display_name'] = ''
            live.library(cfg)
            names = [
                u['display_name']
                for d in live.live('sapporo')['config']['departments']
                for k in d['contracts']
                for u in k['uniforms']
            ]
            self.assertIn('ライブ共通白衣', names)
        finally:
            live.tearDown()


class SharedProductDisplayApiTest(unittest.TestCase):
    def setUp(self):
        import json
        import threading
        from http.server import ThreadingHTTPServer
        from unittest.mock import patch
        from urllib.error import HTTPError
        from urllib.request import Request, urlopen

        import rental_management
        import server

        self.json = json
        self.Request = Request
        self.urlopen = urlopen
        self.HTTPError = HTTPError
        self.fixture = fixtures.SettingsTest()
        self.fixture.setUp()
        self.fixture.save()
        self.root = Path(self.fixture.tmp.name)
        self.desk = self.root / 'desk.sqlite3'
        target = sqlite3.connect(self.desk)
        self.fixture.c.backup(target)
        target.close()
        self.rental = self.root / 'rental.sqlite3'
        rental_management.initialize(self.rental)
        now = '2026-01-01T00:00:00'
        with r.connection(self.rental) as rc:
            rc.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,'通常契約','個人レンタル','2026-01-01','','',1,NULL,1,?,?,NULL,'レンタル')",
                (now, now),
            )
            contract_id = rc.execute('SELECT id FROM contracts WHERE customer_id=1').fetchone()[0]
            rc.execute(
                'INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)',
                (contract_id, 10, 1, 3),
            )
            rc.execute(
                "INSERT INTO wearers(customer_id,employee_code,name,status,version,created_at,updated_at,external_key) "
                "VALUES(1,'E1','着用者1','在籍',1,?,?,?)",
                (now, now, 'oldkid:K1'),
            )
            wearer_id = rc.execute('SELECT id FROM wearers WHERE customer_id=1').fetchone()[0]
            rc.execute('UPDATE wearers SET contract_id=? WHERE id=?', (contract_id, wearer_id))
            rc.execute('INSERT INTO wearer_contracts VALUES(?,?)', (wearer_id, contract_id))
            rc.commit()
        seed = dict(
            customers=[dict(id=1, name='顧客A')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['S', 'M'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='刺繍A')],
            sites=[],
            presets=[],
            productDisplay={},
            customerProductDisplay={},
            customerProductDisplayFallback={},
            sharedContracts=False,
        )
        owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        unit = r.save(self.rental, seed, owner, dict(
            entity='unit', customer_id=1, barcode='BC-API', customer_product_id=10, size='M', status='待機',
        ))['id']
        r.save(self.rental, seed, owner, dict(
            entity='loan', action='issue', unit_id=unit, wearer_id=wearer_id,
            contract_id=contract_id, issued_date='2026-11-01',
        ))

        class Handler(server.Handler):
            def session_user(self, c, apply_view_as=True):
                self.real_user = None
                self.view_as = None
                role = self.headers.get('X-Test-Role')
                manage = 1 if role == 'admin' else 0
                if not role:
                    user = None
                else:
                    # 本番の session_user() と同じく sqlite3.Row を返す。
                    user = _login_row(
                        id=1,
                        name='検証者',
                        role='owner' if role == 'owner' else 'sales',
                        manage=manage,
                        must_change=0,
                    )
                self.real_user = user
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
        ]
        for p in self.patches:
            p.start()
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.server = server
        self.rental_management = rental_management

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        for p in reversed(self.patches):
            p.stop()
        self.fixture.tearDown()

    def request(self, path, role='owner', body=None):
        headers = {'X-Test-Role': role, 'X-Desk-Request': '1'}
        if body is not None:
            headers['Content-Type'] = 'application/json'
        req = self.Request(self.url + path, data=self.json.dumps(body).encode() if body is not None else None, headers=headers)
        try:
            with self.urlopen(req, timeout=5) as response:
                return response.status, response.read()
        except self.HTTPError as e:
            return e.code, e.read()

    def test_customer_display_api_saves_without_affecting_other_customer(self):
        code, body = self.request('/api/web-request/product-display', body=dict(
            customer_id=1, product_id=1, display_name='甲の共通白衣',
        ))
        self.assertEqual(code, 200, body)
        saved = self.json.loads(body)
        self.assertEqual(saved['customerProductDisplay']['1']['10'], '甲の共通白衣')
        self.assertEqual(saved['customerProductDisplay']['1']['11'], '甲の共通白衣')

        desk = sqlite3.connect(self.desk)
        try:
            self.assertEqual(shared.read_map(desk, 1)['10'], '甲の共通白衣')
            self.assertEqual(shared.read_map(desk, 2), {})
        finally:
            desk.close()

        code, body = self.request('/api/web-request/settings')
        self.assertEqual(code, 200, body)
        state = self.json.loads(body)
        self.assertEqual(state['customerProductDisplay']['1']['10'], '甲の共通白衣')
        named = next(p for p in state['profiles'] if p['customer_id'] == 1)
        self.assertEqual(named['draft']['departments'][0]['contracts'][0]['uniforms'][0]['display_name'], '甲の共通白衣')

        code, body = self.request('/api/rental/catalog')
        self.assertEqual(code, 200, body)
        catalog = self.json.loads(body)
        self.assertEqual(catalog['customerProductDisplay']['1']['10'], '甲の共通白衣')
        self.assertNotIn('2', catalog.get('customerProductDisplay') or {})

        code, body = self.request('/api/rental/wearer_roster?customer_id=1')
        self.assertEqual(code, 200, body)
        roster = self.json.loads(body)
        self.assertEqual(roster['products'][0]['name'], '甲の共通白衣')

        code, body = self.request('/api/web-request/product-display', 'sales', dict(
            customer_id=1, product_id=1, display_name='担当者は不可',
        ))
        self.assertEqual(code, 403)
        self.assertIn('主管理者・管理者', self.json.loads(body)['error'])

        code, body = self.request('/api/web-request/product-display', 'admin', dict(
            customer_id=1, product_id=1, display_name='管理者の共通白衣',
        ))
        self.assertEqual(code, 200, body)
        saved = self.json.loads(body)
        self.assertEqual(saved['customerProductDisplay']['1']['10'], '管理者の共通白衣')

        code, body = self.request('/api/web-request/product-display', body=dict(
            customer_id=1, product_id=1, display_name='',
        ))
        self.assertEqual(code, 200, body)
        cleared = self.json.loads(body)
        self.assertEqual(cleared['customerProductDisplay'].get('1') or {}, {})
        desk = sqlite3.connect(self.desk)
        try:
            self.assertEqual(shared.read_map(desk, 1), {})
        finally:
            desk.close()
        code, body = self.request('/api/rental/catalog')
        catalog = self.json.loads(body)
        self.assertEqual((catalog.get('customerProductDisplay') or {}).get('1') or {}, {})


if __name__ == '__main__':
    unittest.main()
