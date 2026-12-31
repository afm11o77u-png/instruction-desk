"""総合管理ページと業務切り替えの「総合管理」。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / 'tests' / 'test_general_admin.js'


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


class GeneralAdminSourceTest(unittest.TestCase):
    def test_page_menu_and_switcher(self):
        html = (ROOT / 'general-admin.html').read_text(encoding='utf-8')
        js = (ROOT / 'general-admin.js').read_text(encoding='utf-8')
        switcher = (ROOT / 'workspace-switcher.js').read_text(encoding='utf-8')
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn('総合管理', html)
        self.assertIn('業務を切り替える', html)
        self.assertIn('class="brandlogo"', html)
        self.assertIn("['users','利用者管理'", js)
        self.assertLess(js.index("['users','利用者管理'"), js.index("['customer-data','顧客・契約のデータ管理'"))
        self.assertLess(js.index("['customer-data','顧客・契約のデータ管理'"), js.index("['repair','管理・修正'"))
        self.assertLess(js.index("['repair','管理・修正'"), js.index("['stockmemo','在庫メモ'"))
        self.assertLess(js.index("['stockmemo','在庫メモ'"), js.index("['memo','構想メモ'"))
        self.assertLess(js.index("['memo','構想メモ'"), js.index("['procedure','手順メモ'"))
        self.assertLess(js.index("['procedure','手順メモ'"), js.index("['olddata','旧データの取り出し方'"))
        self.assertNotIn("['customerids','顧客ID管理'", js)
        self.assertIn("u.role==='owner'||!!u.manage", js)
        self.assertIn("/customer-contracts?page=customer-data&embed=1", js)
        self.assertNotIn("/customer-accounts?embed=1", js)
        self.assertIn('/users-admin.js?v=20261230_ga_accounts_fit', html)
        self.assertIn("['general-admin','総合管理','/general-admin','']", switcher)
        self.assertIn("'general-admin':owner||manage", switcher)
        self.assertIn("location.pathname==='/general-admin'", switcher)
        self.assertNotIn('/?module=desk&open=manageusers', switcher)
        self.assertIn("if path=='/general-admin':", server)
        self.assertIn("'/general-admin.js':'general-admin.js'", server)
        self.assertIn('/general-admin.js?v=20261230_ga_subcontractors', html)
        self.assertIn('/workspace-switcher.js?v=20261231_mark_ops_workspace', html)
        self.assertIn('/general-admin.css?v=20261230_ga_accounts_fit', html)
        self.assertNotIn('/general-admin.css?v=20261230_ga_accounts_scroll', html)
        self.assertNotIn('/general-admin.css?v=20261230_ga_fullwidth', html)
        self.assertNotIn('/general-admin.css?v=20261230_general_admin', html)

    def test_right_pane_css_cancels_desk_main_gap(self):
        css = (ROOT / 'general-admin.css').read_text(encoding='utf-8')
        style = (ROOT / 'style.css').read_text(encoding='utf-8')
        self.assertIn('main{margin-left:248px;padding:20px 28px 32px;max-width:1900px}', style)
        self.assertIn('body.general-admin main.ga-content', css)
        self.assertIn('body.general-admin .ga-content{', css)
        pane = css[css.index('body.general-admin main.ga-content'):css.index('.ga-content iframe')]
        self.assertIn('margin:0', pane)
        self.assertIn('margin-left:0', pane)
        self.assertIn('max-width:none', pane)
        self.assertNotIn('margin-left:248px', pane)
        self.assertNotIn('margin:auto', pane)
        inner = css[css.index('body.general-admin .ga-content > *'):css.index('body.general-admin #accounts .dialoghead')]
        self.assertIn('width:100%', inner)
        self.assertIn('max-width:none', inner)
        self.assertIn('margin:0', inner)
        self.assertIn('margin-left:0', inner)
        self.assertNotIn('margin:auto', inner)
        self.assertIn('@media(max-width:1100px){body.general-admin main.ga-content,body.general-admin .ga-content{margin:0;margin-left:0;max-width:none;width:auto}}', css)
        self.assertIn('@media(max-width:720px){body.general-admin main.ga-content,body.general-admin .ga-content{margin:0;margin-left:0;max-width:none;width:auto;padding:16px 12px 24px}}', css)

    def test_accounts_inner_vertical_scroll_removed_on_general_admin_only(self):
        css = (ROOT / 'general-admin.css').read_text(encoding='utf-8')
        style = (ROOT / 'style.css').read_text(encoding='utf-8')
        self.assertIn('body.general-admin #accounts .tablewrap{max-height:none;height:auto;max-width:100%;overflow:visible}', css)
        self.assertIn('body.general-admin #accounts .accountpad', css)
        self.assertIn('max-height:none;height:auto;overflow:visible', css)
        self.assertIn('.tablewrap{overflow:auto;max-height:min(74vh,920px)}', style)
        self.assertIn('dialog{border:none;padding:0;border-radius:12px;width:min(1120px,94vw);max-height:92vh;', style)
        self.assertIn('.dialogbody{overflow:auto;padding:0 28px 24px}', style)
        self.assertNotIn('body.general-admin #repairdesk .tablewrap', css)
        self.assertNotIn('body.general-admin #memodesk .tablewrap', css)

    def test_accounts_table_fits_general_admin_width_only(self):
        css = (ROOT / 'general-admin.css').read_text(encoding='utf-8')
        account = (ROOT / 'account.css').read_text(encoding='utf-8')
        wrap = css[css.index('body.general-admin #accounts .tablewrap{'):css.index('body.general-admin #memodesk .memo-layout')]
        self.assertIn('table-layout:fixed', wrap)
        self.assertIn('width:100%', wrap)
        self.assertIn('min-width:0', wrap)
        self.assertIn('text-overflow:ellipsis', wrap)
        self.assertIn('body.general-admin #accounts .tablewrap [data-field=name]', wrap)
        self.assertIn('width:100%;min-width:0;max-width:100%;box-sizing:border-box', wrap)
        self.assertNotIn('overflow-x:auto', wrap)
        self.assertNotIn('overflow-x:scroll', wrap)
        self.assertIn('#accounts .tablewrap table{width:100%;min-width:760px;max-width:none;table-layout:fixed;white-space:normal}', account)
        self.assertIn('#accounts [data-field=name],#accounts [data-field=login]{width:100%;min-width:12em}', account)
        self.assertIn('.tablewrap{overflow:auto;max-height:min(74vh,920px)}', (ROOT / 'style.css').read_text(encoding='utf-8'))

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

    def test_existing_pages_still_served(self):
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn("'/customer-contracts':'request-web.html'", server)
        self.assertIn("if path=='/customer-accounts':", server)
        self.assertIn("/general-admin?page=users&tab=customers", server)
        self.assertIn("if path in ('/customer-accounts.js','/customer-accounts.css'):", server)
        request_html = (ROOT / 'request-web.html').read_text(encoding='utf-8')
        self.assertIn('顧客・契約のデータ管理', request_html)
        self.assertIn("embed')==='1'", request_html)


class GeneralAdminDomTest(unittest.TestCase):
    def test_roles_menu_query_and_switcher(self):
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
        for name in ('general-admin.js', 'workspace-switcher.js', 'account.js', 'users-admin.js', 'memos.js', 'repair.js', 'customer-accounts.js'):
            js = subprocess.run(
                ['node', '--check', str(ROOT / name)],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(js.returncode, 0, name + '\n' + js.stdout + js.stderr)


if __name__ == '__main__':
    unittest.main()
