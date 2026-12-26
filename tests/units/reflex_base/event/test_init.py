"""Tests for trigger-argument placeholders, the event chains built on them, and event specs."""

import functools
from collections.abc import Callable
from typing import Any, cast

import pytest
from reflex_base.client_state import client_state
from reflex_base.event import (
    EventArgVar,
    EventChain,
    EventHandler,
    EventSpec,
    JavascriptPointerEvent,
    LambdaEventCallback,
    _BrowserCallSpec,
    blur_focus,
    call_event_fn,
    call_event_handler,
    event_arg_placeholder,
    event_args_signature,
    no_args_event_spec,
    parse_args_spec,
    passthrough_event_spec,
    pointer_event_spec,
    set_focus,
    set_value,
)
from reflex_base.utils import format
from reflex_base.utils.exceptions import EventFnArgMismatchError, EventHandlerValueError
from reflex_base.utils.types import Unset
from reflex_base.vars.base import LiteralVar, Var
from reflex_base.vars.number import NumberVar
from reflex_base.vars.object import ObjectVar

import reflex as rx


def test_parse_args_spec_hands_out_positioned_placeholders() -> None:
    """Each argument is a placeholder that knows the trigger's full signature."""
    placeholders, _annotations = parse_args_spec(passthrough_event_spec(int, str))
    args = [event_arg_placeholder(placeholder) for placeholder in placeholders]
    assert all(isinstance(arg, EventArgVar) for arg in args)
    assert [arg._js_expr for arg in args] == ["_ev_0", "_ev_1"]  # pyright: ignore [reportOptionalMemberAccess]
    assert all(arg._signature == ("_ev_0", "_ev_1") for arg in args)  # pyright: ignore [reportOptionalMemberAccess]
    # The caller holds the typed cast, which is still recognized as the placeholder.
    assert placeholders[0]._var_type is int


def test_event_args_signature_covers_every_argument_up_to_the_last_read() -> None:
    """The declaration follows the trigger's order and includes skipped leading args."""
    placeholders, _annotations = parse_args_spec(passthrough_event_spec(int, int))
    first, second = (cast("NumberVar", placeholder) for placeholder in placeholders)
    assert event_args_signature(second - first) == ("_ev_0", "_ev_1")
    assert event_args_signature(second) == ("_ev_0", "_ev_1")
    assert event_args_signature(first + 1) == ("_ev_0",)
    assert event_args_signature(Var.create(42)) == ()
    assert event_args_signature(Var("_ev_0")) == ()


def test_event_args_signature_looks_through_a_function_body() -> None:
    """A function value is searched through its body, not treated as a leaf."""
    from reflex_base.vars.function import ArgsFunctionOperationBuilder

    (arg,), _annotations = parse_args_spec(passthrough_event_spec(int))
    prev = cast("NumberVar", Var("prev", _var_type=int).guess_type())
    updater = ArgsFunctionOperationBuilder.create(
        args_names=("prev",), return_expr=prev + cast("NumberVar", arg)
    )
    assert event_args_signature(updater) == ("_ev_0",)


def test_event_args_signature_reaches_into_a_nested_lambda() -> None:
    """A placeholder closed over by a nested function is found whatever its body reads."""
    from reflex_base.vars.function import ArgsFunctionOperationBuilder

    (arg,), _annotations = parse_args_spec(passthrough_event_spec(int))
    # One leaf of the body reads the parameter by text, which makes
    # ``get_leaf_vars`` keep the whole function as one opaque leaf.
    field = cast("NumberVar", Var("item.count", _var_type=int).guess_type())
    nested = ArgsFunctionOperationBuilder.create(
        args_names=("item",), return_expr=field + cast("NumberVar", arg)
    )
    assert event_args_signature(nested) == ("_ev_0",)


@pytest.mark.parametrize(
    ("func", "qualname"), [(set_focus, "_set_focus"), (blur_focus, "_blur_focus")]
)
def test_focus_id_built_from_a_var(
    func: Callable[[str | Var[str]], EventSpec], qualname: str
):
    """An id built from a Var is sent as the id it evaluates to.

    Regression for reflex-dev/reflex#7838: the Var was dropped from the ref
    name, so every row of an ``rx.foreach`` named the same ref. The id is sent
    as ``id``, apart from the ``ref`` name of a registered ref, so it cannot be
    taken for one spelled the same.

    Args:
        func: The event function.
        qualname: The sig qual name passed to JS.
    """
    item = Var(_js_expr="item").to(str)
    assert (
        format.format_event(func(f"row-{item}"))
        == f'ReflexEvent("{qualname}", {{id:("row-"+item)}})'
    )
    assert format.format_event(func(item)) == f'ReflexEvent("{qualname}", {{id:item}})'


def test_set_value_id_built_from_a_var():
    """An id built from a Var is sent as the id it evaluates to."""
    item = Var(_js_expr="item").to(str)
    assert (
        format.format_event(set_value(f"row-{item}", item))
        == 'ReflexEvent("_set_value", {id:("row-"+item),value:item})'
    )
    assert (
        format.format_event(set_value(item, ""))
        == 'ReflexEvent("_set_value", {id:item,value:""})'
    )


def test_cond_between_function_and_none_is_a_no_op_when_false() -> None:
    """A `None` branch of a cond around a client state setter is skipped, not called."""
    flag = client_state("", name="flag")
    chain = Var.create(
        EventChain.create(
            [rx.cond(Var.create(False), flag.set("x"), None)],
            args_spec=no_args_event_spec,
        )
    )
    assert (
        str(chain)
        == '((...args) => ((false ? (() => (flagRxClientStateSet("x"))) : null)?.(...args)))'
    )


def test_cond_between_function_and_none_inside_lambda_is_a_no_op_when_false() -> None:
    """The same cond returned from a lambda gets the optional call too."""
    flag = client_state("", name="flag")
    chain = Var.create(
        EventChain.create(
            cast(
                "LambdaEventCallback[Any]",
                lambda v: rx.cond(v == "go", flag.set(v), None),
            ),
            args_spec=passthrough_event_spec(str),
        )
    )
    assert (
        str(chain)
        == '((_ev_0) => (((_ev_0?.valueOf?.() === "go"?.valueOf?.()) ? ((_ev_0) => (flagRxClientStateSet(_ev_0))) : null)?.(_ev_0)))'
    )


def test_script_events_keep_their_timeout_off_the_wire():
    """A script event's timeout stays on the spec: neither its payload nor its compiled trigger has it."""
    specs = cast(
        "list[_BrowserCallSpec]",
        [
            rx.call_script("1", timeout=5),
            rx.call_function("() => 1", timeout=None),
            rx.run_script("2", timeout=1.5),
        ],
    )
    assert [(spec._to_event().payload, spec.timeout) for spec in specs] == [
        ({"javascript_code": "1", "callback": None}, 5),
        ({"function": "() => 1", "callback": None}, None),
        ({"function": "(() => 2)", "callback": None}, 1.5),
    ]
    assert str(LiteralVar.create(specs[0])) == (
        '(ReflexEvent("_call_script", ({ ["javascript_code"] : "1", '
        '["callback"] : null }), ({  })))'
    )
    assert isinstance(cast("_BrowserCallSpec", rx.call_script("1")).timeout, Unset)


def test_copies_of_a_script_event_keep_its_timeout():
    """A copy with new args or event actions is still awaitable with the same timeout."""
    spec = cast("_BrowserCallSpec", rx.call_script("1", timeout=5))
    copies = [
        spec.with_args(spec.args),
        spec.add_args(),
        spec.stop_propagation,
        spec.debounce(10),
    ]
    assert [(type(copy), copy.timeout) for copy in copies] == [
        (_BrowserCallSpec, 5)
    ] * 4


@pytest.mark.parametrize(
    "timeout", [0, -5, float("inf"), float("nan"), True, "30"], ids=repr
)
@pytest.mark.parametrize("script", [rx.call_script, rx.call_function, rx.run_script])
def test_script_events_reject_a_timeout_that_is_not_positive_seconds(
    script: Any, timeout: Any
):
    """A call's timeout follows the rule of browser_call_timeout, checked as the event is built.

    Args:
        script: The function building the script event.
        timeout: The invalid timeout.
    """
    with pytest.raises(EventHandlerValueError) as err:
        script("1", timeout=timeout)
    assert str(err.value) == (
        f"timeout is {timeout!r}, but awaited browser calls need a positive, "
        "finite number of seconds to wait for a result. Set timeout to a number "
        "of seconds such as 30, or to None to wait without a limit."
    )


def test_call_event_fn_passes_every_trigger_argument_to_varargs() -> None:
    """A callable taking ``*args`` gets all of a trigger's arguments, however many.

    ``*args`` is not a required argument, so a trigger with none is valid too.
    """
    received: list[tuple[str, ...]] = []

    def record(*args: Var) -> EventSpec:
        """Record the arguments a trigger passes.

        Args:
            *args: The trigger's arguments.

        Returns:
            A no-op event.
        """
        received.append(tuple(str(arg) for arg in args))
        return rx.noop()

    def no_args() -> list[Var]:
        """Provide no arguments, as a trigger like on_mount does.

        Returns:
            No arguments.
        """
        return []

    call_event_fn(record, no_args, key="on_mount")
    call_event_fn(record, lambda a, b: [a, b], key="on_resize")
    assert received == [(), ("_a", "_b")]


def test_call_event_fn_passes_only_positional_arguments() -> None:
    """Keyword-only and ``**kwargs`` parameters take none of the trigger's arguments."""
    received: list[tuple[str, ...]] = []

    def record_kwargs(key: Var, **kwargs: Any) -> EventSpec:
        """Record the positional argument, and the names of any keyword arguments.

        Args:
            key: The first argument.
            **kwargs: Keyword arguments, which a trigger never passes.

        Returns:
            A no-op event.
        """
        received.append((str(key), *kwargs))
        return rx.noop()

    def record_keyword_only(key: Var, *, flag: int = 1) -> EventSpec:
        """Record the positional argument and the keyword-only one, left at its default.

        Args:
            key: The first argument.
            flag: A keyword-only argument, which a trigger never passes.

        Returns:
            A no-op event.
        """
        received.append((str(key), str(flag)))
        return rx.noop()

    call_event_fn(record_kwargs, lambda a, b: [a, b], key="on_key_down")
    call_event_fn(record_keyword_only, lambda a, b: [a, b], key="on_key_down")
    assert received == [("_a",), ("_a", "1")]


class KeywordOnlyState(rx.State):
    """A state whose handler takes a keyword-only argument no trigger passes."""

    def handle(self, value: str, *, required: str):
        """Take the trigger's value and an argument it never sends.

        Args:
            value: The trigger's value.
            required: An argument no trigger passes.
        """


def test_a_required_keyword_only_parameter_of_a_handler_still_counts_as_required() -> (
    None
):
    """An event handler's arguments are sent by name, so the trigger must supply it."""
    with pytest.raises(EventFnArgMismatchError) as error:
        call_event_handler(
            cast(EventHandler, KeywordOnlyState.handle),
            lambda value: [value],
            key="on_change",
        )

    assert str(error.value) == (
        "Event on_change only provides 1 arguments, but "
        "KeywordOnlyState.handle requires at least 2 arguments to be passed to "
        "the event handler.\nSee https://reflex.dev/docs/events/event-arguments/"
    )


class VarargsState(rx.State):
    """A state whose handler takes ``*args`` before a keyword-only argument."""

    def handle(self, value: str, *args: str, required: str):
        """Take the trigger's values by the names of the named parameters.

        Args:
            value: The trigger's first value.
            *args: Takes no value: a handler's arguments are sent by name.
            required: The trigger's second value.
        """


def test_a_handler_gets_the_trigger_arguments_by_its_named_parameters() -> None:
    """``*args`` has no name to send a value by, so the next parameter gets it.

    That holds whether the trigger passes every value or the handler has some
    bound already.
    """
    handle = cast(EventHandler, VarargsState.handle)
    every = call_event_handler(handle, lambda a, b: [a, b], key="on_key_down")
    partly = call_event_handler(handle("v"), lambda a: [a], key="on_change")

    assert [
        [(str(name), str(value)) for name, value in spec.args]
        for spec in (every, partly)
    ] == [
        [("value", "_a"), ("required", "_b")],
        [("value", '"v"'), ("required", "_a")],
    ]


class SelfInVarargsState(rx.State):
    """A state whose handler takes its state in ``*args``."""

    def handle(*args, required: str):  # pyright: ignore[reportSelfClsParameterName]
        """Take the trigger's value by the name of the one named parameter.

        Args:
            *args: Takes the state.
            required: The trigger's value.
        """


def test_a_handler_taking_its_state_in_varargs_gets_the_trigger_argument() -> None:
    """The state is the first parameter, ``*args`` here, not the first named one."""
    spec = call_event_handler(
        cast(EventHandler, SelfInVarargsState.handle),
        lambda value: [value],
        key="on_change",
    )

    assert [(str(name), str(value)) for name, value in spec.args] == [
        ("required", "_value")
    ]


def test_a_callable_with_a_required_keyword_only_parameter_is_rejected() -> None:
    """A callable gets the trigger's arguments by position, so it never gets one.

    It is rejected however many arguments the trigger provides.
    """

    def record(value: Var, *, required: str) -> EventSpec:
        """Take a required keyword-only argument, which no trigger can pass.

        Args:
            value: The first argument.
            required: A keyword-only argument without a default.

        Returns:
            A no-op event.
        """
        return rx.noop()

    with pytest.raises(EventFnArgMismatchError) as error:
        call_event_fn(record, lambda a, b: [a, b], key="on_change")

    assert str(error.value) == (
        f"Event on_change cannot pass the keyword-only argument 'required' of "
        f"{record}: a function given to an event trigger gets the trigger's "
        "arguments by position only. Give 'required' a default value, or move it "
        "before the `*` so it takes one of the trigger's arguments.\n"
        "See https://reflex.dev/docs/events/event-arguments/"
    )


def _with_db(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Supply a handler's ``db`` argument, as a decorator below ``@rx.event`` can.

    Args:
        fn: The handler function, taking ``db``.

    Returns:
        The wrapper, which takes any keyword.
    """

    @functools.wraps(fn)
    def wrapper(self: Any, **kwargs: Any) -> Any:
        return fn(self, db="db", **kwargs)

    return wrapper


@_with_db
def _handler_given_its_db(self: Any, db: str, count: int):
    """Take a ``db`` that the decorator supplies."""


def _positional_only(self: Any, a: int = 1, /, **kwargs: Any):
    """Accept a keyword even if it shares a positional-only name."""


def _keyword_only(self: Any, *, a: int, b: int = 0):
    """Take keyword-only arguments."""


def _with_kwargs(self: Any, a: int, **kwargs: Any):
    """Take any keyword besides ``a``."""


def _state_by_position_only(self: Any, /, **kwargs: Any):
    """Take any keyword, ``self`` too, as the state is passed by position."""


def _varargs(*args: Any, b: int):
    """Take the state in ``args``."""


@pytest.mark.parametrize(
    ("fn", "payload"),
    [
        (lambda self, a, b=1: None, {"a": 1}),
        (_keyword_only, {"a": 1}),
        (_positional_only, {"a": 1}),
        (_with_kwargs, {"a": 1, "extra": 2}),
        (_state_by_position_only, {"self": 1}),
        (_varargs, {"b": 1}),
        (_handler_given_its_db, {"count": 1}),
    ],
)
def test_payload_signature_accepts_valid_calls(
    fn: Callable[..., Any],
    payload: dict[str, int],
):
    """The processor binds valid calls to the wrapper that receives them.

    Args:
        fn: The registered handler function.
        payload: A valid payload for the function.
    """
    EventHandler(fn=fn)._payload_signature.bind(None, **payload)
    fn(None, **payload)


class ForwardingState(rx.State):
    """A state whose handlers forward a callback and receive its result."""

    def save(self, prefix: str, result: str):
        """Take a bound prefix and the result the callback supplies.

        Args:
            prefix: The bound prefix.
            result: The result supplied when the callback runs.
        """

    def relay(self, callback: rx.event.EventCallback[str]):
        """Take a callback to forward.

        Args:
            callback: The callback to forward.
        """


def test_an_uncalled_handler_passed_as_an_argument_is_a_partial_event() -> None:
    """The handler is sent with no arguments bound, as if it had been called."""
    relay = cast(EventHandler, ForwardingState.relay)
    save = cast(EventHandler, ForwardingState.save)

    assert [(str(name), str(value)) for name, value in relay(save).args] == [
        (
            "callback",
            f'(ReflexEvent("{format.format_event_handler(save)}", ({{  }}), ({{  }})))',
        )
    ]


def test_a_handler_bound_by_keyword_gets_the_trigger_argument_by_name() -> None:
    """The trigger's value fills the parameter left unbound, not the bound one."""
    save = cast(EventHandler, ForwardingState.save)
    spec = call_event_handler(save(result="r"), lambda value: [value], key="on_change")

    assert [(str(name), str(value)) for name, value in spec.args] == [
        ("result", '"r"'),
        ("prefix", "_value"),
    ]


def test_pointer_event_spec_passes_the_click_count() -> None:
    """A click handler can tell the second click of a double click from a single click."""
    (info,) = pointer_event_spec(Var("_e").to(ObjectVar, JavascriptPointerEvent))
    assert str(info) == (
        '({ ["button"] : _e?.["button"], ["buttons"] : _e?.["buttons"], '
        '["client_x"] : _e?.["clientX"], ["client_y"] : _e?.["clientY"], '
        '["alt_key"] : _e?.["altKey"], ["ctrl_key"] : _e?.["ctrlKey"], '
        '["meta_key"] : _e?.["metaKey"], ["shift_key"] : _e?.["shiftKey"], '
        '["detail"] : _e?.["detail"] })'
    )
