"""Secure-by-default enforcement primitives.

This module turns a resolved ``_auth`` value into a decision:

- ``resolve_auth`` reads the stored ``_auth`` (default ``True`` for non-exempt
  surfaces).
- ``evaluate_auth`` is the *pure* decision tree (allow / redirect-to-login /
  deny-toast) against an explicit userinfo.
- ``is_exempt`` is the framework-exemption whitelist; ``default_protect_state``
  is the protection sweep; ``is_protected`` is the per-user predicate both the
  delta filter and the gate build on.
- Identity is resolved per token, never from an ambient ContextVar: the
  synchronous ``get_delta`` filter reads the ``AuthUserState`` from the state's
  OWN tree (``_auth_user_for_state``, keyed on the token it is filtering), and the
  async gate / ``is_protected`` / ``AuthUserState.current`` load it via the per-event
  ``EventContext`` (``_event_auth_user``). So a delta recomputed for another token
  (the shared-state fan-out) is never authorized with the triggering user's
  identity. A tree that does not hold its ``AuthUserState`` (a background
  event's, under redis) has its ``auth=True`` values decided by guards that
  read the identity stored for that token (``_guarded_by_stored_identity``).
- ``get_auth_providers`` holds the active provider list (default
  ``[GenericOIDCAuthState]``), consumed by ``AuthUserState`` and ``AuthPlugin``.
  The active plugin is bound via ``bind_auth_plugin`` at wiring time.

- ``AuthMiddleware`` is the per-event gate (resolve userinfo once, apply
  ``evaluate_auth`` for the handler's ``_auth``, block with redirect/toast).
- ``filter_protected_delta`` + ``install_delta_filter`` drop protected fields/vars
  from the delta for unauthorized callers.
"""

from __future__ import annotations

import asyncio
import contextlib
import copy
import enum
import functools
import inspect
import itertools
import logging
import sys
from contextvars import ContextVar
from types import CodeType
from typing import TYPE_CHECKING, Any, TypeVar
from urllib.parse import quote, urlparse

from reflex_base.constants.state import FIELD_MARKER
from reflex_base.state.delta import _DROP_FROM_DELTA
from reflex_base.utils.types import Unset
from starlette.responses import RedirectResponse
from starlette.types import ASGIApp, Receive, Scope, Send

import reflex as rx
import reflex.state
from reflex.event import Event
from reflex.middleware.middleware import Middleware
from reflex.state import StateUpdate
from reflex_auth._fields import get_backend_var_names
from reflex_auth.access import get_api_access
from reflex_auth.audit import AuditAction, AuditOutcome, emit_audit
from reflex_auth.consts import DENY_MESSAGE, FORBIDDEN_ENDPOINT, LOGIN_ENDPOINT
from reflex_auth.types import (
    _UNSET,
    AUTH_ATTR,
    AuthValue,
    EventAuthContext,
    PageAuthContext,
    VarAuthContext,
)

if TYPE_CHECKING:
    from collections.abc import Generator, Iterator

    from reflex.state import BaseState, Delta
    from reflex_auth.access import AccessSurface
    from reflex_auth.audit import AuditHook
    from reflex_auth.oidc.state import OIDCAuthState
    from reflex_auth.oidc.types import OIDCUserInfo
    from reflex_auth.user_state import AuthUserState

__all__ = [
    "DENY_MESSAGE",
    "AuthMiddleware",
    "AuthOutcome",
    "LogoutCSRFMiddleware",
    "bind_auth_plugin",
    "default_protect_state",
    "evaluate_auth",
    "evaluate_auth_async",
    "filter_protected_delta",
    "get_audit_hook",
    "get_auth_providers",
    "get_default_auth",
    "get_forbidden_endpoint",
    "get_login_endpoint",
    "install_delta_filter",
    "is_exempt",
    "is_protected",
    "login_url_for",
    "record_callable_auth",
    "record_field_auth",
    "redeliver_protected",
    "reset_app_state",
    "resolve_auth",
    "resolve_userinfo",
]

logger = logging.getLogger(__name__)


_S = TypeVar("_S", bound="rx.State")


async def _event_auth_user() -> AuthUserState:
    """Load the current event's ``AuthUserState`` via the ``EventContext``.

    The framework scopes an ``EventContext`` per event (and ``app.modify_state``
    rebinds it to the token under modification), so its token + state manager
    resolve the ``AuthUserState`` for the event's own client -- never an identity
    copied in from another token's event (the shared-state fan-out). The async
    gate, ``is_protected``, and ``AuthUserState.current()`` resolve identity
    here; the synchronous delta filter instead reads the tree directly
    (``_auth_user_for_state``).

    Returns:
        The ``AuthUserState`` for the current event's token.

    Raises:
        LookupError: If called outside an event (no ``EventContext`` is set).
    """
    from reflex_base.event.context import EventContext

    return await _stored_auth_user(EventContext.get().token)


async def _stored_auth_user(token: str) -> AuthUserState:
    """Read the ``AuthUserState`` stored for ``token``, in a tree of its own.

    Args:
        token: The client token whose identity to read.

    Returns:
        The ``AuthUserState`` stored for ``token``.

    Raises:
        LookupError: If called outside an event (no ``EventContext`` is set).
    """
    from reflex_auth.user_state import AuthUserState

    return await _stored_state(token, AuthUserState)


async def _stored_state(token: str, state_cls: type[_S]) -> _S:
    """Read the ``state_cls`` stored for ``token``, in a tree of its own.

    Nothing is attached to a tree the caller holds: with redis the state
    manager builds the tree it returns from what is stored. A read, then:
    what is written through it is not delivered.

    Args:
        token: The client token whose state to read.
        state_cls: The state class to read.

    Returns:
        The ``state_cls`` stored for ``token``.

    Raises:
        LookupError: If called outside an event (no ``EventContext`` is set).
    """
    from reflex_base.event.context import EventContext

    from reflex.istate.manager.token import BaseStateToken

    root = await EventContext.get().state_manager.get_state(
        BaseStateToken(ident=token, cls=state_cls)
    )
    return await root.get_state(state_cls)


# Recorded field/var protection: each non-exempt state class -> {var name:
# resolved auth}. Populated by the protection sweep (``default_protect_state``)
# and read by the gate, delta filter, logout reset, and redeliver.
_PROTECTION: dict[type, dict[str, AuthValue]] = {}

# Per state class, the recorded var names whose auth is a plain bool, keyed as
# they appear in a delta (``name + FIELD_MARKER``): ``(public, protected)``.
# Rebuilt whenever a class's protection entry changes, so the delta filter
# settles those keys with set arithmetic instead of a per-key lookup chain.
_DELTA_KEYS: dict[type, tuple[frozenset[str], frozenset[str]]] = {}


def _index_delta_keys(state_cls: type, overrides: dict[str, AuthValue]) -> None:
    """Rebuild the bool-auth key index for ``state_cls`` from its protection entry.

    Args:
        state_cls: The state class whose entry changed.
        overrides: The class's protection entry.
    """
    _DELTA_KEYS[state_cls] = (
        frozenset(n + FIELD_MARKER for n, a in overrides.items() if a is False),
        frozenset(n + FIELD_MARKER for n, a in overrides.items() if a is True),
    )


# Explicit reflex_auth.field overrides, recorded at class creation via the tagged
# Field's ``__set_name__`` (the metaclass rebuilds Fields, dropping attributes,
# so the override cannot ride on the Field itself).
_EXPLICIT_FIELD_AUTH: dict[type, dict[str, AuthValue]] = {}


def record_field_auth(owner: type, name: str, auth: AuthValue) -> None:
    """Record an explicit ``reflex_auth.field`` auth override for a state field.

    Args:
        owner: The state class the field is defined on.
        name: The field name.
        auth: The explicit auth value from ``reflex_auth.field(auth=...)``.
    """
    _EXPLICIT_FIELD_AUTH.setdefault(owner, {})[name] = auth


def _explicit_field_auth(state_cls: type, name: str) -> AuthValue:
    """Look up an explicit field override through the class MRO.

    Args:
        state_cls: The state class owning the field (possibly inherited).
        name: The field name.

    Returns:
        The recorded override, or the configured secure default (``True`` unless
        the ``AuthPlugin`` set a different ``auth=`` default).
    """
    for klass in state_cls.__mro__:
        overrides = _EXPLICIT_FIELD_AUTH.get(klass)
        if overrides is not None and name in overrides:
            return overrides[name]
    return get_default_auth()


# Computed-var-getter / event-handler auth keyed by the function's code object.
# The wrapper tags the function's __dict__, but the State metaclass copies mixin
# getters/handlers via FunctionType (``BaseState._copy_fn``), dropping that tag;
# the copy shares the original's code object, so this is the fallback the copy
# resolves through.
# TODO: this belongs in reflex — if ``BaseState._copy_fn`` copied the source
# function's ``__dict__`` onto the copy (it already copies select markers), the
# ``_auth`` tag would survive and this whole code-keyed registry + the
# ``record_callable_auth`` call in decorators could be removed.
_CALLABLE_AUTH: dict[CodeType, AuthValue] = {}


def record_callable_auth(code: CodeType, auth: AuthValue) -> None:
    """Record a getter/handler's resolved auth keyed by its code object.

    Called by the ``reflex_auth.var`` / ``reflex_auth.event`` wrappers so the tag survives the
    metaclass copying a mixin getter/handler (which drops the function ``__dict__``
    tag but shares the code object).

    Args:
        code: The ``__code__`` of the decorated getter/handler function.
        auth: The resolved auth value the wrapper recorded.
    """
    _CALLABLE_AUTH[code] = auth


def _auth_on_callable(fn: Any) -> AuthValue:
    """Read the auth recorded for a getter/handler function.

    Prefers the tag the wrapper set on the function, then the code-keyed
    fallback for a metaclass-copied mixin getter/handler.

    Args:
        fn: The getter or handler function to read.

    Returns:
        The recorded auth value, or ``_UNSET`` if none was recorded.
    """
    auth = getattr(fn, AUTH_ATTR, _UNSET)
    if auth is not _UNSET:
        return auth
    code = getattr(fn, "__code__", None)
    if code is not None:
        recorded = _CALLABLE_AUTH.get(code)
        if recorded is not None:
            return recorded
    return _UNSET


# The active ``AuthPlugin`` instance. ``Any`` avoids a circular import with
# ``reflex_auth.plugin``. Bound once at wiring time via
# ``bind_auth_plugin``; ``None`` before any plugin is registered (safe defaults
# apply). Callers must not replace this reference after the sweep has run.
_active_plugin: Any | None = None


def bind_auth_plugin(plugin: Any) -> None:
    """Bind the active ``AuthPlugin`` without importing its type.

    The sole binding point: replaces the four individual ``set_*`` functions
    that previously maintained separate globals for ``auth``, ``login_endpoint``,
    ``forbidden_endpoint``, and ``auth_providers``. Called by
    ``AuthPlugin._wire_runtime()`` and ``register_route()`` before the
    protection sweep runs.

    Rebinding with the *same* plugin instance is always safe (``_wire_runtime``
    is idempotent and called from both ``pre_compile`` and ``post_compile``).
    Rebinding with a *different* plugin after the sweep has run is rejected:
    ``default_protect_state`` snapshots ``get_default_auth()`` into
    ``_PROTECTION`` at sweep time, so replacing the plugin afterwards would
    leave field/var protection inconsistent with what ``get_default_auth()``
    then returns.

    Args:
        plugin: The ``AuthPlugin`` instance to register as the active plugin.

    Raises:
        RuntimeError: If called with a different plugin after the protection
            sweep has run (``_PROTECTION`` is populated).
    """
    global _active_plugin
    if _PROTECTION and _active_plugin is not None and plugin is not _active_plugin:
        msg = (
            "Cannot replace the active AuthPlugin after the protection sweep: "
            "default_protect_state() has already snapshotted get_default_auth() "
            "into _PROTECTION. Replacing the plugin would leave field/var "
            "protection inconsistent with the new plugin default. "
            "Only one AuthPlugin may be active per process."
        )
        raise RuntimeError(msg)
    _active_plugin = plugin


def get_default_auth() -> AuthValue:
    """Return the configured secure-by-default auth value (defaults to ``True``).

    Returns:
        The active plugin's ``auth``, or ``True`` when no plugin is bound.
    """
    return _active_plugin.auth if _active_plugin is not None else True


def get_login_endpoint() -> str:
    """Return the configured login endpoint (defaults to ``/login``).

    Returns:
        The active plugin's ``login_endpoint``, or ``LOGIN_ENDPOINT`` when unbound.
    """
    return (
        _active_plugin.login_endpoint if _active_plugin is not None else LOGIN_ENDPOINT
    )


def get_audit_hook() -> AuditHook | None:
    """Return the configured audit hook, or ``None`` when auditing is disabled.

    Resolved through the bound plugin (like ``get_login_endpoint``); the
    plugin's ``audit_hook`` property resolves an import-path string lazily on
    first access.

    Returns:
        The active plugin's audit hook, or ``None`` when no plugin is bound or
        no ``audit=`` was configured.
    """
    return _active_plugin.audit_hook if _active_plugin is not None else None


def get_forbidden_endpoint() -> str:
    """Return the configured forbidden endpoint (defaults to ``/forbidden``).

    Returns:
        The active plugin's ``forbidden_endpoint``, or ``FORBIDDEN_ENDPOINT`` when unbound.
    """
    return (
        _active_plugin.forbidden_endpoint
        if _active_plugin is not None
        else FORBIDDEN_ENDPOINT
    )


def login_url_for(current_url: str) -> str:
    """Build the login redirect URL, preserving the page the visitor is on.

    The current page is passed as a ``redirect_to`` query parameter so the
    post-login flow returns there. When the current URL has no usable absolute
    path, or is already the login endpoint (avoiding the login loop), the bare
    login endpoint is returned.

    Args:
        current_url: The URL the visitor is currently on.

    Returns:
        The login endpoint, with ``redirect_to`` when a destination is known.
    """
    login = get_login_endpoint()
    parsed = urlparse(current_url)
    if not parsed.path.startswith("/") or parsed.path.rstrip("/") == login.rstrip("/"):
        return login
    dest = parsed.path + (f"?{parsed.query}" if parsed.query else "")
    return f"{login}?redirect_to={quote(dest, safe='')}"


def _default_providers() -> list[type[OIDCAuthState]]:
    """Return the default provider list (``[GenericOIDCAuthState]``).

    Single home for the default, shared with ``AuthPlugin.auth_providers``.

    Returns:
        A fresh list holding the generic provider class.
    """
    from reflex_auth.oidc.state import GenericOIDCAuthState

    return [GenericOIDCAuthState]


def get_auth_providers() -> list[type[OIDCAuthState]]:
    """Return the active auth providers, defaulting to ``[GenericOIDCAuthState]``.

    Returns:
        The active plugin's ``auth_providers``, or ``[GenericOIDCAuthState]``
        when no plugin is bound. Callers must not mutate the returned list.
    """
    if _active_plugin is None:
        return _default_providers()
    return _active_plugin.auth_providers


# A check receives a single context object — a ``VarAuthContext`` for a field/var
# and an ``EventAuthContext`` for an event — and is invoked as ``check(ctx)``. It
# may return a bool directly (sync) or an awaitable (``async def``). A sync check
# reads claims straight off ``ctx.auth_user_state`` (``.userinfo``); an async
# check ``await``s ``ctx.auth_user_state.get_state(...)`` for other states / a DB /
# a remote authz service. Whether a check ran sync or async is decided by its
# RESULT (``isawaitable``), never by inspecting the function — so a callable
# object with an ``async def __call__`` is handled correctly. ``_run_check``
# awaits an awaitable result (the async-gate / delta-guard site); the sync delta
# path runs a sync check inline and defers only an awaitable result to the guard.


async def _run_check(result: Any) -> bool:
    """Coerce a (possibly awaitable) check result to a bool, awaiting if needed.

    Args:
        result: The value returned by calling an auth check.

    Returns:
        The boolean authorization decision.
    """
    if inspect.isawaitable(result):
        result = await result
    return bool(result)


class AuthOutcome(enum.Enum):
    """The outcome of an auth check for a surface (event handler / page)."""

    ALLOW = "allow"
    # Authentication failure -> redirect to the login endpoint.
    REDIRECT_TO_LOGIN = "redirect_to_login"
    # Authorization failure (a False check). The event gate maps this to an
    # "Action not allowed" toast; the page guard maps it to the forbidden route.
    DENY_TOAST = "deny_toast"


# How each ``AuthOutcome`` is materialized for the audit hook — what the user
# experienced. The deny row is per-surface (the event gate shows the "Action
# not allowed" toast, the page guard redirects), so ``page_guard`` overrides
# just that row; every other row is shared, and adding an ``AuthOutcome``
# member here covers both surfaces at once. Consumers look up with ``.get``:
# a member missing from this mapping degrades to an unaudited (but logged)
# decision, never a broken gate/guard.
_AUDIT_OUTCOME = {
    AuthOutcome.ALLOW: AuditOutcome.ALLOWED,
    AuthOutcome.REDIRECT_TO_LOGIN: AuditOutcome.REDIRECTED_TO_LOGIN,
    AuthOutcome.DENY_TOAST: AuditOutcome.DENIED_TOAST,
}


def resolve_auth(obj: Any) -> AuthValue:
    """Read the resolved ``_auth`` stored on a wrapped object/instance.

    Args:
        obj: A wrapped field / var / event handler / page (or a raw one).

    Returns:
        The resolved ``AuthValue`` (``True`` / ``False`` / a check callable),
        defaulting to the configured secure default (``get_default_auth``, ``True``
        unless the ``AuthPlugin`` set a different ``auth=``) when never set.
    """
    auth = getattr(obj, AUTH_ATTR, _UNSET)
    if auth is not _UNSET:
        return auth
    # The metaclass rebuilds wrappers and drops non-field attributes, so the tag
    # survives only on the underlying callable: ``.fn`` for an event handler,
    # ``._fget`` for a computed var (the direct tag reflex_auth.var sets is for non-state
    # use, where it isn't rebuilt). A mixin getter/handler is copied, dropping
    # even the callable's tag, so ``_auth_on_callable`` also reads the code-keyed
    # fallback.
    for attr in ("fn", "_fget"):
        callable_ = getattr(obj, attr, None)
        if callable_ is not None:
            auth = _auth_on_callable(callable_)
            if auth is not _UNSET:
                return auth
    return get_default_auth()


def _auth_noncallable_outcome(
    auth: AuthValue, userinfo: OIDCUserInfo | None
) -> AuthOutcome | None:
    """Decide the outcome for the non-callable branches shared by both gates.

    The branches that don't run a check — ``False`` (public), no user (authn
    failure, before any check), and ``True`` (any authenticated user). Returning
    ``None`` means "a callable check decides", keeping the sync and async gates
    from drifting.

    Args:
        auth: The resolved auth value.
        userinfo: The current user's claims, or ``None``.

    Returns:
        The settled ``AuthOutcome``, or ``None`` when ``auth`` is a check to run.
    """
    if auth is False:
        return AuthOutcome.ALLOW
    if userinfo is None:
        return AuthOutcome.REDIRECT_TO_LOGIN
    if auth is True:
        return AuthOutcome.ALLOW
    return None


def evaluate_auth(auth: AuthValue, userinfo: OIDCUserInfo | None) -> AuthOutcome:
    """Pure SYNC decision tree for a NON-callable ``auth=`` value.

    Rules:
        - ``auth is False`` -> ALLOW.
        - no authenticated user -> REDIRECT_TO_LOGIN (authn failure, before any
          check runs).
        - authenticated and ``auth is True`` -> ALLOW.
        - a CHECK (callable) -> DENY_TOAST: a check is run only in an async
          context (``evaluate_auth_async``); this sync entry cannot await it, so
          it fails closed rather than ``bool()``-coercing a possible coroutine.
        - anything else (a malformed ``_auth``) -> DENY_TOAST (fail closed).

    Args:
        auth: The resolved auth value.
        userinfo: The current user's claims, or None when unauthenticated.

    Returns:
        The ``AuthOutcome`` to apply.
    """
    settled = _auth_noncallable_outcome(auth, userinfo)
    if settled is not None:
        return settled
    if callable(auth):
        logger.error(
            f"Auth check {auth!r} reached the sync evaluate_auth; denying. "
            "Run checks through evaluate_auth_async.",
        )
        return AuthOutcome.DENY_TOAST
    # Malformed _auth (neither bool nor callable): fail closed.
    return AuthOutcome.DENY_TOAST


def _access_for_token(
    client_token: str,
) -> tuple[AccessSurface, tuple[str, ...] | None]:
    """Resolve the access surface + token scopes for a session's client token.

    Looks the token up in the API-access registry populated by the REST/MCP
    dispatch sites right after bearer validation. A token that was never
    registered (every browser session) resolves to the ``"browser"`` surface
    with ``token_scopes=None`` — full user authority, no token mediating it.

    Args:
        client_token: The session's client token ("" resolves to browser).

    Returns:
        The ``(surface, token_scopes)`` pair for the auth contexts.
    """
    access = get_api_access(client_token) if client_token else None
    if access is None:
        return "browser", None
    return access.surface, access.scopes


def _event_client_token(event: Event) -> str:
    """Return the client token of the session an event is being processed for.

    Prefers the ``EventContext`` (set by the event processor around every
    dispatch — authoritative and never client-supplied); falls back to the
    event's own ``router_data`` client token, which is stamped server-side on
    both the websocket path and the API dispatch paths.

    Args:
        event: The event being gated.

    Returns:
        The session's client token, or "" when unresolvable.
    """
    from reflex_base.event.context import EventContext

    try:
        return EventContext.get().token
    except LookupError:
        from reflex.constants import RouteVar

        return str((event.router_data or {}).get(RouteVar.CLIENT_TOKEN, ""))


def _access_for_state(
    state: BaseState,
) -> tuple[AccessSurface, tuple[str, ...] | None]:
    """Resolve the access surface + token scopes for a state instance's session.

    The state's client token is read from its ``router`` var — populated by
    the event processor from the event's ``router_data`` (which the API
    dispatch sites always stamp with the server-generated session token) and
    persisted with the state, so it survives the Redis round-trip. Any failure
    resolves to the browser surface (the registry lookup then misses, which is
    the correct default for non-API sessions).

    Args:
        state: Any state instance in the session's tree.

    Returns:
        The ``(surface, token_scopes)`` pair for the auth contexts.
    """
    try:
        client_token = state.router.session.client_token
    except Exception:
        client_token = ""
    return _access_for_token(client_token)


async def evaluate_auth_async(
    auth: AuthValue,
    userinfo: OIDCUserInfo | None,
    *,
    handler: Any = None,
    auth_user: AuthUserState | None = None,
    payload: dict | None = None,
    surface: AccessSurface = "browser",
    token_scopes: tuple[str, ...] | None = None,
) -> AuthOutcome:
    """Async decision tree for an event-handler ``auth=`` value.

    The non-callable branches match ``evaluate_auth``. A callable check is invoked
    as ``check(ctx)`` with an ``EventAuthContext`` and awaited when it returns an
    awaitable (so the same path serves sync and ``async def`` checks, including a
    callable object with an ``async def __call__``). A sync check reads the user's
    claims off ``ctx.auth_user_state`` directly; an async check ``await``s
    ``ctx.auth_user_state.get_state(...)`` for other states / a remote authz
    service / a DB. A callable check with no resolvable ``auth_user`` fails closed
    WITHOUT running (so a permissive check cannot open the gate). Raising / falsey
    / a raising ``__bool__`` all fail closed to DENY_TOAST.

    Args:
        auth: The resolved auth value.
        userinfo: The current user's claims, or ``None`` when unauthenticated.
        handler: The event handler (placed on the ``EventAuthContext``).
        auth_user: The resolved ``AuthUserState`` (placed on the context); a
            callable check is denied without running when this is ``None``.
        payload: The event payload (placed on the ``EventAuthContext``).
        surface: The access surface the request arrived through (placed on the
            context so checks can distinguish browser vs API traffic).
        token_scopes: The scopes of the app-issued bearer token mediating the
            access, or ``None`` when no token is involved (browser).

    Returns:
        The ``AuthOutcome`` to apply.
    """
    settled = _auth_noncallable_outcome(auth, userinfo)
    if settled is not None:
        return settled
    if callable(auth):
        if auth_user is None:
            # userinfo resolved but the AuthUserState could not be loaded (e.g. a
            # lazy redis substate): fail closed WITHOUT running the check, so a
            # permissive check that ignores the user can never open the gate.
            # Mirrors the field/var path (``_run_inline_field_check``).
            return AuthOutcome.DENY_TOAST
        ctx = (
            PageAuthContext(
                auth_user_state=auth_user,
                surface=surface,
                token_scopes=token_scopes,
            )
            if handler is None
            else EventAuthContext(
                auth_user_state=auth_user,
                event_handler=handler,
                payload=payload or {},
                surface=surface,
                token_scopes=token_scopes,
            )
        )
        # ERROR so a broken check reaches the backend console even when the app
        # never configures logging (Python only auto-emits WARNING+).
        try:
            allow = await _run_check(auth(ctx))
        except Exception:
            logger.exception(
                f"Auth check {auth!r} for {handler!r} raised; denying the event."
            )
            return AuthOutcome.DENY_TOAST
        return AuthOutcome.ALLOW if allow else AuthOutcome.DENY_TOAST
    # Malformed _auth (neither bool nor callable): fail closed.
    return AuthOutcome.DENY_TOAST


def recorded_provider_first(
    providers: list[type[OIDCAuthState]], recorded_provider: str
) -> list[type[OIDCAuthState]]:
    """Order providers so that the current user's own is asked first.

    Several can hold a live session on one client token. Asking the recorded one
    first keeps the user until that session ends, wherever it is in the list.

    Args:
        providers: The active providers, in configured order.
        recorded_provider: The ``__provider__`` recorded on ``AuthUserState``.

    Returns:
        The same providers, the recorded one first.
    """
    return sorted(providers, key=lambda p: p.__provider__ != recorded_provider)


async def resolve_userinfo(state: BaseState) -> OIDCUserInfo | None:
    """Resolve the active provider's userinfo once for the current event.

    Iterates the active providers, the recorded identity's own first and the
    rest in order, ``get_state``-ing each off ``state``
    and returning the first valid ``userinfo`` (the provider's own ``userinfo``
    var is cached, so repeat lookups this event hit no network). On success it
    syncs the freshly resolved claims into this token's ``AuthUserState`` (see
    ``_sync_auth_user``) so the synchronous delta filter / page-guard redelivery
    read them this event. Fail-closed: any lookup error is swallowed and treated
    as no user — and claims a dead session left behind on the tree's
    ``AuthUserState`` are cleared (``_clear_stale_auth_user``) so the filter
    cannot keep authorizing with them. The expiry is audited only when the
    *recorded* identity's provider resolved without raising: that provider
    raising (transient backend/IdP failure) is indeterminate — the session may
    recover next request — and must not fabricate a ``session_expired``
    record. An unrelated provider raising is not decisive and must not
    suppress (and thus permanently lose, since the claims are cleared) the
    recorded session's expiry record.

    An identity that replaces a different one on this token is only accepted once
    the previous user's app state is reset (``_adopt_identity``), and not while
    the recorded identity's own provider is the one that raised.

    The ``AuthUserState`` is loaded into the tree first, so that a failed
    resolution clears the claims the token has stored, not only a copy the
    tree happened to hold: with redis an event's tree holds only the states its
    handler needs, and claims left stored would authorize a later delta that
    reads them (``_guarded_by_stored_identity``). For the same reason a failure
    to load it raises rather than answering ``None``.

    Args:
        state: The root state for the current token (used for ``get_state``).

    Returns:
        The matched provider's ``userinfo``, or ``None`` when there is none, the
        recorded identity's provider raised, or the previous user's state could
        not be reset.

    Raises:
        Exception: Whatever loading the ``AuthUserState`` raised.
    """
    from reflex_auth.user_state import AuthUserState

    auth_user = _auth_user_for_state(state)
    if auth_user is None:
        auth_user = await state.get_state(AuthUserState)
    recorded_provider = auth_user._provider_name
    indeterminate = False
    from reflex_auth.mock import resolve_mock_identity

    # In configured order: a mock cookie that names no provider means the first.
    providers = get_auth_providers()
    # Ahead of every provider's real session and its cached ``userinfo`` var,
    # so a mock identity's expiry and the prod refusal hold on every event.
    try:
        mock = await resolve_mock_identity(state, providers)
    except Exception:
        logger.warning("Could not read the mock sign-in cookie.", exc_info=True)
        mock = None
    if mock is not None:
        userinfo, provider = mock
        return await _adopt_identity(state, userinfo, provider)
    for provider in recorded_provider_first(providers, recorded_provider):
        try:
            provider_state = await state.get_state(provider)
            userinfo = await provider_state.userinfo
        except Exception:
            indeterminate = indeterminate or provider.__provider__ == recorded_provider
            continue
        # The recorded user's own provider failing to answer does not make another
        # live session the user: adopting that one would reset their state.
        if userinfo and not indeterminate:
            return await _adopt_identity(state, userinfo, provider)
    cleared = _clear_stale_auth_user(state)
    if cleared is not None and not indeterminate:
        # The cookies died out-of-band (expiry, cleared by the user) and the
        # persisted claims were just dropped: the one place this expiry becomes
        # observable, so audit it here with the pre-clear snapshot.
        await emit_audit(
            state,
            AuditAction.SESSION_EXPIRED,
            AuditOutcome.SUCCESS,
            userinfo=cleared,
            reason="stale_cookies",
        )
    return None


async def _adopt_identity(
    state: BaseState, userinfo: OIDCUserInfo, provider: type[OIDCAuthState]
) -> OIDCUserInfo | None:
    """Make a resolved identity the token's current one, if it is safe to.

    Args:
        state: The root state for the current token.
        userinfo: The resolved identity's claims.
        provider: The provider that resolved them.

    Returns:
        ``userinfo``, or ``None`` when a previous user's state could not be
        reset: the event then runs with no user, and the next one tries again.
    """
    try:
        await _reset_on_identity_change(state, userinfo, provider)
    except Exception:
        logger.exception(
            "Could not reset the previous user's state; treating the new user as "
            "signed out."
        )
        return None
    await _sync_auth_user(state, userinfo, provider)
    return userinfo


async def _reset_on_identity_change(
    state: BaseState, userinfo: OIDCUserInfo, provider: type[OIDCAuthState]
) -> None:
    """Reset the app state a previous identity left when another replaces it.

    A logout resets it too, but a new identity does not always follow one that
    succeeded: the logout's reset can fail, the cookies can expire or be
    cleared, another tab can sign in as someone else, and a mock cookie can be
    swapped. Compared against ``_last_subject`` rather than the claims, which an
    expired identity has already had cleared; a successful logout clears it, so
    the state is not reset twice.

    Args:
        state: Any state instance off the current event's state tree.
        userinfo: The new identity's claims.
        provider: The provider it signs in through.

    Raises:
        Exception: The ``AuthUserState`` could not be loaded or a state could
            not be reset.
    """
    from reflex_auth.user_state import AuthUserState, _subject_of

    auth_user = await state.get_state(AuthUserState)
    previous = auth_user._last_subject
    if not previous or (
        previous == _subject_of(userinfo)
        and auth_user._provider_name == provider.__provider__
    ):
        return
    # First, so that a reset that raises leaves nobody authorized. The recorded
    # subject stays until it succeeds, which makes the next event try again.
    auth_user._userinfo = {}
    await reset_app_state(state)
    auth_user.reset()


async def _sync_auth_user(
    state: BaseState, userinfo: OIDCUserInfo, provider: type[OIDCAuthState]
) -> None:
    """Load the token's ``AuthUserState`` and refresh its claims when stale.

    Called by ``resolve_userinfo`` once a user is confirmed. Loading it puts the
    substate in the tree cache so the synchronous delta filter
    (``_auth_user_for_state``) and ``redeliver_protected`` find it without an
    ``await`` (and, in redis, so it is fetched for this event at all). Writing the
    freshly resolved claims when they differ keeps the tree authoritative within
    this event: right after an eviction/restart -- when ``_userinfo`` was wiped but
    the provider's tokens are still valid -- the user is recognized immediately
    rather than treated as anonymous for the one event until the enqueued
    ``sync_auth_user_state`` re-populates it. Fail-closed: a load failure is logged
    and the checked vars then withhold (the filter reads no identity).

    Args:
        state: The root state for the current token (used for ``get_state``).
        userinfo: The provider's freshly resolved claims for this event.
        provider: The provider class that resolved them.
    """
    from reflex_auth.user_state import AuthUserState

    try:
        auth_user = await state.get_state(AuthUserState)
    except Exception:
        logger.exception("Could not load AuthUserState; withholding checked vars.")
        return
    # Only write when stale (the eviction/restart case) so the steady state adds
    # no per-event backend-var churn.
    if auth_user._userinfo != userinfo:
        auth_user._set_user(userinfo, provider.__provider__)


def _auth_user_for_state(state: BaseState) -> AuthUserState | None:
    """Resolve the ``AuthUserState`` for the token that owns ``state``.

    The synchronous identity source for delta filtering: it reads the
    ``AuthUserState`` from ``state``'s OWN tree (already loaded for this token,
    its claims persisted in the ``_userinfo`` backend var since login), keyed on
    the token the delta belongs to. So a delta recomputed for one client is never
    filtered with another client's identity -- the cross-session leak an ambient
    ContextVar is prone to when the shared-state fan-out recomputes another
    token's delta inside the triggering user's context. Returns ``None`` when the
    substate is not loaded (e.g. a not-yet-fetched redis substate) -- fail closed.

    Args:
        state: Any state instance off the tree whose delta is being filtered.

    Returns:
        The token's ``AuthUserState``, or ``None``.
    """
    from reflex_auth.user_state import AuthUserState

    try:
        return state._get_state_from_cache(AuthUserState)
    except ValueError:
        return None  # substate not loaded (e.g. lazy redis) -> fail closed


def _clear_stale_auth_user(state: BaseState) -> OIDCUserInfo | None:
    """Drop persisted claims when no provider could resolve a user.

    Token cookies can die without any event running ``_reset_session`` (expiry,
    the user clearing cookies) — the stale-identity case ``do_logout``
    documents. The persisted ``AuthUserState._userinfo`` then survives, and the
    synchronous delta filter (``_auth_user_for_state``) would keep authorizing
    protected values with the dead identity — worst at hydrate, whose full-dict
    emission carries every protected var. Clears the claims only: app state is
    preserved (a transient resolve failure must not destroy data) and
    ``_provider_name`` is kept so ``do_logout``'s stale-identity cleanup still
    runs a full reset. A later successful resolve re-writes the claims
    (``_sync_auth_user`` -> ``_set_user``, which also flags redelivery), so a
    spuriously cleared identity heals itself. Reads the tree cache only:
    ``resolve_userinfo`` loads the ``AuthUserState`` before calling it, so the
    stored claims are the ones cleared.

    Args:
        state: Any state instance off the current event's state tree.

    Returns:
        The claims that were cleared (so the caller can audit the expiry with
        the pre-clear identity), or ``None`` when nothing was recorded.
    """
    auth_user = _auth_user_for_state(state)
    if auth_user is not None and auth_user._userinfo:
        cleared = auth_user._userinfo
        auth_user._userinfo = {}
        return cleared
    return None


def _userinfo_of(auth_user: AuthUserState | None) -> OIDCUserInfo | None:
    """Project a resolved ``AuthUserState`` to its claims, or ``None``.

    Args:
        auth_user: The resolved user, or ``None`` when anonymous/unresolved.

    Returns:
        The user's claims, or ``None`` when anonymous/unresolved.
    """
    return (auth_user.userinfo or None) if auth_user is not None else None


def _userinfo_for_state(state: BaseState) -> OIDCUserInfo | None:
    """The userinfo for the token that owns ``state``, read from its own tree.

    The synchronous identity used by delta filtering and ``redeliver_protected``:
    the claims of the token's ``AuthUserState`` (``_auth_user_for_state``), or
    ``None`` when anonymous / the substate is not loaded.

    Args:
        state: Any state instance off the tree being filtered/redelivered.

    Returns:
        The token's claims, or ``None``.
    """
    return _userinfo_of(_auth_user_for_state(state))


# Memo for ``is_exempt`` — the answer is immutable per class.
_EXEMPT: dict[type, bool] = {}


def is_exempt(state_cls: type[BaseState]) -> bool:
    """Whether a state class is exempt from field/var protection and gating.

    Exempt: states defined in ``reflex`` / ``reflex_auth``, and any
    ``OIDCAuthState`` subclass (the providers, even user-defined).

    The provider module is looked up in ``sys.modules`` instead of being
    imported: importing ``reflex_auth.oidc.state`` DEFINES framework
    states (``IsIframedState``, ``GenericOIDCAuthState``), and this predicate is
    reached from ``post_compile`` (``MCPPlugin`` / ``EventHandlerAPIPlugin``
    snapshot the handler registry there) -- i.e. after the frontend's state list
    was already baked by ``App._compile()``. Creating states at that point makes
    the backend hydrate deltas the frontend has no dispatcher for. When the
    module is not loaded no ``OIDCAuthState`` subclass can exist yet, so the
    check is vacuous and the module-prefix test below decides. With an
    ``AuthPlugin`` configured the module IS loaded before compilation (its
    ``register_route`` / ``pre_compile`` hooks), so user-defined providers are
    still matched.

    Args:
        state_cls: The state class to check.

    Returns:
        True if the class is framework-controlled and must not be patched.
    """
    cached = _EXEMPT.get(state_cls)
    if cached is not None:
        return cached
    oidc_state = sys.modules.get("reflex_auth.oidc.state")

    if oidc_state is not None and issubclass(state_cls, oidc_state.OIDCAuthState):
        exempt = True
    else:
        module = getattr(state_cls, "__module__", "") or ""
        # States defined inside a function live in ``reflex.istate.dynamic`` even
        # when they are user app states, so that module is NOT framework.
        exempt = not module.startswith("reflex.istate.dynamic") and module.partition(
            "."
        )[0] in ("reflex", "reflex_auth")
    _EXEMPT[state_cls] = exempt
    return exempt


async def redeliver_protected(state: BaseState) -> None:
    """Mark protected fields/vars dirty so this event's delta re-delivers them.

    The hydrate event runs before the client storage sync, so its full-dict
    emission withholds protected values even for a logged-in user (the token
    cookies — and so the user — are unknown that early). Once an event resolves
    an authenticated user (the page guard), marking the protected names dirty
    makes the end-of-event delta carry them, with ``get_delta`` filtering
    against the now-resolved userinfo.

    Args:
        state: Any state instance off the current event's state tree.
    """
    userinfo = _userinfo_for_state(state)
    for state_cls, overrides in _PROTECTION.items():
        names = [
            name
            for name, auth in overrides.items()
            # Withheld at hydrate (protected) and now possibly deliverable for this
            # user: ``True``-protected vars (NO) and callable-checked vars (DEFER),
            # whose actual allow/deny the redelivered get_delta runs (a sync check
            # inline, an async one via the guard). Skip public vars (never
            # withheld). Over-marking a check that ends up denying is harmless —
            # the get_delta filter drops it again.
            if auth is not False
            and _withhold_decision(state_cls, overrides, name, userinfo)[0]
            is not _Withhold.YES
        ]
        if not names:
            continue
        try:
            substate = await state.get_state(state_cls)
        except Exception:
            continue  # fail closed: an unloadable state just stays withheld
        substate.dirty_vars.update(names)
        substate._mark_dirty()


async def reset_app_state(state: BaseState) -> None:
    """Reset only the authed surface of each non-exempt state (called on logout).

    A user's session data must not survive into the next user logging in on the
    same client token, but state the developer opted public via
    ``reflex_auth.field(auth=False)`` / ``reflex_auth.var(auth=False)`` is not part of the
    authenticated session and is preserved. Per non-exempt state this resets the
    protected (``auth`` is not ``False``) base vars and drops the protected
    computed-var caches, and always resets server-only backend vars (they never
    reach the client and have no ``auth=False`` opt-out).

    Exempt framework/provider states are skipped — their tokens are cleared
    separately by ``_reset_auth``. The protection map holds exactly the
    non-exempt states (the sweep registers every tree node), so resetting each
    entry in place covers the whole app without recursion.

    Args:
        state: Any state instance off the current event's state tree.

    Raises:
        Exception: A state failed to load or reset, after the remaining states
            have also been attempted.
    """
    first_reset_error: Exception | None = None
    for state_cls, overrides in _PROTECTION.items():
        try:
            substate = await state.get_state(state_cls)
        except Exception as exc:
            # Its stored values survive, so this is a failed reset like any other.
            logger.exception(
                "Failed to load protected state %s for reset", state_cls.get_full_name()
            )
            if first_reset_error is None:
                first_reset_error = exc
            continue
        try:
            _reset_protected(substate, overrides)
        except Exception as exc:
            logger.exception(
                "Failed to reset protected state %s", state_cls.get_full_name()
            )
            if first_reset_error is None:
                first_reset_error = exc
    # Finish clearing other states, but do not silently report a successful reset.
    if first_reset_error is not None:
        raise first_reset_error


def _field_default(field: Any) -> Any:
    """Materialize a field's declared default for assignment to a state instance.

    Args:
        field: The field whose default to resolve.

    Returns:
        The factory-called default, or a deep copy of the static default.
    """
    if field.default_factory is not None:
        return field.default_factory()
    return copy.deepcopy(field.default)


def _reset_protected(substate: BaseState, overrides: dict[str, AuthValue]) -> None:
    """Reset one state's protected base vars + backend vars to their defaults.

    Args:
        substate: The state instance to reset in place.
        overrides: The recorded protection entry for the state's class.
    """
    state_cls = type(substate)
    fields = state_cls.get_fields()
    # Protected base vars revert to their declared defaults; public (auth=False)
    # fields survive the logout.
    for name in state_cls.base_vars:
        if _auth_for(state_cls, overrides, name) is False:
            continue
        setattr(substate, name, _field_default(fields[name]))
    # Backend vars never reach the client and have no auth=False opt-out, so
    # always clear them. Inherited ones are reset on the state that owns them.
    for name in get_backend_var_names(state_cls, own_only=True):
        setattr(substate, name, _field_default(fields[name]))
    # Drop every protected cached computed var: setting a base var only
    # invalidates computed vars through the dependency graph, so a cached one with
    # no tracked dependency on a reset var keeps a stale value that would leak to
    # the next user on this client token. Then, for the ones that HAVE an anonymous
    # placeholder, also mark them dirty so this client's post-logout delta
    # re-delivers them and the filter swaps in the placeholder -- blanking the
    # authed value rather than leaving it rendered until a rehydrate. A protected
    # computed var WITHOUT a placeholder (no ``initial_value``) is dropped by the
    # filter regardless, so forcing it into the delta would only recompute the
    # getter to discard the result -- wasted work, and a getter that cannot run
    # against the reset state would needlessly break the logout delta; it is left
    # to recompute lazily on next access. Public (auth=False) caches are untouched.
    dirtied_computed = False
    for name, cvar in state_cls.computed_vars.items():
        if _auth_for(state_cls, overrides, name) is False:
            continue
        cvar.mark_dirty(instance=substate)
        if _anon_placeholder(state_cls, name) is not _NO_PLACEHOLDER:
            substate.dirty_vars.add(name)
            dirtied_computed = True
    # A substate whose only resets are computed vars (no base/backend vars set
    # above) was never marked dirty via ``setattr``; propagate so its delta is
    # included. ``_mark_dirty`` is a no-op for propagation on a standalone inst.
    if dirtied_computed:
        substate._mark_dirty()


def default_protect_state(state_cls: type[BaseState]) -> None:
    """Assign the configured default ``_auth`` to every plain field/var on a state.

    Run by ``AuthPlugin.pre_compile`` over the app's states. The default is
    ``get_default_auth()`` (``True`` unless the ``AuthPlugin`` set a different
    ``auth=``). Fields/vars whose ``_auth`` was explicitly set by a ``reflex_auth.*``
    wrapper keep that value; exempt (framework) states are skipped entirely.

    Args:
        state_cls: The state class to default-protect.
    """
    if is_exempt(state_cls):
        return
    overrides = _PROTECTION.setdefault(state_cls, {})
    base_vars = getattr(state_cls, "base_vars", {})
    computed_vars = getattr(state_cls, "computed_vars", {})
    # Base fields default to protected; an reflex_auth.field override was recorded at
    # class creation via the tagged Field's __set_name__.
    for name in base_vars:
        overrides.setdefault(name, _explicit_field_auth(state_cls, name))
    # Computed vars: honour an explicit reflex_auth.var override recorded on the getter
    # (or, for a metaclass-copied mixin getter, the code-keyed fallback).
    for name, computed in computed_vars.items():
        if name in overrides:
            continue
        getter = getattr(computed, "_fget", None)
        explicit = _auth_on_callable(getter) if getter is not None else _UNSET
        overrides[name] = explicit if explicit is not _UNSET else get_default_auth()
    _index_delta_keys(state_cls, overrides)


class _Withhold(enum.Enum):
    """Per-var delta classification for a resolved userinfo.

    ``NO`` deliver, ``YES`` drop, ``DEFER`` a callable check to run: the caller
    runs it and, if it is sync, decides inline; an async check's awaitable is
    handed to the delta guard (or, where no guard can be awaited, withheld).
    """

    NO = "no"
    YES = "yes"
    DEFER = "defer"


async def is_protected(
    state_cls: type[BaseState], var_name: str, userinfo: OIDCUserInfo | None
) -> bool:
    """Whether a field/var is withheld from a given user.

    Mechanism-agnostic predicate used by the gate and external callers. With
    ``_auth = True`` a var is withheld iff ``userinfo`` is ``None``; with a check
    it is withheld iff the check returns falsey -- run against the event's
    ``AuthUserState`` (loaded via the ``EventContext``), and always withheld for an
    anonymous caller. A sync check resolves inline; an async check is awaited (this
    predicate is itself async). Called outside an event, or when the user cannot be
    loaded, a check fails closed (protected). Exempt states are never protected.

    Args:
        state_cls: The state class owning the var.
        var_name: The base field or computed var name.
        userinfo: The current user's claims, or ``None``.

    Returns:
        True if the var must be withheld from this user.
    """
    # Exempt states are never swept, so absence from the map covers them.
    overrides = _PROTECTION.get(state_cls)
    if overrides is None:
        return False  # not swept -> nothing recorded to protect
    decision, auth = _withhold_decision(state_cls, overrides, var_name, userinfo)
    if decision is not _Withhold.DEFER:
        return decision is _Withhold.YES
    # A callable check + an authenticated user: run it against the event's
    # AuthUserState. Outside an event (no EventContext) or when the user cannot be
    # loaded, it cannot run -> fail closed.
    try:
        auth_user = await _event_auth_user()
    except LookupError:
        return True  # called outside an event -> no user to check against
    except Exception:
        logger.exception("Could not load AuthUserState for is_protected; withholding.")
        return True
    result = _run_inline_field_check(auth, state_cls, var_name, auth_user)
    if result is _Withhold.NO:
        return False
    if result is _Withhold.YES:
        return True
    # An async check's awaitable: await it now (this predicate is async); a falsey
    # or raising result fails closed (protected).
    try:
        return not await _run_check(result)
    except Exception:
        logger.exception(f"Auth check {auth!r} raised; withholding.")
        return True


def _auth_for(
    state_cls: type[BaseState], overrides: dict[str, AuthValue], var_name: str
) -> AuthValue:
    """Resolve a var's recorded auth value, falling back through the MRO.

    Args:
        state_cls: The state class owning the var.
        overrides: The recorded protection entry for ``state_cls``.
        var_name: The base field or computed var name.

    Returns:
        The recorded auth value, or the inherited/explicit override through the
        MRO (defaulting to ``True``, the secure default).
    """
    auth = overrides.get(var_name)
    if auth is None:
        # Not swept on this class (e.g. an inherited field) -> the explicit
        # override through the MRO, or the secure default. Memoize so the MRO
        # walk happens once per (class, var).
        auth = _explicit_field_auth(state_cls, var_name)
        overrides[var_name] = auth
        _index_delta_keys(state_cls, overrides)
    return auth


def _field_or_var(state_cls: type[BaseState], var_name: str) -> Any:
    """Return the ``Var`` a field/var check receives as its first argument.

    Args:
        state_cls: The state class owning the var.
        var_name: The base field or computed var name.

    Returns:
        The base ``Var`` for the name, the computed ``Var``, or ``None`` if the
        name is neither (a check rarely needs it, so this stays best-effort).
    """
    field_or_var = state_cls.base_vars.get(var_name)
    if field_or_var is None:
        field_or_var = state_cls.computed_vars.get(var_name)
    return field_or_var


# Sentinel for a withheld var that has no resolvable anonymous placeholder (a
# computed var without an ``initial_value``): such a var is dropped from the
# delta outright (the prior behavior) instead of replaced with a placeholder.
_NO_PLACEHOLDER: Any = object()


def _anon_placeholder(state_cls: type[BaseState], var_name: str) -> Any:
    """The anonymous (logged-out) placeholder value for a withheld var.

    A computed var uses its declared ``initial_value``; a base field uses its
    declared default (factory-resolved and deep-copied). Both are the exact
    value baked into the frontend bundle at compile time, so emitting one on a
    withhold resets the client to the placeholder rather than dropping the key
    and leaving a stale authenticated value rendered (e.g. after logout, the
    previously authed value otherwise stays on screen until a rehydrate).

    Args:
        state_cls: The state class owning the var.
        var_name: The base field or computed var name.

    Returns:
        The placeholder value, or ``_NO_PLACEHOLDER`` when none is available (a
        computed var without an ``initial_value``).
    """
    computed = state_cls.computed_vars.get(var_name)
    if computed is not None:
        initial = computed._initial_value
        if not isinstance(initial, Unset):
            return initial
        return _NO_PLACEHOLDER
    field = state_cls.get_fields().get(var_name)
    if field is None:
        return _NO_PLACEHOLDER
    return _field_default(field)


class _TrackedVarAuthContext(VarAuthContext):
    """A ``VarAuthContext`` that reports a read of ``field_or_var``.

    Anything that reads it counts, ``repr`` and ``dataclasses.replace``
    included: a read that did not matter only costs the reuse.
    """

    __slots__ = ("_on_var_read",)

    def __getattribute__(self, name: str) -> Any:
        """Report a read of ``field_or_var``, then read as usual.

        Args:
            name: The attribute to read.

        Returns:
            The attribute's value.
        """
        if name == "field_or_var":
            try:
                on_var_read = super().__getattribute__("_on_var_read")
            except AttributeError:
                pass  # a copy the check made, which read the original to do it
            else:
                on_var_read()
        return super().__getattribute__(name)


class _SharedCheck:
    """One run of an async check, awaited by every guard of one delta that needs it.

    The check was called with the context of one var, its owner. The run starts
    with the first guard that waits for it, inside ``_resolve_delta``. Its
    decision holds for the other vars only if it never read
    ``ctx.field_or_var``, so the first read sends them off to run the check for
    themselves rather than have them wait for the owner's run to end.

    A cancelled guard cancels the run: guards are cancelled with the delta they
    belong to, and no other delta awaits this run.
    """

    def __init__(self, auth: Any, owner: tuple[type[BaseState], str]) -> None:
        """Prepare to share a run of ``auth``.

        Args:
            auth: The check.
            owner: The state class and name of the var the check is called with.
        """
        self.owner = owner
        self.var_read = False
        #: What the check returned, set once it was called.
        self.result: Any = None
        self._auth = auth
        self._run: asyncio.Future[bool] | None = None
        #: The decision for every var, or ``None`` when each needs its own.
        self._shared: asyncio.Future[bool | None] | None = None

    def on_var_read(self) -> None:
        """Note that the decision is about the owner only."""
        if self.var_read:
            return
        self.var_read = True
        if self._shared is not None:
            # The check may be reading its context from a worker thread.
            self._shared.get_loop().call_soon_threadsafe(self._settle, None)

    def _settle(self, decision: bool | None) -> None:
        """Answer the guards waiting on the shared decision, once.

        Args:
            decision: The decision, or ``None`` when each var needs its own.
        """
        if self._shared is not None and not self._shared.done():
            self._shared.set_result(decision)

    async def _settled(self) -> bool:
        """Run the check to its end, failing closed and logging once.

        Returns:
            The decision for the owner.
        """
        try:
            allow = await _run_check(self.result)
        except Exception:
            logger.exception(f"Auth check {self._auth!r} raised; withholding.")
            allow = False
        self._settle(None if self.var_read else allow)
        return allow

    def _run_ended(self, _run: asyncio.Future[bool]) -> None:
        """Release the guards still waiting when a run ended without a decision."""
        if self._shared is not None:
            self._shared.cancel()  # a no-op once there is a decision

    async def decide(
        self, state_cls: type[BaseState], var_name: str, auth_user: Any
    ) -> bool:
        """The decision for one var.

        Args:
            state_cls: The state class owning the var.
            var_name: The var's name.
            auth_user: The ``AuthUserState`` the check runs against.

        Returns:
            Whether the var is delivered.
        """
        if self._run is None or self._shared is None:
            self._shared = asyncio.get_running_loop().create_future()
            self._run = asyncio.ensure_future(self._settled())
            self._run.add_done_callback(self._run_ended)
        if self.owner == (state_cls, var_name):
            return await self._run
        try:
            allow = await self._shared
        except asyncio.CancelledError:
            self._run.cancel()
            raise
        if allow is not None:
            return allow
        own = _run_inline_field_check(self._auth, state_cls, var_name, auth_user)
        if isinstance(own, _Withhold):
            return own is _Withhold.NO
        try:
            return await _run_check(own)
        except Exception:
            # Logged here, where the check is known: the guard only holds
            # this coroutine, and would name that instead.
            logger.exception(f"Auth check {self._auth!r} raised; withholding.")
            return False


class _DeltaChecks:
    """The decisions of callable checks made while one delta is built.

    Building a delta is synchronous, so no handler and no other delta runs
    between the first decision and the last. ``closed`` once it is built: a
    task started meanwhile inherits the context variable, and must not read
    decisions out of it later.
    """

    __slots__ = ("_decisions", "closed")

    def __init__(self) -> None:
        """Start with no decisions."""
        self.closed = False
        #: By ``(id(auth_user), id(check))``, with both objects: holding them
        #: keeps their ids from being reused by another user's state, when code
        #: run by the build makes and frees trees of its own.
        self._decisions: dict[
            tuple[int, int], tuple[Any, Any, _Withhold | _SharedCheck]
        ] = {}

    def get(self, auth_user: Any, auth: Any) -> _Withhold | _SharedCheck | None:
        """Look up the decision made for a user.

        Args:
            auth_user: The resolved ``AuthUserState``.
            auth: The check.

        Returns:
            A settled ``_Withhold``, an async ``_SharedCheck``, or ``None`` when
            the check was not decided for this user yet.
        """
        made = self._decisions.get((id(auth_user), id(auth)))
        return None if made is None else made[2]

    def add(
        self, auth_user: Any, auth: Any, decision: _Withhold | _SharedCheck
    ) -> None:
        """Keep a decision for the rest of the delta.

        Args:
            auth_user: The resolved ``AuthUserState``.
            auth: The check.
            decision: What it decided, or the run that will.
        """
        self._decisions[id(auth_user), id(auth)] = (auth_user, auth, decision)

    def close(self) -> None:
        """End the reuse, and let go of the states held."""
        self.closed = True
        self._decisions.clear()


_delta_checks: ContextVar[_DeltaChecks | None] = ContextVar(
    "_delta_checks", default=None
)


@contextlib.contextmanager
def _building_delta() -> Iterator[_DeltaChecks]:
    """Share check decisions for the block, joining the delta already being built.

    Nested states are built inside their parents, so the outermost call is the
    whole delta.

    Yields:
        The decisions of the delta being built.
    """
    current = _delta_checks.get()
    if current is not None and not current.closed:
        yield current
        return
    checks = _DeltaChecks()
    reset_token = _delta_checks.set(checks)
    try:
        yield checks
    finally:
        checks.close()
        _delta_checks.reset(reset_token)


def _run_inline_field_check(
    auth: Any,
    state_cls: type[BaseState],
    var_name: str,
    auth_user: Any,
    checks: _DeltaChecks | None = None,
    share_async: bool = False,
) -> Any:
    """Run a callable field/var check inline against the resolved ``AuthUserState``.

    The single check-running path shared by ``is_protected`` and
    ``filter_protected_delta``, called only for the ``DEFER`` case (``auth`` a
    callable). Invokes the check as ``check(ctx)`` with a ``VarAuthContext`` and
    returns a settled ``_Withhold`` for a sync result — ``NO`` (truthy -> deliver) or
    ``YES`` (falsey / raised / unboolable / no resolvable user -> withhold) — or,
    for an ``async`` check (incl. a callable object with ``async def __call__``),
    the awaitable unchanged so the caller defers it to the delta guard or closes
    it where it cannot be awaited. A raising check or a raising ``__bool__`` fails
    closed to ``YES`` and logs the traceback (ERROR so it surfaces without app
    logging).

    Args:
        auth: The resolved callable auth check.
        state_cls: The state class owning the var.
        var_name: The base field or computed var name.
        auth_user: The resolved ``AuthUserState``, or ``None`` (fail closed).
        checks: The decisions of the delta being built, to reuse and add to. A
            decision that read ``ctx.field_or_var`` is not added.
        share_async: Whether to return an async check as a ``_SharedCheck``, for
            a caller that awaits it.

    Returns:
        ``_Withhold.NO`` / ``_Withhold.YES`` for a sync decision, or the check's
        awaitable (or a ``_SharedCheck``) for an async check.
    """
    if auth_user is None:
        return _Withhold.YES  # a callable check with no resolvable user -> fail closed
    if checks is not None and (made := checks.get(auth_user, auth)) is not None:
        return made
    surface, token_scopes = _access_for_state(auth_user)
    ctx = _TrackedVarAuthContext(
        auth_user_state=auth_user,
        field_or_var=_field_or_var(state_cls, var_name),
        surface=surface,
        token_scopes=token_scopes,
    )
    shared = _SharedCheck(auth, (state_cls, var_name))
    object.__setattr__(ctx, "_on_var_read", shared.on_var_read)
    try:
        result = auth(ctx)
        if inspect.isawaitable(result):
            if checks is None or not share_async or shared.var_read:
                return result
            shared.result = result
            checks.add(auth_user, auth, shared)
            return shared
        settled = _Withhold.NO if result else _Withhold.YES
    except Exception:
        logger.exception(f"Auth check {auth!r} raised; withholding.")
        settled = _Withhold.YES
    if checks is not None and not shared.var_read:
        checks.add(auth_user, auth, settled)
    return settled


def _withhold_decision(
    state_cls: type[BaseState],
    overrides: dict[str, AuthValue],
    var_name: str,
    userinfo: OIDCUserInfo | None,
) -> tuple[_Withhold, AuthValue]:
    """Classify a var as delivered, withheld, or a callable check to run.

    This only classifies; it does not run the check. With ``auth`` a callable and
    an authenticated user it returns ``DEFER`` — the caller (``is_protected`` /
    ``filter_protected_delta``) then runs the check via ``_run_inline_field_check``,
    deciding inline if it is sync and handing an async check's awaitable to the
    delta guard. The bool / anonymous branches are decided here directly (a check
    never runs for an anonymous caller). The resolved ``auth`` is returned
    alongside so a ``DEFER`` caller reuses it instead of re-resolving the MRO.

    Args:
        state_cls: The state class owning the var.
        overrides: The recorded protection entry for ``state_cls``.
        var_name: The base field or computed var name.
        userinfo: The current user's claims, or ``None``.

    Returns:
        The ``_Withhold`` decision paired with the resolved ``auth`` value.
    """
    auth = _auth_for(state_cls, overrides, var_name)
    if auth is False:
        return _Withhold.NO, auth
    if auth is True:
        return (_Withhold.YES if userinfo is None else _Withhold.NO), auth
    if userinfo is None:
        return _Withhold.YES, auth  # a check never runs for an anonymous caller
    # A callable check: run inline if sync, deferred to the delta guard if async.
    return _Withhold.DEFER, auth


async def _delivered(original_value: Any) -> Any:
    """The value a delta guard delivers: awaited first if it is a coroutine.

    Args:
        original_value: The delta value, possibly an async computed var's coroutine.

    Returns:
        The resolved value.
    """
    return (
        await original_value if inspect.iscoroutine(original_value) else original_value
    )


def _withheld(original_value: Any, placeholder: Any) -> Any:
    """The value a delta guard resolves to in place of a withheld one.

    Closes ``original_value`` if it is an unawaited coroutine, so discarding it
    raises no warning.

    Args:
        original_value: The delta value being withheld.
        placeholder: Its anonymous placeholder, or ``_NO_PLACEHOLDER``.

    Returns:
        ``placeholder``, or ``_DROP_FROM_DELTA`` when there is none.
    """
    if inspect.iscoroutine(original_value):
        original_value.close()
    return placeholder if placeholder is not _NO_PLACEHOLDER else _DROP_FROM_DELTA


class _StoredIdentity:
    """The ``AuthUserState`` stored for a state's token, read once on demand.

    For a tree that does not hold it: with redis, the one a background event's
    ``async with self`` reloads holds only the states its handler needs. Every
    guard of one ``filter_protected_delta`` call awaits the same read, which
    starts with the first of them, inside ``_resolve_delta``. The read attaches
    nothing to the tree being filtered, so a guard that outlives a cancelled
    delta cannot change it. A read that fails is logged and answers ``None``,
    which withholds.
    """

    def __init__(self, state: BaseState) -> None:
        """Bind the read to the token ``state`` belongs to.

        Args:
            state: The state whose delta is being filtered.
        """
        self._state = state
        self._read: asyncio.Future[AuthUserState | None] | None = None

    def __await__(self) -> Generator[Any, None, AuthUserState | None]:
        """Start the read if no guard has yet, then wait for it.

        Returns:
            The shared read's iterator, which yields the stored identity.
        """
        if self._read is None:
            self._read = asyncio.ensure_future(self._fetch())
        return self._read.__await__()

    async def _fetch(self) -> AuthUserState | None:
        """Read the stored identity, failing closed.

        Returns:
            The stored ``AuthUserState``, or ``None`` when the read raised.
        """
        try:
            return await _stored_auth_user(self._state.router.session.client_token)
        except Exception:
            logger.exception("Could not read the stored AuthUserState; withholding.")
            return None


async def _guarded_by_stored_identity(
    identity: _StoredIdentity, original_value: Any, placeholder: Any
) -> Any:
    """Deliver a sign-in-protected delta value if the token's stored identity has a user.

    Runs in ``_resolve_delta`` for an ``auth=True`` value whose tree did not
    hold the ``AuthUserState``. A guard cancelled while it waits closes the
    value it held, so an async computed var's coroutine is not left unawaited.

    Args:
        identity: The stored-identity read shared by the call's guards.
        original_value: The delta value to deliver if allowed (maybe a coroutine).
        placeholder: The anonymous placeholder to deliver on denial, or
            ``_NO_PLACEHOLDER`` to prune the key instead.

    Returns:
        The original (resolved) value when a user is signed in, else
        ``placeholder`` (when available) or ``_DROP_FROM_DELTA``.
    """
    try:
        auth_user = await identity
    except BaseException:
        _withheld(original_value, placeholder)
        raise
    if _userinfo_of(auth_user) is None:
        return _withheld(original_value, placeholder)
    return await _delivered(original_value)


async def _guarded_value(
    allowed: Any, original_value: Any, placeholder: Any = _NO_PLACEHOLDER
) -> Any:
    """Resolve an async field/var check as a delta-value coroutine.

    Runs in ``_resolve_delta``: awaits the check's decision, then returns the
    original value — awaited first if it is itself a coroutine, e.g. an async
    computed var — when the check passes, or the anonymous ``placeholder``
    (when one is available) / ``_DROP_FROM_DELTA`` (when not) when it fails /
    raises. Returning the placeholder blanks out a stale authed value on the
    client instead of leaving it rendered. A guard cancelled while it waits
    closes the value it held, as ``_guarded_by_stored_identity`` does.

    Args:
        allowed: The check's decision for this var: the awaitable the check
            returned, or ``_SharedCheck.decide``.
        original_value: The delta value to deliver if allowed (maybe a coroutine).
        placeholder: The anonymous placeholder to deliver on denial, or
            ``_NO_PLACEHOLDER`` to prune the key instead.

    Returns:
        The original (resolved) value when allowed, else ``placeholder`` (when
        available) or ``_DROP_FROM_DELTA``.
    """
    try:
        allow = await _run_check(allowed)
    except Exception:
        # ERROR so a broken check reaches the backend console even when the app
        # never configures logging (Python only auto-emits WARNING+).
        logger.exception(f"Auth check {allowed!r} raised; withholding.")
        allow = False
    except BaseException:
        _withheld(original_value, placeholder)
        raise
    if not allow:
        return _withheld(original_value, placeholder)
    return await _delivered(original_value)


def filter_protected_delta(
    state: BaseState, delta: Delta, *, defer_to_guard: bool = False
) -> Delta:
    """Withhold protected base fields/vars from a delta, running checks per kind.

    Resolves the identity from ``state``'s OWN tree (``_auth_user_for_state``),
    keyed on the token the delta is for -- never an ambient ContextVar -- so a
    delta recomputed for another token (the shared-state fan-out) is filtered with
    that token's identity. The bool / anonymous branches are decided directly. A callable
    check is run as ``check(ctx)`` with a ``VarAuthContext``: a SYNC check resolves
    inline here (delivered when truthy, withheld when falsey); an ASYNC check
    yields an awaitable that, on the ``get_delta`` path (``defer_to_guard=True``),
    is wrapped in a guard coroutine ``_resolve_delta`` awaits — the prune drops
    its key on denial — and, on the full-``dict`` path (``defer_to_guard=False``),
    is closed and the key withheld, so no coroutine ever leaks into a non-awaited
    dict (e.g. ``repr``). A withheld var with no resolvable user fails closed.

    A tree that does not hold the ``AuthUserState`` at all has no identity to
    read, which is not the same as an anonymous one: with redis, a background
    event's ``async with self`` reloads a tree with only the states its handler
    needs. On the ``get_delta`` path each ``auth=True`` value is deferred to a
    guard that reads the identity stored for the token
    (``_guarded_by_stored_identity``); before, a signed-in user received every
    protected value a background event set as its placeholder. A callable check
    still withholds there: it may read other states through the
    ``AuthUserState``, and the stored copy's tree is not the one being
    delivered. The full-``dict`` path cannot await, so there it fails closed.

    A withheld var is replaced in the delta with its anonymous placeholder (the
    computed var's ``initial_value`` / the base field's default -- the same value
    baked into the frontend bundle) so the client blanks out any stale authed
    value rather than keeping it rendered (e.g. after logout, until a rehydrate).
    A computed var with no ``initial_value`` has no placeholder and is dropped.

    Args:
        state: The state whose delta is being filtered.
        delta: The computed delta for ``state``.
        defer_to_guard: Whether to inject guard coroutines for async checks and
            for values waiting on the stored identity (the always-awaited
            ``get_delta`` path) instead of withholding them.

    Returns:
        The delta with unauthorized fields/vars replaced by their anonymous
        placeholders (async-checked and identity-waiting ones by guard
        coroutines when ``defer_to_guard``), or dropped when no placeholder is
        available.
    """
    state_cls = type(state)
    overrides = _PROTECTION.get(state_cls)
    if overrides is None:
        return delta  # not swept -> leave untouched
    full_name = state.get_full_name()
    subdelta = delta.get(full_name)
    if not subdelta:
        return delta
    # Identity is read from the state's OWN tree (keyed on the token it belongs
    # to), NOT from an ambient ContextVar -- so a delta recomputed for another
    # token (the shared-state fan-out) is filtered with that token's identity, not
    # the triggering user's.
    auth_user = _auth_user_for_state(state)
    userinfo = _userinfo_of(auth_user)
    stored_identity = (
        _StoredIdentity(state) if auth_user is None and defer_to_guard else None
    )
    checks = _delta_checks.get()
    if checks is None or checks.closed:
        checks = _DeltaChecks()  # called on its own: share within this call
    if state_cls not in _DELTA_KEYS:  # its sweep failed before indexing it
        _index_delta_keys(state_cls, overrides)
    public_keys, protected_keys = _DELTA_KEYS[state_cls]
    keys = subdelta.keys()
    if userinfo is not None:
        # Authenticated: bool-protected and public vars are delivered as-is, so
        # only callable checks and not-yet-recorded names (inherited fields
        # memoized lazily by ``_auth_for``) need a per-key decision.
        keys = keys - public_keys - protected_keys
    else:
        # Anonymous: only public vars are delivered; the rest are withheld
        # without running any check.
        keys = keys - public_keys
    if not keys:
        return delta
    dropped: set[str] = set()  # truly removed (no placeholder available)
    replaced: dict[str, Any] = {}  # key -> anonymous placeholder value
    deferred: dict[str, Any] = {}

    def _record_withhold(key: str, var_name: str) -> None:
        """Classify a withheld key as placeholder-replaced or dropped."""
        placeholder = _anon_placeholder(state_cls, var_name)
        if placeholder is _NO_PLACEHOLDER:
            dropped.add(key)
        else:
            replaced[key] = placeholder

    for key in keys:
        var_name = key.removesuffix(FIELD_MARKER)
        if (
            stored_identity is not None
            and _auth_for(state_cls, overrides, var_name) is True
        ):
            deferred[key] = _guarded_by_stored_identity(
                stored_identity, subdelta[key], _anon_placeholder(state_cls, var_name)
            )
            continue
        decision, auth = _withhold_decision(state_cls, overrides, var_name, userinfo)
        if decision is _Withhold.NO:
            continue
        if decision is _Withhold.YES:
            _record_withhold(key, var_name)
            continue
        # DEFER: a callable check, run once per delta unless it reads the var (a
        # missing user fails closed to YES inside the helper).
        result = _run_inline_field_check(
            auth, state_cls, var_name, auth_user, checks, defer_to_guard
        )
        if result is _Withhold.NO:
            continue
        if result is _Withhold.YES:
            _record_withhold(key, var_name)  # sync check failed / no user -> withhold
            continue
        # An async check's awaitable: defer it to the delta guard where it will be
        # awaited (the get_delta path), else close it and withhold (the dict path).
        if defer_to_guard:
            deferred[key] = _guarded_value(
                result.decide(state_cls, var_name, auth_user)
                if isinstance(result, _SharedCheck)
                else result,
                subdelta[key],
                _anon_placeholder(state_cls, var_name),
            )
        else:
            if inspect.iscoroutine(result):
                result.close()  # cannot await on the dict path -> withhold
            _record_withhold(key, var_name)
    if not dropped and not replaced and not deferred:
        return delta  # nothing withheld/deferred (the common case) -> no copies
    # A discarded original value (dropped, or replaced by its placeholder) may be
    # an unstarted coroutine (an async computed var withheld before
    # ``_resolve_delta`` could await it); close it so it does not raise an
    # un-awaited-coroutine warning when discarded.
    for key in itertools.chain(dropped, replaced):
        value = subdelta[key]
        if inspect.iscoroutine(value):
            value.close()
    new_subdelta = {}
    for key, value in subdelta.items():
        if key in dropped:
            continue
        if key in replaced:
            new_subdelta[key] = replaced[key]
        elif key in deferred:
            new_subdelta[key] = deferred[key]
        else:
            new_subdelta[key] = value
    new_delta = dict(delta)
    if not new_subdelta:
        new_delta.pop(full_name, None)
    else:
        new_delta[full_name] = new_subdelta
    return new_delta


def _mark_override(fn: Any, installed: str) -> None:
    """Stamp the auth-override markers onto a wrapper method.

    ``installed`` keeps the function that installs the wrapper idempotent; reflex's
    state machinery reads ``__override_base_method__`` to accept the override.
    Setting them through ``setattr`` with a non-literal name sidesteps both
    pyright's function-member check and ruff's B010.

    Args:
        fn: The wrapper function about to be installed onto a state class.
        installed: The marker of the function installing it.
    """
    for marker in (installed, "__override_base_method__"):
        setattr(fn, marker, True)


def _install_delta_scope() -> None:
    """Make a whole client update, not each state, the extent of a check's decision.

    Every delta and full dict starts at the root state, which is exempt and so
    has no filter of its own. Wrapping the two methods it inherits opens the
    scope the filters of the states below it join. They are wrapped on
    ``BaseState``: a ``dict`` set on ``State`` itself would shadow the builtin
    its annotations are evaluated with. Idempotent.
    """
    base = reflex.state.BaseState
    if getattr(base.get_delta, "_auth_shares_checks", False):
        return

    def _scoped(original: Any) -> Any:
        """Wrap one method to share check decisions while it runs.

        Args:
            original: The method to wrap.

        Returns:
            The wrapper to install in its place.
        """

        @functools.wraps(original)
        def wrapper(self: BaseState, *args: Any, **kwargs: Any) -> Any:
            with _building_delta():
                return original(self, *args, **kwargs)

        _mark_override(wrapper, "_auth_shares_checks")
        return wrapper

    base.get_delta = _scoped(base.get_delta)
    base.dict = _scoped(base.dict)


def install_delta_filter(state_cls: type[BaseState]) -> None:
    """Wrap a state's ``get_delta`` and ``dict`` to drop protected fields/vars.

    ``get_delta`` covers incremental updates; ``dict`` covers the hydrate
    event, which emits the full state dict without going through ``get_delta``.
    Compile-time ``dict(initial=True)`` calls are left untouched — initial
    values are the public placeholders baked into the frontend bundle.

    Idempotent and a no-op for exempt states. The wrappers are inert until the
    state is swept (``filter_protected_delta`` leaves un-swept states untouched).

    Args:
        state_cls: The state class to install the delta filter on.
    """
    if is_exempt(state_cls):
        return
    _install_delta_scope()
    original = state_cls.get_delta
    if getattr(original, "_auth_delta_filtered", False):
        return

    def get_delta(self: BaseState) -> Delta:
        """Compute the state's delta with protected values filtered.

        Args:
            self: The state.

        Returns:
            The filtered delta.
        """
        # get_delta always flows through ``_resolve_delta`` (via
        # ``_get_resolved_delta``), so an async check can be deferred into the
        # delta as a guard coroutine that is guaranteed to be awaited.
        with _building_delta():
            return filter_protected_delta(self, original(self), defer_to_guard=True)

    _mark_override(get_delta, "_auth_delta_filtered")
    state_cls.get_delta = get_delta

    original_dict = state_cls.dict

    def filtered_dict(
        self: BaseState,
        include_computed: bool = True,
        initial: bool = False,
        *,
        defer_to_guard: bool = False,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Serialize the state with protected values filtered.

        Args:
            self: The state.
            include_computed: Whether to include computed vars.
            initial: Whether to return the initial values, which are not filtered.
            defer_to_guard: Whether an async check is deferred into the result
                as a guard coroutine rather than withheld.
            **kwargs: Passed on to ``BaseState.dict``.

        Returns:
            The filtered state dict.
        """
        # Forward ``defer_to_guard`` into the recursion: ``BaseState.dict`` passes
        # **kwargs down to each substate's ``dict``, but this override pulls the
        # flag out as a named parameter, so it must be handed back explicitly to
        # keep it reaching protected states nested under this one.
        with _building_delta():
            d = original_dict(
                self,
                include_computed=include_computed,
                initial=initial,
                defer_to_guard=defer_to_guard,
                **kwargs,
            )
            if initial:
                return d
            # ``BaseState.dict`` returns the nested ``{full_name: {var+FIELD_MARKER:
            # value}}`` shape (recursing into substates), i.e. the same Delta format
            # ``filter_protected_delta`` consumes -- not a flat ``{var: value}`` dict.
            # If a future reflex changed this to flat, the filter's
            # ``delta.get(full_name)`` lookup would miss and silently stop filtering
            # the hydrate, so this contract must hold for the hydrate path to be safe.
            #
            # ``defer_to_guard`` (keyword-only) is forwarded to the filter: a caller
            # that awaits the result through ``_resolve_delta`` (the headless MCP /
            # REST ``resolve_state_dict`` path, which has no page guard to redeliver
            # protected vars later) passes ``True`` so async-checked fields resolve
            # inline via guard coroutines instead of being withheld.
            return filter_protected_delta(self, d, defer_to_guard=defer_to_guard)

    _mark_override(filtered_dict, "_auth_delta_filtered")
    state_cls.dict = filtered_dict


class AuthMiddleware(Middleware):
    """Per-event auth gate.

    Resolves the active provider's userinfo once, then applies ``evaluate_auth``
    for the incoming handler's ``_auth``. On REDIRECT_TO_LOGIN returns a
    ``StateUpdate`` that blocks the handler and redirects to the configured
    login endpoint (read from the registry, the same source the page guard
    uses); on DENY_TOAST returns one that shows the "Action not allowed" toast.
    Because the gate is per-handler, ``EventHandlerAPIPlugin`` REST calls are
    gated too.

    """

    def __init__(self, deny_message: str = DENY_MESSAGE) -> None:
        """Initialize the gate.

        Args:
            deny_message: Toast shown to an authenticated-but-unauthorized caller.
        """
        self.deny_message = deny_message

    def _state_update_for(
        self, outcome: AuthOutcome, current_url: str
    ) -> StateUpdate | None:
        """Map an ``AuthOutcome`` to a blocking ``StateUpdate`` (or None to allow).

        Args:
            outcome: The decision from ``evaluate_auth``.
            current_url: The page the caller is on, preserved as ``redirect_to``
                so the post-login flow returns there (same as the page guard).

        Returns:
            ``None`` for ALLOW; a redirect update for REDIRECT_TO_LOGIN; a toast
            update for DENY_TOAST (never a redirect — avoids the login loop).
        """
        if outcome is AuthOutcome.REDIRECT_TO_LOGIN:
            return StateUpdate(
                events=Event.from_event_type(rx.redirect(login_url_for(current_url)))
            )
        if outcome is AuthOutcome.DENY_TOAST:
            return StateUpdate(
                events=Event.from_event_type(rx.toast(self.deny_message))
            )
        return None

    async def preprocess(
        self, app: Any, state: BaseState, event: Event
    ) -> StateUpdate | None:
        """Gate an incoming event; block + redirect/toast on failure.

        Args:
            app: The running app.
            state: The root state for this token.
            event: The incoming event.

        Returns:
            A ``StateUpdate`` to block the handler, or ``None`` to allow it.
        """
        try:
            state_cls = event.state_cls
        except KeyError:
            return None  # unknown substate (internal event) -> not gated
        handler_name = event.name.rpartition(".")[2]
        if is_exempt(state_cls):
            if handler_name in {"hydrate", "hydrate_and_load"}:
                from reflex_auth.user_state import AuthUserState

                # Both hydration handlers emit a full dict, which withholds
                # async-checked vars, so the next page load must redeliver them
                # once. Reflex 0.10 uses hydrate_and_load on reconnect.
                # Loaded BEFORE resolution: a failed resolve then finds a dead
                # session's claims in the tree cache and clears them
                # (``_clear_stale_auth_user``), so the full dict cannot be
                # authorized with a stale identity (fails closed).
                try:
                    auth_user = await state.get_state(AuthUserState)
                except Exception:
                    logger.warning(
                        "Could not load AuthUserState at hydrate; "
                        "redelivery flag skipped (fails open).",
                        exc_info=True,
                    )
                else:
                    auth_user._needs_protected_redeliver = True
                # Hydration emits the full state dict synchronously; resolve the
                # userinfo first so the dict filter knows what to withhold.
                await resolve_userinfo(state)
            return None
        handler = state_cls.event_handlers.get(handler_name)
        if handler is None:
            return None
        # Resolve before the public-handler early-return: ``resolve_userinfo``
        # loads the AuthUserState into this token's tree, which the delta filter
        # reads even when the handler itself is open.
        userinfo = await resolve_userinfo(state)
        auth = resolve_auth(handler)
        if auth is False:
            return None
        # ``resolve_userinfo`` loaded the AuthUserState into this token's tree on
        # success; read it (sync, from the cache) for a callable check -- which
        # reads the user's claims off it directly or reaches other states / a
        # remote authz service / a DB via ``await auth_user.get_state``. A failed
        # load yields ``None`` here, so the check fails closed.
        auth_user = (
            _auth_user_for_state(state)
            if callable(auth) and userinfo is not None
            else None
        )
        surface, token_scopes = _access_for_token(_event_client_token(event))
        outcome = await evaluate_auth_async(
            auth,
            userinfo,
            handler=handler,
            auth_user=auth_user,
            payload=event.payload,
            surface=surface,
            token_scopes=token_scopes,
        )
        # Audit the decision on this actually-protected surface (public
        # ``auth=False`` handlers returned above and are not audited). An
        # unmapped ``AuthOutcome`` loses the audit event, never the gate.
        audit_outcome = _AUDIT_OUTCOME.get(outcome)
        if audit_outcome is None:
            logger.error(
                "No audit outcome mapped for %s; decision not audited.", outcome
            )
        else:
            await emit_audit(
                state,
                AuditAction.EVENT_HANDLER,
                audit_outcome,
                # Both resolved above; passing them skips re-loading the same
                # state/claims for every gated event.
                userinfo=userinfo,
                auth_user=auth_user,
                event_handler=handler,
                payload=event.payload,
            )
        update = self._state_update_for(outcome, str(state.router.url))
        if outcome is AuthOutcome.REDIRECT_TO_LOGIN and update is not None:
            from reflex_auth.replay import record_pending_event

            # Preserve the blocked action for post-login replay: the delta
            # writes it to the browser's session storage before the redirect.
            delta = await record_pending_event(state, event)
            if delta:
                update = StateUpdate(
                    delta={**update.delta, **delta}, events=update.events
                )
        return update


def _normalize_route_path(path: str) -> str:
    """Collapse redundant slashes for route matching.

    The compiled frontend serves a page at its canonical trailing-slash URL but
    accepts every slash variant -- ``/logout``, ``/logout/``, ``/logout//``,
    ``//logout/`` all boot the same SPA -- so a guard comparing the raw ASGI path
    must fold them to one form, else any variant but the matched one is a bypass.

    Args:
        path: The raw request path.

    Returns:
        The path with empty segments dropped, always starting with ``/`` and
        without a trailing slash (the root stays ``/``).
    """
    return "/" + "/".join(segment for segment in path.split("/") if segment)


class LogoutCSRFMiddleware:
    """ASGI middleware blocking cross-site navigations to the logout endpoint.

    A cross-site GET to the logout route (e.g., an ``<iframe>`` on an
    attacker's page) boots the SPA and triggers the full logout chain via
    ``on_load`` -> ``do_logout`` -> ``_reset_session``, clearing the victim's
    tokens. ``Sec-Fetch-Site`` is set by the browser on every HTTP request and
    cannot be spoofed by JavaScript, so cross-site requests are redirected to
    the frontend root before the SPA loads.

    This guards the page navigation, so it takes effect wherever the backend
    serves the compiled frontend (fullstack production); a split frontend/backend
    deployment serves the page from elsewhere and so is unaffected.
    """

    def __init__(self, app: ASGIApp, *, logout_endpoint: str = "/logout") -> None:
        """Initialize the middleware.

        Args:
            app: The inner ASGI app.
            logout_endpoint: The logout route to protect (the raw page route; the
                ``frontend_path`` prefix is applied lazily on first request).
        """
        self.app = app
        self.logout_endpoint = logout_endpoint
        self._guard: tuple[str, str] | None = None

    def _resolve_guard(self) -> tuple[str, str]:
        """Resolve and cache the served logout path and redirect target.

        Applies the ``frontend_path`` prefix to both the guarded route and the
        redirect target. Done lazily on first request -- never at construction:
        the plugin wires this up while ``rxconfig`` is still importing, and
        calling ``get_config()`` there would re-enter that partial import.

        Returns:
            A ``(normalized_logout_path, redirect_target)`` pair. The first is the
            slash-normalized match key; the redirect target keeps its trailing
            slash (``/`` or e.g. ``/app/``).
        """
        if self._guard is None:
            from reflex.config import get_config

            config = get_config()
            self._guard = (
                _normalize_route_path(
                    config.prepend_frontend_path(self.logout_endpoint)
                ),
                config.prepend_frontend_path("/"),
            )
        return self._guard

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Intercept cross-site GETs to the logout endpoint.

        Args:
            scope: The ASGI connection scope.
            receive: The receive callable.
            send: The send callable.
        """
        if scope["type"] == "http" and scope.get("method") == "GET":
            served_path, redirect_to = self._resolve_guard()
            # The frontend serves the page under several slash variants (``/logout``
            # 307-redirects to the canonical ``/logout/``), so match the normalized
            # path -- comparing the raw route left a trivial ``/logout/`` bypass.
            # Header names are lowercased bytes per the ASGI spec; read the one
            # header rather than decoding the whole list.
            if _normalize_route_path(scope.get("path", "")) == served_path and any(
                key == b"sec-fetch-site" and value == b"cross-site"
                for key, value in scope.get("headers", ())
            ):
                await RedirectResponse(redirect_to, status_code=302)(
                    scope, receive, send
                )
                return
        await self.app(scope, receive, send)
