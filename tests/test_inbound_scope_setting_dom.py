"""④の入荷の仕分けと入荷画面の範囲固定（jsdom・ダミーデータのみ）。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOM_JS = ROOT / 'tests' / 'test_inbound_scope_setting_dom.js'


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


class InboundScopeSettingDomTest(unittest.TestCase):
    def test_details_and_inbound_lock(self):
        _ensure_jsdom()
        result = subprocess.run(
            ['node', str(DOM_JS)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('ok', result.stdout)

    def test_syntax(self):
        for name in ('request-web.js', 'cleaning-sort.js'):
            checked = subprocess.run(
                ['node', '--check', str(ROOT / name)],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(checked.returncode, 0, name + '\n' + checked.stdout + checked.stderr)


if __name__ == '__main__':
    unittest.main()
