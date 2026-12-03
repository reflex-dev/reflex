"""Tests for reflex_components_ui.components.tabs."""

from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.config import get_config
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx

TABS = "@ui-sdk/react@0.1.0-beta.17/tabs"


class TabsState(rx.State):
    """What tabs are bound to."""

    tab: str = "two"

    @rx.event
    def set_tab(self, tab: str):
        """Follow the tabs.

        Args:
            tab: The value of the selected tab.
        """
        self.tab = tab


def _trigger(text: str, class_name: str, *props: str) -> dict[str, Any]:
    """The render of a trigger: a tab of UI SDK around its text twice.

    Args:
        text: The text of the trigger.
        class_name: The expression of its class names.
        *props: Its other props, in order.

    Returns:
        The render.
    """
    return {
        "name": "UISDKTabsTab",
        "props": [f"className:{class_name}", *props],
        "children": [
            {
                "name": '"span"',
                "props": ["className:sx_dc646325ab_c"],
                "children": [{"contents": f'"{text}"'}],
            },
            {
                "name": '"span"',
                "props": ['"aria-hidden":true', "className:sx_09d7e7be39_c"],
                "children": [{"contents": f'"{text}"'}],
            },
        ],
    }


def test_tabs(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """The parts are those of UI SDK, under its names for the props of Radix.

    The orientation reaches the parts as a variant of their look, and the
    root as a prop. Whether the arrow keys go round moves from the list to
    the root, and a panel kept mounted is ``keepMounted``.
    """
    component = rx.ui.tabs.root(
        rx.ui.tabs.list(
            rx.ui.tabs.trigger("One", value="one", color_scheme="ruby"),
            rx.ui.tabs.trigger("Two", value="two", disabled=True, id="second"),
            size="1",
            loop=False,
        ),
        rx.ui.tabs.content("First", value="one", margin="1px"),
        rx.ui.tabs.content("Second", value="two", id="panel", force_mount=True),
        default_value="one",
        orientation="vertical",
        dir="rtl",
        activation_mode="manual",
        id="tabs",
    )
    assert component.render() == {
        "name": "UISDKTabs",
        "props": [
            'activation:"manual"',
            "className:sx_293eff2a48_c",
            'defaultValue:"one"',
            'dir:"rtl"',
            'id:"tabs"',
            "loop:false",
            'orientation:"vertical"',
            "ref:ref_tabs",
        ],
        "children": [
            {
                "name": "UISDKTabsList",
                "props": ['"aria-orientation":"vertical"', "className:sx_52bb344f95_c"],
                "children": [
                    _trigger(
                        "One",
                        'sx_0aec0aad8f_c + " " + reflexUIClasses_e201574881',
                        'value:"one"',
                    ),
                    _trigger(
                        "Two",
                        "sx_0aec0aad8f_c",
                        "disabled:true",
                        'id:"second"',
                        "ref:ref_second",
                        'value:"two"',
                    ),
                ],
            },
            {
                "name": "UISDKTabsPanel",
                "props": ["className:sx_f078fdbeec_c", 'value:"one"'],
                "children": [{"contents": '"First"'}],
            },
            {
                "name": "UISDKTabsPanel",
                "props": [
                    "className:sx_dd03223cd1_c",
                    'id:"panel"',
                    "keepMounted:true",
                    "ref:ref_panel",
                    'value:"two"',
                ],
                "children": [{"contents": '"Second"'}],
            },
        ],
    }
    styles = declared_styles(component)
    assert (styles[0]["display"], styles[1]["display"], styles[2]["width"]) == (
        "flex",
        {"default": "block", "::-webkit-scrollbar": "none"},
        "100%",
    )


def test_tabs_list_says_its_orientation(ui_plugin: UIPlugin):
    """The list says it is horizontal, as Radix does: UI SDK says only a vertical one.

    Horizontal tabs have no look of their own, and no class name.
    """
    component = rx.ui.tabs.root(rx.ui.tabs.list(), rx.ui.tabs.content("x", value="a"))
    rendered = component.render()
    assert (rendered["props"], rendered["children"][0]["props"]) == (
        [],
        ['"aria-orientation":"horizontal"', "className:sx_4f6024971d_c"],
    )


def test_tabs_bound_to_state(ui_plugin: UIPlugin):
    """Tabs bound to state take its value, and hand a change to their handler."""
    component = rx.ui.tabs.root(
        rx.ui.tabs.list(rx.ui.tabs.trigger("One", value="one")),
        value=TabsState.tab,
        on_change=TabsState.set_tab,
    )
    assert component.render()["props"] == [
        (
            "onValueChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("
            '"reflex___state____state.tests___units___reflex_components_ui___'
            'components___test_tabs____tabs_state.set_tab", ({ ["tab"] : _ev_0 }), '
            "({  })))], [_ev_0, _ev_1], ({  }))))"
        ),
        "rxAs:UISDKTabs",
        'rxChange:"onValueChange"',
        'rxValue:"value"',
        (
            "value:reflex___state____state__tests___units___reflex_components_ui___"
            "components___test_tabs____tabs_state.tab_rx_state_"
        ),
    ]


def test_tabs_import_ui_sdk(ui_plugin: UIPlugin):
    """A page with tabs imports the parts it renders from UI SDK, pinned, and no script."""
    component = rx.ui.tabs.root(
        rx.ui.tabs.list(rx.ui.tabs.trigger("One", value="one")),
        rx.ui.tabs.content("First", value="one"),
    )
    imports = component._get_all_imports()
    assert {
        module: names
        for module, names in imports.items()
        if "ui-sdk" in module or "behaviors" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        TABS: [
            ImportVar(tag="Tabs", alias="UISDKTabs"),
            ImportVar(tag="TabsList", alias="UISDKTabsList"),
            ImportVar(tag="TabsTab", alias="UISDKTabsTab"),
            ImportVar(tag="TabsPanel", alias="UISDKTabsPanel"),
        ],
    }


def test_tabs_refuse_a_size_they_do_not_have(ui_plugin: UIPlugin):
    """A value a prop does not take fails with the name of the component and the values."""
    with pytest.raises(StyleError) as error:
        rx.ui.tabs.list(size="3")  # pyright: ignore[reportArgumentType]
    assert str(error.value) == (
        'rx.ui.tabs.list: unknown size "3". The values are "1", "2".'
    )


def test_tabs_trigger_shows_its_text_once_without_radixs_look(
    monkeypatch: pytest.MonkeyPatch,
):
    """Only Radix's look keeps a copy of the text to hold a trigger's room.

    The copy, in the weight of a selected trigger, keeps the trigger as wide
    when it is selected, and only Radix's look hides it: with no look, the
    trigger renders its text once.
    """
    monkeypatch.setattr(
        get_config(), "plugins", [UIPlugin(theme=rx.ui.Theme(look="none"))]
    )
    assert rx.ui.tabs.trigger("Mixer", value="mixer").render() == {
        "name": "UISDKTabsTab",
        "props": ['value:"mixer"'],
        "children": [
            {"name": '"span"', "props": [], "children": [{"contents": '"Mixer"'}]}
        ],
    }
