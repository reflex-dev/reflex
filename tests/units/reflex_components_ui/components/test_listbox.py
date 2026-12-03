"""Tests for reflex_components_ui.components.listbox."""

from typing import Any

from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin

import reflex as rx
from tests.units.reflex_components_ui.render import tree

STATE = (
    "tests___units___reflex_components_ui___components___test_listbox____listbox_state"
)


class ListboxState(rx.State):
    """What a listbox is bound to."""

    topics: list[str] = []
    options: list[dict[str, Any]] = [{"value": "b", "disabled": True}]

    @rx.event
    def pick(self, value: list[str]):
        """Follow the listbox.

        Args:
            value: The selected values.
        """
        self.topics = value

    @rx.event
    def focus(self, value: str | None, index: int):
        """Follow the focus.

        Args:
            value: The focused option.
            index: Its row.
        """


# The key of an option of a Var, from the bytecode of its render function.
KEY = "index_6a91aeed974cc17d3f98f3bc5fb61b73"

CHECK = ("UISDKListboxItemIndicator", ["className:sx_df2de0cf46_c"], [("svg",)])


def test_listbox_parts(ui_plugin: UIPlugin):
    """The listbox is the list itself: UI SDK gives it the orientation its look reads too."""
    lb = rx.ui.listbox
    component = lb.root(
        lb.group(
            lb.group_label("G"),
            lb.item(lb.item_icon("i"), "Apple", value="a", label="Apple", index=0),
            lb.item("Banana", lb.item_indicator("x"), value="b", disabled=True),
        ),
        lb.separator(),
        size="1",
        variant="soft",
        orientation="horizontal",
        multiple=True,
        activation="automatic",
        deselectable=True,
        loop=True,
        virtual_focus=True,
        keep_in_view=False,
        name="fruit",
        aria_label="Fruit",
        value=ListboxState.topics,
        on_value_change=ListboxState.pick,
        on_highlight=ListboxState.focus,
    )
    assert tree(component.render()) == (
        "ReflexUIScoped",
        [
            'activation:"automatic"',
            '"aria-label":"Fruit"',
            "className:sx_058d8e3574_c",
            "deselectable:true",
            "keepInView:false",
            "loop:true",
            "multiple:true",
            'name:"fruit"',
            (
                "onHighlight:((_value, _details) => (addEvents([(ReflexEvent("
                f'"reflex___state____state.{STATE}.focus", ({{ ["value"] : _value, '
                '["index"] : _details?.["index"] }), ({  })))], [_value, _details], ({  }))))'
            ),
            (
                "onValueChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("
                f'"reflex___state____state.{STATE}.pick", ({{ ["value"] : _ev_0 }}), '
                "({  })))], [_ev_0, _ev_1], ({  }))))"
            ),
            'orientation:"horizontal"',
            "rxAs:UISDKListbox",
            'rxChange:"onValueChange"',
            'rxValue:"value"',
            f"value:reflex___state____state__{STATE}.topics_rx_state_",
            "virtualFocus:true",
        ],
        [
            (
                "UISDKListboxGroup",
                ["className:sx_9cfc0d1672_c"],
                [
                    ("UISDKListboxGroupLabel", ["className:sx_b3a771bb97_c"], ['"G"']),
                    (
                        "UISDKListboxItem",
                        [
                            "className:sx_45a493f110_c",
                            "index:0",
                            'label:"Apple"',
                            'value:"a"',
                        ],
                        [
                            CHECK,
                            (
                                "UISDKListboxItemIcon",
                                ["className:sx_002f53fcda_c"],
                                ['"i"'],
                            ),
                            '"Apple"',
                        ],
                    ),
                    (
                        "UISDKListboxItem",
                        ["className:sx_45a493f110_c", "disabled:true", 'value:"b"'],
                        [
                            '"Banana"',
                            (
                                "UISDKListboxItemIndicator",
                                ["className:sx_df2de0cf46_c"],
                                ['"x"'],
                            ),
                        ],
                    ),
                ],
            ),
            ("UISDKListboxSeparator", ["className:sx_b1fc53caa1_c"], []),
        ],
    )


def test_listbox_of_a_list(ui_plugin: UIPlugin):
    """The listbox of a list holds an option for each, found by its text: an option has no keywords."""
    component = rx.ui.listbox(
        [
            "Apple",
            {"value": "b", "label": "Banana", "disabled": True, "keywords": ["x"]},
        ],
        aria_label="Fruit",
    )
    assert tree(component.render()) == (
        "UISDKListbox",
        ['"aria-label":"Fruit"', "className:sx_f6e10433ef_c"],
        [
            (
                "UISDKListboxItem",
                ["className:sx_45a493f110_c", 'label:"Apple"', 'value:"Apple"'],
                [CHECK, '"Apple"'],
            ),
            (
                "UISDKListboxItem",
                [
                    "className:sx_45a493f110_c",
                    "disabled:true",
                    'label:"Banana"',
                    'value:"b"',
                ],
                [CHECK, '"Banana"'],
            ),
        ],
    )


def test_listbox_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a listbox imports its parts from UI SDK's listbox entry, pinned."""
    imports = rx.ui.listbox(["a"])._get_all_imports()
    assert {
        module: names for module, names in imports.items() if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        "@ui-sdk/react@0.1.0-beta.17/listbox": [
            ImportVar(tag="Listbox", alias="UISDKListbox"),
            ImportVar(tag="ListboxItem", alias="UISDKListboxItem"),
            ImportVar(tag="ListboxItemIndicator", alias="UISDKListboxItemIndicator"),
        ],
    }


def test_listbox_of_a_list_of_dicts_in_state(ui_plugin: UIPlugin):
    """An option of a list of dicts in state is disabled as its dict says, and shows its value without a label."""
    component = rx.ui.listbox(ListboxState.options, aria_label="Fruit")
    ((_, _, (item,)),) = tree(component.render())[2]
    label = '(item_rx_state_?.["label"] ?? item_rx_state_?.["value"])'
    assert item == (
        "UISDKListboxItem",
        [
            "className:sx_45a493f110_c",
            'disabled:item_rx_state_?.["disabled"]',
            f"key:{KEY}",
            f"label:{label}",
            'value:item_rx_state_?.["value"]',
        ],
        [CHECK, label],
    )
