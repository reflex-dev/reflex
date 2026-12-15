import json
import re
import subprocess
from collections.abc import Callable, Sequence
from typing import Any, cast

import pandas as pd
import pytest
from reflex_base.compiler.templates import _merge_state_hooks
from reflex_base.constants import Templates
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.event import EventChain
from reflex_base.utils.format import format_state_name
from reflex_base.vars.base import LiteralVar, Var
from reflex_base.vars.function import FunctionStringVar
from reflex_base.vars.sequence import ArrayVar
from reflex_components_dataeditor.dataeditor import DataEditor, GridSelection

import reflex as rx
from reflex.state import BaseState

_TEMPLATE_PATH = Templates.Dirs.WEB_TEMPLATE / "utils/helpers/dataeditor.js"


def _helpers_js() -> str:
    """Load the dataeditor.js helpers with the Glide import replaced by a stub.

    Returns:
        The helper module source.
    """
    return _TEMPLATE_PATH.read_text().replace(
        'import { GridCellKind } from "@glideapps/glide-data-grid";',
        'const GridCellKind = { Image: "image", Loading: "loading", Number: "number", Text: "text" };',
    )


def _run_node(script: str) -> Any:
    """Run a module script under node and parse the JSON it prints.

    Args:
        script: The script source.

    Returns:
        The parsed output.
    """
    result = subprocess.run(
        ["node", "--input-type=module", "--eval", script],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


def _create(**props) -> DataEditor:
    """Create a data editor and return the grid inside its sizing wrapper.

    Args:
        **props: The props of the data editor.

    Returns:
        The grid component.
    """
    return cast(DataEditor, DataEditor.create(**props).children[0])


def _prop(editor: DataEditor, name: str) -> str:
    """Render the grid and read one of its props.

    Args:
        editor: The grid component.
        name: The rendered name of the prop.

    Returns:
        The rendered value of the prop.
    """
    prefix = f"{name}:"
    rendered = next(p for p in editor.render()["props"] if p.startswith(prefix))
    return rendered.removeprefix(prefix)


def _set_prop(editor: DataEditor, name: str) -> Var:
    """Read a prop the grid was created with, without rendering it.

    Args:
        editor: The grid component.
        name: The name of the prop.

    Returns:
        The var assigned to the prop.
    """
    return dict(editor._iter_set_props())[name]


def _hooks(editor: DataEditor) -> list[str]:
    """Collect the hooks the grid renders, one state hook per state.

    Args:
        editor: The grid component.

    Returns:
        The hooks, in order.
    """
    return list(_merge_state_hooks(editor._get_all_hooks()))


def _react_imports(editor: DataEditor) -> set[str]:
    """Collect the names the grid imports from react.

    Args:
        editor: The grid component.

    Returns:
        The imported names.
    """
    return {imp.tag for imp in editor._get_all_imports().get("react", []) if imp.tag}


def _text_cell(value: str) -> dict:
    """Build the Glide text cell the helper renders for an editable value.

    Args:
        value: The cell value.

    Returns:
        The cell.
    """
    return {
        "kind": "text",
        "data": value,
        "displayData": value,
        "readonly": False,
        "allowOverlay": True,
    }


def test_dataeditor():
    editor_wrapper = DataEditor.create().render()
    editor = editor_wrapper["children"][0]
    assert editor_wrapper["name"] == '"div"'
    assert editor_wrapper["props"] == [
        'css:({ ["width"] : "100%", ["height"] : "100%" })'
    ]
    assert editor["name"] == "DataEditor"


def test_dataeditor_imports_image_overlay_stylesheet():
    """Include Glide's image-overlay carousel stylesheet."""
    editor = _create()
    imports = editor.add_imports()

    assert imports[""] == [
        "@glideapps/glide-data-grid/dist/index.css",
        "react-responsive-carousel/lib/styles/carousel.min.css",
    ]


def _border_expression(editor: DataEditor) -> str:
    """Run the generated border hook in isolation.

    Args:
        editor: The grid component.

    Returns:
        An expression evaluating the memoized border prop.
    """
    name = _prop(editor, "verticalBorder")
    (hook,) = [
        hook for hook in _hooks(editor) if hook.startswith(f"const {name} = useMemo(")
    ]
    return f"(() => {{ const useMemo = (compute) => compute(); {hook}; return {name}; }})()"


def test_dataeditor_vertical_border_any():
    """Reuse the adapter until the input mapping changes."""
    editor = _create(vertical_border=Var(_js_expr="borders", _var_type=Any))
    name = _prop(editor, "verticalBorder")
    (hook,) = [
        hook for hook in _hooks(editor) if hook.startswith(f"const {name} = useMemo(")
    ]
    assert _run_node(
        f"""
let last, result;
function useMemo(compute, [dep]) {{
  if (dep !== last) {{
    last = dep;
    result = compute();
  }}
  return result;
}}
function render(borders) {{ {hook}; return {name}; }}
const borders = {{ 0: false }};
const first = render(borders);
console.log(JSON.stringify([first(0), first === render(borders), render({{0:true}})(0)]));
"""
    ) == [False, True, True]


def test_dataeditor_vertical_border_mapping():
    """Compile a per-column vertical border mapping to Glide's callback."""
    editor = _create(vertical_border={0: False, 2: True})
    assert any(
        hook.startswith(
            f'const {state_context} = useStateContext("{GridState.get_full_name()}",'
        )
        and "show_border" + FIELD_MARKER in hook
        for hook in _hooks(editor)
    )
    callback = _border_expression(editor)

    assert _run_node(
        f"const callback = {callback}; "
        "console.log(JSON.stringify([callback(0), callback(1), callback(2)]));"
    ) == [False, True, True]


def test_dataeditor_vertical_border_boolean_remains_unchanged():
    """Keep the boolean form that toggles borders for every column."""
    editor = _create(vertical_border=False)

    assert _prop(editor, "verticalBorder") == "false"


def test_dataeditor_vertical_border_callback_remains_unchanged():
    """Forward an existing frontend callback directly to Glide."""
    editor = _create(vertical_border=FunctionStringVar.create("verticalBorder"))

    assert (
        _run_node(
            f"const verticalBorder = () => true; console.log({_border_expression(editor)} === verticalBorder);"
        )
        is True
    )


def test_dataeditor_vertical_border_state_mapping_uses_callback():
    """Read a state-backed mapping from Glide's per-column callback."""
    editor = _create(
        vertical_border=Var(_js_expr="verticalBorders", _var_type=dict[int, bool])
    )

    callback = _border_expression(editor)
    assert _run_node(
        "const verticalBorders = { 0: false }; "
        f"const callback = {callback}; "
        "console.log(JSON.stringify([callback(0), callback(1)]));"
    ) == [False, True]


def test_dataeditor_vertical_border_mapping_contains_state_values():
    """Compile nested state values and keep their state subscription."""

    class GridState(BaseState):
        show_border: bool = False

    editor = _create(vertical_border={0: GridState.show_border})

    state_context = format_state_name(GridState.get_full_name())
    assert (
        f'const {state_context} = useStateContext("{GridState.get_full_name()}", '
        f'["show_border{FIELD_MARKER}"])'
    ) in _hooks(editor)
    state_values = json.dumps({"show_border" + FIELD_MARKER: False})
    callback = _border_expression(editor)
    assert _run_node(
        f"const {state_context} = {state_values}; const callback = {callback}; "
        "console.log(JSON.stringify([callback(0), callback(1)]));"
    ) == [False, True]


@pytest.mark.parametrize("use_callback", [False, True], ids=["boolean", "callback"])
def test_dataeditor_conditional_vertical_border(use_callback: bool):
    """Adapt the mapping branch and pass through Glide's native prop types.

    Args:
        use_callback: Whether the other branch uses a callback in place of a boolean.
    """

    class GridState(BaseState):
        per_column: bool = False

    native_border = (
        Var(_js_expr="nativeBorder", _var_type=Callable[[int], bool])
        if use_callback
        else True
    )
    border = rx.cond(GridState.per_column, {0: False}, native_border)
    editor = _create(vertical_border=border)

    state_context = format_state_name(GridState.get_full_name())
    rendered = _border_expression(editor)
    assert _run_node(
        f"""
const nativeBorder = (col) => col === 0;
function resolveBorder(perColumn) {{
  const {state_context} = {{ {json.dumps("per_column" + FIELD_MARKER)}: perColumn }};
  return {rendered};
}}
const mappedBorder = resolveBorder(true);
const native = resolveBorder(false);
console.log(JSON.stringify([
  [mappedBorder(0), mappedBorder(1)],
  typeof native === "function" ? [native === nativeBorder, native(1)] : native,
]));
"""
    ) == [[False, True], [True, False] if use_callback else True]


def test_dataeditor_template_formats_image_cells():
    """Format image values as Glide image cells."""
    test_script = f"""{_helpers_js()}
console.log(JSON.stringify([
  formatCell("single", {{ type: "image" }}),
  formatCell(["first", "second"], {{ type: "image", editable: false }}),
  formatCell("", {{ type: "image" }}),
  formatCell("marker", {{ type: "str" }}),
]));
"""

    assert _run_node(test_script) == [
        {
            "kind": "image",
            "data": ["single"],
            "allowAdd": False,
            "readonly": False,
            "allowOverlay": True,
        },
        {
            "kind": "image",
            "data": ["first", "second"],
            "allowAdd": False,
            "readonly": True,
            "allowOverlay": True,
        },
        {
            "kind": "image",
            "data": [],
            "allowAdd": False,
            "readonly": False,
            "allowOverlay": True,
        },
        _text_cell("marker"),
    ]


def test_dataeditor_literal_columns_defaults():
    """A literal column gets the default id, type and overlay icon.

    An explicit value wins, a column with an id needs no title, and the column
    dicts passed in are not modified.
    """
    columns = [
        "Name",
        {"title": "Age", "type": "int"},
        {"title": "Birth", "id": "date"},
        {"id": "city", "type": "str"},
    ]
    passed = [dict(col) if isinstance(col, dict) else col for col in columns]

    editor = _create(columns=columns)

    assert _prop(editor, "columns") == str(
        LiteralVar.create([
            {"title": "Name", "id": "name", "type": "str"},
            {"type": "int", "overlayIcon": None, "title": "Age", "id": "age"},
            {"type": "str", "overlayIcon": None, "title": "Birth", "id": "date"},
            {"type": "str", "overlayIcon": None, "id": "city"},
        ])
    )
    assert columns == passed


def test_dataeditor_literal_columns_with_a_var_get_defaults_at_render_time():
    """A var among literal columns gets its defaults through the same mapping."""
    extra = Var(_js_expr="state.extra")

    editor = _create(columns=[{"title": "Name"}, extra])

    columns = _prop(editor, "columns")
    assert re.fullmatch(r"columns_\w+", columns)
    (memo_hook,) = [hook for hook in _hooks(editor) if "useMemo" in hook]
    assert memo_hook.startswith(f"const {columns} = useMemo(() => ([")
    assert "state.extra]).map(" in memo_hook
    assert memo_hook.endswith(", [state.extra])")


def test_dataeditor_literal_columns_reject_unknown_type():
    """A column is a title, a dict or a var."""
    with pytest.raises(ValueError, match="unexpected type"):
        DataEditor.create(columns=cast(Any, [1]))


def test_dataeditor_literal_columns_reject_dataframe():
    """A dataframe already names its columns."""
    data: Any = pd.DataFrame({"Name": ["Alice"]})
    with pytest.raises(ValueError, match="pandas dataframe"):
        DataEditor.create(columns=[{"title": "Name"}], data=data)


def test_dataeditor_get_cell_content_is_not_configurable(caplog):
    """A user-provided cell callback is discarded with a warning."""
    editor = _create(get_cell_content="mine")

    assert re.fullmatch(r"getData_\w+", str(_set_prop(editor, "get_cell_content")))
    assert "get_cell_content is not user configurable" in caplog.text


def test_dataeditor_cell_content_callback():
    """The cell callback is a useCallback settled at create time.

    Literal columns and data are constants, so it has no dependencies.
    """
    editor = _create(columns=["Name"], data=[["Alice"]])
    callback = str(_set_prop(editor, "get_cell_content"))

    assert re.fullmatch(r"getData_\w+", callback)
    assert _prop(editor, "getCellContent") == callback
    assert _hooks(editor) == [
        (
            f"const {callback} = useCallback(([col, row]) => formatDataEditorCells("
            f"col, row, {_prop(editor, 'columns')}, {_prop(editor, 'data')}), [])"
        )
    ]
    assert _react_imports(editor) == {"useCallback"}
    helper_imports = editor._get_all_imports()["$/utils/helpers/dataeditor.js"]
    assert [imp.tag for imp in helper_imports] == ["formatDataEditorCells"]


def test_dataeditor_cell_content_callback_depends_on_state_data():
    """State-backed data is a dependency of the cell callback."""

    class DataState(BaseState):
        data: list[list[str]] = [["Alice"]]

    editor = _create(columns=["Name"], data=DataState.data)

    (hook,) = [hook for hook in _hooks(editor) if "useCallback" in hook]
    assert hook.endswith(f", [{DataState.data!s}])")


def test_dataeditor_reactive_columns():
    """State-backed columns get the defaults in a useMemo keyed on them.

    The cell callback then depends on the memoized list, and the columns prop
    still tracks the state field it comes from.
    """

    class GridState(BaseState):
        columns: list[dict[str, str]] = [{"title": "Name"}]
        data: list[list[str]] = [["Alice"]]

    editor = _create(columns=GridState.columns, data=GridState.data)
    columns = _prop(editor, "columns")
    callback = str(_set_prop(editor, "get_cell_content"))

    assert re.fullmatch(r"columns_\w+", columns)
    state_var_data = cast(Var, GridState.columns)._get_all_var_data()
    assert state_var_data is not None
    state_name = GridState.get_full_name()
    assert _hooks(editor) == [
        (
            f"const {format_state_name(state_name)} = useStateContext("
            f'"{state_name}", ["data{FIELD_MARKER}", "columns{FIELD_MARKER}"])'
        ),
        (
            f"const {columns} = useMemo(() => ({GridState.columns!s}).map("
            '(col) => typeof col === "string" ? { title: col, id: col.toLowerCase(), type: "str" } '
            ': { type: "str", id: (col.title ?? "").toLowerCase(), ...col }), '
            f"[{GridState.columns!s}])"
        ),
        (
            f"const {callback} = useCallback(([col, row]) => formatDataEditorCells("
            f"col, row, {columns}, {GridState.data!s}), [{columns}, {GridState.data!s}])"
        ),
    ]
    columns_var_data = _set_prop(editor, "columns")._get_all_var_data()
    assert columns_var_data is not None
    assert columns_var_data.field_dependencies == state_var_data.field_dependencies
    assert (
        dict(state_var_data.imports).items() <= dict(columns_var_data.imports).items()
    )
    assert _react_imports(editor) == {"useMemo", "useCallback"}


def test_dataeditor_hooks_depend_on_vars_inside_literals():
    """A memo prop or loop var inside a literal has no var data but can change."""
    value = Var(_js_expr="value")

    editor = _create(columns=["Name"], data=[[value]])

    (hook,) = [hook for hook in _hooks(editor) if "useCallback" in hook]
    assert hook.endswith(", [value])")


def test_dataeditor_hooks_depend_on_the_vars_behind_derived_props():
    """Derived columns and data render to a fresh value on every evaluation.

    The hooks depend on the state vars they read instead, and not on the
    predicate, which reads nothing but its parameter.
    """

    class TableState(BaseState):
        columns: list[dict[str, str]] = [{"title": "rank"}, {"title": "name"}]
        data: list[list[str]] = [["1", "Alice"]]

    editor = _create(
        columns=cast(ArrayVar, TableState.columns).filter(
            lambda col: col["title"].to(str).startswith("r")
        ),
        data=cast(ArrayVar, TableState.data)[1:],
    )
    columns = _prop(editor, "columns")

    memo_hook, callback_hook = [
        hook for hook in _hooks(editor) if "useMemo" in hook or "useCallback" in hook
    ]
    assert ".filter(" in memo_hook
    assert memo_hook.endswith(f", [{TableState.columns!s}])")
    assert callback_hook.endswith(f", [{columns}, {TableState.data!s}])")


def test_dataeditor_reactive_columns_accept_titles():
    """State-backed columns may be titles; the mapping makes them column dicts."""

    class TitleState(BaseState):
        titles: list[str] = ["Email"]

    editor = _create(columns=TitleState.titles, data=[["alice@example.com"]])

    assert re.fullmatch(r"columns_\w+", _prop(editor, "columns"))
    assert _set_prop(editor, "columns")._var_type == Sequence[dict[str, Any]]


def test_dataeditor_reactive_columns_literal_var_is_constant():
    """A literal var has nothing to memoize on, so the mapping runs once."""
    editor = _create(columns=LiteralVar.create([{"title": "Name"}]))

    (hook,) = [hook for hook in _hooks(editor) if "useMemo" in hook]
    assert hook.endswith(", [])")


def test_dataeditor_reactive_columns_render_cells():
    """Run the generated hooks with the real helper.

    The memoized list carries the defaults: an untyped column renders a text
    cell, the default id finds the value in a dict row, an explicit id or type
    wins, and a column may be just its title.
    """
    editor = _create(
        columns=Var(_js_expr="state.columns"), data=Var(_js_expr="state.data"), rows=2
    )
    columns = _prop(editor, "columns")
    callback = str(_set_prop(editor, "get_cell_content"))
    hooks = "\n".join(_hooks(editor))

    test_script = f"""{_helpers_js()}
const useMemo = (compute) => compute();
const useCallback = (callback) => callback;
const state = {{
  columns: [
    {{ title: "Name" }},
    {{ title: "Age", type: "int" }},
    {{ title: "Birth", id: "date" }},
    "Email",
  ],
  data: [
    {{ name: "Alice", age: 30, date: "1990", email: "alice@example.com" }},
    ["Bob", 25, "1991", "bob@example.com"],
  ],
}};
{hooks}
console.log(JSON.stringify([
  structuredClone({columns}),
  {callback}([0, 0]),
  {callback}([1, 0]),
  {callback}([2, 0]),
  {callback}([3, 0]),
  {callback}([2, 1]),
  {callback}([3, 1]),
  {callback}([0, 2]),
]));
"""

    assert _run_node(test_script) == [
        [
            {"type": "str", "id": "name", "title": "Name"},
            {"type": "int", "id": "age", "title": "Age"},
            {"type": "str", "id": "date", "title": "Birth"},
            {"type": "str", "id": "email", "title": "Email"},
        ],
        _text_cell("Alice"),
        {
            "kind": "number",
            "data": 30,
            "displayData": "30",
            "readonly": False,
            "allowOverlay": True,
        },
        _text_cell("1990"),
        _text_cell("alice@example.com"),
        _text_cell("1991"),
        _text_cell("bob@example.com"),
        {"kind": "loading"},
    ]


def _on_delete_chain(handler: Any) -> EventChain | Var:
    """Bind a delete handler to the on_delete trigger as a prebuilt chain.

    Args:
        handler: The event handler.

    Returns:
        The event chain.
    """
    return EventChain.create(
        handler, args_spec=DataEditor.get_event_triggers()["on_delete"], key="on_delete"
    )


@pytest.mark.parametrize(
    ("make_on_delete", "calls"),
    [
        pytest.param(lambda handler: handler, 1, id="handler"),
        pytest.param(lambda handler: [handler, handler], 2, id="list"),
        pytest.param(_on_delete_chain, 1, id="EventChain"),
        pytest.param(
            lambda handler: LiteralVar.create(_on_delete_chain(handler)),
            1,
            id="LiteralEventChainVar",
        ),
        pytest.param(
            lambda handler: Var(_js_expr="onDeleteCallback", _var_type=EventChain),
            1,
            id="EventChain-var",
        ),
    ],
)
def test_dataeditor_on_delete_lets_the_grid_delete(make_on_delete, calls: int):
    """The onDelete callback queues the event and returns true for Glide.

    Glide reads the return value of onDelete synchronously and treats any value
    other than a boolean or undefined, such as the promise that addEvents
    returns, as the selection to delete.

    Args:
        make_on_delete: Builds the on_delete value from the delete handler.
        calls: How many times the handler is queued.
    """

    class DeleteState(BaseState):
        @rx.event
        def delete(self, selection: GridSelection):
            pass

    editor = _create(
        columns=["Name"],
        data=[["Alice"]],
        on_delete=make_on_delete(DeleteState.delete),
    )
    name = f"{DeleteState.get_full_name()}.delete"
    selection = {
        "current": {
            "cell": [0, 1],
            "range": {"x": 0, "y": 1, "width": 1, "height": 1},
            "rangeStack": [],
        },
        "columns": {"items": []},
        "rows": {"items": []},
    }
    test_script = f"""
const queued = [];
const ReflexEvent = (name, payload) => ({{ name, payload }});
const addEvents = (events, args) => {{
  queued.push({{ events, args }});
  return Promise.resolve();
}};
// The JS callback that the EventChain-typed Var names.
const onDeleteCallback = (selection) =>
  addEvents([ReflexEvent("{name}", {{ selection }})], [selection], {{}});
const onDelete = {_prop(editor, "onDelete")};
const selection = {json.dumps(selection)};
console.log(JSON.stringify({{ result: onDelete(selection), queued }}));
"""

    assert _run_node(test_script) == {
        "result": True,
        "queued": [
            {
                "events": [{"name": name, "payload": {"selection": selection}}],
                "args": [selection],
            }
        ]
        * calls,
    }
