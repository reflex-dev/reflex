"""Public internationalization API (provided by the ``reflex-i18n`` package).

Static component content is translated with ``rx.t``; dynamic (state) content
is translated server-side with ``gettext``/``ngettext``/``pgettext`` (aliased
``_``). Configure locales with ``I18nPlugin`` in ``rx.Config(plugins=[...])``.

Requires ``reflex-i18n`` to be installed (``pip install reflex-i18n``).
"""

from typing import TYPE_CHECKING, Any

try:
    import reflex_i18n
except ImportError as e:  # pragma: no cover
    msg = (
        "The `reflex-i18n` package is required for i18n features (rx.t, "
        'rx.i18n). Install it with `pip install "reflex-i18n"`.'
    )
    raise ImportError(msg) from e

if TYPE_CHECKING:
    from reflex_i18n import *  # pyright: ignore[reportWildcardImportFromLibrary]
    from reflex_i18n import _ as _
    from reflex_i18n import date as date
    from reflex_i18n import datetime as datetime
    from reflex_i18n import locale as locale
    from reflex_i18n import time as time

__all__ = []
__all__ += reflex_i18n.__all__


def __getattr__(name: str) -> Any:
    """Resolve every name from ``reflex_i18n``, which defers some of them.

    Args:
        name: The attribute name.

    Returns:
        The attribute of ``reflex_i18n``.
    """
    return getattr(reflex_i18n, name)
