"""Tests for reflex_components_ui.components.accordion."""

from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx
from tests.units.reflex_components_ui.render import tree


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
    trigger without a header is given one.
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
        "UISDKAccordion",
        ["className:sx_07523392e3_c", "collapsible:false", 'defaultValue:["a"]'],
        [
            (
                "UISDKAccordionItem",
                [item, '"data-rx-accordion-item":""', 'value:"a"'],
                [
                    (
                        "UISDKAccordionHeader",
                        [header],
                        [("UISDKAccordionTrigger", [trigger], ['"One"', _chevron()])],
                    ),
                    ("UISDKAccordionPanel", [panel], ['"1"']),
                ],
            ),
            (
                "UISDKAccordionItem",
                [item, '"data-rx-accordion-item":""', "disabled:true", 'value:"b"'],
                [
                    (
                        "UISDKAccordionHeader",
                        [header],
                        [("UISDKAccordionTrigger", [trigger], ['"Two"'])],
                    ),
                    ("UISDKAccordionPanel", [panel], ['"2"']),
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
    """A multiple accordion bound to state hands UI SDK its list, and hands over the list UI SDK says."""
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
            "onValueChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("
            f'"{name}.set_open", ({{ ["value"] : _ev_0 }}), ({{  }})))], [_ev_0, _ev_1], '
            "({  }))))"
        ),
        "rxAs:UISDKAccordion",
        'rxChange:"onValueChange"',
        'rxValue:"value"',
        f"value:(Array.isArray({open_}) ? {open_} : ({open_} ? [{open_}] : []))",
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
            'onValueChange:((value, details) => (((_ev_0, _ev_1) => (addEvents([(ReflexEvent("_call_function", '
            '({ ["function"] : (() => (console?.["log"]("x"))), ["callback"] : null }), '
            '({  })))], [_ev_0, _ev_1], ({  })))))(value[0] ?? "", details))'
        ),
    ]


def test_accordion_item_without_a_value_is_given_one(ui_plugin: UIPlugin):
    """An item given no value takes the id of a scope of its own, one for each item rendered: UI SDK tells the items apart by it."""
    item = rx.ui.accordion.item(header="One", content="One")
    assert (item.render()["name"], item.render()["props"]) == (
        "ReflexUIScoped",
        [
            'className:"AccordionItem " + sx_db76c28d53_c',
            '"data-rx-accordion-item":""',
            "rxAs:UISDKAccordionItem",
            'rxIds:({ ["value"] : "" })',
            "rxScope:true",
        ],
    )
    assert {
        module: names
        for module, names in item._get_all_imports().items()
        if "scoped" in module
    } == {"$/reflex-ui/scoped-id.js": [ImportVar(tag="ReflexUIScoped")]}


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
            ImportVar(tag="Accordion", alias="UISDKAccordion"),
            ImportVar(tag="AccordionItem", alias="UISDKAccordionItem"),
            ImportVar(tag="AccordionHeader", alias="UISDKAccordionHeader"),
            ImportVar(tag="AccordionTrigger", alias="UISDKAccordionTrigger"),
            ImportVar(tag="AccordionPanel", alias="UISDKAccordionPanel"),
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
