"""交換画面の jsdom テスト実行と構文チェック。"""
import py_compile
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / 'tests' / 'test_cleaning_sort_exchange_dom.js'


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


class CleaningSortExchangeDomTest(unittest.TestCase):
    def test_exchange_button_and_list(self):
        _ensure_jsdom()
        result = subprocess.run(
            ['node', str(JS)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=90,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('ok', result.stdout)

    def test_syntax(self):
        py_compile.compile(str(ROOT / 'cleaning_sort.py'), doraise=True)
        py_compile.compile(str(ROOT / 'server.py'), doraise=True)
        py_compile.compile(str(ROOT / 'rental_management' / 'service.py'), doraise=True)
        for name in ('cleaning-sort.js', 'rental_management/app.js'):
            js = subprocess.run(
                ['node', '--check', str(ROOT / name)],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(js.returncode, 0, js.stdout + js.stderr)
