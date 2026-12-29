"""メニュー別バックアップ「顧客・拠点（ユニフォーム・仕分け用）」。

ユニフォーム管理・クリーニング仕分けが参照する顧客・商品・拠点・部署だけを書き出し、
移し先へ追加のみで入れる。元ID → 移し先ID の対応表を data フォルダに残す。
"""
from __future__ import annotations

import copy
import json
import os
import re
import sqlite3
import unicodedata
import uuid
from contextlib import closing
from datetime import datetime
from pathlib import Path

import migration

MAP_NAME = 'customer-site-id-map.json'
SOURCE_DBS = ('rental.sqlite3', 'cleaning_sort.sqlite3')

STOCK_TABLES = ('customers', 'suppliers', 'products', 'product_sizes', 'product_suppliers',
                'customer_products', 'customer_product_processes')
DESK_TABLES = ('web_request_org_settings', 'web_request_departments', 'web_request_uniforms',
               'web_request_customer_settings', 'web_request_department_library',
               'web_request_department_targets', 'web_request_scope_settings',
               'web_request_site_aliases', 'customer_product_display_names',
               'web_request_product_display', 'web_request_product_order')
ALIASES_SQL = ('CREATE TABLE IF NOT EXISTS web_request_site_aliases(customer_id INTEGER NOT NULL,source TEXT NOT NULL,'
               'node_id TEXT NOT NULL,updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(customer_id,source))')

REF_COLUMNS = {
    'customer_id': 'customer',
    'product_id': 'product',
    'customer_product_id': 'customer_product',
    'site_id': 'site',
    'from_site_id': 'site',
    'to_site_id': 'site',
}
JSON_COLUMNS = {('loans', 'issued_snapshot'), ('events', 'payload')}
NO_SITE = {'', '__unassigned__', 'all'}
SPECIAL_CODES = {'', '別注', '不明', '要確認'}


def _err(msg):
    import split_backup
    return split_backup.SplitBackupError(msg)


# ------------------------------------------------------------------ helpers

def _connect(path):
    c = sqlite3.connect(str(path), timeout=30, isolation_level=None)
    c.row_factory = sqlite3.Row
    return c


def _tables(c, db='main'):
    return {r[0] for r in c.execute(f"SELECT name FROM {db}.sqlite_master WHERE type='table'")}


def _cols(c, table, db='main'):
    return [r[1] for r in c.execute(f'PRAGMA {db}.table_info("{table}")')]


def _rows(c, table, db='main', where='', args=()):
    if table not in _tables(c, db):
        return []
    sql = f'SELECT * FROM {db}."{table}"' + (f' WHERE {where}' if where else '')
    return [dict(r) for r in c.execute(sql, args)]


def _insert(c, table, row, db='main', keep_id=False):
    cols = [k for k in row if keep_id or k != 'id']
    names = ','.join(f'"{k}"' for k in cols)
    marks = ','.join('?' for _ in cols)
    return c.execute(f'INSERT INTO {db}."{table}" ({names}) VALUES({marks})', [row[k] for k in cols]).lastrowid


def _json(raw, default=None):
    if raw in (None, ''):
        return default
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return default


def _dump(value):
    return json.dumps(value, ensure_ascii=False)


def _int(value):
    if isinstance(value, bool) or value in (None, ''):
        return None
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def _site(value):
    s = str(value or '').strip()
    return None if s in NO_SITE else s


def _ref_value(kind, value):
    return _site(value) if kind == 'site' else _int(value)


def _name_key(value):
    return ' '.join(unicodedata.normalize('NFKC', str(value or '')).lower().split())


def _spec_key(value):
    t = str(value or '').strip()
    if t in ('加工なし', '刺繍なし'):
        t = ''
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', t))


def _dicts(value):
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def parse_ref(ref):
    """contracts.source_ref → (node_id, customer_id, department_id, contract_id)。"""
    text = str(ref or '')
    node = None
    if text.startswith('scope:'):
        parts = text.split(':', 2)
        if len(parts) < 3:
            return None
        node, text = parts[1], parts[2]
    parts = text.split(':', 2)
    if len(parts) != 3 or not parts[0].isdigit() or not parts[1] or not parts[2]:
        return None
    return node, int(parts[0]), parts[1], parts[2]


def _contract_key(k):
    return (_name_key(k.get('name')), str(k.get('service_type') or 'レンタル'), str(k.get('kind') or ''))


def _is_company(cfg):
    return isinstance(cfg, dict) and isinstance(cfg.get('company_contracts'), list)


def _expand(cfg):
    import web_request_company_contracts as company
    cfg = copy.deepcopy(cfg) if isinstance(cfg, dict) else {}
    cfg.setdefault('departments', [])
    return company.expand_company_contracts(cfg)


def _collapse(cfg):
    import web_request_company_contracts as company
    return company.collapse_company_contracts(copy.deepcopy(cfg))


def _contracts_of(cfg):
    out = list(_dicts(cfg.get('company_contracts')))
    for d in _dicts(cfg.get('departments')):
        out.extend(_dicts(d.get('contracts')))
    return out


def _config_ids(cfg):
    ids = {str(d.get('id')) for d in _dicts(cfg.get('departments'))}
    for k in _contracts_of(cfg):
        ids.add(str(k.get('id')))
        ids.update(str(u.get('id')) for u in _dicts(k.get('uniforms')))
    return ids


def _fresh_id(wanted, used):
    value = str(wanted or '')
    if not value or value in used or len(value) > 80:
        value = str(uuid.uuid4())
    used.add(value)
    return value


# ------------------------------------------------------------------ references

def _ref_tables(c):
    for t in sorted(_tables(c)):
        if t == 'sqlite_sequence':
            continue
        cols = _cols(c, t)
        refs = [(col, REF_COLUMNS[col]) for col in cols if col in REF_COLUMNS]
        js = [col for col in cols if (t, col) in JSON_COLUMNS]
        if refs or js:
            yield t, cols, refs, js


def _walk(value, fn):
    if isinstance(value, dict):
        fn(value)
        for v in value.values():
            _walk(v, fn)
    elif isinstance(value, list):
        for v in value:
            _walk(v, fn)


def collect_refs(c):
    """1つのDBから参照されているIDと部署名を集める。"""
    refs = {k: set() for k in ('customer', 'product', 'customer_product', 'site')}
    departments = set()
    contract_refs = set()
    paired = set()

    def take(row):
        for col, kind in REF_COLUMNS.items():
            if col in row:
                v = _ref_value(kind, row[col])
                if v is not None:
                    refs[kind].add(v)
        if _int(row.get('customer_product_id')) and _int(row.get('product_id')):
            paired.add(_int(row.get('product_id')))
        cid = _int(row.get('customer_id'))
        dep = row.get('department')
        if cid and isinstance(dep, str) and dep.strip():
            departments.add((cid, dep.strip()))

    for t, cols, rcols, js in _ref_tables(c):
        names = [col for col, _ in rcols]
        if 'department' in cols and 'customer_id' in cols:
            names.append('department')
        if names:
            sel = ','.join(f'"{n}"' for n in names)
            for r in c.execute(f'SELECT DISTINCT {sel} FROM "{t}"'):
                take(dict(zip(names, r)))
        for col in js:
            for (raw,) in c.execute(f'SELECT "{col}" FROM "{t}"'):
                _walk(_json(raw), take)
    tables = _tables(c)
    if 'contracts' in tables and 'source_ref' in _cols(c, 'contracts'):
        for (ref,) in c.execute('SELECT source_ref FROM contracts WHERE source_ref IS NOT NULL'):
            p = parse_ref(ref)
            if not p:
                continue
            contract_refs.add(ref)
            refs['customer'].add(p[1])
            if p[0]:
                refs['site'].add(p[0])
    if 'legacy_import_department_name_map' in tables:
        for sid, name in c.execute('SELECT site_id,name FROM legacy_import_department_name_map'):
            if _site(sid) and str(name or '').strip():
                departments.add((_site(sid), name.strip()))
    refs['departments'] = departments
    refs['contract_refs'] = contract_refs
    refs['paired'] = paired
    return refs


# ------------------------------------------------------------------ export

def _org_payload(c, db='main'):
    rows = _rows(c, 'web_request_org_settings', db, 'id=1')
    payload = _json(rows[0]['payload'], {}) if rows else {}
    payload.setdefault('nodes', [])
    return payload


def _legacy_config(c, cid, db='main'):
    deps = []
    for d in _rows(c, 'web_request_departments', db, 'customer_id=?', (cid,)):
        us = _rows(c, 'web_request_uniforms', db, 'department_id=?', (d['id'],))
        deps.append(dict(id=f"legacy-{d['id']}", name=d['name'], contracts=[dict(
            id=f"legacy-contract-{d['id']}", name='標準契約', kind='要設定', default_qty=1, active=True,
            uniforms=[dict(id=f"legacy-uniform-{u['id']}", customer_product_id=None, product_id=u['product_id'],
                           display_name=u['display_name'], description='', default_qty=1, sort_order=0,
                           photo='', active=bool(u['published'])) for u in us])]))
    return deps


def _default_config():
    import web_requests
    return web_requests.default_config()


def _customer_configs(c, cid, db='main'):
    lib = _rows(c, 'web_request_department_library', db, 'customer_id=?', (cid,))
    st = _rows(c, 'web_request_customer_settings', db, 'customer_id=?', (cid,))
    library = _expand(_json(lib[0]['config'], {})) if lib else None
    settings = _expand(_json(st[0]['draft'], {})) if st else None
    if settings is None:
        legacy = _legacy_config(c, cid, db)
        base = dict(_default_config(), departments=legacy)
    else:
        base = settings
    return dict(library=library, settings=settings, base=base,
                lib_version=lib[0]['version'] if lib else 0, st_version=st[0]['version'] if st else 0,
                main=library if library is not None else base)


def _write_subset(src, dest_path, picks):
    out = sqlite3.connect(str(dest_path))
    try:
        counts = {}
        for table, rows in picks.items():
            sql = src.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
            if not sql:
                continue
            out.execute(sql[0])
            cols = _cols(src, table)
            marks = ','.join('?' for _ in cols)
            out.executemany(f'INSERT INTO "{table}" VALUES({marks})', [[r[k] for k in cols] for r in rows])
            counts[table] = len(rows)
        out.commit()
        return counts
    finally:
        out.close()


def _filter_config(cfg, dep_ids, contract_ids):
    out = copy.deepcopy(cfg)
    out['departments'] = [d for d in _dicts(out.get('departments')) if str(d.get('id')) in dep_ids]
    if _is_company(out):
        keep = set(contract_ids)
        for d in out['departments']:
            keep.update(str(x) for x in d.get('contract_ids') or [])
        out['company_contracts'] = [k for k in _dicts(out['company_contracts']) if str(k.get('id')) in keep]
        for d in out['departments']:
            d['contract_ids'] = [x for x in d.get('contract_ids') or [] if str(x) in keep]
    return _collapse(out)


def export(data_dir, snap, work, zf, manifest):
    import split_backup as sb
    data_dir, work = Path(data_dir), Path(work)
    stock_db = data_dir / migration.STOCK_DB
    if not stock_db.is_file():
        raise _err('在庫管理のデータベースがありません。')
    sources = [data_dir / n for n in SOURCE_DBS if (data_dir / n).is_file()]
    if not sources:
        raise _err('ユニフォーム管理とクリーニング仕分けのデータベースがありません。')
    refs = {k: set() for k in ('customer', 'product', 'customer_product', 'site', 'departments', 'contract_refs', 'paired')}
    for path in sources:
        part = work / ('ref-' + path.name)
        migration._online_backup(path, part)
        with closing(_connect(part)) as c:
            for k, v in collect_refs(c).items():
                refs[k] |= v
    stock_snap = work / 'stock-snap.sqlite3'
    migration._online_backup(stock_db, stock_snap)
    with closing(_connect(snap)) as desk, closing(_connect(stock_snap)) as stock:
        nodes = _dicts(_org_payload(desk).get('nodes'))
        byid = {str(n.get('id')): n for n in nodes}
        customers = set(refs['customer'])
        for sid in refs['site']:
            if sid in byid and _int(byid[sid].get('customer_id')):
                customers.add(_int(byid[sid]['customer_id']))
        handles = {r['id']: r for r in _rows(stock, 'customer_products')}
        for hid in refs['customer_product']:
            if hid in handles:
                customers.add(handles[hid]['customer_id'])
        cust_rows = [r for r in _rows(stock, 'customers') if r['id'] in customers]
        customers = {r['id'] for r in cust_rows}

        dep_names, dep_ids, con_ids = {}, {}, {}
        for owner, name in refs['departments']:
            cid = owner if isinstance(owner, int) else _int((byid.get(owner) or {}).get('customer_id'))
            if cid in customers:
                dep_names.setdefault(cid, set()).add(_name_key(name))
        for ref in refs['contract_refs']:
            _, cid, did, kid = parse_ref(ref)
            con_ids.setdefault(cid, set()).add(kid)
            if did != 'company':
                dep_ids.setdefault(cid, set()).add(did)

        targets = {r['node_id']: r for r in _rows(desk, 'web_request_department_targets')}
        scopes = {r['node_id']: r for r in _rows(desk, 'web_request_scope_settings')}
        chosen_nodes = {sid for sid in refs['site'] if sid in byid}
        desk_picks = {t: [] for t in DESK_TABLES}
        carried = []
        for cid in sorted(customers):
            conf = _customer_configs(desk, cid)
            names, ids, kids = dep_names.get(cid, set()), set(dep_ids.get(cid, ())), set(con_ids.get(cid, ()))
            mine = [n for n in nodes if n.get('customer_id') == cid]
            scope_deps = []
            for n in mine:
                sc = scopes.get(n['id'])
                if sc:
                    patch = (_json(sc['draft'], {}) or {}).get('patch') or {}
                    scope_deps.extend(_dicts(patch.get('departments')))
            for cfg in (conf['main'], conf['base'], {'departments': scope_deps}):
                for d in _dicts(cfg.get('departments')):
                    did = str(d.get('id'))
                    uses = {str(k.get('id')) for k in _dicts(d.get('contracts'))} | {str(x) for x in d.get('contract_ids') or []}
                    if _name_key(d.get('name')) in names or uses & kids:
                        ids.add(did)
            for table, key, col in (('web_request_department_library', 'library', 'config'),
                                    ('web_request_customer_settings', 'settings', 'draft')):
                if conf[key] is None:
                    continue
                row = _rows(desk, table, where='customer_id=?', args=(cid,))[0]
                cfg = _filter_config(conf[key], ids, kids)
                carried.append(cfg)
                row[col] = _dump(cfg)
                if 'publication' in row:
                    row['publication'], row['status'] = None, 'draft'
                desk_picks[table].append(row)
            for d in _rows(desk, 'web_request_departments', where='customer_id=?', args=(cid,)):
                if _name_key(d['name']) in names or f"legacy-{d['id']}" in ids:
                    desk_picks['web_request_departments'].append(d)
                    desk_picks['web_request_uniforms'].extend(_rows(desk, 'web_request_uniforms', where='department_id=?', args=(d['id'],)))
            for n in mine:
                nid = n['id']
                if n.get('kind') == 'company':
                    chosen_nodes.add(nid)
                t = targets.get(nid)
                if t and set(map(str, _json(t['department_ids'], []))) & ids:
                    chosen_nodes.add(nid)
                sc = scopes.get(nid)
                if sc:
                    patch = (_json(sc['draft'], {}) or {}).get('patch') or {}
                    if any(str(d.get('id')) in ids for d in _dicts(patch.get('departments'))):
                        chosen_nodes.add(nid)
            dep_ids[cid] = ids

        for nid in list(chosen_nodes):
            parent = byid[nid].get('parent_id')
            while parent in byid and parent not in chosen_nodes:
                chosen_nodes.add(parent)
                parent = byid[parent].get('parent_id')
        kept_nodes = [n for n in nodes if n['id'] in chosen_nodes and n.get('customer_id') in customers]
        chosen_nodes = {n['id'] for n in kept_nodes}
        org_row = _rows(desk, 'web_request_org_settings', where='id=1')
        if org_row:
            org_row[0]['payload'] = _dump({'nodes': kept_nodes, 'customer_scopes': [], 'staff_scopes': []})
            desk_picks['web_request_org_settings'] = org_row
        for nid in sorted(chosen_nodes):
            ids = dep_ids.get(byid[nid]['customer_id'], set())
            if nid in targets:
                row = dict(targets[nid])
                row['department_ids'] = json.dumps([x for x in _json(row['department_ids'], []) if str(x) in ids])
                desk_picks['web_request_department_targets'].append(row)
            if nid in scopes:
                row = dict(scopes[nid])
                draft = _json(row['draft'], {}) or {}
                patch = draft.get('patch') or {}
                if 'departments' in patch:
                    patch['departments'] = [d for d in _dicts(patch['departments']) if str(d.get('id')) in ids]
                    carried.append({'departments': patch['departments']})
                row['draft'], row['publication'], row['status'] = _dump(draft), None, 'draft'
                desk_picks['web_request_scope_settings'].append(row)
        desk_picks['web_request_site_aliases'] = [r for r in _rows(desk, 'web_request_site_aliases')
                                                  if r['customer_id'] in customers and r['node_id'] in chosen_nodes]

        hids, pids = set(refs['customer_product']), set(refs['product'])
        for cfg in carried:
            for k in _contracts_of(cfg):
                for u in _dicts(k.get('uniforms')):
                    if _int(u.get('customer_product_id')):
                        hids.add(_int(u['customer_product_id']))
                    if _int(u.get('product_id')):
                        pids.add(_int(u['product_id']))
        pids.update(r['product_id'] for r in desk_picks['web_request_uniforms'])
        cp_rows = [r for i, r in handles.items() if i in hids and r['customer_id'] in customers]
        hids = {r['id'] for r in cp_rows}
        pids.update(r['product_id'] for r in cp_rows)
        procs = [r for r in _rows(stock, 'customer_product_processes') if r['customer_product_id'] in hids]
        pids.update(r['process_product_id'] for r in procs)
        products = {r['id']: r for r in _rows(stock, 'products')}
        stack = list(pids)
        while stack:
            p = products.get(stack.pop())
            m = _int(p.get('merged_into_id')) if p else None
            if m and m not in pids:
                pids.add(m)
                stack.append(m)
        p_rows = [r for i, r in products.items() if i in pids]
        pids = {r['id'] for r in p_rows}
        psup = [r for r in _rows(stock, 'product_suppliers') if r['product_id'] in pids]
        sids = {r['supplier_id'] for r in psup} | {r.get('supplier_id') for r in p_rows}
        stock_picks = {
            'customers': cust_rows,
            'suppliers': [r for r in _rows(stock, 'suppliers') if r['id'] in sids],
            'products': p_rows,
            'product_sizes': [r for r in _rows(stock, 'product_sizes') if r['product_id'] in pids],
            'product_suppliers': psup,
            'customer_products': cp_rows,
            'customer_product_processes': procs,
        }
        desk_picks['customer_product_display_names'] = [
            r for r in _rows(desk, 'customer_product_display_names')
            if r['customer_id'] in customers and r['customer_product_id'] in hids]
        desk_picks['web_request_product_display'] = [r for r in _rows(desk, 'web_request_product_display') if r['product_id'] in pids]
        desk_picks['web_request_product_order'] = [r for r in _rows(desk, 'web_request_product_order')
                                                   if r['customer_id'] in customers and r['product_id'] in pids]
        counts = _write_subset(stock, work / sb.STOCK_NAME, stock_picks)
        counts.update(_write_subset(desk, work / sb.DB_NAME, desk_picks))
    zf.write(work / sb.STOCK_NAME, sb.STOCK_NAME)
    zf.write(work / sb.DB_NAME, sb.DB_NAME)
    manifest['counts'] = counts
    manifest['contractRefs'] = sorted(r for r in refs['contract_refs'] if parse_ref(r)[1] in customers)
    manifest['referencedSites'] = sorted(refs['site'] & chosen_nodes)


# ------------------------------------------------------------------ merge

class _Merge:
    def __init__(self, live, sstock, sdesk, manifest, umap):
        self.live, self.sstock, self.sdesk = live, sstock, sdesk
        self.manifest, self.umap = manifest, umap
        self.maps = {k: {} for k in ('customer', 'supplier', 'product', 'customer_product', 'site')}
        self.summary = {k: {'add': 0, 'match': 0} for k in ('customer', 'product', 'site', 'department')}
        self.configs = {}
        self.refs = {}

    def count(self, kind, added):
        self.summary[kind]['add' if added else 'match'] += 1

    def run(self):
        self.check()
        self.customers()
        self.suppliers()
        self.products()
        self.customer_products()
        self.nodes()
        for cid in self.maps['customer']:
            self.config(cid)
        self.extras()
        return self

    def check(self):
        import split_backup as sb
        problems = []
        for src, db, allowed in ((self.sstock, 's', STOCK_TABLES), (self.sdesk, 'main', DESK_TABLES)):
            have = _tables(self.live, db)
            for t in sorted(_tables(src) - {'sqlite_sequence'}):
                if t not in allowed:
                    raise _err(f'ZIPに対象外の表「{t}」が含まれているため復元を中止しました。')
                if not src.execute(f'SELECT 1 FROM "{t}" LIMIT 1').fetchone():
                    continue
                if t == 'web_request_site_aliases' and t not in have:
                    self.live.execute(ALIASES_SQL)
                    have.add(t)
                if t not in have:
                    problems.append(f'表「{t}」がこのPCにありません（アプリが古い可能性があります）。')
                    continue
                src_cols = _cols(src, t)
                info = {r[1]: r for r in self.live.execute(f'PRAGMA {db}.table_info("{t}")')}
                extra = [x for x in src_cols if x not in info]
                if extra:
                    problems.append(f'表「{t}」の列 {", ".join(extra)} がこのPCにありません（アプリを更新してください）。')
                for name, r in info.items():
                    if name not in src_cols and r[3] and r[4] is None and not r[5]:
                        problems.append(f'表「{t}」の必須列「{name}」がZIPにありません（ZIP側のアプリが古い可能性があります）。')
        if problems:
            raise sb.SplitBackupError('このPCのデータ形式と合わないため復元を中止しました。\n' + '\n'.join(problems))

    def customers(self):
        live = _rows(self.live, 'customers', 's')
        by_name = {r['name']: r['id'] for r in live}
        codes = {r.get('customer_code') for r in live if r.get('customer_code')}
        for r in _rows(self.sstock, 'customers'):
            dest = by_name.get(r['name'])
            self.count('customer', dest is None)
            if dest is None:
                row = dict(r)
                if row.get('customer_code') in codes:
                    row['customer_code'] = ''
                dest = _insert(self.live, 'customers', row, 's')
                by_name[r['name']] = dest
            self.maps['customer'][r['id']] = dest

    def suppliers(self):
        by_name = {r['name']: r['id'] for r in _rows(self.live, 'suppliers', 's')}
        for r in _rows(self.sstock, 'suppliers'):
            dest = by_name.get(r['name'])
            if dest is None:
                dest = by_name[r['name']] = _insert(self.live, 'suppliers', r, 's')
            self.maps['supplier'][r['id']] = dest

    def products(self):
        live = [r for r in _rows(self.live, 'products', 's') if not r.get('merged_into_id')]
        src = _rows(self.sstock, 'products')
        used = set()
        added = {}

        def ident(r):
            return (str(r.get('code') or '').strip(), _name_key(r.get('name')), _name_key(r.get('color')),
                    str(r.get('category') or ''))

        for r in sorted(src, key=lambda x: (bool(x.get('merged_into_id')), x['id'])):
            code = str(r.get('code') or '').strip()
            if code not in SPECIAL_CODES:
                cands = [p for p in live if str(p.get('code') or '').strip() == code]
            else:
                cands = [p for p in live if ident(p) == ident(r)]
            free = [p for p in cands if p['id'] not in used]
            pick = next((p for p in free if ident(p) == ident(r)), free[0] if free else None)
            if pick is None and cands and code not in SPECIAL_CODES:
                pick = cands[0]
            if pick is not None:
                dest = pick['id']
            else:
                row = dict(r)
                if 'supplier_id' in row:
                    row['supplier_id'] = self.maps['supplier'].get(row['supplier_id'])
                if 'display_no' in row:
                    row['display_no'] = ''
                if 'merged_into_id' in row:
                    row['merged_into_id'] = None
                dest = _insert(self.live, 'products', row, 's')
                added[r['id']] = dest
            used.add(dest)
            self.maps['product'][r['id']] = dest
        for r in src:
            m = self.maps['product'].get(r.get('merged_into_id'))
            if r['id'] in added and m and m != added[r['id']]:
                self.live.execute('UPDATE s.products SET merged_into_id=? WHERE id=?', (m, added[r['id']]))
        self.added_products = set(added)
        sizes = {(r['product_id'], r['label']) for r in _rows(self.live, 'product_sizes', 's')}
        for r in _rows(self.sstock, 'product_sizes'):
            pid = self.maps['product'].get(r['product_id'])
            if pid and (pid, r['label']) not in sizes:
                sizes.add((pid, r['label']))
                _insert(self.live, 'product_sizes', dict(r, product_id=pid), 's')
        for r in _rows(self.sstock, 'product_suppliers'):
            pid, sid = added.get(r['product_id']), self.maps['supplier'].get(r['supplier_id'])
            if pid and sid:
                _insert(self.live, 'product_suppliers', dict(r, product_id=pid, supplier_id=sid), 's')

    def customer_products(self):
        live = {}
        for r in _rows(self.live, 'customer_products', 's'):
            live.setdefault((r['customer_id'], r['product_id']), []).append(r)
        used, added, linked = set(), {}, set()
        for r in _rows(self.sstock, 'customer_products'):
            cid, pid = self.maps['customer'].get(r['customer_id']), self.maps['product'].get(r['product_id'])
            if not cid or not pid:
                continue
            linked.add(r['product_id'])
            peers = live.setdefault((cid, pid), [])
            free = [p for p in peers if p['id'] not in used]
            pick = next((p for p in free if p['embroidery'] == r['embroidery']), None)
            if pick is None:
                pick = next((p for p in free if _spec_key(p['embroidery']) == _spec_key(r['embroidery'])), None)
            if pick is None:
                pick = next((p for p in peers if p['embroidery'] == r['embroidery']), None)
            self.count('product', pick is None)
            if pick is not None:
                dest = pick['id']
            else:
                row = dict(r, customer_id=cid, product_id=pid)
                if row.get('is_standard') and any(p.get('is_standard') for p in peers):
                    row['is_standard'] = 0
                dest = _insert(self.live, 'customer_products', row, 's')
                peers.append(dict(row, id=dest))
                added[r['id']] = dest
            used.add(dest)
            self.maps['customer_product'][r['id']] = dest
        procs = _rows(self.sstock, 'customer_product_processes')
        for r in procs:
            hid, pid = added.get(r['customer_product_id']), self.maps['product'].get(r['process_product_id'])
            if hid and pid:
                _insert(self.live, 'customer_product_processes', dict(r, customer_product_id=hid, process_product_id=pid), 's')
        support = {r['process_product_id'] for r in procs} | {r.get('merged_into_id') for r in _rows(self.sstock, 'products')}
        for pid in self.maps['product']:
            if pid not in linked and pid not in support:
                self.count('product', pid in self.added_products)

    def nodes(self):
        import site_name_key
        src = _dicts(_org_payload(self.sdesk).get('nodes'))
        payload = _org_payload(self.live)
        nodes = payload['nodes']
        taken = {str(n.get('id')) for n in nodes}
        referenced = set(self.manifest.get('referencedSites') or [])
        rank = {'company': 0, 'region': 1, 'site': 2}
        changed = False
        smap = self.maps['site']
        for n in sorted(src, key=lambda x: rank.get(x.get('kind'), 3)):
            cid = self.maps['customer'].get(n.get('customer_id'))
            if not cid:
                continue
            kind = n.get('kind')
            parent = None
            if kind == 'company':
                pick = next((d for d in nodes if d.get('kind') == 'company' and d.get('customer_id') == cid), None)
            else:
                parent = smap.get(n.get('parent_id'))
                if not parent:
                    continue
                root = next((d for d in nodes if d.get('kind') == 'company' and d.get('customer_id') == cid), {})
                company = root.get('name') or ''

                def key(name):
                    if kind == 'site':
                        ks = site_name_key.site_keys(name, company)
                        return ks[0] if ks else _name_key(name)
                    return _name_key(name)
                pick = next((d for d in nodes if d.get('parent_id') == parent and d.get('kind') == kind
                             and (key(d.get('name')) == key(n.get('name')) or _name_key(d.get('name')) == _name_key(n.get('name')))), None)
            if kind == 'site' or (kind == 'company' and n['id'] in referenced):
                self.count('site', pick is None)
            if pick is None:
                pick = dict(copy.deepcopy(n), id=_fresh_id(n['id'], taken), parent_id=parent, customer_id=cid)
                nodes.append(pick)
                changed = True
            smap[n['id']] = pick['id']
        if changed:
            payload.setdefault('customer_scopes', [])
            payload.setdefault('staff_scopes', [])
            self.live.execute('INSERT OR IGNORE INTO web_request_org_settings(id) VALUES(1)')
            self.live.execute('UPDATE web_request_org_settings SET version=version+1,payload=? WHERE id=1', (_dump(payload),))
        self.live_nodes = {n['id']: n for n in nodes}

    # ---- department / contract configs

    def user(self, value):
        return self.umap.get(_int(value)) if _int(value) else None

    def fix_config(self, cfg):
        for key in ('primary_user_id', 'backup_user_id'):
            if key in cfg:
                cfg[key] = self.user(cfg[key])
        if cfg.get('primary_user_id') and cfg.get('primary_user_id') == cfg.get('backup_user_id'):
            cfg['backup_user_id'] = None
        for k in _contracts_of(cfg):
            for u in _dicts(k.get('uniforms')):
                self.fix_uniform(u)
        return cfg

    def fix_uniform(self, u):
        if _int(u.get('customer_product_id')):
            hid = self.maps['customer_product'].get(_int(u['customer_product_id']))
            u['customer_product_id'] = hid
            if hid:
                u['product_id'] = self.live.execute('SELECT product_id FROM s.customer_products WHERE id=?', (hid,)).fetchone()[0]
                return
        if _int(u.get('product_id')):
            u['product_id'] = self.maps['product'].get(_int(u['product_id']))

    def add_contract(self, k, used, umap):
        k = copy.deepcopy(k)
        k['id'] = _fresh_id(k.get('id'), used)
        for u in _dicts(k.get('uniforms')):
            old = str(u.get('id'))
            u['id'] = _fresh_id(old, used)
            umap[old] = u['id']
            u.pop('_source', None)
            self.fix_uniform(u)
        return k

    def match_contract(self, k, pool, claimed, umap):
        free = [p for p in pool if str(p.get('id')) not in claimed and _contract_key(p) == _contract_key(k)]
        pick = next((p for p in free if str(p.get('id')) == str(k.get('id'))), free[0] if free else None)
        if pick is None:
            return None
        claimed.add(str(pick['id']))
        for u in _dicts(k.get('uniforms')):
            hid = self.maps['customer_product'].get(_int(u.get('customer_product_id')))
            for v in _dicts(pick.get('uniforms')):
                if (hid and v.get('customer_product_id') == hid) or (not hid and _name_key(v.get('display_name')) == _name_key(u.get('display_name'))):
                    umap[str(u.get('id'))] = str(v.get('id'))
                    break
        return pick

    def merge_config(self, src, dest, ids, count=False):
        """dest に無い部署・契約だけを足す。ids に元ID→移し先IDを記録する。"""
        dmap, kmap, umap = ids['department'], ids['contract'], ids['uniform']
        used = _config_ids(dest)
        changed = False
        dest_company = _is_company(dest)
        claimed_k = set()

        def place(k, pool):
            nonlocal changed
            old = str(k.get('id'))
            if old in kmap:
                hit = next((p for p in pool if str(p.get('id')) == kmap[old]), None)
                if hit is not None:
                    return hit
            hit = self.match_contract(k, pool, claimed_k, umap)
            if hit is None:
                hit = self.add_contract(dict(k, id=kmap.get(old, old)), used, umap)
                pool.append(hit)
                changed = True
            claimed_k.add(str(hit['id']))
            kmap.setdefault(old, str(hit['id']))
            return hit

        if dest_company:
            for k in _dicts(src.get('company_contracts')):
                place(k, dest['company_contracts'])
        dest_deps = dest.setdefault('departments', [])
        claimed_d = set()
        for d in _dicts(src.get('departments')):
            old = str(d.get('id'))
            free = [x for x in _dicts(dest_deps) if str(x.get('id')) not in claimed_d and _name_key(x.get('name')) == _name_key(d.get('name'))]
            hit = next((x for x in free if str(x.get('id')) == dmap.get(old, old)), free[0] if free else None)
            if count:
                self.count('department', hit is None)
            if hit is None:
                hit = {key: copy.deepcopy(v) for key, v in d.items() if key not in ('contracts', 'contract_ids')}
                hit['id'] = _fresh_id(dmap.get(old, old), used)
                hit['contracts'] = []
                if dest_company:
                    hit['contract_ids'] = []
                dest_deps.append(hit)
                changed = True
            claimed_d.add(str(hit['id']))
            dmap.setdefault(old, str(hit['id']))
            for k in _dicts(d.get('contracts')):
                if dest_company:
                    placed = place(k, dest['company_contracts'])
                    links = hit.setdefault('contract_ids', [])
                    if str(placed['id']) not in [str(x) for x in links]:
                        links.append(placed['id'])
                        hit['contracts'] = list(hit.get('contracts') or []) + [copy.deepcopy(placed)]
                        changed = True
                else:
                    place(k, hit.setdefault('contracts', []))
        if not dest_company:
            for k in _dicts(src.get('company_contracts')):
                old = str(k.get('id'))
                if old in kmap:
                    continue
                owner = next((x for x in _dicts(dest_deps) for p in _dicts(x.get('contracts')) if _contract_key(p) == _contract_key(k)), None)
                if owner is None:
                    owner = next((x for x in _dicts(dest_deps) if str(x.get('id')) in dmap.values()), None)
                if owner is None:
                    owner = next((x for x in _dicts(dest_deps) if x.get('id') == 'uniform-import'), None)
                if owner is None:
                    owner = dict(id=_fresh_id('uniform-import', used), name='ユニフォーム管理から引継ぎ', contracts=[])
                    dest_deps.append(owner)
                    changed = True
                placed = place(k, owner.setdefault('contracts', []))
                ids['owner'][old] = str(owner['id'])
                kmap[old] = str(placed['id'])
            for d in _dicts(src.get('departments')):
                for k in _dicts(d.get('contracts')):
                    ids['owner'].setdefault(str(k.get('id')), dmap[str(d.get('id'))])
        return changed

    def config(self, cid):
        dcid = self.maps['customer'][cid]
        src = _customer_configs(self.sdesk, cid)
        dst = _customer_configs(self.live, dcid)
        ids = {'department': {}, 'contract': {}, 'uniform': {}, 'owner': {}}
        self.configs[cid] = ids
        fresh = dst['library'] is None and dst['settings'] is None and not dst['base']['departments']
        src_main = src['main']
        has_src = bool(_dicts(src_main.get('departments')) or _dicts(src_main.get('company_contracts')))
        if fresh:
            target = 'library' if src['library'] is not None else 'settings'
            dest_main = copy.deepcopy(src_main)
            self.fix_config(dest_main)
            dest_main['departments'] = []
            if _is_company(dest_main):
                dest_main['company_contracts'] = []
        else:
            target = 'library' if dst['library'] is not None else 'settings'
            dest_main = copy.deepcopy(dst['main'])
        ids['company'] = _is_company(dest_main)
        ids['library'] = target == 'library'
        changed = self.merge_config(src_main, dest_main, ids, count=True)
        if fresh and src['library'] is None and src['settings'] is None:
            pass  # 旧形式の部署だけなら下の web_request_departments で引き継ぐ
        elif changed or (fresh and (src['library'] is not None or src['settings'] is not None) and has_src):
            if target == 'library':
                self.live.execute('INSERT INTO web_request_department_library(customer_id,version,config) VALUES(?,?,?) '
                                  'ON CONFLICT(customer_id) DO UPDATE SET version=excluded.version,config=excluded.config',
                                  (dcid, dst['lib_version'] + 1, _dump(_collapse(dest_main))))
            else:
                self.live.execute('INSERT INTO web_request_customer_settings(customer_id,version,draft,publication,status) VALUES(?,?,?,NULL,\'draft\') '
                                  'ON CONFLICT(customer_id) DO UPDATE SET version=excluded.version,draft=excluded.draft',
                                  (dcid, dst['st_version'] + 1, _dump(_collapse(dest_main))))
        if target == 'library' and src['settings'] is not None and dst['settings'] is None and fresh:
            second = self.fix_config(copy.deepcopy(src['settings']))
            second['departments'] = []
            if _is_company(second):
                second['company_contracts'] = []
            mirror = {'department': dict(ids['department']), 'contract': dict(ids['contract']), 'uniform': {}, 'owner': {}}
            self.merge_config(src['settings'], second, mirror)
            self.live.execute("INSERT INTO web_request_customer_settings(customer_id,version,draft,publication,status) VALUES(?,1,?,NULL,'draft')",
                              (dcid, _dump(_collapse(second))))
        elif target == 'library' and dst['settings'] is not None and src['settings'] is not None:
            second = copy.deepcopy(dst['settings'])
            mirror = {'department': dict(ids['department']), 'contract': dict(ids['contract']), 'uniform': {}, 'owner': {}}
            if self.merge_config(src['settings'], second, mirror):
                self.live.execute('UPDATE web_request_customer_settings SET version=version+1,draft=? WHERE customer_id=?',
                                  (_dump(_collapse(second)), dcid))

        legacy_only = fresh and src['library'] is None and src['settings'] is None
        have = {_name_key(r['name']): r['id'] for r in _rows(self.live, 'web_request_departments', where='customer_id=?', args=(dcid,))}
        for d in _rows(self.sdesk, 'web_request_departments', where='customer_id=?', args=(cid,)):
            key = _name_key(d['name'])
            new = have.get(key)
            if new is None:
                new = have[key] = _insert(self.live, 'web_request_departments', dict(d, customer_id=dcid))
                for u in _rows(self.sdesk, 'web_request_uniforms', where='department_id=?', args=(d['id'],)):
                    pid = self.maps['product'].get(u['product_id'])
                    if pid:
                        _insert(self.live, 'web_request_uniforms', dict(u, department_id=new, product_id=pid))
            if legacy_only:
                ids['department'][f"legacy-{d['id']}"] = f'legacy-{new}'
                ids['contract'][f"legacy-contract-{d['id']}"] = f'legacy-contract-{new}'
                ids['owner'][f"legacy-contract-{d['id']}"] = f'legacy-{new}'

        smap = self.maps['site']
        if target == 'library':
            targets = _rows(self.sdesk, 'web_request_department_targets', where='customer_id=?', args=(cid,))
            if src['library'] is None and ids['department']:
                import web_request_organizations as organizations
                org = {'nodes': list(self.live_nodes.values())}
                back = {n: s for s, n in smap.items()}
                targets = [dict(node_id=back.get(n['id'], n['id']), customer_id=cid, version=1,
                                department_ids=json.dumps(list(ids['department'])), _dest=n['id'])
                           for n in org['nodes'] if n.get('customer_id') == dcid and organizations.personnel_enabled(org, n)]
            for r in targets:
                r = dict(r)
                nid = r.pop('_dest', None) or smap.get(r['node_id'])
                if not nid:
                    continue
                want = [ids['department'][str(x)] for x in _json(r['department_ids'], []) if str(x) in ids['department']]
                cur = _rows(self.live, 'web_request_department_targets', where='node_id=?', args=(nid,))
                if not cur:
                    if want:
                        _insert(self.live, 'web_request_department_targets', dict(r, node_id=nid, customer_id=dcid, department_ids=json.dumps(want)))
                else:
                    old = _json(cur[0]['department_ids'], [])
                    more = [x for x in want if x not in old]
                    if more:
                        self.live.execute('UPDATE web_request_department_targets SET version=version+1,department_ids=? WHERE node_id=?',
                                          (json.dumps(old + more), nid))
        else:
            for r in _rows(self.sdesk, 'web_request_scope_settings', where='customer_id=?', args=(cid,)):
                nid = smap.get(r['node_id'])
                if not nid or _rows(self.live, 'web_request_scope_settings', where='node_id=?', args=(nid,)):
                    continue
                draft = _json(r['draft'], {}) or {}
                patch = draft.get('patch') or {}
                for key in ('primary_user_id', 'backup_user_id'):
                    if key in patch:
                        patch[key] = self.user(patch[key])
                deps = []
                for d in _dicts(patch.get('departments')):
                    old = str(d.get('id'))
                    if old not in ids['department']:
                        if d.get('_existing') or d.get('_delete'):
                            continue
                        self.count('department', True)
                        ids['department'][old] = old
                    d['id'] = ids['department'][old]
                    ks = []
                    for k in _dicts(d.get('contracts')):
                        ko = str(k.get('id'))
                        if ko not in ids['contract']:
                            if k.get('_existing') or k.get('_delete'):
                                continue
                            ids['contract'][ko] = ko
                            ids['owner'][ko] = d['id']
                        k['id'] = ids['contract'][ko]
                        us = []
                        for u in _dicts(k.get('uniforms')):
                            uo = str(u.get('id'))
                            if uo not in ids['uniform'] and (u.get('_existing') or u.get('_delete')):
                                continue
                            u['id'] = ids['uniform'].get(uo, uo)
                            self.fix_uniform(u)
                            us.append(u)
                        if 'uniforms' in k:
                            k['uniforms'] = us
                        ks.append(k)
                    if 'contracts' in d:
                        d['contracts'] = ks
                    deps.append(d)
                if 'departments' in patch:
                    patch['departments'] = deps
                _insert(self.live, 'web_request_scope_settings',
                        dict(r, node_id=nid, customer_id=dcid, draft=_dump(draft), publication=None, status='draft'))

        mine = [r for r in self.manifest.get('contractRefs') or [] if (parse_ref(r) or (0, 0))[1] == cid]
        for ref in sorted(mine, key=lambda r: (r.startswith('scope:'), r)):
            p = parse_ref(ref)
            new = self.dest_ref(p, ids)
            if not new:
                continue
            if new in self.refs.values():
                # 形式の違いで同じ契約に重なる分は、別の参照先として残す
                new = f'scope:{self.maps["site"].get(p[0], p[0] or "dup")}:{new}'
            self.refs[ref] = new

    def dest_ref(self, p, ids):
        node, cid, did, kid = p
        dcid = self.maps['customer'][cid]
        k2 = ids['contract'].get(kid)
        if not k2:
            return None
        if ids['company']:
            return f'{dcid}:company:{k2}'
        d2 = ids['department'].get(did) if did != 'company' else ids['owner'].get(kid)
        if not d2:
            return None
        ref = f'{dcid}:{d2}:{k2}'
        if node:
            n2 = self.maps['site'].get(node)
            if not n2:
                return None
            if ids['library']:
                return f'scope:{n2}:{ref}'
            sc = _rows(self.live, 'web_request_scope_settings', where='node_id=?', args=(n2,))
            if sc and (_json(sc[0]['draft'], {}) or {}).get('mode') == 'custom':
                return f'scope:{n2}:{ref}'
            return ref
        if ids['library']:
            # 移し先が部署ライブラリなら、その部署を割り当てた拠点の契約へつなぐ
            company = next((n for n in self.live_nodes.values() if n.get('kind') == 'company' and n.get('customer_id') == dcid), None)
            rows = [r for r in _rows(self.live, 'web_request_department_targets', where='customer_id=?', args=(dcid,))
                    if d2 in _json(r['department_ids'], [])]
            if rows and not (company and any(r['node_id'] == company['id'] for r in rows)):
                return f"scope:{rows[0]['node_id']}:{ref}"
        return ref

    def extras(self):
        m = self.maps
        for r in _rows(self.sdesk, 'web_request_site_aliases'):
            cid, nid = m['customer'].get(r['customer_id']), m['site'].get(r['node_id'])
            if cid and nid:
                self.live.execute('INSERT OR IGNORE INTO web_request_site_aliases(customer_id,source,node_id,updated_at) VALUES(?,?,?,?)',
                                  (cid, r['source'], nid, r['updated_at']))
        for r in _rows(self.sdesk, 'customer_product_display_names'):
            cid, hid = m['customer'].get(r['customer_id']), m['customer_product'].get(r['customer_product_id'])
            if cid and hid and not _rows(self.live, 'customer_product_display_names', where='customer_id=? AND customer_product_id=?', args=(cid, hid)):
                _insert(self.live, 'customer_product_display_names', dict(r, customer_id=cid, customer_product_id=hid))
        for r in _rows(self.sdesk, 'web_request_product_display'):
            pid = m['product'].get(r['product_id'])
            if pid and not _rows(self.live, 'web_request_product_display', where='product_id=?', args=(pid,)):
                _insert(self.live, 'web_request_product_display', dict(r, product_id=pid, updated_by=self.user(r.get('updated_by'))))
        for r in _rows(self.sdesk, 'web_request_product_order'):
            cid, pid = m['customer'].get(r['customer_id']), m['product'].get(r['product_id'])
            if cid and pid and not _rows(self.live, 'web_request_product_order', where='customer_id=? AND product_id=?', args=(cid, pid)):
                _insert(self.live, 'web_request_product_order', dict(r, customer_id=cid, product_id=pid, updated_by=self.user(r.get('updated_by'))))

    def id_map(self):
        out = {k: {str(a): b for a, b in self.maps[k].items()} for k in ('customer', 'product', 'customer_product', 'site')}
        out['department'] = {str(c): v['department'] for c, v in self.configs.items()}
        out['contract'] = {str(c): v['contract'] for c, v in self.configs.items()}
        out['contract_ref'] = self.refs
        out['sourceCreatedAt'] = self.manifest.get('createdAt')
        out['savedAt'] = datetime.now().isoformat(timespec='seconds')
        return out


def _open_sources(work):
    import split_backup as sb
    paths = [Path(work) / sb.STOCK_NAME, Path(work) / sb.DB_NAME]
    for p in paths:
        if not p.is_file():
            raise _err('ZIPに顧客・拠点のデータがありません。')
        if not migration._integrity_ok(p):
            raise _err('ZIP内の顧客・拠点のデータが壊れています。')
    return _connect(paths[0]), _connect(paths[1])


def _run(live, work, manifest):
    import split_backup as sb
    umap, _ = sb._user_map(manifest.get('sourceUsers') or [], sb._users_list(live), None)
    sstock, sdesk = _open_sources(work)
    try:
        return _Merge(live, sstock, sdesk, manifest, umap).run()
    finally:
        sstock.close()
        sdesk.close()


def _live_paths(data_dir):
    data_dir = Path(data_dir)
    stock = data_dir / migration.STOCK_DB
    if not stock.is_file():
        raise _err('このPCに在庫管理のデータベースがありません。先に在庫管理を一度開いてください。')
    return data_dir / migration.INSTRUCTIONS_DB, stock


def preview(data_dir, work, manifest):
    """作業フォルダの複製で照合し、件数だけを返す。"""
    desk, stock = _live_paths(data_dir)
    copies = []
    for src in (desk, stock):
        dest = Path(work) / ('preview-' + src.name)
        # mode=ro は WAL の付随ファイルを残すため、通常接続で読むだけにする
        with closing(_connect(src)) as c, closing(sqlite3.connect(str(dest))) as d:
            c.backup(d)
        copies.append(dest)
    live = _connect(copies[0])
    try:
        live.execute('ATTACH DATABASE ? AS s', (str(copies[1]),))
        live.execute('BEGIN')
        return _run(live, work, manifest).summary
    finally:
        live.close()


def restore(data_dir, work, manifest):
    desk, stock = _live_paths(data_dir)
    live = _connect(desk)
    try:
        live.execute('ATTACH DATABASE ? AS s', (str(stock),))
        live.execute('BEGIN IMMEDIATE')
        try:
            merged = _run(live, work, manifest)
            live.execute('COMMIT')
        except Exception:
            live.execute('ROLLBACK')
            raise
    finally:
        live.close()
    path = Path(data_dir) / MAP_NAME
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(merged.id_map(), ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, path)
    return merged.summary


# ------------------------------------------------------------------ remap

def load_map(data_dir):
    path = Path(data_dir) / MAP_NAME
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        for k in ('customer', 'product', 'customer_product', 'site'):
            if not isinstance(data.get(k), dict):
                raise ValueError(k)
        return data
    except (OSError, ValueError, AttributeError) as e:
        raise _err(f'顧客・拠点のID対応表（{MAP_NAME}）を読めません。') from e


def remap_status(c, idmap):
    refs = collect_refs(c)
    idmap = idmap or {}

    def missing(kind, values):
        table = idmap.get(kind) or {}
        return sum(1 for v in values if str(v) not in table)

    products = missing('customer_product', refs['customer_product']) + missing('product', refs['product'] - refs['paired'])
    return {'hasMap': bool(idmap), 'missing': {
        'customer': missing('customer', refs['customer']),
        'product': products,
        'site': missing('site', refs['site']),
    }}


def _mapped(idmap, kind, value):
    v = _ref_value(kind, value)
    if v is None:
        return value
    new = idmap[kind].get(str(v))
    if new is None:
        return value
    return str(new) if isinstance(value, str) else new


def _mapped_ref(idmap, ref):
    p = parse_ref(ref)
    if not p:
        return ref
    exact = (idmap.get('contract_ref') or {}).get(ref)
    if exact:
        return exact
    node, cid, did, kid = p
    c2 = idmap['customer'].get(str(cid))
    if c2 is None:
        return ref
    d2 = (idmap.get('department') or {}).get(str(cid), {}).get(did, did)
    k2 = (idmap.get('contract') or {}).get(str(cid), {}).get(kid, kid)
    out = f'{c2}:{d2}:{k2}'
    return f"scope:{idmap['site'].get(node, node)}:{out}" if node else out


def _remap_dict(idmap, row):
    for col, kind in REF_COLUMNS.items():
        if col in row:
            row[col] = _mapped(idmap, kind, row[col])
    if isinstance(row.get('source_ref'), str):
        row['source_ref'] = _mapped_ref(idmap, row['source_ref'])
    key = row.get('external_key')
    if isinstance(key, str) and key.startswith('common:'):
        row['external_key'] = 'common:' + _mapped_ref(idmap, key[len('common:'):])


def _unique_refs(cols, before, after):
    ri = cols.index('source_ref')
    ei = cols.index('external_key') if 'external_key' in cols else None
    seen, out = set(), []
    for old, new in zip(before, after):
        ref = new[ri]
        if ref is not None and ref in seen:
            row = list(new)
            row[ri] = f'{ref}#{old[ri]}'
            if ei is not None and row[ei] == 'common:' + ref:
                row[ei] = 'common:' + row[ri]
            new = tuple(row)
        seen.add(new[ri])
        out.append(new)
    return out


def remap(c, idmap):
    """ZIP から取り出したDBの参照IDを移し先のIDへ付け替える。"""
    factory = c.row_factory
    c.row_factory = None
    try:
        for t, cols, rcols, js in list(_ref_tables(c)):
            names = [col for col, _ in rcols]
            if t == 'contracts':
                names += [x for x in ('source_ref', 'external_key') if x in cols]
            sel = ','.join(f'"{n}"' for n in cols)
            rows = c.execute(f'SELECT {sel} FROM "{t}"').fetchall()
            out, changed = [], False
            for r in rows:
                row = dict(zip(cols, r))
                part = {n: row[n] for n in names}
                _remap_dict(idmap, part)
                row.update(part)
                for col in js:
                    data = _json(row[col])
                    if data is None:
                        continue
                    before = _dump(data)
                    _walk(data, lambda d: _remap_dict(idmap, d))
                    after = _dump(data)
                    if after != before:
                        row[col] = after
                new = tuple(row[n] for n in cols)
                changed = changed or new != tuple(r)
                out.append(new)
            if not changed:
                continue
            if t == 'contracts' and 'source_ref' in cols:
                out = _unique_refs(cols, rows, out)
            try:
                c.execute(f'DELETE FROM "{t}"')
                c.executemany(f'INSERT INTO "{t}" ({sel}) VALUES({",".join("?" for _ in cols)})', out)
            except sqlite3.IntegrityError as e:
                raise _err(f'IDの付け替えで表「{t}」の内容が重複するため復元を中止しました。') from e
    finally:
        c.row_factory = factory
