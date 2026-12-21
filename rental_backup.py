"""ユニフォーム管理を顧客1社だけ ZIP で抽出・取り込む。

抽出するもの（指定した customer_id だけ）:
  rental.sqlite3 の着用者・個体・貸与・履歴・legacy 対応表
  instructions.sqlite3 の customer_product_display_names

取り出さないもの:
  contracts / contract_lines / contract_custom_lines（受け側で再同期する）
  指示書・在庫・顧客台帳・他顧客のあらゆる行

契約の id は PC ごとに違う。ZIP には contracts.source_ref を一緒に書き、
取り込み時は common_contracts.synchronize のあと source_ref で受け側の id に付け替える。
"""
from __future__ import annotations

import json
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path

import common_contracts
import migration
import product_display
import rental_management

FORMAT = 'rental-customer-backup'
FORMAT_VERSION = 1
RENTAL_DB_NAME = 'rental.sqlite3'
MAX_UNCOMPRESSED = 400_000_000

# 顧客IDで絞る表（この順は削除時の子→親とは別に、書き出し順）
CUSTOMER_TABLES = (
    'wearers',
    'units',
    'loans',
    'events',
    'legacy_idcode_product_map',
    'legacy_idcode_size_map',
    'legacy_idcode_product_site_map',
    'legacy_idcode_size_site_map',
    'legacy_idcode_product_service_map',
    'legacy_idcode_product_site_service_map',
    'legacy_idcode_site_split_service',
    'legacy_idcode_skipped_records',
    'legacy_import_customer_map',
)

# 親の id で紐づく表
CHILD_TABLES = (
    'wearer_contracts',
    'wearer_legacy',
    'unit_legacy',
    'legacy_import_department_name_map',
)

# 取り込み時に id を振り直す表（他顧客の id と重ならないようにする）
SURROGATE_ID = {
    'wearers': 'id',
    'units': 'id',
    'loans': 'id',
    'events': 'id',
    'legacy_idcode_skipped_records': 'id',
}

CONTRACT_ID_TABLES = {
    'wearers',
    'wearer_contracts',
    'loans',
    'legacy_idcode_product_map',
    'legacy_idcode_product_site_map',
    'legacy_idcode_product_service_map',
    'legacy_idcode_product_site_service_map',
}

# loans.contract_id は NOT NULL。付け替えできない貸与は入れない（警告済み）。
REQUIRED_CONTRACT = {'loans', 'wearer_contracts'}

EVENT_ID_MAP = {
    'wearer': 'wearers',
    'wearers': 'wearers',
    'unit': 'units',
    'units': 'units',
    'loan': 'loans',
    'loans': 'loans',
    'contract': 'contracts',
    'contracts': 'contracts',
}

COUNT_KEYS = ('wearers', 'units', 'loans', 'events', 'displayNames')

# 他顧客と重なると入れられない、データベース全体で一意の列
GLOBAL_UNIQUES = (
    ('units', 'barcode', '個体のバーコード'),
    ('units', 'asset_code', '個体の資産コード'),
    ('units', 'external_key', '個体の外部キー'),
    ('wearers', 'external_key', '着用者の外部キー'),
)


class RentalBackupError(Exception):
    pass


def _now_stamp():
    return datetime.now().strftime('%Y%m%d-%H%M%S')


def _iso_now():
    return datetime.now().isoformat(timespec='seconds')


def _paths(data_dir):
    root = Path(data_dir)
    return root, root / RENTAL_DB_NAME, root / migration.INSTRUCTIONS_DB, root / migration.STOCK_DB


def _connect(path, *, write=False):
    if write:
        return sqlite3.connect(str(path), timeout=30, isolation_level=None)
    uri = Path(path).resolve().as_uri() + '?mode=ro'
    return sqlite3.connect(uri, uri=True, timeout=30)


def _table_exists(c, name):
    return c.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


def _cols(c, table):
    return list(c.execute(f'PRAGMA table_info("{table}")'))


def _customer_id(value, what='顧客'):
    if isinstance(value, bool) or value in (None, ''):
        raise RentalBackupError(f'{what}を指定してください。')
    if isinstance(value, int):
        number = value
    elif isinstance(value, str) and value.strip().isdigit():
        number = int(value.strip())
    else:
        raise RentalBackupError(f'{what}の指定が正しくありません。')
    if number <= 0:
        raise RentalBackupError(f'{what}の指定が正しくありません。')
    return number


def _rows(c, sql, args=()):
    cur = c.execute(sql, args)
    names = [d[0] for d in cur.description]
    out = []
    for raw in cur.fetchall():
        item = {}
        for name, value in zip(names, raw):
            if isinstance(value, bytes):
                raise RentalBackupError('バックアップに含められないデータがあります。')
            item[name] = value
        out.append(item)
    return out


def _nonempty(value):
    return value not in (None, '')


def _locked():
    class _Guard:
        def __enter__(self):
            self.acquired = False
            migration._enter_busy()
            self.acquired = True
            return self

        def __exit__(self, exc_type, exc, tb):
            if self.acquired:
                migration._leave_busy()
            return False
    return _Guard()


# ---------------------------------------------------------------- customers

def list_customers(data_dir):
    """在庫の顧客一覧と、ユニフォーム管理の着用者数・個体数・表示名件数。"""
    _, rental_path, desk_path, stock_path = _paths(data_dir)
    if not stock_path.is_file():
        raise RentalBackupError('在庫の顧客一覧を読めません。')
    stock = _connect(stock_path)
    try:
        if not _table_exists(stock, 'customers'):
            raise RentalBackupError('在庫の顧客一覧を読めません。')
        customers = [
            {'id': row[0], 'name': row[1] or '', 'wearers': 0, 'units': 0, 'displayNames': 0}
            for row in stock.execute('SELECT id, name FROM customers ORDER BY name, id')
        ]
    finally:
        stock.close()
    by_id = {row['id']: row for row in customers}
    if rental_path.is_file():
        rental = _connect(rental_path)
        try:
            for table, key in (('wearers', 'wearers'), ('units', 'units')):
                if not _table_exists(rental, table):
                    continue
                for cid, n in rental.execute(f'SELECT customer_id, COUNT(*) FROM "{table}" GROUP BY customer_id'):
                    if cid in by_id:
                        by_id[cid][key] = n
        finally:
            rental.close()
    if desk_path.is_file():
        desk = _connect(desk_path)
        try:
            if _table_exists(desk, 'customer_product_display_names'):
                for cid, n in desk.execute(
                    'SELECT customer_id, COUNT(*) FROM customer_product_display_names GROUP BY customer_id'
                ):
                    if cid in by_id:
                        by_id[cid]['displayNames'] = n
        finally:
            desk.close()
    return {'customers': customers}


def _stock_customer(stock_path, customer_id):
    if not Path(stock_path).is_file():
        raise RentalBackupError('このパソコンの在庫データベースがありません。取り込みを中止しました。')
    stock = _connect(stock_path)
    try:
        if not _table_exists(stock, 'customers'):
            raise RentalBackupError('このパソコンの在庫に顧客一覧がありません。取り込みを中止しました。')
        row = stock.execute('SELECT id, name FROM customers WHERE id=?', (customer_id,)).fetchone()
    finally:
        stock.close()
    if not row:
        raise RentalBackupError(f'このパソコンの在庫に顧客ID {customer_id} がありません。取り込みを中止しました。')
    return {'id': row[0], 'name': row[1] or ''}


# ------------------------------------------------------------------- export

def _site_ids(wearers, customer_map):
    found = set()
    for row in wearers:
        site = str(row.get('site_id') or '').strip()
        if site:
            found.add(site)
    for row in customer_map:
        site = str(row.get('site_id') or '').strip()
        if site:
            found.add(site)
    return found


def _load_customer(rental_path, desk_path, customer_id):
    if not Path(rental_path).is_file():
        raise RentalBackupError('ユニフォーム管理のデータベースがありません。')
    rental = _connect(rental_path)
    try:
        if not _table_exists(rental, 'wearers'):
            raise RentalBackupError('ユニフォーム管理のデータベースを読めません。')
        tables = {}
        for name in CUSTOMER_TABLES:
            if not _table_exists(rental, name):
                tables[name] = []
                continue
            tables[name] = _rows(rental, f'SELECT * FROM "{name}" WHERE customer_id=? ORDER BY rowid', (customer_id,))
        wearer_ids = [row['id'] for row in tables['wearers']]
        unit_ids = [row['id'] for row in tables['units']]
        tables['wearer_contracts'] = _select_in(
            rental, 'wearer_contracts', 'wearer_id', wearer_ids, 'wearer_id, contract_id')
        tables['wearer_legacy'] = _select_in(
            rental, 'wearer_legacy', 'wearer_id', wearer_ids, 'wearer_id')
        tables['unit_legacy'] = _select_in(
            rental, 'unit_legacy', 'unit_id', unit_ids, 'unit_id')
        sites = _site_ids(tables['wearers'], tables['legacy_import_customer_map'])
        tables['legacy_import_department_name_map'] = _select_in(
            rental, 'legacy_import_department_name_map', 'site_id', list(sites),
            'site_id, old_code, original_key')
        contract_ids = set()
        for name in CONTRACT_ID_TABLES:
            for row in tables.get(name) or []:
                if _nonempty(row.get('contract_id')):
                    contract_ids.add(int(row['contract_id']))
        contracts = _select_in(
            rental, 'contracts', 'id', sorted(contract_ids), 'id',
            columns='id, customer_id, source_ref, name')
    finally:
        rental.close()
    display_names = []
    if Path(desk_path).is_file():
        desk = _connect(desk_path)
        try:
            if _table_exists(desk, 'customer_product_display_names'):
                display_names = _rows(
                    desk,
                    'SELECT customer_id, customer_product_id, display_name, updated_at '
                    'FROM customer_product_display_names WHERE customer_id=? ORDER BY customer_product_id',
                    (customer_id,))
        finally:
            desk.close()
    return tables, contracts, display_names


def _counts_from_tables(tables, display_names):
    return {
        'wearers': len(tables.get('wearers') or []),
        'units': len(tables.get('units') or []),
        'loans': len(tables.get('loans') or []),
        'events': len(tables.get('events') or []),
        'displayNames': len(display_names or []),
    }


def export_customer(data_dir, customer_id, *, actor=None):
    """顧客1社の ZIP を data/backups/ に作り、Path を返す。"""
    customer_id = _customer_id(customer_id)
    root, rental_path, desk_path, stock_path = _paths(data_dir)
    with _locked():
        customer = _stock_customer(stock_path, customer_id)
        tables, contracts, display_names = _load_customer(rental_path, desk_path, customer_id)
        folder = root / 'backups'
        folder.mkdir(parents=True, exist_ok=True)
        dest = _unique_path(folder, f'rental-customer-{customer_id}-{_now_stamp()}.zip')
        manifest = {
            'format': FORMAT,
            'format_version': FORMAT_VERSION,
            'customer_id': customer_id,
            'customer_name': customer['name'],
            'created_at': _iso_now(),
            'created_by': (actor or {}).get('login') or '',
            'contracts': [
                {
                    'id': row['id'],
                    'customer_id': row.get('customer_id'),
                    'source_ref': row.get('source_ref') or '',
                    'name': row.get('name') or '',
                }
                for row in contracts
            ],
            'counts': _counts_from_tables(tables, display_names),
        }
        try:
            with zipfile.ZipFile(dest, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=1))
                for name, rows in tables.items():
                    zf.writestr(f'tables/{name}.json', json.dumps(rows, ensure_ascii=False))
                zf.writestr('display_names.json', json.dumps(display_names, ensure_ascii=False))
        except Exception:
            try:
                dest.unlink()
            except OSError:
                pass
            raise
        return dest


def _unique_path(folder, name):
    dest = folder / name
    if not dest.exists():
        return dest
    stem = dest.stem
    suffix = dest.suffix
    n = 2
    while True:
        candidate = folder / f'{stem}-{n}{suffix}'
        if not candidate.exists():
            return candidate
        n += 1


# -------------------------------------------------------------------- read

_ALLOWED_TABLES = set(CUSTOMER_TABLES) | set(CHILD_TABLES)


def _member_name(name):
    text = str(name or '')
    if text.endswith('/') or '\\' in text:
        raise RentalBackupError('ZIPに不正なパスが含まれています。')
    try:
        safe = migration._safe_zip_name(text)
    except migration.MigrationError as e:
        raise RentalBackupError('ZIPに不正なパスが含まれています。') from e
    if safe == 'manifest.json' or safe == 'display_names.json':
        return safe
    if safe.startswith('tables/') and safe.count('/') == 1 and safe.endswith('.json'):
        table = safe[len('tables/'):-len('.json')]
        if table in _ALLOWED_TABLES:
            return safe
    raise RentalBackupError('ZIPに想定外のファイルが含まれています。')


def _read_zip(zip_path):
    try:
        zf = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile as e:
        raise RentalBackupError('ZIPを読めませんでした。') from e
    with zf:
        infos = zf.infolist()
        names = []
        total = 0
        for info in infos:
            if info.flag_bits & 0x1:
                raise RentalBackupError('暗号化されたZIPは取り込めません。')
            safe = _member_name(info.filename)
            names.append(safe)
            total += info.file_size
            if info.file_size > MAX_UNCOMPRESSED or total > MAX_UNCOMPRESSED:
                raise RentalBackupError('ZIPが大きすぎます。')
        if len(names) != len(set(names)):
            raise RentalBackupError('ZIPに同じ名前のファイルが複数あります。')
        if 'manifest.json' not in names:
            raise RentalBackupError('ユニフォーム管理のバックアップではありません（manifest.json がありません）。')
        try:
            manifest = json.loads(zf.read('manifest.json').decode('utf-8'))
        except (UnicodeError, json.JSONDecodeError) as e:
            raise RentalBackupError('manifest.json を読めませんでした。') from e
        if not isinstance(manifest, dict) or manifest.get('format') != FORMAT:
            raise RentalBackupError('ユニフォーム管理のバックアップではありません。')
        try:
            version = int(manifest.get('format_version') or 0)
        except (TypeError, ValueError) as e:
            raise RentalBackupError('バックアップの形式が不明です。') from e
        if version != FORMAT_VERSION:
            if version > FORMAT_VERSION:
                raise RentalBackupError('このPCのアプリより新しい形式のZIPです。アプリを更新してから取り込んでください。')
            raise RentalBackupError('バックアップの形式が不明です。')
        customer_id = _customer_id(manifest.get('customer_id'), 'バックアップの顧客')
        manifest['customer_id'] = customer_id
        tables = {name: [] for name in _ALLOWED_TABLES}
        for safe in names:
            if not safe.startswith('tables/'):
                continue
            table = safe[len('tables/'):-len('.json')]
            tables[table] = _read_json_rows(zf, safe, table)
        display_names = _read_json_rows(zf, 'display_names.json', 'customer_product_display_names') if 'display_names.json' in names else []
    _check_customer_scope(customer_id, tables, display_names)
    return manifest, tables, display_names


def _read_json_rows(zf, name, label):
    try:
        data = json.loads(zf.read(name).decode('utf-8'))
    except KeyError:
        return []
    except (UnicodeError, json.JSONDecodeError) as e:
        raise RentalBackupError(f'{label} のデータを読めませんでした。') from e
    if not isinstance(data, list) or any(not isinstance(row, dict) for row in data):
        raise RentalBackupError(f'{label} のデータの形が正しくありません。')
    return data


def _check_customer_scope(customer_id, tables, display_names):
    for name in CUSTOMER_TABLES:
        for row in tables.get(name) or []:
            if _customer_id_of(row) != customer_id:
                raise RentalBackupError('ZIPに、指定された顧客以外のデータが含まれています。')
    for row in display_names:
        if _customer_id_of(row) != customer_id:
            raise RentalBackupError('ZIPに、指定された顧客以外の表示名が含まれています。')
        try:
            hid = int(row.get('customer_product_id'))
        except (TypeError, ValueError) as e:
            raise RentalBackupError('会社専用の商品表示名を確認できません。') from e
        if hid <= 0 or not str(row.get('display_name') or '').strip():
            raise RentalBackupError('会社専用の商品表示名を確認できません。')
    wearer_ids = {int(row['id']) for row in tables.get('wearers') or [] if _nonempty(row.get('id'))}
    unit_ids = {int(row['id']) for row in tables.get('units') or [] if _nonempty(row.get('id'))}
    for row in tables.get('wearer_contracts') or []:
        if int(row.get('wearer_id') or 0) not in wearer_ids:
            raise RentalBackupError('ZIP内の着用者と契約の対応が壊れています。')
    for row in tables.get('wearer_legacy') or []:
        if int(row.get('wearer_id') or 0) not in wearer_ids:
            raise RentalBackupError('ZIP内の着用者の旧データの対応が壊れています。')
    for row in tables.get('unit_legacy') or []:
        if int(row.get('unit_id') or 0) not in unit_ids:
            raise RentalBackupError('ZIP内の個体の旧データの対応が壊れています。')
    for row in tables.get('loans') or []:
        if int(row.get('wearer_id') or 0) not in wearer_ids or int(row.get('unit_id') or 0) not in unit_ids:
            raise RentalBackupError('ZIP内の貸与の対応が壊れています。')
    sites = _site_ids(tables.get('wearers') or [], tables.get('legacy_import_customer_map') or [])
    for row in tables.get('legacy_import_department_name_map') or []:
        site = str(row.get('site_id') or '').strip()
        if not site or site not in sites:
            raise RentalBackupError('ZIP内の部署名の対応が、この顧客の拠点と一致しません。')
    for row in tables.get('legacy_idcode_skipped_records') or []:
        if _nonempty(row.get('wearer_id')) and int(row['wearer_id']) not in wearer_ids:
            raise RentalBackupError('ZIP内の取り込み見送りの着用者参照が壊れています。')


def _customer_id_of(row):
    try:
        return int(row.get('customer_id'))
    except (TypeError, ValueError):
        return None


def _duplicates(values):
    seen = set()
    dup = []
    for value in values:
        if value in seen:
            if value not in dup:
                dup.append(value)
        else:
            seen.add(value)
    return dup


def _zip_internal_problems(tables):
    problems = []
    checks = (
        ('units', 'barcode', 'バーコード'),
        ('units', 'asset_code', '資産コード'),
        ('units', 'external_key', '個体の外部キー'),
        ('wearers', 'external_key', '着用者の外部キー'),
        ('wearer_legacy', 'kid', '識別コード（KID）'),
        ('legacy_import_customer_map', 'old_code', '旧顧客コード'),
    )
    for table, column, label in checks:
        values = [row.get(column) for row in tables.get(table) or [] if _nonempty(row.get(column))]
        dup = _duplicates(values)
        if dup:
            problems.append(f'ZIPの中で{label}が重複しています: {_sample(dup)}')
    codes = [row.get('employee_code') for row in tables.get('wearers') or [] if _nonempty(row.get('employee_code'))]
    dup = _duplicates(codes)
    if dup:
        problems.append(f'ZIPの中で社員番号が重複しています: {_sample(dup)}')
    active = [row.get('unit_id') for row in tables.get('loans') or [] if not row.get('returned_date')]
    dup = _duplicates(active)
    if dup:
        problems.append('ZIPの中で、同じ個体に返却前の貸与が複数あります。')
    return problems


def _sample(values):
    shown = [str(v) for v in list(values)[:5]]
    text = '、'.join(shown)
    extra = len(list(values)) - len(shown)
    if extra > 0:
        text += f' ほか{extra}件'
    return text


def _chunks(items, size=300):
    items = list(items)
    for i in range(0, len(items), size):
        yield items[i:i + size]


def _select_in(c, table, column, ids, order, columns='*'):
    if not ids or not _table_exists(c, table):
        return []
    rows = []
    for chunk in _chunks(ids):
        marks = ','.join('?' * len(chunk))
        rows.extend(_rows(
            c,
            f'SELECT {columns} FROM "{table}" WHERE "{column}" IN ({marks}) ORDER BY {order}',
            tuple(chunk),
        ))
    return rows


def _conflict_values(c, sql, customer_id, values):
    found = []
    clean = [v for v in values if _nonempty(v)]
    for chunk in _chunks(clean):
        marks = ','.join('?' * len(chunk))
        found.extend(row[0] for row in c.execute(sql.format(marks=marks), (customer_id, *chunk)))
    return found


def _collision_problems(rental, customer_id, tables):
    """受け側の別顧客と、全体で一意の値が重なっていないか。"""
    problems = []
    queries = {
        ('units', 'barcode'): 'SELECT barcode FROM units WHERE customer_id!=? AND barcode IN ({marks})',
        ('units', 'asset_code'): 'SELECT asset_code FROM units WHERE customer_id!=? AND asset_code IN ({marks})',
        ('units', 'external_key'): 'SELECT external_key FROM units WHERE customer_id!=? AND IFNULL(external_key,\'\')!=\'\' AND external_key IN ({marks})',
        ('wearers', 'external_key'): 'SELECT external_key FROM wearers WHERE customer_id!=? AND IFNULL(external_key,\'\')!=\'\' AND external_key IN ({marks})',
    }
    for table, column, label in GLOBAL_UNIQUES:
        if not _table_exists(rental, table):
            continue
        values = [row.get(column) for row in tables.get(table) or []]
        hit = _conflict_values(rental, queries[(table, column)], customer_id, values)
        if hit:
            problems.append(f'別の顧客の{label}と重なっています: {_sample(hit)}')
    if _table_exists(rental, 'wearer_legacy') and _table_exists(rental, 'wearers'):
        kids = [row.get('kid') for row in tables.get('wearer_legacy') or []]
        hit = []
        clean = [v for v in kids if _nonempty(v)]
        for chunk in _chunks(clean):
            marks = ','.join('?' * len(chunk))
            hit.extend(row[0] for row in rental.execute(
                'SELECT kid FROM wearer_legacy WHERE wearer_id NOT IN '
                f'(SELECT id FROM wearers WHERE customer_id=?) AND kid IN ({marks})',
                (customer_id, *chunk)))
        if hit:
            problems.append(f'別の顧客の識別コード（KID）と重なっています: {_sample(hit)}')
    if _table_exists(rental, 'legacy_import_customer_map'):
        codes = [row.get('old_code') for row in tables.get('legacy_import_customer_map') or []]
        hit = _conflict_values(
            rental,
            'SELECT old_code FROM legacy_import_customer_map WHERE customer_id!=? AND old_code IN ({marks})',
            customer_id,
            codes,
        )
        if hit:
            problems.append(f'別の顧客の旧顧客コードと重なっています: {_sample(hit)}')
    problems.extend(_site_collision_problems(rental, customer_id, tables))
    return problems


def _other_sites(rental, customer_id):
    found = set()
    if _table_exists(rental, 'wearers'):
        found.update(row[0] for row in rental.execute(
            "SELECT DISTINCT site_id FROM wearers WHERE customer_id!=? AND IFNULL(site_id,'')!=''",
            (customer_id,)))
    if _table_exists(rental, 'legacy_import_customer_map'):
        found.update(row[0] for row in rental.execute(
            "SELECT DISTINCT site_id FROM legacy_import_customer_map WHERE customer_id!=? AND IFNULL(site_id,'')!=''",
            (customer_id,)))
    return found


def _site_collision_problems(rental, customer_id, tables):
    """部署名の表は customer_id を持たない。消す・入れる拠点が別顧客のものなら中止する。"""
    if not _table_exists(rental, 'legacy_import_department_name_map'):
        return []
    other = _other_sites(rental, customer_id)
    if not other:
        return []
    delete_sites = _dest_sites(rental, customer_id)
    insert_sites = {str(row.get('site_id') or '').strip() for row in tables.get('legacy_import_department_name_map') or []}
    insert_sites.discard('')
    shared = (delete_sites | insert_sites) & other
    if not shared:
        return []
    existing = []
    for chunk in _chunks(shared):
        marks = ','.join('?' * len(chunk))
        existing.extend(row[0] for row in rental.execute(
            f'SELECT DISTINCT site_id FROM legacy_import_department_name_map WHERE site_id IN ({marks})',
            tuple(chunk)))
    incoming = sorted(site for site in insert_sites if site in shared)
    hit = sorted(set(existing) | set(incoming))
    if not hit:
        return []
    return [f'別の顧客が使っている拠点IDの部署名と重なっています: {_sample(hit)}']


def _dest_sites(rental, customer_id):
    sites = set()
    if _table_exists(rental, 'wearers'):
        for (site,) in rental.execute(
            "SELECT DISTINCT site_id FROM wearers WHERE customer_id=? AND IFNULL(site_id,'')!=''", (customer_id,)
        ):
            sites.add(site)
    if _table_exists(rental, 'legacy_import_customer_map'):
        for (site,) in rental.execute(
            "SELECT DISTINCT site_id FROM legacy_import_customer_map WHERE customer_id=? AND IFNULL(site_id,'')!=''",
            (customer_id,),
        ):
            sites.add(site)
    return sites


def _current_counts(rental_path, desk_path, customer_id):
    counts = {key: 0 for key in COUNT_KEYS}
    if Path(rental_path).is_file():
        rental = _connect(rental_path)
        try:
            for table, key in (('wearers', 'wearers'), ('units', 'units'), ('loans', 'loans'), ('events', 'events')):
                if _table_exists(rental, table):
                    counts[key] = rental.execute(
                        f'SELECT COUNT(*) FROM "{table}" WHERE customer_id=?', (customer_id,)
                    ).fetchone()[0]
        finally:
            rental.close()
    if Path(desk_path).is_file():
        desk = _connect(desk_path)
        try:
            if _table_exists(desk, 'customer_product_display_names'):
                counts['displayNames'] = desk.execute(
                    'SELECT COUNT(*) FROM customer_product_display_names WHERE customer_id=?', (customer_id,)
                ).fetchone()[0]
        finally:
            desk.close()
    return counts


def _contract_index(manifest):
    """ZIP の契約 id → source_ref。"""
    found = {}
    for row in manifest.get('contracts') or []:
        if not isinstance(row, dict):
            continue
        try:
            ident = int(row.get('id'))
        except (TypeError, ValueError):
            continue
        ref = row.get('source_ref') or ''
        found[ident] = str(ref) if ref else ''
    return found


def _dest_contract_refs(rental, customer_id):
    """source_ref → 受け側 contracts.id。別顧客の参照はエラーにする材料も返す。"""
    own = {}
    other = {}
    if not _table_exists(rental, 'contracts'):
        return own, other
    for ident, ref, cid in rental.execute(
        "SELECT id, source_ref, customer_id FROM contracts WHERE IFNULL(source_ref,'')!=''"
    ):
        if cid == customer_id:
            own[ref] = ident
        else:
            other[ref] = ident
    return own, other


def _schema_problems(rental, tables):
    problems = []
    for name, rows in tables.items():
        if not rows:
            continue
        if not _table_exists(rental, name):
            problems.append(f'表「{name}」がこのPCにありません（アプリを更新してください）。')
            continue
        info = {r[1]: r for r in _cols(rental, name)}
        ignore = {SURROGATE_ID[name]} if name in SURROGATE_ID else set()
        keys = set()
        for row in rows:
            keys.update(row.keys())
        extra = sorted(k for k in keys if k not in info and k not in ignore)
        if extra:
            problems.append(f'表「{name}」の列 {", ".join(extra)} がこのPCにありません（アプリを更新してください）。')
        for col, meta in info.items():
            if col in ignore or col in keys:
                continue
            notnull, default, pk = meta[3], meta[4], meta[5]
            if notnull and default is None and not pk:
                problems.append(f'表「{name}」の必須列「{col}」がZIPにありません。')
    return problems


def _preview(manifest, tables, display_names, rental_path, desk_path):
    customer_id = manifest['customer_id']
    problems = _zip_internal_problems(tables)
    if problems:
        raise RentalBackupError('このZIPは取り込めません。\n' + '\n'.join(problems))
    rental = _connect(rental_path) if Path(rental_path).is_file() else None
    try:
        if rental is None or not _table_exists(rental, 'wearers'):
            raise RentalBackupError('ユニフォーム管理のデータベースを読めません。取り込みを中止しました。')
        problems = _schema_problems(rental, tables)
        problems.extend(_collision_problems(rental, customer_id, tables))
        if problems:
            raise RentalBackupError('取り込みを中止しました。データは変更していません。\n' + '\n'.join(problems))
        own, other = _dest_contract_refs(rental, customer_id)
        unmatched, foreign = _unmatched_contracts(manifest, tables, own, other)
        if foreign:
            raise RentalBackupError(
                '取り込みを中止しました。データは変更していません。\n'
                '契約の参照が別の顧客の契約と重なっています: ' + _sample(foreign)
            )
    finally:
        if rental is not None:
            rental.close()
    return {
        'format': FORMAT,
        'formatVersion': FORMAT_VERSION,
        'customerId': customer_id,
        'customerName': '',
        'sourceCustomerName': manifest.get('customer_name') or '',
        'createdAt': manifest.get('created_at') or '',
        'incoming': _counts_from_tables(tables, display_names),
        'current': _current_counts(rental_path, desk_path, customer_id),
        'unmatchedContracts': len(unmatched),
        'unmatchedContractRefs': unmatched[:20],
        'skippedLoans': _skipped_loan_count(manifest, tables, own),
    }


def _unmatched_contracts(manifest, tables, own, other):
    index = _contract_index(manifest)
    referenced = set()
    for name in CONTRACT_ID_TABLES:
        for row in tables.get(name) or []:
            if _nonempty(row.get('contract_id')):
                referenced.add(int(row['contract_id']))
    unmatched = []
    foreign = []
    seen = set()
    for ident in sorted(referenced):
        ref = index.get(ident) or ''
        label = ref or f'契約ID {ident}（参照なし）'
        if label in seen:
            continue
        seen.add(label)
        if ref and ref in other and ref not in own:
            foreign.append(ref)
        elif not ref or ref not in own:
            unmatched.append(label)
    return unmatched, foreign


def _skipped_loan_count(manifest, tables, own):
    index = _contract_index(manifest)
    skipped = 0
    for row in tables.get('loans') or []:
        if not _nonempty(row.get('contract_id')):
            skipped += 1
            continue
        ref = index.get(int(row['contract_id'])) or ''
        if not ref or ref not in own:
            skipped += 1
    return skipped


def _refresh_contracts(data_dir, rental_path):
    """顧客・契約管理の最新内容を rental の contracts に反映する。

    指示書DBに顧客・契約管理の表が無い場合は、すでにある contracts.source_ref を使う。
    """
    desk_path = Path(data_dir) / migration.INSTRUCTIONS_DB
    stock_path = Path(data_dir) / migration.STOCK_DB
    if not desk_path.is_file() or not stock_path.is_file():
        return False
    desk = sqlite3.connect(str(desk_path), timeout=30)
    desk.row_factory = sqlite3.Row
    try:
        if not _table_exists(desk, 'web_request_customer_settings'):
            return False
        user = {'id': 0, 'role': 'owner', 'manage': 1, 'must_change': 0, 'name': '主管理者'}
        try:
            data = rental_management.catalog(desk, stock_path, user)
            common_contracts.synchronize(rental_path, data)
        except RentalBackupError:
            raise
        except Exception as e:
            raise RentalBackupError('受け側の契約を最新化できなかったため、取り込みを中止しました。') from e
        return True
    finally:
        desk.close()


def inspect(zip_path, data_dir):
    """ZIP の件数と、受け側で置き換わる件数・未一致契約を返す。データベースは変更しない。"""
    root, rental_path, desk_path, stock_path = _paths(data_dir)
    with _locked():
        manifest, tables, display_names = _read_zip(zip_path)
        customer = _stock_customer(stock_path, manifest['customer_id'])
        preview = _preview(manifest, tables, display_names, rental_path, desk_path)
        preview['customerName'] = customer['name']
        return preview


# ------------------------------------------------------------------ restore

def _backup_file(src, dest):
    src = Path(src)
    dest = Path(dest)
    if not src.is_file():
        raise RentalBackupError('安全バックアップを作成できなかったため、取り込みを中止しました。')
    try:
        ok = migration._online_backup(src, dest)
    except Exception as e:
        raise RentalBackupError('安全バックアップを作成できなかったため、取り込みを中止しました。') from e
    if not ok or not dest.is_file() or dest.stat().st_size <= 0:
        raise RentalBackupError('安全バックアップを作成できなかったため、取り込みを中止しました。')
    return dest.name


def _needs_display_backup(desk_path, customer_id, display_names):
    if display_names:
        return True
    if not Path(desk_path).is_file():
        return False
    desk = _connect(desk_path)
    try:
        if not _table_exists(desk, 'customer_product_display_names'):
            return False
        n = desk.execute(
            'SELECT COUNT(*) FROM customer_product_display_names WHERE customer_id=?', (customer_id,)
        ).fetchone()[0]
        return n > 0
    finally:
        desk.close()


def _safety_backups(root, rental_path, desk_path, customer_id, display_names):
    folder = root / 'backups'
    folder.mkdir(parents=True, exist_ok=True)
    stamp = _now_stamp()
    names = []
    rental_dest = _unique_path(folder, f'pre-rental-customer-{customer_id}-{stamp}.sqlite3')
    names.append(_backup_file(rental_path, rental_dest))
    if _needs_display_backup(desk_path, customer_id, display_names):
        instr_dest = _unique_path(folder, f'pre-rental-customer-instructions-{customer_id}-{stamp}.sqlite3')
        names.append(_backup_file(desk_path, instr_dest))
    return names


class _Remap:
    def __init__(self, manifest, own):
        self.index = _contract_index(manifest)
        self.own = own
        self.cache = {}
        self.unmatched = []
        self.seen = set()
        self.wearers = {}
        self.units = {}
        self.loans = {}
        self.skipped_loans = 0

    def contract(self, old):
        if not _nonempty(old):
            return None
        old = int(old)
        if old in self.cache:
            return self.cache[old]
        ref = self.index.get(old) or ''
        label = ref or f'契約ID {old}（参照なし）'
        dest = self.own.get(ref) if ref else None
        if not dest and label not in self.seen:
            self.seen.add(label)
            self.unmatched.append(label)
        self.cache[old] = dest
        return dest


def _insert_new_id(c, table, row):
    info = _cols(c, table)
    ignore = {SURROGATE_ID.get(table)} if table in SURROGATE_ID else set()
    cols = []
    vals = []
    present = set(row)
    for meta in info:
        name, notnull, default, pk = meta[1], meta[3], meta[4], meta[5]
        if name in ignore:
            continue
        if name in present:
            cols.append(name)
            vals.append(row[name])
        elif pk:
            continue
        elif notnull and default is None:
            raise RentalBackupError(f'表「{table}」の必須列「{name}」がZIPにありません。')
    marks = ','.join('?' * len(cols))
    quoted = ','.join(f'"{name}"' for name in cols)
    cur = c.execute(f'INSERT INTO "{table}" ({quoted}) VALUES ({marks})', vals)
    return cur.lastrowid


def _replace_rental(rental_path, customer_id, manifest, tables, own):
    remap = _Remap(manifest, own)
    c = sqlite3.connect(str(rental_path), timeout=30, isolation_level=None)
    try:
        c.execute('PRAGMA foreign_keys=ON')
        c.execute('BEGIN IMMEDIATE')
        try:
            _delete_customer(c, customer_id)
            for row in tables.get('wearers') or []:
                old = int(row['id'])
                prepared = dict(row)
                prepared['contract_id'] = remap.contract(row.get('contract_id'))
                remap.wearers[old] = _insert_new_id(c, 'wearers', prepared)
            for row in tables.get('wearer_legacy') or []:
                prepared = dict(row)
                prepared['wearer_id'] = remap.wearers[int(row['wearer_id'])]
                _insert_new_id(c, 'wearer_legacy', prepared)
            for row in tables.get('wearer_contracts') or []:
                contract_id = remap.contract(row.get('contract_id'))
                if not contract_id:
                    continue
                prepared = dict(row)
                prepared['wearer_id'] = remap.wearers[int(row['wearer_id'])]
                prepared['contract_id'] = contract_id
                _insert_new_id(c, 'wearer_contracts', prepared)
            for row in tables.get('units') or []:
                old = int(row['id'])
                remap.units[old] = _insert_new_id(c, 'units', dict(row))
            for row in tables.get('unit_legacy') or []:
                prepared = dict(row)
                prepared['unit_id'] = remap.units[int(row['unit_id'])]
                _insert_new_id(c, 'unit_legacy', prepared)
            for row in tables.get('loans') or []:
                contract_id = remap.contract(row.get('contract_id'))
                if not contract_id:
                    remap.skipped_loans += 1
                    continue
                prepared = dict(row)
                prepared['unit_id'] = remap.units[int(row['unit_id'])]
                prepared['wearer_id'] = remap.wearers[int(row['wearer_id'])]
                prepared['contract_id'] = contract_id
                remap.loans[int(row['id'])] = _insert_new_id(c, 'loans', prepared)
            for row in tables.get('events') or []:
                prepared = dict(row)
                entity = str(row.get('entity') or '')
                kind = EVENT_ID_MAP.get(entity)
                if kind == 'wearers':
                    new_id = remap.wearers.get(int(row.get('entity_id') or 0))
                    if not new_id:
                        continue
                    prepared['entity_id'] = new_id
                elif kind == 'units':
                    new_id = remap.units.get(int(row.get('entity_id') or 0))
                    if not new_id:
                        continue
                    prepared['entity_id'] = new_id
                elif kind == 'loans':
                    new_id = remap.loans.get(int(row.get('entity_id') or 0))
                    if not new_id:
                        continue
                    prepared['entity_id'] = new_id
                elif kind == 'contracts':
                    new_id = remap.contract(row.get('entity_id'))
                    if not new_id:
                        continue
                    prepared['entity_id'] = new_id
                _insert_new_id(c, 'events', prepared)
            for name in (
                'legacy_idcode_product_map', 'legacy_idcode_size_map', 'legacy_idcode_product_site_map',
                'legacy_idcode_size_site_map', 'legacy_idcode_product_service_map',
                'legacy_idcode_product_site_service_map', 'legacy_idcode_site_split_service',
                'legacy_import_customer_map', 'legacy_import_department_name_map',
            ):
                for row in tables.get(name) or []:
                    prepared = dict(row)
                    if name in CONTRACT_ID_TABLES and 'contract_id' in prepared:
                        prepared['contract_id'] = remap.contract(row.get('contract_id'))
                    _insert_new_id(c, name, prepared)
            for row in tables.get('legacy_idcode_skipped_records') or []:
                prepared = dict(row)
                if _nonempty(row.get('wearer_id')):
                    prepared['wearer_id'] = remap.wearers.get(int(row['wearer_id']))
                _insert_new_id(c, 'legacy_idcode_skipped_records', prepared)
            bad = c.execute('PRAGMA foreign_key_check').fetchall()
            if bad:
                raise RentalBackupError('取り込み後の参照が合わないため、中止しました。')
            c.execute('COMMIT')
        except Exception:
            c.execute('ROLLBACK')
            raise
        counts = {
            'wearers': c.execute('SELECT COUNT(*) FROM wearers WHERE customer_id=?', (customer_id,)).fetchone()[0],
            'units': c.execute('SELECT COUNT(*) FROM units WHERE customer_id=?', (customer_id,)).fetchone()[0],
            'loans': c.execute('SELECT COUNT(*) FROM loans WHERE customer_id=?', (customer_id,)).fetchone()[0],
            'events': c.execute('SELECT COUNT(*) FROM events WHERE customer_id=?', (customer_id,)).fetchone()[0],
        }
    finally:
        c.close()
    return remap, counts


def _delete_customer(c, customer_id):
    sites = _dest_sites(c, customer_id)
    if _table_exists(c, 'loans'):
        c.execute('DELETE FROM loans WHERE customer_id=?', (customer_id,))
    if _table_exists(c, 'unit_legacy'):
        c.execute('DELETE FROM unit_legacy WHERE unit_id IN (SELECT id FROM units WHERE customer_id=?)', (customer_id,))
    if _table_exists(c, 'wearer_contracts'):
        c.execute('DELETE FROM wearer_contracts WHERE wearer_id IN (SELECT id FROM wearers WHERE customer_id=?)', (customer_id,))
    if _table_exists(c, 'wearer_legacy'):
        c.execute('DELETE FROM wearer_legacy WHERE wearer_id IN (SELECT id FROM wearers WHERE customer_id=?)', (customer_id,))
    if _table_exists(c, 'events'):
        c.execute('DELETE FROM events WHERE customer_id=?', (customer_id,))
    if _table_exists(c, 'legacy_idcode_skipped_records'):
        c.execute('DELETE FROM legacy_idcode_skipped_records WHERE customer_id=?', (customer_id,))
    for name in (
        'legacy_idcode_product_map', 'legacy_idcode_size_map', 'legacy_idcode_product_site_map',
        'legacy_idcode_size_site_map', 'legacy_idcode_product_service_map',
        'legacy_idcode_product_site_service_map', 'legacy_idcode_site_split_service',
        'legacy_import_customer_map',
    ):
        if _table_exists(c, name):
            c.execute(f'DELETE FROM "{name}" WHERE customer_id=?', (customer_id,))
    if sites and _table_exists(c, 'legacy_import_department_name_map'):
        for chunk in _chunks(sites):
            marks = ','.join('?' * len(chunk))
            c.execute(
                f'DELETE FROM legacy_import_department_name_map WHERE site_id IN ({marks})',
                tuple(chunk),
            )
    if _table_exists(c, 'units'):
        c.execute('DELETE FROM units WHERE customer_id=?', (customer_id,))
    if _table_exists(c, 'wearers'):
        c.execute('DELETE FROM wearers WHERE customer_id=?', (customer_id,))


def _replace_display_names(desk_path, customer_id, display_names):
    if not _needs_display_backup(desk_path, customer_id, display_names):
        return 0
    if not Path(desk_path).is_file():
        raise RentalBackupError('指示書のデータベースがありません。表示名の取り込みを中止しました。')
    c = sqlite3.connect(str(desk_path), timeout=30, isolation_level=None)
    try:
        c.execute('PRAGMA foreign_keys=ON')
        product_display.schema(c)
        c.execute('BEGIN IMMEDIATE')
        try:
            c.execute('DELETE FROM customer_product_display_names WHERE customer_id=?', (customer_id,))
            c.executemany(
                'INSERT INTO customer_product_display_names(customer_id, customer_product_id, display_name, updated_at) VALUES(?,?,?,?)',
                [
                    (customer_id, int(row['customer_product_id']), str(row['display_name']).strip(), row.get('updated_at') or _iso_now())
                    for row in display_names
                ],
            )
            c.execute('COMMIT')
        except Exception:
            c.execute('ROLLBACK')
            raise
    finally:
        c.close()
    return len(display_names)


def restore(zip_path, data_dir):
    """該当顧客のユニフォーム管理だけを ZIP の内容で置き換える。"""
    root, rental_path, desk_path, stock_path = _paths(data_dir)
    with _locked():
        manifest, tables, display_names = _read_zip(zip_path)
        customer_id = manifest['customer_id']
        customer = _stock_customer(stock_path, customer_id)
        _refresh_contracts(root, rental_path)
        preview = _preview(manifest, tables, display_names, rental_path, desk_path)
        safety = _safety_backups(root, rental_path, desk_path, customer_id, display_names)
        try:
            rental = _connect(rental_path)
            try:
                own, _other = _dest_contract_refs(rental, customer_id)
            finally:
                rental.close()
            remap, counts = _replace_rental(rental_path, customer_id, manifest, tables, own)
        except RentalBackupError:
            raise
        except sqlite3.IntegrityError as e:
            raise RentalBackupError('受け側の既存データと重なったため、取り込みを中止しました。データは変更していません。') from e
        except Exception as e:
            raise RentalBackupError('取り込みに失敗しました。安全バックアップから戻してください。') from e
        try:
            _replace_display_names(desk_path, customer_id, display_names)
        except RentalBackupError:
            raise
        except Exception as e:
            raise RentalBackupError(
                'ユニフォーム管理は反映しましたが、会社専用の商品表示名を反映できませんでした。安全バックアップから戻してください。'
            ) from e
        counts['displayNames'] = _current_counts(rental_path, desk_path, customer_id)['displayNames']
        return {
            'ok': True,
            'customerId': customer_id,
            'customerName': customer['name'],
            'safetyBackup': safety,
            'counts': {key: counts[key] for key in COUNT_KEYS},
            'unmatchedContracts': len(remap.unmatched),
            'unmatchedContractRefs': remap.unmatched[:20],
            'skippedLoans': remap.skipped_loans,
            'incoming': preview['incoming'],
        }
