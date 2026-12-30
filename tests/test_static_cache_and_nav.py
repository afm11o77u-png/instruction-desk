"""静的ファイルのキャッシュと、工場フラグ読み込み中の画面移動（ダミーデータのみ）。"""
import json
import sqlite3
import tempfile
import threading
import time
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import auth
import cleaning_sort
import rental_management
import server
import web_requests
from rental_management import service as rental

ROOT = Path(__file__).resolve().parents[1]
IMMUTABLE = 'public, max-age=31536000, immutable'


class StaticCacheAndNavTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.desk = self.root / 'desk.sqlite3'
        self.stock = self.root / 'stock.sqlite3'
        self.rental = self.root / 'rental.sqlite3'
        self.sort = self.root / 'cleaning_sort.sqlite3'
        with sqlite3.connect(self.desk) as desk:
            desk.row_factory = sqlite3.Row
            desk.execute('CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY, x TEXT)')
            auth.schema(desk)
            web_requests.schema(desk)
            desk.execute(
                "INSERT INTO users(login,name,password,role,manage,overview,active,must_change,version) VALUES(?,?,?,?,?,?,1,0,1)",
                ('floor@example.com', '現場担当', 'hash', 'floor', 0, 0),
            )
            self.token = 'nav-session-token'
            desk.execute(
                'INSERT INTO sessions(token,user_id,expires,view_as) VALUES(?,?,?,?)',
                (auth.digest(self.token), 1, time.time() + 3600, ''),
            )
            desk.commit()
        with sqlite3.connect(self.stock) as stock:
            stock.executescript("""
            CREATE TABLE customers(id INTEGER, name TEXT, active INTEGER, kana TEXT DEFAULT '');
            CREATE TABLE products(id INTEGER, code TEXT, name TEXT, color TEXT, active INTEGER, merged_into_id INTEGER, category TEXT);
            CREATE TABLE product_sizes(id INTEGER, product_id INTEGER, label TEXT, sort_order INTEGER);
            CREATE TABLE customer_products(id INTEGER, customer_id INTEGER, product_id INTEGER, embroidery TEXT, active INTEGER);
            INSERT INTO customers(id, name, active) VALUES(1, '顧客A', 1);
            INSERT INTO products VALUES(1, 'A01', '白衣', '白', 1, NULL, '制服');
            INSERT INTO product_sizes VALUES(1, 1, 'M', 1);
            INSERT INTO customer_products VALUES(10, 1, 1, '', 1);
            """)
        rental_management.initialize(self.rental)
        cleaning_sort.initialize(self.sort)
        owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        data = dict(
            customers=[dict(id=1, name='顧客A')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='')],
            sites=[dict(id='site1', customer_id=1, name='札幌店')],
            presets=[],
        )
        contract = rental.save(self.rental, data, owner, dict(entity='contract', customer_id=1, name='通常契約', kind='個人レンタル', start_date='2026-01-01', active=True, service_type='レンタル', lines=[dict(customer_product_id=10, quantity=2)]))['id']
        wearer = rental.save(self.rental, data, owner, dict(entity='wearer', customer_id=1, employee_code='EMP01', name='着用者A', status='在籍', contract_id=contract, site_id='site1'))['id']
        unit = rental.save(self.rental, data, owner, dict(entity='unit', customer_id=1, barcode='UNIT001', customer_product_id=10, size='M', status='待機'))['id']
        rental.save(self.rental, data, owner, dict(entity='loan', action='issue', unit_id=unit, wearer_id=wearer, contract_id=contract, issued_date='2026-11-01'))
        cleaning_sort.factory_flag_set(self.sort, self.rental, self.stock, None, dict(id=1, name='現場担当', role='floor', manage=0, must_change=0), 'UNIT001', '修理中')

        class Handler(server.Handler):
            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.host = '127.0.0.1:' + str(self.http.server_address[1])
        self.patches = [
            patch.object(server, 'DB', self.desk),
            patch.object(server, 'STOCK_DB', self.stock),
            patch.object(server, 'RENTAL_DB', self.rental),
            patch.object(server, 'CLEANING_SORT_DB', self.sort),
            patch.object(server, 'ALLOWED_HOSTS', {self.host}),
            patch.object(server, 'ALLOWED_ORIGINS', {'http://' + self.host}),
        ]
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
        self.temp.cleanup()

    def request(self, path, cookie=True):
        conn = HTTPConnection('127.0.0.1', self.http.server_address[1], timeout=10)
        headers = {'Host': self.host}
        if cookie:
            headers['Cookie'] = 'desk_session=' + self.token
        conn.request('GET', path, headers=headers)
        response = conn.getresponse()
        body = response.read()
        headers_out = {key: response.getheader(key) for key in ('Cache-Control', 'Content-Type')}
        status = response.status
        conn.close()
        return status, headers_out, body

    def test_versioned_css_js_are_cacheable(self):
        for path in (
            '/cleaning-sort.css?v=20261231_scope_bar_scan_history',
            '/factory-flags.js?v=20261231_scan_history',
            '/cleaning-sort-action-history.js?v=20261231_scan_history',
            '/view-as.css?v=20261230_nav_cache',
            '/view-as-banner.js?v=20261230_nav_cache',
            '/workspace-switcher.js?v=20261230_ga_subcontractors',
        ):
            status, headers, body = self.request(path, cookie=False)
            self.assertEqual(status, 200, path)
            self.assertEqual(headers['Cache-Control'], IMMUTABLE, path)
            self.assertTrue(body)

    def test_unversioned_static_html_and_api_stay_no_store(self):
        for path in (
            '/cleaning-sort.css',
            '/factory-flags.js',
            '/view-as.css',
            '/view-as-banner.js',
        ):
            status, headers, _ = self.request(path, cookie=False)
            self.assertEqual(status, 200, path)
            self.assertEqual(headers['Cache-Control'], 'no-store', path)
        status, headers, body = self.request('/cleaning-sort/returns')
        self.assertEqual(status, 200)
        self.assertEqual(headers['Cache-Control'], 'no-store')
        self.assertIn('返却済にする', body.decode('utf-8'))
        status, headers, body = self.request('/factory-flags')
        self.assertEqual(status, 200)
        self.assertEqual(headers['Cache-Control'], 'no-store')
        self.assertIn('/cleaning-sort.css?v=20261231_scope_bar_scan_history', body.decode('utf-8'))
        status, headers, body = self.request('/api/factory-flags')
        self.assertEqual(status, 200, body)
        self.assertEqual(headers['Cache-Control'], 'no-store')
        self.assertEqual(json.loads(body)['rows'][0]['barcode'], 'UNIT001')
        status, headers, _ = self.request('/api/me')
        self.assertEqual(status, 200)
        self.assertEqual(headers['Cache-Control'], 'no-store')

    def test_logged_in_returns_page_during_factory_flag_list(self):
        started = threading.Event()
        release = threading.Event()
        original = cleaning_sort.factory_flag_list

        def slow_list(*args, **kwargs):
            started.set()
            release.wait(5)
            return original(*args, **kwargs)

        results = {}

        def load_list():
            results['list'] = self.request('/api/factory-flags')

        with patch.object(cleaning_sort, 'factory_flag_list', side_effect=slow_list):
            worker = threading.Thread(target=load_list)
            worker.start()
            self.assertTrue(started.wait(5))
            status, headers, body = self.request('/cleaning-sort/returns')
            results['returns'] = (status, headers, body)
            css_status, css_headers, _ = self.request('/cleaning-sort.css?v=20261231_scope_bar_scan_history', cookie=False)
            release.set()
            worker.join(5)
        self.assertEqual(results['returns'][0], 200, results['returns'][2])
        self.assertIn('返却済にする', results['returns'][2].decode('utf-8'))
        self.assertEqual(css_status, 200)
        self.assertEqual(css_headers['Cache-Control'], IMMUTABLE)
        self.assertEqual(results['list'][0], 200, results['list'][2])

    def test_returns_page_without_cookie_is_401(self):
        status, _, body = self.request('/cleaning-sort/returns', cookie=False)
        self.assertEqual(status, 401)
        self.assertIn('ログイン', body.decode('utf-8'))

    def test_cleaning_pages_version_view_as_assets(self):
        pages = (
            'cleaning-sort.html',
            'cleaning-sort-outbound.html',
            'factory-flags.html',
            'cleaning-sort-returns.html',
            'cleaning-sort-barcode-delete.html',
            'cleaning-sort-delivery-slips.html',
        )
        for name in pages:
            html = (ROOT / name).read_text(encoding='utf-8')
            self.assertIn('/view-as.css?v=20261230_nav_cache', html, name)
            self.assertIn('/view-as-banner.js?v=20261230_nav_cache', html, name)
            self.assertNotIn('href="/view-as.css"', html, name)
            self.assertNotIn('src="/view-as-banner.js"', html, name)


if __name__ == '__main__':
    unittest.main()
