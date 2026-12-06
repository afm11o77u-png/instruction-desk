"""customers.trade_types の保存値を空にする（列は DROP しない）。何度実行しても同じ。"""
from __future__ import annotations

from contextlib import closing
from pathlib import Path
import sys

_STOCK = Path(__file__).resolve().parent / 'stock-desk'
if str(_STOCK) not in sys.path:
    sys.path.insert(0, str(_STOCK))


def clear_customer_trade_types(path):
    """STOCK_DB の trade_types 列があれば、空でない値を '' にする。戻り値は更新件数。"""
    import stock
    path = Path(path)
    if not path.exists():
        return 0
    with closing(stock.connect(path)) as s, s:
        cols = {r['name'] for r in s.execute('PRAGMA table_info(customers)')}
        if 'trade_types' not in cols:
            return 0
        cur = s.execute("UPDATE customers SET trade_types='' WHERE trade_types IS NOT NULL AND trade_types<>''")
        return cur.rowcount or 0
