"""Behavior tests for the page-level auth guard.

``reflex_auth.page(auth=True)`` must redirect anonymous visitors to the login endpoint by
injecting an on-load guard; ``auth=False`` opts out of enforcement. The guard
resolves the user server-side and redirects only when there is no authenticated
user.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, Mock

import pytest
import reflex_auth
from reflex_auth.enforcement import (
    default_protect_state,
    get_forbidden_endpoint,
    get_login_endpoint,
    install_delta_filter,
)
from reflex_auth.user_state import AuthUserState
from reflex_base.constants.state import FIELD_MARKER

import reflex as rx


def index() -> rx.Component:
    """A trivial page component."""
    return rx.text("hi")


def _captured_on_load(monkeypatch, *, auth: bool | None, on_load=None) -> list:
    """Apply ``reflex_auth.page`` with a spied ``rx.page`` and return the on_load list."""
    captured: dict = {}

    def spy_page(route=None, **kwargs):
        captured["kwargs"] = kwargs
        return lambda fn: fn

    monkeypatch.setattr(rx, "page", spy_page)
    page_kwargs = {} if on_load is None else {"on_load": on_load}
    reflex_auth.page("/p", auth=auth, **page_kwargs)(index)
    value = captured["kwargs"].get("on_load") or []
    return value if isinstance(value, list) else [value]


def test_login_endpoint_defaults_to_login():
    """The page guard targets ``/login`` by default."""
    assert get_login_endpoint() == "/login"


def test_forbidden_endpoint_defaults_to_slash_forbidden():
    """The page guard targets ``/forbidden`` by default."""
    assert get_forbidden_endpoint() == "/forbidden"


def test_page_auth_true_injects_required_login_guard(monkeypatch):
    """``reflex_auth.page(auth=True)`` prepends the always-require-login guard.

    Explicit ``auth=True`` takes precedence over the configured default, so it
    injects ``require_login`` (always login), not the default-following guard.
    """
    from reflex_auth.page_guard import PageGuardState

    on_load = _captured_on_load(monkeypatch, auth=True)
    assert PageGuardState.require_login in on_load


def test_page_unspecified_injects_default_guard(monkeypatch):
    """A bare ``reflex_auth.page`` (no auth=) follows the configured default via enforce_login."""
    from reflex_auth.page_guard import PageGuardState

    on_load = _captured_on_load(monkeypatch, auth=None)
    assert PageGuardState.enforce_login in on_load


def test_page_auth_false_injects_only_redeliver_guard(monkeypatch):
    """``reflex_auth.page(auth=False)`` prepends only the non-enforcing redeliver guard."""
    from reflex_auth.page_guard import PageGuardState

    on_load = _captured_on_load(monkeypatch, auth=False)
    assert on_load == [PageGuardState.redeliver]


@pytest.mark.parametrize("userinfo", [{"sub": "user-1"}, None])
async def test_redeliver_if_authenticated(monkeypatch, userinfo):
    """Protected vars are re-delivered only after resolving a user."""
    from reflex_auth import page_guard as pg

    redeliver = AsyncMock()
    monkeypatch.setattr(pg, "resolve_userinfo", AsyncMock(return_value=userinfo))
    monkeypatch.setattr(pg, "_redeliver_if_stale", redeliver)
    state = Mock()

    assert await pg._redeliver_if_authenticated(state) is (userinfo is not None)
    if userinfo is not None:
        redeliver.assert_awaited_once_with(state)
    else:
        redeliver.assert_not_awaited()


async def test_stale_gate_controls_navigation_delta_payload(
    authed_state, sample_userinfo
) -> None:
    """The protected var is in the load delta only when redelivery is due."""
    from reflex_auth import page_guard as pg

    class NavDeltaState(rx.State):
        secret: str = "init"

    default_protect_state(NavDeltaState)
    install_delta_filter(NavDeltaState)
    inst = await authed_state(NavDeltaState, userinfo=sample_userinfo)
    auth_user = inst._get_state_from_cache(AuthUserState)
    key = "secret" + FIELD_MARKER
    name = inst.get_full_name()

    inst._clean()
    auth_user._needs_protected_redeliver = True
    await pg._redeliver_if_stale(inst)
    assert inst.get_delta().get(name, {}).get(key) == "init"
    assert auth_user._needs_protected_redeliver is False

    inst._clean()
    await pg._redeliver_if_stale(inst)
    assert key not in inst.get_delta().get(name, {})


async def test_login_guard_redirects_anonymous(redirect_path):
    """The guard redirects an anonymous visitor to the login endpoint."""
    from reflex_auth.page_guard import login_guard

    # A bare Mock resolves no provider user -> anonymous -> redirect.
    result = await login_guard(Mock())

    assert redirect_path(result) == "/login"


def _redirect_replace(result) -> bool | None:
    """Return the ``replace`` flag of a guard result's redirect, or ``None``.

    Anonymous-visitor login redirects must replace the current history entry so
    the browser Back button does not bounce the user back onto the protected
    page they were redirected away from.
    """
    from reflex.event import Event

    for event in Event.from_event_type(result):
        if event.name == "_redirect":
            return event.payload.get("replace")
    return None


@pytest.mark.parametrize("guard_name", ["login_guard", "page_guard"])
async def test_login_redirect_replaces_history(guard_name):
    """Both guards' login redirects replace history so Back does not return here."""
    from reflex_auth import page_guard as pg

    result = await getattr(pg, guard_name)(Mock())

    assert _redirect_replace(result) is True


async def test_login_guard_allows_authenticated(resolving_state):
    """The guard does not redirect an authenticated visitor."""
    from reflex_auth.page_guard import login_guard

    assert await login_guard(resolving_state) is None


async def test_login_guard_requires_login_even_when_default_public(
    redirect_path, bind_plugin
):
    """login_guard ignores the configured default: it always requires login.

    This backs the ``require_login`` guard for an explicit ``auth=True`` page —
    the page-level override must take precedence, so an anonymous visitor is
    redirected even when ``AuthPlugin(auth=False)`` made the app public.
    """
    from reflex_auth.page_guard import login_guard

    bind_plugin(auth=False)

    assert redirect_path(await login_guard(Mock())) == "/login"


def test_require_login_event_is_wired_to_login_guard():
    """PageGuardState.require_login exists as a distinct event from enforce_login."""
    from reflex_auth.page_guard import PageGuardState

    assert "require_login" in PageGuardState.event_handlers
    assert "enforce_login" in PageGuardState.event_handlers
    assert PageGuardState.require_login != PageGuardState.enforce_login


async def test_page_guard_default_false_allows_anonymous(redirect_path, bind_plugin):
    """With ``auth=False`` the page guard treats every page as public (no redirect)."""
    from reflex_auth.page_guard import page_guard

    bind_plugin(auth=False)
    result = await page_guard(Mock())

    assert redirect_path(result) is None


async def test_page_guard_default_true_redirects_anonymous(redirect_path):
    """With the ``True`` default the page guard redirects an anonymous visitor."""
    from reflex_auth.page_guard import page_guard

    # A bare Mock resolves no provider user -> anonymous -> redirect to login.
    assert redirect_path(await page_guard(Mock())) == "/login"


async def test_page_guard_passes_configured_default_to_evaluator(
    monkeypatch, resolving_state, bind_plugin
):
    """The page guard runs the configured ``auth`` default through the evaluator."""
    from reflex_auth import page_guard as pg
    from reflex_auth.enforcement import AuthOutcome

    def check(ctx: object) -> bool:
        return True

    captured: dict = {}

    async def _spy(auth, userinfo, **kwargs):  # noqa: RUF029
        captured["auth"] = auth
        return AuthOutcome.ALLOW

    monkeypatch.setattr(pg, "evaluate_auth_async", _spy)
    monkeypatch.setattr(pg, "_redeliver_if_stale", AsyncMock())
    bind_plugin(auth=check)

    await pg.page_guard(resolving_state)

    assert captured["auth"] is check


async def test_page_guard_allow_redelivers_protected_vars(monkeypatch, resolving_state):
    """On ALLOW the guard re-delivers protected vars withheld at hydrate, returns None."""
    from reflex_auth import page_guard as pg
    from reflex_auth.enforcement import AuthOutcome

    redeliver = AsyncMock()

    async def _allow(*args, **kwargs):  # noqa: RUF029
        return AuthOutcome.ALLOW

    monkeypatch.setattr(pg, "evaluate_auth_async", _allow)
    monkeypatch.setattr(pg, "_redeliver_if_stale", redeliver)

    assert await pg.page_guard(resolving_state) is None
    redeliver.assert_awaited_once()


async def test_page_guard_deny_redirects_to_forbidden(
    monkeypatch, resolving_state, redirect_path
):
    """An authenticated-but-unauthorized visitor is redirected to the forbidden page.

    A page-load denial must go to ``/forbidden``, not ``/login`` — the user is
    already authenticated; redirecting them to the login page is confusing and
    does not help them.  No toast accompanies the redirect (the 403 page itself
    conveys the message).
    """
    from reflex_auth import page_guard as pg
    from reflex_auth.enforcement import AuthOutcome

    async def _deny(*args, **kwargs):  # noqa: RUF029
        return AuthOutcome.DENY_TOAST

    monkeypatch.setattr(pg, "evaluate_auth_async", _deny)

    result = await pg.page_guard(resolving_state)

    assert redirect_path(result) == "/forbidden"
    # Single redirect, no toast list.
    assert not isinstance(result, list)
    # Replace history so Back does not bounce back onto the protected page.
    assert _redirect_replace(result) is True


async def test_page_guard_deny_uses_configured_forbidden_endpoint(
    monkeypatch, resolving_state, redirect_path, bind_plugin
):
    """An authorization denial redirects to the configured forbidden page."""
    from reflex_auth import page_guard as pg
    from reflex_auth.enforcement import AuthOutcome

    async def _deny(*args, **kwargs):  # noqa: RUF029
        return AuthOutcome.DENY_TOAST

    monkeypatch.setattr(pg, "evaluate_auth_async", _deny)
    bind_plugin(forbidden_endpoint="/access-denied")

    result = await pg.page_guard(resolving_state)

    assert redirect_path(result) == "/access-denied"


def _page_on_load(app, route: str) -> list:
    """Return the on_load list recorded for a route."""
    on_load = app._unevaluated_pages[route.strip("/")].on_load
    if on_load is None:
        return []
    return on_load if isinstance(on_load, list) else [on_load]


def _fresh_page() -> rx.Component:
    """A page component that never carries an ``_auth`` tag.

    The decorator tests above apply ``reflex_auth.page`` to the shared ``index``
    function, which tags it; ``add_page`` tests need an untagged component.
    """
    return rx.text("fresh")


def test_add_page_guards_by_default_under_auth_plugin(make_app):
    """With an ``AuthPlugin``, plain ``add_page`` pages require login by default."""
    from reflex_auth.page_guard import PageGuardState

    app = make_app(with_auth_plugin=True)
    app.add_page(_fresh_page, route="/dash")

    assert PageGuardState.enforce_login in _page_on_load(app, "/dash")


def test_add_page_protects_upstream_rx_page_by_default(make_app):
    """An upstream ``rx.page`` is protected by default when the plugin is enabled.

    Plain ``rx.page`` records the render function *untagged*; the compiler replays
    it through ``add_page`` (``App._apply_decorated_pages``). With an ``AuthPlugin``
    configured, that replay must inject the login guard, so apps using the upstream
    decorator stay secure by default without adopting ``reflex_auth.page``.
    """
    from reflex_auth.page_guard import PageGuardState
    from reflex_auth.types import AUTH_ATTR

    app = make_app(with_auth_plugin=True)

    def upstream_page() -> rx.Component:
        return rx.text("upstream")

    decorated = rx.page("/upstream")(upstream_page)
    # Upstream rx.page never tags the function, so the guard can only come from
    # the plugin's add_page default — not from an reflex_auth.page _auth tag.
    assert getattr(decorated, AUTH_ATTR, None) is None

    # Mirror App._apply_decorated_pages: replay the decorated page via add_page.
    app.add_page(decorated, route="/upstream")

    assert PageGuardState.enforce_login in _page_on_load(app, "/upstream")


def test_add_page_auth_false_injects_only_redeliver_guard(make_app):
    """``add_page(auth=False)`` prepends only the non-enforcing redeliver guard."""
    from reflex_auth.page_guard import PageGuardState

    app = make_app(with_auth_plugin=True)
    app.add_page(_fresh_page, route="/public", auth=False)

    assert _page_on_load(app, "/public") == [PageGuardState.redeliver]


def test_add_page_auth_false_without_plugin_has_no_guard(make_app):
    """Without an ``AuthPlugin`` there is no protection to redeliver — no guard."""
    app = make_app(with_auth_plugin=False)
    app.add_page(_fresh_page, route="/public", auth=False)

    assert _page_on_load(app, "/public") == []


def test_add_page_not_guarded_without_auth_plugin(make_app):
    """Without an ``AuthPlugin``, ``add_page`` does not inject the guard."""
    from reflex_auth.page_guard import PageGuardState

    app = make_app(with_auth_plugin=False)
    app.add_page(_fresh_page, route="/dash")

    assert PageGuardState.enforce_login not in _page_on_load(app, "/dash")


def test_add_page_auth_true_guards_without_plugin(make_app):
    """An explicit ``add_page(auth=True)`` requires login even with no plugin."""
    from reflex_auth.page_guard import PageGuardState

    app = make_app(with_auth_plugin=False)
    app.add_page(_fresh_page, route="/dash", auth=True)

    assert PageGuardState.require_login in _page_on_load(app, "/dash")


def test_add_page_preserves_user_on_load_with_guard(make_app):
    """The guard is prepended; a user-supplied on_load still runs."""
    from reflex_auth.page_guard import PageGuardState

    class _LoadState(rx.State):
        @rx.event
        def load(self):
            pass

    app = make_app(with_auth_plugin=True)
    app.add_page(_fresh_page, route="/dash", on_load=_LoadState.load)

    on_load = _page_on_load(app, "/dash")
    assert on_load == [PageGuardState.enforce_login, _LoadState.load]


def test_add_page_does_not_double_guard_rxe_page(make_app):
    """A page already carrying its guard is not guarded a second time.

    ``reflex_auth.page(auth=True)`` tags the function with ``_auth`` and queues
    ``on_load=[enforce_login]`` into ``DECORATED_PAGES``; the compiler replays that
    into ``add_page``. The ``_auth`` tag must stop ``add_page`` from prepending a
    second guard onto the one the decorator already added.
    """
    from reflex_auth.page_guard import PageGuardState
    from reflex_auth.types import AUTH_ATTR

    app = make_app(with_auth_plugin=True)

    def wrapped_page() -> rx.Component:
        return rx.text("w")

    # Mirror the decorator replay: the function is tagged and the guard is
    # already present in on_load when add_page receives it.
    setattr(wrapped_page, AUTH_ATTR, True)
    app.add_page(wrapped_page, route="/wrapped", on_load=[PageGuardState.enforce_login])

    assert _page_on_load(app, "/wrapped").count(PageGuardState.enforce_login) == 1


def test_plugin_routes_are_public(make_app):
    """The plugin's own /login, /logout, /callback, /forbidden routes are never guarded."""
    from reflex_auth.page_guard import PageGuardState

    app = make_app(with_auth_plugin=True)

    for route in ("login", "logout", "callback", "forbidden"):
        assert PageGuardState.enforce_login not in _page_on_load(app, route), route
