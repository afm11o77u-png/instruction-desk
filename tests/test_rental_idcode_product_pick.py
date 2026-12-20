"""識別コード取込の在庫商品選択ダイアログに、対象の旧商品コードを出す。"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')
APP = (ROOT / 'rental_management' / 'app.js').read_text(encoding='utf-8')
DOM_JS = ROOT / 'tests' / 'test_rental_idcode_product_pick.js'
VERSION = '20261212_idcode_pick_target'
STYLE_VERSION = '20261220_idcode_size_keep_picker_card'
APP_VERSION = '20261220_idcode_size_keep_picker_card'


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


class IdcodeProductPickTargetTest(unittest.TestCase):
    def test_dialog_markup_and_cache_version(self):
        self.assertIn('id="idcode-product-pick-target"', HTML)
        self.assertNotIn('旧商品コードに対応する制服を選びます。', HTML)
        self.assertIn(f'/rental/style.css?v={STYLE_VERSION}', HTML)
        self.assertIn(f'/org-diagram-height.js?v={VERSION}', HTML)
        self.assertIn(f'/rental/app.js?v={APP_VERSION}', HTML)
        self.assertNotIn('20261210_structure_depline', HTML)
        product_at = HTML.index('id="idcode-product-file"')
        contract_at = HTML.index('id="idcode-contract-file"')
        ledger_at = HTML.index('id="idcode-ledger-file"')
        preview_at = HTML.index('id="idcode-import-preview"')
        self.assertLess(product_at, contract_at)
        self.assertLess(contract_at, ledger_at)
        self.assertLess(ledger_at, preview_at)
        self.assertIn('顧客台帳（任意・単価確認用）', HTML)
        self.assertIn('id="idcode-detail"', HTML)
        self.assertIn('id="idcode-detail-note"', HTML)
        self.assertIn('旧契約マスタ（区分 P/R/O 用）', HTML)
        self.assertIn('el.textContent = idcodeProductPickTargetText', APP)
        self.assertNotIn("idcode-product-pick-target').innerHTML", APP)
        self.assertNotIn('id="idcode-product-pick-search"', HTML)
        self.assertNotIn('placeholder="品番・商品名・色・加工で検索"', HTML)
        self.assertIn('id="idcode-product-pick-contract"', HTML)
        self.assertNotIn('契約名・区分で検索', HTML)
        self.assertIn('h?.color', APP)
        self.assertIn('h.embroidery', APP)
        self.assertIn('h.processing', APP)
        self.assertIn('idcodeMappingLabel', APP)
        self.assertIn('id="idcode-product-pick-skip"', HTML)
        self.assertIn('取り込まない（割り当てない）', HTML)
        self.assertIn("product_map[idcodePickTarget] = '__skip__'", APP)
        self.assertIn("if (g?.excluded) return '取り込まない'", APP)
        self.assertIn('今回は取り込みません', APP)
        self.assertIn('取り込まない ${n.skip_excluded || 0}', APP)

    def test_open_switches_target_text(self):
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
