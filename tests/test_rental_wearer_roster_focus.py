"""着用者一覧の行フォーカス枠（ダミーデータのみ）。"""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')
CSS = (ROOT / 'rental_management' / 'style.css').read_text(encoding='utf-8')
STYLE_VERSION = '20261225_issue_new_contract_products'


class WearerRosterFocusCssTest(unittest.TestCase):
    def test_focus_ring_uses_inset_cell_shadows(self):
        self.assertIn(f'/rental/style.css?v={STYLE_VERSION}', HTML)
        self.assertNotIn(
            '#wearers-roster-rows tr[data-roster-wearer]:focus{outline:2px solid #287050',
            CSS,
        )
        self.assertIn('#wearers-roster-rows tr[data-roster-wearer]:focus{outline:none}', CSS)
        self.assertIn(
            '#wearers-roster-rows tr[data-roster-wearer]:focus td{box-shadow:inset 0 2px 0 #287050,inset 0 -2px 0 #287050}',
            CSS,
        )
        self.assertIn(
            '#wearers-roster-rows tr[data-roster-wearer]:focus td:first-child{box-shadow:inset 2px 0 0 #287050,inset 0 2px 0 #287050,inset 0 -2px 0 #287050}',
            CSS,
        )
        self.assertIn(
            '#wearers-roster-rows tr[data-roster-wearer]:focus td:last-child{box-shadow:inset -2px 0 0 #287050,inset 0 2px 0 #287050,inset 0 -2px 0 #287050}',
            CSS,
        )

    def test_hover_backgrounds_unchanged(self):
        self.assertIn('#wearers-roster-rows tr[data-roster-wearer]:hover{background:#e7f3ea}', CSS)
        self.assertIn('#wearers-roster-rows tr[data-roster-wearer]:hover td{background:#e7f3ea}', CSS)
        self.assertIn(
            '#wearers-roster-rows tr[data-roster-wearer]:hover td.roster-actions{background:#e7f3ea}',
            CSS,
        )

    def test_actions_column_keeps_existing_shadow(self):
        self.assertIn(
            'td.roster-actions{position:sticky;right:0;z-index:2;border-left:2px solid #c9d8cf;box-shadow:-4px 0 8px -4px rgba(0,0,0,.12)}',
            CSS,
        )
        self.assertIn(
            '#wearers-roster-rows tr[data-roster-wearer]:focus td.roster-actions{box-shadow:inset -2px 0 0 #287050,inset 0 2px 0 #287050,inset 0 -2px 0 #287050,-4px 0 8px -4px rgba(0,0,0,.12)}',
            CSS,
        )

    def test_barcode_wearer_list_focus_outline_unchanged(self):
        self.assertIn('#rows tr[data-select-wearer]:focus{outline:2px solid #287050;outline-offset:-2px}', CSS)


if __name__ == '__main__':
    unittest.main()
