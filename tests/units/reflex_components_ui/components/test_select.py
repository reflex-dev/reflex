"""Tests for reflex_components_ui.components.select."""

from collections.abc import Callable
from typing import Any, Literal, get_args

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.components import select as select_module
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx
from tests.units.reflex_components_ui.render import tree

STATE = (
    "tests___units___reflex_components_ui___components___test_select____select_state"
)


class SelectState(rx.State):
    """What a select is bound to."""

    fruit: str = "a"
    fruits: list[str] = ["a", "b"]
    position: Literal["item-aligned", "popper"] = "popper"

    @rx.event
    def set_fruit(self, fruit: str):
        """Follow the select.

        Args:
            fruit: The chosen value.
        """
        self.fruit = fruit


def _item(text: str, *props: str) -> tuple[str, list[str], list[Any]]:
    """The projection of an option: UI SDK's check, then what it shows.

    Args:
        text: What the option shows, as rendered.
        *props: Its props, after its class name.

    Returns:
        The projection.
    """
    return (
        "UISDKSelectItem",
        ["className:sx_354c170aac_c", *props],
        [
            ("UISDKSelectItemIndicator", ["className:sx_9209c0ff85_c"], [("svg",)]),
            ('"span"', [], [text]),
        ],
    )


def test_select(ui_plugin: UIPlugin):
    """A select is the parts of UI SDK, in the look of Radix Themes.

    The select hands its size to its trigger and its list. The trigger shows
    UI SDK's value, with the placeholder, the list is placed as Radix Themes
    places it, and lies over its trigger where it is aligned with it. An
    empty value from state is sent as null, which UI SDK shows as nothing
    chosen, with the placeholder, as Radix shows ``""``.
    """
    component = rx.ui.select.root(
        rx.ui.select.trigger(placeholder="Pick", variant="soft"),
        rx.ui.select.content(
            rx.ui.select.group(
                rx.ui.select.label("Fruit"),
                rx.ui.select.item("Apple", value="a"),
                rx.ui.select.item("Banana", value="b", disabled=True),
            ),
            rx.ui.select.separator(),
            position="item-aligned",
            variant="soft",
        ),
        size="1",
        name="fruit",
        required=True,
        value=SelectState.fruit,
        on_change=SelectState.set_fruit,
    )
    assert tree(component.render()) == (
        "ReflexUIScoped",
        [
            "loop:false",
            'name:"fruit"',
            (
                "onValueChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("
                f'"reflex___state____state.{STATE}.set_fruit", '
                '({ ["fruit"] : _ev_0 }), ({  })))], [_ev_0, _ev_1], ({  }))))'
            ),
            "required:true",
            "rxAs:UISDKSelect",
            'rxChange:"onValueChange"',
            'rxValue:"value"',
            f"value:(reflex___state____state__{STATE}.fruit_rx_state_ || null)",
        ],
        [
            (
                "UISDKSelectTrigger",
                ["className:sx_0c847b1dde_c"],
                [
                    (
                        "UISDKSelectValue",
                        ["className:sx_94480a599d_c", 'placeholder:"Pick"'],
                        [],
                    ),
                    ("svg",),
                ],
            ),
            (
                "UISDKSelectContent",
                [
                    'align:"start"',
                    "alignItemWithTrigger:true",
                    "className:sx_16a9d4ef9b_c",
                    "collisionPadding:10",
                    'side:"bottom"',
                    "sideOffset:4",
                ],
                [
                    (
                        "UISDKSelectGroup",
                        [],
                        [
                            (
                                "UISDKSelectGroupLabel",
                                ["className:sx_4c825b9931_c"],
                                ['"Fruit"'],
                            ),
                            _item('"Apple"', 'value:"a"'),
                            _item('"Banana"', "disabled:true", 'value:"b"'),
                        ],
                    ),
                    ("UISDKSelectSeparator", ["className:sx_2d671c061b_c"], []),
                ],
            ),
        ],
    )


def test_select_of_a_list(ui_plugin: UIPlugin):
    """The select of a list of words is a group of an option for each, under its label."""
    component = rx.ui.select(["a", "b"], label="Letters", position="popper")
    assert tree(component.render()) == (
        "UISDKSelect",
        ["loop:false"],
        [
            (
                "UISDKSelectTrigger",
                ["className:sx_e09f222a8f_c"],
                [("UISDKSelectValue", ["className:sx_94480a599d_c"], []), ("svg",)],
            ),
            (
                "UISDKSelectContent",
                [
                    'align:"start"',
                    "className:sx_42734c738f_c",
                    "collisionPadding:10",
                    'side:"bottom"',
                    "sideOffset:4",
                ],
                [
                    (
                        "UISDKSelectGroup",
                        [],
                        [
                            (
                                "UISDKSelectGroupLabel",
                                ["className:sx_4c825b9931_c"],
                                ['"Letters"'],
                            ),
                            _item('"a"', 'value:"a"'),
                            _item('"b"', 'value:"b"'),
                        ],
                    ),
                ],
            ),
        ],
    )


def test_select_of_a_list_gives_its_trigger_what_reaches_the_page(ui_plugin: UIPlugin):
    """The root of a select renders no element, so its name and handlers stay on it and the rest goes on the trigger."""
    component = rx.ui.select(
        ["a"],
        name="status",
        on_change=SelectState.set_fruit,
        aria_label="Filter by status",
        data_testid="status",
        class_name="mine",
        max_width="320px",
        style={"margin_top": "8px"},
    )
    expected = rx.ui.select.root(
        rx.ui.select.trigger(
            aria_label="Filter by status",
            data_testid="status",
            class_name="mine",
            max_width="320px",
            style={"margin_top": "8px"},
        ),
        rx.ui.select.content(
            rx.ui.select.group(rx.ui.select.item("a", value="a")),
        ),
        name="status",
        on_change=SelectState.set_fruit,
    )
    assert component.render() == expected.render()


def test_select_empty_literal_value_chooses_nothing(ui_plugin: UIPlugin):
    """A literal value of ``""`` is null, and stays controlled, and an empty default is no default, as in Radix."""
    component = rx.ui.select.root(rx.ui.select.trigger(), value="", default_value="")
    assert component.render()["props"] == ["loop:false", "value:null"]


def test_select_position_bound_to_state(ui_plugin: UIPlugin):
    """A list placed by state lies over its trigger while that state is item-aligned."""
    component = rx.ui.select(["a"], position=SelectState.position)
    assert tree(component.render())[2][1][1] == [
        'align:"start"',
        f'alignItemWithTrigger:(reflex___state____state__{STATE}.position_rx_state_ === "item-aligned")',
        "className:sx_42734c738f_c",
        "collisionPadding:10",
        'side:"bottom"',
        "sideOffset:4",
    ]


def test_select_trigger_shows_what_it_is_given(ui_plugin: UIPlugin):
    """A trigger given children shows them in place of UI SDK's value."""
    trigger = rx.ui.select.trigger("Custom")
    assert tree(trigger.render())[2][0] == (
        '"span"',
        ["className:sx_94480a599d_c"],
        ['"Custom"'],
    )


def test_select_highlights_by_ui_sdk(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """An option highlights where UI SDK says it is highlighted, and is checked where it is selected."""
    item, _, _ = declared_styles(rx.ui.select.item("A", value="a"))
    assert {
        key: item[key] for key in ("color", "backgroundColor", "--rx-select-check")
    } == {
        "color": {
            "default": "inherit",
            "[data-highlighted]": "var(--rx-select-highlight-color, inherit)",
            "[aria-disabled='true']": "var(--gray-a8)",
        },
        "backgroundColor": {"[data-highlighted]": "var(--rx-select-highlight)"},
        "--rx-select-check": {
            "default": "none",
            "[aria-selected='true']": "inline-flex",
        },
    }


def test_select_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a select imports its parts from UI SDK, pinned, and no script."""
    imports = rx.ui.select(["a"])._get_all_imports()
    assert {
        module: names
        for module, names in imports.items()
        if "ui-sdk" in module or "behaviors" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        "@ui-sdk/react@0.1.0-beta.17/select": [
            ImportVar(tag="Select", alias="UISDKSelect"),
            ImportVar(tag="SelectTrigger", alias="UISDKSelectTrigger"),
            ImportVar(tag="SelectValue", alias="UISDKSelectValue"),
            ImportVar(tag="SelectContent", alias="UISDKSelectContent"),
            ImportVar(tag="SelectGroup", alias="UISDKSelectGroup"),
            ImportVar(tag="SelectItem", alias="UISDKSelectItem"),
            ImportVar(tag="SelectItemIndicator", alias="UISDKSelectItemIndicator"),
        ],
    }


def test_select_unknown_variant(ui_plugin: UIPlugin):
    """A variant a trigger does not have is an error that lists the ones it has."""
    with pytest.raises(StyleError) as error:
        rx.ui.select.trigger(variant="solid")  # pyright: ignore[reportArgumentType]
    assert (
        str(error.value)
        == 'rx.ui.select.trigger: unknown variant "solid". The values are "classic", "surface", "soft", "ghost".'
    )


def test_select_unknown_side(ui_plugin: UIPlugin):
    """A side a list cannot be on is an error that lists the sides."""
    with pytest.raises(StyleError) as error:
        rx.ui.select.content(side="above")  # pyright: ignore[reportArgumentType]
    # In the order of the Literal the field holds: Var caches its aliases with
    # Literals that differ only in order as equal, so the field gets the order
    # of whichever module wrote Var of these four values first.
    choices = get_args(
        get_args(select_module.SelectContent.get_fields()["side"].annotated_type)[0]
    )
    assert sorted(choices) == ["bottom", "left", "right", "top"]
    sides = ", ".join(f'"{side}"' for side in choices)
    assert (
        str(error.value)
        == f'rx.ui.select.content: unknown side "above". The values are {sides}.'
    )


def test_select_of_a_list_unknown_variant(ui_plugin: UIPlugin):
    """The select of a list of words fails as its trigger does."""
    with pytest.raises(StyleError) as error:
        rx.ui.select(["a"], variant="outline")  # pyright: ignore[reportArgumentType]
    assert (
        str(error.value)
        == 'rx.ui.select.trigger: unknown variant "outline". The values are "classic", "surface", "soft", "ghost".'
    )
