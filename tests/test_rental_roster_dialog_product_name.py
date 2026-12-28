"""着用者一覧のバーコード一覧で、商品欄を会社専用の表示名だけにする（ダミーデータのみ）。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')
APP = (ROOT / 'rental_management' / 'app.js').read_text(encoding='utf-8')
DOM_JS = ROOT / 'tests' / 'test_rental_roster_dialog_product_name_dom.js'
APP_VERSION = '20261229_roster_dialog_product_name'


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


class RosterDialogProductNameTest(unittest.TestCase):
    def test_source_uses_uniform_list_product_name(self):
        self.assertIn(f'/rental/app.js?v={APP_VERSION}', HTML)
        self.assertIn('function uniformListProductName', APP)
        self.assertIn('function loanProductSortName', APP)
        dialog = APP.split('function renderWearerRosterDialog()', 1)[1].split('function showWearerRosterDialogLoading()', 1)[0]
        self.assertIn('loanProductSortName', dialog)
        self.assertIn('uniformListProductName(l.customer_product_id, l.product_id, l.contract_display_name, l.custom_item_name)', dialog)
        self.assertNotIn('productLabel(l.customer_product_id, l.product_id, l.contract_display_name, l.custom_item_name)', dialog)
        uniforms = APP.split('function renderUniformsPanel(', 1)[1].split('function rosterContractLines(', 1)[0]
        self.assertIn('uniformListProductName(l.customer_product_id, l.product_id, l.contract_display_name, l.custom_item_name)', uniforms)
        self.assertIn('loanProductSortName', uniforms)

    def test_roster_dialog_product_name_dom(self):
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
