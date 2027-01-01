"""レンタル料金: 対象者判定・日割り・割り方・料金未設定・消費税（ダミーデータのみ）。"""
from __future__ import annotations

import json
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from http.server import ThreadingHTTPServer

import rental_management
import server
import test_web_request_settings as fixtures
from rental_management import rental_fees as fees
from rental_management import service as r


class RentalFeesCalcTest(unittest.TestCase):
    def test_inclusive_days_and_prorate_and_tax(self):
        start, end, days = fees.month_bounds('2026-12')
        self.assertEqual(days, 31)
        self.assertEqual(fees.inclusive_days(start, end), 31)
        self.assertEqual(fees.inclusive_days(fees.parse_iso_day('2026-12-10'), end), 22)
        self.assertEqual(fees.prorate_amount(31000, 31, 31, full_month=True), 31000)
        self.assertEqual(fees.prorate_amount(31000, 10, 31, full_month=False), 10000)
        self.assertEqual(fees.prorate_amount(10000, 10, 31, full_month=False), 3225)
        self.assertEqual(fees.prorate_amount(10000, 10, 30, full_month=False), 3333)
        self.assertEqual(fees.prorate_amount(10000, 31, 30, full_month=False), 10000)
        self.assertEqual(fees.tax_amount(10000), 1000)
        self.assertEqual(fees.tax_amount(10001), 1000)
        self.assertEqual(fees.tax_amount(15), 1)

    def test_auto_period_rules(self):
        start, end, _ = fees.month_bounds('2026-12')
        self.assertEqual(
            fees.auto_period({'service_start_date': '2026-12-10'}, start, end),
            (fees.parse_iso_day('2026-12-10'), end),
        )
        self.assertEqual(
            fees.auto_period({'left_date': '2026-12-10', 'status': '退職'}, start, end),
            (start, fees.parse_iso_day('2026-12-10')),
        )
        self.assertEqual(
            fees.auto_period({'leave_scheduled_date': '2026-12-20'}, start, end),
            (start, fees.parse_iso_day('2026-12-20')),
        )
        self.assertEqual(
            fees.auto_period(
                {'service_start_date': '2026-12-05', 'left_date': '2026-12-20'},
                start, end,
            ),
            (fees.parse_iso_day('2026-12-05'), fees.parse_iso_day('2026-12-20')),
        )
        self.assertEqual(
            fees.auto_period({'service_start_date': '2026-01-01'}, start, end),
            (start, end),
        )
        self.assertEqual(
            fees.auto_period({'joined_date': '2026-12-08'}, start, end),
            (fees.parse_iso_day('2026-12-08'), end),
        )
        self.assertEqual(
            fees.auto_period(
                {'service_start_date': '2026-01-01', 'left_date': '2027-01-15', 'status': '退職'},
                start, end,
            ),
            (start, end),
        )
        self.assertEqual(
            fees.auto_period(
                {'service_start_date': '2026-12-10', 'left_date': '2027-01-15', 'status': '退職'},
                start, end,
            ),
            (fees.parse_iso_day('2026-12-10'), end),
        )


class RentalFeesServiceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.owner = dict(id=1, name='主管理者', role='owner', manage=0, must_change=0)
        self.warehouse = dict(id=2, name='倉庫', role='warehouse', manage=0, must_change=0)
        self.data = dict(
            customers=[dict(id=1, name='ダミー顧客甲')],
            products=[dict(id=1, code='A01', name='白衣', color='白', sizes=['M'])],
            handles=[dict(id=10, customer_id=1, product_id=1, embroidery='')],
            sites=[dict(id='site-a', customer_id=1, name='本店')],
            presets=[],
            canWrite=True,
        )

    def tearDown(self):
        self.temp.cleanup()

    def save(self, body, user=None):
        return r.save(self.path, self.data, user or self.owner, body)

    def contract(self, name, service_type='レンタル'):
        return self.save(dict(
            entity='contract', customer_id=1, name=name, kind='個人レンタル',
            service_type=service_type, start_date='2026-01-01', end_date='', active=True,
            default_ownership='顧客所有' if service_type in ('CL', 'クリーニングのみ') else '自社所有',
            lines=[dict(customer_product_id=10, quantity=3)],
        ))['id']

    def wearer(self, name, code, contract_ids, **extra):
        body = dict(
            entity='wearer', customer_id=1, employee_code=code, name=name,
            status=extra.pop('status', '在籍'), contract_ids=contract_ids,
            site_id='site-a', department=extra.pop('department', '営業部'),
        )
        body.update(extra)
        return self.save(body)['id']

    def state(self, month='2026-12'):
        return fees.rental_fees_state(self.path, self.data, dict(customer_id=1, month=month))

    def people_by_name(self, payload):
        return {row['name']: row for row in payload['people']}

    def test_eligibility_pause_leave_month_and_start(self):
        rental = self.contract('夏レンタル')
        lease = self.contract('リース契約', 'リース')
        cleaning = self.contract('CL契約', 'CL')
        self.wearer('在籍太郎', 'A1', [rental], service_start_date='2026-01-01')
        self.wearer('休止花子', 'A2', [rental], status='休止', service_start_date='2026-01-01')
        self.wearer('リース次郎', 'A3', [lease], service_start_date='2026-01-01')
        self.wearer('CL三郎', 'A4', [cleaning], service_start_date='2026-01-01')
        self.wearer('当月退職', 'A5', [rental], status='退職', service_start_date='2026-01-01', left_date='2026-12-10')
        self.wearer('前月退職', 'A6', [rental], status='退職', service_start_date='2026-01-01', left_date='2026-11-30')
        self.wearer('翌月開始', 'A7', [rental], service_start_date='2027-01-01')
        self.wearer('レンタルとCL', 'A8', [rental, cleaning], service_start_date='2026-01-01')
        self.wearer('翌月退職', 'A9', [rental], status='退職', service_start_date='2026-01-01', left_date='2027-01-15')
        self.wearer('退社日なし', 'A10', [rental], status='退職', service_start_date='2026-01-01')

        payload = self.state()
        names = {row['name'] for row in payload['people']}
        self.assertEqual(names, {'在籍太郎', '当月退職', 'レンタルとCL', '翌月退職'})
        retired = self.people_by_name(payload)['当月退職']
        self.assertEqual(retired['period_start'], '2026-12-01')
        self.assertEqual(retired['period_end'], '2026-12-10')
        self.assertTrue(retired['prorated'])
        later = self.people_by_name(payload)['翌月退職']
        self.assertEqual(later['period_start'], '2026-12-01')
        self.assertEqual(later['period_end'], '2026-12-31')
        self.assertFalse(later['prorated'])
        active = self.people_by_name(payload)['在籍太郎']
        self.assertEqual(active['period_start'], '2026-12-01')
        self.assertEqual(active['period_end'], '2026-12-31')
        self.assertFalse(active['prorated'])
        self.assertNotIn('リース次郎', names)
        lease_payload = fees.rental_fees_state(self.path, self.data, dict(customer_id=1, month='2026-12', kind='リース'))
        lease_person = self.people_by_name(lease_payload)['リース次郎']
        self.assertEqual(lease_person['period_start'], '2026-12-01')
        self.assertEqual(lease_person['period_end'], '2026-12-31')
        self.assertFalse(lease_person['prorated'])
        self.assertEqual(lease_person['rental_contract_ids'], [lease])
        lease_row = next(item for item in lease_payload['rows'] if item['contract_id'] == lease)
        self.assertEqual(lease_row['service_type'], 'リース')
        self.assertEqual(lease_row['contract_name'], 'リース契約')
        rental_row = next(item for item in payload['rows'] if item['contract_id'] == rental)
        self.assertEqual(rental_row['service_type'], 'レンタル')
        self.assertFalse(any(item['contract_id'] == lease for item in payload['rows']))
        self.assertFalse(any(item['contract_id'] == cleaning for item in payload['rows']))
        self.assertNotIn('前月退職', names)
        self.assertNotIn('退社日なし', names)
        self.assertNotIn('休止花子', names)
        self.assertNotIn('CL三郎', names)
        self.assertNotIn('翌月開始', names)

        january = self.state('2027-01')
        january_names = {row['name'] for row in january['people']}
        self.assertIn('翌月退職', january_names)
        january_retired = self.people_by_name(january)['翌月退職']
        self.assertEqual(january_retired['period_start'], '2027-01-01')
        self.assertEqual(january_retired['period_end'], '2027-01-15')
        self.assertTrue(january_retired['prorated'])
        self.assertNotIn('当月退職', january_names)

        february = self.state('2027-02')
        february_names = {row['name'] for row in february['people']}
        self.assertNotIn('翌月退職', february_names)
        self.assertNotIn('当月退職', february_names)

    def test_manual_period_overrides_auto_and_divisor_switch(self):
        rental = self.contract('夏レンタル')
        wearer_id = self.wearer('途中入社', 'B1', [rental], service_start_date='2026-12-10')
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=rental, monthly_fee=31000, month='2026-12',
        ))
        auto = self.people_by_name(self.state())['途中入社']
        self.assertEqual(auto['days'], 22)
        self.assertEqual(auto['amount'], 22000)

        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_period', customer_id=1, wearer_id=wearer_id,
            month='2026-12', start_date='2026-12-01', end_date='2026-12-31',
        ))
        manual = self.people_by_name(self.state())['途中入社']
        self.assertTrue(manual['manual_period'])
        self.assertEqual(manual['period_start'], '2026-12-01')
        self.assertEqual(manual['period_end'], '2026-12-31')
        self.assertEqual(manual['amount'], 31000)
        self.assertFalse(manual['prorated'])

        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_period', customer_id=1, wearer_id=wearer_id,
            month='2026-12', start_date='2026-12-22', end_date='2026-12-31',
        ))
        ten_days = self.state()
        person = self.people_by_name(ten_days)['途中入社']
        self.assertEqual(person['days'], 10)
        self.assertEqual(person['amount'], 10000)
        self.assertEqual(ten_days['divisor'], 'month_days')

        switched = fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_divisor', customer_id=1, divisor='thirty', month='2026-12',
        ))
        person = self.people_by_name(switched)['途中入社']
        self.assertEqual(switched['divisor'], 'thirty')
        self.assertEqual(switched['divisor_days'], 30)
        self.assertEqual(person['amount'], 10333)
        again = self.state()
        self.assertEqual(again['divisor'], 'thirty')

    def test_unset_fee_excluded_from_total_and_tax_truncated(self):
        rental_a = self.contract('契約A')
        rental_b = self.contract('契約B')
        self.wearer('設定済', 'C1', [rental_a], service_start_date='2026-01-01')
        unset_id = self.wearer('未設定', 'C2', [rental_b], service_start_date='2026-01-01')
        mixed_id = self.wearer('複数契約', 'C3', [rental_a, rental_b], service_start_date='2026-01-01')
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=rental_a, monthly_fee=10001, month='2026-12',
        ))
        payload = self.state()
        people = self.people_by_name(payload)
        self.assertFalse(people['設定済']['fee_unset'])
        self.assertEqual(people['設定済']['amount'], 10001)
        self.assertTrue(people['未設定']['fee_unset'])
        self.assertIsNone(people['未設定']['amount'])
        self.assertTrue(people['複数契約']['fee_unset'])
        self.assertEqual(payload['subtotal'], 10001)
        self.assertEqual(payload['tax'], 1000)
        self.assertEqual(payload['total'], 11001)
        detail_names = {person['name'] for row in payload['rows'] for person in row['people']}
        self.assertIn('未設定', detail_names)
        self.assertIn('複数契約', detail_names)
        self.assertNotIn('設定済', detail_names)

        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_wearer_fee', customer_id=1, wearer_id=mixed_id, monthly_fee=5000, month='2026-12',
        ))
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=rental_b, monthly_fee=10001, month='2026-12',
        ))
        after = self.state()
        people = self.people_by_name(after)
        self.assertFalse(people['複数契約']['fee_unset'])
        self.assertEqual(people['複数契約']['monthly_fee'], 5000)
        self.assertFalse(people['未設定']['fee_unset'])
        self.assertEqual(after['subtotal'], 10001 + 5000 + 10001)
        self.assertEqual(after['tax'], fees.tax_amount(after['subtotal']))

        with self.assertRaises(PermissionError):
            fees.save_rental_fees(self.path, self.data, self.warehouse, dict(
                action='save_contract_fee', customer_id=1, contract_id=rental_a, monthly_fee=1, month='2026-12',
            ))
        self.assertEqual(unset_id, people['未設定']['id'])

    def test_wearer_fee_blank_uses_contract_and_existing_tables_untouched(self):
        rental = self.contract('夏レンタル')
        wearer_id = self.wearer('個別月額', 'D1', [rental], service_start_date='2026-12-16')
        before = sqlite3.connect(self.path)
        wearer_before = before.execute('SELECT name, status, service_start_date FROM wearers WHERE id=?', (wearer_id,)).fetchone()
        contract_before = before.execute('SELECT name, service_type FROM contracts WHERE id=?', (rental,)).fetchone()
        before.close()
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=rental, monthly_fee=3100, month='2026-12',
        ))
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_wearer_fee', customer_id=1, wearer_id=wearer_id, monthly_fee=6200, month='2026-12',
        ))
        custom = self.people_by_name(self.state())['個別月額']
        self.assertEqual(custom['monthly_fee'], 6200)
        self.assertEqual(custom['days'], 16)
        self.assertEqual(custom['amount'], 3200)
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_wearer_fee', customer_id=1, wearer_id=wearer_id, monthly_fee=None, month='2026-12',
        ))
        fallback = self.people_by_name(self.state())['個別月額']
        self.assertIsNone(fallback['wearer_monthly_fee'])
        self.assertEqual(fallback['monthly_fee'], 3100)
        after = sqlite3.connect(self.path)
        self.assertEqual(
            after.execute('SELECT name, status, service_start_date FROM wearers WHERE id=?', (wearer_id,)).fetchone(),
            wearer_before,
        )
        self.assertEqual(
            after.execute('SELECT name, service_type FROM contracts WHERE id=?', (rental,)).fetchone(),
            contract_before,
        )
        after.close()

    def test_full_month_wearer_can_receive_wearer_fee(self):
        rental = self.contract('夏レンタル')
        wearer_id = self.wearer('満額太郎', 'E1', [rental], service_start_date='2026-01-01')
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=rental, monthly_fee=8000, month='2026-12',
        ))
        before = self.state()
        person = self.people_by_name(before)['満額太郎']
        self.assertFalse(person['show_detail'])
        self.assertTrue(person['full_month'])
        self.assertIsNone(person['wearer_monthly_fee'])
        self.assertEqual(person['monthly_fee'], 8000)
        row = next(item for item in before['rows'] if item['contract_id'] == rental)
        self.assertEqual([item['name'] for item in row['people']], [])
        self.assertEqual([item['name'] for item in row['members']], ['満額太郎'])

        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_wearer_fee', customer_id=1, wearer_id=wearer_id, monthly_fee=6500, month='2026-12',
        ))
        after = self.people_by_name(self.state())['満額太郎']
        self.assertEqual(after['wearer_monthly_fee'], 6500)
        self.assertEqual(after['monthly_fee'], 6500)
        self.assertTrue(after['show_detail'])
        self.assertEqual(after['amount'], 6500)

    def test_save_people_changes_only_edited_wearers(self):
        rental = self.contract('夏レンタル')
        first_id = self.wearer('満額太郎', 'F1', [rental], service_start_date='2026-01-01')
        second_id = self.wearer('満額次郎', 'F2', [rental], service_start_date='2026-01-01')
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=rental, monthly_fee=8000, month='2026-12',
        ))
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_people', customer_id=1, month='2026-12',
            people=[
                dict(wearer_id=first_id, fee_changed=True, monthly_fee=8000),
                dict(wearer_id=second_id, fee_changed=True, monthly_fee=6500,
                     period_changed=True, start_date='2026-12-10', end_date='2026-12-31'),
            ],
        ))
        payload = self.state()
        people = self.people_by_name(payload)
        self.assertIsNone(people['満額太郎']['wearer_monthly_fee'])
        self.assertEqual(people['満額太郎']['monthly_fee'], 8000)
        self.assertEqual(people['満額次郎']['wearer_monthly_fee'], 6500)
        self.assertEqual(people['満額次郎']['period_start'], '2026-12-10')
        self.assertEqual(people['満額次郎']['period_end'], '2026-12-31')
        saved = sqlite3.connect(self.path)
        rows = saved.execute(
            'SELECT wearer_id, monthly_fee FROM rental_wearer_fees WHERE customer_id=1 ORDER BY wearer_id'
        ).fetchall()
        saved.close()
        self.assertEqual(rows, [(second_id, 6500)])

        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_people', customer_id=1, month='2026-12',
            people=[dict(wearer_id=second_id, fee_changed=True, monthly_fee=8000)],
        ))
        reverted = self.people_by_name(self.state())['満額次郎']
        self.assertIsNone(reverted['wearer_monthly_fee'])
        self.assertEqual(reverted['monthly_fee'], 8000)
        cleared = sqlite3.connect(self.path)
        leftover = cleared.execute(
            'SELECT wearer_id FROM rental_wearer_fees WHERE customer_id=1'
        ).fetchall()
        cleared.close()
        self.assertEqual(leftover, [])

        with self.assertRaises(PermissionError):
            fees.save_rental_fees(self.path, self.data, self.warehouse, dict(
                action='save_people', customer_id=1, month='2026-12',
                people=[dict(wearer_id=first_id, fee_changed=True, monthly_fee=1000)],
            ))

    def test_site_filter_limits_people_and_totals(self):
        self.data['sites'] = [
            dict(id='site-a', customer_id=1, name='本店'),
            dict(id='site-b', customer_id=1, name='札幌店'),
        ]
        rental = self.contract('夏レンタル')
        self.wearer('本店太郎', 'A1', [rental], site_id='site-a', service_start_date='2026-01-01')
        self.wearer('札幌花子', 'B1', [rental], site_id='site-b', service_start_date='2026-01-01')
        self.wearer('未設定次郎', 'C1', [rental], site_id='', service_start_date='2026-01-01')
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=rental, monthly_fee=10000, month='2026-12',
        ))

        all_sites = self.state()
        self.assertEqual(all_sites['site_id'], 'all')
        self.assertEqual({row['name'] for row in all_sites['people']}, {'本店太郎', '札幌花子', '未設定次郎'})
        self.assertEqual(all_sites['subtotal'], 30000)
        self.assertEqual(all_sites['tax'], 3000)
        self.assertEqual(all_sites['total'], 33000)
        self.assertEqual(all_sites['site_unassigned'], 1)
        self.assertEqual(all_sites['rows'][0]['monthly_fee'], 10000)
        self.assertEqual(all_sites['rows'][0]['headcount'], 3)

        home = fees.rental_fees_state(self.path, self.data, dict(customer_id=1, month='2026-12', site_id='site-a'))
        self.assertEqual(home['site_id'], 'site-a')
        self.assertEqual({row['name'] for row in home['people']}, {'本店太郎'})
        self.assertEqual(home['subtotal'], 10000)
        self.assertEqual(home['tax'], 1000)
        self.assertEqual(home['total'], 11000)
        self.assertEqual(home['rows'][0]['monthly_fee'], 10000)
        self.assertEqual(home['rows'][0]['headcount'], 1)

        unassigned = fees.rental_fees_state(
            self.path, self.data, dict(customer_id=1, month='2026-12', site_id='__unassigned__'),
        )
        self.assertEqual({row['name'] for row in unassigned['people']}, {'未設定次郎'})
        self.assertEqual(unassigned['subtotal'], 10000)

        saved = fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=rental, monthly_fee=12000,
            month='2026-12', site_id='site-a',
        ))
        self.assertEqual(saved['site_id'], 'site-a')
        self.assertEqual({row['name'] for row in saved['people']}, {'本店太郎'})
        self.assertEqual(saved['rows'][0]['monthly_fee'], 12000)
        self.assertEqual(saved['subtotal'], 12000)

    def test_department_filter_limits_people_and_lists_site_departments(self):
        self.data['sites'] = [
            dict(id='site-a', customer_id=1, name='本店'),
            dict(id='site-b', customer_id=1, name='札幌店'),
        ]
        rental = self.contract('夏レンタル')
        self.wearer('本店営業', 'A1', [rental], site_id='site-a', department='営業部', service_start_date='2026-01-01')
        self.wearer('本店総務', 'A2', [rental], site_id='site-a', department='総務部', service_start_date='2026-01-01')
        self.wearer('札幌経理', 'B1', [rental], site_id='site-b', department='経理部', service_start_date='2026-01-01')
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=rental, monthly_fee=10000, month='2026-12',
        ))

        home = fees.rental_fees_state(self.path, self.data, dict(
            customer_id=1, month='2026-12', site_id='site-a',
        ))
        self.assertEqual(set(home['departments']), {'営業部', '総務部'})
        self.assertNotIn('経理部', home['departments'])
        self.assertEqual({row['name'] for row in home['people']}, {'本店営業', '本店総務'})

        sales = fees.rental_fees_state(self.path, self.data, dict(
            customer_id=1, month='2026-12', site_id='site-a', department='営業部',
        ))
        self.assertEqual(sales['department'], '営業部')
        self.assertEqual({row['name'] for row in sales['people']}, {'本店営業'})
        self.assertEqual({row['department'] for row in sales['rows']}, {'営業部'})
        self.assertEqual(sales['subtotal'], 10000)
        self.assertEqual(set(sales['departments']), {'営業部', '総務部'})

    def test_lease_fee_save_prorate_and_cl_rejected(self):
        rental = self.contract('夏レンタル')
        lease = self.contract('リース契約', 'リース')
        cleaning = self.contract('CL契約', 'CL')
        cleaning_only = self.contract('クリーニング契約', 'クリーニングのみ')
        self.wearer('レンタル太郎', 'L1', [rental], service_start_date='2026-01-01')
        self.wearer('リース途中', 'L2', [lease], service_start_date='2026-12-10')
        self.wearer('CL三郎', 'L3', [cleaning], service_start_date='2026-01-01')
        self.wearer('クリーニング花子', 'L4', [cleaning_only], service_start_date='2026-01-01')

        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=rental, monthly_fee=31000, month='2026-12',
        ))
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=lease, monthly_fee=31000, month='2026-12',
            kind='リース',
        ))
        saved = fees.rental_fees_state(self.path, self.data, dict(customer_id=1, month='2026-12', kind='リース'))
        lease_row = next(item for item in saved['rows'] if item['contract_id'] == lease)
        self.assertEqual(lease_row['service_type'], 'リース')
        self.assertEqual(lease_row['monthly_fee'], 31000)
        lease_person = self.people_by_name(saved)['リース途中']
        self.assertEqual(lease_person['days'], 22)
        self.assertEqual(lease_person['amount'], 22000)
        self.assertTrue(lease_person['prorated'])
        self.assertEqual(lease_row['subtotal'], 22000)
        self.assertEqual(saved['monthly_subtotal'], 22000)
        self.assertEqual(saved['subtotal'], 22000)
        self.assertEqual(saved['tax'], fees.tax_amount(saved['subtotal']))
        self.assertEqual(saved['total'], saved['subtotal'] + saved['tax'])
        names = {row['name'] for row in saved['people']}
        self.assertEqual(names, {'リース途中'})
        rental_saved = self.state()
        self.assertEqual({row['name'] for row in rental_saved['people']}, {'レンタル太郎'})
        self.assertEqual(rental_saved['subtotal'], 31000)
        self.assertFalse(any(item['contract_id'] in (cleaning, cleaning_only) for item in saved['rows']))

        with self.assertRaises(ValueError) as cleaning_err:
            fees.save_rental_fees(self.path, self.data, self.owner, dict(
                action='save_contract_fee', customer_id=1, contract_id=cleaning, monthly_fee=1000, month='2026-12',
            ))
        self.assertEqual(str(cleaning_err.exception), 'レンタル・リース契約の月額だけ登録できます。')
        with self.assertRaises(ValueError) as cleaning_only_err:
            fees.save_rental_fees(self.path, self.data, self.owner, dict(
                action='save_contract_fee', customer_id=1, contract_id=cleaning_only, monthly_fee=1000, month='2026-12',
            ))
        self.assertEqual(str(cleaning_only_err.exception), 'レンタル・リース契約の月額だけ登録できます。')
        leftover = sqlite3.connect(self.path)
        saved_fees = leftover.execute(
            'SELECT contract_id FROM rental_contract_fees WHERE customer_id=1 ORDER BY contract_id'
        ).fetchall()
        leftover.close()
        self.assertEqual(saved_fees, [(rental,), (lease,)])

    def test_rental_and_lease_counted_once_on_min_contract(self):
        rental = self.contract('夏レンタル')
        lease = self.contract('リース契約', 'リース')
        self.wearer('両方花子', 'M1', [rental, lease], service_start_date='2026-01-01')
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=rental, monthly_fee=10000, month='2026-12',
        ))
        fees.save_rental_fees(self.path, self.data, self.owner, dict(
            action='save_contract_fee', customer_id=1, contract_id=lease, monthly_fee=10000, month='2026-12',
        ))
        payload = self.state()
        person = self.people_by_name(payload)['両方花子']
        self.assertEqual(person['rental_contract_ids'], [rental])
        self.assertEqual(person['billing_contract_id'], rental)
        self.assertEqual(person['amount'], 10000)
        billed_rows = [row for row in payload['rows'] if row['subtotal']]
        self.assertEqual(len(billed_rows), 1)
        self.assertEqual(billed_rows[0]['contract_id'], rental)
        self.assertEqual(billed_rows[0]['subtotal'], 10000)
        self.assertEqual({row['contract_id'] for row in payload['rows']}, {rental})
        self.assertTrue(all(row['headcount'] == 1 for row in payload['rows']))
        self.assertEqual(payload['subtotal'], 10000)
        self.assertEqual(payload['tax'], 1000)
        self.assertEqual(payload['total'], 11000)
        lease_payload = fees.rental_fees_state(self.path, self.data, dict(customer_id=1, month='2026-12', kind='リース'))
        lease_person = self.people_by_name(lease_payload)['両方花子']
        self.assertEqual(lease_person['rental_contract_ids'], [lease])
        self.assertEqual(lease_person['amount'], 10000)
        self.assertEqual(lease_payload['monthly_subtotal'], 10000)


class RentalFeesHttpTest(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.SettingsTest()
        self.fixture.setUp()
        self.root = Path(self.fixture.tmp.name)
        self.desk = self.root / 'desk.sqlite3'
        target = sqlite3.connect(self.desk)
        self.fixture.c.backup(target)
        target.close()
        self.rental = self.root / 'rental.sqlite3'
        rental_management.initialize(self.rental)

        class Handler(server.Handler):
            def session_user(self, c, apply_view_as=True):
                self.real_user = None
                self.view_as = None
                role = self.headers.get('X-Test-Role')
                user = dict(id=1, name='検証者', role=role, manage=0, must_change=0) if role else None
                self.real_user = user
                return user

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.host = '127.0.0.1:' + str(self.http.server_address[1])
        self.url = 'http://' + self.host
        self.patches = [
            patch.object(server, 'DB', self.desk),
            patch.object(server, 'STOCK_DB', self.fixture.path),
            patch.object(server, 'RENTAL_DB', self.rental),
            patch.object(server, 'ALLOWED_HOSTS', {self.host}),
            patch.object(server, 'ALLOWED_ORIGINS', {self.url}),
        ]
        for p in self.patches:
            p.start()
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        for p in reversed(self.patches):
            p.stop()
        self.fixture.tearDown()

    def request(self, path, role=None, body=None):
        headers = {}
        if role:
            headers['X-Test-Role'] = role
        headers['X-Desk-Request'] = '1'
        if body is not None:
            headers['Content-Type'] = 'application/json'
            headers['Origin'] = self.url
        req = Request(self.url + path, data=json.dumps(body).encode() if body is not None else None, headers=headers)
        try:
            with urlopen(req, timeout=5) as response:
                return response.status, response.read()
        except HTTPError as err:
            return err.code, err.read()

    def test_page_and_write_permission(self):
        self.assertEqual(self.request('/rental/rental-fees', None)[0], 401)
        code, body = self.request('/rental/rental-fees?embed=1', 'owner')
        self.assertEqual(code, 200)
        html = body.decode()
        self.assertIn('>料金・請求</a>', html)
        self.assertIn('data-tab="rental_fees"', html)
        self.assertIn('/rental/rental-fees', html)
        self.assertIn('<th>取引区分</th>', html)
        self.assertIn('data-rental-fee-kind="リース"', html)
        self.assertNotIn('日割りの調整額', html)
        self.assertNotIn('>レンタル料金</a>', html)
        menu = html.split('id="customer-nav"', 1)[1].split('</div>', 1)[0]
        self.assertLess(menu.index('異動処理'), menu.index('>料金・請求</a>'))
        code, body = self.request('/api/rental/rental_fees?customer_id=1&month=2026-12', 'warehouse')
        self.assertEqual(code, 200, body)
        payload = json.loads(body)
        self.assertEqual(payload['month'], '2026-12')
        self.assertEqual(payload['divisor'], 'month_days')
        self.assertFalse(payload['can_write'])
        code, _ = self.request('/api/rental/rental_fees', 'warehouse', dict(
            action='save_divisor', customer_id=1, divisor='thirty', month='2026-12',
        ))
        self.assertEqual(code, 403)


def _sqlite_row_user(*, role, manage=0, must_change=0, user_id=1, name='検証者'):
    conn = sqlite3.connect(':memory:')
    conn.row_factory = sqlite3.Row
    conn.execute(
        'CREATE TABLE users(id INTEGER, name TEXT, role TEXT, manage INTEGER, must_change INTEGER)'
    )
    conn.execute(
        'INSERT INTO users VALUES (?,?,?,?,?)',
        (user_id, name, role, manage, must_change),
    )
    row = conn.execute('SELECT * FROM users').fetchone()
    conn.close()
    return row


class RentalFeesCanWriteTest(unittest.TestCase):
    def test_dict_and_sqlite_row_share_write_rules(self):
        cases = [
            dict(role='owner', manage=0, must_change=0, allowed=True),
            dict(role='sales', manage=0, must_change=0, allowed=True),
            dict(role='warehouse', manage=1, must_change=0, allowed=True),
            dict(role='warehouse', manage=0, must_change=0, allowed=False),
            dict(role='owner', manage=0, must_change=1, allowed=False),
            dict(role='sales', manage=0, must_change=1, allowed=False),
        ]
        for case in cases:
            payload = dict(id=1, name='検証者', role=case['role'], manage=case['manage'], must_change=case['must_change'])
            row = _sqlite_row_user(role=case['role'], manage=case['manage'], must_change=case['must_change'])
            self.assertIsInstance(row, sqlite3.Row)
            self.assertFalse(hasattr(row, 'get'))
            self.assertEqual(fees.can_write(payload), case['allowed'], payload)
            self.assertEqual(fees.can_write(row), case['allowed'], dict(row))
            self.assertEqual(fees.can_write(payload), r.can_write(payload))
            self.assertEqual(fees.can_write(row), r.can_write(row))
        self.assertFalse(fees.can_write(None))
        self.assertFalse(r.can_write(None))


class RentalFeesSqliteRowHttpTest(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.SettingsTest()
        self.fixture.setUp()
        self.root = Path(self.fixture.tmp.name)
        self.desk = self.root / 'desk.sqlite3'
        target = sqlite3.connect(self.desk)
        self.fixture.c.backup(target)
        target.close()
        self.rental = self.root / 'rental.sqlite3'
        rental_management.initialize(self.rental)
        self.contract_id, self.wearer_id = self._seed_dummy_ledger()

        class Handler(server.Handler):
            def session_user(self, c, apply_view_as=True):
                self.real_user = None
                self.view_as = None
                role = self.headers.get('X-Test-Role')
                if not role:
                    return None
                manage = int(self.headers.get('X-Test-Manage') or 0)
                must_change = int(self.headers.get('X-Test-Must-Change') or 0)
                user = _sqlite_row_user(role=role, manage=manage, must_change=must_change)
                self.real_user = user
                return user

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.host = '127.0.0.1:' + str(self.http.server_address[1])
        self.url = 'http://' + self.host
        self.patches = [
            patch.object(server, 'DB', self.desk),
            patch.object(server, 'STOCK_DB', self.fixture.path),
            patch.object(server, 'RENTAL_DB', self.rental),
            patch.object(server, 'ALLOWED_HOSTS', {self.host}),
            patch.object(server, 'ALLOWED_ORIGINS', {self.url}),
        ]
        for p in self.patches:
            p.start()
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        for p in reversed(self.patches):
            p.stop()
        self.fixture.tearDown()

    def _seed_dummy_ledger(self):
        now = '2026-12-01T00:00:00'
        with sqlite3.connect(self.rental) as c:
            contract_id = c.execute(
                'INSERT INTO contracts(customer_id, name, kind, start_date, end_date, notes, active, '
                'version, created_at, updated_at, service_type, default_ownership) '
                'VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                (1, 'ダミーレンタル', '個人レンタル', '2026-01-01', '', '', 1, 1, now, now, 'レンタル', '自社所有'),
            ).lastrowid
            wearer_id = c.execute(
                'INSERT INTO wearers(customer_id, employee_code, name, status, joined_date, '
                'service_start_date, department, created_at, updated_at) '
                'VALUES (?,?,?,?,?,?,?,?,?)',
                (1, 'D1', 'ダミー着用者', '在籍', '2026-01-01', '2026-01-01', '営業部', now, now),
            ).lastrowid
            c.execute(
                'INSERT INTO wearer_contracts(wearer_id, contract_id) VALUES (?,?)',
                (wearer_id, contract_id),
            )
            c.commit()
        return int(contract_id), int(wearer_id)

    def request(self, path, role=None, body=None, manage=0, must_change=0):
        headers = {}
        if role:
            headers['X-Test-Role'] = role
            headers['X-Test-Manage'] = str(manage)
            headers['X-Test-Must-Change'] = str(must_change)
        headers['X-Desk-Request'] = '1'
        if body is not None:
            headers['Content-Type'] = 'application/json'
            headers['Origin'] = self.url
        req = Request(self.url + path, data=json.dumps(body).encode() if body is not None else None, headers=headers)
        try:
            with urlopen(req, timeout=5) as response:
                return response.status, response.read()
        except HTTPError as err:
            return err.code, err.read()

    def test_sqlite_row_owner_can_save_all_fee_actions(self):
        code, body = self.request('/api/rental/rental_fees?customer_id=1&month=2026-12', 'owner')
        self.assertEqual(code, 200, body)
        payload = json.loads(body)
        self.assertTrue(payload['can_write'])

        saves = [
            dict(action='save_contract_fee', customer_id=1, contract_id=self.contract_id, monthly_fee=31000, month='2026-12'),
            dict(action='save_wearer_fee', customer_id=1, wearer_id=self.wearer_id, monthly_fee=28000, month='2026-12'),
            dict(action='save_divisor', customer_id=1, divisor='thirty', month='2026-12'),
            dict(
                action='save_period', customer_id=1, wearer_id=self.wearer_id, month='2026-12',
                start_date='2026-12-10', end_date='2026-12-31',
            ),
        ]
        for item in saves:
            code, body = self.request('/api/rental/rental_fees', 'owner', item)
            self.assertEqual(code, 200, (item['action'], body))
            saved = json.loads(body)
            self.assertEqual(saved['customer_id'], 1)
            self.assertIn('saved_at', saved)

        code, body = self.request('/api/rental/rental_fees?customer_id=1&month=2026-12', 'owner')
        self.assertEqual(code, 200, body)
        after = json.loads(body)
        self.assertEqual(after['divisor'], 'thirty')
        person = next(row for row in after['people'] if row['id'] == self.wearer_id)
        self.assertEqual(person['wearer_monthly_fee'], 28000)
        self.assertEqual(person['period_start'], '2026-12-10')
        self.assertEqual(person['period_end'], '2026-12-31')
        contract_row = next(row for row in after['rows'] if row['contract_id'] == self.contract_id)
        self.assertEqual(contract_row['monthly_fee'], 31000)

    def test_sqlite_row_without_write_permission_is_rejected(self):
        denied = [
            ('warehouse', 0, 0),
            ('owner', 0, 1),
            ('sales', 0, 1),
        ]
        body = dict(action='save_contract_fee', customer_id=1, contract_id=self.contract_id, monthly_fee=1, month='2026-12')
        for role, manage, must_change in denied:
            code, response = self.request(
                '/api/rental/rental_fees', role, body, manage=manage, must_change=must_change,
            )
            self.assertEqual(code, 403, (role, manage, must_change, response))

        with sqlite3.connect(self.rental) as c:
            saved = c.execute(
                'SELECT monthly_fee FROM rental_contract_fees WHERE contract_id=?',
                (self.contract_id,),
            ).fetchone()
        self.assertIsNone(saved)


if __name__ == '__main__':
    unittest.main()
