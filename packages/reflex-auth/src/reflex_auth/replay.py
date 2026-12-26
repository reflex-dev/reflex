"""Pending-event capture and post-login replay.

When the per-event gate (``AuthMiddleware``) blocks a protected handler for an
anonymous caller, the visitor is redirected to the login page and the action
that triggered the redirect (a button click, a form submit) would otherwise be
lost. This module preserves it:

- ``record_pending_event`` (called by the gate before the login redirect)
  serializes the blocked event's name, payload, originating page, and a
  timestamp into a SessionStorage-backed var. The blocking ``StateUpdate``
  carries the write as a delta, so the browser persists it across the full-page
  OIDC round-trip (session storage is per-tab, isolating concurrent logins).
- ``replay_pending_event`` (called by the page-load guards once a user is
  authenticated) consumes the stored event and rebuilds its ``EventSpec``. The
  guard returns it like any other handler-yielded event, so it is dispatched
  through the normal pipeline and re-gated — the replay grants no capability
  the client could not exercise by sending the event itself.

Both sides fail open to the pre-replay behavior: a storage failure still
redirects to login, and a stale / relocated / tampered pending event is
consumed without replaying.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from typing import TYPE_CHECKING

import reflex as rx
from reflex.constants import CompileVars

if TYPE_CHECKING:
    from reflex.event import Event, EventSpec
    from reflex.state import BaseState, Delta

__all__ = [
    "PENDING_EVENT_TTL",
    "PendingEventState",
    "record_pending_event",
    "replay_pending_event",
]

logger = logging.getLogger(__name__)

# How long (in seconds) a stored pending event stays replayable — 10 minutes.
# Long enough for a real login (IdP redirect, credentials, MFA), short enough
# that an abandoned login does not replay a forgotten action when the user
# signs in much later.
PENDING_EVENT_TTL = 600.0


class PendingEventState(rx.State):
    """Framework state holding the gate-blocked event awaiting post-login replay.

    Exempt from protection (framework module), so the stored value flows to the
    anonymous client that needs it. Session storage keeps it per-tab and makes
    it survive the full-page navigations of the OIDC login flow.
    """

    pending_event: str = rx.SessionStorage(name="rxe_auth_pending_event")
    # The id of the last replayed pending event. Server-only, shared by every
    # tab on the client token: after one tab's replay consumed the stored
    # event, another tab's client-storage sync can resurrect the identical
    # blob, and this id keeps it from replaying a second time.
    _last_replayed_id: str = ""


def _replay_location(state: BaseState) -> str:
    """The page location (path plus query string) scoping a pending event's replay.

    The query string is part of the location: handlers commonly derive their
    target from query params, so an action stored on ``/report?id=1`` must not
    replay on ``/report?id=2``.

    Args:
        state: The root state for the current token.

    Returns:
        The current path, with the query string appended when present.
    """
    url = state.router.url
    return f"{url.path}?{url.query}" if url.query else url.path


async def record_pending_event(state: BaseState, event: Event) -> Delta | None:
    """Store a gate-blocked event for post-login replay.

    Serializes the event name, payload, originating page location, and a
    timestamp into the token's ``PendingEventState`` and returns that substate's
    delta for the gate to attach to its blocking ``StateUpdate`` — applying the
    delta is what writes the value into the browser's session storage. Each
    blocked event overwrites the previous one (the last user action wins).
    Fail-open: any failure is logged and ``None`` returned, degrading to the
    plain redirect.

    Args:
        state: The root state for the current token.
        event: The blocked event about to be redirected to login.

    Returns:
        The ``PendingEventState`` delta to attach to the blocking update, or
        ``None`` when the event was not stored.
    """
    try:
        # Pre-hydration events are the page's own on_load events (is_hydrated
        # flips True only after they have run). Those re-run automatically when
        # the visitor lands back on the page after login, so replaying one
        # would double-run it. getattr: ``is_hydrated`` is declared on ``State``
        # while middleware types the root as ``BaseState`` (same dodge as
        # reflex's own ``HydrateMiddleware``).
        if not getattr(state, CompileVars.IS_HYDRATED, False):
            return None
        pending = await state.get_state(PendingEventState)
        pending.pending_event = json.dumps({
            "name": event.name,
            "payload": event.payload,
            "path": _replay_location(state),
            "ts": time.time(),
            # Replay-once id (see ``PendingEventState._last_replayed_id``).
            "id": uuid.uuid4().hex,
        })
        # Plain string values only, so the delta needs no coroutine resolution.
        return pending.get_delta()
    except Exception:
        logger.warning(
            "Could not store the blocked event for post-login replay; "
            "the user will have to repeat the action after logging in.",
            exc_info=True,
        )
        return None


def _rebuild_event_spec(name: str, payload: dict) -> EventSpec | None:
    """Rebuild the ``EventSpec`` for a stored event name + payload.

    The stored value round-trips through client-writable session storage, so an
    unknown state/handler, an exempt (framework) target, or a payload mismatch
    is dropped rather than raised.

    Args:
        name: The full event name (``<state_full_name>.<handler_name>``).
        payload: The stored event payload (the handler's keyword arguments).

    Returns:
        The rebuilt spec, or ``None`` when the target does not resolve.
    """
    from reflex_base.registry import RegistrationContext

    from reflex_auth.enforcement import is_exempt

    substate_name, _, handler_name = name.rpartition(".")
    state_cls = RegistrationContext.get().base_states.get(substate_name)
    if state_cls is None or is_exempt(state_cls):
        return None
    handler = state_cls.event_handlers.get(handler_name)
    if handler is None:
        return None
    return handler(**payload)


async def replay_pending_event(state: BaseState) -> EventSpec | None:
    """Consume the stored pending event, returning it for re-dispatch.

    Called by the page-load guards once a user is authenticated. The pending
    event is consumed (cleared) whenever one is present — replayed only when it
    is fresh (within ``PENDING_EVENT_TTL``) and the visitor is back on the page
    it fired from (where the post-login ``redirect_to`` flow returns them);
    otherwise it is dropped so a forgotten action never fires on an unrelated
    page load. The returned spec is dispatched through the normal event
    pipeline, so the gate re-evaluates it with the now-authenticated user.

    Args:
        state: The root state for the current token.

    Returns:
        The event to re-dispatch, or ``None`` when nothing (valid) is pending.
    """
    try:
        return await _consume_pending_event(state)
    except Exception:
        logger.warning(
            "Could not replay the pending event; dropping it.", exc_info=True
        )
        return None


async def _consume_pending_event(state: BaseState) -> EventSpec | None:
    """The (raising) consume path behind ``replay_pending_event``.

    Args:
        state: The root state for the current token.

    Returns:
        The event to re-dispatch, or ``None`` when nothing (valid) is pending.
    """
    pending = await state.get_state(PendingEventState)
    raw = pending.pending_event
    if not raw:
        return None
    # Consume unconditionally: clearing emits the empty value back to the
    # client's session storage, so the event can never replay twice.
    pending.pending_event = ""
    stored = json.loads(raw)
    name, payload, path, ts = (
        stored["name"],
        stored["payload"],
        stored["path"],
        stored["ts"],
    )
    if time.time() - ts > PENDING_EVENT_TTL:
        logger.info("Pending event %r expired; not replaying.", name)
        return None
    location = _replay_location(state)
    if path != location:
        logger.info(
            "Pending event %r fired from %r but the user landed on %r; not replaying.",
            name,
            path,
            location,
        )
        return None
    # Replay-once: another tab on this client token can re-sync the same
    # blob after this replay consumed it; the recorded id drops the rerun.
    event_id = stored.get("id")
    if event_id and event_id == pending._last_replayed_id:
        logger.info("Pending event %r was already replayed; dropping.", name)
        return None
    spec = _rebuild_event_spec(name, payload)
    # Record the id even when the rebuild failed (unknown/exempt target), so
    # the same invalid blob re-synced from another tab is dropped by the dedup
    # check above instead of re-attempting the rebuild on every sync.
    if event_id:
        pending._last_replayed_id = event_id
    return spec
