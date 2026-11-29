"""Navigation helpers for URL-based locale routing (``rx.i18n.*``)."""

from __future__ import annotations

import functools
from typing import TYPE_CHECKING, Any

from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import LiteralVar, Var, VarData

from .component import LanguageSwitcher
from .config import check_configured_locale, get_active_i18n_config
from .runtime import current_locale

if TYPE_CHECKING:
    from reflex_base.components.component import Component
    from reflex_base.vars.object import ObjectVar
    from reflex_base.vars.sequence import StringVar

    from .plugin import I18nPlugin


def _base_path(route: str) -> str:
    """Normalize a route to a base URL path.

    Args:
        route: A route key (``"index"``, ``"pricing"``) or path (``"/pricing"``).

    Returns:
        The URL path (``"/"`` for the index, else ``"/<route>"``).
    """
    if route in ("", "/", "index"):
        return "/"
    return route if route.startswith("/") else f"/{route}"


def locale_url(locale: str, route: str) -> str:
    """The URL path for a route in a given locale (for custom links).

    Like any Reflex route, the path is relative to ``frontend_path``, which
    ``rx.link`` and ``rx.redirect`` prepend.

    Args:
        locale: The target locale.
        route: The base route (``"/pricing"`` or ``"pricing"``).

    Returns:
        The localized URL path (unchanged if URL routing is off).
    """
    path = _base_path(route)
    if (plugin := _routing_plugin()) is None:
        return path
    return plugin._localize(path, locale)


def _routing_plugin() -> I18nPlugin | None:
    """The configured I18nPlugin, if it routes by URL.

    Returns:
        The plugin, or None without one or without URL routing.
    """
    from reflex_base.plugins.base import get_plugin

    from .plugin import I18nPlugin

    plugin = get_plugin(I18nPlugin)
    if plugin is None or plugin.routing is None:
        return None
    return plugin


def _frontend_prefix() -> str:
    """The ``frontend_path`` as a URL path prefix.

    Returns:
        ``/<frontend_path>``, or ``""`` without one.
    """
    from reflex_base.config import get_config

    frontend_path = get_config().frontend_path.strip("/")
    return f"/{frontend_path}" if frontend_path else ""


def path_redirects() -> dict[str, str]:
    """Redirects for a page with translated paths, e.g. for the web server.

    Each of the page's paths under a locale's prefix leads to its own path in
    that locale: with an English path ``/en/news`` for ``/neuigkeiten``,
    ``/en/neuigkeiten`` leads to ``/en/news`` and ``/news`` to
    ``/neuigkeiten``. Known once the app's routes are registered, e.g. in a
    plugin's ``post_build``.

    Returns:
        Source path -> target path, both including ``frontend_path``.
    """
    if (plugin := _routing_plugin()) is None:
        return {}
    prefix = _frontend_prefix()
    return {
        prefix + source: prefix + target
        for source, target in plugin._path_redirects().items()
    }


def page_alternates() -> dict[str, dict[str, str]]:
    """The address of every page in each locale, e.g. for the web server.

    The paths a page's ``hreflang`` links name, by the path its default locale
    serves: ``{"/neuigkeiten": {"de": "/neuigkeiten", "en": "/en/news"}}``, for
    a server that sends a visitor to the page in their language. A dynamic
    route keeps its ``[param]`` segments. Known once the app's routes are
    registered, e.g. in a plugin's ``post_build``.

    Returns:
        Default-locale path -> {locale: path}, all including ``frontend_path``;
        empty without URL routing, where a page has one address.
    """
    if (plugin := _routing_plugin()) is None:
        return {}
    prefix = _frontend_prefix()
    return {
        prefix + base_path: {locale: prefix + path for locale, path in paths.items()}
        for base_path, paths in plugin._page_alternates().items()
    }


def localized_url(route: str) -> str:
    """The URL path for a route in the locale the current page is built in.

    For links in a layout shared by every locale: on a page compiled for
    ``/de/...`` it points to the German address. Like ``gettext``, it uses the
    default locale outside a page, e.g. in a ``@rx.memo`` component.

    Args:
        route: The base route (``"/pricing"`` or ``"pricing"``).

    Returns:
        The localized URL path (unchanged if URL routing is off).
    """
    return locale_url(current_locale(), route)


@functools.cache
def _alternate_urls() -> ObjectVar[dict[str, str]]:
    """The current page's address in each locale, as a client-side var.

    Returns:
        The ``useAlternateUrls`` hook's locale to URL map.
    """
    return Var(
        _js_expr="i18nAlternateUrls",
        _var_data=VarData(
            imports={"$/utils/i18n": [ImportVar(tag="useAlternateUrls")]},
            hooks={"const i18nAlternateUrls = useAlternateUrls()": None},
        ),
    ).to(dict[str, str])


def alternate_url(locale: str | Var[str]) -> StringVar:
    """The current page's URL in a locale, for a language switcher of your own.

    With URL routing it is the page's address in that locale; without it, the
    page itself (switch with ``rx.i18n.set_locale`` there). The query string
    and fragment are kept, as in :func:`language_switcher`.

    Args:
        locale: A configured locale.

    Returns:
        The URL as a client-side var.
    """
    if get_active_i18n_config() is None:
        # Without an I18nPlugin the app has a single locale and URL.
        return LiteralVar.create("").to(str)
    if isinstance(locale, str):
        check_configured_locale(locale)
    return _alternate_urls()[locale].to(str)


def language_switcher(**props: Any) -> Component:
    """A crawlable language switcher: one ``<a>`` link per locale.

    Args:
        props: Props forwarded to the switcher's ``<nav>`` element.

    Returns:
        The language-switcher component.
    """
    return LanguageSwitcher.create(**props)
