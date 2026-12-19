"""Tests for reflex_components_ui.components.toolbar."""

from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx

TOOLBAR = "@ui-sdk/react@0.1.0-beta.17/toolbar"

# What the field of the toolbar bound to state holds.
QUERY = (
    "reflex___state____state__tests___units___reflex_components_ui___"
    "components___test_toolbar____toolbar_state.query_rx_state_"
)


class ToolbarState(rx.State):
    """What a toolbar is bound to."""

    query: str = ""

    @rx.event
    def set_query(self, query: str):
        """Follow the field of the toolbar.

        Args:
            query: What the field holds.
        """
        self.query = query


def test_toolbar(ui_plugin: UIPlugin):
    """The parts are those of UI SDK, under its names, with the props it takes."""
    component = rx.ui.toolbar.root(
        rx.ui.toolbar.group(
            rx.ui.toolbar.button("Bold", id="bold"),
            rx.ui.toolbar.button(
                "Italic",
                variant="soft",
                size="1",
                disabled=True,
                focusable_when_disabled=False,
            ),
            aria_label="Format",
            disabled=False,
        ),
        rx.ui.toolbar.separator(),
        rx.ui.toolbar.link("Help", href="/help"),
        rx.ui.toolbar.input(placeholder="Find", focusable_when_disabled=True),
        aria_label="Editor",
        size="3",
        variant="soft",
        orientation="vertical",
        loop=False,
        disabled=False,
    )
    assert component.render() == {
        "name": "UISDKToolbar",
        "props": [
            '"aria-label":"Editor"',
            "className:sx_f1cd1fb482_c",
            "disabled:false",
            "loop:false",
            'orientation:"vertical"',
        ],
        "children": [
            {
                "name": "UISDKToolbarGroup",
                "props": [
                    '"aria-label":"Format"',
                    "className:sx_6679c844fb_c",
                    "disabled:false",
                ],
                "children": [
                    {
                        "name": "UISDKToolbarButton",
                        "props": [
                            "className:sx_aeb98ae71e_c",
                            'id:"bold"',
                            "ref:ref_bold",
                        ],
                        "children": [{"contents": '"Bold"'}],
                    },
                    {
                        "name": "UISDKToolbarButton",
                        "props": [
                            "className:sx_aa7ade5794_c",
                            "disabled:true",
                            "focusableWhenDisabled:false",
                        ],
                        "children": [{"contents": '"Italic"'}],
                    },
                ],
            },
            {
                "name": "UISDKToolbarSeparator",
                "props": ["className:sx_6595364911_c"],
                "children": [],
            },
            {
                "name": "UISDKToolbarLink",
                "props": ["className:sx_aeb98ae71e_c", 'href:"/help"'],
                "children": [{"contents": '"Help"'}],
            },
            {
                "name": "UISDKToolbarInput",
                "props": [
                    "className:sx_9826122515_c",
                    "focusableWhenDisabled:true",
                    'placeholder:"Find"',
                ],
                "children": [],
            },
        ],
    }


def test_toolbar_items_take_its_size(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """An item is a ghost button of rx.ui of the toolbar's size, unless given its own.

    It keeps to its own room: a ghost button reaches beyond its box.
    """
    component = rx.ui.toolbar.root(
        rx.ui.toolbar.button("Bold"),
        rx.ui.toolbar.button("Italic", variant="soft", size="1"),
        size="3",
        variant="soft",
    )
    root, ghost, soft = declared_styles(component)
    assert (
        root["--toolbar-item-height"],
        root["backgroundColor"],
        ghost["--base-button-height"],
        ghost["marginTop"],
        ghost["backgroundColor"]["default"],
        soft["--base-button-height"],
        soft["backgroundColor"]["default"],
    ) == (
        "var(--space-7)",
        "var(--gray-a3)",
        "var(--space-7)",
        "0",
        "transparent",
        "var(--space-5)",
        "var(--accent-a3)",
    )


def test_toolbar_separator_runs_across_it(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """UI SDK says which way the line runs: upright unless it runs along."""
    (separator,) = declared_styles(rx.ui.toolbar.separator())
    assert (separator["width"], separator["height"]) == (
        {"default": "1px", "[data-orientation='horizontal']": "auto"},
        {"default": "auto", "[data-orientation='horizontal']": "1px"},
    )


def test_toolbar_link_renders_as_its_child(ui_plugin: UIPlugin):
    """A link given as_child renders as the link of the app, through UI SDK's render."""
    component = rx.ui.toolbar.link(rx.el.a("Docs", href="/docs"), as_child=True)
    assert component.render() == {
        "name": "UISDKToolbarLink",
        "props": [
            "className:sx_875815e72f_c",
            'render:(jsx(ReactRouterLink, ({to:"/docs"}), "Docs"))',
        ],
        "children": [],
    }
    with pytest.raises(StyleError) as error:
        rx.ui.toolbar.link("Docs", "Help", as_child=True)
    assert str(error.value) == (
        "rx.ui.toolbar.link: it is rendered as its child, so it needs exactly "
        "one child that is an element."
    )


def test_toolbar_input_bound_to_state(ui_plugin: UIPlugin):
    """A field a state controls is wrapped to keep what is typed while the state catches up, as an input is."""
    component = rx.ui.toolbar.input(
        value=ToolbarState.query,
        on_change=ToolbarState.set_query,
        debounce_timeout=500,
    )
    assert component.render() == {
        "name": "DebounceInput",
        "props": [
            "className:sx_9826122515_c",
            "debounceTimeout:500",
            "element:UISDKToolbarInput",
            (
                "onChange:((_e) => (addEvents([(ReflexEvent("
                '"reflex___state____state.tests___units___reflex_components_ui___'
                'components___test_toolbar____toolbar_state.set_query", '
                '({ ["query"] : _e?.["target"]?.["value"] }), ({  })))], [_e], ({  }))))'
            ),
            f'value:(isNotNullOrUndefined({QUERY}) ? {QUERY} : "")',
        ],
        "children": [],
    }


def test_toolbar_input_not_bound_is_the_field_itself(ui_plugin: UIPlugin):
    """A field no state controls has no wrapper, and the props of one go nowhere."""
    component = rx.ui.toolbar.input(placeholder="Find", debounce_timeout=500)
    assert component.render() == {
        "name": "UISDKToolbarInput",
        "props": ["className:sx_9826122515_c", 'placeholder:"Find"'],
        "children": [],
    }


def test_toolbar_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a toolbar imports the parts it renders from their own entry."""
    component = rx.ui.toolbar.root(
        rx.ui.toolbar.button("Bold"), rx.ui.toolbar.separator()
    )
    assert {
        module: names
        for module, names in component._get_all_imports().items()
        if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        TOOLBAR: [
            ImportVar(tag="Toolbar", alias="UISDKToolbar"),
            ImportVar(tag="ToolbarButton", alias="UISDKToolbarButton"),
            ImportVar(tag="ToolbarSeparator", alias="UISDKToolbarSeparator"),
        ],
    }


def test_toolbar_refuses_a_size_it_does_not_have(ui_plugin: UIPlugin):
    """A value a prop does not take fails with the name of the component and the values."""
    with pytest.raises(StyleError) as error:
        rx.ui.toolbar.root(size="4")  # pyright: ignore[reportArgumentType]
    assert str(error.value) == (
        'rx.ui.toolbar.root: unknown size "4". The values are "1", "2", "3".'
    )
