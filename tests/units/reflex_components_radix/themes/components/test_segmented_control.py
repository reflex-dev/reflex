import pytest
from reflex_components_radix.themes.components.segmented_control import (
    segmented_control,
)

import reflex as rx


class SegmentedState(rx.State):
    """State providing the options of a segmented control built with foreach."""

    options: rx.Field[list[str]] = rx.field(["1", "2", "3"])
    flag: rx.Field[bool] = rx.field(True)


def _expected_rules(count: str) -> str:
    """Build the css entry holding the computed indicator rules.

    Args:
        count: The JS expression for the number of items.

    Returns:
        The rendered css entry.
    """
    return (
        '["&:where(.rt-SegmentedControlRoot)"] : '
        f"Object.fromEntries(Array.from({{length: ({count}) - 10}}, (_, i) => i + 11)"
        ".flatMap((n) => ["
        '["& :where(.rt-SegmentedControlItem:nth-of-type(" + n + ")) '
        '~ .rt-SegmentedControlIndicator", {width: "calc(100% / " + n + ")"}], '
        "[\"& :where(.rt-SegmentedControlItem[data-state='on']:nth-of-type(\" + n + "
        '")) ~ .rt-SegmentedControlIndicator", '
        '{transform: "translateX(" + (n - 1) * 100 + "%)"}]]))'
    )


def _expected_css(count: str) -> str:
    """Build the full css prop of a segmented control with computed indicator rules.

    Args:
        count: The JS expression for the number of items.

    Returns:
        The rendered css prop.
    """
    return f"css:({{ {_expected_rules(count)} }})"


def _items(count: int) -> list[rx.Component]:
    """Create literal segmented control items.

    Args:
        count: The number of items.

    Returns:
        The items.
    """
    return [segmented_control.item(str(i), value=str(i)) for i in range(count)]


@pytest.mark.parametrize("count", [3, 10])
def test_segmented_control_keeps_radix_style_for_few_items(count: int):
    """Radix positions the indicator itself for up to 10 items.

    Args:
        count: The number of items.
    """
    root = segmented_control.root(*_items(count), default_value="1")

    assert root._add_style() == {}
    root._add_style_recursive({})
    assert root.render()["props"] == ['defaultValue:"1"']


def test_segmented_control_positions_indicator_for_11_items():
    """Above 10 items the indicator follows the checked item through CSS alone."""
    root = segmented_control.root(*_items(11), default_value="1")

    root._add_style_recursive({})

    assert root.render()["props"] == [_expected_css("11"), 'defaultValue:"1"']


@pytest.mark.parametrize(
    "render_fn",
    [
        lambda label: segmented_control.item(label, value=label),
        lambda label, index: segmented_control.item(label, value=label),
        lambda label: rx.cond(label != "3", segmented_control.item(label, value=label)),
    ],
    ids=["item", "item_and_index", "cond"],
)
def test_segmented_control_foreach(render_fn):
    """Any foreach render function works, only the length of the list is needed.

    Args:
        render_fn: The foreach render function.
    """
    root = segmented_control.root(
        rx.foreach(SegmentedState.options, render_fn), default_value="1"
    )

    root._add_style_recursive({})

    count = SegmentedState.options.length()
    assert root.render()["props"] == [_expected_css(str(count)), 'defaultValue:"1"']
    assert root.style._var_data == count._get_all_var_data()
    assert root._get_vars_hooks() == rx.box(tab_index=count)._get_vars_hooks()


def test_segmented_control_keeps_var_style():
    """A Var style from the user is merged with the indicator rules."""
    style = rx.cond(SegmentedState.flag, {"color": "red"}, {"color": "blue"})
    root = segmented_control.root(*_items(11), style=style)

    root._add_style_recursive({})

    assert root.render()["props"] == [
        f'css:({{ {_expected_rules("11")}, ["&"] : {style!s} }})'
    ]


def test_segmented_control_mixed_children_keep_radix_style():
    """The number of items is unknown for other children, so no style is added."""
    first, second = _items(2)
    root = segmented_control.root(first, rx.fragment(second), default_value="1")

    assert root._add_style() == {}
    root._add_style_recursive({})
    assert root.render()["props"] == ['defaultValue:"1"']
