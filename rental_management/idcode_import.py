"""旧識別コードマスタから制服個体（units）を取り込む。"""
from __future__ import annotations

import base64
import csv
import io
import json
import math
import re
import threading
import unicodedata
from collections import Counter, OrderedDict
from datetime import date, datetime
from pathlib import Path

import product_display as customer_product_display
from rental_management import legacy_import as legacy
from rental_management import service as rental

EXTERNAL_PREFIX = 'oldmc:'
KID_PREFIX = 'oldkid:'
KEEP_OLD_SIZE = '__keep_old__'
SKIP_PRODUCT = '__skip__'
SITE_KEY_SEP = '@@site@@'
UNSET_SITE_NAME = '拠点未設定'
IDCODE_SHEET = 'dbo_M_識別コードマスタ'
PRODUCT_SHEET = 'dbo_M_商品マスタ'
REQUIRED_HEADERS = (
    'MasterCode', 'KID', '商品枝番号', 'サイズ', '総丈', '台帳コード', '顧客コード', '商品コード',
    '状態フラグ', '返却フラグ', '登録年月日', '最終入荷日', '最終出荷日', '洗濯回数', '廃棄日',
    '入出庫日', '棚番号', '請求顧客コード', '請求日', '請求返却日', '請求金額', '確認フラグ',
    '補修フラグ', '在庫フラグ', 'プレスフラグ', '削除フラグ',
)
PRODUCT_REQUIRED = ('商品コード',)
PRODUCT_OPTIONAL = ('商品名', '削除フラグ')
LEGACY_KEEP = (
    '状態フラグ', '確認フラグ', '補修フラグ', '在庫フラグ', 'プレスフラグ', '台帳コード',
    '顧客コード', '商品コード', 'サイズ', '最終入荷日', '最終出荷日', '入出庫日',
)
INVISIBLE = re.compile('[\ufeff\u200b-\u200d\u2060\xa0]')
SERVICE_LABELS = frozenset({'レンタル', 'リース', 'CL'})
CODE_TO_LABEL = {'P': 'レンタル', 'R': 'リース', 'O': 'CL'}
CONTRACT_REQUIRED = ('KID', '契約区分')
CONTRACT_OPTIONAL = ('削除フラグ',)
NOT_ON_CUSTOMER_CONTRACT = 'この顧客の契約に登録された商品ではありません'
CONTRACT_MISS_REASONS = (
    '対応商品が着用者の契約にありません',
    '着用者に契約が紐づいていません',
    '選んだ契約にこの商品がありません',
    '選んだ契約が区分と一致しません',
    NOT_ON_CUSTOMER_CONTRACT,
)
SERVICE_TYPE_ORDER = ('レンタル', 'リース', 'CL')
LEDGER_SHEET = 'dbo_M_顧客台帳'
LEDGER_REQUIRED = ('台帳コード', '顧客コード', '商品コード', '単価1', '単価2', '削除フラグ')
# 実ファイルの見出しは 単価_1 / 単価_2。正規名がある列を優先し、無いときだけ別名を使う。
LEDGER_HEADER_ALIASES = {
    '単価_1': '単価1',
    '単価_2': '単価2',
}
DETAIL_LIMIT = 200
ERROR_DETAIL_LIMIT = 500
PRICE_UNMATCHED = '未一致'
PRICE_BLANK = '空'
# 顧客台帳カンペの dbo_M_顧客台帳 / dbo_M_商品マスタ、および識別コードマスタ本体。
MASTER_FILE_MAX_BYTES = 15_000_000
# 識別コードマスタ本体だけ 4万行まで。着用者・部署・商品マスタ等は legacy.MAX_ROWS（2万行）。
IDCODE_MAX_ROWS = 40_000
# 識別コードマスタ・商品マスタ・顧客台帳（各15MB）＋旧契約マスタ（8MB）を
# Base64 で同時に送っても収まる。4ファイル×8MB の従来式も下回らない。
MAX_REQUEST_BYTES = max(
    legacy.MAX_REQUEST_BYTES,
    int(4 * legacy.MAX_BYTES * 4 / 3) + 500_000,
    int((3 * MASTER_FILE_MAX_BYTES + legacy.MAX_BYTES) * 4 / 3) + 500_000,
)
# パース済み Excel はプロセス内だけに置き、ディスクへは書かない。
_PREVIEW_PARSE_CACHE_MAX = 8
_preview_parse_cache = OrderedDict()
_preview_parse_lock = threading.Lock()


def clear_preview_parse_cache():
    with _preview_parse_lock:
        _preview_parse_cache.clear()


def _preview_cache_get(kind, digest):
    if not digest:
        return None
    key = (kind, digest)
    with _preview_parse_lock:
        if key not in _preview_parse_cache:
            return None
        _preview_parse_cache.move_to_end(key)
        return _preview_parse_cache[key]


def _preview_cache_put(kind, digest, value):
    if not digest:
        return
    key = (kind, digest)
    with _preview_parse_lock:
        _preview_parse_cache[key] = value
        _preview_parse_cache.move_to_end(key)
        while len(_preview_parse_cache) > _PREVIEW_PARSE_CACHE_MAX:
            _preview_parse_cache.popitem(last=False)


def _body_hash(body, key):
    value = body.get(key)
    return value if isinstance(value, str) else ''


def _preview_idcode_table(body):
    raw = body.get('file')
    digest = _body_hash(body, 'file_hash')
    if raw:
        blob, _sheet, table = legacy.read_table(
            raw, body.get('filename', ''),
            required=REQUIRED_HEADERS, optional=(), preferred_sheet=IDCODE_SHEET, label='識別コードマスタ',
            max_rows=IDCODE_MAX_ROWS,
            max_bytes=MASTER_FILE_MAX_BYTES,
            size_label='識別コードマスタ',
        )
        digest = legacy.file_hash(blob)
        _preview_cache_put('idcode', digest, table)
        return table, digest, False
    if digest:
        table = _preview_cache_get('idcode', digest)
        if table is None:
            return None, digest, True
        return table, digest, False
    blob, _sheet, table = legacy.read_table(
        raw, body.get('filename', ''),
        required=REQUIRED_HEADERS, optional=(), preferred_sheet=IDCODE_SHEET, label='識別コードマスタ',
        max_rows=IDCODE_MAX_ROWS,
        max_bytes=MASTER_FILE_MAX_BYTES,
        size_label='識別コードマスタ',
    )
    digest = legacy.file_hash(blob)
    _preview_cache_put('idcode', digest, table)
    return table, digest, False


def _preview_optional_parsed(kind, raw, filename, digest, parser, empty):
    digest = digest if isinstance(digest, str) else ''
    if raw:
        blob, parsed = parser(raw, filename)
        file_digest = legacy.file_hash(blob) if blob else ''
        if file_digest:
            _preview_cache_put(kind, file_digest, parsed)
        return parsed, file_digest, False
    if digest:
        parsed = _preview_cache_get(kind, digest)
        if parsed is None:
            return empty, digest, True
        return parsed, digest, False
    return empty, '', False


def master_upload_text_limit():
    return legacy.upload_text_limit(MASTER_FILE_MAX_BYTES)


def service_label_of(service_type):
    if service_type in ('CL', 'クリーニングのみ'):
        return 'CL'
    if service_type in ('レンタル', 'リース'):
        return service_type
    return ''


def service_matches(label, service_type):
    if not label:
        return True
    return service_label_of(service_type) == label


def split_site_token(code):
    """旧商品コードから拠点付き接尾辞を外す。(code, site_id or None)。"""
    text = str(code or '')
    if SITE_KEY_SEP not in text:
        return text, None
    base, site_id = text.rsplit(SITE_KEY_SEP, 1)
    return base, site_id


def site_product_map_key(cid, service, code, site_id):
    return product_map_key(cid, service, code) + SITE_KEY_SEP + str(site_id or '')


def site_size_map_key(cid, code, site_id, old_size):
    return f'{cid}|{code}{SITE_KEY_SEP}{site_id or ""}|{old_size}'


def wearer_site_id(wearer):
    return str((wearer or {}).get('site_id') or '')


def parse_split_site_keys(raw):
    if raw is None:
        return None
    if not isinstance(raw, (list, tuple, set)):
        return set()
    keys = set()
    for item in raw:
        text = str(item or '').strip()
        if text:
            keys.add(text)
    return keys


def split_keys_from_saved_pairs(pairs, groups_or_rows):
    """保存済み (cid, code) から、今回の基本キー集合を作る。"""
    keys = set()
    for cid, service, code in groups_or_rows:
        if (cid, code) in pairs:
            keys.add(product_map_key(cid, service, code))
    return keys


def is_split_base_key(cid, service, code, split_keys):
    if not split_keys:
        return False
    return product_map_key(cid, service, code) in split_keys or f'{cid}|{code}' in split_keys


def parse_product_key(key):
    """(customer_id, service_label, old_product_code)。区分なしは従来の customer|code。"""
    if isinstance(key, (list, tuple)):
        if len(key) == 2:
            return (int(key[0]), '', str(key[1]))
        if len(key) == 3:
            return (int(key[0]), str(key[1]), str(key[2]))
        if len(key) == 4:
            return (int(key[0]), str(key[1]), str(key[2]))
        return None
    if not isinstance(key, str) or '|' not in key:
        return None
    cid_s, rest = key.split('|', 1)
    try:
        cid = int(cid_s)
    except ValueError:
        return None
    if '|' in rest:
        service, code = rest.split('|', 1)
        if service in SERVICE_LABELS or service == '':
            return (cid, service, code)
    return (cid, '', rest)


def _optional_contract_id(value):
    if value in (None, '') or isinstance(value, bool):
        return None
    try:
        contract = int(value)
    except (TypeError, ValueError):
        return None
    if contract <= 0:
        return None
    return contract


def is_skip_choice(value):
    """「取り込まない」指定か。生の値と parse 済みの (None, SKIP_PRODUCT) の両方を見る。"""
    if value == SKIP_PRODUCT:
        return True
    if isinstance(value, str) and value.strip() == SKIP_PRODUCT:
        return True
    if isinstance(value, dict):
        hid = value.get('customer_product_id', value.get('id'))
        return hid == SKIP_PRODUCT or (isinstance(hid, str) and hid.strip() == SKIP_PRODUCT)
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return is_skip_choice(value[1])
    return False


def parse_choice(value):
    """(contract_id or None, customer_product_id または 'cl:...' )。旧形式の商品IDだけも受け付ける。"""
    if isinstance(value, bool) or value is None:
        return None
    if is_skip_choice(value):
        return (None, SKIP_PRODUCT)
    if isinstance(value, dict):
        custom = value.get('custom_item_key')
        if rental.is_custom_item_key(custom):
            contract = _optional_contract_id(value.get('contract_id'))
            if value.get('contract_id') not in (None, '') and contract is None:
                return None
            return (contract, custom)
        hid = value.get('customer_product_id', value.get('id'))
        if rental.is_custom_item_key(hid):
            contract = _optional_contract_id(value.get('contract_id'))
            if value.get('contract_id') not in (None, '') and contract is None:
                return None
            return (contract, hid)
        contract_id = value.get('contract_id')
        if isinstance(hid, bool) or hid in (None, ''):
            return None
        try:
            hid = int(hid)
            contract = None if contract_id in (None, '') or isinstance(contract_id, bool) else int(contract_id)
        except (TypeError, ValueError):
            return None
        if hid <= 0 or (contract is not None and contract <= 0):
            return None
        return (contract, hid)
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return parse_choice(dict(contract_id=value[0], customer_product_id=value[1]))
    if isinstance(value, int):
        return (None, value) if value > 0 else None
    if isinstance(value, str):
        text = value.strip()
        if rental.is_custom_item_key(text):
            return (None, text)
        if text.isdigit():
            number = int(text)
            return (None, number) if number > 0 else None
        if '|' in text:
            left, right = text.split('|', 1)
            if rental.is_custom_item_key(right):
                if left.isdigit() and int(left) > 0:
                    return (int(left), right)
                return None
            if left.isdigit() and right.isdigit():
                contract, hid = int(left), int(right)
                if contract > 0 and hid > 0:
                    return (contract, hid)
    return None


def normalize_product_map(raw):
    result = {}
    for key, value in (raw or {}).items():
        parsed = parse_product_key(key)
        choice = parse_choice(value)
        if parsed and choice:
            result[parsed] = choice
    return result


def _choice_contract_id(choice):
    if not choice:
        return None
    if isinstance(choice, tuple) and choice:
        return _optional_contract_id(choice[0])
    parsed = parse_choice(choice)
    return parsed[0] if parsed else None


def fallback_choice_allowed(choice, service, contract_types=None):
    """区分なし保存を区分あり行へ流用してよいか。契約区分が食い違うときは使わない。"""
    if not choice or not service:
        return True
    contract_id = _choice_contract_id(choice)
    if not contract_id:
        return True
    if not contract_types:
        return True
    service_type = contract_types.get(int(contract_id))
    if service_type is None:
        return True
    return service_matches(service, service_type)


def lookup_choice(product_map, cid, service, code, *, contract_types=None):
    found = product_map.get((cid, service, code))
    if found is not None:
        return found
    if not service:
        return None
    found = product_map.get((cid, '', code))
    if found is None:
        return None
    if not fallback_choice_allowed(found, service, contract_types):
        return None
    return found


def product_map_key(cid, service, code):
    if service:
        return f'{cid}|{service}|{code}'
    return f'{cid}|{code}'


def parse_product_key_site(key):
    """(customer_id, service_label, old_product_code, site_id or None)。"""
    if isinstance(key, (list, tuple)) and len(key) == 4:
        try:
            return (int(key[0]), str(key[1]), str(key[2]), str(key[3] or ''))
        except (TypeError, ValueError):
            return None
    parsed = parse_product_key(key)
    if not parsed:
        return None
    cid, service, code = parsed
    base, site_id = split_site_token(code)
    return (cid, service, base, site_id)


def parse_size_map_key(key):
    """(customer_id, old_product_code, old_size, site_id or None)。"""
    if isinstance(key, (list, tuple)):
        if len(key) == 3:
            return (int(key[0]), str(key[1]), str(key[2]), None)
        if len(key) == 4:
            return (int(key[0]), str(key[1]), str(key[2]), str(key[3] or ''))
        return None
    if not isinstance(key, str) or key.count('|') < 2:
        return None
    cid_s, code, old = key.split('|', 2)
    try:
        cid = int(cid_s)
    except ValueError:
        return None
    base, site_id = split_site_token(code)
    return (cid, base, old, site_id)


def parse_contract_types(raw, filename=''):
    """KID -> P/R/O。同じKIDで区分が割れる行は、どちらかに決めず未判定にする。"""
    if not raw:
        return None, {}
    blob, _sheet, table = legacy.read_table(
        raw, filename,
        required=CONTRACT_REQUIRED,
        optional=CONTRACT_OPTIONAL,
        preferred_sheet=legacy.CONTRACT_SHEET,
        label='旧契約マスタ',
    )
    found = {}
    for _row_no, cells in table:
        if legacy.is_deleted(cells.get('削除フラグ')):
            continue
        kid = normalize_text(legacy.cell_text(cells.get('KID')))
        code = normalize_text(legacy.cell_text(cells.get('契約区分'))).upper()
        if not kid or code not in legacy.SERVICE_MAP:
            continue
        found.setdefault(kid, set()).add(code)
    types = {kid: next(iter(codes)) for kid, codes in found.items() if len(codes) == 1}
    return blob, types


def kid_service_label(kid_types, kid):
    code = (kid_types or {}).get(kid) or ''
    return CODE_TO_LABEL.get(code, '')


def can_import(user, view_as=None):
    return legacy.can_import(user, view_as)


def normalize_text(value):
    text = unicodedata.normalize('NFKC', str(value if value is not None else ''))
    text = INVISIBLE.sub('', text)
    return text.strip()


def normalize_size(value):
    return ''.join(normalize_text(value).split()).casefold()


def _product_master_index(table):
    names = {}
    deleted = 0
    for _row_no, cells in table:
        if legacy.is_deleted(cells.get('削除フラグ')):
            deleted += 1
            continue
        code = normalize_text(legacy.cell_text(cells.get('商品コード')))
        if not code:
            continue
        names[code] = normalize_text(legacy.cell_text(cells.get('商品名')))
    return dict(names=names, deleted=deleted)


def _parse_product_tsv(raw):
    """商品マスタの TSV。xlsx/CSV は legacy.read_table に任せ、TSV だけここで読む。"""
    blob = _decode_ledger_blob(raw, '商品マスタ')
    text = None
    for enc in ('utf-8-sig', 'cp932', 'shift_jis'):
        try:
            text = blob.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise ValueError('旧商品マスタを読み取れませんでした。文字コード（UTF-8・CP932・Shift_JIS）を確認してください。')
    rows = list(csv.reader(io.StringIO(text.lstrip('\ufeff')), delimiter='\t'))
    if not rows:
        raise ValueError('旧商品マスタのTSVが空です。')
    header = legacy._header_map(rows[0])
    if '商品コード' not in header:
        raise ValueError('「商品コード」の列がある旧商品マスタを選んでください。')
    keys = list(PRODUCT_REQUIRED) + list(PRODUCT_OPTIONAL)
    table = []
    for n, line in enumerate(rows[1:], start=2):
        if not any(str(value).strip() for value in line):
            continue
        table.append((n, legacy._row_cells(line, header, keys)))
    if len(table) > legacy.MAX_ROWS:
        raise ValueError('取り込みは2万行以内のファイルで行ってください。')
    if not table:
        raise ValueError('取り込むデータ行がありません。')
    return blob, table


def parse_product_master(raw, filename=''):
    if not raw:
        return None, {}
    if str(filename or '').lower().endswith('.tsv'):
        blob, table = _parse_product_tsv(raw)
        return blob, _product_master_index(table)
    blob, _sheet, table = legacy.read_table(
        raw, filename,
        required=PRODUCT_REQUIRED,
        optional=PRODUCT_OPTIONAL,
        preferred_sheet=PRODUCT_SHEET,
        label='旧商品マスタ',
        max_bytes=MASTER_FILE_MAX_BYTES,
        size_label='商品マスタ',
    )
    return blob, _product_master_index(table)


def _map_contract_id(row, columns):
    if 'contract_id' not in columns:
        return None
    return _optional_contract_id(row['contract_id'])


def load_product_map(c, customer_id=None):
    columns = {row[1] for row in c.execute('PRAGMA table_info(legacy_idcode_product_map)')}
    custom_col = 'custom_item_key' in columns
    fields = 'customer_id,old_product_code,customer_product_id' + (',custom_item_key' if custom_col else '')
    if 'contract_id' in columns:
        fields += ',contract_id'
    if customer_id is None:
        rows = c.execute(f'SELECT {fields} FROM legacy_idcode_product_map').fetchall()
    else:
        rows = c.execute(
            f'SELECT {fields} FROM legacy_idcode_product_map WHERE customer_id=?',
            (customer_id,),
        ).fetchall()
    result = {}
    for row in rows:
        custom = (row['custom_item_key'] or '') if custom_col else ''
        contract_id = _map_contract_id(row, columns)
        if custom == SKIP_PRODUCT:
            result[(row['customer_id'], row['old_product_code'])] = (None, SKIP_PRODUCT)
            continue
        if rental.is_custom_item_key(custom):
            result[(row['customer_id'], row['old_product_code'])] = (contract_id, custom)
            continue
        hid = int(row['customer_product_id'] or 0)
        if hid > 0:
            result[(row['customer_id'], row['old_product_code'])] = (contract_id, hid)
    return result


def serialize_choice(choice):
    """product_map 応答。契約指定時は '{contract_id}|{token}'、未指定は従来の商品トークン。"""
    if not choice:
        return None
    if is_skip_choice(choice):
        return SKIP_PRODUCT
    if not choice[1]:
        return None
    contract_id, ref = choice
    if contract_id:
        return f'{int(contract_id)}|{ref}'
    return ref


def _split_saved_choice(value):
    if isinstance(value, tuple) and len(value) == 2:
        return _optional_contract_id(value[0]), value[1]
    parsed = parse_choice(value)
    if parsed:
        return parsed
    return None, value


def load_size_map(c):
    rows = c.execute(
        'SELECT customer_id,old_product_code,old_size,size FROM legacy_idcode_size_map'
    ).fetchall()
    return {(r['customer_id'], r['old_product_code'], r['old_size']): r['size'] for r in rows}


def _choice_from_map_row(row, columns):
    custom = (row['custom_item_key'] or '') if 'custom_item_key' in columns else ''
    contract_id = _map_contract_id(row, columns)
    if custom == SKIP_PRODUCT:
        return (None, SKIP_PRODUCT)
    if rental.is_custom_item_key(custom):
        return (contract_id, custom)
    hid = int(row['customer_product_id'] or 0)
    if hid > 0:
        return (contract_id, hid)
    return None


def load_product_site_map(c):
    rental._ensure_idcode_site_map_tables(c)
    columns = {row[1] for row in c.execute('PRAGMA table_info(legacy_idcode_product_site_map)')}
    if not columns:
        return {}
    rows = c.execute(
        'SELECT customer_id,old_product_code,site_id,customer_product_id,custom_item_key,contract_id '
        'FROM legacy_idcode_product_site_map'
    ).fetchall()
    result = {}
    for row in rows:
        choice = _choice_from_map_row(row, columns)
        if choice:
            result[(row['customer_id'], row['old_product_code'], row['site_id'] or '')] = choice
    return result


def load_product_service_map(c, customer_id=None):
    rental._ensure_idcode_service_map_tables(c)
    columns = {row[1] for row in c.execute('PRAGMA table_info(legacy_idcode_product_service_map)')}
    if not columns:
        return {}
    if customer_id is None:
        rows = c.execute(
            'SELECT customer_id,service_label,old_product_code,customer_product_id,custom_item_key,contract_id '
            'FROM legacy_idcode_product_service_map'
        ).fetchall()
    else:
        rows = c.execute(
            'SELECT customer_id,service_label,old_product_code,customer_product_id,custom_item_key,contract_id '
            'FROM legacy_idcode_product_service_map WHERE customer_id=?',
            (customer_id,),
        ).fetchall()
    result = {}
    for row in rows:
        choice = _choice_from_map_row(row, columns)
        if choice:
            result[(row['customer_id'], row['service_label'] or '', row['old_product_code'])] = choice
    return result


def load_product_site_service_map(c):
    rental._ensure_idcode_service_map_tables(c)
    columns = {row[1] for row in c.execute('PRAGMA table_info(legacy_idcode_product_site_service_map)')}
    if not columns:
        return {}
    rows = c.execute(
        'SELECT customer_id,service_label,old_product_code,site_id,customer_product_id,custom_item_key,contract_id '
        'FROM legacy_idcode_product_site_service_map'
    ).fetchall()
    result = {}
    for row in rows:
        choice = _choice_from_map_row(row, columns)
        if choice:
            result[(
                row['customer_id'], row['service_label'] or '',
                row['old_product_code'], row['site_id'] or '',
            )] = choice
    return result


def load_size_site_map(c):
    rental._ensure_idcode_site_map_tables(c)
    rows = c.execute(
        'SELECT customer_id,old_product_code,site_id,old_size,size FROM legacy_idcode_size_site_map'
    ).fetchall()
    return {
        (r['customer_id'], r['old_product_code'], r['site_id'] or '', r['old_size']): r['size']
        for r in rows
    }


def load_saved_site_split_pairs(c):
    rental._ensure_idcode_site_map_tables(c)
    pairs = set()
    for row in c.execute(
        'SELECT DISTINCT customer_id, old_product_code FROM legacy_idcode_product_site_map'
    ):
        pairs.add((int(row[0]), row[1]))
    for row in c.execute(
        'SELECT DISTINCT customer_id, old_product_code FROM legacy_idcode_size_site_map'
    ):
        pairs.add((int(row[0]), row[1]))
    return pairs


def load_saved_site_split_service_pairs(c):
    rental._ensure_idcode_service_map_tables(c)
    pairs = set()
    columns = {row[1] for row in c.execute('PRAGMA table_info(legacy_idcode_product_site_service_map)')}
    if not columns:
        return pairs
    for row in c.execute(
        'SELECT DISTINCT customer_id, service_label, old_product_code '
        'FROM legacy_idcode_product_site_service_map'
    ):
        pairs.add((int(row[0]), row[1] or '', row[2]))
    return pairs


def load_saved_site_split_service_state(c):
    """区分付きの拠点別分割状態。(customer_id, service_label, old_product_code)。"""
    rental._ensure_idcode_service_map_tables(c)
    pairs = set()
    columns = {row[1] for row in c.execute('PRAGMA table_info(legacy_idcode_site_split_service)')}
    if not columns:
        return pairs
    for row in c.execute(
        'SELECT customer_id, service_label, old_product_code FROM legacy_idcode_site_split_service'
    ):
        pairs.add((int(row[0]), row[1] or '', row[2]))
    return pairs


def _codes_with_service_site_maps(service_pairs):
    return {(cid, code) for cid, _service, code in service_pairs}


def _saved_site_split_for_service(
    cid, service, code, *,
    service_state, service_state_codes,
    product_service_pairs, product_service_codes,
    unlabeled_pairs,
):
    """初回プレビューで、この区分を拠点別に分けるか。区分付き状態を優先する。"""
    triple = (cid, service, code)
    pair = (cid, code)
    if triple in service_state:
        return True
    if pair in service_state_codes:
        return False
    if triple in product_service_pairs:
        return True
    if pair in product_service_codes:
        return False
    return pair in unlabeled_pairs


def _split_kept_for_triple(cid, service, code, keep_triples):
    return (cid, service, code) in keep_triples or (cid, '', code) in keep_triples


def _normalize_ignored_kid(kid):
    text = normalize_text(kid)
    if not text:
        raise ValueError('KIDを確認してください。')
    return text


def list_ignored_kids(path):
    with rental.connection(path) as c:
        rental._ensure_idcode_ignored_kids_table(c)
        rows = c.execute('SELECT kid FROM legacy_idcode_ignored_kids ORDER BY kid').fetchall()
        c.commit()
    return [row[0] for row in rows]


def add_ignored_kid(path, kid):
    kid = _normalize_ignored_kid(kid)
    now = datetime.now().isoformat(timespec='seconds')
    with rental.connection(path) as c:
        rental._ensure_idcode_ignored_kids_table(c)
        c.execute(
            'INSERT OR IGNORE INTO legacy_idcode_ignored_kids(kid, created_at) VALUES(?,?)',
            (kid, now),
        )
        c.commit()
    return list_ignored_kids(path)


def add_ignored_kids(path, kids):
    if not isinstance(kids, (list, tuple)):
        raise ValueError('KIDを確認してください。')
    unique = []
    seen = set()
    for kid in kids:
        text = normalize_text(kid)
        if not text or text in seen:
            continue
        seen.add(text)
        unique.append(text)
    if unique:
        now = datetime.now().isoformat(timespec='seconds')
        with rental.connection(path) as c:
            rental._ensure_idcode_ignored_kids_table(c)
            c.executemany(
                'INSERT OR IGNORE INTO legacy_idcode_ignored_kids(kid, created_at) VALUES(?,?)',
                [(kid, now) for kid in unique],
            )
            c.commit()
    return list_ignored_kids(path)


def remove_ignored_kid(path, kid):
    kid = _normalize_ignored_kid(kid)
    with rental.connection(path) as c:
        rental._ensure_idcode_ignored_kids_table(c)
        c.execute('DELETE FROM legacy_idcode_ignored_kids WHERE kid=?', (kid,))
        c.commit()
    return list_ignored_kids(path)


def load_ignored_kids(c):
    rental._ensure_idcode_ignored_kids_table(c)
    return {row[0] for row in c.execute('SELECT kid FROM legacy_idcode_ignored_kids')}


def normalize_inseam_overrides(raw):
    if raw in (None, ''):
        return {}
    if not isinstance(raw, dict):
        raise ValueError('総丈の修正内容を確認してください。')
    result = {}
    for key, item in raw.items():
        master = normalize_text(key)
        if not master or not isinstance(item, dict):
            continue
        target = item.get('target')
        if target not in ('inseam', 'notes'):
            continue
        value = item.get('value')
        if value is None:
            text = ''
        elif isinstance(value, bool) or not isinstance(value, (str, int, float)):
            continue
        else:
            text = str(value)
        result[master] = {'target': target, 'value': text}
    return result


def _normalize_product_save_key(key):
    if isinstance(key, (list, tuple)):
        if len(key) == 2:
            return (int(key[0]), '', str(key[1]))
        if len(key) >= 3:
            return (int(key[0]), str(key[1] or ''), str(key[2]))
    return None


def _normalize_site_save_key(key):
    if isinstance(key, (list, tuple)):
        if len(key) == 3:
            return (int(key[0]), '', str(key[1]), str(key[2] or ''))
        if len(key) >= 4:
            return (int(key[0]), str(key[1] or ''), str(key[2]), str(key[3] or ''))
    return None


def _save_product_choice_row(c, table, cid, code, raw, now, *, service=None, site_id=None):
    contract_id, hid = _split_saved_choice(raw)
    if hid is None:
        return
    skip = is_skip_choice(raw) or is_skip_choice(hid)
    custom = hid if rental.is_custom_item_key(hid) else ''
    number = 0
    if not skip and not custom:
        try:
            number = int(hid)
        except (TypeError, ValueError):
            return
        if number <= 0:
            return
    stored_custom = SKIP_PRODUCT if skip else custom
    stored_contract = None if skip else contract_id
    stored_hid = 0 if skip or custom else number
    if site_id is None and service:
        c.execute(
            f'INSERT INTO {table}('
            'customer_id,service_label,old_product_code,customer_product_id,custom_item_key,contract_id,updated_at) '
            'VALUES(?,?,?,?,?,?,?) '
            'ON CONFLICT(customer_id, service_label, old_product_code) DO UPDATE SET '
            'customer_product_id=excluded.customer_product_id,custom_item_key=excluded.custom_item_key,'
            'contract_id=excluded.contract_id,updated_at=excluded.updated_at',
            (cid, service, code, stored_hid, stored_custom, stored_contract, now),
        )
        return
    if site_id is not None and service:
        c.execute(
            f'INSERT INTO {table}('
            'customer_id,service_label,old_product_code,site_id,customer_product_id,custom_item_key,contract_id,updated_at) '
            'VALUES(?,?,?,?,?,?,?,?) '
            'ON CONFLICT(customer_id, service_label, old_product_code, site_id) DO UPDATE SET '
            'customer_product_id=excluded.customer_product_id,custom_item_key=excluded.custom_item_key,'
            'contract_id=excluded.contract_id,updated_at=excluded.updated_at',
            (cid, service, code, str(site_id or ''), stored_hid, stored_custom, stored_contract, now),
        )
        return
    if site_id is not None:
        c.execute(
            'INSERT INTO legacy_idcode_product_site_map('
            'customer_id,old_product_code,site_id,customer_product_id,custom_item_key,contract_id,updated_at) '
            'VALUES(?,?,?,?,?,?,?) '
            'ON CONFLICT(customer_id, old_product_code, site_id) DO UPDATE SET '
            'customer_product_id=excluded.customer_product_id,custom_item_key=excluded.custom_item_key,'
            'contract_id=excluded.contract_id,updated_at=excluded.updated_at',
            (cid, code, str(site_id or ''), stored_hid, stored_custom, stored_contract, now),
        )


def _save_product_site_choice(c, cid, code, site_id, raw, now, service=''):
    if service:
        rental._ensure_idcode_service_map_tables(c)
        _save_product_choice_row(
            c, 'legacy_idcode_product_site_service_map', cid, code, raw, now,
            service=service, site_id=site_id,
        )
        return
    contract_id, hid = _split_saved_choice(raw)
    if hid is None:
        return
    site_id = str(site_id or '')
    if is_skip_choice(raw) or is_skip_choice(hid):
        c.execute(
            'INSERT INTO legacy_idcode_product_site_map('
            'customer_id,old_product_code,site_id,customer_product_id,custom_item_key,contract_id,updated_at) '
            'VALUES(?,?,?,?,?,?,?) '
            'ON CONFLICT(customer_id, old_product_code, site_id) DO UPDATE SET '
            'customer_product_id=excluded.customer_product_id,custom_item_key=excluded.custom_item_key,'
            'contract_id=excluded.contract_id,updated_at=excluded.updated_at',
            (cid, code, site_id, 0, SKIP_PRODUCT, None, now),
        )
        return
    if rental.is_custom_item_key(hid):
        c.execute(
            'INSERT INTO legacy_idcode_product_site_map('
            'customer_id,old_product_code,site_id,customer_product_id,custom_item_key,contract_id,updated_at) '
            'VALUES(?,?,?,?,?,?,?) '
            'ON CONFLICT(customer_id, old_product_code, site_id) DO UPDATE SET '
            'customer_product_id=excluded.customer_product_id,custom_item_key=excluded.custom_item_key,'
            'contract_id=excluded.contract_id,updated_at=excluded.updated_at',
            (cid, code, site_id, 0, hid, contract_id, now),
        )
        return
    try:
        number = int(hid)
    except (TypeError, ValueError):
        return
    if number <= 0:
        return
    c.execute(
        'INSERT INTO legacy_idcode_product_site_map('
        'customer_id,old_product_code,site_id,customer_product_id,custom_item_key,contract_id,updated_at) '
        'VALUES(?,?,?,?,?,?,?) '
        'ON CONFLICT(customer_id, old_product_code, site_id) DO UPDATE SET '
        'customer_product_id=excluded.customer_product_id,custom_item_key=excluded.custom_item_key,'
        'contract_id=excluded.contract_id,updated_at=excluded.updated_at',
        (cid, code, site_id, number, '', contract_id, now),
    )


def product_pairs_from_plan(plan):
    """今回のファイルに登場する (customer_id, service_label, old_product_code)。"""
    pairs = set()
    for group in (plan or {}).get('product_groups') or []:
        try:
            cid = int(group.get('customer_id'))
        except (TypeError, ValueError):
            continue
        code = str(group.get('old_product_code') or '')
        if code:
            pairs.add((cid, str(group.get('service_label') or ''), code))
    return pairs


def _file_pair_triples(file_pairs):
    triples = set()
    codes = set()
    for item in file_pairs or ():
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        if len(item) == 2:
            cid, code = int(item[0]), str(item[1])
            triples.add((cid, '', code))
            codes.add((cid, code))
            continue
        cid, service, code = int(item[0]), str(item[1] or ''), str(item[2])
        triples.add((cid, service, code))
        codes.add((cid, code))
    return triples, codes


def _keep_split_triples(split_site_keys):
    keep = set()
    for key in split_site_keys or []:
        parsed = parse_product_key_site(key)
        if parsed:
            keep.add((parsed[0], parsed[1], parsed[2]))
            continue
        text = str(key or '')
        if '|' not in text:
            continue
        cid_s, rest = text.split('|', 1)
        try:
            cid = int(cid_s)
        except ValueError:
            continue
        if '|' in rest:
            service, code = rest.split('|', 1)
            code, _site = split_site_token(code)
            keep.add((cid, service, code))
        else:
            keep.add((cid, '', rest))
    return keep


def save_maps(
    c, product_map, size_map, *,
    site_product_map=None, site_size_map=None,
    split_site_keys=None, split_site_keys_specified=False,
    file_pairs=None,
):
    now = datetime.now().isoformat(timespec='seconds')
    rental._ensure_idcode_site_map_tables(c)
    rental._ensure_idcode_service_map_tables(c)
    columns = {row[1] for row in c.execute('PRAGMA table_info(legacy_idcode_product_map)')}
    has_custom = 'custom_item_key' in columns
    has_contract = 'contract_id' in columns
    unlabeled_products = {}
    labeled_products = {}
    for key, raw in (product_map or {}).items():
        parsed = _normalize_product_save_key(key)
        if not parsed:
            continue
        cid, service, code = parsed
        if service:
            labeled_products[(cid, service, code)] = raw
        else:
            unlabeled_products[(cid, code)] = raw
    for (cid, service, code), raw in labeled_products.items():
        _save_product_choice_row(
            c, 'legacy_idcode_product_service_map', cid, code, raw, now, service=service,
        )
    for (cid, code), raw in unlabeled_products.items():
        contract_id, hid = _split_saved_choice(raw)
        if hid is None:
            continue
        if is_skip_choice(raw) or is_skip_choice(hid):
            if not has_custom:
                continue
            if has_contract:
                c.execute(
                    'INSERT INTO legacy_idcode_product_map(customer_id,old_product_code,customer_product_id,custom_item_key,contract_id,updated_at) VALUES(?,?,?,?,?,?) '
                    'ON CONFLICT(customer_id,old_product_code) DO UPDATE SET customer_product_id=excluded.customer_product_id,custom_item_key=excluded.custom_item_key,contract_id=excluded.contract_id,updated_at=excluded.updated_at',
                    (cid, code, 0, SKIP_PRODUCT, None, now),
                )
            else:
                c.execute(
                    'INSERT INTO legacy_idcode_product_map(customer_id,old_product_code,customer_product_id,custom_item_key,updated_at) VALUES(?,?,?,?,?) '
                    'ON CONFLICT(customer_id,old_product_code) DO UPDATE SET customer_product_id=excluded.customer_product_id,custom_item_key=excluded.custom_item_key,updated_at=excluded.updated_at',
                    (cid, code, 0, SKIP_PRODUCT, now),
                )
            continue
        stored_contract = contract_id if has_contract else None
        if rental.is_custom_item_key(hid):
            if not has_custom:
                continue
            if has_contract:
                c.execute(
                    'INSERT INTO legacy_idcode_product_map(customer_id,old_product_code,customer_product_id,custom_item_key,contract_id,updated_at) VALUES(?,?,?,?,?,?) '
                    'ON CONFLICT(customer_id,old_product_code) DO UPDATE SET customer_product_id=excluded.customer_product_id,custom_item_key=excluded.custom_item_key,contract_id=excluded.contract_id,updated_at=excluded.updated_at',
                    (cid, code, 0, hid, stored_contract, now),
                )
            else:
                c.execute(
                    'INSERT INTO legacy_idcode_product_map(customer_id,old_product_code,customer_product_id,custom_item_key,updated_at) VALUES(?,?,?,?,?) '
                    'ON CONFLICT(customer_id,old_product_code) DO UPDATE SET customer_product_id=excluded.customer_product_id,custom_item_key=excluded.custom_item_key,updated_at=excluded.updated_at',
                    (cid, code, 0, hid, now),
                )
            continue
        try:
            number = int(hid)
        except (TypeError, ValueError):
            continue
        if number <= 0:
            continue
        if has_custom and has_contract:
            c.execute(
                'INSERT INTO legacy_idcode_product_map(customer_id,old_product_code,customer_product_id,custom_item_key,contract_id,updated_at) VALUES(?,?,?,?,?,?) '
                'ON CONFLICT(customer_id,old_product_code) DO UPDATE SET customer_product_id=excluded.customer_product_id,custom_item_key=excluded.custom_item_key,contract_id=excluded.contract_id,updated_at=excluded.updated_at',
                (cid, code, number, '', stored_contract, now),
            )
        elif has_custom:
            c.execute(
                'INSERT INTO legacy_idcode_product_map(customer_id,old_product_code,customer_product_id,custom_item_key,updated_at) VALUES(?,?,?,?,?) '
                'ON CONFLICT(customer_id,old_product_code) DO UPDATE SET customer_product_id=excluded.customer_product_id,custom_item_key=excluded.custom_item_key,updated_at=excluded.updated_at',
                (cid, code, number, '', now),
            )
        else:
            c.execute(
                'INSERT INTO legacy_idcode_product_map(customer_id,old_product_code,customer_product_id,updated_at) VALUES(?,?,?,?) '
                'ON CONFLICT(customer_id,old_product_code) DO UPDATE SET customer_product_id=excluded.customer_product_id,updated_at=excluded.updated_at',
                (cid, code, number, now),
            )
    for (cid, code, old_size), size in size_map.items():
        if not size:
            continue
        c.execute(
            'INSERT INTO legacy_idcode_size_map(customer_id,old_product_code,old_size,size,updated_at) VALUES(?,?,?,?,?) '
            'ON CONFLICT(customer_id,old_product_code,old_size) DO UPDATE SET size=excluded.size,updated_at=excluded.updated_at',
            (cid, code, old_size, size, now),
        )
    for key, raw in (site_product_map or {}).items():
        parsed = _normalize_site_save_key(key)
        if not parsed:
            continue
        cid, service, code, site_id = parsed
        _save_product_site_choice(c, cid, code, site_id, raw, now, service=service)
    for (cid, code, site_id, old_size), size in (site_size_map or {}).items():
        if not size:
            continue
        c.execute(
            'INSERT INTO legacy_idcode_size_site_map('
            'customer_id,old_product_code,site_id,old_size,size,updated_at) VALUES(?,?,?,?,?,?) '
            'ON CONFLICT(customer_id, old_product_code, site_id, old_size) DO UPDATE SET '
            'size=excluded.size,updated_at=excluded.updated_at',
            (cid, code, str(site_id or ''), old_size, size, now),
        )
    if split_site_keys_specified:
        keep_triples = _keep_split_triples(split_site_keys)
        current_triples, current_codes = _file_pair_triples(file_pairs)
        for cid, service, code in current_triples:
            if _split_kept_for_triple(cid, service, code, keep_triples):
                c.execute(
                    'INSERT INTO legacy_idcode_site_split_service('
                    'customer_id,service_label,old_product_code,updated_at) VALUES(?,?,?,?) '
                    'ON CONFLICT(customer_id, service_label, old_product_code) DO UPDATE SET '
                    'updated_at=excluded.updated_at',
                    (cid, service, code, now),
                )
            else:
                c.execute(
                    'DELETE FROM legacy_idcode_site_split_service '
                    'WHERE customer_id=? AND service_label=? AND old_product_code=?',
                    (cid, service, code),
                )
        saved_service_pairs = load_saved_site_split_service_pairs(c)
        for cid, service, code in saved_service_pairs:
            if (cid, service, code) not in current_triples:
                continue
            if (cid, service, code) in keep_triples:
                continue
            c.execute(
                'DELETE FROM legacy_idcode_product_site_service_map '
                'WHERE customer_id=? AND service_label=? AND old_product_code=?',
                (cid, service, code),
            )
        saved_pairs = load_saved_site_split_pairs(c)
        remaining_service_pairs = load_saved_site_split_service_pairs(c)
        remaining_service_codes = _codes_with_service_site_maps(remaining_service_pairs)
        keep_codes = {(cid, code) for cid, _service, code in keep_triples}
        for cid, code in saved_pairs:
            if (cid, code) not in current_codes:
                continue
            unlabeled_kept = (cid, '', code) in keep_triples
            labeled_kept = (cid, code) in keep_codes and any(
                service for svc_cid, service, svc_code in keep_triples
                if svc_cid == cid and svc_code == code
            )
            if unlabeled_kept or labeled_kept or (cid, code) in remaining_service_codes:
                continue
            c.execute(
                'DELETE FROM legacy_idcode_product_site_map WHERE customer_id=? AND old_product_code=?',
                (cid, code),
            )
        for cid, code in current_codes:
            if (cid, code) in keep_codes:
                continue
            c.execute(
                'DELETE FROM legacy_idcode_size_site_map WHERE customer_id=? AND old_product_code=?',
                (cid, code),
            )


def _shared_display_name(data, handle):
    if not handle:
        return ''
    return customer_product_display.lookup(
        data.get('customerProductDisplay'), handle.get('customer_id'), handle.get('id'),
    )


def _contract_display_fallback(data, handle):
    if not handle:
        return ''
    return customer_product_display.lookup(
        data.get('customerProductDisplayFallback'), handle.get('customer_id'), handle.get('id'),
    )


def resolved_handle_name(data, handle, product=None):
    """共通表示名 → 契約別表示名 → WEB表示名 → 在庫商品名。"""
    if product is None and handle:
        product = next((x for x in data.get('products') or [] if x['id'] == handle.get('product_id')), None)
    web = ''
    if handle:
        web = (data.get('productDisplay') or {}).get(str(handle.get('product_id')), {}).get('display_name') or ''
    elif product:
        web = (data.get('productDisplay') or {}).get(str(product.get('id')), {}).get('display_name') or ''
    return customer_product_display.resolve_name(
        _shared_display_name(data, handle),
        _contract_display_fallback(data, handle),
        web,
        (product or {}).get('name') or '',
    )


def customer_product_label(data, hid):
    h = next((x for x in data['handles'] if x['id'] == hid), None)
    p = next((x for x in data['products'] if h and x['id'] == h['product_id']), None)
    if not p:
        return '商品 #' + str(hid)
    name = resolved_handle_name(data, h, p)
    return (p.get('code') or '') + ' / ' + name


def import_product_label(data, product_names, old_product, hid, custom_name=''):
    """旧商品コード（と旧商品名）と、対応付けた在庫商品またはCL品目を1つの表示にする。"""
    old_name = (product_names or {}).get(old_product) or '' if old_product else ''
    old = ' '.join(part for part in (old_product, old_name) if part)
    if rental.is_custom_item_key(hid):
        selected = (custom_name or '').strip() or hid
    else:
        selected = customer_product_label(data, hid) if isinstance(hid, int) and hid > 0 else ''
    if old and selected:
        return old + ' → ' + selected
    return old or selected


ERROR_DETAIL_FIELDS = (
    'barcode', 'kid', 'customer_name', 'wearer_name', 'employee_code',
    'service_label', 'old_product_code', 'old_product_name', 'old_size',
    'inseam',
)


def error_detail_fields(*, master='', kid='', wearer=None, customer_names=None,
                        kid_types=None, product_names=None, old_product='', old_size='',
                        inseam=''):
    """エラー行に載せる識別情報。取れない項目は空文字。"""
    wearer = wearer or {}
    cid = wearer.get('customer_id')
    names = customer_names or {}
    products = product_names or {}
    customer_name = ''
    if cid is not None:
        customer_name = names.get(cid, '') or ''
    return dict(
        barcode=master or '',
        kid=kid or '',
        customer_name=customer_name,
        wearer_name=wearer.get('name') or '',
        employee_code=wearer.get('employee_code') or '',
        service_label=kid_service_label(kid_types, kid) if kid else '',
        old_product_code=old_product or '',
        old_product_name=(products.get(old_product) or '') if old_product else '',
        old_size=old_size or '',
        inseam='' if inseam is None else str(inseam).strip(),
    )


def error_item(row_no, reason, *, extra=None, **detail):
    item = dict(row=row_no, reason=reason, **error_detail_fields(**detail))
    if extra:
        item.update(extra)
    return item


def error_summary_line(item):
    line = dict(row=item.get('row'), reason=item.get('reason') or '')
    for field in ERROR_DETAIL_FIELDS:
        line[field] = item.get(field) or ''
    return line


def summarize_errors(errors):
    """切り詰め前の全エラーを、原因と直す対象が分かる単位で件数降順に集計する。"""
    buckets = {}
    for item in errors:
        reason = item['reason']
        if reason in CONTRACT_MISS_REASONS:
            customer_name = item.get('customer_name') or ''
            contract_names = tuple(item.get('contract_names') or ())
            product_label = item.get('product_label') or ''
        else:
            customer_name = ''
            contract_names = tuple()
            product_label = ''
        key = (reason, customer_name, contract_names, product_label)
        bucket = buckets.get(key)
        if bucket is None:
            bucket = dict(count=0, lines=[])
            buckets[key] = bucket
        bucket['count'] += 1
        if len(bucket['lines']) < ERROR_DETAIL_LIMIT:
            bucket['lines'].append(error_summary_line(item))
    summary = [
        dict(
            reason=reason,
            customer_name=customer_name,
            contract_names=list(contract_names),
            product_label=product_label,
            count=bucket['count'],
            lines=bucket['lines'],
        )
        for (reason, customer_name, contract_names, product_label), bucket in buckets.items()
    ]
    summary.sort(key=lambda item: (
        -item['count'],
        item['reason'],
        item['customer_name'],
        item['product_label'],
        '、'.join(item['contract_names']),
    ))
    return summary


def clip_size(value):
    return normalize_text(value)[:40]


def old_size_matches_stock(product, old_size):
    """True when the old size normalizes to one of the product stock sizes."""
    old_n = normalize_size(old_size)
    if not product or not old_n:
        return False
    return any(normalize_size(size) == old_n for size in (product.get('sizes') or []))


def resolve_size(product, old_size, size_map_entry):
    """Return selected token: stock size, KEEP_OLD_SIZE, or ''.

    明示的な在庫サイズ割り当ては維持する。KEEP_OLD_SIZE や現在の商品に無いサイズが
    size_map に残っていても、旧サイズが在庫サイズに一致すればそちらを返す。
    元サイズが空のときは初回自動判定では未選択のままにし、KEEP_OLD_SIZE が
    明示されたときだけ旧サイズのままを返す。
    """
    sizes = list((product or {}).get('sizes') or [])
    if size_map_entry and size_map_entry != KEEP_OLD_SIZE and size_map_entry in sizes:
        return size_map_entry
    old_n = normalize_size(old_size)
    if old_n:
        for size in sizes:
            if normalize_size(size) == old_n:
                return size
    if size_map_entry == KEEP_OLD_SIZE:
        return KEEP_OLD_SIZE
    return KEEP_OLD_SIZE if clip_size(old_size) else ''


def unit_size_from_choice(old_size, choice):
    if choice == KEEP_OLD_SIZE:
        return clip_size(old_size)
    return clip_size(choice) if choice else ''


def _wearer_site_name(data, org, wearer):
    site_id = str((wearer or {}).get('site_id') or '').strip()
    if not site_id:
        return ''
    for site in (data or {}).get('sites') or []:
        if str(site.get('id') or '') == site_id:
            return str(site.get('name') or '')
    if org:
        for node in org.get('nodes') or []:
            if str(node.get('id') or '') == site_id:
                return str(node.get('name') or '')
    return ''


def save_skipped_records(c, records):
    rental._ensure_idcode_skipped_table(c)
    now = datetime.now().isoformat(timespec='seconds')
    for rec in records or []:
        barcode = str(rec.get('barcode') or '').strip()
        if not barcode:
            continue
        c.execute(
            'INSERT INTO legacy_idcode_skipped_records('
            'customer_id,wearer_id,wearer_name,employee_code,site_name,kid,service_label,'
            'barcode,old_product_code,old_product_name,old_size,imported_at) '
            'VALUES(?,?,?,?,?,?,?,?,?,?,?,?) '
            'ON CONFLICT(customer_id, barcode) DO UPDATE SET '
            'wearer_id=excluded.wearer_id,wearer_name=excluded.wearer_name,'
            'employee_code=excluded.employee_code,site_name=excluded.site_name,'
            'kid=excluded.kid,service_label=excluded.service_label,'
            'old_product_code=excluded.old_product_code,old_product_name=excluded.old_product_name,'
            'old_size=excluded.old_size,imported_at=excluded.imported_at',
            (
                int(rec['customer_id']),
                rec.get('wearer_id'),
                rec.get('wearer_name') or '',
                rec.get('employee_code') or '',
                rec.get('site_name') or '',
                rec.get('kid') or '',
                rec.get('service_label') or '',
                barcode,
                rec.get('old_product_code') or '',
                rec.get('old_product_name') or '',
                rec.get('old_size') or '',
                now,
            ),
        )


def _wearers_by_kid(c):
    columns = 'id,customer_id,external_key,status,site_id,department,name,employee_code'
    found = {}
    for row in c.execute(
        f"SELECT {columns} FROM wearers WHERE IFNULL(external_key,'')!=''"
    ):
        found[row['external_key']] = dict(row)
    for kid, wearer_id in c.execute(
        "SELECT kid,wearer_id FROM wearer_legacy WHERE kid IS NOT NULL AND kid!=''"
    ):
        key = KID_PREFIX + kid
        if key in found:
            continue
        row = c.execute(
            f'SELECT {columns} FROM wearers WHERE id=?',
            (wearer_id,),
        ).fetchone()
        if row:
            found[key] = dict(row)
    return found


def _clean_choice(value):
    return str(value or '').strip()


def _choice_fields(data, handle):
    """品番・商品名・色・加工。色は products.color、加工は customer_products.embroidery。空は空文字。"""
    product = None
    if handle:
        product = next((x for x in data['products'] if x['id'] == handle['product_id']), None)
    name = resolved_handle_name(data, handle, product) if (handle or product) else ''
    if handle and not name:
        name = '商品 #' + str(handle['id'])
    return dict(
        code=_clean_choice((product or {}).get('code')),
        name=_clean_choice(name),
        color=_clean_choice((product or {}).get('color')),
        embroidery=_clean_choice((handle or {}).get('embroidery')),
        product=product,
    )


def _choice_product_text(fields):
    return ' ／ '.join(
        part for part in (fields['code'], fields['name'], fields['color'], fields['embroidery']) if part
    )


def _product_choice_text(data, hid):
    handle = next((x for x in data['handles'] if x['id'] == hid), None)
    fields = _choice_fields(data, handle)
    if handle and not fields['name']:
        fields['name'] = '商品 #' + str(hid)
    return _choice_product_text(fields) or ('商品 #' + str(hid))


def load_contract_choices(c, data):
    """有効契約の顧客商品を、拠点・契約が違っても1件にまとめる。"""
    rows = c.execute(
        'SELECT cl.customer_product_id, ct.customer_id, ct.service_type FROM contract_lines cl '
        'JOIN contracts ct ON ct.id=cl.contract_id WHERE ct.active=1'
    ).fetchall()
    labels_of = {}
    for row in rows:
        hid = int(row['customer_product_id'])
        key = (int(row['customer_id']), hid)
        label = service_label_of(row['service_type'])
        bucket = labels_of.setdefault(key, set())
        if label:
            bucket.add(label)
    choices = []
    for (customer_id, hid), labels in labels_of.items():
        handle = next(
            (x for x in data['handles'] if x['id'] == hid and x['customer_id'] == customer_id),
            None,
        )
        if not handle:
            continue
        fields = _choice_fields(data, handle)
        service_types = [label for label in SERVICE_TYPE_ORDER if label in labels]
        text = _choice_product_text(fields) or ('商品 #' + str(hid))
        search = ' '.join(
            part for part in (fields['code'], fields['name'], fields['color'], fields['embroidery']) if part
        )
        choices.append(dict(
            id=hid,
            customer_id=customer_id,
            customer_product_id=hid,
            product_id=handle['product_id'],
            service_types=service_types,
            label=text,
            code=fields['code'],
            name=fields['name'],
            color=fields['color'],
            embroidery=fields['embroidery'],
            search=search,
            sizes=list((fields['product'] or {}).get('sizes') or []),
            is_custom=False,
            custom_item_key='',
            display_name='',
        ))
    custom_rows = c.execute(
        'SELECT ccl.item_key, ccl.display_name, ct.customer_id, ct.service_type '
        'FROM contract_custom_lines ccl JOIN contracts ct ON ct.id=ccl.contract_id WHERE ct.active=1'
    ).fetchall()
    custom_labels = {}
    custom_names = {}
    for row in custom_rows:
        item_key = row['item_key']
        if not rental.is_custom_item_key(item_key):
            continue
        key = (int(row['customer_id']), item_key)
        label = service_label_of(row['service_type'])
        bucket = custom_labels.setdefault(key, set())
        if label:
            bucket.add(label)
        custom_names.setdefault(key, row['display_name'])
    for (customer_id, item_key), labels in custom_labels.items():
        display_name = custom_names.get((customer_id, item_key)) or ''
        service_types = [label for label in SERVICE_TYPE_ORDER if label in labels]
        choices.append(dict(
            id=item_key,
            customer_id=customer_id,
            customer_product_id=0,
            product_id=0,
            service_types=service_types,
            label=display_name,
            code='',
            name=display_name,
            color='',
            embroidery='',
            search=display_name,
            sizes=[],
            is_custom=True,
            custom_item_key=item_key,
            display_name=display_name,
        ))
    choices.sort(key=lambda h: (
        1 if h.get('is_custom') else 0,
        h['code'], h['name'], h['color'], h['embroidery'],
        h.get('custom_item_key') or '',
        int(h['customer_product_id'] or 0),
    ))
    return choices


def _common_contract_prices(data):
    """顧客・契約管理の uniforms[].cleaning_fee を source_ref ごとに拾う。無いときは空。"""
    prices = {}
    for entry in data.get('common_contracts') or []:
        if not isinstance(entry, dict):
            continue
        ref = str(entry.get('ref') or entry.get('source_ref') or '').strip()
        if not ref:
            continue
        bucket = prices.setdefault(ref, {})
        contract = entry.get('contract') if isinstance(entry.get('contract'), dict) else {}
        for uniform in contract.get('uniforms') or []:
            if not isinstance(uniform, dict) or 'cleaning_fee' not in uniform:
                continue
            fee = uniform.get('cleaning_fee')
            if isinstance(fee, bool) or not isinstance(fee, int):
                continue
            hid = uniform.get('customer_product_id')
            if hid not in (None, ''):
                try:
                    bucket[int(hid)] = fee
                except (TypeError, ValueError):
                    pass
                continue
            name = str(uniform.get('display_name') or '').strip()
            key = rental.custom_item_key(name) if name else ''
            if key:
                bucket[key] = fee
    return prices


def _choice_sort_key(item):
    return (
        1 if item.get('is_custom') else 0,
        item.get('code') or '',
        item.get('name') or '',
        item.get('color') or '',
        item.get('embroidery') or '',
        item.get('custom_item_key') or '',
        int(item.get('customer_product_id') or 0),
    )


def _master_source_ref(entry):
    return str((entry or {}).get('source_ref') or (entry or {}).get('ref') or '').strip()


def _company_contract_display_name(entry):
    """会社共通契約の表示名。拠点名プレフィックスは付けない。"""
    department = str((entry or {}).get('department') or '').strip()
    contract = (entry or {}).get('contract') if isinstance((entry or {}).get('contract'), dict) else {}
    name = str(contract.get('name') or '').strip()
    if department and name:
        return department + ' / ' + name
    return name or department


def _has_contract_masters(data):
    masters = data.get('contract_masters') if isinstance(data, dict) else None
    return bool(masters)


def _scope_key(value):
    return unicodedata.normalize('NFKC', str(value or '')).strip().casefold()


def _site_id_for_name(data, site_name):
    wanted = str(site_name or '').strip()
    if not wanted:
        return ''
    for site in (data or {}).get('sites') or []:
        if str(site.get('name') or '').strip() == wanted:
            return str(site.get('id') or '').strip()
    return ''


def _scope_meta_by_ref(data):
    """source_ref ごとの部署・拠点・契約本体名。会社共通の拠点コピーも含める。"""
    found = {}
    departments = set()
    sites = set()
    for site in (data or {}).get('sites') or []:
        name = str((site or {}).get('name') or '').strip()
        if name:
            sites.add(name)

    def remember(ref, department, site_id, site_name, body_name):
        ref = str(ref or '').strip()
        if not ref:
            return
        department = str(department or '').strip()
        site_id = str(site_id or '').strip()
        site_name = str(site_name or '').strip()
        body_name = str(body_name or '').strip()
        found[ref] = dict(
            department=department,
            site_id=site_id,
            site_name=site_name,
            body_name=body_name,
        )
        if department:
            departments.add(department)
        if site_name:
            sites.add(site_name)

    for entry in (data or {}).get('contract_masters') or []:
        if not isinstance(entry, dict):
            continue
        source_ref = _master_source_ref(entry)
        contract = entry.get('contract') if isinstance(entry.get('contract'), dict) else {}
        body_name = str(contract.get('name') or '').strip()
        department = str(entry.get('department') or '').strip()
        site_id = str(entry.get('node_id') or '').strip()
        site_name = str(entry.get('scope_name') or '').strip() if site_id else ''
        remember(source_ref, department, site_id, site_name, body_name)
        if entry.get('origin') != 'company':
            continue
        company_ref = source_ref
        if not company_ref:
            continue
        for item in entry.get('applies') or []:
            if not isinstance(item, dict):
                continue
            node_id = str(item.get('node_id') or '').strip()
            if not node_id:
                continue
            remember(
                'scope:' + node_id + ':' + company_ref,
                department,
                node_id,
                item.get('name') or '',
                body_name,
            )

    for entry in (data or {}).get('common_contracts') or []:
        if not isinstance(entry, dict):
            continue
        ref = str(entry.get('ref') or entry.get('source_ref') or '').strip()
        if not ref or ref in found:
            continue
        contract = entry.get('contract') if isinstance(entry.get('contract'), dict) else {}
        site_id = str(entry.get('node_id') or '').strip()
        remember(
            ref,
            entry.get('department') or '',
            site_id,
            entry.get('scope_name') or '' if site_id else '',
            contract.get('name') or '',
        )
    return found, departments, sites


def _strip_known_prefixes(name, prefixes):
    text = str(name or '').strip()
    ordered = sorted({str(item).strip() for item in prefixes if str(item or '').strip()}, key=len, reverse=True)
    changed = True
    while changed and text:
        changed = False
        for prefix in ordered:
            token = prefix + ' / '
            if text.startswith(token):
                text = text[len(token):].strip()
                changed = True
                break
    return text


def _parse_scope_from_name(name, departments, sites, data):
    text = str(name or '').strip()
    site_id = ''
    department = ''
    for site_name in sorted(sites, key=len, reverse=True):
        token = site_name + ' / '
        if text.startswith(token):
            site_id = _site_id_for_name(data, site_name)
            text = text[len(token):].strip()
            break
    for dept in sorted(departments, key=len, reverse=True):
        token = dept + ' / '
        if text.startswith(token):
            department = dept
            break
    return department, site_id


def _contract_body_name(full_name, meta, departments, sites):
    body = str((meta or {}).get('body_name') or '').strip()
    if body:
        return body
    prefixes = set(departments) | set(sites)
    if meta:
        if meta.get('department'):
            prefixes.add(meta['department'])
        if meta.get('site_name'):
            prefixes.add(meta['site_name'])
    stripped = _strip_known_prefixes(full_name, prefixes)
    return stripped or str(full_name or '').strip()


def _fingerprint_sort_key(item):
    price = item[-1]
    price_key = (0, 0) if price is None else (1, price if isinstance(price, (int, float)) else str(price))
    return tuple(str(part) for part in item[:-1]) + (price_key,)


def _contract_content_fingerprint(c, contract_id, source_ref, prices):
    fee_of = prices.get(source_ref) or {}
    items = []
    for line in c.execute(
        'SELECT customer_product_id FROM contract_lines WHERE contract_id=? ORDER BY id',
        (int(contract_id),),
    ):
        hid = int(line['customer_product_id'])
        items.append(('p', hid, fee_of[hid] if hid in fee_of else None))
    for line in c.execute(
        'SELECT item_key, display_name FROM contract_custom_lines WHERE contract_id=? ORDER BY id',
        (int(contract_id),),
    ):
        item_key = line['item_key']
        if not rental.is_custom_item_key(item_key):
            continue
        display_name = line['display_name'] or ''
        items.append(('c', item_key, display_name, fee_of[item_key] if item_key in fee_of else None))
    items.sort(key=_fingerprint_sort_key)
    return tuple(items)


def _pick_content_representative(c, members, company_index):
    ids = {int(item['contract_id']) for item in members}
    preferred = []
    if company_index:
        reps = set()
        for group in company_index.get('groups') or []:
            ident = representative_contract_id(c, group)
            if ident in ids:
                reps.add(ident)
        preferred = [item for item in members if int(item['contract_id']) in reps]
    pool = preferred or list(members)
    company_level = [item for item in pool if not item.get('site_id')]
    pool = company_level or pool
    return min(int(item['contract_id']) for item in pool)


def _assign_content_display_names(groups, company_names):
    for group in groups:
        member = next(
            item for item in group['members']
            if int(item['contract_id']) == int(group['representative_id'])
        )
        multi_dept = len(group.get('departments') or ()) > 1
        if multi_dept:
            preferred = group.get('body_name') or member.get('name') or ''
        elif int(group['representative_id']) in company_names and company_names[int(group['representative_id'])]:
            preferred = company_names[int(group['representative_id'])]
        else:
            preferred = member.get('name') or group.get('body_name') or ''
        group['preferred_name'] = preferred
        group['qualified_name'] = (
            company_names.get(int(group['representative_id']))
            or member.get('name')
            or preferred
        )

    by_customer = {}
    for group in groups:
        by_customer.setdefault(int(group['customer_id']), []).append(group)
    for items in by_customer.values():
        counts = {}
        for group in items:
            counts[group['preferred_name']] = counts.get(group['preferred_name'], 0) + 1
        for group in items:
            name = group['preferred_name']
            if counts.get(name, 0) > 1:
                name = group['qualified_name'] or name
            group['display_name'] = name
        counts = {}
        for group in items:
            counts[group['display_name']] = counts.get(group['display_name'], 0) + 1
        for group in items:
            if counts.get(group['display_name'], 0) > 1:
                member = next(
                    item for item in group['members']
                    if int(item['contract_id']) == int(group['representative_id'])
                )
                group['display_name'] = member.get('name') or group['display_name']
        counts = {}
        for group in items:
            counts[group['display_name']] = counts.get(group['display_name'], 0) + 1
        for group in items:
            if counts.get(group['display_name'], 0) > 1:
                base = group['display_name'] or group.get('body_name') or '契約'
                group['display_name'] = base + ' #' + str(group['representative_id'])


def content_contract_groups(c, data):
    """同じ顧客・契約本体名・区分・商品構成の有効契約を1グループにする。masters が無ければ None。"""
    if not _has_contract_masters(data):
        return None
    meta_by_ref, departments, sites = _scope_meta_by_ref(data)
    prices = _common_contract_prices(data)
    company_index = company_contract_groups(data)
    company_names = {}
    if company_index:
        for group in company_index.get('groups') or []:
            ident = representative_contract_id(c, group)
            label = group.get('display_name') or ''
            if ident and label:
                company_names[ident] = label
    buckets = {}
    rows = c.execute(
        'SELECT id, customer_id, name, service_type, source_ref '
        'FROM contracts WHERE active=1 ORDER BY customer_id, id'
    ).fetchall()
    for row in rows:
        ident = int(row['id'])
        customer_id = int(row['customer_id'])
        source_ref = row['source_ref'] or ''
        meta = meta_by_ref.get(source_ref) or {}
        department = str(meta.get('department') or '').strip()
        site_id = str(meta.get('site_id') or '').strip()
        if not department or (not site_id and not meta):
            parsed_dept, parsed_site = _parse_scope_from_name(row['name'], departments, sites, data)
            department = department or parsed_dept
            site_id = site_id or parsed_site
        body = _contract_body_name(row['name'], meta, departments, sites)
        service = service_label_of(row['service_type'] or '')
        fingerprint = _contract_content_fingerprint(c, ident, source_ref, prices)
        key = (customer_id, body, service, fingerprint)
        member = dict(
            contract_id=ident,
            customer_id=customer_id,
            source_ref=source_ref,
            name=row['name'] or '',
            department=department,
            site_id=site_id,
            body_name=body,
            service_label=service,
        )
        buckets.setdefault(key, []).append(member)
    groups = []
    by_id = {}
    for key, members in buckets.items():
        representative = _pick_content_representative(c, members, company_index)
        group = dict(
            key=key,
            members=members,
            representative_id=representative,
            body_name=key[1],
            customer_id=key[0],
            departments=tuple(sorted({item['department'] for item in members if item.get('department')})),
            display_name='',
        )
        groups.append(group)
        for member in members:
            by_id[int(member['contract_id'])] = group
    _assign_content_display_names(groups, company_names)
    return dict(groups=groups, by_id=by_id)


def company_contract_groups(data):
    """contract_masters から、同じ内容の会社共通契約グループを作る。空なら None。"""
    masters = data.get('contract_masters') if isinstance(data, dict) else None
    if not masters:
        return None
    groups = []
    by_ref = {}
    for entry in masters:
        if not isinstance(entry, dict) or entry.get('origin') != 'company':
            continue
        company_ref = _master_source_ref(entry)
        if not company_ref:
            continue
        site_ref_by_node = {}
        for item in entry.get('applies') or []:
            if not isinstance(item, dict):
                continue
            node_id = str(item.get('node_id') or '').strip()
            if not node_id:
                continue
            site_ref_by_node[node_id] = 'scope:' + node_id + ':' + company_ref
        group = dict(
            company_ref=company_ref,
            refs=[company_ref] + list(site_ref_by_node.values()),
            site_ref_by_node=site_ref_by_node,
            display_name=_company_contract_display_name(entry),
            customer_id=entry.get('customer_id'),
        )
        groups.append(group)
        for member in group['refs']:
            by_ref[member] = group
    return dict(groups=groups, by_ref=by_ref)


def _active_contract_by_ref(c, source_ref, customer_id=None):
    if not source_ref:
        return None
    if customer_id is None:
        return c.execute(
            'SELECT id, customer_id, active, service_type, source_ref, name '
            'FROM contracts WHERE source_ref=? AND active=1',
            (source_ref,),
        ).fetchone()
    return c.execute(
        'SELECT id, customer_id, active, service_type, source_ref, name '
        'FROM contracts WHERE source_ref=? AND customer_id=? AND active=1',
        (source_ref, int(customer_id)),
    ).fetchone()


def representative_contract_id(c, group, customer_id=None):
    """会社共通行があればそれ、無ければ同グループの有効な拠点契約の先頭。"""
    if not group:
        return None
    cid = customer_id if customer_id is not None else group.get('customer_id')
    company = _active_contract_by_ref(c, group.get('company_ref') or '', cid)
    if company:
        return int(company['id'])
    found = []
    for site_ref in group.get('refs') or []:
        if site_ref == group.get('company_ref'):
            continue
        row = _active_contract_by_ref(c, site_ref, cid)
        if row:
            found.append(int(row['id']))
    if not found:
        return None
    return min(found)


def _representative_ids_by_group(c, index):
    found = {}
    if not index:
        return found
    for group in index.get('groups') or []:
        ident = representative_contract_id(c, group)
        if ident:
            found[group['company_ref']] = ident
    return found


def canonical_company_contract_id(c, data, contract_id, *, index=None, representatives=None, refs_by_id=None):
    """会社共通グループ内の拠点契約IDを、選択肢用の代表契約IDへ寄せる。"""
    if not contract_id:
        return contract_id
    try:
        ident = int(contract_id)
    except (TypeError, ValueError):
        return contract_id
    index = company_contract_groups(data) if index is None else index
    if not index:
        return ident
    if refs_by_id is None:
        row = c.execute('SELECT source_ref FROM contracts WHERE id=?', (ident,)).fetchone()
        source_ref = (row['source_ref'] or '') if row else ''
    else:
        source_ref = refs_by_id.get(ident) or ''
    group = (index.get('by_ref') or {}).get(source_ref)
    if not group:
        return ident
    if representatives is None:
        representatives = _representative_ids_by_group(c, index)
    return representatives.get(group['company_ref'], ident)


def canonical_content_contract_id(contract_id, content_index):
    """同じ内容グループの契約IDを、選択肢用の代表契約IDへ寄せる。"""
    if not contract_id or not content_index:
        return contract_id
    try:
        ident = int(contract_id)
    except (TypeError, ValueError):
        return contract_id
    group = (content_index.get('by_id') or {}).get(ident)
    if not group:
        return ident
    return int(group.get('representative_id') or ident)


def normalize_company_contract_map(c, data, product_map):
    """product_map 内の会社共通・同一内容グループ契約IDを代表契約IDへ正規化する。"""
    index = company_contract_groups(data)
    content_index = content_contract_groups(c, data)
    if (not index and not content_index) or not product_map:
        return product_map
    refs_by_id = {
        int(row['id']): row['source_ref'] or ''
        for row in c.execute('SELECT id, source_ref FROM contracts')
    }
    representatives = _representative_ids_by_group(c, index) if index else {}
    for key, choice in list(product_map.items()):
        if not choice:
            continue
        contract_id, ref = choice if isinstance(choice, tuple) and len(choice) == 2 else (None, choice)
        canonical = canonical_company_contract_id(
            c, data, contract_id,
            index=index, representatives=representatives, refs_by_id=refs_by_id,
        )
        product_map[key] = (
            canonical_content_contract_id(canonical, content_index),
            ref,
        )
    return product_map


def company_representative_display_names(c, data):
    """代表契約ID -> 会社共通の契約名。拠点契約が代表でも店舗名は付けない。"""
    index = company_contract_groups(data)
    names = {}
    if not index:
        return names
    for group in index.get('groups') or []:
        ident = representative_contract_id(c, group)
        label = group.get('display_name') or ''
        if ident and label:
            names[ident] = label
    return names


def collapsed_representative_display_names(c, data, *, content_index=None):
    """選択肢に出す代表契約の表示名。同一内容グループは部署名を省いた名前を優先する。"""
    names = company_representative_display_names(c, data)
    content_index = content_contract_groups(c, data) if content_index is None else content_index
    if not content_index:
        return names
    for group in content_index.get('groups') or []:
        ident = group.get('representative_id')
        label = group.get('display_name') or ''
        if ident and label:
            names[int(ident)] = label
    return names


def _collapse_company_contract_choices(data, contracts):
    """同じ内容の拠点契約を会社共通の代表1件へまとめ、重複を選択肢から外す。"""
    index = company_contract_groups(data)
    if not index:
        return contracts
    by_ref = {item.get('source_ref') or '': item for item in contracts if item.get('source_ref')}
    hide = set()
    rename = {}
    for group in index.get('groups') or []:
        members = [by_ref[ref] for ref in group['refs'] if ref in by_ref]
        if not members:
            continue
        company = next((item for item in members if item.get('source_ref') == group['company_ref']), None)
        if company:
            representative = company
        else:
            site_members = sorted(
                (item for item in members if item.get('source_ref') != group['company_ref']),
                key=lambda item: int(item.get('contract_id') or 0),
            )
            representative = site_members[0]
        rename[int(representative['contract_id'])] = group.get('display_name') or representative.get('name') or ''
        for item in members:
            ident = int(item['contract_id'])
            if ident != int(representative['contract_id']):
                hide.add(ident)
    collapsed = []
    for item in contracts:
        ident = int(item['contract_id'])
        if ident in hide:
            continue
        row = dict(item)
        if ident in rename and rename[ident]:
            row['name'] = rename[ident]
        collapsed.append(row)
    return collapsed


def _collapse_same_content_contract_choices(c, data, contracts, *, index=None):
    """同じ内容の部署・拠点契約を代表1件へまとめ、表示名を衝突しないように整える。"""
    index = content_contract_groups(c, data) if index is None else index
    if not index:
        return contracts
    visible_ids = {int(item['contract_id']) for item in contracts}
    hide = set()
    rename = {}
    for group in index.get('groups') or []:
        member_ids = {int(item['contract_id']) for item in group.get('members') or []}
        visible_members = [ident for ident in member_ids if ident in visible_ids]
        if len(member_ids) < 2 or not visible_members:
            continue
        representative = int(group['representative_id'])
        if representative not in visible_ids:
            representative = min(visible_members)
        rename[representative] = group.get('display_name') or ''
        for ident in visible_members:
            if ident != representative:
                hide.add(ident)
    collapsed = []
    for item in contracts:
        ident = int(item['contract_id'])
        if ident in hide:
            continue
        row = dict(item)
        if ident in rename and rename[ident]:
            row['name'] = rename[ident]
        collapsed.append(row)
    return collapsed


def load_customer_contracts(c, data):
    """顧客ごとの有効契約と、その契約に属する商品（在庫商品とCL品目）。"""
    prices = _common_contract_prices(data)
    contracts = []
    rows = c.execute(
        'SELECT id, customer_id, name, kind, service_type, source_ref '
        'FROM contracts WHERE active=1 ORDER BY customer_id, id'
    ).fetchall()
    for row in rows:
        contract_id = int(row['id'])
        customer_id = int(row['customer_id'])
        service_type = row['service_type'] or ''
        source_ref = row['source_ref'] or ''
        fee_of = prices.get(source_ref) or {}
        products = []
        for line in c.execute(
            'SELECT customer_product_id, product_id FROM contract_lines WHERE contract_id=? ORDER BY id',
            (contract_id,),
        ):
            hid = int(line['customer_product_id'])
            handle = next(
                (x for x in data['handles'] if x['id'] == hid and x['customer_id'] == customer_id),
                None,
            )
            if not handle:
                continue
            fields = _choice_fields(data, handle)
            item = dict(
                id=hid,
                customer_id=customer_id,
                customer_product_id=hid,
                product_id=handle['product_id'],
                contract_id=contract_id,
                code=fields['code'],
                name=fields['name'],
                color=fields['color'],
                embroidery=fields['embroidery'],
                sizes=list((fields['product'] or {}).get('sizes') or []),
                is_custom=False,
                custom_item_key='',
                display_name='',
                label=_choice_product_text(fields) or ('商品 #' + str(hid)),
            )
            if hid in fee_of:
                item['unit_price'] = fee_of[hid]
            products.append(item)
        for line in c.execute(
            'SELECT item_key, display_name FROM contract_custom_lines WHERE contract_id=? ORDER BY id',
            (contract_id,),
        ):
            item_key = line['item_key']
            if not rental.is_custom_item_key(item_key):
                continue
            display_name = line['display_name'] or ''
            item = dict(
                id=item_key,
                customer_id=customer_id,
                customer_product_id=0,
                product_id=0,
                contract_id=contract_id,
                code='',
                name=display_name,
                color='',
                embroidery='',
                sizes=[],
                is_custom=True,
                custom_item_key=item_key,
                display_name=display_name,
                label=display_name,
            )
            if item_key in fee_of:
                item['unit_price'] = fee_of[item_key]
            products.append(item)
        products.sort(key=_choice_sort_key)
        contracts.append(dict(
            contract_id=contract_id,
            customer_id=customer_id,
            name=row['name'] or '',
            kind=row['kind'] or '',
            service_type=service_type,
            service_label=service_label_of(service_type),
            source_ref=source_ref,
            products=products,
        ))
    if company_contract_groups(data) or _has_contract_masters(data):
        if company_contract_groups(data):
            contracts = _collapse_company_contract_choices(data, contracts)
        contracts = _collapse_same_content_contract_choices(c, data, contracts)
    for item in contracts:
        item.pop('source_ref', None)
    return contracts


def _service_types_for_label(label):
    if label == 'レンタル':
        return ('レンタル',)
    if label == 'リース':
        return ('リース',)
    if label == 'CL':
        return ('CL', 'クリーニングのみ')
    return ()


def _contract_has_product(c, contract_id, customer_product_id):
    if rental.is_custom_item_key(customer_product_id):
        return c.execute(
            'SELECT 1 FROM contract_custom_lines cl JOIN contracts ct ON ct.id=cl.contract_id '
            'WHERE cl.contract_id=? AND cl.item_key=? AND ct.active=1',
            (int(contract_id), customer_product_id),
        ).fetchone() is not None
    return c.execute(
        'SELECT 1 FROM contract_lines cl JOIN contracts ct ON ct.id=cl.contract_id '
        'WHERE cl.contract_id=? AND cl.customer_product_id=? AND ct.active=1',
        (int(contract_id), int(customer_product_id)),
    ).fetchone() is not None


def _candidate_contract_ids(c, customer_id, customer_product_id, service_label):
    if rental.is_custom_item_key(customer_product_id):
        rows = c.execute(
            'SELECT ct.id, ct.service_type FROM contract_custom_lines cl '
            'JOIN contracts ct ON ct.id=cl.contract_id '
            'WHERE ct.customer_id=? AND ct.active=1 AND cl.item_key=? '
            'ORDER BY ct.id',
            (int(customer_id), customer_product_id),
        ).fetchall()
    else:
        rows = c.execute(
            'SELECT ct.id, ct.service_type FROM contract_lines cl '
            'JOIN contracts ct ON ct.id=cl.contract_id '
            'WHERE ct.customer_id=? AND ct.active=1 AND cl.customer_product_id=? '
            'ORDER BY ct.id',
            (int(customer_id), int(customer_product_id)),
        ).fetchall()
    found = []
    seen = set()
    for row in rows:
        cid = int(row['id'])
        if cid in seen:
            continue
        if service_label and not service_matches(service_label, row['service_type']):
            continue
        seen.add(cid)
        found.append(cid)
    return found


def _contract_choice_ok(c, customer_id, service_label, product_ref, contract_id):
    row = c.execute(
        'SELECT id, customer_id, active, service_type FROM contracts WHERE id=?',
        (int(contract_id),),
    ).fetchone()
    if not row or int(row['customer_id']) != int(customer_id) or not int(row['active'] or 0):
        return False, '選んだ契約にこの商品がありません'
    if service_label and not service_matches(service_label, row['service_type']):
        return False, '選んだ契約が区分と一致しません'
    if not _contract_has_product(c, contract_id, product_ref):
        return False, '選んだ契約にこの商品がありません'
    return True, ''


def _content_member_ok(c, customer_id, service_label, product_ref, member):
    ok, _reason = _contract_choice_ok(
        c, customer_id, service_label, product_ref, int(member['contract_id']),
    )
    return ok


def _pick_content_route(members, representative_id):
    if not members:
        return None
    company_level = [item for item in members if not item.get('site_id')]
    pool = company_level or list(members)
    for item in pool:
        if int(item['contract_id']) == int(representative_id):
            return int(representative_id)
    return min(int(item['contract_id']) for item in pool)


def _route_content_group(c, group, customer_id, service_label, product_ref, specified, wearer):
    """同一内容グループの指定を、着用者の部署・拠点に合う有効契約へ振り分ける。"""
    wearer_site = str((wearer or {}).get('site_id') or '').strip()
    wearer_dept = str((wearer or {}).get('department') or '').strip()
    candidates = [
        member for member in group.get('members') or []
        if _content_member_ok(c, customer_id, service_label, product_ref, member)
    ]
    if not candidates:
        return specified
    representative = int(group.get('representative_id') or specified)

    def dept_ok(member):
        return bool(wearer_dept) and _scope_key(member.get('department')) == _scope_key(wearer_dept)

    def site_ok(member):
        return bool(wearer_site) and str(member.get('site_id') or '') == wearer_site

    chosen = _pick_content_route(
        [member for member in candidates if site_ok(member) and dept_ok(member)],
        representative,
    )
    if chosen:
        return chosen
    chosen = _pick_content_route(
        [member for member in candidates if dept_ok(member)],
        representative,
    )
    if chosen:
        return chosen
    chosen = _pick_content_route(
        [member for member in candidates if site_ok(member)],
        representative,
    )
    if chosen:
        return chosen
    if any(int(member['contract_id']) == representative for member in candidates):
        return representative
    return specified


def _loan_contract_for_specified(c, data, customer_id, service_label, product_ref, specified, wearer, *, content_index=None):
    """会社共通・同一内容グループの指定は着用者の部署・拠点契約へ寄せ、site_custom はそのまま使う。"""
    specified = int(specified)
    content_index = content_contract_groups(c, data) if content_index is None else content_index
    if content_index:
        group = (content_index.get('by_id') or {}).get(specified)
        if group and len(group.get('members') or []) > 1:
            return _route_content_group(
                c, group, customer_id, service_label, product_ref, specified, wearer,
            )
    index = company_contract_groups(data)
    if not index:
        return specified
    row = c.execute(
        'SELECT id, customer_id, source_ref FROM contracts WHERE id=?',
        (specified,),
    ).fetchone()
    if not row:
        return specified
    source_ref = row['source_ref'] or ''
    group = (index.get('by_ref') or {}).get(source_ref)
    if not group:
        return specified
    site_id = str((wearer or {}).get('site_id') or '').strip()
    if site_id:
        site_ref = (group.get('site_ref_by_node') or {}).get(site_id) or ''
        site_row = _active_contract_by_ref(c, site_ref, customer_id) if site_ref else None
        if site_row:
            ok, _reason = _contract_choice_ok(
                c, customer_id, service_label, product_ref, int(site_row['id']),
            )
            if ok:
                return int(site_row['id'])
    representative = representative_contract_id(c, group, customer_id)
    if representative:
        return int(representative)
    return specified


def specified_contract_choice(c, customer_id, service_label, product_ref, specified, *, wearer=None, data=None, content_index=None):
    """指定契約がその商品を含む有効契約ならそのID。駄目なら理由。未指定は (None, '')。"""
    if specified is None:
        return None, ''
    chosen = _loan_contract_for_specified(
        c, data, customer_id, service_label, product_ref, specified, wearer,
        content_index=content_index,
    )
    ok, reason = _contract_choice_ok(c, customer_id, service_label, product_ref, chosen)
    if not ok:
        return None, reason
    return int(chosen), ''


def resolve_contract_id(c, data, wearer, customer_id, service_label, customer_product_id, linked_ids, org):
    """選ばれた顧客商品に対し、貸与に使う有効契約を決める。無ければ None。"""
    types = _service_types_for_label(service_label)
    if types:
        matched, _reason = legacy.match_contract(
            c, data, customer_id,
            (wearer or {}).get('department') or '',
            types,
            site_id=(wearer or {}).get('site_id') or None,
            org=org,
        )
        if matched and _contract_has_product(c, matched, customer_product_id):
            return int(matched)
    ids = _candidate_contract_ids(c, customer_id, customer_product_id, service_label)
    if not ids:
        return None
    if len(ids) == 1:
        return ids[0]
    linked = [cid for cid in ids if cid in (linked_ids or set())]
    if len(linked) == 1:
        return linked[0]
    if len(linked) > 1:
        return min(linked)
    return min(ids)


def parse_price(value):
    """単価セルを数値にする。0 は有効。空や解釈できない値は None。"""
    text = normalize_text(legacy.cell_text(value))
    if not text:
        return None
    text = text.replace(',', '').replace('円', '').replace('¥', '').replace('￥', '').strip()
    if not text or text in ('-', '―', '－'):
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    if not math.isfinite(number):
        return None
    if number.is_integer():
        return int(number)
    return number


def format_yen(value):
    if isinstance(value, float):
        if value.is_integer():
            value = int(value)
        else:
            text = format(value, 'f').rstrip('0').rstrip('.')
            return text + '円'
    return str(int(value)) + '円'


def summarize_prices(lines, field):
    """ユニークな単価を安い順に並べ、未一致・空欄があればその後に付ける。"""
    numbers = []
    seen = set()
    blank = False
    unmatched = False
    for line in lines:
        if not line.get('ledger_matched'):
            unmatched = True
            continue
        value = line.get(field)
        if value is None:
            blank = True
            continue
        if value not in seen:
            seen.add(value)
            numbers.append(value)
    numbers.sort()
    parts = [format_yen(number) for number in numbers]
    if blank:
        parts.append(PRICE_BLANK)
    if unmatched:
        parts.append(PRICE_UNMATCHED)
    return ' / '.join(parts)


def _decode_ledger_blob(raw, label='顧客台帳'):
    return legacy.decode_capped_upload(raw, MASTER_FILE_MAX_BYTES, label)


def _decode_ledger_text(blob):
    for enc in ('utf-8-sig', 'cp932', 'shift_jis'):
        try:
            return blob.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValueError('顧客台帳のCSVを読み取れませんでした。文字コード（UTF-8・CP932・Shift_JIS）を確認してください。')


def _ledger_kind(blob, filename):
    name = str(filename or '').lower()
    if blob[:2] == b'PK' or name.endswith('.xlsx'):
        return 'xlsx'
    if name.endswith('.tsv'):
        return 'tsv'
    if name.endswith('.csv') or b',' in blob[:400] or b'\t' in blob[:400]:
        return 'csv'
    raise ValueError('Excel（.xlsx）、CSV、またはTSVを選んでください。')


def _ledger_delimited_table(text, delimiter):
    rows = list(csv.reader(io.StringIO(text.lstrip('\ufeff')), delimiter=delimiter))
    if not rows:
        raise ValueError('顧客台帳のCSVが空です。')
    header = legacy._header_map(rows[0], LEDGER_HEADER_ALIASES)
    if not all(key in header for key in LEDGER_REQUIRED):
        raise ValueError('「' + '」「'.join(LEDGER_REQUIRED) + '」の列がある顧客台帳を選んでください。')
    table = []
    for n, line in enumerate(rows[1:], start=2):
        if not any(str(value).strip() for value in line):
            continue
        table.append((n, legacy._row_cells(line, header, LEDGER_REQUIRED)))
    return table


def _index_ledger(table):
    """削除フラグ=1 は索引しない。同じキーの先頭行は識別コード取込用に残す。

    entries は削除行以外をファイル順ですべて持つ。料金取込はここから 1円以上の単価1だけを見る。
    """
    by_code = {}
    by_pair = {}
    entries = []
    deleted = 0
    for _row_no, cells in table:
        if legacy.is_deleted(cells.get('削除フラグ')):
            deleted += 1
            continue
        entry = dict(
            ledger_code=normalize_text(legacy.cell_text(cells.get('台帳コード'))),
            customer_code=normalize_text(legacy.cell_text(cells.get('顧客コード'))),
            product_code=normalize_text(legacy.cell_text(cells.get('商品コード'))),
            unit_price1=parse_price(cells.get('単価1')),
            unit_price2=parse_price(cells.get('単価2')),
        )
        entries.append(entry)
        if entry['ledger_code'] and entry['ledger_code'] not in by_code:
            by_code[entry['ledger_code']] = entry
        pair = (entry['customer_code'], entry['product_code'])
        if pair[0] and pair[1] and pair not in by_pair:
            by_pair[pair] = entry
    return dict(by_code=by_code, by_pair=by_pair, entries=entries, deleted=deleted)


def parse_customer_ledger(raw, filename=''):
    """顧客台帳。未指定なら (None, None)。指定時は削除行を除いた索引を返す。"""
    if not raw:
        return None, None
    blob = _decode_ledger_blob(raw)
    kind = _ledger_kind(blob, filename)
    try:
        if kind == 'xlsx':
            _sheet, table = legacy._xlsx_table(
                blob, LEDGER_REQUIRED, (), LEDGER_SHEET, '顧客台帳',
                header_aliases=LEDGER_HEADER_ALIASES,
            )
        else:
            text = _decode_ledger_text(blob)
            if kind == 'tsv':
                delimiter = '\t'
            else:
                header = text.lstrip('\ufeff').splitlines()[0] if text else ''
                delimiter = '\t' if header.count('\t') > header.count(',') else ','
            table = _ledger_delimited_table(text, delimiter)
    except ValueError:
        raise
    except Exception as error:
        raise ValueError('顧客台帳を読み取れませんでした。形式・容量を確認してください。') from error
    if len(table) > legacy.MAX_ROWS:
        raise ValueError('取り込みは2万行以内のファイルで行ってください。')
    if not table:
        raise ValueError('顧客台帳に取り込むデータ行がありません。')
    return blob, _index_ledger(table)


def ledger_customer_codes(ledger):
    """削除行を除いた旧顧客コード。ファイルに出た順。"""
    seen = []
    found = set()
    for entry in (ledger or {}).get('entries') or ():
        code = entry.get('customer_code') or ''
        if not code or code in found:
            continue
        found.add(code)
        seen.append(code)
    return seen


def _fee_factory_price(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def fee_price_index(ledger, customer_code):
    """開いている顧客の旧顧客コードについて、1円以上の単価1だけを商品コード別にまとめる。

    0円・空欄・1円未満は入れない。同じ (顧客コード, 商品コード) に異なる 1円以上の単価1が
    複数あれば、呼び出し側は conflict として候補単価を見せる。識別コード取込の先頭行優先は変えない。
    戻り値は {商品コード: {単価1: {単価2 or None, ...}}}。
    """
    want = normalize_text(customer_code).casefold()
    grouped = {}
    if not want or not ledger:
        return {}
    for entry in ledger.get('entries') or ():
        if (entry.get('customer_code') or '').casefold() != want:
            continue
        price = entry.get('unit_price1')
        # クリーニング料金は 1〜1,000,000 円。0円・空欄・小数・上限超過は候補にしない。
        if isinstance(price, bool) or not isinstance(price, int) or price < 1 or price > 1_000_000:
            continue
        product = entry.get('product_code') or ''
        if not product:
            continue
        bucket = grouped.setdefault(product.casefold(), {'code': product, 'prices': {}})
        bucket['prices'].setdefault(price, set()).add(_fee_factory_price(entry.get('unit_price2')))
    return {bucket['code']: bucket['prices'] for bucket in grouped.values()}


def _product_code_sort_key(code):
    """旧商品コードの自然順。数字部分は数値として比べる。"""
    parts = re.split(r'(\d+)', normalize_text(code).casefold())
    key = []
    for part in parts:
        if not part:
            continue
        if part.isdigit():
            key.append((0, int(part)))
        else:
            key.append((1, part))
    return tuple(key)


def _fee_name_map(product_names):
    if not isinstance(product_names, dict):
        return {}
    nested = product_names.get('names')
    if isinstance(nested, dict) and 'deleted' in product_names:
        return nested
    return product_names


def _lookup_product_name(names, code):
    if not names or not code:
        return ''
    if code in names and names[code]:
        return names[code]
    folded = code.casefold()
    for key, value in names.items():
        if str(key).casefold() == folded and value:
            return value
    return ''


def _fee_ledger_label(codes):
    if not codes:
        return ''
    if len(codes) == 1:
        return codes[0]
    return '%s（%d件）' % (codes[0], len(codes))


def _location_label(location_names, code):
    if not isinstance(location_names, dict):
        return ''
    value = location_names.get(normalize_text(code).casefold())
    if value is None:
        return ''
    return normalize_text(value)


def fee_ledger_items(ledger, customer_code, product_names=None, *, all_codes=False, location_names=None):
    """1円以上の単価1をカンペ用の行にまとめる。DBには書かない。

    customer_code を指定したときはその顧客だけ。各行に old_customer_code を付ける。
    all_codes が真のときは (旧商品コード, 単価1) ごとに1行へまとめる。
    locations はその行に1円以上がある顧客コードの自然順・重複なし。
    name は location_names（顧客コードの casefold → 名称）にあれば入れる。
    削除行は entries 作成時に除いてある。顧客コード・商品コードの空欄、
    単価1が空・0円以下・小数・上限超過は出さない。
    同じ商品コードで単価1が違えば単価1の昇順で別行にする。
    単価2は未設定なら空、1件なら整数、複数ならその一覧。台帳コードは代表と件数。
    個別指定の並びは顧客コード、旧商品コードの自然順、同じコードは単価1の昇順。
    全件の並びは旧商品コードの自然順、同じコードは単価1の昇順。
    """
    want = normalize_text(customer_code).casefold()
    names = _fee_name_map(product_names)
    grouped = {}
    if not ledger or (not all_codes and not want):
        return []
    for entry in ledger.get('entries') or ():
        customer = entry.get('customer_code') or ''
        if not customer:
            continue
        if not all_codes and customer.casefold() != want:
            continue
        price = entry.get('unit_price1')
        if isinstance(price, bool) or not isinstance(price, int) or price < 1 or price > 1_000_000:
            continue
        product = entry.get('product_code') or ''
        if not product:
            continue
        if all_codes:
            key = (product.casefold(), price)
        else:
            key = (customer.casefold(), product.casefold(), price)
        bucket = grouped.get(key)
        if bucket is None:
            bucket = dict(
                old_customer_code=customer,
                old_product_code=product,
                price1=price,
                factories=[],
                ledger_codes=[],
                customers=[],
                customer_seen=set(),
            )
            grouped[key] = bucket
        folded = customer.casefold()
        if folded not in bucket['customer_seen']:
            bucket['customer_seen'].add(folded)
            bucket['customers'].append(customer)
        factory = _fee_factory_price(entry.get('unit_price2'))
        if factory is not None and factory not in bucket['factories']:
            bucket['factories'].append(factory)
        ledger_code = entry.get('ledger_code') or ''
        if ledger_code and ledger_code not in bucket['ledger_codes']:
            bucket['ledger_codes'].append(ledger_code)
    items = []
    for bucket in grouped.values():
        factories = bucket['factories']
        if not factories:
            price2 = ''
        elif len(factories) == 1:
            price2 = factories[0]
        else:
            price2 = list(factories)
        row = dict(
            old_product_code=bucket['old_product_code'],
            old_product_name=_lookup_product_name(names, bucket['old_product_code']),
            price1=bucket['price1'],
            price2=price2,
            台帳コード=_fee_ledger_label(bucket['ledger_codes']),
        )
        if all_codes:
            row['locations'] = [
                dict(code=code, name=_location_label(location_names, code))
                for code in sorted(bucket['customers'], key=_product_code_sort_key)
            ]
        else:
            row['old_customer_code'] = bucket['old_customer_code']
        items.append(row)
    if all_codes:
        items.sort(key=lambda row: (_product_code_sort_key(row['old_product_code']), row['price1']))
    else:
        items.sort(key=lambda row: (
            _product_code_sort_key(row['old_customer_code']),
            _product_code_sort_key(row['old_product_code']),
            row['price1'],
        ))
    return items


def lookup_ledger_price(ledger, ledger_code, customer_code, product_code):
    """台帳コード優先。(顧客コード, 商品コード) は見つからないときのフォールバック。"""
    if not ledger:
        return None
    code = normalize_text(ledger_code)
    if code:
        found = ledger['by_code'].get(code)
        if found:
            return found
    pair = (normalize_text(customer_code), normalize_text(product_code))
    if pair[0] and pair[1]:
        return ledger['by_pair'].get(pair)
    return None


def _detail_line(wearer, kid, master, old_size, cells, ledger):
    id_ledger = normalize_text(legacy.cell_text(cells.get('台帳コード')))
    customer_code = normalize_text(legacy.cell_text(cells.get('顧客コード')))
    product_code = normalize_text(legacy.cell_text(cells.get('商品コード')))
    matched = None
    if ledger is not None:
        matched = lookup_ledger_price(ledger, id_ledger, customer_code, product_code)
    shown_ledger = id_ledger or ((matched or {}).get('ledger_code') or '')
    return dict(
        department=(wearer or {}).get('department') or '',
        wearer_name=(wearer or {}).get('name') or '',
        employee_code=(wearer or {}).get('employee_code') or '',
        kid=kid,
        master_code=master,
        size=old_size,
        ledger_code=shown_ledger,
        unit_price1=matched.get('unit_price1') if matched else None,
        unit_price2=matched.get('unit_price2') if matched else None,
        ledger_matched=matched is not None,
    )


def _split_incoming_product_maps(raw):
    unsplit = {}
    site_map = {}
    for key, value in (raw or {}).items():
        parsed = parse_product_key_site(key)
        if not parsed:
            continue
        cid, service, code, site_id = parsed
        if site_id is None:
            unsplit[product_map_key(cid, service, code) if not isinstance(key, (list, tuple)) else key] = value
            if isinstance(key, (list, tuple)):
                unsplit[key] = value
        else:
            site_map[(cid, service, code, site_id)] = value
    # 文字列キーは元のまま渡し、normalize_product_map に任せる。
    cleaned = {}
    for key, value in (raw or {}).items():
        parsed = parse_product_key_site(key)
        if parsed and parsed[3] is None:
            cleaned[key] = value
    return cleaned, site_map


def _split_incoming_size_maps(raw):
    unsplit = {}
    site_map = {}
    for key, value in (raw or {}).items():
        parsed = parse_size_map_key(key)
        if not parsed:
            unsplit[key] = value
            continue
        cid, code, old, site_id = parsed
        if site_id is None:
            unsplit[key] = value
        else:
            site_map[(cid, code, site_id, old)] = value
    return unsplit, site_map


def lookup_site_choice(site_product_map, product_map, cid, service, code, site_id, *, contract_types=None):
    found = site_product_map.get((cid, service, code, site_id))
    if found is not None:
        return found
    if service:
        found = site_product_map.get((cid, '', code, site_id))
        if found is None:
            found = site_product_map.get((cid, code, site_id))
        if found is not None and fallback_choice_allowed(found, service, contract_types):
            return found
    else:
        found = site_product_map.get((cid, code, site_id))
        if found is not None:
            return found
    return lookup_choice(product_map, cid, service, code, contract_types=contract_types)


def lookup_site_size(site_size_map, size_map, cid, code, site_id, old_size):
    found = site_size_map.get((cid, code, site_id, old_size))
    if found:
        return found
    return size_map.get((cid, code, old_size), '')


def _stored_factory_flags(path):
    """工場フラグDBの保存値。未作成なら空。"""
    import cleaning_sort
    sort_path = Path(cleaning_sort.sort_db_beside_rental(path))
    if not sort_path.exists():
        return {}
    stored = {}
    try:
        conn = rental.connection(sort_path)
    except Exception:
        return {}
    with conn as c:
        try:
            rows = c.execute('SELECT barcode, status FROM factory_flags')
        except Exception:
            return {}
        for row in rows:
            stored[str(row['barcode'] or '')] = cleaning_sort._normalize_factory_flag(row['status'])
    return stored


def _desired_factory_flag(legacy_status):
    import cleaning_sort
    return cleaning_sort.factory_flag_from_legacy_status(legacy_status)


def _existing_unit_closed(unit, latest_returned):
    if (unit.get('status') or '') == '廃棄':
        return True
    return bool(latest_returned.get(unit['id']))


def build_plan(path, data, table, product_names, *, product_map=None, size_map=None, kid_types=None, org=None, ledger=None, inseam_overrides=None, split_site_keys=None, split_site_keys_specified=False):
    kid_types = kid_types or {}
    cleaned_product_map, incoming_site_products = _split_incoming_product_maps(product_map)
    product_map = normalize_product_map(cleaned_product_map)
    site_product_map = {}
    for key, value in incoming_site_products.items():
        choice = parse_choice(value)
        if choice:
            site_product_map[key] = choice
    inseam_overrides = normalize_inseam_overrides(inseam_overrides)
    cleaned_size_map, incoming_site_sizes = _split_incoming_size_maps(size_map)
    normalized_size = {}
    for key, value in cleaned_size_map.items():
        if isinstance(key, str) and key.count('|') >= 2:
            cid_s, code, old = key.split('|', 2)
            normalized_size[(int(cid_s), code, old)] = value
        elif isinstance(key, (list, tuple)) and len(key) == 3:
            normalized_size[(int(key[0]), str(key[1]), str(key[2]))] = value
        else:
            normalized_size[key] = value
    size_map = normalized_size
    site_size_map = dict(incoming_site_sizes)
    requested_split_keys = parse_split_site_keys(split_site_keys) if split_site_keys_specified else None

    master_counts = Counter()
    for _row_no, cells in table:
        if legacy.is_deleted(cells.get('削除フラグ')):
            continue
        mc = normalize_text(legacy.cell_text(cells.get('MasterCode')))
        if mc:
            master_counts[mc] += 1
    duplicate_masters = {mc for mc, n in master_counts.items() if n > 1}

    with rental.connection(path) as c:
        stored_products = load_product_map(c)
        stored_service_products = load_product_service_map(c)
        stored_sizes = load_size_map(c)
        stored_site_products = load_product_site_map(c)
        stored_site_service_products = load_product_site_service_map(c)
        stored_site_sizes = load_size_site_map(c)
        saved_split_pairs = load_saved_site_split_pairs(c)
        saved_split_service_pairs = load_saved_site_split_service_pairs(c)
        saved_split_service_codes = _codes_with_service_site_maps(saved_split_service_pairs)
        saved_split_service_state = load_saved_site_split_service_state(c)
        saved_split_service_state_codes = _codes_with_service_site_maps(saved_split_service_state)
        contract_types = {
            int(row['id']): row['service_type']
            for row in c.execute('SELECT id, service_type FROM contracts')
        }
        custom_names = {}
        for row in c.execute(
            'SELECT ct.customer_id, cl.item_key, cl.display_name '
            'FROM contract_custom_lines cl JOIN contracts ct ON ct.id=cl.contract_id '
            'WHERE ct.active=1 ORDER BY cl.id'
        ):
            custom_names.setdefault((int(row['customer_id']), row['item_key']), row['display_name'])
        for (cid, code), stored in stored_products.items():
            contract_id, hid = stored if isinstance(stored, tuple) else (None, stored)
            if is_skip_choice(hid) or rental.is_custom_item_key(hid) or (isinstance(hid, int) and hid > 0):
                product_map.setdefault((cid, '', code), (contract_id, hid))
        for (cid, service, code), stored in stored_service_products.items():
            contract_id, hid = stored if isinstance(stored, tuple) else (None, stored)
            if is_skip_choice(hid) or rental.is_custom_item_key(hid) or (isinstance(hid, int) and hid > 0):
                product_map.setdefault((cid, service, code), (contract_id, hid))
        for key, value in stored_sizes.items():
            size_map.setdefault(key, value)
        for key, stored in stored_site_products.items():
            contract_id, hid = stored if isinstance(stored, tuple) else (None, stored)
            if is_skip_choice(hid) or rental.is_custom_item_key(hid) or (isinstance(hid, int) and hid > 0):
                site_product_map.setdefault(key, (contract_id, hid))
                if isinstance(key, tuple) and len(key) == 3:
                    site_product_map.setdefault((key[0], '', key[1], key[2]), (contract_id, hid))
        for key, stored in stored_site_service_products.items():
            contract_id, hid = stored if isinstance(stored, tuple) else (None, stored)
            if is_skip_choice(hid) or rental.is_custom_item_key(hid) or (isinstance(hid, int) and hid > 0):
                site_product_map.setdefault(key, (contract_id, hid))
        for key, value in stored_site_sizes.items():
            site_size_map.setdefault(key, value)
        normalize_company_contract_map(c, data, product_map)
        normalize_company_contract_map(c, data, site_product_map)
        content_index = content_contract_groups(c, data)

        wearers_by_kid = _wearers_by_kid(c)
        ignored_kids = load_ignored_kids(c)
        existing_barcodes = {r[0] for r in c.execute('SELECT barcode FROM units')}
        existing_keys = {r[0] for r in c.execute("SELECT external_key FROM units WHERE IFNULL(external_key,'')!=''")}
        existing_units_by_barcode = {
            r['barcode']: dict(r)
            for r in c.execute(
                'SELECT id, customer_id, barcode, external_key, unreturned, relabel_needed, status FROM units'
            )
        }
        existing_units_by_key = {
            r['external_key']: dict(r)
            for r in c.execute(
                "SELECT id, customer_id, barcode, external_key, unreturned, relabel_needed, status "
                "FROM units WHERE IFNULL(external_key,'')!=''"
            )
        }
        stored_factory_flags = _stored_factory_flags(path)
        latest_loan_returned = {
            r['unit_id']: r['returned_date']
            for r in c.execute(
                'SELECT l.unit_id, l.returned_date FROM loans l '
                'JOIN (SELECT unit_id, MAX(id) AS id FROM loans GROUP BY unit_id) latest ON latest.id=l.id'
            )
        }
        wearer_links = {}
        for wearer_id, contract_id in c.execute('SELECT wearer_id, contract_id FROM wearer_contracts'):
            wearer_links.setdefault(wearer_id, set()).add(int(contract_id))
        customer_names = {cust['id']: cust['name'] for cust in data['customers']}
        contract_names = {
            int(row['id']): row['name'] or ''
            for row in c.execute('SELECT id, name FROM contracts')
        }
        contract_names.update(collapsed_representative_display_names(c, data, content_index=content_index))

        deleted = 0
        errors = []
        actions = []
        skip_conflict = 0
        skip_excluded = 0
        skip_unchanged = 0
        keep_closed = 0
        factory_flag_changes = 0
        return_to_returned = 0
        return_to_unreturned = 0
        return_to_loaned = 0
        return_to_relabel = 0
        return_to_discard = 0
        ignored_missing_kid = 0
        skipped_records = []
        factory_flag_rows = []
        today = date.today().isoformat()
        groups = {}
        base_sites = {}

        for row_no, cells in table:
            if legacy.is_deleted(cells.get('削除フラグ')):
                deleted += 1
                continue
            master = normalize_text(legacy.cell_text(cells.get('MasterCode')))
            kid = normalize_text(legacy.cell_text(cells.get('KID')))
            old_product = normalize_text(legacy.cell_text(cells.get('商品コード')))
            old_size = normalize_text(legacy.cell_text(cells.get('サイズ')))
            branch = normalize_text(legacy.cell_text(cells.get('商品枝番号')))
            return_flag = normalize_text(legacy.cell_text(cells.get('返却フラグ')))
            wash_raw = legacy.cell_text(cells.get('洗濯回数'))
            inseam_raw = legacy.cell_text(cells.get('総丈'))
            acquired = legacy.cell_text(cells.get('登録年月日'))
            last_in = legacy.cell_text(cells.get('最終入荷日'))
            discarded = legacy.cell_text(cells.get('廃棄日'))
            wearer = wearers_by_kid.get(KID_PREFIX + kid) if kid else None
            detail = dict(
                master=master, kid=kid, wearer=wearer,
                customer_names=customer_names, kid_types=kid_types,
                product_names=product_names,
                old_product=old_product, old_size=old_size,
                inseam=inseam_raw,
            )

            if not master:
                errors.append(error_item(row_no, 'MasterCodeが空です', **detail))
                continue
            if master in duplicate_masters:
                errors.append(error_item(row_no, 'ファイル内でMasterCodeが重複しています', **detail))
                continue
            if not kid:
                errors.append(error_item(row_no, 'KIDが空です', **detail))
                continue
            if not wearer:
                if kid in ignored_kids:
                    ignored_missing_kid += 1
                    continue
                errors.append(error_item(row_no, 'KIDに対応する着用者がありません', **detail))
                continue
            external_key = EXTERNAL_PREFIX + master
            existing_unit = existing_units_by_barcode.get(master) or existing_units_by_key.get(external_key)
            if existing_unit and existing_unit.get('barcode') != master:
                skip_conflict += 1
                errors.append(error_item(row_no, '既存のバーコードまたは外部キーと衝突しています', **detail))
                continue
            if (master in existing_barcodes or external_key in existing_keys) and not existing_unit:
                skip_conflict += 1
                errors.append(error_item(row_no, '既存のバーコードまたは外部キーと衝突しています', **detail))
                continue
            try:
                wash_count = rental.optional_wash_count('' if wash_raw in (None, '') else wash_raw)
            except ValueError:
                errors.append(error_item(row_no, '洗濯回数が数値ではありません', **detail))
                continue
            notes = ''
            override = inseam_overrides.get(master)
            if override:
                override_value = override.get('value')
                if override.get('target') == 'notes':
                    inseam_cm = None
                    notes = str(override_value or '').strip()[:2000]
                else:
                    try:
                        inseam_cm = rental.optional_inseam('' if override_value in (None, '') else override_value)
                    except ValueError:
                        detail['inseam'] = '' if override_value is None else str(override_value).strip()
                        errors.append(error_item(row_no, '総丈が数値ではありません', **detail))
                        continue
            else:
                try:
                    inseam_cm = rental.optional_inseam_number('' if inseam_raw in (None, '') else inseam_raw)
                except ValueError:
                    errors.append(error_item(row_no, '総丈が数値ではありません', **detail))
                    continue
            try:
                acquired_date = legacy.as_day(cells.get('登録年月日'), '登録年月日') if acquired not in (None, '') else ''
            except ValueError:
                errors.append(error_item(row_no, '登録年月日が日付として解釈できません', **detail))
                continue
            try:
                discard_date = legacy.as_day(cells.get('廃棄日'), '廃棄日') if discarded not in (None, '') else ''
            except ValueError:
                errors.append(error_item(row_no, '廃棄日が日付として解釈できません', **detail))
                continue
            try:
                returned_fallback = legacy.as_day(cells.get('最終入荷日'), '最終入荷日') if last_in not in (None, '') else ''
            except ValueError:
                returned_fallback = ''

            cid = wearer['customer_id']
            if existing_unit and int(existing_unit.get('customer_id') or 0) != int(cid):
                skip_conflict += 1
                errors.append(error_item(row_no, '既存のバーコードまたは外部キーと衝突しています', **detail))
                continue
            service = kid_service_label(kid_types, kid)
            site_id = wearer_site_id(wearer)
            base_tuple = (cid, service, old_product)
            base_sites.setdefault(base_tuple, set()).add(site_id)
            if requested_split_keys is None:
                site_split = _saved_site_split_for_service(
                    cid, service, old_product,
                    service_state=saved_split_service_state,
                    service_state_codes=saved_split_service_state_codes,
                    product_service_pairs=saved_split_service_pairs,
                    product_service_codes=saved_split_service_codes,
                    unlabeled_pairs=saved_split_pairs,
                )
            else:
                site_split = is_split_base_key(cid, service, old_product, requested_split_keys)
            key = (cid, service, old_product, site_id) if site_split else (cid, service, old_product)
            groups.setdefault(key, dict(
                count=0, old_sizes=set(), rows=[], size_rows={}, lines=[], size_lines={},
                site_split=site_split, site_id=site_id if site_split else '',
            ))
            groups[key]['count'] += 1
            groups[key]['old_sizes'].add(old_size)
            groups[key]['rows'].append(row_no)
            groups[key]['size_rows'].setdefault(old_size, []).append(row_no)
            line = _detail_line(wearer, kid, master, old_size, cells, ledger)
            groups[key]['lines'].append(line)
            groups[key]['size_lines'].setdefault(old_size, []).append(line)

            if site_split:
                choice = lookup_site_choice(
                    site_product_map, product_map, cid, service, old_product, site_id,
                    contract_types=contract_types,
                )
                if choice:
                    site_product_map.setdefault((cid, service, old_product, site_id), choice)
            else:
                choice = lookup_choice(
                    product_map, cid, service, old_product, contract_types=contract_types,
                )
            if is_skip_choice(choice):
                skip_excluded += 1
                skipped_records.append(dict(
                    customer_id=cid,
                    wearer_id=wearer['id'],
                    wearer_name=wearer.get('name') or '',
                    employee_code=wearer.get('employee_code') or '',
                    site_name=_wearer_site_name(data, org, wearer),
                    kid=kid,
                    service_label=service,
                    barcode=master,
                    old_product_code=old_product,
                    old_product_name=(product_names or {}).get(old_product) or '',
                    old_size=old_size,
                ))
                continue
            specified_contract = choice[0] if choice else None
            ref = choice[1] if choice else None
            custom_key = ref if rental.is_custom_item_key(ref) else ''
            hid = ref if isinstance(ref, int) and ref > 0 else None
            size = ''
            size_choice = ''
            custom_name = custom_names.get((cid, custom_key), '') if custom_key else ''
            if custom_key:
                if not custom_name:
                    custom_key = ''
                else:
                    size = clip_size(old_size)
            elif hid:
                h = next((x for x in data['handles'] if x['id'] == hid and x['customer_id'] == cid), None)
                p = next((x for x in data['products'] if h and x['id'] == h['product_id']), None)
                if not h or not p:
                    hid = None
                else:
                    if site_split:
                        inherited_size = size_map.get((cid, old_product, old_size))
                        if inherited_size:
                            site_size_map.setdefault((cid, old_product, site_id, old_size), inherited_size)
                    mapped_size = (
                        lookup_site_size(site_size_map, size_map, cid, old_product, site_id, old_size)
                        if site_split else size_map.get((cid, old_product, old_size))
                    )
                    size_choice = resolve_size(p, old_size, mapped_size)
                    size = unit_size_from_choice(old_size, size_choice)
                    if size_choice:
                        if site_split:
                            site_size_map[(cid, old_product, site_id, old_size)] = size_choice
                        else:
                            size_map[(cid, old_product, old_size)] = size_choice

            loan_mode = 'active'
            relabel = False
            unreturned = False
            status = '待機'
            issued_date = acquired_date or ''
            returned_date = ''
            if discard_date:
                status = '廃棄'
                loan_mode = 'closed'
                returned_date = discard_date
            elif return_flag in ('', '0'):
                loan_mode = 'active'
            elif return_flag == '1':
                loan_mode = 'active'
                unreturned = True
            elif return_flag == '2':
                loan_mode = 'closed'
                returned_date = returned_fallback or today
            elif return_flag == '3':
                loan_mode = 'active'
                relabel = True
            else:
                errors.append(error_item(row_no, f'返却フラグの値が解釈できません（値: {return_flag}）', **detail))
                continue

            legacy_payload = {
                k: normalize_text(legacy.cell_text(cells.get(k)))
                for k in LEGACY_KEEP
            }
            if existing_unit:
                unit_id = existing_unit['id']
                current_status = existing_unit.get('status') or ''
                current_unreturned = int(existing_unit.get('unreturned') or 0)
                current_relabel = int(existing_unit.get('relabel_needed') or 0)
                closed = _existing_unit_closed(existing_unit, latest_loan_returned)
                desired_active = loan_mode == 'active'
                keep_closed_row = closed and desired_active
                desired_unreturned = 0 if loan_mode == 'closed' else int(bool(unreturned))
                desired_relabel = 0 if loan_mode == 'closed' else int(bool(relabel))
                desired_status = current_status or '待機'
                if status == '廃棄':
                    desired_status = '廃棄'
                elif current_status == '廃棄':
                    desired_status = '廃棄'
                    desired_unreturned = 0
                    desired_relabel = 0
                close_loan = (loan_mode == 'closed' or desired_status == '廃棄') and not closed
                unit_changed = False
                change_kind = ''
                if keep_closed_row:
                    keep_closed += 1
                else:
                    if desired_status == '廃棄' and current_status != '廃棄':
                        unit_changed = True
                        change_kind = 'discard'
                    elif close_loan or (loan_mode == 'closed' and (current_unreturned or current_relabel or not closed)):
                        if not closed:
                            unit_changed = True
                            change_kind = 'discard' if desired_status == '廃棄' else 'returned'
                    if not unit_changed and not closed:
                        if desired_unreturned != current_unreturned or desired_relabel != current_relabel:
                            unit_changed = True
                            if desired_unreturned:
                                change_kind = 'unreturned'
                            elif desired_relabel:
                                change_kind = 'relabel'
                            else:
                                change_kind = 'loaned'
                    if desired_status != current_status and desired_status == '廃棄':
                        unit_changed = True
                        change_kind = 'discard'
                desired_flag = _desired_factory_flag(legacy_payload.get('状態フラグ'))
                current_flag = stored_factory_flags.get(master)
                factory_changed = current_flag != desired_flag
                factory_flag_rows.append((master, legacy_payload.get('状態フラグ')))
                if factory_changed:
                    factory_flag_changes += 1
                if change_kind == 'returned':
                    return_to_returned += 1
                elif change_kind == 'unreturned':
                    return_to_unreturned += 1
                elif change_kind == 'loaned':
                    return_to_loaned += 1
                elif change_kind == 'relabel':
                    return_to_relabel += 1
                elif change_kind == 'discard':
                    return_to_discard += 1
                if not unit_changed and not factory_changed:
                    if not keep_closed_row:
                        skip_unchanged += 1
                    continue
                actions.append(dict(
                    row=row_no,
                    kind='update',
                    ready=True,
                    off_master=False,
                    payload=dict(
                        unit_id=unit_id,
                        customer_id=cid,
                        barcode=master,
                        unreturned=desired_unreturned if not keep_closed_row else current_unreturned,
                        relabel_needed=desired_relabel if not keep_closed_row else current_relabel,
                        status=desired_status if not keep_closed_row else current_status,
                        close_loan=bool(close_loan and not keep_closed_row),
                        returned_date=(returned_date or today) if (close_loan and not keep_closed_row) else '',
                        keep_closed=bool(keep_closed_row),
                        unit_changed=bool(unit_changed),
                    ),
                    legacy=legacy_payload,
                ))
                continue

            contract_id = None
            product_ref = custom_key or hid
            size_ready = bool(custom_key) or bool(size) or (bool(hid) and size_choice == KEEP_OLD_SIZE)
            if product_ref and size_ready and loan_mode in ('active', 'closed'):
                if specified_contract:
                    contract_id, miss_reason = specified_contract_choice(
                        c, cid, service, product_ref, specified_contract,
                        wearer=wearer, data=data, content_index=content_index,
                    )
                    if contract_id is None:
                        errors.append(error_item(
                            row_no,
                            miss_reason or NOT_ON_CUSTOMER_CONTRACT,
                            extra=dict(
                                customer_name=customer_names.get(cid, ''),
                                contract_names=[contract_names.get(specified_contract, '')] if specified_contract else [],
                                product_label=import_product_label(data, product_names, old_product, product_ref, custom_name),
                            ),
                            **detail,
                        ))
                        continue
                else:
                    contract_id = resolve_contract_id(
                        c, data, wearer, cid, service, product_ref,
                        wearer_links.get(wearer['id'], set()),
                        org,
                    )
                    if contract_id is None:
                        errors.append(error_item(
                            row_no,
                            NOT_ON_CUSTOMER_CONTRACT,
                            extra=dict(
                                customer_name=customer_names.get(cid, ''),
                                contract_names=[],
                                product_label=import_product_label(data, product_names, old_product, product_ref, custom_name),
                            ),
                            **detail,
                        ))
                        continue

            actions.append(dict(
                row=row_no,
                kind='new',
                ready=bool(custom_key) or bool(hid and (size or size_choice == KEEP_OLD_SIZE)),
                off_master=False if custom_key else size_choice == KEEP_OLD_SIZE,
                payload=dict(
                    customer_id=cid,
                    wearer_id=wearer['id'],
                    barcode=master,
                    external_key=external_key,
                    customer_product_id=0 if custom_key else hid,
                    custom_item_key=custom_key,
                    custom_item_name=custom_name if custom_key else '',
                    size=size,
                    branch_no=branch,
                    inseam_cm=inseam_cm,
                    wash_count=wash_count,
                    relabel_needed=relabel,
                    unreturned=int(unreturned),
                    status=status,
                    acquired_date=acquired_date,
                    loan_mode=loan_mode,
                    issued_date=issued_date,
                    returned_date=returned_date,
                    ownership='未確認',
                    notes=notes,
                    allow_off_master_size=0 if custom_key else (1 if size_choice == KEEP_OLD_SIZE else 0),
                    contract_id=contract_id,
                ),
                legacy=legacy_payload,
            ))
            if actions[-1].get('ready'):
                factory_flag_rows.append((master, legacy_payload.get('状態フラグ')))

    product_groups = []
    unresolved_products = 0
    unresolved_sizes = 0
    resolved_split_keys = []

    def _group_sort_key(item):
        key = item[0]
        cid, service, code = key[0], key[1], key[2]
        site_id = key[3] if len(key) > 3 else ''
        return (cid, service, code, site_id)

    def _site_fields(cid, service, code, info):
        site_split = bool(info.get('site_split'))
        site_id = str(info.get('site_id') or '') if site_split else ''
        site_count = len(base_sites.get((cid, service, code), set()))
        if site_split:
            site_name = _wearer_site_name(data, org, {'site_id': site_id}) if site_id else UNSET_SITE_NAME
            if site_id and not site_name:
                site_name = site_id
        else:
            site_name = ''
        base_key = product_map_key(cid, service, code)
        if site_split and base_key not in resolved_split_keys:
            resolved_split_keys.append(base_key)
        return dict(
            base_key=base_key,
            site_split=site_split,
            site_id=site_id,
            site_name=site_name,
            site_count=site_count,
        )

    for group_key, info in sorted(groups.items(), key=_group_sort_key):
        cid, service, code = group_key[0], group_key[1], group_key[2]
        site_id = group_key[3] if len(group_key) > 3 else ''
        site_split = bool(info.get('site_split'))
        if site_split:
            choice = lookup_site_choice(
                site_product_map, product_map, cid, service, code, site_id,
                contract_types=contract_types,
            )
        else:
            choice = lookup_choice(
                product_map, cid, service, code, contract_types=contract_types,
            )
        site_fields = _site_fields(cid, service, code, info)
        if is_skip_choice(choice):
            group = dict(
                customer_id=cid,
                customer_name=customer_names.get(cid, ''),
                service_label=service,
                old_product_code=code,
                old_product_name=product_names.get(code) or '',
                count=info['count'],
                customer_product_id=None,
                custom_item_key='',
                is_custom=False,
                selected_label='取り込まない',
                sizes=[],
                lines=info['lines'][:DETAIL_LIMIT],
                excluded=True,
                **site_fields,
            )
            if ledger is not None:
                group['unit_price1_summary'] = summarize_prices(info['lines'], 'unit_price1')
                group['unit_price2_summary'] = summarize_prices(info['lines'], 'unit_price2')
            product_groups.append(group)
            continue
        specified_contract = choice[0] if choice else None
        ref = choice[1] if choice else None
        custom_key = ref if rental.is_custom_item_key(ref) else ''
        custom_name = custom_names.get((cid, custom_key), '') if custom_key else ''
        if custom_key and not custom_name:
            custom_key = ''
            unresolved_products += 1
        hid = ref if isinstance(ref, int) and ref > 0 else None
        size_choices = []
        if custom_key:
            for old_size in sorted(info['old_sizes']):
                size_choices.append(dict(
                    old_size=old_size,
                    size=clip_size(old_size),
                    needs_pick=False,
                    options=[],
                    rows=sorted(info['size_rows'].get(old_size, [])),
                ))
            selected = custom_name
        else:
            handle = next((x for x in data['handles'] if x['id'] == hid and x['customer_id'] == cid), None) if hid else None
            product = next((x for x in data['products'] if handle and x['id'] == handle['product_id']), None)
            if not handle or not product:
                unresolved_products += 1
                hid = None
            for old_size in sorted(info['old_sizes']):
                mapped = (
                    lookup_site_size(site_size_map, size_map, cid, code, site_id, old_size)
                    if site_split else size_map.get((cid, code, old_size), '')
                )
                resolved = resolve_size(product, old_size, mapped) if product else ''
                if resolved:
                    if site_split:
                        site_size_map[(cid, code, site_id, old_size)] = resolved
                    else:
                        size_map[(cid, code, old_size)] = resolved
                if product and not resolved:
                    unresolved_sizes += 1
                stock = list(product.get('sizes') or []) if product else []
                needs_pick = bool(product and not old_size_matches_stock(product, old_size))
                size_choice = dict(
                    old_size=old_size,
                    size=resolved or '',
                    needs_pick=needs_pick,
                    options=stock + ([KEEP_OLD_SIZE] if product else []),
                    rows=sorted(info['size_rows'].get(old_size, [])),
                )
                if needs_pick:
                    size_lines = info.get('size_lines', {}).get(old_size, [])
                    size_choice['count'] = len(size_lines)
                    size_choice['lines'] = size_lines[:DETAIL_LIMIT]
                size_choices.append(size_choice)
            selected = _product_choice_text(data, hid) if hid else ''
        group_contract = specified_contract if (custom_key or hid) else None
        if group_contract and selected:
            contract_name = contract_names.get(group_contract) or ''
            if contract_name:
                selected = contract_name + ' ／ ' + selected
        group = dict(
            customer_id=cid,
            customer_name=customer_names.get(cid, ''),
            service_label=service,
            old_product_code=code,
            old_product_name=product_names.get(code) or '',
            count=info['count'],
            customer_product_id=hid,
            custom_item_key=custom_key,
            is_custom=bool(custom_key),
            selected_label=selected,
            sizes=size_choices,
            lines=info['lines'][:DETAIL_LIMIT],
            **site_fields,
        )
        if group_contract:
            group['contract_id'] = group_contract
        if ledger is not None:
            group['unit_price1_summary'] = summarize_prices(info['lines'], 'unit_price1')
            group['unit_price2_summary'] = summarize_prices(info['lines'], 'unit_price2')
        product_groups.append(group)

    error_rows = {e['row'] for e in errors}
    import_actions = [a for a in actions if a['ready'] and a['row'] not in error_rows]
    ready_barcodes = {a['payload'].get('barcode') for a in import_actions}
    factory_flag_rows = [
        row for row in factory_flag_rows
        if row[0] in ready_barcodes or row[0] in existing_barcodes
    ]
    counts = dict(
        rows=len(table),
        deleted=deleted,
        import_new=sum(1 for a in import_actions if a.get('kind') != 'update'),
        import_update=sum(1 for a in import_actions if a.get('kind') == 'update'),
        errors=len(errors),
        skip_conflict=skip_conflict,
        skip_excluded=skip_excluded,
        skip_unchanged=skip_unchanged,
        keep_closed=keep_closed,
        factory_flag_changes=factory_flag_changes,
        return_to_returned=return_to_returned,
        return_to_unreturned=return_to_unreturned,
        return_to_loaned=return_to_loaned,
        return_to_relabel=return_to_relabel,
        return_to_discard=return_to_discard,
        ignored_missing_kid=ignored_missing_kid,
        unresolved_products=unresolved_products,
        unresolved_sizes=unresolved_sizes,
        off_master_size=sum(1 for a in import_actions if a.get('off_master')),
        product_master_names=len(product_names),
    )
    ready = unresolved_products == 0 and unresolved_sizes == 0
    has_work = len(import_actions) > 0 or len(skipped_records) > 0
    return dict(
        actions=import_actions,
        factory_flag_rows=factory_flag_rows,
        skipped_records=skipped_records,
        errors=[dict(item) for item in errors[:ERROR_DETAIL_LIMIT]],
        error_overflow=max(0, len(errors) - ERROR_DETAIL_LIMIT),
        error_summary=summarize_errors(errors),
        counts=counts,
        product_groups=product_groups,
        product_map={
            **{
                product_map_key(cid, service, code): serialize_choice(choice)
                for (cid, service, code), choice in product_map.items() if choice and choice[1]
            },
            **{
                site_product_map_key(
                    group['customer_id'], group.get('service_label') or '',
                    group['old_product_code'], group.get('site_id') or '',
                ): serialize_choice(
                    lookup_site_choice(
                        site_product_map, product_map,
                        group['customer_id'], group.get('service_label') or '',
                        group['old_product_code'], group.get('site_id') or '',
                        contract_types=contract_types,
                    )
                )
                for group in product_groups
                if group.get('site_split') and serialize_choice(
                    lookup_site_choice(
                        site_product_map, product_map,
                        group['customer_id'], group.get('service_label') or '',
                        group['old_product_code'], group.get('site_id') or '',
                        contract_types=contract_types,
                    )
                )
            },
        },
        size_map={
            **{f'{cid}|{code}|{old}': size for (cid, code, old), size in size_map.items() if size},
            **{
                site_size_map_key(cid, code, site_id, old): size
                for (cid, code, site_id, old), size in site_size_map.items() if size
            },
        },
        split_site_keys=resolved_split_keys,
        keep_old_size=KEEP_OLD_SIZE,
        ledger_loaded=ledger is not None,
        ignored_kids=sorted(ignored_kids),
        inseam_overrides=inseam_overrides,
        can_apply=ready and has_work,
        can_commit=ready and len(errors) == 0 and has_work,
    )


def maps_from_body(body):
    """apply / preview 保存用。(cid, service, code) -> choice と拠点別選択。"""
    product_map = {}
    site_product_map = {}
    for key, value in (body.get('product_map') or {}).items():
        parsed = parse_product_key_site(key)
        choice = parse_choice(value)
        if parsed and choice:
            cid, service, code, site_id = parsed
            if site_id is None:
                product_map[(cid, service, code)] = choice
            else:
                site_product_map[(cid, service, code, site_id)] = choice
    size_map = {}
    site_size_map = {}
    for key, size in (body.get('size_map') or {}).items():
        parsed = parse_size_map_key(key)
        if not parsed:
            continue
        cid, code, old, site_id = parsed
        if site_id is None:
            size_map[(cid, code, old)] = size
        else:
            site_size_map[(cid, code, site_id, old)] = size
    return product_map, size_map, site_product_map, site_size_map


def _split_site_request(body):
    specified = isinstance(body, dict) and 'split_site_keys' in body
    keys = parse_split_site_keys(body.get('split_site_keys')) if specified else None
    return specified, keys


def _display_names_from_body(body):
    raw = (body or {}).get('display_names')
    if raw in (None, ''):
        return {}
    if not isinstance(raw, dict):
        raise ValueError('表示名を確認してください。')
    nested = {}
    for key, value in raw.items():
        if isinstance(value, dict):
            nested[str(key)] = value
            continue
        text = str(key)
        if '|' in text:
            cid, hid = text.split('|', 1)
            nested.setdefault(str(cid), {})[str(hid)] = value
            continue
        raise ValueError('表示名を確認してください。')
    return nested


def _save_display_names(desk, body):
    if desk is None:
        return
    nested = _display_names_from_body(body)
    if not nested:
        return
    customer_product_display.save_nested(desk, nested)
    desk.commit()


def _refresh_group_display_labels(plan, data):
    """保存後の共通表示名で、対応付け表示と商品候補の名前を付け直す。"""
    contract_names = {
        int(ct['contract_id']): ct.get('name') or ''
        for ct in (plan.get('contracts') or [])
        if ct.get('contract_id')
    }
    for group in plan.get('product_groups') or []:
        if group.get('excluded') or group.get('is_custom'):
            continue
        hid = group.get('customer_product_id')
        if not hid:
            continue
        selected = _product_choice_text(data, hid)
        contract_id = group.get('contract_id')
        if contract_id and selected:
            contract_name = contract_names.get(int(contract_id)) or ''
            if contract_name:
                selected = contract_name + ' ／ ' + selected
        group['selected_label'] = selected


def preview(path, data, body, *, org=None, desk=None):
    table, file_digest, file_miss = _preview_idcode_table(body)
    product_info, product_digest, product_miss = _preview_optional_parsed(
        'product', body.get('product_file'), body.get('product_filename', ''),
        _body_hash(body, 'product_file_hash'), parse_product_master, {},
    )
    kid_types, contract_digest, contract_miss = _preview_optional_parsed(
        'contract', body.get('contract_file'), body.get('contract_filename', ''),
        _body_hash(body, 'contract_file_hash'), parse_contract_types, {},
    )
    ledger_index, ledger_digest, ledger_miss = _preview_optional_parsed(
        'ledger', body.get('ledger_file'), body.get('ledger_filename', ''),
        _body_hash(body, 'ledger_file_hash'), parse_customer_ledger, None,
    )
    if file_miss or product_miss or contract_miss or ledger_miss:
        return {'cache_miss': True}
    names = (product_info or {}).get('names') or {}
    split_specified, split_keys = _split_site_request(body)
    plan = build_plan(
        path, data, table, names,
        product_map=body.get('product_map'),
        size_map=body.get('size_map'),
        kid_types=kid_types,
        org=org,
        ledger=ledger_index,
        inseam_overrides=body.get('inseam_overrides'),
        split_site_keys=split_keys,
        split_site_keys_specified=split_specified,
    )
    plan.pop('actions', None)
    plan.pop('factory_flag_rows', None)
    plan.pop('skipped_records', None)
    plan['file_hash'] = file_digest
    plan['product_file_hash'] = product_digest
    plan['contract_file_hash'] = contract_digest
    plan['ledger_file_hash'] = ledger_digest
    plan['max_bytes'] = MASTER_FILE_MAX_BYTES
    with rental.connection(path) as c:
        plan['handles'] = load_contract_choices(c, data)
        plan['contracts'] = load_customer_contracts(c, data)
        if body.get('save_maps'):
            product_map, size_map, site_product_map, site_size_map = maps_from_body(body)
            save_maps(
                c, product_map, size_map,
                site_product_map=site_product_map, site_size_map=site_size_map,
                split_site_keys=split_keys, split_site_keys_specified=split_specified,
                file_pairs=product_pairs_from_plan(plan),
            )
            c.commit()
            _save_display_names(desk, body)
            if desk is not None:
                ids = sorted({int(g['customer_id']) for g in (plan.get('product_groups') or []) if g.get('customer_id')})
                nested = customer_product_display.read_nested(desk, ids) if ids else {}
                data['customerProductDisplay'] = nested
                plan['customerProductDisplay'] = nested
                plan['handles'] = load_contract_choices(c, data)
                plan['contracts'] = load_customer_contracts(c, data)
                _refresh_group_display_labels(plan, data)
        elif desk is not None:
            ids = sorted({int(g['customer_id']) for g in (plan.get('product_groups') or []) if g.get('customer_id')})
            if ids:
                plan['customerProductDisplay'] = customer_product_display.read_nested(desk, ids)
    return plan


def _seed_imported_factory_flags(path):
    """互換用。起動時と同じく、工場フラグ未保存のバーコードだけ控えの状態を入れる。"""
    import cleaning_sort
    cleaning_sort.backfill_factory_flags_from_legacy(
        cleaning_sort.sort_db_beside_rental(path),
        path,
    )


def backup_rental(path, backup_dir):
    from migration import _online_backup
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    dest = backup_dir / f'rental-before-idcode-import-{stamp}.sqlite3'
    _online_backup(path, dest)
    return str(dest)


def _upsert_unit_legacy(c, unit_id, payload, now):
    blob = json.dumps(payload or {}, ensure_ascii=False)
    existing = c.execute('SELECT unit_id FROM unit_legacy WHERE unit_id=?', (unit_id,)).fetchone()
    if existing:
        c.execute(
            'UPDATE unit_legacy SET payload=?, updated_at=? WHERE unit_id=?',
            (blob, now, unit_id),
        )
        return
    c.execute(
        'INSERT INTO unit_legacy(unit_id,payload,created_at,updated_at) VALUES(?,?,?,?)',
        (unit_id, blob, now, now),
    )


def _close_loan_like_return(c, user, unit, returned_date, notes=''):
    """既存の返却処理と同じく貸与を閉じ、未返却を外し、WEB交換holdを消す。"""
    now = datetime.now().isoformat(timespec='seconds')
    loan = c.execute(
        'SELECT * FROM loans WHERE unit_id=? AND returned_date IS NULL ORDER BY id DESC LIMIT 1',
        (unit['id'],),
    ).fetchone()
    returned = returned_date or date.today().isoformat()
    if loan:
        issued = loan['issued_date'] if 'issued_date' in loan.keys() else ''
        if issued and returned < issued:
            returned = issued
        relation = loan['relation_type'] if 'relation_type' in loan.keys() else '貸与'
        c.execute(
            'UPDATE loans SET returned_date=?, return_notes=?, version=version+1, updated_at=? WHERE id=?',
            (returned, notes, now, loan['id']),
        )
        action = '着用解除' if relation == '着用登録' else '返却'
        rental.emit(
            c, unit['customer_id'], 'unit', unit['id'], action, user,
            dict(loan_id=loan['id'], wearer_id=loan['wearer_id'], date=returned, notes=notes),
        )
    c.execute(
        'UPDATE units SET unreturned=0, version=version+1, updated_at=? WHERE id=?',
        (now, unit['id']),
    )
    try:
        import web_request_rental_status as rental_status
        rental_status.clear_hold_for_unit(c, unit['id'])
    except Exception:
        pass
    return loan['id'] if loan else None


def _update_existing_unit(c, data, user, item):
    payload = item['payload']
    unit_id = int(payload['unit_id'])
    unit = dict(c.execute('SELECT * FROM units WHERE id=?', (unit_id,)).fetchone() or {})
    if not unit:
        raise ValueError('更新対象の個体が見つかりません。')
    expected_cid = payload.get('customer_id')
    if expected_cid is not None and int(unit['customer_id']) != int(expected_cid):
        raise ValueError('既存のバーコードまたは外部キーと衝突しています')
    now = datetime.now().isoformat(timespec='seconds')
    _upsert_unit_legacy(c, unit_id, item.get('legacy') or {}, now)
    if payload.get('keep_closed') or not payload.get('unit_changed'):
        rental.emit(c, unit['customer_id'], 'unit', unit_id, '取込更新', user, dict(payload, id=unit_id))
        return unit_id
    if payload.get('close_loan'):
        _close_loan_like_return(c, user, unit, payload.get('returned_date') or '')
        unit = dict(c.execute('SELECT * FROM units WHERE id=?', (unit_id,)).fetchone() or unit)
    unreturned = int(bool(payload.get('unreturned')))
    relabel = int(bool(payload.get('relabel_needed')))
    status = payload.get('status') or unit.get('status') or '待機'
    loan = c.execute(
        'SELECT id, returned_date FROM loans WHERE unit_id=? ORDER BY id DESC LIMIT 1',
        (unit_id,),
    ).fetchone()
    if loan and loan['returned_date']:
        unreturned = 0
    c.execute(
        'UPDATE units SET unreturned=?, relabel_needed=?, status=?, version=version+1, updated_at=? WHERE id=?',
        (unreturned, relabel, status, now, unit_id),
    )
    rental.emit(c, unit['customer_id'], 'unit', unit_id, '取込更新', user, dict(payload, id=unit_id, unreturned=unreturned))
    return unit_id


def _insert_unit_and_loan(c, data, user, item):
    payload = item['payload']
    cid = payload['customer_id']
    custom_key = payload.get('custom_item_key') or ''
    if rental.is_custom_item_key(custom_key):
        custom_name = str(payload.get('custom_item_name') or '').strip()
        if not custom_name:
            raise ValueError(NOT_ON_CUSTOMER_CONTRACT)
        size = clip_size(payload.get('size') or '')
        customer_product_id = 0
        product_id = 0
    else:
        h, p = rental.handle(
            data, cid, payload['customer_product_id'], payload['size'],
            allow_off_master_size=bool(payload.get('allow_off_master_size')),
        )
        custom_key = ''
        custom_name = ''
        size = payload['size']
        customer_product_id = h['id']
        product_id = p['id']
    now = datetime.now().isoformat(timespec='seconds')
    unit_id = c.execute(
        'INSERT INTO units(customer_id,asset_code,barcode,customer_product_id,product_id,size,status,acquired_date,notes,'
        'version,created_at,updated_at,external_key,ownership,inseam_cm,wash_count,branch_no,relabel_needed,unreturned,'
        'custom_item_key,custom_item_name) '
        'VALUES(?,?,?,?,?,?,?,?,?,1,?,?,?,?,?,?,?,?,?,?,?)',
        (
            cid, 'PENDING', payload['barcode'], customer_product_id, product_id, size, payload['status'],
            payload.get('acquired_date') or '', payload.get('notes') or '', now, now, payload['external_key'],
            payload.get('ownership') or '未確認', payload.get('inseam_cm'), int(payload.get('wash_count') or 0),
            payload.get('branch_no') or '', int(bool(payload.get('relabel_needed'))),
            int(bool(payload.get('unreturned'))),
            custom_key, custom_name,
        ),
    ).lastrowid
    asset = 'RU-' + str(unit_id).zfill(8)
    c.execute('UPDATE units SET asset_code=? WHERE id=?', (asset, unit_id))
    c.execute(
        'INSERT INTO unit_legacy(unit_id,payload,created_at,updated_at) VALUES(?,?,?,?)',
        (unit_id, json.dumps(item.get('legacy') or {}, ensure_ascii=False), now, now),
    )
    rental.emit(c, cid, 'unit', unit_id, '取込', user, dict(payload, asset_code=asset, id=unit_id))

    wearer = rental.existing(c, 'wearers', payload['wearer_id'], data)
    chosen = payload.get('contract_id')
    if not chosen:
        raise ValueError(NOT_ON_CUSTOMER_CONTRACT)
    contract_id = int(chosen)
    contract = rental.existing(c, 'contracts', contract_id, data)
    if contract['customer_id'] != cid or not contract.get('active', 1):
        raise ValueError(NOT_ON_CUSTOMER_CONTRACT)
    if rental.is_custom_item_key(custom_key):
        if not _contract_has_product(c, contract_id, custom_key):
            raise ValueError(NOT_ON_CUSTOMER_CONTRACT)
    elif not c.execute(
        'SELECT 1 FROM contract_lines WHERE contract_id=? AND customer_product_id=?',
        (contract_id, customer_product_id),
    ).fetchone():
        raise ValueError(NOT_ON_CUSTOMER_CONTRACT)
    relation = '着用登録' if contract['service_type'] in ('CL', 'クリーニングのみ') else '貸与'
    snapshot = dict(unit=dict(c.execute('SELECT * FROM units WHERE id=?', (unit_id,)).fetchone()), wearer=wearer, contract=contract)
    returned = payload.get('returned_date') or None
    if payload.get('loan_mode') == 'closed' and not returned:
        returned = date.today().isoformat()
    if payload.get('status') == '廃棄' and not returned:
        returned = payload.get('acquired_date') or date.today().isoformat()
    loan_id = c.execute(
        'INSERT INTO loans(customer_id,unit_id,wearer_id,contract_id,issued_date,returned_date,issued_snapshot,'
        'return_notes,version,created_at,updated_at,relation_type) VALUES(?,?,?,?,?,?,?,?,1,?,?,?)',
        (
            cid, unit_id, wearer['id'], contract_id,
            payload['issued_date'] if 'issued_date' in payload else date.today().isoformat(),
            returned, json.dumps(snapshot, ensure_ascii=False), '', now, now, relation,
        ),
    ).lastrowid
    rental.emit(c, cid, 'loan', loan_id, '取込', user, dict(unit_id=unit_id, wearer_id=wearer['id'], contract_id=contract_id))
    # 使用中のCLバーコードだけ、そのCL契約を着用者へ追記する。
    in_use = (
        returned is None
        and payload.get('loan_mode') != 'closed'
        and payload.get('status') != '廃棄'
    )
    if contract.get('service_type') in ('CL', 'クリーニングのみ') and in_use:
        c.execute(
            'INSERT OR IGNORE INTO wearer_contracts(wearer_id,contract_id) VALUES(?,?)',
            (wearer['id'], contract_id),
        )
        c.execute(
            'UPDATE wearers SET contract_id=? WHERE id=? AND contract_id IS NULL',
            (contract_id, wearer['id']),
        )
    return unit_id


def apply(path, data, user, body, *, backup_dir, org=None, desk=None):
    if body.get('confirm') is not True:
        raise ValueError('プレビューを確認してから取り込んでください。')
    blob, _sheet, table = legacy.read_table(
        body.get('file'), body.get('filename', ''),
        required=REQUIRED_HEADERS, optional=(), preferred_sheet=IDCODE_SHEET, label='識別コードマスタ',
        max_rows=IDCODE_MAX_ROWS,
        max_bytes=MASTER_FILE_MAX_BYTES,
        size_label='識別コードマスタ',
    )
    product_blob, product_info = parse_product_master(body.get('product_file'), body.get('product_filename', ''))
    contract_blob, kid_types = parse_contract_types(body.get('contract_file'), body.get('contract_filename', ''))
    digest = legacy.file_hash(blob)
    product_digest = legacy.file_hash(product_blob) if product_blob else ''
    contract_digest = legacy.file_hash(contract_blob) if contract_blob else ''
    if not isinstance(body.get('file_hash'), str) or body.get('file_hash') != digest:
        raise ValueError('ファイルがプレビュー時と違います。もう一度プレビューしてください。')
    if product_blob and (not isinstance(body.get('product_file_hash'), str) or body.get('product_file_hash') != product_digest):
        raise ValueError('商品マスタがプレビュー時と違います。もう一度プレビューしてください。')
    if (body.get('contract_file_hash') or '') != contract_digest:
        raise ValueError('旧契約マスタがプレビュー時と違います。もう一度プレビューしてください。')
    names = (product_info or {}).get('names') or {}
    split_specified, split_keys = _split_site_request(body)
    plan = build_plan(
        path, data, table, names,
        product_map=body.get('product_map'), size_map=body.get('size_map'), kid_types=kid_types,
        org=org,
        inseam_overrides=body.get('inseam_overrides'),
        split_site_keys=split_keys,
        split_site_keys_specified=split_specified,
    )
    if plan['counts']['unresolved_products'] or plan['counts']['unresolved_sizes']:
        raise ValueError('商品またはサイズの対応が未設定です。')
    expected = body.get('expected') or {}
    for key in ('import_new', 'import_update', 'errors'):
        if expected.get(key) != plan['counts'].get(key):
            raise ValueError('プレビューと内容が変わりました。もう一度プレビューしてください。')
    actions = plan['actions']
    skipped_records = plan.get('skipped_records') or []
    factory_flag_rows = plan.get('factory_flag_rows') or []
    if not actions and not skipped_records:
        _save_display_names(desk, body)
        return dict(
            ok=True, saved=0, counts=plan['counts'], file_hash=digest,
            product_file_hash=product_digest, contract_file_hash=contract_digest, backup='',
        )

    import cleaning_sort
    sort_path = cleaning_sort.sort_db_beside_rental(path)
    cleaning_sort.initialize(sort_path)
    backup_path = backup_rental(path, backup_dir)
    with rental.connection(path) as c:
        c.execute('ATTACH DATABASE ? AS sort', (str(Path(sort_path).resolve()),))
        c.execute('BEGIN IMMEDIATE')
        try:
            for item in actions:
                if item.get('kind') == 'update':
                    _update_existing_unit(c, data, user, item)
                else:
                    _insert_unit_and_loan(c, data, user, item)
            if actions or skipped_records:
                save_skipped_records(c, skipped_records)
            cleaning_sort.overwrite_factory_flags_for_import(
                c, factory_flag_rows, user, schema='sort',
            )
            # persist maps from body
            product_map, size_map, site_product_map, site_size_map = maps_from_body(body)
            save_maps(
                c, product_map, size_map,
                site_product_map=site_product_map, site_size_map=site_size_map,
                split_site_keys=split_keys, split_site_keys_specified=split_specified,
                file_pairs=product_pairs_from_plan(plan),
            )
            c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            try:
                c.execute('DETACH DATABASE sort')
            except Exception:
                pass
    _save_display_names(desk, body)
    return dict(
        ok=True, saved=len(actions), counts=plan['counts'], file_hash=digest,
        product_file_hash=product_digest, contract_file_hash=contract_digest, backup=backup_path,
    )
