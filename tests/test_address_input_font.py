"""宛名一括編集の入力欄は、枠に収まらないときだけ文字を小さくする。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class AddressInputFontTest(unittest.TestCase):
    def test_fit_steps(self):
        r = subprocess.run(
            ['node', str(ROOT / 'tests' / 'test_address_input_font.js')],
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('ok', r.stdout)

    def test_syntax(self):
        for name in ('sheet.js', 'desk-views.js', 'app.js'):
            r = subprocess.run(['node', '--check', str(ROOT / name)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, name + '\n' + r.stdout + r.stderr)


if __name__ == '__main__':
    unittest.main()
