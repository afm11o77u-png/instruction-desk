"""会社契約（company_contracts）と部署の参照（contract_ids）の展開・格納。"""
from __future__ import annotations

import copy
import uuid


def _new_ident(used):
    while True:
        value = str(uuid.uuid4())
        if value not in used:
            used.add(value)
            return value


def _uniform_identity(uniform):
    if not isinstance(uniform, dict):
        return None
    hid = uniform.get('customer_product_id')
    if hid not in (None, '', 0):
        return ('hid', hid)
    return ('name', str(uniform.get('display_name') or '').strip().casefold())


def _qty_key(value):
    if value in (None, ''):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return value


def contract_content_key(contract):
    """同じ内容の契約かどうか。契約名・取引区分・契約形態・制服の種類と枚数・標準枚数で判断する。"""
    uniforms = []
    for uniform in (contract or {}).get('uniforms') or []:
        ident = _uniform_identity(uniform)
        if ident:
            uniforms.append(ident + (_qty_key(uniform.get('default_qty')),))
    uniforms.sort()
    return (
        str((contract or {}).get('name') or '').strip(),
        str((contract or {}).get('service_type') or 'レンタル'),
        str((contract or {}).get('kind') or ''),
        _qty_key((contract or {}).get('default_qty')),
        tuple(uniforms),
    )


def _merge_contract_fees(target, source):
    kept = {}
    for uniform in target.get('uniforms') or []:
        ident = _uniform_identity(uniform)
        if ident is not None:
            kept[ident] = uniform
    for uniform in source.get('uniforms') or []:
        if not isinstance(uniform, dict) or 'cleaning_fee' not in uniform:
            continue
        row = kept.get(_uniform_identity(uniform))
        if row is not None and 'cleaning_fee' not in row:
            row['cleaning_fee'] = uniform['cleaning_fee']


def _needs_legacy_promote(cfg):
    company_ids = {
        str(contract.get('id'))
        for contract in cfg.get('company_contracts') or []
        if isinstance(contract, dict) and contract.get('id')
    }
    for dep in cfg.get('departments') or []:
        if not isinstance(dep, dict):
            continue
        contracts = [k for k in (dep.get('contracts') or []) if isinstance(k, dict)]
        if not contracts:
            continue
        ids = dep.get('contract_ids')
        if not isinstance(ids, list) or not ids:
            return True
        if any(str(contract.get('id') or '') not in company_ids for contract in contracts):
            return True
    return False


def promote_legacy_department_contracts(cfg):
    """古い departments[].contracts を会社契約へ移し、部署は contract_ids で参照する。

    すでに会社契約だけで参照できている設定は変えない。
    """
    if not isinstance(cfg, dict) or not uses_company_contracts(cfg):
        return cfg
    if not _needs_legacy_promote(cfg):
        for dep in cfg.get('departments') or []:
            if isinstance(dep, dict) and not isinstance(dep.get('contract_ids'), list):
                dep['contract_ids'] = contract_ids_of(dep)
        return cfg

    used_ids = set()
    used_uniform_ids = set()
    by_content = {}
    by_id = {}
    company = []

    def take_ids(contract):
        kid = str(contract.get('id') or '').strip()
        if not kid or kid in used_ids:
            kid = _new_ident(used_ids)
            contract['id'] = kid
        else:
            used_ids.add(kid)
        for uniform in contract.get('uniforms') or []:
            if not isinstance(uniform, dict):
                continue
            uid = str(uniform.get('id') or '').strip()
            if not uid or uid in used_uniform_ids:
                uniform['id'] = _new_ident(used_uniform_ids)
            else:
                used_uniform_ids.add(uid)
        return kid

    def remember(contract):
        kid = str(contract.get('id'))
        by_id[kid] = contract
        by_content.setdefault(contract_content_key(contract), contract)

    for contract in cfg.get('company_contracts') or []:
        if not isinstance(contract, dict):
            continue
        row = copy.deepcopy(contract)
        take_ids(row)
        remember(row)
        company.append(row)

    for dep in cfg.get('departments') or []:
        if not isinstance(dep, dict):
            continue
        refs = []
        seen = set()
        for kid in contract_ids_of(dep):
            if kid in by_id and kid not in seen:
                refs.append(kid)
                seen.add(kid)
        for contract in dep.get('contracts') or []:
            if not isinstance(contract, dict):
                continue
            existing = by_content.get(contract_content_key(contract))
            if existing is not None:
                _merge_contract_fees(existing, contract)
                kid = str(existing.get('id'))
            else:
                row = copy.deepcopy(contract)
                kid = take_ids(row)
                remember(row)
                company.append(row)
            if kid not in seen:
                refs.append(kid)
                seen.add(kid)
        dep['contract_ids'] = refs
        dep['contracts'] = []
    cfg['company_contracts'] = company
    return cfg


def uses_company_contracts(cfg):
    return isinstance(cfg, dict) and isinstance(cfg.get('company_contracts'), list)


def department_name_key(name):
    """match_department_contracts と同じ正規化。"""
    import department_excel as excel
    return excel.normalized(name).casefold()


def company_source_ref(customer_id, contract_id):
    return '%s:company:%s' % (customer_id, contract_id)


def is_company_source_ref(ref):
    text = str(ref or '')
    parts = text.split(':')
    return len(parts) >= 3 and parts[1] == 'company' and parts[0].isdigit()


def contract_ids_of(dep):
    if not isinstance(dep, dict):
        return []
    raw = dep.get('contract_ids')
    if not isinstance(raw, list):
        return []
    found = []
    seen = set()
    for item in raw:
        key = str(item or '').strip()
        if not key or key in seen:
            continue
        seen.add(key)
        found.append(key)
    return found


def expand_company_contracts(cfg):
    """読むときに contract_ids から会社契約を departments[].contracts へ入れる。

    company_contracts がない古い設定はそのまま返す。
    古い departments[].contracts が残っていても例外にしない。
    """
    if not isinstance(cfg, dict):
        return cfg
    if not uses_company_contracts(cfg):
        return cfg
    by_id = {}
    for contract in cfg.get('company_contracts') or []:
        if isinstance(contract, dict) and contract.get('id'):
            by_id[str(contract['id'])] = contract
    for dep in cfg.get('departments') or []:
        if not isinstance(dep, dict):
            continue
        ids = contract_ids_of(dep)
        if ids or 'contract_ids' in dep:
            dep['contract_ids'] = ids
            dep['contracts'] = [copy.deepcopy(by_id[kid]) for kid in ids if kid in by_id]
        elif not isinstance(dep.get('contracts'), list):
            dep['contracts'] = []
    return cfg


def collapse_company_contracts(cfg):
    """保存用。展開した departments[].contracts は書き戻さない。"""
    if not isinstance(cfg, dict) or not uses_company_contracts(cfg):
        return cfg
    known = {
        str(contract.get('id'))
        for contract in cfg.get('company_contracts') or []
        if isinstance(contract, dict) and contract.get('id')
    }
    for dep in cfg.get('departments') or []:
        if not isinstance(dep, dict):
            continue
        ids = [kid for kid in contract_ids_of(dep) if kid in known]
        if not ids and 'contract_ids' not in dep:
            ids = [
                str(contract.get('id'))
                for contract in (dep.get('contracts') or [])
                if isinstance(contract, dict) and str(contract.get('id') or '') in known
            ]
        dep['contract_ids'] = ids
        dep['contracts'] = []
    return cfg


def assign_contract_to_department(cfg, department_id, contract_id):
    """同じ契約を同じ部署へ二度足しても contract_ids は1件のまま。"""
    if not uses_company_contracts(cfg):
        return False
    known = {
        str(contract.get('id'))
        for contract in cfg.get('company_contracts') or []
        if isinstance(contract, dict) and contract.get('id')
    }
    kid = str(contract_id or '').strip()
    if kid not in known:
        return False
    for dep in cfg.get('departments') or []:
        if not isinstance(dep, dict) or dep.get('id') != department_id:
            continue
        ids = contract_ids_of(dep)
        if kid not in ids:
            ids.append(kid)
        dep['contract_ids'] = ids
        expand_company_contracts(cfg)
        return True
    return False


def library_draft_for_customer(c, customer_id):
    """部署ライブラリの draft。ライブラリがなければ None。"""
    import web_requests as web
    import web_request_department_registry as registry
    if not web.has_library(c, customer_id):
        return None
    return registry.library(c, web.read_config(c, customer_id)).get('draft')
