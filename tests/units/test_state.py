from __future__ import annotations

import asyncio
import contextlib
import contextvars
import copy
import dataclasses
import datetime
import enum
import functools
import gc
import inspect
import io
import json
import logging
import math
import os
import pickle
import subprocess
import sys
import threading
from collections import namedtuple
from collections.abc import AsyncGenerator, Callable, Coroutine, Mapping
from hashlib import md5
from pathlib import Path
from textwrap import dedent
from types import FunctionType, MethodType, ModuleType
from typing import Any, ClassVar, ForwardRef, Literal, TypeVar, cast
from unittest.mock import AsyncMock, Mock, patch

import pytest
import pytest_asyncio
import reflex_base.config
from plotly.graph_objects import Figure
from pytest_mock import MockerFixture
from reflex_base import constants
from reflex_base.compiler.templates import _render_hooks
from reflex_base.constants import CompileVars, RouteVar
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.event import Event, EventHandler, EventSpec
from reflex_base.event.context import EventContext
from reflex_base.event.processor import BaseStateEventProcessor
from reflex_base.registry import RegistrationContext
from reflex_base.state.delta import (
    Delta,
    _resolve_delta,
    _snapshot_errors,
    _suppress_delta_recording,
)
from reflex_base.state.proxy import MutableProxy
from reflex_base.state.token import BaseStateToken
from reflex_base.utils import format, types
from reflex_base.utils.exceptions import (
    EventHandlerValueError,
    InvalidLockWarningThresholdError,
    LockExpiredError,
    ReflexRuntimeError,
    SetUndefinedStateVarError,
    StateSchemaMismatchError,
    StateSerializationError,
    StateTooLargeError,
    StateValueError,
    UnretrievableVarValueError,
)
from reflex_base.utils.format import json_dumps
from reflex_base.vars.base import (
    ComputedVar,
    Field,
    LiteralVar,
    Var,
    computed_var,
    field,
)
from typing_extensions import TypeAliasType

import reflex as rx
import reflex.istate.dynamic
from reflex.app import App
from reflex.environment import environment
from reflex.istate.data import (
    HeaderData,
    RouterData,
    RouterDataVar,
    URLData,
    _FrozenDictStrStr,
)
from reflex.istate.manager import StateManager
from reflex.istate.manager.disk import StateManagerDisk
from reflex.istate.manager.memory import StateManagerMemory
from reflex.istate.manager.redis import StateManagerRedis
from reflex.minify import StateEntry, get_state_full_path
from reflex.state import (
    BaseState,
    ImmutableStateError,
    OnLoadInternalState,
    State,
    StateUpdate,
    _apply_client_storage_vars,
    _frontend_schema,
    _get_client_storage_delta,
    _load_events_for_page,
    _override_base_method,
    _serialize_var,
    _shared_storage_groups,
    all_base_state_classes,
    is_serializable,
    state_snapshot_hashes,
)
from reflex.testing import chdir
from reflex.utils import prerequisites
from tests.units.minify_helpers import (
    install_config,
    resolved_event_id,
    set_minify_modes,
)
from tests.units.mock_redis import mock_redis

from .states import GenState

pytest.importorskip("pydantic")


from pydantic import BaseModel
from pydantic import BaseModel as Base

from tests.units.states.mutation import MutableTestState

CI = bool(os.environ.get("CI", False))
LOCK_EXPIRATION = 2500 if CI else 300
LOCK_WARNING_THRESHOLD = 1000 if CI else 100
LOCK_WARN_SLEEP = 1.5 if CI else 0.15
# Must outlast LOCK_EXPIRATION by a clear margin: redis times the expiration on
# its own clock, so sleeping exactly as long leaves only the few milliseconds of
# round trips between the lock and the save to decide whether it expired.
LOCK_EXPIRE_SLEEP = 3.0 if CI else 0.4


formatted_router_vars = {
    "rx_router_route_id" + FIELD_MARKER: "",
    "rx_router_url" + FIELD_MARKER: {
        "scheme": "",
        "netloc": "",
        "origin": "://",
        "path": "",
        "query": "",
        "query_parameters": {},
        "fragment": "",
        "href": "",
    },
    "rx_router_session" + FIELD_MARKER: {
        "client_token": "",
        "client_ip": "",
        "session_id": "",
        "backend_url": "",
    },
    "rx_router_headers" + FIELD_MARKER: {
        "host": "",
        "origin": "",
        "upgrade": "",
        "connection": "",
        "pragma": "",
        "cache_control": "",
        "user_agent": "",
        "sec_websocket_version": "",
        "sec_websocket_key": "",
        "sec_websocket_extensions": "",
        "accept_encoding": "",
        "accept_language": "",
        "raw_headers": {},
    },
    "rx_router_page" + FIELD_MARKER: {
        "host": "",
        "path": "",
        "raw_path": "",
        "full_path": "",
        "full_raw_path": "",
        "params": {},
    },
}


class Object(Base):
    """A test object fixture."""

    prop1: int = 42
    prop2: str = "hello"


class TestMixin(BaseState, mixin=True):
    """A test mixin."""

    mixin: rx.Field[str] = rx.field("mixin_value")
    _mixin_backend: rx.Field[int] = rx.field(default_factory=lambda: 10)


class TestState(TestMixin, BaseState):  # pyright: ignore[reportUnsafeMultipleInheritance]
    """A test state."""

    # Set this class as not test one
    __test__ = False

    num1: rx.Field[int]
    num2: float = 3.15
    key: str
    map_key: str = "a"
    array: list[float] = [1, 2, 3.15]
    mapping: rx.Field[dict[str, list[int]]] = rx.field({"a": [1, 2, 3], "b": [4, 5, 6]})
    obj: Object = Object()
    complex: dict[int, Object] = {1: Object(), 2: Object()}
    fig: Figure = Figure()
    dt: datetime.datetime = datetime.datetime.fromisoformat("1989-11-09T18:53:00+01:00")
    _backend: int = 0
    asynctest: int = 0

    @rx.event
    def set_num1(self, value: int):
        """Set num1.

        Args:
            value: The new value for num1.
        """
        self.num1 = value

    @rx.event
    def set_num2(self, value: float):
        """Set num2.

        Args:
            value: The new value for num2.
        """
        self.num2 = value

    @rx.event
    def set_array(self, value: list[float]):
        """Set array.

        Args:
            value: The new value for array.
        """
        self.array = value

    @computed_var
    def sum(self) -> float:
        """Dynamically sum the numbers.

        Returns:
            The sum of the numbers.
        """
        return self.num1 + self.num2

    @computed_var
    def upper(self) -> str:
        """Uppercase the key.

        Returns:
            The uppercased key.
        """
        return self.key.upper()

    def do_something(self):
        """Do something."""

    async def set_asynctest(self, value: int):
        """Set the asynctest value. Intentionally overwrite the default setter with an async one.

        Args:
            value: The new value.
        """
        self.asynctest = value


class ChildState(TestState):
    """A child state fixture."""

    value: str
    count: rx.Field[int] = rx.field(23)

    def change_both(self, value: str, count: int):
        """Change both the value and count.

        Args:
            value: The new value.
            count: The new count.
        """
        self.value = value.upper()
        self.count = count * 2


class ChildState2(TestState):
    """A child state fixture."""

    value: str


class ChildState3(TestState):
    """A child state fixture."""

    value: str


class GrandchildState(ChildState):
    """A grandchild state fixture."""

    value2: str

    @rx.event
    def set_value2(self, value: str):
        """Set value2.

        Args:
            value: The new value for value2.
        """
        self.value2 = value

    def do_nothing(self):
        """Do something."""


class GrandchildState2(ChildState2):
    """A grandchild state fixture."""

    @rx.var
    def cached(self) -> str:
        """A cached var.

        Returns:
            The value.
        """
        return self.value


class GrandchildState3(ChildState3):
    """A great grandchild state fixture."""

    @rx.var(cache=False)
    def computed(self) -> str:
        """A computed var.

        Returns:
            The value.
        """
        return self.value


class DateTimeState(BaseState):
    """A State with some datetime fields."""

    d: datetime.date = datetime.date.fromisoformat("1989-11-09")
    dt: datetime.datetime = datetime.datetime.fromisoformat("1989-11-09T18:53:00+01:00")
    t: datetime.time = datetime.time.fromisoformat("18:53:00+01:00")
    td: datetime.timedelta = datetime.timedelta(days=11, minutes=11)


@pytest.fixture
def test_state() -> TestState:
    """A state.

    Returns:
        A test state.
    """
    return TestState()  # pyright: ignore [reportCallIssue]


@pytest.mark.parametrize("method", ["dict", "get_delta"])
def test_router_cookies_not_sent_to_frontend(test_state: TestState, method: str):
    """Initial state and deltas omit cookies while preserving server access.

    Args:
        test_state: A state.
        method: The state serialization entry point.
    """
    test_state.router = RouterData.from_router_data({
        RouteVar.HEADERS: {"cookie": "session=secret", "user-agent": "browser"},
    })

    payload = json.loads(json_dumps(getattr(test_state, method)()))
    headers = payload[test_state.get_full_name()]["rx_router_headers" + FIELD_MARKER]

    assert "cookie" not in headers
    assert headers["raw_headers"] == {"user-agent": "browser"}
    assert "secret" not in json_dumps(payload)
    assert test_state.router.headers.cookie == "session=secret"


def test_load_events_do_not_copy_router_data(app_module_mock):
    """On-load events leave routing in the server context without copying headers.

    Args:
        app_module_mock: The mock module holding the app.
    """
    app = app_module_mock.app = App(_state=State)
    script = rx.call_script("window.loaded = true")
    app.add_page(
        lambda: "hello",
        route="/",
        on_load=[script, TestState.set_num1(1)],
    )
    router_data: dict[str, Any] = {
        RouteVar.PATH: "/",
        RouteVar.ORIGIN: "https://example.com/",
        RouteVar.QUERY: {"name": "test"},
        RouteVar.HEADERS: {"cookie": "session=secret", "user-agent": "browser"},
    }
    state = State(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    state.router_data = router_data
    state.router = RouterData.from_router_data(router_data)
    load_events = _load_events_for_page(state)
    assert load_events is not None
    assert len(load_events) == 3
    frontend_event, backend_event, _ = load_events
    assert isinstance(frontend_event, Event)
    assert isinstance(backend_event, Event)
    assert frontend_event.router_data == {}
    assert backend_event.router_data == {}
    payload = json.loads(json_dumps(StateUpdate(events=[frontend_event])))

    assert "secret" not in json_dumps(payload)
    assert payload["events"][0]["payload"] == Event.from_event_type(script)[0].payload
    assert state.router_data is router_data
    assert router_data[RouteVar.HEADERS]["cookie"] == "session=secret"


@pytest.fixture
def child_state(test_state) -> ChildState:
    """A child state.

    Args:
        test_state: A test state.

    Returns:
        A test child state.
    """
    child_state = test_state.get_substate([ChildState.get_name()])
    assert child_state is not None
    return child_state


@pytest.fixture
def child_state2(test_state) -> ChildState2:
    """A second child state.

    Args:
        test_state: A test state.

    Returns:
        A second test child state.
    """
    child_state2 = test_state.get_substate([ChildState2.get_name()])
    assert child_state2 is not None
    return child_state2


@pytest.fixture
def grandchild_state(child_state) -> GrandchildState:
    """A state.

    Args:
        child_state: A child state.

    Returns:
        A test state.
    """
    grandchild_state = child_state.get_substate([GrandchildState.get_name()])
    assert grandchild_state is not None
    return grandchild_state


def test_base_class_vars(test_state):
    """Test that the class vars are set correctly.

    Args:
        test_state: A state.
    """
    fields = test_state.get_fields()
    cls = type(test_state)

    for field_name, f in fields.items():
        if f._backend or f._owner is not cls:
            continue
        prop = getattr(cls, field_name)
        assert isinstance(prop, Var)
        assert prop._js_expr.split(".")[-1] == field_name + FIELD_MARKER

    assert cls.num1._var_type is int
    assert cls.num2._var_type is float
    assert cls.key._var_type is str


def test_computed_class_var(test_state):
    """Test that the class computed vars are set correctly.

    Args:
        test_state: A state.
    """
    cls = type(test_state)
    vars = [(prop._js_expr, prop._var_type) for prop in cls.computed_vars.values()]
    assert ("sum" + FIELD_MARKER, float) in vars
    assert ("upper" + FIELD_MARKER, str) in vars


def test_class_vars(test_state):
    """Test that the class vars are set correctly.

    Args:
        test_state: A state.
    """
    cls = type(test_state)
    assert cls.vars.keys() == {
        constants.ROUTER,
        *constants.ROUTER_VARS,
        "num1",
        "num2",
        "key",
        "map_key",
        "array",
        "mapping",
        "obj",
        "complex",
        "sum",
        "upper",
        "fig",
        "dt",
        "asynctest",
        "mixin",
    }


def test_event_handlers(test_state):
    """Test that event handler is set correctly.

    Args:
        test_state: A state.
    """
    expected_keys = (
        "do_something",
        "set_num1",
        "set_num2",
    )

    cls = type(test_state)
    assert all(key in cls.event_handlers for key in expected_keys)


def test_default_value(test_state: TestState):
    """Test that the default value of a var is correct.

    Args:
        test_state: A state.
    """
    assert test_state.num1 == 0
    assert math.isclose(test_state.num2, 3.15)
    assert test_state.key == ""
    assert math.isclose(test_state.sum, 3.15)
    assert test_state.upper == ""
    assert test_state._backend == 0
    assert test_state.mixin == "mixin_value"
    assert test_state._mixin_backend == 10
    assert test_state.array == [1, 2, 3.15]


def test_computed_vars(test_state):
    """Test that the computed var is computed correctly.

    Args:
        test_state: A state.
    """
    test_state.num1 = 1
    test_state.num2 = 4
    assert test_state.sum == 5
    test_state.key = "hello world"
    assert test_state.upper == "HELLO WORLD"


def test_dict(test_state: TestState):
    """Test that the dict representation of a state is correct.

    Args:
        test_state: A state.
    """
    substates = {
        test_state.get_full_name(),
        ChildState.get_full_name(),
        GrandchildState.get_full_name(),
        ChildState2.get_full_name(),
        GrandchildState2.get_full_name(),
        ChildState3.get_full_name(),
        GrandchildState3.get_full_name(),
    }
    test_state_dict = test_state.dict()
    assert set(test_state_dict) == substates
    # Only vars with a backing field are serialized; `router` is a switchboard
    # over the per-field router vars and has no field of its own.
    assert set(test_state_dict[test_state.get_name()]) == {
        var + FIELD_MARKER for var in (*test_state.base_vars, *test_state.computed_vars)
    }
    assert set(test_state.dict(include_computed=False)[test_state.get_name()]) == {
        var + FIELD_MARKER for var in test_state.base_vars
    }


def test_class_indexing_with_vars():
    """Test that we can index into a state var with another var."""
    prop = TestState.array[TestState.num1]  # pyright: ignore [reportCallIssue, reportArgumentType]
    assert (
        str(prop)
        == f"{TestState.get_name()}.array{FIELD_MARKER}?.at?.({TestState.get_name()}.num1{FIELD_MARKER})"
    )

    prop = TestState.mapping["a"][TestState.num1]  # pyright: ignore [reportCallIssue, reportArgumentType]
    assert (
        str(prop)
        == f'{TestState.get_name()}.mapping{FIELD_MARKER}?.["a"]?.at?.({TestState.get_name()}.num1{FIELD_MARKER})'
    )

    prop = TestState.mapping[TestState.map_key]
    assert (
        str(prop)
        == f"{TestState.get_name()}.mapping{FIELD_MARKER}?.[{TestState.get_name()}.map_key{FIELD_MARKER}]"
    )


def test_class_attributes():
    """Test that we can get class attributes."""
    prop = TestState.obj.prop1
    assert str(prop) == f'{TestState.get_name()}.obj{FIELD_MARKER}?.["prop1"]'

    prop = TestState.complex[1].prop1
    assert str(prop) == f'{TestState.get_name()}.complex{FIELD_MARKER}?.[1]?.["prop1"]'


def test_get_parent_state():
    """Test getting the parent state."""
    assert TestState.get_parent_state() is None
    assert ChildState.get_parent_state() == TestState
    assert ChildState2.get_parent_state() == TestState
    assert GrandchildState.get_parent_state() == ChildState


def test_state_names_remain_cached_for_large_apps(mocker: MockerFixture):
    """Walking more than 128 states must not evict their immutable class names.

    Args:
        mocker: The mock fixture.
    """
    states = [
        type(f"CachedNameState{i}", (BaseState,), {"__module__": __name__})
        for i in range(200)
    ]
    names = [state.get_full_name() for state in states]
    snake_case = mocker.patch(
        "reflex.state.format.to_snake_case", wraps=format.to_snake_case
    )

    assert [state.get_full_name() for state in states] == names
    snake_case.assert_not_called()


def test_substate_does_not_read_metadata_its_parent_cached():
    """A substate defined after its parent cached its metadata computes its own."""
    parent = type("CachedMetaParentState", (BaseState,), {"__module__": __name__})
    parent_name = parent.get_name()
    parent_full_name = parent.get_full_name()
    assert parent.get_parent_state() is None
    assert parent.get_root_state() is parent

    child = type("CachedMetaChildState", (parent,), {"__module__": __name__})

    assert child.get_name() != parent_name
    assert child.get_full_name() == f"{parent_full_name}.{child.get_name()}"
    assert child.get_parent_state() is parent
    assert child.get_root_state() is parent


def test_get_substates():
    """Test getting the substates."""
    assert TestState.get_substates() == {ChildState, ChildState2, ChildState3}
    assert ChildState.get_substates() == {GrandchildState}
    assert ChildState2.get_substates() == {GrandchildState2}
    assert GrandchildState.get_substates() == set()
    assert GrandchildState2.get_substates() == set()


def test_get_name():
    """Test getting the name of a state."""
    assert TestState.get_name() == "tests___units___test_state____test_state"
    assert ChildState.get_name() == "tests___units___test_state____child_state"
    assert ChildState2.get_name() == "tests___units___test_state____child_state2"
    assert (
        GrandchildState.get_name() == "tests___units___test_state____grandchild_state"
    )


def test_get_full_name():
    """Test getting the full name."""
    assert TestState.get_full_name() == "tests___units___test_state____test_state"
    assert (
        ChildState.get_full_name()
        == "tests___units___test_state____test_state.tests___units___test_state____child_state"
    )
    assert (
        ChildState2.get_full_name()
        == "tests___units___test_state____test_state.tests___units___test_state____child_state2"
    )
    assert (
        GrandchildState.get_full_name()
        == "tests___units___test_state____test_state.tests___units___test_state____child_state.tests___units___test_state____grandchild_state"
    )


def test_get_class_substate():
    """Test getting the substate of a class."""
    assert TestState.get_class_substate((ChildState.get_name(),)) == ChildState
    assert TestState.get_class_substate((ChildState2.get_name(),)) == ChildState2
    assert (
        ChildState.get_class_substate((GrandchildState.get_name(),)) == GrandchildState
    )
    assert (
        TestState.get_class_substate((
            ChildState.get_name(),
            GrandchildState.get_name(),
        ))
        == GrandchildState
    )
    with pytest.raises(ValueError):
        TestState.get_class_substate(("invalid_child",))
    with pytest.raises(ValueError):
        TestState.get_class_substate((
            ChildState.get_name(),
            "invalid_child",
        ))


def test_get_class_var():
    """Test getting the var of a class."""
    assert TestState.get_class_var(("num1",)).equals(TestState.num1)
    assert TestState.get_class_var(("num2",)).equals(TestState.num2)
    assert ChildState.get_class_var(("value",)).equals(ChildState.value)
    assert GrandchildState.get_class_var(("value2",)).equals(GrandchildState.value2)
    assert TestState.get_class_var((ChildState.get_name(), "value")).equals(
        ChildState.value
    )
    assert TestState.get_class_var((
        ChildState.get_name(),
        GrandchildState.get_name(),
        "value2",
    )).equals(
        GrandchildState.value2,
    )
    assert ChildState.get_class_var((GrandchildState.get_name(), "value2")).equals(
        GrandchildState.value2,
    )
    with pytest.raises(ValueError):
        TestState.get_class_var(("invalid_var",))
    with pytest.raises(ValueError):
        TestState.get_class_var((
            ChildState.get_name(),
            "invalid_var",
        ))


def test_set_parent_and_substates(test_state, child_state, grandchild_state):
    """Test setting the parent and substates.

    Args:
        test_state: A state.
        child_state: A child state.
        grandchild_state: A grandchild state.
    """
    assert len(test_state.substates) == 3
    assert set(test_state.substates) == {
        ChildState.get_name(),
        ChildState2.get_name(),
        ChildState3.get_name(),
    }

    assert child_state.parent_state == test_state
    assert len(child_state.substates) == 1
    assert set(child_state.substates) == {GrandchildState.get_name()}

    assert grandchild_state.parent_state == child_state
    assert len(grandchild_state.substates) == 0


def test_get_child_attribute(test_state, child_state, child_state2, grandchild_state):
    """Test getting the attribute of a state.

    Args:
        test_state: A state.
        child_state: A child state.
        child_state2: A child state.
        grandchild_state: A grandchild state.
    """
    assert test_state.num1 == 0
    assert child_state.value == ""
    assert child_state2.value == ""
    assert child_state.count == 23
    assert grandchild_state.value2 == ""
    with pytest.raises(AttributeError):
        test_state.invalid
    with pytest.raises(AttributeError):
        test_state.child_state.invalid
    with pytest.raises(AttributeError):
        test_state.child_state.grandchild_state.invalid


def test_set_child_attribute(test_state, child_state, grandchild_state):
    """Test setting the attribute of a state.

    Args:
        test_state: A state.
        child_state: A child state.
        grandchild_state: A grandchild state.
    """
    test_state.num1 = 10
    assert test_state.num1 == 10
    assert child_state.num1 == 10
    assert grandchild_state.num1 == 10

    grandchild_state.num1 = 5
    assert test_state.num1 == 5
    assert child_state.num1 == 5
    assert grandchild_state.num1 == 5

    child_state.value = "test"
    assert child_state.value == "test"
    assert grandchild_state.value == "test"

    grandchild_state.value = "test2"
    assert child_state.value == "test2"
    assert grandchild_state.value == "test2"

    grandchild_state.value2 = "test3"
    assert grandchild_state.value2 == "test3"


def test_get_substate(test_state, child_state, child_state2, grandchild_state):
    """Test getting the substate of a state.

    Args:
        test_state: A state.
        child_state: A child state.
        child_state2: A child state.
        grandchild_state: A grandchild state.
    """
    assert test_state.get_substate((ChildState.get_name(),)) == child_state
    assert test_state.get_substate((ChildState2.get_name(),)) == child_state2
    assert (
        test_state.get_substate((ChildState.get_name(), GrandchildState.get_name()))
        == grandchild_state
    )
    assert child_state.get_substate((GrandchildState.get_name(),)) == grandchild_state
    with pytest.raises(ValueError):
        test_state.get_substate(("invalid",))
    with pytest.raises(ValueError):
        test_state.get_substate((ChildState.get_name(), "invalid"))
    with pytest.raises(ValueError):
        test_state.get_substate((
            ChildState.get_name(),
            GrandchildState.get_name(),
            "invalid",
        ))


def test_set_dirty_var(test_state):
    """Test changing state vars marks the value as dirty.

    Args:
        test_state: A state.
    """
    # Initially there should be no dirty vars.
    assert test_state.dirty_vars == set()

    # Setting a var should mark it as dirty.
    test_state.num1 = 1
    assert test_state.dirty_vars == {"num1", "sum"}

    # Setting another var should mark it as dirty.
    test_state.num2 = 2
    assert test_state.dirty_vars == {"num1", "num2", "sum"}

    # Cleaning the state should remove all dirty vars.
    test_state._clean()
    assert test_state.dirty_vars == set()


def test_set_dirty_substate(
    test_state: TestState,
    child_state: ChildState,
    child_state2: ChildState2,
    grandchild_state: GrandchildState,
):
    """Test changing substate vars marks the value as dirty.

    Args:
        test_state: A state.
        child_state: A child state.
        child_state2: A child state.
        grandchild_state: A grandchild state.
    """
    # Initially there should be no dirty vars.
    assert test_state.dirty_vars == set()
    assert child_state.dirty_vars == set()
    assert child_state2.dirty_vars == set()
    assert grandchild_state.dirty_vars == set()

    # Setting a var should mark it as dirty.
    child_state.value = "test"
    assert child_state.dirty_vars == {"value"}
    assert test_state.dirty_substates == {ChildState.get_name()}
    assert child_state.dirty_substates == set()

    # Cleaning the parent state should remove the dirty substate.
    test_state._clean()
    assert test_state.dirty_substates == set()
    assert child_state.dirty_vars == set()

    # Setting a var on the grandchild should bubble up.
    grandchild_state.value2 = "test2"
    assert child_state.dirty_substates == {GrandchildState.get_name()}
    assert test_state.dirty_substates == {ChildState.get_name()}

    # Cleaning the middle state should keep the parent state dirty.
    child_state._clean()
    assert test_state.dirty_substates == {ChildState.get_name()}
    assert child_state.dirty_substates == set()
    assert grandchild_state.dirty_vars == set()


def test_reset(test_state: TestState, child_state: ChildState):
    """Test resetting the state.

    Args:
        test_state: A state.
        child_state: A child state.
    """
    # Set some values.
    test_state.num1 = 1
    test_state.num2 = 2
    test_state._backend = 3
    child_state.value = "test"

    # Reset the state.
    test_state.reset()

    # The values should be reset.
    assert test_state.num1 == 0
    assert math.isclose(test_state.num2, 3.15)
    assert test_state._backend == 0
    assert child_state.value == ""

    expected_dirty_vars = {
        "num1",
        "num2",
        "obj",
        "upper",
        "complex",
        "fig",
        "key",
        "sum",
        "array",
        "map_key",
        "mapping",
        "dt",
        "_backend",
        "mixin",
        "_mixin_backend",
        "asynctest",
    }

    # The dirty vars should be reset.
    assert test_state.dirty_vars == expected_dirty_vars
    assert child_state.dirty_vars == {"count", "value"}

    # The dirty substates should be reset.
    assert test_state.dirty_substates == {
        ChildState.get_name(),
        ChildState2.get_name(),
        ChildState3.get_name(),
    }


def test_reset_does_not_reset_inherited_backend_vars(
    test_state: TestState, child_state: ChildState
):
    """Test that reset() does not reset backend vars from parent states.

    This is a regression test for the issue where calling reset() on a child state
    would also reset backend vars that are inherited from the parent state, which
    breaks SharedState linkage when an unrelated state calls reset().

    Args:
        test_state: A state with backend vars.
        child_state: A child state inheriting from test_state.
    """
    # Set a backend var on the parent state to a non-default value
    original_backend_value = 42
    test_state._backend = original_backend_value

    # Verify it's been changed
    assert test_state._backend == original_backend_value

    # Reset only the child state
    child_state.reset()

    # The parent state's backend vars should NOT be reset
    # (they should retain their modified value)
    assert test_state._backend == original_backend_value

    # Now verify that resetting the parent state DOES reset its own backend vars
    test_state.reset()
    assert test_state._backend == 0  # Reset to default


def test_backend_vars_does_not_include_inherited(
    test_state: TestState, child_state: ChildState
):
    """Test that an inherited backend var is stored only on the parent instance.

    Args:
        test_state: A state with backend vars.
        child_state: A child state inheriting from test_state.
    """
    # ChildState inherits _backend from TestState, which stores it.
    assert ChildState.get_fields()["_backend"]._owner is TestState
    child_state._backend = 5
    assert test_state.__dict__["_backend"] == 5
    assert "_backend" not in child_state.__dict__


def test_setting_inherited_backend_var_does_not_mark_child_touched(
    test_state: TestState, child_state: ChildState
):
    """Test that setting a parent's backend var through a child doesn't mark child as touched.

    When a backend var from a parent state is modified through a child state instance,
    only the parent should be marked as touched, not the child.

    Args:
        test_state: A state with backend vars.
        child_state: A child state inheriting from test_state.
    """
    # Initially neither should be touched
    assert not test_state._was_touched
    assert not child_state._was_touched

    # Modify an inherited backend var through the child: the field is bound
    # to the parent, which stores it.
    child_state._backend = 99

    parent_touched = test_state._was_touched
    child_touched = child_state._was_touched

    # The parent should be marked as touched (the var belongs to it)
    assert parent_touched

    # But the child should NOT be marked as touched
    # (the var doesn't belong to the child, it belongs to the parent)
    assert not child_touched


@pytest.mark.asyncio
async def test_process_event_simple(
    token: str,
    mock_base_state_event_processor: BaseStateEventProcessor,
    emitted_deltas: list,
):
    """Test processing an event.

    Args:
        token: A token.
        mock_base_state_event_processor: The event processor.
        emitted_deltas: List to capture emitted deltas.
    """
    event = Event(
        name=f"{TestState.get_full_name()}.set_num1",
        payload={"value": 69},
    )
    async with mock_base_state_event_processor as processor:
        await processor.enqueue(token, event)
    # The delta should contain the changes, including computed vars.
    assert emitted_deltas == [
        (
            token,
            {
                TestState.get_full_name(): {
                    "num1" + FIELD_MARKER: 69,
                    "sum" + FIELD_MARKER: 72.15,
                },
                GrandchildState3.get_full_name(): {"computed" + FIELD_MARKER: ""},
            },
        )
    ]


@pytest.mark.asyncio
async def test_process_event_substate(
    token: str,
    mock_base_state_event_processor: BaseStateEventProcessor,
    emitted_deltas: list,
):
    """Test processing an event on a substate.

    Args:
        token: A token.
        mock_base_state_event_processor: The event processor.
        emitted_deltas: List to capture emitted deltas.
    """
    # Events should bubble down to the substate.
    event = Event(
        name=f"{ChildState.get_full_name()}.change_both",
        payload={"value": "hi", "count": 12},
    )
    async with mock_base_state_event_processor as processor:
        await processor.enqueue(token, event)
    assert emitted_deltas == [
        (
            token,
            {
                ChildState.get_full_name(): {
                    "value" + FIELD_MARKER: "HI",
                    "count" + FIELD_MARKER: 24,
                },
                GrandchildState3.get_full_name(): {"computed" + FIELD_MARKER: ""},
            },
        )
    ]
    emitted_deltas.clear()

    # Test with the grandchild state.
    event = Event(
        name=f"{GrandchildState.get_full_name()}.set_value2",
        payload={"value": "new"},
    )
    async with mock_base_state_event_processor as processor:
        await processor.enqueue(token, event)
    # GrandchildState3.computed is uncached, but its value is unchanged since the
    # previous delta, so it is not sent again.
    assert emitted_deltas == [
        (
            token,
            {GrandchildState.get_full_name(): {"value2" + FIELD_MARKER: "new"}},
        )
    ]


@pytest.mark.asyncio
async def test_process_event_generator(
    token: str,
    mock_base_state_event_processor: BaseStateEventProcessor,
    emitted_deltas: list,
):
    """Test event handlers that generate multiple updates.

    Args:
        token: A token.
        mock_base_state_event_processor: The event processor.
        emitted_deltas: List to capture emitted deltas.
    """
    event = Event(
        name=f"{GenState.get_full_name()}.go",
        payload={"c": 5},
    )
    async with mock_base_state_event_processor as processor:
        await processor.enqueue(token, event)
    # Generator yields 5 deltas (one per increment).
    assert len(emitted_deltas) == 5
    for count, (delta_token, delta) in enumerate(emitted_deltas, 1):
        assert delta_token == token
        assert delta == {
            GenState.get_full_name(): {"value" + FIELD_MARKER: count},
        }


def test_get_client_token(test_state, router_data):
    """Test that the token obtained from the router_data is correct.

    Args:
        test_state: The test state.
        router_data: The router data fixture.
    """
    test_state.router = RouterData.from_router_data(router_data)
    assert (
        test_state.router.session.client_token == "b181904c-3953-4a79-dc18-ae9518c22f05"
    )


def test_get_sid(test_state, router_data):
    """Test getting session id.

    Args:
        test_state: A state.
        router_data: The router data fixture.
    """
    test_state.router = RouterData.from_router_data(router_data)
    assert test_state.router.session.session_id == "9fpxSzPb9aFMb4wFAAAH"


def test_get_headers(
    test_state: TestState,
    router_data: dict[str, str | dict],
    router_data_headers: dict[str, str],
):
    """Test getting client headers.

    Args:
        test_state: A state.
        router_data: The router data fixture.
        router_data_headers: The expected headers.
    """
    print(router_data_headers)
    test_state.router = RouterData.from_router_data(router_data)
    print(test_state.router.headers)
    assert test_state.router.headers == HeaderData(
        **{format.to_snake_case(k): v for k, v in router_data_headers.items()},
        raw_headers=_FrozenDictStrStr(**router_data_headers),
    )


def test_get_client_ip(test_state, router_data):
    """Test getting client IP.

    Args:
        test_state: A state.
        router_data: The router data fixture.
    """
    test_state.router = RouterData.from_router_data(router_data)
    assert test_state.router.session.client_ip == "127.0.0.1"


def test_get_backend_url(test_state, router_data):
    """Test getting the backend url the client reported at connect.

    Args:
        test_state: A state.
        router_data: The router data fixture.
    """
    test_state.router = RouterData.from_router_data(router_data)
    assert test_state.router.session.backend_url == "http://localhost:8000/"


def test_get_current_page(test_state):
    assert test_state.router._page.path == ""

    route = "mypage/subpage"
    test_state.router = RouterData.from_router_data({RouteVar.PATH: route})
    assert test_state.router._page.path == route


def test_get_query_params(test_state):
    assert test_state.router._page.params == {}

    params = {"p1": "a", "p2": "b"}
    test_state.router = RouterData.from_router_data({RouteVar.QUERY: params})
    assert dict(test_state.router._page.params) == params


def test_add_var():
    class DynamicState(BaseState):
        pass

    ds1 = DynamicState()
    assert "dynamic_int" not in ds1.__dict__
    assert not hasattr(ds1, "dynamic_int")
    ds1.add_var("dynamic_int", int, 42)
    # Existing and new instances get the default
    assert ds1.dynamic_int == 42  # pyright: ignore [reportAttributeAccessIssue]
    assert DynamicState().dynamic_int == 42  # pyright: ignore[reportAttributeAccessIssue]
    assert isinstance(DynamicState.dynamic_int, Var)  # pyright: ignore [reportAttributeAccessIssue]

    ds1.add_var("dynamic_list", list[int], [5, 10])
    assert ds1.dynamic_list == [5, 10]  # pyright: ignore [reportAttributeAccessIssue]
    ds2 = DynamicState()
    assert ds2.dynamic_list == [5, 10]  # pyright: ignore[reportAttributeAccessIssue]
    ds2.dynamic_list.append(15)  # pyright: ignore[reportAttributeAccessIssue]
    assert ds2.dynamic_list == [5, 10, 15]  # pyright: ignore[reportAttributeAccessIssue]
    assert DynamicState().dynamic_list == [5, 10]  # pyright: ignore[reportAttributeAccessIssue]

    ds1.add_var("dynamic_dict", dict[str, int], {"k1": 5, "k2": 10})
    assert ds1.dynamic_dict == {"k1": 5, "k2": 10}  # pyright: ignore [reportAttributeAccessIssue]
    assert ds2.dynamic_dict == {"k1": 5, "k2": 10}  # pyright: ignore [reportAttributeAccessIssue]
    assert DynamicState().dynamic_dict == {"k1": 5, "k2": 10}  # pyright: ignore[reportAttributeAccessIssue]


class InterdependentState(BaseState):
    """A state with 3 vars and 3 computed vars.

    x: a variable that no computed var depends on
    v1: a variable that one computed var directly depends on
    _v2: a backend variable that one computed var directly depends on

    v1x2: a computed var that depends on v1
    v2x2: a computed var that depends on backend var _v2
    v1x2x2: a computed var that depends on computed var v1x2
    """

    x: int = 0
    v1: int = 0
    _v2: int = 1

    @rx.var
    def v1x2(self) -> int:
        """Depends on var v1.

        Returns:
            Var v1 multiplied by 2
        """
        return self.v1 * 2

    @rx.var
    def v2x2(self) -> int:
        """Depends on backend var _v2.

        Returns:
            backend var _v2 multiplied by 2
        """
        return self._v2 * 2

    @rx.var(backend=True)
    def v2x2_backend(self) -> int:
        """Depends on backend var _v2.

        Returns:
            backend var _v2 multiplied by 2
        """
        return self._v2 * 2

    @rx.var
    def v1x2x2(self) -> int:
        """Depends on ComputedVar v1x2.

        Returns:
            ComputedVar v1x2 multiplied by 2
        """
        return self.v1x2 * 2

    @rx.var
    def _v3(self) -> int:
        """Depends on backend var _v2.

        Returns:
            The value of the backend variable.
        """
        return self._v2

    @rx.var
    def v3x2(self) -> int:
        """Depends on ComputedVar _v3.

        Returns:
            ComputedVar _v3 multiplied by 2
        """
        return self._v3 * 2


@pytest.fixture
def interdependent_state() -> BaseState:
    """A state with varying dependency between vars.

    Returns:
        instance of InterdependentState
    """
    s = InterdependentState()
    s.dict()  # prime initial relationships by accessing all ComputedVars
    return s


def test_interdependent_state_initial_dict() -> None:
    s = InterdependentState()
    state_name = s.get_name()
    d = s.dict(initial=True)[state_name]
    for router_var in constants.ROUTER_VARS:
        d.pop(router_var + FIELD_MARKER)
    assert d == {
        "x" + FIELD_MARKER: 0,
        "v1" + FIELD_MARKER: 0,
        "v1x2" + FIELD_MARKER: 0,
        "v2x2" + FIELD_MARKER: 2,
        "v1x2x2" + FIELD_MARKER: 0,
        "v3x2" + FIELD_MARKER: 2,
    }


class InitialValueDependencyState(BaseState):
    """A state whose computed vars read computed vars that have an initial value."""

    getter_calls: ClassVar[list[str]] = []

    @rx.var(initial_value=10)
    def cached_source(self) -> int:
        """A cached computed var with an initial value.

        Returns:
            The runtime value.
        """
        self.getter_calls.append("cached_source")
        return 1

    @rx.var(initial_value=20, cache=False)
    def uncached_source(self) -> int:
        """An uncached computed var with an initial value.

        Returns:
            The runtime value.
        """
        self.getter_calls.append("uncached_source")
        return 2

    @rx.var
    def no_initial_source(self) -> int:
        """A computed var without an initial value, reading one that has it.

        Returns:
            The cached source plus 100.
        """
        self.getter_calls.append("no_initial_source")
        return self.cached_source + 100

    @rx.var(cache=False)
    def uncached_no_initial_source(self) -> int:
        """An uncached computed var without an initial value, reading one that has it.

        Returns:
            The uncached source plus 1000.
        """
        self.getter_calls.append("uncached_no_initial_source")
        return self.uncached_source + 1000

    @rx.var
    def total(self) -> int:
        """Depends on every source.

        Returns:
            The sum of the sources.
        """
        return (
            self.cached_source
            + self.uncached_source
            + self.no_initial_source
            + self.uncached_no_initial_source
        )


class InitialValueDependencyChildState(InitialValueDependencyState):
    """A substate reading its parent's computed vars that have an initial value."""

    @rx.var
    def child_total(self) -> int:
        """Depends on the inherited sources.

        Returns:
            The sum of the inherited sources.
        """
        return (
            self.cached_source
            + self.uncached_source
            + self.no_initial_source
            + self.uncached_no_initial_source
        )


def test_initial_dict_uses_initial_value_of_computed_var_dependencies() -> None:
    """A computed var read by another one yields its initial value in the initial dict.

    The getter of a computed var with an initial value does not run while the
    initial dict is built, and one without an initial value, cached or not, runs
    once per build, even when a substate reads it too.
    Nothing computed from initial values is cached on the state: a regular read
    afterwards runs the getters.
    """
    InitialValueDependencyState.getter_calls.clear()
    s = InitialValueDependencyState()
    child = s.substates[InitialValueDependencyChildState.get_name()]
    assert isinstance(child, InitialValueDependencyChildState)
    d = s.dict(initial=True)
    parent_vars = d[InitialValueDependencyState.get_full_name()]
    for router_var in constants.ROUTER_VARS:
        parent_vars.pop(router_var + FIELD_MARKER)
    assert d == {
        InitialValueDependencyState.get_full_name(): {
            "cached_source" + FIELD_MARKER: 10,
            "uncached_source" + FIELD_MARKER: 20,
            "no_initial_source" + FIELD_MARKER: 110,
            "uncached_no_initial_source" + FIELD_MARKER: 1020,
            "total" + FIELD_MARKER: 1160,
        },
        InitialValueDependencyChildState.get_full_name(): {
            "child_total" + FIELD_MARKER: 1160,
        },
    }
    assert InitialValueDependencyState.getter_calls == [
        "no_initial_source",
        "uncached_no_initial_source",
    ]
    InitialValueDependencyState.getter_calls.clear()

    assert s.total == 1106
    assert child.child_total == 1106
    assert InitialValueDependencyState.getter_calls == [
        "cached_source",
        "uncached_source",
        "no_initial_source",
        "uncached_no_initial_source",
        "uncached_source",
        "uncached_source",
        "uncached_no_initial_source",
        "uncached_source",
    ]
    d = s.dict()
    parent_vars = d[InitialValueDependencyState.get_full_name()]
    for router_var in constants.ROUTER_VARS:
        parent_vars.pop(router_var + FIELD_MARKER)
    assert d == {
        InitialValueDependencyState.get_full_name(): {
            "cached_source" + FIELD_MARKER: 1,
            "uncached_source" + FIELD_MARKER: 2,
            "no_initial_source" + FIELD_MARKER: 101,
            "uncached_no_initial_source" + FIELD_MARKER: 1002,
            "total" + FIELD_MARKER: 1106,
        },
        InitialValueDependencyChildState.get_full_name(): {
            "child_total" + FIELD_MARKER: 1106,
        },
    }


class AsyncInitialValueDependencyState(BaseState):
    """A state whose async computed vars read computed vars that have an initial value."""

    getter_calls: ClassVar[list[str]] = []

    @rx.var(initial_value=10)
    async def async_source(self) -> int:
        """An async computed var with an initial value.

        Returns:
            The runtime value.
        """
        self.getter_calls.append("async_source")
        return 1

    @rx.var(initial_value=20)
    def sync_source(self) -> int:
        """A computed var with an initial value.

        Returns:
            The runtime value.
        """
        self.getter_calls.append("sync_source")
        return 2

    @rx.var
    async def async_no_initial(self) -> int:
        """An async computed var without an initial value, reading both sources.

        Returns:
            The sum of the sources plus 100.
        """
        self.getter_calls.append("async_no_initial")
        return await self.async_source + self.sync_source + 100

    @rx.var
    async def async_total(self) -> int:
        """Reads the async computed vars.

        Returns:
            The sum of the async computed vars.
        """
        self.getter_calls.append("async_total")
        return await self.async_no_initial + await self.async_source


@pytest.mark.parametrize("collect_errors", [False, True])
async def test_initial_dict_async_computed_vars_use_initial_value_of_dependencies(
    collect_errors: bool,
) -> None:
    """Async computed vars read initial values in the initial dict as sync ones do.

    Each getter without an initial value runs once per build, even though the
    dict and another getter both await it, and nothing it computes is cached.
    Hydration builds the same dict while it collects the errors of raising
    vars, which defers each async getter until the dict is resolved.

    Args:
        collect_errors: Whether errors of raising vars are collected, as in hydration.
    """
    AsyncInitialValueDependencyState.getter_calls.clear()
    s = AsyncInitialValueDependencyState()
    errors: list[Exception] = []
    token = _snapshot_errors.set(errors if collect_errors else None)
    try:
        d = await _resolve_delta(s.dict(initial=True))
    finally:
        _snapshot_errors.reset(token)
    assert errors == []
    state_vars = d[AsyncInitialValueDependencyState.get_full_name()]
    for router_var in constants.ROUTER_VARS:
        state_vars.pop(router_var + FIELD_MARKER)
    assert d == {
        AsyncInitialValueDependencyState.get_full_name(): {
            "async_source" + FIELD_MARKER: 10,
            "sync_source" + FIELD_MARKER: 20,
            "async_no_initial" + FIELD_MARKER: 130,
            "async_total" + FIELD_MARKER: 140,
        },
    }
    assert sorted(AsyncInitialValueDependencyState.getter_calls) == [
        "async_no_initial",
        "async_total",
    ]
    AsyncInitialValueDependencyState.getter_calls.clear()

    assert await s.async_total == 104
    assert AsyncInitialValueDependencyState.getter_calls == [
        "async_total",
        "async_no_initial",
        "async_source",
        "sync_source",
    ]


class MutableInitialValueState(BaseState):
    """A state whose computed var mutates the initial values it reads."""

    @rx.var(initial_value=[])
    def cached_items(self) -> list[int]:
        """A cached computed var with a mutable initial value.

        Returns:
            The runtime value.
        """
        return [1]

    @rx.var(initial_value=[], cache=False)
    def uncached_items(self) -> list[int]:
        """An uncached computed var with a mutable initial value.

        Returns:
            The runtime value.
        """
        return [2]

    @rx.var
    def appended(self) -> list[int]:
        """Append to the values it reads, as is safe at runtime for fresh values.

        Returns:
            Both sources, each with an item appended, the cached one read again.
        """
        self.cached_items.append(3)
        more = self.uncached_items
        more.append(4)
        return self.cached_items + more


def test_initial_dict_does_not_share_mutable_initial_values() -> None:
    """A getter that mutates an initial value it reads does not change the default.

    Within one build, every read of a cached var yields the same copy, as reads of
    its cached value do at runtime.
    """
    for _ in range(2):
        d = MutableInitialValueState().dict(initial=True)
        state_vars = d[MutableInitialValueState.get_full_name()]
        for router_var in constants.ROUTER_VARS:
            state_vars.pop(router_var + FIELD_MARKER)
        assert d == {
            MutableInitialValueState.get_full_name(): {
                "cached_items" + FIELD_MARKER: [],
                "uncached_items" + FIELD_MARKER: [],
                "appended" + FIELD_MARKER: [3, 4],
            },
        }


class PlaceholderInitialValueState(BaseState):
    """A state whose computed var cannot handle the initial value it reads."""

    @rx.var(initial_value=None)
    def name(self) -> str:
        """A computed var whose initial value does not match its type.

        Returns:
            The runtime value.
        """
        return "bob"

    @rx.var
    def shout(self) -> str:
        """Upper-case the name.

        Returns:
            The name in upper case.
        """
        return self.name.upper()


def test_initial_dict_raises_when_a_getter_cannot_handle_an_initial_value() -> None:
    """The initial dict is built from the initial value, not the getter's value."""
    with pytest.raises(AttributeError) as err:
        PlaceholderInitialValueState().dict(initial=True)
    assert str(err.value) == "'NoneType' object has no attribute 'upper'"


def test_not_dirty_computed_var_from_var(
    interdependent_state: InterdependentState,
) -> None:
    """Set Var that no ComputedVar depends on, expect no recalculation.

    Args:
        interdependent_state: A state with varying Var dependencies.
    """
    interdependent_state.x = 5
    assert interdependent_state.get_delta() == {
        interdependent_state.get_full_name(): {"x" + FIELD_MARKER: 5},
    }


def test_mark_dirty_computed_vars_walks_chain_from_vars_with_dependents() -> None:
    """Only the names that have dependents start the invalidation, and it runs through the chain."""

    class ChainState(BaseState):
        a: int = 0
        b: int = 0

        @rx.var
        def from_a(self) -> int:
            return self.a

        @rx.var
        def from_from_a(self) -> int:
            return self.from_a + 1

        @rx.var
        def standalone(self) -> int:
            return self.b

    state = ChainState()
    assert (state.from_from_a, state.standalone) == (1, 0)
    state.dirty_vars.clear()

    # Neither name has a dependent: nothing to invalidate.
    state._mark_dirty_computed_vars(("b_unused", "from_from_a"))
    assert state.dirty_vars == set()

    # A name without a dependent does not stop the ones with.
    state._mark_dirty_computed_vars(iter(("b_unused", "a")))
    assert state.dirty_vars == {"from_a", "from_from_a"}
    cached = {
        name
        for name, cvar in ChainState.computed_vars.items()
        if cvar._cache_attr in vars(state)
    }
    assert cached == {"standalone"}

    # Without names, all the dirty vars are walked.
    assert state.from_from_a == 1
    state.dirty_vars.clear()
    state.dirty_vars.add("b")
    state._mark_dirty_computed_vars()
    assert state.dirty_vars == {"b", "standalone"}


def test_dirty_computed_var_from_var(interdependent_state: InterdependentState) -> None:
    """Set Var that ComputedVar depends on, expect recalculation.

    The other ComputedVar depends on the changed ComputedVar and should also be
    recalculated. No other ComputedVars should be recalculated.

    Args:
        interdependent_state: A state with varying Var dependencies.
    """
    interdependent_state.v1 = 1
    assert interdependent_state.get_delta() == {
        interdependent_state.get_full_name(): {
            "v1" + FIELD_MARKER: 1,
            "v1x2" + FIELD_MARKER: 2,
            "v1x2x2" + FIELD_MARKER: 4,
        },
    }


def test_dirty_computed_var_from_backend_var(
    interdependent_state: InterdependentState,
) -> None:
    """Set backend var that ComputedVar depends on, expect recalculation.

    Args:
        interdependent_state: A state with varying Var dependencies.
    """
    # Accessing ._v3 returns the immutable var it represents instead of the actual computed var
    # assert InterdependentState._v3._backend is True
    interdependent_state._v2 = 2
    assert interdependent_state.get_delta() == {
        interdependent_state.get_full_name(): {
            "v2x2" + FIELD_MARKER: 4,
            "v3x2" + FIELD_MARKER: 4,
        },
    }


def test_per_state_backend_var(interdependent_state: InterdependentState) -> None:
    """Set backend var on one instance, expect no affect in other instances.

    Args:
        interdependent_state: A state with varying Var dependencies.
    """
    s2 = InterdependentState()
    assert s2._v2 == interdependent_state._v2
    interdependent_state._v2 = 2
    assert s2._v2 != interdependent_state._v2
    s3 = InterdependentState()
    assert s3._v2 != interdependent_state._v2
    # both s2 and s3 should still have the default value
    assert s2._v2 == s3._v2
    # changing s2._v2 should not affect others
    s2._v2 = 4
    assert s2._v2 != interdependent_state._v2
    assert s2._v2 != s3._v2


def test_child_state():
    """Test that the child state computed vars can reference parent state vars."""

    class MainState(BaseState):
        v: int = 2

    class ChildState(MainState):
        @computed_var
        def rendered_var(self) -> int:
            return self.v

    ms = MainState()
    cs = ms.substates[ChildState.get_name()]
    assert ms.v == 2
    assert isinstance(cs, ChildState)
    assert cs.v == 2
    assert cs.rendered_var == 2


def test_conditional_computed_vars():
    """Test that computed vars can have conditionals."""

    class MainState(BaseState):
        flag: bool = False
        t1: str = "a"
        t2: str = "b"

        @computed_var
        def rendered_var(self) -> str:
            if self.flag:
                return self.t1
            return self.t2

    for name in ("flag", "t1", "t2"):
        assert MainState._var_dependencies[name] == {(MainState, "rendered_var")}
    assert MainState.computed_vars["rendered_var"]._deps(objclass=MainState) == {
        MainState.get_full_name(): {"flag", "t1", "t2"}
    }


def test_event_handlers_convert_to_fns(test_state, child_state):
    """Test that when the state is initialized, event handlers are converted to fns.

    Args:
        test_state: A state with event handlers.
        child_state: A child state with event handlers.
    """
    # The class instances should be event handlers.
    assert isinstance(TestState.do_something, EventHandler)
    assert isinstance(ChildState.change_both, EventHandler)

    # The object instances should be fns.
    test_state.do_something()

    child_state.change_both(value="goose", count=9)
    assert child_state.value == "GOOSE"
    assert child_state.count == 18


def test_event_handlers_call_other_handlers():
    """Test that event handlers can call other event handlers."""

    class MainState(BaseState):
        v: int = 0

        def set_v(self, v: int):
            self.v = v

        def set_v2(self, v: int):
            self.set_v(v)

    class SubState(MainState):
        def set_v3(self, v: int):
            self.set_v2(v)

    class SubSubState(SubState):
        def set_v4(self, v: int):
            self.set_v(v)

    ms = MainState()
    ms.set_v2(1)
    assert ms.v == 1

    # ensure handler can be called from substate
    sub_state = ms.substates[SubState.get_name()]
    assert isinstance(sub_state, SubState)
    sub_state.set_v3(2)
    assert ms.v == 2

    # ensure handler can be called from substate (referencing grandparent handler)
    sub_sub_state = ms.get_substate(tuple(SubSubState.get_full_name().split(".")))
    assert isinstance(sub_sub_state, SubSubState)
    sub_sub_state.set_v4(3)
    assert ms.v == 3


def test_computed_var_cached():
    """Test that a ComputedVar doesn't recalculate when accessed."""
    comp_v_calls = 0

    class ComputedState(BaseState):
        v: int = 0

        @rx.var
        def comp_v(self) -> int:
            nonlocal comp_v_calls
            comp_v_calls += 1
            return self.v

    cs = ComputedState()
    assert cs.dict()[cs.get_full_name()]["v" + FIELD_MARKER] == 0
    assert comp_v_calls == 1
    assert cs.dict()[cs.get_full_name()]["comp_v" + FIELD_MARKER] == 0
    assert comp_v_calls == 1
    assert cs.comp_v == 0
    assert comp_v_calls == 1
    cs.v = 1
    assert comp_v_calls == 1
    assert cs.comp_v == 1
    assert comp_v_calls == 2


async def test_computed_var_cached_depends_on_non_cached():
    """Test that a cached var is recalculated if it depends on non-cached ComputedVar."""

    class ComputedState(BaseState):
        v: int = 0

        @rx.var(cache=False)
        def no_cache_v(self) -> int:
            return self.v

        @rx.var
        def dep_v(self) -> int:
            return self.no_cache_v

        @rx.var
        def comp_v(self) -> int:
            return self.v

    cs = ComputedState()
    assert cs.dirty_vars == set()
    assert await cs._get_resolved_delta() == {
        cs.get_name(): {"no_cache_v" + FIELD_MARKER: 0, "dep_v" + FIELD_MARKER: 0}
    }
    cs._clean()
    assert cs.dirty_vars == set()
    # no_cache_v is recomputed, but the value is unchanged, so it is not resent.
    assert await cs._get_resolved_delta() == {
        cs.get_name(): {"dep_v" + FIELD_MARKER: 0}
    }
    cs._clean()
    assert cs.dirty_vars == set()
    cs.v = 1
    assert cs.dirty_vars == {"v", "comp_v", "dep_v", "no_cache_v"}
    assert await cs._get_resolved_delta() == {
        cs.get_name(): {
            "v" + FIELD_MARKER: 1,
            "no_cache_v" + FIELD_MARKER: 1,
            "dep_v" + FIELD_MARKER: 1,
            "comp_v" + FIELD_MARKER: 1,
        }
    }
    cs._clean()
    assert cs.dirty_vars == set()
    assert await cs._get_resolved_delta() == {
        cs.get_name(): {"dep_v" + FIELD_MARKER: 1}
    }
    cs._clean()
    assert cs.dirty_vars == set()
    assert await cs._get_resolved_delta() == {
        cs.get_name(): {"dep_v" + FIELD_MARKER: 1}
    }
    cs._clean()
    assert cs.dirty_vars == set()


async def test_uncached_computed_var_unchanged_omitted_from_delta():
    """An uncached var that recomputes to the same value is left out of the delta."""
    calls = 0

    class UncachedState(BaseState):
        v: int = 0

        @rx.var(cache=False)
        def no_cache_v(self) -> int:
            nonlocal calls
            calls += 1
            return self.v

    ucs = UncachedState()
    assert await ucs._get_resolved_delta() == {
        ucs.get_name(): {"no_cache_v" + FIELD_MARKER: 0}
    }
    assert calls == 1
    ucs._clean()

    # Still recomputed, but the unchanged value is not sent again.
    assert await ucs._get_resolved_delta() == {}
    assert calls == 2
    ucs._clean()

    ucs.v = 1
    assert await ucs._get_resolved_delta() == {
        ucs.get_name(): {"v" + FIELD_MARKER: 1, "no_cache_v" + FIELD_MARKER: 1}
    }
    ucs._clean()
    assert await ucs._get_resolved_delta() == {}


async def test_uncached_computed_var_scalar_key_distinguishes_types():
    """Python-equal but JSON-distinct scalars are not suppressed as unchanged."""
    values = iter([1, True, 1.0])

    class ScalarState(BaseState):
        @rx.var(cache=False)
        def v(self) -> int | float:
            return next(values)

    ss = ScalarState()
    key = "v" + FIELD_MARKER
    # 1, True and 1.0 are all Python-equal, but the client would receive 1,
    # true and 1.0, so each one has to be sent.
    for expected_type in (int, bool, float):
        delta = await ss._get_resolved_delta()
        assert type(delta[ss.get_name()][key]) is expected_type
        ss._clean()


async def test_uncached_computed_var_nan_value_not_resent():
    """NaN is keyed by its serialized form, so an unchanged NaN is not resent."""

    class NanState(BaseState):
        @rx.var(cache=False)
        def v(self) -> float:
            return float("nan")

    ns = NanState()
    assert math.isnan(
        (await ns._get_resolved_delta())[ns.get_name()]["v" + FIELD_MARKER]
    )
    ns._clean()
    assert await ns._get_resolved_delta() == {}


class UncachedRedisState(BaseState):
    """A state with uncached computed vars, defined at module level to be picklable."""

    _v: int = 0

    @rx.var(cache=False)
    def scalar_v(self) -> int:
        """An uncached var with an atomic value.

        Returns:
            The backend var value.
        """
        return self._v

    @rx.var(cache=False)
    def list_v(self) -> list[int]:
        """An uncached var with a value keyed by a digest.

        Returns:
            A list holding the backend var value.
        """
        return [self._v]


async def test_uncached_computed_var_records_last_value_for_redis():
    """Recorded delta keys mark the state touched and survive serialization."""
    urs = UncachedRedisState()
    assert urs._was_touched is False
    assert await urs._get_resolved_delta() == {
        urs.get_name(): {
            "scalar_v" + FIELD_MARKER: 0,
            "list_v" + FIELD_MARKER: [0],
        }
    }
    # The recorded keys have to reach redis, so the state counts as touched.
    assert urs._was_touched is True

    # Recomputing unchanged values does not force another redis write.
    urs._clean()
    urs._was_touched = False
    assert await urs._get_resolved_delta() == {}
    assert urs._was_touched is False

    # A state restored from its serialized form still knows what was sent.
    restored = BaseState._deserialize(urs._serialize())
    assert isinstance(restored, UncachedRedisState)
    assert await restored._get_resolved_delta() == {}

    restored._v = 1
    assert await restored._get_resolved_delta() == {
        restored.get_name(): {
            "scalar_v" + FIELD_MARKER: 1,
            "list_v" + FIELD_MARKER: [1],
        }
    }


async def test_uncached_computed_var_mutable_value_mutated_in_place():
    """An uncached var returning a state-owned mutable value still sees mutations."""

    class UncachedMutableState(BaseState):
        items: list[str] = []

        @rx.var(cache=False)
        def all_items(self) -> list[str]:
            return self.items

    ums = UncachedMutableState()
    assert await ums._get_resolved_delta() == {
        ums.get_name(): {"all_items" + FIELD_MARKER: []}
    }
    ums._clean()
    assert await ums._get_resolved_delta() == {}
    ums._clean()

    ums.items.append("a")
    assert await ums._get_resolved_delta() == {
        ums.get_name(): {
            "items" + FIELD_MARKER: ["a"],
            "all_items" + FIELD_MARKER: ["a"],
        }
    }
    ums._clean()
    assert await ums._get_resolved_delta() == {}


async def test_uncached_computed_var_recorded_per_client_token(
    mock_root_event_context: EventContext,
):
    """A value already sent to one client is still sent to another client.

    A single state instance can serve multiple clients (linked shared states),
    so the recorded value only suppresses the delta for the client of the event
    context it is delivered in.

    Args:
        mock_root_event_context: The mock root event context.
    """

    class MultiClientState(BaseState):
        @rx.var(cache=False)
        def no_cache_v(self) -> int:
            return 1

    mcs = MultiClientState()
    for client in ("token_a", "token_b"):
        reset = EventContext.set(mock_root_event_context.fork(token=client))
        try:
            mcs._clean()
            assert await mcs._get_resolved_delta() == {
                mcs.get_name(): {"no_cache_v" + FIELD_MARKER: 1}
            }
            mcs._clean()
            assert await mcs._get_resolved_delta() == {}
        finally:
            EventContext.reset(reset)


async def test_uncached_computed_var_unkeyable_value_always_sent():
    """A value that cannot be serialized has no key and is always sent."""

    class CircularState(BaseState):
        @rx.var(cache=False)
        def circular(self) -> list:
            value = []
            value.append(value)
            return value

    cs = CircularState()
    for _ in range(2):
        # Compare the keys only: the values are self-referential.
        delta = await cs._get_resolved_delta()
        assert list(delta[cs.get_name()]) == ["circular" + FIELD_MARKER]
        cs._clean()


async def test_uncached_async_computed_var_unchanged_omitted_from_delta():
    """An unchanged async uncached var is dropped from the resolved delta."""

    class AsyncUncachedState(BaseState):
        v: int = 0

        @rx.var(cache=False)
        async def no_cache_v(self) -> int:
            return self.v

    aus = AsyncUncachedState()
    assert await aus._get_resolved_delta() == {
        aus.get_name(): {"no_cache_v" + FIELD_MARKER: 0}
    }
    aus._clean()
    assert await aus._get_resolved_delta() == {}
    aus._clean()

    aus.v = 1
    assert await aus._get_resolved_delta() == {
        aus.get_name(): {"v" + FIELD_MARKER: 1, "no_cache_v" + FIELD_MARKER: 1}
    }
    aus._clean()
    assert await aus._get_resolved_delta() == {}


@pytest.mark.parametrize("mode", ["dropped", "replaced"])
@pytest.mark.parametrize("is_async", [False, True])
async def test_uncached_var_withheld_by_delta_override_is_resent(
    mode: str,
    is_async: bool,
    monkeypatch: pytest.MonkeyPatch,
    recwarn: pytest.WarningsRecorder,
):
    """An uncached var withheld by a `get_delta` override is sent once released.

    Downstream packages wrap `get_delta` to keep vars the current user may not
    see out of the delta, either by dropping the key or by replacing the value
    with a public placeholder. Neither value reaches the client, so the real one
    has to be delivered as soon as the override stops withholding it -- even
    though the var recomputes to the value that was withheld.

    Args:
        mode: Whether the override drops the key or replaces its value.
        is_async: Whether the uncached var is an async one.
        monkeypatch: Pytest monkeypatch fixture.
        recwarn: Fixture capturing warnings from withheld coroutines.
    """

    class WithheldState(BaseState):
        n: int = 0

        @rx.var(cache=False)
        def secret(self) -> str:
            return f"secret-{self.n}"

    class AsyncWithheldState(BaseState):
        n: int = 0

        @rx.var(cache=False)
        async def secret(self) -> str:
            return f"secret-{self.n}"

    # Here, not before the classes: defining one clears the schema caches, which
    # can be all that still holds a coroutine an earlier test leaked.
    gc.collect()
    recwarn.clear()
    state_cls = AsyncWithheldState if is_async else WithheldState
    full_name = state_cls.get_full_name()
    key = "secret" + FIELD_MARKER
    withholding = True
    # Bound through the base class: neither state overrides `get_delta`, and the
    # wrapper below replaces it on both, so its `self` is only a `BaseState`.
    original_get_delta = BaseState.get_delta

    def withholding_get_delta(self: BaseState) -> Delta:
        delta = original_get_delta(self)
        if not withholding:
            return delta
        filtered: Delta = {}
        for name, subdelta in delta.items():
            withheld_subdelta = dict(subdelta)
            if key in withheld_subdelta:
                value = withheld_subdelta.pop(key)
                if inspect.iscoroutine(value):
                    # Withheld before `_resolve_delta` could await it.
                    value.close()
                if mode == "replaced":
                    withheld_subdelta[key] = "anon"
            if withheld_subdelta:
                filtered[name] = withheld_subdelta
        return filtered

    monkeypatch.setattr(state_cls, "get_delta", withholding_get_delta)

    def expected_withheld(**other_vars: Any) -> Delta:
        subdelta = {name + FIELD_MARKER: value for name, value in other_vars.items()}
        if mode == "replaced":
            subdelta[key] = "anon"
        return {full_name: subdelta} if subdelta else {}

    state = state_cls()
    assert await state._get_resolved_delta() == expected_withheld()
    state._clean()

    # The value changes while it is still withheld: the client never sees it.
    state.n = 1
    assert await state._get_resolved_delta() == expected_withheld(n=1)
    state._clean()

    # The override releases the var: the value the client never got is sent...
    withholding = False
    assert await state._get_resolved_delta() == {full_name: {key: "secret-1"}}
    state._clean()

    # ...and, having been delivered, it is not sent again.
    assert await state._get_resolved_delta() == {}
    state._clean()

    # Withhold a fresh value, then release one the client was already sent. A
    # dropped key leaves the client on that value, so there is nothing to send;
    # a placeholder overwrote it, so the record it invalidated has to go and the
    # value has to be delivered again.
    withholding = True
    state.n = 2
    assert await state._get_resolved_delta() == expected_withheld(n=2)
    state._clean()

    withholding = False
    state.n = 1
    restored: Delta = {full_name: {"n" + FIELD_MARKER: 1}}
    if mode == "replaced":
        restored[full_name][key] = "secret-1"
    assert await state._get_resolved_delta() == restored
    gc.collect()
    assert not [warning for warning in recwarn if warning.category is RuntimeWarning]


async def test_uncached_computed_var_recorded_only_once_delivered():
    """A delta that is built but never delivered does not count as sent.

    `get_delta` may be wrapped downstream by a filter that drops entries from
    it, so only the delta returned by `_get_resolved_delta` -- what the caller
    goes on to emit -- records the values the client has.
    """

    class UndeliveredState(BaseState):
        @rx.var(cache=False)
        def v(self) -> int:
            return 1

    us = UndeliveredState()
    expected = {UndeliveredState.get_full_name(): {"v" + FIELD_MARKER: 1}}

    # Building a delta is not delivering it: the value is still owed.
    assert us.get_delta() == expected
    us._clean()
    assert us.get_delta() == expected
    us._clean()

    assert await us._get_resolved_delta() == expected
    us._clean()
    assert await us._get_resolved_delta() == {}
    us._clean()

    # Nor is such a delta deduped against what the client has: leaving a value
    # out is only safe where its delivery is what records it.
    assert us.get_delta() == expected


def test_get_delta_tolerates_zero_argument_override(test_state: TestState, monkeypatch):
    """A `get_delta` override taking only `self` still serves the whole state tree.

    Downstream packages monkeypatch `get_delta` with a function that accepts no
    arguments, so no internal caller may pass it one -- including the recursion
    into substates, which reaches the override for every state in the tree.

    Args:
        test_state: A test state.
        monkeypatch: Pytest monkeypatch fixture.
    """
    original_get_delta = TestState.get_delta
    seen: list[str] = []

    def patched_get_delta(self: TestState) -> Delta:
        seen.append(self.get_full_name())
        return original_get_delta(self)

    monkeypatch.setattr(TestState, "get_delta", patched_get_delta)

    child_state = test_state.get_substate([ChildState.get_name()])
    assert child_state is not None
    child_state.value = "hi"

    delta = test_state.get_delta()
    assert delta[ChildState.get_full_name()]["value" + FIELD_MARKER] == "hi"
    # The override is reached for substates, not only for the root.
    assert ChildState.get_full_name() in seen


async def test_discarded_delta_does_not_record_values_of_substates():
    """A delta built only for its side effects does not count as sent, at any depth."""

    class DiscardedParentState(BaseState):
        pass

    class DiscardedChildState(DiscardedParentState):
        v: int = 0

        @rx.var(cache=False)
        def no_cache_v(self) -> int:
            return self.v

    dps = DiscardedParentState()
    expected = {DiscardedChildState.get_full_name(): {"no_cache_v" + FIELD_MARKER: 0}}

    # A discarded traversal must not record the values it computed...
    with _suppress_delta_recording():
        assert await dps._get_resolved_delta() == expected
    dps._clean()

    # ...so the client still receives them on the next real delta.
    assert await dps._get_resolved_delta() == expected
    dps._clean()
    assert await dps._get_resolved_delta() == {}


async def test_suppressed_delta_inside_a_delivered_one_records_nothing(
    monkeypatch: pytest.MonkeyPatch,
):
    """Suppression holds wherever it is entered, not only at the top of a delta.

    `_suppress_delta_recording` describes the block it wraps, so a `get_delta`
    override that enters it records nothing even though the traversal reaching
    that override is the one being delivered.

    Args:
        monkeypatch: Pytest monkeypatch fixture.
    """

    class SuppressingState(BaseState):
        @rx.var(cache=False)
        def v(self) -> int:
            return 1

    expected = {SuppressingState.get_full_name(): {"v" + FIELD_MARKER: 1}}
    original_get_delta = BaseState.get_delta

    def suppressing_get_delta(self: BaseState) -> Delta:
        with _suppress_delta_recording():
            return original_get_delta(self)

    monkeypatch.setattr(SuppressingState, "get_delta", suppressing_get_delta)

    ss = SuppressingState()
    for _ in range(2):
        assert await ss._get_resolved_delta() == expected
        ss._clean()


def test_delta_methods_take_no_arguments():
    """`get_delta` and `_get_resolved_delta` must stay callable with no arguments.

    Downstream packages monkeypatch them with functions accepting only `self`, so
    a parameter here breaks every delta for them as soon as a caller passes it.
    """
    assert list(inspect.signature(BaseState.get_delta).parameters) == ["self"]
    assert list(inspect.signature(BaseState._get_resolved_delta).parameters) == ["self"]


def test_computed_var_depends_on_parent_non_cached():
    """Child state cached var that depends on parent state un cached var is always recalculated."""
    counter = 0

    class ParentState(BaseState):
        @rx.var(cache=False)
        def no_cache_v(self) -> int:
            nonlocal counter
            counter += 1
            return counter

    class ChildState(ParentState):
        @rx.var
        def dep_v(self) -> int:
            return self.no_cache_v

    ps = ParentState()
    cs = ps.substates[ChildState.get_name()]

    assert ps.dirty_vars == set()
    assert cs.dirty_vars == set()

    dict1 = json.loads(json_dumps(ps.dict()))
    assert dict1[ps.get_full_name()] == {
        "no_cache_v" + FIELD_MARKER: 1,
        **formatted_router_vars,
    }
    assert dict1[cs.get_full_name()] == {"dep_v" + FIELD_MARKER: 2}
    dict2 = json.loads(json_dumps(ps.dict()))
    assert dict2[ps.get_full_name()] == {
        "no_cache_v" + FIELD_MARKER: 3,
        **formatted_router_vars,
    }
    assert dict2[cs.get_full_name()] == {"dep_v" + FIELD_MARKER: 4}
    dict3 = json.loads(json_dumps(ps.dict()))
    assert dict3[ps.get_full_name()] == {
        "no_cache_v" + FIELD_MARKER: 5,
        **formatted_router_vars,
    }
    assert dict3[cs.get_full_name()] == {"dep_v" + FIELD_MARKER: 6}
    assert counter == 6


@pytest.mark.parametrize("use_partial", [True, False])
def test_cached_var_depends_on_event_handler(
    use_partial: bool, monkeypatch: pytest.MonkeyPatch
):
    """A cached var that calls an event handler calculates deps correctly.

    Args:
        use_partial: if true, replace the EventHandler with functools.partial
        monkeypatch: The pytest monkeypatch fixture.
    """
    counter = 0

    class HandlerState(BaseState):
        x: int = 42

        def handler(self):
            self.x = self.x + 1

        @rx.var
        def cached_x_side_effect(self) -> int:
            self.handler()
            nonlocal counter
            counter += 1
            return counter

    if use_partial:

        class MethodPartial(functools.partial):
            """A partial binding like a method, as partials do from Python 3.14."""

            def __get__(self, instance: Any, owner: Any = None) -> Any:
                return self if instance is None else MethodType(self, instance)

        handler_fn = HandlerState.event_handlers["handler"].fn
        monkeypatch.setattr(HandlerState, "handler", MethodPartial(handler_fn))
        assert isinstance(HandlerState.handler, functools.partial)
    else:
        assert isinstance(HandlerState.handler, EventHandler)

    s = HandlerState()
    assert (HandlerState, "cached_x_side_effect") in s._var_dependencies["x"]
    assert s.cached_x_side_effect == 1
    assert s.x == 43
    s.handler()
    assert s.cached_x_side_effect == 2
    assert s.x == 45


def test_computed_var_dependencies():
    """Test that a ComputedVar correctly tracks its dependencies."""

    class ComputedState(BaseState):
        v: int = 0
        w: int = 0
        x: int = 0
        y: list[int] = [1, 2, 3]
        _z: list[int] = [1, 2, 3]

        @property
        def testprop(self) -> int:
            return self.v

        @rx.var
        def comp_v(self) -> int:
            """Direct access.

            Returns:
                The value of self.v.
            """
            return self.v

        @rx.var(backend=True)
        def comp_v_backend(self) -> int:
            """Direct access backend var.

            Returns:
                The value of self.v.
            """
            return self.v

        @rx.var
        def comp_v_via_property(self) -> int:
            """Access v via property.

            Returns:
                The value of v via property.
            """
            return self.testprop

        @rx.var
        def comp_w(self) -> Callable[[], int]:
            """Nested lambda.

            Returns:
                A lambda that returns the value of self.w.
            """
            return lambda: self.w

        @rx.var
        def comp_x(self) -> Callable[[], int]:
            """Nested function.

            Returns:
                A function that returns the value of self.x.
            """

            def _():
                return self.x

            return _

        @rx.var
        def comp_y(self) -> list[int]:
            """Comprehension iterating over attribute.

            Returns:
                A list of the values of self.y.
            """
            return [round(y) for y in self.y]

        @rx.var
        def comp_z(self) -> list[bool]:
            """Comprehension accesses attribute.

            Returns:
                A list of whether the values 0-4 are in self._z.
            """
            return [z in self._z for z in range(5)]

    cs = ComputedState()
    assert cs._var_dependencies["v"] == {
        (ComputedState, "comp_v"),
        (ComputedState, "comp_v_backend"),
        (ComputedState, "comp_v_via_property"),
    }
    assert cs._var_dependencies["w"] == {(ComputedState, "comp_w")}
    assert cs._var_dependencies["x"] == {(ComputedState, "comp_x")}
    assert cs._var_dependencies["y"] == {(ComputedState, "comp_y")}
    assert cs._var_dependencies["_z"] == {(ComputedState, "comp_z")}


def test_backend_method():
    """A method with leading underscore should be callable from event handler."""

    class BackendMethodState(BaseState):
        def _be_method(self):
            return True

        def handler(self):
            assert self._be_method()

    bms = BackendMethodState()
    bms.handler()
    assert bms._be_method()


@pytest.fixture
def mutable_state() -> MutableTestState:
    """Create a Test state containing mutable types.

    Returns:
        A state object.
    """
    return MutableTestState()


def test_setattr_of_mutable_types(mutable_state: MutableTestState):
    """Test that mutable types are converted to corresponding Reflex wrappers.

    Args:
        mutable_state: A test state.
    """
    array = mutable_state.array
    hashmap = mutable_state.hashmap
    test_set = mutable_state.test_set

    assert isinstance(array, MutableProxy)
    assert isinstance(array, list)
    assert isinstance(array[1], MutableProxy)
    assert isinstance(array[1], list)
    assert isinstance(array[2], MutableProxy)
    assert isinstance(array[2], dict)
    assert isinstance(array[:], list)
    assert not isinstance(array[:], MutableProxy)
    assert isinstance(array[:][1], MutableProxy)
    assert isinstance(array[:][1], list)

    assert isinstance(hashmap, MutableProxy)
    assert isinstance(hashmap, dict)
    assert isinstance(hashmap["key"], MutableProxy)
    assert isinstance(hashmap["key"], list)
    assert isinstance(hashmap["third_key"], MutableProxy)
    assert isinstance(hashmap["third_key"], dict)

    assert isinstance(test_set, MutableProxy)
    assert isinstance(test_set, set)

    assert isinstance(mutable_state.custom, MutableProxy)
    assert isinstance(mutable_state.custom.array, MutableProxy)
    assert isinstance(mutable_state.custom.array, list)
    assert isinstance(mutable_state.custom.hashmap, MutableProxy)
    assert isinstance(mutable_state.custom.hashmap, dict)
    assert isinstance(mutable_state.custom.test_set, MutableProxy)
    assert isinstance(mutable_state.custom.test_set, set)
    assert isinstance(mutable_state.custom.custom, MutableProxy)

    mutable_state.reassign_mutables()

    array = mutable_state.array
    hashmap = mutable_state.hashmap
    test_set = mutable_state.test_set

    assert isinstance(array, MutableProxy)
    assert isinstance(array, list)
    assert isinstance(array[1], MutableProxy)
    assert isinstance(array[1], list)
    assert isinstance(array[2], MutableProxy)
    assert isinstance(array[2], dict)

    assert isinstance(hashmap, MutableProxy)
    assert isinstance(hashmap, dict)
    assert isinstance(hashmap["mod_key"], MutableProxy)
    assert isinstance(hashmap["mod_key"], list)
    assert isinstance(hashmap["mod_third_key"], MutableProxy)
    assert isinstance(hashmap["mod_third_key"], dict)

    assert isinstance(test_set, MutableProxy)
    assert isinstance(test_set, set)


def test_error_on_state_method_shadow():
    """Test that an error is thrown when an event handler shadows a state method."""
    with pytest.raises(NameError) as err:

        class InvalidTest(BaseState):
            def reset(self):
                pass

    assert (
        err.value.args[0]
        == "The event handler name `reset` shadows a builtin State method; use a different name instead"
    )


@pytest.mark.asyncio
async def test_state_with_invalid_yield(
    token: str,
    mock_base_state_event_processor: BaseStateEventProcessor,
):
    """A yielded value is a result, but events mixed with other values still raise.

    Args:
        token: A token.
        mock_base_state_event_processor: The event processor.
    """

    class StateWithInvalidYield(BaseState):
        """A state that yields a result and an invalid value."""

        def result_handler(self):
            """Yield a plain value, which is a result.

            Yields:
                a result value.
            """
            yield 1

        def invalid_handler(self):
            """Invalid handler.

            Yields:
                an event mixed with a plain value.
            """
            yield [StateWithInvalidYield.result_handler, 1]

    captured_exceptions: list[Exception] = []

    def capture_exception(ex: Exception) -> None:
        captured_exceptions.append(ex)

    mock_base_state_event_processor.backend_exception_handler = capture_exception

    async with mock_base_state_event_processor as processor:
        for name in ("result_handler", "invalid_handler"):
            future = await processor.enqueue(
                token,
                Event(name=f"{StateWithInvalidYield.get_full_name()}.{name}"),
            )
            with contextlib.suppress(TypeError):
                await future

    assert len(captured_exceptions) == 1
    assert isinstance(captured_exceptions[0], TypeError)
    assert str(captured_exceptions[0]) == (
        "Your handler test_state_with_invalid_yield.<locals>.StateWithInvalidYield"
        ".invalid_handler must only return/yield: None, Events or other "
        "EventHandlers referenced by their class (i.e. using `type(self)` or other "
        "class references), or a result value; not events mixed with other values, "
        "nor coroutines it did not await. Returned events of types "
        "<class 'reflex_base.event.EventHandler'>, <class 'int'>."
    )


@pytest.fixture
def substate_token(state_manager, token) -> BaseStateToken:
    """A token + substate name for looking up in state manager.

    Args:
        state_manager: A state manager instance.
        token: A token.

    Returns:
        Token concatenated with the state_manager's state full_name.
    """
    return BaseStateToken(ident=token, cls=TestState)


@pytest.mark.asyncio
async def test_state_manager_modify_state(
    state_manager: StateManager, token: str, substate_token: BaseStateToken
):
    """Test that the state manager can modify a state exclusively.

    Args:
        state_manager: A state manager instance.
        token: A token.
        substate_token: A token + substate name for looking up in state manager.
    """
    async with state_manager.modify_state(substate_token) as state:
        if isinstance(state_manager, StateManagerRedis):
            assert await state_manager.redis.get(f"{token}_lock")
        elif isinstance(state_manager, (StateManagerMemory, StateManagerDisk)):
            assert token in state_manager._states_locks
            assert state_manager._states_locks[token].locked()
        # Should be able to write proxy objects inside mutables
        assert isinstance(state, TestState)
        complex_1 = state.complex[1]
        assert isinstance(complex_1, MutableProxy)
        state.complex[3] = complex_1

    if environment.REFLEX_OPLOCK_ENABLED.get():
        await state_manager.close()

    # lock should be dropped after exiting the context
    if isinstance(state_manager, StateManagerRedis):
        assert (await state_manager.redis.get(f"{token}_lock")) is None
    elif isinstance(state_manager, (StateManagerMemory, StateManagerDisk)):
        lock = state_manager._states_locks.get(token)
        assert lock is None or not lock.locked()

        # separate instances should NOT share locks
        sm2 = type(state_manager)()
        assert sm2._state_manager_lock is not state_manager._state_manager_lock
        assert not sm2._states_locks
        if state_manager._states_locks:
            assert sm2._states_locks != state_manager._states_locks

        await sm2.close()


@pytest.mark.asyncio
async def test_state_manager_contend(
    state_manager: StateManager, token: str, substate_token: BaseStateToken
):
    """Multiple coroutines attempting to access the same state.

    Args:
        state_manager: A state manager instance.
        token: A token.
        substate_token: A token + substate name for looking up in state manager.
    """
    n_coroutines = 10
    exp_num1 = 10

    async with state_manager.modify_state(substate_token) as state:
        state.num1 = 0

    async def _coro():
        async with state_manager.modify_state(substate_token) as state:
            await asyncio.sleep(0.01)
            assert isinstance(state, TestState)
            state.num1 += 1

    tasks = [asyncio.create_task(_coro()) for _ in range(n_coroutines)]

    for f in asyncio.as_completed(tasks):
        await f

    if environment.REFLEX_OPLOCK_ENABLED.get():
        await state_manager.close()

    test_state = await state_manager.get_state(substate_token)
    assert isinstance(test_state, TestState)
    assert test_state.num1 == exp_num1

    if isinstance(state_manager, StateManagerRedis):
        assert (await state_manager.redis.get(f"{token}_lock")) is None
    elif isinstance(state_manager, (StateManagerMemory, StateManagerDisk)):
        lock = state_manager._states_locks.get(token)
        assert lock is None or not lock.locked()


@pytest.mark.asyncio
async def test_state_manager_legacy_token(state_manager: StateManager, token: str):
    """Test that passing a legacy string token to the state manager works with a deprecation warning.

    Args:
        state_manager: A state manager instance.
        token: A token.
    """
    from unittest.mock import patch

    from reflex_base.utils import console
    from reflex_base.utils import log as _base_log

    from reflex.state import State

    legacy_token = f"{token}_{OnLoadState.get_full_name()}"
    dedupe_state = _base_log._dedupe_filter().seen.copy()

    try:
        with patch.object(
            console, "deprecate", wraps=console.deprecate
        ) as mock_deprecate:
            _base_log._dedupe_filter().seen.clear()
            # The legacy modify_state token path emits the deprecation.
            async with state_manager.modify_state(legacy_token) as state:
                assert isinstance(state, State)
                assert OnLoadState.get_name() in state.substates
            mock_deprecate.assert_called()
            assert (
                mock_deprecate.call_args.kwargs["feature_name"]
                == "Passing a string to modify_state"
            )

        with patch.object(
            console, "deprecate", wraps=console.deprecate
        ) as mock_deprecate:
            _base_log._dedupe_filter().seen.clear()
            # The legacy get_state token path emits the same deprecation.
            retrieved = await state_manager.get_state(legacy_token)
            assert isinstance(retrieved, State)
            assert OnLoadState.get_name() in retrieved.substates
            mock_deprecate.assert_called()
            assert (
                mock_deprecate.call_args.kwargs["feature_name"]
                == "Passing a string to modify_state"
            )

        with patch.object(
            console, "deprecate", wraps=console.deprecate
        ) as mock_deprecate:
            _base_log._dedupe_filter().seen.clear()
            # The legacy set_state token path emits the same deprecation.
            await state_manager.set_state(legacy_token, retrieved)
            mock_deprecate.assert_called()
            assert (
                mock_deprecate.call_args.kwargs["feature_name"]
                == "Passing a string to modify_state"
            )

        with patch.object(
            console, "deprecate", wraps=console.deprecate
        ) as mock_deprecate:
            _base_log._dedupe_filter().seen.clear()
            # A final legacy get_state lookup remains supported.
            final = await state_manager.get_state(legacy_token)
            assert isinstance(final, State)
            assert OnLoadState.get_name() in final.substates
            mock_deprecate.assert_called()
            assert (
                mock_deprecate.call_args.kwargs["feature_name"]
                == "Passing a string to modify_state"
            )
    finally:
        _base_log._dedupe_filter().seen.clear()
        _base_log._dedupe_filter().seen.update(dedupe_state)


@pytest_asyncio.fixture(loop_scope="function")
async def state_manager_redis() -> AsyncGenerator[StateManager, None]:
    """Instance of state manager for redis only.

    Yields:
        A state manager instance
    """
    state_manager = StateManager.create()

    if not isinstance(state_manager, StateManagerRedis):
        # Create a mocked redis client instead of skipping.
        state_manager = StateManagerRedis(redis=mock_redis())

    # Leases are only taken once the lock updates subscription is confirmed.
    # Best effort: a Redis that rejects CONFIG never confirms it.
    with contextlib.suppress(TimeoutError, asyncio.TimeoutError):
        await state_manager._ensure_lock_task_subscribed()

    yield state_manager

    await state_manager.close()


@pytest.fixture
def substate_token_redis(state_manager_redis, token):
    """A token + substate name for looking up in state manager.

    Args:
        state_manager_redis: A state manager instance.
        token: A token.

    Returns:
        Token concatenated with the state_manager's state full_name.
    """
    return BaseStateToken(ident=token, cls=TestState)


@pytest.mark.asyncio
async def test_state_manager_lock_expire(
    state_manager_redis: StateManagerRedis,
    token: str,
    substate_token_redis: BaseStateToken,
):
    """Test that the state manager lock expires and raises exception exiting context.

    Args:
        state_manager_redis: A state manager instance.
        token: A token.
        substate_token_redis: A token + substate name for looking up in state manager.
    """
    state_manager_redis.lock_expiration = LOCK_EXPIRATION
    state_manager_redis.lock_warning_threshold = LOCK_WARNING_THRESHOLD
    state_manager_redis.oplock_hold_time_ms = LOCK_EXPIRATION // 2

    loop_exception = None

    def loop_exception_handler(loop, context):
        """Catch the LockExpiredError from the event loop.

        Args:
            loop: The event loop.
            context: The exception context.
        """
        nonlocal loop_exception
        loop_exception = context["exception"]

    asyncio.get_event_loop().set_exception_handler(loop_exception_handler)

    async with state_manager_redis.modify_state(substate_token_redis):
        await asyncio.sleep(0.01)

    if environment.REFLEX_OPLOCK_ENABLED.get():
        async with state_manager_redis.modify_state(substate_token_redis):
            await asyncio.sleep(LOCK_EXPIRE_SLEEP)
        await asyncio.sleep(LOCK_EXPIRE_SLEEP)
        assert loop_exception is not None
        with pytest.raises(LockExpiredError):
            raise loop_exception
    else:
        with pytest.raises(LockExpiredError):
            async with state_manager_redis.modify_state(substate_token_redis):
                await asyncio.sleep(LOCK_EXPIRE_SLEEP)
        assert loop_exception is None


@pytest.mark.asyncio
async def test_state_manager_lock_expire_contend(
    state_manager_redis: StateManagerRedis,
    token: str,
    substate_token_redis: BaseStateToken,
):
    """Test that the state manager lock expires and queued waiters proceed.

    Args:
        state_manager_redis: A state manager instance.
        token: A token.
        substate_token_redis: A token + substate name for looking up in state manager.
    """
    exp_num1 = 4252
    unexp_num1 = 666

    state_manager_redis.lock_expiration = LOCK_EXPIRATION
    state_manager_redis.lock_warning_threshold = LOCK_WARNING_THRESHOLD
    state_manager_redis.oplock_hold_time_ms = LOCK_EXPIRATION // 2

    loop_exception = None

    def loop_exception_handler(loop, context):
        """Catch the LockExpiredError from the event loop.

        Args:
            loop: The event loop.
            context: The exception context.
        """
        nonlocal loop_exception
        loop_exception = context["exception"]

    asyncio.get_event_loop().set_exception_handler(loop_exception_handler)

    order = []
    waiter_event = asyncio.Event()

    async def _coro_blocker():
        async with state_manager_redis.modify_state(substate_token_redis) as state:
            order.append("blocker")
            waiter_event.set()
            await asyncio.sleep(LOCK_EXPIRE_SLEEP)
            state.num1 = unexp_num1

    async def _coro_waiter():
        await waiter_event.wait()
        async with state_manager_redis.modify_state(substate_token_redis) as state:
            order.append("waiter")
            state.num1 = exp_num1

    tasks = [
        asyncio.create_task(_coro_blocker()),
        asyncio.create_task(_coro_waiter()),
    ]
    if environment.REFLEX_OPLOCK_ENABLED.get():
        await tasks[0]  # Doesn't raise during `modify_state`, only on exit
        await tasks[1]
        await asyncio.sleep(LOCK_EXPIRE_SLEEP)
        assert loop_exception is not None
        with pytest.raises(LockExpiredError):
            raise loop_exception
        # In oplock mode, the blocker block's both updates
        test_state = await state_manager_redis.get_state(substate_token_redis)
        assert isinstance(test_state, TestState)
        assert test_state.num1 == 0
    else:
        with pytest.raises(LockExpiredError):
            await tasks[0]
        await tasks[1]
        assert loop_exception is None
        test_state = await state_manager_redis.get_state(substate_token_redis)
        assert isinstance(test_state, TestState)
        assert test_state.num1 == exp_num1

    assert order == ["blocker", "waiter"]


@pytest.mark.asyncio
async def test_state_manager_lock_warning_threshold_contend(
    state_manager_redis: StateManagerRedis,
    token: str,
    substate_token_redis: BaseStateToken,
    caplog: pytest.LogCaptureFixture,
):
    """Test that the state manager triggers a warning when lock contention exceeds the warning threshold.

    Args:
        state_manager_redis: A state manager instance.
        token: A token.
        substate_token_redis: A token + substate name for looking up in state manager.
        caplog: Pytest log capture fixture.
    """
    state_manager_redis.lock_expiration = LOCK_EXPIRATION
    state_manager_redis.lock_warning_threshold = LOCK_WARNING_THRESHOLD

    order = []

    async def _coro_blocker():
        async with state_manager_redis.modify_state(substate_token_redis):
            order.append("blocker")
            await asyncio.sleep(LOCK_WARN_SLEEP)

    tasks = [
        asyncio.create_task(_coro_blocker()),
    ]

    await tasks[0]
    lock_warnings = [
        r
        for r in caplog.records
        if r.levelno == logging.WARNING and "was held too long" in r.getMessage()
    ]
    if environment.REFLEX_OPLOCK_ENABLED.get():
        # When Oplock is enabled, we don't warn when lock is held too long.
        assert not lock_warnings
    else:
        # One warning per state-tree save, not one per substate.
        assert len(lock_warnings) == 1


class CopyingAsyncMock(AsyncMock):
    """An AsyncMock, but deepcopy the args and kwargs first."""

    def __call__(self, *args, **kwargs):
        """Call the mock.

        Args:
            args: the arguments passed to the mock
            kwargs: the keyword arguments passed to the mock

        Returns:
            The result of the mock call
        """
        args = copy.deepcopy(args)
        kwargs = copy.deepcopy(kwargs)
        return super().__call__(*args, **kwargs)


@pytest.fixture
def mock_app_simple(monkeypatch) -> rx.App:
    """Simple Mock app fixture.

    Args:
        monkeypatch: Pytest monkeypatch object.

    Returns:
        The app, after mocking out prerequisites.get_app()
    """
    app = App(_state=TestState)

    app_module = Mock()

    setattr(app_module, CompileVars.APP, app)
    app._state = TestState
    app.event_namespace.emit = CopyingAsyncMock()  # pyright: ignore [reportOptionalMemberAccess]

    def _mock_get_app(*args, **kwargs):
        return app_module

    monkeypatch.setattr(prerequisites, "get_app", _mock_get_app)
    return app


@pytest.fixture
def mock_app(mock_app_simple: rx.App, state_manager: StateManager) -> rx.App:
    """Mock app fixture.

    Args:
        mock_app_simple: A simple mock app.
        state_manager: A state manager.

    Returns:
        The app, after mocking out prerequisites.get_app()
    """
    mock_app_simple._state_manager = state_manager
    return mock_app_simple


@dataclasses.dataclass
class ModelDC:
    """A dataclass."""

    foo: str = "bar"
    ls: list[dict] = dataclasses.field(default_factory=list)

    def set_foo(self, val: str):
        """Set the attribute foo.

        Args:
            val: The value to set.
        """
        self.foo = val

    def double_foo(self) -> str:
        """Concatenate foo with foo.

        Returns:
            foo + foo
        """
        return self.foo + self.foo

    def copy(self, **kwargs) -> ModelDC:
        """Create a copy of the dataclass with updated fields.

        Returns:
            A new instance of ModelDC with updated fields.
        """
        return dataclasses.replace(self, **kwargs)

    def append_to_ls(self, item: dict):
        """Append an item to the list attribute ls.

        Args:
            item: The item to append.
        """
        self.ls.append(item)

    @classmethod
    def from_dict(cls, data: dict) -> ModelDC:
        """Create an instance of ModelDC from a dictionary.

        Args:
            data: The dictionary to create the instance from.

        Returns:
            An instance of ModelDC.
        """
        return cls(**data)


@pytest.mark.asyncio
async def test_state_read_only_until_entered(
    grandchild_state: GrandchildState,
    token: str,
    attached_mock_base_state_event_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    attached_mock_event_context: EventContext,
):
    """A state loaded by an event is read-only once the lock is released, until entered.

    Args:
        grandchild_state: A grandchild state.
        token: A token.
        attached_mock_base_state_event_processor: The event processor attached for this test.
        emitted_deltas: A list to capture emitted deltas.
        attached_mock_event_context: The event context attached for this test.
    """
    child_state = grandchild_state.parent_state
    assert child_state is not None
    parent_state = child_state.parent_state
    assert parent_state is not None
    router_data = RouterData.from_router_data({
        "query": {},
        "token": token,
        "sid": "test_sid",
    })
    grandchild_state.router = router_data
    state_manager = attached_mock_event_context.state_manager
    if isinstance(state_manager, (StateManagerMemory, StateManagerDisk)):
        state_manager.states[parent_state.router.session.client_token] = parent_state
    elif isinstance(state_manager, StateManagerRedis):
        pickle_state = parent_state._serialize()
        if pickle_state:
            await state_manager.redis.set(
                str(
                    BaseStateToken(
                        ident=parent_state.router.session.client_token,
                        cls=type(parent_state),
                    )
                ),
                pickle_state,
                ex=state_manager.token_expiration,
            )

    # As loaded by an event whose lock was released since.
    parent_state._event_context = attached_mock_event_context

    # cannot use normal contextmanager protocol: Python 3.10 raises AttributeError.
    with pytest.raises((TypeError, AttributeError)), grandchild_state:  # pyright: ignore [reportGeneralTypeIssues]
        pass

    with pytest.raises(ImmutableStateError):
        # cannot directly modify the state outside of async context
        grandchild_state.value2 = "16"

    # Reading, including other states in the tree, is allowed.
    assert await grandchild_state.get_state(ChildState) is child_state
    assert grandchild_state.get_substate([]) is grandchild_state
    assert grandchild_state.parent_state is child_state

    async with grandchild_state:
        if isinstance(state_manager, (StateManagerMemory, StateManagerDisk)):
            # For in-process store, only one instance of the state exists
            assert grandchild_state.parent_state is child_state
        else:
            # When redis is used, the state takes the place of the reloaded one.
            assert grandchild_state.parent_state is not child_state
        grandchild_state.value2 = "42"
    with pytest.raises(ImmutableStateError):
        grandchild_state.value2 = "43"
    assert grandchild_state.value2 == "42"

    if environment.REFLEX_OPLOCK_ENABLED.get():
        await state_manager.close()

    # Get the state from the state manager directly and check that the value is updated
    gotten_state = await state_manager.get_state(
        BaseStateToken(
            ident=grandchild_state.router.session.client_token,
            cls=type(grandchild_state),
        )
    )
    if isinstance(state_manager, (StateManagerMemory, StateManagerDisk)):
        # For in-process store, only one instance of the state exists
        assert gotten_state is parent_state
    else:
        assert gotten_state is not parent_state
    gotten_grandchild_state = gotten_state.get_substate(
        grandchild_state.get_full_name().split(".")
    )
    assert gotten_grandchild_state is not None
    assert isinstance(gotten_grandchild_state, GrandchildState)
    assert gotten_grandchild_state.value2 == "42"

    # ensure state update was emitted
    await attached_mock_base_state_event_processor.join(timeout=1)
    assert emitted_deltas == [
        (
            token,
            {
                TestState.get_full_name(): {
                    "rx_router_session" + FIELD_MARKER: router_data.session,
                    "rx_router_headers" + FIELD_MARKER: router_data.headers,
                    "rx_router_page" + FIELD_MARKER: router_data._page,
                    "rx_router_url" + FIELD_MARKER: URLData.from_url(router_data.url),
                    "rx_router_route_id" + FIELD_MARKER: router_data.route_id,
                },
                grandchild_state.get_full_name(): {
                    "value2" + FIELD_MARKER: "42",
                },
                GrandchildState3.get_full_name(): {
                    "computed" + FIELD_MARKER: "",
                },
            },
        )
    ]


class BackgroundTaskState(BaseState):
    """A state with a background task."""

    order: list[str] = []
    dict_list: dict[str, list[int]] = {"foo": [1, 2, 3]}
    dc: ModelDC = ModelDC()
    _started: ClassVar[asyncio.Event | None] = None

    @rx.var(cache=False)
    def computed_order(self) -> list[str]:
        """Get the order as a computed var.

        Returns:
            The value of 'order' var.
        """
        return self.order

    @rx.event(background=True)
    async def background_task(self, startup_delay: float = 0):
        """A background task that updates the state."""
        if startup_delay:
            await asyncio.sleep(startup_delay)
        async with self:
            assert not self.order
            self.order.append("background_task:start")

        if BackgroundTaskState._started is not None:
            BackgroundTaskState._started.set()

        with pytest.raises(ImmutableStateError):
            self.order.append("bad idea")

        with pytest.raises(ImmutableStateError):
            # Cannot manipulate dataclass attributes.
            self.dc.foo = "baz"

        with pytest.raises(ImmutableStateError):
            # Even nested access to mutables raises an exception.
            self.dict_list["foo"].append(42)

        with pytest.raises(ImmutableStateError):
            # Cannot modify dataclass list attribute.
            self.dc.ls.append({"foo": "bar"})

        with pytest.raises(ImmutableStateError):
            # Direct calling another handler that modifies state raises an exception.
            self.other()

        with pytest.raises(ImmutableStateError):
            # Calling other methods that modify state raises an exception.
            self._private_method()

        # wait for some other event to happen
        while len(self.order) == 1:
            await asyncio.sleep(0.01)
            async with self:
                pass  # reload the state

        async with self:
            # Methods on MutableProxy should return their wrapped return value.
            assert self.dict_list.pop("foo") == [1, 2, 3]

            self.order.append("background_task:stop")
            self.other()  # direct calling event handlers works in context
            self._private_method()

    @rx.event(background=True)
    async def background_task_reset(self):
        """A background task that resets the state."""
        with pytest.raises(ImmutableStateError):
            # Resetting the state should be explicitly blocked.
            self.reset()

        async with self:
            self.order.append("foo")
            self.reset()
        assert not self.order
        async with self:
            self.order.append("reset")

    @rx.event(background=True)
    async def background_task_generator(self):
        """A background task generator that does nothing.

        Yields:
            None
        """
        yield

    def other(self):
        """Some other event that updates the state."""
        self.order.append("other")

    def _private_method(self):
        """Some private method that updates the state."""
        self.order.append("private")

    async def bad_chain1(self):
        """Test that a background task cannot be chained."""
        await self.background_task(0)

    async def bad_chain2(self):
        """Test that a background task generator cannot be chained."""
        async for _foo in self.background_task_generator():
            pass


@pytest.mark.asyncio
@pytest.mark.parametrize("startup_delay", [0, 0.6])
async def test_background_task_no_block(
    mock_app: rx.App,
    token: str,
    mock_base_state_event_processor: BaseStateEventProcessor,
    emitted_deltas: list,
    state_manager: StateManager,
    startup_delay: float,
    monkeypatch: pytest.MonkeyPatch,
):
    """Test that a background task does not block other events.

    Args:
        mock_app: An app that will be returned by `get_app()`
        token: A token.
        mock_base_state_event_processor: The event processor.
        emitted_deltas: List to capture emitted deltas.
        state_manager: A state manager instance.
        startup_delay: Delay before the background task acquires its first lock.
        monkeypatch: Reset the test-only startup signal after each case.
    """
    background_started = asyncio.Event()
    monkeypatch.setattr(BackgroundTaskState, "_started", background_started)
    async with mock_base_state_event_processor as processor:
        # Start background task
        await processor.enqueue(
            token,
            Event(
                name=f"{BackgroundTaskState.get_full_name()}.background_task",
                payload={"startup_delay": startup_delay},
            ),
        )

        await asyncio.wait_for(background_started.wait(), timeout=10)

        # Process another normal event while background task is polling
        await processor.enqueue(
            token,
            Event(
                name=f"{BackgroundTaskState.get_full_name()}.other",
                payload={},
            ),
        )

    # After processor context exits, all tasks including background are done.
    exp_order = [
        "background_task:start",
        "other",
        "background_task:stop",
        "other",
        "private",
    ]

    if environment.REFLEX_OPLOCK_ENABLED.get():
        await state_manager.close()

    background_task_state = await state_manager.get_state(
        BaseStateToken(ident=token, cls=BackgroundTaskState)
    )
    assert isinstance(background_task_state, BackgroundTaskState)
    assert background_task_state.order == exp_order


@pytest.mark.asyncio
async def test_background_task_reset(
    mock_app: rx.App,
    token: str,
    mock_base_state_event_processor: BaseStateEventProcessor,
    state_manager: StateManager,
):
    """Test that a background task calling reset is protected by the state proxy.

    Args:
        mock_app: An app that will be returned by `get_app()`
        token: A token.
        mock_base_state_event_processor: The event processor.
        state_manager: A state manager instance.
    """
    async with mock_base_state_event_processor as processor:
        await processor.enqueue(
            token,
            Event(
                name=f"{BackgroundTaskState.get_full_name()}.background_task_reset",
                payload={},
            ),
        )

    if environment.REFLEX_OPLOCK_ENABLED.get():
        await state_manager.close()

    background_task_state = await state_manager.get_state(
        BaseStateToken(ident=token, cls=BackgroundTaskState)
    )
    assert isinstance(background_task_state, BackgroundTaskState)
    assert background_task_state.order == ["reset"]


@pytest.mark.asyncio
async def test_background_task_no_chain():
    """Test that a background task cannot be chained."""
    bts = BackgroundTaskState()
    with pytest.raises(RuntimeError):
        await bts.bad_chain1()
    with pytest.raises(RuntimeError):
        await bts.bad_chain2()


class YieldFromBackgroundState(BaseState):
    """A state used to verify the type of `self` in a yielded event handler."""

    counter: int = 0
    follow_up_self_type: str = ""
    dict_field: dict[str, int] = {"a": 1}

    @rx.event(background=True)
    async def trigger(self):
        """A background handler that yields a non-background handler.

        Yields:
            A reference to the non-background follow_up handler.
        """
        yield YieldFromBackgroundState.follow_up()

    @rx.event(background=True)
    async def trigger_inside_lock(self):
        """A background handler that yields a non-background handler from inside `async with self`.

        Yields:
            A reference to the non-background follow_up handler.
        """
        async with self:
            self.counter += 1
            yield YieldFromBackgroundState.follow_up()

    @rx.event(background=True)
    async def trigger_with_arg(self):
        """A background handler that yields a non-background handler with a state mutable as arg.

        Yields:
            A reference to the non-background follow_up_with_arg handler,
            passing `self.dict_field` (a state-owned mutable) as the argument.
        """
        # Access the mutable outside the lock (a read-only MutableProxy) and
        # pass it as an argument to the yielded non-background handler.
        yield YieldFromBackgroundState.follow_up_with_arg(self.dict_field)

    @rx.event
    def follow_up(self):
        """A non-background handler invoked via yield from a background handler.

        Writes to state directly (no `async with self`); this only works if
        its event holds the lock.
        """
        self.follow_up_self_type = type(self).__name__
        self.counter += 1

    @rx.event
    def follow_up_with_arg(self, arg: dict[str, int]):
        """A non-background handler that mutates an argument passed to it.

        Args:
            arg: A dict argument that the handler will mutate.
        """
        # Mutating the arg should succeed: it must NOT be a MutableProxy bound
        # to the trigger's (now read-only) state.
        arg["b"] = 2
        # Persist a copy onto the (real) state so the test can verify what was seen.
        self.dict_field = dict(arg)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("trigger_handler", "expected_counter"),
    [
        ("trigger", 1),
        ("trigger_inside_lock", 2),
    ],
)
async def test_yielded_non_background_event_receives_real_state(
    mock_app: rx.App,
    token: str,
    mock_base_state_event_processor: BaseStateEventProcessor,
    state_manager: StateManager,
    trigger_handler: str,
    expected_counter: int,
):
    """A non-background event yielded by a background event must run on the real state.

    The yielded handler must be able to modify state directly without
    `async with self`. This holds whether the
    yield happens outside or inside the background handler's `async with self`.

    Args:
        mock_app: An app that will be returned by `get_app()`.
        token: A token.
        mock_base_state_event_processor: The event processor.
        state_manager: A state manager instance.
        trigger_handler: The name of the background handler to invoke.
        expected_counter: The expected counter value after both handlers run.
    """
    async with mock_base_state_event_processor as processor:
        future = await processor.enqueue(
            token,
            Event(
                name=f"{YieldFromBackgroundState.get_full_name()}.{trigger_handler}",
                payload={},
            ),
        )
        # Wait for the trigger and its yielded follow_up to fully complete.
        await future.wait_all()

    if environment.REFLEX_OPLOCK_ENABLED.get():
        await state_manager.close()

    state = await state_manager.get_state(
        BaseStateToken(ident=token, cls=YieldFromBackgroundState)
    )
    assert isinstance(state, YieldFromBackgroundState)
    # Direct mutation by the yielded handler succeeded and was persisted.
    assert state.counter == expected_counter
    assert state.follow_up_self_type == YieldFromBackgroundState.__name__


@pytest.mark.asyncio
async def test_yielded_event_arg_from_background_state_is_mutable(
    mock_app: rx.App,
    token: str,
    mock_base_state_event_processor: BaseStateEventProcessor,
    state_manager: StateManager,
):
    """A mutable arg passed by a background event must be mutable in the yielded handler.

    Regression: when a background handler yields ``Handler(self.some_dict)``,
    ``self.some_dict`` is a ``MutableProxy`` tied to the trigger's state,
    which is read-only outside of its lock: that proxy refuses writes -- so the yielded non-background handler can't mutate the arg it
    was given. The arg must be unwrapped (or otherwise made mutable) before
    being delivered to the yielded handler.

    Args:
        mock_app: An app that will be returned by `get_app()`.
        token: A token.
        mock_base_state_event_processor: The event processor.
        state_manager: A state manager instance.
    """
    async with mock_base_state_event_processor as processor:
        future = await processor.enqueue(
            token,
            Event(
                name=f"{YieldFromBackgroundState.get_full_name()}.trigger_with_arg",
                payload={},
            ),
        )
        await future.wait_all()

    if environment.REFLEX_OPLOCK_ENABLED.get():
        await state_manager.close()

    state = await state_manager.get_state(
        BaseStateToken(ident=token, cls=YieldFromBackgroundState)
    )
    assert isinstance(state, YieldFromBackgroundState)
    # The yielded handler successfully mutated the dict it was passed.
    assert state.dict_field == {"a": 1, "b": 2}


def test_mutable_list(mutable_state: MutableTestState):
    """Test that mutable lists are tracked correctly.

    Args:
        mutable_state: A test state.
    """
    assert not mutable_state.dirty_vars

    def assert_array_dirty():
        assert mutable_state.dirty_vars == {"array"}
        mutable_state._clean()
        assert not mutable_state.dirty_vars

    # Test all list operations
    mutable_state.array.append(42)
    assert_array_dirty()
    mutable_state.array.extend([1, 2, 3])
    assert_array_dirty()
    mutable_state.array.insert(0, 0)
    assert_array_dirty()
    mutable_state.array.pop()
    assert_array_dirty()
    mutable_state.array.remove(42)
    assert_array_dirty()
    mutable_state.array.clear()
    assert_array_dirty()
    mutable_state.array += [1, 2, 3]
    assert_array_dirty()
    mutable_state.array.reverse()
    assert_array_dirty()
    mutable_state.array.sort()  # pyright: ignore[reportCallIssue]
    assert_array_dirty()
    mutable_state.array[0] = 666
    assert_array_dirty()
    del mutable_state.array[0]
    assert_array_dirty()

    # Test nested list operations
    mutable_state.array[0] = [1, 2, 3]
    assert_array_dirty()
    mutable_state.array[0].append(4)
    assert_array_dirty()
    assert isinstance(mutable_state.array[0], MutableProxy)

    # Test proxy returned from __iter__
    mutable_state.array = [{}]
    assert_array_dirty()
    assert isinstance(mutable_state.array[0], MutableProxy)
    for item in mutable_state.array:
        assert isinstance(item, MutableProxy)
        item["foo"] = "bar"  # pyright: ignore[reportArgumentType, reportCallIssue]
        assert_array_dirty()


def test_mutable_dict(mutable_state: MutableTestState):
    """Test that mutable dicts are tracked correctly.

    Args:
        mutable_state: A test state.
    """
    assert not mutable_state.dirty_vars

    def assert_hashmap_dirty():
        assert mutable_state.dirty_vars == {"hashmap"}
        mutable_state._clean()
        assert not mutable_state.dirty_vars

    # Test all dict operations
    mutable_state.hashmap.update({"new_key": "43"})
    assert_hashmap_dirty()
    assert mutable_state.hashmap.setdefault("another_key", "66") == "another_value"
    assert_hashmap_dirty()
    assert mutable_state.hashmap.setdefault("setdefault_key", "67") == "67"
    assert_hashmap_dirty()
    assert mutable_state.hashmap.setdefault("setdefault_key", "68") == "67"
    assert_hashmap_dirty()
    assert mutable_state.hashmap.pop("new_key") == "43"
    assert_hashmap_dirty()
    mutable_state.hashmap.popitem()
    assert_hashmap_dirty()
    mutable_state.hashmap.clear()
    assert_hashmap_dirty()
    mutable_state.hashmap["new_key"] = "42"
    assert_hashmap_dirty()
    del mutable_state.hashmap["new_key"]
    assert_hashmap_dirty()
    mutable_state.hashmap |= {"new_key": "44"}
    assert_hashmap_dirty()

    # Test nested dict operations
    mutable_state.hashmap["array"] = []
    assert_hashmap_dirty()
    mutable_state.hashmap["array"].append("1")
    assert_hashmap_dirty()
    mutable_state.hashmap["dict"] = {}
    assert_hashmap_dirty()
    mutable_state.hashmap["dict"]["key"] = "42"
    assert_hashmap_dirty()
    mutable_state.hashmap["dict"]["dict"] = {}
    assert_hashmap_dirty()
    mutable_state.hashmap["dict"]["dict"]["key"] = "43"
    assert_hashmap_dirty()

    # Test proxy returned from `setdefault` and `get`
    mutable_value = mutable_state.hashmap.setdefault("setdefault_mutable_key", [])
    assert_hashmap_dirty()
    assert mutable_value == []
    assert isinstance(mutable_value, MutableProxy)
    mutable_value.append("foo")
    assert_hashmap_dirty()
    mutable_value_other_ref = mutable_state.hashmap.get("setdefault_mutable_key")
    assert isinstance(mutable_value_other_ref, MutableProxy)
    assert mutable_value is not mutable_value_other_ref
    assert mutable_value == mutable_value_other_ref
    assert not mutable_state.dirty_vars
    mutable_value_other_ref.append("bar")
    assert_hashmap_dirty()

    # `pop` should NOT return a proxy, because the returned value is no longer in the dict
    mutable_value_third_ref = mutable_state.hashmap.pop("setdefault_mutable_key")
    assert not isinstance(mutable_value_third_ref, MutableProxy)
    assert_hashmap_dirty()
    mutable_value_third_ref.append("baz")  # pyright: ignore[reportAttributeAccessIssue]
    assert not mutable_state.dirty_vars
    # Unfortunately previous refs still will mark the state dirty... nothing doing about that
    assert mutable_value.pop()  # pyright: ignore[reportCallIssue]
    assert_hashmap_dirty()


def test_mutable_set(mutable_state: MutableTestState):
    """Test that mutable sets are tracked correctly.

    Args:
        mutable_state: A test state.
    """
    assert not mutable_state.dirty_vars

    def assert_set_dirty():
        assert mutable_state.dirty_vars == {"test_set"}
        mutable_state._clean()
        assert not mutable_state.dirty_vars

    # Test all set operations
    mutable_state.test_set.add(42)
    assert_set_dirty()
    mutable_state.test_set.update([1, 2, 3])
    assert_set_dirty()
    mutable_state.test_set.remove(42)
    assert_set_dirty()
    mutable_state.test_set.discard(3)
    assert_set_dirty()
    mutable_state.test_set.pop()
    assert_set_dirty()
    mutable_state.test_set.intersection_update([1, 2, 3])
    assert_set_dirty()
    mutable_state.test_set.difference_update([99])
    assert_set_dirty()
    mutable_state.test_set.symmetric_difference_update([102, 99])
    assert_set_dirty()
    mutable_state.test_set |= {1, 2, 3}
    assert_set_dirty()
    mutable_state.test_set &= {2, 3, 4}
    assert_set_dirty()
    mutable_state.test_set -= {2}
    assert_set_dirty()
    mutable_state.test_set ^= {42}
    assert_set_dirty()
    mutable_state.test_set.clear()
    assert_set_dirty()


def test_mutable_custom(mutable_state: MutableTestState):
    """Test that mutable custom types derived from Base are tracked correctly.

    Args:
        mutable_state: A test state.
    """
    assert not mutable_state.dirty_vars

    def assert_custom_dirty():
        assert mutable_state.dirty_vars == {"custom"}
        mutable_state._clean()
        assert not mutable_state.dirty_vars

    mutable_state.custom.foo = "bar"
    assert_custom_dirty()
    mutable_state.custom.array.append("42")
    assert_custom_dirty()
    mutable_state.custom.hashmap["key"] = "value"
    assert_custom_dirty()
    mutable_state.custom.test_set.add("foo")
    assert_custom_dirty()
    mutable_state.custom.custom.bar = "baz"
    assert_custom_dirty()


def test_mutable_backend(mutable_state: MutableTestState):
    """Test that mutable backend vars are tracked correctly.

    Args:
        mutable_state: A test state.
    """
    assert not mutable_state.dirty_vars

    def assert_custom_dirty():
        assert mutable_state.dirty_vars == {"_be_custom"}
        mutable_state._clean()
        assert not mutable_state.dirty_vars

    mutable_state._be_custom.foo = "bar"
    assert_custom_dirty()
    mutable_state._be_custom.array.append("baz")
    assert_custom_dirty()
    mutable_state._be_custom.hashmap["key"] = "value"
    assert_custom_dirty()
    mutable_state._be_custom.test_set.add("foo")
    assert_custom_dirty()
    mutable_state._be_custom.custom.bar = "baz"
    assert_custom_dirty()


@pytest.mark.parametrize(
    "copy_func",
    [
        copy.copy,
        copy.deepcopy,
    ],
)
def test_mutable_copy(mutable_state: MutableTestState, copy_func: Callable):
    """Test that mutable types are copied correctly.

    Args:
        mutable_state: A test state.
        copy_func: A copy function.
    """
    ms_copy = copy_func(mutable_state)
    assert ms_copy is not mutable_state
    for attr in ("array", "hashmap", "test_set", "custom"):
        assert getattr(ms_copy, attr) == getattr(mutable_state, attr)
        assert getattr(ms_copy, attr) is not getattr(mutable_state, attr)
    ms_copy.custom.array.append(42)
    assert "custom" in ms_copy.dirty_vars
    # The copy tracks its own changes.
    assert not mutable_state.dirty_vars


@pytest.mark.parametrize(
    "copy_func",
    [
        copy.copy,
        copy.deepcopy,
    ],
)
def test_mutable_copy_vars(mutable_state: MutableTestState, copy_func: Callable):
    """Test that mutable types are copied correctly.

    Args:
        mutable_state: A test state.
        copy_func: A copy function.
    """
    for attr in ("array", "hashmap", "test_set", "custom"):
        var_orig = getattr(mutable_state, attr)
        var_copy = copy_func(var_orig)
        assert var_orig is not var_copy
        assert var_orig == var_copy
        # copied vars should never be proxies, as they by definition are no longer attached to the state.
        assert not isinstance(var_copy, MutableProxy)


@pytest.mark.usefixtures("forked_registration_context")
def test_duplicate_substate_class(mocker: MockerFixture):
    # Neuter pytest escape hatch, because we want to test duplicate detection.
    mocker.patch("reflex.state.is_testing_env", return_value=False)
    # Neuter <locals> state handling since these _are_ defined inside a function.
    mocker.patch("reflex.state.BaseState._handle_local_def", return_value=False)
    with pytest.raises(ValueError):

        class TestState(BaseState):
            pass

        class ChildTestState(TestState):  # pyright: ignore [reportRedeclaration]
            pass

        class ChildTestState(TestState):  # noqa: F811
            pass

        return TestState


class Foo(Base):
    """A class containing a list of str."""

    tags: list[str] = ["123", "456"]


def test_json_dumps_with_mutables():
    """Test that json.dumps works with Base vars inside mutable types."""

    class MutableContainsBase(BaseState):
        items: list[Foo] = [Foo()]

    dict_val = MutableContainsBase().dict()
    assert isinstance(
        dict_val[MutableContainsBase.get_full_name()]["items" + FIELD_MARKER][0], Foo
    )
    val = json_dumps(dict_val)
    assert json.loads(val) == {
        MutableContainsBase.get_full_name(): {
            f"items{FIELD_MARKER}": [{"tags": ["123", "456"]}],
            **formatted_router_vars,
        }
    }


def test_reset_with_mutables():
    """Calling reset should always reset fields to a copy of the defaults."""
    default = [[0, 0], [0, 1], [1, 1]]
    copied_default = copy.deepcopy(default)

    class MutableResetState(BaseState):
        items: list[list[int]] = default

    instance = MutableResetState()
    assert instance.items.__wrapped__ is not default  # pyright: ignore [reportAttributeAccessIssue]
    assert instance.items == default == copied_default
    instance.items.append([3, 3])
    assert instance.items != default
    assert instance.items != copied_default

    instance.reset()
    assert instance.items.__wrapped__ is not default  # pyright: ignore [reportAttributeAccessIssue]
    assert instance.items == default == copied_default
    instance.items.append([3, 3])
    assert instance.items != default
    assert instance.items != copied_default

    instance.reset()
    assert instance.items.__wrapped__ is not default  # pyright: ignore [reportAttributeAccessIssue]
    assert instance.items == default == copied_default
    instance.items.append([3, 3])
    assert instance.items != default
    assert instance.items != copied_default


class Custom1(Base):
    """A custom class with a str field."""

    foo: str

    def set_foo(self, val: str):
        """Set the attribute foo.

        Args:
            val: The value to set.
        """
        self.foo = val

    def double_foo(self) -> str:
        """Concatenate foo with foo.

        Returns:
            foo + foo
        """
        return self.foo + self.foo


class Custom2(Base):
    """A custom class with a Custom1 field."""

    c1: Custom1 | None = None
    c1r: Custom1

    def set_c1r_foo(self, val: str):
        """Set the foo attribute of the c1 field.

        Args:
            val: The value to set.
        """
        self.c1r.set_foo(val)


class Custom3(Base):
    """A custom class with a Custom2 field."""

    c2: Custom2 | None = None
    c2r: Custom2


def test_state_union_optional():
    """Test that state can be defined with Union and Optional vars."""

    class UnionState(BaseState):
        int_float: int | float = 0
        opt_int: int | None
        c3: Custom3 | None
        c3i: Custom3  # implicitly required
        c3r: Custom3 = Custom3(c2r=Custom2(c1r=Custom1(foo="")))
        custom_union: Custom1 | Custom2 | Custom3 = Custom1(foo="")

    assert str(UnionState.c3.c2) == f'{UnionState.c3!s}?.["c2"]'  # pyright: ignore [reportOptionalMemberAccess]
    assert str(UnionState.c3.c2.c1) == f'{UnionState.c3!s}?.["c2"]?.["c1"]'  # pyright: ignore [reportOptionalMemberAccess]
    assert (
        str(UnionState.c3.c2.c1.foo) == f'{UnionState.c3!s}?.["c2"]?.["c1"]?.["foo"]'  # pyright: ignore [reportOptionalMemberAccess]
    )
    assert (
        str(UnionState.c3.c2.c1r.foo) == f'{UnionState.c3!s}?.["c2"]?.["c1r"]?.["foo"]'  # pyright: ignore [reportOptionalMemberAccess]
    )
    assert str(UnionState.c3.c2r.c1) == f'{UnionState.c3!s}?.["c2r"]?.["c1"]'  # pyright: ignore [reportOptionalMemberAccess]
    assert (
        str(UnionState.c3.c2r.c1.foo) == f'{UnionState.c3!s}?.["c2r"]?.["c1"]?.["foo"]'  # pyright: ignore [reportOptionalMemberAccess]
    )
    assert (
        str(UnionState.c3.c2r.c1r.foo)  # pyright: ignore [reportOptionalMemberAccess]
        == f'{UnionState.c3!s}?.["c2r"]?.["c1r"]?.["foo"]'
    )
    assert str(UnionState.c3i.c2) == f'{UnionState.c3i!s}?.["c2"]'
    assert str(UnionState.c3r.c2) == f'{UnionState.c3r!s}?.["c2"]'
    assert UnionState.custom_union.foo is not None  # pyright: ignore [reportAttributeAccessIssue]
    assert UnionState.custom_union.c1 is not None  # pyright: ignore [reportAttributeAccessIssue]
    assert UnionState.custom_union.c1r is not None  # pyright: ignore [reportAttributeAccessIssue]
    assert UnionState.custom_union.c2 is not None  # pyright: ignore [reportAttributeAccessIssue]
    assert UnionState.custom_union.c2r is not None  # pyright: ignore [reportAttributeAccessIssue]
    assert types.is_optional(UnionState.opt_int._var_type)  # pyright: ignore [reportAttributeAccessIssue, reportOptionalMemberAccess]
    assert types.is_union(UnionState.int_float._var_type)  # pyright: ignore [reportAttributeAccessIssue]


def test_set_base_field_via_setter():
    """When calling a setter on a Base instance, also track changes."""

    class BaseFieldSetterState(BaseState):
        c1: Custom1 = Custom1(foo="")
        c2: Custom2 = Custom2(c1r=Custom1(foo=""))

    bfss = BaseFieldSetterState()
    assert "c1" not in bfss.dirty_vars

    # Non-mutating function, not dirty
    bfss.c1.double_foo()
    assert "c1" not in bfss.dirty_vars

    # Mutating function, dirty
    bfss.c1.set_foo("bar")
    assert "c1" in bfss.dirty_vars
    bfss.dirty_vars.clear()
    assert "c1" not in bfss.dirty_vars

    # Mutating function from Base, dirty
    bfss.c1.foo = "bar"
    assert "c1" in bfss.dirty_vars
    bfss.dirty_vars.clear()
    assert "c1" not in bfss.dirty_vars

    # Assert identity of MutableProxy
    mp = bfss.c1
    assert isinstance(mp, MutableProxy)
    mp3 = bfss.c1
    assert mp is not mp3
    # Since none of these set calls had values, the state should not be dirty
    assert not bfss.dirty_vars

    # Chained Mutating function, dirty
    bfss.c2.set_c1r_foo("baz")
    assert "c2" in bfss.dirty_vars


def exp_is_hydrated(state: type[BaseState], is_hydrated: bool = True) -> dict[str, Any]:
    """Expected IS_HYDRATED delta that would be emitted by HydrateMiddleware.

    Args:
        state: the State that is hydrated.
        is_hydrated: whether the state is hydrated.

    Returns:
        dict similar to that returned by `State.get_delta` with IS_HYDRATED: is_hydrated
    """
    return {
        state.get_full_name(): {CompileVars.IS_HYDRATED + FIELD_MARKER: is_hydrated}
    }


class OnLoadState(State):
    """A test state with no return in handler."""

    num: int = 0

    @rx.event
    def test_handler(self):
        """Test handler."""
        self.num += 1


class OnLoadState2(State):
    """A test state with return in handler."""

    num: int = 0
    name: str

    @rx.event
    def test_handler(self):
        """Test handler that calls another handler.

        Yields:
            EventHandler to change name.
        """
        self.num += 1
        yield type(self).change_name
        yield type(self).change_name("other")

    @rx.event
    def change_name(self, name: str = "default"):
        """Test handler to change name."""
        self.name = name


class OnLoadState3(State):
    """A test state with async handler."""

    num: int = 0

    async def test_handler(self):
        """Test handler."""
        self.num += 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("test_state", "expected"),
    [
        (
            OnLoadState,
            [
                {OnLoadState.get_full_name(): {"num" + FIELD_MARKER: 1}},
                exp_is_hydrated(State, True),
            ],
        ),
        (
            OnLoadState2,
            [
                {OnLoadState2.get_full_name(): {"num" + FIELD_MARKER: 1}},
                exp_is_hydrated(State, True),
                {OnLoadState2.get_full_name(): {"name" + FIELD_MARKER: "default"}},
                {OnLoadState2.get_full_name(): {"name" + FIELD_MARKER: "other"}},
            ],
        ),
        (
            OnLoadState3,
            [
                {OnLoadState3.get_full_name(): {"num" + FIELD_MARKER: 1}},
                exp_is_hydrated(State, True),
            ],
        ),
    ],
)
async def test_preprocess(
    app_module_mock,
    token,
    test_state,
    expected,
    mocker: MockerFixture,
    mock_root_event_context: EventContext,
    mock_base_state_event_processor: BaseStateEventProcessor,
    emitted_deltas: list,
):
    """Test that a state hydrate event is processed correctly.

    Args:
        app_module_mock: The app module that will be returned by get_app().
        token: A token.
        test_state: State to process event.
        expected: Expected delta.
        mocker: pytest mock object.
        mock_root_event_context: The mock root event context.
        mock_base_state_event_processor: The event processor.
        emitted_deltas: List to capture emitted deltas.
    """
    app = app_module_mock.app = App(_state=State)
    app._state_manager = mock_root_event_context.state_manager

    def index():
        return "hello"

    app.add_page(index, on_load=test_state.test_handler)
    app._compile_page("index")

    on_load_internal_name = format.format_event_handler(
        OnLoadInternalState.on_load_internal  # pyright: ignore[reportArgumentType]
    )

    async with mock_base_state_event_processor as processor:
        on_load_future = await processor.enqueue(
            token,
            Event(
                name=on_load_internal_name,
                router_data={
                    RouteVar.PATH: "/",
                    RouteVar.ORIGIN: "/",
                    RouteVar.QUERY: {},
                },
            ),
        )
        await on_load_future.wait_all()

    # The processor chains all events: on_load_internal sets is_hydrated=False,
    # then the on_load handler runs, then set_is_hydrated(True) runs.
    # First delta: router + is_hydrated=False
    assert len(emitted_deltas) == 1 + len(expected)
    first_token, first_delta = emitted_deltas[0]
    assert first_token == token
    first_state_delta = first_delta[State.get_full_name()]
    assert first_state_delta.pop("rx_router_url" + FIELD_MARKER) is not None
    for router_var in constants.ROUTER_VARS:
        first_state_delta.pop(router_var + FIELD_MARKER, None)
    assert first_delta == exp_is_hydrated(State, False)

    # Find the deltas containing the test handler's state change
    for (delta_token, actual_delta), expected_delta in zip(
        emitted_deltas[1:], expected, strict=True
    ):
        assert delta_token == token
        assert actual_delta == expected_delta


@pytest.mark.asyncio
async def test_preprocess_multiple_load_events(
    app_module_mock,
    token,
    mocker: MockerFixture,
    mock_root_event_context: EventContext,
    mock_base_state_event_processor: BaseStateEventProcessor,
    emitted_deltas: list,
):
    """Test that a state hydrate event for multiple on-load events is processed correctly.

    Args:
        app_module_mock: The app module that will be returned by get_app().
        token: A token.
        mocker: pytest mock object.
        mock_root_event_context: The mock root event context.
        mock_base_state_event_processor: The event processor.
        emitted_deltas: List to capture emitted deltas.
    """
    app = app_module_mock.app = App(_state=State)
    app._state_manager = mock_root_event_context.state_manager

    def index():
        return "hello"

    app.add_page(index, on_load=[OnLoadState.test_handler, OnLoadState.test_handler])
    app._compile_page("index")

    on_load_internal_name = format.format_event_handler(
        OnLoadInternalState.on_load_internal  # pyright: ignore[reportArgumentType]
    )

    async with mock_base_state_event_processor as processor:
        await processor.enqueue(
            token,
            Event(
                name=on_load_internal_name,
                router_data={
                    RouteVar.PATH: "/",
                    RouteVar.ORIGIN: "/",
                    RouteVar.QUERY: {},
                },
            ),
        )
        await processor.join()

    # First delta: router + is_hydrated=False
    assert len(emitted_deltas) >= 2
    first_delta = emitted_deltas[0][1]
    first_state_delta = first_delta[State.get_full_name()]
    assert first_state_delta.pop("rx_router_url" + FIELD_MARKER) is not None
    for router_var in constants.ROUTER_VARS:
        first_state_delta.pop(router_var + FIELD_MARKER, None)
    assert first_delta == exp_is_hydrated(State, False)

    # Find deltas containing the test handler's state change (num incremented twice)
    handler_deltas = [
        d
        for _, d in emitted_deltas
        if OnLoadState.get_full_name() in d
        and "num" + FIELD_MARKER in d[OnLoadState.get_full_name()]
    ]
    assert len(handler_deltas) == 2
    assert handler_deltas[0][OnLoadState.get_full_name()]["num" + FIELD_MARKER] == 1
    assert handler_deltas[1][OnLoadState.get_full_name()]["num" + FIELD_MARKER] == 2

    # Find the delta that sets is_hydrated back to True
    hydrated_deltas = [
        d
        for _, d in emitted_deltas
        if State.get_full_name() in d
        and d[State.get_full_name()].get(CompileVars.IS_HYDRATED + FIELD_MARKER) is True
    ]
    assert len(hydrated_deltas) == 1


@pytest.mark.asyncio
async def test_get_state(token: str, attached_mock_event_context: EventContext):
    """Test that a get_state populates the top level state and delta calculation is correct.

    Args:
        token: A token.
        attached_mock_event_context: An event context with a state manager that has a TestState instance corresponding to the token.
    """
    state_manager = attached_mock_event_context.state_manager

    # Get instance of ChildState2.
    test_state = await state_manager.get_state(
        BaseStateToken(ident=token, cls=ChildState2)
    )
    assert isinstance(test_state, TestState)
    if isinstance(state_manager, (StateManagerMemory, StateManagerDisk)):
        # All substates are available
        assert tuple(sorted(test_state.substates)) == (
            ChildState.get_name(),
            ChildState2.get_name(),
            ChildState3.get_name(),
        )
    else:
        # Sibling states are only populated if they have computed vars
        assert tuple(sorted(test_state.substates)) == (
            ChildState2.get_name(),
            ChildState3.get_name(),
        )

    # Because ChildState3 has a computed var, it is always dirty, and always populated.
    grandchild_state3 = test_state.substates[ChildState3.get_name()].substates[
        GrandchildState3.get_name()
    ]
    assert isinstance(grandchild_state3, GrandchildState3)
    assert grandchild_state3.computed == ""

    # Get the child_state2 directly.
    child_state2_direct = test_state.get_substate([ChildState2.get_name()])
    child_state2_get_state = await test_state.get_state(ChildState2)
    # These should be the same object.
    assert child_state2_direct is child_state2_get_state

    # Get arbitrary GrandchildState.
    grandchild_state = await child_state2_get_state.get_state(GrandchildState)
    assert isinstance(grandchild_state, GrandchildState)

    # Now the original root should have all substates populated.
    assert tuple(sorted(test_state.substates)) == (
        ChildState.get_name(),
        ChildState2.get_name(),
        ChildState3.get_name(),
    )

    # ChildState should be retrievable
    child_state_direct = test_state.get_substate([ChildState.get_name()])
    child_state_get_state = await test_state.get_state(ChildState)
    # These should be the same object.
    assert child_state_direct is child_state_get_state

    # GrandchildState instance should be the same as the one retrieved from the child_state2.
    assert grandchild_state is child_state_direct.get_substate([
        GrandchildState.get_name()
    ])
    grandchild_state.value2 = "set_value"

    assert await test_state._get_resolved_delta() == {
        GrandchildState.get_full_name(): {
            "value2" + FIELD_MARKER: "set_value",
        },
        GrandchildState3.get_full_name(): {
            "computed" + FIELD_MARKER: "",
        },
    }

    # Get a fresh instance
    new_test_state = await state_manager.get_state(
        BaseStateToken(ident=token, cls=ChildState2)
    )
    assert isinstance(new_test_state, TestState)
    if isinstance(state_manager, (StateManagerMemory, StateManagerDisk)):
        # In memory, it's the same instance
        assert new_test_state is test_state
        test_state._clean()
        # All substates are available
        assert tuple(sorted(new_test_state.substates)) == (
            ChildState.get_name(),
            ChildState2.get_name(),
            ChildState3.get_name(),
        )
    else:
        # With redis, we get a whole new instance
        assert new_test_state is not test_state
        # Sibling states are only populated if they have computed vars
        assert tuple(sorted(new_test_state.substates)) == (
            ChildState2.get_name(),
            ChildState3.get_name(),
        )

    # Set a value on child_state2, should update cached var in grandchild_state2
    child_state2 = new_test_state.get_substate((ChildState2.get_name(),))
    child_state2.value = "set_c2_value"

    expected_delta = {
        ChildState2.get_full_name(): {
            "value" + FIELD_MARKER: "set_c2_value",
        },
        GrandchildState2.get_full_name(): {
            "cached" + FIELD_MARKER: "set_c2_value",
        },
    }
    if not isinstance(state_manager, (StateManagerMemory, StateManagerDisk)):
        # With redis this is a fresh instance which has not sent the uncached
        # GrandchildState3.computed yet; in memory it was sent by the delta above.
        expected_delta[GrandchildState3.get_full_name()] = {
            "computed" + FIELD_MARKER: "",
        }
    assert await new_test_state._get_resolved_delta() == expected_delta


@pytest.mark.asyncio
async def test_get_state_from_sibling_not_cached(
    token: str, attached_mock_event_context: EventContext
):
    """A test simulating update_vars_internal when setting cookies with computed vars.

    In that case, a sibling state, UpdateVarsInternalState handles the fetching
    of states that need to have values set. Only the states that have a computed
    var are pre-fetched (like Child3 in this test), so `get_state` needs to
    avoid refetching those already-cached states when getting substates,
    otherwise the set values will be overridden by the freshly deserialized
    version and lost.

    Explicit regression test for https://github.com/reflex-dev/reflex/issues/2851.

    Args:
        token: A token.
        attached_mock_event_context: An event context with a state manager that has a TestState instance corresponding to the token.
    """

    class Parent(BaseState):
        """A root state like rx.State."""

        parent_var: int = 0

    class Child(Parent):
        """A state simulating UpdateVarsInternalState."""

    class Child2(Parent):
        """An unconnected child state."""

    class Child3(Parent):
        """A child state with a computed var causing it to be pre-fetched.

        If child3_var gets set to a value, and `get_state` erroneously
        re-fetches it from redis, the value will be lost.
        """

        child3_var: int = 0

        @rx.var(cache=False)
        def v(self) -> None:
            pass

    class Grandchild3(Child3):
        """An extra layer of substate to catch an issue discovered in
        _determine_missing_parent_states while writing the regression test where
        invalid parent state names were being constructed.
        """

    class GreatGrandchild3(Grandchild3):
        """Fetching this state wants to also fetch Child3 as a missing parent.
        However, Child3 should already be cached in the state tree because it
        has a computed var.
        """

    state_manager = attached_mock_event_context.state_manager

    # Get the top level state via unconnected sibling.
    root = await state_manager.get_state(BaseStateToken(ident=token, cls=Child))
    # Set value in parent_var to assert it does not get refetched later.
    root.parent_var = 1

    if isinstance(state_manager, StateManagerRedis):
        # When redis is used, only states with computed vars are pre-fetched.
        assert Child2.get_name() not in root.substates
        assert Child3.get_name() in root.substates  # (due to @rx.var)

    # Get the unconnected sibling state, which will be used to `get_state` other instances.
    child = root.get_substate(Child.get_full_name().split("."))

    # Get an uncached child state.
    child2 = await child.get_state(Child2)
    assert child2.parent_var == 1

    # Set value on already-cached Child3 state (prefetched because it has a Computed Var).
    child3 = await child.get_state(Child3)
    child3.child3_var = 1

    # Get uncached great_grandchild3 state.
    great_grandchild3 = await child.get_state(GreatGrandchild3)

    # Assert that we didn't re-fetch the parent and child3 state from redis
    assert great_grandchild3.parent_var == 1
    assert great_grandchild3.child3_var == 1


# Save a reference to the rx.State to shadow the name State for testing.
RxState = State


def test_potentially_dirty_states():
    """Test that potentially_dirty_substates returns the correct substates.

    Even if the name "State" is shadowed, it should still work correctly.
    """

    class State(RxState):
        @computed_var
        def foo(self) -> str:
            return ""

    class C1(State):
        @computed_var
        def bar(self) -> str:
            return ""

    assert RxState._get_potentially_dirty_states() == set()
    assert State._get_potentially_dirty_states() == set()
    assert C1._get_potentially_dirty_states() == set()


@pytest.mark.asyncio
@pytest.mark.usefixtures("forked_registration_context")
async def test_router_var_dep(state_manager: StateManager, token: str) -> None:
    """Test that router var dependencies are correctly tracked.

    Args:
        state_manager: A state manager.
        token: A token.
    """

    class RouterVarParentState(State):
        """A parent state for testing router var dependency."""

    class RouterVarDepState(RouterVarParentState):
        """A state with a router var dependency."""

        @rx.var
        def foo(self) -> str:
            return self.router._page.params.get("foo", "")

    foo = RouterVarDepState.computed_vars["foo"]
    State._init_var_dependency_dicts()

    # Reading self.router recurses into the router property getter, so the
    # dependency lands on each of the per-field router vars.
    assert foo._deps(objclass=RouterVarDepState) == {
        RouterVarDepState.get_full_name(): set(constants.ROUTER_VARS)
    }
    for router_var in constants.ROUTER_VARS:
        assert (RouterVarDepState, "foo") in State._var_dependencies[router_var]

    # Get state from state manager.
    rx_state = await state_manager.get_state(BaseStateToken(ident=token, cls=State))
    assert RouterVarParentState.get_name() in rx_state.substates
    parent_state = rx_state.substates[RouterVarParentState.get_name()]
    assert RouterVarDepState.get_name() in parent_state.substates
    state = parent_state.substates[RouterVarDepState.get_name()]

    assert state.dirty_vars == set()

    # Reassign router var
    state.router = state.router
    assert rx_state.dirty_vars == set(constants.ROUTER_VARS)
    assert state.dirty_vars == {"foo"}
    assert parent_state.dirty_substates == {RouterVarDepState.get_name()}


@pytest.mark.parametrize("name", constants.ROUTER_VARS)
def test_router_field_names_are_reserved(name):
    """A state cannot replace framework-owned router storage.

    The router fields are declared on `BaseState`, so their names are reserved
    like any other framework member.
    """
    with pytest.raises(StateValueError, match=name):
        type(
            "InvalidRouterState",
            (State,),
            {"__module__": __name__, "__annotations__": {name: int}, name: 1},
        )


@pytest.mark.usefixtures("forked_registration_context")
def test_router_var_dep_legacy_string() -> None:
    """An explicit deps=["router"] still fires when any router var changes.

    The `router` base var was split into per-field vars; a legacy string dep
    on "router" is expanded to all of them (with a deprecation warning).
    """

    class LegacyRouterDepState(State):
        """A state with a legacy string dependency on the router var."""

        @rx.var(deps=["router"], auto_deps=False)
        def foo(self) -> str:
            return self.router.url.path

    for router_var in constants.ROUTER_VARS:
        assert (LegacyRouterDepState, "foo") in State._var_dependencies[router_var]
    assert "router" not in State._var_dependencies


@pytest.mark.usefixtures("forked_registration_context")
def test_router_var_dep_legacy_string_still_compiles() -> None:
    """An app declaring deps=["router"] must still pass dependency validation.

    `_validate_var_dependencies` checks the raw `_deps()` names against
    `state_cls.vars` rather than the expanded registrations, so the deprecated
    string only keeps working while `router` is itself listed as a var.
    """

    class LegacyRouterCompileState(State):
        """A state with a legacy string dependency on the router var."""

        @rx.var(deps=["router"], auto_deps=False)
        def foo(self) -> str:
            return self.router.url.path

    assert constants.ROUTER in State.vars
    # Raises VarDependencyError if the dependency does not resolve to a var.
    App()._validate_var_dependencies()


@pytest.mark.asyncio
async def test_get_var_value_of_the_whole_router() -> None:
    """`get_var_value(State.router)` must hand back the composed RouterData.

    The switchboard renders as an object literal over the five per-field vars,
    so it has no field of its own to read. Without naming the `router`
    attribute it stands for, this raised UnretrievableVarValueError, while a
    state with a single `router` base var resolved it.
    """
    state = State(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]

    router = await state.get_var_value(State.router)

    assert isinstance(router, RouterData)
    # The per-field vars resolve too, which the pre-split single var could not do.
    assert await state.get_var_value(State.router.route_id) == router.route_id
    assert (
        await state.get_var_value(State.router.session)
    ).client_token == router.session.client_token


@pytest.mark.usefixtures("forked_registration_context")
def test_router_var_dep_does_not_warn_for_the_var_form(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only the legacy string form is deprecated, and it must name the var.

    `State.router` carries the per-field names as well as `router` itself, so
    the expansion has nothing to warn about; `deps=["router"]` arrives with
    only `router` and does. The warning has to identify the computed var,
    because the lazy dep scan means the reported caller frame is unrelated to
    the declaration.
    """
    # `console.deprecate` logs and dedupes rather than printing, so record the
    # calls instead of scraping output.
    deprecations: list[str] = []
    monkeypatch.setattr(
        "reflex.state.console.deprecate",
        lambda *, feature_name, **kwargs: deprecations.append(feature_name),
    )

    class VarFormRouterDepState(State):
        """A state depending on the router through the Var."""

        @rx.var(deps=[State.router], auto_deps=False)
        def from_var(self) -> str:
            return ""

    assert deprecations == []

    class StringFormRouterDepState(State):
        """A state depending on the router through the legacy string."""

        @rx.var(deps=["router"], auto_deps=False)
        def from_string(self) -> str:
            return ""

    assert len(deprecations) == 1
    assert "StringFormRouterDepState.from_string" in deprecations[0]


@pytest.mark.usefixtures("forked_registration_context")
def test_router_var_dep_whole_router() -> None:
    """deps=[State.router] must track every per-field router var.

    The switchboard is composed of the five per-field vars, so its VarData
    must carry all five field names; if it reported only one, a cached var
    declaring the whole router would go stale when any other router field
    changed -- a reconnect updates the session without touching the URL, for
    instance.
    """

    class WholeRouterDepState(State):
        """A state depending on the whole router var."""

        @rx.var(deps=[State.router], auto_deps=False)
        def summary(self) -> str:
            return ""

    # The declared set also names `router` itself, the switchboard the five
    # fields were read through; it is expanded away before registration.
    assert WholeRouterDepState.computed_vars["summary"]._static_deps == {
        State.get_full_name(): {constants.ROUTER, *constants.ROUTER_VARS}
    }
    for router_var in constants.ROUTER_VARS:
        assert (WholeRouterDepState, "summary") in State._var_dependencies[router_var]
    # `router` has no backing field, so nothing may be registered against it --
    # it would never be dirtied and the dependent var would go stale.
    assert (WholeRouterDepState, "summary") not in State._var_dependencies.get(
        constants.ROUTER, set()
    )


def test_router_is_listed_as_a_var_and_inherited_by_substates() -> None:
    """`router` is usable as a Var, so it is listed in vars and inherited.

    It has no backing field of its own, so it must stay out of anything that
    serializes vars: the switchboard resolves to the root state's per-field
    base vars instead.
    """

    class RouterVarListingState(State):
        """A substate that only inherits the router."""

    assert constants.ROUTER in State.vars
    assert constants.ROUTER in RouterVarListingState.vars
    assert constants.ROUTER not in State.base_vars
    assert constants.ROUTER not in State.computed_vars

    # The substate's entry is the root's switchboard, resolving to the root's
    # per-field base vars rather than to anything on the substate.
    router_var = RouterVarListingState.vars[constants.ROUTER]
    assert isinstance(router_var, RouterDataVar)
    assert router_var.equals(State.router)
    assert str(router_var.route_id) == str(State.rx_router_route_id)


def test_update_router_vars_ignores_omitted_static_keys(
    test_state: TestState,
) -> None:
    """A navigation-only payload must not reset the connection-scoped vars.

    A router_data carrying only the navigation keys says nothing about the
    session or headers; treating the omission as a change would wipe them to
    their defaults and ship a destructive delta.

    Args:
        test_state: A state.
    """
    full_router_data = {
        RouteVar.PATH: "/a",
        RouteVar.ORIGIN: "/a",
        RouteVar.QUERY: {},
        RouteVar.CLIENT_TOKEN: "tok",
        RouteVar.SESSION_ID: "sid1",
        RouteVar.CLIENT_IP: "127.0.0.1",
        RouteVar.HEADERS: {"origin": "http://localhost:3000", "cookie": "a=b"},
    }
    test_state._update_router_vars(full_router_data, {})
    test_state._clean()

    navigation_only = {
        RouteVar.PATH: "/b",
        RouteVar.ORIGIN: "/b",
        RouteVar.QUERY: {},
    }
    merged = test_state._update_router_vars(navigation_only, full_router_data)
    assert test_state.dirty_vars & set(constants.ROUTER_VARS) == {
        "rx_router_page",
        "rx_router_url",
        "rx_router_route_id",
    }
    assert test_state.router.session.client_token == "tok"
    assert test_state.router.session.session_id == "sid1"
    assert test_state.router.headers.cookie == "a=b"
    # The rebuilt navigation vars keep the host from the headers the payload
    # omitted, rather than being reconstructed from the partial dict alone.
    assert test_state.router.url.origin == "http://localhost:3000"
    assert test_state.router.url.path == "/b"
    assert test_state.router.page.host == "http://localhost:3000"
    # The merged data is what the caller stores, so the omitted keys are still
    # there to compare against next time.
    assert merged[RouteVar.CLIENT_TOKEN] == "tok"
    assert merged[RouteVar.HEADERS] == full_router_data[RouteVar.HEADERS]

    # A second consecutive partial payload still has the full picture.
    test_state._clean()
    merged2 = test_state._update_router_vars(
        {RouteVar.PATH: "/c", RouteVar.ORIGIN: "/c", RouteVar.QUERY: {}}, merged
    )
    assert test_state.router.url.origin == "http://localhost:3000"
    assert test_state.router.session.client_token == "tok"
    assert merged2[RouteVar.HEADERS] == full_router_data[RouteVar.HEADERS]


def test_update_router_vars_non_origin_header_leaves_navigation_clean(
    test_state: TestState,
) -> None:
    """Only the origin header feeds the page/URL, so other headers leave them alone.

    Args:
        test_state: A state.
    """
    router_data = {
        RouteVar.PATH: "/a",
        RouteVar.ORIGIN: "/a",
        RouteVar.QUERY: {},
        RouteVar.HEADERS: {"origin": "http://localhost:3000", "cookie": "a=b"},
    }
    test_state._update_router_vars(router_data, {})
    test_state._clean()

    new_cookie = {
        **router_data,
        RouteVar.HEADERS: {"origin": "http://localhost:3000", "cookie": "c=d"},
    }
    test_state._update_router_vars(new_cookie, router_data)
    assert test_state.dirty_vars & set(constants.ROUTER_VARS) == {"rx_router_headers"}


def test_update_router_vars_granular_delta(test_state: TestState) -> None:
    """_update_router_vars only dirties the vars whose source keys changed.

    Args:
        test_state: A state.
    """
    full_router_data = {
        RouteVar.PATH: "/a",
        RouteVar.ORIGIN: "/a",
        RouteVar.QUERY: {},
        RouteVar.CLIENT_TOKEN: "tok",
        RouteVar.SESSION_ID: "sid1",
        RouteVar.CLIENT_IP: "127.0.0.1",
        RouteVar.HEADERS: {"origin": "http://localhost:3000"},
    }
    test_state._update_router_vars(full_router_data, {})
    assert set(constants.ROUTER_VARS) <= test_state.dirty_vars
    test_state._clean()

    # Navigation: only the navigation-scoped vars are rebuilt.
    nav_router_data = {**full_router_data, RouteVar.PATH: "/b", RouteVar.ORIGIN: "/b"}
    test_state._update_router_vars(nav_router_data, full_router_data)
    assert test_state.dirty_vars & set(constants.ROUTER_VARS) == {
        "rx_router_page",
        "rx_router_url",
        "rx_router_route_id",
    }
    assert test_state.router.url.path == "/b"
    assert test_state.router.session.session_id == "sid1"
    test_state._clean()

    # Reconnect: only the session var is rebuilt.
    reconnect_router_data = {**nav_router_data, RouteVar.SESSION_ID: "sid2"}
    test_state._update_router_vars(reconnect_router_data, nav_router_data)
    assert test_state.dirty_vars & set(constants.ROUTER_VARS) == {"rx_router_session"}
    assert test_state.router.session.session_id == "sid2"
    test_state._clean()

    # A reconnect through another backend url also rebuilds only the session.
    moved_router_data = {
        **reconnect_router_data,
        RouteVar.BACKEND_URL: "https://app.example.com/",
    }
    test_state._update_router_vars(moved_router_data, reconnect_router_data)
    assert test_state.dirty_vars & set(constants.ROUTER_VARS) == {"rx_router_session"}
    assert test_state.router.session.backend_url == "https://app.example.com/"
    test_state._clean()
    reconnect_router_data = moved_router_data

    # Header change: headers, and the page/URL whose host derives from them.
    # route_id derives from the path alone, so it is left clean.
    new_headers_router_data = {
        **reconnect_router_data,
        RouteVar.HEADERS: {"origin": "http://example.com"},
    }
    test_state._update_router_vars(new_headers_router_data, reconnect_router_data)
    assert test_state.dirty_vars & set(constants.ROUTER_VARS) == {
        "rx_router_headers",
        "rx_router_page",
        "rx_router_url",
    }
    assert test_state.router.url.origin == "http://example.com"
    test_state._clean()

    # Keys that differ but derive the same values leave every var clean: an
    # absent key and an empty one both produce the default, and dirtying on
    # that alone would mark the state touched and persist it.
    equivalent_router_data = {
        k: v for k, v in new_headers_router_data.items() if k != RouteVar.QUERY
    }
    test_state._update_router_vars(equivalent_router_data, new_headers_router_data)
    assert test_state.dirty_vars & set(constants.ROUTER_VARS) == set()


@pytest.mark.asyncio
async def test_setvar(
    state_manager: StateManager,
    token: str,
    mock_base_state_event_processor: BaseStateEventProcessor,
):
    """Test that setvar works correctly.

    Args:
        state_manager: A state manager instance.
        token: A token.
        mock_base_state_event_processor: The event processor.
    """
    # Set Var in same state (with Var type casting)
    events = Event.from_event_type([
        TestState.set_num1(42),
        TestState.set_num2(4.2),
    ])
    async with mock_base_state_event_processor as processor:
        for fut in asyncio.as_completed(await processor.enqueue_many(token, *events)):
            await fut
        await processor.join(1)

    if environment.REFLEX_OPLOCK_ENABLED.get():
        await state_manager.close()

    state = await state_manager.get_state(BaseStateToken(ident=token, cls=TestState))
    assert isinstance(state, TestState)
    assert state.num1 == 42
    assert math.isclose(state.num2, 4.2)

    # Set Var in parent state
    events = Event.from_event_type([GrandchildState.setvar("array", [43])])
    async with mock_base_state_event_processor as processor:
        await (await processor.enqueue(token, events[0]))

    if environment.REFLEX_OPLOCK_ENABLED.get():
        await state_manager.close()

    state = await state_manager.get_state(BaseStateToken(ident=token, cls=TestState))
    assert isinstance(state, TestState)
    assert state.array == [43]

    # Cannot setvar for non-existent var
    with pytest.raises(AttributeError):
        TestState.setvar("non_existent_var")

    # Cannot setvar for computed vars
    with pytest.raises(AttributeError):
        TestState.setvar("sum")

    # Cannot setvar with non-string
    with pytest.raises(ValueError):
        TestState.setvar(42, 42)


def test_setvar_async_setter():
    """Test that overridden async setters raise Exception when used with setvar."""
    with pytest.raises(NotImplementedError):
        TestState.setvar("asynctest", 42)


@pytest.mark.parametrize(
    ("expiration_kwargs", "expected_values"),
    [
        (
            {"redis_lock_expiration": 20000},
            (
                20000,
                constants.Expiration.TOKEN,
                constants.Expiration.LOCK_WARNING_THRESHOLD,
            ),
        ),
        (
            {"redis_lock_expiration": 50000, "redis_token_expiration": 5600},
            (50000, 5600, constants.Expiration.LOCK_WARNING_THRESHOLD),
        ),
        (
            {"redis_token_expiration": 7600},
            (
                constants.Expiration.LOCK,
                7600,
                constants.Expiration.LOCK_WARNING_THRESHOLD,
            ),
        ),
        (
            {"redis_lock_expiration": 50000, "redis_lock_warning_threshold": 1500},
            (50000, constants.Expiration.TOKEN, 1500),
        ),
        (
            {"redis_token_expiration": 5600, "redis_lock_warning_threshold": 3000},
            (constants.Expiration.LOCK, 5600, 3000),
        ),
        (
            {
                "redis_lock_expiration": 50000,
                "redis_token_expiration": 5600,
                "redis_lock_warning_threshold": 2000,
            },
            (50000, 5600, 2000),
        ),
    ],
)
@pytest.mark.usefixtures("forked_registration_context")
def test_redis_state_manager_config_knobs(tmp_path, expiration_kwargs, expected_values):
    proj_root = tmp_path / "project1"
    proj_root.mkdir()

    config_items = ",\n    ".join(
        f"{key} = {value}" for key, value in expiration_kwargs.items()
    )

    config_string = f"""
import reflex as rx
config = rx.Config(
    app_name="project1",
    redis_url="redis://localhost:6379",
    state_manager_mode="redis",
    {config_items}
)
"""
    (proj_root / "rxconfig.py").write_text(dedent(config_string))

    with chdir(proj_root):
        # reload config for each parameter to avoid stale values
        reflex_base.config.reload_config()

        state_manager = StateManagerRedis(redis=mock_redis())
        assert state_manager.lock_expiration == expected_values[0]  # pyright: ignore [reportAttributeAccessIssue]
        assert state_manager.token_expiration == expected_values[1]  # pyright: ignore [reportAttributeAccessIssue]
        assert state_manager.lock_warning_threshold == expected_values[2]  # pyright: ignore [reportAttributeAccessIssue]


@pytest.mark.parametrize(
    ("redis_lock_expiration", "redis_lock_warning_threshold"),
    [
        (10000, 10000),
        (20000, 30000),
    ],
)
@pytest.mark.usefixtures("forked_registration_context")
def test_redis_state_manager_config_knobs_invalid_lock_warning_threshold(
    tmp_path, redis_lock_expiration, redis_lock_warning_threshold
):
    proj_root = tmp_path / "project1"
    proj_root.mkdir()

    config_string = f"""
import reflex as rx
config = rx.Config(
    app_name="project1",
    redis_url="redis://localhost:6379",
    state_manager_mode="redis",
    redis_lock_expiration = {redis_lock_expiration},
    redis_lock_warning_threshold = {redis_lock_warning_threshold},
)
    """

    (proj_root / "rxconfig.py").write_text(dedent(config_string))

    with chdir(proj_root):
        # reload config for each parameter to avoid stale values
        reflex_base.config.reload_config()

        with pytest.raises(InvalidLockWarningThresholdError):
            StateManagerRedis(redis=mock_redis())
        del sys.modules[constants.Config.MODULE]


def test_state_manager_create_respects_explicit_memory_mode_with_redis_url(
    tmp_path, monkeypatch: pytest.MonkeyPatch
):
    proj_root = tmp_path / "project1"
    proj_root.mkdir()

    config_string = """
import reflex as rx
config = rx.Config(
    app_name="project1",
)
    """

    (proj_root / "rxconfig.py").write_text(dedent(config_string))
    monkeypatch.setenv("REFLEX_STATE_MANAGER_MODE", "memory")
    monkeypatch.setenv("REFLEX_REDIS_URL", "redis://localhost:6379")

    with chdir(proj_root):
        reflex_base.config.reload_config()
        monkeypatch.setattr(prerequisites, "get_redis", mock_redis)
        state_manager = StateManager.create()
        assert isinstance(state_manager, StateManagerMemory)

        del sys.modules[constants.Config.MODULE]


def test_auto_setters_off(tmp_path):
    proj_root = tmp_path / "project1"
    proj_root.mkdir()

    config_string = """
import reflex as rx
config = rx.Config(
    app_name="project1",
    state_auto_setters=False,
)
    """

    (proj_root / "rxconfig.py").write_text(dedent(config_string))

    with chdir(proj_root):
        # reload config for each parameter to avoid stale values
        reflex_base.config.reload_config()
        from reflex.state import State

        class TestState(State):
            """A test state."""

            num: int = 0

        assert list(TestState.event_handlers) == ["setvar"]


def test_auto_setters_on(tmp_path):
    proj_root = tmp_path / "project1"
    proj_root.mkdir()

    config_string = """
import reflex as rx
config = rx.Config(
    app_name="project1",
    state_auto_setters=True,
)
    """

    (proj_root / "rxconfig.py").write_text(dedent(config_string))

    with chdir(proj_root):
        # reload config for each parameter to avoid stale values
        reflex_base.config.reload_config()
        from reflex.state import State

        class TestState(State):
            """A test state."""

            num: int = 0

        assert "set_num" in TestState.event_handlers
        assert "setvar" in TestState.event_handlers


def shared_explicit_callback() -> EventSpec:
    """A module-level callback that a state also exposes as an attribute.

    Returns:
        The event to run.
    """
    return rx.console_log("shared")


def test_explicit_event_handlers(tmp_path, forked_registration_context):
    """With state_explicit_event_handlers, undecorated methods stay plain methods."""
    proj_root = tmp_path / "project1"
    proj_root.mkdir()

    config_string = """
import reflex as rx
config = rx.Config(
    app_name="project1",
    state_explicit_event_handlers=True,
)
    """

    (proj_root / "rxconfig.py").write_text(dedent(config_string))

    with chdir(proj_root):
        reflex_base.config.reload_config()
        from reflex.state import State

        class ExplicitMixin(State, mixin=True):
            @rx.event
            def mixin_handler(self):
                pass

            def mixin_helper(self) -> int:
                return 1

        # Named like the attribute it is exposed as, like a class-body method.
        def made_callback() -> EventSpec:
            return rx.console_log("made")

        made = made_callback

        class ExplicitCallbacks:
            @staticmethod
            def refresh() -> EventSpec:
                return rx.console_log("refresh")

        class ExplicitState(ExplicitMixin, State):
            num: int = 0
            shared_explicit_callback = shared_explicit_callback
            made_callback = made
            refresh = ExplicitCallbacks.refresh

            @rx.event
            def handler(self):
                self.num += 1

            @rx.event(background=True)
            async def bg_handler(self):
                pass

            def helper(self) -> int:
                return self.num + self.mixin_helper()

        assert sorted(ExplicitState.event_handlers) == [
            "bg_handler",
            "handler",
            "mixin_handler",
            "setvar",
        ]
        assert isinstance(ExplicitState.handler, EventHandler)
        assert isinstance(ExplicitState.bg_handler, EventHandler)
        assert isinstance(ExplicitState.mixin_handler, EventHandler)
        assert isinstance(ExplicitState.helper, FunctionType)
        assert isinstance(ExplicitState.mixin_helper, FunctionType)
        assert ExplicitState(_reflex_internal_init=True).helper() == 1  # pyright: ignore [reportCallIssue]

        # Wiring an undecorated method to a trigger names the missing decorator
        # instead of calling it with the component as `self`.
        hint = (
            "Decorate it with `@rx.event`: with `state_explicit_event_handlers` enabled, "
            "undecorated methods stay plain methods. "
            "See https://reflex.dev/docs/events/events-overview/#explicit-event-handlers"
        )
        for trigger, method in (
            (ExplicitState.helper, ExplicitState.helper),
            (ExplicitState.mixin_helper, ExplicitState.mixin_helper),
            (lambda: ExplicitState.helper, ExplicitState.helper),
            (lambda: ExplicitState.mixin_helper, ExplicitState.mixin_helper),
        ):
            with pytest.raises(EventHandlerValueError) as exc_info:
                rx.button(on_click=trigger)
            assert str(exc_info.value) == (
                f"{method.__qualname__} is wired to on_click but is not an event handler. {hint}"
            )

        with pytest.raises(EventHandlerValueError) as exc_info:
            rx.App().add_page(
                lambda: rx.text("x"), route="/load", on_load=ExplicitState.helper
            )
        assert str(exc_info.value) == (
            f"{ExplicitState.helper.__qualname__} is wired to on_load "
            f"but is not an event handler. {hint}"
        )

        # A callback the state merely exposes stays usable as a trigger elsewhere.
        rx.button(on_click=shared_explicit_callback)
        rx.button(on_click=made_callback)
        rx.button(on_click=ExplicitCallbacks.refresh)
        rx.button(on_click=ExplicitState.refresh)

        # Built-in states are unaffected.
        assert "on_load_internal" in OnLoadInternalState.event_handlers


def test_state_flags_from_env_without_config(monkeypatch):
    """A State defined before any config load honors the REFLEX_* env var."""
    monkeypatch.setenv("REFLEX_STATE_EXPLICIT_EVENT_HANDLERS", "true")

    with RegistrationContext():

        class WorkerState(State):
            def helper(self):
                pass

        assert "helper" not in WorkerState.event_handlers


def test_explicit_event_handlers_keep_decorator_above_event(monkeypatch):
    """A handler under a functools.wraps decorator stays a handler in explicit mode."""
    monkeypatch.setenv("REFLEX_STATE_EXPLICIT_EVENT_HANDLERS", "true")

    def passthrough(fn):
        @functools.wraps(fn)
        def wrapper(self, *args, **kwargs):
            return fn(self, *args, **kwargs)

        return wrapper

    with RegistrationContext():

        class StackedState(State):
            @passthrough
            @rx.event
            def save(self):
                pass

        assert "save" in StackedState.event_handlers


def test_reload_config_resets_state_flags(tmp_path, forked_registration_context):
    """Reloading a project does not leak the previous project's State-class flags.

    A State defined in rxconfig.py ahead of its Config must see the default
    (implicit) handler mode even if the previously loaded Config enabled
    state_explicit_event_handlers.
    """
    explicit_root = tmp_path / "explicit"
    explicit_root.mkdir()
    (explicit_root / "rxconfig.py").write_text(
        dedent(
            """
            import reflex as rx
            config = rx.Config(app_name="explicit", state_explicit_event_handlers=True)
            """
        )
    )
    implicit_root = tmp_path / "implicit"
    implicit_root.mkdir()
    (implicit_root / "rxconfig.py").write_text(
        dedent(
            """
            import reflex as rx


            class RxconfigImplicitState(rx.State):
                def implicit_handler(self):
                    pass


            config = rx.Config(app_name="implicit")
            """
        )
    )

    with chdir(explicit_root):
        reflex_base.config.reload_config()
        assert reflex_base.config.get_state_explicit_event_handlers() is True

    with chdir(implicit_root):
        reflex_base.config.reload_config()
        state_cls = sys.modules[constants.Config.MODULE].RxconfigImplicitState
        assert "implicit_handler" in state_cls.event_handlers
        del sys.modules[constants.Config.MODULE]


def test_state_in_rxconfig_after_config_honors_flags(
    tmp_path, forked_registration_context
):
    """A State defined in rxconfig.py after its Config uses that Config's flags."""
    proj_root = tmp_path / "project1"
    proj_root.mkdir()
    (proj_root / "rxconfig.py").write_text(
        dedent(
            """
            import reflex as rx

            config = rx.Config(app_name="project1", state_explicit_event_handlers=True)


            class RxconfigPostConfigState(rx.State):
                def helper(self):
                    pass
            """
        )
    )

    with chdir(proj_root):
        reflex_base.config.reload_config()
        state_cls = sys.modules[constants.Config.MODULE].RxconfigPostConfigState
        assert "helper" not in state_cls.event_handlers
        del sys.modules[constants.Config.MODULE]


def test_state_flags_are_per_registration_context(
    tmp_path, forked_registration_context
):
    """Each RegistrationContext resolves State-class flags from its own Config."""
    explicit_root = tmp_path / "explicit"
    explicit_root.mkdir()
    (explicit_root / "rxconfig.py").write_text(
        dedent(
            """
            import reflex as rx
            config = rx.Config(app_name="explicit", state_explicit_event_handlers=True)
            """
        )
    )
    implicit_root = tmp_path / "implicit"
    implicit_root.mkdir()
    (implicit_root / "rxconfig.py").write_text(
        dedent(
            """
            import reflex as rx
            config = rx.Config(app_name="implicit")
            """
        )
    )

    with chdir(explicit_root):
        reflex_base.config.reload_config()

    with chdir(implicit_root), RegistrationContext():
        reflex_base.config.reload_config()

        class ImplicitContextState(State):
            def handler(self):
                pass

        assert "handler" in ImplicitContextState.event_handlers

    # Back on the explicit context: its Config is untouched by the other context.
    class ExplicitContextState(State):
        def helper(self):
            pass

    assert "helper" not in ExplicitContextState.event_handlers
    del sys.modules[constants.Config.MODULE]


def test_state_defined_in_rxconfig_does_not_crash(tmp_path):
    """A State subclass defined in rxconfig.py must not crash config loading.

    Regression: _init_var read get_config().state_auto_setters at class-creation
    time, which re-entered config loading while rxconfig was still importing and
    raised AttributeError because the rxconfig module had no `config` attribute
    yet.
    """
    proj_root = tmp_path / "project1"
    proj_root.mkdir()

    config_string = """
import reflex as rx


class RxconfigDefinedState(rx.State):
    n: int = 0


config = rx.Config(
    app_name="project1",
)
"""

    (proj_root / "rxconfig.py").write_text(dedent(config_string))

    with chdir(proj_root):
        # Must not raise (previously raised AttributeError mid-import).
        reflex_base.config.reload_config()
        del sys.modules[constants.Config.MODULE]


def test_state_in_rxconfig_honors_env_auto_setters(tmp_path, monkeypatch):
    """A State defined in rxconfig.py (pre-config) honors REFLEX_STATE_AUTO_SETTERS.

    During rxconfig import no Config is loaded on the context yet, so
    get_state_auto_setters falls back to the env var.
    """
    monkeypatch.setenv("REFLEX_STATE_AUTO_SETTERS", "true")

    proj_root = tmp_path / "project1"
    proj_root.mkdir()
    config_string = """
import reflex as rx


class RxconfigEnvSetterState(rx.State):
    n: int = 0


config = rx.Config(app_name="project1")
"""
    (proj_root / "rxconfig.py").write_text(dedent(config_string))

    with chdir(proj_root):
        reflex_base.config.reload_config()
        state_cls = sys.modules[constants.Config.MODULE].RxconfigEnvSetterState
        assert "set_n" in state_cls.event_handlers
        del sys.modules[constants.Config.MODULE]


def test_state_in_rxconfig_defaults_to_no_auto_setters(tmp_path, monkeypatch):
    """A State defined in rxconfig.py gets no auto-setters by default (pre-config)."""
    monkeypatch.delenv("REFLEX_STATE_AUTO_SETTERS", raising=False)

    proj_root = tmp_path / "project1"
    proj_root.mkdir()
    config_string = """
import reflex as rx


class RxconfigNoSetterState(rx.State):
    n: int = 0


config = rx.Config(app_name="project1")
"""
    (proj_root / "rxconfig.py").write_text(dedent(config_string))

    with chdir(proj_root):
        reflex_base.config.reload_config()
        state_cls = sys.modules[constants.Config.MODULE].RxconfigNoSetterState
        assert list(state_cls.event_handlers) == ["setvar"]
        del sys.modules[constants.Config.MODULE]


def test_state_auto_setters_cache_tracks_reload(tmp_path):
    """The cached state_auto_setters value follows config reloads (no stale flag)."""
    proj_root = tmp_path / "project1"
    proj_root.mkdir()
    rxconfig_path = proj_root / "rxconfig.py"
    off_config = """
import reflex as rx
config = rx.Config(app_name="project1", state_auto_setters=False)
"""
    on_config = """
import reflex as rx
config = rx.Config(app_name="project1", state_auto_setters=True)
"""

    with chdir(proj_root):
        rxconfig_path.write_text(dedent(off_config))
        reflex_base.config.reload_config()
        from reflex.state import State

        class ReloadOffState(State):
            num: int = 0

        assert list(ReloadOffState.event_handlers) == ["setvar"]

        rxconfig_path.write_text(dedent(on_config))
        reflex_base.config.reload_config()

        class ReloadOnState(State):
            num: int = 0

        assert "set_num" in ReloadOnState.event_handlers
        del sys.modules[constants.Config.MODULE]


class MixinState(State, mixin=True):
    """A mixin state for testing."""

    num: int = 0
    _backend: int = 0
    _backend_no_default: dict

    @rx.var
    def computed(self) -> str:
        """A computed var on mixin state.

        Returns:
            A computed value.
        """
        return ""


class UsesMixinState(MixinState, State):
    """A state that uses the mixin state."""


class ChildUsesMixinState(UsesMixinState):
    """A child state that uses the mixin state."""


class ChildMixinState(ChildUsesMixinState, mixin=True):
    """A mixin state that inherits from a concrete state that uses mixins."""


class GrandchildUsesMixinState(ChildMixinState):
    """A grandchild state that uses the mixin state."""


class BareMixin:
    """A bare mixin which does not inherit from rx.State."""

    _bare_mixin: int = 0


class BareStateMixin(BareMixin, rx.State, mixin=True):
    """A state mixin that uses a bare mixin."""


class BareMixinState(BareStateMixin, State):
    """A state that uses a bare mixin."""


class ChildBareMixinState(BareMixinState):
    """A child state that uses a bare mixin."""


def test_mixin_state() -> None:
    """Test that a mixin state works correctly."""
    assert "num" in UsesMixinState.base_vars
    assert "num" in UsesMixinState.vars
    fields = UsesMixinState.get_fields()
    assert fields["_backend"]._owner is UsesMixinState
    assert fields["_backend_no_default"]._owner is UsesMixinState

    assert "computed" in UsesMixinState.computed_vars
    assert "computed" in UsesMixinState.vars

    state = UsesMixinState(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    assert state._backend == 0
    assert state._backend_no_default == {}
    other = UsesMixinState(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    assert state.get_value("_backend_no_default") is not other.get_value(
        "_backend_no_default"
    )

    assert UsesMixinState.get_parent_state() == State
    assert UsesMixinState.get_root_state() == State


def test_child_mixin_state() -> None:
    """Test that mixin vars are only applied to the highest state in the hierarchy."""
    assert ChildUsesMixinState.get_fields()["num"]._owner is UsesMixinState
    assert "num" in ChildUsesMixinState.vars
    assert "num" not in ChildUsesMixinState.base_vars

    assert "computed" in ChildUsesMixinState.vars
    assert "computed" not in ChildUsesMixinState.computed_vars

    assert ChildUsesMixinState.get_parent_state() == UsesMixinState
    assert ChildUsesMixinState.get_root_state() == State


def test_grandchild_mixin_state() -> None:
    """Test that a mixin can inherit from a concrete state class."""
    assert "num" in GrandchildUsesMixinState.vars
    assert "num" not in GrandchildUsesMixinState.base_vars

    assert "computed" in GrandchildUsesMixinState.vars
    assert "computed" not in GrandchildUsesMixinState.computed_vars

    assert ChildMixinState.get_parent_state() == ChildUsesMixinState
    assert ChildMixinState.get_root_state() == State

    assert GrandchildUsesMixinState.get_parent_state() == ChildUsesMixinState
    assert GrandchildUsesMixinState.get_root_state() == State


def test_bare_mixin_state() -> None:
    """Test that a plain mixin's backend attribute becomes a backend var."""
    assert BareMixinState.get_fields()["_bare_mixin"]._owner is BareMixinState
    assert "_bare_mixin" not in BareMixinState.base_vars

    assert BareMixinState.get_parent_state() == State
    assert BareMixinState.get_root_state() == State

    assert ChildBareMixinState.get_fields()["_bare_mixin"]._owner is BareMixinState
    assert "_bare_mixin" not in ChildBareMixinState.base_vars

    assert ChildBareMixinState.get_parent_state() == BareMixinState
    assert ChildBareMixinState.get_root_state() == State


class MarkerMixin(State, mixin=True):
    """A mixin state with a getter and handler carrying custom function attributes."""

    @rx.var
    def marked_computed(self) -> str:
        """A computed var whose getter is tagged with a custom attribute.

        Returns:
            A static string.
        """
        return "marked"

    marked_computed.fget._custom_marker = object()  # pyright: ignore [reportFunctionMemberAccess]

    def marked_handler(self):
        """An event handler tagged with a custom attribute."""

    marked_handler._custom_marker = object()  # pyright: ignore [reportFunctionMemberAccess]

    def kwonly_default_handler(self, *, count: int = 1) -> int:
        """An event handler with a keyword-only default argument.

        Args:
            count: A keyword-only argument with a default.

        Returns:
            The count.
        """
        return count


class UsesMarkerMixin(MarkerMixin, State):
    """A state that pulls in the marked mixin getter/handler."""


def test_copy_fn_preserves_custom_function_attributes() -> None:
    """Test that _copy_fn preserves arbitrary attributes set on mixin functions."""
    orig_computed_fget = MarkerMixin.__dict__["marked_computed"].fget
    copied_computed_fget = UsesMarkerMixin.computed_vars["marked_computed"].fget
    assert copied_computed_fget is not orig_computed_fget
    assert (
        copied_computed_fget._custom_marker  # pyright: ignore [reportFunctionMemberAccess]
        is orig_computed_fget._custom_marker  # pyright: ignore [reportFunctionMemberAccess]
    )

    orig_handler_fn = MarkerMixin.__dict__["marked_handler"]
    copied_handler_fn = UsesMarkerMixin.event_handlers["marked_handler"].fn
    assert copied_handler_fn is not orig_handler_fn
    assert (
        copied_handler_fn._custom_marker  # pyright: ignore [reportFunctionMemberAccess]
        is orig_handler_fn._custom_marker  # pyright: ignore [reportFunctionMemberAccess]
    )

    # The copy's __dict__ is independent of the source function's __dict__.
    assert copied_handler_fn.__dict__ is not orig_handler_fn.__dict__
    copied_handler_fn.__dict__["_leaked"] = True
    assert "_leaked" not in orig_handler_fn.__dict__


def test_copy_fn_preserves_kwonly_defaults() -> None:
    """Test that _copy_fn preserves keyword-only default arguments."""
    handler_fn = UsesMarkerMixin.event_handlers["kwonly_default_handler"].fn
    assert handler_fn.__kwdefaults__ == {"count": 1}
    instance = UsesMarkerMixin()
    assert handler_fn(instance) == 1


def test_mixin_event_handler_preserves_event_actions() -> None:
    """Test that event_actions from @rx.event decorator are preserved when inherited from mixins."""

    class EventActionsMixin(BaseState, mixin=True):
        @rx.event(prevent_default=True, stop_propagation=True)
        def handle_with_actions(self):
            pass

    class UsesEventActionsMixin(EventActionsMixin, State):
        pass

    handler = UsesEventActionsMixin.handle_with_actions
    assert handler.event_actions == {"preventDefault": True, "stopPropagation": True}


def test_mixin_event_handler_preserves_background_task_marker() -> None:
    """Test that the background task marker is preserved when inherited from mixins."""

    class BackgroundTaskMixin(BaseState, mixin=True):
        @rx.event(background=True)
        async def handle_in_background(self):
            pass

    class UsesBackgroundTaskMixin(BackgroundTaskMixin, State):
        pass

    handler = UsesBackgroundTaskMixin.handle_in_background
    assert handler.is_background  # pyright: ignore [reportAttributeAccessIssue]


def test_assignment_to_undeclared_vars():
    """Test that an attribute error is thrown when undeclared vars are set."""

    class State(BaseState):
        val: str
        _val: str
        __val: str  # pyright: ignore [reportGeneralTypeIssues]

        def handle_supported_regular_vars(self):
            self.val = "no underscore"
            self._val = "single leading underscore"
            self.__val = "double leading underscore"

        def handle_regular_var(self):
            self.num = 5

        def handle_backend_var(self):
            self._num = 5

        def handle_non_var(self):
            self.__num = 5

    class Substate(State):
        def handle_var(self):
            self.value = 20

    state = State()  # pyright: ignore [reportCallIssue]
    sub_state = Substate()  # pyright: ignore [reportCallIssue]

    with pytest.raises(SetUndefinedStateVarError):
        state.handle_regular_var()

    with pytest.raises(SetUndefinedStateVarError):
        sub_state.handle_var()

    with pytest.raises(SetUndefinedStateVarError):
        state.handle_backend_var()

    state.handle_supported_regular_vars()
    state.handle_non_var()


def test_settable_names_are_kept_per_class():
    """The names found settable are kept on each state class, not in a global map."""

    class ParentState(BaseState):
        val: str = ""

    class ChildState(ParentState):
        num: int = 0

    ParentState().val = "set"  # pyright: ignore [reportCallIssue]
    ChildState().num = 1  # pyright: ignore [reportCallIssue]
    parent_names = ParentState.__dict__["_settable_names"]
    child_names = ChildState.__dict__["_settable_names"]
    assert "val" in parent_names
    assert "num" in child_names
    assert "num" not in parent_names


def test_substate_takes_place_of_twin_built_in_its_tree():
    """A substate takes the place of a twin that never held an event context."""

    class TwinRoot(BaseState):
        pass

    class TwinChild(TwinRoot):
        value: int = 0

    name = TwinChild.get_name()
    tree = TwinRoot()  # pyright: ignore [reportCallIssue]
    twin_tree = TwinRoot()  # pyright: ignore [reportCallIssue]
    kept, live = tree.substates[name], twin_tree.substates[name]
    live.value = 3  # pyright: ignore [reportAttributeAccessIssue]

    kept._take_place_of(live)
    assert kept.value == 3  # pyright: ignore [reportAttributeAccessIssue]
    assert kept.parent_state is twin_tree
    assert twin_tree.substates[name] is kept


def test_backend_var_inherits_field_default_and_surfaces_factory_errors():
    """A Field on a plain base supplies its default; a failing factory is not swallowed."""

    class WithDefault:
        _n = field(default=3)

    class InheritsDefault(WithDefault, BaseState):
        _n: int

    assert InheritsDefault()._n == 3  # pyright: ignore [reportCallIssue]

    def _boom() -> int:
        msg = "factory blew up"
        raise ValueError(msg)

    class WithFailingFactory:
        _n = field(default_factory=_boom)

    class FactoryState(WithFailingFactory, BaseState):
        _n: int

    with pytest.raises(ValueError, match="factory blew up"):
        _ = FactoryState()._n  # pyright: ignore [reportCallIssue]


def test_state_var_dataclasses_field_default_raises():
    """A state var default of dataclasses.field(...) raises a clear error (#7017)."""
    with pytest.raises(
        StateValueError, match=r"DataclassesFieldState\.model.*rx\.field"
    ):

        class DataclassesFieldState(BaseState):
            model: ModelDC = dataclasses.field(default_factory=ModelDC)


def test_assignment_through_property_setter():
    """A property's setter runs instead of the undeclared-var guard."""

    class PropertyState(BaseState):
        first: str = "Jane"
        last: str = "Doe"

        @property
        def full(self) -> str:
            return f"{self.first} {self.last}"

        @full.setter
        def full(self, value: str) -> None:
            self.first, self.last = value.split(" ", 1)

        @full.deleter
        def full(self) -> None:
            self.first = self.last = ""

    state = PropertyState()  # pyright: ignore [reportCallIssue]
    state.full = "Ada Lovelace"
    assert (state.first, state.last) == ("Ada", "Lovelace")
    del state.full
    assert (state.first, state.last) == ("", "")

    # a read-only property raises its own error, not the undeclared-var guard
    class ReadOnlyState(BaseState):
        @property
        def derived(self) -> str:
            return ""

    with pytest.raises(AttributeError) as exc_info:
        ReadOnlyState().derived = "x"  # pyright: ignore [reportCallIssue, reportAttributeAccessIssue]
    # SetUndefinedStateVarError is itself an AttributeError, so exclude it by type
    assert not isinstance(exc_info.value, SetUndefinedStateVarError)


@pytest.mark.asyncio
async def test_deserialize_gc_state_disk(token):
    """Test that a state can be deserialized from disk with a grandchild state.

    Args:
        token: A token.
    """

    class Root(BaseState):
        pass

    class State(Root):
        num: int = 42

    class Child(State):
        foo: str = "bar"

    bs_token = BaseStateToken(ident=token, cls=Root)

    dsm = StateManagerDisk()
    async with dsm.modify_state(bs_token) as root:
        s = await root.get_state(State)
        s.num += 1
        c = await root.get_state(Child)
        assert s._was_touched
        assert not c._was_touched
    await dsm.close()

    dsm2 = StateManagerDisk()
    root = await dsm2.get_state(bs_token)
    s = await root.get_state(State)
    assert s.num == 43
    c = await root.get_state(Child)
    assert c.foo == "bar"
    await dsm2.close()


@pytest.mark.asyncio
async def test_state_manager_disk_close_resets_write_queue_task():
    """Test that closing the disk state manager clears its write queue task."""
    state_manager = StateManagerDisk()
    await state_manager._schedule_process_write_queue()

    assert state_manager._write_queue_task is not None

    await state_manager.close()

    assert state_manager._write_queue_task is None


class Obj(Base):
    """A object containing a callable for testing fallback pickle."""

    f: Callable


# TODO: drop the xfail once the dill release fixing
# https://github.com/uqfoundation/dill/issues/753 lands in uv.lock
@pytest.mark.xfail(
    sys.version_info >= (3, 15),
    reason="dill <= 0.4.1 uses code.co_lnotab, removed in Python 3.15",
    raises=StateSerializationError,
)
def test_fallback_pickle():
    """Test that state serialization will fall back to dill."""

    class DillState(BaseState):
        _o: Obj | None = None
        _f: Callable | None = None
        _g: Any = None

    state = DillState(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    state._o = Obj(f=lambda: 42)
    state._f = lambda: 420

    pk = state._serialize()

    unpickled_state = BaseState._deserialize(pk)
    assert isinstance(unpickled_state, DillState)
    assert unpickled_state._f is not None
    assert unpickled_state._f() == 420
    assert unpickled_state._o is not None
    assert unpickled_state._o.f() == 42

    # Threading locks are unpicklable normally, and raise TypeError instead of PicklingError.
    state2 = DillState(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    state2._g = threading.Lock()
    pk2 = state2._serialize()
    unpickled_state2 = BaseState._deserialize(pk2)
    assert isinstance(unpickled_state2, DillState)
    assert isinstance(unpickled_state2._g, type(threading.Lock()))

    # Some object, like generator, are still unpicklable with dill.
    state3 = DillState(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    state3._g = (i for i in range(10))

    with pytest.raises(StateSerializationError):
        _ = state3._serialize()


class AppObjectState(BaseState):
    """A root state holding instances of app-defined classes."""

    _value: Any = None


class DefaultSchemaState(BaseState):
    """A pickleable state used to verify compatibility after default changes."""

    value: Field[int] = field(default=1)


@pytest.mark.parametrize("default", [2, 3, lambda: 4])
def test_default_change_preserves_serialized_state(default: Any):
    """Changing a default preserves the schema and previously serialized values.

    Args:
        default: The new default value or factory.
    """
    state = DefaultSchemaState(value=99)
    data = state._serialize()
    schema = DefaultSchemaState._to_schema()
    defaults = (
        {"default": dataclasses.MISSING, "default_factory": default}
        if callable(default)
        else {"default": default}
    )
    try:
        with patch.multiple(DefaultSchemaState.get_fields()["value"], **defaults):
            DefaultSchemaState._to_schema.cache_clear()
            assert DefaultSchemaState._to_schema() == schema
            restored = BaseState._deserialize(data)
            assert isinstance(restored, DefaultSchemaState)
            assert restored.value == 99
            assert DefaultSchemaState().value == (
                default() if callable(default) else default
            )
    finally:
        DefaultSchemaState._to_schema.cache_clear()


def test_state_schema_depends_on_names_and_types():
    """Names and declared types affect compatibility; defaults do not."""

    class First(BaseState):
        value: int = 1

    class DifferentDefault(BaseState):
        value: int = 2

    class DifferentType(BaseState):
        value: str = "1"

    class DifferentName(BaseState):
        other: int = 1

    schema = First._to_schema()
    assert DifferentDefault._to_schema() == schema
    assert DifferentType._to_schema() != schema
    assert DifferentName._to_schema() != schema


@pytest.mark.parametrize("type_name", ["builtins.int", "builtins.str"])
def test_deserialize_previous_schema_format(type_name: str):
    """Accept compatible hashes from the previous schema format only.

    Args:
        type_name: The type stored in the previous schema.
    """
    previous_fields = [
        (
            name,
            type_name
            if name == "value"
            else f"{declared.type_.__module__}.{declared.type_.__qualname__}",
            declared.default if is_serializable(declared.default) else None,
        )
        for name, declared in DefaultSchemaState.get_fields().items()
        if name in DefaultSchemaState.base_vars
    ]
    legacy_schema = md5(pickle.dumps(sorted(previous_fields))).hexdigest()
    data = pickle.dumps((legacy_schema, DefaultSchemaState(value=99)))
    if type_name == "builtins.int":
        restored = BaseState._deserialize(data)
        assert isinstance(restored, DefaultSchemaState)
        assert restored.value == 99
    else:
        with pytest.raises(StateSchemaMismatchError):
            BaseState._deserialize(data)


class FrontendSchemaRoot(BaseState):
    """Root of a tree whose frontend schema the tests below hash."""

    value: Field[int] = field(default=1)


class FrontendSchemaChild(FrontendSchemaRoot):
    """A substate with a base var, a computed var and an event handler."""

    name: Field[str] = field(default="")

    @computed_var
    def shout(self) -> str:
        """The name, shouted.

        Returns:
            The upper-cased name.
        """
        return self.name.upper()

    @rx.event
    def bump(self):
        """Do nothing: only the handler's name reaches the frontend."""


_FRONTEND_SCHEMA_SCRIPT = """
import reflex as rx
from reflex.state import BaseState

class Root(BaseState):
    value: int = 1

class Child(Root):
    name: str = ""

    @rx.var
    def shout(self) -> str:
        return self.name.upper()

    @rx.event
    def bump(self):
        pass

print(Root._to_frontend_schema())
"""


def test_frontend_schema_is_stable_across_processes(tmp_path: Path):
    """The same state tree hashes to the same value in two fresh interpreters.

    Args:
        tmp_path: pytest fixture for a temporary directory.
    """
    script = tmp_path / "frontend_schema.py"
    script.write_text(_FRONTEND_SCHEMA_SCRIPT)
    hashes = [
        subprocess.run(
            [sys.executable, str(script)],
            capture_output=True,
            text=True,
            check=True,
            cwd=tmp_path,
        ).stdout.strip()
        for _ in range(2)
    ]
    assert hashes[0] == hashes[1]
    # A hash is one fixed-size token: the frontend sends it on every connect.
    assert len(hashes[0]) == 32


def _frontend_schema_with(*patches: contextlib.AbstractContextManager) -> str:
    """Hash the FrontendSchemaRoot tree while the given patches apply.

    Args:
        patches: Context managers that change the tree in place.

    Returns:
        The frontend schema hash under those changes.
    """
    with contextlib.ExitStack() as stack:
        for p in patches:
            stack.enter_context(p)
        _frontend_schema.cache_clear()
        try:
            return FrontendSchemaRoot._to_frontend_schema()
        finally:
            _frontend_schema.cache_clear()


def test_frontend_schema_ignores_the_name_resolver(temp_minify_json, monkeypatch):
    """Renamed states, vars and handlers keep the hash; the scheme digest covers them.

    Args:
        temp_minify_json: Temporary ``minify.json`` location.
        monkeypatch: The pytest monkeypatch fixture.
    """
    schema = _frontend_schema_with()
    root_path = get_state_full_path(FrontendSchemaRoot)
    child_path = get_state_full_path(FrontendSchemaChild)
    set_minify_modes(monkeypatch, states=True, events=True, vars=True)
    install_config(
        states={
            root_path: StateEntry(id="r", parent=None),
            child_path: StateEntry(id="c", parent=root_path),
        },
        events={child_path: {"bump": "b"}},
        vars={child_path: {"name": "n", "shout": "s"}},
    )
    assert FrontendSchemaChild.get_full_name() == "r.c"
    assert _frontend_schema_with() == schema


def test_frontend_schema_ignores_defaults():
    """A changed default keeps the compiled frontend compatible."""
    schema = FrontendSchemaRoot._to_frontend_schema()
    assert FrontendSchemaRoot._to_frontend_schema() is schema

    name_field = FrontendSchemaChild.get_fields()["name"]
    assert (
        _frontend_schema_with(patch.multiple(name_field, default="changed")) == schema
    )
    assert (
        _frontend_schema_with(
            patch.multiple(
                name_field,
                default=dataclasses.MISSING,
                default_factory=lambda: "factory",
            )
        )
        == schema
    )


@pytest.mark.parametrize(
    "change",
    [
        "state_renamed",
        "state_moved",
        "var_added",
        "var_renamed",
        "var_retyped",
        "computed_var_added",
        "computed_var_renamed",
        "computed_var_retyped",
        "event_handler_added",
        "event_handler_renamed",
    ],
)
def test_frontend_schema_changes_with_tree_vars_and_handlers(change: str):
    """Each change the compiled frontend depends on changes the hash.

    Args:
        change: The change applied to the state tree.
    """
    child = FrontendSchemaChild
    schema = FrontendSchemaRoot._to_frontend_schema()
    name_field = child.get_fields()["name"]
    shout = child.computed_vars["shout"]

    def renamed(mapping: Mapping[str, Any], old: str, new: str):
        """Patch ``mapping`` with key ``old`` renamed to ``new``.

        Args:
            mapping: The class-level dict to patch.
            old: The key to rename.
            new: Its new name.

        Returns:
            The patch context manager.
        """
        values = {k: v for k, v in mapping.items() if k != old}
        return patch.dict(mapping, {**values, new: mapping[old]}, clear=True)

    patches: list[contextlib.AbstractContextManager] = {
        "state_renamed": [
            patch.object(
                child, "_get_default_full_name", classmethod(lambda cls: "renamed")
            )
        ],
        "state_moved": [
            patch.object(
                child, "_get_default_full_name", classmethod(lambda cls: "other.child")
            )
        ],
        "var_added": [
            patch.dict(child.base_vars, {"extra": child.base_vars["name"]}),
            patch.dict(child.get_fields(), {"extra": name_field}),
        ],
        "var_renamed": [
            renamed(child.base_vars, "name", "renamed"),
            renamed(child.get_fields(), "name", "renamed"),
        ],
        "var_retyped": [patch.multiple(name_field, type_=int)],
        "computed_var_added": [patch.dict(child.computed_vars, {"extra": shout})],
        "computed_var_renamed": [renamed(child.computed_vars, "shout", "renamed")],
        "computed_var_retyped": [
            patch.dict(child.computed_vars, {"shout": shout._replace(_var_type=int)})
        ],
        "event_handler_added": [
            patch.dict(child.event_handlers, {"extra": child.event_handlers["bump"]})
        ],
        "event_handler_renamed": [renamed(child.event_handlers, "bump", "renamed")],
    }[change]
    assert _frontend_schema_with(*patches) != schema
    # The tree is back as it was once the patches are gone.
    assert FrontendSchemaRoot._to_frontend_schema() == schema


def test_frontend_schema_changes_when_state_added():
    """Defining a new substate invalidates the cached hash without a manual clear."""
    schema = FrontendSchemaRoot._to_frontend_schema()

    class FrontendSchemaAdded(FrontendSchemaRoot):
        pass

    try:
        assert FrontendSchemaRoot._to_frontend_schema() != schema
    finally:
        _forget_state(FrontendSchemaAdded)
    assert FrontendSchemaRoot._to_frontend_schema() == schema


def _forget_state(state: type[BaseState]) -> None:
    """Remove a substate defined by a test from the registry and the caches.

    Args:
        state: The substate to forget.
    """
    context = RegistrationContext.get()
    parent = state.get_parent_state()
    assert parent is not None
    context.get_substates(parent).discard(state)
    context.base_states.pop(state.get_full_name(), None)
    default_name = state._get_default_full_name()
    context._states_by_default_name.pop(default_name, None)
    all_base_state_classes.pop(default_name, None)
    _frontend_schema.cache_clear()


def test_frontend_schema_is_per_registration_context():
    """Apps in one process run on forked contexts: each hashes its own tree."""
    schema = FrontendSchemaRoot._to_frontend_schema()
    token = RegistrationContext.set(RegistrationContext.get().fork())
    try:

        class FrontendSchemaForked(FrontendSchemaRoot):
            pass

        forked = FrontendSchemaRoot._to_frontend_schema()
        assert forked != schema
        assert FrontendSchemaRoot._to_frontend_schema() == forked
    finally:
        RegistrationContext.reset(token)
    # The original context never saw the forked state, cached or not.
    assert FrontendSchemaRoot._to_frontend_schema() == schema


def test_frontend_schema_leaves_out_backend_vars():
    """Backend-only vars never reach the frontend, so they do not affect the hash."""
    schema = FrontendSchemaRoot._to_frontend_schema()
    backend_shout = FrontendSchemaChild.computed_vars["shout"]._replace(backend=True)
    assert (
        _frontend_schema_with(
            patch.dict(FrontendSchemaChild.computed_vars, {"_hidden": backend_shout})
        )
        == schema
    )


@pytest.mark.parametrize("value", ["", "dark"])
@pytest.mark.parametrize(
    "var_name",
    [
        "cookie",
        "local",
        "session",
        "field_cookie",
        "field_local",
        "field_session",
        "optional",
        "storage_union",
        "plain",
    ],
)
async def test_storage_annotations_accept_browser_strings(
    var_name: str,
    value: str,
    caplog: pytest.LogCaptureFixture,
    clean_registration_context: RegistrationContext,
):
    """Browser strings satisfy storage annotations during hydration and later writes.

    Args:
        var_name: The browser storage var to update.
        value: The value sent by the browser.
        caplog: Captured log records.
        clean_registration_context: An isolated state registry.
    """

    class StorageAnnotationState(State):
        cookie: rx.Cookie = rx.Cookie("light", name="cookie", path="/settings")
        local: rx.LocalStorage = rx.LocalStorage("light", name="local", sync=True)
        session: rx.SessionStorage = rx.SessionStorage("light", name="session")
        field_cookie: rx.Field[rx.Cookie] = rx.field(rx.Cookie("light"))
        field_local: rx.Field[rx.LocalStorage] = rx.field(rx.LocalStorage("light"))
        field_session: rx.Field[rx.SessionStorage] = rx.field(
            rx.SessionStorage("light")
        )
        plain: str = rx.LocalStorage("light", name="plain")
        optional: rx.Field[rx.LocalStorage | None] = rx.field(rx.LocalStorage("light"))
        storage_union: rx.Cookie | rx.SessionStorage = rx.Cookie("light")

    root = State()
    state = await root.get_state(StorageAnnotationState)
    declared = StorageAnnotationState.get_fields()[var_name].default
    assert isinstance(declared, (rx.Cookie, rx.LocalStorage, rx.SessionStorage))
    options = declared.options()

    with caplog.at_level(logging.ERROR):
        applied = await _apply_client_storage_vars(
            root,
            {
                f"{StorageAnnotationState.get_full_name()}.{var_name}{FIELD_MARKER}": value
            },
        )
        assert applied == [(state, var_name)]
        assert getattr(state, var_name) == value
        assert var_name in state.dirty_vars
        assert not caplog.records

        setattr(state, var_name, "changed")
        assert getattr(state, var_name) == "changed"
        assert not caplog.records

        setattr(state, var_name, 42)
        assert len(caplog.records) == 1
        assert "Expected field" in caplog.records[0].getMessage()

    assert StorageAnnotationState.get_fields()[var_name].default is declared
    assert declared.options() == options


@pytest.mark.parametrize("stored", ["never_read", "browser_strings"])
async def test_reset_client_storage_leaves_default_values_untouched(
    stored: str, clean_registration_context: RegistrationContext
):
    """Resetting browser storage vars that hold their defaults touches no state.

    Hydration resets them on every connect, and the state manager persists every
    touched state, so each connect would otherwise write every substate with a
    browser storage var, including those the client never used.

    Args:
        stored: Whether the vars were never read, or hold the plain strings the
            browser sends, equal to their defaults.
        clean_registration_context: An isolated state registry.
    """

    class DefaultStorageState(State):
        cookie: str = rx.Cookie("light", name="cookie")
        local: rx.Field[str] = rx.field(rx.LocalStorage(""))
        session: str = rx.SessionStorage("light")

    root = State()
    state = await root.get_state(DefaultStorageState)
    if stored == "browser_strings":
        state.cookie = "light"
        state.local = ""
        state.session = "light"
        root._clean()
        state._was_touched = False

    root._reset_client_storage()

    assert not state._was_touched
    assert not state.dirty_vars
    assert not root.dirty_substates


async def test_reset_client_storage_resets_changed_values(
    clean_registration_context: RegistrationContext,
):
    """A browser storage var that differs from its default is reset and sent.

    Args:
        clean_registration_context: An isolated state registry.
    """

    class ChangedStorageState(State):
        cookie: str = rx.Cookie("light", name="cookie")
        local: str = rx.LocalStorage("light")

    root = State()
    state = await root.get_state(ChangedStorageState)
    state.cookie = "dark"
    root._clean()
    state._was_touched = False

    root._reset_client_storage()

    assert state.cookie == "light"
    assert state._was_touched
    assert await root._get_resolved_delta() == {
        ChangedStorageState.get_full_name(): {"cookie" + FIELD_MARKER: "light"}
    }


@pytest.mark.parametrize(
    "breakage",
    [
        "module_removed",
        "class_removed",
        "enum_member_removed",
        "namedtuple_field_added",
        "truncated",
    ],
)
@pytest.mark.parametrize("use_fp", [False, True])
def test_deserialize_unreadable_state_raises_schema_mismatch(
    breakage: str,
    use_fp: bool,
    app_classes_module: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
):
    """A stored state that can no longer be unpickled is treated as a schema mismatch.

    Args:
        breakage: How the stored state became unreadable.
        use_fp: Whether to deserialize from a file object instead of bytes.
        app_classes_module: The module of app classes held in the state.
        monkeypatch: The pytest monkeypatch fixture.
    """
    module = app_classes_module
    state = AppObjectState(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    state._value = [module.Entry("a"), module.Color.BLUE, module.Point(1, 2)]
    data = state._serialize()
    assert isinstance(BaseState._deserialize(data=data), AppObjectState)

    if breakage == "module_removed":
        monkeypatch.delitem(sys.modules, module.__name__)
    elif breakage == "class_removed":
        monkeypatch.delattr(module, "Entry")
    elif breakage == "enum_member_removed":
        monkeypatch.setattr(
            module, "Color", enum.Enum("Color", {"RED": "red"}, module=module.__name__)
        )
    elif breakage == "namedtuple_field_added":
        monkeypatch.setattr(
            module, "Point", namedtuple("Point", "x y z", module=module.__name__)
        )
    else:
        data = data[: len(data) // 2]

    with pytest.raises(StateSchemaMismatchError):
        if use_fp:
            BaseState._deserialize(fp=io.BytesIO(data))
        else:
            BaseState._deserialize(data=data)


@pytest.mark.parametrize(
    "kwargs", [{}, {"data": b"", "fp": io.BytesIO()}], ids=["neither", "both"]
)
def test_deserialize_requires_exactly_one_source(kwargs: dict[str, Any]):
    """Passing neither or both of data and fp is a caller error, not a schema mismatch.

    Args:
        kwargs: The arguments passed to _deserialize.
    """
    with pytest.raises(ValueError, match="Only one of"):
        BaseState._deserialize(**kwargs)


def test_typed_state() -> None:
    class TypedState(rx.State):
        field: rx.Field[str] = rx.field("")

    _ = TypedState(field="str")


class ModelV2(BaseModel):
    """A pydantic BaseModel v2."""

    foo: str = "bar"

    def set_foo(self, val: str):
        """Set the attribute foo.

        Args:
            val: The value to set.
        """
        self.foo = val

    def double_foo(self) -> str:
        """Concatenate foo with foo.

        Returns:
            foo + foo
        """
        return self.foo + self.foo


class PydanticState(rx.State):
    """A state with pydantic BaseModel vars."""

    v2: ModelV2 = ModelV2()
    dc: ModelDC = ModelDC()


def test_mutable_models():
    """Test that dataclass and pydantic BaseModel v1 and v2 use dep tracking."""
    state = PydanticState()

    assert isinstance(state.v2, MutableProxy)
    state.v2.foo = "baz"
    assert state.dirty_vars == {"v2"}
    state.dirty_vars.clear()
    state.v2.set_foo("quuc")
    assert state.dirty_vars == {"v2"}
    state.dirty_vars.clear()
    assert state.v2.double_foo() == "quucquuc"
    assert state.dirty_vars == set()
    state.v2.model_copy(update={"foo": "larp"})
    assert state.dirty_vars == set()

    assert isinstance(state.dc, MutableProxy)
    state.dc.foo = "baz"
    assert state.dirty_vars == {"dc"}
    state.dirty_vars.clear()
    assert state.dirty_vars == set()
    state.dc.set_foo("quuc")
    assert state.dirty_vars == {"dc"}
    state.dirty_vars.clear()
    assert state.dirty_vars == set()
    assert state.dc.double_foo() == "quucquuc"
    assert state.dirty_vars == set()
    state.dc.ls.append({"hi": "reflex"})
    assert state.dirty_vars == {"dc"}
    state.dirty_vars.clear()
    assert state.dirty_vars == set()
    assert dataclasses.asdict(state.dc) == {"foo": "quuc", "ls": [{"hi": "reflex"}]}
    assert dataclasses.astuple(state.dc) == ("quuc", [{"hi": "reflex"}])
    # creating a new instance shouldn't mark the state dirty
    assert dataclasses.replace(state.dc, foo="larp") == ModelDC(
        foo="larp", ls=[{"hi": "reflex"}]
    )
    assert state.dirty_vars == set()
    dc_copy = state.dc.copy()
    assert dc_copy == state.dc
    assert dc_copy is not state.dc
    dc_copy.foo = "new_foo"
    assert state.dirty_vars == set()
    dc_copy.append_to_ls({"new": "item"})
    assert state.dirty_vars == set()
    state.dc.append_to_ls({"new": "item"})
    assert state.dirty_vars == {"dc"}
    state.dirty_vars.clear()

    dc_from_dict = state.dc.from_dict({"foo": "from_dict", "ls": []})
    assert dc_from_dict == ModelDC(foo="from_dict", ls=[])
    assert state.dirty_vars == set()


def test_dict_and_get_delta():
    class GetValueState(rx.State):
        foo: str = "FOO"
        bar: str = "BAR"

    state = GetValueState()

    assert state.dict() == {
        state.get_full_name(): {
            "foo" + FIELD_MARKER: "FOO",
            "bar" + FIELD_MARKER: "BAR",
        }
    }
    assert state.get_delta() == {}

    state.bar = "foo"

    assert state.dict() == {
        state.get_full_name(): {
            "foo" + FIELD_MARKER: "FOO",
            "bar" + FIELD_MARKER: "foo",
        }
    }
    assert state.get_delta() == {
        state.get_full_name(): {
            "bar" + FIELD_MARKER: "foo",
        }
    }


def test_dict_closes_its_coroutines_when_a_substate_raises(
    async_var_coroutines: Callable[[type[BaseState]], list[Coroutine[Any, Any, Any]]],
):
    """A snapshot that fails to build closes the async var coroutines it already made.

    Nothing resolves such a snapshot, so each would warn that it was never awaited.

    Args:
        async_var_coroutines: Records the coroutines of async computed vars.
    """

    class AsyncSnapshotState(BaseState):
        count: int = 0

        @rx.var
        async def doubled(self) -> int:
            return self.count * 2

    class RaisingSnapshotSubstate(AsyncSnapshotState):
        _data: dict[str, str] = {}

        @rx.var
        def user(self) -> str:
            return self._data["user"]

    made = async_var_coroutines(AsyncSnapshotState)

    with pytest.raises(KeyError, match=r"^'user'$"):
        AsyncSnapshotState().dict()

    assert [inspect.getcoroutinestate(c) for c in made] == [inspect.CORO_CLOSED]


def test_repr_closes_the_coroutines_of_async_computed_vars(
    async_var_coroutines: Callable[[type[BaseState]], list[Coroutine[Any, Any, Any]]],
):
    """The repr of a state closes the coroutines it makes of its async computed vars.

    Logging a state, or an error reporter capturing it as a local, would
    otherwise leave one per async var to warn that it was never awaited.

    Args:
        async_var_coroutines: Records the coroutines of async computed vars.
    """

    class AsyncReprState(BaseState):
        count: int = 1

        @rx.var
        async def doubled(self) -> int:
            return self.count * 2

    made = async_var_coroutines(AsyncReprState)

    repr(AsyncReprState())

    assert [inspect.getcoroutinestate(c) for c in made] == [inspect.CORO_CLOSED]


def test_dict_reads_stored_fields_from_instance_dict(monkeypatch: pytest.MonkeyPatch):
    """Stored fields skip get_value; unread fields and computed vars go through it."""

    class StoredFieldsState(rx.State):
        count: int = 0
        items: list[int] = []

        @rx.var
        def doubled(self) -> int:
            return self.count * 2

    state = StoredFieldsState()
    state.count = 2
    get_value = StoredFieldsState.get_value
    read = []

    def spy(self: StoredFieldsState, key: str) -> Any:
        read.append(key)
        return get_value(self, key)

    monkeypatch.setattr(StoredFieldsState, "get_value", spy)
    expected = {
        StoredFieldsState.get_full_name(): {
            "count" + FIELD_MARKER: 2,
            "doubled" + FIELD_MARKER: 4,
            "items" + FIELD_MARKER: [],
        }
    }

    assert state.dict() == expected
    assert read == ["items", "doubled"]

    read.clear()
    state.items.append(1)
    expected[StoredFieldsState.get_full_name()]["items" + FIELD_MARKER] = [1]
    snapshot = state.dict()

    assert snapshot == expected
    assert read == ["doubled"]
    items = snapshot[StoredFieldsState.get_full_name()]["items" + FIELD_MARKER]
    assert not isinstance(items, MutableProxy)
    assert items is state.__dict__["items"]


@pytest.mark.parametrize(
    ("key_factory", "expected_result", "should_raise"),
    [
        # Valid string keys
        (lambda state: "foo", "FOO", False),
        (lambda state: "bar", "BAR", False),
        # Invalid key types
        (lambda state: 123, None, True),
        (lambda state: [], None, True),
        (lambda state: {}, None, True),
        (lambda state: None, None, True),
    ],
)
def test_get_value(key_factory, expected_result, should_raise):
    """Test the get_value method directly with various key types.

    Args:
        key_factory: Factory function to create the key for testing.
        expected_result: The expected return value from get_value.
        should_raise: Whether the test should expect a TypeError.
    """

    class GetValueState(rx.State):
        """Test state class for get_value testing."""

        foo: str = "FOO"
        bar: str = "BAR"

    state = GetValueState()
    key = key_factory(state)

    if should_raise:
        with pytest.raises(TypeError, match="Invalid key type"):
            state.get_value(key)
    else:
        result = state.get_value(key)
        assert result == expected_result

        # Verify dirty state is not affected
        initial_dirty_vars = copy.copy(state.dirty_vars)
        state.get_value(key)
        assert state.dirty_vars == initial_dirty_vars


def test_init_mixin() -> None:
    """Ensure that State mixins can not be instantiated directly."""

    class Mixin(BaseState, mixin=True):
        pass

    with pytest.raises(ReflexRuntimeError):
        Mixin()

    class SubMixin(Mixin, mixin=True):
        pass

    with pytest.raises(ReflexRuntimeError):
        SubMixin()


class UpcastState(rx.State):
    """A state for testing upcasting."""

    passed: bool = False

    def rx_base(self, o: Object):  # noqa: D102
        assert isinstance(o, Object)
        self.passed = True

    def rx_base_or_none(self, o: Object | None):  # noqa: D102
        if o is not None:
            assert isinstance(o, Object)
        self.passed = True

    def rx_basemodelv2(self, m: ModelV2):  # noqa: D102
        assert isinstance(m, ModelV2)
        self.passed = True

    def rx_dataclass(self, dc: ModelDC):  # noqa: D102
        assert isinstance(dc, ModelDC)
        self.passed = True

    def py_set(self, s: set):  # noqa: D102
        assert isinstance(s, set)
        self.passed = True

    def py_Set(self, s: set):  # noqa: D102
        assert isinstance(s, set)
        self.passed = True

    def py_tuple(self, t: tuple):  # noqa: D102
        assert isinstance(t, tuple)
        self.passed = True

    def py_Tuple(self, t: tuple):  # noqa: D102
        assert isinstance(t, tuple)
        self.passed = True

    def py_dict(self, d: dict[str, str]):  # noqa: D102
        assert isinstance(d, dict)
        self.passed = True

    def py_list(self, ls: list[str]):  # noqa: D102
        assert isinstance(ls, list)
        self.passed = True

    def py_Any(self, a: Any):  # noqa: D102
        assert isinstance(a, list)
        self.passed = True

    def py_unresolvable(self, u: Unresolvable):  # noqa: D102, F821 # pyright: ignore [reportUndefinedVariable]
        assert isinstance(u, list)
        self.passed = True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("handler", "payload"),
    [
        (UpcastState.rx_base, {"o": {"foo": "bar"}}),
        (UpcastState.rx_base_or_none, {"o": {"foo": "bar"}}),
        (UpcastState.rx_base_or_none, {"o": None}),
        (UpcastState.rx_basemodelv2, {"m": {"foo": "bar"}}),
        (UpcastState.rx_dataclass, {"dc": {"foo": "bar"}}),
        (UpcastState.py_set, {"s": ["foo", "foo"]}),
        (UpcastState.py_Set, {"s": ["foo", "foo"]}),
        (UpcastState.py_tuple, {"t": ["foo", "foo"]}),
        (UpcastState.py_Tuple, {"t": ["foo", "foo"]}),
        (UpcastState.py_dict, {"d": {"foo": "bar"}}),
        (UpcastState.py_list, {"ls": ["foo", "foo"]}),
        (UpcastState.py_Any, {"a": ["foo"]}),
        (UpcastState.py_unresolvable, {"u": ["foo"]}),
    ],
)
async def test_upcast_event_handler_arg(
    handler,
    payload,
    token: str,
    mock_base_state_event_processor: BaseStateEventProcessor,
    emitted_deltas: list,
):
    """Test that upcast event handler args work correctly.

    Args:
        handler: The handler to test.
        payload: The payload to test.
        token: A token.
        mock_base_state_event_processor: The event processor.
        emitted_deltas: List to capture emitted deltas.
    """
    event = Event(
        name=format.format_event_handler(handler),
        payload=payload,
    )
    async with mock_base_state_event_processor as processor:
        await processor.enqueue(token, event)
    assert len(emitted_deltas) == 1
    assert emitted_deltas[0][1] == {
        UpcastState.get_full_name(): {"passed" + FIELD_MARKER: True}
    }


@pytest.mark.asyncio
async def test_get_var_value(
    state_manager: StateManager, substate_token: BaseStateToken
):
    """Test that get_var_value works correctly.

    Args:
        state_manager: The state manager to use.
        substate_token: Token for the substate used by state_manager.
    """
    state = await state_manager.get_state(substate_token)

    # State Var from same state
    assert await state.get_var_value(TestState.num1) == 0
    state.num1 = 42
    assert await state.get_var_value(TestState.num1) == 42

    # State Var from another state
    child_state = await state.get_state(ChildState)
    assert await state.get_var_value(ChildState.count) == 23
    child_state.count = 66
    assert await state.get_var_value(ChildState.count) == 66

    # LiteralVar with known value
    assert await state.get_var_value(rx.Var.create([1, 2, 3])) == [1, 2, 3]

    # Generic Var with no state
    with pytest.raises(UnretrievableVarValueError):
        await state.get_var_value(rx.Var("undefined"))

    # ObjectVar
    assert await state.get_var_value(TestState.mapping) == {
        "a": [1, 2, 3],
        "b": [4, 5, 6],
    }

    # Regression for https://github.com/reflex-dev/reflex/issues/6629: a Var
    # operation / derived var (arithmetic, indexed or item access) must not
    # silently return the value of its first constituent field. Such vars have
    # no retrievable value, so raise instead of returning a plausible-but-wrong one.
    with pytest.raises(UnretrievableVarValueError):
        await state.get_var_value(TestState.num1 + TestState.num2)
    with pytest.raises(UnretrievableVarValueError):
        # array[0] is a Var operation at runtime, though statically typed as the element.
        await state.get_var_value(TestState.array[0])  # pyright: ignore[reportArgumentType]
    with pytest.raises(UnretrievableVarValueError):
        await state.get_var_value(TestState.mapping["a"])

    # Computed vars are derived but state-bound, so they remain resolvable.
    assert await state.get_var_value(TestState.sum) == pytest.approx(42 + 3.15)


@pytest.mark.asyncio
async def test_get_var_value_async_computed_var(
    token: str, attached_mock_event_context: EventContext
):
    """Test that get_var_value awaits async computed vars and returns their value.

    Regression test for https://github.com/reflex-dev/reflex/pull/6391: previously
    get_var_value returned the un-awaited coroutine for async computed vars rather
    than the underlying value.

    Args:
        token: A token.
        attached_mock_event_context: An event context that will be attached to the app's state manager.
    """

    class StateWithAsyncCV(BaseState):
        """A state with an async computed var."""

        base: int = 5

        @rx.var(cache=True)
        async def doubled(self) -> int:
            return self.base * 2

    class Substate(StateWithAsyncCV):
        """A substate to test get_var_value across states."""

    state_manager = attached_mock_event_context.state_manager
    state = await state_manager.get_state(
        BaseStateToken(ident=token, cls=StateWithAsyncCV)
    )

    # Fast path
    assert await state.get_var_value(StateWithAsyncCV.doubled) == 10

    # Slow path
    substate = await state.get_state(Substate)
    assert await substate.get_var_value(StateWithAsyncCV.doubled) == 10


@pytest.mark.asyncio
async def test_async_computed_var_get_state(
    token: str, attached_mock_event_context: EventContext
):
    """A test where an async computed var depends on a var in another state.

    Args:
        token: A token.
        attached_mock_event_context: An event context that will be attached to the app's state manager.
    """

    class Parent(BaseState):
        """A root state like rx.State."""

        parent_var: int = 0

    class Child2(Parent):
        """An unconnected child state."""

    class Child3(Parent):
        """A child state with a computed var causing it to be pre-fetched.

        If child3_var gets set to a value, and `get_state` erroneously
        re-fetches it from redis, the value will be lost.
        """

        child3_var: int = 0

        @rx.var(cache=True)
        def v(self) -> int:
            return self.child3_var

    class Child(Parent):
        """A state simulating UpdateVarsInternalState."""

        @rx.var(cache=True)
        async def v(self) -> int:
            p = await self.get_state(Parent)
            child3 = await self.get_state(Child3)
            return child3.child3_var + p.parent_var

    state_manager = attached_mock_event_context.state_manager

    # Get the top level state via unconnected sibling.
    root = await state_manager.get_state(BaseStateToken(ident=token, cls=Child))
    # Set value in parent_var to assert it does not get refetched later.
    root.parent_var = 1

    if isinstance(state_manager, StateManagerRedis):
        # When redis is used, only states with uncached computed vars are pre-fetched.
        assert Child2.get_name() not in root.substates
        assert Child3.get_name() not in root.substates

    # Get the unconnected sibling state, which will be used to `get_state` other instances.
    child = root.get_substate(Child.get_full_name().split("."))
    assert isinstance(child, Child)

    # Get an uncached child state.
    child2 = await child.get_state(Child2)
    assert child2.parent_var == 1

    # Set value on already-cached Child3 state (prefetched because it has a Computed Var).
    child3 = await child.get_state(Child3)
    child3.child3_var = 1

    assert await child.v == 2
    assert await child.v == 2
    root.parent_var = 2
    assert await child.v == 3


class Table(rx.ComponentState):
    """A table state."""

    _data: ClassVar[Var]

    @rx.var(cache=True, auto_deps=False)
    async def data(self) -> list[dict[str, Any]]:
        """Computed var over the given rows.

        Returns:
            The data rows.
        """
        return await self.get_var_value(self._data)

    @rx.var
    async def foo(self) -> list[dict[str, Any]]:
        """Another computed var that depends on data in this state.

        Returns:
            The data rows.
        """
        return await self.data

    @classmethod
    def get_component(cls, data: Var) -> rx.Component:
        """Get the component for the table.

        Args:
            data: The data var.

        Returns:
            The component.
        """
        cls._data = data
        cls.computed_vars["data"].add_dependency(cls, data)
        return rx.foreach(data, lambda d: rx.text(d.to_string()))


@pytest.mark.asyncio
async def test_async_computed_var_get_var_value(mock_app: rx.App, token: str):
    """A test where an async computed var depends on a var in another state.

    Args:
        mock_app: An app that will be returned by `get_app()`
        token: A token.
    """

    class OtherState(rx.State):
        """A state with a var."""

        data: list[dict[str, Any]] = [{"foo": "bar"}]

    mock_app._state = rx.State
    comp = Table.create(data=OtherState.data)
    state = await mock_app.state_manager.get_state(
        BaseStateToken(ident=token, cls=OtherState)
    )
    other_state = await state.get_state(OtherState)
    assert comp.State is not None
    # The state should have been pre-cached from the dependency.
    assert comp.State.get_name() in state.substates
    comp_state = await state.get_state(comp.State)
    assert comp_state.dirty_vars == set()

    other_state.data.append({"foo": "baz"})
    assert "data" in comp_state.dirty_vars
    assert "foo" in comp_state.dirty_vars


@pytest.mark.usefixtures("forked_registration_context")
def test_computed_var_mutability() -> None:
    class CvMixin(rx.State, mixin=True):
        @rx.var(cache=True, deps=["hi"])
        def cv(self) -> int:
            return 42

    class FirstCvState(CvMixin, rx.State):
        pass

    class SecondCvState(CvMixin, rx.State):
        pass

    first_cv = FirstCvState.computed_vars["cv"]
    second_cv = SecondCvState.computed_vars["cv"]

    assert first_cv is not second_cv
    assert first_cv._static_deps is not second_cv._static_deps


@pytest.mark.asyncio
async def test_add_dependency_get_state_regression(
    token: str, attached_mock_event_context: EventContext, mock_app: rx.App
):
    """Ensure that a state class can be fetched separately when it's is explicit dep."""

    class DataState(rx.State):
        """A state with a var."""

        data: Field[list[int]] = field(default_factory=lambda: [1, 2, 3])

    class StatsState(rx.State):
        """A state with a computed var depending on DataState."""

        @rx.var(cache=True)
        async def total(self) -> int:
            data_state = await self.get_state(DataState)
            return sum(data_state.data)

    StatsState.computed_vars["total"].add_dependency(StatsState, DataState.data)

    class OtherState(rx.State):
        """A state that gets DataState."""

        @rx.event
        async def fetch_data_state(self) -> None:
            print(await self.get_state(DataState))

    state = await attached_mock_event_context.state_manager.get_state(
        BaseStateToken(ident=token, cls=OtherState)
    )
    other_state = await state.get_state(OtherState)
    await other_state.fetch_data_state()  # Should not raise exception.


def test_override_base_method_skips_event_handler_wrapping():
    """A method marked with __override_base_method__ should not be wrapped as an EventHandler."""
    from reflex.state import _override_base_method

    class OverrideState(rx.State):
        @_override_base_method
        def custom_override(self) -> int:
            return 42

    # The marked method must remain a plain function, not an EventHandler.
    assert not isinstance(OverrideState.__dict__["custom_override"], EventHandler)
    assert "custom_override" not in OverrideState.event_handlers
    assert OverrideState().custom_override() == 42


def test_descriptor_attribute_is_not_a_field():
    """A custom descriptor on a state keeps its own access, and computed vars can depend on it."""

    class _IntDescriptor:
        def __init__(self):
            self._values: dict[int, int] = {}

        def __set_name__(self, owner, name):
            self._name = name

        def __get__(self, instance, owner):
            if instance is None:
                return self
            return self._values.get(id(instance), 0)

        def __set__(self, instance, value):
            self._values[id(instance)] = value

    class DescriptorState(rx.State):
        _desc_value: int = _IntDescriptor()  # pyright: ignore[reportAssignmentType]

        @rx.var
        def doubled(self) -> int:
            return self._desc_value * 2

    assert "_desc_value" not in DescriptorState.get_fields()
    assert "_desc_value" not in DescriptorState.base_vars
    # Descriptor remains the class-level attribute (not overwritten by a field).
    assert isinstance(DescriptorState.__dict__["_desc_value"], _IntDescriptor)
    state = DescriptorState(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    state._desc_value = 3
    assert state.doubled == 6

    # A computed var depending on the descriptor must register the dependency.
    deps = DescriptorState._var_dependencies.get("_desc_value", set())
    assert (DescriptorState, "doubled") in deps


def test_descriptor_overrides_inherited_descriptor():
    """A child state defining a descriptor with the same name as a parent overrides it."""

    class _Sentinel:
        def __init__(self, label: str):
            self.label = label
            self._values: dict[int, int] = {}

        def __get__(self, instance, owner):
            if instance is None:
                return self
            return self._values.get(id(instance), 0)

        def __set__(self, instance, value):
            self._values[id(instance)] = value

    parent_descriptor = _Sentinel("parent")
    child_descriptor = _Sentinel("child")

    class ParentDescState(rx.State):
        _shared: int = parent_descriptor  # pyright: ignore[reportAssignmentType]

        @rx.var
        def parent_view(self) -> int:
            return self._shared

    class ChildDescState(ParentDescState):
        _shared: int = child_descriptor  # pyright: ignore[reportAssignmentType]

        @rx.var
        def child_view(self) -> int:
            return self._shared * 10

    # The child class's descriptor wins on the class itself.
    assert ChildDescState.__dict__["_shared"] is child_descriptor
    # Child's computed var depends on child's _shared, parent's stays at parent.
    child_deps = ChildDescState._var_dependencies.get("_shared", set())
    parent_deps = ParentDescState._var_dependencies.get("_shared", set())
    assert (ChildDescState, "child_view") in child_deps
    assert (ParentDescState, "parent_view") in parent_deps


class OnLoadCancelState(State):
    """A test state whose on_load handler blocks until cancelled."""

    # Signalling gates, populated per-test with loop-local events.
    _gates: ClassVar[dict[str, asyncio.Event]] = {}

    @rx.event
    async def slow_handler(self):
        """Signal start, then block; signal again if cancelled."""
        type(self)._gates["started"].set()
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            type(self)._gates["cancelled"].set()
            raise


async def test_on_load_internal_supersedes_previous_navigation(
    app_module_mock,
    token,
    mock_root_event_context: EventContext,
    mock_base_state_event_processor: BaseStateEventProcessor,
):
    """A newer navigation cancels the previous unfinished on_load chain (#6593).

    Args:
        app_module_mock: The app module that will be returned by get_app().
        token: A token.
        mock_root_event_context: The mock root event context.
        mock_base_state_event_processor: The event processor.
    """
    assert OnLoadInternalState.event_handlers["on_load_internal"].supersedes
    assert not State.event_handlers["hydrate"].supersedes
    # A navigation must not cancel the snapshot of a pending hydrate.
    assert not State.event_handlers["hydrate_and_load"].supersedes

    app = app_module_mock.app = App(_state=State)
    app._state_manager = mock_root_event_context.state_manager

    def index():
        return "hello"

    app.add_page(index, on_load=OnLoadCancelState.slow_handler)
    app._compile_page("index")

    OnLoadCancelState._gates = {
        "started": asyncio.Event(),
        "cancelled": asyncio.Event(),
    }
    on_load_internal_name = format.format_event_handler(
        OnLoadInternalState.on_load_internal  # pyright: ignore[reportArgumentType]
    )

    async with mock_base_state_event_processor as processor:
        stale = await processor.enqueue(
            token,
            Event(
                name=on_load_internal_name,
                router_data={
                    RouteVar.PATH: "/",
                    RouteVar.ORIGIN: "/",
                    RouteVar.QUERY: {},
                },
            ),
        )
        await asyncio.wait_for(OnLoadCancelState._gates["started"].wait(), timeout=5)

        # Navigate to a page without on_load events (fast path).
        current = await processor.enqueue(
            token,
            Event(
                name=on_load_internal_name,
                router_data={
                    RouteVar.PATH: "/other",
                    RouteVar.ORIGIN: "/other",
                    RouteVar.QUERY: {},
                },
            ),
        )
        await asyncio.wait_for(OnLoadCancelState._gates["cancelled"].wait(), timeout=5)
        # The fresh navigation completes without waiting behind the stale chain.
        await asyncio.wait_for(current.wait_all(), timeout=5)
        assert stale.done()


def test_state_snapshot_hashes_keep_dict_key_order():
    """Defaults that differ only in dict key order render differently, so hash differently."""
    var_name = f"ordered{FIELD_MARKER}"
    names_digest, ordered_hash = state_snapshot_hashes({
        "state": {var_name: {"alpha": 1, "beta": 2}}
    })
    reordered_names_digest, reordered_hash = state_snapshot_hashes({
        "state": {var_name: {"beta": 2, "alpha": 1}}
    })
    assert reordered_names_digest == names_digest
    assert reordered_hash != ordered_hash


def test_serialize_var_orders_sets():
    """A set serializes the same however it iterates; a list keeps its order."""
    assert _serialize_var({"z", "x", "y"}) == '["x", "y", "z"]'
    assert _serialize_var(frozenset({10, 2, 1})) == "[1, 2, 10]"
    assert _serialize_var({"k": [{42, "x"}]}) == '{"k": [["x", 42]]}'
    assert _serialize_var(["z", "é", "z"]) == '["z", "é", "z"]'


_SET_DEFAULTS_SCRIPT = """
import asyncio
import json
import sys

from reflex.compiler.utils import compile_state
from reflex.state import (
    State,
    _diff_against_initial_state,
    _resolve_delta,
    state_snapshot_hashes,
)


class Tags(State):
    tags: set[str] = {"x", "y", "z", "w"}
    frozen: frozenset[str] = frozenset({"a", "b", "c"})
    mixed: set[int | str] = {42, "x", "y", "z"}


async def hydrate(hashes):
    delta = await _resolve_delta(State(_reflex_internal_init=True).dict(initial=True))
    return await _diff_against_initial_state(State, delta, hashes)


if len(sys.argv) == 1:
    print(json.dumps(state_snapshot_hashes(compile_state(State))))
else:
    print(json.dumps(asyncio.run(hydrate(json.loads(sys.argv[1])))))
"""


def test_hydrate_skips_set_defaults_compiled_with_another_hash_seed(tmp_path: Path):
    """A backend sends no set default the frontend was compiled with.

    The compiler and the backend are separate processes, so their sets
    iterate in different orders.

    Args:
        tmp_path: pytest fixture for a temporary directory.
    """
    script = tmp_path / "set_defaults.py"
    script.write_text(_SET_DEFAULTS_SCRIPT)

    def run(seed: str, *args: str) -> str:
        return subprocess.run(
            [sys.executable, str(script), *args],
            capture_output=True,
            text=True,
            check=True,
            cwd=tmp_path,
            env={**os.environ, "PYTHONHASHSEED": seed},
        ).stdout.strip()

    assert run("2", run("1")) == "{}"


_ALIAS_ITEM = TypeVar("_ALIAS_ITEM")
NameAlias = TypeAliasType("NameAlias", str)
KeyAlias = TypeAliasType("KeyAlias", Literal["a", "b"])
ItemsAlias = TypeAliasType("ItemsAlias", list[_ALIAS_ITEM], type_params=(_ALIAS_ITEM,))  # pyright: ignore[reportGeneralTypeIssues]


class AliasAnnotatedState(BaseState):
    """A state with vars annotated through TypeAliasType (PEP 695 aliases)."""

    name: NameAlias = "x"
    key: KeyAlias = "a"
    entries: ItemsAlias[str] = []
    maybe: KeyAlias | None = None

    @rx.event
    def assign(self):
        """Assign a new value to every alias-annotated var."""
        self.name = "y"
        self.key = "b"
        self.entries = ["z"]
        self.maybe = "a"


def test_setattr_alias_annotated_var(mocker: MockerFixture):
    """Assigning alias-annotated state vars via an event handler works.

    The __setattr__ type guard must resolve TypeAliasType annotations and only
    log a mismatch instead of raising TypeError from isinstance().

    Args:
        mocker: Pytest mock fixture.
    """
    error_mock = mocker.patch("reflex_base.vars.base.logger.error")
    state = AliasAnnotatedState(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    state.assign()
    assert state.name == "y"
    assert state.key == "b"
    assert state.entries == ["z"]
    assert state.maybe == "a"
    error_mock.assert_not_called()

    # A mismatched value is logged by the guard, not raised.
    state.key = 1  # pyright: ignore[reportAttributeAccessIssue]
    assert state.key == 1
    error_mock.assert_called_once()


class KeyedCounter(rx.ComponentState):
    """A component state used to check how its instances are named."""

    count: int = 0

    @classmethod
    def get_component(cls, **props) -> rx.Component:
        """Render the counter.

        Args:
            props: The component props.

        Returns:
            The component.
        """
        return rx.text(cls.count, **props)


def test_component_state_key_names_the_state():
    """``_state_key`` names the instance; an unkeyed one is numbered."""
    keyed = KeyedCounter.create(_state_key="cart").State
    unkeyed = KeyedCounter.create().State

    assert keyed is not None
    assert unkeyed is not None
    assert keyed.__name__ == "KeyedCounter__cart"
    assert unkeyed.__name__.startswith("KeyedCounter_n")


def test_component_state_key_is_independent_of_creation_order():
    """A keyed name is fixed; unkeyed names follow the order they are made in."""
    keyed = KeyedCounter.create(_state_key="stable").State
    unkeyed_before = KeyedCounter.create().State
    KeyedCounter.create(_state_key="stable2")
    unkeyed_after = KeyedCounter.create().State

    assert keyed is not None
    assert unkeyed_before is not None
    assert unkeyed_after is not None
    assert keyed.__name__ == "KeyedCounter__stable"
    assert unkeyed_before.__name__ != unkeyed_after.__name__


class KeyedFirstCounter(rx.ComponentState):
    """Names a keyed instance before an unkeyed one."""

    count: int = 0

    @classmethod
    def get_component(cls, **props) -> rx.Component:
        """Render the counter.

        Args:
            props: The component props.

        Returns:
            The component.
        """
        return rx.text(cls.count, **props)


class UnkeyedFirstCounter(rx.ComponentState):
    """Names an unkeyed instance before a keyed one."""

    count: int = 0

    @classmethod
    def get_component(cls, **props) -> rx.Component:
        """Render the counter.

        Args:
            props: The component props.

        Returns:
            The component.
        """
        return rx.text(cls.count, **props)


def test_keyed_name_does_not_collide_when_keyed_is_created_first():
    """A key shaped like a generated name stays in its own namespace."""
    keyed = KeyedFirstCounter.create(_state_key="n1").State
    unkeyed = KeyedFirstCounter.create().State

    assert keyed is not None
    assert unkeyed is not None
    assert keyed.__name__ == "KeyedFirstCounter__n1"
    assert unkeyed.__name__ == "KeyedFirstCounter_n1"


def test_keyed_name_does_not_collide_when_unkeyed_is_created_first():
    """The namespaces stay separate whichever instance is created first."""
    unkeyed = UnkeyedFirstCounter.create().State
    keyed = UnkeyedFirstCounter.create(_state_key="n1").State

    assert keyed is not None
    assert unkeyed is not None
    assert unkeyed.__name__ == "UnkeyedFirstCounter_n1"
    assert keyed.__name__ == "UnkeyedFirstCounter__n1"


@pytest.mark.parametrize(
    "bad_key",
    ["not an identifier", "1leading_digit", "", 1, ("a",), "cartItem", "Cart"],
    ids=["spaces", "digit", "empty", "int", "tuple", "camel", "capitalized"],
)
def test_component_state_rejects_an_unusable_key(bad_key):
    """A key becomes part of a class name, so it has to be an identifier string.

    The default state name is snake-cased, so ``cartItem`` would name the same
    state as ``cart_item``.

    Args:
        bad_key: A key that cannot name a class.
    """
    with pytest.raises(ValueError) as error:
        KeyedCounter.create(_state_key=bad_key)
    assert str(error.value) == (
        "_state_key must be a string that is a valid Python identifier without "
        f"uppercase letters, got {bad_key!r}."
    )


def test_component_state_rejects_a_duplicate_key():
    """A key is unique among the instances of a component."""
    KeyedCounter.create(_state_key="only_once")

    with pytest.raises(StateValueError) as error:
        KeyedCounter.create(_state_key="only_once")
    assert str(error.value) == (
        f"_state_key='only_once' is already used by a {__name__}.KeyedCounter "
        "instance. A key names one state per component: create the component "
        "once and reuse that instance on every page that renders it, or pick "
        "another key."
    )


@pytest.mark.parametrize(
    ("mode", "expect_minified"),
    [(None, False), (True, True), (False, False)],
)
def test_state_name_resolution(temp_minify_json, monkeypatch, mode, expect_minified):
    """Minified name only when env is ENABLED and config has the entry."""
    if mode is not None:
        set_minify_modes(monkeypatch, states=mode)

    class TestState(BaseState):
        pass

    if mode is not None:
        install_config(states={get_state_full_path(TestState): "f"})

    name = TestState.get_name()
    assert (name == "f") is expect_minified
    if not expect_minified:
        assert "test_state" in name.lower()


@pytest.mark.parametrize(
    ("mode", "expected"),
    [(None, "my_handler"), (True, "d"), (False, "my_handler")],
)
def test_event_name_resolution(temp_minify_json, monkeypatch, mode, expected):
    """Minified handler name only when env is ENABLED and config has the entry."""
    import reflex as rx
    from reflex.utils.format import get_event_handler_parts

    class EventNameState(State):
        @rx.event
        def my_handler(self):
            pass

    if mode is not None:
        set_minify_modes(monkeypatch, events=mode)
        install_config(
            events={get_state_full_path(EventNameState): {"my_handler": "d"}}
        )

    _, name = get_event_handler_parts(EventNameState.event_handlers["my_handler"])
    assert name == expected


def test_setvar_registered_with_config(temp_minify_json, monkeypatch):
    """Test that ``setvar`` is resolvable to its minified name."""
    set_minify_modes(monkeypatch, events=True)
    state_path = f"{__name__}.State.TestStateWithSetvar"
    install_config(
        states={state_path: "b"},
        events={state_path: {"setvar": "s"}},
        include_state_root=True,
    )

    class TestStateWithSetvar(State):
        pass

    assert resolved_event_id(TestStateWithSetvar, "setvar") == "s"


def test_auto_setter_registered_with_config(temp_minify_json, monkeypatch):
    """Test that auto-setters (set_*) are resolvable to their minified name."""
    set_minify_modes(monkeypatch, events=True)
    # `_init_var` reads the flag when the class is created; it defaults to off.
    monkeypatch.setattr("reflex.state.get_state_auto_setters", lambda: True)
    state_path = f"{__name__}.State.TestStateWithAutoSetter"
    install_config(
        states={state_path: "b"},
        events={state_path: {"set_count": "c", "setvar": "v"}},
        include_state_root=True,
    )

    class TestStateWithAutoSetter(State):
        count: int = 0

    assert "set_count" in TestStateWithAutoSetter.event_handlers
    assert resolved_event_id(TestStateWithAutoSetter, "set_count") == "c"


def test_dynamic_handlers_not_registered_without_config(temp_minify_json):
    """Test that dynamic handlers have no resolved minified name without config."""

    class TestStateNoConfig(State):
        count: int = 0

    for handler_name in TestStateNoConfig.event_handlers:
        assert resolved_event_id(TestStateNoConfig, handler_name) is None


def test_add_event_handler_registered_with_config(temp_minify_json, monkeypatch):
    """Test that dynamically added event handlers via _add_event_handler are registered."""
    import reflex as rx

    set_minify_modes(monkeypatch, events=True)
    state_path = f"{__name__}.State.TestStateWithDynamicHandler"
    install_config(
        states={state_path: "b"},
        events={state_path: {"dynamic_handler": "d", "setvar": "v"}},
        include_state_root=True,
    )

    class TestStateWithDynamicHandler(State):
        pass

    @rx.event
    def dynamic_handler(self):
        pass

    TestStateWithDynamicHandler._add_event_handler("dynamic_handler", dynamic_handler)

    assert resolved_event_id(TestStateWithDynamicHandler, "dynamic_handler") == "d"


def test_component_state_picks_up_minified_name(temp_minify_json, monkeypatch):
    """``ComponentState.create()`` instances are real state classes too.

    They register via ``__init_subclass__`` like any other state, so as
    long as the minify resolver is installed before ``create()`` runs,
    the resulting class gets the minified name from ``minify.json``.
    """
    import reflex as rx

    set_minify_modes(monkeypatch, states=True, events=True)
    # ComponentState.create() names the class it builds with a ``_n<count>``
    # suffix and keys it under the component's module, so the path under
    # which the resolver will look it up is fully determined ahead of time.
    instance_count = rx.ComponentState._per_component_state_instance_count + 1
    instance_path = f"{__name__}.State.ComponentStateMinifyExample_n{instance_count}"
    install_config(
        states={instance_path: "z"},
        events={instance_path: {"increment": "i", "setvar": "s"}},
        include_state_root=True,
    )

    class ComponentStateMinifyExample(rx.ComponentState):
        count: int = 0

        @rx.event
        def increment(self):
            self.count += 1

        @classmethod
        def get_component(cls, **props):
            return rx.fragment()

    ComponentStateMinifyExample.create()
    instance_cls = next(
        cls
        for cls in RegistrationContext.get().base_states.values()
        if cls.__name__ == f"ComponentStateMinifyExample_n{instance_count}"
    )

    assert instance_cls.get_name() == "z"
    assert resolved_event_id(instance_cls, "increment") == "i"


def test_state_created_after_resolver_install_uses_minified_name(
    temp_minify_json, monkeypatch
):
    """A state class created after the resolver is installed gets its
    minified name at registration time — no later refresh needed.

    This is the path exercised by ``ComponentState.create()`` and any
    locally-defined state inside a page function: the class doesn't
    exist when ``minify.json`` is loaded, so the resolver must be
    consulted lazily on first lookup.
    """
    set_minify_modes(monkeypatch, states=True)
    late_path = f"{__name__}.State.LateBornState"
    install_config(states={late_path: "lb"})

    class LateBornState(State):
        pass

    ctx = RegistrationContext.get()
    assert LateBornState.get_name() == "lb"
    # State stays un-minified, so the parent prefix is its default snake form.
    assert ctx.base_states.get(f"{State.get_full_name()}.lb") is LateBornState


def test_add_event_handler_registered_after_resolver_swap(
    temp_minify_json, monkeypatch
):
    """Handlers added to a state that predates the resolver swap still register.

    Swapping the resolver renames already-registered states, so the
    "is this class registered?" check must not depend on the resolved name.
    """
    import reflex as rx

    set_minify_modes(monkeypatch, states=True, events=True)

    # The class exists *before* the config is installed.
    class PreSwapState(State):
        pass

    state_path = get_state_full_path(PreSwapState)
    install_config(
        states={state_path: "b"},
        events={state_path: {"post_swap_handler": "d"}},
        include_state_root=True,
    )
    assert PreSwapState.get_name() == "b"

    @rx.event
    def post_swap_handler(self):
        pass

    PreSwapState._add_event_handler("post_swap_handler", post_swap_handler)

    handlers = RegistrationContext.get().event_handlers
    assert f"{PreSwapState.get_full_name()}.d" in handlers


def test_get_class_substate_with_parent_child_name_collision(
    temp_minify_json, monkeypatch
):
    """Test that get_class_substate resolves correctly when parent and child
    share the same minified name (IDs are only sibling-unique).
    """
    set_minify_modes(monkeypatch, states=True)

    # Build State -> ParentClassSubstateCollision -> ChildClassSubstateCollision
    # where both children minify to "b". Class names are deliberately unique
    # so ``_handle_local_def`` doesn't append a numeric suffix.
    class ParentClassSubstateCollision(State):
        pass

    class ChildClassSubstateCollision(ParentClassSubstateCollision):
        pass

    install_config(
        states={
            get_state_full_path(ParentClassSubstateCollision): "b",
            get_state_full_path(ChildClassSubstateCollision): "b",
        }
    )

    assert ParentClassSubstateCollision.get_name() == "b"
    assert ChildClassSubstateCollision.get_name() == "b"

    state_prefix = State.get_full_name()
    assert ChildClassSubstateCollision.get_full_name() == f"{state_prefix}.b.b"

    resolved = State.get_class_substate(f"{state_prefix}.b.b")
    assert resolved is ChildClassSubstateCollision


def test_get_substate_with_parent_child_name_collision(temp_minify_json, monkeypatch):
    """Test that get_substate (instance method) resolves correctly when parent
    and child share the same minified name.
    """
    import reflex as rx

    set_minify_modes(monkeypatch, states=True)

    class ParentInstanceSubstateCollision(State):
        pass

    class ChildInstanceSubstateCollision(ParentInstanceSubstateCollision):
        @rx.event
        def my_handler(self):
            pass

    install_config(
        states={
            get_state_full_path(ParentInstanceSubstateCollision): "b",
            get_state_full_path(ChildInstanceSubstateCollision): "b",
        }
    )

    root = State(_reflex_internal_init=True)  # type: ignore[call-arg]

    resolved = root.get_substate([State.get_name(), "b", "b"])
    assert type(resolved) is ChildInstanceSubstateCollision


def test_first_substate_is_not_mistaken_for_its_parent(temp_minify_json, monkeypatch):
    """A minified substate resolves to itself, not to the state it hangs off.

    The parent resolves the always-dirty child by class, so its minified name
    never has to match one recorded when the child was created.

    Args:
        temp_minify_json: Temporary ``minify.json`` location.
        monkeypatch: The pytest monkeypatch fixture.
    """
    set_minify_modes(monkeypatch, states=True)
    parent_path = f"{__name__}.State.DirtyParent"
    install_config(
        states={parent_path: "b", f"{parent_path}.DirtyChild": "c"},
    )

    class DirtyParent(State):
        pass

    class DirtyChild(DirtyParent):
        @rx.var(cache=False)
        def always_dirty(self) -> int:
            return 1

    try:
        assert DirtyParent.get_name() == "b"
        assert DirtyChild.get_name() == "c"
        assert DirtyParent.get_class_substate(DirtyChild.get_name()) is DirtyChild
        assert DirtyChild in DirtyParent._get_potentially_dirty_states()
    finally:
        # The forked registry forgets these states; State's class-level set
        # outlives the test and would send later deltas looking for them.
        State._always_dirty_substates.discard(DirtyParent)


def test_resolved_name_survives_cache_pressure(temp_minify_json, monkeypatch):
    """A resolved name is never recomputed from a scope with no context.

    The name caches are keyed only by the class but the resolver lives in a
    ContextVar, so a bounded cache would evict a name and let any later caller
    without a registration context pin the default name process-wide.

    Args:
        temp_minify_json: Temporary ``minify.json`` location.
        monkeypatch: The pytest monkeypatch fixture.
    """
    set_minify_modes(monkeypatch, states=True)
    parent_path = f"{__name__}.State.PressureState"
    install_config(states={parent_path: "b"})

    class PressureState(State):
        pass

    assert PressureState.get_name() == "b"

    # More distinct classes than a default lru_cache would hold.
    fillers = [
        type(f"Filler{index}", (BaseState,), {"__module__": __name__})
        for index in range(150)
    ]
    try:
        for filler in fillers:
            filler.get_name()

        def resolve_without_context() -> tuple[RegistrationContext | None, str]:
            return RegistrationContext.try_get(), PressureState.get_name()

        ctx, name = contextvars.Context().run(resolve_without_context)
        assert ctx is None
        assert name == "b", "name was re-resolved without a registration context"
        assert PressureState.get_name() == "b"
    finally:
        State.get_name.cache_clear()
        State.get_full_name.cache_clear()


def test_setattr_unannotated_empty_containers(mocker: MockerFixture) -> None:
    """Empty unannotated containers accept values when assigned later."""

    class EmptyContainerState(rx.State):
        mapping = {}
        pair = ()
        items = []

    error_mock = mocker.patch("reflex_base.vars.base.logger.error")
    state = EmptyContainerState(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]

    state.mapping = {"key": "value"}  # pyright: ignore[reportAttributeAccessIssue]
    state.pair = (1, "value")  # pyright: ignore[reportAttributeAccessIssue]
    state.items = [1]  # pyright: ignore[reportAttributeAccessIssue]

    assert state.mapping == {"key": "value"}
    assert state.pair == (1, "value")
    assert state.items == [1]
    error_mock.assert_not_called()


def test_unannotated_nested_empty_container_keeps_element_type() -> None:
    """An empty container next to a typed one keeps the typed element type."""

    class NestedEmptyState(rx.State):
        nested = [[], [1]]

    assert NestedEmptyState.nested[0][0]._var_type is int


def test_redeclared_var_is_independent_of_the_inherited_one() -> None:
    """A substate redeclaring an inherited var gets its own var, stored on the substate."""

    class ShadowParent(BaseState):
        shadowed_value: int = 1

        def set_value(self):
            self.shadowed_value = 2

    class ShadowChild(ShadowParent):
        shadowed_value: str = "ninety-nine"  # pyright: ignore[reportIncompatibleVariableOverride, reportAssignmentType]

    child_var = cast("Var", ShadowChild.shadowed_value)
    assert child_var._var_type is str
    assert child_var._js_expr != cast("Var", ShadowParent.shadowed_value)._js_expr

    parent = ShadowParent()  # pyright: ignore [reportCallIssue]
    child = cast("ShadowChild", parent.substates[ShadowChild.get_name()])
    # The inherited handler runs on the parent, which declared it.
    child.set_value()
    assert parent.shadowed_value == 2
    assert child.shadowed_value == "ninety-nine"
    child.shadowed_value = "changed"
    assert parent.shadowed_value == 2
    assert parent.get_delta() == {
        ShadowParent.get_full_name(): {"shadowed_value" + FIELD_MARKER: 2},
        ShadowChild.get_full_name(): {"shadowed_value" + FIELD_MARKER: "changed"},
    }


def test_base_var_shadowing_parent_before_mixin_does_not_raise() -> None:
    """A mixin after the parent cannot shadow the parent's class attribute lookup."""

    class ShadowParent(BaseState):
        shadowed_value: int = 1

    class ShadowMixin(BaseState, mixin=True):
        shadowed_value: str = "ninety-nine"

    class ShadowChild(ShadowParent, ShadowMixin):  # pyright: ignore[reportIncompatibleVariableOverride]
        pass

    assert isinstance(ShadowChild.shadowed_value, Var)
    assert ShadowChild.get_fields()["shadowed_value"]._owner is ShadowParent


def test_base_var_related_mixins_can_override() -> None:
    """A mixin subclass may intentionally override its base mixin's var."""

    class BaseMixin(BaseState, mixin=True):
        value: int = 1

    class ExtendedMixin(BaseMixin, mixin=True):
        value: int = 2

    class CombinedState(ExtendedMixin, State):
        pass

    assert isinstance(CombinedState.value, Var)
    assert CombinedState.get_fields()["value"].default == 2


def test_base_var_annotation_only_mixin_does_not_raise() -> None:
    """An annotation-only mixin declaration does not shadow the parent var."""

    class ShadowParent(BaseState):
        shadowed_value: int = 1

    class AnnotationOnlyMixin(BaseState, mixin=True):
        shadowed_value: int

    class ShadowChild(AnnotationOnlyMixin, ShadowParent):
        pass

    assert isinstance(ShadowChild.shadowed_value, Var)
    assert ShadowChild.get_fields()["shadowed_value"]._owner is ShadowParent
    assert (
        cast("Var", ShadowChild.shadowed_value)._js_expr
        == cast("Var", ShadowParent.shadowed_value)._js_expr
    )


def test_base_var_annotation_only_mixin_keeps_var_of_parents_mixin() -> None:
    """The parent's var is kept when the parent got it from a mixin of its own."""

    class ValueMixin(BaseState, mixin=True):
        shadowed_value: int = 1

    class ShadowParent(ValueMixin, BaseState):
        pass

    class AnnotationOnlyMixin(BaseState, mixin=True):
        shadowed_value: int

    class ShadowChild(AnnotationOnlyMixin, ShadowParent):
        pass

    assert ShadowChild.get_fields()["shadowed_value"]._owner is ShadowParent


def test_base_var_reannotating_annotation_only_mixin_var_keeps_parent_var() -> None:
    """Re-annotating a var that a mixin only annotates keeps the parent's var."""

    class ShadowParent(BaseState):
        shadowed_value: int = 1

    class AnnotationOnlyMixin(BaseState, mixin=True):
        shadowed_value: int

    class ShadowChild(AnnotationOnlyMixin, ShadowParent):
        shadowed_value: int

    assert ShadowChild.get_fields()["shadowed_value"]._owner is ShadowParent


def test_base_var_shadowing_non_state_descriptor_does_not_raise() -> None:
    """Re-annotating to win over a descriptor from a non-state base is not a shadow."""
    from reflex_base.vars.hybrid_property import hybrid_property

    class SharedMixin:
        @hybrid_property
        def descriptor_value(self) -> int:
            return 1

    class PlainBase(SharedMixin):
        pass

    class OverridingState(SharedMixin, BaseState):
        descriptor_value: int = 5  # pyright: ignore[reportIncompatibleVariableOverride, reportAssignmentType]

    class DescriptorChild(PlainBase, OverridingState):
        descriptor_value: int  # pyright: ignore[reportGeneralTypeIssues, reportIncompatibleVariableOverride]

    assert isinstance(DescriptorChild.descriptor_value, Var)


def test_redeclared_var_wins_over_a_closer_descriptor() -> None:
    """A var declared on the class itself wins over any inherited descriptor."""
    from reflex_base.vars.hybrid_property import hybrid_property

    class CloserMixin:
        @hybrid_property
        def outranked_value(self) -> int:
            return 1

    class OutrankedParent(BaseState):
        outranked_value: int = 1  # pyright: ignore[reportIncompatibleVariableOverride, reportAssignmentType]

    class OutrankedChild(CloserMixin, OutrankedParent):
        outranked_value: str = "x"  # pyright: ignore[reportIncompatibleVariableOverride, reportAssignmentType]

    assert OutrankedChild.get_fields()["outranked_value"]._owner is OutrankedChild
    assert cast("Var", OutrankedChild.outranked_value)._var_type is str


def test_base_var_bare_reannotation_does_not_raise() -> None:
    """A bare re-annotation of an inherited var is inert and stays allowed."""

    class ReannotatedParent(BaseState):
        reannotated_value: int = 1

    class ReannotatingChild(ReannotatedParent):
        reannotated_value: int  # pyright: ignore[reportGeneralTypeIssues]

    assert isinstance(ReannotatingChild.reannotated_value, Var)


@pytest.mark.usefixtures("forked_registration_context")
def test_composite_var_dep_tracks_fields_in_every_state():
    """A dependency on a var spanning two states must track both states' fields.

    `VarData` groups field names by the state that owns them, so merging a var
    built from `StateA.a_field` with one built from `StateB.b_field` keeps
    both. Before that grouping the merge kept only the first state's fields and
    a computed var depending on the composite went stale whenever the other
    state changed.
    """
    from reflex_base.vars.base import Var, VarData

    class _CompositeDepStateA(rx.State):
        a_field: str = "a"

    class _CompositeDepStateB(rx.State):
        b_field: str = "b"

    composite = Var(
        "combo",
        _var_data=VarData.merge(
            cast("Var", _CompositeDepStateA.a_field)._get_all_var_data(),
            cast("Var", _CompositeDepStateB.b_field)._get_all_var_data(),
        ),
    )

    a_name = _CompositeDepStateA.get_full_name()
    b_name = _CompositeDepStateB.get_full_name()
    assert dict(composite._dependency_fields()) == {
        a_name: ("a_field",),
        b_name: ("b_field",),
    }

    class _CompositeDepConsumer(rx.State):
        @rx.var(deps=[composite], cache=True)
        def combined(self) -> str:
            return "x"

    static_deps = _CompositeDepConsumer.__dict__["combined"]._static_deps
    assert "a_field" in static_deps.get(a_name, set())
    assert "b_field" in static_deps.get(b_name, set())


def test_getstate_holds_only_the_fields_of_the_state():
    """A pickle holds the state's own fields and nothing for older workers.

    Workers of the previous release cannot load a state of this one, so the
    empty entries once added for them are gone.
    """

    class OwnFieldsState(BaseState):
        count: int = 0
        _secret: str = ""

    state = OwnFieldsState(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    state.count = 2

    pickled = state.__getstate__()
    assert pickled["count"] == 2
    assert pickled["_secret"] == ""
    assert not {"dirty_vars", "dirty_substates", "_backend_vars"} & pickled.keys()


def test_setstate_migrates_older_pickles():
    """Older pickles kept backend vars in a dict of their own and the dirty sets."""

    class LegacyPickleState(BaseState):
        count: int = 0
        _secret: str = ""

    class LegacyPickleSubstate(LegacyPickleState):
        pass

    state = LegacyPickleState(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    state.__setstate__({
        "count": 3,
        "_backend_vars": {"_secret": "s"},
        "dirty_vars": {"count"},
        "dirty_substates": set(),
    })

    assert state.count == 3
    assert state._secret == "s"
    assert state.dirty_vars == set()
    assert "_backend_vars" not in state.__dict__

    # Substate pickles carried copies of inherited backend vars; they are dropped.
    substate = LegacyPickleSubstate(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    substate.__setstate__({"_backend_vars": {"_secret": "stale"}, "dirty_vars": set()})
    assert "_secret" not in substate.__dict__
    assert "dirty_vars" not in substate.__dict__


def test_pickle_keeps_generated_defaults():
    """A default from a factory is saved even if the field was never read."""
    import uuid

    class GeneratedDefaultState(BaseState):
        count: int = 0
        session_id: Field[str] = field(default_factory=lambda: uuid.uuid4().hex)
        _token: Field[str] = field(default_factory=lambda: uuid.uuid4().hex)

    state = GeneratedDefaultState(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    state.count = 1
    blob = pickle.dumps(state)
    first, second = pickle.loads(blob), pickle.loads(blob)
    assert first.session_id == second.session_id == state.session_id
    assert first._token == second._token == state._token


def test_bookkeeping_fields_are_not_proxied():
    """A field declared with is_var=False, like router_data, is returned as is."""
    state = BaseState(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    state.router_data = {"headers": {"a": "b"}}
    assert type(state.router_data) is dict
    assert type(state.router_data["headers"]) is dict


def test_handler_held_by_another_class_is_not_bound():
    """An event handler on a class that is not its state stays an EventHandler."""

    class HandlerState(BaseState):
        count: int = 0

        def increment(self):
            self.count += 1

    class Holder:
        on_done = HandlerState.increment

    class OtherHandlerState(BaseState):
        on_done = HandlerState.increment

    assert isinstance(Holder().on_done, EventHandler)
    assert isinstance(
        OtherHandlerState(_reflex_internal_init=True).on_done,  # pyright: ignore [reportCallIssue]
        EventHandler,
    )


def test_substate_on_its_own_holds_inherited_vars():
    """A substate instantiated without its parent stores the vars it inherits."""

    class OrphanParent(BaseState):
        value: int = 1

        def bump(self):
            self.value += 1

    class OrphanChild(OrphanParent):
        pass

    child = OrphanChild(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    assert child.value == 1
    child.bump()
    assert child.value == 2
    assert child.__dict__["value"] == 2


def test_setstate_drops_the_legacy_router_entry():
    """Unpickling a pre-split state must not route `router` through the setter.

    Older pickles stored the whole `RouterData` under `router`, which is now a
    descriptor. Restoring it with `object.__setattr__` would shadow that
    descriptor on the instance; assigning it would decompose into the per-field
    vars and resurrect stale connection data. The schema check in
    `_deserialize` discards such states anyway, so the entry is simply dropped.
    """
    state = BaseState(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    legacy = {
        "parent_state": None,
        "substates": {},
        "router": RouterData.from_router_data({
            constants.RouteVar.CLIENT_TOKEN: "stale-token",
        }),
        "dirty_vars": set(),
    }

    state.__setstate__(legacy)

    # The entry is gone rather than shadowing the descriptor...
    assert "router" not in state.__dict__
    # ...and `router` still resolves through the switchboard to live fields.
    assert state.router.session.client_token == ""


def test_previous_release_pickle_keys_are_reserved():
    """A field cannot take the name older pickles kept the backend vars under."""
    with pytest.raises(StateValueError, match="_backend_vars"):

        class ClashingState(BaseState):
            _backend_vars: dict = {}  # pyright: ignore[reportIncompatibleVariableOverride]


def test_default_full_name_ignores_the_resolver(temp_minify_json, monkeypatch):
    """The name persisted keys use stays put when the state is renamed.

    Args:
        temp_minify_json: Temporary ``minify.json`` location.
        monkeypatch: The pytest monkeypatch fixture.
    """

    class DefaultNamedRoot(BaseState):
        pass

    class DefaultNamedChild(DefaultNamedRoot):
        pass

    default_name = DefaultNamedChild._get_default_full_name()
    assert default_name == DefaultNamedChild.get_full_name()

    root_path = get_state_full_path(DefaultNamedRoot)
    set_minify_modes(monkeypatch, states=True)
    install_config(
        states={
            root_path: StateEntry(id="r", parent=None),
            get_state_full_path(DefaultNamedChild): StateEntry(
                id="c", parent=root_path
            ),
        }
    )
    assert DefaultNamedChild.get_full_name() == "r.c"
    assert DefaultNamedChild._get_default_full_name() == default_name


def test_minified_vars_reach_the_wire(temp_minify_json, monkeypatch):
    """Vars with an id go by it in Var expressions, deltas and full state dicts.

    Args:
        temp_minify_json: Temporary ``minify.json`` location.
        monkeypatch: The pytest monkeypatch fixture.
    """
    set_minify_modes(monkeypatch, states=True, vars=True)
    root_path = f"{__name__}.WireVarRoot"
    path = f"{root_path}.WireVarState"
    install_config(
        states={
            root_path: StateEntry(id="r", parent=None),
            path: StateEntry(id="w", parent=root_path),
        },
        vars={path: {"count": "c", "doubled": "d"}},
    )

    class WireVarRoot(BaseState):
        pass

    class WireVarState(WireVarRoot):
        count: int = 0
        label: str = ""

        @rx.var
        def doubled(self) -> int:
            return self.count * 2

    assert str(WireVarState.count) == "$rx_r__w.c"
    assert str(WireVarState.doubled) == "$rx_r__w.d"
    # A var without an id keeps its key, marker and all.
    assert str(WireVarState.label) == f"$rx_r__w.label{FIELD_MARKER}"
    assert WireVarState._var_names_by_key == {
        "c": "count",
        "d": "doubled",
        f"label{FIELD_MARKER}": "label",
    }

    state = WireVarState(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    assert state.dict() == {"r.w": {"c": 0, "d": 0, f"label{FIELD_MARKER}": ""}}
    state.count = 2
    assert state.get_delta() == {"r.w": {"c": 2, "d": 4}}


class ProxiedWireVarState(BaseState):
    """A root state whose var minifies, entered by a background task."""

    count: int = 0


@pytest.mark.asyncio
async def test_minified_vars_reach_the_wire_from_an_entered_state(
    temp_minify_json: Path,
    monkeypatch: pytest.MonkeyPatch,
    token: str,
    state_manager: StateManager,
    attached_mock_event_context: EventContext,
):
    """A state a background task entered keys its dict and delta by minified names.

    Args:
        temp_minify_json: Temporary ``minify.json`` location.
        monkeypatch: The pytest monkeypatch fixture.
        token: The client token.
        state_manager: The state manager to exercise.
        attached_mock_event_context: The attached event context.
    """
    set_minify_modes(monkeypatch, states=True, vars=True)
    path = get_state_full_path(ProxiedWireVarState)
    install_config(
        states={path: StateEntry(id="p", parent=None)},
        vars={path: {"count": "c"}},
    )
    state_token = BaseStateToken(ident=token, cls=ProxiedWireVarState)
    async with state_manager.modify_state(state_token) as root:
        assert isinstance(root, ProxiedWireVarState)
        root._event_context = attached_mock_event_context

    async with root:
        root.count = 2
        assert root.get_delta() == {"p": {"c": 2}}
        assert root.dict()["p"]["c"] == 2


def test_minified_names_rebuilt_for_existing_states(temp_minify_json, monkeypatch):
    """Installing a config after the states exist renames what they send.

    Dependency tracking and always-dirty substates are keyed by class, so they
    keep working under the new names.

    Args:
        temp_minify_json: Temporary ``minify.json`` location.
        monkeypatch: The pytest monkeypatch fixture.
    """

    class LateRoot(BaseState):
        count: int = 0

    class LateChild(LateRoot):
        @rx.var
        def doubled(self) -> int:
            return self.count * 2

        @rx.var(cache=False)
        def mirrored(self) -> int:
            return self.count

    root_path = get_state_full_path(LateRoot)
    child_path = get_state_full_path(LateChild)
    set_minify_modes(monkeypatch, states=True, vars=True)
    install_config(
        states={
            root_path: StateEntry(id="r", parent=None),
            child_path: StateEntry(id="k", parent=root_path),
        },
        vars={root_path: {"count": "c"}, child_path: {"doubled": "d", "mirrored": "m"}},
    )

    assert str(LateRoot.count) == "$rx_r.c"
    assert str(LateChild.doubled) == "$rx_r__k.d"
    assert LateChild.vars["count"] is LateRoot.base_vars["count"]

    root = LateRoot(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    root.count = 3
    assert root.get_delta() == {"r": {"c": 3}, "r.k": {"d": 6, "m": 3}}


def test_inherited_var_goes_by_its_owners_key(temp_minify_json, monkeypatch):
    """A var is keyed where it is declared, however it is reached.

    Args:
        temp_minify_json: Temporary ``minify.json`` location.
        monkeypatch: The pytest monkeypatch fixture.
    """

    class KeyOwner(BaseState):
        count: int = 0

    class KeyHeir(KeyOwner):
        pass

    set_minify_modes(monkeypatch, vars=True)
    install_config(vars={get_state_full_path(KeyOwner): {"count": "c"}})

    assert str(KeyHeir.count) == str(KeyOwner.count)
    assert str(KeyOwner.count).endswith(".c")
    assert "c" not in KeyHeir._var_names_by_key


@pytest.mark.asyncio
async def test_update_vars_internal_resolves_wire_keys(temp_minify_json, monkeypatch):
    """Client storage values sent under minified keys land on their vars.

    Args:
        temp_minify_json: Temporary ``minify.json`` location.
        monkeypatch: The pytest monkeypatch fixture.
    """
    from reflex.state import UpdateVarsInternalState

    set_minify_modes(monkeypatch, states=True, vars=True)
    path = f"{__name__}.State.StorageKeyState"
    install_config(
        states={path: StateEntry(id="s", parent="reflex.state.State")},
        vars={path: {"token": "t", "plain": "p"}},
        include_state_root=True,
    )

    class StorageKeyState(State):
        token: str = rx.Cookie("")
        plain: str = ""

    storage = StorageKeyState(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]

    class _Caller:
        async def get_state(self, state_cls: type[BaseState]) -> BaseState:
            assert state_cls is StorageKeyState
            return storage

    await UpdateVarsInternalState.update_vars_internal.fn(
        _Caller(), {"a.s.t": "tok", "a.s.p": "not storage", "a.s.gone": "x"}
    )
    assert storage.token == "tok"
    # Only client storage vars are writable this way.
    assert storage.plain == ""


def test_minified_state_reads_its_context_into_a_prefixed_local(
    temp_minify_json, monkeypatch
):
    """A short minified name must not become a bare local JS variable.

    Components read a state's context into a local named after the state, so
    ``const a = ...`` would clash with any ``a`` a user hook declares or reads.

    Args:
        temp_minify_json: Temporary ``minify.json`` location.
        monkeypatch: The pytest monkeypatch fixture.
    """
    set_minify_modes(monkeypatch, states=True)
    path = f"{__name__}.State.LocalNameState"
    install_config(states={path: "b"}, include_state_root=True)

    class LocalNameState(State):
        count: int = 0

        @rx.var
        def doubled(self) -> int:
            return self.count * 2

    for var, key in (
        (LocalNameState.base_vars["count"], "count"),
        (LocalNameState.doubled, "doubled"),
    ):
        assert str(var) == f"$rx_a__b.{key}{FIELD_MARKER}"
        var_data = var._get_all_var_data()
        assert var_data is not None
        assert var_data.hooks == (
            f'const $rx_a__b = useStateContext("a.b", ["{key}{FIELD_MARKER}"])',
        )

    # A component reading both declares the prefixed local once.
    hooks = rx.text(LocalNameState.count, LocalNameState.doubled)._get_all_hooks()
    fields = f'["count{FIELD_MARKER}", "doubled{FIELD_MARKER}"]'
    assert _render_hooks(hooks) == f'const $rx_a__b = useStateContext("a.b", {fields})'


def test_unminified_state_keeps_its_context_local(temp_minify_json):
    """Built-in names cannot clash, so they are left as they are.

    Args:
        temp_minify_json: Temporary ``minify.json`` location.
    """

    class PlainLocalState(State):
        count: int = 0

    local = format.format_state_name(PlainLocalState.get_full_name())
    assert str(PlainLocalState.count) == f"{local}.count{FIELD_MARKER}"


def test_state_count_keys_on_names_minification_cannot_share(
    temp_minify_json, monkeypatch
):
    """Stateful page detection counts states by a name no resolver shortens.

    Minified full names like ``a.b`` repeat across states that never meet in one
    tree, so a new state keyed by one would not grow the count.

    Args:
        temp_minify_json: Temporary ``minify.json`` location.
        monkeypatch: The pytest monkeypatch fixture.
    """
    set_minify_modes(monkeypatch, states=True)
    path = f"{__name__}.State.CountedState"
    install_config(states={path: "b"}, include_state_root=True)

    class CountedState(State):
        pass

    assert CountedState.get_full_name() == "a.b"
    assert CountedState._get_default_full_name() in all_base_state_classes
    assert "a.b" not in all_base_state_classes


def test_reload_retires_component_states_of_the_reloaded_module(
    temp_minify_json, monkeypatch
):
    """Re-running a reloaded module's ``create()`` calls builds fresh states.

    Their states live in ``reflex.istate.dynamic``, not the module, so the
    reload has to recognize them by the component class they come from, or
    the re-run collides with them: a keyed one by its key, an unkeyed one by
    its restarted counter.

    Args:
        temp_minify_json: Temporary ``minify.json`` location.
        monkeypatch: The pytest monkeypatch fixture.
    """
    from reflex.state import reload_state_module

    # A reload rebuilds the dependency tracking of the states it prunes.
    monkeypatch.setattr(State, "_var_dependencies", dict(State._var_dependencies))
    monkeypatch.setattr(
        State, "_potentially_dirty_states", set(State._potentially_dirty_states)
    )
    module = "reloaded_component_module"

    def get_component(cls: Any) -> rx.Component:
        return rx.text(cls.value)

    def define_and_create() -> tuple[type[State], type[State]]:
        counter = type(
            "ReloadCounter",
            (rx.ComponentState,),
            {
                "__module__": module,
                "__annotations__": {"value": int},
                "value": 0,
                "get_component": classmethod(get_component),
            },
        )
        keyed = counter.create(_state_key="cart").State
        unkeyed = counter.create().State
        assert keyed is not None
        assert unkeyed is not None
        return keyed, unkeyed

    old_keyed, old_unkeyed = define_and_create()
    try:
        reload_state_module(module=module)
        assert old_keyed not in State.get_substates()
        assert old_unkeyed not in State.get_substates()

        new_keyed, new_unkeyed = define_and_create()
        assert new_keyed.get_name() == old_keyed.get_name()
        assert new_unkeyed.get_name() == old_unkeyed.get_name()
        assert getattr(reflex.istate.dynamic, new_keyed.__name__) is new_keyed
    finally:
        # Frees the generated classes' names in reflex.istate.dynamic.
        reload_state_module(module=module)
    assert not hasattr(reflex.istate.dynamic, old_keyed.__name__)


def test_reload_attributes_a_state_to_its_own_module(temp_minify_json, monkeypatch):
    """A state is not claimed by the module of a locally defined parent.

    Args:
        temp_minify_json: Temporary ``minify.json`` location.
        monkeypatch: The pytest monkeypatch fixture.
    """

    def make_local_parent() -> type[State]:
        class LocalReloadParent(State):
            pass

        return LocalReloadParent

    parent = make_local_parent()
    child = type("ModuleReloadChild", (parent,), {"__module__": "reload_module_b"})
    assert parent._get_source_module() == __name__
    assert child._get_source_module() == "reload_module_b"


def test_dispatch_value_names_the_state_as_the_store_does(
    temp_minify_json, monkeypatch
):
    """A value dispatched ahead of the backend goes to the state's minified name.

    Args:
        temp_minify_json: Temporary ``minify.json`` location.
        monkeypatch: The pytest monkeypatch fixture.
    """
    set_minify_modes(monkeypatch, states=True)
    install_config(
        states={f"{__name__}.State.DispatchState": "b"}, include_state_root=True
    )

    class DispatchState(State):
        count: rx.Field[int] = rx.field(0)

    assert str(DispatchState.count) == f"$rx_a__b.count{FIELD_MARKER}"
    spec = DispatchState.count.dispatch_value(5)
    assert {str(key): str(value) for key, value in spec.args} == {
        "state": '"a.b"',
        "delta": str(LiteralVar.create({f"count{FIELD_MARKER}": 5})),
    }


def test_dispatch_value_names_the_var_as_the_store_does(temp_minify_json, monkeypatch):
    """A value dispatched ahead of the backend goes to the var's minified names.

    Args:
        temp_minify_json: Temporary ``minify.json`` location.
        monkeypatch: The pytest monkeypatch fixture.
    """

    class DispatchRoot(BaseState):
        count: rx.Field[int] = rx.field(0)

    path = get_state_full_path(DispatchRoot)
    set_minify_modes(monkeypatch, states=True, vars=True)
    install_config(
        states={path: StateEntry(id="q", parent=None)},
        vars={path: {"count": "c"}},
    )

    spec = DispatchRoot.count.dispatch_value(5)
    assert {str(key): str(value) for key, value in spec.args} == {
        "state": '"q"',
        "delta": str(LiteralVar.create({"c": 5})),
    }


def test_setstate_drops_inherited_fields():
    """The value of an inherited field lives on the parent state, not on the substate."""

    class InheritedFieldParent(BaseState):
        shared: int = 1

    class InheritedFieldChild(InheritedFieldParent):
        own: int = 2

    child = InheritedFieldChild(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    child.__setstate__({
        "shared": 5,
        "own": 3,
        "parent_state": None,
        "dirty_vars": set(),
        "_backend_vars": {},
    })

    assert child.__dict__ == {"own": 3}


@pytest.mark.parametrize("mode", ["off", "warn", "raise"])
def test_serialize_applies_the_perf_mode_set_at_call_time(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, mode: str
):
    """The state size limit follows REFLEX_PERF_MODE as it is when a state is serialized.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        caplog: Pytest log capture fixture.
        mode: The performance mode to serialize with.
    """
    import reflex_base.state.node as state_module

    class SizeLimitParent(BaseState):
        payload: str = ""

    class SizeLimitChild(SizeLimitParent):
        pass

    parent = SizeLimitParent(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    parent.payload = "x" * 4096
    assert parent.substates
    monkeypatch.setattr(state_module, "TOO_LARGE_SERIALIZED_STATE", 1024)
    monkeypatch.setattr(state_module, "_WARNED_ABOUT_STATE_SIZE", set())
    monkeypatch.setenv("REFLEX_PERF_MODE", mode)

    with caplog.at_level(logging.WARNING):
        if mode == "raise":
            with pytest.raises(StateTooLargeError):
                parent._serialize()
        else:
            # The second call is silent: each state is only warned about once.
            assert parent._serialize() == parent._serialize()

    warnings = [r for r in caplog.records if "serializes to" in r.getMessage()]
    assert len(warnings) == (1 if mode == "warn" else 0)


def test_cached_computed_var_timestamp_is_only_stored_with_an_interval():
    """Only a computed var with an interval reads its timestamp, so only it is pickled with one."""

    class TimestampState(BaseState):
        count: int = 1

        @computed_var(cache=True)
        def plain(self) -> int:
            return self.count

        @computed_var(cache=True, interval=datetime.timedelta(hours=1))
        def timed(self) -> int:
            return self.count

        @computed_var(cache=True)
        async def plain_async(self) -> int:
            return self.count

        @computed_var(cache=True, interval=datetime.timedelta(hours=1))
        async def timed_async(self) -> int:
            return self.count

    state = TimestampState(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    assert (state.plain, state.timed) == (1, 1)
    assert (
        asyncio.run(cast(Any, state.plain_async)),
        asyncio.run(cast(Any, state.timed_async)),
    ) == (1, 1)

    computed_vars = TimestampState.computed_vars
    for name in ("plain", "timed", "plain_async", "timed_async"):
        assert computed_vars[name]._cache_attr in state.__dict__
    assert computed_vars["timed"]._last_updated_attr in state.__dict__
    assert computed_vars["timed_async"]._last_updated_attr in state.__dict__
    assert computed_vars["plain"]._last_updated_attr not in state.__dict__
    assert computed_vars["plain_async"]._last_updated_attr not in state.__dict__

    # The cache and the interval timestamp survive a trip through redis.
    restored = BaseState._deserialize(state._serialize())
    assert restored.__dict__ == state.__dict__


def test_private_attribute_is_assignable(clean_registration_context):
    """A name-mangled private attribute is a plain attribute, not a backend var.

    Assigning it from a handler neither raises nor marks the state dirty.

    Args:
        clean_registration_context: An isolated state registry.
    """

    class PrivateState(BaseState):
        __counter: int = 0  # pyright: ignore[reportGeneralTypeIssues]
        __declared: rx.Field[int] = rx.field(0)  # pyright: ignore[reportGeneralTypeIssues]

        def bump(self):
            self.__counter += 1
            self.__declared += 1

    counter, declared = "_PrivateState__counter", "_PrivateState__declared"
    assert counter not in PrivateState.get_fields()
    assert PrivateState.get_fields()[declared]._backend
    state = PrivateState()  # pyright: ignore[reportCallIssue]
    state.bump()
    assert getattr(state, counter) == 1
    assert getattr(state, declared) == 1
    assert state.dirty_vars == {declared}


def test_private_attribute_of_underscored_class_and_mixin_is_assignable(
    clean_registration_context,
):
    """Private names mangled with another prefix than the state's own are assignable.

    Python strips the leading underscores of the class name when mangling, and
    a mixin method mangles with the mixin's name.

    Args:
        clean_registration_context: An isolated state registry.
    """

    class PrivateMixin(BaseState, mixin=True):
        def bump_mixin(self):
            self.__from_mixin = 1

    class _PrivateState(PrivateMixin, BaseState):
        def bump(self):
            self.__own = 2

    state = _PrivateState()  # pyright: ignore[reportCallIssue]
    state.bump()
    state.bump_mixin()
    assert vars(state)["_PrivateState__own"] == 2
    assert vars(state)["_PrivateMixin__from_mixin"] == 1
    assert not state.dirty_vars


def test_undeclared_double_underscore_name_is_rejected(clean_registration_context):
    """Only dunders and names a class of the state mangles are plain attributes.

    A name like ``_x__y`` has the form of ``__y`` mangled by a class ``x``, but
    no class of the state has that name, so it is an undeclared var.

    Args:
        clean_registration_context: An isolated state registry.
    """

    class GuardMixin(BaseState, mixin=True):
        def bump_mixin(self):
            self.__from_mixin = 1

    def make_state() -> type[BaseState]:
        class GuardState(GuardMixin, BaseState):
            def bump(self):
                self.__scratch = 1
                self.__marker__ = 2

        return GuardState

    # A second local class with the same name is renamed, but its methods
    # mangle with the name it was defined with.
    make_state()
    state_cls = make_state()
    assert state_cls.__name__ != "GuardState"
    state = state_cls()  # pyright: ignore[reportCallIssue]
    state.bump()  # pyright: ignore[reportAttributeAccessIssue]
    state.bump_mixin()  # pyright: ignore[reportAttributeAccessIssue]
    assert vars(state)["_GuardState__scratch"] == 1
    assert vars(state)["_GuardMixin__from_mixin"] == 1
    assert vars(state)["__marker__"] == 2
    state._BaseState__private = 3  # pyright: ignore[reportAttributeAccessIssue]
    for name in ("_x__y", "_sneaky__name", "_GuardStat__y", "_GuardState_y__z"):
        with pytest.raises(SetUndefinedStateVarError):
            setattr(state, name, 1)
    assert not state.dirty_vars


_NO_DEFAULT = object()


@pytest.mark.parametrize(
    ("name", "annotation", "default"),
    [
        ("items", "list[MissingItem]", []),
        ("items", "dict[str, MissingItem]", {}),
        ("items", "MissingItem | None", None),
        ("items", "list[MissingItem]", _NO_DEFAULT),
        ("items", "dict[str, MissingItem]", _NO_DEFAULT),
        ("items", "MissingItem | None", _NO_DEFAULT),
        ("items", "MissingItem", _NO_DEFAULT),
        ("items", "MissingItem", None),
        ("items", list[ForwardRef("MissingItem")], []),
        ("_items", "list[MissingItem]", []),
    ],
    ids=[
        "list",
        "dict",
        "optional",
        "list-no-default",
        "dict-no-default",
        "optional-no-default",
        "bare-no-default",
        "bare-none-default",
        "nested-forward-ref",
        "backend",
    ],
)
def test_var_annotation_with_undefined_name_raises_name_error(
    name: str, annotation: Any, default: Any
) -> None:
    """An annotation naming an undefined symbol raises a NameError naming it.

    With postponed annotations the unresolved annotation used to reach var
    typing as a ForwardRef and fail with an unrelated TypeError or
    AttributeError, whether or not the var has a default. On Python 3.14 an
    annotation is evaluated lazily, and an undefined name inside a generic
    stays a nested ForwardRef.

    Args:
        name: The name of the var.
        annotation: The annotation, which names a symbol that does not exist.
        default: The default value of the var, or _NO_DEFAULT for none.
    """
    namespace: dict[str, Any] = {
        "__module__": __name__,
        "__annotations__": {name: annotation},
    }
    if default is not _NO_DEFAULT:
        namespace[name] = default

    with pytest.raises(NameError, match="MissingItem"):
        type("UndefinedNameState", (BaseState,), namespace)


@pytest.mark.parametrize(
    ("name", "annotation", "value"),
    [
        ("cache", "ClassVar[MissingItem]", _NO_DEFAULT),
        ("__client", "MissingItem | None", None),
        ("total", "MissingItem", property(lambda self: 0)),
    ],
    ids=["classvar", "private", "descriptor"],
)
def test_non_var_annotation_with_undefined_name_is_allowed(
    name: str, annotation: str, value: Any
) -> None:
    """An annotation that declares no var is not resolved, so its symbol may be undefined.

    A symbol imported only under TYPE_CHECKING is undefined at runtime.

    Args:
        name: The name of the attribute.
        annotation: The annotation, which names a symbol that does not exist.
        value: The value of the attribute, or _NO_DEFAULT for none.
    """
    namespace: dict[str, Any] = {
        "__module__": __name__,
        "__annotations__": {name: annotation},
    }
    if value is not _NO_DEFAULT:
        namespace[name] = value

    state = type("UndefinedNonVarState", (BaseState,), namespace)

    assert name not in state.get_fields()


async def test_hydration_replay_preserves_shared_cleanup_marks(
    monkeypatch: pytest.MonkeyPatch, clean_registration_context: RegistrationContext
):
    """A single shared cleanup records snapshot and correction writes for fanout.

    Args:
        monkeypatch: Restore root metadata changed by defining a shared state.
        clean_registration_context: Isolate the temporary shared state class.
    """
    links = State.get_fields()["_reflex_internal_links"]
    monkeypatch.setattr(links, "default", links.default)
    monkeypatch.setattr(links, "default_factory", links.default_factory)
    monkeypatch.setattr(
        State, "_always_dirty_substates", State._always_dirty_substates.copy()
    )
    clean_calls = 0

    class StorageState(rx.SharedState):
        value: str = rx.LocalStorage("")
        snapshot_write: str = "initial"

        @_override_base_method
        def get_delta(self):
            """Normalize a backend storage value before returning its delta.

            Returns:
                The base delta.
            """
            if "value" in self.dirty_vars and self.value == "stale":
                self.value = "fresh"
            return super().get_delta()

        @_override_base_method
        def _clean(self):
            """Count the cleanup calls that capture shared fanout marks."""
            nonlocal clean_calls
            clean_calls += 1
            super()._clean()

    root = State.get_root_state()(_reflex_internal_init=True)
    storage = await root.get_state(StorageState)
    storage.snapshot_write = "snapshot"
    storage.value = "stale"
    storage._previous_dirty_vars = set()
    await _get_client_storage_delta(root, [(storage, "value")])
    assert clean_calls == 1
    assert storage.value == "fresh"
    assert storage._previous_dirty_vars >= {"snapshot_write", "value"}
    assert not storage.dirty_vars


def test_rx_event_handler_bound_at_class_creation() -> None:
    """A decorated method is an EventHandler bound to its class when the body runs."""

    class BoundState(BaseState):
        @rx.event
        def handle(self, value: int):
            pass

    handler = BoundState.__dict__["handle"]
    assert isinstance(handler, EventHandler)
    assert handler.state is BoundState
    assert handler._type_hints == {"value": int}
    assert BoundState.event_handlers["handle"] is handler
    registered = RegistrationContext.get().event_handlers[
        f"{BoundState.get_full_name()}.handle"
    ]
    assert registered.handler is handler
    assert registered.states == (BoundState,)


def test_mixin_decorated_handler_copied_per_state() -> None:
    """A mixin's decorated handler is bound to the mixin; each state gets its own copy."""

    class CopyMixin(BaseState, mixin=True):
        @rx.event(background=True, stop_propagation=True)
        async def work(self):
            pass

    class UsesCopyMixinA(CopyMixin, State):
        pass

    class UsesCopyMixinB(CopyMixin, State):
        pass

    template = CopyMixin.__dict__["work"]
    assert isinstance(template, EventHandler)
    assert template.state is CopyMixin
    handler_a = UsesCopyMixinA.event_handlers["work"]
    handler_b = UsesCopyMixinB.event_handlers["work"]
    assert handler_a.state is UsesCopyMixinA
    assert handler_b.state is UsesCopyMixinB
    assert len({template.fn, handler_a.fn, handler_b.fn}) == 3
    for handler in (handler_a, handler_b):
        assert handler.is_background
        assert handler.event_actions == {"stopPropagation": True}


def test_aliased_handler_keeps_its_state() -> None:
    """Assigning another state's handler in a class body does not rebind it."""

    class OwnerState(BaseState):
        @rx.event
        def handle(self):
            pass

    class AliasState(BaseState):
        alias = OwnerState.handle

    owner_handler = OwnerState.__dict__["handle"]
    assert isinstance(owner_handler, EventHandler)
    assert owner_handler.state is OwnerState
    assert AliasState.__dict__["alias"] is owner_handler
    assert "alias" not in AliasState.event_handlers


def _logged(fn):
    """Wrap a method the way an auth decorator stacked above @rx.event does.

    Args:
        fn: The decorated method (an EventHandler when stacked above @rx.event).

    Returns:
        The wrapper, which calls ``fn`` with the instance like a plain method.
    """

    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        return fn(self, *args, **kwargs)

    return wrapper


def test_wrapper_above_rx_event_is_deprecated_and_still_runs() -> None:
    """A decorator above @rx.event warns and keeps working as the plain method it wraps."""
    from reflex_base.utils import console as base_console

    from reflex.utils import console

    with (
        patch.object(console, "deprecate", wraps=console.deprecate) as state_deprecate,
        patch.object(
            base_console, "deprecate", wraps=base_console.deprecate
        ) as event_deprecate,
    ):

        class WrappedState(BaseState):
            x: int = 0

            @_logged
            @rx.event
            def inc(self, by: int):
                self.x += by

            @_logged
            @rx.event(background=True)
            async def bg(self):
                pass

        assert (
            state_deprecate.call_args.kwargs["feature_name"]
            == "Decorators above @rx.event"
        )
        handler = WrappedState.inc
        assert isinstance(handler, EventHandler)
        assert handler.state is WrappedState
        assert format.format_event_handler(handler).endswith(".inc")
        assert WrappedState.event_handlers["inc"] is handler
        # The payload coercion still sees the method's annotations.
        assert handler._get_type_hints()["by"] is int
        assert handler.fn.__module__ == __name__
        assert WrappedState.bg.is_background  # pyright: ignore [reportAttributeAccessIssue]
        state = WrappedState()
        # The wrapper calls the inner handler with the instance, like on main.
        handler.fn(state, 2)
        assert state.x == 2
        assert (
            event_deprecate.call_args.kwargs["feature_name"]
            == "Calling an event handler with a state instance"
        )


def _deprecation_warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    """Collect the messages of the deprecation warnings that were logged.

    Args:
        caplog: The log capture fixture.

    Returns:
        The full message of every captured deprecation warning, with the
        run-dependent source location replaced by a fixed placeholder.
    """
    messages = []
    for record in caplog.records:
        if record.name != "reflex.deprecation":
            continue
        message = record.getMessage()
        if location := getattr(record, "location", None):
            message = message.removesuffix(f"({location})") + "(<location>)"
        messages.append(message)
    return messages


def _expected_wrapped_handler_warning(name: str) -> str:
    """Build the full warning expected for a method decorated above @rx.event.

    Args:
        name: The method name.

    Returns:
        The complete expected message, as normalized by
        ``_deprecation_warnings``.
    """
    return (
        "Decorators above @rx.event has been deprecated in version 0.11.0. "
        f"`{name}` is decorated above @rx.event; apply other decorators below it. "
        "It will be completely removed in 1.0. (<location>)"
    )


def test_wrapper_above_rx_event_warning_names_every_method(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Each method decorated above @rx.event is named, not just the first of the class."""
    class_body_values: list = []
    with caplog.at_level("WARNING", logger="reflex.deprecation"):

        class ManyWrappedState(BaseState):
            @_logged
            @rx.event
            def first_wrapped(self):
                pass

            class_body_values.append(first_wrapped)

            @_logged
            @rx.event
            def second_wrapped(self):
                pass

    assert _deprecation_warnings(caplog) == [
        _expected_wrapped_handler_warning("first_wrapped"),
        _expected_wrapped_handler_warning("second_wrapped"),
    ]

    # Repeating the setup of an already-warned method is deduplicated.
    caplog.clear()
    with caplog.at_level("WARNING", logger="reflex.deprecation"):
        ManyWrappedState._item_is_event_handler("first_wrapped", class_body_values[0])
    assert _deprecation_warnings(caplog) == []


def test_wrapper_above_rx_event_warns_once_per_method_for_dynamic_states(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Fresh classes built from one definition do not repeat the warning."""

    class WrappedCounter(rx.ComponentState):
        @_logged
        @rx.event
        def increment(self):
            pass

        @_logged
        @rx.event
        def decrement(self):
            pass

        @classmethod
        def get_component(cls, *children, **props):
            return rx.el.div(*children, **props)

    def make_local_state() -> type[BaseState]:
        class LocalWrappedState(BaseState):
            @_logged
            @rx.event
            def local_first(self):
                pass

            @_logged
            @rx.event
            def local_second(self):
                pass

        return LocalWrappedState

    with caplog.at_level("WARNING", logger="reflex.deprecation"):
        components = [WrappedCounter.create() for _ in range(10)]
        local_states = [make_local_state() for _ in range(3)]

    assert _deprecation_warnings(caplog) == [
        _expected_wrapped_handler_warning("increment"),
        _expected_wrapped_handler_warning("decrement"),
        _expected_wrapped_handler_warning("local_first"),
        _expected_wrapped_handler_warning("local_second"),
    ]
    # Every fresh class still gets its own handlers.
    for state in (*(component.State for component in components), *local_states):
        assert state is not None
        assert all(handler.state is state for handler in state.event_handlers.values())


def _partial_handler_impl(self, n: int = 0):
    """Back the functools.partial handed to rx.event.

    Args:
        self: The state instance.
        n: A bound argument.
    """


class _CallableHandler:
    """A callable instance handed to rx.event; it has no ``__qualname__``."""

    def __call__(self, state):
        """Handle the event.

        Args:
            state: The state instance.
        """


@pytest.mark.parametrize(
    "make_fn",
    [lambda: functools.partial(_partial_handler_impl, n=2), _CallableHandler],
    ids=["partial", "callable_instance"],
)
def test_wrapper_above_rx_event_of_callable_without_qualname_warns(
    make_fn: Callable[[], Any], caplog: pytest.LogCaptureFixture
) -> None:
    """A wrapper above rx.event(<callable without __qualname__>) still only warns.

    Args:
        make_fn: Builds the callable handed to rx.event.
        caplog: The log capture fixture.
    """
    fn = make_fn()
    assert not hasattr(fn, "__qualname__")
    with caplog.at_level("WARNING", logger="reflex.deprecation"):

        class NoQualnameState(BaseState):
            wrapped_no_qualname = _logged(rx.event(fn))

    assert _deprecation_warnings(caplog) == [
        _expected_wrapped_handler_warning("wrapped_no_qualname"),
    ]
    assert isinstance(NoQualnameState.wrapped_no_qualname, EventHandler)


def test_wrapper_above_rx_event_warning_names_every_alias(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """One wrapped handler assigned under two attribute names is named once per name."""
    class_body_values: list = []
    with caplog.at_level("WARNING", logger="reflex.deprecation"):

        class AliasedWrappedState(BaseState):
            @_logged
            @rx.event
            def aliased_original(self):
                pass

            aliased_copy = aliased_original
            class_body_values.append(aliased_original)

    assert _deprecation_warnings(caplog) == [
        _expected_wrapped_handler_warning("aliased_original"),
        _expected_wrapped_handler_warning("aliased_copy"),
    ]

    # Each name is deduplicated on its own: only the new one is reported.
    caplog.clear()
    with caplog.at_level("WARNING", logger="reflex.deprecation"):
        for name in ("aliased_original", "aliased_copy", "not_yet_warned"):
            AliasedWrappedState._item_is_event_handler(name, class_body_values[0])
    assert _deprecation_warnings(caplog) == [
        _expected_wrapped_handler_warning("not_yet_warned"),
    ]


def test_stacked_wrappers_above_rx_event_still_run() -> None:
    """Decorators stacked above @rx.event are found through the whole __wrapped__ chain."""
    from reflex.utils import console

    with patch.object(console, "deprecate", wraps=console.deprecate) as mock_deprecate:

        class StackedState(BaseState):
            x: int = 0

            @_logged
            @_logged
            @rx.event
            def inc(self, by: int):
                self.x += by

        assert (
            mock_deprecate.call_args.kwargs["feature_name"]
            == "Decorators above @rx.event"
        )
        handler = StackedState.inc
        assert isinstance(handler, EventHandler)
        assert format.format_event_handler(handler).endswith(".inc")
        state = StackedState()
        handler.fn(state, 3)
        assert state.x == 3


def test_decorated_handler_shadowing_builtin_raises() -> None:
    """A decorated handler that shadows a State method is rejected like a plain one."""
    with pytest.raises(NameError, match="shadows a builtin State method"):

        class ShadowState(BaseState):
            @rx.event
            def reset(self):
                pass


def test_rx_event_on_static_and_class_methods_is_deprecated_and_ignored() -> None:
    """@rx.event on a staticmethod or classmethod warns and leaves it as it is."""
    from reflex_base.utils import console

    with patch.object(console, "deprecate", wraps=console.deprecate) as mock_deprecate:

        class StaticState(BaseState):
            @rx.event  # pyright: ignore [reportCallIssue, reportArgumentType]
            @staticmethod
            def helper(value: int) -> int:
                return value * 2

    assert (
        mock_deprecate.call_args.kwargs["feature_name"]
        == "@rx.event on a staticmethod or classmethod"
    )
    assert isinstance(StaticState.__dict__["helper"], staticmethod)
    assert StaticState.helper(2) == 4  # pyright: ignore [reportCallIssue]


def test_static_and_class_methods_above_rx_event_are_deprecated_and_ignored() -> None:
    """A staticmethod or classmethod above @rx.event warns and stays a plain method."""
    from reflex.utils import console

    with patch.object(console, "deprecate", wraps=console.deprecate) as mock_deprecate:

        class StaticAboveState(BaseState):
            @staticmethod  # pyright: ignore [reportArgumentType]
            @rx.event  # pyright: ignore [reportCallIssue, reportArgumentType]
            def helper(value: int) -> int:
                return value * 2

            @classmethod  # pyright: ignore [reportArgumentType]
            @rx.event  # pyright: ignore [reportCallIssue, reportArgumentType]
            def cls_helper(cls, value: int) -> str:
                return f"{cls.__name__}:{value}"

        class StaticAboveMixin(BaseState, mixin=True):
            @staticmethod  # pyright: ignore [reportArgumentType]
            @rx.event  # pyright: ignore [reportCallIssue, reportArgumentType]
            def mixin_helper(value: int) -> int:
                return value * 2

        class UsesStaticAboveMixin(StaticAboveMixin, State):
            pass

    # One warning each: the staticmethod, the classmethod, the mixin's copy.
    assert [call.kwargs["feature_name"] for call in mock_deprecate.call_args_list] == [
        "@rx.event on a staticmethod or classmethod"
    ] * 3
    assert isinstance(StaticAboveState.__dict__["helper"], staticmethod)
    assert isinstance(StaticAboveState.__dict__["cls_helper"], classmethod)
    assert StaticAboveState.helper(3) == 6  # pyright: ignore [reportCallIssue]
    assert StaticAboveState().helper(3) == 6  # pyright: ignore [reportCallIssue]
    assert StaticAboveState.cls_helper(3) == "StaticAboveState:3"  # pyright: ignore [reportCallIssue]
    assert "helper" not in StaticAboveState.event_handlers
    assert "cls_helper" not in StaticAboveState.event_handlers
    assert UsesStaticAboveMixin.mixin_helper(4) == 8  # pyright: ignore [reportCallIssue]
    assert "mixin_helper" not in UsesStaticAboveMixin.event_handlers


def test_decorated_handler_on_state_derived_from_a_mixin_only() -> None:
    """A state whose base flips the mixin flag on (like ``rx.SharedState``) owns its handlers.

    The metaclass first marks a class declared on mixins alone as a mixin and
    the base's ``__init_subclass__`` flips it, so binding must not depend on
    that flag.
    """

    class FlippingMixin(BaseState, mixin=True):
        def __init_subclass__(cls, **kwargs):
            kwargs["mixin"] = False
            cls._mixin = False
            super().__init_subclass__(**kwargs)

    class FromFlippingMixin(FlippingMixin):
        @rx.event
        def handle(self):
            pass

    assert not FromFlippingMixin._mixin
    handler = FromFlippingMixin.__dict__["handle"]
    assert isinstance(handler, EventHandler)
    assert handler.state is FromFlippingMixin
    assert FromFlippingMixin.event_handlers["handle"] is handler


async def test_shared_storage_name_syncs_siblings(
    clean_registration_context: RegistrationContext,
):
    """A write to a var sharing a storage name sets the synced vars with that name.

    Args:
        clean_registration_context: An isolated state registry.
    """

    class SharedFirst(State):
        value: str = rx.LocalStorage("", name="shared", sync=True)

    class SharedSecond(State):
        value: str = rx.LocalStorage("", name="shared", sync=True)

    class SharedPlain(State):
        value: str = rx.LocalStorage("", name="shared")

    class OtherName(State):
        value: str = rx.LocalStorage("", name="other", sync=True)

    key = "value" + FIELD_MARKER
    root = State()
    first = await root.get_state(SharedFirst)
    first.value = "new"
    delta = await root._get_resolved_delta()
    root._clean()
    assert delta[SharedFirst.get_full_name()][key] == "new"
    assert delta[SharedSecond.get_full_name()][key] == "new"
    assert SharedPlain.get_full_name() not in delta
    assert OtherName.get_full_name() not in delta

    # An unsynced var's write raises the storage event too, so it syncs them.
    plain = await root.get_state(SharedPlain)
    plain.value = "plain"
    delta = await root._get_resolved_delta()
    root._clean()
    assert delta[SharedFirst.get_full_name()][key] == "plain"
    assert delta[SharedSecond.get_full_name()][key] == "plain"

    # An unchanged sibling is not sent again.
    first.value = "plain"
    assert await root._get_resolved_delta() == {
        SharedFirst.get_full_name(): {key: "plain"}
    }
    root._clean()

    # A name no other var shares sets nothing else.
    other = await root.get_state(OtherName)
    other.value = "alone"
    assert await root._get_resolved_delta() == {
        OtherName.get_full_name(): {key: "alone"}
    }


def test_shared_storage_groups_do_not_call_default_factories(
    clean_registration_context: RegistrationContext,
):
    """Grouping the storage vars at runtime calls no default_factory.

    The compile already rejected a factory that produces browser storage, so the
    first event of each backend worker does not call the factories again.

    Args:
        clean_registration_context: An isolated state registry.
    """
    calls = []

    def make_token() -> str:
        """Record the call and return a plain default.

        Returns:
            The default token.
        """
        calls.append(1)
        return "token"

    class FactoryState(State):
        token: rx.Field[str] = rx.field(default_factory=make_token)
        maybe_token: rx.Field[str | None] = rx.field(default_factory=make_token)

    class SharedFirst(State):
        value: str = rx.LocalStorage("", name="shared", sync=True)

    class SharedSecond(State):
        value: str = rx.LocalStorage("", name="shared")

    groups = _shared_storage_groups(State, clean_registration_context)

    assert calls == []
    assert groups == (((SharedFirst, "value", True), (SharedSecond, "value", False)),)


def test_shared_storage_groups_name_minified_vars(
    clean_registration_context: RegistrationContext, temp_minify_json, monkeypatch
):
    """Vars sharing a storage name are grouped by their names, not their wire keys.

    Args:
        clean_registration_context: An isolated state registry.
        temp_minify_json: Temporary ``minify.json`` location.
        monkeypatch: The pytest monkeypatch fixture.
    """
    set_minify_modes(monkeypatch, vars=True)
    first_path = f"{__name__}.State.MinifiedSharedFirst"
    second_path = f"{__name__}.State.MinifiedSharedSecond"
    install_config(vars={first_path: {"value": "v"}, second_path: {"value": "w"}})

    class MinifiedSharedFirst(State):
        value: str = rx.LocalStorage("", name="minified_shared", sync=True)

    class MinifiedSharedSecond(State):
        value: str = rx.LocalStorage("", name="minified_shared")

    assert format.format_var_key(MinifiedSharedFirst, "value") == "v"
    groups = _shared_storage_groups(State, RegistrationContext.get())
    assert groups == (
        ((MinifiedSharedFirst, "value", True), (MinifiedSharedSecond, "value", False)),
    )


@pytest.mark.parametrize("second_sync", [True, False])
async def test_shared_storage_name_keeps_event_writes(
    clean_registration_context: RegistrationContext,
    second_sync: bool,
):
    """Vars sharing a storage name that one event writes keep their own values.

    Args:
        clean_registration_context: An isolated state registry.
        second_sync: Whether the second var syncs.
    """

    class WrittenFirst(State):
        value: str = rx.LocalStorage("", name="shared", sync=True)

    class WrittenSecond(State):
        value: str = rx.LocalStorage("", name="shared", sync=second_sync)

    root = State()
    first = await root.get_state(WrittenFirst)
    second = await root.get_state(WrittenSecond)
    first.value = "one"
    second.value = "two"
    await root._get_resolved_delta()
    assert (first.value, second.value) == ("one", "two")


async def test_shared_storage_name_conflicting_writes_pick_by_name(
    clean_registration_context: RegistrationContext,
):
    """Conflicting writes to one storage name set the other synced vars in name order.

    Args:
        clean_registration_context: An isolated state registry.
    """

    class ZWriter(State):
        value: str = rx.LocalStorage("", name="shared", sync=True)

    class AWriter(State):
        value: str = rx.LocalStorage("", name="shared", sync=True)

    class MSibling(State):
        value: str = rx.LocalStorage("", name="shared", sync=True)

    root = State()
    (await root.get_state(ZWriter)).value = "z"
    (await root.get_state(AWriter)).value = "a"
    await root._get_resolved_delta()
    assert (await root.get_state(MSibling)).value == "a"


def test_dynamic_is_deprecated(caplog: pytest.LogCaptureFixture) -> None:
    """Applying @rx.dynamic logs a deprecation warning at the decorated definition."""
    frame = inspect.currentframe()
    assert frame is not None
    with caplog.at_level("WARNING", logger="reflex.deprecation"):
        decorator_line = frame.f_lineno + 2

        @rx.dynamic
        def dynamic_label(state: State) -> rx.Component:
            return rx.text(state.router.page.path)

    assert _deprecation_warnings(caplog) == [
        (
            "@rx.dynamic has been deprecated. "
            "It will be completely removed in 1.0. (<location>)"
        )
    ]
    (record,) = caplog.records
    assert record.location == (  # pyright: ignore[reportAttributeAccessIssue]
        f"{Path(__file__).relative_to(Path.cwd())}:{decorator_line}"
    )


def test_state_update_serializes_results_only_when_present():
    """Result records ride a state update and are left off when there are none."""
    assert json.loads(json_dumps(StateUpdate(delta={"s": {"x": 1}}))) == {
        "delta": {"s": {"x": 1}}
    }
    records = [{"id": "a:1", "value": 42}, {"id": "a:1", "done": True}]
    assert json.loads(json_dumps(StateUpdate(results=records))) == {"results": records}


def test_state_update_serializes_every_field():
    """The serializer names each field, so a field added to StateUpdate must be added there too."""
    fields: dict[str, Any] = {
        field.name: {field.name: 1} for field in dataclasses.fields(StateUpdate)
    }
    assert json.loads(json_dumps(StateUpdate(**fields))) == fields


def _dependency_tables(root: type[BaseState]) -> dict[str, Any]:
    """Collect the dependency tables of a state tree.

    Args:
        root: The root state.

    Returns:
        Each state's var dependencies and potentially dirty states, by name.
    """
    tables = {}
    pending = [root]
    while pending:
        state = pending.pop()
        tables[state.get_full_name()] = (
            {var: set(deps) for var, deps in state._var_dependencies.items()},
            set(state._potentially_dirty_states),
        )
        pending.extend(state.get_substates())
    return tables


@pytest.mark.parametrize("reader_first", [True, False])
@pytest.mark.parametrize("one_call", [True, False])
@pytest.mark.usefixtures("forked_registration_context")
def test_dynamic_route_arg_dependencies_ignore_substate_order(
    monkeypatch: pytest.MonkeyPatch, reader_first: bool, one_call: bool
):
    """A computed var reading a route arg through another substate depends on it.

    Args:
        monkeypatch: Pytest monkeypatch fixture.
        reader_first: Whether the reading substate is visited before the owner.
        one_call: Whether all route args are installed in one call.
    """

    class ArgRoot(BaseState):
        pass

    class ArgOwner(ArgRoot):
        def _route_item(self) -> str:
            return self.item_id  # pyright: ignore[reportAttributeAccessIssue]

    class ArgReader(ArgRoot):
        @rx.var
        async def item(self) -> str:
            return (await self.get_state(ArgOwner))._route_item()

        @rx.var
        def both(self) -> str:
            return self.item_id + self.page_id  # pyright: ignore[reportAttributeAccessIssue]

    class ArgReaderChild(ArgReader):
        @rx.var
        def nested(self) -> str:
            return self.both + self.page_id  # pyright: ignore[reportAttributeAccessIssue]

    order = [ArgReader, ArgOwner] if reader_first else [ArgOwner, ArgReader]
    get_substates = ArgRoot.get_substates.__func__  # pyright: ignore[reportFunctionMemberAccess]
    monkeypatch.setattr(
        ArgRoot,
        "get_substates",
        classmethod(lambda cls: order if cls is ArgRoot else get_substates(cls)),
    )

    args = {
        "page_id": constants.RouteArgType.SINGLE,
        "item_id": constants.RouteArgType.SINGLE,
    }
    if one_call:
        ArgRoot.setup_dynamic_args(args)
    else:
        for name, arg_type in args.items():
            ArgRoot.setup_dynamic_args({name: arg_type})

    reader, child = ArgReader, ArgReaderChild
    assert ArgRoot._var_dependencies["item_id"] == {(reader, "item"), (reader, "both")}
    assert ArgRoot._var_dependencies["page_id"] == {(reader, "both"), (child, "nested")}

    installed = _dependency_tables(ArgRoot)
    for state in (ArgRoot, ArgOwner, ArgReader, ArgReaderChild):
        state._var_dependencies = {}
        state._potentially_dirty_states = set()
    for state in (ArgRoot, ArgOwner, ArgReader, ArgReaderChild):
        state._init_var_dependency_dicts()
    assert installed == _dependency_tables(ArgRoot)


@pytest.mark.usefixtures("forked_registration_context")
def test_dynamic_route_arg_replacing_a_property_reanalyzes_its_readers():
    """A cached var reading a property the route arg replaces depends on the arg."""

    class ShadowRoot(BaseState):
        fallback: str = ""

        @property
        def slug(self) -> str:
            return self.fallback

        @rx.var
        def shown(self) -> str:
            return self.slug

    assert ShadowRoot._var_dependencies["fallback"] == {(ShadowRoot, "shown")}

    ShadowRoot.setup_dynamic_args({"slug": constants.RouteArgType.SINGLE})

    assert ShadowRoot._var_dependencies["slug"] == {(ShadowRoot, "shown")}


class _OwnerRoutedValue:
    """A data descriptor whose dependents are tracked on the state defining it."""

    def __get__(self, instance: object, owner: type) -> str:
        """Read the value.

        Args:
            instance: The state instance.
            owner: The state class.

        Returns:
            A fixed value.
        """
        return "token"

    def __set__(self, instance: object, value: str):
        """Discard the value.

        Args:
            instance: The state instance.
            value: The value to discard.
        """


@pytest.mark.usefixtures("forked_registration_context")
def test_dynamic_route_arg_calls_an_overridden_dependency_hook_without_arguments(
    monkeypatch: pytest.MonkeyPatch,
):
    """A state replacing ``_init_var_dependency_dicts`` keeps its routing.

    reflex-enterprise replaces the hook with an argument-free classmethod that
    calls the original and then moves the dependencies of a custom descriptor
    to the state defining it. Adding a route arg must call that override
    as it is, and only analyze the other states incrementally.

    Args:
        monkeypatch: Pytest monkeypatch fixture.
    """
    hooked = []

    def routed_init(
        cls: type[BaseState], *, original: Callable[[type[BaseState]], None]
    ):
        hooked.append(cls.__name__)
        original(cls)
        for state in (cls, *cls.get_substates()):
            dependencies = state._var_dependencies.pop("_token", None)
            if dependencies and state is not HookOwner:
                HookOwner._var_dependencies.setdefault("_token", set()).update(
                    dependencies
                )

    class HookRoot(BaseState):
        pass

    class HookOwner(HookRoot):
        _token = _OwnerRoutedValue()

    HookOwner._init_var_dependency_dicts = classmethod(  # pyright: ignore[reportAttributeAccessIssue]
        functools.partial(
            routed_init,
            original=BaseState._init_var_dependency_dicts.__func__,  # pyright: ignore[reportFunctionMemberAccess]
        )
    )

    class HookReader(HookOwner):
        @rx.var
        def label(self) -> str:
            return self._token + self.item_id  # pyright: ignore[reportAttributeAccessIssue]

    class PlainReader(HookRoot):
        value: str = ""

        @rx.var
        def unrelated(self) -> str:
            return self.value

        @rx.var
        def item(self) -> str:
            return self.item_id  # pyright: ignore[reportAttributeAccessIssue]

    reader, plain = HookReader, PlainReader
    assert hooked == ["HookReader"]
    assert HookOwner._var_dependencies == {"_token": {(reader, "label")}}
    assert HookReader._var_dependencies == {}

    hooked.clear()
    analyzed = []
    dep_analysis = ComputedVar._dep_analysis

    def record_dep_analysis(self: ComputedVar, objclass: type[BaseState]):
        analyzed.append((objclass.__name__, self._name))
        return dep_analysis(self, objclass=objclass)

    monkeypatch.setattr(ComputedVar, "_dep_analysis", record_dep_analysis)

    HookRoot.setup_dynamic_args({"item_id": constants.RouteArgType.SINGLE})

    assert sorted(hooked) == ["HookOwner", "HookReader"]
    assert sorted(analyzed) == [
        ("HookReader", "label"),
        ("HookRoot", "item_id"),
        ("PlainReader", "item"),
    ]
    root = HookRoot
    assert _dependency_tables(HookRoot) == {
        root.get_full_name(): (
            {
                "rx_router_page": {(root, "item_id")},
                "item_id": {(reader, "label"), (plain, "item")},
            },
            {root, reader, plain},
        ),
        HookOwner.get_full_name(): ({"_token": {(reader, "label")}}, set()),
        reader.get_full_name(): ({}, {reader}),
        plain.get_full_name(): (
            {"value": {(plain, "unrelated")}},
            {plain},
        ),
    }


@pytest.mark.usefixtures("forked_registration_context")
def test_dynamic_route_arg_calls_a_dependency_hook_replaced_on_base_state(
    monkeypatch: pytest.MonkeyPatch,
):
    """A hook replaced on ``BaseState`` itself is called for every state.

    Args:
        monkeypatch: Pytest monkeypatch fixture.
    """

    class BaseHookRoot(BaseState):
        pass

    class BaseHookChild(BaseHookRoot):
        @rx.var
        def item(self) -> str:
            return self.item_id  # pyright: ignore[reportAttributeAccessIssue]

    hooked = []

    def recording_init(
        cls: type[BaseState], *, original: Callable[[type[BaseState]], None]
    ):
        hooked.append(cls.__name__)
        original(cls)

    monkeypatch.setattr(
        BaseState,
        "_init_var_dependency_dicts",
        classmethod(
            functools.partial(
                recording_init,
                original=BaseState._init_var_dependency_dicts.__func__,  # pyright: ignore[reportFunctionMemberAccess]
            )
        ),
    )

    BaseHookRoot.setup_dynamic_args({"item_id": constants.RouteArgType.SINGLE})

    assert sorted(hooked) == ["BaseHookChild", "BaseHookRoot"]
    assert BaseHookRoot._var_dependencies == {
        "rx_router_page": {(BaseHookRoot, "item_id")},
        "item_id": {(BaseHookChild, "item")},
    }


@pytest.mark.parametrize("auto_deps", [True, False])
@pytest.mark.usefixtures("forked_registration_context")
def test_dynamic_route_arg_static_dep_is_tracked_on_the_arg_owner(auto_deps: bool):
    """A route arg added later must invalidate readers with an explicit dependency.

    Args:
        auto_deps: Whether to also infer dependencies from the getter.
    """

    class StaticRoot(BaseState):
        pass

    class StaticReader(StaticRoot):
        @rx.var(deps=["item_id"], auto_deps=auto_deps)
        def label(self) -> str:
            return "item"

    StaticRoot.setup_dynamic_args({"item_id": constants.RouteArgType.SINGLE})

    assert StaticRoot._var_dependencies["item_id"] == {(StaticReader, "label")}


@pytest.mark.usefixtures("forked_registration_context")
def test_inferred_dependencies_do_not_become_rebindable():
    """Repeated analysis must keep inferred fields separate from declared deps."""

    class Reader(BaseState):
        value: str = ""

        @rx.var(deps=["item_id"])
        def label(self) -> str:
            return self.value

    label = Reader.computed_vars["label"]
    deps, rebindable = label._dep_analysis(objclass=Reader)

    assert deps == {Reader.get_full_name(): {"item_id", "value"}}
    assert rebindable == frozenset({"item_id"})
    assert label._static_deps == {None: {"item_id"}}


async def test_storage_reset_invalidates_cached_dependent(clean_registration_context):
    """A new hydration refreshes cached results even with the same storage value.

    Args:
        clean_registration_context: Isolated state registry.
    """
    external = ["first"]

    class CachedStorageState(State):
        theme: str = rx.LocalStorage("light")

        @rx.var(cache=True)
        def display(self) -> str:
            return self.theme + external[0]

    root = State()
    child = await root.get_state(CachedStorageState)
    assert child.display == "lightfirst"
    external[0] = "next"
    root._reset_client_storage()
    assert await root._get_resolved_delta() == {
        CachedStorageState.get_full_name(): {"display" + FIELD_MARKER: "lightnext"}
    }
    assert child.display == "lightnext"
