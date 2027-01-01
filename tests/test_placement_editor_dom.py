"""貼付け位置の編集道具と点線切替（jsdom）と JS 構文チェック。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _ensure_jsdom() -> None:
    try:
        subprocess.run(
            ['node', '-e', "require('jsdom')"],
            cwd=ROOT,
            check=True,
            capture_output=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        subprocess.run(
            ['npm', 'install', '--no-save', 'jsdom@24'],
            cwd=ROOT,
            check=True,
        )


class PlacementEditorDomTest(unittest.TestCase):
    def test_js_syntax(self):
        subprocess.run(['node', '--check', str(ROOT / 'placement.js')], check=True, cwd=ROOT)

    def test_tools_and_dash_toggle(self):
        _ensure_jsdom()
        subprocess.run(['node', str(ROOT / 'tests' / 'test_placement_editor_dom.js')], check=True, cwd=ROOT)


if __name__ == '__main__':
    unittest.main()
