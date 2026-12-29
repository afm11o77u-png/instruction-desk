"""ユニフォーム管理・クリーニング仕分けのメニュー別バックアップ（ダミーデータのみ）。"""
import base64
import http.client
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import dummy_local_terms  # noqa: F401,E402
import cleaning_sort  # noqa: E402
import rental_management  # noqa: E402
import split_backup as sb  # noqa: E402
from test_split_backup import OWNER, make_pc, q  # noqa: E402

DBS = {'uniform': 'rental.sqlite3', 'cleaning': 'cleaning_sort.sqlite3'}


def add_dbs(root, tag, user_id=1):
    rental_management.initialize(root / DBS['uniform'])
    cleaning_sort.initialize(root / DBS['cleaning'])
    with closing(sqlite3.connect(root / DBS['uniform'])) as c, c:
        c.execute("INSERT INTO wearers(customer_id,name,created_at,updated_at) VALUES(1,?,'t','t')", (tag,))
        c.execute("INSERT INTO units(customer_id,asset_code,barcode,customer_product_id,product_id,size,created_at,updated_at)"
                  " VALUES(1,?,?,1,1,'M','t','t')", (tag, tag))
    with closing(sqlite3.connect(root / DBS['cleaning'])) as c, c:
        c.execute("INSERT INTO records(barcode,direction,recorded_at,user_id,user_name) VALUES(?,'入荷','t',?,'u')", (tag, user_id))
        c.execute("INSERT INTO factory_flags(barcode,status) VALUES(?,'工場入荷')", (tag,))
        c.execute("INSERT INTO site_delivery_flags(customer_id,site_id,factory_auth_code) VALUES(1,?,'F1')", (tag,))
        c.execute("INSERT INTO inbound_customer(user_id,customer_id,level) VALUES(?,1,'customer')", (user_id,))


def dump(path):
    with closing(sqlite3.connect(path)) as c:
        return {t: c.execute(f'SELECT * FROM "{t}" ORDER BY rowid').fetchall()
                for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}


class UniformCleaningBackupTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        users = [(1, OWNER['login'], '主', 'owner')]
        self.src, self.dst = self.tmp / 'src', self.tmp / 'dst'
        make_pc(self.src, users)
        make_pc(self.dst, users)
        add_dbs(self.src, 'src')
        add_dbs(self.dst, 'dst')

    def test_roundtrip_with_safety_backup(self):
        users = q(self.dst, 'SELECT * FROM users')
        for cat, name in DBS.items():
            before = dump(self.dst / name)
            others = {n: dump(self.dst / n) for n in DBS.values() if n != name}
            with closing(sqlite3.connect(self.src / name)) as live:  # 稼働中の接続があっても書き出せる
                live.execute('SELECT 1 FROM sqlite_master').fetchall()
                z, _ = sb.export_category(cat, self.src, actor=OWNER)
            with zipfile.ZipFile(z) as zf:
                self.assertEqual(sorted(zf.namelist()), sorted([name, 'manifest.json']))
            r = sb.restore_category(z, self.dst, actor=OWNER, expect_category=cat)
            self.assertEqual(dump(self.dst / name), dump(self.src / name))
            self.assertEqual(dump(self.dst / 'backups' / r['safetyBackup'][0]), before)
            for n, content in others.items():
                self.assertEqual(dump(self.dst / n), content)
        self.assertEqual(q(self.dst, 'SELECT * FROM users'), users)

    def test_cleaning_user_ids_follow_login(self):
        for root, uid in ((self.src, 2), (self.dst, 5)):
            with closing(sqlite3.connect(root / 'instructions.sqlite3')) as c, c:
                c.execute("INSERT INTO users(id,login,name,password,role) VALUES(?,'s@example.jp','s','h','sales')", (uid,))
        with closing(sqlite3.connect(self.src / DBS['cleaning'])) as c, c:
            c.execute('UPDATE records SET user_id=2')
            c.execute('UPDATE inbound_customer SET user_id=2')
            c.execute('INSERT INTO inbound_customer(user_id) VALUES(9)')
        z, _ = sb.export_category('cleaning', self.src, actor=OWNER)
        sb.restore_category(z, self.dst, actor=OWNER, expect_category='cleaning')
        self.assertEqual(q(self.dst, 'SELECT user_id FROM records', DBS['cleaning']), [(5,)])
        self.assertEqual(q(self.dst, 'SELECT user_id FROM inbound_customer', DBS['cleaning']), [(5,)])

    def test_wrong_category_rejected(self):
        for cat, other in (('uniform', 'cleaning'), ('cleaning', 'uniform')):
            z, _ = sb.export_category(cat, self.src, actor=OWNER)
            before = dump(self.dst / DBS[other])
            with self.assertRaises(sb.SplitBackupError):
                sb.restore_category(z, self.dst, actor=OWNER, expect_category=other)
            self.assertEqual(dump(self.dst / DBS[other]), before)

    def test_http_owner_only(self):
        with patch.dict(os.environ, {'INSTRUCTION_DATA': str(self.tmp / 'server')}):
            import server

        class Handler(server.Handler):
            def session_user(self, c, apply_view_as=True):
                self.view_as = None
                role = self.headers.get('X-Test-Role')
                self.real_user = dict(OWNER, role=role, manage=1, must_change=0)
                return self.real_user

            def log_message(self, *args):
                pass

        httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        host = f'127.0.0.1:{httpd.server_address[1]}'
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)

        def call(path, role, body=None):
            conn = http.client.HTTPConnection(host, timeout=10)
            headers = {'X-Test-Role': role, 'X-Desk-Request': '1'}
            conn.request('POST' if body else 'GET', path, json.dumps(body) if body else None, headers)
            res = conn.getresponse()
            out = res.status, res.read()
            conn.close()
            return out

        with patch.multiple(server, DATA=self.dst, DB=self.dst / 'instructions.sqlite3', ALLOWED_HOSTS={host}):
            for cat, name in DBS.items():
                export = f'/api/migration/split-export?category={cat}'
                z, _ = sb.export_category(cat, self.src, actor=OWNER)
                body = {'data': base64.b64encode(z.read_bytes()).decode(), 'category': cat, 'confirm': True}
                before = dump(self.dst / name)
                self.assertEqual(call(export, 'sales')[0], 403)
                for route in ('split-inspect', 'split-restore'):
                    self.assertEqual(call(f'/api/migration/{route}', 'sales', body)[0], 403)
                self.assertEqual(dump(self.dst / name), before)
                self.assertEqual(call(export, 'owner')[0], 200)
                status, raw = call('/api/migration/split-restore', 'owner', body)
                self.assertEqual(status, 200, raw)
                self.assertEqual(dump(self.dst / name), dump(self.src / name))

    def test_dom(self):
        result = subprocess.run(['node', str(ROOT / 'tests' / 'test_split_backup_dom.js')],
                                cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('ok', result.stdout)


if __name__ == '__main__':
    unittest.main()
