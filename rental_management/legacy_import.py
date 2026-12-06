"""旧契約マスタ（Excel／CSV）から着用者を取り込む。個体バーコード・貸与は対象外。"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import re
import sqlite3
import unicodedata
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

import department_excel as excel
from auth import has_owner_power
from rental_management import service as rental

MAX_BYTES = 8_000_000
MAX_ROWS = 20_000
SHEET_NAME = 'dbo_M_契約マスタ'
EXTERNAL_PREFIX = 'oldkid:'
REQUIRED_HEADERS = ('KID', '顧客コード', '個人コード', '個人名')
OPTIONAL_HEADERS = (
    '契約区分', '部署名', 'セットコード', 'データ作成日', 'データ更新日',
    'レンタル開始日', 'レンタル終了日', 'ネームラベル出力名', '退社フラグ',
    '特記事項', '移動先', '削除フラグ',
)
SERVICE_MAP = {
    'P': ('レンタル',),
    'R': ('リース',),
    'O': ('CL', 'クリーニングのみ'),
}
DELETED = frozenset({'1', 'true', '削除'})
COLOR_RE = re.compile(r'(バーコード|ネーム)\s*[:：]\s*(\S+)')
LEADING_DIGITS = re.compile(r'^(\d+)')


def can_import(user, view_as=None):
    return bool(user) and has_owner_power(user) and not view_as


def file_hash(blob):
    return hashlib.sha256(blob).hexdigest()


def _decode_csv(blob):
    for enc in ('utf-8-sig', 'cp932'):
        try:
            return blob.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValueError('CSVを読み取れませんでした。文字コード（UTF-8・Shift_JIS）を確認してください。')


def decode_upload(raw, filename=''):
    try:
        if not isinstance(raw, str) or len(raw) > 11_000_000:
            raise ValueError()
        blob = base64.b64decode(raw, validate=True)
        if len(blob) > MAX_BYTES:
            raise ValueError()
    except Exception as error:
        raise ValueError('ファイルを読み取れませんでした。形式・容量（8MB以下）を確認してください。') from error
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


def employee_from_personal(personal):
    text = unicodedata.normalize('NFKC', str(personal or '')).strip()
    m = LEADING_DIGITS.match(text)
    if not m:
        return None
    return m.group(1)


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


def _header_map(values):
    mapping = {}
    for idx, value in enumerate(values):
        key = excel.normalized(value)
        if key and key not in mapping:
            mapping[key] = idx
    return mapping


def _row_cells(values, header):
    cells = {}
    for key in list(REQUIRED_HEADERS) + list(OPTIONAL_HEADERS):
        idx = header.get(key)
        cells[key] = values[idx] if idx is not None and idx < len(values) else ''
    return cells


def _xlsx_table(blob):
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(blob), read_only=True, data_only=True)
    try:
        candidates = []
        preferred = None
        for name in wb.sheetnames:
            sheet = wb[name]
            rows = list(sheet.iter_rows(values_only=True))
            if not rows:
                continue
            header = _header_map(rows[0])
            if not all(k in header for k in REQUIRED_HEADERS):
                continue
            table = []
            for n, values in enumerate(rows[1:], start=2):
                if values is None or not any(v not in (None, '') for v in values):
                    continue
                table.append((n, _row_cells(list(values), header)))
            entry = (name, table)
            if name == SHEET_NAME:
                preferred = entry
            candidates.append(entry)
        if preferred:
            return preferred
        if len(candidates) == 1:
            return candidates[0]
        raise ValueError('「KID」「顧客コード」「個人コード」「個人名」のあるシートを1つ含むExcelを選んでください。')
    finally:
        wb.close()


def _csv_table(blob):
    lines = list(csv.reader(io.StringIO(_decode_csv(blob))))
    if not lines:
        raise ValueError('CSVが空です。')
    header = _header_map(lines[0])
    if not all(k in header for k in REQUIRED_HEADERS):
        raise ValueError('「KID」「顧客コード」「個人コード」「個人名」の列があるファイルを選んでください。')
    table = []
    for n, line in enumerate(lines[1:], start=2):
        if not any(str(v).strip() for v in line):
            continue
        table.append((n, _row_cells(line, header)))
    return 'csv', table


def read_table(raw, filename=''):
    blob, kind = decode_upload(raw, filename)
    try:
        sheet, table = _xlsx_table(blob) if kind == 'xlsx' else _csv_table(blob)
    except ValueError:
        raise
    except Exception as error:
        raise ValueError('ファイルを読み取れませんでした。形式・容量を確認してください。') from error
    if len(table) > MAX_ROWS:
        raise ValueError('取り込みは2万行以内のファイルで行ってください。')
    if not table:
        raise ValueError('取り込むデータ行がありません。')
    return blob, sheet, table


def remembered_map(path):
    with rental.connection(path) as c:
        return {r['old_code']: int(r['customer_id']) for r in c.execute('SELECT old_code,customer_id FROM legacy_import_customer_map')}


def save_customer_map(c, mapping):
    now = datetime.now().isoformat(timespec='seconds')
    for old_code, customer_id in mapping.items():
        if customer_id is None:
            continue
        c.execute(
            'INSERT INTO legacy_import_customer_map(old_code,customer_id,updated_at) VALUES(?,?,?) '
            'ON CONFLICT(old_code) DO UPDATE SET customer_id=excluded.customer_id,updated_at=excluded.updated_at',
            (old_code, int(customer_id), now),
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


def match_contract(c, data, customer_id, department, service_types):
    if not department:
        return None, 'no_department'
    if not service_types:
        return None, 'unknown_type'
    key = excel.normalized(department).casefold()
    hits = []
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
        row = c.execute(
            'SELECT id FROM contracts WHERE source_ref=? AND customer_id=? AND active=1',
            (entry['ref'], customer_id),
        ).fetchone()
        if row:
            hits.append(int(row['id']))
    uniq = list(dict.fromkeys(hits))
    if len(uniq) == 1:
        return uniq[0], None
    if not uniq:
        return None, 'no_match'
    return None, 'ambiguous'


def _suggest_customer_id(old_code, customers, remembered):
    if old_code in remembered:
        cid = remembered[old_code]
        if any(x['id'] == cid for x in customers):
            return cid
    code_key = excel.normalized(old_code).casefold()
    matches = [x['id'] for x in customers if excel.normalized(x.get('customerCode')).casefold() == code_key and code_key]
    if len(matches) == 1:
        return matches[0]
    return None


def _normalize_customer_map(raw_map, old_codes, customers):
    allowed = {int(x['id']) for x in customers}
    result = {}
    raw_map = raw_map if isinstance(raw_map, dict) else {}
    for code in old_codes:
        if code not in raw_map:
            result[code] = None
            continue
        value = raw_map[code]
        if value in (None, '', 'null', 'skip'):
            result[code] = None
            continue
        try:
            cid = int(value)
        except (TypeError, ValueError) as error:
            raise ValueError('旧顧客コードの対応先を確認してください。') from error
        if cid not in allowed:
            raise ValueError('旧顧客コードの対応先を確認してください。')
        result[code] = cid
    return result


def build_plan(path, data, table, *, customer_map=None, existing_kid_policy='skip'):
    if existing_kid_policy not in ('skip', 'update'):
        raise ValueError('既存KIDの扱いを確認してください。')
    customers = data.get('customers') or []
    remembered = remembered_map(path)
    old_codes = []
    seen_codes = set()
    for _, cells in table:
        code = cell_text(cells.get('顧客コード'))
        if code and code not in seen_codes:
            seen_codes.add(code)
            old_codes.append(code)
    if customer_map is None:
        customer_map = {code: _suggest_customer_id(code, customers, remembered) for code in old_codes}
    else:
        customer_map = _normalize_customer_map(customer_map, old_codes, customers)

    errors = []
    actions = []
    deleted = 0
    skip_existing = 0
    skip_unmapped = 0
    unknown_types = Counter()
    notes_split = Counter()
    contract_miss = Counter()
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
        employee_code = employee_from_personal(cells.get('個人コード'))
        if target_cid is not None and employee_code:
            employee_rows.setdefault((target_cid, employee_code), []).append(row_no)
    duplicate_kids = {kid for kid, n in kid_counts.items() if n > 1}
    duplicate_employees = {key for key, rows in employee_rows.items() if len(rows) > 1}

    with rental.connection(path) as c:
        for row_no, cells in table:
            if is_deleted(cells.get('削除フラグ')):
                deleted += 1
                continue

            kid = cell_text(cells.get('KID'))
            old_code = cell_text(cells.get('顧客コード'))
            personal = cell_text(cells.get('個人コード'))
            name = cell_text(cells.get('個人名'))
            department = cell_text(cells.get('部署名'))
            service_code = cell_text(cells.get('契約区分'))
            set_code = cell_text(cells.get('セットコード'))
            move_to = cell_text(cells.get('移動先'))
            name_label = cell_text(cells.get('ネームラベル出力名'))

            if not kid:
                errors.append(dict(row=row_no, reason='KIDが空です'))
                continue
            if kid in duplicate_kids:
                errors.append(dict(row=row_no, reason='ファイル内でKIDが重複しています'))
                continue

            if not name:
                errors.append(dict(row=row_no, reason='個人名が空です'))
                continue

            employee_code = employee_from_personal(personal)
            if not employee_code:
                errors.append(dict(row=row_no, reason='個人コードから管理番号を取れません'))
                continue

            try:
                left = parse_left_flag(cells.get('退社フラグ'))
            except ValueError:
                errors.append(dict(row=row_no, reason='退社フラグの値が解釈できません'))
                continue

            try:
                service_start = as_day(cells.get('レンタル開始日'), 'レンタル開始日')
            except ValueError:
                errors.append(dict(row=row_no, reason='レンタル開始日が日付として解釈できません'))
                continue

            try:
                end_date = as_day(cells.get('レンタル終了日'), 'レンタル終了日')
            except ValueError:
                errors.append(dict(row=row_no, reason='レンタル終了日が日付として解釈できません'))
                continue

            now = datetime.now().isoformat(timespec='seconds')
            try:
                created_at = as_stamp(cells.get('データ作成日'), 'データ作成日', now)
                updated_at = as_stamp(cells.get('データ更新日'), 'データ更新日', now)
            except ValueError:
                errors.append(dict(row=row_no, reason='作成日または更新日が解釈できません'))
                continue

            target_cid = customer_map.get(old_code)
            if target_cid is None:
                skip_unmapped += 1
                continue

            if (target_cid, employee_code) in duplicate_employees:
                errors.append(dict(row=row_no, reason='同じ会社内で管理番号が重複しています'))
                continue

            existing = find_by_kid(c, kid)
            if existing:
                if existing['customer_id'] != target_cid:
                    errors.append(dict(row=row_no, reason='既存の着用者と顧客が一致しません'))
                    continue
                if existing_kid_policy == 'skip':
                    skip_existing += 1
                    continue

            clash = c.execute(
                'SELECT id,external_key FROM wearers WHERE customer_id=? AND employee_code=?',
                (target_cid, employee_code),
            ).fetchone()
            if clash:
                same = existing and clash['id'] == existing['id']
                if not same:
                    errors.append(dict(row=row_no, reason='既存の着用者と管理番号が衝突しています'))
                    continue

            if not service_code:
                service_types = ()
            elif service_code.upper() in SERVICE_MAP:
                service_types = SERVICE_MAP[service_code.upper()]
            else:
                unknown_types[service_code] += 1
                service_types = ()

            contract_id = None
            miss = None
            if service_types:
                contract_id, miss = match_contract(c, data, target_cid, department, service_types)
            elif department:
                miss = 'unknown_type' if service_code else 'no_match'
            elif not department:
                miss = 'no_department'
            if miss:
                contract_miss[miss] += 1

            notes = split_notes(cells.get('特記事項'))
            for key, used in notes['flags'].items():
                if used:
                    notes_split[key] += 1

            status = '退職' if left else '在籍'
            left_date = ''
            if left:
                left_date = end_date
            elif end_date:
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
                site_id=None,
                contract_ids=[contract_id] if contract_id else [],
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

    old_customers = [
        dict(
            old_code=code,
            count=sum(1 for _, cells in table if cell_text(cells.get('顧客コード')) == code and not is_deleted(cells.get('削除フラグ'))),
            suggested_customer_id=_suggest_customer_id(code, customers, remembered),
            mapped_customer_id=customer_map.get(code),
        )
        for code in old_codes
    ]
    counts = dict(
        rows=len(table),
        deleted=deleted,
        import_new=sum(1 for a in actions if a['kind'] == 'new'),
        import_update=sum(1 for a in actions if a['kind'] == 'update'),
        skip_existing_kid=skip_existing,
        skip_unmapped_customer=skip_unmapped,
        errors=len(errors),
        end_date_ignored_active=end_date_ignored,
    )
    return dict(
        actions=actions,
        errors=errors[:200],
        counts=counts,
        unknown_service_types=[{'value': k, 'count': v} for k, v in sorted(unknown_types.items(), key=lambda x: (-x[1], x[0]))],
        old_customers=old_customers,
        customer_map=customer_map,
        notes_split=dict(notes_split),
        contract_miss=dict(contract_miss),
        existing_kid_policy=existing_kid_policy,
        customers=[{'id': x['id'], 'name': x['name'], 'customerCode': x.get('customerCode') or ''} for x in customers],
    )


def preview(path, data, body):
    blob, _sheet, table = read_table(body.get('file'), body.get('filename', ''))
    plan = build_plan(
        path,
        data,
        table,
        customer_map=body.get('customer_map'),
        existing_kid_policy=body.get('existing_kid_policy') or 'skip',
    )
    plan.pop('actions', None)
    plan['file_hash'] = file_hash(blob)
    plan['max_bytes'] = MAX_BYTES
    return plan


def backup_rental(path, backup_dir):
    from migration import _online_backup
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    dest = backup_dir / f'rental-before-legacy-import-{stamp}.sqlite3'
    _online_backup(path, dest)
    return str(dest)


def apply(path, data, user, body, *, backup_dir):
    if body.get('confirm') is not True:
        raise ValueError('プレビューを確認してから取り込んでください。')
    blob, _sheet, table = read_table(body.get('file'), body.get('filename', ''))
    digest = file_hash(blob)
    expected_hash = body.get('file_hash')
    if not isinstance(expected_hash, str) or expected_hash != digest:
        raise ValueError('ファイルがプレビュー時と違います。もう一度プレビューしてください。')
    policy = body.get('existing_kid_policy') or 'skip'
    plan = build_plan(path, data, table, customer_map=body.get('customer_map'), existing_kid_policy=policy)
    expected = body.get('expected') or {}
    for key in ('import_new', 'import_update', 'errors'):
        if expected.get(key) != plan['counts'].get(key):
            raise ValueError('プレビューと内容が変わりました。もう一度プレビューしてください。')
    actions = plan['actions']
    if not actions:
        return dict(ok=True, saved=0, counts=plan['counts'], file_hash=digest, backup='')

    backup_path = backup_rental(path, backup_dir)
    with rental.connection(path) as c:
        c.execute('BEGIN IMMEDIATE')
        try:
            for item in actions:
                rental.import_wearer_on_connection(
                    c,
                    data,
                    user,
                    item['payload'],
                    created_at=item['created_at'],
                    updated_at=item['updated_at'],
                    legacy=item['legacy'],
                )
            mapped = {k: v for k, v in (plan.get('customer_map') or {}).items() if v is not None}
            save_customer_map(c, mapped)
            c.commit()
        except sqlite3.IntegrityError as error:
            c.rollback()
            raise ValueError('管理番号・KID・外部キーが重複していないか確認してください。') from error
        except Exception:
            c.rollback()
            raise
    return dict(ok=True, saved=len(actions), counts=plan['counts'], file_hash=digest, backup=backup_path)
