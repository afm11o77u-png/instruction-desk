"""Fill local_terms once from the old code in git history.

Phase 2 moved customer names out of the code. Their old values are still in
git history at SOURCE, so this reads each value from its old position
(file, line, column) and stores it in the local_terms table of
data/instructions.sqlite3. It prints counts only, never values.

Safe to run again: existing keys are kept as they are (no overwrite), and the
database is copied to data/backups/ before the first write. If the database
file is not there yet, nothing is written; startup tries again after the
file is created.

    python -X utf8 local_terms_extract.py           # fill missing keys
    python -X utf8 local_terms_extract.py --check   # counts only, no writes

It must run before the git history is rewritten (SOURCE must exist).
"""
import ast
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import local_terms

ROOT = Path(__file__).resolve().parent
SOURCE = '3705b332943d643369e85fa18b011ec9dccd389d'

# (key, file, start line, start column, end line, end column, kind)
# kind: py / js = a whole string literal, raw = plain text inside a literal.
MANIFEST = (
    ('bd.special.name', 'barcode_delivery.py', 23, 66, 23, 72, 'py'),
    ('desk.customers.1', 'server.py', 114, 25, 114, 35, 'py'),
    ('desk.customers.2', 'server.py', 114, 37, 114, 48, 'py'),
    ('desk.customers.3', 'server.py', 114, 50, 114, 56, 'py'),
    ('desk.customers.4', 'server.py', 114, 58, 114, 68, 'py'),
    ('fl.b1.name', 'fixed_label.js', 162, 12, 162, 23, 'js'),
    ('fl.b2.name', 'fixed_label.js', 184, 12, 184, 18, 'js'),
    ('fl.b3.name', 'fixed_label.js', 191, 12, 191, 22, 'js'),
    ('fl.b4.name', 'fixed_label.js', 198, 12, 198, 22, 'js'),
    ('fl.b5.name', 'fixed_label.js', 206, 12, 206, 18, 'js'),
    ('fl.hm1.s1', 'fixed_label.js', 220, 40, 220, 46, 'js'),
    ('fl.hm1.s2', 'fixed_label.js', 220, 48, 220, 59, 'js'),
    ('fl.hm1.s3', 'fixed_label.js', 220, 61, 220, 66, 'js'),
    ('fl.hm1.s4', 'fixed_label.js', 220, 68, 220, 73, 'js'),
    ('fl.hm1.s5', 'fixed_label.js', 220, 75, 220, 80, 'js'),
    ('fl.hm1.s6', 'fixed_label.js', 220, 82, 220, 88, 'js'),
    ('fl.hm1.s7', 'fixed_label.js', 220, 90, 220, 95, 'js'),
    ('fl.hm1.s8', 'fixed_label.js', 220, 97, 220, 103, 'js'),
    ('fl.hm1.s9', 'fixed_label.js', 220, 105, 220, 111, 'js'),
    ('fl.hm2.s1', 'fixed_label.js', 221, 40, 221, 47, 'js'),
    ('fl.hm2.s2', 'fixed_label.js', 221, 49, 221, 54, 'js'),
    ('fl.hm2.s3', 'fixed_label.js', 221, 56, 221, 61, 'js'),
    ('fl.hm2.s4', 'fixed_label.js', 221, 63, 221, 68, 'js'),
    ('fl.hm2.s5', 'fixed_label.js', 221, 70, 221, 75, 'js'),
    ('fl.hm2.s6', 'fixed_label.js', 221, 77, 221, 82, 'js'),
    ('fl.hm2.s7', 'fixed_label.js', 221, 84, 221, 90, 'js'),
    ('fl.hm3.s1', 'fixed_label.js', 222, 40, 222, 46, 'js'),
    ('fl.hm3.s2', 'fixed_label.js', 222, 48, 222, 53, 'js'),
    ('fl.hm3.s3', 'fixed_label.js', 222, 55, 222, 60, 'js'),
    ('fl.hm3.s4', 'fixed_label.js', 222, 62, 222, 67, 'js'),
    ('fl.hm3.s5', 'fixed_label.js', 222, 69, 222, 74, 'js'),
    ('fl.hm3.s6', 'fixed_label.js', 222, 76, 222, 82, 'js'),
    ('fl.hm3.s7', 'fixed_label.js', 222, 84, 222, 89, 'js'),
    ('fl.hm3.s8', 'fixed_label.js', 222, 91, 222, 96, 'js'),
    ('fl.hm3.s9', 'fixed_label.js', 222, 98, 222, 103, 'js'),
    ('fl.hm3.s10', 'fixed_label.js', 222, 105, 222, 110, 'js'),
    ('fl.hm4.s1', 'fixed_label.js', 223, 40, 223, 46, 'js'),
    ('fl.hm4.s2', 'fixed_label.js', 223, 48, 223, 53, 'js'),
    ('fl.hm4.s3', 'fixed_label.js', 223, 55, 223, 61, 'js'),
    ('fl.hm4.s4', 'fixed_label.js', 223, 63, 223, 68, 'js'),
    ('fl.hm4.s5', 'fixed_label.js', 223, 70, 223, 75, 'js'),
    ('fl.hm4.s6', 'fixed_label.js', 223, 77, 223, 82, 'js'),
    ('fl.hm4.s7', 'fixed_label.js', 223, 84, 223, 89, 'js'),
    ('fl.hm4.s8', 'fixed_label.js', 223, 91, 223, 96, 'js'),
    ('fl.hm.prefix', 'fixed_label.js', 154, 32, 154, 38, 'js'),
    ('label.notice_to', 'sheet.js', 389, 24, 389, 31, 'js'),
    ('names.k1', 'names.py', 206, 4, 206, 10, 'py'),
    ('names.k2', 'names.py', 207, 4, 207, 22, 'py'),
    ('names.k3', 'names.py', 208, 4, 208, 22, 'py'),
    ('names.k4', 'names.py', 206, 12, 206, 16, 'py'),
    ('names.k5', 'names.py', 207, 24, 207, 45, 'py'),
    ('names.k6', 'names.py', 208, 24, 208, 45, 'py'),
    ('names.k7', 'names.py', 212, 23, 212, 50, 'py'),
    ('names.k8', 'names.py', 214, 4, 214, 22, 'py'),
    ('names.k9', 'names.py', 215, 4, 215, 22, 'py'),
    ('names.k10', 'names.py', 1625, 22, 1625, 28, 'py'),
    ('names.k11', 'names.py', 2795, 23, 2795, 44, 'py'),
    ('names.k12', 'names.py', 4501, 19, 4501, 25, 'py'),
    ('names.k13', 'names.py', 4502, 22, 4502, 28, 'py'),
    ('names.k14', 'names.py', 5377, 24, 5377, 48, 'py'),
    ('names.k15', 'names.py', 5378, 27, 5378, 33, 'py'),
    ('names.k16', 'names.py', 5380, 4, 5380, 8, 'py'),
    ('names.k17', 'names.py', 5381, 4, 5381, 10, 'py'),
    ('names.k18', 'names.py', 5382, 4, 5382, 10, 'py'),
    ('names.k19', 'names.py', 5383, 4, 5383, 27, 'py'),
    ('names.k20', 'names.py', 6222, 19, 6222, 29, 'py'),
    ('names.k21', 'names.py', 6223, 24, 6223, 52, 'py'),
    ('names.k22', 'names.py', 6225, 27, 6225, 37, 'py'),
    ('names.k23', 'names.py', 6228, 23, 6228, 30, 'py'),
    ('names.k24', 'names.py', 6230, 26, 6230, 35, 'py'),
    ('names.k25', 'names.py', 6238, 22, 6238, 32, 'py'),
    ('names.k26', 'names.py', 6240, 25, 6240, 35, 'py'),
    ('names.k27', 'names.py', 6248, 24, 6248, 32, 'py'),
    ('names.k28', 'names.py', 6250, 27, 6250, 37, 'py'),
    ('names.k29', 'names.py', 8017, 29, 8017, 39, 'py'),
    ('names.k30', 'names.py', 8019, 32, 8019, 42, 'py'),
    ('names.k31', 'names.py', 8441, 42, 8441, 55, 'py'),
    ('names.k32', 'names.py', 3777, 28, 3777, 42, 'py'),
    ('names.k33', 'names.py', 3778, 23, 3778, 35, 'py'),
    ('names.k34', 'names.py', 3859, 28, 3859, 39, 'py'),
    ('names.k35', 'names.py', 3860, 23, 3860, 35, 'py'),
    ('names.k36', 'names.py', 3923, 28, 3923, 39, 'py'),
    ('names.k37', 'names.py', 3924, 23, 3924, 37, 'py'),
    ('names.k38', 'names.py', 6261, 4, 6261, 14, 'py'),
    ('names.k39', 'names.py', 3755, 15, 3755, 26, 'py'),
    ('names.k40', 'names.py', 6566, 7, 6566, 12, 'py'),
    ('names.k41', 'names.py', 6566, 24, 6566, 29, 'py'),
    ('names.paper_choice_customer', 'names.js', 4, 26, 4, 34, 'js'),
    ('site.brand.1', 'site_name_key.py', 11, 24, 11, 33, 'py'),
    ('stock.blank.1', 'stock-desk/legacy_csv_import.py', 45, 5, 45, 12, 'py'),
    ('stock.blank.2', 'stock-desk/legacy_csv_import.py', 46, 5, 46, 12, 'py'),
    ('stock.blank.3', 'stock-desk/legacy_csv_import.py', 47, 5, 47, 17, 'py'),
    ('stock.blank.4', 'stock-desk/legacy_csv_import.py', 48, 5, 48, 18, 'py'),
    ('stock.blank.5', 'stock-desk/legacy_csv_import.py', 49, 5, 49, 15, 'py'),
    ('stock.coop.part', 'stock-desk/product_ledger_import.py', 6754, 7, 6754, 12, 'py'),
    ('stock.fix.customer1', 'stock-desk/product_ledger_import.py', 9368, 62, 9368, 70, 'py'),
    ('stock.fix.customer2', 'stock-desk/product_ledger_import.py', 9472, 62, 9472, 76, 'py'),
    ('stock.price_seed.customer', 'stock-desk/stock_prices.py', 29, 19, 29, 28, 'py'),
    ('stock.scoped.customer', 'stock-desk/product_ledger_scoped_color.py', 22, 18, 22, 25, 'py'),
    ('stock.split.1', 'stock-desk/ledger_custom_rules.py', 246, 4, 246, 16, 'py'),
    ('stock.split.2', 'stock-desk/ledger_custom_rules.py', 247, 4, 247, 15, 'py'),
    ('stock.split.3', 'stock-desk/ledger_custom_rules.py', 248, 4, 248, 15, 'py'),
    ('stock.split.4', 'stock-desk/ledger_custom_rules.py', 249, 4, 249, 17, 'py'),
    ('stock.split.5', 'stock-desk/ledger_custom_rules.py', 250, 4, 250, 21, 'py'),
    ('stock.split.6', 'stock-desk/ledger_custom_rules.py', 251, 4, 251, 14, 'py'),
    ('stock.split.7', 'stock-desk/ledger_custom_rules.py', 252, 4, 252, 15, 'py'),
    ('stock.split.8', 'stock-desk/ledger_custom_rules.py', 253, 4, 253, 18, 'py'),
    ('wr.default.name', 'request-web.js', 312, 199, 312, 207, 'js'),
    ('wr.default.part', 'request-web.js', 312, 155, 312, 161, 'js'),
    ('wr.kind.example.store', 'request-web.html', 8, 2842, 8, 2845, 'raw'),
    ('wr.page.example.name', 'request-web.html', 11, 1482, 11, 1488, 'raw'),
    ('wr.page.example.store', 'request-web.html', 11, 1494, 11, 1497, 'raw'),
)


def _show(path, cache):
    if path not in cache:
        p = subprocess.run(['git', '-c', 'core.quotepath=false', 'show', f'{SOURCE}:{path}'], cwd=ROOT,
                           capture_output=True, check=False)
        cache[path] = p.stdout.decode('utf-8').split('\n') if p.returncode == 0 else None
    return cache[path]


def _decode(text, kind):
    if kind == 'py':
        value = ast.literal_eval(text)
    elif kind == 'js':
        if text[:1] not in '\'"`' or text[-1:] != text[:1] or '\\' in text or '${' in text:
            raise ValueError('unexpected literal')
        value = text[1:-1]
    else:
        if '\\' in text or "'" in text or '"' in text:
            raise ValueError('unexpected text')
        value = text
    if not isinstance(value, str) or not value.strip():
        raise ValueError('empty value')
    return value


def read_values():
    """{key: value} from SOURCE, plus the number of entries that failed."""
    cache, values, failed = {}, {}, 0
    for key, path, l0, c0, l1, c1, kind in MANIFEST:
        lines = _show(path, cache)
        try:
            if lines is None:
                raise ValueError('no source')
            if l0 == l1:
                text = lines[l0 - 1][c0:c1]
            else:
                text = '\n'.join([lines[l0 - 1][c0:]] + lines[l0:l1 - 1] + [lines[l1 - 1][:c1]])
            values[key] = _decode(text, kind)
        except (ValueError, SyntaxError, IndexError):
            failed += 1
    return values, failed


def _backup(db):
    if not db.is_file():
        return ''
    folder = db.parent / 'backups'
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f'{db.stem}-before-local-terms-{datetime.now():%Y%m%d-%H%M%S}{db.suffix}'
    with sqlite3.connect(db) as src, sqlite3.connect(dest) as out:
        src.backup(out)
    return dest.name


def migrate(write=True, db=None):
    db = Path(db or local_terms.DB)
    have = {}
    if db.is_file():
        with sqlite3.connect(db) as c:
            local_terms.initialize(c)
            have = {k: v for k, v in c.execute('SELECT key,value FROM local_terms')}
    missing = [m[0] for m in MANIFEST if not have.get(m[0])]
    result = dict(keys=len(MANIFEST), present=len(MANIFEST) - len(missing), added=0, failed=0, backup='')
    if not missing or not db.is_file():
        result['missing'] = len(missing)
        return result
    values, failed = read_values()
    result['failed'] = failed
    todo = {k: values[k] for k in missing if k in values}
    if write and todo:
        result['backup'] = _backup(db)
        with sqlite3.connect(db) as c:
            added, changed, same = local_terms.save(c, todo)
        result['added'] = added
    result['missing'] = len(missing) - result['added']
    return result


if __name__ == '__main__':
    print(migrate(write='--check' not in sys.argv))
