"""登録した定型書式の保存・権限・既存データの保持。実DBは使わない。"""
from __future__ import annotations

import dummy_local_terms  # noqa: F401  (dummy customer words)
import json
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
import sys

sys.path.insert(0, str(ROOT))

import fixed_label_formats as forms
import split_backup


def _connect(path):
    c = sqlite3.connect(str(path))
    c.row_factory = sqlite3.Row
    return c


def _user(role='floor', uid=1, must_change=0):
    return {
        'id': uid,
        'name': f'{role}太郎',
        'login': f'{role}@example.co.jp',
        'role': role,
        'must_change': must_change,
    }


def _handler(user):
    return SimpleNamespace(session_user=lambda c: user)


def _tiers(name='長尾様行'):
    return {
        'name': name,
        'kind': 'tiers',
        'payload': {'lines': ['ダミー顧客SG', '長尾様行', '納品日　月　日']},
    }


def _depts(name='銭函チェック', departments=None):
    return {
        'name': name,
        'kind': 'departments',
        'payload': {
            'customer': 'ダミー顧客BM銭函工場',
            'departments': departments or ['製造１課', '衛生'],
        },
    }


class FixedLabelFormatStoreTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix='fixed-label-formats-')
        self.db = Path(self._tmp.name) / 'instructions.sqlite3'
        self.c = _connect(self.db)
        self.c.execute(
            'CREATE TABLE audit (id INTEGER PRIMARY KEY, at TEXT NOT NULL, actor_id INTEGER, actor TEXT NOT NULL, action TEXT NOT NULL, target TEXT NOT NULL)'
        )
        self.c.execute('CREATE TABLE orders (id INTEGER PRIMARY KEY, version INTEGER NOT NULL, payload TEXT NOT NULL)')
        self.c.execute(
            'CREATE TABLE label_sets (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, name TEXT NOT NULL, version INTEGER NOT NULL, payload TEXT NOT NULL)'
        )
        self.c.execute("INSERT INTO orders(version,payload) VALUES(1,?)", ('{"customer":"残す顧客"}',))
        self.c.execute(
            "INSERT INTO label_sets(user_id,name,version,payload) VALUES(1,'既存宛名',1,?)",
            ('[{"customer":"既存"}]',),
        )
        forms.initialize(self.c)
        self.c.commit()

    def tearDown(self):
        self.c.close()
        self._tmp.cleanup()

    def _reopen(self):
        self.c.commit()
        self.c.close()
        self.c = _connect(self.db)

    def _save(self, data, role='floor', uid=1):
        return forms.handle(_handler(_user(role, uid)), self.c, '/api/fixed-label-formats/save', data)

    def test_initialize_keeps_existing_rows_and_is_idempotent(self):
        status, saved = self._save(_tiers())
        self.assertEqual(status, 200)
        forms.initialize(self.c)
        self.c.commit()
        self._reopen()
        forms.initialize(self.c)
        orders = self.c.execute('SELECT payload FROM orders').fetchone()['payload']
        labels = self.c.execute('SELECT name,payload FROM label_sets').fetchone()
        formats = self.c.execute('SELECT name,payload FROM fixed_label_formats').fetchall()
        self.assertEqual(orders, '{"customer":"残す顧客"}')
        self.assertEqual(labels['name'], '既存宛名')
        self.assertEqual(labels['payload'], '[{"customer":"既存"}]')
        self.assertEqual(len(formats), 1)
        self.assertEqual(formats[0]['name'], '長尾様行')
        self.assertIn('納品日　月　日', formats[0]['payload'])

    def test_save_list_reopen_and_update(self):
        status, saved = self._save(_depts())
        self.assertEqual(status, 200)
        self.assertEqual(saved['kind'], 'departments')
        self.assertEqual(saved['version'], 1)
        self.assertEqual(saved['payload']['customer'], 'ダミー顧客BM銭函工場')
        self.assertEqual(saved['updatedBy'], 'floor太郎')
        self._reopen()
        status, rows = forms.handle(_handler(_user('warehouse', 9)), self.c, '/api/fixed-label-formats', None)
        self.assertEqual(status, 200)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['id'], saved['id'])
        self.assertEqual(rows[0]['payload']['departments'], ['製造１課', '衛生'])

        status, updated = self._save({
            'id': saved['id'],
            'version': saved['version'],
            'name': '銭函チェック改',
            'kind': 'departments',
            'payload': {'customer': 'ダミー顧客BM銭函工場', 'departments': ['製造１課', '営業部', '工場']},
        }, role='floor2', uid=2)
        self.assertEqual(status, 200)
        self.assertEqual(updated['version'], 2)
        self.assertEqual(updated['name'], '銭函チェック改')
        self.assertEqual(updated['updatedBy'], 'floor2太郎')
        self.assertEqual(updated['payload']['departments'], ['製造１課', '営業部', '工場'])
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM fixed_label_formats').fetchone()[0], 1)
        actions = [r['action'] for r in self.c.execute('SELECT action FROM audit ORDER BY id')]
        self.assertEqual(actions, ['定型書式を登録', '定型書式を修正'])

    def test_version_conflict_does_not_change_the_row(self):
        _, saved = self._save(_tiers())
        before = self.c.execute('SELECT name,version,payload FROM fixed_label_formats WHERE id=?', (saved['id'],)).fetchone()
        status, body = self._save({
            'id': saved['id'],
            'version': 99,
            'name': '壊す',
            'kind': 'tiers',
            'payload': {'lines': ['あ', 'い', 'う']},
        })
        self.assertEqual(status, 409)
        self.assertIn('読み込み直してください', body['error'])
        after = self.c.execute('SELECT name,version,payload FROM fixed_label_formats WHERE id=?', (saved['id'],)).fetchone()
        self.assertEqual(after['name'], before['name'])
        self.assertEqual(after['version'], before['version'])
        self.assertEqual(after['payload'], before['payload'])

    def test_duplicate_and_builtin_names_do_not_insert(self):
        self._save(_tiers('長尾様行'))
        status, body = self._save(_tiers('長尾様行'), role='owner', uid=3)
        self.assertEqual(status, 409)
        self.assertIn('同じ名前', body['error'])
        with self.assertRaises(ValueError):
            self._save(_tiers('ダミー顧客SG'))
        with self.assertRaises(ValueError):
            self._save(_tiers('  ダミー顧客BU1  '))
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM fixed_label_formats').fetchone()[0], 1)

    def test_safe_text_and_department_limits(self):
        nasty = "石屋'); DROP TABLE orders;--"
        status, saved = self._save({
            'name': nasty,
            'kind': 'tiers',
            'payload': {'lines': [' <script>alert(1)</script> ', 'A&B', '上\n段\u0001']},
        })
        self.assertEqual(status, 200)
        self.assertEqual(saved['name'], nasty)
        self.assertEqual(saved['payload']['lines'][0], '<script>alert(1)</script>')
        self.assertEqual(saved['payload']['lines'][1], 'A&B')
        self.assertEqual(saved['payload']['lines'][2], '上段')
        self.assertEqual(self.c.execute('SELECT payload FROM orders').fetchone()['payload'], '{"customer":"残す顧客"}')
        with self.assertRaises(ValueError):
            self._save(_depts('空', ['製造', '  ']))
        with self.assertRaises(ValueError):
            self._save(_depts('多すぎ', [f'課{i}' for i in range(25)]))
        status, full = self._save(_depts('ちょうど', [f'課{i}' for i in range(24)]))
        self.assertEqual(status, 200)
        self.assertEqual(len(full['payload']['departments']), 24)
        with self.assertRaises(ValueError):
            self._save({'name': '欠け', 'kind': 'tiers', 'payload': {'lines': ['あ', 'い', '']}})

    def test_delete_saved_format_only(self):
        _, keep = self._save(_tiers('残す書式'))
        _, saved = self._save(_depts('消す書式'))
        orders_before = self.c.execute('SELECT payload FROM orders').fetchone()['payload']
        labels_before = self.c.execute('SELECT name,payload FROM label_sets').fetchone()
        status, body = forms.handle(
            _handler(_user('warehouse', 9)), self.c, '/api/fixed-label-formats/delete',
            {'id': saved['id'], 'version': saved['version']},
        )
        self.assertEqual(status, 403)
        self.assertIn('現場・現場２・現場３と主管理者', body['error'])
        status, body = forms.handle(
            _handler(_user('sales', 9)), self.c, '/api/fixed-label-formats/delete',
            {'id': saved['id'], 'version': saved['version']},
        )
        self.assertEqual(status, 403)
        status, body = forms.handle(
            _handler(_user()), self.c, '/api/fixed-label-formats/delete',
            {'id': saved['id'], 'version': saved['version'] + 1},
        )
        self.assertEqual(status, 409)
        self.assertEqual(self.c.execute('SELECT name FROM fixed_label_formats WHERE id=?', (saved['id'],)).fetchone()['name'], '消す書式')
        status, body = forms.handle(
            _handler(_user()), self.c, '/api/fixed-label-formats/delete',
            {'id': 999, 'version': 1},
        )
        self.assertEqual(status, 404)
        status, body = forms.handle(
            _handler(_user()), self.c, '/api/fixed-label-formats/delete',
            {'version': 1},
        )
        self.assertEqual(status, 404)
        status, body = forms.handle(
            _handler(_user('floor2', 3)), self.c, '/api/fixed-label-formats/delete',
            {'id': saved['id'], 'version': saved['version']},
        )
        self.assertEqual(status, 200)
        self.assertEqual(body['name'], '消す書式')
        self.assertIsNone(self.c.execute('SELECT id FROM fixed_label_formats WHERE id=?', (saved['id'],)).fetchone())
        self.assertEqual(self.c.execute('SELECT name FROM fixed_label_formats').fetchone()['name'], '残す書式')
        self.assertEqual(self.c.execute('SELECT payload FROM orders').fetchone()['payload'], orders_before)
        self.assertEqual(self.c.execute('SELECT name,payload FROM label_sets').fetchone()['name'], labels_before['name'])
        self.assertEqual(self.c.execute('SELECT name,payload FROM label_sets').fetchone()['payload'], labels_before['payload'])
        action = self.c.execute("SELECT action,target FROM audit ORDER BY id DESC LIMIT 1").fetchone()
        self.assertEqual(action['action'], '定型書式を削除')
        self.assertEqual(action['target'], '消す書式')
        status, body = self._save({
            'id': 999,
            'version': 1,
            'name': '無い',
            'kind': 'tiers',
            'payload': {'lines': ['あ', 'い', 'う']},
        })
        self.assertEqual(status, 404)
        status, body = forms.handle(
            _handler(_user()), self.c, '/api/fixed-label-formats/nope',
            {'id': keep['id'], 'version': keep['version']},
        )
        self.assertEqual(status, 404)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM fixed_label_formats').fetchone()[0], 1)

    def test_permissions(self):
        for role in ('owner', 'floor', 'floor2', 'floor3'):
            status, saved = self._save(_tiers(f'{role}の3段'), role=role, uid={'owner': 1, 'floor': 2, 'floor2': 3, 'floor3': 4}[role])
            self.assertEqual(status, 200, role)
            self.assertEqual(saved['name'], f'{role}の3段')
        _, saved = self._save(_depts())
        for role in ('owner', 'floor', 'floor2', 'floor3', 'warehouse'):
            status, rows = forms.handle(_handler(_user(role, 8)), self.c, '/api/fixed-label-formats', None)
            self.assertEqual(status, 200, role)
            self.assertTrue(any(r['id'] == saved['id'] for r in rows))
        for role in ('sales', 'warehouse'):
            status, body = self._save(_tiers(f'{role}は登録できない'), role=role, uid=9)
            self.assertEqual(status, 403, role)
            self.assertIn('現場・現場２・現場３と主管理者', body['error'])
        status, body = forms.handle(_handler(_user('sales')), self.c, '/api/fixed-label-formats', None)
        self.assertEqual(status, 403)
        self.assertIn('倉庫担当', body['error'])
        status, body = forms.handle(_handler(None), self.c, '/api/fixed-label-formats', None)
        self.assertEqual(status, 401)
        status, body = forms.handle(_handler(_user('owner', must_change=1)), self.c, '/api/fixed-label-formats', None)
        self.assertEqual(status, 401)
        status, body = self._save(_tiers('停止前'), role='owner', uid=1)
        # 営業の登録失敗のあと、既存行は残る
        self.assertGreaterEqual(self.c.execute('SELECT COUNT(*) FROM fixed_label_formats').fetchone()[0], 1)
        self.assertEqual(self.c.execute('SELECT payload FROM orders').fetchone()['payload'], '{"customer":"残す顧客"}')
        self.assertEqual(self.c.execute('SELECT name FROM label_sets').fetchone()['name'], '既存宛名')

    def test_store_name_is_not_saved_on_the_format(self):
        status, saved = self._save({
            'name': '店舗ひな形',
            'kind': 'departments',
            'payload': {
                'customer': 'ダミー顧客EX',
                'departments': ['事務所', '工場'],
                'storeSlot': True,
                'storeName': '宮の沢店',
            },
        })
        self.assertEqual(status, 200)
        self.assertEqual(saved['payload']['customer'], 'ダミー顧客EX')
        self.assertEqual(saved['payload']['departments'], ['事務所', '工場'])
        self.assertIs(saved['payload']['storeSlot'], True)
        self.assertNotIn('storeName', saved['payload'])
        self.assertNotIn('宮の沢店', json.dumps(saved['payload'], ensure_ascii=False))
        raw = self.c.execute('SELECT payload,version FROM fixed_label_formats WHERE id=?', (saved['id'],)).fetchone()
        self.assertEqual(raw['version'], 1)
        self.assertNotIn('宮の沢店', raw['payload'])
        status, rows = forms.handle(_handler(_user()), self.c, '/api/fixed-label-formats', None)
        self.assertEqual(status, 200)
        again = next(r for r in rows if r['id'] == saved['id'])
        self.assertEqual(again['payload'], saved['payload'])
        self.assertEqual(again['version'], 1)
        self.assertEqual(self.c.execute('SELECT payload FROM orders').fetchone()['payload'], '{"customer":"残す顧客"}')

        self.c.execute(
            "INSERT INTO fixed_label_formats(name,kind,version,payload,updated_at,updated_by) VALUES(?,?,1,?,datetime('now','localtime'),'')",
            ('旧書式', 'departments', json.dumps({'customer': '旧顧客', 'departments': ['課']}, ensure_ascii=False)),
        )
        self.c.commit()
        _, rows = forms.handle(_handler(_user('warehouse', 4)), self.c, '/api/fixed-label-formats', None)
        legacy = next(r for r in rows if r['name'] == '旧書式')
        self.assertNotIn('storeSlot', legacy['payload'])
        self.assertEqual(legacy['payload']['customer'], '旧顧客')

        with self.assertRaises(ValueError):
            self._save({
                'name': '壊れた印',
                'kind': 'departments',
                'payload': {'customer': '顧客', 'departments': ['課'], 'storeSlot': 'yes'},
            })

    def test_print_no_flag_is_optional_and_editable(self):
        status, saved = self._save(_depts('既定はNoあり'))
        self.assertEqual(status, 200)
        self.assertNotIn('printNo', saved['payload'])
        status, off = self._save({
            'name': 'Noなし',
            'kind': 'departments',
            'payload': {'customer': 'ダミー顧客EX', 'departments': ['事務所'], 'printNo': False, 'storeSlot': True},
        })
        self.assertEqual(status, 200)
        self.assertIs(off['payload']['printNo'], False)
        self.assertIs(off['payload']['storeSlot'], True)
        self._reopen()
        _, rows = forms.handle(_handler(_user()), self.c, '/api/fixed-label-formats', None)
        again = next(r for r in rows if r['id'] == off['id'])
        self.assertIs(again['payload']['printNo'], False)
        status, edited = self._save({
            'id': off['id'],
            'version': again['version'],
            'name': 'Noなし',
            'kind': 'departments',
            'payload': {'customer': 'ダミー顧客EX', 'departments': ['事務所'], 'printNo': True, 'storeSlot': True},
        })
        self.assertEqual(status, 200)
        self.assertNotIn('printNo', edited['payload'])
        self.assertIs(edited['payload']['storeSlot'], True)
        self.assertEqual(edited['version'], again['version'] + 1)
        status, tiers = self._save({
            'name': '三段にNoは付けない',
            'kind': 'tiers',
            'payload': {'lines': ['上', '中', '下'], 'printNo': False},
        })
        self.assertEqual(status, 200)
        self.assertEqual(tiers['payload'], {'lines': ['上', '中', '下']})
        self.c.execute(
            "INSERT INTO fixed_label_formats(name,kind,version,payload,updated_at,updated_by) VALUES(?,?,1,?,datetime('now','localtime'),'')",
            ('キーなし', 'departments', json.dumps({'customer': '旧顧客', 'departments': ['課']}, ensure_ascii=False)),
        )
        _, rows = forms.handle(_handler(_user()), self.c, '/api/fixed-label-formats', None)
        legacy = next(r for r in rows if r['name'] == 'キーなし')
        self.assertNotIn('printNo', legacy['payload'])
        with self.assertRaises(ValueError):
            self._save({
                'name': 'No設定が文字',
                'kind': 'departments',
                'payload': {'customer': '顧客', 'departments': ['課'], 'printNo': 'off'},
            })

    def test_source_has_no_destructive_sql(self):
        src = (ROOT / 'fixed_label_formats.py').read_text(encoding='utf-8')
        self.assertIn('CREATE TABLE IF NOT EXISTS fixed_label_formats', src)
        self.assertNotIn('DROP TABLE', src)
        self.assertIn('DELETE FROM fixed_label_formats WHERE id=? AND version=?', src)
        self.assertNotIn('DELETE FROM orders', src)
        self.assertNotIn('DELETE FROM label_sets', src)


class FixedLabelFormatWiringTest(unittest.TestCase):
    def test_builtin_names_match_renderer(self):
        completed = subprocess.run(
            ['node', '-e', "globalThis.LOCAL_TERMS=require('./tests/dummy_local_terms.json');process.stdout.write(JSON.stringify(require('./fixed_label.js').fixedLabelBuiltinNames()))"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual(json.loads(completed.stdout), list(forms.builtin_names()))

    def test_node_preview_unit(self):
        completed = subprocess.run(
            ['node', str(ROOT / 'tests' / 'test_fixed_label_formats.js')],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertIn('ok', completed.stdout)

    def test_screen_and_routes(self):
        index = (ROOT / 'index.html').read_text(encoding='utf-8')
        sheet = (ROOT / 'sheet.js').read_text(encoding='utf-8')
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        style = (ROOT / 'style.css').read_text(encoding='utf-8')
        for token in (
            'id="fixedlabelregister"',
            'id="fixedregname"',
            'id="fixedregline1"',
            'id="fixedregline2"',
            'id="fixedregline3"',
            'id="fixedregcustomer"',
            'id="fixedregdeptadd"',
            'id="fixedregsave"',
            'id="fixedregupdate"',
            'id="fixedregload"',
        ):
            self.assertIn(token, index)
        self.assertNotIn('登録した書式も、この書式一覧から選べます。', index)
        self.assertNotIn('定型の書式をA4横・2列×2段（4枠）で印刷します。', index)
        self.assertIn('この行を外す', sheet)
        self.assertNotIn('id="fixedregdelete"', index)
        self.assertIn('id="fixeddelete" hidden>この書式を削除</button>', index)
        save_at = index.index('id="fixedregname"')
        save_name = index[index.rindex('<label>', 0, save_at):index.index('</label>', save_at)]
        self.assertIn('id="fixedregname"', save_name)
        self.assertNotIn('placeholder', save_name)
        self.assertNotIn('例：', save_name)
        self.assertIn('placeholder="例：交換用・9月"', index)
        self.assertIn('id="fixedregcustomer"', index)
        self.assertIn('id="fixedregload"', index)
        self.assertIn('id="fixedregpreview">プレビュー</button>', index)
        self.assertNotIn('登録せずプレビュー', index)
        self.assertIn('id="fixedprint">プレビューして印刷</button>', index)
        self.assertIn('id="fixedstore"', index)
        self.assertIn('id="fixedregstoreslot"', index)
        dept_panel = index[index.index('id="fixedregdepts"'):index.index('id="fixedregdeptrows"')]
        self.assertIn('id="fixedregprintno" checked>No.欄を印刷する', dept_panel)
        tier_panel = index[index.index('id="fixedregtiers"'):index.index('id="fixedregdepts"')]
        self.assertNotIn('fixedregprintno', tier_panel)
        self.assertIn('id="fixedregcustomer"', index)
        preview_fn = sheet[sheet.index('function previewFixedLabelDraft'):sheet.index('function previewFixedLabelDraft') + 900]
        self.assertNotIn('api(', preview_fn)
        self.assertNotIn('/api/fixed-label-formats/save', preview_fn)
        dept_fn = sheet[sheet.index('function addFixedDeptRow'):sheet.index('function resetFixedDeptRows')]
        self.assertIn("createTextNode('部署名(店名)')", dept_fn)
        self.assertIn("setAttribute('aria-label','部署名(店名)')", dept_fn)
        self.assertNotIn("createTextNode('部署名')", dept_fn)
        delete_fn = sheet[sheet.index('function deleteFixedLabelFormat'):sheet.index('function openHandwriteLabelPreview')]
        self.assertIn('共有なので、他の利用者の一覧からも消えます', delete_fn)
        self.assertIn("api('/api/fixed-label-formats/delete'", delete_fn)
        self.assertLess(delete_fn.index('confirm('), delete_fn.index("api('/api/fixed-label-formats/delete'"))
        self.assertIn('fixedLabelEditing=null', delete_fn)
        self.assertIn("store.value=''", delete_fn)
        self.assertIn('dialog.close()', delete_fn)
        self.assertIn('組み込みの書式は削除できません', delete_fn)
        self.assertIn("['owner','floor','floor2','floor3']", sheet)
        self.assertIn("currentUser?.role==='warehouse'", sheet)
        self.assertIn('departmentRowChange', sheet)
        self.assertIn('/api/fixed-label-formats', sheet)
        self.assertIn("path=='/api/fixed-label-formats'", server)
        self.assertIn("route.startswith('/api/fixed-label-formats/')", server)
        self.assertIn('fixed_label_formats.initialize(c)', server)
        self.assertIn('#labeldesk .labelfixedregister', style)
        self.assertIn('fixed_label_formats', split_backup.CATEGORIES['desk']['tables'])
        self.assertEqual(split_backup.table_category('fixed_label_formats'), 'desk')
        start = sheet.index('function printFixedLabel')
        end = sheet.index('fillFixedLabelFormatSelect();', start)
        body = sheet[start:end]
        self.assertNotIn('/api/fixed-label-formats', body)
        self.assertNotIn('fetch(', body)


if __name__ == '__main__':
    unittest.main()
