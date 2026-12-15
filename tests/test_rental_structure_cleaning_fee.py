"""構成図の契約詳細が読む catalog に、制服のクリーニング料金と対象区分を載せる。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

import test_web_request_settings as fixture
import web_request_cleaning_fees as fees
import web_request_organizations as org
import web_requests as web
from rental_management import service as rental

ROOT = Path(__file__).resolve().parents[1]
DOM_JS = ROOT / 'tests' / 'test_rental_structure_cleaning_fee.js'


def _uniform(hid, **extra):
    row = dict(
        id='u-' + str(hid), customer_product_id=hid, product_id=1,
        display_name='', description='残さない', default_qty=3, sort_order=1,
        photo='', active=True,
    )
    row.update(extra)
    return row


class CatalogCleaningFeeTest(unittest.TestCase):
    def setUp(self):
        self.f = fixture.SettingsTest()
        self.f.setUp()
        self.user = dict(self.f.owner, name='管理者')

    def tearDown(self):
        self.f.tearDown()

    def save_org(self, nodes):
        current = org.read(self.f.c)
        org.save(
            self.f.c,
            dict(nodes=nodes, customer_scopes=[], staff_scopes=[]),
            current['version'],
            {1, 2},
            {1, 2, 3},
            self.user,
        )

    def uniforms(self, entries, key, origin=None):
        rows = [
            item for item in entries
            if item['contract_key'] == key and (origin is None or item.get('origin') == origin)
        ]
        self.assertEqual(len(rows), 1, key)
        return {uniform['id']: uniform for uniform in rows[0]['contract']['uniforms']}

    def test_catalog_keeps_cleaning_fee_and_lists_service_types(self):
        cfg = web.default_config()
        cfg['departments'] = [
            dict(id='dep1', name='本社', contracts=[
                dict(
                    id='k-lease', name='リース契約', kind='リース', default_qty=3, active=True,
                    service_type='リース', default_ownership='自社所有',
                    start_date='', end_date='', notes='',
                    uniforms=[
                        _uniform(10, id='u-fee', cleaning_fee=1200),
                        _uniform(11, id='u-zero', cleaning_fee=0),
                    ],
                ),
                dict(
                    id='k-cl', name='CL契約', kind='その他', default_qty=None, active=True,
                    service_type='CL', default_ownership='顧客所有',
                    start_date='', end_date='', notes='',
                    uniforms=[dict(
                        id='u-plain', customer_product_id=None, display_name='タオル',
                        description='残さない', default_qty=None, sort_order=1, photo='', active=True,
                    )],
                ),
                dict(
                    id='k-rent', name='レンタル契約', kind='個人レンタル', default_qty=1, active=True,
                    service_type='レンタル', default_ownership='自社所有',
                    start_date='', end_date='', notes='',
                    uniforms=[_uniform(10, id='u-rent', default_qty=1, cleaning_fee=500)],
                ),
            ]),
            dict(id='dep-free', name='未割当', contracts=[
                dict(
                    id='k-free', name='未割当リース', kind='リース', default_qty=1, active=True,
                    service_type='リース', default_ownership='自社所有',
                    start_date='', end_date='', notes='',
                    uniforms=[_uniform(10, id='u-free', default_qty=1, cleaning_fee=800)],
                ),
            ]),
        ]
        self.save_org([
            dict(id='company', kind='company', name='顧客', parent_id=None, customer_id=1),
            dict(id='category', kind='region', name='直属', parent_id='company', customer_id=1),
            dict(id='sapporo', kind='site', name='札幌店', parent_id='category', customer_id=1, site_type='店舗'),
        ])
        web.save(self.f.c, self.f.path, dict(
            action='department_library', customer_id=1, version=0, config=cfg, confirmed=True,
        ), self.user)
        web.save(self.f.c, self.f.path, dict(
            action='assign_department', customer_id=1, department_id='dep1', operation='add',
            library_version=1, targets=[dict(node_id='sapporo', version=0)],
        ), self.user)
        data = rental.catalog(self.f.c, self.f.path, self.user)
        self.assertEqual(data['cleaningFeeServiceTypes'], list(fees.FEE_SERVICE_TYPES))
        self.assertNotIn('レンタル', data['cleaningFeeServiceTypes'])
        placed = self.uniforms(data['common_contracts'], 'k-lease')
        fee = placed['u-fee']
        self.assertEqual(fee['cleaning_fee'], 1200)
        self.assertNotIn('photo', fee)
        self.assertNotIn('description', fee)
        self.assertEqual(placed['u-zero']['cleaning_fee'], 0)
        plain = self.uniforms(data['common_contracts'], 'k-cl')['u-plain']
        self.assertNotIn('cleaning_fee', plain)
        self.assertNotIn('photo', plain)
        self.assertNotIn('description', plain)
        rent = self.uniforms(data['common_contracts'], 'k-rent')['u-rent']
        self.assertNotIn('cleaning_fee', rent)
        self.assertNotIn('k-free', {item['contract_key'] for item in data['common_contracts']})
        free = self.uniforms(data['contract_masters'], 'k-free', origin='company')['u-free']
        self.assertEqual(free['cleaning_fee'], 800)
        self.assertNotIn('description', free)
        master_fee = self.uniforms(data['contract_masters'], 'k-lease', origin='company')['u-fee']
        self.assertEqual(master_fee['cleaning_fee'], 1200)


def _ensure_jsdom() -> None:
    check = subprocess.run(
        ['node', '-e', "require('jsdom')"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if check.returncode == 0:
        return
    install = subprocess.run(
        ['npm', 'install', '--no-save', 'jsdom@24'],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if install.returncode != 0:
        raise RuntimeError(install.stdout + install.stderr)


class StructureCleaningFeeDomTest(unittest.TestCase):
    def test_uniform_cards_show_cleaning_fee(self):
        _ensure_jsdom()
        check = subprocess.run(
            ['node', '--check', str(ROOT / 'rental_management' / 'app.js')],
            capture_output=True,
            text=True,
        )
        self.assertEqual(check.returncode, 0, check.stderr)
        result = subprocess.run(
            ['node', str(DOM_JS)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('ok', result.stdout)


if __name__ == '__main__':
    unittest.main()
