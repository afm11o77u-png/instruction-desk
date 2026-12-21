"""顧客別共通表示名の画面と指示書組み立て（jsdom）。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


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


class CustomerDisplayDomTest(unittest.TestCase):
    def test_web_request_section_and_instruction_build(self):
        _ensure_jsdom()
        extras = subprocess.run(
            ['node', str(ROOT / 'tests' / 'test_web_request_customer_display_dom.js')],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(extras.returncode, 0, extras.stdout + extras.stderr)
        self.assertIn('ok', extras.stdout)
        built = subprocess.run(
            ['node', str(ROOT / 'tests' / 'test_contract_products_display_dom.js')],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
        self.assertIn('ok', built.stdout)


if __name__ == '__main__':
    unittest.main()
