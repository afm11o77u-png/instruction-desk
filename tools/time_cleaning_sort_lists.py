#!/usr/bin/env python3
"""クリーニング仕分け各ページの一覧API処理時間だけを測る。

  py -3 -X utf8 tools/time_cleaning_sort_lists.py
  py -3 -X utf8 tools/time_cleaning_sort_lists.py --data-dir data

データの中身は表示しない。読み取り専用で、既存DBは書き換えない。
突き合わせAPIは書き込みがあり得るため、仕分けDBの一時コピー上で測る。
"""
from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cleaning_sort

USER = dict(id=1, name='計測', role='owner', manage=1, must_change=0)
READ_APIS = (
    'history',
    'confirmations',
    'inbound-customer',
    'outbound-customer',
    'outbound-compare',
    'unconfirmed-inbound',
    'customers',
    'factory-flags/history',
    'factory-flags/history-customer',
    'returns',
    'returns-customer',
    'barcode-delete',
    'barcode-delete-customer',
)


def _copy_db(src: Path, dest: Path):
    if not src.exists():
        return False
    shutil.copy2(src, dest)
    for suffix in ('-wal', '-shm'):
        extra = Path(str(src) + suffix)
        if extra.exists():
            shutil.copy2(extra, Path(str(dest) + suffix))
    return True


def _desk(path: Path):
    if not path.exists():
        conn = sqlite3.connect(':memory:')
        conn.row_factory = sqlite3.Row
        return conn
    conn = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def _seconds(fn):
    start = time.perf_counter()
    fn()
    return time.perf_counter() - start


def _first_customer_id(stock_path: Path):
    if not stock_path.exists():
        return None
    conn = sqlite3.connect(stock_path.resolve().as_uri() + '?mode=ro', uri=True, timeout=15)
    try:
        row = conn.execute('SELECT id FROM customers WHERE active=1 ORDER BY id LIMIT 1').fetchone()
        return int(row[0]) if row else None
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def measure(data_dir: Path):
    sort_path = data_dir / 'cleaning_sort.sqlite3'
    rental_path = data_dir / 'rental.sqlite3'
    stock_path = data_dir / 'stock.sqlite3'
    desk_path = data_dir / 'instructions.sqlite3'
    if not sort_path.exists():
        raise SystemExit('cleaning_sort.sqlite3 が見つかりません。')
    customer_id = _first_customer_id(stock_path)
    desk = _desk(desk_path)
    results = []
    try:
        calls = {
            'history': lambda: cleaning_sort.history(sort_path, rental_path, stock_path, desk),
            'confirmations': lambda: cleaning_sort.confirmations(sort_path),
            'inbound-customer': lambda: cleaning_sort.inbound_customer_state(sort_path, USER, stock_path),
            'outbound-customer': lambda: cleaning_sort.outbound_customer_state(sort_path, USER, stock_path),
            'outbound-compare': lambda: cleaning_sort.outbound_compare(sort_path, USER, rental_path, stock_path, desk),
            'unconfirmed-inbound': lambda: cleaning_sort.unconfirmed_inbound(sort_path, USER, rental_path, stock_path),
            'customers': lambda: cleaning_sort.list_customers(stock_path, USER),
            'factory-flags/history': lambda: cleaning_sort.factory_flag_history(sort_path, USER, stock_path=stock_path),
            'returns': lambda: cleaning_sort.returned_history(sort_path, USER, stock_path=stock_path),
            'barcode-delete': lambda: cleaning_sort.deleted_history(sort_path, USER, stock_path=stock_path),
        }
        if customer_id is not None:
            calls['factory-flags/history-customer'] = lambda: cleaning_sort.factory_flag_history(
                sort_path, USER, customer_id=customer_id, stock_path=stock_path
            )
            calls['returns-customer'] = lambda: cleaning_sort.returned_history(
                sort_path, USER, customer_id=customer_id, stock_path=stock_path
            )
            calls['barcode-delete-customer'] = lambda: cleaning_sort.deleted_history(
                sort_path, USER, customer_id=customer_id, stock_path=stock_path
            )
        for name in READ_APIS:
            fn = calls.get(name)
            if fn is None:
                continue
            results.append((name, _seconds(fn)))
        with tempfile.TemporaryDirectory() as tmp:
            copied = Path(tmp) / 'cleaning_sort.sqlite3'
            _copy_db(sort_path, copied)
            results.append((
                'match',
                _seconds(lambda: cleaning_sort.match_customers(copied, rental_path, stock_path, desk)),
            ))
    finally:
        desk.close()
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description='クリーニング仕分け一覧APIの処理時間だけを測る')
    parser.add_argument('--data-dir', default=str(ROOT / 'data'))
    args = parser.parse_args(argv)
    data_dir = Path(args.data_dir)
    for name, seconds in measure(data_dir):
        print(f'{name} {seconds:.4f}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
