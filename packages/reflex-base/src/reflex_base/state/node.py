"""A node of a state tree: its place in the tree, dirty tracking, locking and pickling."""

from __future__ import annotations

import asyncio
import builtins
import contextlib
import functools
import logging
import pickle
from collections.abc import Callable, Iterable, Sequence
from hashlib import md5
from typing import TYPE_CHECKING, Any, BinaryIO, ClassVar, Self, TypeVar

from reflex_base import constants
from reflex_base.environment import PerformanceMode, environment
from reflex_base.event.context import EventContext
from reflex_base.registry import RegistrationContext
from reflex_base.state.delta import Delta, build_delta, clean_state, resolve_delta
from reflex_base.state.proxy import (
    MutableProxy,
    _find_tree_lock,
    _tree_lock_of,
    _TreeLock,
)
from reflex_base.state.token import BaseStateToken
from reflex_base.utils.exceptions import (
    ImmutableStateError,
    SetUndefinedStateVarError,
    StateSchemaMismatchError,
    StateSerializationError,
    StateTooLargeError,
)
from reflex_base.utils.format import to_snake_case
from reflex_base.vars.base import (
    ComputedVar,
    EvenMoreBasicBaseState,
    Var,
    _is_tree_state,
    _private_prefixes,
    _slot_names,
    field,
)

if TYPE_CHECKING:
    from reflex.state import BaseState

T_STATE = TypeVar("T_STATE", bound="BaseState")

logger = logging.getLogger(__name__)

# Errors caught during pickling of state
HANDLED_PICKLE_ERRORS = (
    pickle.PicklingError,
    AttributeError,
    IndexError,
    TypeError,
    ValueError,
)

# If the state is this large, it's considered a performance issue.
TOO_LARGE_SERIALIZED_STATE = environment.REFLEX_STATE_SIZE_LIMIT.get() * 1024
# Only warn about each state class size once.
_WARNED_ABOUT_STATE_SIZE: set[str] = set()


def _is_picklable(obj: Any, dumps: Callable[[object], bytes]) -> bool:
    try:
        dumps(obj)
    except Exception:
        return False
    else:
        return True


def debug_failed_pickles(obj: object, dumps: Callable[[object], bytes]):
    """Recursively check the picklability of an object and its contents.

    Args:
        obj: The object to check.
        dumps: The pickle dump function to use.

    Raises:
        HANDLED_PICKLE_ERRORS: If the object or any of its contents are not picklable.
    """
    if _is_picklable(obj, dumps):
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            try:
                debug_failed_pickles(v, dumps)
            except HANDLED_PICKLE_ERRORS as e:
                e.add_note(f"While pickling dict value for key {k!r}")
                raise
            try:
                debug_failed_pickles(k, dumps)
            except HANDLED_PICKLE_ERRORS as e:
                e.add_note(f"While pickling dict key {k!r}")
                raise
        return
    if isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            try:
                debug_failed_pickles(v, dumps)
            except HANDLED_PICKLE_ERRORS as e:
                e.add_note(f"While pickling index {i} of {type(obj).__name__}")
                raise
        return
    picklable_thing = obj.__getstate__()
    if picklable_thing is not None:
        debug_failed_pickles(picklable_thing, dumps)
    else:
        try:
            dumps(obj)
        except HANDLED_PICKLE_ERRORS as e:
            e.add_note(f"While pickling object of type {type(obj).__name__}")
            raise


RETURN = TypeVar("RETURN")


def _cache_per_class(
    fn: Callable[[type[StateNode]], RETURN],
) -> Callable[[type[StateNode]], RETURN]:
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
    def wrapped(cls: type[StateNode]) -> RETURN:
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


@_cache_per_class
def _plain_private_prefixes(cls: type[StateNode]) -> tuple[str, ...]:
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


def _is_plain_private_name(cls: type[StateNode], name: str) -> bool:
    """Whether assigning a name sets a plain private attribute rather than a var.

    Args:
        cls: The state class.
        name: The attribute name.

    Returns:
        True for dunders and names mangled by the class, a base or a mixin.
    """
    # Every dunder or mangled name contains a double underscore.
    return "__" in name and name.startswith(_plain_private_prefixes(cls))


def _entering_context(root: StateNode) -> EventContext | None:
    """Get the event context a state tree is entered under.

    Args:
        root: The root state of the tree.

    Returns:
        The running event context if it is for the client of the tree, else
        the context the tree was loaded in: a state of another client, or kept
        past its event (like by a callback), enters under that one. None for a
        tree that no event context manages.
    """
    if (bound := root._event_context) is None:
        return None
    current = EventContext._context_var.get(None)
    return current if current is not None and current.token == bound.token else bound


@functools.cache
def _all_slot_names(cls: type) -> tuple[str, ...]:
    """Get the slot names a class and its bases declare.

    Args:
        cls: The class.

    Returns:
        The slot names, from the class down to its last base.
    """
    return tuple(name for klass in cls.__mro__ for name in _slot_names(vars(klass)))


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
            _all_slot_names(cls),
            (name for name, f in cls.__fields__.items() if f._owner is not cls),
        )
    )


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


def _legacy_state_schema(state_cls: type[StateNode]) -> str:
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


# Key of the names a state added with `add_var` over a var it inherited, in
# its `_reflex_internal_class_cache`.
_REDECLARED_VARS = "redeclared_vars"


def _redeclared_vars(state_cls: type[StateNode]) -> frozenset[str]:
    """Get the names a state added with ``add_var`` over a var it inherited.

    Args:
        state_cls: The state class.

    Returns:
        The var names.
    """
    return state_cls._reflex_internal_class_cache.get(_REDECLARED_VARS, frozenset())


def _add_redeclared_var(state_cls: type[StateNode], name: str) -> None:
    """Record that a state added a var with ``add_var`` over a var it inherited.

    Args:
        state_cls: The state class.
        name: The var name.
    """
    state_cls._reflex_internal_class_cache[_REDECLARED_VARS] = _redeclared_vars(
        state_cls
    ) | {name}


def _redeclared_schema(state_cls: type[StateNode]) -> list[tuple[str, str]]:
    """Get the vars a state and its ancestors added with ``add_var`` over an inherited var.

    A computed var cached before such a var was added read the inherited one,
    directly or through a computed var of an ancestor, also where the state
    declares a var of that name itself.

    Args:
        state_cls: The state class.

    Returns:
        The sorted full state names and var names.
    """
    redeclared: list[tuple[str, str]] = []
    state: type[StateNode] | None = state_cls
    while state is not None:
        redeclared.extend(
            (state.get_full_name(), name) for name in _redeclared_vars(state)
        )
        state = state.get_parent_state()
    return sorted(redeclared)


def _schema_extensions(state_cls: type[StateNode]) -> builtins.dict[str, Any]:
    """Get the parts of a state's schema beyond its own vars, where it has any.

    A state without them keeps the schema of earlier versions, so its stored
    states are still restored.

    Args:
        state_cls: The state class.

    Returns:
        The parts by name.
    """
    extensions: builtins.dict[str, Any] = {}
    if redeclared := _redeclared_schema(state_cls):
        extensions["redeclared"] = redeclared
    return extensions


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


class StateNode(EvenMoreBasicBaseState):
    """A node of a state tree: dirty tracking, deltas, locking and pickling of its fields.

    Linked to its parent and substates, as in every ``rx.State`` tree; a plain
    ``EvenMoreBasicBaseState`` class holds fields with no tree around them.

    Subclasses fill in the class-level var bookkeeping below when they are
    created. The nodes of a tree are typed as the reflex ``BaseState``, the
    root of every state tree.
    """

    # A map from the var name to the var.
    vars: ClassVar[builtins.dict[str, Var]] = {}

    # The base vars of the class.
    base_vars: ClassVar[builtins.dict[str, Var]] = {}

    # The computed vars of the class.
    computed_vars: ClassVar[builtins.dict[str, ComputedVar]] = {}

    # Mapping of var name to set of (state_full_name, var_name) that depend on it.
    _var_dependencies: ClassVar[builtins.dict[str, set[tuple[str, str]]]] = {}

    # Set of vars which always need to be recomputed
    _always_dirty_computed_vars: ClassVar[set[str]] = set()

    # Set of substates which always need to be recomputed
    _always_dirty_substates: ClassVar[set[str]] = set()

    # The names the dev-mode __setattr__ has found declared, per state class.
    _settable_names: ClassVar[set[str]] = set()

    # Immutable metadata of this class, by the name of the method computing it.
    _reflex_internal_class_cache: ClassVar[builtins.dict[str, Any]] = {}

    # Vars on this class sent to the client, and computed vars that expire on
    # an interval; recomputed with the dependency dicts, i.e. at class creation
    # and after any var is added.
    _frontend_var_names: ClassVar[frozenset[str]] = frozenset()
    _interval_computed_var_names: ClassVar[frozenset[str]] = frozenset()

    # Instance bookkeeping, kept out of `__dict__`: never a field, never pickled.
    __slots__ = (
        "_mutations",
        "_tree_lock",
        "_was_persisted",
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
        # Whether this instance was loaded from storage or saved to disk.
        _was_persisted: bool = field(default=False, is_var=False)
        # Whether the state was modified since it was last persisted.
        _was_touched: bool = field(default=False, is_var=False)
        # The lock of the tree the state is in, once it was looked up; the
        # root's is the one its tree shares.
        _tree_lock: _TreeLock | None = field(default=None, is_var=False)

    def __init__(self, parent_state: BaseState | None = None, **kwargs):
        """Initialize the state.

        Args:
            parent_state: The parent state.
            **kwargs: The initial values of fields.
        """
        self._init_bookkeeping(parent_state)
        # Field values are set on first access; only the given ones are stored now.
        super().__init__(**kwargs)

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
        setattr_(self, "_was_persisted", False)
        setattr_(self, "_was_touched", False)
        setattr_(self, "_mutations", 0)

    @property
    def _event_context(self) -> EventContext | None:
        """The event context that last held the lock on this root state's tree.

        Returns:
            The event context, or None for a tree that no event context
            manages, which is always writable.
        """
        lock = getattr(self, "_tree_lock", None)
        return None if lock is None else lock.bound

    @_event_context.setter
    def _event_context(self, ctx: EventContext | None) -> None:
        _tree_lock_of(self).bound = ctx

    def __init_subclass__(cls, **kwargs):
        """Give the new state class its own set of names found settable.

        Args:
            **kwargs: The kwargs to pass to the parent class.
        """
        super().__init_subclass__(**kwargs)
        cls._settable_names = set()
        cls._reflex_internal_class_cache = {}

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

    @classmethod
    @_cache_per_class
    def get_parent_state(cls) -> type[BaseState] | None:
        """Get the parent state.

        Returns:
            The parent state.

        Raises:
            ValueError: If more than one parent state is found.
        """
        parent_states = [base for base in cls.__bases__ if _is_tree_state(base)]
        if len(parent_states) >= 2:
            msg = f"Only one parent state of is allowed. Found {parent_states} parents of {cls}."
            raise ValueError(msg)
        # The first non-mixin state in the mro is our parent.
        return next(
            (base for base in cls.__mro__[1:] if _is_tree_state(base)),
            None,
        )

    @classmethod
    @_cache_per_class
    def get_root_state(cls) -> type[BaseState]:
        """Get the root state.

        Returns:
            The root state.
        """
        parent_state = cls.get_parent_state()
        return cls if parent_state is None else parent_state.get_root_state()  # pyright: ignore[reportReturnType]

    @classmethod
    def get_substates(cls) -> set[type[BaseState]]:
        """Get the substates of the state.

        Returns:
            The substates of the state.
        """
        return RegistrationContext.get().get_substates(cls)

    @classmethod
    @_cache_per_class
    def get_name(cls) -> str:
        """Get the name of the state.

        Returns:
            The name of the state.
        """
        module = cls.__module__.replace(".", "___")
        return to_snake_case(f"{module}___{cls.__name__}")

    @classmethod
    @_cache_per_class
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
    @functools.lru_cache
    def get_class_substate(cls, path: Sequence[str] | str) -> type[BaseState]:
        """Get the class substate.

        Args:
            path: The path to the substate.

        Returns:
            The class substate.

        Raises:
            ValueError: If the substate is not found.
        """
        if isinstance(path, str):
            path = tuple(path.split("."))

        if len(path) == 0:
            return cls  # pyright: ignore[reportReturnType]
        if path[0] == cls.get_name():
            if len(path) == 1:
                return cls  # pyright: ignore[reportReturnType]
            path = path[1:]
        for substate in cls.get_substates():
            if path[0] == substate.get_name():
                return substate.get_class_substate(path[1:])
        msg = f"Invalid path: {path}"
        raise ValueError(msg)

    def get_substate(self, path: Sequence[str]) -> BaseState:
        """Get the substate.

        Args:
            path: The path to the substate.

        Returns:
            The substate.

        Raises:
            ValueError: If the substate is not found.
        """
        state = self
        index = 0
        while index < len(path):
            if path[index] == state.get_name():
                index += 1
                if index == len(path):
                    return state  # pyright: ignore[reportReturnType]
            if path[index] not in state.substates:
                msg = f"Invalid path: {path[index:]}"
                raise ValueError(msg)
            state = state.substates[path[index]]
            index += 1
        return state  # pyright: ignore[reportReturnType]

    def _get_root_state(self) -> BaseState:
        """Get the root state of the state tree.

        Returns:
            The root state of the state tree.
        """
        parent_state = self
        while parent_state.parent_state is not None:
            parent_state = parent_state.parent_state
        return parent_state  # pyright: ignore[reportReturnType]

    async def get_state(self, state_cls: type[T_STATE]) -> T_STATE:
        """Get the instance of a state class in this state's tree.

        Args:
            state_cls: The class of the state.

        Returns:
            The instance of state_cls in the tree.
        """
        return self._get_root_state().get_substate(state_cls.get_full_name().split("."))  # pyright: ignore[reportReturnType]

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
            if (field := type(self).__fields__.get(key)) is not None:
                return field._get_raw(self)
            if isinstance(val := getattr(self, key), MutableProxy):
                return val.__wrapped__
            return val

        msg = f"Invalid key type: {type(key)}. Expected str."
        raise TypeError(msg)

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
        pending: list[tuple[StateNode, str]] = [
            (self, name)
            for name in (self.dirty_vars if var_names is None else var_names)
            if name in dependencies
        ]
        if not pending:
            return
        seen: set[tuple[str, str]] = set()
        while pending:
            state, name = pending.pop()
            for dependent in state._var_dependencies[name]:
                if dependent in seen:
                    continue
                seen.add(dependent)
                state_name, cvar_name = dependent
                if state_name == state.get_full_name():
                    target = state
                else:
                    target = state._get_root_state().get_substate(state_name.split("."))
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
        return {
            cvar
            for cvar in type(self)._interval_computed_var_names
            if computed_vars[cvar].needs_update(instance=self)
        }

    def _note_in_place_change(self) -> None:
        """Count an in-place change to one of this state's mutable values.

        Called through a proxy, so the count lands on the state itself. Kept
        off the plain assignment path, which is only a few hundred
        nanoseconds and detects reassignment by identity instead.
        """
        object.__setattr__(self, "_mutations", self._mutations + 1)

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
        return await resolve_delta(self)

    def _clean(self):
        """Reset the dirty vars of this state and its dirty substates."""
        clean_state(self)

    async def __aenter__(self) -> Self:
        """Hold the lock on the state tree for the running event, making this state writable.

        Unless the running event context holds the lock already, like in a
        regular event handler, this takes it and reloads the tree, putting this
        state in it if it was reloaded since. A state that no event context
        manages is always writable, so entering it does nothing.

        Returns:
            This state.

        Raises:
            ImmutableStateError: If this task entered the state already, taking
                its lock.
        """
        if (ctx := _entering_context(self._get_root_state())) is None:
            return self
        locks = ctx.state_locks
        entered = locks.entered_states
        key = (id(self), asyncio.current_task())
        if (entry := entered.get(key)) is not None:
            # Only a task that took the lock may not nest: one sharing it nests
            # like the task holding it.
            if entry[1] is not None and locks.held[ctx.token][1] is key[1]:
                msg = "The state is already mutable. Do not nest `async with self` blocks."
                raise ImmutableStateError(msg)
            entry[0] += 1
            return self
        twins, lock = await self._enter_tree(
            ctx, activate=ctx is not EventContext._context_var.get(None)
        )
        for kept, live in twins:
            if live is not kept:
                kept._take_place_of(live)
        entered[key] = [1, lock, twins]
        return self

    async def _enter_tree(
        self, ctx: EventContext, activate: bool
    ) -> tuple[list[tuple[StateNode, StateNode]], contextlib.AsyncExitStack | None]:
        """Get the instances in the tree locked for an event context to put this state in.

        Takes the lock and reloads the tree, unless this task holds it already
        or the event shares it, like a regular handler with the tasks it
        starts, which it may be waiting for.

        Args:
            ctx: The event context to lock the tree for.
            activate: Whether to make the context the active one while locked.

        Returns:
            This state and each state fetched from its tree, with their
            instances in the locked tree, and the exit stack releasing the
            lock taken or shared for it (None if this task holds it already).
        """
        locks = ctx.state_locks
        held = locks.held.get(ctx.token)
        if held is not None and held[1] is asyncio.current_task():
            return await self._twins_in(held[0], ctx), None
        from reflex.state import State

        async with contextlib.AsyncExitStack() as stack:
            # Only a task of the event holding the lock shares it.
            if (
                not activate
                and held is not None
                and (sharers := locks.sharers) is not None
            ):
                # The lock is released only once the state is exited.
                exited = asyncio.get_running_loop().create_future()
                sharers[exited] = asyncio.current_task()
                stack.callback(sharers.pop, exited)
                stack.callback(exited.set_result, None)
                live_root = held[0]
            else:
                if activate:
                    stack.callback(EventContext.reset, EventContext.set(ctx))
                live_root = await stack.enter_async_context(
                    ctx.modify_state(BaseStateToken(ident=ctx.token, cls=type(self)))  # pyright: ignore[reportArgumentType]
                )
                if type(live_root) is State and not live_root.router_data:
                    # The tree expired while the lock was released: rehydrate
                    # it, so the client drops stale values. The task's route
                    # may be a page the client left, so the tree stays
                    # routeless and the client's next event loads its page.
                    from reflex_base.event.processor import BaseStateEventProcessor

                    await BaseStateEventProcessor._rehydrate_snapshot(live_root)
            twins = await self._twins_in(live_root, ctx)
            locks.entered = True
            # Entered: the lock is released when the state is exited.
            return twins, stack.pop_all()

    async def _twins_in(
        self, live_root: StateNode, ctx: EventContext
    ) -> list[tuple[StateNode, StateNode]]:
        """Pair this state with its instance in a locked tree.

        The states `get_state` returned outside of the lock are paired too:
        they are writable only in the locked tree. All of them are states of
        this client: `get_state` records only those of a tree locked under its
        token. Which tree instance one is linked to says nothing: tasks of a
        process can share instances, and entering relinks the instances it puts
        into the locked tree.

        Args:
            live_root: The root state of the locked tree.
            ctx: The event context holding the lock.

        Returns:
            Each state with its instance in the locked tree, this one first.

        Raises:
            ImmutableStateError: If this state cannot take the place of its
                instance in the locked tree.
        """
        live = await live_root.get_state(type(self))  # pyright: ignore[reportArgumentType]
        if not self._stands_for(live):
            msg = (
                f"{type(self).__name__} was linked to a shared state after this "
                "task got it. Get it again inside `async with self`."
            )
            raise ImmutableStateError(msg)
        twins: list[tuple[StateNode, StateNode]] = [(self, live)]
        for kept in list(ctx.state_locks.fetched.values()):
            # This state stands for its own class in the locked tree.
            if type(kept) is type(self):
                continue
            live = await live_root.get_state(type(kept))  # pyright: ignore[reportArgumentType]
            # A private copy of a state linked since it was fetched stays out:
            # it must not overwrite the linked state the locked tree holds.
            if kept._stands_for(live):
                twins.append((kept, live))
        return twins

    def _stands_for(self, live: Self) -> bool:
        """Whether this instance can take the place of its state's instance in a locked tree.

        It takes the values of that instance, and its place until the state
        is exited.

        Args:
            live: The instance of this state in the locked tree.

        Returns:
            True: any instance of a state can stand for another.
        """
        return True

    async def __aexit__(self, *exc_info: Any) -> None:
        """Release the lock taken by entering the state, emitting the changes made.

        Args:
            exc_info: The exception info tuple.
        """
        if (ctx := EventContext._context_var.get(None)) is None or (
            entry := ctx.state_locks.entered_states.get(
                key := (id(self), asyncio.current_task())
            )
        ) is None:
            return
        entry[0] -= 1
        if entry[0]:
            return
        del ctx.state_locks.entered_states[key]
        _, lock, twins = entry
        for kept, live in reversed(twins):
            if live is not kept:
                # Hand the place back to the loaded instance, which the state
                # manager saves; the kept state keeps the values it had.
                live._take_place_of(kept)
        if lock is None:
            return
        try:
            # A task sharing the lock exits while others can still write.
            from reflex_base.event.processor.base_state_processor import _resolve_delta

            delta = await _resolve_delta(ctx, twins[0][1]._get_root_state())
            if delta:
                await ctx.emit_delta(delta)
        finally:
            await lock.__aexit__(*exc_info)

    def _take_place_of(self, other: StateNode) -> None:
        """Take the place of another instance of this state in its tree, with its values.

        Makes an instance kept from before the state was reloaded live again.

        Args:
            other: The instance of this state in the tree.
        """
        vars(self).clear()
        vars(self).update(vars(other))
        for name in _all_slot_names(type(self)):
            # A state that never looked its tree's lock up has no `_tree_lock`.
            object.__setattr__(self, name, getattr(other, name, None))
        for substate in self.substates.values():
            substate.parent_state = self  # pyright: ignore[reportAttributeAccessIssue]
        if self.parent_state is not None:
            self.parent_state.substates[self.get_name()] = self  # pyright: ignore[reportArgumentType]
        elif (ctx := self._event_context) is not None:
            # The lock held on the tree covers its new root.
            ctx.state_locks.replace_root(other, self)
        # The instance that left the tree keeps its values, but a write to it
        # would not be saved: its own lock, which nothing owns, refuses it.
        object.__setattr__(other, "_tree_lock", _TreeLock(_find_tree_lock(self).bound))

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

        fields = sorted(_field_tuple(field_name) for field_name in cls.base_vars)
        extensions = _schema_extensions(cls)
        return md5(
            pickle.dumps((fields, extensions) if extensions else fields)
        ).hexdigest()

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
    ) -> Self:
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
        # The previous schema format predates the schema extensions.
        if substate_schema != state._to_schema() and (
            substate_schema != _legacy_state_schema(type(state))
            or _schema_extensions(type(state))
        ):
            raise StateSchemaMismatchError
        state._was_persisted = True
        return state
