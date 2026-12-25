"""Tests for reflex_components_ui.components.resizable."""

from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx

RESIZABLE = "@ui-sdk/react@0.1.0-beta.17/resizable"


class ResizableState(rx.State):
    """What a resizable group is bound to."""

    layout: list[float] = [30, 70]

    @rx.event
    def set_layout(self, layout: list[float]):
        """Follow the group.

        Args:
            layout: Each panel's size in percent.
        """
        self.layout = layout


def test_resizable(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """The parts are those of UI SDK, with its props under its names."""
    component = rx.ui.resizable.root(
        rx.ui.resizable.panel("Files", default_size=35, min_size=20, id="files"),
        rx.ui.resizable.handle(aria_label="Resize files", disabled=False),
        rx.ui.resizable.panel(
            "Editor", max_size="80%", collapsible=True, collapsed_size=0
        ),
        default_layout=[35, 65],
        orientation="vertical",
        disabled=False,
        step=5,
        large_step=20,
        auto_save_id="ide",
        variant="surface",
    )
    assert component.render() == {
        "name": "UISDKResizable",
        "props": [
            'autoSaveId:"ide"',
            "className:sx_b3a335e17f_c",
            "defaultLayout:[35, 65]",
            "disabled:false",
            "largeStep:20",
            'orientation:"vertical"',
            "step:5",
        ],
        "children": [
            {
                "name": "UISDKResizablePanel",
                "props": [
                    "className:sx_d725a3b4b8_c",
                    "defaultSize:35",
                    'id:"files"',
                    "minSize:20",
                    "ref:ref_files",
                ],
                "children": [{"contents": '"Files"'}],
            },
            {
                "name": "UISDKResizableHandle",
                "props": [
                    '"aria-label":"Resize files"',
                    "className:sx_466554140c_c",
                    "disabled:false",
                ],
                "children": [],
            },
            {
                "name": "UISDKResizablePanel",
                "props": [
                    "className:sx_d725a3b4b8_c",
                    "collapsedSize:0",
                    "collapsible:true",
                    'maxSize:"80%"',
                ],
                "children": [{"contents": '"Editor"'}],
            },
        ],
    }
    root, _, handle, _ = declared_styles(component)
    assert (
        root["borderTopColor"],
        root["backgroundColor"],
        handle["width"],
        handle["height"],
        handle["backgroundColor"],
        handle["cursor"],
    ) == (
        "var(--gray-a6)",
        "var(--color-panel-solid)",
        {"default": "1px", "[data-orientation='vertical']": "auto"},
        {"default": "auto", "[data-orientation='vertical']": "1px"},
        {
            "default": "var(--gray-a6)",
            "[data-hovering]": "var(--accent-8)",
            "[data-dragging]": "var(--accent-9)",
            ":focus-visible": "var(--accent-9)",
        },
        {
            "default": "col-resize",
            "[data-orientation='vertical']": "row-resize",
            "[data-disabled]": "var(--cursor-disabled)",
        },
    )


def test_resizable_bound_to_state(ui_plugin: UIPlugin):
    """A group bound to state takes its layout, and hands each change to its handlers."""
    component = rx.ui.resizable.root(
        layout=ResizableState.layout,
        on_layout_change=ResizableState.set_layout,
        on_layout_commit=ResizableState.set_layout,
    )
    # The details of a change follow the layout.
    event = (
        "((_ev_0, _ev_1) => (addEvents([(ReflexEvent("
        '"reflex___state____state.tests___units___reflex_components_ui___'
        'components___test_resizable____resizable_state.set_layout", '
        '({ ["layout"] : _ev_0 }), ({  })))], [_ev_0, _ev_1], ({  }))))'
    )
    assert component.render()["props"] == [
        "className:sx_db09fd5922_c",
        (
            "layout:reflex___state____state__tests___units___reflex_components_ui___"
            "components___test_resizable____resizable_state.layout_rx_state_"
        ),
        f"onLayoutChange:{event}",
        f"onLayoutCommit:{event}",
        # Bound to state, it is shown the layout it last reported until state answers.
        "rxAs:UISDKResizable",
        'rxChange:"onLayoutChange"',
        'rxValue:"layout"',
    ]


def test_resizable_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a resizable group imports the parts it renders from their own entry."""
    component = rx.ui.resizable.root(
        rx.ui.resizable.panel("A"),
        rx.ui.resizable.handle(),
        rx.ui.resizable.panel("B"),
    )
    assert {
        module: names
        for module, names in component._get_all_imports().items()
        if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        RESIZABLE: [
            ImportVar(tag="Resizable", alias="UISDKResizable"),
            ImportVar(tag="ResizablePanel", alias="UISDKResizablePanel"),
            ImportVar(tag="ResizableHandle", alias="UISDKResizableHandle"),
        ],
    }


def test_resizable_refuses_a_variant_it_does_not_have(ui_plugin: UIPlugin):
    """A value a prop does not take fails with the name of the component and the values."""
    with pytest.raises(StyleError) as error:
        rx.ui.resizable.root(variant="soft")  # pyright: ignore[reportArgumentType]
    assert str(error.value) == (
        'rx.ui.resizable.root: unknown variant "soft". The values are "ghost", '
        '"surface".'
    )
