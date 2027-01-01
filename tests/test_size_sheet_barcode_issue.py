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
        size_sheets.migrate_row_ids(old)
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
        code, preview = batch.preview(self.owner, self.desk, self.rental_path, self.catalog, {'sheet_id': saved['id']})
        self.assertEqual(code, 200, preview)
        payload = {
            'sheet_id': saved['id'],
            'row_ids': [first_id],
            'fingerprints': {first_id: preview['rows'][0]['fingerprint']},
        }
        code, result = batch.issue_next(self.owner, self.desk, self.rental_path, self.catalog, payload)
        self.assertEqual(code, 200, result)
        self.assertEqual(result['issuedPeople'], 1)
        self.assertEqual(result['issuedBarcodes'], 9)
        self.assertEqual(result['succeeded'][0]['rowId'], first_id)

        code, preview = batch.preview(self.owner, self.desk, self.rental_path, self.catalog, {'sheet_id': saved['id']})
        self.assertEqual(code, 200, preview)
        self.assertTrue(preview['rows'][0]['issued'])
        self.assertFalse(preview['rows'][1]['issued'])

        payload = {
            'sheet_id': saved['id'],
            'row_ids': [second_id],
            'fingerprints': {second_id: preview['rows'][1]['fingerprint']},
        }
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
        self.assertTrue(preview['rows'][0]['contentChanged'])
        self.assertEqual(preview['rows'][0]['status'], '発行済みの後で内容が変わった')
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
        code, preview = batch.preview(self.owner, self.desk, self.rental_path, self.catalog, {'sheet_id': saved['id']})
        self.assertEqual(code, 200, preview)
        code, result = batch.issue_next(
            self.owner, self.desk, self.rental_path, self.catalog,
            {
                'sheet_id': saved['id'],
                'row_ids': [preview['rows'][0]['rowId'], preview['rows'][1]['rowId']],
                'fingerprints': {r['rowId']: r['fingerprint'] for r in preview['rows']},
            },
        )
        self.assertEqual(code, 200, result)
        self.assertEqual(result['issuedPeople'], 1)
        self.assertTrue(result['skipped'])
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
        self.assertEqual(batch.list_sheets(sales, self.desk, self.catalog)[0], 200)
        self.assertEqual(batch.list_sheets(self.owner, self.desk, self.catalog)[0], 200)
        code, body = batch.preview(floor2, self.desk, self.rental_path, self.catalog, {'sheet_id': saved['id']})
        self.assertEqual(code, 403)
        code, preview = batch.preview(sales, self.desk, self.rental_path, self.catalog, {'sheet_id': saved['id']})
        self.assertEqual(code, 200, preview)
        code, body = batch.issue_next(
            sales, self.desk, self.rental_path, self.catalog,
            {'sheet_id': saved['id'], 'row_ids': [preview['rows'][0]['rowId']]},
        )
        self.assertIn(code, (200, 400))

    def test_sales_cannot_see_unassigned_customer_sheet(self):
        saved = self._save_sheet(customer='別会社', rows=[{
            'customer': '別会社', 'department': '営業', 'managementNo': '009',
            'name': '担当外', 'employeeCode': 'E09', 'items': ['M', 'S', 'F'], 'qtys': ['1', '1', '1'],
        }])
        sales = _handler('sales', 11)
        limited = dict(self.catalog)
        limited['customers'] = [dict(id=1, name='ダミー商事')]
        code, body = batch.list_sheets(sales, self.desk, limited)
        self.assertEqual(code, 200)
        self.assertFalse(any(item['id'] == saved['id'] for item in body['sheets']))
        code, preview = batch.preview(sales, self.desk, self.rental_path, limited, {'sheet_id': saved['id']})
        self.assertEqual(code, 403)
        self.assertNotIn('担当外', str(preview))

    def test_partial_match_requires_choice(self):
        self._seed_contract()
        rental.save(self.rental_path, self.catalog, self.owner.user, dict(
            entity='wearer', customer_id=1, employee_code='001', name='山田 太郎',
            status='在籍', contract_ids=[], site_id='site-a', department='',
            staff_code='E01',
        ))
        saved = self._save_sheet()
        code, preview = batch.preview(self.owner, self.desk, self.rental_path, self.catalog, {'sheet_id': saved['id']})
        self.assertEqual(code, 200, preview)
        row = preview['rows'][0]
        self.assertTrue(row['needsPersonChoice'])
        self.assertTrue(row['candidates'])
        self.assertIn('siteName', row['candidates'][0])
        code, result = batch.issue_next(
            self.owner, self.desk, self.rental_path, self.catalog,
            {'sheet_id': saved['id'], 'row_ids': [row['rowId']], 'fingerprints': {row['rowId']: row['fingerprint']}},
        )
        self.assertEqual(code, 200, result)
        self.assertEqual(result['issuedPeople'], 0)
        self.assertTrue(result['skipped'])

    def test_issue_only_confirmed_rows_and_skip_blocked(self):
        self._seed_contract()
        saved = self._save_sheet(rows=[
            {
                'department': '営業', 'managementNo': '001', 'name': '',
                'employeeCode': 'E01', 'items': ['M', 'S', 'F'], 'qtys': ['1', '1', '1'],
            },
            {
                'department': '営業', 'managementNo': '002', 'name': '佐藤花子',
                'employeeCode': 'E02', 'items': ['L', 'M', 'F'], 'qtys': ['1', '1', '1'],
            },
        ])
        code, preview = batch.preview(self.owner, self.desk, self.rental_path, self.catalog, {'sheet_id': saved['id']})
        self.assertEqual(code, 200, preview)
        first, second = preview['rows']
        self.assertFalse(first['canIssue'])
        self.assertTrue(second['canIssue'])
        code, result = batch.issue_next(
            self.owner, self.desk, self.rental_path, self.catalog,
            {
                'sheet_id': saved['id'],
                'row_ids': [first['rowId'], second['rowId']],
                'fingerprints': {first['rowId']: first['fingerprint'], second['rowId']: second['fingerprint']},
            },
        )
        self.assertEqual(code, 200, result)
        self.assertEqual(result['issuedPeople'], 1)
        self.assertEqual(result['succeeded'][0]['rowId'], second['rowId'])
        self.assertTrue(any(item['rowId'] == first['rowId'] for item in result['skipped']))

    def test_owner_sees_blank_and_unmatched_customer_sheets(self):
        blank = self._save_sheet(title='顧客なし', customer='', rows=[{
            'customer': '', 'department': '営業', 'managementNo': '010',
            'name': '空顧客', 'employeeCode': 'E10', 'items': ['M', 'S', 'F'], 'qtys': ['1', '1', '1'],
        }])
        unmatched = self._save_sheet(title='未登録顧客', customer='未登録商事', rows=[{
            'customer': '未登録商事', 'department': '営業', 'managementNo': '011',
            'name': '未登録', 'employeeCode': 'E11', 'items': ['M', 'S', 'F'], 'qtys': ['1', '1', '1'],
        }])
        code, body = batch.list_sheets(self.owner, self.desk, self.catalog)
        self.assertEqual(code, 200, body)
        ids = {item['id'] for item in body['sheets']}
        self.assertIn(blank['id'], ids)
        self.assertIn(unmatched['id'], ids)
        code, preview = batch.preview(self.owner, self.desk, self.rental_path, self.catalog, {'sheet_id': blank['id']})
        self.assertEqual(code, 200, preview)
        self.assertTrue(preview['customers'])

    def test_sales_excludes_unassigned_row_customer(self):
        saved = self._save_sheet(rows=[
            {
                'customer': 'ダミー商事', 'department': '営業', 'managementNo': '001',
                'name': '山田 太郎', 'employeeCode': 'E01', 'items': ['M', 'S', 'F'], 'qtys': ['1', '1', '1'],
            },
            {
                'customer': '別会社', 'department': '営業', 'managementNo': '099',
                'name': '担当外行', 'employeeCode': 'E99', 'items': ['M', 'S', 'F'], 'qtys': ['1', '1', '1'],
            },
        ])
        sales = _handler('sales', 11)
        limited = dict(self.catalog)
        limited['customers'] = [dict(id=1, name='ダミー商事')]
        code, preview = batch.preview(sales, self.desk, self.rental_path, limited, {'sheet_id': saved['id']})
        self.assertEqual(code, 200, preview)
        names = [row['name'] for row in preview['rows']]
        self.assertIn('山田 太郎', names)
        self.assertNotIn('担当外行', names)

    def test_duplicate_uses_resolved_product_and_wearer_id(self):
        self._seed_contract()
        with rental.connection(self.rental_path) as rc:
            contract_id = rc.execute('SELECT id FROM contracts ORDER BY id').fetchone()[0]
        rental.save(self.rental_path, self.catalog, self.owner.user, dict(
            entity='wearer', customer_id=1, employee_code='001', name='山田 太郎',
            status='在籍', contract_ids=[contract_id], site_id='site-a', department='営業',
            staff_code='E01',
        ))
        first = self._save_sheet(title='一枚目', rows=[{
            'customer': 'ダミー商事', 'department': '営業', 'managementNo': '001',
            'name': '山田 太郎', 'employeeCode': 'E01', 'items': ['M', '', ''], 'qtys': ['1', '', ''],
        }])
        code, preview = batch.preview(self.owner, self.desk, self.rental_path, self.catalog, {'sheet_id': first['id']})
        self.assertEqual(code, 200, preview)
        row = preview['rows'][0]
        self.assertEqual(row['wearerKind'], 'existing')
        code, result = batch.issue_next(
            self.owner, self.desk, self.rental_path, self.catalog,
            {'sheet_id': first['id'], 'row_ids': [row['rowId']], 'fingerprints': {row['rowId']: row['fingerprint']}},
        )
        self.assertEqual(code, 200, result)
        self.assertEqual(result['issuedPeople'], 1)
        second = self._save_sheet(title='二枚目', products=['胸当て別名', '白衣', '帽子'], rows=[{
            'customer': 'ダミー商事', 'department': '', 'managementNo': '001',
            'name': '山田 太郎', 'employeeCode': 'E01', 'items': ['M', '', ''], 'qtys': ['1', '', ''],
        }])
        mapped = dict(self.catalog)
        mapped['handles'] = [dict(h) for h in self.catalog['handles']]
        code, preview = batch.preview(
            self.owner, self.desk, self.rental_path, mapped,
            {'sheet_id': second['id'], 'product_maps': {'胸当て別名': 10}},
        )
        self.assertEqual(code, 200, preview)
        self.assertTrue(preview['rows'][0]['duplicateWarning'])

    def test_same_batch_duplicate_detected(self):
        self._seed_contract()
        rental.save(self.rental_path, self.catalog, self.owner.user, dict(
            entity='wearer', customer_id=1, employee_code='001', name='山田 太郎',
            status='在籍', contract_ids=[], site_id='site-a', department='営業',
            staff_code='E01',
        ))
        saved = self._save_sheet(rows=[
            {
                'customer': 'ダミー商事', 'department': '営業', 'managementNo': '001',
                'name': '山田 太郎', 'employeeCode': 'E01', 'items': ['M', '', ''], 'qtys': ['1', '', ''],
            },
            {
                'customer': 'ダミー商事', 'department': '営業', 'managementNo': '001',
                'name': '山田 太郎', 'employeeCode': 'E01', 'items': ['M', '', ''], 'qtys': ['1', '', ''],
            },
        ])
        code, preview = batch.preview(self.owner, self.desk, self.rental_path, self.catalog, {'sheet_id': saved['id']})
        self.assertEqual(code, 200, preview)
        self.assertFalse(preview['rows'][0]['duplicateWarning'])
        self.assertTrue(preview['rows'][1]['duplicateWarning'])

    def test_reissue_keeps_history_and_only_changed_items(self):
        self._seed_contract()
        saved = self._save_sheet(rows=[{
            'customer': 'ダミー商事', 'department': '営業', 'managementNo': '001',
            'name': '山田 太郎', 'employeeCode': 'E01', 'items': ['M', '', ''], 'qtys': ['1', '', ''],
        }])
        code, preview = batch.preview(self.owner, self.desk, self.rental_path, self.catalog, {'sheet_id': saved['id']})
        row = preview['rows'][0]
        code, result = batch.issue_next(
            self.owner, self.desk, self.rental_path, self.catalog,
            {'sheet_id': saved['id'], 'row_ids': [row['rowId']], 'fingerprints': {row['rowId']: row['fingerprint']}},
        )
        self.assertEqual(result['issuedBarcodes'], 1)
        changed_rows = [dict(item) for item in saved['rows']]
        changed_rows[0]['items'] = ['M', 'S', '']
        changed_rows[0]['qtys'] = ['1', '1', '']
        code, saved = size_sheets.save_sheet(self.owner, self.desk, {
            'id': saved['id'], 'title': saved['title'], 'customer': saved['customer'],
            'site': saved['site'], 'products': saved['products'], 'rows': changed_rows,
        })
        self.assertEqual(code, 200, saved)
        code, preview = batch.preview(self.owner, self.desk, self.rental_path, self.catalog, {'sheet_id': saved['id']})
        row = preview['rows'][0]
        self.assertTrue(row['contentChanged'])
        code, result = batch.issue_next(
            self.owner, self.desk, self.rental_path, self.catalog,
            {
                'sheet_id': saved['id'],
                'row_ids': [row['rowId']],
                'fingerprints': {row['rowId']: row['fingerprint']},
                'reissue_row_ids': [row['rowId']],
            },
        )
        self.assertEqual(code, 200, result)
        self.assertEqual(result['issuedBarcodes'], 1)
        with rental.connection(self.rental_path) as rc:
            events = rc.execute('SELECT COUNT(*) FROM size_sheet_barcode_issue_events').fetchone()[0]
            units = rc.execute('SELECT COUNT(*) FROM units').fetchone()[0]
        self.assertEqual(events, 2)
        self.assertEqual(units, 2)

    def test_issue_validates_all_rows_before_writing(self):
        self._seed_contract()
        saved = self._save_sheet()
        code, preview = batch.preview(self.owner, self.desk, self.rental_path, self.catalog, {'sheet_id': saved['id']})
        first, second = preview['rows']
        code, result = batch.issue_next(
            self.owner, self.desk, self.rental_path, self.catalog,
            {
                'sheet_id': saved['id'],
                'row_ids': [first['rowId'], second['rowId']],
                'fingerprints': {first['rowId']: first['fingerprint'], second['rowId']: 'changed'},
            },
        )
        self.assertEqual(code, 409, result)
        with rental.connection(self.rental_path) as rc:
            units = rc.execute('SELECT COUNT(*) FROM units').fetchone()[0]
        self.assertEqual(units, 0)

    def test_preview_does_not_write_row_ids(self):
        saved = self._save_sheet()
        raw = self.desk.execute('SELECT rows_json FROM size_sheets WHERE id=?', (saved['id'],)).fetchone()[0]
        rows = size_sheets._parse_json(raw, [])
        for item in rows:
            item.pop('rowId', None)
        self.desk.execute(
            'UPDATE size_sheets SET rows_json=? WHERE id=?',
            (__import__('json').dumps(rows, ensure_ascii=False), saved['id']),
        )
        before = self.desk.execute('SELECT rows_json FROM size_sheets WHERE id=?', (saved['id'],)).fetchone()[0]
        code, preview = batch.preview(self.owner, self.desk, self.rental_path, self.catalog, {'sheet_id': saved['id']})
        self.assertEqual(code, 200, preview)
        after = self.desk.execute('SELECT rows_json FROM size_sheets WHERE id=?', (saved['id'],)).fetchone()[0]
        self.assertEqual(before, after)
        self.assertTrue(preview['rows'][0]['rowId'].startswith('legacy-'))

    def test_row_id_migration_raises_non_lock_errors(self):
        conn = sqlite3.connect(':memory:')
        conn.row_factory = sqlite3.Row
        size_sheets.schema(conn)

        class Boom:
            def __init__(self, inner):
                self._inner = inner

            def execute(self, sql, *args, **kwargs):
                if str(sql).startswith('BEGIN IMMEDIATE'):
                    raise sqlite3.OperationalError('disk I/O error')
                return self._inner.execute(sql, *args, **kwargs)

            def __getattr__(self, name):
                return getattr(self._inner, name)

        with self.assertRaises(sqlite3.OperationalError):
            size_sheets.migrate_row_ids(Boom(conn))
        conn.close()

    def test_reissue_rewritten_person_creates_new_wearer(self):
        self._seed_contract()
        saved = self._save_sheet(rows=[{
            'customer': 'ダミー商事', 'department': '営業', 'managementNo': '001',
            'name': '山田 太郎', 'employeeCode': 'E01', 'items': ['M', '', ''], 'qtys': ['1', '', ''],
        }])
        code, preview = batch.preview(self.owner, self.desk, self.rental_path, self.catalog, {'sheet_id': saved['id']})
        row = preview['rows'][0]
        code, result = batch.issue_next(
            self.owner, self.desk, self.rental_path, self.catalog,
            {'sheet_id': saved['id'], 'row_ids': [row['rowId']], 'fingerprints': {row['rowId']: row['fingerprint']}},
        )
        self.assertEqual(result['issuedPeople'], 1)
        changed_rows = [dict(item) for item in saved['rows']]
        changed_rows[0]['name'] = '佐藤花子'
        changed_rows[0]['managementNo'] = '099'
        changed_rows[0]['employeeCode'] = 'E99'
        code, saved = size_sheets.save_sheet(self.owner, self.desk, {
            'id': saved['id'], 'title': saved['title'], 'customer': saved['customer'],
            'site': saved['site'], 'products': saved['products'], 'rows': changed_rows,
        })
        self.assertEqual(code, 200, saved)
        code, preview = batch.preview(self.owner, self.desk, self.rental_path, self.catalog, {'sheet_id': saved['id']})
        row = preview['rows'][0]
        self.assertEqual(row['wearerKind'], 'new')
        self.assertTrue(row['contentChanged'])
        code, result = batch.issue_next(
            self.owner, self.desk, self.rental_path, self.catalog,
            {
                'sheet_id': saved['id'],
                'row_ids': [row['rowId']],
                'fingerprints': {row['rowId']: row['fingerprint']},
                'reissue_row_ids': [row['rowId']],
            },
        )
        self.assertEqual(code, 200, result)
        self.assertEqual(result['issuedPeople'], 1)
        with rental.connection(self.rental_path) as rc:
            names = [r[0] for r in rc.execute('SELECT name FROM wearers ORDER BY id')]
            wearer_ids = [r[0] for r in rc.execute('SELECT DISTINCT wearer_id FROM loans ORDER BY wearer_id')]
        self.assertEqual(names, ['山田 太郎', '佐藤花子'])
        self.assertEqual(len(wearer_ids), 2)
        self.assertEqual(row['reissueBarcodeCount'], 1)

    def test_reissue_new_choice_does_not_reuse_previous_wearer(self):
        self._seed_contract()
        saved = self._save_sheet(rows=[{
            'customer': 'ダミー商事', 'department': '', 'managementNo': '',
            'name': '山田 太郎', 'employeeCode': 'E01', 'items': ['M', '', ''], 'qtys': ['1', '', ''],
        }])
        code, preview = batch.preview(self.owner, self.desk, self.rental_path, self.catalog, {'sheet_id': saved['id']})
        row = preview['rows'][0]
        code, result = batch.issue_next(
            self.owner, self.desk, self.rental_path, self.catalog,
            {'sheet_id': saved['id'], 'row_ids': [row['rowId']], 'fingerprints': {row['rowId']: row['fingerprint']}},
        )
        self.assertEqual(result['issuedPeople'], 1)
        changed_rows = [dict(item) for item in saved['rows']]
        changed_rows[0]['department'] = '営業'
        changed_rows[0]['qtys'] = ['2', '', '']
        code, saved = size_sheets.save_sheet(self.owner, self.desk, {
            'id': saved['id'], 'title': saved['title'], 'customer': saved['customer'],
            'site': saved['site'], 'products': saved['products'], 'rows': changed_rows,
        })
        self.assertEqual(code, 200, saved)
        code, preview = batch.preview(self.owner, self.desk, self.rental_path, self.catalog, {'sheet_id': saved['id']})
        row = preview['rows'][0]
        self.assertTrue(row['needsPersonChoice'])
        self.assertTrue(row['contentChanged'])
        code, result = batch.issue_next(
            self.owner, self.desk, self.rental_path, self.catalog,
            {
                'sheet_id': saved['id'],
                'row_ids': [row['rowId']],
                'fingerprints': {row['rowId']: row['fingerprint']},
                'reissue_row_ids': [row['rowId']],
                'person_choices': {row['rowId']: 'new'},
            },
        )
        self.assertEqual(code, 200, result)
        self.assertEqual(result['issuedPeople'], 1)
        with rental.connection(self.rental_path) as rc:
            wearers = list(rc.execute('SELECT id, department FROM wearers ORDER BY id'))
            loans = list(rc.execute('SELECT wearer_id FROM loans ORDER BY id'))
        self.assertEqual(len(wearers), 2)
        self.assertEqual(wearers[1]['department'], '営業')
        self.assertEqual(loans[0]['wearer_id'], wearers[0]['id'])
        self.assertTrue(all(loan['wearer_id'] == wearers[1]['id'] for loan in loans[1:]))
        self.assertEqual(sum(1 for loan in loans if loan['wearer_id'] == wearers[0]['id']), 1)
        self.assertGreater(len(loans), 1)

    def test_same_batch_department_blank_rechecks_after_bind(self):
        self._seed_contract()
        saved = self._save_sheet(rows=[
            {
                'customer': 'ダミー商事', 'department': '営業', 'managementNo': '001',
                'name': '山田 太郎', 'employeeCode': 'E01', 'items': ['M', '', ''], 'qtys': ['1', '', ''],
            },
            {
                'customer': 'ダミー商事', 'department': '', 'managementNo': '001',
                'name': '山田 太郎', 'employeeCode': 'E01', 'items': ['M', '', ''], 'qtys': ['1', '', ''],
            },
        ])
        code, preview = batch.preview(self.owner, self.desk, self.rental_path, self.catalog, {'sheet_id': saved['id']})
        self.assertEqual(code, 200, preview)
        first, second = preview['rows']
        self.assertEqual(first['wearerKind'], 'new')
        self.assertEqual(second['wearerKind'], 'new')
        code, result = batch.issue_next(
            self.owner, self.desk, self.rental_path, self.catalog,
            {
                'sheet_id': saved['id'],
                'row_ids': [first['rowId'], second['rowId']],
                'fingerprints': {first['rowId']: first['fingerprint'], second['rowId']: second['fingerprint']},
            },
        )
        self.assertEqual(code, 200, result)
        self.assertEqual(result['issuedPeople'], 1)
        self.assertTrue(result['skipped'])
        with rental.connection(self.rental_path) as rc:
            wearers = rc.execute('SELECT COUNT(*) FROM wearers').fetchone()[0]
            units = rc.execute('SELECT COUNT(*) FROM units').fetchone()[0]
        self.assertEqual(wearers, 1)
        self.assertEqual(units, 1)

    def test_reissue_preview_reports_added_barcode_count(self):
        self._seed_contract()
        saved = self._save_sheet(rows=[{
            'customer': 'ダミー商事', 'department': '営業', 'managementNo': '001',
            'name': '山田 太郎', 'employeeCode': 'E01', 'items': ['M', '', ''], 'qtys': ['1', '', ''],
        }])
        code, preview = batch.preview(self.owner, self.desk, self.rental_path, self.catalog, {'sheet_id': saved['id']})
        row = preview['rows'][0]
        batch.issue_next(
            self.owner, self.desk, self.rental_path, self.catalog,
            {'sheet_id': saved['id'], 'row_ids': [row['rowId']], 'fingerprints': {row['rowId']: row['fingerprint']}},
        )
        changed_rows = [dict(item) for item in saved['rows']]
        changed_rows[0]['items'] = ['M', 'S', '']
        changed_rows[0]['qtys'] = ['1', '1', '']
        size_sheets.save_sheet(self.owner, self.desk, {
            'id': saved['id'], 'title': saved['title'], 'customer': saved['customer'],
            'site': saved['site'], 'products': saved['products'], 'rows': changed_rows,
        })
        code, preview = batch.preview(self.owner, self.desk, self.rental_path, self.catalog, {'sheet_id': saved['id']})
        row = preview['rows'][0]
        self.assertEqual(row['barcodeCount'], 2)
        self.assertEqual(row['reissueBarcodeCount'], 1)

    def test_sheets_api_returns_403_on_catalog_permission_error(self):
        source = (ROOT / 'server.py').read_text()
        start = source.index("if path == '/api/size-sheet-barcode/sheets':")
        chunk = source[start:start + 900]
        self.assertIn('rental_management.catalog', chunk)
        self.assertIn('except PermissionError', chunk)
        self.assertIn('403', chunk)
        floor2 = _user('floor2', 22)
        with self.assertRaises(PermissionError):
            rental.catalog(self.desk, Path(self.temp.name) / 'missing-stock.sqlite3', floor2)

    def test_list_sheets_accepts_sqlite_row_user(self):
        conn = sqlite3.connect(':memory:')
        conn.row_factory = sqlite3.Row
        conn.execute('CREATE TABLE users(id INTEGER, role TEXT, manage INTEGER, must_change INTEGER, overview INTEGER)')
        conn.execute("INSERT INTO users VALUES (1, 'owner', 1, 0, 1)")
        row = conn.execute('SELECT * FROM users').fetchone()
        handler = SimpleNamespace(user=row, path='/api/size-sheet-barcode')
        code, body = batch.list_sheets(handler, self.desk, self.catalog)
        self.assertEqual(code, 200, body)
        conn.close()

    def test_list_sheets_treats_null_rows_json_as_empty(self):
        saved = self._save_sheet()
        self.desk.execute("UPDATE size_sheets SET rows_json='null' WHERE id=?", (saved['id'],))
        self.desk.commit()
        stored = self.desk.execute('SELECT rows_json FROM size_sheets WHERE id=?', (saved['id'],)).fetchone()[0]
        code, body = batch.list_sheets(self.owner, self.desk, self.catalog)
        self.assertEqual(code, 200, body)
        found = next(item for item in body['sheets'] if item['id'] == saved['id'])
        self.assertEqual(found['rowCount'], 0)
        self.assertEqual(stored, 'null')
        code, listed = size_sheets.list_sheets(self.owner, self.desk)
        self.assertEqual(code, 200, listed)
        found = next(item for item in listed['sheets'] if item['id'] == saved['id'])
        self.assertEqual(found['rowCount'], 0)
        self.assertEqual(
            self.desk.execute('SELECT rows_json FROM size_sheets WHERE id=?', (saved['id'],)).fetchone()[0],
            'null',
        )

    def test_is_filled_row_treats_numeric_items_as_empty(self):
        self.assertFalse(size_sheets._is_filled_row({'items': 3, 'qtys': 1}))
        self.assertTrue(size_sheets._is_filled_row({'name': '山田', 'items': 3}))
        saved = self._save_sheet()
        raw = [{'name': '', 'items': 3, 'qtys': 1}]
        self.desk.execute(
            'UPDATE size_sheets SET rows_json=? WHERE id=?',
            (__import__('json').dumps(raw, ensure_ascii=False), saved['id']),
        )
        self.desk.commit()
        code, body = batch.list_sheets(self.owner, self.desk, self.catalog)
        self.assertEqual(code, 200, body)
        found = next(item for item in body['sheets'] if item['id'] == saved['id'])
        self.assertEqual(found['rowCount'], 0)
        code, listed = size_sheets.list_sheets(self.owner, self.desk)
        self.assertEqual(code, 200, listed)
        found = next(item for item in listed['sheets'] if item['id'] == saved['id'])
        self.assertEqual(found['rowCount'], 0)

    def test_barcode_handlers_return_json_500_on_unexpected_error(self):
        source = (ROOT / 'server.py').read_text()
        sheets = source[source.index("if path == '/api/size-sheet-barcode/sheets':"):]
        sheets = sheets[:sheets.index("if path == '/api/size-sheets'")]
        self.assertIn('except Exception:', sheets)
        self.assertIn('traceback.print_exc()', sheets)
        self.assertIn('サイズ表の一覧を読み込めませんでした。', sheets)
        preview = source[source.index('def serve_size_sheet_barcode'):]
        preview = preview[:preview.index('def serve_rental')]
        self.assertIn('except Exception:', preview)
        self.assertIn('traceback.print_exc()', preview)
        self.assertIn('サイズ表のバーコード処理に失敗しました。', preview)
        size_list = source[source.index("if path == '/api/size-sheets' or"):]
        size_list = size_list[:size_list.index("if path == '/api/estimates'")]
        self.assertIn('except Exception:', size_list)
        self.assertIn('traceback.print_exc()', size_list)
        self.assertIn('サイズ表を読み込めませんでした。', size_list)


if __name__ == '__main__':
    unittest.main()
