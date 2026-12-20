"""識別コード取込プレビューのエラー行操作（jsdom・ダミーデータのみ）。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')
APP = (ROOT / 'rental_management' / 'app.js').read_text(encoding='utf-8')
DOM_JS = ROOT / 'tests' / 'test_rental_idcode_error_actions.js'
APP_VERSION = '20261220_idcode_inseam_text_and_return_flag'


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


class IdcodeErrorActionsTest(unittest.TestCase):
    def test_error_action_markup_and_cache_version(self):
        self.assertIn(f'/rental/app.js?v={APP_VERSION}', HTML)
        self.assertIn('/org-diagram-height.js?v=20261212_idcode_pick_target', HTML)
        self.assertIn('data-idcode-ignore-kid', APP)
        self.assertIn('data-idcode-inseam-apply', APP)
        self.assertIn('data-idcode-ignored-kids', APP)
        self.assertIn('data-idcode-inseam-overrides', APP)
        self.assertIn('data-idcode-inseam-bulk-target', APP)
        self.assertIn('data-idcode-inseam-apply-all', APP)
        self.assertIn('data-idcode-ignore-kid-all', APP)
        self.assertIn("idcodeInseamOverrides", APP)
        self.assertIn('/api/rental/idcode-import/ignored-kids', APP)

    def test_error_actions_jsdom(self):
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
