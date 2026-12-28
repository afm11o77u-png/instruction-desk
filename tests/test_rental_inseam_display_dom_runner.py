"""個体の股下表示と編集欄の DOM テスト実行。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOM_JS = ROOT / 'tests' / 'test_rental_inseam_display_dom.js'
APP = (ROOT / 'rental_management' / 'app.js').read_text(encoding='utf-8')
HTML = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')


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


class InseamDisplayDomTest(unittest.TestCase):
    def test_inseam_display_helpers_and_cache_version(self):
        self.assertIn('/rental/app.js?v=20261229_roster_dialog_product_name', HTML)
        self.assertIn('/org-diagram-height.js?v=20261212_idcode_pick_target', HTML)
        self.assertIn('function formatInseamCm(value)', APP)
        self.assertIn("['股下', formatInseamCm(r.inseam_cm)]", APP)
        self.assertIn('inseamUnderSizeHtml(l.inseam_cm)', APP)
        self.assertIn('inseamSmallHtml(u.inseam_cm)', APP)
        self.assertNotIn('inseamSmallHtml(l.inseam_cm)', APP)
        self.assertNotIn('inputmode="decimal"', APP)

    def test_inseam_display_dom(self):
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
