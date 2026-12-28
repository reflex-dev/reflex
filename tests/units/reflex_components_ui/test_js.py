"""Tests for reflex_components_ui.js."""

import importlib.util
import itertools
from pathlib import Path

import pytest
from reflex_base.vars.base import Var
from reflex_base.vars.function import FunctionVar
from reflex_components_ui import js
from reflex_components_ui.plugin import UIPlugin

import reflex as rx

from .bound import bound

CORE = "@ui-sdk/core"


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
    assert str(state.a * 2 / state.b % 3) == "(((state.a * 2) / state.b) % 3)"
    assert str(1 + state.a) == "(1 + state.a)"
    assert str(100 - state.a) == "(100 - state.a)"
    assert str(2.7 * state.a) == "(2.7 * state.a)"
    assert str(1 / state.a) == "(1 / state.a)"
    assert str(-state.a) == "(-state.a)"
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
        change = js.const("change", core.create_change(context))
        return {"rate": lambda value, event: change("value", value, event=event)}

    function = js.function(api)
    assert str(function) == (
        f"(context) => {{ const change = {bound(CORE, 'createChange')}(context); "
        'return { rate: (value, event) => (change("value", value, { event: event })) }; }'
    )
    assert js.imports_of(function) == {
        CORE: [f"createChange as {bound(CORE, 'createChange')}"]
    }
    assert str(js.function(lambda: {"a": 1})) == "() => ({ a: 1 })"
    assert str(js.function(lambda: None)) == "() => {}"
    assert js.imports_of(js.function(lambda: 1)) == {}


def test_statements():
    """A function longer than one expression: statements, branches and early returns.

    This is UI SDK's "Add a Key": a number key picks its star, any other key
    goes on to roving focus.
    """
    core = js.Module("@ui-sdk/core")

    def keydown(event, el):
        roving, change = js.Expr(_js_expr="roving"), js.Expr(_js_expr="change")
        modified = js.const("modified", event.ctrl_key | event.meta_key | event.alt_key)
        star = js.const(
            "star",
            js.cond(
                modified,
                js.undefined,
                roving.items().find(lambda item: item.key == event.key),
            ),
        )

        def jump():
            js.do(
                event.prevent_default(),
                roving.focus(star.key),
                change("value", js.number(star.key), reason="list-navigation"),
            )
            return js.undefined

        js.if_(star, jump)
        moved = js.const("moved", roving.keydown(event, el))
        js.if_(
            moved,
            lambda: js.do(core.announce("moved")),
            lambda: js.do(core.announce("stayed")),
        )

    function = js.function(keydown)
    announce = bound(CORE, "announce")
    assert str(function) == (
        "(event, el) => { "
        "const modified = ((event.ctrlKey || event.metaKey) || event.altKey); "
        "const star = (modified ? undefined : "
        "roving.items().find((item) => ((item.key === event.key)))); "
        "if (star) { event.preventDefault(); roving.focus(star.key); "
        'change("value", Number(star.key), { reason: "list-navigation" }); '
        "return undefined; } "
        "const moved = roving.keydown(event, el); "
        f'if (moved) {{ {announce}("moved"); }} else {{ {announce}("stayed"); }} }}'
    )
    assert js.imports_of(function) == {CORE: [f"announce as {announce}"]}
    assert str(js.function(lambda x: js.do(x.focus()))) == "(x) => { x.focus(); }"


def test_a_name_javascript_reserves_is_bound_with_a_dollar():
    """A parameter or a constant named as a word JavaScript reserves still parses.

    ``$`` is in no Python name, so the name it ends is no other parameter's.
    """

    def handler(new, this, value):
        """Read a parameter of each kind into a constant and a nested function.

        Args:
            new: A parameter named as a word JavaScript reserves.
            this: Another such parameter, which the nested function reads.
            value: A parameter named as no such word.

        Returns:
            The nested function, whose own ``new`` is bound apart from the outer one.
        """
        default = js.const("default", new.value)
        return js.function(lambda new: [new, this, value, default])

    assert str(js.function(handler)) == (
        "(new$, this$, value) => { const default$ = new$.value; "
        "return (new$$1) => ([new$$1, this$, value, default$]); }"
    )


def test_a_nested_function_binds_its_names_apart_from_the_enclosing_ones():
    """A name a function or a block binds is not bound again inside it, so it can still be read there."""

    def outer(value):
        """Return functions binding the names this one binds, which read them.

        Args:
            value: A parameter the nested functions bind again.

        Returns:
            The nested functions.
        """
        total = js.const("total", value + 1)

        def inner(value, total):
            """Bind the outer names again, and once more in a branch and a function.

            Args:
                value: A parameter named as the outer one.
                total: A parameter named as the outer constant.

            Returns:
                A function binding ``value`` a third time.
            """
            js.if_(value, lambda: js.const("value", value + total))
            return js.function(lambda value: [outer_value, value, total, outer_total])

        outer_value, outer_total = value, total
        return [js.function(lambda value: outer_value + value), js.function(inner)]

    assert str(js.function(outer)) == (
        "(value) => { const total = (value + 1); "
        "return [(value$1) => ((value + value$1)), "
        "(value$1, total$1) => { if (value$1) { const value$2 = (value$1 + total$1); return value$2; } "
        "return (value$2) => ([value, value$2, total$1, total]); }]; }"
    )


def test_statement_errors():
    """A statement outside a function being written, or a name declared twice, is an error."""
    with pytest.raises(js.JSError) as error:
        js.function(lambda *args: args)
    assert str(error.value) == (
        "test_statement_errors.<locals>.<lambda>: parameter args must be "
        "positional: a JavaScript function takes its arguments in order."
    )
    for statement, name in (
        (lambda: js.const("x", 1), "js.const('x')"),
        (lambda: js.do(1), "js.do"),
        (lambda: js.if_(1, lambda: None), "js.if_"),
    ):
        with pytest.raises(js.JSError) as error:
            statement()
        assert str(error.value) == (
            f"{name}: a statement belongs to a function of a primitive."
        )

    def twice():
        js.const("x", 1)
        return js.const("x", 2)

    with pytest.raises(js.JSError) as error:
        js.function(twice)
    assert str(error.value) == "js.const('x'): the function declares x already."

    # A parameter is declared too, under the name its function binds it to.
    for fn, name in (
        (lambda x: js.const("x", 1), "x"),
        (lambda new: js.const("new", 1), "new"),
        (lambda new: js.const("new$", 1), "new$"),
    ):
        with pytest.raises(js.JSError) as error:
            js.function(fn)
        assert str(error.value) == (
            f"js.const({name!r}): the function declares {name} already."
        )

    def branches():
        js.const("x", 1)
        js.if_(True, lambda: js.const("x", 2))

    # A branch is a block of its own, which may declare a name again: it binds
    # it apart, so the value it declares can read the enclosing one.
    assert str(js.function(branches)) == (
        "() => { const x = 1; if (true) { const x$1 = 2; return x$1; } }"
    )


def test_module():
    """An export of a module is imported where it is used, by its name in camel case."""
    module = js.Module(CORE)
    assert js.imports_of(module.create_change(module.definePrimitive)) == {
        CORE: [
            f"createChange as {bound(CORE, 'createChange')}",
            f"definePrimitive as {bound(CORE, 'definePrimitive')}",
        ]
    }
    step_by = bound("@ui-sdk/core/number", "stepBy")
    assert str(module.entry("number").step_by) == step_by
    assert js.imports_of(module.entry("number").step_by) == {
        "@ui-sdk/core/number": [f"stepBy as {step_by}"]
    }
    with pytest.raises(AttributeError):
        module._private
    with pytest.raises(AttributeError):
        js.undefined._private


def test_an_export_is_bound_to_a_name_unique_to_its_module():
    """A default export, and one name two modules export, import without a clash.

    The name is the same for a module named with the version a page installs.
    """
    helpers = js.Module("$/public/js/helpers.js")
    core, tree = js.Module("@ui-sdk/core"), js.Module("@ui-sdk/core/tree")
    call = helpers.default(core.create_tree_collection, tree.create_tree_collection)
    default = bound("$/public/js/helpers.js", "default")
    root = bound(CORE, "createTreeCollection")
    entry = bound("@ui-sdk/core/tree", "createTreeCollection")
    assert str(call) == f"{default}({root}, {entry})"
    assert js.imports_of(call) == {
        "$/public/js/helpers.js": [f"default as {default}"],
        "@ui-sdk/core": [f"createTreeCollection as {root}"],
        "@ui-sdk/core/tree": [f"createTreeCollection as {entry}"],
    }
    assert str(rx.ui.core.create_tree_collection) == root


def test_app_module(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A module of the app is linked with the modules beside it, and read by its exports."""
    package = tmp_path / "dj"
    (package / "js" / "lib").mkdir(parents=True)
    (package / "js" / "knob.js").write_text(
        'import { decibels } from "./lib/format.js";\n'
        "export const gainText = (value) => decibels(value);\n"
    )
    (package / "js" / "lib" / "format.js").write_text(
        "export const decibels = (value) => `${value} dB`;\n"
    )
    (package / "components.py").write_text(
        "import reflex as rx\n\nKNOB = rx.ui.js.module('js/knob.js')\n"
    )
    app = tmp_path / "app"
    app.mkdir()
    monkeypatch.chdir(app)
    spec = importlib.util.spec_from_file_location(
        "dj.components", package / "components.py"
    )
    assert spec is not None
    assert spec.loader is not None
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)

    specifier = "$/public/external/dj/components/js/knob.js"
    assert js.Module(specifier) == loaded.KNOB
    assert js.imports_of(loaded.KNOB.gain_text) == {
        specifier: [f"gainText as {bound(specifier, 'gainText')}"]
    }
    linked = app / "assets" / "external" / "dj" / "components"
    assert sorted(
        path.relative_to(linked).as_posix()
        for path in linked.rglob("*")
        if path.is_file()
    ) == ["js/knob.js", "js/lib/format.js"]


def test_once(monkeypatch: pytest.MonkeyPatch):
    """A value made once per element is a state of React, each with a name of its own.

    A value made from another declares it first, and a page that reads either
    imports what they are made of at the version rx.ui pins.
    """
    monkeypatch.setattr(js, "_ONCE", itertools.count(1))
    slider = rx.ui.core.entry("slider")
    controller = js.once(slider.create_slider_controller())

    def wheel(el):
        listener = js.const(
            "listener",
            lambda event: js.do(controller.set_value(3, reason="wheel")),
        )
        js.do(el.add_event_listener("wheel", listener, passive=False))
        return lambda: js.do(el.remove_event_listener("wheel", listener))

    ref = js.once(wheel)
    controller_of = bound("@ui-sdk/core/slider", "createSliderController")
    assert str(controller) == "rx_once_1"
    assert str(ref) == "rx_once_2"
    data = ref._get_all_var_data()
    assert data is not None
    assert list(data.hooks) == [
        f"const [rx_once_1] = useState(() => ({controller_of}()));",
        (
            "const [rx_once_2] = useState(() => ((el) => { "
            'const listener = (event) => { rx_once_1.setValue(3, { reason: "wheel" }); }; '
            'el.addEventListener("wheel", listener, { passive: false }); '
            'return () => { el.removeEventListener("wheel", listener); }; }));'
        ),
    ]
    assert {
        specifier: sorted(str(tag.tag) for tag in tags)
        for specifier, tags in data.imports
    } == {
        "@ui-sdk/core@0.1.0-beta.17/slider": ["createSliderController"],
        "react": ["useState"],
    }
    # A module of a primitive imports it as installed.
    assert js.imports_of(ref) == {
        "@ui-sdk/core/slider": [f"createSliderController as {controller_of}"],
        "react": ["useState"],
    }


def test_chain_reads_from_the_whole_value():
    """A property, an index or a call reads from the whole value before it."""
    one, negative = js.to_expr(1), js.to_expr(-1.5)
    assert isinstance(one, js.Expr)
    assert isinstance(negative, js.Expr)
    assert str(one.to_fixed(2)) == "(1).toFixed(2)"
    assert str(negative["x"]) == '(-1.5)["x"]'
    assert str((~js.raw("v")).length) == "(!v).length"
    assert str(js.raw("options").default_value["a"](1)) == (
        'options.defaultValue["a"](1)'
    )


def test_negate_a_negative():
    """Negating a value that starts with a minus never writes a decrement."""
    negative = js.to_expr(-1)
    assert isinstance(negative, js.Expr)
    assert str(-negative) == "(-(-1))"
    assert str(-js.raw("-x")) == "(-(-x))"
    minus_x = -js.raw("x")
    assert str(minus_x) == "(-x)"
    assert str(-minus_x) == "(-(-x))"


def test_once_object(monkeypatch: pytest.MonkeyPatch):
    """An object made once is returned as an object, not read as the arrow's body."""
    monkeypatch.setattr(js, "_ONCE", itertools.count(1))
    data = js.once({"x": 1, "y": 2})._get_all_var_data()
    assert data is not None
    assert list(data.hooks) == ["const [rx_once_1] = useState(() => ({ x: 1, y: 2 }));"]


def test_a_function_is_an_event_handler(
    ui_plugin: UIPlugin, monkeypatch: pytest.MonkeyPatch, primitive_files: dict
):
    """A function written in Python is a handler of a trigger, which calls a value made once.

    The trigger calls it with what its event spec passes, so a knob's double
    click resets it through the controller of the same element.
    """
    monkeypatch.setattr(js, "_ONCE", itertools.count(1))
    knob = rx.ui.primitives.slider.create_parts(root="div", thumb="div")
    controller = js.once(rx.ui.core.entry("slider").create_slider_controller())
    reset = js.function(lambda event: js.do(controller.set_value(50, reason="reset")))
    assert isinstance(reset, FunctionVar)
    root = knob.root(knob.thumb(), controller=controller, on_double_click=reset)
    assert root.render()["props"] == [
        "controller:rx_once_1",
        (
            "onDoubleClick:((_e) => (((...args) => (((event) => { "
            'rx_once_1.setValue(50, { reason: "reset" }); })'
            '(({ ["button"] : _e?.["button"], ["buttons"] : _e?.["buttons"], '
            '["client_x"] : _e?.["clientX"], ["client_y"] : _e?.["clientY"], '
            '["alt_key"] : _e?.["altKey"], ["ctrl_key"] : _e?.["ctrlKey"], '
            '["meta_key"] : _e?.["metaKey"], ["shift_key"] : _e?.["shiftKey"], '
            '["detail"] : _e?.["detail"] }), ...args)))(_e)))'
        ),
    ]


def test_a_handler_reads_reflexs_event_data_by_its_keys():
    """Reflex's event data has snake-case keys: an item reads one as written, an attribute in camel case."""
    reset = js.function(lambda event: js.cond(event["shift_key"], 0, event.shift_key))
    assert str(reset) == '(event) => ((event["shift_key"] ? 0 : event.shiftKey))'
