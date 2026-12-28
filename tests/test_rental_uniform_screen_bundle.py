"""ユニフォーム画面の返却順・操作列・所有区分非表示・異動記録（ダミーデータのみ）。"""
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
DOM_JS = ROOT / 'tests' / 'test_rental_uniform_screen_bundle_dom.js'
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


class UniformScreenBundleTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='ダミー顧客甲')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='')],
            sites=[
                dict(id='site-a', customer_id=1, name='本店'),
                dict(id='site-b', customer_id=1, name='札幌店'),
                dict(id='site-c', customer_id=1, name='旭川店'),
            ],
            presets=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body, user=None):
        return r.save(self.path, self.data, user or self.owner, body)

    def get(self, entity, **kwargs):
        return r.get(self.path, self.data, dict(entity=entity, customer_id=1, **kwargs))

    def seed(self, name='ダミー太郎', code='E1', site_id='site-a', notes=''):
        contract = self.save(dict(
            entity='contract', customer_id=1, name='夏契約', kind='個人レンタル',
            service_type='レンタル', start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=5)],
        ))['id']
        wearer = self.save(dict(
            entity='wearer', customer_id=1, employee_code=code, name=name,
            status='在籍', contract_ids=[contract], site_id=site_id, notes=notes,
        ))['id']
        return contract, wearer

    def issue(self, wearer, contract, barcode, issued='2026-11-01'):
        unit = self.save(dict(
            entity='unit', customer_id=1, barcode=barcode, customer_product_id=10,
            size='M', status='待機',
        ))['id']
        loan = self.save(dict(
            entity='loan', action='issue', unit_id=unit, wearer_id=wearer,
            contract_id=contract, issued_date=issued,
        ))['id']
        return unit, loan

    def test_assign_allows_unconfirmed_ownership_and_keeps_saved_value(self):
        contract = self.save(dict(
            entity='contract', customer_id=1, name='洗濯契約', kind='その他',
            service_type='クリーニングのみ', start_date='2026-01-01', active=True,
            lines=[dict(customer_product_id=10, quantity=2)],
        ))['id']
        wearer = self.save(dict(
            entity='wearer', customer_id=1, employee_code='E2', name='ダミー花子',
            status='在籍', contract_ids=[contract],
        ))['id']
        unit = self.save(dict(
            entity='unit', customer_id=1, barcode='BC-UNK', customer_product_id=10,
            size='M', status='待機',
        ))['id']
        self.assertEqual(self.get('units', id=unit)['rows'][0]['ownership'], '未確認')
        loan = self.save(dict(
            entity='loan', action='assign', unit_id=unit, wearer_id=wearer,
            contract_id=contract, issued_date='2026-11-01',
        ))['id']
        self.assertEqual(self.get('loans', id=loan)['rows'][0]['relation_type'], '着用登録')
        self.assertEqual(self.get('units', id=unit)['rows'][0]['ownership'], '未確認')
        row = self.get('units', id=unit)['rows'][0]
        self.save(dict(
            entity='unit', id=unit, customer_id=1, version=row['version'],
            barcode=row['barcode'], customer_product_id=10, size='M', status='待機',
            acquired_date=row.get('acquired_date') or '', notes='更新メモ',
        ))
        self.assertEqual(self.get('units', id=unit)['rows'][0]['ownership'], '未確認')
        self.assertEqual(self.get('units', id=unit)['rows'][0]['notes'], '更新メモ')

    def test_contract_save_without_ownership_keeps_stored_default(self):
        contract = self.save(dict(
            entity='contract', customer_id=1, name='夏契約', kind='個人レンタル',
            service_type='レンタル', start_date='2026-01-01', end_date='', active=True,
            default_ownership='顧客所有',
            lines=[dict(customer_product_id=10, quantity=1)],
        ))['id']
        row = self.get('contracts', id=contract)['rows'][0]
        self.assertEqual(row['default_ownership'], '顧客所有')
        self.save(dict(
            entity='contract', id=contract, customer_id=1, version=row['version'],
            name='夏契約改', kind='個人レンタル', service_type='レンタル',
            start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=1)],
        ))
        self.assertEqual(self.get('contracts', id=contract)['rows'][0]['default_ownership'], '顧客所有')

    def test_loan_detail_includes_wearer_notes_and_applied_transfers(self):
        contract, wearer = self.seed(notes='着用者の備考メモ')
        _contract_b, wearer_b = self.seed(name='ダミー花子', code='E2', site_id='site-b')
        unit, loan = self.issue(wearer, contract, 'BC-HIST')
        detail = self.get('loans', id=loan)['rows'][0]
        self.assertEqual(detail['wearer_notes'], '着用者の備考メモ')
        self.assertEqual(detail['transfer_records'], [])

        today = date.today().isoformat()
        wearer_row = self.get('wearers', id=wearer)['rows'][0]
        r.wearer_transfer(self.path, self.data, self.owner, dict(
            action='transfer', customer_id=1, wearer_id=wearer,
            version=wearer_row['version'], transfer_date=today, to_site_id='site-c',
        ))
        after_site = self.get('loans', id=loan)['rows'][0]['transfer_records']
        self.assertEqual(len(after_site), 1)
        self.assertEqual(after_site[0]['kind'], 'wearer')
        self.assertEqual(after_site[0]['from_site_name'], '本店')
        self.assertEqual(after_site[0]['to_site_name'], '旭川店')

        wearer_b_row = self.get('wearers', id=wearer_b)['rows'][0]
        self.assertEqual(wearer_b_row['site_id'], 'site-b')
        saved = r.unit_transfer(self.path, self.data, self.owner, dict(
            action='transfer', customer_id=1, barcode='BC-HIST',
            transfer_date=today, to_site_id='site-b', to_wearer_id=wearer_b, unit_id=unit,
        ))
        self.assertEqual(saved['status'], 'applied')
        after_unit = self.get('loans', id=loan)['rows'][0]['transfer_records']
        kinds = [row['kind'] for row in after_unit]
        self.assertIn('wearer', kinds)
        self.assertIn('unit', kinds)
        unit_row = next(row for row in after_unit if row['kind'] == 'unit')
        self.assertEqual(unit_row['from_wearer_name'], 'ダミー太郎')
        self.assertEqual(unit_row['to_wearer_name'], 'ダミー花子')
        self.assertEqual(unit_row['from_site_name'], '旭川店')
        self.assertEqual(unit_row['to_site_name'], '札幌店')

        future = date.today().replace(year=date.today().year + 1).isoformat()
        wearer_now = self.get('wearers', id=wearer_b)['rows'][0]
        scheduled = r.wearer_transfer(self.path, self.data, self.owner, dict(
            action='transfer', customer_id=1, wearer_id=wearer_b,
            version=wearer_now['version'], transfer_date=future, to_site_id='site-a',
        ))
        self.assertEqual(scheduled['status'], 'scheduled')
        still = self.get('loans', id=loan)['rows'][0]['transfer_records']
        self.assertEqual(len(still), len(after_unit))

        r.unit_transfer(self.path, self.data, self.owner, dict(
            action='cancel', transfer_id=saved['id'],
        ))
        after_cancel = self.get('loans', id=loan)['rows'][0]['transfer_records']
        self.assertTrue(all(row['kind'] != 'unit' for row in after_cancel))

    def test_cache_version_and_source_hooks(self):
        self.assertIn(f'/rental/app.js?v={APP_VERSION}', HTML)
        self.assertIn(f'/rental/style.css?v={STYLE_VERSION}', HTML)
        self.assertNotIn('所有区分', APP)
        self.assertNotIn('所有区分', HTML)
        self.assertNotIn('登録時の情報', APP)
        self.assertNotIn('返却メモ', APP.split("if (entity === 'loans')")[1].split("if (['units', 'wearers']")[0])
        self.assertIn("['備考', r.wearer_notes || '']", APP)
        self.assertIn('異動の記録', APP)
        self.assertIn('data-roster-ops=', APP)
        self.assertIn('roster-ops-menu', APP)
        self.assertIn('.roster-ops-menu{position:fixed', CSS)
        self.assertIn("action: 'mark_unreturned'", APP)

    def test_uniform_screen_bundle_dom(self):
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
