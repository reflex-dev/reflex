"""Shared configuration for providers that sign in to a data platform account."""

import os
import re
from urllib.parse import urlsplit

# A DNS name (Snowflake account URLs may hold underscores), with an optional port.
_HOST = re.compile(
    r"(?P<name>[a-z0-9](?:[a-z0-9._-]*[a-z0-9])?)(?::(?P<port>[0-9]{1,5}))?"
)


def _parse_host(name: str, raw: str) -> str:
    """Reduce a configured host to ``host[:port]``, or refuse it.

    The host receives the OAuth client secret and every user's tokens, so
    anything but a bare host or an ``https`` origin is a misconfiguration to
    report, not something to guess around.

    Args:
        name: The env var the value came from, for the error.
        raw: The configured value.

    Returns:
        The lowercased ``host`` or ``host:port``.

    Raises:
        ValueError: If the value is not a host, ``host:port``, or an ``https``
            URL with no path (beyond ``/``), query, fragment or credentials.
    """
    host = raw
    if "://" in raw:
        parts = urlsplit(raw)
        if (
            parts.scheme.lower() != "https"
            or parts.path not in ("", "/")
            or parts.query
            or parts.fragment
            or "@" in parts.netloc
        ):
            host = ""
        else:
            host = parts.netloc
    elif raw.endswith("/"):
        host = raw[:-1]
    host = host.lower()
    match = _HOST.fullmatch(host)
    if match is None or (
        (port := match["port"]) is not None and not 0 < int(port) <= 65535
    ):
        msg = (
            f"{name} must be a hostname (optionally with a port) or an https:// "
            f"URL of one, with no path; got {raw!r}"
        )
        raise ValueError(msg)
    return host


def env_host(*names: str) -> str:
    """The first set host among ``names``, as ``host`` or ``host:port``.

    Accepts ``host``, ``host:port``, ``https://host`` and ``https://host/``
    alike, since both shapes are common in these platforms' own connection
    settings.

    Args:
        names: Env var names to read, in order of preference.

    Returns:
        The host, or an empty string when none of the vars is set.

    Raises:
        ValueError: If the first set var does not hold a host (see
            ``_parse_host``).
    """
    for name in names:
        if raw := os.environ.get(name, "").strip():
            return _parse_host(name, raw)
    return ""
