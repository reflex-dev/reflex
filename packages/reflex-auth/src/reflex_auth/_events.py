"""Chain events to a client from outside the event that is being handled."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence

from reflex_base.event.context import EventContext

from reflex.event import Event, IndividualEventType
from reflex.state import BaseState, StateUpdate
from reflex.utils.prerequisites import get_app


def _resolve_client_token() -> str:
    """Resolve the client token for a chained / out-of-band auth event.

    The active ``EventContext`` is the single source of truth: ``app.modify_state``
    rebinds it to the token being modified, so it carries the real client token
    even when the state was loaded out of band -- e.g. the cookie-sync endpoint,
    whose loaded state has an empty ``router``. The state's router is deliberately
    NOT used as a fallback: an out-of-band state's router is empty, and routing to
    the empty token ``""`` sends the event to a disconnected client -- flooding the
    console with "send delta to disconnected client ''" warnings and misrouting
    the corrective ``reset_auth`` so the session never recovers. Fail loudly
    instead, so the misconfiguration is visible rather than silently looping.

    Returns:
        The non-empty client token from the active event context.

    Raises:
        RuntimeError: if there is no active event context, or it carries no client
            token (which would otherwise route the event to the disconnected
            client ``""``).
    """
    try:
        token = EventContext.get().token
    except LookupError as exc:
        msg = (
            "Cannot chain an event: there is no client session in scope. This "
            "helper must run while handling a client event (inside an event handler "
            "or an app.modify_state block); it was called with no active event "
            "context, so there is no client to route the event to."
        )
        raise RuntimeError(msg) from exc
    if not token:
        msg = (
            "Cannot chain an event: the current event context has no client "
            "token, so there is no client session to route the event to. This "
            "usually means the event was triggered outside of a client session."
        )
        raise RuntimeError(msg)
    return token


def _fork_root_context(token: str) -> EventContext:
    """Fork the active ``EventContext`` as a root context (fresh txid, no parent).

    Computed vars are evaluated during delta resolution and from
    fire-and-forget tasks, so the active context's event may already have
    finished by the time a chained event is enqueued -- and linking a child
    under a finished event violates the event-chain lifecycle
    (``EventFuture.add_child`` raises once the parent future is done). Events
    chained from such contexts are therefore enqueued as their own root
    events; per-token ordering is unaffected (it is sequenced by the token
    queue, not by parent links).

    Args:
        token: The client token to route the event to.

    Returns:
        A parentless copy of the active ``EventContext`` for ``token``.
    """
    forked = EventContext.get().fork(token=token)
    # fork() links the new context under the active event; detach it (the
    # context is a frozen dataclass, so bypass the generated __setattr__).
    object.__setattr__(forked, "parent_txid", None)
    return forked


async def call_event_from_computed_var(
    state: BaseState, events: IndividualEventType | list[IndividualEventType]
):
    """Chain an event from an async computed var.

    Args:
        state: The state to call the event on.
        events: The events to call.
    """
    if not isinstance(events, Sequence):
        events = [events]
    token = _resolve_client_token()

    app = get_app().app

    # Clean the current dirty vars, since the original ones are saved in the `get_delta` frame.
    state._clean()

    for event_future in asyncio.as_completed([
        app.event_processor.enqueue(token, event, ev_ctx=_fork_root_context(token))
        for event in Event.from_event_type(events)
    ]):
        await event_future


async def chain_event_out_of_band(
    state: BaseState, events: IndividualEventType | list[IndividualEventType]
):
    """Chain an event out-of-band from the main event loop.

    This allows an event handler to deterministically chain another event
    regardless of whether it is returned/yielded. It is primarily useful for
    allowing helper functions which return data to also trigger events as side
    effects.

    Args:
        state: The state associated with the client to call the event on.
        events: The event to chain.
    """
    if not isinstance(events, Sequence):
        events = [events]
    token = _resolve_client_token()
    fixed_events = Event.from_event_type(events)
    app = get_app().app
    # Send the update to the client.
    await app.event_namespace.emit_update(
        update=StateUpdate(
            events=fixed_events,
            final=None,
        ),
        token=token,
    )
