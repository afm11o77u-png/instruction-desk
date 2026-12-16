"""在庫管理メニューの棚番号ボタンは、表示名だけ「在庫場所」。"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class StockLocationMenuLabelTest(unittest.TestCase):
    def test_nav_button_label_is_zaiko_basho(self):
        html = (ROOT / 'index.html').read_text(encoding='utf-8')
        self.assertIn(
            '<button type="button" class="nav" data-stock-section="ishikari-shelves">在庫場所</button>',
            html,
        )
        self.assertNotIn('data-stock-section="ishikari-shelves">石狩倉庫2F 棚番号', html)
        self.assertIn('<iframe id="stock-shelf-frame" title="在庫場所" hidden>', html)
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn('現場３は在庫管理の「在庫場所」だけを見られます。', server)
        self.assertNotIn('現場３は在庫管理の「石狩倉庫2F 棚番号」だけを見られます。', server)


if __name__ == '__main__':
    unittest.main()
