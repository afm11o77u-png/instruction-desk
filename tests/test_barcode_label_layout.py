"""バーコードラベルレイアウトの normalize / 顧客保存 / 会社詳細 / catalog。"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Keep workspace root ahead of stock-desk so `import server` resolves to the desk server.
sys.path.insert(0, str(ROOT / 'stock-desk'))
sys.path.insert(0, str(ROOT))

import barcode_label_layout as bll
import stock
import test_web_request_settings as fixture
import web_requests as w
import web_request_organizations as org

VALID = {
    'version': 1,
    'template': 'emp',
    'size': '50x24',
    'rows': [
        {'type': 'text', 'cells': [{'field': 'customer_name', 'bold': False, 'size_pt': 7, 'align': 'left'}]},
        {
            'type': 'text',
            'cells': [
                {'field': 'employee_code', 'bold': False, 'size_pt': 8, 'align': 'left'},
                {'field': 'product_name', 'bold': True, 'size_pt': 9, 'align': 'left'},
            ],
        },
        {'type': 'text', 'cells': [{'field': 'size', 'bold': False, 'size_pt': 8, 'align': 'left'}]},
        {
            'type': 'barcode',
            'cells': [{'field': 'employee_code'}, {'field': 'product_code'}],
            'height_mm': 7,
            'show_text': True,
        },
    ],
}


class NormalizeTest(unittest.TestCase):
    def test_valid_and_clear(self):
        out = bll.normalize(VALID)
        self.assertEqual(out['size'], '50x24')
        self.assertEqual(out['template'], 'emp')
        self.assertIsNone(bll.normalize(None))
        self.assertIsNone(bll.normalize(''))

    def test_legacy_barcode_row_coerces_to_unit_barcode(self):
        out = bll.normalize(VALID)
        barcode = next(r for r in out['rows'] if r['type'] == 'barcode')
        self.assertEqual(barcode['cells'], [{'field': 'unit_barcode'}])
        self.assertEqual(barcode['height_mm'], 7)
        self.assertTrue(barcode['show_text'])
        # テキスト行とサイズは維持
        self.assertEqual(out['rows'][0]['cells'][0]['field'], 'customer_name')
        self.assertEqual(out['rows'][1]['cells'][1]['field'], 'product_name')
        self.assertEqual(out['size'], '50x24')
        # parse_stored（表示・API）でも同様
        stored = bll.encode_for_storage(VALID)
        parsed = bll.parse_stored(stored)
        self.assertEqual(
            next(r for r in parsed['rows'] if r['type'] == 'barcode')['cells'],
            [{'field': 'unit_barcode'}],
        )
        # すでに1本の新形式もそのまま
        modern = json.loads(json.dumps(VALID))
        modern['rows'][-1]['cells'] = [{'field': 'unit_barcode'}]
        modern['rows'][-1]['height_mm'] = 8
        modern['rows'][-1]['show_text'] = False
        again = bll.normalize(modern)
        barcode2 = next(r for r in again['rows'] if r['type'] == 'barcode')
        self.assertEqual(barcode2['cells'], [{'field': 'unit_barcode'}])
        self.assertEqual(barcode2['height_mm'], 8)
        self.assertFalse(barcode2['show_text'])

    def test_rejects_with_japanese(self):
        cases = [
            {**VALID, 'rows': [{'type': 'text', 'cells': [{'field': 'unknown', 'bold': False, 'size_pt': 8, 'align': 'left'}]}]},
            {**VALID, 'size': '99x99'},
            {**VALID, 'size': '50x80'},  # barcode row still present
            {**VALID, 'rows': VALID['rows'] + VALID['rows']},  # >6
            {**VALID, 'rows': [{'type': 'text', 'cells': [{'field': 'size', 'bold': False, 'size_pt': 99, 'align': 'left'}]}]},
            {**VALID, 'rows': [{'type': 'text', 'cells': [{'field': 'customer_name', 'bold': False, 'size_pt': 8, 'align': 'left'}] * 1}], 'pad': 'あ' * 4500},
        ]
        # force 4000+ via oversized string field dumped in json
        oversized = json.loads(json.dumps(VALID))
        oversized['rows'][0]['cells'][0]['note'] = 'x' * 4500
        cases.append(oversized)
        for bad in cases:
            with self.subTest(bad=str(bad)[:80]):
                with self.assertRaises(ValueError) as ctx:
                    bll.normalize(bad)
                self.assertRegex(ctx.exception.args[0], r'[ぁ-んァ-ン一-龥]')


class SaveCustomerLayoutTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'stock.sqlite3'
        self.c = stock.connect(self.path)
        stock.initialize(self.c)

    def tearDown(self):
        self.c.close()
        self.tmp.cleanup()

    def test_save_omit_clear(self):
        row = stock.save_customer(self.c, {'name': 'ダミー顧客甲', 'active': True, 'barcodeLabelLayout': VALID})
        self.assertEqual(row['barcodeLabelLayout']['template'], 'emp')
        kept = stock.save_customer(self.c, {'id': row['id'], 'name': 'ダミー顧客甲', 'memo': 'メモ'})
        self.assertEqual(kept['barcodeLabelLayout']['size'], '50x24')
        cleared = stock.save_customer(self.c, {'id': row['id'], 'name': 'ダミー顧客甲', 'barcodeLabelLayout': None})
        self.assertIsNone(cleared['barcodeLabelLayout'])
        self.c.commit()
        cat = w.catalog(self.path)
        found = next(c for c in cat['customers'] if c['id'] == row['id'])
        self.assertIsNone(found['barcodeLabelLayout'])

    def test_old_table_without_column(self):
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
        row = stock.save_customer(self.c, {'name': '旧表顧客', 'active': True, 'barcodeLabelLayout': VALID})
        self.assertEqual(row['barcodeLabelLayout']['size'], '50x24')
        again = stock.customer_row(self.c, row['id'])
        self.assertEqual(again['barcodeLabelLayout']['template'], 'emp')


class CompanyDetailsLayoutTest(unittest.TestCase):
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

    def test_company_saves_layout_site_ignores(self):
        loaded = w.save(self.c, self.path, dict(action='load_site_details', customer_id=1), self.owner)
        saved = w.save(self.c, self.path, self._base(loaded, barcodeLabelLayout=VALID), self.owner)
        self.assertEqual(saved['customer']['barcodeLabelLayout']['size'], '50x24')
        cat = w.catalog(self.path)
        self.assertEqual(next(c for c in cat['customers'] if c['id'] == 1)['barcodeLabelLayout']['template'], 'emp')
        site = w.save(self.c, self.path, dict(
            action='save_site_details', customer_id=1, node_id='site',
            orgVersion=saved['orgVersion'], customerUpdatedAt=saved['customerUpdatedAt'],
            officialName='札幌店', kana='', postalCode='061', address='北区',
            phone='', fax='', contact='', email='', memo='店',
            barcodeLabelLayout=None,
        ), self.owner)
        self.assertEqual(site['customer']['barcodeLabelLayout']['size'], '50x24')


class UnitsWearerFieldsTest(unittest.TestCase):
    def test_units_include_wearer_codes(self):
        from rental_management import service as r
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / 'rental.sqlite3'
        r.initialize(path)
        owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        data = dict(
            customers=[dict(id=1, name='顧客A')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='')],
            sites=[], presets=[],
        )
        k = r.save(path, data, owner, dict(
            entity='contract', customer_id=1, name='契約', kind='個人レンタル',
            start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=3)],
        ))['id']
        w_id = r.save(path, data, owner, dict(
            entity='wearer', customer_id=1, employee_code='E9', name='山田',
            department='製造', status='在籍', contract_ids=[k],
        ))['id']
        u = r.save(path, data, owner, dict(
            entity='unit', customer_id=1, barcode='U9', customer_product_id=10, size='M', status='待機',
        ))['id']
        r.save(path, data, owner, dict(
            entity='loan', action='issue', unit_id=u, wearer_id=w_id, contract_id=k, issued_date='2026-11-01',
        ))
        row = r.get(path, data, dict(entity='units', id=u))['rows'][0]
        self.assertEqual(row['wearer_employee_code'], 'E9')
        self.assertEqual(row['wearer_department'], '製造')
        self.assertEqual(row['wearer_name'], '山田')


if __name__ == '__main__':
    unittest.main()
