"""着用者・制服一覧の列整理と貸与一覧の取引区分（ダミーデータのみ）。"""
from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from rental_management import service as r


ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')
APP = (ROOT / 'rental_management' / 'app.js').read_text(encoding='utf-8')
DOM_JS = ROOT / 'tests' / 'test_rental_uniform_list_columns_dom.js'
APP_VERSION = '20270102_barcode_issue_merge2'
STYLE_VERSION = '20270102_barcode_issue_merge2'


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


class UniformListColumnsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='ダミー顧客甲')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='')],
            sites=[dict(id='s1', customer_id=1, name='本店')],
            presets=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body):
        return r.save(self.path, self.data, self.owner, body)

    def contract(self, name, service_type):
        return self.save(dict(
            entity='contract', customer_id=1, name=name, kind='個人レンタル',
            service_type=service_type, start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=1)],
        ))['id']

    def test_loans_list_returns_contract_service_type(self):
        rental = self.contract('レンタル契約', 'レンタル')
        lease = self.contract('リース契約', 'リース')
        cl = self.contract('CL契約', 'CL')
        cleaning = self.contract('洗濯契約', 'クリーニングのみ')
        wearer = self.save(dict(
            entity='wearer', customer_id=1, employee_code='E1', name='ダミー太郎',
            status='在籍', contract_ids=[rental, lease, cl, cleaning],
        ))['id']
        expected = []
        for i, (contract, action, barcode, ownership, service) in enumerate([
            (rental, 'issue', 'R1', '自社所有', 'レンタル'),
            (lease, 'issue', 'L1', '自社所有', 'リース'),
            (cl, 'assign', 'C1', '顧客所有', 'CL'),
            (cleaning, 'assign', 'W1', '顧客所有', 'クリーニングのみ'),
        ], start=1):
            unit = self.save(dict(
                entity='unit', customer_id=1, barcode=barcode, customer_product_id=10,
                size='M', status='待機', ownership=ownership, wash_count=0,
            ))['id']
            loan_id = self.save(dict(
                entity='loan', action=action, unit_id=unit, wearer_id=wearer,
                contract_id=contract, issued_date='2026-11-0' + str(i),
            ))['id']
            expected.append((loan_id, barcode, service, action))

        listed = r.get(self.path, self.data, dict(entity='loans', customer_id=1, wearer_id=wearer))
        self.assertEqual(listed['total'], 4)
        by_id = {row['id']: row for row in listed['rows']}
        for loan_id, barcode, service, action in expected:
            row = by_id[loan_id]
            self.assertEqual(row['barcode'], barcode)
            self.assertEqual(row['contract_service_type'], service)
            self.assertEqual(row['relation_type'], '着用登録' if action == 'assign' else '貸与')
            self.assertIsNone(row['issued_snapshot'])
            detail = r.get(self.path, self.data, dict(entity='loans', id=loan_id))['rows'][0]
            self.assertEqual(detail['contract_service_type'], service)
            self.assertEqual(detail['issued_snapshot']['contract']['service_type'], service)
            self.assertEqual(detail['issued_snapshot']['unit']['ownership'], '顧客所有' if action == 'assign' else '自社所有')
            self.assertEqual(detail['wash_count'], 0)

    def test_cache_version_and_source_hooks(self):
        self.assertIn(f'/rental/app.js?v={APP_VERSION}', HTML)
        self.assertIn(f'/rental/style.css?v={STYLE_VERSION}', HTML)
        self.assertIn('/org-diagram-height.js?v=20261212_idcode_pick_target', HTML)
        self.assertNotIn('20261220_idcode_empty_size_v2', HTML)
        self.assertIn('k.service_type AS contract_service_type', (ROOT / 'rental_management' / 'service.py').read_text(encoding='utf-8'))
        self.assertIn('data-print-unit="${l.unit_id}"', APP)
        self.assertNotIn('data-detail-loan="${l.id}"', APP)
        self.assertIn('data-detail-unit="${u.id}"', APP)
        self.assertIn("l.contract_service_type || l.issued_snapshot?.contract?.service_type || ''", APP)
        self.assertIn("r.contract_service_type || r.issued_snapshot?.contract?.service_type || ''", APP)
        self.assertIn("openDetail('loans', loan)", APP)
        self.assertIn("openDetail('units', unit)", APP)
        self.assertIn('colspan="5"', APP)
        self.assertNotIn('<th>管理番号</th><th>商品</th><th>サイズ</th><th>所有区分</th>', APP)

    def test_uniform_list_columns_dom(self):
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
