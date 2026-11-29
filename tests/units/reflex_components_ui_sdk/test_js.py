"""Tests for reflex_components_ui_sdk.js."""

import pytest
from reflex_base.vars.base import Var
from reflex_components_ui_sdk import js


def test_expressions():
    """Reading, calling and comparing an expression writes the JavaScript of it."""
    state, part = js.Expr(_js_expr="state"), js.Expr(_js_expr="part")
    assert str(part.api.roving.tab_index(state, part)) == (
        "part.api.roving.tabIndex(state, part)"
    )
    assert str(state["to"]) == 'state["to"]'
    assert (
        str(js.number(part.key) <= state.value) == "(Number(part.key) <= state.value)"
    )
    assert str((state.a == 1) & ~state.b | (state.c != "x")) == (
        '(((state.a === 1) && !state.b) || (state.c !== "x"))'
    )
    assert str(state.a + 1 - state.b) == "((state.a + 1) - state.b)"
    assert str((state.a < 1) & (state.a > 0) & (state.a >= 0)) == (
        "(((state.a < 1) && (state.a > 0)) && (state.a >= 0))"
    )
    assert str(js.cond(state.on, "")) == '(state.on ? "" : undefined)'
    assert str(js.coalesce(state.value, state.default_value, 0)) == (
        "(state.value ?? state.defaultValue ?? 0)"
    )
    assert str(js.string(state.on)) == "String(state.on)"
    assert str(js.raw("new Date()")) == "new Date()"
    assert hash(state.on) == hash("state.on")


def test_values():
    """A Python value is written as JavaScript, a key in snake case in camel case."""
    assert js.to_js({
        "default_value": None,
        "aria-checked": True,
        "list": [1, 2.5, "x", False],
        "empty": {},
        "var": Var(_js_expr="x"),
    }) == (
        '{ defaultValue: null, "aria-checked": true, list: [1, 2.5, "x", false], '
        "empty: {}, var: x }"
    )
    with pytest.raises(js.JSError) as error:
        js.to_js({1, 2})
    assert str(error.value) == "Cannot write set {1, 2} as JavaScript."


def test_call():
    """Keyword arguments of a call are one more argument, an object."""
    change = js.Expr(_js_expr="change")
    assert str(change("value", 3, reason="item-press", event=None)) == (
        'change("value", 3, { reason: "item-press", event: null })'
    )
    assert str(change()) == "change()"


def test_function():
    """A Python function is called once and written as an arrow function."""
    core = js.Module("@ui-sdk/core")

    def api(context):
        change = js.const("change", core.createChange(context))
        return {"rate": lambda value, event: change("value", value, event=event)}

    function = js.function(api)
    assert str(function) == (
        "(context) => { const change = createChange(context); "
        'return { rate: (value, event) => (change("value", value, { event: event })) }; }'
    )
    assert js.imports_of(function) == {"@ui-sdk/core": ["createChange"]}
    assert str(js.function(lambda: {"a": 1})) == "() => ({ a: 1 })"
    assert js.imports_of(js.function(lambda: 1)) == {}


def test_function_errors():
    """A function with variadic parameters, or a constant out of place, is an error."""
    with pytest.raises(js.JSError) as error:
        js.function(lambda *args: args)
    assert str(error.value) == (
        "test_function_errors.<locals>.<lambda>: parameter args must be "
        "positional: a JavaScript function takes its arguments in order."
    )
    with pytest.raises(js.JSError) as error:
        js.const("x", 1)
    assert str(error.value) == (
        "js.const('x'): a constant belongs to a function of a primitive."
    )

    def twice():
        js.const("x", 1)
        return js.const("x", 2)

    with pytest.raises(js.JSError) as error:
        js.function(twice)
    assert str(error.value) == "js.const('x'): the function declares x already."


def test_module():
    """An export of a module is imported where it is used."""
    module = js.Module("@ui-sdk/core")
    assert js.imports_of(module.createChange(module.definePrimitive)) == {
        "@ui-sdk/core": ["createChange", "definePrimitive"]
    }
    with pytest.raises(AttributeError):
        module._private
    with pytest.raises(AttributeError):
        js.undefined._private
