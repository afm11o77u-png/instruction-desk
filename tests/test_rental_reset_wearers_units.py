"""着用者・個体・貸与だけを消す検証用の全消去（ダミーデータのみ）。"""
import json
import sqlite3
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from rental_management import service as r


def seed(path):
    now = '2026-06-01T00:00:00'
    with r.connection(path) as c:
        contract_id = c.execute(
            "INSERT INTO contracts(customer_id,name,kind,start_date,created_at,updated_at) "
            "VALUES(1,'検証契約','個人レンタル','2026-01-01',?,?)",
            (now, now),
        ).lastrowid
        c.execute(
            'INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)',
            (contract_id, 10, 1, 2),
        )
        wearer_ids = []
        for code, name, kid in (('E1', '山田', 'K1'), ('E2', '佐藤', 'K2')):
            wearer_id = c.execute(
                "INSERT INTO wearers(customer_id,employee_code,name,created_at,updated_at) VALUES(1,?,?,?,?)",
                (code, name, now, now),
            ).lastrowid
            wearer_ids.append(wearer_id)
            c.execute('INSERT INTO wearer_contracts(wearer_id,contract_id) VALUES(?,?)', (wearer_id, contract_id))
            c.execute(
                "INSERT INTO wearer_legacy(wearer_id,kid,old_customer_code,personal_code,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?)",
                (wearer_id, kid, 'OLD1', 'P' + code, now, now),
            )
        unit_id = c.execute(
            "INSERT INTO units(customer_id,asset_code,barcode,customer_product_id,product_id,size,created_at,updated_at) "
            "VALUES(1,'RU-00000001','BC-DUMMY-1',10,1,'M',?,?)",
            (now, now),
        ).lastrowid
        c.execute(
            "INSERT INTO unit_legacy(unit_id,payload,created_at,updated_at) VALUES(?,?,?,?)",
            (unit_id, '{"dummy":true}', now, now),
        )
        loan_id = c.execute(
            "INSERT INTO loans(customer_id,unit_id,wearer_id,contract_id,issued_date,issued_snapshot,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (1, unit_id, wearer_ids[0], contract_id, '2026-06-01', '{}', now, now),
        ).lastrowid
        for entity, ident in (
            ('wearer', wearer_ids[0]),
            ('unit', unit_id),
            ('loan', loan_id),
            ('contract', contract_id),
        ):
            c.execute(
                "INSERT INTO events(customer_id,entity,entity_id,action,actor,at,payload) VALUES(1,?,?,'登録','検証',?,?)",
                (entity, ident, now, '{}'),
            )
        c.execute(
            "INSERT INTO legacy_import_customer_map(old_code,customer_id,site_id,updated_at) VALUES('OLD1',1,'site-dummy',?)",
            (now,),
        )
        c.execute(
            "INSERT INTO legacy_idcode_product_map(customer_id,old_product_code,customer_product_id,updated_at) "
            "VALUES(1,'OP-DUMMY',10,?)",
            (now,),
        )
        c.execute(
            "INSERT INTO legacy_idcode_size_map(customer_id,old_product_code,old_size,size,updated_at) "
            "VALUES(1,'OP-DUMMY','旧M','M',?)",
            (now,),
        )
        c.execute(
            "INSERT INTO legacy_idcode_skipped_records("
            "customer_id,wearer_id,wearer_name,employee_code,site_name,kid,service_label,"
            "barcode,old_product_code,old_product_name,old_size,imported_at) "
            "VALUES(1,?,'山田','E1','本店','K1','レンタル','BC-SKIP-DUMMY','OP-SKIP','旧商品','M',?)",
            (wearer_ids[0], now),
        )
        c.commit()


def counts(path):
    names = (
        'wearers', 'wearer_contracts', 'wearer_legacy', 'units', 'unit_legacy', 'loans',
        'contracts', 'contract_lines', 'legacy_import_customer_map',
        'legacy_idcode_product_map', 'legacy_idcode_size_map', 'legacy_idcode_skipped_records',
    )
    with r.connection(path) as c:
        out = {name: c.execute('SELECT COUNT(*) FROM ' + name).fetchone()[0] for name in names}
        out['events_wearer_unit_loan'] = c.execute(
            "SELECT COUNT(*) FROM events WHERE entity IN ('wearer','unit','loan')"
        ).fetchone()[0]
        out['events_contract'] = c.execute(
            "SELECT COUNT(*) FROM events WHERE entity='contract' AND actor='検証'"
        ).fetchone()[0]
        out['contract_name'] = c.execute("SELECT name FROM contracts WHERE name='検証契約'").fetchone()[0]
        out['customer_map'] = c.execute(
            'SELECT site_id FROM legacy_import_customer_map WHERE old_code=?', ('OLD1',)
        ).fetchone()[0]
        out['size_map'] = c.execute(
            "SELECT size FROM legacy_idcode_size_map WHERE old_product_code='OP-DUMMY' AND old_size='旧M'"
        ).fetchone()[0]
        out['schema'] = c.execute("SELECT value FROM rental_meta WHERE key='schema_version'").fetchone()[0]
        out['fk'] = list(c.execute('PRAGMA foreign_key_check'))
    return out


def kept_snapshot(path):
    """全消去が触ってはいけない行と、消す対象の件数。契約の同期で増える行は含めない。"""
    with r.connection(path) as c:
        names = ('wearers', 'wearer_contracts', 'wearer_legacy', 'units', 'unit_legacy', 'loans')
        out = {name: c.execute('SELECT COUNT(*) FROM ' + name).fetchone()[0] for name in names}
        out['kept_contract'] = c.execute("SELECT COUNT(*) FROM contracts WHERE name='検証契約'").fetchone()[0]
        out['kept_line'] = c.execute(
            "SELECT COUNT(*) FROM contract_lines WHERE contract_id="
            "(SELECT id FROM contracts WHERE name='検証契約')"
        ).fetchone()[0]
        out['customer_map'] = c.execute(
            "SELECT COUNT(*) FROM legacy_import_customer_map WHERE old_code='OLD1'"
        ).fetchone()[0]
        out['product_map'] = c.execute(
            "SELECT COUNT(*) FROM legacy_idcode_product_map WHERE old_product_code='OP-DUMMY'"
        ).fetchone()[0]
        out['size_map'] = c.execute(
            "SELECT COUNT(*) FROM legacy_idcode_size_map WHERE old_size='旧M'"
        ).fetchone()[0]
    return out


class ResetWearersUnitsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        self.backup = Path(self.temp.name) / 'reset-backups'
        r.initialize(self.path)
        seed(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.admin = dict(id=2, name='管理者', role='sales', manage=1, must_change=0)
        self.sales = dict(id=3, name='営業', role='sales', manage=0, must_change=0)

    def tearDown(self):
        self.temp.cleanup()

    def test_rejects_without_owner_power_or_confirm_and_keeps_rows(self):
        before = counts(self.path)
        with self.assertRaises(PermissionError):
            r.reset_wearers_units(
                self.path, {'confirm': '全消去'}, backup_dir=self.backup, user=self.sales,
            )
        with self.assertRaises(PermissionError):
            r.reset_wearers_units(
                self.path, {'confirm': '全消去'}, backup_dir=self.backup,
                user=self.owner, view_as='sales',
            )
        for confirm in ('消去', '全消去 ', True, None):
            with self.assertRaises(ValueError):
                r.reset_wearers_units(
                    self.path, {'confirm': confirm}, backup_dir=self.backup, user=self.owner,
                )
        with self.assertRaises(ValueError):
            r.reset_wearers_units(self.path, {}, backup_dir=self.backup, user=self.owner)
        self.assertEqual(counts(self.path), before)
        self.assertEqual(list(self.backup.glob('*.sqlite3')), [])

    def test_deletes_only_wearers_units_loans_after_backup(self):
        result = r.reset_wearers_units(
            self.path, {'confirm': '全消去'}, backup_dir=self.backup, user=self.owner,
        )
        self.assertEqual(result['deleted'], {'wearers': 2, 'units': 1, 'loans': 1})
        self.assertTrue(result['backup'].startswith('rental-before-reset-wearers-units-'))
        self.assertTrue(result['backup'].endswith('.sqlite3'))
        self.assertNotIn('/', result['backup'])
        backup_file = self.backup / result['backup']
        self.assertTrue(backup_file.is_file())
        backed = counts(backup_file)
        self.assertEqual(backed['wearers'], 2)
        self.assertEqual(backed['units'], 1)
        self.assertEqual(backed['loans'], 1)
        self.assertEqual(backed['contracts'], 1)
        live = counts(self.path)
        for name in ('wearers', 'wearer_contracts', 'wearer_legacy', 'units', 'unit_legacy', 'loans', 'legacy_idcode_skipped_records'):
            self.assertEqual(live[name], 0, name)
        self.assertEqual(live['events_wearer_unit_loan'], 0)
        self.assertEqual(live['events_contract'], 1)
        self.assertEqual(live['contracts'], 1)
        self.assertEqual(live['contract_lines'], 1)
        self.assertEqual(live['contract_name'], '検証契約')
        self.assertEqual(live['legacy_import_customer_map'], 1)
        self.assertEqual(live['legacy_idcode_product_map'], 1)
        self.assertEqual(live['legacy_idcode_size_map'], 1)
        self.assertEqual(live['customer_map'], 'site-dummy')
        self.assertEqual(live['size_map'], 'M')
        self.assertEqual(live['schema'], '7')
        self.assertEqual(live['fk'], [])

    def test_admin_cannot_reset_wearers_units(self):
        before = counts(self.path)
        with self.assertRaises(PermissionError) as caught:
            r.reset_wearers_units(
                self.path, {'confirm': '全消去'}, backup_dir=self.backup, user=self.admin,
            )
        self.assertIn('主管理者', str(caught.exception))
        self.assertEqual(counts(self.path), before)
        self.assertEqual(list(self.backup.glob('*.sqlite3')), [])

    def test_owner_can_reset_when_optional_legacy_tables_are_missing(self):
        with r.connection(self.path) as c:
            c.execute('DROP TABLE unit_legacy')
            c.execute('DROP TABLE wearer_legacy')
            c.commit()
        result = r.reset_wearers_units(
            self.path, {'confirm': '全消去'}, backup_dir=self.backup, user=self.owner,
        )
        self.assertEqual(result['deleted']['wearers'], 2)
        self.assertTrue((self.backup / result['backup']).is_file())
        with r.connection(self.path) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM wearers').fetchone()[0], 0)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM units').fetchone()[0], 0)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM loans').fetchone()[0], 0)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM wearer_contracts').fetchone()[0], 0)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM contracts').fetchone()[0], 1)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM contract_lines').fetchone()[0], 1)
            self.assertIsNone(c.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='unit_legacy'"
            ).fetchone())


class ResetWearersUnitsHTTPTest(unittest.TestCase):
    def setUp(self):
        import test_web_request_settings as fixtures
        import server
        self.fixture = fixtures.SettingsTest()
        self.fixture.setUp()
        self.root = Path(self.fixture.tmp.name)
        self.desk = self.root / 'desk.sqlite3'
        target = sqlite3.connect(self.desk)
        self.fixture.c.backup(target)
        target.close()
        self.rental = self.root / 'rental.sqlite3'
        r.initialize(self.rental)
        seed(self.rental)
        self.stock_before = self.fixture.path.read_bytes()

        class Handler(server.Handler):
            def session_user(self, c, apply_view_as=True):
                role = self.headers.get('X-Test-Role')
                manage = int(self.headers.get('X-Test-Manage') or '0')
                user = dict(id=1, name='検証者', role=role, manage=manage, must_change=0) if role else None
                self.real_user = user
                self.view_as = self.headers.get('X-Test-View-As') or None
                if apply_view_as and self.view_as and user:
                    from auth import mask_for_view_as
                    return mask_for_view_as(user, self.view_as)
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
            patch.object(server, 'ROOT', self.root),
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

    def request(self, role=None, body=None, manage=0, view_as=None):
        headers = {'X-Desk-Request': '1', 'Origin': self.url, 'Content-Type': 'application/json'}
        if role:
            headers['X-Test-Role'] = role
        headers['X-Test-Manage'] = str(manage)
        if view_as:
            headers['X-Test-View-As'] = view_as
        req = Request(
            self.url + '/api/rental/reset_wearers_units',
            data=json.dumps(body if body is not None else {}).encode(),
            headers=headers,
        )
        try:
            with urlopen(req, timeout=10) as response:
                return response.status, json.loads(response.read().decode())
        except HTTPError as error:
            try:
                payload = json.loads(error.read().decode())
            except Exception:
                payload = {}
            return error.code, payload

    def test_forbidden_without_owner_power_and_during_view_as(self):
        before = kept_snapshot(self.rental)
        code, _ = self.request('sales', {'confirm': '全消去'})
        self.assertEqual(code, 403)
        code, _ = self.request('warehouse', {'confirm': '全消去'})
        self.assertEqual(code, 403)
        code, _ = self.request('floor', {'confirm': '全消去'})
        self.assertEqual(code, 403)
        code, body = self.request('sales', {'confirm': '全消去'}, manage=1)
        self.assertEqual(code, 403)
        self.assertIn('主管理者', body.get('error', ''))
        code, _ = self.request('owner', {'confirm': '全消去'}, view_as='sales')
        self.assertEqual(code, 403)
        code, _ = self.request(None, {'confirm': '全消去'})
        self.assertEqual(code, 401)
        self.assertEqual(kept_snapshot(self.rental), before)
        self.assertEqual(list((self.root / 'data' / 'backups').glob('*.sqlite3')), [])
        self.assertEqual(self.stock_before, self.fixture.path.read_bytes())

    def test_bad_confirm_is_400_and_does_not_backup_or_delete(self):
        before = kept_snapshot(self.rental)
        code, body = self.request('owner', {'confirm': '消去'})
        self.assertEqual(code, 400)
        self.assertIn('全消去', body.get('error', ''))
        self.assertEqual(kept_snapshot(self.rental), before)
        self.assertEqual(list((self.root / 'data' / 'backups').glob('*.sqlite3')), [])

    def test_owner_reset_returns_counts_and_backup_name(self):
        code, body = self.request('owner', {'confirm': '全消去'})
        self.assertEqual(code, 200, body)
        self.assertEqual(body['deleted'], {'wearers': 2, 'units': 1, 'loans': 1})
        backup = self.root / 'data' / 'backups' / body['backup']
        self.assertTrue(backup.is_file())
        self.assertEqual(counts(backup)['wearers'], 2)
        self.assertEqual(counts(backup)['units'], 1)
        self.assertEqual(counts(backup)['loans'], 1)
        self.assertEqual(counts(backup)['contract_name'], '検証契約')
        live = kept_snapshot(self.rental)
        for name in ('wearers', 'wearer_contracts', 'wearer_legacy', 'units', 'unit_legacy', 'loans'):
            self.assertEqual(live[name], 0, name)
        self.assertEqual(live['kept_contract'], 1)
        self.assertEqual(live['kept_line'], 1)
        self.assertEqual(live['customer_map'], 1)
        self.assertEqual(live['product_map'], 1)
        self.assertEqual(live['size_map'], 1)
        self.assertEqual(self.stock_before, self.fixture.path.read_bytes())


class ResetWearersUnitsUiTest(unittest.TestCase):
    def test_button_sits_under_import_blocks_and_dialog_names_what_stays(self):
        root = Path(__file__).resolve().parents[1]
        html = (root / 'rental_management' / 'index.html').read_text(encoding='utf-8')
        app = (root / 'rental_management' / 'app.js').read_text(encoding='utf-8')
        section = html.split('id="legacy-import"', 1)[1].split('</section>', 1)[0]
        self.assertLess(section.index('id="idcode-import-result"'), section.index('id="wearer-reset-open"'))
        self.assertIn('着用者・バーコード・貸与を全消去', section)
        dialog = html.split('id="wearer-reset-dialog"', 1)[1].split('</dialog>', 1)[0]
        self.assertIn('消去するのは着用者・個体・貸与です。顧客・契約・対応付け記憶は残します。', dialog)
        self.assertIn('id="wearer-reset-confirm"', dialog)
        self.assertIn('disabled', dialog)
        self.assertIn("/rental/app.js?v=20261231_import_contract_changes", html)
        self.assertIn("!== '全消去'", app)
        self.assertIn('/api/rental/reset_wearers_units', app)

    def test_confirm_field_locks_the_run_button(self):
        import subprocess
        root = Path(__file__).resolve().parents[1]
        check = subprocess.run(['node', '-e', "require('jsdom')"], cwd=root, capture_output=True, text=True)
        if check.returncode != 0:
            install = subprocess.run(
                ['npm', 'install', '--no-save', 'jsdom@24'],
                cwd=root, capture_output=True, text=True,
            )
            if install.returncode != 0:
                self.fail(install.stdout + install.stderr)
        result = subprocess.run(
            ['node', str(root / 'tests' / 'test_rental_reset_wearers_units_dom.js')],
            cwd=root, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('ok', result.stdout)


if __name__ == '__main__':
    unittest.main()
