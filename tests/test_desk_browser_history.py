"""ブラウザ履歴ヘルパーとキャッシュバスター、既存の画面遷移をソースで確認する。"""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = (ROOT / 'index.html').read_text(encoding='utf-8')
HELPER = (ROOT / 'desk-history.js').read_text(encoding='utf-8')
APP = (ROOT / 'app.js').read_text(encoding='utf-8')
PLACEMENT = (ROOT / 'placement.js').read_text(encoding='utf-8')
SERVER = (ROOT / 'server.py').read_text(encoding='utf-8')
RENTAL = (ROOT / 'rental_management' / 'app.js').read_text(encoding='utf-8')
STOCK = (ROOT / 'stock-desk' / 'static' / 'app.js').read_text(encoding='utf-8')


class DeskBrowserHistorySourceTest(unittest.TestCase):
    def test_helper_is_served_and_loaded(self):
        self.assertIn("'/desk-history.js'", SERVER)
        self.assertIn('/desk-history.js?v=20261231_browser_history3', INDEX)
        self.assertIn('pushState', HELPER)
        self.assertIn('popstate', HELPER)
        self.assertIn('function recordDeskHistory', APP)
        self.assertIn('restoreDeskHistoryFromLocation', APP)
        self.assertIn('setFrameUrl', HELPER)
        self.assertIn('recordDeskHistory()', APP)

    def test_iframe_embed_does_not_double_push(self):
        self.assertIn("if (embedded || restoring || mode !== 'push') history.replaceState", RENTAL)
        self.assertIn('notifyDeskEmbedNav()', RENTAL)
        self.assertIn("searchParams.set('embed', '1')", RENTAL)
        self.assertIn('silent:embedded', STOCK)

    def test_existing_redirects_and_stock_return_remain(self):
        server = SERVER
        self.assertIn("'/rental':'rental-home'", server)
        self.assertIn("'/?module=info&view=barcode-issue'", server)
        self.assertIn("setStockSection('list',{replaceHistory:true})", STOCK)
        self.assertIn('waitDialogHistoryIdle', STOCK)
        self.assertIn('window.parent.DeskHistory', STOCK)
        po = (ROOT / 'stock-desk' / 'static' / 'purchase_orders.js').read_text(encoding='utf-8')
        self.assertIn("dlg.oncancel=(ev)=>{ev.preventDefault();close()}", po)
        self.assertIn("dlg.dataset.deskDirty='1'", po)
        self.assertIn('stock-list-return:start', STOCK)

    def test_out_of_scope_notes_sources_exist(self):
        # クリーニング仕分けは実URL遷移のため、ヘルパーはダイアログ用に載せる。
        cleaning = (ROOT / 'cleaning-sort.html').read_text(encoding='utf-8')
        self.assertIn('/desk-history.js?v=20261231_browser_history3', cleaning)
        self.assertIn('href="/cleaning-sort/outbound"', cleaning)


if __name__ == '__main__':
    unittest.main()
