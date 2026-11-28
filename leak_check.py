"""Fail when real data may be committed.

1. Data file types (Excel, CSV, DB, PDF, ...) and images outside the allowed
   folders must not be tracked.
2. Optional denylist: one name per line in a file outside git
   (LEAK_DENYLIST or data/local-private/leak-denylist.txt). Tracked text files
   must not contain any of them. Matches are reported as file and term number
   only; the names themselves are never printed.

    python leak_check.py            # check tracked + staged files
    python leak_check.py --build-denylist   # names from data/stock.sqlite3 customers
"""
import os
import sqlite3
import subprocess
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DENYLIST = Path(os.environ.get('LEAK_DENYLIST') or ROOT / 'data' / 'local-private' / 'leak-denylist.txt')
DATA_TYPES = {'.xlsx', '.xlsm', '.xls', '.csv', '.tsv', '.sqlite', '.sqlite3', '.db', '.mdb', '.accdb', '.pdf', '.bak', '.zip'}
IMAGE_TYPES = {'.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.tif', '.tiff'}
ALLOWED_IMAGES = {'favicon.png', 'logo.jpg', 'mascots.png'}
ALLOWED_IMAGE_DIRS = ('uniform-samples/',)
SKIP_TEXT = {'request-web.html'}
MIN_TERM = 3


def norm(s):
    return unicodedata.normalize('NFKC', s)


def tracked():
    out = subprocess.run(['git', '-c', 'core.quotepath=false', 'ls-files', '-z', '--cached'], cwd=ROOT,
                         capture_output=True, check=True).stdout
    return [x for x in out.decode('utf-8').split('\0') if x and (ROOT / x).is_file()]


def file_problems(files):
    bad = []
    for f in files:
        ext = Path(f).suffix.lower()
        if ext in DATA_TYPES:
            bad.append((f, 'data file type'))
        elif ext in IMAGE_TYPES and f not in ALLOWED_IMAGES and not f.startswith(ALLOWED_IMAGE_DIRS):
            bad.append((f, 'image outside allowed folders'))
    return bad


def load_terms(path=DENYLIST):
    if not path.is_file():
        return []
    terms = [norm(x.strip()) for x in path.read_text(encoding='utf-8').splitlines()]
    return [t for t in terms if len(t) >= MIN_TERM and not t.startswith('#')]


def term_hits(files, terms):
    hits = []
    for f in files:
        if f in SKIP_TEXT:
            continue
        try:
            text = norm((ROOT / f).read_text(encoding='utf-8'))
        except (UnicodeDecodeError, OSError):
            continue
        for i, t in enumerate(terms, 1):
            n = text.count(t)
            if n:
                hits.append((f, i, n))
    return hits


def build_denylist(db=ROOT / 'data' / 'stock.sqlite3'):
    with sqlite3.connect(f'file:{db}?mode=ro', uri=True) as c:
        names = {norm(r[0]).strip() for r in c.execute('SELECT name FROM customers') if r[0]}
    names = sorted(n for n in names if len(n) >= MIN_TERM)
    DENYLIST.parent.mkdir(parents=True, exist_ok=True)
    DENYLIST.write_text('\n'.join(names) + '\n', encoding='utf-8')
    return len(names)


def main(argv):
    if '--build-denylist' in argv:
        print('denylist terms:', build_denylist())
        return 0
    files = tracked()
    bad = file_problems(files)
    terms = load_terms()
    hits = term_hits(files, terms)
    for f, why in bad:
        print('NG', why + ':', f)
    for f, i, n in hits:
        print('NG', f'denylist term #{i} x{n}:', f)
    print(f'files={len(files)} data_files={len(bad)} terms={len(terms)} term_hits={len(hits)}')
    return 1 if bad or hits else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
