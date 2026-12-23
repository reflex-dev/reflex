"""Define event classes to connect the frontend and backend."""

import copy
import dataclasses
import inspect
import logging
import sys
import types
import warnings
from base64 import b64encode
from collections.abc import Callable, Generator, Mapping, Sequence
from functools import cache, cached_property, lru_cache, partial, wraps
from typing import (
    TYPE_CHECKING,
    Annotated,
    Any,
    ClassVar,
    Generic,
    Literal,
    NoReturn,
    Protocol,
    Self,
    TypeAlias,
    TypeVar,
    Union,
    get_args,
    get_origin,
    get_type_hints,
    overload,
)

from typing_extensions import (
    TypeAliasType,
    TypedDict,
    TypeVarTuple,
    Unpack,
    is_typeddict,
)

from reflex_base import constants
from reflex_base.components.field import BaseField
from reflex_base.config import _check_browser_call_timeout
from reflex_base.constants.compiler import CompileVars, Imports
from reflex_base.registry import RegistrationContext
from reflex_base.utils import console, format
from reflex_base.utils.decorator import once
from reflex_base.utils.exceptions import (
    EventFnArgMismatchError,
    EventHandlerArgTypeMismatchError,
    EventHandlerValueError,
    MissingAnnotationError,
)
from reflex_base.utils.types import (
    ArgsSpec,
    GenericType,
    Unset,
    is_non_string_sequence,
    is_optional,
    safe_issubclass,
    typehint_issubclass,
    value_inside_optional,
)
from reflex_base.vars import VarData
from reflex_base.vars.base import (
    Field,
    LiteralVar,
    ToOperation,
    Var,
    _operands,
    _owner_state,
)
from reflex_base.vars.function import (
    ENCODE_URI_COMPONENT,
    ArgsFunctionOperation,
    ArgsFunctionOperationBuilder,
    BuilderFunctionVar,
    FunctionArgs,
    FunctionStringVar,
    FunctionVar,
    VarOperationCall,
)
from reflex_base.vars.number import ternary_operation
from reflex_base.vars.object import ObjectVar
from reflex_base.vars.sequence import BackendUrlVar

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from reflex_components_core.core._upload import UploadChunkIterator, UploadFile

    from reflex.state import BaseState

    BASE_STATE = TypeVar("BASE_STATE", bound=BaseState)


@dataclasses.dataclass(
    init=True,
    frozen=True,
)
class Event:
    """An event that describes any state change in the app.

    Attributes:
        name: The event name.
        router_data: The routing data where event occurred.
        payload: The event payload.
    """

    name: str

    router_data: dict[str, Any] = dataclasses.field(default_factory=dict)

    payload: dict[str, Any] = dataclasses.field(default_factory=dict)

    @property
    def state_cls(self) -> "type[BaseState]":
        """The state class for the event."""
        substate_name = self.name.rpartition(".")[0]
        return RegistrationContext.get().base_states[substate_name]

    @classmethod
    def from_event_type(
        cls,
        events: "IndividualEventType | Sequence[IndividualEventType] | None",
        *,
        router_data: dict[str, Any] | None = None,
    ) -> "list[Event]":
        """Create a list of Events from event-like objects.

        Args:
            events: The event-like objects to create Events from.
            router_data: The routing data for the events.

        Returns:
            A list of Events created from the event-like objects.
        """
        # If the event handler returns nothing, return an empty list.
        if events is None:
            return []

        # Fix the events created by the handler.
        out = []
        for e in event_sequence(events):
            if callable(e) and getattr(e, "__name__", "") == "<lambda>":
                # A lambda was returned, assume the user wants to call it with no args.
                e = e()
            if isinstance(e, Event):
                # If the event is already an event, append it to the list.
                if router_data is not None and e.router_data != router_data:
                    out.append(
                        dataclasses.replace(e, router_data=e.router_data | router_data)
                    )
                else:
                    out.append(e)
                continue
            # Otherwise, create an event from the event spec.
            if isinstance(e, EventHandler):
                e = e()
            if not isinstance(e, EventSpec):
                msg = f"Unexpected event type, {type(e)}."
                raise ValueError(msg)
            out.append(e._to_event(router_data))

        return out


_EVENT_FIELDS: set[str] = {f.name for f in dataclasses.fields(Event)}
_EMPTY_EVENTS = LiteralVar.create([])
_EMPTY_EVENT_ACTIONS = LiteralVar.create({})

# Values of these types are safe to pass into an Event payload by reference:
# they are immutable and cannot be wrapped by a state-bound MutableProxy.
_IMMUTABLE_PAYLOAD_TYPES = (
    str,
    int,
    float,
    bool,
    bytes,
    frozenset,
    type(None),
)

# Exact-type fast path for the scalar scan below; isinstance against the
# _IMMUTABLE_PAYLOAD_TYPES tuple is ~5x slower per element.
_SCALAR_PAYLOAD_TYPES = frozenset(_IMMUTABLE_PAYLOAD_TYPES)


class _PayloadCycleError(Exception):
    """Internal: a payload container references itself."""


def _detach_state_proxies(value: Any) -> Any:
    """Detach state-bound proxies from an event payload value.

    Subtrees containing no proxies are passed through by reference. Mutable
    values that are not plain containers are deep-copied whole, as before:
    this covers state-bound MutableProxy values (whose exact type is never a
    plain container type, and whose ``__deepcopy__`` unwraps the proxy and
    snapshots the wrapped data) as well as opaque objects that may reference
    proxies internally.

    Args:
        value: The decoded payload value to detach.

    Returns:
        The value with every state-bound proxy replaced by a detached copy.
    """
    try:
        return _scan_detach(value, {}, set())
    except _PayloadCycleError:
        # Self-referential containers: deepcopy preserves cycles via its memo.
        return copy.deepcopy(value)


def _scan_detach(value: Any, memo: dict[int, Any], active: set[int]) -> Any:
    """Recursive copy-on-write scan behind ``_detach_state_proxies``.

    Args:
        value: The payload value (or subtree) to detach.
        memo: Deepcopy memo shared across one payload argument, preserving
            aliasing between the copied subtrees of that argument.
        active: ids of the containers on the current descent path, used to
            detect self-referential payloads.

    Returns:
        The value with every state-bound proxy replaced by a detached copy.

    Raises:
        _PayloadCycleError: If a container references itself.
    """
    cls = type(value)
    if cls in _SCALAR_PAYLOAD_TYPES:
        return value
    # A state proxy's exact type is never a plain container type.
    if cls is list or cls is tuple:
        value_id = id(value)
        if value_id in active:
            raise _PayloadCycleError
        active.add(value_id)
        try:
            copied = None
            for index, item in enumerate(value):
                detached = (
                    item
                    if type(item) in _SCALAR_PAYLOAD_TYPES
                    else _scan_detach(item, memo, active)
                )
                if copied is None:
                    if detached is item:
                        continue
                    copied = list(value[:index])
                copied.append(detached)
        finally:
            active.discard(value_id)
        if copied is None:
            return value
        return cls(copied) if cls is tuple else copied
    if cls is dict:
        value_id = id(value)
        if value_id in active:
            raise _PayloadCycleError
        active.add(value_id)
        try:
            replacements = None
            for key, item in value.items():
                if type(item) in _SCALAR_PAYLOAD_TYPES:
                    continue
                detached = _scan_detach(item, memo, active)
                if detached is not item:
                    if replacements is None:
                        replacements = {}
                    replacements[key] = detached
        finally:
            active.discard(value_id)
        if replacements is None:
            return value
        copied_dict = dict(value)
        copied_dict.update(replacements)
        return copied_dict
    if isinstance(value, _IMMUTABLE_PAYLOAD_TYPES):
        # Subclasses of the immutable scalar types.
        return value
    if cls is set:
        # Set members are hashable, so they cannot be mutable-container
        # proxies; only opaque hashable objects need the copy fallback.
        if all(type(item) in _SCALAR_PAYLOAD_TYPES for item in value):
            return value
        return copy.deepcopy(value, memo)
    # State proxy or other opaque mutable object: snapshot it. A proxy's
    # __deepcopy__ unwraps it, detaching the copy from the state.
    return copy.deepcopy(value, memo)


BACKGROUND_TASK_MARKER = "_reflex_background_task"
SUPERSEDES_MARKER = "_reflex_supersedes"
EVENT_ACTIONS_MARKER = "_rx_event_actions"
_UNDECORATED_STATE_METHOD_MARKER = "_rx_undecorated_state_method"
# How to fix a reference to an undecorated state method; ends its error.
_UNDECORATED_STATE_METHOD_HINT = (
    "Decorate it with `@rx.event`: with `state_explicit_event_handlers` enabled, "
    "undecorated methods stay plain methods. "
    "See https://reflex.dev/docs/events/events-overview/#explicit-event-handlers"
)
UPLOAD_FILES_CLIENT_HANDLER = "uploadFiles"

# Payload key listing the names of the extra bound handler args in an upload
# event. Uploads use a REST endpoint instead of the socket; the args stay flat
# (so event-arg validation still sees them) and this manifest tells the client
# uploadFiles handler which ones to forward, without it hardcoding the reserved
# upload keys. Kept in sync with the matching literal in the web template.
UPLOAD_EVENT_ARG_NAMES_KEY = "__reflex_event_arg_names"


def _handler_name(handler: "EventHandler") -> str:
    """Get a stable fully qualified handler name for errors.

    Args:
        handler: The handler to name.

    Returns:
        The fully qualified handler name.
    """
    if handler.state is not None:
        return f"{handler.state.get_full_name()}.{handler.fn.__name__}"
    return handler.fn.__qualname__


def resolve_upload_handler_param(handler: "EventHandler") -> tuple[str, Any]:
    """Validate and resolve the UploadFile list parameter for a handler.

    Args:
        handler: The event handler to inspect.

    Returns:
        The parameter name and annotation for the upload file argument.

    Raises:
        UploadTypeError: If the handler is a background task.
        UploadValueError: If the handler does not accept ``list[rx.UploadFile]``.
    """
    from reflex_components_core.core._upload import UploadFile

    from reflex_base.utils.exceptions import UploadTypeError, UploadValueError

    handler_name = _handler_name(handler)
    if handler.is_background:
        msg = (
            f"@rx.event(background=True) is not supported for upload handler "
            f"`{handler_name}`."
        )
        raise UploadTypeError(msg)

    for name, annotation in handler._get_type_hints().items():
        if name == "return" or get_origin(annotation) is not list:
            continue
        args = get_args(annotation)
        if len(args) == 1 and typehint_issubclass(args[0], UploadFile):
            return name, annotation

    msg = (
        f"`{handler_name}` handler should have a parameter annotated as "
        "list[rx.UploadFile]"
    )
    raise UploadValueError(msg)


def resolve_upload_chunk_handler_param(handler: "EventHandler") -> tuple[str, type]:
    """Validate and resolve the UploadChunkIterator parameter for a handler.

    Args:
        handler: The event handler to inspect.

    Returns:
        The parameter name and annotation for the iterator argument.

    Raises:
        UploadTypeError: If the handler is not a background task.
        UploadValueError: If the handler does not accept an UploadChunkIterator.
    """
    from reflex_components_core.core._upload import UploadChunkIterator

    from reflex_base.utils.exceptions import UploadTypeError, UploadValueError

    handler_name = _handler_name(handler)
    if not handler.is_background:
        msg = f"@rx.event(background=True) is required for upload_files_chunk handler `{handler_name}`."
        raise UploadTypeError(msg)

    for name, annotation in handler._get_type_hints().items():
        if name == "return":
            continue
        if annotation is UploadChunkIterator:
            return name, annotation

    msg = (
        f"`{handler_name}` handler should have a parameter annotated as "
        "rx.UploadChunkIterator"
    )
    raise UploadValueError(msg)


@dataclasses.dataclass(
    init=True,
    frozen=True,
    kw_only=True,
)
class EventActionsMixin:
    """Mixin for DOM event actions.

    Attributes:
        event_actions: Whether to `preventDefault` or `stopPropagation` on the event.
    """

    event_actions: dict[str, bool | int] = dataclasses.field(default_factory=dict)

    @property
    def stop_propagation(self) -> Self:
        """Stop the event from bubbling up the DOM tree.

        Returns:
            New EventHandler-like with stopPropagation set to True.
        """
        return dataclasses.replace(
            self,
            event_actions={**self.event_actions, "stopPropagation": True},
        )

    @property
    def prevent_default(self) -> Self:
        """Prevent the default behavior of the event.

        Returns:
            New EventHandler-like with preventDefault set to True.
        """
        return dataclasses.replace(
            self,
            event_actions={**self.event_actions, "preventDefault": True},
        )

    def throttle(self, limit_ms: int) -> Self:
        """Throttle the event handler.

        Args:
            limit_ms: The time in milliseconds to throttle the event handler.

        Returns:
            New EventHandler-like with throttle set to limit_ms.
        """
        return dataclasses.replace(
            self,
            event_actions={**self.event_actions, "throttle": limit_ms},
        )

    def debounce(self, delay_ms: int) -> Self:
        """Debounce the event handler.

        Args:
            delay_ms: The time in milliseconds to debounce the event handler.

        Returns:
            New EventHandler-like with debounce set to delay_ms.
        """
        return dataclasses.replace(
            self,
            event_actions={**self.event_actions, "debounce": delay_ms},
        )

    @property
    def temporal(self) -> Self:
        """Do not queue the event if the backend is down.

        Returns:
            New EventHandler-like with temporal set to True.
        """
        return dataclasses.replace(
            self,
            event_actions={**self.event_actions, "temporal": True},
        )


@cache
def _on_owner(fn: Callable, state: type) -> Callable:
    """Wrap an inherited event handler function to run on the ancestor declaring it.

    The ancestor is found when called, as entering the state may have reloaded
    its tree since the handler was accessed. The wrapper is the same kind of
    function as the handler, with its name.

    Args:
        fn: The handler function.
        state: The state class declaring the handler.

    Returns:
        A function taking the state the handler was accessed on as ``self``.
    """
    if inspect.iscoroutinefunction(fn):

        async def on_owner_co(self: Any, *args: Any, **kwargs: Any) -> Any:
            return await fn(_owner_state(self, state), *args, **kwargs)

        on_owner = on_owner_co
    elif inspect.isasyncgenfunction(fn):

        async def on_owner_gen(self: Any, *args: Any, **kwargs: Any) -> Any:
            async for value in fn(_owner_state(self, state), *args, **kwargs):
                yield value

        on_owner = on_owner_gen
    elif inspect.isgeneratorfunction(fn):

        def on_owner_sync_gen(self: Any, *args: Any, **kwargs: Any) -> Any:
            # The value a generator handler returns is an event to run, too.
            return (yield from fn(_owner_state(self, state), *args, **kwargs))  # noqa: B901

        on_owner = on_owner_sync_gen
    else:

        def on_owner_fn(self: Any, *args: Any, **kwargs: Any) -> Any:
            return fn(_owner_state(self, state), *args, **kwargs)

        on_owner = on_owner_fn
    return wraps(fn)(on_owner)


# Set on the stand-in a background handler binds to on a state instance, so a
# returned or yielded `self.background_handler` is recognized as a mistake.
_BOUND_BACKGROUND_TASK_MARKER = "_reflex_bound_background_task"


def _no_chain_background_task(state: "BaseState", fn: Callable) -> Callable:
    """Protect against directly chaining a background task from another event handler.

    Args:
        state: The state instance the background task is bound to.
        fn: The background task coroutine function / generator.

    Returns:
        A compatible coroutine function / generator that raises a runtime error.

    Raises:
        TypeError: If the background task is not async.
    """
    name = fn.__name__
    call = f"{type(state).__name__}.{name}"
    message = (
        f"Cannot directly call background task {name!r}, use "
        f"`yield {call}` or `return {call}` instead."
    )
    if inspect.iscoroutinefunction(fn):

        async def _no_chain_background_task_co(*args, **kwargs):  # noqa: RUF029
            raise RuntimeError(message)

        no_chain = _no_chain_background_task_co
    elif inspect.isasyncgenfunction(fn):

        async def _no_chain_background_task_gen(*args, **kwargs):  # noqa: RUF029
            yield
            raise RuntimeError(message)

        no_chain = _no_chain_background_task_gen
    else:
        msg = f"{fn} is marked as a background task, but is not async."
        raise TypeError(msg)
    setattr(no_chain, _BOUND_BACKGROUND_TASK_MARKER, True)
    return no_chain


def _is_bound_event_handler(value: Any) -> bool:
    """Whether a value is an event handler accessed through a state instance.

    That is what ``self.handler`` evaluates to (see ``EventHandler.__get__``):
    returned or yielded as an event, it is a mistake for ``type(self).handler``.

    Args:
        value: The value to check.

    Returns:
        True for a handler's function bound to its state, or to a substate
        inheriting it, and for the stand-in a background handler binds to.
    """
    if type(value) is not types.MethodType:
        return getattr(value, _BOUND_BACKGROUND_TASK_MARKER, None) is True
    func = value.__func__
    # Looked up on the class, so a handler a substate inherits is found too;
    # that one is bound through the wrapper `_on_owner` makes.
    handler = getattr(type(value.__self__), func.__name__, None)
    return isinstance(handler, EventHandler) and handler.fn is getattr(
        func, "__wrapped__", func
    )


def _base_state_type() -> type:
    """The BaseState class, imported lazily to avoid a circular import.

    Returns:
        ``reflex.state.BaseState``.
    """
    from reflex.state import BaseState

    return BaseState


@dataclasses.dataclass(
    init=True,
    frozen=True,
    kw_only=True,
)
class EventHandler(EventActionsMixin):
    """An event handler responds to an event to update the state.

    Attributes:
        fn: The function to call in response to the event.
        state: The state this EventHandler is directly attached to, if any.
    """

    fn: Any = dataclasses.field(default=None)

    state: "type[BaseState] | None" = dataclasses.field(default=None, repr=False)

    _type_hints: dict[str, Any] | None = dataclasses.field(
        default=None, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        """Resolve handler annotations while the state class is stable."""
        if self.state is not None:
            self._get_type_hints()

    def _get_type_hints(self) -> dict[str, Any]:
        """Get and cache the type hints for the handler function.

        Caching successful resolution at handler creation avoids deferred
        annotation evaluation observing attributes assigned to the owning
        state class after the handler was registered.

        Returns:
            The resolved type hints, or an empty mapping when forward references
            cannot be resolved yet.
        """
        if self._type_hints is not None:
            return self._type_hints
        if self.fn is None:
            object.__setattr__(self, "_type_hints", {})
            return {}
        func = self.fn.func if isinstance(self.fn, partial) else self.fn
        try:
            type_hints = get_type_hints(func)
        except NameError:
            return {}
        object.__setattr__(self, "_type_hints", type_hints)
        return type_hints

    @property
    def state_full_name(self) -> str:
        """The full name of the state class this event handler is attached to.

        Returns:
            The full name of the state class this event handler is attached to.
        """
        return self.state.get_full_name() if self.state else ""

    def __hash__(self):
        """Get the hash of the event handler.

        Returns:
            The hash of the event handler.
        """
        return hash((tuple(self.event_actions.items()), self.fn, self.state))

    def get_parameters(self) -> Mapping[str, inspect.Parameter]:
        """Get the parameters of the function.

        Returns:
            The parameters of the function.
        """
        if self.fn is None:
            return {}
        return inspect.signature(self.fn).parameters

    @property
    def _parameters(self) -> Mapping[str, inspect.Parameter]:
        """The parameters of the function.

        Returns:
            The parameters of the function.
        """
        if (parameters := getattr(self, "__parameters", None)) is None:
            parameters = {**self.get_parameters()}
            object.__setattr__(self, "__parameters", parameters)
        return parameters

    @classmethod
    def __class_getitem__(cls, args_spec: str) -> Annotated:
        """Get a typed EventHandler.

        Args:
            args_spec: The args_spec of the EventHandler.

        Returns:
            The EventHandler class item.
        """
        return Annotated[cls, args_spec]

    @cached_property
    def is_background(self) -> bool:
        """Whether the event handler is a background task.

        Read on the first access, so the function has to be marked before then.

        Returns:
            True if the event handler is marked as a background task.
        """
        return getattr(self.fn, BACKGROUND_TASK_MARKER, False)

    @cached_property
    def _is_coroutine_function(self) -> bool:
        """Whether the handler function is a coroutine function.

        Returns:
            True if calling the handler function returns a coroutine.
        """
        return inspect.iscoroutinefunction(self.fn)

    @cached_property
    def supersedes(self) -> bool:
        """Whether a newer invocation supersedes an older one.

        When True, invocations of this handler use latest-wins semantics per
        client token, ordered by the user-initiated root enqueue each chain
        descends from: enqueuing the handler from a newer chain cancels any
        unfinished invocation from an older chain, whether either was a chain
        root or yielded by another handler. Invocations belonging to the same
        chain coexist, so a handler may re-chain itself or be yielded several
        times by one parent. While the newer chain's invocations are still
        tracked, an older chain enqueuing the handler is dropped instead of
        cancelling the newer work.
        Cancellation is cooperative: a handler that never yields to the event
        loop runs to completion, and only its not-yet-started chained events
        are skipped.
        Read on the first access, so the function has to be marked before then.

        Returns:
            True if the event handler is marked as superseding.
        """
        return getattr(self.fn, SUPERSEDES_MARKER, False)

    @property
    def __wrapped__(self) -> Callable:
        """The decorated function, as decorators and proxies expose it.

        Returns:
            The function the handler runs.
        """
        return self.fn

    def __await__(self) -> Generator[Any, None, Any]:
        """Run the handler with no arguments in the active EventContext.

        Returns:
            The awaitable's iterator; awaiting it yields the handler's return value.
        """
        return self().__await__()

    def __set_name__(self, owner: type, name: str) -> None:
        """Bind the handler to the state class whose body declares it.

        Runs when the class is created, before ``BaseState.__init_subclass__``
        collects and registers the class's handlers. A handler already bound
        to a state (aliased onto another class) is left as it is. A mixin's
        handler is bound to the mixin, which marks it as declared there: each
        state using the mixin gets a copy of its own.

        Args:
            owner: The class the handler is declared on.
            name: The attribute name.
        """
        if self.state is not None:
            return
        from reflex.state import BaseState

        if isinstance(owner, type) and issubclass(owner, BaseState):
            object.__setattr__(self, "state", owner)
            self._get_type_hints()
            return
        console.deprecate(
            feature_name="@rx.event on a method of a class that is not a state",
            reason=(
                f"`{owner.__qualname__}.{name}` stays a plain method; remove the "
                "decorator."
            ),
            deprecation_version="0.11.0",
            removal_version="1.0",
        )

    @overload
    def __get__(self, instance: None, owner: type | None = None) -> Self: ...

    @overload
    def __get__(
        self, instance: "BaseState", owner: type | None = None
    ) -> Callable[..., Any]: ...

    # Only a state binds its handlers. Anywhere else, e.g. in a component or
    # dataclass field, a stored handler reads back as the handler itself. The
    # exception, a decorated method of a class that is not a state
    # (deprecated), binds like a method; `rx.event` types that as an
    # EventCallback, so it does not reach these overloads.
    @overload
    def __get__(self, instance: object, owner: type | None = None) -> Self: ...

    def __get__(self, instance: Any, owner: type | None = None) -> Any:
        """Get the handler on class access, or its function bound to a state.

        Args:
            instance: The state instance the handler is accessed on, or None.
            owner: The class the handler is accessed through.

        Returns:
            This handler for class access, else its function bound to the
            instance of the handler's state (for an inherited handler, the
            ancestor of ``instance`` declaring it, found when called).
        """
        if instance is None:
            return self
        if self.state is None:
            # A method of a class that is not a state: a plain bound method,
            # as when @rx.event returned the function.
            return types.MethodType(self.fn, instance)
        if not isinstance(instance, self.state):
            # Held by a class that is not its state, nor a substate of it.
            return self
        instance_type = type(instance)
        # A handler the instance's class overrides is only reached through
        # `super()`, which runs the overridden background handler in the
        # overriding one's task.
        if (
            self.is_background
            and getattr(instance_type, self.fn.__name__, None) is self
        ):
            return _no_chain_background_task(
                _owner_state(instance, self.state), self.fn
            )
        if instance_type is self.state:
            return types.MethodType(self.fn, instance)
        return types.MethodType(_on_owner(self.fn, self.state), instance)

    def __call__(self, *args: Any, **kwargs: Any) -> "EventSpec":
        """Pass arguments to the handler to get an event spec.

        This method configures event handlers that take in arguments.

        Args:
            *args: The arguments to pass to the handler.
            **kwargs: The keyword arguments to pass to the handler.

        Returns:
            The event spec, containing both the function and args.

        Raises:
            EventHandlerTypeError: If the arguments are invalid.
            BackendVarFormatError: If an argument is a field with no frontend var.
        """
        from reflex_base.utils.exceptions import (
            BackendVarFormatError,
            EventHandlerTypeError,
        )

        if args and isinstance(args[0], self.state or _base_state_type()):
            # A decorator stacked above @rx.event calls the handler like the
            # plain method it used to be (the handler itself is never bound:
            # the class attribute is the wrapper). Run it, as before.
            console.deprecate(
                feature_name="Calling an event handler with a state instance",
                reason=(
                    f"`{self.fn.__qualname__}` is called through a decorator "
                    "stacked above @rx.event; apply other decorators below it."
                ),
                deprecation_version="0.11.0",
                removal_version="1.0",
            )
            return self.fn(*args, **kwargs)

        # Get the function args.
        # Skip the `self` arg for state-bound event handlers.
        fn_args = _named_parameters(
            self._parameters, 1 if self.state is not None else 0
        )

        if not isinstance(
            repeated_arg := next(
                (kwarg for kwarg in kwargs if kwarg in fn_args[: len(args)]), Unset()
            ),
            Unset,
        ):
            msg = f"Event handler {self.fn.__name__} received repeated argument {repeated_arg}."
            raise EventHandlerTypeError(msg)

        if not isinstance(
            extra_arg := next(
                (kwarg for kwarg in kwargs if kwarg not in fn_args), Unset()
            ),
            Unset,
        ):
            msg = (
                f"Event handler {self.fn.__name__} received extra argument {extra_arg}."
            )
            raise EventHandlerTypeError(msg)

        fn_args = fn_args[: len(args)] + list(kwargs)
        event_args = [*args, *kwargs.values()]

        # Construct the payload.
        payload = []
        upload_event_spec = None
        for fn_arg, arg in zip(fn_args, event_args, strict=False):
            # Special case for file uploads. The upload arg takes its own
            # positional slot so the remaining args stay aligned with fn_args,
            # but its parameter name is re-derived server-side in as_event_spec.
            if isinstance(arg, (FileUpload, UploadFilesChunk)):
                if upload_event_spec is not None:
                    msg = (
                        f"Event handler {self.fn.__name__} received multiple file "
                        "upload arguments."
                    )
                    raise EventHandlerTypeError(msg)
                upload_event_spec = arg.as_event_spec(handler=self)
                continue

            # An uncalled handler is a partial event when passed as data.
            # Its remaining arguments are supplied when the callback runs.
            if isinstance(arg, EventHandler):
                arg = arg()

            # Otherwise, convert to JSON.
            try:
                payload.append((Var(_js_expr=fn_arg), LiteralVar.create(arg)))
            except BackendVarFormatError:
                raise
            except TypeError as e:
                msg = f"Arguments to event handlers must be Vars or JSON-serializable. Got {arg!r} of type {type(arg)}."
                raise EventHandlerTypeError(msg) from e

        if upload_event_spec is not None:
            if not payload:
                return upload_event_spec
            # The extra bound args share the flat payload with the synthetic
            # upload args, so reject names that would clobber a reserved upload
            # key (files, upload_id, extra_headers, ...).
            payload_names = [name._js_expr for name, _ in payload]
            reserved = {name._js_expr for name, _ in upload_event_spec.args}
            clash = next((name for name in payload_names if name in reserved), None)
            if clash is not None:
                msg = (
                    f"Event handler {self.fn.__name__} argument {clash!r} conflicts "
                    "with a reserved upload argument."
                )
                raise EventHandlerTypeError(msg)
            # The client uploadFiles handler forwards exactly the args named here,
            # so it never has to know the reserved upload keys.
            return upload_event_spec.with_args((
                *upload_event_spec.args,
                *payload,
                (
                    Var(_js_expr=UPLOAD_EVENT_ARG_NAMES_KEY),
                    LiteralVar.create(payload_names),
                ),
            ))

        # Return the event spec.
        return EventSpec(
            handler=self, args=tuple(payload), event_actions=self.event_actions.copy()
        )


@dataclasses.dataclass(
    init=True,
    frozen=True,
    kw_only=True,
)
class EventSpec(EventActionsMixin):
    """An event specification.

    Whereas an Event object is passed during runtime, a spec is used
    during compile time to outline the structure of an event.

    Attributes:
        handler: The event handler.
        client_handler_name: The handler on the client to process event.
        args: The arguments to pass to the function.
    """

    handler: EventHandler = dataclasses.field(default=None)  # pyright: ignore [reportAssignmentType]

    client_handler_name: str = dataclasses.field(default="")

    args: tuple[tuple[Var, Var], ...] = dataclasses.field(default_factory=tuple)

    def __init__(
        self,
        handler: EventHandler,
        event_actions: dict[str, bool | int] | None = None,
        client_handler_name: str = "",
        args: tuple[tuple[Var, Var], ...] = (),
    ):
        """Initialize an EventSpec.

        Args:
            event_actions: The event actions.
            handler: The event handler.
            client_handler_name: The client handler name.
            args: The arguments to pass to the function.
        """
        if event_actions is None:
            event_actions = {}
        object.__setattr__(self, "event_actions", event_actions)
        object.__setattr__(self, "handler", handler)
        object.__setattr__(self, "client_handler_name", client_handler_name)
        object.__setattr__(self, "args", args or ())

    def __hash__(self) -> int:
        """Hash the spec by identity, so ``asyncio.gather`` can track it as an awaitable.

        The bound args are Vars, whose ``==`` builds a Var instead of a bool,
        so the field-wise hash and equality a dataclass generates are unusable
        for a spec with args.

        Returns:
            The hash of the spec.
        """
        return id(self)

    @property
    def __wrapped__(self) -> Callable:
        """The decorated function of the handler the spec binds arguments for.

        Returns:
            The function the handler runs.
        """
        return self.handler.fn

    def __await__(self) -> Generator[Any, None, Any]:
        """Run the event in the active EventContext.

        Inline on the locked state tree while the current task holds the state
        lock, else enqueued and awaited. Each await runs the event again: a
        spec describes an event, like a ``functools.partial`` describes a call.

        Returns:
            The awaitable's iterator; awaiting it yields the handler's return value.
        """
        from reflex_base.event.processor.base_state_processor import (
            execute_event_inline,
        )

        return execute_event_inline(self).__await__()

    def _to_event(self, router_data: dict[str, Any] | None = None) -> Event:
        """Create the runtime Event this spec describes.

        Args:
            router_data: The routing data for the event.

        Returns:
            The Event, with its payload decoded from the bound args.
        """
        return Event(
            name=format.format_event_handler(self.handler),
            # Detach mutable values from any state-bound proxies, copying
            # only subtrees that are actually proxied.
            payload={
                k._js_expr: _detach_state_proxies(v._decode()) for k, v in self.args
            },
            router_data=router_data or {},
        )

    def with_args(self, args: tuple[tuple[Var, Var], ...]) -> "EventSpec":
        """Copy the event spec, with updated args.

        Args:
            args: The new args to pass to the function.

        Returns:
            A copy of the event spec, with the new args.
        """
        return type(self)(
            handler=self.handler,
            client_handler_name=self.client_handler_name,
            args=args,
            event_actions=self.event_actions.copy(),
        )

    def add_args(self, *args: Var) -> "EventSpec":
        """Add arguments to the event spec.

        Args:
            *args: The arguments to add positionally.

        Returns:
            The event spec with the new arguments.

        Raises:
            EventHandlerTypeError: If the arguments are invalid.
            BackendVarFormatError: If an argument is a field with no frontend var.
        """
        from reflex_base.utils.exceptions import (
            BackendVarFormatError,
            EventHandlerTypeError,
        )

        n_self_args = 1 if self.handler.state is not None else 0

        # Get the remaining unfilled function args.
        parameter_names = _named_parameters(self.handler._parameters, n_self_args)
        if self.handler.state is None:
            # Client-side events can use payload keys outside their signature.
            unbound_args = parameter_names[len(self.args) :]
        else:
            bound_args = {name._js_expr for name, _ in self.args}
            unbound_args = [arg for arg in parameter_names if arg not in bound_args]
        fn_args = (Var(_js_expr=arg) for arg in unbound_args)

        # Construct the payload.
        values = []
        arg = None
        try:
            for arg in args:
                values.append(LiteralVar.create(value=arg))  # noqa: PERF401, RUF100
        except BackendVarFormatError:
            raise
        except TypeError as e:
            msg = f"Arguments to event handlers must be Vars or JSON-serializable. Got {arg!r} of type {type(arg)}."
            raise EventHandlerTypeError(msg) from e
        new_payload = tuple(zip(fn_args, values, strict=False))
        return self.with_args(self.args + new_payload)


@dataclasses.dataclass(
    frozen=True,
)
class CallableEventSpec(EventSpec):
    """Decorate an EventSpec-returning function to act as both a EventSpec and a function.

    This is used as a compatibility shim for replacing EventSpec objects in the
    API with functions that return a family of EventSpec.
    """

    fn: Callable[..., EventSpec] | None = None

    def __init__(self, fn: Callable[..., EventSpec] | None = None, **kwargs):
        """Initialize a CallableEventSpec.

        Args:
            fn: The function to decorate.
            **kwargs: The kwargs to pass to the EventSpec constructor.
        """
        if fn is not None:
            default_event_spec = fn()
            super().__init__(
                event_actions=default_event_spec.event_actions,
                client_handler_name=default_event_spec.client_handler_name,
                args=default_event_spec.args,
                handler=default_event_spec.handler,
                **kwargs,
            )
            object.__setattr__(self, "fn", fn)
        else:
            super().__init__(**kwargs)

    def __call__(self, *args, **kwargs) -> EventSpec:
        """Call the decorated function.

        Args:
            *args: The args to pass to the function.
            **kwargs: The kwargs to pass to the function.

        Returns:
            The EventSpec returned from calling the function.

        Raises:
            EventHandlerTypeError: If the CallableEventSpec has no associated function.
        """
        from reflex_base.utils.exceptions import EventHandlerTypeError

        if self.fn is None:
            msg = "CallableEventSpec has no associated function."
            raise EventHandlerTypeError(msg)
        return self.fn(*args, **kwargs)


@dataclasses.dataclass(
    init=True,
    frozen=True,
)
class EventChain(EventActionsMixin):
    """Container for a chain of events that will be executed in order."""

    events: Sequence["EventSpec | EventVar | FunctionVar | EventCallback"] = (
        dataclasses.field(default_factory=list)
    )

    args_spec: Callable | Sequence[Callable] | None = dataclasses.field(default=None)

    invocation: FunctionVar | None = dataclasses.field(default=None)

    @classmethod
    def create(
        cls,
        value: "EventType",
        args_spec: ArgsSpec | Sequence[ArgsSpec],
        key: str | None = None,
        **event_chain_kwargs,
    ) -> "EventChain | Var":
        """Create an event chain from a variety of input types.

        Args:
            value: The value to create the event chain from.
            args_spec: The args_spec of the event trigger being bound.
            key: The key of the event trigger being bound.
            **event_chain_kwargs: Additional kwargs to pass to the EventChain constructor.

        Returns:
            The event chain.

        Raises:
            ValueError: If the value is not a valid event chain.
        """
        # If it's an event chain var, return it.
        if isinstance(value, Var):
            # Only pass through literal/prebuilt chains. Other EventChainVar values may be
            # FunctionVars cast with `.to(EventChain)` and still need wrapping so
            # event_chain_kwargs can compose onto the resulting chain.
            if isinstance(value, LiteralEventChainVar):
                if event_chain_kwargs:
                    warnings.warn(
                        f"event_chain_kwargs {event_chain_kwargs!r} are ignored for "
                        "EventChainVar values.",
                        stacklevel=2,
                    )
                return value
            if isinstance(value, (EventVar, FunctionVar)):
                value = [value]
            elif safe_issubclass(value._var_type, (EventChain, EventSpec)):
                return cls.create(
                    value=value.guess_type(),
                    args_spec=args_spec,
                    key=key,
                    **event_chain_kwargs,
                )
            else:
                msg = f"Invalid event chain: {value!s} of type {value._var_type}"
                raise ValueError(msg)
        elif isinstance(value, EventChain):
            # Trust that the caller knows what they're doing passing an EventChain directly
            return value

        # A handler bound to one trigger always produces the same chain, so
        # every call site sharing the handler shares one instance per
        # registration context. Handlers carrying event actions are fresh
        # copies at every call site, so caching them would only retain them.
        bound_handler = None
        if (
            not event_chain_kwargs
            and isinstance(value, EventHandler)
            and not value.event_actions
        ):
            bound_handler = value
            bound_chains = RegistrationContext.ensure_context()._bound_event_chains
            bound = bound_chains.get((id(value), id(args_spec), key))
            if bound is not None and bound[0] is value and bound[1] is args_spec:
                return bound[2]

        # If the input is a single event handler, wrap it in a list.
        if isinstance(value, (EventHandler, EventSpec)):
            value = [value]

        events: list[EventSpec | EventVar | FunctionVar] = []

        # If the input is a list of event handlers, create an event chain.
        if is_non_string_sequence(value):
            for v in value:
                if isinstance(v, (EventHandler, EventSpec)):
                    # Call the event handler to get the event.
                    events.append(call_event_handler(v, args_spec, key=key))
                elif isinstance(v, (EventVar, EventChainVar)):
                    events.append(v)
                elif isinstance(v, FunctionVar):
                    # Apply the args_spec transformations as partial arguments to the function.
                    events.append(v.partial(*parse_args_spec(args_spec)[0]))
                elif isinstance(v, Callable):
                    # Call the lambda to get the event chain.
                    events.extend(call_event_fn(v, args_spec, key=key))
                else:
                    msg = f"Invalid event: {v!s}"
                    raise ValueError(msg)

        # If the input is a callable, create an event chain.
        elif isinstance(value, Callable):
            events.extend(call_event_fn(value, args_spec, key=key))

        # Otherwise, raise an error.
        else:
            msg = f"Invalid event chain: {value!s}"
            raise ValueError(msg)

        # Add args to the event specs if necessary.
        events = [
            (e.with_args(get_handler_args(e)) if isinstance(e, EventSpec) else e)
            for e in events
        ]

        chain = cls(
            events=events,
            args_spec=args_spec,
            **event_chain_kwargs,
        )
        if bound_handler is not None:
            RegistrationContext.ensure_context()._bound_event_chains[
                id(bound_handler), id(args_spec), key
            ] = (bound_handler, args_spec, chain)
        return chain


@dataclasses.dataclass(
    init=True,
    frozen=True,
)
class JavascriptHTMLInputElement:
    """Interface for a Javascript HTMLInputElement https://developer.mozilla.org/en-US/docs/Web/API/HTMLInputElement."""

    value: str = ""
    checked: bool = False


@dataclasses.dataclass(
    init=True,
    frozen=True,
)
class JavascriptInputEvent:
    """Interface for a Javascript InputEvent https://developer.mozilla.org/en-US/docs/Web/API/InputEvent."""

    target: JavascriptHTMLInputElement = JavascriptHTMLInputElement()


@dataclasses.dataclass(
    init=True,
    frozen=True,
)
class JavascriptKeyboardEvent:
    """Interface for a Javascript KeyboardEvent https://developer.mozilla.org/en-US/docs/Web/API/KeyboardEvent."""

    key: str = ""
    altKey: bool = False  # noqa: N815
    ctrlKey: bool = False  # noqa: N815
    metaKey: bool = False  # noqa: N815
    shiftKey: bool = False  # noqa: N815


def input_event(e: ObjectVar[JavascriptInputEvent]) -> tuple[Var[str]]:
    """Get the value from an input event.

    Args:
        e: The input event.

    Returns:
        The value from the input event.
    """
    return (e.target.value,)


def int_input_event(e: ObjectVar[JavascriptInputEvent]) -> tuple[Var[int]]:
    """Get the value from an input event as an int.

    Args:
        e: The input event.

    Returns:
        The value from the input event as an int.
    """
    return (Var("Number").to(FunctionVar).call(e.target.value).to(int),)


def float_input_event(e: ObjectVar[JavascriptInputEvent]) -> tuple[Var[float]]:
    """Get the value from an input event as a float.

    Args:
        e: The input event.

    Returns:
        The value from the input event as a float.
    """
    return (Var("Number").to(FunctionVar).call(e.target.value).to(float),)


def checked_input_event(e: ObjectVar[JavascriptInputEvent]) -> tuple[Var[bool]]:
    """Get the checked state from an input event.

    Args:
        e: The input event.

    Returns:
        The checked state from the input event.
    """
    return (e.target.checked,)


FORM_DATA = Var(_js_expr="form_data")
FORM_SUBMIT_MAPPING = TypeVar("FORM_SUBMIT_MAPPING", bound=Mapping[str, Any])


def on_submit_event() -> tuple[Var[dict[str, Any]]]:
    """Event handler spec for the on_submit event.

    Returns:
        The event handler spec.
    """
    return (FORM_DATA,)


def on_submit_string_event() -> tuple[Var[dict[str, str]]]:
    """Event handler spec for the on_submit event.

    Returns:
        The event handler spec.
    """
    return (FORM_DATA,)


class KeyInputInfo(TypedDict):
    """Information about a key input event."""

    alt_key: bool
    ctrl_key: bool
    meta_key: bool
    shift_key: bool


def key_event(
    e: ObjectVar[JavascriptKeyboardEvent],
) -> tuple[Var[str], Var[KeyInputInfo]]:
    """Get the key from a keyboard event.

    Args:
        e: The keyboard event.

    Returns:
        The key from the keyboard event.
    """
    return (
        e.key.to(str),
        Var.create(
            {
                "alt_key": e.altKey,
                "ctrl_key": e.ctrlKey,
                "meta_key": e.metaKey,
                "shift_key": e.shiftKey,
            },
        ).to(KeyInputInfo),
    )


@dataclasses.dataclass(
    init=True,
    frozen=True,
)
class JavascriptMouseEvent:
    """Interface for a Javascript MouseEvent https://developer.mozilla.org/en-US/docs/Web/API/MouseEvent."""

    button: int = 0
    buttons: list[int] = dataclasses.field(default_factory=list)
    clientX: int = 0  # noqa: N815
    clientY: int = 0  # noqa: N815
    altKey: bool = False  # noqa: N815
    ctrlKey: bool = False  # noqa: N815
    metaKey: bool = False  # noqa: N815
    shiftKey: bool = False  # noqa: N815
    detail: int = 0


class JavascriptPointerEvent(JavascriptMouseEvent):
    """Interface for a Javascript PointerEvent https://developer.mozilla.org/en-US/docs/Web/API/PointerEvent.

    Inherits from JavascriptMouseEvent.
    """


class MouseEventInfo(TypedDict):
    """Information about a mouse event."""

    button: int
    buttons: int
    client_x: int
    client_y: int
    alt_key: bool
    ctrl_key: bool
    meta_key: bool
    shift_key: bool
    # The click count: 2 for the second click of a double click.
    detail: int


class PointerEventInfo(MouseEventInfo):
    """Information about a pointer event."""


def pointer_event_spec(
    e: ObjectVar[JavascriptPointerEvent],
) -> tuple[Var[PointerEventInfo]]:
    """Get the pointer event information.

    Args:
        e: The pointer event.

    Returns:
        The pointer event information.
    """
    return (
        Var.create(
            {
                "button": e.button,
                "buttons": e.buttons,
                "client_x": e.clientX,
                "client_y": e.clientY,
                "alt_key": e.altKey,
                "ctrl_key": e.ctrlKey,
                "meta_key": e.metaKey,
                "shift_key": e.shiftKey,
                "detail": e.detail,
            },
        ).to(PointerEventInfo),
    )


def no_args_event_spec() -> tuple[()]:
    """Empty event handler.

    Returns:
        An empty tuple.
    """
    return ()


T = TypeVar("T")
U = TypeVar("U")


class IdentityEventReturn(Generic[T], Protocol):
    """Protocol for an identity event return."""

    def __call__(self, *values: Var[T]) -> tuple[Var[T], ...]:
        """Return the input values.

        Args:
            *values: The values to return.

        Returns:
            The input values.
        """
        return values


@overload
def passthrough_event_spec(  # pyright: ignore [reportOverlappingOverload]
    event_type: type[T], /
) -> Callable[[Var[T]], tuple[Var[T]]]: ...


@overload
def passthrough_event_spec(
    event_type_1: type[T], event_type2: type[U], /
) -> Callable[[Var[T], Var[U]], tuple[Var[T], Var[U]]]: ...


@overload
def passthrough_event_spec(
    event_type: types.UnionType, /
) -> Callable[[Var[Any]], tuple[Var[Any]]]: ...


@overload
def passthrough_event_spec(
    event_type_1: types.UnionType | type[T],
    event_type2: types.UnionType | type[U],
    /,
) -> Callable[[Var[Any], Var[Any]], tuple[Var[Any], Var[Any]]]: ...


@overload
def passthrough_event_spec(*event_types: type[T]) -> IdentityEventReturn[T]: ...


def passthrough_event_spec(*event_types: type[T]) -> IdentityEventReturn[T]:  # pyright: ignore [reportInconsistentOverload]
    """A helper function that returns the input event as output.

    Args:
        *event_types: The types of the events.

    Returns:
        A function that returns the input event as output.
    """

    def inner(*values: Var[T]) -> tuple[Var[T], ...]:
        return values

    inner_type = tuple(Var[event_type] for event_type in event_types)
    return_annotation = tuple[inner_type]

    inner.__signature__ = inspect.signature(inner).replace(  # pyright: ignore [reportFunctionMemberAccess]
        parameters=[
            inspect.Parameter(
                f"ev_{i}",
                kind=inspect.Parameter.POSITIONAL_OR_KEYWORD,
                annotation=Var[event_type],
            )
            for i, event_type in enumerate(event_types)
        ],
        return_annotation=return_annotation,
    )
    for i, event_type in enumerate(event_types):
        inner.__annotations__[f"ev_{i}"] = Var[event_type]
    inner.__annotations__["return"] = return_annotation

    return inner


@dataclasses.dataclass(
    init=True,
    frozen=True,
)
class FileUpload:
    """Class to represent a file upload."""

    upload_id: str | None = None
    on_upload_progress: EventHandler | Callable | None = None
    extra_headers: dict[str, str] | None = None

    @staticmethod
    def on_upload_progress_args_spec(_prog: Var[dict[str, int | float | bool]]):
        """Args spec for on_upload_progress event handler.

        Returns:
            The arg mapping passed to backend event handler
        """
        return [_prog]

    def _as_event_spec(
        self,
        handler: EventHandler,
        *,
        client_handler_name: str,
        upload_param_name: str,
    ) -> EventSpec:
        """Create an upload EventSpec.

        Args:
            handler: The event handler.
            client_handler_name: The client handler name.
            upload_param_name: The upload argument name in the event handler.

        Returns:
            The upload EventSpec.

        Raises:
            BackendVarFormatError: If the on_upload_progress is a field with no frontend var.
            ValueError: If the on_upload_progress is not a valid event handler.
        """
        from reflex_components_core.core.upload import (
            DEFAULT_UPLOAD_ID,
            get_upload_files_context_var_data,
        )

        upload_id = self.upload_id if self.upload_id is not None else DEFAULT_UPLOAD_ID
        # Read the selection from refs; keep only the provider wrap, not the context hook.
        upload_files_var = (
            Var("__upload_files")
            ._as_ref()
            ._replace(
                merge_var_data=VarData(
                    app_wraps=get_upload_files_context_var_data().app_wraps
                )
            )
            .to(ObjectVar, dict[str, Any])[LiteralVar.create(upload_id)]
        )
        spec_args = [
            (
                Var(_js_expr="files"),
                upload_files_var,
            ),
            (
                Var(_js_expr="upload_param_name"),
                LiteralVar.create(upload_param_name),
            ),
            (
                Var(_js_expr="upload_id"),
                LiteralVar.create(upload_id),
            ),
            (
                Var(_js_expr="extra_headers"),
                LiteralVar.create(
                    self.extra_headers if self.extra_headers is not None else {}
                ),
            ),
        ]
        if upload_param_name != "files":
            spec_args.insert(
                1,
                (
                    Var(_js_expr=upload_param_name),
                    upload_files_var,
                ),
            )
        if self.on_upload_progress is not None:
            on_upload_progress = self.on_upload_progress
            if isinstance(on_upload_progress, EventHandler):
                events = [
                    call_event_handler(
                        on_upload_progress,
                        self.on_upload_progress_args_spec,
                    ),
                ]
            elif isinstance(on_upload_progress, Callable):
                # Call the lambda to get the event chain.
                events = call_event_fn(
                    on_upload_progress, self.on_upload_progress_args_spec
                )
            elif isinstance(on_upload_progress, Field):
                raise on_upload_progress._no_frontend_var_error()
            else:
                msg = f"{on_upload_progress!s} is not a valid event handler."
                raise ValueError(msg)
            if isinstance(events, Var):
                msg = f"{on_upload_progress} cannot return a var {events}."
                raise ValueError(msg)
            on_upload_progress_chain = EventChain(
                events=[*events],
                args_spec=self.on_upload_progress_args_spec,
            )
            formatted_chain = str(format.format_prop(on_upload_progress_chain))
            spec_args.append(
                (
                    Var(_js_expr="on_upload_progress"),
                    FunctionStringVar(
                        formatted_chain.strip("{}"),
                    ).to(FunctionVar, EventChain),
                ),
            )
        return EventSpec(
            handler=handler,
            client_handler_name=client_handler_name,
            args=tuple(spec_args),
            event_actions=handler.event_actions.copy(),
        )

    def as_event_spec(self, handler: EventHandler) -> EventSpec:
        """Get the EventSpec for the file upload.

        Args:
            handler: The event handler.

        Returns:
            The event spec for the handler.
        """
        from reflex_base.utils.exceptions import UploadValueError

        try:
            upload_param_name, _annotation = resolve_upload_handler_param(handler)
        except UploadValueError:
            upload_param_name = "files"
        return self._as_event_spec(
            handler,
            client_handler_name=UPLOAD_FILES_CLIENT_HANDLER,
            upload_param_name=upload_param_name,
        )


# Alias for rx.upload_files
upload_files = FileUpload


@dataclasses.dataclass(
    init=True,
    frozen=True,
)
class UploadFilesChunk(FileUpload):
    """Class to represent a streaming file upload."""

    def as_event_spec(self, handler: EventHandler) -> EventSpec:
        """Get the EventSpec for the streaming file upload.

        Args:
            handler: The event handler.

        Returns:
            The event spec for the handler.
        """
        upload_param_name, _annotation = resolve_upload_chunk_handler_param(handler)
        return self._as_event_spec(
            handler,
            client_handler_name=UPLOAD_FILES_CLIENT_HANDLER,
            upload_param_name=upload_param_name,
        )


# Alias for rx.upload_files_chunk
upload_files_chunk = UploadFilesChunk


# Special server-side events.
def server_side(name: str, sig: inspect.Signature, **kwargs) -> EventSpec:
    """A server-side event.

    Args:
        name: The name of the event.
        sig: The function signature of the event.
        **kwargs: The arguments to pass to the event.

    Returns:
        An event spec for a server-side event.
    """

    def fn():
        return None

    fn.__qualname__ = name
    fn.__signature__ = sig  # pyright: ignore [reportFunctionMemberAccess]
    return EventSpec(
        handler=EventHandler(fn=fn),
        args=tuple(
            (
                Var(_js_expr=k),
                LiteralVar.create(v),
            )
            for k, v in kwargs.items()
        ),
    )


@overload
def redirect(
    path: str | Var[str],
    *,
    is_external: Literal[False] = False,
    replace: bool = False,
) -> EventSpec: ...


@overload
def redirect(
    path: str | Var[str],
    *,
    is_external: Literal[True],
    popup: bool = False,
) -> EventSpec: ...


def redirect(
    path: str | Var[str],
    *,
    is_external: bool = False,
    popup: bool = False,
    replace: bool = False,
) -> EventSpec:
    """Redirect to a new path.

    Args:
        path: The path to redirect to.
        is_external: Whether to open in new tab or not.
        popup: Whether to open in a new window or not.
        replace: If True, the current page will not create a new history entry.

    Returns:
        An event to redirect to the path.
    """
    return server_side(
        "_redirect",
        inspect.signature(redirect),
        # A handler's path built on rx.get_upload_url, an f-string included,
        # resolves on the backend.
        path=BackendUrlVar.create(Var.create(path)),
        external=is_external,
        popup=popup,
        replace=replace,
    )


def console_log(message: str | Var[str]) -> EventSpec:
    """Do a console.log on the browser.

    Args:
        message: The message to log.

    Returns:
        An event to log the message.
    """
    return run_script(Var("console").to(dict).log.to(FunctionVar).call(message))


@once
def noop() -> EventSpec:
    """Do nothing.

    Returns:
        An event to do nothing.
    """
    return run_script(Var.create(None))


def back() -> EventSpec:
    """Do a history.back on the browser.

    Returns:
        An event to go back one page.
    """
    return run_script(
        Var("window").to(dict).history.to(dict).back.to(FunctionVar).call()
    )


def window_alert(message: str | Var[str]) -> EventSpec:
    """Create a window alert on the browser.

    Args:
        message: The message to alert.

    Returns:
        An event to alert the message.
    """
    return run_script(Var("window").to(dict).alert.to(FunctionVar).call(message))


def _element_lookup_arguments(ref: str | Var[str]) -> dict[str, Var]:
    """Get the event argument that names the component with an id.

    A component registers its ref under a name derived from a literal id,
    which is sent as ``ref``. An id built from Vars is only known when the
    event runs, and inside ``rx.foreach`` it differs for each item, so it is
    sent as it evaluates, as ``id``, and the frontend looks the element up in
    the document: it never names a registered ref, even one spelled the same.

    Args:
        ref: The id of the component.

    Returns:
        The name of the registered ref as ``ref``, or the id itself as ``id``
        if built from Vars.
    """
    if isinstance(ref, Var) or constants.REFLEX_VAR_OPENING_TAG in ref:
        return {"id": LiteralVar.create(ref)}
    return {"ref": LiteralVar.create(format.format_ref(ref))}


def set_focus(ref: str | Var[str]) -> EventSpec:
    """Set focus to specified ref.

    Args:
        ref: The id of the component to focus.

    Returns:
        An event to set focus on the ref
    """
    return server_side(
        "_set_focus",
        inspect.signature(set_focus),
        **_element_lookup_arguments(ref),
    )


def blur_focus(ref: str | Var[str]) -> EventSpec:
    """Blur focus of specified ref.

    Args:
        ref: The id of the component to blur.

    Returns:
        An event to blur focus on the ref
    """
    return server_side(
        "_blur_focus",
        inspect.signature(blur_focus),
        **_element_lookup_arguments(ref),
    )


def scroll_to(elem_id: str, align_to_top: bool | Var[bool] = True) -> EventSpec:
    """Select the id of a html element for scrolling into view.

    Args:
        elem_id: The id of the element to scroll to.
        align_to_top: Whether to scroll to the top (True) or bottom (False) of the element.

    Returns:
        An EventSpec to scroll the page to the selected element.
    """
    get_element_by_id = FunctionStringVar.create("document.getElementById")

    return run_script(
        get_element_by_id
        .call(elem_id)
        .to(ObjectVar)
        .scrollIntoView.to(FunctionVar)
        .call(align_to_top),
    )


def set_value(ref: str | Var[str], value: Any) -> EventSpec:
    """Set the value of a ref.

    Args:
        ref: The id of the component to set the value of.
        value: The value to set.

    Returns:
        An event to set the ref.
    """
    return server_side(
        "_set_value",
        inspect.signature(set_value),
        **_element_lookup_arguments(ref),
        value=value,
    )


def _dispatch_value(state: str, delta: dict[str, Any]) -> EventSpec:
    """Apply a delta to a state on the frontend only.

    Args:
        state: The full name of the state.
        delta: The values of its vars to show, by delta key.

    Returns:
        An event applying the delta on the frontend.
    """
    return server_side(
        "_dispatch_value",
        inspect.signature(_dispatch_value),
        state=state,
        delta=delta,
    )


def remove_cookie(key: str, options: dict[str, Any] | None = None) -> EventSpec:
    """Remove a cookie on the frontend.

    Args:
        key: The key identifying the cookie to be removed.
        options: Support all the cookie options from RFC 6265

    Returns:
        EventSpec: An event to remove a cookie.
    """
    options = options or {}
    options["path"] = options.get("path", "/")
    return server_side(
        "_remove_cookie",
        inspect.signature(remove_cookie),
        key=key,
        options=options,
    )


def clear_local_storage() -> EventSpec:
    """Set a value in the local storage on the frontend.

    Returns:
        EventSpec: An event to clear the local storage.
    """
    return server_side(
        "_clear_local_storage",
        inspect.signature(clear_local_storage),
    )


def remove_local_storage(key: str) -> EventSpec:
    """Set a value in the local storage on the frontend.

    Args:
        key: The key identifying the variable in the local storage to remove.

    Returns:
        EventSpec: An event to remove an item based on the provided key in local storage.
    """
    return server_side(
        "_remove_local_storage",
        inspect.signature(remove_local_storage),
        key=key,
    )


def clear_session_storage() -> EventSpec:
    """Set a value in the session storage on the frontend.

    Returns:
        EventSpec: An event to clear the session storage.
    """
    return server_side(
        "_clear_session_storage",
        inspect.signature(clear_session_storage),
    )


def remove_session_storage(key: str) -> EventSpec:
    """Set a value in the session storage on the frontend.

    Args:
        key: The key identifying the variable in the session storage to remove.

    Returns:
        EventSpec: An event to remove an item based on the provided key in session storage.
    """
    return server_side(
        "_remove_session_storage",
        inspect.signature(remove_session_storage),
        key=key,
    )


_SET_CLIPBOARD_FROM_URL_JS = """\
(url) => {
  const TAG = "_set_clipboard_from_url";
  const report = (e) => { console.error(TAG, e); throw e; };
  const syncFail = (m) => { const e = new Error(m); console.error(TAG, e); throw e; };
  const canItem = window.ClipboardItem !== undefined && !!navigator.clipboard &&
    typeof navigator.clipboard.write === "function";
  const canText = !!navigator.clipboard &&
    typeof navigator.clipboard.writeText === "function";
  if (typeof url !== "string" || url.length === 0) syncFail("set_clipboard: url must be a non-empty string");
  if (!canItem && !canText) syncFail("set_clipboard: clipboard API unavailable");
  const isAcceptedContentType = (ct) => {
    if (ct === null || ct === "") return true;
    const t = ct.toLowerCase().split(";")[0].trim();
    if (t === "text/html" || t === "application/xhtml+xml") return false;
    return t.startsWith("text/") ||
      ["application/json", "application/javascript", "application/xml",
       "application/yaml", "application/x-yaml",
       "application/x-www-form-urlencoded"].includes(t) ||
      t.endsWith("+json") || t.endsWith("+xml") || t.endsWith("+yaml");
  };
  const textPromise = fetch(url).then((r) => {
    if (!r.ok) throw new Error("set_clipboard: HTTP " + r.status);
    if (!isAcceptedContentType(r.headers.get("content-type"))) throw new Error("set_clipboard: unsupported content type");
    return r.text();
  });
  if (canItem) {
    const blobPromise = textPromise.then((t) => new Blob([t], { type: "text/plain" }));
    let item;
    try {
      item = new ClipboardItem({ "text/plain": blobPromise });
    } catch (e) {
      // The fallback observes textPromise directly, so consume its unused child.
      blobPromise.catch(() => {});
      if (!canText || !(e instanceof TypeError)) report(e);
      textPromise.then((t) => navigator.clipboard.writeText(t)).catch(report);
      return;
    }
    let fetchFailed = false;
    blobPromise.catch((e) => { fetchFailed = true; report(e); });
    try {
      navigator.clipboard.write([item]).catch((e) => { if (!fetchFailed) report(e); });
    } catch (e) {
      report(e);
    }
  } else {
    textPromise.then((t) => navigator.clipboard.writeText(t)).catch(report);
  }
}"""


def _set_clipboard_content_spec(content: str | Var[str]) -> EventSpec:
    """Build the base clipboard-write event spec.

    This body is the base implementation's old body VERBATIM: the old
    route, byte-identical, including explicit content=None behavior
    (compiles to writeText(null)).

    Args:
        content: The text to copy.

    Returns:
        The event spec for the clipboard write.
    """
    return run_script(
        Var("navigator")
        .to(dict)
        .clipboard.to(dict)
        .writeText.to(FunctionVar)
        .call(content)
    )


def _set_clipboard_url_spec(url: str | Var[str]) -> EventSpec:
    """Build the URL-fetch clipboard-write event spec (new url= route).

    The URL travels as a typed LiteralStringVar argument to the compiled
    call; the arrow body lives in _SET_CLIPBOARD_FROM_URL_JS above.

    Args:
        url: A URL whose text content is fetched and copied.

    Returns:
        The event spec for the clipboard write.
    """
    return run_script(FunctionStringVar.create(_SET_CLIPBOARD_FROM_URL_JS).call(url))


@overload
def set_clipboard(content: str | Var[str]) -> EventSpec: ...


@overload
def set_clipboard(*, url: str | Var[str]) -> EventSpec: ...


def set_clipboard(
    content: str | Var[str] | Unset = Unset(),
    *,
    url: str | Var[str] | Unset = Unset(),
) -> EventSpec:
    """Set the clipboard to the given text, or to text fetched from a URL.

    Args:
        content: The text to copy. Base behavior; explicit None is accepted
            (compiles to writeText(null)).
        url: A URL whose text content is fetched and copied.

    Returns:
        The event spec for the clipboard write.

    Raises:
        TypeError: If neither content nor url is supplied.
        ValueError: If both are supplied, or url is None or empty.
    """
    return _set_clipboard_impl(content, url=url)


def _set_clipboard_impl(
    content: str | Var[str] | Unset = Unset(),
    *,
    url: str | Var[str] | Unset = Unset(),
) -> EventSpec:
    """Dispatch set_clipboard on the Unset sentinel.

    Omission is resolved before spec construction because None event args
    serialize as null; the sentinel is never serialized.

    Args:
        content: Positional text content, or Unset when omitted.
        url: Keyword URL source, or Unset when omitted.

    Returns:
        The event spec for the clipboard write.

    Raises:
        TypeError: If neither content nor url is supplied (base message).
        ValueError: If both are supplied, or url is None or empty.
    """
    if isinstance(url, Unset):
        if isinstance(content, Unset):
            msg = "set_clipboard() missing 1 required positional argument: 'content'"
            raise TypeError(msg)
        return _set_clipboard_content_spec(content)  # OLD path, byte-identical
    if isinstance(content, Unset):
        if url is None or (isinstance(url, str) and not url):
            msg = "set_clipboard: url must not be None or empty"
            raise ValueError(msg)
        return _set_clipboard_url_spec(url)  # NEW url= path
    msg = "set_clipboard: pass either content or url, not both"
    raise ValueError(msg)


def download(
    url: str | Var | None = None,
    filename: str | Var | None = None,
    data: str | bytes | Var | None = None,
    mime_type: str | Var | None = None,
) -> EventSpec:
    """Download the file at a given path or with the specified data.

    Args:
        url: The URL to the file to download.
        filename: The name that the file should be saved as after download.
        data: The data to download.
        mime_type: The mime type of the data to download.

    Returns:
        EventSpec: An event to download the associated file.

    Raises:
        ValueError: If the URL provided is invalid, both URL and data are provided,
            or the data is not an expected type.
    """
    from reflex_components_core.core.cond import cond

    if isinstance(url, str):
        if not url.startswith("/"):
            msg = "The URL argument should start with a /"
            raise ValueError(msg)

        # if filename is not provided, infer it from url
        if filename is None:
            filename = url.rpartition("/")[-1]

    if filename is None:
        filename = ""

    if data is not None:
        if url is not None:
            msg = "Cannot provide both URL and data to download."
            raise ValueError(msg)

        if isinstance(data, str):
            if mime_type is None:
                mime_type = "text/plain"
            # Caller provided a plain text string to download.
            url = f"data:{mime_type};base64," + b64encode(data.encode("utf-8")).decode(
                "utf-8"
            )
        elif isinstance(data, Var):
            if mime_type is None:
                mime_type = "text/plain"
            # Need to check on the frontend if the Var already looks like a data: URI.

            is_data_url = (data.js_type() == "string") & (
                data.to(str).startswith("data:")
            )

            # If it's a data: URI, use it as is, otherwise convert the Var to JSON in a data: URI.
            # The JSON is percent-encoded: a raw `#` would end the URL there and
            # `%XX` sequences would be decoded, corrupting the downloaded file.
            url = cond(
                is_data_url,
                data.to(str),
                f"data:{mime_type},"
                + ENCODE_URI_COMPONENT.call(data.to_string()).to(str),
            )
        elif isinstance(data, bytes):
            if mime_type is None:
                mime_type = "application/octet-stream"
            # Caller provided bytes, so base64 encode it as a data: URI.
            b64_data = b64encode(data).decode("utf-8")
            url = f"data:{mime_type};base64," + b64_data
        else:
            msg = f"Invalid data type {type(data)} for download. Use `str` or `bytes`."
            raise ValueError(msg)

    if data is None and isinstance(url, Var):
        # A handler's url built on rx.get_upload_url resolves on the backend.
        url = BackendUrlVar.create(url)
    return server_side(
        "_download",
        inspect.signature(download),
        url=url,
        filename=filename,
    )


@dataclasses.dataclass(init=True, frozen=True, kw_only=True, eq=False)
class _BrowserCallSpec(EventSpec):
    """The spec of a script run in the browser, whose result a background handler can await.

    Attributes:
        timeout: Seconds an awaited call waits for the result, None for no
            limit, or Unset for ``rx.Config.browser_call_timeout``. It is not
            one of the args, which go to the browser, since only the backend
            uses it.
    """

    timeout: float | Unset | None = Unset()

    def with_args(self, args: tuple[tuple[Var, Var], ...]) -> "_BrowserCallSpec":
        """Copy the spec with updated args, keeping its timeout.

        Args:
            args: The new args to pass to the function.

        Returns:
            A copy of the spec, with the new args.
        """
        return dataclasses.replace(
            self, args=args, event_actions=self.event_actions.copy()
        )

    def __await__(self) -> Generator[Any, None, Any]:
        """Run the script in the client's browser and wait for its result.

        Returns:
            The awaitable's iterator; awaiting it yields the script's result.
        """
        from reflex_base.event.processor.base_state_processor import _await_browser_call

        return _await_browser_call(self).__await__()


@lru_cache
def _script_signature(fn: Callable) -> inspect.Signature:
    """Get the signature of a script event, without the timeout of an awaited call.

    The timeout is not an argument of the event: ``add_args`` must not bind to it.

    Args:
        fn: The function creating the script event.

    Returns:
        The function's signature without its ``timeout`` parameter.
    """
    sig = inspect.signature(fn)
    return sig.replace(
        parameters=[p for name, p in sig.parameters.items() if name != "timeout"]
    )


def _browser_call_spec(
    name: str,
    fn: Callable,
    callback: "EventType[Any] | None",
    timeout: float | Unset | None,
    **kwargs: Any,
) -> EventSpec:
    """Build the spec of a script event, which a background handler can await.

    Args:
        name: The name of the event.
        fn: The function creating the script event.
        callback: EventHandler that will receive the result of the script.
        timeout: Seconds an awaited call waits for the result.
        **kwargs: The script, under the name the frontend reads it from.

    Returns:
        The spec of the script event.

    Raises:
        EventHandlerValueError: If the timeout is not None or a positive,
            finite number of seconds.
    """
    if not isinstance(timeout, Unset):
        _check_browser_call_timeout(timeout, "timeout", "", EventHandlerValueError)
    spec = server_side(
        name,
        _script_signature(fn),
        **kwargs,
        callback=None
        if callback is None
        else str(
            format.format_queue_events(callback, args_spec=lambda result: [result])
        ),
    )
    return _BrowserCallSpec(handler=spec.handler, args=spec.args, timeout=timeout)


def call_script(
    javascript_code: str | Var[str],
    callback: "EventType[Any] | None" = None,
    *,
    timeout: float | Unset | None = Unset(),
) -> EventSpec:
    """Create an event handler that executes arbitrary javascript code.

    Awaited in a background event handler, outside ``async with self``, it
    returns the script's result: ``value = await rx.call_script(...)``.

    Args:
        javascript_code: The code to execute.
        callback: EventHandler that will receive the result of evaluating the javascript code.
        timeout: Seconds to wait for the result when it is awaited, or None to
            wait until it arrives. Defaults to ``rx.Config.browser_call_timeout``.

    Returns:
        EventSpec: An event that will execute the client side javascript.
    """
    if isinstance(javascript_code, str):
        # When there is VarData, include it and eval the JS code inline on the client.
        javascript_code, original_code = (
            LiteralVar.create(javascript_code),
            javascript_code,
        )
        if not javascript_code._get_all_var_data():
            # Without VarData, cast to string and eval the code in the event loop.
            javascript_code = str(Var(_js_expr=original_code))

    return _browser_call_spec(
        "_call_script", call_script, callback, timeout, javascript_code=javascript_code
    )


def call_function(
    javascript_code: str | Var,
    callback: "EventType[Any] | None" = None,
    *,
    timeout: float | Unset | None = Unset(),
) -> EventSpec:
    """Create an event handler that executes arbitrary javascript code.

    Awaited in a background event handler, outside ``async with self``, it
    returns the script's result: ``value = await rx.call_function(...)``.

    Args:
        javascript_code: The code to execute.
        callback: EventHandler that will receive the result of evaluating the javascript code.
        timeout: Seconds to wait for the result when it is awaited, or None to
            wait until it arrives. Defaults to ``rx.Config.browser_call_timeout``.

    Returns:
        EventSpec: An event that will execute the client side javascript.
    """
    javascript_code = (
        Var(javascript_code) if isinstance(javascript_code, str) else javascript_code
    )

    return _browser_call_spec(
        "_call_function", call_function, callback, timeout, function=javascript_code
    )


def run_script(
    javascript_code: str | Var,
    callback: "EventType[Any] | None" = None,
    *,
    timeout: float | Unset | None = Unset(),
) -> EventSpec:
    """Create an event handler that executes arbitrary javascript code.

    Awaited in a background event handler, outside ``async with self``, it
    returns the script's result: ``value = await rx.run_script(...)``.

    Args:
        javascript_code: The code to execute.
        callback: EventHandler that will receive the result of evaluating the javascript code.
        timeout: Seconds to wait for the result when it is awaited, or None to
            wait until it arrives. Defaults to ``rx.Config.browser_call_timeout``.

    Returns:
        EventSpec: An event that will execute the client side javascript.
    """
    javascript_code = (
        Var(javascript_code) if isinstance(javascript_code, str) else javascript_code
    )

    return call_function(
        ArgsFunctionOperation.create((), javascript_code), callback, timeout=timeout
    )


def get_event(state: "BaseState", event: str):
    """Get the event from the given state.

    Args:
        state: The state.
        event: The event.

    Returns:
        The event.
    """
    return f"{state.get_name()}.{event}"


def get_hydrate_event(state: "BaseState") -> str:
    """Get the name of the hydrate event for the state.

    Args:
        state: The state.

    Returns:
        The name of the hydrate event.
    """
    return get_event(state, constants.CompileVars.HYDRATE)


def _values_returned_from_event(event_spec_annotations: list[Any]) -> list[Any]:
    return [
        event_spec_return_type
        for event_spec_annotation in event_spec_annotations
        if (event_spec_return_type := event_spec_annotation.get("return")) is not None
        and get_origin(event_spec_return_type) is tuple
    ]


def _is_on_submit_mapping_event_arg_compatible_with_typed_dict(
    provided_event_arg_type: Any,
    callback_param_type: Any,
    key: str,
) -> bool:
    """Check whether an on_submit mapping payload can satisfy a TypedDict callback.

    This keeps the compatibility relaxation scoped to form submission payloads
    rather than applying to unrelated mapping-based event triggers.

    Args:
        provided_event_arg_type: The type produced by the event trigger.
        callback_param_type: The callback parameter annotation.
        key: The event trigger key being validated.

    Returns:
        Whether the provided event payload should be treated as compatible.
    """
    if key != constants.EventTriggers.ON_SUBMIT or not is_typeddict(
        callback_param_type
    ):
        return False

    mapping_type = get_origin(provided_event_arg_type) or provided_event_arg_type
    if not safe_issubclass(mapping_type, Mapping):
        return False

    key_type = get_args(provided_event_arg_type)[:1]
    return not key_type or typehint_issubclass(key_type[0], str)


def _check_event_args_subclass_of_callback(
    callback_params_names: list[str],
    provided_event_types: list[Any],
    callback_param_name_to_type: dict[str, Any],
    callback_name: str = "",
    key: str = "",
):
    """Check if the event handler arguments are subclass of the callback.

    Args:
        callback_params_names: The names of the callback parameters.
        provided_event_types: The event types.
        callback_param_name_to_type: The callback parameter name to type mapping.
        callback_name: The name of the callback.
        key: The key.

    Raises:
        TypeError: If the event handler arguments are invalid.
        EventHandlerArgTypeMismatchError: If the event handler arguments do not match the callback.

    # noqa: DAR401 delayed_exceptions[]
    # noqa: DAR402 EventHandlerArgTypeMismatchError
    """
    type_match_found: dict[str, bool] = {}
    delayed_exceptions: list[EventHandlerArgTypeMismatchError] = []

    for event_spec_index, event_spec_return_type in enumerate(provided_event_types):
        args = get_args(event_spec_return_type)

        args_types_without_vars = [
            arg if get_origin(arg) is not Var else get_args(arg)[0] for arg in args
        ]

        # check that args of event handler are matching the spec if type hints are provided
        for i, arg in enumerate(callback_params_names[: len(args_types_without_vars)]):
            if arg not in callback_param_name_to_type:
                continue

            type_match_found.setdefault(arg, False)
            callback_param_type = callback_param_name_to_type[arg]

            provided_type = args_types_without_vars[i]
            try:
                if isinstance(provided_type, TypeVar):
                    # A generic spec arg takes on the callback's type within its
                    # bound, or as one of its constraints; an optional callback
                    # type accepts what its non-None type does.
                    admitted_type = (
                        value_inside_optional(callback_param_type)
                        if is_optional(callback_param_type)
                        else callback_param_type
                    )
                    compare_result = any(
                        typehint_issubclass(admitted_type, admitted)
                        for admitted in provided_type.__constraints__
                        or (provided_type.__bound__ or Any,)
                    )
                else:
                    compare_result = typehint_issubclass(
                        provided_type, callback_param_type
                    ) or _is_on_submit_mapping_event_arg_compatible_with_typed_dict(
                        provided_type, callback_param_type, key
                    )
            except TypeError as te:
                callback_name_context = f" of {callback_name}" if callback_name else ""
                key_context = f" for {key}" if key else ""
                msg = f"Could not compare types {provided_type} and {callback_param_type} for argument {arg}{callback_name_context}{key_context}."
                raise TypeError(msg) from te

            if compare_result:
                type_match_found[arg] = True
                continue
            type_match_found[arg] = False
            as_annotated_in = (
                f" as annotated in {callback_name}" if callback_name else ""
            )
            delayed_exceptions.append(
                EventHandlerArgTypeMismatchError(
                    f"Event handler {key} expects {provided_type} for argument {arg} but got {callback_param_type}{as_annotated_in} instead."
                )
            )

        if all(type_match_found.values()):
            delayed_exceptions.clear()
            # A generic spec matches the callback's own types, so it is not a fallback.
            if event_spec_index and not any(
                isinstance(arg, TypeVar) for arg in args_types_without_vars
            ):
                args = get_args(provided_event_types[0])

                args_types_without_vars = [
                    arg if get_origin(arg) is not Var else get_args(arg)[0]
                    for arg in args
                ]

                expect_string = ", ".join(repr(arg) for arg in args_types_without_vars)

                given_string = ", ".join(
                    repr(callback_param_name_to_type.get(arg, Any))
                    for arg in callback_params_names
                )

                as_annotated_in = (
                    f" as annotated in {callback_name}" if callback_name else ""
                )

                logger.warning(
                    f"Event handler {key} expects ({expect_string}) -> () but got ({given_string}) -> (){as_annotated_in} instead. "
                    f"This may lead to unexpected behavior but is intentionally ignored for {key}."
                )
            break

    if delayed_exceptions:
        raise delayed_exceptions[0]


def call_event_handler(
    event_callback: EventHandler | EventSpec,
    event_spec: ArgsSpec | Sequence[ArgsSpec],
    key: str | None = None,
) -> EventSpec:
    """Call an event handler to get the event spec.

    This function will inspect the function signature of the event handler.
    If it takes in an arg, the arg will be passed to the event handler.
    Otherwise, the event handler will be called with no args.

    Args:
        event_callback: The event handler.
        event_spec: The lambda that define the argument(s) to pass to the event handler.
        key: The key to pass to the event handler.

    Returns:
        The event spec from calling the event handler.
    """
    event_spec_args, event_annotations = parse_args_spec(event_spec)

    event_spec_return_types = _values_returned_from_event(event_annotations)

    if isinstance(event_callback, EventSpec):
        parameters = event_callback.handler._parameters
        n_self_args = 1 if event_callback.handler.state is not None else 0

        check_fn_match_arg_spec(
            event_callback.handler.fn,
            parameters,
            event_spec_args,
            key,
            n_self_args + len(event_callback.args),
            event_callback.handler.fn.__qualname__,
        )

        event_callback_spec_args = _named_parameters(parameters, n_self_args)

        type_hints_of_provided_callback = event_callback.handler._get_type_hints()

        argument_names = [str(arg) for arg, value in event_callback.args]

        _check_event_args_subclass_of_callback(
            [arg for arg in event_callback_spec_args if arg not in argument_names],
            event_spec_return_types,
            type_hints_of_provided_callback,
            event_callback.handler.fn.__qualname__,
            key or "",
        )

        # Handle partial application of EventSpec args
        return event_callback.add_args(*event_spec_args)

    n_self_args = 1 if event_callback.state is not None else 0

    parameters = event_callback._parameters

    check_fn_match_arg_spec(
        event_callback.fn,
        parameters,
        event_spec_args,
        key,
        n_self_args,
        event_callback.fn.__qualname__,
    )

    if event_spec_return_types:
        event_callback_spec_args = _named_parameters(parameters, n_self_args)

        type_hints_of_provided_callback = event_callback._get_type_hints()

        _check_event_args_subclass_of_callback(
            event_callback_spec_args,
            event_spec_return_types,
            type_hints_of_provided_callback,
            event_callback.fn.__qualname__,
            key or "",
        )

    return event_callback(*event_spec_args)


def unwrap_var_annotation(annotation: GenericType):
    """Unwrap a Var annotation or return it as is if it's not Var[X].

    Args:
        annotation: The annotation to unwrap.

    Returns:
        The unwrapped annotation.
    """
    if get_origin(annotation) in (Var, ObjectVar) and (args := get_args(annotation)):
        return args[0]
    return annotation


def resolve_annotation(annotations: dict[str, Any], arg_name: str, spec: ArgsSpec):
    """Resolve the annotation for the given argument name.

    Args:
        annotations: The annotations.
        arg_name: The argument name.
        spec: The specs which the annotations come from.

    Returns:
        The resolved annotation.

    Raises:
        MissingAnnotationError: If the annotation is missing for non-lambda methods.
    """
    annotation = annotations.get(arg_name)
    if annotation is None:
        if not isinstance(spec, types.LambdaType):
            raise MissingAnnotationError(var_name=arg_name)
        return dict[str, dict]
    return annotation


@dataclasses.dataclass(
    eq=False,
    frozen=True,
    slots=True,
)
class EventArgVar(Var):
    """A placeholder for one argument of an event trigger.

    ``parse_args_spec`` passes these to the args spec, and through it to a
    lambda event function, so a value built from them can be taken apart later
    to find which of the trigger's arguments it reads.
    """

    # The JS names of every argument of the trigger, in order; this one's
    # position is its index in it.
    _signature: tuple[str, ...] = dataclasses.field(default=())


def event_arg_placeholder(var: Var) -> EventArgVar | None:
    """Get the trigger-argument placeholder ``var`` is, through any casts.

    Args:
        var: The var to look at.

    Returns:
        The placeholder, or None when ``var`` is not one.
    """
    while isinstance(var, ToOperation):
        var = var._original
    return var if isinstance(var, EventArgVar) else None


def _trigger_args_read(value: Var) -> list[EventArgVar]:
    """Find every trigger-argument placeholder a value is built from.

    Walks the value's operations like ``get_leaf_vars`` does, except that a
    function is always searched through its body: a placeholder closed over by
    a nested lambda still has to be declared, whatever else the body reads.

    Args:
        value: The value to take apart.

    Returns:
        The placeholders, in order of first appearance.
    """
    found: dict[str, EventArgVar] = {}
    stack = [value]
    while stack:
        current = stack.pop()
        while isinstance(current, ToOperation):
            current = current._original
        if isinstance(current, EventArgVar):
            found.setdefault(current._js_expr, current)
        elif isinstance(
            current, (ArgsFunctionOperation, ArgsFunctionOperationBuilder)
        ) and isinstance(current._return_expr, Var):
            stack.append(current._return_expr)
        elif (operands := _operands(current)) is not None:
            stack.extend(LiteralVar.create(operand) for operand in reversed(operands))
    return list(found.values())


def event_args_signature(value: Var) -> tuple[str, ...]:
    """Get the trigger arguments a function built around ``value`` must declare.

    An event chain calls such a function with every argument of the trigger,
    positionally, so the declaration has to cover each argument up to the last
    one ``value`` reads, in the trigger's order.

    Args:
        value: The value a trigger argument may have been built into.

    Returns:
        The JS parameter names to declare, possibly empty.
    """
    last = -1
    signature: tuple[str, ...] = ()
    for arg in _trigger_args_read(value):
        position = arg._signature.index(arg._js_expr)
        if position > last:
            last, signature = position, arg._signature
    return signature[: last + 1]


@lru_cache
def parse_args_spec(arg_spec: ArgsSpec | Sequence[ArgsSpec]):
    """Parse the args provided in the ArgsSpec of an event trigger.

    Args:
        arg_spec: The spec of the args.

    Returns:
        The parsed args.
    """
    # if there's multiple, the first is the default
    if isinstance(arg_spec, Sequence):
        annotations = [get_type_hints(one_arg_spec) for one_arg_spec in arg_spec]
        arg_spec = arg_spec[0]
    else:
        annotations = [get_type_hints(arg_spec)]

    spec = inspect.getfullargspec(arg_spec)
    signature = tuple(f"_{l_arg}" for l_arg in spec.args)

    return list(
        arg_spec(*[
            EventArgVar(_js_expr=name, _signature=signature).to(
                unwrap_var_annotation(
                    resolve_annotation(annotations[0], l_arg, spec=arg_spec)
                )
            )
            for l_arg, name in zip(spec.args, signature, strict=True)
        ])
    ), annotations


def args_specs_from_fields(
    fields_dict: Mapping[str, BaseField],
) -> dict[str, ArgsSpec | Sequence[ArgsSpec]]:
    """Get the event triggers and arg specs from the given fields.

    Args:
        fields_dict: The fields, keyed by name

    Returns:
        The args spec for any field annotated as EventHandler.
    """
    return {
        name: (
            metadata[0]
            if (
                (metadata := getattr(field.annotated_type, "__metadata__", None))
                is not None
            )
            else no_args_event_spec
        )
        for name, field in fields_dict.items()
        if field.type_origin is EventHandler
    }


# The parameter kinds that take any number of arguments, none included.
_VARIADIC_PARAMETER_KINDS = (
    inspect.Parameter.VAR_POSITIONAL,
    inspect.Parameter.VAR_KEYWORD,
)


def _named_parameters(
    parameters: Mapping[str, inspect.Parameter], n_self_args: int = 0
) -> list[str]:
    """Get the names an event handler's arguments are sent by.

    ``*args`` and ``**kwargs`` take no argument by their own name.

    Args:
        parameters: The parameters of the event handler's function.
        n_self_args: How many leading parameters take the state, which is
            not sent.

    Returns:
        The names of its other parameters, in order.
    """
    return [
        parameter.name
        for parameter in list(parameters.values())[n_self_args:]
        if parameter.kind not in _VARIADIC_PARAMETER_KINDS
    ]


def _max_positional_args(parameters: Mapping[str, inspect.Parameter]) -> int | None:
    """Get how many of a trigger's arguments a function takes by position.

    Args:
        parameters: The parameters of the function.

    Returns:
        The number of its positional parameters, or None when it takes ``*args``.
    """
    count = 0
    for parameter in parameters.values():
        if parameter.kind is inspect.Parameter.VAR_POSITIONAL:
            return None
        if parameter.kind in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        ):
            count += 1
    return count


def _check_no_required_keyword_only(
    fn: Callable, parameters: Mapping[str, inspect.Parameter], key: str | None
) -> None:
    """Reject a callable with a keyword-only parameter that has no default.

    A callable gets the trigger's arguments by position, so it never gets one.

    Args:
        fn: The callable given to the event trigger.
        parameters: Its parameters.
        key: The name of the event trigger.

    Raises:
        EventFnArgMismatchError: If it has a required keyword-only parameter.
    """
    for parameter in parameters.values():
        if (
            parameter.kind is inspect.Parameter.KEYWORD_ONLY
            and parameter.default is inspect.Parameter.empty
        ):
            msg = (
                f"Event {key} cannot pass the keyword-only argument "
                f"{parameter.name!r} of {fn}: a function given to an event "
                "trigger gets the trigger's arguments by position only. Give "
                f"{parameter.name!r} a default value, or move it before the `*` "
                "so it takes one of the trigger's arguments.\n"
                "See https://reflex.dev/docs/events/event-arguments/"
            )
            raise EventFnArgMismatchError(msg)


def check_fn_match_arg_spec(
    user_func: Callable,
    user_func_parameters: Mapping[str, inspect.Parameter],
    event_spec_args: Sequence[Var],
    key: str | None = None,
    number_of_bound_args: int = 0,
    func_name: str | None = None,
):
    """Ensures that the function signature matches the passed argument specification
    or raises an EventFnArgMismatchError if they do not.

    Args:
        user_func: The function to be validated.
        user_func_parameters: The parameters of the function to be validated.
        event_spec_args: The argument specification for the event trigger.
        key: The key of the event trigger.
        number_of_bound_args: The number of bound arguments to the function.
        func_name: The name of the function to be validated.

    Raises:
        EventFnArgMismatchError: Raised if the number of mandatory arguments do not match
    """
    # `*args` and `**kwargs` take no argument of their own; a keyword-only
    # parameter without a default is as required as a positional one.
    user_args = [
        p
        for p in user_func_parameters.values()
        if p.kind not in _VARIADIC_PARAMETER_KINDS
    ]
    # Drop the first argument if it's a bound method
    if inspect.ismethod(user_func) and user_func.__self__ is not None:
        user_args = user_args[1:]

    user_default_args = [
        p.default for p in user_args if p.default is not inspect.Parameter.empty
    ]
    number_of_user_args = len(user_args) - number_of_bound_args
    number_of_user_default_args = len(user_default_args) if user_default_args else 0

    number_of_event_args = len(event_spec_args)

    if number_of_user_args - number_of_user_default_args > number_of_event_args:
        msg = (
            f"Event {key} only provides {number_of_event_args} arguments, but "
            f"{func_name or user_func} requires at least {number_of_user_args - number_of_user_default_args} "
            "arguments to be passed to the event handler.\n"
            "See https://reflex.dev/docs/events/event-arguments/"
        )
        raise EventFnArgMismatchError(msg)


def _check_not_undecorated_state_method(value: Any, key: str | None) -> None:
    """Reject a state method that explicit event handler mode left undecorated.

    Args:
        value: The value wired to the event trigger.
        key: The name of the event trigger.

    Raises:
        EventHandlerValueError: If value is an undecorated state method.
    """
    if getattr(value, _UNDECORATED_STATE_METHOD_MARKER, False) is True:
        from reflex_base.utils.exceptions import EventHandlerValueError

        msg = (
            f"{value.__qualname__} is wired to {key or 'an event trigger'} but is not an "
            f"event handler. {_UNDECORATED_STATE_METHOD_HINT}"
        )
        raise EventHandlerValueError(msg)


def event_sequence(events: Any) -> Sequence[Any]:
    """Get events as a sequence, wrapping a single event-like value in a list.

    A str or bytes value counts as a single value. The single event kinds are
    checked first: they are the common case, and cheaper to check than the
    Sequence ABC.

    Args:
        events: A single event-like value or a sequence of them.

    Returns:
        The events as a sequence.
    """
    if (
        isinstance(events, (Event, EventSpec))
        or callable(events)
        or not is_non_string_sequence(events)
    ):
        return [events]
    return events


def call_event_fn(
    fn: Callable,
    arg_spec: ArgsSpec | Sequence[ArgsSpec],
    key: str | None = None,
) -> list["EventSpec | FunctionVar | EventVar"]:
    """Call a function to a list of event specs.

    The function should return a single event-like value or a heterogeneous
    sequence of event-like values.

    Args:
        fn: The function to call.
        arg_spec: The argument spec for the event trigger.
        key: The key to pass to the event handler.

    Returns:
        The event-like values from calling the function.

    Raises:
        EventHandlerValueError: If fn is an undecorated state method or returns
            an unusable value.
    """
    # Import here to avoid circular imports.
    from reflex_base.event import EventHandler, EventSpec
    from reflex_base.utils.exceptions import EventHandlerValueError

    _check_not_undecorated_state_method(fn, key)

    parsed_args, _ = parse_args_spec(arg_spec)

    parameters = inspect.signature(fn).parameters

    # Check that fn signature matches arg_spec
    _check_no_required_keyword_only(fn, parameters, key)
    check_fn_match_arg_spec(fn, parameters, parsed_args, key=key)

    # Call the function with as many of the parsed args as it takes.
    out = fn(*parsed_args[: _max_positional_args(parameters)])

    def _dispatch_mixed_event_var(event_like_var: Var) -> FunctionVar:
        """Wrap a mixed event-like Var into a callable frontend dispatcher.

        Args:
            event_like_var: A Var that may resolve to either an EventSpec-like object
                or a callable frontend function at runtime.

        Returns:
            A FunctionVar that dispatches runtime values as frontend calls or
            backend addEvents queueing.
        """
        alias_name = "__event_or_fn"
        alias_var = Var(_js_expr=alias_name)
        rest_args = Var(_js_expr="args")
        spread_args = Var(_js_expr="...args")

        is_function = Var(
            _js_expr=f'typeof {alias_name} === "function"',
            _var_type=bool,
        )
        # Lazy import: state_context → component → event (this module).
        from reflex_base.components.state_context import get_event_app_wraps

        add_events = FunctionStringVar.create(
            CompileVars.ADD_EVENTS,
            _var_data=VarData(
                imports=Imports.EVENTS,
                app_wraps=get_event_app_wraps(),
            ),
        )
        dispatch_expr = ternary_operation(
            is_function,
            alias_var.to(FunctionVar).call(spread_args),
            add_events.call(
                LiteralVar.create([alias_var]),
                rest_args,
                _EMPTY_EVENT_ACTIONS,
            ),
        )
        body = Var(
            _js_expr=f"const {alias_name} = {event_like_var!s}; return {dispatch_expr!s};",
            _var_data=VarData.merge(
                event_like_var._get_all_var_data(),
                dispatch_expr._get_all_var_data(),
            ),
        )
        return ArgsFunctionOperation.create(
            args_names=(),
            return_expr=body,
            rest="args",
            explicit_return=True,
        ).to(FunctionVar)

    # Convert any event specs to event specs.
    events = []
    for e in event_sequence(out):
        if isinstance(e, EventHandler):
            # An un-called EventHandler gets all of the args of the event trigger.
            e = call_event_handler(e, arg_spec, key=key)

        if isinstance(e, EventChain):
            # Nested EventChain is treated like a FunctionVar.
            e = Var.create(e)

        if (
            isinstance(e, Var)
            and not isinstance(e, (EventVar, FunctionVar))
            and get_origin(e._var_type) in (Union, types.UnionType)
            and typehint_issubclass(e._var_type, EventSpec | Callable)
        ):
            e = _dispatch_mixed_event_var(e)

        # Make sure the event spec is valid.
        if not isinstance(e, (EventSpec, FunctionVar, EventVar)):
            _check_not_undecorated_state_method(e, key)
            hint = ""
            if isinstance(e, VarOperationCall):
                hint = " Hint: use `fn.partial(...)` instead of calling the FunctionVar directly."
            msg = (
                f"Invalid event chain for {key}: {fn} -> {e!s}: A lambda inside an EventChain "
                "list must return `EventSpec | EventHandler | EventChain | EventVar | FunctionVar` "
                "or a heterogeneous sequence of these types. "
                f"Got: {type(e)}.{hint}"
            )
            raise EventHandlerValueError(msg)

        # Add the event spec to the chain.
        events.append(e)

    # Return the events.
    return events


def get_handler_args(
    event_spec: EventSpec,
) -> tuple[tuple[Var, Var], ...]:
    """Get the handler args for the given event spec.

    Args:
        event_spec: The event spec.

    Returns:
        The handler args.
    """
    args = event_spec.handler._parameters
    n_self_args = 1 if event_spec.handler.state is not None else 0

    return event_spec.args if len(args) > n_self_args else ()


def fix_events(
    events: Sequence[EventSpec | EventHandler] | None,
    token: str | None = None,
    router_data: dict[str, Any] | None = None,
) -> list[Event]:
    """Fix a list of events returned by an event handler.

    Deprecated: use Event.from_event_type instead.

    Args:
        events: The events to fix.
        token: Deprecated, ignored. Kept for backward compatibility.
        router_data: The optional router data to set in the event.

    Returns:
        The fixed events.

    Raises:
        ValueError: If the event type is not what was expected.
    """
    from reflex_base.utils.console import deprecate

    deprecate(
        feature_name="rx.event.fix_events()",
        reason="Use Event.from_event_type() instead",
        deprecation_version="0.9.0",
        removal_version="1.0",
    )
    # If the event handler returns nothing, return an empty list.
    if events is None:
        return []

    # Fix the events created by the handler.
    out = []
    for e in event_sequence(events):
        if callable(e) and getattr(e, "__name__", "") == "<lambda>":
            # A lambda was returned, assume the user wants to call it with no args.
            e = e()
        if isinstance(e, Event):
            # If the event is already an event, append it to the list.
            out.append(e)
            continue
        if not isinstance(e, (EventHandler, EventSpec)):
            e = EventHandler(fn=e)
        # Otherwise, create an event from the event spec.
        if isinstance(e, EventHandler):
            e = e()
        if not isinstance(e, EventSpec):
            msg = f"Unexpected event type, {type(e)}."
            raise ValueError(msg)
        name = format.format_event_handler(e.handler)
        payload = {k._js_expr: v._decode() for k, v in e.args}

        # Filter router_data to reduce payload size
        event_router_data = {
            k: v
            for k, v in (router_data or {}).items()
            if k in constants.route.ROUTER_DATA_INCLUDE
        }
        # Create an event and append it to the list.
        out.append(
            Event(
                name=name,
                payload=payload,
                router_data=event_router_data,
            )
        )

    return out


# These chains can be used for their side effects when no other events are desired.
stop_propagation = noop().stop_propagation
prevent_default = noop().prevent_default


class EventVar(ObjectVar, python_types=(EventSpec, EventHandler)):
    """Base class for event vars."""

    def bool(self) -> NoReturn:
        """Get the boolean value of the var.

        Raises:
            TypeError: EventVar cannot be converted to a boolean.
        """
        msg = f"Cannot convert {self._js_expr} of type {type(self).__name__} to bool."
        raise TypeError(msg)


@dataclasses.dataclass(
    eq=False,
    frozen=True,
    slots=True,
)
class LiteralEventVar(VarOperationCall, LiteralVar, EventVar):
    """A literal event var."""

    _var_value: EventSpec = dataclasses.field(default=None)  # pyright: ignore [reportAssignmentType]

    def __hash__(self) -> int:
        """Get the hash of the var.

        Returns:
            The hash of the var.
        """
        return hash((type(self).__name__, self._js_expr))

    @classmethod
    def create(
        cls,
        value: EventSpec | EventHandler,
        _var_data: VarData | None = None,
    ) -> "LiteralEventVar":
        """Create a new LiteralEventVar instance.

        Args:
            value: The value of the var.
            _var_data: The data of the var.

        Returns:
            The created LiteralEventVar instance.

        Raises:
            EventFnArgMismatchError: If the event handler takes arguments.
        """
        if isinstance(value, EventHandler):

            def no_args():
                return ()

            try:
                value = call_event_handler(value, no_args)
            except EventFnArgMismatchError:
                msg = f"Event handler {value.fn.__qualname__} used inside of a rx.cond() must not take any arguments."
                raise EventFnArgMismatchError(msg) from None

        return cls(
            _js_expr="",
            _var_type=EventSpec,
            _var_data=_var_data,
            _var_value=value,
            _func=FunctionStringVar("ReflexEvent"),
            _args=(
                # event handler name
                ".".join(
                    filter(
                        None,
                        format.get_event_handler_parts(value.handler),
                    )
                ),
                # event handler args
                {str(name): value for name, value in value.args},
                # event actions
                value.event_actions,
                # client handler name
                *([value.client_handler_name] if value.client_handler_name else []),
            ),
        )


class EventChainVar(BuilderFunctionVar, python_types=EventChain):
    """Base class for event chain vars."""

    def bool(self) -> NoReturn:
        """Get the boolean value of the var.

        Raises:
            TypeError: EventChainVar cannot be converted to a boolean.
        """
        msg = f"Cannot convert {self._js_expr} of type {type(self).__name__} to bool."
        raise TypeError(msg)


@dataclasses.dataclass(
    eq=False,
    frozen=True,
    slots=True,
)
# Note: LiteralVar is second in the inheritance list allowing it act like a
# CachedVarOperation (ArgsFunctionOperation) and get the _js_expr from the
# _cached_var_name property.
class LiteralEventChainVar(ArgsFunctionOperationBuilder, LiteralVar, EventChainVar):
    """A literal event chain var."""

    _var_value: EventChain = dataclasses.field(default=None)  # pyright: ignore [reportAssignmentType]

    def __hash__(self) -> int:
        """Get the hash of the var.

        Returns:
            The hash of the var.
        """
        return hash((type(self).__name__, self._js_expr))

    @classmethod
    def create(
        cls,
        value: EventChain,
        _var_data: VarData | None = None,
    ) -> "LiteralEventChainVar":
        """Create a new LiteralEventChainVar instance.

        Args:
            value: The value of the var.
            _var_data: The data of the var.

        Returns:
            The created LiteralEventChainVar instance.

        Raises:
            ValueError: If the invocation is not a FunctionVar.
        """
        arg_spec = (
            value.args_spec[0]
            if isinstance(value.args_spec, Sequence)
            else value.args_spec
        )
        sig = inspect.signature(arg_spec)  # pyright: ignore [reportArgumentType]
        arg_vars = ()
        if sig.parameters:
            arg_def = tuple(f"_{p}" for p in sig.parameters)
            arg_vars = tuple(Var(_js_expr=arg) for arg in arg_def)
            arg_def_expr = LiteralVar.create(list(arg_vars))
        else:
            # add a default argument for addEvents if none were specified in value.args_spec
            # used to trigger the preventDefault() on the event.
            arg_def = ("...args",)
            arg_def_expr = Var(_js_expr="args")

        if value.invocation is None:
            # Lazy import: state_context → component → event (this module).
            from reflex_base.components.state_context import get_event_app_wraps

            invocation = FunctionStringVar.create(
                CompileVars.ADD_EVENTS,
                _var_data=VarData(
                    imports=Imports.EVENTS,
                    app_wraps=get_event_app_wraps(),
                ),
            )
        else:
            invocation = value.invocation

        if invocation is not None and not isinstance(invocation, FunctionVar):
            msg = f"EventChain invocation must be a FunctionVar, got {invocation!s} of type {invocation._var_type!s}."
            raise ValueError(msg)
        assert invocation is not None

        call_args = arg_vars if sig.parameters else (Var(_js_expr="...args"),)
        statements = [
            (
                event.call(*call_args)
                if isinstance(event, FunctionVar)
                else invocation.call(
                    LiteralVar.create([LiteralVar.create(event)]),
                    arg_def_expr,
                    _EMPTY_EVENT_ACTIONS,
                )
            )
            for event in value.events
        ]

        if not statements:
            statements.append(
                invocation.call(
                    _EMPTY_EVENTS,
                    arg_def_expr,
                    _EMPTY_EVENT_ACTIONS,
                )
            )

        if len(statements) == 1 and not value.event_actions:
            return_expr = statements[0]
        else:
            statement_block = Var(
                _js_expr=f"{{{''.join(f'{statement};' for statement in statements)}}}",
            )
            if value.event_actions:
                # Lazy import: state_context → component → event (this module).
                from reflex_base.components.state_context import get_event_app_wraps

                apply_event_actions = FunctionStringVar.create(
                    CompileVars.APPLY_EVENT_ACTIONS,
                    _var_data=VarData(
                        imports=Imports.EVENTS,
                        app_wraps=get_event_app_wraps(),
                    ),
                )
                return_expr = apply_event_actions.call(
                    ArgsFunctionOperation.create((), statement_block),
                    value.event_actions,
                    *call_args,
                )
            else:
                return_expr = statement_block

        return cls(
            _js_expr="",
            _var_type=EventChain,
            _var_data=_var_data,
            _args=FunctionArgs(arg_def),
            _return_expr=return_expr,
            _var_value=value,
        )


P = TypeVarTuple("P")
Q = TypeVarTuple("Q")
V = TypeVar("V")
V2 = TypeVar("V2")
V3 = TypeVar("V3")
V4 = TypeVar("V4")
V5 = TypeVar("V5")
V6 = TypeVar("V6")
V7 = TypeVar("V7")
V8 = TypeVar("V8")
V9 = TypeVar("V9")


class EventCallback(Generic[*P], EventActionsMixin):
    """A descriptor that wraps a function to be used as an event."""

    if TYPE_CHECKING:
        # EventCallback is never instantiated: `event()` returns an
        # EventHandler. This class is only the static stand-in for it, so
        # declare the EventHandler members that `SomeState.handler` actually
        # exposes at runtime.
        fn: Callable[[Any, Unpack[P]], Any]

        @property
        def __wrapped__(self) -> Callable[[Any, Unpack[P]], Any]:
            """The decorated function.

            Returns:
                The function the handler runs.
            """
            ...

        def __await__(self) -> Generator[Any, None, Any]:
            """Run the handler in the active EventContext.

            Returns:
                The awaitable's iterator; awaiting it yields the handler's return value.
            """
            ...

    def __init__(self, func: Callable[[Any, Unpack[P]], Any]):
        """Initialize the descriptor with the function to be wrapped.

        Args:
            func: The function to be wrapped.
        """
        self.func = func

    @overload
    def __call__(  # pyright: ignore [reportOverlappingOverload]
        self: "EventCallback[()]",
    ) -> "EventSpec": ...

    @overload
    def __call__(
        self: "EventCallback[*Q]",
    ) -> "EventCallback[*Q]": ...

    # Handlers of up to four arguments get an overload per arity instead of a `self`
    # that leaves the rest to `Unpack[Q]`, which ty does not bind to the receiver
    # (astral-sh/ty#4657). This mitigates that ty bug. The `Unpack[Q]` overloads only
    # cover longer handlers, so that each receiver matches one overload per number of
    # values, and a wrong value is reported as such rather than as no overload matching.
    @overload
    def __call__(self: "EventCallback[V]", value: V | Var[V]) -> "EventSpec": ...

    # An upload spec stands in for the files, or the chunks, that reflex uploads to the
    # handler. Only as the handler's sole argument: bound args next to it aren't typed.
    @overload
    def __call__(
        self: "EventCallback[list[UploadFile]]", value: FileUpload
    ) -> "EventSpec": ...

    @overload
    def __call__(
        self: "EventCallback[UploadChunkIterator]", value: UploadFilesChunk
    ) -> "EventSpec": ...

    @overload
    def __call__(
        self: "EventCallback[V, V2]", value: V | Var[V]
    ) -> "EventCallback[V2]": ...

    @overload
    def __call__(
        self: "EventCallback[V, V2]", value: V | Var[V], value2: V2 | Var[V2]
    ) -> "EventSpec": ...

    @overload
    def __call__(
        self: "EventCallback[V, V2, V3]", value: V | Var[V]
    ) -> "EventCallback[V2, V3]": ...

    @overload
    def __call__(
        self: "EventCallback[V, V2, V3]", value: V | Var[V], value2: V2 | Var[V2]
    ) -> "EventCallback[V3]": ...

    @overload
    def __call__(
        self: "EventCallback[V, V2, V3]",
        value: V | Var[V],
        value2: V2 | Var[V2],
        value3: V3 | Var[V3],
    ) -> "EventSpec": ...

    @overload
    def __call__(
        self: "EventCallback[V, V2, V3, V4]", value: V | Var[V]
    ) -> "EventCallback[V2, V3, V4]": ...

    @overload
    def __call__(
        self: "EventCallback[V, V2, V3, V4]", value: V | Var[V], value2: V2 | Var[V2]
    ) -> "EventCallback[V3, V4]": ...

    @overload
    def __call__(
        self: "EventCallback[V, V2, V3, V4]",
        value: V | Var[V],
        value2: V2 | Var[V2],
        value3: V3 | Var[V3],
    ) -> "EventCallback[V4]": ...

    @overload
    def __call__(
        self: "EventCallback[V, V2, V3, V4]",
        value: V | Var[V],
        value2: V2 | Var[V2],
        value3: V3 | Var[V3],
        value4: V4 | Var[V4],
    ) -> "EventSpec": ...

    @overload
    def __call__(
        self: "EventCallback[V, V2, V3, V4, V5, *Q]", value: V | Var[V]
    ) -> "EventCallback[V2, V3, V4, V5, *Q]": ...

    @overload
    def __call__(
        self: "EventCallback[V, V2, V3, V4, V5, *Q]",
        value: V | Var[V],
        value2: V2 | Var[V2],
    ) -> "EventCallback[V3, V4, V5, *Q]": ...

    @overload
    def __call__(
        self: "EventCallback[V, V2, V3, V4, V5, *Q]",
        value: V | Var[V],
        value2: V2 | Var[V2],
        value3: V3 | Var[V3],
    ) -> "EventCallback[V4, V5, *Q]": ...

    @overload
    def __call__(
        self: "EventCallback[V, V2, V3, V4, V5, *Q]",
        value: V | Var[V],
        value2: V2 | Var[V2],
        value3: V3 | Var[V3],
        value4: V4 | Var[V4],
    ) -> "EventCallback[V5, *Q]": ...

    # Five to eight values bind every argument of a handler of that arity, with a
    # receiver of exactly that many arguments for the same ty bug as above, or the
    # leading arguments of a longer handler.
    @overload
    def __call__(
        self: "EventCallback[V, V2, V3, V4, V5]",
        value: V | Var[V],
        value2: V2 | Var[V2],
        value3: V3 | Var[V3],
        value4: V4 | Var[V4],
        value5: V5 | Var[V5],
    ) -> "EventSpec": ...

    @overload
    def __call__(
        self: "EventCallback[V, V2, V3, V4, V5, V6, *Q]",
        value: V | Var[V],
        value2: V2 | Var[V2],
        value3: V3 | Var[V3],
        value4: V4 | Var[V4],
        value5: V5 | Var[V5],
    ) -> "EventCallback[V6, *Q]": ...

    @overload
    def __call__(
        self: "EventCallback[V, V2, V3, V4, V5, V6]",
        value: V | Var[V],
        value2: V2 | Var[V2],
        value3: V3 | Var[V3],
        value4: V4 | Var[V4],
        value5: V5 | Var[V5],
        value6: V6 | Var[V6],
    ) -> "EventSpec": ...

    @overload
    def __call__(
        self: "EventCallback[V, V2, V3, V4, V5, V6, V7, *Q]",
        value: V | Var[V],
        value2: V2 | Var[V2],
        value3: V3 | Var[V3],
        value4: V4 | Var[V4],
        value5: V5 | Var[V5],
        value6: V6 | Var[V6],
    ) -> "EventCallback[V7, *Q]": ...

    @overload
    def __call__(
        self: "EventCallback[V, V2, V3, V4, V5, V6, V7]",
        value: V | Var[V],
        value2: V2 | Var[V2],
        value3: V3 | Var[V3],
        value4: V4 | Var[V4],
        value5: V5 | Var[V5],
        value6: V6 | Var[V6],
        value7: V7 | Var[V7],
    ) -> "EventSpec": ...

    @overload
    def __call__(
        self: "EventCallback[V, V2, V3, V4, V5, V6, V7, V8, *Q]",
        value: V | Var[V],
        value2: V2 | Var[V2],
        value3: V3 | Var[V3],
        value4: V4 | Var[V4],
        value5: V5 | Var[V5],
        value6: V6 | Var[V6],
        value7: V7 | Var[V7],
    ) -> "EventCallback[V8, *Q]": ...

    @overload
    def __call__(
        self: "EventCallback[V, V2, V3, V4, V5, V6, V7, V8]",
        value: V | Var[V],
        value2: V2 | Var[V2],
        value3: V3 | Var[V3],
        value4: V4 | Var[V4],
        value5: V5 | Var[V5],
        value6: V6 | Var[V6],
        value7: V7 | Var[V7],
        value8: V8 | Var[V8],
    ) -> "EventSpec": ...

    @overload
    def __call__(
        self: "EventCallback[V, V2, V3, V4, V5, V6, V7, V8, V9, *Q]",
        value: V | Var[V],
        value2: V2 | Var[V2],
        value3: V3 | Var[V3],
        value4: V4 | Var[V4],
        value5: V5 | Var[V5],
        value6: V6 | Var[V6],
        value7: V7 | Var[V7],
        value8: V8 | Var[V8],
    ) -> "EventCallback[V9, *Q]": ...

    def __call__(self, *values) -> "EventCallback | EventSpec":  # pyright: ignore [reportInconsistentOverload]
        """Call the function with the values.

        Args:
            *values: The values to call the function with.

        Returns:
            The function with the values.
        """
        return self.func(*values)  # pyright: ignore [reportArgumentType]

    @overload
    def __get__(
        self: "EventCallback[*P]", instance: None, owner: Any
    ) -> "EventCallback[*P]": ...

    @overload
    def __get__(
        self: "EventCallback[*P]", instance: "BaseState", owner: Any
    ) -> "Callable[[Unpack[P]], Any]": ...

    # Only a state binds its handlers. Anywhere else, e.g. in a component or
    # dataclass field, a stored callback reads back as the callback itself.
    @overload
    def __get__(
        self: "EventCallback[*P]", instance: object, owner: Any
    ) -> "EventCallback[*P]": ...

    def __get__(self, instance: Any, owner: Any) -> Callable:
        """Get the function with the instance bound to it.

        Args:
            instance: The instance to bind to the function.
            owner: The owner of the function.

        Returns:
            The function with the instance bound to it
        """
        if instance is None:
            return self.func

        return partial(self.func, instance)


class LambdaEventCallback(Protocol[*P]):
    """A protocol for a lambda event callback."""

    __code__: types.CodeType

    @overload
    def __call__(self: "LambdaEventCallback[()]") -> Any: ...

    @overload
    def __call__(self: "LambdaEventCallback[V]", value: Var[V], /) -> Any: ...

    @overload
    def __call__(
        self: "LambdaEventCallback[V, V2]", value: Var[V], value2: Var[V2], /
    ) -> Any: ...

    @overload
    def __call__(
        self: "LambdaEventCallback[V, V2, V3]",
        value: Var[V],
        value2: Var[V2],
        value3: Var[V3],
        /,
    ) -> Any: ...

    def __call__(self, *args: Var) -> Any:
        """Call the lambda with the args.

        Args:
            *args: The args to call the lambda with.
        """


ARGS = TypeVarTuple("ARGS")


LAMBDA_OR_STATE = TypeAliasType(
    "LAMBDA_OR_STATE",
    LambdaEventCallback[*ARGS] | EventCallback[*ARGS],
    type_params=(ARGS,),
)


# A Sequence rather than a list: lists are invariant, so a `list[EventSpec]`
# variable would not count as a list of every kind of event.
ItemOrList = V | Sequence[V]

BASIC_EVENT_TYPES = TypeAliasType(
    "BASIC_EVENT_TYPES", EventSpec | EventHandler | Var[Any], type_params=()
)

IndividualEventType = TypeAliasType(
    "IndividualEventType",
    LAMBDA_OR_STATE[*ARGS] | BASIC_EVENT_TYPES,
    type_params=(ARGS,),
)

EventType = TypeAliasType(
    "EventType",
    ItemOrList[LAMBDA_OR_STATE[*ARGS] | BASIC_EVENT_TYPES],
    type_params=(ARGS,),
)


if TYPE_CHECKING:
    from reflex.state import BaseState


class EventDecorator(Protocol):
    """The decorator ``rx.event(...)`` returns."""

    # A repeated @rx.event decorates the handler the inner one returned.
    @overload
    def __call__(self, func: EventCallback[*P]) -> EventCallback[*P]: ...

    @overload
    def __call__(
        self, func: "Callable[[BASE_STATE, Unpack[P]], Any]"
    ) -> EventCallback[*P]: ...

    def __call__(
        self, func: "EventCallback[*P] | Callable[[BASE_STATE, Unpack[P]], Any]"
    ) -> EventCallback[*P]:
        """Wrap a function to be used as an event.

        Args:
            func: The function to wrap.
        """
        ...


class EventNamespace:
    """A namespace for event related classes."""

    # The re-exports are explicit aliases, so mypy reads `rx.event.EventSpec` as
    # a type. A generic one is re-imported instead, so `rx.event.EventCallback[int]`
    # is valid for every checker: pyright reads an explicit alias of a generic as
    # already specialized, and mypy reads a plain assignment here as a variable.

    # Core Event Classes
    Event: TypeAlias = Event
    EventActionsMixin: TypeAlias = EventActionsMixin
    EventHandler: TypeAlias = EventHandler
    EventSpec: TypeAlias = EventSpec
    CallableEventSpec: TypeAlias = CallableEventSpec
    _BrowserCallSpec: TypeAlias = _BrowserCallSpec
    EventChain: TypeAlias = EventChain
    EventVar: TypeAlias = EventVar
    LiteralEventVar: TypeAlias = LiteralEventVar
    EventChainVar: TypeAlias = EventChainVar
    LiteralEventChainVar: TypeAlias = LiteralEventChainVar
    from reflex_base.event import EventCallback as EventCallback
    from reflex_base.event import LambdaEventCallback as LambdaEventCallback

    # Javascript Event Classes
    JavascriptHTMLInputElement: TypeAlias = JavascriptHTMLInputElement
    JavascriptInputEvent: TypeAlias = JavascriptInputEvent
    JavascriptKeyboardEvent: TypeAlias = JavascriptKeyboardEvent
    JavascriptMouseEvent: TypeAlias = JavascriptMouseEvent
    JavascriptPointerEvent: TypeAlias = JavascriptPointerEvent

    # Type Info Classes
    KeyInputInfo: TypeAlias = KeyInputInfo
    MouseEventInfo: TypeAlias = MouseEventInfo
    PointerEventInfo: TypeAlias = PointerEventInfo
    from reflex_base.event import IdentityEventReturn as IdentityEventReturn

    # File Upload
    FileUpload: TypeAlias = FileUpload
    UploadFilesChunk: TypeAlias = UploadFilesChunk

    # Type Aliases
    from reflex_base.event import LAMBDA_OR_STATE as LAMBDA_OR_STATE
    from reflex_base.event import EventType as EventType

    BASIC_EVENT_TYPES: TypeAlias = BASIC_EVENT_TYPES
    from reflex_base.event import IndividualEventType as IndividualEventType

    # Constants
    BACKGROUND_TASK_MARKER = BACKGROUND_TASK_MARKER
    SUPERSEDES_MARKER = SUPERSEDES_MARKER
    EVENT_ACTIONS_MARKER = EVENT_ACTIONS_MARKER
    _EVENT_FIELDS = _EVENT_FIELDS
    _UNDECORATED_STATE_METHOD_MARKER = _UNDECORATED_STATE_METHOD_MARKER
    _UNDECORATED_STATE_METHOD_HINT = _UNDECORATED_STATE_METHOD_HINT
    FORM_DATA = FORM_DATA
    FORM_SUBMIT_MAPPING = FORM_SUBMIT_MAPPING
    upload_files = upload_files
    upload_files_chunk = upload_files_chunk
    stop_propagation = stop_propagation
    prevent_default = prevent_default
    event_sequence = staticmethod(event_sequence)

    # Private/Internal Functions
    resolve_upload_handler_param = staticmethod(resolve_upload_handler_param)
    resolve_upload_chunk_handler_param = staticmethod(
        resolve_upload_chunk_handler_param
    )
    _values_returned_from_event = staticmethod(_values_returned_from_event)
    _is_bound_event_handler = staticmethod(_is_bound_event_handler)
    _check_not_undecorated_state_method = staticmethod(
        _check_not_undecorated_state_method
    )
    _check_event_args_subclass_of_callback = staticmethod(
        _check_event_args_subclass_of_callback
    )

    @overload
    def __new__(
        cls,
        func: None = None,
        *,
        background: bool | None = None,
        supersedes: bool | None = None,
        stop_propagation: bool | None = None,
        prevent_default: bool | None = None,
        throttle: int | None = None,
        debounce: int | None = None,
        temporal: bool | None = None,
    ) -> EventDecorator: ...

    @overload
    def __new__(
        cls,
        func: EventCallback[*P],
        *,
        background: bool | None = None,
        supersedes: bool | None = None,
        stop_propagation: bool | None = None,
        prevent_default: bool | None = None,
        throttle: int | None = None,
        debounce: int | None = None,
        temporal: bool | None = None,
    ) -> EventCallback[*P]: ...

    @overload
    def __new__(
        cls,
        func: "Callable[[BASE_STATE, Unpack[P]], Any]",
        *,
        background: bool | None = None,
        supersedes: bool | None = None,
        stop_propagation: bool | None = None,
        prevent_default: bool | None = None,
        throttle: int | None = None,
        debounce: int | None = None,
        temporal: bool | None = None,
    ) -> EventCallback[*P]: ...

    def __new__(
        cls,
        func: "Callable[..., Any] | None" = None,
        *,
        background: bool | None = None,
        supersedes: bool | None = None,
        stop_propagation: bool | None = None,
        prevent_default: bool | None = None,
        throttle: int | None = None,
        debounce: int | None = None,
        temporal: bool | None = None,
    ) -> "EventCallback | EventDecorator":
        """Wrap a function to be used as an event.

        Args:
            func: The function to wrap.
            background: Whether the event should be run in the background. Defaults to False.
            supersedes: Whether enqueuing the event cancels the previous unfinished
                chain of the same event for the same client token (latest-wins).
                Cancellation is cooperative, so a handler that never yields to the
                event loop is not interrupted. Defaults to False.
            stop_propagation: Whether to stop the event from bubbling up the DOM tree.
            prevent_default: Whether to prevent the default behavior of the event.
            throttle: Throttle the event handler to limit calls (in milliseconds).
            debounce: Debounce the event handler to delay calls (in milliseconds).
            temporal: Whether the event should be dropped when the backend is down.

        Returns:
            The wrapped function.

        Raises:
            TypeError: If background is True and the function is not a coroutine or async generator,
                or the function is a handler already bound to a state. # noqa: DAR402
        """

        def _explicit_event_actions() -> dict[str, Any]:
            """Collect the event actions passed to the decorator.

            Returns:
                Every action that is not None, False and 0 included.
            """
            return {
                key: value
                for key, value in (
                    ("stopPropagation", stop_propagation),
                    ("preventDefault", prevent_default),
                    ("throttle", throttle),
                    ("debounce", debounce),
                    ("temporal", temporal),
                )
                if value is not None
            }

        def wrapper(func: Callable[..., Any]) -> EventCallback:
            if isinstance(func, (staticmethod, classmethod)):
                # Never an event handler; left as it is, like before.
                console.deprecate(
                    feature_name="@rx.event on a staticmethod or classmethod",
                    reason="The decorator has no effect there; remove it.",
                    deprecation_version="0.11.0",
                    removal_version="1.0",
                )
                return func  # pyright: ignore [reportReturnType]
            # A repeated @rx.event decorates the same function again: the
            # markers accumulate on it and these options win where both set one.
            inner_actions: Mapping[str, Any] = {}
            registered = False
            if isinstance(func, EventHandler):
                registered = func.state is not None
                if registered and "." in func.fn.__qualname__:
                    # A method bound to a state: its function is that state's.
                    msg = f"`{func.fn.__qualname__}` is already an event handler; decorate its function instead."
                    raise TypeError(msg)
                inner_actions = func.event_actions
                func = func.fn
            if background is not None:
                if (
                    background
                    and not inspect.iscoroutinefunction(func)
                    and not inspect.isasyncgenfunction(func)
                ):
                    msg = "Background task must be async function or generator."
                    raise TypeError(msg)
                setattr(func, BACKGROUND_TASK_MARKER, background)
            if supersedes is not None:
                setattr(func, SUPERSEDES_MARKER, supersedes)
            # A registered handler was checked before its rename, which
            # starts with "_" for a module named like `__main__`.
            if not registered and getattr(func, "__name__", "").startswith("_"):
                msg = "Event handlers cannot be private."
                raise ValueError(msg)

            # The markers stay on the function: a mixin's handler is copied
            # per concrete state from its function, and the handler reads
            # them from there.
            event_actions = _explicit_event_actions()
            if inner_actions:
                # An explicit False or 0 turns off the inner decorator's action.
                event_actions = {**inner_actions, **event_actions}
            elif not any(event_actions.values()):
                # Alone, actions that are all False or 0 are no actions.
                event_actions = {}
            if event_actions:
                setattr(func, EVENT_ACTIONS_MARKER, event_actions)

            qualname: str | None = getattr(func, "__qualname__", None)

            if qualname and (
                len(func_path := qualname.split(".")) == 1
                or func_path[-2] == "<locals>"
            ):
                # A plain function: a decentralized handler when its first
                # parameter is a state, registered now under a
                # module-qualified name.
                from reflex.state import BaseState

                types = get_type_hints(func)
                state_arg_name = next(iter(inspect.signature(func).parameters), None)
                state_cls = state_arg_name and types.get(state_arg_name)
                if not (
                    isinstance(state_cls, type) and issubclass(state_cls, BaseState)
                ):
                    console.deprecate(
                        feature_name="@rx.event on a function without a state parameter",
                        reason=(
                            f"`{qualname}` stays a plain function and is not an "
                            "event handler; remove the decorator."
                        ),
                        deprecation_version="0.11.0",
                        removal_version="1.0",
                    )
                    return func  # pyright: ignore [reportReturnType]
                if registered:
                    # Already renamed: re-register it under the same name.
                    name = qualname
                else:
                    name = (
                        (func.__module__ + "." + qualname)
                        .replace(".", "_")
                        .replace("<locals>", "_")
                        .removeprefix("_")
                    )
                    object.__setattr__(func, "__name__", name)
                    object.__setattr__(func, "__qualname__", name)
                state_cls._add_event_handler(name, func)
                return getattr(state_cls, name)

            # A method: bound to its state class by __set_name__ when the
            # class body is executed.
            return EventHandler(fn=func, event_actions=event_actions)  # pyright: ignore [reportReturnType]

        if func is not None:
            return wrapper(func)
        return wrapper  # pyright: ignore [reportReturnType]

    get_event = staticmethod(get_event)
    get_hydrate_event = staticmethod(get_hydrate_event)
    fix_events = staticmethod(fix_events)
    call_event_handler = staticmethod(call_event_handler)
    call_event_fn = staticmethod(call_event_fn)
    get_handler_args = staticmethod(get_handler_args)
    check_fn_match_arg_spec = staticmethod(check_fn_match_arg_spec)
    resolve_annotation = staticmethod(resolve_annotation)
    parse_args_spec = staticmethod(parse_args_spec)
    EventArgVar = EventArgVar
    event_arg_placeholder = staticmethod(event_arg_placeholder)
    event_args_signature = staticmethod(event_args_signature)
    args_specs_from_fields = staticmethod(args_specs_from_fields)
    unwrap_var_annotation = staticmethod(unwrap_var_annotation)

    # Event Spec Functions
    passthrough_event_spec = staticmethod(passthrough_event_spec)
    input_event = staticmethod(input_event)
    int_input_event = staticmethod(int_input_event)
    float_input_event = staticmethod(float_input_event)
    checked_input_event = staticmethod(checked_input_event)
    key_event = staticmethod(key_event)
    pointer_event_spec = staticmethod(pointer_event_spec)
    no_args_event_spec = staticmethod(no_args_event_spec)
    on_submit_event = staticmethod(on_submit_event)
    on_submit_string_event = staticmethod(on_submit_string_event)

    # Server Side Events
    server_side = staticmethod(server_side)
    redirect = staticmethod(redirect)
    console_log = staticmethod(console_log)
    noop = staticmethod(noop)
    back = staticmethod(back)
    window_alert = staticmethod(window_alert)
    set_focus = staticmethod(set_focus)
    blur_focus = staticmethod(blur_focus)
    scroll_to = staticmethod(scroll_to)
    set_value = staticmethod(set_value)
    remove_cookie = staticmethod(remove_cookie)
    clear_local_storage = staticmethod(clear_local_storage)
    remove_local_storage = staticmethod(remove_local_storage)
    clear_session_storage = staticmethod(clear_session_storage)
    remove_session_storage = staticmethod(remove_session_storage)

    @overload
    @staticmethod
    def set_clipboard(content: str | Var[str]) -> EventSpec: ...

    @overload
    @staticmethod
    def set_clipboard(*, url: str | Var[str]) -> EventSpec: ...

    @staticmethod
    def set_clipboard(
        content: str | Var[str] | Unset = Unset(),
        *,
        url: str | Var[str] | Unset = Unset(),
    ) -> EventSpec:
        """Set the clipboard to the given text, or to text fetched from a URL.

        Delegates to the module-level implementation; see its docstring.

        Args:
            content: The text to copy. Base behavior; explicit None accepted.
            url: A URL whose text content is fetched and copied.

        Returns:
            The event spec for the clipboard write.

        Raises:
            TypeError: If neither content nor url is supplied.
            ValueError: If both are supplied, or url is None or empty.
        """
        return _set_clipboard_impl(content, url=url)

    download = staticmethod(download)
    call_script = staticmethod(call_script)
    call_function = staticmethod(call_function)
    run_script = staticmethod(run_script)
    # For Var.dispatch_value, which imports it lazily.
    _dispatch_value = staticmethod(_dispatch_value)
    __file__ = __file__

    @property
    def BaseState(self) -> "type[BaseState]":  # noqa: N802
        """The BaseState class.

        A reference to BaseState is needed for doc generation when resolving
        type hints, so add it to the namespace late to avoid circular import
        issues.

        Returns:
            The BaseState class.
        """
        from reflex.state import BaseState

        return BaseState


event = EventNamespace
event.event = event  # pyright: ignore[reportAttributeAccessIssue]
_this = sys.modules[__name__]
event.__path__ = _this.__path__  # pyright: ignore[reportAttributeAccessIssue]
event.__spec__ = _this.__spec__  # pyright: ignore[reportAttributeAccessIssue]
event.__package__ = _this.__package__  # pyright: ignore[reportAttributeAccessIssue]
sys.modules[__name__] = event  # pyright: ignore[reportArgumentType]
