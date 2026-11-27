import os
import sys

BACKEND = os.path.dirname(os.path.abspath(__file__))
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

try:
    import _toplevel_aliases  # noqa: F401
except Exception:
    pass
