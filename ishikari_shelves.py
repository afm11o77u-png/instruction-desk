"""石狩倉庫2F 棚番号（配置図＋棚番号一覧）の保存・読込・Excel出力。

配置図と一覧は1つのデータ（JSON）で持つ。初期値は ishikari_2f_seed.json（元の静的ページと同じ内容）。
保存のたびに版を上げ、すべての版を ishikari_shelf_history に残す（前の版へ戻せるように）。

別倉庫（warehouse2）と、画面から追加した倉庫は倉庫キー付きの別テーブルに保存する。
石狩倉庫2Fの表・初期値・履歴・Excelテンプレートは変えない。
"""
import copy
import io
import json
import re
import secrets
import string
from datetime import datetime
from pathlib import Path

import local_assets

ROOT = Path(__file__).resolve().parent
# Real layout and template live outside git (data/local-assets/).
SEED_PATH = local_assets.path('ishikari_2f_seed.json')
TEMPLATE_XLSX = local_assets.path('stock-desk/static/ishikari-2f.xlsx')
EMPTY_GRID = dict(columns=[36] * 56, rows=[27] * 50, blocks=[], items=[])
ISHIKARI = 'ishikari-2f'
WAREHOUSE2 = 'warehouse2'
WAREHOUSE2_DEFAULT_NAME = '倉庫2'
WAREHOUSE2_SEED_PATH = ROOT / 'warehouse2_seed.json'
NAME_LIMIT = 40
CUSTOM_KEY = re.compile(r'^wh-[a-z0-9]{8}$')
_KEY_ALPHABET = string.ascii_lowercase + string.digits

MAX_BLOCKS = 3000
MAX_ITEMS = 3000
MAX_TEXT = 200
MAX_CUSTOMERS = 30
CUSTOMER_NAME_LIMIT = 60
COLOR = re.compile(r'#[0-9A-Fa-f]{6}')
ITEM_FIELDS = ('name', 'shelf', 'branch', 'all_branch', 'rack', 'note')
TEXT_DIRS = ('h', 'v', 'l', 'r')  # 横書き / 縦書き（上から下・改行は左列）/ 左に90° / 右に90°
TEXT_ROTATION = {'h': 0, 'v': 255, 'l': 90, 'r': 180}  # 255 は Excel の縦書き。180 は下向き90°


def block_dir(block):
    """文字の向き。dir が無ければ、以前の vertical が true のとき l、そうでなければ h。"""
    raw = block.get('dir') if isinstance(block, dict) else None
    if raw in TEXT_DIRS:
        return raw
    return 'l' if isinstance(block, dict) and bool(block.get('vertical')) else 'h'


def _checked_dir(block):
    raw = block.get('dir') if isinstance(block, dict) else None
    if isinstance(block, dict) and 'dir' in block and raw is not None and raw not in TEXT_DIRS:
        raise ValueError(f'配置図「{block.get("text", "")}」の文字の向きを確認してください。')
    return block_dir(block)


def seed():
    if not SEED_PATH.is_file():
        return copy.deepcopy(EMPTY_GRID)
    return json.loads(SEED_PATH.read_text(encoding='utf-8'))


def warehouse_param(value, active_keys=()):
    """クエリの warehouse。無し・空・石狩倉庫2F は従来どおり。warehouse2 と作成済みのキーだけ別倉庫。それ以外は None（404）。"""
    if value is None or value == '' or value == ISHIKARI:
        return ISHIKARI
    if value == WAREHOUSE2:
        return WAREHOUSE2
    if isinstance(value, str) and value in set(active_keys or ()):
        return value
    return None


def warehouse2_seed():
    """新倉庫の初期配置。顧客名は入っていない。方眼は columns 56 × rows 50。"""
    return json.loads(WAREHOUSE2_SEED_PATH.read_text(encoding='utf-8'))


def schema(c):
    c.execute('''CREATE TABLE IF NOT EXISTS ishikari_shelf_layout(
        id INTEGER PRIMARY KEY CHECK(id=1), version INTEGER NOT NULL, payload TEXT NOT NULL,
        updated_at TEXT NOT NULL, updated_by TEXT NOT NULL DEFAULT '')''')
    c.execute('''CREATE TABLE IF NOT EXISTS ishikari_shelf_history(
        version INTEGER PRIMARY KEY, payload TEXT NOT NULL, saved_at TEXT NOT NULL, saved_by TEXT NOT NULL DEFAULT '')''')


def read(c):
    """保存済みがなければ初期値（version 0）。"""
    schema(c)
    row = c.execute('SELECT version, payload, updated_at, updated_by FROM ishikari_shelf_layout WHERE id=1').fetchone()
    if not row:
        return dict(version=0, data=seed(), updated_at='', updated_by='')
    return dict(version=row[0], data=json.loads(row[1]), updated_at=row[2], updated_by=row[3])


def _text(value, label, limit=MAX_TEXT):
    if value is None:
        value = ''
    if not isinstance(value, str):
        value = str(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None
    if value is None or len(value) > limit:
        raise ValueError(f'{label}は{limit}文字以内で入力してください。')
    return value


def _int(value, label, low, high):
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError(f'{label}を確認してください。')
    return value


def _decimal(value, low, high, places, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise ValueError(label)
    return round(float(value), places)


def _block_customers(block):
    """顧客が無いブロックは None。あるときは id・name・dir・size・rot・x・y だけに整える。"""
    if 'customers' not in block or block.get('customers') is None:
        return None
    raw = block.get('customers')
    label = block.get('text', '')
    if raw == []:
        return None
    if not isinstance(raw, list):
        raise ValueError(f'配置図「{label}」の顧客を読めませんでした。')
    if len(raw) > MAX_CUSTOMERS:
        raise ValueError(f'配置図「{label}」の顧客は30件までです。')
    out, seen = [], set()
    for i, cust in enumerate(raw, 1):
        if not isinstance(cust, dict):
            raise ValueError(f'配置図「{label}」の{i}件目の顧客を確認してください。')
        cid = cust.get('id')
        if not isinstance(cid, str) or not cid or len(cid) > 40 or cid in seen:
            raise ValueError(f'配置図「{label}」の顧客のIDを確認してください。')
        seen.add(cid)
        name = cust.get('name')
        if not isinstance(name, str):
            raise ValueError(f'配置図「{label}」の顧客名を確認してください。')
        name = name.strip()
        if not name or len(name) > CUSTOMER_NAME_LIMIT or '\n' in name or '\r' in name:
            raise ValueError(f'配置図「{label}」の顧客名を確認してください。')
        direction = cust.get('dir')
        if direction not in TEXT_DIRS:
            raise ValueError(f'配置図「{label}」の顧客の文字の向きを確認してください。')
        where = f'配置図「{label}」の顧客の位置を確認してください。'
        out.append(dict(
            id=cid, name=name, dir=direction,
            size=_decimal(cust.get('size'), 6, 40, 1, f'配置図「{label}」の顧客の文字の大きさを確認してください。'),
            rot=_decimal(cust.get('rot'), -180, 180, 1, f'配置図「{label}」の顧客の回転を確認してください。'),
            x=_decimal(cust.get('x'), 0, 1, 3, where),
            y=_decimal(cust.get('y'), 0, 1, 3, where)))
    return out


def _excel_block_text(block):
    """顧客を持つブロックは、ブロック名と顧客名を改行で並べる。位置や向きは Excel では再現しない。"""
    customers = block.get('customers') if isinstance(block, dict) else None
    if not isinstance(customers, list) or not customers:
        return block['text']
    names = '\n'.join(cust['name'] for cust in customers)
    text = block.get('text', '')
    if str('' if text is None else text).strip():
        return f'{text}\n{names}'
    return names


def validate(data, base=None):
    """画面から届いた内容を確認し、決まった形に整える。おかしな値は保存しない。"""
    if not isinstance(data, dict):
        raise ValueError('保存する内容を読めませんでした。')
    base = base or seed()
    columns, rows = base['columns'], base['rows']  # 方眼（列幅・行高）は固定
    blocks, items = data.get('blocks'), data.get('items')
    if not isinstance(blocks, list) or not isinstance(items, list):
        raise ValueError('保存する内容を読めませんでした。')
    if len(blocks) > MAX_BLOCKS or len(items) > MAX_ITEMS:
        raise ValueError('件数が多すぎます。')
    ncol, nrow = len(columns), len(rows)
    out_blocks, ids = [], set()
    for i, b in enumerate(blocks, 1):
        if not isinstance(b, dict):
            raise ValueError(f'配置図の{i}件目を読めませんでした。')
        bid = _text(b.get('id'), f'配置図の{i}件目のID', 40)
        if not bid or bid in ids:
            raise ValueError(f'配置図の{i}件目のIDを確認してください。')
        ids.add(bid)
        r = _int(b.get('r'), f'配置図「{b.get("text", "")}」の行', 1, nrow)
        col = _int(b.get('c'), f'配置図「{b.get("text", "")}」の列', 1, ncol)
        rs = _int(b.get('rs'), f'配置図「{b.get("text", "")}」の高さ', 1, nrow - r + 1)
        cs = _int(b.get('cs'), f'配置図「{b.get("text", "")}」の幅', 1, ncol - col + 1)
        size = b.get('size')
        if isinstance(size, bool) or not isinstance(size, (int, float)) or not 6 <= size <= 40:
            raise ValueError(f'配置図「{b.get("text", "")}」の文字の大きさを確認してください。')
        bg, fg = b.get('bg'), b.get('fg')
        if not isinstance(bg, str) or not COLOR.fullmatch(bg) or not isinstance(fg, str) or not COLOR.fullmatch(fg):
            raise ValueError(f'配置図「{b.get("text", "")}」の色を確認してください。')
        border = b.get('border', '')
        if not isinstance(border, str) or not re.fullmatch(r't?r?b?l?', border):
            raise ValueError(f'配置図「{b.get("text", "")}」の枠線を確認してください。')
        direction = _checked_dir(b)
        text = _text(b.get('text'), '配置図の文字')
        customers = _block_customers(b)
        block = dict(id=bid, r=r, c=col, rs=rs, cs=cs, text=text,
                     size=round(float(size), 1), bg=bg, fg=fg, border=border,
                     vertical=direction != 'h', dir=direction)
        if customers:
            block['customers'] = customers
        out_blocks.append(block)
    taken = {}
    for blk in out_blocks:
        for r in range(blk['r'], blk['r'] + blk['rs']):
            for col in range(blk['c'], blk['c'] + blk['cs']):
                other = taken.setdefault((r, col), blk)
                if other is not blk:
                    raise ValueError(f'配置図の「{other["text"]}」と「{blk["text"]}」が重なっています。位置か大きさを直してから保存してください。')
    route = data.get('route') or []
    if not isinstance(route, list) or len(route) > MAX_BLOCKS:
        raise ValueError('ルートを読めませんでした。')
    block_ids = ids
    if any(not isinstance(x, str) or x not in block_ids for x in route) or len(set(route)) != len(route):
        raise ValueError('ルートに配置図にない棚か、同じ棚が2回入っています。ルートを確認してください。')
    out_items, ids = [], set()
    for i, it in enumerate(items, 1):
        if not isinstance(it, dict):
            raise ValueError(f'棚番号一覧の{i}行目を読めませんでした。')
        iid = _text(it.get('id'), f'棚番号一覧の{i}行目のID', 40)
        if not iid or iid in ids:
            raise ValueError(f'棚番号一覧の{i}行目のIDを確認してください。')
        ids.add(iid)
        row = dict(id=iid)
        for f in ITEM_FIELDS:
            row[f] = _text(it.get(f), f'棚番号一覧の{i}行目').strip()
        if not row['name']:
            raise ValueError(f'棚番号一覧の{i}行目の名称を入力してください。')
        out_items.append(row)
    return dict(columns=columns, rows=rows, blocks=out_blocks, items=out_items, route=list(route))


def save(c, data, base_version, user_name=''):
    """base_version が今の版と違えば保存しない（他の人の保存を上書きしない）。"""
    clean = validate(data, read(c)['data'])
    schema(c)
    c.execute('BEGIN IMMEDIATE')
    try:
        current = read(c)
        if base_version != current['version']:
            raise ConflictError('ほかの画面で先に保存されています。再読み込みしてから編集し直してください。')
        now = datetime.now().isoformat(timespec='seconds')
        if current['version'] == 0:
            # 初期値も版0として履歴に残す
            c.execute('INSERT OR IGNORE INTO ishikari_shelf_history VALUES(0,?,?,?)',
                      (json.dumps(current['data'], ensure_ascii=False), now, '初期値'))
        version = current['version'] + 1
        payload = json.dumps(clean, ensure_ascii=False)
        c.execute('INSERT INTO ishikari_shelf_history VALUES(?,?,?,?)', (version, payload, now, user_name or ''))
        c.execute('INSERT OR REPLACE INTO ishikari_shelf_layout VALUES(1,?,?,?,?)', (version, payload, now, user_name or ''))
        c.execute('COMMIT')
    except BaseException:
        c.execute('ROLLBACK')
        raise
    return dict(version=version, data=clean, updated_at=now, updated_by=user_name or '')


class ConflictError(ValueError):
    pass


def warehouse_schema(c):
    """新倉庫だけ。石狩倉庫2Fの ishikari_shelf_layout / history は作らないし触らない。"""
    c.execute('''CREATE TABLE IF NOT EXISTS shelf_layout_warehouses(
        warehouse TEXT PRIMARY KEY, version INTEGER NOT NULL, payload TEXT NOT NULL,
        updated_at TEXT NOT NULL, updated_by TEXT NOT NULL DEFAULT '')''')
    c.execute('''CREATE TABLE IF NOT EXISTS shelf_layout_warehouse_history(
        warehouse TEXT NOT NULL, version INTEGER NOT NULL, payload TEXT NOT NULL,
        saved_at TEXT NOT NULL, saved_by TEXT NOT NULL DEFAULT '',
        PRIMARY KEY(warehouse, version))''')
    c.execute('''CREATE TABLE IF NOT EXISTS shelf_layout_warehouse_names(
        warehouse TEXT PRIMARY KEY, name TEXT NOT NULL,
        updated_at TEXT NOT NULL, updated_by TEXT NOT NULL DEFAULT '')''')
    c.execute('''CREATE TABLE IF NOT EXISTS shelf_layout_warehouse_registry(
        warehouse TEXT PRIMARY KEY, created_at TEXT NOT NULL, deleted INTEGER NOT NULL DEFAULT 0)''')


def _table_exists(c, name):
    return c.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _active_custom(c, key):
    if not isinstance(key, str) or not CUSTOM_KEY.fullmatch(key):
        return False
    if not _table_exists(c, 'shelf_layout_warehouse_registry'):
        return False
    row = c.execute(
        'SELECT deleted FROM shelf_layout_warehouse_registry WHERE warehouse=?', (key,)).fetchone()
    return bool(row) and not row[0]


def active_warehouse_keys(c):
    """作成済みで、論理削除されていない倉庫キー。表が無ければ空（表は作らない）。"""
    if not _table_exists(c, 'shelf_layout_warehouse_registry'):
        return []
    return [row[0] for row in c.execute(
        'SELECT warehouse FROM shelf_layout_warehouse_registry WHERE deleted=0 ORDER BY rowid')]


def _known_extra(c, key):
    return key == WAREHOUSE2 or _active_custom(c, key)


def read_warehouse(c, key):
    """保存済みがなければ warehouse2 の seed（version 0）。追加した倉庫は作成時の内容。"""
    if not _known_extra(c, key):
        raise ValueError('倉庫が見つかりません。')
    warehouse_schema(c)
    row = c.execute(
        'SELECT version, payload, updated_at, updated_by FROM shelf_layout_warehouses WHERE warehouse=?',
        (key,)).fetchone()
    if not row:
        if key == WAREHOUSE2:
            return dict(version=0, data=warehouse2_seed(), updated_at='', updated_by='')
        raise ValueError('倉庫が見つかりません。')
    return dict(version=row[0], data=json.loads(row[1]), updated_at=row[2], updated_by=row[3])


def warehouse_name(c, key):
    if key == WAREHOUSE2 or _active_custom(c, key):
        if _table_exists(c, 'shelf_layout_warehouse_names'):
            row = c.execute('SELECT name FROM shelf_layout_warehouse_names WHERE warehouse=?', (key,)).fetchone()
            if row:
                return row[0]
        if key == WAREHOUSE2:
            return WAREHOUSE2_DEFAULT_NAME
    return '石狩倉庫2F'


def list_warehouses(c):
    """石狩倉庫2F、倉庫2、追加した倉庫（作成順）。論理削除したものは出さない。表が無ければ作らない。"""
    names = {}
    if _table_exists(c, 'shelf_layout_warehouse_names'):
        names = {row[0]: row[1] for row in c.execute('SELECT warehouse, name FROM shelf_layout_warehouse_names')}
    custom = [{'key': key, 'name': names.get(key) or key} for key in active_warehouse_keys(c)]
    return [
        {'key': ISHIKARI, 'name': '石狩倉庫2F'},
        {'key': WAREHOUSE2, 'name': names.get(WAREHOUSE2) or WAREHOUSE2_DEFAULT_NAME},
        *custom,
    ]


def _clean_name(value):
    if not isinstance(value, str):
        raise ValueError('倉庫の名前を入力してください。')
    name = value.strip()
    if not name or len(name) > NAME_LIMIT:
        raise ValueError('倉庫の名前は1〜40文字で入力してください。')
    if any(ord(ch) < 32 for ch in name):
        raise ValueError('倉庫の名前を確認してください。')
    return name


def rename_warehouse(c, key, name, user_name=''):
    """表示名だけを変える。配置の版は上げない。石狩倉庫2Fの名前は変えない。"""
    if key == ISHIKARI:
        raise ValueError('石狩倉庫2Fの名前は変更できません。')
    if not _known_extra(c, key):
        raise ValueError('倉庫が見つかりません。')
    clean = _clean_name(name)
    warehouse_schema(c)
    now = datetime.now().isoformat(timespec='seconds')
    c.execute('INSERT OR REPLACE INTO shelf_layout_warehouse_names VALUES(?,?,?,?)',
              (key, clean, now, user_name or ''))
    return dict(name=clean, warehouse=key, updated_at=now, updated_by=user_name or '')


def _fresh_block_id(used):
    while True:
        bid = 'b' + secrets.token_hex(4)
        if bid not in used:
            used.add(bid)
            return bid


def _empty_layout():
    """warehouse2 の seed と同じ方眼で、ブロックは無し。"""
    seed = warehouse2_seed()
    return dict(columns=list(seed['columns']), rows=list(seed['rows']), blocks=[], items=[], route=[])


def _copy_blocks(source):
    """方眼とブロックの見た目だけコピーする。顧客・棚番号一覧・ルートは空。id は振り直す。"""
    if not isinstance(source, dict):
        raise ValueError('コピー元の倉庫を読めませんでした。')
    used, blocks = set(), []
    for block in source.get('blocks') or []:
        if not isinstance(block, dict):
            raise ValueError('コピー元の配置図を読めませんでした。')
        direction = block_dir(block)
        blocks.append(dict(
            id=_fresh_block_id(used), r=block.get('r'), c=block.get('c'), rs=block.get('rs'), cs=block.get('cs'),
            text=block.get('text', ''), size=block.get('size'), bg=block.get('bg'), fg=block.get('fg'),
            border=block.get('border', ''), vertical=direction != 'h', dir=direction))
    return dict(columns=list(source.get('columns') or []), rows=list(source.get('rows') or []),
                blocks=blocks, items=[], route=[])


def _blank_copy(copy_from):
    return copy_from is None or copy_from == '' or copy_from == 'empty'


def _source_layout(c, copy_from):
    if _blank_copy(copy_from):
        return _empty_layout()
    if not isinstance(copy_from, str):
        raise ValueError('コピー元の倉庫が見つかりません。')
    if copy_from == ISHIKARI:
        return read(c)['data']
    if copy_from == WAREHOUSE2 or _active_custom(c, copy_from):
        return read_warehouse(c, copy_from)['data']
    raise ValueError('コピー元の倉庫が見つかりません。')


def _new_warehouse_key(c):
    for _ in range(20):
        key = 'wh-' + ''.join(secrets.choice(_KEY_ALPHABET) for _ in range(8))
        if not c.execute('SELECT 1 FROM shelf_layout_warehouse_registry WHERE warehouse=?', (key,)).fetchone():
            return key
    raise ValueError('倉庫を作成できませんでした。もう一度作成してください。')


def create_warehouse(c, name, copy_from, user_name=''):
    """倉庫を追加する。コピーするのは方眼とブロックだけ。版0として保存し、履歴は最初の保存で残す。"""
    clean = _clean_name(name)
    source = _source_layout(c, copy_from)
    data = source if _blank_copy(copy_from) else _copy_blocks(source)
    data = validate(data, data)
    warehouse_schema(c)
    c.execute('BEGIN IMMEDIATE')
    try:
        key = _new_warehouse_key(c)
        now = datetime.now().isoformat(timespec='seconds')
        payload = json.dumps(data, ensure_ascii=False)
        c.execute('INSERT INTO shelf_layout_warehouses VALUES(?,?,?,?,?)',
                  (key, 0, payload, now, user_name or ''))
        c.execute('INSERT OR REPLACE INTO shelf_layout_warehouse_names VALUES(?,?,?,?)',
                  (key, clean, now, user_name or ''))
        c.execute('INSERT INTO shelf_layout_warehouse_registry(warehouse, created_at, deleted) VALUES(?,?,0)',
                  (key, now))
        c.execute('COMMIT')
    except BaseException:
        c.execute('ROLLBACK')
        raise
    return dict(version=0, data=data, updated_at=now, updated_by=user_name or '', warehouse=key, name=clean)


def delete_warehouse(c, key):
    """一覧から外すだけ。配置と履歴は残す。石狩倉庫2Fと倉庫2は削除できない。"""
    if key == ISHIKARI:
        raise ValueError('石狩倉庫2Fは削除できません。')
    if key == WAREHOUSE2:
        raise ValueError('倉庫2は削除できません。')
    if not _active_custom(c, key):
        raise ValueError('倉庫が見つかりません。')
    c.execute('UPDATE shelf_layout_warehouse_registry SET deleted=1 WHERE warehouse=?', (key,))
    return dict(deleted=True, warehouse=key)


def _grid_base(c, key):
    """warehouse2 は seed。追加した倉庫は作成時に保存したその倉庫の方眼。"""
    if key == WAREHOUSE2:
        return warehouse2_seed()
    return read_warehouse(c, key)['data']


def save_warehouse(c, data, base_version, user_name='', key=WAREHOUSE2):
    """新倉庫の保存。版の衝突は倉庫ごと。方眼の基準は倉庫による。"""
    if not _known_extra(c, key):
        raise ValueError('倉庫が見つかりません。')
    clean = validate(data, _grid_base(c, key))
    warehouse_schema(c)
    c.execute('BEGIN IMMEDIATE')
    try:
        current = read_warehouse(c, key)
        if base_version != current['version']:
            raise ConflictError('ほかの画面で先に保存されています。再読み込みしてから編集し直してください。')
        now = datetime.now().isoformat(timespec='seconds')
        if current['version'] == 0:
            c.execute('INSERT OR IGNORE INTO shelf_layout_warehouse_history VALUES(?,?,?,?,?)',
                      (key, 0, json.dumps(current['data'], ensure_ascii=False), now, '初期値'))
        version = current['version'] + 1
        payload = json.dumps(clean, ensure_ascii=False)
        c.execute('INSERT INTO shelf_layout_warehouse_history VALUES(?,?,?,?,?)',
                  (key, version, payload, now, user_name or ''))
        c.execute('INSERT OR REPLACE INTO shelf_layout_warehouses VALUES(?,?,?,?,?)',
                  (key, version, payload, now, user_name or ''))
        c.execute('COMMIT')
    except BaseException:
        c.execute('ROLLBACK')
        raise
    return dict(version=version, data=clean, updated_at=now, updated_by=user_name or '')


def _col(n):
    s = ''
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def build_xlsx(data, use_template=True):
    """元のExcelを型にして、配置図と一覧を保存済みの内容で書き直す。

    use_template が偽のときはテンプレートを開かず、配置図と一覧の2シートから作る（新倉庫）。
    """
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    if use_template and TEMPLATE_XLSX.is_file():
        wb = openpyxl.load_workbook(str(TEMPLATE_XLSX))
    else:
        wb = openpyxl.Workbook()
        wb.create_sheet()
        if not use_template:
            wb.worksheets[0].title = '配置図'
            wb.worksheets[1].title = '一覧'
    ws, lst = wb.worksheets[0], wb.worksheets[1]
    for rng in list(ws.merged_cells.ranges):
        ws.unmerge_cells(str(rng))
    for row in ws.iter_rows(min_row=1, max_row=max(ws.max_row, len(data['rows'])), max_col=max(ws.max_column, len(data['columns']))):
        for cell in row:
            cell.value = None
            cell.fill = PatternFill()
            cell.border = Border()
            cell.font = Font()
    side = Side(style='thin', color='FF6D8479')
    for b in data['blocks']:
        top, left = b['r'], b['c']
        bottom, right = top + b['rs'] - 1, left + b['cs'] - 1
        fill = PatternFill('solid', fgColor='FF' + b['bg'][1:].upper())
        for r in range(top, bottom + 1):
            for col in range(left, right + 1):
                cell = ws.cell(r, col)
                cell.fill = fill
                if b['border']:
                    cell.border = Border(
                        top=side if 't' in b['border'] and r == top else Side(),
                        bottom=side if 'b' in b['border'] and r == bottom else Side(),
                        left=side if 'l' in b['border'] and col == left else Side(),
                        right=side if 'r' in b['border'] and col == right else Side())
        head = ws.cell(top, left)
        head.value = _excel_block_text(b)
        head.font = Font(name='Meiryo', bold=True, size=round(b['size'] * 0.75 * 2) / 2, color='FF' + b['fg'][1:].upper())
        head.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True,
                                   text_rotation=TEXT_ROTATION[block_dir(b)])
        if bottom > top or right > left:
            ws.merge_cells(f'{_col(left)}{top}:{_col(right)}{bottom}')
    # 一覧：5行目が見出し、6行目から
    style_row = [copy.copy(lst.cell(6, col)._style) for col in range(1, 7)]
    if lst.max_row >= 6:
        lst.delete_rows(6, lst.max_row - 5)
    if not use_template:
        for col, label in enumerate(('名称', '棚番号', '名称別の枝番号', '棚全体の枝番号', 'ラック', '確認事項'), 1):
            lst.cell(5, col, label)
        for i, width in enumerate(data['columns'], 1):
            ws.column_dimensions[_col(i)].width = round(max(width, 12) / 8, 2)
        for i, height in enumerate(data['rows'], 1):
            ws.row_dimensions[i].height = height
    for i, it in enumerate(data['items']):
        r = 6 + i
        for col, f in enumerate(ITEM_FIELDS, 1):
            value = it[f]
            if f == 'shelf' and re.fullmatch(r'\d{1,6}', value or ''):
                value = int(value)
            cell = lst.cell(r, col, value if value != '' else None)
            cell._style = copy.copy(style_row[col - 1])
        lst.row_dimensions[r].height = 18.75
    if lst.auto_filter and lst.auto_filter.ref:
        lst.auto_filter.ref = f'A5:F{max(6, 5 + len(data["items"]))}'
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
