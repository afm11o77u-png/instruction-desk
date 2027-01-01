"""サイズ表作成の操作整理（ダミーデータのみ）。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _ensure_jsdom() -> None:
    check = subprocess.run(['node', '-e', "require('jsdom')"], cwd=ROOT, capture_output=True, text=True)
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


class SizeSheetUiTest(unittest.TestCase):
    def test_syntax(self):
        r = subprocess.run(['node', '--check', str(ROOT / 'size-sheets.js')], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_ui_jsdom(self):
        _ensure_jsdom()
        r = subprocess.run(
            ['node', str(ROOT / 'tests' / 'test_size_sheet_ui.js')],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('ok', r.stdout)


if __name__ == '__main__':
    unittest.main()
