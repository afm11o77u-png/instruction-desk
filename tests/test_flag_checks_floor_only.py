"""状況欄の印刷・ピッキングチェックは現場向け（主管理者・管理者・現場系）だけ。"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / 'app.js').read_text(encoding='utf-8')


class FlagChecksFloorOnlyTest(unittest.TestCase):
    def test_flag_checks_visible_to_floor_and_owner_power_not_sales(self):
        self.assertIn('const canSeeFlagChecks=()', APP)
        self.assertIn("hasOwnerPower()||role==='floor'||role==='floor2'||role==='floor3'", APP)
        self.assertIn('if(!canSeeFlagChecks())return \'\'', APP)
        # 一覧・現場・発送済のみ対象（従来どおり）
        self.assertIn("view!=='all'&&view!=='floor'&&view!=='shipped'", APP)
        # 営業単独では出さない（role==='sales' を許可していない）
        gate = re.search(r'const canSeeFlagChecks=\(\)=>\{.*?\};', APP, re.S)
        self.assertIsNotNone(gate)
        body = gate.group(0)
        self.assertNotIn("role==='sales'", body)
        self.assertIn('hasOwnerPower()', body)
        self.assertIn("role==='floor'", body)


if __name__ == '__main__':
    unittest.main()
