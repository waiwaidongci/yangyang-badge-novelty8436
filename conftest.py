import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.join(ROOT, 'backend')
for path in (BACKEND, ROOT):
    if path not in sys.path:
        sys.path.insert(0, path)

try:
    import _toplevel_aliases  # noqa: F401
except Exception:
    pass
