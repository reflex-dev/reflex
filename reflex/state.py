"""Define the reflex state specification."""

from __future__ import annotations

import builtins
import dataclasses
import functools
import hashlib
import inspect
import json
import logging
import operator
import pickle
import re
import sys
from collections.abc import Callable, Iterable, Iterator, Sequence
from datetime import timedelta
from hashlib import md5
from types import FunctionType
from typing import (
    TYPE_CHECKING,
    Any,
    BinaryIO,
    ClassVar,
    ParamSpec,
    Self,
    TypeVar,
    cast,
    get_type_hints,
    overload,
)

from reflex_base import constants
from reflex_base.config import get_state_auto_setters, get_state_explicit_event_handlers
from reflex_base.environment import PerformanceMode, auto_reload_cooldown, environment
from reflex_base.event import (
    _UNDECORATED_STATE_METHOD_MARKER,
    BACKGROUND_TASK_MARKER,
    EVENT_ACTIONS_MARKER,
    SUPERSEDES_MARKER,
    Event,
    EventHandler,
    EventSpec,
    call_script,
)
from reflex_base.registry import RegistrationContext
from reflex_base.utils.exceptions import (
    DynamicComponentInvalidSignatureError,
    DynamicRouteArgShadowsStateVarError,
    ReflexRuntimeError,
    SetUndefinedStateVarError,
    StateMismatchError,
    StateSchemaMismatchError,
    StateSerializationError,
    StateTooLargeError,
    UnretrievableVarValueError,
)
from reflex_base.utils.exceptions import ImmutableStateError as ImmutableStateError
from reflex_base.utils.log import dedupe_once
from reflex_base.utils.serializers import serializer
from reflex_base.utils.types import _isinstance
from reflex_base.vars import Field, VarData, field
from reflex_base.vars.base import (
    ComputedVar,
    DynamicRouteVar,
    EvenMoreBasicBaseState,
    ToOperation,
    Var,
    _declared_value,
    _inherited_value,
    _is_descriptor,
    _private_prefixes,
    _slot_names,
    _validate_state_name,
    computed_var,
    dispatch,
    is_computed_var,
)
from rich.markup import escape

import reflex.istate.dynamic
from reflex import event
from reflex.istate import HANDLED_PICKLE_ERRORS, debug_failed_pickles
from reflex.istate.data import (
    HeaderData,
    PageData,
    ReflexURL,
    RouterData,
    RouterDataVar,
    SessionData,
    URLData,
)
from reflex.istate.delta import (
    Delta,
    DeltaMapping,
    _replay_client_storage,
    _resolve_delta,
    build_delta,
    clean_state,
    resolve_delta,
)
from reflex.istate.proxy import ImmutableMutableProxy as ImmutableMutableProxy
from reflex.istate.proxy import MutableProxy
from reflex.istate.storage import ClientStorageBase
from reflex.minify import (
    MINIFY_JSON,
    ensure_minify_resolver_for_active_context,
    get_state_full_path,
)
from reflex.utils import console, format, types
from reflex.utils.exec import is_testing_env


@functools.cache
def _stale_pickle_keys(cls: type[BaseState]) -> frozenset[str]:
    """Get the keys of pickles that are not restored into the instance dict.

    Args:
        cls: The state class.

    Returns:
        The slot names of the class, now holding bookkeeping, the RouterData
        entry from before the router split (not `constants.ROUTER`: the name is
        frozen into payloads already on disk) and the fields inherited from a
        parent state, whose values live on the instance of the state declaring
        them.
    """
    return frozenset(
        {"router"}.union(
            *(_slot_names(vars(klass)) for klass in cls.__mro__),
            (name for name, f in cls.__fields__.items() if f._owner is not cls),
        )
    )


# Shared empty router defaults. Each is a frozen dataclass whose members are
# themselves immutable, so one instance can back every state's field instead
# of being rebuilt per state.
_DEFAULT_SESSION_DATA = SessionData()
_DEFAULT_HEADER_DATA = HeaderData()
_DEFAULT_URL_DATA = URLData()

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from reflex_base.components.component import Component

# As early as possible, so that Vars modules build from state Vars at import
# already use the configured names (e.g. granian prod workers import the app
# module directly, bypassing get_app); a later install only rebuilds the Vars
# each state holds.
ensure_minify_resolver_for_active_context()


if TYPE_CHECKING:

    def _typing_event(fn: Callable[..., Any]) -> EventHandler:
        """Type a state method as the ``EventHandler`` it becomes. No-op at runtime.

        Args:
            fn: The method to mark.

        Returns:
            ``fn`` typed as an ``EventHandler``.
        """
        ...

else:

    def _typing_event(fn: Callable[..., Any]) -> Callable[..., Any]:
        return fn


var = computed_var


# If the state is this large, it's considered a performance issue.
TOO_LARGE_SERIALIZED_STATE = environment.REFLEX_STATE_SIZE_LIMIT.get() * 1024
# Only warn about each state class size once.
_WARNED_ABOUT_STATE_SIZE: set[str] = set()


# For BaseState.get_var_value
VAR_TYPE = TypeVar("VAR_TYPE")


def _substate_key(
    token: str,
    state_cls_or_name: BaseState | type[BaseState] | str | Sequence[str],
) -> str:
    """Get the substate key.

    Args:
        token: The token of the state.
        state_cls_or_name: The state class/instance or name or sequence of name parts.

    Returns:
        The substate key.
    """
    if isinstance(state_cls_or_name, BaseState) or (
        isinstance(state_cls_or_name, type) and issubclass(state_cls_or_name, BaseState)
    ):
        state_cls_or_name = state_cls_or_name.get_full_name()
    elif isinstance(state_cls_or_name, (list, tuple)):
        state_cls_or_name = ".".join(state_cls_or_name)
    return f"{token}_{state_cls_or_name}"


def _split_substate_key(substate_key: str) -> tuple[str, str]:
    """Split the substate key into token and state name.

    Args:
        substate_key: The substate key.

    Returns:
        Tuple of token and state name.
    """
    token, _, state_name = substate_key.partition("_")
    return token, state_name


@dataclasses.dataclass(frozen=True, init=False)
class EventHandlerSetVar(EventHandler):
    """A special event handler to wrap setvar functionality."""

    def __init__(self, state_cls: type[BaseState]):
        """Initialize the EventHandlerSetVar.

        Args:
            state_cls: The state class that vars will be set on.
        """
        super().__init__(
            fn=type(self).setvar,
            state=state_cls,
        )

    def __hash__(self):
        """Get the hash of the event handler.

        Returns:
            The hash of the event handler.
        """
        return hash((
            tuple(self.event_actions.items()),
            self.fn,
            self.state_full_name,
            self.state,
        ))

    def setvar(self, var_name: str, value: Any):
        """Set the state variable to the value of the event.

        Note: `self` here will be an instance of the state, not EventHandlerSetVar.

        Args:
            var_name: The name of the variable to set.
            value: The value to set the variable to.
        """
        getattr(self, constants.SETTER_PREFIX + var_name)(value)

    def __call__(self, *args: Any) -> EventSpec:
        """Performs pre-checks and munging on the provided args that will become an EventSpec.

        Args:
            *args: The event args.

        Returns:
            The (partial) EventSpec that will be used to create the event to setvar.

        Raises:
            AttributeError: If the given Var name does not exist on the state.
            EventHandlerValueError: If the given Var name is not a str
            NotImplementedError: If the setter for the given Var is async
        """
        from reflex_base.utils.exceptions import EventHandlerValueError

        if args:
            if not isinstance(args[0], str):
                msg = f"Var name must be passed as a string, got {args[0]!r}"
                raise EventHandlerValueError(msg)

            handler = getattr(self.state, constants.SETTER_PREFIX + args[0], None)

            # Check that the requested Var setter exists on the State at compile time.
            if handler is None:
                msg = f"Variable `{args[0]}` cannot be set on `{self.state_full_name}`"
                raise AttributeError(msg)

            if inspect.iscoroutinefunction(handler.fn):
                msg = f"Setter for {args[0]} is async, which is not supported."
                raise NotImplementedError(msg)

        return super().__call__(*args)


def get_var_for_field(cls: type[BaseState], name: str, f: Field) -> Var:
    """Get a Var instance for a state field.

    Args:
        cls: The state class.
        name: The name of the field.
        f: The Field instance.

    Returns:
        The Var instance.
    """
    return dispatch(
        field_name=format.format_state_var(cls, name),
        var_data=VarData.from_state(cls, name),
        result_var_type=f.outer_type_,
    )


RETURN = TypeVar("RETURN")
PARAMS = ParamSpec("PARAMS")


def _override_base_method(fn: Callable[PARAMS, RETURN]) -> Callable[PARAMS, RETURN]:
    """Mark a method as overriding a base method.

    Args:
        fn: The function to mark.

    Returns:
        The marked function.
    """
    fn.__override_base_method__ = True  # pyright: ignore[reportFunctionMemberAccess]
    return fn


def _cache_per_class(
    fn: Callable[[type[BaseState]], RETURN],
) -> Callable[[type[BaseState]], RETURN]:
    """Cache immutable metadata on the class that owns it.

    The value lives in a dict that ``BaseState.__init_subclass__`` gives each
    class, so subclasses never inherit their parent's cached result, lookups
    stay O(1) however many state classes an app defines, and the cache dies
    with its class.

    Args:
        fn: The class method to cache.

    Returns:
        A method that computes its value once per class.
    """
    cache_key = fn.__name__

    @functools.wraps(fn)
    def wrapped(cls: type[BaseState]) -> RETURN:
        """Return the metadata owned by this class.

        Args:
            cls: The state class.

        Returns:
            The cached metadata.
        """
        # Every class has its own dict, so a plain attribute read finds it, and
        # costs less than building a cls.__dict__ proxy on every state write.
        cache = cls._reflex_internal_class_cache
        try:
            return cache[cache_key]
        except KeyError:
            value = fn(cls)
            cache[cache_key] = value
            return value

    return wrapped


def _has_data_descriptor(cls: type, name: str) -> bool:
    """Whether the class provides a descriptor that handles assignment for `name`.

    Reads the class dicts directly; `getattr` would run the descriptor.

    Args:
        cls: The class to look the name up on.
        name: The attribute name.

    Returns:
        True if the first class defining the name binds it to a data descriptor.
    """
    for klass in cls.__mro__:
        if name in klass.__dict__:
            return hasattr(type(klass.__dict__[name]), "__set__")
    return False


@_cache_per_class
def _plain_private_prefixes(cls: type[BaseState]) -> tuple[str, ...]:
    """Get the prefixes of the names a state sets as plain private attributes.

    Names starting with a double underscore, like dunders and computed var
    caches, are plain attributes, and so are private names a class of the
    state mangles, from the name the class was defined with: a locally defined
    state is renamed after its body is compiled.

    Args:
        cls: The state class.

    Returns:
        The private prefixes of the class, each base and each mixin.
    """
    return tuple(
        dict.fromkeys(
            prefix
            for klass in cls.__mro__
            for prefix in _private_prefixes(
                klass.__dict__.get("__original_name__", klass.__name__)
            )
        )
    )


def _is_plain_private_name(cls: type[BaseState], name: str) -> bool:
    """Whether assigning a name sets a plain private attribute rather than a var.

    Args:
        cls: The state class.
        name: The attribute name.

    Returns:
        True for dunders and names mangled by the class, a base or a mixin.
    """
    # Every dunder or mangled name contains a double underscore.
    return "__" in name and name.startswith(_plain_private_prefixes(cls))


def _bind_attr(cls: type, name: str, value: Any) -> None:
    """Set a descriptor on a class, binding it to the class as class creation does.

    Bypass the metaclass guard against replacing a state var: a field copied from
    a mixin replaces the mixin's on purpose.

    Args:
        cls: The class.
        name: The attribute name.
        value: The descriptor.
    """
    type.__setattr__(cls, name, value)
    value.__set_name__(cls, name)


def _router_fget(self: BaseState) -> RouterData:
    """Assemble the RouterData view over the per-field router vars.

    Args:
        self: The state instance.

    Returns:
        The RouterData for the current connection and page.
    """
    return RouterData(
        session=self.rx_router_session,
        headers=self.rx_router_headers,
        _page=self.rx_router_page,
        # URLData.href always holds a ReflexURL at runtime (see URLData).
        url=cast("ReflexURL", self.rx_router_url.href),
        route_id=self.rx_router_route_id,
    )


def _router_fset(self: BaseState, value: RouterData) -> None:
    """Decompose a RouterData assignment into the per-field router vars.

    Args:
        self: The state instance.
        value: The RouterData to store.
    """
    self.rx_router_session = value.session
    self.rx_router_headers = value.headers
    self.rx_router_page = value._page
    self.rx_router_url = URLData.from_url(value.url)
    self.rx_router_route_id = value.route_id


def _get_router_var(cls: type[BaseState]) -> RouterDataVar:
    """Get (or build and cache) the router switchboard var for a state class.

    Args:
        cls: The state class the ``router`` attribute was accessed on.

    Returns:
        The RouterDataVar over the root state's per-field router vars.
    """
    root_cls = cls.get_root_state()
    router_var = root_cls.__dict__.get("_reflex_router_var")
    if router_var is None:
        base_vars = root_cls.base_vars
        if constants.ROUTER_SESSION not in base_vars:
            # BaseState itself and mixins never initialize base vars; give
            # introspection-style access an unbound switchboard.
            return RouterDataVar(_js_expr="", _var_type=RouterData)
        router_var = RouterDataVar.create(
            session=base_vars[constants.ROUTER_SESSION],
            headers=base_vars[constants.ROUTER_HEADERS],
            page=base_vars[constants.ROUTER_PAGE],
            url=base_vars[constants.ROUTER_URL],
            route_id=base_vars[constants.ROUTER_ROUTE_ID],
            # Name the `router` attribute the switchboard stands for, so
            # `get_var_value(State.router)` resolves it through the property
            # and hands back the composed RouterData, as it does on a state
            # with a single `router` base var.
            _var_data=VarData(
                state=root_cls._get_default_full_name(), field_name=constants.ROUTER
            ),
        )
        root_cls._reflex_router_var = router_var
    return router_var


class _RouterDescriptor(property):
    """Property exposing the per-field router vars as a single ``router`` attribute.

    Instance access composes a ``RouterData`` view from the per-field router
    vars and assignment decomposes one into them, so existing reads and writes
    of ``state.router`` keep working unchanged. Class-level access returns the
    ``RouterDataVar`` switchboard, resolving ``State.router.<attr>`` to the
    underlying per-field base var. Subclassing ``property`` keeps the state
    field machinery from treating this as a base var and lets ComputedVar
    dependency tracking recurse into the getter, so any computed var reading
    ``self.router`` depends on the per-field vars.
    """

    if TYPE_CHECKING:

        @overload
        def __get__(self, instance: None, owner: type, /) -> RouterDataVar: ...

        @overload
        def __get__(self, instance: BaseState, owner: type, /) -> RouterData: ...

        def __get__(self, instance: Any, owner: type | None = None, /) -> Any:
            """Get the switchboard var (class) or RouterData view (instance).

            Args:
                instance: The state instance, or None for class access.
                owner: The class through which the attribute was accessed.

            Returns:
                The RouterDataVar for class access, or the RouterData view.
            """

        def __set__(self, instance: Any, value: RouterData) -> None:
            """Set the router data on the instance.

            Args:
                instance: The state instance.
                value: The RouterData to store.
            """

    else:

        def __get__(self, instance: Any, owner: type | None = None, /):
            """Get the switchboard var (class) or RouterData view (instance).

            Args:
                instance: The state instance, or None for class access.
                owner: The class through which the attribute was accessed.

            Returns:
                The RouterDataVar for class access, or the RouterData view.
            """
            if instance is None:
                return _get_router_var(owner)
            return super().__get__(instance, owner)


all_base_state_classes: dict[str, None] = {}

# The fields holding router data, which reset() leaves alone.
_ROUTER_FIELD_NAMES = frozenset((*constants.ROUTER_VARS, constants.ROUTER_DATA))


_WRAPPED_HANDLER_DEPRECATION = "Decorators above @rx.event"

# What a wrapper stacked above @rx.event takes over from the function it
# wraps: what functools.wraps copied from a plain function (its name, module,
# docstring and the annotations the payload coercion reads, which it took
# from the EventHandler class instead) and the markers @rx.event set on it.
_STACKED_HANDLER_ATTRIBUTES = (
    "__module__",
    "__name__",
    "__qualname__",
    "__doc__",
    "__annotations__",
    BACKGROUND_TASK_MARKER,
    SUPERSEDES_MARKER,
    EVENT_ACTIONS_MARKER,
)


def _method_above_handler(value: Any) -> staticmethod | classmethod | None:
    """Restore a staticmethod or classmethod stacked above ``@rx.event``.

    Such a method is never an event handler: as with ``@rx.event`` below it,
    the decorator has no effect and is deprecated.

    Args:
        value: A class attribute.

    Returns:
        The plain method, or None when ``value`` is not one wrapping a handler.
    """
    if not isinstance(value, (staticmethod, classmethod)) or not isinstance(
        value.__func__, EventHandler
    ):
        return None
    console.deprecate(
        feature_name="@rx.event on a staticmethod or classmethod",
        reason="The decorator has no effect there; remove it.",
        deprecation_version="0.11.0",
        removal_version="1.0",
    )
    return type(value)(value.__func__.fn)


def _wraps_event_handler(value: Any) -> bool:
    """Whether a method wraps an ``@rx.event`` handler under another decorator.

    Args:
        value: A class attribute.

    Returns:
        True if its ``__wrapped__`` chain reaches an EventHandler.
    """
    return isinstance(
        inspect.unwrap(value, stop=lambda f: isinstance(f, EventHandler)),
        EventHandler,
    )


def _mark_undecorated_method(owner: type, name: str, fn: Callable) -> None:
    """Mark a method that explicit event handler mode leaves undecorated.

    Wiring a marked method to an event trigger raises a targeted error. Only a
    method defined in the owner's class body is marked: a callback defined
    elsewhere may be shared.

    Args:
        owner: The state or mixin whose class body may define the method.
        name: The attribute name of the method.
        fn: The method.
    """
    prefix = owner.__dict__.get("__original_qualname__", owner.__qualname__)
    if fn.__qualname__ == f"{prefix}.{name}":
        setattr(fn, _UNDECORATED_STATE_METHOD_MARKER, True)


class BaseState(EvenMoreBasicBaseState, state_root=True):
    """The state of the app."""

    # The class's cached immutable metadata; __init_subclass__ gives every
    # subclass its own, so the cached values are never inherited.
    _reflex_internal_class_cache: ClassVar[builtins.dict[str, Any]] = {}

    # A map from the var name to the var.
    vars: ClassVar[builtins.dict[str, Var]] = {}

    # The base vars of the class.
    base_vars: ClassVar[builtins.dict[str, Var]] = {}

    # The computed vars of the class.
    computed_vars: ClassVar[builtins.dict[str, ComputedVar]] = {}

    # The event handlers.
    event_handlers: ClassVar[builtins.dict[str, EventHandler]] = {}

    # Mapping of var name to set of (state class, computed var name) that depend on it.
    _var_dependencies: ClassVar[
        builtins.dict[str, set[tuple[type[BaseState], str]]]
    ] = {}

    # Set of vars which always need to be recomputed
    _always_dirty_computed_vars: ClassVar[set[str]] = set()

    # Set of substates which always need to be recomputed
    _always_dirty_substates: ClassVar[set[type[BaseState]]] = set()

    # The names the dev-mode __setattr__ has found declared, per state class.
    _settable_names: ClassVar[set[str]] = set()

    # Set of states which might need to be recomputed if vars in this state change.
    _potentially_dirty_states: ClassVar[set[type[BaseState]]] = set()

    # Set once __init_subclass__ has registered this exact class. Checked via
    # ``cls.__dict__`` so a subclass never inherits its parent's flag, and kept
    # name-independent so swapping the NameResolver can't invalidate it.
    _is_registered: ClassVar[bool] = False

    # Vars on this class sent to the client, and computed vars that expire on
    # an interval; recomputed with the dependency dicts, i.e. at class creation
    # and after any var is added.
    _frontend_var_names: ClassVar[frozenset[str]] = frozenset()
    _interval_computed_var_names: ClassVar[frozenset[str]] = frozenset()
    # The key each frontend var goes by on the wire, and the vars by that key.
    _var_keys: ClassVar[builtins.dict[str, str]] = {}
    _var_names_by_key: ClassVar[builtins.dict[str, str]] = {}

    # Instance bookkeeping, kept out of `__dict__`: never a field, never pickled.
    __slots__ = (
        "_mutations",
        "_was_touched",
        "dirty_substates",
        "dirty_vars",
        "parent_state",
        "substates",
    )
    if TYPE_CHECKING:
        # The parent state.
        parent_state: BaseState | None = field(default=None, is_var=False)
        # The substates of the state.
        substates: builtins.dict[str, BaseState] = field(
            default_factory=builtins.dict, is_var=False
        )
        # The set of dirty vars.
        dirty_vars: set[str] = field(default_factory=set, is_var=False)
        # The set of dirty substates.
        dirty_substates: set[str] = field(default_factory=set, is_var=False)
        # Whether the state was modified since it was last persisted.
        _was_touched: bool = field(default=False, is_var=False)
        # How many in-place changes its mutable values took; a flush that
        # suspended compares it, since such a change keeps the value's identity.
        _mutations: int = field(default=0, is_var=False)

    # The routing path that triggered the state
    router_data: builtins.dict[str, Any] = field(
        default_factory=builtins.dict, is_var=False
    )

    # The per-connection session data (constant for the socket lifetime).
    # These three defaults are frozen dataclasses holding only immutable
    # members, so every state can share one instance instead of building a
    # fresh one per field per state. `field()` cannot be used for that: it
    # only shares a `default` whose type is in `IMMUTABLE_TYPES`, and
    # otherwise deep-copies it per instance.
    rx_router_session: Field[SessionData] = Field(default=_DEFAULT_SESSION_DATA)

    # The headers of the connection request (constant for the socket lifetime).
    rx_router_headers: Field[HeaderData] = Field(default=_DEFAULT_HEADER_DATA)

    # The page data for the current page (deprecated; params feeds dynamic route vars).
    rx_router_page: Field[PageData] = field(default_factory=PageData)

    # The parsed URL of the current page.
    rx_router_url: Field[URLData] = Field(default=_DEFAULT_URL_DATA)

    # The route pattern that matched the current page.
    rx_router_route_id: Field[str] = field(default="")

    # Switchboard for the router vars above: instance reads compose a
    # RouterData view, writes decompose into the per-field vars, and class
    # access returns the RouterDataVar. Deliberately not a Field: storing each
    # kind of router data in its own base var means a navigation delta only
    # re-sends the navigation-scoped vars, not session/headers.
    router = _RouterDescriptor(_router_fget, _router_fset)

    # A special event handler for setting base vars.
    setvar: ClassVar[EventHandler]

    # The `router` switchboard, built on first access and cached on the root.
    _reflex_router_var: ClassVar[RouterDataVar | None] = None

    # Held the backend vars in pickles of previous releases: reserved, so that
    # loading one of those cannot clash with a field.
    _backend_vars: ClassVar[None] = None

    def __init__(
        self,
        parent_state: BaseState | None = None,
        init_substates: bool = True,
        _reflex_internal_init: bool = False,
        **kwargs,
    ):
        """Initialize the state.

        DO NOT INSTANTIATE STATE CLASSES DIRECTLY! Use StateManager.get_state() instead.

        Args:
            parent_state: The parent state.
            init_substates: Whether to initialize the substates in this instance.
            _reflex_internal_init: A flag to indicate that the state is being initialized by the framework.
            **kwargs: The kwargs to set as attributes on the state.

        Raises:
            ReflexRuntimeError: If the state is instantiated directly by end user.
        """
        from reflex_base.utils.exceptions import ReflexRuntimeError

        if not _reflex_internal_init and not is_testing_env():
            msg = (
                "State classes should not be instantiated directly in a Reflex app. "
                "See https://reflex.dev/docs/state/ for further information."
            )
            raise ReflexRuntimeError(msg)
        if self._mixin:
            msg = f"{type(self).__name__} is a state mixin and cannot be instantiated directly."
            raise ReflexRuntimeError(msg)
        self._init_bookkeeping(parent_state)
        # Field values are set on first access; only the given ones are stored now.
        super().__init__(**kwargs)

        # Setup the substates (for memory state manager only).
        if init_substates:
            for substate in self.get_substates():
                self.substates[substate.get_name()] = substate(
                    parent_state=self,
                    _reflex_internal_init=True,
                )

    def _init_bookkeeping(self, parent_state: BaseState | None = None) -> None:
        """Initialize the instance bookkeeping slots.

        Args:
            parent_state: The parent state.
        """
        setattr_ = object.__setattr__
        setattr_(self, "parent_state", parent_state)
        setattr_(self, "substates", {})
        setattr_(self, "dirty_vars", set())
        setattr_(self, "dirty_substates", set())
        setattr_(self, "_was_touched", False)
        setattr_(self, "_mutations", 0)

    def __repr__(self) -> str:
        """Get the string representation of the state.

        Returns:
            The string representation of the state.
        """
        return f"{type(self).__name__}({self.dict()})"

    @classmethod
    def _validate_module_name(cls) -> None:
        """Check if the module name is valid.

        Reflex uses ___ as state name module separator.

        Raises:
            NameError: If the module name is invalid.
        """
        if "___" in cls.__module__:
            msg = (
                "The module name of a State class cannot contain '___'. "
                "Please rename the module."
            )
            raise NameError(msg)

    @classmethod
    def __init_subclass__(cls, mixin: bool = False, **kwargs):
        """Do some magic for the subclass initialization.

        Args:
            mixin: Whether the subclass is a mixin and should not be initialized.
            **kwargs: The kwargs to pass to the init_subclass method.

        Raises:
            StateValueError: If a substate shadows another.
        """
        from reflex_base.utils.exceptions import StateValueError

        super().__init_subclass__(**kwargs)
        cls._settable_names = set()

        cls._reflex_internal_class_cache = {}

        if cls._mixin:
            return

        # Handle locally-defined states for pickling.
        if "<locals>" in cls.__qualname__:
            cls._handle_local_def()

        # Validate the module name.
        cls._validate_module_name()

        # Reset dirty substate tracking for this class.
        cls._always_dirty_substates = set()
        cls._potentially_dirty_states = set()

        parent_state = cls.get_parent_state()
        # Check if another substate class with the same name has already been defined.
        if parent_state is not None and cls.get_name() in {
            c.get_name() for c in parent_state.get_substates()
        }:
            if (
                RegistrationContext.get().name_resolver.resolve_state_name(cls)
                is not None
            ):
                msg = (
                    f"'{get_state_full_path(cls)}' resolves to the name "
                    f"'{cls.get_name()}', which a sibling under "
                    f"'{get_state_full_path(parent_state)}' already uses. Fix the "
                    f"duplicate id in {MINIFY_JSON}; 'reflex minify validate' "
                    "reports it."
                )
            else:
                # Module prefixes make this unreachable for distinct classes.
                msg = (
                    f"The substate class '{cls.get_name()}' has been defined multiple times. "
                    "Shadowing substate classes is not allowed."
                )
            raise StateValueError(msg)

        explicit = cls.is_user_defined() and get_state_explicit_event_handlers()
        cls._bind_fields()
        mixin_handlers = cls._bind_mixin_members(explicit)
        cls._init_vars()
        cls.event_handlers = {}

        # Setup the base vars at the class level.
        for name, prop in cls.base_vars.items():
            cls._init_var(name, prop)

        # Create the setvar event handler for this state
        cls._create_setvar()

        # Set up the event handlers.
        for name, fn in list(cls.__dict__.items()):
            if isinstance(fn, EventHandler):
                # Bound by __set_name__ (a decorated method). One bound to
                # another state is an alias and stays that state's.
                if fn.state is cls and name not in cls.event_handlers:
                    cls.event_handlers[name] = fn
            elif (method := _method_above_handler(fn)) is not None:
                setattr(cls, name, method)
            elif cls._item_is_event_handler(name, fn):
                if (
                    explicit
                    and name not in mixin_handlers
                    and not _wraps_event_handler(fn)
                ):
                    _mark_undecorated_method(cls, name, fn)
                    continue
                handler = cls._create_event_handler(fn)
                cls.event_handlers[name] = handler
                setattr(cls, name, handler)

        RegistrationContext.register_base_state(cls)

        # Initialize per-class var dependency tracking.
        cls._var_dependencies = {}
        cls._init_var_dependency_dicts()

        all_base_state_classes[cls._get_default_full_name()] = None
        cls._is_registered = True

    @classmethod
    def _init_vars(cls) -> None:
        """Build the Vars standing for the fields and computed vars of this class.

        They name the state the way the active name resolver does, so
        installing another resolver builds them again, parents first.
        """
        parent_state = cls.get_parent_state()
        cls.base_vars = {
            name: get_var_for_field(cls, name, f)
            for name, f in cls.__fields__.items()
            if f._owner is cls and not f._backend
        }
        cls.computed_vars = {
            name: v._replace(_var_data=VarData.from_state(cls, name))
            for name, v in cls.__dict__.items()
            if is_computed_var(v)
        }
        cls.vars = {
            **(parent_state.vars if parent_state is not None else {}),
            **cls.base_vars,
            **cls.computed_vars,
            # `router` is a switchboard over the per-field router vars rather
            # than a field of its own, but it is usable as a Var everywhere one
            # is accepted, so it is listed here (and thus inherited by
            # substates). It has no backing field, so it never reaches a delta.
            constants.ROUTER: _get_router_var(cls),
        }
        for name, prop in cls.base_vars.items():
            cls._bind_var(name, prop)

    @classmethod
    def _rebuild_vars(cls) -> None:
        """Rename this state's Vars after a name resolver was installed.

        Called for every registered state, parents first. Dependency tracking
        keys on classes and default names, so only the Vars need rebuilding.
        """
        if "_reflex_router_var" in cls.__dict__:
            cls._reflex_router_var = None
        cls._init_vars()
        cls._init_frontend_var_names()

    @classmethod
    def _bind_fields(cls) -> None:
        """Bind the fields this class gets from mixins or plain bases to it.

        A field declared on this class or a parent state stays bound where it
        is declared: its value lives on that state's instance. One declared on
        a mixin or non-state base gets a copy bound to this class. A var a mixin
        declares without a default only restates the type of the var declared
        further along the MRO, which is bound in its place.
        """
        tree_states = set()
        state_cls: type[BaseState] | None = cls
        while state_cls is not None:
            tree_states.add(state_cls)
            state_cls = state_cls.get_parent_state()
        fields = cls.__fields__
        for name, declared in list(fields.items()):
            f = _declared_value(cls.__mro__, name)
            if isinstance(f, Field):
                if (
                    f._owner in tree_states
                    and _inherited_value(cls.__mro__, name) is not f
                ):
                    # A mixin restating the parent state's var hides it on this
                    # class; expose the parent's without rebinding it.
                    type.__setattr__(cls, name, f)
            elif callable(f) or _is_descriptor(f):
                # Overridden by something else, like a property.
                del fields[name]
                continue
            else:
                # Declared by a plain base, which holds no field of its own.
                f = declared
            if f._owner not in tree_states:
                f = f._replace()
                _bind_attr(cls, name, f)
            fields[name] = f

    @classmethod
    def _bind_mixin_members(cls, explicit: bool) -> set[str]:
        """Copy the computed vars and event handler functions of mixins onto this class.

        A member is copied only where this class resolves the name to the mixin's
        member, so this class or an earlier base overrides it as usual.

        Args:
            explicit: Only copy event handler functions decorated with `@rx.event`.

        Returns:
            The names of the event handler functions copied onto this class.
        """
        handlers: set[str] = set()
        for mixin_cls in cls._mixins():
            for name, value in mixin_cls.__dict__.items():
                if _inherited_value(cls.__mro__, name) is not value:
                    continue
                if is_computed_var(value):
                    _bind_attr(
                        cls,
                        name,
                        value._replace(
                            fget=cls._copy_fn(value.fget),
                            _var_data=VarData.from_state(cls),
                        ),
                    )
                elif isinstance(value, EventHandler) and value.state is mixin_cls:
                    # A handler declared on the mixin: copy its function, which
                    # carries the markers, and let it be wrapped for this class.
                    fn = cls._copy_fn(value.fn)
                    fn.__qualname__ = f"{cls.__name__}.{name}"
                    setattr(cls, name, fn)
                    handlers.add(name)
                elif (method := _method_above_handler(value)) is not None:
                    setattr(cls, name, method)
                elif cls._item_is_event_handler(name, value):
                    if explicit and not _wraps_event_handler(value):
                        _mark_undecorated_method(mixin_cls, name, value)
                        continue
                    fn = cls._copy_fn(value)
                    fn.__qualname__ = f"{cls.__name__}.{name}"
                    setattr(cls, name, fn)
                    handlers.add(name)
        return handlers

    @classmethod
    def _add_event_handler(
        cls,
        name: str,
        fn: Callable,
    ) -> EventHandler:
        """Add an event handler dynamically to the state.

        Args:
            name: The name of the event handler.
            fn: The function to call when the event is triggered.

        Returns:
            The created EventHandler instance.
        """
        _validate_state_name(cls._reflex_state_root, name)
        handler = cls._create_event_handler(fn)
        cls.event_handlers[name] = handler
        setattr(cls, name, handler)
        return handler

    @staticmethod
    def _copy_fn(fn: Callable) -> Callable:
        """Copy a function. Used to copy ComputedVars and EventHandlers from mixins.

        Args:
            fn: The function to copy.

        Returns:
            The copied function.
        """
        newfn = FunctionType(
            fn.__code__,
            fn.__globals__,
            name=fn.__name__,
            argdefs=fn.__defaults__,
            closure=fn.__closure__,
        )
        newfn.__annotations__ = fn.__annotations__
        newfn.__kwdefaults__ = fn.__kwdefaults__
        newfn.__dict__.update(fn.__dict__)
        return newfn

    @staticmethod
    def _item_is_event_handler(name: str, value: Any) -> bool:
        """Check if the item is an event handler.

        Args:
            name: The name of the item.
            value: The value of the item.

        Returns:
            Whether the item is an event handler.

        A decorator stacked above ``@rx.event`` (found through the whole
        ``__wrapped__`` chain) is deprecated: the wrapper is treated as the
        plain method it wraps, as when ``@rx.event`` returned the function,
        carrying the inner handler's name and markers.
        """
        if not isinstance(value, EventHandler) and isinstance(
            inner := inspect.unwrap(value, stop=lambda f: isinstance(f, EventHandler)),
            EventHandler,
        ):
            # The default dedupe key is the feature name plus the class source
            # location, which would name only the first method of a class.
            # Dedupe per wrapped function and attribute name instead: every
            # name a handler is assigned to is reported once, and classes built
            # again from the same definition (ComponentState instances, states
            # defined in a function) stay quiet. A partial or callable instance
            # has no __qualname__.
            if dedupe_once((
                _WRAPPED_HANDLER_DEPRECATION,
                inner.fn.__module__,
                getattr(inner.fn, "__qualname__", None),
                name,
            )):
                console.deprecate(
                    feature_name=_WRAPPED_HANDLER_DEPRECATION,
                    reason=(
                        f"`{name}` is decorated above @rx.event; apply other "
                        "decorators below it."
                    ),
                    deprecation_version="0.11.0",
                    removal_version="1.0",
                    dedupe=False,
                )
            for attr in _STACKED_HANDLER_ATTRIBUTES:
                if hasattr(inner.fn, attr):
                    setattr(value, attr, getattr(inner.fn, attr))
        return (
            not name.startswith("_")
            and isinstance(value, Callable)
            and not isinstance(value, EventHandler)
            and not getattr(value, "__override_base_method__", False)
            and hasattr(value, "__code__")
        )

    @classmethod
    def _evaluate(cls, f: Callable[[Self], Any], of_type: type | None = None) -> Var:
        """Evaluate a function to a ComputedVar. Experimental.

        Args:
            f: The function to evaluate.
            of_type: The type of the ComputedVar. Defaults to Component.

        Returns:
            The ComputedVar.
        """
        logger.warning(
            "The _evaluate method is experimental and may be removed in future versions."
        )
        from reflex_base.components.component import Component

        of_type = of_type or Component

        unique_var_name = (
            ("dynamic_" + f.__module__ + "_" + f.__qualname__)
            .replace("<", "")
            .replace(">", "")
            .replace(".", "_")
        )

        while unique_var_name in cls.vars:
            unique_var_name += "_"

        def computed_var_func(state: Self):
            result = f(state)

            if not _isinstance(result, of_type, nested=1, treat_var_as_type=False):
                logger.warning(
                    f"Inline ComputedVar {f} expected type {of_type}, got {type(result)}. "
                    "You can specify expected type with `of_type` argument."
                )

            return result

        computed_var_func.__name__ = unique_var_name

        computed_var_func_arg = computed_var(return_type=of_type, cache=False)(
            computed_var_func
        )

        _bind_attr(cls, unique_var_name, computed_var_func_arg)
        cls.computed_vars[unique_var_name] = computed_var_func_arg
        cls.vars[unique_var_name] = computed_var_func_arg
        cls._update_substate_vars({unique_var_name: computed_var_func_arg})
        cls._always_dirty_computed_vars.add(unique_var_name)

        return getattr(cls, unique_var_name)

    @classmethod
    def _mixins(cls) -> tuple[type[BaseState], ...]:
        """Get the mixin classes of the state.

        Returns:
            The mixin classes of the state.
        """
        return tuple(
            mixin
            for mixin in cls.__mro__
            if (
                mixin is not cls
                and issubclass(mixin, BaseState)
                and mixin._mixin is True
            )
        )

    @classmethod
    def _handle_local_def(cls):
        """Handle locally-defined states for pickling."""
        known_names = dir(reflex.istate.dynamic)
        proposed_name = cls.__name__
        for ix in range(len(known_names)):
            if proposed_name not in known_names:
                break
            proposed_name = f"{cls.__name__}_{ix}"
        setattr(reflex.istate.dynamic, proposed_name, cls)
        cls.__original_name__ = cls.__name__
        cls.__original_qualname__ = cls.__qualname__
        cls.__original_module__ = cls.__module__
        cls.__name__ = cls.__qualname__ = proposed_name
        cls.__module__ = reflex.istate.dynamic.__name__

    @classmethod
    @functools.cache
    def _get_type_hints(cls) -> builtins.dict[str, Any]:
        """Get the type hints for this class.

        If the class is dynamic, evaluate the type hints with the original
        module in the local namespace.

        Returns:
            The type hints dict.
        """
        original_module = getattr(cls, "__original_module__", None)
        if original_module is not None:
            localns = sys.modules[original_module].__dict__
        else:
            localns = None

        return get_type_hints(cls, localns=localns)

    @classmethod
    def _init_var_dependency_dicts(cls):
        """Initialize the var dependency tracking dicts.

        Allows the state to know which vars each ComputedVar depends on and
        whether a ComputedVar depends on a var in its parent state.

        Additional updates tracking dicts for vars and substates that always
        need to be recomputed.
        """
        cls._init_frontend_var_names()
        cls._interval_computed_var_names = frozenset(
            name
            for name, cvar in cls.computed_vars.items()
            if cvar._update_interval is not None
        )
        for cvar_name, cvar in cls.computed_vars.items():
            if not cvar._cache:
                # Do not perform dep calculation when cache=False (these are always dirty).
                continue
            for state_name, dvar_set in cvar._deps(objclass=cls).items():
                if constants.ROUTER in dvar_set:
                    # `router` names the switchboard, which has no field of its
                    # own: depend on the per-field router vars instead. The Var
                    # form already carries them, so only the legacy string form
                    # arrives here without them, and only it is deprecated.
                    if dvar_set.isdisjoint(constants.ROUTER_VARS):
                        console.deprecate(
                            feature_name=f'ComputedVar deps=["router"] on {cls.__name__}.{cvar_name}',
                            reason="the router var was split; depend on the router"
                            " Var instead (e.g. deps=[State.router.url] for one"
                            " field, or deps=[State.router] for all of them).",
                            deprecation_version="0.9.12",
                            removal_version="1.0",
                        )
                    dvar_set = (dvar_set - {constants.ROUTER}) | set(
                        constants.ROUTER_VARS
                    )
                state_cls = RegistrationContext.get()._get_state_by_default_name(
                    state_name
                )
                for dvar in dvar_set:
                    cls._register_var_dependency(state_cls, dvar, cvar_name)

        # ComputedVar with cache=False always need to be recomputed
        cls._always_dirty_computed_vars = {
            cvar_name
            for cvar_name, cvar in cls.computed_vars.items()
            if not cvar._cache
        }

        # Any substate containing a ComputedVar with cache=False always needs to be recomputed
        if cls._always_dirty_computed_vars:
            # Tell parent classes that this substate has always dirty computed vars
            state_cls, parent_state = cls, cls.get_parent_state()
            while parent_state is not None:
                parent_state._always_dirty_substates.add(state_cls)
                state_cls, parent_state = parent_state, parent_state.get_parent_state()

        # Reset cached schema values; the frontend schema spans the tree, so a
        # change to any state invalidates every cached root.
        cls._to_schema.cache_clear()
        _frontend_schema.cache_clear()
        _shared_storage_groups.cache_clear()

    @classmethod
    def _init_frontend_var_names(cls) -> None:
        """Collect the vars of this class sent to the client, and their wire keys."""
        cls._frontend_var_names = frozenset(cls.base_vars).union(
            name for name, cvar in cls.computed_vars.items() if not cvar._backend
        )
        cls._var_keys = {
            name: format.format_var_key(cls, name) for name in cls._frontend_var_names
        }
        cls._var_names_by_key = {key: name for name, key in cls._var_keys.items()}

    @classmethod
    def _register_var_dependency(
        cls, state_cls: type[BaseState], var_name: str, cvar_name: str
    ) -> None:
        """Mark a computed var of this class dirty whenever a var of a state changes.

        Args:
            state_cls: The state the var is read from.
            var_name: The name of the var the computed var depends on.
            cvar_name: The name of the computed var on this class.
        """
        # The var is tracked on the state its descriptor is bound to.
        desc = _inherited_value(state_cls.__mro__, var_name)
        owner = (
            desc._owner if isinstance(desc, Field) or is_computed_var(desc) else None
        )
        defining_state_cls = owner or state_cls
        defining_state_cls._var_dependencies.setdefault(var_name, set()).add((
            cls,
            cvar_name,
        ))
        defining_state_cls._potentially_dirty_states.add(cls)

    @classmethod
    def _iter_functions(cls) -> Iterator[tuple[str, FunctionType]]:
        """Iterate over the functions defined on the class and its bases.

        Equivalent to `inspect.getmembers(cls, inspect.isfunction)`, except that
        the class dicts are read directly instead of going through `getattr`, so
        descriptors are not evaluated. Evaluating them here would run user code
        (e.g. a hybrid property building its frontend var) while the class is
        still being constructed.

        Yields:
            The name and function of each function defined on the class or its bases.
        """
        seen: set[str] = set()
        for klass in cls.__mro__:
            for name, value in klass.__dict__.items():
                if name in seen:
                    continue
                seen.add(name)
                if isinstance(value, staticmethod):
                    value = value.__func__
                if isinstance(value, FunctionType):
                    yield name, value

    @classmethod
    @_cache_per_class
    def get_parent_state(cls) -> type[BaseState] | None:
        """Get the parent state.

        Returns:
            The parent state.

        Raises:
            ValueError: If more than one parent state is found.
        """
        parent_states = [
            base
            for base in cls.__bases__
            if issubclass(base, BaseState) and base is not BaseState and not base._mixin
        ]
        if len(parent_states) >= 2:
            msg = f"Only one parent state of is allowed. Found {parent_states} parents of {cls}."
            raise ValueError(msg)
        # The first non-mixin state in the mro is our parent.
        for base in cls.mro()[1:]:
            if not issubclass(base, BaseState) or base._mixin:
                continue
            if base is BaseState:
                break
            return base
        return None  # No known parent

    @classmethod
    @_cache_per_class
    def get_root_state(cls) -> type[BaseState]:
        """Get the root state.

        Returns:
            The root state.
        """
        parent_state = cls.get_parent_state()
        return cls if parent_state is None else parent_state.get_root_state()

    @classmethod
    def get_substates(cls) -> set[type[BaseState]]:
        """Get the substates of the state.

        Returns:
            The substates of the state.
        """
        return RegistrationContext.get().get_substates(cls)

    # Unbounded on purpose: the resolved name depends on the active resolver,
    # which lives in a ContextVar, so an evicted entry can be recomputed from a
    # scope that has no context and pin the default name process-wide. Not per
    # class: installing a resolver must clear every class, registered or not.
    @classmethod
    @functools.cache
    def get_name(cls) -> str:
        """Get the user-visible name of the state.

        Defers to the active :class:`~reflex_base.registry.NameResolver`
        (e.g. ``minify.json`` rewrites), falling back to the built-in
        snake-cased ``module___ClassName`` when no context is attached.

        Returns:
            The resolved name of the state.
        """
        from reflex_base.registry import RegistrationContext

        ctx = RegistrationContext.try_get()
        if ctx is None:
            return RegistrationContext.default_state_name(cls)
        return ctx.get_state_name(cls)

    @classmethod
    @functools.cache
    def get_full_name(cls) -> str:
        """Get the full name of the state.

        Returns:
            The full name of the state.
        """
        name = cls.get_name()
        parent_state = cls.get_parent_state()
        if parent_state is not None:
            name = parent_state.get_full_name() + "." + name
        return name

    @classmethod
    @functools.cache
    def _get_default_full_name(cls) -> str:
        """Get the full name of the state under the built-in names.

        Unlike :meth:`get_full_name`, it never depends on the name resolver, so
        it keys what must survive a resolver change: persisted state, shared
        state links, browser storage and the backend's dependency tracking.

        Returns:
            The dotted path of built-in ``module___ClassName`` names.
        """
        name = RegistrationContext.default_state_name(cls)
        parent_state = cls.get_parent_state()
        if parent_state is not None:
            name = parent_state._get_default_full_name() + "." + name
        return name

    @classmethod
    def _get_source_module(cls) -> str:
        """Get the module whose code defines the state, wherever its class was put.

        States defined inside a function and the ones ``ComponentState.create()``
        builds live in ``reflex.istate.dynamic``, for pickling.

        Returns:
            The name of the defining module.
        """
        # Its own attribute: a subclass would inherit a locally defined parent's.
        if (original_module := cls.__dict__.get("__original_module__")) is not None:
            return original_module
        if cls.__module__ == reflex.istate.dynamic.__name__ and issubclass(
            cls, ComponentState
        ):
            # Built from the component class, its first base.
            return cls.__bases__[0].__module__
        return cls.__module__

    @classmethod
    @functools.lru_cache
    def _get_substate_path(cls) -> tuple[str, ...]:
        """Get the path of the state from the root state.

        Returns:
            The names of the states from the root state down to this state.
        """
        return tuple(cls.get_full_name().split("."))

    @classmethod
    @functools.lru_cache
    def get_class_substate(
        cls, path: Sequence[str] | str, _skip_self: bool = True
    ) -> type[BaseState]:
        """Get the class substate.

        Args:
            path: The path to the substate.
            _skip_self: Internal recursion flag; leave at the default. Allows
                ``"a.b.b"`` to resolve to a child that shares its parent's
                minified name.

        Returns:
            The class substate.

        Raises:
            ValueError: If the substate is not found.
        """
        if isinstance(path, str):
            path = tuple(path.split("."))

        if len(path) == 0:
            return cls
        if _skip_self and path[0] == cls.get_name():
            if len(path) == 1:
                return cls
            path = path[1:]
        for substate in cls.get_substates():
            if path[0] == substate.get_name():
                return substate.get_class_substate(path[1:], _skip_self=False)
        msg = f"Invalid path: {path}"
        raise ValueError(msg)

    @classmethod
    def get_class_var(cls, path: Sequence[str]) -> Any:
        """Get the class var.

        Args:
            path: The path to the var.

        Returns:
            The class var.

        Raises:
            ValueError: If the path is invalid.
        """
        path, name = path[:-1], path[-1]
        substate = cls.get_class_substate(tuple(path))
        if not hasattr(substate, name):
            msg = f"Invalid path: {path}"
            raise ValueError(msg)
        return getattr(substate, name)

    @classmethod
    def is_user_defined(cls) -> bool:
        """Check if the state is user-defined.

        Returns:
            True if the state is user-defined, False otherwise.
        """
        return (
            not cls.__module__.startswith("reflex.")
            or cls.__module__ == "reflex.istate.dynamic"
        )

    @classmethod
    def _init_var(cls, name: str, prop: Var):
        """Validate the type of a base var and give it a setter.

        Args:
            name: The name of the variable
            prop: The variable to initialize

        Raises:
            VarTypeError: if the variable has an incorrect type
        """
        from reflex_base.utils.exceptions import VarTypeError

        if not types.is_valid_var_type(prop._var_type):
            msg = (
                "State vars must be of a serializable type. "
                "Valid types include strings, numbers, booleans, lists, "
                "dictionaries, dataclasses, datetime objects, and pydantic models. "
                f'Found var "{prop._js_expr}" with type {prop._var_type}.'
            )
            raise VarTypeError(msg)
        field = cls.__fields__[name]
        if types.safe_issubclass(field.type_, ClientStorageBase) or any(
            issubclass(member, ClientStorageBase) for member in field._plain_types
        ):
            # Storage annotations configure persistence; browser values are strings.
            field._plain_types |= {str}
        if cls.is_user_defined() and get_state_auto_setters() is True:
            cls._create_setter(name, prop)

    @classmethod
    def _bind_var(cls, name: str, prop: Var):
        """Make a Var the one its field returns on class access.

        Args:
            name: The name of the field.
            prop: The Var standing for the field.
        """
        cls.__fields__[name]._var = prop
        cls._set_default_value(name, prop)

    @classmethod
    def add_field(cls, name: str, var: Var, default_value: Any):
        """Validate a dynamically added field before updating the field map.

        Args:
            name: The name of the field to add.
            var: The variable to add a field for.
            default_value: The default value of the field.
        """
        _validate_state_name(cls._reflex_state_root, name)
        super().add_field(name, var, default_value)

    @classmethod
    def add_var(cls, name: str, type_: Any, default_value: Any = None):
        """Add dynamically a variable to the State.

        The variable added this way can be used in the same way as a variable
        defined statically in the model.

        Args:
            name: The name of the variable
            type_: The type of the variable
            default_value: The default value of the variable

        Raises:
            NameError: if a variable of this name already exists
        """
        if name in cls.__fields__:
            msg = f"The variable '{name}' already exist. Use a different name"
            raise NameError(msg)

        # create the variable based on name and type
        var = Var(
            _js_expr=format.format_state_var(cls, name),
            _var_type=type_,
            _var_data=VarData.from_state(cls, name),
        ).guess_type()

        # add the field dynamically (must be done before _init_var)
        cls.add_field(name, var, default_value)

        cls._bind_var(name, var)
        cls._init_var(name, var)

        cls.base_vars[name] = var
        cls.vars[name] = var
        cls._update_substate_vars({name: var})

    @classmethod
    def _create_event_handler(
        cls, fn: Any, event_handler_cls: type[EventHandler] = EventHandler
    ):
        """Create an event handler for the given function.

        Args:
            fn: The function to create an event handler for.
            event_handler_cls: The event handler class to use.

        Returns:
            The event handler.
        """
        # Check if function has stored event_actions from decorator
        event_actions = getattr(fn, EVENT_ACTIONS_MARKER, {})

        handler = event_handler_cls(fn=fn, state=cls, event_actions=event_actions)
        if cls.__dict__.get("_is_registered", False):
            # Register handlers created after the class was registered.
            reg_ctx = RegistrationContext.get()
            reg_ctx.register_event_handler(handler, states=(cls,))
        return handler

    @classmethod
    def _create_setvar(cls):
        """Create the setvar method for the state."""
        cls.setvar = cls.event_handlers[constants.event.SETVAR] = EventHandlerSetVar(
            state_cls=cls
        )

    @classmethod
    def _create_setter(cls, name: str, prop: Var):
        """Create a setter for the var.

        Args:
            name: The name of the var.
            prop: The var to create a setter for.
        """
        create_event_handler_kwargs = {}

        setter_name = Var._get_setter_name_for_name(name)
        if setter_name not in cls.__dict__:
            event_handler = cls._create_event_handler(
                prop._get_setter(name), **create_event_handler_kwargs
            )
            cls.event_handlers[setter_name] = event_handler
            setattr(cls, setter_name, event_handler)

    @classmethod
    def _set_default_value(cls, name: str, prop: Var):
        """Set the default value for the var.

        Args:
            name: The name of the var.
            prop: The var to set the default value for.
        """
        # Get the field for the var.
        field = cls.get_fields()[name]

        if field.default is None and not types.is_optional(prop._var_type):
            # Ensure frontend uses null coalescing when accessing.
            object.__setattr__(prop, "_var_type", prop._var_type | None)

    @classmethod
    def _update_substate_vars(cls, vars_to_add: builtins.dict[str, Var]):
        """Update the inherited vars of substates recursively when new vars are added.

        Also updates the var dependency tracking dicts after adding vars.

        Args:
            vars_to_add: names to Var instances to add to substates
        """
        for substate_class in cls.get_substates():
            for name, var in vars_to_add.items():
                substate_class.vars.setdefault(name, var)
            substate_class._update_substate_vars(vars_to_add)
        # Reinitialize dependency tracking dicts.
        cls._init_var_dependency_dicts()

    @classmethod
    def _dynamic_route_arg_types(cls) -> builtins.dict[str, str]:
        """Map installed dynamic route argument names to their route arg type.

        Returns:
            A mapping of dynamic route argument name to ``RouteArgType`` value.
        """
        return {
            name: (
                constants.RouteArgType.LIST
                if computed_var._var_type == list[str]
                else constants.RouteArgType.SINGLE
            )
            for name, computed_var in cls.computed_vars.items()
            if isinstance(computed_var, DynamicRouteVar)
        }

    @classmethod
    def setup_dynamic_args(cls, args: builtins.dict[str, str]):
        """Set up args for easy access in renderer.

        Args:
            args: a dict of args

        Raises:
            DynamicRouteArgShadowsStateVarError: If an arg would replace a var of the state.
        """
        # Skip dynamic args that have already been registered by a previous route.
        installed = cls._dynamic_route_arg_types()
        args = {k: v for k, v in args.items() if k not in installed}
        if not args:
            return

        for name in args:
            _validate_state_name(cls._reflex_state_root, name)
            if name in cls.vars or name in cls.get_fields():
                msg = f"Dynamic route arg '{name}' is shadowing an existing var in {cls.__module__}.{cls.__name__}"
                raise DynamicRouteArgShadowsStateVarError(msg)

        def argsingle_factory(param: str):
            def inner_func(self: BaseState) -> str:
                return self.rx_router_page.params.get(param, "")

            inner_func.__name__ = param

            return inner_func

        def arglist_factory(param: str):
            def inner_func(self: BaseState) -> list[str]:
                return self.rx_router_page.params.get(param, [])

            inner_func.__name__ = param

            return inner_func

        dynamic_vars = {}
        for param, value in args.items():
            if value == constants.RouteArgType.SINGLE:
                func = argsingle_factory(param)
            elif value == constants.RouteArgType.LIST:
                func = arglist_factory(param)
            else:
                continue
            dynamic_vars[param] = DynamicRouteVar(
                fget=func,
                auto_deps=False,
                deps=[constants.ROUTER_PAGE],
                _var_data=VarData.from_state(cls, param),
            )
            _bind_attr(cls, param, dynamic_vars[param])

        # Update tracking dicts.
        cls.computed_vars.update(dynamic_vars)
        cls.vars.update(dynamic_vars)
        cls._update_substate_vars(dynamic_vars)

    if TYPE_CHECKING or environment.REFLEX_ENV_MODE.get() != constants.Env.PROD:

        def __setattr__(self, name: str, value: Any):
            """Set an attribute, rejecting names the state does not declare.

            Only defined outside prod mode, to catch typos early; in prod an
            undeclared name is set as a plain attribute.

            Args:
                name: The name of the attribute.
                value: The value of the attribute.

            Raises:
                SetUndefinedStateVarError: If the state declares nothing to assign.
            """
            cls = type(self)
            if name not in (settable := cls._settable_names):
                if not (
                    _is_plain_private_name(cls, name)
                    # A field, a property, or a bookkeeping slot handles the assignment.
                    or _has_data_descriptor(cls, name)
                ):
                    msg = (
                        f"The state variable '{name}' has not been defined in '{cls.__name__}'. "
                        f"All state variables must be declared before they can be set."
                    )
                    raise SetUndefinedStateVarError(msg)
                settable.add(name)
            object.__setattr__(self, name, value)

    def reset(self):
        """Reset the fields of this state and its substates to their default values."""
        # The class of the state, also when `self` is a StateProxy.
        cls = self.__class__
        for name, f in cls.__fields__.items():
            # Never reset the router data; inherited fields reset with their state.
            if f._owner is cls and name not in _ROUTER_FIELD_NAMES:
                setattr(self, name, f.default_value())

        # Recursively reset the substates.
        for substate in self.substates.values():
            substate.reset()

    def _update_router_vars(
        self,
        router_data: builtins.dict[str, Any],
        previous_router_data: builtins.dict[str, Any],
    ) -> builtins.dict[str, Any]:
        """Update the per-field router vars from a new router_data dict.

        Each var is rebuilt only when the router_data keys it derives from
        changed, so connection-scoped data (session, headers) is not recomputed
        on every navigation, and is then assigned only when the rebuilt value
        actually differs -- different keys can still yield an equal value (an
        absent key and an empty one both produce the default), and assigning
        regardless would dirty the var, mark the state touched, and persist it.

        A key missing from ``router_data`` carries no information about the
        value it feeds, so the previous one is carried forward rather than
        letting the constructors default it away: a payload holding only the
        navigation keys must not empty the connection-scoped vars, nor rebuild
        the page and URL without the origin header that gives them their host.

        Args:
            router_data: The new router_data dict.
            previous_router_data: The router_data dict this state last saw.

        Returns:
            The router_data to store on the state: the new values over the
            previous ones, so a partial payload does not drop keys for the
            next comparison either.
        """
        # Merging also makes an absent key compare equal to what it replaced,
        # so it is not read as a change without a special case for it.
        merged = (
            {**previous_router_data, **router_data}
            if previous_router_data
            else router_data
        )
        get = merged.get
        prev_get = previous_router_data.get

        headers_changed = prev_get(constants.RouteVar.HEADERS) != get(
            constants.RouteVar.HEADERS
        )
        # Only the origin header feeds the URL/page host, so the navigation
        # vars must not be rebuilt for a change to any other header.
        origin_changed = headers_changed and (
            prev_get(constants.RouteVar.HEADERS, {}).get("origin", "")
            != get(constants.RouteVar.HEADERS, {}).get("origin", "")
        )

        if (
            any(
                prev_get(key) != get(key)
                for key in (
                    constants.RouteVar.CLIENT_TOKEN,
                    constants.RouteVar.SESSION_ID,
                    constants.RouteVar.CLIENT_IP,
                )
            )
            and (session := SessionData.from_router_data(merged))
            != self.rx_router_session
        ):
            self.rx_router_session = session
        if (
            headers_changed
            and (headers := HeaderData.from_router_data(merged))
            != self.rx_router_headers
        ):
            self.rx_router_headers = headers
        if (
            origin_changed
            or prev_get(constants.RouteVar.PATH) != get(constants.RouteVar.PATH)
            or prev_get(constants.RouteVar.ORIGIN) != get(constants.RouteVar.ORIGIN)
            or prev_get(constants.RouteVar.QUERY) != get(constants.RouteVar.QUERY)
        ):
            if (page := PageData.from_router_data(merged)) != self.rx_router_page:
                self.rx_router_page = page
            if (url := URLData.from_router_data(merged)) != self.rx_router_url:
                self.rx_router_url = url
            if (
                route_id := get(constants.RouteVar.PATH, "")
            ) != self.rx_router_route_id:
                self.rx_router_route_id = route_id
        return merged

    @classmethod
    @functools.lru_cache
    def _is_client_storage(cls, prop_name_or_field: str | Field) -> bool:
        """Check if the var is a client storage var.

        Args:
            prop_name_or_field: The name of the var or the field itself.

        Returns:
            Whether the var is a client storage var.
        """
        if isinstance(prop_name_or_field, str):
            field = cls.get_fields().get(prop_name_or_field)
        else:
            field = prop_name_or_field
        return field is not None and (
            isinstance(field.default, ClientStorageBase)
            or (
                isinstance(field.type_, type)
                and issubclass(field.type_, ClientStorageBase)
            )
        )

    def _reset_client_storage(self):
        """Reset client storage base vars to their default values."""
        # Client-side storage is reset during hydrate so that clearing cookies
        # on the browser also resets the values on the backend.
        fields = self.get_fields()
        for prop_name in self.base_vars:
            field = fields[prop_name]
            if self._is_client_storage(field):
                setattr(self, prop_name, field.default_value())

        # Recursively reset the substate client storage.
        for substate in self.substates.values():
            substate._reset_client_storage()

    def get_substate(self, path: Sequence[str]) -> BaseState:
        """Get the substate.

        Only the first segment may name this state itself, so ``"a.b.b"``
        resolves to a child that shares its parent's (minified) name.

        Args:
            path: The path to the substate.

        Returns:
            The substate.

        Raises:
            ValueError: If the substate is not found.
        """
        state = self
        index = 1 if path and path[0] == self.get_name() else 0
        while index < len(path):
            if path[index] not in state.substates:
                msg = f"Invalid path: {path[index:]}"
                raise ValueError(msg)
            state = state.substates[path[index]]
            index += 1
        return state

    @classmethod
    def _get_potentially_dirty_states(cls) -> set[type[BaseState]]:
        """Get substates which may have dirty vars due to dependencies.

        Returns:
            The set of potentially dirty substate classes.
        """
        return cls._always_dirty_substates | cls._potentially_dirty_states

    def _get_root_state(self) -> BaseState:
        """Get the root state of the state tree.

        Returns:
            The root state of the state tree.
        """
        parent_state = self
        while parent_state.parent_state is not None:
            parent_state = parent_state.parent_state
        return parent_state

    async def _get_state_from_redis(self, state_cls: type[T_STATE]) -> T_STATE:
        """Get a state instance from redis.

        Args:
            state_cls: The class of the state.

        Returns:
            The instance of state_cls associated with this state's client_token.

        Raises:
            RuntimeError: If redis is not used in this backend process.
            StateMismatchError: If the state instance is not of the expected type.
        """
        from reflex.istate.manager import get_state_manager
        from reflex.istate.manager.redis import StateManagerRedis
        from reflex.istate.manager.token import BaseStateToken

        # Then get the target state and all its substates.
        state_manager = get_state_manager()
        if not isinstance(state_manager, StateManagerRedis):
            msg = (
                f"Requested state {state_cls.get_full_name()} is not cached and cannot be accessed without redis. "
                "(All states should already be available -- this is likely a bug)."
            )
            raise RuntimeError(msg)
        state_in_redis = await state_manager.get_state(
            token=BaseStateToken(
                ident=self.rx_router_session.client_token, cls=state_cls
            ),
            top_level=False,
            for_state_instance=self,
        )

        if not isinstance(state_in_redis, state_cls):
            msg = f"Searched for state {state_cls.get_full_name()} but found {state_in_redis}."
            raise StateMismatchError(msg)

        return state_in_redis

    def _get_state_from_cache(self, state_cls: type[T_STATE]) -> T_STATE:
        """Get a state instance from the cache.

        Args:
            state_cls: The class of the state.

        Returns:
            The instance of state_cls associated with this state's client_token.

        Raises:
            StateMismatchError: If the state instance is not of the expected type.
        """
        root_state = self._get_root_state()
        substate = root_state.get_substate(state_cls._get_substate_path())
        if not isinstance(substate, state_cls):
            msg = (
                f"Searched for state {state_cls.get_full_name()} but found {substate}."
            )
            raise StateMismatchError(msg)
        return substate

    async def get_state(self, state_cls: type[T_STATE]) -> T_STATE:
        """Get an instance of the state associated with this token.

        Allows for arbitrary access to sibling states from within an event handler.

        Args:
            state_cls: The class of the state.

        Returns:
            The instance of state_cls associated with this state's client_token.
        """
        # Fast case - if this state instance is already cached, get_substate from root state.
        try:
            return self._get_state_from_cache(state_cls)
        except ValueError:
            pass

        # Slow case - fetch missing parent states from redis.
        return await self._get_state_from_redis(state_cls)

    async def get_var_value(self, var: Var[VAR_TYPE]) -> VAR_TYPE:
        """Get the value of an rx.Var from another state.

        Args:
            var: The var to get the value for.

        Returns:
            The value of the var.

        Raises:
            UnretrievableVarValueError: If the var does not have a literal value
                or associated state.
        """
        # Oopsie case: you didn't give me a Var... so get what you give.
        if not isinstance(var, Var):
            return var

        unset = object()

        # Fast case: this is a literal var and the value is known.
        if (
            var_value := getattr(var, "_var_value", unset)
        ) is not unset and not isinstance(var_value, Var):
            return var_value  # pyright: ignore [reportReturnType]

        # Unwrap any cast wrappers and resolve via the underlying var's *own*
        # var data, not the recursive _get_all_var_data(). For an operation or
        # derived var (e.g. State.a + State.b or State.items[0]), the recursive
        # merge back-fills state/field_name from the first operand, which would
        # make us silently return that operand's value instead of the operation's
        # result. Only a plain field or computed var reference carries
        # state + field_name on its own var data.
        inner_var = var
        while isinstance(inner_var, ToOperation):
            inner_var = inner_var._original
        var_data = inner_var._var_data
        if var_data is None or not var_data.state or not var_data.field_name:
            msg = f"Unable to retrieve value for {var._js_expr}: not associated with any state."
            raise UnretrievableVarValueError(msg)
        # Fastish case: this var belongs to this state
        if var_data.state == self._get_default_full_name():
            value = getattr(self, var_data.field_name)
            if inspect.isawaitable(value):
                return await value
            return value

        # Slow case: this var belongs to another state
        other_state = await self.get_state(
            RegistrationContext.get()._get_state_by_default_name(var_data.state)
        )
        value = getattr(other_state, var_data.field_name)
        if inspect.isawaitable(value):
            return await value
        return value

    def _mark_dirty_computed_vars(
        self, var_names: Iterable[str] | None = None, *, invalidate: bool = True
    ) -> None:
        """Mark the computed vars depending on changed vars of this state dirty, transitively.

        Invalidates their cached values, so that the next read recomputes them.
        Uncached and expired computed vars recompute on access, so they count as
        changed along with any var.

        Args:
            var_names: The changed vars of this state; all its dirty vars if omitted.
            invalidate: Whether the dependents' caches are invalidated. False marks
                them for delivery only, leaving their caches and the uncached and
                expired computed vars alone, so that an unchanged value is sent
                as it is rather than recomputed.
        """
        if invalidate and (
            self._always_dirty_computed_vars or self._interval_computed_var_names
        ):
            recomputed = (
                self._always_dirty_computed_vars | self._expired_computed_vars()
            )
            self.dirty_vars.update(recomputed)
            if var_names is not None:
                var_names = (*var_names, *recomputed)
        dependencies = self._var_dependencies
        # Only vars that have dependents are worth queuing.
        pending: list[tuple[BaseState, str]] = [
            (self, name)
            for name in (self.dirty_vars if var_names is None else var_names)
            if name in dependencies
        ]
        if not pending:
            return
        seen: set[tuple[type[BaseState], str]] = set()
        while pending:
            state, name = pending.pop()
            for dependent in state._var_dependencies[name]:
                if dependent in seen:
                    continue
                seen.add(dependent)
                state_cls, cvar_name = dependent
                # The class of the state, also when `state` is a StateProxy.
                if state_cls is state.__class__:
                    target = state
                else:
                    target = state._get_root_state().get_substate(
                        state_cls._get_substate_path()
                    )
                    target._mark_ancestors_dirty()
                if invalidate:
                    target.computed_vars[cvar_name].mark_dirty(instance=target)
                target.dirty_vars.add(cvar_name)
                if cvar_name in target._var_dependencies:
                    pending.append((target, cvar_name))

    def _expired_computed_vars(self) -> set[str]:
        """Determine ComputedVars that need to be recalculated based on the expiration time.

        Returns:
            Set of computed vars to include in the delta.
        """
        # Only computed vars declared with an interval can expire; the class
        # keeps that subset so this stays O(interval vars), not O(all vars).
        computed_vars = self.computed_vars
        # __class__, not type(): a StateProxy reports the wrapped state's class.
        return {
            cvar
            for cvar in self.__class__._interval_computed_var_names
            if computed_vars[cvar].needs_update(instance=self)
        }

    def get_delta(self) -> Delta:
        """Get the delta for this state and its dirty substates.

        Delta building calls this on each state, so an override applies to it.

        Returns:
            The delta.
        """
        return build_delta(self)

    async def _get_resolved_delta(self) -> Delta:
        """Get the delta to deliver to the client, with all coroutines resolved.

        Returns:
            The resolved delta.
        """
        if not _replay_client_storage.get():
            await _sync_shared_storage(self)
        return await resolve_delta(self)

    def _note_in_place_change(self) -> None:
        """Count an in-place change to one of this state's mutable values.

        Called through a proxy, so the count lands on the state itself. Kept
        off the plain assignment path, which is only a few hundred
        nanoseconds and detects reassignment by identity instead.
        """
        object.__setattr__(self, "_mutations", self._mutations + 1)

    def _mark_dirty(self, var_names: Iterable[str] | None = None) -> None:
        """Mark this state and its ancestors dirty, invalidating dependent computed vars.

        Computed vars are invalidated right away, so that one read later in the
        same event handler is recomputed.

        Args:
            var_names: The vars of this state that changed; all its dirty vars if omitted.
        """
        self._mark_ancestors_dirty()
        self._mark_dirty_computed_vars(var_names)

    def _mark_ancestors_dirty(self) -> None:
        """Record this state as a dirty substate of each of its ancestors."""
        state = self
        while (parent := state.parent_state) is not None:
            name = state.get_name()
            if name in parent.dirty_substates:
                return
            parent.dirty_substates.add(name)
            state = parent

    def _clean(self):
        """Reset the dirty vars of this state and its dirty substates."""
        clean_state(self)

    def get_value(self, key: str) -> Any:
        """Get the value of a field (without proxying).

        The returned value will NOT track dirty state updates.

        Args:
            key: The key of the field.

        Returns:
            The value of the field.

        Raises:
            TypeError: If the key is not a string or MutableProxy.
        """
        if isinstance(key, str):
            # A StateProxy reports the wrapped state's __class__ but not its type,
            # and reads through getattr below, on the state it wraps.
            if (cls := type(self)) is self.__class__ and (
                field := cls.__fields__.get(key)
            ) is not None:
                return field._get_raw(self)
            if isinstance(val := getattr(self, key), MutableProxy):
                return val.__wrapped__
            return val

        msg = f"Invalid key type: {type(key)}. Expected str."
        raise TypeError(msg)

    def dict(
        self, include_computed: bool = True, initial: bool = False, **kwargs
    ) -> builtins.dict[str, Any]:
        """Convert the object to a dictionary.

        Args:
            include_computed: Whether to include computed vars.
            initial: Whether to get the initial value of computed vars.
            **kwargs: Kwargs to pass to the dict method.

        Returns:
            The object as a dictionary.
        """
        if include_computed:
            self._mark_dirty_computed_vars()
        # Read stored fields straight from the instance dict; defaults not
        # stored yet go through `get_value`.
        values = self.__dict__
        base_vars = {
            prop_name: values[prop_name]
            if prop_name in values
            else self.get_value(prop_name)
            for prop_name in self.base_vars
        }
        if initial and include_computed:
            computed_vars = {
                # Include initial computed vars.
                prop_name: (
                    cv._initial_value
                    if is_computed_var(cv)
                    and not isinstance(cv._initial_value, types.Unset)
                    else self.get_value(prop_name)
                )
                for prop_name, cv in self.computed_vars.items()
                if not cv._backend
            }
        elif include_computed:
            computed_vars = {
                # Include the computed vars.
                prop_name: self.get_value(prop_name)
                for prop_name, cv in self.computed_vars.items()
                if not cv._backend
            }
        else:
            computed_vars = {}
        variables = {**base_vars, **computed_vars}
        # A StateProxy runs this as self; its __class__ is the wrapped state's.
        var_keys = self.__class__._var_keys
        d = {
            self.get_full_name(): {
                var_keys[k]: variables[k] for k in sorted(variables)
            },
        }
        for substate_d in [
            v.dict(include_computed=include_computed, initial=initial, **kwargs)
            for v in self.substates.values()
        ]:
            d.update(substate_d)

        return d

    async def __aenter__(self) -> Self:
        """Enter the async context manager protocol.

        This is a no-op for the State class and mainly used in background-tasks/StateProxy.

        Returns:
            The unmodified state (self)
        """
        return self

    async def __aexit__(self, *exc_info: Any) -> None:
        """Exit the async context manager protocol.

        This should not be used for the State class, but exists for
        type-compatibility with StateProxy.

        Args:
            exc_info: The exception info tuple.
        """

    def __getstate__(self):
        """Get the state for redis serialization.

        This method is called by pickle to serialize the object.

        The parent state and substates are not part of it: they are serialized
        separately by the StateManagerRedis to allow for better horizontal
        scaling as state size increases. Only fields bound to this state's class
        are stored on it, so inherited ones are not included either.

        Returns:
            The state dict for serialization.
        """
        cls = type(self)
        fields = vars(self)
        # A field not read yet gets its default saved, so a generated one (like
        # a uuid) is the same when the state is loaded again.
        for name, f in cls.__fields__.items():
            if f._owner is cls and name not in fields:
                fields[name] = f.default_value()
        return fields

    def __setstate__(self, state: builtins.dict[str, Any]):
        """Set the state from redis deserialization.

        This method is called by pickle to deserialize the object.

        Args:
            state: The state dict for deserialization.
        """
        self._init_bookkeeping()
        # Older pickles kept the backend vars in a dict of their own.
        if backend_vars := state.pop("_backend_vars", None):
            state.update(backend_vars)
        instance_dict = vars(self)
        instance_dict.update(state)
        for key in _stale_pickle_keys(type(self)).intersection(instance_dict):
            del instance_dict[key]

    def _check_state_size(
        self,
        pickle_state_size: int,
    ):
        """Print a warning when the state is too large.

        Args:
            pickle_state_size: The size of the pickled state.

        Raises:
            StateTooLargeError: If the state is too large.
        """
        state_full_name = self.get_full_name()
        if (
            state_full_name not in _WARNED_ABOUT_STATE_SIZE
            and pickle_state_size > TOO_LARGE_SERIALIZED_STATE
            and self.substates
        ):
            msg = (
                f"State {state_full_name} serializes to {pickle_state_size} bytes "
                + "which may present performance issues. Consider reducing the size of this state."
            )
            if environment.REFLEX_PERF_MODE.get() == PerformanceMode.WARN:
                logger.warning(msg)
            elif environment.REFLEX_PERF_MODE.get() == PerformanceMode.RAISE:
                raise StateTooLargeError(msg)
            _WARNED_ABOUT_STATE_SIZE.add(state_full_name)

    @classmethod
    @functools.lru_cache
    def _to_schema(cls) -> str:
        """Hash the field names and types that determine state compatibility.

        Returns:
            The hash of the schema.
        """

        def _field_tuple(
            field_name: str,
        ) -> tuple[str, str]:
            model_field = cls.__fields__[field_name]
            return (
                field_name,
                _serialize_type(model_field.type_),
            )

        return md5(
            pickle.dumps(
                sorted(_field_tuple(field_name) for field_name in cls.base_vars)
            )
        ).hexdigest()

    @classmethod
    def _to_frontend_schema(cls) -> str:
        """Hash what a compiled frontend depends on, over the whole state tree.

        For each state below (and including) this one: its full name, the
        names and types of its frontend vars (base and computed), and its
        event handler names. Defaults and values are left out, so a frontend
        compiled from one tree matches a backend running another exactly when
        the two trees are compatible. The compiler writes this hash into the
        frontend and the backend compares it on each socket connect. All names
        are the resolver-independent ones: the scheme digest covers how a
        name resolver rewrites them.

        Returns:
            The hash of the frontend schema.
        """
        return _frontend_schema(cls, RegistrationContext.get())

    def _serialize(self) -> bytes:
        """Serialize the state for redis.

        Returns:
            The serialized state.

        Raises:
            StateSerializationError: If the state cannot be serialized.

        # noqa: DAR401: e
        # noqa: DAR402: StateSerializationError
        """
        payload = b""
        error = ""
        self_schema = self._to_schema()
        pickle_function = pickle.dumps
        try:
            payload = pickle.dumps((self_schema, self))
        except HANDLED_PICKLE_ERRORS as og_pickle_error:
            error = (
                f"Failed to serialize state {self.get_full_name()} due to unpicklable object. "
                "This state will not be persisted. "
            )
            try:
                import dill

                pickle_function = dill.dumps
                payload = dill.dumps((self_schema, self))
            except ImportError:
                error += (
                    f"Pickle error: {og_pickle_error}. "
                    "Consider `pip install 'dill>=0.3.8'` for more exotic serialization support."
                )
            except HANDLED_PICKLE_ERRORS as ex:
                error += f"Dill was also unable to pickle the state: {ex}"

        if (
            len(payload) > TOO_LARGE_SERIALIZED_STATE
            and environment.REFLEX_PERF_MODE.get() != PerformanceMode.OFF
        ):
            self._check_state_size(len(payload))

        if not payload:
            e = StateSerializationError(error)
            try:
                debug_failed_pickles(self, pickle_function)
            except HANDLED_PICKLE_ERRORS as ex:
                for note in ex.__notes__:
                    e.add_note(note)
            raise e

        return payload

    @classmethod
    def _deserialize(
        cls, data: bytes | None = None, fp: BinaryIO | None = None
    ) -> BaseState:
        """Deserialize the state from redis/disk.

        data and fp are mutually exclusive, but one must be provided.

        Args:
            data: The serialized state data.
            fp: The file pointer to the serialized state data.

        Returns:
            The deserialized state.

        Raises:
            ValueError: If both data and fp are provided, or neither are provided.
            StateSchemaMismatchError: If the state schema does not match the expected schema,
                or the stored state can no longer be unpickled (e.g. a class it references
                was moved, deleted or changed).
        """
        if data is not None and fp is None:
            unpickle = functools.partial(pickle.loads, data)
        elif fp is not None and data is None:
            unpickle = functools.partial(pickle.load, fp)
        else:
            msg = "Only one of `data` or `fp` must be provided"
            raise ValueError(msg)
        try:
            (substate_schema, state) = unpickle()
        except Exception as err:
            msg = f"Stored state could not be unpickled: {err!r}"
            raise StateSchemaMismatchError(msg) from err
        if (
            substate_schema != state._to_schema()
            and substate_schema != _legacy_state_schema(type(state))
        ):
            raise StateSchemaMismatchError
        return state


@functools.lru_cache
def _shared_storage_groups(
    root: type[BaseState], context: RegistrationContext
) -> tuple[tuple[tuple[type[BaseState], str, bool], ...], ...]:
    """Group the localStorage vars by storage name.

    Only names that a synced var shares with another var are included.

    Args:
        root: The state at the top of the tree.
        context: The registration context holding the tree.

    Returns:
        The state, var name and sync flag of each var, one group per name.
    """
    # The compiler imports this module.
    from reflex.compiler.utils import _compile_client_storage_recursive

    by_name: dict[str, list[tuple[type[BaseState], str, bool]]] = {}
    # The compile already rejected factories that produce browser storage.
    local_storage = _compile_client_storage_recursive(root, check_factories=False)[1]
    for state_key, options in local_storage.items():
        if name := options.get("name"):
            state_name, _, var_key = state_key.rpartition(".")
            state_cls = root.get_class_substate(state_name)
            by_name.setdefault(name, []).append((
                state_cls,
                state_cls._var_names_by_key[var_key],
                bool(options.get("sync")),
            ))
    # Sorted, so conflicting writes to one name set the other vars the same way
    # in every process.
    return tuple(
        tuple(sorted(members, key=lambda m: (m[0].get_full_name(), m[1])))
        for members in by_name.values()
        if len(members) > 1 and any(sync for _, _, sync in members)
    )


async def _sync_shared_storage(state: BaseState) -> None:
    """Set the synced vars sharing the storage name of a var this event wrote.

    The browser raises the storage event in other tabs only, so the tab that
    stores the value would keep the other vars with its name stale.

    Args:
        state: The root of the states to get the delta for.
    """
    for members in _shared_storage_groups(
        state.get_root_state(), RegistrationContext.get()
    ):
        written = {
            (state_cls, var_name): source.get_value(var_name)
            for state_cls, var_name, _ in members
            if (source := _loaded_substate(state, state_cls.get_full_name()))
            is not None
            and var_name in source.dirty_vars
        }
        if not written:
            continue
        # The vars this event wrote keep their values; the others take the first
        # written value in name order.
        value = next(iter(written.values()))
        for state_cls, var_name, sync in members:
            if sync and (state_cls, var_name) not in written:
                target = await state.get_state(state_cls)
                if target.get_value(var_name) != value:
                    setattr(target, var_name, value)


def _loaded_substate(root: BaseState, state_name: str) -> BaseState | None:
    """Get a substate by its full name only if it is already loaded.

    Args:
        root: The root state.
        state_name: The full name of the substate.

    Returns:
        The substate, or None if it is not loaded.
    """
    state = root
    for name in state_name.split(".")[1:]:
        if (state := state.substates.get(name)) is None:
            return None
    return state


@functools.lru_cache
def _frontend_schema(root: type[BaseState], context: RegistrationContext) -> str:
    """Hash the frontend schema of the state tree below ``root``.

    The tree is read from ``context``, which is part of the cache key: apps in
    one process run on forked registration contexts that share the root class
    but not its substates. ``BaseState._init_var_dependency_dicts`` clears the
    cache whenever a state is added or changed.

    Args:
        root: The state at the top of the tree.
        context: The registration context holding the tree.

    Returns:
        The hash of the frontend schema.
    """

    def _state_entry(state: type[BaseState]) -> list[Any]:
        fields = state.get_fields()
        return [
            state._get_default_full_name(),
            sorted(
                (name, _serialize_type(fields[name].type_)) for name in state.base_vars
            ),
            sorted(
                (name, _serialize_type(cvar._var_type))
                for name, cvar in state.computed_vars.items()
                if not cvar._backend
            ),
            sorted(state.event_handlers),
        ]

    entries = []
    pending = [root]
    while pending:
        state = pending.pop()
        entries.append(_state_entry(state))
        pending.extend(context.get_substates(state))
    entries.sort(key=operator.itemgetter(0))
    return md5(json.dumps(entries, separators=(",", ":")).encode("utf-8")).hexdigest()


def _legacy_state_schema(state_cls: type[BaseState]) -> str:
    """Hash the previous schema format to restore compatible persisted states.

    Args:
        state_cls: The class whose previous schema to compute.

    Returns:
        The schema hash including defaults, as used by older Reflex versions.
    """
    fields = state_cls.__fields__
    return md5(
        pickle.dumps(
            sorted(
                (
                    name,
                    _serialize_type(fields[name].type_),
                    fields[name].default
                    if is_serializable(fields[name].default)
                    else None,
                )
                for name in state_cls.base_vars
            )
        )
    ).hexdigest()


def _serialize_type(type_: Any) -> str:
    """Serialize a type.

    Args:
        type_: The type to serialize.

    Returns:
        The serialized type.
    """
    if not isinstance(type_, type):
        return f"{type_}"
    return f"{type_.__module__}.{type_.__qualname__}"


def is_serializable(value: Any) -> bool:
    """Check if a value is serializable.

    Args:
        value: The value to check.

    Returns:
        Whether the value is serializable.
    """
    try:
        return bool(pickle.dumps(value))
    except Exception:
        return False


T_STATE = TypeVar("T_STATE", bound=BaseState)


class State(BaseState):
    """The app Base State."""

    # The hydrated bool.
    is_hydrated: bool = False
    # Maps the state full_name to an arbitrary token it is linked to for shared state.
    _reflex_internal_links: dict[str, str] | None = None

    @_override_base_method
    async def _get_state_from_redis(self, state_cls: type[T_STATE]) -> T_STATE:
        """Get a state instance from redis with linking support.

        Args:
            state_cls: The class of the state.

        Returns:
            The instance of state_cls associated with this state's client_token.
        """
        if (
            self._reflex_internal_links
            and (
                linked_token := self._reflex_internal_links.get(
                    state_cls._get_default_full_name()
                )
            )
            is not None
        ):
            from reflex.istate.shared import SharedStateBaseInternal

            shared_base = await self.get_state(SharedStateBaseInternal)
            return await shared_base._resolve_linked_state(state_cls, linked_token)  # type: ignore[return-value]
        return await super()._get_state_from_redis(state_cls)

    @event
    async def hydrate(self) -> None:
        """Send the full state to the frontend to synchronize it with the backend."""
        from reflex_base.event.context import EventContext

        # Clear client storage, to respect clearing cookies
        self._reset_client_storage()

        # Mark state as not hydrated (until on_loads are complete)
        self.is_hydrated = False

        # Get the initial state if needed.
        ctx = EventContext.get()
        if ctx.emit_delta_impl is not None:
            await ctx.emit_delta(delta=await _resolve_delta(self.dict()))

        # since a full dict was captured, clean any dirtiness
        self._clean()

    @event
    def set_is_hydrated(self, value: bool) -> None:
        """Set the hydrated state.

        Args:
            value: The hydrated state.
        """
        self.is_hydrated = value

    @event
    async def hydrate_and_load(
        self,
        vars: dict[str, Any] | None = None,
        hashes: list[str] | None = None,
    ) -> list[Event | EventSpec | event.EventCallback] | None:
        """Hydrate the frontend and queue the current page's on_load handlers.

        Sent by the frontend once per websocket (re)connect. Doing the client
        storage reset, the browser-provided client storage values and the
        state snapshot under one state lock avoids separate load/persist
        cycles of the state tree. The snapshot does not pass through
        ``get_delta`` and may not write browser storage, so a second delta
        carries the browser-provided values again, as
        ``update_vars_internal``'s does: ``get_delta`` overrides see them
        there, and the browser stores what they return. Cached dependents are
        included without invalidating their snapshot caches; real assignments
        in an override invalidate those caches normally. A page with on_load
        handlers then gets ``on_load_internal``, which only locks its leaf
        substate.

        Args:
            vars: Client storage vars set in the browser, keyed by fully
                qualified var name.
            hashes: On the first hydrate of a page, the per-state hashes of the
                compiled ``initialState`` the frontend still holds, in sorted
                state name order. States whose hash matches the backend's
                default snapshot only get the vars that differ from it;
                everything else is sent in full.

        Returns:
            ``on_load_internal`` if the current page has on_load handlers.
        """
        from reflex_base.event.context import EventContext

        self._reset_client_storage()
        applied = await _apply_client_storage_vars(self, vars) if vars else []
        self._clean()
        # The snapshot must carry is_hydrated=False: the frontend skips
        # writing client storage for a delta that is not yet hydrated, and
        # the reset defaults above must not be written back to the browser.
        self.is_hydrated = False
        ctx = EventContext.get()
        if ctx.emit_delta_impl is not None:
            delta = await _resolve_delta(self.dict())
            if hashes:
                delta = await _diff_against_initial_state(type(self), delta, hashes)
            # Include the guard and values changed while resolving the snapshot.
            for state_name, changes in (await self._get_resolved_delta()).items():
                delta.setdefault(state_name, {}).update(changes)
            await ctx.emit_delta(delta=delta)
            # Follow-up corrections must be allowed to write browser storage.
            self.dirty_vars.discard(constants.CompileVars.IS_HYDRATED)
            if applied:
                delta = await _get_client_storage_delta(self, applied)
                await ctx.emit_delta(delta=delta)
        if not RegistrationContext.get().app.get_load_events(self.rx_router_url.path):
            self.is_hydrated = True
            return None
        # A separate superseding event, so a navigation can cancel the page's
        # stale on_load work without cancelling this snapshot. The previous
        # page's unfinished on_load chain was already cancelled when this
        # event was enqueued (see BaseStateEventProcessor._supersede_previous).
        return [OnLoadInternalState.on_load_internal]


async def _get_client_storage_delta(
    root: BaseState, applied: list[tuple[BaseState, str]]
) -> Delta:
    """Replay browser storage without discarding real override mutations.

    Args:
        root: The hydrated root state.
        applied: Browser storage fields applied by this hydration.

    Returns:
        Override-filtered storage and cached dependent values.
    """
    # Include cached storage dependents in the one public traversal, even when
    # their branch is visited before the override changes the storage value.
    # Mark delivery only: unchanged caches still hold the snapshot's values.
    for state, name in applied:
        state._mark_dirty_computed_vars((name,), invalidate=False)
        state.dirty_vars.add(name)
        state._mark_ancestors_dirty()
    token = _replay_client_storage.set(True)
    try:
        return await root._get_resolved_delta()
    finally:
        _replay_client_storage.reset(token)
        root._clean()


T = TypeVar("T", bound=BaseState)


def _short_digest(text: str) -> str:
    """Digest text into a short hex string.

    Args:
        text: The text to digest.

    Returns:
        The first 16 hex digits of its SHA-1.
    """
    return hashlib.sha1(text.encode()).hexdigest()[:16]


def state_snapshot_hashes(snapshot: Delta) -> list[str]:
    """Hash a full-tree snapshot as the frontend receives it.

    Used at compile time for the ``initialState`` baked into the frontend and
    at runtime for the backend's own default snapshot, so equal hashes mean the
    frontend already holds exactly the backend's defaults for that state.

    Args:
        snapshot: A resolved full-tree dict, as returned by ``BaseState.dict``.

    Returns:
        A digest of the sorted state names, followed by a digest of each
        state's serialized vars in that order; the first entry binds the
        rest to the state names they were computed for.
    """
    names = sorted(snapshot)
    return [
        _short_digest("\n".join(names)),
        *(
            _short_digest(format.json_dumps(snapshot[state_name]))
            for state_name in names
        ),
    ]


@dataclasses.dataclass(frozen=True)
class _InitialSnapshot:
    """The defaults the compiled frontend holds, as the backend last computed them."""

    # The number of state classes registered when the snapshot was taken.
    n_state_classes: int
    # Per state full name, each var's serialized default value.
    serialized: dict[str, dict[str, str]]
    # The digest of the sorted state names.
    names_digest: str
    # Per state full name, the hash of its serialized defaults.
    hashes: dict[str, str]


# Per root state class: the resolved default snapshot the frontend was compiled with.
_initial_snapshot_cache: dict[type[BaseState], _InitialSnapshot] = {}


def _serialize_var(value: Any) -> str:
    """Serialize a var value exactly as it reaches the frontend.

    Dict keys are not sorted: their order is observable (e.g. in
    ``rx.foreach``), and sorting fails on keys of mixed types.

    Args:
        value: The resolved var value.

    Returns:
        The JSON text of the value.
    """
    return format.json_dumps(value)


def cache_initial_snapshot(root_cls: type[BaseState], snapshot: Delta) -> None:
    """Remember the default snapshot the frontend was compiled with.

    Called by the compiler so a backend running in the compiling process
    diffs hydrates against exactly the values baked into the bundle, and
    picks up new defaults on every hot reload.

    Args:
        root_cls: The root state class the snapshot was taken from.
        snapshot: The resolved full-tree default snapshot.
    """
    names_digest, *state_hashes = state_snapshot_hashes(snapshot)
    _initial_snapshot_cache[root_cls] = _InitialSnapshot(
        n_state_classes=len(all_base_state_classes),
        serialized={
            state_name: {name: _serialize_var(value) for name, value in vars.items()}
            for state_name, vars in snapshot.items()
        },
        names_digest=names_digest,
        hashes=dict(zip(sorted(snapshot), state_hashes, strict=True)),
    )


async def _diff_against_initial_state(
    root_cls: type[BaseState], delta: Delta, hashes: list[str]
) -> Delta:
    """Drop vars the frontend already holds at their default value.

    Values are compared in their serialized form, so a value that is
    Python-equal but JSON-distinct from its default (``1`` vs ``1.0``,
    ``0`` vs ``False``, a dict with its keys reordered) is still sent.

    Args:
        root_cls: The root state class; its default snapshot is computed once.
        delta: The resolved full snapshot about to be sent.
        hashes: The digest of the frontend's compiled state names followed
            by its per-state hashes of the compiled ``initialState``, in
            sorted state name order.

    Returns:
        The delta with unchanged vars removed for every state whose compiled
        defaults match the backend's, and left untouched for the others.
    """
    cached = _initial_snapshot_cache.get(root_cls)
    if cached is None or cached.n_state_classes != len(all_base_state_classes):
        # No compile happened in this process, or state classes were defined
        # after the last snapshot: compute the defaults the same way.
        cache_initial_snapshot(
            root_cls,
            await _resolve_delta(
                root_cls(_reflex_internal_init=True).dict(initial=True)
            ),
        )
        cached = _initial_snapshot_cache[root_cls]
    if len(hashes) != len(cached.hashes) + 1 or hashes[0] != cached.names_digest:
        # The frontend was compiled against a different set of states, or the
        # payload is malformed.
        return delta
    frontend_hashes = dict(zip(sorted(cached.hashes), hashes[1:], strict=True))
    diff: Delta = {}
    for state_name, state_vars in delta.items():
        default_vars = cached.serialized.get(state_name)
        if default_vars is None or frontend_hashes.get(state_name) != cached.hashes.get(
            state_name
        ):
            diff[state_name] = state_vars
            continue
        changed = {
            name: value
            for name, value in state_vars.items()
            if name not in default_vars or _serialize_var(value) != default_vars[name]
        }
        if changed:
            diff[state_name] = changed
    return diff


async def _apply_client_storage_vars(
    state: BaseState, vars: dict[str, Any]
) -> list[tuple[BaseState, str]]:
    """Apply browser-provided client storage values to the states that own them.

    Args:
        state: Any state in the tree; used to reach the owning substates.
        vars: Values keyed by ``{state.get_full_name()}.{var_key}``, where
            ``var_key`` is the key the var goes by on the wire.

    Returns:
        Each var that was set, with the state that owns it.
    """
    applied: list[tuple[BaseState, str]] = []
    for var, value in vars.items():
        state_name, _, var_key = var.rpartition(".")
        var_state_cls = State.get_class_substate(state_name)
        var_name = var_state_cls._var_names_by_key.get(var_key)
        if var_name is not None and var_state_cls._is_client_storage(var_name):
            var_state = await state.get_state(var_state_cls)
            setattr(var_state, var_name, value)
            applied.append((var_state, var_name))
    return applied


def _load_events_for_page(
    state: State,
) -> list[Event | EventSpec | event.EventCallback] | None:
    """Queue the on_load handlers for the page the client is on.

    Sets ``is_hydrated`` directly when the page has no on_load handlers, so no
    extra event round trip is needed for the common case.

    Args:
        state: Any state in the tree; ``is_hydrated`` is set through it.

    Returns:
        The on_load events followed by the hydrated flip, or None.
    """
    load_events = RegistrationContext.get().app.get_load_events(
        state.rx_router_url.path
    )
    if not load_events:
        state.is_hydrated = True
        return None
    state.is_hydrated = False
    return [
        *Event.from_event_type(load_events),
        OnLoadInternalState.set_is_hydrated(True),
    ]


def dynamic(func: Callable[[T], Component]):
    """Create a dynamically generated components from a state class.

    Args:
        func: The function to generate the component.

    Returns:
        The dynamically generated component.

    Raises:
        DynamicComponentInvalidSignatureError: If the function does not have exactly one parameter or a type hint for the state class.
    """
    number_of_parameters = len(inspect.signature(func).parameters)

    func_signature = get_type_hints(func)

    if "return" in func_signature:
        func_signature.pop("return")

    values = list(func_signature.values())

    if number_of_parameters != 1:
        msg = "The function must have exactly one parameter, which is the state class."
        raise DynamicComponentInvalidSignatureError(msg)

    if len(values) != 1:
        msg = "You must provide a type hint for the state class in the function."
        raise DynamicComponentInvalidSignatureError(msg)

    state_class: type[T] = values[0]

    def wrapper() -> Component:
        from reflex_components_core.base.fragment import fragment

        return fragment(state_class._evaluate(lambda state: func(state)))

    return wrapper


# sessionStorage key holding the ms timestamp of the last reload on error
LAST_RELOADED_KEY = "reflex_last_reloaded_on_error"


class FrontendEventExceptionState(State):
    """Substate for handling frontend exceptions."""

    # If the frontend error message contains any of these strings, automatically reload the page.
    auto_reload_on_errors: ClassVar[list[re.Pattern]] = [
        re.compile(  # Chrome/Edge
            re.escape("TypeError: Cannot read properties of null")
        ),
        re.compile(re.escape("TypeError: null is not an object")),  # Safari
        re.compile(r"TypeError: can't access property \".*\" of null"),  # Firefox
        # Firefox: property access is on a function that returns null.
        re.compile(
            re.escape("TypeError: can't access property \"")
            + r".*"
            + re.escape('", ')
            + r".*"
            + re.escape(" is null")
        ),
    ]

    @_typing_event
    def handle_frontend_exception(
        self, info: str, component_stack: str
    ) -> Iterator[EventSpec]:
        """Handle frontend exceptions.

        If a frontend exception handler is provided, it will be called.
        Otherwise, the default frontend exception handler will be called.

        Args:
            info: The exception information.
            component_stack: The stack trace of the component where the exception occurred.

        Yields:
            Optional auto-reload event for certain errors outside cooldown period.
        """
        # Handle automatic reload for certain errors.
        if type(self).auto_reload_on_errors and any(
            error.search(info) for error in type(self).auto_reload_on_errors
        ):
            yield call_script(
                f"const last_reload = parseInt(window.sessionStorage.getItem('{LAST_RELOADED_KEY}')) || 0;"
                f"if (Date.now() - last_reload > {auto_reload_cooldown() // timedelta(milliseconds=1)})"
                "{"
                f"window.sessionStorage.setItem('{LAST_RELOADED_KEY}', Date.now().toString());"
                "window.location.reload();"
                "}"
            )
        # Escape rich markup so a JS error message containing square brackets
        # (e.g. "x[/bold]y is not a function") cannot style backend logs or
        # raise MarkupError when printed through the console helpers. The text
        # is not otherwise sanitized: stack traces are multi-line by nature and
        # truncating them would lose the information this handler exists for.
        RegistrationContext.get().app.frontend_exception_handler(
            Exception(escape(info))
        )


class UpdateVarsInternalState(State):
    """Substate for handling internal state var updates."""

    @_typing_event
    async def update_vars_internal(self, vars: dict[str, Any]) -> None:
        """Apply updates to fully qualified state vars.

        The keys in `vars` should be in the form of `{state.get_full_name()}.{var_key}`,
        where `var_key` is the key the var goes by on the wire, and each value
        will be set on the appropriate substate instance.

        This function is primarily used to apply cookie and local storage
        updates from the frontend to the appropriate substate.

        Args:
            vars: The fully qualified vars and values to update.
        """
        await _apply_client_storage_vars(self, vars)


class OnLoadInternalState(State):
    """Substate for handling on_load event enumeration.

    This is a separate substate to avoid deserializing the entire state tree for every page navigation.
    """

    # A newer navigation supersedes the previous unfinished on_load chain for
    # the same client token, cancelling its stale work (#6593); so does a
    # reconnect's hydrate_and_load, through the event processor.
    @event(supersedes=True)
    def on_load_internal(self) -> list[Event | EventSpec | event.EventCallback] | None:
        """Queue on_load handlers for the current page.

        Returns:
            The list of events to queue for on load handling.
        """
        return _load_events_for_page(self)

    @event
    def set_is_hydrated(self, value: bool) -> None:
        """Set the hydrated flag from this leaf substate.

        Targeting the leaf instead of ``State.set_is_hydrated`` keeps the
        redis state manager from fetching and persisting every substate in the
        app just to flip one root var.

        Args:
            value: The hydrated state.
        """
        self.is_hydrated = value


class ComponentState(State, mixin=True):
    """Base class to allow for the creation of a state instance per component.

    This allows for the bundling of UI and state logic into a single class,
    where each instance has a separate instance of the state.

    Subclass this class and define vars and event handlers in the traditional way.
    Then define a `get_component` method that returns the UI for the component instance.

    See the full [docs](https://reflex.dev/docs/state-structure/component-state/) for more.

    Basic example:
    ```python
    # Subclass ComponentState and define vars and event handlers.
    class Counter(rx.ComponentState):
        # Define vars that change.
        count: int = 0

        # Define event handlers.
        def increment(self):
            self.count += 1

        def decrement(self):
            self.count -= 1

        @classmethod
        def get_component(cls, **props):
            # Access the state vars and event handlers using `cls`.
            return rx.hstack(
                rx.button("Decrement", on_click=cls.decrement),
                rx.text(cls.count),
                rx.button("Increment", on_click=cls.increment),
                **props,
            )

    counter = Counter.create()
    ```
    """

    # The number of components created from this class.
    _per_component_state_instance_count: ClassVar[int] = 0

    def __init__(self, *args, **kwargs):
        """Do not allow direct initialization of the ComponentState.

        Args:
            *args: The args to pass to the State init method.
            **kwargs: The kwargs to pass to the State init method.

        Raises:
            ReflexRuntimeError: If the ComponentState is initialized directly.
        """
        if self._mixin:
            raise ReflexRuntimeError(
                f"{ComponentState.__name__} {type(self).__name__} is not meant to be initialized directly. "
                + "Use the `create` method to create a new instance and access the state via the `State` attribute."
            )
        super().__init__(*args, **kwargs)

    @classmethod
    def __init_subclass__(cls, mixin: bool = True, **kwargs):
        """Overwrite mixin default to True.

        Args:
            mixin: Whether the subclass is a mixin and should not be initialized.
            **kwargs: The kwargs to pass to the init_subclass method.
        """
        super().__init_subclass__(mixin=mixin, **kwargs)

    @classmethod
    def get_component(cls, *children, **props) -> Component:
        """Get the component instance.

        Args:
            children: The children of the component.
            props: The props of the component.

        Raises:
            NotImplementedError: if the subclass does not override this method.
        """
        msg = f"{cls.__name__} must implement get_component to return the component instance."
        raise NotImplementedError(msg)

    @classmethod
    def create(cls, *children, _state_key: str | None = None, **props) -> Component:
        """Create a new instance of the Component.

        Args:
            children: The children of the component.
            _state_key: Names this instance's state. Must be a valid Python
                identifier without uppercase letters and unique among the keyed
                instances of components with this class name. Unkeyed instances
                are named by creation order instead.
            props: The props of the component.

        Returns:
            A new instance of the Component with an independent copy of the State.

        Raises:
            ValueError: If ``_state_key`` is not a string usable as a name segment.
            StateValueError: If ``_state_key`` is already used by another instance.
        """
        from reflex_base.utils.exceptions import StateValueError

        from reflex.compiler.compiler import into_component

        if _state_key is not None:
            # It becomes part of a class name, so anything that is not an
            # identifier string is rejected here rather than further in. The
            # default state name is snake-cased, which reads ``cartItem`` as
            # ``cart_item``, so capitals would let two keys name one state.
            if (
                not isinstance(_state_key, str)
                or not _state_key.isidentifier()
                or _state_key != _state_key.lower()
            ):
                msg = (
                    "_state_key must be a string that is a valid Python identifier "
                    f"without uppercase letters, got {_state_key!r}."
                )
                raise ValueError(msg)
            # Doubled separator: an unkeyed name is always ``_n`` followed by
            # digits, so no key can produce one.
            state_cls_name = f"{cls.__name__}__{_state_key}"
            # Report the key rather than letting the generated class name reach
            # the sibling-shadowing guard, whose message names neither.
            existing = getattr(reflex.istate.dynamic, state_cls_name, None)
            if existing is not None:
                owner = existing.__mro__[1]
                msg = (
                    f"_state_key={_state_key!r} is already used by a "
                    f"{owner.__module__}.{owner.__qualname__} instance. A key names "
                    "one state per component: create the component once and reuse "
                    "that instance on every page that renders it, or pick another key."
                )
                raise StateValueError(msg)
        else:
            # Keyed instances do not advance the counter, so adding one leaves
            # the unkeyed names alone.
            cls._per_component_state_instance_count += 1
            state_cls_name = (
                f"{cls.__name__}_n{cls._per_component_state_instance_count}"
            )
        component_state = type(
            state_cls_name,
            (cls, State),
            {"__module__": reflex.istate.dynamic.__name__},
            mixin=False,
        )
        # Save a reference to the dynamic state for pickle/unpickle.
        setattr(reflex.istate.dynamic, state_cls_name, component_state)
        component = component_state.get_component(*children, **props)
        component = into_component(component)
        component.State = component_state
        return component


@dataclasses.dataclass(
    frozen=True,
)
class StateUpdate:
    """A state update sent to the frontend.

    Substates without a registered frontend dispatch function are skipped and
    reported to the backend through ``client_error`` (see
    ``EventNamespace.on_client_error``).
    """

    # The state delta.
    delta: DeltaMapping = dataclasses.field(default_factory=dict)

    # Events to be added to the event queue.
    events: list[Event] = dataclasses.field(default_factory=list)

    # Deprecated: previously indicated whether the event processing is complete.
    final: bool | None = dataclasses.field(default=None, repr=False)

    def __post_init__(self):
        """Warn if the deprecated `final` attribute is supplied."""
        if self.final is not None:
            console.deprecate(
                feature_name="StateUpdate.final",
                reason="The final attribute is no longer used.",
                deprecation_version="0.9.0",
                removal_version="1.0",
            )


_STATE_UPDATE_FIELDS = tuple(field.name for field in dataclasses.fields(StateUpdate))


@serializer(to=dict)
def serialize_state_update(update: StateUpdate) -> dict:
    """Serialize a StateUpdate to a dictionary.

    Args:
        update: The StateUpdate to serialize.

    Returns:
        The serialized StateUpdate.
    """
    return {
        name: value for name in _STATE_UPDATE_FIELDS if (value := getattr(update, name))
    }


def code_uses_state_contexts(javascript_code: str) -> bool:
    """Check if the rendered Javascript uses state contexts.

    Args:
        javascript_code: The Javascript code to check.

    Returns:
        True if the code subscribes to a state context.
    """
    return "useStateContext(" in javascript_code


def reload_state_module(
    module: str,
    state: type[BaseState] = State,
) -> None:
    """Reset rx.State subclasses to avoid conflict when reloading.

    Args:
        module: The module to reload.
        state: Recursive argument for the state class to reload.

    """
    # Clean out all potentially dirty states of reloaded modules.
    if module is not None:
        state._potentially_dirty_states = {
            pd_state
            for pd_state in state._potentially_dirty_states
            if pd_state._get_source_module() != module
        }
    reg_ctx = RegistrationContext.get()
    substates = reg_ctx.get_substates(state)
    for subclass in tuple(substates):
        reload_state_module(module=module, state=subclass)
        if subclass._get_source_module() == module and module is not None:
            all_base_state_classes.pop(subclass._get_default_full_name(), None)
            subclass._is_registered = False
            substates.remove(subclass)
            # Free its name there, or the reloaded module cannot build it again.
            if vars(reflex.istate.dynamic).get(subclass.__name__) is subclass:
                delattr(reflex.istate.dynamic, subclass.__name__)
            state._always_dirty_substates.discard(subclass)
            state._var_dependencies = {}
            state._init_var_dependency_dicts()
    state.get_class_substate.cache_clear()
