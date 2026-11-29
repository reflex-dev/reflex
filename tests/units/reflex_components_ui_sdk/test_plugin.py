"""Tests for reflex_components_ui_sdk.plugin."""

from pathlib import Path

from reflex_components_ui_sdk import define_primitive, js, slot
from reflex_components_ui_sdk.plugin import UISDKPlugin, add_layer_order


def test_add_layer_order():
    """The layer of UI SDK is placed under rx.ui's, ahead of the imports, once."""
    stylesheet = (
        "@layer __reflex_base;\n"
        "@import url('../reflex-ui/base.css');\n"
        "@import url('./__reflex_style_reset.css');"
    )
    ordered = (
        "@layer __reflex_base;\n"
        "@layer __reflex_base, theme, base, ui-sdk, reflex-ui, components, utilities;\n"
        "@import url('../reflex-ui/base.css');\n"
        "@import url('./__reflex_style_reset.css');"
    )
    assert add_layer_order(stylesheet) == ordered
    assert add_layer_order(ordered) == ordered
    assert add_layer_order("") == (
        "@layer __reflex_base, theme, base, ui-sdk, reflex-ui, components, utilities;"
    )


def test_static_assets():
    """The plugin writes the module of each primitive, and nothing without one."""
    plugin = UISDKPlugin()
    assert plugin.get_static_assets() == []
    define_primitive(
        "mute-button",
        state=lambda options: {"muted": False},
        slots={
            "root": slot(attrs=lambda state: {"aria-pressed": js.string(state.muted)})
        },
    ).create_parts(root="button")
    assert plugin.get_static_assets() == [
        (
            Path("reflex-ui-sdk/primitives/mute-button.js"),
            (
                'import { definePrimitive } from "@ui-sdk/core";\n'
                'import { createParts } from "@ui-sdk/react/primitive";\n'
                "export const muteButton = definePrimitive({\n"
                '  name: "mute-button",\n'
                "  state: (options) => ({ muted: false }),\n"
                "  slots: (slot) => ({ root: slot({ attrs: (state) => "
                '({ "aria-pressed": String(state.muted) }) }) }),\n'
                "});\n"
                "export const { Root: MuteButtonRoot } = "
                'createParts(muteButton, { root: "button" });\n'
            ),
        )
    ]


def test_pre_compile():
    """The plugin places its layer in the root stylesheet."""
    tasks = []
    UISDKPlugin().pre_compile(add_modify_task=lambda *task: tasks.append(task))
    assert tasks == [("styles/__reflex_global_styles.css", add_layer_order)]
