"""顧客ごとのバーコードラベル印字レイアウトの検証。

テンプレートの定義は barcode-label.js 側。ここは保存形の normalize のみ。
"""
from __future__ import annotations

import json

SIZES = ('50x24', '50x26', '50x80')
TEMPLATES = ('emp',)
ROW_TYPES = ('text', 'barcode')
TEXT_FIELDS = (
    'customer_name', 'employee_code', 'wearer_name', 'department',
    'product_name', 'product_code', 'color', 'embroidery', 'size',
    'inseam', 'asset_code', 'unit_barcode', 'none',
)
BARCODE_FIELDS = ('none', 'employee_code', 'product_code', 'asset_code', 'unit_barcode')
ALIGNS = ('left', 'center', 'right')
MAX_JSON_CHARS = 4000
MAX_ROWS = 6
MIN_SIZE_PT = 5
MAX_SIZE_PT = 20
MIN_HEIGHT_MM = 3
MAX_HEIGHT_MM = 12


def _error(message):
    raise ValueError(message)


def normalize(value):
    """Validate layout. None / '' / empty → None（標準に戻す）。不正は日本語 ValueError。"""
    if value is None or value == '':
        return None
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            _error('バーコードラベルの設定を確認してください。')
    if not isinstance(value, dict):
        _error('バーコードラベルの設定を確認してください。')
    encoded = json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    if len(encoded) > MAX_JSON_CHARS:
        _error('バーコードラベルの設定が長すぎます（%d文字以内）。' % MAX_JSON_CHARS)

    version = value.get('version')
    if version != 1:
        _error('バーコードラベルの版を確認してください。')
    template = value.get('template')
    if template not in TEMPLATES:
        _error('バーコードラベルのテンプレートを確認してください。')
    size = value.get('size')
    if size not in SIZES:
        _error('ラベルサイズは 50×24／50×26／50×80 から選んでください。')
    rows = value.get('rows')
    if not isinstance(rows, list) or not (1 <= len(rows) <= MAX_ROWS):
        _error('ラベルの行は1〜%d行にしてください。' % MAX_ROWS)

    out_rows = []
    barcode_count = 0
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            _error('%d行目の内容を確認してください。' % i)
        rtype = row.get('type')
        if rtype not in ROW_TYPES:
            _error('%d行目の種類を確認してください。' % i)
        cells = row.get('cells')
        if not isinstance(cells, list) or not (1 <= len(cells) <= 2):
            _error('%d行目の項目は1〜2個にしてください。' % i)
        out_cells = []
        if rtype == 'text':
            for j, cell in enumerate(cells, 1):
                if not isinstance(cell, dict):
                    _error('%d行目の項目%dを確認してください。' % (i, j))
                field = cell.get('field')
                if field not in TEXT_FIELDS:
                    _error('%d行目の項目を確認してください。' % i)
                bold = cell.get('bold', False)
                if not isinstance(bold, bool):
                    _error('%d行目の太字設定を確認してください。' % i)
                size_pt = cell.get('size_pt', 8)
                if type(size_pt) is not int or not (MIN_SIZE_PT <= size_pt <= MAX_SIZE_PT):
                    _error('文字サイズは%d〜%dにしてください。' % (MIN_SIZE_PT, MAX_SIZE_PT))
                align = cell.get('align', 'left')
                if align not in ALIGNS:
                    _error('%d行目の文字位置を確認してください。' % i)
                wrap = cell.get('wrap', False)
                if not isinstance(wrap, bool):
                    _error('%d行目の折り返し設定を確認してください。' % i)
                out_cells.append(dict(field=field, bold=bold, size_pt=size_pt, align=align, wrap=wrap))
            out_rows.append(dict(type='text', cells=out_cells))
        else:
            barcode_count += 1
            if size == '50x80':
                _error('50×80 のラベルではバーコード行を使えません。')
            # 旧形式（2セル／unit_barcode 以外）は読み替えて1本に固定する
            for j, cell in enumerate(cells, 1):
                if not isinstance(cell, dict):
                    _error('%d行目のバーコード項目を確認してください。' % i)
            height_mm = row.get('height_mm', 7)
            if type(height_mm) is not int and type(height_mm) is not float:
                _error('バーコードの高さを確認してください。')
            height_mm = int(height_mm) if float(height_mm) == int(height_mm) else height_mm
            if type(height_mm) is float:
                if not (MIN_HEIGHT_MM <= height_mm <= MAX_HEIGHT_MM):
                    _error('バーコードの高さは%d〜%d mmにしてください。' % (MIN_HEIGHT_MM, MAX_HEIGHT_MM))
            elif type(height_mm) is not int or not (MIN_HEIGHT_MM <= height_mm <= MAX_HEIGHT_MM):
                _error('バーコードの高さは%d〜%d mmにしてください。' % (MIN_HEIGHT_MM, MAX_HEIGHT_MM))
            show_text = row.get('show_text', True)
            if not isinstance(show_text, bool):
                _error('バーコード下の文字表示を確認してください。')
            out_rows.append(dict(type='barcode', cells=[dict(field='unit_barcode')], height_mm=height_mm, show_text=show_text))

    if barcode_count > 1:
        _error('バーコードの行は1つまでにしてください。')

    result = dict(version=1, template=template, size=size, rows=out_rows)
    encoded = json.dumps(result, ensure_ascii=False, separators=(',', ':'))
    if len(encoded) > MAX_JSON_CHARS:
        _error('バーコードラベルの設定が長すぎます（%d文字以内）。' % MAX_JSON_CHARS)
    return result


def encode_for_storage(value):
    """normalize した結果を DB 用 TEXT にする。None → ''。"""
    normalized = normalize(value)
    if normalized is None:
        return ''
    return json.dumps(normalized, ensure_ascii=False, separators=(',', ':'))


def parse_stored(raw):
    """DB の TEXT を API 用オブジェクト（未設定は null）にする。壊れていれば null。"""
    text = (raw or '').strip()
    if not text:
        return None
    try:
        return normalize(json.loads(text))
    except (ValueError, json.JSONDecodeError, TypeError):
        return None
