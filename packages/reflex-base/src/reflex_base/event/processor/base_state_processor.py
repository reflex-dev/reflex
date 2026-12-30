"""Functions for processing BaseState-derived event handlers."""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import functools
import inspect
import json
import logging
import sys
from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation
from enum import Enum
from importlib.util import find_spec
from time import perf_counter
from types import FunctionType, MethodType
from typing import TYPE_CHECKING, Any, get_args, get_origin

from reflex.utils import types
from reflex_base import otel
from reflex_base.config import get_config
from reflex_base.constants import CompileVars, RouteVar
from reflex_base.event import (
    _UNDECORATED_STATE_METHOD_HINT,
    _UNDECORATED_STATE_METHOD_MARKER,
    Event,
    EventCallback,
    EventHandler,
    EventSpec,
    _BrowserCallSpec,
    _is_bound_event_handler,
)
from reflex_base.event.context import EventContext
from reflex_base.event.processor.browser_calls import ClientToken
from reflex_base.event.processor.event_processor import (
    _REQUEUED,
    EventProcessor,
    EventQueueEntry,
    _done_record,
    _value_record,
)
from reflex_base.event.processor.future import EventFuture
from reflex_base.registry import RegisteredEventHandler, RegistrationContext
from reflex_base.session import SessionToken
from reflex_base.state.token import BaseStateToken
from reflex_base.utils.compat import MISSING_TYPE
from reflex_base.utils.exceptions import BrowserDisconnectedError, EventHandlerTypeError
from reflex_base.utils.form import form_data_as_dict, transform_form_data
from reflex_base.utils.format import format_event_handler
from reflex_base.utils.serializers import deserializers
from reflex_base.utils.types import Unset, is_non_string_sequence
from reflex_base.vars import Var

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from reflex.state import BaseState, State

# Resolved once at import: find_spec on a missing package scans sys.path (~90us),
# far too slow for the per-event-argument path below.
if find_spec("pydantic"):
    from pydantic import BaseModel as BaseModelV2
else:
    BaseModelV2 = None


@functools.lru_cache(maxsize=1)
def _hydrate_event_names() -> frozenset[str]:
    from reflex.state import State

    return frozenset(
        format_event_handler(State.event_handlers[name])
        for name in (CompileVars.HYDRATE, CompileVars.HYDRATE_AND_LOAD)
    )


@functools.lru_cache(maxsize=1)
def _connect_supersedes() -> tuple[str, str]:
    """The (re)connect event and the page-load event whose chain it cancels.

    Returns:
        The full event names of ``hydrate_and_load`` and ``on_load_internal``.
    """
    from reflex.state import OnLoadInternalState, State

    return (
        format_event_handler(State.event_handlers[CompileVars.HYDRATE_AND_LOAD]),
        format_event_handler(OnLoadInternalState.event_handlers["on_load_internal"]),
    )


_EVENT_LIKE_TYPES = (Event, EventHandler, EventSpec)


def _is_event_like(value: Any) -> bool:
    """Whether a handler's return value is an event or a sequence of events.

    Args:
        value: The value a handler returned or yielded.

    Returns:
        True for an Event, EventHandler or EventSpec, or a sequence of them.
    """
    if isinstance(value, _EVENT_LIKE_TYPES):
        return True
    if not is_non_string_sequence(value):
        return False
    try:
        return all(isinstance(e, _EVENT_LIKE_TYPES) for e in value)
    except TypeError:
        return False


def _is_empty_sequence(value: Any) -> bool:
    """Whether a handler returned an empty sequence.

    Args:
        value: The value a handler returned.

    Returns:
        True for an empty non-string sequence.
    """
    return is_non_string_sequence(value) and len(value) == 0


def _creator_function(value: Any) -> Any:
    """The function that runs when a callable is called.

    Args:
        value: A callable.

    Returns:
        The callable itself for a function or method, else its class's
        ``__call__`` (for a callable object such as ``rx.toast``).
    """
    return (
        value if isinstance(value, (FunctionType, MethodType)) else type(value).__call__
    )


def _is_event_creator(value: Any) -> bool:
    """Whether a callable is declared to return an EventSpec, like ``rx.redirect``.

    Reflex does not mark its event creators, but each one (``rx.redirect``,
    ``rx.call_script``, ``rx.toast`` ...) is annotated to return the EventSpec it
    creates, as are helpers wrapping them. Returned uncalled, such a callable is a
    mistake for the event it would create, never a result.

    Args:
        value: The callable a handler returned.

    Returns:
        True if the function, or the ``__call__`` of a callable object such as
        ``rx.toast``, is annotated to return an EventSpec.
    """
    try:
        returns = _creator_function(value).__annotations__.get("return")
    except (AttributeError, NameError):
        # Not annotated (a builtin, a class), or a deferred annotation naming
        # something undefined.
        return False
    if isinstance(returns, str):
        return returns.rpartition(".")[2] == "EventSpec"
    return isinstance(returns, type) and issubclass(returns, EventSpec)


def _creator_reference(creator: Any) -> str | None:
    """How to name an event creator in the hint to call it.

    Args:
        creator: The uncalled event creator.

    Returns:
        ``rx.<name>`` when reflex exports the creator's function under its own
        name, as for ``rx.redirect``; None for another one defined by reflex,
        whose name is internal (``Toaster.send_toast`` for ``rx.toast``); else
        the function's qualified name, for an app's own creator.
    """
    fn = _creator_function(creator)
    if getattr(sys.modules.get("reflex"), fn.__name__, None) is creator:
        return f"rx.{fn.__name__}"
    package = fn.__module__.partition(".")[0]
    if package == "reflex" or package.startswith(("reflex_base", "reflex_components_")):
        return None
    return fn.__qualname__


def _is_mistaken_event(value: Any) -> bool:
    """Whether a value can only be an event its handler failed to reference or call.

    Args:
        value: The value a handler returned.

    Returns:
        True for ``self.handler`` (meant ``type(self).handler``), for a state
        method left undecorated by explicit event handler mode, and for an
        uncalled event creator such as ``rx.redirect``.
    """
    return callable(value) and (
        getattr(value, _UNDECORATED_STATE_METHOD_MARKER, False) is True
        or _is_bound_event_handler(value)
        or _is_event_creator(value)
    )


def _is_invalid_result(value: Any) -> bool:
    """Whether a return value ``_is_event_like`` rejects is a bug rather than a result.

    Args:
        value: The value a handler returned.

    Returns:
        True for a coroutine that was never awaited, a mistaken event, and a
        sequence that holds an event (mixed with other values), a coroutine or
        a mistaken event.
    """
    if inspect.iscoroutine(value) or _is_mistaken_event(value):
        return True
    if not is_non_string_sequence(value):
        return False
    try:
        return any(
            isinstance(e, _EVENT_LIKE_TYPES)
            or inspect.iscoroutine(e)
            or _is_mistaken_event(e)
            for e in value
        )
    except TypeError:
        return False


def _is_result(value: Any) -> bool:
    """Whether a value a handler yielded or returned is a result rather than events.

    Shared by yields and return values: None is a plain delta flush, an event
    or a non-empty sequence of events chains, and what ``_is_invalid_result``
    calls a bug (an unawaited coroutine, a mistaken event like
    ``self.handler``, events mixed with other values) raises once it reaches
    ``_check_valid_yield``. Anything else, an empty sequence included (a
    result such as no search hits, not an empty chain), is a result.

    Args:
        value: The value a handler yielded or returned.

    Returns:
        True if the value is a result.
    """
    if value is None:
        return False
    if _is_event_like(value):
        return _is_empty_sequence(value)
    return not _is_invalid_result(value)


def _check_valid_yield(events: Any, handler_name: str = "unknown") -> Any:
    """Check if the events yielded are valid. They must be EventHandlers or EventSpecs.

    Args:
        events: The events to be checked.
        handler_name: The name of the handler that yielded the events, used for error messages.

    Returns:
        The events as they are if valid.

    Raises:
        TypeError: If any of the events are not valid.
    """
    if events is None or _is_event_like(events):
        return events

    if not is_non_string_sequence(events):
        events = [events]

    for e in events:
        if inspect.iscoroutine(e):
            # Nothing awaits it after the TypeError below, which already names
            # the mistake: closed, it does not also warn that it was never awaited.
            e.close()

    msg = (
        f"Your handler {handler_name} must only return/yield: None, Events or other EventHandlers referenced by their class (i.e. using `type(self)` or other class references),"
        " or a result value; not events mixed with other values, nor coroutines it did not await."
        f" Returned events of types {', '.join(map(str, map(type, events)))!s}."
    )
    if creators := [
        e
        for e in events
        if callable(e) and not isinstance(e, _EVENT_LIKE_TYPES) and _is_event_creator(e)
    ]:
        refs = [_creator_reference(c) for c in creators]
        msg += f" Did you mean to call {'it' if len(creators) == 1 else 'them'}" + (
            "?" if None in refs else f": {', '.join(f'{r}(...)' for r in refs)}?"
        )
    for e in events:
        if getattr(e, _UNDECORATED_STATE_METHOD_MARKER, False) is True:
            msg += (
                f" {e.__qualname__} is not an event handler. "
                f"{_UNDECORATED_STATE_METHOD_HINT}"
            )
    raise TypeError(msg)


def _transform_set_arg(
    value: list, origin: type[set | frozenset], hinted_args: Any
) -> set | frozenset | list:
    """Build the set or frozenset an argument is annotated with from its array.

    Args:
        value: The received array.
        origin: set or frozenset.
        hinted_args: The type hint for the argument.

    Returns:
        The set, or the array unchanged when its elements stay unhashable.
    """
    try:
        return origin(value)
    except TypeError:
        pass
    # Arrays and objects are unhashable until the element hint turns them into
    # tuples, frozensets or dataclasses.
    (element_hint,) = get_args(hinted_args) or (Any,)
    try:
        return origin([_transform_event_arg(x, element_hint) for x in value])
    except (TypeError, ValueError):
        return value


def _is_event_callback_hint(hint: Any) -> bool:
    """Check whether a payload annotation explicitly describes an event callback.

    Args:
        hint: The annotation, with any optional wrapper removed.

    Returns:
        Whether to treat the argument as a callback rather than ordinary data.
    """
    if types.is_union(hint):
        return all(_is_event_callback_hint(arg) for arg in get_args(hint))
    return (get_origin(hint) or hint) in (EventSpec, EventCallback)


@dataclasses.dataclass(frozen=True, eq=False, kw_only=True)
class _CallbackData(Var):
    """Keep bound JSON available to Python when its JS expression uses JSON.parse."""

    _value: dict | list

    def _decode(self) -> dict | list:
        """Return the bound data for a backend event.

        Returns:
            The original dictionary or list.
        """
        return self._value


def _callback_arg(value: Any) -> Var:
    """Bind browser data without interpreting object keys or Var markup.

    Args:
        value: A JSON value received from the browser.

    Returns:
        A value usable in backend events and generated browser callbacks.
    """
    encoded = json.dumps(value)
    if isinstance(value, (dict, list)):
        # JS object literals treat __proto__ as a prototype setter at any depth.
        quoted = json.dumps(encoded).replace("<", "\\u003c")
        return _CallbackData(_js_expr=f"JSON.parse({quoted})", _value=value)
    return Var(_js_expr=encoded.replace("<", "\\u003c"))


class _EventCallbackSpec(EventSpec):
    """A browser callback that can bind its remaining arguments in stages."""

    __call__ = EventSpec.add_args


def _decode_event_callback(value: dict) -> _EventCallbackSpec:
    """Restore a browser event object as a partially bound, registered state event.

    Args:
        value: The callback emitted by ReflexEvent in the browser.

    Returns:
        The registered state event with its supplied arguments.

    Raises:
        ValueError: If the callback or its bound arguments are invalid.
    """
    name = value.get("name")
    if (
        not isinstance(name, str)
        or (registered := RegistrationContext.get().event_handlers.get(name)) is None
        or registered.handler.state is None
        or value.get("handler") is not None
    ):
        msg = (
            "An event callback argument must refer to a registered state event handler."
        )
        raise ValueError(msg)

    payload = value.get("payload", {})
    actions = value.get("event_actions", {})
    if (
        not isinstance(payload, dict)
        or not isinstance(actions, dict)
        or not all(isinstance(action, int) for action in actions.values())
    ):
        msg = f"Invalid payload or event actions for callback {name!r}."
        raise ValueError(msg)

    try:
        # Bind by the registered handler's parameter names, never by forwarding
        # arbitrary keys to the JavaScript callback generator.
        spec = registered.handler(**{
            key: _callback_arg(arg) for key, arg in payload.items()
        })
    except TypeError as exc:
        msg = f"Invalid bound arguments for event callback {name!r}."
        raise ValueError(msg) from exc
    return _EventCallbackSpec(
        handler=spec.handler,
        args=spec.args,
        client_handler_name=spec.client_handler_name,
        event_actions=actions,
    )


def _transform_event_arg(value: Any, hinted_args: Any) -> Any:
    """Transform an event argument based on its type hint.

    Args:
        value: The value to transform.
        hinted_args: The type hint for the argument.

    Returns:
        The transformed value.

    Raises:
        ValueError: If a string value is received for an int or float type and cannot be converted.
    """
    value = transform_form_data(value, hinted_args)
    if hinted_args is Any:
        return value
    if types.is_union(hinted_args):
        if value is None:
            return value
        hinted_args = types.value_inside_optional(hinted_args)
    if isinstance(value, dict) and _is_event_callback_hint(hinted_args):
        return _decode_event_callback(value)
    if isinstance(value, dict) and isinstance(hinted_args, type):
        # No class subclasses rx.Model before reflex.model is loaded, so never
        # import it (and SQLAlchemy with it) here, inside the event.
        model = getattr(sys.modules.get("reflex.model"), "Model", None)
        if model is not None and issubclass(hinted_args, model):
            # Remove non-fields from the payload
            model_fields = hinted_args.model_fields
            return hinted_args(**{
                key: value for key, value in value.items() if key in model_fields
            })
        if dataclasses.is_dataclass(hinted_args):
            return hinted_args(**value)
        if BaseModelV2 is not None and issubclass(hinted_args, BaseModelV2):
            return hinted_args.model_validate(value)
    if isinstance(value, list):
        origin = types.get_origin(hinted_args) or hinted_args
        if origin is tuple:
            return tuple(value)
        if origin is set or origin is frozenset:
            return _transform_set_arg(value, origin, hinted_args)
    if isinstance(hinted_args, type) and issubclass(hinted_args, Enum):
        try:
            return hinted_args(value)
        except ValueError:
            msg = f"Received an invalid enum value ({value}) for type {hinted_args}"
            raise ValueError(msg) from None
    if hinted_args is Decimal and type(value) in (int, float):
        # A Decimal is serialized as a number; its repr avoids float artifacts.
        return Decimal(repr(value))
    if (
        isinstance(value, str)
        and (deserializer := deserializers.get(hinted_args)) is not None
    ):
        try:
            return deserializer(value)
        except (ValueError, InvalidOperation):
            msg = f"Received a string value ({value}) but expected a {hinted_args}"
            raise ValueError(msg) from None
    return value


def _transform_event_payload(
    payload: Mapping[str, Any], type_hints: Mapping[str, Any]
) -> dict[str, Any]:
    """Transform an event payload based on the type hints of the handler.

    Args:
        payload: The event payload to transform.
        type_hints: The type hints for the handler's arguments.

    Returns:
        The transformed event payload.
    """
    transformed = {}
    for arg, value in payload.items():
        hinted_args = type_hints.get(arg, Any)
        try:
            transformed[arg] = _transform_event_arg(value, hinted_args)
        except Exception as ex:
            msg = f"Error transforming event argument '{arg}' with value '{value}' and type hint '{hinted_args}'"
            raise ValueError(msg) from ex
    return transformed


def _prepare_event_payload(
    handler: EventHandler, payload: Mapping[str, Any]
) -> dict[str, Any]:
    """Transform an event payload for a handler's annotations.

    Args:
        handler: The event handler.
        payload: The event payload.

    Returns:
        The transformed payload or, when it cannot be transformed, the original
        payload with any form data as a dict.
    """
    try:
        # Resolved hints are cached on the handler, empty for an unannotated one;
        # fall back for ones that were not resolvable at registration (None),
        # raising again if still unresolved.
        type_hints = handler._type_hints
        if type_hints is None:
            type_hints = types.get_type_hints(handler.fn)
        return _transform_event_payload(payload, type_hints)
    except Exception as ex:
        logger.warning(
            f"Error transforming event payload for handler {handler.fn.__qualname__}: {ex}"
        )
        return {arg: form_data_as_dict(value) for arg, value in payload.items()}


def _written_snapshot(root_state: BaseState) -> dict[tuple[str, str], Any]:
    """Capture the value of every dirty field in the tree, by identity.

    Args:
        root_state: The root of the state tree.

    Returns:
        The raw value of each dirty field of the root and its dirty substates,
        keyed by state and field name, plus each state's in-place change count
        under an empty field name. Comparing two snapshots with
        ``_written_since`` tells whether a field was assigned or changed in
        place in between.
    """
    snapshot: dict[tuple[str, str], Any] = {}
    stack = [root_state]
    while stack:
        state = stack.pop()
        cls = type(state)
        fields = cls.__fields__
        full_name = cls.get_full_name()
        snapshot[full_name, ""] = state._mutations
        for name in state.dirty_vars:
            if (field := fields.get(name)) is not None:
                snapshot[full_name, name] = field._get_raw(state)
        substates = state.substates
        stack.extend(substates[n] for n in state.dirty_substates if n in substates)
    return snapshot


def _written_since(
    before: dict[tuple[str, str], Any], after: dict[tuple[str, str], Any]
) -> bool:
    """Whether a field was assigned between two snapshots.

    Args:
        before: The earlier snapshot.
        after: The later snapshot.

    Returns:
        True if a field became dirty, holds a different object than before,
        or a state's in-place change count moved (its own object, so unequal
        counts are different objects too).
    """
    return before.keys() != after.keys() or any(
        before[key] is not value for key, value in after.items()
    )


async def _route_events(ctx: EventContext, events: Sequence[Event]) -> None:
    """Emit frontend events to the client and queue backend events.

    Events whose name starts with ``_`` are frontend-only specs (e.g.
    ``_redirect``, ``_call_function``) with no registered backend handler.

    Args:
        ctx: The event context to emit/enqueue through.
        events: The events to route.
    """
    frontend_events: list[Event] = []
    backend_events: list[Event] = []
    for ev in events:
        if ev.name.startswith("_"):
            frontend_events.append(ev)
        else:
            backend_events.append(ev)
    if frontend_events:
        await ctx.emit_event(*frontend_events)
    if backend_events:
        await ctx.enqueue(*backend_events)


async def _resolve_delta(
    ctx: EventContext, root_state: BaseState
) -> Mapping[str, Mapping[str, Any]]:
    """Resolve the tree's pending changes into a delta and clean the tree.

    The clean deliberately runs after resolution: the SharedState fan-out
    captures its dirty vars at clean time, and resolving the delta is what
    re-marks linked vars through the patch machinery, so cleaning earlier
    would fan out a stale set (see tests/integration/test_linked_state.py).

    Args:
        ctx: The active event context.
        root_state: The locked root of the state tree.

    Returns:
        The delta, empty when nothing changed.
    """
    try:
        # Resolving suspends on async computed vars. While inline runs
        # exist (this one included) or tasks share the lock, a sibling
        # can assign a field meanwhile, after the delta was snapshotted;
        # the clean below would drop that value unsent, so pick late
        # assignments up until none happened during the resolve. A plain
        # event has neither and skips this. The clean runs before the emit:
        # a write during the emit's await re-dirties its field instead
        # of being cleaned, and the next flush sends it.
        concurrent = bool(ctx.inline_tasks or ctx.state_locks.sharers)
        seen = _written_snapshot(root_state) if concurrent else {}
        delta = await root_state._get_resolved_delta()
        while concurrent and _written_since(
            seen, written := _written_snapshot(root_state)
        ):
            seen = written
            for name, late in (await root_state._get_resolved_delta()).items():
                delta[name] = {**delta.get(name, {}), **late}
    finally:
        root_state._clean()
    return delta


async def _process_middleware(
    ctx: EventContext, state: BaseState, event: Event
) -> bool:
    """Pass an event through the middleware before its handler runs.

    A middleware blocks the event by returning an update, which is sent on in
    the handler's place.

    Args:
        ctx: The event context, carrying the middleware.
        state: The locked state the event runs against.
        event: The event about to run.

    Returns:
        Whether a middleware blocked the event.
    """
    if (
        ctx.middleware is None
        or (update := await ctx.middleware._preprocess(state, event)) is None
    ):
        return False
    if update.delta:
        await ctx.emit_delta(update.delta)
    if update.events:
        await _route_events(ctx, update.events)
    return True


async def chain_updates(
    events: Any,
    handler_name: str,
    root_state: BaseState | None = None,
    request_id: str | None = None,
) -> None:
    """Emit a delta to the frontend, then chain yielded events or emit a yielded result.

    Check for validitity and convert the EventSpec into qualified Event objects
    to be queued against the current EventContext.

    Args:
        events: Whatever the handler yielded. A result value (see `_is_result`)
            is sent to the frontend request it answers, or dropped without one;
            `_check_valid_yield` raises TypeError for events mixed with other
            values and for coroutines.
        handler_name: The name of the handler that yielded the events, used for error messages.
        root_state: The root state of the app, no delta emitted if omitted.
        request_id: The frontend's id for the request whose handler yielded,
            if a result should be sent to it.
    """
    ctx = EventContext.get()

    # Emit deltas first, so any frontend events are processed with the latest
    # state and a result follows the changes made before it.
    delta = await _resolve_delta(ctx, root_state) if root_state is not None else None
    if _is_result(events):
        if request_id is not None:
            # One message: the record follows the changes made before it.
            await ctx.emit_result(_value_record(request_id, events), delta=delta)
            return
        events = None
    if delta:
        await ctx.emit_delta(delta)

    # Convert valid EventHandler and EventSpec into Event
    if events is not None and (
        fixed_events := Event.from_event_type(
            _check_valid_yield(events, handler_name=handler_name),
        )
    ):
        await _route_events(ctx, fixed_events)


async def _flush_failed_handler(root_state: BaseState, handler_name: str) -> None:
    """Send the writes a cancelled or failing handler made after its last yield.

    The next handler's delta does not carry them when it loads a fresh copy of
    the state, as redis does. Without a pending write there is nothing to send,
    which also covers a handler whose own delta failed: that delta already
    cleaned the state. A flush failure is logged, so the handler's own
    exception stays the one that propagates.

    Args:
        root_state: The locked root state of the handler.
        handler_name: The name of the handler, used for error messages.
    """
    if not root_state.dirty_vars and not root_state.dirty_substates:
        return
    try:
        await chain_updates(None, root_state=root_state, handler_name=handler_name)
    except Exception:
        logger.exception(f"Error flushing delta after handler {handler_name} failed:")


def ensure_locked(state: BaseState, root_state: BaseState | None) -> BaseState | None:
    """The root to flush deltas from, only while the state lock is held.

    Foreground handlers pass the locked root in. A background handler
    yielding from inside ``async with self`` is suspended while its event
    context still holds the lock, so flushing its root keeps the documented
    ordering: deltas reach the frontend before the yielded event. Outside the
    block there is no lock, and flushing there is the unlocked snapshot/clean
    that discards concurrent writes. Evaluated per yield: a generator can move
    between inside and outside the block.

    Args:
        state: The state the handler runs against.
        root_state: The locked root passed by foreground callers, if any.

    Returns:
        The root state to flush, or None when the lock is not held.
    """
    if root_state is not None:
        return root_state
    root = state._get_root_state()
    return root if EventContext.get().state_locks.holds(root) else None


def _client_context(spec: EventSpec) -> EventContext:
    """Get the active EventContext of a client, to await an event spec in.

    Args:
        spec: The awaited event spec.

    Returns:
        The active EventContext.

    Raises:
        EventHandlerTypeError: If there is no active EventContext for a
            client (outside an event handler and ``app.modify_state``).
    """
    try:
        ctx = EventContext.get()
    except LookupError:
        ctx = None
    # The event processor's root context, which every request to the app
    # carries, belongs to no client: running there would share one state
    # between every caller.
    if ctx is None or not ctx.token:
        msg = (
            f"Event handler `{format_event_handler(spec.handler)}` can only be "
            "awaited from an event handler or inside `app.modify_state`; use it "
            "as an event trigger or yield it instead."
        )
        raise EventHandlerTypeError(msg)
    return ctx


async def _await_browser_call(spec: _BrowserCallSpec) -> Any:
    """Run a script in the client's browser and wait for its result.

    This is what awaiting ``rx.call_script``, ``rx.call_function`` or
    ``rx.run_script`` does.

    Args:
        spec: The spec of the ``_call_script`` or ``_call_function`` event.

    Returns:
        The script's result.

    Raises:
        EventHandlerTypeError: If there is no active EventContext for a
            client, the state lock is held, which would hold up every other
            event of the client until the browser answers, or the event also
            has a result callback.
        BrowserDisconnectedError: If no frontend is attached to the app.
    """
    ctx = _client_context(spec)
    event = spec._to_event(ctx.router_data)
    if ctx.locked_root is not None:
        msg = (
            f"`{event.name}` cannot be awaited while the state lock is held, as "
            "every other event of this tab would wait for the browser's answer; "
            "await it in a background event handler, outside `async with self`."
        )
        raise EventHandlerTypeError(msg)
    if event.payload["callback"] is not None:
        msg = (
            f"`{event.name}` was given a callback and awaited; pass either "
            "callback= or await its result, not both."
        )
        raise EventHandlerTypeError(msg)
    if ctx.call_frontend_impl is None:
        msg = (
            f"`{event.name}` cannot run in a browser: the app is running "
            "without a frontend connection (for example in a test, or a "
            "process that runs only the backend), so no tab can return a "
            "result. Await browser scripts in handlers triggered from a page "
            "of the running app, and catch BrowserDisconnectedError where no "
            "page may be connected."
        )
        raise BrowserDisconnectedError(msg)
    timeout = spec.timeout
    if isinstance(timeout, Unset):
        timeout = get_config().browser_call_timeout
    return await ctx.call_frontend_impl(ClientToken(ctx.token), event, timeout)


async def execute_event_inline(spec: EventSpec) -> Any:
    """Run the event a spec describes from inside the active EventContext.

    This is what awaiting an EventHandler or EventSpec does. While the current
    task holds the token's state lock (a foreground handler, ``async with
    self`` in a background handler, ``app.modify_state``), the handler runs
    inline on the locked state tree under the caller's context: its yields
    emit deltas and the events it yields chain under the caller's event. With
    no lock held, the event is enqueued and its future awaited.

    Args:
        spec: The event spec to execute.

    Returns:
        The handler's return value.

    Raises:
        EventHandlerTypeError: If there is no active EventContext for a
            client (outside an event handler and ``app.modify_state``), the
            spec is a frontend-only or upload event, or a background handler
            is awaited while the state lock is held (which would deadlock).
    """
    ctx = _client_context(spec)
    event = spec._to_event(ctx.router_data)
    name = event.name
    if spec.client_handler_name:
        msg = f"Upload event `{name}` cannot be awaited; use it as an event trigger."
        raise EventHandlerTypeError(msg)
    registered = RegistrationContext.get().event_handlers.get(name)
    if registered is None:
        msg = (
            f"`{name}` is a frontend-only event, so it cannot be awaited; "
            "yield or return it instead."
        )
        raise EventHandlerTypeError(msg)
    handler = registered.handler
    root_state = ctx.locked_root
    if root_state is None:
        (future,) = await ctx.enqueue(event)
        # An exception the event raises is delivered here, like the inline
        # call's, so it is this caller's to catch or to fail with.
        future.awaited = True
        return await future
    if handler.is_background:
        msg = (
            f"Background event handler `{name}` cannot be awaited while the "
            "state lock is held, as it would wait for that lock; yield it instead."
        )
        raise EventHandlerTypeError(msg)
    # The lock stays held until this run is done, even if the task that
    # started it finishes first. Registered before the first await, so a
    # task that starts while the lock is held is always seen by its release.
    # A nested inline run on an already registered task leaves the outer
    # run's registration in place.
    task = asyncio.current_task()
    if task is None or task in ctx.inline_tasks:
        # Nothing to register here, and nothing to unregister after.
        task = None
    else:
        ctx.inline_tasks.add(task)
    try:
        # Inside the registered run, so the lock stays held while a
        # middleware awaits.
        if await _process_middleware(ctx, root_state, event):
            return None
        substate = await root_state.get_state(registered.states[0])
        return await process_event(
            handler=handler,
            payload=event.payload,
            state=substate,
            root_state=root_state,
        )
    finally:
        if task is not None:
            ctx.inline_tasks.discard(task)


async def process_event(
    handler: EventHandler,
    payload: dict,
    state: BaseState,
    root_state: BaseState | None,
    request_id: str | None = None,
) -> Any:
    """Process event.

    Args:
        handler: EventHandler to process.
        payload: The event payload.
        state: State to process the handler.
        root_state: The root state of the app, used for emitting deltas. Pass
            None when the caller does not hold the state lock (background
            tasks): computing and cleaning a delta on an unlocked root races
            concurrent events on a shared state tree, and background state
            changes are emitted by the ``async with self`` context exits
            instead.
        request_id: The frontend's id for the request this run answers, to
            send the values the handler yields to. Only the event processor's
            top-level run passes it: a handler awaited inline shares its
            caller's context, and its values are not the caller's.

    Returns:
        The handler's return value, None when it returned nothing or events
        (which are chained instead).

    Raises:
        ValueError: If a string value is received for an int or float type and cannot be converted.
    """
    fn = handler.fn
    handler_name = fn.__qualname__
    payload = _prepare_event_payload(handler, payload)

    # Handle async functions.
    if handler._is_coroutine_function:
        events = await fn(state, **payload)

    # Handle regular functions.
    else:
        events = fn(state, **payload)
    # Handle async generators.
    if inspect.isasyncgen(events):
        async for event in events:
            await chain_updates(
                event,
                root_state=ensure_locked(state, root_state),
                handler_name=handler_name,
                request_id=request_id,
            )
        events = None

    # Handle regular generators.
    elif inspect.isgenerator(events):
        try:
            while True:
                await chain_updates(
                    next(events),
                    root_state=ensure_locked(state, root_state),
                    handler_name=handler_name,
                    request_id=request_id,
                )
        except StopIteration as si:
            # the "return" value of the generator is not available
            # in the loop, we must catch StopIteration to access it
            events = si.value

    # The return value is the result (resolving the event's future) or events
    # to chain; an invalid one raises in chain_updates after the delta flush.
    is_result = _is_result(events)
    flush_root = ensure_locked(state, root_state)
    if request_id is None or flush_root is None:
        await chain_updates(
            None if is_result else events,
            root_state=flush_root,
            handler_name=handler_name,
        )
        return events if is_result else None
    # Returned events are validated before anything is sent: an invalid one
    # raises here, and the caller flushes the failed handler's changes.
    chained = (
        None
        if is_result or events is None
        else Event.from_event_type(_check_valid_yield(events, handler_name))
    )
    # The final flush carries the completion record, so finishing the request
    # costs no message of its own: sent separately, it cut throughput by a
    # third under load. The request does not wait for the events it chains.
    ctx = EventContext.get()
    # The inline runs the handler started and the tasks sharing its lock still
    # change the locked tree: the request completes once they are done, as the
    # lock release would wait. Yield once first, so one scheduled right before
    # returning registers.
    await asyncio.sleep(0)
    await ctx._finish_inline_tasks()
    await ctx.emit_result(
        _done_record(request_id, events if is_result else None),
        delta=await _resolve_delta(ctx, flush_root),
    )
    ctx.mark_result_sent()
    if chained:
        await _route_events(ctx, chained)
    return events if is_result else None


class BaseStateEventProcessor(EventProcessor):
    """Event processor for BaseState-derived states.

    This processor is used to process events for BaseState-derived states, and
    is responsible for maintaining the event queue and emitting deltas to the
    frontend.
    """

    @staticmethod
    async def _rehydrate_snapshot(root_state: State) -> None:
        """Send hydration data, finishing hydration when no page is available.

        Args:
            root_state: The root state to rehydrate.
        """
        from reflex.state import State

        routeless = RouteVar.PATH not in root_state.router_data
        if routeless and root_state.is_hydrated:
            return
        await process_event(
            handler=State.event_handlers["hydrate"],
            payload={},
            state=root_state,
            root_state=root_state,
        )
        if routeless:
            await process_event(
                handler=State.event_handlers["set_is_hydrated"],
                payload={"value": True},
                state=root_state,
                root_state=root_state,
            )

    @functools.cached_property
    def _pending_hydrates(self) -> dict[str, dict[str, EventFuture]]:
        """Hydrations cancellable on disconnect, but never by a navigation.

        Returns:
            Pending hydration futures indexed by client token and transaction id.
        """
        return {}

    @functools.cached_property
    def _awaiting_hydrate(
        self,
    ) -> dict[str, dict[str, tuple[EventQueueEntry, RegisteredEventHandler]]]:
        """Client events set aside until their client hydrated its new state.

        Returns:
            The queue entries and their handlers indexed by client token, in
            arrival order by transaction id. A token remains present while its
            request is outstanding, even when every waiter was cancelled.
        """
        return {}

    @functools.cached_property
    def _connected_clients(self) -> set[str]:
        """Client tokens that hydrated on their connection and did not disconnect since.

        Only a hydrate adds a token: an event the client sent just before it
        disconnected can still arrive after ``_on_disconnect``, and must not
        wait for a hydrate that will not come.

        Returns:
            The client tokens.
        """
        return set()

    async def stop(self, graceful_shutdown_timeout: float | None = None) -> None:
        """Discard connection-specific hydration requests after shutdown.

        Args:
            graceful_shutdown_timeout: Seconds to allow for draining the queue.
        """
        await super().stop(graceful_shutdown_timeout)
        self._awaiting_hydrate.clear()
        self._connected_clients.clear()

    async def _await_client_hydrate(
        self, entry: EventQueueEntry, registered_handler: RegisteredEventHandler
    ) -> bool:
        """Set a client's event aside until the client hydrated its new state.

        A hydrate on the backend resets the browser storage vars (cookies,
        local and session storage), which only the client can send again. A
        connected client is asked to send its hydrate event, and the event is
        queued again once that hydrate runs.

        Args:
            entry: The queue entry of an event that found a new state, or that
                its client sent while earlier events wait.
            registered_handler: The registered handler for the event.

        Returns:
            Whether the event waits for the client's hydrate.
        """
        ctx = entry.ctx
        if (
            not entry._from_client
            or entry._waited_for_hydrate
            or ctx.emit_event_impl is None
            or ctx.token not in self._connected_clients
        ):
            return False
        request_needed = ctx.token not in self._awaiting_hydrate
        waiting = self._awaiting_hydrate.setdefault(ctx.token, {})
        waiting[ctx.txid] = (entry, registered_handler)
        self._futures[ctx.txid].add_done_callback(
            lambda _, txid=ctx.txid: waiting.pop(txid, None)
        )
        if request_needed:
            try:
                await ctx.emit_event(Event(name=CompileVars.REHYDRATE))
            except (Exception, asyncio.CancelledError):
                # A superseding event can cancel the send under the state lock.
                # Let the next event ask again instead of waiting for no reply.
                self._awaiting_hydrate.pop(ctx.token, None)
                raise
        return True

    def _resume_awaiting_hydrate(self, token: str, *, ask_again: bool = False) -> None:
        """Queue the events set aside for a client's hydrate again.

        They go right behind the client's running event, ahead of the events it
        sent later, and wait only once: one that still finds a new state is
        rehydrated on the backend.

        Args:
            token: The client token.
            ask_again: Whether the first one that still finds a new state asks
                the client for its hydrate again instead, as if it had not waited.
        """
        waiting = self._awaiting_hydrate.pop(token, None)
        if waiting is None:
            return
        token_queue = self._token_queues.get(token)
        position = 1
        for txid, (entry, registered_handler) in waiting.items():
            if (future := self._futures.get(txid)) is None or future.done():
                continue
            resumed = (
                entry
                if ask_again
                else dataclasses.replace(entry, _waited_for_hydrate=True)
            )
            if token_queue and not registered_handler.handler.is_background:
                token_queue.insert(position, (resumed, registered_handler))
                position += 1
            elif (holding := self._tasks.get(entry.ctx.txid)) is not None:
                # A disconnect while the event's own task is still finishing:
                # _tasks tracks one task per txid, so queue it after that one.
                holding.add_done_callback(
                    functools.partial(self._queue_resumed, resumed)
                )
            else:
                self._queue_resumed(resumed)

    def _queue_resumed(
        self, entry: EventQueueEntry, _task: asyncio.Task | None = None
    ) -> None:
        """Put an event that waited for its client's hydrate back on the queue.

        Args:
            entry: The resumed queue entry.
            _task: The finished task that held the entry, when called back by it.
        """
        if self._queue is not None:
            self._queue.put_nowait(entry)

    @contextlib.asynccontextmanager
    async def _asking_again_if_hydrate_fails(
        self,
        token: str,
        waiting: dict[str, tuple[EventQueueEntry, RegisteredEventHandler]],
    ) -> AsyncIterator[None]:
        """Have the events waiting for a client's hydrate ask again if it fails before resuming them.

        A hydrate whose state fails to load, as in a Redis outage, or that is
        cancelled first resumes none of them, and the client sends no other
        unless asked: its later events would join them without asking, and wait
        until the client reconnects.

        Args:
            token: The client token of the hydrate.
            waiting: The events waiting for it when it started.

        Yields:
            Control while the hydrate runs.
        """
        try:
            yield
        except (Exception, asyncio.CancelledError):
            # Resuming them pops the entry, and a later request makes a new one.
            if self._awaiting_hydrate.get(token) is waiting:
                self._resume_awaiting_hydrate(token, ask_again=True)
            raise

    async def enqueue(
        self,
        token: str,
        event: Event,
        ev_ctx: EventContext | None = None,
        *,
        request_id: str | None = None,
        session_token: SessionToken | MISSING_TYPE | None = dataclasses.MISSING,
        _from_client: bool = False,
    ) -> EventFuture:
        """Enqueue an event to be processed.

        Args:
            token: The client token associated with the event.
            event: The event to be enqueued.
            ev_ctx: The event context to use for this event.
            request_id: The frontend's id for the event, so the values its
                handler yields or returns are sent back to the caller.
            session_token: The session authorizing the event, or omitted to inherit it.
            _from_client: Whether the connected client of ``token`` sent the event.

        Returns:
            An EventFuture that resolves to the result of the associated task.
        """
        if _from_client and event.name == CompileVars.REHYDRATE:
            # A frontend built before this request sends the frontend event it
            # does not know back, and no hydrate follows.
            self._resume_awaiting_hydrate(token)
            future = EventFuture(txid="")
            future.set_result(None)
            return future
        if _from_client and event.name in _hydrate_event_names():
            self._connected_clients.add(token)
        return await super().enqueue(
            token,
            event,
            ev_ctx,
            request_id=request_id,
            session_token=session_token,
            _from_client=_from_client,
        )

    async def _rehydrate(self, root_state: BaseState):
        """Rehydrate the state by calling the hydrate event handler.

        Args:
            root_state: The root state to rehydrate.
        """
        from reflex.event import Event
        from reflex.state import OnLoadInternalState, State

        if type(root_state) is not State:
            return

        # A backend-initiated event carries no route, nor does an upload's,
        # which only reports the backend url: without a page to load, every
        # one of them would rehydrate again.
        if RouteVar.PATH not in root_state.router_data:
            await self._rehydrate_snapshot(root_state)
            return

        ctx = EventContext.get()
        # Disconnect cancels this marker without cancelling the ordinary event.
        pending = EventFuture(txid=ctx.txid)
        self._pending_hydrates.setdefault(ctx.token, {})[pending.txid] = pending
        try:
            await self._rehydrate_snapshot(root_state)
            if pending.cancelled():
                return
            parent = self._futures[ctx.txid]
            first_child = len(parent.children)
            handler = OnLoadInternalState.event_handlers["on_load_internal"]
            await process_event(
                handler=handler,
                payload={},
                state=await root_state.get_state(OnLoadInternalState),
                root_state=root_state,
            )
            # Inline rehydration bypasses enqueue's page-load registration. Track
            # only its children so the ordinary event remains independent.
            load_event = Event(name=format_event_handler(handler))
            for index in range(first_child, len(parent.children)):
                child = parent.children[index]
                if pending.cancelled():
                    child.cancel()
                else:
                    self._supersede_previous(
                        token=ctx.token, event=load_event, tracked=child
                    )
        finally:
            self._forget_hydrate(ctx.token, pending)

    def _supersede_previous(
        self, *, token: str, event: Event, tracked: EventFuture
    ) -> bool:
        """Apply supersession, with a (re)connect obsoleting the pending page load.

        Enqueuing ``hydrate_and_load`` cancels the token's unfinished
        ``on_load_internal`` chain the way a navigation does, before the
        hydrate waits for the state lock that chain may hold. The hydrate is
        not registered as superseding itself: a navigation enqueued while it
        waits must not cancel the state snapshot it is about to send.

        Args:
            token: The client token associated with the event.
            event: The event being enqueued.
            tracked: The future of the event being enqueued.

        Returns:
            True if the event should be queued, False if it was dropped.
        """
        boot_name, on_load_name = _connect_supersedes()
        if event.name == boot_name:
            self._cancel_older_chains((on_load_name, token), tracked.root_gen)
            self._pending_hydrates.setdefault(token, {})[tracked.txid] = tracked
            tracked.add_done_callback(functools.partial(self._forget_hydrate, token))
        return super()._supersede_previous(token=token, event=event, tracked=tracked)

    def _forget_hydrate(self, token: str, future: EventFuture) -> None:
        """Stop tracking a completed hydration invocation.

        Its page-load descendants have their own supersession registration.

        Args:
            token: The client token.
            future: The completed hydration future.
        """
        if (pending := self._pending_hydrates.get(token)) is not None:
            pending.pop(future.txid, None)
            if not pending:
                del self._pending_hydrates[token]

    def _on_disconnect(self, token: str) -> None:
        """Cancel hydration and unfinished page-load chains for a disconnected client.

        Events that waited for the client's hydrate are queued again.

        Args:
            token: The disconnected client token.
        """
        super()._on_disconnect(token)
        _, on_load_name = _connect_supersedes()
        for future in self._pending_hydrates.pop(token, {}).values():
            future.cancel()
        for future in self._superseded.pop((on_load_name, token), {}).values():
            future.cancel()
        # No hydrate is coming from this connection any more.
        self._connected_clients.discard(token)
        self._resume_awaiting_hydrate(token)

    async def _execute_event(
        self, *, entry: EventQueueEntry, registered_handler: RegisteredEventHandler
    ) -> Any:
        """Execute the handler for a single event queue entry with full state management.

        The ``EventContext`` has already been set by ``_process_event_queue_entry``
        before this method is called.

        Args:
            entry: The event queue entry to process.
            registered_handler: The registered handler for the event.

        Returns:
            The handler's return value, which resolves the event's future.
        """
        ctx = entry.ctx
        event = entry.event
        # The context, not the event: a chained event carries none of its own
        # and inherits the producing view's through fork().
        router_data = ctx.router_data
        acquire_start = perf_counter() if otel.enabled else 0.0
        waiting = (
            self._awaiting_hydrate.get(ctx.token)
            if event.name in _hydrate_event_names()
            else None
        )
        # Get the state for the session exclusively. A regular handler shares
        # the lock with the tasks it starts, which it may be waiting for.
        async with (
            contextlib.nullcontext()
            if waiting is None
            else self._asking_again_if_hydrate_fails(ctx.token, waiting),
            ctx.modify_state(
                BaseStateToken(
                    ident=ctx.token,
                    cls=registered_handler.states[0],
                ),
                shared=not registered_handler.handler.is_background,
                event=entry.event,
            ) as state,
        ):
            if otel.enabled:
                otel.record_state_acquired(acquire_start, event)
            previous_router_data = state.router_data
            if self._awaiting_hydrate and event.name in _hydrate_event_names():
                # Under the lock, so the resumed events run after this hydrate.
                self._resume_awaiting_hydrate(ctx.token)
            # Compatibility hack rehydrate the state before processing this event.
            needs_to_rehydrate = (
                RouteVar.PATH not in previous_router_data
                and event.name not in _hydrate_event_names()
            )
            # A backend event, which no client hydrates for, may have routed the
            # new state since: the client's later events still wait behind its
            # earlier ones and its hydrate.
            if (
                needs_to_rehydrate or ctx.token in self._awaiting_hydrate
            ) and await self._await_client_hydrate(entry, registered_handler):
                return _REQUEUED

            # re-assign only when the value is set and different
            if router_data and previous_router_data != router_data:
                # only the router vars whose backing keys changed are rebuilt
                # and re-sent; session/headers stay put across navigations.
                merged_router_data = state._update_router_vars(
                    router_data, previous_router_data
                )
                # Store what it merged, not the payload, so a partial payload
                # does not drop the keys it omits. Only on a real change: the
                # assignment dirties router_data and marks the state touched.
                if merged_router_data != previous_router_data:
                    state.router_data = merged_router_data

            if await _process_middleware(ctx, state, event):
                return None

            # Get the event's substate.
            substate = await state.get_state(registered_handler.states[0])
            root_state = state._get_root_state()

            if needs_to_rehydrate:
                await self._rehydrate(root_state)

            # Process non-background events while holding the lock.
            if not registered_handler.handler.is_background:
                try:
                    return await process_event(
                        handler=registered_handler.handler,
                        payload=event.payload,
                        state=substate,
                        root_state=root_state,
                        request_id=ctx.request_id,
                    )
                except (Exception, asyncio.CancelledError):
                    await _flush_failed_handler(
                        root_state, registered_handler.handler.fn.__qualname__
                    )
                    raise
        # Otherwise drop the state lock and start processing the background task,
        # whose state is read-only until entered. No root_state: the lock is no
        # longer held, and
        # under a shared state tree (opportunistic locking, in-memory manager)
        # computing a delta here races whatever event holds the lock now -- a
        # foreground write landing between this task's dirty-var snapshot and
        # its _clean() would be discarded before any delta carries it. A
        # background task's own state changes are emitted (and cleaned) by its
        # `async with self` context exits, which re-acquire the lock.
        # Leave the tree loaded under the lock to the handler's state, which takes
        # its place in the reloaded tree on `async with self`. A manager like redis
        # loads a fresh tree for every lock, so these locals would pin an extra
        # copy for the whole task.
        del state, root_state
        handler_error: BaseException | None = None
        result = None
        try:
            result = await process_event(
                handler=registered_handler.handler,
                state=substate,
                payload=event.payload,
                root_state=None,
                request_id=ctx.request_id,
            )
        except BaseException as ex:
            handler_error = ex
            raise
        finally:
            if not ctx.state_locks.entered:
                # A handler that never entered `async with self` emitted nothing,
                # but every background event used to flush a delta (refreshing
                # uncached computed vars, and any dirty vars the preamble left,
                # like router_data). Preserve that, under the lock this time --
                # also when the handler raises, so the client gets the same
                # refresh regardless of how the task ended.
                try:
                    async with ctx.modify_state(
                        BaseStateToken(
                            ident=ctx.token,
                            cls=registered_handler.states[0],
                        ),
                        event=event,
                    ) as flush_state:
                        await chain_updates(
                            None,
                            root_state=flush_state._get_root_state(),
                            handler_name=registered_handler.handler.fn.__qualname__,
                        )
                except Exception:
                    if handler_error is None:
                        raise
                    # The handler's exception is the actionable one; log the
                    # flush failure instead of letting it mask the exception
                    # already propagating to the backend exception handler.
                    logger.exception(
                        "Error flushing delta after background handler "
                        f"{registered_handler.handler.fn.__qualname__} raised:"
                    )
        return result

    async def _handle_backend_exception(
        self, ex: Exception, ev_ctx: EventContext | None = None
    ) -> None:
        """Handle an exception raised during event processing by calling the backend exception handler if it exists.

        Args:
            ex: The exception that was raised.
            ev_ctx: The event context for the exception.
        """
        if self.backend_exception_handler is not None:
            if ev_ctx is not None:
                # Ensure the event context is set for the exception handler.
                EventContext.set(ev_ctx)
                if otel.enabled:
                    # Chain the handler's events under the failed event's span.
                    otel.attach_context(ev_ctx.otel_context)
            if events := self.backend_exception_handler(ex):
                await chain_updates(
                    events=events,
                    handler_name=self.backend_exception_handler.__qualname__,
                )


__all__ = [
    "BaseStateEventProcessor",
    "chain_updates",
    "execute_event_inline",
    "process_event",
]
