"""在庫一覧の URL 顧客絞り込みと品番の先頭表示（ダミーデータのみ）。"""
from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import stock

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
APP = (ROOT / 'static' / 'app.js').read_text(encoding='utf-8')
INDEX = (ROOT / 'static' / 'index.html').read_text(encoding='utf-8')
PLACEMENT = (REPO / 'placement.js').read_text(encoding='utf-8')
T = '2026-01-01T00:00:00'


def _ins(c, table, d):
    cols = {r['name']: r for r in c.execute(f'PRAGMA table_info({table})')}
    for k, r in cols.items():
        if k not in d and r['notnull'] and r['dflt_value'] is None and not r['pk']:
            d[k] = T if k.endswith('_at') else 0
    c.execute(f"INSERT INTO {table}({','.join(d)}) VALUES({','.join('?' * len(d))})", list(d.values()))
    return c.execute('SELECT last_insert_rowid()').fetchone()[0]


class StockListUrlPinTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.c = stock.connect(str(Path(self.tmp.name) / 't.sqlite3'))
        stock.initialize(self.c)
        c = self.c
        site = _ins(c, 'locations', {'name': '本社', 'active': 1, 'created_at': T, 'updated_at': T})
        shelf_a = _ins(c, 'locations', {'name': '棚A', 'parent_id': site, 'active': 1, 'created_at': T, 'updated_at': T})
        shelf_b = _ins(c, 'locations', {'name': '棚B', 'parent_id': site, 'active': 1, 'created_at': T, 'updated_at': T})
        sup = _ins(c, 'suppliers', {'name': '仕入先A', 'created_at': T, 'updated_at': T})
        self.cust = _ins(c, 'customers', {'name': 'ダミー顧客甲', 'office_code': '1001', 'active': 1, 'created_at': T, 'updated_at': T})
        other = _ins(c, 'customers', {'name': 'ダミー顧客乙', 'office_code': '1002', 'active': 1, 'created_at': T, 'updated_at': T})
        first = _ins(c, 'products', {'code': 'AAA', 'name': '先行品', 'color': '', 'supplier_id': sup, 'active': 1, 'created_at': T, 'updated_at': T})
        target = _ins(c, 'products', {'code': 'ZZZ-TARGET', 'name': '対象品', 'color': '', 'supplier_id': sup, 'active': 1, 'created_at': T, 'updated_at': T})
        cp_first = _ins(c, 'customer_products', {'customer_id': self.cust, 'product_id': first, 'embroidery': '', 'active': 1, 'created_at': T, 'updated_at': T})
        cp_target = _ins(c, 'customer_products', {'customer_id': self.cust, 'product_id': target, 'embroidery': '', 'active': 1, 'created_at': T, 'updated_at': T})
        cp_other = _ins(c, 'customer_products', {'customer_id': other, 'product_id': target, 'embroidery': '', 'active': 1, 'created_at': T, 'updated_at': T})
        for i, (cp, size, loc) in enumerate((
            (cp_first, 'M', shelf_a),
            (cp_first, 'L', shelf_a),
            (cp_target, 'M', shelf_a),
            (cp_target, 'L', shelf_b),
            (cp_other, 'M', shelf_a),
        )):
            _ins(c, 'lots', {
                'customer_product_id': cp, 'size_label': size, 'location_id': loc,
                'unit_cost': 100, 'qty_received': 2, 'qty_remaining': 2,
                'basis_date': '2026-01-01', 'received_on': '2026-01-01', 'received_unknown': 0,
                'payout_order': 0, 'condition': 'new', 'cost_pending': 0,
                'created_at': T, 'updated_at': T,
            })
        c.commit()

    def tearDown(self):
        self.c.close()
        self.tmp.cleanup()

    def test_pin_code_moves_matching_rows_ahead_of_limit(self):
        plain = stock.stock_lot_page(self.c, {'customerId': str(self.cust)}, lot_limit=2)
        self.assertEqual([lot['code'] for lot in plain['lots']], ['AAA', 'AAA'])
        pinned = stock.stock_lot_page(
            self.c, {'customerId': str(self.cust), 'code': 'ZZZ-TARGET'}, lot_limit=2,
        )
        self.assertEqual([lot['code'] for lot in pinned['lots']], ['ZZZ-TARGET', 'ZZZ-TARGET'])
        self.assertEqual({lot['size'] for lot in pinned['lots']}, {'M', 'L'})
        self.assertEqual(pinned['lotCount'], 4)
        full = stock.stock_lot_page(
            self.c, {'customerId': str(self.cust), 'code': 'ZZZ-TARGET'}, lot_limit=None,
        )
        self.assertEqual([lot['code'] for lot in full['lots'][:2]], ['ZZZ-TARGET', 'ZZZ-TARGET'])
        self.assertEqual([lot['code'] for lot in full['lots'][2:]], ['AAA', 'AAA'])
        self.assertTrue(all(lot['customerId'] == self.cust for lot in full['lots']))

    def test_missing_code_keeps_normal_customer_order(self):
        plain = stock.stock_lot_page(self.c, {'customerId': str(self.cust)}, lot_limit=None)
        missing = stock.stock_lot_page(
            self.c, {'customerId': str(self.cust), 'code': 'NO-SUCH'}, lot_limit=None,
        )
        self.assertEqual([lot['id'] for lot in missing['lots']], [lot['id'] for lot in plain['lots']])

    def test_unspecified_url_keeps_default_order(self):
        plain = stock.stock_lot_page(self.c, {}, lot_limit=None)
        again = stock.stock_lot_page(self.c, {}, lot_limit=2)
        self.assertGreaterEqual(len({lot['customerId'] for lot in plain['lots']}), 2)
        self.assertEqual([lot['id'] for lot in again['lots']], [lot['id'] for lot in plain['lots'][:2]])
        self.assertEqual(again['lotCount'], len(plain['lots']))

    def test_client_reads_url_and_parent_passes_params(self):
        self.assertIn('function applyStockListUrlParams()', APP)
        self.assertIn("params.get('customerId')", APP)
        self.assertIn("params.get('code')", APP)
        self.assertIn('if(state.stockPinCode)q.set(\'code\',state.stockPinCode)', APP)
        self.assertIn('applyStockListUrlParams()', APP)
        self.assertIn('customerLabel(selectedCustomer)', APP)
        self.assertIn('app.js?v=20261224_wearer_roster_stock', INDEX)
        self.assertIn('function stockFrameUrl()', PLACEMENT)
        self.assertIn("parent.get('customerId')", PLACEMENT)
        self.assertIn("parent.get('code')", PLACEMENT)
        self.assertIn("new URLSearchParams({embed:'1'})", PLACEMENT)
        self.assertNotIn("want='/inventory/?embed=1'", PLACEMENT)


if __name__ == '__main__':
    unittest.main()
