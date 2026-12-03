"""Tests for reflex_components_ui.components.tooltip."""

from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx
from tests.units.reflex_components_ui.render import tree


def test_tooltip(ui_plugin: UIPlugin):
    """A tooltip is the parts of UI SDK: what it describes is its child, and its popup holds its text.

    It describes its child, as in Radix, and opens after the delay of Radix
    Themes, given here. It is placed as the one of Radix Themes, whose arrow
    it does not draw: the room of the arrow widens its offset.
    """
    component = rx.ui.tooltip(
        rx.el.button("Save"),
        content="Saves the file",
        side="bottom",
        align="start",
        side_offset=2,
        aria_label="Save it",
        delay_duration=500,
        force_mount=True,
    )
    assert tree(component.render()) == (
        "UISDKTooltip",
        ["closeDelay:100", "delay:500", 'type:"description"'],
        [
            ("UISDKTooltipTrigger", ['render:(jsx("button", ({}), "Save"))'], []),
            (
                "UISDKTooltipContent",
                [
                    'align:"start"',
                    '"aria-label":"Save it"',
                    "className:sx_1b0391f864_c",
                    "collisionPadding:10",
                    'side:"bottom"',
                    "sideOffset:7",
                ],
                [('"p"', ["className:sx_7f6c9bc5c4_c"], ['"Saves the file"'])],
            ),
        ],
    )


def test_tooltip_styles(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """A tooltip is placed above what it describes by default; it comes in, and is gone at once."""
    component = rx.ui.tooltip(rx.el.button("Save"), content="Saves the file")
    assert tree(component.render())[2][1][1] == [
        'align:"center"',
        "className:sx_1b0391f864_c",
        "collisionPadding:10",
        'side:"top"',
        "sideOffset:9",
    ]
    _, _, popup, _ = declared_styles(component)
    assert popup["transitionDuration"] == {
        "default": "0s",
        "@media (prefers-reduced-motion: no-preference)": {
            "default": "140ms",
            "[data-ending-style]": "0s",
        },
    }


class TooltipState(rx.State):
    """What a tooltip is bound to."""

    shown: bool = False
    still: bool = False
    gap: int = 4

    @rx.event
    def set_shown(self, shown: bool):
        """Follow the tooltip.

        Args:
            shown: Whether it is open.
        """
        self.shown = shown


def test_tooltip_bound_to_state(ui_plugin: UIPlugin):
    """A tooltip bound to state takes whether it is open, how long it waits and its offset from it, and calls the events of Radix by the reason of a change."""
    name = TooltipState.get_full_name()
    component = rx.ui.tooltip(
        rx.el.button("Save"),
        content="Saves the file",
        open=TooltipState.shown,
        on_open_change=TooltipState.set_shown,
        on_escape_key_down=rx.console_log("esc"),
        disable_hoverable_content=TooltipState.still,
        side_offset=TooltipState.gap,
    )
    root = tree(component.render())
    assert root[1] == [
        f"closeDelay:({TooltipState.still!s} ? 0 : 100)",
        "delay:200",
        (
            "onOpenChange:((value, details) => { const change = ((_ev_0, _ev_1) => "
            f'(addEvents([(ReflexEvent("{name}.set_shown", ({{ ["shown"] : _ev_0 }}), '
            "({  })))], [_ev_0, _ev_1], ({  })))), openAutoFocus = undefined, "
            "closeAutoFocus = undefined, "
            'escape = ((...args) => (addEvents([(ReflexEvent("_call_function", '
            '({ ["function"] : (() => (console?.["log"]("esc"))), '
            '["callback"] : null }), ({  })))], args, ({  })))), '
            "outside = undefined, focusOutside = undefined, interact = undefined; "
            'if (details?.reason === "escape-key") escape?.(); '
            'if (details?.reason === "outside-press") { outside?.(); interact?.(); } '
            'if (details?.reason === "focus-out") { focusOutside?.(); interact?.(); } '
            "change?.(value, details); if (value) openAutoFocus?.(); else "
            "closeAutoFocus?.(); })"
        ),
        f"open:{TooltipState.shown!s}",
        "rxAs:UISDKTooltip",
        'rxChange:"onOpenChange"',
        'rxValue:"open"',
        'type:"description"',
    ]
    assert root[2][1][1] == [
        'align:"center"',
        (
            f'className:sx_c0ec531d30_c + " " + (sx_c0ec531d30_0[{TooltipState.still!s}] ?? "")'
        ),
        "collisionPadding:10",
        'side:"top"',
        f"sideOffset:({TooltipState.gap!s} + 5)",
    ]


def test_tooltip_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a tooltip imports its parts from UI SDK, pinned, and no script."""
    component = rx.ui.tooltip(rx.el.button("Save"), content="Saves the file")
    imports = component._get_all_imports()
    assert {
        module: names
        for module, names in imports.items()
        if "ui-sdk" in module or "behaviors" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        "@ui-sdk/react@0.1.0-beta.17/tooltip": [
            ImportVar(tag="Tooltip", alias="UISDKTooltip"),
            ImportVar(tag="TooltipTrigger", alias="UISDKTooltipTrigger"),
            ImportVar(tag="TooltipContent", alias="UISDKTooltipContent"),
        ],
    }


def test_tooltip_needs_an_element_to_describe(ui_plugin: UIPlugin):
    """A tooltip on anything but one element fails with the name of the component."""
    with pytest.raises(StyleError) as error:
        rx.ui.tooltip("Save", content="Saves the file")
    assert str(error.value) == (
        "rx.ui.tooltip: it is rendered as its child, so it needs exactly one "
        "child that is an element, such as a button."
    )
