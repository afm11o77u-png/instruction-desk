"""営業向け指示書一覧の改善（カード・列・バッジ・複製・主管理者不変）。"""
from __future__ import annotations

import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOM_JS = ROOT / 'tests' / 'test_sales_list_improvements_dom.js'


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


class SalesListImprovementsDomTest(unittest.TestCase):
    def test_sales_list_dom_behaviors(self):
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


class UserListSeenTest(unittest.TestCase):
    def test_seen_at_roundtrip_and_status_flag_sets_shipped_at(self):
        import user_list_seen

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 't.db'
            c = sqlite3.connect(db)
            c.row_factory = sqlite3.Row
            user_list_seen.initialize(c)
            self.assertEqual(user_list_seen.get_seen_at(c, 1), '')
            at = user_list_seen.set_seen_at(c, 1, '2026-12-05T10:00:00')
            self.assertEqual(at, '2026-12-05T10:00:00')
            self.assertEqual(user_list_seen.get_seen_at(c, 1), '2026-12-05T10:00:00')
            c.close()

        # status_flag source contains shippedAt write
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn("if status=='発送済' and not payload.get('shippedAt'):", server)
        self.assertIn("payload['shippedAt']=now", server)
        app = (ROOT / 'app.js').read_text(encoding='utf-8')
        self.assertIn('function isSalesViewer', app)
        self.assertIn('orders-list-badge', (ROOT / 'index.html').read_text(encoding='utf-8'))
        self.assertIn('rowdup', app)


if __name__ == '__main__':
    unittest.main()
