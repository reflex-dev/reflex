"""Tests for reflex_components_ui.components.hover_card."""

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx
from tests.units.reflex_components_ui.render import tree


def test_hover_card(ui_plugin: UIPlugin):
    """A hover card is the parts of UI SDK: its trigger is its child, and the card opens beside it after the delays of Radix Themes.

    The placement of Radix Themes is the default: below and at the start of
    the trigger, 8px from it, 10px from the edges. The props of the
    placement of Radix that UI SDK does not have are left out.
    """
    card = rx.ui.hover_card
    component = card.root(
        card.trigger(rx.el.a("Radix", href="https://radix-ui.com")),
        card.content(
            "Inside", size="1", side="right", side_offset=4, avoid_collisions=False
        ),
        default_open=True,
        close_delay=50,
    )
    assert tree(component.render()) == (
        "UISDKHoverCard",
        ["closeDelay:50", "defaultOpen:true", "delay:200"],
        [
            (
                "UISDKHoverCardTrigger",
                [
                    'render:(jsx(ReactRouterLink, ({to:"https://radix-ui.com"}), "Radix"))'
                ],
                [],
            ),
            (
                "UISDKHoverCardContent",
                [
                    'align:"start"',
                    "className:sx_b74f469818_c",
                    "collisionPadding:10",
                    'side:"right"',
                    "sideOffset:4",
                ],
                ['"Inside"'],
            ),
        ],
    )


class HoverCardState(rx.State):
    """What a hover card is bound to."""

    shown: bool = False
    wait: int = 300

    @rx.event
    def set_shown(self, shown: bool):
        """Follow the card.

        Args:
            shown: Whether it is open.
        """
        self.shown = shown


def test_hover_card_bound_to_state(ui_plugin: UIPlugin):
    """A hover card bound to state takes whether it is open and how long it waits from it; it closes after the delay of Radix Themes."""
    name = HoverCardState.get_full_name()
    component = rx.ui.hover_card(
        rx.ui.hover_card.trigger(rx.el.a("Radix")),
        rx.ui.hover_card.content("Inside"),
        open=HoverCardState.shown,
        on_open_change=HoverCardState.set_shown,
        open_delay=HoverCardState.wait,
    )
    assert component.render()["props"] == [
        "closeDelay:150",
        f"delay:{HoverCardState.wait!s}",
        (
            "onOpenChange:((value, details) => { const change = ((_ev_0, _ev_1) => "
            f'(addEvents([(ReflexEvent("{name}.set_shown", ({{ ["shown"] : _ev_0 }}), '
            "({  })))], [_ev_0, _ev_1], ({  })))), openAutoFocus = undefined, "
            "closeAutoFocus = undefined, escape = undefined, outside = undefined, "
            "focusOutside = undefined, interact = undefined; "
            'if (details?.reason === "escape-key") escape?.(); '
            'if (details?.reason === "outside-press") { outside?.(); interact?.(); } '
            'if (details?.reason === "focus-out") { focusOutside?.(); interact?.(); } '
            "change?.(value, details); if (value) openAutoFocus?.(); else "
            "closeAutoFocus?.(); })"
        ),
        f"open:{HoverCardState.shown!s}",
        "rxAs:UISDKHoverCard",
        'rxChange:"onOpenChange"',
        'rxValue:"open"',
    ]


def test_hover_card_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a hover card imports its parts from UI SDK, pinned, and no script."""
    component = rx.ui.hover_card.root(
        rx.ui.hover_card.trigger(rx.el.a("Radix")), rx.ui.hover_card.content("x")
    )
    imports = component._get_all_imports()
    assert {
        module: names
        for module, names in imports.items()
        if "ui-sdk" in module or "behaviors" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        "@ui-sdk/react@0.1.0-beta.17/hover-card": [
            ImportVar(tag="HoverCard", alias="UISDKHoverCard"),
            ImportVar(tag="HoverCardTrigger", alias="UISDKHoverCardTrigger"),
            ImportVar(tag="HoverCardContent", alias="UISDKHoverCardContent"),
        ],
    }


def test_hover_card_trigger_needs_an_element(ui_plugin: UIPlugin):
    """A trigger of anything but one element fails with the name of the component."""
    with pytest.raises(StyleError) as error:
        rx.ui.hover_card.trigger("Radix")
    assert str(error.value) == (
        "rx.ui.hover_card.trigger: it is rendered as its child, so it needs exactly "
        "one child that is an element, such as a button."
    )
