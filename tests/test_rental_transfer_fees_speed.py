"""異動一覧と料金の高速化。表示内容・権限・並び・料金計算は変えない（ダミーデータのみ）。"""
from __future__ import annotations

import sqlite3
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import cleaning_sort
from rental_management import delivery_view as view
from rental_management import rental_fees as fees
from rental_management import service as r
from rental_management import wearer_move

ROOT = Path(__file__).resolve().parents[1]
_ORIG_TODAY_ISO = r._today_iso


class _TodayClock:
    """テスト内の今日。r._today_iso() が実日付を見ないようにする。"""

    def __init__(self, today):
        self.today = today

    def __call__(self, today=None):
        if today is None:
            return self.today
        if isinstance(today, date):
            return today.isoformat()
        return _ORIG_TODAY_ISO(today)


def _install_today_clock(test, today):
    clock = _TodayClock(today)
    patcher = patch.object(r, '_today_iso', side_effect=clock)
    patcher.start()
    test.addCleanup(patcher.stop)
    return clock


def _legacy_customer_name(data, cid):
    customer = next((x for x in (data.get('customers') or []) if x.get('id') == cid), None)
    return (customer or {}).get('name') or ''


def _legacy_site_name(data, site_id):
    key = r._site_key(site_id)
    if not key:
        return ''
    site = next((n for n in (data.get('sites') or []) if r._site_key(n.get('id')) == key), None)
    return (site or {}).get('name') or key


def _legacy_outbound_rows(sort_conn, customer_id, month_start, month_end):
    start = month_start.isoformat()
    end = month_end.isoformat()
    rows = sort_conn.execute(
        'SELECT r.id, r.barcode, r.customer_id, r.wearer_name, r.product_name, r.size, '
        'r.site_id, r.site_name, r.department, r.cancelled, r.confirmed, r.confirmation_id, '
        'c.delivery_date '
        'FROM records r '
        'JOIN confirmations c ON c.id=r.confirmation_id '
        'WHERE r.direction=? AND r.cancelled=0 AND r.confirmed=1 '
        'AND r.customer_id=? AND c.delivery_date>=? AND c.delivery_date<=? '
        'ORDER BY c.delivery_date, r.id',
        ('出荷', customer_id, start, end),
    ).fetchall()
    return [dict(row) for row in rows]


def _legacy_collect(sort_path, rental_path, customer_id, month):
    month = view.parse_month(month, required=True)
    month_start, month_end, month_days = view.month_bounds(month)
    sort_conn = view._connect(sort_path)
    rental_conn = view._connect(rental_path)
    try:
        records = _legacy_outbound_rows(sort_conn, customer_id, month_start, month_end)
        barcodes = {view._text(row.get('barcode')) for row in records if view._text(row.get('barcode'))}
        units = view._load_units_by_barcode(rental_conn, barcodes)
        loans_by_unit = view._load_loans_by_unit(rental_conn, {int(unit['id']) for unit in units.values()})
        items = []
        for row in records:
            day = view.parse_iso_day(row.get('delivery_date'))
            if not day or day < month_start or day > month_end:
                continue
            barcode = view._text(row.get('barcode'))
            unit = units.get(barcode)
            loan = None
            if unit:
                loan = view.pick_loan_as_of(loans_by_unit.get(int(unit['id']), []), day)
            category = view.group_category(loan.get('service_type') if loan else '')
            employee_code = view._text(loan.get('employee_code')) if loan else ''
            wearer_name = view._text(loan.get('wearer_name')) if loan else ''
            if not wearer_name:
                wearer_name = view._text(row.get('wearer_name')) or view.EMPTY_WEARER
            department = view._text(row.get('department'))
            if not department and loan:
                department = view._text(loan.get('department'))
            if not department:
                department = view.EMPTY_DEPARTMENT
            site_id = view._text(row.get('site_id'))
            if not site_id and loan:
                site_id = view._text(loan.get('site_id'))
            product_name = view._text(row.get('product_name')) or view.EMPTY_PRODUCT
            customer_product_id = None
            if unit and unit.get('customer_product_id') not in (None, ''):
                try:
                    customer_product_id = int(unit['customer_product_id'])
                except (TypeError, ValueError):
                    customer_product_id = None
            items.append(dict(
                record_id=int(row['id']),
                barcode=barcode,
                delivery_date=day.isoformat(),
                day=day.day,
                product_name=product_name,
                department=department,
                employee_code=employee_code,
                wearer_name=wearer_name,
                wearer_label=view._wearer_label(employee_code, wearer_name),
                site_id=site_id,
                site_name=view._text(row.get('site_name')),
                service_type=category,
                customer_product_id=customer_product_id,
                contract_id=int(loan['contract_id']) if loan and loan.get('contract_id') not in (None, '') else None,
                source_ref=view._text(loan.get('source_ref')) if loan else '',
            ))
        return items, month_days
    finally:
        if sort_conn:
            sort_conn.close()
        if rental_conn:
            rental_conn.close()


class TransferFeesSpeedTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.path = self.root / 'rental.sqlite3'
        self.sort = self.root / 'cleaning_sort.sqlite3'
        self.clock = _install_today_clock(self, '2026-12-15')
        r.initialize(self.path)
        cleaning_sort.initialize(self.sort)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='ダミー顧客甲'), dict(id=2, name='ダミー顧客乙')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[
                dict(id=10, customer_id=1, product_id=1, embroidery=''),
                dict(id=11, customer_id=1, product_id=1, embroidery='帽子'),
                dict(id=20, customer_id=2, product_id=1, embroidery=''),
            ],
            sites=[
                dict(id='site-a', customer_id=1, name='本店'),
                dict(id='site-b', customer_id=1, name='支店'),
                dict(id='site-d', customer_id=2, name='他店'),
                dict(id='site-e', customer_id=2, name='別店'),
            ],
            presets=[],
            canWrite=True,
            common_contracts=[],
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body):
        return r.save(self.path, self.data, self.owner, body)['id']

    def test_indexes_added_on_new_and_existing_db(self):
        with sqlite3.connect(self.path) as c:
            names = {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        self.assertIn('wearer_transfers_customer_status', names)
        self.assertIn('unit_transfers_customer_status', names)
        self.assertIn('wearers_leave_scheduled', names)
        self.assertIn('wearer_contracts_contract', names)
        with sqlite3.connect(self.sort) as c:
            sort_names = {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        self.assertIn('records_confirmation', sort_names)
        self.assertIn('confirmations_customer_date', sort_names)

        old = self.root / 'old.sqlite3'
        r.initialize(old)
        with sqlite3.connect(old) as c:
            c.execute('DROP INDEX IF EXISTS wearer_transfers_customer_status')
            c.execute('DROP INDEX IF EXISTS unit_transfers_customer_status')
            c.execute('DROP INDEX IF EXISTS wearers_leave_scheduled')
            c.execute('DROP INDEX IF EXISTS wearer_contracts_contract')
            before = c.execute('SELECT count(*) FROM wearers').fetchone()[0]
        r.initialize(old)
        with sqlite3.connect(old) as c:
            names = {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='index'")}
            after = c.execute('SELECT count(*) FROM wearers').fetchone()[0]
        self.assertIn('wearer_transfers_customer_status', names)
        self.assertIn('unit_transfers_customer_status', names)
        self.assertIn('wearers_leave_scheduled', names)
        self.assertIn('wearer_contracts_contract', names)
        self.assertEqual(after, before)

        old_sort = self.root / 'old_sort.sqlite3'
        cleaning_sort.initialize(old_sort)
        with sqlite3.connect(old_sort) as c:
            c.execute('DROP INDEX IF EXISTS records_confirmation')
            c.execute('DROP INDEX IF EXISTS confirmations_customer_date')
        cleaning_sort.initialize(old_sort)
        with sqlite3.connect(old_sort) as c:
            sort_names = {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        self.assertIn('records_confirmation', sort_names)
        self.assertIn('confirmations_customer_date', sort_names)

    def test_due_apply_skips_same_day_but_runs_when_date_changes(self):
        self.clock.today = '2027-01-01'
        rental = self.save(dict(
            entity='contract', customer_id=1, name='レンタル契約', kind='個人レンタル',
            service_type='レンタル', start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=1)],
        ))
        wearer = self.save(dict(
            entity='wearer', customer_id=1, employee_code='A1', name='予定太郎',
            status='在籍', site_id='site-a', contract_ids=[rental],
        ))
        r.wearer_transfer(self.path, self.data, self.owner, dict(
            wearer_id=wearer, customer_id=1, to_site_id='site-b',
            transfer_date='2027-01-02', version=1,
        ))
        first = r.apply_due_transfers(self.path)
        self.assertEqual(first['applied'], 0)
        skipped = r.apply_due_transfers(self.path)
        self.assertEqual(skipped['applied'], 0)
        listed = r.wearer_transfer_list(self.path, self.data, dict(kind='scheduled'))
        self.assertEqual(listed['total'], 1)
        self.clock.today = '2027-01-02'
        applied = r.apply_due_transfers(self.path)
        self.assertEqual(applied['applied'], 1)
        self.assertEqual(r.wearer_transfer_list(self.path, self.data, dict(kind='applied'))['total'], 1)
        self.assertEqual(r.wearer_transfer_list(self.path, self.data, dict(kind='scheduled'))['total'], 0)

        with sqlite3.connect(self.path) as c:
            c.execute(
                "UPDATE wearers SET leave_scheduled_date='2027-01-03' WHERE id=?",
                (wearer,),
            )
            c.commit()
        self.clock.today = '2027-01-02'
        self.assertEqual(r.apply_due_wearer_leaves(self.path)['applied'], 0)
        self.assertEqual(r.apply_due_wearer_leaves(self.path)['applied'], 0)
        self.clock.today = '2027-01-03'
        self.assertEqual(r.apply_due_wearer_leaves(self.path)['applied'], 1)
        with sqlite3.connect(self.path) as c:
            status = c.execute('SELECT status, left_date FROM wearers WHERE id=?', (wearer,)).fetchone()
        self.assertEqual(status[0], '退職')
        self.assertEqual(status[1], '2027-01-03')

    def test_transfer_list_names_scope_and_order_match_legacy_lookup(self):
        rental1 = self.save(dict(
            entity='contract', customer_id=1, name='甲契約', kind='個人レンタル',
            service_type='レンタル', start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=1)],
        ))
        rental2 = self.save(dict(
            entity='contract', customer_id=2, name='乙契約', kind='個人レンタル',
            service_type='レンタル', start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=20, quantity=1)],
        ))
        w1 = self.save(dict(
            entity='wearer', customer_id=1, employee_code='A1', name='甲太郎',
            status='在籍', site_id='site-a', contract_ids=[rental1],
        ))
        w2 = self.save(dict(
            entity='wearer', customer_id=2, employee_code='B1', name='乙花子',
            status='在籍', site_id='site-d', contract_ids=[rental2],
        ))
        r.wearer_transfer(self.path, self.data, self.owner, dict(
            wearer_id=w1, customer_id=1, to_site_id='site-b', transfer_date='2026-11-02', version=1,
        ))
        r.wearer_transfer(self.path, self.data, self.owner, dict(
            wearer_id=w2, customer_id=2, to_site_id='site-e', transfer_date='2026-11-01', version=1,
        ))
        listed = r.wearer_transfer_list(self.path, self.data, dict(kind='applied'))
        self.assertEqual([row['transfer_date'] for row in listed['rows']], ['2026-11-01', '2026-11-02'])
        for row in listed['rows']:
            self.assertEqual(row['customer_name'], _legacy_customer_name(self.data, row['customer_id']))
            self.assertEqual(row['from_site_name'], _legacy_site_name(self.data, row['from_site_id']))
            self.assertEqual(row['to_site_name'], _legacy_site_name(self.data, row['to_site_id']))
        limited = dict(self.data, customers=[dict(id=1, name='ダミー顧客甲')])
        scoped = r.wearer_transfer_list(self.path, limited, dict(kind='applied'))
        self.assertEqual(scoped['total'], 1)
        self.assertEqual(scoped['rows'][0]['customer_id'], 1)
        self.assertEqual(scoped['rows'][0]['customer_name'], 'ダミー顧客甲')

        process = wearer_move.wearer_transfer_process_state(
            self.path, self.data, self.owner, dict(customer_id=1),
        )
        self.assertEqual([row['name'] for row in process['wearers']], ['甲太郎'])
        self.assertEqual(process['wearers'][0]['site_name'], '支店')
        self.assertEqual(process['wearers'][0]['contract_ids'], [rental1])

    def _seed_fee_case(self):
        lease = self.save(dict(
            entity='contract', customer_id=1, name='リース契約', kind='個人レンタル',
            service_type='リース', start_date='2026-01-01', end_date='', active=True,
            lines=[dict(customer_product_id=10, quantity=1), dict(customer_product_id=11, quantity=1)],
        ))
        cl = self.save(dict(
            entity='contract', customer_id=1, name='CL契約', kind='個人レンタル',
            service_type='CL', start_date='2026-01-01', end_date='', active=True,
            default_ownership='顧客所有',
            lines=[dict(customer_product_id=10, quantity=1)],
        ))
        wearer = self.save(dict(
            entity='wearer', customer_id=1, employee_code='L1', name='リース花子',
            status='在籍', site_id='site-a', contract_ids=[lease], service_start_date='2026-01-01',
        ))
        cl_wearer = self.save(dict(
            entity='wearer', customer_id=1, employee_code='C1', name='CL太郎',
            status='在籍', site_id='site-a', contract_ids=[cl], service_start_date='2026-01-01',
        ))
        unit = self.save(dict(
            entity='unit', customer_id=1, barcode='FEE001', customer_product_id=10, size='M', status='待機',
        ))
        hat_unit = self.save(dict(
            entity='unit', customer_id=1, barcode='FEE003', customer_product_id=11, size='M', status='待機',
        ))
        cl_unit = self.save(dict(
            entity='unit', customer_id=1, barcode='FEE002', customer_product_id=10, size='M', status='待機',
        ))
        self.save(dict(
            entity='loan', action='issue', unit_id=unit, wearer_id=wearer,
            contract_id=lease, issued_date='2026-01-01',
        ))
        self.save(dict(
            entity='loan', action='issue', unit_id=hat_unit, wearer_id=wearer,
            contract_id=lease, issued_date='2026-01-01',
        ))
        self.save(dict(
            entity='loan', action='assign', unit_id=cl_unit, wearer_id=cl_wearer,
            contract_id=cl, issued_date='2026-01-01',
        ))
        with sqlite3.connect(self.path) as conn:
            conn.execute('UPDATE contracts SET source_ref=? WHERE id=?', ('1:dep:lease', lease))
            conn.execute('UPDATE contracts SET source_ref=? WHERE id=?', ('1:dep:cl', cl))
            conn.commit()
        self.data['common_contracts'] = [
            dict(ref='1:dep:lease', customer_id=1, contract=dict(service_type='リース', uniforms=[
                dict(customer_product_id=10, display_name='白衣', cleaning_fee=200),
                dict(customer_product_id=11, display_name='帽子', cleaning_fee=0),
            ])),
            dict(ref='1:dep:cl', customer_id=1, contract=dict(service_type='CL', uniforms=[
                dict(customer_product_id=10, display_name='白衣', cleaning_fee=150),
            ])),
        ]
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=lease, monthly_fee=10000, month='2026-12', kind='リース',
        ), self.sort)
        with sqlite3.connect(self.sort) as conn:
            cur = conn.execute(
                'INSERT INTO confirmations(customer_id,customer_name,delivery_date,confirmed_at,inbound_count,outbound_count,user_id,user_name) '
                'VALUES(?,?,?,?,?,?,?,?)',
                (1, 'ダミー顧客甲', '2026-12-10', '2026-12-10 18:00:00', 0, 4, 1, '検証者'),
            )
            conf = cur.lastrowid
            rows = [
                ('FEE001', '出荷', '白衣', 0, 1, conf),
                ('FEE001', '出荷', '白衣', 0, 1, conf),
                ('FEE003', '出荷', '帽子', 0, 1, conf),
                ('FEE001', '出荷', 'ズボン', 0, 1, conf),
                ('FEE001', '出荷', '白衣', 1, 1, conf),
                ('FEE001', '出荷', '白衣', 0, 0, None),
                ('FEE001', '入荷', '白衣', 0, 1, conf),
                ('FEE002', '出荷', '白衣', 0, 1, conf),
            ]
            for barcode, direction, product, cancelled, confirmed, confirmation_id in rows:
                conn.execute(
                    'INSERT INTO records(barcode,direction,recorded_at,user_id,user_name,customer_id,customer_name,'
                    'wearer_name,product_name,size,site_name,site_id,department,cancelled,confirmed,confirmation_id) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (
                        barcode, direction, '2026-12-10 10:00:00', 1, '検証者', 1, 'ダミー顧客甲',
                        '着用者', product, 'M', '本店', 'site-a', '営業部', cancelled, confirmed, confirmation_id,
                    ),
                )
            conn.commit()
        return dict(lease=lease, cl=cl)

    def test_fee_results_match_legacy_collection_and_rules(self):
        ids = self._seed_fee_case()
        current_items, _ = view.collect_delivery_items(self.sort, self.path, 1, '2026-12')
        legacy_items, _ = _legacy_collect(self.sort, self.path, 1, '2026-12')
        self.assertEqual(current_items, legacy_items)
        self.assertEqual(len(current_items), 5)

        lease = fees.rental_fees_state(
            self.path, self.data, dict(customer_id=1, month='2026-12', kind='リース'), self.sort,
        )
        self.assertEqual(lease['kind'], 'リース')
        self.assertEqual(lease['monthly_subtotal'], 10000)
        products = {row['product_name']: row for row in lease['cleaning_rows']}
        self.assertEqual(products['白衣']['quantity'], 2)
        self.assertEqual(products['白衣']['unit_price'], 200)
        self.assertEqual(products['白衣']['amount'], 400)
        self.assertFalse(products['白衣']['fee_unset'])
        self.assertEqual(products['帽子']['quantity'], 1)
        self.assertEqual(products['帽子']['unit_price'], 0)
        self.assertEqual(products['帽子']['amount'], 0)
        self.assertFalse(products['帽子']['fee_unset'])
        self.assertEqual(products['ズボン']['quantity'], 1)
        self.assertEqual(products['ズボン']['unit_price'], 200)
        self.assertFalse(products['ズボン']['fee_unset'])
        self.assertEqual(lease['cleaning_quantity'], 4)
        self.assertEqual(lease['cleaning_subtotal'], 600)
        self.assertEqual(lease['subtotal'], 10600)
        self.assertEqual(lease['tax'], fees.tax_amount(10600))
        self.assertEqual(lease['total'], 10600 + lease['tax'])

        unset_unit = self.save(dict(
            entity='unit', customer_id=1, barcode='FEE004', customer_product_id=10, size='M', status='待機',
            allow_off_master_size=1,
        ))
        with sqlite3.connect(self.path) as conn:
            conn.execute('UPDATE units SET customer_product_id=99 WHERE id=?', (unset_unit,))
            wearer_id = conn.execute("SELECT id FROM wearers WHERE employee_code='L1'").fetchone()[0]
            conn.execute(
                'INSERT INTO loans(customer_id,unit_id,wearer_id,contract_id,issued_date,returned_date,issued_snapshot,return_notes,version,created_at,updated_at) '
                'VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                (1, unset_unit, wearer_id, ids['lease'], '2026-01-01', None, '{}', '', 1, '2026-01-01T00:00:00', '2026-01-01T00:00:00'),
            )
            conn.commit()
        with sqlite3.connect(self.sort) as conn:
            conf = conn.execute('SELECT id FROM confirmations WHERE customer_id=1').fetchone()[0]
            conn.execute(
                'INSERT INTO records(barcode,direction,recorded_at,user_id,user_name,customer_id,customer_name,'
                'wearer_name,product_name,size,site_name,site_id,department,cancelled,confirmed,confirmation_id) '
                'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                ('FEE004', '出荷', '2026-12-10 10:00:00', 1, '検証者', 1, 'ダミー顧客甲',
                 '着用者', '未設定品', 'M', '本店', 'site-a', '営業部', 0, 1, conf),
            )
            conn.commit()
        unset_payload = fees.rental_fees_state(
            self.path, self.data, dict(customer_id=1, month='2026-12', kind='リース'), self.sort,
        )
        unset_row = next(row for row in unset_payload['cleaning_rows'] if row['product_name'] == '未設定品')
        self.assertTrue(unset_row['fee_unset'])
        self.assertIsNone(unset_row['unit_price'])
        self.assertEqual(unset_payload['cleaning_unset_count'], 1)
        self.assertEqual(lease['people'][0]['amount'], 10000)

        cl = fees.rental_fees_state(
            self.path, self.data, dict(customer_id=1, month='2026-12', kind='CL'), self.sort,
        )
        self.assertEqual(cl['monthly_subtotal'], 0)
        self.assertEqual(cl['cleaning_rows'][0]['product_name'], '白衣')
        self.assertEqual(cl['cleaning_rows'][0]['quantity'], 1)
        self.assertEqual(cl['cleaning_rows'][0]['amount'], 150)
        self.assertEqual(cl['subtotal'], 150)
        self.assertGreater(ids['lease'], 0)

        rental = fees.rental_fees_state(
            self.path, self.data, dict(customer_id=1, month='2026-12', kind='レンタル'), self.sort,
        )
        self.assertEqual(rental['people'], [])
        self.assertEqual(rental['cleaning_rows'], [])

    def test_fee_cleaning_counts_month_boundary_delivery_dates(self):
        ids = self._seed_fee_case()
        with sqlite3.connect(self.sort) as conn:
            for delivery_date, barcode in (
                ('2026-11-30', 'FEE001'),
                ('2026-12-01', 'FEE001'),
                ('2026-12-31', 'FEE001'),
                ('2027-01-01', 'FEE001'),
            ):
                cur = conn.execute(
                    'INSERT INTO confirmations(customer_id,customer_name,delivery_date,confirmed_at,inbound_count,outbound_count,user_id,user_name) '
                    'VALUES(?,?,?,?,?,?,?,?)',
                    (1, 'ダミー顧客甲', delivery_date, delivery_date + ' 18:00:00', 0, 1, 1, '検証者'),
                )
                conn.execute(
                    'INSERT INTO records(barcode,direction,recorded_at,user_id,user_name,customer_id,customer_name,'
                    'wearer_name,product_name,size,site_name,site_id,department,cancelled,confirmed,confirmation_id) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (
                        barcode, '出荷', delivery_date + ' 10:00:00', 1, '検証者', 1, 'ダミー顧客甲',
                        '着用者', '白衣', 'M', '本店', 'site-a', '営業部', 0, 1, cur.lastrowid,
                    ),
                )
            conn.commit()
        december = fees.rental_fees_state(
            self.path, self.data, dict(customer_id=1, month='2026-12', kind='リース'), self.sort,
        )
        products = {row['product_name']: row for row in december['cleaning_rows']}
        self.assertEqual(products['白衣']['quantity'], 4)
        self.assertEqual(december['cleaning_quantity'], 6)
        november = fees.rental_fees_state(
            self.path, self.data, dict(customer_id=1, month='2026-11', kind='リース'), self.sort,
        )
        self.assertEqual(november['cleaning_quantity'], 1)
        january = fees.rental_fees_state(
            self.path, self.data, dict(customer_id=1, month='2027-01', kind='リース'), self.sort,
        )
        self.assertEqual(january['cleaning_quantity'], 1)
        self.assertGreater(ids['lease'], 0)

    def test_prepared_loan_pick_matches_legacy(self):
        loans = [
            dict(id=1, issued_date='2026-12-01', returned_date='2026-12-10', service_type='レンタル'),
            dict(id=2, issued_date='2026-12-11', returned_date=None, service_type='リース'),
            dict(id=3, issued_date='2026-11-01', returned_date='2026-11-30', service_type='CL'),
        ]
        prepared = view._prepare_loans_for_pick(loans)
        for day in ('2026-11-15', '2026-12-01', '2026-12-10', '2026-12-11', '2026-12-20'):
            parsed = view.parse_iso_day(day)
            self.assertEqual(
                view._pick_prepared_loan(prepared, parsed),
                view.pick_loan_as_of(loans, parsed),
            )

    def test_client_skips_unused_boot_calls_and_chunks_long_lists(self):
        app = (ROOT / 'rental_management' / 'app.js').read_text(encoding='utf-8')
        self.assertIn('needsHomeSummary', app)
        self.assertIn('!isTransferPage() && !isCustomerSidePage()', app)
        self.assertIn('function transferListRowHtml', app)
        self.assertIn('insertAdjacentHTML', app)
        html = (ROOT / 'rental_management' / 'index.html').read_text(encoding='utf-8')
        self.assertIn('/rental/app.js?v=20270101_barcode_transfer_move', html)


class DummyScaleTimingTest(unittest.TestCase):
    def test_dummy_scale_list_and_fees_stay_correct(self):
        _install_today_clock(self, '2026-12-15')
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        path = root / 'rental.sqlite3'
        sort = root / 'cleaning_sort.sqlite3'
        r.initialize(path)
        cleaning_sort.initialize(sort)
        customers = [dict(id=i, name=f'顧客{i:03d}') for i in range(1, 201)]
        sites = []
        for cid in range(1, 201):
            sites.append(dict(id=f's{cid}-0', customer_id=cid, name=f'本店{cid}'))
            sites.append(dict(id=f's{cid}-1', customer_id=cid, name=f'支店{cid}'))
        data = dict(customers=customers, sites=sites, canWrite=True, common_contracts=[], handles=[], products=[])
        now = '2026-12-01T00:00:00'
        with sqlite3.connect(path) as c:
            contracts = []
            for cid in range(1, 201):
                contracts.append((cid, 'リース契約', '個人レンタル', '2026-01-01', '', '', 1, f'{cid}:dep:リース', 1, now, now, 'リース'))
            c.executemany(
                'INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,source_ref,version,created_at,updated_at,service_type) '
                'VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                contracts,
            )
            contract_ids = {row[1]: row[0] for row in c.execute('SELECT id, customer_id FROM contracts')}
            wearers = []
            for i in range(1, 5001):
                cid = ((i - 1) % 200) + 1
                wearers.append((cid, f'E{i:05d}', f'着用者{i:05d}', f's{cid}-0', '部署A', '在籍', '2026-01-01', 1, now, now, '2026-01-01'))
            c.executemany(
                'INSERT INTO wearers(customer_id,employee_code,name,site_id,department,status,joined_date,version,created_at,updated_at,service_start_date) '
                'VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                wearers,
            )
            wearer_rows = list(c.execute('SELECT id, customer_id FROM wearers'))
            c.executemany(
                'INSERT INTO wearer_contracts(wearer_id, contract_id) VALUES(?,?)',
                [(wid, contract_ids[cid]) for wid, cid in wearer_rows],
            )
            c.executemany(
                'INSERT INTO rental_contract_fees(contract_id, customer_id, monthly_fee) VALUES(?,?,?)',
                [(contract_ids[cid], cid, 8000) for cid in range(1, 201)],
            )
            transfers = []
            for i, (wid, cid) in enumerate(wearer_rows[:3000]):
                transfers.append((wid, cid, '2026-11-15', f's{cid}-0', f's{cid}-1', 'applied', '[]', 1, now, now, now))
            c.executemany(
                'INSERT INTO wearer_transfers(wearer_id,customer_id,transfer_date,from_site_id,to_site_id,status,relabel_unit_ids,version,created_at,updated_at,applied_at) '
                'VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                transfers,
            )
            units = []
            loans = []
            for i, (wid, cid) in enumerate(wearer_rows[:2000], start=1):
                units.append((cid, f'A{i:06d}', f'B{i:06d}', 10, 1, 'M', '貸与中', '2026-01-01', '', 1, now, now))
                loans.append((cid, i, wid, contract_ids[cid], '2026-01-01', None, '{}', '', 1, now, now))
            c.executemany(
                'INSERT INTO units(customer_id,asset_code,barcode,customer_product_id,product_id,size,status,acquired_date,notes,version,created_at,updated_at) '
                'VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                units,
            )
            c.executemany(
                'INSERT INTO loans(customer_id,unit_id,wearer_id,contract_id,issued_date,returned_date,issued_snapshot,return_notes,version,created_at,updated_at) '
                'VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                loans,
            )
            c.commit()
        data['common_contracts'] = [
            dict(ref=f'{cid}:dep:リース', customer_id=cid, contract=dict(
                service_type='リース',
                uniforms=[dict(customer_product_id=10, display_name='白衣', cleaning_fee=200)],
            ))
            for cid in range(1, 201)
        ]
        with sqlite3.connect(sort) as c:
            cur = c.execute(
                'INSERT INTO confirmations(customer_id,customer_name,delivery_date,confirmed_at,inbound_count,outbound_count,user_id,user_name) '
                'VALUES(?,?,?,?,?,?,?,?)',
                (1, '顧客001', '2026-12-10', '2026-12-10 18:00:00', 0, 20000, 1, '検証者'),
            )
            conf = cur.lastrowid
            records = []
            for i in range(20000):
                records.append((
                    f'B{(i % 2000) + 1:06d}', '出荷', '2026-12-10 10:00:00', 1, '検証者', 1, '顧客001',
                    '着用者', '白衣', 'M', '本店1', 's1-0', '部署A', 0, 1, conf,
                ))
            c.executemany(
                'INSERT INTO records(barcode,direction,recorded_at,user_id,user_name,customer_id,customer_name,'
                'wearer_name,product_name,size,site_name,site_id,department,cancelled,confirmed,confirmation_id) '
                'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                records,
            )
            c.commit()

        t0 = time.perf_counter()
        listed = r.wearer_transfer_list(path, data, dict(kind='applied'))
        list_ms = (time.perf_counter() - t0) * 1000
        self.assertEqual(listed['total'], 3000)
        self.assertEqual(listed['rows'][0]['customer_name'], _legacy_customer_name(data, listed['rows'][0]['customer_id']))
        self.assertEqual(
            listed['rows'],
            sorted(listed['rows'], key=lambda item: (item.get('transfer_date') or '', 0 if item.get('kind') == 'wearer' else 1, item.get('id') or 0)),
        )

        t0 = time.perf_counter()
        payload = fees.rental_fees_state(path, data, dict(customer_id=1, month='2026-12', kind='リース'), sort)
        fee_ms = (time.perf_counter() - t0) * 1000
        self.assertEqual(payload['cleaning_quantity'], 20000)
        self.assertEqual(payload['cleaning_rows'][0]['unit_price'], 200)
        self.assertEqual(payload['cleaning_rows'][0]['amount'], 200 * 20000)
        self.assertFalse(payload['cleaning_rows'][0]['fee_unset'])
        self.assertEqual(payload['monthly_subtotal'], 8000 * len(payload['people']))
        self.assertEqual(payload['subtotal'], payload['monthly_subtotal'] + payload['cleaning_subtotal'])
        print(f'dummy-scale transfer_list={list_ms:.1f}ms fees_lease={fee_ms:.1f}ms')
        self.assertLess(list_ms, 2000)
        self.assertLess(fee_ms, 2000)


if __name__ == '__main__':
    unittest.main()
