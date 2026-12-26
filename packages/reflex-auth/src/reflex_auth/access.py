"""Access-surface tracking for app-issued API sessions.

Both agent-facing surfaces (the ``EventHandlerAPIPlugin`` REST endpoints and the
``MCPPlugin`` tools/resources) resolve a presented bearer token to a dedicated,
server-generated Reflex session. This module records, per session client token,
*how* that session is being driven — the access surface and the scopes the
presenting token carries — so auth checks can make surface-aware decisions
(``ctx.surface`` / ``ctx.token_scopes`` on the auth contexts).

The registry is deliberately process-local and keyed by the server-generated
client token, never by anything a caller controls:

- The API dispatch site (which just validated the bearer) records the entry in
  the same process whose event queue will run the handler, so the gate always
  finds it.
- A browser session's client token is never registered here, so browser events
  resolve to the ``"browser"`` surface with ``token_scopes=None`` (full user
  authority) — and a websocket client cannot forge an API surface, because the
  registry is not populated from any client-supplied value (unlike
  ``router_data``, whose custom keys a client can inject).

Entries expire with the access token that produced them and are re-recorded on
every verified use, so a refresh that narrows the granted scopes is reflected
on the next call.
"""

from __future__ import annotations

import dataclasses
import time
from typing import Literal

__all__ = [
    "AccessSurface",
    "ApiAccessInfo",
    "clear_api_access",
    "get_api_access",
    "record_api_access",
]

# The surface a request reached the app through. ``"browser"`` is the default
# for anything not driven through an app-issued API bearer token (the normal
# websocket path); ``"event_api"`` is the EventHandlerAPIPlugin REST surface;
# ``"mcp"`` is the MCPPlugin tool/resource surface.
AccessSurface = Literal["browser", "event_api", "mcp"]


@dataclasses.dataclass(frozen=True, kw_only=True)
class ApiAccessInfo:
    """How an app-issued bearer token is driving a session right now."""

    #: The surface the bearer was presented on.
    surface: AccessSurface
    #: The scopes the bearer token carries. Empty for an anonymous session
    #: token; the consent-granted scopes for an OAuth token.
    scopes: tuple[str, ...] = ()
    #: The token's subject claim ("" for an anonymous session).
    subject: str = ""
    #: The OAuth grant id ("" for an anonymous session).
    grant_id: str = ""


# client_token -> (info, expires_at). Process-local by design (see module
# docstring); pruned opportunistically on write.
_registry: dict[str, tuple[ApiAccessInfo, float]] = {}

#: Minimum seconds between opportunistic expiry sweeps.
_SWEEP_INTERVAL = 60.0
_last_sweep = 0.0


def _sweep(now: float) -> None:
    """Drop expired entries, at most once per :data:`_SWEEP_INTERVAL`."""
    global _last_sweep
    if now - _last_sweep < _SWEEP_INTERVAL:
        return
    _last_sweep = now
    for token in [t for t, (_, exp) in _registry.items() if exp < now]:
        _registry.pop(token, None)


def record_api_access(
    client_token: str, info: ApiAccessInfo, *, expires_at: float
) -> None:
    """Record how a session is being driven, keyed by its client token.

    Called by the API dispatch sites right after the bearer token is validated
    (and before the event is enqueued), so the enforcement layer processing the
    event in this same process can resolve the surface and scopes.

    Args:
        client_token: The server-generated Reflex client token of the session.
        info: The surface / scopes the presenting bearer grants.
        expires_at: When the entry lapses — the presenting access token's own
            expiry, so the registry never outlives the credential.
    """
    now = time.time()
    _sweep(now)
    _registry[client_token] = (info, expires_at)


def get_api_access(client_token: str) -> ApiAccessInfo | None:
    """Return the recorded access info for a session, or None.

    Args:
        client_token: The session's client token.

    Returns:
        The recorded :class:`ApiAccessInfo`, or None when the session is not an
        API-driven session (e.g. a browser session) or the entry expired.
    """
    entry = _registry.get(client_token)
    if entry is None:
        return None
    info, expires_at = entry
    if expires_at < time.time():
        _registry.pop(client_token, None)
        return None
    return info


def clear_api_access(client_token: str) -> None:
    """Forget a session's access info (e.g. on revocation / session reset).

    Args:
        client_token: The session's client token.
    """
    _registry.pop(client_token, None)
