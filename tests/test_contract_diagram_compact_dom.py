"""② 部署割り当て図の縮小表示（jsdom・ダミーデータのみ）。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOM_JS = ROOT / 'tests' / 'test_contract_diagram_compact_dom.js'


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


class ContractDiagramCompactDomTest(unittest.TestCase):
    def test_compact_assignment_diagram(self):
        _ensure_jsdom()
        r = subprocess.run(
            ['node', str(DOM_JS)],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_syntax(self):
        subprocess.run(['node', '--check', str(ROOT / 'request-web.js')], check=True)
        css = (ROOT / 'request-web.css').read_text(encoding='utf-8')
        self.assertIn('#contract-diagram{max-height:800px', css)
        self.assertIn('minmax(110px,1fr)', css)
        html = (ROOT / 'request-web.html').read_text(encoding='utf-8')
        self.assertIn('request-web.css?v=20261227_contract_diagram_compact', html)
        self.assertIn('request-web.js?v=20261227_contract_diagram_compact', html)


if __name__ == '__main__':
    unittest.main()
