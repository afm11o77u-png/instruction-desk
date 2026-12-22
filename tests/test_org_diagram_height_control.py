"""図の高さスライダーが構成図の枠より上にあること（ダミーHTML）。"""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class OrgDiagramHeightControlTest(unittest.TestCase):
    def test_shared_helper_exists(self):
        src = (ROOT / 'org-diagram-height.js').read_text(encoding='utf-8')
        self.assertIn('InstructionDeskDiagramHeight', src)
        self.assertIn('placeBeforeFrame', src)
        self.assertIn('storageKey', src)

    def test_customer_contracts_moves_slider_above_tree(self):
        org = (ROOT / 'request-organizations.js').read_text(encoding='utf-8')
        self.assertIn('placeOrgDiagramHeightAbove', org)
        self.assertIn("insertBefore(size,tree)", org)
        # HTML は図の下に置いたまま（request-web.html は触らない）で、JS が上へ移す
        html = (ROOT / 'request-web.html').read_text(encoding='utf-8')
        tree_i = html.find('id="org-tree"')
        size_i = html.find('class="org-diagram-size"')
        self.assertGreater(tree_i, 0)
        self.assertGreater(size_i, tree_i)
        css = (ROOT / 'request-web.css').read_text(encoding='utf-8')
        self.assertRegex(css, r'\.org-diagram-panel\s+\.org-diagram-size\{[^}]*margin-top:0;margin-bottom:12px')

    def test_rental_slider_above_structure_body(self):
        html = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')
        self.assertIn('id="structure-diagram-size"', html)
        self.assertIn('id="structure-body"', html)
        app = (ROOT / 'rental_management' / 'app.js').read_text(encoding='utf-8')
        self.assertIn('instruction-desk.rental-structure-height', app)
        self.assertIn('defaultHeight: 520', app)
        self.assertIn('placeStructureHeightInFrame', app)
        css = (ROOT / 'rental_management' / 'style.css').read_text(encoding='utf-8')
        self.assertIn('height:520px', css)
        self.assertIn('.rental-structure-head{position:sticky;top:0', css)
        self.assertIn('.stat-main', css)
        self.assertIn('.stat-breakdown{list-style:none;margin:0;padding:0;display:flex;flex-wrap:nowrap', css)
        self.assertIn('.stat-breakdown li{font-size:11px', css)
        self.assertIn('.stat.alert{border-top-color:#bc8c43}', css)
        self.assertNotIn('background:#fff8f0', css)


if __name__ == '__main__':
    unittest.main()
