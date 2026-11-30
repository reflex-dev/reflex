"""Tests for reflex_base.vars.object."""

import typing
from typing import Generic

import pytest
import typing_extensions
from reflex_base.utils.exceptions import VarAttributeError
from reflex_base.vars.base import Var
from reflex_base.vars.object import ObjectVar

_T = typing_extensions.TypeVar("_T")


class _TypingPoint(typing.TypedDict):
    """A TypedDict from the typing module."""

    x: int
    name: str


class _ExtensionsPoint(typing_extensions.TypedDict):
    """A TypedDict from typing_extensions, which typing.is_typeddict rejects."""

    x: int
    name: str


class _TypingBox(typing.TypedDict, Generic[_T]):
    """A generic TypedDict from the typing module."""

    value: _T


class _ExtensionsBox(typing_extensions.TypedDict, Generic[_T]):
    """A generic TypedDict from typing_extensions."""

    value: _T


@pytest.mark.parametrize("point_type", [_TypingPoint, _ExtensionsPoint])
def test_typed_dict_key_access(point_type: type) -> None:
    """Keys of a TypedDict var have the field types, whichever module defines it.

    Args:
        point_type: The TypedDict class typing the var.
    """
    point = Var(_js_expr="point", _var_type=point_type).guess_type()
    assert isinstance(point, ObjectVar)
    assert point["x"]._var_type is int
    assert point["name"]._var_type is str
    with pytest.raises(VarAttributeError) as error:
        _ = point["missing"]
    assert str(error.value) == (
        f"The State var `point` of type {point_type} has no attribute 'missing' "
        "or may have been annotated wrongly."
    )


@pytest.mark.parametrize(
    ("var_type", "value_type"),
    [
        (_TypingPoint, int | str),
        (_ExtensionsPoint, int | str),
        (_TypingBox[int], int),
        (_ExtensionsBox[int], int),
    ],
)
def test_typed_dict_value_type(var_type: typing.Any, value_type: typing.Any) -> None:
    """The values of a TypedDict var have its field types, type arguments applied.

    Args:
        var_type: The TypedDict, or specialization of a generic one, typing the var.
        value_type: The expected type of the values.
    """
    var = Var(_js_expr="var", _var_type=var_type).guess_type()
    assert isinstance(var, ObjectVar)
    assert var._value_type() == value_type
    assert var.values()._var_type == list[value_type]
