"""顧客プロフィール新項目・会社詳細・Excel取込プレビュー・hasProducts（ダミーデータ）。"""
import base64
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'stock-desk'))
import stock
import excel_book
import common_customers as master
import test_web_request_settings as fixture
import web_requests as w
import web_request_organizations as org
import web_request_site_details as details


class CustomerProfileSaveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'stock.sqlite3'
        self.c = stock.connect(self.path)
        stock.initialize(self.c)

    def tearDown(self):
        self.c.close()
        self.tmp.cleanup()

    def test_save_and_omit_keeps_values(self):
        row = stock.save_customer(self.c, {
            'name': 'ダミー顧客甲', 'active': True,
            'tradeTypes': ['CL', 'レンタル'],
            'counterpartyCode': 'AB-01',
            'deliverySlipFormat': '3枚複写伝票',
            'deliverySlipNote': '複写で送付',
        })
        self.assertEqual(row['tradeTypes'], ['レンタル', 'CL'])
        self.assertEqual(row['counterpartyCode'], 'AB-01')
        self.assertEqual(row['deliverySlipFormat'], '3枚複写伝票')
        self.assertEqual(row['deliverySlipNote'], '複写で送付')
        kept = stock.save_customer(self.c, {'id': row['id'], 'name': 'ダミー顧客甲', 'address': '札幌'})
        self.assertEqual(kept['tradeTypes'], ['レンタル', 'CL'])
        self.assertEqual(kept['counterpartyCode'], 'AB-01')
        self.assertEqual(kept['deliverySlipFormat'], '3枚複写伝票')
        self.assertEqual(kept['address'], '札幌')

    def test_reject_bad_slip_and_trade(self):
        with self.assertRaisesRegex(ValueError, '納品書の形式'):
            stock.save_customer(self.c, {'name': '乙', 'deliverySlipFormat': 'A4'})
        with self.assertRaisesRegex(ValueError, '取引の種類'):
            stock.save_customer(self.c, {'name': '丙', 'tradeTypes': ['販売']})
        with self.assertRaisesRegex(ValueError, '相手先コード'):
            stock.save_customer(self.c, {'name': '丁', 'counterpartyCode': 'あ'})

    def test_old_customers_table_without_new_columns(self):
        self.c.executescript("""
            ALTER TABLE customers RENAME TO old_customers;
            CREATE TABLE customers(
              id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE,
              kana TEXT NOT NULL DEFAULT '', address TEXT NOT NULL DEFAULT '',
              phone TEXT NOT NULL DEFAULT '', contact TEXT NOT NULL DEFAULT '',
              active INTEGER NOT NULL DEFAULT 1,
              created_at TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL DEFAULT '',
              office_code TEXT NOT NULL DEFAULT '');
            INSERT INTO customers(id,name,kana,active)
            SELECT id,name,kana,active FROM old_customers;
            DROP TABLE old_customers;
        """)
        row = stock.save_customer(self.c, {
            'name': '旧表顧客', 'active': True,
            'tradeTypes': ['リース'], 'counterpartyCode': 'X-1',
            'deliverySlipFormat': '3枚複写伝票', 'deliverySlipNote': '注',
        })
        self.assertEqual(row['tradeTypes'], ['リース'])
        again = stock.customer_row(self.c, row['id'])
        self.assertEqual(again['deliverySlipFormat'], '3枚複写伝票')


class CompanyDetailsSaveTest(unittest.TestCase):
    def setUp(self):
        self.f = fixture.SettingsTest()
        self.f.setUp()
        self.c, self.path, self.owner = self.f.c, self.f.path, self.f.owner
        with closing(stock.connect(self.path)) as s, s:
            cols = {r['name'] for r in s.execute('PRAGMA table_info(customers)')}
            for name in ('address', 'phone', 'contact', 'created_at', 'updated_at', 'office_code'):
                if name not in cols:
                    default = "'t'" if name in ('created_at', 'updated_at') else "''"
                    s.execute('ALTER TABLE customers ADD COLUMN %s TEXT NOT NULL DEFAULT %s' % (name, default))
            stock.ensure_customer_profile_columns(s)
        org_payload = dict(nodes=[
            dict(id='company', parent_id=None, kind='company', name='顧客A', customer_id=1),
            dict(id='area', parent_id='company', kind='region', name='地区', customer_id=1),
            dict(id='site', parent_id='area', kind='site', name='札幌店', customer_id=1, site_type='店舗'),
        ], customer_scopes=[], staff_scopes=[])
        w.save(self.c, self.path, dict(
            action='organization', organization=org_payload, version=org.read(self.c)['version']
        ), self.owner)

    def tearDown(self):
        self.f.tearDown()

    def _base(self, loaded, **extra):
        body = dict(
            action='save_site_details', customer_id=1, node_id='company',
            orgVersion=loaded['orgVersion'], customerUpdatedAt=loaded['customerUpdatedAt'],
            customerCode=loaded['customer']['customerCode'],
            officialName='顧客A本社', kana='', postalCode='060', address='札幌',
            phone='', fax='', contact='', email='', memo='メモ',
        )
        body.update(extra)
        return body

    def test_company_saves_profile_without_trade_or_non_destination_delivery(self):
        # 拠点がある会社は届け先ではないので配送を送っても会社ノードへは書かない。tradeTypes も無視。
        with closing(stock.connect(self.path)) as s, s:
            stock.save_customer(s, {'id': 1, 'name': '顧客A', 'tradeTypes': ['リース']})
        loaded = w.save(self.c, self.path, dict(action='load_site_details', customer_id=1), self.owner)
        saved = w.save(self.c, self.path, self._base(loaded,
            tradeTypes=['レンタル', 'CL'], counterpartyCode='CP-9',
            deliverySlipFormat='3枚複写伝票', deliverySlipNote='補足',
            deliveryMethod='自社集配', collectionDays=['月', '水'],
        ), self.owner)
        self.assertEqual(saved['customer']['tradeTypes'], ['リース'])
        self.assertEqual(saved['customer']['counterpartyCode'], 'CP-9')
        self.assertEqual(saved['customer']['deliverySlipFormat'], '3枚複写伝票')
        company = next(n for n in saved['nodes'] if n['kind'] == 'company')
        self.assertEqual(company.get('delivery_method') or '', '')

    def test_company_and_site_save_delivery_car(self):
        loaded = w.save(self.c, self.path, dict(action='load_site_details', customer_id=1), self.owner)
        company = w.save(self.c, self.path, self._base(loaded, deliveryCar='3号車'), self.owner)
        company_node = next(n for n in company['nodes'] if n['kind'] == 'company')
        self.assertEqual(company_node.get('delivery_car'), '3号車')
        site = w.save(self.c, self.path, dict(
            action='save_site_details', customer_id=1, node_id='site',
            orgVersion=company['orgVersion'], customerUpdatedAt=company['customerUpdatedAt'],
            officialName='札幌店', kana='', postalCode='061', address='北区',
            phone='', fax='', contact='', email='', memo='',
            deliveryCar='',
        ), self.owner)
        site_node = next(n for n in site['nodes'] if n['id'] == 'site')
        self.assertEqual(site_node.get('delivery_car'), '')
        kept = next(n for n in site['nodes'] if n['kind'] == 'company')
        self.assertEqual(kept.get('delivery_car'), '3号車')
        filled = w.save(self.c, self.path, dict(
            action='save_site_details', customer_id=1, node_id='site',
            orgVersion=site['orgVersion'], customerUpdatedAt=site['customerUpdatedAt'],
            officialName='札幌店', kana='', postalCode='061', address='北区',
            phone='', fax='', contact='', email='', memo='',
            deliveryCar='5号車',
        ), self.owner)
        self.assertEqual(next(n for n in filled['nodes'] if n['id'] == 'site').get('delivery_car'), '5号車')

    def test_site_saves_delivery_and_slip_without_touching_company(self):
        with closing(stock.connect(self.path)) as s, s:
            stock.save_customer(s, {
                'id': 1, 'name': '顧客A', 'tradeTypes': ['リース'],
                'counterpartyCode': 'KEEP', 'deliverySlipFormat': '3枚複写伝票',
                'deliverySlipNote': '残す',
            })
        loaded = w.save(self.c, self.path, dict(action='load_site_details', customer_id=1), self.owner)
        company = w.save(self.c, self.path, self._base(loaded,
            counterpartyCode='KEEP', deliverySlipFormat='3枚複写伝票', deliverySlipNote='残す',
        ), self.owner)
        site = w.save(self.c, self.path, dict(
            action='save_site_details', customer_id=1, node_id='site',
            orgVersion=company['orgVersion'], customerUpdatedAt=company['customerUpdatedAt'],
            officialName='札幌店', kana='', postalCode='061', address='北区',
            phone='', fax='', contact='', email='', memo='店',
            deliverySlipFormatSource='custom', deliverySlipFormat='',
            barcodeLabelLayoutSource='company',
            counterpartyCode='NOPE', deliverySlipNote='消す',
            deliveryMethod='ヤマト便', collectionDays=[],
        ), self.owner)
        self.assertEqual(site['customer']['tradeTypes'], ['リース'])
        self.assertEqual(site['customer']['counterpartyCode'], 'KEEP')
        self.assertEqual(site['customer']['deliverySlipNote'], '残す')
        self.assertEqual(site['customer']['deliverySlipFormat'], '3枚複写伝票')
        site_node = next(n for n in site['nodes'] if n['id'] == 'site')
        self.assertEqual(site_node.get('delivery_method'), 'ヤマト便')
        self.assertNotIn('trade_types', site_node)
        self.assertEqual(site_node.get('delivery_slip_format'), '')


class ExcelImportPreviewTest(unittest.TestCase):
    def setUp(self):
        self.f = fixture.SettingsTest()
        self.f.setUp()
        with closing(stock.connect(self.f.path)) as c, c:
            c.executescript("""ALTER TABLE customers RENAME TO old_customers;
CREATE TABLE customers(id INTEGER PRIMARY KEY,name TEXT NOT NULL UNIQUE,kana TEXT NOT NULL DEFAULT '',address TEXT NOT NULL DEFAULT '',phone TEXT NOT NULL DEFAULT '',contact TEXT NOT NULL DEFAULT '',active INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL DEFAULT '',updated_at TEXT NOT NULL DEFAULT '',office_code TEXT NOT NULL DEFAULT '');
INSERT INTO customers(id,name,kana,active) SELECT id,name,kana,active FROM old_customers;
DROP TABLE old_customers;""")

    def tearDown(self):
        self.f.tearDown()

    def test_blank_cells_preserve_and_preview_does_not_save(self):
        row = master.save(self.f.path, self.f.owner, dict(
            name='共通顧客', kana='キョウツウ', address='住所A', phone='011', contact='窓口',
            officeCode='101', active=True, tradeTypes=['レンタル'], counterpartyCode='Z-1',
            deliverySlipFormat='3枚複写伝票',
        ))
        headers = [x[0] for x in master.COLUMNS]
        self.assertNotIn('取引の種類', headers)
        blob = excel_book.workbook([('顧客', headers, [[
            row['id'], '共通顧客', '', '', '', '', '', '使用中', '', '',
        ]])])
        preview = master.import_preview(self.f.path, self.f.owner, dict(file=base64.b64encode(blob).decode()))
        self.assertEqual(preview['updated'], 1)
        self.assertEqual(preview['errors'], [])
        with closing(stock.connect(self.f.path)) as s:
            before = stock.customer_row(s, row['id'])
        self.assertEqual(before['address'], '住所A')
        self.assertEqual(before['tradeTypes'], ['レンタル'])
        result = master.import_excel(self.f.path, self.f.owner, dict(file=base64.b64encode(blob).decode()))
        self.assertEqual(result['updated'], 1)
        with closing(stock.connect(self.f.path)) as s:
            after = stock.customer_row(s, row['id'])
        self.assertEqual(after['address'], '住所A')
        self.assertEqual(after['phone'], '011')
        self.assertEqual(after['contact'], '窓口')
        self.assertEqual(after['officeCode'], '101')
        self.assertEqual(after['tradeTypes'], ['レンタル'])
        self.assertEqual(after['counterpartyCode'], 'Z-1')

    def test_old_excel_trade_column_is_ignored(self):
        headers = [x[0] for x in master.COLUMNS] + ['取引の種類']
        blob = excel_book.workbook([('顧客', headers, [[
            '', '新規ダミー', '', '', '', '', '', '使用中', '', '', '販売',
        ]])])
        preview = master.import_preview(self.f.path, self.f.owner, dict(file=base64.b64encode(blob).decode()))
        self.assertEqual(preview['errors'], [])
        result = master.import_excel(self.f.path, self.f.owner, dict(file=base64.b64encode(blob).decode()))
        self.assertEqual(result['created'], 1)
        with closing(stock.connect(self.f.path)) as s:
            row = s.execute("SELECT trade_types FROM customers WHERE name='新規ダミー'").fetchone()
            self.assertTrue(row)
            self.assertEqual(row['trade_types'] or '', '')


class BootstrapHasProductsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'stock.sqlite3'
        self.c = stock.connect(self.path)
        stock.initialize(self.c)
        self.with_cp = stock.save_customer(self.c, {'name': '取扱あり', 'active': True})['id']
        self.without = stock.save_customer(self.c, {'name': '取扱なし', 'active': True})['id']
        t = '2026-01-01T00:00:00'
        self.c.execute(
            "INSERT INTO products(code,name,color,active,created_at,updated_at) VALUES('P','品','',1,?,?)",
            (t, t),
        )
        pid = self.c.execute('SELECT id FROM products').fetchone()['id']
        self.c.execute(
            "INSERT INTO customer_products(customer_id,product_id,embroidery,is_standard,active,created_at,updated_at) "
            "VALUES(?,?, '',0,0,?,?)",
            (self.with_cp, pid, t, t),
        )
        self.c.commit()

    def tearDown(self):
        self.c.close()
        self.tmp.cleanup()

    def test_has_products_flag(self):
        boot = stock.bootstrap(self.c)
        by_id = {c['id']: c for c in boot['customers']}
        self.assertTrue(by_id[self.with_cp]['hasProducts'])
        self.assertFalse(by_id[self.without]['hasProducts'])


class CompanyDetailsDomTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        cls._pw = sync_playwright().start()
        cls.browser = cls._pw.chromium.launch(headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._pw.stop()

    def test_company_fields_visible_and_payload(self):
        import re
        css = (ROOT / 'request-web.css').read_text(encoding='utf-8')
        webjs = (ROOT / 'request-web.js').read_text(encoding='utf-8')

        def extract(src, name):
            m = re.search(r'(?:async\s+)?function %s\b' % re.escape(name), src)
            self.assertTrue(m, name)
            start = m.start()
            rest = src[start:]
            n = re.search(r'\n(?:async\s+)?function |\nwindow\.', rest[10:])
            return rest if not n else rest[:10 + n.start()]

        html = '''<!doctype html><meta charset="utf-8"><style>__CSS__</style>
        <body><section id="settings"></section></body>'''
        page = self.browser.new_page()
        page.set_content(html.replace('__CSS__', css.replace('</', '<\\/')))
        page.evaluate('() => { window.$ = s => document.querySelector(s); }')
        names = [
            'ensureDetailsPage', 'deliverySummary', 'detailsMsLabel',
            'syncDetailsDaysBtn', 'syncDetailsDaysEnabled', 'formatSlipFormat', 'formatBarcodeLayout',
            'siteProfileResolved', 'syncSiteProfileEnabled', 'syncSiteDaysBtn', 'syncSiteDaysEnabled',
            'fillSiteProfileForm', 'syncBulkDaysBtn', 'syncBulkDeliveryFields',
            'fillBulkSiteChecks', 'syncBulkSitesBtn', 'fillDetailsForm', 'bindDetailsPage',
            'saveSiteDetails', 'companyPersonnel',
        ]
        stubs = '''
          var detailsDirty=false, detailsNodeId=null, mode=\'details\', detailsBarcodeLayout=null;
          var data={customers:[],organizations:{nodes:[],version:1}};
          function cid(){return 1}
          function detailsCustomer(){return data.customers.find(c=>c.id===1)}
          function detailsNodes(){return data.organizations.nodes}
          function leaveDetails(){return true}
          function openDetailsNode(){}
          function renderDetailsList(){}
          function notify(){}
          function loadBarcodeLabelJs(){return Promise.resolve()}
          function loadCollectionDaysImportJs(){return Promise.resolve()}
          function clearBarcodeMountHost(){}
          function mountDetailsBarcodeLabel(){}
          function mountSiteBarcodeLabel(){}
          var lastPayload=null;
          async function api(payload){lastPayload=payload;return {customer:Object.assign({},detailsCustomer(),payload),nodes:data.organizations.nodes,orgVersion:1}}
          window.__last=()=>lastPayload;
          window.__setDetailsNode=id=>{detailsNodeId=id};
          window.__fillCompany=()=>{
            data.customers=[{id:1,name:\'会社\',kana:\'\',customerCode:\'C0001\',postalCode:\'\',address:\'\',phone:\'\',fax:\'\',contact:\'\',email:\'\',memo:\'\',
              counterpartyCode:\'A-1\',deliverySlipFormat:\'3枚複写伝票\',deliverySlipNote:\'注\',barcodeLabelLayout:null,updatedAt:\'t\'}];
            data.organizations.nodes=[
              {id:\'co\',kind:\'company\',customer_id:1,name:\'会社\',personnel_registration:true,delivery_method:\'自社集配\',collection_days:[\'火\']},
              {id:\'si\',kind:\'site\',customer_id:1,name:\'拠点\',delivery_method:\'福山便\',collection_days:[]}
            ];
            fillDetailsForm(data.organizations.nodes[0], data.customers[0]);
          };
          window.__fillSite=()=>fillDetailsForm(data.organizations.nodes[1], data.customers[0]);
        '''
        page.add_script_tag(content=stubs + '\n' + '\n'.join(extract(webjs, n) for n in names) + '\nensureDetailsPage();bindDetailsPage();document.getElementById("details").hidden=false;')
        page.evaluate('() => window.__fillCompany()')
        self.assertFalse(page.evaluate('() => document.getElementById("details-company-extra").hidden'))
        self.assertTrue(page.evaluate('() => !document.getElementById("details-trade-btn")'))
        self.assertFalse(page.evaluate('() => document.getElementById("details-company-delivery-wrap").hidden'))
        page.evaluate('() => window.__setDetailsNode("co")')
        page.locator('#details-save').click()
        page.wait_for_function('() => window.__last()')
        payload = page.evaluate('() => window.__last()')
        self.assertNotIn('tradeTypes', payload)
        self.assertEqual(payload['deliveryMethod'], '自社集配')
        self.assertIn('火', payload['collectionDays'])
        page.evaluate('() => window.__fillSite()')
        self.assertTrue(page.evaluate('() => document.getElementById("details-company-extra").hidden'))
        self.assertFalse(page.evaluate('() => document.getElementById("details-site-profile").hidden'))
        self.assertIn('会社と同じ', page.locator('#details-site-profile-hint').inner_text())
        self.assertTrue(page.evaluate('() => !!document.getElementById("details-site-delivery-method")'))
        page.close()


class DeskTemplateOmitsCustomersTest(unittest.TestCase):
    def test_template_flag(self):
        sheets = excel_book.read_sheets(excel_book.template(include_customers=False))
        self.assertNotIn('顧客', sheets)
        sheets2 = excel_book.read_sheets(excel_book.template())
        self.assertIn('顧客', sheets2)


if __name__ == '__main__':
    unittest.main()
