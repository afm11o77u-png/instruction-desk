#!/usr/bin/env python3
"""クリーニング仕分けの動作確認用データを作る・元に戻す。

  py -3 -X utf8 tools/seed_cleaning_sort_demo.py [--inbound 30] [--outbound 20]
      [--demo-flags 60] [--demo-returns 60] [--demo-deletes 60]
      [--demo-inbound-customers 5] [--demo-inbound-points 30] [--demo-inbound-days 3]
      [--demo-delivery 1] [--no-existing]
  py -3 -X utf8 tools/seed_cleaning_sort_demo.py restore

既存バーコードについては件数とエラーの種類だけを表示する。
"""
from __future__ import annotations

import argparse
import contextlib
import io
import itertools
import json
import logging
import os
import random
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import warnings
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
STOCK_ROOT = ROOT / 'stock-desk'
if str(STOCK_ROOT) not in sys.path:
    sys.path.append(str(STOCK_ROOT))

DB_NAMES = ('cleaning_sort.sqlite3', 'rental.sqlite3', 'stock.sqlite3', 'instructions.sqlite3')
BACKUP_RE = re.compile(r'^backup-demo-(\d{8}-\d{6})(?:-(\d+))?$')
SIDECARS = ('-wal', '-shm', '-journal')
MANIFEST = 'manifest.json'

# 実在の利用者の範囲選択に触れないよう、確認用の利用者IDを使う。
USER = dict(id=-9001, name='確認用データ作成', role='owner', manage=1, must_change=0)

CUSTOMER_NAME = 'テスト顧客'
CUSTOMER_CODE = 'TEST-DEMO'
COMPANY_ID = 'demo-cleaning-company'
SITES = (('demo-cleaning-site-a', 'テスト拠点A'), ('demo-cleaning-site-b', 'テスト拠点B'))
PRODUCT_CODE = 'DEMO-0001'
PRODUCT_NAME = 'テスト制服'
SIZE = 'M'
CONTRACT_KEY = 'demo-cleaning-contract'
DEPARTMENTS = (('demo-cleaning-dep-a', 'テスト部署A'), ('demo-cleaning-dep-b', 'テスト部署B'))
WEARERS = (
    ('DEMO-E01', 'テスト太郎', 0),
    ('DEMO-E02', 'テスト花子', 0),
    ('DEMO-E03', 'テスト次郎', 1),
    ('DEMO-E04', 'テスト三郎', 1),
)
FLAG_STATES = ('履歴無し', '工場入荷', '客先', '染み抜き', '染み抜き完了', '修理中', '修理完了', '破損交換')


def demo_code(number):
    return 'DEMO%05d' % number


DEMO_CODE_RE = re.compile(r'^DEMO\d{5,}$')
DEMO_COUNT = 60
CONTRACT_QTY = 17
SLIP_CODES = [demo_code(i) for i in range(15, 17)]
OPEN_CODES = [demo_code(17)]
FIXED_CODES = SLIP_CODES + OPEN_CODES
# 拠点A・Bが交互になる着用者の割り当て順。
WEARER_ORDER = (0, 2, 1, 3)


def is_demo_code(code):
    return bool(DEMO_CODE_RE.match(code or ''))


# 未確定の入荷の確認用。既定は既存の貸与バーコード、--no-existing では架空顧客を使う。
INBOUND_CUSTOMERS = 5
INBOUND_POINTS = 30
INBOUND_DAYS = 3
INBOUND_STATES = ('full', 'half', 'confirmed')
INBOUND_SITES = ('本社', '支店')
INBOUND_DEPARTMENTS = ('営業部', '総務部')
INBOUND_WEARERS = ('一郎', '二郎', '三郎', '四郎', '五郎', '花子', '春子', '夏子', '秋子', '冬子')
INBOUND_PRODUCTS = (
    ('DEMO-IN01', 'デモ作業着上衣', ('S', 'M', 'L', 'LL', '3L')),
    ('DEMO-IN02', 'デモ作業着ズボン', ('S', 'M', 'L', 'LL', '3L')),
    ('DEMO-IN03', 'デモポロシャツ', ('S', 'M', 'L', 'LL')),
    ('DEMO-IN04', 'デモ白衣', ('M', 'L', 'LL', '3L')),
    ('DEMO-IN05', 'デモエプロン', ('F',)),
)
INBOUND_CONTRACT_QTY = 3
INBOUND_CODE_RE = re.compile(r'^DEMOIN\d{5,}$')


def inbound_code(number):
    return 'DEMOIN%05d' % number


def is_inbound_code(code):
    return bool(INBOUND_CODE_RE.match(code or ''))


# 納品書発行の確認用。接頭辞は既存の DEMO / DEMOIN と重ねない。
DELIVERY_CODE_RE = re.compile(r'^DEMODL\d{5,}$')
DELIVERY_PAGE_ITEMS = 14
DELIVERY_DAYS = 4
DELIVERY_PRODUCT = ('DEMO-DL01', 'デモ納品制服', 'M')
DELIVERY_FACTORIES = (
    ('DEMOF1', 'デモ工場1'),
    ('DEMOF2', 'デモ工場2'),
)
# sites: (拠点名, 部署名 or '', 担当 'company'|'factory1'|'factory2'|'own', 複写 or None, 点数)
# 担当が company のときは拠点フラグを置かず、会社と同じ扱いにする。
DELIVERY_COMPANIES = (
    dict(
        code='DEMO-DL01', name='デモ納品A', sites=(
            ('本社', '営業部', 'factory1', 1, 2),
            ('支店', '', 'company', None, DELIVERY_PAGE_ITEMS),
            ('倉庫', '', 'factory2', 0, 2),
        ),
        company_flag=('', 1),
        batches=(
            dict(day=0, category='', service='レンタル', sites=(0, 1, 2)),
        ),
    ),
    dict(
        code='DEMO-DL02', name='デモ納品B', sites=(
            ('本社', '', 'company', None, 2),
            ('支店', '', 'own', 1, 2),
        ),
        company_flag=('factory1', 1),
        batches=(
            dict(day=1, category='リース', service='リース', sites=(0,)),
            dict(day=1, category='CL', service='CL', sites=(1,)),
        ),
    ),
    dict(
        code='DEMO-DL03', name='デモ納品C', sites=(),
        company_flag=('', 1),
        batches=(
            dict(day=2, category='レンタル', service='レンタル', sites=()),
            dict(day=2, category='', service='レンタル', sites=()),
        ),
        plain_points=2,
    ),
    dict(
        code='DEMO-DL04', name='デモ納品D', sites=(),
        company_flag=None,
        batches=(
            dict(day=3, category='', service='レンタル', sites=()),
        ),
        plain_points=2,
    ),
)


def delivery_code(number):
    return 'DEMODL%05d' % number


def is_delivery_code(code):
    return bool(DELIVERY_CODE_RE.match(code or ''))


def inbound_letter(index):
    letters = ''
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        letters = chr(ord('A') + rest) + letters
    return letters


def inbound_customer(index):
    number = index + 1
    return 'DEMO-C%02d' % number, 'デモ商事' + inbound_letter(index)


def inbound_state(index):
    return INBOUND_STATES[index] if index < len(INBOUND_STATES) else 'none'


class DemoError(Exception):
    """確認用データ作成の中止理由。メッセージは固定文言だけにする。"""


def data_dir():
    return Path(os.environ.get('INSTRUCTION_DATA', str(ROOT / 'data')))


@contextlib.contextmanager
def quiet():
    """アプリ側の出力に実データが混ざらないよう、処理中は出力を捨てる。"""
    sink = io.StringIO()
    previous = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink), warnings.catch_warnings():
            warnings.simplefilter('ignore')
            yield
    finally:
        logging.disable(previous)


def error_kind(error):
    import cleaning_sort
    if isinstance(error, DemoError):
        return str(error)
    text = str(error)
    for name, value in vars(cleaning_sort).items():
        if name.isupper() and isinstance(value, str) and value == text:
            return name
    return type(error).__name__


class Report:
    def __init__(self):
        self.counts = defaultdict(Counter)
        self.errors = Counter()
        self.demo_lines = []

    def ok(self, step):
        self.counts[step]['ok'] += 1

    def skip(self, step):
        self.counts[step]['skip'] += 1

    def fail(self, step, error):
        self.counts[step]['fail'] += 1
        self.errors[error_kind(error) if isinstance(error, BaseException) else error] += 1

    def failed(self):
        return sum(c['fail'] for c in self.counts.values())

    def show(self):
        for line in self.demo_lines:
            print(line)
        for step, c in self.counts.items():
            print(f"{step}: 成功 {c['ok']} / 失敗 {c['fail']} / 対象外 {c['skip']}")
        for kind, n in sorted(self.errors.items()):
            print(f'エラーの種類 {kind}: {n}')


# ---- バックアップと復元 ----

def copy_database(src_path, dest_path):
    """SQLite のバックアップ機能で、稼働中でも整合した写しを作る。"""
    with closing(sqlite3.connect(Path(src_path).resolve().as_uri() + '?mode=ro', uri=True, timeout=30)) as src:
        with closing(sqlite3.connect(dest_path, timeout=30)) as dst:
            src.backup(dst)
            if dst.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                raise DemoError('BACKUP_CHECK')
            dst.execute('PRAGMA journal_mode=DELETE')


def backups(folder):
    found = []
    if Path(folder).is_dir():
        for path in Path(folder).iterdir():
            match = BACKUP_RE.match(path.name)
            if match and path.is_dir():
                found.append(((match.group(1), int(match.group(2) or 0)), path))
    return [path for _key, path in sorted(found)]


def create_backup(folder):
    folder = Path(folder)
    if not (folder / 'instructions.sqlite3').is_file():
        raise DemoError('DB_NOT_FOUND')
    present = [name for name in DB_NAMES if (folder / name).is_file()]
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    target = folder / f'backup-demo-{stamp}'
    suffix = 1
    while target.exists():
        target = folder / f'backup-demo-{stamp}-{suffix}'
        suffix += 1
    work = folder / f'.backup-demo-work-{stamp}-{os.getpid()}'
    work.mkdir()
    try:
        for name in present:
            copy_database(folder / name, work / name)
        (work / MANIFEST).write_text(json.dumps(present), encoding='utf-8')
        work.rename(target)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise
    return target


def restore_files(folder, backup):
    folder, backup = Path(folder), Path(backup)
    present = json.loads((backup / MANIFEST).read_text(encoding='utf-8'))
    if 'instructions.sqlite3' not in present or not set(present) <= set(DB_NAMES):
        raise DemoError('BACKUP_INCOMPLETE')
    for name in present:
        source = backup / name
        if not source.is_file():
            raise DemoError('BACKUP_INCOMPLETE')
        with closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True, timeout=30)) as conn:
            if conn.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                raise DemoError('BACKUP_CHECK')
    staged = []
    try:
        for name in present:
            temp = folder / f'.restore-demo-{name}'
            shutil.copyfile(backup / name, temp)
            staged.append((name, temp))
        for name, temp in staged:
            for suffix in SIDECARS:
                side = folder / (name + suffix)
                if side.exists():
                    side.unlink()
            os.replace(temp, folder / name)
        for name in DB_NAMES:
            if name not in present:
                for suffix in ('',) + SIDECARS:
                    (folder / (name + suffix)).unlink(missing_ok=True)
    finally:
        for _name, temp in staged:
            if temp.exists():
                temp.unlink()


def server_port():
    config_path = ROOT / 'network.json'
    config = json.loads(config_path.read_text(encoding='utf-8-sig')) if config_path.exists() else {}
    return int(config.get('port', 8765))


def server_running():
    port = server_port()
    if sys.platform == 'win32':
        import win_listeners
        return bool(win_listeners._netstat_pids(port))
    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(('127.0.0.1', port)) == 0


def stop_server():
    if sys.platform != 'win32':
        raise DemoError('SERVER_STOP_UNSUPPORTED')
    import restart
    import win_listeners
    code = win_listeners.stop_our_listeners(restart.root, restart.port, restart.url, restart.context, action='restart')
    if code:
        raise DemoError('SERVER_STOP_FAILED')


def start_server():
    code = subprocess.call([sys.executable, '-X', 'utf8', str(ROOT / 'launch.py'), '--no-browser'], cwd=ROOT)
    if code:
        raise DemoError('SERVER_START_FAILED')


def restore(folder, ask=input):
    found = backups(folder)
    if not found:
        print('戻せるバックアップ（data\\backup-demo-*）がありません。')
        return 1
    backup = found[-1]
    print(f'バックアップ {backup.name} の内容に戻します。')
    try:
        answer = ask('現在のDBは上書きされます。よろしいですか？ (y/N): ')
    except EOFError:
        answer = ''
    if answer.strip().lower() not in ('y', 'yes'):
        print('中止しました。')
        return 1
    running = server_running()
    if running:
        print('サーバーを停止します。')
        stop_server()
    try:
        restore_files(folder, backup)
    finally:
        if running:
            print('サーバーを起動し直します。')
            start_server()
    print('DBを元に戻しました。')
    return 0


# ---- 確認用データ ----

class Seeder:
    def __init__(self, folder, report, rng=None, demo_counts=(DEMO_COUNT, DEMO_COUNT, DEMO_COUNT)):
        import cleaning_sort
        import common_contracts
        import common_customers
        import stock
        import web_request_organizations
        import web_requests
        from rental_management import legacy_import
        from rental_management import service as rental

        self.cs = cleaning_sort
        self.contracts = common_contracts
        self.customers = common_customers
        self.stock_mod = stock
        self.orgs = web_request_organizations
        self.web = web_requests
        self.legacy = legacy_import
        self.rental_mod = rental
        folder = Path(folder)
        self.sort = folder / 'cleaning_sort.sqlite3'
        self.rental = folder / 'rental.sqlite3'
        self.stock = folder / 'stock.sqlite3'
        self.desk_path = folder / 'instructions.sqlite3'
        self.report = report
        self.rng = rng or random.Random()
        self.today = datetime.now().strftime('%Y-%m-%d')
        self.desk = None
        self.group = '既存'
        self.demo_counts = demo_counts
        self.demo_plan = {}
        self.demo_codes = set(FIXED_CODES)

    def prepare(self):
        if not self.stock.is_file():
            with closing(self.stock_mod.connect(self.stock)) as conn, conn:
                self.stock_mod.initialize(conn)
        self.rental_mod.initialize(self.rental)
        self.cs.initialize(self.sort, self.rental)
        self.desk = sqlite3.connect(self.desk_path, timeout=15)
        self.desk.row_factory = sqlite3.Row

    def close(self):
        if self.desk is not None:
            self.desk.close()
            self.desk = None

    def release(self):
        # 表示名の計算が指示書DBに書き込むことがあるので、ロックを持ち続けない。
        if self.desk is not None and self.desk.in_transaction:
            self.desk.commit()

    def lookup(self, code):
        return self.cs.lookup_barcode(self.rental, self.stock, self.desk, code)

    def stock_write(self, fn, body):
        with closing(self.stock_mod.connect(self.stock)) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            return fn(conn, body)

    # 架空の顧客・拠点・部署・着用者・バーコード

    def ensure_customer(self):
        mapped = self.legacy.remembered_map(self.rental).get(CUSTOMER_CODE)
        customers = self.web.catalog(self.stock)['customers']
        if mapped:
            found = next((c for c in customers if c['id'] == mapped['customer_id']), None)
            if not found:
                raise DemoError('DEMO_CUSTOMER_INACTIVE')
            return found['id']
        found = next((c for c in customers if c['name'] == CUSTOMER_NAME), None)
        if found:
            return found['id']
        row = self.customers.save(self.stock, USER, dict(name=CUSTOMER_NAME, kana='テストコキャク', active=True))
        return row['id']

    def ensure_sites(self, cid, company_id=COMPANY_ID, company_name=CUSTOMER_NAME, wanted=SITES):
        org = self.orgs.read(self.desk)
        version = org.pop('version')
        nodes = org['nodes']
        changed = False
        company = next((n for n in nodes if n.get('kind') == 'company' and n.get('customer_id') == cid), None)
        if company is None:
            company = dict(id=company_id, parent_id=None, kind='company', name=company_name, customer_id=cid)
            nodes.append(company)
            changed = True
        sites = []
        for site_id, name in wanted:
            node = next((n for n in nodes if n.get('kind') == 'site' and n.get('customer_id') == cid
                         and (n.get('id') == site_id or n.get('name') == name)), None)
            if node is None:
                node = dict(id=site_id, parent_id=company['id'], kind='site', name=name, customer_id=cid, site_type='事業所')
                nodes.append(node)
                changed = True
            sites.append(dict(id=node['id'], name=node['name'], customer_id=cid))
        if changed:
            # 既存の組織構成をそのまま保つため、登録済みの参照IDも許可する。
            customers = {c['id'] for c in self.web.catalog(self.stock)['customers']}
            customers |= {n.get('customer_id') for n in nodes if n.get('kind') == 'company'}
            customers |= {p.get('customer_id') for p in org.get('request_pages', [])}
            customers |= {s.get('customer_id') for s in org.get('staff_scope_settings', [])}
            staff = {s.get('user_id') for key in ('staff_scopes', 'staff_scope_settings') for s in org.get(key, [])}
            self.release()
            self.orgs.save(self.desk, org, version, customers, staff, USER)
        return sites

    def ensure_product(self, cid):
        products = self.web.catalog(self.stock)['products']
        product = next((p for p in products if p['code'] == PRODUCT_CODE), None)
        if product is None:
            created = self.stock_write(self.stock_mod.save_product, dict(
                code=PRODUCT_CODE, name=PRODUCT_NAME, category='制服', sizes=[SIZE],
                links=[dict(customerId=cid, isStandard=True)],
            ))
            product_id = created['id']
        else:
            product_id = product['id']
        handle = self.stock_write(self.stock_mod.ensure_customer_product, dict(customerId=cid, productId=product_id))
        return product_id, handle['id']

    def ensure_contract(self, cid, product_id, handle_id, data):
        ref = f'{cid}:company:{CONTRACT_KEY}'
        registry = self.web.department_registry
        profile = registry.library(self.desk, self.web.read_config(self.desk, cid))
        cfg = profile['draft']
        rows = cfg.get('company_contracts')
        if not isinstance(rows, list):
            if cfg.get('departments'):
                raise DemoError('DEMO_CONFIG_CONFLICT')
            rows = cfg['company_contracts'] = []
        changed = not profile['version']
        if not any(k.get('id') == CONTRACT_KEY for k in rows):
            rows.append(dict(
                id=CONTRACT_KEY, name='テスト契約', kind='個人レンタル', default_qty=CONTRACT_QTY,
                active=True, service_type='レンタル', start_date=self.today,
                uniforms=[dict(id='demo-cleaning-uniform', customer_product_id=handle_id, product_id=product_id,
                               default_qty=CONTRACT_QTY, active=True)],
            ))
            changed = True
        departments = cfg.setdefault('departments', [])
        for dep_id, name in DEPARTMENTS:
            if not any(d.get('id') == dep_id or d.get('name') == name for d in departments):
                departments.append(dict(id=dep_id, name=name, contract_ids=[CONTRACT_KEY]))
                changed = True
        if changed:
            self.release()
            self.web.save(self.desk, self.stock, dict(customer_id=cid, version=profile['version'], action='department_library', config=cfg), USER)
        library = registry.library(self.desk, self.web.read_config(self.desk, cid))
        org = self.orgs.read(self.desk)
        for site, (dep_id, name) in zip(data['sites'], DEPARTMENTS):
            node = next(n for n in org['nodes'] if n['id'] == site['id'])
            dep = next(d for d in library['draft']['departments'] if d['id'] == dep_id or d['name'] == name)
            chosen = registry.selection(self.desk, library, org, node)
            if dep['id'] not in chosen['department_ids']:
                self.release()
                self.web.save(self.desk, self.stock, dict(
                    action='assign_department', customer_id=cid, operation='add', department_ids=[dep['id']],
                    library_version=library['version'], targets=[dict(node_id=node['id'], version=chosen['version'])],
                ), USER)
        data['common_contracts'] = self.contracts.records(self.desk, {cid})
        self.release()
        self.contracts.synchronize(self.rental, data)
        found = self.rental_mod.get(self.rental, data, dict(entity='contracts', customer_id=cid))['rows']
        contract = next((k for k in found if k.get('source_ref') == ref), None)
        if contract is None:
            raise DemoError('DEMO_CONTRACT_MISSING')
        return contract['id']

    def ensure_demo(self):
        cid = self.ensure_customer()
        sites = self.ensure_sites(cid)
        with self.rental_mod.connection(self.rental) as conn:
            conn.execute('BEGIN IMMEDIATE')
            self.legacy.save_site_map(conn, {CUSTOMER_CODE: dict(customer_id=cid, site_id=sites[0]['id'])})
            conn.commit()
        product_id, handle_id = self.ensure_product(cid)
        data = dict(
            customers=[dict(id=cid, name=CUSTOMER_NAME)],
            products=[dict(id=product_id, code=PRODUCT_CODE, name=PRODUCT_NAME, sizes=[SIZE])],
            handles=[dict(id=handle_id, customer_id=cid, product_id=product_id, embroidery='')],
            sites=sites,
            presets=[],
        )
        contract_id = self.ensure_contract(cid, product_id, handle_id, data)

        def save(body):
            return self.rental_mod.save(self.rental, data, USER, body)['id']

        existing = {w['employee_code']: w['id'] for w in self.rental_mod.get(
            self.rental, data, dict(entity='wearers', customer_id=cid, all='1'))['rows']}
        wearers = []
        for code, name, index in WEARERS:
            wearer = existing.get(code) or save(dict(
                entity='wearer', customer_id=cid, employee_code=code, name=name, status='在籍',
                contract_ids=[contract_id], site_id=sites[index]['id'], department=DEPARTMENTS[index][1],
            ))
            wearers.append(wearer)

        loaned = {loan['unit_id'] for loan in self.cs.rental_snapshot(self.rental)['loans']}

        def issue(code, index):
            found = self.lookup(code)
            if found and found['customer_id'] != cid:
                raise DemoError('DEMO_BARCODE_CONFLICT')
            unit = found['unit_id'] if found else save(dict(
                entity='unit', customer_id=cid, barcode=code, customer_product_id=handle_id, size=SIZE, status='待機',
            ))
            if unit not in loaned and not (found and found['deleted']):
                save(dict(entity='loan', action='issue', unit_id=unit,
                          wearer_id=wearers[WEARER_ORDER[index % len(WEARER_ORDER)]],
                          contract_id=contract_id, issued_date=self.today))

        for number, code in enumerate(FIXED_CODES):
            issue(code, number)

        done, used, taken = self.demo_progress(cid)
        free = (code for code in map(demo_code, itertools.count(1)) if code not in taken)
        for kind, target in zip(('flags', 'returns', 'deletes'), self.demo_counts):
            start = len(done[kind])
            codes = []
            for index in range(start, target):
                code = next(free)
                issue(code, index)
                codes.append(code)
            used.update(codes)
            self.demo_plan[kind] = (start, codes)
        self.demo_codes = used | set(FIXED_CODES)
        demo_codes = sorted(self.demo_codes, key=lambda code: int(code[4:]))

        self.report.demo_lines.append(f'架空データ: {CUSTOMER_NAME}（{CUSTOMER_CODE}）')
        self.report.demo_lines.append('拠点: ' + '、'.join(name for _id, name in SITES))
        self.report.demo_lines.append('部署: ' + '、'.join(name for _id, name in DEPARTMENTS))
        self.report.demo_lines.append('着用者: ' + '、'.join(name for _code, name, _i in WEARERS))
        self.report.demo_lines.append(f'バーコード: {demo_codes[0]}〜{demo_codes[-1]}（{len(demo_codes)}件）')
        return cid, sites

    def demo_progress(self, cid):
        """一覧に出ている架空バーコードを種類ごとに数える。"""
        with closing(self.cs._readonly(self.rental)) as conn:
            rows = [row for row in conn.execute(
                "SELECT barcode, customer_id, deleted FROM units WHERE barcode LIKE 'DEMO%'"
            ) if is_demo_code(row['barcode'])]
        taken = {row['barcode'] for row in rows} | set(FIXED_CODES)
        units = {row['barcode']: int(row['deleted'] or 0) == 1 for row in rows if row['customer_id'] == cid}
        done = dict(flags=set(), returns=set(), deletes=set())
        with closing(self.cs._readonly(self.sort)) as conn:
            done['flags'] = {row['barcode'] for row in conn.execute(
                'SELECT barcode FROM factory_flags WHERE page_set_at IS NOT NULL') if row['barcode'] in units}
            columns = {row[1] for row in conn.execute('PRAGMA table_info(deleted_records)')}
            if {'action', 'acted_at'} <= columns:
                for row in conn.execute(
                    "SELECT barcode, action FROM deleted_records WHERE acted_at IS NOT NULL AND acted_at<>''"
                ):
                    kind = {'return': 'returns', 'delete': 'deletes'}.get(row['action'])
                    if kind and row['barcode'] in units:
                        done[kind].add(row['barcode'])
            else:
                for row in conn.execute('SELECT barcode FROM deleted_records'):
                    code = row['barcode']
                    if code in units:
                        done['deletes' if units[code] else 'returns'].add(code)
        return done, set(units), taken

    # 入荷・出荷・確定

    def record(self, direction, code, cid, day=None, keep_scope=False):
        step = f'{self.group}の{direction}'
        try:
            if not keep_scope and direction == '入荷':
                self.cs.clear_inbound_customer(self.sort, USER)
                try:
                    self.cs.select_inbound_customer(self.sort, USER, cid, self.stock)
                except ValueError:
                    pass
            elif not keep_scope:
                self.cs.clear_outbound_customer(self.sort, USER)
            result = self.cs.record(self.sort, self.rental, self.stock, self.desk, USER, direction, code, day or self.today)
            if result.get('stored'):
                self.report.ok(step)
                return True
            self.report.skip(step)
            return False
        except Exception as error:
            self.report.fail(step, error)
            return False
        finally:
            self.release()

    def ship_and_confirm(self, items):
        shipped = defaultdict(list)
        for code, cid in items:
            if self.record('入荷', code, cid) and self.record('出荷', code, cid):
                shipped[cid].append(code)
        for cid in shipped:
            try:
                self.cs.confirm(self.sort, USER, cid, self.rental, self.stock, self.desk, self.today)
                self.report.ok(f'{self.group}の確定')
            except Exception as error:
                self.report.fail(f'{self.group}の確定', error)
            finally:
                self.release()

    def open_state(self):
        rows = self.cs.history(self.sort)['rows']
        codes = {row['barcode'] for row in rows}
        customers = {self.cs._resolved_customer_id(row, self.rental) for row in rows}
        return codes, customers

    def existing_candidates(self):
        snapshot = self.cs.rental_snapshot(self.rental)
        active = {loan['unit_id'] for loan in snapshot['loans'] if not loan['returned_date']}
        codes = [
            unit['barcode'] for unit in snapshot['units']
            if unit['id'] in active and unit['barcode'] not in self.demo_codes
            and not is_inbound_code(unit['barcode'])
            and not is_delivery_code(unit['barcode'])
            and not unit['unreturned'] and not unit['relabel_needed']
        ]
        self.rng.shuffle(codes)
        return codes

    def seed_existing(self, demo_cid, inbound, outbound):
        open_codes, busy = self.open_state()
        demo_cids = {demo_cid} | {
            entry['customer_id'] for code, entry in self.legacy.remembered_map(self.rental).items()
            if code.startswith('DEMO-C') or code.startswith('DEMO-DL')
        }
        to_ship, to_hold = [], []
        for code in self.existing_candidates():
            if len(to_ship) + len(to_hold) >= inbound:
                break
            if code in open_codes:
                continue
            found = self.lookup(code)
            if not found or found['reasons'] or not found['active_loan']:
                continue
            cid = found['customer_id']
            if cid is None or cid in demo_cids:
                continue
            if not found['site_id'] and not self.cs._stock_customer(self.stock, cid):
                continue
            if len(to_ship) < outbound and cid not in busy:
                to_ship.append((code, cid))
            elif len(to_hold) < inbound - outbound:
                to_hold.append((code, cid))
        # 確定は顧客単位で入荷と出荷が一致している必要があるため、出荷分を先に確定する。
        self.ship_and_confirm(to_ship)
        held = set()
        for code, cid in to_hold:
            found = self.lookup(code)
            site_id = (found or {}).get('site_id') or ''
            if site_id and self.cs._customer_site(self.desk, cid, site_id):
                stored = self.record_site_inbound(code, cid, site_id, self.today)
            else:
                stored = self.record('入荷', code, cid)
            if stored:
                held.add(code)
        missing = inbound - len(to_ship) - len(to_hold)
        if missing > 0:
            self.report.counts['既存の入荷']['skip'] += missing
            self.report.errors['NOT_ENOUGH_BARCODES'] += 1
        return held

    def seed_demo_states(self, cid, sites):
        self.group = '架空'
        for site in sites:
            self.cs.save_site_delivery_setting(self.sort, USER, cid, site['id'], '', 1)
        open_codes, busy = self.open_state()
        slip = [(code, cid) for code in SLIP_CODES if code not in open_codes]
        if cid in busy:
            # 前回の未確定分が残っている場合は、それを出荷して確定する。
            rows = self.cs.history(self.sort)['rows']
            pending_in = {r['barcode'] for r in rows if r['direction'] == '入荷' and r.get('customer_id') == cid}
            pending_out = {r['barcode'] for r in rows if r['direction'] == '出荷' and r.get('customer_id') == cid}
            if pending_in <= self.demo_codes and pending_out <= pending_in:
                for code in sorted(pending_in - pending_out):
                    self.record('出荷', code, cid)
            else:
                slip = []
                self.report.fail('架空の確定', 'DEMO_CUSTOMER_BUSY')
        self.ship_and_confirm(slip)
        for code in OPEN_CODES:
            self.record('入荷', code, cid)

        start, codes = self.demo_plan['flags']
        added = 0
        for index, code in enumerate(codes, start):
            status = FLAG_STATES[index % len(FLAG_STATES)]
            try:
                self.cs.factory_flag_set(self.sort, self.rental, self.stock, self.desk, USER, code, status)
                self.report.ok('工場フラグ')
                added += 1
            except Exception as error:
                self.report.fail('工場フラグ', error)
            finally:
                self.release()
        self.report.demo_lines.append(f'工場フラグ: {start + added}件（今回追加 {added}件）')

        for kind, step, fn, already in (
            ('returns', '返却済にする', self.cs.mark_returned, (self.cs.ALREADY_RETURNED, self.cs.RETURN_DELETED)),
            ('deletes', 'バーコード削除', self.cs.mark_deleted, (self.cs.ALREADY_DELETED,)),
        ):
            start, codes = self.demo_plan[kind]
            added = 0
            for code in codes:
                try:
                    fn(self.sort, self.rental, self.stock, self.desk, USER, code)
                    self.report.ok(step)
                    added += 1
                except Exception as error:
                    if str(error) in already:
                        self.report.skip(step)
                    else:
                        self.report.fail(step, error)
                finally:
                    self.release()
            self.report.demo_lines.append(f'{step}: {start + added}件（今回追加 {added}件）')

    def demo_customer_ids(self, demo_cid):
        return {demo_cid} | {
            entry['customer_id'] for code, entry in self.legacy.remembered_map(self.rental).items()
            if code.startswith('DEMO-C') or code.startswith('DEMO-DL')
        }

    def inbound_site_candidates(self, demo_cids):
        """貸与中で拠点が分かる既存バーコード。件数以外の中身は呼び出し側でも出さない。"""
        open_codes, _busy = self.open_state()
        found_rows = []
        for code in self.existing_candidates():
            if code in open_codes:
                continue
            found = self.lookup(code)
            if not found or found['reasons'] or not found['active_loan']:
                continue
            cid = found['customer_id']
            site_id = found.get('site_id') or ''
            if cid is None or cid in demo_cids or not site_id:
                continue
            if not self.cs._stock_customer(self.stock, cid):
                continue
            if not self.cs._customer_site(self.desk, cid, site_id):
                continue
            found_rows.append((code, cid, site_id))
        return found_rows

    def existing_site_inbound(self, demo_cids, reserved=None):
        counted = []
        reserved = reserved or set()
        with closing(self.cs._readonly(self.sort)) as conn:
            for row in conn.execute(
                "SELECT barcode, customer_id, recorded_at, scope_level, department, user_id FROM records "
                "WHERE cancelled=0 AND confirmed=0 AND direction='入荷'"
            ):
                code = row['barcode']
                if is_demo_code(code) or is_inbound_code(code) or is_delivery_code(code):
                    continue
                if code in reserved:
                    continue
                if row['customer_id'] in demo_cids:
                    continue
                if row['user_id'] != USER['id']:
                    continue
                if (row['scope_level'] or '') != 'site' or (row['department'] or ''):
                    continue
                counted.append(row)
        return counted

    def record_site_inbound(self, code, cid, site_id, day):
        step = f'{self.group}の入荷'
        try:
            self.cs.clear_inbound_customer(self.sort, USER)
            self.cs.select_inbound_customer(self.sort, USER, cid, self.stock)
            self.cs.select_inbound_site(self.sort, USER, site_id, self.stock, self.desk)
            result = self.cs.record(self.sort, self.rental, self.stock, self.desk, USER, '入荷', code, day)
            if result.get('stored'):
                with closing(sqlite3.connect(self.sort, timeout=15)) as conn:
                    conn.execute(
                        "UPDATE records SET department='' WHERE id=? AND direction='入荷' AND cancelled=0 AND confirmed=0",
                        (result['id'],),
                    )
                    conn.commit()
                self.report.ok(step)
                return True
            self.report.skip(step)
            return False
        except Exception as error:
            self.report.fail(step, error)
            return False
        finally:
            self.release()
            self.clear_scopes()

    def seed_inbound_customers(self, customers, points, day_count, demo_cid, reserved=None):
        if not (customers and points and day_count):
            return
        self.group = '未確定入荷'
        today = date.fromisoformat(self.today)
        days = [(today - timedelta(days=n)).isoformat() for n in reversed(range(day_count))]
        target = customers * points * day_count
        demo_cids = self.demo_customer_ids(demo_cid)
        reserved = set(reserved or ())
        already_rows = self.existing_site_inbound(demo_cids, reserved)
        already = len(already_rows)
        remaining = max(0, target - already)
        created_now = 0
        if remaining:
            grouped = defaultdict(lambda: defaultdict(list))
            for code, cid, site_id in self.inbound_site_candidates(demo_cids):
                grouped[cid][site_id].append(code)
            ranked = sorted(
                grouped,
                key=lambda cid: (-len(grouped[cid]), -sum(len(codes) for codes in grouped[cid].values()), cid),
            )
            chosen = ranked[:customers]
            already_slot = Counter(
                (row['customer_id'], (row['recorded_at'] or '')[:10]) for row in already_rows
            )
            cycles = {}
            for cid in chosen:
                sites = list(grouped[cid])
                self.rng.shuffle(sites)
                queues = {site: list(grouped[cid][site]) for site in sites}
                cycles[cid] = (sites, queues, [0])

            def next_item(cid):
                sites, queues, index = cycles[cid]
                if not sites:
                    return None
                for _ in range(len(sites)):
                    site = sites[index[0] % len(sites)]
                    index[0] += 1
                    if queues[site]:
                        return queues[site].pop(0), site
                return None

            progressed = True
            while remaining and progressed:
                progressed = False
                for cid in chosen:
                    for day in days:
                        if remaining <= 0:
                            break
                        if already_slot[(cid, day)] >= points:
                            continue
                        item = next_item(cid)
                        if item is None:
                            continue
                        code, site_id = item
                        if self.record_site_inbound(code, cid, site_id, day):
                            remaining -= 1
                            created_now += 1
                            already_slot[(cid, day)] += 1
                            progressed = True
                    if remaining <= 0:
                        break
        created = already + created_now
        missing = max(0, target - created)
        self.report.demo_lines.append(f'未確定の入荷: 作成 {created}件')
        if missing:
            self.report.demo_lines.append(f'未確定の入荷: 不足 {missing}件')

    def ensure_inbound_customer(self, code, name):
        mapped = self.legacy.remembered_map(self.rental).get(code)
        customers = self.web.catalog(self.stock)['customers']
        if mapped:
            found = next((c for c in customers if c['id'] == mapped['customer_id']), None)
            if not found:
                raise DemoError('DEMO_CUSTOMER_INACTIVE')
            return found['id']
        found = next((c for c in customers if c['name'] == name), None)
        if found:
            return found['id']
        return self.customers.save(self.stock, USER, dict(name=name, kana='デモショウジ', active=True))['id']

    def ensure_inbound_products(self, cid):
        known = {p['code']: p['id'] for p in self.web.catalog(self.stock)['products']}
        products = []
        for code, name, sizes in INBOUND_PRODUCTS:
            product_id = known.get(code)
            if product_id is None:
                product_id = self.stock_write(self.stock_mod.save_product, dict(
                    code=code, name=name, category='制服', sizes=list(sizes),
                    links=[dict(customerId=cid, isStandard=True)],
                ))['id']
            handle = self.stock_write(self.stock_mod.ensure_customer_product, dict(customerId=cid, productId=product_id))
            products.append(dict(id=product_id, code=code, name=name, sizes=list(sizes), handle_id=handle['id']))
        return products

    def ensure_inbound_contract(self, cid, key, data, products, departments, start):
        contract_key = f'{key}-contract'
        registry = self.web.department_registry
        profile = registry.library(self.desk, self.web.read_config(self.desk, cid))
        cfg = profile['draft']
        rows = cfg.get('company_contracts')
        if not isinstance(rows, list):
            if cfg.get('departments'):
                raise DemoError('DEMO_CONFIG_CONFLICT')
            rows = cfg['company_contracts'] = []
        changed = not profile['version']
        if not any(k.get('id') == contract_key for k in rows):
            rows.append(dict(
                id=contract_key, name='デモ契約', kind='個人レンタル', default_qty=INBOUND_CONTRACT_QTY,
                active=True, service_type='レンタル', start_date=start,
                uniforms=[dict(id=f'{key}-uniform-{i}', customer_product_id=p['handle_id'], product_id=p['id'],
                               default_qty=INBOUND_CONTRACT_QTY, active=True) for i, p in enumerate(products)],
            ))
            changed = True
        stored = cfg.setdefault('departments', [])
        for dep_id, name in departments:
            if not any(d.get('id') == dep_id or d.get('name') == name for d in stored):
                stored.append(dict(id=dep_id, name=name, contract_ids=[contract_key]))
                changed = True
        if changed:
            self.release()
            self.web.save(self.desk, self.stock, dict(customer_id=cid, version=profile['version'], action='department_library', config=cfg), USER)
        library = registry.library(self.desk, self.web.read_config(self.desk, cid))
        org = self.orgs.read(self.desk)
        dep_ids = [next(d['id'] for d in library['draft']['departments'] if d['id'] == dep_id or d['name'] == name)
                   for dep_id, name in departments]
        for site in data['sites']:
            node = next(n for n in org['nodes'] if n['id'] == site['id'])
            chosen = registry.selection(self.desk, library, org, node)
            missing = [dep_id for dep_id in dep_ids if dep_id not in chosen['department_ids']]
            if missing:
                self.release()
                self.web.save(self.desk, self.stock, dict(
                    action='assign_department', customer_id=cid, operation='add', department_ids=missing,
                    library_version=library['version'], targets=[dict(node_id=node['id'], version=chosen['version'])],
                ), USER)
        data['common_contracts'] = self.contracts.records(self.desk, {cid})
        self.release()
        self.contracts.synchronize(self.rental, data)
        ref = f'{cid}:company:{contract_key}'
        found = self.rental_mod.get(self.rental, data, dict(entity='contracts', customer_id=cid))['rows']
        contract = next((k for k in found if k.get('source_ref') == ref), None)
        if contract is None:
            raise DemoError('DEMO_CONTRACT_MISSING')
        return contract

    def inbound_records(self, cid):
        with closing(self.cs._readonly(self.sort)) as conn:
            return [dict(row) for row in conn.execute(
                'SELECT barcode, direction, recorded_at, confirmed FROM records '
                'WHERE customer_id=? AND cancelled=0 ORDER BY id', (cid,))]

    def seed_inbound_customer(self, index, points, days):
        code, name = inbound_customer(index)
        state = inbound_state(index)
        key = f'demo-inbound-{index + 1:02d}'
        letter = inbound_letter(index)
        cid = self.ensure_inbound_customer(code, name)
        sites = self.ensure_sites(cid, f'{key}-company', name, [
            (f'{key}-site-{i}', f'{letter}{site}') for i, site in enumerate(INBOUND_SITES)])
        with self.rental_mod.connection(self.rental) as conn:
            conn.execute('BEGIN IMMEDIATE')
            self.legacy.save_site_map(conn, {code: dict(customer_id=cid, site_id=sites[0]['id'])})
            conn.commit()
        products = self.ensure_inbound_products(cid)
        data = dict(
            customers=[dict(id=cid, name=name)],
            products=[dict(id=p['id'], code=p['code'], name=p['name'], sizes=p['sizes']) for p in products],
            handles=[dict(id=p['handle_id'], customer_id=cid, product_id=p['id'], embroidery='') for p in products],
            sites=sites,
            presets=[],
        )
        departments = [(f'{key}-dep-{i}', dep) for i, dep in enumerate(INBOUND_DEPARTMENTS)]
        contract = self.ensure_inbound_contract(cid, key, data, products, departments, days[0])
        contract_id = contract['id']
        issued = max(days[0], contract.get('start_date') or days[0])

        def save(body):
            return self.rental_mod.save(self.rental, data, USER, body)['id']

        existing = {w['employee_code']: w['id'] for w in self.rental_mod.get(
            self.rental, data, dict(entity='wearers', customer_id=cid, all='1'))['rows']}
        wearers = []
        for i, given in enumerate(INBOUND_WEARERS):
            employee = f'{code}-E{i + 1:02d}'
            wearers.append(existing.get(employee) or save(dict(
                entity='wearer', customer_id=cid, employee_code=employee, name=f'デモ{letter} {given}', status='在籍',
                contract_ids=[contract_id], site_id=sites[i % len(sites)]['id'],
                department=INBOUND_DEPARTMENTS[(i // len(sites)) % len(INBOUND_DEPARTMENTS)],
            )))
        for site in sites:
            self.cs.save_site_delivery_setting(self.sort, USER, cid, site['id'], '', 1)

        def issue(unit, number):
            save(dict(entity='loan', action='issue', unit_id=unit, wearer_id=wearers[number % len(wearers)],
                      contract_id=contract_id, issued_date=issued))

        with closing(self.cs._readonly(self.rental)) as conn:
            units = [dict(row) for row in conn.execute(
                "SELECT id, barcode, customer_id, status, deleted, unreturned, relabel_needed FROM units "
                "WHERE barcode LIKE 'DEMOIN%' ORDER BY id") if is_inbound_code(row['barcode'])]
            loans = {row[0]: row[1] for row in conn.execute(
                'SELECT unit_id, MAX(returned_date IS NULL) FROM loans WHERE customer_id=? GROUP BY unit_id', (cid,))}
        taken = {row['barcode'] for row in units}
        free = (c for c in map(inbound_code, itertools.count(1)) if c not in taken)
        owned = []
        for number, row in enumerate(r for r in units if r['customer_id'] == cid):
            if row['deleted'] or row['unreturned'] or row['relabel_needed'] or row['status'] != '待機':
                continue
            active = loans.get(row['id'])
            if active is None:
                issue(row['id'], number)
            elif not active:
                continue
            owned.append(row['barcode'])

        records = self.inbound_records(cid)
        open_rows = [r for r in records if not r['confirmed']]
        if any(not is_inbound_code(r['barcode']) for r in open_rows):
            raise DemoError('DEMO_CUSTOMER_BUSY')
        counted = [r for r in records if r['direction'] == '入荷' and is_inbound_code(r['barcode'])
                   and (state == 'confirmed' or not r['confirmed'])]
        used = {r['barcode'] for r in counted} | {r['barcode'] for r in open_rows}
        target = points * len(days)
        per_day = Counter(r['recorded_at'][:10] for r in counted)
        spare = iter([c for c in owned if c not in used])
        number = sum(r['customer_id'] == cid for r in units)

        for _ in range(max(0, target - len(counted))):
            day = min(days, key=lambda d: (per_day[d], d))
            barcode = next(spare, None)
            if barcode is None:
                barcode = next(free)
                product = products[(number // len(wearers) + number + index) % len(products)]
                size = product['sizes'][(number + index) % len(product['sizes'])]
                unit = save(dict(entity='unit', customer_id=cid, barcode=barcode,
                                 customer_product_id=product['handle_id'], size=size, status='待機'))
                issue(unit, number)
                owned.append(barcode)
                number += 1
            found = self.lookup(barcode)
            site_id = (found or {}).get('site_id') or ''
            if site_id and self.record_site_inbound(barcode, cid, site_id, day):
                per_day[day] += 1
            elif not site_id:
                self.report.fail(f'{self.group}の入荷', 'DEMO_SITE_MISSING')

        open_rows = [r for r in self.inbound_records(cid) if not r['confirmed']]
        inbound = sorted((r for r in open_rows if r['direction'] == '入荷'), key=lambda r: (r['recorded_at'], r['barcode']))
        shipped = {r['barcode'] for r in open_rows if r['direction'] == '出荷'}
        goal = dict(full=len(inbound), confirmed=len(inbound), half=len(inbound) // 2, none=0)[state]
        pending = [r['barcode'] for r in inbound if r['barcode'] not in shipped]
        self.cs.clear_outbound_customer(self.sort, USER)
        self.cs.select_outbound_customer(self.sort, USER, cid, self.stock)
        self.cs.set_outbound_level(self.sort, USER, 'customer', self.stock)
        for barcode in pending[:max(0, goal - len(shipped))]:
            self.record('出荷', barcode, cid, keep_scope=True)
        self.cs.clear_outbound_customer(self.sort, USER)
        if state == 'confirmed' and open_rows:
            try:
                self.cs.confirm(self.sort, USER, cid, self.rental, self.stock, self.desk, self.today)
                self.report.ok(f'{self.group}の確定')
            except Exception as error:
                self.report.fail(f'{self.group}の確定', error)
            finally:
                self.release()
        return owned

    def seed_presentation_inbound(self, customers, points, day_count):
        if not (customers and points and day_count):
            return
        self.group = 'プレゼン用'
        today = date.fromisoformat(self.today)
        days = [(today - timedelta(days=n)).isoformat() for n in reversed(range(day_count))]
        inbound = outbound = confirmed = 0
        for index in range(customers):
            try:
                self.seed_inbound_customer(index, points, days)
            except Exception as error:
                self.report.fail('プレゼン用の顧客', error)
            finally:
                self.release()
                self.clear_scopes()
        with closing(self.cs._readonly(self.sort)) as conn:
            for row in conn.execute(
                "SELECT barcode, direction, confirmed FROM records WHERE cancelled=0 AND barcode LIKE 'DEMOIN%'"
            ):
                if not is_inbound_code(row['barcode']):
                    continue
                if row['direction'] == '入荷':
                    inbound += 1
                elif row['direction'] == '出荷':
                    outbound += 1
                if row['confirmed']:
                    confirmed += 1
        self.report.demo_lines.append(
            f'プレゼン用の未確定入荷: 顧客 {customers} / 入荷 {inbound}件 / 出荷 {outbound}件 / 確定 {confirmed}件'
        )

    def clear_scopes(self):
        self.cs.clear_inbound_customer(self.sort, USER)
        self.cs.clear_outbound_customer(self.sort, USER)

    # 納品書発行の確認用

    def delivery_factory_code(self, key):
        if key == 'factory1':
            return DELIVERY_FACTORIES[0][0]
        if key == 'factory2':
            return DELIVERY_FACTORIES[1][0]
        if key == 'own':
            return ''
        return None

    def ensure_delivery_factories(self):
        import subcontractors
        subcontractors.schema(self.desk)
        actor = dict(USER, login='demo-seed')
        existing = {row['auth_code']: row for row in subcontractors.listing(self.desk)}
        for code, name in DELIVERY_FACTORIES:
            found = existing.get(code)
            if found:
                if found.get('name') != name:
                    raise DemoError('DEMO_FACTORY_CONFLICT')
                continue
            if any(row.get('name') == name for row in existing.values()):
                raise DemoError('DEMO_FACTORY_CONFLICT')
            subcontractors.create(self.desk, actor, dict(name=name, auth_code=code, permission='slips'))
        self.desk.commit()

    def ensure_delivery_company_node(self, cid, company_id, company_name):
        org = self.orgs.read(self.desk)
        version = org.pop('version')
        nodes = org['nodes']
        company = next((n for n in nodes if n.get('kind') == 'company' and n.get('customer_id') == cid), None)
        if company is not None:
            return
        nodes.append(dict(id=company_id, parent_id=None, kind='company', name=company_name, customer_id=cid))
        customers = {c['id'] for c in self.web.catalog(self.stock)['customers']}
        customers |= {n.get('customer_id') for n in nodes if n.get('kind') == 'company'}
        customers |= {p.get('customer_id') for p in org.get('request_pages', [])}
        customers |= {s.get('customer_id') for s in org.get('staff_scope_settings', [])}
        staff = {s.get('user_id') for key in ('staff_scopes', 'staff_scope_settings') for s in org.get(key, [])}
        self.release()
        self.orgs.save(self.desk, org, version, customers, staff, USER)

    def remember_delivery_code(self, code, cid, site_id):
        with self.rental_mod.connection(self.rental) as conn:
            conn.execute('BEGIN IMMEDIATE')
            if site_id:
                self.legacy.save_site_map(conn, {code: dict(customer_id=cid, site_id=site_id)})
            else:
                conn.execute(
                    'INSERT INTO legacy_import_customer_map(old_code,customer_id,site_id,updated_at) VALUES(?,?,?,?) '
                    'ON CONFLICT(old_code) DO UPDATE SET customer_id=excluded.customer_id, site_id=excluded.site_id, '
                    'updated_at=excluded.updated_at',
                    (code, cid, '', datetime.now().isoformat(timespec='seconds')),
                )
            conn.commit()

    def ensure_delivery_product(self, cid):
        code, name, size = DELIVERY_PRODUCT
        known = {p['code']: p['id'] for p in self.web.catalog(self.stock)['products']}
        product_id = known.get(code)
        if product_id is None:
            product_id = self.stock_write(self.stock_mod.save_product, dict(
                code=code, name=name, category='制服', sizes=[size],
                links=[dict(customerId=cid, isStandard=True)],
            ))['id']
        handle = self.stock_write(self.stock_mod.ensure_customer_product, dict(customerId=cid, productId=product_id))
        return dict(id=product_id, code=code, name=name, size=size, handle_id=handle['id'])

    def ensure_delivery_contracts(self, cid, key, data, product, departments, services, start):
        registry = self.web.department_registry
        profile = registry.library(self.desk, self.web.read_config(self.desk, cid))
        cfg = profile['draft']
        rows = cfg.get('company_contracts')
        if not isinstance(rows, list):
            if cfg.get('departments'):
                raise DemoError('DEMO_CONFIG_CONFLICT')
            rows = cfg['company_contracts'] = []
        changed = not profile['version']
        for service in services:
            contract_key = f'{key}-{service}'
            if any(k.get('id') == contract_key for k in rows):
                continue
            kind = 'リース' if service == 'リース' else '個人レンタル'
            rows.append(dict(
                id=contract_key, name='デモ納品契約', kind=kind,
                default_qty=None if service == 'CL' else 3,
                active=True, service_type=service, start_date=start,
                uniforms=[dict(id=f'{contract_key}-uniform', customer_product_id=product['handle_id'],
                               product_id=product['id'], default_qty=None if service == 'CL' else 3, active=True)],
            ))
            changed = True
        stored = cfg.setdefault('departments', [])
        for dep_id, name in departments:
            if not any(d.get('id') == dep_id or d.get('name') == name for d in stored):
                stored.append(dict(id=dep_id, name=name, contract_ids=[f'{key}-{service}' for service in services]))
                changed = True
        if changed:
            self.release()
            self.web.save(self.desk, self.stock, dict(
                customer_id=cid, version=profile['version'], action='department_library', config=cfg), USER)
        if departments and data['sites']:
            library = registry.library(self.desk, self.web.read_config(self.desk, cid))
            org = self.orgs.read(self.desk)
            dep_ids = [next(d['id'] for d in library['draft']['departments'] if d['id'] == dep_id or d['name'] == name)
                       for dep_id, name in departments]
            for site in data['sites']:
                if not site.get('department'):
                    continue
                node = next(n for n in org['nodes'] if n['id'] == site['id'])
                chosen = registry.selection(self.desk, library, org, node)
                missing = [dep_id for dep_id in dep_ids if dep_id not in chosen['department_ids']]
                if missing:
                    self.release()
                    self.web.save(self.desk, self.stock, dict(
                        action='assign_department', customer_id=cid, operation='add', department_ids=missing,
                        library_version=library['version'], targets=[dict(node_id=node['id'], version=chosen['version'])],
                    ), USER)
        data['common_contracts'] = self.contracts.records(self.desk, {cid})
        self.release()
        self.contracts.synchronize(self.rental, data)
        found = self.rental_mod.get(self.rental, data, dict(entity='contracts', customer_id=cid))['rows']
        contracts = {}
        for service in services:
            ref = f'{cid}:company:{key}-{service}'
            contract = next((k for k in found if k.get('source_ref') == ref), None)
            if contract is None:
                raise DemoError('DEMO_CONTRACT_MISSING')
            contracts[service] = contract
        return contracts

    def apply_delivery_flags(self, cid, sites, company):
        flag = company['company_flag']
        if flag is None:
            self.cs.save_node_delivery_flag(self.sort, USER, cid, '', None)
        else:
            factory, copy_flag = flag
            self.cs.save_node_delivery_flag(self.sort, USER, cid, '', dict(
                factory_auth_code=self.delivery_factory_code(factory) if factory not in ('', None) else '',
                copy_flag=copy_flag,
            ))
        for site, spec in zip(sites, company['sites']):
            assign = spec[2]
            if assign == 'company':
                self.cs.save_node_delivery_flag(self.sort, USER, cid, site['id'], None)
                continue
            self.cs.save_node_delivery_flag(self.sort, USER, cid, site['id'], dict(
                factory_auth_code=self.delivery_factory_code(assign) or '',
                copy_flag=spec[3],
            ))

    def seed_delivery_company(self, index, company, days, codes):
        key = f'demo-delivery-{index + 1:02d}'
        cid = self.ensure_inbound_customer(company['code'], company['name'])
        if company['sites']:
            sites = self.ensure_sites(cid, f'{key}-company', company['name'], [
                (f'{key}-site-{i}', f"{company['name']}{spec[0]}") for i, spec in enumerate(company['sites'])
            ])
            for site, spec in zip(sites, company['sites']):
                site['department'] = spec[1]
            self.remember_delivery_code(company['code'], cid, sites[0]['id'])
        else:
            self.ensure_delivery_company_node(cid, f'{key}-company', company['name'])
            sites = []
            self.remember_delivery_code(company['code'], cid, '')
        product = self.ensure_delivery_product(cid)
        data = dict(
            customers=[dict(id=cid, name=company['name'])],
            products=[dict(id=product['id'], code=product['code'], name=product['name'], sizes=[product['size']])],
            handles=[dict(id=product['handle_id'], customer_id=cid, product_id=product['id'], embroidery='')],
            sites=sites,
            presets=[],
        )
        departments = []
        for i, spec in enumerate(company['sites']):
            if spec[1]:
                departments.append((f'{key}-dep-{i}', spec[1]))
        services = []
        for batch in company['batches']:
            if batch['service'] not in services:
                services.append(batch['service'])
        start = days[-1]
        contracts = self.ensure_delivery_contracts(cid, key, data, product, departments, services, start)
        self.apply_delivery_flags(cid, sites, company)

        def save(body):
            return self.rental_mod.save(self.rental, data, USER, body)['id']

        existing = {w['employee_code']: w['id'] for w in self.rental_mod.get(
            self.rental, data, dict(entity='wearers', customer_id=cid, all='1'))['rows']}
        issued = start
        owned = []
        with closing(self.cs._readonly(self.rental)) as conn:
            unit_rows = [dict(row) for row in conn.execute(
                "SELECT barcode, customer_id FROM units WHERE barcode LIKE 'DEMODL%'") if is_delivery_code(row['barcode'])]
        taken = {row['barcode'] for row in unit_rows}
        reuse = iter(sorted((row['barcode'] for row in unit_rows if row['customer_id'] == cid), key=lambda code: int(code[6:])))
        free = (code for code in map(delivery_code, itertools.count(1)) if code not in taken and code not in codes)

        def next_barcode():
            barcode = next(reuse, None)
            if barcode is None:
                barcode = next(free)
            codes.add(barcode)
            return barcode

        def ensure_unit(wearer_id, contract, barcode):
            found = self.lookup(barcode)
            if found and found['customer_id'] != cid:
                raise DemoError('DEMO_BARCODE_CONFLICT')
            if found:
                return barcode
            unit = save(dict(
                entity='unit', customer_id=cid, barcode=barcode,
                customer_product_id=product['handle_id'], size=product['size'], status='待機',
            ))
            action = 'assign' if contract.get('service_type') in ('CL', 'クリーニングのみ') else 'issue'
            save(dict(entity='loan', action=action, unit_id=unit, wearer_id=wearer_id,
                      contract_id=contract['id'], issued_date=issued))
            return barcode

        wearer_no = 0
        planned = []
        if sites:
            for site_index, spec in enumerate(company['sites']):
                for _n in range(spec[4]):
                    planned.append((site_index, spec[1]))
        else:
            points = company.get('plain_points', 2)
            planned.append(('plain', points))

        batches_barcodes = []
        if sites:
            by_site = {i: [] for i in range(len(sites))}
            for site_index, department in planned:
                wearer_no += 1
                employee = f"{company['code']}-E{wearer_no:02d}"
                service = next(batch['service'] for batch in company['batches'] if site_index in batch['sites'])
                contract = contracts[service]
                wearer = existing.get(employee) or save(dict(
                    entity='wearer', customer_id=cid, employee_code=employee,
                    name=f"{company['name']}着用{wearer_no}", status='在籍',
                    contract_ids=[contract['id']], site_id=sites[site_index]['id'], department=department,
                ))
                barcode = next_barcode()
                ensure_unit(wearer, contract, barcode)
                by_site[site_index].append(barcode)
                owned.append(barcode)
            for batch in company['batches']:
                barcodes = []
                for site_index in batch['sites']:
                    barcodes.extend(by_site[site_index])
                batches_barcodes.append((batch, barcodes))
        else:
            points = company.get('plain_points', 2)
            service = company['batches'][0]['service']
            contract = contracts[service]
            barcodes = []
            for _n in range(points):
                wearer_no += 1
                employee = f"{company['code']}-E{wearer_no:02d}"
                wearer = existing.get(employee) or save(dict(
                    entity='wearer', customer_id=cid, employee_code=employee,
                    name=f"{company['name']}着用{wearer_no}", status='在籍',
                    contract_ids=[contract['id']],
                ))
                barcode = next_barcode()
                ensure_unit(wearer, contract, barcode)
                barcodes.append(barcode)
                owned.append(barcode)
            # 同じ個体を日付の違う確定には使えないので、区分あり・なしは同じ納品日の記録手順だけ分ける。
            if len(company['batches']) == 1:
                batches_barcodes.append((company['batches'][0], barcodes))
            else:
                mid = max(1, len(barcodes) // 2)
                batches_barcodes.append((company['batches'][0], barcodes[:mid]))
                batches_barcodes.append((company['batches'][1], barcodes[mid:]))

        open_rows = [r for r in self.inbound_records(cid) if not r['confirmed']]
        if any(not is_delivery_code(r['barcode']) for r in open_rows):
            raise DemoError('DEMO_CUSTOMER_BUSY')

        confirmed_codes = set()
        with closing(self.cs._readonly(self.sort)) as conn:
            confirmed_codes = {row['barcode'] for row in conn.execute(
                'SELECT barcode FROM records WHERE customer_id=? AND confirmed=1 AND cancelled=0', (cid,)
            ) if is_delivery_code(row['barcode'])}

        for batch, barcodes in batches_barcodes:
            day = days[batch['day']]
            todo = [code for code in barcodes if code not in confirmed_codes]
            if not todo:
                continue
            self.cs.clear_inbound_customer(self.sort, USER)
            self.cs.select_inbound_customer(self.sort, USER, cid, self.stock)
            self.cs.select_inbound_category(self.sort, USER, batch['category'] or 'すべて', self.stock)
            for barcode in todo:
                self.record('入荷', barcode, cid, day, keep_scope=True)
            self.cs.clear_inbound_customer(self.sort, USER)
            self.cs.clear_outbound_customer(self.sort, USER)
            self.cs.select_outbound_customer(self.sort, USER, cid, self.stock)
            self.cs.set_outbound_level(self.sort, USER, 'customer', self.stock)
            for barcode in todo:
                self.record('出荷', barcode, cid, day, keep_scope=True)
            self.cs.clear_outbound_customer(self.sort, USER)
            try:
                self.cs.confirm(self.sort, USER, cid, self.rental, self.stock, self.desk, day)
                self.report.ok('納品書用の確定')
            except Exception as error:
                self.report.fail('納品書用の確定', error)
            finally:
                self.release()
            open_rows = [r for r in self.inbound_records(cid) if not r['confirmed']]
        return cid, len(sites), owned

    def seed_delivery(self, enabled):
        if not enabled:
            return
        self.group = '納品書用'
        self.ensure_delivery_factories()
        today = date.fromisoformat(self.today)
        days = [(today - timedelta(days=n)).isoformat() for n in range(DELIVERY_DAYS)]
        codes = set()
        companies = sites = 0
        for index, company in enumerate(DELIVERY_COMPANIES):
            try:
                _cid, site_count, owned = self.seed_delivery_company(index, company, days, codes)
                companies += 1
                sites += site_count
                codes.update(owned)
            except Exception as error:
                self.report.fail('納品書用の顧客', error)
            finally:
                self.release()
                self.clear_scopes()
        confirmations = 0
        delivery_days = set()
        with closing(self.cs._readonly(self.sort)) as conn:
            names = {company['name'] for company in DELIVERY_COMPANIES}
            for row in conn.execute('SELECT customer_name, delivery_date FROM confirmations'):
                if row['customer_name'] in names:
                    confirmations += 1
                    delivery_days.add(row['delivery_date'])
        self.report.demo_lines.append(
            f'納品書用の架空データ: 会社 {companies} / 拠点 {sites} / 確定 {confirmations} / 納品日 {len(delivery_days)}'
        )


def seed(folder, inbound=30, outbound=20, rng=None,
         demo_flags=DEMO_COUNT, demo_returns=DEMO_COUNT, demo_deletes=DEMO_COUNT,
         demo_inbound_customers=INBOUND_CUSTOMERS, demo_inbound_points=INBOUND_POINTS,
         demo_inbound_days=INBOUND_DAYS, no_existing=False, demo_delivery=1):
    report = Report()
    try:
        backup = create_backup(folder)
    except Exception as error:
        print(f'バックアップに失敗したため、何も変更せずに終了します。（{error_kind(error)}）')
        return 1
    print(f'バックアップを作成しました: {backup.name}')
    seeder = None
    try:
        with quiet():
            seeder = Seeder(folder, report, rng, (demo_flags, demo_returns, demo_deletes))
            seeder.prepare()
            try:
                cid, sites = seeder.ensure_demo()
                held = set()
                if not no_existing:
                    held = seeder.seed_existing(cid, inbound, outbound) or set()
                seeder.seed_demo_states(cid, sites)
                if no_existing:
                    seeder.seed_presentation_inbound(
                        demo_inbound_customers, demo_inbound_points, demo_inbound_days)
                else:
                    seeder.seed_inbound_customers(
                        demo_inbound_customers, demo_inbound_points, demo_inbound_days, cid, held)
                seeder.seed_delivery(demo_delivery)
            finally:
                seeder.release()
                seeder.clear_scopes()
    except Exception as error:
        report.fail('処理', error)
    finally:
        if seeder is not None:
            seeder.close()
    report.show()
    return 1 if report.failed() else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description='クリーニング仕分けの確認用データを作成・復元します。')
    parser.add_argument('action', nargs='?', default='seed', choices=('seed', 'restore'))
    parser.add_argument('--inbound', type=int, default=30, help='既存バーコードの入荷件数（既定 30）')
    parser.add_argument('--outbound', type=int, default=20, help='入荷のうち出荷する件数（既定 20）')
    parser.add_argument('--demo-flags', type=int, default=DEMO_COUNT, help=f'工場フラグを設定する架空バーコードの件数（既定 {DEMO_COUNT}）')
    parser.add_argument('--demo-returns', type=int, default=DEMO_COUNT, help=f'返却済にする架空バーコードの件数（既定 {DEMO_COUNT}）')
    parser.add_argument('--demo-deletes', type=int, default=DEMO_COUNT, help=f'削除の印を付ける架空バーコードの件数（既定 {DEMO_COUNT}）')
    parser.add_argument('--demo-inbound-customers', type=int, default=INBOUND_CUSTOMERS, help=f'未確定の入荷を作る顧客の数（既定 {INBOUND_CUSTOMERS}）')
    parser.add_argument('--demo-inbound-points', type=int, default=INBOUND_POINTS, help=f'顧客1社・1入荷日あたりの点数（既定 {INBOUND_POINTS}）')
    parser.add_argument('--demo-inbound-days', type=int, default=INBOUND_DAYS, help=f'入荷日の日数。今日から過去にさかのぼる（既定 {INBOUND_DAYS}）')
    parser.add_argument('--demo-delivery', type=int, default=1, help='納品書発行用の架空データを作る（既定 1。0 で作らない）')
    parser.add_argument('--no-existing', action='store_true', help='既存バーコードでの入荷・出荷を記録しない')
    args = parser.parse_args(argv)
    if args.inbound < 0 or args.outbound < 0 or args.outbound > args.inbound:
        parser.error('件数は 0 以上で、出荷件数は入荷件数以下にしてください。')
    if min(args.demo_flags, args.demo_returns, args.demo_deletes,
           args.demo_inbound_customers, args.demo_inbound_points, args.demo_inbound_days,
           args.demo_delivery) < 0:
        parser.error('架空データの件数は 0 以上にしてください。')
    try:
        if args.action == 'restore':
            return restore(data_dir())
        return seed(data_dir(), args.inbound, args.outbound, None, args.demo_flags, args.demo_returns, args.demo_deletes,
                    args.demo_inbound_customers, args.demo_inbound_points, args.demo_inbound_days, args.no_existing,
                    args.demo_delivery)
    except Exception as error:
        print(f'処理を中止しました。（{error_kind(error)}）')
        return 1


if __name__ == '__main__':
    sys.exit(main())
