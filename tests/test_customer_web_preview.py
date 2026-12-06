"""会社単位のお客さんの画面確認（閲覧のみ）。"""
from __future__ import annotations

import unittest
from pathlib import Path

import test_web_request_settings as fixtures
import web_request_entries as entries
import web_requests as w

ROOT = Path(__file__).resolve().parents[1]


class CustomerWebPreviewWiringTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = (ROOT / 'request-web.js').read_text(encoding='utf-8')
        cls.html = (ROOT / 'request-web.html').read_text(encoding='utf-8')
        cls.server = (ROOT / 'server.py').read_text(encoding='utf-8')
        cls.entries = (ROOT / 'web_request_entries.py').read_text(encoding='utf-8')

    def test_request_web_html_unchanged_in_diff_scope(self):
        # この変更で request-web.html を編集しないこと（?v= 含む）
        self.assertNotIn('preview_customer', self.html)
        self.assertIn('inject_request_web_asset_versions', self.server)
        self.assertIn('REQUEST_WEB_ASSET_VERSION', self.server)
        self.assertRegex(self.server, r"REQUEST_WEB_ASSET_VERSION = '[^']+'")

    def test_button_and_open_behavior(self):
        self.assertIn('お客さんの画面を見る', self.js)
        self.assertIn('web-preview', self.js)
        self.assertIn('preview_customer', self.js)
        self.assertIn("'_blank','noopener'", self.js)
        start = self.js.index("if(destination==='web-preview')")
        end = self.js.index('return}', start) + len('return}')
        block = self.js[start:end]
        self.assertNotIn('leave()', block)
        self.assertNotIn('canLeave()', block)
        self.assertIn('window.open', block)

    def test_create_rejects_preview_customer(self):
        self.assertIn("d.get('previewCustomerId') is not None", self.entries)
        self.assertIn('この画面は確認専用です。依頼は送信できません。', self.entries)


class CustomerWebPreviewStateTest(fixtures.SettingsTest):
    def setUp(self):
        super().setUp()
        self.organization = dict(
            nodes=[
                dict(id='company', parent_id=None, kind='company', name='顧客A', customer_id=1),
                dict(id='site1', parent_id='company', kind='site', name='本店', customer_id=1),
            ],
            customer_scopes=[],
            staff_scopes=[],
            accounts=[],
            request_pages=[],
        )
        w.save(
            self.c,
            self.path,
            dict(action='organization', organization=self.organization, version=0),
            self.owner,
        )

    def test_preview_customer_is_read_only(self):
        data = w.state(self.c, self.path, self.owner, preview_customer_id=1)
        self.assertEqual(data['previewCustomerId'], 1)
        self.assertFalse(data['previewCanRequest'])
        self.assertEqual([x['id'] for x in data['customers']], [1])
        self.assertIn('site1', data['allowedNodeIds'])
        self.assertIn('company', {n['id'] for n in data['organizations']['nodes']})

        with self.assertRaises(PermissionError):
            w.state(self.c, self.path, self.sales, preview_customer_id=1)

        with self.assertRaises(ValueError):
            w.state(self.c, self.path, self.owner, preview_customer_id=999)

        with self.assertRaises(ValueError) as ctx:
            entries.create(
                self.c,
                self.path,
                self.owner,
                {'previewCustomerId': 1, 'customerId': 1, 'items': [{'name': 'x', 'qty': 1}]},
            )
        self.assertIn('確認専用', str(ctx.exception))

    def test_preview_customer_cannot_combine_with_account(self):
        with self.assertRaises(ValueError):
            w.state(self.c, self.path, self.owner, preview_account_id=10, preview_customer_id=1)


if __name__ == '__main__':
    unittest.main()
