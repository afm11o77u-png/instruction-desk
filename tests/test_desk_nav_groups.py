"""指示書デスク左側メニューの目的別グループ構成。"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = (ROOT / 'index.html').read_text(encoding='utf-8')
ACCOUNT = (ROOT / 'account.js').read_text(encoding='utf-8')
APP = (ROOT / 'app.js').read_text(encoding='utf-8')
STYLE = (ROOT / 'style.css').read_text(encoding='utf-8')


def _desknav() -> str:
    aside = INDEX[INDEX.index('<aside>'):INDEX.index('</aside>')]
    start = aside.index('id="desknav"')
    end = aside.index('id="markopsnav"')
    return aside[start:end]


def _markopsnav() -> str:
    aside = INDEX[INDEX.index('<aside>'):INDEX.index('</aside>')]
    start = aside.index('id="markopsnav"')
    end = aside.index('id="infonav"')
    return aside[start:end]


class DeskNavGroupsTest(unittest.TestCase):
    def test_group_order_and_labels(self):
        nav = _desknav()
        expected = [
            ('指示書', ['指示書一覧', 'WEB依頼受付', '自分の書式', '管理担当持込（一覧・出庫）']),
            ('ユニフォーム管理', ['概要', '着用者一覧', '異動処理', '料金・請求']),
            ('操作ガイド', ['指南ビデオ']),
        ]
        orders = nav[nav.index('data-subgroup="desk-orders"'):nav.index('data-subgroup="desk-rental"')]
        self.assertIn('管理担当持込（一覧・出庫）', orders)
        self.assertIn('data-view="carry-out"', orders)
        self.assertGreater(orders.index('管理担当持込（一覧・出庫）'), orders.index('自分の書式'))
        self.assertLess(nav.index('管理担当持込（一覧・出庫）'), nav.index('ユニフォーム管理'))
        self.assertLess(nav.index('管理担当持込（一覧・出庫）'), nav.index('指南ビデオ'))
        pos = 0
        for caption, items in expected:
            i = nav.index(caption, pos)
            self.assertGreaterEqual(i, pos)
            pos = i
            for item in items:
                j = nav.index(item, pos)
                self.assertGreater(j, pos)
                pos = j
        mark = _markopsnav()
        mark_expected = ['現場の作業・出荷', '現場の作業一覧', 'ピッキングリスト', '出荷仕分け', '管理担当持込（入力）', '宛名書き・管理票印刷', 'バーコード発行', '顧客・商品情報', 'サイズ表作成', '貼付け位置', '出荷情報一覧', 'ネーム情報', '旧システム']
        pos = 0
        for item in mark_expected:
            j = mark.index(item, pos)
            self.assertGreaterEqual(j, pos)
            pos = j
        self.assertIn('data-view="labels"', mark)
        self.assertIn('>宛名書き・管理票印刷<', mark)
        self.assertNotIn('>宛名書き<', mark)
        self.assertNotIn('マーク業務全般', nav)
        self.assertNotIn('操作ガイド', mark)
        # 利用者管理・管理・修正は業務切り替えの「管理」へ移した
        self.assertNotIn('id="manageusers"', nav)
        self.assertNotIn('id="repair-open"', nav)
        self.assertNotIn('設定・管理', nav)
        self.assertNotIn('管理担当者の処理', nav)
        self.assertIn('管理担当持込（入力）', mark)
        self.assertNotIn('管理担当持込（一覧・出庫）', mark)
        self.assertNotIn('data-view="carry-out"', mark)
        self.assertIn('data-view="carry-out"', nav)
        self.assertNotIn('data-subgroup="carry"', mark)
        self.assertNotIn('data-subgroup="print"', mark)
        self.assertNotIn('>入力<', mark)
        self.assertNotIn('>出力<', mark)
        self.assertNotIn('>印刷<', mark)
        # 指示書一覧は横並び1行。持込は他項目と同じ行スタイル
        self.assertIn('class="navrow"', nav)
        self.assertEqual(nav.count('class="navrow"'), 1)
        self.assertEqual(mark.count('class="navrow"'), 0)

    def test_sizesheet_stays_and_settings_menu_removed(self):
        nav = _desknav()
        mark = _markopsnav()
        self.assertNotIn('id="sizesheet-open"', nav)
        self.assertIn('id="sizesheet-open"', mark)
        self.assertIn('指南ビデオ', nav)
        aside = INDEX[INDEX.index('<aside>'):INDEX.index('</aside>')]
        footer = aside[aside.index('id="sidebarfooter"'):]
        self.assertNotIn('id="desksettings"', INDEX)
        self.assertNotIn('管理メニュー', INDEX)
        self.assertNotIn('id="manageusers"', INDEX)
        self.assertNotIn('id="repair-open"', INDEX)
        self.assertNotIn('id="sizesheet-open"', footer)

    def test_view_targets_unchanged(self):
        nav = _desknav()
        mark = _markopsnav()
        for view in ('all', 'web-requests'):
            self.assertIn(f'data-view="{view}"', nav)
        self.assertIn('data-view="carry-out"', nav)
        for view in ('floor', 'picking', 'ship', 'carry-in', 'labels', 'placement', 'shiplist', 'nameinfo', 'namesource', 'sizesheet', 'barcode-issue'):
            self.assertIn(f'data-view="{view}"', mark)

    def test_info_and_stock_nav_untouched(self):
        aside = INDEX[INDEX.index('<aside>'):INDEX.index('</aside>')]
        info = aside[aside.index('data-subgroup="customer-info"'):aside.index('data-subgroup="legacy"')]
        self.assertIn('data-view="placement"', info)
        self.assertIn('data-view="shiplist"', info)
        self.assertIn('data-view="nameinfo"', info)
        self.assertIn('data-view="sizesheet"', info)
        infonav = aside[aside.index('id="infonav"'):aside.index('id="stocknav"')]
        self.assertNotIn('data-view="placement"', infonav)
        self.assertIn('id="markopsnav"', aside)
        stock = aside[aside.index('id="stocknav"'):aside.index('id="kintainav"')]
        self.assertIn('data-stock-section="list"', stock)
        self.assertNotIn('navgroup', stock)
        kintai = aside[aside.index('id="kintainav"'):]
        self.assertIn('data-kintai-section="attendance"', kintai)
        self.assertIn('data-kintai-section="shift"', kintai)
        self.assertIn('data-kintai-section="bihin"', kintai)
        self.assertIn('>出勤簿・休日数の確認<', kintai)
        self.assertIn('>シフト表・予定CSV<', kintai)
        self.assertIn('>備品棚卸<', kintai)

    def test_settings_stay_permissioned(self):
        switcher = (ROOT / 'workspace-switcher.js').read_text(encoding='utf-8')
        self.assertIn("'general-admin':owner||manage", switcher)
        self.assertIn("['general-admin','総合管理','/general-admin','']", switcher)
        self.assertIn("ssNav.hidden=!['owner','floor2','floor3'].includes(role)", ACCOUNT)
        self.assertNotIn('id="modekintai"', INDEX)
        self.assertNotIn('>勤怠管理<', INDEX)
        self.assertNotIn('data-catalog="kintai"', INDEX)
        self.assertIn('id="kintainav"', INDEX)
        self.assertNotIn('kintai-open', INDEX)
        self.assertIn('mark_kintai', ACCOUNT)
        self.assertIn('id="markmanage"', ACCOUNT)
        self.assertIn("showCatalog('kintai')", ACCOUNT)
        self.assertIn("openAccounts()", ACCOUNT)
        self.assertIn("openRepair()", ACCOUNT)
        # ログイン欄からは業務メニューへ移した（利用者管理・管理・修正は業務切り替えの「管理」）
        self.assertNotIn('利用者管理</button>', ACCOUNT.split('block.innerHTML')[1].split('`;')[0])
        self.assertNotIn('管理・修正</button>', ACCOUNT.split('block.innerHTML')[1].split('`;')[0])
        # マーク管理はログイン者ブロック内（氏名・権限の上、パスワード変更の前）
        bar = ACCOUNT.split('block.innerHTML')[1].split('`;')[0]
        self.assertIn('>マーク管理<', bar)
        self.assertLess(bar.index('markmanage'), bar.index('mypassword'))
        self.assertLess(bar.index('markmanage'), bar.index('currentUser.name'))
        # ボタン風（quiet テキストリンクではなく枠付きコントロール）
        self.assertIn('id="markmanage"', bar)
        self.assertNotIn('id="markmanage" class="quiet"', bar)
        self.assertIn(
            "role==='owner'||!!currentUser.manage||!!currentUser.overview||!!currentUser.mark_kintai",
            ACCOUNT,
        )
        # navrow 内のボタンも空グループ判定に含める
        self.assertIn("g.querySelectorAll('.nav')", ACCOUNT)
        self.assertIn('#markopsnav .navgroup', ACCOUNT)
        self.assertNotIn(":scope > .nav", ACCOUNT)

    def test_labels_title_renamed(self):
        self.assertIn("labels?'宛名書き・管理票印刷':", APP)

    def test_pair_row_styles(self):
        self.assertIn('#desknav .navrow', STYLE)
        self.assertIn('#markopsnav .navrow', STYLE)
        self.assertIn('#desknav .navrow .nav', STYLE)
        self.assertRegex(STYLE, r'#desknav \.navrow,#markopsnav \.navrow\{[^}]*display:flex')
        self.assertRegex(STYLE, r'#desknav \.navrow \.nav,#markopsnav \.navrow \.nav\{[^}]*flex:1 1 0')

    def test_scroll_and_wrap_styles(self):
        self.assertIn('overflow-x:hidden', STYLE)
        self.assertIn('overflow-y:auto', STYLE)
        self.assertIn('overflow-wrap:anywhere', STYLE)
        self.assertIn('#desknav .navgroup', STYLE)
        self.assertRegex(STYLE, r'#desknav,#markopsnav\{[^}]*display:flex')


if __name__ == '__main__':
    unittest.main()
