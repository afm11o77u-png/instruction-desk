"""クリーニング仕分け画面の jsdom テスト実行と構文チェック。"""
import py_compile
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / 'tests' / 'test_cleaning_sort_dom.js'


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


class CleaningSortDomTest(unittest.TestCase):
    def test_page_records_history_and_cancel(self):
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
        for name in ('cleaning-sort.js', 'cleaning-sort-delivery-slips.js'):
            js = subprocess.run(
                ['node', '--check', str(ROOT / name)],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(js.returncode, 0, name + '\n' + js.stdout + js.stderr)
        switcher = subprocess.run(
            ['node', '--check', str(ROOT / 'workspace-switcher.js')],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(switcher.returncode, 0, switcher.stdout + switcher.stderr)


if __name__ == '__main__':
    unittest.main()
