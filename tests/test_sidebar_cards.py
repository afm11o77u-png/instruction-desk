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

        self.assertIn('/sidebar-cards.css?v=20270102_sidebar_e_mint', index)
        self.assertIn("'/sidebar-cards.css'", server)
        self.assertNotIn('sidebar-cards.css', estimates)
        self.assertNotIn('sidebar-cards.css', admin)
        self.assertNotIn('sidebar-cards.css', cleaning)
        self.assertNotIn('sidebar-cards.css', rental)

        self.assertIn('body > aside {', css)
        self.assertIn('#1e4a36', css)
        self.assertIn('#275844', css)
        self.assertIn('#163828', css)
        self.assertIn('#cfe6d7', css)
        self.assertIn('#f4faf6', css)
        self.assertIn('#ffffff', css)
        self.assertIn('#1e3a2c', css)
        self.assertIn('#456453', css)
        self.assertIn('#e3f1e7', css)
        self.assertIn('#f4faf6', css)
        self.assertIn('#f8fcf9', css)
        self.assertNotIn('#d5e9dc', css)
        self.assertNotIn('#e6f2ea', css)
        self.assertNotIn('#edf5ef', css)
        self.assertIn('#2f6a50', css)
        self.assertIn('#e5f2ea', css)
        self.assertIn('body > aside .exebadge', css)
        self.assertIn('#c62828', css)
        self.assertIn('body > aside .nav-badge', css)
        self.assertIn('#c2410c', css)
        self.assertIn('accountbar-collapsible', css)
        self.assertIn('accountbar-toggle', css)
        self.assertNotIn('#eeefeb', css)
        self.assertNotIn('#315f4a', css)
        self.assertNotIn('#edf3ee', css)
        self.assertNotIn('#e9f3ec', css)
        self.assertNotIn('#f1f8f3', css)
        self.assertNotIn('#285944', css)
        self.assertIn('#nav-barcode-issue', css)
        self.assertIn('legacy-nav', css)
        self.assertIn('body.sidebar-pip-host', css)
        self.assertIn('@media (max-width: 720px)', css)
        self.assertIn('@media (max-width: 1100px)', css)
        self.assertNotIn('cleaning-sort', css)
        self.assertNotIn('.est-sidebar', css)
        self.assertNotIn('.ga-menu', css)
        self.assertNotIn('padding-left: 25px', css)
        self.assertNotIn('gap: 20px', css)
        self.assertIn('gap: 11px', css)
        self.assertIn("content: '›'", css)

        aside = css.split('body > aside {', 1)[1].split('}', 1)[0]
        self.assertIn('background: #1e4a36', aside)
        card = css.split('body > aside #desknav .navsubgroup,', 1)[1].split('}', 1)[0]
        self.assertIn('linear-gradient(180deg, #f4faf6, #f8fcf9)', card)
        self.assertIn('border: 1px solid #1c4634', card)
        self.assertIn('border-radius: 11px', card)
        self.assertIn('box-shadow: 0 1px 2px #0b241833, 0 4px 10px #0b241824', card)
        self.assertNotIn('background: #ffffff', card)
        heading = css.split('body > aside #desknav .navsubgroup-heading,', 1)[1].split('}', 1)[0]
        self.assertIn('background: #163828', heading)
        self.assertIn('color: #cfe6d7', heading)
        nav = css.split('body > aside #desknav .nav,', 1)[1].split('}', 1)[0]
        self.assertIn('color: #1e3a2c', nav)
        self.assertIn('justify-content: space-between', nav)
        hover = css.split('body > aside #desknav .nav:hover,', 1)[1].split('}', 1)[0]
        self.assertIn('background: #e3f1e7', hover)
        self.assertIn('color: #1e3a2c', hover)
        active = css.split('body > aside #desknav .nav.active,', 1)[1].split('}', 1)[0]
        self.assertIn('background: #1e4a36', active)
        self.assertIn('color: #ffffff', active)
        barcode = css.split('body > aside #markopsnav > #nav-barcode-issue {', 1)[1].split('}', 1)[0]
        self.assertIn('background: #275844', barcode)
        navrow = css.split('body > aside #desknav .navrow .nav,', 1)[1].split('}', 1)[0]
        self.assertIn('background: #2f6a50', navrow)
        account = css.split('body > aside #accountbar.accountbar-collapsible {', 1)[1].split('}', 1)[0]
        self.assertIn('background: #163828', account)
        collapse = css.split('body > aside #sidebar-collapse,', 1)[1].split('}', 1)[0]
        self.assertIn('color: #f4faf6', collapse)
        self.assertIn('background: transparent', collapse)

    def test_small_text_contrast_on_sidebar_cards(self):
        pairs = (
            ('#cfe6d7', '#1e4a36'),
            ('#cfe6d7', '#163828'),
            ('#f4faf6', '#1e4a36'),
            ('#f4faf6', '#275844'),
            ('#f4faf6', '#2f6a50'),
            ('#f4faf6', '#163828'),
            ('#163828', '#e5f2ea'),
            ('#f4faf6', '#123525'),
            ('#1e3a2c', '#f4faf6'),
            ('#1e3a2c', '#f8fcf9'),
            ('#1e3a2c', '#e3f1e7'),
            ('#456453', '#f4faf6'),
            ('#456453', '#f8fcf9'),
            ('#456453', '#e3f1e7'),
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
