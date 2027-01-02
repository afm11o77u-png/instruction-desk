"""貸与状況タブの jsdom 確認と JS 構文チェック。"""
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class RentalStatusDomTest(unittest.TestCase):
    def test_js_syntax_and_dom(self):
        for name in ('request-web.js', 'request-web-rental-status.js', 'web-request-extras.js'):
            subprocess.run(['node', '--check', str(ROOT / name)], check=True)
        subprocess.run(['node', str(ROOT / 'tests' / 'test_web_request_rental_status_dom.js')], check=True)


if __name__ == '__main__':
    unittest.main()
