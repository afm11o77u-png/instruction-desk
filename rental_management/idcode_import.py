"""旧識別コードマスタから制服個体（units）を取り込む。"""
from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from datetime import date, datetime
from pathlib import Path

import web_request_product_display as product_display
from rental_management import legacy_import as legacy
from rental_management import service as rental

EXTERNAL_PREFIX = 'oldmc:'
KID_PREFIX = 'oldkid:'
KEEP_OLD_SIZE = '__keep_old__'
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
CONTRACT_MISS_REASONS = (
    '対応商品が着用者の契約にありません',
    '着用者に契約が紐づいていません',
    '選んだ契約にこの商品がありません',
    '選んだ契約が区分と一致しません',
)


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


def parse_product_key(key):
    """(customer_id, service_label, old_product_code)。区分なしは従来の customer|code。"""
    if isinstance(key, (list, tuple)):
        if len(key) == 2:
            return (int(key[0]), '', str(key[1]))
        if len(key) == 3:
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


def parse_choice(value):
    """(contract_id or None, customer_product_id)。旧形式の商品IDだけも受け付ける。"""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, dict):
        hid = value.get('customer_product_id', value.get('id'))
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
        if text.isdigit():
            number = int(text)
            return (None, number) if number > 0 else None
        if '|' in text:
            left, right = text.split('|', 1)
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


def lookup_choice(product_map, cid, service, code):
    found = product_map.get((cid, service, code))
    if found is None and service:
        found = product_map.get((cid, '', code))
    return found


def product_map_key(cid, service, code):
    if service:
        return f'{cid}|{service}|{code}'
    return f'{cid}|{code}'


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


def parse_product_master(raw, filename=''):
    if not raw:
        return None, {}
    blob, _sheet, table = legacy.read_table(
        raw, filename,
        required=PRODUCT_REQUIRED,
        optional=PRODUCT_OPTIONAL,
        preferred_sheet=PRODUCT_SHEET,
        label='旧商品マスタ',
    )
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
    return blob, dict(names=names, deleted=deleted)


def load_product_map(c, customer_id=None):
    if customer_id is None:
        rows = c.execute('SELECT customer_id,old_product_code,customer_product_id FROM legacy_idcode_product_map').fetchall()
    else:
        rows = c.execute(
            'SELECT customer_id,old_product_code,customer_product_id FROM legacy_idcode_product_map WHERE customer_id=?',
            (customer_id,),
        ).fetchall()
    return {(r['customer_id'], r['old_product_code']): r['customer_product_id'] for r in rows}


def load_size_map(c):
    rows = c.execute(
        'SELECT customer_id,old_product_code,old_size,size FROM legacy_idcode_size_map'
    ).fetchall()
    return {(r['customer_id'], r['old_product_code'], r['old_size']): r['size'] for r in rows}


def save_maps(c, product_map, size_map):
    now = datetime.now().isoformat(timespec='seconds')
    for (cid, code), hid in product_map.items():
        if hid is None:
            continue
        c.execute(
            'INSERT INTO legacy_idcode_product_map(customer_id,old_product_code,customer_product_id,updated_at) VALUES(?,?,?,?) '
            'ON CONFLICT(customer_id,old_product_code) DO UPDATE SET customer_product_id=excluded.customer_product_id,updated_at=excluded.updated_at',
            (cid, code, int(hid), now),
        )
    for (cid, code, old_size), size in size_map.items():
        if not size:
            continue
        c.execute(
            'INSERT INTO legacy_idcode_size_map(customer_id,old_product_code,old_size,size,updated_at) VALUES(?,?,?,?,?) '
            'ON CONFLICT(customer_id,old_product_code,old_size) DO UPDATE SET size=excluded.size,updated_at=excluded.updated_at',
            (cid, code, old_size, size, now),
        )


def customer_product_label(data, hid):
    h = next((x for x in data['handles'] if x['id'] == hid), None)
    p = next((x for x in data['products'] if h and x['id'] == h['product_id']), None)
    if not p:
        return '商品 #' + str(hid)
    web = (data.get('productDisplay') or {}).get(str(p['id']), {}).get('display_name') or ''
    name = product_display.resolve_name('', web, p.get('name') or '')
    return (p.get('code') or '') + ' / ' + name


def import_product_label(data, product_names, old_product, hid):
    """旧商品コード（と旧商品名）と、対応付けた在庫商品を1つの表示にする。"""
    old_name = (product_names or {}).get(old_product) or '' if old_product else ''
    old = ' '.join(part for part in (old_product, old_name) if part)
    selected = customer_product_label(data, hid) if hid else ''
    if old and selected:
        return old + ' → ' + selected
    return old or selected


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
        buckets[key] = buckets.get(key, 0) + 1
    summary = [
        dict(
            reason=reason,
            customer_name=customer_name,
            contract_names=list(contract_names),
            product_label=product_label,
            count=count,
        )
        for (reason, customer_name, contract_names, product_label), count in buckets.items()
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


def resolve_size(product, old_size, size_map_entry):
    """Return selected token: stock size, KEEP_OLD_SIZE, or ''."""
    sizes = list((product or {}).get('sizes') or [])
    if size_map_entry == KEEP_OLD_SIZE:
        return KEEP_OLD_SIZE if clip_size(old_size) else ''
    if size_map_entry:
        if size_map_entry in sizes:
            return size_map_entry
        # Distinguishable keep-old stored as sentinel only; stray values fall back to keep-old.
        return KEEP_OLD_SIZE if clip_size(old_size) or clip_size(size_map_entry) else ''
    old_n = normalize_size(old_size)
    if not old_n:
        return ''
    for size in sizes:
        if normalize_size(size) == old_n:
            return size
    return KEEP_OLD_SIZE if clip_size(old_size) else ''


def unit_size_from_choice(old_size, choice):
    if choice == KEEP_OLD_SIZE:
        return clip_size(old_size)
    return clip_size(choice) if choice else ''


def _wearers_by_kid(c):
    found = {}
    for row in c.execute(
        "SELECT id,customer_id,external_key,status FROM wearers WHERE IFNULL(external_key,'')!=''"
    ):
        found[row['external_key']] = dict(row)
    for kid, wearer_id in c.execute(
        "SELECT kid,wearer_id FROM wearer_legacy WHERE kid IS NOT NULL AND kid!=''"
    ):
        key = KID_PREFIX + kid
        if key in found:
            continue
        row = c.execute(
            'SELECT id,customer_id,external_key,status FROM wearers WHERE id=?',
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
    web = ''
    if handle:
        web = (data.get('productDisplay') or {}).get(str(handle['product_id']), {}).get('display_name') or ''
    stock_name = (product or {}).get('name') or ''
    name = product_display.resolve_name('', web, stock_name) if (product or web or stock_name) else ''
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


def _choice_label_from_fields(fields, contract_name, kind):
    product = _choice_product_text(fields)
    tail = '・'.join(part for part in (_clean_choice(contract_name), _clean_choice(kind)) if part)
    if product and tail:
        return f'{product}（{tail}）'
    return product or tail


def _choice_label(data, contract, hid):
    handle = next((x for x in data['handles'] if x['id'] == hid), None)
    fields = _choice_fields(data, handle)
    if not fields['name']:
        fields['name'] = '商品 #' + str(hid)
    kind = service_label_of(contract.get('service_type'))
    return _choice_label_from_fields(fields, contract.get('name') or '', kind)


def load_contract_choices(c, data):
    choices = []
    rows = c.execute(
        'SELECT cl.contract_id, cl.customer_product_id, ct.customer_id, ct.name AS contract_name, '
        'ct.service_type FROM contract_lines cl '
        'JOIN contracts ct ON ct.id=cl.contract_id WHERE ct.active=1 '
        'ORDER BY ct.name, ct.id, cl.customer_product_id'
    ).fetchall()
    for row in rows:
        hid = int(row['customer_product_id'])
        handle = next(
            (x for x in data['handles'] if x['id'] == hid and x['customer_id'] == row['customer_id']),
            None,
        )
        if not handle:
            continue
        fields = _choice_fields(data, handle)
        kind = service_label_of(row['service_type'])
        contract_name = row['contract_name'] or ''
        label = _choice_label_from_fields(fields, contract_name, kind)
        search = ' '.join(
            part for part in (
                fields['code'], fields['name'], fields['color'], fields['embroidery'],
                contract_name, kind,
            ) if part
        )
        choices.append(dict(
            id=hid,
            customer_id=row['customer_id'],
            contract_id=int(row['contract_id']),
            customer_product_id=hid,
            product_id=handle['product_id'],
            service_type=row['service_type'] or '',
            service_label=kind,
            contract_name=contract_name,
            label=label,
            code=fields['code'],
            name=fields['name'],
            color=fields['color'],
            embroidery=fields['embroidery'],
            search=search,
            sizes=list((fields['product'] or {}).get('sizes') or []),
        ))
    choices.sort(key=lambda h: (
        h['contract_name'], h['contract_id'], h['code'], h['name'], h['customer_product_id'],
    ))
    return choices


def build_plan(path, data, table, product_names, *, product_map=None, size_map=None, kid_types=None):
    kid_types = kid_types or {}
    product_map = normalize_product_map(product_map)
    normalized_size = {}
    for key, value in (size_map or {}).items():
        if isinstance(key, str) and key.count('|') >= 2:
            cid_s, code, old = key.split('|', 2)
            normalized_size[(int(cid_s), code, old)] = value
        elif isinstance(key, (list, tuple)) and len(key) == 3:
            normalized_size[(int(key[0]), str(key[1]), str(key[2]))] = value
        else:
            normalized_size[key] = value
    size_map = normalized_size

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
        stored_sizes = load_size_map(c)
        contracts_by_id = {
            int(row['id']): dict(
                id=int(row['id']),
                customer_id=int(row['customer_id']),
                name=row['name'] or '',
                service_type=row['service_type'] or '',
                active=int(row['active']),
            )
            for row in c.execute('SELECT id,customer_id,name,service_type,active FROM contracts')
        }
        line_pairs = {
            (int(row['contract_id']), int(row['customer_product_id']))
            for row in c.execute('SELECT contract_id,customer_product_id FROM contract_lines')
        }
        for (cid, code), hid in stored_products.items():
            product_map.setdefault((cid, '', code), (None, int(hid)))
        for key, value in stored_sizes.items():
            size_map.setdefault(key, value)

        wearers_by_kid = _wearers_by_kid(c)
        existing_barcodes = {r[0] for r in c.execute('SELECT barcode FROM units')}
        existing_keys = {r[0] for r in c.execute("SELECT external_key FROM units WHERE IFNULL(external_key,'')!=''")}
        wearer_contract_names = {}
        for wearer_id, name in c.execute(
            'SELECT wc.wearer_id, ct.name FROM wearer_contracts wc '
            'JOIN contracts ct ON ct.id=wc.contract_id ORDER BY wc.wearer_id, ct.id'
        ):
            wearer_contract_names.setdefault(wearer_id, []).append(name or '')
        contract_products = {}
        for wearer_id, _contract_id, line_hid in c.execute(
            'SELECT wc.wearer_id,wc.contract_id,cl.customer_product_id '
            'FROM wearer_contracts wc JOIN contract_lines cl ON cl.contract_id=wc.contract_id'
        ):
            contract_products.setdefault(wearer_id, set()).add(line_hid)
        customer_names = {cust['id']: cust['name'] for cust in data['customers']}

        deleted = 0
        errors = []
        actions = []
        skip_conflict = 0
        today = date.today().isoformat()
        groups = {}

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
            last_out = legacy.cell_text(cells.get('最終出荷日'))
            discarded = legacy.cell_text(cells.get('廃棄日'))

            if not master:
                errors.append(dict(row=row_no, reason='MasterCodeが空です'))
                continue
            if master in duplicate_masters:
                errors.append(dict(row=row_no, reason='ファイル内でMasterCodeが重複しています'))
                continue
            if not kid:
                errors.append(dict(row=row_no, reason='KIDが空です'))
                continue
            wearer = wearers_by_kid.get(KID_PREFIX + kid)
            if not wearer:
                errors.append(dict(row=row_no, reason='KIDに対応する着用者がありません'))
                continue
            external_key = EXTERNAL_PREFIX + master
            if master in existing_barcodes or external_key in existing_keys:
                skip_conflict += 1
                errors.append(dict(row=row_no, reason='既存のバーコードまたは外部キーと衝突しています'))
                continue
            try:
                wash_count = rental.optional_wash_count('' if wash_raw in (None, '') else wash_raw)
            except ValueError:
                errors.append(dict(row=row_no, reason='洗濯回数が数値ではありません'))
                continue
            try:
                inseam_cm = rental.optional_inseam('' if inseam_raw in (None, '') else inseam_raw)
            except ValueError:
                errors.append(dict(row=row_no, reason='総丈が数値ではありません'))
                continue
            try:
                acquired_date = legacy.as_day(cells.get('登録年月日'), '登録年月日') if acquired not in (None, '') else ''
            except ValueError:
                errors.append(dict(row=row_no, reason='登録年月日が日付として解釈できません'))
                continue
            try:
                discard_date = legacy.as_day(cells.get('廃棄日'), '廃棄日') if discarded not in (None, '') else ''
            except ValueError:
                errors.append(dict(row=row_no, reason='廃棄日が日付として解釈できません'))
                continue
            try:
                issued_fallback = legacy.as_day(cells.get('最終出荷日'), '最終出荷日') if last_out not in (None, '') else ''
            except ValueError:
                issued_fallback = ''
            try:
                returned_fallback = legacy.as_day(cells.get('最終入荷日'), '最終入荷日') if last_in not in (None, '') else ''
            except ValueError:
                returned_fallback = ''

            cid = wearer['customer_id']
            service = kid_service_label(kid_types, kid)
            key = (cid, service, old_product)
            groups.setdefault(key, dict(count=0, old_sizes=set(), rows=[], size_rows={}))
            groups[key]['count'] += 1
            groups[key]['old_sizes'].add(old_size)
            groups[key]['rows'].append(row_no)
            groups[key]['size_rows'].setdefault(old_size, []).append(row_no)

            choice = lookup_choice(product_map, cid, service, old_product)
            contract_id = choice[0] if choice else None
            hid = choice[1] if choice else None
            size = ''
            size_choice = ''
            if hid:
                h = next((x for x in data['handles'] if x['id'] == hid and x['customer_id'] == cid), None)
                p = next((x for x in data['products'] if h and x['id'] == h['product_id']), None)
                if not h or not p:
                    hid = None
                    contract_id = None
                else:
                    size_choice = resolve_size(p, old_size, size_map.get((cid, old_product, old_size)))
                    size = unit_size_from_choice(old_size, size_choice)
                    if size_choice:
                        size_map[(cid, old_product, old_size)] = size_choice

            loan_mode = 'active'
            relabel = False
            status = '待機'
            issued_date = issued_fallback or acquired_date or today
            returned_date = ''
            if discard_date:
                status = '廃棄'
                loan_mode = 'closed'
                returned_date = discard_date
            elif return_flag in ('', '0'):
                loan_mode = 'active'
            elif return_flag == '1':
                loan_mode = 'active'
            elif return_flag == '2':
                loan_mode = 'closed'
                returned_date = returned_fallback or today
            elif return_flag == '3':
                loan_mode = 'active'
                relabel = True
            else:
                errors.append(dict(row=row_no, reason='返却フラグの値が解釈できません'))
                continue

            if hid and size and loan_mode in ('active', 'closed'):
                contract = contracts_by_id.get(contract_id) if contract_id else None
                if contract_id:
                    if (
                        not contract or contract['customer_id'] != cid or not contract['active']
                        or (contract_id, hid) not in line_pairs
                    ):
                        contract_reason = '選んだ契約にこの商品がありません'
                        linked_names = [contract['name']] if contract and contract['customer_id'] == cid else []
                    elif not service_matches(service, contract['service_type']):
                        contract_reason = '選んだ契約が区分と一致しません'
                        linked_names = [contract['name']]
                    else:
                        contract_reason = ''
                        linked_names = []
                else:
                    allowed = contract_products.get(wearer['id']) or set()
                    if wearer['id'] not in wearer_contract_names:
                        contract_reason = '着用者に契約が紐づいていません'
                        linked_names = []
                    elif hid not in allowed:
                        contract_reason = '対応商品が着用者の契約にありません'
                        linked_names = wearer_contract_names[wearer['id']]
                    else:
                        contract_reason = ''
                        linked_names = []
                if contract_reason:
                    errors.append(dict(
                        row=row_no,
                        reason=contract_reason,
                        customer_name=customer_names.get(cid, ''),
                        contract_names=list(linked_names),
                        product_label=import_product_label(data, product_names, old_product, hid),
                    ))
                    continue

            legacy_payload = {
                k: normalize_text(legacy.cell_text(cells.get(k)))
                for k in LEGACY_KEEP
            }
            actions.append(dict(
                row=row_no,
                kind='new',
                ready=bool(hid and size),
                off_master=size_choice == KEEP_OLD_SIZE,
                payload=dict(
                    customer_id=cid,
                    wearer_id=wearer['id'],
                    barcode=master,
                    external_key=external_key,
                    customer_product_id=hid,
                    size=size,
                    branch_no=branch,
                    inseam_cm=inseam_cm,
                    wash_count=wash_count,
                    relabel_needed=relabel,
                    status=status,
                    acquired_date=acquired_date,
                    loan_mode=loan_mode,
                    issued_date=issued_date,
                    returned_date=returned_date,
                    ownership='未確認',
                    notes='',
                    allow_off_master_size=1 if size_choice == KEEP_OLD_SIZE else 0,
                    contract_id=contract_id,
                ),
                legacy=legacy_payload,
            ))

    product_groups = []
    unresolved_products = 0
    unresolved_sizes = 0
    for (cid, service, code), info in sorted(groups.items(), key=lambda x: (x[0][0], x[0][1], x[0][2])):
        choice = lookup_choice(product_map, cid, service, code)
        contract_id = choice[0] if choice else None
        hid = choice[1] if choice else None
        handle = next((x for x in data['handles'] if x['id'] == hid and x['customer_id'] == cid), None) if hid else None
        product = next((x for x in data['products'] if handle and x['id'] == handle['product_id']), None)
        contract = contracts_by_id.get(contract_id) if contract_id else None
        size_choices = []
        if not handle or not product:
            unresolved_products += 1
            hid = None
            contract_id = None
            contract = None
        for old_size in sorted(info['old_sizes']):
            mapped = size_map.get((cid, code, old_size), '')
            resolved = resolve_size(product, old_size, mapped) if product else ''
            if resolved:
                size_map[(cid, code, old_size)] = resolved
            if product and not resolved:
                unresolved_sizes += 1
            stock = list(product.get('sizes') or []) if product else []
            size_choices.append(dict(
                old_size=old_size,
                size=resolved or '',
                needs_pick=bool(product and resolved == KEEP_OLD_SIZE),
                options=stock + ([KEEP_OLD_SIZE] if product else []),
                rows=sorted(info['size_rows'].get(old_size, [])),
            ))
        if hid and contract:
            selected = _choice_label(data, contract, hid)
        else:
            selected = customer_product_label(data, hid) if hid else ''
        product_groups.append(dict(
            customer_id=cid,
            customer_name=customer_names.get(cid, ''),
            service_label=service,
            old_product_code=code,
            old_product_name=product_names.get(code) or '',
            count=info['count'],
            customer_product_id=hid,
            contract_id=contract_id,
            selected_label=selected,
            sizes=size_choices,
        ))

    error_rows = {e['row'] for e in errors}
    import_actions = [a for a in actions if a['ready'] and a['row'] not in error_rows]
    counts = dict(
        rows=len(table),
        deleted=deleted,
        import_new=len(import_actions),
        import_update=0,
        errors=len(errors),
        skip_conflict=skip_conflict,
        unresolved_products=unresolved_products,
        unresolved_sizes=unresolved_sizes,
        off_master_size=sum(1 for a in import_actions if a.get('off_master')),
        product_master_names=len(product_names),
    )
    return dict(
        actions=import_actions,
        errors=[dict(row=item['row'], reason=item['reason']) for item in errors[:200]],
        error_overflow=max(0, len(errors) - 200),
        error_summary=summarize_errors(errors),
        counts=counts,
        product_groups=product_groups,
        product_map={
            product_map_key(cid, service, code): (
                dict(contract_id=choice[0], customer_product_id=choice[1]) if choice[0] else choice[1]
            )
            for (cid, service, code), choice in product_map.items() if choice and choice[1]
        },
        size_map={f'{cid}|{code}|{old}': size for (cid, code, old), size in size_map.items() if size},
        keep_old_size=KEEP_OLD_SIZE,
        can_apply=(
            unresolved_products == 0
            and unresolved_sizes == 0
            and len(import_actions) > 0
        ),
    )


def preview(path, data, body):
    blob, _sheet, table = legacy.read_table(
        body.get('file'), body.get('filename', ''),
        required=REQUIRED_HEADERS, optional=(), preferred_sheet=IDCODE_SHEET, label='識別コードマスタ',
    )
    product_blob, product_info = parse_product_master(body.get('product_file'), body.get('product_filename', ''))
    contract_blob, kid_types = parse_contract_types(body.get('contract_file'), body.get('contract_filename', ''))
    names = (product_info or {}).get('names') or {}
    plan = build_plan(
        path, data, table, names,
        product_map=body.get('product_map'),
        size_map=body.get('size_map'),
        kid_types=kid_types,
    )
    plan.pop('actions', None)
    plan['file_hash'] = legacy.file_hash(blob)
    plan['product_file_hash'] = legacy.file_hash(product_blob) if product_blob else ''
    plan['contract_file_hash'] = legacy.file_hash(contract_blob) if contract_blob else ''
    plan['max_bytes'] = legacy.MAX_BYTES
    with rental.connection(path) as c:
        plan['handles'] = load_contract_choices(c, data)
    return plan


def backup_rental(path, backup_dir):
    from migration import _online_backup
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    dest = backup_dir / f'rental-before-idcode-import-{stamp}.sqlite3'
    _online_backup(path, dest)
    return str(dest)


def _insert_unit_and_loan(c, data, user, item):
    payload = item['payload']
    cid = payload['customer_id']
    h, p = rental.handle(
        data, cid, payload['customer_product_id'], payload['size'],
        allow_off_master_size=bool(payload.get('allow_off_master_size')),
    )
    now = datetime.now().isoformat(timespec='seconds')
    unit_id = c.execute(
        'INSERT INTO units(customer_id,asset_code,barcode,customer_product_id,product_id,size,status,acquired_date,notes,'
        'version,created_at,updated_at,external_key,ownership,inseam_cm,wash_count,branch_no,relabel_needed) '
        'VALUES(?,?,?,?,?,?,?,?,?,1,?,?,?,?,?,?,?,?)',
        (
            cid, 'PENDING', payload['barcode'], h['id'], p['id'], payload['size'], payload['status'],
            payload.get('acquired_date') or '', payload.get('notes') or '', now, now, payload['external_key'],
            payload.get('ownership') or '未確認', payload.get('inseam_cm'), int(payload.get('wash_count') or 0),
            payload.get('branch_no') or '', int(bool(payload.get('relabel_needed'))),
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
    if chosen:
        contract_id = int(chosen)
        contract = rental.existing(c, 'contracts', contract_id, data)
        if contract['customer_id'] != cid:
            raise ValueError('同じ顧客の契約を選択してください。')
        if not c.execute(
            'SELECT 1 FROM contract_lines WHERE contract_id=? AND customer_product_id=?',
            (contract_id, h['id']),
        ).fetchone():
            raise ValueError('選んだ契約にこの商品がありません')
    else:
        links = [r[0] for r in c.execute('SELECT contract_id FROM wearer_contracts WHERE wearer_id=?', (wearer['id'],))]
        contract_id = None
        for kid in links:
            if c.execute(
                'SELECT 1 FROM contract_lines WHERE contract_id=? AND customer_product_id=?',
                (kid, h['id']),
            ).fetchone():
                contract_id = kid
                break
        if contract_id is None:
            raise ValueError('対応商品が着用者の契約にありません')
        contract = rental.existing(c, 'contracts', contract_id, data)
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
            cid, unit_id, wearer['id'], contract_id, payload.get('issued_date') or date.today().isoformat(),
            returned, json.dumps(snapshot, ensure_ascii=False), '', now, now, relation,
        ),
    ).lastrowid
    rental.emit(c, cid, 'loan', loan_id, '取込', user, dict(unit_id=unit_id, wearer_id=wearer['id'], contract_id=contract_id))
    c.execute(
        'INSERT OR IGNORE INTO wearer_contracts(wearer_id,contract_id) VALUES(?,?)',
        (wearer['id'], contract_id),
    )
    c.execute(
        'UPDATE wearers SET contract_id=? WHERE id=? AND contract_id IS NULL',
        (contract_id, wearer['id']),
    )
    return unit_id


def apply(path, data, user, body, *, backup_dir):
    if body.get('confirm') is not True:
        raise ValueError('プレビューを確認してから取り込んでください。')
    blob, _sheet, table = legacy.read_table(
        body.get('file'), body.get('filename', ''),
        required=REQUIRED_HEADERS, optional=(), preferred_sheet=IDCODE_SHEET, label='識別コードマスタ',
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
    plan = build_plan(
        path, data, table, names,
        product_map=body.get('product_map'), size_map=body.get('size_map'), kid_types=kid_types,
    )
    if plan['counts']['unresolved_products'] or plan['counts']['unresolved_sizes']:
        raise ValueError('商品またはサイズの対応が未設定です。')
    expected = body.get('expected') or {}
    for key in ('import_new', 'import_update', 'errors'):
        if expected.get(key) != plan['counts'].get(key):
            raise ValueError('プレビューと内容が変わりました。もう一度プレビューしてください。')
    actions = plan['actions']
    if not actions:
        return dict(
            ok=True, saved=0, counts=plan['counts'], file_hash=digest,
            product_file_hash=product_digest, contract_file_hash=contract_digest, backup='',
        )

    backup_path = backup_rental(path, backup_dir)
    with rental.connection(path) as c:
        c.execute('BEGIN IMMEDIATE')
        try:
            for item in actions:
                _insert_unit_and_loan(c, data, user, item)
            # persist maps from body
            product_map = {}
            for key, value in (body.get('product_map') or {}).items():
                parsed = parse_product_key(key)
                choice = parse_choice(value)
                if parsed and choice:
                    cid, _service, code = parsed
                    product_map[(cid, code)] = choice[1]
            size_map = {}
            for key, size in (body.get('size_map') or {}).items():
                if isinstance(key, str) and key.count('|') >= 2:
                    cid_s, code, old = key.split('|', 2)
                    size_map[(int(cid_s), code, old)] = size
            save_maps(c, product_map, size_map)
            c.commit()
        except Exception:
            c.rollback()
            raise
    return dict(
        ok=True, saved=len(actions), counts=plan['counts'], file_hash=digest,
        product_file_hash=product_digest, contract_file_hash=contract_digest, backup=backup_path,
    )
