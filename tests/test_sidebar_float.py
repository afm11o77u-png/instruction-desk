"""左メニュー切り離しの jsdom 試験とソース確認。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / 'tests' / 'test_sidebar_float.js'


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
        raise RuntimeError(install.stdout + install.stderr)


class SidebarFloatSourceTest(unittest.TestCase):
    def test_helper_is_served_and_loaded(self):
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        index = (ROOT / 'index.html').read_text(encoding='utf-8')
        helper = (ROOT / 'desk-sidebar-float.js').read_text(encoding='utf-8')
        self.assertIn("'/desk-sidebar-float.js'", server)
        self.assertIn("'/desk-sidebar-float.css'", server)
        self.assertIn('/desk-sidebar-float.js?v=20270101_sidebar_pip3', index)
        self.assertIn('/desk-sidebar-float.css?v=20270101_sidebar_pip1', index)
        self.assertIn('/sidebar-cards.css?v=20270101_sidebar_card_mint', index)
        estimates = (ROOT / 'estimates.html').read_text(encoding='utf-8')
        admin = (ROOT / 'general-admin.html').read_text(encoding='utf-8')
        self.assertIn('/desk-sidebar-float.js?v=20270101_sidebar_pip3', estimates)
        self.assertIn('/desk-sidebar-float.css?v=20270101_sidebar_pip1', estimates)
        self.assertIn('/desk-sidebar-float.js?v=20270101_sidebar_pip3', admin)
        self.assertIn('/desk-sidebar-float.css?v=20270101_sidebar_pip1', admin)
        self.assertNotIn('sidebar-cards.css', estimates)
        self.assertNotIn('sidebar-cards.css', admin)
        self.assertIn('id="sidebar-detach"', index)
        self.assertIn("KEY = 'deskSidebarFloat'", helper)
        self.assertIn("PIP_OPENED_KEY = 'deskSidebarPipOpened'", helper)
        self.assertIn('preferInitialWindowPlacement', helper)
        self.assertIn('documentPictureInPicture', helper)
        cleaning = (ROOT / 'cleaning-sort.html').read_text(encoding='utf-8')
        self.assertNotIn('sidebar-detach', cleaning)
        self.assertNotIn('desk-sidebar-float', cleaning)

    def test_javascript_syntax(self):
        js = subprocess.run(
            ['node', '--check', str(ROOT / 'desk-sidebar-float.js')],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(js.returncode, 0, js.stdout + js.stderr)


class SidebarFloatDomTest(unittest.TestCase):
    def test_detach_move_restore_and_dock(self):
        _ensure_jsdom()
        result = subprocess.run(
            ['node', str(JS)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('ok', result.stdout)


if __name__ == '__main__':
    unittest.main()
