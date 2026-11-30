"""A database without local_terms must not raise or invent customers."""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import local_terms
import local_terms_extract
import names


class MissingLocalTermsTest(unittest.TestCase):
    def setUp(self):
        self.previous = local_terms._override
        local_terms.use({})
        self.data_dir = names.DATA_DIR

    def tearDown(self):
        local_terms.use(self.previous)
        names.DATA_DIR = self.data_dir

    def test_schema_inserts_no_customers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            c = sqlite3.connect(root / 'desk.sqlite3')
            c.row_factory = sqlite3.Row
            c.execute('CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)')
            names.bind(root)
            names.schema(c)
            count = c.execute('SELECT COUNT(*) n FROM name_customers').fetchone()['n']
            self.assertEqual(count, 0)
            self.assertFalse(names.customer_terms_ready())

    def test_extract_reads_every_manifest_key(self):
        values, failed = local_terms_extract.read_values()
        self.assertEqual(failed, 0)
        self.assertEqual(set(values), {row[0] for row in local_terms_extract.MANIFEST})


if __name__ == '__main__':
    unittest.main()
