"""一覧の並べ替え用API（全件取得・読みキー）とExcelの既定順（ダミーデータのみ）。"""
from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

from rental_management import name_reading
from rental_management import service as r


ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')
APP = (ROOT / 'rental_management' / 'app.js').read_text(encoding='utf-8')
CSS = (ROOT / 'rental_management' / 'style.css').read_text(encoding='utf-8')
APP_VERSION = '20261225_issue_new_contract_products'
STYLE_VERSION = '20261225_issue_new_contract_products'


class ListColumnSortApiTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='ダミー顧客甲')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M', 'L', '9', '10'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='')],
            sites=[dict(id='site-a', customer_id=1, name='本店')],
            presets=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body):
        return r.save(self.path, self.data, self.owner, body)

    def wearer(self, **kwargs):
        body = dict(entity='wearer', customer_id=1, status='在籍', contract_ids=[], employee_code='')
        body.update(kwargs)
        return self.save(body)['id']

    def listed(self, **params):
        return r.get(self.path, self.data, dict(entity='wearers', customer_id=1, **params))

    def test_cache_version_and_sort_hooks(self):
        self.assertIn(f'/rental/app.js?v={APP_VERSION}', HTML)
        self.assertIn(f'/rental/style.css?v={STYLE_VERSION}', HTML)
        self.assertIn('data-sort-key', APP)
        self.assertIn("query.all = 1", APP)
        self.assertIn('sortUniformWearerRows', APP)
        self.assertIn('th.sort-head[aria-sort="ascending"]::after', CSS)
        self.assertIn('th.sort-head[aria-sort="descending"]::after', CSS)

    def test_all_flag_returns_every_filtered_wearer_with_sort_reading(self):
        ids = []
        for i in range(55):
            ids.append(self.wearer(name=f'ダミー{i:02d}', kana=f'カナ{i:02d}', department='営業部'))
        page1 = self.listed(page=1, status='在籍')
        self.assertEqual(page1['total'], 55)
        self.assertEqual(len(page1['rows']), 50)
        all_rows = self.listed(all=1, status='在籍', department='営業部')
        self.assertEqual(all_rows['total'], 55)
        self.assertEqual(len(all_rows['rows']), 55)
        self.assertEqual([row['id'] for row in all_rows['rows']], [row['id'] for row in self.listed(page=1)['rows'] + self.listed(page=2)['rows']])
        self.assertTrue(all('kana_reading' not in row for row in all_rows['rows']))
        self.assertTrue(all(row.get('sort_reading') for row in all_rows['rows']))
        aoki = self.wearer(name='青木', kana='', department='営業部')
        listed = next(row for row in self.listed(all=1)['rows'] if row['id'] == aoki)
        self.assertEqual(listed['kana'], '')
        self.assertEqual(listed['sort_reading'], name_reading.normalize_reading(name_reading.estimate_reading('青木')))
        self.assertNotIn('kana_reading', listed)

    def test_roster_exposes_sort_reading_and_excel_keeps_default_order(self):
        self.wearer(name='鈴木', kana='スズキ', department='営業部')
        self.wearer(name='青木', kana='', department='営業部')
        roster = r.wearer_roster(self.path, self.data, dict(customer_id=1, department='営業部'))
        self.assertEqual([row['name'] for row in roster['rows']], ['青木', '鈴木'])
        self.assertTrue(all(row.get('sort_reading') for row in roster['rows']))
        self.assertTrue(all('kana_reading' not in row for row in roster['rows']))
        code, blob, *_ = r.wearer_roster_xlsx(self.path, self.data, dict(customer_id=1, department='営業部'))
        self.assertEqual(code, 200)
        sheet = load_workbook(io.BytesIO(blob)).active
        excel_names = [sheet.cell(row, 2).value for row in range(3, 3 + len(roster['rows']))]
        self.assertEqual(excel_names, ['青木', '鈴木'])


if __name__ == '__main__':
    unittest.main()
