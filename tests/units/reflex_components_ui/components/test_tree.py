"""Tests for reflex_components_ui.components.tree."""

from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx
from tests.units.reflex_components_ui.render import tree

STATE = "tests___units___reflex_components_ui___components___test_tree____tree_state"


class TreeState(rx.State):
    """What a tree is bound to."""

    files: list[dict[str, str]] = []

    @rx.event
    def pick(self, value: list[str]):
        """Follow the selection, the expanded branches or the checked items.

        Args:
            value: The values.
        """

    @rx.event
    def open(self, value: str):
        """Open an item, or load the children of a branch.

        Args:
            value: The value of the item.
        """


INDICATOR = ("UISDKTreeItemIndicator", ["className:sx_3950aec0bf_c"], [("svg",)])
CHECKBOX = (
    "UISDKTreeItemCheckbox",
    ["className:sx_bc965078b6_c"],
    [("svg",), ("svg",)],
)
ITEM = "className:sx_fe4b01f5a3_c"
LABEL = "className:sx_11101172bb_c"

# The keys of the items of a Var, from the bytecode of their render function.
ITEM_KEY = "index_ab6f373d36fdb3acfeb1f105e97bc6ad"
CHILD_KEY = "index_b80887881ce7481e03b06d777ba007a7"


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


def test_tree_parts(ui_plugin: UIPlugin):
    """Each part of UI SDK's tree renders: each row holds a chevron first, and loading children is an event."""
    t = rx.ui.tree
    component = t.root(
        t.item(
            t.item_label(t.item_checkbox(), "app"),
            t.group(
                t.item(
                    t.item_label("page.py"),
                    value="app/page.py",
                    disabled=True,
                    label="page",
                ),
                keep_mounted=True,
                hidden_until_found=True,
            ),
            value="app",
        ),
        aria_label="Files",
        mode="multiple",
        checkable=True,
        check_strategy="trunk",
        default_expanded=["app"],
        expand_on_press=False,
        current="docs",
        size="1",
        variant="solid",
        on_value_change=TreeState.pick,
        on_expanded_change=TreeState.pick,
        on_checked_change=TreeState.pick,
        on_action=TreeState.open,
        on_load_children=TreeState.open,
    )
    picked = _handler("pick", '{ ["value"] : _ev_0 }', "_ev_0, _ev_1")
    opened = _handler("open", '{ ["value"] : _ev_0 }', "_ev_0")
    assert tree(component.render()) == (
        "UISDKTree",
        [
            '"aria-label":"Files"',
            'checkStrategy:"trunk"',
            "checkable:true",
            "className:sx_7e03236a72_c",
            'current:"docs"',
            'defaultExpanded:["app"]',
            "expandOnPress:false",
            f"loadChildren:{opened}",
            'mode:"multiple"',
            f"onAction:{opened}",
            f"onCheckedChange:{picked}",
            f"onExpandedChange:{picked}",
            f"onValueChange:{picked}",
        ],
        [
            (
                "UISDKTreeItem",
                [ITEM, 'value:"app"'],
                [
                    ("UISDKTreeItemLabel", [LABEL], [INDICATOR, CHECKBOX, '"app"']),
                    (
                        "UISDKTreeGroup",
                        [
                            "className:sx_9cfc0d1672_c",
                            "hiddenUntilFound:true",
                            "keepMounted:true",
                        ],
                        [
                            (
                                "UISDKTreeItem",
                                [
                                    ITEM,
                                    "disabled:true",
                                    'label:"page"',
                                    'value:"app/page.py"',
                                ],
                                [
                                    (
                                        "UISDKTreeItemLabel",
                                        [LABEL],
                                        [INDICATOR, '"page.py"'],
                                    )
                                ],
                            )
                        ],
                    ),
                ],
            )
        ],
    )


def test_tree_label_as_a_link(ui_plugin: UIPlugin):
    """A row rendered as a link holds its chevron inside the link."""
    label = rx.ui.tree.item_label(
        rx.el.a("Docs", href="https://reflex.dev"), as_child=True
    )
    indicator = rx.ui.tree.item_indicator()
    assert tree(label.render()) == (
        "UISDKTreeItemLabel",
        [
            LABEL,
            (
                'render:(jsx(ReactRouterLink, ({to:"https://reflex.dev"}), '
                f'{_element(indicator)}, "Docs"))'
            ),
        ],
        [],
    )


def _element(component: rx.Component) -> str:
    """Render a component as the value of a prop.

    Args:
        component: The component.

    Returns:
        Its JSX, as rendered.
    """
    from reflex_components_ui.components._sdk import element

    return str(element(component))


def test_tree_label_as_a_link_needs_one_element(ui_plugin: UIPlugin):
    """A row rendered as its child is given exactly one element."""
    with pytest.raises(StyleError) as error:
        rx.ui.tree.item_label("Docs", "More", as_child=True)
    assert (
        str(error.value)
        == "rx.ui.tree.item_label: as_child renders the row as its child, so it needs "
        "exactly one child that is an element, such as a link."
    )


def test_tree_of_data(ui_plugin: UIPlugin):
    """The tree of data renders each item and its children, and a branch whose children load later."""
    component = rx.ui.tree(
        [
            {
                "value": "app",
                "label": "app",
                "children": [{"value": "a/p", "label": "p"}],
            },
            {"value": "lazy", "label": "lazy", "children": []},
        ],
        aria_label="Files",
    )
    assert tree(component.render()) == (
        "UISDKTree",
        [
            '"aria-label":"Files"',
            "className:sx_9bc66b2c3a_c",
            (
                'items:[({ ["value"] : "app", ["label"] : "app", ["children"] : [({ ["value"] : '
                '"a/p", ["label"] : "p" })] }), ({ ["value"] : "lazy", ["label"] : "lazy", '
                '["children"] : [] })]'
            ),
        ],
        [
            (
                "UISDKTreeItem",
                ["branch:true", ITEM, 'value:"app"'],
                [
                    ("UISDKTreeItemLabel", [LABEL], [INDICATOR, '"app"']),
                    (
                        "UISDKTreeGroup",
                        ["className:sx_9cfc0d1672_c"],
                        [
                            (
                                "UISDKTreeItem",
                                [ITEM, 'value:"a/p"'],
                                [("UISDKTreeItemLabel", [LABEL], [INDICATOR, '"p"'])],
                            )
                        ],
                    ),
                ],
            ),
            (
                "UISDKTreeItem",
                ["branch:true", ITEM, 'value:"lazy"'],
                [("UISDKTreeItemLabel", [LABEL], [INDICATOR, '"lazy"'])],
            ),
        ],
    )


def _row(label: str, checkbox: bool, href: str | None = None) -> tuple[Any, ...]:
    """The projection of the row of an item given as data.

    Args:
        label: What the row shows, as rendered.
        checkbox: Whether the row holds a checkbox.
        href: The address the row links to, as rendered, or None.

    Returns:
        The projection.
    """
    shown = [*([CHECKBOX] if checkbox else []), label]
    if href is None:
        return ("UISDKTreeItemLabel", [LABEL], [INDICATOR, *shown])
    inner = [
        rx.ui.tree.item_indicator(),
        *([rx.ui.tree.item_checkbox()] if checkbox else []),
    ]
    rendered = ", ".join([*(_element(part) for part in inner), label])
    return (
        "UISDKTreeItemLabel",
        [LABEL, f'render:(jsx("a", ({{href:{href}}}), {rendered}))'],
        [],
    )


def test_tree_of_data_links_and_disables_its_items(ui_plugin: UIPlugin):
    """An item of data with an address is a link, one marked disabled is disabled, and one without a label shows its value."""
    component = rx.ui.tree(
        [
            {
                "value": "docs",
                "label": "Docs",
                "href": "https://reflex.dev",
                "disabled": True,
            },
            {"value": "notes"},
        ],
        aria_label="Files",
    )
    assert tree(component.render())[2] == [
        (
            "UISDKTreeItem",
            [ITEM, "disabled:true", 'value:"docs"'],
            [_row('"Docs"', False, '"https://reflex.dev"')],
        ),
        ("UISDKTreeItem", [ITEM, 'value:"notes"'], [_row('"notes"', False)]),
    ]


def test_tree_of_state(ui_plugin: UIPlugin):
    """The tree of a Var renders its items down to a depth, each disabled and linked as its dict says, a group only where it has children."""
    component = rx.ui.tree(TreeState.files, depth=1, aria_label="Files", checkable=True)

    def item(name: str, key: str, *children: Any) -> tuple[str, list[str], list[Any]]:
        var = f"{name}_rx_state_"
        label = f'({var}?.["label"] ?? {var}?.["value"])'
        return (
            "UISDKTreeItem",
            [
                f"branch:({var}?.children != null)",
                ITEM,
                f'disabled:{var}?.["disabled"]',
                f"key:{key}",
                f'value:{var}?.["value"]',
            ],
            [
                (
                    "Fragment",
                    [],
                    [
                        (
                            "cond",
                            f'isTrue({var}?.["href"])',
                            ("Fragment", [], [_row(label, True, f'{var}?.["href"]')]),
                            ("Fragment", [], [_row(label, True)]),
                        )
                    ],
                ),
                *children,
            ],
        )

    group = (
        "Fragment",
        [],
        [
            (
                "cond",
                "isTrue(((item_rx_state_?.children?.length ?? 0) > 0))",
                (
                    "Fragment",
                    [],
                    [
                        (
                            "UISDKTreeGroup",
                            ["className:sx_9cfc0d1672_c"],
                            [("", [], [item("child", CHILD_KEY)])],
                        )
                    ],
                ),
                ("Fragment", [], []),
            )
        ],
    )
    assert tree(component.render()) == (
        "UISDKTree",
        [
            '"aria-label":"Files"',
            "checkable:true",
            "className:sx_9bc66b2c3a_c",
            f"items:reflex___state____state__{STATE}.files_rx_state_",
        ],
        [("", [], [item("item", ITEM_KEY, group)])],
    )


def test_tree_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a tree imports its parts from UI SDK's tree entry, pinned."""
    imports = rx.ui.tree([{"value": "a", "label": "A"}])._get_all_imports()
    assert {
        module: names for module, names in imports.items() if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        "@ui-sdk/react@0.1.0-beta.17/tree": [
            ImportVar(tag="Tree", alias="UISDKTree"),
            ImportVar(tag="TreeItem", alias="UISDKTreeItem"),
            ImportVar(tag="TreeItemLabel", alias="UISDKTreeItemLabel"),
            ImportVar(tag="TreeItemIndicator", alias="UISDKTreeItemIndicator"),
        ],
    }


def test_tree_label_as_a_link_leaves_the_app_s_element_as_it_is(ui_plugin: UIPlugin):
    """A row rendered as a link holds its chevron in a copy of the link: the app's element keeps its children."""
    link = rx.el.a("Docs", href="https://reflex.dev")
    rx.ui.tree.item_label(link, as_child=True)
    assert tree(link.render()) == (
        "ReactRouterLink",
        ['to:"https://reflex.dev"'],
        ['"Docs"'],
    )
