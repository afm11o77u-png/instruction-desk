"""変更前のメニュー項目・data-view・画面リンクが、変更後もどれかの業務から開けること。"""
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


def _desknav() -> str:
    aside = _aside()
    return aside[aside.index('id="desknav"'):aside.index('id="markopsnav"')]


def _markopsnav() -> str:
    aside = _aside()
    return aside[aside.index('id="markopsnav"'):aside.index('id="infonav"')]


# 変更前 main の指示書デスク左メニュー（表示名・識別子）
DESK_SALES_ITEMS = [
    ('業務を切り替える', 'data-workspace-switch'),
    ('指示書一覧', 'data-view="all"'),
    ('WEB依頼受付', 'id="nav-web-requests"'),
    ('自分の書式', 'id="personalformatsopen"'),
    ('管理担当持込（一覧・出庫）', 'data-view="carry-out"'),
    ('指南ビデオ', 'href="/desk-guide"'),
]

MARK_OPS_ITEMS = [
    ('現場の作業一覧', 'data-view="floor"'),
    ('作業のまとめ', 'data-view="work-batches"'),
    ('ピッキングリスト', 'data-view="picking"'),
    ('出荷仕分け', 'data-view="ship"'),
    ('バーコード発行', 'data-view="barcode-issue"'),
    ('サイズ表作成', 'data-view="sizesheet"'),
    ('貼付け位置', 'data-view="placement"'),
    ('出荷情報一覧', 'data-view="shiplist"'),
    ('ネーム情報', 'data-view="nameinfo"'),
    ('ネーム情報（ソース）', 'data-view="namesource"'),
    ('管理担当持込（入力）', 'data-view="carry-in"'),
    ('宛名書き・管理票印刷', 'data-view="labels"'),
    ('バーコード集配確認', 'data-view="barcode-delivery"'),
    ('バーコードでピッキングリスト作成', 'data-view="legacy-picking"'),
    ('指示書仕分け取込', 'id="nav-picking-sort"'),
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
    ('営業デスク', 'data-workspace="desk"', '/?module=desk'),
    ('マーク業務全般', 'data-workspace="info"', '/?module=info'),
    ('在庫管理', 'data-workspace="stock"', '/?module=stock'),
    ('顧客・契約管理', 'data-workspace="contracts"', '/customer-contracts'),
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
    ('異動処理', 'data-tab="transfers"'),
    ('料金・請求', 'data-tab="rental_fees"'),
]

PREVIOUS_DATA_VIEWS = [
    'all', 'web-requests', 'floor', 'work-batches', 'picking', 'ship',
    'barcode-delivery', 'legacy-picking', 'carry-in', 'carry-out', 'labels',
    'sizesheet', 'placement', 'shiplist', 'nameinfo', 'namesource',
]


class DeskMenuItemsPreservedTest(unittest.TestCase):
    def test_previous_items_remain_in_some_workspace(self):
        aside = _aside()
        desk = _desknav()
        mark = _markopsnav()
        for label, marker in DESK_SALES_ITEMS:
            self.assertIn(marker, aside, marker)
            self.assertIn(label, aside, label)
        for label, marker in MARK_OPS_ITEMS:
            self.assertIn(marker, aside, marker)
            self.assertIn(label, aside, label)
            self.assertIn(marker, mark, marker)
            self.assertNotIn(marker, desk, marker)

    def test_desk_menu_is_sales_only(self):
        desk = _desknav()
        self.assertIn('指示書', desk)
        self.assertIn('ユニフォーム管理', desk)
        self.assertIn('操作ガイド', desk)
        orders = desk[desk.index('data-subgroup="desk-orders"'):desk.index('data-subgroup="desk-rental"')]
        self.assertIn('data-view="carry-out"', orders)
        self.assertIn('管理担当持込（一覧・出庫）', orders)
        self.assertGreater(orders.index('管理担当持込（一覧・出庫）'), orders.index('自分の書式'))
        self.assertLess(desk.index('管理担当持込（一覧・出庫）'), desk.index('ユニフォーム管理'))
        self.assertNotIn('data-view="carry-out"', desk[desk.index('操作ガイド'):])
        self.assertIn('data-view="rental-home"', desk)
        self.assertNotIn('バーコード発行', desk)
        self.assertNotIn('マーク業務全般', desk)
        self.assertNotIn('現場の作業・出荷', desk)
        self.assertNotIn('data-view="floor"', desk)
        self.assertNotIn('data-view="placement"', desk)
        self.assertNotIn('id="sizesheet-open"', desk)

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

    def test_top_cards_include_mark_ops(self):
        home = INDEX[INDEX.index('workspace-home-grid'):INDEX.index('workspace-home-note')]
        for label, marker, href in TOP_CARDS:
            self.assertIn(marker, home, marker)
            self.assertIn(f'href="{href}"', home, href)
            self.assertIn(label, home, label)
        self.assertLess(home.index('data-workspace="desk"'), home.index('data-workspace="info"'))
        self.assertLess(home.index('data-workspace="info"'), home.index('data-workspace="stock"'))
        self.assertIn('href="/?module=info"', home)
        self.assertIn("requested==='info'", ACCOUNT)
        self.assertNotIn('data-workspace="rental"', home)
        self.assertNotIn('href="/rental"', home)

    def test_rental_menu_keeps_barcode_issue(self):
        for label, marker in RENTAL_ITEMS:
            self.assertIn(marker, RENTAL, marker)
            self.assertIn(label, RENTAL, label)
        self.assertIn('href="/rental/uniforms"', RENTAL)
        self.assertIn('<a data-tab="uniforms" href="/rental/uniforms" hidden>バーコード発行</a>', RENTAL)
        self.assertIn('data-view="barcode-issue"', INDEX)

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
        self.assertIn('info:true', ACCOUNT.replace(' ', ''))

    def test_mark_ops_group_order(self):
        mark = _markopsnav()
        expected = [
            '現場の作業・出荷',
            '現場の作業一覧',
            '作業のまとめ',
            'ピッキングリスト',
            '出荷仕分け',
            '管理担当持込（入力）',
            '宛名書き・管理票印刷',
            'バーコード発行',
            '顧客・商品情報',
            'サイズ表作成',
            '貼付け位置',
            '出荷情報一覧',
            'ネーム情報',
            'ネーム情報（ソース）',
            '旧システム',
            'バーコード集配確認',
            'バーコードでピッキングリスト作成',
            '指示書仕分け取込',
        ]
        pos = 0
        for label in expected:
            i = mark.index(label, pos)
            self.assertGreaterEqual(i, pos, label)
            pos = i
        self.assertNotIn('操作ガイド', mark)
        self.assertNotIn('指南ビデオ', mark)
        self.assertIn('data-subgroup="floor-work"', mark)
        self.assertIn('data-subgroup="legacy"', mark)
        floor = mark[mark.index('data-subgroup="floor-work"'):mark.index('id="nav-barcode-issue"')]
        self.assertIn('data-view="carry-in"', floor)
        self.assertNotIn('data-view="carry-out"', floor)
        desk = _desknav()
        self.assertIn('data-view="carry-out"', desk)
        orders = desk[desk.index('data-subgroup="desk-orders"'):desk.index('data-subgroup="desk-rental"')]
        self.assertIn('data-view="carry-out"', orders)
        self.assertIn('data-view="labels"', floor)
        self.assertNotIn('data-subgroup="carry"', mark)
        self.assertNotIn('data-subgroup="print"', mark)
        aside = _aside()
        self.assertIn('id="sidebar-collapse"', aside)
        self.assertIn('業務を切り替える', aside)


if __name__ == '__main__':
    unittest.main()
