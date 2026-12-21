"""識別コード取込プレビューの未対応強調と取込不可理由（jsdom・ダミーデータのみ）。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')
APP = (ROOT / 'rental_management' / 'app.js').read_text(encoding='utf-8')
CSS = (ROOT / 'rental_management' / 'style.css').read_text(encoding='utf-8')
DOM_JS = ROOT / 'tests' / 'test_rental_idcode_unresolved_mark.js'
APP_VERSION = '20261222_dept_default_sticky_actions'
STYLE_VERSION = '20261222_dept_default_sticky_actions'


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


class IdcodeUnresolvedMarkTest(unittest.TestCase):
    def test_markup_cache_version_and_unresolved_styles(self):
        self.assertIn(f'/rental/app.js?v={APP_VERSION}', HTML)
        self.assertIn(f'/rental/style.css?v={STYLE_VERSION}', HTML)
        self.assertIn('/org-diagram-height.js?v=20261212_idcode_pick_target', HTML)
        self.assertIn('idcode-map-row-unresolved', APP)
        self.assertIn('idcode-size-pick-unresolved', APP)
        self.assertIn('idcode-map-label-unresolved', APP)
        self.assertIn('idcode-apply-block-reason', APP)
        self.assertIn('未反映の変更があるため、先に「プレビューを更新」を押してください。', APP)
        self.assertIn('取り込み対象が0件のため取り込めません。', APP)
        self.assertIn('.legacy-import-map-row.idcode-map-row-unresolved', CSS)
        self.assertIn('.idcode-apply-block-reason', CSS)
        self.assertIn('padding:12px 14px;border:1px solid #c9dad0;border-radius:10px;background:#fbfdfb', CSS)

    def test_unresolved_marks_and_apply_reasons_jsdom(self):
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
