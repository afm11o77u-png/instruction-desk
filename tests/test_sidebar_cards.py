"""メイン左メニューのカード型CSSが index だけに載ること。"""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _lin(channel: int) -> float:
    value = channel / 255
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def _luminance(color: str) -> float:
    hex_color = color.lstrip('#')
    red, green, blue = int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
    return 0.2126 * _lin(red) + 0.7152 * _lin(green) + 0.0722 * _lin(blue)


def _contrast(foreground: str, background: str) -> float:
    lighter, darker = sorted((_luminance(foreground), _luminance(background)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


class SidebarCardsSourceTest(unittest.TestCase):
    def test_css_is_scoped_and_served(self):
        css = (ROOT / 'sidebar-cards.css').read_text(encoding='utf-8')
        index = (ROOT / 'index.html').read_text(encoding='utf-8')
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        estimates = (ROOT / 'estimates.html').read_text(encoding='utf-8')
        admin = (ROOT / 'general-admin.html').read_text(encoding='utf-8')
        cleaning = (ROOT / 'cleaning-sort.html').read_text(encoding='utf-8')
        rental = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')

        self.assertIn('/sidebar-cards.css?v=20270101_sidebar_mint', index)
        self.assertIn("'/sidebar-cards.css'", server)
        self.assertNotIn('sidebar-cards.css', estimates)
        self.assertNotIn('sidebar-cards.css', admin)
        self.assertNotIn('sidebar-cards.css', cleaning)
        self.assertNotIn('sidebar-cards.css', rental)

        self.assertIn('body > aside {', css)
        self.assertIn('#1e4a36', css)
        self.assertIn('#e6f2ea', css)
        self.assertIn('#edf5ef', css)
        self.assertIn('#285944', css)
        self.assertIn('#c5ddce', css)
        self.assertIn('#203c2e', css)
        self.assertIn('#d5e9dc', css)
        self.assertIn('#163828', css)
        self.assertIn('#f1f8f3', css)
        self.assertIn('#b9d4c3', css)
        self.assertIn('#e9f3ec', css)
        self.assertIn('#ffffff', css)
        self.assertIn('#f4faf6', css)
        self.assertIn('body > aside .exebadge', css)
        self.assertIn('#c62828', css)
        self.assertIn('body > aside .nav-badge', css)
        self.assertIn('#c2410c', css)
        self.assertIn('accountbar-collapsible', css)
        self.assertIn('accountbar-toggle', css)
        self.assertNotIn('#eeefeb', css)
        self.assertNotIn('#315f4a', css)
        self.assertIn('#nav-barcode-issue', css)
        self.assertIn('legacy-nav', css)
        self.assertIn('body.sidebar-pip-host', css)
        self.assertIn('@media (max-width: 720px)', css)
        self.assertIn('@media (max-width: 1100px)', css)
        self.assertNotIn('cleaning-sort', css)
        self.assertNotIn('.est-sidebar', css)
        self.assertNotIn('.ga-menu', css)
        self.assertIn('padding-left: 25px', css)
        self.assertIn('padding-right: 25px', css)
        self.assertIn('gap: 20px', css)
        self.assertIn('content: none', css)
        self.assertIn('Yu Gothic UI', css)

        card = css.split('body > aside #desknav .navsubgroup,', 1)[1].split('}', 1)[0]
        self.assertIn('linear-gradient(180deg, #e6f2ea, #edf5ef)', card)
        self.assertIn('border: 0', card)
        self.assertIn('box-shadow: none', card)
        self.assertIn('border-radius: 12px', card)
        heading = css.split('body > aside #desknav .navsubgroup-heading,', 1)[1].split('}', 1)[0]
        self.assertIn('background: transparent', heading)
        self.assertIn('color: #285944', heading)
        self.assertIn('border-bottom: 1px solid #c5ddce', heading)
        nav = css.split('body > aside #desknav .nav,', 1)[1].split('}', 1)[0]
        self.assertIn('color: #203c2e', nav)
        self.assertIn('justify-content: flex-start', nav)
        active = css.split('body > aside #desknav .nav.active,', 1)[1].split('}', 1)[0]
        self.assertIn('background: #1e4a36', active)
        self.assertIn('color: #ffffff', active)
        barcode = css.split('body > aside #markopsnav > #nav-barcode-issue {', 1)[1].split('}', 1)[0]
        self.assertIn('linear-gradient(180deg, #e6f2ea, #edf5ef)', barcode)
        navrow = css.split('body > aside #desknav .navrow .nav,', 1)[1].split('}', 1)[0]
        self.assertIn('background: #f1f8f3', navrow)
        self.assertIn('border: 1px solid #b9d4c3', navrow)
        account = css.split('body > aside #accountbar.accountbar-collapsible {', 1)[1].split('}', 1)[0]
        self.assertIn('background: #e9f3ec', account)
        self.assertIn('color: #1e4a36', account)

    def test_small_text_contrast_on_sidebar_cards(self):
        pairs = (
            ('#cfe6d7', '#1e4a36'),
            ('#f4faf6', '#1e4a36'),
            ('#285944', '#e6f2ea'),
            ('#285944', '#edf5ef'),
            ('#203c2e', '#e6f2ea'),
            ('#203c2e', '#edf5ef'),
            ('#163828', '#d5e9dc'),
            ('#1e4a36', '#f1f8f3'),
            ('#1e4a36', '#e6f2ea'),
            ('#1e4a36', '#e9f3ec'),
            ('#3f5d4c', '#e9f3ec'),
            ('#ffffff', '#1e4a36'),
            ('#ffffff', '#c62828'),
            ('#ffffff', '#c2410c'),
        )
        for foreground, background in pairs:
            self.assertGreaterEqual(
                _contrast(foreground, background),
                4.5,
                f'{foreground} on {background}',
            )


if __name__ == '__main__':
    unittest.main()
