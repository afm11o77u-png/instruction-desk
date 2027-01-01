"""メイン左メニューのカード型CSSが index だけに載ること。"""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SidebarCardsSourceTest(unittest.TestCase):
    def test_css_is_scoped_and_served(self):
        css = (ROOT / 'sidebar-cards.css').read_text(encoding='utf-8')
        index = (ROOT / 'index.html').read_text(encoding='utf-8')
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        estimates = (ROOT / 'estimates.html').read_text(encoding='utf-8')
        admin = (ROOT / 'general-admin.html').read_text(encoding='utf-8')
        cleaning = (ROOT / 'cleaning-sort.html').read_text(encoding='utf-8')
        rental = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')

        self.assertIn('/sidebar-cards.css?v=20270101_sidebar_cards', index)
        self.assertIn("'/sidebar-cards.css'", server)
        self.assertNotIn('sidebar-cards.css', estimates)
        self.assertNotIn('sidebar-cards.css', admin)
        self.assertNotIn('sidebar-cards.css', cleaning)
        self.assertNotIn('sidebar-cards.css', rental)

        self.assertIn('body > aside {', css)
        self.assertIn('#eeefeb', css)
        self.assertIn('#315f4a', css)
        self.assertIn('#nav-barcode-issue', css)
        self.assertIn('legacy-nav', css)
        self.assertIn('@media (max-width: 720px)', css)
        self.assertIn('@media (max-width: 1100px)', css)
        self.assertNotIn('cleaning-sort', css)
        self.assertNotIn('.est-sidebar', css)
        self.assertNotIn('.ga-menu', css)


if __name__ == '__main__':
    unittest.main()
