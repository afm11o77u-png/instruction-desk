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

        self.assertIn('/sidebar-cards.css?v=20270101_sidebar_badge', index)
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
        self.assertIn('#e5f2ea', css)
        self.assertIn('#2f6a50', css)
        self.assertIn('body > aside .exebadge', css)
        self.assertIn('#c62828', css)
        self.assertIn('body > aside .nav-badge', css)
        self.assertIn('#c2410c', css)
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

    def test_small_text_contrast_on_dark_sidebar(self):
        pairs = (
            ('#cfe6d7', '#1e4a36'),
            ('#cfe6d7', '#163828'),
            ('#f4faf6', '#1e4a36'),
            ('#f4faf6', '#275844'),
            ('#f4faf6', '#2f6a50'),
            ('#163828', '#e5f2ea'),
            ('#f4faf6', '#123525'),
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
