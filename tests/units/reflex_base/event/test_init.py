"""Tests for the event specs and argument placeholders of ``reflex_base.event``."""

from collections.abc import Callable
from typing import cast

import pytest
from reflex_base.event import (
    EventArgVar,
    EventSpec,
    blur_focus,
    event_arg_placeholder,
    event_args_signature,
    parse_args_spec,
    passthrough_event_spec,
    set_focus,
    set_value,
)
from reflex_base.utils import format
from reflex_base.vars.base import Var
from reflex_base.vars.number import NumberVar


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
