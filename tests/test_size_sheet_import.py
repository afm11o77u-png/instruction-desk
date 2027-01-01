"""サイズ表のExcel取込（ダミーデータ・ダミー利用者のみ）。"""
from __future__ import annotations

import base64
import io
import sqlite3
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace

from openpyxl import Workbook

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import size_sheets

FORBIDDEN = '主管理者・現場２・現場３だけが利用できます。'


def _ensure_jsdom() -> None:
    check = subprocess.run(['node', '-e', "require('jsdom')"], cwd=ROOT, capture_output=True, text=True)
    if check.returncode == 0:
        return
    install = subprocess.run(
        ['npm', 'install', '--no-save', 'jsdom@24'],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if install.returncode != 0:
        raise RuntimeError(install.stdout + install.stderr)


def _db():
    c = sqlite3.connect(':memory:')
    c.row_factory = sqlite3.Row
    size_sheets.schema(c)
    return c


def _user(role, uid=1, name=None):
    return {
        'id': uid,
        'login': f'{role}@example.test',
        'name': name or f'{role}ダミー',
        'role': role,
        'must_change': 0,
        'active': 1,
        'manage': 0,
        'overview': 0,
    }


def _handler(role, uid=1):
    return SimpleNamespace(user=_user(role, uid), path='/api/size-sheets/import-preview')


def _b64(blob: bytes) -> str:
    return base64.b64encode(blob).decode('ascii')


def _sample_payload():
    return {
        'title': '往復サイズ表',
        'customer': 'ダミー商事',
        'site': '本社',
        'products': ['上着', 'ズボン'],
        'rows': [
            {
                'customer': 'ダミー商事',
                'department': '営業',
                'managementNo': '001',
                'name': '山田',
                'items': ['M', 'L'],
                'qtys': ['1', '2'],
                'employeeCode': 'E01',
                'note': 'メモ',
                'strike': False,
            },
            {
                'customer': '',
                'department': '',
                'managementNo': '',
                'name': '',
                'items': ['', ''],
                'qtys': ['', ''],
                'employeeCode': '',
                'note': '',
                'strike': False,
            },
            {
                'customer': 'ダミー商事',
                'department': '総務',
                'managementNo': '002',
                'name': '佐藤',
                'items': ['S', ''],
                'qtys': ['1', ''],
                'employeeCode': 'E02',
                'note': '',
                'strike': True,
            },
        ],
    }


def _custom_xlsx(*, rows=None, products=None, title='別形式サイズ表', customer_line='顧客名：別顧客'):
    wb = Workbook()
    ws = wb.active
    ws['A1'] = title
    ws.merge_cells('A1:F1')
    ws['A2'] = customer_line
    headers = ['所属', '管理番号', '名前', '社員コード'] + (products or ['ブルゾン']) + ['備考欄']
    for i, name in enumerate(headers, 1):
        ws.cell(4, i, name)
    data = rows or [['製造', 'A-1', '高橋', 'Z9', 'L×2', '至急']]
    for r, vals in enumerate(data, 5):
        for c, val in enumerate(vals, 1):
            ws.cell(r, c, val)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _corrupt_deflate_payload(blob, member):
    raw = bytearray(blob)
    with zipfile.ZipFile(io.BytesIO(blob), 'r') as zf:
        info = zf.getinfo(member)
    # local header: 30 bytes + filename + extra, then compressed data
    start = info.header_offset + 30 + len(info.filename.encode('utf-8')) + len(info.extra)
    if start + 4 < len(raw) and info.compress_size > 4:
        raw[start + 2] ^= 0xFF
        raw[start + 3] ^= 0xFF
    return bytes(raw)


def _rewrite_sheet_xml(blob, mutate):
    src = zipfile.ZipFile(io.BytesIO(blob), 'r')
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as dst:
        for info in src.infolist():
            data = src.read(info.filename)
            if info.filename == 'xl/worksheets/sheet1.xml' or info.filename.endswith('sheet2.xml'):
                text = data.decode('utf-8')
                data = mutate(text).encode('utf-8')
            dst.writestr(info, data)
    src.close()
    return out.getvalue()


def _xlsx_with_drawing(blob, *, kind, excel_row):
    src = zipfile.ZipFile(io.BytesIO(blob), 'r')
    names = set(src.namelist())
    sheet_name = 'xl/worksheets/sheet1.xml'
    rels_name = 'xl/worksheets/_rels/sheet1.xml.rels'
    drawing_name = 'xl/drawings/drawing_logo.xml'
    row_0 = excel_row - 1
    if kind == 'pic':
        anchor = (
            '<xdr:twoCellAnchor>'
            f'<xdr:from><xdr:col>0</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>{row_0}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>'
            f'<xdr:to><xdr:col>1</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>{excel_row}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>'
            '<xdr:pic><xdr:nvPicPr><xdr:cNvPr id="99" name="ロゴ"/><xdr:cNvPicPr/></xdr:nvPicPr>'
            '<xdr:blipFill/><xdr:spPr/></xdr:pic><xdr:clientData/></xdr:twoCellAnchor>'
        )
    else:
        anchor = ''
    drawing_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        + anchor +
        '</xdr:wsDr>'
    )
    sheet_xml = src.read(sheet_name).decode('utf-8')
    if 'xmlns:r=' not in sheet_xml:
        sheet_xml = sheet_xml.replace(
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"',
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"',
            1,
        )
    rel_id = 'rIdLogo'
    if rels_name in names:
        rels_xml = src.read(rels_name).decode('utf-8')
        rels_xml = rels_xml.replace(
            '</Relationships>',
            f'<Relationship Id="{rel_id}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing" Target="../drawings/drawing_logo.xml"/>'
            '</Relationships>',
            1,
        )
    else:
        rels_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="{rel_id}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing" Target="../drawings/drawing_logo.xml"/>'
            '</Relationships>'
        )
    if '<drawing ' not in sheet_xml:
        sheet_xml = sheet_xml.replace('</worksheet>', f'<drawing r:id="{rel_id}"/></worksheet>', 1)
    ctypes = src.read('[Content_Types].xml').decode('utf-8')
    override = '<Override PartName="/xl/drawings/drawing_logo.xml" ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/>'
    if override not in ctypes:
        ctypes = ctypes.replace('</Types>', override + '</Types>', 1)
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as dst:
        for info in src.infolist():
            data = src.read(info.filename)
            if info.filename == sheet_name:
                data = sheet_xml.encode('utf-8')
            elif info.filename == rels_name:
                data = rels_xml.encode('utf-8')
            elif info.filename == '[Content_Types].xml':
                data = ctypes.encode('utf-8')
            dst.writestr(info, data)
        if rels_name not in names:
            dst.writestr(rels_name, rels_xml.encode('utf-8'))
        dst.writestr(drawing_name, drawing_xml.encode('utf-8'))
    src.close()
    return out.getvalue()


def _filled_rows(rows):
    out = []
    for row in rows:
        out.append({
            'customer': row.get('customer') or '',
            'department': row.get('department') or '',
            'managementNo': row.get('managementNo') or '',
            'name': row.get('name') or '',
            'items': list(row.get('items') or []),
            'qtys': list(row.get('qtys') or []),
            'employeeCode': row.get('employeeCode') or '',
            'note': row.get('note') or '',
            'strike': bool(row.get('strike')),
        })
    return out


class SizeSheetImportTest(unittest.TestCase):
    def test_export_import_roundtrip_and_save_as_new(self):
        owner = _handler('owner', 1)
        payload = _sample_payload()
        exported = size_sheets.export_xlsx(owner, None, payload)
        self.assertEqual(exported[0], 200)
        blob = exported[1]
        self.assertTrue(blob.startswith(b'PK'))

        code, preview = size_sheets.import_preview(owner, None, {'file': _b64(blob)})
        self.assertEqual(code, 200, preview)
        self.assertTrue(preview['native'])
        self.assertEqual(preview['headerRow'], 2)
        self.assertEqual(preview['title'], '往復サイズ表')
        self.assertEqual(preview['customer'], 'ダミー商事')
        self.assertEqual(preview['site'], '本社')
        self.assertEqual(preview['products'], ['上着', 'ズボン'])
        self.assertEqual(preview['rowCount'], 2)
        self.assertEqual(preview['emptyRows'], [4])
        self.assertEqual(preview['unreadCount'], 0)
        self.assertEqual(_filled_rows(preview['rows']), _filled_rows(payload['rows']))

        c = _db()
        code, existing = size_sheets.save_sheet(owner, c, {
            'title': '既存サイズ表',
            'customer': '残す顧客',
            'products': ['商品1'],
            'rows': [{'name': '既存', 'items': ['M'], 'qtys': ['1']}],
        })
        self.assertEqual(code, 200, existing)

        code, saved = size_sheets.import_save(owner, c, {
            'file': _b64(blob),
            'title': preview['title'],
            'customer': preview['customer'],
            'site': preview['site'],
            'id': existing['id'],
        })
        self.assertEqual(code, 200, saved)
        self.assertNotEqual(saved['id'], existing['id'])
        self.assertEqual(saved['title'], '往復サイズ表')
        self.assertEqual(saved['customer'], 'ダミー商事')
        self.assertEqual(saved['site'], '本社')
        self.assertEqual(saved['products'], ['上着', 'ズボン'])
        self.assertEqual(_filled_rows(saved['rows']), _filled_rows(payload['rows']))

        code, kept = size_sheets.get_sheet(owner, c, existing['id'])
        self.assertEqual(code, 200)
        self.assertEqual(kept['title'], '既存サイズ表')
        self.assertEqual(kept['rows'][0]['name'], '既存')

        logs = size_sheets.list_logs(owner, c, saved['id'])
        self.assertEqual(logs[0], 200)
        self.assertTrue(any(item['action'] == 'create' for item in logs[1]['logs']))

        exported2 = size_sheets.export_xlsx(owner, None, saved)
        self.assertEqual(exported2[0], 200)
        code, preview2 = size_sheets.import_preview(owner, None, {'file': _b64(exported2[1])})
        self.assertEqual(code, 200, preview2)
        self.assertEqual(_filled_rows(preview2['rows']), _filled_rows(payload['rows']))

    def test_custom_mapping_and_size_qty_parse(self):
        owner = _handler('owner')
        blob = _custom_xlsx()
        code, preview = size_sheets.import_preview(owner, None, {'file': _b64(blob)})
        self.assertEqual(code, 200, preview)
        self.assertFalse(preview['native'])
        self.assertEqual(preview['headerRow'], 4)
        self.assertEqual(preview['title'], '別形式サイズ表')
        self.assertEqual(preview['customer'], '別顧客')
        roles = {item['header']: item['role'] for item in preview['mapping']}
        self.assertEqual(roles['所属'], 'department')
        self.assertEqual(roles['管理番号'], 'managementNo')
        self.assertEqual(roles['名前'], 'name')
        self.assertEqual(roles['社員コード'], 'employeeCode')
        self.assertEqual(roles['ブルゾン'], 'product')
        self.assertEqual(roles['備考欄'], 'note')
        self.assertEqual(preview['products'], ['ブルゾン'])
        self.assertEqual(preview['rows'][0]['department'], '製造')
        self.assertEqual(preview['rows'][0]['name'], '高橋')
        self.assertEqual(preview['rows'][0]['items'], ['L'])
        self.assertEqual(preview['rows'][0]['qtys'], ['2'])
        self.assertEqual(preview['rows'][0]['note'], '至急')

        mapping = []
        for item in preview['mapping']:
            role = item['role']
            if item['header'] == 'ブルゾン':
                role = 'skip'
            mapping.append({'index': item['index'], 'role': role, 'header': item['header']})
        code, remapped = size_sheets.import_preview(owner, None, {
            'file': _b64(blob),
            'headerRow': 4,
            'mapping': mapping,
        })
        self.assertEqual(code, 200, remapped)
        self.assertEqual(remapped['products'], [])
        self.assertEqual(remapped['rowCount'], 1)

        mapping = []
        for item in preview['mapping']:
            role = 'product' if item['header'] == '備考欄' else item['role']
            if item['header'] == '備考欄':
                mapping.append({'index': item['index'], 'role': 'product', 'productName': '備考欄'})
            else:
                mapping.append({'index': item['index'], 'role': role})
        code, as_prod = size_sheets.import_preview(owner, None, {
            'file': _b64(blob),
            'headerRow': 4,
            'mapping': mapping,
        })
        self.assertEqual(code, 200, as_prod)
        self.assertEqual(as_prod['products'], ['ブルゾン', '備考欄'])
        self.assertEqual(as_prod['rows'][0]['items'], ['L', '至急'])

    def test_numeric_merged_and_shared_strings(self):
        owner = _handler('owner')
        wb = Workbook()
        ws = wb.active
        ws['A1'] = '数値と結合'
        ws.merge_cells('A1:E1')
        headers = ['部署名', '管理番号', '氏名', '帽子', '枚数']
        # この見出しは native ではない
        for i, name in enumerate(['部署', '管理番号', '氏名', '帽子'], 1):
            ws.cell(3, i, name)
        ws.cell(4, 1, '倉庫')
        ws.cell(4, 2, 15)
        ws.cell(4, 3, '鈴木')
        ws.cell(4, 4, 58)
        ws.merge_cells('A4:A5')
        ws.cell(5, 2, 16)
        ws.cell(5, 3, '伊藤')
        ws.cell(5, 4, 'M')
        buf = io.BytesIO()
        wb.save(buf)
        code, preview = size_sheets.import_preview(owner, None, {'file': _b64(buf.getvalue())})
        self.assertEqual(code, 200, preview)
        self.assertEqual(preview['headerRow'], 3)
        self.assertEqual(preview['rows'][0]['managementNo'], '15')
        self.assertEqual(preview['rows'][0]['items'], ['58'])
        self.assertEqual(preview['rows'][1]['department'], '倉庫')
        self.assertEqual(preview['rows'][1]['name'], '伊藤')

    def test_limits_invalid_file_and_permissions(self):
        owner = _handler('owner')
        sales = _handler('sales', 11)
        blob = _custom_xlsx()

        code, denied = size_sheets.import_preview(sales, None, {'file': _b64(blob)})
        self.assertEqual(code, 403)
        self.assertEqual(denied['error'], FORBIDDEN)
        c = _db()
        code, denied_save = size_sheets.import_save(sales, c, {'file': _b64(blob), 'title': '不可'})
        self.assertEqual(code, 403)
        self.assertEqual(denied_save['error'], FORBIDDEN)

        for role, uid in (('floor2', 22), ('floor3', 33)):
            h = _handler(role, uid)
            code, preview = size_sheets.import_preview(h, None, {'file': _b64(blob)})
            self.assertEqual(code, 200, preview)

        code, bad = size_sheets.import_preview(owner, None, {'file': _b64(b'not-excel')})
        self.assertEqual(code, 400)
        self.assertIn('xlsx', bad['error'])

        code, empty = size_sheets.import_preview(owner, None, {})
        self.assertEqual(code, 400)

        huge = b'PK' + b'a' * (size_sheets.MAX_IMPORT_BYTES + 10)
        code, too_big = size_sheets.import_preview(owner, None, {'file': _b64(huge)})
        self.assertEqual(code, 400)
        self.assertEqual(too_big['error'], 'ファイルが大きすぎます。')

        too_many_products = [f'商品{i}' for i in range(1, 32)]
        wb = Workbook()
        ws = wb.active
        ws['A1'] = '上限商品'
        headers = ['部署', '氏名'] + too_many_products
        for i, name in enumerate(headers, 1):
            ws.cell(2, i, name)
        ws.cell(3, 1, '営業')
        ws.cell(3, 2, '山田')
        for i in range(31):
            ws.cell(3, 3 + i, 'M')
        buf = io.BytesIO()
        wb.save(buf)
        code, preview = size_sheets.import_preview(owner, None, {'file': _b64(buf.getvalue())})
        self.assertEqual(code, 200, preview)
        self.assertIn('商品列は30列までです。', preview['limitError'])
        code, saved = size_sheets.import_save(owner, c, {'file': _b64(buf.getvalue()), 'title': '上限商品'})
        self.assertEqual(code, 400)
        self.assertIn('商品列は30列までです。', saved['error'])

        wb = Workbook()
        ws = wb.active
        ws['A1'] = '上限行'
        ws.cell(2, 1, '部署')
        ws.cell(2, 2, '氏名')
        ws.cell(2, 3, '上着')
        for i in range(501):
            ws.cell(3 + i, 1, '営業')
            ws.cell(3 + i, 2, f'名{i}')
            ws.cell(3 + i, 3, 'M')
        buf = io.BytesIO()
        wb.save(buf)
        code, preview = size_sheets.import_preview(owner, None, {'file': _b64(buf.getvalue())})
        self.assertEqual(code, 200, preview)
        self.assertIn('行数は500行までです。', preview['limitError'])
        code, saved = size_sheets.import_save(owner, c, {'file': _b64(buf.getvalue()), 'title': '上限行'})
        self.assertEqual(code, 400)
        self.assertIn('行数は500行までです。', saved['error'])
        listed = size_sheets.list_sheets(owner, c)
        self.assertEqual(listed[1]['sheets'], [])

        long_note = 'あ' * 201
        wb = Workbook()
        ws = wb.active
        ws['A1'] = '長文'
        for i, name in enumerate(['部署', '氏名', '上着', '備考'], 1):
            ws.cell(2, i, name)
        ws.cell(3, 1, '営業')
        ws.cell(3, 2, '山田')
        ws.cell(3, 3, 'M')
        ws.cell(3, 4, long_note)
        buf = io.BytesIO()
        wb.save(buf)
        code, saved = size_sheets.import_save(owner, c, {'file': _b64(buf.getvalue()), 'title': '長文'})
        self.assertEqual(code, 400)
        self.assertIn('備考は200文字までです。', saved['error'])

    def test_unread_error_cells(self):
        owner = _handler('owner')
        wb = Workbook()
        ws = wb.active
        ws['A1'] = 'エラーセル'
        for i, name in enumerate(['部署', '氏名', '上着'], 1):
            ws.cell(2, i, name)
        ws.cell(3, 1, '営業')
        ws.cell(3, 2, '山田')
        ws.cell(3, 3, '#N/A')
        buf = io.BytesIO()
        wb.save(buf)
        code, preview = size_sheets.import_preview(owner, None, {'file': _b64(buf.getvalue())})
        self.assertEqual(code, 200, preview)
        self.assertGreaterEqual(preview['unreadCount'], 1)
        self.assertEqual(preview['unreadCells'][0]['row'], 3)

    def test_sheet_choice_number_format_limits_and_drawings(self):
        owner = _handler('owner')
        wb = Workbook()
        first = wb.active
        first.title = 'メモ'
        first['A1'] = '使わないシート'
        sized = wb.create_sheet('サイズ表')
        sized['A1'] = '複数シート表'
        for i, name in enumerate(['部署', '管理番号', '氏名', '社員番号', '上着'], 1):
            sized.cell(2, i, name)
        sized.cell(3, 1, '営業')
        sized.cell(3, 2, 12)
        sized.cell(3, 2).number_format = '00000'
        sized.cell(3, 3, '山田')
        sized.cell(3, 4, 7)
        sized.cell(3, 4).number_format = '00000'
        sized.cell(3, 5, 'M')
        buf = io.BytesIO()
        wb.save(buf)
        blob = buf.getvalue()

        code, preview = size_sheets.import_preview(owner, None, {'file': _b64(blob)})
        self.assertEqual(code, 200, preview)
        self.assertEqual(preview['sheets'], ['メモ', 'サイズ表'])
        self.assertEqual(preview['sheetIndex'], 1)
        self.assertEqual(preview['sheetName'], 'サイズ表')
        self.assertEqual(preview['rows'][0]['managementNo'], '00012')
        self.assertEqual(preview['rows'][0]['employeeCode'], '00007')
        self.assertEqual(preview['rows'][0]['name'], '山田')

        code, other = size_sheets.import_preview(owner, None, {'file': _b64(blob), 'sheet': 0})
        self.assertEqual(code, 200, other)
        self.assertEqual(other['sheetIndex'], 0)
        self.assertEqual(other['sheetName'], 'メモ')
        self.assertNotEqual(other.get('rows') and other['rows'][0].get('name'), '山田')

        exported = size_sheets.export_xlsx(owner, None, _sample_payload())
        self.assertEqual(exported[0], 200)
        code, roundtrip = size_sheets.import_preview(owner, None, {'file': _b64(exported[1])})
        self.assertEqual(code, 200, roundtrip)
        self.assertTrue(any(row.get('strike') for row in roundtrip['rows']))

        logo_blob = _xlsx_with_drawing(exported[1], kind='pic', excel_row=3)
        code, logo = size_sheets.import_preview(owner, None, {'file': _b64(logo_blob)})
        self.assertEqual(code, 200, logo)
        # 元の横線行以外は、ロゴだけでは取り消し線にしない
        strike_rows = [i for i, row in enumerate(logo['rows']) if row.get('strike')]
        original_strikes = [i for i, row in enumerate(roundtrip['rows']) if row.get('strike')]
        self.assertEqual(strike_rows, original_strikes)

        huge = _rewrite_sheet_xml(
            blob,
            lambda xml: xml.replace(
                '</worksheet>',
                '<mergeCells count="1"><mergeCell ref="A1:XFD2"/></mergeCells></worksheet>',
            ),
        )
        code, too_wide = size_sheets.import_preview(owner, None, {'file': _b64(huge)})
        self.assertEqual(code, 400)
        self.assertTrue('列数' in too_wide['error'] or '結合セル' in too_wide['error'])

        tall = _rewrite_sheet_xml(
            blob,
            lambda xml: xml.replace(
                '</worksheet>',
                '<mergeCells count="1"><mergeCell ref="A1:B600"/></mergeCells></worksheet>',
            ),
        )
        code, too_tall = size_sheets.import_preview(owner, None, {'file': _b64(tall)})
        self.assertEqual(code, 400)
        self.assertIn('行数', too_tall['error'])

        many = ''.join(f'<mergeCell ref="A{i}:B{i}"/>' for i in range(1, 5002))
        crowded = _rewrite_sheet_xml(
            blob,
            lambda xml: xml.replace(
                '</worksheet>',
                f'<mergeCells count="5001">{many}</mergeCells></worksheet>',
            ),
        )
        code, too_many = size_sheets.import_preview(owner, None, {'file': _b64(crowded)})
        self.assertEqual(code, 400)
        self.assertIn('結合セル', too_many['error'])

    def test_broken_zip_and_xml_return_400(self):
        owner = _handler('owner')
        bad_xml = io.BytesIO()
        with zipfile.ZipFile(bad_xml, 'w') as zf:
            zf.writestr('xl/workbook.xml', '<workbook><not-closed>')
            zf.writestr('xl/_rels/workbook.xml.rels', '<Relationships></Relationships>')
        code, broken_xml = size_sheets.import_preview(owner, None, {'file': _b64(bad_xml.getvalue())})
        self.assertEqual(code, 400)
        self.assertTrue(broken_xml['error'])

        good = _custom_xlsx()
        corrupted = _corrupt_deflate_payload(good, 'xl/workbook.xml')
        code, broken_zip = size_sheets.import_preview(owner, None, {'file': _b64(corrupted)})
        self.assertEqual(code, 400)
        self.assertTrue(broken_zip['error'])

        prepared = size_sheets.prepare_import_save(owner, {'file': _b64(good), 'title': '準備'})
        self.assertEqual(prepared[0], 200, prepared)
        self.assertNotIn('id', prepared[1])

    def test_syntax_and_jsdom(self):
        r = subprocess.run(['node', '--check', str(ROOT / 'size-sheets.js')], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        _ensure_jsdom()
        js = subprocess.run(
            ['node', str(ROOT / 'tests' / 'test_size_sheet_import.js')],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(js.returncode, 0, js.stdout + js.stderr)
        self.assertIn('ok', js.stdout)


if __name__ == '__main__':
    unittest.main()
