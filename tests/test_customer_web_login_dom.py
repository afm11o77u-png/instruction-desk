"""顧客ログイン画面まわりの jsdom / 構文チェック。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / 'tests' / 'test_customer_web_login_dom.js'


def _ensure_jsdom() -> None:
    check = subprocess.run(['node', '-e', "require('jsdom')"], cwd=ROOT, capture_output=True, text=True)
    if check.returncode == 0:
        return
    install = subprocess.run(['npm', 'install', '--no-save', 'jsdom@24'], cwd=ROOT, capture_output=True, text=True)
    if install.returncode != 0:
        raise RuntimeError(install.stdout + install.stderr)


class CustomerWebLoginDomTest(unittest.TestCase):
    def test_javascript_syntax(self):
        for name in (
            'customer-accounts.js', 'users-admin.js', 'request-web.js',
            'request-web-rental-status.js', 'request-web-login.js', 'request-organizations.js',
        ):
            js = subprocess.run(['node', '--check', str(ROOT / name)], cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(js.returncode, 0, name + '\n' + js.stdout + js.stderr)

    def test_dom(self):
        _ensure_jsdom()
        result = subprocess.run(['node', str(JS)], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('ok', result.stdout)


if __name__ == '__main__':
    unittest.main()
