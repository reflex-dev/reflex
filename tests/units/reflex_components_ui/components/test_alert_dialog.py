"""Tests for reflex_components_ui.components.alert_dialog."""

from reflex_components_ui.plugin import UIPlugin

import reflex as rx
from tests.units.reflex_components_ui.render import tree


def test_alert_dialog(ui_plugin: UIPlugin):
    """An alert dialog is the parts of UI SDK: its cancel button takes the focus, as in Radix.

    The action and the cancel button are UI SDK's close buttons; the action
    reports that it confirmed.
    """
    component = rx.ui.alert_dialog.root(
        rx.ui.alert_dialog.trigger(rx.el.button("Delete")),
        rx.ui.alert_dialog.content(
            rx.ui.alert_dialog.title("Sure?"),
            rx.ui.alert_dialog.description("It goes."),
            rx.ui.alert_dialog.cancel(rx.el.button("Keep")),
            rx.ui.alert_dialog.action(rx.el.button("Delete")),
            size="2",
            force_mount=True,
        ),
        default_open=True,
    )
    assert tree(component.render()) == (
        "UISDKAlertDialog",
        ["defaultOpen:true"],
        [
            ("UISDKAlertDialogTrigger", ['render:(jsx("button", ({}), "Delete"))'], []),
            (
                "Fragment",
                [],
                [
                    ("UISDKAlertDialogBackdrop", ["className:sx_dd9768c199_c"], []),
                    (
                        "UISDKAlertDialogContent",
                        [
                            "className:sx_b7708e6de5_c",
                            'initialFocus:"[data-rx-cancel]"',
                            "keepMounted:true",
                        ],
                        [
                            (
                                "UISDKAlertDialogTitle",
                                [
                                    "className:sx_29271ef72f_c",
                                    'render:(jsx("h1", ({})))',
                                ],
                                ['"Sure?"'],
                            ),
                            (
                                "UISDKAlertDialogDescription",
                                ["className:sx_9b5373509f_c"],
                                ['"It goes."'],
                            ),
                            (
                                "UISDKAlertDialogClose",
                                [
                                    '"data-rx-cancel":""',
                                    'render:(jsx("button", ({}), "Keep"))',
                                ],
                                [],
                            ),
                            (
                                "UISDKAlertDialogClose",
                                [
                                    'render:(jsx("button", ({}), "Delete"))',
                                    'value:"confirm"',
                                ],
                                [],
                            ),
                        ],
                    ),
                ],
            ),
        ],
    )


def test_alert_dialog_without_a_cancel_button(ui_plugin: UIPlugin):
    """Without a cancel button, UI SDK gives the focus to the first button that closes it."""
    component = rx.ui.alert_dialog.content(
        rx.ui.alert_dialog.action(rx.el.button("Fine"))
    )
    assert tree(component.render())[2][1][1] == ["className:sx_ee062dec20_c"]
