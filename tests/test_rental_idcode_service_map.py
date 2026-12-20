"""識別コード取込の区分付き商品対応（ダミーデータのみ）。"""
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
MISMATCH = '選んだ契約が区分と一致しません'


def _xlsx(rows, sheet, headers):
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    ws.append(headers)
    for row in rows:
        ws.append([row.get(h, '') for h in headers])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _b64(blob):
    return base64.b64encode(blob).decode()


def _id_row(**kw):
    base = {h: '' for h in ID_HEADERS}
    base.update(kw)
    return base


class IdcodeServiceMapTest(unittest.TestCase):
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
                dict(id=2, code='P2', name='CL衣', color='', sizes=['M', 'L']),
            ],
            handles=[
                dict(id=10, customer_id=1, product_id=1, embroidery=''),
                dict(id=20, customer_id=1, product_id=2, embroidery=''),
            ],
            sites=[
                dict(id='site-a', customer_id=1, name='本店'),
                dict(id='site-b', customer_id=1, name='支店'),
            ],
            presets=[],
            productDisplay={
                '1': dict(display_name='白衣WEB', photo_version=0),
                '2': dict(display_name='CL衣WEB', photo_version=0),
            },
        )
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,'レンタル契約','個人レンタル','2026-01-01','','',1,NULL,1,?,?,NULL,'レンタル')",
                (now, now),
            )
            self.rental_id = c.execute("SELECT id FROM contracts WHERE name='レンタル契約'").fetchone()[0]
            c.execute(
                'INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)',
                (self.rental_id, 10, 1, 3),
            )
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,'CL契約','その他','2026-01-01','','',1,NULL,1,?,?,NULL,'CL')",
                (now, now),
            )
            self.cl_id = c.execute("SELECT id FROM contracts WHERE name='CL契約'").fetchone()[0]
            c.execute(
                'INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)',
                (self.cl_id, 20, 2, 3),
            )
            for kid, name, site in (
                ('KR-A', '甲レンタル', 'site-a'),
                ('KR-B', '乙レンタル', 'site-b'),
                ('KC-A', '甲CL', 'site-a'),
                ('KC-B', '乙CL', 'site-b'),
            ):
                c.execute(
                    "INSERT INTO wearers(customer_id,employee_code,name,status,site_id,version,created_at,updated_at,external_key) "
                    "VALUES(1,?,?, '在籍',?,1,?,?,?)",
                    (kid, name, site, now, now, 'oldkid:' + kid),
                )
                wid = c.execute('SELECT id FROM wearers WHERE employee_code=?', (kid,)).fetchone()[0]
                c.execute('INSERT INTO wearer_contracts VALUES(?,?)', (wid, self.rental_id))
                c.execute('INSERT INTO wearer_contracts VALUES(?,?)', (wid, self.cl_id))
            c.commit()
        self.contract_file = _xlsx(
            [
                dict(KID='KR-A', 契約区分='P', 削除フラグ=''),
                dict(KID='KR-B', 契約区分='P', 削除フラグ=''),
                dict(KID='KC-A', 契約区分='O', 削除フラグ=''),
                dict(KID='KC-B', 契約区分='O', 削除フラグ=''),
            ],
            'dbo_M_契約マスタ',
            ['KID', '契約区分', '削除フラグ'],
        )

    def tearDown(self):
        self.temp.cleanup()

    def _mixed_rows(self, prefix='M'):
        return [
            _id_row(MasterCode=prefix + 'RA', KID='KR-A', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
            _id_row(MasterCode=prefix + 'RB', KID='KR-B', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
            _id_row(MasterCode=prefix + 'CA', KID='KC-A', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
            _id_row(MasterCode=prefix + 'CB', KID='KC-B', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
        ]

    def _preview(self, rows, **extra):
        blob = _xlsx(rows, idcode.IDCODE_SHEET, ID_HEADERS)
        body = dict(
            file=_b64(blob), filename='id.xlsx',
            contract_file=_b64(self.contract_file), contract_filename='contract.xlsx',
        )
        body.update(extra)
        return idcode.preview(self.path, self.data, body), blob

    def _groups(self, plan, service):
        return [g for g in plan['product_groups'] if g['service_label'] == service and g['old_product_code'] == 'OP1']

    def test_existing_db_creates_service_map_tables_without_changing_old_pk(self):
        legacy_path = Path(self.temp.name) / 'existing.sqlite3'
        r.initialize(legacy_path)
        with sqlite3.connect(legacy_path) as c:
            c.execute('DROP TABLE IF EXISTS legacy_idcode_product_service_map')
            c.execute('DROP TABLE IF EXISTS legacy_idcode_product_site_service_map')
            c.execute('DROP TABLE IF EXISTS legacy_idcode_site_split_service')
            c.commit()
        r.initialize(legacy_path)
        with r.connection(legacy_path) as c:
            names = {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertIn('legacy_idcode_product_service_map', names)
            self.assertIn('legacy_idcode_product_site_service_map', names)
            self.assertIn('legacy_idcode_site_split_service', names)
            old_pk = [row[1] for row in c.execute('PRAGMA table_info(legacy_idcode_product_map)')]
            self.assertEqual(old_pk[:2], ['customer_id', 'old_product_code'])
            site_size_pk = [
                row[1] for row in c.execute('PRAGMA table_info(legacy_idcode_size_site_map)') if row[5]
            ]
            self.assertEqual(site_size_pk, ['customer_id', 'old_product_code', 'site_id', 'old_size'])
            service_pk = [
                row[1] for row in c.execute('PRAGMA table_info(legacy_idcode_product_service_map)') if row[5]
            ]
            self.assertEqual(service_pk, ['customer_id', 'service_label', 'old_product_code'])
            split_pk = [
                row[1] for row in c.execute('PRAGMA table_info(legacy_idcode_site_split_service)') if row[5]
            ]
            self.assertEqual(split_pk, ['customer_id', 'service_label', 'old_product_code'])

    def test_saving_rental_choice_does_not_apply_to_unselected_cl(self):
        plan, _blob = self._preview(
            self._mixed_rows(),
            product_map={'1|レンタル|OP1': f'{self.rental_id}|10'},
            size_map={'1|OP1|M': 'M'},
            save_maps=True,
        )
        rental = self._groups(plan, 'レンタル')[0]
        cl = self._groups(plan, 'CL')[0]
        self.assertEqual(rental['customer_product_id'], 10)
        self.assertEqual(rental['contract_id'], self.rental_id)
        self.assertIsNone(cl['customer_product_id'])
        self.assertNotIn('contract_id', cl)
        self.assertNotIn(MISMATCH, [e['reason'] for e in plan['errors']])
        self.assertGreaterEqual(plan['counts']['unresolved_products'], 1)

        restored, _blob = self._preview(self._mixed_rows('R'))
        rental = self._groups(restored, 'レンタル')[0]
        cl = self._groups(restored, 'CL')[0]
        self.assertEqual(rental['customer_product_id'], 10)
        self.assertEqual(rental['contract_id'], self.rental_id)
        self.assertIsNone(cl['customer_product_id'])
        self.assertNotIn(MISMATCH, [e['reason'] for e in restored['errors']])
        with r.connection(self.path) as c:
            unlabeled = c.execute(
                'SELECT COUNT(*) FROM legacy_idcode_product_map WHERE old_product_code=?',
                ('OP1',),
            ).fetchone()[0]
            labeled = dict(c.execute(
                'SELECT customer_product_id, contract_id FROM legacy_idcode_product_service_map '
                'WHERE service_label=? AND old_product_code=?',
                ('レンタル', 'OP1'),
            ).fetchone())
        self.assertEqual(unlabeled, 0)
        self.assertEqual(labeled['customer_product_id'], 10)
        self.assertEqual(labeled['contract_id'], self.rental_id)

    def test_saved_rental_and_cl_choices_restore_on_later_preview(self):
        product_map = {
            '1|レンタル|OP1': f'{self.rental_id}|10',
            '1|CL|OP1': f'{self.cl_id}|20',
        }
        size_map = {'1|OP1|M': 'M'}
        saved, blob = self._preview(
            self._mixed_rows(),
            product_map=product_map,
            size_map=size_map,
            save_maps=True,
        )
        self.assertEqual(saved['counts']['errors'], 0)
        self.assertEqual(saved['counts']['unresolved_products'], 0)
        self.assertTrue(saved['can_apply'])
        applied = idcode.apply(
            self.path, self.data, self.owner,
            dict(
                confirm=True, file=_b64(blob), filename='id.xlsx',
                contract_file=_b64(self.contract_file), contract_filename='contract.xlsx',
                file_hash=saved['file_hash'], product_file_hash='',
                contract_file_hash=saved['contract_file_hash'],
                product_map=saved['product_map'], size_map=saved['size_map'],
                expected=dict(import_new=4, import_update=0, errors=0),
            ),
            backup_dir=self.backup,
        )
        self.assertEqual(applied['saved'], 4)

        restored, _blob = self._preview(self._mixed_rows('N'))
        rental = self._groups(restored, 'レンタル')[0]
        cl = self._groups(restored, 'CL')[0]
        self.assertEqual(rental['customer_product_id'], 10)
        self.assertEqual(rental['contract_id'], self.rental_id)
        self.assertEqual(cl['customer_product_id'], 20)
        self.assertEqual(cl['contract_id'], self.cl_id)
        self.assertEqual(restored['counts']['errors'], 0)
        self.assertEqual(restored['counts']['unresolved_products'], 0)
        self.assertNotIn(MISMATCH, [e['reason'] for e in restored['errors']])

    def test_unlabeled_saved_rental_contract_does_not_fallback_onto_cl(self):
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute(
                'INSERT INTO legacy_idcode_product_map('
                'customer_id,old_product_code,customer_product_id,custom_item_key,contract_id,updated_at) '
                'VALUES(?,?,?,?,?,?)',
                (1, 'OP1', 10, '', self.rental_id, now),
            )
            c.commit()
        plan, _blob = self._preview(
            [
                _id_row(MasterCode='CLONLY', KID='KC-A', 商品コード='OP1', サイズ='M', 登録年月日='2024-01-01'),
            ],
            size_map={'1|OP1|M': 'M'},
        )
        cl = self._groups(plan, 'CL')[0]
        self.assertIsNone(cl['customer_product_id'])
        self.assertNotIn('contract_id', cl)
        self.assertNotIn(MISMATCH, [e['reason'] for e in plan['errors']])
        self.assertGreaterEqual(plan['counts']['unresolved_products'], 1)

        mixed, _blob = self._preview(self._mixed_rows('U'), size_map={'1|OP1|M': 'M'})
        rental = self._groups(mixed, 'レンタル')[0]
        cl = self._groups(mixed, 'CL')[0]
        self.assertEqual(rental['customer_product_id'], 10)
        self.assertEqual(rental['contract_id'], self.rental_id)
        self.assertIsNone(cl['customer_product_id'])
        self.assertNotIn(MISMATCH, [e['reason'] for e in mixed['errors']])

    def test_site_split_saves_and_restores_choices_per_service(self):
        rental_key = '1|レンタル|OP1'
        cl_key = '1|CL|OP1'
        product_map = {
            f'{rental_key}@@site@@site-a': f'{self.rental_id}|10',
            f'{rental_key}@@site@@site-b': f'{self.rental_id}|10',
            f'{cl_key}@@site@@site-a': f'{self.cl_id}|20',
            f'{cl_key}@@site@@site-b': f'{self.cl_id}|20',
        }
        size_map = {
            '1|OP1@@site@@site-a|M': 'M',
            '1|OP1@@site@@site-b|M': 'M',
        }
        saved, _blob = self._preview(
            self._mixed_rows(),
            product_map=product_map,
            size_map=size_map,
            split_site_keys=[rental_key, cl_key],
            save_maps=True,
        )
        self.assertEqual(set(saved['split_site_keys']), {rental_key, cl_key})
        rental_groups = {g['site_id']: g for g in self._groups(saved, 'レンタル')}
        cl_groups = {g['site_id']: g for g in self._groups(saved, 'CL')}
        self.assertEqual(set(rental_groups), {'site-a', 'site-b'})
        self.assertEqual(set(cl_groups), {'site-a', 'site-b'})
        self.assertEqual(rental_groups['site-a']['customer_product_id'], 10)
        self.assertEqual(rental_groups['site-a']['contract_id'], self.rental_id)
        self.assertEqual(cl_groups['site-b']['customer_product_id'], 20)
        self.assertEqual(cl_groups['site-b']['contract_id'], self.cl_id)
        self.assertEqual(saved['counts']['errors'], 0)

        restored, _blob = self._preview(self._mixed_rows('S'))
        self.assertEqual(set(restored['split_site_keys']), {rental_key, cl_key})
        rental_groups = {g['site_id']: g for g in self._groups(restored, 'レンタル')}
        cl_groups = {g['site_id']: g for g in self._groups(restored, 'CL')}
        self.assertTrue(all(g['site_split'] for g in rental_groups.values()))
        self.assertTrue(all(g['site_split'] for g in cl_groups.values()))
        self.assertEqual(rental_groups['site-a']['contract_id'], self.rental_id)
        self.assertEqual(rental_groups['site-b']['customer_product_id'], 10)
        self.assertEqual(cl_groups['site-a']['contract_id'], self.cl_id)
        self.assertEqual(cl_groups['site-b']['customer_product_id'], 20)
        self.assertEqual(restored['counts']['errors'], 0)
        self.assertNotEqual(rental_groups['site-a']['customer_product_id'], cl_groups['site-a']['customer_product_id'])

        rental_only, _blob = self._preview(
            self._mixed_rows('T'),
            product_map={
                rental_key: f'{self.rental_id}|10',
                f'{cl_key}@@site@@site-a': f'{self.cl_id}|20',
                f'{cl_key}@@site@@site-b': f'{self.cl_id}|20',
            },
            size_map={'1|OP1|M': 'M', '1|OP1@@site@@site-a|M': 'M', '1|OP1@@site@@site-b|M': 'M'},
            split_site_keys=[cl_key],
            save_maps=True,
        )
        self.assertEqual(rental_only['split_site_keys'], [cl_key])
        self.assertEqual(len(self._groups(rental_only, 'レンタル')), 1)
        self.assertFalse(self._groups(rental_only, 'レンタル')[0]['site_split'])
        self.assertEqual(len(self._groups(rental_only, 'CL')), 2)

        again, _blob = self._preview(self._mixed_rows('V'))
        self.assertEqual(again['split_site_keys'], [cl_key])
        self.assertEqual(len(self._groups(again, 'レンタル')), 1)
        self.assertFalse(self._groups(again, 'レンタル')[0]['site_split'])
        self.assertEqual(self._groups(again, 'レンタル')[0]['contract_id'], self.rental_id)
        cl_groups = {g['site_id']: g for g in self._groups(again, 'CL')}
        self.assertEqual(set(cl_groups), {'site-a', 'site-b'})
        self.assertEqual(cl_groups['site-a']['contract_id'], self.cl_id)
        self.assertEqual(again['counts']['errors'], 0)

    def test_site_sizes_restore_when_products_are_still_unselected(self):
        rental_key = '1|レンタル|OP1'
        cl_key = '1|CL|OP1'
        size_map = {
            '1|OP1@@site@@site-a|M': 'M',
            '1|OP1@@site@@site-b|M': 'L',
        }
        saved, _blob = self._preview(
            self._mixed_rows('Z'),
            size_map=size_map,
            split_site_keys=[rental_key, cl_key],
            save_maps=True,
        )
        self.assertEqual(set(saved['split_site_keys']), {rental_key, cl_key})
        self.assertGreaterEqual(saved['counts']['unresolved_products'], 1)
        with r.connection(self.path) as c:
            sizes = {
                (row['site_id'], row['old_size']): row['size']
                for row in c.execute(
                    'SELECT site_id, old_size, size FROM legacy_idcode_size_site_map '
                    'WHERE old_product_code=?',
                    ('OP1',),
                )
            }
            products = c.execute(
                'SELECT COUNT(*) FROM legacy_idcode_product_site_service_map WHERE old_product_code=?',
                ('OP1',),
            ).fetchone()[0]
        self.assertEqual(sizes.get(('site-a', 'M')), 'M')
        self.assertEqual(sizes.get(('site-b', 'M')), 'L')
        self.assertEqual(products, 0)

        restored, _blob = self._preview(self._mixed_rows('Y'))
        self.assertEqual(set(restored['split_site_keys']), {rental_key, cl_key})
        rental_groups = {g['site_id']: g for g in self._groups(restored, 'レンタル')}
        cl_groups = {g['site_id']: g for g in self._groups(restored, 'CL')}
        self.assertEqual(set(rental_groups), {'site-a', 'site-b'})
        self.assertEqual(set(cl_groups), {'site-a', 'site-b'})
        self.assertTrue(all(g['site_split'] for g in rental_groups.values()))
        self.assertTrue(all(g['site_split'] for g in cl_groups.values()))
        self.assertEqual(restored['size_map'].get('1|OP1@@site@@site-a|M'), 'M')
        self.assertEqual(restored['size_map'].get('1|OP1@@site@@site-b|M'), 'L')

        merged, _blob = self._preview(
            self._mixed_rows('W'),
            size_map={'1|OP1|M': 'M'},
            split_site_keys=[],
            save_maps=True,
        )
        self.assertEqual(merged['split_site_keys'], [])
        self.assertEqual(len(self._groups(merged, 'レンタル')), 1)
        self.assertFalse(self._groups(merged, 'レンタル')[0]['site_split'])
        with r.connection(self.path) as c:
            remaining = c.execute(
                'SELECT COUNT(*) FROM legacy_idcode_size_site_map WHERE old_product_code=?',
                ('OP1',),
            ).fetchone()[0]
        self.assertEqual(remaining, 0)
        again, _blob = self._preview(self._mixed_rows('X'))
        self.assertEqual(again['split_site_keys'], [])
        self.assertEqual(len(self._groups(again, 'レンタル')), 1)
        self.assertFalse(self._groups(again, 'レンタル')[0]['site_split'])
        self.assertNotIn('1|OP1@@site@@site-a|M', again['size_map'])

    def _assert_unselected_site_split_restores_only(self, split_service, other_service, prefix):
        split_key = f'1|{split_service}|OP1'
        other_key = f'1|{other_service}|OP1'
        size_map = {
            '1|OP1@@site@@site-a|M': 'M',
            '1|OP1@@site@@site-b|M': 'L',
        }
        saved, _blob = self._preview(
            self._mixed_rows(prefix + 'S'),
            size_map=size_map,
            split_site_keys=[split_key],
            save_maps=True,
        )
        self.assertEqual(saved['split_site_keys'], [split_key])
        self.assertEqual(len(self._groups(saved, split_service)), 2)
        self.assertTrue(all(g['site_split'] for g in self._groups(saved, split_service)))
        self.assertEqual(len(self._groups(saved, other_service)), 1)
        self.assertFalse(self._groups(saved, other_service)[0]['site_split'])
        self.assertGreaterEqual(saved['counts']['unresolved_products'], 1)
        with r.connection(self.path) as c:
            split_rows = {
                (row['service_label'], row['old_product_code'])
                for row in c.execute(
                    'SELECT service_label, old_product_code FROM legacy_idcode_site_split_service'
                )
            }
            products = c.execute(
                'SELECT COUNT(*) FROM legacy_idcode_product_site_service_map WHERE old_product_code=?',
                ('OP1',),
            ).fetchone()[0]
            sizes = {
                (row['site_id'], row['old_size']): row['size']
                for row in c.execute(
                    'SELECT site_id, old_size, size FROM legacy_idcode_size_site_map '
                    'WHERE old_product_code=?',
                    ('OP1',),
                )
            }
        self.assertEqual(split_rows, {(split_service, 'OP1')})
        self.assertEqual(products, 0)
        self.assertEqual(sizes.get(('site-a', 'M')), 'M')
        self.assertEqual(sizes.get(('site-b', 'M')), 'L')

        restored, _blob = self._preview(self._mixed_rows(prefix + 'R'))
        self.assertEqual(restored['split_site_keys'], [split_key])
        split_groups = {g['site_id']: g for g in self._groups(restored, split_service)}
        other_groups = self._groups(restored, other_service)
        self.assertEqual(set(split_groups), {'site-a', 'site-b'})
        self.assertTrue(all(g['site_split'] for g in split_groups.values()))
        self.assertEqual(len(other_groups), 1)
        self.assertFalse(other_groups[0]['site_split'])
        self.assertEqual(other_groups[0]['base_key'], other_key)
        self.assertEqual(restored['size_map'].get('1|OP1@@site@@site-a|M'), 'M')
        self.assertEqual(restored['size_map'].get('1|OP1@@site@@site-b|M'), 'L')

        merged, _blob = self._preview(
            self._mixed_rows(prefix + 'M'),
            size_map={'1|OP1|M': 'M'},
            split_site_keys=[],
            save_maps=True,
        )
        self.assertEqual(merged['split_site_keys'], [])
        self.assertEqual(len(self._groups(merged, split_service)), 1)
        self.assertFalse(self._groups(merged, split_service)[0]['site_split'])
        with r.connection(self.path) as c:
            remaining_sizes = c.execute(
                'SELECT COUNT(*) FROM legacy_idcode_size_site_map WHERE old_product_code=?',
                ('OP1',),
            ).fetchone()[0]
            remaining_splits = c.execute(
                'SELECT COUNT(*) FROM legacy_idcode_site_split_service WHERE old_product_code=?',
                ('OP1',),
            ).fetchone()[0]
        self.assertEqual(remaining_sizes, 0)
        self.assertEqual(remaining_splits, 0)

    def test_rental_only_unselected_site_sizes_do_not_split_cl_on_restore(self):
        self._assert_unselected_site_split_restores_only('レンタル', 'CL', 'A')

    def test_cl_only_unselected_site_sizes_do_not_split_rental_on_restore(self):
        self._assert_unselected_site_split_restores_only('CL', 'レンタル', 'B')

    def test_unlabeled_saved_site_maps_still_restore_without_service_split_state(self):
        now = '2026-01-01T00:00:00'
        with r.connection(self.path) as c:
            c.execute('DELETE FROM legacy_idcode_site_split_service')
            c.execute(
                'INSERT INTO legacy_idcode_product_site_map('
                'customer_id,old_product_code,site_id,customer_product_id,custom_item_key,contract_id,updated_at) '
                'VALUES(?,?,?,?,?,?,?)',
                (1, 'OP1', 'site-a', 10, '', self.rental_id, now),
            )
            c.execute(
                'INSERT INTO legacy_idcode_product_site_map('
                'customer_id,old_product_code,site_id,customer_product_id,custom_item_key,contract_id,updated_at) '
                'VALUES(?,?,?,?,?,?,?)',
                (1, 'OP1', 'site-b', 10, '', self.rental_id, now),
            )
            c.execute(
                'INSERT INTO legacy_idcode_size_site_map('
                'customer_id,old_product_code,site_id,old_size,size,updated_at) VALUES(?,?,?,?,?,?)',
                (1, 'OP1', 'site-a', 'M', 'M', now),
            )
            c.execute(
                'INSERT INTO legacy_idcode_size_site_map('
                'customer_id,old_product_code,site_id,old_size,size,updated_at) VALUES(?,?,?,?,?,?)',
                (1, 'OP1', 'site-b', 'M', 'L', now),
            )
            c.commit()
            labeled = c.execute('SELECT COUNT(*) FROM legacy_idcode_site_split_service').fetchone()[0]
        self.assertEqual(labeled, 0)

        restored, _blob = self._preview(self._mixed_rows('L'), size_map={'1|OP1|M': 'M'})
        self.assertEqual(set(restored['split_site_keys']), {'1|レンタル|OP1', '1|CL|OP1'})
        rental_groups = {g['site_id']: g for g in self._groups(restored, 'レンタル')}
        cl_groups = {g['site_id']: g for g in self._groups(restored, 'CL')}
        self.assertEqual(set(rental_groups), {'site-a', 'site-b'})
        self.assertEqual(set(cl_groups), {'site-a', 'site-b'})
        self.assertTrue(all(g['site_split'] for g in rental_groups.values()))
        self.assertTrue(all(g['site_split'] for g in cl_groups.values()))
        self.assertEqual(rental_groups['site-a']['customer_product_id'], 10)
        self.assertEqual(rental_groups['site-a']['contract_id'], self.rental_id)
        self.assertEqual(restored['size_map'].get('1|OP1@@site@@site-a|M'), 'M')
        self.assertEqual(restored['size_map'].get('1|OP1@@site@@site-b|M'), 'L')


if __name__ == '__main__':
    unittest.main()
