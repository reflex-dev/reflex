"""Tests for reflex_components_ui.components.accordion."""

import itertools
from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.components import accordion as accordion_module
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx
from tests.units.reflex_components_ui.render import tree


@pytest.fixture(autouse=True)
def ids(monkeypatch: pytest.MonkeyPatch):
    """Number the items of each test that are given no value from one."""
    monkeypatch.setattr(accordion_module, "_ids", itertools.count(1))


def _chevron() -> tuple[str, list[str], list[Any]]:
    """The icon of the header of an item made from its ``header``.

    Returns:
        The projection.
    """
    return (
        "LucideChevronDown",
        ['className:"AccordionChevron"', '"data-rx-accordion-icon":""'],
        [],
    )


def test_accordion(ui_plugin: UIPlugin):
    """An accordion is the parts of UI SDK: an item, its heading, the button in it and its panel.

    A single accordion hands UI SDK the value of its open item in a list,
    and its open item stays open unless it is collapsible, as in Radix. A
    trigger without a header is given one, and Tab passes the trigger of a
    disabled item.
    """
    accordion = rx.ui.accordion
    component = accordion.root(
        accordion.item(header="One", content="1", value="a"),
        accordion.item(
            accordion.trigger("Two"), accordion.content("2"), value="b", disabled=True
        ),
        type="single",
        default_value="a",
        variant="soft",
        show_dividers=True,
        duration=300,
    )
    item = 'className:"AccordionItem " + sx_d4628081b9_c'
    header = 'className:"AccordionHeader " + sx_31eb8acee3_c'
    trigger = 'className:"AccordionTrigger " + sx_670a53a6b1_c'
    panel = 'className:"AccordionContent " + sx_b87df07e92_c'
    assert tree(component.render()) == (
        "Accordion",
        ["className:sx_07523392e3_c", "collapsible:false", 'defaultValue:["a"]'],
        [
            (
                "AccordionItem",
                [item, '"data-rx-accordion-item":""', 'value:"a"'],
                [
                    (
                        "AccordionHeader",
                        [header],
                        [("AccordionTrigger", [trigger], ['"One"', _chevron()])],
                    ),
                    ("AccordionPanel", [panel], ['"1"']),
                ],
            ),
            (
                "AccordionItem",
                [item, '"data-rx-accordion-item":""', "disabled:true", 'value:"b"'],
                [
                    (
                        "AccordionHeader",
                        [header],
                        [("AccordionTrigger", [trigger, "tabIndex:-1"], ['"Two"'])],
                    ),
                    ("AccordionPanel", [panel], ['"2"']),
                ],
            ),
        ],
    )


def test_accordion_styles(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """An open item turns its icon over, the trigger is a button of no background but its hover, and a panel grows to the height UI SDK measures."""
    accordion = rx.ui.accordion
    component = accordion.root(accordion.item(header="One", content="1", value="a"))
    _, item, _, trigger, panel = declared_styles(component)
    assert item["--rx-accordion-turn"] == {
        "default": "none",
        "[data-open]": "rotate(180deg)",
    }
    assert trigger["backgroundColor"] == {
        "default": "transparent",
        ":hover": "var(--accent-10)",
    }
    assert {
        key: panel[key]
        for key in (
            "height",
            "transitionProperty",
            "transitionDuration",
            "transitionTimingFunction",
        )
    } == {
        # The room above and below what the panel holds is as tall as in Radix.
        "height": {
            "default": "var(--accordion-panel-height, auto)",
            "[data-starting-style]": "0",
            "[data-ending-style]": "0",
            "::before": "var(--space-3)",
            "::after": "var(--space-3)",
        },
        "transitionProperty": "height",
        "transitionDuration": {
            "default": "0s",
            "@media (prefers-reduced-motion: no-preference)": "var(--animation-duration)",
        },
        "transitionTimingFunction": "var(--animation-easing)",
    }


class AccordionState(rx.State):
    """What an accordion is bound to."""

    open: list[str] = ["a"]
    off: bool = False

    @rx.event
    def set_open(self, value: str | list[str]):
        """Follow the accordion.

        Args:
            value: The values of the open items.
        """
        self.open = value if isinstance(value, list) else [value]


def test_accordion_bound_to_state(ui_plugin: UIPlugin):
    """A multiple accordion bound to state hands UI SDK its list, and hands over the list UI SDK says; a disabled one takes its triggers out of the order of Tab."""
    name = AccordionState.get_full_name()
    accordion = rx.ui.accordion
    component = accordion.root(
        accordion.item(header="One", content="1", value="a"),
        type="multiple",
        value=AccordionState.open,
        on_value_change=AccordionState.set_open,
        collapsible=True,
        disabled=AccordionState.off,
    )
    open_ = f"{AccordionState.open!s}"
    rendered = tree(component.render())
    assert rendered[1] == [
        "className:sx_5d094c6338_c",
        "collapsible:true",
        f"disabled:{AccordionState.off!s}",
        "multiple:true",
        (
            "onValueChange:((_value) => (addEvents([(ReflexEvent("
            f'"{name}.set_open", ({{ ["value"] : _value }}), ({{  }})))], [_value], '
            "({  }))))"
        ),
        f"value:(Array.isArray({open_}) ? {open_} : ({open_} ? [{open_}] : []))",
    ]
    assert rendered[2][0][2][0][2][0][1] == [
        'className:"AccordionTrigger " + sx_4a120e8568_c',
        f"tabIndex:({AccordionState.off!s} ? -1 : null)",
    ]


def test_accordion_single_hands_over_the_value_of_its_open_item(ui_plugin: UIPlugin):
    """A single accordion hands over the value of its open item, or "", as Radix does."""
    accordion = rx.ui.accordion
    component = accordion.root(
        accordion.item(header="One", content="1", value="a"),
        on_value_change=rx.console_log("x"),
    )
    assert tree(component.render())[1] == [
        "className:sx_5d094c6338_c",
        "collapsible:false",
        (
            'onValueChange:((value) => (((_value) => (addEvents([(ReflexEvent("_call_function", '
            '({ ["function"] : (() => (console?.["log"]("x"))), ["callback"] : null }), '
            '({  })))], [_value], ({  })))))(value[0] ?? ""))'
        ),
    ]


def test_accordion_item_without_a_value_is_given_one(ui_plugin: UIPlugin):
    """An item given no value has one no other item of the app has: UI SDK tells the items apart by it."""
    first, second = (
        rx.ui.accordion.item(header=text, content=text) for text in ("One", "Two")
    )
    assert [first.render()["props"][-1], second.render()["props"][-1]] == [
        'value:"rx-accordion-item-1"',
        'value:"rx-accordion-item-2"',
    ]


def test_accordion_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with an accordion imports its parts from UI SDK, pinned, and no script."""
    accordion = rx.ui.accordion
    component = accordion.root(accordion.item(header="One", content="1", value="a"))
    assert {
        module: names
        for module, names in component._get_all_imports().items()
        if "ui-sdk" in module or "behaviors" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        "@ui-sdk/react@0.1.0-beta.17/accordion": [
            ImportVar(tag="Accordion"),
            ImportVar(tag="AccordionItem"),
            ImportVar(tag="AccordionHeader"),
            ImportVar(tag="AccordionTrigger"),
            ImportVar(tag="AccordionPanel"),
        ],
    }


def test_accordion_refuses_a_variant_it_does_not_have(ui_plugin: UIPlugin):
    """A variant an accordion does not have fails with the name of the component and its variants."""
    with pytest.raises(StyleError) as error:
        rx.ui.accordion.root(variant="loud")  # pyright: ignore[reportArgumentType]
    assert str(error.value) == (
        'rx.ui.accordion.root: unknown variant "loud". The values are "classic", '
        '"soft", "surface", "outline", "ghost".'
    )
