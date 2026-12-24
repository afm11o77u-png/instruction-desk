"""会社契約（company_contracts）と部署の参照（contract_ids）の展開・格納。"""
from __future__ import annotations

import copy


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
