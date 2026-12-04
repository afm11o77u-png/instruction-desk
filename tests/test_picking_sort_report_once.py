import tempfile
import unittest
from pathlib import Path
from unittest import mock

import openpyxl

import picking_sorter as ps

_ROW = {
    "requester": "r",
    "customer": "c1",
    "name": "item",
    "maker": "m",
    "sku": "s",
    "size": "L",
    "condition": "",
    "quantity": 1,
    "note": "",
    "note2": "",
    "stock": "b",
}


def _layout(tmp):
    base = Path(tmp)
    processing = base / "processing"
    processed = base / "processed"
    processing.mkdir()
    (processing / "a.xlsx").write_bytes(b"dummy")
    return base, processing, processed


class ReportAppendOnceTest(unittest.TestCase):
    def test_one_execution_appends_once_and_moves(self):
        with tempfile.TemporaryDirectory() as tmp:
            base, processing, processed = _layout(tmp)
            saves = mock.Mock(return_value=(base / "out.xlsx", {"ishikari": 0, "factory": 0, "carry": 0}))
            report = mock.Mock(return_value=(base / "report.xlsx", {"carry": 0, "factory": 0}))
            with mock.patch.object(ps, "get_base_dir", return_value=base), \
                 mock.patch.object(ps, "get_processing_dir", return_value=processing), \
                 mock.patch.object(ps, "get_processed_base_dir", return_value=processed), \
                 mock.patch.object(ps, "get_pending_files", side_effect=lambda: sorted(processing.glob("*.xlsx"))), \
                 mock.patch.object(ps, "_extract_rows_from_workbook", return_value=[]), \
                 mock.patch.object(ps, "_extract_address_from_workbook", return_value=None), \
                 mock.patch.object(ps, "_save_ishikari_workbook", saves), \
                 mock.patch.object(ps, "_save_report_workbook", report):
                result = ps.execute_sort(processed_date="2026-12-04")
            self.assertTrue(result["success"])
            self.assertFalse(result["resumed_move"])
            self.assertEqual(saves.call_count, 1)
            self.assertEqual(report.call_count, 1)
            self.assertEqual(result["moved_count"], 1)
            self.assertFalse((base / ".instruction-desk-pending-sort.json").exists())
            self.assertEqual([p.name for p in (processed / "2026.12月" / "20261204").iterdir()], ["a.xlsx"])

    def test_retry_after_append_before_journal_appends_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            base, processing, processed = _layout(tmp)
            saves = mock.Mock(return_value=(base / "out.xlsx", {"ishikari": 0, "factory": 0, "carry": 1}))
            calls = {"append": 0, "done_failed": False}
            real_append = ps._save_report_workbook
            real_journal = ps._save_move_journal

            def append(*args, **kwargs):
                calls["append"] += 1
                return real_append(*args, **kwargs)

            def journal(path, body):
                if body.get("report_append") == "done" and not calls["done_failed"]:
                    calls["done_failed"] = True
                    raise OSError("journal")
                return real_journal(path, body)

            with mock.patch.object(ps, "get_base_dir", return_value=base), \
                 mock.patch.object(ps, "get_processing_dir", return_value=processing), \
                 mock.patch.object(ps, "get_processed_base_dir", return_value=processed), \
                 mock.patch.object(ps, "get_pending_files", side_effect=lambda: sorted(processing.glob("*.xlsx"))), \
                 mock.patch.object(ps, "_extract_rows_from_workbook", return_value=[dict(_ROW)]), \
                 mock.patch.object(ps, "_extract_address_from_workbook", return_value=None), \
                 mock.patch.object(ps, "_save_ishikari_workbook", saves), \
                 mock.patch.object(ps, "_save_report_workbook", append), \
                 mock.patch.object(ps, "_save_move_journal", journal):
                with self.assertRaises(OSError):
                    ps.execute_sort(processed_date="2026-12-04")
                result = ps.execute_sort(processed_date="2026-12-04")
            self.assertEqual(calls["append"], 1)
            self.assertEqual(saves.call_count, 1)
            self.assertTrue(result["success"])
            self.assertEqual(result["moved_count"], 1)
            report = next((base / "報告用リスト").glob("*.xlsx"))
            wb = openpyxl.load_workbook(report, read_only=True, data_only=False)
            try:
                values = [row[0] for row in wb["持ち込み"].iter_rows(min_col=2, max_col=2, values_only=True)]
            finally:
                wb.close()
            self.assertEqual(values.count("c1"), 1)


if __name__ == "__main__":
    unittest.main()
