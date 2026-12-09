"""Tests that the native parts give the results of their Python originals.

Build the extension first: see the README. Needs Hypothesis:

    uv run --with hypothesis pytest spikes/rust-transport/tests/test_accel.py
"""

from __future__ import annotations

import dataclasses
import enum
import json
import math
from collections import OrderedDict
from typing import Any

import pytest
import reflex as rx
from hypothesis import given, settings
from hypothesis import strategies as st
from reflex.app import EventNamespace
from reflex_base import constants
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.event import Event
from reflex_base.event import context as context_module
from reflex_base.state import delta as delta_module
from reflex_base.state import node as node_module
from reflex_base.utils import format as format_module
from reflex_rs_transport import _native, accel

KEYS = st.one_of(
    st.text(),
    st.integers(),
    st.floats(),
    st.booleans(),
    st.none(),
)
LEAVES = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(),
    st.integers(min_value=-(2**70), max_value=2**70),
    st.floats(),
    st.text(),
    st.text(alphabet=st.characters(max_codepoint=0x7F)),
)
VALUES = st.recursive(
    LEAVES,
    lambda children: st.one_of(
        st.lists(children),
        st.lists(children).map(tuple),
        st.dictionaries(KEYS, children),
    ),
    max_leaves=30,
)
SEPARATORS = st.sampled_from([None, (",", ":"), (", ", ": "), (" ,", " :")])


def python_dumps(obj: Any, separators: tuple[str, str] | None) -> str:
    """Encode with the encoder `json_dumps` shares.

    Args:
        obj: The object.
        separators: The item and key separators.

    Returns:
        The JSON.
    """
    return format_module._get_json_encoder(separators).encode(obj)


def outcome(function: Any, *args: Any) -> tuple[str, Any]:
    """Call a function and describe its result or its error.

    Args:
        function: The function.
        *args: Its arguments.

    Returns:
        The kind of outcome with the `repr` of the result, which tells an int
        from a float and one NaN from nothing, or with the error's type and
        message.
    """
    try:
        return "value", repr(function(*args))
    except Exception as error:
        return "error", (type(error), str(error))


@given(VALUES, SEPARATORS)
@settings(max_examples=600, deadline=None)
def test_dumps_is_python_json(value: Any, separators: tuple[str, str] | None):
    """The encoder writes any JSON-like value as Python's writes it."""
    assert accel.dumps(value, separators) == python_dumps(value, separators)


def _has_non_finite(value: Any) -> bool:
    """Whether a value holds NaN or an infinity outside of a dict key.

    Args:
        value: The JSON-like value to search.

    Returns:
        True if the encoded text holds a bare NaN or Infinity token.
    """
    if isinstance(value, float):
        return not math.isfinite(value)
    if isinstance(value, dict):
        return any(_has_non_finite(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return any(_has_non_finite(item) for item in value)
    return False


@given(VALUES)
@settings(max_examples=300, deadline=None)
def test_json_values_take_the_native_path(value: Any):
    """No JSON-like value is left to Python, apart from NaN and the infinities.

    Without this, the comparisons above could pass on Python's own results.
    """
    text = python_dumps(value, (",", ":"))
    assert _native.dumps(value, format_module._get_serialize(), ",", ":") == text
    decoded, _ = _native.loads(text)
    assert decoded is not _has_non_finite(value)


@given(VALUES, st.booleans(), st.sampled_from([None, 0, 2]))
@settings(max_examples=600, deadline=None)
def test_loads_is_python_json(value: Any, ensure_ascii: bool, indent: int | None):
    """The decoder reads what Python's encoder writes, in every layout."""
    text = json.dumps(value, ensure_ascii=ensure_ascii, indent=indent)
    assert outcome(accel.loads, text) == outcome(json.loads, text)


@given(
    st.text(alphabet='[]{}",:\\ \n0123456789.eE+-truefalsn/uINa\x00é😀', max_size=24)
)
@settings(max_examples=1500, deadline=None)
def test_loads_of_arbitrary_text_is_python_json(text: str):
    """Text that may not be JSON gives Python's value or Python's error."""
    assert outcome(accel.loads, text) == outcome(json.loads, text)


class Color(str, enum.Enum):
    """A str enum, which JSON writes as its value."""

    RED = "red"


class Level(enum.IntEnum):
    """An int enum, which JSON writes as its number."""

    HIGH = 3


@dataclasses.dataclass
class Point:
    """A type only the `default` function can convert."""

    x: int
    y: float


def test_dumps_of_types_outside_json():
    """Subclasses, serializer types and escapes are written as Python writes them."""
    value = {
        "enum": Color.RED,
        "level": Level.HIGH,
        Level.HIGH: "int enum key",
        "point": Point(1, 2.5),
        "points": [Point(0, -0.0), Point(-1, 1e22)],
        "ordered": OrderedDict([("b", 1), ("a", 2)]),
        "tuple": (1, (2, [3])),
        "escapes": 'quote " backslash \\ newline \n tab \t bell \x07 del \x7f é 😀',
        "floats": [0.1, 1e-7, 1e16, 1.5e300, math.inf, -math.inf],
        "big": 2**64,
        "empty": [{}, [], ""],
        1.5: "float key",
        True: "bool key",
        None: "none key",
    }
    expected = python_dumps(value, (",", ":"))
    assert accel.dumps(value, (",", ":")) == expected
    assert expected == (
        '{"enum":"red","level":3,"3":"int enum key","point":{"x":1,"y":2.5},'
        '"points":[{"x":0,"y":-0.0},{"x":-1,"y":1e+22}],"ordered":{"b":1,"a":2},'
        '"tuple":[1,[2,[3]]],'
        '"escapes":"quote \\" backslash \\\\ newline \\n tab \\t bell \\u0007 del \x7f é 😀",'
        '"floats":[0.1,1e-07,1e+16,1.5e+300,Infinity,-Infinity],'
        '"big":18446744073709551616,"empty":[{},[],""],'
        '"1.5":"float key","true":"bool key","null":"none key"}'
    )


def test_dumps_of_nan():
    """NaN is written as Python writes it."""
    assert accel.dumps([math.nan], (",", ":")) == "[NaN]"


@pytest.mark.parametrize(
    "value",
    [
        {"lone surrogate": "\ud800"},
        {(1, 2): "tuple key"},
        {"set": {1}},
        {"object": object()},
    ],
)
def test_dumps_of_what_python_handles(value: Any):
    """What the native encoder leaves to Python ends as Python ends it."""
    assert outcome(accel.dumps, value, (",", ":")) == outcome(
        python_dumps, value, (",", ":")
    )


def test_dumps_of_a_circular_value():
    """A value that contains itself raises Python's error."""
    value: list[Any] = [1]
    value.append(value)
    assert outcome(accel.dumps, value, None) == (
        "error",
        (ValueError, "Circular reference detected"),
    )


def test_dumps_passes_the_error_of_default():
    """An error raised by the `default` function reaches the caller unchanged."""

    def default(obj: Any) -> Any:
        msg = f"cannot convert {obj!r}"
        raise LookupError(msg)

    with pytest.raises(LookupError, match=r"^cannot convert \{1\}$"):
        _native.dumps([{1}], default)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('{"a":1,"a":2}', "{'a': 2}"),
        (
            "[-0, -0.0, 1E2, 1e-2, 12345678901234567890123]",
            "[0, -0.0, 100.0, 0.01, 12345678901234567890123]",
        ),
        ('"\\ud83d\\ude00 \\u00e9 \\/ \\b\\f\\n\\r\\t"', repr("😀 é / \b\f\n\r\t")),
        (" \t\n\r[ null , true , false ]\n", "[None, True, False]"),
        ("[NaN, Infinity, -Infinity]", "[nan, inf, -inf]"),
        ('"\\ud800"', repr("\ud800")),
        ('["a lone \ud800 surrogate"]', repr(["a lone \ud800 surrogate"])),
    ],
)
def test_loads_values(text: str, expected: str):
    """Corner cases of the grammar decode to Python's values."""
    assert outcome(accel.loads, text) == ("value", expected)
    assert outcome(json.loads, text) == ("value", expected)


def test_txid_is_twelve_hex_digits():
    """A transaction id has the shape of the Python one, and ids differ."""
    ids = [_native.txid() for _ in range(1000)]
    assert all(len(txid) == 12 and set(txid) <= set("0123456789abcdef") for txid in ids)
    assert len(set(ids)) == 1000


class AccelState(rx.State):
    """A state with plain vars and a cached computed var."""

    count: int = 0
    names: rx.Field[list[str]] = rx.field(default_factory=list)
    untouched: str = "same"

    @rx.var
    def double(self) -> int:
        """Twice the count.

        Returns:
            The count times two.
        """
        return self.count * 2


class AccelChild(AccelState):
    """A substate, for the deltas of a tree."""

    flag: bool = False


class AccelLive(rx.State):
    """A state with a computed var that is never cached."""

    value: int = 0

    @rx.var(cache=False)
    def next_value(self) -> int:
        """The value plus one.

        Returns:
            The value plus one.
        """
        return self.value + 1


def changed_tree() -> tuple[AccelState, AccelChild]:
    """Make a state tree with changes in a state and in its substate.

    Returns:
        The state and its substate.
    """
    root = rx.State(_reflex_internal_init=True)  # pyright: ignore[reportCallIssue]
    root._clean()
    state = root.substates[AccelState.get_name()]
    child = state.substates[AccelChild.get_name()]
    assert isinstance(state, AccelState)
    assert isinstance(child, AccelChild)
    state.count = 3
    state.names = ["a", "b"]
    child.flag = True
    return state, child


def delta_builder(fallback: Any = delta_module.build_delta) -> Any:
    """Make the native delta builder as `accel.install` does.

    Args:
        fallback: The function for the states the builder leaves to Python.

    Returns:
        The builder.
    """
    return _native.DeltaBuilder(
        delta_module._replay_client_storage, fallback, FIELD_MARKER
    )


def test_delta_builder_is_build_delta():
    """The native delta has the values and the key order of Python's."""
    state, _ = changed_tree()
    expected = delta_module.build_delta(state)
    assert expected == {
        AccelState.get_full_name(): {
            f"count{FIELD_MARKER}": 3,
            f"names{FIELD_MARKER}": ["a", "b"],
            f"double{FIELD_MARKER}": 6,
        },
        AccelChild.get_full_name(): {f"flag{FIELD_MARKER}": True},
    }
    delta = delta_builder()(state)
    assert delta == expected
    assert json.dumps(delta) == json.dumps(expected)


def test_delta_builder_leaves_uncached_vars_to_python():
    """A state with a computed var that is always dirty goes to the fallback."""
    root = rx.State(_reflex_internal_init=True)  # pyright: ignore[reportCallIssue]
    state = root.substates[AccelLive.get_name()]
    seen = []

    def fallback(state: Any) -> dict[str, int]:
        seen.append(state)
        return {"from": 1}

    assert delta_builder(fallback)(state) == {"from": 1}
    assert seen == [state]


def test_clean_state_is_python_clean_state():
    """The native function leaves a tree as clean as Python's does."""
    trees = changed_tree(), changed_tree()
    delta_module.clean_state(trees[0][0])
    _native.clean_state(trees[1][0])
    for state, child in trees:
        assert state.dirty_vars == set()
        assert state.dirty_substates == set()
        assert child.dirty_vars == set()
        assert delta_module.build_delta(state) == {}


def event_preparer() -> Any:
    """Make the native preparer as `accel.install` does.

    Returns:
        The preparer, with a limit of 8 characters for a request id.
    """
    return _native.EventPreparer(Event, format_module.format_query_params, 8)


def test_event_preparer_makes_the_event_of_on_event():
    """The event has the router data `EventNamespace.on_event` gives it."""
    headers = {"origin": "http://localhost:3000"}
    static = {
        constants.RouteVar.HEADERS: headers,
        constants.RouteVar.CLIENT_IP: "127.0.0.1",
        constants.RouteVar.SESSION_ID: "sid1",
    }
    fields = {
        "name": "state.increment",
        "payload": {"n": 1},
        "router_data": {
            constants.RouteVar.PATH: "/posts/3",
            constants.RouteVar.QUERY: {"post-id": "3"},
            constants.RouteVar.CLIENT_IP: "the client's claim",
        },
        "id": "request",
        "unknown": 1,
    }
    prepared = event_preparer()(
        fields, static, "token", {"/posts/3": "posts/[post_id]"}.get
    )
    assert prepared == (
        Event(
            name="state.increment",
            payload={"n": 1},
            router_data={
                constants.RouteVar.PATH: "/posts/[post_id]",
                constants.RouteVar.QUERY: {"post_id": "3"},
                constants.RouteVar.CLIENT_IP: "127.0.0.1",
                constants.RouteVar.HEADERS: {"origin": "http://localhost:3000"},
                constants.RouteVar.SESSION_ID: "sid1",
                constants.RouteVar.CLIENT_TOKEN: "token",
            },
        ),
        "request",
    )
    event, _ = prepared
    assert list(event.router_data) == [
        constants.RouteVar.PATH,
        constants.RouteVar.QUERY,
        constants.RouteVar.CLIENT_IP,
        constants.RouteVar.HEADERS,
        constants.RouteVar.SESSION_ID,
        constants.RouteVar.CLIENT_TOKEN,
    ]
    # A handler may change the headers of its event, not those of the socket.
    assert event.router_data[constants.RouteVar.HEADERS] is not headers
    assert event.router_data is fields["router_data"]


@pytest.mark.parametrize(
    ("fields", "route", "expected"),
    [
        ({"name": "a"}, "index", "/404"),
        ({"name": "a", "router_data": {"pathname": ""}}, "index", "/404"),
        ({"name": "a", "router_data": {"pathname": "/x"}}, None, "/404"),
        ({"name": "a", "router_data": {"pathname": "/x"}}, "/x", "/x"),
        ({"name": "a", "router_data": {"pathname": "/x"}}, "x/[id]", "/x/[id]"),
        ({"name": "a", "router_data": {"pathname": "/x"}, "id": None}, "", "/404"),
    ],
)
def test_event_preparer_paths(fields: dict[str, Any], route: Any, expected: str):
    """The path of an event is the route of its page, or the 404 page."""
    prepared = event_preparer()(fields, {"headers": {}}, "token", lambda _: route)
    assert prepared == (
        Event(
            name="a",
            router_data={
                "pathname": expected,
                "headers": {},
                "query": {},
                "token": "token",
            },
        ),
        None,
    )


@pytest.mark.parametrize(
    "fields",
    [
        "a string",
        ["a list"],
        OrderedDict(name="a"),
        {},
        {"payload": {}},
        {"name": "a", "router_data": None},
        {"name": "a", "router_data": []},
        {"name": "a", "id": ""},
        {"name": "a", "id": "123456789"},
        {"name": "a", "id": 7},
    ],
)
def test_event_preparer_leaves_other_frames_to_python(fields: Any):
    """A frame `on_event` rejects or handles specially is not prepared."""
    before = repr(fields)
    static = {"headers": {"a": "b"}}
    assert event_preparer()(fields, static, "token", lambda _: "index") is None
    assert repr(fields) == before
    assert static == {"headers": {"a": "b"}}


def test_event_preparer_needs_the_headers_of_the_socket():
    """Router data that `on_connect` did not make goes to Python."""
    fields = {"name": "a", "router_data": {}}
    assert event_preparer()(fields, {}, "token", lambda _: "index") is None
    assert event_preparer()(fields, {"headers": None}, "token", lambda _: "i") is None
    assert fields == {"name": "a", "router_data": {}}


def installed() -> tuple[Any, Any, Any, Any]:
    """Get the functions that are in the places `accel.install` changes.

    Returns:
        The delta builder, the state cleaner, the event method and the
        transaction id factory.
    """
    init = context_module.EventContext.__init__
    cells = dict(zip(init.__code__.co_freevars, init.__closure__ or (), strict=True))
    return (
        node_module.__dict__["build_delta"],
        node_module.__dict__["clean_state"],
        EventNamespace.on_event,
        cells["__dataclass_dflt_txid__"].cell_contents,
    )


def test_install_puts_parts_in_and_takes_them_out():
    """Each call leaves exactly its parts native, the rest Python's own."""
    python = (
        delta_module.build_delta,
        delta_module.clean_state,
        accel._PYTHON_ON_EVENT,
        context_module._new_txid,
    )
    native = (
        accel._DELTA_BUILDER,
        _native.clean_state,
        accel._NATIVE_ON_EVENT,
        _native.txid,
    )
    try:
        accel.install(accel.PARTS)
        assert installed() == native
        accel.install(frozenset({"txid"}))
        assert installed() == (*python[:3], native[3])
        accel.install(frozenset({"state", "events"}))
        assert installed() == (*native[:3], python[3])
    finally:
        accel.install(frozenset())
    assert installed() == python
