"""拠点ごとの取引の種類・納品書の形式（会社と同じ／個別）。

会社のふだんの値は customers。拠点の明示値は組織JSONの site ノード。
キーなし（または null）は会社と同じ。カテゴリは見ない。
"""
from __future__ import annotations

TRADE_TYPES = ('レンタル', 'リース', 'CL')
DELIVERY_SLIP_FORMATS = ('', '3枚複写伝票')


def _ordered_trades(raw):
    if isinstance(raw, str):
        parts = [x.strip() for x in raw.replace('、', ',').replace('・', ',').split(',') if x.strip()]
    elif isinstance(raw, (list, tuple)):
        parts = [str(x).strip() for x in raw if str(x).strip()]
    else:
        parts = []
    return [t for t in TRADE_TYPES if t in parts]


def has_explicit_trade_types(site_node):
    return bool(
        site_node
        and isinstance(site_node, dict)
        and 'trade_types' in site_node
        and site_node['trade_types'] is not None
    )


def has_explicit_delivery_slip_format(site_node):
    return bool(
        site_node
        and isinstance(site_node, dict)
        and 'delivery_slip_format' in site_node
        and site_node['delivery_slip_format'] is not None
    )


def resolve_trade_types(site_node, company_trade_types=None):
    """拠点が決まっているときの取引の種類。明示値がなければ会社の値。"""
    company = _ordered_trades(company_trade_types or [])
    if has_explicit_trade_types(site_node):
        return _ordered_trades(site_node['trade_types'])
    return company


def resolve_delivery_slip_format(site_node, company_format=None):
    """拠点が決まっているときの納品書の形式。明示値がなければ会社の値。"""
    company = '' if company_format is None else str(company_format)
    if has_explicit_delivery_slip_format(site_node):
        value = site_node['delivery_slip_format']
        return '' if value is None else str(value)
    return company


def resolve_site_profile(site_node, company=None):
    """拠点と会社顧客レコードから、解決済みの取引・納品書形式を返す。"""
    company = company or {}
    return dict(
        tradeTypes=resolve_trade_types(site_node, company.get('tradeTypes')),
        deliverySlipFormat=resolve_delivery_slip_format(site_node, company.get('deliverySlipFormat')),
        tradeTypesInherited=not has_explicit_trade_types(site_node),
        deliverySlipFormatInherited=not has_explicit_delivery_slip_format(site_node),
    )


def format_trade_types(values):
    values = _ordered_trades(values)
    return '・'.join(values) if values else '種類なし'


def format_delivery_slip(value):
    value = '' if value is None else str(value)
    return value or '未設定'
