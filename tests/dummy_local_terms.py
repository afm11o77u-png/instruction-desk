"""Dummy customer words for tests (real ones live only in the local_terms table)."""
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import local_terms  # noqa: E402

DUMMY = json.loads((Path(__file__).resolve().parent / 'dummy_local_terms.json').read_text(encoding='utf-8'))
local_terms.use(DUMMY)
