"""着用者一覧APIとExcel出力（ダミーデータのみ）。"""
from __future__ import annotations

import io
import json
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import quote, unquote
from urllib.request import Request, urlopen

from http.server import ThreadingHTTPServer
from openpyxl import load_workbook

import rental_management
import server
import test_web_request_settings as fixtures
from rental_management import rental_fees as fees
from rental_management import service as r


class WearerRosterServiceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='ダミー顧客甲')],
            products=[
                dict(id=1, code='A01', name='白衣', color='白', sizes=['M', 'L']),
                dict(id=2, code='B01', name='パンツ', color='紺', sizes=['M']),
            ],
            handles=[
                dict(id=10, customer_id=1, product_id=1, embroidery=''),
                dict(id=11, customer_id=1, product_id=2, embroidery=''),
            ],
            sites=[dict(id='site-a', customer_id=1, name='本店')],
            presets=[],
            productDisplay={'1': dict(display_name='作業白衣')},
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body):
        return r.save(self.path, self.data, self.owner, body)

    def roster(self, **params):
        query = dict(customer_id=1, **params)
        return r.wearer_roster(self.path, self.data, query)

    def issue(self, wearer, contract, barcode, size, hid=10, wash=0, inseam=None, issued='2026-11-01'):
        payload = dict(
            entity='unit', customer_id=1, barcode=barcode, customer_product_id=hid,
            size=size, status='待機', wash_count=wash,
        )
        if inseam is not None:
            payload['inseam_cm'] = inseam
        unit = self.save(payload)['id']
        self.save(dict(
            entity='loan', action='issue', unit_id=unit, wearer_id=wearer,
            contract_id=contract, issued_date=issued,
        ))
        return unit

    def test_size_counts_mixed_sizes_unreturned_and_department(self):
        contract = self.save(dict(
            entity='contract', customer_id=1, name='夏契約', kind='個人レンタル',
            service_type='レンタル', start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=5), dict(customer_product_id=11, quantity=2)],
        ))['id']
        sales = self.save(dict(
            entity='wearer', customer_id=1, employee_code='E1', staff_code='S001',
            name='営業太郎', kana='エイギョウタロウ', department='営業部',
            site_id='site-a', status='在籍', contract_ids=[contract], notes='特記あり',
        ))['id']
        office = self.save(dict(
            entity='wearer', customer_id=1, employee_code='E2', staff_code='S002',
            name='総務花子', kana='ソウムハナコ', department='総務部',
            site_id='site-a', status='在籍', contract_ids=[contract],
        ))['id']
        self.issue(sales, contract, 'BC-M1', 'M', wash=2)
        self.issue(sales, contract, 'BC-M2', 'M', wash=0)
        self.issue(sales, contract, 'BC-L1', 'L', wash=1)
        pants = self.issue(sales, contract, 'BC-P1', 'M', hid=11)
        missing = self.issue(sales, contract, 'BC-U1', 'M')
        with sqlite3.connect(self.path) as conn:
            conn.execute('UPDATE units SET unreturned=1 WHERE barcode=?', ('BC-U1',))
        self.issue(office, contract, 'BC-O1', 'M')

        all_rows = self.roster()
        self.assertEqual(all_rows['total'], 2)
        self.assertEqual([p['name'] for p in all_rows['products']], ['パンツ', '作業白衣'])
        by_name = {row['name']: row for row in all_rows['rows']}
        sales_row = by_name['営業太郎']
        self.assertEqual(sales_row['unreturned_count'], 1)
        items = {item['name']: item for item in sales_row['items']}
        self.assertEqual(items['作業白衣']['count'], 3)
        self.assertEqual(items['作業白衣']['size_label'], 'L(1), M(2)')
        self.assertEqual(items['パンツ']['count'], 1)
        self.assertEqual(items['パンツ']['size_label'], 'M')
        self.assertEqual(by_name['総務花子']['unreturned_count'], 0)

        sales_only = self.roster(department='営業部', status='在籍', site_id='site-a')
        self.assertEqual([row['name'] for row in sales_only['rows']], ['営業太郎'])
        self.assertEqual(sales_only['departments'], ['営業部', '総務部'])
        self.assertEqual(sales_only['department_unassigned_count'], 0)
        self.assertIn('site_counts', sales_only)
        self.assertEqual(sales_only['products'][0]['name'], 'パンツ')

        listed = r.get(self.path, self.data, dict(
            entity='wearers', customer_id=1, department='営業部', status='在籍', site_id='site-a',
        ))
        self.assertEqual({row['name'] for row in listed['rows']}, {'営業太郎'})
        self.assertEqual(listed['departments'], sales_only['departments'])

        code, blob, ctype, headers = r.wearer_roster_xlsx(
            self.path, self.data, dict(customer_id=1, department='営業部', site_id='site-a', status='在籍'),
        )
        self.assertEqual(code, 200)
        self.assertIn('spreadsheetml', ctype)
        self.assertIn("filename*=UTF-8''", headers['Content-Disposition'])
        self.assertIn('着用者一覧.xlsx', unquote(headers['Content-Disposition']))
        wb = load_workbook(io.BytesIO(blob))
        ws = wb.active
        self.assertIn('ダミー顧客甲', str(ws['A1'].value))
        self.assertIn('本店', str(ws['A1'].value))
        self.assertIn('営業部', str(ws['A1'].value))
        headers_row = [cell.value for cell in ws[2]]
        self.assertEqual(headers_row[:6], ['社員番号', '氏名', 'フリガナ', '在籍状態', '利用契約', '未返却件数'])
        self.assertIn('作業白衣', headers_row)
        self.assertIn('枚数', headers_row)
        values = [cell.value for cell in ws[3]]
        self.assertEqual(values[0], 'S001')
        self.assertEqual(values[1], '営業太郎')
        self.assertEqual(values[2], 'エイギョウタロウ')
        self.assertEqual(values[5], 1)
        coat_idx = headers_row.index('作業白衣')
        self.assertEqual(values[coat_idx], 'L(1), M(2)')
        self.assertEqual(values[coat_idx + 1], 3)
        self.assertTrue(ws['A2'].border.left.style)
        self.assertGreaterEqual(ws.column_dimensions['B'].width, 8)
        self.assertGreaterEqual(ws.column_dimensions['G'].width, 8)
        self.assertEqual(pants, pants)
        self.assertEqual(missing, missing)

    def test_web_display_name_beats_stock_name(self):
        self.assertEqual(r.roster_product_name(self.data, 1, ''), '作業白衣')
        self.assertEqual(r.roster_product_name(dict(self.data, productDisplay={}), 1, ''), '白衣')
        self.assertEqual(r.roster_product_name(self.data, 0, 'カスタム品'), 'カスタム品')
        shared = dict(self.data, customerProductDisplay={'1': {'10': '共通白衣'}})
        self.assertEqual(r.roster_product_name(shared, 1, '', 10, 1), '共通白衣')
        fallback = dict(self.data, customerProductDisplayFallback={'1': {'10': '契約白衣'}})
        self.assertEqual(r.roster_product_name(fallback, 1, '', 10, 1), '契約白衣')
        self.assertEqual(r.format_roster_size_cell([dict(size='L', count=3)]), 'L')
        self.assertEqual(r.format_roster_size_cell([dict(size='M', count=2), dict(size='L', count=1)]), 'M(2), L(1)')

    def test_inseam_and_product_code(self):
        self.data['products'].append(dict(id=3, code='', name='カスタム相当', color='', sizes=['F']))
        self.data['handles'].append(dict(id=12, customer_id=1, product_id=3, embroidery=''))
        contract = self.save(dict(
            entity='contract', customer_id=1, name='夏契約', kind='個人レンタル',
            service_type='レンタル', start_date='2026-01-01', end_date='', active=True,
            lines=[
                dict(customer_product_id=10, quantity=5),
                dict(customer_product_id=11, quantity=2),
                dict(customer_product_id=12, quantity=1),
            ],
        ))['id']
        wearer = self.save(dict(
            entity='wearer', customer_id=1, employee_code='E1', staff_code='S001',
            name='営業太郎', kana='エイギョウタロウ', department='営業部',
            site_id='site-a', status='在籍', contract_ids=[contract],
        ))['id']
        other = self.save(dict(
            entity='wearer', customer_id=1, employee_code='E2', staff_code='S002',
            name='総務花子', kana='ソウムハナコ', department='総務部',
            site_id='site-a', status='在籍', contract_ids=[contract],
        ))['id']
        self.issue(wearer, contract, 'BC-W0', 'M', wash=0, inseam=70, issued='2026-10-01')
        self.issue(wearer, contract, 'BC-W3A', 'M', wash=3, issued='2026-10-02')
        self.issue(wearer, contract, 'BC-W3B', 'L', wash=3, issued='2026-10-03')
        self.issue(wearer, contract, 'BC-W5', 'L', wash=5, inseam='', issued='2026-11-20')
        pants = self.issue(wearer, contract, 'BC-P1', 'M', hid=11, wash=2, inseam=76, issued='2026-11-01')
        self.issue(wearer, contract, 'BC-C1', 'F', hid=12, wash=1, issued='2026-11-02')
        returned = self.issue(wearer, contract, 'BC-RET', 'M', wash=9, inseam=99, issued='2026-12-01')
        with sqlite3.connect(self.path) as conn:
            conn.row_factory = sqlite3.Row
            returned_loan = conn.execute(
                'SELECT l.id, l.version FROM loans l JOIN units u ON u.id=l.unit_id WHERE u.barcode=?',
                ('BC-RET',),
            ).fetchone()
        self.save(dict(
            entity='loan', action='return', id=returned_loan['id'],
            version=returned_loan['version'], returned_date='2026-12-02',
        ))
        missing = self.issue(wearer, contract, 'BC-U1', 'M', wash=8, inseam=88, issued='2026-12-03')
        with sqlite3.connect(self.path) as conn:
            conn.execute('UPDATE units SET unreturned=1 WHERE barcode=?', ('BC-U1',))
        self.issue(other, contract, 'BC-O1', 'M', wash=4, issued='2026-11-01')

        roster = self.roster()
        by_name = {row['name']: row for row in roster['rows']}
        sales = by_name['営業太郎']
        items = {item['name']: item for item in sales['items']}
        for item in sales['items'] + by_name['総務花子']['items']:
            self.assertNotIn('wash_label', item)
            self.assertNotIn('wash_counts', item)
        self.assertEqual({item['name'] for item in by_name['総務花子']['items']}, {'作業白衣'})
        self.assertNotIn('パンツ', {item['name'] for item in by_name['総務花子']['items']})
        self.assertEqual(sales['inseam_cm'], 76)
        self.assertEqual(sales['inseam_product_key'], 'h:11')
        pants_item = next(item for item in sales['items'] if item['key'] == sales['inseam_product_key'])
        self.assertEqual(pants_item['name'], 'パンツ')
        self.assertIsNone(by_name['総務花子']['inseam_cm'])
        self.assertEqual(by_name['総務花子']['inseam_product_key'], '')
        products = {p['name']: p for p in roster['products']}
        self.assertEqual(products['作業白衣']['code'], 'A01')
        self.assertEqual(products['パンツ']['code'], 'B01')
        self.assertEqual(products['カスタム相当']['code'], '')

        code, blob, _, _ = r.wearer_roster_xlsx(self.path, self.data, dict(customer_id=1))
        self.assertEqual(code, 200)
        wb = load_workbook(io.BytesIO(blob))
        headers_row = [cell.value for cell in wb.active[2]]
        self.assertEqual(headers_row[:6], ['社員番号', '氏名', 'フリガナ', '在籍状態', '利用契約', '未返却件数'])
        self.assertIn('作業白衣', headers_row)
        self.assertNotIn('A01', headers_row)
        self.assertNotIn('B01', headers_row)
        self.assertNotIn('0 / 3 / 5', headers_row)
        sheet_text = ' '.join(
            str(cell.value) for row in wb.active.iter_rows() for cell in row if cell.value is not None
        )
        self.assertNotIn('股下', sheet_text)
        self.assertNotIn('0 / 3 / 5', sheet_text)
        self.assertEqual(pants, pants)
        self.assertEqual(returned, returned)
        self.assertEqual(missing, missing)

    def test_inseam_falls_back_to_older_loan_with_value(self):
        contract = self.save(dict(
            entity='contract', customer_id=1, name='夏契約', kind='個人レンタル',
            service_type='レンタル', start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=5)],
        ))['id']
        wearer = self.save(dict(
            entity='wearer', customer_id=1, employee_code='E1', staff_code='S001',
            name='営業太郎', kana='エイギョウタロウ', department='営業部',
            site_id='site-a', status='在籍', contract_ids=[contract],
        ))['id']
        self.issue(wearer, contract, 'BC-OLD', 'M', inseam=72, issued='2026-10-01')
        self.issue(wearer, contract, 'BC-NEW', 'L', issued='2026-11-15')
        roster = self.roster()
        self.assertEqual(roster['rows'][0]['inseam_cm'], 72)
        self.assertEqual(roster['rows'][0]['inseam_product_key'], 'h:10')

        same_day = self.save(dict(
            entity='wearer', customer_id=1, employee_code='E3', staff_code='S003',
            name='同日花子', kana='ドウジツハナコ', department='営業部',
            site_id='site-a', status='在籍', contract_ids=[contract],
        ))['id']
        self.issue(same_day, contract, 'BC-D1', 'M', inseam=68, issued='2026-11-01')
        self.issue(same_day, contract, 'BC-D2', 'L', inseam=80, issued='2026-11-01')
        same = next(row for row in self.roster()['rows'] if row['name'] == '同日花子')
        self.assertEqual(same['inseam_cm'], 80)
        self.assertEqual(same['inseam_product_key'], 'h:10')

    def test_inseam_product_key_follows_selected_barcode(self):
        units = [
            dict(inseam_cm=70, issued_date='2026-10-01', loan_id=1, customer_product_id=10, product_id=1, custom_item_key=''),
            dict(inseam_cm='', issued_date='2026-11-20', loan_id=9, customer_product_id=10, product_id=1, custom_item_key=''),
            dict(inseam_cm=76, issued_date='2026-11-01', loan_id=5, customer_product_id=11, product_id=2, custom_item_key=''),
            dict(inseam_cm=80, issued_date='2026-11-01', loan_id=4, customer_product_id=10, product_id=1, custom_item_key=''),
        ]
        self.assertEqual(r.pick_roster_inseam(units), 76)
        self.assertEqual(r.roster_inseam_product_key(units), 'h:11')
        self.assertEqual(r.roster_inseam_product_key(units), r._roster_product_key(11, 2, ''))
        self.assertEqual(r.pick_roster_inseam([]), None)
        self.assertEqual(r.roster_inseam_product_key([]), '')
        self.assertEqual(r.roster_inseam_product_key([
            dict(inseam_cm=None, issued_date='2026-12-01', loan_id=3, customer_product_id=10, product_id=1, custom_item_key=''),
        ]), '')

    def test_excel_with_fees_keeps_plain_export_and_uses_monthly_amounts(self):
        def contract(name, service_type, kind, quantity):
            payload = dict(
                entity='contract', customer_id=1, name=name, kind=kind,
                service_type=service_type, start_date='2026-01-01', end_date='', active=True,
                lines=[dict(customer_product_id=10, quantity=quantity)],
            )
            if service_type == 'CL':
                payload['default_ownership'] = '顧客所有'
            return self.save(payload)['id']

        def wearer(name, code, staff, department, contract_ids):
            return self.save(dict(
                entity='wearer', customer_id=1, employee_code=code, staff_code=staff,
                name=name, kana=name, department=department,
                site_id='site-a', status='在籍', contract_ids=contract_ids,
            ))['id']

        def save_fee(**body):
            fees.save_rental_fees(self.path, self.data, self.owner, dict(customer_id=1, month='2026-12', **body))

        rental = contract('夏契約', 'レンタル', '個人レンタル', 5)
        rental_b = contract('冬契約', 'レンタル', '個人レンタル', 2)
        lease = contract('リース契約', 'リース', 'リース', 3)
        lease_same = contract('リース契約乙', 'リース', 'リース', 1)
        lease_diff = contract('リース契約丙', 'リース', 'リース', 1)
        cleaning = contract('CL契約', 'CL', 'その他', 1)

        rental_wearer = wearer('営業太郎', 'E1', '00123', '営業部', [rental])
        wearer('リース花子', 'E2', 'S002', '営業部', [lease])
        both = wearer('両方次郎', 'E3', 'S003', '総務部', [rental, lease])
        wearer('未設定三郎', 'E4', 'S004', '営業部', [rental_b])
        wearer('差額四郎', 'E5', 'S005', '営業部', [rental, rental_b])
        wearer('同額リース', 'E6', 'S006', '営業部', [lease, lease_same])
        wearer('差額リース', 'E7', 'S007', '営業部', [lease, lease_diff])
        zero_wearer = wearer('ゼロ円', 'E8', 'S008', '営業部', [rental])
        wearer('CLのみ', 'E9', 'S009', '営業部', [cleaning])
        self.issue(rental_wearer, rental, 'BC-FEE', 'M')

        save_fee(action='save_contract_fee', contract_id=rental, monthly_fee=12000)
        save_fee(action='save_contract_fee', contract_id=lease, monthly_fee=8000)
        save_fee(action='save_contract_fee', contract_id=lease_same, monthly_fee=8000)
        save_fee(action='save_contract_fee', contract_id=lease_diff, monthly_fee=9000)
        save_fee(action='save_wearer_fee', wearer_id=both, monthly_fee=15000)
        save_fee(action='save_wearer_fee', wearer_id=zero_wearer, monthly_fee=0)

        plain_code, plain_blob, _, plain_headers = r.wearer_roster_xlsx(
            self.path, self.data, dict(customer_id=1),
        )
        self.assertEqual(plain_code, 200)
        self.assertIn('着用者一覧.xlsx', unquote(plain_headers['Content-Disposition']))
        self.assertNotIn('料金付き', unquote(plain_headers['Content-Disposition']))
        plain = load_workbook(io.BytesIO(plain_blob)).active
        plain_headers_row = [cell.value for cell in plain[2]]
        self.assertEqual(plain_headers_row[:6], ['社員番号', '氏名', 'フリガナ', '在籍状態', '利用契約', '未返却件数'])
        self.assertNotIn('レンタル料金（月額・税抜）', plain_headers_row)
        self.assertNotIn('リース料金（月額・税抜）', plain_headers_row)

        before = sqlite3.connect(self.path)
        fee_before = {
            'contract': [tuple(row) for row in before.execute(
                'SELECT contract_id, monthly_fee FROM rental_contract_fees ORDER BY contract_id'
            )],
            'wearer': [tuple(row) for row in before.execute(
                'SELECT wearer_id, monthly_fee FROM rental_wearer_fees ORDER BY wearer_id'
            )],
        }
        before.close()

        code, blob, _, headers = r.wearer_roster_xlsx(
            self.path, self.data, dict(
                customer_id=1, department='営業部', site_id='site-a', status='在籍', include_fees='1',
            ),
        )
        self.assertEqual(code, 200)
        self.assertIn('ダミー顧客甲_着用者一覧_料金付き.xlsx', unquote(headers['Content-Disposition']))
        ws = load_workbook(io.BytesIO(blob)).active
        headers_row = [cell.value for cell in ws[2]]
        self.assertEqual(
            headers_row[:8],
            ['社員番号', '氏名', 'フリガナ', '在籍状態', '利用契約',
             'レンタル料金（月額・税抜）', 'リース料金（月額・税抜）', '未返却件数'],
        )
        self.assertIn('作業白衣', headers_row)
        by_name = {ws.cell(row, 2).value: row for row in range(3, ws.max_row + 1)}
        self.assertNotIn('両方次郎', by_name)
        sales_row = by_name['営業太郎']
        self.assertEqual(ws.cell(sales_row, 1).value, '00123')
        self.assertIsInstance(ws.cell(sales_row, 1).value, str)

        def fee_pair(name, sheet=ws, names=by_name):
            row = names[name]
            return sheet.cell(row, 6).value, sheet.cell(row, 7).value, sheet.cell(row, 6), sheet.cell(row, 7)

        rental_fee, lease_fee, rental_cell, _ = fee_pair('営業太郎')
        self.assertEqual(rental_fee, 12000)
        self.assertIn(lease_fee, ('', None))
        self.assertEqual(rental_cell.number_format, '#,##0')
        self.assertEqual(ws.cell(sales_row, 8).value, 0)
        coat_idx = headers_row.index('作業白衣')
        self.assertEqual(ws.cell(sales_row, coat_idx + 1).value, 'M')
        self.assertEqual(ws.cell(sales_row, coat_idx + 2).value, 1)
        self.assertEqual(ws.cell(sales_row, coat_idx + 1).border.left.style, 'medium')

        rental_fee, lease_fee, _, lease_cell = fee_pair('リース花子')
        self.assertIn(rental_fee, ('', None))
        self.assertEqual(lease_fee, 8000)
        self.assertEqual(lease_cell.number_format, '#,##0')

        self.assertEqual(fee_pair('未設定三郎')[0], '料金未設定')
        self.assertIn(fee_pair('未設定三郎')[1], ('', None))
        self.assertEqual(fee_pair('差額四郎')[0], '料金未設定')
        self.assertEqual(fee_pair('同額リース')[1], 8000)
        self.assertEqual(fee_pair('差額リース')[1], '料金未設定')
        self.assertEqual(fee_pair('ゼロ円')[0], 0)
        self.assertEqual(fee_pair('ゼロ円')[2].number_format, '#,##0')
        self.assertIn(fee_pair('CLのみ')[0], ('', None))
        self.assertIn(fee_pair('CLのみ')[1], ('', None))

        _, blob2, _, _ = r.wearer_roster_xlsx(
            self.path, self.data, dict(customer_id=1, include_fees='1'),
        )
        ws2 = load_workbook(io.BytesIO(blob2)).active
        by_name2 = {ws2.cell(row, 2).value: row for row in range(3, ws2.max_row + 1)}
        self.assertEqual(ws2.cell(by_name2['両方次郎'], 6).value, 15000)
        self.assertEqual(ws2.cell(by_name2['両方次郎'], 7).value, 8000)
        merged = list(ws2.merged_cells.ranges)
        self.assertTrue(any(item.min_col == 1 and item.max_col >= 8 for item in merged))
        self.assertGreaterEqual(ws2.column_dimensions['F'].width, 8)
        self.assertGreaterEqual(ws2.column_dimensions['G'].width, 8)

        after = sqlite3.connect(self.path)
        fee_after = {
            'contract': [tuple(row) for row in after.execute(
                'SELECT contract_id, monthly_fee FROM rental_contract_fees ORDER BY contract_id'
            )],
            'wearer': [tuple(row) for row in after.execute(
                'SELECT wearer_id, monthly_fee FROM rental_wearer_fees ORDER BY wearer_id'
            )],
        }
        after.close()
        self.assertEqual(fee_after, fee_before)

        with sqlite3.connect(self.path) as conn:
            conn.execute('DROP TABLE rental_contract_fees')
            conn.execute('DROP TABLE rental_wearer_fees')
        _, missing_blob, _, _ = r.wearer_roster_xlsx(
            self.path, self.data, dict(customer_id=1, include_fees='1'),
        )
        missing = load_workbook(io.BytesIO(missing_blob)).active
        missing_by_name = {missing.cell(row, 2).value: row for row in range(3, missing.max_row + 1)}
        self.assertEqual(missing.cell(missing_by_name['営業太郎'], 6).value, '料金未設定')
        self.assertIn(missing.cell(missing_by_name['営業太郎'], 7).value, ('', None))
        self.assertEqual(missing.cell(missing_by_name['リース花子'], 7).value, '料金未設定')
        with sqlite3.connect(self.path) as conn:
            names = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertNotIn('rental_contract_fees', names)
        self.assertNotIn('rental_wearer_fees', names)

    def test_excel_autofit_column_width_and_row_height(self):
        from openpyxl import Workbook

        fee_book = Workbook()
        fee_cell = fee_book.active['A1']
        fee_cell.value = 12000
        fee_cell.number_format = '#,##0'
        self.assertEqual(r._xlsx_cell_text(fee_cell), '12,000')
        self.assertEqual(r._xlsx_display_width('料金'), 4)
        self.assertEqual(r._xlsx_display_width('AB'), 2)
        self.assertEqual(r._xlsx_line_display_width('短い\nもっと長い行'), r._xlsx_display_width('もっと長い行'))

        rental = self.save(dict(
            entity='contract', customer_id=1, name='夏契約', kind='個人レンタル',
            service_type='レンタル', start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=5)],
        ))['id']
        rental_b = self.save(dict(
            entity='contract', customer_id=1, name='冬契約', kind='個人レンタル',
            service_type='レンタル', start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=2)],
        ))['id']
        long_name = 'あ' * 50
        self.save(dict(
            entity='wearer', customer_id=1, employee_code='E1', staff_code='00123',
            name='営業太郎', kana='エイギョウタロウ', department='営業部',
            site_id='site-a', status='在籍', contract_ids=[rental],
        ))
        self.save(dict(
            entity='wearer', customer_id=1, employee_code='E2', staff_code='S002',
            name='両方次郎', kana='リョウホウジロウ', department='営業部',
            site_id='site-a', status='在籍', contract_ids=[rental, rental_b],
        ))
        self.save(dict(
            entity='wearer', customer_id=1, employee_code='E3', staff_code='S003',
            name=long_name, kana='チョウメイ', department='営業部',
            site_id='site-a', status='在籍', contract_ids=[rental],
        ))

        def assert_fitted(ws, fee_headers=False):
            title = str(ws['A1'].value or '')
            self.assertGreater(r._xlsx_display_width(title), 20)
            self.assertLess(ws.column_dimensions['A'].width, r._xlsx_display_width(title))
            self.assertGreaterEqual(ws.column_dimensions['A'].width, r._xlsx_display_width('社員番号'))
            self.assertGreaterEqual(
                ws.column_dimensions['C'].width,
                r._xlsx_display_width('エイギョウタロウ') + 2,
            )
            self.assertLessEqual(ws.column_dimensions['B'].width, 80)
            self.assertEqual(ws.column_dimensions['B'].width, 80)
            by_name = {ws.cell(row, 2).value: row for row in range(3, ws.max_row + 1)}
            single = by_name['営業太郎']
            multi = by_name['両方次郎']
            long_row = by_name[long_name]
            self.assertIn('\n', str(ws.cell(multi, 5).value))
            self.assertGreater(ws.row_dimensions[multi].height, ws.row_dimensions[single].height)
            self.assertGreaterEqual(ws.row_dimensions[multi].height, ws.row_dimensions[single].height * 2 - 0.2)
            self.assertTrue(ws.cell(long_row, 2).alignment.wrap_text)
            self.assertGreater(ws.row_dimensions[long_row].height, ws.row_dimensions[single].height)
            self.assertGreaterEqual(ws.row_dimensions[1].height, 13)
            self.assertGreaterEqual(ws.row_dimensions[2].height, 10)
            self.assertGreaterEqual(ws.row_dimensions[single].height, 10)
            self.assertEqual(ws.cell(single, 1).value, '00123')
            self.assertIsInstance(ws.cell(single, 1).value, str)
            if fee_headers:
                header = 'レンタル料金（月額・税抜）'
                self.assertGreaterEqual(
                    ws.column_dimensions['F'].width,
                    r._xlsx_display_width(header),
                )
                self.assertGreaterEqual(
                    ws.column_dimensions['G'].width,
                    r._xlsx_display_width('リース料金（月額・税抜）'),
                )

        _, plain_blob, _, _ = r.wearer_roster_xlsx(self.path, self.data, dict(customer_id=1))
        assert_fitted(load_workbook(io.BytesIO(plain_blob)).active)

        _, fee_blob, _, _ = r.wearer_roster_xlsx(
            self.path, self.data, dict(customer_id=1, include_fees='1'),
        )
        fee_ws = load_workbook(io.BytesIO(fee_blob)).active
        self.assertEqual(fee_ws['F2'].value, 'レンタル料金（月額・税抜）')
        assert_fitted(fee_ws, fee_headers=True)


class WearerRosterHttpTest(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.SettingsTest()
        self.fixture.setUp()
        self.fixture.save()
        self.root = Path(self.fixture.tmp.name)
        self.desk = self.root / 'desk.sqlite3'
        target = sqlite3.connect(self.desk)
        self.fixture.c.backup(target)
        target.close()
        self.rental = self.root / 'rental.sqlite3'
        rental_management.initialize(self.rental)
        owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        desk = sqlite3.connect(self.desk)
        desk.row_factory = sqlite3.Row
        try:
            data = rental_management.catalog(desk, self.fixture.path, owner)
            writable = dict(data, sharedContracts=False)
            rental_management.save(self.rental, writable, owner, dict(
                entity='contract', customer_id=1, name='通常契約', kind='個人レンタル',
                start_date='2026-01-01', end_date='', active=True,
                lines=[dict(customer_product_id=10, quantity=3)],
            ))
            contract = rental_management.get(self.rental, data, dict(entity='contracts', customer_id=1))['rows'][0]['id']
            wearer = rental_management.save(self.rental, data, owner, dict(
                entity='wearer', customer_id=1, employee_code='E1', staff_code='S001',
                name='ダミー太郎', kana='ダミータロウ', department='営業部', status='在籍',
                contract_ids=[contract],
            ))['id']
            unit = rental_management.save(self.rental, data, owner, dict(
                entity='unit', customer_id=1, barcode='BC-HTTP', customer_product_id=10,
                size='M', status='待機',
            ))['id']
            rental_management.save(self.rental, data, owner, dict(
                entity='loan', action='issue', unit_id=unit, wearer_id=wearer,
                contract_id=contract, issued_date='2026-11-01',
            ))
        finally:
            desk.close()

        class Handler(server.Handler):
            def session_user(self, c, apply_view_as=True):
                self.real_user = None
                self.view_as = None
                role = self.headers.get('X-Test-Role')
                ids = {'owner': 1, 'sales': 2, 'warehouse': 4, 'floor': 5}
                user = dict(id=ids.get(role, 1), name='検証者', role=role, manage=0, must_change=0) if role else None
                self.real_user = user
                return user

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.host = '127.0.0.1:' + str(self.http.server_address[1])
        self.url = 'http://' + self.host
        self.patches = [
            patch.object(server, 'DB', self.desk),
            patch.object(server, 'STOCK_DB', self.fixture.path),
            patch.object(server, 'RENTAL_DB', self.rental),
            patch.object(server, 'ALLOWED_HOSTS', {self.host}),
            patch.object(server, 'ALLOWED_ORIGINS', {self.url}),
        ]
        for p in self.patches:
            p.start()
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        for p in reversed(self.patches):
            p.stop()
        self.fixture.tearDown()

    def request(self, path, role='owner'):
        headers = {'X-Test-Role': role} if role else {}
        req = Request(self.url + path, headers=headers)
        try:
            with urlopen(req, timeout=5) as response:
                return response.status, response.headers, response.read()
        except HTTPError as e:
            return e.code, e.headers, e.read()

    def test_roster_page_and_api_open_for_sales_and_warehouse(self):
        for role in ('sales', 'warehouse', 'owner'):
            code, _, body = self.request('/rental/wearers?embed=1&customer_id=1', role)
            self.assertEqual(code, 200, role)
            self.assertIn('着用者一覧'.encode(), body)
            code, _, body = self.request('/api/rental/wearer_roster?customer_id=1&department=' + quote('営業部'), role)
            self.assertEqual(code, 200, role)
            payload = json.loads(body)
            self.assertEqual(payload['total'], 1)
            self.assertEqual(payload['rows'][0]['name'], 'ダミー太郎')
            self.assertTrue(payload['products'])
            code, headers, blob = self.request('/api/rental/wearer_roster.xlsx?customer_id=1', role)
            self.assertEqual(code, 200, role)
            self.assertIn('spreadsheetml', headers.get('Content-Type', ''))
            self.assertIn("filename*=UTF-8''", headers.get('Content-Disposition', ''))
            wb = load_workbook(io.BytesIO(blob))
            self.assertEqual(wb.active['B3'].value, 'ダミー太郎')
            self.assertNotIn('レンタル料金（月額・税抜）', [cell.value for cell in wb.active[2]])
            code, headers, blob = self.request(
                '/api/rental/wearer_roster.xlsx?customer_id=1&include_fees=1', role,
            )
            self.assertEqual(code, 200, role)
            self.assertIn('料金付き', unquote(headers.get('Content-Disposition', '')))
            fee_ws = load_workbook(io.BytesIO(blob)).active
            self.assertEqual(fee_ws['F2'].value, 'レンタル料金（月額・税抜）')
            self.assertEqual(fee_ws['G2'].value, 'リース料金（月額・税抜）')
            self.assertEqual(fee_ws['F3'].value, '料金未設定')
        self.assertEqual(self.request('/api/rental/wearer_roster?customer_id=1', 'floor')[0], 403)
        self.assertEqual(self.request('/rental/wearers', None)[0], 401)


if __name__ == '__main__':
    unittest.main()
