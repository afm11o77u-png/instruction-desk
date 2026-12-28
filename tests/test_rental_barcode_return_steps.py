"""バーコード返却を使用中→未返却→返却済の順にする（ダミーデータのみ）。"""
from __future__ import annotations

import subprocess
import tempfile
import unittest
from datetime import date
from pathlib import Path

from rental_management import service as r


ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')
APP = (ROOT / 'rental_management' / 'app.js').read_text(encoding='utf-8')
CSS = (ROOT / 'rental_management' / 'style.css').read_text(encoding='utf-8')
DOM_JS = ROOT / 'tests' / 'test_rental_barcode_return_steps_dom.js'
APP_VERSION = '20261229_roster_dialog_product_name'
STYLE_VERSION = '20261227_qty_site_inseam_merged'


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


class BarcodeReturnStepsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.warehouse = dict(id=2, name='倉庫担当', role='warehouse', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='ダミー顧客甲')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='')],
            sites=[dict(id='s1', customer_id=1, name='本店')],
            presets=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body, user=None):
        return r.save(self.path, self.data, user or self.owner, body)

    def get(self, entity, **kwargs):
        return r.get(self.path, self.data, dict(entity=entity, customer_id=1, **kwargs))

    def _seed_rental(self):
        contract = self.save(dict(
            entity='contract', customer_id=1, name='ダミー契約', kind='個人レンタル',
            service_type='レンタル', start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=3)],
        ))['id']
        wearer = self.save(dict(
            entity='wearer', customer_id=1, employee_code='E1', name='ダミー太郎',
            status='在籍', contract_ids=[contract],
        ))['id']
        return contract, wearer

    def _seed_cleaning(self):
        contract = self.save(dict(
            entity='contract', customer_id=1, name='洗濯契約', kind='その他',
            service_type='クリーニングのみ', start_date='2026-01-01', active=True,
            lines=[dict(customer_product_id=10, quantity=2)],
        ))['id']
        wearer = self.save(dict(
            entity='wearer', customer_id=1, employee_code='E2', name='ダミー花子',
            status='在籍', contract_ids=[contract],
        ))['id']
        return contract, wearer

    def _issue(self, contract, wearer, barcode, action='issue', ownership='自社所有'):
        unit = self.save(dict(
            entity='unit', customer_id=1, barcode=barcode, customer_product_id=10,
            size='M', status='待機', ownership=ownership,
        ))['id']
        loan = self.save(dict(
            entity='loan', action=action, unit_id=unit, wearer_id=wearer,
            contract_id=contract, issued_date='2026-11-01',
        ))['id']
        return unit, loan

    def test_mark_unreturned_keeps_returned_date_empty(self):
        contract, wearer = self._seed_rental()
        unit, loan = self._issue(contract, wearer, 'BC-IN')
        row = self.get('loans', id=loan)['rows'][0]
        self.assertIsNone(row['returned_date'])
        self.assertEqual(row['unreturned'], 0)
        saved = self.save(dict(
            entity='loan', action='mark_unreturned', id=loan, version=row['version'],
        ))
        self.assertTrue(saved['ok'])
        after = self.get('loans', id=loan)['rows'][0]
        self.assertIsNone(after['returned_date'])
        self.assertEqual(after['unreturned'], 1)
        self.assertEqual(self.get('units', id=unit)['rows'][0]['unreturned'], 1)
        self.assertEqual(self.get('loans', id=loan)['total'], 1)
        self.assertEqual(self.get('units', id=unit)['total'], 1)

    def test_unreturned_return_sets_today_and_clears_flag(self):
        contract, wearer = self._seed_rental()
        unit, loan = self._issue(contract, wearer, 'BC-UNRET')
        row = self.get('loans', id=loan)['rows'][0]
        self.save(dict(entity='loan', action='mark_unreturned', id=loan, version=row['version']))
        marked = self.get('loans', id=loan)['rows'][0]
        today = date.today().isoformat()
        saved = self.save(dict(
            entity='loan', action='return', id=loan, version=marked['version'],
            returned_date=today, return_notes='',
        ))
        self.assertTrue(saved['ok'])
        after = self.get('loans', id=loan)['rows'][0]
        self.assertEqual(after['returned_date'], today)
        self.assertEqual(after['return_notes'], '')
        self.assertEqual(after['unreturned'], 0)
        self.assertEqual(self.get('units', id=unit)['rows'][0]['unreturned'], 0)

    def test_assign_unreturned_then_unassign(self):
        contract, wearer = self._seed_cleaning()
        unit, loan = self._issue(contract, wearer, 'BC-CL', action='assign', ownership='顧客所有')
        row = self.get('loans', id=loan)['rows'][0]
        self.save(dict(entity='loan', action='mark_unreturned', id=loan, version=row['version']))
        marked = self.get('loans', id=loan)['rows'][0]
        self.assertIsNone(marked['returned_date'])
        self.assertEqual(marked['unreturned'], 1)
        today = date.today().isoformat()
        self.save(dict(
            entity='loan', action='unassign', id=loan, version=marked['version'],
            returned_date=today, return_notes='',
        ))
        after = self.get('loans', id=loan)['rows'][0]
        self.assertEqual(after['returned_date'], today)
        self.assertEqual(after['unreturned'], 0)
        self.assertEqual(self.get('units', id=unit)['rows'][0]['unreturned'], 0)

    def test_mark_unreturned_rejects_returned_and_warehouse(self):
        contract, wearer = self._seed_rental()
        unit, loan = self._issue(contract, wearer, 'BC-RET')
        row = self.get('loans', id=loan)['rows'][0]
        with self.assertRaises(PermissionError):
            self.save(dict(
                entity='loan', action='mark_unreturned', id=loan, version=row['version'],
            ), user=self.warehouse)
        self.save(dict(
            entity='loan', action='return', id=loan, version=row['version'],
            returned_date='2026-11-11',
        ))
        returned = self.get('loans', id=loan)['rows'][0]
        with self.assertRaises(ValueError):
            self.save(dict(
                entity='loan', action='mark_unreturned', id=loan, version=returned['version'],
            ))
        self.assertEqual(self.get('units', id=unit)['rows'][0]['unreturned'], 0)

    def test_leave_still_marks_wearer_units_unreturned(self):
        contract, wearer = self._seed_rental()
        unit_a, loan_a = self._issue(contract, wearer, 'BC-A')
        unit_b, loan_b = self._issue(contract, wearer, 'BC-B')
        wearer_row = self.get('wearers', id=wearer)['rows'][0]
        today = date.today().isoformat()
        result = r.wearer_leave(self.path, self.data, self.owner, dict(
            action='leave', customer_id=1, wearer_id=wearer,
            version=wearer_row['version'], left_date=today,
        ))
        self.assertEqual(result['status'], '退職')
        self.assertEqual(self.get('units', id=unit_a)['rows'][0]['unreturned'], 1)
        self.assertEqual(self.get('units', id=unit_b)['rows'][0]['unreturned'], 1)
        self.assertIsNone(self.get('loans', id=loan_a)['rows'][0]['returned_date'])
        self.assertIsNone(self.get('loans', id=loan_b)['rows'][0]['returned_date'])

    def test_direct_return_from_in_use_still_available_on_server(self):
        contract, wearer = self._seed_rental()
        unit, loan = self._issue(contract, wearer, 'BC-DIRECT')
        row = self.get('loans', id=loan)['rows'][0]
        self.save(dict(
            entity='loan', action='return', id=loan, version=row['version'],
            returned_date='2026-11-11',
        ))
        after = self.get('loans', id=loan)['rows'][0]
        self.assertEqual(after['returned_date'], '2026-11-11')
        self.assertEqual(self.get('units', id=unit)['rows'][0]['unreturned'], 0)

    def test_cache_version_and_confirm_markup(self):
        self.assertIn(f'/rental/app.js?v={APP_VERSION}', HTML)
        self.assertIn(f'/rental/style.css?v={STYLE_VERSION}', HTML)
        self.assertIn('id="loan-return-confirm"', HTML)
        self.assertIn('id="loan-return-confirm-yes"', HTML)
        self.assertIn('id="loan-return-confirm-no"', HTML)
        self.assertIn('>はい</button>', HTML)
        self.assertIn('>いいえ</button>', HTML)
        self.assertIn("action: 'mark_unreturned'", APP)
        self.assertIn('openLoanReturnConfirm', APP)
        self.assertNotIn("openEditor('loan', loan, loan.relation_type === '着用登録' ? 'unassign' : 'return')", APP)
        self.assertNotIn("openEditor('loan', detail.row, detail.row.relation_type === '着用登録' ? 'unassign' : 'return')", APP)
        self.assertIn('#loan-return-confirm', CSS)

    def test_barcode_return_steps_dom(self):
        _ensure_jsdom()
        result = subprocess.run(
            ['node', str(DOM_JS)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=90,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('ok', result.stdout)


if __name__ == '__main__':
    unittest.main()
