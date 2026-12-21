"""識別コード取込プレビューの連続選択とハッシュ再計算。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')
APP = (ROOT / 'rental_management' / 'app.js').read_text(encoding='utf-8')
CSS = (ROOT / 'rental_management' / 'style.css').read_text(encoding='utf-8')
DOM_JS = ROOT / 'tests' / 'test_rental_idcode_batch_preview.js'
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


class IdcodeBatchPreviewTest(unittest.TestCase):
    def test_markup_cache_version_and_dirty_flag(self):
        self.assertIn(f'/rental/app.js?v={APP_VERSION}', HTML)
        self.assertIn(f'/rental/style.css?v={STYLE_VERSION}', HTML)
        self.assertIn('/org-diagram-height.js?v=20261212_idcode_pick_target', HTML)
        self.assertIn('let idcodePreviewDirty = false', APP)
        self.assertIn('未反映の変更があります。プレビューを更新してから取り込んでください。', APP)
        self.assertIn('idcode-import-refresh-top', APP)
        self.assertIn('cache_miss', APP)
        self.assertIn('.idcode-preview-dirty{', CSS)

    def test_local_selection_and_hash_preview(self):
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
