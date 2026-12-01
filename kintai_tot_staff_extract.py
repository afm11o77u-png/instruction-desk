"""Fill kintai_tot_staff once from the old code in git history.

Moves STAFF entries out of kintai_touch_on_time.py into the kintai_tot_staff
table of data/instructions.sqlite3. Prints counts only, never names or codes.

Safe to run again: existing rows are never overwritten, and the database is
backed up to data/backups/ before the first write. If the source commit is not
present in git history, nothing is written and counts of 0 are returned.

    python -X utf8 kintai_tot_staff_extract.py           # fill missing rows
    python -X utf8 kintai_tot_staff_extract.py --check   # counts only, no writes
"""
import ast
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import kintai_touch_on_time

ROOT = Path(__file__).resolve().parent
SOURCE = '2536c1b'
SOURCE_FILE = 'kintai_touch_on_time.py'


def _show(source=SOURCE):
    try:
        p = subprocess.run(
            ['git', '-c', 'core.quotepath=false', 'show', f'{source}:{SOURCE_FILE}'],
            cwd=ROOT,
            capture_output=True,
            check=False,
        )
    except OSError:
        return None
    if p.returncode != 0:
        return None
    return p.stdout.decode('utf-8', errors='strict')


def parse_staff_source(source_text):
    """Extract [(name, employee_code, end_time, break_minutes, sort_order), ...] from Python source."""
    if not source_text:
        return []
    tree = ast.parse(source_text)
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(t, ast.Name) and t.id == 'STAFF' for t in node.targets):
            continue
        raw = ast.literal_eval(node.value)
        if not isinstance(raw, dict):
            return []
        entries = []
        for idx, (name, cfg) in enumerate(raw.items(), start=1):
            if not isinstance(name, str) or not name.strip():
                continue
            if not isinstance(cfg, (tuple, list)) or len(cfg) != 3:
                continue
            code, end_time, break_minutes = cfg
            entries.append((name.strip(), str(code), str(end_time), int(break_minutes), idx))
        return entries
    return []


def read_entries(source=SOURCE):
    text = _show(source)
    if text is None:
        return []
    try:
        return parse_staff_source(text)
    except (SyntaxError, ValueError):
        return []


def _backup(db):
    if not db.is_file():
        return ''
    folder = db.parent / 'backups'
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f'{db.stem}-before-kintai-tot-staff-{datetime.now():%Y%m%d-%H%M%S}{db.suffix}'
    src = sqlite3.connect(db)
    out = sqlite3.connect(dest)
    try:
        src.backup(out)
    finally:
        out.close()
        src.close()
    return dest.name


def migrate(write=True, db=None, entries=None, source=SOURCE):
    db = Path(db or kintai_touch_on_time.DB)
    items = list(entries) if entries is not None else read_entries(source=source)
    if not items:
        return dict(source=0, present=0, added=0, missing=0, backup='')

    have = set()
    if db.is_file():
        c = sqlite3.connect(db)
        try:
            with c:
                kintai_touch_on_time.schema(c)
                have = {r[0] for r in c.execute('SELECT name FROM kintai_tot_staff')}
        finally:
            c.close()

    todo = [item for item in items if item[0] not in have]
    result = dict(
        source=len(items),
        present=len(items) - len(todo),
        added=0,
        missing=len(todo),
        backup='',
    )
    if not todo or not db.is_file():
        return result

    if write:
        result['backup'] = _backup(db)
        c = sqlite3.connect(db)
        try:
            with c:
                kintai_touch_on_time.schema(c)
                before = c.execute('SELECT COUNT(*) FROM kintai_tot_staff').fetchone()[0]
                c.executemany(
                    'INSERT OR IGNORE INTO kintai_tot_staff'
                    '(name, employee_code, end_time, break_minutes, sort_order) '
                    'VALUES(?,?,?,?,?)',
                    todo,
                )
                after = c.execute('SELECT COUNT(*) FROM kintai_tot_staff').fetchone()[0]
        finally:
            c.close()
        result['added'] = after - before
        result['missing'] = len(todo) - result['added']
    return result


if __name__ == '__main__':
    print(migrate(write='--check' not in sys.argv))
