"""Tests for reflex_components_ui.js."""

from pathlib import Path

import pytest
from reflex_base.vars.base import Var
from reflex_components_ui import js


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
        "(context) => { const change = createChange(context); "
        'return { rate: (value, event) => (change("value", value, { event: event })) }; }'
    )
    assert js.imports_of(function) == {"@ui-sdk/core": ["createChange"]}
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
    assert str(function) == (
        "(event, el) => { "
        "const modified = ((event.ctrlKey || event.metaKey) || event.altKey); "
        "const star = (modified ? undefined : "
        "roving.items().find((item) => ((item.key === event.key)))); "
        "if (star) { event.preventDefault(); roving.focus(star.key); "
        'change("value", Number(star.key), { reason: "list-navigation" }); '
        "return undefined; } "
        "const moved = roving.keydown(event, el); "
        'if (moved) { announce("moved"); } else { announce("stayed"); } }'
    )
    assert js.imports_of(function) == {"@ui-sdk/core": ["announce"]}
    assert str(js.function(lambda x: js.do(x.focus()))) == "(x) => { x.focus(); }"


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

    def branches():
        js.const("x", 1)
        js.if_(True, lambda: js.const("x", 2))

    # A branch is a block of its own, which may declare a name again.
    assert str(js.function(branches)) == (
        "() => { const x = 1; if (true) { const x = 2; return x; } }"
    )


def test_module():
    """An export of a module is imported where it is used, by its name in camel case."""
    module = js.Module("@ui-sdk/core")
    assert js.imports_of(module.create_change(module.definePrimitive)) == {
        "@ui-sdk/core": ["createChange", "definePrimitive"]
    }
    assert str(module.entry("number").step_by) == "stepBy"
    assert js.imports_of(module.entry("number").step_by) == {
        "@ui-sdk/core/number": ["stepBy"]
    }
    with pytest.raises(AttributeError):
        module._private
    with pytest.raises(AttributeError):
        js.undefined._private


def test_app_module(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    primitive_files: dict[str, object],
):
    """A module of the app ships with the modules it imports by a relative path.

    Its path is relative to the Python file that names it; a package it
    imports is the app's to install.
    """
    monkeypatch.chdir(tmp_path)
    (tmp_path / "dj" / "js" / "lib").mkdir(parents=True)
    knob = (
        'import { decibels } from "./lib/format.js";\n'
        'import { stepBy } from "@ui-sdk/core/number";\n'
        "export const gainText = (value) => decibels(value);\n"
    )
    fmt = (
        "export { clamp } from '../clamp.js';\n"
        "export const decibels = (value) => `${value} dB`;\n"
        'export const later = () => import("./later.js");\n'
    )
    (tmp_path / "dj" / "js" / "knob.js").write_text(knob)
    (tmp_path / "dj" / "js" / "lib" / "format.js").write_text(fmt)
    (tmp_path / "dj" / "js" / "clamp.js").write_text("export const clamp = 1;\n")
    (tmp_path / "dj" / "js" / "lib" / "later.js").write_text("export {};\n")
    page = tmp_path / "dj" / "components.py"
    page.write_text(
        "from reflex_components_ui import js\nknob = js.module('js/knob.js')\n"
    )
    namespace: dict[str, object] = {}
    exec(compile(page.read_text(), str(page), "exec"), namespace)
    module = namespace["knob"]
    assert module == js.Module("$/reflex-ui/modules/dj/js/knob.js")
    assert js.imports_of(module.gain_text) == {  # pyright: ignore[reportAttributeAccessIssue]
        "$/reflex-ui/modules/dj/js/knob.js": ["gainText"]
    }
    assert {path: write() for path, write in primitive_files.items()} == {  # pyright: ignore[reportCallIssue, reportAttributeAccessIssue]
        "reflex-ui/modules/dj/js/knob.js": knob,
        "reflex-ui/modules/dj/js/lib/format.js": fmt,
        "reflex-ui/modules/dj/js/clamp.js": "export const clamp = 1;\n",
        "reflex-ui/modules/dj/js/lib/later.js": "export {};\n",
    }


def test_app_module_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A module that is missing, or outside the app, is an error."""
    (tmp_path / "app").mkdir()
    monkeypatch.chdir(tmp_path / "app")
    with pytest.raises(js.JSError) as error:
        js.module(tmp_path / "app" / "missing.js")
    assert (
        str(error.value)
        == f"rx.ui.js.module: no file {tmp_path / 'app' / 'missing.js'}."
    )
    (tmp_path / "outside.js").write_text("export {};\n")
    with pytest.raises(js.JSError) as error:
        js.module(tmp_path / "outside.js")
    assert str(error.value) == (
        f"rx.ui.js.module: {tmp_path / 'outside.js'} is outside the app's "
        f"directory {tmp_path / 'app'}: move it into the app."
    )
