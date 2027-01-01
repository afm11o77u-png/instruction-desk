"""サイズ表からのバーコード一括発行（ダミーデータ・ダミー利用者のみ）。"""
from __future__ import annotations

import io
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import size_sheet_barcode_issue as batch
import size_sheets
from rental_management import service as rental


def _user(role, uid=1, manage=0):
    return {
        'id': uid,
        'login': f'{role}@example.test',
        'name': f'{role}ダミー',
        'role': role,
        'must_change': 0,
        'active': 1,
        'manage': manage,
        'overview': 0,
    }


def _handler(role, uid=1, manage=0):
    return SimpleNamespace(user=_user(role, uid, manage), path='/api/size-sheet-barcode')


class SizeSheetSiteAndBatchIssueTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.desk = sqlite3.connect(':memory:')
        self.desk.row_factory = sqlite3.Row
        size_sheets.schema(self.desk)
        self.rental_path = Path(self.temp.name) / 'rental.sqlite3'
        rental.initialize(self.rental_path)
        self.owner = _handler('owner', 1)
        self.catalog = dict(
            customers=[dict(id=1, name='ダミー商事'), dict(id=2, name='別会社')],
            products=[
                dict(id=1, code='A01', name='胸当て', color='白', sizes=['M', 'L']),
                dict(id=2, code='A02', name='白衣', color='白', sizes=['S', 'M']),
                dict(id=3, code='A03', name='帽子', color='白', sizes=['F']),
            ],
            handles=[
                dict(id=10, customer_id=1, product_id=1, embroidery=''),
                dict(id=11, customer_id=1, product_id=2, embroidery=''),
                dict(id=12, customer_id=1, product_id=3, embroidery=''),
            ],
            sites=[dict(id='site-a', customer_id=1, name='本社', kind='site')],
            presets=[],
            department_orders={1: dict(all=['営業'], sites={'site-a': ['営業']})},
            productDisplay={},
        )

    def tearDown(self):
        self.desk.close()
        self.temp.cleanup()

    def _save_sheet(self, **kwargs):
        payload = {
            'title': '初回サイズ表',
            'customer': 'ダミー商事',
            'site': '本社',
            'products': ['胸当て', '白衣', '帽子'],
            'rows': [
                {
                    'customer': 'ダミー商事',
                    'department': '営業',
                    'managementNo': '001',
                    'name': '山田 太郎',
                    'employeeCode': 'E01',
                    'items': ['M', 'S', 'F'],
                    'qtys': ['3', '3', '3'],
                    'note': '',
                },
                {
                    'customer': 'ダミー商事',
                    'department': '営業',
                    'managementNo': '002',
                    'name': '佐藤花子',
                    'employeeCode': 'E02',
                    'items': ['L', 'M', 'F'],
                    'qtys': ['1', '1', '1'],
                    'note': '',
                },
            ],
        }
        payload.update(kwargs)
        code, saved = size_sheets.save_sheet(self.owner, self.desk, payload)
        self.assertEqual(code, 200, saved)
        return saved

    def _seed_contract(self):
        rental.save(self.rental_path, self.catalog, self.owner.user, dict(
            entity='contract', customer_id=1, name='通常', kind='個人レンタル',
            service_type='レンタル', start_date='2026-01-01', end_date='', active=True,
            lines=[
                dict(customer_product_id=10, quantity=3),
                dict(customer_product_id=11, quantity=3),
                dict(customer_product_id=12, quantity=3),
            ],
        ))

    def test_site_migration_keeps_existing_rows_and_excel_header(self):
        old = sqlite3.connect(':memory:')
        old.row_factory = sqlite3.Row
        old.execute(
            '''CREATE TABLE size_sheets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                customer TEXT NOT NULL DEFAULT '',
                products_json TEXT NOT NULL DEFAULT '[]',
                rows_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT '',
                updated_by TEXT NOT NULL DEFAULT ''
            )'''
        )
        old.execute(
            'INSERT INTO size_sheets(title, customer, products_json, rows_json) VALUES(?,?,?,?)',
            ('旧シート', 'ダミー商事', '["上着"]', '[{"name":"山田","items":["M"],"qtys":["1"]}]'),
        )
        size_sheets.schema(old)
        cols = {row[1] for row in old.execute('PRAGMA table_info(size_sheets)')}
        self.assertIn('site', cols)
        row = old.execute('SELECT site, rows_json FROM size_sheets WHERE id=1').fetchone()
        self.assertEqual(row['site'], '')
        self.assertIn('rowId', row['rows_json'])
        old.close()

        saved = self._save_sheet()
        self.assertEqual(saved['site'], '本社')
        exported = size_sheets.export_xlsx(self.owner, None, {
            'title': saved['title'],
            'customer': saved['customer'],
            'site': saved['site'],
            'products': saved['products'],
            'rows': saved['rows'],
        })
        self.assertEqual(exported[0], 200)
        ws = load_workbook(io.BytesIO(exported[1])).active
        self.assertIn('拠点：本社', str(ws.cell(1, 1).value))
        self.assertIn('顧客：ダミー商事', str(ws.cell(1, 1).value))

        code, body = size_sheets.save_sheet(self.owner, self.desk, {
            'id': saved['id'],
            'title': saved['title'],
            'customer': saved['customer'],
            'site': '工場',
            'products': saved['products'],
            'rows': saved['rows'],
        })
        self.assertEqual(code, 200, body)
        logs = size_sheets.list_logs(self.owner, self.desk, saved['id'])[1]['logs']
        places = [item['place'] for item in logs[0]['changes']]
        self.assertIn('拠点', places)

    def test_person_match_ignores_blank_and_normalizes(self):
        sheet = {'managementNo': '００１', 'name': '山田　太郎', 'employeeCode': '', 'department': '営業'}
        wearer = {'employee_code': '001', 'name': '山田太郎', 'staff_code': 'E99', 'department': '営業'}
        self.assertTrue(batch.person_fields_match(sheet, wearer))
        self.assertFalse(batch.person_fields_match(
            {'managementNo': '', 'name': '', 'employeeCode': '', 'department': ''},
            wearer,
        ))
        self.assertFalse(batch.person_fields_match(
            {'managementNo': '001', 'name': '別人', 'employeeCode': '', 'department': ''},
            wearer,
        ))

    def test_expand_counts_one_barcode_per_piece(self):
        items, bad = batch.expand_row_items(
            ['胸当て', '白衣', '帽子'],
            {'items': ['M', 'S', 'F'], 'qtys': ['3', '3', '3']},
        )
        self.assertEqual(bad, [])
        self.assertEqual(sum(item['qty'] for item in items), 9)

    def test_partial_issue_resume_and_duplicate_reject(self):
        self._seed_contract()
        saved = self._save_sheet()
        first_id = saved['rows'][0]['rowId']
        second_id = saved['rows'][1]['rowId']
        payload = {'sheet_id': saved['id'], 'count': 1}
        code, result = batch.issue_next(self.owner, self.desk, self.rental_path, self.catalog, payload)
        self.assertEqual(code, 200, result)
        self.assertEqual(result['issuedPeople'], 1)
        self.assertEqual(result['issuedBarcodes'], 9)
        self.assertEqual(result['succeeded'][0]['rowId'], first_id)

        code, preview = batch.preview(self.owner, self.desk, self.rental_path, self.catalog, {'sheet_id': saved['id']})
        self.assertEqual(code, 200, preview)
        self.assertTrue(preview['rows'][0]['issued'])
        self.assertFalse(preview['rows'][1]['issued'])

        code, again = batch.issue_next(self.owner, self.desk, self.rental_path, self.catalog, payload)
        self.assertEqual(code, 200, again)
        self.assertEqual(again['succeeded'][0]['rowId'], second_id)
        self.assertEqual(again['issuedBarcodes'], 3)

        with rental.connection(self.rental_path) as rc:
            with self.assertRaises(ValueError):
                batch._claim_row(rc, saved['id'], first_id, 'dup')

        edited = dict(saved)
        edited['rows'] = [dict(saved['rows'][0], name='山田太郎編集'), saved['rows'][1]]
        code, updated = size_sheets.save_sheet(self.owner, self.desk, {
            'id': saved['id'],
            'title': saved['title'],
            'customer': saved['customer'],
            'site': saved['site'],
            'products': saved['products'],
            'rows': edited['rows'],
        })
        self.assertEqual(code, 200, updated)
        self.assertEqual(updated['rows'][0]['rowId'], first_id)
        code, preview = batch.preview(self.owner, self.desk, self.rental_path, self.catalog, {'sheet_id': saved['id']})
        self.assertTrue(preview['rows'][0]['issued'])
        self.assertTrue(preview['rows'][1]['issued'])

    def test_failed_person_rolls_back_and_reports_progress(self):
        self._seed_contract()
        saved = self._save_sheet(rows=[
            {
                'department': '営業', 'managementNo': '001', 'name': '山田太郎',
                'employeeCode': 'E01', 'items': ['M', 'S', 'F'], 'qtys': ['1', '1', '1'],
            },
            {
                'department': '営業', 'managementNo': '002', 'name': '佐藤花子',
                'employeeCode': 'E02', 'items': ['ZZ', 'M', 'F'], 'qtys': ['1', '1', '1'],
            },
        ])
        code, result = batch.issue_next(
            self.owner, self.desk, self.rental_path, self.catalog,
            {'sheet_id': saved['id'], 'count': 2},
        )
        self.assertEqual(code, 200, result)
        self.assertEqual(result['issuedPeople'], 1)
        self.assertIsNotNone(result['failed'])
        with rental.connection(self.rental_path) as rc:
            wearers = rc.execute('SELECT count(*) FROM wearers').fetchone()[0]
            units = rc.execute('SELECT count(*) FROM units').fetchone()[0]
        self.assertEqual(wearers, 1)
        self.assertEqual(units, 3)

    def test_permissions(self):
        saved = self._save_sheet()
        floor2 = _handler('floor2', 22)
        sales = _handler('sales', 11)
        warehouse = _handler('warehouse', 33)
        self.assertEqual(batch.list_sheets(floor2, self.desk)[0], 403)
        self.assertEqual(batch.list_sheets(warehouse, self.desk)[0], 403)
        self.assertEqual(batch.list_sheets(sales, self.desk)[0], 200)
        self.assertEqual(batch.list_sheets(self.owner, self.desk)[0], 200)
        code, body = batch.preview(floor2, self.desk, self.rental_path, self.catalog, {'sheet_id': saved['id']})
        self.assertEqual(code, 403)
        code, body = batch.issue_next(sales, self.desk, self.rental_path, self.catalog, {'sheet_id': saved['id'], 'count': 1})
        self.assertIn(code, (200, 400))


if __name__ == '__main__':
    unittest.main()
