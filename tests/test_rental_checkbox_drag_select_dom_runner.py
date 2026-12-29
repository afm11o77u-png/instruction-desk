"""着用者一覧・バーコードのチェック欄ドラッグ選択 DOM テスト実行。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOM_JS = ROOT / 'tests' / 'test_rental_checkbox_drag_select_dom.js'
HTML = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')
APP = (ROOT / 'rental_management' / 'app.js').read_text(encoding='utf-8')
CSS = (ROOT / 'rental_management' / 'style.css').read_text(encoding='utf-8')
APP_VERSION = '20261229_roster_dialog_product_name'
STYLE_VERSION = '20261227_qty_site_inseam_merged'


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


class CheckboxDragSelectDomTest(unittest.TestCase):
    def test_cache_version_and_drag_select_markup(self):
        self.assertIn(f'/rental/app.js?v={APP_VERSION}', HTML)
        self.assertIn(f'/rental/style.css?v={STYLE_VERSION}', HTML)
        self.assertIn('/workspace-switcher.css?v=20261228_factory_flags', HTML)
        self.assertIn('/workspace-switcher.js?v=20261230_ga_subcontractors', HTML)
        self.assertIn('check-drag-selecting', APP)
        self.assertIn('data-roster-wearer-check', APP)
        self.assertIn('data-roster-loan-check', APP)
        self.assertIn('data-unit-check', APP)
        self.assertIn('label, td.check-cell', APP)
        self.assertIn('body.check-drag-selecting', CSS)

    def test_checkbox_drag_select_dom_behaviors(self):
        _ensure_jsdom()
        result = subprocess.run(
            ['node', str(DOM_JS)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=90,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('ok', result.stdout)


if __name__ == '__main__':
    unittest.main()
