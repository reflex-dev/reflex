"""Tests for what the docs of rx.ui read from the components."""

import datetime
from collections.abc import Callable, Sequence
from typing import Any, Literal, TypeVar

import pytest
from reflex_base.breakpoints import Breakpoints
from reflex_base.components.component import Component
from reflex_base.event import noop
from reflex_base.vars.base import Var
from reflex_components_ui import _reference as reference
from reflex_components_ui._reference import (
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


def test_type_label_is_the_same_in_either_order():
    """A union or a literal is labelled the same whichever order Python cached first.

    The values of a literal are in their natural order: ``"2"`` before ``"10"``.
    """
    assert [
        type_label(float | int),
        type_label(int | float),
        type_label(Literal["vertical", "horizontal"]),
        type_label(Literal["horizontal", "vertical"]),
        type_label(Literal["10", "2", "Small"]),
    ] == [
        "float | int",
        "float | int",
        '"horizontal" | "vertical"',
        '"horizontal" | "vertical"',
        '"2" | "10" | "Small"',
    ]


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
        (Var[int | float | None], "float | int"),
        (Var[Literal[1, 2]], "1 | 2"),
        (type(None), "None"),
        (
            TypeVar("Bound", bound=str | datetime.date | Sequence | None),
            "date | Sequence | str",
        ),
        (TypeVar("Constrained", str, int), "int | str"),
        (TypeVar("Free"), "Any"),
    ],
)
def test_type_label(annotation: Any, expected: str):
    """A type is labelled as an app writes the values it takes.

    Args:
        annotation: The type of a field.
        expected: Its label.
    """
    assert type_label(annotation) == expected


def test_a_component_that_renders_an_element():
    """A switch is read in full: its element, props, event and attribute landings."""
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
                type='"classic" | "soft" | "surface"',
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
                type='"full" | "none" | "small"',
                description='Override theme radius for switch: "none" | "small" | "full"',
            ),
        ),
        html_attributes=False,
        as_child=True,
        events=(
            EventReference(
                name="on_change",
                payload=("bool", "ChangeDetails"),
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
    trigger = 'UI SDK\'s `SelectTrigger` `[data-slot="select-trigger"]`'
    assert (select.element, select.renders_element, select.dom_events) == (
        trigger,
        True,
        True,
    )
    assert (root.element, root.renders_element, root.dom_events) == (
        "no element: UI SDK's `Select` holds the state of its parts",
        False,
        False,
    )
    every = ("aria_label", "id", "class_name", "style", "custom_attrs", "on_click")
    assert select.landings == (
        Landing(attributes=every, elements=(trigger,), outcome="reaches"),
    )
    assert root.landings == (Landing(attributes=every, elements=(), outcome="dropped"),)


def test_a_part_is_the_element_its_attributes_land_on():
    """A dialog's content renders a fragment first, and its element inside it."""
    content = part_references()["rx.ui.dialog.content"]
    assert (content.element, content.renders_element, content.dom_events) == (
        'UI SDK\'s `DialogContent` `[data-slot="dialog-content"]`',
        True,
        True,
    )
    tooltip = part_references()["rx.ui.tooltip"]
    assert (tooltip.element, tooltip.renders_element) == (
        'UI SDK\'s `TooltipContent` `[data-slot="tooltip-content"]`',
        True,
    )


def test_a_part_lists_only_what_its_factory_takes():
    """A shortcut's fields that it never hands on are left out."""
    parts = part_references()
    assert [prop.name for prop in parts["rx.ui.checkbox"].props] == [
        "size",
        "variant",
        "color_scheme",
        "high_contrast",
        "default_checked",
        "checked",
        "disabled",
        "required",
        "name",
        "value",
        "text",
        "spacing",
    ]
    radio = parts["rx.ui.context_menu.radio"]
    assert (radio.as_child, [event.name for event in radio.events]) == (
        False,
        ["on_change"],
    )


def _factories() -> dict[str, Callable[..., Component]]:
    """Find the factory of every part of the registry.

    Returns:
        Each factory by the name an app calls it by.
    """
    return {
        public: factory
        for name, _, value in reference.registry()
        for public, factory in reference._factories(name, value)
    }


def _field_type(classes: list[type[Component]], name: str) -> Any:
    """Find the type of a field among the classes a factory takes props for.

    Args:
        classes: The classes.
        name: The field.

    Returns:
        Its type.
    """
    return next(
        cls.get_fields()[name].type_ for cls in classes if name in cls.get_fields()
    )


def test_every_listed_prop_and_event_is_taken_by_its_factory(ui_plugin):
    """Each prop and event a page lists, passed alone, creates the component.

    Args:
        ui_plugin: The configured plugin, as an app has it.
    """
    factories = _factories()
    refused = []
    permissive = {}
    for name, part in part_references().items():
        factory = factories.get(name)
        if factory is None or not part.landings:
            continue
        if reference._create(factory, rx_made_up_prop="x") is not None:
            # It takes anything, so taking a listed prop proves nothing.
            permissive[name] = (
                [prop.name for prop in part.props],
                [event.name for event in part.events],
            )
            continue
        owner = factory.__self__  # pyright: ignore[reportFunctionMemberAccess]
        created = next(
            created for created in (reference._create(factory),) if created is not None
        )
        classes = [owner, type(created)]
        for prop in part.props:
            if not reference._accepts(
                factory, prop.name, reference._samples(_field_type(classes, prop.name))
            ):
                refused.append((name, prop.name))
        refused.extend(
            (name, event.name)
            for event in part.events
            if reference._create(factory, **{event.name: noop()}) is None
        )
    assert refused == []
    # Those that take a made-up prop list only what their own fields declare.
    assert permissive == {
        "rx.ui.accordion.icon": (["size"], []),
        "rx.ui.drawer.portal": ([], []),
    }


def test_a_part_whose_factory_refuses_every_probe_has_its_element():
    """``rx.ui.color_mode.icon`` takes no attribute, but renders an icon."""
    icon = part_references()["rx.ui.color_mode.icon"]
    assert (icon.element, icon.renders_element, icon.landings) == (
        "`LucideSun`",
        True,
        (
            Landing(
                attributes=(
                    "aria_label",
                    "id",
                    "class_name",
                    "style",
                    "custom_attrs",
                    "on_click",
                ),
                elements=(),
                outcome="refused",
            ),
        ),
    )


def test_a_part_of_ui_sdk_has_its_slot_and_state_attributes():
    """A part of UI SDK has the data-slot and state attributes its docs give it."""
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
            payload=("str", "ChangeDetails"),
            description="Fired when the value of the radio group changes.",
        ),
    )


def test_a_dom_event_is_listed_where_it_passes_a_value():
    """A DOM event is listed where the part hands its handler a value of its own."""
    events = part_references()["rx.ui.input"].events
    # on_click passes nothing of its own, so it is one of the DOM events.
    assert [event.name for event in events] == [
        "on_focus",
        "on_blur",
        "on_key_down",
        "on_key_up",
        "on_change",
    ]
    assert events[1] == EventReference(
        name="on_blur",
        payload=("str",),
        description="Fired when the input is blurred.",
    )


def test_names_of_one_object_are_one_component():
    """Several names of one namespace are one component, named after its module."""
    components = references()
    assert {
        component.name: component.aliases
        for component in components
        if component.aliases
    } == {
        "dropdown_menu": ("menu",),
        "radio_group": ("radio",),
        "separator": ("divider",),
        "text_field": ("input",),
    }
    # The other names are no components of their own.
    other_names = {"divider", "input", "list_item", "menu", "radio"}
    assert other_names & {component.name for component in components} == set()


def test_a_name_that_creates_a_part_of_another_component_is_its_alias():
    """A name that creates a part of another component is an alias of that part."""
    parts = part_references()
    assert parts["rx.ui.list.item"].aliases == ("rx.ui.list_item",)
    assert parts["rx.ui.list_item"] is parts["rx.ui.list.item"]
    assert parts["rx.ui.menu.item"] is parts["rx.ui.dropdown_menu.item"]


def test_the_root_comes_first_after_the_shortcut():
    """The parts of a namespace start with the shortcut, then the root."""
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
    """The conditions of a style table that say a state are kept, others dropped."""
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
            elements=('UI SDK\'s `Button` `[data-slot="button"]`',),
            outcome="reaches",
        ),
        Landing(attributes=("on_click",), elements=(), outcome="refused"),
    )
