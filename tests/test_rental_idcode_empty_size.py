"""識別コード取込で元サイズが空の在庫商品を旧サイズのまま取り込む（ダミーデータのみ）。"""
from __future__ import annotations

import base64
import io
import subprocess
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

from rental_management import idcode_import as idcode
from rental_management import service as r


ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')
APP = (ROOT / 'rental_management' / 'app.js').read_text(encoding='utf-8')
DOM_JS = ROOT / 'tests' / 'test_rental_idcode_empty_size.js'
APP_VERSION = '20261221_wearer_department_product_name'
ID_HEADERS = list(idcode.REQUIRED_HEADERS)


def _xlsx(rows):
    wb = Workbook()
    ws = wb.active
    ws.title = idcode.IDCODE_SHEET
    ws.append(ID_HEADERS)
    for row in rows:
        base = {h: '' for h in ID_HEADERS}
        base.update(row)
        ws.append([base.get(h, '') for h in ID_HEADERS])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _b64(blob):
    return base64.b64encode(blob).decode()


def _id_row(**kw):
    return kw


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


class IdcodeEmptySizeTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        self.backup = Path(self.temp.name) / 'backups'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='会社A', customerCode='A')],
            products=[
                dict(id=1, code='P1', name='白衣在庫', color='白', sizes=['M', 'L']),
                dict(id=2, code='P2', name='作業着', color='紺', sizes=['M', 'L']),
            ],
            handles=[
                dict(id=10, customer_id=1, product_id=1, embroidery=''),
                dict(id=11, customer_id=1, product_id=2, embroidery=''),
            ],
            sites=[
                dict(id='site-a', customer_id=1, name='本店'),
                dict(id='site-b', customer_id=1, name='支店'),
            ],
            presets=[],
            productDisplay={'1': dict(display_name='白衣WEB', photo_version=0)},
        )
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,'契約','個人レンタル','2026-01-01','','',1,NULL,1,?,?,NULL,'レンタル')",
                (now, now),
            )
            self.contract_id = c.execute('SELECT id FROM contracts').fetchone()[0]
            c.execute(
                'INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)',
                (self.contract_id, 10, 1, 3),
            )
            c.execute(
                'INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)',
                (self.contract_id, 11, 2, 3),
            )
            c.execute(
                "INSERT INTO wearers(customer_id,employee_code,name,status,site_id,version,created_at,updated_at,external_key) "
                "VALUES(1,'E1','山田','在籍','site-a',1,?,?,?)",
                (now, now, 'oldkid:K1'),
            )
            self.wearer_id = c.execute('SELECT id FROM wearers WHERE employee_code=?', ('E1',)).fetchone()[0]
            c.execute('INSERT INTO wearer_contracts VALUES(?,?)', (self.wearer_id, self.contract_id))
            c.execute(
                "INSERT INTO wearers(customer_id,employee_code,name,status,site_id,version,created_at,updated_at,external_key) "
                "VALUES(1,'E2','佐藤','在籍','site-b',1,?,?,?)",
                (now, now, 'oldkid:K2'),
            )
            wearer_b = c.execute('SELECT id FROM wearers WHERE employee_code=?', ('E2',)).fetchone()[0]
            c.execute('INSERT INTO wearer_contracts VALUES(?,?)', (wearer_b, self.contract_id))
            c.commit()

    def tearDown(self):
        self.temp.cleanup()

    def _preview(self, rows, **extra):
        blob = _xlsx(rows)
        body = dict(file=_b64(blob), filename='id.xlsx')
        body.update(extra)
        return idcode.preview(self.path, self.data, body), blob

    def test_resolve_size_empty_keep_old_only_when_explicit(self):
        product = dict(sizes=['M', 'L'])
        self.assertEqual(idcode.resolve_size(product, '', ''), '')
        self.assertEqual(idcode.resolve_size(product, '', None), '')
        self.assertEqual(idcode.resolve_size(product, '', idcode.KEEP_OLD_SIZE), idcode.KEEP_OLD_SIZE)
        self.assertEqual(idcode.resolve_size(product, 'M', idcode.KEEP_OLD_SIZE), 'M')
        self.assertEqual(idcode.resolve_size(product, 'LL', ''), idcode.KEEP_OLD_SIZE)

    def test_empty_stock_size_stays_unresolved_until_keep_old(self):
        rows = [
            _id_row(MasterCode='EMP1', KID='K1', 商品コード='OP1', サイズ='', 登録年月日='2024-01-01'),
        ]
        blob = _xlsx(rows)
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx', product_map={'1|OP1': 10},
        ))
        group = next(g for g in plan['product_groups'] if g['old_product_code'] == 'OP1')
        by_old = {s['old_size']: s for s in group['sizes']}
        self.assertEqual(by_old['']['size'], '')
        self.assertTrue(by_old['']['needs_pick'])
        self.assertIn(idcode.KEEP_OLD_SIZE, by_old['']['options'])
        self.assertEqual(plan['counts']['unresolved_sizes'], 1)
        self.assertFalse(plan['can_apply'])
        self.assertEqual(plan['counts']['off_master_size'], 0)
        self.assertNotIn('1|OP1|', plan['size_map'])

        kept = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx',
            product_map={'1|OP1': 10},
            size_map={'1|OP1|': idcode.KEEP_OLD_SIZE},
            save_maps=True,
        ))
        kept_group = next(g for g in kept['product_groups'] if g['old_product_code'] == 'OP1')
        kept_sizes = {s['old_size']: s for s in kept_group['sizes']}
        self.assertEqual(kept_sizes['']['size'], idcode.KEEP_OLD_SIZE)
        self.assertEqual(kept['counts']['unresolved_sizes'], 0)
        self.assertTrue(kept['can_apply'])
        self.assertEqual(kept['counts']['off_master_size'], 1)
        self.assertEqual(kept['counts']['import_new'], 1)
        self.assertEqual(kept['size_map'].get('1|OP1|'), idcode.KEEP_OLD_SIZE)
        with r.connection(self.path) as c:
            stored = c.execute(
                'SELECT size FROM legacy_idcode_size_map WHERE customer_id=1 AND old_product_code=? AND old_size=?',
                ('OP1', ''),
            ).fetchone()
        self.assertIsNotNone(stored)
        self.assertEqual(stored[0], idcode.KEEP_OLD_SIZE)

        restored, _blob = self._preview(
            [_id_row(MasterCode='EMP2', KID='K1', 商品コード='OP1', サイズ='', 登録年月日='2024-02-01')],
        )
        restored_group = next(g for g in restored['product_groups'] if g['old_product_code'] == 'OP1')
        restored_sizes = {s['old_size']: s for s in restored_group['sizes']}
        self.assertEqual(restored_sizes['']['size'], idcode.KEEP_OLD_SIZE)
        self.assertEqual(restored['counts']['unresolved_sizes'], 0)
        self.assertTrue(restored['can_apply'])
        self.assertEqual(restored['size_map'].get('1|OP1|'), idcode.KEEP_OLD_SIZE)

        result = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                file_hash=kept['file_hash'], product_file_hash='',
                product_map=kept['product_map'], size_map=kept['size_map'],
                expected=dict(import_new=1, import_update=0, errors=0),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], 1)
        with r.connection(self.path) as c:
            unit = dict(c.execute('SELECT * FROM units WHERE barcode=?', ('EMP1',)).fetchone())
        self.assertEqual(unit['size'], '')
        self.assertEqual(unit['customer_product_id'], 10)
        self.assertEqual(unit['custom_item_key'] or '', '')
        self.assertTrue(r.is_off_master_size(self.data, unit['customer_product_id'], unit['size']))
        self.assertTrue(r.counts_as_off_master_size(self.data, unit))
        summary = r.get(self.path, self.data, dict(entity='summary', customer_id=1))
        self.assertEqual(summary['off_master_size'], 1)
        counts = r.get(self.path, self.data, dict(entity='customer_counts'))['rows']
        mine = next(x for x in counts if x['customer_id'] == 1)
        self.assertEqual(mine['off_master_size'], 1)

    def test_custom_empty_size_is_not_counted_as_off_master(self):
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,'CL白衣','その他','2026-01-01','','',1,NULL,1,?,?,NULL,'CL')",
                (now, now),
            )
            cl_id = c.execute("SELECT id FROM contracts WHERE name='CL白衣'").fetchone()[0]
            c.execute(
                'INSERT INTO contract_custom_lines(contract_id,item_key,display_name) VALUES(?,?,?)',
                (cl_id, 'cl:白衣', '白衣'),
            )
            c.execute('INSERT INTO wearer_contracts VALUES(?,?)', (self.wearer_id, cl_id))
            c.commit()
        rows = [
            _id_row(MasterCode='CLEmpty', KID='K1', 商品コード='OPCL', サイズ='', 登録年月日='2026-02-02'),
        ]
        blob = _xlsx(rows)
        plan = idcode.preview(self.path, self.data, dict(
            file=_b64(blob), filename='id.xlsx', product_map={'1|OPCL': 'cl:白衣'},
        ))
        self.assertEqual(plan['counts']['unresolved_sizes'], 0)
        self.assertTrue(plan['can_apply'])
        self.assertEqual(plan['counts']['off_master_size'], 0)
        result = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                file_hash=plan['file_hash'], product_file_hash='',
                product_map=plan['product_map'], size_map=plan['size_map'],
                expected=dict(import_new=1, import_update=0, errors=0),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], 1)
        with r.connection(self.path) as c:
            unit = dict(c.execute('SELECT * FROM units WHERE barcode=?', ('CLEmpty',)).fetchone())
        self.assertEqual(unit['size'], '')
        self.assertEqual(unit['custom_item_key'], 'cl:白衣')
        self.assertFalse(r.counts_as_off_master_size(self.data, unit))
        self.assertEqual(r.get(self.path, self.data, dict(entity='summary'))['off_master_size'], 0)

    def test_site_split_keeps_empty_keep_old_size(self):
        rows = [
            _id_row(MasterCode='SA1', KID='K1', 商品コード='OP1', サイズ='', 登録年月日='2024-01-01'),
            _id_row(MasterCode='SB1', KID='K2', 商品コード='OP1', サイズ='', 登録年月日='2024-01-02'),
        ]
        first, _blob = self._preview(
            rows,
            product_map={'1|OP1': f'{self.contract_id}|10'},
            split_site_keys=['1|OP1'],
        )
        groups = {g['site_id']: g for g in first['product_groups'] if g['old_product_code'] == 'OP1'}
        self.assertEqual(set(groups), {'site-a', 'site-b'})
        self.assertEqual(first['counts']['unresolved_sizes'], 2)
        self.assertFalse(first['can_apply'])

        kept, _blob = self._preview(
            rows,
            product_map={
                '1|OP1': f'{self.contract_id}|10',
                '1|OP1@@site@@site-a': f'{self.contract_id}|10',
                '1|OP1@@site@@site-b': f'{self.contract_id}|11',
            },
            size_map={
                '1|OP1@@site@@site-a|': idcode.KEEP_OLD_SIZE,
                '1|OP1@@site@@site-b|': idcode.KEEP_OLD_SIZE,
            },
            split_site_keys=['1|OP1'],
            save_maps=True,
        )
        self.assertEqual(kept['counts']['unresolved_sizes'], 0)
        self.assertTrue(kept['can_apply'])
        self.assertEqual(kept['counts']['off_master_size'], 2)
        self.assertEqual(kept['size_map'].get('1|OP1@@site@@site-a|'), idcode.KEEP_OLD_SIZE)
        self.assertEqual(kept['size_map'].get('1|OP1@@site@@site-b|'), idcode.KEEP_OLD_SIZE)
        with r.connection(self.path) as c:
            stored = {
                (row['site_id'], row['old_size']): row['size']
                for row in c.execute(
                    'SELECT site_id, old_size, size FROM legacy_idcode_size_site_map WHERE old_product_code=?',
                    ('OP1',),
                )
            }
        self.assertEqual(stored[('site-a', '')], idcode.KEEP_OLD_SIZE)
        self.assertEqual(stored[('site-b', '')], idcode.KEEP_OLD_SIZE)

        restored, _blob = self._preview(
            [
                _id_row(MasterCode='SA2', KID='K1', 商品コード='OP1', サイズ='', 登録年月日='2024-03-01'),
                _id_row(MasterCode='SB2', KID='K2', 商品コード='OP1', サイズ='', 登録年月日='2024-03-02'),
            ],
        )
        self.assertEqual(restored['split_site_keys'], ['1|OP1'])
        restored_groups = {g['site_id']: g for g in restored['product_groups'] if g['old_product_code'] == 'OP1'}
        for site_id in ('site-a', 'site-b'):
            sizes = {s['old_size']: s for s in restored_groups[site_id]['sizes']}
            self.assertEqual(sizes['']['size'], idcode.KEEP_OLD_SIZE)
        self.assertEqual(restored['counts']['unresolved_sizes'], 0)
        self.assertTrue(restored['can_apply'])
        self.assertEqual(restored['size_map'].get('1|OP1@@site@@site-a|'), idcode.KEEP_OLD_SIZE)
        self.assertEqual(restored['size_map'].get('1|OP1@@site@@site-b|'), idcode.KEEP_OLD_SIZE)

    def test_cache_version_and_empty_size_badge_markup(self):
        self.assertIn(f'/rental/app.js?v={APP_VERSION}', HTML)
        self.assertIn('/org-diagram-height.js?v=20261212_idcode_pick_target', HTML)
        self.assertIn('function isOffMasterSize(customerProductId, size, customItemKey)', APP)
        self.assertIn('function sizeWithBadge(size, customerProductId, customItemKey)', APP)
        self.assertIn("return '（未設定）'", APP)

    def test_jsdom_empty_inventory_size_shows_off_master_badge(self):
        _ensure_jsdom()
        result = subprocess.run(
            ['node', str(DOM_JS)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('ok', result.stdout)


if __name__ == '__main__':
    unittest.main()
