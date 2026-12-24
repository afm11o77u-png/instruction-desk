"""共通商品表示名の画面反映（jsdom）。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')
APP = (ROOT / 'rental_management' / 'app.js').read_text(encoding='utf-8')
DOM_JS = ROOT / 'tests' / 'test_rental_shared_product_display_dom.js'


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


class SharedProductDisplayDomTest(unittest.TestCase):
    def test_markup_and_priority_helpers(self):
        self.assertIn('/rental/app.js?v=20261225_issue_new_contract_products', HTML)
        self.assertIn('/rental/style.css?v=20261225_issue_new_contract_products', HTML)
        self.assertIn('/org-diagram-height.js?v=20261212_idcode_pick_target', HTML)
        self.assertIn('表示名（ユニフォーム管理・WEB依頼共通）', APP)
        self.assertIn('customerProductDisplay', APP)

    def test_idcode_display_name_fields_and_label_priority(self):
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


if __name__ == '__main__':
    unittest.main()
