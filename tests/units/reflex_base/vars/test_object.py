"""Tests for reflex_base.vars.object."""

import dataclasses
from typing import Any, TypedDict

import pytest
from reflex_base.vars.base import LiteralVar, Var
from reflex_base.vars.number import BooleanVar
from reflex_base.vars.object import ObjectVar, var_access_path


class _UserDict(TypedDict):
    name: str


@dataclasses.dataclass
class _UserDataclass:
    name: str


def _object(var_type: Any, js_expr: str = "state.maybe") -> ObjectVar:
    var = Var(_js_expr=js_expr, _var_type=var_type).guess_type()
    assert isinstance(var, ObjectVar)
    return var


@pytest.mark.parametrize(
    ("var_type", "expected_inner_type"),
    [
        (dict[str, int] | None, dict[str, int]),
        (_UserDict | None, _UserDict),
        (_UserDataclass | None, _UserDataclass),
    ],
)
def test_optional_object_contains_guards_none(var_type: Any, expected_inner_type: Any):
    """contains() on an optional ObjectVar treats null/undefined as {}."""
    maybe = _object(var_type)
    guarded = maybe._or_empty()
    assert guarded is not maybe
    assert guarded._var_type == expected_inner_type

    contains = maybe.contains("a")
    assert isinstance(contains, BooleanVar)
    assert str(contains) == '(state.maybe ?? {}).hasOwnProperty("a")'


def test_required_object_contains_omits_null_guard():
    """contains() on a non-optional ObjectVar compiles without the null guard."""
    required = _object(dict[str, int], js_expr="state.obj")
    assert required._or_empty() is required
    assert str(required.contains("a")) == 'state.obj.hasOwnProperty("a")'
    assert (
        str(LiteralVar.create({"a": 1}).contains("a"))
        == '({ ["a"] : 1 }).hasOwnProperty("a")'
    )


@dataclasses.dataclass
class Tagged:
    """An object with an attribute to read into."""

    tags: list[str] = dataclasses.field(default_factory=list)


def test_var_access_path_follows_attribute_item_and_index_access() -> None:
    """Attribute, item and index access walk down through casts to the var read from."""
    rows = Var(_js_expr="state.rows")
    mapping = Var(_js_expr="state.mapping")

    root, keys = var_access_path(rows.to(list[Tagged])[0].tags.to(list[str])[-1])
    assert root is rows
    assert keys == (0, "tags", -1)

    root, keys = var_access_path(
        mapping.to(dict[int, Tagged])[1].to(ObjectVar, Tagged).tags
    )
    assert root is mapping
    assert keys == (1, "tags")

    root, keys = var_access_path(rows.to(list[int]))
    assert root is rows
    assert keys == ()


def test_var_access_path_keeps_keys_that_are_vars() -> None:
    """A key or index that is no literal is kept as its var."""
    rows = Var(_js_expr="state.rows")
    index = Var(_js_expr="state.index").to(int)
    key = Var(_js_expr="state.key").to(str)

    root, keys = var_access_path(rows.to(list[dict[str, int]])[index][key])

    assert root is rows
    assert len(keys) == 2
    assert keys[0] is index
    assert keys[1] is key


def test_var_access_path_stops_at_other_operations() -> None:
    """Any other operation is the root, with the keys read off its result."""
    n = Var(_js_expr="state.n").to(int)
    items = Var(_js_expr="state.items").to(list[int])

    root, keys = var_access_path(n + 1)
    assert str(root) == "(state.n + 1)"
    assert keys == ()

    root, keys = var_access_path(items.reverse()[0])
    assert str(root) == str(items.reverse())
    assert keys == (0,)
