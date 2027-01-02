"""顧客・契約管理の案内ページを外し、作成順がわかるヘッダーにする。"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class CustomerContractsNavTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = (ROOT / 'request-web.js').read_text(encoding='utf-8')
        cls.org = (ROOT / 'request-organizations.js').read_text(encoding='utf-8')
        cls.css = (ROOT / 'request-web.css').read_text(encoding='utf-8')
        cls.html = (ROOT / 'request-web.html').read_text(encoding='utf-8')
        cls.switcher = (ROOT / 'workspace-switcher.js').read_text(encoding='utf-8')
        cls.index = (ROOT / 'index.html').read_text(encoding='utf-8')

    def test_shared_nav_includes_web_settings_as_step_three(self):
        nav_start = self.js.find("$('header nav').innerHTML=")
        self.assertGreater(nav_start, 0)
        nav = self.js[nav_start:nav_start + 1200]
        self.assertIn('data-tab="customers"', nav)
        self.assertIn('顧客一覧', nav)
        self.assertIn('contracts-nav-directory', nav)
        self.assertIn('①', nav)
        self.assertIn('組織構成・担当者', nav)
        self.assertIn('→', nav)
        self.assertIn('②', nav)
        self.assertIn('部署・契約・制服', nav)
        self.assertIn('data-tab="web-settings"', nav)
        self.assertIn('③', nav)
        self.assertIn('WEB依頼', nav)
        self.assertIn('④', nav)
        self.assertIn('拠点の詳細', nav)
        self.assertIn('</span><button type="button" data-tab="fees" class="contracts-nav-fees">料金・CL</button>', nav)
        self.assertNotIn('顧客の設定', nav)
        self.assertNotIn('data-tab="setup"', nav)
        # request-web.html itself is not edited; its WEB依頼用ボタンは残る
        self.assertIn('data-tab="setup"', self.html)
        self.assertIn('顧客・契約管理', self.html)
        self.assertIn('data-tab="web-settings"', self.html)

    def test_setup_page_is_redirected_to_organization(self):
        self.assertIn("const requestedSetup=id==='setup'", self.js)
        self.assertIn("if(requestedSetup)id='organization'", self.js)
        self.assertIn('requestedSetup||!updateHistory?history.replaceState:history.pushState', self.js)
        self.assertIn("$('#setup').hidden=true", self.js)
        self.assertNotIn("$('#setup').hidden=false", self.js)

    def test_web_settings_stays_on_contracts_and_request_web_redirects(self):
        # /request-web から web-settings は顧客・契約管理へ
        self.assertIn(
            "['customer-data','customers','setup','settings','organization','details','web-settings','fees'].includes(id)&&!sharedPage",
            self.js,
        )
        # 顧客・契約管理から order/history だけ /request-web へ（web-settings は残す）
        self.assertIn(
            "sharedPage&&!isCustomerFacingPreview()&&['order','history','rental-status'].includes(id)",
            self.js,
        )
        self.assertNotIn(
            "sharedPage&&!isCustomerFacingPreview()&&['order','history','web-settings'].includes(id)",
            self.js,
        )
        # /request-web では設定タブを隠す
        self.assertIn('header [data-tab="web-settings"]', self.js)
        self.assertIn(
            "(name==='setup'||name==='web-settings')&&location.pathname!=='/customer-contracts'",
            self.org,
        )

    def test_toolbar_opens_customer_preview(self):
        self.assertIn("data-common-destination=\"web-preview\"", self.js)
        self.assertIn('お客さんの画面を見る', self.js)
        self.assertIn("destination==='web-preview'", self.js)
        self.assertIn('preview_customer', self.js)
        self.assertIn("window.open(u.pathname+u.search,'_blank','noopener')", self.js)
        self.assertNotIn("data-common-destination=\"web\"", self.js)
        self.assertNotIn("data-common-destination=\"rental\"", self.js)
        self.assertNotIn('WEB依頼設定', self.js)
        # ヘッダーから外すが、ワークスペース切替の入口は残す
        self.assertIn("['desk','営業デスク'", self.switcher)
        self.assertNotIn("['rental','ユニフォーム管理'", self.switcher)
        self.assertIn("['web','WEB依頼'", self.switcher)

    def test_preview_handoff_and_return(self):
        self.assertIn("preview_account", self.org)
        self.assertIn("return_to", self.org)
        self.assertIn("preview_account", self.js)
        self.assertIn("url.pathname==='/customer-contracts'", self.org)

    def test_workspace_menu_copy(self):
        self.assertIn('WEBからの依頼を確認します。', self.index)
        self.assertNotIn('顧客向けページ・利用者の設定、WEBからの依頼を確認します。', self.index)
        self.assertIn('WEB依頼の表示名・利用者の設定もここ（③）で行います。', self.index)

    def test_css_promotes_directory_and_wraps_flow(self):
        self.assertIn('button[data-tab=customers].contracts-nav-directory', self.css)
        self.assertIn('background:#236644', self.css)
        self.assertIn('.contracts-nav-flow', self.css)
        self.assertIn('flex-wrap:wrap', self.css[self.css.find('.contracts-nav-flow'):])
        self.assertIn('@media(max-width:800px)', self.css[self.css.find('.contracts-nav-flow') - 200:])


if __name__ == '__main__':
    unittest.main()
