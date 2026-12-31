"""マーク業務全般メニューの項目保持・小見出し開閉・module=info。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / 'tests' / 'test_desk_mark_ops_nav.js'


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


class DeskMarkOpsNavSourceTest(unittest.TestCase):
    def test_info_route_opens_desk_customer_screens(self):
        placement = (ROOT / 'placement.js').read_text(encoding='utf-8')
        account = (ROOT / 'account.js').read_text(encoding='utf-8')
        self.assertIn("requested==='info'", account)
        self.assertIn("showCatalog('info')", account)
        self.assertIn("const openInfo=which==='info'", placement)
        self.assertIn("if(which==='info')which='desk'", placement)
        self.assertIn("data-view=\"placement\"", (ROOT / 'index.html').read_text(encoding='utf-8'))
        self.assertNotIn('data-workspace="info"', (ROOT / 'index.html').read_text(encoding='utf-8'))

    def test_server_serves_desk_nav(self):
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn("'/desk-nav.js'", server)

    def test_javascript_syntax(self):
        for name in ('desk-nav.js', 'app.js', 'account.js', 'placement.js'):
            js = subprocess.run(
                ['node', '--check', str(ROOT / name)],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(js.returncode, 0, name + '\n' + js.stdout + js.stderr)


class DeskMarkOpsNavDomTest(unittest.TestCase):
    def test_subgroup_collapse_and_info_route(self):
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
