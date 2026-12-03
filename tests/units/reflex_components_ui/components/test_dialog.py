"""Tests for reflex_components_ui.components.dialog."""

from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui import tokens
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx

DIALOG = "@ui-sdk/react@0.1.0-beta.17/dialog"


class DialogState(rx.State):
    """What a dialog is bound to."""

    open: bool = False

    @rx.event
    def set_open(self, open: bool):
        """Follow the dialog.

        Args:
            open: Whether it is open.
        """
        self.open = open


def test_dialog(ui_plugin: UIPlugin):
    """A dialog is the parts of UI SDK: a backdrop over the page, and its content, the panel.

    The trigger and the close button render as their child, the title as a
    heading of the first level, and the root renders no element.
    """
    component = rx.ui.dialog.root(
        rx.ui.dialog.trigger(rx.el.button("Open")),
        rx.ui.dialog.content(
            rx.ui.dialog.title("Title"),
            rx.ui.dialog.description("Text"),
            rx.ui.dialog.close(rx.el.button("Close")),
            size="2",
        ),
        default_open=True,
    )
    assert component.render() == {
        "name": "UISDKDialog",
        "props": ["defaultOpen:true"],
        "children": [
            {
                "name": "UISDKDialogTrigger",
                "props": ['render:(jsx("button", ({}), "Open"))'],
                "children": [],
            },
            {
                "name": "Fragment",
                "props": [],
                "children": [
                    {
                        "name": "UISDKDialogBackdrop",
                        "props": ["className:sx_dd9768c199_c"],
                        "children": [],
                    },
                    {
                        "name": "UISDKDialogContent",
                        "props": ["className:sx_b7708e6de5_c"],
                        "children": [
                            {
                                "name": "UISDKDialogTitle",
                                "props": [
                                    "className:sx_29271ef72f_c",
                                    'render:(jsx("h1", ({})))',
                                ],
                                "children": [{"contents": '"Title"'}],
                            },
                            {
                                "name": "UISDKDialogDescription",
                                "props": ["className:sx_9b5373509f_c"],
                                "children": [{"contents": '"Text"'}],
                            },
                            {
                                "name": "UISDKDialogClose",
                                "props": ['render:(jsx("button", ({}), "Close"))'],
                                "children": [],
                            },
                        ],
                    },
                ],
            },
        ],
    }


def test_dialog_bound_to_state(ui_plugin: UIPlugin):
    """A dialog bound to state takes whether it is open from it.

    The events Radix fires on the content are called by the reason UI SDK
    gives for a change of the dialog.
    """
    component = rx.ui.dialog.root(
        rx.ui.dialog.content(
            "x",
            on_escape_key_down=DialogState.set_open(False),
            on_open_auto_focus=rx.console_log("in"),
        ),
        open=DialogState.open,
        on_open_change=DialogState.set_open,
    )
    handler = (
        '"reflex___state____state.tests___units___reflex_components_ui___'
        'components___test_dialog____dialog_state.set_open"'
    )
    assert component.render()["props"] == [
        (
            "onOpenChange:((value, details) => { const change = ((_ev_0, _ev_1) => "
            f'(addEvents([(ReflexEvent({handler}, ({{ ["open"] : _ev_0 }}), '
            "({  })))], [_ev_0, _ev_1], ({  })))), openAutoFocus = ((...args) => "
            '(addEvents([(ReflexEvent("_call_function", ({ ["function"] : '
            '(() => (console?.["log"]("in"))), ["callback"] : null }), ({  })))], '
            "args, ({  })))), closeAutoFocus = undefined, escape = ((...args) => "
            f'(addEvents([(ReflexEvent({handler}, ({{ ["open"] : false }}), '
            "({  })))], args, ({  })))), outside = undefined, "
            "focusOutside = undefined, interact = undefined; "
            'if (details?.reason === "escape-key") escape?.(); '
            'if (details?.reason === "outside-press") { outside?.(); interact?.(); } '
            'if (details?.reason === "focus-out") { focusOutside?.(); interact?.(); } '
            "change?.(value, details); if (value) openAutoFocus?.(); else closeAutoFocus?.(); })"
        ),
        (
            "open:reflex___state____state__tests___units___reflex_components_ui___"
            "components___test_dialog____dialog_state.open_rx_state_"
        ),
        "rxAs:UISDKDialog",
        'rxChange:"onOpenChange"',
        'rxValue:"open"',
    ]


def test_dialog_trigger_keeps_the_styles_of_its_child(
    ui_plugin: UIPlugin, compiled: Callable[[Any], Any]
):
    """The element a trigger renders as is styled by the page, as a child is."""
    trigger = compiled(rx.ui.dialog.trigger(rx.ui.button("Open")))
    (button,) = trigger._get_components_in_props()
    assert trigger.render()["props"] == [
        f'render:(jsx(UISDKButton, ({{className:{button._emit().classes}}}), "Open"))'
    ]
    assert trigger._get_all_custom_code() == button._get_all_custom_code()


def test_dialog_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a dialog imports its parts from UI SDK, pinned, and no script."""
    component = rx.ui.dialog.root(
        rx.ui.dialog.trigger(rx.el.button("Open")), rx.ui.dialog.content("x")
    )
    imports = component._get_all_imports()
    assert {
        module: names
        for module, names in imports.items()
        if "ui-sdk" in module or "behaviors" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        DIALOG: [
            ImportVar(tag="Dialog", alias="UISDKDialog"),
            ImportVar(tag="DialogTrigger", alias="UISDKDialogTrigger"),
            ImportVar(tag="DialogBackdrop", alias="UISDKDialogBackdrop"),
            ImportVar(tag="DialogContent", alias="UISDKDialogContent"),
        ],
    }


@pytest.mark.parametrize(
    ("create", "message"),
    [
        (
            lambda: rx.ui.dialog.trigger("Open"),
            (
                "rx.ui.dialog.trigger: it is rendered as its child, so it needs exactly "
                "one child that is an element, such as a button."
            ),
        ),
        (
            lambda: rx.ui.dialog.close(rx.el.button("a"), rx.el.button("b")),
            (
                "rx.ui.dialog.close: it is rendered as its child, so it needs exactly "
                "one child that is an element, such as a button."
            ),
        ),
        (
            lambda: rx.ui.dialog.content(size="9"),  # pyright: ignore[reportArgumentType]
            'rx.ui.dialog.content: unknown size "9". The values are "1", "2", "3", "4".',
        ),
    ],
)
def test_dialog_refuses_what_it_cannot_render(
    ui_plugin: UIPlugin, create: Callable[[], Any], message: str
):
    """A trigger without one element to render as, and a size a dialog does not have, fail with the name of the component."""
    with pytest.raises(StyleError) as error:
        create()
    assert str(error.value) == message


@pytest.mark.parametrize("namespace", ["dialog", "alert_dialog"])
def test_dialog_description_takes_the_props_of_text(
    ui_plugin: UIPlugin,
    declared_styles: Callable[[Any], list[dict[str, Any]]],
    namespace: str,
):
    """A description is text, as in Radix Themes: it takes the props of rx.ui.text.

    Args:
        ui_plugin: The plugin that compiles rx.ui styles.
        declared_styles: Collects the style each rx.ui element declares.
        namespace: The dialog the description is part of.
    """
    props: dict[str, Any] = {
        "size": "2",
        "weight": "medium",
        "color_scheme": "gray",
        "high_contrast": True,
    }
    description = getattr(rx.ui, namespace).description("Text", **props)
    assert declared_styles(description) == declared_styles(rx.ui.text("Text", **props))


@pytest.mark.parametrize("namespace", ["dialog", "alert_dialog"])
def test_dialog_title_takes_the_props_of_a_heading(
    ui_plugin: UIPlugin,
    declared_styles: Callable[[Any], list[dict[str, Any]]],
    namespace: str,
):
    """A title is a heading, as in Radix Themes, with the room below it a title has.

    Args:
        ui_plugin: The plugin that compiles rx.ui styles.
        declared_styles: Collects the style each rx.ui element declares.
        namespace: The dialog the title is part of.
    """
    props: dict[str, Any] = {"size": "3", "weight": "medium", "align": "center"}
    title = getattr(rx.ui, namespace).title("Title", **props)
    [heading] = declared_styles(rx.ui.heading("Title", trim="start", **props))
    margin_bottom = heading["marginBottom"]
    assert declared_styles(title) == [
        {**heading, "marginBottom": {**margin_bottom, "default": tokens.space[3]}}
    ]
