"""顧客単位のユニフォーム管理 ZIP 抽出・取り込み（一時フォルダのみ）。"""
import base64
import io
import json
import shutil
import sqlite3
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import rental_backup as rb
from rental_management import service as rental


NOW = '2026-04-01T00:00:00'


def _stock(path, customers):
    c = sqlite3.connect(str(path))
    c.execute('CREATE TABLE customers(id INTEGER PRIMARY KEY, name TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, phone TEXT NOT NULL DEFAULT \'\')')
    c.executemany('INSERT INTO customers(id, name, phone) VALUES(?,?,?)', customers)
    c.commit()
    c.close()


def _desk(path, orders, names):
    c = sqlite3.connect(str(path))
    c.execute('CREATE TABLE orders(id INTEGER PRIMARY KEY, version INTEGER NOT NULL, payload TEXT NOT NULL)')
    c.execute('''CREATE TABLE customer_product_display_names(
        customer_id INTEGER NOT NULL, customer_product_id INTEGER NOT NULL,
        display_name TEXT NOT NULL, updated_at TEXT NOT NULL,
        PRIMARY KEY(customer_id, customer_product_id))''')
    for oid, payload in orders:
        c.execute('INSERT INTO orders VALUES(?,1,?)', (oid, payload))
    c.executemany(
        'INSERT INTO customer_product_display_names VALUES(?,?,?,?)', names)
    c.commit()
    c.close()


def _contract(c, ident, customer_id, ref, name):
    c.execute(
        'INSERT INTO contracts(id, customer_id, name, kind, start_date, source_ref, external_key, created_at, updated_at) '
        'VALUES(?,?,?,?,?,?,?,?,?)',
        (ident, customer_id, name, '個人レンタル', '2026-01-01', ref, 'common:' + ref, NOW, NOW))


def _wearer(c, ident, customer_id, name, code, contract_id, site, external):
    c.execute(
        'INSERT INTO wearers(id, customer_id, employee_code, name, site_id, contract_id, created_at, updated_at, external_key) '
        'VALUES(?,?,?,?,?,?,?,?,?)',
        (ident, customer_id, code, name, site, contract_id, NOW, NOW, external))


def _unit(c, ident, customer_id, barcode, asset, external):
    c.execute(
        'INSERT INTO units(id, customer_id, asset_code, barcode, customer_product_id, product_id, size, created_at, updated_at, external_key) '
        'VALUES(?,?,?,?,?,?,?,?,?,?)',
        (ident, customer_id, asset, barcode, 10, 1, 'M', NOW, NOW, external))


def _loan(c, ident, customer_id, unit_id, wearer_id, contract_id):
    c.execute(
        'INSERT INTO loans(id, customer_id, unit_id, wearer_id, contract_id, issued_date, issued_snapshot, created_at, updated_at) '
        'VALUES(?,?,?,?,?,?,?,?,?)',
        (ident, customer_id, unit_id, wearer_id, contract_id, '2026-04-01', '{}', NOW, NOW))


def _event(c, customer_id, entity, entity_id, payload):
    c.execute(
        'INSERT INTO events(customer_id, entity, entity_id, action, actor, at, payload) VALUES(?,?,?,?,?,?,?)',
        (customer_id, entity, entity_id, '登録', '主', NOW, payload))


def _legacy(c, customer_id, contract_id, site, old_customer, dept_name, kid, wearer_id, barcode):
    c.execute(
        'INSERT INTO legacy_idcode_product_map(customer_id, old_product_code, customer_product_id, contract_id, updated_at) '
        'VALUES(?,?,?,?,?)',
        (customer_id, 'OP' + str(customer_id), 10, contract_id, NOW))
    c.execute(
        'INSERT INTO legacy_idcode_size_map(customer_id, old_product_code, old_size, size, updated_at) VALUES(?,?,?,?,?)',
        (customer_id, 'OP' + str(customer_id), '9', 'M', NOW))
    c.execute(
        'INSERT INTO legacy_idcode_product_site_map(customer_id, old_product_code, site_id, customer_product_id, contract_id, updated_at) '
        'VALUES(?,?,?,?,?,?)',
        (customer_id, 'OP' + str(customer_id), site, 10, contract_id, NOW))
    c.execute(
        'INSERT INTO legacy_idcode_size_site_map(customer_id, old_product_code, site_id, old_size, size, updated_at) '
        'VALUES(?,?,?,?,?,?)',
        (customer_id, 'OP' + str(customer_id), site, '9', 'M', NOW))
    c.execute(
        'INSERT INTO legacy_idcode_product_service_map(customer_id, service_label, old_product_code, customer_product_id, contract_id, updated_at) '
        'VALUES(?,?,?,?,?,?)',
        (customer_id, 'レンタル', 'OP' + str(customer_id), 10, contract_id, NOW))
    c.execute(
        'INSERT INTO legacy_idcode_product_site_service_map(customer_id, service_label, old_product_code, site_id, customer_product_id, contract_id, updated_at) '
        'VALUES(?,?,?,?,?,?,?)',
        (customer_id, 'レンタル', 'OP' + str(customer_id), site, 10, contract_id, NOW))
    c.execute(
        'INSERT INTO legacy_idcode_site_split_service(customer_id, service_label, old_product_code, updated_at) VALUES(?,?,?,?)',
        (customer_id, 'レンタル', 'OP' + str(customer_id), NOW))
    c.execute(
        'INSERT INTO legacy_import_customer_map(old_code, customer_id, site_id, updated_at) VALUES(?,?,?,?)',
        (old_customer, customer_id, site, NOW))
    c.execute(
        'INSERT INTO legacy_import_department_name_map(site_id, old_code, original_key, name, updated_at) VALUES(?,?,?,?,?)',
        (site, 'D1', 'k', dept_name, NOW))
    if wearer_id:
        c.execute(
            'INSERT INTO wearer_legacy(wearer_id, kid, created_at, updated_at) VALUES(?,?,?,?)',
            (wearer_id, kid, NOW, NOW))
        c.execute(
            'INSERT INTO legacy_idcode_skipped_records(customer_id, wearer_id, wearer_name, barcode, imported_at) VALUES(?,?,?,?,?)',
            (customer_id, wearer_id, '見送り', barcode, NOW))


def build_source(root):
    root.mkdir(parents=True, exist_ok=True)
    rental_path = root / 'rental.sqlite3'
    rental.initialize(rental_path)
    _stock(root / 'stock.sqlite3', [(1, '会社A', 'src-a'), (2, '会社B', 'src-b')])
    _desk(root / 'instructions.sqlite3', [(1, '{"number":"SRC-ORDER"}')], [
        (1, 10, '白衣A', NOW), (1, 11, 'パンツA', NOW), (2, 20, '源泉B表示', NOW),
    ])
    c = sqlite3.connect(str(rental_path))
    c.execute('PRAGMA foreign_keys=ON')
    _contract(c, 10, 1, '1:dep:k1', 'A契約')
    _contract(c, 11, 1, '1:dep:missing', '未一致契約')
    _contract(c, 20, 2, '2:dep:k2', 'B契約')
    c.execute('INSERT INTO contract_lines(contract_id, customer_product_id, product_id, quantity) VALUES(10,10,1,3)')
    c.execute("INSERT INTO contract_custom_lines(contract_id, item_key, display_name) VALUES(10,'cl:source','源泉品')")
    _wearer(c, 1, 1, '山田', 'E1', 10, 'site-a', 'wearer-a')
    _wearer(c, 2, 1, '未一致さん', 'E2', 11, 'site-a', 'wearer-a2')
    _wearer(c, 3, 2, '源泉B', 'EB', 20, 'site-b', 'wearer-src-b')
    c.execute('INSERT INTO wearer_contracts VALUES(1,10)')
    c.execute('INSERT INTO wearer_contracts VALUES(2,11)')
    c.execute('INSERT INTO wearer_contracts VALUES(3,20)')
    _unit(c, 1, 1, 'BC-A', 'AC-A', 'unit-a')
    _unit(c, 2, 1, 'BC-A2', 'AC-A2', 'unit-a2')
    _unit(c, 3, 2, 'BC-SRC-B', 'AC-SRC-B', 'unit-src-b')
    c.execute(
        'INSERT INTO unit_legacy(unit_id, payload, created_at, updated_at) VALUES(1,?, ?, ?)',
        ('{"from":"home"}', NOW, NOW))
    _loan(c, 1, 1, 1, 1, 10)
    _loan(c, 2, 1, 2, 2, 11)
    _loan(c, 3, 2, 3, 3, 20)
    _event(c, 1, 'wearer', 1, '{"who":"yamada"}')
    _event(c, 1, 'loan', 1, '{"loan":1}')
    _event(c, 2, 'wearer', 3, '{"who":"src-b"}')
    _legacy(c, 1, 10, 'site-a', 'OLD-A', '営業部', 'KID-A', 1, 'BC-SKIP')
    _legacy(c, 2, 20, 'site-b', 'OLD-SRC-B', '源泉部署', 'KID-SRC-B', 3, 'BC-SKIP-B')
    c.commit()
    c.close()


def build_dest(root):
    root.mkdir(parents=True, exist_ok=True)
    rental_path = root / 'rental.sqlite3'
    rental.initialize(rental_path)
    _stock(root / 'stock.sqlite3', [(1, '会社A', 'dst-a'), (2, '会社B', 'dst-b')])
    _desk(root / 'instructions.sqlite3', [(7, '{"number":"KEEP-DEST"}')], [
        (1, 10, '古い表示', NOW), (2, 20, '顧客B表示', NOW),
    ])
    c = sqlite3.connect(str(rental_path))
    c.execute('PRAGMA foreign_keys=ON')
    _contract(c, 77, 1, '1:dep:k1', '受け側A契約')
    _contract(c, 88, 2, '2:dep:k2', '受け側B契約')
    c.execute('INSERT INTO contract_lines(contract_id, customer_product_id, product_id, quantity) VALUES(77,10,1,9)')
    c.execute('INSERT INTO contract_lines(contract_id, customer_product_id, product_id, quantity) VALUES(88,20,2,4)')
    c.execute("INSERT INTO contract_custom_lines(contract_id, item_key, display_name) VALUES(77,'cl:dest','受け側品')")
    _wearer(c, 5, 1, '古いA', 'EOLD', 77, 'site-a-old', 'wearer-old-a')
    _wearer(c, 1, 2, '佐藤', 'EB', 88, 'site-b', 'wearer-b')
    c.execute('INSERT INTO wearer_contracts VALUES(5,77)')
    c.execute('INSERT INTO wearer_contracts VALUES(1,88)')
    _unit(c, 8, 1, 'OLD-BC', 'OLD-AC', 'unit-old-a')
    _unit(c, 1, 2, 'BC-B', 'AC-B', 'unit-b')
    _loan(c, 4, 1, 8, 5, 77)
    _loan(c, 1, 2, 1, 1, 88)
    _event(c, 1, 'wearer', 5, '{"who":"old-a"}')
    _event(c, 2, 'wearer', 1, '{"who":"sato"}')
    _legacy(c, 1, 77, 'site-a-old', 'OLD-A-OLD', '古い部署', 'KID-OLD-A', 5, 'BC-SKIP-OLD')
    _legacy(c, 2, 88, 'site-b', 'OLD-B', '顧客B部署', 'KID-B', 1, 'BC-SKIP-B')
    c.commit()
    c.close()


def q(path, sql):
    c = sqlite3.connect(str(path))
    try:
        return c.execute(sql).fetchall()
    finally:
        c.close()


def snapshot(root):
    rental_path = root / 'rental.sqlite3'
    desk = root / 'instructions.sqlite3'
    return {
        'wearers': q(rental_path, 'SELECT id, customer_id, name, contract_id, external_key FROM wearers ORDER BY id'),
        'units': q(rental_path, 'SELECT id, customer_id, barcode, asset_code FROM units ORDER BY id'),
        'loans': q(rental_path, 'SELECT id, customer_id, unit_id, wearer_id, contract_id FROM loans ORDER BY id'),
        'orders': q(desk, 'SELECT id, payload FROM orders ORDER BY id'),
        'names': q(desk, 'SELECT customer_id, customer_product_id, display_name FROM customer_product_display_names ORDER BY 1, 2'),
        'lines': q(rental_path, 'SELECT contract_id, quantity FROM contract_lines ORDER BY contract_id'),
        'stock': q(root / 'stock.sqlite3', 'SELECT id, name, phone FROM customers ORDER BY id'),
    }


class RentalBackupTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.src = self.tmp / 'src'
        self.dst = self.tmp / 'dst'
        build_source(self.src)
        build_dest(self.dst)
        rb.migration._leave_busy()

    def tearDown(self):
        rb.migration._leave_busy()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_export_is_one_customer_and_remaps_on_restore(self):
        listed = rb.list_customers(self.src)
        by_id = {row['id']: row for row in listed['customers']}
        self.assertEqual(by_id[1]['name'], '会社A')
        self.assertEqual(by_id[1]['wearers'], 2)
        self.assertEqual(by_id[1]['units'], 2)
        self.assertEqual(by_id[1]['displayNames'], 2)
        self.assertEqual(by_id[2]['wearers'], 1)

        dest_zip = rb.export_customer(self.src, 1, actor={'login': 'owner@example.jp'})
        self.assertRegex(dest_zip.name, r'^rental-customer-1-\d{8}-\d{6}\.zip$')
        with zipfile.ZipFile(dest_zip) as zf:
            names = set(zf.namelist())
            self.assertIn('manifest.json', names)
            self.assertIn('display_names.json', names)
            self.assertNotIn('tables/contracts.json', names)
            manifest = json.loads(zf.read('manifest.json'))
            wearers = json.loads(zf.read('tables/wearers.json'))
            self.assertEqual(manifest['format'], 'rental-customer-backup')
            self.assertEqual(manifest['format_version'], 1)
            self.assertEqual(manifest['customer_id'], 1)
            self.assertEqual({row['name'] for row in wearers}, {'山田', '未一致さん'})
            refs = {row['source_ref'] for row in manifest['contracts']}
            self.assertIn('1:dep:k1', refs)
            self.assertIn('1:dep:missing', refs)
            self.assertNotIn('2:dep:k2', refs)

        info = rb.inspect(dest_zip, self.dst)
        self.assertEqual(info['customerName'], '会社A')
        self.assertEqual(info['incoming']['wearers'], 2)
        self.assertEqual(info['incoming']['displayNames'], 2)
        self.assertEqual(info['current']['wearers'], 1)
        self.assertGreaterEqual(info['unmatchedContracts'], 1)
        self.assertIn('1:dep:missing', info['unmatchedContractRefs'])
        self.assertEqual(q(self.dst / 'rental.sqlite3', "SELECT name FROM wearers WHERE customer_id=1"), [('古いA',)])

        result = rb.restore(dest_zip, self.dst)
        self.assertTrue(result['ok'])
        self.assertTrue(any(name.startswith('pre-rental-customer-1-') and name.endswith('.sqlite3') for name in result['safetyBackup']))
        self.assertTrue(any('instructions' in name for name in result['safetyBackup']))
        for name in result['safetyBackup']:
            self.assertTrue((self.dst / 'backups' / name).is_file())
        backup = next(path for path in (self.dst / 'backups').glob('pre-rental-customer-1-*.sqlite3') if 'instructions' not in path.name)
        self.assertEqual(q(backup, "SELECT name FROM wearers WHERE customer_id=1"), [('古いA',)])

        rental_path = self.dst / 'rental.sqlite3'
        yamada = q(rental_path, "SELECT id, contract_id FROM wearers WHERE name='山田'")[0]
        missing = q(rental_path, "SELECT id, contract_id FROM wearers WHERE name='未一致さん'")[0]
        self.assertNotEqual(yamada[0], 1)
        self.assertEqual(yamada[1], 77)
        self.assertIsNone(missing[1])
        self.assertEqual(q(rental_path, f'SELECT contract_id FROM wearer_contracts WHERE wearer_id={int(yamada[0])}'), [(77,)])
        self.assertEqual(q(rental_path, f'SELECT contract_id FROM wearer_contracts WHERE wearer_id={int(missing[0])}'), [])
        loan = q(rental_path, "SELECT l.contract_id, u.barcode, l.wearer_id, l.unit_id FROM loans l JOIN units u ON u.id=l.unit_id WHERE l.customer_id=1")
        self.assertEqual(loan, [(77, 'BC-A', yamada[0], q(rental_path, "SELECT id FROM units WHERE barcode='BC-A'")[0][0])])
        self.assertNotEqual(loan[0][3], 1)
        self.assertEqual(q(rental_path, f"SELECT kid FROM wearer_legacy WHERE wearer_id={int(yamada[0])}"), [('KID-A',)])
        self.assertEqual(q(rental_path, 'SELECT contract_id FROM legacy_idcode_product_map WHERE customer_id=1'), [(77,)])
        self.assertEqual(q(rental_path, 'SELECT size FROM legacy_idcode_size_map WHERE customer_id=1'), [('M',)])
        self.assertEqual(q(rental_path, 'SELECT contract_id FROM legacy_idcode_product_site_map WHERE customer_id=1'), [(77,)])
        self.assertEqual(q(rental_path, 'SELECT contract_id FROM legacy_idcode_product_service_map WHERE customer_id=1'), [(77,)])
        self.assertEqual(q(rental_path, 'SELECT contract_id FROM legacy_idcode_product_site_service_map WHERE customer_id=1'), [(77,)])
        self.assertEqual(q(rental_path, "SELECT old_product_code FROM legacy_idcode_site_split_service WHERE customer_id=1"), [('OP1',)])
        self.assertEqual(q(rental_path, 'SELECT wearer_id, barcode FROM legacy_idcode_skipped_records WHERE customer_id=1'), [(yamada[0], 'BC-SKIP')])
        self.assertEqual(q(rental_path, "SELECT site_id FROM legacy_import_customer_map WHERE customer_id=1"), [('site-a',)])
        self.assertEqual(q(rental_path, "SELECT name FROM legacy_import_department_name_map WHERE site_id='site-a'"), [('営業部',)])
        self.assertEqual(q(rental_path, "SELECT payload FROM unit_legacy WHERE unit_id=(SELECT id FROM units WHERE barcode='BC-A')"), [('{"from":"home"}',)])
        event = q(rental_path, "SELECT entity_id FROM events WHERE customer_id=1 AND payload LIKE '%yamada%'")[0][0]
        self.assertEqual(event, yamada[0])

        self.assertEqual(q(rental_path, "SELECT id, name, contract_id, external_key FROM wearers WHERE customer_id=2"), [(1, '佐藤', 88, 'wearer-b')])
        self.assertEqual(q(rental_path, "SELECT id, barcode FROM units WHERE customer_id=2"), [(1, 'BC-B')])
        self.assertEqual(q(rental_path, 'SELECT id, wearer_id, contract_id FROM loans WHERE customer_id=2'), [(1, 1, 88)])
        self.assertEqual(q(rental_path, "SELECT entity_id, payload FROM events WHERE customer_id=2"), [(1, '{"who":"sato"}')])
        self.assertEqual(q(rental_path, "SELECT old_code FROM legacy_import_customer_map WHERE customer_id=2"), [('OLD-B',)])
        self.assertEqual(q(rental_path, "SELECT name FROM legacy_import_department_name_map WHERE site_id='site-b'"), [('顧客B部署',)])
        self.assertEqual(q(rental_path, "SELECT name FROM legacy_import_department_name_map WHERE site_id='site-a-old'"), [])
        self.assertEqual(q(rental_path, 'SELECT id, name FROM contracts ORDER BY id'), [(77, '受け側A契約'), (88, '受け側B契約')])
        self.assertEqual(q(rental_path, 'SELECT contract_id, quantity FROM contract_lines ORDER BY contract_id'), [(77, 9), (88, 4)])
        self.assertEqual(q(rental_path, 'SELECT display_name FROM contract_custom_lines WHERE contract_id=77'), [('受け側品',)])
        self.assertEqual(q(self.dst / 'instructions.sqlite3', 'SELECT payload FROM orders'), [('{"number":"KEEP-DEST"}',)])
        self.assertEqual(
            q(self.dst / 'instructions.sqlite3', 'SELECT customer_id, customer_product_id, display_name FROM customer_product_display_names ORDER BY 1, 2'),
            [(1, 10, '白衣A'), (1, 11, 'パンツA'), (2, 20, '顧客B表示')])
        self.assertEqual(q(self.dst / 'stock.sqlite3', 'SELECT id, name, phone FROM customers ORDER BY id'), [(1, '会社A', 'dst-a'), (2, '会社B', 'dst-b')])
        self.assertFalse(q(rental_path, "SELECT 1 FROM wearers WHERE name='古いA'"))
        self.assertFalse(q(rental_path, "SELECT 1 FROM units WHERE barcode='OLD-BC'"))
        self.assertEqual(result['skippedLoans'], 1)

    def test_collision_and_missing_customer_do_not_change_destination(self):
        dest_zip = rb.export_customer(self.src, 1)
        cases = [
            ("UPDATE units SET barcode='BC-A' WHERE customer_id=2", 'バーコード'),
            ("UPDATE units SET asset_code='AC-A' WHERE customer_id=2", '資産コード'),
            ("UPDATE wearer_legacy SET kid='KID-A' WHERE wearer_id=1", 'KID'),
        ]
        for sql, label in cases:
            with self.subTest(label=label):
                shutil.rmtree(self.dst)
                build_dest(self.dst)
                c = sqlite3.connect(str(self.dst / 'rental.sqlite3'))
                c.execute(sql)
                c.commit()
                c.close()
                before = snapshot(self.dst)
                with self.assertRaises(rb.RentalBackupError) as caught:
                    rb.restore(dest_zip, self.dst)
                self.assertIn(label, str(caught.exception))
                self.assertEqual(snapshot(self.dst), before)
                self.assertEqual(list((self.dst / 'backups').glob('pre-rental-customer-*')), [])

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as zf:
            zf.writestr('manifest.json', json.dumps({
                'format': rb.FORMAT, 'format_version': 1, 'customer_id': 99, 'customer_name': '無い', 'contracts': [],
            }))
            zf.writestr('display_names.json', '[]')
        missing = self.tmp / 'missing.zip'
        missing.write_bytes(buf.getvalue())
        before = snapshot(self.dst)
        with self.assertRaises(rb.RentalBackupError) as caught:
            rb.inspect(missing, self.dst)
        self.assertIn('顧客ID 99', str(caught.exception))
        self.assertEqual(snapshot(self.dst), before)

    def test_bad_zip_and_backup_failure(self):
        slipped = self.tmp / 'slip.zip'
        with zipfile.ZipFile(slipped, 'w') as zf:
            zf.writestr('manifest.json', json.dumps({
                'format': rb.FORMAT, 'format_version': 1, 'customer_id': 1, 'contracts': [],
            }))
            zf.writestr(zipfile.ZipInfo('../evil.json'), '{}')
        with self.assertRaises(rb.RentalBackupError) as caught:
            rb.inspect(slipped, self.dst)
        self.assertIn('不正なパス', str(caught.exception))

        wrong = self.tmp / 'wrong.zip'
        with zipfile.ZipFile(wrong, 'w') as zf:
            zf.writestr('manifest.json', json.dumps({'format': 'desk-split-backup', 'format_version': 1, 'customer_id': 1}))
        with self.assertRaises(rb.RentalBackupError):
            rb.inspect(wrong, self.dst)

        dest_zip = rb.export_customer(self.src, 1)
        before = snapshot(self.dst)
        with patch('rental_backup.migration._online_backup', return_value=False):
            with self.assertRaises(rb.RentalBackupError) as caught:
                rb.restore(dest_zip, self.dst)
        self.assertIn('安全バックアップ', str(caught.exception))
        self.assertEqual(snapshot(self.dst), before)

    def test_restore_refreshes_contracts_when_desk_has_web_settings(self):
        dest_zip = rb.export_customer(self.src, 1)
        desk = sqlite3.connect(str(self.dst / 'instructions.sqlite3'))
        desk.execute('CREATE TABLE web_request_customer_settings(customer_id INTEGER)')
        desk.commit()
        desk.close()
        with patch('rental_backup.rental_management.catalog', return_value={'common_contracts': [], 'customers': [], 'handles': []}) as catalog, \
             patch('rental_backup.common_contracts.synchronize') as sync:
            rb.restore(dest_zip, self.dst)
        catalog.assert_called_once()
        sync.assert_called_once()
        self.assertEqual(Path(sync.call_args.args[0]), self.dst / 'rental.sqlite3')


class RentalBackupHttpTest(unittest.TestCase):
    def setUp(self):
        import server
        self.server = server
        self.tmp = Path(tempfile.mkdtemp())
        build_dest(self.tmp)
        rb.migration._leave_busy()

        class Handler(server.Handler):
            def session_user(self, c, apply_view_as=True):
                role = self.headers.get('X-Test-Role')
                if not role:
                    return None
                manage = 1 if self.headers.get('X-Test-Manage') == '1' else 0
                return {'id': 1, 'name': '検証者', 'login': 'tester@example.jp', 'role': role, 'manage': manage, 'must_change': 0}

            def log_message(self, *args):
                pass

        from http.server import ThreadingHTTPServer
        self.http = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.host = '127.0.0.1:' + str(self.http.server_address[1])
        self.url = 'http://' + self.host
        self.patches = [
            patch.object(server, 'DATA', self.tmp),
            patch.object(server, 'DB', self.tmp / 'instructions.sqlite3'),
            patch.object(server, 'STOCK_DB', self.tmp / 'stock.sqlite3'),
            patch.object(server, 'RENTAL_DB', self.tmp / 'rental.sqlite3'),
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
        rb.migration._leave_busy()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def request(self, path, role=None, body=None, manage=False, desk=True):
        headers = {}
        if role:
            headers['X-Test-Role'] = role
        if manage:
            headers['X-Test-Manage'] = '1'
        if desk:
            headers['X-Desk-Request'] = '1'
        if body is not None:
            headers['Content-Type'] = 'application/json'
        data = json.dumps(body).encode() if body is not None else None
        req = Request(self.url + path, data=data, headers=headers)
        try:
            with urlopen(req, timeout=10) as response:
                return response.status, response.read(), response.headers
        except HTTPError as e:
            return e.code, e.read(), e.headers

    def test_owner_only_and_confirm(self):
        for role, manage in ((None, False), ('sales', False), ('floor', True)):
            code, raw, _ = self.request('/api/migration/rental-customers', role, manage=manage)
            self.assertEqual(code, 403, (role, raw))
            code, raw, _ = self.request('/api/migration/rental-inspect', role, {'data': 'YQ=='}, manage=manage)
            self.assertEqual(code, 403, (role, raw))
        code, raw, _ = self.request('/api/migration/rental-customers', 'owner')
        self.assertEqual(code, 200, raw)
        body = json.loads(raw)
        self.assertEqual(body['customers'][0]['name'], '会社A')
        home = self.tmp / 'home'
        build_source(home)
        exported = rb.export_customer(home, 1)
        blob = base64.b64encode(exported.read_bytes()).decode()
        code, raw, headers = self.request('/api/migration/rental-export?customer_id=1', 'owner')
        self.assertEqual(code, 200, raw[:200])
        self.assertIn('rental-customer-1-', headers.get('Content-Disposition', ''))
        code, raw, _ = self.request('/api/migration/rental-export?customer_id=1', 'sales')
        self.assertEqual(code, 403, raw)
        code, raw, _ = self.request('/api/migration/rental-inspect', 'owner', {'data': blob, 'filename': 'rental.zip'})
        self.assertEqual(code, 200, raw)
        preview = json.loads(raw)
        self.assertEqual(preview['customerName'], '会社A')
        self.assertGreaterEqual(preview['unmatchedContracts'], 1)
        code, raw, _ = self.request('/api/migration/rental-restore', 'owner', {'data': blob, 'filename': 'rental.zip', 'confirm': False})
        self.assertEqual(code, 400, raw)
        self.assertIn('同意', json.loads(raw)['error'])
        code, raw, _ = self.request('/api/migration/rental-restore', 'floor', {'data': blob, 'filename': 'rental.zip', 'confirm': True}, manage=True)
        self.assertEqual(code, 403, raw)
        before_b = q(self.tmp / 'rental.sqlite3', "SELECT name FROM wearers WHERE customer_id=2")
        code, raw, _ = self.request('/api/migration/rental-restore', 'owner', {'data': blob, 'filename': 'rental.zip', 'confirm': True})
        self.assertEqual(code, 200, raw)
        result = json.loads(raw)
        self.assertTrue(result['safetyBackup'])
        self.assertEqual(q(self.tmp / 'rental.sqlite3', "SELECT name FROM wearers WHERE customer_id=1 ORDER BY name"), [('山田',), ('未一致さん',)])
        self.assertEqual(q(self.tmp / 'rental.sqlite3', "SELECT name FROM wearers WHERE customer_id=2"), before_b)


if __name__ == '__main__':
    unittest.main()
