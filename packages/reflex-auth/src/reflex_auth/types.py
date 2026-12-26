"""Type definitions for the secure-by-default auth layer.

These types are the contract for the ``auth=`` argument system and the
auth-provider Protocol.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from reflex_auth.access import AccessSurface

if TYPE_CHECKING:
    import reflex as rx
    from reflex.event import EventHandler
    from reflex.vars import Var
    from reflex_auth.oidc.types import OIDCUserInfo
    from reflex_auth.user_state import AuthUserState

# A check may return a bool directly or an awaitable resolving to one
# (``async def``). A SYNC check reads the user's claims straight off
# ``ctx.auth_user_state`` (``ctx.auth_user_state.userinfo``); an ASYNC check
# ``await``s ``ctx.auth_user_state.get_state(OtherState)`` to reach any other
# state, a remote authz service (e.g. OpenFGA), or a DB.
CheckResult = bool | Awaitable[bool]


# Each surface gets a flat context (no shared base): ``@dataclass(slots=True)`` on
# a subclass of a slotted dataclass re-lists the inherited field in the child's
# ``__slots__`` on Python 3.10/3.11 (a duplicate, shadowed slot -- CPython
# gh-88105, fixed in 3.12), so ``auth_user_state`` is declared on each instead.
# ``kw_only`` matches the keyword-only construction sites and the codebase's
# ``EventContext`` convention.
#
# Every context also carries the ACCESS SURFACE the request arrived through and
# the scopes of the app-issued bearer token driving it (see
# ``reflex_auth.access``):
#
# - ``surface``: ``"browser"`` for the normal websocket path, ``"event_api"``
#   for the REST plugin, ``"mcp"`` for the MCP plugin.
# - ``token_scopes``: ``None`` for a browser session (the user's full
#   authority — no token restricts it); a tuple for an API session — the
#   consent-granted scopes of an OAuth token, or ``()`` for an anonymous
#   session token.
#
# Checks should treat ``token_scopes`` RESTRICTIVELY: require a scope to be
# present when the access is token-mediated, e.g.
# ``ctx.token_scopes is None or "orders:write" in ctx.token_scopes``. Never
# treat a scope as granting more than the underlying user could do from a
# browser.
@dataclasses.dataclass(frozen=True, kw_only=True, slots=True)
class PageAuthContext:
    """The context a page-guard check receives: ``check(ctx) -> CheckResult``."""

    auth_user_state: AuthUserState  # the current user; claims via ``.userinfo``
    surface: AccessSurface = "browser"  # pages are only reachable from a browser
    token_scopes: tuple[str, ...] | None = None  # None = not token-mediated


@dataclasses.dataclass(frozen=True, kw_only=True, slots=True)
class EventAuthContext:
    """The context an event-handler check receives: ``check(ctx) -> CheckResult``."""

    auth_user_state: AuthUserState  # the current user; claims via ``.userinfo``
    event_handler: EventHandler  # the handler being gated
    payload: dict[str, Any]  # the event payload
    surface: AccessSurface = "browser"  # how the event reached the app
    token_scopes: tuple[str, ...] | None = None  # None = not token-mediated


@dataclasses.dataclass(frozen=True, kw_only=True, slots=True)
class VarAuthContext:
    """The context a field / computed-var check receives: ``check(ctx) -> CheckResult``.

    Within one update to the client, a check is asked once and its decision is
    reused for every var it guards, unless it reads ``field_or_var``: then it is
    asked for each var. Every update asks again.
    """

    auth_user_state: AuthUserState  # the current user; claims via ``.userinfo``
    field_or_var: Var | None  # the base / computed ``Var`` (``None`` if unresolved)
    surface: AccessSurface = "browser"  # how the read reached the app
    token_scopes: tuple[str, ...] | None = None  # None = not token-mediated


# Annotate a check's ``ctx`` with this union to make ONE function usable on any
# surface; annotate it with a single member to restrict the check to that
# surface (and get exact autocomplete). ``isinstance(ctx, EventAuthContext)``
# narrows the union inside the body.
AuthContext = PageAuthContext | EventAuthContext | VarAuthContext

# Per-surface check aliases — the contract for the public ``auth=`` arguments.
# Parameter contravariance makes an ``AuthContext``-typed check assignable to
# all surfaces, while a single-member check is accepted only by its own surface.
PageAuthCheck = Callable[[PageAuthContext], CheckResult]
EventAuthCheck = Callable[[EventAuthContext], CheckResult]
FieldVarAuthCheck = Callable[[VarAuthContext], CheckResult]

# The resolved value stored as ``_auth`` on a wrapped object/instance.
#   True            -> require an authenticated user (the secure default)
#   False           -> public / allow everyone
#   <callable>      -> a check run only after authentication succeeds (typed
#                      broadly here; the per-surface aliases above type the
#                      public ``auth=`` arguments)
AuthValue = bool | Callable[..., CheckResult]

# The attribute name used to store the resolved auth value on wrapped objects.
AUTH_ATTR = "_auth"

# Sentinel for "no auth value set / not provided" — shared by decorators (as a
# function-parameter default) and enforcement (as a getattr default) so identity
# comparisons are consistent across the auth layer.
_UNSET: Any = object()


@runtime_checkable
class AuthProvider(Protocol):
    """The auth-provider Protocol.

    A provider is a ``reflex.State`` subclass (so the system can ``get_state`` the
    per-user instance) that exposes the surface below. ``OIDCAuthState`` subclasses
    satisfy this Protocol.
    """

    def redirect_to_login(self) -> Any:
        """Event that begins the login flow."""
        ...

    def redirect_to_logout(self) -> Any:
        """Event that begins the logout flow."""
        ...

    def auth_callback(self) -> Any:
        """Event that completes login (token exchange). May be a no-op."""
        ...

    async def userinfo(self) -> OIDCUserInfo | None:
        """Async accessor returning the current user's claims, or None."""
        ...

    @classmethod
    def get_login_button(cls, *children: Any) -> rx.Component:
        """Return a login-button component for this provider."""
        ...

    def _set_extra_scopes(self, scopes: list[str]) -> None:
        """Receive the plugin's ``extra_scopes`` at registration (may be a no-op)."""
        ...
