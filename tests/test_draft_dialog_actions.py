"""下書き一本化と作成ダイアログ操作の配線。"""
from __future__ import annotations

import json
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
INDEX = (ROOT / 'index.html').read_text(encoding='utf-8')
APP = (ROOT / 'app.js').read_text(encoding='utf-8')
STYLE = (ROOT / 'style.css').read_text(encoding='utf-8')
SERVER = (ROOT / 'server.py').read_text(encoding='utf-8')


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


class DraftDialogWiringTest(unittest.TestCase):
    def test_dialog_actions_layout(self):
        editor = INDEX[INDEX.index('id="editor"') : INDEX.index('</dialog>', INDEX.index('id="editor"'))]
        actions = editor[editor.rindex('class="dialogactions"') :]
        self.assertIn('id="editorformats"', actions)
        self.assertIn('書式', actions)
        self.assertIn('id="draft"', actions)
        self.assertIn('下書きに保存', actions)
        self.assertIn('id="post"', actions)
        self.assertIn('投函する', actions)
        self.assertNotIn('id="postready"', actions)
        self.assertNotIn('編集中として保存', actions)
        self.assertNotIn('投函待ちに保存', actions)
        self.assertLess(actions.index('id="largepreview"'), actions.index('id="editorformatswrap"'))
        self.assertLess(actions.index('id="editorformatswrap"'), actions.index('class="spacer"'))
        self.assertLess(actions.index('class="spacer"'), actions.index('id="draft"'))
        self.assertLess(actions.index('id="draft"'), actions.index('id="post"'))
        self.assertIn('id="personalformatspick"', actions)
        self.assertIn('id="personalformatsave"', actions)

    def test_posting_desk_two_stages(self):
        desk = INDEX[INDEX.index('id="postingdesk"') : INDEX.index('</section>', INDEX.index('id="postingdesk"'))]
        self.assertIn('data-post-stage="draft"', desk)
        self.assertIn('data-post-stage="posted"', desk)
        self.assertNotIn('data-post-stage="editing"', desk)
        self.assertNotIn('data-post-stage="ready"', desk)
        self.assertIn('下書き', desk)
        self.assertIn('投函済み', desk)
        self.assertIn('grid-template-columns: repeat(2,', STYLE)

    def test_app_unifies_draft_without_stage(self):
        self.assertNotIn('draftStage', APP)
        self.assertNotIn('postready', APP)
        self.assertIn("if(view==='draft'&&o.status!=='下書き')return false;", APP)
        self.assertIn("const ready=view==='draft'&&canUseDrafts();", APP)
        self.assertIn("o.status==='下書き'?'<span class=\"badge s'+states.indexOf(o.status)+'\">下書き</span>'", APP)
        self.assertIn("o.status==='下書き'?'下書き':detailDash(o.status)", APP)
        self.assertIn('下書きの指示書', APP)
        self.assertIn('下書きに保存しました。', APP)
        self.assertIn("postingReady:false", APP)
        self.assertIn('syncEditorFormatsSaveLabel', APP)

    def test_largepreview_emphasis(self):
        self.assertIn('#editor .dialogactions #largepreview', STYLE)
        self.assertIn('border:2px solid #1e4a36', STYLE)
        self.assertNotIn('#d9480f', STYLE[STYLE.find('#editor .dialogactions #largepreview') : STYLE.find('#editor .dialogactions #largepreview') + 200])

    def test_asset_versions_bumped(self):
        self.assertIn('style.css?v=20270101_delay_shortage_rows', INDEX)
        self.assertIn('sheet.css?v=20261205_draftui', INDEX)
        self.assertIn('app.js?v=20270101_delay_shortage_rows', INDEX)
        self.assertIn('personal-formats.js?v=20270101_formats_dialog', INDEX)

    def test_server_preserves_ready_and_posts_any_draft(self):
        self.assertIn('elif previous.get(\'postingReady\') is True:', SERVER)
        self.assertIn("'下書き → 投函'", SERVER)
        # postingReady is True 条件は post_ready から外す
        self.assertNotIn("previous.get('postingReady') is not True", SERVER)

    def test_set_posting_fields_preserves_ready_without_check(self):
        import server

        user = {'id': 1, 'name': '営業', 'login': 'sales@example.com'}
        previous = {'status': '下書き', 'postingReady': True, 'customer': '既存'}
        payload = {'status': '下書き', 'customer': '既存', 'postingReady': False}
        with mock.patch.object(server, 'check_posting') as check:
            server.set_posting_fields(payload, previous, user, '2026-12-05T12:00:00')
            check.assert_not_called()
        self.assertIs(payload.get('postingReady'), True)

        fresh = {'status': '下書き', 'customer': '新規', 'postingReady': False}
        server.set_posting_fields(fresh, {}, user, '2026-12-05T12:00:00')
        self.assertNotIn('postingReady', fresh)

    def test_post_ready_accepts_draft_without_ready_flag(self):
        import server

        user = {
            'id': 1,
            'name': '営業',
            'login': 'sales@example.com',
            'role': 'sales',
            'manage': 0,
            'overview': 0,
        }
        complete = {
            'status': '下書き',
            'customer': 'テスト顧客',
            'owner': '営業',
            'assigneeId': 1,
            'assigneeName': '営業',
            'request': '新規',
            'contract': '個人レンタル',
            'employee': '山田',
            'barcodeColor': '白',
            'nameRequired': 'あり',
            'markShipDate': '2026-12-10',
            'method': '車両便',
            'items': [{'name': 'スクラブ', 'stock': '石狩倉庫', 'quantity': 1}],
        }
        incomplete = {
            'status': '下書き',
            'postingReady': True,
            'customer': '',
            'items': [],
        }
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 't.db'
            c = sqlite3.connect(db)
            c.execute('CREATE TABLE orders(id INTEGER PRIMARY KEY, version INTEGER, payload TEXT)')
            c.execute('CREATE TABLE history(id INTEGER PRIMARY KEY, order_id INTEGER, at TEXT, action TEXT, actor_id INTEGER, actor TEXT, changes TEXT)')
            c.execute(
                'INSERT INTO orders(version,payload) VALUES(1,?)',
                (json.dumps(complete, ensure_ascii=False),),
            )
            c.execute(
                'INSERT INTO orders(version,payload) VALUES(1,?)',
                (json.dumps(incomplete, ensure_ascii=False),),
            )
            c.commit()

            def can_access(_user, _order):
                return True

            with mock.patch.object(server, 'can_access', can_access), mock.patch.object(
                server, 'fix_received_and_number', lambda *_a, **_k: None
            ), mock.patch.object(server, 'record', lambda row: {'id': row['id'], **json.loads(row['payload'])}):
                c.row_factory = sqlite3.Row
                ok_code, ok_body = server.post_ready_orders(c, user, [{'id': 1, 'version': 1}], '2026-12-05T12:00:00')
                self.assertEqual(ok_code, 200)
                self.assertEqual(ok_body['orders'][0]['status'], '未着手')
                hist = c.execute('SELECT action FROM history WHERE order_id=1').fetchone()
                self.assertEqual(hist['action'], '下書き → 投函')

                with self.assertRaises(ValueError):
                    server.post_ready_orders(c, user, [{'id': 2, 'version': 1}], '2026-12-05T12:00:00')

    def test_dom_unit(self):
        _ensure_jsdom()
        script = ROOT / 'tests' / 'test_draft_dialog_actions_dom.js'
        completed = subprocess.run(
            ['node', str(script)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertIn('ok', completed.stdout)


if __name__ == '__main__':
    unittest.main()
