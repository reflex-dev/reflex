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


def _item(
    text: str, input_props: list[str], label: str
) -> tuple[str, list[str], list[Any]]:
    """An item: a label around its radio button, the line before it and its text.

    Args:
        text: The text of the item.
        input_props: The props of its radio button besides the ones every
            radio button of a control has.
        label: The class of the label.

    Returns:
        The projection of the item.
    """
    return (
        '"label"',
        [f"className:{label}", '"data-rx-segmented-item":""'],
        [
            (
                "ReflexUIScoped",
                sorted([
                    "className:sx_8e51139181_c",
                    'form:""',
                    'rxAs:"input"',
                    'rxIds:({ ["name"] : "" })',
                    'type:"radio"',
                    *input_props,
                ]),
                [],
            ),
            SEPARATOR,
            _text(text),
        ],
    )


def test_segmented_control(ui_plugin: UIPlugin):
    """A segmented control is a group of native radio buttons, each in a label with the line before it and its text twice.

    The radio buttons take the id of the scope of the control as their name,
    and belong to no form. The control counts its items for what marks the
    chosen one, whatever its type: as in Radix Themes, one item is chosen.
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
        "ReflexUIScoped",
        [
            (
                'className:sx_af36c8cd83_c + " " + reflexUIClasses_e201574881 + " " + '
                "reflexUIClasses_4c7cd6a7ce"
            ),
            'id:"views"',
            "ref:ref_views",
            'role:"radiogroup"',
            'rxAs:"div"',
            "rxScope:true",
        ],
        [
            _item(
                "One",
                ['id:"one"', "ref:ref_one", 'value:"1"'],
                "sx_ad2be6e876_c",
            ),
            _item("Two", ["defaultChecked:true", 'value:"2"'], "sx_6bf381d924_c"),
            ('"div"', ["className:sx_3a340e571a_c"], []),
        ],
    )


def test_segmented_control_styles(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """An item is chosen and focused by the state of its radio button, and the corners of the first and the last label are the control's."""
    item = rx.ui.segmented_control.item
    component = rx.ui.segmented_control.root(
        item("One", value="1"), item("Two", value="2")
    )
    root, first, *_ = declared_styles(component)
    assert root["--rx-segmented-indicator"] == {
        "default": "none",
        ":has(> label > :checked)": "block",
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
            ":has(> :focus-visible)": "inherit",
        },
        "borderTopRightRadius": {
            ":last-of-type": "inherit",
            ":has(> :focus-visible)": "inherit",
        },
        "outlineStyle": {"default": "none", ":has(> :focus-visible)": "solid"},
        "--rx-segmented-active-opacity": {"default": 0, ":has(> :checked)": 1},
    }


def test_segmented_control_bound_to_state(ui_plugin: UIPlugin):
    """A control bound to state checks the radio button of its value, and hands over the value of the one that is checked."""
    name = SegmentedState.get_full_name()
    control = rx.ui.segmented_control.root(
        rx.ui.segmented_control.item("One", value="1"),
        value=SegmentedState.view,
        on_change=SegmentedState.set_view,
    )
    rendered = control.render()
    assert rendered["props"] == [
        "className:sx_1d0757e16c_c",
        (
            "onChange:((_e) => (addEvents([(ReflexEvent("
            f'"{name}.set_view", ({{ ["view"] : _e?.["target"]?.["value"] }}), '
            "({  })))], [_e], ({  }))))"
        ),
        'role:"radiogroup"',
        'rxAs:"div"',
        "rxScope:true",
    ]
    assert tree(rendered["children"][0]["children"][0]) == (
        "ReflexUIScoped",
        [
            f'checked:({SegmentedState.view!s} === "1")',
            "className:sx_8e51139181_c",
            'form:""',
            "readOnly:true",
            'rxAs:"input"',
            'rxIds:({ ["name"] : "" })',
            'type:"radio"',
            'value:"1"',
        ],
        [],
    )


def test_segmented_control_with_a_name(ui_plugin: UIPlugin):
    """A control given a name names its radio buttons by it, and they are values of the form they are in."""
    control = rx.ui.segmented_control.root(
        rx.ui.segmented_control.item("One", value="1"), name="view"
    )
    rendered = control.render()
    assert rendered["props"] == ["className:sx_1d0757e16c_c", 'role:"radiogroup"']
    assert tree(rendered["children"][0]["children"][0]) == (
        '"input"',
        [
            "className:sx_8e51139181_c",
            'name:"view"',
            'type:"radio"',
            'value:"1"',
        ],
        [],
    )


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


def test_segmented_control_from_a_foreach_given_the_index(ui_plugin: UIPlugin):
    """A foreach whose render function also takes the index builds, and is given the index."""
    control = rx.ui.segmented_control.root(
        rx.foreach(
            SegmentedState.views,
            lambda view, index: rx.ui.segmented_control.item(view, value=view),
        ),
        value=SegmentedState.view,
        on_change=SegmentedState.set_view,
    )
    views, view = f"{SegmentedState.views!s}", f"{SegmentedState.view!s}"
    style = control._element_styles().style.style  # pyright: ignore[reportAttributeAccessIssue]
    # The names of the arguments of the function are made up anew each run.
    index = re.sub(
        r"\(\((\w+), (\w+)\) => \1\)",
        "((item, index) => item)",
        str(style["--rx-segmented-index-of-value"]),
    )
    assert index == f"({views}.map(((item, index) => item)).indexOf({view}))"


def test_segmented_control_places_every_item(ui_plugin: UIPlugin):
    """The style table places the indicator for ten items, and a control with more adds the rest; items are counted among the labels."""
    item = rx.ui.segmented_control.item
    twelve = rx.ui.segmented_control.root(*[
        item(str(number), value=str(number)) for number in range(12)
    ])
    style = twelve._element_styles().style.style  # pyright: ignore[reportAttributeAccessIssue]
    assert style["--rx-segmented-index"] == {
        "default": "var(--rx-segmented-index-of-value, 0)",
        **{
            f":has(> label:nth-of-type({position}) > :checked)": position - 1
            for position in range(1, 13)
        },
    }
    assert style["--rx-segmented-count"] == 12


def test_segmented_control_imports_no_ui_sdk(ui_plugin: UIPlugin):
    """A page with a segmented control imports nothing of UI SDK: its radio buttons are the browser's, named by the scope of the control."""
    control = rx.ui.segmented_control.root(rx.ui.segmented_control.item("a", value="a"))
    assert {
        module: names
        for module, names in control._get_all_imports().items()
        if "ui-sdk" in module or "reflex-ui" in module
    } == {
        "$/reflex-ui/scoped-id.js": [ImportVar(tag="ReflexUIScoped", is_default=False)],
    }
