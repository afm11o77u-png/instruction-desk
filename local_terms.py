"""Customer-specific words kept out of the code.

Customer names, store names and similar values that some screens and rules
need live in the local_terms table of data/instructions.sqlite3, never in git.
Code asks for them by key:

    import local_terms
    local_terms.get('fixed_label.f1.name')        # '' when missing
    local_terms.values('barcode.prefix.')        # non-empty values, key order

On a PC without the data (fresh or home checkout) every key is missing, so
callers must treat '' / empty lists as "not configured".

Tests call local_terms.use({...}) with dummy values.
local_terms_extract.py fills the table once from the old code in git history.
"""
import json
import os
import sqlite3
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB = Path(os.environ.get('LOCAL_TERMS_DB') or ROOT / 'data' / 'instructions.sqlite3')

_lock = threading.Lock()
_cache = None
_override = None


def initialize(c):
    c.execute('CREATE TABLE IF NOT EXISTS local_terms (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT \'\')')


def _load():
    if not DB.is_file():
        return {}
    try:
        with sqlite3.connect(f'file:{DB.as_posix()}?mode=ro', uri=True, timeout=5) as c:
            return {k: v for k, v in c.execute('SELECT key,value FROM local_terms') if isinstance(v, str)}
    except sqlite3.Error:
        return {}


def all_terms():
    global _cache
    if _override is not None:
        return _override
    with _lock:
        if _cache is None:
            _cache = _load()
        return _cache


def reload():
    global _cache
    with _lock:
        _cache = None


def use(mapping):
    """Replace the data (tests). None goes back to the database."""
    global _override
    _override = None if mapping is None else dict(mapping)


def get(key, default=''):
    v = all_terms().get(key)
    return v if v else default


def values(prefix):
    data = all_terms()
    return [data[k] for k in sorted(data, key=_natural) if k.startswith(prefix) and data[k]]


def json_value(key, default=None):
    raw = get(key)
    if not raw:
        return default
    try:
        return json.loads(raw)
    except ValueError:
        return default


def _natural(key):
    import re
    return [int(p) if p.isdigit() else p for p in re.split(r'(\d+)', key)]


def browser_script():
    """window.LOCAL_TERMS for the screens (only for signed-in users)."""
    data = json.dumps(all_terms(), ensure_ascii=True, sort_keys=True).replace('</', '<\\/')
    return 'window.LOCAL_TERMS=' + data + ';'


def save(c, mapping):
    """Write values (idempotent). Returns (added, changed, same)."""
    initialize(c)
    added = changed = same = 0
    for k, v in mapping.items():
        row = c.execute('SELECT value FROM local_terms WHERE key=?', (k,)).fetchone()
        if row is None:
            added += 1
        elif row[0] == v:
            same += 1
            continue
        else:
            changed += 1
        c.execute("INSERT OR REPLACE INTO local_terms(key,value,updated_at) VALUES(?,?,datetime('now','localtime'))", (k, v))
    reload()
    return added, changed, same
