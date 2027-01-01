"""旧契約マスタ＋顧客マスタから着用者を取り込む。個体バーコード・貸与は対象外。"""
from __future__ import annotations

import base64
import copy
import csv
import difflib
import hashlib
import io
import re
import sqlite3
import sys
import unicodedata
import uuid
from collections import Counter
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

import department_excel as excel
import site_name_key
import web_request_organizations as orgs
from auth import is_primary_owner
from rental_management import service as rental

MAX_BYTES = 8_000_000
# 識別コード＋商品マスタ＋旧契約マスタ（各8MB）を Base64 で載せた JSON 一式。
MAX_REQUEST_BYTES = 34_000_000
MAX_ROWS = 20_000
CONTRACT_SHEET = 'dbo_M_契約マスタ'
CUSTOMER_SHEET = 'dbo_M_顧客マスタ'
EXTERNAL_PREFIX = 'oldkid:'
REQUIRED_HEADERS = ('KID', '顧客コード', '個人コード', '個人名')
OPTIONAL_HEADERS = (
    '契約区分', '部署名', 'セットコード', 'データ作成日', 'データ更新日',
    'レンタル開始日', 'レンタル終了日', 'ネームラベル出力名', '退社フラグ',
    '特記事項', '移動先', '削除フラグ',
)
CUSTOMER_REQUIRED = ('顧客コード', '顧客名')
CUSTOMER_OPTIONAL = ('削除フラグ', '請求先コード')
SERVICE_MAP = {
    'P': ('レンタル',),
    'R': ('リース',),
    'O': ('CL', 'クリーニングのみ'),
}
DELETED = frozenset({'1', 'true', '削除'})
COLOR_RE = re.compile(r'(バーコード|ネーム)\s*[:：]\s*(\S+)')
LEADING_CODE = re.compile(r'^([A-Za-z0-9-]+)')
INVISIBLE = re.compile('[\ufeff\u200b-\u200d\u2060\xa0]')


def can_import(user, view_as=None):
    return bool(user) and is_primary_owner(user) and not view_as


def file_hash(blob):
    return hashlib.sha256(blob).hexdigest()


def _decode_csv(blob):
    for enc in ('utf-8-sig', 'cp932'):
        try:
            return blob.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValueError('CSVを読み取れませんでした。文字コード（UTF-8・Shift_JIS）を確認してください。')


def upload_text_limit(max_bytes):
    return (int(max_bytes) * 4 // 3) + 8


def decode_capped_upload(raw, max_bytes, label):
    """Base64 の1ファイル。上限超過は容量、それ以外の失敗は形式として分ける。"""
    limit = int(max_bytes)
    text_limit = upload_text_limit(limit)
    mb = limit // 1_000_000
    if not isinstance(raw, str):
        raise ValueError('%sを読み取れませんでした。形式を確認してください。' % label)
    if len(raw) > text_limit:
        raise ValueError('%sは%dMB以下のファイルを選んでください。' % (label, mb))
    try:
        blob = base64.b64decode(raw, validate=True)
    except Exception as error:
        raise ValueError('%sを読み取れませんでした。形式を確認してください。' % label) from error
    if len(blob) > limit:
        raise ValueError('%sは%dMB以下のファイルを選んでください。' % (label, mb))
    return blob


def decode_upload(raw, filename='', *, max_bytes=None, size_label=None):
    if max_bytes is None:
        try:
            if not isinstance(raw, str) or len(raw) > 11_000_000:
                raise ValueError()
            blob = base64.b64decode(raw, validate=True)
            if len(blob) > MAX_BYTES:
                raise ValueError()
        except Exception as error:
            raise ValueError('ファイルを読み取れませんでした。形式・容量（8MB以下）を確認してください。') from error
    else:
        blob = decode_capped_upload(raw, max_bytes, size_label or 'ファイル')
    name = str(filename or '').lower()
    if blob[:2] == b'PK':
        kind = 'xlsx'
    elif name.endswith('.csv') or (not name.endswith('.xlsx') and b',' in blob[:200]):
        kind = 'csv'
    else:
        raise ValueError('Excel（.xlsx）またはCSVを選んでください。')
    return blob, kind


def cell_text(value):
    if value is None:
        return ''
    if isinstance(value, bool):
        return '1' if value else '0'
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, datetime):
        return value.replace(microsecond=0).isoformat(sep='T')
    if isinstance(value, date):
        return value.isoformat()
    return excel.normalized(value)


def as_day(value, label):
    if value in (None, ''):
        return ''
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (int, float)):
        try:
            return (datetime(1899, 12, 30) + timedelta(days=float(value))).date().isoformat()
        except (OverflowError, ValueError) as error:
            raise ValueError(label + 'は正しい日付を入力してください。') from error
    text = cell_text(value)
    if not text:
        return ''
    if text.endswith('.0') and text[:-2].isdigit():
        try:
            return (datetime(1899, 12, 30) + timedelta(days=float(text))).date().isoformat()
        except (OverflowError, ValueError):
            pass
    m = re.match(r'^(\d{4})[/-](\d{1,2})[/-](\d{1,2})', text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError as error:
            raise ValueError(label + 'は正しい日付を入力してください。') from error
    try:
        return rental.day(text[:10] if len(text) >= 10 and text[4] == '-' else text, label)
    except ValueError as error:
        raise ValueError(label + 'は正しい日付を入力してください。') from error


def as_stamp(value, label, fallback):
    if value in (None, ''):
        return fallback
    if isinstance(value, datetime):
        return value.replace(microsecond=0).isoformat(sep='T')
    if isinstance(value, date):
        return datetime.combine(value, datetime.min.time()).isoformat(sep='T')
    if isinstance(value, (int, float)):
        try:
            return (datetime(1899, 12, 30) + timedelta(days=float(value))).replace(microsecond=0).isoformat(sep='T')
        except (OverflowError, ValueError) as error:
            raise ValueError(label + 'を確認してください。') from error
    text = cell_text(value)
    if not text:
        return fallback
    text = text.replace(' ', 'T', 1) if 'T' not in text and ' ' in text else text
    if len(text) == 10 and text[4] == '-':
        text = text + 'T00:00:00'
    return rental._import_stamp(text[:40], label, fallback)


def parse_left_flag(value):
    text = cell_text(value)
    if text.endswith('.0') and text[:-2].replace('-', '', 1).isdigit():
        text = text[:-2]
    if text in ('', '0') or text.casefold() in ('false', 'no', '在籍'):
        return False
    try:
        if float(text) != 0:
            return True
        return False
    except ValueError:
        pass
    if text.casefold() in ('1', 'true', 'yes', '退職', '退社'):
        return True
    raise ValueError('退社フラグの値を確認してください。')


def is_deleted(value):
    return cell_text(value).casefold() in DELETED


def normalize_identity(value):
    text = unicodedata.normalize('NFKC', str(value or ''))
    text = INVISIBLE.sub('', text)
    return text.strip()


def _compact_identity(value):
    return ''.join(normalize_identity(value).split())


def employee_from_personal(personal, name=''):
    """個人コードと個人名から管理番号を取り出す。空文字は管理番号なし（エラーではない）。"""
    code = normalize_identity(personal)
    person = normalize_identity(name)
    code_cmp = _compact_identity(code)
    person_cmp = _compact_identity(person)
    if not code_cmp:
        return ''
    if person_cmp and code_cmp == person_cmp:
        return ''
    if person_cmp and code_cmp.endswith(person_cmp):
        prefix = code_cmp[:-len(person_cmp)].strip()
        if len(prefix) > 80:
            raise ValueError('管理番号が長すぎます')
        return prefix
    m = LEADING_CODE.match(code)
    if m:
        emp = m.group(1)
        if len(emp) > 80:
            raise ValueError('管理番号が長すぎます')
        return emp
    return ''


def _employee_code_mode(value):
    """管理番号の扱い。未指定は従来どおり個人コードから取り出す。"""
    mode = value or 'auto'
    if mode not in ('auto', 'none'):
        raise ValueError('管理番号の扱いを確認してください。')
    return mode


def _row_employee_code(personal, name, mode):
    """行の管理番号。none のときは抽出せず空欄にする。"""
    if mode == 'none':
        return ''
    return employee_from_personal(personal, name)


def split_notes(raw):
    text = excel.normalized(raw)
    flags = dict(staff_code=False, barcode_color=False, name_color=False, notes=False)
    if not text:
        return dict(staff_code='', barcode_color='', name_color='', notes='', flags=flags)
    compact = unicodedata.normalize('NFKC', text).strip()
    if compact.isdigit():
        flags['staff_code'] = True
        return dict(staff_code=compact, barcode_color='', name_color='', notes='', flags=flags)
    barcode_color = name_color = ''
    for match in COLOR_RE.finditer(text):
        if match.group(1) == 'バーコード':
            barcode_color = match.group(2)[:40]
            flags['barcode_color'] = True
        else:
            name_color = match.group(2)[:40]
            flags['name_color'] = True
    notes = COLOR_RE.sub(' ', text)
    notes = excel.normalized(notes)
    if notes:
        flags['notes'] = True
    return dict(staff_code='', barcode_color=barcode_color, name_color=name_color, notes=notes, flags=flags)


def _header_map(values, aliases=None):
    """見出しを列番号へ。同じ名前は左の列を使う。

    aliases は別名→正規名。正規名の列が既にあるときはそちらを優先し、
    無いときだけ別名の列を正規名として足す。aliases が空なら従来どおり。
    """
    mapping = {}
    for idx, value in enumerate(values):
        key = excel.normalized(value)
        if key and key not in mapping:
            mapping[key] = idx
    if not aliases:
        return mapping
    for alias, canonical in aliases.items():
        alias_key = excel.normalized(alias)
        canonical_key = excel.normalized(canonical)
        if canonical_key and alias_key and canonical_key not in mapping and alias_key in mapping:
            mapping[canonical_key] = mapping[alias_key]
    return mapping


def _row_cells(values, header, keys):
    cells = {}
    for key in keys:
        idx = header.get(key)
        cells[key] = values[idx] if idx is not None and idx < len(values) else ''
    return cells


def _xlsx_table(blob, required, optional, preferred_sheet, label, header_aliases=None):
    from openpyxl import load_workbook
    keys = list(required) + list(optional)
    wb = load_workbook(io.BytesIO(blob), read_only=True, data_only=True)
    try:
        candidates = []
        preferred = None
        for name in wb.sheetnames:
            sheet = wb[name]
            rows = list(sheet.iter_rows(values_only=True))
            if not rows:
                continue
            header = _header_map(rows[0], header_aliases)
            if not all(k in header for k in required):
                continue
            table = []
            for n, values in enumerate(rows[1:], start=2):
                if values is None or not any(v not in (None, '') for v in values):
                    continue
                table.append((n, _row_cells(list(values), header, keys)))
            entry = (name, table)
            if name == preferred_sheet:
                preferred = entry
            candidates.append(entry)
        if preferred:
            return preferred
        if len(candidates) == 1:
            return candidates[0]
        raise ValueError('「' + '」「'.join(required) + '」のあるシートを1つ含む' + label + 'を選んでください。')
    finally:
        wb.close()


def _csv_table(blob, required, optional, label):
    keys = list(required) + list(optional)
    lines = list(csv.reader(io.StringIO(_decode_csv(blob))))
    if not lines:
        raise ValueError(label + 'のCSVが空です。')
    header = _header_map(lines[0])
    if not all(k in header for k in required):
        raise ValueError('「' + '」「'.join(required) + '」の列がある' + label + 'を選んでください。')
    table = []
    for n, line in enumerate(lines[1:], start=2):
        if not any(str(v).strip() for v in line):
            continue
        table.append((n, _row_cells(line, header, keys)))
    return 'csv', table


def _row_limit_message(limit):
    """行数上限のエラー。2万・4万のように万で割れるときは万で書く。"""
    limit = int(limit)
    if limit > 0 and limit % 10_000 == 0:
        amount = f'{limit // 10_000}万行'
    else:
        amount = f'{limit:,}行'
    return f'取り込みは{amount}以内のファイルで行ってください。'


def read_table(raw, filename='', *, required=REQUIRED_HEADERS, optional=OPTIONAL_HEADERS, preferred_sheet=CONTRACT_SHEET, label='Excel', max_bytes=None, size_label=None, max_rows=None):
    blob, kind = decode_upload(raw, filename, max_bytes=max_bytes, size_label=size_label)
    try:
        sheet, table = (
            _xlsx_table(blob, required, optional, preferred_sheet, label)
            if kind == 'xlsx' else
            _csv_table(blob, required, optional, label)
        )
    except ValueError:
        raise
    except Exception as error:
        raise ValueError(label + 'を読み取れませんでした。形式・容量を確認してください。') from error
    limit = MAX_ROWS if max_rows is None else int(max_rows)
    if len(table) > limit:
        raise ValueError(_row_limit_message(limit))
    if not table:
        raise ValueError('取り込むデータ行がありません。')
    return blob, sheet, table


def store_name_from_customer(customer_name):
    text = excel.normalized(customer_name)
    if not text:
        return ''
    head, sep, last = text.rpartition(' ')
    if sep and last in excel.SITE_DEPARTMENT_SUFFIXES:
        return head
    return text


DEPARTMENT_FROM_NAME = '顧客名'
DEPARTMENT_FROM_COLUMN = '部署名列'
DEPARTMENT_NAME_LIMIT = 80
DEPARTMENT_NAMES_LIMIT = 5000


def resolve_department(name_department, column_value, *, reject=None):
    """顧客コードの部署を1行分決める。

    顧客名から部署が取れていれば、そのコードの全行でそれを使う。取得元は顧客名。
    取れていなければ、その行の部署名列を使う。取得元は部署名列。列が無いときは column_value を None にする。
    どちらでも無ければ部署なし。reject が真の名前は見つからなかったとみなす。
    """
    name = str(name_department or '').strip()
    if name and not (reject and reject(name)):
        return name, DEPARTMENT_FROM_NAME
    if column_value is None:
        return '', ''
    column = str(column_value).strip()
    if column and not (reject and reject(column)):
        return column, DEPARTMENT_FROM_COLUMN
    return '', ''


def department_name_key(site_id, original, old_code=''):
    """入力欄の単位。元の部署名があるときは拠点と元の名前、無いときは拠点と旧顧客コード。"""
    original_text = excel.normalized(original)
    if original_text:
        return str(site_id or ''), '', _compact_key(original_text)
    return str(site_id or ''), str(old_code or ''), ''


def parse_department_names(body):
    """画面から送られた部署名。未送信は None。形か文字数がおかしければ拒否する。"""
    if not isinstance(body, dict) or 'department_names' not in body or body.get('department_names') is None:
        return None
    raw = body.get('department_names')
    if not isinstance(raw, list):
        raise ValueError('部署名の指定を確認してください。')
    if len(raw) > DEPARTMENT_NAMES_LIMIT:
        raise ValueError('部署名は5000件までです。')
    found = {}
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError('部署名の指定を確認してください。')
        site_id = item.get('site_id')
        old_code = item.get('old_code')
        original = item.get('original')
        name = item.get('name')
        if not all(isinstance(value, str) for value in (site_id, old_code, original, name)):
            raise ValueError('部署名の指定を確認してください。')
        site_id = site_id.strip()
        old_code = old_code.strip()
        if not site_id:
            raise ValueError('部署名の指定を確認してください。')
        original_text = excel.normalized(original)
        name_text = excel.normalized(name)
        if len(original_text) > DEPARTMENT_NAME_LIMIT or len(name_text) > DEPARTMENT_NAME_LIMIT:
            raise ValueError('部署名は80文字以内にしてください。')
        if not original_text and not old_code:
            raise ValueError('部署名の指定を確認してください。')
        found[department_name_key(site_id, original_text, old_code)] = name_text
    return found


def effective_department_name(site_id, original, old_code, overrides, memory):
    """入力があればそれを、無ければ記憶、それも無ければ元の部署名を返す。"""
    raw = str(original or '').strip()
    key = department_name_key(site_id, raw, old_code)
    if overrides is not None and key in overrides:
        return overrides[key]
    remembered = memory.get(key) if memory else None
    if remembered is not None:
        return str(remembered).strip()
    return raw


def department_name_changed(original, name):
    return _compact_key(original) != _compact_key(name)


def remembered_department_names(path):
    with rental.connection(path) as c:
        exists = c.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='legacy_import_department_name_map'"
        ).fetchone()
        if not exists:
            return {}
        return {
            (row['site_id'], row['old_code'], row['original_key']): row['name']
            for row in c.execute(
                'SELECT site_id,old_code,original_key,name FROM legacy_import_department_name_map'
            )
        }


def save_department_name_map(c, entries):
    """元の部署名と違うものだけ覚える。元に戻したものは消し、空欄は空文字で覚える。"""
    now = datetime.now().isoformat(timespec='seconds')
    c.execute("""CREATE TABLE IF NOT EXISTS legacy_import_department_name_map(
        site_id TEXT NOT NULL,
        old_code TEXT NOT NULL DEFAULT '',
        original_key TEXT NOT NULL DEFAULT '',
        name TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL,
        PRIMARY KEY(site_id, old_code, original_key)
    )""")
    for entry in entries:
        site_id, old_code, original_key = department_name_key(
            entry.get('site_id'), entry.get('original'), entry.get('old_code') or '',
        )
        if not site_id or (not original_key and not old_code):
            continue
        name = excel.normalized(entry.get('name'))
        if len(name) > DEPARTMENT_NAME_LIMIT:
            raise ValueError('部署名は80文字以内にしてください。')
        if not department_name_changed(entry.get('original'), name):
            c.execute(
                'DELETE FROM legacy_import_department_name_map WHERE site_id=? AND old_code=? AND original_key=?',
                (site_id, old_code, original_key),
            )
            continue
        c.execute(
            'INSERT INTO legacy_import_department_name_map(site_id,old_code,original_key,name,updated_at) '
            'VALUES(?,?,?,?,?) ON CONFLICT(site_id,old_code,original_key) DO UPDATE SET '
            'name=excluded.name,updated_at=excluded.updated_at',
            (site_id, old_code, original_key, name, now),
        )


def _compact_key(value):
    """全角半角・大文字小文字・空白（全角空白を含む）を揃えた比較用のキー。"""
    text = unicodedata.normalize('NFKC', str(value or ''))
    return ''.join(ch for ch in text.casefold() if not ch.isspace())


def _same_customer(left, right):
    if left is None or right is None:
        return False
    try:
        return int(left) == int(right)
    except (TypeError, ValueError):
        return left == right


def _department_names(data, customer_id=None):
    """その顧客の部署ライブラリ、共通契約、プリセットに登録された部署名。ライブラリを先にして正式表記を優先する。"""
    found = []
    seen = set()

    def add(cid, name):
        if customer_id is not None and cid is not None and not _same_customer(cid, customer_id):
            return
        text = str(name or '').strip()
        key = _compact_key(text)
        if not key or key in seen:
            return
        seen.add(key)
        found.append(text)

    if not isinstance(data, dict):
        return found
    for lib in data.get('departmentLibraries') or []:
        if not isinstance(lib, dict):
            continue
        draft = lib.get('draft') if isinstance(lib.get('draft'), dict) else None
        if draft is None and isinstance(lib.get('config'), dict):
            draft = lib['config']
        if not isinstance(draft, dict):
            continue
        for dep in draft.get('departments') or []:
            if isinstance(dep, dict):
                add(lib.get('customer_id'), dep.get('name'))
            elif isinstance(dep, str):
                add(lib.get('customer_id'), dep)
    for entry in data.get('common_contracts') or []:
        if isinstance(entry, dict):
            add(entry.get('customer_id'), entry.get('department'))
    for preset in data.get('presets') or []:
        if isinstance(preset, dict):
            add(preset.get('customer_id'), preset.get('department'))
    return found


def _site_names(org, customer_id=None):
    found = []
    seen = set()
    for node in (org or {}).get('nodes') or []:
        if not isinstance(node, dict) or node.get('kind') != 'site':
            continue
        if customer_id is not None and not _same_customer(node.get('customer_id'), customer_id):
            continue
        name = str(node.get('name') or '').strip()
        key = _compact_key(name)
        if not key or key in seen:
            continue
        seen.add(key)
        found.append(name)
    return found


def _prefix_remainder(customer_display, site_display):
    """拠点名が顧客名の先頭なら (残り, 'exact'|'space'|'concat')。違えば None。"""
    cust = list(customer_display)
    site_compact = [ch for ch in site_display.casefold() if not ch.isspace()]
    if not site_compact:
        return None
    i = 0
    k = 0
    while i < len(cust) and k < len(site_compact):
        if cust[i].isspace():
            i += 1
            continue
        if cust[i].casefold() != site_compact[k]:
            return None
        i += 1
        k += 1
    if k < len(site_compact):
        return None
    j = i
    while j < len(cust) and cust[j].isspace():
        j += 1
    remainder = ''.join(cust[j:]).strip()
    if remainder == '':
        boundary = 'exact'
    elif j > i:
        boundary = 'space'
    else:
        boundary = 'concat'
    return remainder, boundary


def _cut_suffix(customer_display, dept_name):
    """部署名が末尾（空白区切りでも連結でも）なら、手前の拠点名部分を返す。全体が部署名なら None。"""
    dept = excel.normalized(dept_name)
    dept_compact = [ch for ch in dept.casefold() if not ch.isspace()]
    if not dept_compact:
        return None
    chars = list(customer_display)
    i = len(chars) - 1
    k = len(dept_compact) - 1
    while i >= 0 and k >= 0:
        if chars[i].isspace():
            i -= 1
            continue
        if chars[i].casefold() != dept_compact[k]:
            return None
        i -= 1
        k -= 1
    if k >= 0:
        return None
    while i >= 0 and chars[i].isspace():
        i -= 1
    if i < 0:
        return None
    site_part = ''.join(chars[:i + 1]).strip()
    return site_part or None


def _adopt_department(remainder, department_names):
    """登録済み部署名、なければ既知の部署語尾の正式表記。どちらでもなければ正規化した残り。"""
    text = excel.normalized(remainder)
    if not text:
        return ''
    key = _compact_key(text)
    for name in department_names:
        if _compact_key(name) == key:
            return str(name).strip()
    for name in excel.SITE_DEPARTMENT_SUFFIXES:
        if _compact_key(name) == key:
            return name
    return text


def _is_known_department(remainder, department_names):
    key = _compact_key(remainder)
    if not key:
        return False
    if any(_compact_key(name) == key for name in department_names):
        return True
    return any(_compact_key(name) == key for name in excel.SITE_DEPARTMENT_SUFFIXES)


def _longest_department_suffix(customer_display, department_names):
    best = None
    for index, official in enumerate(department_names):
        site_part = _cut_suffix(customer_display, official)
        if not site_part:
            continue
        rank = len(_compact_key(official))
        if best is None or rank > best[0] or (rank == best[0] and index < best[1]):
            best = (rank, index, str(official).strip(), site_part)
    if not best:
        return None
    return best[3], best[2]


def _known_suffixes():
    return sorted(excel.SITE_DEPARTMENT_SUFFIXES, key=lambda name: (-len(_compact_key(name)), name))


def _best_site_prefix(customer_display, site_names, department_names):
    """最も長い登録済み拠点名が先頭に付くとき (正式な拠点名, 残り)。連結は残りが部署名のときだけ。"""
    best = None
    for site_name in site_names:
        site_display = excel.normalized(site_name)
        cut = _prefix_remainder(customer_display, site_display)
        if cut is None:
            continue
        remainder, boundary = cut
        if boundary == 'concat' and remainder and not _is_known_department(remainder, department_names):
            continue
        rank = len(_compact_key(site_display))
        if best is None or rank > best[0]:
            best = (rank, str(site_name).strip(), remainder)
    if not best:
        return None
    return best[1], best[2]


def split_customer_name(customer_name, *, site_name=None, department_names=(), site_names=()):
    """顧客名を拠点名と部署名に分ける。

    拠点が分かっていて拠点名が先頭なら、区切り空白を除いた残りを部署候補にする。
    先頭が拠点名でないときは、登録済み部署名の末尾最長一致、既知の部署語尾、最後の空白区切りの順。
    部署が付いていない拠点名だけの行は部署を空にする。契約マスタの部署名列は見ない。
    戻り値は (拠点の自動判定に使う名前, 部署名)。
    """
    customer = excel.normalized(customer_name)
    if not customer:
        return '', ''
    departments = [str(name).strip() for name in (department_names or []) if str(name or '').strip()]
    sites = [str(name).strip() for name in (site_names or []) if str(name or '').strip()]

    if site_name:
        cut = _prefix_remainder(customer, excel.normalized(site_name))
        if cut is not None:
            remainder, boundary = cut
            if boundary in ('exact', 'space') or not remainder or _is_known_department(remainder, departments):
                return str(site_name).strip() or excel.normalized(site_name), _adopt_department(remainder, departments)
    else:
        prefixed = _best_site_prefix(customer, sites, departments)
        if prefixed is not None:
            official_site, remainder = prefixed
            return official_site, _adopt_department(remainder, departments)

    hit = _longest_department_suffix(customer, departments)
    if hit:
        return hit
    hit = _longest_department_suffix(customer, _known_suffixes())
    if hit:
        site_part, canonical = hit
        return site_part, _adopt_department(canonical, departments)
    head, sep, last = customer.rpartition(' ')
    if sep and head.strip() and last.strip():
        return head.strip(), _adopt_department(last.strip(), departments)
    return customer, ''


def _resolved_customer_departments(old_codes, assignments, master, org, data):
    nodes = {
        n.get('id'): n
        for n in (org or {}).get('nodes') or []
        if isinstance(n, dict)
    }
    resolved = {}
    master_by_code = master.get('by_code') if isinstance(master, dict) else {}
    for code in old_codes:
        row = (master_by_code or {}).get(code)
        customer_name = row.get('name') if row else ''
        assign = assignments.get(code) or {}
        site = nodes.get(assign.get('site_id'))
        cid = assign.get('customer_id')
        known_site = site.get('name') if site and site.get('kind') == 'site' else None
        _store, dept = split_customer_name(
            customer_name,
            site_name=known_site,
            department_names=_department_names(data, cid),
            site_names=_site_names(org, None if cid is None else cid),
        )
        resolved[code] = dept
    return resolved


def read_department_libraries(desk, customer_ids):
    """デスクDBの部署ライブラリ。表が無いときは空。"""
    if desk is None:
        return []
    try:
        exists = desk.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='web_request_department_library'"
        ).fetchone()
    except sqlite3.Error:
        return []
    if not exists:
        return []
    import web_request_department_registry as registry
    import web_requests
    libraries = []
    for cid in customer_ids:
        base = web_requests.read_config(desk, cid)
        libraries.append(registry.library(desk, base))
    return libraries


def attach_department_libraries(data, desk):
    if not isinstance(data, dict) or data.get('departmentLibraries'):
        return data
    ids = [
        customer.get('id')
        for customer in (data.get('customers') or [])
        if isinstance(customer, dict) and customer.get('id') is not None
    ]
    data['departmentLibraries'] = read_department_libraries(desk, ids)
    return data


def parse_customer_master(raw, filename=''):
    blob, _sheet, table = read_table(
        raw, filename,
        required=CUSTOMER_REQUIRED,
        optional=CUSTOMER_OPTIONAL,
        preferred_sheet=CUSTOMER_SHEET,
        label='顧客マスタ',
    )
    deleted = 0
    conflicted = 0
    by_code = {}
    conflicts = set()
    for _row_no, cells in table:
        if is_deleted(cells.get('削除フラグ')):
            deleted += 1
            continue
        code = cell_text(cells.get('顧客コード'))
        name = cell_text(cells.get('顧客名'))
        billing = cell_text(cells.get('請求先コード'))
        if not code or not name:
            continue
        if code in conflicts:
            continue
        if code in by_code and by_code[code]['name'] != name:
            conflicts.add(code)
            by_code.pop(code, None)
            conflicted += 1
            continue
        by_code[code] = dict(name=name, billing=billing)
    return blob, dict(
        by_code=by_code,
        deleted=deleted,
        conflicted=conflicted,
        conflict_codes=sorted(conflicts),
        rows=len(table),
    )


def remembered_map(path):
    with rental.connection(path) as c:
        cols = {r[1] for r in c.execute('PRAGMA table_info(legacy_import_customer_map)')}
        if 'site_id' in cols:
            return {
                r['old_code']: dict(customer_id=int(r['customer_id']), site_id=r['site_id'] or '')
                for r in c.execute('SELECT old_code,customer_id,site_id FROM legacy_import_customer_map')
            }
        return {
            r['old_code']: dict(customer_id=int(r['customer_id']), site_id='')
            for r in c.execute('SELECT old_code,customer_id FROM legacy_import_customer_map')
        }


def save_site_map(c, mapping):
    now = datetime.now().isoformat(timespec='seconds')
    for old_code, entry in mapping.items():
        if not entry:
            continue
        cid = entry.get('customer_id')
        site_id = entry.get('site_id') or ''
        if cid is None or not site_id:
            continue
        if isinstance(cid, bool) or not isinstance(cid, int) or cid <= 0:
            continue
        if not isinstance(site_id, str) or site_id.startswith('pending-'):
            continue
        c.execute(
            'INSERT INTO legacy_import_customer_map(old_code,customer_id,site_id,updated_at) VALUES(?,?,?,?) '
            'ON CONFLICT(old_code) DO UPDATE SET customer_id=excluded.customer_id,site_id=excluded.site_id,updated_at=excluded.updated_at',
            (old_code, int(cid), site_id, now),
        )


def find_by_kid(c, kid):
    ext = EXTERNAL_PREFIX + kid
    row = c.execute('SELECT * FROM wearers WHERE external_key=?', (ext,)).fetchone()
    if row:
        return dict(row)
    leg = c.execute('SELECT wearer_id FROM wearer_legacy WHERE kid=?', (kid,)).fetchone()
    if leg:
        row = c.execute('SELECT * FROM wearers WHERE id=?', (leg[0],)).fetchone()
        return dict(row) if row else None
    return None


def _company_of_builder(org):
    byid = {n['id']: n for n in (org.get('nodes') or [])}

    def company_of(node):
        seen = set()
        cur = node
        while cur and cur.get('parent_id') and cur['id'] not in seen:
            seen.add(cur['id'])
            cur = byid.get(cur['parent_id'])
        return cur['name'] if cur and cur.get('kind') == 'company' else ''

    return company_of


def _code_key(value):
    return excel.normalized(value).casefold()


_LOOSE_NAME_MARKS = ('株式会社', '(株)', '㈱', '有限会社', '(有)')
_LOOSE_NAME_SUFFIXES = ('支店', '営業所', '店')
_NAME_RATIO_MIN = 0.85
_NAME_RATIO_GAP = 0.10


def _loose_code(value):
    """コードのほぼ一致用。NFKCのあと、数値の末尾 .0 を外し、英数字だけ残して先頭の0を外す。"""
    text = unicodedata.normalize('NFKC', str(value or '')).strip()
    if text.endswith('.0'):
        text = text[:-2]
    text = re.sub(r'[^0-9A-Za-z]', '', text).lower()
    if not text or not text[0].isdigit():
        return text
    return text.lstrip('0') or '0'


def _loose_name(value):
    """店名のほぼ一致用。法人格・空白と記号・末尾の支店/営業所/店を外す。"""
    text = unicodedata.normalize('NFKC', str(value or ''))
    for mark in _LOOSE_NAME_MARKS:
        text = text.replace(mark, '')
    text = ''.join(ch for ch in text if unicodedata.category(ch)[0] not in ('Z', 'P', 'S'))
    for mark in ('株式会社', '有限会社'):
        text = text.replace(mark, '')
    for suffix in _LOOSE_NAME_SUFFIXES:
        if text.endswith(suffix):
            text = text[:-len(suffix)]
            break
    return text.lower()


def _name_fuzzy_site(store, sites, master_row, customers, master_by_code):
    """店名のほぼ一致。請求先で会社が1つに絞れるときは、その会社の拠点だけで比べる。"""
    loose = _loose_name(store)
    if len(loose) < 2:
        return None
    pool = sites
    narrowed = _billing_company_ids((master_row or {}).get('billing'), customers, master_by_code)
    if narrowed:
        pool = [node for node in sites if node.get('customer_id') in narrowed]
    best = None
    best_ratio = -1.0
    second = -1.0
    for node in pool:
        key = _loose_name(node.get('name'))
        if len(key) < 2:
            continue
        ratio = difflib.SequenceMatcher(None, loose, key).ratio()
        if ratio > best_ratio:
            second = best_ratio
            best_ratio = ratio
            best = node
        elif ratio > second:
            second = ratio
    if best is None:
        return None
    if second < 0:
        second = 0.0
    if best_ratio + 1e-9 >= _NAME_RATIO_MIN and best_ratio - second + 1e-9 >= _NAME_RATIO_GAP:
        return best
    return None


def _billing_company_ids(billing, customers, master_by_code):
    if not billing:
        return None
    key = _code_key(billing)
    hits = [c['id'] for c in customers if _code_key(c.get('customerCode')) == key and key]
    if len(hits) == 1:
        return {hits[0]}
    other = master_by_code.get(billing) or next((v for k, v in master_by_code.items() if _code_key(k) == key), None)
    if not other:
        return None
    target = site_name_key.company_key(other['name'])
    if not target:
        return None
    companies = [c['id'] for c in customers if site_name_key.company_key(c['name']) == target]
    if len(companies) == 1:
        return {companies[0]}
    return None


def auto_match_site(old_code, master_row, sites, company_of, customers, master_by_code, *, store_name=None):
    code = _code_key(old_code)
    code_hits = [n for n in sites if code and _code_key(n.get('office_code')) == code]
    if len(code_hits) == 1:
        return code_hits[0], 'auto_code', []
    if len(code_hits) > 1:
        return None, 'ambiguous', [n.get('name') or '' for n in code_hits[:5]]

    store = ''
    if not master_row:
        pending = (None, 'no_master', [])
    else:
        store = store_name_from_customer(master_row['name']) if store_name is None else store_name
        if not store:
            pending = (None, 'no_name', [])
        else:
            def try_find(pool):
                return site_name_key.find(store, '', pool, company_of)

            node, how, similar = try_find(sites)
            if node:
                return node, 'auto_name', []
            if how.startswith('同じ名前'):
                narrowed_ids = _billing_company_ids(master_row.get('billing'), customers, master_by_code)
                if not narrowed_ids:
                    return None, 'ambiguous', similar[:5]
                pool = [n for n in sites if n.get('customer_id') in narrowed_ids]
                node2, how2, similar2 = try_find(pool)
                if node2:
                    return node2, 'auto_name', []
                if how2.startswith('同じ名前'):
                    return None, 'ambiguous', similar2[:5]
                pending = (None, 'none', similar2[:5])
            else:
                pending = (None, 'none', similar[:5])

    loose = _loose_code(old_code)
    if loose:
        loose_hits = [n for n in sites if _loose_code(n.get('office_code')) == loose]
        if len(loose_hits) == 1:
            return loose_hits[0], 'auto_code_fuzzy', []
        if len(loose_hits) > 1:
            return None, 'ambiguous', [n.get('name') or '' for n in loose_hits[:5]]
    if master_row and store:
        hit = _name_fuzzy_site(store, sites, master_row, customers, master_by_code)
        if hit:
            return hit, 'auto_name_fuzzy', []
    return pending


def _company_nodes(org, customer_id):
    return [
        node for node in (org or {}).get('nodes') or []
        if isinstance(node, dict) and node.get('kind') == 'company' and _same_customer(node.get('customer_id'), customer_id)
    ]


def _parse_site_create(raw):
    """新規拠点の指定。create が無ければ None。形がおかしければ拒否する。"""
    if not isinstance(raw, dict) or raw.get('create') in (None, ''):
        return None
    kind = raw.get('create')
    if kind not in ('site', 'company'):
        raise ValueError('拠点の作成方法を確認してください。')
    if not isinstance(raw.get('site_name'), str):
        raise ValueError('拠点名を確認してください。')
    site_name = excel.normalized(raw.get('site_name'))
    if not site_name or len(site_name) > 100:
        raise ValueError('拠点名を確認してください。')
    if raw.get('office_code') not in (None, '') and not isinstance(raw.get('office_code'), str):
        raise ValueError('営業所コードを確認してください。')
    office_code = excel.normalized(raw.get('office_code'))
    if len(office_code) > 40:
        raise ValueError('営業所コードを確認してください。')
    site_key = _compact_key(site_name)
    if not site_key:
        raise ValueError('拠点名を確認してください。')
    if kind == 'site':
        customer_id = raw.get('customer_id')
        if isinstance(customer_id, bool) or not isinstance(customer_id, int):
            raise ValueError('会社の指定を確認してください。')
        return dict(
            kind='site', customer_id=customer_id, site_name=site_name, site_key=site_key, office_code=office_code,
        )
    if not isinstance(raw.get('company_name'), str):
        raise ValueError('会社名を確認してください。')
    company_name = excel.normalized(raw.get('company_name'))
    if not company_name or len(company_name) > 100:
        raise ValueError('会社名を確認してください。')
    company_key = _compact_key(company_name)
    if not company_key:
        raise ValueError('会社名を確認してください。')
    return dict(
        kind='company', company_name=company_name, company_key=company_key,
        site_name=site_name, site_key=site_key, office_code=office_code,
    )


def _company_name_taken(org, customers, company_key):
    for customer in customers or []:
        if isinstance(customer, dict) and _compact_key(customer.get('name')) == company_key:
            return True
    for node in (org or {}).get('nodes') or []:
        if isinstance(node, dict) and node.get('kind') == 'company' and _compact_key(node.get('name')) == company_key:
            return True
    return False


def _existing_site_named(org, customer_id, site_name):
    """同じ会社に、拠点名の照合キーが同じ拠点があればそれを返す。"""
    roots = _company_nodes(org, customer_id)
    if len(roots) != 1:
        return None
    company_name = roots[0].get('name') or ''
    wanted = site_name_key.site_keys(site_name, company_name)
    if not wanted:
        return None
    for node in (org or {}).get('nodes') or []:
        if not isinstance(node, dict) or node.get('kind') != 'site':
            continue
        if not _same_customer(node.get('customer_id'), customer_id):
            continue
        keys = site_name_key.site_keys(node.get('name') or '', company_name)
        if keys and keys[0] == wanted[0]:
            return node
    return None


def _pending_site_id(owner, site_key):
    digest = hashlib.sha256(f'{owner}\n{site_key}'.encode()).hexdigest()[:16]
    return 'pending-' + digest


def _customer_display_name(customers, customer_id):
    for customer in customers or []:
        if isinstance(customer, dict) and _same_customer(customer.get('id'), customer_id):
            return customer.get('name') or ''
    return ''


def plan_site_creates(old_codes, raw_map, org, customers):
    """旧顧客コードごとの新規拠点指定。同じ会社名・拠点名は1件にまとめる。"""
    company_slots = {}
    company_names = {}
    site_slots = {}
    by_code = {}
    next_customer = -1
    for code in old_codes:
        spec = _parse_site_create(raw_map.get(code))
        if spec is None:
            continue
        if spec['kind'] == 'company':
            slot = company_slots.get(spec['company_key'])
            if slot is None:
                if _company_name_taken(org, customers, spec['company_key']):
                    raise ValueError('同じ名前の会社がすでにあります。既存の会社に拠点を追加してください。')
                slot = next_customer
                next_customer -= 1
                company_slots[spec['company_key']] = slot
                company_names[spec['company_key']] = spec['company_name']
            owner = slot
            customer_id = slot
            company_name = company_names[spec['company_key']]
            company_key = spec['company_key']
        else:
            customer_id = spec['customer_id']
            if not any(isinstance(customer, dict) and _same_customer(customer.get('id'), customer_id) for customer in customers or []):
                raise ValueError('会社の指定を確認してください。')
            if len(_company_nodes(org, customer_id)) != 1:
                raise ValueError('会社の組織が見つかりません。')
            if _existing_site_named(org, customer_id, spec['site_name']):
                raise ValueError('同じ名前の拠点がすでにあります。既存の拠点を選んでください。')
            owner = customer_id
            company_name = _customer_display_name(customers, customer_id)
            company_key = ''
        token = (owner, spec['site_key'])
        existing = site_slots.get(token)
        if existing is None:
            pending_site_id = _pending_site_id(owner, spec['site_key'])
            existing = dict(
                site_name=spec['site_name'], office_code=spec['office_code'], pending_site_id=pending_site_id,
            )
            site_slots[token] = existing
        elif spec['office_code'] and existing['office_code'] and spec['office_code'] != existing['office_code']:
            raise ValueError('同じ拠点に違う営業所コードが指定されています。')
        elif spec['office_code'] and not existing['office_code']:
            existing['office_code'] = spec['office_code']
        by_code[code] = dict(
            kind=spec['kind'],
            customer_id=customer_id,
            pending_customer_id=customer_id,
            company_name=company_name,
            company_key=company_key,
            site_name=existing['site_name'],
            site_key=spec['site_key'],
            office_code=existing['office_code'],
            pending_site_id=existing['pending_site_id'],
        )
    return by_code


def _unique_creates(assignments):
    seen = set()
    ordered = []
    for code in assignments:
        spec = (assignments.get(code) or {}).get('create')
        if not spec or spec['pending_site_id'] in seen:
            continue
        seen.add(spec['pending_site_id'])
        ordered.append(dict(spec))
    return ordered


def _public_site_entry(assignment):
    spec = (assignment or {}).get('create')
    if not spec:
        return dict(
            customer_id=(assignment or {}).get('customer_id'),
            site_id=(assignment or {}).get('site_id'),
        )
    return dict(
        create=spec['kind'],
        customer_id=spec['pending_customer_id'],
        site_id=spec['pending_site_id'],
        site_name=spec['site_name'],
        office_code=spec['office_code'],
        company_name=spec.get('company_name') or '',
    )


def resolve_assignments(old_codes, master, org, customers, remembered, site_map=None, *, data=None):
    sites = [n for n in (org.get('nodes') or []) if n.get('kind') == 'site' and n.get('customer_id') in {c['id'] for c in customers}]
    company_of = _company_of_builder(org)
    master_by_code = master.get('by_code') or {}
    allowed_sites = {(n['customer_id'], n['id']) for n in sites}
    result = {}
    manual = site_map is not None
    raw_map = site_map if isinstance(site_map, dict) else {}
    match_departments = _department_names(data, None)
    match_sites = _site_names(org)
    creates = plan_site_creates(old_codes, raw_map, org, customers) if manual else {}

    for code in old_codes:
        master_row = master_by_code.get(code)
        entry = dict(
            old_code=code,
            master_name=master_row['name'] if master_row else '',
            customer_id=None,
            site_id=None,
            source='none',
            similar=[],
        )
        if manual:
            created = creates.get(code)
            if created:
                entry.update(
                    customer_id=created['pending_customer_id'],
                    site_id=created['pending_site_id'],
                    source='create_company' if created['kind'] == 'company' else 'create_site',
                    similar=[],
                    create=created,
                )
                result[code] = entry
                continue
            raw = raw_map.get(code)
            if raw in (None, '', 'null', 'skip') or (isinstance(raw, dict) and raw.get('customer_id') in (None, '', 'skip') and raw.get('site_id') in (None, '', 'skip') and raw.get('create') in (None, '')):
                entry['source'] = 'none'
            else:
                if not isinstance(raw, dict):
                    raise ValueError('拠点の対応を確認してください。')
                try:
                    cid = int(raw['customer_id'])
                    sid = str(raw.get('site_id') or '')
                except (TypeError, ValueError, KeyError) as error:
                    raise ValueError('拠点の対応を確認してください。') from error
                if not sid or (cid, sid) not in allowed_sites:
                    raise ValueError('拠点の対応を確認してください。')
                entry.update(customer_id=cid, site_id=sid, source='manual')
            result[code] = entry
            continue

        mem = remembered.get(code)
        if mem and mem.get('customer_id') is not None and mem.get('site_id'):
            pair = (int(mem['customer_id']), mem['site_id'])
            if pair in allowed_sites:
                entry.update(customer_id=pair[0], site_id=pair[1], source='memory')
                result[code] = entry
                continue

        if code in (master.get('conflict_codes') or []):
            entry['source'] = 'conflict'
            result[code] = entry
            continue

        store_name = None
        if master_row:
            # 拠点が決まる前の分け方。部署が取れるコードだけ、分けた店名で比べる。
            store, dept = split_customer_name(
                master_row['name'],
                department_names=match_departments,
                site_names=match_sites,
            )
            if dept:
                store_name = store
        node, source, similar = auto_match_site(
            code, master_row, sites, company_of, customers, master_by_code, store_name=store_name,
        )
        entry['similar'] = similar
        if node:
            entry.update(customer_id=node['customer_id'], site_id=node['id'], source=source)
        else:
            entry['source'] = source
        result[code] = entry
    return result, sites


def match_contract(c, data, customer_id, department, service_types, site_id=None, org=None):
    if not department:
        return None, 'no_department'
    if not service_types:
        return None, 'unknown_type'
    key = excel.normalized(department).casefold()
    scored = []
    for entry in data.get('common_contracts') or []:
        if entry.get('customer_id') != customer_id:
            continue
        contract = entry.get('contract') or {}
        if not contract.get('active'):
            continue
        if excel.normalized(entry.get('department')).casefold() != key:
            continue
        if contract.get('service_type', 'レンタル') not in service_types:
            continue
        node_id = entry.get('node_id')
        if node_id is None:
            priority = 2
        elif site_id and node_id == site_id:
            priority = 0
        elif site_id and org and site_id in orgs.descendant_ids(org, [node_id]):
            priority = 1
        else:
            continue
        row = c.execute(
            'SELECT id FROM contracts WHERE source_ref=? AND customer_id=? AND active=1',
            (entry['ref'], customer_id),
        ).fetchone()
        if row:
            scored.append((priority, int(row['id'])))
    if not scored:
        return None, 'no_match'
    best = min(p for p, _ in scored)
    ids = list(dict.fromkeys(i for p, i in scored if p == best))
    if len(ids) == 1:
        return ids[0], None
    return None, 'ambiguous'


def _contract_site_priority(entry, site_id, org):
    """契約の拠点優先度。自拠点=0、上位ノード=1、会社共通=2。対象外は None。"""
    node_id = entry.get('node_id')
    if node_id is None:
        return 2
    if site_id and node_id == site_id:
        return 0
    if site_id and org and site_id in orgs.descendant_ids(org, [node_id]):
        return 1
    return None


def _company_department_contract_keys(data, customer_id, department):
    """会社契約があるとき、部署名が一致する部署の contract_ids。なければ None。"""
    import web_request_company_contracts as company
    key = company.department_name_key(department)
    if not key:
        return None
    libraries = data.get('departmentLibraries') if isinstance(data, dict) else None
    if not isinstance(libraries, list):
        return None
    for lib in libraries:
        if not isinstance(lib, dict):
            continue
        try:
            if int(lib.get('customer_id')) != int(customer_id):
                continue
        except (TypeError, ValueError):
            continue
        draft = lib.get('draft') if isinstance(lib.get('draft'), dict) else lib.get('config')
        if not company.uses_company_contracts(draft):
            return None
        found = []
        seen = set()
        for dep in draft.get('departments') or []:
            if not isinstance(dep, dict):
                continue
            if company.department_name_key(dep.get('name')) != key:
                continue
            for kid in company.contract_ids_of(dep):
                if kid in seen:
                    continue
                seen.add(kid)
                found.append(kid)
        return found
    return None


def match_department_contracts(c, data, customer_id, department, site_id=None, org=None):
    """着用者の拠点・部署に一致する有効契約ID。取引区分では絞らない。

    同一取引区分では最も具体的な拠点優先度の契約をすべて採用し、
    重複を除いて contract.id 昇順で返す。部署名が空、または該当なしは []。
    会社契約があるときは、部署名が一致する部署の contract_ids にある会社契約を付ける。
    """
    if not department:
        return []
    key = excel.normalized(department).casefold()
    if not key:
        return []
    company_keys = _company_department_contract_keys(data, customer_id, department)
    if company_keys is not None:
        wanted = set(company_keys)
        ids = []
        seen = set()
        for entry in data.get('common_contracts') or []:
            if entry.get('customer_id') != customer_id:
                continue
            contract = entry.get('contract') or {}
            if not contract.get('active'):
                continue
            contract_key = str(entry.get('contract_key') or contract.get('id') or '')
            if contract_key not in wanted:
                continue
            row = c.execute(
                'SELECT id FROM contracts WHERE source_ref=? AND customer_id=? AND active=1',
                (entry['ref'], customer_id),
            ).fetchone()
            if not row:
                continue
            ident = int(row['id'])
            if ident in seen:
                continue
            seen.add(ident)
            ids.append(ident)
        ids.sort()
        return ids
    scored = []
    for entry in data.get('common_contracts') or []:
        if entry.get('customer_id') != customer_id:
            continue
        contract = entry.get('contract') or {}
        if not contract.get('active'):
            continue
        if excel.normalized(entry.get('department')).casefold() != key:
            continue
        priority = _contract_site_priority(entry, site_id, org)
        if priority is None:
            continue
        row = c.execute(
            'SELECT id FROM contracts WHERE source_ref=? AND customer_id=? AND active=1',
            (entry['ref'], customer_id),
        ).fetchone()
        if not row:
            continue
        scored.append((
            contract.get('service_type', 'レンタル'),
            priority,
            int(row['id']),
        ))
    if not scored:
        return []
    best_by_type = {}
    for service_type, priority, _contract_id in scored:
        current = best_by_type.get(service_type)
        if current is None or priority < current:
            best_by_type[service_type] = priority
    ids = []
    seen = set()
    for service_type, priority, contract_id in scored:
        if priority != best_by_type[service_type] or contract_id in seen:
            continue
        seen.add(contract_id)
        ids.append(contract_id)
    ids.sort()
    return ids


def active_cl_loan_contract_ids(c, wearer_id, customer_id):
    """着用者の使用中CL貸与に付いている有効契約ID。返却済は含めない。"""
    if not wearer_id or customer_id is None:
        return []
    return [
        int(row[0])
        for row in c.execute(
            "SELECT DISTINCT l.contract_id FROM loans l "
            "JOIN contracts k ON k.id=l.contract_id "
            "WHERE l.wearer_id=? AND l.returned_date IS NULL "
            "AND k.customer_id=? AND k.active=1 "
            "AND k.service_type IN ('CL', 'クリーニングのみ') "
            "ORDER BY l.contract_id",
            (wearer_id, customer_id),
        )
    ]


def merge_department_and_active_cl_contracts(department_ids, cl_ids):
    """部署契約の後ろへ、使用中CL契約を重複なく足す。"""
    merged = list(department_ids or [])
    seen = set(merged)
    for contract_id in cl_ids or []:
        if contract_id in seen:
            continue
        seen.add(contract_id)
        merged.append(contract_id)
    return merged


def wearer_import_contract_ids(c, data, customer_id, department, site_id=None, org=None, wearer_id=None):
    """着用者取込で付ける契約。更新時は使用中CL貸与の契約も末尾に残す。"""
    matched = match_department_contracts(
        c, data, customer_id, department, site_id=site_id, org=org,
    )
    if not wearer_id:
        return matched
    return merge_department_and_active_cl_contracts(
        matched, active_cl_loan_contract_ids(c, wearer_id, customer_id),
    )


def target_wearer_contract_ids(c, data, customer_id, department, site_id=None, org=None, wearer_id=None):
    """着用者の目標利用契約。部署一致の有効契約＋使用中CL貸与の契約。

    着用者取込の更新と同じルールで、他部署のレンタル／リースや返却済CLは含めない。
    """
    return wearer_import_contract_ids(
        c, data, customer_id, department, site_id=site_id, org=org, wearer_id=wearer_id,
    )


def _department_tools():
    from rental_management import legacy_department_import as department_import
    return department_import


def _canon_department(desk, org, customer_id, site_id, name, states, pending_names):
    """部署枠の正式表記と状態。80文字を超えるファイル上の名前は枠へ登録しない。"""
    text = excel.normalized(name)
    if not text or len(text) > DEPARTMENT_NAME_LIMIT:
        return '', '', ''
    if desk is None:
        # 部署枠を読まないときは、顧客名から揃えた正式表記を崩さない。
        return str(name or '').strip() or text, '', ''
    tools = _department_tools()
    return tools.classify_site_department(
        desk, org, customer_id, site_id, text, states, pending_names,
    )


def _site_department_catalog(desk, org, customer_id, site_id, states, pending_names):
    """会社の部署名と、その拠点に割り当て済みの部署名。新規会社・未接続のときは空。"""
    if desk is None or isinstance(customer_id, bool) or not isinstance(customer_id, int) or customer_id <= 0:
        return [], []
    if customer_id not in states:
        states[customer_id] = _department_tools()._library_state(desk, org, customer_id)
        pending_names[customer_id] = {}
    _base, lib, _by_key, selections = states[customer_id]
    library_names = []
    seen = set()
    chosen = set((selections.get(site_id) or {}).get('department_ids') or [])
    assigned = []
    for dep in (lib.get('draft') or {}).get('departments') or []:
        if not isinstance(dep, dict):
            continue
        name = str(dep.get('name') or '').strip()
        key = _compact_key(name)
        if not key or key in seen:
            continue
        seen.add(key)
        library_names.append(name)
        if dep.get('id') in chosen:
            assigned.append(name)
    return library_names, assigned


def _duplicate_row_text(rows):
    """重複行の行番号。多いときは先頭5件と残り件数。"""
    labels = ['%s行目' % n for n in sorted(rows)]
    if len(labels) <= 5:
        return ', '.join(labels)
    return ', '.join(labels[:5]) + ('ほか%s件' % (len(labels) - 5))


def _personal_detail(personal):
    if personal:
        return '個人コード: %s' % personal
    return ''


def _wearer_error(row_no, reason, detail, fields, employee_code=''):
    return dict(
        row=row_no,
        reason=reason,
        old_customer_code=fields.get('old_customer_code') or '',
        customer_name=fields.get('customer_name') or '',
        kid=fields.get('kid') or '',
        name=fields.get('name') or '',
        personal_code=fields.get('personal_code') or '',
        employee_code=employee_code or '',
        detail=detail or '',
    )


def _error_summary(errors):
    """切り詰める前の全エラーを理由ごとに件数降順で集計する。"""
    counts = Counter(item['reason'] for item in errors)
    summary = [dict(reason=reason, count=count) for reason, count in counts.items()]
    summary.sort(key=lambda item: -item['count'])
    return summary


_EXISTING_KID_LIMIT = 200
_EXISTING_KID_FIELDS = (
    ('拠点', 'site'),
    ('部署', 'department'),
    ('個人名', 'name'),
    ('管理番号', 'employee_code'),
    ('状態', 'status'),
    ('開始日', 'service_start_date'),
    ('退社日', 'left_date'),
    ('ネームラベル', 'name_label'),
    ('社員番号', 'staff_code'),
    ('バーコード色', 'barcode_color'),
    ('ネーム色', 'name_color'),
    ('特記', 'notes'),
)


def _kid_text(value):
    if value is None:
        return ''
    return str(value)


def _site_labels(org, assignments):
    """拠点IDから表示名。これから作る拠点は予定の名前を使う。"""
    labels = {}
    for node in (org.get('nodes') or []):
        if not isinstance(node, dict) or not node.get('id'):
            continue
        labels[node['id']] = node.get('name') or ''
    for assign in (assignments or {}).values():
        if not isinstance(assign, dict):
            continue
        created = assign.get('create')
        if not isinstance(created, dict):
            continue
        pending = created.get('pending_site_id')
        if pending and not labels.get(pending):
            labels[pending] = created.get('site_name') or ''
    return labels


def _site_label(labels, site_id):
    if not site_id:
        return ''
    name = labels.get(site_id) or ''
    if name:
        return str(name)
    return str(site_id)


def _customer_label(customers, customer_id):
    for customer in customers or []:
        if isinstance(customer, dict) and _same_customer(customer.get('id'), customer_id):
            return str(customer.get('name') or '')
    return ''


def _file_kid_values(cells, *, name, department, employee_code, site_label, left, service_start, end_date, name_label):
    parsed = split_notes(cells.get('特記事項'))
    return dict(
        site=_kid_text(site_label),
        department=_kid_text(department),
        name=_kid_text(name),
        employee_code=_kid_text(employee_code),
        status='退職' if left else '在籍',
        service_start_date=_kid_text(service_start),
        left_date=_kid_text(end_date if left else ''),
        name_label=_kid_text(name_label),
        staff_code=_kid_text(parsed['staff_code']),
        barcode_color=_kid_text(parsed['barcode_color']),
        name_color=_kid_text(parsed['name_color']),
        notes=_kid_text(parsed['notes']),
    )


def _stored_kid_values(existing, labels):
    return dict(
        site=_site_label(labels, existing.get('site_id')),
        department=_kid_text(existing.get('department')),
        name=_kid_text(existing.get('name')),
        employee_code=_kid_text(existing.get('employee_code')),
        status=_kid_text(existing.get('status')),
        service_start_date=_kid_text(existing.get('service_start_date')),
        left_date=_kid_text(existing.get('left_date')),
        name_label=_kid_text(existing.get('name_label')),
        staff_code=_kid_text(existing.get('staff_code')),
        barcode_color=_kid_text(existing.get('barcode_color')),
        name_color=_kid_text(existing.get('name_color')),
        notes=_kid_text(existing.get('notes')),
    )


def _existing_kid_row(row_no, kid, customer_name, site_name, before, after):
    changes = []
    for label, key in _EXISTING_KID_FIELDS:
        old = before.get(key) or ''
        new = after.get(key) or ''
        if old != new:
            changes.append(dict(field=label, before=old, after=new))
    return dict(
        row=row_no,
        kid=kid,
        customer_name=customer_name,
        site_name=site_name,
        existing_name=before.get('name') or '',
        new_name=after.get('name') or '',
        changed=bool(changes),
        changes=changes,
    )


def _parse_existing_kid_actions(value):
    """行ごとの既存KIDの扱い。未指定は空。値は update / skip だけ。"""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError('既存KIDの扱いを確認してください。')
    parsed = {}
    for kid, action in value.items():
        if not isinstance(kid, str) or not kid:
            raise ValueError('既存KIDの扱いを確認してください。')
        if action not in ('update', 'skip'):
            raise ValueError('既存KIDの扱いを確認してください。')
        parsed[kid] = action
    return parsed


def _existing_kid_choice(kid, changed, actions, policy):
    """変更なしは常に飛ばす。変更ありは行の指定を優先し、無ければ方針（既定は飛ばす）。"""
    if not changed:
        return 'skip'
    chosen = actions.get(kid)
    if chosen in ('update', 'skip'):
        return chosen
    if policy == 'update':
        return 'update'
    return 'skip'


def _existing_kid_preview(rows):
    changed_rows = [row for row in rows if row['changed']]
    same_rows = [row for row in rows if not row['changed']]
    shown_same = same_rows[:_EXISTING_KID_LIMIT]
    total = len(rows)
    changed = len(changed_rows)
    return dict(
        existing_kid_rows=changed_rows + shown_same,
        existing_kid_overflow=max(0, len(same_rows) - len(shown_same)),
        existing_kid_summary=dict(total=total, changed=changed, same=total - changed),
    )


def build_plan(path, data, table, master, org, *, site_map=None, existing_kid_policy='skip', existing_kid_actions=None, department_names=None, desk=None, employee_code_mode='auto'):
    if existing_kid_policy not in ('skip', 'update'):
        raise ValueError('既存KIDの扱いを確認してください。')
    kid_actions = _parse_existing_kid_actions(existing_kid_actions)
    employee_code_mode = _employee_code_mode(employee_code_mode)
    customers = data.get('customers') or []
    remembered = remembered_map(path)
    name_memory = remembered_department_names(path)
    old_codes = []
    seen_codes = set()
    for _, cells in table:
        code = cell_text(cells.get('顧客コード'))
        if code and code not in seen_codes:
            seen_codes.add(code)
            old_codes.append(code)

    assignments, sites = resolve_assignments(
        old_codes, master, org, customers, remembered, site_map=site_map, data=data,
    )
    name_departments = _resolved_customer_departments(old_codes, assignments, master, org, data)
    customer_map = {code: (assignments[code]['customer_id'] if assignments[code].get('site_id') else None) for code in old_codes}
    dept_states = {}
    dept_pending = {}

    errors = []
    actions = []
    deleted = 0
    skip_existing = 0
    skip_unmapped = 0
    unknown_types = Counter()
    notes_split = Counter()
    end_date_ignored = 0

    kid_counts = Counter()
    employee_rows = {}
    for row_no, cells in table:
        if is_deleted(cells.get('削除フラグ')):
            continue
        kid = cell_text(cells.get('KID'))
        if kid:
            kid_counts[kid] += 1
        old_code = cell_text(cells.get('顧客コード'))
        target_cid = customer_map.get(old_code)
        try:
            employee_code = _row_employee_code(
                cell_text(cells.get('個人コード')),
                cell_text(cells.get('個人名')),
                employee_code_mode,
            )
        except ValueError:
            continue
        if target_cid is not None and employee_code:
            employee_rows.setdefault((target_cid, employee_code), []).append(row_no)
    duplicate_kids = {kid for kid, n in kid_counts.items() if n > 1}
    duplicate_employees = {key for key, rows in employee_rows.items() if len(rows) > 1}
    employee_code_empty = 0
    code_departments = {}
    department_register = []
    register_seen = set()
    site_labels = _site_labels(org, assignments)
    existing_kid_matches = []

    with rental.connection(path) as c:
        for row_no, cells in table:
            if is_deleted(cells.get('削除フラグ')):
                deleted += 1
                continue

            kid = cell_text(cells.get('KID'))
            old_code = cell_text(cells.get('顧客コード'))
            personal = cell_text(cells.get('個人コード'))
            name = cell_text(cells.get('個人名'))
            original_department, department_origin = resolve_department(
                name_departments.get(old_code, ''),
                cell_text(cells.get('部署名')),
            )
            code_departments.setdefault(old_code, []).append((original_department, department_origin))
            service_code = cell_text(cells.get('契約区分'))
            set_code = cell_text(cells.get('セットコード'))
            move_to = cell_text(cells.get('移動先'))
            name_label = cell_text(cells.get('ネームラベル出力名'))
            fields = dict(
                old_customer_code=old_code,
                customer_name=(assignments.get(old_code) or {}).get('master_name') or '',
                kid=kid,
                name=name,
                personal_code=personal,
            )

            if not kid:
                errors.append(_wearer_error(row_no, 'KIDが空です', _personal_detail(personal), fields))
                continue
            if kid in duplicate_kids:
                errors.append(_wearer_error(row_no, 'ファイル内でKIDが重複しています', 'KID: %s' % kid, fields))
                continue
            if not name:
                errors.append(_wearer_error(row_no, '個人名が空です', _personal_detail(personal), fields))
                continue
            try:
                employee_code = _row_employee_code(personal, name, employee_code_mode)
            except ValueError:
                errors.append(_wearer_error(row_no, '管理番号が長すぎます', '個人コード: %s' % personal, fields))
                continue
            try:
                left = parse_left_flag(cells.get('退社フラグ'))
            except ValueError:
                errors.append(_wearer_error(
                    row_no, '退社フラグの値が解釈できません',
                    '退社フラグ: %s' % cell_text(cells.get('退社フラグ')),
                    fields, employee_code,
                ))
                continue
            try:
                service_start = as_day(cells.get('レンタル開始日'), 'レンタル開始日')
            except ValueError:
                errors.append(_wearer_error(
                    row_no, 'レンタル開始日が日付として解釈できません',
                    'レンタル開始日: %s' % cell_text(cells.get('レンタル開始日')),
                    fields, employee_code,
                ))
                continue
            try:
                end_date = as_day(cells.get('レンタル終了日'), 'レンタル終了日')
            except ValueError:
                errors.append(_wearer_error(
                    row_no, 'レンタル終了日が日付として解釈できません',
                    'レンタル終了日: %s' % cell_text(cells.get('レンタル終了日')),
                    fields, employee_code,
                ))
                continue
            now = datetime.now().isoformat(timespec='seconds')
            try:
                created_at = as_stamp(cells.get('データ作成日'), 'データ作成日', now)
                updated_at = as_stamp(cells.get('データ更新日'), 'データ更新日', now)
            except ValueError:
                errors.append(_wearer_error(
                    row_no, '作成日または更新日が解釈できません',
                    '作成日: %s ／ 更新日: %s' % (
                        cell_text(cells.get('データ作成日')),
                        cell_text(cells.get('データ更新日')),
                    ),
                    fields, employee_code,
                ))
                continue

            assign = assignments.get(old_code) or {}
            target_cid = assign.get('customer_id')
            site_id = assign.get('site_id')
            if target_cid is None or not site_id:
                skip_unmapped += 1
                continue
            department = effective_department_name(
                site_id, original_department, old_code, department_names, name_memory,
            )
            department, _dept_key, dept_status = _canon_department(
                desk, org, target_cid, site_id, department, dept_states, dept_pending,
            )
            if employee_code and (target_cid, employee_code) in duplicate_employees:
                errors.append(_wearer_error(
                    row_no, '同じ会社内で管理番号が重複しています',
                    '管理番号「%s」（個人コード: %s／重複行: %s）' % (
                        employee_code, personal,
                        _duplicate_row_text(employee_rows.get((target_cid, employee_code), [row_no])),
                    ),
                    fields, employee_code,
                ))
                continue

            existing = find_by_kid(c, kid)
            if existing:
                if existing['customer_id'] != target_cid:
                    errors.append(_wearer_error(
                        row_no, '既存の着用者と顧客が一致しません', 'KID: %s' % kid, fields, employee_code,
                    ))
                    continue
                file_site = _site_label(site_labels, site_id)
                match = _existing_kid_row(
                    row_no,
                    kid,
                    _customer_label(customers, target_cid),
                    file_site,
                    _stored_kid_values(existing, site_labels),
                    _file_kid_values(
                        cells,
                        name=name,
                        department=department,
                        employee_code=employee_code,
                        site_label=file_site,
                        left=left,
                        service_start=service_start,
                        end_date=end_date,
                        name_label=name_label,
                    ),
                )
                match['action'] = _existing_kid_choice(
                    kid, match['changed'], kid_actions, existing_kid_policy,
                )
                existing_kid_matches.append(match)
                if match['action'] == 'skip':
                    if department and dept_status and dept_status != '割当済み':
                        token = (target_cid, site_id, _compact_key(department))
                        if token not in register_seen:
                            register_seen.add(token)
                            department_register.append(dict(
                                customer_id=target_cid, site_id=site_id, name=department,
                            ))
                    skip_existing += 1
                    continue
            if employee_code:
                clash = c.execute(
                    "SELECT id,external_key FROM wearers WHERE customer_id=? AND employee_code=? AND IFNULL(employee_code,'')!=''",
                    (target_cid, employee_code),
                ).fetchone()
                if clash:
                    same = existing and clash['id'] == existing['id']
                    if not same:
                        errors.append(_wearer_error(
                            row_no, '既存の着用者と管理番号が衝突しています',
                            '管理番号「%s」（個人コード: %s／既存KID: %s）' % (
                                employee_code, personal, clash['external_key'] or '',
                            ),
                            fields, employee_code,
                        ))
                        continue
            if not employee_code:
                employee_code_empty += 1

            if service_code and service_code.upper() not in SERVICE_MAP:
                unknown_types[service_code] += 1

            # 新規・再取込とも、拠点・部署に一致する有効契約で置き換える。
            # 更新時は、使用中のCL貸与に付いている契約も残す。
            matched_contracts = wearer_import_contract_ids(
                c, data, target_cid, department, site_id=site_id, org=org,
                wearer_id=existing['id'] if existing else None,
            )

            notes = split_notes(cells.get('特記事項'))
            for key, used in notes['flags'].items():
                if used:
                    notes_split[key] += 1

            status = '退職' if left else '在籍'
            left_date = end_date if left else ''
            if not left and end_date:
                end_date_ignored += 1

            payload = dict(
                customer_id=target_cid,
                employee_code=employee_code,
                name=name,
                department=department,
                status=status,
                service_start_date=service_start,
                left_date=left_date,
                name_label=name_label,
                staff_code=notes['staff_code'],
                barcode_color=notes['barcode_color'],
                name_color=notes['name_color'],
                notes=notes['notes'],
                site_id=site_id,
                contract_ids=matched_contracts,
                external_key=EXTERNAL_PREFIX + kid,
            )
            if existing:
                payload['id'] = existing['id']
                payload['version'] = existing['version']
            legacy = dict(
                kid=kid,
                old_customer_code=old_code,
                set_code=set_code,
                move_to=move_to,
                personal_code=personal,
            )
            actions.append(dict(
                row=row_no,
                kind='update' if existing else 'new',
                payload=payload,
                legacy=legacy,
                created_at=created_at,
                updated_at=updated_at,
            ))
            if department and dept_status and dept_status != '割当済み':
                token = (target_cid, site_id, _compact_key(department))
                if token not in register_seen:
                    register_seen.add(token)
                    department_register.append(dict(
                        customer_id=target_cid, site_id=site_id, name=department,
                    ))

    source_wearers = Counter()
    source_codes = Counter()
    for code in old_codes:
        src = assignments[code]['source']
        bucket = {
            'auto_code': 'auto', 'auto_code_fuzzy': 'auto',
            'auto_name': 'auto', 'auto_name_fuzzy': 'auto', 'memory': 'auto',
            'manual': 'manual', 'ambiguous': 'ambiguous',
            'create_site': 'manual', 'create_company': 'manual',
            'none': 'none', 'no_master': 'none', 'no_name': 'none', 'conflict': 'none',
        }.get(src, 'none')
        source_codes[bucket] += 1
        count = sum(
            1 for _, cells in table
            if cell_text(cells.get('顧客コード')) == code and not is_deleted(cells.get('削除フラグ'))
        )
        source_wearers[bucket] += count

    nodes = {node.get('id'): node for node in (org.get('nodes') or []) if isinstance(node, dict)}
    summarized = {}
    for code in old_codes:
        assign = assignments.get(code) or {}
        site_id = assign.get('site_id')
        customer_id = assign.get('customer_id')
        mapped = customer_id is not None and bool(site_id)
        items = []
        seen_pairs = set()
        for original, source in code_departments.get(code) or [('', '')]:
            token = (source, _compact_key(original))
            if token in seen_pairs:
                continue
            seen_pairs.add(token)
            original_text = str(original or '').strip()
            if mapped:
                chosen = effective_department_name(
                    site_id, original_text, '' if original_text else code,
                    department_names, name_memory,
                )
                chosen, _key, status = _canon_department(
                    desk, org, customer_id, site_id, chosen, dept_states, dept_pending,
                )
            else:
                chosen = original_text
                status = ''
            items.append(dict(original=original_text, name=chosen, source=source, status=status))
        if not items:
            items.append(dict(original='', name='', source='', status=''))
        summarized[code] = items

    old_customers = []
    for code in old_codes:
        a = assignments[code]
        items = summarized[code]
        names = []
        for item in items:
            if item['name'] and item['name'] not in names:
                names.append(item['name'])
        origins = [item['source'] for item in items if item['source']]
        if origins and all(origin == origins[0] for origin in origins):
            origin = origins[0]
        elif origins:
            origin = DEPARTMENT_FROM_COLUMN
        else:
            origin = ''
        old_customers.append(dict(
            old_code=code,
            count=sum(1 for _, cells in table if cell_text(cells.get('顧客コード')) == code and not is_deleted(cells.get('削除フラグ'))),
            master_name=a.get('master_name') or '',
            store_name=store_name_from_customer(a.get('master_name') or ''),
            customer_id=a.get('customer_id'),
            site_id=a.get('site_id'),
            source=a.get('source') or 'none',
            similar=a.get('similar') or [],
            resolved_department=names[0] if len(names) == 1 else '',
            department_origin=origin,
            departments=[
                dict(original=item['original'], name=item['name'], source=item['source'])
                for item in items if item['original'] or item['name'] or item['source']
            ],
        ))

    pending_sites = {}
    for code in old_codes:
        created = (assignments.get(code) or {}).get('create')
        if created:
            pending_sites[created['pending_site_id']] = created
    grouped = {}
    name_edits = []
    for code in old_codes:
        assign = assignments.get(code) or {}
        site_id = assign.get('site_id')
        customer_id = assign.get('customer_id')
        if customer_id is None or not site_id:
            continue
        created = pending_sites.get(site_id)
        company = ''
        for customer in customers:
            if isinstance(customer, dict) and _same_customer(customer.get('id'), customer_id):
                company = customer.get('name') or ''
                break
        if not company and created:
            company = created.get('company_name') or ''
        bucket = grouped.setdefault(site_id, dict(
            customer_id=customer_id,
            customer_name=company,
            site_id=site_id,
            site_name=(nodes.get(site_id) or {}).get('name') or (created.get('site_name') if created else '') or '',
            rows=[],
        ))
        seen_inputs = {department_name_key(site_id, row['original'], row['old_code']) for row in bucket['rows']}
        for item in summarized[code]:
            original = item['original']
            old_code = '' if original else code
            identity = department_name_key(site_id, original, old_code)
            if identity in seen_inputs:
                continue
            seen_inputs.add(identity)
            shown = item['name']
            status = item['status']
            changed = department_name_changed(original, shown)
            if not shown:
                editable = True
                status = ''
            elif status == '割当済み' and not changed:
                editable = False
            else:
                editable = True
            bucket['rows'].append(dict(
                original=original,
                name=shown,
                old_code=old_code,
                source=item['source'],
                status=status,
                editable=editable,
            ))
            name_edits.append(dict(
                site_id=site_id, old_code=old_code, original=original, name=shown,
            ))
    department_groups = sorted(
        grouped.values(),
        key=lambda row: (row['customer_name'], row['site_name'], row['site_id']),
    )
    for group in department_groups:
        group['rows'].sort(key=lambda row: (row['original'] or row['old_code'], row['name']))
        library_names, assigned_names = _site_department_catalog(
            desk, org, group['customer_id'], group['site_id'], dept_states, dept_pending,
        )
        group['library_departments'] = library_names
        group['existing_departments'] = assigned_names
    versions = {}
    if desk is not None:
        versions = _department_tools()._versions_for(
            desk, org, [customer for customer in customers if isinstance(customer, dict)],
        )

    site_options = [
        dict(id=n['id'], name=n.get('name') or '', customer_id=n['customer_id'], office_code=n.get('office_code') or '')
        for n in sites
    ]
    counts = dict(
        rows=len(table),
        deleted=deleted,
        import_new=sum(1 for a in actions if a['kind'] == 'new'),
        import_update=sum(1 for a in actions if a['kind'] == 'update'),
        skip_existing_kid=skip_existing,
        skip_unmapped_customer=skip_unmapped,
        errors=len(errors),
        employee_code_empty=employee_code_empty,
        end_date_ignored_active=end_date_ignored,
        customer_master_deleted=master.get('deleted', 0),
        customer_master_conflicted=master.get('conflicted', 0),
        assign_auto_codes=source_codes['auto'],
        assign_ambiguous_codes=source_codes['ambiguous'],
        assign_none_codes=source_codes['none'],
        assign_manual_codes=source_codes['manual'],
        assign_auto_wearers=source_wearers['auto'],
        assign_ambiguous_wearers=source_wearers['ambiguous'],
        assign_none_wearers=source_wearers['none'],
        assign_manual_wearers=source_wearers['manual'],
    )
    create_companies = set()
    create_sites = set()
    for code in old_codes:
        created = (assignments.get(code) or {}).get('create')
        if not created:
            continue
        create_sites.add(created['pending_site_id'])
        if created['kind'] == 'company':
            create_companies.add(created['pending_customer_id'])
    create_departments = set()
    for group in department_groups:
        for row in group['rows']:
            if row.get('status') == '新規部署' and row.get('name'):
                create_departments.add((group['site_id'], _compact_key(row['name'])))
    creates = dict(
        companies=len(create_companies),
        sites=len(create_sites),
        departments=len(create_departments),
    )
    employee_codes = [
        dict(row=a['row'], employee_code=a['payload'].get('employee_code') or '')
        for a in actions
    ]
    kid_preview = _existing_kid_preview(existing_kid_matches)
    return dict(
        actions=actions,
        errors=errors[:200],
        error_overflow=max(0, len(errors) - 200),
        error_summary=_error_summary(errors),
        employee_codes=employee_codes[:200],
        employee_code_overflow=max(0, len(employee_codes) - 200),
        existing_kid_rows=kid_preview['existing_kid_rows'],
        existing_kid_overflow=kid_preview['existing_kid_overflow'],
        existing_kid_summary=kid_preview['existing_kid_summary'],
        counts=counts,
        unknown_service_types=[{'value': k, 'count': v} for k, v in sorted(unknown_types.items(), key=lambda x: (-x[1], x[0]))],
        old_customers=old_customers,
        site_map={code: _public_site_entry(assignments[code]) for code in old_codes},
        creates=creates,
        notes_split=dict(notes_split),
        existing_kid_policy=existing_kid_policy,
        employee_code_mode=employee_code_mode,
        customers=[{'id': x['id'], 'name': x['name'], 'customerCode': x.get('customerCode') or ''} for x in customers],
        sites=site_options,
        department_groups=department_groups,
        versions=versions,
        _department_register=department_register,
        _name_edits=name_edits,
        _site_creates=_unique_creates(assignments),
    )


def _require_customer_file(body):
    if not body.get('customer_file'):
        raise ValueError('顧客マスタ（Excel／CSV）も選んでください。')


def _persist_department_names(path, edits):
    if not edits:
        return
    with rental.connection(path) as c:
        save_department_name_map(c, edits)
        c.commit()


def preview(path, data, body, *, org, desk=None):
    _require_customer_file(body)
    blob, _sheet, table = read_table(body.get('file'), body.get('filename', ''))
    customer_blob, master = parse_customer_master(body.get('customer_file'), body.get('customer_filename', ''))
    plan = build_plan(
        path, data, table, master, org,
        site_map=body.get('site_map'),
        existing_kid_policy=body.get('existing_kid_policy') or 'skip',
        existing_kid_actions=body.get('existing_kid_actions'),
        department_names=parse_department_names(body),
        desk=desk,
        employee_code_mode=body.get('employee_code_mode') or 'auto',
    )
    plan.pop('actions', None)
    plan.pop('_department_register', None)
    plan.pop('_name_edits', None)
    plan.pop('_site_creates', None)
    plan['file_hash'] = file_hash(blob)
    plan['customer_file_hash'] = file_hash(customer_blob)
    plan['max_bytes'] = MAX_BYTES
    return plan


def backup_rental(path, backup_dir, prefix='rental-before-legacy-import'):
    from migration import _online_backup
    if not isinstance(prefix, str) or not re.fullmatch(r'[A-Za-z0-9._-]+', prefix):
        raise ValueError('バックアップ名を確認してください。')
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    dest = backup_dir / f'{prefix}-{stamp}.sqlite3'
    n = 2
    while dest.exists():
        dest = backup_dir / f'{prefix}-{stamp}-{n}.sqlite3'
        n += 1
    _online_backup(path, dest)
    return str(dest)


def _org_payload(org):
    return dict(
        nodes=copy.deepcopy(org.get('nodes') or []),
        customer_scopes=copy.deepcopy(org.get('customer_scopes') or []),
        staff_scopes=copy.deepcopy(org.get('staff_scopes') or []),
        request_pages=copy.deepcopy(org.get('request_pages') or []),
        staff_scope_settings=copy.deepcopy(org.get('staff_scope_settings') or []),
    )


def _user_staff_id(user):
    """ログイン中の利用者ID。dict でも sqlite3.Row でも読む。Row には .get がない。"""
    if user is None:
        return None
    try:
        value = user['id']
    except (KeyError, IndexError, TypeError, AttributeError):
        return None
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _staff_allow(org, user):
    ids = set()
    uid = _user_staff_id(user)
    if uid is not None:
        ids.add(uid)
    for scope in org.get('staff_scopes') or []:
        if isinstance(scope, dict) and isinstance(scope.get('user_id'), int) and not isinstance(scope.get('user_id'), bool):
            ids.add(scope['user_id'])
    return ids


def _customer_id_set(data, extra=()):
    ids = set()
    for customer in (data or {}).get('customers') or []:
        if isinstance(customer, dict) and isinstance(customer.get('id'), int) and not isinstance(customer.get('id'), bool):
            ids.add(customer['id'])
    for cid in extra:
        if isinstance(cid, int) and not isinstance(cid, bool):
            ids.add(cid)
    return ids


def _import_stock():
    """在庫の顧客台帳。サーバー起動前の取り込みからも stock-desk を読めるようにする。"""
    try:
        import stock
        return stock
    except ImportError:
        root = Path(__file__).resolve().parents[1] / 'stock-desk'
        if str(root) not in sys.path:
            sys.path.append(str(root))
        import stock
        return stock


def _insert_company(stock_path, name):
    stock = _import_stock()
    with closing(stock.connect(stock_path)) as connection:
        connection.execute('BEGIN IMMEDIATE')
        try:
            row = stock.save_customer(connection, dict(name=name, active=True))
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        return int(row['id'])


def _delete_companies(stock_path, ids):
    if not ids or not stock_path:
        return
    stock = _import_stock()
    with closing(stock.connect(stock_path)) as connection:
        connection.execute('BEGIN IMMEDIATE')
        try:
            for cid in ids:
                connection.execute('DELETE FROM customers WHERE id=?', (cid,))
            connection.commit()
        except Exception:
            connection.rollback()
            raise


def _prevalidate_new_departments(desk, data, org, register):
    if desk is None or not register:
        return
    tools = _department_tools()
    import web_requests
    grouped = {}
    for row in register:
        grouped.setdefault(row['customer_id'], []).append(row['name'])
    for customer_id, names in grouped.items():
        if isinstance(customer_id, int) and not isinstance(customer_id, bool) and customer_id > 0:
            _base, lib, by_key, _selections = tools._library_state(desk, org, customer_id)
            validate_id = customer_id
        else:
            lib = dict(draft=web_requests.default_config())
            by_key = {}
            validate_id = 0
        keys = set()
        fresh = []
        for name in names:
            key = _compact_key(name)
            if not key or key in by_key or key in keys:
                continue
            keys.add(key)
            fresh.append(name)
        tools._check_limits(lib, keys)
        if fresh:
            tools._dry_run_validate(desk, data, org, validate_id, lib, fresh)


def _existing_version_customers(creates, register):
    ids = []
    seen = set()

    def add(customer_id):
        if isinstance(customer_id, bool) or not isinstance(customer_id, int) or customer_id <= 0 or customer_id in seen:
            return
        seen.add(customer_id)
        ids.append(customer_id)

    for item in creates:
        if item.get('kind') == 'site':
            add(item.get('customer_id'))
    for row in register:
        add(row.get('customer_id'))
    return ids


def _commit_site_creates(desk, stock_path, user, org, data, creates):
    live = orgs.read(desk)
    if live.get('version') != org.get('version'):
        raise ValueError('部署・組織が更新されています。もう一度プレビューしてください。')
    snapshot = _org_payload(live)
    customer_map = {}
    created_ids = []
    try:
        for item in creates:
            if item['kind'] != 'company' or item['pending_customer_id'] in customer_map:
                continue
            if not stock_path:
                raise ValueError('会社の作成に必要な顧客台帳がありません。')
            customer_map[item['pending_customer_id']] = _insert_company(stock_path, item['company_name'])
            created_ids.append(customer_map[item['pending_customer_id']])
        payload = _org_payload(live)
        nodes = payload['nodes']
        company_node_ids = {}
        for item in creates:
            if item['kind'] != 'company' or item['pending_customer_id'] in company_node_ids:
                continue
            real = customer_map[item['pending_customer_id']]
            node_id = str(uuid.uuid4())
            nodes.append(dict(
                id=node_id, parent_id=None, kind='company', name=item['company_name'],
                customer_id=real, site_type='',
            ))
            company_node_ids[item['pending_customer_id']] = node_id
        site_by_pending = {}
        for item in creates:
            if item['kind'] == 'company':
                real_customer = customer_map[item['pending_customer_id']]
                parent_id = company_node_ids[item['pending_customer_id']]
            else:
                roots = _company_nodes(live, item['customer_id'])
                if len(roots) != 1:
                    raise ValueError('会社の組織が見つかりません。')
                real_customer = item['customer_id']
                parent_id = roots[0]['id']
            site_id = str(uuid.uuid4())
            node = dict(
                id=site_id, parent_id=parent_id, kind='site', name=item['site_name'],
                customer_id=real_customer, site_type='事業所', office_code=item.get('office_code') or '',
            )
            nodes.append(node)
            site_by_pending[item['pending_site_id']] = dict(
                customer_id=real_customer, site_id=site_id, name=item['site_name'],
                office_code=item.get('office_code') or '',
            )
        customer_ids = _customer_id_set(data, customer_map.values())
        staff = _staff_allow(live, user)
        accounts = {row[0] for row in desk.execute('SELECT id FROM customer_accounts')}
        orgs.validate(payload, customer_ids, staff, accounts)
        orgs.save(desk, payload, live['version'], customer_ids, staff, user)
    except Exception:
        _delete_companies(stock_path, created_ids)
        raise
    return customer_map, site_by_pending, created_ids, snapshot


def _restore_org(desk, user, data, snapshot):
    live = orgs.read(desk)
    orgs.save(
        desk, snapshot, live['version'], _customer_id_set(data), _staff_allow(snapshot, user), user,
    )


def _rewrite_created_ids(plan, customer_map, site_by_pending):
    def pair(customer_id, site_id):
        if isinstance(site_id, str) and site_id in site_by_pending:
            real = site_by_pending[site_id]
            return real['customer_id'], real['site_id']
        if isinstance(customer_id, int) and not isinstance(customer_id, bool) and customer_id < 0:
            return customer_map[customer_id], site_id
        return customer_id, site_id

    for action in plan.get('actions') or []:
        payload = action.get('payload') or {}
        customer_id, site_id = pair(payload.get('customer_id'), payload.get('site_id'))
        payload['customer_id'] = customer_id
        payload['site_id'] = site_id
    for row in plan.get('_department_register') or []:
        customer_id, site_id = pair(row.get('customer_id'), row.get('site_id'))
        row['customer_id'] = customer_id
        row['site_id'] = site_id
    for edit in plan.get('_name_edits') or []:
        site_id = edit.get('site_id')
        if isinstance(site_id, str) and site_id in site_by_pending:
            edit['site_id'] = site_by_pending[site_id]['site_id']
    for code, entry in list((plan.get('site_map') or {}).items()):
        if not isinstance(entry, dict):
            continue
        customer_id, site_id = pair(entry.get('customer_id'), entry.get('site_id'))
        plan['site_map'][code] = dict(customer_id=customer_id, site_id=site_id)


def _remember_created(data, creates, customer_map, site_by_pending):
    customers = list(data.get('customers') or [])
    sites = list(data.get('sites') or [])
    known_customers = {customer.get('id') for customer in customers if isinstance(customer, dict)}
    known_sites = {site.get('id') for site in sites if isinstance(site, dict)}
    for item in creates:
        if item['kind'] != 'company':
            continue
        real = customer_map[item['pending_customer_id']]
        if real in known_customers:
            continue
        customers.append(dict(id=real, name=item['company_name'], customerCode=''))
        known_customers.add(real)
    for real in site_by_pending.values():
        if real['site_id'] in known_sites:
            continue
        sites.append(dict(
            id=real['site_id'], name=real['name'], customer_id=real['customer_id'],
            office_code=real.get('office_code') or '',
        ))
        known_sites.add(real['site_id'])
    data['customers'] = customers
    data['sites'] = sites


def _refresh_department_contracts(path, data, plan, org):
    """拠点作成後の実IDで、着用者へ付ける契約を引き直す。"""
    actions = plan.get('actions') or []
    if not actions:
        return
    with rental.connection(path) as c:
        for item in actions:
            payload = item.get('payload') or {}
            payload['contract_ids'] = wearer_import_contract_ids(
                c, data, payload.get('customer_id'), payload.get('department') or '',
                site_id=payload.get('site_id'), org=org,
                wearer_id=payload.get('id'),
            )


def _collect_import_contract_changes(changes, result):
    change = (result or {}).get('contract_change')
    if change:
        changes.append(change)


def _import_planned_wearers(path, data, user, plan, *, org=None):
    actions = plan.get('actions') or []
    changes = []
    with rental.connection(path) as connection:
        connection.execute('BEGIN IMMEDIATE')
        try:
            for item in actions:
                result = rental.import_wearer_on_connection(
                    connection, data, user, item['payload'],
                    created_at=item['created_at'], updated_at=item['updated_at'], legacy=item['legacy'],
                    org=org,
                )
                _collect_import_contract_changes(changes, result)
            mapped = {
                code: entry for code, entry in (plan.get('site_map') or {}).items()
                if entry and entry.get('customer_id') is not None and entry.get('site_id')
            }
            save_site_map(connection, mapped)
            connection.commit()
        except sqlite3.IntegrityError as error:
            connection.rollback()
            raise ValueError('管理番号・KID・外部キーが重複していないか確認してください。') from error
        except Exception:
            connection.rollback()
            raise
    return len(actions), changes


def _apply_with_creates(path, data, user, body, plan, *, backup_dir, org, desk, digest, customer_digest, stock_path):
    creates = plan.get('_site_creates') or []
    register = list(plan.get('_department_register') or [])
    edits = plan.get('_name_edits') or []
    actions = plan.get('actions') or []
    if desk is None:
        raise ValueError('拠点の作成に必要な組織データがありません。')
    if any(item['kind'] == 'company' for item in creates) and not stock_path:
        raise ValueError('会社の作成に必要な顧客台帳がありません。')
    version_customers = _existing_version_customers(creates, register)
    if version_customers:
        if not isinstance(body.get('versions'), dict):
            raise ValueError('部署・組織が更新されています。もう一度プレビューしてください。')
        list(_department_tools()._require_versions(desk, org, body.get('versions'), version_customers))
    elif body.get('versions'):
        live = orgs.read(desk)
        for block in body.get('versions').values():
            if isinstance(block, dict) and block.get('organization_version') != live.get('version'):
                raise ValueError('部署・組織が更新されています。もう一度プレビューしてください。')
            break
    _prevalidate_new_departments(desk, data, org, register)
    backup_path = backup_rental(path, backup_dir) if actions else ''
    customer_map, site_by_pending, created_ids, snapshot = _commit_site_creates(
        desk, stock_path, user, org, data, creates,
    )
    try:
        _rewrite_created_ids(plan, customer_map, site_by_pending)
        _remember_created(data, creates, customer_map, site_by_pending)
        fresh = orgs.read(desk)
        _refresh_department_contracts(path, data, plan, fresh)
        prepared = None
        rows = plan.get('_department_register') or []
        if rows:
            customer_ids = []
            seen = set()
            for row in rows:
                if row['customer_id'] in seen:
                    continue
                seen.add(row['customer_id'])
                customer_ids.append(row['customer_id'])
            versions = _department_tools()._versions_for(
                desk, fresh, [dict(id=customer_id) for customer_id in customer_ids],
            )
            prepared = _department_tools().prepare_department_registration(
                desk, data, fresh, versions, rows,
            )
        changes = []
        if actions:
            _saved, changes = _import_planned_wearers(path, data, user, plan, org=fresh)
        elif plan.get('site_map'):
            with rental.connection(path) as connection:
                connection.execute('BEGIN IMMEDIATE')
                try:
                    mapped = {
                        code: entry for code, entry in (plan.get('site_map') or {}).items()
                        if entry and entry.get('customer_id') is not None and entry.get('site_id')
                    }
                    save_site_map(connection, mapped)
                    connection.commit()
                except Exception:
                    connection.rollback()
                    raise
    except Exception as error:
        try:
            _restore_org(desk, user, data, snapshot)
            _delete_companies(stock_path, created_ids)
        except Exception:
            raise error
        raise
    # 部署の書き込みは着用者が確定してから。失敗時に部署枠だけ残さない。
    if prepared:
        _department_tools().write_department_registration(desk, data, fresh, user, prepared)
    _persist_department_names(path, plan.get('_name_edits') or edits)
    return dict(
        ok=True, saved=len(actions), counts=plan['counts'], file_hash=digest,
        customer_file_hash=customer_digest, backup=backup_path, versions=plan.get('versions') or {},
        contract_changes=changes,
    )


def apply(path, data, user, body, *, backup_dir, org, desk=None, stock_path=None):
    if body.get('confirm') is not True:
        raise ValueError('プレビューを確認してから取り込んでください。')
    _require_customer_file(body)
    blob, _sheet, table = read_table(body.get('file'), body.get('filename', ''))
    customer_blob, master = parse_customer_master(body.get('customer_file'), body.get('customer_filename', ''))
    digest = file_hash(blob)
    customer_digest = file_hash(customer_blob)
    if not isinstance(body.get('file_hash'), str) or body.get('file_hash') != digest:
        raise ValueError('ファイルがプレビュー時と違います。もう一度プレビューしてください。')
    if not isinstance(body.get('customer_file_hash'), str) or body.get('customer_file_hash') != customer_digest:
        raise ValueError('顧客マスタがプレビュー時と違います。もう一度プレビューしてください。')
    policy = body.get('existing_kid_policy') or 'skip'
    plan = build_plan(
        path, data, table, master, org,
        site_map=body.get('site_map'), existing_kid_policy=policy,
        existing_kid_actions=body.get('existing_kid_actions'),
        department_names=parse_department_names(body), desk=desk,
        employee_code_mode=body.get('employee_code_mode') or 'auto',
    )
    expected = body.get('expected') or {}
    for key in ('import_new', 'import_update', 'errors'):
        if expected.get(key) != plan['counts'].get(key):
            raise ValueError('プレビューと内容が変わりました。もう一度プレビューしてください。')
    actions = plan['actions']
    register = plan.get('_department_register') or []
    edits = plan.get('_name_edits') or []
    if plan.get('_site_creates'):
        return _apply_with_creates(
            path, data, user, body, plan,
            backup_dir=backup_dir, org=org, desk=desk,
            digest=digest, customer_digest=customer_digest, stock_path=stock_path,
        )
    prepared = None
    if desk is not None and register:
        prepared = _department_tools().prepare_department_registration(
            desk, data, org, body.get('versions'), register,
        )
    if not actions:
        if prepared:
            _department_tools().write_department_registration(desk, data, org, user, prepared)
        _persist_department_names(path, edits)
        return dict(
            ok=True, saved=0, counts=plan['counts'], file_hash=digest,
            customer_file_hash=customer_digest, backup='', versions=plan.get('versions') or {},
            contract_changes=[],
        )

    backup_path = backup_rental(path, backup_dir)
    changes = []
    with rental.connection(path) as c:
        c.execute('BEGIN IMMEDIATE')
        try:
            for item in actions:
                result = rental.import_wearer_on_connection(
                    c, data, user, item['payload'],
                    created_at=item['created_at'], updated_at=item['updated_at'], legacy=item['legacy'],
                    org=org,
                )
                _collect_import_contract_changes(changes, result)
            mapped = {
                code: entry for code, entry in (plan.get('site_map') or {}).items()
                if entry and entry.get('customer_id') is not None and entry.get('site_id')
            }
            save_site_map(c, mapped)
            c.commit()
        except sqlite3.IntegrityError as error:
            c.rollback()
            raise ValueError('管理番号・KID・外部キーが重複していないか確認してください。') from error
        except Exception:
            c.rollback()
            raise
    if prepared:
        _department_tools().write_department_registration(desk, data, org, user, prepared)
    _persist_department_names(path, edits)
    return dict(
        ok=True, saved=len(actions), counts=plan['counts'], file_hash=digest,
        customer_file_hash=customer_digest, backup=backup_path, versions=plan.get('versions') or {},
        contract_changes=changes,
    )
