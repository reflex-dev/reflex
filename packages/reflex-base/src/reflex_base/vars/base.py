"""Collection of base classes."""

from __future__ import annotations

import asyncio
import builtins
import contextlib
import contextvars
import copy
import dataclasses
import datetime
import decimal
import functools
import hashlib
import inspect
import json
import logging
import random
import re
import string
import sys
import warnings
from abc import ABCMeta
from collections.abc import (
    Callable,
    Coroutine,
    Iterable,
    Iterator,
    Mapping,
    Sequence,
    Set,
)
from dataclasses import MISSING
from decimal import Decimal
from itertools import islice
from types import CodeType, FunctionType
from typing import (
    TYPE_CHECKING,
    Annotated,
    Any,
    ClassVar,
    Final,
    Generic,
    Literal,
    LiteralString,
    NoReturn,
    ParamSpec,
    Protocol,
    TypeGuard,
    TypeVar,
    cast,
    get_args,
    get_type_hints,
    overload,
)

from typing_extensions import dataclass_transform, override

from reflex_base import constants
from reflex_base.constants.colors import Color
from reflex_base.constants.compiler import Hooks
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.environment import _on_env_var_set, environment
from reflex_base.state.proxy import MutableProxy, _check_writable
from reflex_base.utils import console, exceptions, imports, serializers, types
from reflex_base.utils.compat import MISSING_TYPE, annotations_from_namespace
from reflex_base.utils.exceptions import (
    BackendVarFormatError,
    ComputedVarSignatureError,
    EventHandlerShadowsBuiltInStateMethodError,
    MixinVarNameConflictError,
    ReflexRuntimeError,
    StateValueError,
    UntypedComputedVarError,
    VarAttributeError,
    VarDependencyError,
    VarTypeError,
)
from reflex_base.utils.format import format_state_name, json_dumps
from reflex_base.utils.imports import (
    ImmutableImportDict,
    ImmutableParsedImportDict,
    ImportDict,
    ImportVar,
    ParsedImportTuple,
    parse_imports,
)
from reflex_base.utils.types import (
    GenericType,
    Self,
    _isinstance,
    get_origin,
    has_args,
    is_mutable_type,
    safe_issubclass,
    unionize,
)

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from reflex.state import BaseState
    from reflex_base.components.component import BaseComponent
    from reflex_base.event import EventSpec
    from reflex_base.state.node import StateNode
    from reflex_base.vars.function import FunctionArgs

    from .color import LiteralColorVar
    from .number import BooleanVar, LiteralBooleanVar, LiteralNumberVar, NumberVar
    from .object import LiteralObjectVar, ObjectVar
    from .sequence import ArrayVar, LiteralArrayVar, LiteralStringVar, StringVar
    from .set import LiteralSetVar, SetVar


VAR_TYPE = TypeVar("VAR_TYPE", covariant=True)
OTHER_VAR_TYPE = TypeVar("OTHER_VAR_TYPE")
STRING_T = TypeVar("STRING_T", bound=str)
LITERAL_STRING_T = TypeVar("LITERAL_STRING_T", bound=LiteralString)
SEQUENCE_TYPE = TypeVar("SEQUENCE_TYPE", bound=Sequence)
SET_TYPE = TypeVar("SET_TYPE", bound=set | frozenset)

warnings.filterwarnings("ignore", message="fields may not start with an underscore")

_PYDANTIC_VALIDATE_VALUES = "__pydantic_validate_values__"


def _pydantic_validator(*args, **kwargs):
    return None


@dataclasses.dataclass(
    eq=False,
    frozen=True,
)
class VarSubclassEntry:
    """Entry for a Var subclass."""

    var_subclass: type[Var]
    to_var_subclass: type[ToOperation]
    python_types: tuple[GenericType, ...]


_var_subclasses: list[VarSubclassEntry] = []
_var_literal_subclasses: list[tuple[type[LiteralVar], VarSubclassEntry]] = []
# Var type -> the ToOperation class ``Var.guess_type`` casts such a var to. Only
# plain registry conversions are kept. Reset whenever the registry changes.
_to_operation_by_var_type: dict[GenericType, type[ToOperation]] = {}
# Exact value type -> the literal class claiming it, or None when no literal
# class does. Reset whenever a literal subclass registers.
_literal_var_by_type: dict[type, type[LiteralVar] | None] = {}


def _literal_var_for(value: Any) -> type[LiteralVar] | None:
    """Find the literal Var class claiming ``value``'s type.

    Args:
        value: The python value to wrap.

    Returns:
        The matching literal class, or None if no registered class claims it.
    """
    value_type = type(value)
    try:
        return _literal_var_by_type[value_type]
    except KeyError:
        pass
    literal_subclass = next(
        (
            literal
            for literal, var_subclass in reversed(_var_literal_subclasses)
            if isinstance(value, var_subclass.python_types)
        ),
        None,
    )
    # A class object's type is its metaclass, which other classes share, and a
    # proxy (such as a MutableProxy) reports the wrapped value's __class__, so
    # its type says nothing about which literal class claims it.
    if not isinstance(value, type) and value.__class__ is value_type:
        _literal_var_by_type[value_type] = literal_subclass
    return literal_subclass


@functools.cache
def _var_subclass_for_conversion(python_type: GenericType) -> VarSubclassEntry | None:
    """Find the registry entry ``Var.to`` maps a python type to.

    Later-registered entries take priority, matching the reversed scan the
    cache replaces. The registry only grows at import time; registration
    clears this cache (see ``Var.__init_subclass__``).

    Args:
        python_type: The (origin-normalized) python type to look up.

    Returns:
        The matching entry, or ``None`` if no entry matches.
    """
    for var_subclass in reversed(_var_subclasses):
        if python_type in var_subclass.python_types or safe_issubclass(
            python_type, var_subclass.python_types
        ):
            return var_subclass
    return None


@functools.cache
def _var_subclass_matching_python_types(
    python_types: tuple[GenericType, ...],
) -> VarSubclassEntry | None:
    """Find the registry entry whose python types cover all ``python_types``.

    Used by ``Var.guess_type`` with the (origin-normalized) inner types of
    the var type — a 1-tuple for plain types, the union members otherwise.
    Later-registered entries take priority; registration clears this cache.

    Args:
        python_types: The python types that must all match one entry.

    Returns:
        The matching entry, or ``None`` if no entry matches.
    """
    for var_subclass in reversed(_var_subclasses):
        if all(
            safe_issubclass(python_type, var_subclass.python_types)
            for python_type in python_types
        ):
            return var_subclass
    return None


@functools.cache
def _var_subclass_for_var_output(output: type) -> VarSubclassEntry | None:
    """Find the registry entry for a ``Var``-subclass conversion target.

    Later-registered entries take priority; registration clears this cache.

    Args:
        output: The ``Var`` subclass passed to ``Var.to``.

    Returns:
        The matching entry, or ``None`` if no entry matches.
    """
    for var_subclass in reversed(_var_subclasses):
        if safe_issubclass(output, var_subclass.var_subclass):
            return var_subclass
    return None


def _clear_var_subclass_lookup_caches() -> None:
    """Drop cached registry lookups after a new Var subclass registers."""
    _var_subclass_for_conversion.cache_clear()
    _var_subclass_matching_python_types.cache_clear()
    _var_subclass_for_var_output.cache_clear()
    _to_operation_by_var_type.clear()


def _register_var_subclass_entry(entry: VarSubclassEntry) -> None:
    """Register a Var subclass entry and invalidate cached lookups.

    Every append to ``_var_subclasses`` must go through here — including
    manual registrations like ``ReflexURLVar`` — since a bare append would
    leave previously cached lookups returning stale results for types the
    new entry claims.

    Args:
        entry: The entry to append to the registry.
    """
    _var_subclasses.append(entry)
    _clear_var_subclass_lookup_caches()


_AppWrap = TypeVar("_AppWrap", bound="BaseComponent")


def insert_app_wraps(
    target: dict[tuple[int, str], _AppWrap],
    sources: Iterable[tuple[int, _AppWrap]],
    *,
    existing: Mapping[tuple[int, str], _AppWrap] | None = None,
) -> None:
    """Merge app-wrap requests into ``target`` keyed by ``(priority, tag)``.

    App wraps model a set of required wrapper roles: at most one wrapper per
    ``(priority, tag)``. Requests resolving to an equal wrapper are deduped;
    two different wrappers claiming one role is a conflict and raises. This is
    the single place that rule lives, shared by ``VarData.merge`` (within one
    Var) and the compiler's page-wide collection.

    Args:
        target: Registry that receives newly seen wraps.
        sources: ``(priority, wrapper)`` requests to merge in.
        existing: Already-committed wraps to dedupe against without writing,
            letting callers collect only the wraps they newly contribute.

    Raises:
        ReflexError: If two different wrappers claim one ``(priority, tag)``.
    """
    for priority, wrapper in sources:
        key = (priority, wrapper.tag or type(wrapper).__name__)
        seen = existing.get(key) if existing is not None else None
        if seen is None:
            seen = target.get(key)
        if seen is not None:
            if seen is not wrapper and seen != wrapper:
                msg = (
                    f"Conflicting app wraps for {key!r}: two different "
                    "components claim the same (priority, tag) slot."
                )
                raise exceptions.ReflexError(msg)
            continue
        target[key] = wrapper


def _normalize_field_dependencies(
    field_dependencies: Mapping[str, Iterable[str]] | None,
    state: str,
    field_name: str,
) -> Mapping[str, tuple[str, ...]]:
    """Build the canonical state -> fields mapping from the accepted shorthands.

    Args:
        field_dependencies: The canonical mapping, if the caller gave one.
        state: The single enclosing state, for the shorthand form.
        field_name: A single field of `state`.

    Returns:
        A mapping of state name to its deduped field names.
    """
    if field_dependencies is not None:
        return {
            state_name: tuple(dict.fromkeys(names))
            for state_name, names in field_dependencies.items()
        }
    names = (field_name,) if field_name else ()
    # A state with no named field still has to be recorded: plenty of vars
    # carry only the state (for imports and hooks) and nothing reads a field.
    if not state and not names:
        return {}
    return {state: names}


@dataclasses.dataclass(
    eq=True,
    frozen=True,
)
class VarData:
    """Metadata associated with a x."""

    # Every state field this var is built from, grouped by the state that owns
    # it. A var normally stands for a single field of a single state, but one
    # composed of several -- possibly spanning several states -- names all of
    # them, so a dependency on it tracks each field it actually reads.
    # Built fresh for every VarData and never mutated afterwards, so it is
    # effectively frozen like the tuples beside it. A plain dict rather than a
    # MappingProxyType because VarData is pickled along with the states holding
    # it, and mappingproxy cannot be pickled.
    field_dependencies: Mapping[str, tuple[str, ...]] = dataclasses.field(
        default_factory=dict
    )

    # Imports needed to render this var
    imports: ParsedImportTuple = dataclasses.field(default_factory=tuple)

    # Hooks that need to be present in the component to render this var
    hooks: tuple[str, ...] = dataclasses.field(default_factory=tuple)

    # Dependencies of the var
    deps: tuple[Var, ...] = dataclasses.field(default_factory=tuple)

    # Components that are part of this var
    components: tuple[BaseComponent, ...] = dataclasses.field(default_factory=tuple)

    # App-level wrapper components this var requires when used (priority, component).
    # Higher priority wraps further out, matching Component._get_app_wrap_components semantics.
    app_wraps: tuple[tuple[int, BaseComponent], ...] = dataclasses.field(
        default_factory=tuple
    )

    def __init__(
        self,
        state: str = "",
        field_name: str = "",
        imports: ImmutableImportDict | ImmutableParsedImportDict | None = None,
        hooks: Mapping[str, VarData | None] | Sequence[str] | str | None = None,
        deps: list[Var] | None = None,
        position: Hooks.HookPosition | None = None,
        components: Iterable[BaseComponent] | None = None,
        app_wraps: Iterable[tuple[int, BaseComponent]] | None = None,
        field_dependencies: Mapping[str, Iterable[str]] | None = None,
    ):
        """Initialize the var data.

        Args:
            state: The name of the enclosing state. Shorthand for a
                single-state ``field_dependencies``; ignored when that is given.
            field_name: The name of the field in ``state``. Ignored when
                ``field_dependencies`` is given.
            imports: Imports needed to render this var.
            hooks: Hooks that need to be present in the component to render this var.
            deps: Dependencies of the var for useCallback.
            position: Deprecated and ignored: hooks render in the order they
                are declared and merged.
            components: Components that are part of this var.
            app_wraps: App-level wrapper components this var requires when used.
            field_dependencies: Every state field this var is built from,
                grouped by owning state. The canonical form; ``state``,
                and ``field_name`` are the shorthand for a single state with a
                single field. Keyword-only in practice: it trails the older
                parameters so positional callers of those are unaffected.
        """
        if position is not None:
            console.deprecate(
                feature_name="VarData(position=...)",
                reason="Hooks render in the order they are declared and merged. "
                "Remove the position argument.",
                deprecation_version="0.10.1",
                removal_version="1.0",
            )
        if isinstance(hooks, str):
            hooks = [hooks]
        if not isinstance(hooks, dict):
            hooks = dict.fromkeys(hooks or [])
        immutable_imports: ParsedImportTuple = tuple(
            (k, tuple(v)) for k, v in parse_imports(imports or {}).items()
        )
        object.__setattr__(
            self,
            "field_dependencies",
            _normalize_field_dependencies(field_dependencies, state, field_name),
        )
        object.__setattr__(self, "imports", immutable_imports)
        object.__setattr__(self, "hooks", tuple(hooks or {}))
        object.__setattr__(self, "deps", tuple(deps or []))
        object.__setattr__(self, "components", tuple(components or []))
        object.__setattr__(self, "app_wraps", tuple(app_wraps or []))

        if hooks and any(hooks.values()):
            # Merge our dependencies first, so they can be referenced.
            merged_var_data = VarData.merge(*hooks.values(), self)
            if merged_var_data is not None:
                object.__setattr__(
                    self,
                    "field_dependencies",
                    merged_var_data.field_dependencies,
                )
                object.__setattr__(self, "imports", merged_var_data.imports)
                object.__setattr__(self, "hooks", merged_var_data.hooks)
                object.__setattr__(self, "deps", merged_var_data.deps)
                object.__setattr__(self, "components", merged_var_data.components)
                object.__setattr__(self, "app_wraps", merged_var_data.app_wraps)

    @property
    def state(self) -> str:
        """The name of the enclosing state.

        A var may be built from fields of more than one state; this reports
        only the first. Read ``field_dependencies`` to see every state.

        Returns:
            The first state name, or an empty string if there is none.
        """
        return next(iter(self.field_dependencies), "")

    @property
    def field_name(self) -> str:
        """The name of the field in the state.

        A var built from several fields reports only the first, of the first
        state. Read ``field_dependencies`` to see all of them.

        Returns:
            The first field name, or an empty string if there is none.
        """
        field_names = self.field_dependencies.get(self.state, ())
        return field_names[0] if field_names else ""

    def old_school_imports(self) -> ImportDict:
        """Return the imports as a mutable dict.

        Returns:
            The imports as a mutable dict.
        """
        return {k: list(v) for k, v in self.imports}

    def merge(*all: VarData | None) -> VarData | None:
        """Merge multiple var data objects.

        Args:
            *all: The var data objects to merge.

        Returns:
            The merged var data object.

        Raises:
            ReflexError: If trying to merge VarData with different positions.

        # noqa: DAR102 *all
        """
        all_var_datas = list(filter(None, all))

        if not all_var_datas:
            return None

        if len(all_var_datas) == 1:
            return all_var_datas[0]

        # Union every state's fields, in order and deduped, so a var composed
        # of several fields -- across as many states as it reaches -- carries
        # all of them and a dependency on it tracks each one. Accumulated as
        # ordered sets and materialized once: this runs for every var
        # operation, so rebuilding a tuple per contributing var costs.
        seen_fields: dict[str, dict[str, None]] = {}
        for var_data in all_var_datas:
            for state_name, names in var_data.field_dependencies.items():
                seen = seen_fields.get(state_name)
                if seen is None:
                    seen_fields[state_name] = dict.fromkeys(names)
                else:
                    for name in names:
                        seen[name] = None

        hooks: dict[str, VarData | None] = {
            hook: None for var_data in all_var_datas for hook in var_data.hooks
        }

        imports_ = imports.merge_imports(
            *(var_data.imports for var_data in all_var_datas)
        )

        deps = list(
            {
                dep._hash_key(): dep
                for var_data in all_var_datas
                for dep in var_data.deps
            }.values()
        )

        components = tuple(
            component for var_data in all_var_datas for component in var_data.components
        )

        app_wraps: dict[tuple[int, str], BaseComponent] = {}
        for var_data in all_var_datas:
            insert_app_wraps(app_wraps, var_data.app_wraps)

        return VarData(
            field_dependencies=seen_fields,
            imports=imports_,
            hooks=hooks,
            deps=deps,
            components=components,
            app_wraps=tuple(
                (priority, wrapper) for (priority, _tag), wrapper in app_wraps.items()
            ),
        )

    def __bool__(self) -> bool:
        """Check if the var data is non-empty.

        Returns:
            True if any field is set to a non-default value.
        """
        return bool(
            self.field_dependencies
            or self.imports
            or self.hooks
            or self.deps
            or self.components
            or self.app_wraps
        )

    @functools.cached_property
    def _identity_key(self) -> tuple:
        """A hashable key for ``__eq__`` and ``__hash__``.

        ``deps`` holds Vars, which a container can never compare because
        ``Var.__eq__`` builds a ``BooleanVar``, so they are reduced to their
        ``_hash_key()``. ``components`` and ``app_wraps`` hold ``BaseComponent``
        instances whose ``__eq__`` override drops the default hash. Use
        component identity for embedded components because they can contribute
        hooks/imports, and use the compiler's app-wrap registry key for
        wrappers so fresh provider instances with the same role still compare
        equal. App wraps are a set of required roles, so a ``frozenset`` keeps
        identity insensitive to the order vars happened to merge in
        (``a + b`` and ``b + a`` stay equal).

        Returns:
            A hashable tuple uniquely identifying this VarData.
        """
        return (
            tuple(self.field_dependencies.items()),
            self.imports,
            self.hooks,
            tuple(dep._hash_key() for dep in self.deps),
            tuple(id(component) for component in self.components),
            frozenset(
                (priority, component.tag or type(component).__name__)
                for priority, component in self.app_wraps
            ),
        )

    def __eq__(self, other: object) -> bool:
        """Compare two VarData by render-time identity.

        Args:
            other: The value to compare against.

        Returns:
            True if ``other`` is a VarData with matching render-time fields.
        """
        if not isinstance(other, VarData):
            return NotImplemented
        return self._identity_key == other._identity_key

    def __hash__(self) -> int:
        """Hash consistent with ``__eq__``.

        Returns:
            A hash over render-time fields and hashable component metadata.
        """
        return self._cached_hash

    @functools.cached_property
    def _cached_hash(self) -> int:
        """The hash, cached because every Var interpolation recomputes it.

        Returns:
            A hash over render-time fields and hashable component metadata.
        """
        return hash(self._identity_key)

    @classmethod
    def from_state(cls, state: type[BaseState] | str, field_name: str = "") -> VarData:
        """Set the state of the var.

        Args:
            state: The state to set or the full name of the state.
            field_name: The name of the field in the state. Optional.

        Returns:
            The var with the set state.
        """
        # Lazy import: state_context imports VarData from this module.
        from reflex_base.components.state_context import get_event_app_wraps
        from reflex_base.utils import format

        state_name = state if isinstance(state, str) else state.get_full_name()
        state_var_name = format.format_state_name(state_name)
        hook_args = json.dumps(state_name)
        if field_name:
            hook_args += f", {json.dumps([field_name + FIELD_MARKER])}"
        return VarData(
            state=state_name,
            field_name=field_name,
            hooks={f"const {state_var_name} = useStateContext({hook_args})": None},
            imports={
                f"$/{constants.Dirs.UTILS}/context-registry": [
                    ImportVar(tag="useStateContext")
                ],
            },
            # State Vars read the shared store/``EventLoopContext``, so the
            # providers must enclose every component that uses them.
            app_wraps=get_event_app_wraps(),
        )


def _decode_var_immutable(value: str) -> tuple[VarData | None, str]:
    """Decode the state name from a formatted var.

    Args:
        value: The value to extract the state name from.

    Returns:
        The extracted state name and the value without the state name.
    """
    var_datas = []
    if isinstance(value, str):
        # fast path if there is no encoded VarData
        if constants.REFLEX_VAR_OPENING_TAG not in value:
            return None, value

        offset = 0

        # Find all tags.
        while m := _decode_var_pattern.search(value):
            start, end = m.span()
            value = value[:start] + value[end:]

            serialized_data = m.group(1)

            if serialized_data.isnumeric() or (
                serialized_data[0] == "-" and serialized_data[1:].isnumeric()
            ):
                # This is a global immutable var.
                var = _global_vars[int(serialized_data)]
                var_data = var._get_all_var_data()

                if var_data is not None:
                    var_datas.append(var_data)
            offset += end - start

    return VarData.merge(*var_datas) if var_datas else None, value


def can_use_in_object_var(cls: GenericType) -> bool:
    """Check if the class can be used in an ObjectVar.

    Args:
        cls: The class to check.

    Returns:
        Whether the class can be used in an ObjectVar.
    """
    if types.is_union(cls):
        return all(can_use_in_object_var(t) for t in get_args(cls))
    return (
        isinstance(cls, type)
        and not safe_issubclass(cls, Var)
        and serializers.can_serialize(cls, dict)
    )


class MetaclassVar(type):
    """Metaclass for the Var class."""

    def __setattr__(cls, name: str, value: Any):
        """Set an attribute on the class.

        Args:
            name: The name of the attribute.
            value: The value of the attribute.
        """
        super().__setattr__(
            name, value if name != _PYDANTIC_VALIDATE_VALUES else _pydantic_validator
        )


@dataclasses.dataclass(
    eq=False,
    frozen=True,
)
class Var(Generic[VAR_TYPE], metaclass=MetaclassVar):
    """Base class for immutable vars."""

    # The name of the var.
    _js_expr: str = dataclasses.field()

    # The type of the var.
    _var_type: types.GenericType = dataclasses.field(default=Any)

    # Extra metadata associated with the Var
    _var_data: VarData | None = dataclasses.field(default=None)

    def __str__(self) -> str:
        """String representation of the var. Guaranteed to be a valid Javascript expression.

        Returns:
            The name of the var.
        """
        return self._js_expr

    @property
    def _var_is_local(self) -> builtins.bool:
        """Whether this is a local javascript variable.

        Returns:
            False
        """
        return False

    @property
    def _var_is_string(self) -> builtins.bool:
        """Whether the var is a string literal.

        Returns:
            False
        """
        return False

    def __init_subclass__(
        cls,
        python_types: tuple[GenericType, ...] | GenericType = types.Unset(),
        default_type: GenericType = types.Unset(),
        **kwargs,
    ):
        """Initialize the subclass.

        Args:
            python_types: The python types that the var represents.
            default_type: The default type of the var. Defaults to the first python type.
            **kwargs: Additional keyword arguments.
        """
        super().__init_subclass__(**kwargs)

        if python_types or default_type:
            python_types = (
                (python_types if isinstance(python_types, tuple) else (python_types,))
                if python_types
                else ()
            )

            default_type = default_type or (python_types[0] if python_types else Any)

            @dataclasses.dataclass(
                eq=False,
                frozen=True,
                slots=True,
            )
            class ToVarOperation(ToOperation, cls):
                """Base class of converting a var to another var type."""

                _original: Var = dataclasses.field(
                    default=Var(_js_expr="null", _var_type=None),
                )

                _default_var_type: ClassVar[GenericType] = default_type

            new_to_var_operation_name = f"{cls.__name__.removesuffix('Var')}CastedVar"
            ToVarOperation.__qualname__ = (
                ToVarOperation.__qualname__.removesuffix(ToVarOperation.__name__)
                + new_to_var_operation_name
            )
            ToVarOperation.__name__ = new_to_var_operation_name

            _register_var_subclass_entry(
                VarSubclassEntry(cls, ToVarOperation, python_types)
            )

    def __post_init__(self):
        """Post-initialize the var.

        Raises:
            TypeError: If _js_expr is not a string.
        """
        if not isinstance(self._js_expr, str):
            msg = f"Expected _js_expr to be a string, got value {self._js_expr!r} of type {type(self._js_expr).__name__}"
            raise TypeError(msg)

        if self._var_data is not None and not isinstance(self._var_data, VarData):
            msg = f"Expected _var_data to be a VarData, got value {self._var_data!r} of type {type(self._var_data).__name__}"
            raise TypeError(msg)

        # Decode any inline Var markup and apply it to the instance
        var_data_, js_expr_ = _decode_var_immutable(self._js_expr)

        if var_data_ or js_expr_ != self._js_expr:
            self.__init__(
                _js_expr=js_expr_,
                _var_type=self._var_type,
                _var_data=VarData.merge(self._var_data, var_data_),
            )

    def _hash_key(self) -> tuple[Any, ...]:
        """Return the canonical identity of this var.

        ``__eq__`` builds a ``BooleanVar`` rather than returning a bool, and
        bool-ifying a Var raises, so a Var can never be compared by a container.
        Every structural comparison goes through this key instead, which holds
        no Var objects and is therefore safe to nest in tuples, dicts and sets.
        Subclasses that need a different identity override this rather than
        ``__hash__``, so hashing and ``equals`` can never drift apart.

        Returns:
            A hashable tuple uniquely identifying this var.
        """
        return (self._js_expr, self._var_type, self._get_all_var_data())

    def __hash__(self) -> int:
        """Define a hash function for the var.

        Returns:
            The hash of the var.
        """
        return hash(self._hash_key())

    def _get_all_var_data(self) -> VarData | None:
        """Get all VarData associated with the Var.

        Returns:
            The VarData of the components and all of its children.
        """
        return self._var_data

    def _dependency_fields(self) -> Mapping[str, tuple[str, ...]]:
        """The state fields a ComputedVar depending on this Var must track.

        A Var normally stands for a single field of a single state, but one
        composed of several must name all of them, or a ``deps=[that_var]``
        dependency would track only some of the fields it reads and leave the
        computed var stale when any of the others change. A composite var may
        also span several states, so the fields stay grouped by their owner.
        ``VarData.merge`` unions them as vars combine, so the merged VarData
        already knows every one.

        Returns:
            The fields to register the dependency against, by state name.
        """
        all_var_data = self._get_all_var_data()
        return all_var_data.field_dependencies if all_var_data is not None else {}

    def __deepcopy__(self, memo: dict[int, Any]) -> Self:
        """Deepcopy the var.

        Args:
            memo: The memo dictionary to use for the deepcopy.

        Returns:
            A deepcopy of the var.
        """
        return self

    def dispatch_value(self, value: Any) -> EventSpec:
        """Show a value for this state var on the frontend right away.

        A value whose type does not match the var's is logged as an error, as a
        backend write of it would be.

        Args:
            value: The value to show, or a var (checked by its type).

        Returns:
            An event setting the value on the frontend only.

        Raises:
            TypeError: If the var is not a state var sent to the client.
        """
        from reflex_base.event import _dispatch_value

        var_data = self._get_all_var_data()
        if (
            var_data is None
            or not var_data.field_name
            or self._js_expr
            != f"{format_state_name(var_data.state)}.{var_data.field_name}{FIELD_MARKER}"
        ):
            msg = (
                f"`dispatch_value` needs a state var sent to the client, not {self!s}."
            )
            raise TypeError(msg)
        if not _isinstance(value, self._var_type, nested=1, treat_var_as_type=True):
            value_type = value._var_type if isinstance(value, Var) else type(value)
            logger.error(
                f"Expected the value dispatched to state var '{var_data.field_name}'"
                f" to have type '{self._var_type}', but got '{value!s}' of type"
                f" '{value_type}'."
            )
        return _dispatch_value(
            var_data.state, {var_data.field_name + FIELD_MARKER: value}
        )

    def equals(self, other: Var) -> builtins.bool:
        """Check if two vars are equal.

        Args:
            other: The other var to compare.

        Returns:
            Whether the vars are equal.
        """
        return self._hash_key() == other._hash_key()

    @overload
    def _replace(
        self,
        _var_type: type[OTHER_VAR_TYPE],
        merge_var_data: VarData | None = None,
        **kwargs: Any,
    ) -> Var[OTHER_VAR_TYPE]: ...

    @overload
    def _replace(
        self,
        _var_type: GenericType | None = None,
        merge_var_data: VarData | None = None,
        **kwargs: Any,
    ) -> Self: ...

    def _replace(
        self,
        _var_type: GenericType | None = None,
        merge_var_data: VarData | None = None,
        **kwargs: Any,
    ) -> Self | Var:
        """Make a copy of this Var with updated fields.

        Args:
            _var_type: The new type of the Var.
            merge_var_data: VarData to merge into the existing VarData.
            **kwargs: Var fields to update.

        Returns:
            A new Var with the updated fields overwriting the corresponding fields in this Var.

        Raises:
            TypeError: If _var_is_local, _var_is_string, or _var_full_name_needs_state_prefix is not None.
        """
        if kwargs.get("_var_is_local", False) is not False:
            msg = "The _var_is_local argument is not supported for Var."
            raise TypeError(msg)

        if kwargs.get("_var_is_string", False) is not False:
            msg = "The _var_is_string argument is not supported for Var."
            raise TypeError(msg)

        if kwargs.get("_var_full_name_needs_state_prefix", False) is not False:
            msg = "The _var_full_name_needs_state_prefix argument is not supported for Var."
            raise TypeError(msg)
        var_data = kwargs.pop("_var_data", self._var_data)
        value_with_replaced = dataclasses.replace(
            self,
            _var_type=_var_type or self._var_type,
            _var_data=VarData.merge(var_data, merge_var_data),
            **kwargs,
        )

        if (js_expr := kwargs.get("_js_expr")) is not None:
            object.__setattr__(value_with_replaced, "_js_expr", js_expr)

        return value_with_replaced

    @overload
    @classmethod
    def create(  # pyright: ignore[reportOverlappingOverload]
        cls,
        value: NoReturn,
        _var_data: VarData | None = None,
    ) -> Var[Any]: ...

    @overload
    @classmethod
    def create(  # pyright: ignore[reportOverlappingOverload]
        cls,
        value: builtins.bool,
        _var_data: VarData | None = None,
    ) -> LiteralBooleanVar: ...

    @overload
    @classmethod
    def create(
        cls,
        value: int,
        _var_data: VarData | None = None,
    ) -> LiteralNumberVar[int]: ...

    @overload
    @classmethod
    def create(
        cls,
        value: float,
        _var_data: VarData | None = None,
    ) -> LiteralNumberVar[float]: ...

    @overload
    @classmethod
    def create(
        cls,
        value: Decimal,
        _var_data: VarData | None = None,
    ) -> LiteralNumberVar[Decimal]: ...

    @overload
    @classmethod
    def create(  # pyright: ignore [reportOverlappingOverload]
        cls,
        value: Color,
        _var_data: VarData | None = None,
    ) -> LiteralColorVar: ...

    @overload
    @classmethod
    def create(  # pyright: ignore [reportOverlappingOverload]
        cls,
        value: LITERAL_STRING_T,
        _var_data: VarData | None = None,
    ) -> LiteralStringVar[LITERAL_STRING_T]: ...

    @overload
    @classmethod
    def create(  # pyright: ignore [reportOverlappingOverload]
        cls,
        value: STRING_T,
        _var_data: VarData | None = None,
    ) -> StringVar[STRING_T]: ...

    @overload
    @classmethod
    def create(  # pyright: ignore[reportOverlappingOverload]
        cls,
        value: None,
        _var_data: VarData | None = None,
    ) -> LiteralNoneVar: ...

    @overload
    @classmethod
    def create(
        cls,
        value: MAPPING_TYPE,
        _var_data: VarData | None = None,
    ) -> LiteralObjectVar[MAPPING_TYPE]: ...

    @overload
    @classmethod
    def create(
        cls,
        value: SEQUENCE_TYPE,
        _var_data: VarData | None = None,
    ) -> LiteralArrayVar[SEQUENCE_TYPE]: ...

    @overload
    @classmethod
    def create(
        cls,
        value: SET_TYPE,
        _var_data: VarData | None = None,
    ) -> LiteralSetVar[SET_TYPE]: ...

    @overload
    @classmethod
    def create(
        cls,
        value: OTHER_VAR_TYPE,
        _var_data: VarData | None = None,
    ) -> Var[OTHER_VAR_TYPE]: ...

    @classmethod
    def create(
        cls,
        value: OTHER_VAR_TYPE,
        _var_data: VarData | None = None,
    ) -> Var[OTHER_VAR_TYPE]:
        """Create a var from a value.

        Args:
            value: The value to create the var from.
            _var_data: Additional hooks and imports associated with the Var.

        Returns:
            The var.
        """
        # If the value is already a var, do nothing.
        if isinstance(value, Var):
            return value

        return LiteralVar.create(value, _var_data=_var_data)

    def __format__(self, format_spec: str) -> str:
        """Format the var into a Javascript equivalent to an f-string.

        Args:
            format_spec: The format specifier (Ignored for now).

        Returns:
            The formatted var.
        """
        hashed_var = hash(self)

        _global_vars[hashed_var] = self

        # Encode the _var_data into the formatted output for tracking purposes.
        return f"{constants.REFLEX_VAR_OPENING_TAG}{hashed_var}{constants.REFLEX_VAR_CLOSING_TAG}{self._js_expr}"

    @overload
    def to(self, output: type[str]) -> StringVar: ...  # pyright: ignore[reportOverlappingOverload]

    @overload
    def to(self, output: type[builtins.bool]) -> BooleanVar: ...

    @overload
    def to(self, output: type[int]) -> NumberVar[int]: ...

    @overload
    def to(self, output: type[float]) -> NumberVar[float]: ...

    @overload
    def to(self, output: type[Decimal]) -> NumberVar[Decimal]: ...

    @overload
    def to(
        self,
        output: type[SEQUENCE_TYPE],
    ) -> ArrayVar[SEQUENCE_TYPE]: ...

    @overload
    def to(
        self,
        output: type[SET_TYPE],
    ) -> SetVar[SET_TYPE]: ...

    @overload
    def to(
        self,
        output: type[MAPPING_TYPE],
    ) -> ObjectVar[MAPPING_TYPE]: ...

    @overload
    def to(
        self, output: type[ObjectVar], var_type: type[VAR_INSIDE]
    ) -> ObjectVar[VAR_INSIDE]: ...

    @overload
    def to(
        self, output: type[ObjectVar], var_type: None = None
    ) -> ObjectVar[VAR_TYPE]: ...

    @overload
    def to(
        self, output: type[VAR_SUBCLASS], var_type: types.GenericType | None = None
    ) -> VAR_SUBCLASS: ...

    @overload
    def to(  # pyright: ignore[reportOverlappingOverload]
        self,
        output: type[OUTPUT] | types.GenericType,
        var_type: types.GenericType | None = None,
    ) -> OUTPUT: ...

    def to(
        self,
        output: type[OUTPUT] | types.GenericType,
        var_type: types.GenericType | None = None,
    ) -> Var:
        """Convert the var to a different type.

        Args:
            output: The output type.
            var_type: The type of the var.

        Returns:
            The converted var.
        """
        fixed_output_type = get_origin(output) or output

        # If the first argument is a python type, we map it to the corresponding Var type.
        conversion_entry = _var_subclass_for_conversion(fixed_output_type)
        if conversion_entry is not None:
            return self.to(conversion_entry.var_subclass, output)

        if fixed_output_type is None:
            return get_to_operation(NoneVar).create(self)  # pyright: ignore [reportReturnType]

        is_class = isinstance(output, type)
        if (
            is_class
            and (output_entry := _var_subclass_for_var_output(output)) is not None
        ):
            current_var_type = self._var_type
            if current_var_type is Any:
                new_var_type = var_type
            else:
                new_var_type = var_type or current_var_type
            return output_entry.to_var_subclass.create(  # pyright: ignore [reportReturnType]
                value=self, _var_type=new_var_type
            )

        from .object import ObjectVar

        # Handle fixed_output_type being Base or a dataclass.
        if can_use_in_object_var(output):
            return self.to(ObjectVar, output)

        # If we can't determine the first argument, we just replace the _var_type.
        if is_class and (not safe_issubclass(output, Var) or var_type is None):
            return dataclasses.replace(
                self,
                _var_type=output,
            )

        # We couldn't determine the output type to be any other Var type, so we replace the _var_type.
        if var_type is not None:
            return dataclasses.replace(
                self,
                _var_type=var_type,
            )

        return self

    @overload
    def guess_type(self: Var[NoReturn]) -> Var[Any]: ...  # pyright: ignore [reportOverlappingOverload]

    @overload
    def guess_type(self: Var[str]) -> StringVar: ...

    @overload
    def guess_type(self: Var[builtins.bool]) -> BooleanVar: ...

    @overload
    def guess_type(self: Var[int] | Var[float] | Var[int | float]) -> NumberVar: ...

    @overload
    def guess_type(self) -> Self: ...

    def guess_type(self) -> Var:
        """Guesses the type of the variable based on its `_var_type` attribute.

        Returns:
            Var: The guessed type of the variable.

        Raises:
            TypeError: If the type is not supported for guessing.
        """
        var_type = self._var_type
        try:
            to_operation = _to_operation_by_var_type.get(var_type)
        except TypeError:  # An unhashable type is no key.
            to_operation = None
        if to_operation is not None:
            return to_operation.create(value=self, _var_type=var_type)  # pyright: ignore [reportReturnType]

        from .object import ObjectVar

        if var_type is None:
            return self.to(None)
        if var_type is NoReturn:
            return self.to(Any)

        resolved_type = types.resolve_type_alias(var_type)
        if resolved_type is not var_type:
            return dataclasses.replace(self, _var_type=resolved_type).guess_type()

        var_type = types.value_inside_optional(var_type)

        if var_type is Any:
            return self

        fixed_type = get_origin(var_type) or var_type

        if fixed_type in types.UnionTypes:
            inner_types = get_args(var_type)
            non_optional_inner_types = [
                types.value_inside_optional(inner_type) for inner_type in inner_types
            ]
            fixed_inner_types = [
                get_origin(inner_type) or inner_type
                for inner_type in non_optional_inner_types
            ]

            union_entry = _var_subclass_matching_python_types(tuple(fixed_inner_types))
            if union_entry is not None:
                return self._to_guessed(union_entry)

            if can_use_in_object_var(var_type):
                return self.to(ObjectVar, self._var_type)

            return self

        if fixed_type is Literal:
            args = get_args(var_type)
            fixed_type = unionize(*(type(arg) for arg in args))

        if not isinstance(fixed_type, type):
            msg = f"Unsupported type {var_type} for guess_type."
            raise TypeError(msg)

        if fixed_type is None:
            return self.to(None)

        guessed_entry = _var_subclass_matching_python_types((fixed_type,))
        if guessed_entry is not None:
            return self._to_guessed(guessed_entry)

        if can_use_in_object_var(fixed_type):
            return self.to(ObjectVar, self._var_type)

        return self

    def _to_guessed(self, entry: VarSubclassEntry) -> Var:
        """Convert the var to the Var subclass guessed for its type.

        Args:
            entry: The registry entry matching the var's type.

        Returns:
            The converted var.
        """
        converted = self.to(entry.var_subclass, self._var_type)
        if (
            isinstance(converted, ToOperation)
            and converted._original is self
            and converted._var_type is self._var_type
        ):
            # A plain cast depends on the var type alone, so remember its class.
            with contextlib.suppress(TypeError):  # An unhashable type is no key.
                _to_operation_by_var_type[self._var_type] = type(converted)
        return converted

    @staticmethod
    def _get_setter_name_for_name(
        name: str,
    ) -> str:
        """Get the name of the var's generated setter function.

        Args:
            name: The name of the var.

        Returns:
            The name of the setter function.
        """
        return constants.SETTER_PREFIX + name

    def _get_setter(self, name: str) -> Callable[[BaseState, Any], None]:
        """Get the var's setter function.

        Args:
            name: The name of the var.

        Returns:
            A function that that creates a setter for the var.
        """
        setter_name = Var._get_setter_name_for_name(name)

        def setter(state: Any, value: Any):
            """Get the setter for the var.

            Args:
                state: The state within which we add the setter function.
                value: The value to set.
            """
            if self._var_type in [int, float]:
                try:
                    value = self._var_type(value)
                    setattr(state, name, value)
                except ValueError:
                    logger.debug(
                        f"{type(state).__name__}.{self._js_expr}: Failed conversion of {value!s} to '{self._var_type.__name__}'. Value not set.",
                    )
            else:
                setattr(state, name, value)

        setter.__annotations__["value"] = self._var_type

        setter.__qualname__ = setter_name

        return setter

    def _var_set_state(self, state: type[BaseState] | str) -> Self:
        """Set the state of the var.

        Args:
            state: The state to set.

        Returns:
            The var with the state set.
        """
        formatted_state_name = (
            state
            if isinstance(state, str)
            else format_state_name(state.get_full_name())
        )

        return StateOperation.create(  # pyright: ignore [reportReturnType]
            formatted_state_name,
            self,
            # The expression can read any key of the substate, so its hook
            # subscribes to the whole substate rather than a named field.
            _var_data=VarData.merge(
                VarData.from_state(state),
                VarData(
                    state=state if isinstance(state, str) else state.get_full_name(),
                    field_name=self._js_expr,
                ),
                self._var_data,
            ),
        ).guess_type()

    def __eq__(self, other: Var | Any) -> BooleanVar:
        """Check if the current variable is equal to the given variable.

        Args:
            other (Var | Any): The variable to compare with.

        Returns:
            BooleanVar: A BooleanVar object representing the result of the equality check.
        """
        from .number import equal_operation

        return equal_operation(self, other)

    def __ne__(self, other: Var | Any) -> BooleanVar:
        """Check if the current object is not equal to the given object.

        Parameters:
            other (Var | Any): The object to compare with.

        Returns:
            BooleanVar: A BooleanVar object representing the result of the comparison.
        """
        from .number import equal_operation

        return ~equal_operation(self, other)

    def bool(self) -> BooleanVar:
        """Convert the var to a boolean.

        Returns:
            The boolean var.
        """
        from .number import boolify

        return boolify(self)

    def deep_equals(self, other: Var | Any) -> BooleanVar:
        """Compare this var with another value by nested structure.

        Unlike ``==``, which uses JavaScript identity equality for objects and
        arrays, this operation compares nested arrays and objects recursively.

        Args:
            other: The value to compare with.

        Returns:
            A BooleanVar representing the structural equality check.
        """
        return deep_equal_operation(self, other)

    def is_none(self) -> BooleanVar:
        """Check if the var is None.

        Returns:
            A BooleanVar object representing the result of the check.
        """
        from .number import is_not_none_operation

        return ~is_not_none_operation(self)

    def is_not_none(self) -> BooleanVar:
        """Check if the var is not None.

        Returns:
            A BooleanVar object representing the result of the check.
        """
        from .number import is_not_none_operation

        return is_not_none_operation(self)

    def __and__(
        self, other: Var[OTHER_VAR_TYPE] | Any
    ) -> Var[VAR_TYPE | OTHER_VAR_TYPE]:
        """Perform a logical AND operation on the current instance and another variable.

        Args:
            other: The variable to perform the logical AND operation with.

        Returns:
            A `BooleanVar` object representing the result of the logical AND operation.
        """
        return and_operation(self, other)

    def __rand__(
        self, other: Var[OTHER_VAR_TYPE] | Any
    ) -> Var[VAR_TYPE | OTHER_VAR_TYPE]:
        """Perform a logical AND operation on the current instance and another variable.

        Args:
            other: The variable to perform the logical AND operation with.

        Returns:
            A `BooleanVar` object representing the result of the logical AND operation.
        """
        return and_operation(other, self)

    def __or__(
        self, other: Var[OTHER_VAR_TYPE] | Any
    ) -> Var[VAR_TYPE | OTHER_VAR_TYPE]:
        """Perform a logical OR operation on the current instance and another variable.

        Args:
            other: The variable to perform the logical OR operation with.

        Returns:
            A `BooleanVar` object representing the result of the logical OR operation.
        """
        return or_operation(self, other)

    def __ror__(
        self, other: Var[OTHER_VAR_TYPE] | Any
    ) -> Var[VAR_TYPE | OTHER_VAR_TYPE]:
        """Perform a logical OR operation on the current instance and another variable.

        Args:
            other: The variable to perform the logical OR operation with.

        Returns:
            A `BooleanVar` object representing the result of the logical OR operation.
        """
        return or_operation(other, self)

    def __invert__(self) -> BooleanVar:
        """Perform a logical NOT operation on the current instance.

        Returns:
            A `BooleanVar` object representing the result of the logical NOT operation.
        """
        return ~self.bool()

    def to_string(self, use_json: builtins.bool = True) -> StringVar:
        """Convert the var to a string.

        Args:
            use_json: Whether to use JSON stringify. If False, uses Object.prototype.toString.

        Returns:
            The string var.
        """
        from .function import JSON_STRINGIFY, PROTOTYPE_TO_STRING
        from .sequence import StringVar

        return (
            JSON_STRINGIFY.call(self).to(StringVar)
            if use_json
            else PROTOTYPE_TO_STRING.call(self).to(StringVar)
        )

    def _as_ref(self) -> Var:
        """Get a reference to the var.

        Returns:
            The reference to the var.
        """
        return Var(
            _js_expr=f"refs[{Var.create(str(self))}]",
            _var_data=VarData(
                imports={
                    f"$/{constants.Dirs.STATE_PATH}": [imports.ImportVar(tag="refs")]
                }
            ),
        ).to(str)

    def js_type(self) -> StringVar:
        """Returns the javascript type of the object.

        This method uses the `typeof` function from the `FunctionStringVar` class
        to determine the type of the object.

        Returns:
            StringVar: A string variable representing the type of the object.
        """
        from .function import FunctionStringVar
        from .sequence import StringVar

        type_of = FunctionStringVar("typeof")
        return type_of.call(self).to(StringVar)

    def _without_data(self):
        """Create a copy of the var without the data.

        Returns:
            The var without the data.
        """
        return dataclasses.replace(self, _var_data=None)

    def _decode(self) -> Any:
        """Decode Var as a python value.

        Note that Var with state set cannot be decoded python-side and will be
        returned as full_name.

        Returns:
            The decoded value or the Var name.
        """
        if isinstance(self, LiteralVar):
            return self._var_value
        try:
            return json.loads(str(self))
        except ValueError:
            return str(self)

    @property
    def _var_state(self) -> str:
        """Compat method for getting the state.

        Returns:
            The state name associated with the var.
        """
        var_data = self._get_all_var_data()
        return var_data.state if var_data else ""

    @overload
    @classmethod
    def range(cls, stop: int | NumberVar, /) -> ArrayVar[Sequence[int]]: ...

    @overload
    @classmethod
    def range(
        cls,
        start: int | NumberVar,
        end: int | NumberVar,
        step: int | NumberVar = 1,
        /,
    ) -> ArrayVar[Sequence[int]]: ...

    @classmethod
    def range(
        cls,
        first_endpoint: int | NumberVar,
        second_endpoint: int | NumberVar | None = None,
        step: int | NumberVar | None = None,
    ) -> ArrayVar[Sequence[int]]:
        """Create a range of numbers.

        Args:
            first_endpoint: The end of the range if second_endpoint is not provided, otherwise the start of the range.
            second_endpoint: The end of the range.
            step: The step of the range.

        Returns:
            The range of numbers.
        """
        from .sequence import ArrayVar

        return ArrayVar.range(first_endpoint, second_endpoint, step)

    if not TYPE_CHECKING:

        def __getitem__(self, key: Any) -> Var:
            """Get the item from the var.

            Args:
                key: The key to get.

            Raises:
                UntypedVarError: If the var type is Any.
                TypeError: If the var type is Any.

            # noqa: DAR101 self
            """
            if self._var_type is Any:
                raise exceptions.UntypedVarError(
                    self,
                    f"access the item '{key!s}'",
                )
            msg = f"Var of type {self._var_type} does not support item access."
            raise TypeError(msg)

        def __getattr__(self, name: str):
            """Get an attribute of the var.

            Args:
                name: The name of the attribute.

            Raises:
                VarAttributeError: If the attribute does not exist.
                UntypedVarError: If the var type is Any.
                TypeError: If the var type is Any.

            # noqa: DAR101 self
            """
            if name.startswith("_"):
                msg = f"Attribute {name} not found."
                raise VarAttributeError(msg)

            if name == "contains":
                msg = f"Var of type {self._var_type} does not support contains check."
                raise TypeError(msg)
            if name == "reverse":
                msg = "Cannot reverse non-list var."
                raise TypeError(msg)

            if self._var_type is Any:
                raise exceptions.UntypedVarError(
                    self,
                    f"access the attribute '{name}'",
                )

            msg = f"The State var {self._js_expr} of type {self._var_type} has no attribute '{name}' or may have been annotated wrongly."
            raise VarAttributeError(msg)

        def __bool__(self) -> bool:
            """Raise exception if using Var in a boolean context.

            Raises:
                VarTypeError: when attempting to bool-ify the Var.

            # noqa: DAR101 self
            """
            msg = (
                f"Cannot convert Var {str(self)!r} to bool for use with `if`, `and`, `or`, and `not`. "
                "Instead use `rx.cond` and bitwise operators `&` (and), `|` (or), `~` (invert)."
            )
            raise VarTypeError(msg)

        def __iter__(self) -> Any:
            """Raise exception if using Var in an iterable context.

            Raises:
                VarTypeError: when attempting to iterate over the Var.

            # noqa: DAR101 self
            """
            msg = f"Cannot iterate over Var {str(self)!r}. Instead use `rx.foreach`."
            raise VarTypeError(msg)

        def __contains__(self, _: Any) -> Var:
            """Override the 'in' operator to alert the user that it is not supported.

            Raises:
                VarTypeError: the operation is not supported

            # noqa: DAR101 self
            """
            msg = (
                "'in' operator not supported for Var types, use Var.contains() instead."
            )
            raise VarTypeError(msg)


OUTPUT = TypeVar("OUTPUT", bound=Var)

VAR_SUBCLASS = TypeVar("VAR_SUBCLASS", bound=Var)
VAR_INSIDE = TypeVar("VAR_INSIDE")


class ToOperation:
    """A var operation that converts a var to another type."""

    def __getattr__(self, name: str) -> Any:
        """Get an attribute of the var.

        Args:
            name: The name of the attribute.

        Returns:
            The attribute of the var.
        """
        if name == "_js_expr":
            return self._original._js_expr

        from .object import ObjectVar

        if isinstance(self, ObjectVar):
            return ObjectVar.__getattr__(self, name)
        return getattr(self._original, name)

    def __post_init__(self):
        """Post initialization."""
        object.__delattr__(self, "_js_expr")

    def dispatch_value(self, value: Any) -> EventSpec:
        """Show a value for the var converted on the frontend right away.

        Class access to a state var or a computed var returns a converted var,
        so this is how the original var's checks apply: a converted computed
        var keeps its expression and var data, which would pass for a state var.

        Args:
            value: The value to show.

        Returns:
            An event setting the value on the frontend only.
        """
        return self._original.dispatch_value(value)

    def _hash_key(self) -> tuple[Any, ...]:
        """Return the canonical identity of this var.

        Identical to ``Var._hash_key``, but reads the expression straight off
        ``_original``: ``__post_init__`` deletes ``_js_expr``, so the inherited
        version would pay a ``__getattr__`` round trip on every hash.

        Returns:
            A hashable tuple uniquely identifying this var.
        """
        return (self._original._js_expr, self._var_type, self._get_all_var_data())

    def _get_all_var_data(self) -> VarData | None:
        """Get all the var data.

        Returns:
            The var data.
        """
        return VarData.merge(
            self._original._get_all_var_data(),
            self._var_data,
        )

    @classmethod
    def create(
        cls,
        value: Var,
        _var_type: GenericType | None = None,
        _var_data: VarData | None = None,
    ):
        """Create a ToOperation.

        Args:
            value: The value of the var.
            _var_type: The type of the Var.
            _var_data: Additional hooks and imports associated with the Var.

        Returns:
            The ToOperation.
        """
        return cls(
            _js_expr="",  # pyright: ignore [reportCallIssue]
            _var_data=_var_data,  # pyright: ignore [reportCallIssue]
            _var_type=_var_type or cls._default_var_type,  # pyright: ignore [reportCallIssue, reportAttributeAccessIssue]
            _original=value,  # pyright: ignore [reportCallIssue]
        )


def _unsupported_literal_error(value: Any) -> TypeError:
    """Build the error for a value that no LiteralVar supports.

    Args:
        value: The unsupported value.

    Returns:
        The backend var error for a field with no frontend var, else a TypeError.
    """
    if isinstance(value, Field):
        return value._no_frontend_var_error()
    msg = f"Unsupported type {type(value)} for LiteralVar. Tried to create a LiteralVar from {value!r}."
    return TypeError(msg)


class LiteralVar(Var[VAR_TYPE]):
    """Base class for immutable literal vars."""

    def __init_subclass__(cls, **kwargs):
        """Initialize the subclass.

        Args:
            **kwargs: Additional keyword arguments.

        Raises:
            TypeError: If the LiteralVar subclass does not have a corresponding Var subclass.
        """
        super().__init_subclass__(**kwargs)

        bases = cls.__bases__

        bases_normalized = [
            base if isinstance(base, type) else get_origin(base) for base in bases
        ]

        possible_bases = [
            base
            for base in bases_normalized
            if safe_issubclass(base, Var) and base != LiteralVar
        ]

        if not possible_bases:
            msg = f"LiteralVar subclass {cls} must have a base class that is a subclass of Var and not LiteralVar."
            raise TypeError(msg)

        var_subclasses = [
            var_subclass
            for var_subclass in _var_subclasses
            if var_subclass.var_subclass in possible_bases
        ]

        if not var_subclasses:
            msg = f"LiteralVar {cls} must have a base class annotated with `python_types`."
            raise TypeError(msg)

        if len(var_subclasses) != 1:
            msg = f"LiteralVar {cls} must have exactly one base class annotated with `python_types`."
            raise TypeError(msg)

        var_subclass = var_subclasses[0]

        # Remove the old subclass, happens because __init_subclass__ is called twice
        # for each subclass. This is because of __slots__ in dataclasses.
        for var_literal_subclass in list(_var_literal_subclasses):
            if var_literal_subclass[1] is var_subclass:
                _var_literal_subclasses.remove(var_literal_subclass)

        _var_literal_subclasses.append((cls, var_subclass))
        _literal_var_by_type.clear()

    @classmethod
    def _create_literal_var(
        cls,
        value: Any,
        _var_data: VarData | None = None,
    ) -> Var:
        """Create a var from a value.

        Args:
            value: The value to create the var from.
            _var_data: Additional hooks and imports associated with the Var.

        Returns:
            The var.

        Raises:
            BackendVarFormatError: If the value is a field with no frontend var.
            TypeError: If the value is not a supported type for LiteralVar.
        """
        if (literal_subclass := _literal_var_by_type.get(type(value))) is not None:
            return literal_subclass.create(value, _var_data=_var_data)

        if isinstance(value, Var):
            if _var_data is None:
                return value
            return value._replace(merge_var_data=_var_data)

        # Importing these registers the literal classes, which the first lookup needs
        # (EMPTY_VAR_STR is built while base.py is still loading).
        from .object import LiteralObjectVar
        from .sequence import ArrayVar, LiteralStringVar
        from .set import LiteralSetVar  # noqa: F401

        if (literal_subclass := _literal_var_for(value)) is not None:
            return literal_subclass.create(value, _var_data=_var_data)

        if (
            (as_var_method := getattr(value, "_as_var", None)) is not None
            and callable(as_var_method)
            and isinstance((resulting_var := as_var_method()), Var)
        ):
            return resulting_var

        from reflex_base.event import EventHandler
        from reflex_base.utils.format import get_event_handler_parts

        if isinstance(value, EventHandler):
            return Var(_js_expr=".".join(filter(None, get_event_handler_parts(value))))

        serialized_value = serializers.serialize(value)
        if serialized_value is not None:
            if isinstance(serialized_value, Mapping):
                return LiteralObjectVar.create(
                    serialized_value,
                    _var_type=type(value),
                    _var_data=_var_data,
                )
            if isinstance(serialized_value, str):
                return LiteralStringVar.create(
                    serialized_value, _var_type=type(value), _var_data=_var_data
                )
            return LiteralVar.create(serialized_value, _var_data=_var_data)

        if dataclasses.is_dataclass(value) and not isinstance(value, type):
            return LiteralObjectVar.create(
                {
                    k.name: (None if callable(v := getattr(value, k.name)) else v)
                    for k in dataclasses.fields(value)
                },
                _var_type=type(value),
                _var_data=_var_data,
            )

        if isinstance(value, range):
            return ArrayVar.range(value.start, value.stop, value.step)

        raise _unsupported_literal_error(value)

    if not TYPE_CHECKING:
        create = _create_literal_var

    def __post_init__(self):
        """Post-initialize the var."""

    @classmethod
    def _get_all_var_data_without_creating_var(
        cls,
        value: Any,
    ) -> VarData | None:
        return cls.create(value)._get_all_var_data()

    @classmethod
    def _get_all_var_data_without_creating_var_dispatch(
        cls,
        value: Any,
    ) -> VarData | None:
        """Get all the var data without creating a var.

        Args:
            value: The value to get the var data from.

        Returns:
            The var data or None.

        Raises:
            BackendVarFormatError: If the value is a field with no frontend var.
            TypeError: If the value is not a supported type for LiteralVar.
        """
        from .object import LiteralObjectVar
        from .sequence import LiteralStringVar

        if isinstance(value, Var):
            return value._get_all_var_data()

        if (literal_subclass := _literal_var_for(value)) is not None:
            return literal_subclass._get_all_var_data_without_creating_var(value)

        if (
            (as_var_method := getattr(value, "_as_var", None)) is not None
            and callable(as_var_method)
            and isinstance((resulting_var := as_var_method()), Var)
        ):
            return resulting_var._get_all_var_data()

        from reflex_base.event import EventHandler
        from reflex_base.utils.format import get_event_handler_parts

        if isinstance(value, EventHandler):
            return Var(
                _js_expr=".".join(filter(None, get_event_handler_parts(value)))
            )._get_all_var_data()

        serialized_value = serializers.serialize(value)
        if serialized_value is not None:
            if isinstance(serialized_value, Mapping):
                return LiteralObjectVar._get_all_var_data_without_creating_var(
                    serialized_value
                )
            if isinstance(serialized_value, str):
                return LiteralStringVar._get_all_var_data_without_creating_var(
                    serialized_value
                )
            return LiteralVar._get_all_var_data_without_creating_var_dispatch(
                serialized_value
            )

        if dataclasses.is_dataclass(value) and not isinstance(value, type):
            return LiteralObjectVar._get_all_var_data_without_creating_var({
                k.name: (None if callable(v := getattr(value, k.name)) else v)
                for k in dataclasses.fields(value)
            })

        if isinstance(value, range):
            return None

        raise _unsupported_literal_error(value)

    @property
    def _var_value(self) -> Any:
        msg = "LiteralVar subclasses must implement the _var_value property."
        raise NotImplementedError(msg)

    def json(self) -> str:
        """Serialize the var to a JSON string.

        Raises:
            NotImplementedError: If the method is not implemented.
        """
        msg = "LiteralVar subclasses must implement the json method."
        raise NotImplementedError(msg)


@serializers.serializer
def serialize_literal(value: LiteralVar):
    """Serialize a Literal type.

    Args:
        value: The Literal to serialize.

    Returns:
        The serialized Literal.
    """
    return value._var_value


def get_python_literal(value: LiteralVar | Any) -> Any | None:
    """Get the Python literal value.

    Args:
        value: The value to get the Python literal value of.

    Returns:
        The Python literal value.
    """
    if isinstance(value, LiteralVar):
        return value._var_value
    if isinstance(value, Var):
        return None
    return value


P = ParamSpec("P")
T = TypeVar("T")


# NoReturn is used to match CustomVarOperationReturn with no type hint.
@overload
def var_operation(  # pyright: ignore [reportOverlappingOverload]
    func: Callable[P, CustomVarOperationReturn[NoReturn]],
) -> Callable[P, Var]: ...


@overload
def var_operation(
    func: Callable[P, CustomVarOperationReturn[None]],
) -> Callable[P, NoneVar]: ...


@overload
def var_operation(  # pyright: ignore [reportOverlappingOverload]
    func: Callable[P, CustomVarOperationReturn[bool]]
    | Callable[P, CustomVarOperationReturn[bool | None]],
) -> Callable[P, BooleanVar]: ...


NUMBER_T = TypeVar("NUMBER_T", int, float, int | float)


@overload
def var_operation(
    func: Callable[P, CustomVarOperationReturn[NUMBER_T]]
    | Callable[P, CustomVarOperationReturn[NUMBER_T | None]],
) -> Callable[P, NumberVar[NUMBER_T]]: ...


@overload
def var_operation(
    func: Callable[P, CustomVarOperationReturn[str]]
    | Callable[P, CustomVarOperationReturn[str | None]],
) -> Callable[P, StringVar]: ...


LIST_T = TypeVar("LIST_T", bound=Sequence)


@overload
def var_operation(
    func: Callable[P, CustomVarOperationReturn[LIST_T]]
    | Callable[P, CustomVarOperationReturn[LIST_T | None]],
) -> Callable[P, ArrayVar[LIST_T]]: ...


@overload
def var_operation(
    func: Callable[P, CustomVarOperationReturn[SET_TYPE]]
    | Callable[P, CustomVarOperationReturn[SET_TYPE | None]],
) -> Callable[P, SetVar[SET_TYPE]]: ...


OBJECT_TYPE = TypeVar("OBJECT_TYPE", bound=Mapping)


@overload
def var_operation(
    func: Callable[P, CustomVarOperationReturn[OBJECT_TYPE]]
    | Callable[P, CustomVarOperationReturn[OBJECT_TYPE | None]],
) -> Callable[P, ObjectVar[OBJECT_TYPE]]: ...


@overload
def var_operation(
    func: Callable[P, CustomVarOperationReturn[T]]
    | Callable[P, CustomVarOperationReturn[T | None]],
) -> Callable[P, Var[T]]: ...


def var_operation(  # pyright: ignore [reportInconsistentOverload]
    func: Callable[P, CustomVarOperationReturn[T]],
) -> Callable[P, Var[T]]:
    """Decorator for creating a var operation.

    Example:
    ```python
    @var_operation
    def add(a: NumberVar, b: NumberVar):
        return custom_var_operation(f"{a} + {b}")
    ```

    Args:
        func: The function to decorate.

    Returns:
        The decorated function.
    """
    func_args = list(inspect.signature(func).parameters)

    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> Var[T]:
        args_vars = [
            arg if isinstance(arg, Var) else LiteralVar.create(arg) for arg in args
        ]
        op_args = tuple(zip(func_args, args_vars))  # noqa: B905  (strict=False costs a kwargs dict per call)
        kwargs_vars: dict[str, Var] = {}
        if kwargs:
            kwargs_vars = {
                key: value if isinstance(value, Var) else LiteralVar.create(value)
                for key, value in kwargs.items()
            }
            op_args += tuple(kwargs_vars.items())

        return CustomVarOperation.create(
            name=func.__name__,
            args=op_args,
            return_var=func(*args_vars, **kwargs_vars),  # pyright: ignore [reportCallIssue, reportReturnType]
        ).guess_type()

    return wrapper


def figure_out_type(value: Any) -> types.GenericType:
    """Figure out the type of the value.

    Args:
        value: The value to figure out the type of.

    Returns:
        The type of the value.
    """
    if isinstance(value, (list, set, frozenset, tuple, Mapping, Var)):
        if isinstance(value, Var):
            return value._var_type
        if has_args(value_type := type(value)):
            return value_type
        if isinstance(value, list):
            if not value:
                return Sequence[NoReturn]
            return Sequence[unionize(*{figure_out_type(v) for v in value[:100]})]
        if isinstance(value, (set, frozenset)):
            element_type = unionize(*{figure_out_type(v) for v in value})
            if isinstance(value, frozenset):
                return frozenset[element_type]
            return set[element_type]
        if isinstance(value, tuple):
            if not value:
                return tuple[NoReturn, ...]
            if len(value) <= 5:
                return tuple[tuple(figure_out_type(v) for v in value)]
            return tuple[unionize(*{figure_out_type(v) for v in value[:100]}), ...]
        if isinstance(value, Mapping):
            if not value:
                return Mapping[NoReturn, NoReturn]
            return Mapping[
                unionize(*{figure_out_type(k) for k in islice(value.keys(), 100)}),
                unionize(*{figure_out_type(v) for v in islice(value.values(), 100)}),
            ]
    return type(value)


def _infer_field_type(default: Any) -> types.GenericType:
    """Infer the type of an unannotated field from its default.

    An empty container says nothing about its elements, so the field takes the
    bare container type and accepts any contents.

    Args:
        default: The default value of the field.

    Returns:
        The type of the field.
    """
    type_ = figure_out_type(default)
    if isinstance(default, (list, tuple, Mapping)) and not default:
        return get_origin(type_) or type_
    return type_


GLOBAL_CACHE = {}


class cached_property:  # noqa: N801
    """A cached property that caches the result of the function."""

    def __init__(self, func: Callable):
        """Initialize the cached_property.

        Args:
            func: The function to cache.
        """
        self._func = func
        self._attrname = None

    def __set_name__(self, owner: Any, name: str):
        """Set the name of the cached property.

        Args:
            owner: The owner of the cached property.
            name: The name of the cached property.

        Raises:
            TypeError: If the cached property is assigned to two different names.
        """
        if self._attrname is None:
            self._attrname = name
            self._cached_field_name = "_reflex_cache_" + name

            # One __del__ per owner covers the cached properties of its bases too,
            # rather than a chain with one link per property.
            previous_del = getattr(owner, "__del__", None)
            cached_field_names = (
                *getattr(previous_del, "cached_field_names", ()),
                self._cached_field_name,
            )
            original_del = getattr(previous_del, "original_del", previous_del)

            def delete_properties(this: Any):
                """Delete the cached properties.

                Args:
                    this: The object to delete the cached properties from.
                """
                cache_keys = this.__dict__
                for cached_field_name in cached_field_names:
                    if (unique_id := cache_keys.get(cached_field_name)) is not None:
                        GLOBAL_CACHE.pop(unique_id, None)

                if original_del is not None:
                    original_del(this)

            delete_properties.cached_field_names = cached_field_names  # pyright: ignore [reportFunctionMemberAccess]
            delete_properties.original_del = original_del  # pyright: ignore [reportFunctionMemberAccess]
            owner.__del__ = delete_properties

        elif name != self._attrname:
            msg = (
                "Cannot assign the same cached_property to two different names "
                f"({self._attrname!r} and {name!r})."
            )
            raise TypeError(msg)

    def __get__(self, instance: Any, owner: type | None = None):
        """Get the cached property.

        Args:
            instance: The instance to get the cached property from.
            owner: The owner of the cached property.

        Returns:
            The cached property.

        Raises:
            TypeError: If the class does not have __set_name__.
            ReflexRuntimeError: If computing the property raises an AttributeError.
        """
        if self._attrname is None:
            msg = "Cannot use cached_property on a class without __set_name__."
            raise TypeError(msg)
        cached_field_name = self._cached_field_name
        try:
            unique_id = object.__getattribute__(instance, cached_field_name)
        except AttributeError:
            unique_id = object()
            object.__setattr__(instance, cached_field_name, unique_id)
        if unique_id not in GLOBAL_CACHE:
            try:
                GLOBAL_CACHE[unique_id] = self._func(instance)
            except AttributeError as err:
                # CPython would swallow an AttributeError here and fall back to __getattr__
                msg = (
                    f"Computing cached property {type(instance).__name__}."
                    f"{self._attrname} raised {type(err).__name__}: {err}"
                )
                raise ReflexRuntimeError(msg) from err
        return GLOBAL_CACHE[unique_id]


cached_property_no_lock = cached_property


class VarProtocol(Protocol):
    """A protocol for Var."""

    __dataclass_fields__: ClassVar[dict[str, dataclasses.Field[Any]]]

    @property
    def _js_expr(self) -> str: ...

    @property
    def _var_type(self) -> types.GenericType: ...

    @property
    def _var_data(self) -> VarData: ...


class CachedVarOperation:
    """Base class for cached var operations to lower boilerplate code."""

    def __post_init__(self):
        """Post-initialize the CachedVarOperation."""
        object.__delattr__(self, "_js_expr")

    def __getattr__(self, name: str) -> Any:
        """Get an attribute of the var.

        Args:
            name: The name of the attribute.

        Returns:
            The attribute.
        """
        if name == "_js_expr":
            return self._cached_var_name

        parent_classes = inspect.getmro(type(self))

        next_class = parent_classes[parent_classes.index(CachedVarOperation) + 1]

        return next_class.__getattr__(self, name)

    def _get_all_var_data(self) -> VarData | None:
        """Get all VarData associated with the Var.

        Returns:
            The VarData of the components and all of its children.
        """
        return self._cached_get_all_var_data

    @cached_property_no_lock
    def _cached_get_all_var_data(self: VarProtocol) -> VarData | None:
        """Get the cached VarData.

        Returns:
            The cached VarData.
        """
        return VarData.merge(
            *(
                value._get_all_var_data() if isinstance(value, Var) else None
                for value in (
                    getattr(self, field.name) for field in dataclasses.fields(self)
                )
            ),
            self._var_data,
        )


_DEEP_EQUAL_IMPORT: ImportDict = {
    "lodash.isequal@4.5.0": [ImportVar(tag="isEqual", is_default=True)],
}


@var_operation
def deep_equal_operation(lhs: Var | Any, rhs: Var | Any):
    """Compare two frontend values by nested structure.

    Args:
        lhs: The left-hand value.
        rhs: The right-hand value.

    Returns:
        Whether the values are structurally equal.
    """
    return var_operation_return(
        js_expression=f"isEqual({lhs!s}, {rhs!s})",
        var_type=bool,
        var_data=VarData(imports=_DEEP_EQUAL_IMPORT),
    )


_PY_AND_IMPORT: ImportDict = {
    f"$/{constants.Dirs.STATE_PATH}": [ImportVar(tag="pyAnd")],
}

_PY_OR_IMPORT: ImportDict = {
    f"$/{constants.Dirs.STATE_PATH}": [ImportVar(tag="pyOr")],
}


def and_operation(
    a: Var[VAR_TYPE] | Any, b: Var[OTHER_VAR_TYPE] | Any
) -> Var[VAR_TYPE | OTHER_VAR_TYPE]:
    """Perform a logical AND operation on two variables.

    Args:
        a: The first variable.
        b: The second variable.

    Returns:
        The result of the logical AND operation.
    """
    return _and_operation(a, b)


@var_operation
def _and_operation(a: Var, b: Var):
    """Perform a logical AND operation on two variables.

    Args:
        a: The first variable.
        b: The second variable.

    Returns:
        The result of the logical AND operation.
    """
    return var_operation_return(
        js_expression=f"pyAnd({a!s}, () => ({b!s}))",
        var_type=unionize(a._var_type, b._var_type),
        var_data=VarData(imports=_PY_AND_IMPORT),
    )


def or_operation(
    a: Var[VAR_TYPE] | Any, b: Var[OTHER_VAR_TYPE] | Any
) -> Var[VAR_TYPE | OTHER_VAR_TYPE]:
    """Perform a logical OR operation on two variables.

    Args:
        a: The first variable.
        b: The second variable.

    Returns:
        The result of the logical OR operation.
    """
    return _or_operation(a, b)


@var_operation
def _or_operation(a: Var, b: Var):
    """Perform a logical OR operation on two variables.

    Args:
        a: The first variable.
        b: The second variable.

    Returns:
        The result of the logical OR operation.
    """
    return var_operation_return(
        js_expression=f"pyOr({a!s}, () => ({b!s}))",
        var_type=unionize(a._var_type, b._var_type),
        var_data=VarData(imports=_PY_OR_IMPORT),
    )


RETURN_TYPE = TypeVar("RETURN_TYPE")

DICT_KEY = TypeVar("DICT_KEY")
DICT_VAL = TypeVar("DICT_VAL")

LIST_INSIDE = TypeVar("LIST_INSIDE")


class FakeComputedVarBaseClass(property):
    """A fake base class for ComputedVar to avoid inheriting from property."""

    __pydantic_run_validation__ = False


# Marker for a value that has no delta key. Compared by identity and never stored
# on a state instance, so it is safe from serialization round trips.
_UNKEYABLE_VALUE: Final = object()

# Marker for a computed var without a cached value. Private, so unlike
# `dataclasses.MISSING` no computed value can be it.
_NOT_CACHED: Final = object()

# Types whose instances are immutable and cheap to compare directly. float is
# deliberately absent: NaN is not equal to itself, so floats are keyed by their
# serialized form instead of comparing equal to nothing forever.
_ATOMIC_DELTA_VALUE_TYPES: Final = frozenset({str, int, bool, type(None)})

# Size of the digest used to key non-atomic delta values.
_DELTA_VALUE_DIGEST_SIZE: Final = 16


def _delta_value_key(value: Any) -> Any:
    """Get a comparable, alias-free key for a value going into a delta.

    Immutable scalars are keyed by themselves, paired with their type so that
    Python-equal but JSON-distinct values (``1`` and ``True``) do not collide.
    Everything else is keyed by a digest of its serialized form: that is exactly
    what the client receives, so a value without a registered serializer keys by
    the ``null`` the client would get, it cannot be invalidated by a later
    in-place mutation of the value, and it stays small no matter how big the
    value is.

    Args:
        value: The value to key.

    Returns:
        The key, or ``_UNKEYABLE_VALUE`` if the value cannot be serialized.
    """
    value_type = type(value)
    if value_type in _ATOMIC_DELTA_VALUE_TYPES:
        return (value_type, value)
    try:
        return hashlib.blake2b(
            json_dumps(value).encode(), digest_size=_DELTA_VALUE_DIGEST_SIZE
        ).digest()
    except Exception:
        return _UNKEYABLE_VALUE


@functools.cache
def _type_check_depth() -> int:
    """Get how many container levels state var type checks look into.

    The checks only log an error, so production mode checks just the outer type
    instead of walking every element. Reading the environment costs more than
    the check it would skip, so the mode is resolved once and re-resolved when
    ``environment.REFLEX_ENV_MODE.set`` changes it.

    Returns:
        The ``nested`` depth to pass to ``_isinstance``.
    """
    return 0 if environment.REFLEX_ENV_MODE.get() == constants.Env.PROD else 1


_on_env_var_set(environment.REFLEX_ENV_MODE.name, _type_check_depth.cache_clear)


def is_computed_var(obj: Any) -> TypeGuard[ComputedVar]:
    """Check if the object is a ComputedVar.

    Args:
        obj: The object to check.

    Returns:
        Whether the object is a ComputedVar.
    """
    return isinstance(obj, FakeComputedVarBaseClass)


# Set while the initial state dict is built, where a computed var read by another
# one yields its initial value instead of running its getter. Holds the values
# computed from initial values (tasks for async computed vars), keyed by state
# instance id and cache attribute, which are kept out of the instance caches.
_initial_dict_cache: contextvars.ContextVar[dict[tuple[int, str], Any] | None] = (
    contextvars.ContextVar("_initial_dict_cache", default=None)
)


@dataclasses.dataclass(
    eq=False,
    frozen=True,
    slots=True,
)
class ComputedVar(Var[RETURN_TYPE]):
    """A field with computed getters."""

    # Whether to track dependencies and cache computed values
    _cache: bool = dataclasses.field(default=False)

    # Whether the computed var is a backend var
    _backend: bool = dataclasses.field(default=False)

    # The initial value of the computed var
    _initial_value: RETURN_TYPE | types.Unset = dataclasses.field(default=types.Unset())

    # Explicit var dependencies to track
    _static_deps: dict[str | None, set[str]] = dataclasses.field(default_factory=dict)

    # Whether var dependencies should be auto-determined
    _auto_deps: bool = dataclasses.field(default=True)

    # Interval at which the computed var should be updated
    _update_interval: datetime.timedelta | None = dataclasses.field(default=None)

    _fget: Callable[[BaseState], RETURN_TYPE] = dataclasses.field(
        default_factory=lambda: lambda _: None
    )  # pyright: ignore [reportAssignmentType]

    _name: str = dataclasses.field(default="")

    # The state class the computed var is bound to, set by __set_name__.
    _owner = None

    def __init__(
        self,
        fget: Callable[[BASE_STATE], RETURN_TYPE],
        initial_value: RETURN_TYPE | types.Unset = types.Unset(),
        cache: bool = True,
        deps: list[str | Var] | None = None,
        auto_deps: bool = True,
        interval: int | datetime.timedelta | None = None,
        backend: bool | None = None,
        **kwargs,
    ):
        """Initialize a ComputedVar.

        Args:
            fget: The getter function.
            initial_value: The initial value of the computed var.
            cache: Whether to cache the computed value.
            deps: Explicit var dependencies to track.
            auto_deps: Whether var dependencies should be auto-determined.
            interval: Interval at which the computed var should be updated.
            backend: Whether the computed var is a backend var.
            **kwargs: additional attributes to set on the instance

        Raises:
            TypeError: If the computed var dependencies are not Var instances or var names.
            UntypedComputedVarError: If the computed var is untyped.
        """
        hint = kwargs.pop("return_type", None) or get_type_hints(fget).get(
            "return", Any
        )

        if hint is Any:
            raise UntypedComputedVarError(var_name=fget.__name__)
        is_using_fget_name = "_js_expr" not in kwargs
        js_expr = kwargs.pop("_js_expr", fget.__name__ + FIELD_MARKER)
        kwargs.setdefault("_var_type", hint)

        Var.__init__(
            self,
            _js_expr=js_expr,
            _var_type=kwargs.pop("_var_type"),
            _var_data=kwargs.pop(
                "_var_data",
                VarData(field_name=fget.__name__) if is_using_fget_name else None,
            ),
        )

        if kwargs:
            msg = f"Unexpected keyword arguments: {tuple(kwargs)}"
            raise TypeError(msg)

        if backend is None:
            backend = fget.__name__.startswith("_")

        object.__setattr__(self, "_backend", backend)
        object.__setattr__(self, "_initial_value", initial_value)
        object.__setattr__(self, "_cache", cache)
        object.__setattr__(self, "_name", fget.__name__)

        if isinstance(interval, int):
            interval = datetime.timedelta(seconds=interval)

        object.__setattr__(self, "_update_interval", interval)

        object.__setattr__(
            self,
            "_static_deps",
            self._calculate_static_deps(deps),
        )
        object.__setattr__(self, "_auto_deps", auto_deps)

        object.__setattr__(self, "_fget", fget)

    def _calculate_static_deps(
        self,
        deps: list[str | Var] | dict[str | None, set[str]] | None = None,
    ) -> dict[str | None, set[str]]:
        """Calculate the static dependencies of the computed var from user input or existing dependencies.

        Args:
            deps: The user input dependencies or existing dependencies.

        Returns:
            The static dependencies.
        """
        if isinstance(deps, dict):
            # Assume a dict is coming from _replace, so no special processing.
            return deps
        static_deps = {}
        if deps is not None:
            for dep in deps:
                static_deps = self._add_static_dep(dep, static_deps)
        return static_deps

    def _add_static_dep(
        self, dep: str | Var, deps: dict[str | None, set[str]] | None = None
    ) -> dict[str | None, set[str]]:
        """Add a static dependency to the computed var or existing dependency set.

        Args:
            dep: The dependency to add.
            deps: The existing dependency set.

        Returns:
            The updated dependency set.

        Raises:
            TypeError: If the computed var dependencies are not Var instances or var names.
        """
        if deps is None:
            deps = self._static_deps
        if isinstance(dep, Var):
            if (all_var_data := dep._get_all_var_data()) is not None:
                # A composite Var names every state field it is built from, in
                # each state that owns them.
                field_dependencies = all_var_data.field_dependencies
                if field_dependencies:
                    for state_name, field_names in field_dependencies.items():
                        deps.setdefault(state_name or None, set()).update(field_names)
                else:
                    deps.setdefault(None, set())
            else:
                deps.setdefault(None, set()).add(dep._js_expr)
        elif isinstance(dep, str) and dep != "":
            deps.setdefault(None, set()).add(dep)
        else:
            msg = "ComputedVar dependencies must be Var instances or var names (non-empty strings)."
            raise TypeError(msg)
        return deps

    @override
    def dispatch_value(self, value: Any) -> NoReturn:
        """Refuse to show a value for a computed var on the frontend.

        Only the backend computes the var: a dispatched value would stay until a
        var it depends on changes, and nothing else could replace it.

        Args:
            value: The value to show.

        Raises:
            TypeError: Always.
        """
        msg = f"`dispatch_value` cannot show a value for the computed var {self!s}: only the backend computes it."
        raise TypeError(msg)

    @override
    def _replace(
        self,
        merge_var_data: VarData | None = None,
        **kwargs: Any,
    ) -> Self:
        """Replace the attributes of the ComputedVar.

        Args:
            merge_var_data: VarData to merge into the existing VarData.
            **kwargs: Var fields to update.

        Returns:
            The new ComputedVar instance.

        Raises:
            TypeError: If kwargs contains keys that are not allowed.
        """
        if "deps" in kwargs:
            kwargs["deps"] = self._calculate_static_deps(kwargs["deps"])
        field_values = {
            "fget": kwargs.pop("fget", self._fget),
            "initial_value": kwargs.pop("initial_value", self._initial_value),
            "cache": kwargs.pop("cache", self._cache),
            "deps": kwargs.pop("deps", copy.copy(self._static_deps)),
            "auto_deps": kwargs.pop("auto_deps", self._auto_deps),
            "interval": kwargs.pop("interval", self._update_interval),
            "backend": kwargs.pop("backend", self._backend),
            "_js_expr": kwargs.pop("_js_expr", self._js_expr),
            "_var_type": kwargs.pop("_var_type", self._var_type),
            "_var_data": kwargs.pop(
                "_var_data", VarData.merge(self._var_data, merge_var_data)
            ),
            "return_type": kwargs.pop("return_type", self._var_type),
        }

        if kwargs:
            unexpected_kwargs = ", ".join(kwargs.keys())
            msg = f"Unexpected keyword arguments: {unexpected_kwargs}"
            raise TypeError(msg)

        return type(self)(**field_values)

    @functools.cached_property
    def _cache_attr(self) -> str:
        """The attribute used to cache the value on the instance.

        Returns:
            An attribute name.
        """
        return f"__cached_{self._js_expr}"

    @functools.cached_property
    def _last_updated_attr(self) -> str:
        """The attribute used to store the last updated timestamp.

        Returns:
            An attribute name.
        """
        return f"__last_updated_{self._js_expr}"

    @functools.cached_property
    def _last_delta_key_attr(self) -> str:
        """The attribute used to store the key of the last value sent in a delta.

        Returns:
            An attribute name.
        """
        return f"__last_delta_{self._js_expr}"

    def _pending_delta_record(
        self, instance: StateNode, value: Any, token: str
    ) -> tuple[str, tuple[str, Any] | None] | None:
        """Decide whether the value an uncached var contributes has to be sent.

        Uncached vars are recomputed for every delta, but recomputing does not
        imply the value changed. Keeping a key for the last value that was sent
        to the client allows an unchanged value to be omitted from the delta,
        avoiding a needless re-render on the frontend.

        The client token is recorded alongside the key because a single state
        instance can serve several clients (linked shared states): a value that
        was already sent to one client still has to be sent to the others.

        Nothing is written here: only the caller knows which of the values it
        computes survive into the delta the client actually receives, and a
        value that a downstream filter withholds still has to be sent later.

        Args:
            instance: The state instance that the computed var is attached to.
            value: The freshly computed value.
            token: The client token the delta is being produced for.

        Returns:
            None when the value matches the last one recorded as sent and can
            be left out of the delta, otherwise the instance attribute holding
            the record and what to store in it once the value has been
            delivered -- None there for a value that cannot be compared, whose
            record has to be dropped instead.
        """
        attr = self._last_delta_key_attr
        key = _delta_value_key(value)
        if key is _UNKEYABLE_VALUE:
            # The value can never be compared, so it always has to be sent.
            return attr, None
        recorded = (token, key)
        if getattr(instance, attr, None) == recorded:
            return None
        return attr, recorded

    def needs_update(self, instance: StateNode) -> bool:
        """Check if the computed var needs to be updated.

        Args:
            instance: The state instance that the computed var is attached to.

        Returns:
            True if the computed var needs to be updated, False otherwise.
        """
        if self._update_interval is None:
            return False
        last_updated = getattr(instance, self._last_updated_attr, None)
        if last_updated is None:
            return True
        return datetime.datetime.now() - last_updated > self._update_interval

    @overload
    def __get__(
        self: ComputedVar[bool],
        instance: None,
        owner: type,
    ) -> BooleanVar: ...

    @overload
    def __get__(
        self: ComputedVar[int] | ComputedVar[float],
        instance: None,
        owner: type,
    ) -> NumberVar: ...

    @overload
    def __get__(
        self: ComputedVar[str],
        instance: None,
        owner: type,
    ) -> StringVar: ...

    @overload
    def __get__(
        self: ComputedVar[MAPPING_TYPE],
        instance: None,
        owner: type,
    ) -> ObjectVar[MAPPING_TYPE]: ...

    @overload
    def __get__(
        self: ComputedVar[list[LIST_INSIDE]] | ComputedVar[list[LIST_INSIDE] | None],
        instance: None,
        owner: type,
    ) -> ArrayVar[list[LIST_INSIDE]]: ...

    @overload
    def __get__(
        self: ComputedVar[tuple[LIST_INSIDE, ...]]
        | ComputedVar[tuple[LIST_INSIDE, ...] | None],
        instance: None,
        owner: type,
    ) -> ArrayVar[tuple[LIST_INSIDE, ...]]: ...

    @overload
    def __get__(
        self: ComputedVar[set[LIST_INSIDE]] | ComputedVar[set[LIST_INSIDE] | None],
        instance: None,
        owner: type,
    ) -> SetVar[set[LIST_INSIDE]]: ...

    @overload
    def __get__(
        self: ComputedVar[frozenset[LIST_INSIDE]]
        | ComputedVar[frozenset[LIST_INSIDE] | None],
        instance: None,
        owner: type,
    ) -> SetVar[frozenset[LIST_INSIDE]]: ...

    @overload
    def __get__(
        self: ComputedVar[SQLA_TYPE],
        instance: None,
        owner: type,
    ) -> ObjectVar[SQLA_TYPE]: ...

    if TYPE_CHECKING:

        @overload
        def __get__(
            self: ComputedVar[DATACLASS_TYPE], instance: None, owner: Any
        ) -> ObjectVar[DATACLASS_TYPE]: ...

    @overload
    def __get__(self, instance: None, owner: type) -> ComputedVar[RETURN_TYPE]: ...

    @overload
    def __get__(self, instance: BaseState, owner: type) -> RETURN_TYPE: ...

    def __get__(self, instance: Any, owner: type):
        """Get the ComputedVar value.

        If the value is already cached on the instance, return the cached value.

        Args:
            instance: the instance of the class accessing this computed var.
            owner: the class that this descriptor is attached to.

        Returns:
            The value of the var for the given instance.
        """
        if instance is None:
            state_where_defined = self._owner or owner

            field_name = (
                format_state_name(state_where_defined.get_full_name())
                + "."
                + self._js_expr
            )

            return dispatch(
                field_name,
                var_data=VarData.from_state(state_where_defined, self._name),
                result_var_type=self._var_type,
                existing_var=self,
            )

        owner_cls = self._owner
        if owner_cls is not None and type(instance) is not owner_cls:
            if self._recombined_by(instance):
                return self._recombined_value(instance)
            instance = _owner_state(instance, owner_cls)
        if not self._cache:
            if (initial_cache := _initial_dict_cache.get()) is not None:
                return self._initial_dict_value(instance, initial_cache)
            value = self.fget(instance)
            self._check_deprecated_return_type(instance, value)
            return value

        # handle caching
        cache = instance.__dict__
        cache_attr = self._cache_attr
        value = cache.get(cache_attr, _NOT_CACHED)
        if value is _NOT_CACHED or (
            self._update_interval is not None and self.needs_update(instance)
        ):
            if (initial_cache := _initial_dict_cache.get()) is not None:
                # A value derived from initial values must not reach the cache.
                return self._initial_dict_value(instance, initial_cache)
            # Set cache attr on state instance.
            value = cache[cache_attr] = self.fget(instance)
            # Ensure the computed var gets serialized to redis.
            instance._was_touched = True
            if self._update_interval is not None:
                # Only needs_update reads the last updated timestamp.
                cache[self._last_updated_attr] = datetime.datetime.now()
            self._check_deprecated_return_type(instance, value)
        return value

    def _initial_dict_value(
        self, instance: BaseState, initial_cache: dict[tuple[int, str], Any]
    ) -> RETURN_TYPE:
        """Get the value of a computed var while the initial state dict is built.

        Args:
            instance: The instance of the owning state.
            initial_cache: The values already computed for the initial dict.

        Returns:
            A copy of the initial value if one was given, otherwise the value
            computed from initial values; either is made once per build.
        """
        key = (id(instance), self._cache_attr)
        value = initial_cache.get(key, _NOT_CACHED)
        if value is _NOT_CACHED:
            if not isinstance(initial_value := self._initial_value, types.Unset):
                # A copy, so a getter that mutates it leaves the default intact.
                value = copy.deepcopy(cast("RETURN_TYPE", initial_value))
            else:
                value = self.fget(instance)
                self._check_deprecated_return_type(instance, value)
            initial_cache[key] = value
        return value

    def __set_name__(self, owner: type[BaseState], name: str) -> None:
        """Bind the computed var to the state class it is assigned to.

        Args:
            owner: The state class.
            name: The attribute name.
        """
        object.__setattr__(self, "_owner", owner)

    def _recombined_by(self, instance: BaseState) -> bool:
        """Whether the state of an instance owns its own copy of this var.

        A state listing a mixin of its parent state again owns the mixin's
        members, so its copy reaches the parent state's var only through
        ``super()``.

        Args:
            instance: The state instance the var was accessed on.

        Returns:
            True if this var is an ancestor's copy or override of a member the
            instance's state owns again.
        """
        return _recombines(type(instance), self._name, self._owner)

    def _recombined_value(self, instance: BaseState) -> Any:
        """Compute this var for a state owning its own copy of it.

        The copy caches the value it builds from this one, so this one is not
        cached.

        Args:
            instance: The state instance owning the copy.

        Returns:
            The value computed on the instance, or a copy of the initial value
            while the initial state dict is built.
        """
        if _initial_dict_cache.get() is not None and not isinstance(
            initial_value := self._initial_value, types.Unset
        ):
            return copy.deepcopy(initial_value)
        return self.fget(instance)

    def _owner_instance(self, instance: BaseState) -> BaseState:
        """Get the instance of the owning state, which caches the value.

        Args:
            instance: The state instance the computed var was accessed on.

        Returns:
            ``instance`` or its ancestor instance of the owning state class.
        """
        owner = self._owner
        if owner is None or type(instance) is owner:
            return instance
        return _owner_state(instance, owner)

    @functools.cached_property
    def _plain_types(self) -> frozenset[Any]:
        """The classes whose instances match the return type without the full type check.

        Returns:
            The classes that take no arguments in the return type, or in the members of a union.
        """
        return _plain_types_of(self._var_type)

    def _check_deprecated_return_type(self, instance: BaseState, value: Any) -> None:
        """Log an error if a computed value does not match the return type.

        Args:
            instance: The state instance the value was computed for.
            value: The computed value.
        """
        if type(value) not in self._plain_types and not _isinstance(
            value, self._var_type, nested=_type_check_depth(), treat_var_as_type=False
        ):
            logger.error(
                f"Computed var '{type(instance).__name__}.{self._name}' must return"
                f" a value of type '{self._var_type}', got '{value!s}' of type {type(value)}."
            )

    def _deps(
        self,
        objclass: type[BaseState],
        obj: FunctionType | CodeType | None = None,
    ) -> dict[str, set[str]]:
        """Determine var dependencies of this ComputedVar.

        Save references to attributes accessed on "self" or other fetched states.

        Recursively called when the function makes a method call on "self" or
        define comprehensions or nested functions that may reference "self".

        Args:
            objclass: the class obj this ComputedVar is attached to.
            obj: the object to disassemble (defaults to the fget function).

        Returns:
            A dictionary mapping state names to the set of variable names
            accessed by the given obj.
        """
        return self._analyze_deps(objclass, obj)[0]

    def _dep_analysis(
        self,
        objclass: type[BaseState],
        obj: FunctionType | CodeType | None = None,
    ) -> tuple[dict[str, set[str]], frozenset[str] | None]:
        """Determine var dependencies, and the names a new var could change them by.

        Args:
            objclass: the class obj this ComputedVar is attached to.
            obj: the object to disassemble (defaults to the fget function).

        Returns:
            The dependencies as ``_deps`` returns them, and the names a new var
            could rebind, including explicit dependencies and lookups that
            found nothing, a property or a method. None indicates analysis failed.
        """
        if obj is None and type(self)._deps is not ComputedVar._deps:
            # A subclass overrides _deps() to redirect analysis, e.g. from a
            # wrapper getter to the wrapped builder function. Dispatch
            # through the override so its dependencies are registered; the
            # rebindable names are unknown, so report None to re-analyze
            # whenever vars are added. Overrides delegating back to
            # super()._deps() land in _analyze_deps, not here, so this
            # dispatch cannot recurse.
            return self._deps(objclass=objclass), None
        return self._analyze_deps(objclass, obj)

    def _analyze_deps(
        self,
        objclass: type[BaseState],
        obj: FunctionType | CodeType | None = None,
    ) -> tuple[dict[str, set[str]], frozenset[str] | None]:
        """Analyze var dependencies without dispatching to ``_deps`` overrides.

        Args:
            objclass: the class obj this ComputedVar is attached to.
            obj: the object to disassemble (defaults to the fget function).

        Returns:
            The dependencies and rebindable names, as ``_dep_analysis``
            returns them.
        """
        from .dep_tracking import DependencyTracker

        d = {}
        if self._static_deps:
            # The tracker adds inferred dependencies to these sets in place.
            d.update(
                (state, names.copy()) for state, names in self._static_deps.items()
            )
            # None is a placeholder for the current state class.
            if None in d:
                d[objclass.get_full_name()] = d.pop(None)

        # A new inherited var can change which state owns an explicit dependency.
        static_names = frozenset[str]().union(*d.values())
        if not self._auto_deps:
            return d, static_names

        if obj is None:
            fget = self._fget
            if fget is not None:
                obj = cast(FunctionType, fget)
            else:
                return d, static_names

        try:
            tracker = DependencyTracker(func=obj, state_cls=objclass, dependencies=d)
        except Exception as e:
            logger.warning(
                "Failed to automatically determine dependencies for computed var "
                f"{objclass.__name__}.{self._name}: {e}. "
                "Set auto_deps=False and provide accurate deps=['var1', 'var2'] to suppress this warning."
            )
            return d, None
        return tracker.dependencies, static_names.union(tracker.rebindable)

    def mark_dirty(self, instance: StateNode) -> None:
        """Mark this ComputedVar as dirty.

        Args:
            instance: the state instance that needs to recompute the value.
        """
        instance.__dict__.pop(self._cache_attr, None)  # pyright: ignore [reportAttributeAccessIssue]

    def add_dependency(self, objclass: type[BaseState], dep: Var):
        """Explicitly add a dependency to the ComputedVar.

        After adding the dependency, when the `dep` changes, this computed var
        will be marked dirty.

        Args:
            objclass: The class obj this ComputedVar is attached to.
            dep: The dependency to add.

        Raises:
            VarDependencyError: If the dependency is not a Var instance with a
                state and field name
        """
        if all_var_data := dep._get_all_var_data():
            # A composite Var names every state field it is built from, and may
            # span several states; register against each of them.
            registered = False
            for state_name, field_names in all_var_data.field_dependencies.items():
                var_names = tuple(filter(None, field_names))
                if not state_name or not var_names:
                    continue
                self._static_deps.setdefault(state_name, set()).update(var_names)
                target_state_class = objclass.get_root_state().get_class_substate(
                    state_name
                )
                for var_name in var_names:
                    target_state_class._var_dependencies.setdefault(
                        var_name, set()
                    ).add((
                        objclass.get_full_name(),
                        self._name,
                    ))
                target_state_class._potentially_dirty_states.add(
                    objclass.get_full_name()
                )
                registered = True
            if registered:
                return
        msg = (
            "ComputedVar dependencies must be Var instances with a state and "
            f"field name, got {dep!r}."
        )
        raise VarDependencyError(msg)

    def _determine_var_type(self) -> type:
        """Get the type of the var.

        Returns:
            The type of the var.
        """
        hints = get_type_hints(self._fget)
        if "return" in hints:
            return hints["return"]
        return Any  # pyright: ignore [reportReturnType]

    @property
    def __class__(self) -> type:
        """The class of the var.

        Returns:
            The class of the var.
        """
        return FakeComputedVarBaseClass

    @property
    def fget(self) -> Callable[[BaseState], RETURN_TYPE]:
        """The getter function.

        Returns:
            The getter function.
        """
        return self._fget


class DynamicRouteVar(ComputedVar[str | list[str]]):
    """A ComputedVar that represents a dynamic route."""


async def _default_async_computed_var(_self: BaseState) -> Any:  # noqa: RUF029
    return None


@dataclasses.dataclass(
    eq=False,
    frozen=True,
    init=False,
    slots=True,
)
class AsyncComputedVar(ComputedVar[RETURN_TYPE]):
    """A computed var that wraps a coroutinefunction."""

    _fget: Callable[[BaseState], Coroutine[None, None, RETURN_TYPE]] = (
        dataclasses.field(default=_default_async_computed_var)
    )

    @overload
    def __get__(
        self: AsyncComputedVar[bool],
        instance: None,
        owner: type,
    ) -> BooleanVar: ...

    @overload
    def __get__(
        self: AsyncComputedVar[int] | ComputedVar[float],
        instance: None,
        owner: type,
    ) -> NumberVar: ...

    @overload
    def __get__(
        self: AsyncComputedVar[str],
        instance: None,
        owner: type,
    ) -> StringVar: ...

    @overload
    def __get__(
        self: AsyncComputedVar[MAPPING_TYPE],
        instance: None,
        owner: type,
    ) -> ObjectVar[MAPPING_TYPE]: ...

    @overload
    def __get__(
        self: AsyncComputedVar[list[LIST_INSIDE]]
        | AsyncComputedVar[list[LIST_INSIDE] | None],
        instance: None,
        owner: type,
    ) -> ArrayVar[list[LIST_INSIDE]]: ...

    @overload
    def __get__(
        self: AsyncComputedVar[tuple[LIST_INSIDE, ...]]
        | AsyncComputedVar[tuple[LIST_INSIDE, ...] | None],
        instance: None,
        owner: type,
    ) -> ArrayVar[tuple[LIST_INSIDE, ...]]: ...

    @overload
    def __get__(
        self: AsyncComputedVar[set[LIST_INSIDE]]
        | AsyncComputedVar[set[LIST_INSIDE] | None],
        instance: None,
        owner: type,
    ) -> SetVar[set[LIST_INSIDE]]: ...

    @overload
    def __get__(
        self: AsyncComputedVar[frozenset[LIST_INSIDE]]
        | AsyncComputedVar[frozenset[LIST_INSIDE] | None],
        instance: None,
        owner: type,
    ) -> SetVar[frozenset[LIST_INSIDE]]: ...

    @overload
    def __get__(
        self: AsyncComputedVar[SQLA_TYPE],
        instance: None,
        owner: type,
    ) -> ObjectVar[SQLA_TYPE]: ...

    if TYPE_CHECKING:

        @overload
        def __get__(
            self: AsyncComputedVar[DATACLASS_TYPE], instance: None, owner: Any
        ) -> ObjectVar[DATACLASS_TYPE]: ...

    @overload
    def __get__(self, instance: None, owner: type) -> AsyncComputedVar[RETURN_TYPE]: ...

    @overload
    def __get__(
        self, instance: BaseState, owner: type
    ) -> Coroutine[None, None, RETURN_TYPE]: ...

    def __get__(
        self, instance: BaseState | None, owner
    ) -> Var | Coroutine[None, None, RETURN_TYPE]:
        """Get the ComputedVar value.

        If the value is already cached on the instance, return the cached value.

        Args:
            instance: the instance of the class accessing this computed var.
            owner: the class that this descriptor is attached to.

        Returns:
            The value of the var for the given instance.
        """
        if instance is None:
            return super(AsyncComputedVar, self).__get__(instance, owner)

        if self._owner is not None and self._recombined_by(instance):
            return self._recombined_value(instance)
        instance = self._owner_instance(instance)
        if (initial_cache := _initial_dict_cache.get()) is not None:
            return self._initial_dict_result(instance, initial_cache)
        if not self._cache:

            async def _awaitable_result(instance: Any = instance) -> RETURN_TYPE:
                value = await self.fget(instance)
                self._check_deprecated_return_type(instance, value)
                return value

            return _awaitable_result()

        # handle caching
        async def _awaitable_result(instance: Any = instance) -> RETURN_TYPE:
            cache = instance.__dict__
            cache_attr = self._cache_attr
            value = cache.get(cache_attr, _NOT_CACHED)
            if value is _NOT_CACHED or (
                self._update_interval is not None and self.needs_update(instance)
            ):
                # Set cache attr on state instance.
                value = cache[cache_attr] = await self.fget(instance)
                # Ensure the computed var gets serialized to redis.
                instance._was_touched = True
                if self._update_interval is not None:
                    # Only needs_update reads the last updated timestamp.
                    cache[self._last_updated_attr] = datetime.datetime.now()
                self._check_deprecated_return_type(instance, value)
            return value

        return _awaitable_result()

    @override
    async def _recombined_value(self, instance: BaseState) -> RETURN_TYPE:
        """Compute this var for a state owning its own copy of it.

        Args:
            instance: The state instance owning the copy.

        Returns:
            The value computed on the instance, or a copy of the initial value
            while the initial state dict is built.
        """
        if _initial_dict_cache.get() is not None and not isinstance(
            initial_value := self._initial_value, types.Unset
        ):
            return copy.deepcopy(cast("RETURN_TYPE", initial_value))
        return await self.fget(instance)

    async def _initial_dict_result(
        self, instance: BaseState, initial_cache: dict[tuple[int, str], Any]
    ) -> RETURN_TYPE:
        """Get the value of an async computed var while the initial state dict is built.

        Args:
            instance: The instance of the owning state.
            initial_cache: The values already computed for the initial dict.

        Returns:
            A copy of the initial value if one was given, otherwise the value
            computed from initial values; either is made once per build.
        """
        key = (id(instance), self._cache_attr)
        # A task, so concurrent readers of the same var share one computation.
        task = initial_cache.get(key)
        if task is None:
            task = initial_cache[key] = asyncio.ensure_future(
                self._initial_dict_compute(instance, initial_cache)
            )
        return await task

    async def _initial_dict_compute(
        self, instance: BaseState, initial_cache: dict[tuple[int, str], Any]
    ) -> RETURN_TYPE:
        """Compute the value of an async computed var for the initial state dict.

        Args:
            instance: The instance of the owning state.
            initial_cache: The values already computed for the initial dict.

        Returns:
            A copy of the initial value if one was given, otherwise the getter's
            value, computed with the computed vars it reads yielding theirs.
        """
        if not isinstance(initial_value := self._initial_value, types.Unset):
            # A copy, so a getter that mutates it leaves the default intact.
            return copy.deepcopy(cast("RETURN_TYPE", initial_value))
        # The getter is awaited after the initial dict is built, so restore the
        # build's cache for the computed vars it reads.
        token = _initial_dict_cache.set(initial_cache)
        try:
            value = await self.fget(instance)
        finally:
            _initial_dict_cache.reset(token)
        self._check_deprecated_return_type(instance, value)
        return value

    @property
    def fget(self) -> Callable[[BaseState], Coroutine[None, None, RETURN_TYPE]]:
        """The getter function.

        Returns:
            The getter function.
        """
        return self._fget


if TYPE_CHECKING:
    BASE_STATE = TypeVar("BASE_STATE", bound=BaseState)


class _ComputedVarDecorator(Protocol):
    """A protocol for the ComputedVar decorator."""

    @overload
    def __call__(
        self,
        fget: Callable[[BASE_STATE], Coroutine[Any, Any, RETURN_TYPE]],
    ) -> AsyncComputedVar[RETURN_TYPE]: ...

    @overload
    def __call__(
        self,
        fget: Callable[[BASE_STATE], RETURN_TYPE],
    ) -> ComputedVar[RETURN_TYPE]: ...

    def __call__(
        self,
        fget: Callable[[BASE_STATE], Any],
    ) -> ComputedVar[Any]: ...


@overload
def computed_var(
    fget: None = None,
    initial_value: Any | types.Unset = types.Unset(),
    cache: bool = True,
    deps: list[str | Var] | None = None,
    auto_deps: bool = True,
    interval: datetime.timedelta | int | None = None,
    backend: bool | None = None,
    **kwargs,
) -> _ComputedVarDecorator: ...


@overload
def computed_var(
    fget: Callable[[BASE_STATE], Coroutine[Any, Any, RETURN_TYPE]],
    initial_value: RETURN_TYPE | types.Unset = types.Unset(),
    cache: bool = True,
    deps: list[str | Var] | None = None,
    auto_deps: bool = True,
    interval: datetime.timedelta | int | None = None,
    backend: bool | None = None,
    **kwargs,
) -> AsyncComputedVar[RETURN_TYPE]: ...


@overload
def computed_var(
    fget: Callable[[BASE_STATE], RETURN_TYPE],
    initial_value: RETURN_TYPE | types.Unset = types.Unset(),
    cache: bool = True,
    deps: list[str | Var] | None = None,
    auto_deps: bool = True,
    interval: datetime.timedelta | int | None = None,
    backend: bool | None = None,
    **kwargs,
) -> ComputedVar[RETURN_TYPE]: ...


def computed_var(
    fget: Callable[[BASE_STATE], Any] | None = None,
    initial_value: Any | types.Unset = types.Unset(),
    cache: bool = True,
    deps: list[str | Var] | None = None,
    auto_deps: bool = True,
    interval: datetime.timedelta | int | None = None,
    backend: bool | None = None,
    **kwargs,
) -> ComputedVar | Callable[[Callable[[BASE_STATE], Any]], ComputedVar]:
    """A ComputedVar decorator with or without kwargs.

    Args:
        fget: The getter function.
        initial_value: The initial value of the computed var.
        cache: Whether to cache the computed value.
        deps: Explicit var dependencies to track.
        auto_deps: Whether var dependencies should be auto-determined.
        interval: Interval at which the computed var should be updated.
        backend: Whether the computed var is a backend var.
        **kwargs: additional attributes to set on the instance

    Returns:
        A ComputedVar instance.

    Raises:
        ValueError: If caching is disabled and an update interval is set.
        VarDependencyError: If user supplies dependencies without caching.
        ComputedVarSignatureError: If the getter function has more than one argument.
    """
    if cache is False and interval is not None:
        msg = "Cannot set update interval without caching."
        raise ValueError(msg)

    if cache is False and (deps is not None or auto_deps is False):
        msg = "Cannot track dependencies without caching."
        raise VarDependencyError(msg)

    if fget is not None:
        sign = inspect.signature(fget)
        if len(sign.parameters) != 1:
            raise ComputedVarSignatureError(fget.__name__, signature=str(sign))

        if inspect.iscoroutinefunction(fget):
            computed_var_cls = AsyncComputedVar
        else:
            computed_var_cls = ComputedVar
        return computed_var_cls(
            fget,
            initial_value=initial_value,
            cache=cache,
            deps=deps,
            auto_deps=auto_deps,
            interval=interval,
            backend=backend,
            **kwargs,
        )

    def wrapper(fget: Callable[[BASE_STATE], Any]) -> ComputedVar:
        if inspect.iscoroutinefunction(fget):
            computed_var_cls = AsyncComputedVar
        else:
            computed_var_cls = ComputedVar
        return computed_var_cls(
            fget,
            initial_value=initial_value,
            cache=cache,
            deps=deps,
            auto_deps=auto_deps,
            interval=interval,
            backend=backend,
            **kwargs,
        )

    return wrapper


RETURN = TypeVar("RETURN")


class CustomVarOperationReturn(Var[RETURN]):
    """Base class for custom var operations."""

    @classmethod
    def create(
        cls,
        js_expression: str,
        _var_type: type[RETURN] | None = None,
        _var_data: VarData | None = None,
    ) -> CustomVarOperationReturn[RETURN]:
        """Create a CustomVarOperation.

        Args:
            js_expression: The JavaScript expression to evaluate.
            _var_type: The type of the var.
            _var_data: Additional hooks and imports associated with the Var.

        Returns:
            The CustomVarOperation.
        """
        return CustomVarOperationReturn(
            _js_expr=js_expression,
            _var_type=_var_type or Any,
            _var_data=_var_data,
        )


def var_operation_return(
    js_expression: str,
    var_type: type[RETURN] | GenericType | None = None,
    var_data: VarData | None = None,
) -> CustomVarOperationReturn[RETURN]:
    """Shortcut for creating a CustomVarOperationReturn.

    Args:
        js_expression: The JavaScript expression to evaluate.
        var_type: The type of the var.
        var_data: Additional hooks and imports associated with the Var.

    Returns:
        The CustomVarOperationReturn.
    """
    return CustomVarOperationReturn.create(
        js_expression,
        var_type,
        var_data,
    )


@dataclasses.dataclass(
    eq=False,
    frozen=True,
    slots=True,
)
class CustomVarOperation(CachedVarOperation, Var[T]):
    """Base class for custom var operations."""

    _name: str = dataclasses.field(default="")

    _args: tuple[tuple[str, Var], ...] = dataclasses.field(default_factory=tuple)

    _return: CustomVarOperationReturn[T] = dataclasses.field(
        default_factory=lambda: CustomVarOperationReturn.create("")
    )

    @cached_property_no_lock
    def _cached_var_name(self) -> str:
        """Get the cached var name.

        Returns:
            The cached var name.
        """
        return str(self._return)

    @cached_property_no_lock
    def _cached_get_all_var_data(self) -> VarData | None:
        """Get the cached VarData.

        Returns:
            The cached VarData.
        """
        return VarData.merge(
            *(arg[1]._get_all_var_data() for arg in self._args),
            self._return._get_all_var_data(),
            self._var_data,
        )

    @classmethod
    def create(
        cls,
        name: str,
        args: tuple[tuple[str, Var], ...],
        return_var: CustomVarOperationReturn[T],
        _var_data: VarData | None = None,
    ) -> CustomVarOperation[T]:
        """Create a CustomVarOperation.

        Args:
            name: The name of the operation.
            args: The arguments to the operation.
            return_var: The return var.
            _var_data: Additional hooks and imports associated with the Var.

        Returns:
            The CustomVarOperation.
        """
        return CustomVarOperation(
            _js_expr="",
            _var_type=return_var._var_type,
            _var_data=_var_data,
            _name=name,
            _args=args,
            _return=return_var,
        )


# Literal values that render to the same constant on every evaluation.
_CONSTANT_TYPES = (
    str,
    int,
    float,
    bool,
    type(None),
    range,
    datetime.date,
    datetime.time,
    datetime.timedelta,
    decimal.Decimal,
)

# Literal values that hold other values.
_CONTAINER_TYPES = (tuple, list, set, frozenset, Mapping)

# The fields every var has; an operation's operands are in the others.
_VAR_FIELDS = frozenset(field.name for field in dataclasses.fields(Var))


def _items_in(value: Any) -> Iterator[Any]:
    """Yield the items a value holds, flattening containers.

    Args:
        value: The value to look into.

    Yields:
        Each item, a var or a raw value, in order.
    """
    if isinstance(value, Mapping):
        for key, item in value.items():
            yield from _items_in(key)
            yield from _items_in(item)
    elif isinstance(value, _CONTAINER_TYPES):
        for item in value:
            yield from _items_in(item)
    else:
        yield value


def _parameter_names(args: FunctionArgs) -> set[str]:
    """Collect the names a function's parameters bind.

    Args:
        args: The function's parameters.

    Returns:
        Every bound name, destructured fields and rest parameters included.
    """
    names = {args.rest} if args.rest else set()
    for arg in args.args:
        if isinstance(arg, str):
            names.add(arg)
        else:
            names.update(arg.fields)
            if arg.rest:
                names.add(arg.rest)
    return names


def _function_reads(function: Any) -> list[Var] | None:
    """Get the vars a function reads other than its parameters.

    Args:
        function: An ``ArgsFunctionOperation`` or its builder, with a var body.

    Returns:
        The leaves of the body that are not parameters, or None when the function
        has to stay whole: a leaf that is no parameter itself may still read one,
        such as a var built from a formatted parameter or a nested function
        closing over it, and hoisting it out would name something bound only
        inside the function.
    """
    parameters = _parameter_names(function._args)
    free = [
        leaf
        for leaf in get_leaf_vars(function._return_expr)
        if leaf._js_expr not in parameters
    ]
    if parameters:
        bound = re.compile(
            rf"(?<![\w$.])(?:{'|'.join(map(re.escape, parameters))})(?![\w$])"
        )
        if any(bound.search(str(leaf)) for leaf in free):
            return None
    return free


def _operands(var: Var) -> list[Any] | None:
    """Get the values a var reads, or None when it is a leaf.

    A cast reads what the var it wraps reads, so a cast of a leaf is a leaf
    itself, as the caller holds it. A ``CustomVarOperation`` reads its operands.
    A function reads what its body reads other than its parameters, or is a
    leaf when a leaf of the body still reads one. A literal container reads
    what it holds, a color its parts, a constant nothing; any other literal
    value, an event or a component, stays whole as a leaf, since what it reads
    is not known. So does a state field access, since its field is no
    expression on its own, and a named function. Every other cached operation
    reads what its own fields hold: an array slice, an object item, a string
    concatenation, a function call.

    The values come back as they are stored. A raw one, such as the arguments
    of a call or the items of a container, is rendered through
    ``LiteralVar.create``, which the caller mirrors to see what it reads.

    Args:
        var: The var to look into.

    Returns:
        The values read, vars or raw, in order; None for a leaf.
    """
    # function.py imports this module.
    from reflex_base.vars.function import (
        ArgsFunctionOperation,
        ArgsFunctionOperationBuilder,
        FunctionVar,
    )

    if isinstance(var, ToOperation):
        return _operands(var._original)
    if isinstance(var, CustomVarOperation):
        return [arg for _, arg in var._args]
    if (
        isinstance(var, (ArgsFunctionOperation, ArgsFunctionOperationBuilder))
        and not isinstance(var, LiteralVar)
        and isinstance(var._return_expr, Var)
    ):
        return _function_reads(var)
    if isinstance(var, LiteralVar):
        value = var._var_value
        if isinstance(value, Color):
            return [value.color, value.shade, value.alpha]
        if isinstance(value, _CONTAINER_TYPES):
            return list(_items_in(value))
        return [] if isinstance(value, _CONSTANT_TYPES) else None
    if isinstance(var, (FunctionVar, StateOperation)) or not isinstance(
        var, CachedVarOperation
    ):
        return None
    return [
        item
        for field in dataclasses.fields(var)
        if field.name not in _VAR_FIELDS
        for item in _items_in(getattr(var, field.name))
    ]


def get_leaf_vars(var: Var) -> Sequence[Var]:
    """Collect the leaf vars a var reads.

    A var operation such as ``state.items.filter(...)`` or ``state.items[1:]``
    renders to a fresh value every time it is evaluated, so a React hook reading
    one has to depend on the vars it reads instead. This unwraps an operation
    into its operands, a cast into what it wraps and a literal container into
    the vars it holds, recursively, converting a raw value the way the renderer
    does; a plain literal is a constant and yields nothing. A leaf comes back as
    the caller holds it, cast included. A function yields what its body reads
    other than its own parameters, so a predicate closing over nothing yields
    nothing and one closing over a loop var yields that var; it stays whole when
    a leaf of its body still reads a parameter, since hoisting that leaf out
    would name something bound only inside the function.

    Args:
        var: The var to take apart.

    Returns:
        The leaves, in order of first appearance and without duplicates. A var
        that is no operation is its own only leaf.
    """
    leaves: dict[tuple[Any, ...], Var] = {}
    stack = [var]
    while stack:
        current = stack.pop()
        operands = _operands(current)
        if operands is None:
            leaves.setdefault(current._hash_key(), current)
        else:
            stack.extend(LiteralVar.create(operand) for operand in reversed(operands))
    return list(leaves.values())


class NoneVar(Var[None], python_types=type(None)):
    """A var representing None."""


@dataclasses.dataclass(
    eq=False,
    frozen=True,
    slots=True,
)
class LiteralNoneVar(LiteralVar[None], NoneVar):
    """A var representing None."""

    _var_value: None = None

    def json(self) -> str:
        """Serialize the var to a JSON string.

        Returns:
            The JSON string.
        """
        return "null"

    @classmethod
    def _get_all_var_data_without_creating_var(cls, value: None) -> VarData | None:
        return None

    @classmethod
    def create(
        cls,
        value: None = None,
        _var_data: VarData | None = None,
    ) -> LiteralNoneVar:
        """Create a var from a value.

        Args:
            value: The value of the var. Must be None. Existed for compatibility with LiteralVar.
            _var_data: Additional hooks and imports associated with the Var.

        Returns:
            The var.
        """
        return LiteralNoneVar(
            _js_expr="null",
            _var_type=None,
            _var_data=_var_data,
        )


def get_to_operation(var_subclass: type[Var]) -> type[ToOperation]:
    """Get the ToOperation class for a given Var subclass.

    Args:
        var_subclass: The Var subclass.

    Returns:
        The ToOperation class.

    Raises:
        ValueError: If the ToOperation class cannot be found.
    """
    possible_classes = [
        saved_var_subclass.to_var_subclass
        for saved_var_subclass in _var_subclasses
        if saved_var_subclass.var_subclass is var_subclass
    ]
    if not possible_classes:
        msg = f"Could not find ToOperation for {var_subclass}."
        raise ValueError(msg)
    return possible_classes[0]


@dataclasses.dataclass(
    eq=False,
    frozen=True,
    slots=True,
)
class StateOperation(CachedVarOperation, Var):
    """A var operation that accesses a field on an object."""

    _state_name: str = dataclasses.field(default="")
    _field: Var = dataclasses.field(default_factory=lambda: LiteralNoneVar.create())

    @cached_property_no_lock
    def _cached_var_name(self) -> str:
        """Get the cached var name.

        Returns:
            The cached var name.
        """
        return f"{self._state_name!s}.{self._field!s}"

    def __getattr__(self, name: str) -> Any:
        """Get an attribute of the var.

        Args:
            name: The name of the attribute.

        Returns:
            The attribute.
        """
        if name == "_js_expr":
            return self._cached_var_name

        return getattr(self._field, name)

    @classmethod
    def create(
        cls,
        state_name: str,
        field: Var,
        _var_data: VarData | None = None,
    ) -> StateOperation:
        """Create a DotOperation.

        Args:
            state_name: The name of the state.
            field: The field of the state.
            _var_data: Additional hooks and imports associated with the Var.

        Returns:
            The DotOperation.
        """
        return StateOperation(
            _js_expr="",
            _var_type=field._var_type,
            _var_data=_var_data,
            _state_name=state_name,
            _field=field,
        )


def get_uuid_string_var() -> Var:
    """Return a Var that generates a single memoized UUID via .web/utils/state.js.

    useMemo with an empty dependency array ensures that the generated UUID is
    consistent across re-renders of the component.

    Returns:
        A Var that generates a UUID at runtime.
    """
    from reflex_base.utils.imports import ImportVar
    from reflex_base.vars import Var

    unique_uuid_var = get_unique_variable_name()
    unique_uuid_var_data = VarData(
        imports={
            f"$/{constants.Dirs.STATE_PATH}": ImportVar(tag="generateUUID"),
            "react": "useMemo",
        },
        hooks={f"const {unique_uuid_var} = useMemo(() => generateUUID(), [])": None},
    )

    return Var(
        _js_expr=unique_uuid_var,
        _var_type=str,
        _var_data=unique_uuid_var_data,
    )


# Set of unique variable names.
USED_VARIABLES = set()

_UNIQUE_NAME_RNG = random.Random(42)


#: The names the process drew before its first compile (at import), which
#: every compile's post-page phase keeps reserved (see
#: :func:`names_before_first_compile`).
_names_before_first_compile: frozenset[str] | None = None


def reset_unique_variable_names() -> None:
    """Reset the deterministic unique-name generator to its initial state.

    Names only need to be unique within one compile, so resetting before each
    compile makes auto-generated ref names reproducible. A process that
    re-imports its first-party code (the compile daemon's child) resets
    first, so the re-imported modules draw the names a cold process draws.
    """
    global _names_before_first_compile
    USED_VARIABLES.clear()
    _UNIQUE_NAME_RNG.seed(42)
    _names_before_first_compile = None


def names_before_first_compile() -> frozenset[str]:
    """The names drawn before the first compile of this process.

    Module-level components draw their names at import, and the process
    keeps using them; the names a compile draws after its pages (the app
    root, runtime components) must not repeat them. Captured once so every
    compile of the process draws the same post-page names.

    Returns:
        The reserved names.
    """
    global _names_before_first_compile
    if _names_before_first_compile is None:
        _names_before_first_compile = frozenset(USED_VARIABLES)
    return _names_before_first_compile


def unique_names_seeded() -> bool:
    """Whether generated names are drawn from per-page and per-state seeds.

    Only the compile cache needs a page's names to be a function of the page
    alone. Without it, every name comes from one process-wide sequence. The
    backend must agree with the compiler on state default values, so both
    read the same setting.

    Returns:
        Whether ``REFLEX_COMPILE_CACHE`` is on.
    """
    return environment.REFLEX_COMPILE_CACHE.get()


def seed_unique_variable_names(seed: str, *, reserved: Iterable[str] = ()) -> None:
    """Start a fresh, seed-determined name sequence (one per compiled page).

    Generated names are order-dependent, so a process-wide sequence gives a
    page different names depending on which pages compiled before it. An
    incremental compile of a subset of pages would then reuse names that
    other, cached pages already hold. Seeding per page from its route makes
    each page's names a function of the page alone. Does nothing unless
    :func:`unique_names_seeded`.

    Args:
        seed: The page route (or another stable label).
        reserved: Names the sequence must not hand out again (names drawn
            before the compile, which the process keeps using).
    """
    if not unique_names_seeded():
        return
    USED_VARIABLES.clear()
    USED_VARIABLES.update(reserved)
    _UNIQUE_NAME_RNG.seed(f"reflex-unique-names:{seed}")


@contextlib.contextmanager
def seeded_unique_variable_names(seed: str) -> Iterator[None]:
    """Draw names from a seed-determined sequence within the block.

    The names drawn in the block are a function of ``seed`` alone, so two
    processes evaluating the same thing (a state's default values, say)
    agree on them whatever they drew before. The outer sequence resumes
    afterwards, with the names drawn in the block reserved. Without
    :func:`unique_names_seeded`, the block draws from the outer sequence.

    Args:
        seed: A stable label for what the block evaluates.

    Yields:
        None.
    """
    if not unique_names_seeded():
        yield
        return
    previous = unique_variable_name_state()
    seed_unique_variable_names(seed)
    try:
        yield
    finally:
        drawn = set(USED_VARIABLES)
        restore_unique_variable_name_state(previous)
        USED_VARIABLES.update(drawn)


def unique_variable_name_state() -> tuple[Any, frozenset[str]]:
    """Capture the generator state so a page's sequence can resume later.

    Returns:
        An opaque state for :func:`restore_unique_variable_name_state`.
    """
    return _UNIQUE_NAME_RNG.getstate(), frozenset(USED_VARIABLES)


def restore_unique_variable_name_state(state: tuple[Any, frozenset[str]]) -> None:
    """Resume a page's name sequence captured by :func:`unique_variable_name_state`.

    Args:
        state: The captured state.
    """
    rng_state, used = state
    _UNIQUE_NAME_RNG.setstate(rng_state)
    USED_VARIABLES.clear()
    USED_VARIABLES.update(used)


def get_unique_variable_name() -> str:
    """Get a unique variable name.

    Returns:
        The unique variable name.
    """
    name = "".join([_UNIQUE_NAME_RNG.choice(string.ascii_lowercase) for _ in range(8)])
    if name not in USED_VARIABLES:
        USED_VARIABLES.add(name)
        return name
    return get_unique_variable_name()


@functools.cache
def scoped_var_data(name: str) -> VarData:
    """Get the var data that makes a scoped variable name itself as a dependency.

    Every var built from a loop variable, or from an ``@rx.memo`` parameter,
    carries the name, so a generated function that reads it can receive it as
    a prop.

    Args:
        name: The JavaScript name of the scoped variable.

    Returns:
        The var data, shared by every var with this name.
    """
    return VarData(deps=[Var(_js_expr=name)])


# Compile regex for finding reflex var tags.
_decode_var_pattern_re = (
    rf"{constants.REFLEX_VAR_OPENING_TAG}(.*?){constants.REFLEX_VAR_CLOSING_TAG}"
)
_decode_var_pattern = re.compile(_decode_var_pattern_re, flags=re.DOTALL)

# Defined global immutable vars.
_global_vars: dict[int, Var] = {}


dispatchers: dict[GenericType, Callable[[Var], Var]] = {}


def transform(fn: Callable[[Var], Var]) -> Callable[[Var], Var]:
    """Register a function to transform a Var.

    Args:
        fn: The function to register.

    Returns:
        The decorator.

    Raises:
        TypeError: If the return type of the function is not a Var.
        TypeError: If the Var return type does not have a generic type.
        ValueError: If a function for the generic type is already registered.
    """
    types = get_type_hints(fn)
    return_type = types["return"]

    origin = get_origin(return_type)

    if origin is not Var:
        msg = f"Expected return type of {fn.__name__} to be a Var, got {origin}."
        raise TypeError(msg)

    generic_args = get_args(return_type)

    if not generic_args:
        msg = f"Expected Var return type of {fn.__name__} to have a generic type."
        raise TypeError(msg)

    generic_type = get_origin(generic_args[0]) or generic_args[0]

    if generic_type in dispatchers:
        msg = f"Function for {generic_type} already registered."
        raise ValueError(msg)

    dispatchers[generic_type] = fn

    return fn


def dispatch(
    field_name: str,
    var_data: VarData,
    result_var_type: GenericType,
    existing_var: Var | None = None,
) -> Var:
    """Dispatch a Var to the appropriate transformation function.

    Args:
        field_name: The name of the field.
        var_data: The VarData associated with the Var.
        result_var_type: The type of the Var.
        existing_var: The existing Var to transform. Optional.

    Returns:
        The transformed Var.

    Raises:
        TypeError: If the return type of the function is not a Var.
        TypeError: If the Var return type does not have a generic type.
        TypeError: If the first argument of the function is not a Var.
        TypeError: If the first argument of the function does not have a generic type
    """
    result_origin_var_type = get_origin(result_var_type) or result_var_type

    if result_origin_var_type in dispatchers:
        fn = dispatchers[result_origin_var_type]
        fn_types = get_type_hints(fn)
        fn_first_arg_type = fn_types.get(
            next(iter(inspect.signature(fn).parameters.values())).name, Any
        )

        fn_return = fn_types.get("return", Any)

        fn_return_origin = get_origin(fn_return) or fn_return

        if fn_return_origin is not Var:
            msg = f"Expected return type of {fn.__name__} to be a Var, got {fn_return}."
            raise TypeError(msg)

        fn_return_generic_args = get_args(fn_return)

        if not fn_return_generic_args:
            msg = f"Expected generic type of {fn_return} to be a type."
            raise TypeError(msg)

        arg_origin = get_origin(fn_first_arg_type) or fn_first_arg_type

        if arg_origin is not Var:
            msg = f"Expected first argument of {fn.__name__} to be a Var, got {fn_first_arg_type}."
            raise TypeError(msg)

        arg_generic_args = get_args(fn_first_arg_type)

        if not arg_generic_args:
            msg = f"Expected generic type of {fn_first_arg_type} to be a type."
            raise TypeError(msg)

        fn_return_type = fn_return_generic_args[0]

        var = (
            Var(
                field_name,
                _var_data=var_data,
                _var_type=fn_return_type,
            ).guess_type()
            if existing_var is None
            else existing_var._replace(
                _var_type=fn_return_type,
                _var_data=var_data,
                _js_expr=field_name,
            ).guess_type()
        )

        return fn(var)

    if existing_var is not None:
        return existing_var._replace(
            _js_expr=field_name,
            _var_data=var_data,
            _var_type=result_var_type,
        ).guess_type()
    return Var(
        field_name,
        _var_data=var_data,
        _var_type=result_var_type,
    ).guess_type()


if TYPE_CHECKING:
    from _typeshed import DataclassInstance
    from sqlalchemy.orm import DeclarativeBase

    SQLA_TYPE = TypeVar("SQLA_TYPE", bound=DeclarativeBase | None)
    DATACLASS_TYPE = TypeVar("DATACLASS_TYPE", bound=DataclassInstance | None)
    MAPPING_TYPE = TypeVar("MAPPING_TYPE", bound=Mapping | None)
    V = TypeVar("V")


FIELD_TYPE = TypeVar("FIELD_TYPE")

# Custom attrs never copied from a source field: get_field_type duck-types
# pydantic fields on `.annotation`, so carrying it over would shadow the
# real class annotation; the binding attrs belong to the source's own class.
_RESERVED_FIELD_ATTRS = frozenset({
    "annotation",
    "_owner",
    "_name",
    "_backend",
    "_tracked",
    "_plain_types",
    "_var",
    "_default_from_type",
})

# Exact types of values that are never wrapped in a MutableProxy. Checking them
# first spares the is_mutable_type lookup on most field reads.
_SCALAR_TYPES: Final = frozenset({str, int, float, bool, type(None)})


def _plain_types_of(type_: Any) -> frozenset[Any]:
    """Get the classes whose instances match a type without the full type check.

    Args:
        type_: The type, possibly a union.

    Returns:
        The classes that take no arguments in the type, or in the members of a union.
    """
    return frozenset(
        arg
        for arg in (get_args(type_) if types.is_union(type_) else (type_,))
        if isinstance(arg, type) and not get_args(arg)
    )


def _owner_state(state: Any, owner: type) -> Any:
    """Get the instance holding an attribute bound to a state class.

    Args:
        state: The state instance the attribute was accessed on.
        owner: The state class the attribute is bound to.

    Returns:
        The instance of ``owner`` in the state tree above (or at) ``state``,
        or ``state`` itself if it has no such ancestor, like a substate
        instantiated on its own.
    """
    instance = state
    while type(instance) is not owner:
        # A plain model without a state tree has no parent_state.
        instance = getattr(instance, "parent_state", None)
        if instance is None:
            return state
    return instance


class Field(Generic[FIELD_TYPE]):
    """A state field: its declaration, and the descriptor holding its value.

    The value lives in the ``__dict__`` of the instance of the state class the
    field is bound to; reading or writing it through a substate reaches that
    ancestor instance.
    """

    if TYPE_CHECKING:
        type_: GenericType
        default: FIELD_TYPE | MISSING_TYPE | None
        default_factory: Callable[[], FIELD_TYPE | None] | None

    # The class and attribute the field is bound to, set by __set_name__.
    _owner: type | None = None
    _name: str = ""
    # Whether the value stays on the backend, never sent to the client.
    _backend: bool = False
    # Whether the owner tracks changes, like a state; a plain model does not.
    _tracked: bool = False
    # Classes whose instances match the type without the full type check.
    _plain_types: frozenset[Any] = frozenset()
    # The Var standing for the field on its owner, if sent to the client.
    _var: Var | None = None
    # Whether the declaration gave no default, so it comes from the type.
    _default_from_type: bool = False

    def __init__(
        self,
        default: FIELD_TYPE | MISSING_TYPE = MISSING,
        default_factory: Callable[[], FIELD_TYPE] | None = None,
        is_var: bool = True,
        annotated_type: GenericType  # pyright: ignore [reportRedeclaration]
        | MISSING_TYPE = MISSING,
        source_field: Field | None = None,
    ) -> None:
        """Initialize the field.

        Args:
            default: The default value for the field.
            default_factory: The default factory for the field.
            is_var: Whether the field is a Var.
            annotated_type: The annotated type for the field.
            source_field: If given, carry custom (non-reserved) attributes
                from this field that the new field did not compute itself,
                by reference.
        """
        self.default = default
        self.default_factory = default_factory
        self.is_var = is_var
        if annotated_type is not MISSING:
            type_origin = get_origin(annotated_type) or annotated_type
            if (
                isinstance(type_origin, type)
                and issubclass(type_origin, Field)
                and (args := getattr(annotated_type, "__args__", None))
            ):
                annotated_type: GenericType = args[0]
                type_origin = get_origin(annotated_type) or annotated_type

            if self.default is MISSING and self.default_factory is None:
                self._default_from_type = True
                # A type with no computed default gets None, even when FIELD_TYPE
                # itself excludes None; `annotated_type` is widened to match below.
                default_value: FIELD_TYPE | None = types.get_default_value_for_type(
                    annotated_type
                )
                if default_value is None and not types.is_optional(annotated_type):
                    annotated_type = annotated_type | None
                if types.is_immutable(default_value):
                    self.default = default_value
                else:
                    self.default_factory = functools.partial(
                        copy.deepcopy, default_value
                    )
            self.outer_type_ = self.annotated_type = annotated_type

            if type_origin is Annotated:
                type_origin = annotated_type.__origin__  # pyright: ignore [reportAttributeAccessIssue]

            self.type_ = self.type_origin = type_origin
        else:
            self.outer_type_ = self.annotated_type = self.type_ = self.type_origin = Any
        if source_field is not None:
            # Carry custom attrs by reference: the source field is a throwaway
            # namespace value replaced during class creation, and tag consumers
            # rely on identity (deep-copying cloned stateful callable markers
            # and crashed outright on non-copyable values like locks). This
            # matches how _copy_fn carries a function's __dict__.
            for key, value in source_field.__dict__.items():
                if key not in self.__dict__ and key not in _RESERVED_FIELD_ATTRS:
                    self.__dict__[key] = value

    def __set_name__(self, owner: type, name: str) -> None:
        """Bind the field to the class storing its value.

        Args:
            owner: The class the field is assigned to.
            name: The attribute name of the field.
        """
        self._owner = owner
        self._name = name
        self._backend = not self.is_var or name.startswith("_")
        self._tracked = hasattr(owner, "_mark_dirty")
        self._plain_types = _plain_types_of(self.outer_type_)

    def _replace(self, **kwargs: Any) -> Self:
        """Derive an unbound field of the same class, with some arguments replaced.

        A subclass taking arguments of its own passes them on, like
        ``super()._replace(**{"tag": self.tag, **kwargs})``.

        Args:
            **kwargs: The arguments of the new field to replace.

        Returns:
            The new field.
        """
        # A default from the type is derived again, from the new type if any.
        from_type = self._default_from_type
        return type(self)(**{
            "default": MISSING if from_type else self.default,
            "default_factory": None if from_type else self.default_factory,
            "is_var": self.is_var,
            "annotated_type": self.annotated_type,
            "source_field": self,
            **kwargs,
        })

    @classmethod
    def _with_default(cls, value: Any, annotated_type: Any = MISSING) -> Self:
        """Create a field defaulting to a value, copied per instance if mutable.

        Args:
            value: The default value.
            annotated_type: The type of the field.

        Returns:
            The field.
        """
        return cls(annotated_type=annotated_type, **_default_arguments(value))

    def set_default(
        self,
        default: FIELD_TYPE | MISSING_TYPE = MISSING,
        *,
        default_factory: Callable[[], FIELD_TYPE] | None = None,
    ) -> None:
        """Set the default of the field, replacing its default or factory.

        A mutable default, like a list, becomes a factory returning a copy of
        the value as it was when set, so no two instances share it. The change
        applies to values not yet stored on an instance, such as in a new
        session or after ``reset()``.

        Args:
            default: The new default value.
            default_factory: A function building the default for each instance.

        Raises:
            TypeError: If neither or both of default and default_factory are given.
        """
        if default is MISSING and default_factory is None:
            msg = "set_default requires a default or a default_factory."
            raise TypeError(msg)
        if default is not MISSING and default_factory is not None:
            msg = "set_default takes a default or a default_factory, not both."
            raise TypeError(msg)
        if default_factory is None:
            arguments = _default_arguments(default)
            self.default = arguments["default"]
            self.default_factory = arguments["default_factory"]
        else:
            self.default = MISSING
            self.default_factory = default_factory
        self._default_from_type = False

    def default_value(self) -> FIELD_TYPE | None:
        """Get the default value for the field.

        Returns:
            The default value for the field.

        Raises:
            ValueError: If no default value or factory is provided.
        """
        if self.default is not MISSING:
            return self.default
        if self.default_factory is not None:
            return self.default_factory()
        msg = "No default value or factory provided."
        raise ValueError(msg)

    def __repr__(self) -> str:
        """Represent the field in a readable format.

        Returns:
            The string representation of the field.
        """
        annotated_type_str = (
            f", annotated_type={self.annotated_type!r}"
            if self.annotated_type is not MISSING
            else ""
        )
        if self.default is not MISSING:
            return f"Field(default={self.default!r}, is_var={self.is_var}{annotated_type_str})"
        return f"Field(default_factory={self.default_factory!r}, is_var={self.is_var}{annotated_type_str})"

    def __format__(self, format_spec: str) -> str:
        """Refuse to format the field: only a Var has a frontend expression.

        Class access reaches the field itself only when it has no Var (a backend
        var, or any field of a mixin state), so formatting it would otherwise
        silently embed its repr in the page.

        Args:
            format_spec: The format specifier (unused).

        Raises:
            BackendVarFormatError: Always; the field has no frontend var.
        """
        raise self._no_frontend_var_error()

    def __str__(self) -> str:
        """Refuse to convert the field to text, as ``__format__`` does.

        Raises:
            BackendVarFormatError: Always; the field has no frontend var.
        """
        raise self._no_frontend_var_error()

    def _has_no_frontend_var(self) -> bool:
        """Whether class access reaches the field itself, not a Var.

        Returns:
            Whether the field is a backend var or a mixin's field.
        """
        return self._var is None and (
            self._backend or getattr(self._owner, "_mixin", False)
        )

    def __eq__(self, other: object) -> bool:
        """Compare by identity, refusing to compare a backend var with a value.

        Class access reaches a backend var's field itself, so ``State._x == "a"``
        would otherwise be a plain ``False``, and ``rx.cond`` on it would always
        take the same branch. Comparing two fields still works, by identity.
        ``!=`` uses this method too.

        Args:
            other: The object to compare with.

        Returns:
            Whether the two are the same field.

        Raises:
            BackendVarFormatError: If the field has no frontend var and the
                other object is not a field.
        """
        if not isinstance(other, Field):
            if self._has_no_frontend_var():
                raise self._no_frontend_var_error()
            return NotImplemented
        return self is other

    # Defining __eq__ would otherwise make fields unhashable.
    __hash__ = object.__hash__

    def __bool__(self) -> bool:
        """Refuse to truth-test a backend var, which would always be true.

        Returns:
            True, for a field with a frontend var.

        Raises:
            BackendVarFormatError: If the field has no frontend var.
        """
        if self._has_no_frontend_var():
            raise self._no_frontend_var_error()
        return True

    def _no_frontend_var_error(self) -> BackendVarFormatError:
        """Build the error for using the field where a frontend var is needed.

        Returns:
            The error naming the field and how to use it in the UI instead.
        """
        path = f"{self._owner.__name__}.{self._name}" if self._owner else None
        name = f"'{path}'" if path else repr(self)
        if self._var is not None:
            msg = (
                f"{name} is the field of a state var, not the var. Use {path}"
                " to use it in the UI."
            )
        elif self._backend:
            msg = (
                f"Backend var {name} exists only on the server and has no"
                " frontend value, so it cannot be used in the UI. Use"
                f" {path}.default_value() for its default value, declare it as"
                " ClassVar[...] for a constant shared by all sessions, or use a"
                " regular state var for a value the UI should show and update."
            )
        elif getattr(self._owner, "_mixin", False):
            msg = (
                f"Var {name} is declared on a mixin state, which has no"
                " frontend vars. Access it through a state that includes the"
                " mixin instead."
            )
        else:
            msg = f"{name} has no frontend var, so it cannot be used in the UI."
        # str() raises too, so print and logging in server code reach this error.
        return BackendVarFormatError(
            f"{msg} To print or log the field itself in server code, use repr()."
        )

    def _state_of(self, instance: Any) -> Any:
        """Get the state instance holding the value read on an instance.

        Args:
            instance: The state instance the field is read on.

        Returns:
            The instance itself if its state owns the field, or its own copy of
            it, which ``super()`` reaches as the field of an ancestor state.
            Otherwise the instance of the ancestor state owning the field.
        """
        instance_type = type(instance)
        if instance_type is self._owner or _recombines(
            instance_type, self._name, self._owner
        ):
            return instance
        return _owner_state(instance, self._owner)  # pyright: ignore[reportArgumentType]

    def _get_raw(self, instance: Any) -> FIELD_TYPE | None:
        """Get the value on a state instance, never wrapped in a proxy.

        Args:
            instance: The state instance the field is read on.

        Returns:
            The value of the field.
        """
        state = self._state_of(instance)
        try:
            return state.__dict__[self._name]
        except KeyError:
            value = state.__dict__[self._name] = self.default_value()
            return value

    def __set__(self, instance: Any, value: FIELD_TYPE):
        """Set the value, marking the field dirty.

        Args:
            instance: The state instance the field is set on.
            value: The value to set.
        """
        state = (
            instance
            if type(instance) is self._owner
            else _owner_state(instance, self._owner)  # pyright: ignore[reportArgumentType]
        )
        if self._tracked:
            _check_writable(state)
        if isinstance(value, MutableProxy):
            value = value.__wrapped__  # pyright: ignore[reportAttributeAccessIssue]
        if (
            # Only values sent to the client are type checked.
            not self._backend
            and type(value) not in self._plain_types
            and not _isinstance(
                value,
                self.outer_type_,
                nested=_type_check_depth(),
                treat_var_as_type=False,
            )
        ):
            logger.error(
                f"Expected field '{type(state).__name__}.{self._name}' to receive type"
                f" '{self.outer_type_}', but got {value!r} of type '{type(value)}'."
            )
        state.__dict__[self._name] = value
        if self._tracked:
            self._mark_dirty(state)

    def _mark_dirty(self, state: Any) -> None:
        """Record that the field changed on a state instance.

        Args:
            state: The state instance holding the field.
        """
        state.dirty_vars.add(self._name)
        if not state._was_touched:
            # Assigning goes through the state's __setattr__ hook in dev mode.
            state._was_touched = True
        state._mark_dirty((self._name,))

    @overload
    def __get__(self: Field[None], instance: None, owner: Any) -> NoneVar: ...

    @overload
    def __get__(
        self: Field[bool] | Field[bool | None], instance: None, owner: Any
    ) -> BooleanVar: ...

    @overload
    def __get__(
        self: Field[int] | Field[int | None],
        instance: None,
        owner: Any,
    ) -> NumberVar[int]: ...

    @overload
    def __get__(
        self: Field[float]
        | Field[int | float]
        | Field[float | None]
        | Field[int | float | None],
        instance: None,
        owner: Any,
    ) -> NumberVar: ...

    @overload
    def __get__(
        self: Field[str] | Field[str | None], instance: None, owner: Any
    ) -> StringVar: ...

    @overload
    def __get__(
        self: Field[list[V]], instance: None, owner: Any
    ) -> ArrayVar[Sequence[V]]: ...

    @overload
    def __get__(
        self: Field[list[V] | None], instance: None, owner: Any
    ) -> ArrayVar[Sequence[V]]: ...

    @overload
    def __get__(
        self: Field[SEQUENCE_TYPE] | Field[SEQUENCE_TYPE | None],
        instance: None,
        owner: Any,
    ) -> ArrayVar[SEQUENCE_TYPE]: ...

    @overload
    def __get__(
        self: Field[SET_TYPE] | Field[SET_TYPE | None],
        instance: None,
        owner: Any,
    ) -> SetVar[SET_TYPE]: ...

    # The bounds of these type variables admit `None` (for computed vars of an
    # optional object). Matched against `Field[X | None]`, a `self` union of
    # `Field[T]` and `Field[T | None]` lets a checker solve `T` to `X | None`, so
    # the optional overload comes first, on its own.
    @overload
    def __get__(
        self: Field[MAPPING_TYPE | None], instance: None, owner: Any
    ) -> ObjectVar[MAPPING_TYPE]: ...

    @overload
    def __get__(
        self: Field[MAPPING_TYPE], instance: None, owner: Any
    ) -> ObjectVar[MAPPING_TYPE]: ...

    @overload
    def __get__(
        self: Field[SQLA_TYPE | None], instance: None, owner: Any
    ) -> ObjectVar[SQLA_TYPE]: ...

    @overload
    def __get__(
        self: Field[SQLA_TYPE], instance: None, owner: Any
    ) -> ObjectVar[SQLA_TYPE]: ...

    if TYPE_CHECKING:

        @overload
        def __get__(
            self: Field[DATACLASS_TYPE | None], instance: None, owner: Any
        ) -> ObjectVar[DATACLASS_TYPE]: ...

        @overload
        def __get__(
            self: Field[DATACLASS_TYPE], instance: None, owner: Any
        ) -> ObjectVar[DATACLASS_TYPE]: ...

    @overload
    def __get__(self, instance: None, owner: Any) -> Var[FIELD_TYPE]: ...

    @overload
    def __get__(self, instance: Any, owner: Any) -> FIELD_TYPE: ...

    def __get__(self, instance: Any, owner: Any):  # pyright: ignore [reportInconsistentOverload]
        """Get the Var on class access, or the value on instance access.

        Args:
            instance: The state instance accessing the field, or None.
            owner: The class the field is accessed through.

        Returns:
            The Var (or this field, if it has none) for class access, else the
            value, wrapped in a MutableProxy if mutable (and not a bookkeeping
            field declared with ``is_var=False``).
        """
        if instance is None:
            return self if self._var is None else self._var
        state = self._state_of(instance)
        try:
            value = state.__dict__[self._name]
        except KeyError:
            value = state.__dict__[self._name] = self.default_value()
        if (
            (value_type := type(value)) not in _SCALAR_TYPES
            and self._tracked
            and self.is_var
            and is_mutable_type(value_type)
        ):
            return MutableProxy(wrapped=value, state=state, field_name=self._name)
        return value


@overload
def field(
    default: FIELD_TYPE | MISSING_TYPE = MISSING,
    *,
    is_var: Literal[False],
    default_factory: Callable[[], FIELD_TYPE] | None = None,
) -> FIELD_TYPE: ...


@overload
def field(
    default: FIELD_TYPE | MISSING_TYPE = MISSING,
    *,
    default_factory: Callable[[], FIELD_TYPE] | None = None,
    is_var: Literal[True] = True,
) -> Field[FIELD_TYPE]: ...


def field(
    default: FIELD_TYPE | MISSING_TYPE = MISSING,
    *,
    default_factory: Callable[[], FIELD_TYPE] | None = None,
    is_var: bool = True,
) -> Field[FIELD_TYPE] | FIELD_TYPE:
    """Create a field for a state.

    Args:
        default: The default value for the field.
        default_factory: The default factory for the field.
        is_var: Whether the field is a Var.

    Returns:
        The field for the state.

    Raises:
        ValueError: If both default and default_factory are specified.
    """
    if default is not MISSING and default_factory is not None:
        msg = "cannot specify both default and default_factory"
        raise ValueError(msg)
    if default is not MISSING and not types.is_immutable(default):
        logger.warning(
            "Mutable default values are not recommended. "
            "Use default_factory instead to avoid unexpected behavior."
        )
        return Field(
            default_factory=functools.partial(copy.deepcopy, default),
            is_var=is_var,
        )
    return Field(
        default=default,
        default_factory=default_factory,
        is_var=is_var,
    )


def _linearize_bases(bases: tuple[type, ...]) -> list[type]:
    """Order the bases the way the class being created will resolve attributes.

    The class does not exist yet, so its `__mro__` cannot be read; this is the
    C3 merge `type` itself will run. A hierarchy `type` would reject linearizes
    to a prefix here, and the class creation that follows raises for it.

    Args:
        bases: The bases of the class being created.

    Returns:
        The bases and their ancestors in method resolution order.
    """
    sequences = [list(base.__mro__) for base in bases]
    sequences.append(list(bases))
    order: list[type] = []
    while True:
        sequences = [sequence for sequence in sequences if sequence]
        if not sequences:
            return order
        # compared by identity, as `type.mro()` does: a metaclass may define __eq__
        tails = [klass for sequence in sequences for klass in sequence[1:]]
        for sequence in sequences:
            head = sequence[0]
            if not any(head is klass for klass in tails):
                break
        else:
            # No valid head: `type.__new__` will reject these bases.
            return order
        order.append(head)
        for sequence in sequences:
            if sequence[0] is head:
                del sequence[0]


def _inherited_value(lookup_order: Sequence[type], name: str) -> Any:
    """Look up an inherited class attribute without running descriptors.

    Args:
        lookup_order: The bases in method resolution order.
        name: The attribute name to look up.

    Returns:
        The value the created class would resolve `name` to, or MISSING.
    """
    for klass in lookup_order:
        if name in klass.__dict__:
            return klass.__dict__[name]
    return MISSING


def _restates_type(value: Any) -> bool:
    """Whether a class attribute is a var a mixin declares without a default.

    Args:
        value: The class attribute.

    Returns:
        True for a mixin's field whose default comes from its type.
    """
    return (
        isinstance(value, Field)
        and value._default_from_type
        and getattr(value._owner, "_mixin", False)
    )


def _declared_value(lookup_order: Sequence[type], name: str) -> Any:
    """Look up the class attribute declaring a name, as `_inherited_value` does.

    A var a mixin declares without a default only restates the type of a var
    declared further along the lookup order, as re-annotating that var on a
    substate does, so that var is the one found. Only when no field further
    along declares it does the mixin's var declare it.

    Args:
        lookup_order: The bases in method resolution order.
        name: The attribute name to look up.

    Returns:
        The value declaring `name`, or MISSING.
    """
    found = MISSING
    for klass in lookup_order:
        if name not in klass.__dict__:
            continue
        value = klass.__dict__[name]
        if not _restates_type(value):
            return value if found is MISSING or isinstance(value, Field) else found
        if found is MISSING:
            found = value
    return found


_FIELD_MAP_NAMES = frozenset({"__fields__", "__own_fields__", "__inherited_fields__"})

# ``ABCMeta`` writes this onto every class it creates, so an ``ABC`` mixin carries its own.
_ABC_BOOKKEEPING_NAME = "_abc_impl"


@functools.cache
def _reserved_state_members(root: BaseStateMeta) -> dict[str, Any]:
    """Return the framework members of a root state, without Python protocols.

    Args:
        root: The state class declared with ``state_root=True``.

    Returns:
        Reserved names and their original descriptors, without invoking them.
    """
    members = {}
    for base in reversed(root.__mro__[:-1]):
        namespace = vars(base)
        members.update(
            (name, namespace.get(name))
            for name in namespace.keys() | annotations_from_namespace(namespace).keys()
            if not name.startswith("__") or name in _FIELD_MAP_NAMES
        )
    return members


def _validate_state_name(
    root: BaseStateMeta | None, name: str, value: Any = None
) -> None:
    """Reject declarations that replace framework methods or bookkeeping.

    Args:
        root: The state class whose namespace is reserved, or None for a state
            outside any hierarchy, which reserves nothing.
        name: The declared or dynamically registered name.
        value: The raw class declaration, when available.

    Raises:
        StateValueError: If a declaration uses a reserved name.
        EventHandlerShadowsBuiltInStateMethodError: If a method overrides a builtin.
    """
    if root is None:
        return
    members = _reserved_state_members(root)
    if name not in members:
        return
    from reflex_base.event import EventHandler

    method = value.__func__ if isinstance(value, (classmethod, staticmethod)) else value
    if isinstance(method, EventHandler):
        # A decorated method shadows like the function it wraps.
        method = method.fn
    if isinstance(method, FunctionType):
        if value is members[name] or getattr(method, "__override_base_method__", False):
            return
        msg = f"The event handler name `{name}` shadows a builtin State method; use a different name instead"
        raise EventHandlerShadowsBuiltInStateMethodError(msg)
    msg = f"State name `{name}` is reserved by {root.__name__}; use a different name instead."
    raise StateValueError(msg)


def _validate_inherited_members(
    root: BaseStateMeta, base: type, seen: set[str]
) -> None:
    """Check the members a Python mixin or model base adds to a state.

    Args:
        root: The state class whose namespace is reserved.
        base: A base class that is not itself a state of that root.
        seen: Names an earlier base already provides in the MRO.
    """
    is_model = isinstance(base, BaseStateMeta)
    if is_model:
        # Model fields are inherited even when an earlier base masks their
        # class attributes in the MRO.
        for member in base.__own_fields__:
            _validate_state_name(root, member)
        seen.update(base.__own_fields__)
    for member, value in vars(base).items():
        if (
            member not in seen
            and member != _ABC_BOOKKEEPING_NAME
            and not (is_model and (member in _FIELD_MAP_NAMES or member == "_mixin"))
        ):
            _validate_state_name(root, member, value)


def _validate_state_declaration(
    root: BaseStateMeta, lookup_order: list[type], namespace: dict[str, Any]
) -> None:
    """Check a state's declarations and Python mixins before it is constructed.

    Args:
        root: The state class whose namespace the new class may not shadow.
        lookup_order: The bases of the new class in method resolution order.
        namespace: The unmodified class namespace.

    Raises:
        StateValueError: If a declaration uses the name of a base's slot.
    """
    declared = namespace.keys() | annotations_from_namespace(namespace).keys()
    for member in declared:
        _validate_state_name(root, member, namespace.get(member))
    seen = set(declared)
    for base in lookup_order:
        if not declared.isdisjoint(slots := _slot_names(vars(base))):
            msg = (
                f"State names {sorted(declared.intersection(slots))} are reserved by "
                f"{base.__name__}; use different names instead."
            )
            raise StateValueError(msg)
        if not issubclass(base, root) and base not in root.__mro__:
            _validate_inherited_members(root, base, seen)
        seen.update(vars(base))


def _type_name(hint: Any) -> str:
    """Name a type hint for a message.

    Args:
        hint: The type hint.

    Returns:
        A class's qualified name, or the hint as written otherwise.
    """
    return hint.__qualname__ if isinstance(hint, type) else str(hint)


def _warn_restated_type(
    class_name: str, key: str, mixin: type, restated: Field, declared: Any
) -> None:
    """Warn when a mixin types a var as other than the var it uses is declared.

    Args:
        class_name: The qualified name of the class being created.
        key: The var name.
        mixin: The mixin declaring the var without a default.
        restated: The mixin's field.
        declared: What the var resolves to further along the lookup order.
    """
    owner = declared._owner if isinstance(declared, Field) else None
    if owner is None:
        return
    try:
        matches = types.typehint_issubclass(
            declared.annotated_type, restated.annotated_type
        )
    except TypeError:
        # A TypedDict refuses class checks, so it cannot be compared.
        return
    if matches:
        return
    # A registered state's module is rewritten; name the one it was declared in.
    module = getattr(owner, "__original_module__", owner.__module__)
    declared_type = _type_name(declared.annotated_type)
    logger.warning(
        f"The var `{key}` in {class_name} is declared as {declared_type} by "
        f"{module}.{owner.__name__}, but the mixin "
        f"{mixin.__module__}.{mixin.__name__} types it as "
        f"{_type_name(restated.annotated_type)}; the mixin's code uses the var "
        f"declared as {declared_type}"
    )


def _validate_mixin_vars(
    class_name: str,
    lookup_order: Sequence[type],
    own_fields: Mapping[str, Field],
    recombined: Set[type] = frozenset(),
    *,
    warn: bool = True,
) -> None:
    """Reject a var that two mixins not inheriting from one another both declare.

    A state combines its mixins into one coherent state, and two independent
    mixins would each use their shared var as their own. A var the class
    declares itself is the one its mixins share. A mixin's var without a
    default only types the var `_declared_value` finds further along, if any,
    for the mixin. The mixins of the parent state are left out, unless the
    class owns their members again: they were checked with it, and its vars
    may be redeclared.

    Args:
        class_name: The qualified name of the class being created.
        lookup_order: The bases of the class in method resolution order.
        own_fields: The fields the class declares itself.
        recombined: The mixins of the parent state whose members the class owns.
        warn: Whether to warn about a mixin typing a var unlike its declaration.

    Raises:
        MixinVarNameConflictError: If two such mixins declare the same var.
    """
    parent = next((base for base in lookup_order if _is_tree_state(base)), None)
    declared_by: dict[str, type] = {}
    # Not issubclass: run from `__init_subclass__`, the ABC check of a mixin
    # can use the caches of the bases of the class being created.
    for base in lookup_order:
        if not getattr(base, "_mixin", False) or (
            parent is not None and base in parent.__mro__ and base not in recombined
        ):
            continue
        for key, base_field in base.__own_fields__.items():
            if key in own_fields:
                continue
            if base_field._default_from_type:
                declared = _declared_value(lookup_order, key)
                if not _restates_type(declared):
                    if warn:
                        _warn_restated_type(class_name, key, base, base_field, declared)
                    continue
            first = declared_by.setdefault(key, base)
            if base not in first.__mro__:
                msg = (
                    f"The var `{key}` in {class_name} is declared "
                    f"by both {first.__module__}.{first.__name__} and "
                    f"{base.__module__}.{base.__name__}, mixins that do not inherit "
                    "from one another; declare it on the state, rename it in one of "
                    "them, or declare it in a mixin both inherit from"
                )
                raise MixinVarNameConflictError(msg)


def _private_prefixes(class_name: str) -> tuple[str, str]:
    """Get the prefixes of the names Python treats as private in a class body.

    A private name is a plain attribute of the class unless it is declared a
    field explicitly, as it was before fields became descriptors.

    Args:
        class_name: The name of the class being created.

    Returns:
        The dunder prefix and the prefix ``__name`` is mangled to in the class.
    """
    return "__", f"_{class_name.lstrip('_')}__"


def _unannotated_fields(
    namespace: Mapping[str, Any], private: tuple[str, ...]
) -> dict[str, Field]:
    """Get the fields a class namespace declares by value alone.

    Args:
        namespace: The class namespace.
        private: The prefixes of names that are fields only when declared as such.

    Returns:
        The fields by name.
    """
    annotations = annotations_from_namespace(namespace)
    slots = _slot_names(namespace)
    fields = {}
    for key, value in namespace.items():
        if key in annotations or key in slots:
            continue
        if isinstance(value, Field):
            if value.annotated_type is not Any:
                fields[key] = value
            else:
                fields[key] = value._replace(
                    annotated_type=Any
                    if value.default is MISSING
                    else _infer_field_type(value.default)
                )
        elif (
            not key.startswith(private)
            and not callable(value)
            and not isinstance(value, (staticmethod, classmethod, Var))
            and not _is_descriptor(value)
        ):
            fields[key] = Field._with_default(value, _infer_field_type(value))
    return fields


def _annotated_fields(
    namespace: Mapping[str, Any],
    lookup_order: Sequence[type],
    private: tuple[str, ...],
    strict: bool = False,
) -> dict[str, Field]:
    """Get the fields a class namespace declares by annotation.

    Args:
        namespace: The class namespace.
        lookup_order: The bases of the class in method resolution order.
        private: The prefixes of names that are fields only when declared as such.
        strict: Whether an annotation naming an undefined symbol raises.

    Returns:
        The fields by name.
    """
    slots = _slot_names(namespace)
    base_globals = getattr(sys.modules.get(namespace["__module__"]), "__dict__", None)
    fields = {}
    for key, annotation in annotations_from_namespace(namespace).items():
        if key in slots:
            continue
        value = namespace.get(key, MISSING)
        inherited = _declared_value(lookup_order, key)
        if (
            key.startswith(private)
            and not isinstance(value, Field)
            and not isinstance(inherited, Field)
        ):
            # A private name is a plain attribute unless declared a field, here
            # or on a base it shadows.
            continue
        declared = value if value is not MISSING else inherited
        if _is_descriptor(declared):
            # A property, computed var or other descriptor under an annotated
            # name stays as is, here or on a base; a field would shadow it.
            continue
        if value is MISSING:
            if isinstance(declared, Field) and _is_tree_state(declared._owner):
                # Re-annotating an inherited var only restates its type.
                continue
            if isinstance(declared, Field) or not callable(declared):
                # Declared by a mixin or plain base: its default applies here.
                value = declared
        # Only a field's annotation is resolved, so a symbol imported only for
        # type checking may annotate any other attribute.
        annotation = types._resolve_annotation(annotation, base_globals, strict=strict)
        if types.is_classvar(annotation):
            continue
        if value is MISSING:
            fields[key] = Field(annotated_type=annotation)
        elif isinstance(value, Field):
            fields[key] = value._replace(annotated_type=annotation)
        elif isinstance(inherited, Field):
            # A new default for an inherited field keeps its kind of field.
            fields[key] = inherited._replace(
                annotated_type=annotation, **_default_arguments(value)
            )
        else:
            fields[key] = Field._with_default(value, annotation)
    return fields


def _default_arguments(value: Any) -> dict[str, Any]:
    """Get the field arguments defaulting to a value, copied per instance if mutable.

    Args:
        value: The default value.

    Returns:
        The default and default factory arguments of a field.
    """
    if types.is_immutable(value):
        return {"default": value, "default_factory": None}
    # Copy the value once, so later changes by whoever passed it in do not
    # reach the default.
    return {
        "default": MISSING,
        "default_factory": functools.partial(copy.deepcopy, copy.deepcopy(value)),
    }


def _state_var_assignment_error(cls: type, field: Field, action: str) -> TypeError:
    """Build the error for replacing a state var through its class.

    Args:
        cls: The state class the attribute is set or deleted through.
        field: The field of the state var.
        action: What was done to the class attribute, like "assigning".

    Returns:
        The error, naming the state declaring the var and how to change its
        default there instead.
    """
    owner = field._owner or cls
    if owner is cls:
        declared = f"{owner.__name__}; {action} it on the class"
        scope = ""
    else:
        declared = (
            f"{owner.__name__}, inherited by {cls.__name__}; {action} it on "
            f"{cls.__name__}"
        )
        scope = ", which applies to every state that inherits it"
    return TypeError(
        f"{field._name!r} is a state var of {declared} would replace the var. "
        f"Set its default with {owner.__name__}.__fields__[{field._name!r}]"
        f".set_default(...){scope}, or declare class-level config as ClassVar."
    )


def _is_descriptor(value: Any) -> bool:
    """Whether a class attribute is a descriptor defining its own access, rather than a field.

    Args:
        value: The class attribute.

    Returns:
        True for properties, computed vars and other descriptors; False for
        fields and plain functions.
    """
    return hasattr(type(value), "__get__") and not isinstance(
        value, (Field, FunctionType)
    )


def _slot_names(namespace: Mapping[str, Any]) -> tuple[str, ...]:
    """Get the names a class namespace declares in ``__slots__``.

    Args:
        namespace: The class namespace, like ``vars(cls)``.

    Returns:
        The slot names; a single string declares one slot.
    """
    slots = namespace.get("__slots__", ())
    return (slots,) if isinstance(slots, str) else tuple(slots)


def _is_tree_state(cls: Any) -> bool:
    """Whether a class is a node of a state tree, rather than a mixin or root base.

    Args:
        cls: The class to check.

    Returns:
        True for state classes that are instantiated in a state tree.
    """
    return (
        isinstance(cls, BaseStateMeta)
        and not cls._mixin
        and (root := cls._reflex_state_root) is not None
        and root is not cls
    )


# Class attributes of the recombinable mixin bookkeeping: dunders, which take no
# name a state may declare.
_RECOMBINABLE = "__recombinable__"
_RECOMBINED_MEMBERS = "__recombined_members__"


def _recombinable(cls: type) -> bool | None:
    """Whether a state mixin gives a substate listing it again its own members.

    Args:
        cls: The class.

    Returns:
        The ``recombinable`` setting of the mixin, given or inherited, or None
        if it has none.
    """
    return cls.__dict__.get(_RECOMBINABLE)


def _listed_mixins(bases: Iterable[type]) -> set[type]:
    """Get the state mixins a class lists through its own bases.

    A mixin counts when the class reaches it from its bases through mixins
    alone, without passing a state of a state tree. A mixin declared with
    ``recombinable=False`` counts, but the mixins it extends are reached only
    through other paths: it keeps sharing them.

    Args:
        bases: The direct bases of the class.

    Returns:
        The mixins.
    """
    listed: set[type] = set()
    pending = list(bases)
    while pending:
        base = pending.pop()
        if base in listed or not (isinstance(base, BaseStateMeta) and base._mixin):
            continue
        listed.add(base)
        if _recombinable(base) is not False:
            pending.extend(base.__bases__)
    return listed


def _recombines(state_cls: type, name: str, state: type | None) -> bool:
    """Whether a state owns its own copy of a member an ancestor state binds.

    Args:
        state_cls: The state class.
        name: The member name.
        state: The class the member is bound to, the state or an ancestor.

    Returns:
        True if the class is an ancestor state with a mixin declaring the member
        that the state lists again and owns the members of.
    """
    mixins = state_cls.__dict__.get(_RECOMBINED_MEMBERS, {}).get(name)
    return (
        mixins is not None
        and state is not None
        and state is not state_cls
        and _is_tree_state(state)
        and any(mixin in state.__mro__ for mixin in mixins)
    )


@dataclass_transform(kw_only_default=True, field_specifiers=(field,))
class BaseStateMeta(ABCMeta):
    """Metaclass of every state class, including ``rx.State``.

    ``type(rx.State) is BaseStateMeta`` is a supported contract: a downstream
    metaclass that customizes state classes must derive from this one.

    It understands these class keywords:

    - ``state_root=True`` makes the class the root of a state hierarchy; its
      members are reserved and its subclasses may not shadow them.
    - ``mixin=True`` marks a state mixin, which is never instantiated. A class
      whose state bases are all mixins is a mixin too.
    - ``recombinable=True`` on a mixin gives a substate that lists it again,
      although its parent state has it, its own copy of the mixin's members;
      ``False`` keeps sharing the parent state's. A mixin without it takes the
      setting of the mixins it extends.

    ``_reflex_state_root`` is a reserved name: it holds the root of the class's
    hierarchy (the class itself on a root), or None outside any hierarchy.
    """

    if TYPE_CHECKING:
        __inherited_fields__: Mapping[str, Field]
        __own_fields__: dict[str, Field]
        __fields__: dict[str, Field]

        # Whether this state class is a mixin and should not be instantiated.
        _mixin: bool = False

    # The state declared with ``state_root=True`` that this class descends
    # from; its namespace is reserved for the whole hierarchy. None outside one.
    _reflex_state_root: BaseStateMeta | None = None

    def __setattr__(cls, name: str, value: Any) -> None:
        """Set a class attribute, refusing to replace a state var.

        A field is the descriptor of a state var, so assigning over it through
        the class would replace the var. Deleting the attribute first still
        replaces it on purpose, as a test patch can.

        Args:
            name: The class attribute being assigned.
            value: Its new value.

        Raises:
            TypeError: If the attribute is a state var.
        """
        # Only a declared name can resolve to a field; skip the lookup otherwise.
        existing = (
            _inherited_value(cls.__mro__, name) if name in cls.__fields__ else None
        )
        if isinstance(existing, Field):
            if value is existing:
                # Assigning the var's own field back, as a patch undoing a
                # failed assignment does, changes nothing.
                return
            raise _state_var_assignment_error(cls, existing, "assigning")
        super().__setattr__(name, value)

    def __delattr__(cls, name: str) -> None:
        """Delete a class attribute, refusing to delete a state var it inherits.

        The class does not hold an inherited var, so deleting it would fail, as
        the cleanup of a refused patch through a substate does; this names the
        var instead.

        Args:
            name: The class attribute being deleted.

        Raises:
            TypeError: If the attribute is a state var inherited from a base.
        """
        if (
            name not in cls.__dict__
            and name in cls.__fields__
            and isinstance(existing := _inherited_value(cls.__mro__, name), Field)
        ):
            raise _state_var_assignment_error(cls, existing, "deleting")
        super().__delattr__(name)

    def __new__(
        cls,
        name: str,
        bases: tuple[type, ...],
        namespace: dict[str, Any],
        mixin: bool = False,
        state_root: bool = False,
        recombinable: bool | None = None,
    ) -> type:
        """Create a new class.

        Args:
            name: The name of the class.
            bases: The bases of the class.
            namespace: The namespace of the class.
            mixin: Whether the class is a mixin and should not be instantiated.
            state_root: Whether the class defines the framework namespace that
                its subclasses may not shadow.
            recombinable: Whether a substate listing this mixin again, although
                its parent state has it, owns the mixin's members.

        Returns:
            The new class.

        Raises:
            StateValueError: If a class attribute is a dataclasses.field(...),
                or a class that is not a mixin sets ``recombinable``.
        """
        lookup_order = _linearize_bases(bases)
        state_bases = [
            base for base in bases if issubclass(base, EvenMoreBasicBaseState)
        ]
        for base in state_bases:
            if (root := base._reflex_state_root) is not None:
                _validate_state_declaration(root, lookup_order, namespace)
                break

        mixin = mixin or (
            bool(state_bases) and all(base._mixin for base in state_bases)
        )
        if not mixin:
            if recombinable is not None:
                msg = f"{name} sets recombinable, which only a mixin state takes."
                raise StateValueError(msg)
        elif recombinable is None:
            listed = _listed_mixins(bases)
            recombinable = next(
                (
                    flag
                    for base in lookup_order
                    if base in listed and (flag := _recombinable(base)) is not None
                ),
                None,
            )
        inherited_fields: dict[str, Field] = {}
        for base in reversed(lookup_order):
            if isinstance(base, BaseStateMeta):
                inherited_fields.update(base.__own_fields__)
            elif base is not object:
                # A plain base's annotated backend attributes are fields of the
                # states using it.
                inherited_fields.update(
                    (key, value)
                    for key, value in _annotated_fields(
                        vars(base), base.__mro__[1:], _private_prefixes(base.__name__)
                    ).items()
                    if key.startswith("_")
                )
        for key, value in namespace.items():
            if isinstance(value, dataclasses.Field):
                msg = (
                    f"{name}.{key} uses dataclasses.field(...), which state "
                    "classes do not support. Use rx.field(...) instead."
                )
                raise StateValueError(msg)
        private = _private_prefixes(name)
        own_fields = _unannotated_fields(namespace, private) | _annotated_fields(
            namespace, lookup_order, private, strict=True
        )
        annotations = annotations_from_namespace(namespace)
        for key, value in namespace.items():
            if (
                key in inherited_fields
                # Annotated names, like ClassVars, are declared as annotated.
                and key not in annotations
                and not isinstance(value, Field)
                and not callable(value)
                and not _is_descriptor(value)
            ):
                # A new default for an inherited field declares a field of its own.
                own_fields[key] = inherited_fields[key]._replace(
                    **_default_arguments(value)
                )
        _validate_mixin_vars(
            f"{namespace['__module__']}.{name}", lookup_order, own_fields
        )

        # The fields are the class attributes: descriptors storing the values.
        namespace.update(own_fields)
        namespace["__own_fields__"] = own_fields
        namespace["__inherited_fields__"] = inherited_fields
        namespace["__fields__"] = inherited_fields | own_fields
        namespace["_mixin"] = mixin
        if recombinable is not None:
            # A dunder, so the setting takes no name of the state's namespace.
            namespace[_RECOMBINABLE] = recombinable
        new_cls = super().__new__(cls, name, bases, namespace)
        if state_root:
            new_cls._reflex_state_root = new_cls
        return new_cls


class EvenMoreBasicBaseState(metaclass=BaseStateMeta):
    """A simplified base state class that provides basic functionality."""

    def __init__(
        self,
        **kwargs,
    ):
        """Initialize the state with the given kwargs.

        Args:
            **kwargs: The kwargs to pass to the state.
        """
        super().__init__()
        fields = type(self).__fields__
        for key, value in kwargs.items():
            if key in fields:
                vars(self)[key] = value
            else:
                object.__setattr__(self, key, value)

    def set(self, **kwargs):
        """Mutate the state by setting the given kwargs. Returns the state.

        Args:
            **kwargs: The kwargs to set.

        Returns:
            The state with the fields set to the given kwargs.
        """
        for key, value in kwargs.items():
            setattr(self, key, value)
        return self

    @classmethod
    def get_fields(cls) -> Mapping[str, Field]:
        """Get the fields of the component.

        Returns:
            The fields of the component.
        """
        return cls.__fields__

    @classmethod
    def add_field(cls, name: str, var: Var, default_value: Any):
        """Add a field to the class after class definition.

        Used by State.add_var() to correctly handle the new variable.

        Args:
            name: The name of the field to add.
            var: The variable to add a field for.
            default_value: The default value of the field.
        """
        new_field = Field._with_default(default_value, var._var_type)
        cls.__fields__[name] = new_field
        setattr(cls, name, new_field)
        new_field.__set_name__(cls, name)


EMPTY_VAR_STR: Var[str] = LiteralVar.create("")
EMPTY_VAR_INT: Var[int] = LiteralVar.create(0)
