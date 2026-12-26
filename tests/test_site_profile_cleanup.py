"""取引削除・配送は届け先のみ・納品書／バーコードの拠点個別。"""
from __future__ import annotations

import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import stock
import test_web_request_settings as fixture
import web_request_clear_trade_types as clear_trades
import web_request_delivery as delivery
import web_request_organizations as org
import web_request_site_profile as profile
import web_requests as w

ROOT = Path(__file__).resolve().parents[1]


class ClearTradeTypesMigrationTest(unittest.TestCase):
    def test_clears_customer_and_site_trade_types_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'stock.sqlite3'
            with closing(stock.connect(path)) as s, s:
                stock.initialize(s)
                stock.ensure_customer_profile_columns(s)
                row = stock.save_customer(s, {'name': 'ダミー顧客甲', 'active': True, 'tradeTypes': ['レンタル', 'CL']})
                cid = row['id']
            self.assertEqual(clear_trades.clear_customer_trade_types(path), 1)
            self.assertEqual(clear_trades.clear_customer_trade_types(path), 0)
            with closing(stock.connect(path)) as s:
                cleared = s.execute('SELECT trade_types FROM customers WHERE id=?', (cid,)).fetchone()
                self.assertEqual(cleared['trade_types'] or '', '')

        f = fixture.SettingsTest()
        f.setUp()
        self.addCleanup(f.tearDown)
        # validate は trade_types を落とすので、既存データ相当を DB へ直接書く
        import json
        raw = dict(nodes=[
            dict(id='company', parent_id=None, kind='company', name='顧客A', customer_id=1),
            dict(id='site', parent_id='company', kind='site', name='本店', customer_id=1, site_type='店舗',
                 trade_types=['レンタル'], delivery_slip_format='', delivery_method='福山便',
                 collection_days=[], barcode_label_layout=dict(version=1, template='emp', size='50x24', rows=[
                     {'type': 'text', 'cells': [{'field': 'size', 'bold': False, 'size_pt': 8, 'align': 'left'}]},
                 ])),
        ], customer_scopes=[], staff_scopes=[], request_pages=[])
        before_row = f.c.execute('SELECT version FROM web_request_org_settings WHERE id=1').fetchone()
        before = before_row['version'] if before_row else 0
        with f.c:
            f.c.execute(
                'UPDATE web_request_org_settings SET payload=?, version=? WHERE id=1',
                (json.dumps(raw, ensure_ascii=False), before),
            )
        org.migrate_strip_site_trade_types(f.c)
        mid = org.read(f.c)
        site = next(n for n in mid['nodes'] if n['id'] == 'site')
        self.assertNotIn('trade_types', site)
        self.assertEqual(site['delivery_slip_format'], '')
        self.assertEqual(site['delivery_method'], '福山便')
        self.assertEqual(site['barcode_label_layout']['size'], '50x24')
        self.assertGreater(mid['version'], before)
        org.migrate_strip_site_trade_types(f.c)
        self.assertEqual(org.read(f.c)['version'], mid['version'])


class ResolveDeliveryNoWalkTest(unittest.TestCase):
    def test_does_not_walk_parent(self):
        nodes = [
            dict(id='company', parent_id=None, kind='company', delivery_method='自社集配', collection_days=['月']),
            dict(id='area', parent_id='company', kind='region', delivery_method='ヤマト便', collection_days=[]),
            dict(id='shop', parent_id='area', kind='site', delivery_method='', collection_days=[]),
            dict(id='own', parent_id='area', kind='site', delivery_method='佐川便', collection_days=[]),
        ]
        self.assertEqual(delivery.resolve_delivery(nodes, 'shop'), ('', []))
        self.assertEqual(delivery.resolve_delivery(nodes, 'own'), ('佐川便', []))
        self.assertEqual(delivery.resolve_delivery(nodes, 'company'), ('自社集配', ['月']))


class SiteSlipBarcodeTest(unittest.TestCase):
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
            dict(id='site', parent_id='company', kind='site', name='札幌店', customer_id=1, site_type='店舗'),
            dict(id='site2', parent_id='company', kind='site', name='旭川店', customer_id=1, site_type='店舗'),
        ], customer_scopes=[], staff_scopes=[])
        w.save(self.c, self.path, dict(
            action='organization', organization=org_payload, version=org.read(self.c)['version']
        ), self.owner)

    def tearDown(self):
        self.f.tearDown()

    def _company(self, loaded, **extra):
        body = dict(
            action='save_site_details', customer_id=1, node_id='company',
            orgVersion=loaded['orgVersion'], customerUpdatedAt=loaded['customerUpdatedAt'],
            customerCode=loaded['customer']['customerCode'],
            officialName='顧客A本社', kana='', postalCode='060', address='札幌',
            phone='', fax='', contact='', email='', memo='',
        )
        body.update(extra)
        return body

    def test_slip_and_barcode_inherit_vs_explicit(self):
        company = dict(deliverySlipFormat='3枚複写伝票', barcodeLabelLayout=None)
        site = dict(id='site', kind='site')
        resolved = profile.resolve_site_profile(site, company)
        self.assertTrue(resolved['deliverySlipFormatInherited'])
        self.assertTrue(resolved['barcodeLabelLayoutInherited'])
        self.assertEqual(resolved['deliverySlipFormat'], '3枚複写伝票')
        site['delivery_slip_format'] = ''
        site['barcode_label_layout'] = dict(version=1, template='emp', size='50x26', rows=[
            {'type': 'text', 'cells': [{'field': 'customer_name', 'bold': False, 'size_pt': 7, 'align': 'left'}]},
        ])
        resolved = profile.resolve_site_profile(site, company)
        self.assertFalse(resolved['deliverySlipFormatInherited'])
        self.assertEqual(resolved['deliverySlipFormat'], '')
        self.assertFalse(resolved['barcodeLabelLayoutInherited'])
        self.assertEqual(resolved['barcodeLabelLayout']['size'], '50x26')

    def test_site_save_and_bulk(self):
        loaded = w.save(self.c, self.path, dict(action='load_site_details', customer_id=1), self.owner)
        layout = dict(version=1, template='emp', size='50x24', rows=[
            {'type': 'text', 'cells': [{'field': 'size', 'bold': False, 'size_pt': 8, 'align': 'left'}]},
        ])
        company = w.save(self.c, self.path, self._company(loaded,
            deliverySlipFormat='3枚複写伝票', barcodeLabelLayout=layout,
        ), self.owner)
        site = w.save(self.c, self.path, dict(
            action='save_site_details', customer_id=1, node_id='site',
            orgVersion=company['orgVersion'], customerUpdatedAt=company['customerUpdatedAt'],
            officialName='札幌店', kana='', postalCode='061', address='北区',
            phone='', fax='', contact='', email='', memo='',
            deliverySlipFormatSource='custom', deliverySlipFormat='',
            barcodeLabelLayoutSource='custom', barcodeLabelLayout=layout,
            deliveryMethod='自社集配', collectionDays=['火'],
        ), self.owner)
        self.assertEqual(site['customer']['deliverySlipFormat'], '3枚複写伝票')
        node = next(n for n in site['nodes'] if n['id'] == 'site')
        self.assertEqual(node['delivery_slip_format'], '')
        self.assertEqual(node['barcode_label_layout']['size'], '50x24')
        self.assertEqual(node['delivery_method'], '自社集配')
        self.assertEqual(node['collection_days'], ['火'])

        with self.assertRaisesRegex(ValueError, '確認'):
            w.save(self.c, self.path, dict(
                action='bulk_site_profile', customer_id=1, orgVersion=site['orgVersion'],
                siteIds=['site2'], slipAction='overwrite', deliverySlipFormat='',
                barcodeAction='keep', deliveryAction='keep',
            ), self.owner)
        bulk = w.save(self.c, self.path, dict(
            action='bulk_site_profile', customer_id=1, orgVersion=site['orgVersion'],
            siteIds=['site2'], slipAction='overwrite', deliverySlipFormat='',
            barcodeAction='inherit', deliveryAction='overwrite',
            deliveryMethod='福山便', collectionDays=[], confirmed=True,
        ), self.owner)
        site2 = next(n for n in bulk['nodes'] if n['id'] == 'site2')
        self.assertEqual(site2['delivery_slip_format'], '')
        self.assertNotIn('barcode_label_layout', site2)
        self.assertEqual(site2['delivery_method'], '福山便')
        self.assertEqual(bulk['customer']['deliverySlipFormat'], '3枚複写伝票')


class CompanyDestinationDeliveryTest(unittest.TestCase):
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

    def tearDown(self):
        self.f.tearDown()

    def test_company_without_sites_can_save_delivery(self):
        w.save(self.c, self.path, dict(action='organization', organization=dict(nodes=[
            dict(id='company', parent_id=None, kind='company', name='顧客A', customer_id=1),
        ], customer_scopes=[], staff_scopes=[]), version=0), self.owner)
        loaded = w.save(self.c, self.path, dict(action='load_site_details', customer_id=1), self.owner)
        saved = w.save(self.c, self.path, dict(
            action='save_site_details', customer_id=1, node_id='company',
            orgVersion=loaded['orgVersion'], customerUpdatedAt=loaded['customerUpdatedAt'],
            customerCode=loaded['customer']['customerCode'],
            officialName='顧客A', kana='', postalCode='060', address='札幌',
            phone='', fax='', contact='', email='', memo='',
            deliveryMethod='ヤマト便', collectionDays=[],
        ), self.owner)
        company = next(n for n in saved['nodes'] if n['kind'] == 'company')
        self.assertEqual(company['delivery_method'], 'ヤマト便')


class SourceHooksTest(unittest.TestCase):
    def test_hooks(self):
        js = (ROOT / 'request-web.js').read_text(encoding='utf-8')
        orgjs = (ROOT / 'request-organizations.js').read_text(encoding='utf-8')
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        html = (ROOT / 'request-web.html').read_text(encoding='utf-8')
        rental = (ROOT / 'rental_management/app.js').read_text(encoding='utf-8')
        self.assertNotIn('tradeTypes', js)
        self.assertNotIn('org-delivery-bulk', orgjs)
        self.assertIn('bulk_site_profile', js)
        self.assertIn('20261227_contract_diagram_compact', server)
        self.assertIn('customer-directory.js', server)
        self.assertIn('customer-directory.js?v=20261224_directory_select', html)
        self.assertIn('wearer_site_id', (ROOT / 'rental_management/service.py').read_text(encoding='utf-8'))
        self.assertIn('resolveUnitBarcodeLayout', rental)
        rental_html = (ROOT / 'rental_management/index.html').read_text(encoding='utf-8')
        self.assertNotIn('pick-show-unset', rental_html)
        self.assertIn('id="customer-list"', rental_html)


if __name__ == '__main__':
    unittest.main()
