"""工場フラグ補完の一括処理（ダミーデータのみ）。"""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cleaning_sort
from rental_management import service as rental


STATUS_NAMES = {
    '0': '履歴無し',
    '1': '工場入荷',
    '2': '客先',
    '3': '染み抜き',
    '4': '染み抜き完了',
    '5': '修理中',
    '6': '修理完了',
    '7': '破損交換',
}


class FactoryFlagBackfillTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.path = self.root / 'rental.sqlite3'
        self.sort = self.root / 'cleaning_sort.sqlite3'
        rental.initialize(self.path)
        cleaning_sort.initialize(self.sort)

    def tearDown(self):
        self.temp.cleanup()

    def stored_flag(self, barcode):
        with sqlite3.connect(self.sort) as c:
            row = c.execute('SELECT status FROM factory_flags WHERE barcode=?', (barcode,)).fetchone()
        return None if not row else row[0]

    def add_legacy_unit(self, barcode, status, asset_no):
        now = '2026-01-01T00:00:00'
        with sqlite3.connect(self.path) as c:
            c.execute(
                "INSERT INTO units(customer_id,asset_code,barcode,customer_product_id,product_id,size,status,"
                "acquired_date,notes,version,created_at,updated_at,external_key,ownership,wash_count,branch_no,"
                "relabel_needed,unreturned) VALUES(1,?,?,10,1,'M','待機','','',1,?,?,?,'未確認',0,'',0,0)",
                (f'RU-{asset_no:08d}', barcode, now, now, f'oldmc:{barcode}'),
            )
            unit_id = c.execute('SELECT id FROM units WHERE barcode=?', (barcode,)).fetchone()[0]
            c.execute(
                'INSERT INTO unit_legacy(unit_id,payload,created_at,updated_at) VALUES(?,?,?,?)',
                (unit_id, json.dumps({'状態フラグ': status}, ensure_ascii=False), now, now),
            )
            c.commit()

    def test_missing_flags_are_saved_from_legacy_status(self):
        for index, (code, name) in enumerate(STATUS_NAMES.items(), start=1):
            barcode = f'MISS{code}'
            self.add_legacy_unit(barcode, code, index)
            self.assertIsNone(self.stored_flag(barcode))
        saved = cleaning_sort.backfill_factory_flags_from_legacy(self.sort, self.path)
        self.assertEqual(saved, 8)
        for code, name in STATUS_NAMES.items():
            self.assertEqual(self.stored_flag(f'MISS{code}'), name)

    def test_existing_flags_are_not_overwritten(self):
        self.add_legacy_unit('KEEP1', '5', 1)
        self.add_legacy_unit('KEEP2', '2', 2)
        with sqlite3.connect(self.sort) as c:
            c.execute(
                "INSERT INTO factory_flags(barcode, status, product_name, updated_at) VALUES(?,?,?,?)",
                ('KEEP1', '客先', '', '2026-01-02 00:00:00'),
            )
            c.execute(
                "INSERT INTO factory_flags(barcode, status, product_name, updated_at) VALUES(?,?,?,?)",
                ('KEEP2', '修理完了', '', '2026-01-02 00:00:00'),
            )
            c.commit()
        saved = cleaning_sort.backfill_factory_flags_from_legacy(self.sort, self.path)
        self.assertEqual(saved, 0)
        self.assertEqual(self.stored_flag('KEEP1'), '客先')
        self.assertEqual(self.stored_flag('KEEP2'), '修理完了')
        cleaning_sort.initialize(self.sort, self.path)
        self.assertEqual(self.stored_flag('KEEP1'), '客先')
        self.assertEqual(self.stored_flag('KEEP2'), '修理完了')

    def test_saved_flags_are_not_rechecked_per_barcode(self):
        count = 80
        now = '2026-01-01T00:00:00'
        with sqlite3.connect(self.path) as rental_conn, sqlite3.connect(self.sort) as sort_conn:
            for index in range(1, count + 1):
                barcode = f'BULK{index:04d}'
                rental_conn.execute(
                    "INSERT INTO units(customer_id,asset_code,barcode,customer_product_id,product_id,size,status,"
                    "acquired_date,notes,version,created_at,updated_at,external_key,ownership,wash_count,branch_no,"
                    "relabel_needed,unreturned) VALUES(1,?,?,10,1,'M','待機','','',1,?,?,?,'未確認',0,'',0,0)",
                    (f'RU-{index:08d}', barcode, now, now, f'oldmc:{barcode}'),
                )
                unit_id = rental_conn.execute('SELECT id FROM units WHERE barcode=?', (barcode,)).fetchone()[0]
                rental_conn.execute(
                    'INSERT INTO unit_legacy(unit_id,payload,created_at,updated_at) VALUES(?,?,?,?)',
                    (unit_id, json.dumps({'状態フラグ': '1'}, ensure_ascii=False), now, now),
                )
                sort_conn.execute(
                    "INSERT INTO factory_flags(barcode, status, product_name, updated_at) VALUES(?,?,?,?)",
                    (barcode, '客先', '', now),
                )
            rental_conn.commit()
            sort_conn.commit()

        sort_connects = []
        real_connect = sqlite3.connect
        sort_name = self.sort.name

        def counting_connect(database, *args, **kwargs):
            text = str(database)
            if sort_name in text:
                sort_connects.append(text)
            return real_connect(database, *args, **kwargs)

        with patch('cleaning_sort.sqlite3.connect', side_effect=counting_connect):
            saved = cleaning_sort.backfill_factory_flags_from_legacy(self.sort, self.path)
        self.assertEqual(saved, 0)
        self.assertLess(len(sort_connects), 10)
        self.assertLess(len(sort_connects), count)
        self.assertEqual(self.stored_flag('BULK0001'), '客先')
        self.assertEqual(self.stored_flag(f'BULK{count:04d}'), '客先')

    def test_issue_new_saves_no_history_flag(self):
        now = '2026-01-01T00:00:00'
        with rental.connection(self.path) as c:
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,external_key,service_type) "
                "VALUES(1,'契約','個人レンタル','2026-01-01','','',1,NULL,1,?,?,NULL,'レンタル')",
                (now, now),
            )
            cid = c.execute('SELECT id FROM contracts').fetchone()[0]
            c.execute(
                'INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)',
                (cid, 10, 1, 8),
            )
            c.execute(
                "INSERT INTO wearers(customer_id,employee_code,name,status,site_id,version,created_at,updated_at,external_key) "
                "VALUES(1,'E1','ダミー太郎','在籍','s1',1,?,?,?)",
                (now, now, 'oldkid:K1'),
            )
            wid = c.execute('SELECT id FROM wearers').fetchone()[0]
            c.execute('INSERT INTO wearer_contracts VALUES(?,?)', (wid, cid))
            c.commit()
        data = dict(
            customers=[dict(id=1, name='ダミー顧客甲', customerCode='A')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='')],
            sites=[dict(id='s1', customer_id=1, name='本店')],
            presets=[],
        )
        owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        issued = rental.save(self.path, data, owner, dict(
            entity='loan', action='issue_new', customer_id=1, wearer_id=wid,
            customer_product_id=10, size='M', issued_date='2026-11-01',
        ))
        self.assertEqual(self.stored_flag(issued['barcode']), '履歴無し')


if __name__ == '__main__':
    unittest.main()
