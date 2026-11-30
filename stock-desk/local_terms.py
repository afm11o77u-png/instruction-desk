"""Uses the desk's local_terms module (customer words kept outside git).

The real module is ../local_terms.py; this file only makes it importable from
stock-desk and keeps a single shared module object.
"""
import importlib.util
import sys
from pathlib import Path

_real = Path(__file__).resolve().parent.parent / 'local_terms.py'
_spec = importlib.util.spec_from_file_location('local_terms', _real)
_module = importlib.util.module_from_spec(_spec)
sys.modules['local_terms'] = _module
_spec.loader.exec_module(_module)
