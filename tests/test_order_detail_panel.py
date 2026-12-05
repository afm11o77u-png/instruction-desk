"""指示書一覧の詳細パネル：行クリックで DOM に要点が出ること、営業では印刷・ピッキング非表示。"""
from __future__ import annotations

import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / 'app.js').read_text(encoding='utf-8')
HTML = (ROOT / 'index.html').read_text(encoding='utf-8')
CSS = (ROOT / 'style.css').read_text(encoding='utf-8')
DOM_JS = ROOT / 'tests' / 'test_order_detail_panel_dom.js'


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
        raise RuntimeError('jsdom を入れられませんでした:\n' + install.stdout + install.stderr)


class OrderDetailPanelTest(unittest.TestCase):
    def test_panel_is_section_with_readable_color(self):
        self.assertIn('<section id="orderdetail"', HTML)
        self.assertNotIn('<aside id="orderdetail"', HTML)
        rule = re.search(r'\.order-detail\{([^}]+)\}', CSS)
        self.assertIsNotNone(rule)
        self.assertIn('color:#1b2a1f', rule.group(1))
        self.assertIn('background:#fff', rule.group(1))

    def test_row_click_fills_panel_dom_and_hides_flags_for_sales(self):
        _ensure_jsdom()
        r = subprocess.run(
            ['node', str(DOM_JS)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('ok', r.stdout)
        # wiring still present
        self.assertIn('openOrderDetail', APP)
        self.assertIn('interactive=e.target.closest', APP)


if __name__ == '__main__':
    unittest.main()
