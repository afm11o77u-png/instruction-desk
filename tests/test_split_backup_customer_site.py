"""顧客・拠点（ユニフォーム・仕分け用）のメニュー別バックアップ（ダミーデータのみ）。"""
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import dummy_local_terms  # noqa: F401,E402
import cleaning_sort  # noqa: E402
import common_contracts  # noqa: E402
import rental_management  # noqa: E402
import split_backup as sb  # noqa: E402
import split_backup_handoff as handoff  # noqa: E402
import web_requests  # noqa: E402
from test_split_backup import OWNER, make_pc, q  # noqa: E402

STOCK_SCHEMA = '''
CREATE TABLE customers(id INTEGER PRIMARY KEY,name TEXT NOT NULL UNIQUE,kana TEXT NOT NULL DEFAULT '',active INTEGER NOT NULL DEFAULT 1,customer_code TEXT NOT NULL DEFAULT '');
CREATE TABLE suppliers(id INTEGER PRIMARY KEY,name TEXT NOT NULL UNIQUE);
CREATE TABLE products(id INTEGER PRIMARY KEY,code TEXT NOT NULL,name TEXT NOT NULL,color TEXT NOT NULL DEFAULT '',category TEXT NOT NULL DEFAULT '',supplier_id INTEGER,active INTEGER NOT NULL DEFAULT 1,merged_into_id INTEGER);
CREATE TABLE product_sizes(id INTEGER PRIMARY KEY,product_id INTEGER NOT NULL,label TEXT NOT NULL,sort_order INTEGER NOT NULL,UNIQUE(product_id,label));
CREATE TABLE customer_products(id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL,product_id INTEGER NOT NULL,embroidery TEXT NOT NULL DEFAULT '',is_standard INTEGER NOT NULL DEFAULT 0,active INTEGER NOT NULL DEFAULT 1,UNIQUE(customer_id,product_id,embroidery));
'''


def db(root, name):
    c = sqlite3.connect(root / name)
    c.row_factory = sqlite3.Row
    return c


def pc(root):
    make_pc(root, [(1, OWNER['login'], '主', 'owner')])
    (root / 'stock.sqlite3').unlink()
    with closing(db(root, 'stock.sqlite3')) as c:
        c.executescript(STOCK_SCHEMA)
    with closing(db(root, 'instructions.sqlite3')) as c, c:
        web_requests.schema(c)
    rental_management.initialize(root / 'rental.sqlite3')
    cleaning_sort.initialize(root / 'cleaning_sort.sqlite3')


def customer(root, cid, name, pid, hid, tag, kana=''):
    with closing(db(root, 'stock.sqlite3')) as c, c:
        c.execute('INSERT INTO customers(id,name,kana) VALUES(?,?,?)', (cid, name, kana))
        c.execute("INSERT OR IGNORE INTO products(id,code,name) VALUES(?,'D-1','ダミー上着')", (pid,))
        c.execute("INSERT OR IGNORE INTO product_sizes(product_id,label,sort_order) VALUES(?,'M',0)", (pid,))
        c.execute('INSERT INTO customer_products(id,customer_id,product_id,is_standard) VALUES(?,?,?,1)', (hid, cid, pid))
    with closing(db(root, 'instructions.sqlite3')) as c, c:
        payload = json.loads(c.execute('SELECT payload FROM web_request_org_settings').fetchone()[0])
        payload['nodes'] += [dict(id=f'{tag}-co', parent_id=None, kind='company', name=name, customer_id=cid, site_type=''),
                             dict(id=f'{tag}-s1', parent_id=f'{tag}-co', kind='site', name='ダミー本店', customer_id=cid, site_type='事業所')]
        c.execute('UPDATE web_request_org_settings SET payload=?', (json.dumps(payload, ensure_ascii=False),))
        contract = dict(id=f'{tag}-k', name='ダミー契約', kind='個人', default_qty=1, active=True, service_type='レンタル',
                        uniforms=[dict(id=f'{tag}-u', customer_product_id=hid, product_id=pid, default_qty=1, active=True)])
        cfg = dict(web_requests.default_config(), company_contracts=[contract],
                   departments=[dict(id=f'{tag}-d', name='ダミー部', contract_ids=[f'{tag}-k'], contracts=[])])
        c.execute('INSERT INTO web_request_department_library VALUES(?,1,?)', (cid, json.dumps(cfg, ensure_ascii=False)))
        c.execute('INSERT INTO web_request_department_targets VALUES(?,?,1,?)', (f'{tag}-s1', cid, json.dumps([f'{tag}-d'])))


class CustomerSiteBackupTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.src, self.dst = self.tmp / 'src', self.tmp / 'dst'
        pc(self.src)
        pc(self.dst)
        customer(self.src, 1, 'ダミー顧客A', 1, 1, 'a')
        customer(self.src, 2, 'ダミー顧客B', 1, 2, 'b')
        with closing(db(self.src, 'stock.sqlite3')) as c, c:
            c.execute("INSERT INTO customers(id,name) VALUES(3,'未使用顧客')")
        with closing(db(self.src, 'instructions.sqlite3')) as c, c:
            payload = json.loads(c.execute('SELECT payload FROM web_request_org_settings').fetchone()[0])
            payload['nodes'].append(dict(id='a-s2', parent_id='a-co', kind='site', name='ダミー支店', customer_id=1, site_type='事業所'))
            c.execute('UPDATE web_request_org_settings SET payload=?', (json.dumps(payload, ensure_ascii=False),))
        with closing(db(self.src, 'rental.sqlite3')) as c, c:
            for cid, hid, tag in ((1, 1, 'a'), (2, 2, 'b')):
                ref = f'{cid}:company:{tag}-k'
                k = c.execute("INSERT INTO contracts(customer_id,name,kind,start_date,source_ref,external_key,created_at,updated_at) VALUES(?,'k','個人','2026-01-01',?,?,'t','t')",
                              (cid, ref, 'common:' + ref)).lastrowid
                c.execute('INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,1,1)', (k, hid))
                c.execute("INSERT INTO wearers(customer_id,name,site_id,department,created_at,updated_at) VALUES(?,'w',?,'ダミー部','t','t')", (cid, f'{tag}-s1'))
                c.execute("INSERT INTO units(customer_id,asset_code,barcode,customer_product_id,product_id,size,created_at,updated_at) VALUES(?,?,?,?,1,'M','t','t')", (cid, tag, tag, hid))
        with closing(db(self.src, 'cleaning_sort.sqlite3')) as c, c:
            c.execute("INSERT INTO site_delivery_flags(customer_id,site_id,factory_auth_code) VALUES(1,'a-s2','F1')")
        customer(self.dst, 10, 'ダミー顧客A', 20, 30, 'x', kana='きぞん')
        self.zip, _ = sb.export_category('customer_site', self.src, actor=OWNER)

    def restore(self):
        return sb.restore_category(self.zip, self.dst, actor=OWNER, expect_category='customer_site')

    def nodes(self):
        return {n['id']: n for n in json.loads(q(self.dst, 'SELECT payload FROM web_request_org_settings')[0][0])['nodes']}

    def test_export_only_referenced(self):
        with zipfile.ZipFile(self.zip) as zf:
            zf.extract('stock.sqlite3', self.tmp / 'z')
        self.assertEqual(q(self.tmp / 'z', 'SELECT name FROM customers ORDER BY id', 'stock.sqlite3'), [('ダミー顧客A',), ('ダミー顧客B',)])

    def test_customers_matched_or_added(self):
        r = self.restore()
        rows = q(self.dst, 'SELECT id,name,kana FROM customers ORDER BY id', 'stock.sqlite3')
        self.assertEqual(rows[0], (10, 'ダミー顧客A', 'きぞん'))
        self.assertEqual(rows[1][1], 'ダミー顧客B')
        idmap = handoff.load_map(self.dst)
        self.assertEqual(idmap['customer'], {'1': 10, '2': rows[1][0]})
        self.assertEqual(idmap['customer_product']['1'], 30)
        self.assertEqual(r['counts']['customer'], {'add': 1, 'match': 1})
        self.assertEqual(r['counts']['department'], {'add': 1, 'match': 1})
        self.assertEqual(len(r['safetyBackup']), 2)

    def test_sites_added(self):
        r = self.restore()
        idmap = handoff.load_map(self.dst)
        nodes = self.nodes()
        self.assertEqual(idmap['site']['a-s1'], 'x-s1')
        added = nodes[idmap['site']['a-s2']]
        self.assertEqual((added['name'], added['parent_id'], added['customer_id']), ('ダミー支店', 'x-co', 10))
        self.assertEqual(r['counts']['site'], {'add': 2, 'match': 1})

    def test_ids_remapped(self):
        self.restore()
        idmap = handoff.load_map(self.dst)
        for cat in ('uniform', 'cleaning'):
            z, _ = sb.export_category(cat, self.src, actor=OWNER)
            self.assertEqual(sb.inspect(z, self.dst)['remap']['missing'], {'customer': 0, 'product': 0, 'site': 0})
            sb.restore_category(z, self.dst, actor=OWNER, expect_category=cat)
        b = idmap['customer']['2']
        self.assertEqual(q(self.dst, 'SELECT customer_id,site_id FROM wearers ORDER BY id', 'rental.sqlite3'), [(10, 'x-s1'), (b, 'b-s1')])
        self.assertEqual(q(self.dst, 'SELECT customer_product_id,product_id FROM contract_lines ORDER BY id', 'rental.sqlite3'),
                         [(30, 20), (idmap['customer_product']['2'], 20)])
        self.assertEqual(q(self.dst, 'SELECT customer_id,site_id FROM site_delivery_flags', 'cleaning_sort.sqlite3'), [(10, 'a-s2')])
        with closing(db(self.dst, 'instructions.sqlite3')) as c:
            known = {e['ref'] for e in common_contracts.records(c, [10, b])}
        refs = q(self.dst, 'SELECT source_ref,external_key FROM contracts ORDER BY id', 'rental.sqlite3')
        self.assertEqual(refs[0], ('10:company:x-k', 'common:10:company:x-k'))
        self.assertTrue(all(r in known for r, _ in refs))

    def test_missing_targets_counted(self):
        z, _ = sb.export_category('uniform', self.src, actor=OWNER)
        self.assertEqual(sb.inspect(z, self.dst)['remap'], {'hasMap': False, 'missing': {'customer': 2, 'product': 2, 'site': 2}})
        self.restore()
        with closing(db(self.src, 'rental.sqlite3')) as c, c:
            c.execute("INSERT INTO wearers(customer_id,name,site_id,created_at,updated_at) VALUES(3,'w','gone','t','t')")
        z, _ = sb.export_category('uniform', self.src, actor=OWNER)
        self.assertEqual(sb.inspect(z, self.dst)['remap'], {'hasMap': True, 'missing': {'customer': 1, 'product': 0, 'site': 1}})

    def test_inspect_writes_nothing(self):
        def snapshot():
            return {str(p.relative_to(self.dst)): p.read_bytes() for p in self.dst.rglob('*') if p.is_file()}
        before = snapshot()
        info = sb.inspect(self.zip, self.dst, 'customer_site')
        self.assertEqual(info['handoff'], {'customer': {'add': 1, 'match': 1}, 'product': {'add': 1, 'match': 1},
                                           'site': {'add': 2, 'match': 1}, 'department': {'add': 1, 'match': 1}})
        self.assertEqual(snapshot(), before)
        self.assertNotIn('handoff', sb.inspect(self.zip, self.dst, 'desk'))
        with self.assertRaises(sb.SplitBackupError):
            sb.restore_category(self.zip, self.dst, actor=OWNER, expect_category='desk')


if __name__ == '__main__':
    unittest.main()
