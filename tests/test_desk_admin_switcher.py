"""業務切り替えの「管理」分類と、指示書デスクのサイズ表作成。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / 'tests' / 'test_desk_admin_switcher.js'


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


class DeskAdminSwitcherSourceTest(unittest.TestCase):
    def test_menu_moved_and_permissions_kept(self):
        index = (ROOT / 'index.html').read_text(encoding='utf-8')
        switcher = (ROOT / 'workspace-switcher.js').read_text(encoding='utf-8')
        account = (ROOT / 'account.js').read_text(encoding='utf-8')
        self.assertNotIn('id="desksettings"', index)
        self.assertNotIn('管理メニュー', index)
        nav = index[index.index('id="desknav"'):index.index('id="infonav"')]
        self.assertIn('id="sizesheet-open"', nav)
        self.assertGreater(nav.rindex('id="sizesheet-open"'), nav.rindex('指南ビデオ'))
        self.assertIn("manageusers:owner||manage", switcher)
        self.assertIn("'customer-data':owner", switcher)
        self.assertNotIn("customerids:owner||manage", switcher)
        self.assertIn("repair:owner", switcher)
        self.assertIn('/customer-contracts?page=customer-data', switcher)
        self.assertNotIn("['customerids','顧客ID管理'", switcher)
        self.assertIn('/?module=desk&open=manageusers', switcher)
        self.assertIn("if(!(currentUser?.manage||currentUser?.role==='owner'))return;", account)
        self.assertIn("ssNav.hidden=!['owner','floor2','floor3'].includes(role)", account)
        self.assertNotIn('syncDeskSettings', account)
        self.assertIn('/account.js?v=20261230_subcontractors', index)
        self.assertIn('/account.css?v=20261230_subcontractors', index)
        self.assertIn('/users-admin.js?v=20261230_subcontractors', index)
        self.assertIn('/workspace-switcher.js?v=20261230_subcontractors', index)

    def test_server_permissions_unchanged(self):
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        auth = (ROOT / 'auth.py').read_text(encoding='utf-8')
        repair = (ROOT / 'repair.py').read_text(encoding='utf-8')
        customer_data = (ROOT / 'customer_data.py').read_text(encoding='utf-8')
        self.assertIn("if not (u['role']=='owner' or u['manage']): return 403,{'error':'利用者管理の権限が必要です。'}", auth)
        self.assertIn("if u['role']!='owner': return 403,{'error':'構想メモは主管理者だけが見られます。'}", auth)
        self.assertIn("if u['role']!='owner': return 403,{'error':'管理・修正は主管理者だけが使用できます。'}", repair)
        self.assertIn("if not u or u['must_change'] or not (u['role']=='owner' or u['manage']):", server)
        self.assertIn("if not web_requests.can_open(user) or user['role']!='owner':raise PermissionError('データ管理は主管理者だけが利用できます。')", customer_data)


class DeskAdminSwitcherDomTest(unittest.TestCase):
    def test_roles_open_and_menu(self):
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

    def test_javascript_syntax(self):
        for name in ('workspace-switcher.js', 'account.js', 'users-admin.js'):
            js = subprocess.run(
                ['node', '--check', str(ROOT / name)],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(js.returncode, 0, name + '\n' + js.stdout + js.stderr)


if __name__ == '__main__':
    unittest.main()
