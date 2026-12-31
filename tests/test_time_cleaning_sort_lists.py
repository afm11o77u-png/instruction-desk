"""クリーニング仕分け一覧の計測スクリプト（ダミーDBのみ。中身は出さない）。"""
import io
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import cleaning_sort
from rental_management import service as rental

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'tools' / 'time_cleaning_sort_lists.py'


class TimeCleaningSortListsTest(unittest.TestCase):
    def test_script_prints_seconds_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            sort = data / 'cleaning_sort.sqlite3'
            rental_path = data / 'rental.sqlite3'
            stock = data / 'stock.sqlite3'
            cleaning_sort.initialize(sort)
            rental.initialize(rental_path)
            with sqlite3.connect(stock) as conn:
                conn.execute('CREATE TABLE customers(id INTEGER, name TEXT, active INTEGER, kana TEXT)')
                conn.execute("INSERT INTO customers VALUES(1, '秘密顧客', 1, '')")
                conn.commit()
            spec_name = 'time_cleaning_sort_lists'
            import importlib.util
            spec = importlib.util.spec_from_file_location(spec_name, SCRIPT)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(module.main(['--data-dir', str(data)]), 0)
            output = buf.getvalue()
            self.assertNotIn('秘密顧客', output)
            self.assertNotIn('UNIT', output)
            lines = [line for line in output.splitlines() if line.strip()]
            self.assertTrue(lines)
            for line in lines:
                name, seconds = line.split()
                self.assertTrue(name)
                float(seconds)
            self.assertIn('history', output)
            self.assertIn('returns', output)
            self.assertIn('match', output)


if __name__ == '__main__':
    unittest.main()
