"""Spike: native versions of hot functions of the event path.

`install` puts functions of the Rust extension in place of their Python
originals, by name, so `reflex` itself stays unchanged. A product would call
them from the original modules instead.

The parts are separate, so each can be measured alone:

- `json`: the encoder and the decoder of socket payloads.
- `state`: `build_delta` and `clean_state`.
- `events`: the part of `EventNamespace.on_event` that makes the `Event` and
  its router data.
- `txid`: the transaction id of an event context.
- `batch`: one wake of the Rust threads for the frames of a whole loop pass.
"""

from __future__ import annotations

import functools
import json
import os
import time
from typing import Any

from reflex.app import EventNamespace
from reflex_base import otel
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.event import Event
from reflex_base.event import context as context_module
from reflex_base.state import delta as delta_module
from reflex_base.state import node as node_module
from reflex_base.utils import format as format_module

from . import _native

PARTS = frozenset({"json", "state", "events", "txid", "batch"})

_TXID_CELL = "__dataclass_dflt_txid__"


def parts_from_env() -> frozenset[str]:
    """Read the parts to install from `REFLEX_RS_NATIVE`.

    Returns:
        The named parts: a comma separated list, `all`, or nothing.

    Raises:
        ValueError: If a name is not a part.
    """
    value = os.environ.get("REFLEX_RS_NATIVE", "")
    if value == "all":
        return PARTS
    parts = frozenset(part for part in value.split(",") if part)
    if unknown := parts - PARTS:
        msg = f"Unknown parts in REFLEX_RS_NATIVE: {sorted(unknown)}"
        raise ValueError(msg)
    return parts


def dumps(obj: Any, separators: tuple[str, str] | None = None) -> str:
    """Encode an object as `reflex_base.utils.format.json_dumps` does.

    Args:
        obj: The object.
        separators: The item and key separators, as for `json.dumps`.

    Returns:
        The JSON.
    """
    item_separator, key_separator = separators or (", ", ": ")
    encoded = _native.dumps(
        obj, format_module._get_serialize(), item_separator, key_separator
    )
    if encoded is None:
        return format_module._get_json_encoder(separators).encode(obj)
    return encoded


def loads(text: str) -> Any:
    """Decode a JSON document as `json.loads` does.

    Args:
        text: The document.

    Returns:
        The decoded value.
    """
    decoded, value = _native.loads(text)
    return value if decoded else json.loads(text)


def install(parts: frozenset[str]) -> None:
    """Put the native functions of the given parts in place.

    The `json` and `batch` parts live in the socket server, which reads them
    from its own arguments: this installs the rest.

    Args:
        parts: The parts to install.
    """
    namespace = node_module.__dict__
    if "state" in parts and not isinstance(
        namespace["build_delta"], _native.DeltaBuilder
    ):
        # `StateNode.get_delta` and `_clean` look these up in their module.
        namespace["build_delta"] = _native.DeltaBuilder(
            delta_module._replay_client_storage, delta_module.build_delta, FIELD_MARKER
        )
        namespace["clean_state"] = _native.clean_state
    if "txid" in parts:
        # The default factory of `EventContext.txid` is a closure variable of
        # the `__init__` that `dataclasses` generated.
        init = context_module.EventContext.__init__
        closure = init.__closure__ or ()
        closure[
            init.__code__.co_freevars.index(_TXID_CELL)
        ].cell_contents = _native.txid
    if "events" in parts and not hasattr(EventNamespace.on_event, "python_original"):
        EventNamespace.on_event = _native_on_event(EventNamespace.on_event)


def _native_on_event(original: Any) -> Any:
    """Make an `on_event` that prepares the event natively.

    Args:
        original: `EventNamespace.on_event`, which still handles every frame
            that is not a plain event: a missing token or connection, a session
            due for a refresh, telemetry, and whatever it rejects with an error.

    Returns:
        The replacement method.
    """
    prepare = _native.EventPreparer(
        Event, format_module.format_query_params, EventNamespace._MAX_REQUEST_ID_LENGTH
    )

    async def on_event(self: EventNamespace, sid: str, data: Any) -> None:
        socket_session = self._sessions.get(sid)
        if (
            (token := self.sid_to_token.get(sid)) is None
            or (static_router_data := self._static_router_data.get(sid)) is None
            or (socket_session is not None and time.time() >= socket_session.refresh_at)
            or otel.enabled
            or (prepared := prepare(data, static_router_data, token, self.app.router))
            is None
        ):
            await original(self, sid, data)
            return
        event, request_id = prepared
        future = await self.app.event_processor.enqueue(
            token,
            event,
            request_id=request_id,
            session_token=None if socket_session is None else socket_session.session,
        )
        if request_id is None and self._warn_dropped_results:
            future.add_done_callback(
                functools.partial(self._warn_dropped_result, event.name)
            )

    on_event.python_original = original  # pyright: ignore[reportFunctionMemberAccess]
    return on_event
