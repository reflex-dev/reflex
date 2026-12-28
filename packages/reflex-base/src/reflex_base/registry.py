"""Contextual registry for state classes, event handlers, and the
:class:`NameResolver` strategy that turns them into user-visible names.

The default resolver is a no-op; ``reflex.minify.MinifyNameResolver``
plugs in a :class:`minify.json`-driven implementation. Install a custom
resolver via :meth:`RegistrationContext.set_name_resolver`.
"""

from __future__ import annotations

import dataclasses
import logging
import weakref
from collections.abc import Callable, Iterable
from typing import (
    TYPE_CHECKING,
    Any,
    ClassVar,
    Protocol,
    Self,
    TypeVar,
    runtime_checkable,
)

from reflex_base.context.base import BaseContext
from reflex_base.utils.exceptions import ReflexRuntimeError, StateValueError

if TYPE_CHECKING:
    from collections.abc import Sequence

    from reflex.app import App
    from reflex.state import BaseState
    from reflex_base.components.memo import _MemoBodyAnalysis
    from reflex_base.config import Config
    from reflex_base.event import EventChain, EventHandler
    from reflex_base.state.node import StateNode
    from reflex_base.utils.types import ArgsSpec
    from reflex_base.vars.base import Var

logger = logging.getLogger(__name__)

_T = TypeVar("_T")


def _rekey(
    items: Iterable[_T], key_fn: Callable[[_T], str], kind: str
) -> dict[str, _T]:
    """Build a name-keyed dict, warning on collisions.

    Args:
        items: Source items to re-key.
        key_fn: Computes the new key for each item.
        kind: Human-readable noun for the collision warning (e.g. ``"state class"``).

    Returns:
        A new dict mapping resolved key to item; later items overwrite earlier.
    """
    out: dict[str, _T] = {}
    for item in items:
        key = key_fn(item)
        existing = out.get(key)
        if existing is not None and existing is not item:
            logger.warning(
                f"Two {kind}s resolve to the same full name {key!r}: "
                f"{existing!r} and {item!r}. The first one will be unreachable "
                "in the registry. Check minify.json for duplicate ids."
            )
        out[key] = item
    return out


def _event_handler_key(handler: EventHandler) -> str:
    """Get the full name the registry keys a handler by.

    Bypasses ``format_event_handler``, which counts each name it computes as
    handed out to code: a registry key is not, and must not pass for one.

    Args:
        handler: The event handler.

    Returns:
        The handler's full name under the active resolver.
    """
    from reflex_base.utils.format import _event_handler_full_name

    return _event_handler_full_name(handler)


@runtime_checkable
class NameResolver(Protocol):
    """Resolves user-visible names for state classes, event handlers and vars.

    Return ``None`` to defer to the framework default. See
    :class:`DefaultNameResolver` (no-op) and ``reflex.minify.MinifyNameResolver``.
    """

    def resolve_state_name(self, state_cls: type[BaseState]) -> str | None:
        """Return the resolved name for ``state_cls``, or ``None`` for default."""
        ...

    def resolve_handler_name(
        self, state_cls: type[BaseState], handler_name: str
    ) -> str | None:
        """Return the resolved name for the handler, or ``None`` for default."""
        ...

    def resolve_var_name(self, state_cls: type[BaseState], var_name: str) -> str | None:
        """Return the wire key for a var of ``state_cls``, or ``None`` for default."""
        ...

    def digest(self) -> str:
        """Digest the names this resolver rewrites, ``""`` when it rewrites none."""
        ...


@dataclasses.dataclass(frozen=True, slots=True)
class DefaultNameResolver:
    """No-op resolver — every state and handler keeps its default name."""

    # Equal digests mean equal names; see ``_same_names``.
    _digest_covers_names: ClassVar[bool] = True

    def resolve_state_name(self, state_cls: type[BaseState]) -> str | None:  # noqa: D102
        return None

    def resolve_handler_name(  # noqa: D102
        self,
        state_cls: type[BaseState],
        handler_name: str,
    ) -> str | None:
        return None

    def resolve_var_name(  # noqa: D102
        self,
        state_cls: type[BaseState],
        var_name: str,
    ) -> str | None:
        return None

    def digest(self) -> str:  # noqa: D102
        return ""


# The resolver the names cached on the state classes, which every context
# shares, were last rebuilt under, and the one each class's Vars were. An
# install rebuilds only its own context's classes.
_names_built_under: NameResolver | None = None
_vars_built_under: weakref.WeakKeyDictionary[type[BaseState], NameResolver] = (
    weakref.WeakKeyDictionary()
)


def _same_names(a: NameResolver | None, b: NameResolver) -> bool:
    """Whether two resolvers are known to give every name alike.

    Only a built-in resolver's digest covers every name it gives; a custom one
    may rename while reporting ``""``.

    Args:
        a: A resolver, or ``None`` if unknown.
        b: Another resolver.

    Returns:
        Whether both are built-in and their digests are equal.
    """
    # Read off the class itself: a subclass may rename under the same digest.
    return (
        a is not None
        and type(a).__dict__.get("_digest_covers_names", False)
        and type(b).__dict__.get("_digest_covers_names", False)
        and a.digest() == b.digest()
    )


def scheme_digest() -> str:
    """Digest the wire-name scheme the active resolver produces.

    A frontend bundle and the backend it talks to must agree on what the names
    on the wire mean. Memoized on the resolver instance, so installing another
    resolver produces a fresh digest without coordination.

    Returns:
        A short hex digest, or ``""`` when no name is rewritten.
    """
    ctx = RegistrationContext.try_get()
    return ctx.name_resolver.digest() if ctx is not None else ""


def _default_bundled_libraries() -> list[str]:
    """Return the initial set of bundled libraries for a new context.

    Returns:
        The default list of libraries bundled into every app build.
    """
    from reflex_base import constants

    return [
        "react",
        "@emotion/react",
        f"$/{constants.Dirs.CONTEXTS_PATH}",
        f"$/{constants.Dirs.UTILS}/context-registry",
        f"$/{constants.Dirs.STATE_PATH}",
    ]


@dataclasses.dataclass(frozen=True, kw_only=True, slots=True)
class RegisteredEventHandler:
    """A registered event handler, which includes the handler and its full name."""

    handler: EventHandler
    states: tuple[type[BaseState], ...]


@dataclasses.dataclass(frozen=True, kw_only=True, slots=True, eq=False)
class RegistrationContext(BaseContext):
    """Context for registering event handlers and states."""

    event_handlers: dict[str, RegisteredEventHandler] = dataclasses.field(
        default_factory=dict,
        repr=False,
    )
    base_states: dict[str, type[BaseState]] = dataclasses.field(
        default_factory=dict,
        repr=False,
    )
    base_state_substates: dict[str, set[type[BaseState]]] = dataclasses.field(
        default_factory=dict,
        repr=False,
    )
    # Keyed by the resolver-independent default full name, so never re-keyed.
    _states_by_default_name: dict[str, type[BaseState]] = dataclasses.field(
        default_factory=dict,
        repr=False,
    )
    name_resolver: NameResolver = dataclasses.field(
        default_factory=DefaultNameResolver,
        repr=False,
    )
    _config: Config | None = dataclasses.field(default=None, repr=False)
    decorated_pages: list[tuple[Callable, dict[str, Any]]] = dataclasses.field(
        default_factory=list,
        repr=False,
    )
    bundled_libraries: list[str] = dataclasses.field(
        default_factory=_default_bundled_libraries,
        repr=False,
    )
    _explicit_bundled_libraries: dict[str, None] = dataclasses.field(
        default_factory=dict, repr=False
    )
    _app: App | None = dataclasses.field(default=None, repr=False)
    _memoized_event_triggers: dict[tuple[str, int], tuple[Any, Var]] = (
        dataclasses.field(default_factory=dict, repr=False)
    )
    # (handler id, args_spec id, trigger key) -> the handler, spec and their
    # bound chain. The referents keep the ids valid for the map's lifetime.
    _bound_event_chains: dict[
        tuple[int, int, str | None],
        tuple[EventHandler, ArgsSpec | Sequence[ArgsSpec], EventChain],
    ] = dataclasses.field(default_factory=dict, repr=False)
    _memo_body_analyses: dict[str, _MemoBodyAnalysis] = dataclasses.field(
        default_factory=dict, repr=False
    )

    def _reset_compile_caches(self) -> None:
        """Drop the memo and event caches that only need to outlive one compile."""
        self._memoized_event_triggers.clear()
        self._bound_event_chains.clear()
        self._memo_body_analyses.clear()

    @property
    def app(self) -> App:
        """The App instance associated with this context.

        Returns:
            The App instance.

        Raises:
            ReflexRuntimeError: If no App has been registered with this context.
        """
        if self._app is None:
            msg = "No App is registered with the active RegistrationContext."
            raise ReflexRuntimeError(msg)
        return self._app

    @property
    def config(self) -> Config:
        """The Config associated with this context.

        Returns:
            The Config instance.

        Raises:
            ReflexRuntimeError: If no Config has been loaded for this context.
        """
        if self._config is None:
            msg = "No Config has been loaded for the active RegistrationContext."
            raise ReflexRuntimeError(msg)
        return self._config

    def _set_app(self, app: App) -> None:
        """Associate an App instance with this context.

        Args:
            app: The App instance to register.

        Raises:
            ReflexRuntimeError: If an App is already registered with this context.
        """
        if self._app is not None:
            msg = (
                "A RegistrationContext can only be associated with a single App "
                "instance. To create another App, call `.fork()` on the current "
                "RegistrationContext and set the fork as the current context "
                "before instantiating the new App; forking preserves existing "
                "state and event handler registrations, which a bare "
                "RegistrationContext() would lose."
            )
            raise ReflexRuntimeError(msg)
        object.__setattr__(self, "_app", app)

    def fork(self) -> Self:
        """Create a copy of this context with `_app` and `_config` reset to None.

        Existing registrations (event handlers, base states, decorated pages, etc.)
        are shallow-copied so the fork can evolve independently while preserving
        already-registered classes. The next call to `get_config()` on the fork
        will reload `rxconfig.py` from disk.

        The state classes are shared, and their names are cached on them: a
        fork installing another resolver renames them for every context until
        the original one is installed again (see ``AppHarness.stop``).

        Returns:
            A new RegistrationContext with the same registrations but no app or config.
        """
        return type(self)(
            event_handlers=dict(self.event_handlers),
            base_states=dict(self.base_states),
            base_state_substates={
                k: set(v) for k, v in self.base_state_substates.items()
            },
            _states_by_default_name=dict(self._states_by_default_name),
            decorated_pages=list(self.decorated_pages),
            bundled_libraries=list(self.bundled_libraries),
            name_resolver=self.name_resolver,
            _explicit_bundled_libraries=dict(self._explicit_bundled_libraries),
        )

    def _set_config(self, config: Config) -> None:
        """Set the config for this context.

        Args:
            config: The config to associate with this context.
        """
        object.__setattr__(self, "_config", config)

    @classmethod
    def ensure_context(cls) -> Self:
        """Ensure the context is attached, or create a new instance and attach it.

        Returns:
            The registration context instance.
        """
        try:
            return cls.get()
        except LookupError:
            # If the context is not attached, create a new instance and attach it.
            ctx = cls()
            cls._context_var.set(ctx)
            return ctx

    @classmethod
    def try_get(cls) -> Self | None:
        """Return the active context, or ``None`` when none is attached.

        Returns:
            The registration context instance, or ``None``.
        """
        return cls._context_var.get(None)

    @classmethod
    def register_base_state(cls, state_cls: type[BaseState]) -> type[BaseState]:
        """Register a base state class with its full name.

        Also registers parent_state until finding one that is already registered.

        Args:
            state_cls: The base state class to register.

        Returns:
            The registered base state class.
        """
        return cls.ensure_context()._register_base_state(state_cls)

    def _register_base_state(self, state_cls: type[BaseState]) -> type[BaseState]:
        """Register a base state class with its full name.

        Also registers parent_state until finding one that is already registered.

        Args:
            state_cls: The base state class to register.

        Returns:
            The registered base state class.
        """
        self.base_states[state_cls.get_full_name()] = state_cls
        self._states_by_default_name[state_cls._get_default_full_name()] = state_cls
        # A new state built its Vars under this context's names just now.
        _vars_built_under.setdefault(state_cls, self.name_resolver)
        for event_handler in state_cls.event_handlers.values():
            self._register_event_handler(event_handler, states=(state_cls,))
        if (parent_state := state_cls.get_parent_state()) is not None:
            if parent_state.get_full_name() not in self.base_states:
                self._register_base_state(parent_state)
            parent_state_substates = self.base_state_substates.setdefault(
                parent_state.get_full_name(), set()
            )
            if state_cls in parent_state_substates:
                msg = (
                    f"State class {state_cls.get_full_name()} is already registered as a substate of "
                    f"{parent_state.get_full_name()}. This likely means there are multiple classes with the same name "
                    "in the same module, which causes a conflict in the registry. Please rename one of the classes to avoid "
                    "shadowing. Shadowing substate classes is not allowed."
                )
                raise StateValueError(msg)
            parent_state_substates.add(state_cls)
        return state_cls

    @classmethod
    def register_event_handler(
        cls, handler: EventHandler, states: tuple[type[BaseState], ...] = ()
    ) -> EventHandler:
        """Register an event handler with its full name and associated states.

        Args:
            handler: The event handler to register.
            states: The states associated with the event handler.

        Returns:
            The registered event handler.
        """
        return cls.ensure_context()._register_event_handler(handler, states=states)

    def _register_event_handler(
        self,
        handler: EventHandler,
        states: tuple[type[BaseState], ...] = (),
    ) -> EventHandler:
        """Register an event handler with its full name and associated states.

        Args:
            handler: The event handler to register.
            states: The states associated with the event handler.

        Returns:
            The registered event handler.

        Raises:
            StateValueError: If another handler of the same state already
                resolves to the same name.
        """
        full_name = _event_handler_key(handler)
        existing = self.event_handlers.get(full_name)
        # An entry of another class is replaced, as on a module reload.
        if existing is not None and existing.handler.state is handler.state:
            existing_name = existing.handler.fn.__qualname__.rpartition(".")[2]
            name = handler.fn.__qualname__.rpartition(".")[2]
            if existing_name != name:
                msg = (
                    f"Event handlers '{existing_name}' and '{name}' both resolve to "
                    f"'{full_name}'. Run 'reflex minify sync' to give each its own id."
                )
                raise StateValueError(msg)
        self.event_handlers[full_name] = RegisteredEventHandler(
            handler=handler, states=states
        )
        return handler

    def get_substates(
        self, base_state_cls: type[StateNode] | str
    ) -> set[type[BaseState]]:
        """Get the substates for a base state class.

        Args:
            base_state_cls: The base state class to get substates for.

        Returns:
            A set of substate classes.
        """
        if isinstance(base_state_cls, str):
            return self.base_state_substates.setdefault(base_state_cls, set())
        return self.base_state_substates.setdefault(
            base_state_cls.get_full_name(), set()
        )

    def _get_state_by_default_name(self, default_full_name: str) -> type[BaseState]:
        """Look up a registered state by its resolver-independent full name.

        Args:
            default_full_name: The state's ``_get_default_full_name()``.

        Returns:
            The state class.

        Raises:
            ValueError: If no registered state has that name.
        """
        try:
            return self._states_by_default_name[default_full_name]
        except KeyError:
            msg = f"No state is registered as {default_full_name!r}."
            raise ValueError(msg) from None

    def _get_state_by_name(self, name: str) -> type[BaseState] | None:
        """Look up a registered state by either of its full names.

        Args:
            name: The state's ``get_full_name()`` or ``_get_default_full_name()``.

        Returns:
            The state class, or ``None`` if no registered state has that name.
        """
        return self._states_by_default_name.get(name) or self.base_states.get(name)

    @staticmethod
    def default_state_name(state_cls: type[BaseState]) -> str:
        """Compute the built-in snake-cased ``module___ClassName`` for a state.

        Args:
            state_cls: The state class.

        Returns:
            The default name.
        """
        from reflex.utils import format

        module = state_cls.__module__.replace(".", "___")
        return format.to_snake_case(f"{module}___{state_cls.__name__}")

    def get_state_name(self, state_cls: type[BaseState]) -> str:
        """Resolve the user-visible name for a state class.

        Args:
            state_cls: The state class.

        Returns:
            The resolved name (or :meth:`default_state_name` fallback).
        """
        resolved = self.name_resolver.resolve_state_name(state_cls)
        if resolved is not None:
            return resolved
        return self.default_state_name(state_cls)

    def get_handler_name(self, state_cls: type[BaseState], handler_name: str) -> str:
        """Resolve the user-visible name for an event handler.

        Args:
            state_cls: The state class the handler is attached to.
            handler_name: The original (Python) name of the handler.

        Returns:
            The resolved name (or ``handler_name`` unchanged).
        """
        resolved = self.name_resolver.resolve_handler_name(state_cls, handler_name)
        if resolved is not None:
            return resolved
        return handler_name

    def set_name_resolver(self, resolver: NameResolver) -> None:
        """Install ``resolver`` and rebuild the registry under the new names.

        Clears the shared name caches, rebuilds the Vars every registered
        state holds (parents first) and calls :meth:`refresh_keys`. Uses
        ``object.__setattr__`` to mutate the frozen ``name_resolver`` slot.
        A built-in resolver giving the names already in use is only swapped in.

        A Var built from a state's Vars before the install -- say by a
        module-level component -- keeps the names it was built with; the
        compiler rejects a frontend that still refers to a renamed state.

        Args:
            resolver: The resolver to install. Pass :class:`DefaultNameResolver`
                to revert to built-in names.
        """
        global _names_built_under
        from reflex_base.utils.format import (
            _note_names_changed,
            format_state_local,
            format_var_key,
        )

        previous = self.name_resolver
        object.__setattr__(self, "name_resolver", resolver)
        states = list(self.base_states.values())
        # The names are cached on classes every context shares, so the last
        # install anywhere, and the one each class was rebuilt under, must give
        # them alike too.
        if (
            _same_names(previous, resolver)
            and _same_names(_names_built_under, resolver)
            and all(_same_names(_vars_built_under.get(cls), resolver) for cls in states)
        ):
            _names_built_under = resolver
            return
        _note_names_changed()
        # Each cache is shared by all state classes, so any one clears them all.
        if (cls := next(iter(self.base_states.values()), None)) is not None:
            cls.get_name.cache_clear()
            cls.get_full_name.cache_clear()
            cls._get_substate_path.cache_clear()
            cls.get_class_substate.cache_clear()
        format_state_local.cache_clear()
        format_var_key.cache_clear()
        for cls in sorted(
            states, key=lambda state_cls: state_cls._get_default_full_name().count(".")
        ):
            cls._rebuild_vars()
        self.refresh_keys()
        _names_built_under = resolver
        _vars_built_under.update(dict.fromkeys(states, resolver))

    def refresh_keys(self) -> None:
        """Re-key the name-keyed dicts using current ``get_full_name`` values.

        Built atomically: the replacement dicts are populated before any of
        ``self`` is mutated, so a partway failure (e.g. malformed minify.json
        making the resolver raise) leaves the existing registry intact. A
        console warning is emitted on full-name collisions — usually a sign of
        duplicate ids in ``minify.json``.
        """
        new_base_states = _rekey(
            self.base_states.values(), lambda c: c.get_full_name(), "state class"
        )
        # Walk the live tree: a module reload drops a retired state from it but
        # leaves the class in base_states.
        new_substates: dict[str, set[type[BaseState]]] = {}
        for substates in self.base_state_substates.values():
            for cls in substates:
                parent = cls.get_parent_state()
                if parent is not None:
                    new_substates.setdefault(parent.get_full_name(), set()).add(cls)
        new_handlers = _rekey(
            self.event_handlers.values(),
            lambda r: _event_handler_key(r.handler),
            "event handler",
        )

        self.base_states.clear()
        self.base_states.update(new_base_states)
        self.base_state_substates.clear()
        self.base_state_substates.update(new_substates)
        self.event_handlers.clear()
        self.event_handlers.update(new_handlers)
