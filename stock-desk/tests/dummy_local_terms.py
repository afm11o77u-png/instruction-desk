"""Dummy customer words for tests (real ones live only in the local_terms table)."""
import json
import sys
from pathlib import Path

_STOCK = Path(__file__).resolve().parent.parent
if str(_STOCK) not in sys.path:
    sys.path.insert(0, str(_STOCK))

import local_terms  # noqa: E402

DUMMY = json.loads((_STOCK.parent / 'tests' / 'dummy_local_terms.json').read_text(encoding='utf-8'))
local_terms.use(DUMMY)
