"""A module to hold state proxy classes."""

from __future__ import annotations

import asyncio
import copy
import dataclasses
import functools
import inspect
import json
import sys
from collections.abc import (
    Callable,
    ItemsView,
    Iterable,
    Iterator,
    Mapping,
    MappingView,
    Sequence,
    ValuesView,
)
from importlib import import_module
from importlib.util import find_spec
from types import MappingProxyType, MethodType
from typing import (
    TYPE_CHECKING,
    Any,
    ClassVar,
    Generic,
    Literal,
    NoReturn,
    Self,
    SupportsIndex,
    TypeVar,
    cast,
    overload,
)

import wrapt
from reflex_base import constants
from reflex_base.event import Event, EventHandler
from reflex_base.event.context import EventContext
from reflex_base.utils.exceptions import ImmutableStateError
from reflex_base.utils.serializers import (
    _dataclass_serializer,
    get_serializer,
    serializer,
)
from reflex_base.utils.types import (
    _MUTABLE_BUILTIN_TYPES,
    _MUTABLE_MODEL_BASES,
    is_mutable_type,
)
from reflex_base.vars.base import Field

from reflex.istate.manager.token import BaseStateToken

if TYPE_CHECKING:
    from reflex.state import BaseState, StateUpdate

T_STATE = TypeVar("T_STATE", bound="BaseState")
T = TypeVar("T")
_KT = TypeVar("_KT")
_VT = TypeVar("_VT")
_AccessSpec = (
    tuple[Literal["attr"], str]
    | tuple[Literal["item"], Any]
    | tuple[Literal["unrefreshable"], None]
)
_UNREFRESHABLE_ACCESS_SPEC: _AccessSpec = ("unrefreshable", None)

# Cached filename of the dataclasses module, used to detect reads originating
# from `dataclasses.asdict`/`astuple` internals on the proxy read hot-path.
_DATACLASSES_FILE = dataclasses.__file__

# wrapt's C-level proxy constructors, called directly while building a proxy, as
# it is a per-element hot path. wrapt 2 wraps `ObjectProxy.__new__` in Python:
# the C one is on `BaseObjectProxy`. Storing `_self_` attributes through
# `_PROXY_SETATTR` skips the Python-level dispatch in `MutableProxy.__setattr__`;
# `object.__setattr__` is not usable here: on Python <= 3.13 it rejects instances
# whose static base (wrapt's C ObjectProxy) overrides tp_setattro.
_PROXY_NEW: Callable[[type], Any] = getattr(
    wrapt, "BaseObjectProxy", wrapt.ObjectProxy
).__new__
_PROXY_INIT = wrapt.ObjectProxy.__init__
_PROXY_SETATTR = wrapt.ObjectProxy.__setattr__

# Exact types of the values a proxy hands out unchanged: they are never callable
# and `is_mutable_type` never accepts them, so no check needs to run on them.
_SCALAR_TYPES = frozenset({str, int, float, bool, type(None), bytes, tuple})

# The data `@dataclass` writes on the class. Callers read it off the class,
# which the proxy's instance-level forwarding cannot answer for; the methods
# `@dataclass` writes need no copy, resolving through the wrapped object.
_DATACLASS_CLASS_ATTRS = (
    dataclasses._FIELDS,  # pyright: ignore [reportAttributeAccessIssue]
    dataclasses._PARAMS,  # pyright: ignore [reportAttributeAccessIssue]
    "__match_args__",
)


def _dataclass_proxy_namespace(wrapped_cls: type) -> dict[str, Any]:
    """Collect the dataclass metadata to define a wrapped type's proxy class with.

    Args:
        wrapped_cls: The wrapped dataclass type.

    Returns:
        The metadata attributes to copy, keyed by name.
    """
    # A class attribute is found before `__getattr__` forwards, so a name the
    # dataclass declares as an instance field must not be copied. `fields()`
    # lists exactly those, excluding the ClassVar and InitVar entries that
    # `__dataclass_fields__` also carries, which stay class-level regardless.
    instance_fields = {field.name for field in dataclasses.fields(wrapped_cls)}  # pyright: ignore [reportArgumentType]
    return {
        attr: getattr(wrapped_cls, attr)
        for attr in _DATACLASS_CLASS_ATTRS
        # `hasattr` skips metadata the class was declared without, such as
        # `__match_args__` under `@dataclass(match_args=False)`.
        if attr not in instance_fields and hasattr(wrapped_cls, attr)
    }


def _is_ancestor(obj: Any, state: BaseState) -> bool:
    """Whether an object is an ancestor of a state in its tree.

    Args:
        obj: The object.
        state: The state.

    Returns:
        True if the object is a parent, grandparent, etc. of the state.
    """
    parent = state.parent_state
    while parent is not None:
        if parent is obj:
            return True
        parent = parent.parent_state
    return False


def _call_on_ancestor(
    proxy: StateProxy, func: Callable, owner: type, /, *args: Any, **kwargs: Any
) -> Any:
    """Call an inherited event handler on the ancestor declaring it.

    The ancestor is found when called, in the tree the proxy wraps then: entering
    the proxy may have reloaded the tree since the handler was accessed.

    Args:
        proxy: The proxy the handler was accessed through.
        func: The function of the handler.
        owner: The class of the ancestor declaring the handler.
        *args: The positional arguments of the call.
        **kwargs: The keyword arguments of the call.

    Returns:
        The return value of the handler.
    """
    ancestor = proxy.__wrapped__.parent_state
    while type(ancestor) is not owner:
        ancestor = ancestor.parent_state
    return func(type(proxy)(ancestor, parent_state_proxy=proxy), *args, **kwargs)


class _StateProxyMeta(type):
    """Forward missing class attributes to the wrapped state's class."""

    def __getattr__(cls, name: str) -> Any:
        """Resolve a name on the wrapped state class.

        Args:
            name: The attribute name.

        Returns:
            The attribute from the wrapped state class.

        Raises:
            AttributeError: If this is a base proxy class, or the wrapped
                state class does not define the name.
        """
        wrapped_cls = cls.__dict__.get("_wrapped_state_cls")
        if wrapped_cls is None:
            msg = f"type object {cls.__name__!r} has no attribute {name!r}"
            raise AttributeError(msg)
        return getattr(wrapped_cls, name)


class StateProxy(wrapt.ObjectProxy, metaclass=_StateProxyMeta):
    """Proxy of a state instance to control mutability of vars for a background task.

    Since a background task runs against a state instance without holding the
    state_manager lock for the token, the reference may become stale if the same
    state is modified by another event handler.

    The proxy object ensures that writes to the state are blocked unless
    explicitly entering a context which refreshes the state from state_manager
    and holds the lock for the token until exiting the context. After exiting
    the context, a StateUpdate may be emitted to the frontend to notify the
    client of the state change.

    A background task will be passed the `StateProxy` as `self`, so mutability
    can be safely performed inside an `async with self` block.

        class State(rx.State):
            counter: int = 0

            @rx.event(background=True)
            async def bg_increment(self):
                await asyncio.sleep(1)
                async with self:
                    self.counter += 1
    """

    def __new__(
        cls,
        state_instance: BaseState,
        event: Event | None = None,
        parent_state_proxy: StateProxy | None = None,
    ) -> Self:
        """Create a proxy whose type forwards class attributes to the wrapped state.

        Args:
            state_instance: The state instance to proxy.
            event: The event associated with the state modification context.
            parent_state_proxy: The parent state proxy, for linked mutability.

        Returns:
            A proxy specialized to the wrapped state's class.
        """
        return cast(
            Self, _new_state_proxy(cls, state_instance, event, parent_state_proxy)
        )

    def __init__(
        self,
        state_instance: BaseState,
        event: Event | None = None,
        parent_state_proxy: StateProxy | None = None,
    ):
        """Create a proxy for a state instance.

        If `get_state` is used on a StateProxy, the resulting state will be
        linked to the given state via parent_state_proxy. The first state in the
        chain is the state that initiated the background task.

        Args:
            state_instance: The state instance to proxy.
            event: The event associated with the state modification context.
            parent_state_proxy: The parent state proxy, for linked mutability and context tracking.
        """
        super().__init__(state_instance)
        self._self_event = event
        self._self_substate_path = tuple(state_instance.get_full_name().split("."))
        self._self_substate_token = BaseStateToken(
            ident=EventContext.get().token,
            cls=state_instance.__class__,
        )
        self._self_actx = None
        self._self_mutable = False
        self._self_actx_lock = asyncio.Lock()
        self._self_actx_lock_holder = None
        self._self_parent_state_proxy = parent_state_proxy
        # Whether `async with self` was ever entered; a background handler that
        # never did emitted no delta, so the processor flushes once for it.
        self._self_entered_context = False

    def _is_mutable(self) -> bool:
        """Check if the state is mutable.

        Returns:
            Whether the state is mutable.
        """
        if self._self_parent_state_proxy is not None:
            return self._self_parent_state_proxy._is_mutable() or self._self_mutable
        return self._self_mutable

    async def __aenter__(self) -> Self:
        """Enter the async context manager protocol.

        Sets mutability to True and enters the `App.modify_state` async context,
        which refreshes the state from state_manager and holds the lock for the
        given state token until exiting the context.

        Background tasks should avoid blocking calls while inside the context.

        Returns:
            This StateProxy instance in mutable mode.

        Raises:
            ImmutableStateError: If the state is already mutable.
        """
        if self._self_parent_state_proxy is not None:
            parent_state = (
                await self._self_parent_state_proxy.__aenter__()
            ).__wrapped__
            try:
                super().__setattr__(
                    "__wrapped__",
                    await parent_state.get_state(self._self_substate_token.cls),
                )
            except (Exception, asyncio.CancelledError):
                # The parent holds the state lock, and __aexit__ will not be called when __aenter__ raises.
                await self._self_parent_state_proxy.__aexit__(*sys.exc_info())
                raise
            self._self_entered_context = True
            return self
        current_task = asyncio.current_task()
        if (
            self._self_actx_lock.locked()
            and current_task == self._self_actx_lock_holder
        ):
            msg = "The state is already mutable. Do not nest `async with self` blocks."
            raise ImmutableStateError(msg)

        ctx = EventContext.get()

        await self._self_actx_lock.acquire()
        try:
            self._self_actx_lock_holder = current_task
            self._self_actx = ctx.state_manager.modify_state_with_links(
                token=self._self_substate_token, event=self._self_event
            )
            mutable_state = await self._self_actx.__aenter__()
            self._self_mutable = True
            self._self_entered_context = True
            super().__setattr__(
                "__wrapped__", mutable_state.get_substate(self._self_substate_path)
            )
            # An awaited handler runs inline on this tree while the lock is held.
            ctx.set_locked_root(mutable_state)
            from reflex.state import State

            if type(mutable_state) is State and not mutable_state.router_data:
                # The tree expired while the lock was released: rehydrate it, so
                # the client drops stale values. The task's route may be a page
                # the client left, so the tree stays routeless and the client's
                # next event loads its current page.
                from reflex_base.event.processor import BaseStateEventProcessor

                await BaseStateEventProcessor._rehydrate_snapshot(mutable_state)
        except (Exception, asyncio.CancelledError):
            # Restore the proxy to a consistent state since __aexit__ will not be called when __aenter__ raises.
            await self.__aexit__(*sys.exc_info())
            raise
        return self

    async def __aexit__(self, *exc_info: Any) -> None:
        """Exit the async context manager protocol.

        Sets proxy mutability to False and persists any state changes.

        Args:
            exc_info: The exception info tuple.
        """
        if self._self_parent_state_proxy is not None:
            await self._self_parent_state_proxy.__aexit__(*exc_info)
            return
        try:
            if self._self_mutable and self._self_actx is not None:
                root_state = self.__wrapped__._get_root_state()
                delta = await root_state._get_resolved_delta()
                root_state._clean()
                # When the frontend vars are modified emit the delta to the frontend.
                if delta:
                    ctx = EventContext.get()
                    await ctx.emit_delta(delta)
        finally:
            try:
                if self._self_mutable and self._self_actx is not None:
                    try:
                        await EventContext.get().release_lock()
                    finally:
                        # Waiting for inline runs may be cancelled; the state
                        # manager's lock must be released regardless.
                        await self._self_actx.__aexit__(*exc_info)
            finally:
                self._self_actx = None
                self._self_mutable = False
                self._self_actx_lock_holder = None
                self._self_actx_lock.release()

    def __enter__(self):
        """Enter the regular context manager protocol.

        This is not supported for background tasks, and exists only to raise a more useful exception
        when the StateProxy is used incorrectly.

        Raises:
            TypeError: always, because only async contextmanager protocol is supported.
        """
        msg = "Background task must use `async with self` to modify state."
        raise TypeError(msg)

    def __exit__(self, *exc_info: Any) -> None:
        """Exit the regular context manager protocol.

        Args:
            exc_info: The exception info tuple.
        """

    def __getattr__(self, name: str) -> Any:
        """Get the attribute from the underlying state instance.

        Args:
            name: The name of the attribute.

        Returns:
            The value of the attribute.

        Raises:
            ImmutableStateError: If the state is not in mutable mode.
        """
        if name == constants.ROUTER:
            from reflex.state import _router_fget

            # Router fields belong to the root. A linked proxy keeps their dirty
            # tracking there while enforcing the calling proxy's mutation guard.
            root_state = self.__wrapped__._get_root_state()
            router_proxy = (
                self
                if root_state is self.__wrapped__
                else type(self)(root_state, parent_state_proxy=self)
            )
            return _router_fget(cast("BaseState", router_proxy))

        if name in ["substates", "parent_state"] and not self._is_mutable():
            msg = (
                "Background task StateProxy is immutable outside of a context "
                "manager. Use `async with self` to modify state."
            )
            raise ImmutableStateError(msg)

        value = super().__getattr__(name)  # pyright: ignore[reportAttributeAccessIssue]
        if not name.startswith("_self_") and isinstance(value, MutableProxy):
            # Ensure mutations to these containers are blocked unless proxy is
            # mutable. An inherited field lives on an ancestor state: proxy
            # that one, linked to this proxy for mutability.
            owner = value._self_state
            return ImmutableMutableProxy(
                wrapped=value.__wrapped__,
                state=cast(
                    "BaseState",
                    self
                    if owner is self.__wrapped__
                    else type(self)(owner, parent_state_proxy=self),
                ),
                field_name=value._self_field_name,
            )
        if isinstance(value, MethodType):
            if value.__self__ is self.__wrapped__:
                # Rebind methods and event handlers to the proxy instance
                value = type(value)(value.__func__, self)
            elif _is_ancestor(value.__self__, self.__wrapped__):
                # An inherited event handler runs on the ancestor declaring it.
                value = functools.partial(
                    _call_on_ancestor, self, value.__func__, type(value.__self__)
                )
        return value

    def _bind_overridden_handler(
        self, fn: Callable, owner: type[BaseState]
    ) -> Callable:
        """Bind the function of a handler that `super()` reached through this proxy.

        Bound like the handlers `__getattr__` returns, but without the guard
        against calling a background task directly: an overriding background
        handler runs the one it extends in its own task.

        Args:
            fn: The function of the overridden handler.
            owner: The state class or mixin declaring the overridden handler.

        Returns:
            The function bound to this proxy, or to the ancestor declaring it.
        """
        if owner._mixin or type(self.__wrapped__) is owner:
            return MethodType(fn, self)
        return functools.partial(_call_on_ancestor, self, fn, owner)

    def __setattr__(self, name: str, value: Any) -> None:
        """Set the attribute on the underlying state instance.

        If the attribute is internal, set it on the proxy instance instead.

        Args:
            name: The name of the attribute.
            value: The value of the attribute.

        Raises:
            ImmutableStateError: If the state is not in mutable mode.
        """
        from reflex.state import BaseState

        if (
            name.startswith("_self_")  # wrapper attribute
            or self._is_mutable()  # lock held
            or name in BaseState.__slots__  # bookkeeping, never persisted
        ):
            super().__setattr__(name, value)
            return

        msg = (
            "Background task StateProxy is immutable outside of a context "
            "manager. Use `async with self` to modify state."
        )
        raise ImmutableStateError(msg)

    def get_substate(self, path: Sequence[str]) -> BaseState:
        """Only allow substate access with lock held.

        Args:
            path: The path to the substate.

        Returns:
            The substate.

        Raises:
            ImmutableStateError: If the state is not in mutable mode.
        """
        if not self._is_mutable():
            msg = (
                "Background task StateProxy is immutable outside of a context "
                "manager. Use `async with self` to modify state."
            )
            raise ImmutableStateError(msg)
        return self.__wrapped__.get_substate(path)

    async def get_state(self, state_cls: type[T_STATE]) -> T_STATE:
        """Get an instance of the state associated with this token.

        Args:
            state_cls: The class of the state.

        Returns:
            The state.

        Raises:
            ImmutableStateError: If the state is not in mutable mode.
        """
        if not self._is_mutable():
            msg = (
                "Background task StateProxy is immutable outside of a context "
                "manager. Use `async with self` to modify state."
            )
            raise ImmutableStateError(msg)
        return type(self)(
            await self.__wrapped__.get_state(state_cls),
            event=self._self_event,
            parent_state_proxy=self,
        )  # pyright: ignore [reportReturnType]

    async def _as_state_update(self, *args, **kwargs) -> StateUpdate:
        """Temporarily allow mutability to access parent_state.

        Args:
            *args: The args to pass to the underlying state instance.
            **kwargs: The kwargs to pass to the underlying state instance.

        Returns:
            The state update.
        """
        original_mutable = self._self_mutable
        self._self_mutable = True
        try:
            return await self.__wrapped__._as_state_update(*args, **kwargs)
        finally:
            self._self_mutable = original_mutable


class ReadOnlyStateProxy(StateProxy):
    """A read-only proxy for a state."""

    def __setattr__(self, name: str, value: Any) -> None:
        """Prevent setting attributes on the state for read-only proxy.

        Args:
            name: The attribute name.
            value: The attribute value.

        Raises:
            NotImplementedError: Always raised when trying to set an attribute on proxied state.
        """
        if name.startswith("_self_"):
            # Special case attributes of the proxy itself, not applied to the wrapped object.
            super().__setattr__(name, value)
            return
        msg = "This is a read-only state proxy."
        raise NotImplementedError(msg)

    def mark_dirty(self):
        """Mark the state as dirty.

        Raises:
            NotImplementedError: Always raised when trying to mark the proxied state as dirty.
        """
        msg = "This is a read-only state proxy."
        raise NotImplementedError(msg)


# Generated StateProxy subclasses, by proxy kind then wrapped state class.
# Strong refs, like `_DATACLASS_PROXY_CLASSES`: app state classes live for the
# process. Keying by kind (`StateProxy` / `ReadOnlyStateProxy`) rather than the
# constructor's class avoids subclassing a previously generated class.
_STATE_PROXY_CLASSES: dict[type[StateProxy], dict[type, type[StateProxy]]] = {}


def _state_proxy_kind(cls: type[StateProxy]) -> type[StateProxy]:
    """The named proxy category of a (possibly generated) StateProxy subclass.

    Args:
        cls: The class used to construct the proxy.

    Returns:
        ``ReadOnlyStateProxy`` or ``StateProxy``, never a generated subclass.
    """
    if issubclass(cls, ReadOnlyStateProxy):
        return ReadOnlyStateProxy
    return StateProxy


def _state_proxy_class(kind: type[StateProxy], wrapped_cls: type) -> type[StateProxy]:
    """Get the generated proxy class for a proxy kind and wrapped state class.

    Args:
        kind: ``StateProxy`` or ``ReadOnlyStateProxy``.
        wrapped_cls: The class of the state instance being wrapped.

    Returns:
        The specialized proxy class that forwards class attributes to
        ``wrapped_cls``.
    """
    try:
        return _STATE_PROXY_CLASSES[kind][wrapped_cls]
    except KeyError:
        proxy_cls = cast(
            "type[StateProxy]",
            _StateProxyMeta(
                wrapped_cls.__name__ + kind.__name__,
                (kind,),
                {"_wrapped_state_cls": wrapped_cls},
            ),
        )
        _STATE_PROXY_CLASSES.setdefault(kind, {})[wrapped_cls] = proxy_cls
        return proxy_cls


def _new_state_proxy(
    cls: type[StateProxy],
    state_instance: BaseState,
    event: Event | None = None,
    parent_state_proxy: StateProxy | None = None,
) -> StateProxy:
    """Allocate a specialized proxy, initializing when Python would skip ``__init__``.

    ``type(self)(other_state, ...)`` returns a sibling generated class, so
    Python does not call ``__init__``. This initializes that instance once.
    When the allocated class is ``cls`` or a subclass of ``cls``, Python
    calls ``__init__`` and this does not.

    Args:
        cls: The class used to construct the proxy.
        state_instance: The state instance to proxy.
        event: The event associated with the state modification context.
        parent_state_proxy: The parent state proxy, for linked mutability.

    Returns:
        The specialized proxy instance.
    """
    proxy_cls = _state_proxy_class(_state_proxy_kind(cls), type(state_instance))
    instance = _PROXY_NEW(proxy_cls)
    if not isinstance(instance, cls):
        proxy_cls.__init__(instance, state_instance, event, parent_state_proxy)
    return instance


def __getattr__(name: str) -> Any:
    """Resolve the legacy mutable-types tuple only when explicitly requested.

    Args:
        name: The module attribute to resolve.

    Returns:
        The mutable builtin and model base types.

    Raises:
        AttributeError: If the requested attribute is unknown.
    """
    if name == "MUTABLE_TYPES":
        return _MUTABLE_BUILTIN_TYPES + tuple(
            getattr(import_module(module_name), base_name)
            for module_name, base_name in _MUTABLE_MODEL_BASES
            if find_spec(module_name.partition(".")[0])
        )
    msg = f"module {__name__!r} has no attribute {name!r}"
    raise AttributeError(msg)


# The classes generated for dataclass types, by base proxy class, then dataclass.
# Plain dicts rather than `functools.cache`: no key tuple is built per lookup, and
# pyright cannot prove a proxy class `Hashable` against an untyped wrapt.
_DATACLASS_PROXY_CLASSES: dict[type[MutableProxy], dict[type, type[MutableProxy]]] = {}


def _proxy_class(base: type[MutableProxy], wrapped_cls: type) -> type[MutableProxy]:
    """Get the class to proxy the instances of a type through.

    A dataclass is proxied through a class generated for its type, carrying the
    dataclass metadata. Any other type is proxied through the base class itself,
    without caching it: a cache would keep every proxied type alive, like a model
    class generated at runtime.

    Args:
        base: The proxy class the generated classes derive from.
        wrapped_cls: The type of the object to proxy.

    Returns:
        The class to instantiate for an instance of the wrapped type.
    """
    # What `dataclasses.is_dataclass` checks on a class, without the call.
    if not hasattr(wrapped_cls, "__dataclass_fields__"):
        return base
    try:
        return _DATACLASS_PROXY_CLASSES[base][wrapped_cls]
    except KeyError:
        proxy_cls = _dataclass_proxy_class(base, wrapped_cls)
        _DATACLASS_PROXY_CLASSES.setdefault(base, {})[wrapped_cls] = proxy_cls
        return proxy_cls


def _dataclass_proxy_class(
    base: type[MutableProxy], wrapped_cls: type
) -> type[MutableProxy]:
    """Generate the class to proxy the instances of a dataclass type through.

    Args:
        base: The proxy class the generated class derives from.
        wrapped_cls: The dataclass type.

    Returns:
        The proxy class carrying the dataclass metadata of the type.
    """
    return type(
        wrapped_cls.__name__ + base.__name__,
        (base,),
        {**_dataclass_proxy_namespace(wrapped_cls), "_self_is_dataclass": True},
    )


def _new_proxy(
    proxy_cls: type[MutableProxy],
    wrapped: Any,
    state: BaseState,
    field_name: str,
    path: tuple[_AccessSpec, ...] | None,
) -> MutableProxy:
    """Create a proxy of a known class without the type-call dispatch.

    Does what `proxy_cls(wrapped, state, field_name, path)` does, minus the class
    lookup in `MutableProxy.__new__` and the slot dispatch to `__new__` and
    `__init__`: a proxy is built per element read through another one.

    Args:
        proxy_cls: The class to instantiate, from `_proxy_class`.
        wrapped: The object to proxy.
        state: The state to mark dirty when the object is changed.
        field_name: The name of the field on the state associated with the
            wrapped object.
        path: Access path from the state field to the wrapped object.

    Returns:
        The proxy instance.
    """
    proxy = _PROXY_NEW(proxy_cls)
    proxy_cls.__init__(proxy, wrapped, state, field_name, path)
    return proxy


def _proxied_items(
    proxy: MutableProxy, pairs: Iterable[tuple[_KT, _VT]], with_keys: bool
) -> Iterator[tuple[_KT, _VT] | _VT]:
    """Read the values of a proxied dict's items back through the proxy.

    Args:
        proxy: The proxy of the dict.
        pairs: The key-value pairs of the wrapped dict, in the order to yield.
        with_keys: Whether to yield each key with its value, or the value alone.

    Yields:
        Each value, wrapped under its key if mutable, with its key if requested.
    """
    path = proxy._self_path
    for key, value in pairs:
        value_type = type(value)
        if value_type not in _SCALAR_TYPES and (
            issubclass(value_type, MutableProxy) or is_mutable_type(value_type)
        ):
            value = proxy._wrap_mutable(value, (*path, ("item", key)))
        yield (key, value) if with_keys else value


class _ProxyDictView(MappingView, Generic[_KT, _VT]):
    """A view of a proxied dict that reads each value back through the proxy.

    `dict.values` and `dict.items` hand out the nested values unwrapped, so a
    mutation made through a native view escapes dirty tracking. Reading each
    value through the proxy wraps it under its key, as the `Mapping` mixins do
    for a pure-Python mapping whose methods are rebound to the proxy.
    """

    __slots__ = ()

    _mapping: MutableProxy
    # Whether each element pairs the key with its value, as an items view does.
    _with_keys: ClassVar[bool] = False

    @property
    def mapping(self) -> MappingProxyType[_KT, _VT]:
        """The proxied dict, read-only, like the native view's `mapping`.

        Returns:
            A mapping proxy over the dict's proxy, so the nested values it
            hands out keep tracking mutations.
        """
        return MappingProxyType(cast("Mapping[_KT, _VT]", self._mapping))

    def __repr__(self) -> str:
        """Represent the view as the native view of the wrapped dict does.

        Returns:
            The native view's representation.
        """
        wrapped = self._mapping.__wrapped__
        return repr(wrapped.items() if self._with_keys else wrapped.values())

    @overload
    def __iter__(self: _ProxyItemsView[_KT, _VT]) -> Iterator[tuple[_KT, _VT]]: ...
    @overload
    def __iter__(self: _ProxyValuesView[_KT, _VT]) -> Iterator[_VT]: ...
    def __iter__(self) -> Iterator[tuple[_KT, _VT] | _VT]:
        """Iterate the view in key order.

        Returns:
            An iterator over the elements, each value read through the proxy.
        """
        return _proxied_items(
            self._mapping, self._mapping.__wrapped__.items(), self._with_keys
        )

    @overload
    def __reversed__(
        self: _ProxyItemsView[_KT, _VT],
    ) -> Iterator[tuple[_KT, _VT]]: ...
    @overload
    def __reversed__(self: _ProxyValuesView[_KT, _VT]) -> Iterator[_VT]: ...
    def __reversed__(self) -> Iterator[tuple[_KT, _VT] | _VT]:
        """Iterate the view in reverse key order, like a native dict view.

        Returns:
            An iterator over the elements, each value read through the proxy.
        """
        return _proxied_items(
            self._mapping, reversed(self._mapping.__wrapped__.items()), self._with_keys
        )


class _ProxyValuesView(_ProxyDictView[_KT, _VT], ValuesView[_VT]):
    """The values of a proxied dict."""

    __slots__ = ()


class _ProxyItemsView(_ProxyDictView[_KT, _VT], ItemsView[_KT, _VT]):
    """The items of a proxied dict."""

    __slots__ = ()

    _with_keys = True


_DICT_VIEWS = {"items": _ProxyItemsView, "values": _ProxyValuesView}


def _inplace_operator(name: str) -> Callable[[MutableProxy, Any], Any]:
    """Build an in-place operator method that marks the proxied state dirty.

    CPython looks up in-place operators on the type, so they bypass the
    `__getattr__` that wraps named mutating methods.

    Args:
        name: The in-place operator dunder, like `__iadd__`.

    Returns:
        A method that applies the operator to the wrapped object, marks the
        state dirty and returns the proxy.
    """
    operator = getattr(wrapt.ObjectProxy, name)

    def inplace(self: MutableProxy, other: Any) -> Any:
        return self._mark_dirty(operator, args=(self, other))

    inplace.__name__ = inplace.__qualname__ = name
    return inplace


class MutableProxy(wrapt.ObjectProxy):
    """A proxy for a mutable object that tracks changes."""

    # Hint for finding the base class of the proxy.
    __base_proxy__ = "MutableProxy"

    # Methods on wrapped objects which should mark the state as dirty.
    __mark_dirty_attrs__ = {
        "add",
        "append",
        "clear",
        "difference_update",
        "discard",
        "extend",
        "insert",
        "intersection_update",
        "pop",
        "popitem",
        "remove",
        "reverse",
        "setdefault",
        "sort",
        "symmetric_difference_update",
        "update",
    }

    # Methods on wrapped objects might return mutable objects that should be tracked.
    __wrap_mutable_attrs__ = {
        "get",
        "setdefault",
    }

    _self_path: tuple[_AccessSpec, ...] = ()
    # Whether the class was generated for a wrapped dataclass type.
    _self_is_dataclass: bool = False
    # The state (or StateProxy) whose async context this proxy has entered.
    _self_actx_state: BaseState | None = None

    def __new__(
        cls,
        wrapped: Any,
        state: BaseState,
        field_name: str,
        path: tuple[_AccessSpec, ...] | None = None,
    ) -> Self:
        """Create a proxy instance for a mutable object that tracks changes.

        Args:
            wrapped: The object to proxy.
            state: The state to mark dirty when the object is changed.
            field_name: The name of the field on the state associated with the
                wrapped object.
            path: Access path from the state field to this wrapped object.

        Returns:
            The proxy instance.
        """
        return _PROXY_NEW(_proxy_class(cls, type(wrapped)))

    def __init__(
        self,
        wrapped: Any,
        state: BaseState,
        field_name: str,
        path: tuple[_AccessSpec, ...] | None = None,
    ):
        """Create a proxy for a mutable object that tracks changes.

        Args:
            wrapped: The object to proxy.
            state: The state to mark dirty when the object is changed.
            field_name: The name of the field on the state associated with the
                wrapped object.
            path: Access path from the state field to this wrapped object.
        """
        _PROXY_INIT(self, wrapped)
        _PROXY_SETATTR(self, "_self_state", state)
        _PROXY_SETATTR(self, "_self_field_name", field_name)
        if path is not None:
            _PROXY_SETATTR(self, "_self_path", path)

    def __repr__(self) -> str:
        """Get the representation of the wrapped object.

        Returns:
            The representation of the wrapped object.
        """
        return f"{type(self).__name__}({self.__wrapped__})"

    async def __aenter__(self) -> Self:
        """Enter the async context manager protocol through the bound state.

        Returns:
            This proxy refreshed from the current state field.

        Raises:
            RuntimeError: If this proxy is already in an async context or cannot
                be refreshed from its bound state field.
            ImmutableStateError: If this proxy is bound to a read-only state proxy.
        """
        if self._self_actx_state is not None:
            msg = (
                "Mutable proxy is already in an async context. Do not reuse the "
                "same proxy in overlapping `async with proxy` blocks."
            )
            raise RuntimeError(msg)
        if _UNREFRESHABLE_ACCESS_SPEC in self._self_path:
            self._raise_refresh_error()
        context_state = self._self_state
        if isinstance(context_state, ReadOnlyStateProxy):
            # Entering the owning StateProxy would set it mutable, silently
            # bypassing the read-only guarantee of `get_state()` wrappers.
            msg = "This is a read-only state proxy."
            raise ImmutableStateError(msg)
        self._self_actx_state = context_state
        aenter_ok = False
        try:
            state = await context_state.__aenter__()
            aenter_ok = True
            try:
                refreshed_value = getattr(state, self._self_field_name)
                for access_spec in self._self_path:
                    match access_spec:
                        case ("attr", access_key):
                            refreshed_value = getattr(refreshed_value, access_key)
                        case ("item", access_key):
                            refreshed_value = refreshed_value[access_key]
                        case _:
                            self._raise_refresh_error()
            except (LookupError, AttributeError, TypeError):
                # The container changed shape since this proxy was captured.
                self._raise_refresh_error()
            if (
                isinstance(refreshed_value, MutableProxy)
                and self._self_field_name == refreshed_value._self_field_name
                # The proxy class is specialized per dataclass type (see
                # _proxy_class), so a refresh must not change the wrapped
                # dataclass type out from under it.
                and (
                    not dataclasses.is_dataclass(self.__wrapped__)
                    or type(self.__wrapped__) is type(refreshed_value.__wrapped__)
                )
            ):
                super().__setattr__("__wrapped__", refreshed_value.__wrapped__)
                self._self_state = refreshed_value._self_state
                self._self_path = refreshed_value._self_path
            else:
                self._raise_refresh_error()
        except BaseException:
            try:
                if aenter_ok:
                    await context_state.__aexit__(*sys.exc_info())
            finally:
                self._self_actx_state = None
            raise
        return self

    def _raise_refresh_error(self) -> NoReturn:
        """Raise when this proxy cannot be refreshed from its state field."""
        msg = (
            "Unable to refresh mutable proxy from state field "
            f"`{self._self_field_name}`."
        )
        raise RuntimeError(msg)

    async def __aexit__(self, *exc_info: Any) -> None:
        """Exit the async context manager protocol through the bound state.

        Args:
            exc_info: The exception info tuple.
        """
        context_state = self._self_actx_state
        if context_state is None:
            return
        try:
            await context_state.__aexit__(*exc_info)
        finally:
            self._self_actx_state = None

    def _dirty_state(self) -> BaseState:
        """Get the state whose field changes along with the wrapped object.

        Returns:
            The state instance holding the field.
        """
        return self._self_state

    def _mark_dirty(
        self,
        wrapped: Callable | None = None,
        instance: BaseState | None = None,
        args: tuple = (),
        kwargs: dict | None = None,
    ) -> Any:
        """Mark the field dirty, then call a wrapped function.

        Intended for use with `FunctionWrapper` from the `wrapt` library.

        Args:
            wrapped: The wrapped function.
            instance: The instance of the wrapped function.
            args: The args for the wrapped function.
            kwargs: The kwargs for the wrapped function.

        Returns:
            The result of the wrapped function.
        """
        state = self._dirty_state()
        type(state).__fields__[self._self_field_name]._mark_dirty(state)
        state._note_in_place_change()
        if wrapped is not None:
            return wrapped(*args, **(kwargs or {}))
        return None

    @staticmethod
    def _is_called_from_dataclasses_internal() -> bool:
        """Check if the method calling this is called from dataclasses helper.

        Returns:
            Whether the caller of the calling method is dataclasses internal code.
        """
        # `dataclasses.asdict`, `astuple` and `replace` read every field with a
        # `getattr` in their own frame. `sys._getframe` builds the one frame
        # object needed, where chaining `f_back` builds each frame in between.
        try:
            return sys._getframe(2).f_code.co_filename == _DATACLASSES_FILE
        except ValueError:
            return False

    def _wrap_recursive(
        self, value: Any, new_path_segment: _AccessSpec | None = None
    ) -> Any:
        """Wrap a value recursively if it is mutable.

        Args:
            value: The value to wrap.
            new_path_segment: Access path segment from this proxy to the value.

        Returns:
            The wrapped value.
        """
        if isinstance(value, MutableProxy) or is_mutable_type(type(value)):
            path = self._self_path
            if new_path_segment is not None:
                path = (*path, new_path_segment)
            return self._wrap_mutable(value, path)
        return value

    def _wrap_mutable(self, value: Any, path: tuple[_AccessSpec, ...]) -> Any:
        """Wrap a value already known to be mutable (or an existing proxy).

        Args:
            value: The mutable value (or MutableProxy) to wrap.
            path: Full access path from the state field to the value.

        Returns:
            The wrapped value.
        """
        # If we already have a proxy, unwrap and rewrap to make sure the state
        # reference is up to date.
        if isinstance(value, MutableProxy):
            value = value.__wrapped__
        return _new_proxy(
            _proxy_class(globals()[type(self).__base_proxy__], type(value)),
            value,
            self._self_state,
            self._self_field_name,
            path or None,
        )

    def _wrap_recursive_decorator(
        self, wrapped: Callable, instance: BaseState, args: list, kwargs: dict
    ) -> Any:
        """Wrap a function that returns a possibly mutable value.

        Intended for use with `FunctionWrapper` from the `wrapt` library.

        Args:
            wrapped: The wrapped function.
            instance: The instance of the wrapped function.
            args: The args for the wrapped function.
            kwargs: The kwargs for the wrapped function.

        Returns:
            The result of the wrapped function (possibly wrapped in a MutableProxy).
        """
        new_path_segment = None
        method_name = getattr(wrapped, "__name__", None)
        if args:
            key = args[0]
            if method_name == "get":
                new_path_segment = (
                    ("item", key)
                    if key in self.__wrapped__
                    else _UNREFRESHABLE_ACCESS_SPEC
                )
            elif method_name == "setdefault":
                new_path_segment = ("item", key)
        return self._wrap_recursive(wrapped(*args, **kwargs), new_path_segment)

    def __getattr__(self, __name: str) -> Any:
        """Get the attribute on the proxied object and return a proxy if mutable.

        Args:
            __name: The name of the attribute.

        Returns:
            The attribute value.
        """
        value = super().__getattr__(__name)  # pyright: ignore[reportAttributeAccessIssue]
        if type(value) in _SCALAR_TYPES:
            # Skip the checks below entirely on the scalar hot path.
            return value

        if callable(value):
            if (
                (func := getattr(value, "__func__", None)) is not None
                and not inspect.isclass(getattr(value, "__self__", None))
                # skip SQLAlchemy instrumented methods
                and not getattr(value, "_sa_instrumented", False)
            ):
                # Rebind `self` to the proxy on methods to capture nested mutations.
                # Checked before wrapping: attributes of a `FunctionWrapper` are
                # forwarded through a failing lookup that costs far more.
                return functools.partial(func, self)

            if (view_cls := _DICT_VIEWS.get(__name)) is not None and isinstance(
                self.__wrapped__, dict
            ):
                # `dict.values`/`dict.items` hand out the nested values unwrapped:
                # serve views that read each value back through this proxy.
                return functools.partial(view_cls, self)

            if __name in type(self).__mark_dirty_attrs__:
                # Wrap special callables, like "append", which should mark state dirty.
                value = wrapt.FunctionWrapper(value, self._mark_dirty)

            if __name in type(self).__wrap_mutable_attrs__:
                # Wrap special methods that may return mutable objects tied to the state.
                value = wrapt.FunctionWrapper(
                    value,
                    self._wrap_recursive_decorator,  # pyright: ignore[reportArgumentType]
                )

        if is_mutable_type(type(value)) and __name not in (
            "__wrapped__",
            "_self_state",
            "_self_path",
            "_self_actx_state",
            "__dict__",
        ):
            if type(self)._self_is_dataclass and (
                self._is_called_from_dataclasses_internal()
            ):
                # `dataclasses.asdict`/`astuple`/`replace` read the fields through
                # the proxy, and need the unwrapped values.
                return value
            # Recursively wrap mutable attribute values retrieved through this proxy.
            return self._wrap_mutable(value, (*self._self_path, ("attr", __name)))

        return value

    def __getitem__(self, key: Any) -> Any:
        """Get the item on the proxied object and return a proxy if mutable.

        Args:
            key: The key of the item.

        Returns:
            The item value.
        """
        wrapped = self.__wrapped__
        value = wrapped[key]
        if type(value) in _SCALAR_TYPES or (
            not isinstance(value, MutableProxy) and not is_mutable_type(type(value))
        ):
            # Skip the wrapping machinery entirely on the non-mutable hot path.
            return value
        if isinstance(wrapped, list):
            # List positions are not stable across concurrent mutations, so
            # list-derived proxies cannot refresh in an async context.
            if not isinstance(key, slice):
                return self._wrap_mutable(
                    value, (*self._self_path, _UNREFRESHABLE_ACCESS_SPEC)
                )
            # Slice items are not individually pre-checked for mutability.
            return [
                self._wrap_recursive(item, _UNREFRESHABLE_ACCESS_SPEC) for item in value
            ]
        # Recursively wrap mutable items retrieved through this proxy.
        return self._wrap_mutable(value, (*self._self_path, ("item", key)))

    def __iter__(self) -> Any:
        """Iterate over the proxied object and return a proxy if mutable.

        Yields:
            Each item value (possibly wrapped in MutableProxy).
        """
        base = globals()[type(self).__base_proxy__]
        state = self._self_state
        field_name = self._self_field_name
        mutable_check = is_mutable_type
        # All iterated elements share one child path; build it once, not per element.
        child_path = (*self._self_path, _UNREFRESHABLE_ACCESS_SPEC)
        item_type = None
        item_proxy_cls = base
        for value in iter(self.__wrapped__):
            value_type = type(value)
            if value_type in _SCALAR_TYPES:
                yield value
                continue
            if isinstance(value, MutableProxy):
                # Unwrap and rewrap to make sure the state reference is up to date.
                value = value.__wrapped__
                value_type = type(value)
            elif not mutable_check(value_type):
                yield value
                continue
            if value_type is not item_type:
                # A list is mostly homogeneous: resolve the class once per type run.
                item_type = value_type
                item_proxy_cls = _proxy_class(base, value_type)
            # Iterated values have no stable key to refresh through, so their
            # proxies cannot be used as async context managers.
            yield _new_proxy(item_proxy_cls, value, state, field_name, child_path)

    def __delattr__(self, name: str):
        """Delete the attribute on the proxied object and mark state dirty.

        Args:
            name: The name of the attribute.
        """
        self._mark_dirty(super().__delattr__, args=(name,))

    def __delitem__(self, key: str):
        """Delete the item on the proxied object and mark state dirty.

        Args:
            key: The key of the item.
        """
        self._mark_dirty(super().__delitem__, args=(key,))  # pyright: ignore[reportAttributeAccessIssue]

    def __setitem__(self, key: str, value: Any):
        """Set the item on the proxied object and mark state dirty.

        Args:
            key: The key of the item.
            value: The value of the item.
        """
        self._mark_dirty(super().__setitem__, args=(key, value))  # pyright: ignore[reportAttributeAccessIssue]

    def __setattr__(self, name: str, value: Any):
        """Set the attribute on the proxied object and mark state dirty.

        If the attribute starts with "_self_", then the state is NOT marked
        dirty as these are internal proxy attributes.

        Args:
            name: The name of the attribute.
            value: The value of the attribute.
        """
        if name.startswith("_self_"):
            # Special case attributes of the proxy itself, not applied to the wrapped object.
            super().__setattr__(name, value)
            return
        self._mark_dirty(super().__setattr__, args=(name, value))

    __iadd__ = _inplace_operator("__iadd__")
    __imul__ = _inplace_operator("__imul__")
    __ior__ = _inplace_operator("__ior__")
    __iand__ = _inplace_operator("__iand__")
    __isub__ = _inplace_operator("__isub__")
    __ixor__ = _inplace_operator("__ixor__")

    def __copy__(self) -> Any:
        """Return a copy of the proxy.

        Returns:
            A copy of the wrapped object, unconnected to the proxy.
        """
        return copy.copy(self.__wrapped__)

    def __deepcopy__(self, memo: dict[int, Any] | None = None) -> Any:
        """Return a deepcopy of the proxy.

        Args:
            memo: The memo dict to use for the deepcopy.

        Returns:
            A deepcopy of the wrapped object, unconnected to the proxy.
        """
        return copy.deepcopy(self.__wrapped__, memo=memo)

    def __reduce_ex__(self, protocol_version: SupportsIndex):
        """Serialize the wrapped object for pickle, stripping off the proxy.

        Returns a function that reconstructs to the wrapped object directly,
        ensuring pickle's memo system correctly tracks object identity.

        Args:
            protocol_version: The protocol version.

        Returns:
            Tuple that reconstructs to the wrapped object.
        """
        return (_unwrap_for_pickle, (self.__wrapped__,))


def _unwrap_for_pickle(obj: T) -> T:
    """Return the object unchanged. Used by MutableProxy.__reduce_ex__."""
    return obj


@serializer
def serialize_mutable_proxy(mp: MutableProxy):
    """Return the wrapped value of a MutableProxy.

    Args:
        mp: The MutableProxy to serialize.

    Returns:
        The serialized wrapped object, or the object itself if it has no serializer.
    """
    obj = mp.__wrapped__
    type_ = type(obj)
    # Resolve the serializer here rather than through `serialize`, which would
    # dispatch on the same type again for every proxied element of a delta.
    serialize_wrapped = get_serializer(type_)
    if serialize_wrapped is None:
        serialize_wrapped = _dataclass_serializer(type_)
        if serialize_wrapped is None:
            return obj
    return serialize_wrapped(obj)


_orig_json_encoder_default = json.JSONEncoder.default


def _json_encoder_default_wrapper(self: json.JSONEncoder, o: Any) -> Any:
    """Wrap JSONEncoder.default to handle MutableProxy objects.

    Args:
        self: the JSONEncoder instance.
        o: the object to serialize.

    Returns:
        A JSON-able object.
    """
    try:
        return o.__wrapped__
    except AttributeError:
        pass
    return _orig_json_encoder_default(self, o)


json.JSONEncoder.default = _json_encoder_default_wrapper


class ImmutableMutableProxy(MutableProxy):
    """A proxy for a mutable object that tracks changes.

    This wrapper comes from StateProxy, and will raise an exception if an attempt is made
    to modify the wrapped object when the StateProxy is immutable.
    """

    # Ensure that recursively wrapped proxies use ImmutableMutableProxy as base.
    __base_proxy__ = "ImmutableMutableProxy"

    def _dirty_state(self) -> BaseState:
        """Get the state holding the field, if the StateProxy is mutable.

        Returns:
            The state instance behind the StateProxy.

        Raises:
            ImmutableStateError: if the StateProxy is not mutable.
        """
        state = cast("StateProxy", self._self_state)
        if not state._is_mutable():
            msg = (
                "Background task StateProxy is immutable outside of a context "
                "manager. Use `async with self` to modify state."
            )
            raise ImmutableStateError(msg)
        return state.__wrapped__


Field._proxy = MutableProxy
EventHandler._state_proxy = StateProxy
