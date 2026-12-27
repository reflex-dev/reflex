"""Tests for reflex_base.vars.base state metaclass field handling."""

import dataclasses
import datetime
import decimal
import enum
import gc
import logging
import os
import pickle
import subprocess
import sys
import threading
import traceback
import typing
import weakref
from abc import ABC, abstractmethod
from collections.abc import Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, ClassVar, Generic, Literal, Self, TypedDict, TypeVar
from unittest import mock

import pytest
from pytest_mock import MockerFixture
from reflex_base import constants
from reflex_base.components.component import LiteralComponentVar
from reflex_base.constants import RouteArgType
from reflex_base.constants.colors import Color
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.environment import _load_dotenv_from_files, environment
from reflex_base.event import LiteralEventChainVar, LiteralEventVar
from reflex_base.utils import serializers
from reflex_base.utils.exceptions import (
    BackendVarFormatError,
    MixinVarNameConflictError,
    ReflexRuntimeError,
    StateValueError,
)
from reflex_base.utils.imports import ImportVar
from reflex_base.utils.types import get_field_type
from reflex_base.vars.base import (
    _ABC_BOOKKEEPING_NAME,
    FIELD_TYPE,
    GLOBAL_CACHE,
    BaseStateMeta,
    CachedVarOperation,
    CustomVarOperation,
    EvenMoreBasicBaseState,
    Field,
    LiteralVar,
    StateOperation,
    Var,
    VarData,
    _global_vars,
    _is_tree_state,
    _linearize_bases,
    _type_check_depth,
    _validate_state_name,
    cached_property,
    cached_property_no_lock,
    computed_var,
    field,
    figure_out_type,
    get_leaf_vars,
    get_uuid_string_var,
    var_operation,
    var_operation_return,
)
from reflex_base.vars.color import LiteralColorVar
from reflex_base.vars.function import (
    ArgsFunctionOperation,
    ArgsFunctionOperationBuilder,
    FunctionStringVar,
    FunctionVar,
    VarOperationCall,
)
from reflex_base.vars.number import NumberVar
from reflex_base.vars.object import LiteralObjectVar, ObjectItemOperation, ObjectVar
from reflex_base.vars.sequence import (
    ArraySliceOperation,
    ArrayVar,
    ConcatVarOperation,
    LiteralArrayVar,
    LiteralRangeVar,
    StringVar,
)
from reflex_base.vars.set import LiteralSetVar, SetVar
from typing_extensions import TypeAliasType, TypeVarTuple

import reflex as rx
from reflex.istate.data import ReflexURLCastedVar, RouterDataVar
from reflex.istate.proxy import MutableProxy
from reflex.minify import StateEntry, get_state_full_path
from reflex.state import BaseState, State, _override_base_method
from tests.units.field_errors import backend_var_error, mixin_var_error
from tests.units.minify_helpers import install_config, set_minify_modes

_MARKER_ATTR = "_marker"


@pytest.mark.parametrize("size", [0, 1, 100, 101, 1000])
def test_mapping_type_inference_bounds_iteration(size):
    """Sampling does not iterate or retrieve values beyond the first 100 items."""
    keys_seen = []
    values_seen = []

    class CountingMapping(Mapping):
        def __len__(self):
            return size

        def __iter__(self):
            for index in range(size):
                keys_seen.append(index)
                yield index

        def __getitem__(self, key):
            values_seen.append(key)
            return str(key)

    expected = Mapping[int, str] if size else Mapping[typing.NoReturn, typing.NoReturn]
    assert figure_out_type(CountingMapping()) == expected
    sampled = list(range(min(size, 100)))
    assert keys_seen == sampled * 2
    assert values_seen == sampled


def test_mapping_type_inference_preserves_sample_boundary():
    """The hundredth item contributes types, while later items do not."""
    value: dict[Any, Any] = dict.fromkeys(range(99), 1)
    value["last sampled"] = "included"
    value[1.5] = ["not sampled"]
    assert figure_out_type(value) == Mapping[int | str, int | str]


def test_custom_field_attr_survives_annotated_rebuild():
    """A custom attribute on an annotated Field survives a rebuild."""
    f = field("x")
    setattr(f, _MARKER_ATTR, "tag")

    class MyState(EvenMoreBasicBaseState):
        name: str = f  # pyright: ignore[reportAssignmentType]

    rebuilt = MyState.get_fields()["name"]
    assert getattr(rebuilt, _MARKER_ATTR, None) == "tag"
    assert rebuilt.annotated_type is str


def test_custom_field_attr_survives_unannotated_rebuild():
    """A custom attribute survives an inferred-type Field rebuild."""
    f = field(0)
    setattr(f, _MARKER_ATTR, "tag")

    class MyState(EvenMoreBasicBaseState):
        count = f

    rebuilt = MyState.get_fields()["count"]
    assert getattr(rebuilt, _MARKER_ATTR, None) == "tag"
    assert rebuilt.annotated_type is int


def test_custom_field_attr_survives_unannotated_factory_rebuild():
    """A custom attribute survives a default-factory Field rebuild."""
    f = field(default_factory=list)
    setattr(f, _MARKER_ATTR, "tag")

    class MyState(EvenMoreBasicBaseState):
        items = f

    rebuilt = MyState.get_fields()["items"]
    assert getattr(rebuilt, _MARKER_ATTR, None) == "tag"
    assert rebuilt.annotated_type is Any


def test_reserved_annotation_attr_not_copied():
    """A custom `annotation` attr must not make the rebuilt Field look pydantic.

    get_field_type duck-types __fields__ entries on `.annotation`, so copying
    it would shadow the real class annotation.
    """
    f = field("x")
    f.annotation = int  # pyright: ignore[reportAttributeAccessIssue]

    class MyState(EvenMoreBasicBaseState):
        name: str = f  # pyright: ignore[reportAssignmentType]

    rebuilt = MyState.get_fields()["name"]
    assert "annotation" not in rebuilt.__dict__
    assert get_field_type(MyState, "name") is str


def test_custom_attr_is_carried_by_reference():
    """Custom attrs land on the rebuilt Field as the same objects.

    Identity is what tag consumers rely on (e.g. stateful callable markers
    must not run as clones), and any copy scheme would break it. The lock
    also guards the old failure mode directly: deep-copying carried attrs
    raised ``TypeError: cannot pickle '_thread.lock' object``.
    """

    class Check:
        def __init__(self) -> None:
            self.lock = threading.Lock()

    check = Check()
    f = field("x")
    f._check = check  # pyright: ignore[reportAttributeAccessIssue]

    class MyState(EvenMoreBasicBaseState):
        name: str = f  # pyright: ignore[reportAssignmentType]

    rebuilt = MyState.get_fields()["name"]
    assert rebuilt._check is check  # pyright: ignore[reportAttributeAccessIssue]


@pytest.mark.parametrize(
    ("name", "annotated"),
    [("item", True), ("item", False), ("_item", True), ("_item", False)],
)
def test_dataclasses_field_default_raises(name: str, annotated: bool):
    """A dataclasses.field(...) default names the var and points to rx.field.

    Args:
        name: A frontend or backend var name.
        annotated: Whether the var has a type annotation.
    """
    namespace = {"__module__": __name__, name: dataclasses.field(default_factory=list)}
    if annotated:
        namespace["__annotations__"] = {name: list}
    with pytest.raises(StateValueError, match=rf"MyState\.{name}.*rx\.field"):
        type("MyState", (EvenMoreBasicBaseState,), namespace)


def _type_alias_types() -> list[type]:
    native = getattr(typing, "TypeAliasType", None)
    return (
        [TypeAliasType] if native in (None, TypeAliasType) else [TypeAliasType, native]
    )


@pytest.mark.parametrize("alias_cls", _type_alias_types())
def test_guess_type_resolves_type_alias(alias_cls: type) -> None:
    """A TypeAliasType (PEP 695 ``type`` statement) resolves to its value.

    State var annotations like ``type Key = Literal[...]`` reach guess_type as
    a TypeAliasType, which must be unwrapped instead of raising TypeError.
    """
    alias = alias_cls("ChartKey", Literal["day", "week"])

    var = Var(_js_expr="key", _var_type=alias).guess_type()
    assert isinstance(var, StringVar)
    assert var._var_type == Literal["day", "week"]

    optional_var = Var(_js_expr="key", _var_type=alias | None).guess_type()
    assert isinstance(optional_var, StringVar)


@pytest.mark.parametrize("alias_cls", _type_alias_types())
def test_guess_type_resolves_parameterized_type_alias(alias_cls: type) -> None:
    """A subscripted generic alias (``type Keys[T] = list[T]``) resolves.

    The subscription keeps the TypeAliasType as the origin, so resolution has
    to substitute the alias's type parameters into its value.
    """
    t = TypeVar("t")
    keys = alias_cls("Keys", list[t], type_params=(t,))  # pyright: ignore[reportGeneralTypeIssues]

    var = Var(_js_expr="keys", _var_type=keys[str]).guess_type()
    assert isinstance(var, ArrayVar)
    assert var._var_type == list[str]

    optional_var = Var(_js_expr="keys", _var_type=keys[str] | None).guess_type()
    assert isinstance(optional_var, ArrayVar)

    k = TypeVar("k")
    v = TypeVar("v")
    # value's __parameters__ order (v, k) differs from type_params (k, v)
    pair = alias_cls("Pair", dict[v, k], type_params=(k, v))  # pyright: ignore[reportGeneralTypeIssues]
    pair_var = Var(_js_expr="pair", _var_type=pair[str, int]).guess_type()
    assert isinstance(pair_var, ObjectVar)
    assert pair_var._var_type == dict[int, str]


@pytest.mark.parametrize("alias_cls", _type_alias_types())
def test_guess_type_resolves_variadic_type_alias(alias_cls: type) -> None:
    """A variadic alias (``type Tup[*Ts] = tuple[*Ts]``) keeps all arguments.

    The TypeVarTuple must absorb every remaining subscription argument, not
    just the one a plain positional zip would pair it with.
    """
    ts = TypeVarTuple("ts")
    tup = alias_cls("Tup", tuple[*ts], type_params=(ts,))  # pyright: ignore[reportGeneralTypeIssues]
    var = Var(_js_expr="t", _var_type=tup[str, int]).guess_type()
    assert isinstance(var, ArrayVar)
    assert var._var_type == tuple[str, int]

    t = TypeVar("t")
    prefixed = alias_cls("Prefixed", dict[t, tuple[*ts]], type_params=(t, ts))  # pyright: ignore[reportGeneralTypeIssues]
    prefixed_var = Var(_js_expr="p", _var_type=prefixed[str, int, float]).guess_type()
    assert isinstance(prefixed_var, ObjectVar)
    assert prefixed_var._var_type == dict[str, tuple[int, float]]

    suffixed = alias_cls("Suffixed", dict[t, tuple[*ts]], type_params=(ts, t))  # pyright: ignore[reportGeneralTypeIssues]
    suffixed_var = Var(_js_expr="s", _var_type=suffixed[int, float, str]).guess_type()
    assert isinstance(suffixed_var, ObjectVar)
    assert suffixed_var._var_type == dict[str, tuple[int, float]]


@pytest.mark.parametrize("alias_cls", _type_alias_types())
def test_state_var_type_alias(alias_cls: type) -> None:
    """A state var annotated with a TypeAliasType compiles."""
    chart_key = alias_cls("ChartKey", Literal["day", "week"])

    class TypeAliasState(State):
        key: chart_key = "day"  # pyright: ignore[reportInvalidTypeForm]

    assert isinstance(TypeAliasState.key, StringVar)
    assert TypeAliasState.key._var_type == Literal["day", "week"]


@pytest.mark.parametrize(
    "shape",
    [
        "single",
        "diamond",
        "shared_via_two_bases",
        "base_of_a_base",
        "three_bases",
        "ancestor_listed_after_descendant",
    ],
)
def test_linearize_bases_matches_real_mro(shape: str) -> None:
    """The pre-creation linearization equals the MRO `type` builds.

    Args:
        shape: The inheritance shape to build.
    """
    a = type("A", (), {})
    b = type("B", (a,), {})
    c = type("C", (a,), {})
    d = type("D", (), {})
    bases: tuple[type, ...] = {
        "single": (b,),
        "diamond": (b, c),
        "shared_via_two_bases": (type("E", (b,), {}), type("F", (c,), {})),
        "base_of_a_base": (b, a),
        "three_bases": (b, c, d),
        # C3 keeps `a` ahead of `d` here, though `d` sits earlier in the first
        # base's own MRO
        "ancestor_listed_after_descendant": (type("G", (a, d), {}), a),
    }[shape]

    created = type("Created", bases, {})
    assert _linearize_bases(bases) == list(created.__mro__[1:])


def test_linearize_bases_without_bases() -> None:
    """A class with no bases has nothing to inherit from."""
    assert _linearize_bases(()) == []


def test_linearize_bases_compares_by_identity() -> None:
    """A metaclass defining __eq__ must not confuse the linearization."""

    class EqMeta(type):
        def __eq__(cls, other: object) -> bool:
            return True

        def __hash__(cls) -> int:
            return 1

    a = EqMeta("A", (), {})
    b = EqMeta("B", (a,), {})
    c = EqMeta("C", (a,), {})
    created = EqMeta("Created", (b, c), {})

    # `==` between these classes is always True, so compare element identities
    assert all(
        left is right
        for left, right in zip(
            _linearize_bases((b, c)), created.__mro__[1:], strict=True
        )
    )


def test_var_data_merge_collects_field_names():
    """Merging vars of one state keeps every field name, deduped and in order."""
    merged = VarData.merge(
        VarData(state="s", field_name="a"),
        VarData(state="s", field_name="b"),
        VarData(state="s", field_name="a"),
    )

    assert merged is not None
    assert dict(merged.field_dependencies) == {"s": ("a", "b")}
    # `field_name` stays the first, so existing single-field readers are intact.
    assert merged.field_name == "a"


def test_var_data_merge_keeps_field_names_of_every_state():
    """A var spanning several states keeps each state's own fields.

    Fields stay grouped by the state that owns them, so a dependency on a
    composite var tracks every field it reads rather than only those of
    whichever state happened to merge first.
    """
    merged = VarData.merge(
        VarData(state="s", field_name="a"),
        VarData(state="other", field_name="b"),
        VarData(state="s", field_name="c"),
    )

    assert merged is not None
    assert dict(merged.field_dependencies) == {"s": ("a", "c"), "other": ("b",)}
    # The fallback accessors report the first state and its first field only.
    assert merged.state == "s"
    assert merged.field_name == "a"


def test_var_data_field_dependencies_round_trip():
    """`state`/`field_name` are the shorthand for a single-field mapping."""
    assert dict(VarData(state="s", field_name="a").field_dependencies) == {"s": ("a",)}
    # A state with no named field is still recorded: many vars carry only the
    # state, for its imports and hooks, and read no field.
    assert dict(VarData(state="s").field_dependencies) == {"s": ()}
    assert dict(VarData().field_dependencies) == {}
    # The canonical form wins over the shorthand.
    assert dict(
        VarData(
            state="ignored",
            field_name="ignored",
            field_dependencies={"s": ("a",), "other": ("b",)},
        ).field_dependencies
    ) == {"s": ("a",), "other": ("b",)}


def test_var_data_field_name_reports_the_first_field():
    """`field_name` reports the first field of the first state."""
    assert VarData(field_name="a").field_name == "a"
    assert VarData(field_dependencies={"s": ("a", "b")}).field_name == "a"
    assert VarData().field_name == ""


def test_var_data_position_is_deprecated_and_ignored():
    """Hooks of different positions merge, in order, instead of raising."""
    with mock.patch("reflex_base.utils.console.deprecate") as deprecate:
        internal = VarData(
            hooks=["const a = 1"], position=constants.Hooks.HookPosition.INTERNAL
        )
        post = VarData(
            hooks=["const b = a"], position=constants.Hooks.HookPosition.POST_TRIGGER
        )
    assert deprecate.call_count == 2
    merged = VarData.merge(internal, post)
    assert merged is not None
    assert merged.hooks == ("const a = 1", "const b = a")


def test_serializer_attribute_error_is_not_masked() -> None:
    """An AttributeError raised inside a serializer surfaces chained, with its own frame."""

    class Point:
        pass

    def serialize_point(value: Point) -> str:
        return value.label  # pyright: ignore[reportAttributeAccessIssue]

    serializers.serializer(serialize_point)
    try:
        with pytest.raises(ReflexRuntimeError, match=r"_cached_var_name") as exc_info:
            str(LiteralVar.create([Point()]))
    finally:
        serializers.SERIALIZERS.pop(Point)
        serializers.SERIALIZER_TYPES.pop(Point)
        serializers.get_serializer.cache_clear()
        serializers.get_serializer_type.cache_clear()
    cause = exc_info.value.__cause__
    assert isinstance(cause, AttributeError)
    assert "'label'" in str(cause)
    assert traceback.extract_tb(cause.__traceback__)[-1].name == "serialize_point"


def test_cached_var_attribute_error_is_chained() -> None:
    """An AttributeError raised in a cached var computation surfaces as the cause."""

    @dataclasses.dataclass(eq=False, frozen=True, slots=True)
    class BrokenVar(CachedVarOperation, Var):
        @cached_property_no_lock
        def _cached_var_name(self) -> str:
            return "broken"

        @cached_property_no_lock
        def _cached_get_all_var_data(self):
            msg = "the real error message"
            raise AttributeError(msg)

    with pytest.raises(ReflexRuntimeError, match="the real error message") as exc_info:
        BrokenVar(_js_expr="")._get_all_var_data()
    assert isinstance(exc_info.value.__cause__, AttributeError)
    assert str(exc_info.value.__cause__) == "the real error message"


class _CachedValue:
    """A mutable input with an explicitly resettable derived value."""

    _reflex_cache_result: object

    def __init__(self, value: str):
        """Store the input.

        Args:
            value: The value to cache.
        """
        self.value = value

    @cached_property
    def result(self) -> list[str]:
        """Return the derived value.

        Returns:
            A fresh list containing the input.
        """
        return [self.value]


def test_cached_property_identity_and_reset():
    """Local keys isolate instances and survive explicit cache resets."""
    first = _CachedValue("first")
    second = _CachedValue("second")
    result = first.result
    assert first.result is result
    assert second.result == ["second"]
    first.value = "changed"
    assert first.result is result
    GLOBAL_CACHE.clear()
    assert first.result == ["changed"]
    assert first.result is not result


def test_cached_property_pickle_does_not_reuse_another_instances_key():
    """Deserialized keys must not collide with live cache entries."""
    original = _CachedValue("original")
    assert original.result == ["original"]
    restored = pickle.loads(pickle.dumps(original))
    restored.value = "restored"
    assert restored.result == ["restored"]
    assert original.result == ["original"]


def test_cached_property_releases_entry_with_instance():
    """Destroying an instance removes its cached value."""
    value = _CachedValue("temporary")
    assert value.result == ["temporary"]
    key = value._reflex_cache_result
    reference = weakref.ref(value)
    del value
    gc.collect()
    assert reference() is None
    assert key not in GLOBAL_CACHE


def test_literal_var_dispatch_follows_later_registrations():
    """A literal class registered after a lookup wins the next lookup for its type."""

    class Coordinate:
        """A value no literal Var claims yet."""

        def __init__(self, x: int):
            """Store the coordinate.

            Args:
                x: The coordinate value.
            """
            self.x = x

    from reflex_base.utils import serializers
    from reflex_base.vars import base

    var_subclasses = len(base._var_subclasses)
    literal_subclasses = len(base._var_literal_subclasses)
    try:

        @serializers.serializer
        def serialize_coordinate(value: Coordinate) -> str:
            """Serialize a coordinate.

            Args:
                value: The coordinate.

            Returns:
                Its string form.
            """
            return f"coordinate-{value.x}"

        assert str(LiteralVar.create(Coordinate(1))) == '"coordinate-1"'

        class CoordinateVar(Var[Coordinate], python_types=Coordinate):
            """A Var holding a coordinate."""

        class LiteralCoordinateVar(LiteralVar, CoordinateVar):
            """A literal coordinate Var."""

            @classmethod
            def create(cls, value: Coordinate, _var_data=None):
                """Create the literal.

                Args:
                    value: The coordinate.
                    _var_data: Unused metadata.

                Returns:
                    A Var with the coordinate's expression.
                """
                return Var(_js_expr=f"[{value.x}]", _var_type=Coordinate)

        assert str(LiteralVar.create(Coordinate(2))) == "[2]"
    finally:
        serializers.SERIALIZERS.pop(Coordinate)
        serializers.SERIALIZER_TYPES.pop(Coordinate)
        serializers.get_serializer.cache_clear()
        serializers.get_serializer_type.cache_clear()
        del base._var_subclasses[var_subclasses:]
        del base._var_literal_subclasses[literal_subclasses:]
        base._clear_var_subclass_lookup_caches()
        base._literal_var_by_type.clear()


def test_literal_var_dispatch_sees_through_proxies(clean_registration_context):
    """Proxies of different values dispatch on the wrapped value, not the proxy type.

    Args:
        clean_registration_context: An isolated state registry.
    """
    from reflex_base.vars import base

    state_cls = type(
        "ProxyDispatchState",
        (BaseState,),
        {
            "__module__": __name__,
            "__annotations__": {"mapping": dict[str, int], "items": list[int]},
            "mapping": {"a": 1},
            "items": [1, 2],
        },
    )
    state = state_cls()
    try:
        assert str(LiteralVar.create(state.mapping)) == '({ ["a"] : 1 })'  # pyright: ignore [reportAttributeAccessIssue]
        assert str(LiteralVar.create(state.items)) == "[1, 2]"  # pyright: ignore [reportAttributeAccessIssue]
        assert MutableProxy not in base._literal_var_by_type
    finally:
        base._literal_var_by_type.clear()


def test_guess_type_dispatch_follows_later_registrations():
    """A Var subclass registered after a guess wins the next guess for its type."""

    class Tags(list):
        """A list type no Var subclass claims yet."""

    from reflex_base.vars import base

    var_subclasses = len(base._var_subclasses)
    tags = Var(_js_expr="tags", _var_type=Tags)
    try:
        assert isinstance(tags.guess_type(), ArrayVar)
        assert isinstance(tags.guess_type(), ArrayVar)

        class TagsVar(ArrayVar, python_types=Tags):
            """A Var holding tags."""

        assert isinstance(tags.guess_type(), TagsVar)
    finally:
        del base._var_subclasses[var_subclasses:]
        base._clear_var_subclass_lookup_caches()


def test_guess_type_with_an_unhashable_var_type():
    """A var type that cannot be a cache key is still guessed."""
    var = Var(_js_expr="x", _var_type=typing.Annotated[int, []])
    assert isinstance(var.guess_type(), NumberVar)
    assert isinstance(var.guess_type(), NumberVar)


def test_cached_property_releases_entries_across_a_hierarchy():
    """Every cached property of a class and its bases is released with the instance."""

    class Base:
        @cached_property
        def first(self) -> list[int]:
            return [1]

    class Child(Base):
        @cached_property
        def second(self) -> list[int]:
            return [2]

        @cached_property
        def never_read(self) -> list[int]:
            return [3]

    child = Child()
    assert child.first == [1]
    assert child.second == [2]
    keys = [
        child.__dict__["_reflex_cache_first"],
        child.__dict__["_reflex_cache_second"],
    ]
    assert all(key in GLOBAL_CACHE for key in keys)
    del child
    gc.collect()
    assert not any(key in GLOBAL_CACHE for key in keys)


def test_cached_property_keeps_running_an_inherited_del():
    """A __del__ the owner inherits still runs after its cached entries are released."""
    deleted = []

    class Base:
        def __del__(self):
            deleted.append(type(self).__name__)

    class Child(Base):
        @cached_property
        def value(self) -> list[int]:
            return [1]

    child = Child()
    assert child.value == [1]
    key = child.__dict__["_reflex_cache_value"]
    del child
    gc.collect()
    assert deleted == ["Child"]
    assert key not in GLOBAL_CACHE


def _operand_with_var_data() -> NumberVar[int]:
    """Build an operand carrying imports and hooks worth losing.

    Returns:
        A number Var whose VarData has to survive into any operation built from it.
    """
    return Var(
        _js_expr="operandValue",
        _var_data=VarData(
            imports={"operand-lib": [ImportVar(tag="operandThing")]},
            hooks={"const operand = useOperand()": None},
        ),
    ).to(int)


@pytest.mark.parametrize(
    ("build", "expected_js"),
    [
        pytest.param(lambda v: v + 1, "(operandValue + 1)", id="add"),
        pytest.param(lambda v: v - 1, "(operandValue - 1)", id="subtract"),
        pytest.param(lambda v: v > 1, "(operandValue > 1)", id="greater_than"),
        pytest.param(
            lambda v: v.bool() & v.bool(),
            "pyAnd(isTrue(operandValue), () => (isTrue(operandValue)))",
            id="logical_and",
        ),
        pytest.param(lambda v: v.to_string().lower(), None, id="string_lower"),
        pytest.param(lambda v: v.to(ArrayVar).length(), None, id="array_length"),
        pytest.param(lambda v: v.to(ObjectVar).keys(), None, id="object_keys"),
        pytest.param(lambda v: (v + 1) * 2 > 3, None, id="chained"),
    ],
)
def test_var_operation_operands_do_not_register_global_vars(
    build: typing.Callable[[NumberVar[int]], Var], expected_js: str | None
) -> None:
    """Building an operation leaves the module-global var registry alone.

    Operation bodies interpolate their operands with ``!s``, which renders the
    expression directly. Interpolating them with ``{}`` instead would hash each
    operand, register it in ``_global_vars`` forever — a leak that grows with
    every operation an app builds — and emit a tag the result then has to
    regex-decode back out, all to recover VarData that ``_args`` already
    carries.

    Args:
        build: Builds the operation from an operand.
        expected_js: The expected JavaScript, when it is short enough to pin.
    """
    operand = _operand_with_var_data()

    before = len(_global_vars)
    result = build(operand)
    assert len(_global_vars) == before

    if expected_js is not None:
        assert str(result) == expected_js


def test_var_operation_rolls_up_operand_var_data() -> None:
    """An operand's imports and hooks still reach the operation it is used in.

    They arrive through ``CustomVarOperation._args`` rather than through a tag
    decoded out of the returned expression, which is what makes ``!s`` safe.
    """
    operand = _operand_with_var_data()

    var_data = (operand + 1)._get_all_var_data()

    assert var_data is not None
    assert dict(var_data.imports)["operand-lib"] == (ImportVar(tag="operandThing"),)
    assert "const operand = useOperand()" in var_data.hooks


def test_var_operation_body_created_var_still_tags() -> None:
    """A var built inside a body is not an operand and must keep its tag.

    ``_args`` only carries what was passed in, so a var the body creates itself
    reaches the operation solely through the returned expression. It therefore
    interpolates with ``{}``, and ``!s`` would silently drop its imports.
    """

    @var_operation
    def op_with_derived(value: Var):
        derived = Var(
            _js_expr="derivedHelper",
            _var_data=VarData(imports={"derived-lib": [ImportVar(tag="helper")]}),
        )
        return var_operation_return(f"({value!s} + {derived})", var_type=int)

    result = op_with_derived(Var(_js_expr="a").to(int))

    var_data = result._get_all_var_data()
    assert var_data is not None
    assert dict(var_data.imports)["derived-lib"] == (ImportVar(tag="helper"),)
    assert str(result) == "(a + derivedHelper)"


# Decorators whose function body builds a var operation's expression out of the
# function's own parameters. ``var_operation`` wraps every argument with
# ``LiteralVar.create``, so inside these bodies every parameter is a Var.
_OPERAND_BUILDER_DECORATORS = frozenset({
    "var_operation",
    "binary_number_operation",
    "comparison_operator",
})
# Plain helpers called only from such a body, mapped to the parameters the
# operation forwards its operands into. Their other parameters are ordinary
# Python values that never carried a tag to begin with.
_OPERAND_BUILDER_FUNCTIONS = {"date_compare_operation": frozenset({"lhs", "rhs"})}


def test_var_operation_bodies_interpolate_operands_with_str() -> None:
    """No operation body interpolates an operand without ``!s``.

    The rule is checked against the source rather than per operation, because
    a missed one changes no behaviour: the rendered JavaScript and the merged
    VarData come out identical, and only the leak and the cost give it away.
    A var the body creates itself is not a parameter, so it is not flagged.
    """
    import ast
    import pathlib

    from reflex_base.vars import base as base_module

    offenders: list[str] = []
    for path in sorted(pathlib.Path(base_module.__file__).parent.glob("*.py")):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            decorators = {d.id for d in node.decorator_list if isinstance(d, ast.Name)}
            if decorators & _OPERAND_BUILDER_DECORATORS:
                params = {arg.arg for arg in node.args.args}
            elif node.name in _OPERAND_BUILDER_FUNCTIONS:
                params = _OPERAND_BUILDER_FUNCTIONS[node.name]
            else:
                continue
            for joined in ast.walk(node):
                if not isinstance(joined, ast.JoinedStr):
                    continue
                for value in joined.values:
                    if (
                        isinstance(value, ast.FormattedValue)
                        and isinstance(value.value, ast.Name)
                        and value.value.id in params
                        and value.conversion != ord("s")
                    ):
                        offenders.append(
                            f"{path.name}:{value.lineno} {node.name} "
                            f"interpolates operand {value.value.id!r} without !s"
                        )

    assert not offenders, (
        "Var operation bodies must interpolate their operands with !s, which "
        "renders the expression directly; plain {} hashes the operand and "
        "registers it in _global_vars forever to recover VarData that _args "
        "already carries:\n  " + "\n  ".join(offenders)
    )


def test_var_operation_str_interpolation_matches_tagged_form() -> None:
    """``!s`` renders exactly what a tagged interpolation decodes down to.

    ``Var.__format__`` emits a tag followed by the expression, and the Var it
    is interpolated into strips the tag back off in ``__post_init__``. ``!s``
    just skips the round trip, so the two have to agree.
    """
    operand = _operand_with_var_data()

    tagged = Var(_js_expr=f"wrap({operand})").to(int)
    untagged = Var(_js_expr=f"wrap({operand!s})").to(int)

    assert str(tagged) == str(untagged) == "wrap(operandValue)"


def test_uuid_string_var_memoizes_with_inline_callback():
    """The UUID hook passes ``useMemo`` an inline callback, as React Compiler requires."""
    uuid_var = get_uuid_string_var()
    var_data = uuid_var._get_all_var_data()

    assert var_data is not None
    assert list(var_data.hooks) == [
        f"const {uuid_var._js_expr} = useMemo(() => generateUUID(), [])"
    ]


@pytest.mark.parametrize(
    "name",
    [
        "_init_bookkeeping",
        "_get_root_state",
        "_was_touched",
        "dirty_vars",
        "get_fields",
        "get_full_name",
        "computed_vars",
        "__fields__",
        "setvar",
    ],
)
@pytest.mark.parametrize("annotated", [False, True])
def test_reserved_state_var(name: str, annotated: bool, clean_registration_context):
    """Reject framework names before state initialization can call them.

    Args:
        name: The reserved member to shadow.
        annotated: Whether to explicitly annotate the variable.
        clean_registration_context: An isolated state registry.
    """
    namespace = {"__module__": __name__, "__qualname__": "ShadowState", name: 7}
    if annotated:
        namespace["__annotations__"] = {name: int}
    with pytest.raises(StateValueError, match=name):
        type("ShadowState", (BaseState,), namespace)


def test_reserved_annotation_only(clean_registration_context):
    """Reject a reserved var even when no default is declared.

    Args:
        clean_registration_context: An isolated state registry.
    """
    with pytest.raises(StateValueError, match="_init_bookkeeping"):

        class ShadowState(BaseState):
            _init_bookkeeping: int


def test_reserved_mixin_var(clean_registration_context):
    """Reject a reserved var from an ordinary Python mixin where a state inherits it.

    Args:
        clean_registration_context: An isolated state registry.
    """
    mixin = type("Mixin", (), {"__module__": __name__, "_get_root_state": 7})
    with pytest.raises(StateValueError, match="_get_root_state"):
        type("MixedState", (mixin, BaseState), {"__module__": __name__})


def test_reserved_state_mixin_var(clean_registration_context):
    """Reject a reserved var where a state mixin declares it.

    Args:
        clean_registration_context: An isolated state registry.
    """
    with pytest.raises(StateValueError, match="_get_root_state"):
        type(
            "Mixin",
            (BaseState,),
            {"__module__": __name__, "_get_root_state": 7},
            mixin=True,
        )


@pytest.mark.parametrize("state_mixin", [False, True])
def test_abc_mixin(state_mixin: bool, clean_registration_context):
    """Accept an ``ABC`` mixin, whose ``_abc_impl`` the metaclass owns, and keep it abstract.

    Args:
        state_mixin: Whether the abstract mixin subclasses BaseState.
        clean_registration_context: An isolated state registry.
    """

    class Abstract(ABC):
        @abstractmethod
        def _value(self) -> int: ...

    if state_mixin:

        class Mixin(Abstract, BaseState, mixin=True):
            pass

        bases = (Mixin, BaseState)
    else:
        bases = (Abstract, BaseState)

    abstract_state = type("AbstractState", bases, {"__module__": __name__})
    with pytest.raises(TypeError, match="_value"):
        abstract_state()

    concrete_state = type(
        "ConcreteState", bases, {"__module__": __name__, "_value": lambda self: 7}
    )
    assert concrete_state()._value() == 7


def _mixin_conflict_message(key: str, state: str, first: str, second: str) -> str:
    """Build the message raised for two mixins declaring the same var.

    Args:
        key: The var name.
        state: The name of the class combining the mixins.
        first: The name of the mixin declaring the var first.
        second: The name of the other mixin.

    Returns:
        The full message.
    """
    return (
        f"The var `{key}` in {__name__}.{state} is declared by both "
        f"{__name__}.{first} and {__name__}.{second}, mixins that do not inherit "
        "from one another; declare it on the state, rename it in one of them, or "
        "declare it in a mixin both inherit from"
    )


def test_mixin_var_name_conflict(clean_registration_context):
    """Reject two mixins that do not inherit from one another declaring the same var.

    Declaring it without a default conflicts too when nothing else declares it,
    which a ClassVar on the state does not. So does declaring a backend var.

    Args:
        clean_registration_context: An isolated state registry.
    """

    class FirstMixin(BaseState, mixin=True):
        shared: int = 1

    class SecondMixin(BaseState, mixin=True):
        shared: int = 2

    class AnnotatingMixin(BaseState, mixin=True):
        shared: int

    class OtherAnnotatingMixin(BaseState, mixin=True):
        shared: int

    class FirstBackendMixin(BaseState, mixin=True):
        _shared: int = 1

    class SecondBackendMixin(BaseState, mixin=True):
        _shared: int = 2

    with pytest.raises(MixinVarNameConflictError) as err:

        class SubState(FirstMixin, SecondMixin, State):
            pass

    assert str(err.value) == _mixin_conflict_message(
        "shared", "SubState", "FirstMixin", "SecondMixin"
    )

    with pytest.raises(MixinVarNameConflictError) as err:

        class RootState(FirstMixin, SecondMixin, BaseState):
            pass

    assert str(err.value) == _mixin_conflict_message(
        "shared", "RootState", "FirstMixin", "SecondMixin"
    )

    with pytest.raises(MixinVarNameConflictError) as err:

        class CombinedMixin(FirstMixin, SecondMixin, mixin=True):
            pass

    assert str(err.value) == _mixin_conflict_message(
        "shared", "CombinedMixin", "FirstMixin", "SecondMixin"
    )

    with pytest.raises(MixinVarNameConflictError) as err:

        class AnnotatedState(AnnotatingMixin, OtherAnnotatingMixin, State):
            pass

    assert str(err.value) == _mixin_conflict_message(
        "shared", "AnnotatedState", "AnnotatingMixin", "OtherAnnotatingMixin"
    )

    with pytest.raises(MixinVarNameConflictError) as err:

        class ClassVarState(AnnotatingMixin, OtherAnnotatingMixin, State):
            shared: ClassVar[int] = 1  # pyright: ignore[reportIncompatibleVariableOverride]

    assert str(err.value) == _mixin_conflict_message(
        "shared", "ClassVarState", "AnnotatingMixin", "OtherAnnotatingMixin"
    )

    with pytest.raises(MixinVarNameConflictError) as err:

        class BackendState(FirstBackendMixin, SecondBackendMixin, State):
            pass

    assert str(err.value) == _mixin_conflict_message(
        "_shared", "BackendState", "FirstBackendMixin", "SecondBackendMixin"
    )


def test_mixin_var_without_default_types_a_mixins_var(clean_registration_context):
    """A mixin's var without a default uses the var another mixin declares with one.

    The parent state declaring the var too changes nothing: the mixin with the
    default comes first along the MRO.

    Args:
        clean_registration_context: An isolated state registry.
    """

    class TypingMixin(BaseState, mixin=True):
        count: int

    class ValueMixin(BaseState, mixin=True):
        count: int = 3

    class Parent(State):
        count: int = 1

    class NoParent(TypingMixin, ValueMixin, State):
        pass

    class WithParent(TypingMixin, ValueMixin, Parent):
        pass

    for state in (NoParent, WithParent):
        assert state.get_fields()["count"]._owner is state
        assert state.get_fields()["count"].default == 3


def test_mixin_var_without_default_warns_on_another_type(
    clean_registration_context, caplog: pytest.LogCaptureFixture
):
    """Warn when a mixin types a var as other than the var it uses is declared.

    Args:
        clean_registration_context: An isolated state registry.
        caplog: The log capture fixture.
    """

    class Point(TypedDict):
        x: int

    @dataclasses.dataclass
    class Pair:
        x: int = 0

    class StrParent(State):
        word: str = "a"

    class IntParent(State):
        word: int = 1

    class PairParent(State):
        point: Pair = Pair()

    class IntMixin(BaseState, mixin=True):
        word: int

    class PointMixin(BaseState, mixin=True):
        point: Point

    with caplog.at_level(logging.DEBUG):

        class StrChild(IntMixin, StrParent):  # pyright: ignore[reportIncompatibleVariableOverride]
            pass

    assert [
        (record.name, record.levelno, record.getMessage()) for record in caplog.records
    ] == [
        (
            "reflex_base.vars.base",
            logging.WARNING,
            (
                f"The var `word` in {__name__}.StrChild is declared as str by "
                f"{__name__}.StrParent, but the mixin {__name__}.IntMixin types it "
                "as int; the mixin's code uses the var declared as str"
            ),
        )
    ]
    caplog.clear()
    with caplog.at_level(logging.DEBUG):

        class IntChild(IntMixin, IntParent):
            pass

        class PointChild(PointMixin, PairParent):  # pyright: ignore[reportIncompatibleVariableOverride]
            pass

    assert caplog.records == []


def test_mixins_may_type_a_var_the_state_declares(clean_registration_context):
    """Mixins may each declare without a default a var the state declares.

    Such a declaration only types the var for the mixin's code: the state keeps
    the var it declares, or one a mixin declares with a default.

    Args:
        clean_registration_context: An isolated state registry.
    """

    class FirstMixin(BaseState, mixin=True):
        shared: int

    class SecondMixin(BaseState, mixin=True):
        shared: int

    class ValueMixin(BaseState, mixin=True):
        shared: int = 3

    class Parent(State):
        shared: int = 1

    class Child(FirstMixin, SecondMixin, Parent):
        pass

    class OwnState(FirstMixin, SecondMixin, State):
        shared: int = 2

    class RedeclaringChild(FirstMixin, ValueMixin, Parent):
        pass

    assert Child.get_fields()["shared"]._owner is Parent
    assert OwnState.get_fields()["shared"].default == 2
    assert RedeclaringChild.get_fields()["shared"]._owner is RedeclaringChild
    assert RedeclaringChild.get_fields()["shared"].default == 3


def test_state_resolves_its_mixins_var_name_conflict(clean_registration_context):
    """A state declaring the var its mixins both declare settles the conflict.

    Mixins from different libraries cannot be renamed, so the combining state's
    own declaration is the var both mixins use.

    Args:
        clean_registration_context: An isolated state registry.
    """

    class FirstMixin(BaseState, mixin=True):
        shared: int = 1

    class SecondMixin(BaseState, mixin=True):
        shared: int = 2

    class ResolvedState(FirstMixin, SecondMixin, State):
        shared: int = 3

    assert ResolvedState.get_fields()["shared"]._owner is ResolvedState
    assert ResolvedState.get_fields()["shared"].default == 3


def test_mixin_may_redeclare_a_var_of_the_parents_mixin(clean_registration_context):
    """Only mixins combined into the same state conflict, not those of its parent.

    Args:
        clean_registration_context: An isolated state registry.
    """

    class FirstMixin(BaseState, mixin=True):
        shared: int = 1

    class SecondMixin(BaseState, mixin=True):
        shared: int = 2

    class Parent(FirstMixin, State):
        pass

    class Child(SecondMixin, Parent):
        pass

    assert Child.get_fields()["shared"]._owner is Child
    assert Child.get_fields()["shared"].default == 2


@pytest.mark.parametrize("registration", ["declared", "var"])
def test_reserved_abc_bookkeeping(registration: str, clean_registration_context):
    """Keep rejecting a state's own ``_abc_impl``, which would clash with ABCMeta's.

    Args:
        registration: Whether the name is declared in the class body or added later.
        clean_registration_context: An isolated state registry.
    """
    with pytest.raises(StateValueError, match=_ABC_BOOKKEEPING_NAME):
        if registration == "declared":

            class ShadowState(ABC, BaseState):
                _abc_impl: int = 7

        else:

            class DynamicState(ABC, BaseState):
                """State receiving a dynamic declaration."""

            DynamicState.add_var(_ABC_BOOKKEEPING_NAME, int, 7)


@pytest.mark.parametrize("slots", [("cache",), "cache"])
@pytest.mark.parametrize("state_base", [False, True])
def test_reserved_slot_of_base(
    state_base: bool, slots: tuple[str, ...] | str, clean_registration_context
):
    """Reject a declaration using a slot name of a non-root base, and only those.

    Args:
        state_base: Whether the slotted base is a state or a Python mixin.
        slots: The base's ``__slots__``; a single string declares one slot.
        clean_registration_context: An isolated state registry.
    """
    slotted = type(
        "Slotted",
        (BaseState,) if state_base else (),
        {"__module__": __name__, "__slots__": slots},
    )
    bases = (slotted,) if state_base else (slotted, BaseState)
    with pytest.raises(StateValueError, match=r"\['cache'\] are reserved by Slotted"):
        type(
            "SlotShadowState",
            bases,
            {"__module__": __name__, "__annotations__": {"cache": int}, "cache": 0},
        )
    if state_base:
        # A name that is only a substring of the slot name is not reserved; a
        # slotted Python mixin cannot be combined with a state at all.
        state = type(
            "SubstringState",
            bases,
            {"__module__": __name__, "__annotations__": {"c": int}, "c": 0},
        )
        assert "c" in state.get_fields()


@pytest.mark.parametrize("name", ["_init_bookkeeping", "get_fields"])
def test_reserved_computed_var(name: str, clean_registration_context):
    """Reject computed vars that replace framework methods.

    Args:
        name: The reserved method to replace.
        clean_registration_context: An isolated state registry.
    """

    def value(self) -> int:
        """Return a constant computed value."""
        return 7

    value.__name__ = name
    with pytest.raises(StateValueError, match=name):
        type(
            "ComputedState",
            (BaseState,),
            {"__module__": __name__, name: computed_var(value)},
        )


@pytest.mark.parametrize("registration", ["var", "route", "event", "field"])
def test_dynamic_reserved_name(registration: str, clean_registration_context):
    """Reject dynamic collisions before any field or event map is changed.

    Args:
        registration: The dynamic registration path to exercise.
        clean_registration_context: An isolated state registry.
    """

    class DynamicState(BaseState):
        """State receiving a dynamic declaration."""

    fields = dict(DynamicState.get_fields())
    with pytest.raises(StateValueError, match="get_state"):
        if registration == "var":
            DynamicState.add_var("get_state", int, 7)
        elif registration == "route":
            DynamicState.setup_dynamic_args({"get_state": RouteArgType.SINGLE})
        elif registration == "event":
            DynamicState._add_event_handler("get_state", lambda self: None)
        else:
            DynamicState.add_field("get_state", LiteralVar.create(7), 7)
    assert DynamicState.get_fields() == fields
    assert "get_state" not in DynamicState.vars
    assert "get_state" not in DynamicState.event_handlers
    assert "get_state" not in DynamicState.__dict__


def test_user_vars_and_marked_override(clean_registration_context):
    """Keep normal vars, inherited vars, and explicitly marked method overrides.

    Args:
        clean_registration_context: An isolated state registry.
    """

    class Parent(BaseState):
        value: int = 1
        _backend: int = 2

    class Child(Parent):
        @_override_base_method
        def get_value(self, key: str):
            """Return a value through a supported framework override."""
            return f"override:{key}"

    parent = Parent()
    child = parent.substates[Child.get_name()]
    assert isinstance(child, Child)
    assert child.value == 1
    assert child._backend == 2
    assert child.get_value("value") == "override:value"


def test_non_state_models_keep_their_namespace():
    """Do not reserve Reflex state names on unrelated base models."""

    class Model(EvenMoreBasicBaseState):
        get_state: int = 7

    assert Model().get_state == 7


@pytest.mark.parametrize("name", ["get_fields", "_init_bookkeeping"])
@pytest.mark.parametrize("state_first", [False, True])
def test_reserved_model_mixin(name: str, state_first: bool, clean_registration_context):
    """Reject inherited model fields before the field collector sees them.

    Args:
        name: The framework name declared as a model field.
        state_first: Whether BaseState precedes the model in the MRO.
        clean_registration_context: An isolated state registry.
    """
    model = type("Model", (EvenMoreBasicBaseState,), {"__module__": __name__, name: 7})
    bases = (BaseState, model) if state_first else (model, BaseState)
    with pytest.raises(StateValueError, match=name):
        type("MixedState", bases, {"__module__": __name__})


def test_reserved_descriptor(clean_registration_context):
    """Reject a descriptor without executing its class access behavior.

    Args:
        clean_registration_context: An isolated state registry.
    """

    class Descriptor:
        def __get__(self, instance, owner):
            """Fail if validation invokes this descriptor."""
            pytest.fail("Reserved descriptor was evaluated")

    with pytest.raises(StateValueError, match="get_fields"):
        type(
            "DescriptorState",
            (BaseState,),
            {"__module__": __name__, "get_fields": Descriptor()},
        )


class _CookieMeta(BaseStateMeta):
    """A downstream-style metaclass that injects fields into the declaration."""

    def __new__(
        cls, name: str, bases: tuple[type, ...], namespace: dict[str, Any], **kwargs
    ):
        """Add an annotated backend var before the state is constructed.

        Args:
            name: The class name.
            bases: The parent classes.
            namespace: The class namespace.
            **kwargs: Class creation keywords, e.g. `mixin`.

        Returns:
            The new state class.
        """
        namespace.setdefault("__annotations__", {})["_injected"] = str
        namespace["_injected"] = "by the metaclass"
        return super().__new__(cls, name, bases, namespace, **kwargs)


def test_state_metaclass_is_base_state_meta():
    """Keep the exported `BaseStateMeta` as the metaclass of every state."""
    assert type(BaseState) is BaseStateMeta
    assert type(State) is BaseStateMeta
    assert BaseState._reflex_state_root is BaseState
    assert State._reflex_state_root is BaseState


@pytest.mark.parametrize("mixin", [False, True])
def test_custom_state_metaclass(mixin: bool, clean_registration_context):
    """Allow a `BaseStateMeta` subclass as the metaclass of a state.

    Args:
        mixin: Whether the state is declared as a state mixin.
        clean_registration_context: An isolated state registry.
    """

    class CustomState(State, mixin=mixin, metaclass=_CookieMeta):
        value: int = 1

    assert type(CustomState) is _CookieMeta
    assert CustomState._mixin is mixin
    assert CustomState.__fields__["_injected"].default == "by the metaclass"
    assert CustomState.__fields__["value"].default == 1


def test_custom_state_metaclass_validates_reserved_names(clean_registration_context):
    """Keep rejecting reserved names declared through a custom metaclass.

    Args:
        clean_registration_context: An isolated state registry.
    """
    with pytest.raises(StateValueError, match="get_fields"):

        class ShadowState(BaseState, metaclass=_CookieMeta):
            get_fields: int = 7


def test_state_root_reserves_its_own_namespace():
    """Reserve the members of a `state_root=True` class for its whole hierarchy."""

    class Root(EvenMoreBasicBaseState, state_root=True):
        def bookkeeping(self) -> int:
            """Return a framework-style member subclasses may not shadow."""
            return 1

    class Child(Root):
        value: int = 5

    assert Child._reflex_state_root is Root
    assert Child().value == 5
    with pytest.raises(StateValueError, match="bookkeeping"):

        class ShadowMethod(Root):
            bookkeeping: int = 7

    with pytest.raises(StateValueError, match="_reflex_state_root"):
        type("ShadowMarker", (Root,), {"__module__": __name__, "_reflex_state_root": 7})


def test_state_roots_do_not_share_reserved_names():
    """Keep one root's reserved namespace out of another root's hierarchy."""

    class RootA(EvenMoreBasicBaseState, state_root=True):
        def alpha(self) -> int:
            """Return a member reserved for RootA's subclasses only."""
            return 1

    class RootB(EvenMoreBasicBaseState, state_root=True):
        def beta(self) -> int:
            """Return a member reserved for RootB's subclasses only."""
            return 2

    class A(RootA):
        beta: int = 1

    class B(RootB):
        alpha: int = 2

    assert (A().beta, B().alpha) == (1, 2)
    assert A._reflex_state_root is RootA
    assert B._reflex_state_root is RootB
    with pytest.raises(StateValueError, match="alpha"):

        class ShadowA(RootA):
            alpha: int = 3


class DispatchValueState(State):
    """A state whose vars are dispatched on the frontend."""

    status: Field[str] = field("")
    counts: Field[dict[str, int]] = field(default_factory=dict)
    _secret: Field[int] = field(0)

    @computed_var
    def upper(self) -> str:
        """Return the status in upper case."""
        return self.status.upper()

    @computed_var(backend=True)
    def backend_upper(self) -> str:
        """Return the status in upper case, on the backend only."""
        return self.status.upper()


class DispatchValueSubstate(DispatchValueState):
    """A substate inheriting the dispatched vars."""


def test_dispatch_value():
    """A state var dispatches a delta for the state declaring it, on the frontend only."""
    for var in (
        DispatchValueState.status,
        DispatchValueSubstate.status,
        # A converted state var dispatches the var it converts.
        DispatchValueState.status.to(str),
    ):
        spec = var.dispatch_value(State.router.page.path)
        assert spec.handler.fn.__qualname__ == "_dispatch_value"
        assert {str(key): str(value) for key, value in spec.args} == {
            "state": f'"{DispatchValueState.get_full_name()}"',
            "delta": str(
                LiteralVar.create({"status_rx_state_": State.router.page.path})
            ),
        }
    assert (
        DispatchValueState.counts
        .dispatch_value({"a": 1})
        .args[1][1]
        .equals(LiteralVar.create({"counts_rx_state_": {"a": 1}}))
    )


_NOT_A_STATE_VAR = "`dispatch_value` needs a state var sent to the client, not {!s}."
_COMPUTED_VAR = (
    "`dispatch_value` cannot show a value for the computed var {!s}: only the "
    "backend computes it."
)


@pytest.mark.parametrize(
    ("var", "message"),
    [
        (
            literal := LiteralVar.create("a"),
            _NOT_A_STATE_VAR.format(literal),
        ),
        (
            upper_call := DispatchValueState.status.upper(),
            _NOT_A_STATE_VAR.format(upper_call),
        ),
        (
            concatenated := DispatchValueState.status + "a",
            _NOT_A_STATE_VAR.format(concatenated),
        ),
        # Only the backend computes a computed var, converted or not.
        (DispatchValueState.upper, _COMPUTED_VAR.format(DispatchValueState.upper)),
        (
            DispatchValueState.upper.to(str),
            _COMPUTED_VAR.format(DispatchValueState.upper),
        ),
        (
            DispatchValueState.backend_upper,
            _COMPUTED_VAR.format(DispatchValueState.backend_upper),
        ),
        (
            DispatchValueState.backend_upper.to(str),
            _COMPUTED_VAR.format(DispatchValueState.backend_upper),
        ),
    ],
)
def test_dispatch_value_needs_state_var(var: Var, message: str):
    """Only a state var sent to the client can be dispatched.

    Args:
        var: A var that is not a state var sent to the client.
        message: The error the var raises.
    """
    with pytest.raises(TypeError) as err:
        var.dispatch_value("b")
    assert str(err.value) == message


def test_dispatch_value_backend_field():
    """A backend field has no var on its class, so nothing to dispatch."""
    with pytest.raises(AttributeError) as err:
        DispatchValueState._secret.dispatch_value(1)  # pyright: ignore[reportAttributeAccessIssue]
    assert str(err.value) == "'Field' object has no attribute 'dispatch_value'"


@pytest.mark.parametrize(
    ("var", "value", "mismatched"),
    [
        (DispatchValueState.status, "ok", False),
        (DispatchValueState.status, 1, True),
        (DispatchValueState.counts, {"a": 1}, False),
        (DispatchValueState.counts, {"a": "b"}, True),
        # A var is checked by its type.
        (DispatchValueState.status, State.router.page.path, False),
        (DispatchValueState.counts, State.router.page.path, True),
        # A converted var is checked against the var it converts.
        (DispatchValueState.status.to(int), 5, True),
    ],
)
def test_dispatch_value_checks_the_value_type(
    var: Var, value: Any, mismatched: bool, mocker: MockerFixture
):
    """A value of another type than the var's is logged, as a backend write of it is.

    Args:
        var: The state var to dispatch.
        value: The value to dispatch.
        mismatched: Whether the value's type does not match the var's.
        mocker: The pytest mocker fixture.
    """
    error_mock = mocker.patch("reflex_base.vars.base.logger.error")
    var.dispatch_value(value)
    assert error_mock.called is mismatched


def test_only_states_below_a_root_are_tree_states():
    """Treat neither a root nor a state outside any root's hierarchy as a tree state."""

    class Rootless(EvenMoreBasicBaseState):
        pass

    class Root(EvenMoreBasicBaseState, state_root=True):
        pass

    class Child(Root):
        pass

    assert Rootless._reflex_state_root is None
    assert not _is_tree_state(Rootless)
    assert not _is_tree_state(Root)
    assert _is_tree_state(Child)


def test_no_root_reserves_no_names():
    """Accept any name for a state outside every root's hierarchy."""
    _validate_state_name(None, "_get_root_state", 7)
    with pytest.raises(StateValueError, match="_get_root_state"):
        _validate_state_name(BaseState, "_get_root_state", 7)


def test_inherited_field_on_plain_model():
    """An inherited field of a model without a state tree reads from the model itself."""

    class Model(EvenMoreBasicBaseState):
        x: int = 1

    class SubModel(Model):
        pass

    model = SubModel()
    assert model.x == 1
    model.x = 2
    assert model.x == 2


def test_new_default_for_inherited_field_declares_a_field():
    """Assigning a default to an inherited field redeclares it with that default."""

    class Parent(State):
        count: int = 0

    class Child(Parent):
        count = 5

    child_field = Child.get_fields()["count"]
    assert child_field is not Parent.get_fields()["count"]
    assert child_field.default == 5
    assert child_field.outer_type_ is int
    assert "count" in Child.base_vars


def test_field_default_from_type():
    """A field declared without a default notes that its default comes from its type."""
    from_type = Field(annotated_type=int)
    assert from_type._default_from_type
    assert from_type._replace()._default_from_type
    assert from_type._replace(annotated_type=bool)._default_from_type
    assert not from_type._replace(default=1)._default_from_type
    assert not Field(default=0, annotated_type=int)._default_from_type
    assert not Field(default_factory=list, annotated_type=list[int])._default_from_type


def test_field_default_from_type_follows_new_type():
    """A default that comes from the type is taken from the replacing type."""
    from_type = Field(annotated_type=int)
    assert from_type._replace(annotated_type=str).default == ""
    assert from_type._replace(annotated_type=list[int]).default_value() == []


def test_field_set_default_is_not_from_type():
    """A default set on a field declared without one no longer comes from its type."""
    field = Field(annotated_type=int)
    field.set_default(5)
    assert not field._default_from_type
    assert field._replace().default == 5


def test_reannotated_mixin_var_default_follows_new_type(clean_registration_context):
    """Re-annotating a mixin's var declared without a default takes the new type's.

    Args:
        clean_registration_context: An isolated state registry.
    """

    class IntMixin(BaseState, mixin=True):
        value: int

    class StrState(IntMixin, State):
        value: str  # pyright: ignore[reportIncompatibleVariableOverride]

    assert StrState.get_fields()["value"].default == ""


class TaggedField(Field[FIELD_TYPE]):
    """A field subclass with an attribute of its own."""

    def __init__(self, *args: Any, tag: str = "", **kwargs: Any):
        """Initialize the field.

        Args:
            *args: The arguments of Field.
            tag: The tag of the field.
            **kwargs: The keyword arguments of Field.
        """
        super().__init__(*args, **kwargs)
        self.tag = tag

    def _replace(self, **kwargs: Any) -> Self:
        """Derive a field, keeping the tag.

        Args:
            **kwargs: The arguments to replace.

        Returns:
            The new field.
        """
        return super()._replace(**{"tag": self.tag, **kwargs})


def test_field_subclass_is_kept():
    """A field declared with a Field subclass stays one wherever it is copied."""

    class Parent(State):
        annotated: int = TaggedField(default=1, tag="a")  # pyright: ignore[reportAssignmentType]
        generic: TaggedField[int] = TaggedField(default=2, tag="g")
        unannotated = TaggedField(default="x", tag="u")

    class Child(Parent):
        annotated = 3

    class AnnotatedChild(Parent):
        annotated: int = 5

    class Mixin(State, mixin=True):
        mixed: int = TaggedField(default=4, tag="m")  # pyright: ignore[reportAssignmentType]

    class UsesMixin(Mixin, State):
        pass

    for cls, name, tag, default in (
        (Parent, "annotated", "a", 1),
        (Parent, "generic", "g", 2),
        (Parent, "unannotated", "u", "x"),
        (Child, "annotated", "a", 3),
        (AnnotatedChild, "annotated", "a", 5),
        (UsesMixin, "mixed", "m", 4),
    ):
        declared = cls.get_fields()[name]
        assert type(declared) is TaggedField, (cls, name)
        assert declared.tag == tag
        assert declared.default_value() == default
    assert Parent.get_fields()["generic"].outer_type_ is int
    assert UsesMixin.get_fields()["mixed"] is not Mixin.get_fields()["mixed"]


def test_plain_model_without_reflex():
    """A plain model's fields work in a process that never imports reflex."""
    code = """
import sys
from reflex_base.vars import EvenMoreBasicBaseState

class Model(EvenMoreBasicBaseState):
    count: int = 0

model = Model(count=3)
model.count = 4
assert model.count == 4
assert "reflex" not in sys.modules
"""
    subprocess.run([sys.executable, "-c", code], check=True)


def test_plain_model_unwraps_state_proxies():
    """A plain model stores the value of a state's mutable var, not its proxy."""

    class Items(State):
        items: list[int] = [1]

    class Model(EvenMoreBasicBaseState):
        items: list[int] = []

    model = Model()
    model.items = Items().items
    assert type(vars(model)["items"]) is list


def test_slot_names_are_reserved():
    """A state cannot declare a name a base keeps in a slot."""

    class Root(EvenMoreBasicBaseState, state_root=True):
        pass

    class Base(Root):
        __slots__ = ("_bookkeeping",)

    with pytest.raises(StateValueError, match="_bookkeeping"):

        class Shadow(Base):
            _bookkeeping: int = 0


def test_backend_field_is_not_type_checked():
    """Setting a backend var skips the type check, like a generic one it cannot run."""
    T = TypeVar("T")

    class Model(EvenMoreBasicBaseState):
        _value: T  # pyright: ignore[reportGeneralTypeIssues]

    model = Model()  # pyright: ignore[reportCallIssue]
    model._value = 1
    assert model._value == 1


@pytest.mark.parametrize(
    "to_text",
    [
        lambda f: f"{f}px",
        lambda f: f"{f!s}px",
        lambda f: str(f) + "px",
        lambda f: "%spx" % f,  # noqa: UP031
    ],
    ids=["format", "format_s", "str", "percent"],
)
@pytest.mark.parametrize("name", ["_secret", "bookkeeping"])
def test_backend_field_format_raises(name: str, to_text: typing.Callable[[Any], str]):
    """Turning a backend var into text raises instead of embedding its repr.

    Args:
        name: The backend field to format, underscore-prefixed or is_var=False.
        to_text: Turns the field into text.
    """

    class Model(EvenMoreBasicBaseState):
        _secret: int = 42
        bookkeeping: int = field(default=0, is_var=False)

    with pytest.raises(
        BackendVarFormatError, match=rf"Backend var 'Model\.{name}' exists only"
    ):
        to_text(getattr(Model, name))


@pytest.mark.parametrize("mixin", [False, True])
@pytest.mark.parametrize(("name", "default"), [("_secret", 42), ("bookkeeping", 0)])
def test_backend_field_format_error_names_the_fix(name: str, default: int, mixin: bool):
    """The backend var format error names the var and how to use it in the UI.

    Args:
        name: The backend field to format, underscore-prefixed or is_var=False.
        default: The default value of that field.
        mixin: Whether the field is declared on a mixin.
    """

    class Model(EvenMoreBasicBaseState, mixin=mixin):
        _secret: int = 42
        bookkeeping: int = field(default=0, is_var=False)

    with pytest.raises(BackendVarFormatError) as exc_info:
        f"{getattr(Model, name)}px"

    message = str(exc_info.value)
    assert f"Backend var 'Model.{name}' exists only on the server" in message
    assert f"Use Model.{name}.default_value() for its default value" in message
    assert "declare it as ClassVar[...]" in message
    assert "use a regular state var" in message
    # The suggested call returns the default.
    assert getattr(Model, name).default_value() == default


@pytest.mark.parametrize("kind", ["backend", "mixin", "state_var", "unbound"])
def test_field_format_error_suggests_repr(kind: str):
    """Printing a field in server code raises an error that points to repr().

    Args:
        kind: Which field without a frontend var to convert to text.
    """

    class Model(EvenMoreBasicBaseState):
        _secret: int = 42

    class Mixin(EvenMoreBasicBaseState, mixin=True):
        count: int = 0

    class Plain(BaseState):
        count: int = 0

    fields = {
        "backend": lambda: Model._secret,
        "mixin": lambda: Mixin.count,
        "state_var": lambda: Plain.get_fields()["count"],
        "unbound": lambda: field(default=0),
    }
    the_field = fields[kind]()

    with pytest.raises(BackendVarFormatError) as exc_info:
        str(the_field)

    assert str(exc_info.value).endswith(
        " To print or log the field itself in server code, use repr()."
    )
    assert repr(the_field).startswith("Field(")


def test_mixin_field_format_raises():
    """A mixin's frontend field has no Var, and the error says to use the including state."""

    class Mixin(EvenMoreBasicBaseState, mixin=True):
        count: int = 0

    with pytest.raises(
        BackendVarFormatError, match=r"Var 'Mixin\.count' is declared on a mixin state"
    ):
        f"{Mixin.count}"


def test_state_var_field_format_raises():
    """A state var's field, read from get_fields(), says to use the var instead."""

    class Model(BaseState):
        count: int = 0

    with pytest.raises(
        BackendVarFormatError,
        match=r"^'Model\.count' is the field of a state var.* Use Model\.count ",
    ):
        f"{Model.get_fields()['count']}"


def test_unbound_field_format_raises():
    """An unbound field has no Var to format, and the error shows its definition."""
    with pytest.raises(
        BackendVarFormatError,
        match=r"^Field\(default=0, is_var=True, annotated_type=typing.Any\) has no",
    ):
        f"{field(default=0)}"


def test_untyped_var_item_access_backend_var_key_raises_format_error():
    """Indexing an untyped Var with a backend var raises the backend var format error."""

    class Model(EvenMoreBasicBaseState):
        _secret: int = 42

    with pytest.raises(
        BackendVarFormatError, match=r"Backend var 'Model\._secret' exists only"
    ):
        Var(_js_expr="x")[Model._secret]  # pyright: ignore[reportIndexIssue]


@pytest.mark.parametrize(
    "use",
    [
        LiteralVar.create,
        lambda f: str(Var.create([f])),
        lambda f: str(Var.create({"a": f})),
        lambda f: Var.create([f])._get_all_var_data(),
        lambda f: Var.create({"a": f})._get_all_var_data(),
    ],
    ids=["literal", "list", "dict", "list_var_data", "dict_var_data"],
)
def test_backend_field_literal_var_raises_format_error(
    use: typing.Callable[[Any], Any],
):
    """A backend var inside a LiteralVar raises the backend var format error.

    Args:
        use: Turns the backend field into a LiteralVar, or reads its var data.
    """

    class Model(EvenMoreBasicBaseState):
        _secret: int = 42

    with pytest.raises(
        BackendVarFormatError, match=r"Backend var 'Model\._secret' exists only"
    ):
        use(Model._secret)


@pytest.mark.parametrize(
    "use",
    [
        lambda f: f == "x",
        lambda f: f != "x",
        lambda f: f in ["x", "y"],
        lambda f: bool(f),
    ],
    ids=["eq", "ne", "in_list", "bool"],
)
def test_backend_field_comparison_raises_format_error(
    use: typing.Callable[[Any], Any],
):
    """Comparing or truth-testing a backend var raises instead of a plain bool.

    Args:
        use: Compares or truth-tests the backend field.
    """

    class Model(EvenMoreBasicBaseState):
        _secret: str = "s"

    with pytest.raises(BackendVarFormatError) as exc_info:
        use(Model._secret)
    assert str(exc_info.value) == backend_var_error("Model._secret")


def test_backend_field_identity_and_hash_unchanged():
    """Fields still compare and hash by identity with other fields."""

    class Model(EvenMoreBasicBaseState):
        _secret: str = "s"
        _other: str = "o"

    secret, other = Model._secret, Model._other
    assert secret == secret
    assert secret != other
    assert {secret: 1, other: 2}[secret] == 1
    assert secret in [other, secret]
    assert len({secret, other, secret}) == 2


def test_mixin_field_comparison_raises_format_error():
    """Comparing or truth-testing a mixin's field says to use the including state."""

    class Mixin(EvenMoreBasicBaseState, mixin=True):
        count: int = 0

    with pytest.raises(BackendVarFormatError) as eq_info:
        Mixin.count == 1  # noqa: B015
    with pytest.raises(BackendVarFormatError) as bool_info:
        bool(Mixin.count)
    assert str(eq_info.value) == mixin_var_error("Mixin.count")
    assert str(bool_info.value) == mixin_var_error("Mixin.count")


def test_mixin_field_literal_var_raises_format_error():
    """A mixin's field inside a LiteralVar says to use the including state."""

    class Mixin(EvenMoreBasicBaseState, mixin=True):
        count: int = 0

    with pytest.raises(
        BackendVarFormatError, match=r"Var 'Mixin\.count' is declared on a mixin state"
    ):
        str(Var.create([Mixin.count]))


def test_mistyped_backend_field_value_logs_repr(caplog: pytest.LogCaptureFixture):
    """Assigning a backend var to a typed field logs its repr and stores it.

    Args:
        caplog: The log capture fixture.
    """

    class Model(EvenMoreBasicBaseState):
        _secret: int = 42
        count: int = 0

    model = Model()  # pyright: ignore[reportCallIssue]
    with caplog.at_level(logging.ERROR, logger="reflex_base.vars.base"):
        model.count = Model._secret  # pyright: ignore[reportAttributeAccessIssue]
    assert "but got Field(default=42" in caplog.text
    assert model.__dict__["count"] is Model._secret


def test_classvar_over_inherited_field_is_not_a_field():
    """A ClassVar redeclaring an inherited field stays a class attribute."""

    class Parent(State):
        count: int = 0

    class Child(Parent):
        count: ClassVar[int] = 5  # pyright: ignore[reportIncompatibleVariableOverride]

    assert Child.get_fields()["count"] is Parent.get_fields()["count"]
    assert "count" not in Child.base_vars


@pytest.mark.parametrize("spelling", ["resolved", "default"])
def test_state_named_by_string_reads_like_the_class(
    temp_minify_json, monkeypatch, spelling
):
    """A registered state named by either full name resolves to the class.

    Args:
        temp_minify_json: Temporary ``minify.json`` location.
        monkeypatch: The pytest monkeypatch fixture.
        spelling: Which of the state's full names the caller passes.
    """

    class NamedByStringState(State):
        count: int = 0

    set_minify_modes(monkeypatch, states=True)
    install_config(
        states={
            get_state_full_path(NamedByStringState): StateEntry(
                id="z", parent="reflex.state.State"
            )
        },
        include_state_root=True,
    )
    resolved = NamedByStringState.get_full_name()
    default = NamedByStringState._get_default_full_name()
    assert resolved != default
    name = resolved if spelling == "resolved" else default

    by_class = VarData.from_state(NamedByStringState, "count")
    by_name = VarData.from_state(name, "count")
    assert by_name.hooks == by_class.hooks
    assert by_name.field_dependencies == by_class.field_dependencies

    var = Var(_js_expr="count")
    by_class_var = var._var_set_state(NamedByStringState)
    by_name_var = var._var_set_state(name)
    assert str(by_name_var) == str(by_class_var)
    assert by_name_var._get_all_var_data() == by_class_var._get_all_var_data()


def test_dependency_on_a_var_read_off_a_resolved_state_name(
    temp_minify_json, monkeypatch
):
    """A computed var can depend on a var whose state is named by its wire name.

    Args:
        temp_minify_json: Temporary ``minify.json`` location.
        monkeypatch: The pytest monkeypatch fixture.
    """

    class WireNamedState(State):
        data: int = 0

    class DependentState(State):
        @computed_var
        def total(self) -> int:
            return 0

    set_minify_modes(monkeypatch, states=True)
    install_config(
        states={
            get_state_full_path(WireNamedState): StateEntry(
                id="z", parent="reflex.state.State"
            )
        },
        include_state_root=True,
    )
    dep = Var(_js_expr="data")._var_set_state(WireNamedState.get_full_name())
    DependentState.computed_vars["total"].add_dependency(DependentState, dep)
    assert (DependentState, "total") in WireNamedState._var_dependencies["data"]


def test_unregistered_state_name_is_taken_as_given():
    """A string naming no registered state keeps meaning what it says."""
    var_data = VarData.from_state("not_a_state", "field")
    assert var_data.state == "not_a_state"
    assert var_data.hooks == (
        f'const not_a_state = useStateContext("not_a_state", ["field{FIELD_MARKER}"])',
    )
    assert str(Var(_js_expr="field")._var_set_state("not_a_state")) == (
        "not_a_state.field"
    )


@pytest.mark.parametrize("name", ["value", "_value"])
def test_class_assignment_over_a_var_raises(name: str):
    """Assigning a state var on its class or a subclass raises and keeps the var.

    Args:
        name: A frontend or a backend var.
    """

    class Parent(BaseState):
        value: int = 0
        _value: int = 0

    class Child(Parent):
        pass

    declared = Parent.get_fields()[name]
    for cls in (Parent, Child):
        with pytest.raises(
            TypeError, match=f"'{name}' is a state var of {Parent.__name__}"
        ):
            setattr(cls, name, 5)
    assert Parent.__dict__[name] is declared
    assert name not in Child.__dict__
    assert declared.default == 0


def test_class_assignment_error_names_the_declaring_state():
    """The error through a substate points at the state declaring the var."""

    class Parent(BaseState):
        count: int = 0

    class Child(Parent):
        pass

    parent, child = Parent.__name__, Child.__name__
    with pytest.raises(TypeError) as exc_info:
        Child.count = 9  # pyright: ignore[reportAttributeAccessIssue]
    message = str(exc_info.value)
    assert message.startswith(
        f"'count' is a state var of {parent}, inherited by {child}; assigning "
        f"it on {child} would replace the var."
    )
    assert f"{parent}.__fields__['count'].set_default(...)" in message
    assert "every state that inherits it" in message
    assert f"{child}.__fields__" not in message

    with pytest.raises(TypeError) as exc_info:
        Parent.count = 9
    message = str(exc_info.value)
    assert message.startswith(
        f"'count' is a state var of {parent}; assigning it on the class would "
        "replace the var."
    )
    assert "every state that inherits it" not in message


def test_class_assignment_error_names_the_state_mixing_in_a_var():
    """A state mixing in a var owns its copy, so the error names that state."""

    class Mixin(State, mixin=True):
        count: int = 0

    class Mixed(Mixin, State):
        pass

    class Child(Mixed):
        pass

    mixin, mixed, child = Mixin.__name__, Mixed.__name__, Child.__name__
    for cls, owner, declared in (
        (Mixin, mixin, mixin),
        (Mixed, mixed, mixed),
        (Child, mixed, f"{mixed}, inherited by {child}"),
    ):
        with pytest.raises(TypeError) as exc_info:
            cls.count = 9
        message = str(exc_info.value)
        assert message.startswith(f"'count' is a state var of {declared}; "), cls
        assert f"{owner}.__fields__['count'].set_default(...)" in message
    assert Mixed.get_fields()["count"] is not Mixin.get_fields()["count"]


def test_class_assignment_error_suggests_set_default():
    """The error suggests set_default for a mutable and an immutable value alike."""

    class S(BaseState):
        items: list[str] = []

    for value in (["a"], ("a",)):
        with pytest.raises(TypeError) as exc_info:
            S.items = value  # pyright: ignore[reportAttributeAccessIssue]
        assert f"{S.__name__}.__fields__['items'].set_default(...)" in str(
            exc_info.value
        )


def test_field_set_default():
    """set_default copies a mutable default per instance and keeps one kind of default."""

    class S(BaseState):
        count: int = 0
        items: list[str] = []
        maybe: list[str] | None = None
        stamp: list[int] = []

    fields = S.get_fields()
    fields["count"].set_default(5)
    assert (fields["count"].default, fields["count"].default_factory) == (5, None)
    assert S().count == 5

    # A mutable default replaces a set default with a factory copying the value
    # as it was when set.
    value = ["a"]
    fields["maybe"].set_default(value)
    assert fields["maybe"].default is dataclasses.MISSING
    first, second = S(), S()
    assert first.maybe is not value
    assert first.maybe is not None
    first.maybe.append("changed")
    value.append("changed")
    assert second.maybe == ["a"]
    assert S().maybe == ["a"]

    # An immutable default, here passed by keyword, replaces a factory.
    fields["items"].set_default(default=("x",))
    assert fields["items"].default == ("x",)
    assert fields["items"].default_factory is None
    assert S().items == ("x",)

    # A factory replaces a set default and is called for each instance.
    calls = iter(range(10))
    fields["count"].set_default(default_factory=lambda: next(calls))
    assert fields["count"].default is dataclasses.MISSING
    assert (S().count, S().count) == (0, 1)

    # None is a default value, and a None factory counts as not given.
    fields["maybe"].set_default(None, default_factory=None)
    assert (fields["maybe"].default, fields["maybe"].default_factory) == (None, None)
    assert S().maybe is None


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({}, "requires a default or a default_factory"),
        ({"default_factory": None}, "requires a default or a default_factory"),
        ({"default": 1, "default_factory": lambda: 1}, "not both"),
    ],
    ids=["neither", "factory_none", "both"],
)
def test_field_set_default_takes_exactly_one(kwargs: dict[str, Any], message: str):
    """set_default needs exactly one of default and default_factory.

    Args:
        kwargs: The arguments passed to set_default.
        message: The expected error message.
    """

    class S(BaseState):
        count: int = 0

    field = S.get_fields()["count"]
    with pytest.raises(TypeError, match=message):
        field.set_default(**kwargs)
    assert (field.default, field.default_factory) == (0, None)


def test_class_assignment_of_other_attributes_is_allowed():
    """ClassVars, including one over an inherited var, and new names stay assignable."""

    class Parent(BaseState):
        _value: str = "old"
        _config: ClassVar[str] = "old"

    class Child(Parent):
        _value: ClassVar[str] = "child"  # pyright: ignore[reportIncompatibleVariableOverride]

    Child._value = "new"
    Parent._config = "new"
    Parent.extra = 1  # pyright: ignore[reportAttributeAccessIssue]
    assert (Child._value, Parent._config, Parent.extra) == ("new", "new", 1)  # pyright: ignore[reportAttributeAccessIssue]
    assert Parent.get_fields()["_value"].default == "old"


def test_var_default_patches_round_trip():
    """A test patches a var's default on its field, or deletes the var to replace it."""

    class Svc(BaseState):
        _limit: int = 5

    declared = Svc.get_fields()["_limit"]
    with mock.patch.object(declared, "default", 99):
        assert Svc()._limit == 99
    assert Svc()._limit == 5

    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.delattr(Svc, "_limit")
        monkeypatch.setattr(Svc, "_limit", 99, raising=False)
        assert Svc._limit == 99
    assert Svc.__dict__["_limit"] is declared
    assert Svc()._limit == 5

    # Patching the class attribute itself raises, and its cleanup restores nothing.
    with (
        pytest.raises(TypeError, match="'_limit' is a state var of Svc"),
        mock.patch.object(Svc, "_limit", 99),
    ):
        pass
    assert Svc.__dict__["_limit"] is declared
    assert Svc()._limit == 5


def test_inherited_var_patch_raises_type_error():
    """Patching or deleting a var through a state that inherits it names the var."""

    class Parent(BaseState):
        value: int = 0

    class Child(Parent):
        pass

    declared = Parent.get_fields()["value"]
    # The patch's cleanup deletes the attribute it failed to set on Child.
    with (
        pytest.raises(
            TypeError,
            match=f"'value' is a state var of {Parent.__name__}, inherited by "
            f"{Child.__name__}",
        ),
        mock.patch.object(Child, "value", 99),
    ):
        pass
    with pytest.raises(TypeError, match=f"deleting it on {Child.__name__}"):
        del Child.value
    assert Parent.__dict__["value"] is declared
    assert "value" not in Child.__dict__
    assert Child().value == 0


def test_computed_var_type_mismatch_is_logged_once_per_value(
    caplog: pytest.LogCaptureFixture,
):
    """A computed value of the wrong type is reported when computed, not on each read.

    Args:
        caplog: The log capture fixture.
    """

    class MismatchState(BaseState):
        count: int = 0

        @computed_var
        def cached(self) -> int:
            return str(self.count)  # pyright: ignore [reportReturnType]

        @computed_var(cache=False)
        def uncached(self) -> int:
            return str(self.count)  # pyright: ignore [reportReturnType]

    state = MismatchState()
    with caplog.at_level(logging.ERROR, logger="reflex_base.vars.base"):
        assert [state.cached for _ in range(3)] == ["0"] * 3
        assert len(caplog.records) == 1
        assert "MismatchState.cached" in caplog.text
        state.count = 1
        assert state.cached == "1"
        assert len(caplog.records) == 2
        caplog.clear()
        assert [state.uncached for _ in range(3)] == ["1"] * 3
        assert len(caplog.records) == 3


async def test_async_computed_var_type_mismatch_is_logged_once_per_value(
    caplog: pytest.LogCaptureFixture,
):
    """An async computed value of the wrong type is reported when computed, not on each read.

    Args:
        caplog: The log capture fixture.
    """

    class AsyncMismatchState(BaseState):
        count: int = 0

        @computed_var
        async def cached(self) -> int:
            return str(self.count)  # pyright: ignore [reportReturnType]

        @computed_var(cache=False)
        async def uncached(self) -> int:
            return str(self.count)  # pyright: ignore [reportReturnType]

    state = AsyncMismatchState()
    with caplog.at_level(logging.ERROR, logger="reflex_base.vars.base"):
        for _ in range(3):
            assert await state.cached == "0"  # pyright: ignore [reportGeneralTypeIssues]
        assert len(caplog.records) == 1
        state.count = 1
        assert await state.cached == "1"  # pyright: ignore [reportGeneralTypeIssues]
        assert len(caplog.records) == 2
        caplog.clear()
        for _ in range(3):
            assert await state.uncached == "1"  # pyright: ignore [reportGeneralTypeIssues]
        assert len(caplog.records) == 3


@pytest.mark.parametrize(
    ("annotation", "value", "mismatch"),
    [
        (int, 1, False),
        (int, "1", True),
        (bool, 1, True),
        (float, 1, False),
        (float, "1", True),
        (int | None, None, False),
        (int | None, "1", True),
        (list[int], [1], False),
        (list[int], ["1"], True),
        (dict[str, int], {"a": 1}, False),
        (dict[str, int], {"a": "1"}, True),
    ],
)
@pytest.mark.usefixtures("restore_env_mode")
def test_computed_var_return_type_check(
    annotation: Any,
    value: Any,
    mismatch: bool,
    caplog: pytest.LogCaptureFixture,
    clean_registration_context,
):
    """A computed value is checked against the return type, plain classes included.

    Args:
        annotation: The return type of the computed var.
        value: The value it computes.
        mismatch: Whether the value does not match the return type.
        caplog: The log capture fixture.
        clean_registration_context: An isolated state registry.
    """

    def compute(self):
        return value

    # Element types are only checked outside prod mode, and the mode is cached.
    environment.REFLEX_ENV_MODE.set(constants.Env.DEV)
    state_cls = type(
        "ReturnTypeState",
        (BaseState,),
        {
            "__module__": __name__,
            "compute": computed_var(compute, return_type=annotation, auto_deps=False),
        },
    )
    state = state_cls()
    with caplog.at_level(logging.ERROR, logger="reflex_base.vars.base"):
        assert state.compute == value  # pyright: ignore [reportAttributeAccessIssue]
    assert bool(caplog.records) is mismatch


def test_computed_var_update_time_is_only_kept_for_interval_vars():
    """Only a computed var with an update interval stores when it was last computed."""
    calls = 0

    class TimedState(BaseState):
        count: int = 0

        @computed_var
        def plain(self) -> int:
            return self.count

        @computed_var(interval=datetime.timedelta(seconds=30))
        def timed(self) -> int:
            nonlocal calls
            calls += 1
            return self.count

    state = TimedState()
    plain, timed = TimedState.computed_vars["plain"], TimedState.computed_vars["timed"]
    assert (state.plain, state.timed) == (0, 0)
    assert plain._last_updated_attr not in vars(state)
    assert timed._last_updated_attr in vars(state)
    assert not plain.needs_update(state)
    assert not timed.needs_update(state)

    # The cached value is served until the interval has elapsed.
    assert (state.timed, calls) == (0, 1)
    vars(state)[timed._last_updated_attr] -= datetime.timedelta(seconds=31)
    assert timed.needs_update(state)
    assert (state.timed, calls) == (0, 2)
    assert not timed.needs_update(state)


def test_computed_var_mark_dirty_drops_only_the_cached_value():
    """Marking a computed var dirty drops its cached value, whether there is one or not."""

    class DirtyState(BaseState):
        count: int = 1

        @computed_var
        def doubled(self) -> int:
            return self.count * 2

    state = DirtyState()
    doubled = DirtyState.computed_vars["doubled"]
    doubled.mark_dirty(state)
    assert doubled._cache_attr not in vars(state)
    assert state.doubled == 2
    assert vars(state)[doubled._cache_attr] == 2
    doubled.mark_dirty(state)
    doubled.mark_dirty(state)
    assert doubled._cache_attr not in vars(state)
    assert state.doubled == 2


def test_computed_var_caches_a_missing_value():
    """A computed var returning `dataclasses.MISSING` is cached like any other value."""
    calls = 0

    class MissingValueState(BaseState):
        @computed_var
        def missing(self) -> object:
            nonlocal calls
            calls += 1
            return dataclasses.MISSING

    state = MissingValueState()
    assert state.missing is dataclasses.MISSING
    state._was_touched = False
    assert state.missing is dataclasses.MISSING
    assert calls == 1
    assert not state._was_touched


async def test_async_computed_var_caches_a_missing_value():
    """An async computed var returning `dataclasses.MISSING` is cached like any other value."""
    calls = 0

    class AsyncMissingValueState(BaseState):
        @computed_var
        async def missing(self) -> object:
            nonlocal calls
            calls += 1
            return dataclasses.MISSING

    state = AsyncMissingValueState()
    assert await state.missing is dataclasses.MISSING  # pyright: ignore [reportGeneralTypeIssues]
    state._was_touched = False
    assert await state.missing is dataclasses.MISSING  # pyright: ignore [reportGeneralTypeIssues]
    assert calls == 1
    assert not state._was_touched


class _Flavor(enum.IntEnum):
    SWEET = 1


class _Label(str):
    pass


class _Items(list):
    pass


@dataclasses.dataclass
class _Point:
    x: int = 0


@pytest.mark.parametrize(
    ("annotation", "value"),
    [
        (int, 1),
        (str, "a"),
        (float, 1.5),
        (bool, True),
        (int | None, None),
        (_Flavor, _Flavor.SWEET),
        (_Label, _Label("a")),
    ],
    ids=repr,
)
def test_field_read_leaves_immutable_values_unwrapped(annotation: Any, value: Any):
    """A field holding an immutable value reads back that very value.

    Args:
        annotation: The type of the field.
        value: The value to store.
    """
    state_cls = type(
        "ImmutableReadState",
        (BaseState,),
        {
            "__module__": __name__,
            "__annotations__": {"item": annotation},
            "item": value,
        },
    )
    state = state_cls()
    state.item = value  # pyright: ignore [reportAttributeAccessIssue]
    assert state.item is value  # pyright: ignore [reportAttributeAccessIssue]


@pytest.mark.parametrize(
    ("annotation", "value"),
    [
        (list[int], [1]),
        (dict[str, int], {"a": 1}),
        (set[int], {1}),
        (_Items, _Items([1])),
        (_Point, _Point(1)),
    ],
    ids=repr,
)
def test_field_read_wraps_mutable_values(annotation: Any, value: Any):
    """A field holding a mutable value reads back a proxy of it.

    Args:
        annotation: The type of the field.
        value: The value to store.
    """
    state_cls = type(
        "MutableReadState",
        (BaseState,),
        {"__module__": __name__, "__annotations__": {"item": annotation}},
    )
    state = state_cls()
    state.item = value  # pyright: ignore [reportAttributeAccessIssue]
    assert isinstance(state.item, MutableProxy)  # pyright: ignore [reportAttributeAccessIssue]
    assert state.item.__wrapped__ is value  # pyright: ignore [reportAttributeAccessIssue]


def test_cached_computed_var_checks_return_type_on_recompute_only(
    monkeypatch: pytest.MonkeyPatch,
):
    """A cached computed var validates its return type only when it recomputes."""

    class CheckedState(BaseState):
        items: list[int] = [1, 2, 3]

        @computed_var
        def doubled(self) -> list[int]:
            return [i * 2 for i in self.items]

    checked = []
    original = CheckedState.computed_vars["doubled"]._check_deprecated_return_type
    monkeypatch.setattr(
        type(CheckedState.computed_vars["doubled"]),
        "_check_deprecated_return_type",
        lambda self, instance, value: (
            checked.append(value) or original(instance, value)
        ),
    )
    state = CheckedState()

    assert state.doubled == [2, 4, 6]
    assert state.doubled == [2, 4, 6]
    assert checked == [[2, 4, 6]]

    state.items = [5]
    assert state.doubled == [10]
    assert checked == [[2, 4, 6], [10]]


@pytest.fixture
def restore_env_mode() -> Iterator[None]:
    """Restore REFLEX_ENV_MODE and the cached type check depth after a test.

    Yields:
        None.
    """
    original = os.environ.get(environment.REFLEX_ENV_MODE.name)
    yield
    if original is None:
        os.environ.pop(environment.REFLEX_ENV_MODE.name, None)
    else:
        os.environ[environment.REFLEX_ENV_MODE.name] = original
    _type_check_depth.cache_clear()


@pytest.mark.usefixtures("restore_env_mode")
def test_type_check_depth_follows_env_mode_set():
    """Setting REFLEX_ENV_MODE re-resolves the cached type check depth."""
    environment.REFLEX_ENV_MODE.set(constants.Env.DEV)
    assert _type_check_depth() == 1
    environment.REFLEX_ENV_MODE.set(constants.Env.PROD)
    assert _type_check_depth() == 0
    environment.REFLEX_ENV_MODE.set(None)
    assert _type_check_depth() == 1


@pytest.mark.usefixtures("restore_env_mode")
def test_type_check_depth_follows_env_mode_from_env_file(tmp_path: Path):
    """Loading an env file that sets REFLEX_ENV_MODE re-resolves the depth.

    Args:
        tmp_path: Pytest temporary directory.
    """
    environment.REFLEX_ENV_MODE.set(constants.Env.DEV)
    assert _type_check_depth() == 1
    env_file = tmp_path / ".env"
    env_file.write_text(
        f"{environment.REFLEX_ENV_MODE.name}={constants.Env.PROD.value}\n"
    )
    _load_dotenv_from_files([env_file])
    assert _type_check_depth() == 0


@pytest.mark.usefixtures("restore_env_mode")
@pytest.mark.parametrize(
    ("env_mode", "element_error_logged"),
    [(constants.Env.DEV, True), (constants.Env.PROD, False)],
)
def test_state_var_type_check_depth_follows_env_mode(
    caplog: pytest.LogCaptureFixture,
    env_mode: constants.Env,
    element_error_logged: bool,
):
    """Prod mode checks only the outer type of assigned and computed values.

    Args:
        caplog: Pytest log capture fixture.
        env_mode: The REFLEX_ENV_MODE value.
        element_error_logged: Whether a wrong element type is reported.
    """

    class DepthState(BaseState):
        items: list[int] = []
        wrong_elements: list[str] = []

        @computed_var
        def as_ints(self) -> list[int]:
            return self.wrong_elements  # pyright: ignore[reportReturnType]

    environment.REFLEX_ENV_MODE.set(env_mode)
    state = DepthState()

    with caplog.at_level(logging.ERROR, logger="reflex_base.vars.base"):
        state.items = ["a"]  # pyright: ignore[reportAttributeAccessIssue]
        state.wrong_elements = ["b"]
        _ = state.as_ints
    name = type(state).__name__
    messages = [r.getMessage() for r in caplog.records]
    assert any(f"{name}.items" in m for m in messages) is element_error_logged
    assert any(f"{name}.as_ints" in m for m in messages) is element_error_logged

    caplog.clear()
    with caplog.at_level(logging.ERROR, logger="reflex_base.vars.base"):
        state.items = "not a list"  # pyright: ignore[reportAttributeAccessIssue]
    assert any(f"{name}.items" in r.getMessage() for r in caplog.records)


_ValueT = TypeVar("_ValueT")


class _GenericValue(TypedDict, Generic[_ValueT]):
    value: _ValueT


@pytest.mark.usefixtures("restore_env_mode")
@pytest.mark.parametrize("env_mode", [constants.Env.DEV, constants.Env.PROD])
def test_assign_specialized_generic_typed_dict_var(
    caplog: pytest.LogCaptureFixture, env_mode: constants.Env
):
    """A specialized generic TypedDict var takes a valid dict and reports a non-dict.

    Args:
        caplog: Pytest log capture fixture.
        env_mode: The REFLEX_ENV_MODE value.
    """

    class GenericTypedDictState(BaseState):
        text: _GenericValue[str] = {"value": "a"}
        number: _GenericValue[int] = {"value": 1}

    environment.REFLEX_ENV_MODE.set(env_mode)
    state = GenericTypedDictState()

    with caplog.at_level(logging.ERROR, logger="reflex_base.vars.base"):
        state.text = {"value": "b"}
        state.number = {"value": 2}
        assert state.text == {"value": "b"}
        assert state.number == {"value": 2}
        assert {"text", "number"} <= state.dirty_vars
        assert caplog.messages == []

        state.number = ["c"]  # pyright: ignore[reportAttributeAccessIssue]
    expected = (
        f"Expected field '{GenericTypedDictState.__name__}.number' to receive type"
        f" '{_GenericValue[int]}', but got ['c'] of type '{list}'."
    )
    assert caplog.messages == [expected]


@pytest.mark.asyncio
async def test_cached_async_computed_var_checks_return_type_on_recompute_only(
    monkeypatch: pytest.MonkeyPatch,
):
    """A cached async computed var validates its return type only when it recomputes.

    Args:
        monkeypatch: Pytest monkeypatch fixture.
    """

    class AsyncCheckedState(BaseState):
        items: list[int] = [1, 2, 3]

        @computed_var
        async def doubled(self) -> list[int]:
            return [i * 2 for i in self.items]

    cvar = AsyncCheckedState.computed_vars["doubled"]
    checked = []
    original = cvar._check_deprecated_return_type
    monkeypatch.setattr(
        type(cvar),
        "_check_deprecated_return_type",
        lambda self, instance, value: (
            checked.append(value) or original(instance, value)
        ),
    )
    state = AsyncCheckedState()

    assert await state.doubled == [2, 4, 6]
    assert await state.doubled == [2, 4, 6]
    assert checked == [[2, 4, 6]]

    state.items = [5]
    assert await state.doubled == [10]
    assert checked == [[2, 4, 6], [10]]


def test_private_names_are_not_fields():
    """A double-underscore name is a plain class attribute unless declared a field.

    A name-mangled private attribute, a hand-mangled one and a dunder stay
    ordinary attributes, as before fields became descriptors.
    """

    class Model(EvenMoreBasicBaseState):
        __mangled: int = 1  # pyright: ignore[reportGeneralTypeIssues]
        __unannotated = 2
        _Model__by_hand: int = 3
        __dunder__: int = 4
        __declared: Field[int] = field(default=5)  # pyright: ignore[reportGeneralTypeIssues]
        __unannotated_declared = field(default=6)  # pyright: ignore[reportGeneralTypeIssues]
        _backend: int = 7

    assert set(Model.__fields__) == {
        "_Model__declared",
        "_Model__unannotated_declared",
        "_backend",
    }
    assert Model.__fields__["_Model__declared"]._backend
    model = Model()
    for name, value in (
        ("_Model__mangled", 1),
        ("_Model__unannotated", 2),
        ("_Model__by_hand", 3),
        ("__dunder__", 4),
    ):
        assert vars(Model)[name] == value
        assert getattr(model, name) == value
    for name, value in (
        ("_Model__declared", 5),
        ("_Model__unannotated_declared", 6),
    ):
        assert getattr(model, name) == value


def test_private_names_of_plain_base_are_not_fields():
    """A plain base's private names are not fields of a model inheriting it either."""

    class Plain:
        __mangled: int = 1
        __dunder__: int = 2
        _backend: int = 3

    class Model(Plain, EvenMoreBasicBaseState):
        pass

    assert set(Model.__fields__) == {"_backend"}
    name = "_Plain__mangled"
    assert getattr(Model(), name) == 1


def test_new_default_for_inherited_private_field_stays_a_field():
    """A private name shadowing an inherited explicit field is a field as well."""

    class Parent(EvenMoreBasicBaseState):
        __counter__: Field[int] = field(default=1)

    class Annotated(Parent):
        __counter__: int = 2  # pyright: ignore[reportIncompatibleVariableOverride]

    class Unannotated(Parent):
        __counter__ = 2  # pyright: ignore[reportAssignmentType]

    for child in (Annotated, Unannotated):
        child_field = child.__fields__["__counter__"]
        assert child_field is not Parent.__fields__["__counter__"]
        assert child_field.default == 2
        assert isinstance(vars(child)["__counter__"], Field)
        assert child().__counter__ == 2


def test_from_state_hook_subscribes_to_the_field():
    """A state field's hook names the field, so its readers skip other changes."""
    assert VarData.from_state("s", "a").hooks == (
        f'const s = useStateContext("s", ["a{FIELD_MARKER}"])',
    )
    assert VarData.from_state("s").hooks == ('const s = useStateContext("s")',)


@pytest.mark.parametrize("js_expr", ["value", "items_rx_state_[0]"])
def test_var_set_state_subscribes_to_the_whole_substate(js_expr: str):
    """The expression may read any key, so its only hook reads the whole substate.

    Args:
        js_expr: The expression read from the state.
    """
    var = Var(_js_expr=js_expr, _var_type=str)._var_set_state("s")
    var_data = var._get_all_var_data()
    assert var_data is not None
    assert var_data.hooks == ('const s = useStateContext("s")',)
    assert var_data.field_dependencies == {"s": (js_expr,)}


def _identical(leaves: Sequence[Var], *expected: Var) -> bool:
    """Check that the leaves are exactly the given var objects, in order.

    ``Var.__eq__`` builds a var, so lists of vars cannot be compared directly.

    Args:
        leaves: The leaves returned.
        *expected: The vars the compound var was built from.

    Returns:
        Whether each leaf is the expected var object.
    """
    return len(leaves) == len(expected) and all(
        leaf is var for leaf, var in zip(leaves, expected, strict=True)
    )


def test_get_leaf_vars_returns_a_leaf_alone() -> None:
    var = Var(_js_expr="state.a")
    (same,) = get_leaf_vars(var)
    assert same is var


def test_get_leaf_vars_dissolves_literals() -> None:
    """A constant literal reads nothing; a container or a color what it holds.

    A raw item is converted the way the renderer does, so an f-string with a
    var inside a list still reads that var. Any other literal value stays
    whole, since what it reads is not known.
    """
    a = Var(_js_expr="state.a")
    b = Var(_js_expr="state.b").to(int)

    assert get_leaf_vars(LiteralVar.create(1)) == []
    assert get_leaf_vars(LiteralVar.create("text")) == []
    assert get_leaf_vars(LiteralVar.create(decimal.Decimal("1.5"))) == []
    assert get_leaf_vars(LiteralVar.create(range(3))) == []
    assert get_leaf_vars(LiteralVar.create(datetime.datetime(2020, 1, 1))) == []
    assert get_leaf_vars(LiteralVar.create({1, 2})) == []
    assert get_leaf_vars(LiteralVar.create(frozenset({1, 2}))) == []
    assert _identical(get_leaf_vars(LiteralVar.create([1, a, [b]])), a, b)
    assert _identical(get_leaf_vars(LiteralVar.create({"k": a, b: 2})), a, b)
    assert _identical(get_leaf_vars(LiteralVar.create({a})), a)
    assert _identical(get_leaf_vars(LiteralVar.create(frozenset({a}))), a)
    assert _identical(get_leaf_vars(LiteralVar.create([f"{a}-x"])), a)
    # A var that is the whole of a formatted string is decoded into a new object.
    (decoded,) = get_leaf_vars(LiteralVar.create([f"{a}"]))
    assert decoded is not a
    assert decoded.equals(a)
    assert _identical(get_leaf_vars(LiteralVar.create(Color("red", shade=b))), b)
    event = LiteralVar.create(rx.console_log(a))
    (same,) = get_leaf_vars(event)
    assert same is event


def test_get_leaf_vars_unwraps_operations_and_casts() -> None:
    """Operands come back in order, through nested operations and casts, once."""
    a = Var(_js_expr="state.a").to(int)
    b = Var(_js_expr="state.b").to(int)

    assert _identical(get_leaf_vars((a + 1) * b), a, b)
    assert _identical(get_leaf_vars((a + b).to(str)), a, b)
    assert _identical(get_leaf_vars(a + a), a)
    # A cast of a leaf is the leaf, as the caller holds it.
    assert _identical(get_leaf_vars(a), a)


def test_get_leaf_vars_reads_through_a_function_body() -> None:
    """A function reads what its body reads, other than its own parameters."""
    items = Var(_js_expr="state.items").to(list[str])
    outer = Var(_js_expr="outer").to(str)

    assert _identical(get_leaf_vars(items.filter(lambda item: item == "r")), items)
    assert _identical(
        get_leaf_vars(items.filter(lambda item: item == outer)), items, outer
    )
    nested = items.map(lambda item: items.filter(lambda other: other == item))
    assert _identical(get_leaf_vars(nested), items)
    rest = Var(_js_expr="rest").to(list[str])
    spread = ArgsFunctionOperation.create((), rest[0] + outer, rest="rest")
    assert _identical(get_leaf_vars(spread), outer)
    colored = items.map(lambda item: Color(outer, shade=item.to(int)))
    assert _identical(get_leaf_vars(colored), items, outer)
    priced = items.map(lambda item: item.length() + decimal.Decimal("1.5"))
    assert _identical(get_leaf_vars(priced), items)
    # A cast around a function reads like the function.
    x = Var(_js_expr="x").to(int)
    cast = ArgsFunctionOperation.create(("x",), x + items.length()).to(FunctionVar)
    assert _identical(get_leaf_vars(cast), items)
    # A named function is a leaf.
    fn = FunctionStringVar.create("fn")
    assert _identical(get_leaf_vars(fn), fn)


def test_get_leaf_vars_keeps_a_function_whole_when_a_leaf_reads_a_parameter() -> None:
    """A body leaf that is not a parameter itself may still read one.

    Hoisting it out of the function would name something bound only inside.
    """
    items = Var(_js_expr="state.items").to(list[str])
    other = Var(_js_expr="state.other").to(list[str])

    built = items.map(lambda item: Var(_js_expr=f"{item}.length").to(int))
    array, function = get_leaf_vars(built)
    assert array is items
    assert isinstance(function, FunctionVar)

    closing = items.map(lambda item: other.map(lambda o: rx.console_log(item)))
    array, function = get_leaf_vars(closing)
    assert array is items
    assert isinstance(function, FunctionVar)


def test_get_leaf_vars_keeps_a_function_with_an_opaque_body_whole() -> None:
    """A literal kept whole may read the parameters; the function stays whole."""
    items = Var(_js_expr="state.items").to(list[str])

    array, function = get_leaf_vars(items.map(lambda item: rx.console_log(item)))

    assert str(array) == "state.items"
    assert isinstance(function, FunctionVar)


def test_get_leaf_vars_converts_raw_operands() -> None:
    """A raw operand is rendered through LiteralVar.create, so it is read that way."""
    a = Var(_js_expr="state.a")
    n = Var(_js_expr="state.n").to(int)
    fn = FunctionStringVar.create("fn")

    call = fn.call(Color("red", shade=n), [a, 1], f"{a}-x")
    assert _identical(get_leaf_vars(call), fn, n, a)


def test_get_leaf_vars_unwraps_operations_with_their_own_fields() -> None:
    """Operations outside ``var_operation`` keep their operands in fields."""
    items = Var(_js_expr="state.items").to(list[str])
    n = Var(_js_expr="state.n").to(int)
    obj = Var(_js_expr="state.obj").to(dict[str, str])
    key = Var(_js_expr="state.key").to(str)
    fn = FunctionStringVar.create("fn")

    assert _identical(get_leaf_vars(items[1:]), items)
    assert _identical(get_leaf_vars(items[n:][0]), items, n)
    assert _identical(get_leaf_vars(obj[key]), obj, key)
    assert _identical(get_leaf_vars(key + "-" + key.upper()), key)
    assert _identical(get_leaf_vars(fn.call(n, items[0])), fn, n, items)


def test_get_leaf_vars_sorts_every_cached_operation() -> None:
    """Each cached operation is sorted on purpose.

    A new operation class has to be added here after deciding whether every
    value it holds in a field is one it reads, so the generic unwrapping applies,
    or whether it needs its own branch or is a leaf.

    Classes are compared by name: a ``slots=True`` dataclass is a rebuilt copy
    of the class first defined, and the discarded original stays in
    ``__subclasses__`` until it is garbage collected.

    The walk stops at classes defined outside Reflex: an installed package's
    var subclass gets a ``*CastedVar`` generated in ``reflex_base.vars.base``,
    which would otherwise be counted as one of Reflex's own operations.
    """

    def subclasses(cls: type) -> set[type]:
        own = {
            sub
            for sub in cls.__subclasses__()
            if sub.__module__.startswith(("reflex_base.", "reflex."))
        }
        return own.union(*(subclasses(sub) for sub in own))

    def names(classes: Iterable[type]) -> set[str]:
        return {f"{cls.__module__}.{cls.__qualname__}" for cls in classes}

    operations = subclasses(CachedVarOperation)

    assert names(operations) == names({
        CustomVarOperation,
        ArraySliceOperation,
        ObjectItemOperation,
        ConcatVarOperation,
        VarOperationCall,
        ReflexURLCastedVar,
        RouterDataVar,
        # Literals read what their value holds, or nothing for a constant.
        LiteralArrayVar,
        LiteralSetVar,
        LiteralObjectVar,
        LiteralColorVar,
        LiteralRangeVar,
        # Functions read their body minus their parameters.
        ArgsFunctionOperation,
        ArgsFunctionOperationBuilder,
        # Leaves: a state field access, and literals of other values.
        StateOperation,
        LiteralComponentVar,
        LiteralEventVar,
        LiteralEventChainVar,
    })


def test_optional_collection_computed_vars_are_typed_by_collection():
    """A computed var of an optional collection reads as that collection's var."""

    class OptionalCollectionState(rx.State):
        @rx.var
        def opt_list(self) -> list[str] | None:
            return None

        @rx.var
        def opt_tuple(self) -> tuple[int, ...] | None:
            return None

        @rx.var
        def opt_set(self) -> set[str] | None:
            return None

        @rx.var
        def opt_frozenset(self) -> frozenset[int] | None:
            return None

        @rx.var
        async def async_opt_list(self) -> list[str] | None:
            return None

        @rx.var
        async def async_opt_set(self) -> set[str] | None:
            return None

    typing.assert_type(OptionalCollectionState.opt_list, ArrayVar[list[str]])
    typing.assert_type(OptionalCollectionState.opt_tuple, ArrayVar[tuple[int, ...]])
    typing.assert_type(OptionalCollectionState.opt_set, SetVar[set[str]])
    typing.assert_type(OptionalCollectionState.opt_frozenset, SetVar[frozenset[int]])
    typing.assert_type(OptionalCollectionState.async_opt_list, ArrayVar[list[str]])
    typing.assert_type(OptionalCollectionState.async_opt_set, SetVar[set[str]])
    for var in (
        OptionalCollectionState.opt_list,
        OptionalCollectionState.opt_tuple,
        OptionalCollectionState.async_opt_list,
    ):
        assert isinstance(var, ArrayVar)
    for var in (
        OptionalCollectionState.opt_set,
        OptionalCollectionState.opt_frozenset,
        OptionalCollectionState.async_opt_set,
    ):
        assert isinstance(var, SetVar)
    assert str(OptionalCollectionState.opt_list.length()).endswith(" ?? []).length")
    assert str(OptionalCollectionState.opt_set.length()).endswith(" ?? []).length")
