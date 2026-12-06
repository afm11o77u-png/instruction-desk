"""拠点ごとの納品書の形式・バーコードラベル書式（会社と同じ／個別）。

会社のふだんの値は customers。拠点の明示値は組織JSONの site ノード。
キーなし（または null）は会社と同じ。カテゴリは見ない。
取引の種類は扱わない（契約台帳の service_type が正）。
"""
from __future__ import annotations

import json

DELIVERY_SLIP_FORMATS = ('', '3枚複写伝票')


def has_explicit_delivery_slip_format(site_node):
    return bool(
        site_node
        and isinstance(site_node, dict)
        and 'delivery_slip_format' in site_node
        and site_node['delivery_slip_format'] is not None
    )


def has_explicit_barcode_label_layout(site_node):
    return bool(
        site_node
        and isinstance(site_node, dict)
        and 'barcode_label_layout' in site_node
        and site_node['barcode_label_layout'] is not None
    )


def resolve_delivery_slip_format(site_node, company_format=None):
    """拠点が決まっているときの納品書の形式。明示値がなければ会社の値。"""
    company = '' if company_format is None else str(company_format)
    if has_explicit_delivery_slip_format(site_node):
        value = site_node['delivery_slip_format']
        return '' if value is None else str(value)
    return company


def resolve_barcode_label_layout(site_node, company_layout=None):
    """拠点が決まっているときのバーコード書式。明示値がなければ会社の値（null 可）。"""
    if has_explicit_barcode_label_layout(site_node):
        return site_node['barcode_label_layout']
    return company_layout


def resolve_site_profile(site_node, company=None):
    """拠点と会社顧客レコードから、解決済みの納品書・バーコード書式を返す。"""
    company = company or {}
    return dict(
        deliverySlipFormat=resolve_delivery_slip_format(site_node, company.get('deliverySlipFormat')),
        deliverySlipFormatInherited=not has_explicit_delivery_slip_format(site_node),
        barcodeLabelLayout=resolve_barcode_label_layout(site_node, company.get('barcodeLabelLayout')),
        barcodeLabelLayoutInherited=not has_explicit_barcode_label_layout(site_node),
    )


def format_delivery_slip(value):
    value = '' if value is None else str(value)
    return value or '未設定'


def format_barcode_layout(layout):
    if layout is None:
        return '標準レイアウト'
    size = layout.get('size') if isinstance(layout, dict) else None
    return 'カスタム（%s）' % size if size else 'カスタム'


def encode_barcode_layout_for_node(value):
    """拠点ノード用に正規化した dict を返す。不正は ValueError。"""
    import barcode_label_layout as bll
    normalized = bll.normalize(value)
    if normalized is None:
        # 明示の標準＝DEFAULT 相当を保存したい場合は呼び出し側で DEFAULT を渡す
        raise ValueError('バーコードラベルの設定を確認してください。')
    return normalized


def parse_barcode_layout_node_value(raw):
    """ノードに載っている値を API/解決用オブジェクトにする。"""
    if raw is None:
        return None
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        import barcode_label_layout as bll
        return bll.parse_stored(raw)
    return None
