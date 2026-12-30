"""返却済にする・バーコード削除画面の jsdom テスト実行と構文チェック。"""
import py_compile
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / 'tests' / 'test_cleaning_sort_return_delete_dom.js'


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


class CleaningSortReturnDeleteDomTest(unittest.TestCase):
    def test_pages_scan_and_menu(self):
        _ensure_jsdom()
        result = subprocess.run(
            ['node', str(JS)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('ok', result.stdout)

    def test_python_and_javascript_syntax(self):
        py_compile.compile(str(ROOT / 'cleaning_sort.py'), doraise=True)
        py_compile.compile(str(ROOT / 'server.py'), doraise=True)
        py_compile.compile(str(ROOT / 'rental_management' / 'service.py'), doraise=True)
        for name in (
            'cleaning-sort-returns.js',
            'cleaning-sort-barcode-delete.js',
            'cleaning-sort-action-history.js',
            'workspace-switcher.js',
            'factory-flags.js',
            'cleaning-sort.js',
        ):
            js = subprocess.run(
                ['node', '--check', str(ROOT / name)],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(js.returncode, 0, name + '\n' + js.stdout + js.stderr)


if __name__ == '__main__':
    unittest.main()
