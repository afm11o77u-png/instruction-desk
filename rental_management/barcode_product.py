"""バーコード発行の商品情報。既存の照会・工場フラグ・返却・削除・交換を再利用する。"""
from __future__ import annotations

from contextlib import closing
from datetime import date
from pathlib import Path
import sqlite3

import cleaning_sort
from rental_management import service as rental


RETURN_FLAG_RETURNED = '返却済'
RETURN_FLAG_ACTIVE = '貸与中'
RETURN_FLAG_ASSIGNED = '着用登録中'
RETURN_FLAG_UNRETURNED = '未返却'
RETURN_FLAG_CHOICES = (RETURN_FLAG_RETURNED, RETURN_FLAG_ACTIVE)


def _readonly(path):
    target = Path(path)
    if not target.exists():
        return None
    conn = sqlite3.connect(target.resolve().as_uri() + '?mode=ro', uri=True, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def _day(value):
    text = '' if value is None else str(value).strip()
    if not text:
        return ''
    return text[:10] if len(text) >= 10 else text


def _return_flag(unit, active, latest):
    if int(unit.get('unreturned') or 0) == 1:
        return RETURN_FLAG_UNRETURNED
    if active:
        relation = str(active.get('relation_type') or '')
        return RETURN_FLAG_ASSIGNED if relation == '着用登録' else RETURN_FLAG_ACTIVE
    if latest and str(latest.get('returned_date') or '').strip():
        return RETURN_FLAG_RETURNED
    return ''


def _status_flag(unit, factory_flag):
    status = str(unit.get('status') or '').strip() or '待機'
    flag = factory_flag or cleaning_sort.FACTORY_FLAG_NONE
    return status + ' / ' + flag


def _permissions(user, unit, wearer_id, return_flag):
    can_sort = cleaning_sort.can_open(user)
    can_write = rental.can_write(user)
    deleted = int(unit.get('deleted') or 0) == 1
    returned = return_flag == RETURN_FLAG_RETURNED
    return dict(
        can_factory=bool(can_sort and not deleted),
        can_return=bool(can_sort and not deleted),
        can_delete=bool(can_sort and not deleted),
        can_reissue=True,
        can_exchange=bool(can_sort and can_write and not deleted and not returned and wearer_id),
        can_wearer=bool(wearer_id),
    )


def lookup(rental_path, sort_path, stock_path, desk, data, user, barcode):
    if not rental.can_open(user):
        raise PermissionError('レンタル管理を利用する権限がありません。')
    found = cleaning_sort.lookup_barcode(rental_path, stock_path, desk, barcode)
    if not found:
        raise ValueError(cleaning_sort.NOT_FOUND)
    allowed = {int(row['id']) for row in (data.get('customers') or [])}
    customer_id = found.get('customer_id')
    if customer_id not in allowed:
        raise PermissionError('この顧客を扱う権限がありません。')
    conn = _readonly(rental_path)
    if conn is None:
        raise ValueError(cleaning_sort.NOT_FOUND)
    try:
        unit_row = conn.execute('SELECT * FROM units WHERE barcode=?', (found['barcode'],)).fetchone()
        if not unit_row:
            raise ValueError(cleaning_sort.NOT_FOUND)
        unit = dict(unit_row)
        active_row = conn.execute(
            'SELECT * FROM loans WHERE unit_id=? AND returned_date IS NULL ORDER BY id DESC LIMIT 1',
            (unit['id'],),
        ).fetchone()
        latest_row = conn.execute(
            'SELECT * FROM loans WHERE unit_id=? ORDER BY id DESC LIMIT 1',
            (unit['id'],),
        ).fetchone()
        active = dict(active_row) if active_row else None
        latest = dict(latest_row) if latest_row else None
        wearer = None
        if active:
            wearer_row = conn.execute('SELECT * FROM wearers WHERE id=?', (active['wearer_id'],)).fetchone()
            wearer = dict(wearer_row) if wearer_row else None
        contract = None
        loan = active or latest
        if loan:
            contract_row = conn.execute('SELECT * FROM contracts WHERE id=?', (loan['contract_id'],)).fetchone()
            contract = dict(contract_row) if contract_row else None
    finally:
        conn.close()

    factory_flag = cleaning_sort.current_factory_flags_for_barcodes(
        sort_path, rental_path, [found['barcode']]
    ).get(found['barcode']) or cleaning_sort.FACTORY_FLAG_NONE
    dates = cleaning_sort.last_move_dates_for_barcode(sort_path, rental_path, found['barcode'])
    return_flag = _return_flag(unit, active, latest)
    wearer_id = int(wearer['id']) if wearer else None
    site_id = str((wearer or {}).get('site_id') or found.get('site_id') or '')
    department = str((wearer or {}).get('department') or found.get('department') or '')
    acquired = _day(unit.get('acquired_date')) or _day(unit.get('created_at'))
    inseam = unit.get('inseam_cm')
    payload = dict(
        barcode=found['barcode'],
        unit_id=unit['id'],
        customer_id=customer_id,
        customer_name=found.get('customer_name') or '',
        site_id=site_id,
        site_name=found.get('site_name') or '',
        department=department,
        wearer_id=wearer_id,
        wearer_name=(wearer.get('name') if wearer else '') or '',
        wearer_employee_code=(wearer.get('employee_code') if wearer else '') or '',
        wearer_department=department,
        wearer_site_id=site_id,
        size=unit.get('size') or '',
        inseam_cm='' if inseam in (None, '') else inseam,
        unit_status=unit.get('status') or '',
        factory_flag=factory_flag,
        status_flag=_status_flag(unit, factory_flag),
        return_flag=return_flag,
        acquired_date=acquired,
        last_inbound_date=dates.get('last_inbound_date') or '',
        last_outbound_date=dates.get('last_outbound_date') or '',
        wash_count=int(unit.get('wash_count') or 0),
        deleted=int(unit.get('deleted') or 0) == 1,
        deleted_flag='あり' if int(unit.get('deleted') or 0) == 1 else 'なし',
        customer_product_id=unit.get('customer_product_id'),
        product_id=unit.get('product_id'),
        custom_item_key=unit.get('custom_item_key') or '',
        custom_item_name=unit.get('custom_item_name') or '',
        asset_code=unit.get('asset_code') or '',
        contract_id=(loan or {}).get('contract_id'),
        contract_display_name='',
        factory_flag_choices=list(cleaning_sort.FACTORY_FLAG_STATES),
        return_flag_choices=list(RETURN_FLAG_CHOICES),
        return_undo_id=cleaning_sort.latest_scan_undo_id(sort_path, found['barcode'], 'return'),
        factory_undo_id=cleaning_sort.latest_scan_undo_id(sort_path, found['barcode'], 'factory'),
        permissions=_permissions(user, unit, wearer_id, return_flag),
        print_unit=dict(
            id=unit['id'],
            barcode=found['barcode'],
            asset_code=unit.get('asset_code') or '',
            customer_id=customer_id,
            customer_product_id=unit.get('customer_product_id'),
            product_id=unit.get('product_id'),
            custom_item_key=unit.get('custom_item_key') or '',
            custom_item_name=unit.get('custom_item_name') or '',
            size=unit.get('size') or '',
            inseam_cm=unit.get('inseam_cm'),
            wearer_name=(wearer.get('name') if wearer else '') or '',
            wearer_employee_code=(wearer.get('employee_code') if wearer else '') or '',
            wearer_department=department,
            wearer_site_id=site_id,
            name_label=(wearer.get('name_label') if wearer else '') or '',
            wearer_name_label=(wearer.get('name_label') if wearer else '') or '',
            contract_display_name='',
        ),
    )
    if contract:
        payload['contract_display_name'] = contract.get('name') or ''
        payload['print_unit']['contract_display_name'] = contract.get('name') or ''
    return payload


def _require_sort(user):
    if not cleaning_sort.can_open(user):
        raise PermissionError('ログインしてからクリーニング仕分けを開いてください。')


def apply_action(rental_path, sort_path, stock_path, desk, data, user, body):
    if not isinstance(body, dict):
        raise ValueError('送信する内容を確認してください。')
    action = str(body.get('action') or '').strip()
    barcode = str(body.get('barcode') or '').strip()
    current = lookup(rental_path, sort_path, stock_path, desk, data, user, barcode)
    if action == 'factory_flag':
        _require_sort(user)
        if current['deleted']:
            raise ValueError(cleaning_sort.RETURN_DELETED)
        status = str(body.get('status') or '').strip()
        if status not in cleaning_sort.FACTORY_FLAG_STATES:
            raise ValueError(cleaning_sort.INVALID_FACTORY_FLAG)
        if status == current['factory_flag']:
            return lookup(rental_path, sort_path, stock_path, desk, data, user, barcode)
        cleaning_sort.factory_flag_set(sort_path, rental_path, stock_path, desk, user, barcode, status)
        return lookup(rental_path, sort_path, stock_path, desk, data, user, barcode)
    if action == 'undo_factory':
        _require_sort(user)
        undo_id = body.get('undo_id') or current.get('factory_undo_id')
        cleaning_sort.undo_scan_action(sort_path, rental_path, user, 'factory', undo_id)
        return lookup(rental_path, sort_path, stock_path, desk, data, user, barcode)
    if action == 'return_flag':
        _require_sort(user)
        if current['deleted']:
            raise ValueError(cleaning_sort.RETURN_DELETED)
        wanted = str(body.get('status') or '').strip()
        if wanted == RETURN_FLAG_RETURNED:
            if current['return_flag'] != RETURN_FLAG_RETURNED:
                cleaning_sort.mark_returned(sort_path, rental_path, stock_path, desk, user, barcode)
        elif wanted in (RETURN_FLAG_ACTIVE, RETURN_FLAG_ASSIGNED, RETURN_FLAG_UNRETURNED, '未返却'):
            if current['return_flag'] == RETURN_FLAG_RETURNED:
                undo_id = body.get('undo_id') or current.get('return_undo_id')
                if not undo_id:
                    raise ValueError('この返却は取り消せません。')
                cleaning_sort.undo_scan_action(sort_path, rental_path, user, 'return', undo_id)
        else:
            raise ValueError('返却フラグを確認してください。')
        return lookup(rental_path, sort_path, stock_path, desk, data, user, barcode)
    if action == 'undo_return':
        _require_sort(user)
        undo_id = body.get('undo_id') or current.get('return_undo_id')
        cleaning_sort.undo_scan_action(sort_path, rental_path, user, 'return', undo_id)
        return lookup(rental_path, sort_path, stock_path, desk, data, user, barcode)
    if action == 'delete':
        _require_sort(user)
        cleaning_sort.mark_deleted(sort_path, rental_path, stock_path, desk, user, barcode)
        return lookup(rental_path, sort_path, stock_path, desk, data, user, barcode)
    if action == 'reissue':
        return dict(current, created=False)
    if action == 'exchange':
        return exchange_replace(rental_path, sort_path, stock_path, desk, data, user, barcode)
    raise ValueError('操作を確認してください。')


def _validate_exchange_issue(rental_path, data, current):
    """issue_new が必要とする着用者・契約・商品・サイズを、書き込み前に確認する。"""
    today = date.today().isoformat()
    with closing(sqlite3.connect(Path(rental_path).resolve().as_uri() + '?mode=ro', uri=True, timeout=15)) as conn:
        conn.row_factory = sqlite3.Row
        wearer = rental.existing(conn, 'wearers', current['wearer_id'], data)
        if wearer['status'] != '在籍':
            raise ValueError('着用者・個体の状態と、契約の有効期間を確認してください。')
        size = rental.text(current.get('size') or '', 'サイズ', 40, True)
        handle, _product = rental.handle(data, current['customer_id'], current.get('customer_product_id'), size)
        if current.get('contract_id'):
            contract = rental.existing(conn, 'contracts', current['contract_id'], data)
            if contract['customer_id'] != wearer['customer_id']:
                raise ValueError('顧客の異なる制服・着用者・契約を組み合わせることはできません。')
            if not conn.execute(
                'SELECT 1 FROM contract_lines WHERE contract_id=? AND customer_product_id=?',
                (contract['id'], handle['id']),
            ).fetchone():
                raise ValueError('この制服は選択した契約の対象商品にありません。')
        else:
            contract = rental.resolve_issue_new_contract(conn, data, wearer, handle['id'])
        if not contract['active'] or today < contract['start_date'] or (contract['end_date'] and today > contract['end_date']):
            raise ValueError('着用者・個体の状態と、契約の有効期間を確認してください。')
        links = [row[0] for row in conn.execute('SELECT contract_id FROM wearer_contracts WHERE wearer_id=?', (wearer['id'],))]
        if contract['id'] not in links:
            raise ValueError('着用者の利用契約に、この契約を登録してください。')
        return dict(wearer=wearer, contract=contract, size=size, handle=handle)


def exchange_replace(rental_path, sort_path, stock_path, desk, data, user, barcode):
    _require_sort(user)
    if not rental.can_write(user):
        raise PermissionError('登録・貸与を行う権限がありません。')
    current = lookup(rental_path, sort_path, stock_path, desk, data, user, barcode)
    if current['deleted']:
        raise ValueError(cleaning_sort.RETURN_DELETED)
    if not current.get('wearer_id'):
        raise ValueError('着用者がいないため交換できません。')
    if current['return_flag'] == RETURN_FLAG_RETURNED:
        raise ValueError(cleaning_sort.ALREADY_RETURNED)
    _validate_exchange_issue(rental_path, data, current)
    cleaning_sort.initialize(sort_path)
    cleaning_sort.ensure_unit_delete_columns(rental_path)
    found = cleaning_sort.lookup_barcode(rental_path, stock_path, desk, barcode)
    issued = None
    with rental.connection(rental_path) as conn:
        conn.isolation_level = None
        attached = {row[1] for row in conn.execute('PRAGMA database_list')}
        if 'sortdb' not in attached:
            conn.execute('ATTACH DATABASE ? AS sortdb', (str(Path(sort_path).resolve()),))
        conn.execute('BEGIN IMMEDIATE')
        try:
            pending = cleaning_sort.accept_exchange_on_conn(
                conn, rental_path, stock_path, desk, user, barcode, '入荷',
                found=found, rental_schema='', sort_schema='sortdb',
            )
            issued = rental.save(
                rental_path,
                data,
                user,
                dict(
                    entity='loan',
                    action='issue_new',
                    customer_id=current['customer_id'],
                    wearer_id=current['wearer_id'],
                    customer_product_id=current['customer_product_id'],
                    size=current['size'],
                    inseam_cm=current['inseam_cm'] if current['inseam_cm'] not in (None,) else '',
                    contract_id=current.get('contract_id'),
                    exchange_id=pending['id'],
                    issued_date=date.today().isoformat(),
                    acquired_date=date.today().isoformat(),
                ),
                conn=conn,
                own_tx=False,
            )
            conn.execute('COMMIT')
        except Exception:
            try:
                conn.execute('ROLLBACK')
            except sqlite3.Error:
                pass
            raise
    rental._seed_issued_factory_flag(rental_path, issued.get('barcode'))
    new_info = lookup(rental_path, sort_path, stock_path, desk, data, user, issued['barcode'])
    return dict(
        ok=True,
        old_barcode=barcode,
        barcode=issued['barcode'],
        unit_id=issued.get('unit_id'),
        info=new_info,
        print_unit=new_info.get('print_unit'),
    )
