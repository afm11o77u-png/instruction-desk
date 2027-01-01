"""宛名編集画面で枠を追加・削除し、保存と再表示ができること。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = (ROOT / 'index.html').read_text(encoding='utf-8')
SHEET = (ROOT / 'sheet.js').read_text(encoding='utf-8')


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


class AddressPreviewAddRowTest(unittest.TestCase):
    def test_markup_and_cache(self):
        self.assertIn('id="addresspreviewaddrow"', INDEX)
        self.assertIn('>枠を追加</button>', INDEX)
        self.assertIn('src="/sheet.js?v=20270101_labeldesk_ui"', INDEX)
        self.assertIn('空の宛名枠があります。入力するかチェックを外してください。', SHEET)
        self.assertIn('addresspreviewdelete', SHEET)

    def test_syntax(self):
        result = subprocess.run(['node', '--check', str(ROOT / 'sheet.js')], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_dom(self):
        _ensure_jsdom()
        result = subprocess.run(
            ['node', str(ROOT / 'tests' / 'test_address_preview_add_row.js')],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('ok', result.stdout)


if __name__ == '__main__':
    unittest.main()
