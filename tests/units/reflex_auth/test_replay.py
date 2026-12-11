"""Behavior tests for pending-event capture and post-login replay.

When the per-event gate blocks a protected handler for an anonymous caller
(REDIRECT_TO_LOGIN), the originating event and its payload are stored in a
SessionStorage-backed var so the blocking update writes them to the browser.
After login, the page-load guards consume the stored event and re-dispatch it
through the normal event pipeline (so it is re-gated), restoring the action the
redirect interrupted.
"""

from __future__ import annotations

import json
import time
from typing import Any
from unittest.mock import AsyncMock, Mock

import reflex_auth
from reflex_auth.enforcement import AuthMiddleware
from reflex_auth.page_guard import PageGuardState
from reflex_auth.replay import (
    PENDING_EVENT_TTL,
    PendingEventState,
    replay_pending_event,
)
from reflex_base.constants.state import FIELD_MARKER

import reflex as rx
from reflex.event import Event
from reflex.istate.data import RouterData
from reflex.istate.manager.memory import StateManagerMemory
from reflex.istate.manager.token import BaseStateToken


class ReplayDemoState(rx.State):
    """A non-exempt app state with a protected handler taking a payload."""

    log: str = ""

    @reflex_auth.event  # default auth=True
    def do_thing(self, amount: int, label: str):
        """Record the payload so replay effects are observable."""
        self.log = f"{label}:{amount}"


def _event_for(payload: dict | None = None) -> Event:
    """Build the gate-blocked event targeting ``ReplayDemoState.do_thing``."""
    return Event(
        name=f"{ReplayDemoState.get_full_name()}.do_thing",
        payload=payload if payload is not None else {"amount": 2, "label": "x"},
    )


async def _routed_root(
    path: str = "/dash", query: str = "", hydrated: bool = True
) -> Any:
    """Build a real per-token tree whose root routes to ``path``."""
    state_manager = StateManagerMemory()
    root = await state_manager.get_state(
        BaseStateToken(ident="replay-token", cls=rx.State)
    )
    root.router_data = {
        "pathname": path,
        "asPath": path + (f"?{query}" if query else ""),
        "query": {},
        "token": "replay-token",
        "sid": "sid",
        "headers": {"origin": "http://app.test"},
    }
    root.router = RouterData.from_router_data(root.router_data)
    root.is_hydrated = hydrated
    await state_manager.close()
    return root


def _pending_json(
    *,
    name: str | None = None,
    payload: dict | None = None,
    path: str = "/dash",
    ts: float | None = None,
    event_id: str = "test-event-id",
) -> str:
    """A stored pending-event JSON blob with sensible defaults."""
    return json.dumps({
        "name": name or f"{ReplayDemoState.get_full_name()}.do_thing",
        "payload": payload if payload is not None else {"amount": 2, "label": "x"},
        "path": path,
        "ts": ts if ts is not None else time.time(),
        "id": event_id,
    })


async def test_gate_stores_pending_event_for_replay(redirect_path):
    """The blocking redirect update stores the event + payload for replay.

    The stored JSON records the event name, its payload, the page it fired
    from, and a timestamp; the update's delta carries it so the client writes
    it to session storage before navigating to the login page.
    """
    root = await _routed_root(path="/dash", query="tab=2")
    event = _event_for({"amount": 2, "label": "x"})

    update = await AuthMiddleware().preprocess(Mock(), root, event)

    assert update is not None
    assert redirect_path(update) == "/login?redirect_to=%2Fdash%3Ftab%3D2"
    pending = await root.get_state(PendingEventState)
    stored = json.loads(pending.pending_event)
    assert stored["name"] == event.name
    assert stored["payload"] == {"amount": 2, "label": "x"}
    assert stored["path"] == "/dash?tab=2"
    assert abs(time.time() - stored["ts"]) < 60
    assert stored["id"]
    key = "pending_event" + FIELD_MARKER
    assert json.loads(update.delta[PendingEventState.get_full_name()][key]) == stored


async def test_gate_skips_storing_pre_hydration_events(redirect_path):
    """An event blocked before hydration completes is not stored.

    ``is_hydrated`` flips True only after the page's on_load events have run,
    so a pre-hydration event is one of the page's own on_load events. Those
    re-run automatically after login (the visitor lands back on the page), so
    replaying one would double-run it.
    """
    root = await _routed_root(hydrated=False)

    update = await AuthMiddleware().preprocess(Mock(), root, _event_for())

    assert update is not None
    assert redirect_path(update) is not None
    pending = await root.get_state(PendingEventState)
    assert pending.pending_event == ""
    assert not update.delta


async def test_gate_store_failure_still_redirects(redirect_path):
    """When storing fails (fail-open), the login redirect must still happen."""
    update = await AuthMiddleware().preprocess(Mock(), Mock(), _event_for())

    assert update is not None
    assert redirect_path(update) == "/login"


async def test_replay_consumes_and_rebuilds_event():
    """A fresh pending event on the originating page is consumed and rebuilt."""
    root = await _routed_root(path="/dash")
    pending = await root.get_state(PendingEventState)
    pending.pending_event = _pending_json()

    spec = await replay_pending_event(root)

    assert spec is not None
    (replayed,) = Event.from_event_type(spec)
    assert replayed.name == f"{ReplayDemoState.get_full_name()}.do_thing"
    assert replayed.payload == {"amount": 2, "label": "x"}
    assert pending.pending_event == ""


async def test_replay_drops_on_path_mismatch():
    """A pending event from another page is consumed without replaying."""
    root = await _routed_root(path="/elsewhere")
    pending = await root.get_state(PendingEventState)
    pending.pending_event = _pending_json(path="/dash")

    assert await replay_pending_event(root) is None
    assert pending.pending_event == ""


async def test_replay_drops_on_query_mismatch():
    """The same route with different query params is a different location.

    Handlers commonly derive their target from query params (``/report?id=1``
    vs ``/report?id=2``), so a stored action must not replay against another
    resource on the same route.
    """
    root = await _routed_root(path="/report", query="id=2")
    pending = await root.get_state(PendingEventState)
    pending.pending_event = _pending_json(path="/report?id=1")

    assert await replay_pending_event(root) is None
    assert pending.pending_event == ""


async def test_replay_matches_location_including_query():
    """A pending event replays when path and query both match."""
    root = await _routed_root(path="/report", query="id=1")
    pending = await root.get_state(PendingEventState)
    pending.pending_event = _pending_json(path="/report?id=1")

    assert await replay_pending_event(root) is not None


async def test_replay_drops_expired_pending_event():
    """A pending event older than the TTL is consumed without replaying."""
    root = await _routed_root(path="/dash")
    pending = await root.get_state(PendingEventState)
    pending.pending_event = _pending_json(ts=time.time() - PENDING_EVENT_TTL - 1)

    assert await replay_pending_event(root) is None
    assert pending.pending_event == ""


async def test_replay_drops_malformed_json():
    """Garbage in session storage (client-writable) is consumed and ignored."""
    root = await _routed_root(path="/dash")
    pending = await root.get_state(PendingEventState)
    pending.pending_event = "{not json"

    assert await replay_pending_event(root) is None
    assert pending.pending_event == ""


async def test_replay_drops_unknown_handler():
    """A pending event naming an unknown state/handler is consumed and ignored.

    The replay id is recorded even though nothing replayed, so the same
    invalid blob re-synced from another tab is dropped by the dedup check
    instead of re-attempting the rebuild on every sync.
    """
    root = await _routed_root(path="/dash")
    pending = await root.get_state(PendingEventState)
    pending.pending_event = _pending_json(name="no.such_state.handler")

    assert await replay_pending_event(root) is None
    assert pending.pending_event == ""
    assert pending._last_replayed_id == "test-event-id"


async def test_replay_drops_exempt_framework_target():
    """A pending event targeting an exempt framework state is never replayed.

    The gate only stores blocked (non-exempt) handlers, so an exempt target can
    only appear via client-side tampering; mirror the store-side scope.
    """
    root = await _routed_root(path="/dash")
    pending = await root.get_state(PendingEventState)
    pending.pending_event = _pending_json(
        name=f"{PageGuardState.get_full_name()}.redeliver", payload={}
    )

    assert await replay_pending_event(root) is None
    assert pending.pending_event == ""


async def test_replay_noop_without_pending_event():
    """No pending event -> no replay, nothing mutated."""
    root = await _routed_root(path="/dash")

    assert await replay_pending_event(root) is None


async def test_replay_same_event_only_once_across_tabs():
    """The same stored blob re-synced from another tab replays only once.

    Session storage is per-tab but the client token is shared: after one tab's
    replay consumed the server-side copy, another tab's client-storage sync can
    write the identical blob back. The recorded replay id de-duplicates it so a
    non-idempotent action never runs twice.
    """
    root = await _routed_root(path="/dash")
    pending = await root.get_state(PendingEventState)
    blob = _pending_json()
    pending.pending_event = blob

    assert await replay_pending_event(root) is not None

    # The other tab's storage sync resurrects the already-replayed blob.
    pending.pending_event = blob

    assert await replay_pending_event(root) is None
    assert pending.pending_event == ""


async def test_login_guard_replays_pending_after_login(monkeypatch, sample_userinfo):
    """An authenticated page load through ``login_guard`` re-dispatches the event."""
    from reflex_auth import page_guard as pg

    monkeypatch.setattr(pg, "resolve_userinfo", AsyncMock(return_value=sample_userinfo))
    monkeypatch.setattr(pg, "_redeliver_if_stale", AsyncMock())
    root = await _routed_root(path="/dash")
    pending = await root.get_state(PendingEventState)
    pending.pending_event = _pending_json()

    result = await pg.login_guard(root)

    assert result is not None
    (replayed,) = Event.from_event_type(result)
    assert replayed.name == f"{ReplayDemoState.get_full_name()}.do_thing"
    assert pending.pending_event == ""


async def test_login_guard_leaves_pending_for_anonymous(redirect_path):
    """An anonymous page load keeps the pending event for after the login."""
    from reflex_auth.page_guard import login_guard

    root = await _routed_root(path="/dash")
    pending = await root.get_state(PendingEventState)
    stored = _pending_json()
    pending.pending_event = stored

    result = await login_guard(root)

    assert redirect_path(result) is not None
    assert pending.pending_event == stored


async def test_page_guard_replays_pending_after_login(monkeypatch, sample_userinfo):
    """The default (``enforce_login``) guard also re-dispatches on ALLOW."""
    from reflex_auth import page_guard as pg

    monkeypatch.setattr(pg, "resolve_userinfo", AsyncMock(return_value=sample_userinfo))
    monkeypatch.setattr(pg, "_redeliver_if_stale", AsyncMock())
    root = await _routed_root(path="/dash")
    pending = await root.get_state(PendingEventState)
    pending.pending_event = _pending_json()

    result = await pg.page_guard(root)

    assert result is not None
    assert not isinstance(result, list)
    (replayed,) = Event.from_event_type(result)
    assert replayed.name == f"{ReplayDemoState.get_full_name()}.do_thing"
    assert pending.pending_event == ""


async def test_page_guard_keeps_pending_for_anonymous_public_default(monkeypatch):
    """``AuthPlugin(auth=False)``: an anonymous ALLOW load must not replay.

    Replaying before login would re-gate the event as anonymous and bounce the
    visitor straight back to the login page they may have just backed out of.
    The pending event is left stored (not consumed) so a later login within
    the TTL still replays it.
    """
    from reflex_auth import page_guard as pg

    monkeypatch.setattr(pg, "resolve_userinfo", AsyncMock(return_value=None))
    monkeypatch.setattr(pg, "get_default_auth", lambda: False)
    monkeypatch.setattr(pg, "_redeliver_if_stale", AsyncMock())
    root = await _routed_root(path="/dash")
    pending = await root.get_state(PendingEventState)
    stored = _pending_json()
    pending.pending_event = stored

    assert await pg.page_guard(root) is None
    assert pending.pending_event == stored


async def test_redeliver_guard_replays_pending_after_login(
    monkeypatch, sample_userinfo
):
    """Public pages (``redeliver`` guard) replay too.

    A protected event can fire from a public page; after login the visitor
    returns to that public page, so its non-enforcing guard must replay.
    """
    from reflex_auth import page_guard as pg

    monkeypatch.setattr(pg, "resolve_userinfo", AsyncMock(return_value=sample_userinfo))
    monkeypatch.setattr(pg, "_redeliver_if_stale", AsyncMock())
    root = await _routed_root(path="/dash")
    pending = await root.get_state(PendingEventState)
    pending.pending_event = _pending_json()
    guard = await root.get_state(PageGuardState)

    result = await type(guard).event_handlers["redeliver"].fn(guard)

    assert result is not None
    (replayed,) = Event.from_event_type(result)
    assert replayed.name == f"{ReplayDemoState.get_full_name()}.do_thing"
    assert pending.pending_event == ""
