"""Tests for reflex_base.vars.set."""

import dataclasses
import operator
import re
import typing
from collections.abc import Sequence
from typing import Any

import pytest
from reflex_base.utils import serializers
from reflex_base.utils.exceptions import VarTypeError
from reflex_base.vars.base import LiteralVar, Var, VarData
from reflex_base.vars.number import BooleanVar, NumberVar
from reflex_base.vars.sequence import ArrayVar, LiteralArrayVar, StringVar
from reflex_base.vars.set import LiteralSetVar, SetVar

import reflex as rx


def _tags() -> SetVar[set[str]]:
    return Var(_js_expr="state.tags").to(set[str])


def test_set_literal_is_a_set_var():
    """A set literal renders as a sorted array and is typed by its elements."""
    var = LiteralVar.create({"b", "a"})
    typing.assert_type(var, LiteralSetVar[set[str]])
    assert isinstance(var, LiteralSetVar)
    assert var._var_type == set[str]
    assert str(var) == '["a", "b"]'
    assert var.json() == '["a", "b"]'


def test_frozenset_literal_is_a_set_var():
    """A frozenset literal keeps its frozenset type."""
    var = LiteralVar.create(frozenset({3, 1, 2}))
    typing.assert_type(var, LiteralSetVar[frozenset[int]])
    assert var._var_type == frozenset[int]
    assert str(var) == "[1, 2, 3]"
    assert LiteralVar.create(frozenset()).json() == "[]"


def test_set_literal_with_incomparable_elements():
    """Elements that do not sort stay in the set's own order."""
    var = LiteralVar.create({1, "a"})
    assert str(var) in ('[1, "a"]', '["a", 1]')


def test_set_literal_holds_vars():
    """A set literal carries the var data of its elements."""
    var_data = VarData(hooks={"const x = 1": None})
    inner = Var(_js_expr="x", _var_type=str, _var_data=var_data).guess_type()
    var = LiteralVar.create({inner})
    assert str(var) == "[x]"
    assert var._get_all_var_data() == var_data
    assert LiteralSetVar._get_all_var_data_without_creating_var({inner}) == var_data
    assert LiteralSetVar._get_all_var_data_without_creating_var({"x"}) is None


def _helper_imports(var: Var) -> list[str]:
    var_data = var._get_all_var_data()
    assert var_data is not None
    return [
        import_var.tag
        for import_var in dict(var_data.imports)["$/utils/helpers/set.js"]
        if import_var.tag
    ]


def test_set_typed_var_guesses_set_var():
    """A var annotated set[T] or frozenset[T] becomes a SetVar, not an ArrayVar."""
    tags = _tags()
    assert isinstance(tags, SetVar)
    assert not isinstance(tags, ArrayVar)
    frozen = Var(_js_expr="f", _var_type=frozenset[int]).guess_type()
    assert isinstance(frozen, SetVar)
    assert isinstance(Var(_js_expr="s", _var_type=set).guess_type(), SetVar)
    assert isinstance(Var(_js_expr="s").to(set[str]), SetVar)
    typing.assert_type(Var(_js_expr="s").to(set[str]), SetVar[set[str]])
    typing.assert_type(Var(_js_expr="s").to(frozenset[str]), SetVar[frozenset[str]])
    assert isinstance(Var(_js_expr="l", _var_type=list[str]).guess_type(), ArrayVar)


def test_set_contains_and_length():
    tags = _tags()
    contains = tags.contains("x")
    typing.assert_type(contains, BooleanVar)
    assert isinstance(contains, BooleanVar)
    assert str(contains) == 'pySetHas(state.tags, "x")'
    assert _helper_imports(contains) == ["pySetHas"]
    assert str(tags.has("x")) == 'pySetHas(state.tags, "x")'
    length = tags.length()
    typing.assert_type(length, NumberVar[int])
    assert str(length) == "state.tags.length"
    assert str(tags.size()) == "state.tags.length"


@pytest.mark.parametrize(
    ("operation", "helper"),
    [
        ("union", "pySetUnion"),
        ("intersection", "pySetIntersection"),
        ("difference", "pySetDifference"),
        ("symmetric_difference", "pySetSymmetricDifference"),
    ],
)
def test_set_combinations_return_set_vars(operation: str, helper: str):
    tags = _tags()
    other = Var(_js_expr="state.other", _var_type=set[str]).guess_type()
    result = getattr(tags, operation)(other)
    assert isinstance(result, SetVar)
    assert result._var_type == set[str]
    assert str(result) == f"{helper}(state.tags, state.other)"
    assert _helper_imports(result) == [helper]


@pytest.mark.parametrize(
    ("operation", "expected"),
    [
        ("issubset", "pySetIsSubset(state.tags, state.other)"),
        ("issuperset", "pySetIsSubset(state.other, state.tags)"),
        ("isdisjoint", "pySetIsDisjoint(state.tags, state.other)"),
    ],
)
def test_set_comparisons_return_boolean_vars(operation: str, expected: str):
    tags = _tags()
    other = Var(_js_expr="state.other", _var_type=set[str]).guess_type()
    result = getattr(tags, operation)(other)
    assert isinstance(result, BooleanVar)
    assert str(result) == expected
    assert _helper_imports(result) == [expected.split("(")[0]]


def test_set_operations_accept_literals_and_arrays():
    """The other operand may be a python set, frozenset, list, tuple or an array var."""
    tags = _tags()
    assert str(tags.union({"z"})) == 'pySetUnion(state.tags, ["z"])'
    assert str(tags.union(frozenset({"z"}))) == 'pySetUnion(state.tags, ["z"])'
    assert str(tags.issubset(["a", "b"])) == 'pySetIsSubset(state.tags, ["a", "b"])'
    items = Var(_js_expr="state.items", _var_type=list[int]).guess_type()
    union = tags.union(items)
    assert union._var_type == set[str | int]
    assert str(tags.intersection(("a",))) == 'pySetIntersection(state.tags, ["a"])'


def test_set_of_tuples():
    """Structured elements render as nested arrays; the helpers compare them by value."""
    points = Var(_js_expr="state.points").to(set[tuple[int, int]])
    assert str(points.contains((1, 2))) == "pySetHas(state.points, [1, 2])"
    assert str(LiteralVar.create({(1, 2)}).intersection({(1, 2)})) == (
        "pySetIntersection([[1, 2]], [[1, 2]])"
    )
    typing.assert_type(points.to_array()[0], ArrayVar[tuple[int, int]])
    assert points.to_array()[0]._var_type == tuple[int, int]


def test_set_operations_keep_frozenset_type():
    frozen = Var(_js_expr="f").to(frozenset[int])
    assert frozen.union({1.5})._var_type == frozenset[int | float]
    assert frozen.intersection({1})._var_type == frozenset[int]
    assert frozen.symmetric_difference({"a"})._var_type == frozenset[int | str]


def test_untyped_set_operations():
    """A bare set type has Any elements."""
    bare = Var(_js_expr="s").to(set)
    assert bare.union({1})._var_type == set[Any | int]
    assert bare.intersection({1})._var_type is set
    assert bare.to_array()._var_type == Sequence[Any]


@pytest.mark.parametrize(
    "operation",
    [
        "union",
        "intersection",
        "difference",
        "symmetric_difference",
        "issubset",
        "issuperset",
        "isdisjoint",
    ],
)
def test_set_operations_reject_other_operands(operation: str):
    with pytest.raises(VarTypeError):
        getattr(_tags(), operation)(1)
    with pytest.raises(VarTypeError):
        getattr(_tags(), operation)(Var(_js_expr="n", _var_type=int).guess_type())


def test_set_to_array():
    """The array view is the same JS expression, typed as a sequence."""
    tags = _tags()
    array = tags.to_array()
    typing.assert_type(array, ArrayVar[Sequence[str]])
    assert isinstance(array, ArrayVar)
    assert array._var_type == Sequence[str]
    assert str(array) == "state.tags"
    first = array[0]
    typing.assert_type(first, StringVar)
    assert str(first) == "state.tags?.at?.(0)"
    assert re.fullmatch(
        r"state\.tags\.map\(\(\((\w+)\) => \1\.toUpperCase\(\)\)\)",
        str(array.map(lambda item: item.upper())),
    )
    frozen = Var(_js_expr="f").to(frozenset[int])
    typing.assert_type(frozen.to_array(), ArrayVar[Sequence[int]])
    assert frozen.to_array()._var_type == Sequence[int]


def test_foreach_over_an_optional_set_is_null_safe():
    """rx.foreach iterates an optional set's array view, which reads None as empty."""
    maybe = Var(_js_expr="state.maybe", _var_type=set[str] | None).guess_type()
    assert isinstance(maybe, SetVar)
    component = rx.foreach(maybe, lambda tag: rx.text(tag))
    assert component.iterable._var_type == Sequence[str]
    assert str(component.iterable) == "(state.maybe ?? [])"


def test_set_concatenation_fallbacks():
    """`set + set` and `array + set` still compile, as arrays, with a warning."""
    tags = _tags()
    other = Var(_js_expr="state.other").to(set[str])
    items = Var(_js_expr="state.items").to(list[str])
    assert str(tags + other) == "[...state.tags, ...state.other]"  # pyright: ignore[reportDeprecated]
    assert str(items + tags) == "[...state.items, ...state.tags]"  # pyright: ignore[reportDeprecated]
    assert str(tags + items) == "[...state.tags, ...state.items]"  # pyright: ignore[reportDeprecated]
    with pytest.raises(VarTypeError):
        _ = items + 1  # pyright: ignore[reportOperatorIssue]


def test_array_comparisons_with_a_set_operand_are_reflected(mocker):
    """`array < set` compiles on the set's deprecated path, as `set > array`."""
    deprecate = mocker.patch("reflex_base.vars.set.console.deprecate")
    tags = _tags()
    items = Var(_js_expr="state.items").to(list[str])
    assert str(items < tags) == "(compareArrays(state.tags, state.items) > 0)"  # pyright: ignore[reportOperatorIssue]
    assert str(items <= tags) == "(compareArrays(state.tags, state.items) >= 0)"  # pyright: ignore[reportOperatorIssue]
    assert str(items > tags) == "(compareArrays(state.tags, state.items) < 0)"  # pyright: ignore[reportOperatorIssue]
    assert str(items >= tags) == "(compareArrays(state.tags, state.items) <= 0)"  # pyright: ignore[reportOperatorIssue]
    assert [call.kwargs["feature_name"] for call in deprecate.call_args_list] == [
        "SetVar.__gt__",
        "SetVar.__ge__",
        "SetVar.__lt__",
        "SetVar.__le__",
    ]
    with pytest.raises(VarTypeError):
        _ = items < 1  # pyright: ignore[reportOperatorIssue]


def test_set_array_operations_are_deprecated(mocker):
    """Sequence operations still work on a set var, with a deprecation warning."""
    deprecate = mocker.patch("reflex_base.vars.set.console.deprecate")
    tags = _tags()

    assert str(tags[0]) == "state.tags?.at?.(0)"  # pyright: ignore[reportDeprecated]
    deprecate.assert_called_once()
    assert deprecate.call_args.kwargs["feature_name"] == "SetVar.__getitem__"
    assert ".to_array()" in deprecate.call_args.kwargs["reason"]

    deprecate.reset_mock()
    assert re.fullmatch(
        r"state\.tags\.map\(\(\((\w+)\) => \1\.toUpperCase\(\)\)\)",
        str(tags.map(lambda item: item.upper())),  # pyright: ignore[reportDeprecated]
    )
    assert deprecate.call_args.kwargs["feature_name"] == "SetVar.map"

    deprecate.reset_mock()
    assert str(tags.join(",")) == 'state.tags.join(",")'  # pyright: ignore[reportDeprecated]
    assert str(tags.reverse()) == "state.tags.slice().reverse()"  # pyright: ignore[reportDeprecated]
    assert str(tags * 2) == (  # pyright: ignore[reportDeprecated]
        "Array.from({ length: 2 }).flatMap(() => state.tags)"
    )
    assert str(tags + tags.to_array()) == "[...state.tags, ...state.tags]"  # pyright: ignore[reportDeprecated]
    assert str(tags.filter(lambda item: item == "a")).startswith("state.tags.filter(")  # pyright: ignore[reportDeprecated]
    assert str(tags.reduce(operator.add, "")).startswith("state.tags.reduce(")  # pyright: ignore[reportDeprecated]
    assert str(tags.flat_map(lambda item: item)).startswith("pyFlatMap(state.tags")  # pyright: ignore[reportDeprecated]
    assert str(tags.pluck("a")).startswith("state.tags.map(")  # pyright: ignore[reportDeprecated]
    assert deprecate.call_count == 8


def test_set_comparison_and_field_contains_fallbacks(mocker):
    """Array comparisons, `contains` with a field and `number * set` still compile, with a warning."""
    deprecate = mocker.patch("reflex_base.vars.set.console.deprecate")
    tags = _tags()
    other = Var(_js_expr="state.other").to(set[str])
    count = Var(_js_expr="state.count").to(int)

    assert str(tags < other) == "(compareArrays(state.tags, state.other) < 0)"  # pyright: ignore[reportDeprecated]
    assert str(tags <= ["a"]) == '(compareArrays(state.tags, ["a"]) <= 0)'  # pyright: ignore[reportDeprecated]
    assert str(tags > other) == "(compareArrays(state.tags, state.other) > 0)"  # pyright: ignore[reportDeprecated]
    assert str(tags >= other) == "(compareArrays(state.tags, state.other) >= 0)"  # pyright: ignore[reportDeprecated]
    assert str(tags.contains("a", "name")) == (  # pyright: ignore[reportDeprecated]
        'state.tags.some(((field, needle) => obj => obj[field] === needle)("name", "a"))'
    )
    # `number * set` is left out of the static types; it only warns at runtime.
    number_times_set = str(count * tags)  # pyright: ignore[reportOperatorIssue]
    assert number_times_set == (
        "Array.from({ length: state.count }).flatMap(() => state.tags)"
    )
    assert str(tags * count) == number_times_set  # pyright: ignore[reportDeprecated]
    assert deprecate.call_count == 7
    assert deprecate.call_args_list[4].kwargs["feature_name"] == (
        "SetVar.contains(field)"
    )


def test_state_set_fields_are_set_vars():
    """Set-typed state fields and computed vars are typed as SetVar statically and at runtime."""

    class SetState(rx.State):
        tags: rx.Field[set[str]] = rx.field({"a"})
        frozen: rx.Field[frozenset[int]] = rx.field(frozenset({1}))
        maybe: rx.Field[set[str] | None] = rx.field(None)

        @rx.var
        def doubled(self) -> set[str]:
            return {tag * 2 for tag in self.tags}

        @rx.var
        def frozen_doubled(self) -> frozenset[int]:
            return frozenset(value * 2 for value in self.frozen)

    typing.assert_type(SetState.tags, SetVar[set[str]])
    typing.assert_type(SetState.frozen, SetVar[frozenset[int]])
    typing.assert_type(SetState.maybe, SetVar[set[str]])
    typing.assert_type(SetState.doubled, SetVar[set[str]])
    typing.assert_type(SetState.frozen_doubled, SetVar[frozenset[int]])
    typing.assert_type(SetState.tags.contains("x"), BooleanVar)
    assert isinstance(SetState.tags, SetVar)
    assert isinstance(SetState.frozen, SetVar)
    assert isinstance(SetState.maybe, SetVar)
    assert isinstance(SetState.doubled, SetVar)
    assert isinstance(SetState.frozen_doubled, SetVar)
    assert SetState.tags.to_array()._var_type == Sequence[str]
    assert serializers.serialize(frozenset({1})) == [1]


def test_foreach_accepts_a_set_var():
    """rx.foreach iterates the array view of a set var."""
    tags = _tags()
    component = rx.foreach(tags, lambda tag: rx.text(tag))
    assert component.iterable._var_type == Sequence[str]
    assert str(component.iterable) == "state.tags"
    literal = rx.foreach({"a", "b"}, lambda tag: rx.text(tag))
    assert str(literal.iterable) == '["a", "b"]'


def test_set_inside_array_literal():
    """A set nested in an array literal still renders as an array."""
    var = LiteralVar.create([{2, 1}, "x"])
    assert isinstance(var, LiteralArrayVar)
    assert str(var) == '[[1, 2], "x"]'
    assert var.json() == '[[1, 2], "x"]'


def _maybe(var_type: Any = set[str] | None) -> SetVar:
    var = Var(_js_expr="state.maybe", _var_type=var_type).guess_type()
    assert isinstance(var, SetVar)
    return var


def test_optional_set_array_view_treats_none_as_empty():
    """An optional set's length and array view read a null value as an empty set."""
    maybe = _maybe()
    assert str(maybe.length()) == "(state.maybe ?? []).length"
    assert str(maybe.size()) == "(state.maybe ?? []).length"
    array = maybe.to_array()
    assert str(array) == "(state.maybe ?? [])"
    assert array._var_type == Sequence[str]
    assert str(array.join(",")) == '(state.maybe ?? []).join(",")'
    frozen = _maybe(frozenset[int] | None).to_array()
    assert frozen._var_type == Sequence[int]


@pytest.mark.parametrize(
    ("operation", "expected"),
    [
        ("contains", 'pySetHas(state.maybe, "z")'),
        ("union", 'pySetUnion(state.maybe, ["z"])'),
        ("intersection", 'pySetIntersection(state.maybe, ["z"])'),
        ("difference", 'pySetDifference(state.maybe, ["z"])'),
        ("symmetric_difference", 'pySetSymmetricDifference(state.maybe, ["z"])'),
        ("issubset", 'pySetIsSubset(state.maybe, ["z"])'),
        ("issuperset", 'pySetIsSubset(["z"], state.maybe)'),
        ("isdisjoint", 'pySetIsDisjoint(state.maybe, ["z"])'),
    ],
)
def test_optional_set_operations_use_the_null_safe_helpers(
    operation: str, expected: str
):
    """Optional sets compile to the same helpers, which read null as an empty set."""
    argument = "z" if operation == "contains" else {"z"}
    assert str(getattr(_maybe(), operation)(argument)) == expected


@pytest.mark.parametrize(
    "operation", ["union", "intersection", "difference", "symmetric_difference"]
)
@pytest.mark.parametrize(
    ("lhs_type", "rhs_type", "expected"),
    [
        (set[str] | None, set[str], set[str]),
        (set[str], set[str] | None, set[str]),
        (set[str] | None, set[str] | None, set[str]),
        (frozenset[str] | None, set[str], frozenset[str]),
    ],
)
def test_optional_set_combinations_are_not_optional(
    operation: str, lhs_type: Any, rhs_type: Any, expected: Any
):
    """A set built from optional sets is never null, and keeps frozenset-ness."""
    lhs = _maybe(lhs_type)
    rhs = Var(_js_expr="state.other", _var_type=rhs_type).guess_type()
    result = getattr(lhs, operation)(rhs)
    assert result._var_type == expected
    assert str(result.length()) == f"{result!s}.length"


def test_optional_set_deprecated_array_operations_treat_none_as_empty(mocker):
    """The deprecated array operations go through the null-safe array view."""
    mocker.patch("reflex_base.vars.set.console.deprecate")
    maybe = _maybe()
    assert str(maybe.join(",")) == '(state.maybe ?? []).join(",")'  # pyright: ignore[reportDeprecated]
    assert str(maybe.contains("a", "name")) == (  # pyright: ignore[reportDeprecated]
        '(state.maybe ?? []).some(((field, needle) => obj => obj[field] === needle)("name", "a"))'
    )
    items = Var(_js_expr="state.items").to(list[str])
    assert str(maybe + items) == "[...(state.maybe ?? []), ...state.items]"  # pyright: ignore[reportDeprecated]
    assert str(items + maybe) == "[...state.items, ...(state.maybe ?? [])]"  # pyright: ignore[reportDeprecated]


def test_optional_set_fields_of_state_and_objects_treat_none_as_empty():
    """Optional set state fields, computed vars and object fields read None as empty."""

    @dataclasses.dataclass
    class Tagged:
        tags: set[str] | None = None

    class OptionalSetState(rx.State):
        maybe: rx.Field[set[str] | None] = rx.field(None)
        item: rx.Field[Tagged] = rx.field(default_factory=Tagged)
        missing: rx.Field[Tagged | None] = rx.field(None)

        @rx.var
        def computed(self) -> frozenset[int] | None:
            return None

    for var in (
        OptionalSetState.maybe,
        OptionalSetState.item.tags,
        OptionalSetState.missing.tags,
        OptionalSetState.computed,
    ):
        assert isinstance(var, SetVar)
        assert str(var.length()) == f"({var!s} ?? []).length"
    computed = OptionalSetState.computed
    assert isinstance(computed, SetVar)
    assert computed.union({1})._var_type == frozenset[int]
