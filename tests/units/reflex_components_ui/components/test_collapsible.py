"""Tests for reflex_components_ui.components.collapsible."""

from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx

COLLAPSIBLE = "@ui-sdk/react@0.1.0-beta.17/collapsible"

# The chevron of the trigger, which turns over while the panel is open.
CHEVRON = {
    "name": '"svg"',
    "props": [
        '"aria-hidden":true',
        "className:sx_9bc5bdab69_c",
        'fill:"currentcolor"',
        'height:"9"',
        'viewBox:"0 0 9 9"',
        'width:"9"',
        'xmlns:"http://www.w3.org/2000/svg"',
    ],
    "children": [
        {
            "name": '"path"',
            "props": [
                (
                    'd:"M0.135232 3.15803C0.324102 2.95657 0.640521 2.94637 0.841971 '
                    "3.13523L4.5 6.56464L8.158 3.13523C8.3595 2.94637 8.6759 2.95657 "
                    "8.8648 3.15803C9.0536 3.35949 9.0434 3.67591 8.842 3.86477L4.84197 "
                    "7.6148C4.64964 7.7951 4.35036 7.7951 4.15803 7.6148L0.158031 "
                    '3.86477C-0.0434285 3.67591 -0.0536285 3.35949 0.135232 3.15803Z"'
                )
            ],
            "children": [],
        }
    ],
}


class CollapsibleState(rx.State):
    """What a collapsible is bound to."""

    shown: bool = False

    @rx.event
    def set_shown(self, shown: bool):
        """Follow the collapsible.

        Args:
            shown: Whether its panel is open.
        """
        self.shown = shown


def test_collapsible(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """The parts are those of UI SDK, and the root hands its look to them.

    The trigger shows a chevron after its text, and the panel takes UI SDK's
    props for staying in the page.
    """
    component = rx.ui.collapsible.root(
        rx.ui.collapsible.trigger("Order #4189", id="trigger"),
        rx.ui.collapsible.panel(
            "Linen shirt", keep_mounted=True, hidden_until_found=True
        ),
        default_open=True,
        disabled=False,
        size="3",
        variant="soft",
        color_scheme="ruby",
        id="order",
    )
    assert component.render() == {
        "name": "UISDKCollapsible",
        "props": [
            'className:sx_2b73d31e65_c + " " + reflexUIClasses_e201574881',
            "defaultOpen:true",
            "disabled:false",
            'id:"order"',
            "ref:ref_order",
        ],
        "children": [
            {
                "name": "UISDKCollapsibleTrigger",
                "props": [
                    "className:sx_656518288a_c",
                    'id:"trigger"',
                    "ref:ref_trigger",
                ],
                "children": [{"contents": '"Order #4189"'}, CHEVRON],
            },
            {
                "name": "UISDKCollapsiblePanel",
                "props": [
                    "className:sx_27ad55be4b_c",
                    "hiddenUntilFound:true",
                    "keepMounted:true",
                ],
                "children": [{"contents": '"Linen shirt"'}],
            },
        ],
    }
    root, trigger, icon, panel = declared_styles(component)
    assert (
        root["fontSize"],
        root["--collapsible-padding-y"],
        root["backgroundColor"],
        trigger["color"],
        trigger["--rx-collapsible-turn"],
        icon["transform"],
        panel["height"],
    ) == (
        "var(--font-size-3)",
        "var(--space-3)",
        "var(--accent-a3)",
        {"default": "var(--accent-a11)", "[data-disabled]": "var(--gray-a8)"},
        {"default": "none", "[data-open]": "rotate(180deg)"},
        "var(--rx-collapsible-turn)",
        {
            "default": "var(--collapsible-panel-height, auto)",
            "[data-starting-style]": "0",
            "[data-ending-style]": "0",
            "::before": "var(--collapsible-padding-y)",
            "::after": "var(--collapsible-padding-y)",
        },
    )


def test_collapsible_surface_draws_a_line_above_its_panel(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """A surface is a bordered card whose panel is ruled off from its trigger."""
    component = rx.ui.collapsible.root(
        rx.ui.collapsible.trigger("Order"),
        rx.ui.collapsible.panel("Linen shirt"),
        variant="surface",
    )
    root, trigger, _, panel = declared_styles(component)
    assert (
        root["borderTopColor"],
        root["backgroundColor"],
        trigger["borderTopLeftRadius"],
        panel["borderTopStyle"],
        panel["borderTopColor"],
    ) == ("var(--gray-a6)", "var(--gray-surface)", "0", "solid", "var(--gray-a6)")


def test_collapsible_bound_to_state(ui_plugin: UIPlugin):
    """A collapsible bound to state takes whether it is open, and hands a change to its handlers."""
    component = rx.ui.collapsible.root(
        rx.ui.collapsible.trigger("Order"),
        open=CollapsibleState.shown,
        on_open_change=CollapsibleState.set_shown,
        on_open_change_complete=CollapsibleState.set_shown,
    )
    handler = (
        '"reflex___state____state.tests___units___reflex_components_ui___'
        'components___test_collapsible____collapsible_state.set_shown", '
        '({ ["shown"] : _ev_0 }), ({  })))]'
    )
    assert component.render()["props"] == [
        "className:sx_f6ad520fb5_c",
        # The details of a change follow whether it is open.
        (
            f"onOpenChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent({handler}, "
            "[_ev_0, _ev_1], ({  }))))"
        ),
        (
            f"onOpenChangeComplete:((_ev_0) => (addEvents([(ReflexEvent({handler}, "
            "[_ev_0], ({  }))))"
        ),
        (
            "open:reflex___state____state__tests___units___reflex_components_ui___"
            "components___test_collapsible____collapsible_state.shown_rx_state_"
        ),
        # Bound to state, it is shown what it last reported until state answers.
        "rxAs:UISDKCollapsible",
        'rxChange:"onOpenChange"',
        'rxValue:"open"',
    ]


def test_collapsible_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a collapsible imports the parts it renders from their own entry."""
    component = rx.ui.collapsible.root(
        rx.ui.collapsible.trigger("Order"), rx.ui.collapsible.panel("Linen shirt")
    )
    assert {
        module: names
        for module, names in component._get_all_imports().items()
        if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        COLLAPSIBLE: [
            ImportVar(tag="Collapsible", alias="UISDKCollapsible"),
            ImportVar(tag="CollapsibleTrigger", alias="UISDKCollapsibleTrigger"),
            ImportVar(tag="CollapsiblePanel", alias="UISDKCollapsiblePanel"),
        ],
    }


def test_collapsible_refuses_a_size_it_does_not_have(ui_plugin: UIPlugin):
    """A value a prop does not take fails with the name of the component and the values."""
    with pytest.raises(StyleError) as error:
        rx.ui.collapsible.root(size="4")  # pyright: ignore[reportArgumentType]
    assert str(error.value) == (
        'rx.ui.collapsible.root: unknown size "4". The values are "1", "2", "3".'
    )


def test_collapsible_hands_its_parts_only_what_they_read(ui_plugin: UIPlugin):
    """A part takes from its root only the props its style table reads: the variant.

    The size reaches the parts through custom properties of the root, so a
    root given a size alone hands them nothing, and they keep their styles.
    """
    sized = rx.ui.collapsible.root(
        rx.ui.collapsible.trigger("Order"), rx.ui.collapsible.panel("x"), size="1"
    )
    styled = rx.ui.collapsible.root(
        rx.ui.collapsible.trigger("Order"),
        rx.ui.collapsible.panel("x"),
        size="1",
        variant="surface",
    )
    assert [part._handed for part in sized.children] == [{}, {}]  # pyright: ignore[reportAttributeAccessIssue]
    # The whole of what each part is handed, as the Vars render.
    assert [
        {name: str(value) for name, value in part._handed.items()}  # pyright: ignore[reportAttributeAccessIssue]
        for part in styled.children
    ] == [{"variant": '"surface"'}, {"variant": '"surface"'}]
