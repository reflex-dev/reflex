"""Tests for what the docs of rx.ui read from the components."""

from typing import Any, Literal

import pytest
from reflex_base.breakpoints import Breakpoints
from reflex_base.vars.base import Var
from reflex_components_ui import reference
from reflex_components_ui.reference import (
    EventReference,
    Landing,
    PartReference,
    PropReference,
    StateAttribute,
    part_references,
    references,
    type_label,
)
from reflex_components_ui.themes import LiteralAccentColor


@pytest.mark.parametrize(
    ("annotation", "expected"),
    [
        (Var[bool], "bool"),
        (Var[Literal["1", "2", "3"]], '"1" | "2" | "3"'),
        (
            Var[Literal["1", "2"] | Breakpoints[str, Literal["1", "2"]]],
            'Responsive["1" | "2"]',
        ),
        (Var[LiteralAccentColor], "AccentColor"),
        (Var[list[float]], "list[float]"),
        (Var[dict[str, Any]], "dict[str, Any]"),
        (Var[int | float | None], "int | float"),
        (Var[Literal[1, 2]], "1 | 2"),
        (type(None), "None"),
    ],
)
def test_type_label(annotation: Any, expected: str):
    assert type_label(annotation) == expected


def test_a_component_that_renders_an_element():
    assert part_references()["rx.ui.switch"] == PartReference(
        name="rx.ui.switch",
        aliases=(),
        class_name="Switch",
        description="A toggle switch alternative to the checkbox.",
        element="`<input>`",
        renders_element=True,
        sdk_part=None,
        slot=None,
        state_attributes=(),
        styled_states=(":disabled", ":checked", ":active", ":focus-visible"),
        props=(
            PropReference(
                name="default_checked",
                type="bool",
                description="Whether the switch is checked by default",
            ),
            PropReference(
                name="checked", type="bool", description="Whether the switch is checked"
            ),
            PropReference(
                name="disabled",
                type="bool",
                description="If true, prevent the user from interacting with the switch",
            ),
            PropReference(
                name="required",
                type="bool",
                description=(
                    "If true, the user must interact with the switch to submit the form"
                ),
            ),
            PropReference(
                name="name",
                type="str",
                description="The name of the switch (when submitting a form)",
            ),
            PropReference(
                name="value",
                type="str",
                description='The value associated with the "on" position',
            ),
            PropReference(
                name="size",
                type='Responsive["1" | "2" | "3"]',
                description='Switch size "1" - "4"',
            ),
            PropReference(
                name="variant",
                type='"classic" | "surface" | "soft"',
                description='Variant of switch: "classic" | "surface" | "soft"',
            ),
            PropReference(
                name="color_scheme",
                type="AccentColor",
                description="Override theme color for switch",
            ),
            PropReference(
                name="high_contrast",
                type="bool",
                description=(
                    "Whether to render the switch with higher contrast color "
                    "against background"
                ),
            ),
            PropReference(
                name="radius",
                type='"none" | "small" | "full"',
                description='Override theme radius for switch: "none" | "small" | "full"',
            ),
        ),
        html_attributes=False,
        as_child=True,
        events=(
            EventReference(
                name="on_change",
                payload=("bool",),
                description="Fired when the value of the switch changes",
            ),
        ),
        dom_events=True,
        parents=(),
        landings=(
            Landing(
                attributes=(
                    "aria_label",
                    "id",
                    "class_name",
                    "style",
                    "custom_attrs",
                    "on_click",
                ),
                elements=("`<input>`",),
                outcome="reaches",
            ),
        ),
    )


def test_attributes_of_a_select_reach_its_trigger_or_nothing():
    """The select is no element: the shortcut hands its attributes to the trigger."""
    parts = part_references()
    select, root = parts["rx.ui.select"], parts["rx.ui.select.root"]
    assert (select.element, select.renders_element, select.dom_events) == (
        "no element: UI SDK's `Select` holds the state of its parts",
        False,
        False,
    )
    every = ("aria_label", "id", "class_name", "style", "custom_attrs", "on_click")
    assert select.landings == (
        Landing(
            attributes=every,
            elements=('UI SDK\'s `SelectTrigger` `[data-slot="select-trigger"]`',),
            outcome="reaches",
        ),
    )
    assert root.landings == (Landing(attributes=every, elements=(), outcome="dropped"),)


def test_a_part_of_ui_sdk_has_its_slot_and_state_attributes():
    trigger = part_references()["rx.ui.select.trigger"]
    assert (trigger.sdk_part, trigger.slot, trigger.parents) == (
        "SelectTrigger",
        "select-trigger",
        ("rx.ui.select.root",),
    )
    assert trigger.state_attributes == (
        StateAttribute(
            name="data-closed",
            values=(),
            description=(
                "Present while the list is closed, including while it animates out."
            ),
        ),
        StateAttribute(
            name="data-disabled",
            values=(),
            description="Present when the select or the trigger is disabled.",
        ),
        StateAttribute(
            name="data-open", values=(), description="Present while the list is open."
        ),
        StateAttribute(
            name="data-placeholder",
            values=(),
            description="Present while nothing is selected, so the placeholder shows.",
        ),
        StateAttribute(
            name="data-readonly",
            values=(),
            description="Present when the select is read-only.",
        ),
        StateAttribute(
            name="data-required",
            values=(),
            description="Present when the select is required.",
        ),
    )


def test_a_shortcut_takes_the_events_of_what_it_creates():
    """``rx.ui.radio_group`` hands ``on_change`` to the root it creates."""
    assert part_references()["rx.ui.radio_group"].events == (
        EventReference(
            name="on_change",
            payload=("str",),
            description="Fired when the value of the radio group changes.",
        ),
    )


def test_a_dom_event_is_listed_where_it_passes_a_value():
    events = {event.name: event for event in part_references()["rx.ui.input"].events}
    assert events["on_blur"] == EventReference(
        name="on_blur",
        payload=("str",),
        description="Fired when the textarea is blurred.",
    )
    assert "on_click" not in events


def test_names_of_one_object_are_one_component():
    names = {component.name: component.aliases for component in references()}
    assert (names["separator"], names["radio_group"], names["text_field"]) == (
        ("divider",),
        ("radio",),
        ("input",),
    )
    assert names["dropdown_menu"] == ("menu",)
    assert "divider" not in names
    assert "list_item" not in names


def test_a_name_that_creates_a_part_of_another_component_is_its_alias():
    parts = part_references()
    assert parts["rx.ui.list.item"].aliases == ("rx.ui.list_item",)
    assert parts["rx.ui.list_item"] is parts["rx.ui.list.item"]
    assert parts["rx.ui.menu.item"] is parts["rx.ui.dropdown_menu.item"]


def test_the_root_comes_first_after_the_shortcut():
    by_name = {component.name: component for component in references()}
    assert [part.name for part in by_name["select"].parts] == [
        "rx.ui.select",
        "rx.ui.select.root",
        "rx.ui.select.trigger",
        "rx.ui.select.content",
        "rx.ui.select.group",
        "rx.ui.select.item",
        "rx.ui.select.separator",
        "rx.ui.select.label",
    ]
    assert by_name["accordion"].parts[0].name == "rx.ui.accordion.root"


def test_styled_states_keep_states_and_drop_positions():
    found: dict[str, None] = {}
    reference._states(
        {
            "base": {
                "color": {
                    "default": "red",
                    ":hover:not(:disabled)": "blue",
                    ":first-child": "green",
                    "[data-open]": "white",
                    "[role=menuitem]": "black",
                },
                "_hover": {"color": "red"},
                "::before": {"content": '""'},
            },
            "parts": {"thumb": {"base": {"color": {":checked": "red"}}}},
        },
        found,
    )
    assert list(found) == [":hover", ":disabled", "[data-open]", ":checked"]


def test_an_attribute_a_factory_refuses_is_not_dropped():
    """``rx.ui.color_mode.button`` sets its own ``on_click``: passing one raises."""
    assert part_references()["rx.ui.color_mode.button"].landings == (
        Landing(
            attributes=("aria_label", "id", "class_name", "style", "custom_attrs"),
            elements=("`<button>`",),
            outcome="reaches",
        ),
        Landing(attributes=("on_click",), elements=(), outcome="refused"),
    )
