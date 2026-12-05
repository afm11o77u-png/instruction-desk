"""dueChip バッジ化（RW-80）のソース / DOM テスト。"""
from __future__ import annotations

import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_JS = (ROOT / 'app.js').read_text(encoding='utf-8')
STYLE = (ROOT / 'style.css').read_text(encoding='utf-8')
DM_CSS = (ROOT / 'display-mode.css').read_text(encoding='utf-8')
DOM_JS = ROOT / 'tests' / 'test_duechip_badges.js'


def _ensure_jsdom() -> None:
    check = subprocess.run(
        ['node', '-e', "require('jsdom')"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if check.returncode == 0:
        return
    install = subprocess.run(
        ['npm', 'install', '--no-save', 'jsdom@24'],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if install.returncode != 0:
        raise RuntimeError(install.stdout + install.stderr)


def _fn(name: str) -> str:
    m = re.search(rf'function {name}\([^)]*\)\{{', APP_JS)
    if not m:
        raise AssertionError(f'missing function {name}')
    start = m.start()
    nxt = re.search(r'\nfunction ', APP_JS[m.end():])
    end = m.end() + nxt.start() if nxt else len(APP_JS)
    return APP_JS[start:end]


class DueChipBadgesSourceTest(unittest.TestCase):
    def test_due_items_shared_by_chip_and_text(self):
        self.assertIn('function dueItems(', APP_JS)
        chip = _fn('dueChip')
        text = _fn('dueStatusText')
        self.assertIn('dueItems(o)', chip)
        self.assertIn('dueItems(o)', text)
        self.assertIn('due-badge-heavy', chip)
        self.assertIn('due-badge-light', chip)
        self.assertIn("join(' · ')", text)
        self.assertNotIn(' · ', chip)

    def test_row_and_card_get_due_alert(self):
        render = _fn('render')
        card = _fn('orderGridCard')
        self.assertIn("dueHasAlert(o)?' due-alert':''", render)
        self.assertIn("dueHasAlert(o)?' due-alert':''", card)
        self.assertIn('order-row${selected}${alert}', render)
        self.assertIn('dm-card${late}${alert}', card)

    def test_css_heavy_light_band_print(self):
        self.assertIn('.due-badge-heavy', STYLE)
        # 画面は暗い赤、印刷は黒
        self.assertIn('background:#7a1f1f', STYLE)
        self.assertIn('@media print{.due-badge-heavy{background:#1a1a1a', STYLE)
        self.assertIn('print-color-adjust:exact', STYLE)
        self.assertIn('-webkit-print-color-adjust:exact', STYLE)
        self.assertIn('.due-badge-light', STYLE)
        self.assertIn('.order-row.due-alert', STYLE)
        self.assertIn('.dm-card.due-alert', STYLE)
        self.assertIn('box-shadow:inset 4px 0 0 #7a1f1f', STYLE)
        self.assertIn('.order-row.due-alert,.dm-card.due-alert{box-shadow:inset 4px 0 0 #111', STYLE)
        self.assertIn('border-radius:3px', STYLE)
        # nav-badge は赤丸のまま（正方形の遅延札と混ぜない）
        self.assertIn('.nav-badge{', STYLE)
        self.assertIn('background:#d9480f', STYLE)
        self.assertIn('border-radius:999px', STYLE)
        self.assertNotEqual('#7a1f1f', '#d9480f')
        # サイズ調整は根の display-mode.css
        self.assertIn('.due-badge', DM_CSS)

    def test_judgment_helpers_unchanged_signature(self):
        for name in ('dueAttention', 'dueConfirmed', 'dueNeedsConfirm', 'salesAlertOrder'):
            self.assertIn(f'function {name}(', APP_JS)


class DueChipBadgesDomTest(unittest.TestCase):
    def test_duechip_badges_dom(self):
        _ensure_jsdom()
        r = subprocess.run(
            ['node', str(DOM_JS)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('ok', r.stdout)


if __name__ == '__main__':
    unittest.main()
