"""識別コード取込で在庫にない旧サイズの確認欄を割り当て後も残す（jsdom・ダミーデータのみ）。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')
APP = (ROOT / 'rental_management' / 'app.js').read_text(encoding='utf-8')
CSS = (ROOT / 'rental_management' / 'style.css').read_text(encoding='utf-8')
DOM_JS = ROOT / 'tests' / 'test_rental_idcode_size_keep_picker.js'
APP_VERSION = '20261220_idcode_size_keep_picker_card'
STYLE_VERSION = '20261220_idcode_size_keep_picker_card'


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


class IdcodeSizeKeepPickerTest(unittest.TestCase):
    def test_markup_cache_version_and_card_styles(self):
        self.assertIn(f'/rental/app.js?v={APP_VERSION}', HTML)
        self.assertIn(f'/rental/style.css?v={STYLE_VERSION}', HTML)
        self.assertIn('/org-diagram-height.js?v=20261212_idcode_pick_target', HTML)
        self.assertIn('legacy-import-size-pick', APP)
        self.assertIn('if (!s.needs_pick)', APP)
        self.assertIn('.legacy-import-map{display:grid;gap:12px;margin:12px 0}', CSS)
        self.assertIn('padding:12px 14px;border:1px solid #c9dad0;border-radius:10px;background:#fbfdfb', CSS)
        self.assertIn('.legacy-import-map-row .wide{padding-top:8px;border-top:1px solid #e3ebe5;display:grid;gap:6px}', CSS)

    def test_assigned_off_master_size_keeps_picker_selected(self):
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
