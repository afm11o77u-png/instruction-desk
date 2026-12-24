"""着用者一覧とバーコード発行の読み順（ダミーデータのみ）。"""
from __future__ import annotations

import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook

from rental_management import name_reading
from rental_management import service as r


class WearerGojuonSortTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='ダミー顧客甲')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='')],
            sites=[
                dict(id='site-a', customer_id=1, name='本店'),
                dict(id='site-b', customer_id=1, name='札幌店'),
                dict(id='site-c', customer_id=1, name='旭川店'),
            ],
            presets=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body):
        return r.save(self.path, self.data, self.owner, body)

    def wearer(self, **kwargs):
        body = dict(entity='wearer', customer_id=1, status='在籍', contract_ids=[], employee_code='')
        body.update(kwargs)
        return self.save(body)['id']

    def listed(self, **params):
        return r.get(self.path, self.data, dict(entity='wearers', customer_id=1, **params))

    def roster(self, **params):
        return r.wearer_roster(self.path, self.data, dict(customer_id=1, **params))

    def stored(self, wearer_id):
        with sqlite3.connect(self.path) as conn:
            conn.row_factory = sqlite3.Row
            return dict(conn.execute('SELECT id,name,kana,kana_reading FROM wearers WHERE id=?', (wearer_id,)).fetchone())

    def test_kanji_names_sort_by_reading_not_character_code(self):
        aoki = self.wearer(name='青木', kana='')
        ito = self.wearer(name='伊藤', kana='')
        kato = self.wearer(name='加藤花子', kana='')
        sato = self.wearer(name='佐藤', kana='ワタナベ')
        suzuki = self.wearer(name='鈴木', kana='スズキ')
        unknown = self.wearer(name='###', kana='')
        same_a = self.wearer(name='山田太郎', kana='')
        same_b = self.wearer(name='山田太郎', kana='')

        roster_names = [row['name'] for row in self.roster()['rows']]
        listed_names = [row['name'] for row in self.listed()['rows']]
        expected = ['青木', '伊藤', '加藤花子', '鈴木', '山田太郎', '山田太郎', '佐藤', '###']
        self.assertEqual(roster_names, expected)
        self.assertEqual(listed_names, expected)
        self.assertEqual([row['id'] for row in self.roster()['rows'] if row['name'] == '山田太郎'], [same_a, same_b])
        self.assertNotEqual(roster_names, sorted(roster_names))
        self.assertEqual(self.stored(sato)['kana'], 'ワタナベ')
        self.assertEqual(self.stored(aoki)['kana'], '')
        self.assertEqual(self.stored(ito)['kana'], '')
        self.assertEqual(self.stored(kato)['kana'], '')
        self.assertEqual(self.stored(suzuki)['kana'], 'スズキ')
        self.assertEqual(self.stored(unknown)['kana'], '')
        self.assertTrue(self.stored(aoki)['kana_reading'])
        self.assertNotEqual(self.stored(aoki)['kana_reading'], self.stored(aoki)['kana'])

        listed = self.listed()
        self.assertTrue(all('kana_reading' not in row for row in listed['rows']))
        self.assertEqual(listed['rows'][-2]['kana'], 'ワタナベ')
        self.assertEqual(listed['rows'][0]['kana'], '')

    def test_furigana_beats_estimated_reading(self):
        self.wearer(name='佐藤', kana='')
        self.wearer(name='鈴木', kana='アオキ')
        names = [row['name'] for row in self.roster()['rows']]
        self.assertEqual(names, ['鈴木', '佐藤'])
        stored = {row['name']: row for row in (
            self.stored(i) for i in [row['id'] for row in self.listed()['rows']]
        )}
        self.assertEqual(stored['鈴木']['kana'], 'アオキ')
        self.assertEqual(stored['鈴木']['kana_reading'], name_reading.estimate_reading('鈴木'))
        self.assertNotEqual(stored['鈴木']['kana'], stored['鈴木']['kana_reading'])

    def test_estimated_reading_is_not_written_to_kana_and_updates_on_rename(self):
        wearer_id = self.wearer(name='青木', kana='')
        first = self.stored(wearer_id)
        self.assertEqual(first['kana'], '')
        self.assertEqual(first['kana_reading'], name_reading.estimate_reading('青木'))
        listed = self.listed(id=wearer_id)['rows'][0]
        self.assertEqual(listed['kana'], '')
        self.assertNotIn('kana_reading', listed)

        current = r.get(self.path, self.data, dict(entity='wearers', id=wearer_id))['rows'][0]
        self.save(dict(
            entity='wearer', id=wearer_id, customer_id=1, name='伊藤', kana='',
            status='在籍', contract_ids=[], version=current['version'],
        ))
        renamed = self.stored(wearer_id)
        self.assertEqual(renamed['name'], '伊藤')
        self.assertEqual(renamed['kana'], '')
        self.assertEqual(renamed['kana_reading'], name_reading.estimate_reading('伊藤'))

        current = r.get(self.path, self.data, dict(entity='wearers', id=wearer_id))['rows'][0]
        self.save(dict(
            entity='wearer', id=wearer_id, customer_id=1, name='伊藤', kana='ワタナベ',
            status='在籍', contract_ids=[], version=current['version'],
        ))
        with_kana = self.stored(wearer_id)
        self.assertEqual(with_kana['kana'], 'ワタナベ')
        self.assertEqual(with_kana['kana_reading'], name_reading.estimate_reading('伊藤'))

    def test_existing_wearer_estimates_once_on_first_need(self):
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                "INSERT INTO wearers(customer_id,employee_code,name,kana,status,created_at,updated_at) "
                "VALUES(1,'','加藤','','在籍','2020-01-01T00:00:00','2020-01-01T00:00:00')"
            )
            wearer_id = conn.execute('SELECT id FROM wearers').fetchone()[0]
            self.assertIsNone(conn.execute('SELECT kana_reading FROM wearers WHERE id=?', (wearer_id,)).fetchone()[0])

        first = self.listed()
        self.assertEqual([row['name'] for row in first['rows']], ['加藤'])
        stored = self.stored(wearer_id)
        self.assertEqual(stored['kana'], '')
        self.assertEqual(stored['kana_reading'], name_reading.estimate_reading('加藤'))

        with patch.object(r, 'estimate_reading', wraps=r.estimate_reading) as mocked:
            second = self.roster()
            self.listed()
        self.assertEqual(mocked.call_count, 0)
        self.assertEqual([row['name'] for row in second['rows']], ['加藤'])
        self.assertEqual(self.stored(wearer_id)['kana'], '')

    def test_barcode_pages_keep_reading_order_after_filter(self):
        readings = []
        for a in 'あいうえおかきくけこさしすせそたちつてと':
            for b in 'あいう':
                readings.append(a + b)
        readings = readings[:55]
        ids = []
        for reading in reversed(readings):
            ids.append(self.wearer(name='ダミー' + reading, kana=reading, department='営業部' if reading < 'かあ' else '総務部'))
        self.wearer(name='対象外', kana='あああ', department='総務部', status='退職')

        page1 = self.listed(page=1, status='在籍')
        page2 = self.listed(page=2, status='在籍')
        self.assertEqual(page1['total'], 55)
        self.assertEqual(len(page1['rows']), 50)
        self.assertEqual(len(page2['rows']), 5)
        self.assertEqual([row['kana'] for row in page1['rows']], readings[:50])
        self.assertEqual([row['kana'] for row in page2['rows']], readings[50:])
        self.assertEqual(page1['rows'][-1]['kana'], readings[49])
        self.assertEqual(page2['rows'][0]['kana'], readings[50])

        filtered = self.listed(page=1, status='在籍', department='営業部')
        expected = [reading for reading in readings if reading < 'かあ']
        self.assertEqual([row['kana'] for row in filtered['rows']], expected)
        searched = self.listed(q='ダミーか', status='在籍')
        self.assertTrue(searched['rows'])
        self.assertEqual(
            [row['kana'] for row in searched['rows']],
            [reading for reading in readings if reading.startswith('か')],
        )

    def test_excel_matches_roster_order_and_filters_still_work(self):
        self.wearer(name='鈴木', kana='', department='総務部', site_id='site-b', status='在籍')
        self.wearer(name='青木', kana='', department='営業部', site_id='site-a', status='在籍')
        self.wearer(name='伊藤', kana='', department='営業部', site_id='site-a', status='休止')
        self.wearer(name='佐藤', kana='ワタナベ', department='営業部', site_id='site-a', status='在籍')

        roster = self.roster(site_id='site-a', department='営業部', status='在籍')
        self.assertEqual([row['name'] for row in roster['rows']], ['青木', '佐藤'])
        searched = self.roster(q='青木')
        self.assertEqual([row['name'] for row in searched['rows']], ['青木'])

        code, blob, *_ = r.wearer_roster_xlsx(
            self.path, self.data, dict(customer_id=1, site_id='site-a', department='営業部', status='在籍'),
        )
        self.assertEqual(code, 200)
        sheet = load_workbook(io.BytesIO(blob)).active
        excel_names = [sheet.cell(row, 2).value for row in range(3, 3 + len(roster['rows']))]
        self.assertEqual(excel_names, [row['name'] for row in roster['rows']])
        self.assertEqual([row['name'] for row in self.data['sites']], ['本店', '札幌店', '旭川店'])

    def test_kana_normalization_treats_hiragana_katakana_dakuten_and_small_kana_alike(self):
        self.assertEqual(name_reading.normalize_reading('ガク'), name_reading.normalize_reading('がく'))
        self.assertEqual(name_reading.normalize_reading('ｷﾞﾝ'), name_reading.normalize_reading('ぎん'))
        self.assertEqual(name_reading.normalize_reading('きょう'), name_reading.normalize_reading('きよう'))
        self.assertLess(
            name_reading.wearer_sort_key(dict(id=1, name='かく', kana='カク', kana_reading='')),
            name_reading.wearer_sort_key(dict(id=2, name='がく', kana='ガク', kana_reading='')),
        )
        self.assertLess(
            name_reading.wearer_sort_key(dict(id=1, name='はん', kana='ハン', kana_reading='')),
            name_reading.wearer_sort_key(dict(id=2, name='ばん', kana='バン', kana_reading='')),
        )
        self.assertLess(
            name_reading.wearer_sort_key(dict(id=1, name='ばん', kana='バン', kana_reading='')),
            name_reading.wearer_sort_key(dict(id=2, name='ぱん', kana='パン', kana_reading='')),
        )

    def test_initialize_adds_internal_reading_column_without_touching_kana(self):
        old = Path(self.temp.name) / 'old.sqlite3'
        schema = r.SCHEMA.replace(',kana_reading TEXT', '')
        with sqlite3.connect(old) as conn:
            conn.executescript(schema)
            conn.execute(
                "INSERT INTO wearers(customer_id,employee_code,name,kana,status,created_at,updated_at) "
                "VALUES(1,'','青木','','在籍','2020-01-01T00:00:00','2020-01-01T00:00:00')"
            )
        r.initialize(old)
        with sqlite3.connect(old) as conn:
            cols = {row[1] for row in conn.execute('PRAGMA table_info(wearers)')}
            kana, reading = conn.execute('SELECT kana,kana_reading FROM wearers').fetchone()
        self.assertIn('kana_reading', cols)
        self.assertEqual(kana, '')
        self.assertIsNone(reading)


if __name__ == '__main__':
    unittest.main()
