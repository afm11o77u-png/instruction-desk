"""バーコード1枚単位の異動・予定・取消（ダミーデータのみ）。"""
from __future__ import annotations

import json
import sqlite3
import tempfile
import threading
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from http.server import ThreadingHTTPServer

import rental_management
import server
import test_web_request_settings as fixtures
from rental_management import service as r


class UnitTransferServiceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.warehouse = dict(id=2, name='倉庫', role='warehouse', manage=0, must_change=0)
        self.data = dict(
            customers=[
                dict(id=1, name='ダミー顧客甲'),
                dict(id=2, name='ダミー顧客乙'),
            ],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M', 'L'])],
            handles=[
                dict(id=10, customer_id=1, product_id=1, embroidery=''),
                dict(id=20, customer_id=2, product_id=1, embroidery=''),
            ],
            sites=[
                dict(id='site-a', customer_id=1, name='本店'),
                dict(id='site-b', customer_id=1, name='札幌店'),
                dict(id='site-c', customer_id=1, name='旭川店'),
                dict(id='site-d', customer_id=2, name='函館店'),
                dict(id='site-e', customer_id=2, name='釧路店'),
            ],
            presets=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body, user=None):
        return r.save(self.path, self.data, user or self.owner, body)

    def get(self, entity, customer_id=1, **params):
        query = dict(entity=entity, customer_id=customer_id, **params)
        return r.get(self.path, self.data, query)

    def wearer_row(self, wearer_id, customer_id=1):
        return self.get('wearers', customer_id=customer_id, id=wearer_id)['rows'][0]

    def unit_row(self, unit_id, customer_id=1):
        return self.get('units', customer_id=customer_id, id=unit_id)['rows'][0]

    def loan_row(self, loan_id, customer_id=1):
        return self.get('loans', customer_id=customer_id, id=loan_id)['rows'][0]

    def backups(self, prefix):
        folder = Path(self.temp.name) / 'backups'
        if not folder.is_dir():
            return []
        return sorted(folder.glob(prefix + '-*.sqlite3'))

    def seed_wearer(self, customer_id=1, name='異動太郎', code='T1', site_id='site-a', handle_id=10, status='在籍'):
        contract = self.save(dict(
            entity='contract', customer_id=customer_id, name='夏契約', kind='個人レンタル',
            service_type='レンタル', start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=handle_id, quantity=5)],
        ))['id']
        wearer = self.save(dict(
            entity='wearer', customer_id=customer_id, employee_code=code, name=name,
            status=status, contract_ids=[contract], site_id=site_id,
        ))['id']
        return contract, wearer

    def issue(self, wearer, contract, barcode, customer_id=1, handle_id=10, issued='2026-11-01'):
        unit = self.save(dict(
            entity='unit', customer_id=customer_id, barcode=barcode, customer_product_id=handle_id,
            size='M', status='待機',
        ))['id']
        loan = self.save(dict(
            entity='loan', action='issue', unit_id=unit, wearer_id=wearer,
            contract_id=contract, issued_date=issued,
        ))['id']
        return unit, loan

    def transfer(self, barcode, transfer_date, to_site_id, to_wearer_id, customer_id=1, unit_id=None):
        body = dict(
            action='transfer', customer_id=customer_id, barcode=barcode,
            transfer_date=transfer_date, to_site_id=to_site_id, to_wearer_id=to_wearer_id,
        )
        if unit_id is not None:
            body['unit_id'] = unit_id
        return r.unit_transfer(self.path, self.data, self.owner, body)

    def cancel(self, transfer_id):
        return r.unit_transfer(self.path, self.data, self.owner, dict(
            action='cancel', transfer_id=transfer_id,
        ))

    def test_lookup_and_today_transfer_changes_wearer_and_marks_relabel(self):
        contract_a, wearer_a = self.seed_wearer()
        _contract_b, wearer_b = self.seed_wearer(name='異動花子', code='T2', site_id='site-b')
        unit, loan = self.issue(wearer_a, contract_a, 'BC-IN')
        found = r.unit_transfer_lookup(self.path, self.data, dict(customer_id=1, barcode='BC-IN'))
        self.assertEqual(found['barcode'], 'BC-IN')
        self.assertEqual(found['wearer_id'], wearer_a)
        self.assertEqual(found['wearer_name'], '異動太郎')
        self.assertEqual(found['site_name'], '本店')
        self.assertEqual(found['customer_product_id'], 10)
        today = date.today().isoformat()
        result = self.transfer('BC-IN', today, 'site-b', wearer_b, unit_id=unit)
        self.assertEqual(result['status'], 'applied')
        self.assertEqual(self.unit_row(unit)['barcode'], 'BC-IN')
        self.assertEqual(self.loan_row(loan)['wearer_id'], wearer_b)
        self.assertIsNone(self.loan_row(loan)['returned_date'])
        self.assertEqual(int(self.unit_row(unit)['relabel_needed'] or 0), 1)
        listed = r.wearer_transfer_list(self.path, self.data, dict(kind='applied'))
        self.assertEqual(listed['total'], 1)
        self.assertEqual(listed['rows'][0]['kind'], 'unit')
        self.assertEqual(listed['rows'][0]['barcode'], 'BC-IN')
        self.assertEqual(listed['rows'][0]['from_wearer_name'], '異動太郎')
        self.assertEqual(listed['rows'][0]['to_wearer_name'], '異動花子')
        self.assertTrue(self.backups('rental-before-unit-transfer'))

    def test_future_transfer_only_saves_schedule_and_applies_when_due(self):
        contract_a, wearer_a = self.seed_wearer()
        _contract_b, wearer_b = self.seed_wearer(name='異動花子', code='T2', site_id='site-b')
        unit, loan = self.issue(wearer_a, contract_a, 'BC-FUT')
        future = (date.today() + timedelta(days=10)).isoformat()
        result = self.transfer('BC-FUT', future, 'site-b', wearer_b)
        self.assertEqual(result['status'], 'scheduled')
        self.assertEqual(self.loan_row(loan)['wearer_id'], wearer_a)
        self.assertEqual(int(self.unit_row(unit)['relabel_needed'] or 0), 0)
        self.assertEqual(self.unit_row(unit)['barcode'], 'BC-FUT')
        scheduled = r.wearer_transfer_list(self.path, self.data, dict(kind='scheduled'))
        self.assertEqual(scheduled['total'], 1)
        self.assertEqual(scheduled['rows'][0]['barcode'], 'BC-FUT')
        self.assertEqual(r.wearer_transfer_list(self.path, self.data, dict(kind='applied'))['total'], 0)
        with self.assertRaises(ValueError) as raised:
            self.transfer('BC-FUT', future, 'site-b', wearer_b)
        self.assertIn('先に取り消してください', str(raised.exception))

        due = (date.today() - timedelta(days=1)).isoformat()
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                "UPDATE unit_transfers SET transfer_date=? WHERE unit_id=? AND status='scheduled'",
                (due, unit),
            )
            conn.commit()
        r.initialize(self.path)
        self.assertEqual(self.loan_row(loan)['wearer_id'], wearer_b)
        self.assertEqual(int(self.unit_row(unit)['relabel_needed'] or 0), 1)
        self.assertEqual(self.unit_row(unit)['barcode'], 'BC-FUT')
        self.assertEqual(r.wearer_transfer_list(self.path, self.data, dict(kind='scheduled'))['total'], 0)
        self.assertEqual(r.wearer_transfer_list(self.path, self.data, dict(kind='applied'))['total'], 1)
        self.assertTrue(self.backups('rental-before-scheduled-unit-transfer'))

    def test_lists_cover_all_visible_customers(self):
        c1, wearer1 = self.seed_wearer()
        _c1b, dest1 = self.seed_wearer(name='甲先', code='T1B', site_id='site-b')
        c2, wearer2 = self.seed_wearer(customer_id=2, name='乙元', code='T2', site_id='site-d', handle_id=20)
        _c2b, dest2 = self.seed_wearer(customer_id=2, name='乙先', code='T2B', site_id='site-e', handle_id=20)
        self.issue(wearer1, c1, 'BC-A')
        self.issue(wearer2, c2, 'BC-B', customer_id=2, handle_id=20)
        future = (date.today() + timedelta(days=4)).isoformat()
        today = date.today().isoformat()
        self.transfer('BC-A', future, 'site-b', dest1)
        self.transfer('BC-B', today, 'site-e', dest2, customer_id=2)
        scheduled = r.wearer_transfer_list(self.path, self.data, dict(kind='scheduled'))
        applied = r.wearer_transfer_list(self.path, self.data, dict(kind='applied'))
        self.assertEqual({row['customer_name'] for row in scheduled['rows']}, {'ダミー顧客甲'})
        self.assertEqual({row['customer_name'] for row in applied['rows']}, {'ダミー顧客乙'})
        self.assertEqual(scheduled['rows'][0]['barcode'], 'BC-A')
        self.assertEqual(applied['rows'][0]['barcode'], 'BC-B')
        limited = dict(self.data, customers=[dict(id=1, name='ダミー顧客甲')])
        self.assertEqual(r.wearer_transfer_list(self.path, limited, dict(kind='applied'))['total'], 0)
        self.assertEqual(r.wearer_transfer_list(self.path, limited, dict(kind='scheduled'))['total'], 1)

    def test_cancel_schedule_keeps_wearer_and_relabel(self):
        contract_a, wearer_a = self.seed_wearer()
        _contract_b, wearer_b = self.seed_wearer(name='異動花子', code='T2', site_id='site-b')
        unit, loan = self.issue(wearer_a, contract_a, 'BC-SCH')
        future = (date.today() + timedelta(days=6)).isoformat()
        saved = self.transfer('BC-SCH', future, 'site-b', wearer_b)
        self.cancel(saved['id'])
        self.assertEqual(self.loan_row(loan)['wearer_id'], wearer_a)
        self.assertEqual(int(self.unit_row(unit)['relabel_needed'] or 0), 0)
        self.assertEqual(self.unit_row(unit)['barcode'], 'BC-SCH')
        self.assertEqual(r.wearer_transfer_list(self.path, self.data, dict(kind='scheduled'))['total'], 0)

    def test_cancel_applied_restores_wearer_and_unreissued_relabel(self):
        contract_a, wearer_a = self.seed_wearer()
        _contract_b, wearer_b = self.seed_wearer(name='異動花子', code='T2', site_id='site-b')
        unit_keep, loan_keep = self.issue(wearer_a, contract_a, 'BC-KEEP')
        unit_reissue, loan_reissue = self.issue(wearer_a, contract_a, 'BC-RE')
        saved_keep = self.transfer('BC-KEEP', date.today().isoformat(), 'site-b', wearer_b)
        saved_reissue = self.transfer('BC-RE', date.today().isoformat(), 'site-b', wearer_b)
        unit = self.unit_row(unit_reissue)
        self.save(dict(
            entity='unit', id=unit_reissue, customer_id=1, version=unit['version'],
            barcode='BC-RE-NEW', customer_product_id=10, size='M', status='待機',
            acquired_date=unit.get('acquired_date') or '', notes=unit.get('notes') or '',
            ownership=unit.get('ownership') or '未確認',
            relabel_needed=1,
        ))
        self.assertEqual(int(self.unit_row(unit_reissue)['relabel_needed'] or 0), 0)
        self.cancel(saved_keep['id'])
        self.assertEqual(self.loan_row(loan_keep)['wearer_id'], wearer_a)
        self.assertEqual(int(self.unit_row(unit_keep)['relabel_needed'] or 0), 0)
        self.assertEqual(self.unit_row(unit_keep)['barcode'], 'BC-KEEP')
        self.cancel(saved_reissue['id'])
        self.assertEqual(self.loan_row(loan_reissue)['wearer_id'], wearer_a)
        self.assertEqual(int(self.unit_row(unit_reissue)['relabel_needed'] or 0), 0)
        self.assertEqual(self.unit_row(unit_reissue)['barcode'], 'BC-RE-NEW')
        self.assertEqual(r.wearer_transfer_list(self.path, self.data, dict(kind='applied'))['total'], 0)

    def test_cannot_cancel_when_later_applied_transfer_exists(self):
        contract_a, wearer_a = self.seed_wearer()
        _c_b, wearer_b = self.seed_wearer(name='異動花子', code='T2', site_id='site-b')
        _c_c, wearer_c = self.seed_wearer(name='異動次郎', code='T3', site_id='site-c')
        unit, loan = self.issue(wearer_a, contract_a, 'BC-CHAIN')
        first = self.transfer('BC-CHAIN', date.today().isoformat(), 'site-b', wearer_b)
        second = self.transfer('BC-CHAIN', date.today().isoformat(), 'site-c', wearer_c)
        with self.assertRaises(ValueError) as raised:
            self.cancel(first['id'])
        self.assertIn('先に後の異動を取り消してください', str(raised.exception))
        self.assertEqual(self.loan_row(loan)['wearer_id'], wearer_c)
        self.cancel(second['id'])
        self.assertEqual(self.loan_row(loan)['wearer_id'], wearer_b)
        self.cancel(first['id'])
        self.assertEqual(self.loan_row(loan)['wearer_id'], wearer_a)
        self.assertEqual(self.unit_row(unit)['barcode'], 'BC-CHAIN')

    def test_cannot_cancel_when_wearer_was_changed_after_apply(self):
        contract_a, wearer_a = self.seed_wearer()
        _c_b, wearer_b = self.seed_wearer(name='異動花子', code='T2', site_id='site-b')
        _c_c, wearer_c = self.seed_wearer(name='異動次郎', code='T3', site_id='site-c')
        unit, loan = self.issue(wearer_a, contract_a, 'BC-HAND')
        saved = self.transfer('BC-HAND', date.today().isoformat(), 'site-b', wearer_b)
        with sqlite3.connect(self.path) as conn:
            conn.execute('UPDATE loans SET wearer_id=? WHERE id=?', (wearer_c, loan))
            conn.commit()
        with self.assertRaises(ValueError) as raised:
            self.cancel(saved['id'])
        self.assertIn('登録先が異動先の着用者と違うため取り消せません', str(raised.exception))
        self.assertEqual(self.loan_row(loan)['wearer_id'], wearer_c)
        self.assertEqual(self.unit_row(unit)['barcode'], 'BC-HAND')

    def test_rejects_unused_other_customer_retired_and_self(self):
        contract_a, wearer_a = self.seed_wearer()
        _c_b, wearer_b = self.seed_wearer(name='異動花子', code='T2', site_id='site-b')
        _c_r, retired = self.seed_wearer(name='退職済', code='T9', site_id='site-b')
        row = self.wearer_row(retired)
        self.save(dict(row, entity='wearer', status='退職', left_date=date.today().isoformat(), contract_ids=row.get('contract_ids') or []))
        _c2, other = self.seed_wearer(customer_id=2, name='乙着用', code='T8', site_id='site-d', handle_id=20)
        unit, loan = self.issue(wearer_a, contract_a, 'BC-INUSE')
        idle = self.save(dict(
            entity='unit', customer_id=1, barcode='BC-IDLE', customer_product_id=10,
            size='M', status='待機',
        ))['id']
        returned_unit, returned_loan = self.issue(wearer_a, contract_a, 'BC-RET')
        returned = self.loan_row(returned_loan)
        self.save(dict(
            entity='loan', action='return', id=returned_loan,
            version=returned['version'], returned_date='2026-11-20',
        ))
        unreturned_unit, unreturned_loan = self.issue(wearer_a, contract_a, 'BC-UNRET')
        with sqlite3.connect(self.path) as conn:
            conn.execute('UPDATE units SET unreturned=1 WHERE id=?', (unreturned_unit,))
            conn.commit()
        today = date.today().isoformat()
        with self.assertRaises(ValueError) as missing:
            r.unit_transfer_lookup(self.path, self.data, dict(customer_id=1, barcode='BC-NONE'))
        self.assertIn('見つからない番号です', str(missing.exception))
        with self.assertRaises(ValueError) as idle_err:
            self.transfer('BC-IDLE', today, 'site-b', wearer_b)
        self.assertIn('使用中でない番号です', str(idle_err.exception))
        with self.assertRaises(ValueError) as ret_err:
            r.unit_transfer_lookup(self.path, self.data, dict(customer_id=1, barcode='BC-RET'))
        self.assertIn('使用中でない番号です', str(ret_err.exception))
        with self.assertRaises(ValueError) as unret_err:
            self.transfer('BC-UNRET', today, 'site-b', wearer_b)
        self.assertIn('使用中でない番号です', str(unret_err.exception))
        with self.assertRaises(ValueError) as other_err:
            self.transfer('BC-INUSE', today, 'site-d', other)
        self.assertTrue(
            '同じ顧客の着用者を選んでください' in str(other_err.exception)
            or 'この顧客の拠点を選択してください' in str(other_err.exception)
        )
        with self.assertRaises(ValueError) as retired_err:
            self.transfer('BC-INUSE', today, 'site-b', retired)
        self.assertIn('退職した着用者へは異動できません', str(retired_err.exception))
        with self.assertRaises(ValueError) as self_err:
            self.transfer('BC-INUSE', today, 'site-a', wearer_a)
        self.assertIn('今の着用者以外を選んでください', str(self_err.exception))
        self.assertEqual(self.loan_row(loan)['wearer_id'], wearer_a)
        self.assertEqual(self.unit_row(unit)['barcode'], 'BC-INUSE')
        self.assertEqual(self.unit_row(idle)['status'], '待機')
        self.assertIsNone(self.loan_row(unreturned_loan)['returned_date'])

    def test_due_cancels_when_not_in_use_or_destination_retired(self):
        contract_a, wearer_a = self.seed_wearer()
        _c_b, wearer_b = self.seed_wearer(name='異動花子', code='T2', site_id='site-b')
        unit, loan = self.issue(wearer_a, contract_a, 'BC-DUE')
        future = (date.today() + timedelta(days=8)).isoformat()
        self.transfer('BC-DUE', future, 'site-b', wearer_b)
        returned = self.loan_row(loan)
        self.save(dict(
            entity='loan', action='return', id=loan,
            version=returned['version'], returned_date=date.today().isoformat(),
        ))
        due = date.today().isoformat()
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                "UPDATE unit_transfers SET transfer_date=? WHERE unit_id=? AND status='scheduled'",
                (due, unit),
            )
            conn.commit()
        r.apply_due_unit_transfers(self.path)
        self.assertEqual(r.wearer_transfer_list(self.path, self.data, dict(kind='scheduled'))['total'], 0)
        self.assertEqual(r.wearer_transfer_list(self.path, self.data, dict(kind='applied'))['total'], 0)
        self.assertEqual(int(self.unit_row(unit)['relabel_needed'] or 0), 0)

        unit2, loan2 = self.issue(wearer_a, contract_a, 'BC-RETIRE')
        self.transfer('BC-RETIRE', future, 'site-b', wearer_b)
        dest = self.wearer_row(wearer_b)
        self.save(dict(dest, entity='wearer', status='退職', left_date=date.today().isoformat(), contract_ids=dest.get('contract_ids') or []))
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                "UPDATE unit_transfers SET transfer_date=? WHERE unit_id=? AND status='scheduled'",
                (due, unit2),
            )
            conn.commit()
        r.apply_due_unit_transfers(self.path)
        self.assertEqual(self.loan_row(loan2)['wearer_id'], wearer_a)
        self.assertEqual(int(self.unit_row(unit2)['relabel_needed'] or 0), 0)
        self.assertEqual(r.wearer_transfer_list(self.path, self.data, dict(kind='scheduled'))['total'], 0)
        self.assertEqual(r.wearer_transfer_list(self.path, self.data, dict(kind='applied'))['total'], 0)

    def test_cannot_save_when_destination_has_no_usable_contract(self):
        contract_a, wearer_a = self.seed_wearer()
        wearer_b = self.save(dict(
            entity='wearer', customer_id=1, employee_code='T2', name='契約なし',
            status='在籍', contract_ids=[], site_id='site-b',
        ))['id']
        unit, loan = self.issue(wearer_a, contract_a, 'BC-NOCON')
        with self.assertRaises(ValueError) as raised:
            self.transfer('BC-NOCON', date.today().isoformat(), 'site-b', wearer_b)
        self.assertIn('使える契約を決められません', str(raised.exception))
        self.assertEqual(self.loan_row(loan)['wearer_id'], wearer_a)
        self.assertEqual(int(self.unit_row(unit)['relabel_needed'] or 0), 0)

    def test_warehouse_cannot_transfer(self):
        contract_a, wearer_a = self.seed_wearer()
        _c_b, wearer_b = self.seed_wearer(name='異動花子', code='T2', site_id='site-b')
        self.issue(wearer_a, contract_a, 'BC-WH')
        with self.assertRaises(PermissionError):
            r.unit_transfer(self.path, self.data, self.warehouse, dict(
                action='transfer', customer_id=1, barcode='BC-WH',
                transfer_date=date.today().isoformat(), to_site_id='site-b', to_wearer_id=wearer_b,
            ))

    def test_wearer_transfer_leave_and_return_still_work(self):
        contract, wearer = self.seed_wearer()
        unit, loan = self.issue(wearer, contract, 'BC-KEEP-LEAVE')
        row = self.wearer_row(wearer)
        r.wearer_transfer(self.path, self.data, self.owner, dict(
            action='transfer', customer_id=1, wearer_id=wearer,
            version=row['version'], transfer_date=date.today().isoformat(), to_site_id='site-b',
        ))
        self.assertEqual(self.wearer_row(wearer)['site_id'], 'site-b')
        listed = r.wearer_transfer_list(self.path, self.data, dict(kind='applied'))
        self.assertEqual(listed['rows'][0]['kind'], 'wearer')
        self.assertEqual(listed['rows'][0]['barcode'], '')
        returned = self.loan_row(loan)
        self.save(dict(
            entity='loan', action='return', id=loan,
            version=returned['version'], returned_date=date.today().isoformat(),
        ))
        self.assertIsNotNone(self.loan_row(loan)['returned_date'])
        edited = self.wearer_row(wearer)
        r.wearer_leave(self.path, self.data, self.owner, dict(
            action='leave', customer_id=1, wearer_id=wearer,
            version=edited['version'], left_date=date.today().isoformat(),
        ))
        self.assertEqual(self.wearer_row(wearer)['status'], '退職')
        self.assertEqual(self.unit_row(unit)['barcode'], 'BC-KEEP-LEAVE')


class UnitTransferHttpTest(unittest.TestCase):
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
            self.wearer = rental_management.save(self.rental, data, owner, dict(
                entity='wearer', customer_id=1, employee_code='E1', name='ダミー太郎',
                status='在籍', contract_ids=[contract],
            ))['id']
        finally:
            desk.close()

        class Handler(server.Handler):
            def session_user(self, c, apply_view_as=True):
                self.real_user = None
                self.view_as = None
                role = self.headers.get('X-Test-Role')
                user = dict(id=1, name='検証者', role=role, manage=0, must_change=0) if role else None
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
        for item in self.patches:
            item.start()
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        for item in reversed(self.patches):
            item.stop()
        self.fixture.tearDown()

    def request(self, path, role=None, body=None):
        headers = {}
        if role:
            headers['X-Test-Role'] = role
        headers['X-Desk-Request'] = '1'
        if body is not None:
            headers['Content-Type'] = 'application/json'
            headers['Origin'] = self.url
        req = Request(self.url + path, data=json.dumps(body).encode() if body is not None else None, headers=headers)
        try:
            with urlopen(req, timeout=5) as response:
                return response.status, response.read()
        except HTTPError as err:
            return err.code, err.read()

    def test_warehouse_cannot_write_unit_transfer(self):
        code, _body = self.request('/api/rental/unit_transfer', 'warehouse', dict(
            action='transfer', customer_id=1, barcode='BC-NONE',
            transfer_date=date.today().isoformat(), to_site_id='site-b', to_wearer_id=self.wearer,
        ))
        self.assertEqual(code, 403)
        code, body = self.request('/api/rental/unit_transfer_lookup?customer_id=1&barcode=BC-NONE', 'warehouse')
        self.assertEqual(code, 400, body)
        payload = json.loads(body)
        self.assertIn('見つからない番号です', payload.get('error') or '')


if __name__ == '__main__':
    unittest.main()
