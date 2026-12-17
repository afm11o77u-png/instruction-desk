import tempfile
import unittest
from pathlib import Path
from unittest import mock

import picking_sorter as ps


class PickingSortResumeTest(unittest.TestCase):
    def test_failed_move_resumes_without_saving_excel_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            processing = base / "processing"
            processed = base / "processed"
            processing.mkdir()
            for name in ("a.xlsx", "b.xlsx"):
                (processing / name).write_bytes(name.encode())
            saves = mock.Mock(return_value=(base / "out.xlsx", {"ishikari": 1, "factory": 0, "carry": 0}))
            report = mock.Mock(return_value=(base / "report.xlsx", {"carry": 0, "factory": 0}))
            real_rename = Path.rename
            calls = {"n": 0}

            def flaky_rename(self, target):
                calls["n"] += 1
                if calls["n"] == 2:
                    raise OSError("locked")
                return real_rename(self, target)

            with mock.patch.object(ps, "get_base_dir", return_value=base), \
                 mock.patch.object(ps, "get_processing_dir", return_value=processing), \
                 mock.patch.object(ps, "get_processed_base_dir", return_value=processed), \
                 mock.patch.object(ps, "get_pending_files", side_effect=lambda: sorted(processing.glob("*.xlsx"))), \
                 mock.patch.object(ps, "_extract_rows_from_workbook", return_value=[]), \
                 mock.patch.object(ps, "_extract_address_from_workbook", return_value=None), \
                 mock.patch.object(ps, "_save_ishikari_workbook", saves), \
                 mock.patch.object(ps, "_save_report_workbook", report):
                with mock.patch.object(Path, "rename", flaky_rename):
                    with self.assertRaises(OSError):
                        ps.execute_sort(processed_date="2026-11-26")
                self.assertTrue((base / ".instruction-desk-pending-sort.json").exists())
                preview = ps.preview_sort()
                self.assertTrue(preview["resume_move"])
                result = ps.execute_sort()
            self.assertTrue(result["resumed_move"])
            self.assertEqual(result["moved_count"], 2)
            self.assertEqual(saves.call_count, 1)
            self.assertEqual(report.call_count, 1)
            self.assertFalse((base / ".instruction-desk-pending-sort.json").exists())
            self.assertEqual(sorted(p.name for p in (processed / "2026.11月" / "20261126").iterdir()), ["a.xlsx", "b.xlsx"])
            self.assertEqual(list(processing.iterdir()), [])


    def _patched(self, base, processing, processed, saves, report):
        return (
            mock.patch.object(ps, "get_base_dir", return_value=base),
            mock.patch.object(ps, "get_processing_dir", return_value=processing),
            mock.patch.object(ps, "get_processed_base_dir", return_value=processed),
            mock.patch.object(ps, "get_pending_files", side_effect=lambda: sorted(processing.glob("*.xlsx"))),
            mock.patch.object(ps, "_extract_rows_from_workbook", return_value=[]),
            mock.patch.object(ps, "_extract_address_from_workbook", return_value=None),
            mock.patch.object(ps, "_save_ishikari_workbook", saves),
            mock.patch.object(ps, "_save_report_workbook", report),
        )

    def test_source_updated_after_sort_is_left_and_resume_finishes(self):
        import json
        import os
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            processing = base / "processing"
            processed = base / "processed"
            processing.mkdir()
            for name in ("a.xlsx", "b.xlsx", "c.xlsx"):
                (processing / name).write_bytes(name.encode())
            saves = mock.Mock(return_value=(base / "out.xlsx", {"ishikari": 1, "factory": 0, "carry": 0}))
            report = mock.Mock(return_value=(base / "report.xlsx", {"carry": 0, "factory": 0}))
            real_rename = Path.rename
            calls = {"n": 0}

            def flaky_rename(self, target):
                calls["n"] += 1
                if calls["n"] == 2:
                    raise OSError("locked")
                return real_rename(self, target)

            patches = self._patched(base, processing, processed, saves, report)
            for patch in patches:
                patch.start()
            try:
                with mock.patch.object(Path, "rename", flaky_rename):
                    with self.assertRaises(OSError):
                        ps.execute_sort(processed_date="2026-11-26")
                journal_path = base / ".instruction-desk-pending-sort.json"
                journal = json.loads(journal_path.read_text(encoding="utf-8"))
                journal["report_append"] = "done"
                journal_path.write_text(json.dumps(journal, ensure_ascii=False), encoding="utf-8")
                # 仕分け後に b.xlsx が更新された状況を作る。
                (processing / "b.xlsx").write_bytes(b"b.xlsx-updated")
                os.utime(processing / "b.xlsx", ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
                result = ps.execute_sort()
            finally:
                for patch in patches:
                    patch.stop()
            self.assertTrue(result["success"])
            self.assertTrue(result["resumed_move"])
            self.assertEqual(result["moved_count"], 2)
            self.assertEqual(result["updated_left_count"], 1)
            self.assertEqual(result["remaining_count"], 1)
            self.assertEqual(saves.call_count, 1)
            self.assertEqual(report.call_count, 1)
            self.assertFalse(journal_path.exists())
            day = processed / "2026.11月" / "20261126"
            self.assertEqual(sorted(p.name for p in day.iterdir()), ["a.xlsx", "c.xlsx"])
            self.assertEqual([p.name for p in processing.iterdir()], ["b.xlsx"])

    def test_target_exists_still_stops_and_keeps_journal(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            processing = base / "processing"
            processed = base / "processed"
            processing.mkdir()
            (processing / "a.xlsx").write_bytes(b"a")
            saves = mock.Mock(return_value=(base / "out.xlsx", {"ishikari": 1, "factory": 0, "carry": 0}))
            report = mock.Mock(return_value=(base / "report.xlsx", {"carry": 0, "factory": 0}))
            patches = self._patched(base, processing, processed, saves, report)
            for patch in patches:
                patch.start()
            try:
                real_rename = Path.rename

                def fail_rename(self, target):
                    raise OSError("locked")

                with mock.patch.object(Path, "rename", fail_rename):
                    with self.assertRaises(OSError):
                        ps.execute_sort(processed_date="2026-11-26")
                day = processed / "2026.11月" / "20261126"
                day.mkdir(parents=True, exist_ok=True)
                (day / "a.xlsx").write_bytes(b"other")
                with self.assertRaises(OSError) as caught:
                    ps.execute_sort()
            finally:
                for patch in patches:
                    patch.stop()
            self.assertEqual(str(caught.exception), ps.ERR_MOVE_TARGET_EXISTS)
            self.assertTrue((base / ".instruction-desk-pending-sort.json").exists())
            self.assertTrue((processing / "a.xlsx").exists())

    def test_log_sort_failure_records_cause_type_without_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "startup.log"
            try:
                try:
                    raise PermissionError(13, "secret message C:\\x")
                except PermissionError as inner:
                    raise OSError(ps.ERR_MOVE_RESUME) from inner
            except OSError as exc:
                ps.log_sort_failure(exc, log)
            text = log.read_text(encoding="utf-8")
            self.assertIn("OSError", text)
            self.assertIn("cause=PermissionError", text)
            self.assertRegex(text, r"cause=PermissionError errno=13 \w+\.py:\d+")
            self.assertNotIn("secret", text)
            self.assertNotIn("Excel", text)


    def _journal_after_failed_move(self, base, processing, names):
        import json
        for name in names:
            (processing / name).write_bytes(name.encode())
        real_rename = Path.rename
        calls = {"n": 0}

        def fail_rename(self, target):
            calls["n"] += 1
            if calls["n"] == len(names):
                raise OSError("locked")
            return real_rename(self, target)

        with mock.patch.object(Path, "rename", fail_rename):
            with self.assertRaises(OSError):
                ps.execute_sort(processed_date="2026-11-26")
        journal_path = base / ".instruction-desk-pending-sort.json"
        journal = json.loads(journal_path.read_text(encoding="utf-8"))
        journal["report_append"] = "done"
        journal_path.write_text(json.dumps(journal, ensure_ascii=False), encoding="utf-8")
        return journal_path

    def test_moved_file_updated_or_relocated_does_not_block_resume(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            processing = base / "processing"
            processed = base / "processed"
            processing.mkdir()
            saves = mock.Mock(return_value=(base / "out.xlsx", {"ishikari": 1, "factory": 0, "carry": 0}))
            report = mock.Mock(return_value=(base / "report.xlsx", {"carry": 0, "factory": 0}))
            patches = self._patched(base, processing, processed, saves, report)
            for patch in patches:
                patch.start()
            try:
                journal_path = self._journal_after_failed_move(base, processing, ("a.xlsx", "b.xlsx", "c.xlsx"))
                day = processed / "2026.11月" / "20261126"
                day.mkdir(parents=True, exist_ok=True)
                # a: 移動済みのあと移動先で更新された。b: 移動済みのあと移動先の下のフォルダへ移された。
                (day / "a.xlsx").write_bytes(b"a-updated-after-move")
                sub = day / "sub"
                sub.mkdir()
                (day / "b.xlsx").rename(sub / "b.xlsx")
                result = ps.execute_sort()
            finally:
                for patch in patches:
                    patch.stop()
            self.assertTrue(result["success"])
            self.assertEqual(result["moved_count"], 2)
            self.assertEqual(result["missing_count"], 1)
            self.assertEqual(result["updated_left_count"], 0)
            self.assertEqual(saves.call_count, 1)
            self.assertEqual(report.call_count, 1)
            self.assertFalse(journal_path.exists())
            self.assertEqual(sorted(p.name for p in day.iterdir()), ["a.xlsx", "c.xlsx", "sub"])
            self.assertEqual((day / "a.xlsx").read_bytes(), b"a-updated-after-move")
            self.assertEqual(list(processing.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
