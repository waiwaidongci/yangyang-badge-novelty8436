try:
    import _toplevel_aliases as _aliases
    _aliases.install()
    from src.domain import *  # noqa: F401,F403
except Exception:
    from src.domain import *  # noqa: F401,F403


def __getattr__(name):
    if name.startswith('__') and name.endswith('__'):
        raise AttributeError(name)
    from src import domain as _src_domain
    return getattr(_src_domain, name)
