"""Tests for reflex_components_ui.components.trigger_menu."""

from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.config import get_config
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError
from reflex_components_ui.themes import LiteralLook

import reflex as rx

TRIGGER_MENU = "@ui-sdk/react@0.1.0-beta.17/trigger-menu"

tm = rx.ui.trigger_menu


class TriggerMenuState(rx.State):
    """What a trigger menu is bound to."""

    @rx.event
    def mention(self, value: str, arguments: dict[str, str]):
        """Follow a choice.

        Args:
            value: The value of the chosen item.
            arguments: The arguments typed for it.
        """

    @rx.event
    def query(self, query: str):
        """Follow the text after the trigger.

        Args:
            query: The text.
        """


def _content(class_name: str, *children: Any, **props: str) -> dict[str, Any]:
    """The render of the content: what it holds inside what scrolls it.

    Args:
        class_name: The class names of the content.
        *children: The renders of what it holds.
        **props: Its placement and other props, by name.

    Returns:
        The render.
    """
    return {
        "name": "UISDKTriggerMenuContent",
        "props": sorted([f"className:{class_name}", *props.values()]),
        "children": [
            {
                "name": '"div"',
                "props": ["className:sx_b8ae355be2_c"],
                "children": [
                    {
                        "name": '"div"',
                        "props": ["className:sx_453162d43a_c"],
                        "children": list(children),
                    }
                ],
            }
        ],
    }


def test_trigger_menu(ui_plugin: UIPlugin):
    """The parts are those of UI SDK, the items in the look of a menu's.

    The keys of the triggers are written as UI SDK spells them.
    """
    component = tm.root(
        tm.input(placeholder="Message", rows=3, size="1", variant="soft", name="m"),
        tm.hint(),
        tm.status(),
        tm.content(
            tm.empty("Nobody"),
            tm.list(
                tm.group(
                    tm.group_label("People"),
                    tm.item(
                        tm.item_icon("@", mirror=True),
                        "Hollis",
                        value="hollis",
                        label="Hollis",
                        keywords=["h"],
                    ),
                    tm.separator(),
                    tm.item("Nina", value="nina", disabled=True),
                ),
            ),
            size="1",
            variant="soft",
            side="top",
            keep_mounted=True,
        ),
        triggers=[
            {
                "char": "/",
                "boundary": "start",
                "max_length": 20,
                "items": [
                    {
                        "value": "status",
                        "label": "status",
                        "arguments": [{"name": "s", "allow_custom_value": False}],
                    }
                ],
            }
        ],
        auto_highlight=False,
        loop=False,
        shortcut="mod+k",
        status="idle",
    )
    assert component.render() == {
        "name": "UISDKTriggerMenu",
        "props": [
            "autoHighlight:false",
            "loop:false",
            'shortcut:"mod+k"',
            'status:"idle"',
            (
                'triggers:[({ ["char"] : "/", ["boundary"] : "start", ["maxLength"] '
                ': 20, ["items"] : [({ ["value"] : "status", ["label"] : "status", '
                '["arguments"] : [({ ["name"] : "s", ["allowCustomValue"] : false '
                "})] })] })]"
            ),
        ],
        "children": [
            {
                "name": "UISDKTriggerMenuInput",
                "props": [
                    "className:sx_d0750d31f9_c",
                    'name:"m"',
                    'placeholder:"Message"',
                    "rows:3",
                ],
                "children": [],
            },
            {
                "name": "UISDKTriggerMenuHint",
                "props": ["className:sx_9f73c213f6_c"],
                "children": [],
            },
            {
                "name": "UISDKTriggerMenuStatus",
                "props": ["className:sx_43e839d7ce_c"],
                "children": [],
            },
            _content(
                "sx_94fcdb63b8_c",
                {
                    "name": "UISDKTriggerMenuEmpty",
                    "props": ["className:sx_261e57014d_c"],
                    "children": [{"contents": '"Nobody"'}],
                },
                {
                    "name": "UISDKTriggerMenuList",
                    # Its items have the look of the menu: it takes none.
                    "props": ["className:sx_44e48ef205_c"],
                    "children": [
                        {
                            "name": "UISDKTriggerMenuGroup",
                            "props": [],
                            "children": [
                                {
                                    "name": "UISDKTriggerMenuGroupLabel",
                                    "props": ["className:sx_b13742d240_c"],
                                    "children": [{"contents": '"People"'}],
                                },
                                {
                                    "name": "UISDKTriggerMenuItem",
                                    "props": [
                                        "className:sx_5c93cdaf19_c",
                                        'keywords:["h"]',
                                        'label:"Hollis"',
                                        'value:"hollis"',
                                    ],
                                    "children": [
                                        {
                                            "name": "UISDKTriggerMenuItemIcon",
                                            "props": [
                                                "className:sx_99927af2f0_c",
                                                "mirror:true",
                                            ],
                                            "children": [{"contents": '"@"'}],
                                        },
                                        {"contents": '"Hollis"'},
                                    ],
                                },
                                {
                                    "name": "UISDKTriggerMenuSeparator",
                                    "props": ["className:sx_834f03d11d_c"],
                                    "children": [],
                                },
                                {
                                    "name": "UISDKTriggerMenuItem",
                                    "props": [
                                        "className:sx_5c93cdaf19_c",
                                        "disabled:true",
                                        'value:"nina"',
                                    ],
                                    "children": [{"contents": '"Nina"'}],
                                },
                            ],
                        }
                    ],
                },
                align='align:"start"',
                collision="collisionPadding:10",
                keep="keepMounted:true",
                side='side:"top"',
                offset="sideOffset:4",
            ),
        ],
    }


def test_trigger_menu_in_one_call(ui_plugin: UIPlugin):
    """The one-call form is a field, a status and a list of the triggers' data items.

    UI SDK renders the data items in the list; the props that are not the
    root's are the field's.
    """
    component = tm(
        triggers=[{"char": "@", "items": ["ann"]}],
        empty="No one",
        placeholder="Hi",
        id="message",
    )
    assert component.render() == {
        "name": "UISDKTriggerMenu",
        "props": ['triggers:[({ ["char"] : "@", ["items"] : ["ann"] })]'],
        "children": [
            {
                "name": "UISDKTriggerMenuInput",
                "props": [
                    "className:sx_06cbeb02a6_c",
                    'id:"message"',
                    'placeholder:"Hi"',
                    "ref:ref_message",
                ],
                "children": [],
            },
            {
                "name": "UISDKTriggerMenuStatus",
                "props": ["className:sx_43e839d7ce_c"],
                "children": [],
            },
            _content(
                "sx_cf3c9fe7e2_c",
                {
                    "name": "UISDKTriggerMenuEmpty",
                    "props": ["className:sx_261e57014d_c"],
                    "children": [{"contents": '"No one"'}],
                },
                # UI SDK renders the data items itself, groups and separators
                # included; base.css gives them the look of a menu.
                {
                    "name": "UISDKTriggerMenuList",
                    "props": [
                        "className:sx_44e48ef205_c",
                        '"data-rx-trigger-menu-list":true',
                    ],
                    "children": [],
                },
                align='align:"start"',
                collision="collisionPadding:10",
                side='side:"bottom"',
                offset="sideOffset:4",
            ),
        ],
    }


@pytest.mark.parametrize(
    ("look", "highlight"),
    [
        ({}, ("var(--accent-9)", "var(--accent-contrast)")),
        ({"variant": "soft"}, ("var(--accent-a4)", "currentColor")),
        ({"high_contrast": True}, ("var(--accent-12)", "var(--accent-1)")),
    ],
)
def test_trigger_menu_data_items_take_the_look_of_the_content(
    ui_plugin: UIPlugin,
    declared_styles: Callable[[Any], list[dict[str, Any]]],
    look: dict[str, Any],
    highlight: tuple[str, str],
):
    """The list hands the items UI SDK renders the highlight the content's look gives."""
    content = tm.content(tm.list(), **look)
    styles = declared_styles(content)[-1]
    assert (
        styles["--rx-trigger-menu-highlight-background"],
        styles["--rx-trigger-menu-highlight-color"],
    ) == highlight


def test_trigger_menu_grouped_data_is_rendered_by_ui_sdk(ui_plugin: UIPlugin):
    """Groups, their labels and separators reach UI SDK as data, which lists them itself."""
    component = tm(
        triggers=[
            {
                "char": "@",
                "items": [
                    {"type": "group", "label": "People", "items": ["ann", "bo"]},
                    {"type": "separator"},
                    {"type": "group", "label": "Teams", "items": ["design"]},
                ],
            }
        ]
    )
    rendered = component.render()
    assert rendered["props"] == [
        (
            'triggers:[({ ["char"] : "@", ["items"] : [({ ["type"] : "group", '
            '["label"] : "People", ["items"] : ["ann", "bo"] }), ({ ["type"] : '
            '"separator" }), ({ ["type"] : "group", ["label"] : "Teams", '
            '["items"] : ["design"] })] })]'
        )
    ]
    assert rendered["children"][2]["children"][0]["children"][0]["children"] == [
        {
            "name": "UISDKTriggerMenuList",
            "props": [
                "className:sx_44e48ef205_c",
                '"data-rx-trigger-menu-list":true',
            ],
            "children": [],
        }
    ]


def test_trigger_menu_events_bound_to_state(ui_plugin: UIPlugin):
    """A choice hands its value and arguments, and a query its text."""
    component = tm.root(
        on_select=TriggerMenuState.mention, on_query_change=TriggerMenuState.query
    )
    prefix = (
        "reflex___state____state.tests___units___reflex_components_ui___"
        "components___test_trigger_menu____trigger_menu_state"
    )
    assert component.render()["props"] == [
        (
            "onQueryChange:((_query, _details) => (addEvents([(ReflexEvent("
            f'"{prefix}.query", ({{ ["query"] : _query }}), ({{  }})))], '
            "[_query, _details], ({  }))))"
        ),
        (
            "onSelect:((_value, _details) => (addEvents([(ReflexEvent("
            f'"{prefix}.mention", ({{ ["value"] : _value, ["arguments"] : '
            '_details?.["arguments"] }), ({  })))], [_value, _details], ({  }))))'
        ),
    ]


def test_trigger_menu_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a trigger menu imports the parts it renders from their own entry."""
    component = tm(triggers=[{"char": "@"}])
    assert {
        module: names
        for module, names in component._get_all_imports().items()
        if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        TRIGGER_MENU: [
            ImportVar(tag="TriggerMenu", alias="UISDKTriggerMenu"),
            ImportVar(tag="TriggerMenuInput", alias="UISDKTriggerMenuInput"),
            ImportVar(tag="TriggerMenuStatus", alias="UISDKTriggerMenuStatus"),
            ImportVar(tag="TriggerMenuContent", alias="UISDKTriggerMenuContent"),
            ImportVar(tag="TriggerMenuList", alias="UISDKTriggerMenuList"),
        ],
    }


def test_trigger_menu_refuses_a_size_it_does_not_have(ui_plugin: UIPlugin):
    """A value a prop does not take fails with the name of the component and the values."""
    with pytest.raises(StyleError) as error:
        tm.input(size="4")  # pyright: ignore[reportArgumentType]
    assert str(error.value) == (
        'rx.ui.trigger_menu.input: unknown size "4". The values are "1", "2", "3".'
    )


def test_trigger_menu_status_is_hidden_under_every_look(
    monkeypatch: pytest.MonkeyPatch,
    declared_styles: Callable[[Any], list[dict[str, Any]]],
):
    """The status is for screen readers alone: no look shows it, none included."""

    def status(look: LiteralLook) -> dict[str, Any]:
        monkeypatch.setattr(
            get_config(), "plugins", [UIPlugin(theme=rx.ui.Theme(look=look))]
        )
        return declared_styles(rx.ui.trigger_menu.status())[0]

    radix = status("radix")
    assert (status("none"), status("ui-sdk")) == (radix, radix)
