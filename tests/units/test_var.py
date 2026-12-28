import decimal
import json
import math
import operator as op
import re
import shutil
import subprocess
import typing
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Any, cast

import pytest
from pandas import DataFrame
from pytest_mock import MockerFixture
from reflex_base.constants.base import (
    REFLEX_VAR_CLOSING_TAG,
    REFLEX_VAR_OPENING_TAG,
    Dirs,
)
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.utils.exceptions import (
    PrimitiveUnserializableToJSONError,
    ReflexError,
    UntypedComputedVarError,
    VarTypeError,
)
from reflex_base.utils.imports import ImportVar
from reflex_base.utils.types import get_default_value_for_type
from reflex_base.vars import VarData
from reflex_base.vars.base import (
    ComputedVar,
    LiteralVar,
    Var,
    _decode_var_immutable,
    computed_var,
    insert_app_wraps,
    var_operation,
    var_operation_return,
)
from reflex_base.vars.datetime import DateTimeVar
from reflex_base.vars.function import (
    ArgsFunctionOperation,
    DestructuredArg,
    FunctionStringVar,
)
from reflex_base.vars.number import LiteralBooleanVar, LiteralNumberVar, NumberVar
from reflex_base.vars.object import LiteralObjectVar, ObjectVar
from reflex_base.vars.sequence import (
    ArrayVar,
    ConcatVarOperation,
    LiteralArrayVar,
    LiteralStringVar,
    StringVar,
)

import reflex as rx
from reflex.environment import PerformanceMode
from reflex.experimental import hybrid_property
from reflex.state import BaseState, code_uses_state_contexts

pytest.importorskip("pydantic")


from pydantic import BaseModel as Base

test_vars = [
    Var(_js_expr="prop1", _var_type=int),
    Var(_js_expr="key", _var_type=str),
    Var(_js_expr="value", _var_type=str)._var_set_state("state"),
    Var(_js_expr="local", _var_type=str)._var_set_state("state"),
    Var(_js_expr="local2", _var_type=str),
]


class ATestState(BaseState):
    """Test state."""

    value: str
    dict_val: dict[str, list] = {}


@pytest.fixture
def TestObj():
    class TestObj(Base):
        foo: int
        bar: str

    return TestObj


@pytest.fixture
def ParentState(TestObj):
    class ParentState(BaseState):
        foo: int
        bar: int

        @computed_var
        def var_without_annotation(self):
            return TestObj

    return ParentState


@pytest.fixture
def ChildState(ParentState, TestObj):
    class ChildState(ParentState):
        @computed_var
        def var_without_annotation(self):
            """This shadows ParentState.var_without_annotation.

            Returns:
                TestObj: Test object.
            """
            return TestObj

    return ChildState


@pytest.fixture
def GrandChildState(ChildState, TestObj):
    class GrandChildState(ChildState):
        @computed_var
        def var_without_annotation(self):
            """This shadows ChildState.var_without_annotation.

            Returns:
                TestObj: Test object.
            """
            return TestObj

    return GrandChildState


@pytest.fixture
def StateWithAnyVar(TestObj):
    class StateWithAnyVar(BaseState):
        @computed_var
        def var_without_annotation(self) -> typing.Any:
            return TestObj

    return StateWithAnyVar


@pytest.fixture
def StateWithCorrectVarAnnotation():
    class StateWithCorrectVarAnnotation(BaseState):
        @computed_var
        def var_with_annotation(self) -> str:
            return "Correct annotation"

    return StateWithCorrectVarAnnotation


@pytest.fixture
def StateWithWrongVarAnnotation(TestObj):
    class StateWithWrongVarAnnotation(BaseState):
        @computed_var
        def var_with_annotation(self) -> str:
            return TestObj

    return StateWithWrongVarAnnotation


@pytest.fixture
def StateWithInitialComputedVar():
    class StateWithInitialComputedVar(BaseState):
        @computed_var(initial_value="Initial value")
        def var_with_initial_value(self) -> str:
            return "Runtime value"

    return StateWithInitialComputedVar


@pytest.fixture
def ChildWithInitialComputedVar(StateWithInitialComputedVar):
    class ChildWithInitialComputedVar(StateWithInitialComputedVar):
        @computed_var(initial_value="Initial value")
        def var_with_initial_value_child(self) -> str:
            return "Runtime value"

    return ChildWithInitialComputedVar


@pytest.fixture
def StateWithRuntimeOnlyVar():
    class StateWithRuntimeOnlyVar(BaseState):
        @computed_var(initial_value=None)
        def var_raises_at_runtime(self) -> str:
            msg = "So nicht, mein Freund"
            raise ValueError(msg)

    return StateWithRuntimeOnlyVar


@pytest.fixture
def ChildWithRuntimeOnlyVar(StateWithRuntimeOnlyVar):
    class ChildWithRuntimeOnlyVar(StateWithRuntimeOnlyVar):
        @computed_var(initial_value="Initial value")
        def var_raises_at_runtime_child(self) -> str:
            msg = "So nicht, mein Freund"
            raise ValueError(msg)

    return ChildWithRuntimeOnlyVar


@pytest.mark.parametrize(
    ("prop", "expected"),
    zip(
        test_vars,
        [
            "prop1",
            "key",
            "state.value",
            "state.local",
            "local2",
        ],
        strict=True,
    ),
)
def test_full_name(prop, expected):
    """Test that the full name of a var is correct.

    Args:
        prop: The var to test.
        expected: The expected full name.
    """
    assert str(prop) == expected


@pytest.mark.parametrize(
    ("prop", "expected"),
    zip(
        test_vars,
        ["prop1", "key", "state.value", "state.local", "local2"],
        strict=True,
    ),
)
def test_str(prop, expected):
    """Test that the string representation of a var is correct.

    Args:
        prop: The var to test.
        expected: The expected string representation.
    """
    assert str(prop) == expected


@pytest.mark.parametrize(
    ("prop", "expected"),
    [
        (Var(_js_expr="p", _var_type=int), 0),
        (Var(_js_expr="p", _var_type=float), 0.0),
        (Var(_js_expr="p", _var_type=str), ""),
        (Var(_js_expr="p", _var_type=bool), False),
        (Var(_js_expr="p", _var_type=list), []),
        (Var(_js_expr="p", _var_type=dict), {}),
        (Var(_js_expr="p", _var_type=tuple), ()),
        (Var(_js_expr="p", _var_type=set), set()),
    ],
)
def test_default_value(prop: Var, expected):
    """Test that the default value of a var is correct.

    Args:
        prop: The var to test.
        expected: The expected default value.
    """
    assert get_default_value_for_type(prop._var_type) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, Var(_js_expr="null", _var_type=None)),
        (1, Var(_js_expr="1", _var_type=int)),
        ("key", Var(_js_expr='"key"', _var_type=str)),
        (3.15, Var(_js_expr="3.15", _var_type=float)),
        ([1, 2, 3], Var(_js_expr="[1, 2, 3]", _var_type=Sequence[int])),
        (
            {"a": 1, "b": 2},
            Var(_js_expr='({ ["a"] : 1, ["b"] : 2 })', _var_type=Mapping[str, int]),
        ),
    ],
)
def test_create(value, expected):
    """Test the var create function.

    Args:
        value: The value to create a var from.
        expected: The expected name of the setter function.
    """
    prop = LiteralVar.create(value)
    assert prop.equals(expected)


def test_create_type_error():
    """Test the var create function when inputs type error."""

    class ErrorType:
        pass

    value = ErrorType()

    with pytest.raises(TypeError):
        LiteralVar.create(value)


def v(value) -> Var:
    return LiteralVar.create(value)


def test_basic_operations(TestObj):
    """Test the var operations.

    Args:
        TestObj: The test object.
    """
    assert str(v(1) == v(2)) == "(1?.valueOf?.() === 2?.valueOf?.())"
    assert str(v(1) != v(2)) == "(1?.valueOf?.() !== 2?.valueOf?.())"
    assert str(LiteralNumberVar.create(1) < 2) == "(1 < 2)"
    assert str(LiteralNumberVar.create(1) <= 2) == "(1 <= 2)"
    assert str(LiteralNumberVar.create(1) > 2) == "(1 > 2)"
    assert str(LiteralNumberVar.create(1) >= 2) == "(1 >= 2)"
    assert str(LiteralNumberVar.create(1) + 2) == "(1 + 2)"
    assert str(LiteralNumberVar.create(1) - 2) == "(1 - 2)"
    assert str(LiteralNumberVar.create(1) * 2) == "(1 * 2)"
    assert str(LiteralNumberVar.create(1) / 2) == "(1 / 2)"
    assert str(LiteralNumberVar.create(1) // 2) == "Math.floor(1 / 2)"
    assert str(LiteralNumberVar.create(1) % 2) == "pyMod(1, 2)"
    assert str(LiteralNumberVar.create(1) ** 2) == "(1 ** 2)"
    assert str(LiteralNumberVar.create(1) & v(2)) == "pyAnd(1, () => (2))"
    assert str(LiteralNumberVar.create(1) | v(2)) == "pyOr(1, () => (2))"
    assert str(LiteralArrayVar.create([1, 2, 3])[0]) == "[1, 2, 3]?.at?.(0)"
    assert (
        str(LiteralObjectVar.create({"a": 1, "b": 2})["a"])
        == '({ ["a"] : 1, ["b"] : 2 })?.["a"]'
    )
    assert str(v("foo") == v("bar")) == '("foo"?.valueOf?.() === "bar"?.valueOf?.())'
    assert (
        str(Var(_js_expr="foo") == Var(_js_expr="bar"))
        == "(foo?.valueOf?.() === bar?.valueOf?.())"
    )
    assert (
        str(LiteralVar.create("foo") == LiteralVar.create("bar"))
        == '("foo"?.valueOf?.() === "bar"?.valueOf?.())'
    )
    print(Var(_js_expr="foo").to(ObjectVar, TestObj)._var_set_state("state"))
    assert (
        str(
            Var(_js_expr="foo").to(ObjectVar, TestObj)._var_set_state("state").bar
            == LiteralVar.create("bar")
        )
        == '(state.foo?.["bar"]?.valueOf?.() === "bar"?.valueOf?.())'
    )
    assert (
        str(Var(_js_expr="foo").to(ObjectVar, TestObj)._var_set_state("state").bar)
        == 'state.foo?.["bar"]'
    )
    assert str(abs(LiteralNumberVar.create(1))) == "Math.abs(1)"
    assert str(LiteralArrayVar.create([1, 2, 3]).length()) == "[1, 2, 3].length"
    assert (
        str(LiteralArrayVar.create([1, 2]) + LiteralArrayVar.create([3, 4]))
        == "[...[1, 2], ...[3, 4]]"
    )

    # Tests for reverse operation
    assert (
        str(LiteralArrayVar.create([1, 2, 3]).reverse())
        == "[1, 2, 3].slice().reverse()"
    )
    assert (
        str(LiteralArrayVar.create(["1", "2", "3"]).reverse())
        == '["1", "2", "3"].slice().reverse()'
    )
    assert (
        str(Var(_js_expr="foo")._var_set_state("state").to(list).reverse())
        == "state.foo.slice().reverse()"
    )
    assert str(Var(_js_expr="foo").to(list).reverse()) == "foo.slice().reverse()"
    assert str(Var(_js_expr="foo", _var_type=str).js_type()) == "(typeof(foo))"


@pytest.mark.parametrize(
    ("operation", "operator"),
    [
        (op.eq, "==="),
        (op.ne, "!=="),
        (op.lt, "<"),
        (op.le, "<="),
        (op.gt, ">"),
        (op.ge, ">="),
    ],
)
def test_datetime_comparison_uses_timestamps(operation, operator):
    lhs = v(datetime(2024, 1, 1, 1, tzinfo=timezone(timedelta(hours=1))))
    rhs = datetime(2024, 1, 1, tzinfo=UTC)

    assert str(operation(lhs, rhs)) == (
        f'(compareDatetime("2024-01-01 01:00:00+01:00", '
        f'"2024-01-01 00:00:00+00:00") {operator} 0)'
    )


def test_datetime_comparison_preserves_microseconds():
    lhs = cast(
        DateTimeVar,
        v(datetime(2024, 1, 1, microsecond=1, tzinfo=UTC)),
    )
    rhs = datetime(2024, 1, 1, microsecond=999, tzinfo=UTC)

    assert str(lhs < rhs) == (
        '(compareDatetime("2024-01-01 00:00:00.000001+00:00", '
        '"2024-01-01 00:00:00.000999+00:00") < 0)'
    )


def test_date_comparison_uses_compare_datetime():
    lhs = cast(DateTimeVar, v(date(2024, 1, 1)))
    rhs = date(2024, 1, 2)

    assert str(lhs < rhs) == '(compareDatetime("2024-01-01", "2024-01-02") < 0)'
    assert str(lhs == rhs) == '(compareDatetime("2024-01-01", "2024-01-02") === 0)'


def test_datetime_equality_with_other_type_uses_default_comparison():
    value = v(datetime(2024, 1, 1))
    expected_equality = (
        '("2024-01-01 00:00:00"?.valueOf?.() === "2024-01-01 00:00:00"?.valueOf?.())'
    )

    assert str(value == "2024-01-01 00:00:00") == expected_equality
    assert str(value != "2024-01-01 00:00:00") == f"!({expected_equality})"


@pytest.mark.parametrize(
    ("var", "expected"),
    [
        (v([1, 2, 3]), "[1, 2, 3]"),
        (v(["1", "2", "3"]), '["1", "2", "3"]'),
        (
            Var(_js_expr="foo")._var_set_state("state").to(list),
            "state.foo",
        ),
        (Var(_js_expr="foo").to(list), "foo"),
        (v((1, 2, 3)), "[1, 2, 3]"),
        (v(("1", "2", "3")), '["1", "2", "3"]'),
        (
            Var(_js_expr="foo")._var_set_state("state").to(tuple),
            "state.foo",
        ),
        (Var(_js_expr="foo").to(tuple), "foo"),
    ],
)
def test_list_tuple_contains(var, expected):
    assert str(var.contains(1)) == f"{expected}.includes(1)"
    assert str(var.contains("1")) == f'{expected}.includes("1")'
    assert str(var.contains(v(1))) == f"{expected}.includes(1)"
    assert str(var.contains(v("1"))) == f'{expected}.includes("1")'
    other_state_var = Var(_js_expr="other", _var_type=str)._var_set_state("state")
    other_var = Var(_js_expr="other", _var_type=str)
    assert str(var.contains(other_state_var)) == f"{expected}.includes(state.other)"
    assert str(var.contains(other_var)) == f"{expected}.includes(other)"


class Foo(Base):
    """Foo class."""

    bar: int
    baz: str


class Bar(Base):
    """Bar class."""

    bar: str
    baz: str
    foo: int


@pytest.mark.parametrize(
    ("var", "var_type"),
    [
        (Var(_js_expr="").to(Foo | Bar), Foo | Bar),
        (Var(_js_expr="").to(Foo | Bar).bar, int | str),
        (Var(_js_expr="").to(Foo | Bar).baz, str),
        (
            Var(_js_expr="").to(Foo | Bar).foo,
            int | None,
        ),
    ],
)
def test_var_types(var, var_type):
    assert var._var_type == var_type


@pytest.mark.parametrize(
    ("var", "expected"),
    [
        (v("123"), json.dumps("123")),
        (Var(_js_expr="foo")._var_set_state("state").to(str), "state.foo"),
        (Var(_js_expr="foo").to(str), "foo"),
    ],
)
def test_str_contains(var, expected):
    assert str(var.contains("1")) == f'{expected}.includes("1")'
    assert str(var.contains(v("1"))) == f'{expected}.includes("1")'
    other_state_var = Var(_js_expr="other")._var_set_state("state").to(str)
    other_var = Var(_js_expr="other").to(str)
    assert str(var.contains(other_state_var)) == f"{expected}.includes(state.other)"
    assert str(var.contains(other_var)) == f"{expected}.includes(other)"
    assert (
        str(var.contains("1", "hello"))
        == f'{expected}.some(obj => obj["hello"] === "1")'
    )


@pytest.mark.parametrize(
    ("var", "expected"),
    [
        (v({"a": 1, "b": 2}), '({ ["a"] : 1, ["b"] : 2 })'),
        (Var(_js_expr="foo")._var_set_state("state").to(dict), "state.foo"),
        (Var(_js_expr="foo").to(dict), "foo"),
    ],
)
def test_dict_contains(var, expected):
    assert str(var.contains(1)) == f"{expected}.hasOwnProperty(1)"
    assert str(var.contains("1")) == f'{expected}.hasOwnProperty("1")'
    assert str(var.contains(v(1))) == f"{expected}.hasOwnProperty(1)"
    assert str(var.contains(v("1"))) == f'{expected}.hasOwnProperty("1")'
    other_state_var = Var(_js_expr="other")._var_set_state("state").to(str)
    other_var = Var(_js_expr="other").to(str)
    assert (
        str(var.contains(other_state_var)) == f"{expected}.hasOwnProperty(state.other)"
    )
    assert str(var.contains(other_var)) == f"{expected}.hasOwnProperty(other)"


def test_var_replace_var_data():
    original_var_data = VarData(imports={"react": [ImportVar(tag="useRef")]})
    replacement_var_data = VarData(hooks={"const value = 1": None})
    var = Var(_js_expr="value", _var_data=original_var_data)

    replaced = var._replace(_var_data=replacement_var_data)

    assert replaced._var_data == replacement_var_data


@pytest.mark.parametrize(
    "var",
    [
        Var(_js_expr="list", _var_type=list[int]).guess_type(),
        Var(_js_expr="tuple", _var_type=tuple[int, int]).guess_type(),
    ],
)
def test_var_indexing_lists(var):
    """Test that we can index into list or tuple vars.

    Args:
        var : The list or tuple base var.
    """
    # Test basic indexing.
    assert str(var[0]) == f"{var._js_expr}?.at?.(0)"
    assert str(var[1]) == f"{var._js_expr}?.at?.(1)"

    # Test negative indexing.
    assert str(var[-1]) == f"{var._js_expr}?.at?.(-1)"


@pytest.mark.parametrize(
    ("var", "type_"),
    [
        (Var(_js_expr="list", _var_type=list[int]).guess_type(), [int, int]),
        (
            Var(_js_expr="tuple", _var_type=tuple[int, str]).guess_type(),
            [int, str],
        ),
        (Var.create((1, 2)), [int, int]),
    ],
)
def test_var_indexing_types(var, type_):
    """Test that indexing returns valid types.

    Args:
        var   : The list, tuple base var.
        type_ : The type on indexed object.

    """
    assert var[0]._var_type == type_[0]
    assert var[1]._var_type == type_[1]


def test_var_indexing_str():
    """Test that we can index into str vars."""
    str_var = Var(_js_expr="str").to(str)

    # Test that indexing gives a type of Var[str].
    assert isinstance(str_var[0], Var)
    assert str_var[0]._var_type is str

    # Test basic indexing.
    assert str(str_var[0]) == "pyStrAt(str, 0)"
    assert str(str_var[1]) == "pyStrAt(str, 1)"

    # Test negative indexing.
    assert str(str_var[-1]) == "pyStrAt(str, -1)"


@pytest.mark.parametrize(
    "var",
    [
        (Var(_js_expr="foo", _var_type=int).guess_type()),
        (Var(_js_expr="bar", _var_type=float).guess_type()),
    ],
)
def test_var_replace_with_invalid_kwargs(var):
    with pytest.raises(TypeError) as excinfo:
        var._replace(_this_should_fail=True)
    assert "unexpected keyword argument" in str(excinfo.value)


def test_computed_var_replace_with_invalid_kwargs():
    @computed_var(initial_value=1)
    def test_var(state) -> int:
        return 1

    with pytest.raises(TypeError) as excinfo:
        test_var._replace(_random_kwarg=True)
    assert "Unexpected keyword argument" in str(excinfo.value)


@pytest.mark.parametrize(
    ("var", "index"),
    [
        (Var(_js_expr="lst", _var_type=list[int]).guess_type(), [1, 2]),
        (
            Var(_js_expr="lst", _var_type=list[int]).guess_type(),
            {"name": "dict"},
        ),
        (Var(_js_expr="lst", _var_type=list[int]).guess_type(), {"set"}),
        (
            Var(_js_expr="lst", _var_type=list[int]).guess_type(),
            (
                1,
                2,
            ),
        ),
        (Var(_js_expr="lst", _var_type=list[int]).guess_type(), 1.5),
        (Var(_js_expr="lst", _var_type=list[int]).guess_type(), "str"),
        (
            Var(_js_expr="lst", _var_type=list[int]).guess_type(),
            Var(_js_expr="string_var", _var_type=str).guess_type(),
        ),
        (
            Var(_js_expr="lst", _var_type=list[int]).guess_type(),
            Var(_js_expr="float_var", _var_type=float).guess_type(),
        ),
        (
            Var(_js_expr="lst", _var_type=list[int]).guess_type(),
            Var(_js_expr="list_var", _var_type=list[int]).guess_type(),
        ),
        (
            Var(_js_expr="lst", _var_type=list[int]).guess_type(),
            Var(_js_expr="set_var", _var_type=set[str]).guess_type(),
        ),
        (
            Var(_js_expr="lst", _var_type=list[int]).guess_type(),
            Var(_js_expr="dict_var", _var_type=dict[str, str]).guess_type(),
        ),
        (Var(_js_expr="str", _var_type=str).guess_type(), [1, 2]),
        (Var(_js_expr="lst", _var_type=str).guess_type(), {"name": "dict"}),
        (Var(_js_expr="lst", _var_type=str).guess_type(), {"set"}),
        (
            Var(_js_expr="lst", _var_type=str).guess_type(),
            Var(_js_expr="string_var", _var_type=str).guess_type(),
        ),
        (
            Var(_js_expr="lst", _var_type=str).guess_type(),
            Var(_js_expr="float_var", _var_type=float).guess_type(),
        ),
        (Var(_js_expr="str", _var_type=tuple[str]).guess_type(), [1, 2]),
        (
            Var(_js_expr="lst", _var_type=tuple[str]).guess_type(),
            {"name": "dict"},
        ),
        (Var(_js_expr="lst", _var_type=tuple[str]).guess_type(), {"set"}),
        (
            Var(_js_expr="lst", _var_type=tuple[str]).guess_type(),
            Var(_js_expr="string_var", _var_type=str).guess_type(),
        ),
        (
            Var(_js_expr="lst", _var_type=tuple[str]).guess_type(),
            Var(_js_expr="float_var", _var_type=float).guess_type(),
        ),
    ],
)
def test_var_unsupported_indexing_lists(var, index):
    """Test unsupported indexing throws a type error.

    Args:
        var: The base var.
        index: The base var index.
    """
    with pytest.raises(TypeError):
        var[index]


@pytest.mark.parametrize(
    "var",
    [
        Var(_js_expr="lst", _var_type=list[int]).guess_type(),
        Var(_js_expr="tuple", _var_type=tuple[int, int]).guess_type(),
    ],
)
def test_var_list_slicing(var):
    """Test that we can slice into str, list or tuple vars.

    Args:
        var : The str, list or tuple base var.
    """
    assert str(var[:1]) == f"{var._js_expr}.slice(undefined, 1)"
    assert str(var[1:]) == f"{var._js_expr}.slice(1, undefined)"
    assert str(var[:]) == f"{var._js_expr}.slice(undefined, undefined)"


def test_str_var_slicing():
    """Test that we can slice into str vars."""
    str_var = Var(_js_expr="str").to(str)

    # Test that slicing gives a type of Var[str].
    assert isinstance(str_var[:1], Var)
    assert str_var[:1]._var_type is str

    # Test basic slicing.
    assert str(str_var[:1]) == "pyStrSlice(str, null, 1)"
    assert str(str_var[1:]) == "pyStrSlice(str, 1, null)"
    assert str(str_var[:]) == "pyStrSlice(str, null, null)"
    assert str(str_var[1:2]) == "pyStrSlice(str, 1, 2)"

    # Test negative slicing.
    assert str(str_var[:-1]) == "pyStrSlice(str, null, -1)"
    assert str(str_var[-1:]) == "pyStrSlice(str, -1, null)"
    assert str(str_var[:-2]) == "pyStrSlice(str, null, -2)"
    assert str(str_var[-2:]) == "pyStrSlice(str, -2, null)"
    assert (
        str(str_var[::-1])
        == 'pyStrChars(str).slice(undefined, undefined).reverse().join("")'
    )
    assert str(str_var[1:3:1]) == 'pyStrChars(str).slice(1, 3).join("")'
    assert str(str_var[1]) == "pyStrAt(str, 1)"


@pytest.mark.parametrize(
    ("var", "tag"),
    [
        (Var(_js_expr="str").to(str).length(), "pyStrLength"),
        (Var(_js_expr="str").to(str)[0], "pyStrAt"),
        (Var(_js_expr="str").to(str)[1:], "pyStrSlice"),
        (Var(_js_expr="str").to(str)[::-1], "pyStrChars"),
        (Var(_js_expr="str").to(str).reversed(), "pyStrChars"),
    ],
)
def test_str_var_codepoint_imports(var: Var, tag: str):
    """Test that code-point string operations import their state.js helper.

    Args:
        var: The string operation var.
        tag: The helper the operation calls.
    """
    var_data = var._get_all_var_data()
    assert var_data is not None
    assert ImportVar(tag=tag) in dict(var_data.imports)[f"$/{Dirs.STATE_PATH}"]


def test_dict_indexing():
    """Test that we can index into dict vars."""
    dct = Var(_js_expr="dct").to(ObjectVar, dict[str, str])

    # Check correct indexing.
    assert str(dct["a"]) == 'dct?.["a"]'
    assert str(dct["asdf"]) == 'dct?.["asdf"]'


@pytest.mark.parametrize(
    ("var", "index"),
    [
        (
            Var(_js_expr="dict", _var_type=dict[str, str]).guess_type(),
            [1, 2],
        ),
        (
            Var(_js_expr="dict", _var_type=dict[str, str]).guess_type(),
            {"name": "dict"},
        ),
        (
            Var(_js_expr="dict", _var_type=dict[str, str]).guess_type(),
            {"set"},
        ),
        (
            Var(_js_expr="dict", _var_type=dict[str, str]).guess_type(),
            (
                1,
                2,
            ),
        ),
        (
            Var(_js_expr="lst", _var_type=dict[str, str]).guess_type(),
            Var(_js_expr="list_var", _var_type=list[int]).guess_type(),
        ),
        (
            Var(_js_expr="lst", _var_type=dict[str, str]).guess_type(),
            Var(_js_expr="set_var", _var_type=set[str]).guess_type(),
        ),
        (
            Var(_js_expr="lst", _var_type=dict[str, str]).guess_type(),
            Var(_js_expr="dict_var", _var_type=dict[str, str]).guess_type(),
        ),
        (
            Var(_js_expr="df", _var_type=DataFrame).guess_type(),
            [1, 2],
        ),
        (
            Var(_js_expr="df", _var_type=DataFrame).guess_type(),
            {"name": "dict"},
        ),
        (
            Var(_js_expr="df", _var_type=DataFrame).guess_type(),
            {"set"},
        ),
        (
            Var(_js_expr="df", _var_type=DataFrame).guess_type(),
            (
                1,
                2,
            ),
        ),
        (
            Var(_js_expr="df", _var_type=DataFrame).guess_type(),
            Var(_js_expr="list_var", _var_type=list[int]).guess_type(),
        ),
        (
            Var(_js_expr="df", _var_type=DataFrame).guess_type(),
            Var(_js_expr="set_var", _var_type=set[str]).guess_type(),
        ),
        (
            Var(_js_expr="df", _var_type=DataFrame).guess_type(),
            Var(_js_expr="dict_var", _var_type=dict[str, str]).guess_type(),
        ),
    ],
)
def test_var_unsupported_indexing_dicts(var, index):
    """Test unsupported indexing throws a type error.

    Args:
        var: The base var.
        index: The base var index.
    """
    with pytest.raises(TypeError):
        var[index]


@pytest.mark.parametrize(
    "fixture",
    [
        "ParentState",
        "StateWithAnyVar",
    ],
)
def test_computed_var_without_annotation_error(request, fixture):
    """Test that a type error is thrown when an attribute of a computed var is
    accessed without annotating the computed var.

    Args:
        request: Fixture Request.
        fixture: The state fixture.
    """
    with pytest.raises(TypeError) as err:
        state = request.getfixturevalue(fixture)
        state.var_without_annotation.foo
    assert (
        err.value.args[0]
        == "Computed var 'var_without_annotation' must have a type annotation."
    )


@pytest.mark.parametrize(
    "fixture",
    [
        "ChildState",
        "GrandChildState",
    ],
)
def test_shadow_computed_var_error(request: pytest.FixtureRequest, fixture: str):
    """Test that a name error is thrown when an attribute of a computed var is
    shadowed by another attribute.

    Args:
        request: Fixture Request.
        fixture: The state fixture.
    """
    with pytest.raises(UntypedComputedVarError):
        state = request.getfixturevalue(fixture)
        state.var_without_annotation.foo


@pytest.mark.parametrize(
    "fixture",
    [
        "StateWithCorrectVarAnnotation",
        "StateWithWrongVarAnnotation",
    ],
)
def test_computed_var_with_annotation_error(request, fixture):
    """Test that an Attribute error is thrown when a non-existent attribute of an annotated computed var is
    accessed or when the wrong annotation is provided to a computed var.

    Args:
        request: Fixture Request.
        fixture: The state fixture.
    """
    with pytest.raises(AttributeError) as err:
        state = request.getfixturevalue(fixture)
        state.var_with_annotation.foo
    assert err.value.args[0].endswith(
        "of type <class 'str'> has no attribute 'foo' or may have been annotated wrongly."
    )


@pytest.mark.parametrize(
    (
        "fixture",
        "var_name",
        "expected_initial",
        "expected_runtime",
        "raises_at_runtime",
    ),
    [
        (
            "StateWithInitialComputedVar",
            "var_with_initial_value" + FIELD_MARKER,
            "Initial value",
            "Runtime value",
            False,
        ),
        (
            "ChildWithInitialComputedVar",
            "var_with_initial_value_child" + FIELD_MARKER,
            "Initial value",
            "Runtime value",
            False,
        ),
        (
            "StateWithRuntimeOnlyVar",
            "var_raises_at_runtime" + FIELD_MARKER,
            None,
            None,
            True,
        ),
        (
            "ChildWithRuntimeOnlyVar",
            "var_raises_at_runtime_child" + FIELD_MARKER,
            "Initial value",
            None,
            True,
        ),
    ],
)
def test_state_with_initial_computed_var(
    request, fixture, var_name, expected_initial, expected_runtime, raises_at_runtime
):
    """Test that the initial and runtime values of a computed var are correct.

    Args:
        request: Fixture Request.
        fixture: The state fixture.
        var_name: The name of the computed var.
        expected_initial: The expected initial value of the computed var.
        expected_runtime: The expected runtime value of the computed var.
        raises_at_runtime: Whether the computed var is runtime only.
    """
    state = request.getfixturevalue(fixture)()
    state_name = state.get_full_name()
    initial_dict = state.dict(initial=True)[state_name]
    assert initial_dict[var_name] == expected_initial

    if raises_at_runtime:
        with pytest.raises(ValueError):
            state.dict()[state_name][var_name]
    else:
        runtime_dict = state.dict()[state_name]
        assert runtime_dict[var_name] == expected_runtime


def test_literal_var():
    complicated_var = LiteralVar.create([
        {"a": 1, "b": 2, "c": {"d": 3, "e": 4}},
        [1, 2, 3, 4],
        9,
        "string",
        True,
        False,
        None,
        {1, 2, 3},
    ])
    assert (
        str(complicated_var)
        == '[({ ["a"] : 1, ["b"] : 2, ["c"] : ({ ["d"] : 3, ["e"] : 4 }) }), [1, 2, 3, 4], 9, "string", true, false, null, [1, 2, 3]]'
    )


def test_function_var():
    addition_func = FunctionStringVar.create("((a, b) => a + b)")
    assert str(addition_func.call(1, 2)) == "(((a, b) => a + b)(1, 2))"

    manual_addition_func = ArgsFunctionOperation.create(
        ("a", "b"),
        {
            "args": [Var(_js_expr="a"), Var(_js_expr="b")],
            "result": Var(_js_expr="a + b"),
        },
    )
    assert (
        str(manual_addition_func.call(1, 2))
        == '(((a, b) => ({ ["args"] : [a, b], ["result"] : a + b }))(1, 2))'
    )

    increment_func = addition_func.partial(1)
    assert (
        str(increment_func.call(2))
        == "(((...args) => (((a, b) => a + b)(1, ...args)))(2))"
    )

    create_hello_statement = ArgsFunctionOperation.create(
        ("name",), f"Hello, {Var(_js_expr='name')}!"
    )
    first_name = LiteralStringVar.create("Steven")
    last_name = LiteralStringVar.create("Universe")
    assert (
        str(create_hello_statement.call(f"{first_name} {last_name}"))
        == '(((name) => ("Hello, "+name+"!"))("Steven Universe"))'
    )

    # Test with destructured arguments
    destructured_func = ArgsFunctionOperation.create(
        (DestructuredArg(fields=("a", "b")),),
        Var(_js_expr="a + b"),
    )
    assert (
        str(destructured_func.call({"a": 1, "b": 2}))
        == '((({a, b}) => a + b)(({ ["a"] : 1, ["b"] : 2 })))'
    )

    # Test with explicit return
    explicit_return_func = ArgsFunctionOperation.create(
        ("a", "b"), Var(_js_expr="return a + b"), explicit_return=True
    )
    assert str(explicit_return_func.call(1, 2)) == "(((a, b) => {return a + b})(1, 2))"

    # Test rest argument alone (no positional args) does not emit a leading comma.
    rest_only_func = ArgsFunctionOperation.create(
        (), Var(_js_expr="args.length"), rest="args"
    )
    assert str(rest_only_func) == "((...args) => args.length)"

    # Test rest argument combined with positional args.
    rest_with_args_func = ArgsFunctionOperation.create(
        ("a",), Var(_js_expr="[a, ...args]"), rest="args"
    )
    assert str(rest_with_args_func) == "((a, ...args) => [a, ...args])"

    unwrapped_arrow_func = FunctionStringVar.create(
        "(...args) => { const f = x => x + 1; return f(args); }"
    )
    assert (
        str(unwrapped_arrow_func.call(1))
        == "(((...args) => { const f = x => x + 1; return f(args); })(1))"
    )

    nested_arrow_expr = FunctionStringVar.create("factory(() => 1)")
    assert str(nested_arrow_expr.call()) == "(factory(() => 1)())"

    string_arrow_expr = FunctionStringVar.create('factory("=>")')
    assert str(string_arrow_expr.call()) == '(factory("=>")())'


def test_var_operation():
    @var_operation
    def add(a: NumberVar | int, b: NumberVar | int):
        return var_operation_return(js_expression=f"({a} + {b})", var_type=int)

    assert str(add(1, 2)) == "(1 + 2)"
    assert str(add(a=4, b=-9)) == "(4 + -9)"

    five = LiteralNumberVar.create(5)
    seven = add(2, five)

    assert isinstance(seven, NumberVar)


def test_deep_equals_operation():
    left = LiteralObjectVar.create({"a": 1, "nested": {"values": [1, 2]}})
    right = LiteralObjectVar.create({"nested": {"values": [1, 2]}, "a": 1})

    result = left.deep_equals(right)

    assert isinstance(result, rx.vars.BooleanVar)
    assert str(result) == (
        'isEqual(({ ["a"] : 1, ["nested"] : ({ ["values"] : [1, 2] }) }), '
        '({ ["nested"] : ({ ["values"] : [1, 2] }), ["a"] : 1 }))'
    )
    var_data = result._get_all_var_data()
    assert var_data is not None
    assert any(
        import_var.tag == "isEqual" and import_var.is_default
        for import_var in dict(var_data.imports).get("lodash.isequal@4.5.0", ())
    )


def test_deep_equals_accepts_python_values_and_preserves_var_data():
    state_value = Var(
        _js_expr="state.value",
        _var_type=dict[str, object],
        _var_data=VarData(state="state", field_name="value"),
    )

    result = state_value.deep_equals({"items": [1, None, True]})

    assert isinstance(result, rx.vars.BooleanVar)
    assert str(result) == ('isEqual(state.value, ({ ["items"] : [1, null, true] }))')
    var_data = result._get_all_var_data()
    assert var_data is not None
    assert var_data.state == "state"


def test_string_operations():
    basic_string = LiteralStringVar.create("Hello, World!")

    assert str(basic_string.length()) == 'pyStrLength("Hello, World!")'
    assert str(basic_string.lower()) == '"Hello, World!".toLowerCase()'
    assert str(basic_string.lstrip()) == 'pyLstrip("Hello, World!", null)'
    assert str(basic_string.upper()) == '"Hello, World!".toUpperCase()'
    assert str(basic_string.strip()) == 'pyStrip("Hello, World!", null)'
    assert str(basic_string.rstrip()) == 'pyRstrip("Hello, World!", null)'
    assert str(basic_string.lstrip("!H")) == 'pyLstrip("Hello, World!", "!H")'
    assert str(basic_string.strip("!H")) == 'pyStrip("Hello, World!", "!H")'
    assert str(basic_string.rstrip("!H")) == 'pyRstrip("Hello, World!", "!H")'
    chars_var = Var(_js_expr="state.chars").to(str)
    assert str(basic_string.strip(chars_var)) == 'pyStrip("Hello, World!", state.chars)'
    assert str(basic_string.contains("World")) == '"Hello, World!".includes("World")'
    assert (
        str(basic_string.reversed())
        == 'pyStrChars("Hello, World!").slice().reverse().join("")'
    )
    assert str(basic_string * 2) == '"Hello, World!".repeat(Math.max(0, 2))'
    assert str(2 * basic_string) == '"Hello, World!".repeat(Math.max(0, 2))'
    assert str(basic_string * -1) == '"Hello, World!".repeat(Math.max(0, -1))'
    float_count = LiteralNumberVar.create(2.5)
    with pytest.raises(TypeError):
        basic_string * float_count
    with pytest.raises(TypeError):
        float_count * basic_string
    assert (
        str(basic_string.split(" ").join(",")) == '"Hello, World!".split(" ").join(",")'
    )


def test_string_split_uses_code_points_for_empty_separator():
    """Test that splitting by an empty separator yields code points, not UTF-16 units."""
    basic_string = LiteralStringVar.create("a😀b")
    literal = str(basic_string)
    code_point_split = f"pyStrChars({literal})"
    assert str(basic_string.split()) == code_point_split
    assert str(basic_string.split("")) == code_point_split
    assert str(basic_string.split(" ")) == f'{literal}.split(" ")'
    sep_var = Var(_js_expr="state.sep").to(str)
    assert str(basic_string.split(sep_var)) == f"pyStrSplit({literal}, state.sep)"
    for split_var, tag in (
        (basic_string.split(), "pyStrChars"),
        (basic_string.split(sep_var), "pyStrSplit"),
    ):
        var_data = split_var._get_all_var_data()
        assert var_data is not None
        assert dict(var_data.imports)[f"$/{Dirs.STATE_PATH}"] == (ImportVar(tag=tag),)
    assert basic_string.split(" ")._get_all_var_data() is None


def test_all_number_operations():
    starting_number = LiteralNumberVar.create(-5.4)

    complicated_number = (((-(starting_number + 1)) * 2 / 3) // 2 % 3) ** 2

    assert (
        str(complicated_number)
        == "(pyMod(Math.floor(((-((-5.4 + 1)) * 2) / 3) / 2), 3) ** 2)"
    )

    even_more_complicated_number = ~(
        abs(math.floor(complicated_number)) | 2 & 3 & round(complicated_number)
    )

    assert (
        str(even_more_complicated_number)
        == "!(isTrue(pyOr(Math.abs(Math.floor((pyMod(Math.floor(((-((-5.4 + 1)) * 2) / 3) / 2), 3) ** 2))), () => (pyAnd(2, () => (pyRound((pyMod(Math.floor(((-((-5.4 + 1)) * 2) / 3) / 2), 3) ** 2), 0)))))))"
    )

    assert str(LiteralNumberVar.create(5) > False) == "(5 > 0)"
    assert str(LiteralBooleanVar.create(False) < 5) == "(Number(false) < 5)"
    assert (
        str(LiteralBooleanVar.create(False) < LiteralBooleanVar.create(True))
        == "(Number(false) < Number(true))"
    )


@pytest.mark.parametrize(
    ("var", "expected"),
    [
        (Var.create(False), "false"),
        (Var.create(True), "true"),
        (Var.create("false"), 'isTrue("false")'),
        (Var.create([1, 2, 3]), "isTrue([1, 2, 3])"),
        (Var.create({"a": 1, "b": 2}), 'isTrue(({ ["a"] : 1, ["b"] : 2 }))'),
        (Var("mysterious_var"), "isTrue(mysterious_var)"),
    ],
)
def test_boolify_operations(var, expected):
    assert str(var.bool()) == expected


def test_index_operation():
    array_var = LiteralArrayVar.create([1, 2, 3, 4, 5])
    assert str(array_var[0]) == "[1, 2, 3, 4, 5]?.at?.(0)"
    assert str(array_var[1:2]) == "[1, 2, 3, 4, 5].slice(1, 2)"
    assert (
        str(array_var[1:4:2])
        == "[1, 2, 3, 4, 5].slice(1, 4).filter((_, i) => i % 2 === 0)"
    )
    assert (
        str(array_var[::-1]) == "[1, 2, 3, 4, 5].slice(undefined, undefined).reverse()"
    )
    assert (
        str(array_var[3::-2])
        == "[1, 2, 3, 4, 5].slice(undefined, 4).reverse().filter((_, i) => i % 2 === 0)"
    )
    assert str(array_var[1:4:1]) == "[1, 2, 3, 4, 5].slice(1, 4)"
    assert str(array_var.reverse()) == "[1, 2, 3, 4, 5].slice().reverse()"
    assert str(array_var[0].to(NumberVar) + 9) == "([1, 2, 3, 4, 5]?.at?.(0) + 9)"


_NEGATIVE_STEP_SLICES = [
    slice(None, None, -1),
    slice(-1, None, -1),
    slice(-1, -4, -1),
    slice(None, -1, -1),
    slice(3, None, -1),
    slice(4, 0, -2),
    slice(-2, None, -1),
    slice(None, -3, -1),
    slice(-1, None, -2),
]


def test_slice_with_var_step():
    """A Var step renders a parenthesized runtime branch instead of recursing."""
    array_var = LiteralArrayVar.create([1, 2, 3, 4, 5])
    step = Var(_js_expr="step", _var_type=int).guess_type()
    assert str(array_var[1:4:step]) == (
        "(step > 0 ? [1, 2, 3, 4, 5].slice(1, 4).filter((_, i) => i % step === 0)"
        " : [1, 2, 3, 4, 5].slice(5, 2).reverse().filter((_, i) => i % -(step) === 0))"
    )


def _eval_js_lines(statements: list[str]) -> list:
    """Evaluate JS blocks in Node, each printing one JSON value.

    Args:
        statements: JS blocks that each ``console.log`` one JSON value.

    Returns:
        The parsed value printed by each block.
    """
    result = subprocess.run(
        ["node", "-e", "\n".join(statements)],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    return [json.loads(line) for line in result.stdout.splitlines()]


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is unavailable")
@pytest.mark.parametrize("bounds_var", [False, True])
@pytest.mark.parametrize("step_var", [False, True])
def test_negative_step_slices_match_python(step_var: bool, bounds_var: bool):
    """Negative-step slices evaluate in JS to what Python returns.

    Args:
        step_var: Whether to pass the step as a Var instead of an int.
        bounds_var: Whether to pass the start and stop as Vars instead of ints.
    """
    items = [1, 2, 3, 4, 5]
    array_var = LiteralArrayVar.create(items)

    def arg(name: str, value: int | None) -> Var | int | None:
        if value is None or not (step_var if name == "step" else bounds_var):
            return value
        return Var(_js_expr=name, _var_type=int).guess_type()

    statements = [
        f"{{ const start = {json.dumps(s.start)}, stop = {json.dumps(s.stop)}, "
        f"step = {s.step}; console.log(JSON.stringify("
        f"{array_var[arg('start', s.start) : arg('stop', s.stop) : arg('step', s.step)]!s}"
        ")); }"
        for s in _NEGATIVE_STEP_SLICES
    ]
    assert _eval_js_lines(statements) == [items[s] for s in _NEGATIVE_STEP_SLICES]


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is unavailable")
def test_var_step_slice_length_covers_both_branches():
    """An operation applied to a Var-step slice applies to either step sign."""
    array_var = LiteralArrayVar.create([1, 2, 3, 4, 5])
    step = Var(_js_expr="step", _var_type=int).guess_type()
    length = array_var[::step].length()
    statements = [
        f"{{ const step = {value}; console.log(JSON.stringify({length!s})); }}"
        for value in (2, -2)
    ]
    assert _eval_js_lines(statements) == [3, 3]


@pytest.mark.parametrize(
    ("var", "expected_js"),
    [
        (Var.create(float("inf")), "Infinity"),
        (Var.create(-float("inf")), "-Infinity"),
        (Var.create(float("nan")), "NaN"),
    ],
)
def test_inf_and_nan(var, expected_js):
    assert str(var) == expected_js
    assert isinstance(var, NumberVar)
    assert isinstance(var, LiteralVar)
    with pytest.raises(PrimitiveUnserializableToJSONError):
        var.json()


def test_array_operations():
    array_var = LiteralArrayVar.create([1, 2, 3, 4, 5])

    assert str(array_var.length()) == "[1, 2, 3, 4, 5].length"
    assert str(array_var.contains(3)) == "[1, 2, 3, 4, 5].includes(3)"
    assert str(array_var.reverse()) == "[1, 2, 3, 4, 5].slice().reverse()"
    assert (
        str(ArrayVar.range(10))
        == "Array.from({ length: Math.ceil((10 - 0) / (1 || 1)) }, (_, i) => 0 + i * (1 || 1))"
    )
    assert (
        str(ArrayVar.range(1, 10))
        == "Array.from({ length: Math.ceil((10 - 1) / (1 || 1)) }, (_, i) => 1 + i * (1 || 1))"
    )
    assert (
        str(ArrayVar.range(1, 10, 2))
        == "Array.from({ length: Math.ceil((10 - 1) / (2 || 1)) }, (_, i) => 1 + i * (2 || 1))"
    )
    assert (
        str(ArrayVar.range(1, 10, -1))
        == "Array.from({ length: Math.ceil((10 - 1) / (-1 || 1)) }, (_, i) => 1 + i * (-1 || 1))"
    )


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is unavailable")
def test_range_with_state_step():
    """A range with a state step evaluates like Python range, with 1 for a zero step."""

    class RangeState(BaseState):
        start: int = 0
        stop: int = 0
        step: int = 1

    fields = cast(
        tuple[NumberVar, NumberVar, NumberVar],
        (RangeState.start, RangeState.stop, RangeState.step),
    )
    iterable = rx.Var.range(*fields)
    assert iterable._get_all_var_data() == VarData.merge(
        *(field._get_all_var_data() for field in fields)
    )

    owner = str(RangeState.step).rsplit(".", 1)[0]
    keys = [str(field).rsplit(".", 1)[1] for field in fields]
    cases = [(0, 10, 2), (10, 0, -2), (4, 4, 2), (0, 5, 0), (5, 0, 0)]
    statements = [f"const {owner} = {{}};"]
    statements.extend(
        f"Object.assign({owner}, {json.dumps(dict(zip(keys, case, strict=True)))}); "
        f"console.log(JSON.stringify({iterable!s}));"
        for case in cases
    )
    assert _eval_js_lines(statements) == [
        list(range(start, stop, step or 1)) for start, stop, step in cases
    ]


def _assert_var_imports(var: Var, tag: str):
    """Assert that the var's VarData includes an import of tag from the state module.

    Args:
        var: The var to check.
        tag: The expected import tag.
    """
    var_data = var._get_all_var_data()
    assert var_data is not None
    assert any(
        import_var.tag == tag
        for import_var in dict(var_data.imports).get(f"$/{Dirs.STATE_PATH}", ())
    )


def test_array_map(mocker: MockerFixture):
    array_var = LiteralArrayVar.create([1, 2, 3])

    mapped = array_var.map(lambda x: x * 2)
    assert re.fullmatch(
        r"\[1, 2, 3\]\.map\(\(\((\w+)\) => \(\1 \* 2\)\)\)", str(mapped)
    )
    assert mapped._var_type == list[typing.Any]

    # 0-argument functions are supported
    assert str(array_var.map(lambda: 42)) == "[1, 2, 3].map((() => 42))"

    # foreach is a deprecated alias of map
    mock_deprecate = mocker.patch("reflex_base.utils.console.deprecate")
    assert re.fullmatch(
        r"\[1, 2, 3\]\.map\(\(\((\w+)\) => \(\1 \* 2\)\)\)",
        str(array_var.foreach(lambda x: x * 2)),  # pyright: ignore[reportDeprecated]
    )
    mock_deprecate.assert_called_once()
    assert mock_deprecate.call_args.kwargs["feature_name"] == "ArrayVar.foreach"

    with pytest.raises(VarTypeError):
        array_var.map(lambda x, y: x)
    with pytest.raises(VarTypeError):
        array_var.map(42)


def test_array_filter():
    array_var = LiteralArrayVar.create([1, 2, 3])

    # no predicate: python truthiness of the elements themselves
    truthy = array_var.filter()
    assert str(truthy) == "[1, 2, 3].filter(isTrue)"
    assert truthy._var_type == array_var._var_type
    _assert_var_imports(truthy, "isTrue")

    # boolean-returning predicates are used as-is
    predicate = array_var.filter(lambda x: x > 1)
    assert re.fullmatch(
        r"\[1, 2, 3\]\.filter\(\(\((\w+)\) => \(\1 > 1\)\)\)", str(predicate)
    )

    # non-boolean results are evaluated with python truthiness
    truthy_predicate = array_var.filter(lambda x: x % 2)
    assert re.fullmatch(
        r"\[1, 2, 3\]\.filter\(\(\((\w+)\) => isTrue\(pyMod\(\1, 2\)\)\)\)",
        str(truthy_predicate),
    )
    _assert_var_imports(truthy_predicate, "isTrue")

    with pytest.raises(VarTypeError):
        array_var.filter(lambda x, y: x)
    with pytest.raises(VarTypeError):
        array_var.filter(42)


def test_array_reduce():
    array_var = LiteralArrayVar.create([1, 2, 3])

    summed = array_var.reduce(lambda acc, x: acc + x)  # noqa: FURB118
    assert re.fullmatch(
        r"\[1, 2, 3\]\.reduce\(\(\((\w+), (\w+)\) => \(\1 \+ \2\)\)\)", str(summed)
    )
    assert summed._var_type is int
    assert isinstance(summed, NumberVar)

    with_initial = array_var.reduce(lambda acc, x: acc + x, 10)  # noqa: FURB118
    assert re.fullmatch(
        r"\[1, 2, 3\]\.reduce\(\(\((\w+), (\w+)\) => \(\1 \+ \2\)\), 10\)",
        str(with_initial),
    )
    assert with_initial._var_type is int

    # None is a valid initial value, distinct from no initial
    with_none_initial = array_var.reduce(lambda acc, x: x, None)
    assert re.fullmatch(
        r"\[1, 2, 3\]\.reduce\(\(\((\w+), (\w+)\) => \2\), null\)",
        str(with_none_initial),
    )

    with pytest.raises(VarTypeError):
        array_var.reduce(lambda x: x)
    with pytest.raises(VarTypeError):
        array_var.reduce(lambda x, y, z: x)
    with pytest.raises(VarTypeError):
        array_var.reduce(42)


def test_array_flat_map():
    array_var = LiteralArrayVar.create([[1, 2], [3]])

    flattened = array_var.flat_map(lambda x: x)
    assert re.fullmatch(
        r"pyFlatMap\(\[\[1, 2\], \[3\]\], \(\((\w+)\) => \1\)\)", str(flattened)
    )
    assert flattened._var_type == list[typing.Any]
    _assert_var_imports(flattened, "pyFlatMap")

    with pytest.raises(VarTypeError):
        array_var.flat_map(lambda x, y: x)
    with pytest.raises(VarTypeError):
        array_var.flat_map(42)


def test_object_operations():
    object_var = LiteralObjectVar.create({"a": 1, "b": 2, "c": 3})

    assert (
        str(object_var.keys())
        == 'Object.keys(({ ["a"] : 1, ["b"] : 2, ["c"] : 3 }) ?? {})'
    )
    assert (
        str(object_var.values())
        == 'Object.values(({ ["a"] : 1, ["b"] : 2, ["c"] : 3 }) ?? {})'
    )
    assert (
        str(object_var.entries())
        == 'Object.entries(({ ["a"] : 1, ["b"] : 2, ["c"] : 3 }) ?? {})'
    )
    assert str(object_var.a) == '({ ["a"] : 1, ["b"] : 2, ["c"] : 3 })?.["a"]'
    assert str(object_var["a"]) == '({ ["a"] : 1, ["b"] : 2, ["c"] : 3 })?.["a"]'
    assert (
        str(object_var.merge(LiteralObjectVar.create({"c": 4, "d": 5})))
        == '({...({ ["a"] : 1, ["b"] : 2, ["c"] : 3 }), ...({ ["c"] : 4, ["d"] : 5 })})'
    )


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is unavailable")
def test_object_get_returns_falsy_values():
    """ObjectVar.get returns a present falsy value and defaults a None or missing one."""
    counts = Var(_js_expr="counts", _var_type=dict[str, int]).to(ObjectVar)
    assert str(counts.get("a", 5)) == (
        "((((obj, getKey) => { if (obj == null) return undefined; "
        "const key = getKey(); "
        "return Object.hasOwn(obj, key) ? obj[key] : undefined; })"
        '((counts), () => ("a"))) ?? (5))'
    )

    items = {"zero": 0, "empty": "", "off": False, "list": [], "dict": {}, "none": None}
    object_var = LiteralObjectVar.create(items)
    gets = [
        *(object_var.get(key, "default") for key in [*items, "absent"]),
        object_var.get("absent"),
        *(
            Var(_js_expr=name, _var_type=dict[str, int])
            .to(ObjectVar)
            .get("absent", "default")
            for name in ("missing", "nothing")
        ),
    ]
    statements = [
        "{ const missing = undefined, nothing = null; "
        f"console.log(JSON.stringify({get!s})); }}"
        for get in gets
    ]
    assert _eval_js_lines(statements) == [
        0,
        "",
        False,
        [],
        {},
        "default",
        "default",
        None,
        "default",
        "default",
    ]


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is unavailable")
def test_object_get_ignores_inherited_properties():
    """Only own keys count, including when a dynamic key shadows a prototype name."""
    counts = Var(_js_expr="counts", _var_type=dict[str, int]).to(ObjectVar)
    key = Var(_js_expr="nextKey()", _var_type=str).to(str)
    assert _eval_js_lines([
        (
            f"{{ const counts = {{}}; console.log(JSON.stringify([{counts.get('constructor', 5)!s}, {counts.get('toString', 6)!s}])); }}"
        ),
        (
            "{ const counts = {constructor: 0, hasOwnProperty: 1}; let calls = 0; "
            'const nextKey = () => calls++ ? "missing" : "constructor"; '
            f"console.log(JSON.stringify([{counts.get(key, 5)!s}, calls])); }}"
        ),
    ]) == [[5, 6], [0, 1]]


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is unavailable")
def test_object_get_skips_key_of_missing_object():
    """A dynamic key is not evaluated while the object itself is missing."""
    counts = Var(_js_expr="counts", _var_type=dict[str, int]).to(ObjectVar)
    key = Var(_js_expr="selection.id", _var_type=str).to(str)
    value = counts.get(key, 5)
    assert _eval_js_lines([
        f"{{ const counts = null, selection = null; console.log({value!s}); }}",
        f"{{ const counts = undefined, selection = null; console.log({value!s}); }}",
        f'{{ const counts = {{a: 0}}, selection = {{id: "a"}}; console.log({value!s}); }}',
    ]) == [5, 5, 0]


def test_object_get_keeps_hybrid_property_cast():
    """A cast made by a hybrid property still types the item read with get."""

    class Info:
        data: Any

        @hybrid_property
        def name(self) -> str:
            return str(self.data)

        @name.var
        def name(cls) -> Var[str]:
            return cls.data.to(str)

    info = Var(_js_expr="info", _var_type=Info).to(ObjectVar, Info)
    name = info.get("name", "abc")
    assert name._var_type is str
    assert isinstance(name, StringVar)
    assert "toUpperCase" in str(name.upper())


def test_object_get_optional_value():
    """Only the default can make a coalesced optional value nullable."""
    links = Var(_js_expr="links", _var_type=dict[str, str | None]).to(ObjectVar)
    href = links.get("home", "/")
    assert href._var_type is str
    assert links.get("home")._var_type == str | None
    rx.link("Home", href=href)


def test_object_get_component_default():
    """A component fallback keeps the result usable as a component."""
    slots = Var(_js_expr="slots", _var_type=dict[str, str]).to(ObjectVar)
    header = slots.get("header", rx.text("fallback"))
    assert isinstance(header, rx.Component)
    rx.cond(True, header)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is unavailable")
@pytest.mark.parametrize("expression", ["0 || 2", "1 && 2", "true ? 2 : 3"])
def test_object_get_default_expression(expression: str):
    """Evaluate the entire default expression only for missing items."""
    counts = Var(_js_expr="counts", _var_type=dict[str, int]).to(ObjectVar)
    default = Var(_js_expr=expression, _var_type=int)
    assert _eval_js_lines([
        f"{{ const counts = {{a: 0}}; console.log({counts.get(key, default)!s}); }}"
        for key in ("a", "missing")
    ]) == [0, 2]


def test_var_component():
    class ComponentVarState(rx.State):
        field_var: rx.Field[rx.Component] = rx.field(rx.text("I am a field var"))

        @rx.var
        def computed_var(self) -> rx.Component:
            return rx.text("I am a computed var")

    def has_eval_react_component(var: Var):
        var_data = var._get_all_var_data()
        assert var_data is not None
        assert any(
            any(
                imported_object.name == "evalReactComponent"
                for imported_object in imported_objects
            )
            for _, imported_objects in var_data.imports
        )

    has_eval_react_component(ComponentVarState.field_var)
    has_eval_react_component(ComponentVarState.computed_var)


def test_type_chains():
    object_var = LiteralObjectVar.create({"a": 1, "b": 2, "c": 3})
    assert (object_var._key_type(), object_var._value_type()) == (str, int)
    assert (object_var.keys()._var_type, object_var.values()._var_type) == (
        list[str],
        list[int],
    )
    assert (
        str(object_var.keys()[0].upper())
        == 'Object.keys(({ ["a"] : 1, ["b"] : 2, ["c"] : 3 }) ?? {})?.at?.(0).toUpperCase()'
    )
    assert (
        str(object_var.entries()[1][1] - 1)
        == '(Object.entries(({ ["a"] : 1, ["b"] : 2, ["c"] : 3 }) ?? {})?.at?.(1)?.at?.(1) - 1)'
    )
    assert (
        str(object_var["c"] + object_var["b"])  # pyright: ignore [reportCallIssue, reportOperatorIssue]
        == '(({ ["a"] : 1, ["b"] : 2, ["c"] : 3 })?.["c"] + ({ ["a"] : 1, ["b"] : 2, ["c"] : 3 })?.["b"])'
    )


def test_nested_dict():
    arr = LiteralArrayVar.create([{"bar": ["foo", "bar"]}], list[dict[str, list[str]]])

    assert (
        str(arr[0]["bar"][0])
        == '[({ ["bar"] : ["foo", "bar"] })]?.at?.(0)?.["bar"]?.at?.(0)'  # pyright: ignore [reportIndexIssue]
    )


def nested_base():
    class Boo(Base):
        foo: str
        bar: int

    class Foo(Base):
        bar: Boo
        baz: int

    parent_obj = LiteralObjectVar.create(
        Foo(bar=Boo(foo="bar", bar=5), baz=5).model_dump(), Foo
    )

    assert (
        str(parent_obj.bar.foo)
        == '({ ["bar"] : ({ ["foo"] : "bar", ["bar"] : 5 }), ["baz"] : 5 })["bar"]["foo"]'
    )


def test_retrieval():
    var_without_data = Var(_js_expr="test")
    assert var_without_data is not None

    original_var_data = VarData(
        state="Test",
        imports={"react": [ImportVar(tag="useRef")]},
        hooks={"const state = useContext(StateContexts.state)": None},
    )

    var_with_data = var_without_data._replace(merge_var_data=original_var_data)

    f_string = f"foo{var_with_data}bar"

    assert REFLEX_VAR_OPENING_TAG in f_string
    assert REFLEX_VAR_CLOSING_TAG in f_string

    result_var_data = LiteralVar.create(f_string)._get_all_var_data()
    result_immutable_var_data = Var(_js_expr=f_string)._var_data
    assert result_var_data is not None
    assert result_immutable_var_data is not None
    assert (
        result_var_data.state
        == result_immutable_var_data.state
        == original_var_data.state
    )
    assert (
        result_var_data.imports
        == result_immutable_var_data.imports
        == original_var_data.imports
    )
    assert (
        tuple(result_var_data.hooks)
        == tuple(result_immutable_var_data.hooks)
        == tuple(original_var_data.hooks)
    )


@pytest.mark.parametrize(
    ("javascript_code", "expected"),
    [
        ("const state = useStateContext('state')", True),
        ("const state = useContext(ThemeContext)", False),
    ],
)
def test_code_uses_state_contexts(javascript_code: str, expected: bool):
    assert code_uses_state_contexts(javascript_code) is expected


def test_fstring_concat():
    original_var_with_data = LiteralVar.create(
        "imagination", _var_data=VarData(state="fear")
    )

    immutable_var_with_data = Var(
        _js_expr="consequences",
        _var_data=VarData(
            imports={
                "react": [ImportVar(tag="useRef")],
                "utils": [ImportVar(tag="useEffect")],
            }
        ),
    )

    f_string = f"foo{original_var_with_data}bar{immutable_var_with_data}baz"

    string_concat = LiteralStringVar.create(
        f_string,
        _var_data=VarData(
            hooks={"const state = useContext(StateContexts.state)": None}
        ),
    )

    assert str(string_concat) == '("fooimaginationbar"+consequences+"baz")'
    assert isinstance(string_concat, ConcatVarOperation)
    assert string_concat._get_all_var_data() == VarData(
        state="fear",
        imports={
            "react": [ImportVar(tag="useRef")],
            "utils": [ImportVar(tag="useEffect")],
        },
        hooks={"const state = useContext(StateContexts.state)": None},
    )


var = Var(_js_expr="var", _var_type=str)
myvar = Var(_js_expr="myvar", _var_type=int)._var_set_state("state")
x = Var(_js_expr="x", _var_type=str)


@pytest.mark.parametrize(
    ("out", "expected"),
    [
        (f"{var}", f"<reflex.Var>{hash(var)}</reflex.Var>var"),
        (
            f"testing f-string with {myvar}",
            f"testing f-string with <reflex.Var>{hash(myvar)}</reflex.Var>state.myvar",
        ),
        (
            f"testing local f-string {x}",
            f"testing local f-string <reflex.Var>{hash(x)}</reflex.Var>x",
        ),
    ],
)
def test_fstrings(out, expected):
    assert out == expected


@pytest.mark.parametrize(
    ("value", "expect_state"),
    [
        ([1], ""),
        ({"a": 1}, ""),
        ([LiteralVar.create(1)._var_set_state("foo")], "foo"),
        ({"a": LiteralVar.create(1)._var_set_state("foo")}, "foo"),
    ],
)
def test_extract_state_from_container(value, expect_state):
    """Test that _var_state is extracted from containers containing BaseVar.

    Args:
        value: The value to create a var from.
        expect_state: The expected state.
    """
    var_data = LiteralVar.create(value)._get_all_var_data()
    var_state = var_data.state if var_data else ""
    assert var_state == expect_state


@pytest.mark.parametrize(
    "value",
    [
        "var",
        "\nvar",
    ],
)
def test_fstring_roundtrip(value):
    """Test that f-string roundtrip carries state.

    Args:
        value: The value to create a Var from.
    """
    var = Var(_js_expr=value)._var_set_state("state")
    rt_var = LiteralVar.create(f"{var}")
    assert var._var_state == rt_var._var_state
    assert str(rt_var) == str(var)


@pytest.mark.parametrize(
    "var",
    [
        Var(_js_expr="var", _var_type=int).guess_type(),
        Var(_js_expr="var", _var_type=float).guess_type(),
        Var(_js_expr="var", _var_type=str).guess_type(),
        Var(_js_expr="var", _var_type=bool).guess_type(),
        Var(_js_expr="var", _var_type=None).guess_type(),
    ],
)
def test_unsupported_types_for_reverse(var):
    """Test that unsupported types for reverse throw a type error.

    Args:
        var: The base var.
    """
    with pytest.raises(TypeError) as err:
        var.reverse()
    assert err.value.args[0] == "Cannot reverse non-list var."


@pytest.mark.parametrize(
    "var",
    [
        Var(_js_expr="var", _var_type=int).guess_type(),
        Var(_js_expr="var", _var_type=float).guess_type(),
        Var(_js_expr="var", _var_type=bool).guess_type(),
        Var(_js_expr="var", _var_type=type(None)).guess_type(),
    ],
)
def test_unsupported_types_for_contains(var: Var):
    """Test that unsupported types for contains throw a type error.

    Args:
        var: The base var.
    """
    with pytest.raises(TypeError) as err:
        assert var.contains(1)  # pyright: ignore [reportAttributeAccessIssue]
    assert (
        err.value.args[0]
        == f"Var of type {var._var_type} does not support contains check."
    )


@pytest.mark.parametrize(
    "other",
    [
        Var(_js_expr="other", _var_type=int).guess_type(),
        Var(_js_expr="other", _var_type=float).guess_type(),
        Var(_js_expr="other", _var_type=bool).guess_type(),
        Var(_js_expr="other", _var_type=list).guess_type(),
        Var(_js_expr="other", _var_type=dict).guess_type(),
        Var(_js_expr="other", _var_type=tuple).guess_type(),
        Var(_js_expr="other", _var_type=set).guess_type(),
    ],
)
def test_unsupported_types_for_string_contains(other):
    with pytest.raises(TypeError) as err:
        assert Var(_js_expr="var").to(str).contains(other)
    assert (
        err.value.args[0]
        == f"Unsupported Operand type(s) for contains: StringCastedVar, {type(other).__name__}"
    )


def test_unsupported_default_contains():
    with pytest.raises(TypeError) as err:
        assert 1 in Var(_js_expr="var", _var_type=str).guess_type()  # pyright: ignore [reportOperatorIssue]
    assert (
        err.value.args[0]
        == "'in' operator not supported for Var types, use Var.contains() instead."
    )


@pytest.mark.parametrize(
    ("operand1_var", "operand2_var", "operators"),
    [
        (
            LiteralVar.create(10),
            LiteralVar.create(5),
            [
                "+",
                "-",
                "/",
                "//",
                "*",
                "%",
                "**",
                ">",
                "<",
                "<=",
                ">=",
                "|",
                "&",
            ],
        ),
        (
            LiteralVar.create(10.5),
            LiteralVar.create(5),
            ["+", "-", "/", "//", "*", "%", "**", ">", "<", "<=", ">="],
        ),
        (
            LiteralVar.create(5),
            LiteralVar.create(True),
            [
                "+",
                "-",
                "/",
                "//",
                "*",
                "%",
                "**",
                ">",
                "<",
                "<=",
                ">=",
                "|",
                "&",
            ],
        ),
        (
            LiteralVar.create(10.5),
            LiteralVar.create(5.5),
            ["+", "-", "/", "//", "*", "%", "**", ">", "<", "<=", ">="],
        ),
        (
            LiteralVar.create(10.5),
            LiteralVar.create(True),
            ["+", "-", "/", "//", "*", "%", "**", ">", "<", "<=", ">="],
        ),
        (LiteralVar.create("10"), LiteralVar.create("5"), ["+", ">", "<", "<=", ">="]),
        (
            LiteralVar.create([10, 20]),
            LiteralVar.create([5, 6]),
            ["+", ">", "<", "<=", ">="],
        ),
        (LiteralVar.create([10, 20]), LiteralVar.create(5), ["*"]),
        (LiteralVar.create([10, 20]), LiteralVar.create(True), ["*"]),
        (
            LiteralVar.create(True),
            LiteralVar.create(True),
            [
                "+",
                "-",
                "/",
                "//",
                "*",
                "%",
                "**",
                ">",
                "<",
                "<=",
                ">=",
                "|",
                "&",
            ],
        ),
    ],
)
def test_valid_var_operations(operand1_var: Var, operand2_var, operators: list[str]):
    """Test that operations do not raise a TypeError.

    Args:
        operand1_var: left operand.
        operand2_var: right operand.
        operators: list of supported operators.
    """
    for operator in operators:
        print(
            "testing",
            operator,
            "on",
            operand1_var,
            operand2_var,
            " of types",
            type(operand1_var),
            type(operand2_var),
        )
        eval(f"operand1_var {operator} operand2_var")
        eval(f"operand2_var {operator} operand1_var")


@pytest.mark.parametrize(
    ("operand1_var", "operand2_var", "operators"),
    [
        (
            LiteralVar.create(10),
            LiteralVar.create(5),
            [
                "^",
                "<<",
                ">>",
            ],
        ),
        (
            LiteralVar.create(10.5),
            LiteralVar.create(5),
            [
                "^",
                "<<",
                ">>",
            ],
        ),
        (
            LiteralVar.create(10.5),
            LiteralVar.create(True),
            [
                "^",
                "<<",
                ">>",
            ],
        ),
        (
            LiteralVar.create(10.5),
            LiteralVar.create(5.5),
            [
                "^",
                "<<",
                ">>",
            ],
        ),
        (
            LiteralVar.create("10"),
            LiteralVar.create("5"),
            [
                "-",
                "/",
                "//",
                "*",
                "%",
                "**",
                "^",
                "<<",
                ">>",
            ],
        ),
        (
            LiteralVar.create([10, 20]),
            LiteralVar.create([5, 6]),
            [
                "-",
                "/",
                "//",
                "*",
                "%",
                "**",
                "^",
                "<<",
                ">>",
            ],
        ),
        (
            LiteralVar.create([10, 20]),
            LiteralVar.create(5),
            [
                "+",
                "-",
                "/",
                "//",
                "%",
                "**",
                ">",
                "<",
                "<=",
                ">=",
                "^",
                "<<",
                ">>",
            ],
        ),
        (
            LiteralVar.create([10, 20]),
            LiteralVar.create(True),
            [
                "+",
                "-",
                "/",
                "//",
                "%",
                "**",
                ">",
                "<",
                "<=",
                ">=",
                "^",
                "<<",
                ">>",
            ],
        ),
        (
            LiteralVar.create([10, 20]),
            LiteralVar.create("5"),
            [
                "+",
                "-",
                "/",
                "//",
                "*",
                "%",
                "**",
                ">",
                "<",
                "<=",
                ">=",
                "^",
                "<<",
                ">>",
            ],
        ),
        (
            LiteralVar.create([10, 20]),
            LiteralVar.create({"key": "value"}),
            [
                "+",
                "-",
                "/",
                "//",
                "*",
                "%",
                "**",
                ">",
                "<",
                "<=",
                ">=",
                "^",
                "<<",
                ">>",
            ],
        ),
        (
            LiteralVar.create([10, 20]),
            LiteralVar.create(5.5),
            [
                "+",
                "-",
                "/",
                "//",
                "*",
                "%",
                "**",
                ">",
                "<",
                "<=",
                ">=",
                "^",
                "<<",
                ">>",
            ],
        ),
        (
            LiteralVar.create({"key": "value"}),
            LiteralVar.create({"another_key": "another_value"}),
            [
                "+",
                "-",
                "/",
                "//",
                "*",
                "%",
                "**",
                ">",
                "<",
                "<=",
                ">=",
                "^",
                "<<",
                ">>",
            ],
        ),
        (
            LiteralVar.create({"key": "value"}),
            LiteralVar.create(5),
            [
                "+",
                "-",
                "/",
                "//",
                "*",
                "%",
                "**",
                ">",
                "<",
                "<=",
                ">=",
                "^",
                "<<",
                ">>",
            ],
        ),
        (
            LiteralVar.create({"key": "value"}),
            LiteralVar.create(True),
            [
                "+",
                "-",
                "/",
                "//",
                "*",
                "%",
                "**",
                ">",
                "<",
                "<=",
                ">=",
                "^",
                "<<",
                ">>",
            ],
        ),
        (
            LiteralVar.create({"key": "value"}),
            LiteralVar.create(5.5),
            [
                "+",
                "-",
                "/",
                "//",
                "*",
                "%",
                "**",
                ">",
                "<",
                "<=",
                ">=",
                "^",
                "<<",
                ">>",
            ],
        ),
        (
            LiteralVar.create({"key": "value"}),
            LiteralVar.create("5"),
            [
                "+",
                "-",
                "/",
                "//",
                "*",
                "%",
                "**",
                ">",
                "<",
                "<=",
                ">=",
                "^",
                "<<",
                ">>",
            ],
        ),
    ],
)
def test_invalid_var_operations(operand1_var: Var, operand2_var, operators: list[str]):
    for operator in operators:
        print(f"testing {operator} on {operand1_var!s} and {operand2_var!s}")
        with pytest.raises(TypeError):
            print(eval(f"operand1_var {operator} operand2_var"))

        with pytest.raises(TypeError):
            print(eval(f"operand2_var {operator} operand1_var"))


@pytest.mark.parametrize(
    ("var", "expected"),
    [
        (LiteralVar.create("string_value"), '"string_value"'),
        (LiteralVar.create(1), "1"),
        (LiteralVar.create([1, 2, 3]), "[1, 2, 3]"),
        (LiteralVar.create({"foo": "bar"}), '({ ["foo"] : "bar" })'),
        (
            LiteralVar.create(ATestState.value),
            f"{ATestState.get_full_name()}.value" + FIELD_MARKER,
        ),
        (
            LiteralVar.create(f"{ATestState.value} string"),
            f'({ATestState.get_full_name()}.value{FIELD_MARKER}+" string")',
        ),
        (
            LiteralVar.create(ATestState.dict_val),
            f"{ATestState.get_full_name()}.dict_val" + FIELD_MARKER,
        ),
    ],
)
def test_var_name_unwrapped(var, expected):
    assert str(var) == expected


def cv_fget(state: BaseState) -> int:
    return 1


@pytest.mark.parametrize(
    ("deps", "expected"),
    [
        (["a"], {None: {"a"}}),
        (["b"], {None: {"b"}}),
        ([ComputedVar(fget=cv_fget)], {None: {"cv_fget"}}),
    ],
)
def test_computed_var_deps(deps: list[str | Var], expected: set[str]):
    @computed_var(deps=deps)
    def test_var(state) -> int:
        return 1

    assert test_var._static_deps == expected


@pytest.mark.parametrize(
    "deps",
    [
        [""],
        [1],
        ["", "abc"],
    ],
)
def test_invalid_computed_var_deps(deps: list):
    with pytest.raises(TypeError):

        @computed_var(deps=deps)
        def test_var(state) -> int:
            return 1


def test_to_string_operation():
    class Email(str): ...

    class TestState(BaseState):
        optional_email: Email | None = None
        email: Email = Email("test@reflex.dev")

    assert (
        str(TestState.optional_email)
        == f"{TestState.get_full_name()}.optional_email" + FIELD_MARKER
    )
    my_state = TestState()
    assert my_state.optional_email is None
    assert my_state.email == "test@reflex.dev"

    assert cast(Var, TestState.email)._var_type == Email
    assert cast(Var, TestState.optional_email)._var_type == Email | None

    single_var = Var.create(Email())
    assert single_var._var_type == Email


@pytest.mark.asyncio
async def test_async_computed_var():
    side_effect_counter = 0

    class AsyncComputedVarState(BaseState):
        v: int = 1

        @computed_var(cache=True)
        async def async_computed_var(self) -> int:
            nonlocal side_effect_counter
            side_effect_counter += 1
            return self.v + 1

    my_state = AsyncComputedVarState()
    assert await my_state.async_computed_var == 2
    assert await my_state.async_computed_var == 2
    my_state.v = 2
    assert await my_state.async_computed_var == 3
    assert await my_state.async_computed_var == 3
    assert side_effect_counter == 2


def test_var_data_hooks():
    var_data_str = VarData(hooks="what")
    var_data_list = VarData(hooks=["what"])
    var_data_dict = VarData(hooks={"what": None})
    assert var_data_str == var_data_list == var_data_dict

    var_data_list_multiple = VarData(hooks=["what", "whot"])
    var_data_dict_multiple = VarData(hooks={"what": None, "whot": None})
    assert var_data_list_multiple == var_data_dict_multiple


def test_var_data_with_hooks_value():
    var_data = VarData(hooks={"what": VarData(hooks={"whot": VarData(hooks="whott")})})
    assert var_data == VarData(hooks=["whott", "whot", "what"])


def test_var_data_app_wraps_merge():
    """Var-declared app_wraps merge and dedupe by the compiler registry key."""
    wrapper_a = rx.fragment()
    wrapper_b = rx.fragment()

    vd_a = VarData(app_wraps=((10, wrapper_a),))
    vd_b = VarData(app_wraps=((20, wrapper_b),))
    vd_dup = VarData(app_wraps=((10, wrapper_a),))

    merged = VarData.merge(vd_a, vd_b, vd_dup)
    assert merged is not None
    assert (10, wrapper_a) in merged.app_wraps
    assert (20, wrapper_b) in merged.app_wraps
    assert len(merged.app_wraps) == 2

    # Equal wrappers at the same priority/tag dedupe even when they are fresh
    # instances (wrapper_a and wrapper_b are both empty, hence equal).
    vd_same_key = VarData(app_wraps=((10, wrapper_b),))
    merged_same_key = VarData.merge(vd_a, vd_same_key)
    assert merged_same_key is not None
    assert merged_same_key.app_wraps == ((10, wrapper_a),)

    # Same component at a different priority is a distinct entry.
    vd_alt = VarData(app_wraps=((30, wrapper_a),))
    merged_alt = VarData.merge(vd_a, vd_alt)
    assert merged_alt is not None
    assert len(merged_alt.app_wraps) == 2

    # An empty VarData is falsy; one with app_wraps is truthy.
    assert not VarData()
    assert VarData(app_wraps=((10, wrapper_a),))


def test_insert_app_wraps():
    """The shared app-wrap primitive dedupes equal wraps and rejects conflicts."""
    # Same tag ("Fragment") and priority; a/dup are equal, b is unequal.
    wrap_a = rx.fragment(class_name="a")
    wrap_a_dup = rx.fragment(class_name="a")
    wrap_b = rx.fragment(class_name="b")

    # Equal wraps at one key collapse to a single entry.
    target: dict[tuple[int, str], rx.Component] = {}
    insert_app_wraps(target, [(10, wrap_a), (10, wrap_a_dup)])
    assert target == {(10, "Fragment"): wrap_a}

    # A different wrapper at the same key is a conflict.
    with pytest.raises(ReflexError, match="Conflicting app wraps"):
        insert_app_wraps(target, [(10, wrap_b)])

    # ``existing`` is consulted but never written: equal is skipped...
    fresh: dict[tuple[int, str], rx.Component] = {}
    insert_app_wraps(fresh, [(10, wrap_a_dup)], existing=target)
    assert fresh == {}
    # ...and a conflict against ``existing`` still raises.
    with pytest.raises(ReflexError, match="Conflicting app wraps"):
        insert_app_wraps({}, [(10, wrap_b)], existing=target)

    # A different priority is a distinct slot.
    insert_app_wraps(target, [(20, wrap_b)])
    assert target[20, "Fragment"] is wrap_b


def test_var_data_merge_raises_on_conflicting_app_wraps():
    """The merge walk surfaces a conflict instead of silently keeping the first."""
    # Same tag ("Fragment") and priority, unequal wrappers — a real conflict.
    wrap_a = rx.fragment(class_name="a")
    wrap_b = rx.fragment(class_name="b")

    with pytest.raises(ReflexError, match="Conflicting app wraps"):
        VarData.merge(
            VarData(app_wraps=((10, wrap_a),)),
            VarData(app_wraps=((10, wrap_b),)),
        )


def test_var_data_identity_hashes_component_metadata():
    """VarData hashes component metadata without hashing components directly."""
    wrapper_a = rx.fragment()
    wrapper_b = rx.fragment()

    base = VarData(hooks="useFoo")
    wrap_with_a = VarData(hooks="useFoo", app_wraps=((10, wrapper_a),))
    wrap_with_b = VarData(hooks="useFoo", app_wraps=((10, wrapper_b),))
    component_with_a = VarData(hooks="useFoo", components=(wrapper_a,))
    component_with_b = VarData(hooks="useFoo", components=(wrapper_b,))

    assert base != wrap_with_a
    assert wrap_with_a == wrap_with_b
    assert hash(wrap_with_a) == hash(wrap_with_b)
    assert component_with_a != component_with_b


def test_var_hash_keeps_app_wrap_metadata_distinct():
    """Formatted Var decode keeps app_wrap metadata when JS identity matches."""
    wrapper = rx.fragment()
    var_with_wrap = Var(
        _js_expr="same",
        _var_type=str,
        _var_data=VarData(app_wraps=((10, wrapper),)),
    )
    plain_var = Var(_js_expr="same", _var_type=str, _var_data=VarData())

    decoded_var_data, decoded_js_expr = _decode_var_immutable(
        f"{var_with_wrap}{plain_var}"
    )

    assert decoded_js_expr == "samesame"
    assert decoded_var_data is not None
    assert decoded_var_data.app_wraps == ((10, wrapper),)


def test_str_var_in_components(mocker: MockerFixture):
    class StateWithVar(rx.State):
        field: int = 1

    mocker.patch(
        "reflex_components_core.base.bare.get_performance_mode",
        return_value=PerformanceMode.RAISE,
    )

    with pytest.raises(ValueError):
        rx.vstack(
            str(StateWithVar.field),
        )

    mocker.patch(
        "reflex_components_core.base.bare.get_performance_mode",
        return_value=PerformanceMode.OFF,
    )

    rx.vstack(
        str(StateWithVar.field),
    )


def test_decimal_number_operations():
    """Test that decimal.Decimal values work with NumberVar operations."""
    dec_num = Var.create(decimal.Decimal("123.456"))
    assert isinstance(dec_num._var_value, decimal.Decimal)
    assert str(dec_num) == "123.456"

    result = dec_num + 10
    assert str(result) == "(123.456 + 10)"

    result = dec_num * 2
    assert str(result) == "(123.456 * 2)"

    result = dec_num / 2
    assert str(result) == "(123.456 / 2)"

    result = dec_num > 100
    assert str(result) == "(123.456 > 100)"

    result = dec_num < 200
    assert str(result) == "(123.456 < 200)"

    assert dec_num.json() == "123.456"


def test_decimal_var_type_compatibility():
    """Test that decimal.Decimal values are compatible with NumberVar type system."""
    dec_num = Var.create(decimal.Decimal("123.456"))
    int_num = Var.create(42)
    float_num = Var.create(3.15)

    result = dec_num + int_num
    assert str(result) == "(123.456 + 42)"

    result = dec_num * float_num
    assert str(result) == "(123.456 * 3.15)"

    result = (dec_num + int_num) / float_num
    assert str(result) == "((123.456 + 42) / 3.15)"


def test_computed_var_type_compatibility():
    """Test that different ComputedVar are compatible with Var annotations of their returned type."""

    class ComputedVarTypeState(BaseState):
        @computed_var
        def sync_plain(self) -> str:
            return "Hello"

        @computed_var(initial_value="Test")
        def sync_wrapper(self) -> str:
            return "World"

        @computed_var
        async def async_plain(self) -> str:
            return "Hello"

        @computed_var(initial_value="Test")
        async def async_wrapper(self) -> str:
            return "World"

    # All of these vars should be assignable to a str field statically.
    rx.input(placeholder=ComputedVarTypeState.sync_plain)
    rx.input(placeholder=ComputedVarTypeState.sync_wrapper)
    rx.input(placeholder=ComputedVarTypeState.async_plain)
    rx.input(placeholder=ComputedVarTypeState.async_wrapper)


def test_var_equals_with_var_data_deps():
    """Var.equals must not bool-ify contained dep Vars.

    VarData.deps holds Vars, and Var.__eq__ builds a BooleanVar instead of
    returning a bool, so comparing deps element-wise used to raise VarTypeError.
    """
    dep_a = Var(_js_expr="dep", _var_type=str)
    dep_b = Var(_js_expr="dep", _var_type=str)
    assert dep_a is not dep_b

    var_a = Var(_js_expr="foo", _var_type=str, _var_data=VarData(deps=[dep_a]))
    var_b = Var(_js_expr="foo", _var_type=str, _var_data=VarData(deps=[dep_b]))

    assert var_a.equals(var_b)
    assert VarData(deps=[dep_a]) == VarData(deps=[dep_b])
    assert VarData(deps=[dep_a]) != VarData(deps=[Var(_js_expr="other", _var_type=str)])


def test_var_data_merge_dedupes_deps():
    """Merging VarData collapses deps that refer to the same Var."""
    dep_a = Var(_js_expr="dep", _var_type=str)
    dep_b = Var(_js_expr="dep", _var_type=str)
    other = Var(_js_expr="other", _var_type=str)

    merged = VarData.merge(VarData(deps=[dep_a, other]), VarData(deps=[dep_b]))
    assert merged is not None
    assert [str(dep) for dep in merged.deps] == ["dep", "other"]


@pytest.mark.parametrize(
    "value",
    ["hi", 5, True, [1, 2], {"a": 1}],
)
def test_literal_var_hash_distinguishes_var_data(value):
    """Literal vars with equal values but different VarData must not share a hash.

    Var.__format__ registers the var in _global_vars under hash(self), so a
    collision silently drops one var's hooks/imports from the decoded output.
    """
    var_a = LiteralVar.create(value)._replace(
        merge_var_data=VarData(hooks="const A = 1")
    )
    var_b = LiteralVar.create(value)._replace(
        merge_var_data=VarData(hooks="const B = 2")
    )

    assert not var_a.equals(var_b)
    assert hash(var_a) != hash(var_b)

    var_data, _ = _decode_var_immutable(f"{var_a}{var_b}")
    assert var_data is not None
    assert set(var_data.hooks) == {"const A = 1", "const B = 2"}


def test_to_operation_hash_differs_from_original():
    """A `.to()` view of a var is not equal to it, so it must not collide."""
    original = Var(_js_expr="x", _var_type=str)
    converted = original.to(int)

    assert not converted.equals(original)
    assert hash(converted) != hash(original)


@pytest.mark.parametrize(
    "make_var",
    [
        lambda: Var(_js_expr="x", _var_type=str),
        lambda: LiteralVar.create("hi"),
        lambda: LiteralVar.create(5),
        lambda: LiteralVar.create([1, 2]),
        lambda: LiteralVar.create({"a": 1}),
        lambda: Var(_js_expr="x", _var_type=str).to(int),
        lambda: LiteralVar.create("hi").upper(),
    ],
    ids=["plain", "string", "number", "array", "object", "to_op", "operation"],
)
def test_var_hash_consistent_with_equals(make_var):
    """Structurally equal vars hash equal, and hashing never bool-ifies a Var."""
    var_a, var_b = make_var(), make_var()
    assert var_a is not var_b
    assert var_a.equals(var_b)
    assert hash(var_a) == hash(var_b)


def test_var_hash_key_contains_no_vars():
    """The identity key must be Var-free so containers never call Var.__eq__."""

    def walk(value):
        assert not isinstance(value, Var), f"Var leaked into hash key: {value!r}"
        if isinstance(value, (tuple, list, frozenset, set)):
            for item in value:
                walk(item)
        elif isinstance(value, VarData):
            walk(value._identity_key)

    dep = Var(_js_expr="dep", _var_type=str)
    var = LiteralVar.create("hi")._replace(merge_var_data=VarData(deps=[dep]))
    walk(var._hash_key())


def test_number_and_boolean_vars_are_hashable():
    """Defining __eq__ must not leave NumberVar/BooleanVar unhashable."""
    from reflex_base.vars.number import BooleanVar

    assert NumberVar.__hash__ is not None
    assert BooleanVar.__hash__ is not None


@pytest.mark.parametrize("value", [5, 5.5, True])
def test_numeric_literal_var_hashability_is_load_bearing(value):
    """Numeric literals must stay hashable so they survive interpolation.

    NumberVar defines __eq__, which drops the inherited __hash__ unless it is
    restored explicitly. Var.__format__ hashes the var to register it in
    _global_vars, so an unhashable numeric literal raises TypeError on any
    f-string interpolation rather than failing anywhere near the cause.
    """
    var = LiteralVar.create(value)
    assert type(var).__hash__ is not None

    var_data, _ = _decode_var_immutable(
        f"{var._replace(merge_var_data=VarData(hooks='const A = 1'))}"
    )
    assert var_data is not None
    assert var_data.hooks == ("const A = 1",)
