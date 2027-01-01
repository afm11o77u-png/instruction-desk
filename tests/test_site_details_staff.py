"""④拠点の詳細から①と同じ担当範囲・集配曜日を保存する。"""
import dummy_local_terms  # noqa: F401
import json
import unittest

import test_web_request_settings as fixtures
import web_request_organizations as org
import web_request_site_details as details
import web_requests as w


class SiteDetailsStaffTest(fixtures.SettingsTest):
    def setUp(self):
        super().setUp()
        self.organization = dict(
            nodes=[
                dict(id='company', parent_id=None, kind='company', name='顧客A', customer_id=1, personnel_registration=True, delivery_method='自社集配', collection_days=['月']),
                dict(id='site', parent_id='company', kind='site', name='駅前店', customer_id=1, site_type='店舗', delivery_method='自社集配', collection_days=['火']),
            ],
            customer_scopes=[],
            staff_scopes=[dict(user_id=2, node_id='company')],
            request_pages=[],
            staff_scope_settings=[dict(user_id=2, customer_id=1)],
        )
        w.save(self.c, self.path, dict(action='organization', organization=self.organization, version=0), self.owner)

    def test_staff_and_days_write_same_org_store(self):
        current = org.read(self.c)
        details.set_node_staff(current, next(n for n in current['nodes'] if n['id'] == 'site'), [3], {1, 2, 3})
        site = next(n for n in current['nodes'] if n['id'] == 'site')
        site['collection_days'] = ['水', '土']
        site['delivery_method'] = '自社集配'
        org.save(self.c, current, current['version'], {1, 2}, {1, 2, 3}, self.owner)
        saved = org.read(self.c)
        site = next(n for n in saved['nodes'] if n['id'] == 'site')
        self.assertEqual(site['collection_days'], ['水', '土'])
        self.assertEqual(details.covering_staff_ids(saved, site), [3])
        company = next(n for n in saved['nodes'] if n['id'] == 'company')
        self.assertEqual(details.covering_staff_ids(saved, company), [2])
        self.assertTrue(site.get('staff_explicit'))

    def test_sales_cannot_edit_site_details(self):
        with self.assertRaises(PermissionError):
            details.handle(self.c, self.path, dict(action='save_site_details', customer_id=1, node_id='site', orgVersion=1, officialName='駅前店', staffUserIds=[3]), self.sales)

    def test_load_includes_staff(self):
        saved = org.read(self.c)
        site = next(n for n in saved['nodes'] if n['id'] == 'site')
        self.assertEqual(details.covering_staff_ids(saved, site), [2])
        self.assertEqual(site['collection_days'], ['火'])


if __name__ == '__main__':
    unittest.main()
