"""Tests for reflex_base.vars.sequence."""

import json
import operator
import shutil
import subprocess
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest
from reflex_base.constants.base import Dirs
from reflex_base.constants.event import Endpoint
from reflex_base.constants.route import RouteVar
from reflex_base.event.context import EventContext
from reflex_base.session import SessionToken
from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import Var, VarData
from reflex_base.vars.sequence import (
    ArrayVar,
    BackendEndpointVar,
    BackendUrlVar,
    LiteralStringVar,
    StringVar,
)


def _array(var_type: Any, js_expr: str = "state.maybe") -> ArrayVar:
    var = Var(_js_expr=js_expr, _var_type=var_type).guess_type()
    assert isinstance(var, ArrayVar)
    return var


_ITEMS = Var(_js_expr="state.items").to(list[str])

_OPERATIONS: list[Callable[[ArrayVar], Var]] = [
    lambda array: array.length(),
    lambda array: array.contains("x"),
    lambda array: array.contains("x", "name"),
    lambda array: array.join(","),
    lambda array: array.reverse(),
    lambda array: array.pluck("name"),
    operator.itemgetter(slice(1, None)),
    lambda array: array * 2,
    lambda array: array + _ITEMS,
    lambda array: _ITEMS + array,
    lambda array: array.map(lambda item: item),
    lambda array: array.filter(lambda item: item),
    lambda array: array.reduce(operator.add, ""),
    lambda array: array.flat_map(lambda item: [item]),
]


@pytest.mark.parametrize("operation", _OPERATIONS)
@pytest.mark.parametrize("var_type", [list[str] | None, tuple[str, ...] | None])
def test_optional_array_operations_treat_none_as_empty(
    operation: Callable[[ArrayVar], Var], var_type: Any
):
    """Every operation on an optional array reads a null value as an empty array."""
    assert "(state.maybe ?? [])" in str(operation(_array(var_type)))


@pytest.mark.parametrize("operation", _OPERATIONS)
def test_array_operations_do_not_guard_a_required_array(
    operation: Callable[[ArrayVar], Var],
):
    """An array that cannot be None compiles without the null guard."""
    assert "??" not in str(operation(_array(list[str])))


def test_optional_array_operation_results():
    """The null guard keeps the element type and drops None from the array type."""
    maybe = _array(list[str] | None)
    assert str(maybe.length()) == "(state.maybe ?? []).length"
    assert str(maybe.contains("x")) == '(state.maybe ?? []).includes("x")'
    assert str(maybe.join(",")) == '(state.maybe ?? []).join(",")'
    assert maybe.reverse()._var_type == list[str]
    # Indexing is already null-safe, and the var itself still reads as None.
    assert str(maybe[0]) == "state.maybe?.at?.(0)"
    assert str(maybe.is_none()) == "!(isNotNullOrUndefined(state.maybe))"


def _string(var_type: Any, js_expr: str = "state.maybe") -> StringVar:
    """Create a string var of the given type.

    Args:
        var_type: The type of the var, such as ``str`` or ``str | None``.
        js_expr: The JS expression the var reads.

    Returns:
        The string var.
    """
    var = Var(_js_expr=js_expr, _var_type=var_type).guess_type()
    assert isinstance(var, StringVar)
    return var


_SEP = Var(_js_expr="state.sep").to(str)

# Each operation with the JS it compiles to, given the JS of the string it reads.
_STRING_OPERATIONS: list[tuple[Callable[[StringVar], Var], str]] = [
    (lambda string: string.lower(), "{}.toLowerCase()"),
    (lambda string: string.upper(), "{}.toUpperCase()"),
    (lambda string: string.title(), "pyTitle({})"),
    (lambda string: string.capitalize(), "pyCapitalize({})"),
    (lambda string: string.strip(), "pyStrip({}, null)"),
    (lambda string: string.lstrip("-"), 'pyLstrip({}, "-")'),
    (lambda string: string.rstrip(_SEP), "pyRstrip({}, state.sep)"),
    (lambda string: string.contains("x"), '{}.includes("x")'),
    (lambda string: string.split(" "), '{}.split(" ")'),
    (lambda string: string.split(_SEP), "pyStrSplit({}, state.sep)"),
    (lambda string: string.startswith("x"), '{}.startsWith("x")'),
    (lambda string: string.endswith("x"), '{}.endsWith("x")'),
    (
        lambda string: string.replace("x", "y"),
        '{}.replaceAll("x", ((value) => () => value)("y"))',
    ),
    (lambda string: string * 2, "{}.repeat(Math.max(0, 2))"),
    (lambda string: 2 * string, "{}.repeat(Math.max(0, 2))"),
    (lambda string: string < "x", '(compareStrings({}, "x") < 0)'),
    (lambda string: string <= "x", '(compareStrings({}, "x") <= 0)'),
    (lambda string: string > "x", '(compareStrings({}, "x") > 0)'),
    (lambda string: string >= "x", '(compareStrings({}, "x") >= 0)'),
    (lambda string: "x" < string, '(compareStrings({}, "x") > 0)'),  # noqa: SIM300
]


@pytest.mark.parametrize(("operation", "expected"), _STRING_OPERATIONS)
def test_optional_string_operations_treat_none_as_empty(
    operation: Callable[[StringVar], Var], expected: str
):
    """Every operation on an optional string reads a null value as an empty string.

    Args:
        operation: The string operation to apply.
        expected: The compiled JS, with ``{}`` for the string it reads.
    """
    assert str(operation(_string(str | None))) == expected.format('(state.maybe ?? "")')


@pytest.mark.parametrize(("operation", "expected"), _STRING_OPERATIONS)
def test_string_operations_do_not_guard_a_required_string(
    operation: Callable[[StringVar], Var], expected: str
):
    """A string that cannot be None compiles without the null guard.

    Args:
        operation: The string operation to apply.
        expected: The compiled JS, with ``{}`` for the string it reads.
    """
    assert str(operation(_string(str))) == expected.format("state.maybe")


def test_optional_string_operation_results():
    """The null guard drops None from the result type; null-safe helpers need none."""
    maybe = _string(str | None)
    assert maybe.lower()._var_type is str
    assert maybe.split(" ")._var_type == list[str]
    # The code point helpers already read null as an empty string.
    assert str(maybe.length()) == "pyStrLength(state.maybe)"
    assert str(maybe[0]) == "pyStrAt(state.maybe, 0)"
    assert str(maybe[1:]) == "pyStrSlice(state.maybe, 1, null)"
    assert str(maybe.split()) == "pyStrChars(state.maybe)"
    assert str(maybe.reversed()) == 'pyStrChars(state.maybe).slice().reverse().join("")'
    # The var itself still reads as None.
    assert str(maybe.is_none()) == "!(isNotNullOrUndefined(state.maybe))"


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is unavailable")
@pytest.mark.parametrize("as_var", [False, True])
@pytest.mark.parametrize("new_value", ["y", "$", "$$5", "[$&]", "$`", "$'", "$1", ""])
def test_string_replace_matches_python(new_value: str, as_var: bool):
    """The new value is inserted literally, like Python's ``str.replace``.

    Args:
        new_value: The replacement text.
        as_var: Whether to pass the replacement as a Var instead of a str.
    """
    text = "a {p} b {p} c"
    replaced = _string(str, "text").replace(
        "{p}", _string(str, "newValue") if as_var else new_value
    )
    script = (
        f"const text = {json.dumps(text)};\n"
        f"const newValue = {json.dumps(new_value)};\n"
        f"process.stdout.write({replaced!s});\n"
    )
    result = subprocess.run(
        ["node", "-e", script],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert result.stdout == text.replace("{p}", new_value)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is unavailable")
def test_string_replace_evaluates_new_value_once():
    """The new value is evaluated once, however many matches there are."""
    replaced = _string(str, "text").replace("{p}", _string(str, '(calls++, "y")'))
    script = (
        "let calls = 0;\n"
        'const text = "a {p} b {p} c {p}";\n'
        f"const result = {replaced!s};\n"
        "process.stdout.write(JSON.stringify([result, calls]));\n"
    )
    result = subprocess.run(
        ["node", "-e", script],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert json.loads(result.stdout) == ["a y b y c y", 1]


_ARRAY_HELPERS = (
    Path(__file__).parents[4]
    / "packages"
    / "reflex-frontend"
    / "src"
    / "utils"
    / "helpers"
    / "array.js"
)
_COMPARE_ARRAYS = ImportVar(tag="compareArrays", is_default=True, install=False)
_COMPARE_DATETIME = ImportVar(tag="compareDatetime", is_default=True, install=False)


@pytest.mark.parametrize(
    ("operation", "operator"),
    [
        (operator.lt, "<"),
        (operator.le, "<="),
        (operator.gt, ">"),
        (operator.ge, ">="),
    ],
)
def test_array_ordering_compiles_to_compare_arrays(
    operation: Callable[[Any, Any], Var], operator: str
):
    """Array ordering compiles to a compareArrays call, not a raw JS comparison.

    Args:
        operation: The Python comparison operator function.
        operator: The JS operator applied to the compareArrays result.
    """
    comparison = operation(Var.create([1, 10, 0]), [1, 9, 0])
    var_data = comparison._get_all_var_data()

    assert str(comparison) == f"(compareArrays([1, 10, 0], [1, 9, 0]) {operator} 0)"
    assert var_data is not None
    assert dict(var_data.imports) == {"$/utils/helpers/array.js": (_COMPARE_ARRAYS,)}


@pytest.mark.parametrize(
    ("items", "expected"),
    [
        (
            [date(2024, 1, 1)],
            '(compareArrays(["2024-01-01"], ["2024-01-01"], compareDatetime) < 0)',
        ),
        (
            [datetime(2024, 1, 1, 12)],
            '(compareArrays(["2024-01-01 12:00:00"], ["2024-01-01 12:00:00"], compareDatetime) < 0)',
        ),
        (
            [[date(2024, 1, 1)]],
            '(compareArrays([["2024-01-01"]], [["2024-01-01"]], compareDatetime) < 0)',
        ),
    ],
)
def test_date_array_ordering_passes_compare_datetime(items: list, expected: str):
    """Dates reach the frontend as strings, so their lists order through compareDatetime.

    Args:
        items: A list of dates or datetimes, possibly nested.
        expected: The compiled comparison.
    """
    comparison = Var.create(items) < items
    var_data = comparison._get_all_var_data()

    assert str(comparison) == expected
    assert var_data is not None
    assert dict(var_data.imports) == {
        "$/utils/helpers/array.js": (_COMPARE_ARRAYS,),
        "$/utils/helpers/datetime.js": (_COMPARE_DATETIME,),
    }


_COMPARE_STRINGS = ImportVar(tag="compareStrings", install=False)


@pytest.mark.parametrize(
    ("operation", "operator"),
    [
        (operator.lt, "<"),
        (operator.le, "<="),
        (operator.gt, ">"),
        (operator.ge, ">="),
    ],
)
def test_string_ordering_compiles_to_compare_strings(
    operation: Callable[[Any, Any], Var], operator: str
):
    """String ordering compiles to a compareStrings call, not a raw JS comparison.

    Args:
        operation: The Python comparison operator function.
        operator: The JS operator applied to the compareStrings result.
    """
    comparison = operation(_string(str, "state.a"), _string(str | None, "state.b"))
    var_data = comparison._get_all_var_data()

    assert str(comparison) == f'(compareStrings(state.a, (state.b ?? "")) {operator} 0)'
    assert var_data is not None
    assert dict(var_data.imports) == {"$/utils/helpers/array.js": (_COMPARE_STRINGS,)}


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is unavailable")
@pytest.mark.parametrize(
    "operation", [operator.lt, operator.le, operator.gt, operator.ge]
)
@pytest.mark.parametrize(
    ("lhs", "rhs"),
    [
        # U+1F600 is a surrogate pair starting 0xD83D, below U+FF5E in UTF-16.
        ("\U0001f600", "\uff5e"),
        ("\uff5e", "\U0001f600"),
        ("\ue000", "\U00010000"),
        ("a\U0001f600", "a\uffff"),
        # A lone high surrogate, then a non-low-surrogate: two code points.
        ("\U0001f600", "\ud83d\ue000"),
        ("\ud83d\ue000", "\U0001f600"),
        ("\ud83d", "\U0001f600"),
        ("ab", "abc"),
        ("b", "a"),
        ("same", "same"),
    ],
)
def test_string_ordering_matches_python(
    operation: Callable[[Any, Any], Var], lhs: str, rhs: str
):
    """Strings order by code point in the browser, like Python.

    Args:
        operation: The Python comparison operator function.
        lhs: The left-hand side string.
        rhs: The right-hand side string.
    """
    comparison = operation(_string(str, "lhs"), _string(str, "rhs"))
    script = (
        "const { compareStrings } = await import("
        f"{json.dumps(_ARRAY_HELPERS.as_uri())});\n"
        f"const lhs = {json.dumps(lhs)};\n"
        f"const rhs = {json.dumps(rhs)};\n"
        f"process.stdout.write(JSON.stringify({comparison!s}));\n"
    )
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert json.loads(result.stdout) is operation(lhs, rhs)


def test_capitalize_imports_py_capitalize():
    """StringVar.capitalize compiles to pyCapitalize, imported from the state module."""
    capitalized = LiteralStringVar.create("hello WORLD").capitalize()
    var_data = capitalized._get_all_var_data()

    assert str(capitalized) == 'pyCapitalize("hello WORLD")'
    assert var_data is not None
    assert dict(var_data.imports) == {
        f"$/{Dirs.STATE_PATH}": (ImportVar(tag="pyCapitalize"),)
    }


def test_title_compiles_to_python_title_semantics():
    """Python's str.title starts a word after any character that is not cased, not only a space."""
    title = LiteralStringVar.create("jean-luc picard").title()
    var_data = title._get_all_var_data()

    assert str(title) == 'pyTitle("jean-luc picard")'
    assert str(Var(_js_expr="state.name").to(str).title()) == "pyTitle(state.name)"
    assert var_data is not None
    assert dict(var_data.imports) == {
        f"$/{Dirs.STATE_PATH}": (ImportVar(tag="pyTitle"),)
    }


def _event_context(router_data: dict[str, str]) -> EventContext:
    """Create an event context carrying the given router data.

    Args:
        router_data: The router data of the event.

    Returns:
        The event context.
    """
    return EventContext(
        token="",
        session_token=SessionToken.SYSTEM,
        state_manager=Mock(),
        enqueue_impl=AsyncMock(),
        router_data=router_data,
    )


@pytest.mark.parametrize(
    ("endpoint", "backend_url", "expected"),
    [
        (
            Endpoint.UPLOAD,
            "https://app.example.com/",
            "https://app.example.com/_upload",
        ),
        (Endpoint.PING, "http://10.0.0.5:8000/api/", "http://10.0.0.5:8000/api/ping"),
        (
            Endpoint.EVENT,
            "https://app.example.com/api/",
            "wss://app.example.com/api/_event",
        ),
        (Endpoint.EVENT, "http://localhost:8000/", "ws://localhost:8000/_event"),
    ],
)
def test_backend_endpoint_var_resolves_against_reported_backend_url(
    endpoint: Endpoint, backend_url: str, expected: str
):
    """The backend resolves an endpoint url as the page's getBackendURL would."""
    var = BackendEndpointVar.create(endpoint)
    assert str(var) == f"getBackendURL(env.{endpoint.name})"
    assert var._get_all_var_data() == VarData(
        imports={
            f"$/{Dirs.STATE_PATH}": [ImportVar(tag="getBackendURL")],
            "$/env.json": [ImportVar(tag="env", is_default=True)],
        }
    )
    with _event_context({RouteVar.BACKEND_URL: backend_url}):
        assert var._decode() == expected
    assert var._decode() == endpoint.get_url()


def test_backend_url_var_resolves_only_backend_strings():
    """A url argument resolves only if every part of it is known on the backend."""
    upload = BackendEndpointVar.create(Endpoint.UPLOAD)
    name = Var(_js_expr="name").to(str)
    url = BackendUrlVar.create((upload + "/a").to(str) + ("/b" + upload))
    with_name = BackendUrlVar.create(upload + "/" + name)
    # It compiles to the var it wraps.
    assert (
        str(url)
        == '((getBackendURL(env.UPLOAD)+"/a")+("/b"+getBackendURL(env.UPLOAD)))'
    )
    assert url._get_all_var_data() == upload._get_all_var_data()
    with _event_context({RouteVar.BACKEND_URL: "https://app.example.com/"}):
        assert url._decode() == (
            "https://app.example.com/_upload/a/bhttps://app.example.com/_upload"
        )
        assert with_name._decode() == '((getBackendURL(env.UPLOAD)+"/")+name)'
        # Outside a url argument, a var keeps decoding to its frontend source.
        assert (upload + "/a")._decode() == '(getBackendURL(env.UPLOAD)+"/a")'
    assert BackendUrlVar.create(Var.create("/a.txt"))._decode() == "/a.txt"
