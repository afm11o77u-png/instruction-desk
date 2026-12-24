"""着用者編集の契約選択肢の開閉 DOM テスト実行。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOM_JS = ROOT / 'tests' / 'test_rental_wearer_contract_pop_dom.js'
HTML = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')
APP = (ROOT / 'rental_management' / 'app.js').read_text(encoding='utf-8')
APP_VERSION = '20261225_contract_pop_issue_popup'
STYLE_VERSION = '20261225_contract_pop_issue_popup'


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


class WearerContractPopDomTest(unittest.TestCase):
    def test_wearer_contract_pop_markup(self):
        self.assertIn(f'/rental/app.js?v={APP_VERSION}', HTML)
        self.assertIn(f'/rental/style.css?v={STYLE_VERSION}', HTML)
        self.assertIn('function setWearerContractPop(open)', APP)
        self.assertIn("target.closest('#wearer-contract-pop')", APP)
        self.assertIn('setWearerContractPop(false);', APP)
        change_block = APP.split("if (e.target.name === 'contract_ids')", 1)[1].split('dirty = true;', 1)[0]
        self.assertIn('editor.selectedContracts', change_block)
        self.assertIn('setWearerContractPop(false);', change_block)

    def test_wearer_contract_pop_dom(self):
        _ensure_jsdom()
        result = subprocess.run(
            ['node', str(DOM_JS)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('ok', result.stdout)


if __name__ == '__main__':
    unittest.main()
