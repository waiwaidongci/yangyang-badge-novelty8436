try:
    import _toplevel_aliases as _aliases

    _aliases.install()
except Exception:
    # Import roots are configured by pytest/conftest or the container WORKDIR.
    pass
