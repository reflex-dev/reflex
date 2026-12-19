"""Tests for reflex_components_ui.components.drawer."""

from typing import Any

from reflex_components_ui.plugin import UIPlugin

import reflex as rx
from tests.units.reflex_components_ui.render import tree

STATE = (
    "tests___units___reflex_components_ui___components___test_drawer____drawer_state"
)


class DrawerState(rx.State):
    """What a drawer reports to."""

    settled: bool = False

    @rx.event
    def set_settled(self, settled: bool):
        """Follow the drawer.

        Args:
            settled: Whether it is open, once it has slid.
        """
        self.settled = settled


def test_drawer(ui_plugin: UIPlugin):
    """A drawer is the parts of UI SDK: the edge it comes from is its side.

    The props of vaul UI SDK has no use for are left out, the end of its
    slide is UI SDK's ``onOpenChangeComplete``, a portal is nothing, and a
    close button told not to render as its child is a button of its own.
    """
    component = rx.ui.drawer.root(
        rx.ui.drawer.trigger(rx.el.button("Open")),
        rx.ui.drawer.portal(
            rx.ui.drawer.overlay(),
            rx.ui.drawer.content(
                rx.ui.drawer.handle(),
                rx.ui.drawer.title("Files"),
                rx.ui.drawer.description("Yours."),
                rx.ui.drawer.close("Done", as_child=False),
            ),
        ),
        direction="left",
        modal=False,
        dismissible=False,
        handle_only=True,
        snap_points=[0.5, 1],
        on_animation_end=DrawerState.set_settled,
    )
    assert tree(component.render()) == (
        "UISDKDrawer",
        [
            "dismissible:false",
            "modal:false",
            (
                "onOpenChangeComplete:((_ev_0) => (addEvents([(ReflexEvent("
                f'"reflex___state____state.{STATE}.set_settled", '
                '({ ["settled"] : _ev_0 }), ({  })))], [_ev_0], ({  }))))'
            ),
            'side:"left"',
            "snapPoints:[0.5, 1]",
        ],
        [
            ("UISDKDrawerTrigger", ['render:(jsx("button", ({}), "Open"))'], []),
            (
                "Fragment",
                [],
                [
                    ("UISDKDrawerBackdrop", ["className:sx_165a6b083a_c"], []),
                    (
                        "UISDKDrawerContent",
                        ["className:sx_437e11b6f7_c"],
                        [
                            (
                                "UISDKDrawerHandle",
                                ["className:sx_c352e99684_c"],
                                [
                                    (
                                        '"span"',
                                        [
                                            '"aria-hidden":true',
                                            "className:sx_90a94c0153_c",
                                        ],
                                        [],
                                    )
                                ],
                            ),
                            (
                                "UISDKDrawerTitle",
                                ["className:sx_0590ef4057_c"],
                                ['"Files"'],
                            ),
                            (
                                "UISDKDrawerDescription",
                                ["className:sx_faadb9eee6_c"],
                                ['"Yours."'],
                            ),
                            ("UISDKDrawerClose", [], ['"Done"']),
                        ],
                    ),
                ],
            ),
        ],
    )


def test_drawer_content_is_sized_and_rounded_by_its_edge(ui_plugin: UIPlugin):
    """A panel from the top or the bottom is as wide as the page, one from a side as tall; the corners away from its edge are round."""
    keys = (
        "width",
        "height",
        "maxHeight",
        "borderTopLeftRadius",
        "borderTopRightRadius",
        "borderBottomLeftRadius",
        "borderBottomRightRadius",
    )
    corner = "var(--radius-5)"
    panels = {}
    for side in ("bottom", "left"):
        root = rx.ui.drawer.root(rx.ui.drawer.content(), direction=side)
        content: Any = root.children[0]
        style = content._element_styles().style.style
        panels[side] = {key: style.get(key) for key in keys}
    assert panels == {
        "bottom": {
            "width": "100%",
            # What continues the panel past its edge, as tall as it may be.
            "height": {"::after": "200%"},
            "maxHeight": "96vh",
            "borderTopLeftRadius": corner,
            "borderTopRightRadius": corner,
            "borderBottomLeftRadius": None,
            "borderBottomRightRadius": None,
        },
        "left": {
            "width": {"default": "min(400px, 90vw)", "::after": "200%"},
            "height": "100%",
            "maxHeight": None,
            "borderTopLeftRadius": None,
            "borderTopRightRadius": corner,
            "borderBottomLeftRadius": None,
            "borderBottomRightRadius": corner,
        },
    }
