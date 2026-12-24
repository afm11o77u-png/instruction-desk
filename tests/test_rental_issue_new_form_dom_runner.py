"""バーコード発行の新規発行フォーム DOM テスト実行。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOM_JS = ROOT / 'tests' / 'test_rental_issue_new_form_dom.js'
HTML = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')
APP = (ROOT / 'rental_management' / 'app.js').read_text(encoding='utf-8')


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


class IssueNewFormDomTest(unittest.TestCase):
    def test_issue_new_form_markup(self):
        self.assertIn('/rental/app.js?v=20261225_contract_pop_issue_popup', HTML)
        self.assertIn('/rental/style.css?v=20261225_contract_pop_issue_popup', HTML)
        self.assertIn('id="issue-new-dialog"', HTML)
        self.assertIn('id="issue-new-toggle"', APP)
        self.assertIn('issue-new-dialog', APP)
        self.assertNotIn('適用する契約<select name="contract_id"', APP.split('id="issue-new-form"')[1].split('issue-existing-form')[0])
        issue_form = APP.split('id="issue-new-form"', 1)[1].split('issue-existing-form', 1)[0]
        self.assertNotIn('name="ownership"', issue_form)
        self.assertNotIn('name="barcode"', issue_form)
        self.assertNotIn('name="contract_id"', issue_form)
        self.assertIn('wearerIssueProductOptions', APP)
        self.assertIn('issue-product-service', APP)
        self.assertIn("uniforms-issue", APP)

    def test_issue_new_form_dom(self):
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
