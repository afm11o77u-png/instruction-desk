"""Shared customer contracts; WEB drafts are authoritative, rental rows are projections."""
from contextlib import closing
from datetime import datetime
import copy
import json
import sqlite3


def _company_contract_rows(cid, cfg):
    """会社契約があるときは契約ごとに1行。拠点ごとの scope: 行は作らない。"""
    import web_request_company_contracts as company
    rows = []
    for contract in (cfg or {}).get('company_contracts') or []:
        if not isinstance(contract, dict) or not contract.get('id'):
            continue
        ref = company.company_source_ref(cid, contract['id'])
        shared = {key: copy.deepcopy(value) for key, value in contract.items() if key != 'uniforms'}
        shared['uniforms'] = [{key: value for key, value in u.items() if key not in ('photo', 'description', '_source')} for u in contract.get('uniforms', [])]
        rows.append(dict(
            ref=ref, customer_id=cid, node_id=None, department_id='', contract_key=contract['id'],
            department='', scope_name='顧客共通', contract=shared,
        ))
    return rows


def records(c, customer_ids):
    import web_requests as web
    import web_request_inheritance as inheritance
    import web_request_organizations as organizations
    import web_request_company_contracts as company
    org = organizations.read(c)
    result = []
    for cid in customer_ids:
        base = web.read_config(c, cid)
        import web_request_department_registry as registry
        library_on = c.execute("SELECT 1 FROM sqlite_master WHERE name='web_request_department_library'").fetchone() and c.execute('SELECT 1 FROM web_request_department_library WHERE customer_id=?',(cid,)).fetchone()
        if library_on:
            lib_cfg = registry.library(c, base)['draft']
            if company.uses_company_contracts(lib_cfg):
                result.extend(_company_contract_rows(cid, lib_cfg))
                continue
        configs = [(None, '顧客共通', base['draft'])]
        for node in org['nodes']:
            if node['customer_id'] == cid and node['kind'] != 'company' and inheritance.record(c, node['id'])['draft']['mode'] == 'custom':
                configs.append((node['id'], node['name'], inheritance.resolve(c, base, org, node['id'])[0]))
        if library_on:
            configs=[(None if n['kind']=='company' else n['id'],n['name'],registry.configuration(c,base,org,n)) for n in org['nodes'] if n['customer_id']==cid and organizations.personnel_enabled(org,n)]
        for node_id, scope_name, cfg in configs:
            for dep in cfg.get('departments', []):
                for contract in dep.get('contracts', []):
                    ref = f"{cid}:{dep['id']}:{contract['id']}"
                    if node_id: ref = f"scope:{node_id}:" + ref
                    shared={key:copy.deepcopy(value) for key,value in contract.items() if key!='uniforms'}
                    shared['uniforms']=[{key:value for key,value in u.items() if key not in ('photo','description','_source')} for u in contract.get('uniforms',[])]
                    result.append(dict(ref=ref, customer_id=cid, node_id=node_id, department_id=dep['id'], contract_key=contract['id'], department=dep['name'], scope_name=scope_name, contract=shared))
    return result


def _uses_department_library(c, customer_id):
    return bool(
        c.execute("SELECT 1 FROM sqlite_master WHERE name='web_request_department_library'").fetchone()
        and c.execute('SELECT 1 FROM web_request_department_library WHERE customer_id=?', (customer_id,)).fetchone()
    )


def _shared_contract(contract):
    """契約の比較・表示用。写真・説明・継承元（_source）は拠点差にしない。"""
    if not isinstance(contract, dict):
        return {}
    shared = {key: copy.deepcopy(value) for key, value in contract.items() if key not in ('uniforms', '_source')}
    uniforms = []
    for uniform in contract.get('uniforms') or []:
        if not isinstance(uniform, dict):
            continue
        uniforms.append({key: value for key, value in uniform.items() if key not in ('photo', 'description', '_source')})
    shared['uniforms'] = uniforms
    return shared


def _contract_map(cfg):
    found = {}
    for dep in (cfg or {}).get('departments') or []:
        if not isinstance(dep, dict) or not dep.get('id'):
            continue
        for contract in dep.get('contracts') or []:
            if not isinstance(contract, dict) or not contract.get('id'):
                continue
            found[(dep['id'], contract['id'])] = (dep.get('name') or '', _shared_contract(contract))
    return found


def _contract_fingerprint(contract):
    return json.dumps(contract, ensure_ascii=False, sort_keys=True, default=str)


def _master_ref(customer_id, department_id, contract_key, node_id=None):
    ref = f"{customer_id}:{department_id}:{contract_key}"
    if node_id:
        ref = f"scope:{node_id}:" + ref
    return ref


def _master_row(customer_id, department_id, department, contract_key, contract, *, node_id, scope_name, origin, applies):
    ref = _master_ref(customer_id, department_id, contract_key, node_id)
    return dict(
        ref=ref, source_ref=ref, customer_id=customer_id, node_id=node_id,
        department_id=department_id, department=department, contract_key=contract_key,
        scope_name=scope_name, origin=origin, applies=list(applies), contract=contract,
    )


def master_records(c, customer_ids):
    """会社の元契約へ、内容が同じ拠点を適用先として畳む。

    内容が違う拠点と、会社版がなく拠点にだけある契約は origin='site_custom' の別行。
    ライブラリにあって、どの拠点にも割り当てていない契約も会社版として残す。
    """
    import web_requests as web
    import web_request_inheritance as inheritance
    import web_request_organizations as organizations
    import web_request_department_registry as registry
    org = organizations.read(c)
    result = []
    for cid in customer_ids:
        base = web.read_config(c, cid)
        nodes = [n for n in org['nodes'] if n.get('customer_id') == cid]
        sites = [n for n in nodes if n.get('kind') == 'site']
        library_on = _uses_department_library(c, cid)
        if library_on:
            source_cfg = registry.library(c, base)['draft']
        else:
            source_cfg = base['draft']
        import web_request_company_contracts as company
        if company.uses_company_contracts(source_cfg):
            applies_by_contract = {}
            for dep in (source_cfg or {}).get('departments') or []:
                if not isinstance(dep, dict):
                    continue
                for kid in company.contract_ids_of(dep):
                    applies_by_contract.setdefault(kid, [])
            sites = [n for n in nodes if n.get('kind') == 'site']
            for site in sites:
                cfg = registry.configuration(c, base, org, site) if library_on else inheritance.resolve(c, base, org, site['id'])[0]
                seen_here = set()
                for dep in (cfg or {}).get('departments') or []:
                    for kid in company.contract_ids_of(dep) or [k.get('id') for k in (dep.get('contracts') or []) if isinstance(k, dict)]:
                        if not kid or kid in seen_here:
                            continue
                        seen_here.add(kid)
                        applies_by_contract.setdefault(kid, []).append(dict(node_id=site['id'], name=site.get('name') or ''))
            for contract in source_cfg.get('company_contracts') or []:
                if not isinstance(contract, dict) or not contract.get('id'):
                    continue
                shared = _shared_contract(contract)
                ref = company.company_source_ref(cid, contract['id'])
                result.append(dict(
                    ref=ref, source_ref=ref, customer_id=cid, node_id=None,
                    department_id='', department='', contract_key=contract['id'],
                    scope_name='顧客共通', origin='company',
                    applies=applies_by_contract.get(contract['id'], []),
                    contract=shared,
                ))
            continue
        company_map = _contract_map(source_cfg)
        site_maps = []
        for site in sites:
            if library_on:
                cfg = registry.configuration(c, base, org, site)
            else:
                cfg = inheritance.resolve(c, base, org, site['id'])[0]
            site_maps.append((site, _contract_map(cfg)))
        extras = []
        if not library_on:
            for node in nodes:
                if node.get('kind') in ('site', 'company'):
                    continue
                if inheritance.record(c, node['id'])['draft']['mode'] != 'custom':
                    continue
                for key, (dep_name, shared) in _contract_map(inheritance.resolve(c, base, org, node['id'])[0]).items():
                    extras.append((node, key, dep_name, shared))
        ordered = []
        seen = set()
        for dep in (source_cfg or {}).get('departments') or []:
            if not isinstance(dep, dict):
                continue
            for contract in dep.get('contracts') or []:
                if not isinstance(contract, dict) or not dep.get('id') or not contract.get('id'):
                    continue
                key = (dep['id'], contract['id'])
                if key not in seen:
                    seen.add(key)
                    ordered.append(key)
        for _site, mapping in site_maps:
            for key in mapping:
                if key not in seen:
                    seen.add(key)
                    ordered.append(key)
        for _node, key, _dep_name, _shared in extras:
            if key not in seen:
                seen.add(key)
                ordered.append(key)
        represented = set()
        for _site, mapping in site_maps:
            represented.update(mapping)
        for key in ordered:
            dep_id, contract_key = key
            company = company_map.get(key)
            if company:
                dep_name, shared = company
                fingerprint = _contract_fingerprint(shared)
                applies = []
                customs = []
                for site, mapping in site_maps:
                    found = mapping.get(key)
                    if not found:
                        continue
                    if _contract_fingerprint(found[1]) == fingerprint:
                        applies.append(dict(node_id=site['id'], name=site.get('name') or ''))
                    else:
                        customs.append((site, found))
                result.append(_master_row(
                    cid, dep_id, dep_name, contract_key, shared,
                    node_id=None, scope_name='顧客共通', origin='company', applies=applies,
                ))
                for site, found in customs:
                    result.append(_master_row(
                        cid, dep_id, found[0] or dep_name, contract_key, found[1],
                        node_id=site['id'], scope_name=site.get('name') or '',
                        origin='site_custom', applies=[dict(node_id=site['id'], name=site.get('name') or '')],
                    ))
            else:
                for site, mapping in site_maps:
                    found = mapping.get(key)
                    if not found:
                        continue
                    result.append(_master_row(
                        cid, dep_id, found[0], contract_key, found[1],
                        node_id=site['id'], scope_name=site.get('name') or '',
                        origin='site_custom', applies=[dict(node_id=site['id'], name=site.get('name') or '')],
                    ))
        for node, key, dep_name, shared in extras:
            if key in represented:
                continue
            company = company_map.get(key)
            if company and _contract_fingerprint(company[1]) == _contract_fingerprint(shared):
                continue
            dep_id, contract_key = key
            result.append(_master_row(
                cid, dep_id, dep_name, contract_key, shared,
                node_id=node['id'], scope_name=node.get('name') or '',
                origin='site_custom', applies=[],
            ))
    return result


def migrate(c, rental_path):
    """Idempotently preserve independent rental contracts in shared drafts, never publish."""
    import web_requests as web
    with closing(sqlite3.connect(rental_path)) as rental:
        rental.row_factory = sqlite3.Row
        rows = [dict(r) for r in rental.execute('SELECT * FROM contracts')]
        known = {r['ref']: r for r in records(c, {r['customer_id'] for r in rows})}
        mappings = []
        c.execute('BEGIN IMMEDIATE')
        try:
            for row in rows:
                # A previous shared mapping must not resurrect deliberately removed contracts.
                if (row.get('external_key') or '').startswith('common:'):
                    continue
                ref = row.get('source_ref')
                if ref in known:
                    entry=known[ref];profile=web.read_config(c,row['customer_id']);cfg=copy.deepcopy(profile['draft'])
                    contract=next(k for d in cfg['departments'] if d['id']==entry['department_id'] for k in d['contracts'] if k['id']==entry['contract_key'])
                    changed=False
                    for key in ('service_type','default_ownership','start_date','end_date','notes'):
                        if key not in contract:contract[key]=row[key];changed=True
                    if changed:
                        c.execute('UPDATE web_request_customer_settings SET version=?,draft=? WHERE customer_id=?',(profile['version']+1,json.dumps(cfg,ensure_ascii=False),row['customer_id']))
                    mappings.append((ref, row['id'])); continue
                profile = web.read_config(c, row['customer_id'])
                cfg = copy.deepcopy(profile['draft'])
                dep = next((d for d in cfg['departments'] if d['id'] == 'uniform-import'), None)
                if dep is None:
                    name = 'ユニフォーム管理から引継ぎ'
                    names = {d['name'] for d in cfg['departments']}
                    while name in names: name += '・引継ぎ'
                    dep = dict(id='uniform-import', name=name, contracts=[]); cfg['departments'].append(dep)
                key = 'uniform-' + str(row['id'])
                if not any(k['id'] == key for k in dep['contracts']):
                    lines = [dict(x) for x in rental.execute('SELECT * FROM contract_lines WHERE contract_id=?', (row['id'],))]
                    dep['contracts'].append(dict(id=key, name=row['name'], kind=row['kind'], default_qty=3, active=bool(row['active']), service_type=row['service_type'], default_ownership=row['default_ownership'], start_date=row['start_date'], end_date=row['end_date'], notes=row['notes'], uniforms=[dict(id=f"uniform-line-{x['id']}", customer_product_id=x['customer_product_id'], product_id=x['product_id'], default_qty=x['quantity'], display_name='', description='', photo='', sort_order=i, active=True) for i, x in enumerate(lines)]))
                    c.execute("INSERT INTO web_request_customer_settings VALUES(?,?,?,?,?) ON CONFLICT(customer_id) DO UPDATE SET version=excluded.version,draft=excluded.draft", (row['customer_id'], profile['version']+1, json.dumps(cfg, ensure_ascii=False), json.dumps(profile['publication'], ensure_ascii=False) if profile['publication'] else None, profile['status']))
                mappings.append((f"{row['customer_id']}:uniform-import:{key}", row['id']))
            c.commit()
        except Exception:
            c.rollback(); raise
        for ref, ident in mappings:
            rental.execute('UPDATE contracts SET source_ref=?,external_key=? WHERE id=?', (ref, 'common:'+ref, ident))
        rental.commit()


def _positive_product_id(value):
    if isinstance(value, bool) or value in (None, ''):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, str) and value.strip().isdigit():
        number = int(value.strip())
        return number if number > 0 else None
    return None


def custom_lines_from_uniforms(uniforms):
    """在庫未紐づけで品目名のある有効行。(item_key, display_name) をキー順で返す。"""
    from rental_management.service import custom_item_key
    found = {}
    for uniform in uniforms or []:
        if not isinstance(uniform, dict) or not uniform.get('active'):
            continue
        if _positive_product_id(uniform.get('customer_product_id')):
            continue
        name = uniform.get('display_name')
        if not isinstance(name, str):
            continue
        name = name.strip()
        key = custom_item_key(name)
        if not key:
            continue
        found.setdefault(key, name)
    return sorted(found.items())


def synchronize(path, data):
    """Refresh rental lookup rows without changing IDs, wearer links or historical snapshots."""
    from rental_management.service import connection
    if 'common_contracts' not in data: return
    now = datetime.now().isoformat(timespec='seconds')
    with connection(path) as c:
        c.execute('BEGIN IMMEDIATE')
        try:
            refs = set()
            for entry in data['common_contracts']:
                ref = entry['ref']; refs.add(ref); k = entry['contract']
                row = c.execute('SELECT * FROM contracts WHERE source_ref=?', (ref,)).fetchone()
                if str(ref).split(':')[1:2] == ['company']:
                    name = k['name']
                else:
                    name = f"{entry['department']} / {k['name']}"
                    if entry['node_id']: name = entry['scope_name'] + ' / ' + name
                values = dict(customer_id=entry['customer_id'], name=name, kind=k['kind'], start_date=k.get('start_date') or '0001-01-01', end_date=k.get('end_date', ''), notes=k.get('notes', ''), active=int(bool(k['active'])), source_ref=ref, external_key='common:'+ref, service_type=k.get('service_type', 'レンタル'), default_ownership=k.get('default_ownership', '自社所有'), barcode_color=k.get('barcode_color', '') or '', name_color=k.get('name_color', '') or '')
                valid_handles = {h['id']: h for h in data['handles'] if h['customer_id'] == entry['customer_id']}
                lines = [(u['customer_product_id'], valid_handles[u['customer_product_id']]['product_id'], (u['default_qty'] or 1)) for u in k['uniforms'] if u['active'] and u.get('customer_product_id') in valid_handles]
                custom = custom_lines_from_uniforms(k.get('uniforms'))
                if row:
                    ident = row['id']
                    old_lines = [tuple(x) for x in c.execute('SELECT customer_product_id,product_id,quantity FROM contract_lines WHERE contract_id=? ORDER BY customer_product_id', (ident,))]
                    old_custom = [tuple(x) for x in c.execute('SELECT item_key,display_name FROM contract_custom_lines WHERE contract_id=? ORDER BY item_key', (ident,))]
                    fields_same = all(row[key] == value for key, value in values.items())
                    lines_same = old_lines == sorted(lines)
                    custom_same = old_custom == custom
                    if fields_same and lines_same and custom_same: continue
                    if not (fields_same and lines_same):
                        c.execute('UPDATE contracts SET '+','.join(key+'=?' for key in values)+',version=version+1,updated_at=? WHERE id=?', (*values.values(), now, ident))
                    if not lines_same:
                        c.execute('DELETE FROM contract_lines WHERE contract_id=?', (ident,))
                        c.executemany('INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)', [(ident, *line) for line in lines])
                    if not custom_same:
                        c.execute('DELETE FROM contract_custom_lines WHERE contract_id=?', (ident,))
                        c.executemany('INSERT INTO contract_custom_lines(contract_id,item_key,display_name) VALUES(?,?,?)', [(ident, *item) for item in custom])
                    continue
                ident = c.execute('INSERT INTO contracts('+','.join(values)+',created_at,updated_at) VALUES('+','.join('?' for _ in values)+',?,?)', (*values.values(), now, now)).lastrowid
                c.execute('DELETE FROM contract_lines WHERE contract_id=?', (ident,))
                c.executemany('INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)', [(ident, *line) for line in lines])
                c.executemany('INSERT INTO contract_custom_lines(contract_id,item_key,display_name) VALUES(?,?,?)', [(ident, *item) for item in custom])
            allowed = {x['id'] for x in data['customers']}
            for row in c.execute('SELECT id,customer_id,source_ref,active FROM contracts WHERE external_key LIKE ?', ('common:%',)).fetchall():
                if row['customer_id'] in allowed and row['source_ref'] not in refs and row['active']:
                    c.execute('UPDATE contracts SET active=0,version=version+1,updated_at=? WHERE id=?', (now, row['id']))
            c.commit()
        except Exception:
            c.rollback(); raise
