"""識別コード取込の旧商品コード拠点別分割（ダミーデータのみ）。"""
from __future__ import annotations

import base64
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

from rental_management import idcode_import as idcode
from rental_management import service as r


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


class IdcodeSiteSplitTest(unittest.TestCase):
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
            productDisplay={
                '1': dict(display_name='白衣WEB', photo_version=0),
                '2': dict(display_name='作業着WEB', photo_version=0),
            },
        )
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,'契約1','個人レンタル','2026-01-01','','',1,NULL,1,?,?,NULL,'レンタル')",
                (now, now),
            )
            self.contract1 = c.execute('SELECT id FROM contracts').fetchone()[0]
            c.execute(
                'INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)',
                (self.contract1, 10, 1, 3),
            )
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,'契約2','個人レンタル','2026-01-01','','',1,NULL,1,?,?,NULL,'レンタル')",
                (now, now),
            )
            self.contract2 = c.execute("SELECT id FROM contracts WHERE name='契約2'").fetchone()[0]
            c.execute(
                'INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)',
                (self.contract2, 11, 2, 3),
            )
            for kid, name, site in (('KA', '甲', 'site-a'), ('KB', '乙', 'site-b'), ('KN', '丙', None)):
                c.execute(
                    "INSERT INTO wearers(customer_id,employee_code,name,status,site_id,version,created_at,updated_at,external_key) "
                    "VALUES(1,?,?, '在籍',?,1,?,?,?)",
                    (kid, name, site, now, now, 'oldkid:' + kid),
                )
                wid = c.execute('SELECT id FROM wearers WHERE employee_code=?', (kid,)).fetchone()[0]
                c.execute('INSERT INTO wearer_contracts VALUES(?,?)', (wid, self.contract1))
                c.execute('INSERT INTO wearer_contracts VALUES(?,?)', (wid, self.contract2))
            c.commit()

    def tearDown(self):
        self.temp.cleanup()

    def _rows(self, prefix='M'):
        return [
            _id_row(MasterCode=prefix + 'A', KID='KA', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
            _id_row(MasterCode=prefix + 'B', KID='KB', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
            _id_row(MasterCode=prefix + 'N', KID='KN', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
            _id_row(MasterCode=prefix + 'X', KID='KA', 商品コード='OP2', サイズ='M', 登録年月日='2024-01-01'),
        ]

    def _preview(self, rows, **extra):
        blob = _xlsx(rows)
        body = dict(file=_b64(blob), filename='id.xlsx')
        body.update(extra)
        return idcode.preview(self.path, self.data, body), blob

    def _split_maps(self, base_key):
        return dict(
            product_map={
                '1|OP1': f'{self.contract1}|10',
                f'{base_key}@@site@@site-a': f'{self.contract1}|10',
                f'{base_key}@@site@@site-b': f'{self.contract2}|11',
                f'{base_key}@@site@@': '__skip__',
                '1|OP2': f'{self.contract1}|10',
            },
            size_map={
                '1|OP1|M': 'M',
                '1|OP1@@site@@site-a|M': 'M',
                '1|OP1@@site@@site-b|M': 'M',
                '1|OP2|M': 'M',
            },
            split_site_keys=[base_key],
        )

    def test_existing_schema7_db_creates_site_map_tables(self):
        legacy_path = Path(self.temp.name) / 'existing.sqlite3'
        r.initialize(legacy_path)
        with sqlite3.connect(legacy_path) as c:
            c.execute('DROP TABLE IF EXISTS legacy_idcode_product_site_map')
            c.execute('DROP TABLE IF EXISTS legacy_idcode_size_site_map')
            c.commit()
        r.initialize(legacy_path)
        with r.connection(legacy_path) as c:
            names = {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertIn('legacy_idcode_product_site_map', names)
            self.assertIn('legacy_idcode_size_site_map', names)
            product_pk = [row[1] for row in c.execute('PRAGMA table_info(legacy_idcode_product_map)')]
            self.assertEqual(product_pk[:2], ['customer_id', 'old_product_code'])

    def test_preview_reports_site_count_and_splits_by_site(self):
        plan, _blob = self._preview(
            self._rows(),
            product_map={'1|OP1': f'{self.contract1}|10', '1|OP2': f'{self.contract1}|10'},
            size_map={'1|OP1|M': 'M', '1|OP2|M': 'M'},
        )
        op1 = next(g for g in plan['product_groups'] if g['old_product_code'] == 'OP1')
        op2 = next(g for g in plan['product_groups'] if g['old_product_code'] == 'OP2')
        self.assertGreaterEqual(op1['site_count'], 2)
        self.assertEqual(op1['site_count'], 3)
        self.assertFalse(op1['site_split'])
        self.assertEqual(op1['site_id'], '')
        self.assertEqual(op1['site_name'], '')
        self.assertEqual(op1['base_key'], '1|OP1')
        self.assertEqual(op2['site_count'], 1)
        self.assertFalse(op2['site_split'])
        self.assertEqual(plan['split_site_keys'], [])

        split, _blob = self._preview(self._rows(), **self._split_maps(op1['base_key']))
        groups = [g for g in split['product_groups'] if g['old_product_code'] == 'OP1']
        self.assertEqual(len(groups), 3)
        by_site = {g['site_id']: g for g in groups}
        self.assertEqual(set(by_site), {'site-a', 'site-b', ''})
        self.assertTrue(all(g['site_split'] for g in groups))
        self.assertEqual(by_site['site-a']['site_name'], '本店')
        self.assertEqual(by_site['site-b']['site_name'], '支店')
        self.assertEqual(by_site['']['site_name'], '拠点未設定')
        self.assertEqual(by_site['site-a']['customer_product_id'], 10)
        self.assertEqual(by_site['site-a']['contract_id'], self.contract1)
        self.assertEqual(by_site['site-b']['customer_product_id'], 11)
        self.assertEqual(by_site['site-b']['contract_id'], self.contract2)
        self.assertTrue(by_site['']['excluded'])
        self.assertEqual(split['split_site_keys'], ['1|OP1'])
        kept = next(g for g in split['product_groups'] if g['old_product_code'] == 'OP2')
        self.assertFalse(kept['site_split'])

    def test_apply_uses_site_maps_and_records_skipped_site(self):
        plan, blob = self._preview(self._rows(), **self._split_maps('1|OP1'))
        self.assertEqual(plan['counts']['errors'], 0)
        self.assertEqual(plan['counts']['import_new'], 3)
        self.assertEqual(plan['counts']['skip_excluded'], 1)
        self.assertTrue(plan['can_apply'])
        result = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                file_hash=plan['file_hash'], product_file_hash='',
                product_map=plan['product_map'], size_map=plan['size_map'],
                split_site_keys=plan['split_site_keys'],
                expected=dict(import_new=3, import_update=0, errors=0),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(result['saved'], 3)
        with r.connection(self.path) as c:
            loans = {
                row['barcode']: (row['customer_product_id'], row['contract_id'])
                for row in c.execute(
                    'SELECT u.barcode, u.customer_product_id, l.contract_id '
                    'FROM loans l JOIN units u ON u.id=l.unit_id'
                )
            }
            skipped = {
                row['barcode']
                for row in c.execute('SELECT barcode FROM legacy_idcode_skipped_records')
            }
        self.assertEqual(loans['MA'], (10, self.contract1))
        self.assertEqual(loans['MB'], (11, self.contract2))
        self.assertEqual(loans['MX'], (10, self.contract1))
        self.assertNotIn('MN', loans)
        self.assertEqual(skipped, {'MN'})

    def test_saved_site_maps_restore_on_first_preview(self):
        plan, _blob = self._preview(self._rows(), save_maps=True, **self._split_maps('1|OP1'))
        self.assertEqual(plan['split_site_keys'], ['1|OP1'])
        with r.connection(self.path) as c:
            saved = {
                (row['old_product_code'], row['site_id']): dict(row)
                for row in c.execute(
                    'SELECT old_product_code, site_id, customer_product_id, custom_item_key, contract_id '
                    'FROM legacy_idcode_product_site_map'
                )
            }
        self.assertEqual(saved[('OP1', 'site-a')]['customer_product_id'], 10)
        self.assertEqual(saved[('OP1', 'site-b')]['customer_product_id'], 11)
        self.assertEqual(saved[('OP1', '')]['custom_item_key'], idcode.SKIP_PRODUCT)

        restored, blob = self._preview(self._rows('R'))
        self.assertEqual(restored['split_site_keys'], ['1|OP1'])
        groups = {g['site_id']: g for g in restored['product_groups'] if g['old_product_code'] == 'OP1'}
        self.assertEqual(set(groups), {'site-a', 'site-b', ''})
        self.assertEqual(groups['site-a']['customer_product_id'], 10)
        self.assertEqual(groups['site-b']['customer_product_id'], 11)
        self.assertTrue(groups['']['excluded'])

        applied = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                file_hash=restored['file_hash'], product_file_hash='',
                product_map=restored['product_map'], size_map=restored['size_map'],
                split_site_keys=restored['split_site_keys'],
                expected=dict(
                    import_new=restored['counts']['import_new'],
                    import_update=0,
                    errors=restored['counts']['errors'],
                ),
            ),
            backup_dir=self.backup,
        )
        self.assertGreaterEqual(applied['saved'], 1)
        again, _blob = self._preview(self._rows('S'))
        self.assertEqual(again['split_site_keys'], ['1|OP1'])
        again_groups = {g['site_id']: g for g in again['product_groups'] if g['old_product_code'] == 'OP1'}
        self.assertEqual(again_groups['site-a']['customer_product_id'], 10)
        self.assertEqual(again_groups['site-b']['contract_id'], self.contract2)
        self.assertTrue(again_groups['']['excluded'])

    def test_merge_clears_site_maps_and_returns_single_row(self):
        self._preview(self._rows(), save_maps=True, **self._split_maps('1|OP1'))
        merged, _blob = self._preview(
            self._rows('T'),
            product_map={'1|OP1': f'{self.contract1}|10', '1|OP2': f'{self.contract1}|10'},
            size_map={'1|OP1|M': 'M', '1|OP2|M': 'M'},
            split_site_keys=[],
            save_maps=True,
        )
        op1 = [g for g in merged['product_groups'] if g['old_product_code'] == 'OP1']
        self.assertEqual(len(op1), 1)
        self.assertFalse(op1[0]['site_split'])
        self.assertEqual(op1[0]['site_count'], 3)
        self.assertEqual(merged['split_site_keys'], [])
        with r.connection(self.path) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM legacy_idcode_product_site_map').fetchone()[0], 0)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM legacy_idcode_size_site_map').fetchone()[0], 0)
            stored = c.execute(
                'SELECT customer_product_id FROM legacy_idcode_product_map WHERE old_product_code=?',
                ('OP1',),
            ).fetchone()
        self.assertEqual(stored[0], 10)
        restored, _blob = self._preview(self._rows('U'))
        op1 = [g for g in restored['product_groups'] if g['old_product_code'] == 'OP1']
        self.assertEqual(len(op1), 1)
        self.assertFalse(op1[0]['site_split'])
        self.assertEqual(restored['split_site_keys'], [])

    def _site_map_counts(self, code):
        with r.connection(self.path) as c:
            products = c.execute(
                'SELECT COUNT(*) FROM legacy_idcode_product_site_map WHERE old_product_code=?',
                (code,),
            ).fetchone()[0]
            sizes = c.execute(
                'SELECT COUNT(*) FROM legacy_idcode_size_site_map WHERE old_product_code=?',
                (code,),
            ).fetchone()[0]
        return products, sizes

    def test_other_file_save_keeps_unrelated_site_maps(self):
        self._preview(self._rows('A'), save_maps=True, **self._split_maps('1|OP1'))
        self.assertEqual(self._site_map_counts('OP1'), (3, 2))

        other_rows = [
            _id_row(MasterCode='B1', KID='KA', 商品コード='OP2', サイズ='M', 登録年月日='2024-02-01'),
        ]
        other, other_blob = self._preview(
            other_rows,
            product_map={'1|OP2': f'{self.contract1}|10'},
            size_map={'1|OP2|M': 'M'},
            split_site_keys=[],
            save_maps=True,
        )
        self.assertEqual([g['old_product_code'] for g in other['product_groups']], ['OP2'])
        self.assertEqual(self._site_map_counts('OP1'), (3, 2))

        applied = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(other_blob), filename='id.xlsx',
                file_hash=other['file_hash'], product_file_hash='',
                product_map=other['product_map'], size_map=other['size_map'],
                split_site_keys=[],
                expected=dict(
                    import_new=other['counts']['import_new'],
                    import_update=0,
                    errors=other['counts']['errors'],
                ),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(applied['saved'], 1)
        self.assertEqual(self._site_map_counts('OP1'), (3, 2))

        restored, _blob = self._preview(self._rows('C'))
        self.assertEqual(restored['split_site_keys'], ['1|OP1'])
        groups = {g['site_id']: g for g in restored['product_groups'] if g['old_product_code'] == 'OP1'}
        self.assertEqual(set(groups), {'site-a', 'site-b', ''})
        self.assertTrue(all(g['site_split'] for g in groups.values()))
        self.assertEqual(groups['site-a']['customer_product_id'], 10)
        self.assertEqual(groups['site-b']['customer_product_id'], 11)
        self.assertTrue(groups['']['excluded'])


if __name__ == '__main__':
    unittest.main()
