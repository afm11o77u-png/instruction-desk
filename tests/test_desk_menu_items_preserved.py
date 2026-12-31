"""変更前のメニュー項目・data-view・画面リンクが、変更後も残っていること。"""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = (ROOT / 'index.html').read_text(encoding='utf-8')
RENTAL = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')
ACCOUNT = (ROOT / 'account.js').read_text(encoding='utf-8')
APP = (ROOT / 'app.js').read_text(encoding='utf-8')
WORK = (ROOT / 'work-batches.js').read_text(encoding='utf-8')


def _aside() -> str:
    return INDEX[INDEX.index('<aside>'):INDEX.index('</aside>')]


# 変更前 main の指示書デスク左メニュー（表示名・識別子）
DESK_ITEMS = [
    ('業務を切り替える', 'data-workspace-switch'),
    ('指示書一覧', 'data-view="all"'),
    ('WEB依頼受付', 'id="nav-web-requests"'),
    ('自分の書式', 'id="personalformatsopen"'),
    ('現場の作業一覧', 'data-view="floor"'),
    ('作業のまとめ', 'data-view="work-batches"'),
    ('ピッキングリスト', 'data-view="picking"'),
    ('出荷仕分け', 'data-view="ship"'),
    ('バーコード集配確認', 'data-view="barcode-delivery"'),
    ('バーコードでピッキングリスト作成', 'data-view="legacy-picking"'),
    ('指示書仕分け取込', 'id="nav-picking-sort"'),
    ('入力', 'data-view="carry-in"'),
    ('出力', 'data-view="carry-out"'),
    ('宛名書き・管理票印刷', 'data-view="labels"'),
    ('指南ビデオ', 'href="/desk-guide"'),
    ('サイズ表作成', 'data-view="sizesheet"'),
    ('貼付け位置', 'data-view="placement"'),
    ('出荷情報一覧', 'data-view="shiplist"'),
    ('ネーム情報', 'data-view="nameinfo"'),
    ('ネーム情報（ソース）', 'data-view="namesource"'),
]

STOCK_ITEMS = [
    ('在庫一覧', 'data-stock-section="list"'),
    ('登録・設定', 'data-stock-section="setup"'),
    ('在庫場所', 'data-stock-section="ishikari-shelves"'),
    ('QR読み取り', 'data-stock-section="qrread"'),
    ('発注', 'data-stock-section="orders"'),
    ('在庫履歴', 'data-stock-section="history"'),
    ('期間入出荷集計', 'data-stock-section="period"'),
    ('棚卸', 'data-stock-section="stocktake"'),
    ('月末締め', 'data-stock-section="close"'),
]

KINTAI_ITEMS = [
    ('マーク管理の説明動画', 'id="markguide-open"'),
    ('シフト表・予定CSV', 'data-kintai-section="shift"'),
    ('圧着カウンター', 'data-kintai-section="crimp"'),
    ('Touch On Time実績・コピー', 'data-kintai-section="tot"'),
    ('共有出勤簿の取込', 'data-kintai-section="register"'),
    ('日別・出勤日数', 'data-kintai-section="daily"'),
    ('有休残数の取込', 'data-kintai-section="leave"'),
    ('出勤簿・休日数の確認', 'data-kintai-section="attendance"'),
    ('備品棚卸', 'data-kintai-section="bihin"'),
    ('各支店ラベル集計', 'data-kintai-section="label-billing"'),
    ('幹部会議報告・PDF', 'data-kintai-section="report"'),
    ('月別集計', 'data-kintai-section="summary"'),
    ('指示書処理枚数', 'data-kintai-section="processed-stats"'),
]

TOP_CARDS = [
    ('指示書デスク', 'data-workspace="desk"', '/?module=desk'),
    ('在庫管理', 'data-workspace="stock"', '/?module=stock'),
    ('顧客・契約管理', 'data-workspace="contracts"', '/customer-contracts'),
    ('ユニフォーム管理', 'data-workspace="rental"', '/rental'),
    ('WEB依頼', 'data-workspace="web"', '/request-web'),
    ('見積管理', 'data-workspace="estimates"', '/estimates'),
    ('マーク管理', 'data-workspace="mark"', '/?module=mark'),
    ('クリーニング仕分け', 'data-workspace="cleaning"', '/cleaning-sort'),
]

RENTAL_ITEMS = [
    ('データ取込', 'id="menu-legacy-import"'),
    ('概要', 'data-tab="home"'),
    ('着用者一覧', 'data-tab="wearers_roster"'),
    ('バーコード発行', 'data-tab="uniforms"'),
    ('異動一覧', 'data-tab="transfers"'),
    ('料金', 'data-tab="rental_fees"'),
    ('データ閲覧', 'data-tab="delivery_view"'),
]

PREVIOUS_DATA_VIEWS = [
    'all', 'web-requests', 'floor', 'work-batches', 'picking', 'ship',
    'barcode-delivery', 'legacy-picking', 'carry-in', 'carry-out', 'labels',
    'sizesheet', 'placement', 'shiplist', 'nameinfo', 'namesource',
]


class DeskMenuItemsPreservedTest(unittest.TestCase):
    def test_previous_desk_items_remain_in_sidebar(self):
        aside = _aside()
        for label, marker in DESK_ITEMS:
            self.assertIn(marker, aside, marker)
            self.assertIn(label, aside, label)

    def test_previous_data_views_remain(self):
        aside = _aside()
        for view in PREVIOUS_DATA_VIEWS:
            self.assertIn(f'data-view="{view}"', aside, view)
        self.assertIn('data-view="barcode-issue"', aside)

    def test_stock_and_kintai_menus_untouched(self):
        aside = _aside()
        stock = aside[aside.index('id="stocknav"'):aside.index('id="kintainav"')]
        kintai = aside[aside.index('id="kintainav"'):]
        for label, marker in STOCK_ITEMS:
            self.assertIn(marker, stock, marker)
            self.assertIn(label, stock, label)
        for label, marker in KINTAI_ITEMS:
            self.assertIn(marker, kintai, marker)
            self.assertIn(label, kintai, label)
        self.assertNotIn('navsubgroup', stock)
        self.assertNotIn('マーク業務全般', stock)
        self.assertNotIn('マーク業務全般', kintai)

    def test_top_cards_except_removed_info_card(self):
        home = INDEX[INDEX.index('workspace-home-grid'):INDEX.index('workspace-home-note')]
        self.assertNotIn('data-workspace="info"', home)
        self.assertNotIn('>?module=info<', home)
        for label, marker, href in TOP_CARDS:
            self.assertIn(marker, home, marker)
            self.assertIn(f'href="{href}"', home, href)
            self.assertIn(label, home, label)
        # 古いブックマーク用に module=info 自体は残す
        self.assertIn("requested==='info'", ACCOUNT)

    def test_rental_menu_keeps_barcode_issue(self):
        for label, marker in RENTAL_ITEMS:
            self.assertIn(marker, RENTAL, marker)
            self.assertIn(label, RENTAL, label)
        self.assertIn('href="/rental/uniforms"', RENTAL)

    def test_permission_conditions_unchanged(self):
        self.assertIn('webReqNav.hidden=!(role===\'owner\'||role===\'sales\'||!!currentUser.manage)', ACCOUNT)
        self.assertIn('document.querySelector(\'[data-view="all"]\').hidden=(role===\'floor\'||[\'floor2\',\'floor3\',\'warehouse\'].includes(role))&&!currentUser.manage', ACCOUNT)
        self.assertIn('document.querySelector(\'[data-view="floor"]\').hidden=(role===\'sales\'||[\'floor2\',\'floor3\',\'warehouse\'].includes(role))&&!currentUser.manage', ACCOUNT)
        self.assertIn('document.querySelector(\'[data-view="ship"]\').hidden=!warehouse', ACCOUNT)
        self.assertIn('document.querySelector(\'[data-view="picking"]\').hidden=!warehouse', ACCOUNT)
        self.assertIn('document.querySelector(\'[data-view="legacy-picking"]\').hidden=!warehouse&&role!==\'floor3\'', ACCOUNT)
        self.assertIn('document.querySelector(\'[data-view="carry-in"]\').hidden=role!==\'floor\'&&role!==\'owner\'&&!currentUser.manage', ACCOUNT)
        self.assertIn('document.querySelector(\'[data-view="carry-out"]\').hidden=role!==\'sales\'&&role!==\'owner\'&&!currentUser.manage', ACCOUNT)
        self.assertIn('ssNav.hidden=![\'owner\',\'floor2\',\'floor3\'].includes(role)', ACCOUNT)
        self.assertIn('nsNav.hidden=!hasOwnerPower(currentUser)', ACCOUNT)
        self.assertIn('pickingSortNav.hidden=!(role===\'owner\'||role===\'floor3\'||!!currentUser.manage||!!currentUser.overview)', ACCOUNT)
        self.assertIn("$('#workbatches-open').hidden = !allowed", WORK)
        self.assertIn("formats.hidden=!canManagePosting()", APP)
        self.assertIn("barcodeIssueNav.hidden=!(role==='owner'||role==='sales'||role==='warehouse'||!!currentUser.manage)", ACCOUNT)

    def test_mark_ops_group_order(self):
        nav = _aside()
        expected = [
            '指示書の作成・確認',
            '指示書一覧',
            'WEB依頼受付',
            '自分の書式',
            'マーク業務全般',
            '現場の作業・出荷',
            '現場の作業一覧',
            '作業のまとめ',
            'ピッキングリスト',
            '出荷仕分け',
            'バーコード発行',
            '顧客・商品情報',
            'サイズ表作成',
            '貼付け位置',
            '出荷情報一覧',
            'ネーム情報',
            'ネーム情報（ソース）',
            '管理担当持込',
            '入力',
            '出力',
            '印刷',
            '宛名書き・管理票印刷',
            '旧システム',
            'バーコード集配確認',
            'バーコードでピッキングリスト作成',
            '指示書仕分け取込',
            '操作ガイド',
            '指南ビデオ',
        ]
        pos = 0
        for label in expected:
            i = nav.index(label, pos)
            self.assertGreaterEqual(i, pos, label)
            pos = i
        self.assertIn('id="sidebar-collapse"', nav)
        self.assertIn('data-subgroup="floor-work"', nav)
        self.assertIn('data-subgroup="legacy"', nav)


if __name__ == '__main__':
    unittest.main()
