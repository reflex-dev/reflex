"""Middleware to hydrate the state."""

from __future__ import annotations

import dataclasses
from typing import TYPE_CHECKING

from reflex_base import constants
from reflex_base.event import Event, get_hydrate_event
from reflex_base.event.context import EventContext
from reflex_base.state.delta import _resolve_delta
from reflex_base.state.patch import restart

from reflex.middleware.middleware import Middleware
from reflex.state import BaseState, StateUpdate

if TYPE_CHECKING:
    from reflex.app import App


@dataclasses.dataclass(init=True)
class HydrateMiddleware(Middleware):
    """Middleware to handle initial app hydration."""

    async def preprocess(
        self, app: App, state: BaseState, event: Event
    ) -> StateUpdate | None:
        """Preprocess the event.

        Args:
            app: The app to apply the middleware to.
            state: The client state.
            event: The event to preprocess.

        Returns:
            An optional delta or list of state updates to return.
        """
        # If this is not the hydrate event, return None
        if event.name != get_hydrate_event(state):
            return None

        # Clear client storage, to respect clearing cookies
        state._reset_client_storage()

        # Mark state as not hydrated (until on_loads are complete)
        setattr(state, constants.CompileVars.IS_HYDRATED, False)

        # Get the initial state.
        delta = await _resolve_delta(state.dict())
        # since a full dict was captured, clean any dirtiness
        state._clean()
        try:
            parent_txid = EventContext.get().parent_txid
        except LookupError:
            # Called directly, so no other event sent this one.
            parent_txid = None
        restart(state, from_browser=parent_txid is None)

        # Return the state update.
        return StateUpdate(delta=delta, events=[])
