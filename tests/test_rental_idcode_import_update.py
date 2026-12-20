"""識別コード取込の更新件数表示と expected.import_update 送信。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')
APP = (ROOT / 'rental_management' / 'app.js').read_text(encoding='utf-8')
DOM_JS = ROOT / 'tests' / 'test_rental_idcode_import_update.js'
APP_VERSION = '20261221_wearer_department_product_name'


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


class IdcodeImportUpdateTest(unittest.TestCase):
    def test_markup_summary_and_expected_update(self):
        self.assertIn(f'/rental/app.js?v={APP_VERSION}', HTML)
        self.assertIn('/org-diagram-height.js?v=20261212_idcode_pick_target', HTML)
        self.assertIn('取込 ${n.import_new || 0} ／ 更新 ${n.import_update || 0}', APP)
        self.assertIn(
            'expected: { import_new: n.import_new || 0, import_update: n.import_update || 0, errors: n.errors || 0 }',
            APP,
        )
        self.assertNotIn('import_update: 0, errors: n.errors || 0', APP)
        check = subprocess.run(
            ['node', '--check', str(ROOT / 'rental_management' / 'app.js')],
            capture_output=True,
            text=True,
        )
        self.assertEqual(check.returncode, 0, check.stderr)

    def test_preview_shows_update_count_and_apply_sends_import_update(self):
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
