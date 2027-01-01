"""宛名書き画面のバーコード2欄・見出し一括・段数並び。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = (ROOT / 'index.html').read_text(encoding='utf-8')
SHEET = (ROOT / 'sheet.js').read_text(encoding='utf-8')
ACCOUNT = (ROOT / 'account.js').read_text(encoding='utf-8')
SERVER = (ROOT / 'server.py').read_text(encoding='utf-8')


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


class LabelDeskUiWiringTest(unittest.TestCase):
    def test_barcode_fields_split_like_ticket_print(self):
        panel = INDEX[INDEX.index('id="labeladdresspanel"') : INDEX.index('id="labelnoticepanel"')]
        ticket = INDEX[INDEX.index('id="labelticketpanel"') : INDEX.index('id="labelfixedpanel"')]
        self.assertIn('id="labelwebbarcodeform"', panel)
        self.assertIn('id="labelbarcodeform"', panel)
        self.assertIn('現在のWEBのバーコード', panel)
        self.assertIn('旧システムバーコード', panel)
        self.assertLess(panel.index('labelwebbarcodeform'), panel.index('labelbarcodeform'))
        self.assertLess(ticket.index('labelticketbarcodeform'), ticket.index('labelticketlegacybarcodeform'))
        self.assertNotIn('宛名用バーコード', panel)
        self.assertIn("api('/api/orders')", SHEET)
        self.assertIn('/api/address-labels/barcode?code=', SHEET)
        self.assertIn('/api/address-labels/web-barcode?code=', SHEET)
        self.assertIn('labelwebbarcodeform', ACCOUNT)
        self.assertIn("path == '/api/address-labels/web-barcode'", SERVER)

    def test_barcode_permissions_match_legacy_address_api(self):
        web = SERVER[SERVER.index("path == '/api/address-labels/web-barcode'") : SERVER.index("path == '/api/address-labels/barcode'")]
        legacy = SERVER[SERVER.index("path == '/api/address-labels/barcode'") : SERVER.index("path=='/api/label-sets'")]
        role_check = "if self.user['role'] not in ('owner', 'floor', 'floor2', 'floor3'):"
        self.assertIn(role_check, web)
        self.assertIn(role_check, legacy)
        self.assertNotIn("_flag(self.user, 'manage')", web)
        self.assertNotIn("currentUser.manage", ACCOUNT[ACCOUNT.index('labelBarcodeAllowed'):ACCOUNT.index('labelTicketLegacyBarcodeForm')])
        self.assertIn("const labelBarcodeAllowed=['owner','floor','floor2','floor3'].includes(role);", ACCOUNT)
        self.assertNotIn("labelBarcodeAllowed=['owner','floor','floor2','floor3'].includes(role)||!!currentUser.manage", ACCOUNT)
        self.assertIn("labelWebBarcodeForm.hidden=!labelBarcodeAllowed", ACCOUNT)
        self.assertIn("labelBarcodeForm.hidden=!labelBarcodeAllowed", ACCOUNT)

    def test_pattern_order_and_header_apply(self):
        pattern = INDEX[INDEX.index('id="labelpatternbox"') : INDEX.index('id="labelprint"')]
        self.assertLess(pattern.index('value="3"'), pattern.index('value="4"'))
        self.assertIn('id="labelcustomerapply"', INDEX)
        self.assertIn('id="labelrequestapply"', INDEX)
        self.assertNotIn('id="labelcustomerbulk"', INDEX)
        self.assertNotIn('id="labelrequestbulk"', INDEX)
        self.assertIn('applyLabelCustomerFromFirstRow', SHEET)
        self.assertIn('applyLabelRequestFromFirstRow', SHEET)

    def test_print_hints_removed_from_screen(self):
        self.assertNotIn('印刷するとき：Chrome／Edge', INDEX)
        self.assertNotIn('定型の書式をA4横・2列×2段（4枠）で印刷します。', INDEX)
        self.assertNotIn('id="noticeprinttip"', INDEX)
        self.assertNotIn('id="fixedprinttip"', INDEX)
        self.assertNotIn('id="handwriteprinttip"', INDEX)

    def test_cache_busted(self):
        self.assertIn('src="/sheet.js?v=20270101_labeldesk_ui"', INDEX)
        self.assertIn('href="/style.css?v=20270101_delay_shortage_rows"', INDEX)
        self.assertIn('src="/account.js?v=20270101_labeldesk_perm"', INDEX)

    def test_syntax(self):
        for name in ('sheet.js', 'account.js', 'label_paste.js'):
            result = subprocess.run(['node', '--check', str(ROOT / name)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_dom_unit(self):
        _ensure_jsdom()
        script = ROOT / 'tests' / 'test_labeldesk_ui.js'
        completed = subprocess.run(
            ['node', str(script)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertIn('ok', completed.stdout)


if __name__ == '__main__':
    unittest.main()
