"""指示書仕分けの先頭シート補完、スキップ、管理者テスト、裏ログ。ダミーデータだけを使う。"""
import json
import os
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import openpyxl
from http.server import ThreadingHTTPServer

import picking_sorter as ps


def _snapshot(root):
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file()
    }


def _temp_self_test_names():
    return {path.name for path in Path(tempfile.gettempdir()).glob("picking-self-test-*")}


class PickingSortFallbackTest(unittest.TestCase):
    def test_ref_repair_from_unnamed_first_sheet_past_row_22(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "book.xlsx"
            ps._write_ref_instruction(path)
            repairs = []
            stats = {}
            rows = ps._extract_rows_from_workbook(path, strict=True, repairs=repairs, stats=stats)
        self.assertEqual(len(rows), 20)
        self.assertEqual(stats.get("sheet_fallback", 0), 0)
        self.assertGreaterEqual(len(repairs), 1)
        self.assertTrue(any(str(item.get("source", "")).startswith("先頭シート") for item in repairs))
        self.assertEqual(rows[0]["name"], "ダミー商品01")
        self.assertEqual(rows[0]["customer"], "ダミー顧客A ダミー支店")
        self.assertEqual(rows[0]["requester"], "ダミー依頼者")
        self.assertEqual(rows[0]["note"], "元備考")
        self.assertEqual(rows[0]["note2"], "元備考2")
        self.assertEqual(rows[-1]["name"], "ダミー商品20")
        self.assertEqual(rows[-1]["quantity"], 1)
        self.assertEqual(rows[-1]["sku"], "D-20")

    def test_full_first_sheet_fallback_when_picking_is_broken(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            broken = root / "broken-detail.xlsx"
            ps._write_fallback_instruction(broken)
            missing = root / "missing-sheet.xlsx"
            self._write_source_only(missing)
            header = root / "broken-header.xlsx"
            self._write_broken_header(header)
            cases = (
                (broken, ["ダミー商品1", "ダミー商品2"], "b"),
                (missing, ["ダミー商品1"], "a"),
                (header, ["ダミー商品1"], "a"),
            )
            for path, names, stock in cases:
                stats = {}
                rows = ps._extract_rows_from_workbook(path, strict=True, repairs=[], stats=stats)
                self.assertEqual(stats.get("sheet_fallback"), 1, path.name)
                self.assertEqual([row["name"] for row in rows], names, path.name)
                self.assertEqual(rows[0]["customer"], "ダミー顧客A", path.name)
                self.assertEqual(rows[0]["requester"], "ダミー依頼者", path.name)
                self.assertEqual(rows[0]["stock"], stock, path.name)
            past = ps._extract_rows_from_workbook(broken, strict=True)
            self.assertEqual(past[-1]["name"], "ダミー商品2")
            self.assertEqual(past[-1]["quantity"], 4)
            self.assertEqual(past[-1]["stock"], "0")

    def test_skip_unreadable_and_process_the_rest(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "desk"
            data = Path(tmp) / "data"
            processing = base / "【処理中・・・】"
            processing.mkdir(parents=True)
            data.mkdir()
            ps._write_normal_instruction(processing / "alpha-sheet.xlsx")
            ps._write_unreadable_instruction(processing / "broken-bin.xlsx")
            with mock.patch.dict(os.environ, {
                "INSTRUCTION_FOLDER_BASE": str(base),
                "INSTRUCTION_DATA": str(data),
            }):
                result = ps.execute_sort(processed_date="2026-12-18")
                audit_path = data / "picking_sort_audit.jsonl"
                audit_text = audit_path.read_text(encoding="utf-8")
            self.assertTrue(result["success"])
            self.assertEqual(result["skipped_count"], 1)
            self.assertEqual(result["moved_count"], 1)
            self.assertFalse((processing / "alpha-sheet.xlsx").exists())
            self.assertTrue((processing / "broken-bin.xlsx").is_file())
            moved = list((base / "処理済み").rglob("alpha-sheet.xlsx"))
            self.assertEqual(len(moved), 1)
            self.assertFalse(list((base / "処理済み").rglob("broken-bin.xlsx")))
            self.assertFalse((base / ".instruction-desk-pending-sort.json").exists())
            lines = [json.loads(line) for line in audit_text.splitlines() if line.strip()]
            self.assertEqual(len(lines), 1)
            self.assertEqual(lines[0]["status"], "partial")
            self.assertEqual(lines[0]["skipped_files"], 1)
            self.assertEqual(lines[0]["processed_files"], 1)
            self.assertEqual(lines[0]["error_kinds"], {"unreadable": 1})
            self.assertNotIn("alpha-sheet", audit_text)
            self.assertNotIn("broken-bin", audit_text)
            self.assertNotIn("ダミー", audit_text)
            self.assertNotIn("xlsx", audit_text)

    def test_short_source_ref_name_is_skipped(self):
        self._assert_bad_file_stays("short-ref.xlsx", self._write_short_source_ref)

    def test_ref_without_source_sheet_is_skipped(self):
        self._assert_bad_file_stays("solo-ref.xlsx", self._write_ref_without_source)

    def test_all_unreadable_returns_error_and_moves_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "desk"
            data = Path(tmp) / "data"
            processing = base / "【処理中・・・】"
            processing.mkdir(parents=True)
            data.mkdir()
            ps._write_unreadable_instruction(processing / "broken-bin.xlsx")
            ps._write_unreadable_instruction(processing / "other-bin.xlsx")
            with mock.patch.dict(os.environ, {
                "INSTRUCTION_FOLDER_BASE": str(base),
                "INSTRUCTION_DATA": str(data),
            }):
                result = ps.execute_sort(processed_date="2026-12-18")
                audit = json.loads((data / "picking_sort_audit.jsonl").read_text(encoding="utf-8").strip())
            self.assertFalse(result["success"])
            self.assertEqual(result["message"], "エラーのため 2件は処理せず残しました。")
            self.assertEqual(result["skipped_count"], 2)
            self.assertTrue((processing / "broken-bin.xlsx").is_file())
            self.assertTrue((processing / "other-bin.xlsx").is_file())
            self.assertFalse((base / "処理済み").exists())
            self.assertFalse((base / ".instruction-desk-pending-sort.json").exists())
            self.assertEqual(audit["status"], "error")
            self.assertEqual(audit["pending_files"], 2)
            self.assertEqual(audit["skipped_files"], 2)
            self.assertEqual(audit["error_kinds"], {"unreadable": 2})

    def test_source_updated_still_aborts(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "desk"
            data = Path(tmp) / "data"
            processing = base / "【処理中・・・】"
            processing.mkdir(parents=True)
            data.mkdir()
            ps._write_normal_instruction(processing / "alpha-sheet.xlsx")
            ps._write_normal_instruction(processing / "beta-sheet.xlsx")
            real = ps._extract_rows_from_workbook

            def touch_during_read(path, **kwargs):
                rows = real(path, **kwargs)
                if path.name == "beta-sheet.xlsx":
                    info = path.stat()
                    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns + 1_000_000_000))
                return rows

            with mock.patch.dict(os.environ, {
                "INSTRUCTION_FOLDER_BASE": str(base),
                "INSTRUCTION_DATA": str(data),
            }), mock.patch.object(ps, "_extract_rows_from_workbook", side_effect=touch_during_read), \
                    mock.patch.object(ps.time, "sleep"):
                with self.assertRaises(OSError) as caught:
                    ps.execute_sort(processed_date="2026-12-18")
            self.assertEqual(str(caught.exception), ps.ERR_SOURCE_UPDATED)
            self.assertTrue((processing / "alpha-sheet.xlsx").is_file())
            self.assertTrue((processing / "beta-sheet.xlsx").is_file())
            self.assertFalse((base / "処理済み").exists())
            self.assertFalse((base / ".instruction-desk-pending-sort.json").exists())

    def test_audit_keeps_100_lines_and_drops_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            path = data / "picking_sort_audit.jsonl"
            with mock.patch.dict(os.environ, {"INSTRUCTION_DATA": str(data)}):
                for index in range(105):
                    ps.append_sort_audit({
                        "status": "ok",
                        "pending_files": index,
                        "customer": "ダミー顧客A",
                        "file": "secret.xlsx",
                        "path": r"C:\secret\dummy",
                        "message": "boom ダミー",
                    }, path=path)
                text = path.read_text(encoding="utf-8")
                lines = [json.loads(line) for line in text.splitlines() if line.strip()]
                self.assertEqual(len(lines), 100)
                self.assertEqual(lines[0]["pending_files"], 5)
                self.assertEqual(lines[-1]["pending_files"], 104)
                self.assertNotIn("customer", lines[0])
                self.assertNotIn("ダミー", text)
                self.assertNotIn("secret", text)
                self.assertNotIn("xlsx", text)
                path.write_text(json.dumps({
                    "at": "2026-12-18T12:00:00+09:00",
                    "status": "ok",
                    "pending_files": 3,
                    "customer": "ダミー顧客A",
                    "file": "secret.xlsx",
                }, ensure_ascii=False) + "\n", encoding="utf-8")
                shown = json.dumps(ps.read_sort_audit(), ensure_ascii=False)
            self.assertNotIn("ダミー", shown)
            self.assertNotIn("secret", shown)
            self.assertNotIn("xlsx", shown)
            self.assertIn('"pending_files": 3', shown)

    def test_self_test_uses_temp_files_and_skips_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            prod = Path(tmp) / "prod"
            processing = prod / "【処理中・・・】"
            processing.mkdir(parents=True)
            (processing / "keep.xlsx").write_bytes(b"keep-me")
            (prod / "marker.txt").write_text("stay", encoding="utf-8")
            data = Path(tmp) / "data"
            data.mkdir()
            before = _snapshot(prod)
            temps = _temp_self_test_names()
            seen_env = []
            real_base = ps.get_base_dir

            def watch_base():
                seen_env.append(os.environ.get("INSTRUCTION_FOLDER_BASE"))
                return real_base()

            with mock.patch.dict(os.environ, {
                "INSTRUCTION_FOLDER_BASE": str(prod),
                "INSTRUCTION_DATA": str(data),
            }), mock.patch.object(ps, "get_base_dir", watch_base):
                results = {name: ps.run_self_test(name) for name in ("normal", "ref", "skip", "all")}
                self.assertFalse((data / "picking_sort_audit.jsonl").exists())
            self.assertTrue(seen_env)
            self.assertTrue(all(value == str(prod) for value in seen_env))
            other = {}
            token = ps._BASE_OVERRIDE.set(prod / "self-test-only")

            def read_other():
                other["base"] = str(ps.get_base_dir())

            try:
                thread = threading.Thread(target=read_other)
                thread.start()
                thread.join()
            finally:
                ps._BASE_OVERRIDE.reset(token)
            self.assertNotEqual(other["base"], str(prod / "self-test-only"))
            self.assertEqual(_snapshot(prod), before)
            self.assertEqual(_temp_self_test_names(), temps)
            for name, result in results.items():
                blob = json.dumps(result, ensure_ascii=False)
                self.assertTrue(result["ok"], (name, result))
                self.assertNotIn("ダミー", blob)
                self.assertNotIn("xlsx", blob)
                self.assertNotIn("unreadable", blob)
                self.assertNotIn(str(prod), blob)

    def _assert_bad_file_stays(self, bad_name, write_bad):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "desk"
            data = Path(tmp) / "data"
            processing = base / "【処理中・・・】"
            processing.mkdir(parents=True)
            data.mkdir()
            ps._write_normal_instruction(processing / "alpha-sheet.xlsx")
            write_bad(processing / bad_name)
            with mock.patch.dict(os.environ, {
                "INSTRUCTION_FOLDER_BASE": str(base),
                "INSTRUCTION_DATA": str(data),
            }):
                result = ps.execute_sort(processed_date="2026-12-18")
                audit_text = (data / "picking_sort_audit.jsonl").read_text(encoding="utf-8")
            self.assertTrue(result["success"])
            self.assertEqual(result["skipped_count"], 1)
            self.assertEqual(result["processed_files"], 1)
            self.assertEqual(result["rows_total"], 1)
            self.assertEqual(result["moved_count"], 1)
            self.assertTrue((processing / bad_name).is_file())
            self.assertFalse((processing / "alpha-sheet.xlsx").exists())
            self.assertEqual(len(list((base / "処理済み").rglob("alpha-sheet.xlsx"))), 1)
            self.assertFalse(list((base / "処理済み").rglob(bad_name)))
            lines = [json.loads(line) for line in audit_text.splitlines() if line.strip()]
            self.assertEqual(lines[0]["status"], "partial")
            self.assertEqual(lines[0]["error_kinds"], {"ref_unrepairable": 1})
            self.assertNotIn("ダミー", audit_text)
            self.assertNotIn(Path(bad_name).stem, audit_text)

    def _write_item_row(self, ws, row, name, sku):
        values = ["ダミー依頼者", "ダミー顧客A", name, "ダミーメーカー", sku, "L", "新", 1, "", "", "0"]
        for col, value in enumerate(values, start=1):
            ws.cell(row, col, value)

    def _write_short_source_ref(self, path):
        """補完元は見出しと明細1行の2行だけ。ピッキングリストの3行目の品名は #REF!。"""
        headers = ["依頼者", "顧客名", "アイテム名", "メーカー", "品番", "サイズ", "新古", "数量", "備考", "備考", "在庫場所"]
        wb = openpyxl.Workbook()
        src = wb.active
        src.title = "原本"
        for col, value in enumerate(headers, start=1):
            src.cell(1, col, value)
        self._write_item_row(src, 2, "ダミー商品1", "S-1")
        pick = wb.create_sheet("ピッキングリスト")
        for col, value in enumerate(headers, start=1):
            pick.cell(1, col, value)
        self._write_item_row(pick, 2, "ダミー商品1", "S-1")
        self._write_item_row(pick, 3, "ダミー商品3", "S-3")
        pick.cell(3, 3, "#REF!")
        wb.save(path)
        wb.close()

    def _write_ref_without_source(self, path):
        headers = ["依頼者", "顧客名", "アイテム名", "メーカー", "品番", "サイズ", "新古", "数量", "備考", "備考", "在庫場所"]
        wb = openpyxl.Workbook()
        pick = wb.active
        pick.title = "ピッキングリスト"
        for col, value in enumerate(headers, start=1):
            pick.cell(1, col, value)
        self._write_item_row(pick, 2, "ダミー商品1", "S-1")
        self._write_item_row(pick, 3, "ダミー商品3", "S-3")
        pick.cell(3, 3, "#REF!")
        wb.save(path)
        wb.close()

    def _write_source_only(self, path):
        wb = openpyxl.Workbook()
        src = wb.active
        src.title = "原本"
        src["A1"] = "顧客名"
        src["B1"] = "ダミー顧客A"
        src["A2"] = "依頼者"
        src["B2"] = "ダミー依頼者"
        src["A4"] = "アイテム名"
        src["B4"] = "数量"
        src["C4"] = "在庫場所"
        src["A5"] = "ダミー商品1"
        src["B5"] = 2
        src["C5"] = "a"
        wb.save(path)
        wb.close()

    def _write_broken_header(self, path):
        wb = openpyxl.Workbook()
        src = wb.active
        src.title = "原本"
        src["A1"] = "顧客名"
        src["B1"] = "ダミー顧客A"
        src["A2"] = "依頼者"
        src["B2"] = "ダミー依頼者"
        src["A4"] = "アイテム名"
        src["B4"] = "数量"
        src["C4"] = "在庫場所"
        src["A5"] = "ダミー商品1"
        src["B5"] = 2
        src["C5"] = "a"
        pick = wb.create_sheet("ピッキングリスト")
        pick["A1"] = "#REF!"
        pick["B1"] = "#REF!"
        pick["A2"] = "#REF!"
        wb.save(path)
        wb.close()


class PickingSortOwnerApiTest(unittest.TestCase):
    def setUp(self):
        import server
        self.server = server
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.prod = root / "prod"
        (self.prod / "【処理中・・・】").mkdir(parents=True)
        (self.prod / "【処理中・・・】" / "keep.xlsx").write_bytes(b"keep-me")
        (self.prod / "marker.txt").write_text("stay", encoding="utf-8")
        self.data = root / "data"
        self.data.mkdir()
        self.db = root / "desk.sqlite3"
        with sqlite3.connect(self.db) as conn:
            conn.execute("CREATE TABLE history (id INTEGER PRIMARY KEY, x TEXT)")
        class Handler(server.Handler):
            def session_user(self, c, apply_view_as=True):
                self.real_user = None
                self.view_as = None
                role = self.headers.get("X-Test-Role")
                if not role:
                    return None
                return {
                    "id": 1, "name": "検証", "login": "owner@example.com",
                    "role": role, "manage": 0, "overview": 0, "must_change": 0,
                }

            def log_message(self, *args):
                return

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.host = "127.0.0.1:" + str(self.http.server_address[1])
        self.origin = "http://" + self.host
        self.patches = [
            mock.patch.object(server, "ALLOWED_HOSTS", {self.host}),
            mock.patch.object(server, "ALLOWED_ORIGINS", {self.origin}),
            mock.patch.object(server, "DB", self.db),
            mock.patch.dict(os.environ, {
                "INSTRUCTION_FOLDER_BASE": str(self.prod),
                "INSTRUCTION_DATA": str(self.data),
            }),
        ]
        for patcher in self.patches:
            patcher.start()
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join(timeout=5)
        for patcher in reversed(self.patches):
            patcher.stop()
        self.tmp.cleanup()

    def request(self, method, path, role=None, body=None):
        headers = {"X-Desk-Request": "1", "Origin": self.origin}
        if role:
            headers["X-Test-Role"] = role
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = Request(self.origin + path, data=data, headers=headers, method=method)
        try:
            with urlopen(req, timeout=120) as response:
                return response.status, response.read()
        except HTTPError as exc:
            return exc.code, exc.read()

    def test_self_test_and_audit_are_owner_only(self):
        before = _snapshot(self.prod)
        temps = _temp_self_test_names()
        self.assertEqual(self.request("POST", "/api/picking-sort/self-test", "floor3", {"pattern": "normal"})[0], 403)
        self.assertEqual(self.request("GET", "/api/picking-sort/audit-log", "floor3")[0], 403)
        code, raw = self.request("POST", "/api/picking-sort/self-test", "owner", {"pattern": "normal"})
        self.assertEqual(code, 200)
        body = json.loads(raw.decode("utf-8"))
        self.assertEqual(set(body), {
            "ok", "processed_files", "rows_total", "ref_repairs_count",
            "sheet_fallback_count", "skipped_count", "unmoved_ok",
        })
        self.assertTrue(body["ok"])
        self.assertEqual(body["processed_files"], 1)
        self.assertEqual(body["skipped_count"], 0)
        blob = raw.decode("utf-8")
        self.assertNotIn("ダミー", blob)
        self.assertNotIn("xlsx", blob)
        self.assertNotIn(str(self.prod), blob)
        self.assertEqual(_snapshot(self.prod), before)
        self.assertEqual(_temp_self_test_names(), temps)
        self.assertFalse((self.data / "picking_sort_audit.jsonl").exists())
        bad_code, bad_raw = self.request("POST", "/api/picking-sort/self-test", "owner", {"pattern": "nope"})
        self.assertEqual(bad_code, 400)
        self.assertEqual(json.loads(bad_raw.decode("utf-8"))["error"], "テストの種類を確認してください。")
        ps.append_sort_audit({
            "status": "partial",
            "pending_files": 2,
            "processed_files": 1,
            "skipped_files": 1,
            "rows_total": 4,
            "error_kinds": {"unreadable": 1},
            "customer": "ダミー顧客A",
            "file": "secret.xlsx",
        })
        log_code, log_raw = self.request("GET", "/api/picking-sort/audit-log", "owner")
        self.assertEqual(log_code, 200)
        log_text = log_raw.decode("utf-8")
        entries = json.loads(log_text)["entries"]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["status"], "partial")
        self.assertEqual(entries[0]["skipped_files"], 1)
        self.assertEqual(entries[0]["error_kinds"], {"unreadable": 1})
        self.assertNotIn("ダミー", log_text)
        self.assertNotIn("secret", log_text)
        self.assertNotIn("xlsx", log_text)
        self.assertEqual(self.request("GET", "/api/picking-sort/audit-log", "floor3")[0], 403)


if __name__ == "__main__":
    unittest.main()
