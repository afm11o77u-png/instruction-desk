"""概要カード内訳ポップアップの DOM テスト実行。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOM_JS = ROOT / 'tests' / 'test_rental_summary_alert_units_dom.js'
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


class RentalSummaryAlertUnitsDomTest(unittest.TestCase):
    def test_cache_bust_versions(self):
        self.assertIn('/rental/app.js?v=20270101_exchange_pending_btn', HTML)
        self.assertIn('/rental/style.css?v=20270101_exchange_pending_btn', HTML)

    def test_summary_alert_cards_popup_and_wearer(self):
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
