"""ネーム情報（ソース）：Excel取り込み・書き出し・差分・反映（合成データ）。"""
import base64, io, json, sqlite3, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import openpyxl
import names, name_source


def _db():
    c = sqlite3.connect(':memory:')
    c.row_factory = sqlite3.Row
    c.execute('CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)')
    c.execute('CREATE TABLE orders (id INTEGER PRIMARY KEY, payload TEXT NOT NULL DEFAULT "{}")')
    c.execute('CREATE TABLE users (id INTEGER PRIMARY KEY, login TEXT, name TEXT, role TEXT, active INTEGER DEFAULT 1, must_change INTEGER DEFAULT 0)')
    names.schema(c)
    name_source.schema(c)
    return c


def _h(role='owner'):
    return SimpleNamespace(user={'id': 1, 'name': 'テスト', 'role': role, 'active': 1, 'must_change': 0}, path='/api/name-source')


def _workbook():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws['B2'] = '見出し'
    heads = ['顧客名', '貼付け部位', '大きさ', '色', 'フォント', 'フォントサイズ', '太字', '列', '名前', '定型', '段サイズ（上下幅/左右/上下）', '備考', '個人的メモ', '担当']
    for i, h in enumerate(heads):
        ws.cell(4, 3 + i, h)
    rows = [
        ['テスト食品', '白衣：左袖25cm', '大ネーム', '白', 'HG丸ゴシック', '大汎用', '〇', 1, 'フルネーム', None, None, None, None, '担当A'],
        [None, '白下：左前\u3000帽子：右耳上', '小ネーム', '男性：青\u3000女性：赤', 'MSPゴシック', 36, '〇', 1, '苗字のみ', None, None, None, None, None],
        [None, '部署名：製造、物流', None, None, None, None, None, None, None, None, None, None, None, None],
        ['見本商店', '帽子：後頭部', '小ネーム', '緑', 'HG丸ゴシック', '小汎用', None, 1, 'フルネーム', None, None, None, None, None],
    ]
    for r, values in enumerate(rows, start=5):
        for i, v in enumerate(values):
            ws.cell(r, 3 + i, v)
    ws.merge_cells('C5:C7')
    ws.merge_cells('P5:P7')
    ws.merge_cells('D7:O7')
    out = io.BytesIO()
    wb.save(out)
    return base64.b64encode(out.getvalue()).decode()


def _web(c):
    fields = dict(reading='', heading='', note='', pending='', caption='', departments=[], unknown=False, blank=False, reasons=[])
    cid = names._apply_customer(c, dict(fields, customer='テスト食品'), None)
    big = names._write_format(c, dict(fields, customer='テスト食品', format='大ネーム（フルネーム）', placement='白衣：左袖25cm',
                                      groups=[], colors=[], fixed='白', width=80, height=50, small=False), cid)
    small = names._write_format(c, dict(fields, customer='テスト食品', format='小ネーム（苗字）', placement='白下：左前／帽子：左耳上',
                                        groups=['男性', '女性'], colors=['青', '赤'], fixed='', width=50, height=24, small=True), cid)
    c.execute("UPDATE name_formats SET family='MS PGothic', maximum_font=36 WHERE id=?", (small,))
    oid = names._apply_customer(c, dict(fields, customer='ほか商事'), None)
    other = names._write_format(c, dict(fields, customer='ほか商事', format='大ネーム', placement='白衣：左胸',
                                        groups=[], colors=[], fixed='青', width=80, height=50, small=False), oid)
    return big, small, other


class NameSourceTest(unittest.TestCase):
    def test_import_export_diff_apply(self):
        c = _db()
        big, small, other = _web(c)
        code, res = name_source.import_excel(_h(), c, {'data': _workbook(), 'confirm': True})
        self.assertEqual(code, 200)
        self.assertEqual(res['imported']['rows'], 3)
        self.assertEqual(res['imported']['notes'], 1)
        self.assertEqual(res['autoLinked'], 2)

        # 書き出し→読み直しで同じ内容（結合・補足行・ネームID）
        parsed = name_source.parse_workbook(name_source.build_workbook(c))
        stored = [dict(r) for r in c.execute('SELECT * FROM name_source_rows ORDER BY position')]
        self.assertEqual([p['kind'] for p in parsed['rows']], [r['kind'] for r in stored])
        for p, r in zip(parsed['rows'], stored):
            for k in name_source.TEXT_KEYS:
                self.assertEqual(p.get(k, ''), r[k], k)
            self.assertEqual(p['name_id'], name_source._id_text(r['format_id']))

        items, counts = name_source.compute(c)
        self.assertEqual(counts, {'changed': 1, 'source_only': 1, 'web_only': 1, 'same': 1})
        changed = next(i for i in items if i['type'] == 'changed')
        self.assertEqual([d['field'] for d in changed['diffs']], ['placement'])

        # 一般ユーザーは反映できない
        code, _ = name_source.apply(_h('sales'), c, {'choices': {changed['key']: 'to_web'}})
        self.assertEqual(code, 403)

        src_only = next(i for i in items if i['type'] == 'source_only')
        web_only = next(i for i in items if i['type'] == 'web_only')
        code, res = name_source.apply(_h(), c, {'choices': {changed['key']: 'to_web', src_only['key']: 'to_web', web_only['key']: 'to_source'}})
        self.assertEqual(code, 200)
        self.assertEqual(res['done'], {'to_web': 1, 'to_source': 0, 'created_web': 1, 'created_source': 1})
        self.assertEqual(c.execute('SELECT placement FROM name_formats WHERE id=?', (small,)).fetchone()[0], '白下：左前／帽子：右耳上')
        _, counts = name_source.compute(c)
        self.assertEqual(counts, {'changed': 0, 'source_only': 0, 'web_only': 0, 'same': 4})
        self.assertEqual(c.execute("SELECT COUNT(*) FROM name_source_history WHERE action IN ('ソース→WEB','WEB→ソース')").fetchone()[0], 3)

    def test_link_conflict_and_owner_only_edit(self):
        c = _db()
        big, small, _ = _web(c)
        name_source.import_excel(_h(), c, {'data': _workbook(), 'confirm': True})
        rows = c.execute("SELECT id, format_id FROM name_source_rows WHERE kind='row' ORDER BY position").fetchall()
        code, res = name_source.save_cell(_h(), c, {'id': rows[2]['id'], 'field': 'name_id', 'value': name_source._id_text(big)})
        self.assertEqual(code, 400)
        code, _ = name_source.save_cell(_h('sales'), c, {'id': rows[0]['id'], 'field': 'memo', 'value': 'x'})
        self.assertEqual(code, 403)

    def test_non_owner_cannot_view(self):
        """主管理者以外は一覧・書き出し・差分も見られない。"""
        c = _db()
        _web(c)
        name_source.import_excel(_h(), c, {'data': _workbook(), 'confirm': True})
        for role in ('sales', 'floor', 'floor2', 'floor3', 'warehouse'):
            code, body = name_source.list_rows(_h(role), c)
            self.assertEqual(code, 403, role)
            self.assertNotIn('rows', body if isinstance(body, dict) else {})
            result = name_source.export_excel(_h(role), c)
            self.assertEqual(result[0], 403, role)
            code, body = name_source.diff(_h(role), c, {})
            self.assertEqual(code, 403, role)
            self.assertNotIn('items', body if isinstance(body, dict) else {})
        code, body = name_source.list_rows(_h(), c)
        self.assertEqual(code, 200)
        self.assertGreater(len(body['rows']), 0)
        code, body = name_source.diff(_h(), c, {})
        self.assertEqual(code, 200)
        self.assertIn('counts', body)



if __name__ == '__main__':
    unittest.main()


def _json_payload(rows, schema_version=1, **extra):
    data = {'schemaVersion': schema_version, 'rows': rows}
    data.update(extra)
    return data


def _spec(kind, customer='サンプル商事', hidden=False, pending='', identity='', extra=None):
    spec = {
        'specVersion': 1,
        'app': {
            'kind': kind,
            'customerIndex': 1,
            'customerReading': 'さんぷるしょうじ',
            'settingsIdentity': identity,
            'sourceRow': 1,
            'previousSourceRow': 0,
            'hiddenCustomer': hidden,
            'pending': pending,
        },
        'label': {'size': 'large', 'layout': 'HeadingName'},
        'text': {'format': '大ネーム'},
        'fonts': {'family': 'HG丸ゴシック'},
        'bands': {'upperMm': 12, 'lowerMm': 12},
        'input': {'needsName': True},
        'colors': {'fixedColor': ''},
        'barcode': {'type': 'none'},
    }
    if extra:
        spec.update(extra)
    return spec


def _row(customer='サンプル商事', placement='白衣：左胸', form_name='大ネーム',
         kind='row', note='', name_id='', memo='', assignee='', spec=None, **fields):
    item = {
        'kind': kind, 'customer': customer, 'placement': placement, 'size': '大', 'color': '白',
        'font': 'HG丸ゴシック', 'font_size': '上段 14pt', 'bold': '標準', 'lines': '2段',
        'name_rule': '', 'fixed_text': customer, 'band': '上12mm／下12mm', 'note': note,
        'memo': memo, 'assignee': assignee, 'name_id': name_id, 'form_name': form_name, 'dims': '80×50',
        'spec': spec if spec is not None else _spec(0, customer),
    }
    item.update(fields)
    return item


class NameSourceJsonTest(unittest.TestCase):
    def test_schema_adds_spec_column(self):
        c = sqlite3.connect(':memory:')
        c.row_factory = sqlite3.Row
        c.execute('''CREATE TABLE name_source_rows (
            id INTEGER PRIMARY KEY AUTOINCREMENT, position REAL NOT NULL, kind TEXT NOT NULL DEFAULT 'row',
            format_id INTEGER, customer TEXT NOT NULL DEFAULT '', placement TEXT NOT NULL DEFAULT '',
            size TEXT NOT NULL DEFAULT '', color TEXT NOT NULL DEFAULT '', font TEXT NOT NULL DEFAULT '',
            font_size TEXT NOT NULL DEFAULT '', bold TEXT NOT NULL DEFAULT '', lines TEXT NOT NULL DEFAULT '',
            name_rule TEXT NOT NULL DEFAULT '', fixed_text TEXT NOT NULL DEFAULT '', band TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '', memo TEXT NOT NULL DEFAULT '', assignee TEXT NOT NULL DEFAULT '',
            form_name TEXT NOT NULL DEFAULT '', dims TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT '', updated_by TEXT NOT NULL DEFAULT '')''')
        c.execute('''CREATE TABLE name_source_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, actor TEXT NOT NULL DEFAULT '',
            action TEXT NOT NULL, row_id INTEGER, format_id INTEGER, detail TEXT NOT NULL DEFAULT '{}')''')
        c.execute("INSERT INTO name_source_rows(position, kind, customer) VALUES(1,'row','サンプル商事')")
        name_source.schema(c)
        for table in ('name_source_rows', 'name_source_history'):
            cols = {r[1] for r in c.execute(f'PRAGMA table_info({table})')}
            self.assertIn('spec', cols, table)
        row = c.execute('SELECT spec, customer FROM name_source_rows').fetchone()
        self.assertIsNone(row['spec'])

    def test_import_json_preview_apply_and_preserve(self):
        c = _db()
        big, small, other = _web(c)
        # 既存行（WEB紐づけ・メモあり、specなし）
        c.execute(
            "INSERT INTO name_source_rows(position, kind, format_id, customer, placement, form_name, memo, assignee, updated_at, updated_by) "
            "VALUES(1,'row',?,'サンプル商事','白衣：左胸','大ネーム','残すメモ','担当A','','')",
            (big,))
        rows = [
            _row(spec=_spec(10, hidden=True, pending='印刷保留の例')),
            _row(kind='note', placement='', form_name='大ネーム', note='部署: 総務部、製造部', spec={}),
            _row(kind='note', placement='', form_name='大ネーム', note='役職: 課長、主任', spec={}, size='', color='', font='', font_size='', bold='', lines='', band='', dims='', fixed_text=''),
            _row(customer='見本商店', placement='帽子：後頭部', form_name='小ネーム', spec=_spec(11, customer='見本商店')),
        ]
        payload = _json_payload(rows, exportedAt='2026-11-30T10:00:00+09:00', app='togo-name-label')

        code, body = name_source.import_json(_h(), c, {'data': payload})
        self.assertEqual(code, 200)
        # 文言が違うので既存1行は削除、JSON 4行は追加（初回は内容不一致になりうる）
        self.assertEqual(body['preview']['counts']['added'], 4)
        self.assertEqual(body['preview']['counts']['deleted'], 1)
        self.assertEqual(c.execute('SELECT COUNT(*) FROM name_source_rows').fetchone()[0], 1)
        self.assertFalse(any(i['op']=='changed' and any(d['field'] in ('memo','assignee','name_id') for d in i.get('diffs') or []) for i in body['preview']['items']))

        # 確認なしでは反映しない
        self.assertEqual(c.execute('SELECT COUNT(*) FROM name_source_history').fetchone()[0], 0)

        code, body = name_source.import_json(_h(), c, {'data': payload, 'filename': 'dummy.json', 'confirm': True})
        self.assertEqual(code, 200)
        self.assertEqual(body['done'], {'added': 4, 'changed': 0, 'deleted': 1, 'same': 0})
        stored = list(c.execute('SELECT * FROM name_source_rows ORDER BY position, id'))
        self.assertEqual(len(stored), 4)
        self.assertEqual([r['kind'] for r in stored], ['row', 'note', 'note', 'row'])
        # 削除された既存行の紐づけは残らない。新規行の name_id は空。
        self.assertIsNone(stored[0]['format_id'])
        spec0 = json.loads(stored[0]['spec'])
        self.assertTrue(spec0['app']['hiddenCustomer'])
        self.assertEqual(spec0['app']['pending'], '印刷保留の例')
        self.assertEqual(spec0['specVersion'], 1)
        # キー順を並べ替えていない（specVersion が app より前）
        self.assertLess(stored[0]['spec'].find('specVersion'), stored[0]['spec'].find('"app"'))
        self.assertEqual(c.execute("SELECT COUNT(*) FROM name_source_history WHERE action='JSON取り込み'").fetchone()[0], 1)
        hist = c.execute("SELECT actor FROM name_source_history WHERE action='JSON取り込み'").fetchone()
        self.assertEqual(hist['actor'], 'テスト')

        # 再取込はすべて変更なし。空の name_id / memo / assignee で上書きしない
        # 先にメモと紐づけを付ける
        c.execute('UPDATE name_source_rows SET format_id=?, memo=?, assignee=? WHERE id=?',
                  (big, '残すメモ', '担当A', stored[0]['id']))
        code, body = name_source.import_json(_h(), c, {'data': payload})
        self.assertEqual(code, 200)
        self.assertEqual(body['preview']['counts'], {'added': 0, 'changed': 0, 'deleted': 0, 'same': 4})
        code, body = name_source.import_json(_h(), c, {'data': payload, 'confirm': True})
        self.assertEqual(code, 200)
        again = c.execute('SELECT format_id, memo, assignee FROM name_source_rows WHERE id=?', (stored[0]['id'],)).fetchone()
        self.assertEqual(again['format_id'], big)
        self.assertEqual(again['memo'], '残すメモ')
        self.assertEqual(again['assignee'], '担当A')

        # 同じ app.kind のまま貼付け部位だけ変える → 変更（削除+追加ではない）
        rows[0]['placement'] = '白衣：左袖'
        code, body = name_source.import_json(_h(), c, {'data': _json_payload(rows)})
        self.assertEqual(code, 200)
        self.assertEqual(body['preview']['counts']['changed'], 1)
        self.assertEqual(body['preview']['counts']['added'], 0)
        self.assertEqual(body['preview']['counts']['deleted'], 0)
        self.assertEqual(body['preview']['items'][0]['diffs'][0]['field'], 'placement')

    def test_import_json_errors_and_spec_validation(self):
        c = _db()
        # schemaVersion
        code, body = name_source.import_json(_h(), c, {'data': _json_payload([], schema_version=2)})
        self.assertEqual(code, 400)
        self.assertEqual(body['errors'][0]['column'], 'schemaVersion')
        self.assertIsNone(body['errors'][0]['row'])

        # leading note
        code, body = name_source.import_json(_h(), c, {'data': _json_payload([
            _row(kind='note', note='部署: 総務部', spec={}),
            _row(spec=_spec(1)),
        ])})
        self.assertEqual(code, 400)
        self.assertEqual(body['errors'][0]['row'], 1)
        self.assertEqual(body['errors'][0]['column'], 'kind')

        # spec はオブジェクトのみ
        code, body = name_source.import_json(_h(), c, {'data': _json_payload([_row(spec=['not', 'object'])])})
        self.assertEqual(code, 400)
        self.assertEqual(body['errors'][0]['row'], 1)
        self.assertEqual(body['errors'][0]['column'], 'spec')

        code, body = name_source.save_cell(_h(), c, {'id': 1, 'field': 'spec', 'value': [1, 2]})
        # 行がない
        self.assertEqual(code, 404)
        name_source.import_json(_h(), c, {'data': _json_payload([_row(spec=_spec(3))]), 'confirm': True})
        rid = c.execute('SELECT id FROM name_source_rows').fetchone()[0]
        code, body = name_source.save_cell(_h(), c, {'id': rid, 'field': 'spec', 'value': [1, 2]})
        self.assertEqual(code, 400)
        code, body = name_source.save_cell(_h(), c, {'id': rid, 'field': 'spec', 'value': 'not-json'})
        self.assertEqual(code, 400)
        code, body = name_source.save_cell(_h(), c, {'id': rid, 'field': 'spec', 'value': {'specVersion': 1, 'app': {'kind': 3}}})
        self.assertEqual(code, 200)
        self.assertEqual(body['spec']['app']['kind'], 3)

        # 主管理者以外
        code, body = name_source.import_json(_h('sales'), c, {'data': _json_payload([_row(spec=_spec(4))])})
        self.assertEqual(code, 403)

        # 重複する app.kind
        code, body = name_source.import_json(_h(), c, {'data': _json_payload([
            _row(spec=_spec(8)),
            _row(customer='見本商店', placement='帽子：後頭部', form_name='小ネーム', spec=_spec(8, customer='見本商店')),
        ])})
        self.assertEqual(code, 400)
        self.assertEqual({e['row'] for e in body['errors']}, {1, 2})
        self.assertEqual(body['errors'][0]['column'], 'spec')

    def test_import_json_backup_and_settings_identity(self):
        import tempfile, shutil
        root = tempfile.mkdtemp(prefix='ns-json-')
        prev = name_source.DATA_DIR
        try:
            # ファイルDB（バックアップ先）と、同じファイルへの接続
            db_path = Path(root) / 'instructions.sqlite3'
            c = sqlite3.connect(str(db_path))
            c.row_factory = sqlite3.Row
            c.execute('CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)')
            c.execute('CREATE TABLE orders (id INTEGER PRIMARY KEY, payload TEXT NOT NULL DEFAULT "{}")')
            c.execute('CREATE TABLE users (id INTEGER PRIMARY KEY, login TEXT, name TEXT, role TEXT, active INTEGER DEFAULT 1, must_change INTEGER DEFAULT 0)')
            names.schema(c)
            name_source.schema(c)
            name_source.bind(root)
            # settingsIdentity だけで照合（app.kind なし）
            spec_a = _spec(kind=None)
            spec_a['app'].pop('kind')
            spec_a['app']['settingsIdentity'] = 'サンプル商事｜大ネーム｜0｜白衣：左胸'
            payload = _json_payload([_row(spec=spec_a)])
            code, body = name_source.import_json(_h(), c, {'data': payload, 'filename': 'dummy.json', 'confirm': True})
            self.assertEqual(code, 200)
            self.assertTrue(body['backup'])
            backup_dir = Path(root) / body['backup']
            self.assertTrue((backup_dir / 'instructions.sqlite3').is_file())
            # 再取込は変更なし
            code, body = name_source.import_json(_h(), c, {'data': payload})
            self.assertEqual(code, 200)
            self.assertEqual(body['preview']['counts']['same'], 1)
            c.close()
        finally:
            name_source.DATA_DIR = prev
            shutil.rmtree(root, ignore_errors=True)
