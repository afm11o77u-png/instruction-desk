"""在庫一覧から発注へ移ったあと、途中キャンセルなら一覧へ戻す。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
APP = (ROOT / 'static' / 'app.js').read_text(encoding='utf-8')
PO = (ROOT / 'static' / 'purchase_orders.js').read_text(encoding='utf-8')
INDEX = (ROOT / 'static' / 'index.html').read_text(encoding='utf-8')
PLACEMENT = (REPO / 'placement.js').read_text(encoding='utf-8')
DOM_JS = Path(__file__).with_suffix('.js')


def _ensure_jsdom() -> None:
    check = subprocess.run(
        ['node', '-e', "require('jsdom')"],
        cwd=REPO,
        capture_output=True,
        text=True,
    )
    if check.returncode == 0:
        return
    install = subprocess.run(
        ['npm', 'install', '--no-save', 'jsdom@24'],
        cwd=REPO,
        capture_output=True,
        text=True,
    )
    if install.returncode != 0:
        raise RuntimeError(install.stdout + install.stderr)


class StockOrderReturnTest(unittest.TestCase):
    def test_syntax(self):
        for name in ('app.js', 'purchase_orders.js'):
            check = subprocess.run(
                ['node', '--check', str(ROOT / 'static' / name)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(check.returncode, 0, check.stderr)

    def test_versions_and_parent_nav_sync(self):
        self.assertIn('app.js?v=20261231_stock_order_return2', INDEX)
        self.assertIn('purchase_orders.js?v=20261231_stock_order_return2', INDEX)
        self.assertIn('finishStockListReturnLeave(leavingReturn)', APP)
        self.assertIn("if(state.section!=='orders')return false", APP)
        self.assertIn("if(typeof state!=='undefined'&&state.section&&state.section!=='orders')return", PO)
        self.assertIn("e.data.type==='stock-section-changed'", PLACEMENT)
        self.assertIn('syncStockNav(normalizeStockSection(e.data.section))', PLACEMENT)

    def test_cancel_keeps_discard_confirm_and_direct_orders_unchanged(self):
        self.assertIn("if(draft.dirty&&!window.confirm('入力中の内容を破棄しますか？'))return", PO)
        self.assertIn('create.onclick=()=>PurchaseOrders.openEditor(null)', PO)
        self.assertIn('if(await poAfterCompleted())return', PO)
        self.assertIn('PurchaseOrders.renderDetail(next)', PO)

    def test_jsdom_list_state_roundtrip(self):
        _ensure_jsdom()
        result = subprocess.run(
            ['node', str(DOM_JS)],
            cwd=REPO,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('ok', result.stdout)


if __name__ == '__main__':
    unittest.main()
