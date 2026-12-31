"""クリーニング料金：validate・保存確認・権限・範囲（ダミーのみ）。"""
from __future__ import annotations

import copy
import sqlite3
import subprocess
import unittest
from contextlib import closing
from pathlib import Path

import stock
import test_web_request_settings as fixture
import web_request_cleaning_fees as fees
import web_request_department_registry as registry
import web_request_organizations as org
import web_requests as w

ROOT = Path(__file__).resolve().parents[1]


def _uniform(hid, **extra):
    row = dict(
        id='u-' + str(hid), customer_product_id=hid, product_id=1,
        display_name='', description='', default_qty=3, sort_order=1,
        photo='', active=True, hem_processing=False, processing_days=0,
    )
    row.update(extra)
    return row


class NormalizeFeeTest(unittest.TestCase):
    def test_values(self):
        self.assertIsNone(fees.normalize_fee(None))
        self.assertIsNone(fees.normalize_fee(''))
        self.assertEqual(fees.normalize_fee(0), 0)
        self.assertEqual(fees.normalize_fee(1200), 1200)
        with self.assertRaises(ValueError):
            fees.normalize_fee(-1)
        with self.assertRaises(ValueError):
            fees.normalize_fee(1.5)
        with self.assertRaises(ValueError):
            fees.normalize_fee(True)
        with self.assertRaises(ValueError):
            fees.normalize_fee(fees.FEE_MAX + 1)


class ValidateKeepsFeeTest(unittest.TestCase):
    def setUp(self):
        self.f = fixture.SettingsTest()
        self.f.setUp()
        self.c, self.path, self.owner = self.f.c, self.f.path, self.f.owner
        data = w.state(self.c, self.path, self.owner)
        self.data = data
        self.handle = next(h for h in data['handles'] if h['customer_id'] == 1)

    def tearDown(self):
        self.f.tearDown()

    def _cfg(self, service, fee=None, include_fee=True):
        u = _uniform(self.handle['id'], default_qty=None if service in ('CL', 'クリーニングのみ') else 3)
        if include_fee:
            if fee is None:
                u['cleaning_fee'] = None
            else:
                u['cleaning_fee'] = fee
        base = w.default_config()
        base['departments'] = [dict(id='dep1', name='本社', contracts=[dict(
            id='con1', name='契約A', kind='リース' if service == 'リース' else 'その他',
            default_qty=None if service in ('CL', 'クリーニングのみ') else 3,
            active=True, service_type=service,
            default_ownership='顧客所有' if service in ('CL', 'クリーニングのみ') else '自社所有',
            start_date='', end_date='', notes='', uniforms=[u],
        )])]
        return base

    def test_lease_cl_cleaning_keep_fee_rental_drops(self):
        for service in ('リース', 'CL', 'クリーニングのみ'):
            cfg = w.validate_config(self._cfg(service, 500), self.data, 1)
            u = cfg['departments'][0]['contracts'][0]['uniforms'][0]
            self.assertEqual(u.get('cleaning_fee'), 500, service)
        rental = w.validate_config(self._cfg('レンタル', 500), self.data, 1)
        self.assertNotIn('cleaning_fee', rental['departments'][0]['contracts'][0]['uniforms'][0])
        zero = w.validate_config(self._cfg('リース', 0), self.data, 1)
        self.assertEqual(zero['departments'][0]['contracts'][0]['uniforms'][0]['cleaning_fee'], 0)
        unset = w.validate_config(self._cfg('リース', None), self.data, 1)
        self.assertNotIn('cleaning_fee', unset['departments'][0]['contracts'][0]['uniforms'][0])
        missing = w.validate_config(self._cfg('リース', include_fee=False), self.data, 1)
        self.assertNotIn('cleaning_fee', missing['departments'][0]['contracts'][0]['uniforms'][0])


class SaveConfirmAndAuthTest(unittest.TestCase):
    def setUp(self):
        self.f = fixture.SettingsTest()
        self.f.setUp()
        self.c, self.path, self.owner = self.f.c, self.f.path, self.f.owner
        self.data = w.state(self.c, self.path, self.owner)
        self.handle = next(h for h in self.data['handles'] if h['customer_id'] == 1)
        # seed library
        cfg = w.default_config()
        cfg['departments'] = [dict(id='dep1', name='本社', contracts=[dict(
            id='con1', name='リース契約', kind='リース', default_qty=3, active=True,
            service_type='リース', default_ownership='自社所有',
            start_date='', end_date='', notes='',
            uniforms=[_uniform(self.handle['id'])],
        )])]
        cfg = w.validate_config(cfg, self.data, 1)
        w.save(self.c, self.path, dict(
            action='department_library', customer_id=1, version=0, config=cfg,
        ), self.owner)
        self.base_cfg = cfg

    def tearDown(self):
        self.f.tearDown()

    def _next(self, fee, confirmed=False):
        cfg = copy.deepcopy(registry.library(self.c, w.read_config(self.c, 1))['draft'])
        cfg['departments'][0]['contracts'][0]['uniforms'][0]['cleaning_fee'] = fee
        ver = registry.library(self.c, w.read_config(self.c, 1))['version']
        body = dict(action='department_library', customer_id=1, version=ver, config=cfg)
        if confirmed:
            body['confirmed'] = True
        return body

    def test_requires_confirm_and_writes_history(self):
        with self.assertRaisesRegex(ValueError, '確認'):
            w.save(self.c, self.path, self._next(800), self.owner)
        w.save(self.c, self.path, self._next(800, True), self.owner)
        lib = registry.library(self.c, w.read_config(self.c, 1))
        self.assertEqual(lib['draft']['departments'][0]['contracts'][0]['uniforms'][0]['cleaning_fee'], 800)
        hist = fees.list_history(self.c, 1)
        self.assertEqual(len(hist), 1)
        self.assertIsNone(hist[0]['old_fee'])
        self.assertEqual(hist[0]['new_fee'], 800)

    def test_history_actor_from_sqlite_row(self):
        conn = sqlite3.connect(':memory:')
        conn.row_factory = sqlite3.Row
        self.addCleanup(conn.close)
        user = conn.execute(
            "SELECT 1 AS id, '主管理者' AS name, 'o@example.test' AS login"
        ).fetchone()
        fees.write_history(self.c, user, 1, [dict(
            department_id='dep1', department_name='本社',
            contract_id='con1', contract_name='リース契約',
            uniform_id='u1', customer_product_id=self.handle['id'],
            display_name='', product_id=None, old_fee=None, new_fee=100,
        )], self.data)
        hist = fees.list_history(self.c, 1)
        self.assertEqual(hist[0]['actor_id'], 1)
        self.assertEqual(hist[0]['actor'], '主管理者 (o@example.test)')

    def test_version_mismatch(self):
        body = self._next(100, True)
        body['version'] = 999
        with self.assertRaisesRegex(ValueError, '更新'):
            w.save(self.c, self.path, body, self.owner)

    def test_non_admin_keeps_fee(self):
        w.save(self.c, self.path, self._next(300, True), self.owner)
        # 顧客設定の主担当を営業にし、営業が department_library を保存できるようにする
        draft = dict(w.read_config(self.c, 1)['draft'], primary_user_id=2)
        w.save(self.c, self.path, dict(
            action='save', customer_id=1, version=w.read_config(self.c, 1)['version'], config=draft,
        ), self.owner)
        lib = registry.library(self.c, w.read_config(self.c, 1))
        cfg = copy.deepcopy(lib['draft'])
        cfg['departments'][0]['contracts'][0]['uniforms'][0]['cleaning_fee'] = 9999
        sales = dict(id=2, role='sales', manage=0, must_change=0, name='担当A', login='a@example.test')
        w.save(self.c, self.path, dict(
            action='department_library', customer_id=1, version=lib['version'], config=cfg,
        ), sales)
        kept = registry.library(self.c, w.read_config(self.c, 1))
        self.assertEqual(kept['draft']['departments'][0]['contracts'][0]['uniforms'][0]['cleaning_fee'], 300)


class ScopeIsolationTest(unittest.TestCase):
    def setUp(self):
        self.f = fixture.SettingsTest()
        self.f.setUp()
        self.c, self.path, self.owner = self.f.c, self.f.path, self.f.owner
        self.data = w.state(self.c, self.path, self.owner)
        self.handle = next(h for h in self.data['handles'] if h['customer_id'] == 1)
        cfg = w.default_config()
        cfg['departments'] = [dict(id='dep1', name='本社', contracts=[dict(
            id='con1', name='CL契約', kind='その他', default_qty=None, active=True,
            service_type='CL', default_ownership='顧客所有',
            start_date='', end_date='', notes='',
            uniforms=[_uniform(self.handle['id'], default_qty=None, cleaning_fee=1500)],
        )])]
        cfg = w.validate_config(cfg, self.data, 1)
        w.save(self.c, self.path, dict(
            action='department_library', customer_id=1, version=0, config=cfg, confirmed=True,
        ), self.owner)

    def tearDown(self):
        self.f.tearDown()

    def test_other_customer_preview_excludes_fees(self):
        # customer 2 preview must not include customer 1 rows
        other = next(x for x in self.data['customers'] if x['id'] != 1)
        result = fees.customer_live_fees(
            self.c, self.path, self.owner, preview_customer_id=other['id'],
        )
        self.assertEqual(result['customer_id'], other['id'])
        self.assertFalse(any(r.get('cleaning_fee') == 1500 for r in result['rows']))
        own = fees.customer_live_fees(
            self.c, self.path, self.owner, preview_customer_id=1,
        )
        self.assertTrue(any(r.get('cleaning_fee') == 1500 for r in own['rows']))
        self.assertNotIn('history', own)

    def test_desk_scoped_to_visible_customer(self):
        desk = fees.desk_fees(self.c, self.path, self.owner, 1)
        self.assertTrue(any(r['cleaning_fee'] == 1500 for r in desk['rows']))
        self.assertIn('history', desk)
        with self.assertRaises(PermissionError):
            fees.desk_fees(self.c, self.path, self.owner, 999999)


class SourceHooksTest(unittest.TestCase):
    def test_hooks(self):
        js = (ROOT / 'request-web.js').read_text(encoding='utf-8')
        html = (ROOT / 'index.html').read_text(encoding='utf-8')
        app = (ROOT / 'app.js').read_text(encoding='utf-8')
        account = (ROOT / 'account.js').read_text(encoding='utf-8')
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn('feeEligible', js)
        self.assertIn('cleaning_fees_customer', js)
        self.assertIn('company-cleaning-fees', js)
        self.assertNotIn('nav-cleaning-fees', html)
        self.assertNotIn('cleaningfeesdesk', html)
        self.assertNotIn('cleaning-fees-desk.js', html)
        self.assertFalse((ROOT / 'cleaning-fees-desk.js').exists())
        self.assertNotIn('cleaning-fees-desk.js', server)
        self.assertNotIn('loadCleaningFeesDesk', app)
        self.assertNotIn('cleaningfeesdesk', app)
        self.assertNotIn('resetCleaningFeesDesk', account)
        self.assertNotIn('nav-cleaning-fees', account)
        self.assertIn("requested==='cleaning-fees'", account)
        self.assertIn("next==='cleaning-fees')next='all'", app)
        self.assertIn("view==='cleaning-fees')view='all'", app)
        self.assertIn('data-view="web-requests"', html)
        self.assertIn('id="webrequestsdesk"', html)
        self.assertIn('cleaning_fees_desk', (ROOT / 'web_request_cleaning_fees.py').read_text(encoding='utf-8'))
        self.assertIn('20261231_import_contract_changes', server)
        self.assertNotIn('cleaning_fee', (ROOT / 'request-web.html').read_text(encoding='utf-8'))
        self.assertIn('data-tab="fees"', js)
        self.assertIn('contracts-nav-fees', js)
        self.assertIn('id="cl-direct-name"', js)
        self.assertIn('id="fees-scope"', js)
        self.assertIn('id="goto-fees"', js)
        self.assertIn("pageMode==='fees'", js)
        self.assertNotIn('setUniformFee', js)
        self.assertNotIn('uniform-fee-inline', js)
        subprocess.run(['node', '--check', str(ROOT / 'app.js')], check=True)
        subprocess.run(['node', '--check', str(ROOT / 'account.js')], check=True)
        removed = subprocess.run(
            ['node', str(ROOT / 'tests' / 'test_cleaning_fees_desk_removed.js')],
            cwd=ROOT, check=True, capture_output=True, text=True,
        )
        self.assertEqual(removed.stdout.strip(), 'ok')


class FeeHistoryPopupTest(unittest.TestCase):
    def test_history_opens_from_button_not_under_the_table(self):
        js = (ROOT / 'request-web.js').read_text(encoding='utf-8')
        css = (ROOT / 'request-web.css').read_text(encoding='utf-8')
        head = js[js.index('company-cleaning-fee-head'):js.index('company-cleaning-fee-table')]
        self.assertIn('id="cleaning-fee-history-open" hidden>料金変更履歴</button>', head)
        self.assertLess(head.index('cleaning-fee-history-open'), head.index('cleaning-fee-cheatsheet-open'))
        self.assertNotIn('id="company-cleaning-fee-history"', js)
        self.assertNotIn('loadFeeHistory', js)
        block = js[js.index('function canViewCleaningFeeHistory'):js.index('function renderCompanyFeeTable')]
        self.assertIn('document.body.append(box)', block)
        self.assertIn('料金の変更履歴', block)
        self.assertIn('id="cleaning-fee-history-close"', block)
        self.assertIn("e.key==='Escape'", block)
        self.assertIn('e.target===box', block)
        self.assertIn("action:'cleaning_fees_history'", block)
        self.assertIn('まだ変更履歴はありません。', block)
        self.assertNotIn('touch(', block)
        self.assertNotIn('pendingEditors', block)
        table = js[js.index('function renderCompanyFeeTable'):js.index('let cleaningFeeCheatsheet')]
        self.assertIn('syncCleaningFeeHistoryDialog()', table)
        self.assertIn('historyBtn.hidden=!canViewCleaningFeeHistory()', table)
        self.assertIn('openCleaningFeeHistory()', table)
        self.assertNotIn('openCleaningFeeHistory', table.replace('openCleaningFeeHistory()', '', 1))
        self.assertNotIn('company-cleaning-fee-history', table)
        tab = js[js.index('function tab('):js.index("window.addEventListener('popstate'")]
        self.assertIn('syncCleaningFeeHistoryDialog()', tab)
        customer = js[js.index("$('#customer').onchange"):js.index('let draftCustomer')]
        self.assertIn('syncCleaningFeeHistoryDialog()', customer)
        self.assertIn('#cleaning-fee-history-dialog', js[js.index('function cleaningFeeCheatsheetAffectsFeeDraft'):js.index('function cleaningFeeCheatsheetAllowed')])
        self.assertIn('.company-cleaning-fee-actions{display:flex', css)
        self.assertIn('.cleaning-fee-history-dialog{width:min(920px,94vw)', css)
        self.assertIn('.cleaning-fee-history-head{display:flex', css)
        subprocess.run(['node', '--check', str(ROOT / 'request-web.js')], check=True)
        result = subprocess.run(
            ['node', str(ROOT / 'tests' / 'test_cleaning_fee_history_popup.js')],
            cwd=ROOT, check=True, capture_output=True, text=True,
        )
        self.assertEqual(result.stdout.strip(), 'ok')


def _unlinked(name, fee=None, **extra):
    row = dict(
        id='u-' + str(abs(hash(name)))[:8], customer_product_id=None, product_id=1,
        display_name=name, description='', default_qty=3, sort_order=1,
        photo='', active=True, hem_processing=False, processing_days=0,
    )
    if fee is not None:
        row['cleaning_fee'] = fee
    row.update(extra)
    return row


def _service_contract(service, uniforms, **extra):
    cl = service in ('CL', 'クリーニングのみ')
    row = dict(
        id='con-' + service, name='CL' if cl else ('リース契約' if service == 'リース' else 'レンタル契約'),
        kind='その他' if service != 'リース' else 'リース',
        default_qty=None if cl else 3, active=True, service_type=service,
        default_ownership='顧客所有' if cl else '自社所有',
        start_date='', end_date='', notes='', uniforms=uniforms,
    )
    row.update(extra)
    return row


def _with_departments(base, departments):
    cfg = copy.deepcopy(base)
    cfg['departments'] = departments
    return cfg


class UnlinkedClItemTest(unittest.TestCase):
    """在庫に紐づかないCL品目。ダミー顧客・商品だけを使う。"""

    def setUp(self):
        self.f = fixture.SettingsTest()
        self.f.setUp()
        self.c, self.path, self.owner = self.f.c, self.f.path, self.f.owner
        self.data = w.state(self.c, self.path, self.owner)
        self.handle = next(h for h in self.data['handles'] if h['customer_id'] == 1)

    def tearDown(self):
        self.f.tearDown()

    def _cfg(self, departments):
        return _with_departments(self.f.cfg, departments)

    def _direct(self, *contracts):
        return [dict(id='dep-none', name='部署なし', no_department=True, contracts=list(contracts))]

    def test_validate_strips_name_and_drops_stock_fields(self):
        cfg = w.validate_config(self._cfg(self._direct(
            _service_contract('CL', [_unlinked('  白衣  ', 400, id='u-coat')]),
        )), self.data, 1)
        u = cfg['departments'][0]['contracts'][0]['uniforms'][0]
        self.assertEqual(u['display_name'], '白衣')
        self.assertIsNone(u['customer_product_id'])
        self.assertIsNone(u['product_id'])
        self.assertIsNone(u['default_qty'])
        self.assertEqual(u['cleaning_fee'], 400)
        self.assertTrue(cfg['departments'][0]['no_department'])
        cleaning = w.validate_config(self._cfg(self._direct(
            _service_contract('クリーニングのみ', [_unlinked('エプロン', id='u-apron')], id='con-clean'),
        )), self.data, 1)
        item = cleaning['departments'][0]['contracts'][0]['uniforms'][0]
        self.assertIsNone(item['product_id'])
        self.assertIsNone(item['default_qty'])
        self.assertEqual(item['display_name'], 'エプロン')

    def test_duplicate_unlinked_names_are_rejected_within_one_contract(self):
        dup = self._cfg(self._direct(_service_contract('CL', [
            _unlinked(' Apron ', id='u1'), _unlinked('apron', id='u2'),
        ])))
        with self.assertRaisesRegex(ValueError, '品目名'):
            w.validate_config(dup, self.data, 1)
        spaced = self._cfg(self._direct(_service_contract('CL', [
            _unlinked('白衣', id='u1'), _unlinked('  白衣  ', id='u2'),
        ])))
        with self.assertRaisesRegex(ValueError, '重複'):
            w.validate_config(spaced, self.data, 1)
        with self.assertRaisesRegex(ValueError, '品目名'):
            w.validate_config(self._cfg(self._direct(
                _service_contract('CL', [_unlinked('   ', id='u-blank')]),
            )), self.data, 1)
        with self.assertRaisesRegex(ValueError, '品目名'):
            w.validate_config(self._cfg(self._direct(
                _service_contract('CL', [_unlinked('あ' * 121, id='u-long')]),
            )), self.data, 1)
        kept = w.validate_config(self._cfg(self._direct(
            _service_contract('CL', [
                _unlinked('白衣', id='u1'), _unlinked('白 衣', id='u2'),
            ]),
            _service_contract('CL', [_unlinked('白衣', id='u3')], id='con-other', name='別CL'),
        )), self.data, 1)
        names = [u['display_name'] for k in kept['departments'][0]['contracts'] for u in k['uniforms']]
        self.assertEqual(names, ['白衣', '白 衣', '白衣'])
        linked = _uniform(self.handle['id'], default_qty=None, display_name='白衣', id='u-linked')
        both = w.validate_config(self._cfg(self._direct(
            _service_contract('CL', [linked, _unlinked('白衣', id='u-free')]),
        )), self.data, 1)
        rows = both['departments'][0]['contracts'][0]['uniforms']
        self.assertEqual(rows[0]['customer_product_id'], self.handle['id'])
        self.assertIsNone(rows[1]['customer_product_id'])

    def test_rental_and_lease_still_require_a_stock_item(self):
        for service in ('レンタル', 'リース'):
            cfg = self._cfg([dict(id='dep1', name='本社', contracts=[
                _service_contract(service, [_unlinked('白衣', id='u-free')]),
            ])])
            with self.assertRaisesRegex(ValueError, '在庫'):
                w.validate_config(cfg, self.data, 1)
        legacy = self._cfg([dict(id='dep1', name='本社', contracts=[
            _service_contract('レンタル', [_unlinked('', id='legacy-u1', default_qty=1)]),
        ])])
        checked = w.validate_config(legacy, self.data, 1)
        self.assertIsNone(checked['departments'][0]['contracts'][0]['uniforms'][0]['customer_product_id'])
        with self.assertRaisesRegex(ValueError, '未紐づけ'):
            self.f.save(legacy, action='publish')
        self.assertEqual(w.read_config(self.c, 1)['status'], 'draft')

    def test_publish_skips_unlinked_cl_but_still_checks_linked_sizes(self):
        only = self._cfg(self._direct(_service_contract('CL', [_unlinked('白衣', 200, id='u-coat')])))
        self.f.save(only, action='publish')
        saved = w.read_config(self.c, 1)
        self.assertEqual(saved['status'], 'published')
        item = saved['publication']['config']['departments'][0]['contracts'][0]['uniforms'][0]
        self.assertEqual(item['display_name'], '白衣')
        self.assertIsNone(item['customer_product_id'])
        linked = w.validate_config(self._cfg(self._direct(_service_contract('CL', [
            _unlinked('白衣', id='u-coat'),
            _uniform(self.handle['id'], id='u-linked', default_qty=None),
        ]))), self.data, 1)
        handles = {h['id']: h['product_id'] for h in self.data['handles'] if h['customer_id'] == 1}
        products = {p['id']: p for p in self.data['products']}
        offered = w.offerable(linked, handles, products)
        left = offered['departments'][0]['contracts'][0]['uniforms']
        self.assertEqual([u['id'] for u in left], ['u-linked'])
        with closing(sqlite3.connect(self.path)) as stock_db:
            stock_db.execute("INSERT INTO products VALUES(3,'C01','寸法なし','',1,NULL,'制服')")
            stock_db.execute("INSERT INTO customer_products VALUES(12,1,3,'',1)")
            stock_db.commit()
        data = w.state(self.c, self.path, self.owner)
        bare = next(p for p in data['products'] if p['id'] == 3)
        self.assertEqual(bare['sizes'], [])
        mixed = self._cfg(self._direct(_service_contract('CL', [
            _unlinked('白衣', id='u-coat'),
            _uniform(12, id='u-sized', default_qty=None),
        ])))
        checked = w.validate_config(mixed, data, 1)
        self.assertEqual([u['customer_product_id'] for u in w.publish_link_targets(checked)], [12])
        with self.assertRaisesRegex(ValueError, '未紐づけ'):
            self.f.save(mixed, action='publish')
        self.assertEqual(w.read_config(self.c, 1)['status'], 'published')

    def test_fee_history_labels_unlinked_items_by_display_name(self):
        cfg = w.validate_config(self._cfg(self._direct(
            _service_contract('CL', [_unlinked('白衣', id='u-coat')]),
        )), self.data, 1)
        w.save(self.c, self.path, dict(
            action='department_library', customer_id=1, version=0, config=cfg,
        ), self.owner)
        lib = registry.library(self.c, w.read_config(self.c, 1))
        nxt = copy.deepcopy(lib['draft'])
        nxt['departments'][0]['contracts'][0]['uniforms'][0]['cleaning_fee'] = 450
        w.save(self.c, self.path, dict(
            action='department_library', customer_id=1, version=lib['version'],
            config=nxt, confirmed=True,
        ), self.owner)
        hist = fees.list_history(self.c, 1)
        self.assertEqual(len(hist), 1)
        self.assertEqual(hist[0]['product_label'], '白衣')
        self.assertIsNone(hist[0]['customer_product_id'])
        self.assertIsNone(hist[0]['old_fee'])
        self.assertEqual(hist[0]['new_fee'], 450)
        self.assertEqual(hist[0]['department_name'], '部署なし')
        self.assertEqual(hist[0]['contract_name'], 'CL')
        saved = registry.library(self.c, w.read_config(self.c, 1))['draft']
        self.assertEqual(saved['departments'][0]['contracts'][0]['uniforms'][0]['cleaning_fee'], 450)


class UnlinkedClScopePublishTest(unittest.TestCase):
    def test_scope_publish_allows_unlinked_cl_and_rejects_unlinked_rental(self):
        import test_web_request_organizations as orgfix
        org = orgfix.OrganizationTest()
        org.setUp()
        self.addCleanup(org.tearDown)
        cfg = _with_departments(org.cfg, [dict(
            id='dep-none', name='部署なし', no_department=True,
            contracts=[_service_contract('CL', [_unlinked('ズボン', id='u-pants')])],
        )])
        org.save(cfg, action='publish')
        org.save_org()
        org.scope('sapporo', mode='inherit', action='publish')
        row = org.c.execute(
            'SELECT status FROM web_request_scope_settings WHERE node_id=?', ('sapporo',),
        ).fetchone()
        self.assertEqual(row['status'], 'published')
        legacy = _with_departments(org.cfg, [dict(id='dep1', name='本社', contracts=[
            _service_contract('レンタル', [_unlinked('', id='legacy-u1', default_qty=1)]),
        ])])
        with self.assertRaisesRegex(ValueError, '紐づけ'):
            org.scope('sapporo', config=legacy, mode='custom', action='publish')


if __name__ == '__main__':
    unittest.main()
