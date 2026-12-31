"""指示書一覧と現場の作業一覧は一覧固定。保存値が kanban / calendar でも一覧になる。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = (ROOT / 'index.html').read_text(encoding='utf-8')
APP = (ROOT / 'app.js').read_text(encoding='utf-8')
SERVER = (ROOT / 'server.py').read_text(encoding='utf-8')
DESK = (ROOT / 'desk-views.js').read_text(encoding='utf-8')


class DeskViewsTest(unittest.TestCase):
    def test_helpers(self):
        r = subprocess.run(['node', str(ROOT / 'tests' / 'test_desk_views.js')], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_wiring(self):
        self.assertLess(INDEX.index('src="/desk-views.js'), INDEX.index('src="/app.js'))
        self.assertIn("'/desk-views.js':'desk-views.js'", SERVER)
        self.assertNotIn("'/desk-views.css':'desk-views.css'", SERVER)
        self.assertNotIn('desk-views.css', INDEX)
        self.assertNotIn('desk-views.css', DESK)
        self.assertIn("layoutLocked(screen) { return screen === 'orders' || screen === 'floor'; }", DESK)
        self.assertIn('paintDeskLayout(list)', APP)
        self.assertIn("view==='floor'", APP)
        self.assertIn('function ownerStatusSelect', APP)
        self.assertIn("/api/orders/status-flag", APP)
        self.assertIn('id="rows"', INDEX)
        self.assertIn('id="orderliststage"', INDEX)
        self.assertNotIn('desklayoutswitch', APP)
        self.assertNotIn('orderlistboard', APP)
        self.assertNotIn('bindKanbanDrag', APP)
        self.assertNotIn('moveOrderStatusByDrag', APP)
        self.assertNotIn('deskCalMonth', APP)
        self.assertNotIn('dv-board-on', APP)
        self.assertNotIn('DeskViews.kanbanHtml', APP)
        self.assertNotIn('DeskViews.calendarHtml', APP)
        self.assertNotIn('DeskViews.switchHtml', APP)
        self.assertNotIn('kanbanHtml', DESK)
        self.assertNotIn('calendarHtml', DESK)


if __name__ == '__main__':
    unittest.main()
