"""バーコード発行の着用者一覧が、まとめて数えても同じ結果になること（ダミーデータのみ）。"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from rental_management import service as r


class BarcodeIssueWearerListUnchangedTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'rental.sqlite3'
        r.initialize(self.path)
        self.data = dict(
            customers=[dict(id=1, name='顧客A')],
            products=[dict(id=1, code='A01', name='白衣', sizes=['M'])],
            handles=[dict(id=10, customer_id=1, product_id=1)],
            sites=[dict(id='site-a', customer_id=1, name='本店')],
            presets=[],
        )
        now = '2026-12-01T10:00:00'
        with r.connection(self.path) as c:
            c.execute(
                "INSERT INTO contracts(customer_id,name,kind,start_date,end_date,notes,active,version,created_at,updated_at,service_type) "
                "VALUES(1,'契約','個人レンタル','2026-01-01','','',1,1,?,?,'レンタル')",
                (now, now),
            )
            kid = c.execute('SELECT id FROM contracts').fetchone()[0]
            c.execute(
                'INSERT INTO contract_lines(contract_id,customer_product_id,product_id,quantity) VALUES(?,?,?,?)',
                (kid, 10, 1, 2),
            )
            for i, name in ((1, '着用者甲'), (2, '着用者乙')):
                c.execute(
                    "INSERT INTO wearers(id,customer_id,employee_code,name,kana,site_id,department,contract_id,status,created_at,updated_at,kana_reading) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (i, 1, 'E' + str(i), name, '', 'site-a', '営業', kid, '在籍', now, now, 'よみ' + str(i)),
                )
                c.execute('INSERT INTO wearer_contracts(wearer_id,contract_id) VALUES(?,?)', (i, kid))
            c.execute(
                "INSERT INTO units(id,customer_id,asset_code,barcode,customer_product_id,product_id,size,status,created_at,updated_at) "
                "VALUES(1,1,'RU-00000001','80000001',10,1,'M','貸与中',?,?)",
                (now, now),
            )
            c.execute(
                "INSERT INTO loans(id,customer_id,unit_id,wearer_id,contract_id,issued_date,returned_date,issued_snapshot,created_at,updated_at,relation_type) "
                "VALUES(1,1,1,1,?,'2026-04-01',NULL,?,?,?,'貸与')",
                (kid, json.dumps({'contract': {'service_type': 'レンタル'}}), now, now),
            )
            c.commit()
        self.contract_id = kid

    def tearDown(self):
        self.temp.cleanup()

    def test_page_loan_count_and_contracts_match_direct_queries(self):
        listed = r.get(self.path, self.data, dict(entity='wearers', customer_id='1', page='1', status='在籍'))
        self.assertEqual(listed['total'], 2)
        by_id = {row['id']: row for row in listed['rows']}
        self.assertEqual(by_id[1]['loan_count'], 1)
        self.assertEqual(by_id[2]['loan_count'], 0)
        self.assertEqual(by_id[1]['contract_ids'], [self.contract_id])
        self.assertEqual(by_id[1]['contracts'][0]['customer_product_ids'], [10])
        with r.connection(self.path) as c:
            direct = c.execute(
                'SELECT count(*) FROM loans l JOIN units u ON u.id=l.unit_id '
                'WHERE l.wearer_id=1 AND l.returned_date IS NULL AND IFNULL(u.unreturned,0)=0'
            ).fetchone()[0]
        self.assertEqual(by_id[1]['loan_count'], direct)


if __name__ == '__main__':
    unittest.main()
