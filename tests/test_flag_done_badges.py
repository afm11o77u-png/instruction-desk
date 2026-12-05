"""指示番号横の印刷済・ピッキング済札（チェックボックス廃止）。"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / 'app.js').read_text(encoding='utf-8')
STYLE = (ROOT / 'style.css').read_text(encoding='utf-8')


class FlagDoneBadgesTest(unittest.TestCase):
    def test_done_only_badges_next_to_number(self):
        self.assertIn('class="flag-done"', APP)
        self.assertIn('class="flag-dones"', APP)
        self.assertIn('>印刷済</span>', APP)
        self.assertIn('>ピッキング済</span>', APP)
        self.assertIn('if(o.printedAt)', APP)
        self.assertIn('if(o.pickingListed)', APP)
        # 未了の文言は札に出さない（title 生成にも使わない）
        self.assertNotIn("'印刷はまだ'", APP)
        self.assertNotIn("'ピッキングリストはまだ'", APP)
        # 状況帯には flagChecks を埋め込まない
        band = re.search(r'function orderStatusBand\(o,flagChecks\)\{.*?\}', APP, re.S)
        self.assertIsNotNone(band)
        self.assertNotIn('flagChecks(o)', band.group(0))
        # 番号の横
        self.assertIn('${flagChecks(o)}</span>', APP)  # list metaline
        self.assertIn('${flagChecks(o)}</div>', APP)  # card dm-number
        # チェックボックス UI は使わない
        self.assertNotIn('class="flagchecks"', APP)
        self.assertNotIn('flagBox=', APP)

    def test_same_visibility_gate(self):
        self.assertIn('const canSeeFlagChecks=()', APP)
        self.assertIn("view!=='all'&&view!=='floor'&&view!=='shipped'", APP)
        self.assertIn('if(!canSeeFlagChecks())return \'\'', APP)

    def test_css_light_frame_and_print(self):
        self.assertIn('.flag-done{', STYLE)
        self.assertIn('border:1px solid #c8c8c8', STYLE)
        self.assertIn('border-radius:3px', STYLE)
        self.assertIn('print-color-adjust:exact', STYLE[STYLE.find('.flag-done{') : STYLE.find('.flag-done{') + 280])

    def test_metaline_keeps_badges_on_same_row(self):
        self.assertIn('#rows td:first-child .metaline{display:flex;flex-wrap:nowrap', STYLE)
        self.assertIn('#rows td:first-child .flag-dones{flex:0 0 auto', STYLE)
        # 番号は省略、札は縮めない
        self.assertIn('#rows td:first-child .metaline .dm-secondary{display:block;min-width:0;flex:1 1 auto;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}', STYLE)
        self.assertNotIn(
            '#rows td:first-child .dm-primary,#rows td:first-child .metaline,#rows td:first-child .dm-secondary{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;display:block;max-width:100%}',
            STYLE,
        )


if __name__ == '__main__':
    unittest.main()
