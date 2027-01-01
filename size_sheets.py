"""サイズ表作成（主管理者・現場２・現場３専用）。DB保存・一覧・Excel出力を担当。"""
from __future__ import annotations

import io
import json
import uuid
import zipfile
from datetime import datetime
from urllib.parse import quote

MAX_ROWS = 500
MAX_PRODUCTS = 30
MAX_TEXT = 200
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
    _ensure_row_ids(c)


def _table_columns(c, table):
    return {row[1] for row in c.execute(f'PRAGMA table_info({table})')}


def _ensure_site_column(c):
    cols = _table_columns(c, 'size_sheets')
    if 'site' not in cols:
        c.execute("ALTER TABLE size_sheets ADD COLUMN site TEXT NOT NULL DEFAULT ''")


def _new_row_id():
    return uuid.uuid4().hex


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
    if any(bool(x) for x in (row.get('items') or [])):
        return True
    return any(bool(x) for x in (row.get('qtys') or []))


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
