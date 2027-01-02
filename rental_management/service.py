from contextlib import closing,contextmanager
from datetime import date,datetime
from pathlib import Path
import copy
import json
import math
import sqlite3
import threading
import unicodedata
import uuid

from .name_reading import effective_reading, estimate_reading, normalize_reading, sort_wearers

KINDS=['個人レンタル','リース','販売','その他']
SERVICES=['レンタル','リース','CL','クリーニングのみ']
OWNERS=['自社所有','顧客所有','着用者所有','その他','未確認']
CUSTOM_ITEM_PREFIX='cl:'
SCHEMA="""
CREATE TABLE IF NOT EXISTS rental_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
INSERT OR IGNORE INTO rental_meta VALUES('schema_version','1');
CREATE TABLE IF NOT EXISTS contracts(id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL,name TEXT NOT NULL,kind TEXT NOT NULL,start_date TEXT NOT NULL,end_date TEXT NOT NULL DEFAULT '',notes TEXT NOT NULL DEFAULT '',active INTEGER NOT NULL DEFAULT 1,source_ref TEXT UNIQUE,version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,external_key TEXT UNIQUE);
CREATE INDEX IF NOT EXISTS contracts_customer ON contracts(customer_id,active,id);
CREATE TABLE IF NOT EXISTS contract_lines(id INTEGER PRIMARY KEY,contract_id INTEGER NOT NULL REFERENCES contracts(id),customer_product_id INTEGER NOT NULL,product_id INTEGER NOT NULL,quantity INTEGER NOT NULL CHECK(quantity BETWEEN 1 AND 999),UNIQUE(contract_id,customer_product_id));
CREATE TABLE IF NOT EXISTS wearers(id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL,employee_code TEXT NOT NULL DEFAULT '',name TEXT NOT NULL,kana TEXT NOT NULL DEFAULT '',site_id TEXT,department TEXT NOT NULL DEFAULT '',contract_id INTEGER REFERENCES contracts(id),status TEXT NOT NULL DEFAULT '在籍',joined_date TEXT NOT NULL DEFAULT '',left_date TEXT NOT NULL DEFAULT '',size_notes TEXT NOT NULL DEFAULT '',notes TEXT NOT NULL DEFAULT '',version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,external_key TEXT UNIQUE,kana_reading TEXT,leave_scheduled_date TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS wearers_customer ON wearers(customer_id,status,id);
CREATE INDEX IF NOT EXISTS wearers_customer_site ON wearers(customer_id,site_id,status,id);
CREATE UNIQUE INDEX IF NOT EXISTS wearers_customer_employee_code ON wearers(customer_id, employee_code) WHERE IFNULL(employee_code,'') != '';
CREATE TABLE IF NOT EXISTS units(id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL,asset_code TEXT NOT NULL UNIQUE,barcode TEXT NOT NULL UNIQUE,customer_product_id INTEGER NOT NULL,product_id INTEGER NOT NULL,size TEXT NOT NULL,status TEXT NOT NULL DEFAULT '待機',acquired_date TEXT NOT NULL DEFAULT '',notes TEXT NOT NULL DEFAULT '',version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,external_key TEXT UNIQUE,inseam_cm REAL,wash_count INTEGER NOT NULL DEFAULT 0,branch_no TEXT NOT NULL DEFAULT '',relabel_needed INTEGER NOT NULL DEFAULT 0,unreturned INTEGER NOT NULL DEFAULT 0,deleted INTEGER NOT NULL DEFAULT 0,deleted_at TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS units_customer ON units(customer_id,status,id);
CREATE TABLE IF NOT EXISTS loans(id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL,unit_id INTEGER NOT NULL REFERENCES units(id),wearer_id INTEGER NOT NULL REFERENCES wearers(id),contract_id INTEGER NOT NULL REFERENCES contracts(id),issued_date TEXT NOT NULL,returned_date TEXT,issued_snapshot TEXT NOT NULL,return_notes TEXT NOT NULL DEFAULT '',version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_loan ON loans(unit_id) WHERE returned_date IS NULL;
CREATE INDEX IF NOT EXISTS loans_wearer ON loans(wearer_id,returned_date,id);
CREATE INDEX IF NOT EXISTS loans_customer ON loans(customer_id,returned_date,id);
CREATE INDEX IF NOT EXISTS loans_unit ON loans(unit_id, id);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL,entity TEXT NOT NULL,entity_id INTEGER NOT NULL,action TEXT NOT NULL,actor TEXT NOT NULL,at TEXT NOT NULL,payload TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS events_entity ON events(entity,entity_id,id);
CREATE INDEX IF NOT EXISTS events_customer ON events(customer_id,id);
CREATE TABLE IF NOT EXISTS contract_custom_lines(id INTEGER PRIMARY KEY,contract_id INTEGER NOT NULL REFERENCES contracts(id) ON DELETE CASCADE,item_key TEXT NOT NULL,display_name TEXT NOT NULL,UNIQUE(contract_id,item_key));
CREATE TABLE IF NOT EXISTS wearer_transfers(id INTEGER PRIMARY KEY,wearer_id INTEGER NOT NULL,customer_id INTEGER NOT NULL,transfer_date TEXT NOT NULL,from_site_id TEXT,to_site_id TEXT NOT NULL,status TEXT NOT NULL,relabel_unit_ids TEXT NOT NULL DEFAULT '[]',version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,applied_at TEXT NOT NULL DEFAULT '');
CREATE UNIQUE INDEX IF NOT EXISTS wearer_transfers_one_scheduled ON wearer_transfers(wearer_id) WHERE status='scheduled';
CREATE INDEX IF NOT EXISTS wearer_transfers_status ON wearer_transfers(status,transfer_date,id);
CREATE INDEX IF NOT EXISTS wearer_transfers_wearer ON wearer_transfers(wearer_id,status,id);
CREATE INDEX IF NOT EXISTS wearer_transfers_customer_status ON wearer_transfers(status,customer_id,transfer_date,id);
CREATE TABLE IF NOT EXISTS wearer_transfer_plans(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL,customer_id INTEGER NOT NULL,payload TEXT NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS wearer_transfer_plans_user ON wearer_transfer_plans(user_id);
CREATE TABLE IF NOT EXISTS rental_provisional_places(customer_id INTEGER NOT NULL,kind TEXT NOT NULL,ref_id TEXT NOT NULL,name TEXT NOT NULL,created_at TEXT NOT NULL,PRIMARY KEY(customer_id,kind,ref_id));
CREATE TABLE IF NOT EXISTS unit_transfers(id INTEGER PRIMARY KEY,unit_id INTEGER NOT NULL,loan_id INTEGER NOT NULL,barcode TEXT NOT NULL,customer_id INTEGER NOT NULL,transfer_date TEXT NOT NULL,from_wearer_id INTEGER NOT NULL,to_wearer_id INTEGER NOT NULL,from_site_id TEXT,to_site_id TEXT NOT NULL,from_contract_id INTEGER,to_contract_id INTEGER,status TEXT NOT NULL,relabel_set INTEGER NOT NULL DEFAULT 0,version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,applied_at TEXT NOT NULL DEFAULT '');
CREATE UNIQUE INDEX IF NOT EXISTS unit_transfers_one_scheduled ON unit_transfers(unit_id) WHERE status='scheduled';
CREATE INDEX IF NOT EXISTS unit_transfers_status ON unit_transfers(status,transfer_date,id);
CREATE INDEX IF NOT EXISTS unit_transfers_unit ON unit_transfers(unit_id,status,id);
CREATE INDEX IF NOT EXISTS unit_transfers_customer_status ON unit_transfers(status,customer_id,transfer_date,id);
CREATE TABLE IF NOT EXISTS size_sheet_barcode_issues(sheet_id INTEGER NOT NULL,row_id TEXT NOT NULL,wearer_id INTEGER,barcodes_json TEXT NOT NULL DEFAULT '[]',issued_at TEXT NOT NULL DEFAULT '',issued_by TEXT NOT NULL DEFAULT '',PRIMARY KEY(sheet_id,row_id));
"""


def _cleaning_sort_path(rental_path):
    import cleaning_sort
    return cleaning_sort.sort_db_beside_rental(rental_path)


def _seed_issued_factory_flag(rental_path, barcode):
    import cleaning_sort
    cleaning_sort.seed_factory_flag_if_missing(
        _cleaning_sort_path(rental_path),
        barcode,
        cleaning_sort.FACTORY_FLAG_NONE,
    )


def _attach_loan_factory_flags(rental_path, rows):
    import cleaning_sort
    flags = cleaning_sort.current_factory_flags_for_barcodes(
        _cleaning_sort_path(rental_path),
        rental_path,
        [row.get('barcode') for row in rows],
    )
    for row in rows:
        row['factory_flag'] = flags.get(str(row.get('barcode') or '').strip()) or cleaning_sort.FACTORY_FLAG_NONE


def custom_item_key(display_name):
    """在庫に紐づかないCL品目の識別キー。前後空白を除き、大文字小文字を揃える。"""
    if not isinstance(display_name,str):return ''
    name=display_name.strip()
    if not name:return ''
    return CUSTOM_ITEM_PREFIX+name.casefold()


def is_custom_item_key(value):
    if not isinstance(value,str) or not value.startswith(CUSTOM_ITEM_PREFIX):return False
    body=value[len(CUSTOM_ITEM_PREFIX):]
    return bool(body) and value==custom_item_key(body)


def can_open(user):
    return bool(user and not user['must_change'] and (user['role'] in ('owner','sales','warehouse') or user['manage']))


def can_write(user):
    return can_open(user) and (user['role'] in ('owner','sales') or bool(user['manage']))


def _wearers_has_employee_unique_constraint(c):
    row=c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='wearers'").fetchone()
    sql=(row[0] if row else '') or ''
    compact=sql.replace(' ','')
    return 'UNIQUE(customer_id,employee_code)' in compact


def _backup_rental(path,prefix):
    from migration import _online_backup
    backup_dir=Path(path).resolve().parent/'backups'
    stamp=datetime.now().strftime('%Y%m%d-%H%M%S')
    _online_backup(path,backup_dir/f'{prefix}-{stamp}.sqlite3')


def _backup_before_schema6(path):
    _backup_rental(path,'rental-before-schema6')


def _backup_before_schema7(path):
    _backup_rental(path,'rental-before-schema7')


LEAVE_APPLY_ACTOR={'name':'退社予定'}


def _today_iso(today=None):
    if today is None:return date.today().isoformat()
    if isinstance(today,date):return today.isoformat()
    return day(today,'日付',True)


_DUE_CHECKED={}


def _due_cache_key(kind,path,today):
    return (kind,str(Path(path).resolve()),today)


def _due_checked(kind,path,today):
    return bool(_DUE_CHECKED.get(_due_cache_key(kind,path,today)))


def _mark_due_checked(kind,path,today):
    _DUE_CHECKED[_due_cache_key(kind,path,today)]=True


def _table_exists(c,name):
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone() is not None


def _wearers_have_leave_scheduled_date(c):
    cols={r[1] for r in c.execute('PRAGMA table_info(wearers)')}
    return 'leave_scheduled_date' in cols


def _ensure_leave_scheduled_date(path):
    """既存DBへ退社予定日の列を足す。追加前にバックアップする。"""
    with closing(sqlite3.connect(path,timeout=15)) as probe:
        tables={r[0] for r in probe.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'wearers' not in tables:return
        has_column=_wearers_have_leave_scheduled_date(probe)
        if has_column:
            probe.execute('CREATE INDEX IF NOT EXISTS wearers_leave_scheduled ON wearers(leave_scheduled_date)')
            probe.commit()
            return
    _backup_rental(path,'rental-before-leave-scheduled-date')
    with closing(sqlite3.connect(path,timeout=15)) as c:
        c.execute('PRAGMA foreign_keys=ON')
        if not _wearers_have_leave_scheduled_date(c):
            c.execute("ALTER TABLE wearers ADD COLUMN leave_scheduled_date TEXT NOT NULL DEFAULT ''")
        c.execute('CREATE INDEX IF NOT EXISTS wearers_leave_scheduled ON wearers(leave_scheduled_date)')
        c.commit()


def _due_leave_wearer_ids(c,today):
    if not _wearers_have_leave_scheduled_date(c):return []
    return [int(r[0]) for r in c.execute(
        "SELECT id FROM wearers WHERE leave_scheduled_date!='' AND leave_scheduled_date<=?",
        (today,),
    )]


def _mark_wearer_unreturned_units(c,wearer_id,now):
    """貸与・着用登録のうち、未返却かつまだ未返却印のない個体だけを未返却にする。"""
    unit_ids=[int(r[0]) for r in c.execute(
        'SELECT l.unit_id FROM loans l JOIN units u ON u.id=l.unit_id '
        'WHERE l.wearer_id=? AND l.returned_date IS NULL AND IFNULL(u.unreturned,0)=0',
        (wearer_id,),
    )]
    for unit_id in unit_ids:
        c.execute(
            'UPDATE units SET unreturned=1,version=version+1,updated_at=? WHERE id=? AND IFNULL(unreturned,0)=0',
            (now,unit_id),
        )
    return unit_ids


def _clear_leave_schedule(c,wearer_id,now):
    c.execute(
        "UPDATE wearers SET leave_scheduled_date='',version=version+1,updated_at=? WHERE id=?",
        (now,wearer_id),
    )


def _apply_wearer_leave_now(c,wearer,left_date,user,now):
    c.execute(
        "UPDATE wearers SET status='退職',left_date=?,leave_scheduled_date='',version=version+1,updated_at=? WHERE id=?",
        (left_date,now,wearer['id']),
    )
    unit_ids=_mark_wearer_unreturned_units(c,wearer['id'],now)
    emit(c,wearer['customer_id'],'wearer',wearer['id'],'退社',user,dict(
        left_date=left_date,unreturned_unit_ids=unit_ids,status='退職',
    ))
    _cancel_scheduled_transfer_if_retired(c,wearer['id'],user,now,reason='retired')
    return unit_ids


def apply_due_wearer_leaves(path,today=None):
    """予定日が今日以前の退社予定を反映する。対象がなければ書き込まない。"""
    today=_today_iso(today)
    with closing(sqlite3.connect(path,timeout=15)) as probe:
        probe.row_factory=sqlite3.Row
        if not _table_exists(probe,'wearers'):
            _mark_due_checked('leave',path,today)
            return dict(ok=True,applied=0)
        if _due_checked('leave',path,today):
            due=_due_leave_wearer_ids(probe,today)
            if not due:return dict(ok=True,applied=0)
        else:
            due=_due_leave_wearer_ids(probe,today)
    if not due:
        _mark_due_checked('leave',path,today)
        return dict(ok=True,applied=0)
    _backup_rental(path,'rental-before-scheduled-leave')
    now=datetime.now().isoformat(timespec='seconds')
    applied=0
    with connection(path) as c:
        c.execute('BEGIN IMMEDIATE')
        try:
            for wearer_id in _due_leave_wearer_ids(c,today):
                row=c.execute('SELECT * FROM wearers WHERE id=?',(wearer_id,)).fetchone()
                if not row:continue
                wearer=dict(row)
                scheduled=str(wearer.get('leave_scheduled_date') or '')
                if not scheduled or scheduled>today:continue
                if wearer.get('status')=='退職':
                    _clear_leave_schedule(c,wearer_id,now)
                    emit(c,wearer['customer_id'],'wearer',wearer_id,'退社予定取消',LEAVE_APPLY_ACTOR,dict(
                        leave_scheduled_date=scheduled,reason='already_left',
                    ))
                else:
                    _apply_wearer_leave_now(c,wearer,scheduled,LEAVE_APPLY_ACTOR,now)
                applied+=1
            c.commit()
        except Exception:
            c.rollback()
            raise
    _mark_due_checked('leave',path,today)
    return dict(ok=True,applied=applied)


def wearer_leave(path,data,user,body):
    """着用者一覧の退社。今日以前なら退職と未返却、未来なら予定だけ保存する。"""
    if not can_write(user):raise PermissionError('登録・貸与を行う権限がありません。')
    if not isinstance(body,dict):raise ValueError('入力を確認してください。')
    apply_due_wearer_leaves(path)
    apply_due_transfers(path)
    action=body.get('action') or 'leave'
    if action not in ('leave','cancel'):raise ValueError('操作を確認してください。')
    with connection(path) as c:
        wearer=existing(c,'wearers',body.get('wearer_id'),data)
        version(wearer,body)
        cid=scope(data,body.get('customer_id') or wearer['customer_id'])
        if wearer['customer_id']!=cid:raise ValueError('登録後の顧客は変更できません。')
        scheduled=str(wearer.get('leave_scheduled_date') or '')
        if action=='cancel':
            if wearer.get('status')=='退職':raise ValueError('すでに退職している着用者です。')
            if not scheduled:raise ValueError('取り消す退社予定がありません。')
        else:
            if wearer.get('status')=='退職':raise ValueError('すでに退職している着用者です。')
            left=day(body.get('left_date',''),'退社日',True)
    if action=='cancel':
        _backup_rental(path,'rental-before-wearer-leave')
        now=datetime.now().isoformat(timespec='seconds')
        with connection(path) as c:
            c.execute('BEGIN IMMEDIATE')
            try:
                wearer=existing(c,'wearers',body.get('wearer_id'),data)
                version(wearer,body)
                scheduled=str(wearer.get('leave_scheduled_date') or '')
                if wearer.get('status')=='退職':raise ValueError('すでに退職している着用者です。')
                if not scheduled:raise ValueError('取り消す退社予定がありません。')
                _clear_leave_schedule(c,wearer['id'],now)
                emit(c,wearer['customer_id'],'wearer',wearer['id'],'退社予定取消',user,dict(leave_scheduled_date=scheduled))
                c.commit()
            except Exception:
                c.rollback()
                raise
        return dict(ok=True,id=wearer['id'],status=wearer['status'],leave_scheduled_date='')
    today=_today_iso()
    _backup_rental(path,'rental-before-wearer-leave')
    now=datetime.now().isoformat(timespec='seconds')
    with connection(path) as c:
        c.execute('BEGIN IMMEDIATE')
        try:
            wearer=existing(c,'wearers',body.get('wearer_id'),data)
            version(wearer,body)
            if wearer.get('status')=='退職':raise ValueError('すでに退職している着用者です。')
            left=day(body.get('left_date',''),'退社日',True)
            if left<=today:
                unit_ids=_apply_wearer_leave_now(c,wearer,left,user,now)
                c.commit()
                return dict(ok=True,id=wearer['id'],status='退職',left_date=left,leave_scheduled_date='',unreturned_unit_ids=unit_ids)
            c.execute(
                'UPDATE wearers SET leave_scheduled_date=?,version=version+1,updated_at=? WHERE id=?',
                (left,now,wearer['id']),
            )
            emit(c,wearer['customer_id'],'wearer',wearer['id'],'退社予定',user,dict(leave_scheduled_date=left))
            c.commit()
            return dict(ok=True,id=wearer['id'],status=wearer['status'],left_date=wearer.get('left_date') or '',leave_scheduled_date=left)
        except Exception:
            c.rollback()
            raise


class WearerLeaveBatchError(ValueError):
    """まとめて退社で1人でもできないとき。1人も変更しない。"""

    def __init__(self,failures):
        self.failures=list(failures or [])
        lines=['次の着用者は退社できないため、1人も変更していません。']
        for item in self.failures:
            lines.append(str(item.get('name') or item.get('wearer_id') or '')+': '+str(item.get('reason') or ''))
        super().__init__('\n'.join(lines))


def _batch_wearer_items(body):
    raw=body.get('wearers')
    if not isinstance(raw,list) or not raw:
        raise ValueError('対象の着用者を選んでください。')
    if len(raw)>500:raise ValueError('一度に処理できる件数を超えています。')
    items=[]
    seen=set()
    for entry in raw:
        if not isinstance(entry,dict):raise ValueError('入力を確認してください。')
        ident=integer(entry.get('id'),'対象')
        if ident in seen:raise ValueError('同じ着用者が重複しています。')
        seen.add(ident)
        items.append(dict(id=ident,version=entry.get('version')))
    return items


def _prepare_wearer_leave_batch(c,data,cid,items):
    prepared=[]
    failures=[]
    for item in items:
        name=''
        try:
            wearer=existing(c,'wearers',item['id'],data)
            name=wearer.get('name') or ''
            version(wearer,item)
            if wearer['customer_id']!=cid:raise ValueError('登録後の顧客は変更できません。')
            if wearer.get('status')=='退職':raise ValueError('すでに退職している着用者です。')
            prepared.append(wearer)
        except ValueError as e:
            failures.append(dict(wearer_id=item.get('id'),name=name or str(item.get('id') or ''),reason=str(e)))
    return prepared,failures


def _write_wearer_leave(c,user,now,today,wearer,left):
    if left<=today:
        unit_ids=_apply_wearer_leave_now(c,wearer,left,user,now)
        return dict(ok=True,id=wearer['id'],status='退職',left_date=left,leave_scheduled_date='',unreturned_unit_ids=unit_ids)
    c.execute(
        'UPDATE wearers SET leave_scheduled_date=?,version=version+1,updated_at=? WHERE id=?',
        (left,now,wearer['id']),
    )
    emit(c,wearer['customer_id'],'wearer',wearer['id'],'退社予定',user,dict(leave_scheduled_date=left))
    return dict(ok=True,id=wearer['id'],status=wearer['status'],left_date=wearer.get('left_date') or '',leave_scheduled_date=left)


def wearer_leave_batch(path,data,user,body):
    """チェックした着用者を同じ退社日でまとめて退社にする。1人でもできないときは1人も変更しない。"""
    if not can_write(user):raise PermissionError('登録・貸与を行う権限がありません。')
    if not isinstance(body,dict):raise ValueError('入力を確認してください。')
    apply_due_wearer_leaves(path)
    apply_due_transfers(path)
    items=_batch_wearer_items(body)
    with connection(path) as c:
        cid=scope(data,body.get('customer_id'))
        left=day(body.get('left_date',''),'退社日',True)
        prepared,failures=_prepare_wearer_leave_batch(c,data,cid,items)
        if failures:raise WearerLeaveBatchError(failures)
        if not prepared:raise ValueError('対象の着用者を選んでください。')
    today=_today_iso()
    _backup_rental(path,'rental-before-wearer-leave')
    now=datetime.now().isoformat(timespec='seconds')
    with connection(path) as c:
        c.execute('BEGIN IMMEDIATE')
        try:
            cid=scope(data,body.get('customer_id'))
            left=day(body.get('left_date',''),'退社日',True)
            prepared,failures=_prepare_wearer_leave_batch(c,data,cid,items)
            if failures:raise WearerLeaveBatchError(failures)
            results=[]
            for wearer in prepared:
                results.append(_write_wearer_leave(c,user,now,today,wearer,left))
            c.commit()
            status=results[0]['status'] if results else ''
            return dict(
                ok=True,count=len(results),status=status,left_date=left,
                leave_scheduled_date='' if left<=today else left,results=results,
            )
        except Exception:
            c.rollback()
            raise


TRANSFER_APPLY_ACTOR={'name':'異動予定'}
TRANSFER_STATUSES=('scheduled','applied','cancelled')


def _site_key(value):
    if value in (None,''):return ''
    return str(value)


def _site_display_name(data,site_id):
    key=_site_key(site_id)
    if not key:return ''
    for site in data.get('sites') or []:
        if _site_key(site.get('id'))==key:return str(site.get('name') or '')
    return ''


def _wearer_display_name(c,wearer_id):
    row=c.execute('SELECT name FROM wearers WHERE id=?',(wearer_id,)).fetchone()
    return (row['name'] if row else '') or ''


def loan_transfer_history(c,loan,data):
    """反映済みで取り消していない異動を古い順に返す。機能追加前の異動は記録がない。"""
    records=[]
    wearer_ids=set()
    if loan.get('wearer_id'):wearer_ids.add(int(loan['wearer_id']))
    unit_id=loan.get('unit_id')
    if unit_id and _unit_transfers_ready(c):
        for row in c.execute(
            "SELECT * FROM unit_transfers WHERE unit_id=? AND status='applied' ORDER BY transfer_date,id",
            (unit_id,),
        ):
            item=dict(row)
            wearer_ids.add(int(item['from_wearer_id']))
            wearer_ids.add(int(item['to_wearer_id']))
            records.append(dict(
                kind='unit',id=item['id'],transfer_date=item['transfer_date'],
                from_wearer_id=item['from_wearer_id'],to_wearer_id=item['to_wearer_id'],
                from_wearer_name=_wearer_display_name(c,item['from_wearer_id']),
                to_wearer_name=_wearer_display_name(c,item['to_wearer_id']),
                from_site_id=item.get('from_site_id'),to_site_id=item.get('to_site_id'),
                from_site_name=_site_display_name(data,item.get('from_site_id')),
                to_site_name=_site_display_name(data,item.get('to_site_id')),
            ))
    if wearer_ids and _wearer_transfers_ready(c):
        placeholders=','.join('?' for _ in wearer_ids)
        for row in c.execute(
            "SELECT * FROM wearer_transfers WHERE wearer_id IN ("+placeholders+") AND status='applied' ORDER BY transfer_date,id",
            tuple(wearer_ids),
        ):
            item=dict(row)
            records.append(dict(
                kind='wearer',id=item['id'],transfer_date=item['transfer_date'],
                wearer_id=item['wearer_id'],
                from_site_id=item.get('from_site_id'),to_site_id=item.get('to_site_id'),
                from_site_name=_site_display_name(data,item.get('from_site_id')),
                to_site_name=_site_display_name(data,item.get('to_site_id')),
            ))
    records.sort(key=lambda item:(item.get('transfer_date') or '',0 if item.get('kind')=='wearer' else 1,item.get('id') or 0))
    return records


def _wearer_transfers_ready(c):
    return _table_exists(c,'wearer_transfers')


def _ensure_wearer_transfers(path):
    """既存DBへ着用者の異動記録表を足す。追加前にバックアップする。"""
    with closing(sqlite3.connect(path,timeout=15)) as probe:
        tables={r[0] for r in probe.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'wearers' not in tables:return
        if 'wearer_transfers' in tables:
            probe.execute('CREATE INDEX IF NOT EXISTS wearer_transfers_customer_status ON wearer_transfers(status,customer_id,transfer_date,id)')
            probe.commit()
            return
    _backup_rental(path,'rental-before-wearer-transfers')
    with closing(sqlite3.connect(path,timeout=15)) as c:
        c.execute('PRAGMA foreign_keys=ON')
        c.executescript("""
CREATE TABLE IF NOT EXISTS wearer_transfers(id INTEGER PRIMARY KEY,wearer_id INTEGER NOT NULL,customer_id INTEGER NOT NULL,transfer_date TEXT NOT NULL,from_site_id TEXT,to_site_id TEXT NOT NULL,status TEXT NOT NULL,relabel_unit_ids TEXT NOT NULL DEFAULT '[]',version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,applied_at TEXT NOT NULL DEFAULT '');
CREATE UNIQUE INDEX IF NOT EXISTS wearer_transfers_one_scheduled ON wearer_transfers(wearer_id) WHERE status='scheduled';
CREATE INDEX IF NOT EXISTS wearer_transfers_status ON wearer_transfers(status,transfer_date,id);
CREATE INDEX IF NOT EXISTS wearer_transfers_wearer ON wearer_transfers(wearer_id,status,id);
CREATE INDEX IF NOT EXISTS wearer_transfers_customer_status ON wearer_transfers(status,customer_id,transfer_date,id);
""")
        c.commit()


def _scheduled_transfer_row(c,wearer_id):
    if not _wearer_transfers_ready(c):return None
    row=c.execute(
        "SELECT * FROM wearer_transfers WHERE wearer_id=? AND status='scheduled'",
        (wearer_id,),
    ).fetchone()
    return dict(row) if row else None


def _parse_relabel_unit_ids(raw):
    try:
        values=json.loads(raw or '[]')
    except (TypeError,ValueError,json.JSONDecodeError):
        return []
    if not isinstance(values,list):return []
    ids=[]
    for item in values:
        try:ids.append(int(item))
        except (TypeError,ValueError):continue
    return ids


def _customer_site_id(data,cid,site_id):
    key=_site_key(site_id)
    if not key:raise ValueError('異動先の拠点を選択してください。')
    site=next((n for n in (data.get('sites') or []) if _site_key(n.get('id'))==key and n.get('customer_id')==cid),None)
    if not site:raise ValueError('この顧客の拠点を選択してください。')
    return key


def _site_name(data,site_id):
    key=_site_key(site_id)
    if not key:return ''
    site=next((n for n in (data.get('sites') or []) if _site_key(n.get('id'))==key),None)
    return (site or {}).get('name') or key


def _customer_name(data,cid):
    customer=next((x for x in (data.get('customers') or []) if x.get('id')==cid),None)
    return (customer or {}).get('name') or ''


def _customer_name_map(data):
    names={}
    for item in data.get('customers') or []:
        cid=item.get('id')
        if cid not in names:
            names[cid]=item.get('name') or ''
    return names


def _site_name_map(data):
    names={}
    for item in data.get('sites') or []:
        key=_site_key(item.get('id'))
        if key and key not in names:
            names[key]=item.get('name') or key
    return names


def _lookup_customer_name(names,cid):
    return names.get(cid) or ''


def _lookup_site_name(names,site_id):
    key=_site_key(site_id)
    if not key:return ''
    return names.get(key) or key


def _in_use_units_for_transfer(c,wearer_id):
    return [dict(r) for r in c.execute(
        'SELECT u.id,IFNULL(u.relabel_needed,0) AS relabel_needed FROM loans l '
        'JOIN units u ON u.id=l.unit_id '
        'WHERE l.wearer_id=? AND l.returned_date IS NULL AND IFNULL(u.unreturned,0)=0',
        (wearer_id,),
    )]


def _cancel_scheduled_transfer_row(c,transfer,user,now,reason=''):
    c.execute(
        "UPDATE wearer_transfers SET status='cancelled',version=version+1,updated_at=? WHERE id=? AND status='scheduled'",
        (now,transfer['id']),
    )
    payload=dict(
        transfer_id=transfer['id'],transfer_date=transfer['transfer_date'],
        from_site_id=transfer.get('from_site_id'),to_site_id=transfer.get('to_site_id'),
        status='cancelled',
    )
    if reason:payload['reason']=reason
    emit(c,transfer['customer_id'],'wearer',transfer['wearer_id'],'異動予定取消',user,payload)


def _cancel_scheduled_transfer_if_retired(c,wearer_id,user,now,reason='retired'):
    transfer=_scheduled_transfer_row(c,wearer_id)
    if not transfer:return
    wearer=c.execute('SELECT status FROM wearers WHERE id=?',(wearer_id,)).fetchone()
    if not wearer or wearer['status']!='退職':return
    _cancel_scheduled_transfer_row(c,transfer,user,now,reason=reason)


def _apply_wearer_transfer_now(c,wearer,transfer,user,now):
    from_site=wearer.get('site_id')
    to_site=transfer['to_site_id']
    c.execute(
        'UPDATE wearers SET site_id=?,version=version+1,updated_at=? WHERE id=?',
        (to_site,now,wearer['id']),
    )
    relabel_ids=[]
    for unit in _in_use_units_for_transfer(c,wearer['id']):
        if int(unit.get('relabel_needed') or 0):continue
        c.execute(
            'UPDATE units SET relabel_needed=1,version=version+1,updated_at=? WHERE id=? AND IFNULL(relabel_needed,0)=0',
            (now,unit['id']),
        )
        relabel_ids.append(int(unit['id']))
    c.execute(
        "UPDATE wearer_transfers SET status='applied',from_site_id=?,relabel_unit_ids=?,applied_at=?,version=version+1,updated_at=? WHERE id=?",
        (from_site,json.dumps(relabel_ids),now,now,transfer['id']),
    )
    emit(c,wearer['customer_id'],'wearer',wearer['id'],'異動',user,dict(
        transfer_id=transfer['id'],transfer_date=transfer['transfer_date'],
        from_site_id=from_site,to_site_id=to_site,status='applied',relabel_unit_ids=relabel_ids,
    ))
    return relabel_ids


def _due_transfer_ids(c,today):
    if not _wearer_transfers_ready(c):return []
    return [int(r[0]) for r in c.execute(
        "SELECT id FROM wearer_transfers WHERE status='scheduled' AND transfer_date<=? ORDER BY transfer_date,id",
        (today,),
    )]


def apply_due_wearer_transfers(path,today=None):
    """予定日が今日以前の異動予定を反映する。退職済みなら反映せず取り消す。"""
    today=_today_iso(today)
    with closing(sqlite3.connect(path,timeout=15)) as probe:
        probe.row_factory=sqlite3.Row
        if not _table_exists(probe,'wearer_transfers'):
            _mark_due_checked('wearer_transfer',path,today)
            return dict(ok=True,applied=0)
        due=_due_transfer_ids(probe,today)
        if _due_checked('wearer_transfer',path,today) and not due:
            return dict(ok=True,applied=0)
    if not due:
        _mark_due_checked('wearer_transfer',path,today)
        return dict(ok=True,applied=0)
    _backup_rental(path,'rental-before-scheduled-transfer')
    now=datetime.now().isoformat(timespec='seconds')
    applied=0
    with connection(path) as c:
        c.execute('BEGIN IMMEDIATE')
        try:
            for transfer_id in _due_transfer_ids(c,today):
                row=c.execute('SELECT * FROM wearer_transfers WHERE id=?',(transfer_id,)).fetchone()
                if not row:continue
                transfer=dict(row)
                if transfer.get('status')!='scheduled':continue
                scheduled=str(transfer.get('transfer_date') or '')
                if not scheduled or scheduled>today:continue
                wearer_row=c.execute('SELECT * FROM wearers WHERE id=?',(transfer['wearer_id'],)).fetchone()
                if not wearer_row:
                    _cancel_scheduled_transfer_row(c,transfer,TRANSFER_APPLY_ACTOR,now,reason='missing_wearer')
                    applied+=1
                    continue
                wearer=dict(wearer_row)
                if wearer.get('status')=='退職':
                    _cancel_scheduled_transfer_row(c,transfer,TRANSFER_APPLY_ACTOR,now,reason='retired')
                else:
                    _apply_wearer_transfer_now(c,wearer,transfer,TRANSFER_APPLY_ACTOR,now)
                applied+=1
            c.commit()
        except Exception:
            c.rollback()
            raise
    _mark_due_checked('wearer_transfer',path,today)
    return dict(ok=True,applied=applied)


def apply_due_transfers(path,today=None):
    """着用者異動とバーコード異動の予定を、同じタイミングで反映する。"""
    wearer=apply_due_wearer_transfers(path,today)
    unit=apply_due_unit_transfers(path,today)
    return dict(ok=True,applied=int(wearer.get('applied') or 0)+int(unit.get('applied') or 0))


def _later_applied_transfer(c,transfer):
    applied_at=str(transfer.get('applied_at') or transfer.get('updated_at') or '')
    row=c.execute(
        "SELECT id FROM wearer_transfers WHERE wearer_id=? AND status='applied' AND id!=? AND ("
        "IFNULL(applied_at,'')>? OR (IFNULL(applied_at,'')=? AND id>?)"
        ") ORDER BY applied_at,id LIMIT 1",
        (transfer['wearer_id'],transfer['id'],applied_at,applied_at,transfer['id']),
    ).fetchone()
    return dict(row) if row else None


def wearer_transfer(path,data,user,body):
    """着用者一覧の異動。今日以前なら拠点とラベル替え、未来なら予定だけ保存する。"""
    if not can_write(user):raise PermissionError('登録・貸与を行う権限がありません。')
    if not isinstance(body,dict):raise ValueError('入力を確認してください。')
    apply_due_wearer_leaves(path)
    apply_due_transfers(path)
    action=body.get('action') or 'transfer'
    if action not in ('transfer','cancel'):raise ValueError('操作を確認してください。')
    if action=='cancel':
        return _cancel_wearer_transfer(path,data,user,body)
    with connection(path) as c:
        wearer=existing(c,'wearers',body.get('wearer_id'),data)
        version(wearer,body)
        cid=scope(data,body.get('customer_id') or wearer['customer_id'])
        if wearer['customer_id']!=cid:raise ValueError('登録後の顧客は変更できません。')
        if wearer.get('status')=='退職':raise ValueError('すでに退職している着用者です。')
        if _scheduled_transfer_row(c,wearer['id']):
            raise ValueError('すでに異動予定があります。先に取り消してください。')
        transfer_date=day(body.get('transfer_date',''),'異動日',True)
        to_site=_customer_site_id(data,cid,body.get('to_site_id'))
        if _site_key(wearer.get('site_id'))==to_site:
            raise ValueError('現在の所属拠点以外を選んでください。')
    today=_today_iso()
    _backup_rental(path,'rental-before-wearer-transfer')
    now=datetime.now().isoformat(timespec='seconds')
    with connection(path) as c:
        c.execute('BEGIN IMMEDIATE')
        try:
            wearer=existing(c,'wearers',body.get('wearer_id'),data)
            version(wearer,body)
            if wearer.get('status')=='退職':raise ValueError('すでに退職している着用者です。')
            if _scheduled_transfer_row(c,wearer['id']):
                raise ValueError('すでに異動予定があります。先に取り消してください。')
            transfer_date=day(body.get('transfer_date',''),'異動日',True)
            to_site=_customer_site_id(data,wearer['customer_id'],body.get('to_site_id'))
            if _site_key(wearer.get('site_id'))==to_site:
                raise ValueError('現在の所属拠点以外を選んでください。')
            from_site=wearer.get('site_id')
            cur=c.execute(
                'INSERT INTO wearer_transfers(wearer_id,customer_id,transfer_date,from_site_id,to_site_id,status,relabel_unit_ids,version,created_at,updated_at,applied_at) '
                'VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                (wearer['id'],wearer['customer_id'],transfer_date,from_site,to_site,'scheduled','[]',1,now,now,''),
            )
            transfer_id=int(cur.lastrowid)
            transfer=dict(c.execute('SELECT * FROM wearer_transfers WHERE id=?',(transfer_id,)).fetchone())
            if transfer_date<=today:
                relabel_ids=_apply_wearer_transfer_now(c,wearer,transfer,user,now)
                c.commit()
                return dict(
                    ok=True,id=transfer_id,wearer_id=wearer['id'],status='applied',
                    transfer_date=transfer_date,from_site_id=from_site,to_site_id=to_site,
                    site_id=to_site,relabel_unit_ids=relabel_ids,transfer_scheduled_date='',
                )
            emit(c,wearer['customer_id'],'wearer',wearer['id'],'異動予定',user,dict(
                transfer_id=transfer_id,transfer_date=transfer_date,
                from_site_id=from_site,to_site_id=to_site,status='scheduled',
            ))
            c.commit()
            return dict(
                ok=True,id=transfer_id,wearer_id=wearer['id'],status='scheduled',
                transfer_date=transfer_date,from_site_id=from_site,to_site_id=to_site,
                site_id=from_site,relabel_unit_ids=[],transfer_scheduled_date=transfer_date,
            )
        except Exception:
            c.rollback()
            raise


class WearerTransferBatchError(ValueError):
    """まとめて異動で1人でもできないとき。1人も変更しない。"""

    def __init__(self,failures):
        self.failures=list(failures or [])
        lines=['次の着用者は異動できないため、1人も変更していません。']
        for item in self.failures:
            lines.append(str(item.get('name') or item.get('wearer_id') or '')+': '+str(item.get('reason') or ''))
        super().__init__('\n'.join(lines))


def _prepare_wearer_transfer_batch(c,data,cid,items,to_site):
    prepared=[]
    failures=[]
    for item in items:
        name=''
        try:
            wearer=existing(c,'wearers',item['id'],data)
            name=wearer.get('name') or ''
            version(wearer,item)
            if wearer['customer_id']!=cid:raise ValueError('登録後の顧客は変更できません。')
            if wearer.get('status')=='退職':raise ValueError('すでに退職している着用者です。')
            if _scheduled_transfer_row(c,wearer['id']):
                raise ValueError('すでに異動予定があります。先に取り消してください。')
            if _site_key(wearer.get('site_id'))==to_site:
                raise ValueError('現在の所属拠点以外を選んでください。')
            prepared.append(wearer)
        except ValueError as e:
            failures.append(dict(wearer_id=item.get('id'),name=name or str(item.get('id') or ''),reason=str(e)))
    return prepared,failures


def _write_wearer_transfer(c,user,now,today,wearer,transfer_date,to_site):
    from_site=wearer.get('site_id')
    cur=c.execute(
        'INSERT INTO wearer_transfers(wearer_id,customer_id,transfer_date,from_site_id,to_site_id,status,relabel_unit_ids,version,created_at,updated_at,applied_at) '
        'VALUES(?,?,?,?,?,?,?,?,?,?,?)',
        (wearer['id'],wearer['customer_id'],transfer_date,from_site,to_site,'scheduled','[]',1,now,now,''),
    )
    transfer_id=int(cur.lastrowid)
    transfer=dict(c.execute('SELECT * FROM wearer_transfers WHERE id=?',(transfer_id,)).fetchone())
    if transfer_date<=today:
        relabel_ids=_apply_wearer_transfer_now(c,wearer,transfer,user,now)
        return dict(
            ok=True,id=transfer_id,wearer_id=wearer['id'],status='applied',
            transfer_date=transfer_date,from_site_id=from_site,to_site_id=to_site,
            site_id=to_site,relabel_unit_ids=relabel_ids,transfer_scheduled_date='',
        )
    emit(c,wearer['customer_id'],'wearer',wearer['id'],'異動予定',user,dict(
        transfer_id=transfer_id,transfer_date=transfer_date,
        from_site_id=from_site,to_site_id=to_site,status='scheduled',
    ))
    return dict(
        ok=True,id=transfer_id,wearer_id=wearer['id'],status='scheduled',
        transfer_date=transfer_date,from_site_id=from_site,to_site_id=to_site,
        site_id=from_site,relabel_unit_ids=[],transfer_scheduled_date=transfer_date,
    )


def wearer_transfer_batch(path,data,user,body):
    """チェックした着用者を同じ異動日・異動先へまとめて異動する。1人でもできないときは1人も変更しない。"""
    if not can_write(user):raise PermissionError('登録・貸与を行う権限がありません。')
    if not isinstance(body,dict):raise ValueError('入力を確認してください。')
    apply_due_wearer_leaves(path)
    apply_due_transfers(path)
    items=_batch_wearer_items(body)
    with connection(path) as c:
        cid=scope(data,body.get('customer_id'))
        transfer_date=day(body.get('transfer_date',''),'異動日',True)
        to_site=_customer_site_id(data,cid,body.get('to_site_id'))
        prepared,failures=_prepare_wearer_transfer_batch(c,data,cid,items,to_site)
        if failures:raise WearerTransferBatchError(failures)
        if not prepared:raise ValueError('対象の着用者を選んでください。')
    today=_today_iso()
    _backup_rental(path,'rental-before-wearer-transfer')
    now=datetime.now().isoformat(timespec='seconds')
    with connection(path) as c:
        c.execute('BEGIN IMMEDIATE')
        try:
            cid=scope(data,body.get('customer_id'))
            transfer_date=day(body.get('transfer_date',''),'異動日',True)
            to_site=_customer_site_id(data,cid,body.get('to_site_id'))
            prepared,failures=_prepare_wearer_transfer_batch(c,data,cid,items,to_site)
            if failures:raise WearerTransferBatchError(failures)
            results=[]
            for wearer in prepared:
                results.append(_write_wearer_transfer(c,user,now,today,wearer,transfer_date,to_site))
            c.commit()
            status=results[0]['status'] if results else ''
            return dict(
                ok=True,count=len(results),status=status,
                transfer_date=transfer_date,to_site_id=to_site,results=results,
            )
        except Exception:
            c.rollback()
            raise


def _cancel_wearer_transfer(path,data,user,body):
    with connection(path) as c:
        transfer_id=integer(body.get('transfer_id'),'異動')
        row=c.execute('SELECT * FROM wearer_transfers WHERE id=?',(transfer_id,)).fetchone()
        if not row:raise ValueError('対象が見つかりません。再読込してください。')
        transfer=dict(row)
        scope(data,transfer['customer_id'])
        if transfer.get('status') not in ('scheduled','applied'):
            raise ValueError('取り消す異動がありません。')
    _backup_rental(path,'rental-before-wearer-transfer')
    now=datetime.now().isoformat(timespec='seconds')
    with connection(path) as c:
        c.execute('BEGIN IMMEDIATE')
        try:
            row=c.execute('SELECT * FROM wearer_transfers WHERE id=?',(transfer_id,)).fetchone()
            if not row:raise ValueError('対象が見つかりません。再読込してください。')
            transfer=dict(row)
            scope(data,transfer['customer_id'])
            wearer_row=c.execute('SELECT * FROM wearers WHERE id=?',(transfer['wearer_id'],)).fetchone()
            if not wearer_row:raise ValueError('対象が見つかりません。再読込してください。')
            wearer=dict(wearer_row)
            if transfer.get('status')=='scheduled':
                _cancel_scheduled_transfer_row(c,transfer,user,now)
                c.commit()
                return dict(ok=True,id=transfer['id'],status='cancelled',site_id=wearer.get('site_id'))
            if transfer.get('status')!='applied':
                raise ValueError('取り消す異動がありません。')
            if _later_applied_transfer(c,transfer):
                raise ValueError('先に後の異動を取り消してください。')
            if _site_key(wearer.get('site_id'))!=_site_key(transfer.get('to_site_id')):
                raise ValueError('所属拠点が異動先と違うため取り消せません。')
            from_site=transfer.get('from_site_id')
            c.execute(
                'UPDATE wearers SET site_id=?,version=version+1,updated_at=? WHERE id=?',
                (from_site,now,wearer['id']),
            )
            from rental_management.wearer_move import restore_transfer_details
            restore_transfer_details(c,wearer,transfer,now)
            cleared=[]
            for unit_id in _parse_relabel_unit_ids(transfer.get('relabel_unit_ids')):
                unit=c.execute('SELECT id,IFNULL(relabel_needed,0) AS relabel_needed FROM units WHERE id=?',(unit_id,)).fetchone()
                if not unit or not int(unit['relabel_needed'] or 0):continue
                c.execute(
                    'UPDATE units SET relabel_needed=0,version=version+1,updated_at=? WHERE id=? AND IFNULL(relabel_needed,0)=1',
                    (now,unit_id),
                )
                cleared.append(int(unit_id))
            c.execute(
                "UPDATE wearer_transfers SET status='cancelled',version=version+1,updated_at=? WHERE id=?",
                (now,transfer['id']),
            )
            emit(c,transfer['customer_id'],'wearer',transfer['wearer_id'],'異動取消',user,dict(
                transfer_id=transfer['id'],transfer_date=transfer['transfer_date'],
                from_site_id=from_site,to_site_id=transfer.get('to_site_id'),
                status='cancelled',cleared_relabel_unit_ids=cleared,
            ))
            c.commit()
            return dict(ok=True,id=transfer['id'],status='cancelled',site_id=from_site,cleared_relabel_unit_ids=cleared)
        except Exception:
            c.rollback()
            raise


def wearer_transfer_list(path,data,params):
    """全顧客の異動予定または反映済み異動。閲覧範囲はユニフォーム管理と同じ。"""
    apply_due_wearer_leaves(path)
    apply_due_transfers(path)
    kind=str((params or {}).get('kind') or 'scheduled')
    if kind not in ('scheduled','applied'):raise ValueError('一覧の種類を確認してください。')
    allowed=[x['id'] for x in (data.get('customers') or [])]
    placeholder=','.join('?' for _ in allowed) or 'NULL'
    customer_names=_customer_name_map(data)
    site_names=_site_name_map(data)
    with connection(path) as c:
        rows=[]
        if _wearer_transfers_ready(c):
            for row in c.execute(
                'SELECT t.*,w.name AS wearer_name,w.status AS wearer_status,w.site_id AS wearer_site_id '
                'FROM wearer_transfers t JOIN wearers w ON w.id=t.wearer_id '
                'WHERE t.status=? AND t.customer_id IN ('+placeholder+') '
                'ORDER BY t.transfer_date,t.id',
                [kind,*allowed],
            ):
                item=dict(row)
                rows.append(dict(
                    id=item['id'],
                    kind='wearer',
                    wearer_id=item['wearer_id'],
                    customer_id=item['customer_id'],
                    customer_name=_lookup_customer_name(customer_names,item['customer_id']),
                    wearer_name=item.get('wearer_name') or '',
                    barcode='',
                    from_wearer_id=item['wearer_id'],
                    to_wearer_id=item['wearer_id'],
                    from_wearer_name='',
                    to_wearer_name='',
                    transfer_date=item.get('transfer_date') or '',
                    from_site_id=item.get('from_site_id'),
                    from_site_name=_lookup_site_name(site_names,item.get('from_site_id')),
                    to_site_id=item.get('to_site_id'),
                    to_site_name=_lookup_site_name(site_names,item.get('to_site_id')),
                    status=item.get('status') or '',
                    version=item.get('version'),
                ))
        if _unit_transfers_ready(c):
            for row in c.execute(
                'SELECT t.*,fw.name AS from_wearer_name,tw.name AS to_wearer_name '
                'FROM unit_transfers t '
                'JOIN wearers fw ON fw.id=t.from_wearer_id '
                'JOIN wearers tw ON tw.id=t.to_wearer_id '
                'WHERE t.status=? AND t.customer_id IN ('+placeholder+') '
                'ORDER BY t.transfer_date,t.id',
                [kind,*allowed],
            ):
                item=dict(row)
                rows.append(dict(
                    id=item['id'],
                    kind='unit',
                    wearer_id=item['from_wearer_id'],
                    unit_id=item['unit_id'],
                    customer_id=item['customer_id'],
                    customer_name=_lookup_customer_name(customer_names,item['customer_id']),
                    wearer_name=item.get('from_wearer_name') or '',
                    barcode=item.get('barcode') or '',
                    from_wearer_id=item['from_wearer_id'],
                    to_wearer_id=item['to_wearer_id'],
                    from_wearer_name=item.get('from_wearer_name') or '',
                    to_wearer_name=item.get('to_wearer_name') or '',
                    transfer_date=item.get('transfer_date') or '',
                    from_site_id=item.get('from_site_id'),
                    from_site_name=_lookup_site_name(site_names,item.get('from_site_id')),
                    to_site_id=item.get('to_site_id'),
                    to_site_name=_lookup_site_name(site_names,item.get('to_site_id')),
                    status=item.get('status') or '',
                    version=item.get('version'),
                ))
        rows.sort(key=lambda item:(item.get('transfer_date') or '',0 if item.get('kind')=='wearer' else 1,item.get('id') or 0))
        return dict(rows=rows,total=len(rows),kind=kind)


def _unit_transfers_ready(c):
    return _table_exists(c,'unit_transfers')


def _ensure_unit_transfers(path):
    """既存DBへバーコード単位の異動記録表を足す。追加前にバックアップする。"""
    with closing(sqlite3.connect(path,timeout=15)) as probe:
        tables={r[0] for r in probe.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'units' not in tables:return
        if 'unit_transfers' in tables:
            probe.execute('CREATE INDEX IF NOT EXISTS unit_transfers_customer_status ON unit_transfers(status,customer_id,transfer_date,id)')
            probe.commit()
            return
    _backup_rental(path,'rental-before-unit-transfers')
    with closing(sqlite3.connect(path,timeout=15)) as c:
        c.execute('PRAGMA foreign_keys=ON')
        c.executescript("""
CREATE TABLE IF NOT EXISTS unit_transfers(id INTEGER PRIMARY KEY,unit_id INTEGER NOT NULL,loan_id INTEGER NOT NULL,barcode TEXT NOT NULL,customer_id INTEGER NOT NULL,transfer_date TEXT NOT NULL,from_wearer_id INTEGER NOT NULL,to_wearer_id INTEGER NOT NULL,from_site_id TEXT,to_site_id TEXT NOT NULL,from_contract_id INTEGER,to_contract_id INTEGER,status TEXT NOT NULL,relabel_set INTEGER NOT NULL DEFAULT 0,version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,applied_at TEXT NOT NULL DEFAULT '');
CREATE UNIQUE INDEX IF NOT EXISTS unit_transfers_one_scheduled ON unit_transfers(unit_id) WHERE status='scheduled';
CREATE INDEX IF NOT EXISTS unit_transfers_status ON unit_transfers(status,transfer_date,id);
CREATE INDEX IF NOT EXISTS unit_transfers_unit ON unit_transfers(unit_id,status,id);
CREATE INDEX IF NOT EXISTS unit_transfers_customer_status ON unit_transfers(status,customer_id,transfer_date,id);
""")
        c.commit()


def _scheduled_unit_transfer_row(c,unit_id):
    if not _unit_transfers_ready(c):return None
    row=c.execute(
        "SELECT * FROM unit_transfers WHERE unit_id=? AND status='scheduled'",
        (unit_id,),
    ).fetchone()
    return dict(row) if row else None


def _unit_by_barcode(c,barcode):
    code=text(barcode,'バーコード番号',150,True)
    row=c.execute('SELECT * FROM units WHERE barcode=?',(code,)).fetchone()
    return dict(row) if row else None


def _active_loan_for_unit(c,unit_id):
    row=c.execute(
        'SELECT * FROM loans WHERE unit_id=? AND returned_date IS NULL',
        (unit_id,),
    ).fetchone()
    return dict(row) if row else None


def _unit_in_use(unit,loan):
    return bool(loan) and not int((unit or {}).get('unreturned') or 0)


def _wearer_name(c,wearer_id):
    row=c.execute('SELECT name FROM wearers WHERE id=?',(wearer_id,)).fetchone()
    return (row['name'] if row else '') or ''


def _unit_product_payload(unit):
    return dict(
        customer_product_id=unit.get('customer_product_id'),
        product_id=unit.get('product_id'),
        custom_item_key=unit.get('custom_item_key') or '',
        custom_item_name=unit.get('custom_item_name') or '',
        size=unit.get('size') or '',
    )


def resolve_unit_transfer_contract(c,wearer,unit,loan,on_date):
    """異動先の着用者がその商品を使える契約。決められないときは保存しない。"""
    ids=wearer_contract_ids(c,wearer['id'])
    if not ids:raise ValueError('異動先の着用者がこの商品を使える契約を決められません。')
    relation=loan.get('relation_type') or '貸与'
    custom_key=(unit.get('custom_item_key') or '').strip()
    for contract_id in ids:
        row=c.execute('SELECT * FROM contracts WHERE id=?',(contract_id,)).fetchone()
        if not row:continue
        contract=dict(row)
        if contract.get('customer_id')!=wearer.get('customer_id'):continue
        if not contract.get('active'):continue
        if on_date<contract['start_date'] or (contract.get('end_date') and on_date>contract['end_date']):
            continue
        is_cl=contract.get('service_type') in ('CL','クリーニングのみ')
        if (relation=='着用登録')!=is_cl:continue
        if is_custom_item_key(custom_key):
            if not c.execute('SELECT 1 FROM contract_custom_lines WHERE contract_id=? AND item_key=?',(contract['id'],custom_key)).fetchone():
                continue
        elif not c.execute('SELECT 1 FROM contract_lines WHERE contract_id=? AND customer_product_id=?',(contract['id'],unit['customer_product_id'])).fetchone():
            continue
        return contract
    raise ValueError('異動先の着用者がこの商品を使える契約を決められません。')


def _destination_wearer_for_unit_transfer(c,data,cid,to_wearer_id,to_site_id,from_wearer_id):
    wearer=existing(c,'wearers',to_wearer_id,data)
    if wearer['customer_id']!=cid:raise ValueError('同じ顧客の着用者を選んでください。')
    if wearer.get('status')=='退職':raise ValueError('退職した着用者へは異動できません。')
    if int(wearer['id'])==int(from_wearer_id):raise ValueError('今の着用者以外を選んでください。')
    if _site_key(wearer.get('site_id'))!=_site_key(to_site_id):
        raise ValueError('選んだ拠点の着用者を選んでください。')
    return wearer


def _lookup_unit_transfer_target(c,data,customer_id,barcode):
    try:cid=scope(data,int(customer_id))
    except (TypeError,ValueError):raise ValueError('顧客を確認してください。')
    unit=_unit_by_barcode(c,barcode)
    if not unit:raise ValueError('見つからない番号です。')
    if unit['customer_id']!=cid:raise ValueError('この顧客のバーコードではありません。')
    loan=_active_loan_for_unit(c,unit['id'])
    if not _unit_in_use(unit,loan):raise ValueError('使用中でない番号です。')
    wearer=existing(c,'wearers',loan['wearer_id'],data)
    scheduled=_scheduled_unit_transfer_row(c,unit['id'])
    payload=dict(
        ok=True,
        unit_id=unit['id'],
        loan_id=loan['id'],
        barcode=unit['barcode'],
        customer_id=cid,
        wearer_id=wearer['id'],
        wearer_name=wearer.get('name') or '',
        site_id=wearer.get('site_id'),
        site_name=_site_name(data,wearer.get('site_id')),
        relation_type=loan.get('relation_type') or '',
        scheduled_transfer_id=scheduled['id'] if scheduled else None,
        transfer_scheduled_date=(scheduled or {}).get('transfer_date') or '',
    )
    payload.update(_unit_product_payload(unit))
    return payload,unit,loan,wearer


def unit_transfer_lookup(path,data,params):
    """バーコード番号から、使用中の商品・着用者・拠点を返す。"""
    apply_due_wearer_leaves(path)
    apply_due_transfers(path)
    with connection(path) as c:
        payload,_unit,_loan,_wearer=_lookup_unit_transfer_target(
            c,data,(params or {}).get('customer_id'),(params or {}).get('barcode') or '',
        )
        return payload


def _cancel_scheduled_unit_transfer_row(c,transfer,user,now,reason=''):
    c.execute(
        "UPDATE unit_transfers SET status='cancelled',version=version+1,updated_at=? WHERE id=? AND status='scheduled'",
        (now,transfer['id']),
    )
    payload=dict(
        transfer_id=transfer['id'],transfer_date=transfer['transfer_date'],
        barcode=transfer.get('barcode'),from_wearer_id=transfer.get('from_wearer_id'),
        to_wearer_id=transfer.get('to_wearer_id'),from_site_id=transfer.get('from_site_id'),
        to_site_id=transfer.get('to_site_id'),status='cancelled',
    )
    if reason:payload['reason']=reason
    emit(c,transfer['customer_id'],'unit',transfer['unit_id'],'異動予定取消',user,payload)


def _apply_unit_transfer_now(c,unit,loan,from_wearer,to_wearer,transfer,user,now):
    contract=resolve_unit_transfer_contract(c,to_wearer,unit,loan,transfer['transfer_date'])
    c.execute(
        'UPDATE loans SET wearer_id=?,contract_id=?,version=version+1,updated_at=? WHERE id=? AND returned_date IS NULL',
        (to_wearer['id'],contract['id'],now,loan['id']),
    )
    relabel_set=0
    if not int(unit.get('relabel_needed') or 0):
        c.execute(
            'UPDATE units SET relabel_needed=1,version=version+1,updated_at=? WHERE id=? AND IFNULL(relabel_needed,0)=0',
            (now,unit['id']),
        )
        relabel_set=1
    else:
        c.execute(
            'UPDATE units SET version=version+1,updated_at=? WHERE id=?',
            (now,unit['id']),
        )
    c.execute(
        "UPDATE unit_transfers SET status='applied',loan_id=?,from_wearer_id=?,from_site_id=?,from_contract_id=?,to_contract_id=?,relabel_set=?,applied_at=?,version=version+1,updated_at=? WHERE id=?",
        (loan['id'],from_wearer['id'],from_wearer.get('site_id'),loan.get('contract_id'),contract['id'],relabel_set,now,now,transfer['id']),
    )
    emit(c,unit['customer_id'],'unit',unit['id'],'異動',user,dict(
        transfer_id=transfer['id'],transfer_date=transfer['transfer_date'],
        barcode=unit.get('barcode'),from_wearer_id=from_wearer['id'],to_wearer_id=to_wearer['id'],
        from_site_id=from_wearer.get('site_id'),to_site_id=transfer.get('to_site_id'),
        from_contract_id=loan.get('contract_id'),to_contract_id=contract['id'],
        status='applied',relabel_set=relabel_set,
    ))
    return dict(relabel_set=relabel_set,to_contract_id=contract['id'])


def _due_unit_transfer_ids(c,today):
    if not _unit_transfers_ready(c):return []
    return [int(r[0]) for r in c.execute(
        "SELECT id FROM unit_transfers WHERE status='scheduled' AND transfer_date<=? ORDER BY transfer_date,id",
        (today,),
    )]


def apply_due_unit_transfers(path,today=None):
    """予定日が今日以前のバーコード異動を反映する。使用中でない、または異動先が退職なら取り消す。"""
    today=_today_iso(today)
    with closing(sqlite3.connect(path,timeout=15)) as probe:
        probe.row_factory=sqlite3.Row
        if not _table_exists(probe,'unit_transfers'):
            _mark_due_checked('unit_transfer',path,today)
            return dict(ok=True,applied=0)
        due=_due_unit_transfer_ids(probe,today)
        if _due_checked('unit_transfer',path,today) and not due:
            return dict(ok=True,applied=0)
    if not due:
        _mark_due_checked('unit_transfer',path,today)
        return dict(ok=True,applied=0)
    _backup_rental(path,'rental-before-scheduled-unit-transfer')
    now=datetime.now().isoformat(timespec='seconds')
    applied=0
    with connection(path) as c:
        c.execute('BEGIN IMMEDIATE')
        try:
            for transfer_id in _due_unit_transfer_ids(c,today):
                row=c.execute('SELECT * FROM unit_transfers WHERE id=?',(transfer_id,)).fetchone()
                if not row:continue
                transfer=dict(row)
                if transfer.get('status')!='scheduled':continue
                scheduled=str(transfer.get('transfer_date') or '')
                if not scheduled or scheduled>today:continue
                unit_row=c.execute('SELECT * FROM units WHERE id=?',(transfer['unit_id'],)).fetchone()
                if not unit_row:
                    _cancel_scheduled_unit_transfer_row(c,transfer,TRANSFER_APPLY_ACTOR,now,reason='missing_unit')
                    applied+=1
                    continue
                unit=dict(unit_row)
                loan=_active_loan_for_unit(c,unit['id'])
                if not _unit_in_use(unit,loan) or int(loan['wearer_id'])!=int(transfer['from_wearer_id']):
                    _cancel_scheduled_unit_transfer_row(c,transfer,TRANSFER_APPLY_ACTOR,now,reason='not_in_use')
                    applied+=1
                    continue
                to_row=c.execute('SELECT * FROM wearers WHERE id=?',(transfer['to_wearer_id'],)).fetchone()
                if not to_row or dict(to_row).get('status')=='退職':
                    _cancel_scheduled_unit_transfer_row(c,transfer,TRANSFER_APPLY_ACTOR,now,reason='retired')
                    applied+=1
                    continue
                from_row=c.execute('SELECT * FROM wearers WHERE id=?',(loan['wearer_id'],)).fetchone()
                if not from_row:
                    _cancel_scheduled_unit_transfer_row(c,transfer,TRANSFER_APPLY_ACTOR,now,reason='missing_wearer')
                    applied+=1
                    continue
                try:
                    _apply_unit_transfer_now(
                        c,unit,loan,dict(from_row),dict(to_row),transfer,TRANSFER_APPLY_ACTOR,now,
                    )
                except ValueError:
                    _cancel_scheduled_unit_transfer_row(c,transfer,TRANSFER_APPLY_ACTOR,now,reason='contract')
                applied+=1
            c.commit()
        except Exception:
            c.rollback()
            raise
    _mark_due_checked('unit_transfer',path,today)
    return dict(ok=True,applied=applied)


def _later_applied_unit_transfer(c,transfer):
    applied_at=str(transfer.get('applied_at') or transfer.get('updated_at') or '')
    row=c.execute(
        "SELECT id FROM unit_transfers WHERE unit_id=? AND status='applied' AND id!=? AND ("
        "IFNULL(applied_at,'')>? OR (IFNULL(applied_at,'')=? AND id>?)"
        ") ORDER BY applied_at,id LIMIT 1",
        (transfer['unit_id'],transfer['id'],applied_at,applied_at,transfer['id']),
    ).fetchone()
    return dict(row) if row else None


def _unit_transfer_request_target(c,data,body):
    cid=scope(data,body.get('customer_id'))
    if body.get('unit_id'):
        unit=existing(c,'units',body.get('unit_id'),data)
        if unit['customer_id']!=cid:raise ValueError('登録後の顧客は変更できません。')
        loan=_active_loan_for_unit(c,unit['id'])
        if not _unit_in_use(unit,loan):raise ValueError('使用中でない番号です。')
        wearer=existing(c,'wearers',loan['wearer_id'],data)
        return cid,unit,loan,wearer
    _payload,unit,loan,wearer=_lookup_unit_transfer_target(c,data,cid,body.get('barcode') or '')
    return cid,unit,loan,wearer


def _prepare_unit_transfer(c,data,body,transfer_date,to_site,to_wearer_id):
    cid,unit,loan,wearer=_unit_transfer_request_target(c,data,body)
    if _scheduled_unit_transfer_row(c,unit['id']):
        raise ValueError('すでに異動予定があります。先に取り消してください。')
    to_wearer=_destination_wearer_for_unit_transfer(c,data,cid,to_wearer_id,to_site,wearer['id'])
    contract=resolve_unit_transfer_contract(c,to_wearer,unit,loan,transfer_date)
    return cid,unit,loan,wearer,to_wearer,contract


def _write_unit_transfer(c,user,now,today,cid,unit,loan,wearer,to_wearer,to_site,transfer_date,contract):
    cur=c.execute(
        'INSERT INTO unit_transfers(unit_id,loan_id,barcode,customer_id,transfer_date,from_wearer_id,to_wearer_id,from_site_id,to_site_id,from_contract_id,to_contract_id,status,relabel_set,version,created_at,updated_at,applied_at) '
        'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
        (unit['id'],loan['id'],unit['barcode'],cid,transfer_date,wearer['id'],to_wearer['id'],wearer.get('site_id'),to_site,loan.get('contract_id'),contract['id'],'scheduled',0,1,now,now,''),
    )
    transfer_id=int(cur.lastrowid)
    transfer=dict(c.execute('SELECT * FROM unit_transfers WHERE id=?',(transfer_id,)).fetchone())
    if transfer_date<=today:
        applied=_apply_unit_transfer_now(c,unit,loan,wearer,to_wearer,transfer,user,now)
        return dict(
            ok=True,id=transfer_id,kind='unit',unit_id=unit['id'],barcode=unit['barcode'],
            status='applied',transfer_date=transfer_date,from_wearer_id=wearer['id'],
            to_wearer_id=to_wearer['id'],from_site_id=wearer.get('site_id'),to_site_id=to_site,
            relabel_set=applied['relabel_set'],to_contract_id=applied['to_contract_id'],
        )
    emit(c,cid,'unit',unit['id'],'異動予定',user,dict(
        transfer_id=transfer_id,transfer_date=transfer_date,barcode=unit['barcode'],
        from_wearer_id=wearer['id'],to_wearer_id=to_wearer['id'],
        from_site_id=wearer.get('site_id'),to_site_id=to_site,status='scheduled',
    ))
    return dict(
        ok=True,id=transfer_id,kind='unit',unit_id=unit['id'],barcode=unit['barcode'],
        status='scheduled',transfer_date=transfer_date,from_wearer_id=wearer['id'],
        to_wearer_id=to_wearer['id'],from_site_id=wearer.get('site_id'),to_site_id=to_site,
        relabel_set=0,to_contract_id=contract['id'],
    )


def unit_transfer(path,data,user,body):
    """バーコード1枚の異動。今日以前なら登録先とラベル替え、未来なら予定だけ保存する。"""
    if not can_write(user):raise PermissionError('登録・貸与を行う権限がありません。')
    if not isinstance(body,dict):raise ValueError('入力を確認してください。')
    apply_due_wearer_leaves(path)
    apply_due_transfers(path)
    action=body.get('action') or 'transfer'
    if action not in ('transfer','cancel'):raise ValueError('操作を確認してください。')
    if action=='cancel':
        return _cancel_unit_transfer(path,data,user,body)
    with connection(path) as c:
        cid,unit,loan,wearer=_unit_transfer_request_target(c,data,body)
        if _scheduled_unit_transfer_row(c,unit['id']):
            raise ValueError('すでに異動予定があります。先に取り消してください。')
        transfer_date=day(body.get('transfer_date',''),'異動日',True)
        to_site=_customer_site_id(data,cid,body.get('to_site_id'))
        to_wearer=_destination_wearer_for_unit_transfer(c,data,cid,body.get('to_wearer_id'),to_site,wearer['id'])
        resolve_unit_transfer_contract(c,to_wearer,unit,loan,transfer_date)
    today=_today_iso()
    _backup_rental(path,'rental-before-unit-transfer')
    now=datetime.now().isoformat(timespec='seconds')
    with connection(path) as c:
        c.execute('BEGIN IMMEDIATE')
        try:
            transfer_date=day(body.get('transfer_date',''),'異動日',True)
            cid=scope(data,body.get('customer_id'))
            to_site=_customer_site_id(data,cid,body.get('to_site_id'))
            cid,unit,loan,wearer,to_wearer,contract=_prepare_unit_transfer(
                c,data,body,transfer_date,to_site,body.get('to_wearer_id'),
            )
            result=_write_unit_transfer(
                c,user,now,today,cid,unit,loan,wearer,to_wearer,to_site,transfer_date,contract,
            )
            c.commit()
            return result
        except Exception:
            c.rollback()
            raise


class UnitTransferBatchError(ValueError):
    """まとめて異動で1枚でもできないとき。1枚も保存しない。"""

    def __init__(self,failures):
        self.failures=list(failures or [])
        lines=['次のバーコードは異動できないため、1枚も保存していません。']
        for item in self.failures:
            lines.append(str(item.get('barcode') or '')+': '+str(item.get('reason') or ''))
        super().__init__('\n'.join(lines))


def _batch_unit_transfer_barcodes(body):
    raw=body.get('barcodes')
    if not isinstance(raw,list) or not raw:
        raise ValueError('異動するバーコードがありません。')
    if len(raw)>500:raise ValueError('一度に異動できる件数を超えています。')
    codes=[]
    seen=set()
    for item in raw:
        code=text(item,'バーコード番号',150,True)
        if code in seen:raise ValueError('同じバーコードが重複しています。')
        seen.add(code)
        codes.append(code)
    return codes


def _prepare_unit_transfer_batch(c,data,cid,barcodes,transfer_date,to_site,to_wearer_id):
    prepared=[]
    failures=[]
    for barcode in barcodes:
        try:
            item=_prepare_unit_transfer(
                c,data,dict(customer_id=cid,barcode=barcode),transfer_date,to_site,to_wearer_id,
            )
            prepared.append(item)
        except ValueError as e:
            failures.append(dict(barcode=barcode,reason=str(e)))
    return prepared,failures


def unit_transfer_batch(path,data,user,body):
    """一覧のバーコードを同じ異動日・拠点・着用者へまとめて異動する。1枚でもできないときは1枚も保存しない。"""
    if not can_write(user):raise PermissionError('登録・貸与を行う権限がありません。')
    if not isinstance(body,dict):raise ValueError('入力を確認してください。')
    apply_due_wearer_leaves(path)
    apply_due_transfers(path)
    barcodes=_batch_unit_transfer_barcodes(body)
    with connection(path) as c:
        cid=scope(data,body.get('customer_id'))
        transfer_date=day(body.get('transfer_date',''),'異動日',True)
        to_site=_customer_site_id(data,cid,body.get('to_site_id'))
        prepared,failures=_prepare_unit_transfer_batch(
            c,data,cid,barcodes,transfer_date,to_site,body.get('to_wearer_id'),
        )
        if failures:raise UnitTransferBatchError(failures)
        if not prepared:raise ValueError('異動するバーコードがありません。')
    today=_today_iso()
    _backup_rental(path,'rental-before-unit-transfer')
    now=datetime.now().isoformat(timespec='seconds')
    with connection(path) as c:
        c.execute('BEGIN IMMEDIATE')
        try:
            cid=scope(data,body.get('customer_id'))
            transfer_date=day(body.get('transfer_date',''),'異動日',True)
            to_site=_customer_site_id(data,cid,body.get('to_site_id'))
            prepared,failures=_prepare_unit_transfer_batch(
                c,data,cid,barcodes,transfer_date,to_site,body.get('to_wearer_id'),
            )
            if failures:raise UnitTransferBatchError(failures)
            results=[]
            for cid,unit,loan,wearer,to_wearer,contract in prepared:
                results.append(_write_unit_transfer(
                    c,user,now,today,cid,unit,loan,wearer,to_wearer,to_site,transfer_date,contract,
                ))
            c.commit()
            status=results[0]['status'] if results else ''
            return dict(
                ok=True,kind='unit',count=len(results),status=status,
                transfer_date=transfer_date,to_site_id=to_site,
                to_wearer_id=results[0]['to_wearer_id'] if results else None,
                results=results,
            )
        except Exception:
            c.rollback()
            raise


class UnitReturnBatchError(ValueError):
    """まとめて返却で1件でもできないとき。1件も変更しない。"""

    def __init__(self,failures):
        self.failures=list(failures or [])
        lines=['次のバーコードは処理できないため、1件も変更していません。']
        for item in self.failures:
            lines.append(str(item.get('barcode') or '')+': '+str(item.get('reason') or ''))
        super().__init__('\n'.join(lines))


def _loan_status_kind(loan,unit):
    if loan and loan.get('returned_date'):return 'returned'
    if unit and int(unit.get('unreturned') or 0):return 'unreturned'
    return 'in_use'


def _batch_unit_return_items(body):
    raw=body.get('items')
    if not isinstance(raw,list) or not raw:
        raise ValueError('対象のバーコードを選んでください。')
    if len(raw)>500:raise ValueError('一度に処理できる件数を超えています。')
    items=[]
    seen=set()
    for entry in raw:
        if not isinstance(entry,dict):raise ValueError('入力を確認してください。')
        ident=integer(entry.get('id'),'対象')
        if ident in seen:raise ValueError('同じバーコードが重複しています。')
        seen.add(ident)
        items.append(dict(id=ident,version=entry.get('version'),barcode=str(entry.get('barcode') or '')))
    return items


def _prepare_unit_return_batch(c,data,cid,items,expected_status):
    prepared=[]
    failures=[]
    today=date.today().isoformat()
    for item in items:
        barcode=item.get('barcode') or ''
        try:
            row=existing(c,'loans',item['id'],data)
            unit=existing(c,'units',row['unit_id'],data)
            barcode=unit.get('barcode') or barcode
            if row['customer_id']!=cid:raise ValueError('この顧客のバーコードではありません。')
            version(row,item)
            kind=_loan_status_kind(row,unit)
            if expected_status=='in_use':
                if kind!='in_use':
                    raise ValueError('使用中でない番号です。' if kind!='returned' else 'この貸与は返却済みです。')
                action='mark_unreturned'
                payload=dict(entity='loan',action=action,id=row['id'],version=row['version'])
            else:
                if kind!='unreturned':
                    raise ValueError('この貸与は返却済みです。' if kind=='returned' else '未返却ではありません。')
                action='unassign' if row.get('relation_type')=='着用登録' else 'return'
                payload=dict(
                    entity='loan',action=action,id=row['id'],version=row['version'],
                    returned_date=today,return_notes='',
                )
            prepared.append(dict(row=row,action=action,payload=payload,barcode=barcode))
        except ValueError as e:
            failures.append(dict(barcode=barcode or str(item.get('id') or ''),reason=str(e)))
    return prepared,failures


def unit_return_batch(path,data,user,body):
    """チェックしたバーコードをまとめて未返却または返却済にする。1件でもできないときは1件も変更しない。"""
    if not can_write(user):raise PermissionError('登録・貸与を行う権限がありません。')
    if not isinstance(body,dict):raise ValueError('入力を確認してください。')
    apply_due_wearer_leaves(path)
    apply_due_transfers(path)
    expected_status=str(body.get('expected_status') or '')
    if expected_status not in ('in_use','unreturned'):raise ValueError('操作を確認してください。')
    items=_batch_unit_return_items(body)
    with connection(path) as c:
        cid=scope(data,body.get('customer_id'))
        prepared,failures=_prepare_unit_return_batch(c,data,cid,items,expected_status)
        if failures:raise UnitReturnBatchError(failures)
        if not prepared:raise ValueError('対象のバーコードを選んでください。')
    with connection(path) as c:
        c.execute('BEGIN IMMEDIATE')
        try:
            cid=scope(data,body.get('customer_id'))
            prepared,failures=_prepare_unit_return_batch(c,data,cid,items,expected_status)
            if failures:raise UnitReturnBatchError(failures)
            results=[]
            for item in prepared:
                results.append(loan_action(c,data,user,item['payload'],item['row'],item['action']))
            c.commit()
            return dict(ok=True,count=len(results),status=expected_status,results=results)
        except Exception:
            c.rollback()
            raise


def _cancel_unit_transfer(path,data,user,body):
    with connection(path) as c:
        transfer_id=integer(body.get('transfer_id'),'異動')
        row=c.execute('SELECT * FROM unit_transfers WHERE id=?',(transfer_id,)).fetchone()
        if not row:raise ValueError('対象が見つかりません。再読込してください。')
        transfer=dict(row)
        scope(data,transfer['customer_id'])
        if transfer.get('status') not in ('scheduled','applied'):
            raise ValueError('取り消す異動がありません。')
    _backup_rental(path,'rental-before-unit-transfer')
    now=datetime.now().isoformat(timespec='seconds')
    with connection(path) as c:
        c.execute('BEGIN IMMEDIATE')
        try:
            row=c.execute('SELECT * FROM unit_transfers WHERE id=?',(transfer_id,)).fetchone()
            if not row:raise ValueError('対象が見つかりません。再読込してください。')
            transfer=dict(row)
            scope(data,transfer['customer_id'])
            unit_row=c.execute('SELECT * FROM units WHERE id=?',(transfer['unit_id'],)).fetchone()
            if not unit_row:raise ValueError('対象が見つかりません。再読込してください。')
            unit=dict(unit_row)
            if transfer.get('status')=='scheduled':
                _cancel_scheduled_unit_transfer_row(c,transfer,user,now)
                c.commit()
                return dict(ok=True,id=transfer['id'],kind='unit',status='cancelled',barcode=unit.get('barcode'))
            if transfer.get('status')!='applied':
                raise ValueError('取り消す異動がありません。')
            if _later_applied_unit_transfer(c,transfer):
                raise ValueError('先に後の異動を取り消してください。')
            loan=_active_loan_for_unit(c,unit['id'])
            if not loan or int(loan['wearer_id'])!=int(transfer['to_wearer_id']):
                raise ValueError('登録先が異動先の着用者と違うため取り消せません。')
            from_wearer=existing(c,'wearers',transfer['from_wearer_id'],data)
            c.execute(
                'UPDATE loans SET wearer_id=?,contract_id=?,version=version+1,updated_at=? WHERE id=?',
                (from_wearer['id'],transfer.get('from_contract_id') or loan.get('contract_id'),now,loan['id']),
            )
            cleared=0
            if int(transfer.get('relabel_set') or 0) and int(unit.get('relabel_needed') or 0):
                c.execute(
                    'UPDATE units SET relabel_needed=0,version=version+1,updated_at=? WHERE id=? AND IFNULL(relabel_needed,0)=1',
                    (now,unit['id']),
                )
                cleared=1
            c.execute(
                "UPDATE unit_transfers SET status='cancelled',version=version+1,updated_at=? WHERE id=?",
                (now,transfer['id']),
            )
            emit(c,transfer['customer_id'],'unit',transfer['unit_id'],'異動取消',user,dict(
                transfer_id=transfer['id'],transfer_date=transfer['transfer_date'],
                barcode=transfer.get('barcode'),from_wearer_id=transfer.get('from_wearer_id'),
                to_wearer_id=transfer.get('to_wearer_id'),status='cancelled',cleared_relabel=cleared,
            ))
            c.commit()
            return dict(ok=True,id=transfer['id'],kind='unit',status='cancelled',barcode=unit.get('barcode'),cleared_relabel=cleared)
        except Exception:
            c.rollback()
            raise


IDCODE_LOAN_ISSUED_FROM_ACQUIRED='idcode_loan_issued_from_acquired'


def _idcode_imported_loans_for_issued_date_fix(c):
    """取り込みで作った貸与だけを返す。画面発行や取り込み以外の個体は含めない。"""
    return list(c.execute(
        "SELECT l.id AS loan_id, IFNULL(u.acquired_date,'') AS acquired_date "
        "FROM loans l "
        "JOIN units u ON u.id=l.unit_id "
        "WHERE IFNULL(u.external_key,'') LIKE 'oldmc:%' "
        "AND EXISTS ("
        "SELECT 1 FROM events e "
        "WHERE e.entity='loan' AND e.entity_id=l.id AND e.action='取込'"
        ")"
    ))


def _fix_idcode_loan_issued_dates(path):
    """識別コード取込の貸与開始日を、個体の登録年月日へ一度だけ揃える。"""
    with closing(sqlite3.connect(path,timeout=15)) as probe:
        probe.row_factory=sqlite3.Row
        marked=probe.execute(
            "SELECT value FROM rental_meta WHERE key=?",
            (IDCODE_LOAN_ISSUED_FROM_ACQUIRED,),
        ).fetchone()
        if marked:
            return
        tables={r[0] for r in probe.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'loans','units','events','rental_meta'}<=tables:
            return
        rows=_idcode_imported_loans_for_issued_date_fix(probe)
    if rows:
        _backup_rental(path,'rental-before-idcode-issued-date')
    now=datetime.now().isoformat(timespec='seconds')
    with closing(sqlite3.connect(path,timeout=15)) as c:
        c.row_factory=sqlite3.Row
        c.execute('PRAGMA foreign_keys=ON')
        try:
            c.execute('BEGIN IMMEDIATE')
            try:
                marked=c.execute(
                    "SELECT value FROM rental_meta WHERE key=?",
                    (IDCODE_LOAN_ISSUED_FROM_ACQUIRED,),
                ).fetchone()
                if marked:
                    c.rollback()
                    return
                for row in _idcode_imported_loans_for_issued_date_fix(c):
                    c.execute(
                        'UPDATE loans SET issued_date=?, updated_at=? WHERE id=?',
                        (row['acquired_date'] or '', now, row['loan_id']),
                    )
                c.execute(
                    'INSERT OR REPLACE INTO rental_meta(key,value) VALUES(?,?)',
                    (IDCODE_LOAN_ISSUED_FROM_ACQUIRED,'1'),
                )
                c.commit()
            except Exception:
                c.rollback()
                raise
        finally:
            c.execute('PRAGMA foreign_keys=ON')


def _migrate_optional_employee_code(c):
    """空の管理番号が複数あっても保存できるよう、顧客内一意を部分インデックスに切り替える。

    呼び出し側がトランザクション開始前に PRAGMA foreign_keys=OFF しておくこと。
    """
    if not _wearers_has_employee_unique_constraint(c):
        return
    cols=[r[1] for r in c.execute('PRAGMA table_info(wearers)')]
    c.execute("""CREATE TABLE wearers_new(
        id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL,employee_code TEXT NOT NULL DEFAULT '',
        name TEXT NOT NULL,kana TEXT NOT NULL DEFAULT '',site_id TEXT,department TEXT NOT NULL DEFAULT '',
        contract_id INTEGER REFERENCES contracts(id),status TEXT NOT NULL DEFAULT '在籍',
        joined_date TEXT NOT NULL DEFAULT '',left_date TEXT NOT NULL DEFAULT '',size_notes TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '',version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,
        external_key TEXT UNIQUE,staff_code TEXT NOT NULL DEFAULT '',barcode_color TEXT NOT NULL DEFAULT '',
        name_color TEXT NOT NULL DEFAULT '',name_label TEXT NOT NULL DEFAULT '',service_start_date TEXT NOT NULL DEFAULT '',
        kana_reading TEXT
    )""")
    present={r[1] for r in c.execute('PRAGMA table_info(wearers_new)')}
    copy_cols=[x for x in cols if x in present]
    c.execute('INSERT INTO wearers_new('+ ','.join(copy_cols)+') SELECT '+','.join(copy_cols)+' FROM wearers')
    c.execute('DROP TABLE wearers')
    c.execute('ALTER TABLE wearers_new RENAME TO wearers')
    c.execute('CREATE INDEX IF NOT EXISTS wearers_customer ON wearers(customer_id,status,id)')


def _migrate_schema7_unit_fields(c):
    """股下・洗濯回数・商品枝番号・ラベル替えと、識別コード取込用の控え／対応表を追加する。"""
    unit_cols={
        'inseam_cm':'REAL',
        'wash_count':'INTEGER NOT NULL DEFAULT 0',
        'branch_no':"TEXT NOT NULL DEFAULT ''",
        'relabel_needed':'INTEGER NOT NULL DEFAULT 0',
    }
    existing={r[1] for r in c.execute('PRAGMA table_info(units)')}
    for name,definition in unit_cols.items():
        if name not in existing:
            c.execute('ALTER TABLE units ADD COLUMN '+name+' '+definition)
    c.execute("""CREATE TABLE IF NOT EXISTS unit_legacy(
        unit_id INTEGER PRIMARY KEY REFERENCES units(id),
        payload TEXT NOT NULL DEFAULT '{}',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS legacy_idcode_product_map(
        customer_id INTEGER NOT NULL,
        old_product_code TEXT NOT NULL,
        customer_product_id INTEGER NOT NULL,
        custom_item_key TEXT NOT NULL DEFAULT '',
        contract_id INTEGER,
        updated_at TEXT NOT NULL,
        PRIMARY KEY(customer_id,old_product_code)
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS legacy_idcode_size_map(
        customer_id INTEGER NOT NULL,
        old_product_code TEXT NOT NULL,
        old_size TEXT NOT NULL,
        size TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        PRIMARY KEY(customer_id,old_product_code,old_size)
    )""")
    _ensure_idcode_skipped_table(c)
    _ensure_idcode_ignored_kids_table(c)
    _ensure_idcode_site_map_tables(c)
    _ensure_idcode_service_map_tables(c)


def _ensure_idcode_site_map_tables(c):
    c.execute("""CREATE TABLE IF NOT EXISTS legacy_idcode_product_site_map(
        customer_id INTEGER NOT NULL,
        old_product_code TEXT NOT NULL,
        site_id TEXT NOT NULL,
        customer_product_id INTEGER NOT NULL,
        custom_item_key TEXT NOT NULL DEFAULT '',
        contract_id INTEGER,
        updated_at TEXT NOT NULL,
        PRIMARY KEY(customer_id, old_product_code, site_id)
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS legacy_idcode_size_site_map(
        customer_id INTEGER NOT NULL,
        old_product_code TEXT NOT NULL,
        site_id TEXT NOT NULL,
        old_size TEXT NOT NULL,
        size TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        PRIMARY KEY(customer_id, old_product_code, site_id, old_size)
    )""")


def _ensure_idcode_service_map_tables(c):
    """区分付きの旧商品対応。既存の区分なし表はそのまま残す。"""
    c.execute("""CREATE TABLE IF NOT EXISTS legacy_idcode_product_service_map(
        customer_id INTEGER NOT NULL,
        service_label TEXT NOT NULL,
        old_product_code TEXT NOT NULL,
        customer_product_id INTEGER NOT NULL,
        custom_item_key TEXT NOT NULL DEFAULT '',
        contract_id INTEGER,
        updated_at TEXT NOT NULL,
        PRIMARY KEY(customer_id, service_label, old_product_code)
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS legacy_idcode_product_site_service_map(
        customer_id INTEGER NOT NULL,
        service_label TEXT NOT NULL,
        old_product_code TEXT NOT NULL,
        site_id TEXT NOT NULL,
        customer_product_id INTEGER NOT NULL,
        custom_item_key TEXT NOT NULL DEFAULT '',
        contract_id INTEGER,
        updated_at TEXT NOT NULL,
        PRIMARY KEY(customer_id, service_label, old_product_code, site_id)
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS legacy_idcode_site_split_service(
        customer_id INTEGER NOT NULL,
        service_label TEXT NOT NULL,
        old_product_code TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        PRIMARY KEY(customer_id, service_label, old_product_code)
    )""")


def _ensure_idcode_ignored_kids_table(c):
    c.execute("""CREATE TABLE IF NOT EXISTS legacy_idcode_ignored_kids(
        kid TEXT PRIMARY KEY,
        created_at TEXT NOT NULL
    )""")


def _ensure_idcode_skipped_table(c):
    c.execute("""CREATE TABLE IF NOT EXISTS legacy_idcode_skipped_records(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        customer_id INTEGER NOT NULL,
        wearer_id INTEGER,
        wearer_name TEXT NOT NULL DEFAULT '',
        employee_code TEXT NOT NULL DEFAULT '',
        site_name TEXT NOT NULL DEFAULT '',
        kid TEXT NOT NULL DEFAULT '',
        service_label TEXT NOT NULL DEFAULT '',
        barcode TEXT NOT NULL,
        old_product_code TEXT NOT NULL DEFAULT '',
        old_product_name TEXT NOT NULL DEFAULT '',
        old_size TEXT NOT NULL DEFAULT '',
        imported_at TEXT NOT NULL,
        UNIQUE(customer_id, barcode)
    )""")


def initialize(path):
    with closing(sqlite3.connect(path,timeout=15)) as probe:
        probe.execute('PRAGMA journal_mode=WAL');probe.execute('PRAGMA foreign_keys=ON');probe.executescript(SCHEMA)
        version=probe.execute("SELECT value FROM rental_meta WHERE key='schema_version'").fetchone()[0]
        needs_employee_migrate=version in ('1','2','3','4','5') and _wearers_has_employee_unique_constraint(probe)
        needs_schema7=version in ('1','2','3','4','5','6')
    if needs_employee_migrate:
        _backup_before_schema6(path)
    if needs_schema7:
        _backup_before_schema7(path)
    fk_off=needs_employee_migrate or needs_schema7
    with closing(sqlite3.connect(path,timeout=15)) as c:
        # SQLite: foreign_keys はトランザクション中に切り替えても効かない。表作り直し／移行前に OFF にする。
        c.execute('PRAGMA foreign_keys='+('OFF' if fk_off else 'ON'))
        try:
            c.execute('BEGIN IMMEDIATE')
            try:
                for table,columns in {
                    'contracts':{
                        'service_type':"TEXT NOT NULL DEFAULT 'レンタル'",
                        'default_ownership':"TEXT NOT NULL DEFAULT '自社所有'",
                        'barcode_color':"TEXT NOT NULL DEFAULT ''",
                        'name_color':"TEXT NOT NULL DEFAULT ''",
                    },
                    'units':{
                        'ownership':"TEXT NOT NULL DEFAULT '未確認'",
                        'custom_item_key':"TEXT NOT NULL DEFAULT ''",
                        'custom_item_name':"TEXT NOT NULL DEFAULT ''",
                        'deleted':'INTEGER NOT NULL DEFAULT 0',
                        'deleted_at':"TEXT NOT NULL DEFAULT ''",
                    },
                    'legacy_idcode_product_map':{
                        'custom_item_key':"TEXT NOT NULL DEFAULT ''",
                    },
                    'loans':{'relation_type':"TEXT NOT NULL DEFAULT '貸与'"},
                    'wearers':{
                        'staff_code':"TEXT NOT NULL DEFAULT ''",
                        'barcode_color':"TEXT NOT NULL DEFAULT ''",
                        'name_color':"TEXT NOT NULL DEFAULT ''",
                        'name_label':"TEXT NOT NULL DEFAULT ''",
                        'service_start_date':"TEXT NOT NULL DEFAULT ''",
                        'kana_reading':'TEXT',
                    },
                }.items():
                    existing_columns={r[1] for r in c.execute('PRAGMA table_info('+table+')')}
                    if not existing_columns:continue
                    for name,definition in columns.items():
                        if name not in existing_columns:c.execute('ALTER TABLE '+table+' ADD COLUMN '+name+' '+definition)
                c.execute('CREATE TABLE IF NOT EXISTS wearer_contracts(wearer_id INTEGER NOT NULL REFERENCES wearers(id),contract_id INTEGER NOT NULL REFERENCES contracts(id),PRIMARY KEY(wearer_id,contract_id))')
                c.execute("""CREATE TABLE IF NOT EXISTS wearer_legacy(
                    wearer_id INTEGER PRIMARY KEY REFERENCES wearers(id),
                    kid TEXT UNIQUE,
                    old_customer_code TEXT NOT NULL DEFAULT '',
                    set_code TEXT NOT NULL DEFAULT '',
                    move_to TEXT NOT NULL DEFAULT '',
                    personal_code TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )""")
                legacy_cols={r[1] for r in c.execute('PRAGMA table_info(wearer_legacy)')}
                if 'personal_code' not in legacy_cols:
                    c.execute("ALTER TABLE wearer_legacy ADD COLUMN personal_code TEXT NOT NULL DEFAULT ''")
                c.execute("""CREATE TABLE IF NOT EXISTS legacy_import_customer_map(
                    old_code TEXT PRIMARY KEY,
                    customer_id INTEGER NOT NULL,
                    site_id TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                )""")
                map_cols={r[1] for r in c.execute('PRAGMA table_info(legacy_import_customer_map)')}
                if 'site_id' not in map_cols:
                    c.execute("ALTER TABLE legacy_import_customer_map ADD COLUMN site_id TEXT NOT NULL DEFAULT ''")
                c.execute("""CREATE TABLE IF NOT EXISTS legacy_import_department_name_map(
                    site_id TEXT NOT NULL,
                    old_code TEXT NOT NULL DEFAULT '',
                    original_key TEXT NOT NULL DEFAULT '',
                    name TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(site_id, old_code, original_key)
                )""")
                version=c.execute("SELECT value FROM rental_meta WHERE key='schema_version'").fetchone()[0]
                if version=='1':
                    c.execute('INSERT OR IGNORE INTO wearer_contracts SELECT id,contract_id FROM wearers WHERE contract_id IS NOT NULL')
                if version in ('1','2'):
                    c.execute("UPDATE wearers SET service_start_date=joined_date WHERE IFNULL(service_start_date,'')='' AND IFNULL(joined_date,'')!=''")
                if version in ('1','2','3','4','5'):
                    _migrate_optional_employee_code(c)
                c.execute("CREATE UNIQUE INDEX IF NOT EXISTS wearers_customer_employee_code ON wearers(customer_id, employee_code) WHERE IFNULL(employee_code,'') != ''")
                if version in ('1','2','3','4','5','6'):
                    _migrate_schema7_unit_fields(c)
                map_cols={r[1] for r in c.execute('PRAGMA table_info(legacy_idcode_product_map)')}
                if map_cols and 'custom_item_key' not in map_cols:
                    c.execute("ALTER TABLE legacy_idcode_product_map ADD COLUMN custom_item_key TEXT NOT NULL DEFAULT ''")
                if map_cols and 'contract_id' not in map_cols:
                    c.execute('ALTER TABLE legacy_idcode_product_map ADD COLUMN contract_id INTEGER')
                _ensure_idcode_skipped_table(c)
                _ensure_idcode_ignored_kids_table(c)
                _ensure_idcode_site_map_tables(c)
                _ensure_idcode_service_map_tables(c)
                unit_cols={r[1] for r in c.execute('PRAGMA table_info(units)')}
                for name in ('custom_item_key','custom_item_name'):
                    if name not in unit_cols:
                        c.execute("ALTER TABLE units ADD COLUMN "+name+" TEXT NOT NULL DEFAULT ''")
                unit_cols={r[1] for r in c.execute('PRAGMA table_info(units)')}
                if unit_cols and 'unreturned' not in unit_cols:
                    c.execute('ALTER TABLE units ADD COLUMN unreturned INTEGER NOT NULL DEFAULT 0')
                unit_cols={r[1] for r in c.execute('PRAGMA table_info(units)')}
                if unit_cols and 'deleted' not in unit_cols:
                    c.execute('ALTER TABLE units ADD COLUMN deleted INTEGER NOT NULL DEFAULT 0')
                if unit_cols and 'deleted_at' not in unit_cols:
                    c.execute("ALTER TABLE units ADD COLUMN deleted_at TEXT NOT NULL DEFAULT ''")
                c.execute("UPDATE rental_meta SET value='7' WHERE key='schema_version'")
                if fk_off:
                    violations=list(c.execute('PRAGMA foreign_key_check'))
                    if violations:
                        raise RuntimeError('スキーマ移行後の外部キー検査に失敗しました。')
                c.commit()
            except Exception:
                c.rollback()
                raise
        finally:
            c.execute('PRAGMA foreign_keys=ON')
    _fix_idcode_loan_issued_dates(path)
    _ensure_leave_scheduled_date(path)
    _ensure_wearer_transfers(path)
    from rental_management.wearer_move import ensure_tables as ensure_wearer_move_tables
    ensure_wearer_move_tables(path)
    _ensure_unit_transfers(path)
    from rental_management.rental_fees import ensure_tables as ensure_rental_fee_tables
    ensure_rental_fee_tables(path)
    _ensure_list_speed_indexes(path)
    _ensure_web_exchange_holds(path)
    apply_due_wearer_leaves(path)
    apply_due_transfers(path)


def _ensure_web_exchange_holds(path):
    """WEB交換依頼の未返却（交換）。既存の unreturned とは別に持つ。追加のみ。"""
    with closing(sqlite3.connect(path,timeout=15)) as c:
        tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'units' not in tables:return
        import web_request_rental_status as rental_status
        rental_status._ensure_hold_table(c)
        c.commit()


def _ensure_list_speed_indexes(path):
    """異動一覧・料金の検索用インデックスを既存DBへ足す。追加のみ。"""
    with closing(sqlite3.connect(path,timeout=15)) as c:
        tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'wearer_transfers' in tables:
            c.execute('CREATE INDEX IF NOT EXISTS wearer_transfers_customer_status ON wearer_transfers(status,customer_id,transfer_date,id)')
        if 'unit_transfers' in tables:
            c.execute('CREATE INDEX IF NOT EXISTS unit_transfers_customer_status ON unit_transfers(status,customer_id,transfer_date,id)')
        if 'wearers' in tables and _wearers_have_leave_scheduled_date(c):
            c.execute('CREATE INDEX IF NOT EXISTS wearers_leave_scheduled ON wearers(leave_scheduled_date)')
        if 'wearer_contracts' in tables:
            c.execute('CREATE INDEX IF NOT EXISTS wearer_contracts_contract ON wearer_contracts(contract_id,wearer_id)')
        if 'wearers' in tables:
            c.execute('CREATE INDEX IF NOT EXISTS wearers_customer_site ON wearers(customer_id,site_id,status,id)')
        if 'legacy_idcode_skipped_records' in tables:
            c.execute('CREATE INDEX IF NOT EXISTS idcode_skipped_customer ON legacy_idcode_skipped_records(customer_id,imported_at,id)')
        c.commit()


@contextmanager
def connection(path):
    c=sqlite3.connect(path,timeout=15);c.row_factory=sqlite3.Row;c.execute('PRAGMA foreign_keys=ON')
    try:yield c
    finally:c.close()


def _stock_customers(stock):
    path=Path(stock)
    if not path.exists():return []
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as s:
        return [dict(id=r[0],name=r[1] or '') for r in s.execute('SELECT id,name FROM customers WHERE active=1 ORDER BY name')]


def visible_customers(desk,stock,user):
    """閲覧できる顧客だけを返す。商品マスタや契約同期は行わない。"""
    import web_requests
    import web_request_organizations as org
    if not can_open(user):raise PermissionError('レンタル管理を開く権限がありません。')
    customers=_stock_customers(stock)
    if user['role']!='owner' and not user['manage'] and user['role']!='warehouse':
        assigned=org.staff_ids(org.read(desk),user['id'])
        customers=[x for x in customers if x['id'] in assigned or web_requests.permitted(web_requests.read_config(desk,x['id']),user)]
    return customers


def _contract_display_sources(desk,customers):
    """貸与一覧の contract_display_name 用。全商品マスタは読まない。"""
    import web_requests
    presets=[]
    for customer in customers:
        cfg=web_requests.read_config(desk,customer['id'])['draft']
        for dep in cfg['departments']:
            for k in dep['contracts']:
                if k['active']:
                    presets.append(dict(ref=str(customer['id'])+':'+dep['id']+':'+k['id'],customer_id=customer['id'],name=k['name'],department=dep['name'],kind=k['kind'],lines=[dict(customer_product_id=u['customer_product_id'],quantity=None if k.get('service_type') in ('CL','クリーニングのみ') else u['default_qty'],display_name=u.get('display_name') or '') for u in k['uniforms'] if u['active'] and u['customer_product_id']]))
    from common_contracts import records
    allowed={x['id'] for x in customers}
    return records(desk,allowed),presets


def wearer_loans_scope(desk,stock,user,params=None):
    """着用者1人の貸与一覧向け。許可顧客の確認と表示名だけを用意する。"""
    customers=visible_customers(desk,stock,user)
    data=dict(customers=customers,common_contracts=[],presets=[])
    allowed=list(customers)
    cid=(params or {}).get('customer_id')
    if cid:
        allowed=[x for x in customers if x['id']==scope(data,int(cid))]
    data['common_contracts'],data['presets']=_contract_display_sources(desk,allowed)
    _attach_product_display_maps(desk, data, [x['id'] for x in allowed])
    return data


def _department_orders_for(desk, customers, customer_ids=None):
    department_orders={}
    wanted=None
    if customer_ids is not None:
        wanted=set()
        for raw in customer_ids:
            try:wanted.add(int(raw))
            except (TypeError, ValueError):
                continue
    for customer in customers:
        cid=int(customer['id'])
        if wanted is not None and cid not in wanted:continue
        try:
            department_orders[cid]=customer_department_orders(desk, cid)
        except Exception:
            department_orders[cid]=dict(all=[], sites={})
    return department_orders


def catalog(desk,stock,user,*,can_import=False,department_customer_ids=None,contract_master_customer_ids=None):
    import web_requests
    import web_request_cleaning_fees as cleaning_fees
    import web_request_organizations as org
    import web_request_product_display as product_display
    import product_display as customer_product_display
    if not can_open(user):raise PermissionError('レンタル管理を開く権限がありません。')
    data=web_requests.catalog(stock)
    allowed_ids={x['id'] for x in visible_customers(desk,stock,user)}
    data['customers']=[x for x in data['customers'] if x['id'] in allowed_ids]
    allowed={x['id'] for x in data['customers']}
    with closing(sqlite3.connect(stock.resolve().as_uri()+'?mode=ro',uri=True)) as s:
        s.row_factory=sqlite3.Row
        handles=[dict(r) for r in s.execute('SELECT id,customer_id,product_id,embroidery FROM customer_products WHERE active=1')]
    data['handles']=[x for x in handles if x['customer_id'] in allowed]
    pids={x['product_id'] for x in data['handles']};data['products']=[x for x in data['products'] if x['id'] in pids]
    data['sites']=[n for n in org.read(desk)['nodes'] if n['kind']=='site' and n['customer_id'] in allowed]
    organization=org.read(desk)
    data['personnelTargets']=[dict(node_id=n['id'],customer_id=n['customer_id'],kind=n['kind'],name=n['name']) for n in organization['nodes'] if n['customer_id'] in allowed and org.personnel_enabled(organization,n)]
    presets=[]
    for customer in data['customers']:
        cfg=web_requests.read_config(desk,customer['id'])['draft']
        for dep in cfg['departments']:
            for k in dep['contracts']:
                if k['active']:
                    presets.append(dict(ref=str(customer['id'])+':'+dep['id']+':'+k['id'],customer_id=customer['id'],name=k['name'],department=dep['name'],kind=k['kind'],lines=[dict(customer_product_id=u['customer_product_id'],quantity=None if k.get('service_type') in ('CL','クリーニングのみ') else u['default_qty'],display_name=u.get('display_name') or '') for u in k['uniforms'] if u['active'] and u['customer_product_id']]))
    from common_contracts import master_records, records
    data['common_contracts']=records(desk,allowed)
    master_ids=allowed
    if contract_master_customer_ids is not None:
        wanted=set()
        for raw in contract_master_customer_ids:
            try:wanted.add(int(raw))
            except (TypeError, ValueError):
                continue
        master_ids=allowed & wanted
    data['contract_masters']=master_records(desk,master_ids)
    data['sharedContracts']=True
    data['presets']=presets;data['canWrite']=can_write(user);data['canImport']=bool(can_import)
    data['cleaningFeeServiceTypes']=list(cleaning_fees.FEE_SERVICE_TYPES)
    product_display.schema(desk)
    customer_product_display.schema(desk)
    data['productDisplay']=product_display.read_map(desk,[p['id'] for p in data['products']])
    _attach_product_display_maps(desk, data, [x['id'] for x in data['customers']])
    data['department_orders']=_department_orders_for(desk, data['customers'], department_customer_ids)
    from rental_management.legacy_import import attach_department_libraries
    attach_department_libraries(data, desk)
    return data


def summary_catalog(desk,stock,user,*,department_customer_ids=None,customer_id=None,category_id=None):
    """概要の集計と契約同期に必要な範囲だけを用意する。"""
    import web_requests
    import web_request_organizations as org
    if not can_open(user):raise PermissionError('レンタル管理を開く権限がありません。')
    data=web_requests.catalog(stock)
    allowed_ids={x['id'] for x in visible_customers(desk,stock,user)}
    data['customers']=[x for x in data['customers'] if x['id'] in allowed_ids]
    allowed={x['id'] for x in data['customers']}
    with closing(sqlite3.connect(stock.resolve().as_uri()+'?mode=ro',uri=True)) as s:
        s.row_factory=sqlite3.Row
        handles=[dict(r) for r in s.execute('SELECT id,customer_id,product_id,embroidery FROM customer_products WHERE active=1')]
    data['handles']=[x for x in handles if x['customer_id'] in allowed]
    pids={x['product_id'] for x in data['handles']};data['products']=[x for x in data['products'] if x['id'] in pids]
    nodes=org.read(desk)['nodes']
    data['sites']=[n for n in nodes if n['kind']=='site' and n['customer_id'] in allowed]
    if category_id not in (None, ''):
        if customer_id in (None, ''):
            data['org_nodes']=[]
        else:
            try:
                cid=scope(data, int(customer_id))
            except (TypeError, ValueError) as error:
                raise ValueError('顧客を確認してください。') from error
            data['org_nodes']=[
                dict(
                    id=n['id'],
                    parent_id=n.get('parent_id'),
                    kind=n['kind'],
                    name=n.get('name') or '',
                    customer_id=n.get('customer_id'),
                    direct_group_name=n.get('direct_group_name') or '',
                )
                for n in nodes if n.get('customer_id')==cid
            ]
    from common_contracts import records
    data['common_contracts']=records(desk,allowed)
    data['department_orders']=_department_orders_for(desk, data['customers'], department_customer_ids)
    from rental_management.legacy_import import attach_department_libraries
    attach_department_libraries(data, desk)
    return data


def organization_structure(desk,stock,user,customer_id):
    """顧客・契約管理の組織構成（会社・カテゴリ・拠点）を読み取り専用で返す。"""
    import web_request_organizations as org
    if not can_open(user):raise PermissionError('レンタル管理を開く権限がありません。')
    if isinstance(customer_id,str) and customer_id.isdigit():customer_id=int(customer_id)
    data=dict(customers=visible_customers(desk,stock,user))
    cid=scope(data,customer_id)
    nodes=[]
    for n in org.read(desk)['nodes']:
        if n.get('customer_id')!=cid:continue
        nodes.append(dict(
            id=n['id'],
            parent_id=n.get('parent_id'),
            kind=n['kind'],
            name=n.get('name') or '',
            site_type=n.get('site_type') or '',
            direct_group_name=n.get('direct_group_name') or '',
        ))
    return dict(customer_id=cid,nodes=nodes)


def _finite_inseam_number(value):
    number=float(value)
    if not math.isfinite(number):raise ValueError('股下を確認してください。')
    return number


def optional_inseam_number(value):
    if value in (None,''):return None
    if isinstance(value,bool):raise ValueError('股下を確認してください。')
    if isinstance(value,(int,float)):
        return _finite_inseam_number(value)
    if not isinstance(value,str):raise ValueError('股下を確認してください。')
    text_value=value.strip()
    if not text_value:return None
    try:
        return _finite_inseam_number(text_value)
    except ValueError as error:
        raise ValueError('股下を確認してください。') from error


def optional_inseam(value,allow_text=True):
    if not allow_text:return optional_inseam_number(value)
    if value in (None,''):return None
    if isinstance(value,bool):raise ValueError('股下を確認してください。')
    if isinstance(value,(int,float)):
        return _finite_inseam_number(value)
    if not isinstance(value,str):raise ValueError('股下を確認してください。')
    text_value=value.strip()
    if not text_value:return None
    try:
        number=float(text_value)
    except ValueError:
        number=None
    if number is not None:
        if not math.isfinite(number):raise ValueError('股下を確認してください。')
        return number
    if len(text_value)>80:raise ValueError('股下を確認してください。')
    return text_value


def optional_wash_count(value):
    if value in (None,''):return 0
    if isinstance(value,bool):raise ValueError('洗濯回数を確認してください。')
    if type(value) is int:
        if value<0:raise ValueError('洗濯回数を確認してください。')
        return value
    if isinstance(value,float) and value.is_integer() and value>=0:return int(value)
    if isinstance(value,str) and value.strip().isdigit():return int(value.strip())
    raise ValueError('洗濯回数を確認してください。')


def attach_product_inseams(path, data):
    """商品ごとの登録済み総丈。新規発行の選択肢に使う。"""
    by_product={}
    try:
        with connection(path) as c:
            if not _table_exists(c, 'units'):
                return data
            for row in c.execute(
                'SELECT product_id, inseam_cm FROM units WHERE inseam_cm IS NOT NULL AND IFNULL(deleted,0)=0'
            ):
                value=row['inseam_cm']
                if value in (None, ''):
                    continue
                label=str(int(value)) if float(value)==int(float(value)) else str(value)
                bucket=by_product.setdefault(int(row['product_id']), [])
                if label not in bucket:
                    bucket.append(label)
    except sqlite3.Error:
        return data
    for product in data.get('products') or []:
        values=list(by_product.get(int(product['id']), []))
        product['inseams']=values
        product['uses_inseam']=bool(values) or _product_name_uses_inseam(product.get('name'))
    return data


def _product_name_uses_inseam(name):
    text=str(name or '')
    return any(token in text for token in ('ズボン', 'パンツ', 'スラックス', 'スカート'))


def unit_extra_fields(d,row=None):
    inseam=optional_inseam(d['inseam_cm'] if 'inseam_cm' in d else (row.get('inseam_cm') if row else None))
    wash=optional_wash_count(d['wash_count'] if 'wash_count' in d else (row.get('wash_count') if row else 0))
    branch=text(d.get('branch_no',row['branch_no'] if row and row.get('branch_no') is not None else ''),'商品枝番号',80)
    if 'relabel_needed' in d:
        flag=d.get('relabel_needed')
        if type(flag) is bool:relabel=int(flag)
        elif flag in (0,1):relabel=int(flag)
        elif flag in ('0','1'):relabel=int(flag)
        else:raise ValueError('ラベル替えを確認してください。')
    else:
        relabel=int(bool(row.get('relabel_needed'))) if row else 0
    if 'unreturned' in d:
        flag=d.get('unreturned')
        if type(flag) is bool:unreturned=int(flag)
        elif flag in (0,1):unreturned=int(flag)
        elif flag in ('0','1'):unreturned=int(flag)
        else:raise ValueError('未返却を確認してください。')
    else:
        unreturned=int(bool(row.get('unreturned'))) if row else 0
    return dict(inseam_cm=inseam,wash_count=wash,branch_no=branch,relabel_needed=relabel,unreturned=unreturned)


def text(value,label,limit=200,required=False):
    if not isinstance(value,str):raise ValueError(label+'を確認してください。')
    value=value.strip()
    if len(value)>limit or (required and not value):raise ValueError(label+'を確認してください。')
    return value


def integer(value,label,minimum=1,maximum=2147483647):
    if type(value) is not int or not minimum<=value<=maximum:raise ValueError(label+'を確認してください。')
    return value


def day(value,label,required=False):
    value=text(value,label,10,required)
    if value:
        try:
            if date.fromisoformat(value).isoformat()!=value:raise ValueError()
        except ValueError:raise ValueError(label+'は正しい日付を入力してください。')
    return value


def scope(data,cid):
    cid=integer(cid,'顧客')
    if cid not in {x['id'] for x in data['customers']}:raise PermissionError('この顧客を扱う権限がありません。')
    return cid


def _rental_rel(c, table):
    prefix=getattr(c, '_rental_prefix', None)
    if prefix is None:
        attached={row[1] for row in c.execute('PRAGMA database_list')}
        prefix='rentaldb.' if 'rentaldb' in attached else ''
        try:c._rental_prefix=prefix
        except Exception:pass
    return prefix+table


def existing(c,table,ident,data):
    row=c.execute('SELECT * FROM '+_rental_rel(c, table)+' WHERE id=?',(integer(ident,'対象'),)).fetchone()
    if not row:raise ValueError('対象が見つかりません。再読込してください。')
    scope(data,row['customer_id']);return dict(row)


def version(row,d):
    if type(d.get('version')) is not int or d['version']!=row['version']:raise ValueError('別の画面で変更されています。再読込してからやり直してください。')


def wants_off_master_size(d):
    return (d or {}).get('allow_off_master_size') in (1,'1',True,'true')


_product_size_maps=threading.local()


def _first_by_id(rows):
    by_id={}
    for row in rows:
        ident=row['id']
        if ident not in by_id:by_id[ident]=row
    return by_id


def _product_size_maps_for(data):
    handles=data['handles'];products=data['products']
    cached=getattr(_product_size_maps,'entry',None)
    if cached is not None and cached[0] is handles and cached[1] is products:
        return cached[2],cached[3]
    handle_by_id=_first_by_id(handles)
    product_by_id=_first_by_id(products)
    _product_size_maps.entry=(handles,products,handle_by_id,product_by_id)
    return handle_by_id,product_by_id


def product_sizes(data,customer_product_id):
    handle_by_id,product_by_id=_product_size_maps_for(data)
    h=handle_by_id.get(customer_product_id)
    p=product_by_id.get(h['product_id']) if h else None
    return list(p.get('sizes') or []) if p else []


def is_off_master_size(data,customer_product_id,size):
    size=(size or '').strip()
    if not size:
        try:return int(customer_product_id or 0)>0
        except (TypeError,ValueError):return False
    return size not in product_sizes(data,customer_product_id)


def counts_as_off_master_size(data,row):
    if (row['custom_item_key'] or '').strip():return False
    return is_off_master_size(data,row['customer_product_id'],row['size'])


def handle(data,cid,hid,size=None,allow_off_master_size=False):
    hid=integer(hid,'商品')
    h=next((x for x in data['handles'] if x['id']==hid and x['customer_id']==cid),None)
    p=next((x for x in data['products'] if h and x['id']==h['product_id']),None)
    if not h or not p:raise ValueError('この顧客の有効な制服を選択してください。')
    if size is not None and size not in p['sizes'] and not allow_off_master_size:
        raise ValueError('在庫にないサイズです。登録する場合は『在庫にないサイズで登録する』にチェックしてください。')
    return h,p


def emit(c,cid,entity,ident,action,user,payload):
    c.execute('INSERT INTO '+_rental_rel(c, 'events')+'(customer_id,entity,entity_id,action,actor,at,payload) VALUES(?,?,?,?,?,?,?)',(cid,entity,ident,action,user['name'],datetime.now().isoformat(timespec='seconds'),json.dumps(payload,ensure_ascii=False)))


def _estimated_kana_reading(name):
    return estimate_reading(name) or ''


def _fill_missing_kana_readings(c,rows):
    """推定読みがまだない着用者だけ、一度推定して保存する。フリガナ欄は触らない。"""
    missing=[row for row in rows if row.get('kana_reading') is None]
    if not missing:return
    for row in missing:
        reading=_estimated_kana_reading(row.get('name') or '')
        row['kana_reading']=reading
        c.execute('UPDATE wearers SET kana_reading=? WHERE id=? AND kana_reading IS NULL',(reading,row['id']))
    c.commit()


def insert_or_update(c,table,values,row):
    now=datetime.now().isoformat(timespec='seconds');values=dict(values,updated_at=now)
    table=_rental_rel(c, table)
    if row:
        c.execute('UPDATE '+table+' SET '+','.join(k+'=?' for k in values)+',version=version+1 WHERE id=?',(*values.values(),row['id']));return row['id']
    values.update(created_at=now)
    return c.execute('INSERT INTO '+table+'('+','.join(values)+') VALUES('+','.join('?' for _ in values)+')',tuple(values.values())).lastrowid


def resolve_unit_barcode(value,row=None):
    if row is not None:
        return text(value if value is not None else row['barcode'],'個体バーコード',150,True)
    if value is None:value=''
    if not isinstance(value,str):raise ValueError('個体バーコードを確認してください。')
    value=value.strip()
    if len(value)>150:raise ValueError('個体バーコードを確認してください。')
    return value or None


def is_auto_barcode(value):
    return isinstance(value,str) and len(value)==8 and value.isdigit() and value[0]=='5'


def is_issue_sequence_barcode(value):
    """新規発行の通し番号。80000001以降の8桁数字。5始まりは含めない。"""
    return isinstance(value,str) and len(value)==8 and value.isdigit() and int(value)>=80000001


def next_auto_barcode(c):
    """空欄時の個体バーコード。5始まり8桁（50000001〜59999999）を採番する。"""
    mx=50000000
    for (barcode,) in c.execute('SELECT barcode FROM units'):
        if is_auto_barcode(barcode):mx=max(mx,int(barcode))
    nxt=mx+1
    while nxt<=59999999:
        code=str(nxt)
        if not c.execute('SELECT 1 FROM units WHERE barcode=?',(code,)).fetchone():return code
        nxt+=1
    raise ValueError('自動バーコードの番号枠（50000001〜59999999）がいっぱいです。')


def next_issue_auto_barcode(c):
    """新規発行の個体バーコード。全顧客通しで80000001から1ずつ採番する。"""
    units=_rental_rel(c, 'units')
    mx=80000000
    for (barcode,) in c.execute('SELECT barcode FROM '+units):
        if is_issue_sequence_barcode(barcode):mx=max(mx,int(barcode))
    nxt=mx+1
    while nxt<=99999999:
        code=str(nxt)
        if not c.execute('SELECT 1 FROM '+units+' WHERE barcode=?',(code,)).fetchone():return code
        nxt+=1
    raise ValueError('自動バーコードの番号枠（80000001〜99999999）がいっぱいです。')


def barcode_for_new_unit(c,value):
    barcode=resolve_unit_barcode(value)
    return barcode if barcode is not None else next_auto_barcode(c)


def wearer_contract_ids(c,wearer_id):
    return [r[0] for r in c.execute('SELECT contract_id FROM '+_rental_rel(c, 'wearer_contracts')+' WHERE wearer_id=? ORDER BY contract_id',(wearer_id,))]


def wearer_contracts_payload(c,wearer_id):
    return wearer_contracts_payloads(c,[wearer_id]).get(int(wearer_id),[])


def wearer_contracts_payloads(c,wearer_ids):
    ids=[]
    seen=set()
    for raw in wearer_ids or []:
        try:ident=int(raw)
        except (TypeError,ValueError):
            continue
        if ident in seen:continue
        seen.add(ident);ids.append(ident)
    result={ident:[] for ident in ids}
    if not ids:return result
    placeholders=','.join('?' for _ in ids)
    rows=[dict(r) for r in c.execute(
        'SELECT w.wearer_id,k.id,k.name,k.service_type,k.barcode_color,k.name_color,k.default_ownership '
        'FROM contracts k JOIN wearer_contracts w ON w.contract_id=k.id '
        'WHERE w.wearer_id IN ('+placeholders+') ORDER BY w.wearer_id,k.id',
        ids,
    )]
    contract_ids=[]
    contract_seen=set()
    for row in rows:
        cid=int(row['id'])
        if cid not in contract_seen:
            contract_seen.add(cid);contract_ids.append(cid)
    lines={}
    if contract_ids:
        line_ph=','.join('?' for _ in contract_ids)
        for item in c.execute(
            'SELECT contract_id,customer_product_id FROM contract_lines WHERE contract_id IN ('+line_ph+') ORDER BY id',
            contract_ids,
        ):
            lines.setdefault(int(item['contract_id']),[]).append(item['customer_product_id'])
    for row in rows:
        wearer_id=int(row.pop('wearer_id'))
        row['customer_product_ids']=list(lines.get(int(row['id']),[]))
        result.setdefault(wearer_id,[]).append(row)
    return result


def attach_wearer_loan_counts(c,rows):
    ids=[int(row['id']) for row in rows or [] if row.get('id') not in (None,'')]
    counts={ident:0 for ident in ids}
    if ids:
        placeholders=','.join('?' for _ in ids)
        for item in c.execute(
            'SELECT l.wearer_id,count(*) AS n FROM loans l JOIN units u ON u.id=l.unit_id '
            'WHERE l.wearer_id IN ('+placeholders+') AND l.returned_date IS NULL AND IFNULL(u.unreturned,0)=0 '
            'GROUP BY l.wearer_id',
            ids,
        ):
            counts[int(item['wearer_id'])]=int(item['n'])
    for row in rows or []:
        if row.get('id') in (None,''):
            row['loan_count']=0
        else:
            row['loan_count']=counts.get(int(row['id']),0)
    return rows


def resolve_issue_new_contract(c,data,wearer,customer_product_id):
    ids=wearer_contract_ids(c,wearer['id'])
    if not ids:raise ValueError('先に着用者へ利用契約を付けてください。')
    hid=integer(customer_product_id,'商品')
    for contract_id in ids:
        if c.execute('SELECT 1 FROM '+_rental_rel(c, 'contract_lines')+' WHERE contract_id=? AND customer_product_id=?',(contract_id,hid)).fetchone():
            return existing(c,'contracts',contract_id,data)
    raise ValueError('この商品は着用者の利用契約の対象にありません。')


def issue_new_ownership(contract):
    ownership=(contract.get('default_ownership') or '').strip()
    if ownership in OWNERS and ownership!='未確認':return ownership
    if contract.get('service_type') in ('CL','クリーニングのみ'):return '顧客所有'
    return '自社所有'


def resolve_color_choice(personal,contracts,key):
    personal=(personal or '').strip()
    if personal:return personal,'個人'
    values=sorted({(c.get(key) or '').strip() for c in (contracts or []) if (c.get(key) or '').strip()})
    if not values:return '','未設定'
    if len(values)==1:return values[0],'契約初期値'
    return '','契約によって異なる'


def enrich_wearer_colors(row):
    contracts=row.get('contracts') or []
    bc,bc_src=resolve_color_choice(row.get('barcode_color'),contracts,'barcode_color')
    nc,nc_src=resolve_color_choice(row.get('name_color'),contracts,'name_color')
    row['effective_barcode_color']=bc;row['effective_barcode_color_source']=bc_src
    row['effective_name_color']=nc;row['effective_name_color_source']=nc_src
    return row


def save(path,data,user,d,*,conn=None,own_tx=True):
    if not can_write(user):raise PermissionError('登録・貸与を行う権限がありません。')
    if not isinstance(d,dict):raise ValueError('入力を確認してください。')
    entity=d.get('entity');action=d.get('action','save')
    if entity=='contract' and data.get('sharedContracts'):raise ValueError('契約・対象制服・枚数は、指示書デスクの「顧客・契約管理」で登録・変更してください。')
    if entity not in ('contract','wearer','unit','loan'):raise ValueError('操作を確認してください。')
    table={'contract':'contracts','wearer':'wearers','unit':'units','loan':'loans'}[entity]
    owned=conn is None
    ctx=connection(path) if owned else None
    c=ctx.__enter__() if owned else conn
    try:
        exchange_target=None
        if entity=='loan' and action=='issue_new' and d.get('exchange_id') not in (None,''):
            import cleaning_sort
            sort_path=_cleaning_sort_path(path)
            attached={row[1] for row in c.execute('PRAGMA database_list')}
            sort_schema='sortdb'
            if 'rentaldb' in attached:
                sort_schema=''
                exchange_target=cleaning_sort.exchange_issue_target(sort_path, d.get('exchange_id'), conn=c, schema='')
            else:
                if 'sortdb' not in attached:
                    cleaning_sort.initialize(sort_path)
                    c.execute('ATTACH DATABASE ? AS sortdb', (sort_path,))
                if owned:
                    exchange_target=cleaning_sort.exchange_issue_target(sort_path, d.get('exchange_id'))
                else:
                    exchange_target=cleaning_sort.exchange_issue_target(sort_path, d.get('exchange_id'), conn=c, schema='sortdb')
            d=dict(
                d,
                customer_id=exchange_target.get('customer_id') or d.get('customer_id'),
                wearer_id=exchange_target.get('wearer_id'),
                customer_product_id=exchange_target.get('customer_product_id'),
                size=exchange_target.get('size') or d.get('size'),
                inseam_cm=exchange_target.get('inseam_cm') if exchange_target.get('inseam_cm') not in (None,'') else d.get('inseam_cm',''),
                contract_id=exchange_target.get('contract_id'),
            )
        if own_tx:
            c.execute('BEGIN IMMEDIATE')
        try:
            row=existing(c,table,d['id'],data) if d.get('id') else None
            if row:version(row,d)
            if entity=='loan':
                result=loan_action(c,data,user,d,row,action)
                if exchange_target:
                    import cleaning_sort
                    cleaning_sort.mark_exchange_issued(c, exchange_target['id'], result.get('barcode'), schema=sort_schema)
                if own_tx:
                    c.commit()
                    if action=='issue_new':
                        barcodes=[item.get('barcode') for item in (result.get('rows') or [result]) if item.get('barcode')]
                        for barcode in barcodes:
                            _seed_issued_factory_flag(path, barcode)
                return result
            if action!='save':raise ValueError('操作を確認してください。')
            cid=scope(data,d.get('customer_id'))
            if row and row['customer_id']!=cid:raise ValueError('登録後の顧客は変更できません。')
            notes=text(d.get('notes',''),'備考',2000)
            if entity=='contract':
                name=text(d.get('name',''),'契約名',100,True);kind=d.get('kind');start=day(d.get('start_date',''),'契約開始日',True);end=day(d.get('end_date',''),'契約終了日')
                service_type=d.get('service_type',row['service_type'] if row else 'レンタル');default_ownership=d.get('default_ownership',row['default_ownership'] if row else ('顧客所有' if service_type=='クリーニングのみ' else '自社所有'))
                if service_type not in SERVICES or default_ownership not in OWNERS:raise ValueError('取引区分・所有区分の初期値を確認してください。')
                if kind not in KINDS or (end and end<start):raise ValueError('契約形態・期間を確認してください。')
                if type(d.get('active')) is not bool:raise ValueError('契約の有効状態を確認してください。')
                ref=d.get('source_ref') or None
                if ref and not (row and row['source_ref']==ref) and not any(p['ref']==ref and p['customer_id']==cid for p in data['presets']):raise ValueError('参照するWEB契約を確認してください。')
                lines=d.get('lines',[])
                if not isinstance(lines,list) or not 1<=len(lines)<=200:raise ValueError('契約の制服を1件以上登録してください。')
                checked=[];seen=set()
                for item in lines:
                    if not isinstance(item,dict):raise ValueError('契約の制服を確認してください。')
                    h,p=handle(data,cid,item.get('customer_product_id'))
                    if h['id'] in seen:raise ValueError('同じ制服・加工が重複しています。')
                    seen.add(h['id']);checked.append((h['id'],p['id'],integer(item.get('quantity'),'貸与枚数',1,999)))
                # An existing WEB reference is immutable so it cannot be silently switched.
                if row and ref!=row['source_ref']:raise ValueError('登録後のWEB契約の参照先は変更できません。')
                barcode_color=text(d.get('barcode_color',row['barcode_color'] if row else ''),'バーコードの色',40);name_color=text(d.get('name_color',row['name_color'] if row else ''),'ネームの色',40)
                ident=insert_or_update(c,table,dict(customer_id=cid,name=name,kind=kind,start_date=start,end_date=end,notes=notes,active=int(d['active']),source_ref=ref,service_type=service_type,default_ownership=default_ownership,barcode_color=barcode_color,name_color=name_color),row)
                c.execute('DELETE FROM contract_lines WHERE contract_id=?',(ident,));c.executemany('INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)',[(ident,*x) for x in checked])
                snapshot=dict(d,lines=[dict(customer_product_id=x[0],product_id=x[1],quantity=x[2]) for x in checked])
            elif entity=='wearer':
                name=text(d.get('name',''),'着用者名',100,True);code=text(d.get('employee_code',''),'管理番号',80);kana=text(d.get('kana',''),'フリガナ',100)
                staff_code=text(d.get('staff_code',''),'社員番号',80);barcode_color=text(d.get('barcode_color',''),'バーコードの色',40);name_color=text(d.get('name_color',''),'ネームの色',40);name_label=text(d.get('name_label',''),'ネームラベル出力名',100)
                status=d.get('status');service_start=day(d.get('service_start_date',''),'開始日');left=day(d.get('left_date',''),'退職日')
                joined=row['joined_date'] if row else ''
                if status not in ('在籍','休止','退職') or (service_start and left and left<service_start):raise ValueError('在籍状態と日付を確認してください。')
                if row:
                    department=row['department'];site=row['site_id']
                    contract_ids=wearer_contract_ids(c,row['id'])
                    contract_id=contract_ids[0] if contract_ids else None
                else:
                    department=text(d.get('department',''),'部署',100);site=d.get('site_id') or None
                    if site and not any(n['id']==site and n['customer_id']==cid for n in data['sites']):raise ValueError('この顧客の拠点を選択してください。')
                    contract_ids=d.get('contract_ids',([d['contract_id']] if d.get('contract_id') else []))
                    if not isinstance(contract_ids,list) or len(contract_ids)>200:raise ValueError('利用する契約を確認してください。')
                    contract_ids=list(dict.fromkeys(integer(k,'契約') for k in contract_ids))
                    for contract_id in contract_ids:
                        contract=existing(c,'contracts',contract_id,data)
                        if contract['customer_id']!=cid:raise ValueError('同じ顧客の契約を選択してください。')
                    contract_id=contract_ids[0] if contract_ids else None
                ident=insert_or_update(c,table,dict(customer_id=cid,name=name,employee_code=code,kana=kana,site_id=site,department=department,contract_id=contract_id,status=status,joined_date=joined,left_date=left,size_notes=text(d.get('size_notes',''),'サイズ情報',500),notes=notes,staff_code=staff_code,barcode_color=barcode_color,name_color=name_color,name_label=name_label,service_start_date=service_start,kana_reading=_estimated_kana_reading(name)),row)
                c.execute('DELETE FROM wearer_contracts WHERE wearer_id=?',(ident,))
                c.executemany('INSERT INTO wearer_contracts VALUES(?,?)',[(ident,k) for k in contract_ids]);snapshot=dict(d,contract_ids=contract_ids,joined_date=joined)
                if status=='退職':
                    _cancel_scheduled_transfer_if_retired(c,ident,user,datetime.now().isoformat(timespec='seconds'),reason='retired')
            else:
                custom_key=(row.get('custom_item_key') or '') if row else ''
                status=d.get('status')
                ownership=d.get('ownership',row['ownership'] if row else '未確認')
                if ownership not in OWNERS:raise ValueError('制服の所有区分を確認してください。')
                if status not in ('待機','修理','廃棄'):raise ValueError('個体の状態を確認してください。')
                barcode=resolve_unit_barcode(d.get('barcode',''),row) if row else barcode_for_new_unit(c,d.get('barcode',''))
                extras=unit_extra_fields(d,row)
                reissuing=bool(row and row.get('relabel_needed') and barcode!=row['barcode'])
                if reissuing:extras['relabel_needed']=0
                if row and c.execute('SELECT 1 FROM loans WHERE unit_id=? AND returned_date IS NULL',(row['id'],)).fetchone() and status!='待機':raise ValueError('貸与中の個体は、先に返却を記録してください。')
                if is_custom_item_key(custom_key):
                    raw_size=d.get('size','')
                    if raw_size is None:raw_size=''
                    size=text(raw_size,'サイズ',40,False)
                    if row and row['barcode']!=barcode and not reissuing:
                        raise ValueError('個体の登録後は、商品・バーコードを変更できません。')
                    size_before=row['size'] if row and row.get('size')!=size else None
                    ident=insert_or_update(c,table,dict(customer_id=cid,asset_code=row['asset_code'],barcode=barcode,customer_product_id=0,product_id=0,custom_item_key=custom_key,custom_item_name=row.get('custom_item_name') or '',size=size,status=status,acquired_date=day(d.get('acquired_date',''),'登録・取得日'),notes=notes,ownership=ownership,**extras),row)
                else:
                    size=text(d.get('size',''),'サイズ',40,True)
                    allow_size=wants_off_master_size(d) or (row is not None and row.get('size')==size)
                    h,p=handle(data,cid,d.get('customer_product_id'),size,allow_off_master_size=allow_size)
                    if row and (row['customer_product_id']!=h['id'] or (row['barcode']!=barcode and not reissuing)):
                        raise ValueError('個体の登録後は、商品・バーコードを変更できません。')
                    size_before=row['size'] if row and row.get('size')!=size else None
                    ident=insert_or_update(c,table,dict(customer_id=cid,asset_code=row['asset_code'] if row else 'PENDING-'+uuid.uuid4().hex,barcode=barcode,customer_product_id=h['id'],product_id=p['id'],size=size,status=status,acquired_date=day(d.get('acquired_date',''),'登録・取得日'),notes=notes,ownership=ownership,**extras),row)
                if not row:c.execute('UPDATE units SET asset_code=? WHERE id=?',('RU-'+str(ident).zfill(8),ident))
                snapshot=dict(d,size=size)
                if size_before:snapshot.update(size_before=size_before,size_after=size)
            emit(c,cid,entity,ident,'変更' if row else '登録',user,snapshot)
            result=dict(ok=True,id=ident)
            if entity=='unit' and not row:
                unit=c.execute('SELECT asset_code,barcode FROM units WHERE id=?',(ident,)).fetchone()
                result.update(asset_code=unit['asset_code'],barcode=unit['barcode'])
            if own_tx:c.commit()
            return result
        except sqlite3.IntegrityError as e:
            if own_tx:c.rollback()
            raise ValueError('管理番号・個体バーコード・WEB契約の参照先が重複していないか確認してください。') from e
        except Exception:
            if own_tx:c.rollback()
            raise
    finally:
        if owned:
            ctx.__exit__(None,None,None)


def loan_action(c,data,user,d,row,action):
    today=date.today().isoformat()
    if action=='issue_new' and row is None:
        quantity=d.get('quantity',1)
        if quantity in (None,''):quantity=1
        try:quantity=int(quantity)
        except (TypeError,ValueError):raise ValueError('枚数を確認してください。')
        if quantity<1 or quantity>999:raise ValueError('枚数を確認してください。')
        if quantity>1:
            if d.get('exchange_id') not in (None,''):raise ValueError('交換の発行は1枚ずつ行ってください。')
            issued=[]
            for _ in range(quantity):
                issued.append(loan_action(c,data,user,dict(d,quantity=1),None,'issue_new'))
            first=issued[0]
            return dict(ok=True,id=first['id'],unit_id=first['unit_id'],asset_code=first['asset_code'],barcode=first['barcode'],rows=issued)
        cid=scope(data,d.get('customer_id'))
        wearer=existing(c,'wearers',d.get('wearer_id'),data)
        if wearer['customer_id']!=cid:raise ValueError('顧客の異なる制服・着用者・契約を組み合わせることはできません。')
        size=text(d.get('size',''),'サイズ',40,True);h,p=handle(data,cid,d.get('customer_product_id'),size,allow_off_master_size=wants_off_master_size(d))
        if d.get('exchange_id') not in (None,'') and d.get('contract_id'):
            contract=existing(c,'contracts',d.get('contract_id'),data)
            if contract['customer_id']!=wearer['customer_id']:raise ValueError('顧客の異なる制服・着用者・契約を組み合わせることはできません。')
            if not c.execute('SELECT 1 FROM '+_rental_rel(c, 'contract_lines')+' WHERE contract_id=? AND customer_product_id=?',(contract['id'],h['id'])).fetchone():
                raise ValueError('この制服は選択した契約の対象商品にありません。')
        else:
            contract=resolve_issue_new_contract(c,data,wearer,h['id'])
        if contract['customer_id']!=cid:raise ValueError('顧客の異なる制服・着用者・契約を組み合わせることはできません。')
        ownership=issue_new_ownership(contract)
        notes=text(d.get('notes',''),'備考',2000)
        barcode=next_issue_auto_barcode(c)
        extras=unit_extra_fields(d)
        unit_id=insert_or_update(c,'units',dict(customer_id=cid,asset_code='PENDING-'+uuid.uuid4().hex,barcode=barcode,customer_product_id=h['id'],product_id=p['id'],size=size,status='待機',acquired_date=day(d.get('acquired_date',''),'登録・取得日'),notes=notes,ownership=ownership,**extras),None)
        c.execute('UPDATE '+_rental_rel(c, 'units')+' SET asset_code=? WHERE id=?',('RU-'+str(unit_id).zfill(8),unit_id))
        unit=dict(c.execute('SELECT * FROM '+_rental_rel(c, 'units')+' WHERE id=?',(unit_id,)).fetchone())
        emit(c,cid,'unit',unit_id,'登録',user,dict(d,asset_code=unit['asset_code'],barcode=unit['barcode'],contract_id=contract['id'],ownership=ownership))
        loan_kind='assign' if contract['service_type'] in ('CL','クリーニングのみ') else 'issue'
        result=loan_action(c,data,user,dict(d,unit_id=unit_id,wearer_id=wearer['id'],contract_id=contract['id']),None,loan_kind)
        return dict(ok=True,id=result['id'],unit_id=unit_id,asset_code=unit['asset_code'],barcode=unit['barcode'])
    if action in ('issue','assign') and row is None:
        unit=existing(c,'units',d.get('unit_id'),data);wearer=existing(c,'wearers',d.get('wearer_id'),data);contract=existing(c,'contracts',d.get('contract_id'),data)
        if len({unit['customer_id'],wearer['customer_id'],contract['customer_id']})!=1:raise ValueError('顧客の異なる制服・着用者・契約を組み合わせることはできません。')
        relation_type='着用登録' if action=='assign' else '貸与'
        if (contract['service_type'] in ('CL','クリーニングのみ'))!=(action=='assign'):raise ValueError('クリーニングのみの契約は着用登録、レンタル契約は貸与を選択してください。')
        links=[r[0] for r in c.execute('SELECT contract_id FROM '+_rental_rel(c, 'wearer_contracts')+' WHERE wearer_id=?',(wearer['id'],))]
        if contract['id'] not in links:raise ValueError('着用者の利用契約に、この契約を登録してください。')
        issued=day(d.get('issued_date',today),'開始日',True)
        if wearer['status']!='在籍' or unit['status']!='待機' or not contract['active'] or issued<contract['start_date'] or (contract['end_date'] and issued>contract['end_date']):raise ValueError('着用者・個体の状態と、契約の有効期間を確認してください。')
        if c.execute('SELECT 1 FROM '+_rental_rel(c, 'loans')+' WHERE unit_id=? AND returned_date IS NULL',(unit['id'],)).fetchone():raise ValueError('この個体はすでに貸与・着用登録中です。')
        custom_key=(unit.get('custom_item_key') or '').strip()
        if is_custom_item_key(custom_key):
            if not c.execute('SELECT 1 FROM '+_rental_rel(c, 'contract_custom_lines')+' WHERE contract_id=? AND item_key=?',(contract['id'],custom_key)).fetchone():raise ValueError('この制服は選択した契約の対象商品にありません。')
        elif not c.execute('SELECT 1 FROM '+_rental_rel(c, 'contract_lines')+' WHERE contract_id=? AND customer_product_id=?',(contract['id'],unit['customer_product_id'])).fetchone():raise ValueError('この制服は選択した契約の対象商品にありません。')
        snapshot=dict(unit=unit,wearer=wearer,contract=contract,lines=[dict(r) for r in c.execute('SELECT * FROM '+_rental_rel(c, 'contract_lines')+' WHERE contract_id=?',(contract['id'],))])
        now=datetime.now().isoformat(timespec='seconds')
        ident=c.execute('INSERT INTO '+_rental_rel(c, 'loans')+'(customer_id,unit_id,wearer_id,contract_id,issued_date,issued_snapshot,created_at,updated_at,relation_type) VALUES(?,?,?,?,?,?,?,?,?)',(unit['customer_id'],unit['id'],wearer['id'],contract['id'],issued,json.dumps(snapshot,ensure_ascii=False),now,now,relation_type)).lastrowid
        c.execute('UPDATE '+_rental_rel(c, 'units')+' SET version=version+1,updated_at=? WHERE id=?',(now,unit['id']))
        emit(c,unit['customer_id'],'unit',unit['id'],relation_type,user,dict(loan_id=ident,wearer_id=wearer['id'],contract_id=contract['id'],date=issued));return dict(ok=True,id=ident)
    if action=='mark_unreturned' and row:
        if row['returned_date']:raise ValueError('この貸与は返却済みです。')
        now=datetime.now().isoformat(timespec='seconds')
        c.execute('UPDATE units SET unreturned=1,version=version+1,updated_at=? WHERE id=?',(now,row['unit_id']))
        c.execute('UPDATE loans SET version=version+1,updated_at=? WHERE id=?',(now,row['id']))
        emit(c,row['customer_id'],'unit',row['unit_id'],'未返却',user,dict(loan_id=row['id'],wearer_id=row['wearer_id']))
        return dict(ok=True,id=row['id'])
    if action in ('return','unassign') and row:
        if (row['relation_type']=='着用登録')!=(action=='unassign'):raise ValueError('着用登録は着用解除、貸与は返却を選択してください。')
        if row['returned_date']:raise ValueError('この貸与は返却済みです。')
        returned=day(d.get('returned_date',today),'返却日',True)
        if returned<row['issued_date']:raise ValueError('返却日は貸与日以降にしてください。')
        notes=text(d.get('return_notes',''),'返却メモ',1000);now=datetime.now().isoformat(timespec='seconds')
        c.execute('UPDATE loans SET returned_date=?,return_notes=?,version=version+1,updated_at=? WHERE id=?',(returned,notes,now,row['id']))
        c.execute('UPDATE units SET unreturned=0,version=version+1,updated_at=? WHERE id=?',(now,row['unit_id']))
        try:
            import web_request_rental_status as rental_status
            rental_status.clear_hold_for_unit(c, row['unit_id'])
        except Exception:
            pass
        emit(c,row['customer_id'],'unit',row['unit_id'],'着用解除' if action=='unassign' else '返却',user,dict(loan_id=row['id'],wearer_id=row['wearer_id'],date=returned,notes=notes));return dict(ok=True,id=row['id'])
    raise ValueError('貸与・返却の操作を確認してください。')


def upsert_wearer_legacy(c,wearer_id,legacy,now=None):
    if not isinstance(legacy,dict):return
    now=now or datetime.now().isoformat(timespec='seconds')
    kid=legacy.get('kid')
    kid=None if kid in (None,'') else text(str(kid),'KID',120,True)
    values=dict(
        kid=kid,
        old_customer_code=text(str(legacy.get('old_customer_code','')),'旧顧客コード',80),
        set_code=text(str(legacy.get('set_code','')),'セットコード',80),
        move_to=text(str(legacy.get('move_to','')),'移動先',120),
        personal_code=text(str(legacy.get('personal_code','')),'個人コード',200),
        updated_at=now,
    )
    if c.execute('SELECT 1 FROM wearer_legacy WHERE wearer_id=?',(wearer_id,)).fetchone():
        c.execute(
            'UPDATE wearer_legacy SET kid=?,old_customer_code=?,set_code=?,move_to=?,personal_code=?,updated_at=? WHERE wearer_id=?',
            (values['kid'],values['old_customer_code'],values['set_code'],values['move_to'],values['personal_code'],now,wearer_id),
        )
    else:
        c.execute(
            'INSERT INTO wearer_legacy(wearer_id,kid,old_customer_code,set_code,move_to,personal_code,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)',
            (wearer_id,values['kid'],values['old_customer_code'],values['set_code'],values['move_to'],values['personal_code'],now,now),
        )


def _import_stamp(value,label,fallback):
    if value in (None,''):return fallback
    if not isinstance(value,str):raise ValueError(label+'を確認してください。')
    value=value.strip()
    if not value or len(value)>40:raise ValueError(label+'を確認してください。')
    return value


def wearer_unmatched_contract_names(c,data,wearer,*,org=None):
    """着用者の利用契約のうち、拠点・部署の目標集合に無い契約名。"""
    from rental_management.legacy_import import target_wearer_contract_ids
    current=wearer_contract_ids(c,wearer['id'])
    target=set(target_wearer_contract_ids(
        c,data,wearer['customer_id'],wearer.get('department') or '',
        site_id=wearer.get('site_id'),org=org,wearer_id=wearer['id'],
    ))
    unmatched=[contract_id for contract_id in current if contract_id not in target]
    return _contract_names_for_ids(c,unmatched)


def wearers_outside_contract_targets(path,data,customer_id=None,*,org=None):
    """利用契約が本人の拠点・部署の目標集合から外れている着用者。"""
    wearers_out=[]
    with connection(path) as c:
        if customer_id in (None,''):
            rows=[dict(row) for row in c.execute(
                'SELECT id,customer_id,name,site_id,department FROM wearers ORDER BY id',
            )]
        else:
            cid=scope(data,customer_id)
            rows=[dict(row) for row in c.execute(
                'SELECT id,customer_id,name,site_id,department FROM wearers WHERE customer_id=? ORDER BY id',
                (cid,),
            )]
        for wearer in rows:
            if wearer_unmatched_contract_names(c,data,wearer,org=org):
                wearers_out.append(dict(id=wearer['id'],name=wearer.get('name') or ''))
    names=[row['name'] for row in wearers_out]
    return dict(count=len(names),names=names,wearers=wearers_out)


def wearers_newly_outside_contract_targets(before,after):
    """保存前は対象内で、保存後に対象から外れた着用者。"""
    before_ids={int(row['id']) for row in (before or {}).get('wearers') or [] if row.get('id') is not None}
    wearers=[row for row in (after or {}).get('wearers') or [] if int(row['id']) not in before_ids]
    names=[row.get('name') or '' for row in wearers]
    return dict(count=len(names),names=names,wearers=wearers)


def import_wearer_on_connection(c,data,user,d,*,created_at=None,updated_at=None,legacy=None,org=None):
    """取り込み専用（接続共有）。呼び出し側が BEGIN/COMMIT/ROLLBACK する。"""
    if not can_write(user):raise PermissionError('登録・貸与を行う権限がありません。')
    if not isinstance(d,dict):raise ValueError('入力を確認してください。')
    body=dict(d);body.pop('created_at',None);body.pop('updated_at',None)
    row=existing(c,'wearers',body['id'],data) if body.get('id') else None
    if row:version(row,body)
    before_contract_ids=wearer_contract_ids(c,row['id']) if row else []
    cid=scope(data,body.get('customer_id'))
    if row and row['customer_id']!=cid:raise ValueError('登録後の顧客は変更できません。')
    notes=text(body.get('notes',''),'備考',2000)
    name=text(body.get('name',''),'着用者名',100,True);code=text(body.get('employee_code',''),'管理番号',80);kana=text(body.get('kana',''),'フリガナ',100);department=text(body.get('department',''),'部署',100);site=body.get('site_id') or None
    staff_code=text(body.get('staff_code',''),'社員番号',80);barcode_color=text(body.get('barcode_color',''),'バーコードの色',40);name_color=text(body.get('name_color',''),'ネームの色',40);name_label=text(body.get('name_label',''),'ネームラベル出力名',100)
    if site and not any(n['id']==site and n['customer_id']==cid for n in data['sites']):raise ValueError('この顧客の拠点を選択してください。')
    status=body.get('status');joined=day(body.get('joined_date',''),'入社日');service_start=day(body.get('service_start_date',joined),'開始日');left=day(body.get('left_date',''),'退職日')
    if status not in ('在籍','休止','退職') or (service_start and left and left<service_start):raise ValueError('在籍状態と日付を確認してください。')
    contract_ids=body.get('contract_ids',([body['contract_id']] if body.get('contract_id') else []))
    if not isinstance(contract_ids,list) or len(contract_ids)>200:raise ValueError('利用する契約を確認してください。')
    contract_ids=list(dict.fromkeys(integer(k,'契約') for k in contract_ids))
    for contract_id in contract_ids:
        contract=existing(c,'contracts',contract_id,data)
        if contract['customer_id']!=cid:raise ValueError('同じ顧客の契約を選択してください。')
    contract_id=contract_ids[0] if contract_ids else None
    now=datetime.now().isoformat(timespec='seconds')
    created=_import_stamp(created_at,'作成日',now);updated=_import_stamp(updated_at,'更新日',now)
    values=dict(customer_id=cid,name=name,employee_code=code,kana=kana,site_id=site,department=department,contract_id=contract_id,status=status,joined_date=joined,left_date=left,size_notes=text(body.get('size_notes',''),'サイズ情報',500),notes=notes,staff_code=staff_code,barcode_color=barcode_color,name_color=name_color,name_label=name_label,service_start_date=service_start,kana_reading=_estimated_kana_reading(name),updated_at=updated)
    if row:
        c.execute('UPDATE wearers SET '+','.join(k+'=?' for k in values)+',version=version+1 WHERE id=?',(*values.values(),row['id']));ident=row['id']
    else:
        values=dict(values,created_at=created)
        ident=c.execute('INSERT INTO wearers('+','.join(values)+') VALUES('+','.join('?' for _ in values)+')',tuple(values.values())).lastrowid
    c.execute('DELETE FROM wearer_contracts WHERE wearer_id=?',(ident,))
    c.executemany('INSERT INTO wearer_contracts VALUES(?,?)',[(ident,k) for k in contract_ids])
    if legacy is not None:upsert_wearer_legacy(c,ident,legacy,updated)
    if body.get('external_key') not in (None,''):
        c.execute('UPDATE wearers SET external_key=? WHERE id=?',(text(str(body.get('external_key')),'external_key',200,True),ident))
    emit(c,cid,'wearer',ident,'取込' if not row else '取込更新',user,dict(body,contract_ids=contract_ids))
    result=dict(ok=True,id=ident)
    if row and set(before_contract_ids)!=set(contract_ids):
        result['contract_change']=dict(
            wearer_id=ident,name=name,
            before_contracts=_contract_names_for_ids(c,before_contract_ids),
            after_contracts=_contract_names_for_ids(c,contract_ids),
        )
    return result


def import_wearer(path,data,user,d,*,created_at=None,updated_at=None,legacy=None,org=None):
    """取り込み専用。画面の /api/rental/save からは呼ばない。作成日・更新日を指定できる。"""
    with connection(path) as c:
        c.execute('BEGIN IMMEDIATE')
        try:
            result=import_wearer_on_connection(c,data,user,d,created_at=created_at,updated_at=updated_at,legacy=legacy,org=org)
            c.commit();return result
        except sqlite3.IntegrityError as e:
            c.rollback();raise ValueError('管理番号・KID・外部キーが重複していないか確認してください。') from e
        except Exception:
            c.rollback();raise


def _positive_id(value):
    if isinstance(value,bool) or value in (None,''):return None
    if isinstance(value,int):return value if value>0 else None
    if isinstance(value,str) and value.strip().isdigit():
        number=int(value.strip())
        return number if number>0 else None
    return None


def _master_contract_page(data,allowed,params):
    """会社単位の契約台帳。view=master のときだけ使い、contracts テーブルは読まない。"""
    allowed_set=set(allowed)
    handle_product={}
    for handle in data.get('handles') or []:
        hid=handle.get('id')
        if isinstance(hid,int):handle_product[hid]=handle.get('product_id')
    q=str(params.get('q') or '').strip()[:200].casefold()
    status=str(params.get('status') or '')
    filtered=[]
    for master in data.get('contract_masters') or []:
        if master.get('customer_id') not in allowed_set:continue
        contract=copy.deepcopy(master.get('contract') or {})
        uniforms=[]
        for uniform in contract.get('uniforms') or []:
            if not isinstance(uniform,dict):continue
            item=dict(uniform)
            product_id=_positive_id(item.get('product_id'))
            if product_id is None:
                hid=_positive_id(item.get('customer_product_id'))
                product_id=_positive_id(handle_product.get(hid)) if hid is not None else None
            item['product_id']=product_id
            uniforms.append(item)
        contract['uniforms']=uniforms
        active=contract.get('active',True) not in (False,0,'0')
        if status in ('有効','1') and not active:continue
        if status in ('停止','0') and active:continue
        if q:
            hay=' '.join([
                str(master.get('department') or ''),
                str(contract.get('name') or ''),
                str(contract.get('notes') or ''),
                str(contract.get('service_type') or ''),
                str(master.get('scope_name') or ''),
                ' '.join(str((item or {}).get('name') or '') for item in (master.get('applies') or [])),
            ]).casefold()
            if q not in hay:continue
        service=contract.get('service_type') or ''
        lines=[]
        for uniform in uniforms:
            if uniform.get('active') is False:continue
            quantity=None if service in ('CL','クリーニングのみ') else uniform.get('default_qty')
            lines.append(dict(
                customer_product_id=uniform.get('customer_product_id'),
                product_id=uniform.get('product_id'),
                quantity=quantity,
                display_name=uniform.get('display_name') or '',
                default_qty=uniform.get('default_qty'),
            ))
        filtered.append(dict(
            master,
            contract=contract,
            name=contract.get('name') or '',
            service_type=service,
            kind=contract.get('kind') or '',
            start_date=contract.get('start_date') or '0001-01-01',
            end_date=contract.get('end_date') or '',
            notes=contract.get('notes') or '',
            active=active,
            lines=lines,
        ))
    page=max(1,int(params.get('page',1) or 1));limit=50
    start=(page-1)*limit
    return dict(rows=filtered[start:start+limit],total=len(filtered),page=page,pageSize=limit)


def wearer_site_counts(c, where, args):
    """選択中の顧客範囲について、拠点ごとの在籍件数と拠点未設定の件数を返す。"""
    sites=[]
    for row in c.execute(
        "SELECT t.site_id AS site_id, count(*) AS n FROM wearers t WHERE "+where+" AND t.status='在籍' AND IFNULL(t.site_id,'')!='' GROUP BY t.site_id",
        args,
    ):
        sites.append(dict(site_id=row['site_id'], active=int(row['n'])))
    sites.sort(key=lambda item: item['site_id'] or '')
    unassigned=c.execute(
        "SELECT count(*) FROM wearers t WHERE "+where+" AND (t.site_id IS NULL OR t.site_id = '')",
        args,
    ).fetchone()[0]
    return dict(sites=sites, unassigned=int(unassigned))


def _apply_wearer_site_filter(where, args, site_id):
    if site_id in (None, ''):return where, args
    if not isinstance(site_id, str):site_id=str(site_id)
    site_id=site_id.strip()
    if not site_id:return where, args
    if len(site_id)>200:raise ValueError('拠点を確認してください。')
    if site_id=='__unassigned__':
        return where+" AND (t.site_id IS NULL OR t.site_id = '')", args
    return where+' AND t.site_id = ?', args+[site_id]


def _named_department_list(cfg):
    names=[]
    seen=set()
    for dep in (cfg or {}).get('departments') or []:
        if not isinstance(dep, dict):
            continue
        name=str(dep.get('name') or '').strip()
        if not name or name in seen:
            continue
        seen.add(name)
        names.append(name)
    return names


def customer_department_orders(desk, customer_id):
    """概要の部署一覧順。all は会社／ライブラリ順、sites は拠点ごとの割当順。"""
    import web_requests
    import web_request_organizations as org
    import web_request_department_registry as registry
    import web_request_inheritance as inheritance
    from common_contracts import _uses_department_library

    customer_id=int(customer_id)
    base=web_requests.read_config(desk, customer_id)
    organization=org.read(desk)
    sites=[n for n in organization.get('nodes') or [] if n.get('customer_id')==customer_id and n.get('kind')=='site']
    library_on=_uses_department_library(desk, customer_id)
    if library_on:
        source=registry.library(desk, base).get('draft') or {}
    else:
        source=(base or {}).get('draft') or {}
    all_names=_named_department_list(source)
    by_site={}
    for site in sites:
        try:
            if library_on:
                cfg=registry.configuration(desk, base, organization, site)
            else:
                cfg=inheritance.resolve(desk, base, organization, site['id'])[0]
            by_site[str(site['id'])]=_named_department_list(cfg)
        except Exception:
            by_site[str(site['id'])]=list(all_names)
    return dict(all=all_names, sites=by_site)


def overview_department_names(data, customer_id, site_id=None):
    orders=(data or {}).get('department_orders') or {}
    if customer_id in (None, ''):
        return []
    try:
        key=int(customer_id)
    except (TypeError, ValueError):
        key=customer_id
    entry=orders.get(key) or orders.get(str(key)) or {}
    site=str(site_id or '').strip()
    if site and site not in ('__unassigned__', 'all'):
        names=(entry.get('sites') or {}).get(site)
        if names is not None:
            return [str(name).strip() for name in names if str(name or '').strip()]
    return [str(name).strip() for name in (entry.get('all') or []) if str(name or '').strip()]


def sort_departments_by_overview(names, overview):
    present=[]
    seen=set()
    for name in names or []:
        label=str(name or '').strip()
        if not label or label in seen:
            continue
        seen.add(label)
        present.append(label)
    ordered=[]
    used=set()
    for name in overview or []:
        label=str(name or '').strip()
        if label and label in seen and label not in used:
            ordered.append(label)
            used.add(label)
    extras=sorted(label for label in present if label not in used)
    return ordered+extras


def wearer_name_sort_reading(wearer):
    """画面の名前並べ替え用。フリガナ優先の読みを五十音向けに揃える。"""
    return normalize_reading(effective_reading(wearer))


def _roster_department_is_all(department):
    if department in (None, ''):
        return True
    if not isinstance(department, str):
        department=str(department)
    department=department.strip()
    return (not department) or department=='all'


def sort_wearers_by_overview_department(wearers, overview):
    """部署ごとにまとめ、概要の部署順。未登録は文字順で後ろ、空部署は最後。同部署内は読み順。"""
    rows=sort_wearers(wearers)
    names=[]
    seen=set()
    for wearer in rows:
        label=str((wearer or {}).get('department') or '').strip()
        if label and label not in seen:
            seen.add(label)
            names.append(label)
    rank={name:i for i,name in enumerate(sort_departments_by_overview(names, overview))}
    empty_rank=len(rank)
    return sorted(
        rows,
        key=lambda wearer: empty_rank if not str((wearer or {}).get('department') or '').strip()
        else rank[str((wearer or {}).get('department') or '').strip()],
    )


def wearer_department_candidates(c, where, args, data=None, customer_id=None, site_id=None):
    """部署絞り込み前の顧客・拠点・状態範囲から、部署候補と未設定件数を返す。"""
    departments=[]
    for row in c.execute(
        "SELECT DISTINCT TRIM(t.department) AS department FROM wearers t WHERE "+where
        +" AND TRIM(IFNULL(t.department,''))!='' ORDER BY TRIM(t.department)",
        args,
    ):
        departments.append(row['department'])
    departments=sort_departments_by_overview(
        departments,
        overview_department_names(data, customer_id, site_id),
    )
    unassigned=c.execute(
        "SELECT count(*) FROM wearers t WHERE "+where+" AND TRIM(IFNULL(t.department,''))=''",
        args,
    ).fetchone()[0]
    return departments, int(unassigned)


def _apply_wearer_department_filter(where, args, department):
    if department in (None, ''):return where, args
    if not isinstance(department, str):department=str(department)
    department=department.strip()
    if not department or department=='all':return where, args
    if len(department)>200:raise ValueError('部署を確認してください。')
    if department=='__empty__':
        return where+" AND TRIM(IFNULL(t.department,''))=''", args
    return where+" AND TRIM(IFNULL(t.department,''))=?", args+[department]


def _summary_site_id(params):
    site_id=params.get('site_id')
    if site_id in (None, ''):return ''
    if not isinstance(site_id, str):site_id=str(site_id)
    site_id=site_id.strip()
    if not site_id:return ''
    if len(site_id)>200:raise ValueError('拠点を確認してください。')
    return site_id


def _summary_category_id(params):
    category_id=(params or {}).get('category_id')
    if category_id in (None, ''):return ''
    if not isinstance(category_id, str):category_id=str(category_id)
    category_id=category_id.strip()
    if not category_id:return ''
    if len(category_id)>200:raise ValueError('カテゴリを確認してください。')
    return category_id


def _include_sites(params):
    return str((params or {}).get('include_sites') or '').strip() in ('1', 'true', 'yes')


def _id_chunks(ids, size=400):
    values=list(ids or [])
    for i in range(0, len(values), size):
        yield values[i:i+size]


def _customer_site_summaries(c, data, cid, allowed, where, args):
    """拠点ごとの概要。拠点ごとに同じ集計を繰り返さず、1回の読み取りで分ける。"""
    allowed_set=set(allowed)
    cid_int=None
    if cid not in (None, ''):
        try:cid_int=int(cid)
        except (TypeError, ValueError):cid_int=None
    sites=[]
    for site in data.get('sites') or []:
        if site.get('customer_id') not in allowed_set:continue
        if cid_int is not None and site.get('customer_id')!=cid_int:continue
        sid=str(site.get('id') or '')
        if not sid:continue
        sites.append(site)
    if not sites:
        return {}
    contracts_n=c.execute('SELECT count(*) FROM contracts t WHERE '+where,args).fetchone()[0]
    wearers_by_site={}
    active_by_site={}
    for row in c.execute('SELECT site_id,status FROM wearers t WHERE '+where,args):
        sid=str(row['site_id'] or '')
        if not sid:continue
        wearers_by_site[sid]=wearers_by_site.get(sid,0)+1
        if (row['status'] or '')=='在籍':
            active_by_site[sid]=active_by_site.get(sid,0)+1
    loaned_by_site={}
    assigned_by_site={}
    pending_by_site={}
    service_by_site={}
    units_by_site={}
    for row in c.execute(
        "SELECT w.site_id AS site_id,w.status AS wearer_status,t.relation_type AS relation_type,"
        "t.unit_id AS unit_id,u.customer_product_id AS customer_product_id,u.size AS size,"
        "u.custom_item_key AS custom_item_key,COALESCE(ct.service_type,'') AS service_type "
        "FROM loans t JOIN wearers w ON w.id=t.wearer_id "
        "LEFT JOIN units u ON u.id=t.unit_id "
        "LEFT JOIN contracts ct ON ct.id=t.contract_id "
        "WHERE "+where+" AND t.returned_date IS NULL",
        args,
    ):
        sid=str(row['site_id'] or '')
        if not sid:continue
        relation=row['relation_type'] or ''
        if relation=='貸与':
            loaned_by_site[sid]=loaned_by_site.get(sid,0)+1
            if (row['wearer_status'] or '')=='退職':
                pending_by_site[sid]=pending_by_site.get(sid,0)+1
        elif relation=='着用登録':
            assigned_by_site[sid]=assigned_by_site.get(sid,0)+1
        service_key=row['service_type'] or ''
        bucket=service_by_site.setdefault(sid,{})
        bucket[service_key]=bucket.get(service_key,0)+1
        if row['customer_product_id'] is None and row['size'] is None and row['custom_item_key'] is None:
            continue
        units_by_site.setdefault(sid,{})[int(row['unit_id'])]=row
    result={}
    for site in sites:
        sid=str(site.get('id') or '')
        loaned=loaned_by_site.get(sid,0)
        assigned=assigned_by_site.get(sid,0)
        unit_rows=list((units_by_site.get(sid) or {}).values())
        departments=len(overview_department_names(data, cid, sid))
        result[sid]=dict(
            contracts=contracts_n,
            wearers=wearers_by_site.get(sid,0),
            active_wearers=active_by_site.get(sid,0),
            loaned=loaned,
            assigned=assigned,
            in_use=loaned+assigned,
            in_use_by_service=_summary_service_breakdown(dict(service_by_site.get(sid) or {})),
            return_pending=pending_by_site.get(sid,0),
            units=len(unit_rows),
            off_master_size=sum(1 for u in unit_rows if counts_as_off_master_size(data,u)),
            sites=departments,
            departments=departments,
            site_id=sid,
            site_name=site.get('name') or '',
        )
    return result


def _summary_service_breakdown(by_service):
    # レンタル／リース／CL は0件でも常に出し、クリーニングのみ・その他は1件以上のときだけ
    always=('レンタル','リース','CL')
    breakdown=[dict(service_type=service,count=by_service.pop(service,0)) for service in always]
    for service in SERVICES:
        if service in always:continue
        n=by_service.pop(service,0)
        if n:breakdown.append(dict(service_type=service,count=n))
    other=sum(by_service.values())
    if other:breakdown.append(dict(service_type='その他',count=other))
    return breakdown


def _site_id_filter(column, site_ids):
    ids=[str(site_id) for site_id in site_ids]
    if len(ids)==1:
        return ' AND '+column+'=?', ids
    return ' AND '+column+' IN ('+','.join('?' for _ in ids)+')', ids


def _empty_sites_summary():
    return dict(
        wearers=0,
        active_wearers=0,
        loaned=0,
        assigned=0,
        in_use=0,
        in_use_by_service=_summary_service_breakdown({}),
        return_pending=0,
        units=0,
        off_master_size=0,
        sites=0,
    )


def _sites_summary(c, data, where, args, site_ids):
    """指定拠点の着用者だけを、会社全体と同じ貸与条件で数える。"""
    ids=[str(site_id) for site_id in (site_ids or []) if str(site_id or '').strip()]
    if not ids:
        return _empty_sites_summary()
    wearer_clause, wearer_ids=_site_id_filter('t.site_id', ids)
    loan_clause, loan_ids=_site_id_filter('w.site_id', ids)
    wearer_where=where+wearer_clause
    wearer_args=list(args)+wearer_ids
    loan_args=list(args)+loan_ids
    counts={}
    counts['wearers']=c.execute('SELECT count(*) FROM wearers t WHERE '+wearer_where,wearer_args).fetchone()[0]
    counts['active_wearers']=c.execute("SELECT count(*) FROM wearers t WHERE "+wearer_where+" AND t.status='在籍'",wearer_args).fetchone()[0]
    counts['loaned']=c.execute(
        "SELECT count(*) FROM loans t JOIN wearers w ON w.id=t.wearer_id "
        "WHERE "+where+" AND t.returned_date IS NULL AND t.relation_type='貸与'"+loan_clause,
        loan_args,
    ).fetchone()[0]
    counts['assigned']=c.execute(
        "SELECT count(*) FROM loans t JOIN wearers w ON w.id=t.wearer_id "
        "WHERE "+where+" AND t.returned_date IS NULL AND t.relation_type='着用登録'"+loan_clause,
        loan_args,
    ).fetchone()[0]
    counts['return_pending']=c.execute(
        "SELECT count(*) FROM loans t JOIN wearers w ON w.id=t.wearer_id "
        "WHERE "+where+" AND t.returned_date IS NULL AND t.relation_type='貸与' AND w.status='退職'"+loan_clause,
        loan_args,
    ).fetchone()[0]
    by_service={}
    for row in c.execute(
        "SELECT COALESCE(ct.service_type,'') AS service_type,count(*) AS n "
        "FROM loans t JOIN wearers w ON w.id=t.wearer_id "
        "LEFT JOIN contracts ct ON ct.id=t.contract_id "
        "WHERE "+where+" AND t.returned_date IS NULL"+loan_clause+" "
        "GROUP BY COALESCE(ct.service_type,'')",
        loan_args,
    ):
        by_service[row['service_type'] or '']=int(row['n'])
    counts['in_use']=counts['loaned']+counts['assigned']
    counts['in_use_by_service']=_summary_service_breakdown(by_service)
    unit_rows=c.execute(
        "SELECT DISTINCT u.id,u.customer_product_id,u.size,u.custom_item_key "
        "FROM loans t JOIN wearers w ON w.id=t.wearer_id JOIN units u ON u.id=t.unit_id "
        "WHERE "+where+" AND t.returned_date IS NULL"+loan_clause,
        loan_args,
    ).fetchall()
    counts['units']=len(unit_rows)
    counts['off_master_size']=sum(1 for u in unit_rows if counts_as_off_master_size(data,u))
    counts['sites']=len(ids)
    return counts


def _site_summary(c, data, cid, allowed, where, args, site_id):
    """拠点の概要。会社全体と同じ貸与条件で、その拠点の着用者だけを数える。"""
    counts={t:c.execute('SELECT count(*) FROM '+t+' t WHERE '+where,args).fetchone()[0] for t in ['contracts','wearers']}
    counts.update(_sites_summary(c, data, where, args, [site_id]))
    counts['departments']=len(overview_department_names(data, cid, site_id))
    counts['sites']=counts['departments']
    site=next((s for s in (data.get('sites') or []) if str(s.get('id'))==site_id and (not allowed or s.get('customer_id') in set(allowed))), None)
    counts['site_id']=site_id
    counts['site_name']=(site or {}).get('name') or ''
    return counts


def _summary_org_nodes(data, cid):
    nodes=list((data or {}).get('org_nodes') or [])
    if not nodes:
        nodes=list((data or {}).get('sites') or [])
    if cid in (None, ''):
        return nodes
    try:
        cid_int=int(cid)
    except (TypeError, ValueError):
        return nodes
    return [n for n in nodes if n.get('customer_id') in (None, cid_int) or str(n.get('customer_id'))==str(cid_int)]


def _category_site_ids(data, cid, category_id):
    nodes=_summary_org_nodes(data, cid)
    sites=[n for n in nodes if n.get('kind')=='site' or (not n.get('kind') and n.get('id'))]
    if category_id=='__direct__':
        company=next((n for n in nodes if n.get('kind')=='company'), None)
        if not company:
            raise ValueError('カテゴリを確認してください。')
        return [str(n.get('id')) for n in sites if str(n.get('parent_id') or '')==str(company.get('id') or '') and n.get('id')]
    region=next((n for n in nodes if str(n.get('id'))==str(category_id)), None)
    if not region or region.get('kind')!='region':
        raise ValueError('カテゴリを確認してください。')
    return [str(n.get('id')) for n in sites if str(n.get('parent_id') or '')==str(region.get('id')) and n.get('id')]


def _category_summary(c, data, cid, allowed, where, args, category_id):
    """カテゴリの概要。対象拠点の着用者だけを、拠点別と同じ条件で合計する。"""
    if cid in (None, ''):
        raise ValueError('顧客を確認してください。')
    try:
        cid_int=scope(data, int(cid))
    except (TypeError, ValueError) as error:
        raise ValueError('顧客を確認してください。') from error
    site_ids=_category_site_ids(data, cid_int, category_id)
    counts=_sites_summary(c, data, where, args, site_ids)
    counts['sites']=len(site_ids)
    counts['category_id']=category_id
    return counts


def _summary_alert_kind(params):
    kind=str((params or {}).get('kind') or '').strip()
    if kind not in ('return_pending','off_master_size'):
        raise ValueError('内訳の種類を確認してください。')
    return kind


def _summary_alert_site_ids(data, cid, params):
    site_id=_summary_site_id(params)
    category_id=_summary_category_id(params)
    if site_id and category_id:
        raise ValueError('拠点とカテゴリは同時に指定できません。')
    if category_id:
        if cid in (None, ''):
            raise ValueError('顧客を確認してください。')
        try:
            cid_int=scope(data, int(cid))
        except (TypeError, ValueError) as error:
            raise ValueError('顧客を確認してください。') from error
        return _category_site_ids(data, cid_int, category_id)
    if site_id:
        return [site_id]
    return None


def _summary_alert_row(row):
    item=dict(row)
    wearer_id=item.get('wearer_id')
    item['wearer_id']=int(wearer_id) if wearer_id not in (None, '') else None
    item['unit_id']=int(item.get('unit_id') or item.get('id') or 0)
    item.pop('id', None)
    return item


def _summary_alert_units(c, data, cid, allowed, where, args, params):
    """概要カードと同じ条件で、退職者の返却待ち／在庫にないサイズの個体一覧を返す。"""
    kind=_summary_alert_kind(params)
    site_ids=_summary_alert_site_ids(data, cid, params)
    unit_cols=(
        'u.id AS unit_id,u.barcode,u.size,u.customer_product_id,u.product_id,'
        'u.custom_item_key,u.custom_item_name,'
        'w.id AS wearer_id,w.name AS wearer_name,w.staff_code,w.employee_code,'
        'w.department,w.site_id,w.left_date'
    )
    if kind=='return_pending':
        loan_clause=''
        loan_args=list(args)
        if site_ids is not None:
            ids=[str(site_id) for site_id in site_ids if str(site_id or '').strip()]
            if not ids:
                return dict(kind=kind, rows=[], total=0)
            loan_clause, loan_ids=_site_id_filter('w.site_id', ids)
            loan_args=list(args)+loan_ids
        rows=[_summary_alert_row(r) for r in c.execute(
            'SELECT '+unit_cols+' FROM loans t JOIN wearers w ON w.id=t.wearer_id '
            'JOIN units u ON u.id=t.unit_id WHERE '+where
            +" AND t.returned_date IS NULL AND t.relation_type='貸与' AND w.status='退職'"
            +loan_clause+' ORDER BY w.left_date, w.name, u.barcode, u.id',
            loan_args,
        )]
        return dict(kind=kind, rows=rows, total=len(rows))
    if site_ids is not None:
        ids=[str(site_id) for site_id in site_ids if str(site_id or '').strip()]
        if not ids:
            return dict(kind=kind, rows=[], total=0)
        loan_clause, loan_ids=_site_id_filter('w.site_id', ids)
        loan_args=list(args)+loan_ids
        unit_rows=c.execute(
            'SELECT DISTINCT '+unit_cols+' FROM loans t JOIN wearers w ON w.id=t.wearer_id '
            'JOIN units u ON u.id=t.unit_id WHERE '+where
            +' AND t.returned_date IS NULL'+loan_clause
            +' ORDER BY w.name, u.barcode, u.id',
            loan_args,
        ).fetchall()
    else:
        unit_rows=c.execute(
            'SELECT t.id AS unit_id,t.barcode,t.size,t.customer_product_id,t.product_id,'
            't.custom_item_key,t.custom_item_name,'
            'w.id AS wearer_id,w.name AS wearer_name,w.staff_code,w.employee_code,'
            'w.department,w.site_id,w.left_date '
            'FROM units t LEFT JOIN loans l ON l.unit_id=t.id AND l.returned_date IS NULL '
            'LEFT JOIN wearers w ON w.id=l.wearer_id WHERE '+where
            +' ORDER BY w.name, t.barcode, t.id',
            args,
        ).fetchall()
    rows=[_summary_alert_row(u) for u in unit_rows if counts_as_off_master_size(data, u)]
    return dict(kind=kind, rows=rows, total=len(rows))


def get(path,data,params):
    entity=params.get('entity','summary');cid=params.get('customer_id');allowed=[x['id'] for x in data['customers']]
    if entity in ('wearers','loans'):
        apply_due_wearer_leaves(path)
        apply_due_transfers(path)
    if cid:allowed=[scope(data,int(cid))]
    if entity=='contracts' and str(params.get('view') or '')=='master':
        return _master_contract_page(data,allowed,params)
    placeholder=','.join('?' for _ in allowed) or 'NULL'
    where='t.customer_id IN ('+placeholder+')';args=list(allowed)
    scope_where,scope_args=where,list(args)
    with connection(path) as c:
        if entity=='summary_units':
            return _summary_alert_units(c, data, cid, allowed, where, args, params)
        if entity=='summary':
            site_id=_summary_site_id(params)
            category_id=_summary_category_id(params)
            if site_id and category_id:
                raise ValueError('拠点とカテゴリは同時に指定できません。')
            if category_id:
                return _category_summary(c, data, cid, allowed, where, args, category_id)
            if site_id:
                return _site_summary(c, data, cid, allowed, where, args, site_id)
            counts={t:c.execute('SELECT count(*) FROM '+t+' t WHERE '+where,args).fetchone()[0] for t in ['contracts','wearers','units']}
            counts['active_wearers']=c.execute("SELECT count(*) FROM wearers t WHERE "+where+" AND t.status='在籍'",args).fetchone()[0]
            allowed_set=set(allowed)
            counts['sites']=sum(1 for s in (data.get('sites') or []) if s.get('customer_id') in allowed_set)
            counts['loaned']=c.execute("SELECT count(*) FROM loans t WHERE "+where+" AND t.returned_date IS NULL AND t.relation_type='貸与'",args).fetchone()[0]
            counts['assigned']=c.execute("SELECT count(*) FROM loans t WHERE "+where+" AND t.returned_date IS NULL AND t.relation_type='着用登録'",args).fetchone()[0]
            counts['return_pending']=c.execute("SELECT count(*) FROM loans t JOIN wearers w ON w.id=t.wearer_id WHERE "+where+" AND t.returned_date IS NULL AND t.relation_type='貸与' AND w.status='退職'",args).fetchone()[0]
            by_service={}
            for row in c.execute(
                "SELECT COALESCE(ct.service_type,'') AS service_type,count(*) AS n "
                "FROM loans t LEFT JOIN contracts ct ON ct.id=t.contract_id "
                "WHERE "+where+" AND t.returned_date IS NULL "
                "GROUP BY COALESCE(ct.service_type,'')",
                args,
            ):
                by_service[row['service_type'] or '']=int(row['n'])
            counts['in_use']=counts['loaned']+counts['assigned']
            counts['in_use_by_service']=_summary_service_breakdown(by_service)
            unit_sizes=c.execute('SELECT customer_product_id,size,custom_item_key FROM units t WHERE '+where,args).fetchall()
            counts['off_master_size']=sum(1 for u in unit_sizes if counts_as_off_master_size(data,u))
            if _include_sites(params):
                counts=dict(counts)
                counts['site_summaries']=_customer_site_summaries(c, data, cid, allowed, where, args)
            return counts
        if entity=='customer_counts':
            def by_customer(sql,params=()):
                return {int(r['customer_id']):int(r['n']) for r in c.execute(sql,params)}
            contracts=by_customer('SELECT customer_id,count(*) AS n FROM contracts t WHERE '+where+' GROUP BY customer_id',args)
            wearers=by_customer('SELECT customer_id,count(*) AS n FROM wearers t WHERE '+where+' GROUP BY customer_id',args)
            units=by_customer('SELECT customer_id,count(*) AS n FROM units t WHERE '+where+' GROUP BY customer_id',args)
            loaned=by_customer("SELECT customer_id,count(*) AS n FROM loans t WHERE "+where+" AND returned_date IS NULL AND relation_type='貸与' GROUP BY customer_id",args)
            assigned=by_customer("SELECT customer_id,count(*) AS n FROM loans t WHERE "+where+" AND returned_date IS NULL AND relation_type='着用登録' GROUP BY customer_id",args)
            pending=by_customer("SELECT t.customer_id,count(*) AS n FROM loans t JOIN wearers w ON w.id=t.wearer_id WHERE "+where+" AND t.returned_date IS NULL AND t.relation_type='貸与' AND w.status='退職' GROUP BY t.customer_id",args)
            off_master={}
            for u in c.execute('SELECT customer_id,customer_product_id,size,custom_item_key FROM units t WHERE '+where,args):
                if counts_as_off_master_size(data,u):
                    cid_u=int(u['customer_id'])
                    off_master[cid_u]=off_master.get(cid_u,0)+1
            rows=[]
            for cid in allowed:
                rows.append(dict(
                    customer_id=cid,
                    contracts=contracts.get(cid,0),
                    wearers=wearers.get(cid,0),
                    units=units.get(cid,0),
                    loaned=loaned.get(cid,0),
                    assigned=assigned.get(cid,0),
                    return_pending=pending.get(cid,0),
                    off_master_size=off_master.get(cid,0),
                ))
            return dict(rows=rows)
        if entity=='idcode_skipped':
            return _idcode_skipped_page(c,where,args,params,data)
        if entity=='department_contracts':
            from rental_management.legacy_import import match_department_contracts
            customer_id=scope(data, int(params.get('customer_id')))
            ids=match_department_contracts(
                c, data, customer_id, params.get('department') or '',
                site_id=params.get('site_id') or None,
                org=data.get('org'),
            )
            return dict(contract_ids=ids)
        table={'contracts':'contracts','wearers':'wearers','units':'units','loans':'loans','events':'events'}.get(entity)
        if not table:raise ValueError('表示する台帳を確認してください。')
        ident=params.get('id');search=str(params.get('q','')).strip()[:200];status=params.get('status','')
        if ident:where+=' AND t.id=?';args.append(integer(int(ident),'対象'))
        if search:
            columns={'contracts':['name','notes'],'wearers':['employee_code','name','kana','department','staff_code','notes'],'units':['asset_code','barcode','notes','branch_no'],'loans':[],'events':['action','actor']}[entity]
            if columns:where+=' AND ('+' OR '.join('instr(lower(t.'+col+'),lower(?))>0' for col in columns)+')';args.extend([search]*len(columns))
        if status and entity=='wearers':where+=' AND t.status=?';args.append(status)
        if entity=='wearers':where,args=_apply_wearer_site_filter(where,args,params.get('site_id'))
        if entity=='wearers':where,args=_apply_wearer_department_filter(where,args,params.get('department'))
        if status and entity=='units':
            if status in ('貸与中','着用登録中'):
                where+=" AND EXISTS(SELECT 1 FROM loans z WHERE z.unit_id=t.id AND z.returned_date IS NULL AND z.relation_type=?)";args.append('貸与' if status=='貸与中' else '着用登録')
            else:
                where+=' AND t.status=?';args.append(status)
                if status=='待機':where+=' AND NOT EXISTS(SELECT 1 FROM loans z WHERE z.unit_id=t.id AND z.returned_date IS NULL)'
        if status and entity=='loans':
            if status=='退職者の返却待ち':
                where+=" AND t.returned_date IS NULL AND t.relation_type='貸与' AND EXISTS(SELECT 1 FROM wearers w WHERE w.id=t.wearer_id AND w.status='退職')"
            elif status=='使用中':
                where+=' AND t.returned_date IS NULL'
            else:
                where+=' AND t.returned_date IS '+('NULL' if status in ('貸与中','着用登録中') else 'NOT NULL')
                where+=' AND t.relation_type=?';args.append('着用登録' if status in ('着用登録中','着用解除済み') else '貸与')
        if params.get('wearer_id') and entity=='loans':where+=' AND t.wearer_id=?';args.append(int(params['wearer_id']))
        if params.get('unit_id') and entity=='loans':where+=' AND t.unit_id=?';args.append(int(params['unit_id']))
        if entity=='units' and params.get('code'):
            code=str(params.get('code','')).strip()
            if not code:raise ValueError('バーコードまたは管理番号を確認してください。')
            where+=' AND (t.barcode=? OR t.asset_code=?)';args.extend([code,code])
        if params.get('record_id') and entity=='events':
            if params.get('record_type') not in ('contract','wearer','unit'):raise ValueError('履歴の対象を確認してください。')
            where+=' AND t.entity=? AND t.entity_id=?';args.extend([params['record_type'],int(params['record_id'])])
        from_table=table+' t'
        if entity=='loans' and params.get('wearer_id'):from_table='loans t INDEXED BY loans_wearer'
        total=c.execute('SELECT count(*) FROM '+from_table+' WHERE '+where,args).fetchone()[0]
        page=max(1,int(params.get('page',1)));limit=50
        if entity=='loans' and params.get('wearer_id'):limit=500
        wearers_all=entity=='wearers' and not ident and str(params.get('all') or '').strip() in ('1','true')
        joins='';extra=''
        if entity=='units':joins=' LEFT JOIN loans l ON l.unit_id=t.id AND l.returned_date IS NULL LEFT JOIN wearers w ON w.id=l.wearer_id';extra=',l.id AS loan_id,l.wearer_id,l.relation_type,w.name AS wearer_name,w.employee_code AS wearer_employee_code,w.department AS wearer_department,w.site_id AS wearer_site_id,w.name_label AS wearer_name_label'
        if entity=='wearers' and ident:extra=',(SELECT count(*) FROM loans l JOIN units u ON u.id=l.unit_id WHERE l.wearer_id=t.id AND l.returned_date IS NULL AND IFNULL(u.unreturned,0)=0) AS loan_count'
        if entity=='loans':joins=' JOIN units u ON u.id=t.unit_id JOIN wearers w ON w.id=t.wearer_id JOIN contracts k ON k.id=t.contract_id';extra=',u.asset_code,u.barcode,u.product_id,u.customer_product_id,u.size,u.inseam_cm,u.wash_count,u.branch_no,u.relabel_needed,u.unreturned,u.status AS unit_status,u.custom_item_key,u.custom_item_name,w.name AS wearer_name,w.employee_code,w.name_label AS wearer_name_label,w.notes AS wearer_notes,k.name AS contract_name,k.service_type AS contract_service_type'
        if entity=='wearers' and not ident:
            matched=[dict(r) for r in c.execute('SELECT t.*'+extra+' FROM '+from_table+joins+' WHERE '+where,args)]
            _fill_missing_kana_readings(c,matched)
            matched=sort_wearers(matched)
            if wearers_all:
                page=1
                limit=max(len(matched),1)
                rows=matched
            else:
                rows=matched[(page-1)*limit:page*limit]
            attach_wearer_loan_counts(c,rows)
        else:
            rows=[dict(r) for r in c.execute('SELECT t.*'+extra+' FROM '+from_table+joins+' WHERE '+where+' ORDER BY t.id DESC LIMIT ? OFFSET ?',(*args,limit,(page-1)*limit))]
            if entity=='wearers':
                _fill_missing_kana_readings(c,rows)
        display_by_ref={}
        for entry in data.get('common_contracts') or []:
            uniforms={}
            for u in (entry.get('contract') or {}).get('uniforms') or []:
                hid=u.get('customer_product_id')
                if hid and (u.get('display_name') or '').strip():
                    uniforms[hid]=(u.get('display_name') or '').strip()
            if uniforms:display_by_ref[entry['ref']]=uniforms
        for preset in data.get('presets') or []:
            uniforms=display_by_ref.setdefault(preset.get('ref') or '',{})
            for line in preset.get('lines') or []:
                hid=line.get('customer_product_id')
                if hid and (line.get('display_name') or '').strip() and hid not in uniforms:
                    uniforms[hid]=(line.get('display_name') or '').strip()
        contract_refs={r['id']:r['source_ref'] for r in c.execute('SELECT id,source_ref FROM contracts') if r['source_ref']}
        wearer_contract_map=wearer_contracts_payloads(c,[row['id'] for row in rows]) if entity=='wearers' else {}
        for row in rows:
            if entity=='wearers':
                row['contracts']=wearer_contract_map.get(int(row['id']),[]);row['contract_ids']=[k['id'] for k in row['contracts']];enrich_wearer_colors(row);row['sort_reading']=wearer_name_sort_reading(row);row.pop('kana_reading',None)
            if entity=='contracts':
                row['lines']=[dict(r) for r in c.execute('SELECT * FROM contract_lines WHERE contract_id=? ORDER BY id',(row['id'],))]
                ref=row.get('source_ref')
                for line in row['lines']:
                    line['display_name']=(display_by_ref.get(ref) or {}).get(line['customer_product_id'],'') if ref else ''
                for item in c.execute('SELECT item_key,display_name FROM contract_custom_lines WHERE contract_id=? ORDER BY id',(row['id'],)):
                    row['lines'].append(dict(contract_id=row['id'],customer_product_id=0,product_id=0,quantity=None,display_name=item['display_name'],custom_item_key=item['item_key'],custom_item_name=item['display_name']))
            if entity=='contracts' and row['service_type'] in ('CL','クリーニングのみ'):
                for line in row['lines']:line['quantity']=None
            if entity=='loans':
                row['issued_snapshot']=json.loads(row['issued_snapshot']) if ident else None
                ref=contract_refs.get(row.get('contract_id'))
                row['contract_display_name']=(display_by_ref.get(ref) or {}).get(row.get('customer_product_id'),'') if ref else ''
                if ident:row['transfer_records']=loan_transfer_history(c,row,data)
            if entity=='units' and row.get('loan_id'):
                loan=c.execute('SELECT contract_id FROM loans WHERE id=?',(row['loan_id'],)).fetchone()
                if loan:
                    ref=contract_refs.get(loan['contract_id'])
                    row['contract_display_name']=(display_by_ref.get(ref) or {}).get(row.get('customer_product_id'),'') if ref else ''
                else:
                    row['contract_display_name']=''
            if entity=='events':row['payload']=json.loads(row['payload']) if ident else None
            custom_name=(row.get('custom_item_name') or '').strip()
            if is_custom_item_key(row.get('custom_item_key') or '') and custom_name:
                row['contract_display_name']=custom_name
        if entity=='wearers':
            attach_wearer_qty_marks(c, data, rows, customer_id=params.get('customer_id'))
        if entity=='loans':
            _attach_loan_factory_flags(path, rows)
        result=dict(rows=rows,total=total,page=page,pageSize=limit)
        if entity=='wearers' and not ident:
            result['site_counts']=wearer_site_counts(c,scope_where,scope_args)
            dept_where,dept_args=scope_where,list(scope_args)
            if status:
                dept_where+=' AND t.status=?'
                dept_args.append(status)
            dept_where,dept_args=_apply_wearer_site_filter(dept_where,dept_args,params.get('site_id'))
            departments,unassigned=wearer_department_candidates(
                c, dept_where, dept_args,
                data=data,
                customer_id=params.get('customer_id') or (allowed[0] if len(allowed)==1 else None),
                site_id=params.get('site_id'),
            )
            result['departments']=departments
            result['department_unassigned_count']=unassigned
        return result


def _idcode_skipped_page(c,where,args,params,data=None):
    if not _reset_table_exists(c,'legacy_idcode_skipped_records'):
        return dict(rows=[],total=0,page=1,pageSize=0,customers=[])
    customer_total=c.execute('SELECT count(*) FROM legacy_idcode_skipped_records t WHERE '+where,args).fetchone()[0]
    search=str(params.get('q','')).strip()[:200]
    filtered_where,filtered_args=where,list(args)
    if search:
        columns=['barcode','old_product_code','old_product_name','old_size','wearer_name','employee_code','site_name']
        filtered_where+=' AND ('+' OR '.join('instr(lower(t.'+col+'),lower(?))>0' for col in columns)+')'
        filtered_args.extend([search]*len(columns))
    rows=[dict(r) for r in c.execute(
        'SELECT t.* FROM legacy_idcode_skipped_records t WHERE '+filtered_where+' ORDER BY t.imported_at DESC, t.id DESC',
        filtered_args,
    )]
    names={int(item['id']):item.get('name') or '' for item in (data or {}).get('customers') or [] if item.get('id') not in (None,'')}
    counts={}
    for row in c.execute(
        'SELECT t.customer_id,count(*) AS n FROM legacy_idcode_skipped_records t WHERE '+where+' GROUP BY t.customer_id',
        args,
    ):
        counts[int(row['customer_id'])]=int(row['n'])
    customers=[]
    for cid,n in counts.items():
        customers.append(dict(customer_id=cid,customer_name=names.get(cid) or ('顧客 #'+str(cid)),count=n))
    customers.sort(key=lambda item: (item['customer_name'], item['customer_id']))
    for row in rows:
        row['customer_name']=names.get(int(row['customer_id'])) or ('顧客 #'+str(row['customer_id']))
    return dict(rows=rows,total=int(customer_total),page=1,pageSize=len(rows),customers=customers)


def _roster_product_key(customer_product_id, product_id, custom_item_key):
    custom=(custom_item_key or '').strip()
    if is_custom_item_key(custom):
        return custom
    hid=int(customer_product_id or 0)
    if hid:
        return 'h:'+str(hid)
    pid=int(product_id or 0)
    if pid:
        return 'p:'+str(pid)
    return 'unknown'


def _attach_product_display_maps(desk, data, customer_ids):
    """顧客別の共通表示名と、WEB依頼契約の代表表示名フォールバックを載せる。"""
    import product_display as customer_product_display
    customer_product_display.schema(desk)
    ids=[]
    for item in customer_ids or []:
        if isinstance(item, dict):
            ids.append(int(item['id']))
        else:
            ids.append(int(item))
    nested=customer_product_display.read_nested(desk, ids)
    data['customerProductDisplay']=nested
    fallback={}
    def remember(cid, hid, name):
        name=str(name or '').strip()
        if not cid or not hid or not name:
            return
        bucket=fallback.setdefault(str(int(cid)), {})
        key=str(int(hid))
        if key not in bucket:
            bucket[key]=name
    for customer in data.get('customers') or []:
        cid=customer.get('id')
        try:
            import web_requests
            cfg=web_requests.read_config(desk, cid)['draft']
        except Exception:
            cfg={}
        for dep in (cfg or {}).get('departments') or []:
            for contract in dep.get('contracts') or []:
                for uniform in contract.get('uniforms') or []:
                    remember(cid, uniform.get('customer_product_id'), uniform.get('display_name'))
    for entry in data.get('common_contracts') or []:
        cid=entry.get('customer_id')
        if not cid:
            ref=str(entry.get('ref') or '')
            cid=int(ref.split(':', 1)[0]) if ref.split(':', 1)[0].isdigit() else None
        for uniform in ((entry.get('contract') or {}).get('uniforms') or []):
            remember(cid, uniform.get('customer_product_id'), uniform.get('display_name'))
    for preset in data.get('presets') or []:
        cid=preset.get('customer_id')
        for line in preset.get('lines') or []:
            remember(cid, line.get('customer_product_id'), line.get('display_name'))
    data['customerProductDisplayFallback']=fallback
    return data


def _map_lookup(maps, customer_id, customer_product_id):
    import product_display as customer_product_display
    return customer_product_display.lookup(maps, customer_id, customer_product_id)


def roster_product_name(data, product_id, custom_item_name, customer_product_id=None, customer_id=None):
    """着用者一覧の商品名。共通表示名→契約別表示名→WEB表示名→在庫商品名→カスタム品目名。"""
    pid=int(product_id or 0)
    hid=int(customer_product_id or 0)
    cid=customer_id
    if cid in (None, '') and hid:
        handle=next((h for h in (data.get('handles') or []) if h.get('id')==hid), None)
        cid=(handle or {}).get('customer_id')
    shared=_map_lookup(data.get('customerProductDisplay'), cid, hid) if hid else ''
    if shared:
        return shared
    contract=_map_lookup(data.get('customerProductDisplayFallback'), cid, hid) if hid else ''
    if contract:
        return contract
    web=''
    if pid:
        entry=(data.get('productDisplay') or {}).get(str(pid)) or {}
        web=str(entry.get('display_name') or '').strip()
    if web:
        return web
    product=next((p for p in (data.get('products') or []) if p.get('id')==pid), None) if pid else None
    stock=str((product or {}).get('name') or '').strip()
    if stock:
        return stock
    custom=str(custom_item_name or '').strip()
    if custom:
        return custom
    return '商品 #'+(str(pid) if pid else '未確認')


def format_roster_size_cell(sizes):
    items=[item for item in (sizes or []) if item and str(item.get('size') or '').strip()]
    if not items:
        return ''
    if len(items)==1:
        return str(items[0]['size'])
    return ', '.join(str(item['size'])+'('+str(int(item['count']))+')' for item in items)


def roster_product_code(data, product_id, customer_product_id=None):
    """着用者一覧の品番。在庫商品の products.code。カスタム品目は空。"""
    pid=int(product_id or 0)
    hid=int(customer_product_id or 0)
    if not pid and hid:
        handle=next((h for h in (data.get('handles') or []) if h.get('id')==hid), None)
        pid=int((handle or {}).get('product_id') or 0)
    if not pid:
        return ''
    product=next((p for p in (data.get('products') or []) if p.get('id')==pid), None)
    return str((product or {}).get('code') or '').strip()


def roster_inseam_present(value):
    if value is None:
        return False
    if isinstance(value, str) and not value.strip():
        return False
    return value != ''


def pick_roster_inseam_unit(units):
    """使用中バーコードのうち股下があるものの、開始日が新しく貸与IDが大きい個体。"""
    newest=None
    newest_key=None
    for unit in units or []:
        value=unit.get('inseam_cm')
        if not roster_inseam_present(value):
            continue
        key=(str(unit.get('issued_date') or ''), int(unit.get('loan_id') or 0))
        if newest_key is None or key>newest_key:
            newest=unit
            newest_key=key
    return newest


def pick_roster_inseam(units):
    """使用中バーコードのうち股下があるものの、開始日が新しく貸与IDが大きい値。"""
    unit=pick_roster_inseam_unit(units)
    return None if unit is None else unit.get('inseam_cm')


def roster_inseam_product_key(units):
    """選ばれた股下バーコードの商品キー。股下がなければ空。"""
    unit=pick_roster_inseam_unit(units)
    if unit is None:
        return ''
    return _roster_product_key(
        unit.get('customer_product_id'), unit.get('product_id'), unit.get('custom_item_key'),
    )


def _wearer_roster_filters(data, params):
    cid=params.get('customer_id')
    if cid in (None, ''):
        raise ValueError('顧客を選んでください。')
    allowed=[scope(data, int(cid))]
    placeholder=','.join('?' for _ in allowed) or 'NULL'
    where='t.customer_id IN ('+placeholder+')'
    args=list(allowed)
    scope_where,scope_args=where,list(args)
    search=str(params.get('q','')).strip()[:200]
    status=params.get('status','')
    if search:
        columns=['employee_code','name','kana','department','staff_code','notes']
        where+=' AND ('+' OR '.join('instr(lower(t.'+col+'),lower(?))>0' for col in columns)+')'
        args.extend([search]*len(columns))
    if status:
        where+=' AND t.status=?'
        args.append(status)
    where,args=_apply_wearer_site_filter(where,args,params.get('site_id'))
    dept_where,dept_args=scope_where,list(scope_args)
    if status:
        dept_where+=' AND t.status=?'
        dept_args.append(status)
    dept_where,dept_args=_apply_wearer_site_filter(dept_where,dept_args,params.get('site_id'))
    where,args=_apply_wearer_department_filter(where,args,params.get('department'))
    return where,args,scope_where,scope_args,dept_where,dept_args,allowed[0]


def _qty_cleaning_service(service_type):
    return str(service_type or '') in ('CL', 'クリーニングのみ')


def wearer_qty_marks_by_id(c, data, wearer_ids, customer_id=None):
    """契約の貸与枚数と使用中バーコード枚数を商品ごとに比べ、多い／少ないを返す。保存はしない。"""
    ids=[int(x) for x in (wearer_ids or []) if x not in (None, '')]
    result={wid: dict(marks=[], over=False, under=False) for wid in ids}
    if not ids:
        return result
    contracts_by={}
    contract_ids=set()
    in_use_by={}
    wearer_customer={}
    for chunk in _id_chunks(ids):
        placeholders=','.join('?' for _ in chunk)
        for row in c.execute(
            'SELECT w.wearer_id,k.id,k.service_type FROM wearer_contracts w '
            'JOIN contracts k ON k.id=w.contract_id WHERE w.wearer_id IN ('+placeholders+') ORDER BY k.id',
            chunk,
        ):
            contracts_by.setdefault(int(row['wearer_id']), []).append(dict(id=int(row['id']), service_type=row['service_type'] or ''))
            contract_ids.add(int(row['id']))
        for row in c.execute(
            'SELECT l.wearer_id,u.customer_product_id,u.product_id,u.custom_item_key,u.custom_item_name '
            'FROM loans l JOIN units u ON u.id=l.unit_id '
            'WHERE l.wearer_id IN ('+placeholders+') AND l.returned_date IS NULL AND IFNULL(u.unreturned,0)=0',
            chunk,
        ):
            in_use_by.setdefault(int(row['wearer_id']), []).append(dict(row))
        for row in c.execute('SELECT id,customer_id FROM wearers WHERE id IN ('+placeholders+')', chunk):
            wearer_customer[int(row['id'])]=int(row['customer_id'])
    for wearer_id, contracts in contracts_by.items():
        contracts.sort(key=lambda item: int(item['id']))
    lines_by={}
    custom_by={}
    if contract_ids:
        for chunk in _id_chunks(sorted(contract_ids)):
            contract_ph=','.join('?' for _ in chunk)
            for row in c.execute(
                'SELECT contract_id,customer_product_id,product_id,quantity FROM contract_lines WHERE contract_id IN ('+contract_ph+')',
                chunk,
            ):
                lines_by.setdefault(int(row['contract_id']), []).append(dict(row))
            for row in c.execute(
                'SELECT contract_id,item_key,display_name FROM contract_custom_lines WHERE contract_id IN ('+contract_ph+')',
                chunk,
            ):
                custom_by.setdefault(int(row['contract_id']), []).append(dict(row))
    name_cache={}
    def cached_product_name(product_id, custom_item_name, customer_product_id, cid):
        key=(product_id, custom_item_name, customer_product_id, cid)
        found=name_cache.get(key)
        if found is None:
            found=roster_product_name(data, product_id, custom_item_name, customer_product_id, cid)
            name_cache[key]=found
        return found
    for wearer_id in ids:
        cid=customer_id if customer_id not in (None, '') else wearer_customer.get(wearer_id)
        contract_qty={}
        skip_keys=set()
        names={}
        for contract in contracts_by.get(wearer_id, []):
            cleaning=_qty_cleaning_service(contract.get('service_type'))
            for line in lines_by.get(contract['id'], []):
                key=_roster_product_key(line.get('customer_product_id'), line.get('product_id'), '')
                names.setdefault(key, cached_product_name(
                    line.get('product_id'), '', line.get('customer_product_id'), cid,
                ))
                if cleaning:
                    skip_keys.add(key)
                    continue
                qty=line.get('quantity')
                if qty in (None, ''):
                    skip_keys.add(key)
                    continue
                contract_qty[key]=contract_qty.get(key, 0)+int(qty)
            for item in custom_by.get(contract['id'], []):
                key=str(item.get('item_key') or '').strip()
                if not key:
                    continue
                names.setdefault(key, item.get('display_name') or key)
                skip_keys.add(key)
        possessed={}
        for unit in in_use_by.get(wearer_id, []):
            key=_roster_product_key(unit.get('customer_product_id'), unit.get('product_id'), unit.get('custom_item_key'))
            possessed[key]=possessed.get(key, 0)+1
            names.setdefault(key, cached_product_name(
                unit.get('product_id'), unit.get('custom_item_name'),
                unit.get('customer_product_id'), cid,
            ))
            if is_custom_item_key(unit.get('custom_item_key') or ''):
                skip_keys.add(key)
        marks=[]
        keys=set(contract_qty)|set(possessed)
        for key in sorted(keys):
            held=possessed.get(key, 0)
            if key in contract_qty:
                expected=contract_qty[key]
                if held>expected:
                    marks.append(dict(key=key, name=names.get(key) or key, mark='over', contracted=expected, possessed=held))
                elif held<expected:
                    marks.append(dict(key=key, name=names.get(key) or key, mark='under', contracted=expected, possessed=held))
                continue
            if key in skip_keys:
                continue
            if held>0:
                marks.append(dict(key=key, name=names.get(key) or key, mark='over', contracted=0, possessed=held))
        result[wearer_id]=dict(
            marks=marks,
            over=any(item['mark']=='over' for item in marks),
            under=any(item['mark']=='under' for item in marks),
        )
    return result


def attach_wearer_qty_marks(c, data, rows, customer_id=None):
    ids=[row.get('id') for row in rows or [] if row.get('id') not in (None, '')]
    payload=wearer_qty_marks_by_id(c, data, ids, customer_id=customer_id)
    for row in rows or []:
        info=payload.get(int(row['id'])) if row.get('id') not in (None, '') else None
        info=info or dict(marks=[], over=False, under=False)
        row['qty_marks']=info['marks']
        row['qty_over']=bool(info['over'])
        row['qty_under']=bool(info['under'])
    return rows


def wearer_roster(path, data, params):
    """着用者一覧（サイズ表形式）。絞り込みは list_records('wearers') と同じ条件。"""
    apply_due_wearer_leaves(path)
    apply_due_transfers(path)
    where,args,scope_where,scope_args,dept_where,dept_args,customer_id=_wearer_roster_filters(data, params)
    with connection(path) as c:
        wearers=[dict(r) for r in c.execute(
            'SELECT t.* FROM wearers t WHERE '+where,
            args,
        )]
        _fill_missing_kana_readings(c, wearers)
        if _roster_department_is_all(params.get('department')):
            wearers=sort_wearers_by_overview_department(
                wearers,
                overview_department_names(data, customer_id, params.get('site_id')),
            )
        else:
            wearers=sort_wearers(wearers)
        ids=[row['id'] for row in wearers]
        contracts_by={}
        in_use_by={}
        unreturned_by={}
        transfer_scheduled_by={}
        if ids:
            for chunk in _id_chunks(ids):
                placeholders=','.join('?' for _ in chunk)
                for row in c.execute(
                    'SELECT w.wearer_id,k.id,k.name,k.service_type FROM wearer_contracts w '
                    'JOIN contracts k ON k.id=w.contract_id WHERE w.wearer_id IN ('+placeholders+') ORDER BY k.id',
                    chunk,
                ):
                    contracts_by.setdefault(row['wearer_id'], []).append(dict(id=row['id'], name=row['name'], service_type=row['service_type']))
                for row in c.execute(
                    'SELECT l.id AS loan_id,l.issued_date,l.wearer_id,u.customer_product_id,u.product_id,u.size,'
                    'u.custom_item_key,u.custom_item_name,u.inseam_cm '
                    'FROM loans l JOIN units u ON u.id=l.unit_id '
                    'WHERE l.wearer_id IN ('+placeholders+') AND l.returned_date IS NULL AND IFNULL(u.unreturned,0)=0',
                    chunk,
                ):
                    in_use_by.setdefault(row['wearer_id'], []).append(dict(row))
                for row in c.execute(
                    'SELECT l.wearer_id, count(*) AS n FROM loans l JOIN units u ON u.id=l.unit_id '
                    'WHERE l.wearer_id IN ('+placeholders+') AND l.returned_date IS NULL AND IFNULL(u.unreturned,0)=1 '
                    'GROUP BY l.wearer_id',
                    chunk,
                ):
                    unreturned_by[row['wearer_id']]=int(row['n'])
                if _wearer_transfers_ready(c):
                    for row in c.execute(
                        "SELECT wearer_id,transfer_date FROM wearer_transfers "
                        "WHERE wearer_id IN ("+placeholders+") AND status='scheduled'",
                        chunk,
                    ):
                        transfer_scheduled_by[row['wearer_id']]=row['transfer_date'] or ''
            for wearer_id, contracts in contracts_by.items():
                contracts.sort(key=lambda item: int(item['id']))
        product_order=[]
        product_seen=set()
        rows=[]
        name_cache={}
        code_cache={}
        for wearer in wearers:
            grouped={}
            in_use_units=in_use_by.get(wearer['id'], [])
            for unit in in_use_units:
                key=_roster_product_key(unit.get('customer_product_id'), unit.get('product_id'), unit.get('custom_item_key'))
                name_key=(unit.get('product_id'), unit.get('custom_item_name'), unit.get('customer_product_id'), wearer.get('customer_id'))
                name=name_cache.get(name_key)
                if name is None:
                    name=roster_product_name(
                        data, unit.get('product_id'), unit.get('custom_item_name'),
                        unit.get('customer_product_id'), wearer.get('customer_id'),
                    )
                    name_cache[name_key]=name
                code_key=(unit.get('product_id'), unit.get('customer_product_id'))
                code=code_cache.get(code_key)
                if code is None:
                    code=roster_product_code(data, unit.get('product_id'), unit.get('customer_product_id'))
                    code_cache[code_key]=code
                bucket=grouped.setdefault(key, dict(key=key, name=name, code=code, sizes={}, count=0))
                size=str(unit.get('size') or '').strip() or '（未設定）'
                bucket['sizes'][size]=bucket['sizes'].get(size, 0)+1
                bucket['count']+=1
                if key not in product_seen:
                    product_seen.add(key)
                    product_order.append(dict(key=key, name=name, code=code))
            items=[]
            for key, bucket in grouped.items():
                sizes=[dict(size=size, count=count) for size, count in sorted(bucket['sizes'].items(), key=lambda item: item[0])]
                items.append(dict(
                    key=key, name=bucket['name'], code=bucket.get('code') or '',
                    sizes=sizes, count=bucket['count'], size_label=format_roster_size_cell(sizes),
                ))
            items.sort(key=lambda item: (item['name'], item['key']))
            rows.append(dict(
                id=wearer['id'],
                customer_id=wearer['customer_id'],
                staff_code=wearer.get('staff_code') or '',
                employee_code=wearer.get('employee_code') or '',
                name=wearer.get('name') or '',
                kana=wearer.get('kana') or '',
                sort_reading=wearer_name_sort_reading(wearer),
                status=wearer.get('status') or '',
                site_id=wearer.get('site_id'),
                department=wearer.get('department') or '',
                notes=wearer.get('notes') or '',
                contracts=contracts_by.get(wearer['id'], []),
                unreturned_count=unreturned_by.get(wearer['id'], 0),
                leave_scheduled_date=wearer.get('leave_scheduled_date') or '',
                transfer_scheduled_date=transfer_scheduled_by.get(wearer['id'], ''),
                retired_in_use=bool((wearer.get('status') or '')=='退職' and in_use_units),
                inseam_cm=pick_roster_inseam(in_use_units),
                inseam_product_key=roster_inseam_product_key(in_use_units),
                items=items,
                version=wearer.get('version'),
            ))
        attach_wearer_qty_marks(c, data, rows, customer_id=customer_id)
        product_order.sort(key=lambda item: (item['name'], item['key']))
        departments,unassigned=wearer_department_candidates(
            c, dept_where, dept_args,
            data=data,
            customer_id=customer_id,
            site_id=params.get('site_id'),
        )
        customer=next((x for x in (data.get('customers') or []) if x.get('id')==customer_id), None)
        return dict(
            rows=rows,
            total=len(rows),
            products=product_order,
            departments=departments,
            department_unassigned_count=unassigned,
            site_counts=wearer_site_counts(c, scope_where, scope_args),
            customer_id=customer_id,
            customer_name=(customer or {}).get('name') or '',
        )


def _roster_site_label(data, site_id):
    if site_id in (None, ''):
        return ''
    if str(site_id)=='__unassigned__':
        return '拠点未設定'
    site=next((s for s in (data.get('sites') or []) if str(s.get('id'))==str(site_id)), None)
    return (site or {}).get('name') or str(site_id)


def _roster_department_label(department):
    if department in (None, '', 'all'):
        return ''
    if str(department)=='__empty__':
        return '未設定'
    return str(department).strip()


def _roster_include_fees(params):
    return str((params or {}).get('include_fees') or '').strip()=='1'


def _roster_fee_cells_by_wearer(path, customer_id, rows):
    from rental_management.rental_fees import (
        LEASE_SERVICE_TYPE,
        RENTAL_SERVICE_TYPE,
        load_customer_monthly_fee_maps,
        roster_monthly_fee_cell,
    )
    contract_fee_map,wearer_fee_map=load_customer_monthly_fee_maps(path, customer_id)
    result={}
    for row in rows or []:
        wearer_id=int(row['id'])
        wearer_fee=None if wearer_fee_map is None else wearer_fee_map.get(wearer_id)
        result[wearer_id]=(
            roster_monthly_fee_cell(
                row.get('contracts'), RENTAL_SERVICE_TYPE, contract_fee_map, wearer_fee, use_wearer_fee=True,
            ),
            roster_monthly_fee_cell(
                row.get('contracts'), LEASE_SERVICE_TYPE, contract_fee_map, use_wearer_fee=False,
            ),
        )
    return result


_XLSX_COL_WIDTH_MAX=80
_XLSX_COL_WIDTH_PAD=2
_XLSX_COL_WIDTH_MIN=4


def _xlsx_display_width(text):
    """Excel列幅向け。全角(F/W/A)は2、半角は1。"""
    return sum(2 if unicodedata.east_asian_width(ch) in 'FWA' else 1 for ch in str(text or ''))


def _xlsx_cell_text(cell):
    """セルの表示文字列。数値は表示形式（#,##0 など）を反映する。"""
    val=cell.value
    if val is None:
        return ''
    if type(val) is bool:
        return str(val)
    if type(val) in (int, float):
        fmt=str(getattr(cell, 'number_format', None) or 'General')
        if '#,##0' in fmt:
            if type(val) is float and not float(val).is_integer():
                return format(val, ',.2f')
            return format(int(val), ',')
        if type(val) is float and float(val).is_integer():
            return str(int(val))
        return str(val)
    return str(val)


def _xlsx_text_lines(text):
    raw=str(text or '').replace('\r\n', '\n').replace('\r', '\n')
    return raw.split('\n') if raw else ['']


def _xlsx_line_display_width(text):
    lines=_xlsx_text_lines(text)
    return max((_xlsx_display_width(line) for line in lines), default=0)


def _xlsx_merged_coords(ws):
    coords=set()
    ranges=[]
    for rng in ws.merged_cells.ranges:
        ranges.append(rng)
        for row in range(rng.min_row, rng.max_row+1):
            for col in range(rng.min_col, rng.max_col+1):
                coords.add((row, col))
    return coords, ranges


def _xlsx_merge_for_cell(ranges, row, col):
    for rng in ranges:
        if rng.min_row<=row<=rng.max_row and rng.min_col<=col<=rng.max_col:
            return rng
    return None


def _xlsx_font_size(cell, default=10):
    size=getattr(getattr(cell, 'font', None), 'size', None)
    try:
        size=float(size)
    except (TypeError, ValueError):
        size=0
    return size if size>0 else float(default)


def _xlsx_line_height(font_size):
    """フォントサイズに合わせた1行分の高さ（ポイント）。"""
    return round(float(font_size)*1.5+3, 1)


def _xlsx_wrap_line_count(text, usable_width):
    usable=max(1.0, float(usable_width or 1))
    total=0
    for line in _xlsx_text_lines(text):
        width=_xlsx_display_width(line)
        total+=max(1, math.ceil(width/usable) if width else 1)
    return max(1, total)


def _xlsx_enable_wrap(cell):
    from openpyxl.styles import Alignment
    align=cell.alignment
    cell.alignment=Alignment(
        horizontal=align.horizontal,
        vertical=align.vertical or 'center',
        wrap_text=True,
        shrink_to_fit=align.shrink_to_fit,
        indent=align.indent,
        textRotation=align.textRotation,
    )


def fit_wearer_roster_xlsx(ws, ncols):
    """書き込んだ値から列幅と行の高さを合わせる。結合セルは列幅計算から除外する。"""
    from openpyxl.utils import get_column_letter

    merged, ranges=_xlsx_merged_coords(ws)
    widths={}
    max_row=max(1, ws.max_row or 1)
    ncols=max(1, int(ncols or 1))
    for ci in range(1, ncols+1):
        max_w=0
        letter=get_column_letter(ci)
        for ri in range(1, max_row+1):
            if (ri, ci) in merged:
                continue
            text=_xlsx_cell_text(ws.cell(ri, ci))
            if not text:
                continue
            max_w=max(max_w, _xlsx_line_display_width(text))
        width=min(_XLSX_COL_WIDTH_MAX, max(_XLSX_COL_WIDTH_MIN, max_w+_XLSX_COL_WIDTH_PAD))
        ws.column_dimensions[letter].width=width
        widths[ci]=width

    for ri in range(1, max_row+1):
        max_lines=1
        font_size=10
        for ci in range(1, ncols+1):
            cell=ws.cell(ri, ci)
            text=_xlsx_cell_text(cell)
            font_size=max(font_size, _xlsx_font_size(cell, font_size))
            if not text:
                continue
            rng=_xlsx_merge_for_cell(ranges, ri, ci)
            if rng and (ri, ci)!=(rng.min_row, rng.min_col):
                continue
            if rng:
                usable=sum(widths.get(c, _XLSX_COL_WIDTH_MIN) for c in range(rng.min_col, rng.max_col+1))
            else:
                usable=widths.get(ci, _XLSX_COL_WIDTH_MIN)
            line_width=_xlsx_line_display_width(text)
            has_break=('\n' in text) or ('\r' in text)
            needs_wrap=line_width>usable
            if needs_wrap:
                _xlsx_enable_wrap(cell)
            wrap_on=bool(getattr(cell.alignment, 'wrap_text', False))
            if has_break or needs_wrap or wrap_on:
                max_lines=max(max_lines, _xlsx_wrap_line_count(text, usable if (needs_wrap or wrap_on) else max(usable, line_width)))
        ws.row_dimensions[ri].height=_xlsx_line_height(font_size)*max_lines


def wearer_roster_xlsx(path, data, params):
    """着用者一覧をサイズ表形式の xlsx にする。"""
    import io
    from urllib.parse import quote
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    roster=wearer_roster(path, data, params)
    customer_name=roster.get('customer_name') or '顧客'
    products=roster.get('products') or []
    rows=roster.get('rows') or []
    include_fees=_roster_include_fees(params)
    fee_cells=_roster_fee_cells_by_wearer(path, roster.get('customer_id'), rows) if include_fees else {}

    wb=openpyxl.Workbook()
    ws=wb.active
    ws.title='着用者一覧'

    headers=['社員番号','氏名','フリガナ','在籍状態','利用契約']
    if include_fees:
        headers.extend(['レンタル料金（月額・税抜）','リース料金（月額・税抜）'])
    headers.append('未返却件数')
    for product in products:
        headers.extend([product.get('name') or '', '枚数'])
    ncols=len(headers)

    title_bits=[customer_name]
    site_label=_roster_site_label(data, params.get('site_id'))
    if site_label:
        title_bits.append(site_label)
    dept_label=_roster_department_label(params.get('department'))
    if dept_label:
        title_bits.append(dept_label)
    status=str(params.get('status') or '').strip()
    if status:
        title_bits.append(status)
    title=' / '.join(title_bits)+' 着用者一覧（'+str(len(rows))+'名）'

    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max(1, ncols))
    tcell=ws.cell(1, 1, title)
    tcell.font=Font(name='Yu Gothic', size=13, bold=True, color='184E2C')
    tcell.alignment=Alignment(vertical='center', horizontal='left')

    thin=Side(style='thin', color='888888')
    thick=Side(style='medium', color='1F4F37')
    border=Border(left=thin, right=thin, top=thin, bottom=thin)
    fee_cols=(6, 7) if include_fees else ()
    unreturned_col=8 if include_fees else 6
    prod_start=9 if include_fees else 7
    prod_end=(8 if include_fees else 6)+len(products)*2
    center_cols={1, 4, unreturned_col, *fee_cols}

    def _cell_border(ci):
        if prod_start<=ci<=prod_end:
            is_size=((ci-prod_start)%2==0)
            return Border(
                left=thick if is_size else thin,
                right=thin if is_size else thick,
                top=thin,
                bottom=thin,
            )
        return border

    head_fill=PatternFill('solid', fgColor='1F4F37')
    head_font=Font(name='Yu Gothic', size=10, bold=True, color='FFFFFF')
    zebra_fill=PatternFill('solid', fgColor='F4F8F5')
    body_font=Font(name='Yu Gothic', size=10)
    bold_font=Font(name='Yu Gothic', size=10, bold=True)

    for ci, header in enumerate(headers, start=1):
        cell=ws.cell(2, ci, header)
        cell.font=head_font
        cell.fill=head_fill
        cell.border=_cell_border(ci)
        cell.alignment=Alignment(horizontal='center', vertical='center', wrap_text=True)

    for ri, row in enumerate(rows, start=1):
        rnum=ri+2
        contracts='\n'.join(
            ((k.get('name') or '')+(' / '+k['service_type'] if k.get('service_type') else '')).strip(' /')
            for k in (row.get('contracts') or [])
        ) or '未設定'
        staff=str(row.get('staff_code') or '').strip() or str(row.get('employee_code') or '').strip()
        by_key={item['key']: item for item in (row.get('items') or [])}
        vals=[staff, row.get('name') or '', row.get('kana') or '', row.get('status') or '', contracts]
        if include_fees:
            rental_fee,lease_fee=fee_cells.get(int(row['id']), ('', ''))
            vals.extend([rental_fee, lease_fee])
        vals.append(int(row.get('unreturned_count') or 0))
        for product in products:
            item=by_key.get(product.get('key'))
            if item:
                vals.append(item.get('size_label') or format_roster_size_cell(item.get('sizes')))
                vals.append(int(item.get('count') or 0))
            else:
                vals.extend(['', ''])
        is_zebra=(ri%2==0)
        for ci, val in enumerate(vals, start=1):
            cell=ws.cell(rnum, ci, val)
            cell.border=_cell_border(ci)
            cell.font=bold_font if ci==2 or (prod_start<=ci<=prod_end and val not in ('', None)) else body_font
            if ci in center_cols or prod_start<=ci<=prod_end:
                cell.alignment=Alignment(horizontal='center', vertical='center', wrap_text=True)
            elif ci==5:
                cell.alignment=Alignment(horizontal='left', vertical='center', wrap_text=True)
            else:
                cell.alignment=Alignment(horizontal='left', vertical='center')
            if include_fees and ci in fee_cols and type(val) is int:
                cell.number_format='#,##0'
            if is_zebra:
                cell.fill=zebra_fill

    fit_wearer_roster_xlsx(ws, ncols)

    ws.page_setup.orientation=ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize=ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage=True
    ws.page_setup.fitToWidth=1
    ws.page_setup.fitToHeight=0
    ws.print_title_rows='1:2'

    buf=io.BytesIO()
    wb.save(buf)
    safe_name=''.join(ch for ch in customer_name if ch not in '\\/:*?"<>|')[:60] or '着用者一覧'
    fname=safe_name+('_着用者一覧_料金付き.xlsx' if include_fees else '_着用者一覧.xlsx')
    return (
        200,
        buf.getvalue(),
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        {'Content-Disposition': "attachment; filename*=UTF-8''"+quote(fname)},
    )


RESET_CONFIRM='全消去'
_RESET_DELETE_ORDER=('unit_transfers','loans','unit_legacy','units','wearer_contracts','wearer_legacy','wearers','legacy_idcode_skipped_records','size_sheet_barcode_issue_events','size_sheet_barcode_issues')
_RESET_OPTIONAL_TABLES=frozenset({'unit_transfers','unit_legacy','wearer_legacy','legacy_idcode_skipped_records','size_sheet_barcode_issue_events','size_sheet_barcode_issues'})
_RESET_COUNT_TABLES=('wearers','units','loans')


def _reset_table_exists(c,name):
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone() is not None


def reset_wearers_units(path,body,*,backup_dir,user,view_as=None):
    """着用者・個体・貸与と、それらだけの操作履歴を消す。契約と対応付け記憶は残す。"""
    from rental_management.legacy_import import backup_rental, can_import
    if not can_import(user, view_as):
        raise PermissionError('着用者・個体・貸与の全消去は主管理者だけが行えます。')
    if not isinstance(body,dict) or body.get('confirm')!=RESET_CONFIRM:
        raise ValueError('確認のため「全消去」と入力してください。')
    backup_path=backup_rental(path, backup_dir, prefix='rental-before-reset-wearers-units')
    backup_file=Path(backup_path)
    if not backup_file.is_file():
        raise ValueError('バックアップを作成できなかったため、消去を中止しました。')
    deleted={name:0 for name in _RESET_COUNT_TABLES}
    with connection(path) as c:
        c.execute('BEGIN IMMEDIATE')
        try:
            for name in _RESET_COUNT_TABLES:
                deleted[name]=c.execute('SELECT COUNT(*) FROM '+name).fetchone()[0]
            for name in _RESET_DELETE_ORDER:
                if name in _RESET_OPTIONAL_TABLES and not _reset_table_exists(c,name):
                    continue
                c.execute('DELETE FROM '+name)
            if _reset_table_exists(c,'events'):
                c.execute("DELETE FROM events WHERE entity IN ('wearer','unit','loan')")
            c.commit()
        except Exception:
            c.rollback()
            raise
    return dict(ok=True,deleted=deleted,backup=backup_file.name)


def _contract_names_for_ids(c,contract_ids):
    if not contract_ids:return []
    placeholders=','.join('?' for _ in contract_ids)
    names={int(row['id']):row['name'] for row in c.execute('SELECT id,name FROM contracts WHERE id IN ('+placeholders+')',tuple(contract_ids))}
    return [names.get(int(contract_id),str(contract_id)) for contract_id in contract_ids]


def replace_wearer_contracts(c,wearer_id,contract_ids,now):
    """着用者の利用契約を目標集合へ置き換え、主契約と更新日時を揃える。"""
    c.execute('DELETE FROM wearer_contracts WHERE wearer_id=?',(wearer_id,))
    if contract_ids:
        c.executemany('INSERT INTO wearer_contracts VALUES(?,?)',[(wearer_id,k) for k in contract_ids])
    primary=contract_ids[0] if contract_ids else None
    c.execute('UPDATE wearers SET contract_id=?,version=version+1,updated_at=? WHERE id=?',(primary,now,wearer_id))
