try:
    import _toplevel_aliases as _aliases
    _aliases.install()
    from src.services import *  # noqa: F401,F403
except Exception:
    from src.services import *  # noqa: F401,F403
