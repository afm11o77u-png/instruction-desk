import tempfile
import unittest
from pathlib import Path
from unittest import mock

import server


class _Conn:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _share_error():
    return OSError(5, r"\\dummy-host\share\DUMMY_LABEL.xlsx", None, 53)


class PickingSortPreviewRetryTest(unittest.TestCase):
    def test_preview_retries_oserror_then_succeeds(self):
        calls = {"n": 0}

        def preview():
            calls["n"] += 1
            if calls["n"] < 3:
                raise _share_error()
            return {"exists": True, "count": 0, "files": []}

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(server.picking_sorter, "preview_sort", preview), \
                 mock.patch.object(server, "connect", return_value=_Conn()), \
                 mock.patch.object(server.picking_merge_queue, "listing", return_value=[{"rows": 1}]), \
                 mock.patch.object(server, "DATA", Path(tmp)), \
                 mock.patch("picking_sorter.time.sleep") as sleep:
                data = server.load_picking_sort_preview()
            log_path = Path(tmp) / "startup.log"
            logged = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
        self.assertEqual(calls["n"], 3)
        self.assertEqual(sleep.call_count, 2)
        self.assertEqual(data["count"], 0)
        self.assertEqual(data["barcode_pending"], {"lists": 1, "rows": 1})
        self.assertNotIn("DUMMY_LABEL", logged)
        self.assertNotIn("dummy-host", logged)
        self.assertNotIn("\\", logged)

    def test_failed_preview_log_omits_path_and_label(self):
        try:
            raise _share_error()
        except OSError as exc:
            err = exc
        self.assertIn("DUMMY_LABEL", str(err))
        self.assertIn("dummy-host", str(err))
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(server, "DATA", Path(tmp)):
                status, body = server._picking_sort_failure(err, "プレビューを取得できませんでした。")
            text = (Path(tmp) / "startup.log").read_text(encoding="utf-8")
        self.assertEqual(status, 503)
        self.assertEqual(body["error"], server.PICKING_SORT_SHARE_UNAVAILABLE)
        self.assertNotIn("DUMMY_LABEL", body["error"])
        self.assertNotIn("dummy-host", body["error"])
        self.assertNotIn("DUMMY_LABEL", text)
        self.assertNotIn("dummy-host", text)
        self.assertNotIn("\\", text)
        self.assertNotIn(str(err), text)
        self.assertIsInstance(err, OSError)
        self.assertRegex(
            text,
            r"^FileNotFoundError winerror=53 errno=2 test_picking_sort_preview_retry\.py:\d+\n$",
        )


if __name__ == "__main__":
    unittest.main()
