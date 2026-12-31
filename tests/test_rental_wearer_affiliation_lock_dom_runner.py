"""着用者の所属固定 DOM テスト実行。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOM_JS = ROOT / 'tests' / 'test_rental_wearer_affiliation_lock_dom.js'


class WearerAffiliationLockDomTest(unittest.TestCase):
    def test_affiliation_lock_dom_behaviors(self):
        check = subprocess.run(
            ['node', '-e', "require('jsdom')"],
            cwd=ROOT, capture_output=True, text=True,
        )
        if check.returncode != 0:
            self.skipTest('jsdom がありません')
        result = subprocess.run(
            ['node', str(DOM_JS)],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('ok', result.stdout)


if __name__ == '__main__':
    unittest.main()
