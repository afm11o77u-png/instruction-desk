"""左メニュー開閉、戻りリンク削除、マーク業務メニュー移動、データ管理のページスクロール。"""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = (ROOT / 'index.html').read_text(encoding='utf-8')
STYLE = (ROOT / 'style.css').read_text(encoding='utf-8')
NAV = (ROOT / 'desk-nav.js').read_text(encoding='utf-8')
WEB_HTML = (ROOT / 'request-web.html').read_text(encoding='utf-8')
WEB_CSS = (ROOT / 'request-web.css').read_text(encoding='utf-8')
GA_CSS = (ROOT / 'general-admin.css').read_text(encoding='utf-8')
GA_JS = (ROOT / 'general-admin.js').read_text(encoding='utf-8')


class SidebarUiTweaksTest(unittest.TestCase):
    def test_sidebar_toggle_replaces_heading_and_close_label(self):
        aside = INDEX[INDEX.index('<aside>'):INDEX.index('</aside>')]
        self.assertNotIn('id="brandtitle"', aside)
        self.assertNotIn('メニューを閉じる</button>', aside)
        self.assertIn('id="sidebar-collapse"', aside)
        self.assertIn('sidebar-collapse-icon', aside)
        self.assertLess(aside.index('id="sidebar-collapse"'), aside.index('src="/logo.jpg"'))
        self.assertIn("SIDEBAR_KEY = 'deskSidebarCollapsed'", NAV)
        self.assertIn("aria-label", NAV)
        self.assertIn('body.sidebar-collapsed>aside>:not(.brand)', STYLE)
        self.assertIn('body.sidebar-collapsed .brandrow', STYLE)
        self.assertIn('display:none!important', STYLE)

    def test_internal_return_link_removed(self):
        self.assertNotIn('社内画面に戻る', WEB_HTML)
        self.assertNotIn('.preview a{float:right}', WEB_CSS)

    def test_mark_ops_items_moved_into_floor_work(self):
        mark = INDEX[INDEX.index('id="markopsnav"'):INDEX.index('id="infonav"')]
        floor = mark[mark.index('data-subgroup="floor-work"'):mark.index('id="nav-barcode-issue"')]
        self.assertIn('data-view="carry-in"', floor)
        self.assertNotIn('data-view="carry-out"', floor)
        self.assertIn('管理担当持込（入力）', floor)
        self.assertIn('data-view="labels"', floor)
        self.assertNotIn('data-subgroup="carry"', mark)
        self.assertNotIn('data-subgroup="print"', mark)
        self.assertNotIn('<summary>管理担当持込</summary>', mark)
        self.assertNotIn('<summary>印刷</summary>', mark)

    def test_first_heading_sits_under_workspace_switch(self):
        aside = INDEX[INDEX.index('<aside>'):INDEX.index('</aside>')]
        self.assertNotIn('id="brandtitle"', aside)
        self.assertLess(aside.index('業務を切り替える'), aside.index('>指示書<'))
        self.assertIn('現場の作業・出荷', aside)
        self.assertIn('日常業務', aside)
        self.assertIn('シフト準備', aside)
        self.assertIn('body>aside .workspace-back{margin-bottom:0}', STYLE)
        self.assertIn('style.css?v=20270101_delay_shortage_rows', INDEX)

    def test_customer_data_uses_page_scroll(self):
        self.assertIn('.data-admin-scroll{max-height:none;overflow:visible;', WEB_CSS)
        self.assertNotIn('.data-admin-scroll{max-height:65vh;overflow:auto;', WEB_CSS)
        self.assertIn('body.general-admin #accounts .tablewrap{max-height:none;height:auto;max-width:100%;overflow:visible}', GA_CSS)
        self.assertIn('frame.style.height=h+\'px\'', GA_JS)


if __name__ == '__main__':
    unittest.main()
