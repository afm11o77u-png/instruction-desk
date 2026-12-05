"""指示書一覧の詳細パネル：行クリック表示、営業では印刷・ピッキング非表示。"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / 'app.js').read_text(encoding='utf-8')
HTML = (ROOT / 'index.html').read_text(encoding='utf-8')
CSS = (ROOT / 'style.css').read_text(encoding='utf-8')


class OrderDetailPanelTest(unittest.TestCase):
    def test_row_click_opens_panel_and_sales_hides_print_picking(self):
        self.assertIn('id="orderdetail"', HTML)
        self.assertIn('openOrderDetail', APP)
        self.assertIn('tr.order-row[data-id]', APP)
        self.assertIn('interactive=e.target.closest', APP)
        gate = re.search(r'function canSeeDetailFlags\(\)\{.*?\}', APP)
        self.assertIsNotNone(gate)
        body = gate.group(0)
        self.assertIn('hasOwnerPower()', body)
        self.assertIn("role==='floor'", body)
        self.assertNotIn("role==='sales'", body)
        block = re.search(r'function orderDetailHtml\(o\)\{.*?\nfunction ', APP, re.S)
        self.assertIsNotNone(block)
        detail = block.group(0)
        self.assertIn('canSeeDetailFlags()', detail)
        self.assertIn('印刷済', detail)
        self.assertIn('ピッキング済', detail)
        self.assertIn('dueStatusText', detail)
        self.assertIn('1280px', CSS)
        self.assertIn('table-layout:fixed', CSS)


if __name__ == '__main__':
    unittest.main()
