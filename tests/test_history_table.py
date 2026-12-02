"""依頼履歴：店舗切替・状態絞り込み・1件1行の表。社内受付の確認は指示書デスク（WEB依頼受付）へ移設。"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class HistoryTableTest(unittest.TestCase):
    def test_history_table_and_desk_reception_moved(self):
        js = (ROOT / 'request-web.js').read_text(encoding='utf-8')
        html = (ROOT / 'request-web.html').read_text(encoding='utf-8')
        desk_html = (ROOT / 'index.html').read_text(encoding='utf-8')
        desk_js = (ROOT / 'web-request-desk.js').read_text(encoding='utf-8')
        self.assertIn("function renderRecords(){renderHistory()}", js)
        for fn in ('function renderProducts(', 'function renderCart(', 'function notify(', 'function returnReasonHtml('):
            self.assertIn(fn, js)
        self.assertIn("const HISTORY_STATUSES=['受付待ち','受付済み','差し戻し'];", js)
        self.assertIn("(single?'':'<option value=\"\">すべての店舗</option>')", js)  # 1店舗だけの利用者は切替なし
        self.assertNotIn('data-tab="staff"', html)
        self.assertNotIn('id="staff"', html)
        self.assertIn('data-view="web-requests"', desk_html)
        self.assertIn("action: 'status', id, status, reason", desk_js)
        self.assertNotIn("createdAt:new Date().toISOString()", js)  # 依頼日はサーバーが記録（RW-52）


if __name__ == '__main__':
    unittest.main()
