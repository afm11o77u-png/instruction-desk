"""Real business files kept outside git.

Templates, layouts and sample images that contain real customer or business
data live under data/local-assets/ (ignored by git), mirroring the path they
used to have in the repository. migrate() copies them there once, from the
working tree or, if a pull already removed them, from git history. It only
reports counts; it never prints file contents.
"""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
LOCAL = ROOT / 'data' / 'local-assets'

# Former repository paths (files or folders) whose files now live in LOCAL.
MOVED = (
    'ishikari_2f_seed.json',
    'stock-desk/static/ishikari-2f.xlsx',
    'assets/bihin-order',
    'assets/branch-label-billing-template.xlsx',
    'fixed-label',
    'request-building.png',
    'ネーム了承の手順.pdf',
)


def path(rel):
    """Location of a moved file (it may not exist on a fresh checkout)."""
    return LOCAL / rel


def first(folder, pattern):
    """First file matching pattern in a moved folder, or None."""
    d = LOCAL / folder
    found = sorted(d.glob(pattern)) if d.is_dir() else []
    return found[0] if found else None


def _git(*args):
    p = subprocess.run(['git', '-c', 'core.quotepath=false', *args], cwd=ROOT,
                       capture_output=True, check=False)
    return p.stdout if p.returncode == 0 else None


def _history_source(spec):
    """Commit that last contained spec, or None."""
    out = _git('log', '-n1', '--format=%H', '--diff-filter=D', '--', spec)
    sha = out.decode().strip() if out else ''
    return sha + '^' if sha else None


def migrate():
    copied = present = missing = 0
    for spec in MOVED:
        src = ROOT / spec
        files = [p.relative_to(ROOT).as_posix() for p in ([src] if src.is_file() else sorted(src.rglob('*')) if src.is_dir() else []) if p.is_file()]
        rev = None
        if not files:
            rev = _history_source(spec)
            out = _git('ls-tree', '-r', '-z', '--name-only', rev, '--', spec) if rev else None
            files = [x for x in out.decode('utf-8').split('\0') if x] if out else []
        if not files:
            missing += 1
            continue
        for rel in files:
            dest = LOCAL / rel
            if dest.is_file():
                present += 1
                continue
            blob = (ROOT / rel).read_bytes() if rev is None else _git('show', f'{rev}:{rel}')
            if blob is None:
                missing += 1
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_name(dest.name + '.tmp')
            tmp.write_bytes(blob)
            tmp.replace(dest)
            copied += 1
    return dict(copied=copied, present=present, missing=missing)


if __name__ == '__main__':
    import hashlib, sys
    print(migrate())
    if '--hash' in sys.argv:
        for p in sorted(LOCAL.rglob('*')):
            if p.is_file():
                print(hashlib.sha256(p.read_bytes()).hexdigest()[:16], p.stat().st_size, p.relative_to(LOCAL).as_posix().split('/')[0])
