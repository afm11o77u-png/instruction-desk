"""③ WEB依頼: 会社未選択時の表示と return_to の扱い。"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class WebSettingsEmptyCompanyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = (ROOT / 'request-web.js').read_text(encoding='utf-8')
        cls.org = (ROOT / 'request-organizations.js').read_text(encoding='utf-8')

    def test_empty_company_message_and_hides_body(self):
        self.assertIn('function syncWebSettingsBody()', self.js)
        self.assertIn("textContent='会社を選んでください'", self.js)
        self.assertIn("empty.id='web-settings-empty'", self.js)
        self.assertIn('syncWebSettingsBody()', self.js)
        # ツールバーで③でも org-root を同期
        self.assertIn("mode==='organization'||mode==='web-settings'", self.js)

    def test_return_to_dropped_on_web_settings_redirect(self):
        self.assertIn("if(id==='web-settings')u.searchParams.delete('return_to')", self.js)
        self.assertIn("q0.get('page')==='web-settings'", self.js)
        self.assertIn('ret.hidden=on||', self.js)
        # プレビュー終了の return_to は組織側に残す
        self.assertIn("u.searchParams.set('return_to',back.pathname+back.search)", self.org)


if __name__ == '__main__':
    unittest.main()
