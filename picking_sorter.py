r"""
指示書フォルダ自動仕分け・保存・移動モジュール (picking_sorter.py)

1. 入力元: \\Desktop-iu7d38q\e\札幌発寒支店共有\【指示書フォルダ】\【処理中・・・】
2. 出力①: 石狩倉庫ブック (ピッキングリスト)
   - 保存先: \\Desktop-iu7d38q\e\札幌発寒支店共有\【指示書フォルダ】\ピッキングリスト\{YYYYMMDD}\
   - ファイル名: {YYYYMMDD}{連番:02d}.xlsx (例: 2026111401.xlsx)
   - シート構成:
     * 「石狩倉庫ピッキングリスト」: 在庫場所 '0'
     * 「工場内 aリスト」: 在庫場所 'a'
     * 「持ち込み bリスト」: 在庫場所 'b'
     * 「Sheet2」: 集約全データ
3. 出力②: 報告用リスト
   - 保存先: \\Desktop-iu7d38q\e\札幌発寒支店共有\【指示書フォルダ】\報告用リスト\
   - ファイル名: 報告用{YYMMDD}.xlsx (例: 報告用261114.xlsx)
   - シート構成: 「持ち込み」「工場」「倉庫」
     * 「持ち込み」シート: 在庫場所 'b' のデータを追記
     * 「工場」シート: 報告用の追記対象外
4. 移動: \\Desktop-iu7d38q\e\札幌発寒支店共有\【指示書フォルダ】\処理済み\{YYYY}.{M}月\{YYYYMMDD}\
"""

import contextvars
import json
import os
import posixpath
import re
import shutil
import sqlite3
import time
import unicodedata
import uuid
from copy import copy
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from threading import Lock
from xml.dom import minidom
from xml.etree import ElementTree
from zipfile import ZipFile
import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter, range_boundaries
import excel_import

DEFAULT_BASE_DIR = r"\\Desktop-iu7d38q\e\札幌発寒支店共有\【指示書フォルダ】"
_REPORT_SAVE_LOCK = Lock()
_SORT_LOCK = Lock()
_AUDIT_LOCK = Lock()
_BASE_OVERRIDE = contextvars.ContextVar("instruction_folder_base", default=None)
_AUDIT_MAX = 100
_AUDIT_KIND_KEYS = ("unreadable", "unsupported_ext", "locked", "ref_unrepairable", "other")
_AUDIT_STATUSES = ("ok", "partial", "error", "empty", "resume")
_AUDIT_AT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+09:00$")
# 初回に加えて2回まで。共有の瞬断と SQLite のロック向け。
SORT_IO_ATTEMPTS = 3
SORT_IO_PAUSE_SEC = 0.2
ERR_FILES_MOVED = "処理開始直後にフォルダ内のファイルが移動または削除されました。画面を開き直して再実行してください。"
ERR_READ_INTERRUPTED = "読み込み中にフォルダ内のファイルが移動または削除されました。画面を開き直して再実行してください。"
ERR_SOURCE_UPDATED = "読み込み中に指示書が更新されました。保存を終えてから再実行してください。"
ERR_MOVE_RESUME = "Excelは保存済みですが、指示書の移動を完了できませんでした。同じ画面から再実行すると移動を再開します。"
ERR_MOVE_BUSY = "Excelは保存済みですが、指示書が使用中か書き込めないため移動できませんでした。指示書を閉じてから、同じ画面から再実行すると移動を再開します。"
ERR_MOVE_TARGET_EXISTS = "Excelは保存済みですが、移動先に同じ名前のファイルがあるため指示書を移動できませんでした。同じ画面から再実行すると移動を再開します。"
ERR_MOVE_MISSING = "Excelは保存済みですが、元の指示書が移動先に見つからないため移動を完了できませんでした。同じ画面から再実行すると移動を再開します。"
PUBLIC_SORT_ERRORS = (
    ERR_FILES_MOVED, ERR_READ_INTERRUPTED, ERR_SOURCE_UPDATED, ERR_MOVE_RESUME,
    ERR_MOVE_BUSY, ERR_MOVE_TARGET_EXISTS, ERR_MOVE_MISSING,
)
_LOG_LINE = re.compile(
    r"^[A-Za-z_][A-Za-z0-9_]*"
    r"(?: winerror=-?\d+)?"
    r"(?: errno=-?\d+)?"
    r"(?: [A-Za-z0-9_][A-Za-z0-9_.-]*\.py:\d+)?$"
)


def is_transient_sort_error(exc):
    """共有参照の OSError（PermissionError を含む）と、SQLite の database is locked。"""
    if isinstance(exc, sqlite3.OperationalError):
        return "database is locked" in str(exc).lower()
    return isinstance(exc, OSError)


def call_with_retry(fn, attempts=SORT_IO_ATTEMPTS, pause=SORT_IO_PAUSE_SEC):
    """一時的な共有・ロック失敗だけ、短い間隔で再試行する。書き込み済みの処理には使わない。"""
    for attempt in range(attempts):
        try:
            return fn()
        except Exception as exc:
            if attempt + 1 >= attempts or not is_transient_sort_error(exc):
                raise
            time.sleep(pause)


def sort_error_leaks_path(text):
    if "\\" in text or "://" in text:
        return True
    return len(text) >= 2 and text[0].isalpha() and text[1] == ":"


def public_sort_message(exc):
    text = str(exc).splitlines()[0] if str(exc) else ""
    if not text or sort_error_leaks_path(text):
        return None
    for known in PUBLIC_SORT_ERRORS:
        if text.startswith(known):
            return known
    return None


def _sort_failure_fields(exc):
    """例外クラス名、WinError / errno、最も深いコードのファイル名と行番号。"""
    frame = exc.__traceback__
    filename = ""
    lineno = 0
    while frame is not None:
        filename = frame.tb_frame.f_code.co_filename
        lineno = frame.tb_lineno
        frame = frame.tb_next
    code_name = Path(filename).name
    if not code_name.endswith(".py") or not isinstance(lineno, int) or isinstance(lineno, bool) or lineno < 1:
        code_name = ""
        lineno = 0
    fields = [type(exc).__name__]
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", fields[0]):
        fields = ["Error"]
    winerror = getattr(exc, "winerror", None)
    errno = getattr(exc, "errno", None)
    if isinstance(winerror, int) and not isinstance(winerror, bool):
        fields.append(f"winerror={winerror}")
    if isinstance(errno, int) and not isinstance(errno, bool):
        fields.append(f"errno={errno}")
    if code_name:
        fields.append(f"{code_name}:{lineno}")
    line = " ".join(fields)
    if not _LOG_LINE.fullmatch(line):
        line = fields[0]
    return line


def log_sort_failure(exc, log_path):
    """例外クラス名、WinError / errno、コードのファイル名と行番号だけを追記する。

    移動失敗のように別の例外へ包み直した場合は、元の例外（__cause__）の型も同様に記録する。
    例外メッセージ本文やパスは記録しない。"""
    line = _sort_failure_fields(exc)
    cause = exc.__cause__
    if cause is not None and cause is not exc:
        line = f"{line} cause={_sort_failure_fields(cause)}"
    path = Path(log_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as log:
        log.write(line + "\n")


def _jst_now_iso() -> str:
    return datetime.now(timezone(timedelta(hours=9))).isoformat(timespec="seconds")


def audit_log_path() -> Path:
    env = os.environ.get("INSTRUCTION_DATA")
    root = Path(env) if env else Path(__file__).resolve().parent / "data"
    return root / "picking_sort_audit.jsonl"


def _audit_public(entry) -> dict:
    """数値と固定コードだけを残す。顧客名・ファイル名・パス・例外文は捨てる。"""
    src = entry if isinstance(entry, dict) else {}

    def num(key):
        try:
            return max(0, int(src.get(key) or 0))
        except (TypeError, ValueError):
            return 0

    status = src.get("status")
    if status not in _AUDIT_STATUSES:
        status = "error"
    at = src.get("at")
    if not isinstance(at, str) or not _AUDIT_AT.fullmatch(at):
        at = _jst_now_iso()
    kinds_in = src.get("error_kinds") if isinstance(src.get("error_kinds"), dict) else {}
    kinds = {}
    for key in _AUDIT_KIND_KEYS:
        try:
            count = int(kinds_in.get(key) or 0)
        except (TypeError, ValueError):
            count = 0
        if count > 0:
            kinds[key] = count
    return {
        "at": at,
        "status": status,
        "pending_files": num("pending_files"),
        "processed_files": num("processed_files"),
        "skipped_files": num("skipped_files"),
        "rows_total": num("rows_total"),
        "ref_repairs_count": num("ref_repairs_count"),
        "sheet_fallback_count": num("sheet_fallback_count"),
        "error_kinds": kinds,
    }


def _audit_entry(**kwargs) -> dict:
    return _audit_public({"at": _jst_now_iso(), **kwargs})


def append_sort_audit(entry, path=None) -> None:
    """本番の仕分け1回につき1行。直近100件を超えた古い行は捨てる。"""
    target = Path(path) if path else audit_log_path()
    line = json.dumps(_audit_public(entry), ensure_ascii=False, separators=(",", ":"))
    with _AUDIT_LOCK:
        target.parent.mkdir(parents=True, exist_ok=True)
        kept = []
        if target.exists():
            for raw in target.read_text(encoding="utf-8").splitlines():
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    json.loads(raw)
                except json.JSONDecodeError:
                    continue
                kept.append(raw)
        kept.append(line)
        if len(kept) > _AUDIT_MAX:
            kept = kept[-_AUDIT_MAX:]
        temp_path = None
        try:
            with NamedTemporaryFile("w", encoding="utf-8", dir=target.parent, delete=False) as temp:
                temp_path = Path(temp.name)
                temp.write("\n".join(kept) + "\n")
                temp.flush()
                os.fsync(temp.fileno())
            os.replace(temp_path, target)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)


def read_sort_audit(limit: int = _AUDIT_MAX) -> list[dict]:
    target = audit_log_path()
    if not target.is_file():
        return []
    try:
        cap = max(1, min(_AUDIT_MAX, int(limit)))
    except (TypeError, ValueError):
        cap = _AUDIT_MAX
    rows = []
    for raw in target.read_text(encoding="utf-8").splitlines():
        raw = raw.strip()
        if not raw:
            continue
        try:
            rows.append(_audit_public(json.loads(raw)))
        except (json.JSONDecodeError, TypeError, ValueError):
            continue
    return rows[-cap:]


def _write_sort_audit(entry) -> None:
    try:
        append_sort_audit(entry)
    except Exception:
        return


_REPORT_KEYS = ("requester", "customer", "name", "maker", "sku", "size", "condition", "quantity", "note", "note2")
_REPORT_RUN_COL = 15
_SHEET_XML = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_DOCUMENT_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

def get_base_dir() -> Path:
    override = _BASE_OVERRIDE.get()
    if override is not None:
        return Path(override)
    env_path = os.environ.get("INSTRUCTION_FOLDER_BASE")
    if env_path:
        return Path(env_path)
    return Path(DEFAULT_BASE_DIR)

def get_processing_dir() -> Path:
    return get_base_dir() / "【処理中・・・】"

def get_ishikari_base_dir() -> Path:
    return get_base_dir() / "ピッキングリスト"

def get_report_base_dir() -> Path:
    return get_base_dir() / "報告用リスト"

def get_processed_base_dir() -> Path:
    return get_base_dir() / "処理済み"

def normalize_stock(val) -> str:
    """在庫場所の値を正規化 ('0'=石狩倉庫, 'a'=工場内, 'b'=持ち込み)"""
    if val is None:
        return "0"
    s = str(val).strip().lower()
    if s in ("0", "0.0", "", "none"):
        return "0"
    if s in ("a", "ａ"):
        return "a"
    if s in ("b", "ｂ"):
        return "b"
    return s

def clean_cell_text(val, default="") -> str:
    if val is None:
        return default
    s = str(val).strip()
    if s == "0" or s == "0.0":
        return default
    return s

def get_pending_files() -> list[Path]:
    """【処理中・・・】内の対象ファイル一覧を取得（Excel＋宛名用PDF。一時ファイル ~$* は除外）"""
    p_dir = get_processing_dir()
    if not p_dir.exists():
        return []
    files = []
    for f in p_dir.iterdir():
        if f.is_file() and not f.name.startswith("~$") and f.suffix.lower() in (".xlsx", ".xlsm", ".xlsb", ".xls", ".pdf"):
            files.append(f)
    return sorted(files, key=lambda x: x.name)

def get_next_ishikari_filename(now: datetime | None = None) -> str:
    """次の石狩倉庫用連番ファイル名を計算して返す"""
    if now is None:
        now = datetime.now()
    date_str = now.strftime("%Y%m%d")
    target_dir = get_ishikari_base_dir() / date_str
    if not target_dir.exists():
        return f"{date_str}01.xlsx"

    max_seq = 0
    pattern = re.compile(rf"^{date_str}(\d{{2}})\.xlsx$", re.IGNORECASE)
    for f in target_dir.iterdir():
        if f.is_file():
            m = pattern.match(f.name)
            if m:
                seq = int(m.group(1))
                if seq > max_seq:
                    max_seq = seq
    return f"{date_str}{max_seq + 1:02d}.xlsx"

def get_default_report_filename(now: datetime | None = None) -> str:
    """既定の報告用リストファイル名を返す"""
    if now is None:
        now = datetime.now()
    return f"報告用{now.strftime('%y%m%d')}.xlsx"

def _instruction_customer_names(wb) -> tuple[str, str]:
    """顧客名と表示名。指示書シートを優先し、無ければ先頭シートを見る。"""
    ws = _repair_source_sheet(wb, None)
    if ws is None and wb.worksheets:
        ws = wb.worksheets[0]
    if ws is None:
        return "", ""
    return _customer_names_from_sheet(ws, stop_row=None)


_PDF_ORDER_LABELS = {
    "受注詳細", "名前", "名前(カナ)", "名前（カナ）", "性別", "店舗・部署名等",
    "セット", "受注種別", "品名", "着用開始日", "納品希望日", "備考",
    "着用終了日", "返却時備考", "コメントテンプレート", "コメント",
    "キャンセル", "受付", "管理番号", "管理No", "管理NO",
}


def _clean_pdf_line(text: str) -> str:
    s = re.sub(r"\(cid:\d+\)", "", text or "")
    s = re.sub(r"[\uf000-\uf8ff▲▼]", " ", s)
    return s.strip()


def _norm_pdf_label(text: str) -> str:
    return re.sub(r"[\s\u3000:：▲▼]+", "", _clean_pdf_line(text)).strip()


def _extract_pdf_text_lines(file_path: Path) -> tuple[list[str], bool]:
    """PDFからテキスト行を抽出する。受注詳細書式なら左サイドバーと右端スクロール記号を除外して抽出。"""
    lines: list[str] = []
    is_order_detail = False
    try:
        import pdfplumber
        with pdfplumber.open(str(file_path)) as pdf:
            for page in pdf.pages:
                full_text = page.extract_text() or ""
                if not is_order_detail and ("受注詳細" in full_text or "店舗・部署名等" in full_text):
                    is_order_detail = True
                text = full_text
                if is_order_detail:
                    w, h = float(page.width or 0), float(page.height or 0)
                    if w > 0 and h > 0:
                        try:
                            left_x = w * 0.20
                            words = page.extract_words() or []
                            anchors = [
                                float(wd["x0"]) for wd in words
                                if any(k in str(wd.get("text") or "") for k in ("受注詳細", "店舗・部署名等", "名前（カナ）", "名前(カナ)"))
                                and float(wd.get("x0", 0)) >= w * 0.15
                            ]
                            if anchors:
                                left_x = max(w * 0.15, min(anchors) - 8.0)
                            cropped = page.crop((left_x, 0, w * 0.93, h))
                            c_text = cropped.extract_text() or ""
                            if c_text.strip():
                                text = c_text
                        except Exception:
                            pass
                for raw in text.splitlines():
                    s = _clean_pdf_line(raw)
                    if s:
                        lines.append(s)
        if lines:
            return lines, is_order_detail
    except Exception:
        pass
    try:
        from pypdf import PdfReader
        reader = PdfReader(str(file_path))
        for page in reader.pages:
            text = page.extract_text() or ""
            if not is_order_detail and ("受注詳細" in text or "店舗・部署名等" in text):
                is_order_detail = True
            for raw in text.splitlines():
                s = _clean_pdf_line(raw)
                if s:
                    lines.append(s)
    except Exception:
        pass
    return lines, is_order_detail


def _extract_address_from_bullet_pdf(file_path: Path, lines: list[str]) -> dict | None:
    """箇条書き書式PDF（先頭「〇〇 様」、部署名、個人名：番号 氏名 様 等）から宛名データを抽出。"""
    addr = {
        "source_file": file_path.name,
        "customer": "",
        "management": "",
        "department": "",
        "employee": "",
        "request": "",
    }
    bullet_re = re.compile(r"^[\s\u3000\u00a0・•●○■□▪▫◆◇‣⁃\-\*·\u2022\u25a0-\u25ff\u30fb]+")
    for idx, line in enumerate(lines):
        s = _clean_pdf_line(line)
        if not s:
            continue
        stripped = bullet_re.sub("", s).strip()
        if not addr["customer"] and not bullet_re.match(s) and s.endswith("様") and ":" not in s and "：" not in s and "個人名" not in s:
            cand = s[:-1].strip()
            if cand:
                addr["customer"] = cand
            continue
        m_dept = re.search(r"部\s*署\s*名[\s\u3000]*[:：][\s\u3000]*(.*)$", stripped)
        if m_dept and not addr["department"]:
            val = m_dept.group(1).strip()
            if not val and idx + 1 < len(lines):
                nxt = bullet_re.sub("", _clean_pdf_line(lines[idx + 1])).strip()
                if nxt and ":" not in nxt and "：" not in nxt:
                    val = nxt
            if val:
                addr["department"] = val
            continue
        m_person = re.search(r"個\s*人\s*名[\s\u3000]*[:：][\s\u3000]*(.*)$", stripped)
        if m_person and not addr["employee"]:
            val = m_person.group(1).strip()
            if not val and idx + 1 < len(lines):
                nxt = bullet_re.sub("", _clean_pdf_line(lines[idx + 1])).strip()
                if nxt and ":" not in nxt and "：" not in nxt:
                    val = nxt
            val = re.sub(r"[\s\u3000]*様$", "", val).strip()
            m_split = re.match(r"^([0-9A-Za-z\-]+)[\s\u3000]+(.+)$", val)
            if not m_split:
                m_split = re.match(r"^([0-9A-Za-z\-]+)([^\x00-\x7F].+)$", val)
            if m_split:
                if not addr["management"]:
                    addr["management"] = m_split.group(1).strip()
                addr["employee"] = m_split.group(2).strip()
            elif val:
                addr["employee"] = val
            continue
        m_code = re.search(r"個\s*人\s*コ\s*ー\s*ド[\s\u3000]*[:：][\s\u3000]*(.+)$", stripped)
        if m_code and not addr["request"]:
            code_val = m_code.group(1).strip()
            if "入社" in code_val or "新規" in code_val:
                addr["request"] = "新規"
            continue

    if addr["customer"] or addr["employee"]:
        return addr
    return None


def _extract_address_from_pdf(file_path: Path) -> dict | None:
    """PDFから宛名データを抽出（受注詳細書式・箇条書き書式の両方に対応）。"""
    lines, is_order_detail = _extract_pdf_text_lines(file_path)
    if not lines:
        return None

    if not is_order_detail:
        bullet_addr = _extract_address_from_bullet_pdf(file_path, lines)
        if bullet_addr:
            return bullet_addr

    addr = {
        "source_file": file_path.name,
        "customer": "",
        "management": "",
        "department": "",
        "employee": "",
        "request": "",
    }
    label_map = {
        "店舗・部署名等": "customer",
        "名前": "employee",
        "性別": "department",
        "受注種別": "request",
        "管理番号": "management",
        "管理No": "management",
        "管理NO": "management",
    }
    norm_boundaries = {_norm_pdf_label(lb) for lb in _PDF_ORDER_LABELS}

    i = 0
    while i < len(lines):
        line = lines[i]
        norm = _norm_pdf_label(line)
        field = label_map.get(norm)
        if field:
            if not addr[field] and i + 1 < len(lines):
                nxt = lines[i + 1].strip()
                if nxt and _norm_pdf_label(nxt) not in norm_boundaries:
                    addr[field] = nxt
                    i += 2
                    continue
        else:
            # 「ラベル: 値」や「ラベル 値」の同一行形式にも対応
            for lb, target_field in label_map.items():
                if addr[target_field]:
                    continue
                m = re.match(rf"^{re.escape(lb)}[\s\u3000:：]+(.+)$", line)
                if m:
                    val = m.group(1).strip()
                    if val and _norm_pdf_label(val) not in norm_boundaries:
                        addr[target_field] = val
                    break
        i += 1

    if addr["customer"] or addr["employee"]:
        return addr
    return _extract_address_from_bullet_pdf(file_path, lines)


def _extract_address_from_workbook(file_path: Path) -> dict | None:
    if file_path.suffix.lower() == ".pdf":
        return _extract_address_from_pdf(file_path)
    address = _extract_address_fields(file_path)
    if not address or not address["customer"]:
        return address

    try:
        wb = openpyxl.load_workbook(str(file_path), data_only=True, read_only=True)
        try:
            name, display_name = _instruction_customer_names(wb)
            if name == address["customer"]:
                address["customer"] = display_name
        finally:
            wb.close()
    except Exception:
        # 店名を読み取れない場合も、既に取得した宛名は使用する。
        pass
    return address

def _extract_address_fields(file_path: Path) -> dict | None:
    """指示書Excelから宛名データ（顧客名、管理番号、部署名、従業員名、受付内容）を柔軟に抽出"""
    standard = None
    # 1. excel_import エンジンによる標準解析
    try:
        blob = file_path.read_bytes()
        payload, _ = excel_import.parse_instruction(blob)
        customer = str(payload.get("customer") or "").strip()
        management = str(payload.get("management") or "").strip()
        department = str(payload.get("department") or "").strip()
        employee = str(payload.get("employee") or "").strip()
        request_val = str(payload.get("request") or "").strip()

        if customer or employee:
            standard = {
                "source_file": file_path.name,
                "customer": customer,
                "management": management,
                "department": department,
                "employee": employee,
                "request": request_val
            }
            if employee:
                return standard
    except Exception:
        pass

    # 2. フォールバック: openpyxl で全シートから項目名を柔軟探索
    try:
        wb = openpyxl.load_workbook(str(file_path), data_only=True, read_only=True)
        addr = {
            "source_file": file_path.name,
            "customer": "",
            "management": "",
            "department": "",
            "employee": "",
            "request": ""
        }
        # 指示書シートまたは先頭シートを対象
        target_sheets = [s for s in wb.sheetnames if "指示" in s]
        if not target_sheets:
            target_sheets = [wb.sheetnames[0]]

        for sname in target_sheets:
            ws = wb[sname]
            for row in ws.iter_rows(values_only=True, max_row=40):
                row_vals = [str(c or "").strip() for c in row]
                for idx, val in enumerate(row_vals):
                    v = val.replace(" ", "").replace("　", "")
                    # 右隣のセルを取得するヘルパー
                    next_val = ""
                    for next_idx in range(idx + 1, min(idx + 4, len(row_vals))):
                        if row_vals[next_idx]:
                            next_val = row_vals[next_idx]
                            break
                    if not next_val:
                        continue

                    if not addr["customer"] and ("顧客名" in v or "お客様名" in v or v == "顧客"):
                        addr["customer"] = next_val
                    elif not addr["management"] and ("管理番号" in v or "管理No" in v):
                        addr["management"] = next_val
                    elif not addr["department"] and ("部署" in v or "店舗" in v or "ネーム部署" in v):
                        addr["department"] = next_val
                    elif not addr["employee"] and (v in ("氏名", "従業員") or v.startswith(("従業員名", "氏名", "社員名", "お名前"))):
                        addr["employee"] = next_val
                    elif not addr["request"] and ("受付内容" in v or "依頼内容" in v or "区分" in v):
                        addr["request"] = next_val

        wb.close()
        if standard is not None:
            standard["employee"] = addr["employee"]
            return standard
        if addr["customer"] or addr["employee"]:
            return addr
    except Exception:
        pass

    if standard is not None:
        return standard

    # 3. 最後のフォールバック: ピッキングリストの抽出行データから補完
    try:
        rows = _extract_rows_from_workbook(file_path)
        if rows:
            first = rows[0]
            return {
                "source_file": file_path.name,
                "customer": first.get("customer", ""),
                "management": "",
                "department": "",
                "employee": "",
                "request": ""
            }
    except Exception:
        pass

    return None

def _default_sort_date(now: datetime) -> datetime:
    """Use the next calendar day for sorting defaults from 16:00 JST."""
    return now + timedelta(days=1) if now.hour >= 16 else now


def preview_sort() -> dict:
    """プレビュー情報（対象件数、ファイル名、保存予定ファイル名、抽出宛名一覧）を返す"""
    p_dir = get_processing_dir()
    now = _default_sort_date(datetime.now(timezone(timedelta(hours=9))))
    next_ishikari = get_next_ishikari_filename(now)
    def_report = get_default_report_filename(now)

    journal_path = get_base_dir() / ".instruction-desk-pending-sort.json"
    if journal_path.exists():
        try:
            journal = json.loads(journal_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            journal = None
        if journal is not None:
            result = journal["result"]
            return {
                "resume_move": True,
                "next_ishikari_file": result["ishikari_file"],
                "default_report_file": result["report_file"],
                "default_processed_date": result["processed_date"],
                "files": [entry["source"] for entry in journal["moves"]],
            }

    if not p_dir.exists():
        return {
            "exists": False,
            "dir": str(p_dir),
            "count": 0,
            "files": [],
            "next_ishikari_file": next_ishikari,
            "default_report_file": def_report,
            "default_processed_date": now.date().isoformat(),
            "addresses": []
        }
    files = get_pending_files()
    addresses = []
    ref_repairs = []
    for f in files:
        addr = _extract_address_from_workbook(f)
        if addr:
            addresses.append(addr)
        _extract_rows_from_workbook(f, repairs=ref_repairs)

    return {
        "exists": True,
        "dir": str(p_dir),
        "count": len(files),
        "files": [f.name for f in files],
        "next_ishikari_file": next_ishikari,
        "default_report_file": def_report,
        "default_processed_date": now.date().isoformat(),
        "addresses": addresses,
        "ref_repairs": ref_repairs,
    }

_INVALID_FILENAME_RE = re.compile(r'[\\/:*?"<>|]')

def _sanitize_custom_filename(custom_filename: str, label: str) -> str:
    file_name = custom_filename.strip()
    if not file_name or file_name in (".", "..") or _INVALID_FILENAME_RE.search(file_name):
        raise ValueError(f"{label}にファイル名として使えない文字が含まれています（{file_name}）。")
    if not file_name.lower().endswith(".xlsx"):
        file_name += ".xlsx"
    return file_name

_EXCEL_ERROR_TOKENS = frozenset({"#REF!", "#VALUE!", "#NAME?", "#N/A", "#DIV/0!", "#NUM!", "#NULL!", "#REF"})
_FIELD_LABELS = {
    "requester": "依頼者", "customer": "顧客名", "name": "アイテム名",
    "maker": "メーカー", "sku": "品番", "size": "サイズ",
    "condition": "新古", "quantity": "数量", "note": "備考",
    "note2": "備考_1", "stock": "在庫場所",
}
def _is_excel_error(val) -> bool:
    if not isinstance(val, str):
        return False
    s = val.strip().upper()
    return s in _EXCEL_ERROR_TOKENS or s.startswith("#REF")


def _instruction_requester_name(wb) -> str:
    ws = _repair_source_sheet(wb, None)
    if ws is None:
        return ""
    return _requester_from_sheet(ws, stop_row=None)


class _SortFileSkip(Exception):
    """このファイルだけ仕分けから外す。メッセージは固定種別コードだけ。"""

    def __init__(self, kind):
        self.kind = kind if kind in _AUDIT_KIND_KEYS else "other"
        super().__init__(self.kind)


_PICKING_HEADER_SCAN = 10
_SOURCE_HEADER_SCAN = 30
_COMPANY_PREFIXES = ("株式会社", "有限会社", "合同会社", "合資会社", "合名会社", "㈱", "㈲", "(株)", "（株）")
_DEFAULT_PICK_COLUMNS = {
    "requester": 0, "customer": 1, "name": 2, "maker": 3,
    "sku": 4, "size": 5, "condition": 6, "quantity": 7,
    "note": 8, "note2": 9, "stock": 10,
}
_LABEL_STOP = frozenset({
    "依頼者", "営業担当", "担当", "担当者", "受付者", "顧客名", "お客様", "お客様名", "顧客",
    "アイテム名", "商品名", "品名", "メーカー", "品番", "サイズ", "新古", "数量", "枚数",
    "在庫場所", "在庫", "備考", "備考1", "備考2",
})
_ITEM_KEYS = (
    "requester", "customer", "name", "maker", "sku", "size",
    "condition", "quantity", "note", "note2", "stock",
)


def _norm_label(val) -> str:
    if _is_excel_error(val):
        return ""
    return str(val or "").replace(" ", "").replace("　", "").strip()


def _repair_source_sheet(wb, picking_ws):
    """補完元。指示書シートを優先し、無ければ先頭シート。ピッキングリスト自身は除く。"""
    if "指示書" in wb.sheetnames:
        ws = wb["指示書"]
        if picking_ws is None or ws.title != picking_ws.title:
            return ws
    if not wb.worksheets:
        return None
    first = wb.worksheets[0]
    if picking_ws is None or first.title != picking_ws.title:
        return first
    return None


def _next_label_value(vals, idx) -> str:
    for nxt in vals[idx + 1:idx + 4]:
        if _is_excel_error(nxt):
            continue
        text = clean_cell_text(nxt)
        if not text or _norm_label(text) in _LABEL_STOP:
            continue
        return text
    return ""


def _classic_customer_names(ws) -> tuple[str, str]:
    row = next(ws.iter_rows(min_row=2, max_row=2, max_col=3), None)
    if not row:
        return "", ""
    cells = list(row)
    while len(cells) < 3:
        cells.append(None)
    label, customer, adjacent = cells[:3]
    if label is None or clean_cell_text(getattr(label, "value", None)) != "顧客名":
        return "", ""
    name = clean_cell_text(getattr(customer, "value", None))
    if not name or _is_excel_error(name):
        return "", ""
    adj_value = getattr(adjacent, "value", None) if adjacent is not None else None
    if adjacent is None or not isinstance(adj_value, str) or getattr(adjacent, "data_type", None) == "e" or _is_excel_error(adj_value):
        return name, name
    extra = clean_cell_text(adj_value)
    if not extra or extra.isdecimal() or extra == name:
        return name, name
    separator = "" if name in _COMPANY_PREFIXES or extra in _COMPANY_PREFIXES else " "
    return name, f"{name}{separator}{extra}"


def _customer_names_from_sheet(ws, stop_row=None) -> tuple[str, str]:
    classic_name, classic_display = _classic_customer_names(ws)
    if classic_name:
        return classic_name, classic_display
    limit = 30 if stop_row is None else min(30, stop_row - 1)
    if limit < 1:
        return "", ""
    for row in ws.iter_rows(min_row=1, max_row=limit, max_col=8, values_only=True):
        vals = list(row)
        for idx, val in enumerate(vals):
            if _norm_label(val) in ("顧客名", "お客様", "お客様名", "顧客"):
                found = _next_label_value(vals, idx)
                if found:
                    return found, found
    return "", ""


def _requester_from_sheet(ws, stop_row=None) -> str:
    limit = 30 if stop_row is None else min(30, stop_row - 1)
    if limit < 1:
        return ""
    for row in ws.iter_rows(min_row=1, max_row=limit, max_col=12, values_only=True):
        vals = list(row)
        for idx, val in enumerate(vals):
            if _norm_label(val) in ("依頼者", "営業担当", "担当", "担当者", "受付者"):
                found = _next_label_value(vals, idx)
                if found:
                    return found
    return ""


def _stock_label(ws, stop_row=None):
    limit = 30 if stop_row is None else min(30, stop_row - 1)
    if limit < 1:
        return None
    for row in ws.iter_rows(min_row=1, max_row=limit, max_col=8, values_only=True):
        vals = list(row)
        for idx, val in enumerate(vals):
            key = _norm_label(val)
            if key in ("在庫場所", "在庫") or key.startswith("在庫場所"):
                found = _next_label_value(vals, idx)
                if found:
                    return found
    return None


def _header_texts(row) -> list[str]:
    texts = []
    for cell in row:
        if _is_excel_error(cell):
            texts.append("")
        else:
            texts.append(str(cell or "").strip())
    return texts


def _map_header_cells(texts) -> dict:
    header_col_map = {}
    for c_idx, val in enumerate(texts):
        v = val.replace(" ", "").replace("　", "")
        if not v:
            continue
        if "依頼者" in v or "担当" in v:
            header_col_map["requester"] = c_idx
        elif "顧客名" in v or "お客様" in v:
            header_col_map["customer"] = c_idx
        elif "アイテム名" in v or "商品名" in v or "品名" in v:
            header_col_map["name"] = c_idx
        elif "メーカー" in v:
            header_col_map["maker"] = c_idx
        elif "品番" in v:
            header_col_map["sku"] = c_idx
        elif "サイズ" in v:
            header_col_map["size"] = c_idx
        elif "新古" in v:
            header_col_map["condition"] = c_idx
        elif "数量" in v or "枚数" in v:
            header_col_map["quantity"] = c_idx
        elif "在庫場所" in v:
            header_col_map["stock"] = c_idx
        elif "備考" in v:
            if "note" not in header_col_map:
                header_col_map["note"] = c_idx
            else:
                header_col_map["note2"] = c_idx
    return header_col_map


def _find_detail_header(ws, max_scan):
    for r_idx, row in enumerate(ws.iter_rows(max_row=max_scan, values_only=True), start=1):
        texts = _header_texts(row)
        has_name = any(("アイテム名" in c or "品名" in c or "商品名" in c) for c in texts)
        has_qty = any(("数量" in c or "枚数" in c) for c in texts)
        if not (has_name and has_qty):
            continue
        col_map = _map_header_cells(texts)
        if "name" in col_map and "quantity" in col_map:
            return r_idx, col_map
    return None, {}


def _region_has_excel_error(ws, max_row, max_col=20) -> bool:
    for row in ws.iter_rows(max_row=max_row, max_col=max_col, values_only=True):
        for value in row:
            if _is_excel_error(value):
                return True
    return False


def _mapped_empty(row, col_map) -> bool:
    if not row:
        return True
    for idx in col_map.values():
        if idx >= len(row):
            continue
        val = row[idx]
        if val is None or val == "":
            continue
        if isinstance(val, str) and not val.strip():
            continue
        return False
    return True


def _detail_rows_after_header(ws, header_row, col_map):
    max_col = max(col_map.values(), default=0) + 1
    rows = []
    for row in ws.iter_rows(min_row=header_row + 1, max_col=max(max_col, 1), values_only=True):
        rows.append(tuple(row))
    while rows and _mapped_empty(rows[-1], col_map):
        rows.pop()
    return rows


def _mapped_cell(row, col_map, key):
    idx = col_map.get(key)
    if idx is None or row is None or idx >= len(row):
        return None
    return row[idx]


def _compose_item(file_path, requester_val, customer_raw, name_val, maker_val, sku_val, size_val, cond_val, qty_val, note, note2, stock_raw, instruction_customer, display_customer):
    name_text = str(name_val or "").strip()
    if not name_text or name_text == "0" or _is_excel_error(name_text):
        return None
    try:
        qty_num = int(float(str(qty_val or 0)))
    except (ValueError, TypeError):
        qty_num = 0
    if qty_num <= 0:
        return None
    customer = clean_cell_text(customer_raw)
    if customer and instruction_customer and customer == instruction_customer and display_customer:
        customer = display_customer
    cond_raw = str(cond_val or "").strip()
    if cond_raw in ("0", "0.0", "", "未指定", "新古", "新品・中古", "新　　　　古"):
        condition_val = "新\n古"
    elif cond_raw in ("新", "新品"):
        condition_val = "新"
    elif cond_raw in ("古", "中古"):
        condition_val = "古"
    else:
        condition_val = cond_raw
    return {
        "source_file": file_path.name,
        "requester": clean_cell_text(requester_val),
        "customer": customer,
        "name": name_text,
        "maker": clean_cell_text(maker_val),
        "sku": clean_cell_text(sku_val),
        "size": clean_cell_text(size_val),
        "condition": condition_val,
        "quantity": qty_num,
        "note": clean_cell_text(note),
        "note2": clean_cell_text(note2),
        "stock": normalize_stock(stock_raw),
        "_source_fields": (
            requester_val, customer_raw, name_text, maker_val, sku_val, size_val, cond_val, note, note2
        ),
    }


def _detail_row_count(rows, col_map) -> int:
    """空行を除いた明細行数。#REF! だけの行も残す対象として数える。"""
    count = 0
    for row in rows:
        if not row:
            continue
        if any(_is_excel_error(_mapped_cell(row, col_map, key)) for key in col_map):
            count += 1
            continue
        if not _mapped_empty(row, col_map):
            count += 1
    return count


def _rows_from_sheet_table(ws, file_path):
    """先頭シートの明細表を直接読む。表が無い、または明細に直らないエラーが残るときは None。"""
    header_row, col_map = _find_detail_header(ws, _SOURCE_HEADER_SCAN)
    if header_row is None:
        return None
    instruction_customer, display_customer = _customer_names_from_sheet(ws, stop_row=header_row)
    requester = _requester_from_sheet(ws, stop_row=header_row)
    default_stock = _stock_label(ws, stop_row=header_row)
    items = []
    for row in _detail_rows_after_header(ws, header_row, col_map):
        values = {key: _mapped_cell(row, col_map, key) for key in _ITEM_KEYS}
        if any(_is_excel_error(val) for val in values.values()):
            return None
        if not clean_cell_text(values["requester"]):
            values["requester"] = requester
        if not clean_cell_text(values["customer"]):
            values["customer"] = display_customer or instruction_customer
        if values["stock"] in (None, ""):
            values["stock"] = default_stock
        item = _compose_item(
            file_path, values["requester"], values["customer"], values["name"], values["maker"],
            values["sku"], values["size"], values["condition"], values["quantity"],
            values["note"], values["note2"], values["stock"],
            instruction_customer, display_customer,
        )
        if item:
            items.append(item)
    return items


def _rows_from_picking(wb, picking, file_path, header_row, col_map, repairs, strict):
    source_ws = _repair_source_sheet(wb, picking)
    source_label = "指示書" if source_ws is not None and source_ws.title == "指示書" else "先頭シート"
    source_header, source_map, source_rows = None, {}, ()
    if source_ws is not None:
        found_header, found_map = _find_detail_header(source_ws, _SOURCE_HEADER_SCAN)
        if found_header is not None and "name" in found_map and "quantity" in found_map:
            source_header = found_header
            source_map = found_map
            source_rows = tuple(_detail_rows_after_header(source_ws, source_header, source_map))
    if source_ws is not None:
        instruction_customer, display_customer = _customer_names_from_sheet(source_ws, stop_row=source_header)
        sheet_requester = _requester_from_sheet(source_ws, stop_row=source_header)
    else:
        instruction_customer, display_customer = "", ""
        sheet_requester = ""
    all_pick_rows = list(picking.iter_rows(min_row=header_row + 1, values_only=True))
    fallback_requester = sheet_requester
    if not fallback_requester:
        req_idx = col_map.get("requester")
        if req_idx is not None:
            for raw in all_pick_rows:
                if raw and req_idx < len(raw):
                    cand = clean_cell_text(raw[req_idx])
                    if cand and not _is_excel_error(cand):
                        fallback_requester = cand
                        break
    saw_error = False
    items = []
    try:
        for detail_index, row in enumerate(all_pick_rows):
            if not row:
                continue
            excel_row = header_row + 1 + detail_index
            detail = source_rows[detail_index] if detail_index < len(source_rows) else None
            source_excel_row = (source_header + 1 + detail_index) if source_header else None
            row_repairs = []

            def get_val(key, detail=detail, source_excel_row=source_excel_row, row=row, excel_row=excel_row):
                nonlocal saw_error
                idx = col_map.get(key)
                val = row[idx] if idx is not None and idx < len(row) else None
                if not _is_excel_error(val):
                    return val
                saw_error = True
                repaired = None
                source_ref = ""
                if key in source_map and detail is not None:
                    src_i = source_map[key]
                    if src_i < len(detail) and not _is_excel_error(detail[src_i]):
                        repaired = detail[src_i]
                        source_ref = f"{source_label}!{get_column_letter(src_i + 1)}{source_excel_row}"
                elif key == "customer" and display_customer and not _is_excel_error(display_customer):
                    repaired = display_customer
                    source_ref = "指示書!B2" if source_label == "指示書" else "先頭シート"
                elif key == "requester" and fallback_requester and not _is_excel_error(fallback_requester):
                    repaired = fallback_requester
                    if sheet_requester:
                        source_ref = "指示書シート" if source_label == "指示書" else "先頭シート"
                    else:
                        source_ref = "他行の依頼者"
                if source_ref:
                    after_text = normalize_stock(repaired) if key == "stock" else clean_cell_text(repaired)
                    row_repairs.append({
                        "file": file_path.name,
                        "row": excel_row,
                        "field": _FIELD_LABELS.get(key, key),
                        "before": str(val).strip(),
                        "after": after_text or "(空欄)",
                        "source": source_ref,
                    })
                    return repaired
                if strict:
                    raise _SortFileSkip("ref_unrepairable")
                return None

            name_val = str(get_val("name") or "").strip()
            qty_val = get_val("quantity")
            if not name_val or name_val == "0" or _is_excel_error(name_val):
                continue
            requester_val = get_val("requester")
            customer_raw = get_val("customer")
            maker_val = get_val("maker")
            sku_val = get_val("sku")
            size_val = get_val("size")
            cond_val = get_val("condition")
            stock_raw = get_val("stock")
            note, note2 = get_val("note"), get_val("note2")
            if detail is not None and source_map:
                def _same(key, current):
                    src_i = source_map.get(key)
                    if src_i is None or src_i >= len(detail) or _is_excel_error(detail[src_i]):
                        return False
                    return clean_cell_text(detail[src_i]) == clean_cell_text(current)

                if _same("name", name_val) and _same("sku", sku_val) and _same("size", size_val) and _same("quantity", qty_val):
                    if "note" in source_map and not _is_excel_error(detail[source_map["note"]] if source_map["note"] < len(detail) else None):
                        if source_map["note"] < len(detail):
                            note = detail[source_map["note"]]
                    if "note2" in source_map and source_map["note2"] < len(detail) and not _is_excel_error(detail[source_map["note2"]]):
                        note2 = detail[source_map["note2"]]
            item = _compose_item(
                file_path, requester_val, customer_raw, name_val, maker_val, sku_val, size_val,
                cond_val, qty_val, note, note2, stock_raw, instruction_customer, display_customer,
            )
            if item is None:
                continue
            if repairs is not None and row_repairs:
                repairs.extend(row_repairs)
            items.append(item)
    except _SortFileSkip as skip:
        skip.detail_rows = _detail_row_count(all_pick_rows, col_map)
        raise
    return items, saw_error


def _picking_sheet(wb):
    for name in wb.sheetnames:
        if "ピッキングリスト" in name:
            return wb[name]
    return None


def _extract_rows_from_loaded(wb, file_path, *, strict, repairs, stats):
    picking = _picking_sheet(wb)
    local_repairs = []
    needs_fallback = picking is None
    ref_skip = None
    rows = []
    saw_error = False
    if picking is not None:
        header_row, col_map = _find_detail_header(picking, _PICKING_HEADER_SCAN)
        if header_row is None and _region_has_excel_error(picking, _PICKING_HEADER_SCAN):
            needs_fallback = True
        else:
            if header_row is None:
                col_map = dict(_DEFAULT_PICK_COLUMNS)
                header_row = 1
            try:
                rows, saw_error = _rows_from_picking(
                    wb, picking, file_path, header_row, col_map, local_repairs, strict,
                )
            except _SortFileSkip as skip:
                if skip.kind != "ref_unrepairable":
                    raise
                needs_fallback = True
                ref_skip = skip
                rows = []
                saw_error = True
            if not rows and saw_error:
                needs_fallback = True
    if needs_fallback:
        if not wb.worksheets:
            if strict:
                raise _SortFileSkip("ref_unrepairable")
            return []
        direct = _rows_from_sheet_table(wb.worksheets[0], file_path)
        if direct is None:
            if strict:
                raise _SortFileSkip("ref_unrepairable")
            return []
        needed = getattr(ref_skip, "detail_rows", None) if ref_skip is not None else None
        if needed is not None and len(direct) < needed:
            if strict:
                raise _SortFileSkip("ref_unrepairable")
            return direct
        if stats is not None:
            stats["sheet_fallback"] = int(stats.get("sheet_fallback") or 0) + 1
        return direct
    if repairs is not None:
        repairs.extend(local_repairs)
    return rows


def _extract_rows_from_workbook(file_path: Path, *, strict: bool = False, repairs: list | None = None, stats: dict | None = None) -> list[dict]:
    """ピッキングリストから行を抽出する。#REF! 等は指示書、無ければ先頭シートから補完する。

    ピッキングリストが無い・見出しが読めない・明細が1件も取れないときは先頭シートから直接取る。
    対応行が無く #REF! 等が残るときは、先頭シートで行数が足りる場合だけそちらへ切り替える。
    strict のとき、読めないファイルと補完不能なファイルは _SortFileSkip を送出する。
    """
    if file_path.suffix.lower() == ".pdf":
        return []
    if file_path.suffix.lower() not in (".xlsx", ".xlsm"):
        if strict:
            raise _SortFileSkip("unsupported_ext")
        return []
    try:
        wb = openpyxl.load_workbook(str(file_path), data_only=True, read_only=True)
    except PermissionError:
        if strict:
            raise _SortFileSkip("locked")
        return []
    except FileNotFoundError:
        raise
    except OSError:
        if strict:
            raise _SortFileSkip("unreadable")
        return []
    except Exception:
        if strict:
            raise _SortFileSkip("unreadable")
        return []
    try:
        return _extract_rows_from_loaded(wb, file_path, strict=strict, repairs=repairs, stats=stats)
    finally:
        wb.close()


_DATA_ROW_HEIGHT = 32
_HEADER_ROW_HEIGHT = 25
_BLANK_FILL_FALLBACK = 50  # ページ行数が取れないとき、最終データ行の下に入れる空行の目安


def _cell_has_value(cell) -> bool:
    value = cell.value
    return value is not None and value != ""


def _last_value_row(ws) -> int:
    """書式だけの空行は無視し、値がある最終行を返す。追記位置の判定に使う。"""
    for row in range(ws.max_row, 0, -1):
        if any(_cell_has_value(cell) for cell in ws[row]):
            return row
    return 0


def _data_rows_per_page(ws) -> int:
    """A4（既定は横）1ページに入るデータ行数（見出し行を除く）。"""
    landscape = ws.page_setup.orientation != 'portrait'
    # A4: 210mm x 297mm
    height_in = 8.27 if landscape else 11.69
    top = 0.75 if ws.page_margins.top is None else float(ws.page_margins.top)
    bottom = 0.75 if ws.page_margins.bottom is None else float(ws.page_margins.bottom)
    usable_pt = max(1.0, height_in - top - bottom) * 72
    remain = usable_pt - _HEADER_ROW_HEIGHT
    if remain < _DATA_ROW_HEIGHT:
        return 10
    return max(1, int(remain // _DATA_ROW_HEIGHT))


def _blank_format_end_row(last_data_row: int, rows_per_page: int) -> int:
    """最終データ行が属するページの末尾。ページいっぱいなら次ページ末尾まで（手入力の余地を残す）。"""
    if last_data_row <= 1:
        return 1 + rows_per_page
    page = (last_data_row - 1 + rows_per_page - 1) // rows_per_page
    end = 1 + page * rows_per_page
    if last_data_row >= end:
        end += rows_per_page
    return end


def _copy_cell_format(src, dest):
    """値はコピーせず、見た目の書式だけ移す。"""
    if src.has_style:
        dest.font = copy(src.font)
        dest.border = copy(src.border)
        dest.fill = copy(src.fill)
        dest.number_format = src.number_format
        dest.protection = copy(src.protection)
        dest.alignment = copy(src.alignment)


def _style_blank_data_cell(cell, col_idx: int, max_col: int):
    """データ行の手本がないとき（見出しだけのシート）用の標準書式。"""
    font_data = Font(name="Yu Gothic", size=11, bold=True)
    font_cond = Font(name="Yu Gothic", size=9.5, bold=True)
    border_thin = Border(
        left=Side(style='thin', color='888888'),
        right=Side(style='thin', color='888888'),
        top=Side(style='thin', color='888888'),
        bottom=Side(style='thin', color='888888'),
    )
    align_center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    align_left = Alignment(horizontal="left", vertical="center", wrap_text=True)
    align_cond = Alignment(horizontal="left", vertical="center", wrap_text=True)
    cell.border = border_thin
    if col_idx == 7:
        cell.font = font_cond
        cell.alignment = align_cond
    elif col_idx in (1, 6, 8) or col_idx >= 11:
        cell.font = font_data
        cell.alignment = align_center
    else:
        cell.font = font_data
        cell.alignment = align_left


def _extend_data_validations(ws, template_row: int, start: int, end: int, max_col: int):
    dvs = getattr(ws, "data_validations", None)
    if not dvs or start > end:
        return
    extra = f"A{start}:{get_column_letter(max_col)}{end}"
    for dv in dvs.dataValidation:
        try:
            covers = any(
                range_boundaries(str(rng))[1] <= template_row <= range_boundaries(str(rng))[3]
                for rng in (dv.sqref or [])
            )
        except (TypeError, ValueError):
            covers = template_row in str(dv.sqref or "")
        if covers:
            dv.add(extra)


def _fill_blank_input_rows(ws, last_data_row: int, max_col: int):
    """最終データ行の下、現在ページ末尾まで、値なしで同じ書式を入れておく。後から手入力したとき上の行と同じ見た目になる。"""
    if max_col < 1 or last_data_row < 1:
        return
    rows_per_page = _data_rows_per_page(ws) or _BLANK_FILL_FALLBACK
    end = _blank_format_end_row(last_data_row, rows_per_page)
    if end <= last_data_row:
        return
    template_row = last_data_row if last_data_row >= 2 else None
    for row in range(last_data_row + 1, end + 1):
        ws.row_dimensions[row].height = _DATA_ROW_HEIGHT
        for col in range(1, max_col + 1):
            dest = ws.cell(row=row, column=col)
            dest.value = None
            if template_row:
                _copy_cell_format(ws.cell(row=template_row, column=col), dest)
            else:
                _style_blank_data_cell(dest, col, max_col)
    if template_row:
        _extend_data_validations(ws, template_row, last_data_row + 1, end, max_col)
    # 印刷は書式を入れたページ末尾までに留め、空ページを増やさない
    ws.print_area = f"A1:{get_column_letter(max_col)}{end}"


def _apply_sheet_styling(ws, rows_data: list[dict], title: str, now: datetime, file_name: str, *, include_warehouse_column: bool = True):
    """ピッキング／作業シート用の共通フォーマット適用"""
    headers = ["依頼者", "顧客名", "アイテム名", "メーカー", "品番", "サイズ", "新古", "数量", "備考", "備考_1", "倉庫から", "実行者", "確認", "入力", "確認"]
    if not include_warehouse_column:
        headers.remove("倉庫から")
    for col_idx, header in enumerate(headers, start=1):
        ws.cell(row=1, column=col_idx, value=header)

    ws.sheet_format.defaultRowHeight = 31.5
    ws.sheet_format.customHeight = True
    font_header = Font(name="Yu Gothic", size=11, bold=True)
    font_executor_header = Font(name="Yu Gothic", size=9, bold=True)
    font_data = Font(name="Yu Gothic", size=11, bold=True)
    font_cond = Font(name="Yu Gothic", size=9.5, bold=True)
    align_center = Alignment(horizontal="center", vertical="center", wrap_text=False, shrink_to_fit=True)
    align_left = Alignment(horizontal="left", vertical="center", wrap_text=False, shrink_to_fit=True)
    align_cond = Alignment(horizontal="left", vertical="center", wrap_text=False, shrink_to_fit=True)
    align_stacked = Alignment(horizontal="left", vertical="center", wrap_text=True)
    align_header = Alignment(horizontal="center", vertical="center", wrap_text=False, shrink_to_fit=True)
    border_thin = Border(
        left=Side(style='thin', color='888888'),
        right=Side(style='thin', color='888888'),
        top=Side(style='thin', color='888888'),
        bottom=Side(style='thin', color='888888')
    )
    fill_header = PatternFill(start_color="EAEAEA", end_color="EAEAEA", fill_type="solid")

    ws.row_dimensions[1].height = 25
    for col_idx, header in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx)
        cell.font = font_executor_header if header == "実行者" else font_header
        cell.alignment = align_header
        cell.border = border_thin
        cell.fill = fill_header

    for r_idx, r in enumerate(rows_data, start=2):
        row_vals = [
            r["requester"],
            r["customer"],
            r["name"],
            r["maker"],
            r["sku"],
            r["size"],
            r["condition"],
            r["quantity"],
            r["note"],
            r["note2"],
        ]
        row_vals.extend([""] * (len(headers) - len(row_vals)))
        # 表示用シートは1行に統一。集約シートの元データはそのまま保持する。
        row_vals = [re.sub(r"[\r\n]+", " ", v) if isinstance(v, str) else v for v in row_vals]
        stacked = isinstance(row_vals[6], str) and re.fullmatch(r"新\s*古", row_vals[6])
        if stacked:
            row_vals[6] = "新\n古"
        ws.append(row_vals)
        ws.row_dimensions[r_idx].height = 32
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=r_idx, column=col_idx)
            cell.border = border_thin
            if col_idx == 7: # 新古: 左寄せ・1行表示
                cell.font = font_cond
                cell.alignment = align_stacked if stacked else align_cond
            elif col_idx in (1, 6, 8) or col_idx > 11:
                cell.font = font_data
                cell.alignment = align_center
            else:
                cell.font = font_data
                cell.alignment = align_left

    # Excel displays an XLSX width of 6.5 as 5.88 with this workbook's default font.
    col_widths = [8.0, 25.0, 15.0, 10.0, 14.0, 7.0, 5.5, 6.0, 16.0, 12.0, 9.0, 6.5, 6.5, 6.5, 6.5]
    if not include_warehouse_column:
        del col_widths[10]
    for col_idx, width in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.page_margins.left = 0.0
    ws.page_margins.right = 0.0
    ws.page_margins.top = 0.984
    ws.page_margins.bottom = 0.0
    ws.page_margins.header = 0.315
    ws.page_margins.footer = 0.315
    ws.oddHeader.left.text = '&"-,太字"&11 &D　&T'
    ws.oddHeader.center.text = f'&"-,太字"&14 {title}'
    ws.oddHeader.right.text = '&"-,太字"&11 &P / &N'
    ws.print_title_rows = '1:1'
    last_data_row = 1 + len(rows_data)
    _fill_blank_input_rows(ws, last_data_row, len(headers))

_ISHIKARI_IDENTITY_FIELDS = (
    "requester", "customer", "name", "maker", "sku", "size", "condition", "note", "note2",
)
_KATAKANA_TO_HIRAGANA = str.maketrans({i: i - 0x60 for i in range(0x30A1, 0x30F7)})


def _ishikari_customer_order(row, readings):
    name = unicodedata.normalize("NFKC", row["customer"]).strip().casefold()
    name = re.sub(r"^(?:株式会社|有限会社|\(株\)|\(有\))\s*", "", name)
    if re.match(r"[a-z]", name):
        return 0, name, row["customer"], row["name"]

    reading = unicodedata.normalize("NFKC", readings.get(row["customer"]) or name)
    reading = re.sub(r"^(?:カブシキガイシャ|ユウゲンガイシャ|\(カブ\)|\(ユウ\))\s*", "", reading.strip())
    reading = reading.translate(_KATAKANA_TO_HIRAGANA)
    if re.match(r"[ぁ-ゖ]", reading):
        # Group voiced sounds and small kana with their corresponding base kana.
        base = "".join(c for c in unicodedata.normalize("NFD", reading)
                       if not unicodedata.combining(c))
        base = base.translate(str.maketrans("ぁぃぅぇぉっゃゅょゎ", "あいうえおつやゆよわ"))
        return 1, base, reading, row["customer"], row["name"]
    return 2, name, row["customer"], row["name"]


def _merge_ishikari_rows(rows, readings):
    merged = {}
    for row in rows:
        output_fields = tuple(row[field] for field in _ISHIKARI_IDENTITY_FIELDS)
        source_fields = row.get("_source_fields", output_fields)
        identity = (output_fields, tuple((type(value), value) for value in source_fields))
        if identity in merged:
            merged[identity]["quantity"] += row["quantity"]
        else:
            merged[identity] = row.copy()
    return sorted(merged.values(), key=lambda row: _ishikari_customer_order(row, readings))


def build_ishikari_workbook(now: datetime, rows: list[dict], file_name: str, *, customer_readings=None, route_rank=None):
    """Create the warehouse workbook without touching the filesystem."""
    ishikari_rows = [r for r in rows if r["stock"] == "0"]
    factory_rows  = [r for r in rows if r["stock"] == "a"]
    carry_rows    = [r for r in rows if r["stock"] == "b"]

    if customer_readings is None:
        ishikari_rows.sort(key=lambda x: (x["customer"], x["name"]))
    else:
        ishikari_rows = _merge_ishikari_rows(ishikari_rows, customer_readings)
    if route_rank:
        # 石狩倉庫2Fのルート順（配置図で入力）。ルート外の顧客は今の順のまま後ろへ。
        from ishikari_route import route_sorted
        ishikari_rows = route_sorted(ishikari_rows, route_rank)
    factory_rows.sort(key=lambda x: (x["customer"], x["name"]))
    carry_rows.sort(key=lambda x: (x["customer"], x["name"]))

    wb = openpyxl.Workbook()

    # 1. Sheet2 (全件集約シート)
    ws_all = wb.active
    ws_all.title = "Sheet2"
    all_headers = ["Source.Name", "依頼者", "顧客名", "アイテム名", "メーカー", "品番", "サイズ", "新古", "数量", "備考", "備考_1", "在庫場所"]
    ws_all.append(all_headers)
    for r in sorted(rows, key=lambda x: (x["customer"], x["name"])):
        ws_all.append([
            r["source_file"], r["requester"], r["customer"], r["name"],
            r["maker"], r["sku"], r["size"], r["condition"], r["quantity"],
            r["note"], r["note2"], r["stock"]
        ])

    # 2. 持ち込み bリスト
    ws_carry = wb.create_sheet(title="持ち込み bリスト")
    _apply_sheet_styling(ws_carry, carry_rows, ws_carry.title, now, file_name)

    # 3. 工場内 aリスト
    ws_factory = wb.create_sheet(title="工場内 aリスト")
    _apply_sheet_styling(ws_factory, factory_rows, ws_factory.title, now, file_name)

    # 4. 石狩倉庫ピッキングリスト
    ws_ishikari = wb.create_sheet(title="石狩倉庫ピッキングリスト")
    _apply_sheet_styling(ws_ishikari, ishikari_rows, ws_ishikari.title, now, file_name)

    # 開いた時に「石狩倉庫ピッキングリスト」が最初に画面に出るようアクティブ設定
    wb.active = ws_ishikari
    for s in wb.worksheets:
        s.sheet_view.tabSelected = (s == ws_ishikari)

    return wb, {
        "ishikari": len(ishikari_rows),
        "factory": len(factory_rows),
        "carry": len(carry_rows)
    }

def preview_ishikari_format() -> bytes:
    rows = [
        {
            "source_file": "見本.xlsx", "requester": "見本", "customer": "サンプル顧客",
            "name": name, "maker": "サンプル", "sku": "SAMPLE-01", "size": "M",
            "condition": condition, "quantity": 1, "note": "印刷範囲内の備考",
            "note2": "印刷範囲外の備考", "stock": stock,
        }
        for stock in ("0", "a", "b")
        for name, condition in (
            ("白衣（新古）", "新\n古"),
            ("白衣（新）", "新"),
            ("白衣（古）", "古"),
        )
    ]
    wb, _ = build_ishikari_workbook(datetime.now(), rows, "ピッキングリスト書式見本.xlsx")
    try:
        for ws in wb.worksheets[1:]:
            ws.merge_cells(start_row=5, start_column=1, end_row=5, end_column=ws.max_column)
            ws["A5"] = "※ 元の指示書が「新・新品」なら新のみ、「古・中古」なら古のみ。「新古・空欄・未指定」は新と古を縦2段で表示します。"
            ws["A5"].font = Font(name="Yu Gothic", size=10)
            ws["A5"].alignment = Alignment(vertical="center", wrap_text=True)
            for row_number in range(2, 6):
                ws.row_dimensions[row_number].height = ws.sheet_format.defaultRowHeight
        with BytesIO() as out:
            wb.save(out)
            return out.getvalue()
    finally:
        wb.close()


def barcode_sort_rows(rows: list[dict], source_file: str = "") -> list[dict]:
    """バーコード明細（stock=warehouse/factory/carry）を仕分け用の行（stock=0/a/b）にする。
    石狩倉庫=0、発寒支店=a（工場内）、管理担当持込=b（持ち込み）。同じ明細は数量を合計して1行。"""
    stock_codes = {"warehouse": "0", "factory": "a", "carry": "b"}
    fields = ("stock", "customer", "name", "maker", "sku", "size", "condition", "note2")
    merged = {}
    for row in rows:
        key = tuple(row[field] for field in fields)
        if key in merged:
            merged[key]["quantity"] += row["quantity"]
        else:
            merged[key] = row.copy()

    normalized = []
    for row in merged.values():
        condition = str(row.get("condition") or "").strip()
        if row["stock"] == "warehouse" or condition in ("", "未指定", "新古", "新品・中古"):
            condition = "新\n古"
        elif condition in ("新", "新品"):
            condition = "新"
        elif condition in ("古", "中古"):
            condition = "古"
        normalized.append({
            **row,
            "source_file": source_file,
            "condition": condition,
            "note": row.get("note", ""),
            "stock": stock_codes[row["stock"]],
        })
    return normalized


def scan_ishikari_workbook(day: str, rows: list[dict], route_rank=None) -> bytes:
    """Export legacy barcode rows using the automatic sorter workbook format."""
    now = datetime.fromisoformat(day)
    normalized = barcode_sort_rows(rows)

    wb, _ = build_ishikari_workbook(now, normalized, f"{day}_ピッキングリスト.xlsx", route_rank=route_rank)
    try:
        # The previous barcode exporter stored all user text literally.
        # Preserve that behavior instead of letting openpyxl interpret formulas or errors.
        for ws in wb.worksheets:
            for cells in ws.iter_rows():
                for cell in cells:
                    if isinstance(cell.value, str):
                        cell.data_type = "s"
        with BytesIO() as out:
            wb.save(out)
            return out.getvalue()
    finally:
        wb.close()


def _save_ishikari_workbook(now: datetime, rows: list[dict], custom_filename: str | None = None, *, customer_readings=None, route_rank=None) -> tuple[Path | None, dict]:
    r"""石狩倉庫用連番ブック (ピッキングリスト\YYYYMMDD\YYYYMMDDNN.xlsx) を作成"""
    if not rows:
        return None, {"ishikari": 0, "factory": 0, "carry": 0}

    if custom_filename and custom_filename.strip():
        file_name = _sanitize_custom_filename(custom_filename, "石狩倉庫ブック保存名")
    else:
        file_name = get_next_ishikari_filename(now)
    # Use the date in an ordinary numbered filename even if the dialog was
    # opened before the cutoff or the user changed the suggested date.
    folder_day = now.date()
    named_day = re.fullmatch(r"(\d{8})\d{2,}\.xlsx", file_name, re.IGNORECASE)
    if named_day:
        try:
            folder_day = datetime.strptime(named_day[1], "%Y%m%d").date()
        except ValueError:
            pass
    target_dir = get_ishikari_base_dir() / folder_day.strftime("%Y%m%d")
    target_dir.mkdir(parents=True, exist_ok=True)
    out_path = target_dir / file_name

    wb, counts = build_ishikari_workbook(now, rows, file_name, customer_readings=customer_readings or {}, route_rank=route_rank)
    temp_path = None
    try:
        with NamedTemporaryFile(dir=target_dir, suffix=".xlsx", delete=False) as temp:
            temp_path = Path(temp.name)
        wb.save(str(temp_path))
        os.replace(temp_path, out_path)
    except PermissionError as exc:
        raise OSError(f"石狩倉庫ブック（{file_name}）が他のPCで開かれているため保存できません。閉じてから再実行してください。") from exc
    finally:
        wb.close()
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
    return out_path, counts


def _append_rows_to_report_sheet(ws, rows_data: list[dict], title: str, now: datetime, file_name: str, run_id: str | None = None):
    """報告用リストの指定シートにデータを追記"""
    ws.sheet_format.defaultRowHeight = 31.5
    ws.sheet_format.customHeight = True
    headers = ["依頼者", "顧客名", "アイテム名", "メーカー", "品番", "サイズ", "新古", "数量", "備考", "備考_1", "実行者", "確認", "入力", "確認"]
    
    font_header = Font(name="Yu Gothic", size=11, bold=True)
    font_data = Font(name="Yu Gothic", size=11, bold=True)
    font_cond = Font(name="Yu Gothic", size=9.5, bold=True)
    align_center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    align_left = Alignment(horizontal="left", vertical="center", wrap_text=True)
    align_cond = Alignment(horizontal="left", vertical="center", wrap_text=True)
    align_header = Alignment(horizontal="center", vertical="center", wrap_text=False)
    border_thin = Border(
        left=Side(style='thin', color='888888'),
        right=Side(style='thin', color='888888'),
        top=Side(style='thin', color='888888'),
        bottom=Side(style='thin', color='888888')
    )
    fill_header = PatternFill(start_color="EAEAEA", end_color="EAEAEA", fill_type="solid")

    # 書式だけの空行はデータ行と見なさない（その下へ追記してしまうのを防ぐ）
    last_data_row = _last_value_row(ws)
    if not last_data_row:
        ws.row_dimensions[1].height = 25
        for col_idx, header in enumerate(headers, start=1):
            cell = ws.cell(row=1, column=col_idx, value=header)
            cell.font = font_header
            cell.alignment = align_header
            cell.border = border_thin
            cell.fill = fill_header
        last_data_row = 1

    start_row = last_data_row + 1
    for r_idx, r in enumerate(rows_data, start=start_row):
        row_vals = [r[key] for key in _REPORT_KEYS] + [""] * 4
        if run_id:
            row_vals.append(run_id)
        ws.row_dimensions[r_idx].height = 32
        for col_idx, value in enumerate(row_vals, start=1):
            cell = ws.cell(row=r_idx, column=col_idx)
            cell.value = value
            cell.border = border_thin
            if col_idx == 7: # 新古: 左端インデントで縦並び、はみ出さない
                cell.font = font_cond
                cell.alignment = align_cond
            elif col_idx in (1, 6, 8, 11, 12, 13, 14):
                cell.font = font_data
                cell.alignment = align_center
            else:
                cell.font = font_data
                cell.alignment = align_left

    if run_id:
        ws.column_dimensions[get_column_letter(_REPORT_RUN_COL)].hidden = True
    col_widths = {1:9.0, 2:32.0, 3:20.0, 4:11.0, 5:14.0, 6:7.0, 7:5.5, 8:6.0, 9:15.0, 10:8.0, 11:8.0, 12:6.5, 13:6.5, 14:6.5}
    for col_idx, width in col_widths.items():
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.page_margins.left = 0.0
    ws.page_margins.right = 0.0
    ws.page_margins.top = 0.984
    ws.page_margins.bottom = 0.0
    ws.page_margins.header = 0.315
    ws.page_margins.footer = 0.315
    ws.oddHeader.left.text = '&"-,太字"&11 &D　&T'
    ws.oddHeader.center.text = f'&"-,太字"&14 {title}'
    ws.oddHeader.right.text = '&"-,太字"&11 &P / &N'
    ws.print_title_rows = '1:1'
    # 最終データ行（値がある行）の直下から、現在ページ末尾まで書式だけの空行を入れる
    last_filled = _last_value_row(ws)
    _fill_blank_input_rows(ws, last_filled, len(headers))

def _report_has_external_data(path: Path) -> bool:
    """Identify Excel connections that a workbook round trip cannot retain."""
    with ZipFile(path) as archive:
        for part in archive.namelist():
            name = part.lower()
            if name == "xl/connections.xml" or name.startswith("xl/querytables/"):
                return True
            if name.startswith("xl/tables/") and name.endswith(".xml"):
                if ElementTree.fromstring(archive.read(part)).get("tableType") == "queryTable":
                    return True
    return False


def _append_to_external_report(source: Path, destination: Path, rows: list[dict], run_id: str | None = None):
    """Patch only the report sheet in the original Excel package."""
    with ZipFile(source) as original:
        book = ElementTree.fromstring(original.read("xl/workbook.xml"))
        sheet = book.find(f".//{{{_SHEET_XML}}}sheet[@name='持ち込み']")
        if sheet is None:
            raise ValueError("外部データ接続付きの報告書に「持ち込み」シートがありません。")
        rel_id = sheet.get(f"{{{_DOCUMENT_REL}}}id")
        rels = ElementTree.fromstring(original.read("xl/_rels/workbook.xml.rels"))
        target = next(rel.attrib["Target"] for rel in rels if rel.get("Id") == rel_id)
        part = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join("xl", target))

        doc = minidom.parseString(original.read(part))
        root = doc.documentElement
        data = root.getElementsByTagNameNS(_SHEET_XML, "sheetData")[0]
        existing_rows = {int(row.getAttribute("r")): row for row in data.getElementsByTagNameNS(_SHEET_XML, "row")}
        last_data_row = max(
            (index for index, row in existing_rows.items() if any(
                row.getElementsByTagNameNS(_SHEET_XML, tag) for tag in ("v", "is", "f")
            )),
            default=0,
        )
        if not last_data_row:
            raise ValueError("外部データ接続付きの報告書の「持ち込み」シートに見出しがありません。")
        first_row, end_row = last_data_row + 1, last_data_row + len(rows)
        if end_row > 1_048_576:
            raise ValueError("報告用リストがExcelの行数上限を超えます。")
        for tag in ("mergeCell", "autoFilter"):
            for item in root.getElementsByTagNameNS(_SHEET_XML, tag):
                left, top, _, bottom = range_boundaries(item.getAttribute("ref"))
                if left <= 14 and top <= end_row and bottom >= first_row:
                    raise ValueError("報告書の追記先が結合セルまたはフィルター範囲と重なっています。")
        if root.getElementsByTagNameNS(_SHEET_XML, "tablePart"):
            raise ValueError("外部データ接続付きの報告書では「持ち込み」シートに直接設定されたテーブルに追記できません。")

        def element(tag):
            return doc.createElementNS(_SHEET_XML, f"{root.prefix}:{tag}" if root.prefix else tag)

        formats = root.getElementsByTagNameNS(_SHEET_XML, "sheetFormatPr")
        if formats:
            sheet_format = formats[0]
        else:
            sheet_format = element("sheetFormatPr")
            columns = root.getElementsByTagNameNS(_SHEET_XML, "cols")
            root.insertBefore(sheet_format, columns[0] if columns else data)
        sheet_format.setAttribute("defaultRowHeight", "31.5")
        sheet_format.setAttribute("customHeight", "1")

        styles = {
            re.sub(r"\d+$", "", cell.getAttribute("r")): cell.getAttribute("s")
            for cell in existing_rows[last_data_row].getElementsByTagNameNS(_SHEET_XML, "c")
        } if last_data_row > 1 else {}
        following_rows = iter(sorted(i for i in existing_rows if i >= first_row))
        following = next(following_rows, None)
        for index, values in enumerate(rows, start=first_row):
            row = existing_rows.get(index)
            if row is None:
                row = element("row")
                row.setAttribute("r", str(index))
                data.insertBefore(row, existing_rows[following] if following is not None else None)
            else:
                following = next(following_rows, None)

            existing_cells = {
                cell.getAttribute("r"): cell for cell in row.getElementsByTagNameNS(_SHEET_XML, "c")
            }
            last_col = _REPORT_RUN_COL if run_id else 14
            for col in range(1, last_col + 1):
                letter = get_column_letter(col)
                ref = f"{letter}{index}"
                cell = existing_cells.pop(ref, None)
                if cell is None:
                    cell = element("c")
                    cell.setAttribute("r", ref)
                    if styles.get(letter):
                        cell.setAttribute("s", styles[letter])
                else:
                    row.removeChild(cell)
                    if cell.hasAttribute("t"):
                        cell.removeAttribute("t")
                if col == _REPORT_RUN_COL:
                    value = run_id or ""
                elif col <= len(_REPORT_KEYS):
                    value = values[_REPORT_KEYS[col - 1]]
                else:
                    value = ""
                if value != "":
                    if col == 8:
                        child = element("v")
                        child.appendChild(doc.createTextNode(str(value)))
                    else:
                        cell.setAttribute("t", "inlineStr")
                        child = element("is")
                        text = element("t")
                        text.setAttribute("xml:space", "preserve")
                        text.appendChild(doc.createTextNode(str(value)))
                        child.appendChild(text)
                    cell.appendChild(child)
                row.insertBefore(cell, next(iter(existing_cells.values()), None))
            row.setAttribute("ht", str(_DATA_ROW_HEIGHT))
            row.setAttribute("customHeight", "1")
            existing_rows[index] = row

        # 追記後の最終データ行の下に、書式だけの空行を現在ページ末尾まで入れる（値は付けない）
        last_filled = last_data_row + len(rows)
        styles = {
            re.sub(r"\d+$", "", cell.getAttribute("r")): cell.getAttribute("s")
            for cell in existing_rows.get(last_filled, existing_rows.get(last_data_row, element("row"))).getElementsByTagNameNS(_SHEET_XML, "c")
        } if last_filled > 1 else styles
        end_format = _blank_format_end_row(last_filled, 15)  # A4横・報告用リスト既定余白
        following_rows = iter(sorted(i for i in existing_rows if i >= last_filled + 1))
        following = next(following_rows, None)
        for index in range(last_filled + 1, end_format + 1):
            row = existing_rows.get(index)
            if row is None:
                row = element("row")
                row.setAttribute("r", str(index))
                data.insertBefore(row, existing_rows[following] if following is not None else None)
            else:
                following = next(following_rows, None)
            row.setAttribute("ht", str(_DATA_ROW_HEIGHT))
            row.setAttribute("customHeight", "1")
            existing_cells = {
                cell.getAttribute("r"): cell for cell in row.getElementsByTagNameNS(_SHEET_XML, "c")
            }
            for col in range(1, 15):
                letter = get_column_letter(col)
                ref = f"{letter}{index}"
                cell = existing_cells.pop(ref, None)
                if cell is None:
                    cell = element("c")
                    cell.setAttribute("r", ref)
                else:
                    row.removeChild(cell)
                    for child in list(cell.childNodes):
                        cell.removeChild(child)
                    if cell.hasAttribute("t"):
                        cell.removeAttribute("t")
                if styles.get(letter):
                    cell.setAttribute("s", styles[letter])
                row.insertBefore(cell, next(iter(existing_cells.values()), None))
            existing_rows[index] = row
        end_row = max(end_row, end_format)

        if run_id:
            cols_nodes = root.getElementsByTagNameNS(_SHEET_XML, "cols")
            cols = cols_nodes[0] if cols_nodes else element("cols")
            if not cols_nodes:
                root.insertBefore(cols, data)
            col = element("col")
            col.setAttribute("min", str(_REPORT_RUN_COL))
            col.setAttribute("max", str(_REPORT_RUN_COL))
            col.setAttribute("width", "0")
            col.setAttribute("hidden", "1")
            col.setAttribute("customWidth", "1")
            cols.appendChild(col)
        dimensions = root.getElementsByTagNameNS(_SHEET_XML, "dimension")
        if dimensions:
            _, top, right, bottom = range_boundaries(dimensions[0].getAttribute("ref"))
            width = max(_REPORT_RUN_COL if run_id else 14, right)
            dimensions[0].setAttribute("ref", f"A{min(top, first_row)}:{get_column_letter(width)}{max(bottom, end_row)}")
        patched = doc.toxml(encoding="utf-8")
        ElementTree.fromstring(patched)
        with ZipFile(destination, "w") as output:
            for entry in original.infolist():
                output.writestr(entry, patched if entry.filename == part else original.read(entry))


def _report_file_name(now: datetime, custom_filename: str | None) -> str:
    if custom_filename and str(custom_filename).strip():
        return _sanitize_custom_filename(str(custom_filename), "報告用リスト保存名")
    return get_default_report_filename(now)


def _save_report_workbook(now: datetime, rows: list[dict], custom_filename: str | None = None, run_id: str | None = None) -> tuple[Path | None, dict]:
    with _REPORT_SAVE_LOCK:
        return _save_report_workbook_locked(now, rows, custom_filename, run_id)


def _save_report_workbook_locked(now: datetime, rows: list[dict], custom_filename: str | None, run_id: str | None = None) -> tuple[Path | None, dict]:
    r"""報告用リスト (報告用リスト\報告用YYMMDD.xlsx) の「持ち込み」シートに追記保存"""
    carry_rows = [r for r in rows if r["stock"] == "b"]

    if not carry_rows:
        return None, {"carry": 0, "factory": 0}

    carry_rows.sort(key=lambda x: (x["customer"], x["name"]))

    report_dir = get_report_base_dir()
    report_dir.mkdir(parents=True, exist_ok=True)

    file_name = _report_file_name(now, custom_filename)
    out_path = report_dir / file_name

    if out_path.exists() and _report_has_external_data(out_path):
        temp_path = None
        before = out_path.stat()
        try:
            with NamedTemporaryFile(dir=report_dir, suffix=".xlsx", delete=False) as temp:
                temp_path = Path(temp.name)
            _append_to_external_report(out_path, temp_path, carry_rows, run_id)
            after = out_path.stat()
            if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                raise OSError("報告用リストが編集中に更新されました。再度仕分けを実行してください。")
            os.replace(temp_path, out_path)
        except PermissionError as exc:
            raise OSError(f"報告用リスト（{file_name}）が他のPCで開かれているため保存できません。閉じてから再実行してください。") from exc
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
        return out_path, {"carry": len(carry_rows), "factory": 0}

    before_stat = out_path.stat() if out_path.exists() else None
    if before_stat is not None:
        wb = openpyxl.load_workbook(str(out_path))
    else:
        wb = openpyxl.Workbook()
        ws_carry = wb.active
        ws_carry.title = "持ち込み"
        wb.create_sheet(title="倉庫")

    # 持ち込みシート
    if "持ち込み" not in wb.sheetnames:
        ws_carry = wb.create_sheet(title="持ち込み", index=0)
    else:
        ws_carry = wb["持ち込み"]
    _append_rows_to_report_sheet(ws_carry, carry_rows, "持ち込みリスト", now, out_path.name, run_id)

    if "工場" not in wb.sheetnames:
        wb.create_sheet(title="工場", index=wb.index(ws_carry) + 1)
    ws_factory = wb["工場"]
    if not any(value is not None for row in ws_factory.values for value in row):
        _apply_sheet_styling(ws_factory, [], "工場", now, out_path.name,
                             include_warehouse_column=False)

    # 倉庫シートがなければ枠だけ作成
    if "倉庫" not in wb.sheetnames:
        ws_ware = wb.create_sheet(title="倉庫")
        _append_rows_to_report_sheet(ws_ware, [], "倉庫", now, out_path.name)

    # 開いた時に「持ち込み」シートが最初に画面に出るようアクティブ設定
    if "持ち込み" in wb.sheetnames:
        target_ws = wb["持ち込み"]
        wb.active = target_ws
        for s in wb.worksheets:
            s.sheet_view.tabSelected = (s == target_ws)

    temp_path = None
    try:
        with NamedTemporaryFile(dir=report_dir, suffix=".xlsx", delete=False) as temp:
            temp_path = Path(temp.name)
        wb.save(temp_path)
        if before_stat is not None and out_path.exists():
            after_stat = out_path.stat()
            if (before_stat.st_size, before_stat.st_mtime_ns) != (after_stat.st_size, after_stat.st_mtime_ns):
                raise OSError("報告用リストが編集中に更新されました。再度仕分けを実行してください。")
        os.replace(temp_path, out_path)
    except PermissionError as exc:
        raise OSError(f"報告用リスト（{file_name}）が他のPCで開かれているため保存できません。閉じてから再実行してください。") from exc
    finally:
        wb.close()
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)

    return out_path, {
        "carry": len(carry_rows),
        "factory": 0
    }

def _processed_destination(day: date) -> Path:
    month_folder_name = f"{day.year}.{day.month}月"
    day_folder_name = day.isoformat().replace("-", "")
    return get_processed_base_dir() / month_folder_name / day_folder_name


def _file_stamp(path: Path) -> list[int]:
    info = path.stat()
    return [info.st_size, info.st_mtime_ns]


def _planned_moves(now, files, destination):
    reserved = set()
    moves = []
    for source in files:
        name = source.name
        suffix_number = 0
        while name.casefold() in reserved or (destination / name).exists():
            suffix_number += 1
            serial = f"_{suffix_number}" if suffix_number > 1 else ""
            name = f"{source.stem}_{now:%H%M%S}{serial}{source.suffix}"
        reserved.add(name.casefold())
        moves.append({"source": source.name, "destination": name, "stamp": _file_stamp(source)})
    return moves


def _save_move_journal(path, journal):
    temp_path = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as temp:
            temp_path = Path(temp.name)
            json.dump(journal, temp, ensure_ascii=False)
            temp.flush()
            os.fsync(temp.fileno())
        os.replace(temp_path, path)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def _finish_saved_sort(path, journal, addresses=None):
    result = journal["result"]
    destination = _processed_destination(date.fromisoformat(result["processed_date"]))
    archived = []
    updated_left = 0
    missing = 0
    specific = (ERR_MOVE_BUSY, ERR_MOVE_TARGET_EXISTS, ERR_MOVE_MISSING)
    try:
        if journal["moves"]:
            destination.mkdir(parents=True, exist_ok=True)
        for entry in journal["moves"]:
            if any(Path(entry[key]).name != entry[key] or entry[key] in ("", ".", "..") for key in ("source", "destination")):
                raise ValueError("移動記録のファイル名が不正です。")
            source = get_processing_dir() / entry["source"]
            target = destination / entry["destination"]
            if source.exists():
                if _file_stamp(source) != entry["stamp"]:
                    # 仕分け後に更新された指示書は移動せず、処理中に残して次回の仕分けで取り込む。
                    updated_left += 1
                    continue
                if target.exists():
                    raise OSError(ERR_MOVE_TARGET_EXISTS)
                try:
                    source.rename(target)
                except PermissionError as exc:
                    raise OSError(ERR_MOVE_BUSY) from exc
            elif target.is_file():
                # 移動後に更新・保存されていても、移動先に同名ファイルがあれば移動済みとして扱う。
                pass
            else:
                # 移動元にも移動先にも無い（移動後に別の場所へ移された・削除された等）。
                # ほかの移動を止めないよう数えだけして飛ばす。
                missing += 1
                continue
            archived.append((entry["source"], target))
    except OSError as exc:
        if str(exc) in specific:
            raise
        if isinstance(exc, PermissionError):
            raise OSError(ERR_MOVE_BUSY) from exc
        raise OSError(ERR_MOVE_RESUME) from exc
    resumed = addresses is None
    if resumed:
        addresses = []
        for original_name, target in archived:
            address = _extract_address_from_workbook(target)
            if address:
                addresses.append({**address, "source_file": original_name})
    path.unlink()
    result["moved_count"] = len(archived)
    result["remaining_count"] = len(get_pending_files())
    result["updated_left_count"] = updated_left
    result["missing_count"] = missing
    result["addresses"] = addresses
    result["resumed_move"] = resumed
    if resumed:
        result["message"] = "前回保存した指示書の移動を完了しました。新しい指示書は取込画面を開き直して仕分けしてください。"
    return result

def execute_sort(custom_ishikari_file: str | None = None, custom_report_file: str | None = None, *, processed_date: str | None = None, customer_readings=None, route_rank=None, barcode_loader=None, barcode_marker=None) -> dict:
    """仕分け実行メインロジック。
    barcode_loader() -> (ids, [(保存名, 明細), ...]) で統合待ちのバーコード明細を読み、指示書と一緒に仕分ける。
    成功したら barcode_marker(ids, 石狩倉庫ブック名) で統合済みにする（失敗時は呼ばないので統合待ちのまま）。
    読込から記録までを仕分けロックの中で行い、二重に統合しない。"""
    with _SORT_LOCK:
        try:
            result = _execute_sort(custom_ishikari_file, custom_report_file, processed_date, customer_readings, route_rank, barcode_loader)
        except Exception:
            _write_sort_audit(_audit_entry(
                status="error", pending_files=0, processed_files=0, skipped_files=0,
                rows_total=0, ref_repairs_count=0, sheet_fallback_count=0, error_kinds={},
            ))
            raise
        audit = result.pop("_audit", None)
        if audit:
            _write_sort_audit(audit)
        ids = result.get("barcode_batch_ids") or []
        if result.get("success") and ids and barcode_marker:
            barcode_marker(ids, result.get("ishikari_file") or "")
        return result


def _prepare_execute_sort(custom_ishikari_file, custom_report_file, processed_date, barcode_loader):
    """保存や移動の前まで。ここが一時的に失敗しても、まだ追記も移動記録も書いていない。"""
    journal_path = get_base_dir() / ".instruction-desk-pending-sort.json"
    if journal_path.exists():
        try:
            journal = json.loads(journal_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            journal = None
        if journal is not None:
            return {"action": "resume", "journal_path": journal_path, "journal": journal}

    now = _default_sort_date(datetime.now(timezone(timedelta(hours=9))))
    move_date = now.date()
    if processed_date not in (None, ""):
        try:
            move_date = date.fromisoformat(processed_date)
            if move_date.isoformat() != processed_date:
                raise ValueError
        except (TypeError, ValueError):
            raise ValueError("処理済みフォルダの日付を確認してください。") from None
    if custom_ishikari_file and custom_ishikari_file.strip():
        _sanitize_custom_filename(custom_ishikari_file, "石狩倉庫ブック保存名")
    if custom_report_file and custom_report_file.strip():
        _sanitize_custom_filename(custom_report_file, "報告用リスト保存名")
    pending_files = get_pending_files()
    barcode_ids, barcode_rows, barcode_count = [], [], 0
    if barcode_loader:
        barcode_ids, batches = barcode_loader()
        for title, rows in batches:
            barcode_count += len(rows)
            barcode_rows.extend(barcode_sort_rows(rows, f"バーコード:{title}"))
    if not pending_files and not barcode_rows:
        return {
            "action": "empty",
            "result": {
                "success": False,
                "message": "【処理中・・・】に対象ファイルがありません。",
                "ishikari_file": None,
                "ishikari_counts": {"ishikari": 0, "factory": 0, "carry": 0},
                "report_file": None,
                "report_counts": {"carry": 0, "factory": 0},
                "moved_count": 0,
                "skipped_count": 0,
            },
        }

    error_kinds = {}
    readable = []
    skipped_count = 0
    ref_repairs = []
    sheet_fallback_count = 0
    pre_stamps = {}
    for source in pending_files:
        try:
            pre_stamps[source.name] = _file_stamp(source)
        except FileNotFoundError as exc:
            raise OSError(ERR_FILES_MOVED) from exc
        except PermissionError:
            error_kinds["locked"] = error_kinds.get("locked", 0) + 1
            skipped_count += 1
            continue
        except OSError:
            error_kinds["unreadable"] = error_kinds.get("unreadable", 0) + 1
            skipped_count += 1
            continue
        file_stats = {}
        try:
            rows = _extract_rows_from_workbook(source, strict=True, repairs=ref_repairs, stats=file_stats)
        except FileNotFoundError as exc:
            raise OSError(ERR_READ_INTERRUPTED) from exc
        except _SortFileSkip as skip:
            kind = skip.kind if skip.kind in _AUDIT_KIND_KEYS else "other"
            error_kinds[kind] = error_kinds.get(kind, 0) + 1
            skipped_count += 1
            continue
        sheet_fallback_count += int(file_stats.get("sheet_fallback") or 0)
        readable.append((source, rows, _extract_address_from_workbook(source)))

    counts = {
        "pending_files": len(pending_files),
        "processed_files": len(readable),
        "skipped_count": skipped_count,
        "error_kinds": error_kinds,
        "sheet_fallback_count": sheet_fallback_count,
        "ref_repairs": ref_repairs,
    }
    if not readable and not barcode_rows:
        return {
            "action": "none",
            **counts,
            "result": {
                "success": False,
                "message": f"エラーのため {skipped_count}件は処理せず残しました。",
                "skipped_count": skipped_count,
                "processed_files": 0,
                "rows_total": 0,
                "sheet_fallback_count": sheet_fallback_count,
                "ishikari_file": None,
                "ishikari_counts": {"ishikari": 0, "factory": 0, "carry": 0},
                "report_file": None,
                "report_counts": {"carry": 0, "factory": 0},
                "moved_count": 0,
                "ref_repairs": [],
            },
        }

    files = [source for source, _rows, _addr in readable]
    dest_dir = _processed_destination(move_date)
    try:
        moves = _planned_moves(now, files, dest_dir) if files else []
    except FileNotFoundError as exc:
        raise OSError(ERR_READ_INTERRUPTED) from exc
    if files:
        try:
            changed = any(_file_stamp(source) != pre_stamps[source.name] for source in files)
        except FileNotFoundError as exc:
            raise OSError(ERR_READ_INTERRUPTED) from exc
        if changed or any(move["stamp"] != pre_stamps.get(move["source"]) for move in moves):
            raise OSError(ERR_SOURCE_UPDATED)
        for move in moves:
            move["stamp"] = list(pre_stamps[move["source"]])
    all_rows = []
    addresses = []
    for _source, rows, addr in readable:
        all_rows.extend(rows)
        if addr:
            addresses.append(addr)
    all_rows.extend(barcode_rows)
    return {
        "action": "ready",
        "journal_path": journal_path,
        "now": now,
        "move_date": move_date,
        "all_rows": all_rows,
        "addresses": addresses,
        "ref_repairs": ref_repairs,
        "dest_dir": dest_dir,
        "moves": moves,
        "barcode_ids": barcode_ids,
        "barcode_count": barcode_count,
        "rows_total": len(all_rows),
        **counts,
    }


def _report_has_run_id(path: Path, run_id: str) -> bool:
    """持ち込みシートの非表示列に、この実行IDの行があるか。"""
    if not run_id or not path.is_file():
        return False
    wb = openpyxl.load_workbook(path, read_only=True, data_only=False)
    try:
        if "持ち込み" not in wb.sheetnames:
            return False
        ws = wb["持ち込み"]
        for (value,) in ws.iter_rows(min_col=_REPORT_RUN_COL, max_col=_REPORT_RUN_COL, values_only=True):
            if value == run_id:
                return True
        return False
    finally:
        wb.close()


def _rows_for_resume_append(journal, barcode_loader):
    rows = []
    processing = get_processing_dir()
    for entry in journal.get("moves") or []:
        source = processing / entry["source"]
        if source.is_file():
            try:
                rows.extend(_extract_rows_from_workbook(source, strict=True))
            except _SortFileSkip:
                continue
    if barcode_loader:
        _ids, batches = barcode_loader()
        for title, batch_rows in batches:
            rows.extend(barcode_sort_rows(batch_rows, f"バーコード:{title}"))
    return rows


def _commit_report_append(journal_path, journal, rows):
    """追記予定の記録があるときだけ追記する。済み、または同じ実行IDの行が既にあるときは追記しない。"""
    if journal.get("report_append") != "planned":
        return
    run_id = journal.get("run_id") or ""
    name = journal.get("report_name") or ""
    out = get_report_base_dir() / name if name else None
    if out is not None and _report_has_run_id(out, run_id):
        carry = sum(1 for row in rows if row.get("stock") == "b")
        journal["result"]["report_file"] = out.name
        journal["result"]["report_path"] = str(out)
        journal["result"]["report_counts"] = {"carry": carry, "factory": 0}
    else:
        now = _default_sort_date(datetime.now(timezone(timedelta(hours=9))))
        report_path, report_counts = _save_report_workbook(
            now, rows, custom_filename=name or None, run_id=run_id or None,
        )
        journal["result"]["report_file"] = report_path.name if report_path else None
        journal["result"]["report_path"] = str(report_path) if report_path else None
        journal["result"]["report_counts"] = report_counts
        if report_path is not None and not journal.get("report_name"):
            journal["report_name"] = report_path.name
    journal["report_append"] = "done"
    _save_move_journal(journal_path, journal)


def _execute_sort(custom_ishikari_file, custom_report_file, processed_date, customer_readings=None, route_rank=None, barcode_loader=None):
    prepared = call_with_retry(lambda: _prepare_execute_sort(
        custom_ishikari_file, custom_report_file, processed_date, barcode_loader
    ))
    if prepared["action"] == "resume":
        journal = prepared["journal"]
        journal_path = prepared["journal_path"]
        if journal.get("report_append") == "planned":
            _commit_report_append(journal_path, journal, _rows_for_resume_append(journal, barcode_loader))
        # 前回Excel保存済みの再開。追記済みの記録はここでは追記しない。移動の途中再開も同じ。
        result = _finish_saved_sort(journal_path, journal)
        result.setdefault("success", True)
        result.setdefault("skipped_count", 0)
        result["_audit"] = _audit_entry(
            status="resume",
            pending_files=len(journal.get("moves") or []),
            processed_files=result.get("moved_count") or 0,
            skipped_files=0,
            rows_total=0,
            ref_repairs_count=0,
            sheet_fallback_count=0,
            error_kinds={},
        )
        return result
    if prepared["action"] == "empty":
        result = prepared["result"]
        result.setdefault("skipped_count", 0)
        result["_audit"] = _audit_entry(
            status="empty", pending_files=0, processed_files=0, skipped_files=0,
            rows_total=0, ref_repairs_count=0, sheet_fallback_count=0, error_kinds={},
        )
        return result
    if prepared["action"] == "none":
        result = prepared["result"]
        result["_audit"] = _audit_entry(
            status="error",
            pending_files=prepared["pending_files"],
            processed_files=0,
            skipped_files=prepared["skipped_count"],
            rows_total=0,
            ref_repairs_count=0,
            sheet_fallback_count=prepared["sheet_fallback_count"],
            error_kinds=prepared["error_kinds"],
        )
        return result

    journal_path = prepared["journal_path"]
    now = prepared["now"]
    move_date = prepared["move_date"]
    all_rows = prepared["all_rows"]
    addresses = prepared["addresses"]
    ref_repairs = prepared["ref_repairs"]
    dest_dir = prepared["dest_dir"]
    moves = prepared["moves"]
    barcode_ids = prepared["barcode_ids"]
    barcode_count = prepared["barcode_count"]

    # 1. 石狩倉庫ブック (ピッキングリスト\YYYYMMDD\YYYYMMDDNN.xlsx)
    ishikari_path, ishikari_counts = _save_ishikari_workbook(
        now, all_rows, custom_filename=custom_ishikari_file, customer_readings=customer_readings, route_rank=route_rank
    )

    # 2. 追記の前に実行IDと「予定」を記録し、追記後に「済み」へ更新する。
    # 予定のまま再実行したときは、報告用リストに同じ実行IDの行があれば追記しない。
    carry = any(row.get("stock") == "b" for row in all_rows)
    report_name = _report_file_name(now, custom_report_file) if carry else ""
    result = {
        "success": True,
        "message": "指示書の仕分けと保存が完了しました。",
        "ishikari_file": ishikari_path.name if ishikari_path else None,
        "ishikari_path": str(ishikari_path) if ishikari_path else None,
        "ishikari_counts": ishikari_counts,
        "report_file": report_name or None,
        "report_path": str(get_report_base_dir() / report_name) if report_name else None,
        "report_counts": {"carry": 0, "factory": 0},
        "processed_dir": str(dest_dir),
        "processed_date": move_date.isoformat(),
        "ref_repairs": ref_repairs,
        "skipped_count": prepared["skipped_count"],
        "processed_files": prepared["processed_files"],
        "rows_total": prepared["rows_total"],
        "sheet_fallback_count": prepared["sheet_fallback_count"],
        "barcode_batch_ids": barcode_ids,
        "barcode_lists": len(barcode_ids),
        "barcode_rows": barcode_count,
    }
    journal = {
        "moves": moves,
        "result": result,
        "run_id": uuid.uuid4().hex,
        "report_append": "planned",
        "report_name": report_name,
    }
    _save_move_journal(journal_path, journal)
    _commit_report_append(journal_path, journal, all_rows)
    finished = _finish_saved_sort(journal_path, journal, addresses)
    finished["_audit"] = _audit_entry(
        status="partial" if prepared["skipped_count"] else "ok",
        pending_files=prepared["pending_files"],
        processed_files=prepared["processed_files"],
        skipped_files=prepared["skipped_count"],
        rows_total=prepared["rows_total"],
        ref_repairs_count=len(ref_repairs),
        sheet_fallback_count=prepared["sheet_fallback_count"],
        error_kinds=prepared["error_kinds"],
    )
    return finished


_SELF_TEST_PATTERNS = ("normal", "ref", "skip", "all")


def _write_normal_instruction(path: Path) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "ピッキングリスト"
    headers = ["依頼者", "顧客名", "アイテム名", "メーカー", "品番", "サイズ", "新古", "数量", "備考", "備考", "在庫場所"]
    for col, value in enumerate(headers, start=1):
        ws.cell(1, col, value)
    values = ["ダミー依頼者", "ダミー顧客A", "ダミー商品1", "ダミーメーカー", "N-1", "L", "新", 2, "", "", "0"]
    for col, value in enumerate(values, start=1):
        ws.cell(2, col, value)
    wb.save(path)
    wb.close()


def _write_ref_instruction(path: Path) -> None:
    """先頭シート名は指示書ではない。明細は22行目を超える。"""
    wb = openpyxl.Workbook()
    src = wb.active
    src.title = "原本"
    src["A2"] = "顧客名"
    src["B2"] = "ダミー顧客A"
    src["C2"] = "ダミー支店"
    src["A3"] = "依頼者"
    src["B3"] = "ダミー依頼者"
    for col, value in enumerate(["数量", "メーカー", "品番", "サイズ", "新古", "アイテム名", "備考", "備考", "在庫場所"], start=1):
        src.cell(10, col, value)
    for index in range(1, 21):
        excel_row = 10 + index
        src.cell(excel_row, 1, 1)
        src.cell(excel_row, 2, "ダミーメーカー")
        src.cell(excel_row, 3, f"D-{index:02d}")
        src.cell(excel_row, 4, "L")
        src.cell(excel_row, 5, "新")
        src.cell(excel_row, 6, f"ダミー商品{index:02d}")
        src.cell(excel_row, 7, "元備考")
        src.cell(excel_row, 8, "元備考2")
        src.cell(excel_row, 9, "0")
    pick = wb.create_sheet("ピッキングリスト")
    for col, value in enumerate(["依頼者", "顧客名", "アイテム名", "メーカー", "品番", "サイズ", "新古", "数量", "備考", "備考", "在庫場所"], start=1):
        pick.cell(1, col, value)
    for index in range(1, 21):
        excel_row = 1 + index
        pick.cell(excel_row, 1, "#REF!" if index == 1 else "ダミー依頼者")
        pick.cell(excel_row, 2, "#REF!" if index == 1 else "ダミー顧客A")
        pick.cell(excel_row, 3, "#REF!" if index in (1, 20) else f"ダミー商品{index:02d}")
        pick.cell(excel_row, 4, "ダミーメーカー")
        pick.cell(excel_row, 5, f"D-{index:02d}")
        pick.cell(excel_row, 6, "L")
        pick.cell(excel_row, 7, "新")
        pick.cell(excel_row, 8, "#REF!" if index == 20 else 1)
        pick.cell(excel_row, 9, "票備考")
        pick.cell(excel_row, 10, "票備考2")
        pick.cell(excel_row, 11, "0")
    wb.save(path)
    wb.close()


def _write_fallback_instruction(path: Path) -> None:
    """ピッキングリストの明細は #REF! だけ。空の指示書より先の先頭シートから取る。"""
    wb = openpyxl.Workbook()
    src = wb.active
    src.title = "原本"
    src["A1"] = "顧客名"
    src["B1"] = "ダミー顧客A"
    src["A2"] = "依頼者"
    src["B2"] = "ダミー依頼者"
    for col, value in enumerate(["アイテム名", "数量", "在庫場所", "メーカー", "品番", "サイズ", "新古"], start=1):
        src.cell(6, col, value)
    src["A7"] = "ダミー商品1"
    src["B7"] = 3
    src["C7"] = "b"
    src["D7"] = "ダミーメーカー"
    src["E7"] = "FB-1"
    src["F7"] = "M"
    src["G7"] = "新"
    src["A25"] = "ダミー商品2"
    src["B25"] = 4
    src["C25"] = "0"
    src["D25"] = "ダミーメーカー"
    src["E25"] = "FB-2"
    src["F25"] = "L"
    src["G25"] = "古"
    blank = wb.create_sheet("指示書")
    blank["A1"] = "メモ"
    pick = wb.create_sheet("ピッキングリスト")
    for col, value in enumerate(["依頼者", "顧客名", "アイテム名", "メーカー", "品番", "サイズ", "新古", "数量", "備考", "備考", "在庫場所"], start=1):
        pick.cell(1, col, value)
    for col in range(1, 12):
        pick.cell(2, col, "#REF!")
    wb.save(path)
    wb.close()


def _write_unreadable_instruction(path: Path) -> None:
    path.write_bytes(b"not a workbook")


def _write_self_test_files(base: Path, pattern: str) -> None:
    processing = base / "【処理中・・・】"
    processing.mkdir(parents=True, exist_ok=True)
    if pattern in ("normal", "skip", "all"):
        _write_normal_instruction(processing / "a-normal.xlsx")
    if pattern in ("ref", "all"):
        _write_ref_instruction(processing / "b-ref.xlsx")
    if pattern == "all":
        _write_fallback_instruction(processing / "c-fallback.xlsx")
    if pattern in ("skip", "all"):
        _write_unreadable_instruction(processing / "d-unreadable.xlsx")


def _self_test_unmoved_ok(base: Path, skipped_count: int) -> bool:
    processing = base / "【処理中・・・】"
    remaining = [
        path for path in processing.iterdir()
        if path.is_file() and not path.name.startswith("~$") and not path.name.startswith(".")
    ]
    if len(remaining) != skipped_count:
        return False
    processed = base / "処理済み"
    if not processed.exists():
        return True
    for path in remaining:
        for found in processed.rglob(path.name):
            if found.is_file():
                return False
    return True


def _self_test_passed(pattern: str, summary: dict, result: dict) -> bool:
    if not result.get("success") or not summary["unmoved_ok"]:
        return False
    if pattern == "normal":
        return (
            summary["processed_files"] == 1 and summary["rows_total"] >= 1
            and summary["skipped_count"] == 0 and summary["ref_repairs_count"] == 0
            and summary["sheet_fallback_count"] == 0
        )
    if pattern == "ref":
        return (
            summary["processed_files"] == 1 and summary["rows_total"] == 20
            and summary["ref_repairs_count"] >= 1 and summary["sheet_fallback_count"] == 0
            and summary["skipped_count"] == 0
        )
    if pattern == "skip":
        return summary["processed_files"] == 1 and summary["skipped_count"] == 1 and summary["rows_total"] >= 1
    if pattern == "all":
        return (
            summary["processed_files"] == 3 and summary["skipped_count"] == 1
            and summary["ref_repairs_count"] >= 1 and summary["sheet_fallback_count"] >= 1
            and summary["rows_total"] >= 23
        )
    return False


def _summarize_self_test(pattern: str, base: Path, result: dict) -> dict:
    skipped = int(result.get("skipped_count") or 0)
    summary = {
        "ok": False,
        "processed_files": int(result.get("processed_files") or 0),
        "rows_total": int(result.get("rows_total") or 0),
        "ref_repairs_count": len(result.get("ref_repairs") or []),
        "sheet_fallback_count": int(result.get("sheet_fallback_count") or 0),
        "skipped_count": skipped,
        "unmoved_ok": _self_test_unmoved_ok(base, skipped),
    }
    summary["ok"] = _self_test_passed(pattern, summary, result)
    return summary


def run_self_test(pattern: str) -> dict:
    """架空データだけで仕分ける。本番フォルダと裏ログには書かない。一時ディレクトリは終了時に消える。"""
    if pattern not in _SELF_TEST_PATTERNS:
        raise ValueError("テストの種類を確認してください。")
    with _SORT_LOCK:
        with TemporaryDirectory(prefix="picking-self-test-") as tmp:
            base = Path(tmp)
            token = _BASE_OVERRIDE.set(base)
            try:
                _write_self_test_files(base, pattern)
                result = _execute_sort(None, None, "2026-12-18", None, None, None)
                return _summarize_self_test(pattern, base, result)
            finally:
                _BASE_OVERRIDE.reset(token)

