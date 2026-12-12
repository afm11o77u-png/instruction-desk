"""後方互換: 取引削除後の納品書／バーコード拠点プロファイルは test_site_profile_cleanup へ移した。"""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class RedirectedHooksTest(unittest.TestCase):
    def test_trade_ui_gone_and_new_bulk_present(self):
        js = (ROOT / 'request-web.js').read_text(encoding='utf-8')
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        html = (ROOT / 'request-web.html').read_text(encoding='utf-8')
        self.assertIn('details-site-profile', js)
        self.assertIn('bulk_site_profile', js)
        self.assertNotIn('tradeTypes', js)
        self.assertIn('20261212_cleaning_fee_ledger_import', server)
        self.assertNotIn('details-site-profile', html)
        self.assertNotIn('20261212_cleaning_fee_ledger_import', html)


if __name__ == '__main__':
    unittest.main()
