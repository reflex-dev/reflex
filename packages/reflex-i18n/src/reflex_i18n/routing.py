"""URL-based locale routing for :class:`~reflex_i18n.plugin.I18nPlugin`.

:class:`PathPrefixRouting` maps between a base (locale-agnostic) URL path and
its per-locale URL, so the plugin can fan pages out into concrete, prerenderable
per-locale routes and emit reciprocal ``hreflang`` links. Enable it via
``I18nPlugin(routing=PathPrefixRouting())``; omitting it (the default) keeps the
cookie-based single-URL behavior.

Paths here are browser URL paths (leading ``/``, ``"/"`` for the index), not
Reflex's normalized route keys — the plugin converts between the two.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence

from reflex_base.config import get_config


def route_path(route: str) -> str:
    """Normalize a route to a base URL path.

    Args:
        route: A route key (``"index"``, ``"pricing"``) or path (``"/pricing"``).

    Returns:
        The URL path (``"/"`` for the index, else ``"/<route>"``).
    """
    if route in ("", "/", "index"):
        return "/"
    return route if route.startswith("/") else f"/{route}"


def frontend_prefix() -> str:
    """The ``frontend_path`` as a URL path prefix.

    Returns:
        ``/<frontend_path>``, or ``""`` without one.
    """
    frontend_path = get_config().frontend_path.strip("/")
    return f"/{frontend_path}" if frontend_path else ""


def split_frontend_path(path: str) -> tuple[str, str] | None:
    """Split a URL path into the ``frontend_path`` prefix and the page path after it.

    Args:
        path: A browser URL path, e.g. a sitemap ``loc``'s.

    Returns:
        The prefix (``""`` without a ``frontend_path``) and the page path, or None
        for a path outside the ``frontend_path``.
    """
    prefix = frontend_prefix()
    if prefix and path != prefix and not path.startswith(prefix + "/"):
        return None
    return prefix, path[len(prefix) :] or "/"


def segment_locale(segment: str, locales: Sequence[str]) -> str | None:
    """The configured locale a URL path segment names, if any.

    Matched case-insensitively, as the router matches paths (``/DE/pricing``
    reaches the ``/de/pricing`` page), and returned in the configured spelling.

    Args:
        segment: A path segment, e.g. ``"de"``.
        locales: The app's configured locales.

    Returns:
        The configured locale, or None if the segment names none.
    """
    lowered = segment.lower()
    return next((locale for locale in locales if locale.lower() == lowered), None)


def split_locale(path: str, locales: Sequence[str]) -> tuple[str | None, str]:
    """Split a URL path into the locale its first segment names and the rest.

    Args:
        path: A URL path.
        locales: The app's configured locales.

    Returns:
        The configured locale of the first segment (None if it names none) and
        the path after that segment, without a leading slash.
    """
    head, _, rest = path.lstrip("/").partition("/")
    return segment_locale(head, locales), rest


@dataclasses.dataclass
class PathPrefixRouting:
    """Serve each locale under a path prefix, e.g. ``/de/pricing``.

    Args:
        default_at_root: If True (default), the default locale is served at the
            unprefixed path (``/pricing``) and only other locales are prefixed
            (``/de/pricing``). If False, every locale is prefixed.
    """

    default_at_root: bool = True

    def localize(self, path: str, locale: str, default_locale: str) -> str:
        """Prefix the path with the locale (unless it's the default at root).

        Args:
            path: The base URL path.
            locale: The target locale.
            default_locale: The app's default locale.

        Returns:
            The localized URL path.
        """
        base = path if path.startswith("/") else f"/{path}"
        if locale == default_locale and self.default_at_root:
            return base
        return f"/{locale}" if base == "/" else f"/{locale}{base}"

    def delocalize(self, path: str, locales: Sequence[str]) -> str:
        """Strip a leading ``/<locale>`` segment and any trailing slash.

        Args:
            path: A (possibly localized) URL path.
            locales: The app's configured locales.

        Returns:
            The base URL path.
        """
        locale, rest = split_locale(path, locales)
        # One leading slash ("//host" is a protocol-relative URL off the site)
        # and no trailing one, as a page's address has none.
        return "/" + (path if locale is None else rest).strip("/")

    def locale_of(self, path: str, locales: Sequence[str], default_locale: str) -> str:
        """Return the locale named by the leading path segment, else default.

        Args:
            path: A URL path.
            locales: The app's configured locales.
            default_locale: The locale to assume when the path carries none.

        Returns:
            The locale for the path.
        """
        return split_locale(path, locales)[0] or default_locale
