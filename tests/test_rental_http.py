import http.client
import json
import sqlite3
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
import test_web_request_settings as fixtures
import server
import rental_management

class RentalHTTPTest(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.SettingsTest();self.fixture.setUp();self.root=Path(self.fixture.tmp.name)
        self.desk=self.root/'desk.sqlite3'
        target=sqlite3.connect(self.desk);self.fixture.c.backup(target);target.close()
        self.rental=self.root/'rental.sqlite3';rental_management.initialize(self.rental)
        class Handler(server.Handler):
            def session_user(self,c, apply_view_as=True):
                self.real_user=None; self.view_as=None
                role=self.headers.get('X-Test-Role')
                user=dict(id=1,name='検証者',role=role,manage=0,must_change=0) if role else None
                self.real_user=user
                return user
            def log_message(self,*args):pass
        self.http=ThreadingHTTPServer(('127.0.0.1',0),Handler);self.host='127.0.0.1:'+str(self.http.server_address[1]);self.url='http://'+self.host
        self.patches=[patch.object(server,'DB',self.desk),patch.object(server,'STOCK_DB',self.fixture.path),patch.object(server,'RENTAL_DB',self.rental),patch.object(server,'ALLOWED_HOSTS',{self.host}),patch.object(server,'ALLOWED_ORIGINS',{self.url})]
        for p in self.patches:p.start()
        self.thread=threading.Thread(target=self.http.serve_forever,daemon=True);self.thread.start()
    def tearDown(self):
        self.http.shutdown();self.http.server_close();self.thread.join()
        for p in reversed(self.patches):p.stop()
        self.fixture.tearDown()
    def request(self,path,role=None,body=None,desk_header=True,origin=None):
        headers={}
        if role:headers['X-Test-Role']=role
        if desk_header:headers['X-Desk-Request']='1'
        if origin:headers['Origin']=origin
        if body is not None:headers['Content-Type']='application/json'
        req=Request(self.url+path,data=json.dumps(body).encode() if body is not None else None,headers=headers)
        try:
            with urlopen(req,timeout=5) as response:return response.status,response.read()
        except HTTPError as e:return e.code,e.read()
    def test_page_assets_and_api_require_staff_login(self):
        for path in ['/customer-contracts','/rental','/rental/app.js','/api/rental/catalog','/api/rental/records?entity=summary']:
            self.assertEqual(self.request(path)[0],401)
            self.assertEqual(self.request(path,'floor')[0],403)
        self.assertEqual(self.request('/rental?embed=1','owner')[0],200)
        self.assertEqual(self.request('/customer-contracts','owner')[0],200)
        self.assertEqual(self.request('/customer-contracts','warehouse')[0],403)
        code,body=self.request('/api/rental/catalog','warehouse');self.assertEqual(code,200);self.assertFalse(json.loads(body)['canWrite'])
    def request_raw(self, path, role=None):
        conn = http.client.HTTPConnection(self.host, timeout=5)
        headers = {'X-Test-Role': role} if role else {}
        conn.request('GET', path, headers=headers)
        resp = conn.getresponse()
        status, location, body = resp.status, resp.getheader('Location'), resp.read()
        conn.close()
        return status, location, body
    def test_uniforms_page_auth_and_legacy_tab_redirect(self):
        for role, status in ((None, 401), ('floor', 403), ('owner', 302), ('warehouse', 302)):
            code, location, body = self.request_raw('/rental/uniforms', role)
            self.assertEqual(code, status, role)
            if status == 302:
                self.assertEqual(location, '/?module=info&view=barcode-issue')
            else:
                self.assertIsNone(location)
        for role in ('owner', 'warehouse'):
            code, location, body = self.request_raw('/rental/uniforms?embed=1', role)
            self.assertEqual(code, 200, role)
            self.assertIsNone(location)
            self.assertIn(b'id="customer-nav"', body)
            self.assertIn(b'data-tab="uniforms"', body)
            self.assertIn('hidden>バーコード発行</a>'.encode(), body)
        for tab in ('uniforms', 'wearers', 'units', 'loans'):
            code, location, _ = self.request_raw('/rental?tab=%s&customer_id=1' % tab, None)
            self.assertEqual(code, 401, tab)
            self.assertIsNone(location)
            code, location, _ = self.request_raw('/rental?tab=%s&customer_id=1' % tab, 'floor')
            self.assertEqual(code, 403, tab)
            self.assertIsNone(location)
            code, location, _ = self.request_raw('/rental?customer_id=1&tab=%s&next=https://evil.example' % tab, 'owner')
            self.assertEqual(code, 302, tab)
            self.assertEqual(location, '/rental/uniforms?customer_id=1')
            code, location, _ = self.request_raw('/rental?tab=%s&customer_id=1' % tab, 'warehouse')
            self.assertEqual(code, 302, tab)
            self.assertEqual(location, '/rental/uniforms?customer_id=1')
        code, location, _ = self.request_raw('/rental?tab=uniforms', 'owner')
        self.assertEqual(code, 302)
        self.assertEqual(location, '/rental/uniforms')
        from urllib.parse import quote
        for raw in ('1abc', '../evil', '1/2', ' 1'):
            code, location, _ = self.request_raw('/rental?tab=uniforms&customer_id=' + quote(raw, safe=''), 'owner')
            self.assertEqual(code, 302, raw)
            self.assertEqual(location, '/rental/uniforms')
        code, location, _ = self.request_raw('/rental?tab=home&customer_id=1', 'owner')
        self.assertEqual(code, 302)
        self.assertEqual(location, '/?module=desk&view=rental-home&tab=home&customer_id=1')
        code, location, _ = self.request_raw('/rental?tab=contracts', 'owner')
        self.assertEqual(code, 302)
        self.assertEqual(location, '/?module=desk&view=rental-home&tab=contracts')
        code, location, _ = self.request_raw('/rental?embed=1&tab=home&customer_id=1', 'owner')
        self.assertEqual(code, 200)
        self.assertIsNone(location)
    def test_post_rejects_readonly_and_missing_csrf_header(self):
        self.assertEqual(self.request('/api/rental/save','warehouse',{})[0],403)
        self.assertEqual(self.request('/api/rental/save','owner',{},desk_header=False)[0],403)
        self.assertEqual(self.request('/api/rental/save','owner',{},origin='http://outside.example')[0],403)
    def test_dedicated_database_persists_and_inventory_stays_unchanged(self):
        before=self.fixture.path.read_bytes()
        code,_=self.request('/api/rental/save','owner',dict(entity='unit',customer_id=1,barcode='TEST-INDIVIDUAL',customer_product_id=10,size='M',status='待機'),origin=self.url)
        self.assertEqual(code,200)
        code,body=self.request('/api/rental/records?entity=units','owner');self.assertEqual(code,200);self.assertEqual(json.loads(body)['total'],1)
        self.assertEqual(before,self.fixture.path.read_bytes())
    def test_warehouse_can_open_product_photo(self):
        import web_request_product_display as display
        desk = sqlite3.connect(self.desk)
        try:
            display.schema(desk)
            desk.execute(
                "INSERT INTO web_request_product_display(product_id,display_name,photo,photo_type,photo_version) VALUES(1,'',?,'image/jpeg',1)",
                (b'\xff\xd8\xff\xd9',),
            )
            desk.commit()
        finally:
            desk.close()
        self.assertEqual(self.request('/api/web-request/product-photo/1')[0], 403)
        self.assertEqual(self.request('/api/web-request/product-photo/1', 'floor')[0], 403)
        code, body = self.request('/api/web-request/product-photo/1', 'warehouse')
        self.assertEqual(code, 200)
        self.assertEqual(body, b'\xff\xd8\xff\xd9')
        self.assertEqual(self.request('/api/web-request/product-photo/1', 'owner')[0], 200)
        self.assertEqual(self.request('/api/web-request/product-photo/99', 'warehouse')[0], 404)
    def test_idcode_ignored_kids_accepts_single_kid_and_kids_array(self):
        code, body = self.request(
            '/api/rental/idcode-import/ignored-kids', 'owner',
            dict(action='add', kid=' SOLO '), origin=self.url,
        )
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)['ignored_kids'], ['SOLO'])
        code, body = self.request(
            '/api/rental/idcode-import/ignored-kids', 'owner',
            dict(action='add', kids=[' NOBODY ', '', 'OTHER', 'NOBODY', '  ', 'SOLO']),
            origin=self.url,
        )
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body), {'ok': True, 'ignored_kids': ['NOBODY', 'OTHER', 'SOLO']})
        code, body = self.request(
            '/api/rental/idcode-import/ignored-kids', 'owner',
            dict(action='add', kid='SOLO'), origin=self.url,
        )
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)['ignored_kids'], ['NOBODY', 'OTHER', 'SOLO'])
        code, body = self.request(
            '/api/rental/idcode-import/ignored-kids', 'owner',
            dict(action='remove', kid='SOLO'), origin=self.url,
        )
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)['ignored_kids'], ['NOBODY', 'OTHER'])
    def test_wearer_transfer_process_accepts_query_customer_id_string(self):
        code, body = self.request('/api/rental/wearer_transfer_process?customer_id=1', 'owner')
        self.assertEqual(code, 200)
        payload = json.loads(body)
        self.assertTrue(payload['ok'])
        self.assertEqual(payload['customer_id'], 1)
        for path in (
            '/api/rental/wearer_transfer_process',
            '/api/rental/wearer_transfer_process?customer_id=',
            '/api/rental/wearer_transfer_process?customer_id=all',
            '/api/rental/wearer_transfer_process?customer_id=0',
            '/api/rental/wearer_transfer_process?customer_id=abc',
            '/api/rental/wearer_transfer_process?customer_id=1a',
            '/api/rental/wearer_transfer_process?customer_id=12345678901',
        ):
            self.assertEqual(self.request(path, 'owner')[0], 400, path)
        self.assertEqual(self.request('/api/rental/wearer_transfer_process?customer_id=999', 'owner')[0], 403)

if __name__=='__main__':unittest.main()
