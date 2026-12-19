"""Tests for reflex_components_ui.components.combobox."""

from collections.abc import Callable
from typing import Any, Literal

import pytest
from reflex_base.config import get_config
from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import LiteralVar, Var
from reflex_base.vars.object import ObjectVar
from reflex_components_ui.components._sdk import element
from reflex_components_ui.event import ChangeDetails
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError
from reflex_components_ui.themes import color_scheme_styles, radius_styles
from reflex_components_ui.ui_sdk_theme import theme_tokens

import reflex as rx
from tests.units.reflex_components_ui.render import tree

STATE = "tests___units___reflex_components_ui___components___test_combobox____combobox_state"


class ComboboxState(rx.State):
    """What a combobox is bound to."""

    fruit: str | None = None
    fruits: list[str] = []
    options: list[str] = ["a", "b"]
    labelled: list[dict[str, str]] = [{"value": "a", "label": "Apple"}]
    stocked: list[dict[str, Any]] = [
        {"value": "b", "disabled": True, "keywords": ["x"]}
    ]
    reason: str = ""
    several: bool = True

    @rx.event
    def pick(self, value: str | None, details: ChangeDetails):
        """Follow the combobox, and why it changed.

        Args:
            value: The chosen value.
            details: Why it changed, and what from.
        """
        self.fruit = value
        self.reason = details["reason"]

    @rx.event
    def pick_many(self, value: list[str]):
        """Follow a combobox of several values.

        Args:
            value: The chosen values.
        """
        self.fruits = value

    @rx.event
    def search(self, query: str):
        """Load the options for a text.

        Args:
            query: The text.
        """

    @rx.event
    def toggle(self, open: bool):
        """Follow the list opening and closing.

        Args:
            open: Whether it is open.
        """

    @rx.event
    def highlight(self, value: str | None, index: int):
        """Follow the highlight.

        Args:
            value: The highlighted option.
            index: Its row.
        """

    @rx.event
    def more(self):
        """Load the next page."""

    @rx.event
    def refused(self, reason: str):
        """Follow a refused dismissal.

        Args:
            reason: What was refused.
        """

    @rx.event
    def create(self, query: str):
        """Create an option.

        Args:
            query: Its text.
        """


# What an option shows by default: its label, with what the input matched
# marked, keyed by the place of each piece.
MARKED = (
    "children:((rx_tpl_combobox_item_text_state) => (jsx(Fragment, ({}), "
    'rx_tpl_combobox_item_text_state?.["segments"].map(((segment, segment_index) => '
    '(segment?.["match"] ? (jsx("mark", ({className:sx_7ac9535936_c,key:segment_index}), '
    'segment?.["text"])) : segment?.["text"]))))))'
)

CHECK = ("UISDKComboboxItemIndicator", ["className:sx_df2de0cf46_c"], [("svg",)])

ITEM_TEXT = ("UISDKComboboxItemText", [MARKED, "className:sx_d506e70f4a_c"], [])

CONTROL = (
    '"div"',
    ["className:sx_c6a475c137_c", '"data-slot":"combobox-control"'],
    [
        ("UISDKComboboxInput", ["className:sx_17ce9d495a_c"], []),
        (
            "UISDKComboboxClear",
            ['"aria-label":"Clear"', "className:sx_e9d6b49227_c"],
            [("svg",)],
        ),
        (
            "UISDKComboboxTrigger",
            ['"aria-label":"Show options"', "className:sx_e9d6b49227_c"],
            [("svg",)],
        ),
    ],
)

# Where Radix Themes places the list of a select, and the look of the list.
CONTENT_PROPS = [
    'align:"start"',
    "className:sx_7b4b4be279_c",
    "collisionPadding:10",
    'side:"bottom"',
    "sideOffset:4",
]

EMPTY = ("UISDKComboboxEmpty", ["className:sx_bb6b05c97f_c"], ['"No results found."'])


def _handler(name: str, payload: str, args: str, actions: str = "({  })") -> str:
    """The callback that calls a handler of the state.

    Args:
        name: The name of the handler.
        payload: Its arguments, as rendered.
        args: The arguments of the callback.
        actions: The actions of the event, as rendered.

    Returns:
        The callback, as rendered.
    """
    return (
        f'(({args}) => (addEvents([(ReflexEvent("reflex___state____state.{STATE}.{name}", '
        f"({payload}), {actions}))], [{args}], ({{  }}))))"
    )


def test_combobox_parts(ui_plugin: UIPlugin):
    """Each part of UI SDK's combobox renders, with its props under UI SDK's names.

    The field is a box of rx.ui around the input and its buttons, which show
    an icon and a name when given no children. An option holds a check
    before what it shows unless it is given one, and the option that
    selects all a check and a dash.
    """
    c = rx.ui.combobox
    component = c.root(
        c.label("Fruit"),
        c.control(c.value_icon(), c.input(placeholder="Pick"), c.clear(), c.trigger()),
        c.content(
            c.arrow(),
            c.status("2 results"),
            c.empty("Nothing"),
            c.list(
                c.group(
                    c.group_label("Fruit"),
                    c.item(
                        c.item_icon("A", mirror=True),
                        c.item_text(),
                        value="a",
                        label="Apple",
                        keywords=["red"],
                    ),
                    c.item(
                        "Banana",
                        c.item_indicator("x", keep_mounted=True),
                        value="b",
                        disabled=True,
                        index=1,
                    ),
                ),
                c.separator(),
                c.select_all("All"),
                c.create_option("Create", min_length=2),
            ),
            side="top",
            align="end",
            side_offset=8,
            align_offset=2,
            collision_padding=4,
            arrow_padding=6,
            anchor="#field",
            keep_mounted=True,
            variant="soft",
        ),
        name="fruit",
        required=True,
        default_value="a",
        default_query="Ap",
        default_open=True,
    )
    assert tree(component.render()) == (
        "UISDKCombobox",
        [
            "defaultOpen:true",
            'defaultQuery:"Ap"',
            'defaultValue:"a"',
            'name:"fruit"',
            "required:true",
        ],
        [
            ("UISDKComboboxLabel", ["className:sx_b3e4b4ff1d_c"], ['"Fruit"']),
            (
                '"div"',
                ["className:sx_c6a475c137_c", '"data-slot":"combobox-control"'],
                [
                    ("UISDKComboboxValueIcon", ["className:sx_002f53fcda_c"], []),
                    (
                        "UISDKComboboxInput",
                        ["className:sx_17ce9d495a_c", 'placeholder:"Pick"'],
                        [],
                    ),
                    *CONTROL[2][1:],
                ],
            ),
            (
                "UISDKComboboxContent",
                [
                    'align:"end"',
                    "alignOffset:2",
                    'anchor:"#field"',
                    "arrowPadding:6",
                    "className:sx_700f3a37d4_c",
                    "collisionPadding:4",
                    "keepMounted:true",
                    'side:"top"',
                    "sideOffset:8",
                ],
                [
                    ("UISDKComboboxArrow", ["className:sx_743bf2791e_c"], []),
                    (
                        "UISDKComboboxStatus",
                        ["className:sx_bb6b05c97f_c"],
                        ['"2 results"'],
                    ),
                    (
                        "UISDKComboboxEmpty",
                        ["className:sx_bb6b05c97f_c"],
                        ['"Nothing"'],
                    ),
                    (
                        "UISDKComboboxList",
                        ["className:sx_4e333c0926_c"],
                        [
                            (
                                "UISDKComboboxGroup",
                                ["className:sx_9cfc0d1672_c"],
                                [
                                    (
                                        "UISDKComboboxGroupLabel",
                                        ["className:sx_30c4b7ab3d_c"],
                                        ['"Fruit"'],
                                    ),
                                    (
                                        "UISDKComboboxItem",
                                        [
                                            "className:sx_df424457f1_c",
                                            'keywords:["red"]',
                                            'label:"Apple"',
                                            'value:"a"',
                                        ],
                                        [
                                            CHECK,
                                            (
                                                "UISDKComboboxItemIcon",
                                                [
                                                    "className:sx_002f53fcda_c",
                                                    "mirror:true",
                                                ],
                                                ['"A"'],
                                            ),
                                            ITEM_TEXT,
                                        ],
                                    ),
                                    (
                                        "UISDKComboboxItem",
                                        [
                                            "className:sx_df424457f1_c",
                                            "disabled:true",
                                            "index:1",
                                            'value:"b"',
                                        ],
                                        [
                                            '"Banana"',
                                            (
                                                "UISDKComboboxItemIndicator",
                                                [
                                                    "className:sx_df2de0cf46_c",
                                                    "keepMounted:true",
                                                ],
                                                ['"x"'],
                                            ),
                                        ],
                                    ),
                                ],
                            ),
                            (
                                "UISDKComboboxSeparator",
                                ["className:sx_0ba0c2248f_c"],
                                [],
                            ),
                            (
                                "UISDKComboboxSelectAll",
                                ["className:sx_df424457f1_c"],
                                [
                                    (
                                        '"span"',
                                        ["className:sx_df2de0cf46_c"],
                                        [("svg",), ("svg",)],
                                    ),
                                    '"All"',
                                ],
                            ),
                            (
                                "UISDKComboboxCreate",
                                ["className:sx_df424457f1_c", "minLength:2"],
                                ['"Create"'],
                            ),
                        ],
                    ),
                ],
            ),
        ],
    )


def test_combobox_events(ui_plugin: UIPlugin):
    """Each event passes what UI SDK calls back with: the value, then what a handler takes of the details.

    A handler that takes the reason gets it; one that takes the value alone
    gets the value alone.
    """
    S = ComboboxState
    component = rx.ui.combobox.root(
        value=S.fruit,
        query="x",
        open=True,
        on_value_change=S.pick,
        on_query_change=S.search,
        on_open_change=S.toggle,
        on_open_change_complete=S.toggle,
        on_highlight=S.highlight,
        on_load_more=S.more,
        on_dismiss_attempt=S.refused,
        items=["a", {"value": "b", "label": "B"}],
        empty_items=["a"],
        filter=False,
        auto_highlight="always",
        allow_custom_value=True,
        status="loading",
        pending_announcement="Working",
        loop=False,
        modal="pointer",
        presentation="sheet",
        dismissible=False,
        disabled=True,
        read_only=True,
        form="f",
        debug=True,
    )
    assert tree(component.render()) == (
        "ReflexUIScoped",
        [
            "allowCustomValue:true",
            'autoHighlight:"always"',
            "debug:true",
            "disabled:true",
            "dismissible:false",
            'emptyItems:["a"]',
            "filter:false",
            'form:"f"',
            'items:["a", ({ ["value"] : "b", ["label"] : "B" })]',
            "loop:false",
            'modal:"pointer"',
            "onDismissAttempt:"
            + _handler("refused", '{ ["reason"] : _details?.["reason"] }', "_details"),
            "onHighlight:"
            + _handler(
                "highlight",
                '{ ["value"] : _value, ["index"] : _details?.["index"] }',
                "_value, _details",
            ),
            (
                'onLoadMore:((...args) => (addEvents([(ReflexEvent("reflex___state____state.'
                f'{STATE}.more", ({{  }}), ({{  }})))], args, ({{  }}))))'
            ),
            "onOpenChange:"
            + _handler("toggle", '{ ["open"] : _ev_0 }', "_ev_0, _ev_1"),
            "onOpenChangeComplete:"
            + _handler("toggle", '{ ["open"] : _ev_0 }', "_ev_0"),
            "onQueryChange:"
            + _handler("search", '{ ["query"] : _ev_0 }', "_ev_0, _ev_1"),
            "onValueChange:"
            + _handler(
                "pick",
                '{ ["value"] : _ev_0, ["details"] : ({ reason: _ev_1?.reason, source: _ev_1?.source }) }',
                "_ev_0, _ev_1",
            ),
            "open:true",
            'pendingAnnouncement:"Working"',
            'presentation:"sheet"',
            'query:"x"',
            "readOnly:true",
            "rxAs:UISDKCombobox",
            'rxChange:"onValueChange"',
            'rxValue:"value"',
            'status:"loading"',
            f"value:reflex___state____state__{STATE}.fruit_rx_state_",
        ],
        [],
    )
    create = rx.ui.combobox.create_option("New", on_create=S.create)
    assert tree(create.render()) == (
        "UISDKComboboxCreate",
        [
            "className:sx_df424457f1_c",
            "onCreate:" + _handler("create", '{ ["query"] : _ev_0 }', "_ev_0"),
        ],
        ['"New"'],
    )


def test_combobox_hands_its_look_to_its_parts(ui_plugin: UIPlugin):
    """The root renders no element: its field, label and list take its look, as given to each of them."""
    c = rx.ui.combobox
    component = c.root(
        c.control(c.input()),
        c.chips(c.input()),
        c.label("L"),
        c.content(c.list()),
        size="1",
        variant="soft",
        color_scheme="red",
        radius="full",
        high_contrast=True,
    )
    alone = [
        c.control(
            c.input(), size="1", variant="soft", color_scheme="red", radius="full"
        ),
        c.chips(c.input(), size="1", variant="soft", color_scheme="red", radius="full"),
        c.label("L", size="1"),
        c.content(c.list(), size="1", color_scheme="red", high_contrast=True),
    ]
    rendered = tree(component.render())
    assert rendered[1] == []
    assert rendered[2] == [tree(part.render()) for part in alone]
    assert rendered[2][0][1] == [
        (
            'className:sx_f3a3b88ff8_c + " " + reflexUIClasses_01ac7ed29f + " " + '
            "reflexUIClasses_4c7cd6a7ce"
        ),
        '"data-slot":"combobox-control"',
    ]


def test_combobox_parts_render_from_their_state(ui_plugin: UIPlugin):
    """A part given a function of its state renders it in the browser, under an argument of its own.

    A chip given nothing shows its label and the button that removes it.
    """
    status = rx.ui.combobox.status(
        lambda state: rx.cond(state["loading"], "Loading", state["count"])
    )
    assert tree(status.render()) == (
        "UISDKComboboxStatus",
        [
            'children:((rx_tpl_combobox_status_state) => (jsx(Fragment, ({}), (isTrue(rx_tpl_combobox_status_state?.["loading"]) ? "Loading" : rx_tpl_combobox_status_state?.["count"]))))',
            "className:sx_bb6b05c97f_c",
        ],
        [],
    )
    remove = rx.ui.combobox.chip_remove(
        aria_label=LiteralVar.create("Remove ")
        + Var("rx_tpl_combobox_chip_state").to(ObjectVar)["label"].to(str)
    )
    assert tree(rx.ui.combobox.chip(value="a").render()) == (
        "UISDKComboboxChip",
        [
            (
                'children:((rx_tpl_combobox_chip_state) => (jsx(Fragment, ({}), rx_tpl_combobox_chip_state?.["label"], '
                f"{element(remove)!s})))"
            ),
            "className:sx_9a760d2ab3_c",
            'value:"a"',
        ],
        [],
    )
    assert tree(
        rx.ui.combobox.chip("Apple", rx.ui.combobox.chip_remove(), value="a").render()
    ) == (
        "UISDKComboboxChip",
        ["className:sx_9a760d2ab3_c", 'value:"a"'],
        [
            '"Apple"',
            (
                "UISDKComboboxChipRemove",
                ['"aria-label":"Remove"', "className:sx_7364b7e747_c"],
                [("svg",)],
            ),
        ],
    )
    assert tree(rx.ui.combobox.value(max_labels=2).render()) == (
        "UISDKComboboxValue",
        ["maxLabels:2"],
        [],
    )


def test_combobox_of_a_list(ui_plugin: UIPlugin):
    """The combobox of a list is a label, the field and an option for each, marking what matched."""
    component = rx.ui.combobox(
        [
            "Apple",
            {"value": "b", "label": "Banana", "disabled": True, "keywords": ["yellow"]},
        ],
        label="Fruit",
        placeholder="Pick",
        value=ComboboxState.fruit,
        on_value_change=ComboboxState.pick,
    )
    assert tree(component.render()) == (
        "ReflexUIScoped",
        [
            "onValueChange:"
            + _handler(
                "pick",
                '{ ["value"] : _ev_0, ["details"] : ({ reason: _ev_1?.reason, source: _ev_1?.source }) }',
                "_ev_0, _ev_1",
            ),
            "rxAs:UISDKCombobox",
            'rxChange:"onValueChange"',
            'rxValue:"value"',
            f"value:reflex___state____state__{STATE}.fruit_rx_state_",
        ],
        [
            ("UISDKComboboxLabel", ["className:sx_b3e4b4ff1d_c"], ['"Fruit"']),
            (
                CONTROL[0],
                CONTROL[1],
                [
                    (
                        "UISDKComboboxInput",
                        ["className:sx_17ce9d495a_c", 'placeholder:"Pick"'],
                        [],
                    ),
                    *CONTROL[2][1:],
                ],
            ),
            (
                "UISDKComboboxContent",
                CONTENT_PROPS,
                [
                    EMPTY,
                    (
                        "UISDKComboboxList",
                        ["className:sx_4e333c0926_c"],
                        [
                            (
                                "UISDKComboboxItem",
                                [
                                    "className:sx_df424457f1_c",
                                    'label:"Apple"',
                                    'value:"Apple"',
                                ],
                                [CHECK, ITEM_TEXT],
                            ),
                            (
                                "UISDKComboboxItem",
                                [
                                    "className:sx_df424457f1_c",
                                    "disabled:true",
                                    'keywords:["yellow"]',
                                    'label:"Banana"',
                                    'value:"b"',
                                ],
                                [CHECK, ITEM_TEXT],
                            ),
                        ],
                    ),
                ],
            ),
        ],
    )


def _chips() -> tuple[str, list[str], list[Any]]:
    """The projection of the value of a combobox of several values: a chip for each.

    Returns:
        The projection.
    """
    chip = rx.ui.combobox.chip(value=Var("chip_value"), key=Var("chip_value"))
    return (
        "UISDKComboboxValue",
        [
            (
                "children:((rx_tpl_combobox_value_state) => (jsx(Fragment, ({}), "
                'rx_tpl_combobox_value_state?.["value"]'
                f".map(((chip_value) => {element(chip)!s})))))"
            )
        ],
        [],
    )


def test_combobox_of_several_values(ui_plugin: UIPlugin):
    """A combobox of several values shows a chip for each in its field, keyed by its value."""
    component = rx.ui.combobox(
        ComboboxState.options,
        multiple=True,
        value=ComboboxState.fruits,
        on_value_change=ComboboxState.pick_many,
        clearable=False,
        empty=None,
    )
    rendered = tree(component.render())
    assert rendered[1] == [
        "multiple:true",
        "onValueChange:"
        + _handler("pick_many", '{ ["value"] : _ev_0 }', "_ev_0, _ev_1"),
        "rxAs:UISDKCombobox",
        'rxChange:"onValueChange"',
        'rxValue:"value"',
        f"value:reflex___state____state__{STATE}.fruits_rx_state_",
    ]
    assert rendered[2][0] == (
        "UISDKComboboxChips",
        ["className:sx_23426d33d2_c"],
        [
            _chips(),
            ("UISDKComboboxInput", ["className:sx_17ce9d495a_c"], []),
            CONTROL[2][2],
        ],
    )
    assert rendered[2][1] == (
        "UISDKComboboxContent",
        CONTENT_PROPS,
        [
            (
                "UISDKComboboxList",
                ["className:sx_4e333c0926_c"],
                [
                    (
                        "",
                        [],
                        [
                            (
                                "UISDKComboboxItem",
                                [
                                    "className:sx_df424457f1_c",
                                    "key:index_rx_state_",
                                    "label:item_rx_state_",
                                    "value:item_rx_state_",
                                ],
                                [CHECK, ITEM_TEXT],
                            )
                        ],
                    )
                ],
            )
        ],
    )


def test_combobox_of_a_list_of_dicts_in_state(ui_plugin: UIPlugin):
    """The options of a list of dicts in state take their value and their label from each."""
    component = rx.ui.combobox(ComboboxState.labelled)
    (item,) = tree(component.render())[2][1][2][1][2][0][2]
    assert item == (
        "UISDKComboboxItem",
        [
            "className:sx_df424457f1_c",
            'disabled:item_rx_state_?.["disabled"]',
            "key:index_rx_state_",
            'keywords:item_rx_state_?.["keywords"]',
            'label:(item_rx_state_?.["label"] ?? item_rx_state_?.["value"])',
            'value:item_rx_state_?.["value"]',
        ],
        [CHECK, ITEM_TEXT],
    )


def test_combobox_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a combobox imports its parts from UI SDK's combobox entry, pinned."""
    imports = rx.ui.combobox(["a"])._get_all_imports()
    assert {
        module: names for module, names in imports.items() if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        "@ui-sdk/react@0.1.0-beta.17/combobox": [
            ImportVar(tag="Combobox", alias="UISDKCombobox"),
            ImportVar(tag="ComboboxInput", alias="UISDKComboboxInput"),
            ImportVar(tag="ComboboxClear", alias="UISDKComboboxClear"),
            ImportVar(tag="ComboboxTrigger", alias="UISDKComboboxTrigger"),
            ImportVar(tag="ComboboxContent", alias="UISDKComboboxContent"),
            ImportVar(tag="ComboboxEmpty", alias="UISDKComboboxEmpty"),
            ImportVar(tag="ComboboxList", alias="UISDKComboboxList"),
            ImportVar(tag="ComboboxItem", alias="UISDKComboboxItem"),
            ImportVar(tag="ComboboxItemIndicator", alias="UISDKComboboxItemIndicator"),
            ImportVar(tag="ComboboxItemText", alias="UISDKComboboxItemText"),
        ],
    }


def test_combobox_styles_by_ui_sdk(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """An option is marked where UI SDK says it is highlighted, selected or disabled."""
    item, _, _ = declared_styles(rx.ui.combobox.item("A", value="a"))
    assert {key: item[key] for key in ("color", "backgroundColor", "cursor")} == {
        "color": {
            "default": "inherit",
            "[data-selected]": "var(--rx-list-selected-color, inherit)",
            "[data-highlighted]": "var(--rx-list-highlight-color, inherit)",
            "[data-disabled]": "var(--gray-a8)",
        },
        "backgroundColor": {
            "[data-selected]": "var(--rx-list-selected, transparent)",
            "[data-highlighted]": "var(--rx-list-highlight)",
        },
        "cursor": {"default": "var(--cursor-menu-item)", "[data-disabled]": "default"},
    }


def test_combobox_refuses_a_size_it_does_not_have(ui_plugin: UIPlugin):
    """A size the field does not have is an error that lists the ones it has."""
    with pytest.raises(StyleError) as error:
        rx.ui.combobox.control(size="4")  # pyright: ignore[reportArgumentType]
    assert (
        str(error.value)
        == 'rx.ui.combobox.control: unknown size "4". The values are "1", "2", "3".'
    )


def test_combobox_bound_text_keeps_fast_keys(ui_plugin: UIPlugin):
    """A combobox whose text is bound to state is controlled by its text, which changes at each key."""
    component = rx.ui.combobox.root(
        query=ComboboxState.reason,
        value=ComboboxState.fruit,
        on_query_change=ComboboxState.search,
    )
    assert tree(component.render())[:2] == (
        "ReflexUIScoped",
        [
            "onQueryChange:"
            + _handler("search", '{ ["query"] : _ev_0 }', "_ev_0, _ev_1"),
            f"query:reflex___state____state__{STATE}.reason_rx_state_",
            "rxAs:UISDKCombobox",
            'rxChange:"onQueryChange"',
            'rxValue:"query"',
            f"value:reflex___state____state__{STATE}.fruit_rx_state_",
        ],
    )


def test_combobox_of_a_list_of_dicts_in_state_keeps_their_props(ui_plugin: UIPlugin):
    """An option of a list of dicts in state is disabled and found as its dict says, and shows its value without a label."""
    component = rx.ui.combobox(ComboboxState.stocked)
    (item,) = tree(component.render())[2][1][2][1][2][0][2]
    assert item[1] == [
        "className:sx_df424457f1_c",
        'disabled:item_rx_state_?.["disabled"]',
        "key:index_rx_state_",
        'keywords:item_rx_state_?.["keywords"]',
        'label:(item_rx_state_?.["label"] ?? item_rx_state_?.["value"])',
        'value:item_rx_state_?.["value"]',
    ]


@pytest.mark.parametrize("variant", ["surface", "classic", "soft"])
def test_combobox_field_draws_a_text_field(
    ui_plugin: UIPlugin,
    declared_styles: Callable[[Any], list[dict[str, Any]]],
    variant: Literal["surface", "classic", "soft"],
):
    """The field of a combobox has the fill, the border and the disabled look of a text field, in both appearances."""
    field, _ = declared_styles(
        rx.ui.combobox.control(rx.ui.combobox.input(), variant=variant)
    )
    text_field = declared_styles(rx.ui.text_field(variant=variant))[0]
    keys = ("backgroundColor", "backgroundImage", "boxShadow", "color")
    assert {key: field.get(key) for key in keys} == {
        key: text_field.get(key) for key in keys
    }


def test_combobox_of_several_values_bound_to_state(ui_plugin: UIPlugin):
    """A combobox told by state whether it takes several values shows chips while it does."""
    component = rx.ui.combobox(["a"], multiple=ComboboxState.several)
    rendered = tree(component.render())
    assert rendered[1] == [
        f"multiple:reflex___state____state__{STATE}.several_rx_state_"
    ]
    assert rendered[2][0] == (
        "Fragment",
        [],
        [
            (
                "cond",
                f"reflex___state____state__{STATE}.several_rx_state_",
                (
                    "Fragment",
                    [],
                    [
                        (
                            "UISDKComboboxChips",
                            ["className:sx_23426d33d2_c"],
                            [_chips(), *CONTROL[2]],
                        )
                    ],
                ),
                ("Fragment", [], [CONTROL]),
            )
        ],
    )


def test_combobox_chip_names_the_value_it_removes(ui_plugin: UIPlugin):
    """The button that removes a chip is named after the chip's value for screen readers."""
    remove = rx.ui.combobox.chip_remove(
        aria_label=LiteralVar.create("Remove ")
        + Var("rx_tpl_combobox_chip_state").to(ObjectVar)["label"].to(str)
    )
    assert tree(rx.ui.combobox.chip(value="a").render())[1][0] == (
        "children:((rx_tpl_combobox_chip_state) => (jsx(Fragment, ({}), "
        f'rx_tpl_combobox_chip_state?.["label"], {element(remove)!s})))'
    )


@pytest.mark.parametrize("look", ["radix", "ui-sdk", "none"])
def test_a_field_takes_the_roots_color_and_radius_as_the_look_draws_them(
    monkeypatch: pytest.MonkeyPatch,
    declared_styles: Callable[[Any], list[dict[str, Any]]],
    look: Literal["radix", "ui-sdk", "none"],
):
    """A field given its color and radius by the root has them as one given them itself has: Radix's themes, UI SDK's tokens, or nothing under no look."""
    monkeypatch.setattr(
        get_config(), "plugins", [UIPlugin(theme=rx.ui.Theme(look=look))]
    )
    root = rx.ui.combobox.root(
        rx.ui.combobox.control(), color_scheme="red", radius="full"
    )
    taken = root.children[0]
    given = rx.ui.combobox.control(color_scheme="red", radius="full")
    name = "rx.ui.combobox.control"
    assert taken._themes == (  # pyright: ignore[reportAttributeAccessIssue]
        (color_scheme_styles(name, "red"), radius_styles(name, "full"))
        if look == "radix"
        else ()
    )
    assert taken._styles[:1] == (  # pyright: ignore[reportAttributeAccessIssue]
        [theme_tokens(accent_color="red", radius="full")] if look == "ui-sdk" else []
    )
    assert declared_styles(taken) == declared_styles(given)
    assert taken.render() == given.render()
