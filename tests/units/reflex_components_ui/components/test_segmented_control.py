"""Tests for reflex_components_ui.components.segmented_control."""

import re
from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx
from tests.units.reflex_components_ui.render import tree

# The keys of Radix the control adds to UI SDK's: Enter, Home and End.
KEYS = (
    "onKeyDown:((event) => { const item = event.target.closest('[role=radio]'); if "
    "(!item || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return; "
    'if (event.key === "Enter") { event.preventDefault(); item.click(); return; } if '
    '(event.key !== "Home" && event.key !== "End") return; const items = '
    "event.currentTarget.querySelectorAll('[role=radio]:not(:disabled)'); "
    'event.preventDefault(); items[event.key === "Home" ? 0 : items.length - '
    "1]?.focus(); })"
)

# What the control does with a change UI SDK asks for when nothing hears it:
# it refuses the one of the arrow keys.
REFUSES = (
    'onValueChange:((value, details) => { if (details?.reason === "list-navigation") '
    "{ details.cancel(); return; } })"
)


def _text(text: str) -> tuple[str, list[str], list[Any]]:
    """The text of an item, twice: medium while chosen, regular otherwise.

    Args:
        text: The text.

    Returns:
        The projection of the label of the item.
    """
    return (
        '"span"',
        ["className:sx_f91740a5b0_c"],
        [
            ('"span"', ["className:sx_48fb0dc076_c"], [f'"{text}"']),
            (
                '"span"',
                ['"aria-hidden":true', "className:sx_d60de3577e_c"],
                [f'"{text}"'],
            ),
        ],
    )


SEPARATOR = ('"span"', ["className:sx_f0662e97c2_c"], [])


class SegmentedState(rx.State):
    """What a segmented control is bound to."""

    view: str = "b"
    views: list[str] = ["a", "b"]

    @rx.event
    def set_view(self, view: str):
        """Follow the control.

        Args:
            view: The value of the chosen item.
        """
        self.view = view


def test_segmented_control(ui_plugin: UIPlugin):
    """A segmented control is the parts of UI SDK, its items a button each with the line before it and its text twice.

    The control counts its items for what marks the chosen one, whatever
    its type: as in Radix Themes, one item is chosen.
    """
    component = rx.ui.segmented_control.root(
        rx.ui.segmented_control.item("One", value="1", id="one"),
        rx.ui.segmented_control.item("Two", value="2", margin="1px"),
        default_value="2",
        size="3",
        variant="classic",
        radius="full",
        color_scheme="ruby",
        type="multiple",
        id="views",
    )
    assert tree(component.render()) == (
        "SegmentedControl",
        [
            (
                'className:sx_bf2c61f2b5_c + " " + reflexUIClasses_e201574881 + " " + '
                "reflexUIClasses_4c7cd6a7ce"
            ),
            'defaultValue:"2"',
            'id:"views"',
            KEYS,
            REFUSES,
            "ref:ref_views",
        ],
        [
            (
                "SegmentedControlItem",
                [
                    "className:sx_c3ab422107_c",
                    '"data-rx-segmented-item":""',
                    'id:"one"',
                    "ref:ref_one",
                    'value:"1"',
                ],
                [SEPARATOR, _text("One")],
            ),
            (
                "SegmentedControlItem",
                [
                    "className:sx_f1f474e393_c",
                    '"data-rx-segmented-item":""',
                    'value:"2"',
                ],
                [SEPARATOR, _text("Two")],
            ),
            ('"div"', ["className:sx_3a340e571a_c"], []),
        ],
    )


def test_segmented_control_styles(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """An item is chosen and focused by UI SDK's state, and the corners of the first and the last button are the control's."""
    item = rx.ui.segmented_control.item
    component = rx.ui.segmented_control.root(
        item("One", value="1"), item("Two", value="2")
    )
    root, first, *_ = declared_styles(component)
    assert root["--rx-segmented-indicator"] == {
        "default": "none",
        ":has(> [data-checked])": "block",
    }
    assert {
        key: first[key]
        for key in (
            "borderTopLeftRadius",
            "borderTopRightRadius",
            "outlineStyle",
            "--rx-segmented-active-opacity",
        )
    } == {
        "borderTopLeftRadius": {
            ":first-of-type": "inherit",
            ":focus-visible": "inherit",
        },
        "borderTopRightRadius": {
            ":last-of-type": "inherit",
            ":focus-visible": "inherit",
        },
        "outlineStyle": {"default": "none", ":focus-visible": "solid"},
        "--rx-segmented-active-opacity": {"default": 0, "[data-checked]": 1},
    }


def test_segmented_control_bound_to_state(ui_plugin: UIPlugin):
    """A control bound to state takes its value from it, and hands over the value of an item that is chosen, not one the arrow keys reach."""
    name = SegmentedState.get_full_name()
    control = rx.ui.segmented_control.root(
        rx.ui.segmented_control.item("One", value="1"),
        value=SegmentedState.view,
        on_change=SegmentedState.set_view,
    )
    assert control.render()["props"] == [
        "className:sx_ee26394550_c",
        KEYS,
        (
            'onValueChange:((value, details) => { if (details?.reason === "list-navigation") '
            "{ details.cancel(); return; } (((_ev_0) => (addEvents([(ReflexEvent("
            f'"{name}.set_view", ({{ ["view"] : _ev_0 }}), ({{  }})))], [_ev_0], '
            "({  })))))(value); })"
        ),
        f"value:{SegmentedState.view!s}",
    ]


def test_segmented_control_unknown_variant(ui_plugin: UIPlugin):
    """A variant a segmented control does not have is an error that lists the ones it has."""
    with pytest.raises(StyleError) as error:
        rx.ui.segmented_control.root(variant="soft")  # pyright: ignore[reportArgumentType]
    assert (
        str(error.value)
        == 'rx.ui.segmented_control.root: unknown variant "soft". The values are "classic", "surface".'
    )


def test_segmented_control_from_a_foreach(ui_plugin: UIPlugin):
    """Items a foreach renders are counted in the browser, and the indicator is placed at the item of the value."""
    control = rx.ui.segmented_control.root(
        rx.foreach(
            SegmentedState.views,
            lambda view: rx.ui.segmented_control.item(view, value=view),
        ),
        value=SegmentedState.view,
        on_change=SegmentedState.set_view,
    )
    views, view = f"{SegmentedState.views!s}", f"{SegmentedState.view!s}"
    style = control._element_styles().style.style  # pyright: ignore[reportAttributeAccessIssue]
    assert str(style["--rx-segmented-count"]) == f"{views}.length"
    # The name of the argument of the function is made up anew each run.
    index = re.sub(
        r"\(\((\w+)\) => \1\)",
        "((item) => item)",
        str(style["--rx-segmented-index-of-value"]),
    )
    assert index == f"({views}.map(((item) => item)).indexOf({view}))"


def test_segmented_control_places_every_item(ui_plugin: UIPlugin):
    """The style table places the indicator for ten items, and a control with more adds the rest; items are counted among the buttons."""
    item = rx.ui.segmented_control.item
    twelve = rx.ui.segmented_control.root(*[
        item(str(number), value=str(number)) for number in range(12)
    ])
    style = twelve._element_styles().style.style  # pyright: ignore[reportAttributeAccessIssue]
    assert style["--rx-segmented-index"] == {
        "default": "var(--rx-segmented-index-of-value, 0)",
        **{
            f":has(> button:nth-of-type({position})[data-checked])": position - 1
            for position in range(1, 13)
        },
    }
    assert style["--rx-segmented-count"] == 12


def test_segmented_control_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a segmented control imports its parts from UI SDK, pinned, and no script."""
    control = rx.ui.segmented_control.root(rx.ui.segmented_control.item("a", value="a"))
    assert {
        module: names
        for module, names in control._get_all_imports().items()
        if "ui-sdk" in module or "behaviors" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        "@ui-sdk/react@0.1.0-beta.17/segmented-control": [
            ImportVar(tag="SegmentedControl"),
            ImportVar(tag="SegmentedControlItem"),
        ],
    }
