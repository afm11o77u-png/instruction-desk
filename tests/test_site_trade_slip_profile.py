"""拠点ごとの取引の種類・納品書の形式（会社と同じ／個別）。"""
from __future__ import annotations

import unittest
from contextlib import closing
from pathlib import Path

import stock
import test_web_request_settings as fixture
import web_request_organizations as org
import web_request_site_profile as profile
import web_requests as w

ROOT = Path(__file__).resolve().parents[1]


class ResolveSiteProfileTest(unittest.TestCase):
    def test_missing_key_uses_company_explicit_overrides(self):
        company = dict(tradeTypes=['レンタル', 'CL'], deliverySlipFormat='3枚複写伝票')
        site = dict(id='site', kind='site', name='本店')
        resolved = profile.resolve_site_profile(site, company)
        self.assertEqual(resolved['tradeTypes'], ['レンタル', 'CL'])
        self.assertEqual(resolved['deliverySlipFormat'], '3枚複写伝票')
        self.assertTrue(resolved['tradeTypesInherited'])
        self.assertTrue(resolved['deliverySlipFormatInherited'])

        site['trade_types'] = []
        site['delivery_slip_format'] = ''
        resolved = profile.resolve_site_profile(site, company)
        self.assertEqual(resolved['tradeTypes'], [])
        self.assertEqual(resolved['deliverySlipFormat'], '')
        self.assertFalse(resolved['tradeTypesInherited'])
        self.assertFalse(resolved['deliverySlipFormatInherited'])

        site['trade_types'] = ['リース']
        site['delivery_slip_format'] = '3枚複写伝票'
        resolved = profile.resolve_site_profile(site, company)
        self.assertEqual(resolved['tradeTypes'], ['リース'])
        self.assertEqual(resolved['deliverySlipFormat'], '3枚複写伝票')


class SiteTradeSlipSaveTest(unittest.TestCase):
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
            dict(id='site2', parent_id='area', kind='site', name='旭川店', customer_id=1, site_type='店舗'),
        ], customer_scopes=[], staff_scopes=[])
        w.save(self.c, self.path, dict(
            action='organization', organization=org_payload, version=org.read(self.c)['version']
        ), self.owner)

    def tearDown(self):
        self.f.tearDown()

    def _company_base(self, loaded, **extra):
        body = dict(
            action='save_site_details', customer_id=1, node_id='company',
            orgVersion=loaded['orgVersion'], customerUpdatedAt=loaded['customerUpdatedAt'],
            customerCode=loaded['customer']['customerCode'],
            officialName='顧客A本社', kana='', postalCode='060', address='札幌',
            phone='', fax='', contact='', email='', memo='メモ',
        )
        body.update(extra)
        return body

    def test_company_save_keeps_site_overrides(self):
        loaded = w.save(self.c, self.path, dict(action='load_site_details', customer_id=1), self.owner)
        company = w.save(self.c, self.path, self._company_base(loaded,
            tradeTypes=['レンタル'], deliverySlipFormat='3枚複写伝票',
        ), self.owner)
        site = w.save(self.c, self.path, dict(
            action='save_site_details', customer_id=1, node_id='site',
            orgVersion=company['orgVersion'], customerUpdatedAt=company['customerUpdatedAt'],
            officialName='札幌店', kana='', postalCode='061', address='北区',
            phone='', fax='', contact='', email='', memo='店',
            tradeTypesSource='custom', tradeTypes=['CL'],
            deliverySlipFormatSource='custom', deliverySlipFormat='',
        ), self.owner)
        site_node = next(n for n in site['nodes'] if n['id'] == 'site')
        self.assertEqual(site_node['trade_types'], ['CL'])
        self.assertEqual(site_node['delivery_slip_format'], '')
        self.assertEqual(site['customer']['tradeTypes'], ['レンタル'])

        again = w.save(self.c, self.path, self._company_base(site,
            tradeTypes=['リース'], deliverySlipFormat='',
        ), self.owner)
        self.assertEqual(again['customer']['tradeTypes'], ['リース'])
        kept = next(n for n in again['nodes'] if n['id'] == 'site')
        self.assertEqual(kept['trade_types'], ['CL'])
        self.assertEqual(kept['delivery_slip_format'], '')

    def test_site_save_does_not_change_customer_row(self):
        loaded = w.save(self.c, self.path, dict(action='load_site_details', customer_id=1), self.owner)
        company = w.save(self.c, self.path, self._company_base(loaded,
            tradeTypes=['リース'], counterpartyCode='KEEP',
            deliverySlipFormat='3枚複写伝票', deliverySlipNote='残す',
            deliveryMethod='佐川便', collectionDays=[],
        ), self.owner)
        site = w.save(self.c, self.path, dict(
            action='save_site_details', customer_id=1, node_id='site',
            orgVersion=company['orgVersion'], customerUpdatedAt=company['customerUpdatedAt'],
            officialName='札幌店', kana='', postalCode='061', address='北区',
            phone='', fax='', contact='', email='', memo='店',
            tradeTypesSource='custom', tradeTypes=['CL'],
            deliverySlipFormatSource='custom', deliverySlipFormat='',
            counterpartyCode='NOPE', deliverySlipNote='消す',
            deliveryMethod='ヤマト便', collectionDays=['金'],
        ), self.owner)
        self.assertEqual(site['customer']['tradeTypes'], ['リース'])
        self.assertEqual(site['customer']['counterpartyCode'], 'KEEP')
        self.assertEqual(site['customer']['deliverySlipNote'], '残す')
        self.assertEqual(site['customer']['deliverySlipFormat'], '3枚複写伝票')
        company_node = next(n for n in site['nodes'] if n['kind'] == 'company')
        self.assertEqual(company_node['delivery_method'], '佐川便')
        site_node = next(n for n in site['nodes'] if n['id'] == 'site')
        self.assertEqual(site_node.get('delivery_method') or '', '')
        self.assertEqual(site_node['trade_types'], ['CL'])
        self.assertEqual(site_node['delivery_slip_format'], '')

        inherited = w.save(self.c, self.path, dict(
            action='save_site_details', customer_id=1, node_id='site',
            orgVersion=site['orgVersion'], customerUpdatedAt=site['customerUpdatedAt'],
            officialName='札幌店', kana='', postalCode='061', address='北区',
            phone='', fax='', contact='', email='', memo='店',
            tradeTypesSource='company', deliverySlipFormatSource='company',
        ), self.owner)
        cleared = next(n for n in inherited['nodes'] if n['id'] == 'site')
        self.assertNotIn('trade_types', cleared)
        self.assertNotIn('delivery_slip_format', cleared)

    def test_bulk_requires_confirm_and_changes_only_selected(self):
        loaded = w.save(self.c, self.path, dict(action='load_site_details', customer_id=1), self.owner)
        company = w.save(self.c, self.path, self._company_base(loaded,
            tradeTypes=['レンタル'], deliverySlipFormat='3枚複写伝票',
        ), self.owner)
        with self.assertRaisesRegex(ValueError, '確認'):
            w.save(self.c, self.path, dict(
                action='bulk_site_trade_slip', customer_id=1,
                orgVersion=company['orgVersion'], siteIds=['site'],
                tradeAction='overwrite', tradeTypes=['CL'],
                slipAction='keep',
            ), self.owner)
        with self.assertRaisesRegex(ValueError, '違いがない'):
            w.save(self.c, self.path, dict(
                action='bulk_site_trade_slip', customer_id=1,
                orgVersion=company['orgVersion'], siteIds=['site'],
                tradeAction='inherit', slipAction='inherit', confirmed=True,
            ), self.owner)
        result = w.save(self.c, self.path, dict(
            action='bulk_site_trade_slip', customer_id=1,
            orgVersion=company['orgVersion'], siteIds=['site'],
            tradeAction='overwrite', tradeTypes=['CL'],
            slipAction='overwrite', deliverySlipFormat='',
            confirmed=True,
        ), self.owner)
        self.assertEqual(result['customer']['tradeTypes'], ['レンタル'])
        self.assertEqual(result['customer']['deliverySlipFormat'], '3枚複写伝票')
        site = next(n for n in result['nodes'] if n['id'] == 'site')
        site2 = next(n for n in result['nodes'] if n['id'] == 'site2')
        self.assertEqual(site['trade_types'], ['CL'])
        self.assertEqual(site['delivery_slip_format'], '')
        self.assertNotIn('trade_types', site2)
        back = w.save(self.c, self.path, dict(
            action='bulk_site_trade_slip', customer_id=1,
            orgVersion=result['orgVersion'], siteIds=['site'],
            tradeAction='inherit', slipAction='keep', confirmed=True,
        ), self.owner)
        site = next(n for n in back['nodes'] if n['id'] == 'site')
        self.assertNotIn('trade_types', site)
        self.assertEqual(site['delivery_slip_format'], '')


class OrgValidatePreservesSiteProfileTest(unittest.TestCase):
    def setUp(self):
        self.f = fixture.SettingsTest()
        self.f.setUp()
        self.c, self.path, self.owner = self.f.c, self.f.path, self.f.owner

    def tearDown(self):
        self.f.tearDown()

    def test_round_trip_keeps_keys_and_rejects_bad(self):
        payload = dict(nodes=[
            dict(id='company', parent_id=None, kind='company', name='顧客A', customer_id=1),
            dict(id='site', parent_id='company', kind='site', name='本店', customer_id=1, site_type='店舗',
                 trade_types=['レンタル'], delivery_slip_format=''),
        ], customer_scopes=[], staff_scopes=[])
        w.save(self.c, self.path, dict(action='organization', organization=payload, version=0), self.owner)
        saved = next(n for n in org.read(self.c)['nodes'] if n['id'] == 'site')
        self.assertEqual(saved['trade_types'], ['レンタル'])
        self.assertEqual(saved['delivery_slip_format'], '')
        bad = dict(payload)
        bad['nodes'] = [dict(x) for x in payload['nodes']]
        bad['nodes'][1]['trade_types'] = ['未知']
        with self.assertRaises(ValueError):
            w.save(self.c, self.path, dict(
                action='organization', organization=bad, version=org.read(self.c)['version']
            ), self.owner)


class SourceHooksTest(unittest.TestCase):
    def test_ui_hooks_and_asset_version(self):
        js = (ROOT / 'request-web.js').read_text(encoding='utf-8')
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        html = (ROOT / 'request-web.html').read_text(encoding='utf-8')
        self.assertIn('details-site-profile', js)
        self.assertIn('bulk_site_trade_slip', js)
        self.assertIn('details-bulk-profile', js)
        self.assertIn('20261206_siteprof', server)
        self.assertNotIn('details-site-profile', html)
        self.assertNotIn('20261206_siteprof', html)


if __name__ == '__main__':
    unittest.main()
