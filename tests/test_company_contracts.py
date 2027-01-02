"""会社契約の保存・展開・records()（ダミーデータのみ）。"""
import copy
import json
import unittest

import common_contracts as shared
import test_web_request_settings as fixture
import web_request_company_contracts as company
import web_request_department_registry as registry
import web_requests as web
from rental_management import service as rental
from pathlib import Path


def dummy_uniform(uid='u1'):
    return dict(
        id=uid, customer_product_id=10, display_name='作業白衣', description='',
        default_qty=3, sort_order=1, photo='', active=True,
    )


def dummy_contract(kid, name, uniforms=None):
    return dict(
        id=kid, name=name, kind='個人レンタル', default_qty=3, active=True,
        service_type='レンタル', uniforms=uniforms or [dummy_uniform(kid + '-u')],
    )


class CompanyContractsTest(unittest.TestCase):
    def setUp(self):
        self.f = fixture.SettingsTest()
        self.f.setUp()
        self.owner = self.f.owner

    def tearDown(self):
        self.f.tearDown()

    def library_save(self, cfg, version=None):
        lib = registry.library(self.f.c, web.read_config(self.f.c, 1))
        return web.save(self.f.c, self.f.path, dict(
            action='department_library', customer_id=1,
            version=lib['version'] if version is None else version,
            config=cfg, confirmed=True,
        ), self.owner)

    def stored_library(self):
        row = self.f.c.execute(
            'SELECT config FROM web_request_department_library WHERE customer_id=1'
        ).fetchone()
        return json.loads(row['config'])

    def company_cfg(self):
        cfg = web.default_config()
        cfg['primary_user_id'] = 2
        cfg['company_contracts'] = [
            dummy_contract('k-sales', '営業レンタル'),
            dummy_contract('k-office', '総務レンタル'),
        ]
        cfg['departments'] = [
            dict(id='dep-sales', name='営業部', contracts=[], contract_ids=['k-sales']),
            dict(id='dep-office', name='総務部', contracts=[], contract_ids=['k-office']),
        ]
        return cfg

    def test_company_contracts_and_contract_ids_survive_reload(self):
        self.library_save(self.company_cfg())
        stored = self.stored_library()
        self.assertEqual([k['id'] for k in stored['company_contracts']], ['k-sales', 'k-office'])
        self.assertEqual(stored['departments'][0]['contract_ids'], ['k-sales'])
        self.assertEqual(stored['departments'][1]['contract_ids'], ['k-office'])
        self.assertEqual(stored['departments'][0]['contracts'], [])
        loaded = registry.library(self.f.c, web.read_config(self.f.c, 1))['draft']
        self.assertEqual([k['name'] for k in loaded['company_contracts']], ['営業レンタル', '総務レンタル'])
        self.assertEqual(loaded['departments'][0]['contract_ids'], ['k-sales'])
        self.assertEqual([k['id'] for k in loaded['departments'][0]['contracts']], ['k-sales'])
        self.assertEqual(loaded['departments'][0]['contracts'][0]['name'], '営業レンタル')

    def test_duplicate_assign_keeps_one_contract_id(self):
        cfg = self.company_cfg()
        self.assertTrue(company.assign_contract_to_department(cfg, 'dep-sales', 'k-sales'))
        self.assertTrue(company.assign_contract_to_department(cfg, 'dep-sales', 'k-sales'))
        self.assertEqual(cfg['departments'][0]['contract_ids'], ['k-sales'])
        self.library_save(cfg)
        stored = self.stored_library()
        self.assertEqual(stored['departments'][0]['contract_ids'], ['k-sales'])
        again = copy.deepcopy(stored)
        again['departments'][0]['contract_ids'] = ['k-sales', 'k-sales']
        self.library_save(again)
        self.assertEqual(self.stored_library()['departments'][0]['contract_ids'], ['k-sales'])

    def legacy_two_departments(self):
        cfg = web.default_config()
        cfg['primary_user_id'] = 2
        cfg['departments'] = [
            dict(id='dep-a', name='製造部', contracts=[
                dummy_contract('k-a1', '製造レンタル'),
                dict(
                    id='k-a2', name='製造CL', kind='その他', active=True, service_type='CL',
                    uniforms=[dict(
                        id='k-a2-u', customer_product_id=10, display_name='作業白衣',
                        description='', default_qty=None, sort_order=1, photo='', active=True,
                        cleaning_fee=120,
                    )],
                ),
            ]),
            dict(id='dep-b', name='営業部', contracts=[
                dummy_contract('k-b1', '営業レンタル', [dict(
                    id='k-b1-u', customer_product_id=11, display_name='帽子', description='',
                    default_qty=2, sort_order=1, photo='', active=True,
                )]),
            ]),
        ]
        return cfg

    def test_legacy_config_without_company_contracts_reads_and_saves(self):
        self.f.save()
        loaded = web.read_config(self.f.c, 1)['draft']
        self.assertNotIn('company_contracts', loaded)
        self.assertEqual(loaded['departments'][0]['contracts'][0]['id'], 'k1')
        self.library_save(copy.deepcopy(self.f.cfg))
        stored = self.stored_library()
        self.assertNotIn('company_contracts', stored)
        self.assertEqual(stored['departments'][0]['contracts'][0]['id'], 'k1')
        again = registry.library(self.f.c, web.read_config(self.f.c, 1))['draft']
        self.library_save(again)
        self.assertEqual(self.stored_library()['departments'][0]['contracts'][0]['name'], '通常契約')

    def test_legacy_switch_keeps_department_contracts_when_adding_company_contract(self):
        self.library_save(self.legacy_two_departments())
        incoming = copy.deepcopy(self.stored_library())
        incoming['company_contracts'] = [dummy_contract('k-new', '会社の新規契約')]
        self.library_save(incoming)
        stored = self.stored_library()
        names = {k['name'] for k in stored['company_contracts']}
        self.assertEqual(names, {'製造レンタル', '製造CL', '営業レンタル', '会社の新規契約'})
        by_name = {k['name']: k for k in stored['company_contracts']}
        self.assertEqual(by_name['製造CL']['uniforms'][0]['cleaning_fee'], 120)
        self.assertEqual(stored['departments'][0]['contract_ids'], ['k-a1', 'k-a2'])
        self.assertEqual(stored['departments'][1]['contract_ids'], ['k-b1'])
        self.assertEqual(stored['departments'][0]['contracts'], [])
        self.assertEqual(stored['departments'][1]['contracts'], [])

    def test_legacy_department_contract_edit_does_not_drop_old_contracts(self):
        self.library_save(self.legacy_two_departments())
        incoming = copy.deepcopy(self.stored_library())
        incoming['company_contracts'] = []
        incoming['departments'][0]['contracts'][0]['name'] = '製造レンタル・更新'
        self.library_save(incoming)
        stored = self.stored_library()
        names = {k['name'] for k in stored['company_contracts']}
        self.assertEqual(names, {'製造レンタル・更新', '製造CL', '営業レンタル'})
        self.assertEqual(stored['departments'][0]['contract_ids'], ['k-a1', 'k-a2'])
        self.assertEqual(stored['departments'][1]['contract_ids'], ['k-b1'])

    def test_same_legacy_contracts_merge_into_one_company_contract(self):
        cfg = web.default_config()
        cfg['primary_user_id'] = 2
        shared = dummy_contract('k-shared-a', '共通レンタル')
        copy_b = dummy_contract('k-shared-b', '共通レンタル')
        cfg['departments'] = [
            dict(id='dep-a', name='製造部', contracts=[shared, dummy_contract('k-a-only', '製造だけ')]),
            dict(id='dep-b', name='営業部', contracts=[copy_b]),
        ]
        self.library_save(cfg)
        incoming = copy.deepcopy(self.stored_library())
        incoming['company_contracts'] = []
        self.library_save(incoming)
        stored = self.stored_library()
        names = [k['name'] for k in stored['company_contracts']]
        self.assertEqual(sorted(names), ['共通レンタル', '製造だけ'])
        shared_id = next(k['id'] for k in stored['company_contracts'] if k['name'] == '共通レンタル')
        self.assertIn(shared_id, stored['departments'][0]['contract_ids'])
        self.assertEqual(stored['departments'][1]['contract_ids'], [shared_id])
        self.assertEqual(len(stored['company_contracts']), 2)

    def test_different_qty_legacy_contracts_stay_separate(self):
        cfg = web.default_config()
        cfg['primary_user_id'] = 2
        three = dummy_contract('k-qty-3', '共通レンタル')
        two = dummy_contract('k-qty-2', '共通レンタル', [dict(
            id='k-qty-2-u', customer_product_id=10, display_name='作業白衣', description='',
            default_qty=2, sort_order=1, photo='', active=True,
        )])
        two['default_qty'] = 2
        cfg['departments'] = [
            dict(id='dep-a', name='製造部', contracts=[three]),
            dict(id='dep-b', name='営業部', contracts=[two]),
        ]
        self.library_save(cfg)
        incoming = copy.deepcopy(self.stored_library())
        incoming['company_contracts'] = []
        self.library_save(incoming)
        stored = self.stored_library()
        self.assertEqual(len(stored['company_contracts']), 2)
        by_id = {k['id']: k for k in stored['company_contracts']}
        self.assertEqual(stored['departments'][0]['contract_ids'], ['k-qty-3'])
        self.assertEqual(stored['departments'][1]['contract_ids'], ['k-qty-2'])
        self.assertEqual(by_id['k-qty-3']['default_qty'], 3)
        self.assertEqual(by_id['k-qty-3']['uniforms'][0]['default_qty'], 3)
        self.assertEqual(by_id['k-qty-2']['default_qty'], 2)
        self.assertEqual(by_id['k-qty-2']['uniforms'][0]['default_qty'], 2)

        same_contract_qty = dummy_contract('k-uqty-2', '共通レンタル', [dict(
            id='k-uqty-2-u', customer_product_id=10, display_name='作業白衣', description='',
            default_qty=2, sort_order=1, photo='', active=True,
        )])
        cfg2 = web.default_config()
        cfg2['primary_user_id'] = 2
        cfg2['departments'] = [
            dict(id='dep-a', name='製造部', contracts=[dummy_contract('k-uqty-3', '共通レンタル')]),
            dict(id='dep-b', name='営業部', contracts=[same_contract_qty]),
        ]
        promoted = company.promote_legacy_department_contracts(dict(cfg2, company_contracts=[]))
        self.assertEqual(len(promoted['company_contracts']), 2)
        self.assertEqual(promoted['departments'][0]['contract_ids'], ['k-uqty-3'])
        self.assertEqual(promoted['departments'][1]['contract_ids'], ['k-uqty-2'])

    def test_js_promote_keeps_legacy_contracts_with_dummy_data(self):
        import subprocess
        js = Path(__file__).resolve().parents[1].joinpath('request-web.js').read_text(encoding='utf-8')
        start = js.index('function usesCompanyContracts')
        end = js.index('function companyContractMode')
        helpers = js[start:end]
        script = r'''
const clone=x=>JSON.parse(JSON.stringify(x));
let seq=0;
function uid(){seq+=1;return 'new-'+seq}
''' + helpers + r'''
const cfg={
  company_contracts:[],
  departments:[
    {id:'dep-a',name:'製造部',contracts:[
      {id:'k-a1',name:'製造レンタル',kind:'個人レンタル',service_type:'レンタル',uniforms:[{id:'u1',customer_product_id:10,display_name:'作業白衣'}]},
      {id:'k-a2',name:'製造CL',kind:'その他',service_type:'CL',uniforms:[{id:'u2',customer_product_id:10,display_name:'作業白衣',cleaning_fee:120}]}
    ]},
    {id:'dep-b',name:'営業部',contracts:[
      {id:'k-b1',name:'営業レンタル',kind:'個人レンタル',service_type:'レンタル',uniforms:[{id:'u3',customer_product_id:11,display_name:'帽子'}]}
    ]}
  ]
};
promoteLegacyContracts(cfg);
const merged={
  company_contracts:[],
  departments:[
    {id:'dep-a',name:'製造部',contracts:[
      {id:'k-shared-a',name:'共通レンタル',kind:'個人レンタル',service_type:'レンタル',default_qty:3,uniforms:[{id:'ua',customer_product_id:10,display_name:'作業白衣',default_qty:3}]}
    ]},
    {id:'dep-b',name:'営業部',contracts:[
      {id:'k-shared-b',name:'共通レンタル',kind:'個人レンタル',service_type:'レンタル',default_qty:3,uniforms:[{id:'ub',customer_product_id:10,display_name:'作業白衣',default_qty:3}]}
    ]}
  ]
};
promoteLegacyContracts(merged);
const differentQty={
  company_contracts:[],
  departments:[
    {id:'dep-a',name:'製造部',contracts:[
      {id:'k-qty-3',name:'共通レンタル',kind:'個人レンタル',service_type:'レンタル',default_qty:3,uniforms:[{id:'u3',customer_product_id:10,display_name:'作業白衣',default_qty:3}]}
    ]},
    {id:'dep-b',name:'営業部',contracts:[
      {id:'k-qty-2',name:'共通レンタル',kind:'個人レンタル',service_type:'レンタル',default_qty:2,uniforms:[{id:'u2',customer_product_id:10,display_name:'作業白衣',default_qty:2}]}
    ]}
  ]
};
promoteLegacyContracts(differentQty);
process.stdout.write(JSON.stringify({
  names:cfg.company_contracts.map(k=>k.name),
  fee:cfg.company_contracts.find(k=>k.name==='製造CL').uniforms[0].cleaning_fee,
  depA:cfg.departments[0].contract_ids,
  depB:cfg.departments[1].contract_ids,
  mergedNames:merged.company_contracts.map(k=>k.name),
  mergedA:merged.departments[0].contract_ids,
  mergedB:merged.departments[1].contract_ids,
  differentCount:differentQty.company_contracts.length,
  differentA:differentQty.departments[0].contract_ids,
  differentB:differentQty.departments[1].contract_ids
}));
'''
        result = subprocess.run(['node', '-e', script], check=True, capture_output=True, text=True, encoding='utf-8')
        got = json.loads(result.stdout)
        self.assertEqual(got['names'], ['製造レンタル', '製造CL', '営業レンタル'])
        self.assertEqual(got['fee'], 120)
        self.assertEqual(got['depA'], ['k-a1', 'k-a2'])
        self.assertEqual(got['depB'], ['k-b1'])
        self.assertEqual(got['mergedNames'], ['共通レンタル'])
        self.assertEqual(got['mergedA'], got['mergedB'])
        self.assertEqual(len(got['mergedA']), 1)
        self.assertEqual(got['differentCount'], 2)
        self.assertEqual(got['differentA'], ['k-qty-3'])
        self.assertEqual(got['differentB'], ['k-qty-2'])

    def test_records_returns_one_row_per_company_contract_without_scope(self):
        import web_request_organizations as org
        self.library_save(self.company_cfg())
        current = org.read(self.f.c)
        org.save(self.f.c, dict(nodes=[
            dict(id='company', kind='company', name='顧客', parent_id=None, customer_id=1),
            dict(id='category', kind='region', name='直属', parent_id='company', customer_id=1),
            dict(id='sapporo', kind='site', name='札幌店', parent_id='category', customer_id=1, site_type='店舗'),
            dict(id='hakodate', kind='site', name='函館店', parent_id='category', customer_id=1, site_type='店舗'),
        ], customer_scopes=[], staff_scopes=[]), current['version'], {1, 2}, {1, 2, 3}, dict(self.owner, name='管理者'))
        rows = shared.records(self.f.c, {1})
        refs = [row['ref'] for row in rows]
        self.assertEqual(sorted(refs), ['1:company:k-office', '1:company:k-sales'])
        self.assertFalse(any(str(ref).startswith('scope:') for ref in refs))
        self.assertEqual(len(rows), 2)
        masters = shared.master_records(self.f.c, {1})
        self.assertEqual(sorted(row['source_ref'] for row in masters), ['1:company:k-office', '1:company:k-sales'])
        self.assertFalse(any(str(row['source_ref']).startswith('scope:') for row in masters))


class CompanyContractsRentalSyncTest(unittest.TestCase):
    def setUp(self):
        self.f = fixture.SettingsTest()
        self.f.setUp()
        self.path = Path(self.f.tmp.name) / 'rental.sqlite3'
        rental.initialize(self.path)
        self.user = dict(self.f.owner, name='管理者')

    def tearDown(self):
        self.f.tearDown()

    def test_match_department_contracts_uses_company_contract_ids(self):
        from rental_management.legacy_import import match_department_contracts
        cfg = web.default_config()
        cfg['primary_user_id'] = 2
        cfg['company_contracts'] = [
            dummy_contract('k-sales', '営業レンタル'),
            dummy_contract('k-office', '総務レンタル'),
        ]
        cfg['departments'] = [
            dict(id='dep-sales', name='営業部', contracts=[], contract_ids=['k-sales']),
            dict(id='dep-office', name='総務部', contracts=[], contract_ids=['k-office']),
        ]
        web.save(self.f.c, self.f.path, dict(
            action='department_library', customer_id=1, version=0, config=cfg, confirmed=True,
        ), self.f.owner)
        data = rental.catalog(self.f.c, self.f.path, self.user)
        shared.synchronize(self.path, data)
        with rental.connection(self.path) as c:
            sales = match_department_contracts(c, data, 1, '営業部')
            office = match_department_contracts(c, data, 1, '総務部')
            sales_ids = [row['id'] for row in c.execute(
                "SELECT id FROM contracts WHERE source_ref='1:company:k-sales'"
            )]
            office_ids = [row['id'] for row in c.execute(
                "SELECT id FROM contracts WHERE source_ref='1:company:k-office'"
            )]
        self.assertEqual(sales, sales_ids)
        self.assertEqual(office, office_ids)
        data['org'] = None
        page = rental.get(self.path, data, dict(entity='department_contracts', customer_id=1, department='営業部'))
        self.assertEqual(page['contract_ids'], sales_ids)


if __name__ == '__main__':
    unittest.main()
