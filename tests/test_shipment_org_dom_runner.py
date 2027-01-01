"""出荷情報一覧の①表示・切り替え廃止・バーコード確認（jsdom）。"""
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOM_JS = ROOT / 'tests' / 'test_shipment_org_dom.js'


def _ensure_jsdom() -> None:
    check = subprocess.run(['node', '-e', "require('jsdom')"], cwd=ROOT, capture_output=True, text=True)
    if check.returncode == 0:
        return
    install = subprocess.run(['npm', 'install', '--no-save', 'jsdom@24'], cwd=ROOT, capture_output=True, text=True)
    if install.returncode != 0:
        raise RuntimeError(install.stdout + install.stderr)


class ShipmentOrgDomTest(unittest.TestCase):
    def test_list_switch_and_barcode_popup(self):
        _ensure_jsdom()
        r = subprocess.run(['node', str(DOM_JS)], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == '__main__':
    unittest.main()
