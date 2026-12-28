"""Tests for reflex_components_ui.components.autocomplete."""

from reflex_base.utils.imports import ImportVar
from reflex_components_ui.event import ChangeDetails
from reflex_components_ui.plugin import UIPlugin

import reflex as rx
from tests.units.reflex_components_ui.render import tree

STATE = "tests___units___reflex_components_ui___components___test_autocomplete____autocomplete_state"


class AutocompleteState(rx.State):
    """What an autocomplete is bound to."""

    text: str = ""

    @rx.event
    def type(self, value: str, details: ChangeDetails):
        """Follow the text, and why it changed.

        Args:
            value: The text.
            details: Why it changed, and what from.
        """
        self.text = value

    @rx.event
    def submit(self, value: str):
        """Search for the text.

        Args:
            value: The text.
        """


MARKED = (
    "children:((rx_tpl_autocomplete_item_text_state) => (jsx(Fragment, ({}), "
    'rx_tpl_autocomplete_item_text_state?.["segments"].map(((segment, segment_index) => '
    '(segment?.["match"] ? (jsx("mark", ({className:sx_7ac9535936_c,key:segment_index}), '
    'segment?.["text"])) : segment?.["text"]))))))'
)

ITEM_TEXT = ("UISDKAutocompleteItemText", [MARKED, "className:sx_d506e70f4a_c"], [])

CONTENT_PROPS = [
    'align:"start"',
    "className:sx_7b4b4be279_c",
    "collisionPadding:10",
    'side:"bottom"',
    "sideOffset:4",
]


def test_autocomplete_parts(ui_plugin: UIPlugin):
    """Each part of UI SDK's autocomplete renders, its suggestions without a check: the value is the text."""
    a = rx.ui.autocomplete
    component = a.root(
        a.label("Fruit"),
        a.control(a.input(placeholder="Type"), a.clear(keep_mounted=True), a.trigger()),
        a.content(
            a.arrow(),
            a.status("2"),
            a.empty("None"),
            a.list(
                a.group(
                    a.group_label("G"),
                    a.item(a.item_icon("i"), a.item_text(), value="a", label="Apple"),
                    a.item("Banana", value="b", disabled=True),
                ),
                a.separator(),
            ),
        ),
        default_value="A",
        name="fruit",
        inline_complete=True,
        auto_highlight=True,
        open_on_focus=True,
        submit_on_select=True,
        filter="fuzzy",
    )
    assert tree(component.render()) == (
        "UISDKAutocomplete",
        [
            "autoHighlight:true",
            'defaultValue:"A"',
            'filter:"fuzzy"',
            "inlineComplete:true",
            'name:"fruit"',
            "openOnFocus:true",
            "submitOnSelect:true",
        ],
        [
            ("UISDKAutocompleteLabel", ["className:sx_b3e4b4ff1d_c"], ['"Fruit"']),
            (
                '"div"',
                ["className:sx_c6a475c137_c", '"data-slot":"autocomplete-control"'],
                [
                    (
                        "UISDKAutocompleteInput",
                        ["className:sx_17ce9d495a_c", 'placeholder:"Type"'],
                        [],
                    ),
                    (
                        "UISDKAutocompleteClear",
                        [
                            '"aria-label":"Clear"',
                            "className:sx_e9d6b49227_c",
                            "keepMounted:true",
                        ],
                        [("svg",)],
                    ),
                    (
                        "UISDKAutocompleteTrigger",
                        ['"aria-label":"Show options"', "className:sx_e9d6b49227_c"],
                        [("svg",)],
                    ),
                ],
            ),
            (
                "UISDKAutocompleteContent",
                CONTENT_PROPS,
                [
                    ("UISDKAutocompleteArrow", ["className:sx_743bf2791e_c"], []),
                    ("UISDKAutocompleteStatus", ["className:sx_bb6b05c97f_c"], ['"2"']),
                    (
                        "UISDKAutocompleteEmpty",
                        ["className:sx_bb6b05c97f_c"],
                        ['"None"'],
                    ),
                    (
                        "UISDKAutocompleteList",
                        ["className:sx_4e333c0926_c"],
                        [
                            (
                                "UISDKAutocompleteGroup",
                                ["className:sx_9cfc0d1672_c"],
                                [
                                    (
                                        "UISDKAutocompleteGroupLabel",
                                        ["className:sx_30c4b7ab3d_c"],
                                        ['"G"'],
                                    ),
                                    (
                                        "UISDKAutocompleteItem",
                                        [
                                            "className:sx_df424457f1_c",
                                            'label:"Apple"',
                                            'value:"a"',
                                        ],
                                        [
                                            (
                                                "UISDKAutocompleteItemIcon",
                                                ["className:sx_002f53fcda_c"],
                                                ['"i"'],
                                            ),
                                            ITEM_TEXT,
                                        ],
                                    ),
                                    (
                                        "UISDKAutocompleteItem",
                                        [
                                            "className:sx_df424457f1_c",
                                            "disabled:true",
                                            'value:"b"',
                                        ],
                                        ['"Banana"'],
                                    ),
                                ],
                            ),
                            (
                                "UISDKAutocompleteSeparator",
                                ["className:sx_0ba0c2248f_c"],
                                [],
                            ),
                        ],
                    ),
                ],
            ),
        ],
    )


def test_autocomplete_of_a_list(ui_plugin: UIPlugin):
    """The autocomplete of a list is a label, the field and a suggestion for each; its text reaches state."""
    component = rx.ui.autocomplete(
        ["Apple", "Banana"],
        label="Fruit",
        placeholder="Type",
        empty="None",
        clearable=True,
        value=AutocompleteState.text,
        on_value_change=AutocompleteState.type,
        on_submit=AutocompleteState.submit,
    )
    assert tree(component.render()) == (
        "ReflexUIScoped",
        [
            (
                'onSubmit:((_ev_0) => (addEvents([(ReflexEvent("reflex___state____state.'
                f'{STATE}.submit", ({{ ["value"] : _ev_0 }}), ({{  }})))], [_ev_0], ({{  }}))))'
            ),
            (
                "onValueChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("
                f'"reflex___state____state.{STATE}.type", ({{ ["value"] : _ev_0, '
                '["details"] : ({ reason: _ev_1?.reason, source: _ev_1?.source }) }), ({  })))], [_ev_0, _ev_1], ({  }))))'
            ),
            "rxAs:UISDKAutocomplete",
            'rxChange:"onValueChange"',
            'rxValue:"value"',
            f"value:reflex___state____state__{STATE}.text_rx_state_",
        ],
        [
            ("UISDKAutocompleteLabel", ["className:sx_b3e4b4ff1d_c"], ['"Fruit"']),
            (
                '"div"',
                ["className:sx_c6a475c137_c", '"data-slot":"autocomplete-control"'],
                [
                    (
                        "UISDKAutocompleteInput",
                        ["className:sx_17ce9d495a_c", 'placeholder:"Type"'],
                        [],
                    ),
                    (
                        "UISDKAutocompleteClear",
                        ['"aria-label":"Clear"', "className:sx_e9d6b49227_c"],
                        [("svg",)],
                    ),
                ],
            ),
            (
                "UISDKAutocompleteContent",
                CONTENT_PROPS,
                [
                    (
                        "UISDKAutocompleteEmpty",
                        ["className:sx_bb6b05c97f_c"],
                        ['"None"'],
                    ),
                    (
                        "UISDKAutocompleteList",
                        ["className:sx_4e333c0926_c"],
                        [
                            (
                                "UISDKAutocompleteItem",
                                [
                                    "className:sx_df424457f1_c",
                                    f'label:"{fruit}"',
                                    f'value:"{fruit}"',
                                ],
                                [ITEM_TEXT],
                            )
                            for fruit in ("Apple", "Banana")
                        ],
                    ),
                ],
            ),
        ],
    )


def test_autocomplete_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with an autocomplete imports its parts from UI SDK's autocomplete entry, pinned."""
    imports = rx.ui.autocomplete(["a"])._get_all_imports()
    assert {
        module: names for module, names in imports.items() if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        "@ui-sdk/react@0.1.0-beta.17/autocomplete": [
            ImportVar(tag="Autocomplete", alias="UISDKAutocomplete"),
            ImportVar(tag="AutocompleteInput", alias="UISDKAutocompleteInput"),
            ImportVar(tag="AutocompleteContent", alias="UISDKAutocompleteContent"),
            ImportVar(tag="AutocompleteList", alias="UISDKAutocompleteList"),
            ImportVar(tag="AutocompleteItem", alias="UISDKAutocompleteItem"),
            ImportVar(tag="AutocompleteItemText", alias="UISDKAutocompleteItemText"),
        ],
    }
