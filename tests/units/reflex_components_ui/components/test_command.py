"""Tests for reflex_components_ui.components.command."""

from collections.abc import Callable
from typing import Any

from reflex_base.utils.imports import ImportVar
from reflex_components_ui.event import ChangeDetails
from reflex_components_ui.plugin import UIPlugin

import reflex as rx
from tests.units.reflex_components_ui.render import tree

STATE = (
    "tests___units___reflex_components_ui___components___test_command____command_state"
)


class CommandState(rx.State):
    """What a command list is bound to."""

    commands: list[dict[str, Any]] = [{"value": "save", "shortcut": "mod+s"}]

    @rx.event
    def run(self, value: str):
        """Run a command.

        Args:
            value: The value of the command.
        """

    @rx.event
    def go(self, pages: list[str]):
        """Follow the pages.

        Args:
            pages: The stack of open pages.
        """

    @rx.event
    def highlight(self, value: str | None, details: ChangeDetails):
        """Follow the highlight.

        Args:
            value: The highlighted command.
            details: Why it moved, and what from.
        """


MARKED = (
    "children:((rx_tpl_command_item_text_state) => (jsx(Fragment, ({}), "
    'rx_tpl_command_item_text_state?.["segments"].map(((segment, segment_index) => '
    '(segment?.["match"] ? (jsx("mark", ({className:sx_7ac9535936_c,key:segment_index}), '
    'segment?.["text"])) : segment?.["text"]))))))'
)

ITEM_TEXT = ("UISDKCommandItemText", [MARKED, "className:sx_d506e70f4a_c"], [])

# The key of a command of a Var, from the bytecode of its render function.
KEY = "index_6a91aeed974cc17d3f98f3bc5fb61b73"

SHORTCUT = ("UISDKCommandShortcut", ["className:sx_3ec1f57ab6_c"], [])


def _handler(name: str, payload: str, args: str) -> str:
    """The callback that calls a handler of the state.

    Args:
        name: The name of the handler.
        payload: Its arguments, as rendered.
        args: The arguments of the callback.

    Returns:
        The callback, as rendered.
    """
    return (
        f'(({args}) => (addEvents([(ReflexEvent("reflex___state____state.{STATE}.{name}", '
        f"({payload}), ({{  }})))], [{args}], ({{  }}))))"
    )


def test_command_parts(ui_plugin: UIPlugin):
    """Each part of UI SDK's command list renders; the panel is the root, which has an accent of its own."""
    c = rx.ui.command
    component = c.root(
        c.input(placeholder="Search", aria_label="Search commands"),
        c.status("Loading"),
        c.empty("None"),
        c.list(
            c.page(
                c.group(
                    c.group_label("G"),
                    c.item(
                        c.item_icon("i", mirror=True),
                        c.item_text(),
                        c.shortcut(),
                        value="p",
                        label="Profile",
                        shortcut="mod+p",
                        keywords=["me"],
                    ),
                    c.item("Theme", value="t", page="theme", disabled=True),
                ),
                c.separator(),
            ),
            c.page(c.item("Dark", value="dark"), value="theme"),
        ),
        size="1",
        variant="ghost",
        color_scheme="red",
        on_action=CommandState.run,
        on_pages_change=CommandState.go,
        on_value_change=CommandState.highlight,
        default_pages=["theme"],
        filter="contains",
        loop=True,
    )
    assert tree(component.render()) == (
        "UISDKCommand",
        [
            'className:sx_34afe351c6_c + " " + reflexUIClasses_01ac7ed29f',
            'defaultPages:["theme"]',
            'filter:"contains"',
            "loop:true",
            "onAction:" + _handler("run", '{ ["value"] : _ev_0 }', "_ev_0"),
            "onPagesChange:" + _handler("go", '{ ["pages"] : _ev_0 }', "_ev_0, _ev_1"),
            "onValueChange:"
            + _handler(
                "highlight",
                '{ ["value"] : _ev_0, ["details"] : ({ reason: _ev_1?.reason, source: _ev_1?.source }) }',
                "_ev_0, _ev_1",
            ),
        ],
        [
            (
                "UISDKCommandInput",
                [
                    '"aria-label":"Search commands"',
                    "className:sx_cdd8ba07ef_c",
                    'placeholder:"Search"',
                ],
                [],
            ),
            ("UISDKCommandStatus", ["className:sx_bb6b05c97f_c"], ['"Loading"']),
            ("UISDKCommandEmpty", ["className:sx_bb6b05c97f_c"], ['"None"']),
            (
                "UISDKCommandList",
                ["className:sx_aa3ed26755_c"],
                [
                    (
                        "UISDKCommandPage",
                        [],
                        [
                            (
                                "UISDKCommandGroup",
                                ["className:sx_9cfc0d1672_c"],
                                [
                                    (
                                        "UISDKCommandGroupLabel",
                                        ["className:sx_30c4b7ab3d_c"],
                                        ['"G"'],
                                    ),
                                    (
                                        "UISDKCommandItem",
                                        [
                                            "className:sx_df424457f1_c",
                                            'keywords:["me"]',
                                            'label:"Profile"',
                                            'shortcut:"mod+p"',
                                            'value:"p"',
                                        ],
                                        [
                                            (
                                                "UISDKCommandItemIcon",
                                                [
                                                    "className:sx_002f53fcda_c",
                                                    "mirror:true",
                                                ],
                                                ['"i"'],
                                            ),
                                            ITEM_TEXT,
                                            SHORTCUT,
                                        ],
                                    ),
                                    (
                                        "UISDKCommandItem",
                                        [
                                            "className:sx_df424457f1_c",
                                            "disabled:true",
                                            'page:"theme"',
                                            'value:"t"',
                                        ],
                                        ['"Theme"'],
                                    ),
                                ],
                            ),
                            (
                                "UISDKCommandSeparator",
                                ["className:sx_0ba0c2248f_c"],
                                [],
                            ),
                        ],
                    ),
                    (
                        "UISDKCommandPage",
                        ['value:"theme"'],
                        [
                            (
                                "UISDKCommandItem",
                                ["className:sx_df424457f1_c", 'value:"dark"'],
                                ['"Dark"'],
                            )
                        ],
                    ),
                ],
            ),
        ],
    )


def test_command_of_a_list(ui_plugin: UIPlugin):
    """The command list of data is its field, its empty message and the commands in their groups."""
    component = rx.ui.command(
        [
            {
                "type": "group",
                "label": "Settings",
                "items": [
                    {"value": "profile", "label": "Profile", "shortcut": "mod+p"},
                    "Billing",
                ],
            },
            {"type": "separator"},
            "Logout",
        ],
        on_action=CommandState.run,
    )

    def item(value: str, label: str, *props: str) -> tuple[str, list[str], list[Any]]:
        return (
            "UISDKCommandItem",
            [
                "className:sx_df424457f1_c",
                f'label:"{label}"',
                *props,
                f'value:"{value}"',
            ],
            [ITEM_TEXT, *([SHORTCUT] if props else [])],
        )

    assert tree(component.render()) == (
        "UISDKCommand",
        [
            "className:sx_e620eab538_c",
            "onAction:" + _handler("run", '{ ["value"] : _ev_0 }', "_ev_0"),
        ],
        [
            (
                "UISDKCommandInput",
                [
                    '"aria-label":"Search commands"',
                    "className:sx_cdd8ba07ef_c",
                    'placeholder:"Type a command or search\\u2026"',
                ],
                [],
            ),
            (
                "UISDKCommandEmpty",
                ["className:sx_bb6b05c97f_c"],
                ['"No results found."'],
            ),
            (
                "UISDKCommandList",
                ["className:sx_aa3ed26755_c"],
                [
                    (
                        "UISDKCommandGroup",
                        ["className:sx_9cfc0d1672_c"],
                        [
                            (
                                "UISDKCommandGroupLabel",
                                ["className:sx_30c4b7ab3d_c"],
                                ['"Settings"'],
                            ),
                            item("profile", "Profile", 'shortcut:"mod+p"'),
                            item("Billing", "Billing"),
                        ],
                    ),
                    ("UISDKCommandSeparator", ["className:sx_0ba0c2248f_c"], []),
                    item("Logout", "Logout"),
                ],
            ),
        ],
    )


def test_command_highlight_follows_the_root(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """The root says how a highlighted command is marked, which its commands read."""
    (root,) = declared_styles(rx.ui.command.root(variant="solid"))
    assert {
        key: root[key]
        for key in (
            "--rx-list-highlight",
            "--rx-list-highlight-color",
            "backgroundColor",
        )
    } == {
        "--rx-list-highlight": "var(--accent-9)",
        "--rx-list-highlight-color": "var(--accent-contrast)",
        "backgroundColor": "var(--color-panel-solid)",
    }


def test_command_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a command list imports its parts from UI SDK's command entry, pinned."""
    imports = rx.ui.command(["a"])._get_all_imports()
    assert {
        module: names for module, names in imports.items() if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        "@ui-sdk/react@0.1.0-beta.17/command": [
            ImportVar(tag="Command", alias="UISDKCommand"),
            ImportVar(tag="CommandInput", alias="UISDKCommandInput"),
            ImportVar(tag="CommandEmpty", alias="UISDKCommandEmpty"),
            ImportVar(tag="CommandList", alias="UISDKCommandList"),
            ImportVar(tag="CommandItem", alias="UISDKCommandItem"),
            ImportVar(tag="CommandItemText", alias="UISDKCommandItemText"),
        ],
    }


def test_command_of_a_list_of_dicts_in_state(ui_plugin: UIPlugin):
    """A command of a list of dicts in state takes its shortcut, and is disabled and found as its dict says."""
    component = rx.ui.command(CommandState.commands)
    ((_, _, (item,)),) = tree(component.render())[2][2][2]
    assert item == (
        "UISDKCommandItem",
        [
            "className:sx_df424457f1_c",
            'disabled:item_rx_state_?.["disabled"]',
            f"key:{KEY}",
            'keywords:item_rx_state_?.["keywords"]',
            'label:(item_rx_state_?.["label"] ?? item_rx_state_?.["value"])',
            'shortcut:item_rx_state_?.["shortcut"]',
            'value:item_rx_state_?.["value"]',
        ],
        [ITEM_TEXT, SHORTCUT],
    )
