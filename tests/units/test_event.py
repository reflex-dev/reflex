import inspect
import json
import logging
import shutil
import subprocess
from collections import UserList
from collections.abc import Callable, Mapping, Sequence
from typing import Any, TypeVar, cast
from unittest.mock import patch

import pytest
from reflex_base.constants import LogLevel
from reflex_base.constants.compiler import Hooks, Imports
from reflex_base.event import (
    BACKGROUND_TASK_MARKER,
    EVENT_ACTIONS_MARKER,
    Event,
    EventChain,
    EventChainVar,
    EventHandler,
    EventSpec,
    LambdaEventCallback,
    _check_event_args_subclass_of_callback,
    _is_bound_event_handler,
    call_event_handler,
    event,
    event_sequence,
    fix_events,
    on_submit_event,
    on_submit_string_event,
)
from reflex_base.registry import RegistrationContext
from reflex_base.utils import console, format, log
from reflex_base.utils.exceptions import (
    BackendVarFormatError,
    EventHandlerArgTypeMismatchError,
    EventHandlerValueError,
)
from reflex_base.utils.form import FormData
from reflex_base.vars.base import Field, LiteralVar, Var, field
from rich.console import Console
from typing_extensions import TypeAliasType

import reflex as rx
from reflex.state import BaseState
from tests.units.field_errors import backend_var_error


def make_var(value) -> Var:
    """Make a variable.

    Args:
        value: The value of the var.

    Returns:
        The var.
    """
    return Var(_js_expr=value)


def make_timeout_logger() -> EventChainVar:
    return rx.vars.FunctionStringVar.create(
        "(...args) => { setTimeout(() => console.log('Timeout reached!', args), 1000); }"
    ).to(EventChain)


def test_create_event():
    """Test creating an event."""
    event = Event(name="state.do_thing", payload={"arg": "value"})
    assert event.name == "state.do_thing"
    assert event.payload == {"arg": "value"}


def test_call_event_handler():
    """Test that calling an event handler creates an event spec."""

    def test_fn():
        pass

    test_fn.__qualname__ = "test_fn"

    def fn_with_args(arg1, arg2):
        pass

    fn_with_args.__qualname__ = "fn_with_args"

    handler = EventHandler(fn=test_fn)
    event_spec = handler()

    assert event_spec.handler == handler
    assert event_spec.args == ()
    assert format.format_event(event_spec) == 'ReflexEvent("test_fn", {})'

    handler = EventHandler(fn=fn_with_args)
    event_spec = handler(make_var("first"), make_var("second"))

    # Test passing vars as args.
    assert event_spec.handler == handler
    assert event_spec.args[0][0].equals(Var(_js_expr="arg1"))
    assert event_spec.args[0][1].equals(Var(_js_expr="first"))
    assert event_spec.args[1][0].equals(Var(_js_expr="arg2"))
    assert event_spec.args[1][1].equals(Var(_js_expr="second"))
    assert (
        format.format_event(event_spec)
        == 'ReflexEvent("fn_with_args", {arg1:first,arg2:second})'
    )

    # Passing args as strings should format differently.
    event_spec = handler("first", "second")
    assert (
        format.format_event(event_spec)
        == 'ReflexEvent("fn_with_args", {arg1:"first",arg2:"second"})'
    )

    first, second = 123, "456"
    handler = EventHandler(fn=fn_with_args)
    event_spec = handler(first, second)
    assert (
        format.format_event(event_spec)
        == 'ReflexEvent("fn_with_args", {arg1:123,arg2:"456"})'
    )

    assert event_spec.handler == handler
    assert event_spec.args[0][0].equals(Var(_js_expr="arg1"))
    assert event_spec.args[0][1].equals(LiteralVar.create(first))
    assert event_spec.args[1][0].equals(Var(_js_expr="arg2"))
    assert event_spec.args[1][1].equals(LiteralVar.create(second))

    handler = EventHandler(fn=fn_with_args)
    with pytest.raises(TypeError):
        # Optional packages can register serializers for Python functions.
        handler(object())


def test_format_event_client_handler_name():
    """client_handler_name must land in the fourth ReflexEvent slot, after event_actions."""

    def handle_upload(files):
        pass

    handle_upload.__qualname__ = "handle_upload"

    handler = EventHandler(fn=handle_upload)
    event_spec = EventSpec(
        handler=handler,
        client_handler_name="uploadFiles",
        args=((Var(_js_expr="files"), Var(_js_expr="filesById")),),
    )
    assert (
        format.format_event(event_spec)
        == 'ReflexEvent("handle_upload", {files:filesById}, {}, "uploadFiles")'
    )

    event_spec = EventSpec(
        handler=handler,
        event_actions={"debounce": 300},
        client_handler_name="uploadFiles",
        args=((Var(_js_expr="files"), Var(_js_expr="filesById")),),
    )
    assert (
        format.format_event(event_spec)
        == 'ReflexEvent("handle_upload", {files:filesById}, {"debounce": 300}, "uploadFiles")'
    )


def test_call_event_handler_partial():
    """Calling an EventHandler with incomplete args returns an EventSpec that can be extended."""

    def fn_with_args(arg1, arg2):
        pass

    fn_with_args.__qualname__ = "fn_with_args"

    def spec(a2: Var[str]) -> list[Var[str]]:
        return [a2]

    handler = EventHandler(fn=fn_with_args)
    event_spec = handler(make_var("first"))
    event_spec2 = call_event_handler(event_spec, spec)

    assert event_spec.handler == handler
    assert len(event_spec.args) == 1
    assert event_spec.args[0][0].equals(Var(_js_expr="arg1"))
    assert event_spec.args[0][1].equals(Var(_js_expr="first"))
    assert (
        format.format_event(event_spec) == 'ReflexEvent("fn_with_args", {arg1:first})'
    )
    assert event_spec2 is not event_spec
    assert event_spec2.handler == handler
    assert len(event_spec2.args) == 2
    assert event_spec2.args[0][0].equals(Var(_js_expr="arg1"))
    assert event_spec2.args[0][1].equals(Var(_js_expr="first"))
    assert event_spec2.args[1][0].equals(Var(_js_expr="arg2"))
    assert event_spec2.args[1][1].equals(Var(_js_expr="_a2", _var_type=str))
    assert (
        format.format_event(event_spec2)
        == 'ReflexEvent("fn_with_args", {arg1:first,arg2:_a2})'
    )


_PayloadAlias = TypeAliasType("_PayloadAlias", dict[str, str])
_NameAlias = TypeAliasType("_NameAlias", str)


def test_call_event_handler_alias_annotated_arg():
    """An uncalled handler with TypeAliasType-annotated args works as a trigger.

    The trigger comparison runs typehint_issubclass on the raw annotations, so
    a PEP 695 alias must compare like the annotation it stands for instead of
    failing with an opaque TypeError at page compile; a genuine mismatch still
    raises the same EventHandlerArgTypeMismatchError a plain annotation does.
    """

    class AliasTriggerState(BaseState):
        @event
        def on_plain(self, payload: dict[str, str], name: str):
            pass

        @event
        def on_alias(self, payload: _PayloadAlias, name: _NameAlias):
            pass

        @event
        def on_mismatch(self, payload: _NameAlias, name: _NameAlias):
            pass

    def args_spec(
        payload: Var[dict[str, str]], name: Var[str]
    ) -> tuple[Var[dict[str, str]], Var[str]]:
        return (payload, name)

    plain_spec = call_event_handler(
        cast(EventHandler, AliasTriggerState.on_plain), args_spec
    )
    alias_spec = call_event_handler(
        cast(EventHandler, AliasTriggerState.on_alias), args_spec
    )
    assert len(alias_spec.args) == len(plain_spec.args) == 2
    for (alias_arg, alias_value), (plain_arg, plain_value) in zip(
        alias_spec.args, plain_spec.args, strict=True
    ):
        assert alias_arg.equals(plain_arg)
        assert alias_value.equals(plain_value)

    with pytest.raises(EventHandlerArgTypeMismatchError):
        call_event_handler(cast(EventHandler, AliasTriggerState.on_mismatch), args_spec)


def test_state_event_handler_type_hints_are_stable_after_class_patch():
    """Runtime state-class patches must not change handler annotations."""

    class S(BaseState):
        @event
        def on_event(self, event: dict):
            pass

    handler = cast(EventHandler, S.on_event)
    assert handler._get_type_hints()["event"] is dict

    # Python 3.14 evaluates deferred method annotations in the owning class
    # namespace, so this assignment would shadow the builtin ``dict``.
    type.__setattr__(S, "dict", lambda self: {})

    def args_spec(value: Var[dict]) -> list[Var[dict]]:
        return [value]

    call_event_handler(handler(), args_spec)
    assert handler.prevent_default._type_hints is handler._type_hints


async def test_inherited_handler_binds_like_its_function():
    """An inherited handler accessed on a substate keeps its kind and name, and runs on its state."""

    class BindParent(BaseState):
        value: int = 0

        def sync_handler(self, amount: int):
            self.value += amount

        async def async_handler(self, amount: int):
            self.value += amount

        def gen_handler(self):
            self.value += 1
            yield
            return "returned"  # noqa: B901

        async def async_gen_handler(self):
            self.value += 1
            yield

    class BindChild(BindParent):
        pass

    parent = BindParent()  # pyright: ignore[reportCallIssue]
    child = cast("BindParent", parent.substates[BindChild.get_name()])
    for name in ("sync_handler", "async_handler", "gen_handler", "async_gen_handler"):
        bound = getattr(child, name)
        assert inspect.ismethod(bound)
        assert bound.__self__ is child
        assert bound.__name__ == name
    assert not inspect.iscoroutinefunction(child.sync_handler)
    assert inspect.iscoroutinefunction(child.async_handler)
    assert inspect.isgeneratorfunction(child.gen_handler)
    assert inspect.isasyncgenfunction(child.async_gen_handler)

    child.sync_handler(1)
    await child.async_handler(2)
    gen = child.gen_handler()
    next(gen)
    with pytest.raises(StopIteration) as stop:
        next(gen)
    assert stop.value.value == "returned"
    async for _ in child.async_gen_handler():
        pass
    assert parent.value == 5

    with pytest.raises(ValueError, match="non-async"):
        await rx.run_in_thread(child.async_handler)  # pyright: ignore[reportArgumentType]


def test_inherited_handler_on_a_substate_is_a_bound_event_handler():
    """A handler accessed on a state is recognized as bound, inherited or not."""

    class BoundParent(BaseState):
        def handler(self):
            pass

        def _helper(self):
            pass

    class BoundChild(BoundParent):
        pass

    parent = BoundParent()  # pyright: ignore[reportCallIssue]
    child = cast("BoundParent", parent.substates[BoundChild.get_name()])
    assert _is_bound_event_handler(parent.handler) is True
    assert _is_bound_event_handler(child.handler) is True
    assert _is_bound_event_handler(child._helper) is False


def test_backend_var_event_arg_raises_format_error():
    """A backend var passed as an event arg raises the backend var format error."""

    class BackendEventArgState(BaseState):
        _secret: int = 42

        @event
        def on_event(self, value: int):
            pass

    expected = backend_var_error("BackendEventArgState._secret")
    with pytest.raises(BackendVarFormatError) as call_info:
        BackendEventArgState.on_event(BackendEventArgState._secret)
    with pytest.raises(BackendVarFormatError) as add_args_info:
        cast(EventSpec, BackendEventArgState.on_event()).add_args(
            BackendEventArgState._secret  # pyright: ignore[reportArgumentType]
        )
    assert str(call_info.value) == expected
    assert str(add_args_info.value) == expected


class BackendTriggerState(BaseState):
    """A state with a backend var, for event trigger misuse tests."""

    _secret: int = 42

    @event
    def on_upload(self, files: list[rx.UploadFile]):
        """Receive uploaded files.

        Args:
            files: The uploaded files.
        """


@pytest.mark.parametrize(
    "value",
    [
        BackendTriggerState._secret,
        [BackendTriggerState._secret],
        lambda: BackendTriggerState._secret,
    ],
    ids=["chain", "list", "lambda"],
)
def test_backend_var_event_trigger_raises_format_error(value: Any):
    """Binding a backend var as an event trigger raises the backend var format error.

    Args:
        value: The misused event trigger value.
    """
    with pytest.raises(
        BackendVarFormatError,
        match=r"Backend var 'BackendTriggerState\._secret' exists only",
    ):
        EventChain.create(value=value, args_spec=lambda: ())


@pytest.mark.parametrize(
    "action", [rx.toast, rx.console_log], ids=["toast", "console_log"]
)
def test_backend_var_event_action_raises_format_error(action: Callable[[Any], Any]):
    """A backend var passed to an event action raises the backend var format error.

    Args:
        action: The event action given the backend var.
    """
    with pytest.raises(
        BackendVarFormatError,
        match=r"Backend var 'BackendTriggerState\._secret' exists only",
    ):
        str(Var.create(action(BackendTriggerState._secret)))


def test_backend_var_upload_progress_raises_format_error():
    """A backend var passed as on_upload_progress raises the backend var format error."""
    upload = rx.upload_files(
        upload_id="u",
        on_upload_progress=BackendTriggerState._secret,  # pyright: ignore[reportArgumentType]
    )
    with pytest.raises(
        BackendVarFormatError,
        match=r"Backend var 'BackendTriggerState\._secret' exists only",
    ):
        upload.as_event_spec(handler=cast(EventHandler, BackendTriggerState.on_upload))


def test_state_event_handler_caches_unresolved_type_hints():
    """Unresolved annotations should be retried after their type is defined."""

    class S(BaseState):
        @event
        def on_event(
            self,
            event: "_LateBoundEventType",  # pyright: ignore[reportUndefinedVariable]  # noqa: F821
        ):
            pass

    handler = cast(EventHandler, S.on_event)
    assert handler._type_hints is None
    assert handler._get_type_hints() == {}

    globals()["_LateBoundEventType"] = dict
    try:
        assert handler._get_type_hints()["event"] is dict
    finally:
        del globals()["_LateBoundEventType"]


@pytest.mark.parametrize(
    ("arg1", "arg2"),
    [
        (1, 2),
        (1, "2"),
        ({"a": 1}, {"b": 2}),
    ],
)
def test_fix_events(arg1, arg2):
    """Test that chaining an event handler with args formats the payload correctly.

    Args:
        arg1: The first arg passed to the handler.
        arg2: The second arg passed to the handler.
    """

    def fn_with_args(arg1, arg2):
        pass

    fn_with_args.__qualname__ = "fn_with_args"

    handler = EventHandler(fn=fn_with_args)
    event_spec = handler(arg1, arg2)
    event = fix_events([event_spec])[0]
    assert event.name == fn_with_args.__qualname__
    assert event.payload == {"arg1": arg1, "arg2": arg2}


def _handler_with_arg() -> EventHandler:
    def fn_with_arg(arg):
        pass

    fn_with_arg.__qualname__ = "fn_with_arg"
    return EventHandler(fn=fn_with_arg)


def test_fix_events_accepts_a_tuple():
    """A handler can return its events as a tuple as well as a list."""
    handler = _handler_with_arg()
    events = fix_events((handler(1), handler(2)))
    assert [event.payload for event in events] == [{"arg": 1}, {"arg": 2}]


def test_from_event_type_accepts_a_tuple():
    """Events built from a tuple of event specs match those built from a list."""
    handler = _handler_with_arg()
    events = Event.from_event_type((handler(1), handler(2)))
    assert [event.payload for event in events] == [{"arg": 1}, {"arg": 2}]


class _ProxyPayloadState(BaseState):
    rows: list[dict[str, int]] = [{"a": 1}]


def _payload_for(value: Any) -> Any:
    """Build an event passing value as the single handler arg.

    Args:
        value: The value to pass to the handler.

    Returns:
        The processed payload value delivered to the handler.
    """

    def fn_with_arg(arg):
        pass

    fn_with_arg.__qualname__ = "fn_with_arg"
    event = Event.from_event_type([EventHandler(fn=fn_with_arg)(value)])[0]
    return event.payload["arg"]


def test_from_event_type_shares_plain_payload_values():
    """Payload values without state-bound proxies pass by reference."""
    rows = [{"a": 1}, {"b": 2}]
    assert _payload_for(rows) is rows
    mapping = {"x": [1, 2], "y": (3, 4)}
    assert _payload_for(mapping) is mapping


def test_from_event_type_detaches_proxied_payload_values():
    """A MutableProxy payload value is detached from the state by copy."""
    from reflex_base.state.proxy import MutableProxy

    state = _ProxyPayloadState()
    proxied = state.rows
    assert isinstance(proxied, MutableProxy)

    detached = _payload_for(proxied)
    assert not isinstance(detached, MutableProxy)
    assert detached == [{"a": 1}]
    # Mutating the payload must not touch (or dirty) the state.
    detached[0]["a"] = 42
    assert state.rows == [{"a": 1}]
    assert "rows" not in state.dirty_vars


def test_from_event_type_detaches_nested_proxied_payload_values():
    """Proxies nested in plain containers are detached; clean parts shared."""
    from reflex_base.state.proxy import MutableProxy

    state = _ProxyPayloadState()
    plain = [{"z": 9}]
    # Iterating a proxied list wraps each mutable element in a proxy.
    listed_rows = list(state.rows)
    assert any(isinstance(item, MutableProxy) for item in listed_rows)

    value = {"wrapped": listed_rows, "plain": plain}
    detached = _payload_for(value)
    assert detached is not value
    assert detached["plain"] is plain
    assert not any(isinstance(item, MutableProxy) for item in detached["wrapped"])
    detached["wrapped"][0]["a"] = 42
    assert state.rows == [{"a": 1}]


def test_from_event_type_copies_opaque_payload_objects():
    """Non-container mutable objects are still snapshotted by deepcopy."""
    import dataclasses as dc

    @dc.dataclass
    class Opaque:
        items: list[int]

    obj = Opaque(items=[1])
    detached = _payload_for([obj])
    assert detached[0] is not obj
    assert detached[0].items == [1]
    detached[0].items.append(2)
    assert obj.items == [1]


def test_detach_state_proxies_handles_cyclic_payloads():
    """Self-referential containers fall back to deepcopy, preserving cycles."""
    # The reflex_base.event module replaces itself in sys.modules with the
    # EventNamespace class, so private module names are only reachable
    # through the globals of a function defined in that module.
    detach = Event.from_event_type.__func__.__globals__["_detach_state_proxies"]

    cyclic_list: list = [1]
    cyclic_list.append(cyclic_list)
    out = detach(cyclic_list)
    assert out is not cyclic_list
    assert out[0] == 1
    assert out[1] is out

    cyclic_dict: dict = {"a": 1}
    cyclic_dict["self"] = cyclic_dict
    out = detach(cyclic_dict)
    assert out is not cyclic_dict
    assert out["a"] == 1
    assert out["self"] is out


@pytest.mark.parametrize(
    ("input", "output"),
    [
        (
            (path, is_external, replace, popup),
            f'ReflexEvent("_redirect", {{path:{json.dumps(path) if isinstance(path, str) else path._js_expr},external:{"true" if is_external else "false"},popup:{"true" if popup else "false"},replace:{"true" if replace else "false"}}})',
        )
        for path in ("/path", Var(_js_expr="path"))
        for is_external in (None, True, False)
        for replace in (None, True, False)
        for popup in (None, True, False)
    ],
)
def test_event_redirect(input, output):
    """Test the event redirect function.

    Args:
        input: The input for running the test.
        output: The expected output to validate the test.
    """
    path, is_external, replace, popup = input
    kwargs = {}
    if is_external is not None:
        kwargs["is_external"] = is_external
    if replace is not None:
        kwargs["replace"] = replace
    if popup is not None:
        kwargs["popup"] = popup
    spec = event.redirect(path, **kwargs)
    assert isinstance(spec, EventSpec)
    assert spec.handler.fn.__qualname__ == "_redirect"
    assert format.format_event(spec) == output


def test_event_console_log():
    """Test the event console log function."""
    spec = event.console_log("message")
    assert isinstance(spec, EventSpec)
    assert spec.handler.fn.__qualname__ == "_call_function"
    assert spec.args[0][0].equals(Var(_js_expr="function"))
    assert spec.args[0][1].equals(
        Var('(() => (console?.["log"]("message")))', _var_type=Callable)
    )
    assert (
        format.format_event(spec)
        == 'ReflexEvent("_call_function", {function:(() => (console?.["log"]("message"))),callback:null})'
    )
    spec = event.console_log(Var(_js_expr="message"))
    assert (
        format.format_event(spec)
        == 'ReflexEvent("_call_function", {function:(() => (console?.["log"](message))),callback:null})'
    )
    spec2 = event.console_log(Var(_js_expr="message2")).add_args(Var("throwaway"))
    assert (
        format.format_event(spec2)
        == 'ReflexEvent("_call_function", {function:(() => (console?.["log"](message2))),callback:null})'
    )


def test_event_window_alert():
    """Test the event window alert function."""
    spec = event.window_alert("message")
    assert isinstance(spec, EventSpec)
    assert spec.handler.fn.__qualname__ == "_call_function"
    assert spec.args[0][0].equals(Var(_js_expr="function"))
    assert spec.args[0][1].equals(
        Var('(() => (window?.["alert"]("message")))', _var_type=Callable)
    )
    assert (
        format.format_event(spec)
        == 'ReflexEvent("_call_function", {function:(() => (window?.["alert"]("message"))),callback:null})'
    )
    spec = event.window_alert(Var(_js_expr="message"))
    assert (
        format.format_event(spec)
        == 'ReflexEvent("_call_function", {function:(() => (window?.["alert"](message))),callback:null})'
    )
    spec2 = event.window_alert(Var(_js_expr="message2")).add_args(Var("throwaway"))
    assert (
        format.format_event(spec2)
        == 'ReflexEvent("_call_function", {function:(() => (window?.["alert"](message2))),callback:null})'
    )


@pytest.mark.parametrize(
    ("func", "qualname"), [("set_focus", "_set_focus"), ("blur_focus", "_blur_focus")]
)
def test_focus(func: str, qualname: str):
    """Test the event set focus function.

    Args:
        func: The event function name.
        qualname: The sig qual name passed to JS.
    """
    spec = getattr(event, func)("input1")
    assert isinstance(spec, EventSpec)
    assert spec.handler.fn.__qualname__ == qualname
    assert spec.args[0][0].equals(Var(_js_expr="ref"))
    assert spec.args[0][1].equals(LiteralVar.create("ref_input1"))
    assert (
        format.format_event(spec) == f'ReflexEvent("{qualname}", {{ref:"ref_input1"}})'
    )
    spec = getattr(event, func)("input1")
    assert (
        format.format_event(spec) == f'ReflexEvent("{qualname}", {{ref:"ref_input1"}})'
    )


@pytest.mark.parametrize(
    ("func", "qualname"), [("set_focus", "_set_focus"), ("blur_focus", "_blur_focus")]
)
def test_focus_event_chain_preserves_args(func: str, qualname: str):
    """Test that set_focus/blur_focus ref arg survives EventChain.create.

    Args:
        func: The event function name.
        qualname: The sig qual name passed to JS.
    """
    spec = getattr(event, func)("input1")
    chain = EventChain.create(value=spec, args_spec=lambda: ())
    assert isinstance(chain, EventChain)
    assert len(chain.events) == 1
    chain_spec = chain.events[0]
    assert isinstance(chain_spec, EventSpec)
    # The ref arg must survive the EventChain pipeline.
    assert len(chain_spec.args) == 1
    assert chain_spec.args[0][0].equals(Var(_js_expr="ref"))
    assert chain_spec.args[0][1].equals(LiteralVar.create("ref_input1"))
    # Verify the serialized output includes the ref in the payload.
    assert (
        format.format_event(chain_spec)
        == f'ReflexEvent("{qualname}", {{ref:"ref_input1"}})'
    )


def test_set_value():
    """Test the event window alert function."""
    spec = event.set_value("input1", "")
    assert isinstance(spec, EventSpec)
    assert spec.handler.fn.__qualname__ == "_set_value"
    assert spec.args[0][0].equals(Var(_js_expr="ref"))
    assert spec.args[0][1].equals(LiteralVar.create("ref_input1"))
    assert spec.args[1][0].equals(Var(_js_expr="value"))
    assert spec.args[1][1].equals(LiteralVar.create(""))
    assert (
        format.format_event(spec)
        == 'ReflexEvent("_set_value", {ref:"ref_input1",value:""})'
    )
    spec = event.set_value("input1", Var(_js_expr="message"))
    assert (
        format.format_event(spec)
        == 'ReflexEvent("_set_value", {ref:"ref_input1",value:message})'
    )


def test_remove_cookie():
    """Test the event remove_cookie."""
    spec = event.remove_cookie("testkey")
    assert isinstance(spec, EventSpec)
    assert spec.handler.fn.__qualname__ == "_remove_cookie"
    assert spec.args[0][0].equals(Var(_js_expr="key"))
    assert spec.args[0][1].equals(LiteralVar.create("testkey"))
    assert spec.args[1][0].equals(Var(_js_expr="options"))
    assert spec.args[1][1].equals(LiteralVar.create({"path": "/"}))
    assert (
        format.format_event(spec)
        == 'ReflexEvent("_remove_cookie", {key:"testkey",options:({ ["path"] : "/" })})'
    )


def test_remove_cookie_with_options():
    """Test the event remove_cookie with options."""
    options = {
        "path": "/foo",
        "domain": "example.com",
        "secure": True,
        "sameSite": "strict",
    }
    spec = event.remove_cookie("testkey", options)
    assert isinstance(spec, EventSpec)
    assert spec.handler.fn.__qualname__ == "_remove_cookie"
    assert spec.args[0][0].equals(Var(_js_expr="key"))
    assert spec.args[0][1].equals(LiteralVar.create("testkey"))
    assert spec.args[1][0].equals(Var(_js_expr="options"))
    assert spec.args[1][1].equals(LiteralVar.create(options))
    assert (
        format.format_event(spec)
        == f'ReflexEvent("_remove_cookie", {{key:"testkey",options:{LiteralVar.create(options)!s}}})'
    )


def test_clear_local_storage():
    """Test the event clear_local_storage."""
    spec = event.clear_local_storage()
    assert isinstance(spec, EventSpec)
    assert spec.handler.fn.__qualname__ == "_clear_local_storage"
    assert not spec.args
    assert format.format_event(spec) == 'ReflexEvent("_clear_local_storage", {})'


def test_remove_local_storage():
    """Test the event remove_local_storage."""
    spec = event.remove_local_storage("testkey")
    assert isinstance(spec, EventSpec)
    assert spec.handler.fn.__qualname__ == "_remove_local_storage"
    assert spec.args[0][0].equals(Var(_js_expr="key"))
    assert spec.args[0][1].equals(LiteralVar.create("testkey"))
    assert (
        format.format_event(spec)
        == 'ReflexEvent("_remove_local_storage", {key:"testkey"})'
    )


def _module_level_set_clipboard() -> Callable[..., EventSpec]:
    """Recover the module-level set_clipboard through a public function's globals.

    The sys.modules swap binds the EventNamespace class, so a from-import of
    set_clipboard binds the namespace attribute; the module-level def is only
    reachable distinctly through __globals__. Documented probe, not a new
    runtime surface.

    Returns:
        The module-level set_clipboard function.
    """
    return event.set_clipboard.__globals__["set_clipboard"]


_SET_CLIPBOARD_ENTRY_POINTS: tuple[Callable[..., EventSpec], ...] = (
    event.set_clipboard,
    _module_level_set_clipboard(),
)
"""Both public set_clipboard entry points, erased for runtime dispatch tests.

Type-level positives and negatives are asserted in the 4a typing gates and
tests/type_checking; here the Callable erasure keeps runtime tests free of
type-check noise while exercising the namespace and module-level paths.
"""


# Frozen verbatim transcription of the documented url-route arrow contract.
# The compile tests derive expectations ONLY from this literal, never from
# the implementation constant, so implementation changes must break these
# tests.
_SET_CLIPBOARD_URL_ARROW_EXPECTED = """\
(url) => {
  const TAG = "_set_clipboard_from_url";
  const report = (e) => { console.error(TAG, e); throw e; };
  const syncFail = (m) => { const e = new Error(m); console.error(TAG, e); throw e; };
  const canItem = window.ClipboardItem !== undefined && !!navigator.clipboard &&
    typeof navigator.clipboard.write === "function";
  const canText = !!navigator.clipboard &&
    typeof navigator.clipboard.writeText === "function";
  if (typeof url !== "string" || url.length === 0) syncFail("set_clipboard: url must be a non-empty string");
  if (!canItem && !canText) syncFail("set_clipboard: clipboard API unavailable");
  const isAcceptedContentType = (ct) => {
    if (ct === null || ct === "") return true;
    const t = ct.toLowerCase().split(";")[0].trim();
    if (t === "text/html" || t === "application/xhtml+xml") return false;
    return t.startsWith("text/") ||
      ["application/json", "application/javascript", "application/xml",
       "application/yaml", "application/x-yaml",
       "application/x-www-form-urlencoded"].includes(t) ||
      t.endsWith("+json") || t.endsWith("+xml") || t.endsWith("+yaml");
  };
  const textPromise = fetch(url).then((r) => {
    if (!r.ok) throw new Error("set_clipboard: HTTP " + r.status);
    if (!isAcceptedContentType(r.headers.get("content-type"))) throw new Error("set_clipboard: unsupported content type");
    return r.text();
  });
  if (canItem) {
    const blobPromise = textPromise.then((t) => new Blob([t], { type: "text/plain" }));
    let item;
    try {
      item = new ClipboardItem({ "text/plain": blobPromise });
    } catch (e) {
      // The fallback observes textPromise directly, so consume its unused child.
      blobPromise.catch(() => {});
      if (!canText || !(e instanceof TypeError)) report(e);
      textPromise.then((t) => navigator.clipboard.writeText(t)).catch(report);
      return;
    }
    let fetchFailed = false;
    blobPromise.catch((e) => { fetchFailed = true; report(e); });
    try {
      navigator.clipboard.write([item]).catch((e) => { if (!fetchFailed) report(e); });
    } catch (e) {
      report(e);
    }
  } else {
    textPromise.then((t) => navigator.clipboard.writeText(t)).catch(report);
  }
}"""


def _expected_url_event(arg_rendering: str) -> str:
    """Build the full expected compiled url= event.

    The expectation is the shared wrapper plus the frozen EXPECTED arrow
    literal plus the rendered argument: json.dumps for literal strings,
    the raw _js_expr for Vars.

    Args:
        arg_rendering: The rendered argument (JSON-escaped literal or raw
            Var expression).

    Returns:
        The complete expected format_event output.
    """
    return (
        'ReflexEvent("_call_function", {function:(() => (('
        + _SET_CLIPBOARD_URL_ARROW_EXPECTED
        + ")("
        + arg_rendering
        + "))),callback:null})"
    )


def test_set_clipboard_content_compiles_to_write_text():
    """Positional content compiles to the base writeText call, byte-identical."""
    for set_clipboard_fn in _SET_CLIPBOARD_ENTRY_POINTS:
        spec = set_clipboard_fn("hello")
        assert isinstance(spec, EventSpec)
        assert (
            format.format_event(spec)
            == 'ReflexEvent("_call_function", {function:(() => (navigator?.["clipboard"]?.["writeText"]("hello"))),callback:null})'
        )


def test_set_clipboard_content_none_compiles_to_null():
    """Explicit content=None keeps the base behavior (writeText(null))."""
    for set_clipboard_fn in _SET_CLIPBOARD_ENTRY_POINTS:
        spec = set_clipboard_fn(None)
        assert (
            format.format_event(spec)
            == 'ReflexEvent("_call_function", {function:(() => (navigator?.["clipboard"]?.["writeText"](null))),callback:null})'
        )


def test_set_clipboard_content_empty_string():
    """Empty-string content compiles to writeText("")."""
    for set_clipboard_fn in _SET_CLIPBOARD_ENTRY_POINTS:
        spec = set_clipboard_fn("")
        assert (
            format.format_event(spec)
            == 'ReflexEvent("_call_function", {function:(() => (navigator?.["clipboard"]?.["writeText"](""))),callback:null})'
        )


def test_set_clipboard_content_var():
    """A Var content is passed through as the writeText argument expression."""
    for set_clipboard_fn in _SET_CLIPBOARD_ENTRY_POINTS:
        spec = set_clipboard_fn(Var(_js_expr="state.txt", _var_type=str))
        assert (
            format.format_event(spec)
            == 'ReflexEvent("_call_function", {function:(() => (navigator?.["clipboard"]?.["writeText"](state.txt))),callback:null})'
        )


def test_set_clipboard_no_arg_raises_base_type_error():
    """No arguments raises the base TypeError with the exact base message."""
    for set_clipboard_fn in _SET_CLIPBOARD_ENTRY_POINTS:
        with pytest.raises(TypeError) as excinfo:
            set_clipboard_fn()
        assert (
            str(excinfo.value)
            == "set_clipboard() missing 1 required positional argument: 'content'"
        )


def test_set_clipboard_positional_url_raises_type_error():
    """A positional second argument is rejected by the keyword-only signature."""
    for set_clipboard_fn in _SET_CLIPBOARD_ENTRY_POINTS:
        with pytest.raises(TypeError):
            set_clipboard_fn("text", "https://example.com/x.txt")


def test_set_clipboard_url_none_raises_value_error():
    """Explicit url=None raises ValueError (None is not a usable URL)."""
    for set_clipboard_fn in _SET_CLIPBOARD_ENTRY_POINTS:
        with pytest.raises(ValueError) as excinfo:
            set_clipboard_fn(url=None)
        assert str(excinfo.value) == "set_clipboard: url must not be None or empty"


def test_set_clipboard_url_empty_raises_value_error():
    """A literal empty url raises ValueError before any spec is built."""
    for set_clipboard_fn in _SET_CLIPBOARD_ENTRY_POINTS:
        with pytest.raises(ValueError) as excinfo:
            set_clipboard_fn(url="")
        assert str(excinfo.value) == "set_clipboard: url must not be None or empty"


def test_set_clipboard_content_and_url_raises_value_error():
    """Passing both content and url raises ValueError (new call form)."""
    for set_clipboard_fn in _SET_CLIPBOARD_ENTRY_POINTS:
        with pytest.raises(ValueError) as excinfo:
            set_clipboard_fn("hello", url="/page.md")
        assert (
            str(excinfo.value) == "set_clipboard: pass either content or url, not both"
        )


def test_set_clipboard_url_literal_compiles_full_event():
    """A literal url compiles to the full arrow call with a JSON-escaped argument."""
    for set_clipboard_fn in _SET_CLIPBOARD_ENTRY_POINTS:
        spec = set_clipboard_fn(url="/some/page.md")
        assert isinstance(spec, EventSpec)
        expected = _expected_url_event(json.dumps("/some/page.md"))
        assert format.format_event(spec) == expected


def test_set_clipboard_url_literal_compiles_verbatim_event():
    """Pin the complete verbatim compiled event for one literal URL.

    Cross-validates the shared wrapper formula used by the full-equality
    tests: the wrapper and argument here are a single hardcoded string, so a
    systematic error in the formula cannot pass unnoticed.
    """
    expected = (
        'ReflexEvent("_call_function", {function:(() => (('
        + _SET_CLIPBOARD_URL_ARROW_EXPECTED
        + ')("/some/page.md"))),callback:null})'
    )
    spec = event.set_clipboard(url="/some/page.md")
    assert format.format_event(spec) == expected


def test_set_clipboard_url_var_compiles_full_event():
    """A Var url compiles to the arrow call with the raw Var expression, unquoted."""
    url_var = Var(_js_expr="state.u", _var_type=str)
    for set_clipboard_fn in _SET_CLIPBOARD_ENTRY_POINTS:
        spec = set_clipboard_fn(url=url_var)
        assert format.format_event(spec) == _expected_url_event("state.u")


def test_set_clipboard_url_hostile_arg_escaping():
    """A hostile URL is JSON-escaped; backtick and ${} survive inertly inside the literal."""
    hostile = 'a"b`c${evil}/f.txt\nnewline'
    for set_clipboard_fn in _SET_CLIPBOARD_ENTRY_POINTS:
        compiled = format.format_event(set_clipboard_fn(url=hostile))
        assert compiled == _expected_url_event(json.dumps(hostile))


def test_set_clipboard_overload_positive_forms():
    """Direct positive calls resolve both overloads under repo-pinned pyright."""
    spec_content: EventSpec = event.set_clipboard("hello")
    spec_url: EventSpec = event.set_clipboard(url="/some/page.md")
    spec_content_ml: EventSpec = _module_level_set_clipboard()("hello")
    spec_url_ml: EventSpec = _module_level_set_clipboard()(url="/some/page.md")
    assert isinstance(spec_content, EventSpec)
    assert isinstance(spec_url, EventSpec)
    assert isinstance(spec_content_ml, EventSpec)
    assert isinstance(spec_url_ml, EventSpec)


def test_set_clipboard_sentinel_never_serialized():
    """The Unset dispatch sentinel never appears in any compiled payload."""
    for spec in (
        event.set_clipboard("hello"),
        event.set_clipboard(url="/x.txt"),
        _module_level_set_clipboard()("hello"),
        _module_level_set_clipboard()(url="/x.txt"),
    ):
        assert "Unset" not in format.format_event(spec)


def _download_var_data_url() -> Var:
    """Build the data: URL an ``rx.download`` of a list-typed Var produces.

    Returns:
        The ``url`` argument of the download event.
    """
    data = Var(_js_expr="data", _var_type=list[dict[str, str]]).guess_type()
    return rx.download(data=data, filename="data.json").args[0][1]


def test_download_var_data_is_percent_encoded():
    """A Var passed as download data is percent-encoded into its data: URL."""
    assert str(_download_var_data_url()) == (
        '(pyAnd(((typeof(data))?.valueOf?.() === "string"?.valueOf?.()), '
        '() => (data.startsWith("data:"))) ? data : '
        '("data:text/plain,"+(encodeURIComponent((JSON.stringify(data))))))'
    )


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is unavailable")
def test_download_var_data_url_keeps_hash_and_percent():
    """The downloaded bytes are exactly the JSON, even with ``#`` or ``%`` in it.

    Unencoded, a ``#`` ends the data: URL there (the rest of the file is lost)
    and ``%XX`` sequences are percent-decoded.
    """
    rows = [{"address": "12 Main St #4", "note": "100%25 sure"}]
    script = (
        "const pyAnd = (a, b) => (a ? b() : a);\n"
        f"const data = {json.dumps(rows)};\n"
        f"fetch({_download_var_data_url()!s})"
        ".then((r) => r.text()).then((t) => process.stdout.write(t));\n"
    )
    result = subprocess.run(
        ["node", "-e", script],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert result.stdout == json.dumps(rows, separators=(",", ":"))


def test_event_actions():
    """Test DOM event actions, like stopPropagation and preventDefault."""
    # EventHandler
    handler = EventHandler(fn=lambda: None)
    assert not handler.event_actions
    sp_handler = handler.stop_propagation
    assert handler is not sp_handler
    assert sp_handler.event_actions == {"stopPropagation": True}
    pd_handler = handler.prevent_default
    assert handler is not pd_handler
    assert pd_handler.event_actions == {"preventDefault": True}
    both_handler = sp_handler.prevent_default
    assert both_handler is not sp_handler
    assert both_handler.event_actions == {
        "stopPropagation": True,
        "preventDefault": True,
    }

    throttle_handler = handler.throttle(300)
    assert handler is not throttle_handler
    assert throttle_handler.event_actions == {"throttle": 300}

    debounce_handler = handler.debounce(300)
    assert handler is not debounce_handler
    assert debounce_handler.event_actions == {"debounce": 300}

    all_handler = handler.stop_propagation.prevent_default.throttle(200).debounce(100)
    assert handler is not all_handler
    assert all_handler.event_actions == {
        "stopPropagation": True,
        "preventDefault": True,
        "throttle": 200,
        "debounce": 100,
    }

    assert not handler.event_actions

    # Convert to EventSpec should carry event actions
    sp_handler2 = handler.stop_propagation.throttle(200)
    spec = sp_handler2()
    assert spec.event_actions == {"stopPropagation": True, "throttle": 200}
    assert spec.event_actions == sp_handler2.event_actions
    assert spec.event_actions is not sp_handler2.event_actions
    # But it should be a copy!
    assert spec.event_actions is not sp_handler2.event_actions
    spec2 = spec.prevent_default
    assert spec is not spec2
    assert spec2.event_actions == {
        "stopPropagation": True,
        "preventDefault": True,
        "throttle": 200,
    }
    assert spec2.event_actions != spec.event_actions

    # The original handler should still not be touched.
    assert not handler.event_actions


def test_event_actions_on_state():
    class EventActionState(BaseState):
        def handler(self):
            pass

    handler = EventActionState.handler
    assert isinstance(handler, EventHandler)
    assert not handler.event_actions

    sp_handler = EventActionState.handler.stop_propagation  # pyright: ignore [reportFunctionMemberAccess]
    assert sp_handler.event_actions == {"stopPropagation": True}
    # should NOT affect other references to the handler
    assert not handler.event_actions


def test_event_var_data():
    class S(BaseState):
        x: Field[int] = field(0)

        @event
        def s(self, value: int):
            pass

        @event
        def s2(self):
            pass

    # Handler doesn't have any _var_data because it's just a str
    handler_var = Var.create(S.s2)
    assert handler_var._get_all_var_data() is None

    # Ensure spec carries _var_data
    spec_var = Var.create(S.s(S.x))
    assert spec_var._get_all_var_data() == S.x._get_all_var_data()

    # Needed to instantiate the EventChain
    def _args_spec(value: Var[int]) -> tuple[Var[int]]:
        return (value,)

    # Ensure chain carries _var_data
    chain_var = Var.create(
        EventChain(
            events=[S.s(S.x)],
            args_spec=_args_spec,
            invocation=rx.vars.FunctionStringVar.create(""),
        )
    )
    assert chain_var._get_all_var_data() == S.x._get_all_var_data()

    chain_var_data = Var.create(
        EventChain(
            events=[],
            args_spec=_args_spec,
        )
    )._get_all_var_data()
    assert chain_var_data is not None

    # Imports include EVENTS (which now imports module-level ``addEvents``)
    # and the state/event-loop providers ride along as app_wraps so the
    # compiler can mount them in the app root. ``addEvents`` reaches its
    # call sites through the import, not a hoisted hook, so ``hooks`` is
    # empty here. Compare structurally — providers are fresh instances per
    # call, so identity-based VarData equality wouldn't match.
    assert dict(chain_var_data.imports) == {
        k: tuple(v) for k, v in Imports.EVENTS.items()
    }
    assert chain_var_data.hooks == ()
    assert sorted(p for p, _ in chain_var_data.app_wraps) == [90, 100]
    assert {wrapper.tag for _, wrapper in chain_var_data.app_wraps} == {
        "StateProvider",
        "EventLoopProvider",
    }


def test_event_chain_statement_block_preserves_nested_var_data():
    class S(BaseState):
        x: Field[int] = field(0)

        @event
        def s(self, value: int):
            pass

    chain_var_data = Var.create(
        EventChain(
            events=[S.s(S.x), make_timeout_logger()],
            args_spec=lambda: (),
        )
    )._get_all_var_data()

    assert chain_var_data is not None

    x_var_data = S.x._get_all_var_data()
    assert x_var_data is not None

    assert chain_var_data.state == x_var_data.state
    assert chain_var_data.field_name == x_var_data.field_name
    assert x_var_data.hooks[0] in chain_var_data.hooks
    # ``addEvents`` is reached via module-level import, so the events hook
    # is no longer hoisted on event-chain VarData. State/event-loop providers
    # ride on ``app_wraps`` to surface in the app root when needed.
    assert Hooks.EVENTS not in chain_var_data.hooks
    assert sorted(p for p, _ in chain_var_data.app_wraps) == [90, 100]


def test_event_bound_method() -> None:
    class S(BaseState):
        @event
        def e(self, arg: str):
            print(arg)

    class Wrapper:
        def get_handler(self, arg: Var[str]):
            return S.e(arg)

    w = Wrapper()
    _ = rx.input(on_change=w.get_handler)


def test_event_decorator_with_event_actions():
    """Test that @rx.event decorator can accept event action parameters."""

    class MyTestState(BaseState):
        # Test individual event actions
        @event(stop_propagation=True)
        def handle_stop_prop(self):
            pass

        @event(prevent_default=True)
        def handle_prevent_default(self):
            pass

        @event(throttle=500)
        def handle_throttle(self):
            pass

        @event(debounce=300)
        def handle_debounce(self):
            pass

        @event(temporal=True)
        def handle_temporal(self):
            pass

        # Test multiple event actions combined
        @event(stop_propagation=True, prevent_default=True, throttle=1000)
        def handle_multiple(self):
            pass

        # Test with background parameter (existing functionality)
        @event(background=True, temporal=True)
        async def handle_background_temporal(self):
            pass

        # Test no event actions (existing behavior)
        @event
        def handle_no_actions(self):
            pass

    # Test individual event actions are applied
    stop_prop_handler = MyTestState.handle_stop_prop
    assert isinstance(stop_prop_handler, EventHandler)
    assert stop_prop_handler.event_actions == {"stopPropagation": True}

    prevent_default_handler = MyTestState.handle_prevent_default
    assert prevent_default_handler.event_actions == {"preventDefault": True}

    throttle_handler = MyTestState.handle_throttle
    assert throttle_handler.event_actions == {"throttle": 500}

    debounce_handler = MyTestState.handle_debounce
    assert debounce_handler.event_actions == {"debounce": 300}

    temporal_handler = MyTestState.handle_temporal
    assert temporal_handler.event_actions == {"temporal": True}

    # Test multiple event actions are combined correctly
    multiple_handler = MyTestState.handle_multiple
    assert multiple_handler.event_actions == {
        "stopPropagation": True,
        "preventDefault": True,
        "throttle": 1000,
    }

    # Test background + event actions work together
    bg_temporal_handler = MyTestState.handle_background_temporal
    assert bg_temporal_handler.event_actions == {"temporal": True}
    assert hasattr(bg_temporal_handler.fn, BACKGROUND_TASK_MARKER)

    # Test no event actions (existing behavior preserved)
    no_actions_handler = MyTestState.handle_no_actions
    assert no_actions_handler.event_actions == {}


def test_event_decorator_actions_can_be_overridden():
    """Test that decorator event actions can still be overridden by chaining."""

    class MyTestState(BaseState):
        @event(throttle=500, stop_propagation=True)
        def handle_with_defaults(self):
            pass

    # Get the handler with default actions
    handler = MyTestState.handle_with_defaults
    assert handler.event_actions == {"throttle": 500, "stopPropagation": True}

    # Chain additional actions - should combine
    handler_with_prevent_default = handler.prevent_default
    assert handler_with_prevent_default.event_actions == {
        "throttle": 500,
        "stopPropagation": True,
        "preventDefault": True,
    }

    # Chain throttle with different value - should override
    handler_with_new_throttle = handler.throttle(1000)
    assert handler_with_new_throttle.event_actions == {
        "throttle": 1000,  # New value overrides default
        "stopPropagation": True,
    }

    # Original handler should be unchanged
    assert handler.event_actions == {"throttle": 500, "stopPropagation": True}


def test_event_decorator_with_none_values():
    """Test that None values in decorator don't create event actions."""

    class MyTestState(BaseState):
        @event(stop_propagation=None, prevent_default=None, throttle=None)
        def handle_all_none(self):
            pass

        @event(stop_propagation=True, prevent_default=None, throttle=500, debounce=None)
        def handle_mixed(self):
            pass

    # All None should result in no event actions
    all_none_handler = MyTestState.handle_all_none
    assert all_none_handler.event_actions == {}

    # Only non-None values should be included
    mixed_handler = MyTestState.handle_mixed
    assert mixed_handler.event_actions == {"stopPropagation": True, "throttle": 500}


def test_event_decorator_backward_compatibility():
    """Test that existing code without event action parameters continues to work."""

    class MyTestState(BaseState):
        @event
        def handle_old_style(self):
            pass

        @event(background=True)
        async def handle_old_background(self):
            pass

    # Old style without parameters should work unchanged
    old_handler = MyTestState.handle_old_style
    assert isinstance(old_handler, EventHandler)
    assert old_handler.event_actions == {}
    assert not hasattr(old_handler.fn, BACKGROUND_TASK_MARKER)

    # Old background parameter should work unchanged
    bg_handler = MyTestState.handle_old_background
    assert bg_handler.event_actions == {}
    assert hasattr(bg_handler.fn, BACKGROUND_TASK_MARKER)


def test_event_decorator_accepts_bound_method():
    """rx.event sets no attribute on what it decorates, so a bound method works."""

    class Obj:
        def method(self):
            pass

    event(Obj().method)  # pyright: ignore[reportCallIssue, reportArgumentType]


def test_event_var_in_rx_cond():
    """Test that EventVar and EventChainVar cannot be used in rx.cond()."""
    from reflex_components_core.core.cond import cond as rx_cond

    class S(BaseState):
        @event
        def s(self):
            pass

    handler_var = Var.create(S.s)
    with pytest.raises(TypeError) as err:
        rx_cond(handler_var, rx.text("True"), rx.text("False"))
    assert "Cannot convert" in str(err.value)
    assert "to bool" in str(err.value)

    def _args_spec() -> tuple:
        return ()

    chain_var = Var.create(
        EventChain(
            events=[S.s()],
            args_spec=_args_spec,
        )
    )
    with pytest.raises(TypeError) as err:
        rx_cond(chain_var, rx.text("True"), rx.text("False"))
    assert "Cannot convert" in str(err.value)
    assert "to bool" in str(err.value)


def test_event_chain_create_allows_plain_function_var():
    """Plain FunctionVars should be usable as frontend event handlers."""
    frontend_handler = rx.vars.FunctionStringVar.create(
        "(...args) => { setTimeout(() => console.log('Timeout reached!', args), 1000); }"
    )

    chain = EventChain.create(frontend_handler, args_spec=lambda: ())

    assert isinstance(chain, EventChain)
    assert len(chain.events) == 1
    chain_event = chain.events[0]
    assert isinstance(chain_event, Var)
    assert frontend_handler.equals(chain_event)


def test_event_chain_create_partials_function_var_with_non_empty_args_spec():
    """FunctionVars should receive trigger args as partial arguments."""
    frontend_handler = rx.vars.FunctionStringVar.create("(event) => console.log(event)")

    chain = EventChain.create(frontend_handler, args_spec=lambda e: [e])

    assert isinstance(chain, EventChain)
    assert len(chain.events) == 1
    chain_event = chain.events[0]
    assert isinstance(chain_event, Var)
    assert not frontend_handler.equals(chain_event)
    assert "(_e, ...args)" in str(chain_event)


def test_event_chain_create_lambda_returned_function_var_keeps_original_signature():
    """FunctionVars returned from lambdas should not be partially applied."""
    frontend_handler = rx.vars.FunctionStringVar.create("(event) => console.log(event)")

    def return_function_var(e: Var[Any]) -> Any:
        return frontend_handler

    chain = EventChain.create(
        cast(LambdaEventCallback[Any], return_function_var),
        args_spec=lambda e: [e],
    )

    assert isinstance(chain, EventChain)
    assert len(chain.events) == 1
    chain_event = chain.events[0]
    assert isinstance(chain_event, Var)
    assert frontend_handler.equals(chain_event)
    assert "(_e, ...args)" not in str(LiteralVar.create(chain))


def test_event_chain_create_lambda_allows_mixed_event_sequences():
    """Lambdas should be able to return mixed event sequences."""

    class MixedState(BaseState):
        @event
        def do_a_thing(self):
            pass

    log_after_timeout = make_timeout_logger()

    def return_mixed_events(e: Var[Any]) -> Any:
        return (MixedState.do_a_thing, log_after_timeout)

    chain = EventChain.create(
        cast(LambdaEventCallback[Any], return_mixed_events),
        args_spec=lambda e: [e],
    )
    rendered = str(LiteralVar.create(chain))

    assert isinstance(chain, EventChain)
    assert "addEvents(" in rendered
    assert "Timeout reached!" in rendered
    assert rendered.index("addEvents(") < rendered.index("Timeout reached!")


def test_event_chain_create_lambda_preserves_explicit_event_chain():
    """Explicit EventChains returned from lambdas should be preserved."""
    inner = EventChain.create(
        make_timeout_logger(),
        args_spec=lambda: (),
        event_actions={"preventDefault": True},
    )

    def return_explicit_chain(e: Var[Any]) -> Any:
        return inner

    chain = EventChain.create(
        cast(LambdaEventCallback[Any], return_explicit_chain),
        args_spec=lambda e: [e],
    )

    assert isinstance(chain, EventChain)
    assert len(chain.events) == 1
    chain_event = chain.events[0]
    assert isinstance(chain_event, Var)
    assert chain_event.equals(Var.create(inner))


def test_event_chain_create_lambda_allows_conditional_mixed_function_and_event():
    """Lambdas should allow rx.cond returning FunctionVar or EventSpec."""

    class MixedState(BaseState):
        @event
        def do_a_thing(self, value: str):
            pass

    log_after_timeout = make_timeout_logger()

    def return_conditional_mixed(v: Var[Any]) -> Any:
        return rx.cond(
            v == "foo",
            log_after_timeout.partial("Input was foo!"),
            MixedState.do_a_thing(v.to(str)),
        )

    chain = EventChain.create(
        cast(LambdaEventCallback[Any], return_conditional_mixed),
        args_spec=lambda e: [e],
    )
    rendered = str(LiteralVar.create(chain))

    assert isinstance(chain, EventChain)
    assert "Timeout reached!" in rendered
    assert "addEvents(" in rendered


def test_event_chain_mixed_dispatch_reaches_addevents_via_module_import():
    """The mixed function/event dispatcher must not emit a stale events hook.

    ``Imports.EVENTS`` no longer imports ``EventLoopContext``; the mixed
    dispatcher reaches the module-level ``addEvents`` instead. Emitting the
    legacy ``const [addEvents, connectErrors] = useContext(EventLoopContext)``
    hook here would render a component that throws ``ReferenceError:
    EventLoopContext is not defined``. State/event-loop providers ride along
    on ``app_wraps``.
    """

    class MixedState(BaseState):
        @event
        def do_a_thing(self, value: str):
            pass

    log_after_timeout = make_timeout_logger()

    def return_conditional_mixed(v: Var[Any]) -> Any:
        return rx.cond(
            v == "foo",
            log_after_timeout.partial("Input was foo!"),
            MixedState.do_a_thing(v.to(str)),
        )

    chain = EventChain.create(
        cast(LambdaEventCallback[Any], return_conditional_mixed),
        args_spec=lambda e: [e],
    )
    var_data = LiteralVar.create(chain)._get_all_var_data()
    assert var_data is not None

    hook_text = "\n".join(str(hook) for hook in var_data.hooks)
    assert "EventLoopContext" not in hook_text

    imported = {tag.tag for _lib, tags in var_data.imports for tag in tags}
    assert "addEvents" in imported

    assert {wrapper.tag for _, wrapper in var_data.app_wraps} >= {
        "StateProvider",
        "EventLoopProvider",
    }


def test_event_chain_create_lambda_rejects_non_union_callable_var():
    """Plain callable Vars should remain invalid event-lambda return values."""

    def return_plain_callable_var(_v: Var[Any]) -> Any:
        return Var(_js_expr="notAnEventLikeCallable", _var_type=Callable)

    with pytest.raises(EventHandlerValueError, match="Invalid event chain"):
        EventChain.create(
            cast(LambdaEventCallback[Any], return_plain_callable_var),
            args_spec=lambda e: [e],
        )


def test_event_chain_create_accepts_a_tuple_of_events():
    """A tuple of events binds into the same chain as a list of them."""
    events = (_handler_with_arg()(1), rx.console_log("logged"))

    from_tuple = EventChain.create(events, args_spec=lambda: ())
    from_list = EventChain.create(list(events), args_spec=lambda: ())

    assert str(LiteralVar.create(from_tuple)) == str(LiteralVar.create(from_list))


@pytest.mark.parametrize("sequence_type", [tuple, UserList])
def test_event_chain_create_lambda_returns_a_sequence_of_events(
    sequence_type: Callable[[list[Any]], Sequence[Any]],
):
    """A lambda returning any sequence of events binds like one returning a list."""
    events = [_handler_with_arg()(1), rx.console_log("logged")]

    from_sequence = EventChain.create(
        cast(LambdaEventCallback[()], lambda: sequence_type(events)),
        args_spec=lambda: (),
    )
    from_list = EventChain.create(
        cast(LambdaEventCallback[()], lambda: events), args_spec=lambda: ()
    )

    assert str(LiteralVar.create(from_sequence)) == str(LiteralVar.create(from_list))


def test_event_chain_create_wraps_plain_function_var_kwargs():
    """FunctionVars should compose with chain-level kwargs instead of bypassing wrapping."""
    frontend_handler = rx.vars.FunctionStringVar.create(
        "(...args) => { setTimeout(() => console.log('Timeout reached!', args), 1000); }"
    )

    chain = EventChain.create(
        frontend_handler,
        args_spec=lambda: (),
        event_actions={"preventDefault": True},
    )

    assert isinstance(chain, EventChain)
    assert len(chain.events) == 1
    chain_event = chain.events[0]
    assert isinstance(chain_event, Var)
    assert frontend_handler.equals(chain_event)
    assert chain.event_actions == {"preventDefault": True}


def test_event_chain_create_wraps_event_chain_typed_function_var_kwargs():
    """FunctionVars cast to EventChain should still compose with chain-level kwargs."""
    frontend_handler = make_timeout_logger()

    chain = EventChain.create(
        frontend_handler,
        args_spec=lambda: (),
        event_actions={"preventDefault": True},
    )

    assert isinstance(chain, EventChain)
    assert len(chain.events) == 1
    chain_event = chain.events[0]
    assert isinstance(chain_event, Var)
    assert frontend_handler.equals(chain_event)
    assert chain.event_actions == {"preventDefault": True}


def test_event_chain_create_warns_for_event_chain_var_kwargs():
    """Prebuilt EventChainVars should also warn when extra kwargs are ignored."""
    prebuilt_chain = Var.create(EventChain(events=[], args_spec=lambda: ()))

    with pytest.warns(UserWarning, match="ignored for EventChainVar values"):
        result = EventChain.create(
            prebuilt_chain,
            args_spec=lambda: (),
            event_actions={"preventDefault": True},
        )

    assert result is prebuilt_chain


def test_event_chain_create_allows_function_var_in_list():
    """FunctionVars should be allowed inside EventChain lists."""
    frontend_handler = make_timeout_logger()

    chain = EventChain.create([frontend_handler], args_spec=lambda: ())

    assert isinstance(chain, EventChain)
    assert len(chain.events) == 1
    chain_event = chain.events[0]
    assert isinstance(chain_event, Var)
    assert frontend_handler.equals(chain_event)


def test_button_accepts_mixed_event_handler_and_function_var():
    """Components should accept mixed backend/frontend event chains."""

    class MixedState(BaseState):
        @event
        def do_a_thing(self):
            pass

    log_after_timeout = make_timeout_logger()

    button = rx.button(
        "Do both",
        on_click=[MixedState.do_a_thing, log_after_timeout],
    )

    assert isinstance(button.event_triggers["on_click"], EventChain)


def test_event_chain_codegen_preserves_backend_event_actions_per_spec():
    """Backend-only chains should keep per-spec event actions separate."""

    class FastPathState(BaseState):
        @event
        def do_a_thing(self, value: str):
            pass

    chain = EventChain.create(
        [
            FastPathState.do_a_thing("first x 1000").debounce(1000),
            FastPathState.do_a_thing("second x 200").debounce(200),
        ],
        args_spec=lambda: (),
    )
    rendered = str(LiteralVar.create(chain))

    assert "applyEventActions(" not in rendered
    assert rendered.count("addEvents(") == 2
    assert rendered.count('["debounce"] : 1000') == 1
    assert rendered.count('["debounce"] : 200') == 1
    assert rendered.index("first x 1000") < rendered.index("second x 200")


def test_event_chain_codegen_keeps_chain_event_actions_for_backend_only_events():
    """Chain-level actions should still wrap backend-only event chains."""

    class FastPathState(BaseState):
        @event
        def do_a_thing(self, value: str):
            pass

    chain = EventChain.create(
        [
            FastPathState.do_a_thing("first x 1000").debounce(1000),
            FastPathState.do_a_thing("second x 200").debounce(200),
        ],
        args_spec=lambda: (),
        event_actions={"preventDefault": True},
    )
    rendered = str(LiteralVar.create(chain))

    assert "applyEventActions(" in rendered
    assert rendered.count("addEvents(") == 2
    assert rendered.count('["debounce"] : 1000') == 1
    assert rendered.count('["debounce"] : 200') == 1
    assert rendered.count('["preventDefault"] : true') == 1


def test_event_chain_codegen_keeps_apply_event_actions_for_function_vars():
    """Frontend handlers should keep the applyEventActions wrapper."""
    log_after_timeout = make_timeout_logger()

    chain = EventChain.create(
        log_after_timeout,
        args_spec=lambda: (),
        event_actions={"preventDefault": True},
    )
    rendered = str(LiteralVar.create(chain))

    assert "applyEventActions(" in rendered
    assert "Timeout reached!" in rendered


def test_event_chain_codegen_preserves_mixed_chain_order():
    """Mixed chains should keep backend and frontend work in the original order."""

    class MixedState(BaseState):
        @event
        def do_a_thing(self):
            pass

    log_after_timeout = make_timeout_logger()
    chain = EventChain.create(
        [MixedState.do_a_thing, log_after_timeout],
        args_spec=lambda: (),
        event_actions={"preventDefault": True},
    )
    rendered = str(LiteralVar.create(chain))

    assert "applyEventActions(" in rendered
    assert rendered.index("addEvents(") < rendered.index("Timeout reached!")


def test_decentralized_event_with_args():
    """Test the decentralized event."""

    class S(BaseState):
        field: Field[str] = field("")

    @event
    def e(s: S, arg: str):
        s.field = arg

    _ = rx.input(on_change=e("foo"))


def test_decentralized_event_no_args():
    """Test the decentralized event with no args."""

    class S(BaseState):
        field: Field[str] = field("")

    @event
    def e(s: S):
        s.field = "foo"

    _ = rx.input(on_change=e())
    _ = rx.input(on_change=e)


class GlobalState(BaseState):
    """Global state for testing decentralized events."""

    field: Field[str] = field("")


@event
def f(s: GlobalState, arg: str):
    s.field = arg


def test_decentralized_event_global_state():
    """Test the decentralized event with a global state."""
    _ = rx.input(on_change=f("foo"))
    _ = rx.input(on_change=f)


def test_arg_mismatch_warning_renders_brackets_verbatim(capsys, monkeypatch):
    """The arg-mismatch warning renders bracketed type names without escapes.

    The rich console sink prints records with markup disabled, so the message
    must not carry rich-markup escapes: the backslashes would print literally.
    """

    def handle_submit(form_data: dict[str, str]):
        pass

    handle_submit.__qualname__ = "handle_submit"

    monkeypatch.setenv(log._MANAGED_ENV_VAR, "true")
    monkeypatch.setattr(log, "_log_level", LogLevel.INFO)
    # A wide console so the long warning is not line-wrapped mid-assertion.
    monkeypatch.setattr(log, "_console", Console(highlight=False, width=1000))
    log.configure()
    try:
        call_event_handler(
            EventHandler(fn=handle_submit),
            (on_submit_event, on_submit_string_event),
            key="on_submit",
        )
        out, _ = capsys.readouterr()
    finally:
        log._reset()
    assert "expects (dict[str, typing.Any]) -> () but got (dict[str, str]) -> ()" in out
    assert "\\" not in out


def test_event_chain_cache_lives_on_the_registration_context(
    forked_registration_context: RegistrationContext,
):
    """Bound chains are shared per context and leave the handler stateless."""

    class ChainState(BaseState):
        @event
        def handler(self):
            pass

    def args_spec():
        return ()

    chain = EventChain.create(ChainState.handler, args_spec=args_spec, key="on_click")
    with forked_registration_context.fork():
        forked = EventChain.create(
            ChainState.handler, args_spec=args_spec, key="on_click"
        )
        assert forked is not chain
        assert (
            EventChain.create(ChainState.handler, args_spec=args_spec, key="on_click")
            is forked
        )
    assert (
        EventChain.create(ChainState.handler, args_spec=args_spec, key="on_click")
        is chain
    )

    def retains(value: Any) -> bool:
        if isinstance(value, dict):
            value = tuple(value.values())
        if isinstance(value, (tuple, list)):
            return any(retains(item) for item in value)
        return value is chain

    assert not any(retains(value) for value in vars(ChainState.handler).values())


def test_event_chain_create_shares_chains_bound_from_one_handler():
    """A handler bound to one trigger yields one chain for every call site."""

    class ChainState(BaseState):
        @event
        def handler(self):
            pass

    def args_spec():
        return ()

    chain = EventChain.create(ChainState.handler, args_spec=args_spec, key="on_click")
    assert isinstance(chain, EventChain)
    assert (
        EventChain.create(ChainState.handler, args_spec=args_spec, key="on_click")
        is chain
    )
    assert (
        EventChain.create(ChainState.handler, args_spec=args_spec, key="on_blur")
        is not chain
    )
    assert (
        EventChain.create(ChainState.handler, args_spec=lambda: (), key="on_click")
        is not chain
    )
    with_actions = EventChain.create(
        ChainState.handler, args_spec=args_spec, key="on_click", event_actions={"x": 1}
    )
    assert with_actions is not chain
    # The event_actions call above must not replace the cached chain.
    assert (
        EventChain.create(ChainState.handler, args_spec=args_spec, key="on_click")
        is chain
    )
    bound_chains = RegistrationContext.ensure_context()._bound_event_chains
    cached = len(bound_chains)
    assert (
        EventChain.create(
            ChainState.handler.prevent_default, args_spec=args_spec, key="on_click"
        )
        is not chain
    )
    assert len(bound_chains) == cached
    assert (
        EventChain.create([ChainState.handler], args_spec=args_spec, key="on_click")
        is not chain
    )


_BOUNDED_SPEC_ARG = TypeVar("_BOUNDED_SPEC_ARG", bound=Mapping[str, Any])
_CONSTRAINED_SPEC_ARG = TypeVar("_CONSTRAINED_SPEC_ARG", int, str)


@pytest.mark.parametrize(
    ("spec_arg", "annotation", "accepted"),
    [
        (_BOUNDED_SPEC_ARG, dict[str, str], True),
        (_BOUNDED_SPEC_ARG, list[str], False),
        (_BOUNDED_SPEC_ARG, FormData[str, str] | None, True),
        (_BOUNDED_SPEC_ARG, list[str] | None, False),
        (_CONSTRAINED_SPEC_ARG, int, True),
        (_CONSTRAINED_SPEC_ARG, str, True),
        (_CONSTRAINED_SPEC_ARG, float, False),
    ],
)
def test_generic_event_spec_arg_admits_callback_types(spec_arg, annotation, accepted):
    """A TypeVar spec arg accepts callback types within its bound or constraints."""

    def check():
        _check_event_args_subclass_of_callback(
            ["value"], [tuple[Var[spec_arg]]], {"value": annotation}
        )

    if accepted:
        check()
    else:
        with pytest.raises(EventHandlerArgTypeMismatchError):
            check()


@pytest.mark.parametrize(
    ("fallback_spec_arg", "warns"),
    [(_BOUNDED_SPEC_ARG, False), (dict[str, str], True)],
)
def test_generic_event_spec_fallback_is_not_reported(fallback_spec_arg, warns, caplog):
    """Matching a later generic spec is not reported as a mismatch with the first spec."""
    with caplog.at_level(logging.WARNING):
        _check_event_args_subclass_of_callback(
            ["value"],
            [tuple[Var[str]], tuple[Var[fallback_spec_arg]]],
            {"value": dict[str, str]},
        )
    assert ("intentionally ignored" in caplog.text) is warns


def test_event_sequence():
    """A single event is wrapped in a list, and a non-string sequence is kept."""

    def handler():
        pass

    spec = EventSpec(handler=EventHandler(fn=handler))
    events = [spec, spec]
    events_tuple = (spec, spec)
    events_user_list = UserList(events)

    assert event_sequence(spec) == [spec]
    assert event_sequence(handler) == [handler]
    assert event_sequence(events) is events
    assert event_sequence(events_tuple) is events_tuple
    assert event_sequence(events_user_list) is events_user_list
    assert event_sequence("abc") == ["abc"]
    assert event_sequence(b"ab") == [b"ab"]


def test_decentralized_event_actions_are_registered():
    """The registered handler of a decentralized event carries its event actions."""

    class S(BaseState):
        field: Field[str] = field("")

    @event(stop_propagation=True)
    def e(s: S):
        s.field = "foo"

    assert isinstance(e, EventHandler)
    registered = RegistrationContext.get().event_handlers[
        format.format_event_handler(e)
    ]
    assert registered.handler is e
    assert registered.handler.event_actions == {"stopPropagation": True}
    assert registered.states == (S,)


def test_rx_event_on_a_function_without_a_state_parameter_stays_a_function():
    """A plain function decorated with @rx.event warns and is not an event handler."""

    def ping(x: str) -> str:
        return x

    def summarize(items: list[int], label: str | None = None) -> int:
        return sum(items)

    before = set(RegistrationContext.get().event_handlers)

    with patch.object(console, "deprecate", wraps=console.deprecate) as mock_deprecate:
        decorated_ping = event(ping)  # pyright: ignore [reportCallIssue, reportArgumentType]
        decorated_summarize = event(stop_propagation=True)(summarize)  # pyright: ignore [reportCallIssue, reportArgumentType]

    assert [call.kwargs["feature_name"] for call in mock_deprecate.call_args_list] == [
        "@rx.event on a function without a state parameter"
    ] * 2
    assert decorated_ping is ping
    assert decorated_summarize is summarize
    assert ping.__name__ == "ping"
    assert ping("1") == "1"
    assert summarize([1, 2]) == 3
    assert set(RegistrationContext.get().event_handlers) == before


def test_event_handler_and_spec_expose_wrapped_function() -> None:
    """EventHandler and EventSpec expose the decorated function as __wrapped__."""

    class WrappedState(BaseState):
        @rx.event
        def handle(self, value: int):
            pass

    handler = WrappedState.handle
    assert isinstance(handler, EventHandler)
    assert handler.__wrapped__ is handler.fn
    assert handler.__wrapped__.__name__ == "handle"
    assert handler(1).__wrapped__ is handler.fn


def test_rx_event_on_a_non_state_class_method_still_calls_it() -> None:
    """@rx.event on a method of a class that is not a state warns and stays a method."""
    from unittest.mock import patch

    from reflex_base.utils import console

    with patch.object(console, "deprecate", wraps=console.deprecate) as mock_deprecate:

        class Helper:
            @rx.event  # pyright: ignore [reportCallIssue, reportArgumentType]
            def compute(self, x: int) -> int:
                return x * 2

    assert (
        mock_deprecate.call_args.kwargs["feature_name"]
        == "@rx.event on a method of a class that is not a state"
    )
    assert isinstance(Helper.compute, EventHandler)
    assert Helper().compute(3) == 6  # pyright: ignore [reportCallIssue]


@pytest.mark.parametrize(
    ("outer", "inner", "is_background", "event_actions"),
    [
        (event, event, False, {}),
        (event, event(background=True), True, {}),
        (event, event(throttle=300), False, {"throttle": 300}),
        (event(background=True), event, True, {}),
        (event(throttle=300), event, False, {"throttle": 300}),
        (event(), event, False, {}),
    ],
    ids=[
        "event/event",
        "event/event(background)",
        "event/event(throttle)",
        "event(background)/event",
        "event(throttle)/event",
        "event()/event",
    ],
)
async def test_repeated_rx_event_is_one_handler(
    outer: Callable, inner: Callable, is_background: bool, event_actions: dict
):
    """A second @rx.event on a method silently merges into one registered handler.

    Args:
        outer: The decorator applied last.
        inner: The decorator applied first.
        is_background: Whether the handler should be a background task.
        event_actions: The event actions the handler should carry.
    """
    from reflex.utils import console as state_console

    with (
        patch.object(console, "deprecate") as event_deprecate,
        patch.object(state_console, "deprecate") as state_deprecate,
    ):

        class RepeatedState(BaseState):
            @outer
            @inner
            async def handle(self, value: int) -> int:
                return value * 2

    event_deprecate.assert_not_called()
    state_deprecate.assert_not_called()
    handler = RepeatedState.__dict__["handle"]
    assert isinstance(handler, EventHandler)
    assert handler.state is RepeatedState
    assert RepeatedState.event_handlers["handle"] is handler
    assert format.format_event_handler(handler).endswith(".handle")
    assert handler.fn.__qualname__.endswith("RepeatedState.handle")
    assert handler.is_background is is_background
    assert handler.event_actions == event_actions
    assert await handler.fn(RepeatedState(), 3) == 6


def test_repeated_rx_event_merges_event_actions():
    """The outer @rx.event's options win where both decorators set one."""

    class MergedState(BaseState):
        @event(throttle=300, stop_propagation=True)
        @event(throttle=100, debounce=50)
        def handle(self):
            pass

    assert MergedState.handle.event_actions == {
        "throttle": 300,
        "stopPropagation": True,
        "debounce": 50,
    }


def test_repeated_rx_event_outer_false_and_zero_override():
    """An outer False or 0 turns off the inner decorator's action."""

    class OverrideState(BaseState):
        @event(prevent_default=False, temporal=False)
        @event(prevent_default=True, temporal=True, debounce=50)
        def handle(self):
            pass

        @event(throttle=0)
        @event(throttle=300)
        def throttled(self):
            pass

    assert OverrideState.handle.event_actions == {
        "preventDefault": False,
        "temporal": False,
        "debounce": 50,
    }
    assert OverrideState.throttled.event_actions == {"throttle": 0}


def test_repeated_rx_event_outer_false_overrides_background_and_supersedes():
    """An outer background=False or supersedes=False turns off the inner True."""

    class OverrideFlagsState(BaseState):
        @event(background=False, supersedes=False)
        @event(background=True, supersedes=True)
        async def handle(self):
            pass

    handler = OverrideFlagsState.__dict__["handle"]
    assert handler.is_background is False
    assert handler.supersedes is False


@pytest.mark.parametrize(
    "options", [{}, {"background": True}, {"throttle": 300}], ids=str
)
def test_rx_event_on_a_handler_of_another_state_raises(options: dict):
    """Decorating a handler bound to a state raises and leaves that handler as it is.

    Args:
        options: The options of the second decorator.
    """

    class OwnerState(BaseState):
        @event
        async def handle(self):
            pass

    with pytest.raises(TypeError, match="already an event handler"):

        class OtherState(BaseState):
            # Type-checks, but raises at runtime.
            alias = event(OwnerState.handle, **options)

    handler = OwnerState.__dict__["handle"]
    assert handler.is_background is False
    assert not hasattr(handler.fn, EVENT_ACTIONS_MARKER)


def test_rx_event_with_only_false_actions_has_no_actions():
    """A single @rx.event whose actions are all False or 0 carries none, as before."""

    class FalseState(BaseState):
        @event(prevent_default=False, temporal=False, throttle=0)
        def handle(self):
            pass

    assert FalseState.handle.event_actions == {}


def test_repeated_rx_event_on_a_mixin_is_copied_with_merged_actions():
    """A state copying a mixin's repeated @rx.event gets the merged actions."""

    class RepeatedMixin(BaseState, mixin=True):
        @event(stop_propagation=True)
        @event(background=True, throttle=100)
        async def work(self):
            pass

    class UsesRepeatedMixin(RepeatedMixin, BaseState):
        pass

    handler = UsesRepeatedMixin.event_handlers["work"]
    assert handler.state is UsesRepeatedMixin
    assert handler.fn is not RepeatedMixin.__dict__["work"].fn
    assert handler.is_background
    expected = {"throttle": 100, "stopPropagation": True}
    assert handler.event_actions == expected
    assert getattr(handler.fn, EVENT_ACTIONS_MARKER) == expected


def test_repeated_rx_event_on_a_decentralized_handler():
    """A second @rx.event on a decentralized handler re-registers it under its name."""

    class S(BaseState):
        field: Field[str] = field("")

    before = set(RegistrationContext.get().event_handlers)

    @event(stop_propagation=True)
    @event(throttle=300)
    def e(s: S):
        s.field = "foo"

    assert isinstance(e, EventHandler)
    name = format.format_event_handler(e)
    assert set(RegistrationContext.get().event_handlers) - before == {name}
    assert RegistrationContext.get().event_handlers[name].handler is e
    assert e.event_actions == {"throttle": 300, "stopPropagation": True}
    assert e.state is S
    assert S.event_handlers[e.fn.__name__] is e


def test_repeated_rx_event_on_a_decentralized_handler_in_main():
    """A repeated @rx.event on a handler of ``__main__`` is not taken for a private one.

    Registering it renames it to ``_main___<name>``, which the second
    decorator must not reject.
    """

    class S(BaseState):
        field: Field[str] = field("")

    def handle(s: S):
        s.field = "foo"

    handle.__module__ = "__main__"
    once = event(handle)  # pyright: ignore [reportArgumentType]
    assert once.fn.__name__.startswith("_main___")
    twice = event(stop_propagation=True)(once)

    assert isinstance(twice, EventHandler)
    assert twice.fn is once.fn
    assert twice.event_actions == {"stopPropagation": True}
    assert S.event_handlers[twice.fn.__name__] is twice
