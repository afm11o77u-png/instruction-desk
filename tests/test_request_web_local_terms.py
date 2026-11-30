"""Request-page examples read local_terms. Dummy names only; real values are never printed."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import local_terms_extract

KEYS = ('wr.kind.example.store', 'wr.page.example.name', 'wr.page.example.store')
JS = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const block = src.slice(src.indexOf('function requestWebExamples'), src.indexOf('function applyRequestWebExamples'));
const api = new Function(block + '\nreturn {requestWebExamples, fillKindExample};')();
const dummy = {
  'wr.page.example.name': 'ダミーページ名',
  'wr.page.example.store': 'ダミー拠点頁',
  'wr.kind.example.store': 'ダミー拠点説明'
};
const full = api.requestWebExamples(dummy);
const empty = api.requestWebExamples({});
const nameOnly = api.requestWebExamples({'wr.page.example.name': 'ダミーページ名'});
const storeOnly = api.requestWebExamples({'wr.page.example.store': 'ダミー拠点頁'});
const kind = api.fillKindExample('前。例：、後。', dummy);
const kindEmpty = api.fillKindExample('前。例：、後。', {});
const checks = [
  full.pagePlaceholder === '例：ダミーページ名 全店舗用、ダミー拠点頁用',
  full.kindMark === '例：ダミー拠点説明、',
  empty.pagePlaceholder === '例：全店舗用',
  empty.kindMark === '例：',
  nameOnly.pagePlaceholder === '例：ダミーページ名 全店舗用',
  storeOnly.pagePlaceholder === '例：全店舗用、ダミー拠点頁用',
  kind === '前。例：ダミー拠点説明、後。',
  kindEmpty === '前。例：後。'
];
if (!checks.every(Boolean)) process.exit(2);
const real = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const got = api.requestWebExamples(real);
const expectPh = '例：' + real['wr.page.example.name'] + ' 全店舗用、' + real['wr.page.example.store'] + '用';
const filled = api.fillKindExample('例：、', real);
const expectKind = '例：' + real['wr.kind.example.store'] + '、';
if (got.pagePlaceholder !== expectPh || filled !== expectKind) process.exit(3);
process.stdout.write('ok');
"""


class RequestWebLocalTermsTest(unittest.TestCase):
    def test_manifest_reads_new_keys(self):
        rows = {row[0]: row for row in local_terms_extract.MANIFEST}
        for key in KEYS:
            self.assertEqual(rows[key][1], 'request-web.html')
            self.assertEqual(rows[key][6], 'raw')
        values, failed = local_terms_extract.read_values()
        self.assertEqual(failed, 0)
        for key in KEYS:
            self.assertGreater(len(values[key]), 0)

    def test_page_examples_and_empty(self):
        values, failed = local_terms_extract.read_values()
        self.assertEqual(failed, 0)
        html = (ROOT / 'request-web.html').read_text(encoding='utf-8')
        self.assertIn('id="org-page-name" maxlength="100" placeholder="例：全店舗用"', html)
        self.assertEqual(html.count('例：、'), 1)
        for key in KEYS + ('wr.default.name', 'wr.default.part', 'fl.hm1.s7'):
            count = html.count(values[key])
            if count:
                self.fail(f'{key} still in request-web.html x{count}')
        js = (ROOT / 'request-organizations.js').read_text(encoding='utf-8')
        for key in KEYS:
            self.assertIn(key, js)
        self.assertIn("lt.src='/local-terms.js'", js)
        with tempfile.TemporaryDirectory() as tmp:
            payload = Path(tmp) / 'terms.json'
            payload.write_text(json.dumps({k: values[k] for k in KEYS}, ensure_ascii=True), encoding='utf-8')
            run = subprocess.run(
                ['node', '-e', JS, str(ROOT / 'request-organizations.js'), str(payload)],
                cwd=ROOT, capture_output=True, text=True,
            )
        if run.returncode != 0 or run.stdout != 'ok':
            self.fail(f'example script failed code={run.returncode}')


if __name__ == '__main__':
    unittest.main()
