"""現場の作業一覧の見やすさ（列・要約・期限超過帯・詳細の営業担当）。"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / 'app.js').read_text(encoding='utf-8')
STYLE = (ROOT / 'style.css').read_text(encoding='utf-8')
DM = (ROOT / 'display-mode.css').read_text(encoding='utf-8')


def _fn(name: str) -> str:
    m = re.search(rf'function {name}\([^)]*\)\{{', APP)
    if not m:
        raise AssertionError(f'missing {name}')
    start = m.start()
    nxt = re.search(r'\nfunction ', APP[m.end():])
    end = m.end() + nxt.start() if nxt else len(APP)
    return APP[start:end]


class FloorListReadabilityTest(unittest.TestCase):
    def test_floor_hides_owner_column(self):
        self.assertIn("const hideOwner=isSalesViewer()||grouped||view==='floor'", APP)
        self.assertIn("orderStage.classList.toggle('floor-list',view==='floor'&&!shipReview)", APP)
        self.assertIn('#orderliststage.floor-list:not(.ship-review)', STYLE)
        card = _fn('orderGridCard')
        self.assertIn("const owner=''", card)
        self.assertNotIn("view==='floor'&&o.owner", card)

    def test_overdue_header_class_and_css(self):
        self.assertIn('authorhead-overdue', APP)
        self.assertIn('dm-group-overdue', APP)
        self.assertIn("extra.includes('期限超過')", APP)
        self.assertIn('tr.authorhead.authorhead-overdue td', STYLE)
        self.assertIn('print-color-adjust:exact', STYLE[STYLE.find('authorhead-overdue') :])
        self.assertIn('.dm-group.dm-group-overdue', DM)

    def test_request_work_summary(self):
        self.assertIn('function requestWorkSummary(o)', APP)
        self.assertIn("parts.push('加工あり')", APP)
        self.assertIn("parts.push(qty+'枚')", APP)
        self.assertIn('requestCellHtml(o)', APP)
        self.assertIn('request-summary', APP)

    def test_detail_includes_owner(self):
        detail = _fn('orderDetailHtml')
        self.assertIn('<dt>営業担当</dt>', detail)
        self.assertIn('detailDash(o.owner)', detail)
        # 状況の次
        self.assertLess(detail.index('<dt>状況</dt>'), detail.index('<dt>営業担当</dt>'))


if __name__ == '__main__':
    unittest.main()
