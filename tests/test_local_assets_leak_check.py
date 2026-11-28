"""Real files outside git (local_assets) and the leak check. Dummy data only."""
from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import ishikari_shelves
import kintai_label_billing
import leak_check
import local_assets


def git(cwd, *args):
    subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', *args], cwd=cwd, check=True, capture_output=True)


class LocalAssetsTest(unittest.TestCase):
    def test_migrate_from_tree_then_history(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            git(root, 'init', '-q')
            (root / 'fixed-label').mkdir()
            (root / 'fixed-label' / 'dummy.pdf').write_bytes(b'dummy-a')
            (root / 'ishikari_2f_seed.json').write_text('{}', encoding='utf-8')
            git(root, 'add', '.'); git(root, 'commit', '-qm', 'add')
            git(root, 'rm', '-q', '-r', 'fixed-label'); git(root, 'commit', '-qm', 'move')
            with mock.patch.object(local_assets, 'ROOT', root), mock.patch.object(local_assets, 'LOCAL', root / 'data' / 'local-assets'):
                result = local_assets.migrate()
                again = local_assets.migrate()
            self.assertEqual(result['copied'], 2)
            self.assertEqual((root / 'data/local-assets/fixed-label/dummy.pdf').read_bytes(), b'dummy-a')
            self.assertEqual(again['copied'], 0)
            self.assertEqual(again['present'], 2)

    def test_missing_files_degrade(self):
        missing = Path(tempfile.gettempdir()) / 'no-such-local-asset.xlsx'
        with mock.patch.object(kintai_label_billing, 'TEMPLATE', missing):
            self.assertEqual(kintai_label_billing.export(2026, 11)[0], 404)
        with mock.patch.object(ishikari_shelves, 'SEED_PATH', missing.with_suffix('.json')):
            grid = ishikari_shelves.seed()
        self.assertEqual((len(grid['columns']), len(grid['rows']), grid['blocks'], grid['items']), (56, 50, [], []))


class LeakCheckTest(unittest.TestCase):
    def test_file_types(self):
        bad = leak_check.file_problems(['a.py', 'x/list.csv', 'favicon.png', 'uniform-samples/a.jpg', 'shot.png'])
        self.assertEqual([f for f, _ in bad], ['x/list.csv', 'shot.png'])

    def test_denylist_terms_reported_by_number(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / 'a.py').write_text("NAME = 'テスト顧客Ａ'\n", encoding='utf-8')
            (root / 'deny.txt').write_text('テスト顧客A\nほかの名前\nab\n', encoding='utf-8')
            with mock.patch.object(leak_check, 'ROOT', root):
                terms = leak_check.load_terms(root / 'deny.txt')
                hits = leak_check.term_hits(['a.py'], terms)
        self.assertEqual(len(terms), 2)
        self.assertEqual(hits, [('a.py', 1, 1)])


if __name__ == '__main__':
    unittest.main()
