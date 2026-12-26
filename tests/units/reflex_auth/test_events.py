"""Tests for the event-chaining helpers in ``reflex_auth._events``.

The helpers route chained / out-of-band auth events by the active EventContext's
token (set by app.modify_state). They must never route to the empty token "" --
that targets a disconnected client, flooding the console and misrouting the
corrective reset_auth -- and must fail loudly when no client token is available.
"""

from unittest.mock import AsyncMock, Mock

import pytest
from reflex_auth import _events
from reflex_auth._events import (
    _resolve_client_token,
    call_event_from_computed_var,
    chain_event_out_of_band,
)
from reflex_auth.app import App
from reflex_base.event.context import EventContext
from reflex_base.event.processor.event_processor import EventProcessor
from reflex_base.event.processor.future import EventFuture
from reflex_base.registry import RegistrationContext
from reflex_base.session import SessionToken

import reflex as rx
from reflex.event import Event, EventHandler, IndividualEventType
from reflex.state import StateUpdate

REAL_TOKEN = "real-client-token"

NO_CONTEXT_MESSAGE = (
    "Cannot chain an event: there is no client session in scope. This "
    "helper must run while handling a client event (inside an event handler "
    "or an app.modify_state block); it was called with no active event "
    "context, so there is no client to route the event to."
)

NO_TOKEN_MESSAGE = (
    "Cannot chain an event: the current event context has no client "
    "token, so there is no client session to route the event to. This "
    "usually means the event was triggered outside of a client session."
)

# Log for the chained-probe handler, so the real-processor test can observe it.
_CHAIN_PROBE_LOG: list[str] = []


class ChainProbeState(rx.State):
    """A state used to exercise the event-chaining helpers."""

    @rx.event
    def noop(self):
        """Do nothing; only used as a chainable event."""

    @rx.event
    def other(self):
        """Do nothing; a second chainable event."""


@pytest.fixture
def events_app(monkeypatch) -> App:
    """An app whose emit/enqueue are mocked and patched into ``_events.get_app``."""
    app = App()
    app._event_namespace = AsyncMock()
    app._event_processor = Mock()
    app._event_processor.enqueue = AsyncMock()
    app_module = Mock()
    app_module.app = app
    monkeypatch.setattr(_events, "get_app", lambda: app_module)
    return app


async def _probe_state(app: App) -> ChainProbeState:
    """Return a ChainProbeState whose router was never populated (client_token == '')."""
    state = await app.state_manager.get_state(
        rx.BaseStateToken(ident="state-ident", cls=ChainProbeState)
    )
    # Reproduce the cookie-sync precondition: the loaded state has an empty router.
    assert state.router.session.client_token == ""
    return state  # pyright: ignore[reportReturnType]


def _event_context(token: str) -> EventContext:
    """Build an EventContext carrying token, as app.modify_state's rebind does."""
    return EventContext(
        token=token,
        session_token=SessionToken.SYSTEM,
        state_manager=Mock(),
        enqueue_impl=AsyncMock(),
    )


def _chain_probe_handler():
    """Record that the chained probe event was processed."""
    _CHAIN_PROBE_LOG.append("ran")


def test_resolve_client_token_returns_event_context_token():
    """The token comes from the active EventContext, not the state's router."""
    with _event_context(REAL_TOKEN):
        assert _resolve_client_token() == REAL_TOKEN


def test_resolve_client_token_raises_without_event_context():
    """No active EventContext -> raise rather than route to ''."""
    with pytest.raises(RuntimeError) as exc_info:
        _resolve_client_token()
    assert str(exc_info.value) == NO_CONTEXT_MESSAGE
    assert isinstance(exc_info.value.__cause__, LookupError)


def test_resolve_client_token_raises_on_empty_event_context_token():
    """An EventContext with an empty token -> raise rather than route to ''."""
    with _event_context(""), pytest.raises(RuntimeError) as exc_info:
        _resolve_client_token()
    assert str(exc_info.value) == NO_TOKEN_MESSAGE


async def test_chain_event_out_of_band_routes_to_event_context_token(events_app):
    """Out-of-band chaining targets the real client token even on a router-less state.

    Regression for the "Attempting to send delta to disconnected client ''" flood.
    """
    state = await _probe_state(events_app)

    with _event_context(REAL_TOKEN):
        await chain_event_out_of_band(state, ChainProbeState.noop)

    events_app.event_namespace.emit_update.assert_awaited_once_with(
        update=StateUpdate(
            events=Event.from_event_type([ChainProbeState.noop]), final=None
        ),
        token=REAL_TOKEN,
    )


async def test_chain_event_out_of_band_sends_a_list_in_one_update(events_app):
    """A list of events reaches the client as one update, in order."""
    state = await _probe_state(events_app)
    events: list[IndividualEventType] = [ChainProbeState.noop, ChainProbeState.other]

    with _event_context(REAL_TOKEN):
        await chain_event_out_of_band(state, events)

    events_app.event_namespace.emit_update.assert_awaited_once_with(
        update=StateUpdate(events=Event.from_event_type(events), final=None),
        token=REAL_TOKEN,
    )


@pytest.mark.parametrize(
    ("token", "message"), [(None, NO_CONTEXT_MESSAGE), ("", NO_TOKEN_MESSAGE)]
)
async def test_chain_event_out_of_band_raises_without_client_token(
    events_app, token, message
):
    """No client token -> raise (and never emit) rather than flood ''."""
    state = await _probe_state(events_app)

    with pytest.raises(RuntimeError) as exc_info:
        if token is None:
            await chain_event_out_of_band(state, ChainProbeState.noop)
        else:
            with _event_context(token):
                await chain_event_out_of_band(state, ChainProbeState.noop)

    assert str(exc_info.value) == message
    events_app.event_namespace.emit_update.assert_not_awaited()


async def test_call_event_from_computed_var_enqueues_root_events(events_app):
    """Events chained from a computed var are enqueued as their own root events.

    The helper runs from delta-time var evaluation and fire-and-forget tasks
    that can outlive the event whose ``EventContext`` they captured. Chaining
    under that (possibly finished) event violates the chain lifecycle --
    ``EventFuture.add_child`` raises once the parent future is done -- so each
    event must carry an explicit parentless context with a fresh txid, routed
    to the real client token. The events are enqueued concurrently, so their
    order is not part of the contract.
    """
    state = await _probe_state(events_app)
    events: list[IndividualEventType] = [ChainProbeState.noop, ChainProbeState.other]

    with _event_context(REAL_TOKEN) as origin:
        await call_event_from_computed_var(state, events)

    calls = events_app.event_processor.enqueue.await_args_list
    assert sorted((call.args[0], call.args[1].name) for call in calls) == [
        (REAL_TOKEN, f"{ChainProbeState.get_full_name()}.noop"),
        (REAL_TOKEN, f"{ChainProbeState.get_full_name()}.other"),
    ]
    contexts = [call.kwargs["ev_ctx"] for call in calls]
    assert [(ctx.token, ctx.parent_txid) for ctx in contexts] == [
        (REAL_TOKEN, None),
        (REAL_TOKEN, None),
    ]
    assert len({origin.txid, *(ctx.txid for ctx in contexts)}) == 3


async def test_call_event_from_computed_var_cleans_the_state(events_app):
    """The state's dirty vars are cleaned before the events are enqueued."""
    state = await _probe_state(events_app)
    state.dirty_vars.add("router")

    with _event_context(REAL_TOKEN):
        await call_event_from_computed_var(state, ChainProbeState.noop)

    assert state.dirty_vars == set()
    events_app.event_processor.enqueue.assert_awaited_once()


async def test_call_event_from_computed_var_raises_without_event_context(events_app):
    """No client token -> raise before touching the state or the queue."""
    state = await _probe_state(events_app)
    state.dirty_vars.add("router")

    with pytest.raises(RuntimeError) as exc_info:
        await call_event_from_computed_var(state, ChainProbeState.noop)

    assert str(exc_info.value) == NO_CONTEXT_MESSAGE
    assert state.dirty_vars == {"router"}
    events_app.event_processor.enqueue.assert_not_awaited()


async def test_call_event_from_computed_var_survives_finished_origin_event(
    monkeypatch,
):
    """Chaining still works when the captured context's event already finished.

    Regression for the refresh traceback ``RuntimeError: Cannot add a child to
    an EventFuture that is already done.``: a fire-and-forget task (e.g. the
    delta hook queueing ``sync_auth_user_state``) runs after its origin event
    resolved but while the origin future is still tracked in ``_futures``.
    The chained event must be enqueued as a root event and still be processed,
    not linked under the finished origin (which raises and drops the event).
    """
    _CHAIN_PROBE_LOG.clear()
    chain_probe_event = RegistrationContext.register_event_handler(
        EventHandler(fn=_chain_probe_handler)
    )
    ep = EventProcessor(graceful_shutdown_timeout=2)
    ep.configure()
    app_module = Mock()
    app_module.app.event_processor = ep
    monkeypatch.setattr(_events, "get_app", lambda: app_module)

    async with ep:
        origin = _event_context(REAL_TOKEN)
        # The origin event finished: its future resolved, but it is still
        # tracked in _futures (cleanup is deferred while children are pending).
        finished = EventFuture(txid=origin.txid)
        finished.set_result(None)
        ep._futures[origin.txid] = finished
        with origin:
            await call_event_from_computed_var(Mock(), chain_probe_event())
    assert _CHAIN_PROBE_LOG == ["ran"]
