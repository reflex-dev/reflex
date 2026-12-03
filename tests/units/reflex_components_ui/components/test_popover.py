"""Tests for reflex_components_ui.components.popover."""

from collections.abc import Callable
from typing import Any, get_args

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_internal.components.base.popover import PopoverRoot
from reflex_components_ui.components.popover import PopoverContent
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx
from reflex.compiler.utils import compile_imports
from tests.units.reflex_components_ui.render import tree

STATE = (
    "tests___units___reflex_components_ui___components___test_popover____popover_state"
)


class PopoverState(rx.State):
    """What a popover is bound to."""

    shown: bool = False

    @rx.event
    def set_shown(self, shown: bool):
        """Follow the popover.

        Args:
            shown: Whether it is open.
        """
        self.shown = shown


def test_popover(ui_plugin: UIPlugin):
    """A popover is the parts of UI SDK, placed as Radix Themes places it.

    The events of a dismissal are called by the reason UI SDK gives for a
    change, and the props of Radix's placement that UI SDK does not have are
    left out.
    """
    component = rx.ui.popover.root(
        rx.ui.popover.trigger(rx.el.button("Open")),
        rx.ui.popover.content(
            "Hi",
            rx.ui.popover.close(rx.el.button("Close")),
            size="1",
            side="top",
            side_offset=12,
            avoid_collisions=False,
            on_escape_key_down=PopoverState.set_shown(False),
        ),
        open=PopoverState.shown,
        on_open_change=PopoverState.set_shown,
        modal=True,
    )
    handler = f'"reflex___state____state.{STATE}.set_shown"'
    assert tree(component.render()) == (
        "ReflexUIScoped",
        [
            "modal:true",
            (
                "onOpenChange:((value, details) => { const change = ((_ev_0, _ev_1) => "
                f'(addEvents([(ReflexEvent({handler}, ({{ ["shown"] : _ev_0 }}), '
                "({  })))], [_ev_0, _ev_1], ({  })))), openAutoFocus = undefined, "
                "closeAutoFocus = undefined, escape = ((...args) => "
                f'(addEvents([(ReflexEvent({handler}, ({{ ["shown"] : false }}), '
                "({  })))], args, ({  })))), outside = undefined, "
                "focusOutside = undefined, interact = undefined; "
                'if (details?.reason === "escape-key") escape?.(); '
                'if (details?.reason === "outside-press") { outside?.(); interact?.(); } '
                'if (details?.reason === "focus-out") { focusOutside?.(); interact?.(); } '
                "change?.(value, details); if (value) openAutoFocus?.(); else closeAutoFocus?.(); })"
            ),
            f"open:reflex___state____state__{STATE}.shown_rx_state_",
            "rxAs:UISDKPopover",
            'rxChange:"onOpenChange"',
            'rxValue:"open"',
        ],
        [
            ("UISDKPopoverTrigger", ['render:(jsx("button", ({}), "Open"))'], []),
            (
                "UISDKPopoverContent",
                [
                    'align:"start"',
                    "className:sx_85c95c6603_c",
                    "collisionPadding:10",
                    'side:"top"',
                    "sideOffset:12",
                ],
                [
                    '"Hi"',
                    (
                        "UISDKPopoverClose",
                        ['render:(jsx("button", ({}), "Close"))'],
                        [],
                    ),
                ],
            ),
        ],
    )


def test_popover_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a popover imports its parts from UI SDK, pinned, and no script."""
    component = rx.ui.popover.root(
        rx.ui.popover.trigger(rx.el.button("Open")), rx.ui.popover.content("Hi")
    )
    imports = component._get_all_imports()
    assert {
        module: names
        for module, names in imports.items()
        if "ui-sdk" in module or "behaviors" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        "@ui-sdk/react@0.1.0-beta.17/popover": [
            ImportVar(tag="Popover", alias="UISDKPopover"),
            ImportVar(tag="PopoverTrigger", alias="UISDKPopoverTrigger"),
            ImportVar(tag="PopoverContent", alias="UISDKPopoverContent"),
        ],
    }


def test_popover_beside_a_base_ui_popover_compiles(ui_plugin: UIPlugin):
    """A page with a popover of Base UI and rx.ui.popover imports both: UI SDK's parts under names of their own."""
    component = rx.fragment(
        PopoverRoot.create(),
        rx.ui.popover.root(
            rx.ui.popover.trigger(rx.el.button("B")), rx.ui.popover.content("b")
        ),
    )
    assert [
        imports
        for imports in compile_imports(component._get_all_imports())
        if imports["lib"].endswith("popover")
    ] == [
        {"lib": "@base-ui/react/popover", "default": "", "rest": ["Popover"]},
        {
            "lib": "@ui-sdk/react/popover",
            "default": "",
            "rest": [
                "Popover as UISDKPopover",
                "PopoverContent as UISDKPopoverContent",
                "PopoverTrigger as UISDKPopoverTrigger",
            ],
        },
    ]


# The sides of a popover, in the order of the Literal its field holds: Var
# caches its aliases with Literals that differ only in order as equal, so the
# field gets the order of whichever module wrote Var of these four values first.
SIDES = get_args(get_args(PopoverContent.get_fields()["side"].annotated_type)[0])


def test_popover_has_four_sides():
    assert sorted(SIDES) == ["bottom", "left", "right", "top"]


@pytest.mark.parametrize(
    ("create", "message"),
    [
        (
            lambda: rx.ui.popover.trigger("Open"),
            (
                "rx.ui.popover.trigger: it is rendered as its child, so it needs exactly "
                "one child that is an element, such as a button."
            ),
        ),
        (
            lambda: rx.ui.popover.content(side="above"),  # pyright: ignore[reportArgumentType]
            'rx.ui.popover.content: unknown side "above". The values are '
            + ", ".join(f'"{side}"' for side in SIDES)
            + ".",
        ),
    ],
)
def test_popover_refuses_what_it_cannot_render(
    ui_plugin: UIPlugin, create: Callable[[], Any], message: str
):
    """A trigger without one element to render as, and a side a popover does not have, fail with the name of the component."""
    with pytest.raises(StyleError) as error:
        create()
    assert str(error.value) == message
