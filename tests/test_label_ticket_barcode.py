"""管理票印刷タブの指示書バーコード読み取り配線。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = (ROOT / 'index.html').read_text(encoding='utf-8')
SHEET = (ROOT / 'sheet.js').read_text(encoding='utf-8')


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


class LabelTicketBarcodeWiringTest(unittest.TestCase):
    def test_barcode_form_under_kind_above_people(self):
        panel = INDEX[INDEX.index('id="labelticketpanel"') : INDEX.index('id="labelfixedpanel"')]
        self.assertIn('id="labelticketbarcodeform"', panel)
        self.assertIn('id="labelticketbarcode"', panel)
        self.assertIn('id="labelticketbarcodestatus"', panel)
        self.assertIn('指示書バーコード', panel)
        self.assertIn('id="labelticketlegacybarcodeform"', panel)
        self.assertIn('id="labelticketlegacybarcode"', panel)
        self.assertIn('id="labelticketlegacybarcodestatus"', panel)
        self.assertIn('旧システムバーコード', panel)
        self.assertIn('読み込む', panel)
        self.assertLess(panel.index('labelticketkind'), panel.index('labelticketbarcodeform'))
        self.assertLess(panel.index('labelticketbarcodeform'), panel.index('labelticketlegacybarcodeform'))
        self.assertLess(panel.index('labelticketlegacybarcodeform'), panel.index('labelticketpeople'))
        self.assertNotIn('id="labelbarcodeform"', panel)
        self.assertNotIn('/api/address-labels/barcode', SHEET[SHEET.index('normalizeLabelTicketBarcode') :])

    def test_lookup_uses_orders_get_only(self):
        start = SHEET.index('function lookupLabelTicketOrderByBarcode')
        end = SHEET.index('function labelTicketInstructionTaken', start)
        body = SHEET[start:end]
        self.assertIn("api('/api/orders')", body)
        self.assertNotIn("method:'POST'", body)
        self.assertNotIn('/api/address-labels/barcode', body)
        # 印刷専用パスは従来どおり API を呼ばない
        print_start = SHEET.index('function printManualBoxTicket')
        print_end = SHEET.index("document.querySelectorAll('input[name=\"labelticketkind\"]')", print_start)
        print_body = SHEET[print_start:print_end]
        self.assertNotIn('/api/orders', print_body)

    def test_legacy_lookup_uses_barcode_delivery_product(self):
        start = SHEET.index("$('#labelticketlegacybarcodeform')")
        end = SHEET.index('function printManualBoxTicket', start)
        body = SHEET[start:end]
        self.assertIn("/api/barcode-delivery?product=1&code=", body)
        self.assertIn('applyLabelTicketLegacyProduct', body)
        self.assertIn('labelTicketBarcodeQueue', body)

    def test_fill_leaves_shortage_qty_empty(self):
        start = SHEET.index('function fillLabelTicketPersonFromOrder')
        end = SHEET.index('function resetLabelTicketForm', start)
        body = SHEET[start:end]
        self.assertIn('activeBoxTicketShortages', body)
        self.assertIn("addLabelTicketShortageRow(card,{name:s.name||'',sku:s.sku||'',size:s.size||''})", body)
        self.assertNotIn('qty:s.qty', body)

    def test_reset_discards_barcode_queue(self):
        start = SHEET.index('function resetLabelTicketForm')
        end = SHEET.index('function normalizeLabelTicketIdentity', start)
        body = SHEET[start:end]
        self.assertIn('labelTicketBarcodeRevision++', body)
        self.assertIn("labelTicketBarcodeQueue=Promise.resolve()", body)
        self.assertIn('labelticketlegacybarcode', body)
        self.assertIn('labelticketlegacybarcodestatus', body)

    def test_sheet_cache_busted(self):
        self.assertIn('src="/sheet.js?v=20261210_ticket_legacybc"', INDEX)

    def test_dom_unit(self):
        _ensure_jsdom()
        script = ROOT / 'tests' / 'test_label_ticket_barcode.js'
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
