#!/usr/bin/env python3
"""ユニフォーム管理の概要・着用者一覧・異動・料金APIをダミーデータで測る。

  python3 tools/time_rental_tab_apis.py
  python3 tools/time_rental_tab_apis.py --wearers 2000 --units 8000 --sites 8

実データは読まない。一時ディレクトリにダミーDBを作り、応答時間と件数だけを出す。
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cleaning_sort
from rental_management import delivery_view as view
from rental_management import rental_fees as fees
from rental_management import service as r
from rental_management import wearer_move

USER = dict(id=1, name='計測', role='owner', manage=1, must_change=0)
NOW = '2026-12-01T00:00:00'
MONTH = '2026-12'


def _connect(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def build_dummy(*, wearers, units, sites, transfers, deliveries, other_customers):
    temp = tempfile.TemporaryDirectory()
    root = Path(temp.name)
    rental = root / 'rental.sqlite3'
    sort = root / 'cleaning_sort.sqlite3'
    r.initialize(rental)
    cleaning_sort.initialize(sort)
    fees.ensure_tables(rental)

    customer_count = 1 + max(0, other_customers)
    customers = [dict(id=i, name=f'計測顧客{i:03d}') for i in range(1, customer_count + 1)]
    site_rows = []
    for cid in range(1, customer_count + 1):
        for s in range(sites):
            site_rows.append(dict(id=f's{cid}-{s}', customer_id=cid, name=f'拠点{cid}-{s}'))
    data = dict(
        customers=customers,
        sites=site_rows,
        canWrite=True,
        common_contracts=[],
        handles=[dict(id=10, customer_id=1, product_id=1, embroidery='')],
        products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M', 'L'])],
        department_orders={1: dict(all=['部署A', '部署B'], sites={})},
    )

    with _connect(rental) as c:
        contracts = []
        for cid in range(1, customer_count + 1):
            contracts.append((cid, 'レンタル契約', '個人レンタル', '2026-01-01', '', '', 1, f'{cid}:dep:レンタル', 1, NOW, NOW, 'レンタル'))
            contracts.append((cid, 'リース契約', '個人レンタル', '2026-01-01', '', '', 1, f'{cid}:dep:リース', 1, NOW, NOW, 'リース'))
        c.executemany(
            'INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,service_type) '
            'VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
            contracts,
        )
        contract_ids = {}
        for row in c.execute('SELECT id, customer_id, service_type FROM contracts'):
            contract_ids[(int(row['customer_id']), row['service_type'])] = int(row['id'])
        c.executemany(
            'INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)',
            [(contract_ids[(cid, 'レンタル')], 10, 1, 2) for cid in range(1, customer_count + 1)]
            + [(contract_ids[(cid, 'リース')], 10, 1, 2) for cid in range(1, customer_count + 1)],
        )
        wearer_rows = []
        for i in range(1, wearers + 1):
            site = f's1-{(i - 1) % sites}'
            dept = '部署A' if i % 2 else '部署B'
            status = '退職' if i % 40 == 0 else '在籍'
            wearer_rows.append((1, f'E{i:05d}', f'着用者{i:05d}', site, dept, status, '2026-01-01', 1, NOW, NOW, '2026-01-01'))
        extra = []
        for cid in range(2, customer_count + 1):
            for i in range(1, 21):
                extra.append((cid, f'E{cid:03d}{i:03d}', f'他着用{cid:03d}{i:03d}', f's{cid}-0', '部署A', '在籍', '2026-01-01', 1, NOW, NOW, '2026-01-01'))
        c.executemany(
            'INSERT INTO wearers(customer_id,employee_code,name,site_id,department,status,joined_date,version,created_at,updated_at,service_start_date) '
            'VALUES(?,?,?,?,?,?,?,?,?,?,?)',
            wearer_rows + extra,
        )
        target_wearers = list(c.execute('SELECT id, site_id, status FROM wearers WHERE customer_id=1 ORDER BY id'))
        links = []
        for row in target_wearers:
            kind = 'リース' if int(row['id']) % 3 == 0 else 'レンタル'
            links.append((int(row['id']), contract_ids[(1, kind)]))
        for cid in range(2, customer_count + 1):
            for row in c.execute('SELECT id FROM wearers WHERE customer_id=?', (cid,)):
                links.append((int(row['id']), contract_ids[(cid, 'レンタル')]))
        c.executemany('INSERT INTO wearer_contracts(wearer_id, contract_id) VALUES(?,?)', links)
        c.executemany(
            'INSERT INTO rental_contract_fees(contract_id, customer_id, monthly_fee) VALUES(?,?,?)',
            [(contract_ids[(cid, 'レンタル')], cid, 8000) for cid in range(1, customer_count + 1)]
            + [(contract_ids[(cid, 'リース')], cid, 7000) for cid in range(1, customer_count + 1)],
        )
        unit_rows = []
        loan_rows = []
        loaned = min(units, len(target_wearers) * 3)
        for i in range(1, units + 1):
            status = '貸与中' if i <= loaned else '待機'
            unit_rows.append((1, f'A{i:06d}', f'B{i:06d}', 10, 1, 'M' if i % 2 else 'L', status, '2026-01-01', '', 1, NOW, NOW))
        c.executemany(
            'INSERT INTO units(customer_id,asset_code,barcode,customer_product_id,product_id,size,status,acquired_date,notes,version,created_at,updated_at) '
            'VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
            unit_rows,
        )
        unit_ids = [int(row['id']) for row in c.execute('SELECT id FROM units WHERE customer_id=1 ORDER BY id')]
        for i, unit_id in enumerate(unit_ids[:loaned]):
            wearer = target_wearers[i % len(target_wearers)]
            kind = 'リース' if int(wearer['id']) % 3 == 0 else 'レンタル'
            relation = '着用登録' if kind == 'リース' else '貸与'
            loan_rows.append((1, unit_id, int(wearer['id']), contract_ids[(1, kind)], '2026-01-01', None, '{}', '', 1, NOW, NOW, relation))
        c.executemany(
            'INSERT INTO loans(customer_id,unit_id,wearer_id,contract_id,issued_date,returned_date,issued_snapshot,return_notes,version,created_at,updated_at,relation_type) '
            'VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
            loan_rows,
        )
        transfer_rows = []
        scheduled = min(transfers, len(target_wearers))
        for i, wearer in enumerate(target_wearers[:scheduled]):
            status = 'scheduled' if i % 2 == 0 else 'applied'
            from_site = wearer['site_id']
            to_site = f's1-{(int(str(from_site).split("-")[-1]) + 1) % sites}'
            transfer_date = '2027-02-15' if status == 'scheduled' else '2026-11-15'
            transfer_rows.append((int(wearer['id']), 1, transfer_date, from_site, to_site, status, '[]', 1, NOW, NOW, NOW if status == 'applied' else ''))
        c.executemany(
            'INSERT INTO wearer_transfers(wearer_id,customer_id,transfer_date,from_site_id,to_site_id,status,relabel_unit_ids,version,created_at,updated_at,applied_at) '
            'VALUES(?,?,?,?,?,?,?,?,?,?,?)',
            transfer_rows,
        )
        c.commit()

    data['common_contracts'] = [
        dict(ref='1:dep:リース', customer_id=1, contract=dict(
            service_type='リース',
            uniforms=[dict(customer_product_id=10, display_name='白衣', cleaning_fee=200)],
        )),
        dict(ref='1:dep:レンタル', customer_id=1, contract=dict(
            service_type='レンタル',
            uniforms=[dict(customer_product_id=10, display_name='白衣', cleaning_fee=150)],
        )),
    ]

    with _connect(sort) as c:
        cur = c.execute(
            'INSERT INTO confirmations(customer_id,customer_name,delivery_date,confirmed_at,inbound_count,outbound_count,user_id,user_name) '
            'VALUES(?,?,?,?,?,?,?,?)',
            (1, '計測顧客001', '2026-12-10', '2026-12-10 18:00:00', 0, deliveries, 1, '計測'),
        )
        conf = cur.lastrowid
        records = []
        barcodes = [f'B{i:06d}' for i in range(1, min(units, loaned) + 1)]
        for i in range(deliveries):
            barcode = barcodes[i % len(barcodes)]
            wearer = target_wearers[i % len(target_wearers)]
            site = wearer['site_id']
            records.append((
                barcode, '出荷', '2026-12-10 10:00:00', 1, '計測', 1, '計測顧客001',
                '着用者', '白衣', 'M', site, site, '部署A', 0, 1, conf,
            ))
        c.executemany(
            'INSERT INTO records(barcode,direction,recorded_at,user_id,user_name,customer_id,customer_name,'
            'wearer_name,product_name,size,site_name,site_id,department,cancelled,confirmed,confirmation_id) '
            'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
            records,
        )
        c.commit()

    return temp, rental, sort, data


def _ms(fn):
    t0 = time.perf_counter()
    result = fn()
    return (time.perf_counter() - t0) * 1000, result


def measure(rental, sort, data):
    rows = []

    def add(name, fn, summarize):
        elapsed, result = _ms(fn)
        rows.append((name, elapsed, summarize(result)))
        return result

    add(
        'summary',
        lambda: r.get(rental, data, dict(entity='summary', customer_id=1)),
        lambda s: f"wearers={s.get('wearers')} units={s.get('units')} in_use={s.get('in_use')}",
    )
    add(
        'summary+sites',
        lambda: r.get(rental, data, dict(entity='summary', customer_id=1, include_sites=1)),
        lambda s: f"sites={len(s.get('site_summaries') or {})} wearers={s.get('wearers')}",
    )
    add(
        'wearer_roster',
        lambda: r.wearer_roster(rental, data, dict(customer_id=1, department='all')),
        lambda s: f"rows={s.get('total')} products={len(s.get('products') or [])}",
    )
    add(
        'wearer_transfers scheduled',
        lambda: r.wearer_transfer_list(rental, data, dict(kind='scheduled')),
        lambda s: f"total={s.get('total')}",
    )
    add(
        'wearer_transfers applied',
        lambda: r.wearer_transfer_list(rental, data, dict(kind='applied')),
        lambda s: f"total={s.get('total')}",
    )
    add(
        'wearer_transfer_process',
        lambda: wearer_move.wearer_transfer_process_state(rental, data, USER, dict(customer_id=1)),
        lambda s: f"wearers={len(s.get('wearers') or [])}",
    )
    add(
        'rental_fees rental',
        lambda: fees.rental_fees_state(rental, data, dict(customer_id=1, month=MONTH, kind='レンタル', site_id='all'), sort),
        lambda s: f"people={len(s.get('people') or [])} subtotal={s.get('subtotal')}",
    )
    add(
        'rental_fees lease',
        lambda: fees.rental_fees_state(rental, data, dict(customer_id=1, month=MONTH, kind='リース', site_id='all'), sort),
        lambda s: f"people={len(s.get('people') or [])} cleaning={s.get('cleaning_quantity')} subtotal={s.get('subtotal')}",
    )
    add(
        'delivery_view',
        lambda: view.delivery_view_state(sort, rental, data, dict(customer_id=1, month=MONTH, site_id='all', service_type='all')),
        lambda s: f"products={len(s.get('product_rows') or [])} total={s.get('grand_total')}",
    )
    add(
        'rental_invoice split',
        lambda: fees.rental_invoice_state(rental, data, dict(customer_id=1, month=MONTH, kind='レンタル', scope='site'), sort),
        lambda s: f"invoices={len(s.get('invoices') or [])} status={s.get('status')}",
    )
    add(
        'rental_invoice company',
        lambda: fees.rental_invoice_state(rental, data, dict(customer_id=1, month=MONTH, kind='リース', scope='company'), sort),
        lambda s: f"sites={len(s.get('sites') or [])} total={s.get('total')}",
    )
    return rows


def main():
    parser = argparse.ArgumentParser(description='ユニフォーム管理タブAPIのダミー計測')
    parser.add_argument('--wearers', type=int, default=2000)
    parser.add_argument('--units', type=int, default=8000)
    parser.add_argument('--sites', type=int, default=8)
    parser.add_argument('--transfers', type=int, default=400)
    parser.add_argument('--deliveries', type=int, default=6000)
    parser.add_argument('--other-customers', type=int, default=20)
    parser.add_argument('--repeat', type=int, default=3)
    args = parser.parse_args()

    temp, rental, sort, data = build_dummy(
        wearers=args.wearers,
        units=args.units,
        sites=args.sites,
        transfers=args.transfers,
        deliveries=args.deliveries,
        other_customers=args.other_customers,
    )
    try:
        print(
            f'dummy wearers={args.wearers} units={args.units} sites={args.sites} '
            f'transfers={args.transfers} deliveries={args.deliveries}'
        )
        best = {}
        last_detail = {}
        for _ in range(max(1, args.repeat)):
            for name, elapsed, detail in measure(rental, sort, data):
                best[name] = min(best.get(name, elapsed), elapsed)
                last_detail[name] = detail
        print(f'{"api":<28} {"best_ms":>10}  detail')
        for name, elapsed in best.items():
            print(f'{name:<28} {elapsed:10.1f}  {last_detail[name]}')
    finally:
        temp.cleanup()


if __name__ == '__main__':
    main()
