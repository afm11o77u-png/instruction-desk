import ssl
import local_assets
import local_terms
import base64, importlib.util, json, shutil, sqlite3, os, re, sys, tempfile, threading, webbrowser
from pathlib import Path
from contextlib import closing
from datetime import datetime, date, timedelta
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from auth import AuthMixin, schema, _flag, can_open_stock, stock_can_write, stock_shelves_only, STOCK_SHELVES_ONLY_PATHS, has_owner_power, is_primary_owner
import templates
import label_sets
import fixed_label_formats
import picking
import picking_sorter
import picking_merge_queue
import placement
import split_backup
import shipping
import shipment_org
import names
import name_source
import size_sheets
import size_sheet_barcode_issue
import estimates
import display_modes
import user_list_seen
import migration
import kintai
import kintai_crimp
import name_exe
import name_setup
import web_requests
import web_request_entries
import web_request_product_display
import product_display as customer_product_display
import customer_accounts
import customer_portal
import personal_notes
import personal_formats
import rental_management
import cleaning_sort
import subcontractors
import web_request_delivery_flags
import common_contracts
import workspace_config
from requirements import METHODS, check_posting

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get('INSTRUCTION_DATA', str(ROOT / 'data')))
DATA.mkdir(parents=True, exist_ok=True)
DB = DATA / 'instructions.sqlite3'
STOCK_DB = DATA / 'stock.sqlite3'
RENTAL_DB = DATA / 'rental.sqlite3'
CLEANING_SORT_DB = DATA / 'cleaning_sort.sqlite3'
INBOUND_OUTBOUND_DB = DATA / 'inbound_outbound.sqlite3'
VIEW_AS_HTML_INJECT = '<link rel="stylesheet" href="/view-as.css"><script src="/view-as-banner.js"></script>'
REQUEST_WEB_ASSET_VERSION = '20270101_site_staff2'
REQUEST_WEB_VERSIONED_ASSETS = (
    'request-web.css',
    'request-web.js',
    'request-web-rental-status.js',
    'request-organizations.js',
    'web-request-extras.js',
    'collection-days-import.js',
    'customer-directory.js',
    'customer-data.js',
)


def inject_view_as_assets(html_bytes):
    """request-web.html など未編集の HTML に表示確認帯を差し込む。"""
    try:
        text = html_bytes.decode('utf-8')
    except UnicodeDecodeError:
        return html_bytes
    if 'view-as-banner.js' in text:
        return html_bytes
    marker = '</body>'
    idx = text.lower().rfind(marker)
    if idx < 0:
        return html_bytes
    return (text[:idx] + VIEW_AS_HTML_INJECT + text[idx:]).encode('utf-8')


def inject_request_web_asset_versions(html_bytes):
    """未編集の request-web.html 配信時だけ、関連 JS/CSS の ?v= を差し替える。"""
    try:
        text = html_bytes.decode('utf-8')
    except UnicodeDecodeError:
        return html_bytes
    import re
    for name in REQUEST_WEB_VERSIONED_ASSETS:
        version = '20270102_customer_login' if name in ('request-web.css', 'request-web.js', 'request-web-rental-status.js', 'web-request-extras.js', 'request-organizations.js') else REQUEST_WEB_ASSET_VERSION
        text = re.sub(
            rf'(/{re.escape(name)})(?:\?v=[^"\']*)?',
            rf'\1?v={version}',
            text,
        )
    return text.encode('utf-8')


def web_request_body_limit():
    """顧客台帳と商品マスタ（各15MB）を Base64 で2つ送っても収まる上限。"""
    from rental_management import idcode_import as rental_idcode
    return max(45_000_000, rental_idcode.MAX_REQUEST_BYTES)


def _stock_root():
    # Prefer nested stock-desk inside this repo; keep legacy paths as transition fallbacks.
    nested = ROOT / 'stock-desk'
    if (nested / 'server.py').is_file(): return nested
    chosen = os.environ.get('STOCK_HOME')
    if chosen: return Path(chosen)
    sibling = ROOT.parent / 'stock-desk'
    if (sibling / 'server.py').is_file(): return sibling
    other = Path(r'D:\stock-desk')
    if (other / 'server.py').is_file(): return other
    return nested
STOCK_ROOT = _stock_root()
_stockdesk = None
CONFIG = json.loads((ROOT / 'network.json').read_text(encoding='utf-8-sig')) if (ROOT / 'network.json').exists() else {}
PORT = int(os.environ.get('INSTRUCTION_PORT', CONFIG.get('port', 8765)))
BIND_HOST = CONFIG.get('bind', '127.0.0.1')
ALLOWED_HOSTS = {f'127.0.0.1:{PORT}', f'localhost:{PORT}'} | {f'{host}:{PORT}' for host in CONFIG.get('addresses', [])}
SCHEME = 'https' if CONFIG.get('tls') else 'http'
ALLOWED_ORIGINS = {SCHEME + '://' + host for host in ALLOWED_HOSTS}
STATES = ['下書き', '未着手', '作業中', '発送済', '完了']

def connect():
    c = sqlite3.connect(DB, timeout=15)
    c.row_factory = sqlite3.Row
    return c

def _merge_queue_pending():
    with connect() as c:
        return picking_merge_queue.pending(c)

def _merge_queue_mark(ids, file_name):
    with connect() as c:
        picking_merge_queue.mark_merged(c, ids, file_name)

def initialize():
    rental_management.initialize(RENTAL_DB)
    cleaning_sort.initialize(CLEANING_SORT_DB, RENTAL_DB, INBOUND_OUTBOUND_DB)
    with connect() as c:
        c.execute('PRAGMA journal_mode=WAL')
        c.execute('CREATE TABLE IF NOT EXISTS orders (id INTEGER PRIMARY KEY AUTOINCREMENT, version INTEGER NOT NULL, payload TEXT NOT NULL)')
        c.execute('CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL, at TEXT NOT NULL, action TEXT NOT NULL)')
        c.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)')
        schema(c)
        web_requests.schema(c)
        customer_accounts.schema(c)
        personal_notes.initialize(c)
        local_terms.initialize(c)
        personal_formats.initialize(c)
        templates.initialize(c)
        personal_formats.migrate_legacy(c)
        placement.bind(DATA)
        placement.schema(c)
        shipping.schema(c)
        names.bind(DATA)
        names.schema(c)
        name_source.bind(DATA)
        name_source.schema(c)
        size_sheets.schema(c)
        size_sheets.migrate_row_ids(c)
        estimates.schema(c)
        label_sets.initialize(c)
        fixed_label_formats.initialize(c)
        display_modes.initialize(c)
        user_list_seen.initialize(c)
        picking.initialize(c)
        picking.backfill_picking_flags(c)
        picking.backfill_batch_carry(c)
        kintai.bind(DATA)
        kintai.schema(c)
        name_exe.schema(c)
        name_setup.schema(c)
        try:
            import restore_approvals
            restore_approvals.restore_name_approvals_safe(c)
        except Exception:
            pass
        # 再起動で表示確認を解除（ログアウト以外でもセッション内の確認状態を空にする）
        try:
            if 'view_as' in {r['name'] for r in c.execute('PRAGMA table_info(sessions)')}:
                c.execute("UPDATE sessions SET view_as=''")
        except sqlite3.Error:
            pass
        if not c.execute("SELECT 1 FROM settings WHERE key='seeded'").fetchone():
            customers = ['ダミー顧客A', 'ダミー顧客B', 'ダミー顧客C', 'ダミー顧客D']
            for i in range(6):
                d = {'customer':customers[i%4], 'employee':f'サンプル従業員 {i+1}', 'owner':['営業担当 A','営業担当 B','営業担当 C'][i%3], 'received':date.today().isoformat(), 'ship':(date.today()+timedelta(days=i-1)).isoformat(), 'delivery':(date.today()+timedelta(days=i+1)).isoformat(), 'due':(date.today()+timedelta(days=i-1)).isoformat(), 'request':['新規','サイズ交換','追加・補充'][i%3], 'department':'サンプル部署', 'code':'', 'management':'', 'contract':'個人レンタル', 'method':'車両便', 'car':'', 'packing':'ハンガー', 'nameColor':'白', 'barcodeColor':'白', 'notes':'操作確認用の架空データです。', 'status':STATES[[1,2,2,0,3,4][i]], 'sample':True, 'items':[{'name':['スクラブ','白衣','パンツ'][i%3], 'maker':'サンプルメーカー', 'sku':f'DEMO-{i+1:03}', 'size':['M','L','LL'][i%3], 'condition':'新品', 'quantity':2+i%3, 'note':''}]}
                c.execute('INSERT INTO orders(version,payload) VALUES(1,?)', (json.dumps(d,ensure_ascii=False),))
            c.execute("INSERT INTO settings VALUES('seeded','1')")
        if not c.execute("SELECT 1 FROM settings WHERE key='mark_ship_unified'").fetchone():
            for table in ['orders','templates']:
                for row in c.execute(f'SELECT id,payload FROM {table}').fetchall():
                    value=json.loads(row['payload'])
                    if not value.get('markShipDate') and value.get('ship'):
                        value['markShipDate']=value['ship']
                        c.execute(f'UPDATE {table} SET payload=?,version=version+1 WHERE id=?',(json.dumps(value,ensure_ascii=False),row['id']))
                        if table=='orders':
                            changes=json.dumps({'markShipDate':{'before':None,'after':value['markShipDate']}},ensure_ascii=False)
                            c.execute("INSERT INTO history(order_id,at,action,actor,changes) VALUES(?,datetime('now','localtime'),?,?,?)",(row['id'],'発送予定日をマーク出荷日に引き継ぎ','システム更新',changes))
            c.execute("INSERT INTO settings VALUES('mark_ship_unified','1')")
        if not c.execute("SELECT 1 FROM settings WHERE key='author_recorded'").fetchone():
            for row in c.execute('SELECT id,payload FROM orders').fetchall():
                value=json.loads(row['payload'])
                if value.get('authorId'): continue
                hist=c.execute('SELECT actor_id,actor FROM history WHERE order_id=? AND actor_id IS NOT NULL ORDER BY id ASC LIMIT 1',(row['id'],)).fetchone()
                if not hist: continue
                value['authorId']=hist['actor_id']
                value['authorName']=(hist['actor'] or '').split(' (')[0] or '担当未設定'
                c.execute('UPDATE orders SET payload=? WHERE id=?',(json.dumps(value,ensure_ascii=False),row['id']))
            c.execute("INSERT INTO settings VALUES('author_recorded','1')")
        if not c.execute("SELECT 1 FROM settings WHERE key='author_owner_linked'").fetchone():
            owner=c.execute("SELECT id,name FROM users WHERE role='owner'").fetchone()
            if owner:
                for row in c.execute('SELECT id,payload FROM orders').fetchall():
                    value=json.loads(row['payload'])
                    if value.get('authorId') or value.get('sample'): continue
                    value['authorId']=owner['id']; value['authorName']=owner['name']
                    c.execute('UPDATE orders SET payload=? WHERE id=?',(json.dumps(value,ensure_ascii=False),row['id']))
            c.execute("INSERT INTO settings VALUES('author_owner_linked','1')")
    placement.import_sources(connect, DATA)
    shipping.import_sources(connect, DATA)
    names.import_catalog(connect, DATA)
    # 女性見本の花子画像変換は起動時に走らせない（DBロック／起動失敗の再発防止）。
    # E:\ では DESK_RUN_FEMALE_IMAGE_MAINTENANCE=1 で maintain_female_sample_hanako.py を実行。
    with closing(connect()) as shared_connection:
        common_contracts.migrate(shared_connection, RENTAL_DB)

def order_number(row, payload=None):
    payload=json.loads(row['payload']) if payload is None else payload
    if payload.get('status')=='下書き': return ''
    number=str(payload.get('number') or '')
    if re.fullmatch(r'SI-\d{8}-\d{3,4}', number) or re.fullmatch(r'SI-\d{6}', number): return number
    return f"SI-{row['id']:06}"

def next_instruction_number(c, day):
    prefix=f"SI-{day.strftime('%Y%m%d')}-"
    highest=0
    for (payload,) in c.execute('SELECT payload FROM orders'):
        number=str(json.loads(payload).get('number') or '')
        if number.startswith(prefix) and number[len(prefix):].isdigit(): highest=max(highest, int(number[len(prefix):]))
    seq=highest+1
    return f"{prefix}{seq:03d}" if seq<1000 else f"{prefix}{seq}"

def fix_received_and_number(c, payload, previous, row_id):
    today=date.today()
    if previous and previous.get('status')!='下書き':
        payload['received']=previous.get('received') or today.isoformat()
        payload['number']=previous.get('number') or f"SI-{row_id:06}"
        return
    payload['received']=today.isoformat()
    if payload.get('status')=='下書き':
        payload.pop('number', None)
        return
    payload['number']=next_instruction_number(c, today)

def find_order_by_number(c, raw):
    old=re.fullmatch(r'SI-(\d{1,6})', raw)
    if old: return c.execute('SELECT * FROM orders WHERE id=?',(int(old.group(1)),)).fetchone()
    if not re.fullmatch(r'SI-\d{8}-\d{3,4}', raw): return None
    for row in c.execute('SELECT * FROM orders'):
        if str(json.loads(row['payload']).get('number') or '')==raw: return row
    return None

def set_posting_fields(payload, previous, user, now):
    ready = payload.pop('postingReady', False) is True
    for key in ('postedAt', 'postedBy'):
        payload.pop(key, None)
        if key in previous:
            payload[key] = previous[key]
    if payload['status'] == '下書き':
        if ready:
            check_posting(payload)
            payload['postingReady'] = True
        elif previous.get('postingReady') is True:
            # 下書き保存では必須チェックをかけず、既存の投函待ちフラグだけ残す
            payload['postingReady'] = True
    elif previous.get('status', '下書き') == '下書き':
        payload['postedAt'] = now
        payload['postedBy'] = user['name']


def post_ready_orders(c, user, entries, now):
    if not isinstance(entries, list) or not entries:
        raise ValueError('投函する指示書を選んでください。')
    pending = []
    seen = set()
    for entry in entries:
        if not isinstance(entry, dict) or type(entry.get('id')) is not int or type(entry.get('version')) is not int:
            raise ValueError('一覧を更新してから指示書を選び直してください。')
        oid = entry['id']
        if oid in seen:
            raise ValueError('同じ指示書が重複しています。')
        seen.add(oid)
        row = c.execute('SELECT * FROM orders WHERE id=?', (oid,)).fetchone()
        if row is None or not can_access(user, previous := json.loads(row['payload'])):
            return 404, {'error': '投函する指示書が見つかりません。一覧を更新してください。'}
        if row['version'] != entry['version'] or previous.get('status') != '下書き':
            return 409, {'error': '指示書の状態が変わりました。一覧を更新して選び直してください。'}
        payload = dict(previous, status='未着手')
        check_posting(payload)
        set_posting_fields(payload, previous, user, now)
        pending.append((oid, previous, payload))
    result = []
    for oid, previous, payload in pending:
        fix_received_and_number(c, payload, {'status': '下書き'}, oid)
        c.execute('UPDATE orders SET version=version+1,payload=? WHERE id=?',
                  (json.dumps(payload, ensure_ascii=False), oid))
        changes = {'status': {'before': '下書き', 'after': '未着手'},
                   'postingReady': {'before': previous.get('postingReady'), 'after': None}}
        c.execute('INSERT INTO history(order_id,at,action,actor_id,actor,changes) VALUES(?,?,?,?,?,?)',
                  (oid, now, '下書き → 投函', user['id'], f"{user['name']} ({user['login']})",
                   json.dumps(changes, ensure_ascii=False)))
        result.append(record(c.execute('SELECT * FROM orders WHERE id=?', (oid,)).fetchone()))
    return 200, {'orders': result}


def record(row):
    payload=json.loads(row['payload'])
    return dict(payload, id=row['id'], version=row['version'], number=order_number(row, payload))

def tune_flags(handler,d):
    if type(d.get('id')) is not int: return 400, {'error':'指示書を選択してください。'}
    status=d.get('status')
    if status not in STATES: return 400, {'error':'作業状況を選択してください。'}
    if not isinstance(d.get('printed'), bool): return 400, {'error':'印刷済みを指定してください。'}
    now=datetime.now().isoformat(timespec='seconds')
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        current=handler.session_user(c)
        if not current or current['must_change']: return 401, {'error':'ログインし直してください。'}
        if not has_owner_power(current): return 403, {'error':'確認用の変更は主管理者・管理者が行えます。'}
        row=c.execute('SELECT * FROM orders WHERE id=?',(d['id'],)).fetchone()
        if not row: return 404, {'error':'指示書が見つかりません。'}
        if row['version']!=d.get('version'): return 409, {'error':'別の画面で更新されました。一覧を更新してください。'}
        payload=json.loads(row['payload'])
        before_status=payload.get('status')
        before_printed=payload.get('printedAt')
        before_received=payload.get('received')
        payload['status']=status
        if d['printed']:
            if not payload.get('printedAt'):
                payload['printedAt']=now; payload['printedBy']=current['name']
        else:
            payload.pop('printedAt',None); payload.pop('printedBy',None)
        after_printed=payload.get('printedAt')
        changes={}
        if before_status!=status: changes['status']={'before':before_status,'after':status}
        if status=='下書き':
            old_number=str(payload.get('number') or '')
            if old_number:
                payload.pop('number', None)
                changes['number']={'before':old_number,'after':''}
        elif before_status=='下書き':
            payload['received']=date.today().isoformat()
            payload['number']=next_instruction_number(c, date.today())
            if before_received!=payload['received']: changes['received']={'before':before_received,'after':payload['received']}
            changes['number']={'before':'','after':payload['number']}
        if before_printed!=after_printed: changes['printedAt']={'before':before_printed,'after':after_printed}
        if not changes: return 200, record(row)
        c.execute('UPDATE orders SET version=version+1,payload=? WHERE id=?',(json.dumps(payload,ensure_ascii=False),row['id']))
        c.execute('INSERT INTO history(order_id,at,action,actor_id,actor,changes) VALUES(?,?,?,?,?,?)',(row['id'],now,'確認用に変更',current['id'],f"{current['name']} ({current['login']})",json.dumps(changes,ensure_ascii=False)))
        return 200, record(c.execute('SELECT * FROM orders WHERE id=?',(row['id'],)).fetchone())

def _debug_time(value, label):
    if value in (None, ''): return ''
    if not isinstance(value, str): raise ValueError(f'{label}の日時を確認してください。')
    text=value.strip()
    if len(text)==16: text+=':00'
    try: datetime.fromisoformat(text)
    except ValueError: raise ValueError(f'{label}の日時を確認してください。')
    return text

def _debug_worker(value):
    if value in (None, '', 0): return None
    if type(value) is not int: raise ValueError('作業者を確認してください。')
    return value

def _debug_pair(payload, changes, id_key, by_key, at_key, worker_id, at, people, label):
    before_by, before_at=payload.get(by_key) or '', payload.get(at_key) or ''
    if worker_id is None and not at:
        payload.pop(id_key, None); payload.pop(by_key, None); payload.pop(at_key, None)
    else:
        if worker_id is None or not at: raise ValueError(f'{label}は作業者と日時を両方入れるか、両方空にしてください。')
        person=people.get(worker_id)
        if not person: raise ValueError(f'{label}の作業者を選び直してください。')
        payload[id_key]=worker_id; payload[by_key]=person; payload[at_key]=at
    after_by, after_at=payload.get(by_key) or '', payload.get(at_key) or ''
    if before_by!=after_by: changes[by_key]={'before':before_by,'after':after_by}
    if before_at!=after_at: changes[at_key]={'before':before_at,'after':after_at}

def debug_flags(handler,d):
    raw=d.get('items')
    if not isinstance(raw, list) or not raw or len(raw)>40: return 400, {'error':'一度に保存できるのは40件までです。'}
    now=datetime.now().isoformat(timespec='seconds')
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        current=handler.session_user(c)
        if not current or current['must_change']: return 401, {'error':'ログインし直してください。'}
        if not has_owner_power(current): return 403, {'error':'確認用の変更は主管理者・管理者が行えます。'}
        people={r['id']:r['name'] for r in c.execute("SELECT id,name FROM users WHERE active=1 AND role IN ('owner','floor')")}
        updated=[]
        for item in raw:
            if not isinstance(item, dict) or type(item.get('id')) is not int or type(item.get('version')) is not int: return 400, {'error':'指示書を確認してください。'}
            status=item.get('status')
            if status not in STATES: return 400, {'error':'作業状況を選択してください。'}
            if not isinstance(item.get('printed'), bool): return 400, {'error':'印刷済みを指定してください。'}
            method=str(item.get('shipMethod') or '').strip()
            note=str(item.get('shipMethodNote') or '').strip()[:40]
            if method and method not in METHODS: return 400, {'error':'出荷方法を選択してください。'}
            if method=='その他' and not note: return 400, {'error':'出荷方法のその他を入力してください。'}
            if method!='その他': note=''
            row=c.execute('SELECT * FROM orders WHERE id=?',(item['id'],)).fetchone()
            if not row: return 404, {'error':'指示書が見つかりません。'}
            if row['version']!=item['version']: return 409, {'error':'別の画面で更新されました。一覧を更新してください。'}
            payload=json.loads(row['payload'])
            before_status, before_printed, before_received=payload.get('status'), payload.get('printedAt'), payload.get('received')
            changes={}
            payload['status']=status
            if item['printed']:
                if not payload.get('printedAt'):
                    payload['printedAt']=now; payload['printedBy']=current['name']
            else:
                payload.pop('printedAt', None); payload.pop('printedBy', None)
            if before_status!=status: changes['status']={'before':before_status,'after':status}
            if status=='下書き':
                old_number=str(payload.get('number') or '')
                if old_number:
                    payload.pop('number', None)
                    changes['number']={'before':old_number,'after':''}
            elif before_status=='下書き':
                payload['received']=date.today().isoformat()
                payload['number']=next_instruction_number(c, date.today())
                if before_received!=payload['received']: changes['received']={'before':before_received,'after':payload['received']}
                changes['number']={'before':'','after':payload['number']}
            if before_printed!=payload.get('printedAt'): changes['printedAt']={'before':before_printed,'after':payload.get('printedAt')}
            before_how=ship_label(payload.get('shipMethod'), payload.get('shipMethodNote')) if payload.get('shipMethod') else ''
            if method:
                payload['shipMethod']=method; payload['shipMethodNote']=note
            else:
                payload.pop('shipMethod', None); payload.pop('shipMethodNote', None)
            after_how=ship_label(method, note) if method else ''
            if before_how!=after_how: changes['shipMethod']={'before':before_how or '未設定','after':after_how or '未設定'}
            _debug_pair(payload, changes, 'shipWorkerId', 'shipWorker', 'shippedAt', _debug_worker(item.get('shipWorkerId')), _debug_time(item.get('shippedAt'), '発送'), people, '発送')
            _debug_pair(payload, changes, 'barcodeScanById', 'barcodeScanBy', 'barcodeScanAt', _debug_worker(item.get('barcodeScanById')), _debug_time(item.get('barcodeScanAt'), 'バーコード発行'), people, 'バーコード発行')
            if not changes:
                updated.append(record(row)); continue
            c.execute('UPDATE orders SET version=version+1,payload=? WHERE id=?',(json.dumps(payload,ensure_ascii=False),row['id']))
            c.execute('INSERT INTO history(order_id,at,action,actor_id,actor,changes) VALUES(?,?,?,?,?,?)',(row['id'],now,'確認用に変更',current['id'],f"{current['name']} ({current['login']})",json.dumps(changes,ensure_ascii=False)))
            updated.append(record(c.execute('SELECT * FROM orders WHERE id=?',(row['id'],)).fetchone()))
        return 200, {'orders':updated}

def status_flag(handler,d):
    if type(d.get('id')) is not int: return 400, {'error':'指示書を選択してください。'}
    status=d.get('status')
    if status not in STATES: return 400, {'error':'作業状況を選択してください。'}
    now=datetime.now().isoformat(timespec='seconds')
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        current=handler.session_user(c)
        if not current or current['must_change']: return 401, {'error':'ログインし直してください。'}
        if not has_owner_power(current): return 403, {'error':'作業状況の修正は主管理者・管理者が行えます。'}
        row=c.execute('SELECT * FROM orders WHERE id=?',(d['id'],)).fetchone()
        if not row: return 404, {'error':'指示書が見つかりません。'}
        if row['version']!=d.get('version'): return 409, {'error':'別の画面で更新されています。一覧を更新してください。操作は実行していません。'}
        payload=json.loads(row['payload'])
        before=payload.get('status')
        if before==status: return 200, record(row)
        if '下書き' in (before, status):
            return 400, {'error': '下書きの投函は指示書一覧または編集画面から行ってください。'}
        payload['status']=status
        shipped_set=False
        if status=='発送済' and not payload.get('shippedAt'):
            payload['shippedAt']=now
            shipped_set=True
        c.execute('UPDATE orders SET version=version+1,payload=? WHERE id=?',(json.dumps(payload,ensure_ascii=False),row['id']))
        changes={'status':{'before':before,'after':status}}
        if shipped_set:
            changes['shippedAt']={'before':'','after':payload['shippedAt']}
        c.execute('INSERT INTO history(order_id,at,action,actor_id,actor,changes) VALUES(?,?,?,?,?,?)',(row['id'],now,'作業状況を変更',current['id'],f"{current['name']} ({current['login']})",json.dumps(changes,ensure_ascii=False)))
        return 200, record(c.execute('SELECT * FROM orders WHERE id=?',(row['id'],)).fetchone())

def print_flag(handler,d):
    if type(d.get('id')) is not int: return 400, {'error':'指示書を選択してください。'}
    if not isinstance(d.get('printed'), bool): return 400, {'error':'印刷済みを指定してください。'}
    now=datetime.now().isoformat(timespec='seconds')
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        current=handler.session_user(c)
        if not current or current['must_change']: return 401, {'error':'ログインし直してください。'}
        if not has_owner_power(current): return 403, {'error':'印刷の修正は主管理者・管理者が行えます。'}
        row=c.execute('SELECT * FROM orders WHERE id=?',(d['id'],)).fetchone()
        if not row: return 404, {'error':'指示書が見つかりません。'}
        if row['version']!=d.get('version'): return 409, {'error':'別の画面で更新されています。一覧を更新してください。操作は実行していません。'}
        payload=json.loads(row['payload'])
        status_before=payload.get('status')
        before=payload.get('printedAt') or ''
        if d['printed']:
            if not payload.get('printedAt'):
                payload['printedAt']=now; payload['printedBy']=current['name']
        else:
            payload.pop('printedAt',None); payload.pop('printedBy',None)
        payload['status']=status_before
        after=payload.get('printedAt') or ''
        if before==after: return 200, record(row)
        c.execute('UPDATE orders SET version=version+1,payload=? WHERE id=?',(json.dumps(payload,ensure_ascii=False),row['id']))
        action='印刷済' if d['printed'] else '印刷済を外した'
        changes={'printedAt':{'before':before,'after':after}}
        c.execute('INSERT INTO history(order_id,at,action,actor_id,actor,changes) VALUES(?,?,?,?,?,?)',(row['id'],now,action,current['id'],f"{current['name']} ({current['login']})",json.dumps(changes,ensure_ascii=False)))
        return 200, record(c.execute('SELECT * FROM orders WHERE id=?',(row['id'],)).fetchone())

def mark_printed(handler,d):
    raw=d.get('ids')
    if not isinstance(raw,list) or not raw or len(raw)>40: return 400, {'error':'一度に印刷できるのは40件までです。'}
    ids=[]
    for oid in raw:
        if type(oid) is not int or oid in ids: return 400, {'error':'印刷する指示書を確認してください。'}
        ids.append(oid)
    now=datetime.now().isoformat(timespec='seconds')
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        current=handler.session_user(c)
        if not current or current['must_change']: return 401, {'error':'ログインし直してください。'}
        updated=[]
        rows=[]
        for oid in ids:
            row=c.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
            if not row: return 404, {'error':'指示書が見つかりません。'}
            payload=json.loads(row['payload'])
            if not can_access(current,payload): return 404, {'error':'指示書が見つかりません。'}
            rows.append((oid,payload,payload.get('printedAt')))
        for oid,payload,before in rows:
            payload['printedAt']=now; payload['printedBy']=current['name']
            c.execute('UPDATE orders SET version=version+1,payload=? WHERE id=?',(json.dumps(payload,ensure_ascii=False),oid))
            changes={'printedAt':{'before':before,'after':now}}
            c.execute('INSERT INTO history(order_id,at,action,actor_id,actor,changes) VALUES(?,?,?,?,?,?)',(oid,now,'印刷',current['id'],f"{current['name']} ({current['login']})",json.dumps(changes,ensure_ascii=False)))
            updated.append(record(c.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()))
        return 200, {'orders':updated}

def complete_shipped(handler,d):
    raw=d.get('ids')
    if not isinstance(raw,list) or not raw or len(raw)>100: return 400, {'error':'一度に完了にできるのは100件までです。'}
    items=[]
    seen=set()
    for item in raw:
        if not isinstance(item,dict) or type(item.get('id')) is not int or type(item.get('version')) is not int or item['id'] in seen: return 400, {'error':'完了にする指示書を確認してください。'}
        seen.add(item['id']); items.append(item)
    now=datetime.now().isoformat(timespec='seconds')
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        current=handler.session_user(c)
        if not current or current['must_change']: return 401, {'error':'ログインし直してください。'}
        if current['role'] not in ('owner','sales') and not has_owner_power(current): return 403, {'error':'完了への変更は営業と主管理者・管理者が行えます。'}
        updated=[]
        for item in items:
            row=c.execute('SELECT * FROM orders WHERE id=?',(item['id'],)).fetchone()
            if not row: return 404, {'error':'指示書が見つかりません。'}
            if row['version']!=item['version']: return 409, {'error':'別の画面で更新されました。一覧を更新してから、もう一度選んでください。'}
            payload=json.loads(row['payload'])
            if not can_access(current,payload): return 404, {'error':'指示書が見つかりません。'}
            if payload.get('status')!='発送済': return 400, {'error':'発送済の指示書だけを完了にできます。'}
            payload['status']='完了'
            c.execute('UPDATE orders SET version=version+1,payload=? WHERE id=?',(json.dumps(payload,ensure_ascii=False),row['id']))
            changes=json.dumps({'status':{'before':'発送済','after':'完了'}},ensure_ascii=False)
            c.execute('INSERT INTO history(order_id,at,action,actor_id,actor,changes) VALUES(?,?,?,?,?,?)',(row['id'],now,'発送済 → 完了',current['id'],f"{current['name']} ({current['login']})",changes))
            updated.append(record(c.execute('SELECT * FROM orders WHERE id=?',(row['id'],)).fetchone()))
        return 200, {'orders':updated}

def ship_label(method,note):
    method=(method or '').strip(); note=(note or '').strip()
    if method=='その他' and note: return f'その他（{note}）'
    return method or '未設定'

def ship_warning(payload):
    sheet,note=payload.get('method') or '',payload.get('methodNote') or ''
    chosen,chosen_note=payload.get('shipMethod') or '',payload.get('shipMethodNote') or ''
    if not chosen: return ''
    if sheet!=chosen or (sheet=='その他' and (note or '').strip()!=(chosen_note or '').strip()):
        return f'指示書の納品方法は「{ship_label(sheet,note)}」です。出荷方法は「{ship_label(chosen,chosen_note)}」です。'
    return ''

SCAN_STEPS={
    'barcode':('バーコード発行','barcodeScanAt','barcodeScanBy','barcodeScanById'),
    'ship':('発送','shippedAt','shipWorker','shipWorkerId'),
}

def ship_order(handler,d):
    step=str(d.get('step') or 'ship').strip()
    if step not in SCAN_STEPS: return 400, {'error':'読み取る作業を選んでください。'}
    label,at_key,by_key,id_key=SCAN_STEPS[step]
    import unicodedata
    raw=unicodedata.normalize('NFKC', str(d.get('number',''))).strip().upper().replace(' ','')
    raw=re.sub(r'[\u2010-\u2015\u2212\u30fc\uff0d\uff70]', '-', raw)
    raw=raw.strip('*')
    if not (re.fullmatch(r'SI-\d{1,6}', raw) or re.fullmatch(r'SI-\d{8}-\d{3,4}', raw)): return 400, {'error':'指示番号のバーコードを読み取ってください。'}
    method=str(d.get('method') or '').strip()
    note=str(d.get('methodNote') or '').strip()[:40]
    if step=='ship':
        if method not in METHODS: return 400, {'error':'出荷方法を選んでください。'}
        if method=='その他' and not note: return 400, {'error':'その他の内容を入力してください。'}
        if method!='その他': note=''
    else:
        method=''; note=''
    try: worker_id=int(d.get('workerId'))
    except (TypeError,ValueError): return 400, {'error':'作業者を選んでください。'}
    now=datetime.now().isoformat(timespec='seconds')
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        current=handler.session_user(c)
        if not current or current['must_change']: return 401, {'error':'ログインし直してください。'}
        if current['role'] not in ('owner','floor') and not has_owner_power(current): return 403, {'error':'出荷仕分けは現場と主管理者・管理者が使用します。'}
        worker=c.execute("SELECT id,name FROM users WHERE id=? AND active=1 AND role IN ('owner','floor')",(worker_id,)).fetchone()
        if not worker: return 400, {'error':'作業者を選び直してください。'}
        row=find_order_by_number(c, raw)
        if not row: return 404, {'error':'その指示番号の指示書はありません。'}
        payload=json.loads(row['payload'])
        if not can_access(current,payload): return 404, {'error':'その指示番号の指示書はありません。'}
        number=order_number(row, payload)
        status=payload.get('status')
        shown={'number':number,'customer':payload.get('customer') or '','employee':payload.get('employee') or '','status':status,'step':step,'stepLabel':label,'already':True,'worker':payload.get(by_key) or '','scannedAt':payload.get(at_key) or '','shipWorker':payload.get('shipWorker') or '','shipMethod':payload.get('shipMethod') or '','shipMethodNote':payload.get('shipMethodNote') or ''}
        if status=='下書き': return 400, {'error':'下書きは読み取れません。先に投函してください。'}
        if step=='ship' and status=='発送済': return 200, {**shown,'warning':ship_warning(payload),'message':f'{number} はすでに発送済です。'}
        if step=='ship' and status=='完了': return 200, {**shown,'warning':ship_warning(payload),'message':f'{number} は完了済みです。'}
        if step!='ship' and payload.get(at_key): return 200, {**shown,'message':f'{number} の{label}は、すでに記録済みです。'}
        new_status=status
        payload[at_key]=now; payload[by_key]=worker['name']; payload[id_key]=worker['id']
        changes={by_key:{'before':'','after':worker['name']},at_key:{'before':'','after':now}}
        if step=='ship':
            new_status='発送済'
            payload['shipMethod']=method; payload['shipMethodNote']=note
            changes['shipMethod']={'before':'','after':ship_label(method,note)}
        elif status=='未着手':
            new_status='作業中'
        if new_status!=status:
            payload['status']=new_status
            changes['status']={'before':status,'after':new_status}
        c.execute('UPDATE orders SET version=version+1,payload=? WHERE id=?',(json.dumps(payload,ensure_ascii=False),oid))
        action=f'{status} → {new_status}（{label}）' if new_status!=status else f'{label}を記録'
        c.execute('INSERT INTO history(order_id,at,action,actor_id,actor,changes) VALUES(?,?,?,?,?,?)',(oid,now,action,current['id'],f"{current['name']} ({current['login']})",json.dumps(changes,ensure_ascii=False)))
        return 200, {**shown,'status':new_status,'already':False,'worker':worker['name'],'scannedAt':now,'shipWorker':payload.get('shipWorker') or '','shipMethod':payload.get('shipMethod') or '','shipMethodNote':payload.get('shipMethodNote') or '','warning':ship_warning(payload) if step=='ship' else '','message':f'{number} の{label}を記録しました。' if step!='ship' else f'{number} を発送済にしました。'}

FLOOR_PROGRESS=('通常作業','修理待ち','修理中','修理完了')
DUE_KEYS=('floorProgress','repairRequestedDate','repairReadyDate','shipEstimateDate','shipEstimateUnknown','floorNote','floorUpdatedBy','floorUpdatedAt','floorUpdatedById','salesConfirmPending','salesConfirmedAt','salesConfirmedBy','salesConfirmedById','salesConfirmNote','salesConfirmedEstimate','salesConfirmedUnknown','salesConfirmedMark','shortages')
SUPPLY=('未発注','発注済み','一部入荷','入荷済み')

def _due_date(value, label):
    if value in (None,''): return ''
    if not isinstance(value,str): raise ValueError(f'{label}を確認してください。')
    try: date.fromisoformat(value)
    except ValueError: raise ValueError(f'{label}を確認してください。')
    return value

def due_attention(payload):
    if payload.get('shipEstimateUnknown'): return True
    estimate, mark=payload.get('shipEstimateDate') or '', payload.get('markShipDate') or ''
    return bool(estimate and mark and estimate>mark)

def due_confirmed(payload):
    if not payload.get('salesConfirmedAt'): return False
    return (payload.get('salesConfirmedEstimate') or '')==(payload.get('shipEstimateDate') or '') and bool(payload.get('salesConfirmedUnknown'))==bool(payload.get('shipEstimateUnknown')) and (payload.get('salesConfirmedMark') or '')==(payload.get('markShipDate') or '')

def keep_due(payload, previous):
    for key in DUE_KEYS:
        if key not in previous: payload.pop(key, None)
        elif key=='shortages': payload[key]=json.loads(json.dumps(previous[key]))
        else: payload[key]=previous[key]

def refresh_due_for_mark(payload, previous):
    if (payload.get('markShipDate') or '')==(previous.get('markShipDate') or ''): return
    if due_confirmed(payload):
        payload['salesConfirmPending']=False
        return
    payload['salesConfirmPending']=due_attention(payload)

def floor_pending(payload, previous):
    if due_confirmed(payload): return False
    changed=(payload.get('shipEstimateDate') or '')!=(previous.get('shipEstimateDate') or '') or bool(payload.get('shipEstimateUnknown'))!=bool(previous.get('shipEstimateUnknown'))
    if not changed: return bool(previous.get('salesConfirmPending'))
    if previous.get('salesConfirmedAt'): return True
    if due_attention(payload) or previous.get('salesConfirmPending'): return True
    return False

def _actor(current):
    return f"{current['name']} ({current['login']})"

def _product_key(item):
    return tuple(str((item or {}).get(k) or '').strip() for k in ('name','maker','sku','size','product_id','customer_product_id','color','embroidery'))

def ensure_line_ids(items, avoid=()):
    used=set(avoid); claimed=set()
    for item in items or []:
        if not isinstance(item, dict): continue
        lid=item.get('lineId')
        if isinstance(lid, str) and re.fullmatch(r'L\d+', lid) and lid not in used and lid not in claimed:
            claimed.add(lid)
        else:
            item.pop('lineId', None)
    used |= claimed; n=1
    for item in items or []:
        if not isinstance(item, dict) or item.get('lineId'): continue
        while f'L{n}' in used: n+=1
        item['lineId']=f'L{n}'; used.add(item['lineId'])

def reattach_line_ids(new_items, old_items):
    old=[it for it in (old_items or []) if isinstance(it, dict) and isinstance(it.get('lineId'), str)]
    old_by={it['lineId']:it for it in old}
    used=set()
    for item in new_items or []:
        if not isinstance(item, dict): continue
        sent=item.get('lineId')
        if isinstance(sent, str) and sent in old_by and sent not in used and _product_key(old_by[sent])==_product_key(item):
            used.add(sent)
        else:
            item.pop('lineId', None)
    for item in new_items or []:
        if not isinstance(item, dict) or item.get('lineId'): continue
        for old_item in old:
            if old_item['lineId'] in used: continue
            if _product_key(old_item)==_product_key(item):
                item['lineId']=old_item['lineId']; used.add(old_item['lineId']); break
    ensure_line_ids(new_items, {it['lineId'] for it in old if it['lineId'] not in used})

def reconcile_shortages(payload):
    items={it.get('lineId'):it for it in (payload.get('items') or []) if isinstance(it, dict)}
    rows=payload.get('shortages')
    if not isinstance(rows, list):
        payload.pop('shortages', None); return
    kept=[]
    for row in rows:
        if not isinstance(row, dict): continue
        item=items.get(row.get('lineId'))
        if not item: row['link']='missing'
        elif _product_key(item)!=_product_key(row): row['link']='changed'
        else: row['link']='ok'
        kept.append(row)
    if kept: payload['shortages']=kept
    else: payload.pop('shortages', None)

def shortage_text(rows):
    if not rows: return 'なし'
    bits=[]
    for s in rows:
        if not isinstance(s, dict): continue
        label=' '.join(x for x in (str(s.get('name') or ''), str(s.get('sku') or ''), str(s.get('size') or '')) if x).strip()
        maker='未定' if s.get('makerShipUnknown') else (s.get('makerShipDate') or '未入力')
        arrival='未定' if s.get('arrivalUnknown') else (s.get('arrivalDate') or '未入力')
        link={'missing':'（明細から外れています）','changed':'（明細の商品が変わっています）'}.get(s.get('link'),'')
        bits.append(f"{label} {s.get('qty')}枚 {s.get('supply')} 発注{s.get('orderedDate') or '未入力'} メーカー{maker} 入荷{arrival}{link}")
    return ' / '.join(bits) or 'なし'

def _next_shortage_id(previous, built):
    used={r.get('id') for r in list(previous)+built if isinstance(r, dict)}
    n=1
    while f'S{n}' in used: n+=1
    return f'S{n}'

def parse_shortages(raw, items, previous_rows):
    # Shortage-only saves may send just lineId/qty (and optional id); supply/dates default or inherit.
    if raw is None: raw=[]
    if not isinstance(raw, list) or len(raw)>40: raise ValueError('不足商品が多すぎます。')
    previous=[r for r in (previous_rows or []) if isinstance(r, dict)]
    by_id={r.get('id'):r for r in previous if isinstance(r.get('id'), str)}
    by_line={r.get('lineId'):r for r in previous if isinstance(r.get('lineId'), str)}
    items_by={it.get('lineId'):it for it in items if isinstance(it, dict)}
    seen=set(); out=[]
    for raw_row in raw:
        if not isinstance(raw_row, dict): raise ValueError('不足商品を確認してください。')
        sid=raw_row.get('id')
        prev=by_id.get(sid) if isinstance(sid, str) else None
        if prev:
            line_id=prev.get('lineId')
            snap={k:str(prev.get(k) or '') for k in ('name','maker','sku','size')}
        else:
            line_id=raw_row.get('lineId')
            if not prev and isinstance(line_id, str): prev=by_line.get(line_id)
            item=items_by.get(line_id)
            if not isinstance(item, dict): raise ValueError('不足の対象商品を、商品明細から選び直してください。')
            snap={k:str(item.get(k) or '').strip() for k in ('name','maker','sku','size')}
            if not snap['name']: raise ValueError('商品名のない明細は不足登録できません。')
        if not line_id or line_id in seen: raise ValueError('同じ商品の不足は1件にまとめてください。')
        seen.add(line_id)
        qty=raw_row.get('qty')
        if type(qty) is not int or qty<1 or qty>99999: raise ValueError('不足数量は1以上の整数で入力してください。')
        item=items_by.get(line_id)
        if isinstance(item, dict):
            ship=item.get('quantity')
            if type(ship) is not int:
                try: ship=int(ship)
                except (TypeError, ValueError): ship=0
            if qty>ship: raise ValueError('不足枚数は出荷枚数を超えられません。')
        supply=raw_row.get('supply')
        if supply not in SUPPLY:
            supply=prev.get('supply') if prev and prev.get('supply') in SUPPLY else '未発注'
        if isinstance(raw_row.get('makerShipUnknown'), bool):
            maker_unknown=raw_row['makerShipUnknown']
        elif prev is not None:
            maker_unknown=bool(prev.get('makerShipUnknown'))
        else:
            maker_unknown=False
        if isinstance(raw_row.get('arrivalUnknown'), bool):
            arrival_unknown=raw_row['arrivalUnknown']
        elif prev is not None:
            arrival_unknown=bool(prev.get('arrivalUnknown'))
        else:
            arrival_unknown=False
        if 'orderedDate' in raw_row:
            ordered=_due_date(raw_row.get('orderedDate'),'発注日')
        else:
            ordered=(prev.get('orderedDate') or '') if prev else ''
            if ordered: ordered=_due_date(ordered,'発注日')
        if 'makerShipDate' in raw_row or 'makerShipUnknown' in raw_row:
            maker=_due_date(raw_row.get('makerShipDate'),'メーカー出荷予定日')
        else:
            maker=(prev.get('makerShipDate') or '') if prev else ''
            if maker: maker=_due_date(maker,'メーカー出荷予定日')
        if 'arrivalDate' in raw_row or 'arrivalUnknown' in raw_row:
            arrival=_due_date(raw_row.get('arrivalDate'),'入荷予定日')
        else:
            arrival=(prev.get('arrivalDate') or '') if prev else ''
            if arrival: arrival=_due_date(arrival,'入荷予定日')
        if maker_unknown: maker=''
        if arrival_unknown: arrival=''
        if 'note' in raw_row:
            note=raw_row.get('note') if isinstance(raw_row.get('note'), str) else ''
        else:
            note=prev.get('note') if prev and isinstance(prev.get('note'), str) else ''
        note=note.strip()[:300]
        row={'id':(prev.get('id') if prev and isinstance(prev.get('id'), str) else None) or _next_shortage_id(previous, out),'lineId':line_id,**snap,'qty':qty,'supply':supply,'makerShipUnknown':maker_unknown,'arrivalUnknown':arrival_unknown}
        if ordered: row['orderedDate']=ordered
        if maker: row['makerShipDate']=maker
        if arrival: row['arrivalDate']=arrival
        if note: row['note']=note
        out.append(row)
    return out

def supply_dates_changed(before, after):
    def key(rows):
        return sorted((r.get('id'), r.get('makerShipDate') or '', bool(r.get('makerShipUnknown')), r.get('arrivalDate') or '', bool(r.get('arrivalUnknown'))) for r in (rows or []) if isinstance(r, dict))
    return key(before)!=key(after)

def floor_progress(handler,d):
    if type(d.get('id')) is not int or type(d.get('version')) is not int: return 400, {'error':'指示書を選択してください。'}
    progress=d.get('floorProgress')
    if progress not in FLOOR_PROGRESS: return 400, {'error':'現場の状況を選択してください。'}
    try:
        requested=_due_date(d.get('repairRequestedDate'),'修理依頼日')
        ready=_due_date(d.get('repairReadyDate'),'仕上がり予定日')
        estimate=_due_date(d.get('shipEstimateDate'),'出荷見込日')
    except ValueError as e: return 400, {'error':str(e)}
    if not isinstance(d.get('shipEstimateUnknown'), bool): return 400, {'error':'出荷見込み未定の指定を確認してください。'}
    unknown=d['shipEstimateUnknown']
    if unknown: estimate=''
    note=d.get('floorNote') if isinstance(d.get('floorNote'), str) else ''
    note=note.strip()[:500]
    now=datetime.now().isoformat(timespec='seconds')
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        current=handler.session_user(c)
        if not current or current['must_change']: return 401, {'error':'ログインし直してください。'}
        if current['role'] not in ('owner','floor') and not has_owner_power(current): return 403, {'error':'現場進捗の登録は現場と主管理者・管理者が行えます。'}
        row=c.execute('SELECT * FROM orders WHERE id=?',(d['id'],)).fetchone()
        if not row: return 404, {'error':'指示書が見つかりません。'}
        if row['version']!=d['version']: return 409, {'error':'別の画面で更新されました。入力内容は残しています。一覧を更新してから、もう一度保存してください。'}
        payload=json.loads(row['payload'])
        if not can_access(current,payload): return 404, {'error':'指示書が見つかりません。'}
        if payload.get('status')=='下書き': return 400, {'error':'下書きには現場進捗を登録できません。先に投函してください。'}
        previous=dict(payload)
        items=payload.get('items') if isinstance(payload.get('items'), list) else []
        ensure_line_ids(items)
        payload['items']=items
        # shortages 省略時は既存を維持（修理遅延の簡易登録など）
        if 'shortages' in d:
            try: shortages=parse_shortages(d.get('shortages'), items, previous.get('shortages'))
            except ValueError as e: return 400, {'error':str(e)}
            if shortages: payload['shortages']=shortages
            else: payload.pop('shortages', None)
        reconcile_shortages(payload)
        payload['floorProgress']=progress
        if requested: payload['repairRequestedDate']=requested
        else: payload.pop('repairRequestedDate', None)
        if ready: payload['repairReadyDate']=ready
        else: payload.pop('repairReadyDate', None)
        if estimate: payload['shipEstimateDate']=estimate
        else: payload.pop('shipEstimateDate', None)
        payload['shipEstimateUnknown']=unknown
        if note: payload['floorNote']=note
        else: payload.pop('floorNote', None)
        payload['floorUpdatedById']=current['id']
        payload['floorUpdatedBy']=current['name']
        payload['floorUpdatedAt']=now
        payload['salesConfirmPending']=floor_pending(payload, previous)
        changes={k:{'before':previous.get(k),'after':payload.get(k)} for k in ('floorProgress','repairRequestedDate','repairReadyDate','shipEstimateDate','shipEstimateUnknown','floorNote','salesConfirmPending') if previous.get(k)!=payload.get(k)}
        if previous.get('shortages')!=payload.get('shortages'): changes['shortages']={'before':shortage_text(previous.get('shortages')),'after':shortage_text(payload.get('shortages'))}
        if not changes: return 200, record(row)
        c.execute('UPDATE orders SET version=version+1,payload=? WHERE id=?',(json.dumps(payload,ensure_ascii=False),row['id']))
        c.execute('INSERT INTO history(order_id,at,action,actor_id,actor,changes) VALUES(?,?,?,?,?,?)',(row['id'],now,'現場進捗を更新',current['id'],_actor(current),json.dumps(changes,ensure_ascii=False)))
        return 200, record(c.execute('SELECT * FROM orders WHERE id=?',(row['id'],)).fetchone())

def due_confirm(handler,d):
    # Confirm-only: shipEstimateDate / floor progress fields are ignored even if sent.
    if type(d.get('id')) is not int or type(d.get('version')) is not int: return 400, {'error':'指示書を選択してください。'}
    memo=d.get('salesConfirmNote') if isinstance(d.get('salesConfirmNote'), str) else ''
    memo=memo.strip()[:500]
    now=datetime.now().isoformat(timespec='seconds')
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        current=handler.session_user(c)
        if not current or current['must_change']: return 401, {'error':'ログインし直してください。'}
        if current['role'] not in ('owner','sales') and not has_owner_power(current): return 403, {'error':'納期の確認は営業と主管理者・管理者が行えます。'}
        row=c.execute('SELECT * FROM orders WHERE id=?',(d['id'],)).fetchone()
        if not row: return 404, {'error':'指示書が見つかりません。'}
        if row['version']!=d['version']: return 409, {'error':'別の画面で更新されました。入力内容は残しています。一覧を更新してから、もう一度保存してください。'}
        payload=json.loads(row['payload'])
        if not can_access(current,payload): return 404, {'error':'指示書が見つかりません。'}
        if payload.get('status')=='下書き': return 400, {'error':'下書きの納期は確認できません。'}
        if not payload.get('salesConfirmPending') and not due_attention(payload): return 400, {'error':'今の出荷見込みは、確認が必要な状態ではありません。'}
        if due_confirmed(payload): return 400, {'error':'この納期情報は確認済みです。'}
        previous=dict(payload)
        payload['salesConfirmedAt']=now
        payload['salesConfirmedBy']=current['name']
        payload['salesConfirmedById']=current['id']
        payload['salesConfirmedEstimate']=payload.get('shipEstimateDate') or ''
        payload['salesConfirmedUnknown']=bool(payload.get('shipEstimateUnknown'))
        payload['salesConfirmedMark']=payload.get('markShipDate') or ''
        payload['salesConfirmPending']=False
        if memo: payload['salesConfirmNote']=memo
        else: payload.pop('salesConfirmNote', None)
        changes={k:{'before':previous.get(k),'after':payload.get(k)} for k in ('salesConfirmedAt','salesConfirmedBy','salesConfirmNote','salesConfirmedEstimate','salesConfirmedUnknown','salesConfirmedMark','salesConfirmPending') if previous.get(k)!=payload.get(k)}
        c.execute('UPDATE orders SET version=version+1,payload=? WHERE id=?',(json.dumps(payload,ensure_ascii=False),row['id']))
        c.execute('INSERT INTO history(order_id,at,action,actor_id,actor,changes) VALUES(?,?,?,?,?,?)',(row['id'],now,'納期を確認',current['id'],_actor(current),json.dumps(changes,ensure_ascii=False)))
        return 200, record(c.execute('SELECT * FROM orders WHERE id=?',(row['id'],)).fetchone())

def posted_only_admin(user):
    """旧: 管理者は下書き以外のみ。管理者を主管理者相当にしたため常に False。"""
    return False



def shipped_at_from_history(c, order_id):
    rows=c.execute('SELECT at,changes FROM history WHERE order_id=? ORDER BY id DESC LIMIT 40',(order_id,)).fetchall()
    for hr in rows:
        try: changes=json.loads(hr['changes'] or '{}')
        except Exception: continue
        status=changes.get('status') if isinstance(changes,dict) else None
        if isinstance(status,dict) and status.get('after')=='発送済':
            return hr['at'] or ''
        shipped=changes.get('shippedAt') if isinstance(changes,dict) else None
        if isinstance(shipped,dict) and shipped.get('after'):
            return shipped.get('after') or ''
    return ''

def can_access(user,payload):
    if user['role'] in ('floor2','floor3','warehouse'): return False
    if has_owner_power(user): return True
    if user['role']=='floor': return payload.get('status')!='下書き'
    return user['id'] in (payload.get('authorId'),payload.get('assigneeId'))

def present(row,user,names,c=None):
    item=record(row)
    if not can_access(user,item): return None
    item['authorName']=names.get(item.get('authorId')) or item.get('authorName') or '担当未設定'
    item['assigneeName']=names.get(item.get('assigneeId')) or ''
    if c is not None and item.get('status')=='発送済' and not item.get('shippedAt'):
        at=shipped_at_from_history(c, row['id'])
        if at: item['shippedAt']=at
    return item

def charge_person(c,raw):
    try: uid=int(raw)
    except (TypeError,ValueError): return None
    return c.execute("SELECT id,name FROM users WHERE id=? AND active=1 AND role IN ('owner','sales')",(uid,)).fetchone()

def apply_charge(c,payload,previous,current,creating):
    payload.pop('assigneeName',None)
    if not creating and current['role']=='floor':
        payload['assigneeId']=previous.get('assigneeId'); payload['owner']=previous.get('owner'); return
    raw=payload.get('assigneeId')
    if not creating and raw in (None,''):
        payload['assigneeId']=previous.get('assigneeId'); payload['owner']=previous.get('owner'); return
    person=charge_person(c, raw if raw not in (None,'') else current['id'])
    if not person: raise ValueError('担当者を利用者から選んでください。')
    payload['assigneeId']=person['id']; payload['owner']=person['name']

def validate(d):
    if not isinstance(d,dict): raise ValueError('保存内容を確認してください。')
    if d.get('status') not in STATES: raise ValueError('作業状況が正しくありません。')
    for k in ['received','ship','delivery','due','employmentDate','finishDate','markShipDate']:
        if d.get(k): date.fromisoformat(d[k])
    items=d.get('items',[])
    if not isinstance(items,list) or len(items)>100: raise ValueError('商品明細を確認してください。')
    for x in items:
        if not isinstance(x,dict): raise ValueError('商品明細を確認してください。')
    return {k:v for k,v in d.items() if k not in ['id','version','number','history','pickingRequest','pickingListed','pickingListNumber','pickingListId','pickingManual']}

def stockdesk():
    global _stockdesk
    if _stockdesk: return _stockdesk
    if str(STOCK_ROOT) not in sys.path: sys.path.insert(0, str(STOCK_ROOT))
    spec = importlib.util.spec_from_file_location('stockdesk_server', STOCK_ROOT / 'server.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _stockdesk = mod
    return mod

def _split_audit(actor, action, target):
    try:
        import auth as _auth
        with connect() as c:
            row = c.execute('SELECT id, name, login FROM users WHERE login=? COLLATE NOCASE', (actor.get('login') or '',)).fetchone()
            u = {'id': row[0], 'name': row[1], 'login': row[2]} if row else {'id': None, 'name': actor.get('name') or '', 'login': actor.get('login') or ''}
            _auth.log(c, u, action, target)
    except Exception:
        pass

_stock_prepared = None

def ensure_stock():
    # 在庫DBの準備（スキーマ確認）はプロセスで1回。DBファイルが差し替えられた（移行・復元）ときだけやり直す。
    global _stock_prepared
    try:
        st = STOCK_DB.stat()
        key = (st.st_dev, st.st_ino)
    except OSError:
        key = None
    if key is not None and key == _stock_prepared:
        return
    stockdesk().prepare(STOCK_DB, 'desk')
    import web_request_clear_trade_types as clear_trades
    clear_trades.clear_customer_trade_types(STOCK_DB)
    st = STOCK_DB.stat()
    _stock_prepared = (st.st_dev, st.st_ino)

PICKING_SORT_SHARE_UNAVAILABLE = '共有フォルダに一時的に届きません。少し待ってからもう一度開いてください。'

def load_picking_sort_preview():
    def _once():
        data = picking_sorter.preview_sort()
        with connect() as qc:
            batches = picking_merge_queue.listing(qc)
        data['barcode_pending'] = {'lists': len(batches), 'rows': sum(b['rows'] for b in batches)}
        return data
    return picking_sorter.call_with_retry(_once)

def _picking_sort_failure(exc, generic):
    try:
        picking_sorter.log_sort_failure(exc, DATA / 'startup.log')
    except OSError:
        pass
    if isinstance(exc, ValueError):
        text = str(exc)
        if picking_sorter.sort_error_leaks_path(text):
            return 400, {'error': '入力内容を確認してください。'}
        return 400, {'error': text}
    public = picking_sorter.public_sort_message(exc)
    if public:
        return 500, {'error': public}
    if picking_sorter.is_transient_sort_error(exc):
        return 503, {'error': PICKING_SORT_SHARE_UNAVAILABLE}
    return 500, {'error': generic}

class Handler(AuthMixin, BaseHTTPRequestHandler):
    def end_headers(self):
        cookies=getattr(self,'cookie',None)
        if isinstance(cookies,str): cookies=[cookies]
        for item in cookies or []: self.send_header('Set-Cookie',item + ('; Secure' if CONFIG.get('tls') else ''))
        self.send_header('X-Frame-Options','SAMEORIGIN')
        super().end_headers()
    def reply(self,status,data,ctype='application/json; charset=utf-8',headers=None):
        if status == 304:
            self.send_response(304)
            self.send_header('X-Content-Type-Options', 'nosniff')
            for key, value in (headers or {}).items(): self.send_header(key, value)
            self.end_headers()
            return
        b = data if isinstance(data,bytes) else json.dumps(data,ensure_ascii=False).encode()
        if (status == 200 and self.path.split('?')[0] == '/inventory/api/qr-work/catalog'
                and 'gzip' in self.headers.get('Accept-Encoding', '') and len(b) > 1024):
            import gzip
            b = gzip.compress(b, compresslevel=3)
            headers = {**(headers or {}), 'Content-Encoding': 'gzip', 'Vary': 'Accept-Encoding'}
        self.send_response(status); self.send_header('Content-Type',ctype); self.send_header('Content-Length',str(len(b)))
        if not any(k.lower() == 'cache-control' for k in (headers or {})):
            self.send_header('Cache-Control', self.default_cache_control(status))
        self.send_header('X-Content-Type-Options','nosniff')
        for key, value in (headers or {}).items(): self.send_header(key, value)
        self.end_headers(); self.wfile.write(b)
    def default_cache_control(self, status):
        if status != 200:
            return 'no-store'
        raw = self.path or ''
        path = raw.split('?', 1)[0]
        if path.endswith('.woff2'):
            return 'public, max-age=31536000, immutable'
        if path.startswith('/api/') or not (path.endswith('.css') or path.endswith('.js')):
            return 'no-store'
        query = raw.split('?', 1)[1] if '?' in raw else ''
        from urllib.parse import parse_qs
        values = parse_qs(query, keep_blank_values=True).get('v')
        if values is not None:
            return 'public, max-age=31536000, immutable'
        return 'no-store'
    def reply_file(self, status, path, ctype='application/octet-stream', headers=None):
        """Stream a file to the client without loading the whole body into RAM."""
        path = Path(path)
        size = path.stat().st_size
        self.send_response(status)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(size))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        with open(path, 'rb') as f:
            shutil.copyfileobj(f, self.wfile, length=1024 * 1024)
    def serve_mark_guide(self, path):
        with connect() as c:
            user = self.session_user(c)
        if not user or user['must_change'] or not kintai.can_use_kintai(user):
            return self.reply(403, {'error': 'マーク管理の権限が必要です。'})
        files = {
            '/mark-guide': ('mark-guide.html', 'text/html; charset=utf-8'),
            '/mark-guide/video.mp4': ('assets/mark-guide.mp4', 'video/mp4'),
            '/mark-guide/demo.mp4': ('assets/mark-guide-demo.mp4', 'video/mp4'),
            '/mark-guide/shift.mp4': ('assets/mark-guide-shift.mp4', 'video/mp4'),
            '/mark-guide/crimp.mp4': ('assets/mark-guide-crimp.mp4', 'video/mp4'),
            '/mark-guide/subtitles.vtt': ('assets/mark-guide.vtt', 'text/vtt; charset=utf-8'),
        }
        return self.serve_guide_file(*files[path])

    def serve_uniform_template(self, path):
        """貼付け位置の制服見本（uniform-templates/ の SVG と manifest.json）。"""
        name=path[len('/uniform-templates/'):]
        if not re.fullmatch(r'[a-z0-9_]+\.(svg|json)', name):
            return self.reply(404, {'error':'見つかりません。'})
        with closing(connect()) as c:
            u=self.session_user(c)
            if not u: return self.reply(401, {'error':'ログインしてください。'})
            if u['must_change']: return self.reply(403, {'error':'最初に仮パスワードを変更してください。'})
            if u['role'] not in ('owner','sales','floor','floor2','floor3'):
                return self.reply(403, {'error':'貼付け位置は閲覧できません。'})
        f=ROOT/'uniform-templates'/name
        if not f.is_file(): return self.reply(404, {'error':'見つかりません。'})
        mime='image/svg+xml' if name.endswith('.svg') else 'application/json; charset=utf-8'
        return self.reply(200, f.read_bytes(), mime)

    def serve_uniform_sample(self, path):
        """制服の見本画像（uniform-samples/ の jpg と manifest.json）。WEB依頼を開ける人だけ。"""
        name=path[len('/uniform-samples/'):]
        if not re.fullmatch(r'[a-z0-9_]+\.(jpg|json)',name):
            return self.reply(404,{'error':'見つかりません。'})
        with closing(connect()) as c:
            u=self.session_user(c)
            if not u:return self.reply(401,{'error':'ログインしてください。'})
            if not web_requests.can_open(u):return self.reply(403,{'error':'WEB依頼を開ける人だけが利用できます。'})
        f=ROOT/'uniform-samples'/name
        if not f.is_file():return self.reply(404,{'error':'見つかりません。'})
        return self.reply(200,f.read_bytes(),'image/jpeg' if name.endswith('.jpg') else 'application/json; charset=utf-8')

    def serve_desk_guide(self, path):
        with connect() as c:
            user = self.session_user(c)
        if not user:
            return self.reply(302, b'', 'text/plain; charset=utf-8', {'Location': '/'})
        if user['must_change']:
            return self.reply(403, {'error': '最初に仮パスワードを変更してください。'})
        if path == '/desk-guide':
            return self.serve_guide_file('desk-guide.html', 'text/html; charset=utf-8')
        match = re.fullmatch(r'/desk-guide/(instructions|floor|inventory)\.webm', path)
        if not match:
            return self.reply(404, {'error': '指南ビデオが見つかりません。'})
        return self.serve_guide_file(f'assets/desk-guide-{match[1]}.webm', 'video/webm')

    def serve_guide_file(self, name, content_type):
        file = ROOT / name
        if not file.is_file():
            return self.reply(404, {'error': '説明動画のファイルが見つかりません。'})
        if not content_type.startswith('video/'):
            return self.reply(200, file.read_bytes(), content_type)
        size = file.stat().st_size
        range_header = self.headers.get('Range')
        if not range_header:
            return self.reply_file(200, file, content_type, {'Accept-Ranges': 'bytes'})
        match = re.fullmatch(r'bytes=(\d*)-(\d*)', range_header)
        if match and any(match.groups()):
            first, last = match.groups()
            start = int(first) if first else max(0, size - int(last))
            end = min(size - 1, int(last)) if first and last else size - 1
            if 0 <= start <= end < size:
                with file.open('rb') as stream:
                    stream.seek(start)
                    data = stream.read(end - start + 1)
                return self.reply(206, data, content_type, {
                    'Accept-Ranges': 'bytes', 'Content-Range': f'bytes {start}-{end}/{size}',
                })
        return self.reply(416, b'', content_type, {'Content-Range': f'bytes */{size}'})

    def serve_cleaning_sort(self, path, record=False, cancel=False, confirm=False, group=False, customer=False, outbound_customer=False, factory_set=False, mark_returned=False, mark_deleted=False, undo_factory=False, undo_return=False, undo_delete=False, exchange=False, exchange_cancel=False):
        from urllib.parse import parse_qs, urlparse
        query = parse_qs(urlparse(self.path).query)
        with closing(connect()) as c:
            user=self.session_user(c)
            factory_page = path == '/factory-flags'
            factory_api = str(path).startswith('/api/factory-flags')
            login_text = 'ログインしてから工場フラグを開いてください。' if factory_page or factory_api else 'ログインしてからクリーニング仕分けを開いてください。'
            if not user:
                if path in ('/cleaning-sort','/cleaning-sort/outbound','/factory-flags','/cleaning-sort/returns','/cleaning-sort/barcode-delete','/cleaning-sort/deleted-data','/cleaning-sort/delivery-slips'):
                    return self.reply(401, login_text, 'text/plain; charset=utf-8')
                return self.reply(401, {'error': login_text})
            if user['must_change'] or not cleaning_sort.can_open(user):
                if path in ('/cleaning-sort','/cleaning-sort/outbound','/factory-flags','/cleaning-sort/returns','/cleaning-sort/barcode-delete','/cleaning-sort/deleted-data','/cleaning-sort/delivery-slips'):
                    return self.reply(403, '最初に仮パスワードを変更してください。', 'text/plain; charset=utf-8')
                return self.reply(403, {'error':'最初に仮パスワードを変更してください。'})
            if subcontractors.is_subcontractor_user(user) and path not in subcontractors.FACTORY_PAGE_PATHS and path not in subcontractors.FACTORY_API_GET and path not in (
                '/api/cleaning-sort/record','/api/cleaning-sort/cancel','/api/cleaning-sort/confirm',
                '/api/cleaning-sort/group-inbound','/api/cleaning-sort/inbound-customer','/api/cleaning-sort/outbound-customer',
            ):
                if path in ('/cleaning-sort','/cleaning-sort/outbound','/factory-flags','/cleaning-sort/returns','/cleaning-sort/barcode-delete','/cleaning-sort/deleted-data','/cleaning-sort/delivery-slips'):
                    return self.reply(403, 'この画面は利用できません。', 'text/plain; charset=utf-8')
                return self.reply(403, {'error':'この操作は利用できません。'})
            if path=='/cleaning-sort':
                return self.reply(200, (ROOT/'cleaning-sort.html').read_bytes(), 'text/html; charset=utf-8')
            if path=='/cleaning-sort/outbound':
                return self.reply(200, (ROOT/'cleaning-sort-outbound.html').read_bytes(), 'text/html; charset=utf-8')
            if path=='/factory-flags':
                return self.reply(200, (ROOT/'factory-flags.html').read_bytes(), 'text/html; charset=utf-8')
            if path=='/cleaning-sort/returns':
                return self.reply(200, (ROOT/'cleaning-sort-returns.html').read_bytes(), 'text/html; charset=utf-8')
            if path=='/cleaning-sort/barcode-delete':
                return self.reply(200, (ROOT/'cleaning-sort-barcode-delete.html').read_bytes(), 'text/html; charset=utf-8')
            if path=='/cleaning-sort/deleted-data':
                return self.reply(302, b'', 'text/plain; charset=utf-8', {'Location': '/cleaning-sort/barcode-delete'})
            if path=='/cleaning-sort/delivery-slips':
                return self.reply(200, (ROOT/'cleaning-sort-delivery-slips.html').read_bytes(), 'text/html; charset=utf-8')
            try:
                mutating = record or cancel or confirm or group or customer or outbound_customer or factory_set or mark_returned or mark_deleted or undo_factory or undo_return or undo_delete or exchange or exchange_cancel
                if path=='/api/cleaning-sort/history' and not mutating:
                    return self.reply(200, cleaning_sort.history(CLEANING_SORT_DB, RENTAL_DB, STOCK_DB, c), headers={'Cache-Control':'no-store'})
                if path=='/api/cleaning-sort/match' and not mutating:
                    return self.reply(200, cleaning_sort.match_customers(CLEANING_SORT_DB, RENTAL_DB, STOCK_DB, c), headers={'Cache-Control':'no-store'})
                if path=='/api/cleaning-sort/confirmations' and not mutating:
                    return self.reply(200, {'rows': cleaning_sort.confirmations(CLEANING_SORT_DB)}, headers={'Cache-Control':'no-store'})
                if path=='/api/cleaning-sort/group-inbound' and not mutating:
                    return self.reply(200, cleaning_sort.group_inbound_state(CLEANING_SORT_DB, user, STOCK_DB), headers={'Cache-Control':'no-store'})
                if path=='/api/cleaning-sort/inbound-customer' and not mutating:
                    return self.reply(200, cleaning_sort.inbound_customer_state(CLEANING_SORT_DB, user, STOCK_DB, c), headers={'Cache-Control':'no-store'})
                if path=='/api/cleaning-sort/outbound-customer' and not mutating:
                    return self.reply(200, cleaning_sort.outbound_customer_state(CLEANING_SORT_DB, user, STOCK_DB), headers={'Cache-Control':'no-store'})
                if path=='/api/cleaning-sort/outbound-compare' and not mutating:
                    return self.reply(200, cleaning_sort.outbound_compare(CLEANING_SORT_DB, user, RENTAL_DB, STOCK_DB, c), headers={'Cache-Control':'no-store'})
                if path=='/api/cleaning-sort/unconfirmed-inbound' and not mutating:
                    return self.reply(200, cleaning_sort.unconfirmed_inbound(CLEANING_SORT_DB, user, RENTAL_DB, STOCK_DB, (query.get('inbound_date') or [None])[0]), headers={'Cache-Control':'no-store'})
                if path=='/api/cleaning-sort/exchanges' and not mutating:
                    return self.reply(200, cleaning_sort.list_exchanges(CLEANING_SORT_DB, user), headers={'Cache-Control':'no-store'})
                if path=='/api/cleaning-sort/customers' and not mutating:
                    return self.reply(200, cleaning_sort.list_customers(STOCK_DB, user), headers={'Cache-Control':'no-store'})
                if path=='/api/cleaning-sort/sites' and not mutating:
                    return self.reply(200, cleaning_sort.list_sites(c, user, (query.get('customer_id') or [None])[0]), headers={'Cache-Control':'no-store'})
                if path=='/api/cleaning-sort/departments' and not mutating:
                    return self.reply(200, cleaning_sort.list_departments(c, RENTAL_DB, user, (query.get('customer_id') or [None])[0], (query.get('site_id') or [None])[0]), headers={'Cache-Control':'no-store'})
                if path=='/api/factory-flags' and not mutating:
                    return self.reply(200, cleaning_sort.factory_flag_list(CLEANING_SORT_DB, RENTAL_DB, STOCK_DB, c, user), headers={'Cache-Control':'no-store'})
                if path=='/api/factory-flags/lookup' and not mutating:
                    return self.reply(200, cleaning_sort.factory_flag_lookup(CLEANING_SORT_DB, RENTAL_DB, STOCK_DB, c, user, (query.get('barcode') or [''])[0]), headers={'Cache-Control':'no-store'})
                if path=='/api/factory-flags/history' and not mutating:
                    return self.reply(200, cleaning_sort.factory_flag_history(CLEANING_SORT_DB, user, (query.get('from') or [None])[0], (query.get('to') or [None])[0], (query.get('customer_id') or [None])[0], (query.get('offset') or [None])[0], STOCK_DB), headers={'Cache-Control':'no-store'})
                if path=='/api/cleaning-sort/returns' and not mutating:
                    return self.reply(200, cleaning_sort.returned_history(CLEANING_SORT_DB, user, (query.get('from') or [None])[0], (query.get('to') or [None])[0], (query.get('customer_id') or [None])[0], (query.get('offset') or [None])[0], STOCK_DB), headers={'Cache-Control':'no-store'})
                if path=='/api/cleaning-sort/barcode-delete' and not mutating:
                    return self.reply(200, cleaning_sort.deleted_history(CLEANING_SORT_DB, user, (query.get('from') or [None])[0], (query.get('to') or [None])[0], (query.get('customer_id') or [None])[0], (query.get('offset') or [None])[0], STOCK_DB), headers={'Cache-Control':'no-store'})
                if path=='/api/cleaning-sort/delivery-slips' and not mutating:
                    return self.reply(200, cleaning_sort.delivery_slips(CLEANING_SORT_DB, user, (query.get('delivery_date') or [None])[0], RENTAL_DB, c, STOCK_DB, (query.get('date_from') or [None])[0], (query.get('date_to') or [None])[0], (query.get('customer_name') or [''])[0], (query.get('site_name') or [''])[0], (query.get('department') or [''])[0]), headers={'Cache-Control':'no-store'})
                if path=='/api/cleaning-sort/delivery-slip' and not mutating:
                    return self.reply(200, cleaning_sort.delivery_slip_detail(CLEANING_SORT_DB, user, (query.get('confirmation_id') or [None])[0], RENTAL_DB, (query.get('site_id') or [None])[0], c, STOCK_DB, (query.get('department') or [None])[0]), headers={'Cache-Control':'no-store'})
                length=int(self.headers.get('Content-Length') or 0)
                limit=200000 if path in ('/api/cleaning-sort/customer-delivery-flags','/api/subcontractors','/api/cleaning-sort/delivery-slip-override') else 10000
                if not 0<length<=limit: raise ValueError('送信する内容を確認してください。')
                body=json.loads(self.rfile.read(length))
                if record:
                    return self.reply(200, cleaning_sort.record(CLEANING_SORT_DB, RENTAL_DB, STOCK_DB, c, user, body.get('direction'), body.get('barcode'), body.get('recorded_date')))
                if cancel:
                    return self.reply(200, cleaning_sort.cancel(CLEANING_SORT_DB, user, body.get('id')))
                if confirm:
                    return self.reply(200, cleaning_sort.confirm(CLEANING_SORT_DB, user, body.get('customer_id'), RENTAL_DB, STOCK_DB, c, body.get('delivery_date'), body.get('batches') or body.get('batch')))
                if group:
                    action=body.get('action')
                    if action=='start':
                        return self.reply(200, cleaning_sort.start_group_inbound(CLEANING_SORT_DB, user, STOCK_DB))
                    if action=='clear':
                        return self.reply(200, cleaning_sort.clear_group_inbound(CLEANING_SORT_DB, user, STOCK_DB))
                    raise ValueError('グループ入荷の操作を確認してください。')
                if customer:
                    action=body.get('action')
                    if action=='level':
                        return self.reply(200, cleaning_sort.set_inbound_level(CLEANING_SORT_DB, user, body.get('level'), STOCK_DB, c))
                    if action=='select':
                        return self.reply(200, cleaning_sort.select_inbound_customer(CLEANING_SORT_DB, user, body.get('customer_id'), STOCK_DB, c))
                    if action=='select_site':
                        return self.reply(200, cleaning_sort.select_inbound_site(CLEANING_SORT_DB, user, body.get('site_id'), STOCK_DB, c))
                    if action=='select_department':
                        return self.reply(200, cleaning_sort.select_inbound_department(CLEANING_SORT_DB, user, body.get('department'), STOCK_DB, c, RENTAL_DB))
                    if action=='select_category':
                        return self.reply(200, cleaning_sort.select_inbound_category(CLEANING_SORT_DB, user, body.get('category'), STOCK_DB, c))
                    if action=='clear':
                        return self.reply(200, cleaning_sort.clear_inbound_customer(CLEANING_SORT_DB, user))
                    if action=='clear_department':
                        return self.reply(200, cleaning_sort.clear_inbound_department(CLEANING_SORT_DB, user, STOCK_DB, c))
                    if action=='clear_site':
                        return self.reply(200, cleaning_sort.clear_inbound_site(CLEANING_SORT_DB, user, STOCK_DB, c))
                    raise ValueError('顧客の操作を確認してください。')
                if outbound_customer:
                    action=body.get('action')
                    if action=='level':
                        return self.reply(200, cleaning_sort.set_outbound_level(CLEANING_SORT_DB, user, body.get('level'), STOCK_DB))
                    if action=='select':
                        return self.reply(200, cleaning_sort.select_outbound_customer(CLEANING_SORT_DB, user, body.get('customer_id'), STOCK_DB, RENTAL_DB))
                    if action=='select_batch':
                        return self.reply(200, cleaning_sort.select_outbound_batch(CLEANING_SORT_DB, user, body, STOCK_DB, RENTAL_DB))
                    if action=='select_site':
                        return self.reply(200, cleaning_sort.select_outbound_site(CLEANING_SORT_DB, user, body.get('site_id'), STOCK_DB, c))
                    if action=='select_department':
                        return self.reply(200, cleaning_sort.select_outbound_department(CLEANING_SORT_DB, user, body.get('department'), STOCK_DB, c, RENTAL_DB))
                    if action=='clear':
                        return self.reply(200, cleaning_sort.clear_outbound_customer(CLEANING_SORT_DB, user))
                    raise ValueError('顧客の操作を確認してください。')
                if factory_set:
                    return self.reply(200, cleaning_sort.factory_flag_set(CLEANING_SORT_DB, RENTAL_DB, STOCK_DB, c, user, body.get('barcode'), body.get('status')))
                if path=='/api/cleaning-sort/customer-delivery-flags':
                    return self.reply(200, cleaning_sort.import_customer_delivery_flags(CLEANING_SORT_DB, user, body, RENTAL_DB))
                if path=='/api/cleaning-sort/delivery-slip-override':
                    return self.reply(200, cleaning_sort.save_delivery_slip_override(CLEANING_SORT_DB, user, body, RENTAL_DB, c, STOCK_DB))
                if mark_returned:
                    return self.reply(200, cleaning_sort.mark_returned(CLEANING_SORT_DB, RENTAL_DB, STOCK_DB, c, user, body.get('barcode')))
                if mark_deleted:
                    return self.reply(200, cleaning_sort.mark_deleted(CLEANING_SORT_DB, RENTAL_DB, STOCK_DB, c, user, body.get('barcode')))
                if undo_factory:
                    return self.reply(200, cleaning_sort.undo_scan_action(CLEANING_SORT_DB, RENTAL_DB, user, 'factory', body.get('id')))
                if undo_return:
                    return self.reply(200, cleaning_sort.undo_scan_action(CLEANING_SORT_DB, RENTAL_DB, user, 'return', body.get('id')))
                if undo_delete:
                    return self.reply(200, cleaning_sort.undo_scan_action(CLEANING_SORT_DB, RENTAL_DB, user, 'delete', body.get('id')))
                if path=='/api/cleaning-sort/exchanges':
                    return self.reply(200, cleaning_sort.accept_exchange(CLEANING_SORT_DB, RENTAL_DB, STOCK_DB, c, user, body.get('barcode'), body.get('page')))
                if path=='/api/cleaning-sort/exchange-cancel':
                    return self.reply(200, cleaning_sort.cancel_exchange(CLEANING_SORT_DB, RENTAL_DB, user, body.get('id')))
                return self.reply(404, {'error':'見つかりません。'})
            except PermissionError as e:
                return self.reply(403, {'error':str(e)})
            except (ValueError, json.JSONDecodeError, TypeError) as e:
                return self.reply(400, {'error':str(e)})

    def _wearer_outside_snapshot(self, desk, user, customer_id=None):
        """契約対象の判定用に、今の対象外着用者を控える。失敗時は None。"""
        try:
            if not rental_management.can_open(user):
                return None
            data = rental_management.catalog(desk, STOCK_DB, user)
            common_contracts.synchronize(RENTAL_DB, data)
            import web_request_organizations as rental_orgs
            return rental_management.wearers_outside_contract_targets(
                RENTAL_DB, data, customer_id, org=rental_orgs.read(desk),
            )
        except Exception:
            return None

    def _attach_wearer_target_mismatch(self, desk, user, result, customer_id, before=None):
        """保存によって新しく対象から外れた着用者だけを結果へ付ける。保存自体は止めない。"""
        if not isinstance(result, dict):
            return result
        after = self._wearer_outside_snapshot(desk, user, customer_id)
        if before is None or after is None:
            return result
        mismatch = rental_management.wearers_newly_outside_contract_targets(before, after)
        if mismatch.get('count'):
            result = dict(result)
            result['wearer_target_mismatch'] = dict(count=mismatch['count'], names=mismatch['names'])
        return result

    def serve_size_sheet_barcode(self, path):
        with closing(connect()) as c:
            user = self.session_user(c)
            if not user:
                return self.reply(401, {'error': 'ログインしてから操作してください。'})
            if user['must_change']:
                return self.reply(403, {'error': '最初に仮パスワードを変更してください。'})
            self.user = user
            try:
                length = int(self.headers.get('Content-Length') or 0)
                if not 0 < length <= 1000000:
                    raise ValueError('送信する内容を確認してください。')
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError('送信する内容を確認してください。')
                catalog_kwargs = {}
                raw_cid = body.get('customer_id') or body.get('customerId')
                if raw_cid not in (None, ''):
                    try:
                        catalog_kwargs['department_customer_ids'] = [int(raw_cid)]
                    except (TypeError, ValueError):
                        catalog_kwargs = {}
                data = rental_management.catalog(c, STOCK_DB, user, **catalog_kwargs)
                common_contracts.synchronize(RENTAL_DB, data)
                if path == '/api/size-sheet-barcode/preview':
                    result = size_sheet_barcode_issue.preview(self, c, RENTAL_DB, data, body)
                else:
                    result = size_sheet_barcode_issue.issue_next(self, c, RENTAL_DB, data, body)
                return self.reply(*result)
            except PermissionError as e:
                return self.reply(403, {'error': str(e)})
            except ValueError as e:
                return self.reply(400, {'error': str(e)})
            except Exception:
                import traceback
                traceback.print_exc()
                return self.reply(500, {'error': 'サイズ表のバーコード処理に失敗しました。'})

    def serve_rental(self, path, save=False, legacy=False, reset=False, leave=False, transfer=False, unit_transfer=False, unit_transfer_batch=False, rental_fees=False, rental_fee_customers=False, rental_invoice=False, unit_return_batch=False, leave_batch=False, transfer_batch=False, transfer_process=False, transfer_plan=False, barcode_product=False):
        with closing(connect()) as c:
            user=self.session_user(c)
            if not user:return self.reply(401, {'error':'ログインしてからレンタル管理を開いてください。'})
            if not rental_management.can_open(user):return self.reply(403, {'error':'レンタル管理を利用する権限がありません。'})
            if path=='/rental' and not save and not legacy and not reset:
                from urllib.parse import parse_qs as _tab_qs, urlparse as _tab_url
                _q=_tab_qs(_tab_url(self.path).query)
                _tab=(_q.get('tab') or [''])[0]
                if _tab in ('uniforms','wearers','units','loans'):
                    _cid=(_q.get('customer_id') or [''])[0]
                    _loc='/rental/uniforms'
                    if re.fullmatch(r'\d+', _cid or ''): _loc+='?customer_id='+_cid
                    return self.reply(302, b'', 'text/plain; charset=utf-8', {'Location': _loc})
            if path=='/rental/uniforms' and not save and not legacy and not reset:
                from urllib.parse import parse_qs as _embed_qs, urlparse as _embed_url
                _embed=(_embed_qs(_embed_url(self.path).query).get('embed') or [''])[0]
                if _embed != '1':
                    return self.reply(302, b'', 'text/plain; charset=utf-8', {'Location': '/?module=info&view=barcode-issue'})
            if path=='/rental/data-view' and not save and not legacy and not reset:
                from urllib.parse import parse_qs as _dv_qs, urlparse as _dv_url, urlencode as _dv_enc
                _dq=_dv_qs(_dv_url(self.path).query, keep_blank_values=True)
                _pairs=[]
                if (_dq.get('embed') or [''])[0] == '1':
                    _pairs.append(('embed','1'))
                else:
                    _pairs.extend([('module','desk'),('view','rental-fees')])
                for _k,_vals in _dq.items():
                    if _k=='embed':
                        continue
                    for _v in _vals:
                        _pairs.append((_k,_v))
                _loc=('/rental/rental-fees?' if (_dq.get('embed') or [''])[0]=='1' else '/?')+_dv_enc(_pairs)+'#delivery-view'
                return self.reply(302, b'', 'text/plain; charset=utf-8', {'Location': _loc})
            _desk_views={'/rental':'rental-home','/rental/wearers':'rental-wearers','/rental/transfers':'rental-transfers','/rental/transfer-schedules':'rental-transfers','/rental/rental-fees':'rental-fees','/rental/data-view':'rental-fees'}
            if path in _desk_views and not save and not legacy and not reset:
                from urllib.parse import parse_qs as _desk_qs, urlparse as _desk_url, urlencode as _desk_enc
                _dq=_desk_qs(_desk_url(self.path).query, keep_blank_values=True)
                if (_dq.get('embed') or [''])[0] != '1':
                    _pairs=[('module','desk'),('view', _desk_views[path])]
                    for _k,_vals in _dq.items():
                        if _k=='embed':
                            continue
                        for _v in _vals:
                            _pairs.append((_k,_v))
                    return self.reply(302, b'', 'text/plain; charset=utf-8', {'Location': '/?'+_desk_enc(_pairs)})
            if path in ('/rental','/rental/uniforms','/rental/wearers','/rental/transfers','/rental/transfer-schedules','/rental/rental-fees','/rental/data-view','/rental/app.js','/rental/style.css') and not save and not legacy and not reset:
                files={'/rental':('index.html','text/html; charset=utf-8'),'/rental/uniforms':('index.html','text/html; charset=utf-8'),'/rental/wearers':('index.html','text/html; charset=utf-8'),'/rental/transfers':('index.html','text/html; charset=utf-8'),'/rental/transfer-schedules':('index.html','text/html; charset=utf-8'),'/rental/rental-fees':('index.html','text/html; charset=utf-8'),'/rental/data-view':('index.html','text/html; charset=utf-8'),'/rental/app.js':('app.js','application/javascript; charset=utf-8'),'/rental/style.css':('style.css','text/css; charset=utf-8')}
                name,ctype=files[path]
                return self.reply(200,(ROOT/'rental_management'/name).read_bytes(),ctype)
            if migration.is_busy():return self.reply(503, {'error':'データ移行中です。完了してからレンタル管理を開いてください。'})
            try:
                from urllib.parse import parse_qs as _rental_qs,urlparse as _rental_url
                params={k:v[0] for k,v in _rental_qs(_rental_url(self.path).query).items()}
                if path=='/api/rental/organization' and not save and not legacy and not reset:
                    return self.reply(200,rental_management.organization_structure(c,STOCK_DB,user,params.get('customer_id')),headers={'Cache-Control':'no-store'})
                from rental_management import legacy_import as rental_legacy
                from rental_management import idcode_import as rental_idcode
                real=self.session_user(c, apply_view_as=False)
                can_import=rental_legacy.can_import(real, getattr(self,'view_as',None))
                if path=='/api/rental/records' and not save and not legacy and not reset and params.get('entity')=='loans' and params.get('wearer_id'):
                    data=rental_management.wearer_loans_scope(c,STOCK_DB,user,params)
                    return self.reply(200,rental_management.get(RENTAL_DB,data,params))
                if path=='/api/rental/records' and not save and not legacy and not reset and params.get('entity')=='wearers' and params.get('id'):
                    data=rental_management.wearer_loans_scope(c,STOCK_DB,user,params)
                    return self.reply(200,rental_management.get(RENTAL_DB,data,params))
                catalog_kwargs={}
                summary_request=path=='/api/rental/records' and not save and not legacy and not reset and params.get('entity') in ('summary','summary_units')
                catalog_summary=path=='/api/rental/catalog' and str(params.get('include_summary') or '') in ('1','true') and params.get('customer_id')
                if summary_request or catalog_summary:
                    dept_ids=[]
                    raw_cid=params.get('customer_id')
                    if raw_cid not in (None,''):
                        try:dept_ids=[int(raw_cid)]
                        except (TypeError,ValueError):dept_ids=[]
                    catalog_kwargs['department_customer_ids']=dept_ids
                    if catalog_summary:
                        catalog_kwargs['contract_master_customer_ids']=dept_ids
                if summary_request:
                    data=rental_management.summary_catalog(
                        c,STOCK_DB,user,
                        customer_id=params.get('customer_id'),
                        category_id=params.get('category_id'),
                        **catalog_kwargs,
                    )
                else:
                    data=rental_management.catalog(c,STOCK_DB,user,can_import=can_import,**catalog_kwargs)
                common_contracts.synchronize(RENTAL_DB,data)
                if reset:
                    if not can_import:return self.reply(403, {'error':'着用者・個体・貸与の全消去は主管理者だけが行えます。'})
                    length=int(self.headers.get('Content-Length') or 0)
                    if not 0<length<=10000:raise ValueError('送信する内容を確認してください。')
                    body=json.loads(self.rfile.read(length))
                    if not isinstance(body,dict):raise ValueError('送信する内容を確認してください。')
                    return self.reply(200,rental_management.reset_wearers_units(RENTAL_DB,body,backup_dir=ROOT/'data'/'backups',user=real,view_as=getattr(self,'view_as',None)))
                if path=='/api/rental/idcode-import/ignored-kids':
                    if not rental_management.can_write(user):return self.reply(403, {'error':'登録・貸与を行う権限がありません。'})
                    length=int(self.headers.get('Content-Length') or 0)
                    if not 0<length<=10000:raise ValueError('送信する内容を確認してください。')
                    body=json.loads(self.rfile.read(length))
                    if not isinstance(body,dict):raise ValueError('送信する内容を確認してください。')
                    action=body.get('action')
                    kid=body.get('kid')
                    if action=='add':
                        if 'kids' in body:
                            kids=body.get('kids')
                            if not isinstance(kids, list):
                                raise ValueError('KIDを確認してください。')
                            ignored=rental_idcode.add_ignored_kids(RENTAL_DB, kids)
                        else:
                            ignored=rental_idcode.add_ignored_kid(RENTAL_DB, kid)
                    elif action=='remove':
                        ignored=rental_idcode.remove_ignored_kid(RENTAL_DB, kid)
                    else:
                        raise ValueError('確認済みKIDの操作を確認してください。')
                    return self.reply(200, {'ok': True, 'ignored_kids': ignored})
                if legacy:
                    if not can_import:return self.reply(403, {'error':'旧データの取り込みは主管理者だけが行えます。'})
                    length=int(self.headers.get('Content-Length') or 0)
                    request_limit=rental_legacy.MAX_REQUEST_BYTES
                    if path in ('/api/rental/idcode_import_preview','/api/rental/idcode_import'):
                        request_limit=rental_idcode.MAX_REQUEST_BYTES
                    if not 0<length<=request_limit:raise ValueError('送信する内容を確認してください。')
                    body=json.loads(self.rfile.read(length))
                    if not isinstance(body,dict):raise ValueError('送信する内容を確認してください。')
                    import web_request_organizations as rental_orgs
                    from rental_management import legacy_department_import as rental_dept
                    org=rental_orgs.read(c)
                    if path=='/api/rental/legacy_import_preview':
                        rental_legacy.attach_department_libraries(data, c)
                        return self.reply(200,rental_legacy.preview(RENTAL_DB,data,body,org=org,desk=c))
                    if path=='/api/rental/legacy_import':
                        rental_legacy.attach_department_libraries(data, c)
                        return self.reply(200,rental_legacy.apply(RENTAL_DB,data,real,body,backup_dir=ROOT/'data'/'backups',org=org,desk=c,stock_path=STOCK_DB))
                    if path=='/api/rental/legacy_department_import_preview':
                        rental_legacy.attach_department_libraries(data, c)
                        return self.reply(200,rental_dept.preview(c,RENTAL_DB,data,body,org=org))
                    if path=='/api/rental/legacy_department_import':
                        rental_legacy.attach_department_libraries(data, c)
                        before=self._wearer_outside_snapshot(c,user)
                        result=rental_dept.apply(c,RENTAL_DB,data,real,body,org=org)
                        return self.reply(200,self._attach_wearer_target_mismatch(c,user,result,None,before))
                    if path=='/api/rental/idcode_import_preview':
                        return self.reply(200,rental_idcode.preview(RENTAL_DB,data,body,org=org,desk=c))
                    return self.reply(200,rental_idcode.apply(RENTAL_DB,data,real,body,backup_dir=ROOT/'data'/'backups',org=org,desk=c))
                if barcode_product:
                    from rental_management import barcode_product as barcode_product_api
                    length=int(self.headers.get('Content-Length') or 0)
                    if not 0<length<=10000:raise ValueError('送信する内容を確認してください。')
                    body=json.loads(self.rfile.read(length))
                    if not isinstance(body,dict):raise ValueError('送信する内容を確認してください。')
                    return self.reply(200, barcode_product_api.apply_action(RENTAL_DB, CLEANING_SORT_DB, STOCK_DB, c, data, user, body), headers={'Cache-Control':'no-store'})
                if save:
                    if not rental_management.can_write(user):return self.reply(403, {'error':'登録・貸与を行う権限がありません。'})
                    length=int(self.headers.get('Content-Length') or 0)
                    if not 0<length<=200000:raise ValueError('送信する内容を確認してください。')
                    payload=json.loads(self.rfile.read(length))
                    before=None
                    if isinstance(payload,dict) and payload.get('entity')=='contract' and payload.get('customer_id'):
                        before=self._wearer_outside_snapshot(c,user,payload.get('customer_id'))
                    result=rental_management.save(RENTAL_DB,data,user,payload)
                    if before is not None:
                        result=self._attach_wearer_target_mismatch(c,user,result,payload.get('customer_id'),before)
                    return self.reply(200,result)
                if leave:
                    if not rental_management.can_write(user):return self.reply(403, {'error':'登録・貸与を行う権限がありません。'})
                    length=int(self.headers.get('Content-Length') or 0)
                    if not 0<length<=10000:raise ValueError('送信する内容を確認してください。')
                    body=json.loads(self.rfile.read(length))
                    if not isinstance(body,dict):raise ValueError('送信する内容を確認してください。')
                    return self.reply(200,rental_management.wearer_leave(RENTAL_DB,data,user,body))
                if leave_batch:
                    if not rental_management.can_write(user):return self.reply(403, {'error':'登録・貸与を行う権限がありません。'})
                    length=int(self.headers.get('Content-Length') or 0)
                    if not 0<length<=50000:raise ValueError('送信する内容を確認してください。')
                    body=json.loads(self.rfile.read(length))
                    if not isinstance(body,dict):raise ValueError('送信する内容を確認してください。')
                    return self.reply(200,rental_management.wearer_leave_batch(RENTAL_DB,data,user,body))
                if transfer:
                    if not rental_management.can_write(user):return self.reply(403, {'error':'登録・貸与を行う権限がありません。'})
                    length=int(self.headers.get('Content-Length') or 0)
                    if not 0<length<=10000:raise ValueError('送信する内容を確認してください。')
                    body=json.loads(self.rfile.read(length))
                    if not isinstance(body,dict):raise ValueError('送信する内容を確認してください。')
                    return self.reply(200,rental_management.wearer_transfer(RENTAL_DB,data,user,body))
                if transfer_batch:
                    if not rental_management.can_write(user):return self.reply(403, {'error':'登録・貸与を行う権限がありません。'})
                    length=int(self.headers.get('Content-Length') or 0)
                    if not 0<length<=50000:raise ValueError('送信する内容を確認してください。')
                    body=json.loads(self.rfile.read(length))
                    if not isinstance(body,dict):raise ValueError('送信する内容を確認してください。')
                    return self.reply(200,rental_management.wearer_transfer_batch(RENTAL_DB,data,user,body))
                if transfer_process:
                    if not rental_management.can_write(user):return self.reply(403, {'error':'登録・貸与を行う権限がありません。'})
                    length=int(self.headers.get('Content-Length') or 0)
                    if not 0<length<=50000:raise ValueError('送信する内容を確認してください。')
                    body=json.loads(self.rfile.read(length))
                    if not isinstance(body,dict):raise ValueError('送信する内容を確認してください。')
                    return self.reply(200,rental_management.wearer_transfer_process(RENTAL_DB,data,user,body,desk=c))
                if transfer_plan:
                    if not rental_management.can_write(user):return self.reply(403, {'error':'登録・貸与を行う権限がありません。'})
                    length=int(self.headers.get('Content-Length') or 0)
                    if not 0<length<=50000:raise ValueError('送信する内容を確認してください。')
                    body=json.loads(self.rfile.read(length))
                    if not isinstance(body,dict):raise ValueError('送信する内容を確認してください。')
                    return self.reply(200,rental_management.wearer_transfer_plan_save(RENTAL_DB,data,user,body))
                if unit_transfer:
                    if not rental_management.can_write(user):return self.reply(403, {'error':'登録・貸与を行う権限がありません。'})
                    length=int(self.headers.get('Content-Length') or 0)
                    if not 0<length<=10000:raise ValueError('送信する内容を確認してください。')
                    body=json.loads(self.rfile.read(length))
                    if not isinstance(body,dict):raise ValueError('送信する内容を確認してください。')
                    return self.reply(200,rental_management.unit_transfer(RENTAL_DB,data,user,body))
                if unit_transfer_batch:
                    if not rental_management.can_write(user):return self.reply(403, {'error':'登録・貸与を行う権限がありません。'})
                    length=int(self.headers.get('Content-Length') or 0)
                    if not 0<length<=50000:raise ValueError('送信する内容を確認してください。')
                    body=json.loads(self.rfile.read(length))
                    if not isinstance(body,dict):raise ValueError('送信する内容を確認してください。')
                    return self.reply(200,rental_management.unit_transfer_batch(RENTAL_DB,data,user,body))
                if unit_return_batch:
                    if not rental_management.can_write(user):return self.reply(403, {'error':'登録・貸与を行う権限がありません。'})
                    length=int(self.headers.get('Content-Length') or 0)
                    if not 0<length<=50000:raise ValueError('送信する内容を確認してください。')
                    body=json.loads(self.rfile.read(length))
                    if not isinstance(body,dict):raise ValueError('送信する内容を確認してください。')
                    return self.reply(200,rental_management.unit_return_batch(RENTAL_DB,data,user,body))
                if path=='/api/rental/catalog':
                    data['user']={'name':user['name'],'role':user['role'],'manage':bool(user['manage']),'canImport':can_import}
                    rental_management.attach_product_inseams(RENTAL_DB, data)
                    if str(params.get('include_summary') or '') in ('1','true') and params.get('customer_id'):
                        try:
                            home_cid=int(params.get('customer_id'))
                            if home_cid in {x['id'] for x in data['customers']}:
                                data['home_summary']=rental_management.get(RENTAL_DB,data,dict(entity='summary',customer_id=home_cid))
                        except (TypeError,ValueError,PermissionError):
                            pass
                    return self.reply(200,data)
                if path=='/api/rental/wearer_roster':
                    return self.reply(200,rental_management.wearer_roster(RENTAL_DB,data,params),headers={'Cache-Control':'no-store'})
                if path=='/api/rental/wearer_roster.xlsx':
                    code,blob,ctype,headers=rental_management.wearer_roster_xlsx(RENTAL_DB,data,params)
                    return self.reply(code,blob,ctype,headers)
                if path=='/api/rental/wearer_transfers':
                    return self.reply(200,rental_management.wearer_transfer_list(RENTAL_DB,data,params),headers={'Cache-Control':'no-store'})
                if path=='/api/rental/wearer_transfer_process':
                    return self.reply(200,rental_management.wearer_transfer_process_state(RENTAL_DB,data,user,params,desk=c),headers={'Cache-Control':'no-store'})
                if path=='/api/rental/wearer_transfer_plan':
                    return self.reply(200,rental_management.wearer_transfer_plan_get(RENTAL_DB,data,user),headers={'Cache-Control':'no-store'})
                if path=='/api/rental/unit_transfer_lookup':
                    return self.reply(200,rental_management.unit_transfer_lookup(RENTAL_DB,data,params),headers={'Cache-Control':'no-store'})
                if path=='/api/rental/exchanges':
                    import cleaning_sort
                    customer_id=params.get('customer_id')
                    return self.reply(200, cleaning_sort.pending_exchanges(CLEANING_SORT_DB, customer_id), headers={'Cache-Control':'no-store'})
                if path=='/api/rental/barcode-product':
                    from rental_management import barcode_product
                    return self.reply(200, barcode_product.lookup(RENTAL_DB, CLEANING_SORT_DB, STOCK_DB, c, data, user, params.get('barcode')), headers={'Cache-Control':'no-store'})
                if path=='/api/rental/rental_fees' and not rental_fees:
                    data['canWrite']=bool(rental_management.can_write(user))
                    return self.reply(200,rental_management.rental_fees_state(RENTAL_DB,data,params,CLEANING_SORT_DB),headers={'Cache-Control':'no-store'})
                if path=='/api/rental/delivery_view':
                    return self.reply(200,rental_management.delivery_view_state(CLEANING_SORT_DB,RENTAL_DB,data,params),headers={'Cache-Control':'no-store'})
                if path=='/api/rental/delivery_view.xlsx':
                    code,blob,ctype,headers=rental_management.delivery_view_xlsx(CLEANING_SORT_DB,RENTAL_DB,data,params)
                    return self.reply(code,blob,ctype,headers)
                if path=='/api/rental/rental_invoice' and not rental_invoice:
                    data['canWrite']=bool(rental_management.can_write(user))
                    return self.reply(200,rental_management.rental_invoice_state(RENTAL_DB,data,params,CLEANING_SORT_DB),headers={'Cache-Control':'no-store'})
                if rental_invoice:
                    if not rental_management.can_write(user):return self.reply(403, {'error':'登録・貸与を行う権限がありません。'})
                    length=int(self.headers.get('Content-Length') or 0)
                    if not 0<length<=200000:raise ValueError('送信する内容を確認してください。')
                    body=json.loads(self.rfile.read(length))
                    if not isinstance(body,dict):raise ValueError('送信する内容を確認してください。')
                    data['canWrite']=True
                    return self.reply(200,rental_management.save_rental_invoice(RENTAL_DB,data,user,body,CLEANING_SORT_DB),headers={'Cache-Control':'no-store'})
                if rental_fees:
                    if not rental_management.can_write(user):return self.reply(403, {'error':'登録・貸与を行う権限がありません。'})
                    length=int(self.headers.get('Content-Length') or 0)
                    if not 0<length<=200000:raise ValueError('送信する内容を確認してください。')
                    body=json.loads(self.rfile.read(length))
                    if not isinstance(body,dict):raise ValueError('送信する内容を確認してください。')
                    data['canWrite']=True
                    return self.reply(200,rental_management.save_rental_fees(RENTAL_DB,data,user,body,CLEANING_SORT_DB),headers={'Cache-Control':'no-store'})
                if path=='/api/rental/rental_fee_customers' and not rental_fee_customers:
                    import web_request_organizations as rental_orgs
                    allowed={x['id'] for x in data['customers']}
                    data['nodes']=[n for n in rental_orgs.read(c)['nodes'] if n.get('customer_id') in allowed]
                    data['canWrite']=bool(rental_management.can_write(user))
                    return self.reply(200,rental_management.rental_fee_customers_state(RENTAL_DB,data,params),headers={'Cache-Control':'no-store'})
                if rental_fee_customers:
                    if not rental_management.can_write(user):return self.reply(403, {'error':'登録・貸与を行う権限がありません。'})
                    length=int(self.headers.get('Content-Length') or 0)
                    if not 0<length<=200000:raise ValueError('送信する内容を確認してください。')
                    body=json.loads(self.rfile.read(length))
                    if not isinstance(body,dict):raise ValueError('送信する内容を確認してください。')
                    import web_request_organizations as rental_orgs
                    allowed={x['id'] for x in data['customers']}
                    data['nodes']=[n for n in rental_orgs.read(c)['nodes'] if n.get('customer_id') in allowed]
                    data['canWrite']=True
                    return self.reply(200,rental_management.save_rental_fee_customers(RENTAL_DB,data,user,body),headers={'Cache-Control':'no-store'})
                if params.get('entity')=='department_contracts':
                    import web_request_organizations as rental_orgs
                    data=dict(data)
                    data['org']=rental_orgs.read(c)
                return self.reply(200,rental_management.get(RENTAL_DB,data,params))
            except PermissionError as e:return self.reply(403,{'error':str(e)})
            except (ValueError,TypeError,KeyError) as e:return self.reply(400,{'error':str(e) if isinstance(e,ValueError) else '入力内容を確認してください。'})
            except sqlite3.Error:return self.reply(503,{'error':'レンタル台帳を読み書きできません。再読込して確認してください。'})

    def serve_customer_data(self, save=False):
        import customer_data
        with closing(connect()) as c:
            user=self.session_user(c)
            try:
                customer_data.require_admin(user)
                ensure_stock();stockdesk()
                if not save:return self.reply(200,customer_data.state(c,STOCK_DB,user))
                n=int(self.headers.get('Content-Length') or 0)
                if not 0<n<=8000000:raise ValueError('送信内容を確認してください。')
                body=json.loads(self.rfile.read(n))
                if not isinstance(body,dict):raise ValueError('送信内容を確認してください。')
                result=customer_data.undo(c,STOCK_DB,user,body.get('history_id')) if body.get('action')=='undo' else customer_data.save(c,STOCK_DB,user,body)
                return self.reply(200,result)
            except PermissionError as e:return self.reply(403,{'error':str(e)})
            except (ValueError,TypeError,KeyError) as e:return self.reply(400,{'error':str(e) or '変更内容を確認してください。'})
            except sqlite3.Error:return self.reply(400,{'error':'保存できませんでした。顧客名の重複や別の画面からの更新を確認してください。'})

    def serve_customer_directory(self, save=False):
        import common_customers
        from urllib.parse import urlparse,parse_qs
        action=parse_qs(urlparse(self.path).query).get('action',['list'])[0]
        with closing(connect()) as c:
            user=self.session_user(c)
            try:
                common_customers.access(user)
                ensure_stock();stockdesk()
                if save:
                    n=int(self.headers.get('Content-Length') or 0)
                    if not 0<n<=12000000:raise ValueError('送信内容を確認してください。')
                    body=json.loads(self.rfile.read(n))
                    if not isinstance(body,dict):raise ValueError('送信内容を確認してください。')
                    if action=='save':result=common_customers.save(STOCK_DB,user,body)
                    elif action=='import_preview':result=common_customers.import_preview(STOCK_DB,user,body)
                    elif action=='import':result=common_customers.import_excel(STOCK_DB,user,body)
                    elif action in ('unify-preview','unify-apply'):result=common_customers.unify(c,STOCK_DB,user,action=='unify-apply',body.get('expected'))
                    else:raise ValueError('操作を確認してください。')
                    return self.reply(200,result)
                if action in ('template','export'):
                    if not common_customers.can_write(user):raise PermissionError('Excel出力は主管理者・管理者が行います。')
                    return self.reply(200,common_customers.excel(STOCK_DB,action=='template'),'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
                return self.reply(200,common_customers.directory(c,STOCK_DB,user))
            except PermissionError as e:return self.reply(403,{'error':str(e)})
            except (ValueError,TypeError,KeyError) as e:return self.reply(400,{'error':str(e) or '登録内容を確認してください。'})
            except sqlite3.Error:return self.reply(400,{'error':'同じ顧客名が登録されているか、登録内容が更新されています。再読込して確認してください。'})

    def serve_inventory(self, method):
        from urllib.parse import urlparse, parse_qs
        parsed=urlparse(self.path)
        path=parsed.path
        if not (STOCK_ROOT / 'server.py').is_file(): return self.reply(503, {'error':'在庫管理の置き場所が見つかりません。'})
        with closing(connect()) as c:
            u=self.session_user(c)
        if not u:
            # 画面遷移で JSON を表示しない（ログイン画面へ戻す）
            if not path.startswith('/inventory/api'):
                return self.reply(302, b'', 'text/plain; charset=utf-8', {'Location': '/'})
            return self.reply(401, {'error':'ログインしてください。'})
        if u['must_change']: return self.reply(403, {'error':'最初に仮パスワードを変更してください。'})
        shelves_only = stock_shelves_only(u)
        if not shelves_only and not can_open_stock(u): return self.reply(403, {'error':'在庫管理は主管理者と管理者、倉庫担当が使用します。'})
        if shelves_only and path not in STOCK_SHELVES_ONLY_PATHS:
            return self.reply(403, {'error':'現場３は在庫管理の「在庫場所」だけを見られます。'})
        # overview-only and 倉庫担当 are read-only for stock quantity changes. 現場３（棚番号だけ）も見るだけ。
        can_write = False if shelves_only else stock_can_write(u)
        actor = {'id': u['id'], 'name': u['name'], 'role': u['role'], 'manage': int(bool(_flag(u, 'manage')))}
        ensure_stock()
        if path in ('/inventory/api/ishikari-2f','/inventory/ishikari-2f.xlsx','/inventory/api/ishikari-2f/warehouses'):
            return self.serve_ishikari_shelves(method, path, u, can_write)
        if path.startswith('/inventory/api'):
            api_path=path[len('/inventory'):] or '/'
            # 商品登録の全削除（検証用）は主管理者のみ（manage・表示確認中は不可）
            if api_path in ('/api/products/registry-wipe', '/api/products/registry-wipe/preview') and not is_primary_owner(u):
                return self.reply(403, {'error':'商品登録の全削除は主管理者だけが実行できます。', 'deleted': False})
            if method=='GET':
                return self.reply(*stockdesk().api_get(STOCK_DB, 'desk', api_path, parse_qs(parsed.query), can_write=can_write, actor=actor))
            if api_path in ('/api/customers','/api/customers/unify-preview','/api/customers/unify-apply'):
                return self.reply(409,{'error':'顧客の登録・編集・統合は顧客・契約管理の顧客一覧から行ってください。'})
            if self.headers.get('X-Stock-Request')!='1': return self.reply(400, {'error':'画面からの操作だけを受け付けます。'})
            origin=self.headers.get('Origin') or ''
            if origin and origin not in ALLOWED_ORIGINS: return self.reply(403, {'error':'接続元を確認してください。'})
            try: n=int(self.headers.get('Content-Length') or 0)
            except ValueError: return self.reply(400, {'error':'送信内容を読めませんでした。'})
            # Same paths + limit as stock-desk standalone (stock-desk/upload_limits.py).
            sd = stockdesk()
            if n > sd.body_limit_for(api_path):
                return self.reply(400, {'error': sd.OVERSIZE_BODY_ERROR})
            try: body=json.loads(self.rfile.read(n).decode('utf-8') or '{}')
            except json.JSONDecodeError: return self.reply(400, {'error':'送信内容を読めませんでした。'})
            try:
                if api_path=='/api/import':
                    import base64,excel_book
                    sheets=excel_book.read_sheets(base64.b64decode(body.get('file',''),validate=True))
                    customer_rows,_=excel_book._table(sheets.get('顧客'),'顧客',excel_book.SHEETS[0][1])
                    if customer_rows:return self.reply(409,{'error':'顧客シートの取込は顧客・契約管理で行ってください。在庫の取込では顧客シートを空にしてください。'})
                result=sd.api_post(STOCK_DB, 'desk', api_path, body, can_write=can_write, actor=actor)
            except (ValueError,TypeError,KeyError):
                return self.reply(400,{'error':'Excelの内容を確認してください。顧客の取込は顧客・契約管理から行います。'})
            except Exception as e:
                # Keep JSON error body so /inventory/ proxy never looks like Failed to fetch.
                print(f'inventory api_post crashed path={api_path}: {type(e).__name__}: {e}', flush=True)
                return self.reply(500, {
                    'error': '処理中にエラーが発生しました。登録は完了していません。',
                    'registered': False,
                })
            return self.reply(*result)
        rel='index.html' if path in ('/inventory','/inventory/') else path[len('/inventory/'):]
        root=(STOCK_ROOT/'static').resolve()
        file=(root/rel).resolve()
        if root not in file.parents and file!=root: return self.reply(404, {'error':'見つかりません。'})
        if not file.is_file(): return self.reply(404, {'error':'見つかりません。'})
        kind={'html':'text/html; charset=utf-8','js':'text/javascript; charset=utf-8','css':'text/css; charset=utf-8'}.get(file.suffix[1:],'application/octet-stream')
        return self.reply(200, file.read_bytes(), kind)
    def serve_ishikari_shelves(self, method, path, user, can_write):
        """石狩倉庫2F 棚番号：読込・保存（在庫を変更できる人だけ）・Excel出力。

        ?warehouse= が無い、または ishikari-2f のときは従来どおり。
        ?warehouse=warehouse2 と、作成済みの倉庫キーだけ別倉庫。未知の値は 404。
        """
        import ishikari_shelves
        from urllib.parse import parse_qs, urlparse
        if path.endswith('/warehouses'):
            return self.serve_warehouse_catalog(method, user, can_write)
        raw = parse_qs(urlparse(self.path).query).get('warehouse', [None])[0]
        active = ()
        if raw not in (None, '', ishikari_shelves.ISHIKARI, ishikari_shelves.WAREHOUSE2):
            probe = sqlite3.connect(DB, timeout=15, isolation_level=None)
            try:
                active = ishikari_shelves.active_warehouse_keys(probe)
            finally:
                probe.close()
        key = ishikari_shelves.warehouse_param(raw, active)
        if key is None:
            return self.reply(404, {'error':'倉庫が見つかりません。'})
        if key != ishikari_shelves.ISHIKARI:
            return self.serve_warehouse2_shelves(method, path, user, can_write, key)
        c = sqlite3.connect(DB, timeout=15, isolation_level=None)
        try:
            if path.endswith('.xlsx'):
                if method != 'GET': return self.reply(405, {'error':'使えない操作です。'})
                state = ishikari_shelves.read(c)
                if state['version'] == 0 and ishikari_shelves.TEMPLATE_XLSX.is_file():
                    return self.reply(200, ishikari_shelves.TEMPLATE_XLSX.read_bytes(), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
                return self.reply(200, ishikari_shelves.build_xlsx(state['data']), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                                  {'Content-Disposition': "attachment; filename*=UTF-8''%E7%9F%B3%E7%8B%A9%E5%80%89%E5%BA%AB2F_%E6%A3%9A%E7%95%AA%E5%8F%B7.xlsx"})
            if method == 'GET':
                return self.reply(200, {**ishikari_shelves.read(c), 'can_edit': bool(can_write)})
            if not can_write: return self.reply(403, {'error':'棚番号の編集は主管理者・管理者が行います。'})
            if self.headers.get('X-Stock-Request')!='1': return self.reply(400, {'error':'画面からの操作だけを受け付けます。'})
            origin=self.headers.get('Origin') or ''
            if origin and origin not in ALLOWED_ORIGINS: return self.reply(403, {'error':'接続元を確認してください。'})
            try: n=int(self.headers.get('Content-Length') or 0)
            except ValueError: return self.reply(400, {'error':'送信内容を読めませんでした。'})
            if n <= 0 or n > 5_000_000: return self.reply(400, {'error':'送信内容の大きさを確認してください。'})
            try: body=json.loads(self.rfile.read(n).decode('utf-8'))
            except (json.JSONDecodeError, UnicodeDecodeError): return self.reply(400, {'error':'送信内容を読めませんでした。'})
            if not isinstance(body, dict): return self.reply(400, {'error':'送信内容を読めませんでした。'})
            try:
                if body.get('action') == 'delete':
                    return self.reply(400, {'error':'石狩倉庫2Fは削除できません。'})
                result = ishikari_shelves.save(c, body.get('data'), body.get('version'), user['name'])
            except ishikari_shelves.ConflictError as e:
                return self.reply(409, {'error': str(e)})
            except ValueError as e:
                return self.reply(400, {'error': str(e)})
            return self.reply(200, {**result, 'can_edit': True})
        finally:
            c.close()
    def serve_warehouse2_shelves(self, method, path, user, can_write, key=None):
        """新倉庫。石狩倉庫2Fの表・テンプレート・ルートは使わない。権限は棚番号と同じ。"""
        import ishikari_shelves
        from urllib.parse import quote
        key = key or ishikari_shelves.WAREHOUSE2
        c = sqlite3.connect(DB, timeout=15, isolation_level=None)
        try:
            if path.endswith('.xlsx'):
                if method != 'GET': return self.reply(405, {'error':'使えない操作です。'})
                state = ishikari_shelves.read_warehouse(c, key)
                filename = ishikari_shelves.warehouse_name(c, key) + '_棚番号.xlsx'
                return self.reply(200, ishikari_shelves.build_xlsx(state['data'], use_template=False),
                                  'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                                  {'Content-Disposition': "attachment; filename*=UTF-8''" + quote(filename)})
            if method == 'GET':
                state = ishikari_shelves.read_warehouse(c, key)
                return self.reply(200, {**state, 'can_edit': bool(can_write), 'warehouse': key,
                                        'name': ishikari_shelves.warehouse_name(c, key)})
            if not can_write: return self.reply(403, {'error':'棚番号の編集は主管理者・管理者が行います。'})
            if self.headers.get('X-Stock-Request')!='1': return self.reply(400, {'error':'画面からの操作だけを受け付けます。'})
            origin=self.headers.get('Origin') or ''
            if origin and origin not in ALLOWED_ORIGINS: return self.reply(403, {'error':'接続元を確認してください。'})
            try: n=int(self.headers.get('Content-Length') or 0)
            except ValueError: return self.reply(400, {'error':'送信内容を読めませんでした。'})
            if n <= 0 or n > 5_000_000: return self.reply(400, {'error':'送信内容の大きさを確認してください。'})
            try: body=json.loads(self.rfile.read(n).decode('utf-8'))
            except (json.JSONDecodeError, UnicodeDecodeError): return self.reply(400, {'error':'送信内容を読めませんでした。'})
            if not isinstance(body, dict): return self.reply(400, {'error':'送信内容を読めませんでした。'})
            try:
                if body.get('action') == 'rename':
                    renamed = ishikari_shelves.rename_warehouse(c, key, body.get('name'), user['name'])
                    state = ishikari_shelves.read_warehouse(c, key)
                    return self.reply(200, {**state, 'can_edit': True, 'warehouse': key, 'name': renamed['name']})
                if body.get('action') == 'delete':
                    return self.reply(200, ishikari_shelves.delete_warehouse(c, key))
                result = ishikari_shelves.save_warehouse(c, body.get('data'), body.get('version'), user['name'], key)
            except ishikari_shelves.ConflictError as e:
                return self.reply(409, {'error': str(e)})
            except ValueError as e:
                return self.reply(400, {'error': str(e)})
            return self.reply(200, {**result, 'can_edit': True, 'warehouse': key,
                                    'name': ishikari_shelves.warehouse_name(c, key)})
        finally:
            c.close()
    def serve_warehouse_catalog(self, method, user, can_write):
        """倉庫一覧。追加は編集できる人だけ。石狩倉庫2Fの表は作らない。"""
        import ishikari_shelves
        c = sqlite3.connect(DB, timeout=15, isolation_level=None)
        try:
            if method == 'GET':
                return self.reply(200, ishikari_shelves.list_warehouses(c))
            if method != 'POST':
                return self.reply(405, {'error':'使えない操作です。'})
            if not can_write:
                return self.reply(403, {'error':'棚番号の編集は主管理者・管理者が行います。'})
            if self.headers.get('X-Stock-Request') != '1':
                return self.reply(400, {'error':'画面からの操作だけを受け付けます。'})
            origin = self.headers.get('Origin') or ''
            if origin and origin not in ALLOWED_ORIGINS:
                return self.reply(403, {'error':'接続元を確認してください。'})
            try:
                n = int(self.headers.get('Content-Length') or 0)
            except ValueError:
                return self.reply(400, {'error':'送信内容を読めませんでした。'})
            if n <= 0 or n > 5_000_000:
                return self.reply(400, {'error':'送信内容の大きさを確認してください。'})
            try:
                body = json.loads(self.rfile.read(n).decode('utf-8'))
            except (json.JSONDecodeError, UnicodeDecodeError):
                return self.reply(400, {'error':'送信内容を読めませんでした。'})
            if not isinstance(body, dict):
                return self.reply(400, {'error':'送信内容を読めませんでした。'})
            try:
                created = ishikari_shelves.create_warehouse(c, body.get('name'), body.get('copy_from'), user['name'])
            except ValueError as e:
                return self.reply(400, {'error': str(e)})
            return self.reply(200, {**created, 'can_edit': True})
        finally:
            c.close()
    def serve_personal_note(self, save=False, shared=False):
        from auth import log
        from urllib.parse import parse_qs, urlsplit

        try:
            with connect() as c:
                if save:
                    c.execute('BEGIN IMMEDIATE')
                user = self.session_user(c)
                if not user or user['must_change']:
                    return self.reply(401, {'error': 'ログインし直してください。'})
                can_edit = not shared or has_owner_power(user)
                if shared and (not kintai.can_use_kintai(user) or (save and not can_edit)):
                    return self.reply(403, {'error': '連絡メモを操作する権限がありません。'})
                query = parse_qs(urlsplit(self.path).query)
                note_id = int(query.get('note', ['0'])[0])
                category_id = int(query.get('category', ['1'])[0]) if shared else 1
                if save:
                    length = int(self.headers.get('Content-Length') or 0)
                    if not 0 < length <= 256000:
                        raise ValueError('送信内容を確認してください。')
                    data = json.loads(self.rfile.read(length))
                    if not isinstance(data, dict):
                        raise ValueError('送信内容を確認してください。')
                    if shared:
                        if note_id and data.get('new_category') is not None:
                            raise ValueError('新しいカテゴリには新規メモを登録してください。')
                        category_id = personal_notes.contact_category(c, category_id, data.get('new_category'))
                    result = personal_notes.save(c, user, data, shared, category_id, note_id)
                    if shared:
                        log(c, user, '連絡メモを更新', 'マーク管理')
                    else:
                        log(c, user, '個人メモを更新', f'user:{user["id"]}')
                else:
                    if shared:
                        personal_notes.contact_category(c, category_id)
                    result = personal_notes.get(c, user, shared, category_id, note_id)
                if shared:
                    result.update(can_edit=can_edit, category_id=category_id, categories=personal_notes.categories(c))
            return self.reply(200, result, headers={'Cache-Control': 'no-store'})
        except (json.JSONDecodeError, UnicodeError):
            return self.reply(400, {'error': '送信内容を確認してください。'})
        except ValueError as error:
            return self.reply(400, {'error': str(error)})
        except sqlite3.Error:
            return self.reply(503, {'error': 'メモを処理できませんでした。'})

    def serve_personal_formats(self, save=False):
        try:
            with connect() as c:
                if save:
                    c.execute('BEGIN IMMEDIATE')
                user = self.session_user(c)
                if not user or user['must_change']:
                    return self.reply(401, {'error': 'ログインし直してください。'})
                if user['role'] not in ('owner', 'sales'):
                    return self.reply(403, {'error': 'この権限では書式を使えません。'})
                if save:
                    size = int(self.headers.get('Content-Length', '0'))
                    if not 0 < size <= 4_000_000:
                        raise ValueError('保存内容が多すぎます。')
                    data = json.loads(self.rfile.read(size))
                    if not isinstance(data, dict) or data.get('userId') != user['id']:
                        return self.reply(409, {'error': '利用者が変わりました。書式を開き直してください。'})
                    code, result = personal_formats.save(c, user['id'], data)
                else:
                    code, result = 200, personal_formats.load(c, user['id'])
            return self.reply(code, result)
        except (ValueError, TypeError) as error:
            return self.reply(400, {'error': str(error)})
        except sqlite3.Error:
            return self.reply(503, {'error': '書式を処理できませんでした。'})

    def reject_subcontractor_access(self, path, method='GET'):
        with closing(connect()) as c:
            user=self.session_user(c)
        if not subcontractors.is_subcontractor_user(user):
            return None
        must_change=bool(user['must_change'])
        if path=='/' and not must_change:
            return self.reply(302, b'', 'text/plain; charset=utf-8', {'Location': '/cleaning-sort'})
        if subcontractors.factory_path_allowed(path, method, must_change):
            return None
        if path.startswith('/api/'):
            return self.reply(403, {'error':'この操作は利用できません。'})
        return self.reply(403, 'この画面は利用できません。', 'text/plain; charset=utf-8')

    def customer_account_now(self):
        with connect() as c:
            return customer_accounts.session_account(self, c)

    def reject_customer_access(self, path, method='GET'):
        account = self.customer_account_now()
        self.customer_account = account
        if not account:
            return None
        if customer_portal.path_allowed(path, method, True):
            return None
        if path.startswith('/api/'):
            return self.reply(403, {'error':'この操作は利用できません。'})
        return self.reply(302, b'', 'text/plain; charset=utf-8', {'Location': '/request-web'})

    def serve_customer_login_file(self, path):
        files = {
            '/request-web-login': 'request-web-login.html',
            '/request-web-login.html': 'request-web-login.html',
            '/request-web-login.js': 'request-web-login.js',
            '/request-web-login.css': 'request-web-login.css',
        }
        name = files.get(path)
        if not name:
            return None
        f = ROOT / name
        if not f.is_file():
            return self.reply(404, {'error':'見つかりません。'})
        kind = {'html':'text/html; charset=utf-8','js':'text/javascript; charset=utf-8','css':'text/css; charset=utf-8'}[f.suffix[1:]]
        return self.reply(200, f.read_bytes(), kind)

    def serve_customer_get(self, path):
        account = getattr(self, 'customer_account', None)
        login_file = self.serve_customer_login_file(path)
        if login_file is not None:
            if account and path in ('/request-web-login', '/request-web-login.html'):
                return self.reply(302, b'', 'text/plain; charset=utf-8', {'Location': '/request-web'})
            return login_file
        if path in ('/fonts.css',) or customer_portal.font_file(path) or path in ('/logo.jpg', '/favicon.png'):
            return None
        if not account:
            return None
        if path == '/api/customer-me':
            return self.reply(200, customer_accounts.public_session(account), headers={'Cache-Control':'no-store'})
        if path in ('/request-web', '/request-web.html', '/request-web.css', '/request-web.js', '/request-web-rental-status.js', '/web-request-extras.js', '/desk-history.js', '/customer-data.js', '/customer-directory.js', '/request-organizations.js', '/workspace-switcher.js', '/workspace-switcher.css', '/mascots.png', '/request-building.png'):
            files = {
                '/request-web':'request-web.html', '/request-web.html':'request-web.html',
                '/request-web.css':'request-web.css', '/request-web.js':'request-web.js',
                '/request-web-rental-status.js':'request-web-rental-status.js',
                '/web-request-extras.js':'web-request-extras.js', '/desk-history.js':'desk-history.js',
                '/customer-data.js':'customer-data.js', '/customer-directory.js':'customer-directory.js',
                '/request-organizations.js':'request-organizations.js',
                '/workspace-switcher.js':'workspace-switcher.js', '/workspace-switcher.css':'workspace-switcher.css',
                '/mascots.png':'mascots.png', '/request-building.png':'request-building.png',
            }
            f = ROOT / files[path]
            if not f.is_file():
                return self.reply(404, {'error':'not found'})
            data = f.read_bytes()
            if files[path] == 'request-web.html':
                data = inject_request_web_asset_versions(data)
                text = data.decode('utf-8')
                if 'data-customer-session="1"' not in text.split('<html', 1)[-1][:80]:
                    text = text.replace('<html lang="ja">', '<html lang="ja" data-customer-session="1">', 1)
                data = text.encode('utf-8')
            kinds = {'html':'text/html; charset=utf-8','js':'text/javascript; charset=utf-8','css':'text/css; charset=utf-8','jpg':'image/jpeg','png':'image/png'}
            return self.reply(200, data, kinds[f.suffix[1:]])
        if customer_portal.photo_path(path):
            with connect() as c:
                if not customer_portal.photo_allowed(c, STOCK_DB, account, int(path.rsplit('/',1)[1])):
                    return self.reply(404, {'error':'写真がありません。'})
                found = web_request_product_display.photo(c, int(path.rsplit('/',1)[1]))
            if not found: return self.reply(404, {'error':'写真がありません。'})
            return self.reply(200, found[0], found[1], {'Content-Disposition':'inline', 'Content-Security-Policy':"default-src 'none'; img-src 'self' data:; sandbox"})
        if path == '/api/web-request/rental-status':
            with connect() as c:
                try:
                    from urllib.parse import urlparse as _rs_up, parse_qs as _rs_pq
                    qs={k:v[0] for k,v in _rs_pq(_rs_up(self.path).query).items()}
                    qs.pop('account_id', None); qs.pop('preview_account', None); qs.pop('page_id', None); qs.pop('preview_page', None); qs.pop('preview_customer', None)
                    import web_request_rental_status as rental_status
                    user = customer_portal.dummy_user()
                    if qs.get('barcode'):
                        return self.reply(200, rental_status.lookup_barcode(c, STOCK_DB, RENTAL_DB, CLEANING_SORT_DB, user, qs, customer_account=account), headers={'Cache-Control':'no-store'})
                    return self.reply(200, rental_status.listing(c, STOCK_DB, RENTAL_DB, CLEANING_SORT_DB, user, qs, customer_account=account), headers={'Cache-Control':'no-store'})
                except PermissionError as e: return self.reply(403, {'error':str(e)})
                except ValueError as e: return self.reply(400, {'error':str(e)})
                except sqlite3.Error: return self.reply(503, {'error':'貸与状況を読み取れません。'})
        if path == '/api/web-request/requests':
            with connect() as c:
                try:
                    from urllib.parse import urlparse as _wr_up, parse_qs as _wr_pq
                    rid=_wr_pq(_wr_up(self.path).query).get('id',[None])[0]
                    return self.reply(200, customer_portal.get_request(c, STOCK_DB, account, rid) if rid else customer_portal.listing(c, STOCK_DB, account))
                except PermissionError as e: return self.reply(403, {'error':str(e)})
                except ValueError as e: return self.reply(400, {'error':str(e)})
                except sqlite3.Error: return self.reply(503, {'error':'依頼を読み取れません。'})
        if path == '/api/web-request/settings':
            with connect() as c:
                try:
                    state = customer_portal.scoped_state(c, STOCK_DB, account)
                    state['localTerms']={k:local_terms.get(k) for k in ('wr.default.part','wr.default.name') if local_terms.get(k)}
                    return self.reply(200, state)
                except PermissionError as e: return self.reply(403, {'error':str(e)})
                except ValueError as e: return self.reply(400, {'error':str(e)})
                except sqlite3.Error: return self.reply(503, {'error':'在庫の顧客・商品を読み取れません。先に在庫管理を確認してください。'})
        return None

    def serve_customer_post(self, route):
        account = getattr(self, 'customer_account', None)
        if route == '/api/customer-login':
            with connect() as c:
                try:
                    n=int(self.headers.get('Content-Length') or 0)
                    if not 0<n<=4000: raise ValueError('送信内容を確認してください。')
                    d=json.loads(self.rfile.read(n))
                    if not isinstance(d, dict): raise ValueError('送信内容を確認してください。')
                    code, body = customer_accounts.login(self, c, d)
                    c.commit()
                    return self.reply(code, body)
                except (ValueError, TypeError) as e:
                    return self.reply(400, {'error': str(e)})
        if not account:
            return None
        if route == '/api/customer-logout':
            with connect() as c:
                code, body = customer_accounts.logout(self, c)
                c.commit()
                return self.reply(code, body)
        if route == '/api/web-request/requests':
            with connect() as c:
                try:
                    n = int(self.headers.get('Content-Length') or 0)
                    if n < 1 or n > 2000000: raise ValueError('送信内容を確認してください。')
                    d = json.loads(self.rfile.read(n))
                    if not isinstance(d, dict): raise ValueError('送信内容を確認してください。')
                    if d.get('action') == 'create':
                        return self.reply(200, customer_portal.create_request(c, STOCK_DB, account, d.get('request') if isinstance(d.get('request'), dict) else {}))
                    if d.get('action') == 'cancel':
                        return self.reply(200, customer_portal.cancel_request(c, STOCK_DB, account, d))
                    return self.reply(403, {'error':'この操作は利用できません。'})
                except PermissionError as e: return self.reply(403, {'error':str(e)})
                except ValueError as e: return self.reply(400, {'error':str(e)})
                except sqlite3.Error: return self.reply(503, {'error':'保存できませんでした。'})
        if route == '/api/web-request/settings':
            with connect() as c:
                try:
                    n = int(self.headers.get('Content-Length') or 0)
                    if n < 1 or n > 200000: raise ValueError('送信内容を確認してください。')
                    d = json.loads(self.rfile.read(n))
                    if not isinstance(d, dict): raise ValueError('送信内容を確認してください。')
                    return self.reply(200, customer_portal.settings_post(c, STOCK_DB, account, d))
                except PermissionError as e: return self.reply(403, {'error':str(e)})
                except ValueError as e: return self.reply(400, {'error':str(e)})
                except sqlite3.Error: return self.reply(503, {'error':'設定を読み取れません。'})
        return self.reply(403, {'error':'この操作は利用できません。'})

    def do_GET(self):
        if self.headers.get('Host') not in ALLOWED_HOSTS: return self.reply(403, {'error':'接続先アドレスを確認してください。'})
        path=self.path.split('?')[0]
        blocked_customer=self.reject_customer_access(path, 'GET')
        if blocked_customer: return blocked_customer
        customer_handled=self.serve_customer_get(path)
        if customer_handled is not None: return customer_handled
        blocked=self.reject_subcontractor_access(path, 'GET')
        if blocked: return blocked
        if path == '/workspace-config.js':
            return self.reply(200, workspace_config.browser_script().encode('ascii'), 'text/javascript; charset=utf-8')
        if path == '/local-terms.js':
            with connect() as c:
                u = self.session_user(c)
            script = local_terms.browser_script() if u and not u['must_change'] else 'window.LOCAL_TERMS={};'
            return self.reply(200, script.encode('ascii'), 'text/javascript; charset=utf-8', {'Cache-Control': 'no-store'})
        if path == '/mobile-root-certificate.cer':
            # Only the public CA certificate is downloadable, never TLS keys.
            certificate = ROOT / 'tls' / 'trial-root.cer'
            if not certificate.is_file():
                return self.reply(404, {'error': '証明書がありません。管理者に確認してください。'})
            return self.reply(200, certificate.read_bytes(), 'application/x-x509-ca-cert', {
                'Content-Disposition': 'attachment; filename="instruction-desk-root.cer"',
            })
        if path in ('/rental','/rental/uniforms','/rental/wearers','/rental/transfers','/rental/transfer-schedules','/rental/rental-fees','/rental/data-view','/rental/app.js','/rental/style.css','/api/rental/catalog','/api/rental/records','/api/rental/organization','/api/rental/wearer_roster','/api/rental/wearer_roster.xlsx','/api/rental/wearer_transfers','/api/rental/wearer_transfer_process','/api/rental/wearer_transfer_plan','/api/rental/unit_transfer_lookup','/api/rental/rental_fees','/api/rental/rental_fee_customers','/api/rental/rental_invoice','/api/rental/delivery_view','/api/rental/delivery_view.xlsx','/api/rental/exchanges','/api/rental/barcode-product'):return self.serve_rental(path)
        if path=='/inbound-outbound':
            return self.reply(302, b'', 'text/plain; charset=utf-8', {'Location': '/cleaning-sort'})
        if path in ('/cleaning-sort','/cleaning-sort/outbound','/factory-flags','/cleaning-sort/returns','/cleaning-sort/barcode-delete','/cleaning-sort/deleted-data','/cleaning-sort/delivery-slips','/api/cleaning-sort/history','/api/cleaning-sort/match','/api/cleaning-sort/confirmations','/api/cleaning-sort/group-inbound','/api/cleaning-sort/inbound-customer','/api/cleaning-sort/outbound-customer','/api/cleaning-sort/outbound-compare','/api/cleaning-sort/unconfirmed-inbound','/api/cleaning-sort/customers','/api/cleaning-sort/sites','/api/cleaning-sort/departments','/api/cleaning-sort/returns','/api/cleaning-sort/barcode-delete','/api/cleaning-sort/delivery-slips','/api/cleaning-sort/delivery-slip','/api/cleaning-sort/delivery-slip-override','/api/cleaning-sort/customer-delivery-flags','/api/cleaning-sort/exchanges','/api/factory-flags','/api/factory-flags/lookup','/api/factory-flags/history'):return self.serve_cleaning_sort(path)
        if path == '/api/contact-note': return self.serve_personal_note(shared=True)
        if path == '/api/personal-formats': return self.serve_personal_formats()
        if path == '/api/personal-note': return self.serve_personal_note()
        if path=='/api/subcontractors':
            with connect() as c:
                u=self.session_user(c)
                if not u or u['must_change'] or not (u['role']=='owner' or u['manage']):
                    return self.reply(403, {'error':'利用者管理の権限が必要です。'})
                subcontractors.schema(c)
                return self.reply(200, {'rows': subcontractors.listing(c)}, headers={'Cache-Control':'no-store'})
        if path=='/api/customer-accounts':
            with connect() as c:
                u=self.session_user(c)
                if not u or u['must_change'] or not (u['role']=='owner' or u['manage']):
                    return self.reply(403, {'error':'主管理者・管理者だけが利用できます。'})
                try: return self.reply(200, customer_accounts.state(c, STOCK_DB))
                except sqlite3.Error: return self.reply(503, {'error':'顧客情報を読み取れません。在庫管理を確認してください。'})
        if path=='/inventory' or path.startswith('/inventory/'): return self.serve_inventory('GET')
        if path == '/api/customer-data':return self.serve_customer_data()
        if path == '/api/customer-directory':return self.serve_customer_directory()
        if re.fullmatch(r'/api/web-request/product-photo/\d+', path):
            with connect() as c:
                u = self.session_user(c)
                if not (web_requests.can_open(u) or rental_management.can_open(u)):
                    return self.reply(403, {'error':'主管理者・管理者・担当者だけが利用できます。'})
                found = web_request_product_display.photo(c, int(path.rsplit('/',1)[1]))
            if not found: return self.reply(404, {'error':'写真がありません。'})
            return self.reply(200, found[0], found[1], {'Content-Disposition':'inline', 'Content-Security-Policy':"default-src 'none'; img-src 'self' data:; sandbox"})
        if path == '/api/web-request/rental-status':
            with connect() as c:
                u = self.session_user(c)
                if not web_requests.can_open(u):
                    return self.reply(403, {'error':'主管理者・管理者・担当者だけが利用できます。'})
                try:
                    from urllib.parse import urlparse as _rs_up, parse_qs as _rs_pq
                    qs={k:v[0] for k,v in _rs_pq(_rs_up(self.path).query).items()}
                    import web_request_rental_status as rental_status
                    if qs.get('barcode'):
                        return self.reply(200, rental_status.lookup_barcode(c, STOCK_DB, RENTAL_DB, CLEANING_SORT_DB, u, qs), headers={'Cache-Control':'no-store'})
                    return self.reply(200, rental_status.listing(c, STOCK_DB, RENTAL_DB, CLEANING_SORT_DB, u, qs), headers={'Cache-Control':'no-store'})
                except PermissionError as e: return self.reply(403, {'error':str(e)})
                except ValueError as e: return self.reply(400, {'error':str(e)})
                except sqlite3.Error: return self.reply(503, {'error':'貸与状況を読み取れません。'})
        if path == '/api/web-request/requests':
            with connect() as c:
                u = self.session_user(c)
                if not web_requests.can_open(u):
                    return self.reply(403, {'error':'主管理者・管理者・担当者だけが利用できます。'})
                try:
                    from urllib.parse import urlparse as _wr_up, parse_qs as _wr_pq
                    rid=_wr_pq(_wr_up(self.path).query).get('id',[None])[0]
                    return self.reply(200, web_request_entries.get(c, STOCK_DB, u, rid) if rid else web_request_entries.listing(c, STOCK_DB, u))
                except PermissionError as e: return self.reply(403, {'error':str(e)})
                except ValueError as e: return self.reply(400, {'error':str(e)})
                except sqlite3.Error: return self.reply(503, {'error':'在庫の顧客・商品を読み取れません。先に在庫管理を確認してください。'})
        if path == '/api/web-request/settings':
            with connect() as c:
                u = self.session_user(c)
                if not web_requests.can_open(u):
                    return self.reply(403, {'error':'主管理者・管理者・担当者だけが利用できます。'})
                try:
                    from urllib.parse import urlparse as _org_urlparse, parse_qs as _org_parse_qs
                    qs=_org_parse_qs(_org_urlparse(self.path).query)
                    account_id=qs.get('account_id',[None])[0]
                    page_id=qs.get('page_id',[None])[0]
                    preview_customer=qs.get('preview_customer',[None])[0]
                    state=web_requests.state(
                        c, STOCK_DB, u,
                        int(account_id) if account_id is not None else None,
                        page_id,
                        int(preview_customer) if preview_customer is not None else None,
                    )
                    if isinstance(state, dict):
                        state['localTerms']={k:local_terms.get(k) for k in ('wr.default.part','wr.default.name') if local_terms.get(k)}
                        if account_id is None and page_id is None and preview_customer is None:
                            state['deliveryFlags']=web_request_delivery_flags.state(c, CLEANING_SORT_DB, u, state)
                    return self.reply(200, state)
                except PermissionError as e: return self.reply(403, {'error':str(e)})
                except ValueError as e: return self.reply(400, {'error':str(e)})
                except sqlite3.Error: return self.reply(503, {'error':'在庫の顧客・商品を読み取れません。先に在庫管理を確認してください。'})
        if path == '/api/name-label/release-notes':
            return self.reply(200, name_setup.release_notes(DATA))
        if path == '/name-label/release-notes':
            return self.reply(200, name_setup.release_notes_html(DATA).encode('utf-8'), 'text/html; charset=utf-8')
        if path.startswith('/api/') and migration.is_busy() and path != '/api/me':
            return self.reply(503, {'error':'移行処理の実行中です。完了するまで操作を待ってください。'})
        if path == '/api/name-source/v1/rows':
            with connect() as c:
                code, data, hdrs = name_source.api_v1_rows(self, c)
            return self.reply(code, data, headers=hdrs)
        if path == '/api/migration/split-export':
            try:
                from urllib.parse import urlparse as _up, parse_qs as _pq
                cat = (_pq(_up(self.path).query).get('category') or [''])[0]
                with connect() as c:
                    u = self.session_user(c)
                    migration.owner_guard(u)
                    actor = {'id': u['id'], 'name': u['name'], 'login': u['login']}
                dest, manifest = split_backup.export_category(cat, DATA, actor=actor)
                _split_audit(actor, '分割バックアップ作成', f"{manifest['label']} {dest.name}")
                return self.reply_file(200, dest, 'application/zip', {'Content-Disposition': f'attachment; filename="{dest.name}"'})
            except (migration.MigrationError, split_backup.SplitBackupError) as e:
                return self.reply(403 if '主管理者' in str(e) or 'ログイン' in str(e) else 400, {'error': str(e)})
            except Exception:
                import traceback; traceback.print_exc()
                return self.reply(500, {'error': 'バックアップを作成できませんでした。'})
        if path == '/api/migration/export':
            try:
                with connect() as c:
                    u = self.session_user(c)
                    migration.owner_guard(u)
                dest, manifest = migration.build_export_zip(DATA)
                # Stream from disk (copy remains under data/backups); avoid loading whole ZIP into RAM.
                return self.reply_file(200, dest, 'application/zip', {
                    'Content-Disposition': f'attachment; filename="{dest.name}"',
                    'X-Migration-Created-At': str(manifest.get('createdAt') or ''),
                })
            except migration.MigrationError as e:
                return self.reply(403 if '主管理者' in str(e) or 'ログイン' in str(e) else 400, {'error': str(e)})
            except OSError as e:
                return self.reply(400, {'error': migration.oserror_message(e, '移行用バックアップの作成')})
            except Exception:
                return self.reply(500, {'error': '移行用バックアップを作成できませんでした。'})
        if path.startswith('/api/'):
            with connect() as c: result=self.auth_get(path,c)
            if result is not None: return self.reply(*result)
        if path.startswith('/api/processed-stats'):
            allowed = self.user['role'] in ('owner', 'floor3') or bool(_flag(self.user, 'manage')) or bool(_flag(self.user, 'overview')) or bool(_flag(self.user, 'mark_kintai'))
            if not allowed:
                return self.reply(403, {'error': '権限がありません。マーク管理の利用権限が必要です。'})
            try:
                import processed_stats
                force = 'refresh=1' in self.path
                data = processed_stats.get_stats(force_refresh=force)
                return self.reply(200, data)
            except Exception as e:
                return self.reply(500, {'error': f'集計エラー: {e}'})
        if path.startswith('/api/barcode-delivery/customers'):
            allowed = self.user['role'] in ('owner', 'floor', 'floor2', 'floor3') or bool(_flag(self.user, 'manage')) or bool(_flag(self.user, 'overview'))
            if not allowed:
                return self.reply(403, {'error': '権限がありません。現場または管理者権限が必要です。'})
            try:
                import barcode_delivery
                from urllib.parse import parse_qs, urlparse
                qs = parse_qs(urlparse(self.path).query)
                q = qs.get('q', [''])[0].strip()
                dtype = qs.get('type', ['all'])[0].strip()
                car = qs.get('car', [''])[0].strip()
                weekday = qs.get('weekday', [''])[0].strip()
                try:
                    limit = int(qs.get('limit', ['500'])[0])
                except ValueError:
                    limit = 500
                try:
                    offset = int(qs.get('offset', ['0'])[0])
                except ValueError:
                    offset = 0
                result = barcode_delivery.get_delivery_customers_list(q=q, delivery_type=dtype, car=car, weekday=weekday, limit=limit, offset=offset)
                return self.reply(200, result)
            except Exception as e:
                return self.reply(500, {'error': f'顧客一覧取得エラー: {e}'})
        if path == '/api/barcode-delivery/sync':
            allowed = self.user['role'] in ('owner', 'floor', 'floor2', 'floor3') or bool(_flag(self.user, 'manage')) or bool(_flag(self.user, 'overview'))
            if not allowed:
                return self.reply(403, {'error': '権限がありません。'})
            try:
                import barcode_delivery
                result = barcode_delivery.sync_customers_from_mdb()
                return self.reply(200, result)
            except Exception as e:
                return self.reply(500, {'error': f'同期エラー: {e}'})
        if path.startswith('/api/barcode-delivery'):
            allowed = self.user['role'] in ('owner', 'floor', 'floor2', 'floor3') or bool(_flag(self.user, 'manage')) or bool(_flag(self.user, 'overview'))
            if not allowed:
                return self.reply(403, {'error': '権限がありません。現場または管理者権限が必要です。'})
            try:
                import barcode_delivery
                from urllib.parse import parse_qs, urlparse
                qs = parse_qs(urlparse(self.path).query)
                code = qs.get('code', [''])[0].strip()
                result = barcode_delivery.lookup_barcode(code, include_product=qs.get('product', [''])[0] == '1')
                return self.reply(200, result)
            except Exception as e:
                return self.reply(500, {'error': f'バーコード照会エラー: {e}'})
        if path == '/api/picking-sort/audit-log':
            if self.user['role'] != 'owner':
                return self.reply(403, {'error': '権限がありません。'})
            try:
                return self.reply(200, {'entries': picking_sorter.read_sort_audit()})
            except Exception as e:
                return self.reply(*_picking_sort_failure(e, '履歴を取得できませんでした。'))
        if path in ('/api/picking-sort/preview', '/api/picking-sort/format-xlsx'):
            if self.user['role'] not in ('owner', 'floor3') and not _flag(self.user, 'manage') and not _flag(self.user, 'overview'):
                return self.reply(403, {'error': '権限がありません。現場３または主管理者が利用できます。'})
            if path == '/api/picking-sort/format-xlsx':
                try:
                    return self.reply(
                        200, picking_sorter.preview_ishikari_format(),
                        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                        {'Content-Disposition': 'attachment; filename="picking-list-format.xlsx"'},
                    )
                except Exception as e:
                    return self.reply(*_picking_sort_failure(e, '書式を取得できませんでした。'))
            try:
                return self.reply(200, load_picking_sort_preview())
            except Exception as e:
                return self.reply(*_picking_sort_failure(e, 'プレビューを取得できませんでした。'))
        if path=='/api/picking' or path.startswith('/api/picking/'):
            try:
                with connect() as c: result=picking.handle(self,c,path,None,can_access)
                return self.reply(*result)
            except (ValueError,TypeError,KeyError) as e: return self.reply(400,{'error':str(e)})
        if path in ('/api/templates','/api/templates/admin'):
            with connect() as c: result=templates.handle(self,c,path)
            return self.reply(*result)
        if path == '/api/address-labels/web-barcode':
            if self.user['role'] not in ('owner', 'floor', 'floor2', 'floor3'):
                return self.reply(403, {'error': 'バーコードで宛名を作成する権限がありません。'})
            from urllib.parse import parse_qs, urlparse
            import unicodedata
            raw = parse_qs(urlparse(self.path).query).get('code', [''])[0]
            code = unicodedata.normalize('NFKC', str(raw or ''))
            for ch in '\u2010\u2011\u2012\u2013\u2014\u2015\u2212\u30fc\uff0d\uff70':
                code = code.replace(ch, '-')
            code = code.strip().lstrip('*').rstrip('*').strip()
            if not code:
                return self.reply(404, {'error': 'このバーコードの指示書が見つかりません。'})
            found = None
            with connect() as c:
                for r in c.execute('SELECT * FROM orders ORDER BY id DESC'):
                    payload = json.loads(r['payload'])
                    number = order_number(r, payload)
                    if number and number == code:
                        found = payload
                        found_number = number
                        break
            if not found:
                return self.reply(404, {'error': 'このバーコードの指示書が見つかりません。'})
            # 現場2・現場3は指示書一覧を見られないが、宛名バーコードと同じ権限で宛名項目だけ返す。
            if self.user['role'] not in ('floor2', 'floor3') and not can_access(self.user, found):
                return self.reply(404, {'error': 'このバーコードの指示書が見つかりません。'})
            return self.reply(200, {
                'found': True,
                'customer': found.get('customer', '') or '',
                'department': found.get('department', '') or '',
                'management': found.get('management', '') or '',
                'employee': found.get('employee', '') or '',
                'number': found_number,
            })
        if path == '/api/address-labels/barcode':
            if self.user['role'] not in ('owner', 'floor', 'floor2', 'floor3'):
                return self.reply(403, {'error': 'バーコードで宛名を作成する権限がありません。'})
            from urllib.parse import parse_qs, urlparse
            import barcode_delivery
            code = parse_qs(urlparse(self.path).query).get('code', [''])[0].strip()
            result = barcode_delivery.lookup_barcode(code, include_management=True)
            if not result.get('found'):
                return self.reply(404, {'error': result.get('message') or 'バーコードが見つかりません。'})
            original_customer = result.get('customer', '')
            customer, department = barcode_delivery.split_address_department(original_customer, result.get('department', ''))
            return self.reply(200, {
                'customer': customer,
                'original_customer': original_customer,
                'department': department,
                'management': result.get('management', ''),
                'employee': result.get('person', ''),
            })
        if path=='/api/label-sets':
            with connect() as c: result=label_sets.handle(self,c,path)
            return self.reply(*result)
        if path=='/api/fixed-label-formats':
            with connect() as c: result=fixed_label_formats.handle(self,c,path)
            return self.reply(*result)
        if path=='/api/display-modes':
            with connect() as c: result=display_modes.handle_get(self,c)
            return self.reply(*result)
        if path=='/api/orders-list-seen':
            with connect() as c: result=user_list_seen.handle_get(self,c)
            return self.reply(*result)
        if path=='/api/ship-workers':
            if self.user['role'] not in ('owner','floor'): return self.reply(403,{'error':'出荷仕分けは現場と主管理者が使用します。'})
            with connect() as c:
                rows=kintai_crimp.workers(c)
            return self.reply(200,rows)
        if path=='/api/assignees':
            with connect() as c:
                rows=[{'id':r['id'],'name':r['name']} for r in c.execute("SELECT id,name FROM users WHERE active=1 AND role IN ('owner','sales') ORDER BY name")]
            return self.reply(200,rows)
        if path=='/api/orders':
            with connect() as c:
                user_names={r['id']:r['name'] for r in c.execute('SELECT id,name FROM users')}
                links=picking.request_links(c)
                rows=[]
                for r in c.execute('SELECT * FROM orders ORDER BY id DESC'):
                    item=present(r,self.user,user_names,c)
                    if not item: continue
                    extra=picking.order_extra(r['id'], json.loads(r['payload']), links)
                    item.update(extra)
                    rows.append(item)
            return self.reply(200,rows)
        if path in ('/api/shipments/xlsx','/api/shipment-list/xlsx','/api/shipment-contract/xlsx'):
            with connect() as c: result=shipping.export_book(self, c)
            return self.reply(*result)
        if path=='/api/shipment-org/xlsx':
            with connect() as c: result=shipment_org.export_book(self, c, STOCK_DB)
            return self.reply(*result)
        if path in ('/api/shipment-org','/api/shipment-org/options'):
            with connect() as c:
                result=shipment_org.search(self, c, STOCK_DB) if path=='/api/shipment-org' else shipment_org.options(self, c, STOCK_DB)
            return self.reply(*result)
        if path=='/api/shipment-org/barcode':
            from urllib.parse import parse_qs, urlparse
            code=(parse_qs(urlparse(self.path).query).get('code') or [''])[0]
            with connect() as c: result=shipment_org.lookup_barcode(self, c, RENTAL_DB, STOCK_DB, code)
            return self.reply(*result)
        if path in ('/api/shipments','/api/shipments/options','/api/shipment-list','/api/shipment-list/options','/api/shipment-contract','/api/shipment-contract/options'):
            with connect() as c:
                result=shipping.search(self, c) if path in ('/api/shipments','/api/shipment-list','/api/shipment-contract') else shipping.customers(self, c)
            return self.reply(*result)
        if path=='/api/placements' or path=='/api/placements/options' or re.fullmatch(r'/api/placements/\d+', path) or re.fullmatch(r'/api/placements/\d+/(thumb|image|original)', path) or re.fullmatch(r'/api/placements/\d+/history', path):
            with connect() as c:
                if path=='/api/placements': result=placement.search(self, c)
                elif path=='/api/placements/options': result=placement.customers(self, c)
                elif path.endswith('/history'): result=placement.history(self, c, int(path.split('/')[3]))
                elif re.fullmatch(r'/api/placements/\d+', path): result=placement.get(self, c, int(path.rsplit('/',1)[1]))
                else:
                    result=placement.send_file(self, c, int(path.split('/')[3]), path.endswith('/thumb'), path.endswith('/original'))
            if len(result)==3: return self.reply(result[0], result[1], result[2])
            return self.reply(*result)
        if path=='/api/placement-corrections':
            with connect() as c:
                result=placement.list_corrections(self, c)
            return self.reply(*result)
        if path in ('/api/name-labels/exe', '/api/name-labels/exe/info', '/api/name-labels/setup'):
            with connect() as c: u=self.session_user(c)
            try:
                if path.endswith('/info'):
                    name_exe.check_user(u)
                    owner=has_owner_power(u)
                    meta=name_exe.info(DATA)
                    setup=name_setup.info(DATA)
                    data={'exe': dict(meta) if meta else None, 'setup': dict(setup) if setup else None, 'canUpload': owner, 'maxBytes': name_setup.MAX_BYTES}
                    if data['exe']:
                        data['exe'].pop('sha256', None)
                        data['exe']['notes']=name_exe.current_notes(DATA)
                    if data['setup']:
                        data['setup'].pop('sha256', None)
                        data['setup']['notes']=name_setup.current_notes(DATA)
                    data['history']=name_setup.display_history(DATA)
                    data['notes']=name_setup.display_notes(DATA)
                    with connect() as c:
                        data['update']=name_exe.update_status(c, u, meta)
                        data['setupUpdate']=name_setup.update_status(c, u, setup)
                        if owner and meta: data['downloads']=name_exe.download_report(c, meta)
                    if owner: data['dropFolder']={'path': str(EXE_DROP_DIR), 'enabled': EXE_DROP_ENABLED, 'intervalSeconds': name_exe.DROP_INTERVAL}
                    return self.reply(200, data)
                if path.endswith('/setup'):
                    file, meta, disposition, ctype = name_setup.download(DATA, u)
                    with connect() as c: name_setup.record_download(c, u, meta)
                    return self.reply_file(200, file, ctype, {'Content-Disposition': disposition})
                file, meta, disposition = name_exe.download(DATA, u)
                with connect() as c: name_exe.record_download(c, u, meta)
            except name_exe.ExeError as e:
                return self.reply(e.status, {'error': e.message})
            return self.reply_file(200, file, 'application/vnd.microsoft.portable-executable', {'Content-Disposition': disposition})
        if path in ('/api/name-source', '/api/name-source/export', '/api/name-source/api-keys'):
            with connect() as c:
                if path == '/api/name-source':
                    result = name_source.list_rows(self, c)
                elif path == '/api/name-source/export':
                    result = name_source.export_excel(self, c)
                else:
                    result = name_source.list_api_keys(self, c)
            return self.reply(*result)
        if path == '/api/size-sheets/logs':
            from urllib.parse import parse_qs, urlparse
            raw_id = (parse_qs(urlparse(self.path).query).get('sheet_id') or [None])[0]
            with connect() as c:
                result = size_sheets.list_logs(self, c, raw_id)
            return self.reply(*result)
        if path == '/api/size-sheet-barcode/sheets':
            with connect() as c:
                user = self.session_user(c)
                if not user:
                    return self.reply(401, {'error': 'ログインしてから操作してください。'})
                self.user = user
                try:
                    catalog = rental_management.catalog(c, STOCK_DB, user)
                    result = size_sheet_barcode_issue.list_sheets(self, c, catalog)
                except PermissionError as e:
                    return self.reply(403, {'error': str(e)})
                except Exception:
                    import traceback
                    traceback.print_exc()
                    return self.reply(500, {'error': 'サイズ表の一覧を読み込めませんでした。'})
            return self.reply(*result)
        if path == '/api/size-sheets' or re.fullmatch(r'/api/size-sheets/\d+', path):
            try:
                with connect() as c:
                    if path == '/api/size-sheets':
                        result = size_sheets.list_sheets(self, c)
                    else:
                        result = size_sheets.get_sheet(self, c, int(path.rsplit('/', 1)[1]))
                return self.reply(*result)
            except Exception:
                import traceback
                traceback.print_exc()
                return self.reply(500, {'error': 'サイズ表を読み込めませんでした。'})
        if path == '/api/estimates' or re.fullmatch(r'/api/estimates/\d+', path):
            with connect() as c:
                if path == '/api/estimates':
                    result = estimates.list_estimates(self, c)
                else:
                    result = estimates.get_estimate(self, c, int(path.rsplit('/', 1)[1]))
            return self.reply(*result)
        if path=='/api/name-labels' or path.startswith('/api/name-labels/'):
            with connect() as c:
                if path=='/api/name-labels': result=names.search(self, c)
                elif path=='/api/name-labels/deleted': result=names.list_deleted(self, c)
                elif path.startswith('/api/name-labels/customers/'): result=names.customer(self, c, int(path.rsplit('/',1)[1]))
                elif path.startswith('/api/name-labels/formats/'): result=names.detail(self, c, int(path.rsplit('/',1)[1]))
                elif path.startswith('/api/name-labels/samples/'): result=names.send_sample(self, c, int(path.rsplit('/',1)[1]))
                else: result=404, {'error':'見つかりません。'}
            if len(result)==3: return self.reply(result[0], result[1], result[2])
            return self.reply(*result)
        if path=='/api/kintai' or path.startswith('/api/kintai/'):
            try:
                with connect() as c:
                    result=kintai.handle_get(self, c, path)
                return self.reply(*result)
            except (ValueError, TypeError, KeyError) as e:
                return self.reply(400, {'error': str(e)})
        if path.startswith('/api/history/'):
            try: oid=int(path.rsplit('/',1)[1])
            except ValueError: return self.reply(400,{'error':'番号が正しくありません。'})
            with connect() as c:
                order=c.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
                if not order or not can_access(self.user,json.loads(order['payload'])): return self.reply(404,{'error':'指示書が見つかりません。'})
                rows=[dict(r) for r in c.execute('SELECT at,action,actor,changes FROM history WHERE order_id=? ORDER BY id DESC',(oid,))]
            return self.reply(200,rows)
        if path in ('/kintai', '/kintai/attendance', '/kintai/register', '/kintai/summary', '/kintai/daily'):
            path = '/'
        files={'/contract-products.js':'contract-products.js','/customer-data.js':'customer-data.js','/workspace-switcher.js':'workspace-switcher.js','/workspace-switcher.css':'workspace-switcher.css','/customer-directory.js':'customer-directory.js','/customer-contracts':'request-web.html','/request-organizations.js':'request-organizations.js','/request-web':'request-web.html','/request-web.css':'request-web.css','/request-web.js':'request-web.js','/request-web-rental-status.js':'request-web-rental-status.js','/web-request-extras.js':'web-request-extras.js','/web-request-desk.js':'web-request-desk.js','/collection-days-import.js':'collection-days-import.js','/request-building.png':'request-building.png','/memos.js':'memos.js','/repair.js':'repair.js','/repair.css':'repair.css','/shipping.js':'shipping.js','/placement.js':'placement.js','/names.js':'names.js','/name-source.js':'name-source.js','/name-source.css':'name-source.css','/size-sheets.js':'size-sheets.js','/size-sheets.css':'size-sheets.css','/size-sheet-barcode-issue.js':'size-sheet-barcode-issue.js','/size-sheet-barcode-issue.css':'size-sheet-barcode-issue.css','/barcode-product-info.js':'barcode-product-info.js','/barcode-product-info.css':'barcode-product-info.css','/kintai.js':'kintai.js','/kintai-tot-attendance.js':'kintai-tot-attendance.js','/kintai-shift.js':'kintai-shift.js','/kintai-bihin.js':'kintai-bihin.js','/kintai-crimp.js':'kintai-crimp.js','/picking':'picking.html','/picking-history':'picking-history.html','/users':'users.html','/users.js':'users.js','/users.css':'users.css','/picking-history.js':'picking-history.js','/picking-board':'picking-board.html','/picking-board.js':'picking-board.js','/picking.js':'picking.js','/picking-route.js':'picking-route.js','/picking.css':'picking.css','/':'index.html','/personal-formats.js':'personal-formats.js','/app.js':'app.js','/work-batches.js':'work-batches.js','/picking-sort.js':'picking-sort.js','/processed-stats.js':'processed-stats.js','/barcode-delivery.js':'barcode-delivery.js','/barcode-label.js':'barcode-label.js','/style.css':'style.css','/account.js':'account.js','/account.css':'account.css','/users-admin.js':'users-admin.js','/view-as-banner.js':'view-as-banner.js','/view-as.css':'view-as.css','/box_ticket.js':'box_ticket.js','/fixed_label.js':'fixed_label.js','/handwrite_label.js':'handwrite_label.js','/label_paste.js':'label_paste.js','/sheet.js':'sheet.js','/sheet.css':'sheet.css','/display-mode.js':'display-mode.js','/display-mode.css':'display-mode.css','/desk-views.js':'desk-views.js','/desk-nav.js':'desk-nav.js','/desk-history.js':'desk-history.js','/desk-sidebar-float.js':'desk-sidebar-float.js','/desk-sidebar-float.css':'desk-sidebar-float.css','/sidebar-cards.css':'sidebar-cards.css','/org-diagram-height.js':'org-diagram-height.js','/logo.jpg':'logo.jpg','/favicon.png':'favicon.png','/mascots.png':'mascots.png','/general-admin.js':'general-admin.js','/general-admin.css':'general-admin.css'}
        if path=='/general-admin':
            with closing(connect()) as c:
                ga_user=self.session_user(c)
                if not ga_user:
                    return self.reply(401, 'ログインしてから総合管理を開いてください。', 'text/plain; charset=utf-8')
                if ga_user['must_change']:
                    return self.reply(403, '最初に仮パスワードを変更してください。', 'text/plain; charset=utf-8')
            files[path]='general-admin.html'
        if path in ('/customer-data.js', '/customer-directory.js', '/customer-contracts', '/request-organizations.js', '/collection-days-import.js', '/request-web', '/request-web.css', '/request-web.js', '/request-web-rental-status.js', '/request-building.png'):
            with closing(connect()) as c:
                request_user = self.session_user(c)
                if not request_user:
                    if path in ('/request-web', '/request-web.css', '/request-web.js', '/request-web-rental-status.js', '/request-building.png'):
                        return self.reply(302, b'', 'text/plain; charset=utf-8', {'Location': '/request-web-login'})
                    return self.reply(401, 'ログインしてからWEB依頼を開いてください。', 'text/plain; charset=utf-8')
                if not web_requests.can_open(request_user):
                    return self.reply(403, 'WEB依頼は主管理者・管理者・担当者だけが利用できます。', 'text/plain; charset=utf-8')
        if path.startswith('/uniform-templates/'):
            return self.serve_uniform_template(path)
        if path.startswith('/uniform-samples/'):
            return self.serve_uniform_sample(path)
        if path == '/desk-guide' or path.startswith('/desk-guide/'):
            return self.serve_desk_guide(path)
        if path in ('/mark-guide', '/mark-guide/video.mp4', '/mark-guide/demo.mp4',
                    '/mark-guide/shift.mp4', '/mark-guide/crimp.mp4', '/mark-guide/subtitles.vtt'):
            return self.serve_mark_guide(path)
        if path in ('/cleaning-sort.js', '/cleaning-sort.css', '/factory-flags.js', '/factory-flags.css', '/cleaning-sort-returns.js', '/cleaning-sort-barcode-delete.js', '/cleaning-sort-action-history.js', '/cleaning-sort-delivery-slips.js'):
            files[path] = path[1:]
        if path in ('/estimates', '/estimates.js', '/estimates.css'):
            with closing(connect()) as c:
                est_user = self.session_user(c)
                if not est_user:
                    return self.reply(401, 'ログインしてから見積管理を開いてください。', 'text/plain; charset=utf-8')
                if not estimates.can_open(est_user):
                    return self.reply(403, '見積管理は主管理者・営業管理者だけが利用できます。', 'text/plain; charset=utf-8')
            files[path] = 'estimates.html' if path == '/estimates' else path[1:]
        if path=='/customer-accounts':
            with connect() as c:
                u=self.session_user(c)
                if not u or u['must_change'] or not (u['role']=='owner' or u['manage']):
                    return self.reply(403, '主管理者・管理者だけが利用できます。', 'text/plain; charset=utf-8')
            return self.reply(302, b'', 'text/plain; charset=utf-8', {'Location': '/general-admin?page=users&tab=customers'})
        if path in ('/customer-accounts.js','/customer-accounts.css'):
            with connect() as c:
                u=self.session_user(c)
                if not u or u['must_change'] or not (u['role']=='owner' or u['manage']):
                    return self.reply(403, '主管理者・管理者だけが利用できます。', 'text/plain; charset=utf-8')
            files[path]=path[1:]
        if path == '/fonts.css':
            f = ROOT / 'fonts.css'
            if not f.is_file(): return self.reply(404, {'error': 'not found'})
            return self.reply(200, f.read_bytes(), 'text/css; charset=utf-8')
        if path.startswith('/fonts/'):
            rel = path[len('/fonts/'):]
            if not rel or '/' in rel or rel in ('.', '..') or '..' in rel:
                return self.reply(404, {'error': '見つかりません。'})
            f = (ROOT / 'fonts' / rel).resolve()
            root = (ROOT / 'fonts').resolve()
            if root not in f.parents and f != root:
                return self.reply(404, {'error': '見つかりません。'})
            if not f.is_file():
                return self.reply(404, {'error': '見つかりません。'})
            kinds = {'.woff2': 'font/woff2', '.txt': 'text/plain; charset=utf-8'}
            kind = kinds.get(f.suffix.lower())
            if not kind:
                return self.reply(404, {'error': '見つかりません。'})
            return self.reply(200, f.read_bytes(), kind)
        if path in files:
            f=local_assets.path(files[path]) if files[path] in local_assets.MOVED else ROOT/files[path]
            if not f.is_file(): return self.reply(404,{'error':'not found'})
            data=f.read_bytes()
            if files[path]=='request-web.html':
                data=inject_request_web_asset_versions(inject_view_as_assets(data))
            return self.reply(200,data,{'html':'text/html; charset=utf-8','js':'text/javascript; charset=utf-8','css':'text/css; charset=utf-8','jpg':'image/jpeg','png':'image/png'}[f.suffix[1:]])
        if path.startswith('/fixed-label/'):
            rel=path[len('/fixed-label/'):]
            if not rel or '/' in rel or rel in ('.','..') or '..' in rel:
                return self.reply(404,{'error':'見つかりません。'})
            f=(local_assets.LOCAL/'fixed-label'/rel).resolve()
            root=(local_assets.LOCAL/'fixed-label').resolve()
            if root not in f.parents and f!=root: return self.reply(404,{'error':'見つかりません。'})
            if not f.is_file(): return self.reply(404,{'error':'見つかりません。'})
            kinds={'jpg':'image/jpeg','jpeg':'image/jpeg','png':'image/png','pdf':'application/pdf'}
            kind=kinds.get(f.suffix[1:].lower())
            if not kind: return self.reply(404,{'error':'見つかりません。'})
            return self.reply(200,f.read_bytes(),kind)
        self.reply(404,{'error':'見つかりません。'})
    def do_POST(self):
        if self.headers.get('Host') not in ALLOWED_HOSTS: return self.reply(403, {'error':'接続先アドレスを確認してください。'})
        route=self.path.split('?')[0]
        blocked_customer=self.reject_customer_access(route, 'POST')
        if blocked_customer: return blocked_customer
        if route == '/api/customer-login' or getattr(self, 'customer_account', None):
            if self.headers.get('X-Desk-Request')!='1': return self.reply(403,{'error':'画面を再読み込みして操作してください。'})
            if self.headers.get('Origin') and self.headers['Origin'] not in ALLOWED_ORIGINS:
                return self.reply(403,{'error':'接続元を確認してください。'})
            handled=self.serve_customer_post(route)
            if handled is not None: return handled
        blocked_factory=self.reject_subcontractor_access(route, 'POST')
        if blocked_factory: return blocked_factory
        with connect() as c:
            blocked=self.reject_view_as_mutation(route, c)
            if blocked: return self.reply(*blocked)
        if route.startswith('/inventory/'):
            if migration.is_busy(): return self.reply(503, {'error':'移行処理の実行中です。完了するまで操作を待ってください。'})
            return self.serve_inventory('POST')
        if self.headers.get('X-Desk-Request')!='1': return self.reply(403,{'error':'画面を再読み込みして操作してください。'})
        if self.headers.get('Origin') and self.headers['Origin'] not in ALLOWED_ORIGINS:
            return self.reply(403,{'error':'接続元を確認してください。'})
        if migration.is_busy() and not route.startswith('/api/migration/'):
            return self.reply(503, {'error':'移行処理の実行中です。完了するまで操作を待ってください。'})
        if route == '/api/cleaning-sort/record':return self.serve_cleaning_sort(route, record=True)
        if route == '/api/cleaning-sort/cancel':return self.serve_cleaning_sort(route, cancel=True)
        if route == '/api/cleaning-sort/confirm':return self.serve_cleaning_sort(route, confirm=True)
        if route == '/api/cleaning-sort/group-inbound':return self.serve_cleaning_sort(route, group=True)
        if route == '/api/cleaning-sort/inbound-customer':return self.serve_cleaning_sort(route, customer=True)
        if route == '/api/cleaning-sort/outbound-customer':return self.serve_cleaning_sort(route, outbound_customer=True)
        if route == '/api/factory-flags/set':return self.serve_cleaning_sort(route, factory_set=True)
        if route == '/api/factory-flags/undo':return self.serve_cleaning_sort(route, undo_factory=True)
        if route == '/api/cleaning-sort/returns':return self.serve_cleaning_sort(route, mark_returned=True)
        if route == '/api/cleaning-sort/returns/undo':return self.serve_cleaning_sort(route, undo_return=True)
        if route == '/api/cleaning-sort/barcode-delete':return self.serve_cleaning_sort(route, mark_deleted=True)
        if route == '/api/cleaning-sort/barcode-delete/undo':return self.serve_cleaning_sort(route, undo_delete=True)
        if route == '/api/cleaning-sort/exchanges':return self.serve_cleaning_sort(route, exchange=True)
        if route == '/api/cleaning-sort/exchange-cancel':return self.serve_cleaning_sort(route, exchange_cancel=True)
        if route == '/api/cleaning-sort/customer-delivery-flags':return self.serve_cleaning_sort(route)
        if route == '/api/cleaning-sort/delivery-slip-override':return self.serve_cleaning_sort(route)
        if route == '/api/rental/save':return self.serve_rental(route,save=True)
        if route == '/api/rental/barcode-product':return self.serve_rental(route, barcode_product=True)
        if route in ('/api/size-sheet-barcode/preview', '/api/size-sheet-barcode/issue'):
            return self.serve_size_sheet_barcode(route)
        if route == '/api/rental/wearer_leave':return self.serve_rental(route,leave=True)
        if route == '/api/rental/wearer_leave_batch':return self.serve_rental(route,leave_batch=True)
        if route == '/api/rental/wearer_transfer':return self.serve_rental(route,transfer=True)
        if route == '/api/rental/wearer_transfer_batch':return self.serve_rental(route,transfer_batch=True)
        if route == '/api/rental/wearer_transfer_process':return self.serve_rental(route,transfer_process=True)
        if route == '/api/rental/wearer_transfer_plan':return self.serve_rental(route,transfer_plan=True)
        if route == '/api/rental/unit_transfer':return self.serve_rental(route,unit_transfer=True)
        if route == '/api/rental/unit_transfer_batch':return self.serve_rental(route,unit_transfer_batch=True)
        if route == '/api/rental/unit_return_batch':return self.serve_rental(route,unit_return_batch=True)
        if route == '/api/rental/rental_fees':return self.serve_rental(route,rental_fees=True)
        if route == '/api/rental/rental_fee_customers':return self.serve_rental(route,rental_fee_customers=True)
        if route == '/api/rental/rental_invoice':return self.serve_rental(route,rental_invoice=True)
        if route in ('/api/rental/legacy_import_preview','/api/rental/legacy_import','/api/rental/legacy_department_import_preview','/api/rental/legacy_department_import','/api/rental/idcode_import_preview','/api/rental/idcode_import'):return self.serve_rental(route,legacy=True)
        if route == '/api/rental/idcode-import/ignored-kids':return self.serve_rental(route)
        if route == '/api/rental/reset_wearers_units':return self.serve_rental(route, reset=True)
        if route == '/api/contact-note': return self.serve_personal_note(save=True, shared=True)
        if route == '/api/personal-formats': return self.serve_personal_formats(save=True)
        if route == '/api/personal-note': return self.serve_personal_note(save=True)
        if route == '/api/subcontractors':
            with connect() as c:
                u=self.session_user(c)
                if not u or u['must_change'] or not (u['role']=='owner' or u['manage']):
                    return self.reply(403, {'error':'利用者管理の権限が必要です。'})
                try:
                    n=int(self.headers.get('Content-Length') or 0)
                    if not 0<n<=200000: raise ValueError('送信内容を確認してください。')
                    d=json.loads(self.rfile.read(n))
                    subcontractors.schema(c)
                    action=d.get('action')
                    if action=='preview-import':
                        return self.reply(200, subcontractors.preview_import(c, d))
                    if action=='import':
                        result=subcontractors.import_codes(c, u, d)
                        c.commit()
                        return self.reply(200, result)
                    if action=='create':
                        result=subcontractors.create(c, u, d)
                        c.commit()
                        return self.reply(200, result)
                    if action=='update':
                        result=subcontractors.update(
                            c, u, d,
                            remap_auth=lambda old, new: cleaning_sort.remap_factory_auth_code(CLEANING_SORT_DB, old, new),
                        )
                        c.commit()
                        return self.reply(200, result)
                    if action=='reset':
                        result=subcontractors.reset_password(c, u, d)
                        c.commit()
                        return self.reply(200, result)
                    raise ValueError('操作を確認してください。')
                except ValueError as e:
                    return self.reply(400, {'error':str(e)})
        if route == '/api/customer-accounts':
            with connect() as c:
                u=self.session_user(c)
                if not u or u['must_change'] or not (u['role']=='owner' or u['manage']):
                    return self.reply(403, {'error':'主管理者・管理者だけが利用できます。'})
                try:
                    n=int(self.headers.get('Content-Length') or 0)
                    if not 0<n<=20000: raise ValueError('送信内容を確認してください。')
                    d=json.loads(self.rfile.read(n))
                    if not isinstance(d,dict): raise ValueError('送信内容を確認してください。')
                    result=customer_accounts.save(c,STOCK_DB,d,u)
                    c.commit()
                    return self.reply(200,result)
                except sqlite3.IntegrityError:
                    return self.reply(400, {'error':'このメールアドレスは既に登録されています。'})
                except (ValueError,TypeError) as e:
                    return self.reply(400, {'error':str(e)})
                except sqlite3.Error:
                    return self.reply(503, {'error':'保存できませんでした。顧客情報を確認してください。'})
        if route == '/api/customer-data':return self.serve_customer_data(save=True)
        if route == '/api/customer-directory':return self.serve_customer_directory(save=True)
        if route == '/api/web-request/product-display':
            with connect() as c:
                u = self.session_user(c)
                if not web_requests.can_open(u):
                    return self.reply(403, {'error':'主管理者・管理者・担当者だけが利用できます。'})
                try:
                    n = int(self.headers.get('Content-Length') or 0)
                    if n < 1 or n > 5000000: raise ValueError('写真は3MB以下の画像を選んでください。')
                    d = json.loads(self.rfile.read(n))
                    if not isinstance(d, dict): raise ValueError('送信内容を確認してください。')
                    if d.get('action') == 'order':
                        data = web_requests.state(c, STOCK_DB, u)
                        owned = {}
                        for h in data['handles']: owned.setdefault(h['customer_id'], set()).add(h['product_id'])
                        for x in data['customers']: owned.setdefault(x['id'], set())
                        return self.reply(200, {'ok': True, 'order': web_request_product_display.save_order(c, u, d, owned)})
                    if 'customer_id' in d and 'display_name' in d:
                        data = web_requests.state(c, STOCK_DB, u)
                        nested = customer_product_display.save_customer_request(c, u, d, data['handles'])
                        return self.reply(200, {'ok': True, 'customer_id': d.get('customer_id'), 'customerProductDisplay': nested})
                    product_ids = {p['id'] for p in web_requests.catalog(STOCK_DB)['products']}
                    return self.reply(200, {'ok': True, 'productId': d.get('product_id'), 'display': web_request_product_display.save(c, u, d, product_ids)})
                except PermissionError as e:
                    return self.reply(403, {'error':str(e)})
                except ValueError as e:
                    return self.reply(400, {'error':str(e)})
                except sqlite3.Error:
                    return self.reply(503, {'error':'保存できませんでした。在庫の商品を確認してください。'})
        if route == '/api/web-request/requests':
            with connect() as c:
                u = self.session_user(c)
                if not web_requests.can_open(u):
                    return self.reply(403, {'error':'主管理者・管理者・担当者だけが利用できます。'})
                try:
                    n = int(self.headers.get('Content-Length') or 0)
                    if n < 1 or n > 2000000: raise ValueError('送信内容を確認してください。')
                    d = json.loads(self.rfile.read(n))
                    if not isinstance(d, dict): raise ValueError('送信内容を確認してください。')
                    if d.get('action') == 'create': return self.reply(200, web_request_entries.create(c, STOCK_DB, u, d.get('request') if isinstance(d.get('request'), dict) else {}))
                    if d.get('action') == 'status': return self.reply(200, web_request_entries.set_status(c, STOCK_DB, u, d, RENTAL_DB))
                    if d.get('action') == 'cancel': return self.reply(200, web_request_entries.cancel(c, STOCK_DB, u, d))
                    raise ValueError('操作を確認してください。')
                except PermissionError as e: return self.reply(403, {'error':str(e)})
                except ValueError as e: return self.reply(400, {'error':str(e)})
                except sqlite3.Error: return self.reply(503, {'error':'保存できませんでした。'})
        if route == '/api/web-request/settings':
            with connect() as c:
                u = self.session_user(c)
                if not web_requests.can_open(u):
                    return self.reply(403, {'error':'主管理者・管理者・担当者だけが利用できます。'})
                try:
                    n = int(self.headers.get('Content-Length') or 0)
                    if n < 1 or n > web_request_body_limit(): raise ValueError('送信内容が大きすぎます。顧客台帳と商品マスタは、それぞれ15MB以下のファイルを選んでください。')
                    d = json.loads(self.rfile.read(n))
                    if not isinstance(d, dict): raise ValueError('送信内容を確認してください。')
                    if d.get('action')=='save_site_details' and 'deliveryFlag' in d:
                        return self.reply(200, web_request_delivery_flags.save(c, STOCK_DB, CLEANING_SORT_DB, d, u))
                    before=None
                    if d.get('action') in ('department_library','assign_department','save','publish','save_many','department_assignment_import','department_import') and d.get('customer_id'):
                        before=self._wearer_outside_snapshot(c,u,d.get('customer_id'))
                    result=web_requests.save(c, STOCK_DB, d, u)
                    if before is not None:
                        result=self._attach_wearer_target_mismatch(c,u,result,d.get('customer_id'),before)
                    return self.reply(200, result)
                except PermissionError as e:
                    return self.reply(403, {'error':str(e)})
                except ValueError as e:
                    return self.reply(400, {'error':str(e)})
                except (TypeError, KeyError):
                    return self.reply(400, {'error':'入力内容を確認してください。'})
                except sqlite3.Error:
                    return self.reply(503, {'error':'設定を保存できませんでした。在庫の登録を確認してください。'})
        if route=='/api/name-labels/exe':
            from urllib.parse import unquote
            with connect() as c: u=self.session_user(c)
            try:
                try: n=int(self.headers.get('Content-Length') or 0)
                except ValueError: raise name_exe.ExeError(400, '送信内容を読めませんでした。')
                raw_notes=self.headers.get('X-Exe-Notes')
                meta=name_exe.save(DATA, u, unquote(self.headers.get('X-File-Name') or ''), self.rfile, n, notes=unquote(raw_notes) if raw_notes is not None else None)
            except name_exe.ExeError as e:
                self.close_connection=True
                return self.reply(e.status, {'error': e.message})
            except OSError:
                return self.reply(500, {'error': 'exeを保存できませんでした。'})
            return self.reply(200, {'ok': True, 'exe': meta})
        if route=='/api/name-labels/setup':
            from urllib.parse import unquote
            with connect() as c: u=self.session_user(c)
            try:
                try: n=int(self.headers.get('Content-Length') or 0)
                except ValueError: raise name_exe.ExeError(400, '送信内容を読めませんでした。')
                raw_notes=self.headers.get('X-Exe-Notes')
                meta=name_setup.save(DATA, u, unquote(self.headers.get('X-File-Name') or ''), self.rfile, n, notes=unquote(raw_notes) if raw_notes is not None else None)
            except name_exe.ExeError as e:
                self.close_connection=True
                return self.reply(e.status, {'error': e.message})
            except OSError:
                return self.reply(500, {'error': '配布ファイルを保存できませんでした。'})
            return self.reply(200, {'ok': True, 'setup': {k: meta[k] for k in meta if k != 'sha256'}})
        if route=='/api/name-labels/exe/notes':
            with connect() as c: u=self.session_user(c)
            try:
                # 配布ファイルがあればそちらの更新内容、なければ既存 exe の更新内容
                target = name_setup if name_setup.info(DATA) else name_exe
                target.check_user(u, upload=True)
                try:
                    n=int(self.headers.get('Content-Length') or 0)
                    if n>200000: raise ValueError
                    d=json.loads(self.rfile.read(n) or b'{}')
                    if not isinstance(d,dict): raise ValueError
                except ValueError: raise name_exe.ExeError(400, '送信内容を読めませんでした。')
                notes=target.set_notes(DATA, u, d.get('notes', ''))
            except name_exe.ExeError as e:
                return self.reply(e.status, {'error': e.message})
            return self.reply(200, {'ok': True, 'notes': notes, 'history': target.history(DATA)})
        try:
            n=int(self.headers.get('Content-Length','0'))
            limit=400000000 if route in ('/api/migration/split-restore','/api/migration/split-inspect') else 80000000 if route in ('/api/migration/inspect','/api/migration/restore') else 14000000 if route in ('/api/placements','/api/placements/save','/api/placements/edit','/api/placements/restore-image','/api/name-labels','/api/name-labels/save','/api/name-source/import','/api/name-source/import-json','/api/size-sheets/save','/api/size-sheets/xlsx','/api/size-sheets/import-preview','/api/size-sheets/import-save') else 12000000 if route in ('/api/shipments/import','/api/shipment-list/import','/api/shipment-contract/import') else 9000000 if route in ('/api/templates/import',) else 1000000
            if route == '/api/kintai/leave-balance': limit=15000000
            if n>limit: raise ValueError('データが大きすぎます。')
            d=json.loads(self.rfile.read(n))
            if not isinstance(d,dict): raise ValueError('入力内容を確認してください。')
            if route in ('/api/migration/split-inspect','/api/migration/split-restore'):
                upload = None
                try:
                    with connect() as c:
                        u = self.session_user(c)
                        migration.owner_guard(u)
                        actor = {'id': u['id'], 'name': u['name'], 'login': u['login']}
                    raw = d.get('data')
                    if not isinstance(raw, str) or not raw:
                        raise split_backup.SplitBackupError('バックアップZIPを選んでください。')
                    with tempfile.NamedTemporaryFile(prefix='split-upload-', suffix='.zip', delete=False) as tmp:
                        tmp.write(base64.b64decode(raw))
                        upload = Path(tmp.name)
                    if route == '/api/migration/split-inspect':
                        return self.reply(200, split_backup.inspect(upload, DATA, d.get('category')))
                    if d.get('confirm') is not True:
                        raise split_backup.SplitBackupError('復元するには、置き換えることに同意してください。')
                    result = split_backup.restore_category(
                        upload, DATA, actor=actor, expect_category=d.get('category') or None,
                        prepare_stock=lambda p: stockdesk().prepare(Path(p), 'desk'))
                    _split_audit(actor, '分割バックアップ復元', f"{result['label']}（ZIP作成 {result.get('sourceCreatedAt') or '-'}）")
                    if result['category'] == 'users':
                        self.cookie = ['desk_session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0',
                                       'desk_gate=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0']
                    return self.reply(200, result)
                except (migration.MigrationError, split_backup.SplitBackupError) as e:
                    msg = str(e)
                    return self.reply(403 if ('主管理者' in msg or 'ログイン' in msg) else 400, {'error': msg})
                except Exception:
                    import traceback; traceback.print_exc()
                    return self.reply(500, {'error': '復元処理でエラーが発生しました。復元前の安全バックアップは data/backups にあります。'})
                finally:
                    if upload:
                        try: upload.unlink()
                        except OSError: pass
            if route in ('/api/migration/inspect','/api/migration/restore'):
                try:
                    with closing(connect()) as c:
                        with c:
                            u = self.session_user(c)
                            migration.owner_guard(u)
                            actor = {'id': u['id'], 'name': u['name'], 'login': u['login']}
                    raw = d.get('data')
                    if not isinstance(raw, str) or not raw:
                        raise migration.MigrationError('移行用ZIPを選んでください。')
                    name = str(d.get('filename') or '')
                    if name and not name.lower().endswith('.zip'):
                        raise migration.MigrationError('移行用ZIP（.zip）を選んでください。')
                    try:
                        blob = base64.b64decode(raw)
                    except Exception as e:
                        raise migration.MigrationError('ZIPを読めませんでした。') from e
                    with tempfile.NamedTemporaryFile(prefix='mig-upload-', suffix='.zip', delete=False) as tmp:
                        tmp.write(blob)
                        upload = Path(tmp.name)
                    try:
                        if route == '/api/migration/inspect':
                            summary, _manifest = migration.inspect_zip(
                                upload, DATA,
                                user_map=d.get('userMap'),
                                name_assignee_overrides=d.get('nameAssigneeOverrides'),
                            )
                            return self.reply(200, summary)
                        if d.get('confirm') is not True:
                            raise migration.MigrationError('復元するには、業務データを置き換えることに同意してください。')
                        result = migration.restore_from_zip(
                            DATA, upload, actor=actor, user_map=d.get('userMap'),
                            name_assignee_overrides=d.get('nameAssigneeOverrides'),
                        )
                        # Force client re-login.
                        self.cookie = [
                            'desk_session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0',
                            'desk_gate=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0',
                        ]
                        return self.reply(200, result)
                    finally:
                        try: upload.unlink()
                        except OSError: pass
                except migration.MigrationError as e:
                    msg = str(e)
                    status = 403 if ('主管理者' in msg or 'ログイン' in msg) else 400
                    return self.reply(status, {'error': msg})
                except Exception:
                    import traceback
                    traceback.print_exc()
                    return self.reply(500, {'error': '復元処理でエラーが発生しました。詳しい原因をdata/startup.logに記録しました。'})
            with connect() as c:
                c.execute('BEGIN IMMEDIATE')
                result=self.auth_post(route,d,c)
            if result is not None: return self.reply(*result)
            if route=='/api/picking-sort/self-test':
                if self.user['role'] != 'owner':
                    return self.reply(403, {'error': '権限がありません。'})
                try:
                    return self.reply(200, picking_sorter.run_self_test((d.get('pattern') or '').strip()))
                except ValueError:
                    return self.reply(400, {'error': 'テストの種類を確認してください。'})
                except Exception as e:
                    return self.reply(*_picking_sort_failure(e, 'テストを実行できませんでした。'))
            if route=='/api/picking-sort/execute':
                if self.user['role'] not in ('owner', 'floor3') and not _flag(self.user, 'manage') and not _flag(self.user, 'overview'):
                    return self.reply(403, {'error': '権限がありません。現場３または主管理者が利用できます。'})
                try:
                    custom_ishikari = (d.get('custom_ishikari_file') or '').strip() or None
                    custom_report = (d.get('custom_report_file') or '').strip() or None
                    def _sort_context():
                        with closing(stockdesk().stock.connect(STOCK_DB)) as stock_conn:
                            customer_readings = dict(stock_conn.execute(
                                "SELECT name, kana FROM customers WHERE kana <> ''"
                            ).fetchall())
                        with connect() as rc:
                            route_rank = picking.route_rank(rc)
                        return customer_readings, route_rank
                    customer_readings, route_rank = picking_sorter.call_with_retry(_sort_context)
                    data = picking_sorter.execute_sort(
                        custom_ishikari_file=custom_ishikari,
                        custom_report_file=custom_report,
                        processed_date=d.get('processed_date'),
                        customer_readings=customer_readings,
                        route_rank=route_rank,
                        barcode_loader=_merge_queue_pending,
                        barcode_marker=_merge_queue_mark,
                    )
                    return self.reply(200, data)
                except Exception as e:
                    return self.reply(*_picking_sort_failure(e, '仕分けを実行できませんでした。'))
            if route.startswith('/api/picking/') or route.startswith('/api/carry-input/'):
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    result=picking.handle(self,c,route,d,can_access)
                return self.reply(*result)
            if route.startswith('/api/templates/'):
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    result=templates.handle(self,c,route,d)
                return self.reply(*result)
            if route.startswith('/api/label-sets/'):
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    result=label_sets.handle(self,c,route,d)
                return self.reply(*result)
            if route.startswith('/api/fixed-label-formats/'):
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    result=fixed_label_formats.handle(self,c,route,d)
                return self.reply(*result)
            if self.path=='/api/display-modes':
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    result=display_modes.handle_post(self,c,d)
                return self.reply(*result)
            if self.path=='/api/orders-list-seen':
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    result=user_list_seen.handle_post(self,c,d)
                return self.reply(*result)
            if self.path=='/api/ship': return self.reply(*ship_order(self,d))
            if self.path=='/api/orders/flags': return self.reply(*tune_flags(self,d))
            if self.path=='/api/orders/debug': return self.reply(*debug_flags(self,d))
            if self.path=='/api/orders/printed': return self.reply(*mark_printed(self,d))
            if self.path=='/api/orders/print-flag': return self.reply(*print_flag(self,d))
            if self.path=='/api/orders/status-flag': return self.reply(*status_flag(self,d))
            if self.path=='/api/orders/complete': return self.reply(*complete_shipped(self,d))
            if self.path=='/api/orders/floor-progress': return self.reply(*floor_progress(self,d))
            if self.path=='/api/orders/due-confirm': return self.reply(*due_confirm(self,d))
            if self.path in ('/api/shipments','/api/shipments/save','/api/shipments/import','/api/shipment-list','/api/shipment-list/save','/api/shipment-list/import','/api/shipment-contract','/api/shipment-contract/save','/api/shipment-contract/import'):
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    try:
                        if self.path in ('/api/shipments/import','/api/shipment-list/import','/api/shipment-contract/import'):
                            raw=d.get('data')
                            if not isinstance(raw,str): raise ValueError('Excelファイル（.xlsx）を選んでください。')
                            name=str(d.get('filename') or '')
                            if name and not name.lower().endswith('.xlsx'): raise ValueError('Excelファイル（.xlsx）を選んでください。')
                            try: blob=base64.b64decode(raw)
                            except ValueError: raise ValueError('Excelファイル（.xlsx）を選んでください。')
                            result=shipping.import_book(self, c, blob, allow_missing=d.get('allowMissing') is True)
                        else:
                            result=shipping.create(self, c, d) if self.path in ('/api/shipments','/api/shipment-list','/api/shipment-contract') else shipping.update(self, c, d)
                    except ValueError as e:
                        return self.reply(400, {'error':str(e)})
                return self.reply(*result)
            if self.path in ('/api/placements','/api/placements/save','/api/placements/edit','/api/placements/restore-image'):
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    try:
                        if self.path=='/api/placements': result=placement.create(self, c, d)
                        elif self.path=='/api/placements/save': result=placement.update(self, c, d)
                        elif self.path=='/api/placements/edit': result=placement.save_overlay(self, c, d)
                        else: result=placement.restore_image(self, c, d)
                    except ValueError as e:
                        return self.reply(400, {'error':str(e)})
                return self.reply(*result)
            if self.path in ('/api/placement-corrections','/api/placement-corrections/status'):
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    try:
                        result=placement.create_correction(self, c, d) if self.path=='/api/placement-corrections' else placement.update_correction(self, c, d)
                    except ValueError as e:
                        return self.reply(400, {'error':str(e)})
                return self.reply(*result)
            if self.path=='/api/name-labels/review':
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    result=names.name_review.action(self,c,d)
                return self.reply(*result)
            if self.path in ('/api/name-labels','/api/name-labels/save'):
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    result=names.create(self, c, d) if self.path=='/api/name-labels' else names.update(self, c, d)
                return self.reply(*result)
            if self.path.startswith('/api/name-source/'):
                handlers={'/api/name-source/save':name_source.save_cell,'/api/name-source/add':name_source.add_row,
                    '/api/name-source/add-bigname':name_source.add_bigname_row,
                    '/api/name-source/add-dept-name-pair':name_source.add_dept_name_pair_row,
                    '/api/name-source/add-dept-name-pair35':name_source.add_dept_name_pair35_row,
                    '/api/name-source/set-layout':name_source.set_layout,
                    '/api/name-source/delete':name_source.delete_row,'/api/name-source/import':name_source.import_excel,
                    '/api/name-source/import-json':name_source.import_json,
                    '/api/name-source/diff':name_source.diff,'/api/name-source/apply':name_source.apply,
                    '/api/name-source/api-keys/create':name_source.create_api_key,
                    '/api/name-source/api-keys/revoke':name_source.revoke_api_key}
                fn=handlers.get(self.path)
                if not fn: return self.reply(404, {'error':'見つかりません。'})
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    try:
                        result=fn(self, c, d)
                    except Exception:
                        c.rollback()
                        raise
                    if result[0]!=200: c.rollback()
                return self.reply(*result)
            if self.path in ('/api/size-sheets/save', '/api/size-sheets/delete', '/api/size-sheets/xlsx', '/api/size-sheets/import-preview', '/api/size-sheets/import-save'):
                if self.path == '/api/size-sheets/xlsx':
                    result = size_sheets.export_xlsx(self, None, d)
                    return self.reply(*result)
                if self.path == '/api/size-sheets/import-preview':
                    result = size_sheets.import_preview(self, None, d)
                    return self.reply(*result)
                prepared_import = None
                if self.path == '/api/size-sheets/import-save':
                    prepared_import = size_sheets.prepare_import_save(self, d)
                    if prepared_import[0] != 200:
                        return self.reply(*prepared_import)
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    try:
                        if self.path == '/api/size-sheets/save':
                            result = size_sheets.save_sheet(self, c, d)
                        elif self.path == '/api/size-sheets/import-save':
                            result = size_sheets.save_sheet(self, c, prepared_import[1])
                        else:
                            result = size_sheets.delete_sheet(self, c, d)
                    except Exception:
                        c.rollback()
                        raise
                    if result[0] != 200:
                        c.rollback()
                return self.reply(*result)
            if self.path in ('/api/estimates/save', '/api/estimates/delete'):
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    try:
                        result = estimates.save_estimate(self, c, d) if self.path == '/api/estimates/save' else estimates.delete_estimate(self, c, d)
                    except Exception:
                        c.rollback()
                        raise
                    if result[0] != 200:
                        c.rollback()
                return self.reply(*result)
            if self.path=='/api/name-labels/delete':
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    result=names.soft_delete(self, c, d)
                return self.reply(*result)
            if self.path=='/api/name-labels/restore':
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    result=names.restore(self, c, d)
                return self.reply(*result)
            if self.path=='/api/kintai/import' or self.path.startswith('/api/kintai/'):
                kintai_path=self.path.split('?')[0]
                try:
                    with connect() as c:
                        c.execute('BEGIN IMMEDIATE')
                        result=kintai.handle_post(self, c, kintai_path, d)
                    return self.reply(*result)
                except (ValueError, TypeError, KeyError) as e:
                    return self.reply(400, {'error': str(e)})
                except Exception:
                    # 勤怠APIは汎用の容量案内に落とさず、入力保持を明示する（本文・氏名はログに出さない）
                    import logging
                    logging.getLogger('instruction-desk').exception('kintai api error path=%s', kintai_path)
                    if kintai_path == '/api/kintai/shift/xlsx':
                        return self.reply(500, {'error': 'シフト表のExcelを出力できませんでした。保存はしていません。'})
                    if kintai_path in (
                        '/api/kintai/shift',
                        '/api/kintai/shift/default-order',
                        '/api/kintai/shift/work-memos',
                    ):
                        return self.reply(500, {'error': 'シフト表を保存できませんでした。入力内容はそのまま残しています。しばらくして再度お試しください。'})
                    if kintai_path in (
                        '/api/kintai/bihin',
                        '/api/kintai/bihin/items',
                        '/api/kintai/bihin/items/delete',
                        '/api/kintai/bihin/items/restore',
                        '/api/kintai/bihin/vendors',
                        '/api/kintai/bihin/order/settings',
                        '/api/kintai/bihin/order/prepare',
                        '/api/kintai/bihin/order/cancel',
                        '/api/kintai/bihin/orders',
                    ):
                        return self.reply(500, {'error': '備品棚卸を保存できませんでした。入力内容はそのまま残しています。しばらくして再度お試しください。'})
                    return self.reply(500, {'error': '勤怠の処理に失敗しました。入力内容はそのまま残しています。しばらくして再度お試しください。'})
            if self.path == '/api/orders/post-ready':
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    current = self.session_user(c)
                    if not current or current['must_change']:
                        return self.reply(401, {'error': 'ログインし直してください。'})
                    if current['role'] in ('floor', 'floor2', 'floor3', 'warehouse'):
                        return self.reply(403, {'error': 'この権限では指示書を投函できません。'})
                    if not isinstance(d, dict):
                        raise ValueError('投函する指示書を選んでください。')
                    code, result = post_ready_orders(c, current, d.get('orders'), datetime.now().isoformat(timespec='seconds'))
                return self.reply(code, result)
            if self.path!='/api/orders': return self.reply(404,{'error':'見つかりません。'})
            payload=validate(d); now=datetime.now().isoformat(timespec='seconds')
            payload.pop('authorId',None); payload.pop('authorName',None)
            with connect() as c:
                c.execute('BEGIN IMMEDIATE')
                current=self.session_user(c)
                if not current or current['must_change']: return self.reply(401,{'error':'ログインし直してください。'})
                if current['role'] in ('floor2','floor3','warehouse'): return self.reply(403,{'error':'この権限では指示書を変更できません。'})
                if current['role']=='floor': return self.reply(403,{'error':'現場の指示書は閲覧専用です。変更は営業担当者に依頼してください。'})
                if d.get('id'):
                    old=c.execute('SELECT * FROM orders WHERE id=?',(d['id'],)).fetchone()
                    if not old: return self.reply(404,{'error':'指示書が見つかりません。'})
                    if old['version']!=d.get('version'): return self.reply(409,{'error':'別の画面で更新されました。一覧を更新して開き直してください。入力内容は画面に残っています。'})
                    previous=json.loads(old['payload'])
                    if not can_access(current,previous): return self.reply(404,{'error':'指示書が見つかりません。'})
                    payload['authorId']=previous.get('authorId'); payload['authorName']=previous.get('authorName')
                    if previous.get('printedAt'):
                        payload['printedAt']=previous['printedAt']; payload['printedBy']=previous.get('printedBy','')
                    else:
                        payload.pop('printedAt',None); payload.pop('printedBy',None)
                    for key in ('shipWorkerId','shipWorker','shipMethod','shipMethodNote','shippedAt','barcodeScanAt','barcodeScanBy','barcodeScanById','stockScanAt','stockScanBy','stockScanById','setScanAt','setScanBy','setScanById'):
                        if previous.get(key) not in (None,''): payload[key]=previous[key]
                        else: payload.pop(key,None)
                    reattach_line_ids(payload.get('items') if isinstance(payload.get('items'), list) else [], previous.get('items'))
                    keep_due(payload, previous)
                    reconcile_shortages(payload)
                    refresh_due_for_mark(payload, previous)
                    apply_charge(c,payload,previous,current,False)
                    set_posting_fields(payload, previous, current, now)
                    fix_received_and_number(c,payload,previous,d['id'])
                    before=previous['status']
                    if current['role']!='floor' and payload['status']!='下書き': check_posting(payload)
                    if current['role']=='floor':
                        if before=='下書き': return self.reply(403,{'error':'現場から下書きは操作できません。'})
                        if {k:v for k,v in payload.items() if k not in ('status','authorId','authorName','assigneeId','assigneeName')}!={k:v for k,v in previous.items() if k not in ('status','authorId','authorName','assigneeId','assigneeName')}: return self.reply(403,{'error':'現場の権限では作業状況のみ変更できます。'})
                    if before!='下書き' and payload['status']=='下書き': raise ValueError('投函後は下書きに戻せません。')
                    if previous.get('webRequestId') and not payload.get('webRequestId'): payload['webRequestId']=previous['webRequestId']
                    c.execute('UPDATE orders SET version=version+1,payload=? WHERE id=?',(json.dumps(payload,ensure_ascii=False),d['id']))
                    oid=d['id']; action='内容を更新' if before==payload['status'] else f"{before} → {payload['status']}"
                else:
                    if current['role']=='floor': return self.reply(403,{'error':'指示書の作成は営業・主管理者が行えます。'})
                    previous={}
                    for key in DUE_KEYS: payload.pop(key, None)
                    ensure_line_ids(payload.get('items') if isinstance(payload.get('items'), list) else [])
                    payload['authorId']=current['id']; payload['authorName']=current['name']
                    apply_charge(c,payload,previous,current,True)
                    set_posting_fields(payload, previous, current, now)
                    fix_received_and_number(c,payload,previous,None)
                    if payload['status']!='下書き': check_posting(payload)
                    cur=c.execute('INSERT INTO orders(version,payload) VALUES(1,?)',(json.dumps(payload,ensure_ascii=False),)); oid=cur.lastrowid; action='下書きを作成' if payload['status']=='下書き' else '新規作成・投函'
                if payload.get('webRequestId'): web_request_entries.link(c, payload['webRequestId'], oid, current, RENTAL_DB)
                if payload.get('postingReady') and not previous.get('postingReady'):
                    action = '投函待ちに保存'
                elif previous.get('postingReady') and payload['status'] == '下書き' and not payload.get('postingReady'):
                    action = '編集中に戻す'
                changes={k:{'before':previous.get(k),'after':payload.get(k)} for k in sorted(set(previous)|set(payload)) if k not in ('authorId','authorName','assigneeId','assigneeName') and previous.get(k)!=payload.get(k)}
                if 'shortages' in changes: changes['shortages']={'before':shortage_text(previous.get('shortages')),'after':shortage_text(payload.get('shortages'))}
                c.execute('INSERT INTO history(order_id,at,action,actor_id,actor,changes) VALUES(?,?,?,?,?,?)',(oid,now,action,current['id'],f"{current['name']} ({current['login']})",json.dumps(changes,ensure_ascii=False)))
                result=record(c.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone())
            self.reply(200,result)
        except (ValueError,TypeError,KeyError) as e: self.reply(400,{'error':str(e)})
        except Exception: self.reply(500,{'error':'保存できませんでした。保存場所の空き容量や接続を確認してください。'})

def exe_drop_settings():
    """統合ネームラベルexeの置き場フォルダ。環境変数 > network.json > 既定（アプリ直下 name-label-exe-drop）。"""
    path=os.environ.get('NAME_LABEL_EXE_DROP') or CONFIG.get('nameLabelExeDrop') or str(ROOT/'name-label-exe-drop')
    flag=os.environ.get('NAME_LABEL_EXE_DROP_ENABLED')
    enabled=(flag.strip().lower() not in ('0','false','no','off','')) if flag is not None else bool(CONFIG.get('nameLabelExeDropEnabled', True))
    return Path(path), enabled
EXE_DROP_DIR, EXE_DROP_ENABLED = exe_drop_settings()

def _migrate_local_terms():
    """Fill customer words when the database already exists. Counts only."""
    try:
        import local_terms_extract
        result = local_terms_extract.migrate()
        print('local-terms', result, flush=True)
        return result or {}
    except Exception as e:
        print('local-terms migrate failed:', type(e).__name__, flush=True)
        return {}

def _migrate_kintai_tot_staff():
    """Fill kintai_tot_staff when the database already exists. Counts only."""
    try:
        import kintai_tot_staff_extract
        result = kintai_tot_staff_extract.migrate()
        print('kintai-tot-staff', result, flush=True)
        return result or {}
    except Exception as e:
        print('kintai-tot-staff migrate failed:', type(e).__name__, flush=True)
        return {}

if __name__=='__main__':
    try: print('local-assets', local_assets.migrate(), flush=True)
    except Exception as e: print('local-assets migrate failed:', type(e).__name__, flush=True)
    _migrate_local_terms()
    _migrate_kintai_tot_staff()
    initialize()
    try:
        with connect() as c:
            print('name-source-name-id', name_source.backfill_name_ids(c), flush=True)
    except Exception as e:
        print('name-source-name-id backfill failed:', type(e).__name__, flush=True)
    # A new database is created inside initialize(); fill it on this same start.
    again = _migrate_local_terms()
    _migrate_kintai_tot_staff()
    if again.get('added'):
        with connect() as c:
            names.apply_customer_term_fixes(c, DATA)
    if EXE_DROP_ENABLED:
        name_exe.DropWatcher(DATA, EXE_DROP_DIR, log=lambda m: print(m, flush=True)).start()
        print(f'統合ネームラベルexeの置き場: {EXE_DROP_DIR}', flush=True)
    server=ThreadingHTTPServer((BIND_HOST,PORT),Handler)
    if CONFIG.get('tls'):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(ROOT / 'tls/server.crt', ROOT / 'tls/server.key')
        server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
    print(f'{SCHEME}://127.0.0.1:{PORT}',flush=True)
    if '--open' in sys.argv: threading.Timer(.5,lambda:webbrowser.open(f'{SCHEME}://127.0.0.1:{PORT}')).start()
    server.serve_forever()
