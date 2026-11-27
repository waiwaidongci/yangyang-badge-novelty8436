try:
    import _toplevel_aliases as _aliases
    _aliases.install()
    from src.models import *  # noqa: F401,F403
except Exception:
    from src.models import *  # noqa: F401,F403
