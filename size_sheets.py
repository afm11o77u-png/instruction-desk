"""サイズ表作成（主管理者・現場２・現場３専用）。DB保存・一覧・Excel出力を担当。"""
from __future__ import annotations

import io
import json
from datetime import datetime
from urllib.parse import quote

MAX_ROWS = 500
MAX_PRODUCTS = 30
MAX_TEXT = 200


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
            products_json TEXT NOT NULL DEFAULT '[]',
            rows_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT '',
            updated_by TEXT NOT NULL DEFAULT ''
        )'''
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


def _normalize_rows(raw, product_count: int) -> list[dict]:
    out = []
    if not isinstance(raw, list):
        return out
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
        row = {
            'customer': _clean(entry.get('customer'), 100),
            'department': _clean(entry.get('department'), 100),
            'managementNo': _clean(entry.get('managementNo'), 60),
            'name': _clean(entry.get('name'), 100),
            'items': items,
            'qtys': qtys,
            'employeeCode': _clean(entry.get('employeeCode'), 60),
            'note': _clean(entry.get('note'), 200),
        }
        out.append(row)
    return out


def _is_filled_row(row: dict) -> bool:
    if any(row.get(k) for k in ('customer', 'department', 'managementNo', 'name', 'employeeCode', 'note')):
        return True
    if any(bool(x) for x in (row.get('items') or [])):
        return True
    return any(bool(x) for x in (row.get('qtys') or []))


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


def list_sheets(handler, c):
    blocked = _require(handler.user)
    if blocked:
        return blocked
    schema(c)
    rows = c.execute(
        'SELECT id, title, customer, products_json, rows_json, updated_at, updated_by '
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
    now = datetime.now().isoformat(timespec='seconds')
    actor = _clean(handler.user['name'] or handler.user['login'], 80)
    pj = json.dumps(products, ensure_ascii=False)
    rj = json.dumps(rows, ensure_ascii=False)
    sid = d.get('id')
    if sid:
        try:
            sid = int(sid)
        except (TypeError, ValueError):
            return 400, {'error': 'サイズ表IDが不正です。'}
        exists = c.execute('SELECT id FROM size_sheets WHERE id=?', (sid,)).fetchone()
        if not exists:
            return 404, {'error': 'サイズ表が見つかりません。'}
        c.execute(
            'UPDATE size_sheets SET title=?, customer=?, products_json=?, rows_json=?, updated_at=?, updated_by=? WHERE id=?',
            (title, customer, pj, rj, now, actor, sid),
        )
    else:
        cur = c.execute(
            'INSERT INTO size_sheets(title, customer, products_json, rows_json, created_at, updated_at, updated_by) '
            'VALUES(?,?,?,?,?,?,?)',
            (title, customer, pj, rj, now, now, actor),
        )
        sid = cur.lastrowid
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
    row = c.execute('SELECT id FROM size_sheets WHERE id=?', (sid,)).fetchone()
    if not row:
        return 404, {'error': 'サイズ表が見つかりません。'}
    c.execute('DELETE FROM size_sheets WHERE id=?', (sid,))
    return 200, {'ok': True}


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
    products = _normalize_products(d.get('products'))
    rows = [r for r in _normalize_rows(d.get('rows'), len(products)) if _is_filled_row(r)]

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
    tcell = ws.cell(1, 1, f'{title}（{len(rows)}名）')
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
    for ri, row in enumerate(rows, start=1):
        rnum = ri + 2
        ws.row_dimensions[rnum].height = 20
        combined = _combine_mgmt_name(row['managementNo'], row['name'])
        prod_vals = []
        for i in range(len(products)):
            prod_vals.append(row['items'][i] if i < len(row['items']) else '')
            prod_vals.append(row['qtys'][i] if i < len(row['qtys']) else '')
        vals = [ri, row['customer'], row['department'], row['managementNo'], combined, row['name']] + prod_vals + [row['employeeCode'], row['note']]
        is_zebra = (ri % 2 == 0)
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
    safe_name = ''.join(ch for ch in title if ch not in '\\/:*?"<>|')[:60] or 'size_sheet'
    stamp = datetime.now().strftime('%Y%m%d')
    fname = f'{safe_name}_{stamp}.xlsx'
    return (
        200,
        buf.getvalue(),
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        {'Content-Disposition': f"attachment; filename*=UTF-8''{quote(fname)}"},
    )
