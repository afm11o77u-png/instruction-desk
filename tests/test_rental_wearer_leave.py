"""着用者一覧の退社・退社予定・退職時の使用中注釈（ダミーデータのみ）。"""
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


class WearerLeaveServiceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.warehouse = dict(id=2, name='倉庫', role='warehouse', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='ダミー顧客甲')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M', 'L'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='')],
            sites=[dict(id='site-a', customer_id=1, name='本店')],
            presets=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body, user=None):
        return r.save(self.path, self.data, user or self.owner, body)

    def get(self, entity, **params):
        query = dict(entity=entity, customer_id=1, **params)
        return r.get(self.path, self.data, query)

    def roster(self, **params):
        query = dict(customer_id=1, **params)
        return r.wearer_roster(self.path, self.data, query)

    def wearer_row(self, wearer_id):
        return self.get('wearers', id=wearer_id)['rows'][0]

    def unit_flag(self, unit_id):
        return int(self.get('units', id=unit_id)['rows'][0]['unreturned'] or 0)

    def loan_row(self, loan_id):
        return self.get('loans', id=loan_id)['rows'][0]

    def backups(self, prefix):
        folder = Path(self.temp.name) / 'backups'
        if not folder.is_dir():
            return []
        return sorted(folder.glob(prefix + '-*.sqlite3'))

    def seed_rental(self, name='退社太郎', code='L1'):
        contract = self.save(dict(
            entity='contract', customer_id=1, name='夏契約', kind='個人レンタル',
            service_type='レンタル', start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=5)],
        ))['id']
        wearer = self.save(dict(
            entity='wearer', customer_id=1, employee_code=code, name=name,
            status='在籍', contract_ids=[contract], site_id='site-a',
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

    def leave(self, wearer_id, left_date, action='leave'):
        row = self.wearer_row(wearer_id)
        return r.wearer_leave(self.path, self.data, self.owner, dict(
            action=action, customer_id=1, wearer_id=wearer_id,
            version=row['version'], left_date=left_date,
        ))

    def test_leave_today_sets_retired_and_marks_unreturned(self):
        contract, wearer = self.seed_rental()
        unit_in_use, loan_in_use = self.issue(wearer, contract, 'BC-IN')
        unit_returned, loan_returned = self.issue(wearer, contract, 'BC-RET')
        unit_already, loan_already = self.issue(wearer, contract, 'BC-UNRET')
        returned = self.loan_row(loan_returned)
        self.save(dict(
            entity='loan', action='return', id=loan_returned,
            version=returned['version'], returned_date='2026-11-20',
        ))
        with sqlite3.connect(self.path) as conn:
            conn.execute('UPDATE units SET unreturned=1 WHERE id=?', (unit_already,))
            conn.commit()
        today = date.today().isoformat()
        result = self.leave(wearer, today)
        self.assertEqual(result['status'], '退職')
        self.assertEqual(result['left_date'], today)
        row = self.wearer_row(wearer)
        self.assertEqual(row['status'], '退職')
        self.assertEqual(row['left_date'], today)
        self.assertEqual(row.get('leave_scheduled_date') or '', '')
        self.assertEqual(self.unit_flag(unit_in_use), 1)
        self.assertIsNone(self.loan_row(loan_in_use)['returned_date'])
        self.assertEqual(self.unit_flag(unit_returned), 0)
        self.assertEqual(self.loan_row(loan_returned)['returned_date'], '2026-11-20')
        self.assertEqual(self.unit_flag(unit_already), 1)
        self.assertIsNone(self.loan_row(loan_already)['returned_date'])
        self.assertTrue(self.backups('rental-before-wearer-leave'))

    def test_leave_past_date_and_cleaning_assign_marks_unreturned(self):
        cleaning = self.save(dict(
            entity='contract', customer_id=1, name='洗濯契約', kind='その他',
            service_type='クリーニングのみ', start_date='2026-01-01', active=True,
            lines=[dict(customer_product_id=10, quantity=2)],
        ))['id']
        wearer = self.save(dict(
            entity='wearer', customer_id=1, employee_code='CL1', name='着用登録者',
            status='在籍', contract_ids=[cleaning],
        ))['id']
        unit = self.save(dict(
            entity='unit', customer_id=1, barcode='BC-CL', customer_product_id=10,
            size='M', status='待機', ownership='顧客所有',
        ))['id']
        loan = self.save(dict(
            entity='loan', action='assign', unit_id=unit, wearer_id=wearer,
            contract_id=cleaning, issued_date='2026-11-01',
        ))['id']
        past = (date.today() - timedelta(days=3)).isoformat()
        self.leave(wearer, past)
        row = self.wearer_row(wearer)
        self.assertEqual(row['status'], '退職')
        self.assertEqual(row['left_date'], past)
        self.assertEqual(self.unit_flag(unit), 1)
        self.assertIsNone(self.loan_row(loan)['returned_date'])

    def test_future_leave_only_saves_schedule(self):
        contract, wearer = self.seed_rental()
        unit, loan = self.issue(wearer, contract, 'BC-FUT')
        future = (date.today() + timedelta(days=10)).isoformat()
        result = self.leave(wearer, future)
        self.assertEqual(result['status'], '在籍')
        self.assertEqual(result['leave_scheduled_date'], future)
        row = self.wearer_row(wearer)
        self.assertEqual(row['status'], '在籍')
        self.assertEqual(row['left_date'], '')
        self.assertEqual(row['leave_scheduled_date'], future)
        self.assertEqual(self.unit_flag(unit), 0)
        self.assertIsNone(self.loan_row(loan)['returned_date'])
        roster = self.roster()
        listed = next(item for item in roster['rows'] if item['id'] == wearer)
        self.assertEqual(listed['leave_scheduled_date'], future)
        self.assertEqual(listed['status'], '在籍')
        self.assertFalse(listed['retired_in_use'])

    def test_schedule_can_be_changed_and_cancelled(self):
        contract, wearer = self.seed_rental()
        unit, loan = self.issue(wearer, contract, 'BC-SCH')
        first = (date.today() + timedelta(days=5)).isoformat()
        second = (date.today() + timedelta(days=12)).isoformat()
        self.leave(wearer, first)
        self.leave(wearer, second)
        row = self.wearer_row(wearer)
        self.assertEqual(row['leave_scheduled_date'], second)
        self.assertEqual(row['status'], '在籍')
        self.leave(wearer, '', action='cancel')
        row = self.wearer_row(wearer)
        self.assertEqual(row['leave_scheduled_date'], '')
        self.assertEqual(row['status'], '在籍')
        self.assertEqual(row['left_date'], '')
        self.assertEqual(self.unit_flag(unit), 0)
        self.assertIsNone(self.loan_row(loan)['returned_date'])

    def test_due_schedule_applies_on_initialize_and_roster_load(self):
        contract, wearer = self.seed_rental()
        unit, loan = self.issue(wearer, contract, 'BC-DUE')
        due = (date.today() - timedelta(days=1)).isoformat()
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                "UPDATE wearers SET leave_scheduled_date=? WHERE id=?",
                (due, wearer),
            )
            conn.commit()
        r.initialize(self.path)
        row = self.wearer_row(wearer)
        self.assertEqual(row['status'], '退職')
        self.assertEqual(row['left_date'], due)
        self.assertEqual(row.get('leave_scheduled_date') or '', '')
        self.assertEqual(self.unit_flag(unit), 1)
        self.assertIsNone(self.loan_row(loan)['returned_date'])
        self.assertTrue(self.backups('rental-before-scheduled-leave'))

        contract2, wearer2 = self.seed_rental(name='一覧反映', code='L2')
        unit2, loan2 = self.issue(wearer2, contract2, 'BC-DUE2')
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                "UPDATE wearers SET leave_scheduled_date=? WHERE id=?",
                (due, wearer2),
            )
            conn.commit()
        listed = next(item for item in self.roster()['rows'] if item['id'] == wearer2)
        self.assertEqual(listed['status'], '退職')
        self.assertEqual(listed['leave_scheduled_date'], '')
        self.assertEqual(self.unit_flag(unit2), 1)
        self.assertIsNone(self.loan_row(loan2)['returned_date'])

        contract3, wearer3 = self.seed_rental(name='発行反映', code='L3')
        unit3, _loan3 = self.issue(wearer3, contract3, 'BC-DUE3')
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                "UPDATE wearers SET leave_scheduled_date=? WHERE id=?",
                (due, wearer3),
            )
            conn.commit()
        loaded = self.get('wearers', id=wearer3)['rows'][0]
        self.assertEqual(loaded['status'], '退職')
        self.assertEqual(loaded['left_date'], due)
        self.assertEqual(self.unit_flag(unit3), 1)

    def test_due_schedule_skips_barcodes_when_already_retired(self):
        contract, wearer = self.seed_rental()
        unit, loan = self.issue(wearer, contract, 'BC-ALREADY')
        due = date.today().isoformat()
        row = self.wearer_row(wearer)
        self.save(dict(row, entity='wearer', status='退職', left_date='2026-11-10'))
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                "UPDATE wearers SET leave_scheduled_date=? WHERE id=?",
                (due, wearer),
            )
            conn.commit()
        r.apply_due_wearer_leaves(self.path)
        after = self.wearer_row(wearer)
        self.assertEqual(after['status'], '退職')
        self.assertEqual(after['left_date'], '2026-11-10')
        self.assertEqual(after.get('leave_scheduled_date') or '', '')
        self.assertEqual(self.unit_flag(unit), 0)
        self.assertIsNone(self.loan_row(loan)['returned_date'])

    def test_edit_to_retired_keeps_barcodes_in_use_and_marks_annotation(self):
        contract, wearer = self.seed_rental()
        unit, loan = self.issue(wearer, contract, 'BC-EDIT')
        row = self.wearer_row(wearer)
        self.save(dict(row, entity='wearer', status='退職', left_date='2026-12-01'))
        after = self.wearer_row(wearer)
        self.assertEqual(after['status'], '退職')
        self.assertEqual(self.unit_flag(unit), 0)
        self.assertIsNone(self.loan_row(loan)['returned_date'])
        listed = next(item for item in self.roster()['rows'] if item['id'] == wearer)
        self.assertTrue(listed['retired_in_use'])
        self.assertEqual(listed['unreturned_count'], 0)

    def test_leave_does_not_annotate_after_marking_unreturned(self):
        contract, wearer = self.seed_rental()
        self.issue(wearer, contract, 'BC-NOTE')
        self.leave(wearer, date.today().isoformat())
        listed = next(item for item in self.roster()['rows'] if item['id'] == wearer)
        self.assertEqual(listed['status'], '退職')
        self.assertFalse(listed['retired_in_use'])
        self.assertEqual(listed['unreturned_count'], 1)

    def test_warehouse_cannot_leave(self):
        _contract, wearer = self.seed_rental()
        row = self.wearer_row(wearer)
        with self.assertRaises(PermissionError):
            r.wearer_leave(self.path, self.data, self.warehouse, dict(
                action='leave', customer_id=1, wearer_id=wearer,
                version=row['version'], left_date=date.today().isoformat(),
            ))

    def test_schema_adds_leave_scheduled_date_with_backup(self):
        legacy = Path(self.temp.name) / 'legacy.sqlite3'
        with sqlite3.connect(legacy) as conn:
            conn.executescript("""
                CREATE TABLE rental_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                INSERT INTO rental_meta VALUES('schema_version','7');
                CREATE TABLE wearers(
                    id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL,
                    employee_code TEXT NOT NULL DEFAULT '',name TEXT NOT NULL,
                    kana TEXT NOT NULL DEFAULT '',site_id TEXT,
                    department TEXT NOT NULL DEFAULT '',contract_id INTEGER,
                    status TEXT NOT NULL DEFAULT '在籍',joined_date TEXT NOT NULL DEFAULT '',
                    left_date TEXT NOT NULL DEFAULT '',size_notes TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',version INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,updated_at TEXT NOT NULL,external_key TEXT UNIQUE
                );
            """)
            conn.execute(
                "INSERT INTO wearers(id,customer_id,name,created_at,updated_at) VALUES(1,1,'旧着用者','t','t')"
            )
            conn.commit()
        r.initialize(legacy)
        with r.connection(legacy) as conn:
            cols = {row[1] for row in conn.execute('PRAGMA table_info(wearers)')}
            self.assertIn('leave_scheduled_date', cols)
            self.assertEqual(
                conn.execute('SELECT leave_scheduled_date FROM wearers WHERE id=1').fetchone()[0],
                '',
            )
        backups = list((Path(self.temp.name) / 'backups').glob('rental-before-leave-scheduled-date-*.sqlite3'))
        self.assertTrue(backups)

    def test_apply_due_does_not_write_when_nothing_is_due(self):
        _contract, wearer = self.seed_rental()
        before = list((Path(self.temp.name) / 'backups').glob('rental-before-scheduled-leave-*.sqlite3')) if (Path(self.temp.name) / 'backups').is_dir() else []
        result = r.apply_due_wearer_leaves(self.path)
        self.assertEqual(result['applied'], 0)
        after = list((Path(self.temp.name) / 'backups').glob('rental-before-scheduled-leave-*.sqlite3')) if (Path(self.temp.name) / 'backups').is_dir() else []
        self.assertEqual(before, after)
        self.assertEqual(self.wearer_row(wearer)['status'], '在籍')


class WearerLeaveHttpTest(unittest.TestCase):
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
            unit = rental_management.save(self.rental, data, owner, dict(
                entity='unit', customer_id=1, barcode='BC-HTTP', customer_product_id=10,
                size='M', status='待機',
            ))['id']
            rental_management.save(self.rental, data, owner, dict(
                entity='loan', action='issue', unit_id=unit, wearer_id=self.wearer,
                contract_id=contract, issued_date='2026-11-01',
            ))
            self.version = rental_management.get(self.rental, data, dict(entity='wearers', id=self.wearer, customer_id=1))['rows'][0]['version']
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

    def test_leave_api_requires_write_and_marks_unreturned(self):
        payload = dict(
            action='leave', customer_id=1, wearer_id=self.wearer,
            version=self.version, left_date=date.today().isoformat(),
        )
        code, _body = self.request('/api/rental/wearer_leave', 'warehouse', payload)
        self.assertEqual(code, 403)
        code, body = self.request('/api/rental/wearer_leave', 'owner', payload)
        self.assertEqual(code, 200, body)
        result = json.loads(body)
        self.assertEqual(result['status'], '退職')
        with sqlite3.connect(self.rental) as conn:
            status, left_date = conn.execute(
                'SELECT status, left_date FROM wearers WHERE id=?', (self.wearer,)
            ).fetchone()
            unreturned = conn.execute(
                "SELECT unreturned FROM units WHERE barcode='BC-HTTP'"
            ).fetchone()[0]
        self.assertEqual(status, '退職')
        self.assertEqual(left_date, date.today().isoformat())
        self.assertEqual(unreturned, 1)


if __name__ == '__main__':
    unittest.main()
