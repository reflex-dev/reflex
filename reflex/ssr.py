"""Server-side rendering (SSR) backend for Reflex apps.

This is the request-time half of SSR: the ``/_ssr_data`` endpoint that computes
the hydrated initial state for a route by reusing the regular event machinery.
It lives in the top-level ``reflex`` package because it depends on the state and
app machinery that is not part of ``reflex_base``.

The config gate (:func:`is_enabled`) and the compiler JS snippets live in
:mod:`reflex_base.ssr` so the compiler templates can use them without importing
``reflex``.  ``is_enabled`` is re-exported here for convenience.

Everything here is a no-op unless ``config.ssr_mode`` is not ``OFF``.
"""

from __future__ import annotations

import asyncio
import logging
import traceback
from collections import deque
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qsl

from reflex_base import constants
from reflex_base.config import get_config
from reflex_base.event.context import EventContext
from reflex_base.event.processor.base_state_processor import (
    _process_middleware,
    process_event,
)
from reflex_base.event.processor.future import EventFuture
from reflex_base.ssr import is_enabled as is_enabled
from reflex_base.state.delta import _resolve_delta
from reflex_base.state.token import BaseStateToken
from starlette.responses import Response

from reflex.event import Event
from reflex.istate.data import RouterData
from reflex.istate.manager.memory import StateManagerMemory
from reflex.route import extract_route_params
from reflex.state import BaseState, State
from reflex.utils import format

if TYPE_CHECKING:
    from reflex_base.session import SessionToken
    from starlette.requests import Request

    from reflex.app import App

logger = logging.getLogger(__name__)

# Sentinel session id of an SSR render, which has no websocket.
_SSR_SESSION_ID = "__ssr__"

# The headers a render keeps: ones a browser sets itself, which any caller could
# send on its own requests anyway. The body is the caller's to write, so a header
# a reverse proxy vouches for, such as an identity header, could be forged in it.
_FORWARDED_HEADERS = frozenset({
    "accept-language",
    "host",
    "origin",
    "referer",
    "user-agent",
})


def _build_router_data(
    app: App, token: str, path: str, search: str, headers: dict[str, str]
) -> dict[str, Any]:
    """Build the ``router_data`` dict for a stateless SSR render.

    The render runs for an anonymous request: it keeps only the headers in
    ``_FORWARDED_HEADERS``, and its client IP is unknown, since the request
    comes from the render tier or whoever posts to the endpoint.

    Args:
        app: The app, used to resolve the concrete path to a route pattern.
        token: The client token of the render.
        path: The browser path, below frontend_path (e.g. ``/app/blog/hello``).
        search: The URL query string (e.g. ``?q=reflex``).
        headers: The forwarded request headers.

    Returns:
        A ``router_data`` dict with the same shape ``process()`` produces.
    """
    headers = {
        name: value for name, value in headers.items() if name in _FORWARDED_HEADERS
    }
    # Routes and the origin are relative to frontend_path, as the client sends them.
    page_path = path.removeprefix(get_config().frontend_path.rstrip("/")) or "/"
    resolved_route = app.router(page_path) or "404"
    router_data = {
        constants.RouteVar.PATH: "/" + resolved_route.removeprefix("/"),
        constants.RouteVar.ORIGIN: page_path + search,
        # Route params take precedence over query params, as on the client.
        constants.RouteVar.QUERY: {
            **dict(parse_qsl(search.removeprefix("?"), keep_blank_values=True)),
            **extract_route_params(page_path, resolved_route),
        },
        constants.RouteVar.CLIENT_TOKEN: token,
        constants.RouteVar.SESSION_ID: _SSR_SESSION_ID,
        constants.RouteVar.HEADERS: {
            "origin": headers.get("origin", headers.get("host", "http://localhost")),
            **headers,
        },
        constants.RouteVar.CLIENT_IP: "0.0.0.0",
    }
    router_data[constants.RouteVar.QUERY] = format.format_query_params(router_data)
    return router_data


def _render_context(
    app: App,
    session: SessionToken,
    router_data: dict[str, Any],
    events: deque[Event],
) -> EventContext:
    """Build the event context an SSR render runs in.

    It is cut off from the app's clients: its state manager starts out empty,
    its session authorizes only the render's own token, and nothing in it sends
    to a browser or queues on the app's event processor.

    Args:
        app: The app, whose middleware the events pass through.
        session: The session of the render, owning the client token in router_data.
        router_data: The router data of the rendered page.
        events: The events to run, to which the ones that handlers chain are added.

    Returns:
        The event context.
    """
    client_token = router_data[constants.RouteVar.CLIENT_TOKEN]

    async def enqueue(token: str, *chained: Event) -> list[EventFuture]:  # noqa: RUF029
        """Add chained events to the ones the render runs.

        An event for another client is dropped, and so is one that a task
        outliving the render enqueues.

        Args:
            token: The client token the events are for.
            chained: The chained events.

        Returns:
            A cancelled future per event, as for any dropped event: a handler
            holding the state lock cannot wait for the events it chains.
        """
        if token == client_token:
            events.extend(chained)
        futures = [EventFuture(txid=EventContext.get().txid) for _ in chained]
        for future in futures:
            future.cancel()
        return futures

    return EventContext(
        token=client_token,
        session_token=session,
        # Expired from the start, a state is purged as soon as it is unlocked.
        state_manager=StateManagerMemory(token_expiration=0),
        enqueue_impl=enqueue,
        middleware=app,
        router_data=router_data,
    )


async def _run_on_load_event(ctx: EventContext, state: BaseState, event: Event) -> None:
    """Run a single on_load event on the state of an SSR render.

    The event runs like in the event processor. Background tasks are left to the
    browser's live session, as are the frontend events that handlers chain,
    which the context drops.

    Args:
        ctx: The event context of the render, holding the lock on the state.
        state: The root state of the render.
        event: The resolved on_load event (``event.name`` is the dotted handler).
    """
    # e.g. "reflex___state____state.blog_state.on_load" -> substate + method.
    *substate_path, method = event.name.split(".")
    substate = state.get_substate(substate_path)
    handler = substate.event_handlers[method]
    if handler.is_background or await _process_middleware(ctx, state, event):
        return
    await process_event(handler, event.payload, substate, root_state=state)
    # Tasks the handler started may still be changing the state.
    await ctx._finish_inline_tasks()


async def _run_on_load_events(
    ctx: EventContext, state: BaseState, events: deque[Event], path: str
) -> bool:
    """Run the route's on_load handlers and the backend events they chain.

    Args:
        ctx: The event context of the render, holding the lock on the state.
        state: The root state of the render.
        events: The on_load events, to which the context adds the chained ones.
        path: The URL path (for error logging).

    Returns:
        False if a handler raised, which stops the remaining ones.

    Raises:
        CancelledError: If the request was cancelled.
    """
    while events:
        try:
            await _run_on_load_event(ctx, state, events.popleft())
        except (Exception, asyncio.CancelledError) as error:
            # Awaiting an event the context dropped cancels the handler alone.
            if (
                isinstance(error, asyncio.CancelledError)
                and (task := asyncio.current_task()) is not None
                and task.cancelling()
            ):
                raise
            logger.warning(
                f"SSR on_load handler failed for {path}: {traceback.format_exc()}"
            )
            return False
    return True


def ssr_data(app: App):
    """Build the ``/_ssr_data`` endpoint handler.

    The handler creates an ephemeral state, applies route data, runs on_load
    handlers, and returns the serialized state tree for server-side rendering.

    Args:
        app: The app to get SSR data for.

    Returns:
        The SSR data request handler.
    """

    async def ssr_data_handler(request: Request) -> Response:
        """Handle an SSR data request.

        Args:
            request: The Starlette request object.

        Returns:
            Response with the serialized state as JSON, or a 500 if an on_load
            handler raised.
        """
        body = await request.json()
        path = body.get("path", "/")
        search = body.get("search", "")
        headers = body.get("headers", {})

        if not app._state:
            return Response(
                content='{"state": null}',
                media_type="application/json",
            )

        # Each render has its own session and client token, as a new tab does,
        # which no client and no other render shares.
        sessions = app._session_token_manager
        session = sessions.create()
        token = sessions.create_client_token(session)
        router_data = _build_router_data(app, token, path, search, headers)
        events = deque(
            Event.from_event_type(app.get_load_events(path), router_data=router_data)
        )
        ctx = _render_context(app, session, router_data, events)

        # Shared, so the tasks an on_load handler starts and awaits can enter the
        # state. Root State rather than app._state, which may be a subclass.
        async with ctx.modify_state(
            BaseStateToken(ident=token, cls=State), shared=True
        ) as state:
            # Assigning router_data recomputes dependent DynamicRouteVars.
            state.router_data = router_data
            state.router = RouterData.from_router_data(router_data)

            # Partial state must not be rendered: the loader falls back to the
            # defaults under an error status, which the ISR render tier never caches.
            if not await _run_on_load_events(ctx, state, events, path):
                return Response(status_code=500)

            # Async computed vars are awaited, as a hydrate sends them.
            json_str = format.json_dumps({"state": await _resolve_delta(state.dict())})
        return Response(
            content=json_str,
            media_type="application/json",
            headers={"Cache-Control": "no-cache"},
        )

    return ssr_data_handler
