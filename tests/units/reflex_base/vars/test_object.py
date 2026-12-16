"""Tests for reflex_base.vars.object."""

import dataclasses
from typing import Any, TypedDict

import pytest
from reflex_base.vars.base import LiteralVar, Var
from reflex_base.vars.number import BooleanVar
from reflex_base.vars.object import ObjectVar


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
