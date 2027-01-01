"""サイズ表作成（主管理者・現場２・現場３専用）。DB保存・一覧・Excel出力・Excel取込を担当。"""
from __future__ import annotations

import base64
import io
import json
import posixpath
import re
import sqlite3
import time
import unicodedata
import uuid
import zipfile
import zlib
from datetime import datetime
from urllib.parse import quote
from xml.etree import ElementTree as ET

MAX_ROWS = 500
MAX_PRODUCTS = 30
MAX_TEXT = 200
MAX_IMPORT_BYTES = 8_000_000
MAX_IMPORT_B64 = 11_000_000
MAX_IMPORT_ROWS = MAX_ROWS + 50
MAX_IMPORT_COLS = 200
MAX_IMPORT_MERGES = 5000
MAX_IMPORT_MERGE_AREA = 20000
MAX_TITLE = 120
MAX_CUSTOMER = 100
MAX_DEPARTMENT = 100
MAX_MANAGEMENT = 60
MAX_NAME = 100
MAX_EMPLOYEE = 60
MAX_NOTE = 200
MAX_PRODUCT_NAME = 60
MAX_ITEM = 60
MAX_QTY = 20
MAX_LOGS = 5000
LOG_ACTION_LABELS = {
    'create': '新規作成',
    'update': '更新',
    'delete': '削除',
}
ROW_FIELD_LABELS = (
    ('customer', '顧客'),
    ('department', '部署'),
    ('managementNo', '管理番号'),
    ('name', '氏名'),
    ('employeeCode', '社員コード'),
    ('note', '備考'),
)


def _require(user):
    if not user or user['must_change']:
        return 401, {'error': 'ログインし直してください。'}
    if user['role'] not in ('owner', 'floor2', 'floor3'):
        return 403, {'error': '主管理者・現場２・現場３だけが利用できます。'}
    return None


def schema(c):
    c.execute(
        '''CREATE TABLE IF NOT EXISTS size_sheets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            customer TEXT NOT NULL DEFAULT '',
            site TEXT NOT NULL DEFAULT '',
            products_json TEXT NOT NULL DEFAULT '[]',
            rows_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT '',
            updated_by TEXT NOT NULL DEFAULT ''
        )'''
    )
    c.execute(
        '''CREATE TABLE IF NOT EXISTS size_sheet_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sheet_id INTEGER,
            sheet_title TEXT NOT NULL DEFAULT '',
            action TEXT NOT NULL,
            actor_id INTEGER,
            actor_name TEXT NOT NULL DEFAULT '',
            actor_login TEXT NOT NULL DEFAULT '',
            at TEXT NOT NULL DEFAULT '',
            changes_json TEXT NOT NULL DEFAULT '[]'
        )'''
    )
    c.execute(
        'CREATE INDEX IF NOT EXISTS size_sheet_logs_sheet_id ON size_sheet_logs(sheet_id, id DESC)'
    )
    _ensure_site_column(c)
    c.execute(
        '''CREATE TABLE IF NOT EXISTS size_sheet_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL DEFAULT ''
        )'''
    )


def _table_columns(c, table):
    return {row[1] for row in c.execute(f'PRAGMA table_info({table})')}


def _ensure_site_column(c):
    cols = _table_columns(c, 'size_sheets')
    if 'site' not in cols:
        c.execute("ALTER TABLE size_sheets ADD COLUMN site TEXT NOT NULL DEFAULT ''")


def _new_row_id():
    return uuid.uuid4().hex


def migrate_row_ids(c):
    """古い行へ安定した rowId を一度だけ付ける。読み取り処理からは呼ばない。"""
    c.execute(
        '''CREATE TABLE IF NOT EXISTS size_sheet_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL DEFAULT ''
        )'''
    )
    done = c.execute("SELECT value FROM size_sheet_meta WHERE key='row_ids_migrated'").fetchone()
    if done and str(done[0] if not isinstance(done, sqlite3.Row) else done['value']) == '1':
        return
    started = False
    last_error = None
    if not getattr(c, 'in_transaction', False):
        for _attempt in range(8):
            try:
                c.execute('BEGIN IMMEDIATE')
                started = True
                last_error = None
                break
            except sqlite3.OperationalError as exc:
                message = str(exc).lower()
                if 'locked' not in message and 'busy' not in message:
                    raise
                last_error = exc
                time.sleep(0.05)
        if not started:
            raise last_error or sqlite3.OperationalError('database is locked')
    try:
        done = c.execute("SELECT value FROM size_sheet_meta WHERE key='row_ids_migrated'").fetchone()
        if done and str(done[0] if not isinstance(done, sqlite3.Row) else done['value']) == '1':
            if started:
                c.commit()
            return
        _ensure_row_ids(c)
        c.execute(
            "INSERT OR REPLACE INTO size_sheet_meta(key, value) VALUES('row_ids_migrated', '1')"
        )
        if started:
            c.commit()
    except Exception:
        if started:
            c.rollback()
        raise


def _ensure_row_ids(c):
    rows = c.execute('SELECT id, products_json, rows_json FROM size_sheets').fetchall()
    for row in rows:
        raw_rows = _parse_json(row['rows_json'], [])
        if not isinstance(raw_rows, list):
            continue
        seen = set()
        needs = False
        for item in raw_rows:
            if not isinstance(item, dict):
                continue
            rid = _clean(item.get('rowId') or item.get('row_id'), 40)
            if not rid or rid in seen:
                needs = True
                break
            seen.add(rid)
        if not needs:
            continue
        products = _normalize_products(_parse_json(row['products_json'], []))
        normalized = _normalize_rows(raw_rows, len(products), assign_ids=True)
        c.execute(
            'UPDATE size_sheets SET rows_json=? WHERE id=?',
            (json.dumps(normalized, ensure_ascii=False), row['id']),
        )


def _clean(val, limit=MAX_TEXT) -> str:
    if val is None:
        return ''
    return str(val).replace('\u3000', ' ').replace('\u00a0', ' ').strip()[:limit]


def _combine_mgmt_name(management_no: str, name: str) -> str:
    m = _clean(management_no)
    n = _clean(name)
    if m and n:
        return f'{m} {n}'
    return m or n


def _normalize_products(raw) -> list[str]:
    out = []
    if isinstance(raw, list):
        for item in raw[:MAX_PRODUCTS]:
            label = _clean(item, 60)
            out.append(label or f'商品{len(out) + 1}')
    if not out:
        out = ['商品1', '商品2', '商品3']
    return out


def _normalize_rows(raw, product_count: int, assign_ids=True) -> list[dict]:
    out = []
    if not isinstance(raw, list):
        return out
    seen = set()
    for entry in raw[:MAX_ROWS]:
        if not isinstance(entry, dict):
            continue
        items_raw = entry.get('items')
        items = []
        if isinstance(items_raw, list):
            for i in range(product_count):
                items.append(_clean(items_raw[i] if i < len(items_raw) else '', 60))
        else:
            items = [''] * product_count
        qtys_raw = entry.get('qtys')
        qtys = []
        if isinstance(qtys_raw, list):
            for i in range(product_count):
                qtys.append(_clean(qtys_raw[i] if i < len(qtys_raw) else '', 20))
        else:
            qtys = [''] * product_count
        row_id = _clean(entry.get('rowId') or entry.get('row_id'), 40)
        if assign_ids:
            if not row_id or row_id in seen:
                row_id = _new_row_id()
            seen.add(row_id)
        row = {
            'customer': _clean(entry.get('customer'), 100),
            'department': _clean(entry.get('department'), 100),
            'managementNo': _clean(entry.get('managementNo'), 60),
            'name': _clean(entry.get('name'), 100),
            'items': items,
            'qtys': qtys,
            'employeeCode': _clean(entry.get('employeeCode'), 60),
            'note': _clean(entry.get('note'), 200),
            'strike': _row_has_strike(entry),
        }
        if row_id:
            row['rowId'] = row_id
        out.append(row)
    return out


def _is_filled_row(row: dict) -> bool:
    if any(row.get(k) for k in ('customer', 'department', 'managementNo', 'name', 'employeeCode', 'note')):
        return True
    items = row.get('items')
    if isinstance(items, list) and any(bool(x) for x in items):
        return True
    qtys = row.get('qtys')
    return isinstance(qtys, list) and any(bool(x) for x in qtys)


def _row_has_strike(row) -> bool:
    if not isinstance(row, dict):
        return False
    val = row.get('strike')
    return val is True or val == 1


_DRAWING_NS = 'http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing'
_REL_NS = 'http://schemas.openxmlformats.org/package/2006/relationships'
_OFFICE_REL_NS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
_DRAWING_REL_TYPE = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing'
_DRAWING_CONTENT_TYPE = 'application/vnd.openxmlformats-officedocument.drawing+xml'


def _strike_line_drawing_xml(strike_rows: list[int], note_col_1based: int) -> str:
    """横線付き行に、左端から社員番号右端までの一本線を置く drawing XML。"""
    note_col_0 = note_col_1based - 1
    anchors = []
    for i, excel_row in enumerate(strike_rows, start=1):
        row_0 = excel_row - 1
        shape_id = i + 1
        anchors.append(
            '<xdr:twoCellAnchor editAs="twoCell">'
            '<xdr:from>'
            f'<xdr:col>0</xdr:col><xdr:colOff>0</xdr:colOff>'
            f'<xdr:row>{row_0}</xdr:row><xdr:rowOff>0</xdr:rowOff>'
            '</xdr:from>'
            '<xdr:to>'
            f'<xdr:col>{note_col_0}</xdr:col><xdr:colOff>0</xdr:colOff>'
            f'<xdr:row>{excel_row}</xdr:row><xdr:rowOff>0</xdr:rowOff>'
            '</xdr:to>'
            '<xdr:sp>'
            '<xdr:nvSpPr>'
            f'<xdr:cNvPr id="{shape_id}" name="横線 {excel_row}"/>'
            '<xdr:cNvSpPr/>'
            '</xdr:nvSpPr>'
            '<xdr:spPr>'
            '<a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/></a:xfrm>'
            '<a:custGeom>'
            '<a:avLst/><a:gdLst/><a:ahLst/><a:cxnLst/>'
            '<a:rect l="l" t="t" r="r" b="b"/>'
            '<a:pathLst>'
            '<a:path w="1000" h="1000" fill="none" stroke="1">'
            '<a:moveTo><a:pt x="0" y="500"/></a:moveTo>'
            '<a:lnTo><a:pt x="1000" y="500"/></a:lnTo>'
            '</a:path>'
            '</a:pathLst>'
            '</a:custGeom>'
            '<a:noFill/>'
            '<a:ln w="12700" cap="flat">'
            '<a:solidFill><a:srgbClr val="1A1A1A"/></a:solidFill>'
            '<a:prstDash val="solid"/>'
            '</a:ln>'
            '</xdr:spPr>'
            '<xdr:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="ja-JP"/></a:p></xdr:txBody>'
            '</xdr:sp>'
            '<xdr:clientData/>'
            '</xdr:twoCellAnchor>'
        )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<xdr:wsDr xmlns:xdr="{_DRAWING_NS}" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        + ''.join(anchors)
        + '</xdr:wsDr>'
    )


def _next_rel_id(rels_xml: str) -> str:
    used = set()
    for part in rels_xml.split('Id="')[1:]:
        used.add(part.split('"', 1)[0])
    n = 1
    while f'rId{n}' in used:
        n += 1
    return f'rId{n}'


def _xlsx_with_strike_lines(xlsx_bytes: bytes, strike_rows: list[int], note_col_1based: int) -> bytes:
    if not strike_rows:
        return xlsx_bytes

    src = zipfile.ZipFile(io.BytesIO(xlsx_bytes), 'r')
    drawing_xml = _strike_line_drawing_xml(strike_rows, note_col_1based)
    sheet_name = 'xl/worksheets/sheet1.xml'
    rels_name = 'xl/worksheets/_rels/sheet1.xml.rels'
    drawing_name = 'xl/drawings/drawing1.xml'

    sheet_xml = src.read(sheet_name).decode('utf-8')
    if 'xmlns:r=' not in sheet_xml:
        sheet_xml = sheet_xml.replace(
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"',
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            f'xmlns:r="{_OFFICE_REL_NS}"',
            1,
        )

    if rels_name in src.namelist():
        rels_xml = src.read(rels_name).decode('utf-8')
        rel_id = _next_rel_id(rels_xml)
        rels_xml = rels_xml.replace(
            '</Relationships>',
            f'<Relationship Id="{rel_id}" Type="{_DRAWING_REL_TYPE}" Target="../drawings/drawing1.xml"/>'
            '</Relationships>',
            1,
        )
    else:
        rel_id = 'rId1'
        rels_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<Relationships xmlns="{_REL_NS}">'
            f'<Relationship Id="{rel_id}" Type="{_DRAWING_REL_TYPE}" Target="../drawings/drawing1.xml"/>'
            '</Relationships>'
        )

    if '<drawing ' not in sheet_xml:
        sheet_xml = sheet_xml.replace('</worksheet>', f'<drawing r:id="{rel_id}"/></worksheet>', 1)

    ctypes = src.read('[Content_Types].xml').decode('utf-8')
    override = f'<Override PartName="/{drawing_name}" ContentType="{_DRAWING_CONTENT_TYPE}"/>'
    if override not in ctypes:
        ctypes = ctypes.replace('</Types>', override + '</Types>', 1)

    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', compression=zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            data = src.read(info.filename)
            if info.filename == sheet_name:
                data = sheet_xml.encode('utf-8')
            elif info.filename == '[Content_Types].xml':
                data = ctypes.encode('utf-8')
            elif info.filename == rels_name:
                data = rels_xml.encode('utf-8')
            dst.writestr(info, data)
        if rels_name not in src.namelist():
            dst.writestr(rels_name, rels_xml.encode('utf-8'))
        dst.writestr(drawing_name, drawing_xml.encode('utf-8'))
    src.close()
    return out.getvalue()


def _trim_trailing_empty(rows: list[dict]) -> list[dict]:
    last = -1
    for i, r in enumerate(rows):
        if _is_filled_row(r):
            last = i
    return rows[: last + 1] if last >= 0 else []


def _parse_json(text, fallback):
    try:
        return json.loads(text or '')
    except (TypeError, json.JSONDecodeError):
        return fallback


def _user_val(user, key, default=''):
    if user is None:
        return default
    try:
        val = user[key]
    except (KeyError, IndexError, TypeError):
        return default
    return default if val is None else val


def _actor_fields(user):
    actor_id = _user_val(user, 'id', None)
    try:
        actor_id = int(actor_id) if actor_id is not None and actor_id != '' else None
    except (TypeError, ValueError):
        actor_id = None
    name = _clean(_user_val(user, 'name', ''), 80)
    login = _clean(_user_val(user, 'login', ''), 80)
    if login.startswith('*name:'):
        login = ''
    if not name:
        name = login
    return actor_id, name, login


def _change(place, before, after):
    return {
        'place': place,
        'before': '' if before is None else str(before),
        'after': '' if after is None else str(after),
    }


def _row_ident(row):
    if not row:
        return ''
    mgmt = _clean(row.get('managementNo'), 60)
    name = _clean(row.get('name'), 100)
    if mgmt and name:
        return f'{mgmt} {name}'
    return mgmt or name


def _row_place(idx, before_row, after_row):
    n = idx + 1
    ident = _row_ident(after_row) or _row_ident(before_row)
    if ident:
        mgmt = _clean((after_row or before_row or {}).get('managementNo'), 60)
        if mgmt:
            return f'{n}行目（管理番号 {ident}）'
        return f'{n}行目（{ident}）'
    return f'{n}行目'


def _row_summary(row):
    if not row:
        return ''
    ident = _row_ident(row)
    customer = _clean(row.get('customer'), 100)
    if ident and customer:
        return f'{ident} / {customer}'
    return ident or customer or ('入力あり' if _is_filled_row(row) else '')


def _prod_label(products, idx):
    if isinstance(products, list) and idx < len(products) and products[idx]:
        return str(products[idx])
    return f'商品{idx + 1}'


def _cell_list(row, key, count):
    raw = (row or {}).get(key) if row else None
    out = []
    for i in range(count):
        if isinstance(raw, list) and i < len(raw):
            out.append(_clean(raw[i], 60 if key == 'items' else 20))
        else:
            out.append('')
    return out


def _diff_row_fields(changes, idx, before_row, after_row, products):
    place = _row_place(idx, before_row, after_row)
    for key, label in ROW_FIELD_LABELS:
        before = _clean((before_row or {}).get(key) if before_row else '', 200)
        after = _clean((after_row or {}).get(key) if after_row else '', 200)
        if before != after:
            changes.append(_change(f'{place}の {label}', before, after))
    prod_count = max(
        len(products or []),
        len((before_row or {}).get('items') or []) if before_row else 0,
        len((after_row or {}).get('items') or []) if after_row else 0,
        len((before_row or {}).get('qtys') or []) if before_row else 0,
        len((after_row or {}).get('qtys') or []) if after_row else 0,
    )
    before_items = _cell_list(before_row, 'items', prod_count)
    after_items = _cell_list(after_row, 'items', prod_count)
    before_qtys = _cell_list(before_row, 'qtys', prod_count)
    after_qtys = _cell_list(after_row, 'qtys', prod_count)
    for i in range(prod_count):
        prod = _prod_label(products, i)
        row_head = f'{idx + 1}行目'
        if before_items[i] != after_items[i]:
            changes.append(_change(f'{row_head}の {prod} サイズ', before_items[i], after_items[i]))
        if before_qtys[i] != after_qtys[i]:
            changes.append(_change(f'{row_head}の {prod} 数量', before_qtys[i], after_qtys[i]))
    before_strike = _row_has_strike(before_row)
    after_strike = _row_has_strike(after_row)
    if before_strike != after_strike:
        changes.append(_change(
            f'{place}の 横線',
            'あり' if before_strike else '',
            'あり' if after_strike else '',
        ))


def diff_sheet_snapshots(before, after):
    before = before or {}
    after = after or {}
    changes = []
    if (before.get('title') or '') != (after.get('title') or ''):
        changes.append(_change('シート名', before.get('title') or '', after.get('title') or ''))
    if (before.get('customer') or '') != (after.get('customer') or ''):
        changes.append(_change('顧客名', before.get('customer') or '', after.get('customer') or ''))
    if (before.get('site') or '') != (after.get('site') or ''):
        changes.append(_change('拠点', before.get('site') or '', after.get('site') or ''))
    bp = list(before.get('products') or [])
    ap = list(after.get('products') or [])
    for i in range(max(len(bp), len(ap))):
        if i >= len(bp):
            changes.append(_change(f'商品列 {i + 1} を追加', '', ap[i]))
        elif i >= len(ap):
            changes.append(_change(f'商品列 {i + 1} を削除', bp[i], ''))
        elif bp[i] != ap[i]:
            changes.append(_change(f'商品列 {i + 1} の列名', bp[i], ap[i]))
    br = list(before.get('rows') or [])
    ar = list(after.get('rows') or [])
    products_for_cells = ap or bp
    for i in range(max(len(br), len(ar))):
        b = br[i] if i < len(br) else None
        a = ar[i] if i < len(ar) else None
        if b is None and a is not None:
            changes.append(_change(f'{i + 1}行目を追加', '', _row_summary(a)))
            _diff_row_fields(changes, i, None, a, products_for_cells)
        elif a is None and b is not None:
            changes.append(_change(f'{i + 1}行目を削除', _row_summary(b), ''))
            _diff_row_fields(changes, i, b, None, products_for_cells)
        else:
            _diff_row_fields(changes, i, b, a, products_for_cells)
    return changes


def _snapshot_from_row(row):
    products = _normalize_products(_parse_json(row['products_json'], []))
    rows = _trim_trailing_empty(_normalize_rows(_parse_json(row['rows_json'], []), len(products)))
    site = ''
    try:
        site = row['site'] or ''
    except (KeyError, IndexError):
        site = ''
    return {
        'title': row['title'] or '',
        'customer': row['customer'] or '',
        'site': site,
        'products': products,
        'rows': rows,
    }


def _empty_snapshot():
    return {'title': '', 'customer': '', 'site': '', 'products': [], 'rows': []}


def _trim_logs(c):
    c.execute(
        'DELETE FROM size_sheet_logs WHERE id NOT IN ('
        'SELECT id FROM size_sheet_logs ORDER BY id DESC LIMIT ?)',
        (MAX_LOGS,),
    )


def _append_log(c, *, sheet_id, sheet_title, action, user, at, changes):
    actor_id, actor_name, actor_login = _actor_fields(user)
    c.execute(
        'INSERT INTO size_sheet_logs('
        'sheet_id, sheet_title, action, actor_id, actor_name, actor_login, at, changes_json'
        ') VALUES(?,?,?,?,?,?,?,?)',
        (
            sheet_id,
            sheet_title or '',
            action,
            actor_id,
            actor_name,
            actor_login,
            at,
            json.dumps(changes or [], ensure_ascii=False),
        ),
    )
    _trim_logs(c)


def _present_log(row):
    changes = _parse_json(row['changes_json'], [])
    if not isinstance(changes, list):
        changes = []
    clean_changes = []
    for item in changes:
        if not isinstance(item, dict):
            continue
        clean_changes.append({
            'place': str(item.get('place') or ''),
            'before': '' if item.get('before') is None else str(item.get('before')),
            'after': '' if item.get('after') is None else str(item.get('after')),
        })
    action = row['action'] or ''
    return {
        'id': row['id'],
        'sheetId': row['sheet_id'],
        'sheetTitle': row['sheet_title'] or '',
        'action': action,
        'actionLabel': LOG_ACTION_LABELS.get(action, action),
        'actorId': row['actor_id'],
        'actorName': row['actor_name'] or '',
        'actorLogin': row['actor_login'] or '',
        'at': row['at'] or '',
        'changeCount': len(clean_changes),
        'changes': clean_changes,
    }


def list_sheets(handler, c):
    blocked = _require(handler.user)
    if blocked:
        return blocked
    schema(c)
    rows = c.execute(
        'SELECT id, title, customer, site, products_json, rows_json, updated_at, updated_by '
        'FROM size_sheets ORDER BY updated_at DESC, id DESC'
    ).fetchall()
    result = []
    for r in rows:
        prods = _parse_json(r['products_json'], [])
        data_rows = _parse_json(r['rows_json'], [])
        if not isinstance(data_rows, list):
            data_rows = []
        filled = sum(1 for item in data_rows if isinstance(item, dict) and _is_filled_row(item))
        result.append({
            'id': r['id'],
            'title': r['title'],
            'customer': r['customer'],
            'site': r['site'] if 'site' in r.keys() else '',
            'productCount': len(prods) if isinstance(prods, list) else 0,
            'rowCount': filled,
            'updatedAt': r['updated_at'],
            'updatedBy': r['updated_by'],
        })
    return 200, {'sheets': result}


def get_sheet(handler, c, sheet_id: int):
    blocked = _require(handler.user)
    if blocked:
        return blocked
    schema(c)
    r = c.execute('SELECT * FROM size_sheets WHERE id=?', (int(sheet_id),)).fetchone()
    if not r:
        return 404, {'error': 'サイズ表が見つかりません。'}
    products = _normalize_products(_parse_json(r['products_json'], []))
    rows = _normalize_rows(_parse_json(r['rows_json'], []), len(products))
    return 200, {
        'id': r['id'],
        'title': r['title'],
        'customer': r['customer'],
        'site': (r['site'] if 'site' in r.keys() else '') or '',
        'products': products,
        'rows': rows,
        'createdAt': r['created_at'],
        'updatedAt': r['updated_at'],
        'updatedBy': r['updated_by'],
    }


def save_sheet(handler, c, d):
    blocked = _require(handler.user)
    if blocked:
        return blocked
    schema(c)
    if not isinstance(d, dict):
        return 400, {'error': '保存内容を確認してください。'}
    title = _clean(d.get('title'), 120)
    if not title:
        return 400, {'error': 'シート名を入力してください。'}
    products = _normalize_products(d.get('products'))
    rows = _trim_trailing_empty(_normalize_rows(d.get('rows'), len(products)))
    customer = _clean(d.get('customer'), 100)
    if not customer:
        for row in rows:
            if row['customer']:
                customer = row['customer']
                break
    site = _clean(d.get('site'), 100)
    now = datetime.now().isoformat(timespec='seconds')
    actor = _clean(handler.user['name'] or handler.user['login'], 80)
    pj = json.dumps(products, ensure_ascii=False)
    rj = json.dumps(rows, ensure_ascii=False)
    after = {'title': title, 'customer': customer, 'site': site, 'products': products, 'rows': rows}
    sid = d.get('id')
    if sid:
        try:
            sid = int(sid)
        except (TypeError, ValueError):
            return 400, {'error': 'サイズ表IDが不正です。'}
        exists = c.execute('SELECT * FROM size_sheets WHERE id=?', (sid,)).fetchone()
        if not exists:
            return 404, {'error': 'サイズ表が見つかりません。'}
        before = _snapshot_from_row(exists)
        changes = diff_sheet_snapshots(before, after)
        c.execute(
            'UPDATE size_sheets SET title=?, customer=?, site=?, products_json=?, rows_json=?, updated_at=?, updated_by=? WHERE id=?',
            (title, customer, site, pj, rj, now, actor, sid),
        )
        if changes:
            _append_log(
                c,
                sheet_id=sid,
                sheet_title=title,
                action='update',
                user=handler.user,
                at=now,
                changes=changes,
            )
    else:
        cur = c.execute(
            'INSERT INTO size_sheets(title, customer, site, products_json, rows_json, created_at, updated_at, updated_by) '
            'VALUES(?,?,?,?,?,?,?,?)',
            (title, customer, site, pj, rj, now, now, actor),
        )
        sid = cur.lastrowid
        _append_log(
            c,
            sheet_id=sid,
            sheet_title=title,
            action='create',
            user=handler.user,
            at=now,
            changes=diff_sheet_snapshots(_empty_snapshot(), after),
        )
    return get_sheet(handler, c, sid)


def delete_sheet(handler, c, d):
    blocked = _require(handler.user)
    if blocked:
        return blocked
    schema(c)
    try:
        sid = int((d or {}).get('id'))
    except (TypeError, ValueError):
        return 400, {'error': '削除するサイズ表を選んでください。'}
    row = c.execute('SELECT * FROM size_sheets WHERE id=?', (sid,)).fetchone()
    if not row:
        return 404, {'error': 'サイズ表が見つかりません。'}
    snap = _snapshot_from_row(row)
    filled = sum(1 for item in snap['rows'] if _is_filled_row(item))
    now = datetime.now().isoformat(timespec='seconds')
    changes = [
        _change('シート名', snap['title'], ''),
        _change('行数', str(filled), ''),
        _change('商品列数', str(len(snap['products'])), ''),
    ]
    if snap['customer']:
        changes.insert(1, _change('顧客名', snap['customer'], ''))
    if snap.get('site'):
        changes.insert(2 if snap['customer'] else 1, _change('拠点', snap['site'], ''))
    c.execute('DELETE FROM size_sheets WHERE id=?', (sid,))
    _append_log(
        c,
        sheet_id=sid,
        sheet_title=snap['title'],
        action='delete',
        user=handler.user,
        at=now,
        changes=changes,
    )
    return 200, {'ok': True}


def list_logs(handler, c, sheet_id=None):
    blocked = _require(handler.user)
    if blocked:
        return blocked
    schema(c)
    if sheet_id not in (None, ''):
        try:
            sid = int(sheet_id)
        except (TypeError, ValueError):
            return 400, {'error': 'サイズ表IDが不正です。'}
        rows = c.execute(
            'SELECT * FROM size_sheet_logs WHERE sheet_id=? ORDER BY id DESC LIMIT ?',
            (sid, MAX_LOGS),
        ).fetchall()
    else:
        rows = c.execute(
            'SELECT * FROM size_sheet_logs ORDER BY id DESC LIMIT ?',
            (MAX_LOGS,),
        ).fetchall()
    return 200, {'logs': [_present_log(r) for r in rows]}


def export_xlsx(handler, c, d):
    blocked = _require(handler.user)
    if blocked:
        return blocked
    if not isinstance(d, dict):
        return 400, {'error': '出力データを確認してください。'}
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    title = _clean(d.get('title'), 120) or 'サイズ表'
    customer = _clean(d.get('customer'), 100)
    site = _clean(d.get('site'), 100)
    products = _normalize_products(d.get('products'))
    rows = _trim_trailing_empty(_normalize_rows(d.get('rows'), len(products)))

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'サイズ表'

    prod_headers = []
    for p in products:
        prod_headers.extend([p, '枚数'])
    headers = ['No.', '顧客名', '部署名', '管理番号のみ', '管理番号＋氏名', '氏名のみ'] + prod_headers + ['社員番号', '備考']
    ncols = len(headers)

    # タイトル行
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ncols)
    filled_count = sum(1 for r in rows if _is_filled_row(r))
    head_bits = [f'{title}（{filled_count}名）']
    if customer:
        head_bits.append(f'顧客：{customer}')
    if site:
        head_bits.append(f'拠点：{site}')
    tcell = ws.cell(1, 1, '　'.join(head_bits))
    tcell.font = Font(name='Yu Gothic', size=13, bold=True, color='184E2C')
    tcell.alignment = Alignment(vertical='center', horizontal='left')
    ws.row_dimensions[1].height = 24

    thin = Side(style='thin', color='888888')
    thick = Side(style='medium', color='1F4F37')
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    prod_start = 7
    prod_end = 6 + len(products) * 2

    def _cell_border(ci: int) -> Border:
        if prod_start <= ci <= prod_end:
            is_size = ((ci - prod_start) % 2 == 0)
            return Border(
                left=thick if is_size else thin,
                right=thin if is_size else thick,
                top=thin,
                bottom=thin,
            )
        return border

    head_fill = PatternFill('solid', fgColor='1F4F37')
    head_font = Font(name='Yu Gothic', size=10, bold=True, color='FFFFFF')
    zebra_fill = PatternFill('solid', fgColor='F4F8F5')
    comb_fill = PatternFill('solid', fgColor='EEF5EE')
    body_font = Font(name='Yu Gothic', size=10)
    bold_font = Font(name='Yu Gothic', size=10, bold=True)

    # 見出し行
    ws.row_dimensions[2].height = 22
    for ci, h in enumerate(headers, start=1):
        cell = ws.cell(2, ci, h)
        cell.font = head_font
        cell.fill = head_fill
        cell.border = _cell_border(ci)
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)

    # データ行
    person_no = 0
    strike_rows = []
    for ri, row in enumerate(rows, start=1):
        rnum = ri + 2
        ws.row_dimensions[rnum].height = 20
        combined = _combine_mgmt_name(row['managementNo'], row['name'])
        prod_vals = []
        for i in range(len(products)):
            prod_vals.append(row['items'][i] if i < len(row['items']) else '')
            prod_vals.append(row['qtys'][i] if i < len(row['qtys']) else '')
        filled = _is_filled_row(row)
        if filled:
            person_no += 1
            no_val = person_no
        else:
            no_val = None
        vals = [no_val, row['customer'], row['department'], row['managementNo'], combined, row['name']] + prod_vals + [row['employeeCode'], row['note']]
        is_zebra = (ri % 2 == 0)
        leave = _row_has_strike(row)
        if leave:
            strike_rows.append(rnum)
        for ci, val in enumerate(vals, start=1):
            cell = ws.cell(rnum, ci, val)
            cell.border = _cell_border(ci)
            if ci == 1:
                cell.alignment = Alignment(horizontal='center', vertical='center')
                cell.font = body_font
            elif ci == 5:
                cell.alignment = Alignment(horizontal='left', vertical='center')
                cell.font = bold_font
                cell.fill = comb_fill
            elif 7 <= ci <= 6 + len(products) * 2:
                cell.alignment = Alignment(horizontal='center', vertical='center')
                cell.font = bold_font if val else body_font
            else:
                cell.alignment = Alignment(horizontal='left', vertical='center')
                cell.font = body_font
            if is_zebra and ci != 5:
                cell.fill = zebra_fill

    # 列幅
    prod_widths = []
    for _ in products:
        prod_widths.extend([11, 7])
    widths = [6, 20, 16, 14, 22, 16] + prod_widths + [14, 24]
    for ci, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(ci)].width = w

    # 印刷設定（A4横・幅1ページ収まり・見出し行繰り返し）
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_title_rows = '1:2'

    buf = io.BytesIO()
    wb.save(buf)
    xlsx_bytes = _xlsx_with_strike_lines(buf.getvalue(), strike_rows, ncols)
    safe_name = ''.join(ch for ch in title if ch not in '\\/:*?"<>|')[:60] or 'size_sheet'
    stamp = datetime.now().strftime('%Y%m%d')
    fname = f'{safe_name}_{stamp}.xlsx'
    return (
        200,
        xlsx_bytes,
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        {'Content-Disposition': f"attachment; filename*=UTF-8''{quote(fname)}"},
    )


# ---------- Excel取込（zipfile + XML。ディスクには残さない） ----------

_XLSX_NS = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
_XLSX_REL = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
_XLSX_PKG = '{http://schemas.openxmlformats.org/package/2006/relationships}'
_XDR_NS = '{http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing}'
_IMPORT_ROLES = (
    'skip', 'customer', 'department', 'managementNo', 'name',
    'employeeCode', 'note', 'product', 'qty',
)
_NATIVE_HEAD = ('No.', '顧客名', '部署名', '管理番号のみ', '管理番号+氏名', '氏名のみ')
_NATIVE_TAIL = ('社員番号', '備考')
_TITLE_COUNT_RE = re.compile(r'^(.*)[（(]\d+名[）)]\s*$')
_CUSTOMER_LABEL_RE = re.compile(r'^(顧客名|顧客)\s*[:：]\s*(.+)$')
_QTY_PAIR_RE = re.compile(
    r'^(?P<size>.+?)\s*(?:[×xX＊*／/]|[（(])\s*(?P<qty>\d+)\s*(?:枚)?\s*[）)]?\s*$'
)
_QTY_SPACE_RE = re.compile(r'^(?P<size>\S(?:.*\S)?)\s+(?P<qty>\d+)\s*枚?$')
_EXCEL_ERRORS = {'#NULL!', '#DIV/0!', '#VALUE!', '#REF!', '#NAME?', '#NUM!', '#N/A', '#GETTING_DATA'}


def _nfkc(val) -> str:
    return unicodedata.normalize('NFKC', str(val or '')).replace('\u3000', ' ').replace('\u00a0', ' ').strip()


def _header_key(val) -> str:
    return re.sub(r'\s+', '', _nfkc(val))


def _decode_import_blob(d):
    if not isinstance(d, dict):
        raise ValueError('Excelファイル（.xlsx）を選んでください。')
    raw = d.get('file')
    if raw is None:
        raw = d.get('data')
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError('Excelファイル（.xlsx）を選んでください。')
    if len(raw) > MAX_IMPORT_B64:
        raise ValueError('ファイルが大きすぎます。')
    try:
        blob = base64.b64decode(raw, validate=True)
    except Exception:
        raise ValueError('Excelファイル（.xlsx）を選んでください。')
    if len(blob) > MAX_IMPORT_BYTES:
        raise ValueError('ファイルが大きすぎます。')
    if not blob.startswith(b'PK'):
        raise ValueError('Excelファイル（.xlsx）を選んでください。')
    return blob


def _zip_read(book, name, limit=8_000_000):
    try:
        info = book.getinfo(name)
    except KeyError:
        raise ValueError('このExcelの書式は読み取れませんでした。')
    if info.file_size > limit:
        raise ValueError('このExcelの書式は読み取れませんでした。')
    try:
        return book.read(name)
    except (zipfile.BadZipFile, zlib.error, OSError, RuntimeError):
        raise ValueError('Excelファイル（.xlsx）を読めませんでした。')


def _xlsx_rich(node, phonetic=False):
    parts = []
    if node is None:
        return ''
    if node.tag == f'{_XLSX_NS}t' and not phonetic and node.text:
        parts.append(node.text)
    for child in list(node):
        parts.append(_xlsx_rich(child, phonetic or node.tag == f'{_XLSX_NS}rPh'))
    return ''.join(parts)


def _xlsx_xml(book, name, limit=8_000_000):
    try:
        return ET.fromstring(_zip_read(book, name, limit=limit))
    except ET.ParseError:
        raise ValueError('Excelファイル（.xlsx）を読めませんでした。')


def _xlsx_strings(book):
    if 'xl/sharedStrings.xml' not in book.namelist():
        return []
    root = _xlsx_xml(book, 'xl/sharedStrings.xml')
    return [_xlsx_rich(item).strip() for item in root.findall(f'{_XLSX_NS}si')]


_BUILTIN_NUM_FMTS = {
    0: 'General',
    1: '0',
    2: '0.00',
    3: '#,##0',
    4: '#,##0.00',
}


def _xlsx_style_formats(book):
    if 'xl/styles.xml' not in book.namelist():
        return []
    root = _xlsx_xml(book, 'xl/styles.xml')
    custom = {}
    num_fmts = root.find(f'{_XLSX_NS}numFmts')
    if num_fmts is not None:
        for item in num_fmts.findall(f'{_XLSX_NS}numFmt'):
            try:
                custom[int(item.get('numFmtId'))] = item.get('formatCode') or ''
            except (TypeError, ValueError):
                continue
    formats = []
    xfs = root.find(f'{_XLSX_NS}cellXfs')
    if xfs is None:
        return formats
    for xf in xfs.findall(f'{_XLSX_NS}xf'):
        try:
            fmt_id = int(xf.get('numFmtId') or 0)
        except (TypeError, ValueError):
            fmt_id = 0
        formats.append(custom.get(fmt_id) or _BUILTIN_NUM_FMTS.get(fmt_id) or '')
    return formats


def _zero_pad_format(text, fmt) -> str:
    if not fmt or not text:
        return text
    code = str(fmt).split(';', 1)[0].strip().strip('"')
    if not re.fullmatch(r'0+', code):
        return text
    if not re.fullmatch(r'-?\d+', text):
        return text
    negative = text.startswith('-')
    digits = text[1:] if negative else text
    padded = digits.zfill(len(code))
    return f'-{padded}' if negative else padded


def _col_index(ref: str) -> int:
    letters = ''.join(ch for ch in ref if ch.isalpha())
    number = 0
    for ch in letters:
        number = number * 26 + ord(ch.upper()) - 64
    return number


def _row_index(ref: str) -> int:
    digits = ''.join(ch for ch in ref if ch.isdigit())
    return int(digits) if digits else 0


def _parse_merge_ref(ref: str):
    if not ref or ':' not in ref:
        return None
    left, right = ref.split(':', 1)
    r1, c1 = _row_index(left), _col_index(left)
    r2, c2 = _row_index(right), _col_index(right)
    if min(r1, c1, r2, c2) < 1:
        return None
    return min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2)


def _xlsx_cell_value(cell, strings):
    kind = cell.get('t')
    if kind == 'e':
        raw = ''
        value = cell.find(f'{_XLSX_NS}v')
        if value is not None and value.text:
            raw = value.text.strip()
        return raw or '#VALUE!', True
    if kind == 'inlineStr':
        text = _xlsx_rich(cell.find(f'{_XLSX_NS}is')).strip()
        return text, text in _EXCEL_ERRORS
    if kind == 's':
        value = cell.find(f'{_XLSX_NS}v')
        if value is None or value.text is None:
            return '', False
        try:
            text = strings[int(value.text)]
        except (IndexError, ValueError):
            return '', True
        text = str(text).strip()
        return text, text in _EXCEL_ERRORS
    if kind == 'str':
        value = cell.find(f'{_XLSX_NS}v')
        text = (value.text or '').strip() if value is not None else ''
        if not text:
            text = _xlsx_rich(cell.find(f'{_XLSX_NS}is')).strip()
        return text, text in _EXCEL_ERRORS
    if kind == 'b':
        value = cell.find(f'{_XLSX_NS}v')
        raw = (value.text or '').strip() if value is not None else ''
        if raw in ('1', 'true', 'TRUE'):
            return 'TRUE', False
        if raw in ('0', 'false', 'FALSE', ''):
            return 'FALSE' if raw else '', False
        return raw, False
    value = cell.find(f'{_XLSX_NS}v')
    formula = cell.find(f'{_XLSX_NS}f')
    if value is None or value.text is None:
        if formula is not None:
            return '', True
        return '', False
    text = value.text.strip()
    if text in _EXCEL_ERRORS:
        return text, True
    if re.fullmatch(r'-?\d+\.0+', text):
        text = text.split('.')[0]
    return text, False


def _sheet_targets(book):
    workbook = _xlsx_xml(book, 'xl/workbook.xml')
    rels = _xlsx_xml(book, 'xl/_rels/workbook.xml.rels')
    targets = {}
    for rel in rels:
        rid = rel.get('Id')
        target = (rel.get('Target') or '').lstrip('/')
        if not rid or not target:
            continue
        path = target if target.startswith('xl/') else posixpath.normpath('xl/' + target)
        targets[rid] = path
    sheets = []
    for sheet in workbook.findall(f'{_XLSX_NS}sheets/{_XLSX_NS}sheet'):
        name = sheet.get('name') or ''
        path = targets.get(sheet.get(f'{_XLSX_REL}id') or '')
        if path:
            sheets.append((name, path))
    if not sheets:
        raise ValueError('Excelのシートを読み取れませんでした。')
    return sheets


def _drawing_strike_rows(book, sheet_path: str) -> set[int]:
    rels_path = posixpath.join(posixpath.dirname(sheet_path), '_rels', posixpath.basename(sheet_path) + '.rels')
    if rels_path not in book.namelist():
        return set()
    try:
        rels = _xlsx_xml(book, rels_path, limit=1_000_000)
    except ValueError:
        return set()
    rows = set()
    for rel in rels:
        target = (rel.get('Target') or '')
        if 'drawing' not in target.lower() and not (rel.get('Type') or '').endswith('/drawing'):
            continue
        draw_path = posixpath.normpath(posixpath.join(posixpath.dirname(sheet_path), target))
        if draw_path not in book.namelist():
            continue
        try:
            root = _xlsx_xml(book, draw_path, limit=2_000_000)
        except ValueError:
            continue
        for anchor in list(root):
            if not _drawing_anchor_is_line(anchor):
                continue
            frm = anchor.find(f'{_XDR_NS}from')
            if frm is None:
                continue
            row_el = frm.find(f'{_XDR_NS}row')
            if row_el is None or row_el.text is None:
                continue
            try:
                rows.add(int(row_el.text) + 1)
            except ValueError:
                continue
    return rows


_LINE_PRESETS = {
    'line', 'straightConnector1', 'bentConnector2', 'bentConnector3',
    'bentConnector4', 'bentConnector5', 'curvedConnector2', 'curvedConnector3',
    'curvedConnector4', 'curvedConnector5',
}


def _drawing_anchor_is_line(anchor) -> bool:
    if anchor.find(f'{_XDR_NS}pic') is not None:
        return False
    if anchor.find(f'{_XDR_NS}cxnSp') is not None:
        return True
    shape = anchor.find(f'{_XDR_NS}sp')
    if shape is None:
        return False
    nv = shape.find(f'{_XDR_NS}nvSpPr')
    if nv is not None:
        cnv = nv.find(f'{_XDR_NS}cNvPr')
        name = (cnv.get('name') or '') if cnv is not None else ''
        if name.startswith('横線'):
            return True
    prst = shape.find(f'.//{{http://schemas.openxmlformats.org/drawingml/2006/main}}prstGeom')
    if prst is not None and (prst.get('prst') or '') in _LINE_PRESETS:
        return True
    cust = shape.find(f'.//{{http://schemas.openxmlformats.org/drawingml/2006/main}}custGeom')
    if cust is None:
        return False
    path = cust.find(f'.//{{http://schemas.openxmlformats.org/drawingml/2006/main}}path')
    if path is None:
        return False
    kids = [child.tag.rsplit('}', 1)[-1] for child in list(path)]
    return kids == ['moveTo', 'lnTo']


def _check_import_extent(row, col):
    if row > MAX_IMPORT_ROWS:
        raise ValueError(f'Excelの行数は{MAX_IMPORT_ROWS}行までです。')
    if col > MAX_IMPORT_COLS:
        raise ValueError(f'Excelの列数は{MAX_IMPORT_COLS}列までです。')


def _read_xlsx_sheet(book, sheet_path: str, strings, formats):
    root = _xlsx_xml(book, sheet_path)
    cells = {}
    cell_formats = {}
    unread = []
    max_row = 0
    max_col = 0
    for cell in root.iter(f'{_XLSX_NS}c'):
        ref = cell.get('r') or ''
        if not ref:
            continue
        row, col = _row_index(ref), _col_index(ref)
        if row < 1 or col < 1:
            continue
        text, bad = _xlsx_cell_value(cell, strings)
        if not text and not bad:
            continue
        _check_import_extent(row, col)
        cells[(row, col)] = text
        style_idx = cell.get('s')
        if style_idx not in (None, ''):
            try:
                fmt = formats[int(style_idx)] if int(style_idx) < len(formats) else ''
            except (TypeError, ValueError):
                fmt = ''
            if fmt:
                cell_formats[(row, col)] = fmt
        if bad:
            unread.append({'row': row, 'col': col, 'value': text})
        max_row = max(max_row, row)
        max_col = max(max_col, col)
    merges = root.find(f'{_XLSX_NS}mergeCells')
    merge_nodes = merges.findall(f'{_XLSX_NS}mergeCell') if merges is not None else []
    if len(merge_nodes) > MAX_IMPORT_MERGES:
        raise ValueError(f'Excelの結合セルは{MAX_IMPORT_MERGES}件までです。')
    parsed_merges = []
    merge_area = 0
    for merge in merge_nodes:
        parsed = _parse_merge_ref(merge.get('ref') or '')
        if not parsed:
            continue
        r1, c1, r2, c2 = parsed
        merge_area += max(0, r2 - r1 + 1) * max(0, c2 - c1 + 1)
        if merge_area > MAX_IMPORT_MERGE_AREA:
            raise ValueError(f'Excelの結合セルの合計は{MAX_IMPORT_MERGE_AREA}マスまでです。')
        if (r1, c1) in cells:
            _check_import_extent(r2, c2)
        parsed_merges.append(parsed)
    for r1, c1, r2, c2 in parsed_merges:
        origin = cells.get((r1, c1), '')
        origin_fmt = cell_formats.get((r1, c1), '')
        for r in range(r1, r2 + 1):
            for c in range(c1, c2 + 1):
                if (r, c) not in cells or not cells[(r, c)]:
                    cells[(r, c)] = origin
                if origin_fmt and (r, c) not in cell_formats:
                    cell_formats[(r, c)] = origin_fmt
        max_row = max(max_row, r2)
        max_col = max(max_col, c2)
    return {
        'cells': cells,
        'formats': cell_formats,
        'unread': unread,
        'maxRow': max_row,
        'maxCol': max_col,
        'strikeRows': _drawing_strike_rows(book, sheet_path),
    }


def _pick_sheet_meta(sheet_metas, wanted):
    if wanted not in (None, ''):
        try:
            idx = int(wanted)
        except (TypeError, ValueError):
            idx = -1
        if 0 <= idx < len(sheet_metas):
            return idx, sheet_metas[idx]
        for i, (name, _path) in enumerate(sheet_metas):
            if name == str(wanted):
                return i, sheet_metas[i]
    for i, (name, _path) in enumerate(sheet_metas):
        if name == 'サイズ表':
            return i, sheet_metas[i]
    return 0, sheet_metas[0]


def _load_import_workbook(blob, wanted=None):
    try:
        book = zipfile.ZipFile(io.BytesIO(blob), 'r')
    except (zipfile.BadZipFile, zlib.error, OSError):
        raise ValueError('Excelファイル（.xlsx）を選んでください。')
    try:
        if len(book.infolist()) > 5000 or sum(item.file_size for item in book.infolist()) > 40_000_000:
            raise ValueError('ファイルが大きすぎます。')
        strings = _xlsx_strings(book)
        formats = _xlsx_style_formats(book)
        sheet_metas = [(name, path) for name, path in _sheet_targets(book) if path in book.namelist()]
        if not sheet_metas:
            raise ValueError('Excelのシートを読み取れませんでした。')
        sheet_index, (sheet_name, sheet_path) = _pick_sheet_meta(sheet_metas, wanted)
        data = _read_xlsx_sheet(book, sheet_path, strings, formats)
        data['name'] = sheet_name
        return [name for name, _path in sheet_metas], sheet_index, data
    except ValueError:
        raise
    except (zipfile.BadZipFile, zlib.error, ET.ParseError, OSError, RuntimeError, KeyError):
        raise ValueError('Excelファイル（.xlsx）を読めませんでした。')
    finally:
        book.close()


def _cell(sheet, row, col) -> str:
    return str(sheet['cells'].get((row, col), '') or '')


def _cell_code(sheet, row, col) -> str:
    text = _cell(sheet, row, col)
    fmt = (sheet.get('formats') or {}).get((row, col), '')
    return _zero_pad_format(text, fmt)


def _row_values(sheet, row) -> list[str]:
    width = max(sheet['maxCol'], 1)
    return [_cell(sheet, row, col) for col in range(1, width + 1)]


def _detect_header_row(sheet) -> int:
    best_row = 1
    best_score = -1
    limit = min(max(sheet['maxRow'], 1), 30)
    known = {
        'no', 'no.', '顧客名', '顧客', '部署', '部署名', '管理番号', '管理番号のみ',
        '管理番号＋氏名', '管理番号+氏名', '氏名', '氏名のみ', '名前', '社員番号',
        '社員コード', '備考', '枚数',
    }
    for row in range(1, limit + 1):
        values = [_header_key(v) for v in _row_values(sheet, row)]
        filled = [v for v in values if v]
        if len(filled) < 2:
            continue
        score = sum(3 if v.lower() in known or v in known else 0 for v in filled)
        score += min(len(filled), 8)
        if _is_native_headers(values):
            score += 50
        if score > best_score:
            best_score = score
            best_row = row
    return best_row


def _is_native_headers(headers) -> bool:
    keys = [_header_key(h) for h in headers]
    while keys and not keys[-1]:
        keys.pop()
    if len(keys) < 8:
        return False
    if tuple(keys[:6]) != tuple(_header_key(h) for h in _NATIVE_HEAD):
        return False
    if tuple(keys[-2:]) != tuple(_header_key(h) for h in _NATIVE_TAIL):
        return False
    mid = keys[6:-2]
    if not mid or len(mid) % 2:
        return False
    for i in range(0, len(mid), 2):
        if not mid[i] or mid[i + 1] != '枚数':
            return False
    return True


def _guess_role(header: str, native: bool, prev_role: str) -> str:
    key = _header_key(header)
    low = key.lower()
    if not key:
        return 'skip'
    if native:
        if key in ('No.', 'No', '管理番号＋氏名', '管理番号+氏名'):
            return 'skip'
        if key == '顧客名':
            return 'customer'
        if key == '部署名':
            return 'department'
        if key == '管理番号のみ':
            return 'managementNo'
        if key == '氏名のみ':
            return 'name'
        if key == '社員番号':
            return 'employeeCode'
        if key == '備考':
            return 'note'
        if key == '枚数':
            return 'qty'
        return 'product'
    aliases = {
        'customer': ('顧客名', '顧客'),
        'department': ('部署名', '部署', '所属', '所属部署'),
        'managementNo': ('管理番号のみ', '管理番号', '管理no', '管理No'),
        'name': ('氏名のみ', '氏名', '名前', '従業員名'),
        'employeeCode': ('社員番号', '社員コード', '従業員番号', '従業員コード'),
        'note': ('備考', '備考欄', 'メモ', '注記'),
    }
    for role, names in aliases.items():
        if key in names or low in {n.lower() for n in names}:
            return role
        if role == 'note' and key.startswith('備考'):
            return role
    if key in ('No.', 'No', '番号', '管理番号＋氏名', '管理番号+氏名'):
        return 'skip'
    if key == '枚数' and prev_role == 'product':
        return 'qty'
    return 'product'


def _native_mapping(headers) -> list[dict]:
    mapping = []
    prod_i = 0
    for i, header in enumerate(headers):
        role = _guess_role(header, True, mapping[-1]['role'] if mapping else '')
        item = {'index': i, 'header': header, 'role': role}
        if role == 'product':
            item['productName'] = _clean(header, MAX_PRODUCT_NAME) or f'商品{prod_i + 1}'
            prod_i += 1
        mapping.append(item)
    return mapping


def _guess_mapping(headers, native: bool) -> list[dict]:
    if native:
        return _native_mapping(headers)
    mapping = []
    used = set()
    unique = {'customer', 'department', 'managementNo', 'name', 'employeeCode', 'note'}
    for i, header in enumerate(headers):
        prev = mapping[-1]['role'] if mapping else ''
        role = _guess_role(header, False, prev)
        if role in unique:
            if role in used:
                role = 'skip'
            else:
                used.add(role)
        item = {'index': i, 'header': header, 'role': role}
        if role == 'product':
            item['productName'] = _clean(header, MAX_PRODUCT_NAME) or f'商品{sum(1 for m in mapping if m["role"]=="product") + 1}'
        mapping.append(item)
    return mapping


def _normalize_mapping(raw, headers) -> list[dict]:
    guessed = _guess_mapping(headers, _is_native_headers(headers))
    if not isinstance(raw, list) or not raw:
        return guessed
    by_index = {}
    for item in raw:
        if not isinstance(item, dict):
            continue
        try:
            idx = int(item.get('index'))
        except (TypeError, ValueError):
            continue
        role = str(item.get('role') or 'skip')
        if role not in _IMPORT_ROLES:
            role = 'skip'
        entry = {'index': idx, 'header': headers[idx] if 0 <= idx < len(headers) else '', 'role': role}
        if role == 'product':
            name = item.get('productName')
            if name in (None, ''):
                name = entry['header']
            entry['productName'] = _clean(name, MAX_PRODUCT_NAME) or f'商品{idx + 1}'
        by_index[idx] = entry
    out = []
    for i, header in enumerate(headers):
        if i in by_index:
            item = by_index[i]
            item['header'] = header
            out.append(item)
        else:
            out.append({'index': i, 'header': header, 'role': 'skip'})
    return out


def _split_size_qty(raw: str):
    text = _nfkc(raw)
    if not text:
        return '', '', False
    if text in _EXCEL_ERRORS:
        return '', '', True
    m = _QTY_PAIR_RE.match(text)
    if m and m.group('size').strip():
        return m.group('size').strip(), m.group('qty'), False
    m = _QTY_SPACE_RE.match(text)
    if m and not re.fullmatch(r'\d+(?:\.\d+)?', m.group('size')):
        return m.group('size').strip(), m.group('qty'), False
    return text, '', False


def _split_export_title_cell(text: str):
    raw = _nfkc(text)
    customer = ''
    site = ''
    m_site = re.search(r'(?:^|[　\s])拠点\s*[:：]\s*(.+)$', raw)
    if m_site:
        site = m_site.group(1).strip()
        raw = raw[:m_site.start()].strip()
    m_cust = re.search(r'(?:^|[　\s])(?:顧客名|顧客)\s*[:：]\s*(.+)$', raw)
    if m_cust:
        customer = m_cust.group(1).strip()
        raw = raw[:m_cust.start()].strip()
    title = raw
    m = _TITLE_COUNT_RE.match(title)
    if m:
        title = m.group(1).strip()
    return title, customer, site


def _head_meta(sheet, header_row: int):
    title = ''
    customer = ''
    site = ''
    for row in range(1, header_row):
        values = [_nfkc(v) for v in _row_values(sheet, row) if _nfkc(v)]
        if not values:
            continue
        first = values[0]
        split_title, split_customer, split_site = _split_export_title_cell(first)
        if split_customer and not customer:
            customer = split_customer
        if split_site and not site:
            site = split_site
        m = _TITLE_COUNT_RE.match(first)
        if (m or split_customer or split_site) and not title:
            title = split_title or (m.group(1).strip() if m else first)
        elif not title and first not in ('サイズ表',):
            labeled = _CUSTOMER_LABEL_RE.match(first)
            if labeled:
                customer = labeled.group(2).strip()
            elif first.startswith('拠点') and ('：' in first or ':' in first):
                site = re.split(r'[:：]', first, 1)[1].strip()
            elif not title:
                title = first
        for val in values:
            labeled = _CUSTOMER_LABEL_RE.match(val)
            if labeled and not customer:
                customer = labeled.group(2).strip()
            if (val.startswith('拠点：') or val.startswith('拠点:')) and not site:
                site = re.split(r'[:：]', val, 1)[1].strip()
            split_title, split_customer, split_site = _split_export_title_cell(val)
            if split_customer and not customer:
                customer = split_customer
            if split_site and not site:
                site = split_site
    if title:
        split_title, split_customer, split_site = _split_export_title_cell(title)
        if split_title:
            title = split_title
        if split_customer and not customer:
            customer = split_customer
        if split_site and not site:
            site = split_site
        m = _TITLE_COUNT_RE.match(title)
        if m:
            title = m.group(1).strip()
    return title, customer, site


def _over_limit_error(products, rows, title, customer) -> str:
    if len(products) > MAX_PRODUCTS:
        return f'商品列は{MAX_PRODUCTS}列までです。'
    stored = _trim_trailing_empty(rows)
    if len(stored) > MAX_ROWS:
        return f'行数は{MAX_ROWS}行までです。'
    checks = [
        (title, MAX_TITLE, 'シート名'),
        (customer, MAX_CUSTOMER, '顧客名'),
    ]
    for val, limit, label in checks:
        if len(_nfkc(val)) > limit:
            return f'{label}は{limit}文字までです。'
    for i, row in enumerate(stored, start=1):
        fields = (
            (row.get('customer'), MAX_CUSTOMER, '顧客名'),
            (row.get('department'), MAX_DEPARTMENT, '部署'),
            (row.get('managementNo'), MAX_MANAGEMENT, '管理番号'),
            (row.get('name'), MAX_NAME, '氏名'),
            (row.get('employeeCode'), MAX_EMPLOYEE, '社員番号'),
            (row.get('note'), MAX_NOTE, '備考'),
        )
        for val, limit, label in fields:
            if len(_nfkc(val)) > limit:
                return f'{i}行目の{label}は{limit}文字までです。'
        for pi, item in enumerate(row.get('items') or []):
            if len(_nfkc(item)) > MAX_ITEM:
                return f'{i}行目の商品サイズは{MAX_ITEM}文字までです。'
        for pi, qty in enumerate(row.get('qtys') or []):
            if len(_nfkc(qty)) > MAX_QTY:
                return f'{i}行目の枚数は{MAX_QTY}文字までです。'
    for name in products:
        if len(_nfkc(name)) > MAX_PRODUCT_NAME:
            return f'商品名は{MAX_PRODUCT_NAME}文字までです。'
    return ''


def _apply_mapping(sheet, header_row: int, mapping: list[dict], native: bool):
    headers = _row_values(sheet, header_row)
    products = []
    product_cols = []
    qty_for = {}
    field_cols = {}
    pending_product = None
    for item in mapping:
        idx = item['index']
        role = item['role']
        col = idx + 1
        if role == 'product':
            name = item.get('productName') or item.get('header') or f'商品{len(products) + 1}'
            products.append(_clean(name, MAX_PRODUCT_NAME) or f'商品{len(products) + 1}')
            product_cols.append(col)
            pending_product = len(products) - 1
        elif role == 'qty':
            if pending_product is not None and pending_product not in qty_for:
                qty_for[pending_product] = col
            pending_product = None
        elif role in ('customer', 'department', 'managementNo', 'name', 'employeeCode', 'note'):
            field_cols[role] = col
            pending_product = None
        else:
            if (
                pending_product is not None
                and pending_product not in qty_for
                and _header_key(item.get('header') or (headers[idx] if idx < len(headers) else '')) == '枚数'
            ):
                qty_for[pending_product] = col
            pending_product = None

    unread = []
    unread_keys = {(u['row'], u['col']) for u in sheet['unread']}
    empty_rows = []
    rows = []
    last_data = header_row
    last_row = min(sheet['maxRow'], MAX_IMPORT_ROWS)
    last_col = min(sheet['maxCol'], MAX_IMPORT_COLS)
    for row in range(header_row + 1, last_row + 1):
        values_present = any(_nfkc(_cell(sheet, row, col)) for col in range(1, last_col + 1))
        mapped = {
            'customer': _clean(_cell(sheet, row, field_cols['customer']), 10_000) if 'customer' in field_cols else '',
            'department': _clean(_cell(sheet, row, field_cols['department']), 10_000) if 'department' in field_cols else '',
            'managementNo': _clean(_cell_code(sheet, row, field_cols['managementNo']), 10_000) if 'managementNo' in field_cols else '',
            'name': _clean(_cell(sheet, row, field_cols['name']), 10_000) if 'name' in field_cols else '',
            'employeeCode': _clean(_cell_code(sheet, row, field_cols['employeeCode']), 10_000) if 'employeeCode' in field_cols else '',
            'note': _clean(_cell(sheet, row, field_cols['note']), 10_000) if 'note' in field_cols else '',
            'items': [],
            'qtys': [],
            'strike': row in sheet['strikeRows'],
        }
        for pi, col in enumerate(product_cols):
            raw = _cell(sheet, row, col)
            if (row, col) in unread_keys:
                unread.append({'row': row, 'col': col, 'header': headers[col - 1] if col - 1 < len(headers) else '', 'value': raw})
                mapped['items'].append('')
                mapped['qtys'].append('')
                continue
            if native or pi in qty_for:
                size = _clean(raw, 10_000)
                qty = _clean(_cell(sheet, row, qty_for[pi]), 10_000) if pi in qty_for else ''
                if pi in qty_for and (row, qty_for[pi]) in unread_keys:
                    unread.append({
                        'row': row,
                        'col': qty_for[pi],
                        'header': headers[qty_for[pi] - 1] if qty_for[pi] - 1 < len(headers) else '',
                        'value': _cell(sheet, row, qty_for[pi]),
                    })
                    qty = ''
                mapped['items'].append(size)
                mapped['qtys'].append(qty)
            else:
                size, qty, bad = _split_size_qty(raw)
                if bad:
                    unread.append({'row': row, 'col': col, 'header': headers[col - 1] if col - 1 < len(headers) else '', 'value': raw})
                    mapped['items'].append('')
                    mapped['qtys'].append('')
                else:
                    mapped['items'].append(_clean(size, 10_000))
                    mapped['qtys'].append(_clean(qty, 10_000))
        for role, col in field_cols.items():
            if (row, col) in unread_keys:
                unread.append({'row': row, 'col': col, 'header': headers[col - 1] if col - 1 < len(headers) else '', 'value': _cell(sheet, row, col)})
                mapped[role] = ''
        filled = _is_filled_row(mapped)
        if not filled:
            if values_present or row <= sheet['maxRow']:
                # 見出し以降の空行。末尾の連続空行は後で落とす。
                empty_rows.append(row)
            mapped['strike'] = False
        if filled or values_present or mapped['strike']:
            last_data = row
        rows.append(mapped)

    # 見出し直後から最終データ行までを残し、末尾の空行は落とす
    keep = max(0, last_data - header_row)
    rows = rows[:keep]
    empty_rows = [r for r in empty_rows if header_row < r <= last_data]
    # 途中の空行はサイズ表の空白行として残す
    if not products:
        products = []
    for row in rows:
        while len(row['items']) < len(products):
            row['items'].append('')
        while len(row['qtys']) < len(products):
            row['qtys'].append('')
    # シート全体の未読セル（見出し以外）
    for item in sheet['unread']:
        if item['row'] <= header_row:
            continue
        if not any(u['row'] == item['row'] and u['col'] == item['col'] for u in unread):
            unread.append({
                'row': item['row'],
                'col': item['col'],
                'header': headers[item['col'] - 1] if 0 < item['col'] <= len(headers) else '',
                'value': item.get('value') or '',
            })
    return products, rows, empty_rows, unread


def _build_import_preview(d):
    blob = _decode_import_blob(d)
    sheet_names, sheet_index, sheet = _load_import_workbook(blob, d.get('sheet'))
    header_row = d.get('headerRow')
    try:
        header_row = int(header_row) if header_row not in (None, '') else 0
    except (TypeError, ValueError):
        header_row = 0
    if header_row < 1 or header_row > max(sheet['maxRow'], 1):
        header_row = _detect_header_row(sheet)
    headers = _row_values(sheet, header_row)
    native = _is_native_headers(headers)
    mapping = _normalize_mapping(d.get('mapping'), headers) if d.get('mapping') not in (None, '') else _guess_mapping(headers, native)
    if native and d.get('mapping') in (None, ''):
        mapping = _native_mapping(headers)
        native_apply = True
    else:
        native_apply = native and all(
            (mapping[i]['role'] == _native_mapping(headers)[i]['role'])
            for i in range(min(len(mapping), len(headers)))
        )
    products, rows, empty_rows, unread = _apply_mapping(sheet, header_row, mapping, native_apply)
    title, customer, site = _head_meta(sheet, header_row)
    if not customer:
        for row in rows:
            if row.get('customer'):
                customer = row['customer']
                break
    if d.get('title') not in (None, ''):
        title = str(d.get('title'))
    if 'customer' in d and d.get('customer') is not None and str(d.get('customer')) != '':
        customer = str(d.get('customer'))
    if 'site' in d and d.get('site') is not None:
        site = str(d.get('site'))
    filled = sum(1 for row in rows if _is_filled_row(row))
    limit_error = _over_limit_error(products, rows, title, customer)
    preview_rows = []
    for i, row in enumerate(rows[:12]):
        preview_rows.append({
            'row': header_row + 1 + i,
            'customer': row.get('customer') or '',
            'department': row.get('department') or '',
            'managementNo': row.get('managementNo') or '',
            'name': row.get('name') or '',
            'items': row.get('items') or [],
            'qtys': row.get('qtys') or [],
            'employeeCode': row.get('employeeCode') or '',
            'note': row.get('note') or '',
            'strike': bool(row.get('strike')),
        })
    result = {
        'native': native,
        'sheetIndex': sheet_index,
        'sheetName': sheet['name'],
        'sheets': sheet_names,
        'headerRow': header_row,
        'maxRow': sheet['maxRow'],
        'headers': headers,
        'mapping': mapping,
        'title': title,
        'customer': customer,
        'site': site,
        'products': products,
        'rows': rows,
        'previewRows': preview_rows,
        'rowCount': filled,
        'productCount': len(products),
        'emptyRowCount': len(empty_rows),
        'emptyRows': empty_rows,
        'unreadCount': len(unread),
        'unreadCells': unread[:80],
        'limitError': limit_error,
        'roles': [
            {'id': 'skip', 'label': '使わない'},
            {'id': 'customer', 'label': '顧客'},
            {'id': 'department', 'label': '部署'},
            {'id': 'managementNo', 'label': '管理番号'},
            {'id': 'name', 'label': '氏名'},
            {'id': 'employeeCode', 'label': '社員番号'},
            {'id': 'note', 'label': '備考'},
            {'id': 'product', 'label': '商品'},
            {'id': 'qty', 'label': '枚数'},
        ],
    }
    return result


def import_preview(handler, c, d):
    blocked = _require(handler.user)
    if blocked:
        return blocked
    try:
        preview = _build_import_preview(d if isinstance(d, dict) else {})
    except ValueError as e:
        return 400, {'error': str(e)}
    # 画面には行全体を返すが、保存は再解析する
    return 200, preview


def prepare_import_save(handler, d):
    blocked = _require(handler.user)
    if blocked:
        return blocked
    if not isinstance(d, dict):
        return 400, {'error': '保存内容を確認してください。'}
    try:
        preview = _build_import_preview(d)
    except ValueError as e:
        return 400, {'error': str(e)}
    title = _nfkc(d.get('title') if d.get('title') not in (None, '') else preview.get('title'))
    customer = _nfkc(d.get('customer') if 'customer' in d else preview.get('customer'))
    site = _nfkc(d.get('site') if 'site' in d else preview.get('site'))
    if not title:
        return 400, {'error': 'シート名を入力してください。'}
    limit_error = _over_limit_error(preview.get('products') or [], preview.get('rows') or [], title, customer)
    if limit_error:
        return 400, {'error': limit_error}
    if not preview.get('rowCount'):
        return 400, {'error': '取り込める行がありません。'}
    products = preview.get('products') or []
    if not products:
        return 400, {'error': '商品列を割り当ててください。'}
    payload = {
        'title': title,
        'customer': customer,
        'site': site,
        'products': products,
        'rows': preview.get('rows') or [],
    }
    # 既存シートへは上書きしない
    payload.pop('id', None)
    return 200, payload


def import_save(handler, c, d):
    prepared = prepare_import_save(handler, d)
    if prepared[0] != 200:
        return prepared
    return save_sheet(handler, c, prepared[1])
