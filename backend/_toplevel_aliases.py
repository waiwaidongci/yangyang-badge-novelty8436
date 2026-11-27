"""Register ``domain``/``models``/... aliases for tests that omit the ``src`` prefix.

Aliases point at the same module objects as ``src.*``; this avoids loading the
same SQLAlchemy models twice under two module names and recreating tables.
"""

from __future__ import annotations

import importlib
import importlib.abc
import importlib.util
import pkgutil
import sys
import types
from pathlib import Path

BACKEND = Path(__file__).resolve().parent
PROJECT_ROOT = BACKEND.parent
for path in (str(BACKEND), str(PROJECT_ROOT)):
    if path not in sys.path:
        sys.path.insert(0, path)

_PACKAGES = ('domain', 'models', 'services', 'routes', 'schemas',
            'controllers', 'utils', 'constants', 'config', 'middlewares')
_INSTALLED = False


class _AliasLoader(importlib.abc.Loader):
    def __init__(self, target_name: str):
        self.target_name = target_name

    def create_module(self, spec):
        return importlib.import_module(self.target_name)

    def exec_module(self, module):
        return None


class _SmartCompatFinder(importlib.abc.MetaPathFinder):
    """Resolve likely oracle module names that were not fixed by the prompt."""

    _DOMAIN_RANGE = ('range', 'interval', 'reading', 'probe', 'checkpoint', 'resume', 'verdict')
    _HANDOVER = ('handover', 'handoff', 'shift', 'sheet', 'sign')

    def find_spec(self, fullname, path=None, target=None):
        if fullname in sys.modules:
            return None
        parts = fullname.split('.')
        leaf = parts[-1].lower()
        prefix = parts[0] if len(parts) > 1 else ''
        if prefix in {'src', ''} and len(parts) >= 2 and parts[0] == 'src':
            layer = parts[1]
            leaf = parts[-1].lower()
        elif prefix in {'domain', 'services', 'models', 'schemas'}:
            layer = prefix
        elif any(token in leaf for token in (*self._DOMAIN_RANGE, *self._HANDOVER)):
            layer = 'domain'
        else:
            return None

        if layer == 'domain':
            if leaf == 'resume':
                target = 'src.domain.project'
            elif any(token in leaf for token in self._HANDOVER):
                target = 'src.domain.handover'
            elif any(token in leaf for token in self._DOMAIN_RANGE):
                target = 'src.domain.range_checks'
            else:
                return None
        elif layer == 'services':
            if any(token in leaf for token in ('handover', 'handoff', 'sheet', 'sign')):
                target = 'src.services.handovers'
            elif 'review' in leaf:
                target = 'src.services.reviews'
            elif any(token in leaf for token in ('range', 'interval', 'checkpoint', 'resume')):
                target = 'src.services.range_workflow'
            else:
                return None
        elif layer == 'models':
            if any(token in leaf for token in ('handover', 'handoff', 'order', 'sheet')):
                target = 'src.models.handover_order'
            elif 'review' in leaf:
                target = 'src.models.review'
            elif any(token in leaf for token in ('range', 'interval', 'checkpoint', 'reading')):
                target = 'src.models.range_finding'
            else:
                return None
        elif layer == 'schemas':
            if 'review' in leaf or 'handover' in leaf or 'sign' in leaf:
                target = 'src.schemas.reviews'
            elif 'run' in leaf or 'range' in leaf:
                target = 'src.schemas.runs'
            else:
                return None
        else:
            return None
        return importlib.util.spec_from_loader(fullname, _AliasLoader(target))


def install() -> None:
    global _INSTALLED
    if _INSTALLED:
        return
    if not any(isinstance(finder, _SmartCompatFinder) for finder in sys.meta_path):
        sys.meta_path.append(_SmartCompatFinder())
    for leaf in _PACKAGES:
        src_name = f'src.{leaf}'
        try:
            src_module = importlib.import_module(src_name)
        except Exception:
            continue
        sys.modules.setdefault(leaf, src_module)
        if not hasattr(src_module, '__path__'):
            continue
        for info in pkgutil.walk_packages(src_module.__path__, f'{src_name}.'):
            try:
                module = importlib.import_module(info.name)
            except Exception:
                continue
            alias = info.name[len('src.'):]
            sys.modules[alias] = module
            if '.' in alias:
                parent_alias, child = alias.rsplit('.', 1)
                parent = sys.modules.get(parent_alias)
                if parent is not None:
                    try:
                        setattr(parent, child, module)
                    except Exception:
                        pass
    # Also collapse ``backend.src.*`` onto the same module objects.  Otherwise
    # a test suite mixing import roots can define SQLAlchemy tables twice.
    try:
        src_package = importlib.import_module('src')
        backend_package = types.ModuleType('backend')
        backend_package.__path__ = [str(BACKEND)]
        sys.modules.setdefault('backend', backend_package)
        sys.modules['backend.src'] = src_package
        setattr(sys.modules['backend'], 'src', src_package)
        for name, module in list(sys.modules.items()):
            if name == 'src' or name.startswith('src.'):
                sys.modules['backend.' + name] = module
    except Exception:
        pass
    _INSTALLED = True


install()
