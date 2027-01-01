"""現場一覧の複製非表示と遅延登録ポップアップ。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOM_JS = ROOT / 'tests' / 'test_floor_dup_delay_popup_dom.js'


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


class FloorDupDelayPopupDomTest(unittest.TestCase):
    def test_floor_hides_duplicate_and_delay_save_still_works(self):
        _ensure_jsdom()
        r = subprocess.run(
            ['node', str(DOM_JS)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('ok', r.stdout)

    def test_asset_versions_bumped(self):
        index = (ROOT / 'index.html').read_text(encoding='utf-8')
        self.assertIn('/app.js?v=20270101_delay_shortage_rows', index)
        self.assertIn('/style.css?v=20270101_delay_shortage_rows', index)
        ga = (ROOT / 'general-admin.html').read_text(encoding='utf-8')
        self.assertIn('/style.css?v=20270101_delay_shortage_rows', ga)


if __name__ == '__main__':
    unittest.main()
