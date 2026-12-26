"""Integration test: cookie-sync on an expired session must not route to ''.

Drives the REAL cookie-sync endpoint end to end:

    POST /_reflex/cookies/sync
      -> sync_cookies -> app.modify_state(real_token)   # rebinds the EventContext
                                                         # to real_token; router stays empty
      -> writes the browser's expired tokens onto the state
      -> leaving modify_state computes get_delta, recomputing the expired
         ``userinfo`` interval var
        -> _validate_tokens -> _verify_jwt raises ExpiredTokenError
          -> reset_auth chained via the reflex_auth event helpers

The bug routed that ``reset_auth`` (and the recomputed delta) to the empty token
"" -- a disconnected client -- which is exactly what floods the console
(``EventNamespace.emit_update`` warns "send delta to disconnected client ''") and
why the session never recovers. This test asserts the routing decision: every
``enqueue`` / ``emit_update`` targets the real client token, never "".

The event sinks are spied (not executed) so the test is deterministic and does
not require a fully-initialised app for ``reset_auth`` to run; the live
``examples/auth_mock`` reproduction covers the full end-to-end flood.
"""

from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from joserfc.errors import ExpiredTokenError
from reflex_auth.app import App
from reflex_auth.oidc.state import AccessTokenMetadata, OIDCAuthState
from reflex_base.event.processor.base_state_processor import BaseStateEventProcessor

import reflex as rx


class CookieSyncAuthState(OIDCAuthState, rx.State):
    """OIDC auth state used to drive the cookie-sync delta chain."""

    __provider__ = "cookie_sync_integration"


def _expired_access_token_data() -> str:
    """Build the urlencoded ``_access_token_data`` cookie value (already expired)."""
    return AccessTokenMetadata.from_exchange({
        "access_token": "at-expired",
        "expires_in": -10,
    }).to_cookie_value()


@pytest_asyncio.fixture
async def app_with_spied_sinks(monkeypatch):  # noqa: RUF029
    """An App whose event sinks are spied and patched into get_app.

    The event processor is configured (not started) so ``app.modify_state`` rebinds
    the EventContext to the real token, but ``enqueue`` is a spy so ``reset_auth``
    is not executed -- the test only asserts the routing decision.
    """
    import types

    from reflex.istate.manager.memory import StateManagerMemory

    app = App()
    app._event_namespace = AsyncMock()
    # The reported flood is the in-memory state manager branch; use it explicitly so
    # eviction (the root cause of the empty router) can be simulated.
    app._state_manager = StateManagerMemory()
    processor = BaseStateEventProcessor(
        middleware=app, backend_exception_handler=app.backend_exception_handler
    )
    processor.configure(
        state_manager=app.state_manager, event_namespace=app.event_namespace
    )
    processor.enqueue = AsyncMock()  # type: ignore[method-assign]
    app._event_processor = processor

    app_module = types.SimpleNamespace(app=app)
    monkeypatch.setattr("reflex_auth.cookie.get_app", lambda: app_module)
    monkeypatch.setattr("reflex_auth._events.get_app", lambda: app_module)
    return app


def _make_cookie_sync_request(client_token: str, cookies: dict[str, str]):
    """Build a cookie-sync POST request carrying the given client token and cookies."""
    from starlette.datastructures import Headers
    from starlette.requests import Request

    request = Request(
        scope={
            "type": "http",
            "method": "POST",
            "headers": Headers({"X-Reflex-Client-Token": client_token}).raw,
        }
    )
    request._cookies = dict(cookies)
    return request


@pytest.mark.asyncio
async def test_cookie_sync_with_expired_tokens_never_routes_to_disconnected_client(
    app_with_spied_sinks, monkeypatch, browser_tab
):
    """Cookie-sync on an expired session must route reset_auth to the real client.

    Fails before the fix: ``reset_auth`` is enqueued (and the delta emitted) to the
    empty token "" -- the disconnected client whose flood is the reported symptom.
    """
    from reflex_auth.cookie import sync_cookies

    async def _raise_expired(self, token_json):  # noqa: RUF029
        msg = "exp"
        raise ExpiredTokenError(msg)

    monkeypatch.setattr(CookieSyncAuthState, "_verify_jwt", _raise_expired)

    cookies = {
        CookieSyncAuthState._access_token_data.get_cookie_name(): _expired_access_token_data(),  # pyright: ignore[reportAttributeAccessIssue]
        CookieSyncAuthState._id_token.get_cookie_name(): "expired.id.token",  # pyright: ignore[reportAttributeAccessIssue]
    }

    with browser_tab.request(app_with_spied_sinks):
        await sync_cookies(_make_cookie_sync_request(browser_tab.token, cookies))

    enqueue = app_with_spied_sinks.event_processor.enqueue
    emit_update = app_with_spied_sinks.event_namespace.emit_update

    enqueue_tokens = [c.args[0] for c in enqueue.await_args_list]
    emit_tokens = [c.kwargs["token"] for c in emit_update.await_args_list]

    # The bug: routed to the empty (disconnected) client token "".
    assert "" not in enqueue_tokens, (
        "reset_auth was enqueued to the disconnected client ''"
    )
    assert "" not in emit_tokens, "a delta was emitted to the disconnected client ''"
    # The corrective reset_auth must reach the real client.
    assert browser_tab.token in enqueue_tokens
    assert set(emit_tokens) <= {browser_tab.token}


@pytest.mark.asyncio
async def test_cookie_sync_after_state_eviction_routes_to_real_client(
    app_with_spied_sinks, monkeypatch, browser_tab
):
    """The actual production trigger: cookie-sync after the per-token state is evicted.

    ``router_data`` lives only on the live root-state object; after >=1h idle the
    per-token state is purged, so the next cookie-sync recreates a fresh state with
    an EMPTY router (``client_token == ""``). The reset chain must still reach the
    real client -- via the EventContext token that ``app.modify_state`` rebinds from
    the request -- not the empty token "". This is the "left for hours"
    intermittency, made deterministic by purging the state.
    """
    from reflex_auth.cookie import sync_cookies

    from reflex.istate.data import RouterData

    async def _raise_expired(self, token_json):  # noqa: RUF029
        msg = "exp"
        raise ExpiredTokenError(msg)

    monkeypatch.setattr(CookieSyncAuthState, "_verify_jwt", _raise_expired)

    sm = app_with_spied_sinks.state_manager

    # 1. The authenticated session populated the root router (frontend hydrate).
    async with sm.modify_state(
        rx.BaseStateToken(ident=browser_tab.token, cls=rx.State)
    ) as root:
        root.router_data = {
            "token": browser_tab.token,
            "headers": {"origin": "http://x"},
        }
        root.router = RouterData.from_router_data(root.router_data)
    hydrated = await sm.get_state(
        rx.BaseStateToken(ident=browser_tab.token, cls=rx.State)
    )
    assert hydrated.router.session.client_token == browser_tab.token

    # 2. >=1h idle -> the per-token state is purged (eviction).
    sm.states.clear()
    sm._token_expires_at.clear()

    # 3. Cookie-sync recreates a fresh state whose router is now empty...
    fresh = await sm.get_state(rx.BaseStateToken(ident=browser_tab.token, cls=rx.State))
    assert fresh.router.session.client_token == "", "eviction must drop the router"

    # ...and revalidates the now-expired tokens, chaining reset_auth.
    cookies = {
        CookieSyncAuthState._access_token_data.get_cookie_name(): _expired_access_token_data(),  # pyright: ignore[reportAttributeAccessIssue]
        CookieSyncAuthState._id_token.get_cookie_name(): "expired.id.token",  # pyright: ignore[reportAttributeAccessIssue]
    }
    with browser_tab.request(app_with_spied_sinks):
        await sync_cookies(_make_cookie_sync_request(browser_tab.token, cookies))

    enqueue_tokens = [
        c.args[0] for c in app_with_spied_sinks.event_processor.enqueue.await_args_list
    ]
    emit_tokens = [
        c.kwargs["token"]
        for c in app_with_spied_sinks.event_namespace.emit_update.await_args_list
    ]
    assert "" not in enqueue_tokens, "post-eviction reset_auth went to disconnected ''"
    assert "" not in emit_tokens, "post-eviction delta went to disconnected ''"
    assert browser_tab.token in enqueue_tokens
