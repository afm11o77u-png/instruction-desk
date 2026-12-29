"""利用者管理タブと下請け先ログイン画面の jsdom テスト。"""
import py_compile
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / 'tests' / 'test_users_admin_dom.js'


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


class UsersAdminDomTest(unittest.TestCase):
    def test_tabs_and_factory_login_screens(self):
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
        py_compile.compile(str(ROOT / 'subcontractors.py'), doraise=True)
        py_compile.compile(str(ROOT / 'cleaning_sort.py'), doraise=True)
        py_compile.compile(str(ROOT / 'server.py'), doraise=True)
        py_compile.compile(str(ROOT / 'auth.py'), doraise=True)
        for name in ('users-admin.js', 'account.js', 'workspace-switcher.js', 'cleaning-sort-delivery-slips.js'):
            js = subprocess.run(
                ['node', '--check', str(ROOT / name)],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(js.returncode, 0, name + '\n' + js.stdout + js.stderr)


if __name__ == '__main__':
    unittest.main()
