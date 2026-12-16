"""倉庫の切り替え。一時DBとダミー配置だけを使う（data/ の実データは読まない）。"""
import io
import json
import http.client
import py_compile
import sqlite3
import subprocess
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import quote

import openpyxl

import ishikari_route
import ishikari_shelves as m
import server

ROOT = Path(__file__).resolve().parents[1]
DOM_JS = ROOT / 'tests' / 'test_ishikari_warehouse_dom.js'
MISSING_SEED = Path('/tmp/ishikari-warehouse-test-no-real-seed.json')
LEGACY_KEYS = {'version', 'data', 'updated_at', 'updated_by', 'can_edit'}


def _ensure_jsdom():
    check = subprocess.run(['node', '-e', "require('jsdom')"], cwd=ROOT, capture_output=True, text=True)
    if check.returncode == 0:
        return
    install = subprocess.run(['npm', 'install', '--no-save', 'jsdom@24'], cwd=ROOT, capture_output=True, text=True)
    if install.returncode != 0:
        raise RuntimeError(install.stdout + install.stderr)


def _block(bid, text, col=1):
    return dict(id=bid, r=1, c=col, rs=1, cs=1, text=text, size=12,
                bg='#DCECDF', fg='#173A30', border='trbl', vertical=False)


def _tables(path):
    with sqlite3.connect(path) as c:
        return {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}


class WarehouseStoreTest(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(':memory:', isolation_level=None)
        self.patches = [
            mock.patch.object(m, 'SEED_PATH', MISSING_SEED),
            mock.patch.object(m, 'TEMPLATE_XLSX', MISSING_SEED.with_suffix('.xlsx')),
        ]
        for item in self.patches:
            item.start()
        self.addCleanup(self.c.close)
        for item in self.patches:
            self.addCleanup(item.stop)

    def test_seed_validates_and_blocks_do_not_overlap(self):
        data = m.warehouse2_seed()
        clean = m.validate(data, data)
        self.assertEqual((len(clean['columns']), len(clean['rows'])), (56, 50))
        self.assertEqual(clean['columns'], [36] * 56)
        self.assertEqual(clean['rows'], [27] * 50)
        self.assertEqual(len(clean['blocks']), 29)
        self.assertTrue(all(block['text'] == '' for block in clean['blocks']))
        self.assertEqual(clean['items'], [])
        self.assertEqual(clean['route'], [])
        self.assertEqual(sum(1 for block in clean['blocks'] if block['border'] == 'trbl'), 19)
        self.assertEqual(sum(1 for block in clean['blocks'] if block['bg'] == '#FFFFFF'), 10)

    def test_warehouse2_grid_does_not_follow_ishikari_seed(self):
        small = dict(columns=[36], rows=[27], blocks=[], items=[])
        with mock.patch.object(m, 'seed', return_value=small):
            data = m.warehouse2_seed()
            with self.assertRaises(ValueError):
                m.validate(data)
            clean = m.validate(data, m.warehouse2_seed())
            self.assertEqual(m.seed()['columns'], [36])
        self.assertEqual(len(clean['columns']), 56)

    def test_first_read_is_seed_version_0_and_conflict_is_separate(self):
        state = m.read_warehouse(self.c, m.WAREHOUSE2)
        self.assertEqual(state['version'], 0)
        self.assertEqual(len(state['data']['blocks']), 29)
        self.assertTrue(all(block['text'] == '' for block in state['data']['blocks']))
        self.assertEqual(state['data']['items'], [])
        ishikari = dict(columns=[36] * 56, rows=[27] * 50, blocks=[_block('b1', '石狩ダミー')], items=[], route=[])
        saved_ishikari = m.save(self.c, ishikari, 0, '検証者')
        edited = m.warehouse2_seed()
        edited['blocks'][0]['text'] = 'ダミー区画'
        saved = m.save_warehouse(self.c, edited, 0, '検証者')
        self.assertEqual(saved['version'], 1)
        self.assertEqual(saved['data']['blocks'][0]['text'], 'ダミー区画')
        self.assertEqual(saved['data']['columns'], [36] * 56)
        with self.assertRaises(m.ConflictError):
            m.save_warehouse(self.c, edited, 0, '別の人')
        self.assertEqual(m.read(self.c)['version'], saved_ishikari['version'])
        self.assertEqual(m.read(self.c)['data']['blocks'][0]['text'], '石狩ダミー')
        with self.assertRaises(m.ConflictError):
            m.save(self.c, ishikari, 0, '別の人')
        self.assertEqual(m.read_warehouse(self.c, m.WAREHOUSE2)['version'], 1)
        history = [row[0] for row in self.c.execute(
            'SELECT version FROM shelf_layout_warehouse_history WHERE warehouse=? ORDER BY version', (m.WAREHOUSE2,))]
        self.assertEqual(history, [0, 1])
        ishikari_history = [row[0] for row in self.c.execute('SELECT version FROM ishikari_shelf_history ORDER BY version')]
        self.assertEqual(ishikari_history, [0, 1])

    def test_rename_is_stored_per_warehouse_and_ishikari_name_stays(self):
        self.assertEqual(m.warehouse_name(self.c, m.WAREHOUSE2), '倉庫2')
        renamed = m.rename_warehouse(self.c, m.WAREHOUSE2, '  北倉庫  ', '検証者')
        self.assertEqual(renamed['name'], '北倉庫')
        self.assertEqual(m.warehouse_name(self.c, m.WAREHOUSE2), '北倉庫')
        self.assertEqual(m.read_warehouse(self.c, m.WAREHOUSE2)['version'], 0)
        for bad in ('', '   ', 'あ' * 41, None, 12):
            with self.assertRaises(ValueError):
                m.rename_warehouse(self.c, m.WAREHOUSE2, bad, '検証者')
        self.assertEqual(m.warehouse_name(self.c, m.WAREHOUSE2), '北倉庫')
        with self.assertRaises(ValueError):
            m.rename_warehouse(self.c, m.ISHIKARI, '別の名前', '検証者')
        self.assertEqual(m.warehouse_name(self.c, m.ISHIKARI), '石狩倉庫2F')
        names = [row[0] for row in self.c.execute('SELECT warehouse FROM shelf_layout_warehouse_names')]
        self.assertEqual(names, [m.WAREHOUSE2])
        self.assertEqual(m.rename_warehouse(self.c, m.WAREHOUSE2, 'あ' * 40, '検証者')['name'], 'あ' * 40)

    def test_excel_is_built_without_the_ishikari_template_and_keeps_borders(self):
        data = m.warehouse2_seed()
        calls = []
        real = openpyxl.load_workbook

        def spy(path, *args, **kwargs):
            calls.append(str(path))
            return real(path, *args, **kwargs)

        with mock.patch.object(openpyxl, 'load_workbook', spy):
            raw = m.build_xlsx(data, use_template=False)
        self.assertEqual(calls, [])
        book = openpyxl.load_workbook(io.BytesIO(raw))
        self.assertEqual([sheet.title for sheet in book.worksheets], ['配置図', '一覧'])
        wall = next(block for block in data['blocks'] if block['id'] == 'w2b20')
        edge = book.worksheets[0].cell(wall['r'], wall['c'])
        self.assertEqual(edge.border.top.style, 'thin')
        self.assertIsNone(edge.border.left.style)
        shelf = next(block for block in data['blocks'] if block['id'] == 'w2b1')
        corner = book.worksheets[0].cell(shelf['r'], shelf['c'])
        self.assertEqual(corner.border.top.style, 'thin')
        self.assertEqual(corner.border.left.style, 'thin')
        self.assertEqual(book.worksheets[1].cell(5, 1).value, '名称')
        self.assertIsNone(book.worksheets[0].cell(1, 1).value)

    def test_route_still_reads_only_ishikari(self):
        source = Path(ishikari_route.__file__).read_text(encoding='utf-8')
        self.assertIn('ishikari_shelves.read(c)', source)
        self.assertNotIn('read_warehouse', source)
        ishikari = dict(columns=[36] * 56, rows=[27] * 50, blocks=[_block('b1', '石狩ダミー')], items=[], route=['b1'])
        m.save(self.c, ishikari, 0, '検証者')
        other = m.warehouse2_seed()
        other['blocks'][0]['text'] = '倉庫二ダミー'
        m.save_warehouse(self.c, other, 0, '検証者')
        info = ishikari_route.info(self.c)
        names = [row['name'] for row in info['candidates']]
        self.assertIn('石狩ダミー', names)
        self.assertNotIn('倉庫二ダミー', names)
        self.assertEqual(info['route'], ['b1'])


class WarehouseHTTPTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = Path(cls.tmp.name) / 'desk.sqlite3'
        cls.template = Path(cls.tmp.name) / 'template.xlsx'
        book = openpyxl.Workbook()
        book.active['A1'] = 'ISHIKARI_TEMPLATE_MARKER'
        book.create_sheet('list')
        book.save(cls.template)
        cls.patches = [
            mock.patch.object(m, 'SEED_PATH', MISSING_SEED),
            mock.patch.object(m, 'TEMPLATE_XLSX', cls.template),
            mock.patch.object(server, 'ensure_stock', lambda: None),
        ]

        class Handler(server.Handler):
            def session_user(self, c, apply_view_as=True):
                self.view_as = None
                role = self.headers.get('X-Test-Role') or 'owner'
                user = dict(id=1, name='検証者', role=role, manage=0, overview=0, must_change=0)
                self.real_user = user
                return user

            def log_message(self, *args):
                pass

        for item in cls.patches:
            item.start()
        cls.http = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.host = '127.0.0.1:' + str(cls.http.server_address[1])
        cls.port = cls.http.server_address[1]
        cls.host_patch = mock.patch.object(server, 'ALLOWED_HOSTS', {cls.host})
        cls.db_patch = mock.patch.object(server, 'DB', cls.db)
        cls.host_patch.start()
        cls.db_patch.start()
        cls.thread = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.thread.join()
        cls.db_patch.stop()
        cls.host_patch.stop()
        for item in reversed(cls.patches):
            item.stop()
        cls.tmp.cleanup()

    def setUp(self):
        if self.db.is_file():
            with sqlite3.connect(self.db) as c:
                for name in (
                    'ishikari_shelf_layout', 'ishikari_shelf_history',
                    'shelf_layout_warehouses', 'shelf_layout_warehouse_history', 'shelf_layout_warehouse_names',
                ):
                    c.execute(f'DROP TABLE IF EXISTS {name}')

    def request(self, method, path, role='owner', body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        headers = {'X-Test-Role': role}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers['Content-Type'] = 'application/json'
            headers['X-Stock-Request'] = '1'
        conn.request(method, path, body=data, headers=headers)
        response = conn.getresponse()
        raw = response.read()
        status, disposition = response.status, response.getheader('Content-Disposition')
        conn.close()
        return status, raw, disposition

    def test_legacy_get_and_post_match_the_ishikari_api(self):
        status, raw, _ = self.request('GET', '/inventory/api/ishikari-2f')
        self.assertEqual(status, 200)
        body = json.loads(raw)
        self.assertEqual(set(body), LEGACY_KEYS)
        self.assertEqual(body['version'], 0)
        self.assertEqual(body['data']['blocks'], [])
        self.assertTrue(body['can_edit'])
        self.assertNotIn('shelf_layout_warehouses', _tables(self.db))
        data = body['data']
        data['blocks'] = [_block('b1', '石狩ダミー')]
        data['route'] = []
        status, raw, _ = self.request('POST', '/inventory/api/ishikari-2f', body={'version': 0, 'data': data})
        self.assertEqual(status, 200)
        saved = json.loads(raw)
        self.assertEqual(set(saved), LEGACY_KEYS)
        self.assertEqual((saved['version'], saved['data']['blocks'][0]['text']), (1, '石狩ダミー'))
        status, again, _ = self.request('GET', '/inventory/api/ishikari-2f?warehouse=ishikari-2f')
        self.assertEqual(json.loads(again)['data'], saved['data'])
        status, empty, _ = self.request('GET', '/inventory/api/ishikari-2f?warehouse=')
        self.assertEqual(status, 200)
        self.assertEqual(set(json.loads(empty)), LEGACY_KEYS)
        self.assertEqual(json.loads(empty)['version'], 1)
        status, raw, _ = self.request('POST', '/inventory/api/ishikari-2f', body={'action': 'rename', 'name': '別の名前'})
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(self.request('GET', '/inventory/api/ishikari-2f')[1])['version'], 1)
        self.assertEqual(json.loads(self.request('GET', '/inventory/api/ishikari-2f')[1])['data']['blocks'][0]['text'], '石狩ダミー')
        status, built, _ = self.request('GET', '/inventory/ishikari-2f.xlsx')
        self.assertEqual(status, 200)
        self.assertNotEqual(built, self.template.read_bytes())
        with sqlite3.connect(self.db) as c:
            c.execute('DELETE FROM ishikari_shelf_layout')
            c.execute('DELETE FROM ishikari_shelf_history')
        status, raw_template, _ = self.request('GET', '/inventory/ishikari-2f.xlsx')
        self.assertEqual(status, 200)
        self.assertEqual(raw_template, self.template.read_bytes())

    def test_unknown_warehouse_is_404_and_floor3_can_view_but_not_save(self):
        for path in (
            '/inventory/api/ishikari-2f?warehouse=other',
            '/inventory/ishikari-2f.xlsx?warehouse=other',
        ):
            self.assertEqual(self.request('GET', path)[0], 404, path)
        self.assertEqual(self.request('POST', '/inventory/api/ishikari-2f?warehouse=nope', body={'version': 0, 'data': {}})[0], 404)
        status, raw, _ = self.request('GET', '/inventory/api/ishikari-2f?warehouse=warehouse2', role='floor3')
        self.assertEqual(status, 200)
        body = json.loads(raw)
        self.assertFalse(body['can_edit'])
        self.assertEqual(body['version'], 0)
        self.assertEqual(len(body['data']['blocks']), 29)
        self.assertEqual(body['name'], '倉庫2')
        status, raw, _ = self.request(
            'POST', '/inventory/api/ishikari-2f?warehouse=warehouse2', role='floor3',
            body={'version': 0, 'data': body['data']})
        self.assertEqual(status, 403)
        status, raw, _ = self.request(
            'POST', '/inventory/api/ishikari-2f?warehouse=warehouse2', role='floor3',
            body={'action': 'rename', 'name': '現場の名前'})
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(self.request('GET', '/inventory/api/ishikari-2f?warehouse=warehouse2')[1])['name'], '倉庫2')
        self.assertEqual(json.loads(self.request('GET', '/inventory/api/ishikari-2f?warehouse=warehouse2')[1])['version'], 0)

    def test_warehouse2_save_conflict_rename_and_excel(self):
        status, raw, _ = self.request('GET', '/inventory/api/ishikari-2f?warehouse=warehouse2')
        body = json.loads(raw)
        self.assertEqual((body['version'], body['name'], len(body['data']['blocks'])), (0, '倉庫2', 29))
        self.assertTrue(all(block['text'] == '' for block in body['data']['blocks']))
        data = body['data']
        data['blocks'][0]['text'] = 'ダミー区画'
        status, raw, _ = self.request('POST', '/inventory/api/ishikari-2f?warehouse=warehouse2', body={'version': 0, 'data': data})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)['version'], 1)
        status, raw, _ = self.request('POST', '/inventory/api/ishikari-2f?warehouse=warehouse2', body={'version': 0, 'data': data})
        self.assertEqual(status, 409)
        self.assertEqual(json.loads(self.request('GET', '/inventory/api/ishikari-2f')[1])['version'], 0)
        self.assertEqual(json.loads(self.request('GET', '/inventory/api/ishikari-2f')[1])['data']['blocks'], [])
        for name in ('', '   ', 'あ' * 41):
            status, raw, _ = self.request(
                'POST', '/inventory/api/ishikari-2f?warehouse=warehouse2', body={'action': 'rename', 'name': name})
            self.assertEqual(status, 400, name)
        status, raw, _ = self.request(
            'POST', '/inventory/api/ishikari-2f?warehouse=warehouse2', body={'action': 'rename', 'name': '北倉庫'})
        self.assertEqual(status, 200)
        renamed = json.loads(raw)
        self.assertEqual((renamed['name'], renamed['version']), ('北倉庫', 1))
        self.assertEqual(json.loads(self.request('GET', '/inventory/api/ishikari-2f')[1])['data']['blocks'], [])
        self.assertNotIn('name', json.loads(self.request('GET', '/inventory/api/ishikari-2f')[1]))
        status, xlsx, disposition = self.request('GET', '/inventory/ishikari-2f.xlsx?warehouse=warehouse2')
        self.assertEqual(status, 200)
        self.assertNotEqual(xlsx, self.template.read_bytes())
        self.assertIn(quote('北倉庫_棚番号.xlsx'), disposition)
        book = openpyxl.load_workbook(io.BytesIO(xlsx))
        self.assertEqual([sheet.title for sheet in book.worksheets], ['配置図', '一覧'])
        self.assertEqual(book.worksheets[0].cell(1, 4).border.top.style, 'thin')
        self.assertNotIn('ISHIKARI_TEMPLATE_MARKER', xlsx.decode('latin1', errors='ignore'))


class WarehousePageTest(unittest.TestCase):
    def test_page_switch_markup_and_syntax(self):
        html = (ROOT / 'stock-desk/static/ishikari-2f.html').read_text(encoding='utf-8')
        js = (ROOT / 'stock-desk/static/ishikari-2f.js').read_text(encoding='utf-8')
        self.assertIn('ishikari-2f.js?v=20261216_warehouse_switch', html)
        self.assertNotIn('20261204_fit', html)
        self.assertIn('<select id="warehouse"', html)
        self.assertIn('>名前を変更<', html)
        self.assertIn('id="route-box"', html)
        self.assertIn("confirm('保存していない変更があります。倉庫を切り替えますか？')", js)
        self.assertIn("warehouseKey!==ISHIKARI_KEY", js)
        py_compile.compile(str(ROOT / 'ishikari_shelves.py'), doraise=True)
        py_compile.compile(str(ROOT / 'server.py'), doraise=True)
        subprocess.run(['node', '--check', str(ROOT / 'stock-desk/static/ishikari-2f.js')], check=True)

    def test_dom_switches_warehouse_with_dummy_responses(self):
        _ensure_jsdom()
        result = subprocess.run(['node', str(DOM_JS)], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('ok', result.stdout)


if __name__ == '__main__':
    unittest.main()
