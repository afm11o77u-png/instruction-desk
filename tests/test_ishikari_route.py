import io
import json
import shutil
import sqlite3
import subprocess
import unittest
import zipfile
from pathlib import Path

import ishikari_route as r
import ishikari_shelves as shelves

ROOT = Path(__file__).resolve().parents[1]
LONG = 'ダミー顧客ロング'
SHORT = 'ダミー顧客FT'
THIRD = 'ダミー店YT'
CASES = [
    '株式会社 ダミー顧客FT 支店',
    SHORT,
    '有限会社ダミー顧客ロング店',
    'ダミー店YT札幌',
    '（株）ダミー',
    '【14】',
    '知らない会社',
]


def _block(bid, text, col):
    return dict(id=bid, r=1, c=col, rs=1, cs=1, text=text, size=12,
                bg='#ffffff', fg='#000000', border='', vertical=False)


class IshikariRouteTest(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(':memory:', isolation_level=None)
        data = shelves.read(self.c)['data']
        data['blocks'] = [_block('b1', LONG, 1), _block('b2', SHORT, 2), _block('b3', THIRD, 3)]
        data['items'] = []
        data['route'] = ['b1', 'b2', 'b3']
        shelves.save(self.c, data, 0, 'テスト')
        self.ids = {'b1': 'b1', 'b2': 'b2', 'b3': 'b3'}

    def test_match_rank_alias_and_route_validation(self):
        info = r.info(self.c)
        m = lambda s: r.match(s, info)
        self.assertEqual((m('株式会社 ダミー顧客FT 支店')['name'], m('株式会社 ダミー顧客FT 支店')['rank']), (SHORT, 2))
        self.assertEqual(m(SHORT)['rank'], 2)
        self.assertEqual(m('ダミー店YT札幌')['rank'], 3)
        self.assertEqual(m('有限会社ダミー顧客ロング店')['name'], LONG)  # 長い名称を優先
        self.assertEqual(m('知らない会社')['status'], 'unmatched')
        rank = r.ranker(self.c)
        rows = [dict(customer=x) for x in ['知らない会社', THIRD, 'A社', 'ダミー顧客ロング店', SHORT]]
        self.assertEqual(
            [x['customer'] for x in r.route_sorted(rows, rank)],
            ['ダミー顧客ロング店', SHORT, THIRD, '知らない会社', 'A社'],
        )
        r.save_alias(self.c, '知らない会社 本店', 'b2', 'テスト')
        self.assertEqual(r.ranker(self.c)('知らない会社　本店'), 2)
        with self.assertRaises(ValueError):
            r.save_alias(self.c, 'X社', 'nope')
        data = shelves.read(self.c)['data']
        data['route'] = ['nope']
        with self.assertRaisesRegex(ValueError, 'ルート'):
            shelves.save(self.c, data, 1)

    def test_excel_uses_route_order(self):
        from picking_xlsx import workbook
        rows = [dict(stock='warehouse', customer=x, requester='', name='品', maker='', sku='', size='', condition='', quantity=1, note2='')
                for x in ['A社', THIRD, 'ダミー顧客FT札幌']]
        book = workbook(dict(number='PK-000001', date='2026-11-26', title='t', rows=rows), r.ranker(self.c))
        xml = zipfile.ZipFile(io.BytesIO(book)).read('xl/worksheets/sheet1.xml').decode()
        self.assertLess(xml.index('ダミー顧客FT札幌'), xml.index(THIRD))
        self.assertLess(xml.index(THIRD), xml.index('A社'))

    def test_route_undo_wired(self):
        html = (ROOT / 'stock-desk/static/ishikari-2f.html').read_text(encoding='utf-8')
        js = (ROOT / 'stock-desk/static/ishikari-2f.js').read_text(encoding='utf-8')
        self.assertLess(html.index('id="route-clear"'), html.index('id="route-undo"'))
        self.assertIn('routeUndo.push(routeIds())', js)

    @unittest.skipUnless(shutil.which('node'), 'node がありません')
    def test_js_matches_python(self):
        info = r.info(self.c)
        script = ("const r=require(%s);const info=%s;console.log(JSON.stringify(%s.map(s=>[r.routeKey(s),r.routeMatch(s,info)])))"
                  % (json.dumps(str(ROOT / 'picking-route.js')), json.dumps(info, ensure_ascii=False), json.dumps(CASES, ensure_ascii=False)))
        out = json.loads(subprocess.run(['node', '-e', script], capture_output=True, text=True, check=True, encoding='utf-8').stdout)
        self.assertEqual(out, [[r.route_key(s), r.match(s, info)] for s in CASES])


if __name__ == '__main__':
    unittest.main()
