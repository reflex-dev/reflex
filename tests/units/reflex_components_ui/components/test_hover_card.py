"""Tests for reflex_components_ui.components.hover_card."""

import itertools
from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.components import _popup
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx


@pytest.fixture(autouse=True)
def ids(monkeypatch: pytest.MonkeyPatch):
    """Number the popups of each test from one."""
    monkeypatch.setattr(_popup, "_ids", itertools.count(1))


def test_hover_card(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """A hover card is its trigger, then a popover a script opens under the pointer and with the focus, after the delays of its root."""
    component = rx.ui.hover_card.root(
        rx.ui.hover_card.trigger(rx.el.button("Radix")),
        rx.ui.hover_card.content(
            rx.el.p("Inside"), size="1", side="top", align="center", side_offset=4
        ),
        open_delay=100,
        close_delay=50,
        default_open=True,
    )
    assert component.render() == {
        "name": "Fragment",
        "props": [],
        "children": [
            {
                "name": '"button"',
                "props": [
                    '"data-rx-hover":"rx-hover-card-1"',
                    '"data-state":"closed"',
                    "onBlur:hoverEvent",
                    "onFocus:hoverEvent",
                    "onPointerEnter:hoverEvent",
                    "onPointerLeave:hoverEvent",
                ],
                "children": [{"contents": '"Radix"'}],
            },
            {
                "name": '"div"',
                "props": [
                    "className:sx_a4491172ba_c",
                    '"data-close-delay":50',
                    '"data-default-open":true',
                    '"data-open-delay":100',
                    '"data-rx-popup":""',
                    'id:"rx-hover-card-1"',
                    "onBeforeToggle:popupBeforeToggle",
                    "onBlur:hoverEvent",
                    "onPointerEnter:hoverEvent",
                    "onPointerLeave:hoverEvent",
                    'popover:"manual"',
                    "ref:((popup) => hoverSync(popup, null))",
                ],
                "children": [
                    {
                        "name": '"p"',
                        "props": [],
                        "children": [{"contents": '"Inside"'}],
                    }
                ],
            },
        ],
    }
    assert declared_styles(component) == [
        {},
        {},
        {
            "position": "fixed",
            "top": "auto",
            "right": "auto",
            "bottom": "auto",
            "left": "auto",
            "marginTop": "calc(10px + var(--rx-popup-snap-y, 0px))",
            "marginRight": "calc(0px - var(--rx-popup-snap-x, 0px))",
            "marginBottom": "calc(var(--rx-popup-offset, 8px) - var(--rx-popup-snap-y, 0px))",
            "marginLeft": "var(--rx-popup-snap-x, 0px)",
            "padding": "var(--hover-card-content-padding)",
            "borderTopWidth": "0",
            "borderRightWidth": "0",
            "borderBottomWidth": "0",
            "borderLeftWidth": "0",
            "borderTopStyle": "solid",
            "borderRightStyle": "solid",
            "borderBottomStyle": "solid",
            "borderLeftStyle": "solid",
            "boxSizing": "border-box",
            "width": "max-content",
            "height": "auto",
            "maxWidth": "min(480px, calc(100vw - 20px))",
            "positionTryFallbacks": "flip-block, flip-inline",
            "opacity": {
                "default": 0,
                ":popover-open": {"default": 1, "@starting-style": 0},
            },
            "transform": {
                "default": "var(--rx-popup-from)",
                ":popover-open": {
                    "default": "none",
                    "@starting-style": "var(--rx-popup-from)",
                },
            },
            "transitionProperty": "opacity, transform, display, overlay",
            "transitionDuration": {
                "default": "0s",
                "@media (prefers-reduced-motion: no-preference)": {
                    "default": "100ms",
                    ":popover-open": "160ms",
                },
            },
            "transitionTimingFunction": "cubic-bezier(0.16, 1, 0.3, 1)",
            "color": "inherit",
            "backgroundColor": "var(--color-panel-solid)",
            "boxShadow": "var(--shadow-4)",
            "outlineStyle": "none",
            "overflowX": "auto",
            "overflowY": "auto",
            "--inset-padding-top": "var(--hover-card-content-padding)",
            "--inset-padding-right": "var(--hover-card-content-padding)",
            "--inset-padding-bottom": "var(--hover-card-content-padding)",
            "--inset-padding-left": "var(--hover-card-content-padding)",
            "--hover-card-content-padding": "var(--space-3)",
            "borderTopLeftRadius": "var(--radius-4)",
            "borderTopRightRadius": "var(--radius-4)",
            "borderBottomRightRadius": "var(--radius-4)",
            "borderBottomLeftRadius": "var(--radius-4)",
            "positionArea": "top span-all",
            "maxHeight": "calc(100% - var(--rx-popup-offset, 8px) - 10px)",
            "--rx-popup-from": "translateY(4px) scale(0.97)",
            "transformOrigin": "bottom center",
            "justifySelf": "anchor-center",
            "--rx-popup-offset": "4px",
        },
    ]


class HoverCardState(rx.State):
    """What a hover card is bound to."""

    shown: bool = False
    wait: int = 300

    @rx.event
    def set_shown(self, shown: bool):
        """Follow the hover card.

        Args:
            shown: Whether it is open.
        """
        self.shown = shown


def test_hover_card_bound_to_state(ui_plugin: UIPlugin):
    """A hover card bound to state hands its script its state, its delays and what it does when it is asked to open or close; the defaults are the delays of Radix Themes."""
    name = HoverCardState.get_full_name()
    component = rx.ui.hover_card(
        rx.ui.hover_card.trigger(rx.el.a("Radix", id="radix")),
        rx.ui.hover_card.content("Inside", id="card"),
        open=HoverCardState.shown,
        on_open_change=HoverCardState.set_shown,
        open_delay=HoverCardState.wait,
    )
    trigger, popup = component.render()["children"]
    assert trigger["props"] == [
        '"data-rx-hover":"card"',
        '"data-state":"closed"',
        'id:"radix"',
        "onBlur:hoverEvent",
        "onFocus:hoverEvent",
        "onPointerEnter:hoverEvent",
        "onPointerLeave:hoverEvent",
        "ref:ref_radix",
    ]
    assert popup["props"] == [
        "className:sx_2cb8c9a2a4_c",
        '"data-close-delay":150',
        f'"data-open-delay":{HoverCardState.wait!s}',
        '"data-rx-popup":""',
        'id:"card"',
        "onBeforeToggle:popupBeforeToggle",
        "onBlur:hoverEvent",
        "onPointerEnter:hoverEvent",
        "onPointerLeave:hoverEvent",
        'popover:"manual"',
        (
            f"ref:((popup) => hoverSync(popup, {HoverCardState.shown!s}, ({{ open: "
            f'((_ev_0) => (addEvents([(ReflexEvent("{name}.set_shown", '
            '({ ["shown"] : _ev_0 }), ({  })))], [_ev_0], ({  })))) })))'
        ),
    ]


def test_hover_card_imports_its_script(ui_plugin: UIPlugin):
    """A page with a hover card loads the script of the popups that open under the pointer, and what puts a popup on whole pixels."""
    component = rx.ui.hover_card.root(
        rx.ui.hover_card.trigger(rx.el.a("Radix")), rx.ui.hover_card.content("x")
    )
    imports = component._get_all_imports()
    assert {
        module: names for module, names in imports.items() if "behaviors" in module
    } == {
        "$/reflex-ui/behaviors/hover.js": [
            ImportVar(tag="hoverEvent"),
            ImportVar(tag="hoverSync"),
        ],
        "$/reflex-ui/behaviors/popup.js": [ImportVar(tag="popupBeforeToggle")],
    }


def test_hover_card_trigger_needs_an_element(ui_plugin: UIPlugin):
    """A trigger of anything but one element fails with the name of the component."""
    with pytest.raises(StyleError) as error:
        rx.ui.hover_card.trigger("Radix")
    assert str(error.value) == (
        "rx.ui.hover_card.trigger: it is rendered as its child, so it needs exactly "
        "one child that is an element, such as a button."
    )
