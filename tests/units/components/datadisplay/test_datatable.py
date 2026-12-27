import datetime

import pandas as pd
import pytest
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.utils.exceptions import UntypedComputedVarError
from reflex_base.utils.serializers import serialize, serialize_dataframe
from reflex_components_gridjs.datatable import DataTable

import reflex as rx
from reflex.utils import types


@pytest.mark.parametrize(
    ("data_table_state", "expected"),
    [
        pytest.param(
            {
                "data": pd.DataFrame(
                    [["foo", "bar"], ["foo1", "bar1"]],
                    columns=["column1", "column2"],  # pyright: ignore [reportArgumentType]
                )
            },
            "data",
        ),
        pytest.param({"data": ["foo", "bar"]}, ""),
        pytest.param({"data": [["foo", "bar"], ["foo1", "bar1"]]}, ""),
    ],
    indirect=["data_table_state"],
)
def test_validate_data_table(data_table_state: rx.State, expected):
    """Test the str/render function.

    Args:
        data_table_state: The state fixture.
        expected: expected var name.

    """
    if not types.is_dataframe(data_table_state.data._var_type):  # pyright: ignore[reportAttributeAccessIssue]
        data_table_component = DataTable.create(
            data=data_table_state.data,  # pyright: ignore[reportAttributeAccessIssue]
            columns=data_table_state.columns,  # pyright: ignore[reportAttributeAccessIssue]
        )
    else:
        data_table_component = DataTable.create(data=data_table_state.data)  # pyright: ignore[reportAttributeAccessIssue]

    data_table_dict = data_table_component.render()

    # prefix expected with state name
    state_name = data_table_state.get_name()
    expected_columns = (
        f"{state_name}.{expected}{FIELD_MARKER}.columns"
        if expected
        else state_name + ".columns" + FIELD_MARKER
    )
    expected_data = (
        f"{state_name}.{expected}{FIELD_MARKER}.data"
        if expected
        else state_name + ".data" + FIELD_MARKER
    )

    assert data_table_dict["props"] == [
        "columns:" + expected_columns,
        "data:" + expected_data,
    ]


@pytest.mark.parametrize(
    "props",
    [
        {"data": [["foo", "bar"], ["foo1", "bar1"]]},
        {
            "data": pd.DataFrame([["foo", "bar"], ["foo1", "bar1"]]),
            "columns": ["column1", "column2"],
        },
    ],
)
def test_invalid_props(props):
    """Test if value error is thrown when invalid props are passed.

    Args:
        props: props to pass in component.
    """
    with pytest.raises(ValueError):
        DataTable.create(**props)


@pytest.mark.parametrize(
    ("fixture", "err_msg", "is_data_frame"),
    [
        (
            "data_table_state2",
            "Computed var 'data' must have a type annotation.",
            True,
        ),
        (
            "data_table_state3",
            "Computed var 'columns' must have a type annotation.",
            False,
        ),
        (
            "data_table_state4",
            "Computed var 'data' must have a type annotation.",
            False,
        ),
    ],
)
def test_computed_var_without_annotation(fixture, request, err_msg, is_data_frame):
    """Test if value error is thrown when the computed var assigned to the data/column prop is not annotated.

    Args:
        fixture: the state.
        request: fixture request.
        err_msg: expected error message.
        is_data_frame: whether data field is a pandas dataframe.
    """
    with pytest.raises(UntypedComputedVarError) as err:
        if is_data_frame:
            DataTable.create(data=request.getfixturevalue(fixture).data)
        else:
            DataTable.create(
                data=request.getfixturevalue(fixture).data,
                columns=request.getfixturevalue(fixture).columns,
            )
    assert err.value.args[0] == err_msg


def test_serialize_dataframe():
    """Test if dataframe is serialized correctly."""
    simple_dataframe = pd.DataFrame(
        [["foo", "bar"], ["foo1", "bar1"]],
        columns=["column1", "column2"],  # pyright: ignore [reportArgumentType]
    )
    value = serialize(simple_dataframe)
    assert value == serialize_dataframe(simple_dataframe)
    assert isinstance(value, dict)
    assert tuple(value) == ("columns", "data")


@pytest.mark.parametrize(("dtype", "first"), [("string", "0007"), ("boolean", True)])
def test_serialize_dataframe_turns_pandas_na_into_null(dtype, first):
    """A nullable column's pd.NA becomes None, so the table still builds."""
    frame = pd.DataFrame({"value": pd.Series([first, pd.NA], dtype=dtype)})

    assert serialize_dataframe(frame)["data"] == [[first], [None]]
    assert "null" in str(rx.data_table(data=frame))


@pytest.mark.parametrize("unit", ["s", "ms", "us", "ns"])
@pytest.mark.parametrize(
    ("kind", "value"),
    [
        ("datetime64", datetime.datetime(2026, 1, 5, 9, 30)),
        ("timedelta64", datetime.timedelta(days=1, seconds=90)),
    ],
)
def test_serialize_dataframe_of_dates_or_durations_alone(kind, value, unit):
    """Dates and durations keep their type without a column of another type.

    pandas then holds them in a single array, whose nanosecond values convert
    to integers instead of Python's own types.
    """
    column = pd.Series([value, None]).astype(f"{kind}[{unit}]")
    frame = pd.DataFrame({"first": column, "second": column})

    data = serialize_dataframe(frame)["data"]
    assert data == [[value, value], [None, None]]
    assert str(value) in str(rx.data_table(data=frame))


@pytest.mark.parametrize("kind", ["datetime64", "timedelta64"])
def test_serialize_dataframe_of_seconds_beyond_microsecond_range(kind):
    """Values too large for microseconds do not stop the rest from being sent."""
    frame = pd.DataFrame({"a": pd.Series([10**15, 0]).astype(f"{kind}[s]")})

    data = serialize_dataframe(frame)["data"]
    assert data[0] == [10**15]
    assert not isinstance(data[1][0], int)


def test_grid_is_wrapped_in_a_div_that_takes_the_class_name():
    """gridjs-react treats every prop as Grid.js config, so the class name that
    carries the component's style has to go on a wrapping div instead.
    """
    table = DataTable.create(data=[["a", 1]], columns=["x", "y"])
    assert table._get_dynamic_imports() == (
        "const DataTableGrid = ClientSide(() => import('gridjs-react').then("
        "(mod) => ({ className, gridClassName, ...props }) => jsx('div', "
        "{ className }, jsx(mod.Grid, gridClassName === undefined ? props : "
        '{ ...props, className: gridClassName }))), "DataTableGrid")'
    )


def test_dict_class_name_is_passed_to_grid_js():
    """A dict class_name is Grid.js's own className option (classes for the
    table, th, td, ...), so it goes to the grid, not the wrapping div.
    """
    table = DataTable.create(
        data=[["a", 1]], columns=["x", "y"], class_name={"table": "my-table"}
    )
    assert table.render()["props"] == [
        'columns:["x", "y"]',
        'data:[["a", 1]]',
        'gridClassName:({ ["table"] : "my-table" })',
    ]


def test_sized_table_scrolls_inside_its_wrapper():
    """A height passed to the table sizes the wrapping div, so the grid scrolls
    inside it instead of spilling over the content below.
    """
    table = DataTable.create(data=[["a", 1]], columns=["x", "y"], height="260px")
    style = table._add_style_recursive({}).style
    assert str(style["height"]) == '"260px"'
    assert str(style["overflow"]) == '"auto"'


def test_default_style_uses_theme_colors():
    """The table takes its colors from the Radix theme, so it follows dark mode."""
    table = DataTable.create(data=[["a", 1]], columns=["x", "y"])
    style = table._add_style_recursive({}).style
    td = style["& td.gridjs-td"]
    # Only the color is set, so mermaid's rules on which borders show still apply.
    assert list(td) == ["borderColor"]
    assert str(td["borderColor"]) == '"var(--gray-5, #e5e7eb)"'
    assert str(style["& th.gridjs-th"]["color"]) == '"var(--gray-11, #6b7280)"'
    # Solid, so rows don't show through a fixed header.
    th_background = '"var(--color-panel-solid, #f9fafb)"'
    assert str(style["& th.gridjs-th"]["backgroundColor"]) == th_background
    dark_sort = ".dark & button.gridjs-sort, .dark-theme & button.gridjs-sort"
    assert str(style[dark_sort]["filter"]) == '"invert(1)"'


def test_user_style_overrides_theme_colors():
    """A style passed for a selector replaces the theme colors for that
    selector; the other selectors keep theirs.
    """
    table = DataTable.create(
        data=[["a", 1]],
        columns=["x", "y"],
        style={"& td.gridjs-td": {"background_color": "red"}},
    )
    style = table._add_style_recursive({}).style
    assert str(style["& td.gridjs-td"]["backgroundColor"]) == '"red"'
    assert str(style["& th.gridjs-th"]["borderColor"]) == '"var(--gray-5, #e5e7eb)"'
