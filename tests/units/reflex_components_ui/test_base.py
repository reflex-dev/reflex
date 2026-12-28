"""Tests for reflex_components_ui.base."""

import json
from collections.abc import Callable
from typing import Any, ClassVar, Literal

import pytest
from reflex_base.components.component import Component, field
from reflex_base.components.dynamic import _RENDERING_DYNAMIC_COMPONENT
from reflex_base.components.memo import MEMOS
from reflex_base.config import get_config
from reflex_base.event import EventHandler, passthrough_event_spec
from reflex_base.plugins import CompileContext
from reflex_base.registry import RegistrationContext
from reflex_base.utils.exceptions import ConfigError
from reflex_base.utils.imports import ImportVar
from reflex_base.utils.serializers import serialize
from reflex_base.vars.base import LiteralVar, Var
from reflex_components_core.base.bare import Bare
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_ui import tokens
from reflex_components_ui.base import Part, UIComponent, look_table
from reflex_components_ui.components.progress import Progress
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import ComponentStyles, StyleError
from reflex_components_ui.styles import progress, ui_sdk
from reflex_components_ui.themes import LiteralAccentColor, ThemeError
from reflex_components_ui.ui_sdk_theme import theme_tokens

import reflex as rx
from reflex.compiler import compiler
from reflex.compiler import utils as compiler_utils
from reflex.compiler.plugins.builtin import ApplyStylePlugin

# A page whose elements use the tokens of two modules, two of them equally.
PAGE = """import * as stylex from "@stylexjs/stylex"
import "$/reflex-ui/colors/jade/3.stylex.js"
import "$/reflex-ui/colors/ruby/9.stylex.js"
import {Fragment,createElement as jsx,useEffect} from "react"



const sx_7e30cd30d8 = stylex.create({ s: {"color": "var(--ruby-9)", "top": "8px"} });
const sx_7e30cd30d8_c = stylex.props(sx_7e30cd30d8.s).className;
const sx_f17eb59c2d = stylex.create({ s: {"backgroundColor": "var(--jade-3)"} });
const sx_f17eb59c2d_c = stylex.props(sx_f17eb59c2d.s).className;

function Component() {


  return (
    jsx(Fragment,{},jsx("main",{},jsx("section",{className:sx_7e30cd30d8_c},"ruby"),jsx("section",{className:sx_7e30cd30d8_c},"again"),jsx("div",{className:sx_f17eb59c2d_c},"jade")),jsx("title",{}," | Index"))
  )
}
Component.displayName = "Component(/)";

export default Component;
"""

# A page whose only element was moved into a module of its own.
MEMO_PAGE = """import {Button_button_16aebb6dc2507b2d9dbd113f4fe86da0} from "$/utils/components/Button_button_16aebb6dc2507b2d9dbd113f4fe86da0"
import {Fragment,createElement as jsx,useEffect} from "react"





function Component() {


  return (
    jsx(Fragment,{},jsx(Button_button_16aebb6dc2507b2d9dbd113f4fe86da0,{},"hello"),jsx("title",{}," | Index"))
  )
}
Component.displayName = "Component(/)";

export default Component;
"""

# The module that renders the element: its declaration, the table of its
# bound prop, the import of the tokens it uses and the state its styles read.
MEMO_MODULE = """
import {useStateContext} from "$/utils/context-registry"
import * as stylex from "@stylexjs/stylex"
import "$/reflex-ui/colors/ruby/9.stylex.js"
import {Fragment,createElement as jsx,memo,useEffect} from "react"
import {mergeSlotProps} from "$/utils/state"



const sx_a860bb1ca1 = stylex.create({ s: {"width": "var(--v0)", "borderTopColor": "var(--ruby-9)"}, a0_0: {"color": "white", "backgroundColor": "black"}, a0_1: {"color": "black", "opacity": 0.5}, a0: {"color": "black"} });
const sx_a860bb1ca1_c = stylex.props(sx_a860bb1ca1.s).className;
const sx_a860bb1ca1_0 = { __proto__: null, "solid": stylex.props(sx_a860bb1ca1.a0_0).className, "soft": stylex.props(sx_a860bb1ca1.a0_1).className };
const sx_a860bb1ca1_0d = stylex.props(sx_a860bb1ca1.a0).className;


export const Button_button_16aebb6dc2507b2d9dbd113f4fe86da0 = /*#__PURE__*/ (() => {
const Button_button_16aebb6dc2507b2d9dbd113f4fe86da0 = memo(({children, ...rest}) => {
    const reflex___state____state__tests___units___reflex_components_ui___test_base____base_test_state = useStateContext("reflex___state____state.tests___units___reflex_components_ui___test_base____base_test_state", ["kind_rx_state_", "color_rx_state_"])
    return(
        jsx("button",{...mergeSlotProps(rest, ({ className:sx_a860bb1ca1_c + " " + (sx_a860bb1ca1_0[reflex___state____state__tests___units___reflex_components_ui___test_base____base_test_state.kind_rx_state_] ?? sx_a860bb1ca1_0d), style:({ "--v0": (reflex___state____state__tests___units___reflex_components_ui___test_base____base_test_state.color_rx_state_) ?? "initial" }) }))},children)
    )
});
Button_button_16aebb6dc2507b2d9dbd113f4fe86da0.displayName = "Button";
return Button_button_16aebb6dc2507b2d9dbd113f4fe86da0;
})();
"""

# The module of an rx.memo component, which is named after where it is defined.
RX_MEMO_MODULE = """
import * as stylex from "@stylexjs/stylex"
import "$/reflex-ui/colors/ruby/9.stylex.js"
import {Fragment,createElement as jsx,memo,useEffect} from "react"



const sx_7e30cd30d8 = stylex.create({ s: {"color": "var(--ruby-9)", "top": "8px"} });
const sx_7e30cd30d8_c = stylex.props(sx_7e30cd30d8.s).className;




export const RubyCard_87d7d58e = /*#__PURE__*/ (() => {
const RubyCard_87d7d58e = memo(({}) => {
<no hooks>
    return(
        jsx("section",{className:sx_7e30cd30d8_c},"ruby")
    )
});
RubyCard_87d7d58e.displayName = "RubyCard";
return RubyCard_87d7d58e;
})();
""".replace("<no hooks>", "    ")

# What the browser evaluates for a component held in state.
DYNAMIC_MODULE = (
    "//__reflex_evaluate:[]\n"
    "const React = window.__reflex.react;\n"
    "\n"
    "const {Fragment,createElement: jsx,useEffect} = window.__reflex['react']\n"
    "\n"
    "export default function MySSRComponent () {\n"
    "  \n"
    "  return (\n"
    '    (jsx("button", ({className:"p-8",style:({ ["color"] : "black", '
    '["opacity"] : 0.5, ["paddingTop"] : "4px", ["paddingRight"] : "4px", '
    '["paddingBottom"] : "4px", ["paddingLeft"] : "4px", ["zIndex"] : 2 })}), '
    '"hello"))\n'
    "  )\n"
    "}"
)


class Plain(UIComponent):
    """An element with no look of its own."""


class Card(UIComponent):
    """An element whose look has a condition."""

    tag = "section"

    styles: ClassVar[ComponentStyles] = {
        "base": {"color": {"default": "red", ":hover": "blue"}, "top": "8px"},
    }


class Button(UIComponent):
    """An element with variants, a layout prop and an attribute."""

    tag = "button"

    styles: ClassVar[ComponentStyles] = {
        "base": {"color": "black"},
        "variants": {
            "kind": {
                "solid": {"color": "white", "background_color": "black"},
                "soft": {"opacity": 0.5},
            },
            "size": {"1": {"height": "1em"}, "2": {"height": "2em"}},
        },
        "compound": [
            {"props": {"kind": "solid", "size": "2"}, "style": {"font_weight": 700}},
        ],
    }

    # Which look the button has.
    kind: Var[Literal["solid", "soft"]]

    # How tall the button is.
    size: Var[Literal["1", "2"]]

    # The space between the children.
    gap: Var[str]

    # The tooltip of the element.
    title: Var[str]


class Switch(UIComponent):
    """An element with an inner element that the same props style."""

    tag = "button"

    styles: ClassVar[ComponentStyles] = {
        "base": {"width": "2em"},
        "parts": {
            "track": {"base": {"display": "block"}},
            "thumb": {
                "base": {"width": "1em"},
                "variants": {"size": {"2": {"width": "2em"}}},
            },
        },
    }

    # How large the switch is.
    size: Var[Literal["1", "2"]]

    @classmethod
    def create(cls, *children, **props) -> Component:
        """Create the switch around its track and thumb.

        Args:
            *children: The children of the component.
            **props: The props of the component.

        Returns:
            The component.
        """
        return super().create(
            Part.create(
                Part.create(part="thumb", tag="span"), part="track", tag="span"
            ),
            *children,
            **props,
        )


class BaseTestState(rx.State):
    """State the styles, the props and the class names are bound to."""

    color: rx.Field[str] = rx.field("red")
    names: rx.Field[str] = rx.field("p-8")
    kind: rx.Field[str] = rx.field("solid")
    size: rx.Field[str] = rx.field("1")
    sizes: rx.Field[list[str]] = rx.field(["1", "2"])
    loading: rx.Field[bool] = rx.field(False)
    styles: rx.Field[dict[str, str]] = rx.field(default_factory=dict)
    more_styles: rx.Field[dict[str, str]] = rx.field(default_factory=dict)

    @rx.event
    def noop(self):
        """Do nothing."""


S = BaseTestState

# Styles a type checker refuses, typed loosely to reach the compiler.
MISSPELT: Any = {"paddng": "1em"}
NESTED: Any = {"& > div": {"color": "red"}}
NOT_A_STYLE: Any = ["color: red"]


def test_rendering_without_the_plugin_says_how_to_configure_it(
    monkeypatch: pytest.MonkeyPatch, compile_page: Callable[..., CompileContext]
):
    monkeypatch.setattr(get_config(), "plugins", [])
    with pytest.raises(ConfigError) as raised:
        compile_page(lambda: Card.create("hello"))
    assert (
        str(raised.value)
        == "rx.ui components need rx.plugins.UIPlugin() in rxconfig.py plugins."
    )
    with pytest.raises(ConfigError) as raised:
        Card.create("hello").render()
    assert (
        str(raised.value)
        == "rx.ui components need rx.plugins.UIPlugin() in rxconfig.py plugins."
    )


def test_element_without_styles_is_a_plain_element(ui_plugin: UIPlugin):
    component = Plain.create("hello", class_name="p-8")
    assert component.render() == {
        "name": '"div"',
        "props": ['className:"p-8"'],
        "children": [{"contents": '"hello"'}],
    }
    assert component._get_all_custom_code() == {}
    assert component._get_all_imports() == {}


def test_style_is_spread_from_a_declaration_and_never_a_css_prop(ui_plugin: UIPlugin):
    """The user's style is merged over the component's, by property."""
    component = Card.create("hello", style={"top": "4px", "margin_top": 2})
    assert component._get_all_custom_code() == {
        'const sx_14c89d843a = stylex.create({ s: {"color": {"default": "red", '
        '":hover": "blue"}, "top": "4px", "marginTop": 2} });\n'
        "const sx_14c89d843a_c = stylex.props(sx_14c89d843a.s).className;": None
    }
    assert component.render() == {
        "name": '"section"',
        "props": ["className:sx_14c89d843a_c"],
        "children": [{"contents": '"hello"'}],
    }
    assert component._get_style() == {}


def test_keyword_arguments_are_props_events_attributes_or_styles(ui_plugin: UIPlugin):
    """Only what is none of the first three is read as a CSS property.

    A prop the style table reads and a layout prop are styles too: neither is
    an attribute of the element.
    """
    component = Button.create(
        "save",
        kind="solid",
        size="2",
        gap="3",
        title="Save",
        id="save",
        data_state="on",
        aria_label="Save",
        on_click=S.noop,
        margin_top="1px",
        style={"margin_top": "2px", "top": 0},
    )
    assert component._get_all_custom_code() == {
        'const sx_1027767e47 = stylex.create({ s: {"color": "white", '
        '"backgroundColor": "black", "height": "2em", "fontWeight": 700, "rowGap": '
        '"var(--space-3)", "columnGap": "var(--space-3)", "top": 0, "marginTop": '
        '"1px"} });\n'
        "const sx_1027767e47_c = stylex.props(sx_1027767e47.s).className;": None
    }
    assert component.render()["props"] == [
        '"aria-label":"Save"',
        "className:sx_1027767e47_c",
        '"data-state":"on"',
        'id:"save"',
        (
            'onClick:((_e) => (addEvents([(ReflexEvent("reflex___state____state.'
            'tests___units___reflex_components_ui___test_base____base_test_state.noop", '
            "({  }), ({  })))], [_e], ({  }))))"
        ),
        "ref:ref_save",
        'title:"Save"',
    ]
    assert list(component.event_triggers) == ["on_click"]
    assert component.style == {}


@pytest.mark.parametrize(
    ("create", "message"),
    [
        (
            lambda: Card.create(paddng="1em"),
            'rx.ui.card: unknown CSS property "paddng". Did you mean "padding"?',
        ),
        (
            lambda: Card.create(style=MISSPELT),
            'rx.ui.card: unknown CSS property "paddng". Did you mean "padding"?',
        ),
        (
            lambda: Card.create(style=NESTED),
            (
                'rx.ui.card: style key "& > div" is a nested selector, which rx.ui '
                "styles do not support. Style the child component directly, or keep "
                "rx.card for this element."
            ),
        ),
        (
            # A layout prop of another component is not one of this one.
            lambda: Card.create(spacing="3"),
            (
                'rx.ui.card: no prop "spacing", and no CSS property of that name. '
                "rx.ui.center, rx.ui.checkbox, rx.ui.flex and 8 others take it."
            ),
        ),
        (
            lambda: Card.create(style=NOT_A_STYLE),
            (
                "rx.ui.card: style must be a dict of styles, a list of them or a "
                "Var, not str."
            ),
        ),
        (
            lambda: Button.create(gap=S.color),
            (
                'rx.ui.button: layout prop "gap" is bound to state, but its values '
                'are read at compile time. Bind the "gap" style instead, which takes '
                "any CSS value."
            ),
        ),
        (
            lambda: Card.create(background=S.color),
            (
                'rx.ui.card: style "background" is bound to state, but rx.ui styles '
                "split this shorthand into longhands at compile time. Bind "
                "background_color, background_image and its other longhands instead."
            ),
        ),
    ],
)
def test_style_that_cannot_be_compiled_is_an_error_where_it_is_written(
    create: Callable[[], UIComponent], message: str
):
    with pytest.raises(StyleError) as raised:
        create()
    assert str(raised.value) == message


def test_unknown_event_trigger_is_not_mistaken_for_a_style():
    with pytest.raises(ValueError) as raised:
        Plain.create(on_paddng=S.noop)
    assert str(raised.value) == (
        "The Plain does not take in an `on_paddng` event trigger. Valid triggers "
        "for Plain: ['on_blur', 'on_click', 'on_context_menu', 'on_double_click', "
        "'on_focus', 'on_mount', 'on_mouse_down', 'on_mouse_enter', "
        "'on_mouse_leave', 'on_mouse_move', 'on_mouse_out', 'on_mouse_over', "
        "'on_mouse_up', 'on_scroll', 'on_scroll_end', 'on_unmount']. If Plain is a "
        "third party component make sure to add `on_paddng` to the component's "
        "event triggers. visit "
        "https://reflex.dev/docs/wrapping-react/guide/#event-triggers for more info."
    )


def test_styles_in_a_list_and_keywords_are_written_over_each_other(
    ui_plugin: UIPlugin,
):
    """A key replaces the same key, as in the style of any Reflex component.

    What is written last wins over a shorthand or a longhand written before
    it, and a keyword argument is written after the ``style``.
    """
    component = Plain.create(
        style=[
            {"padding_top": "1px", "_hover": {"color": "red"}},
            {"padding": "2px", "_hover": {"opacity": 0.5}},
            {"padding_top": "3px"},
        ],
        color="blue",
    )
    assert component._get_all_custom_code() == {
        'const sx_1799fc9438 = stylex.create({ s: {"paddingTop": "3px", '
        '"paddingRight": "2px", "paddingBottom": "2px", "paddingLeft": "2px", '
        '"opacity": {":hover": 0.5}, "color": "blue"} });\n'
        "const sx_1799fc9438_c = stylex.props(sx_1799fc9438.s).className;": None
    }


def test_style_per_breakpoint_becomes_blocks_under_media_queries(ui_plugin: UIPlugin):
    named = Plain.create(
        style=rx.breakpoints(initial={"color": "red", "top": 0}, sm={"color": "blue"})
    )
    assert named._get_all_custom_code() == {
        'const sx_10c4c20799 = stylex.create({ s: {"color": {"default": "red", '
        '"@media screen and (min-width: 48em)": "blue"}, "top": 0} });\n'
        "const sx_10c4c20799_c = stylex.props(sx_10c4c20799.s).className;": None
    }
    custom = Plain.create(style=rx.breakpoints({"0px": {"top": 0}, "40em": {"top": 1}}))
    assert custom._get_all_custom_code() == {
        'const sx_8b8c48b483 = stylex.create({ s: {"top": {"@media screen and '
        '(min-width: 0px)": 0, "@media screen and (min-width: 40em)": 1}} });\n'
        "const sx_8b8c48b483_c = stylex.props(sx_8b8c48b483.s).className;": None
    }


def test_literal_class_names_are_joined_with_those_of_the_style(ui_plugin: UIPlugin):
    """The element has one className: its own class names, then the constant."""
    component = Card.create(class_name=["p-8", "m-2"], custom_attrs={"role": "note"})
    assert component.render()["props"] == [
        'className:"p-8 m-2 " + sx_262fdfab15_c',
        'role:"note"',
    ]


def test_class_names_from_state_are_joined_with_those_of_the_style(ui_plugin: UIPlugin):
    component = Card.create(class_name=S.names)
    assert component.render()["props"] == [
        f'className:({S.names!s}) + " " + sx_262fdfab15_c'
    ]


def test_value_bound_to_state_is_a_custom_property_of_the_element(ui_plugin: UIPlugin):
    component = Card.create(width=S.color, class_name="p-8", style=S.styles)
    assert component._get_all_custom_code() == {
        'const sx_bf234bb6b2 = stylex.create({ s: {"color": {"default": "red", '
        '":hover": "blue"}, "top": "8px", "width": "var(--v0)"} });\n'
        "const sx_bf234bb6b2_c = stylex.props(sx_bf234bb6b2.s).className;": None
    }
    assert component.render()["props"] == [
        'className:"p-8 " + sx_bf234bb6b2_c',
        f'style:({{ "--v0": ({S.color!s}) ?? "initial", ...{S.styles!s} }})',
    ]
    # The Vars bring the hooks that read the state into the module.
    assert [str(var) for var in component._get_vars()] == [
        str(S.color),
        str(S.styles),
    ]


def test_whole_style_from_state_is_the_inline_style(ui_plugin: UIPlugin):
    component = Plain.create(style=S.styles)
    assert component._get_all_custom_code() == {}
    assert component.render()["props"] == [f"style:{S.styles!s}"]


def test_whole_styles_from_state_in_a_list_are_spread_in_order(ui_plugin: UIPlugin):
    """Each whole style keeps what the ones after it do not set."""
    styles: Any = [S.styles, {"color": "red"}, S.more_styles]
    component = Plain.create(style=styles)
    assert component.render()["props"] == [
        "className:sx_643bca3ac3_c",
        f"style:({{...{S.styles!s}, ...{S.more_styles!s}}})",
    ]


# The styles of each value of the button's kind, and of a value that is none.
KIND_DECLARATION = (
    'const sx_749372103b = stylex.create({ a0_0: {"color": "white", '
    '"backgroundColor": "black"}, a0_1: {"color": "black", "opacity": 0.5}, a0: '
    '{"color": "black"} });\n'
    'const sx_749372103b_0 = { __proto__: null, "solid": '
    'stylex.props(sx_749372103b.a0_0).className, "soft": '
    "stylex.props(sx_749372103b.a0_1).className };\n"
    "const sx_749372103b_0d = stylex.props(sx_749372103b.a0).className;"
)
KIND_LOOKUP = "(sx_749372103b_0[<kind>] ?? sx_749372103b_0d)"


@pytest.mark.parametrize(
    ("props", "declaration", "rendered"),
    [
        ({"kind": S.kind}, KIND_DECLARATION, [f"className:{KIND_LOOKUP}"]),
        (
            {"kind": S.kind, "class_name": "p-8"},
            KIND_DECLARATION,
            [f'className:"p-8 " + {KIND_LOOKUP}'],
        ),
        (
            {"kind": S.kind, "class_name": S.names},
            KIND_DECLARATION,
            [f'className:(<names>) + " " + {KIND_LOOKUP}'],
        ),
        (
            # Props that a compound style combines are indexed together.
            {"kind": S.kind, "size": S.size},
            (
                'const sx_644072fb04 = stylex.create({ a0_0: {"color": "white", '
                '"backgroundColor": "black", "height": "1em"}, a0_1: {"color": '
                '"white", "backgroundColor": "black", "height": "2em", "fontWeight": '
                '700}, a0_2: {"color": "white", "backgroundColor": "black"}, a0_3: '
                '{"color": "black", "opacity": 0.5, "height": "1em"}, a0_4: {"color": '
                '"black", "opacity": 0.5, "height": "2em"}, a0_5: {"color": "black", '
                '"opacity": 0.5}, a0_6: {"color": "black", "height": "1em"}, a0_7: '
                '{"color": "black", "height": "2em"}, a0_8: {"color": "black"} });\n'
                'const sx_644072fb04_0 = { __proto__: null, "solid": { __proto__: '
                'null, "1": stylex.props(sx_644072fb04.a0_0).className, "2": '
                "stylex.props(sx_644072fb04.a0_1).className, null: "
                'stylex.props(sx_644072fb04.a0_2).className }, "soft": { __proto__: '
                'null, "1": stylex.props(sx_644072fb04.a0_3).className, "2": '
                "stylex.props(sx_644072fb04.a0_4).className, null: "
                "stylex.props(sx_644072fb04.a0_5).className }, null: { __proto__: "
                'null, "1": stylex.props(sx_644072fb04.a0_6).className, "2": '
                "stylex.props(sx_644072fb04.a0_7).className, null: "
                "stylex.props(sx_644072fb04.a0_8).className } };"
            ),
            # A value the table does not list is looked up as the default of
            # its prop, which keeps what the other prop picks.
            [
                (
                    "className:((sx_644072fb04_0[<kind>] ?? sx_644072fb04_0[null])"
                    "[<size>] ?? (sx_644072fb04_0[<kind>] ?? sx_644072fb04_0[null])"
                    "[null])"
                )
            ],
        ),
    ],
)
def test_prop_bound_to_state_indexes_the_class_names_of_its_values(
    ui_plugin: UIPlugin, props: dict[str, Any], declaration: str, rendered: list[str]
):
    component = Button.create(**props)
    assert component._get_all_custom_code() == {declaration: None}
    assert component.render()["props"] == [
        prop
        .replace("<kind>", str(S.kind))
        .replace("<size>", str(S.size))
        .replace("<names>", str(S.names))
        for prop in rendered
    ]


def test_parts_are_styled_by_the_table_of_their_component(ui_plugin: UIPlugin):
    """A part reads the props of its component, bound to state or not."""
    width = (
        'const sx_95ab4202b0 = stylex.create({ s: {"width": "2em"} });\n'
        "const sx_95ab4202b0_c = stylex.props(sx_95ab4202b0.s).className;"
    )
    block = (
        'const sx_1cb1fb1245 = stylex.create({ s: {"display": "block"} });\n'
        "const sx_1cb1fb1245_c = stylex.props(sx_1cb1fb1245.s).className;"
    )
    component = Switch.create("on", size="2")
    # The switch and its thumb have the same style, and share its declaration.
    assert component._get_all_custom_code() == {width: None, block: None}
    assert component.render() == {
        "name": '"button"',
        "props": ["className:sx_95ab4202b0_c"],
        "children": [
            {
                "name": '"span"',
                "props": ["className:sx_1cb1fb1245_c"],
                "children": [
                    {
                        "name": '"span"',
                        "props": ["className:sx_95ab4202b0_c"],
                        "children": [],
                    }
                ],
            },
            {"contents": '"on"'},
        ],
    }
    bound = Switch.create(size=S.size)
    assert bound._get_all_custom_code() == {
        width: None,
        block: None,
        (
            'const sx_bd2235d0fb = stylex.create({ a0_0: {"width": "2em"}, a0: '
            '{"width": "1em"} });\n'
            'const sx_bd2235d0fb_0 = { __proto__: null, "2": '
            "stylex.props(sx_bd2235d0fb.a0_0).className };\n"
            "const sx_bd2235d0fb_0d = stylex.props(sx_bd2235d0fb.a0).className;"
        ): None,
    }
    thumb = bound.render()["children"][0]["children"][0]
    assert thumb == {
        "name": '"span"',
        "props": [f"className:(sx_bd2235d0fb_0[{S.size!s}] ?? sx_bd2235d0fb_0d)"],
        "children": [],
    }
    # The size is a style of the switch and its thumb, not an attribute.
    assert bound.render()["props"] == ["className:sx_95ab4202b0_c"]


def test_parts_a_foreach_or_a_cond_renders_are_styled_too(ui_plugin: UIPlugin):
    """A part rendered once for each item of a list, or under a condition, is a part of the component around it."""
    component = Switch.create(
        rx.foreach(S.sizes, lambda size: Part.create(part="thumb", tag="i")),
        rx.cond(S.loading, Part.create(part="thumb", tag="b")),
    )
    for wrapper in component.children[1:]:
        # What is between the switch and the thumb renders no element.
        thumb = wrapper
        while not isinstance(thumb, Part):
            thumb = thumb.children[0]
        # Without a size the thumb is one em wide.
        assert thumb._element_styles().style.style == {"width": "1em"}  # pyright: ignore[reportAttributeAccessIssue]


def test_part_outside_its_component_says_where_it_belongs(ui_plugin: UIPlugin):
    with pytest.raises(StyleError) as raised:
        Switch.create(Part.create(part="thum"))
    assert str(raised.value) == (
        'rx.ui.switch: its style table has no part "thum". Did you mean "thumb"?'
    )
    with pytest.raises(StyleError) as raised:
        Part.create(part="thumb", color="red")
    assert str(raised.value) == (
        'rx.ui.part: the part "thumb" takes its styles from the style table of its '
        "component. Style it there."
    )
    stray = Plain.create(Part.create(part="thumb"))
    message = (
        'rx.ui.part: the part "thumb" is not in a component whose style table has '
        "it. Create it as a child of its component, or of another part of it."
    )
    with pytest.raises(StyleError) as raised:
        stray.render()
    assert str(raised.value) == message
    # The same holds where the component is evaluated in the browser.
    with pytest.raises(StyleError) as raised:
        serialize(stray)
    assert str(raised.value) == message


def test_styles_of_the_app_apply_before_those_of_the_element(ui_plugin: UIPlugin):
    component = Card.create(top="1px")
    component._add_style_recursive({
        Card: rx.Style({"top": "2px", "color": "green", "_hover": {"left": 0}})
    })
    assert component._get_all_custom_code() == {
        'const sx_802fe7deea = stylex.create({ s: {"color": "green", "top": "1px", '
        '"left": {":hover": 0}} });\n'
        "const sx_802fe7deea_c = stylex.props(sx_802fe7deea.s).className;": None
    }


def test_page_declares_styles_and_imports_the_modules_of_their_tokens(
    ui_plugin: UIPlugin, compile_page: Callable[..., CompileContext]
):
    def page():
        return rx.el.main(
            Card.create("ruby", color=rx.color("ruby", 9)),
            Card.create("again", color=rx.color("ruby", 9)),
            Plain.create("jade", background_color=rx.color("jade", 3)),
        )

    assert compile_page(page).compiled_pages["/"].output_code == PAGE


def test_declaration_and_imports_follow_the_element_into_a_memo_module(
    ui_plugin: UIPlugin, compile_page: Callable[..., CompileContext]
):
    """StyleX only folds a style declared in the module that renders it.

    A value bound to state makes the compiler move the element into a module
    of its own: the declaration and the imports go there, and leave the page.
    """
    ctx = compile_page(
        lambda: Button.create(
            "hello",
            kind=S.kind,
            width=S.color,
            border_top_color=rx.color("ruby", 9),
        )
    )
    assert ctx.compiled_pages["/"].output_code == MEMO_PAGE
    ((_, memo_module),) = compiler.compile_memo_components(
        tuple(ctx.auto_memo_components.values())
    )[0]
    assert memo_module == MEMO_MODULE


def test_declaration_and_imports_follow_the_element_into_an_rx_memo_module(
    ui_plugin: UIPlugin, preserve_memo_registries: None
):
    @rx.memo
    def ruby_card() -> rx.Component:
        return Card.create("ruby", color=rx.color("ruby", 9))

    ((_, memo_module),) = compiler.compile_memo_components((
        next(memo for memo in MEMOS.values() if memo.python_name == "ruby_card"),
    ))[0]
    assert memo_module == RX_MEMO_MODULE


def test_dynamic_component_falls_back_to_an_inline_style():
    """Code evaluated in the browser has no build, no plugin and no StyleX."""
    component = Button.create(
        "hello", kind="soft", style={"padding": "4px", "z_index": 2}, class_name="p-8"
    )
    assert serialize(component) == DYNAMIC_MODULE


def _soft_button() -> UIComponent:
    """Create the button the dynamic module above renders.

    Returns:
        The button.
    """
    return Button.create(
        "hello", kind="soft", style={"padding": "4px", "z_index": 2}, class_name="p-8"
    )


def test_dynamic_component_whose_imports_a_page_read_never_imports_stylex():
    """The imports of a page and of code for the browser are kept apart."""
    component = _soft_button()
    assert list(component._get_all_imports()) == ["@stylexjs/stylex"]
    assert serialize(component) == DYNAMIC_MODULE
    assert list(component._get_all_imports()) == ["@stylexjs/stylex"]


def test_page_imports_stylex_for_a_component_that_was_serialized_first():
    """Serializing a component for the browser does not empty its page imports."""
    component = _soft_button()
    assert serialize(component) == DYNAMIC_MODULE
    assert list(component._get_all_imports()) == ["@stylexjs/stylex"]


def test_initial_state_reads_the_imports_of_a_dynamic_component(
    monkeypatch: pytest.MonkeyPatch,
):
    """A component in the initial state hands StyleX to neither npm nor the browser.

    Args:
        monkeypatch: The pytest fixture that undoes the change.
    """
    component = _soft_button()
    monkeypatch.setattr(
        compiler_utils, "compile_state", lambda state: {"state": {"held": component}}
    )
    libraries = RegistrationContext.ensure_context().bundled_libraries
    before = list(libraries)
    component_imports: dict[str, Any] = {}
    try:
        _, initial_state = compiler_utils._compile_initial_state(
            rx.State, component_imports=component_imports
        )
        assert component_imports == {}
        assert libraries == before
    finally:
        libraries[:] = before
    assert initial_state == json.dumps({"state": {"held": DYNAMIC_MODULE}})


@pytest.mark.parametrize(
    ("create", "message"),
    [
        (
            lambda: Card.create("hello"),
            (
                'rx.ui.card: the style "color" has conditions ("default", ":hover"), '
                "which a component rendered from state cannot apply: its code is "
                "evaluated in the browser and never reaches the StyleX compiler. Use an "
                "unconditional value there, or render the component in a page and show "
                "it with rx.cond."
            ),
        ),
        (
            lambda: Plain.create(width=S.color),
            (
                'rx.ui.plain: the style "width" is bound to state, which a component '
                "rendered from state cannot apply: its code is evaluated in the browser "
                "and never reaches the StyleX compiler. Use a literal value there, or "
                "render the component in a page and show it with rx.cond."
            ),
        ),
        (
            lambda: Button.create(kind=S.kind),
            (
                'rx.ui.button: the props "kind" select a style and are bound to '
                "state, which a component rendered from state cannot apply: its code is "
                "evaluated in the browser and never reaches the StyleX compiler. Give "
                "them literal values there, or render the component in a page and show "
                "it with rx.cond."
            ),
        ),
    ],
)
def test_dynamic_component_cannot_have_a_style_that_needs_the_compiler(
    create: Callable[[], UIComponent], message: str
):
    with pytest.raises(StyleError) as raised:
        serialize(create())
    assert str(raised.value) == message


class Chip(UIComponent):
    """An element with a color of its own."""

    tag = "span"

    styles: ClassVar[ComponentStyles] = {
        "base": {"background_color": tokens.accent[9], "color": tokens.accent.contrast},
    }

    # The accent color of the element.
    color_scheme: Var[LiteralAccentColor]


CHIP_PAGE = """import * as stylex from "@stylexjs/stylex"
import "$/reflex-ui/tokens/accent.stylex.js"
import {className as reflexUIClassName} from "$/reflex-ui/class-name.js"
import {accentRed} from "$/reflex-ui/themes/accent/red.js"
import {focusScope} from "$/reflex-ui/themes/focus.js"
import {useRegisteredRef} from "$/utils/refs"
import {accentGray} from "$/reflex-ui/themes/accent/gray.js"
import {Chip_span_a1f191971c1d0b090104807deb864e69} from "$/utils/components/Chip_span_a1f191971c1d0b090104807deb864e69"
import {Fragment,createElement as jsx,useEffect} from "react"



const sx_8f99169642 = stylex.create({ s: {"backgroundColor": "var(--accent-9)", "color": "var(--accent-contrast)"} });
const sx_8f99169642_c = stylex.props(sx_8f99169642.s).className;
const reflexUIClasses_01ac7ed29f = reflexUIClassName(accentRed, focusScope);
const reflexUIClasses_fe8edd03f8 = reflexUIClassName(accentGray);

function Component() {
const ref_gray = useRegisteredRef("ref_gray");

  return (
    jsx(Fragment,{},jsx("main",{},jsx("span",{className:sx_8f99169642_c},"theme"),jsx("span",{className:"p-8 " + sx_8f99169642_c + " " + reflexUIClasses_01ac7ed29f},"red"),jsx("span",{className:sx_8f99169642_c + " " + reflexUIClasses_01ac7ed29f},"red again"),jsx("span",{className:sx_8f99169642_c + " " + reflexUIClasses_fe8edd03f8,id:"gray",ref:ref_gray},"gray"),jsx(Chip_span_a1f191971c1d0b090104807deb864e69,{},"bound")),jsx("title",{}," | Index"))
  )
}
Component.displayName = "Component(/)";

export default Component;
"""

BOUND_CHIP = """
import {useStateContext} from "$/utils/context-registry"
import * as stylex from "@stylexjs/stylex"
import "$/reflex-ui/tokens/accent.stylex.js"
import {className as reflexUIClassName} from "$/reflex-ui/class-name.js"
import {accentAmber} from "$/reflex-ui/themes/accent/amber.js"
import {accentBlue} from "$/reflex-ui/themes/accent/blue.js"
import {accentBronze} from "$/reflex-ui/themes/accent/bronze.js"
import {accentBrown} from "$/reflex-ui/themes/accent/brown.js"
import {accentCrimson} from "$/reflex-ui/themes/accent/crimson.js"
import {accentCyan} from "$/reflex-ui/themes/accent/cyan.js"
import {accentGold} from "$/reflex-ui/themes/accent/gold.js"
import {accentGrass} from "$/reflex-ui/themes/accent/grass.js"
import {accentGray} from "$/reflex-ui/themes/accent/gray.js"
import {accentGreen} from "$/reflex-ui/themes/accent/green.js"
import {accentIndigo} from "$/reflex-ui/themes/accent/indigo.js"
import {accentIris} from "$/reflex-ui/themes/accent/iris.js"
import {accentJade} from "$/reflex-ui/themes/accent/jade.js"
import {accentLime} from "$/reflex-ui/themes/accent/lime.js"
import {accentMint} from "$/reflex-ui/themes/accent/mint.js"
import {accentOrange} from "$/reflex-ui/themes/accent/orange.js"
import {accentPink} from "$/reflex-ui/themes/accent/pink.js"
import {accentPlum} from "$/reflex-ui/themes/accent/plum.js"
import {accentPurple} from "$/reflex-ui/themes/accent/purple.js"
import {accentRed} from "$/reflex-ui/themes/accent/red.js"
import {accentRuby} from "$/reflex-ui/themes/accent/ruby.js"
import {accentSky} from "$/reflex-ui/themes/accent/sky.js"
import {accentTeal} from "$/reflex-ui/themes/accent/teal.js"
import {accentTomato} from "$/reflex-ui/themes/accent/tomato.js"
import {accentViolet} from "$/reflex-ui/themes/accent/violet.js"
import {accentYellow} from "$/reflex-ui/themes/accent/yellow.js"
import {focusScope} from "$/reflex-ui/themes/focus.js"
import {Fragment,createElement as jsx,memo,useEffect} from "react"
import {mergeSlotProps} from "$/utils/state"



const sx_8f99169642 = stylex.create({ s: {"backgroundColor": "var(--accent-9)", "color": "var(--accent-contrast)"} });
const sx_8f99169642_c = stylex.props(sx_8f99169642.s).className;
const reflexUIColorSchemes = { __proto__: null, "amber": reflexUIClassName(accentAmber, focusScope), "blue": reflexUIClassName(accentBlue, focusScope), "bronze": reflexUIClassName(accentBronze, focusScope), "brown": reflexUIClassName(accentBrown, focusScope), "crimson": reflexUIClassName(accentCrimson, focusScope), "cyan": reflexUIClassName(accentCyan, focusScope), "gold": reflexUIClassName(accentGold, focusScope), "grass": reflexUIClassName(accentGrass, focusScope), "gray": reflexUIClassName(accentGray), "green": reflexUIClassName(accentGreen, focusScope), "indigo": reflexUIClassName(accentIndigo, focusScope), "iris": reflexUIClassName(accentIris, focusScope), "jade": reflexUIClassName(accentJade, focusScope), "lime": reflexUIClassName(accentLime, focusScope), "mint": reflexUIClassName(accentMint, focusScope), "orange": reflexUIClassName(accentOrange, focusScope), "pink": reflexUIClassName(accentPink, focusScope), "plum": reflexUIClassName(accentPlum, focusScope), "purple": reflexUIClassName(accentPurple, focusScope), "red": reflexUIClassName(accentRed, focusScope), "ruby": reflexUIClassName(accentRuby, focusScope), "sky": reflexUIClassName(accentSky, focusScope), "teal": reflexUIClassName(accentTeal, focusScope), "tomato": reflexUIClassName(accentTomato, focusScope), "violet": reflexUIClassName(accentViolet, focusScope), "yellow": reflexUIClassName(accentYellow, focusScope) };


export const Chip_span_a1f191971c1d0b090104807deb864e69 = /*#__PURE__*/ (() => {
const Chip_span_a1f191971c1d0b090104807deb864e69 = memo(({children, ...rest}) => {
    const reflex___state____state__tests___units___reflex_components_ui___test_base____base_test_state = useStateContext("reflex___state____state.tests___units___reflex_components_ui___test_base____base_test_state", ["color_rx_state_"])
    return(
        jsx("span",{...mergeSlotProps(rest, ({ className:sx_8f99169642_c + " " + reflexUIColorSchemes[reflex___state____state__tests___units___reflex_components_ui___test_base____base_test_state.color_rx_state_] }))},children)
    )
});
Chip_span_a1f191971c1d0b090104807deb864e69.displayName = "Chip";
return Chip_span_a1f191971c1d0b090104807deb864e69;
})();
"""


def test_color_scheme_is_the_accent_of_the_element(
    ui_plugin: UIPlugin, compile_page: Callable[..., CompileContext]
):
    """A literal color imports its accent; one bound to state imports them all."""

    def page():
        return rx.el.main(
            Chip.create("theme"),
            Chip.create("red", color_scheme="red", class_name="p-8"),
            Chip.create("red again", color_scheme="red"),
            Chip.create("gray", color_scheme="gray", id="gray"),
            Chip.create("bound", color_scheme=S.color),  # pyright: ignore [reportArgumentType]
        )

    ctx = compile_page(page)
    assert ctx.compiled_pages["/"].output_code == CHIP_PAGE
    files, _ = compiler.compile_memo_components(ctx.auto_memo_components.values())
    assert [code for path, code in files if "Chip_span_" in path] == [BOUND_CHIP]


def test_color_scheme_must_be_an_accent_color():
    with pytest.raises(ThemeError) as raised:
        Chip.create("hello", color_scheme="slate")  # pyright: ignore [reportArgumentType]
    assert str(raised.value) == (
        'rx.ui.chip: unknown color_scheme "slate". The values are "tomato", '
        '"red", "ruby", "crimson", "pink", "plum", "purple", "violet", "iris", '
        '"indigo", "blue", "cyan", "teal", "jade", "green", "grass", "brown", '
        '"orange", "sky", "mint", "lime", "yellow", "amber", "gold", "bronze", '
        '"gray".'
    )


def test_color_scheme_is_a_css_property_of_a_component_without_the_prop(
    ui_plugin: UIPlugin,
):
    """Only a component that declares the prop reads it as an accent."""
    component = Plain.create("hello", color_scheme="dark")
    assert component._get_all_custom_code() == {
        'const sx_b7c693ea0b = stylex.create({ s: {"colorScheme": "dark"} });\n'
        "const sx_b7c693ea0b_c = stylex.props(sx_b7c693ea0b.s).className;": None
    }


def test_dynamic_component_cannot_have_a_color_scheme():
    with pytest.raises(StyleError) as raised:
        serialize(Chip.create("hello", color_scheme="red"))
    assert str(raised.value) == (
        "rx.ui.chip: color_scheme cannot be applied to a component rendered "
        "from state: its code is evaluated in the browser and never reaches "
        "the StyleX compiler. Render the component in a page and show it with "
        "rx.cond."
    )


def test_element_never_asks_for_emotion(mocker):
    """An rx.ui element has no ``css`` prop, and is not rendered to find out.

    Its imports are also read where it cannot be rendered: for a component
    held in state, before it is serialized as a dynamic component.
    """
    component = Button.create("hello", kind="soft", style={"padding": "4px"})
    render = mocker.spy(Button, "_render")
    token = _RENDERING_DYNAMIC_COMPONENT.set(True)
    try:
        imports = component._get_all_imports()
    finally:
        _RENDERING_DYNAMIC_COMPONENT.reset(token)
    assert imports == {}
    assert render.call_count == 0


class Tag(UIComponent, rx.el.elements.Span):
    """A component with every kind of prop that changes its element."""

    tag = "span"

    styles: ClassVar[ComponentStyles] = {
        "base": {"display": "inline-flex"},
        "variants": {
            "size": {"1": {"height": "1em"}, "2": {"height": "2em"}},
            # A variant wins the name over the layout prop `align`.
            "align": {"left": {"text_align": "left"}},
        },
    }

    _as_tags: ClassVar[frozenset[str]] = frozenset(("span", "label"))

    as_child: Var[bool]

    as_: Var[Literal["span", "label", "kbd"]]

    size: Var[Responsive[Literal["1", "2"]]]

    align: Var[Literal["left"]]

    spacing: Var[Literal["1", "2", "3"]] = Var.create("2")


TAG_STYLE = {
    "display": "inline-flex",
    "rowGap": "var(--space-2)",
    "columnGap": "var(--space-2)",
}


def test_element_class_gives_a_component_the_attributes_of_its_tag(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """The element's props are attributes, never styles."""
    component = Tag.create("new", title="New", tab_index=0, hidden=True)
    assert component.render() == {
        "name": '"span"',
        "props": [
            "className:sx_b2180e046d_c",
            "hidden:true",
            "tabIndex:0",
            'title:"New"',
        ],
        "children": [{"contents": '"new"'}],
    }
    assert declared_styles(component)[0] == TAG_STYLE


def test_default_of_a_layout_prop_applies_until_the_element_sets_it(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    assert declared_styles(Tag.create(spacing="1"))[0] == {
        "display": "inline-flex",
        "rowGap": "var(--space-1)",
        "columnGap": "var(--space-1)",
    }


def test_prop_a_table_reads_is_a_variant_whatever_its_name(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    assert declared_styles(Tag.create(align="left"))[0] == {
        **TAG_STYLE,
        "textAlign": "left",
    }


@pytest.mark.parametrize(
    ("props", "message"),
    [
        (
            {"size": "12"},
            'rx.ui.tag: unknown size "12". Did you mean "2"? The values are "1", "2".',
        ),
        (
            {"size": rx.breakpoints(initial="1", md="large")},
            'rx.ui.tag: unknown size "large". The values are "1", "2".',
        ),
        (
            {"spacing": "5"},
            'rx.ui.tag: unknown spacing "5". The values are "1", "2", "3".',
        ),
        (
            {"as_": "labl"},
            (
                'rx.ui.tag: unknown as_ "labl". Did you mean "label"? The values '
                'are "span", "label", "kbd".'
            ),
        ),
    ],
)
def test_value_a_prop_does_not_take_names_the_component_and_the_values(
    props: dict[str, Any], message: str
):
    with pytest.raises(StyleError) as error:
        Tag.create(**props)
    assert str(error.value) == message


@pytest.mark.parametrize(
    ("as_", "tag"),
    [
        (None, '"span"'),
        ("label", '"label"'),
        # A tag Radix Themes does not render falls back to the component's.
        ("kbd", '"span"'),
        # Bound to state, the tag is an expression.
        (Var("kind", _var_type=str), "kind"),
    ],
)
def test_as_names_the_tag_of_the_element(ui_plugin: UIPlugin, as_: Any, tag: str):
    component = Tag.create("new", as_=as_)
    assert component.render() == {
        "name": tag,
        "props": ["className:sx_b2180e046d_c"],
        "children": [{"contents": '"new"'}],
    }


def test_as_child_renders_the_child_with_the_props_and_styles_of_both(
    ui_plugin: UIPlugin,
):
    """The props of the child win; the class names of both stand together."""
    component = Tag.create(
        rx.el.a("docs", href="/docs", title="Docs", class_name="mine"),
        as_child=True,
        title="A tag",
        id="tag",
        class_name="yours",
        size="1",
    )
    assert component.render() == {
        "name": "ReactRouterLink",
        "props": [
            'className:"yours mine " + sx_df8e5c49fb_c',
            'id:"tag"',
            "ref:ref_tag",
            'title:"Docs"',
            'to:"/docs"',
        ],
        "children": [{"contents": '"docs"'}],
    }


class AsChildState(rx.State):
    """The handlers an element and the child it renders as both give."""

    @rx.event
    def save(self):
        """Save, the child's handler."""

    @rx.event
    def track(self):
        """Track, the element's handler."""


def test_as_child_attaches_the_element_to_the_refs_of_both(ui_plugin: UIPlugin):
    """An element both give an id keeps the child's id and is the target of both refs."""
    component = Tag.create(
        rx.el.input(id="inner"), as_child=True, id="target", size="1"
    )
    assert component.render() == {
        "name": '"input"',
        "props": [
            "className:sx_df8e5c49fb_c",
            'id:"inner"',
            "ref:joinRefs(ref_inner, ref_target)",
        ],
        "children": [],
    }
    assert component._get_all_imports()["$/utils/refs"] == [
        ImportVar(tag="useRegisteredRef"),
        ImportVar(tag="joinRefs"),
    ]
    assert list(component._get_all_hooks()) == [
        'const ref_target = useRegisteredRef("ref_target");',
        'const ref_inner = useRegisteredRef("ref_inner");',
    ]


@pytest.mark.parametrize(
    ("own", "child", "ref", "imports"),
    [
        (
            {"ref": Var(_js_expr="ownRef")},
            {"id": "inner"},
            "ref:joinRefs(ref_inner, ownRef)",
            [ImportVar(tag="joinRefs"), ImportVar(tag="useRegisteredRef")],
        ),
        (
            {"id": "target"},
            {"ref": Var(_js_expr="childRef")},
            "ref:joinRefs(childRef, ref_target)",
            [ImportVar(tag="useRegisteredRef"), ImportVar(tag="joinRefs")],
        ),
        (
            {"id": "target"},
            {},
            "ref:ref_target",
            [ImportVar(tag="useRegisteredRef")],
        ),
    ],
)
def test_as_child_imports_what_joins_refs_only_when_both_give_one(
    ui_plugin: UIPlugin,
    own: dict[str, Any],
    child: dict[str, Any],
    ref: str,
    imports: list[ImportVar],
):
    """A ref given as a prop is joined like one an id makes, and only a joined one imports joinRefs.

    Args:
        ui_plugin: The plugin that compiles the styles.
        own: The ref or id of the component.
        child: The ref or id of its child.
        ref: The ref the element renders.
        imports: What the page imports from the module of refs.
    """
    component = Tag.create(rx.el.input(**child), as_child=True, size="1", **own)
    assert [
        prop for prop in component.render()["props"] if prop.startswith("ref:")
    ] == [ref]
    assert component._get_all_imports()["$/utils/refs"] == imports


def test_nested_as_child_imports_what_joins_the_ref_a_child_passes_on(
    ui_plugin: UIPlugin,
):
    """An element given a ref by an id two levels apart imports what joins the refs."""
    component = Tag.create(
        Tag.create(rx.el.input(id="inner"), as_child=True, size="1"),
        as_child=True,
        id="target",
        size="1",
    )
    assert [p for p in component.render()["props"] if p.startswith("ref:")] == [
        "ref:joinRefs(ref_inner, ref_target)"
    ]
    assert component._get_all_imports()["$/utils/refs"] == [
        ImportVar(tag="useRegisteredRef"),
        ImportVar(tag="joinRefs"),
    ]


def test_as_child_runs_the_handlers_of_both_the_child_first(ui_plugin: UIPlugin):
    """A handler both give runs the child's, then the element's, as Radix's Slot does."""
    state = AsChildState.get_full_name()

    def handler(name: str, params: str, args: str) -> str:
        """Render the handler of an event of the state.

        Args:
            name: The event.
            params: The parameters of the handler.
            args: The arguments it hands the event.

        Returns:
            The handler's code.
        """
        return (
            f'(({params}) => (addEvents([(ReflexEvent("{state}.{name}", ({{  }}), '
            f"({{  }})))], {args}, ({{  }}))))"
        )

    component = Tag.create(
        rx.el.button("Save", on_click=AsChildState.save, on_blur=AsChildState.save),
        as_child=True,
        on_click=AsChildState.track,
        on_focus=AsChildState.track,
        size="1",
    )
    save, track = handler("save", "_e", "[_e]"), handler("track", "_e", "[_e]")
    assert component.render() == {
        "name": '"button"',
        "props": [
            "className:sx_df8e5c49fb_c",
            f"onBlur:{handler('save', '...args', 'args')}",
            (
                f"onClick:((...args) => {{ const result = ({save})(...args); "
                f"({track})(...args); return result; }})"
            ),
            f"onFocus:{handler('track', '...args', 'args')}",
        ],
        "children": [{"contents": '"Save"'}],
    }


def test_as_child_merges_the_styles_of_an_rx_ui_child_over_its_own(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """One declaration holds the styles of both, the child's winning."""
    child = Plain.create("inner", color="red", display="grid")
    component = Tag.create(child, as_child=True, size="2", spacing="1")
    assert declared_styles(component)[0] == {
        "display": "grid",
        "height": "2em",
        "rowGap": "var(--space-1)",
        "columnGap": "var(--space-1)",
        "color": "red",
    }
    # The child declares nothing of its own.
    assert declared_styles(child)[0] == {}
    assert child.add_custom_code() == []
    assert component.render() == {
        "name": '"div"',
        "props": ["className:sx_e7a15007dc_c"],
        "children": [{"contents": '"inner"'}],
    }


def test_as_child_reaches_through_a_child_that_has_it_too(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    component = Tag.create(
        Tag.create(rx.el.a("docs", href="/docs"), as_child=True, size="1"),
        as_child=True,
        size="2",
        id="outer",
    )
    assert declared_styles(component)[0] == {**TAG_STYLE, "height": "1em"}
    assert component.render() == {
        "name": "ReactRouterLink",
        "props": [
            "className:sx_df8e5c49fb_c",
            'id:"outer"',
            "ref:ref_outer",
            'to:"/docs"',
        ],
        "children": [{"contents": '"docs"'}],
    }


@pytest.mark.parametrize(
    ("children", "as_child", "message"),
    [
        (
            (),
            True,
            (
                "rx.ui.tag: as_child renders the only child in place of the element, "
                "so it needs exactly one child that is an element, not none."
            ),
        ),
        (
            ("one", "two"),
            True,
            (
                "rx.ui.tag: as_child renders the only child in place of the element, "
                "so it needs exactly one child that is an element, not 2 children."
            ),
        ),
        (
            ("text",),
            True,
            (
                "rx.ui.tag: as_child renders the only child in place of the element, "
                "so it needs exactly one child that is an element, not a Bare."
            ),
        ),
        (
            ("text",),
            Var("open", _var_type=bool),
            (
                "rx.ui.tag: as_child is bound to state, but the element is chosen at "
                "compile time. Give it True or False, and choose between two "
                "components with rx.cond."
            ),
        ),
    ],
)
def test_as_child_needs_one_element_known_at_compile_time(
    children: tuple[Any, ...], as_child: Any, message: str
):
    with pytest.raises(StyleError) as error:
        Tag.create(*children, as_child=as_child)
    assert str(error.value) == message


class Centered(Tag):
    """A component whose class adds a style when an app is compiled."""

    def add_style(self) -> dict[str, Any] | None:
        """Add the style of the class.

        Returns:
            The style.
        """
        return {"justify_content": "center", "display": "flex"}


CENTERED_PAGE = """import * as stylex from "@stylexjs/stylex"
import "$/reflex-ui/tokens/space.stylex.js"
import {Fragment,createElement as jsx,useEffect} from "react"



const sx_95585a7173 = stylex.create({ s: {"display": "flex", "rowGap": "var(--space-2)", "columnGap": "var(--space-2)", "justifyContent": "center", "color": "red"} });
const sx_95585a7173_c = stylex.props(sx_95585a7173.s).className;

function Component() {


  return (
    jsx(Fragment,{},jsx("span",{className:sx_95585a7173_c},"new"),jsx("title",{}," | Index"))
  )
}
Component.displayName = "Component(/)";

export default Component;
"""


def test_compile_merges_the_styles_it_gives_a_copy_of_the_component(
    ui_plugin: UIPlugin, compile_page: Callable[..., CompileContext]
):
    """The style of ``add_style`` reaches the declaration of a compiled page."""
    page = compile_page(
        lambda: Centered.create("new", color="red"), ApplyStylePlugin(style={})
    )
    assert page.compiled_pages["/"].output_code == CENTERED_PAGE


class RedChip(Chip):
    """A chip that is red unless it is told otherwise."""

    color_scheme: Var[LiteralAccentColor] = field(default=LiteralVar.create("red"))


def test_default_color_scheme_of_a_component_is_its_accent(ui_plugin: UIPlugin):
    """The accent a field defaults to applies until the element sets one."""
    red = Chip.create("red", color_scheme="red").render()
    assert red["props"] == [
        'className:sx_8f99169642_c + " " + reflexUIClasses_01ac7ed29f'
    ]
    assert RedChip.create("red").render() == red
    assert (
        RedChip.create("gray", color_scheme="gray").render()["props"]
        == Chip.create("gray", color_scheme="gray").render()["props"]
    )


class ShownState(rx.State):
    """What a component reads its value from, with no handler of its change."""

    shown: bool = False
    level: list[float] = [30.0]


def test_a_value_bound_to_state_without_a_handler_is_the_states_alone(
    ui_plugin: UIPlugin,
):
    """A component bound to state but given no handler of its change keeps no value of its own: it shows what the state says, as before."""
    dialog = rx.ui.dialog.root(rx.ui.dialog.content("x"), open=ShownState.shown)
    slider = rx.ui.slider(value=ShownState.level)
    assert (dialog.render()["name"], dialog.render()["props"]) == (
        "UISDKDialog",
        [f"open:{ShownState.shown!s}"],
    )
    assert (slider.render()["name"], slider.render()["props"]) == (
        "UISDKSlider",
        ["className:sx_9d165cc942_c", f"value:{ShownState.level!s}"],
    )


@pytest.mark.parametrize("look", ["ui-sdk", "none"])
def test_under_another_look_an_element_has_no_look_of_radix_and_says_its_slot(
    monkeypatch: pytest.MonkeyPatch,
    declared_styles: Callable[[Any], list[dict[str, Any]]],
    look: str,
):
    """Under UI SDK's look or none, a button has none of Radix's styles nor themes, and says its variants, with Radix's defaults, for a stylesheet to select it by.

    UI SDK's button says its slot itself. Its accent color is UI SDK's tokens
    under UI SDK's look, and nothing under none: no scale of Radix Themes is
    loaded.
    """
    monkeypatch.setattr(
        get_config(),
        "plugins",
        [UIPlugin(theme=rx.ui.Theme(look=look))],  # pyright: ignore[reportArgumentType]
    )
    button = rx.ui.button("Save", color_scheme="ruby")
    attributes = [
        '"data-accent-color":"ruby"',
        '"data-size":"2"',
        '"data-variant":"solid"',
    ]
    if look == "none":
        assert button.render()["props"] == attributes
        assert declared_styles(button) == [{}]
    else:
        assert button.render()["props"] == ["className:sx_7f1d8b8dfa_c", *attributes]
        assert declared_styles(button) == [theme_tokens(accent_color="ruby")]
    # UI SDK's button, and StyleX for the tokens: no theme module of the
    # javascript package.
    sdk = {"@ui-sdk/core@0.1.0-beta.17", "@ui-sdk/react@0.1.0-beta.17/button"}
    assert set(button._get_all_imports()) == (
        {"@stylexjs/stylex", *sdk} if look == "ui-sdk" else sdk
    )


class LookSizeState(rx.State):
    """What the size of an element is bound to under another look."""

    size: rx.Field[str] = rx.field("1")


def test_under_another_look_a_value_for_each_breakpoint_is_no_attribute(
    monkeypatch: pytest.MonkeyPatch,
):
    """A size given for each breakpoint is left off, as no stylesheet could select it; one bound to state is said as it is."""
    monkeypatch.setattr(
        get_config(), "plugins", [UIPlugin(theme=rx.ui.Theme(look="none"))]
    )
    responsive = rx.ui.button("Save", size={"initial": "1", "md": "2"})  # pyright: ignore[reportArgumentType]
    assert responsive.render()["props"] == [
        '"data-variant":"solid"',
    ]
    bound = rx.ui.button("Save", size=LookSizeState.size)  # pyright: ignore[reportArgumentType]
    assert bound.render()["props"] == [
        f'"data-size":{LookSizeState.size!s}',
        '"data-variant":"solid"',
    ]


def test_under_ui_sdks_look_a_native_control_has_a_look_of_its_own(
    monkeypatch: pytest.MonkeyPatch,
):
    """A native control, which UI SDK's stylesheet does not draw, has its table for UI SDK's look; a component with parts keeps them, with no look; layout has its table under every look."""
    monkeypatch.setattr(
        get_config(), "plugins", [UIPlugin(theme=rx.ui.Theme(look="ui-sdk"))]
    )
    from reflex_components_ui.base import look_table
    from reflex_components_ui.components.checkbox import Checkbox
    from reflex_components_ui.components.tabs import TabsTrigger
    from reflex_components_ui.layout.flex import Flex
    from reflex_components_ui.styles import ui_sdk

    assert look_table(Checkbox, "ui-sdk") is ui_sdk.CHECKBOX
    assert look_table(Checkbox, "none") == {}
    assert look_table(Checkbox, "radix") is Checkbox.styles
    # Its parts have no look there: Radix's look alone renders the hidden copy.
    assert look_table(TabsTrigger, "ui-sdk") == {"parts": {"inner": {}, "hidden": {}}}
    # The same object each time: the merge keeps tables by their identity.
    assert look_table(TabsTrigger, "none") is look_table(TabsTrigger, "none")
    assert Flex._look_free  # pyright: ignore[reportAttributeAccessIssue]


class Paged(UIComponent):
    """A component with two values a state controls: a value and a page."""

    tag = "Paged"

    library = "paged"

    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = (
        ("value", "value", "onChange", "on_change"),
        ("month", "month", "onMonthChange", "on_month_change"),
    )

    value: Var[str] = field(doc="The value.")

    month: Var[int] = field(doc="The page.")

    on_change: EventHandler[passthrough_event_spec(str)] = field(doc="")

    on_month_change: EventHandler[passthrough_event_spec(int)] = field(doc="")


class PagedState(rx.State):
    """What a component with two controlled values is bound to."""

    value: str = ""
    month: int = 1

    @rx.event
    def set_value(self, value: str):
        """Take the value.

        Args:
            value: The value.
        """
        self.value = value

    @rx.event
    def set_month(self, month: int):
        """Take the page.

        Args:
            month: The page.
        """
        self.month = month


def test_each_value_bound_to_state_with_a_handler_is_kept_on_its_own(
    ui_plugin: UIPlugin,
):
    """Two values bound to state, each given a handler, are listed as pairs; one alone keeps its two props; one without a handler is not kept."""
    both = Paged.create(
        value=PagedState.value,
        month=PagedState.month,
        on_change=PagedState.set_value,
        on_month_change=PagedState.set_month,
    )
    name = PagedState.get_full_name()

    def handler(event: str, arg: str) -> str:
        return (
            f'((_ev_0) => (addEvents([(ReflexEvent("{name}.{event}", '
            f'({{ ["{arg}"] : _ev_0 }}), ({{  }})))], [_ev_0], ({{  }}))))'
        )

    assert both.render()["props"] == [
        f"month:{PagedState.month!s}",
        f"onChange:{handler('set_value', 'value')}",
        f"onMonthChange:{handler('set_month', 'month')}",
        "rxAs:Paged",
        'rxBound:[["value", "onChange"], ["month", "onMonthChange"]]',
        f"value:{PagedState.value!s}",
    ]
    one = Paged.create(
        value=PagedState.value,
        month=PagedState.month,
        on_month_change=PagedState.set_month,
    )
    assert one.render()["props"] == [
        f"month:{PagedState.month!s}",
        f"onMonthChange:{handler('set_month', 'month')}",
        "rxAs:Paged",
        'rxChange:"onMonthChange"',
        'rxValue:"month"',
        f"value:{PagedState.value!s}",
    ]


class LookFormState(rx.State):
    """What an input is bound to under another look."""

    name: str = ""

    @rx.event
    def set_name(self, value: str):
        """Take the text.

        Args:
            value: The text of the input.
        """
        self.name = value


def test_under_no_look_an_input_bound_to_state_has_no_class(
    monkeypatch: pytest.MonkeyPatch,
):
    """The wrapper that keeps what is typed takes the class of its control, which has none under no look."""
    monkeypatch.setattr(
        get_config(), "plugins", [UIPlugin(theme=rx.ui.Theme(look="none"))]
    )
    wrapper = rx.ui.input(
        value=LookFormState.name, on_change=LookFormState.set_name
    ).children[0]
    assert [prop.split(":")[0] for prop in wrapper.render()["props"]] == [
        '"data-rx-text-field-input"',
        '"data-slot"',
        "debounceTimeout",
        "element",
        "onChange",
        "spellCheck",
        "value",
    ]


class SlotState(rx.State):
    """What a list of styled elements is rendered from."""

    labels: rx.Field[list[str]] = rx.field(["a", "b"])


def _styled(component: Component) -> list[Any]:
    """Get the merged styles of each rx.ui element inside a component.

    Args:
        component: The component.

    Returns:
        The styles of each element with a slot, by the slot, in the order of the tree.
    """
    found = []
    stack: list[Any] = [component]
    while stack:
        current = stack.pop(0)
        slot = getattr(current, "_slot_key", None)
        if slot is not None:
            found.append((slot, current._element_styles()))
        stack[:0] = [*current.children, *current._get_components_in_props()]
        if isinstance(current, Bare):
            stack[:0] = list(current._contents_components())
    return found


def test_slots_style_an_element_over_its_look_and_the_app_under_its_own_style(
    monkeypatch: pytest.MonkeyPatch,
):
    """The app's theme, then each element around, the nearest last, then the element's own style."""
    app: Any = {"color": "red", "padding": "1px", "margin": "1px", "gap": "1px"}
    outer: Any = {"padding": "2px", "margin": "2px", "gap": "2px"}
    inner: Any = {"margin": "3px", "gap": "3px"}
    own: Any = {"gap": "4px"}
    # Each style given to the element itself, in the same order.
    expected = _styled(
        rx.ui.theme(rx.ui.box(rx.ui.button("Save", style=[app, outer, inner, own])))
    )
    monkeypatch.setattr(
        get_config(), "plugins", [UIPlugin(theme=rx.ui.Theme(slots={"button": app}))]
    )
    page = rx.ui.theme(
        rx.ui.box(rx.ui.button("Save", style=own), slots={"button": inner}),
        slots={"button": outer, "badge": {"color": "blue"}},
    )
    assert _styled(page) == expected


def test_slots_reach_an_element_under_a_condition_in_a_list_and_in_a_var():
    """What is rendered under rx.cond, once per item of rx.foreach, or in the contents of a Var is styled as a child is."""
    style: Any = {"color": {"default": "blue", "[data-disabled]": "gray"}}
    page = rx.ui.box(
        rx.cond(SlotState.labels, rx.ui.badge("some"), rx.ui.badge("none")),
        rx.foreach(SlotState.labels, lambda label: rx.ui.badge(label)),
        slots={"badge": style},
    )
    styled = [merged for slot, merged in _styled(page) if slot == "badge"]
    assert styled == [_styled(rx.ui.badge("b", style=style))[0][1]] * 3


def test_slots_style_the_parts_of_a_component_by_the_slot_of_each():
    """A part's slot is its component's, then its name: the thumb of a slider is `slider-thumb`."""
    page = rx.ui.box(
        rx.ui.slider(default_value=[3]),
        slots={"slider-thumb": {"opacity": "0.3"}, "slider": {"opacity": "0.5"}},
    )
    opacities = {
        slot: merged.style.style.get("opacity")
        for slot, merged in _styled(page)
        if slot.startswith("slider")
    }
    assert opacities == {
        "slider": "0.5",
        "slider-control": None,
        "slider-track": None,
        "slider-range": None,
        "slider-thumbs": None,
        "slider-thumb": "0.3",
    }


def test_a_part_of_ui_sdk_has_the_slot_ui_sdk_renders():
    """The slot of a part UI SDK renders is its `data-slot`; another element's is the name an app creates it by."""
    assert [
        getattr(component, "_slot_key", None)
        for component in (
            rx.ui.tabs.trigger("One", value="one"),
            rx.ui.select.item("One", value="one"),
            rx.ui.popover.content(),
            rx.ui.button(),
            rx.ui.data_list.item(),
        )
    ] == ["tabs-tab", "select-item", "popover-content", "button", "data-list-item"]


@pytest.mark.parametrize(
    ("slots", "message"),
    [
        (
            [{"color": "red"}],
            (
                "rx.ui.box: slots must be a dict from the slot of an element "
                "to its style, not list."
            ),
        ),
        (
            {"btn": {"color": "red"}},
            'rx.ui.box: no element has the slot "btn". Did you mean "button"?',
        ),
        (
            {"button": "red"},
            (
                'rx.ui.box: the style of the slot "button" must be a dict of '
                "styles, not str."
            ),
        ),
        (
            {"button": {"colr": "red"}},
            (
                'rx.ui.box: the slot "button": unknown CSS property "colr". '
                'Did you mean "color"?'
            ),
        ),
    ],
)
def test_slots_are_checked_where_they_are_given(slots: Any, message: str):
    with pytest.raises(StyleError) as error:
        rx.ui.box(slots=slots)
    assert str(error.value) == message


def test_a_namespace_of_ui_sdk_names_the_css_variables_of_its_parts():
    """A variable UI SDK sets, such as the width of a popover's anchor, is a value of a style."""
    assert (
        rx.ui.popover.vars.anchor_width,
        rx.ui.select.vars.available_height,
        rx.ui.tabs.vars.active_tab_width,
        rx.ui.dropdown_menu.vars.transform_origin,
    ) == (
        "var(--anchor-width)",
        "var(--available-height)",
        "var(--active-tab-width)",
        "var(--transform-origin)",
    )
    content = rx.ui.popover.content(min_width=rx.ui.popover.vars.anchor_width)
    assert _styled(content)[0][1].style.style["minWidth"] == "var(--anchor-width)"


def test_under_another_look_a_component_keeps_its_structure_under_the_looks_table():
    """A progress bar keeps an indicator as wide as its value under every look; UI SDK's look draws the track and the indicator over it."""
    structure: Any = progress.STRUCTURE
    look: Any = ui_sdk.PROGRESS
    assert look_table(Progress, "none") == {
        "base": structure["base"],
        "parts": structure["parts"],
    }
    assert look_table(Progress, "ui-sdk") == {
        "base": {**structure["base"], **look["base"]},
        "parts": {
            "indicator": {
                "base": {
                    **structure["parts"]["indicator"]["base"],
                    "background_color": "var(--ui-primary)",
                }
            }
        },
    }


def test_a_prop_of_other_components_is_no_css_property(ui_plugin: UIPlugin):
    """A prop another component takes is named as one, with no CSS suggested."""
    with pytest.raises(StyleError) as error:
        rx.ui.text.kbd("K", truncate=True)
    assert str(error.value) == (
        'rx.ui.text.kbd: no prop "truncate", and no CSS property of that name. '
        "rx.ui.blockquote, rx.ui.code, rx.ui.heading and 10 others take it."
    )
    # A misspelt property is still suggested the closest one.
    with pytest.raises(StyleError) as error:
        rx.ui.text.kbd("K", paddng="2px")
    assert str(error.value) == (
        'rx.ui.text.kbd: unknown CSS property "paddng". Did you mean "padding"?'
    )


@pytest.mark.parametrize("look", ["ui-sdk", "none"])
def test_text_flow_applies_under_every_look(
    monkeypatch: pytest.MonkeyPatch,
    declared_styles: Callable[[Any], list[dict[str, Any]]],
    look: Literal["ui-sdk", "none"],
):
    """Truncating and wrapping are what the text does, not a look: every look keeps them."""
    monkeypatch.setattr(
        get_config(), "plugins", [UIPlugin(theme=rx.ui.Theme(look=look))]
    )
    truncated = {
        "overflowX": "hidden",
        "overflowY": "hidden",
        "textOverflow": "ellipsis",
        "whiteSpace": "nowrap",
    }
    for create in (rx.ui.code, rx.ui.link, rx.ui.blockquote):
        [plain] = declared_styles(create("a"))
        assert declared_styles(create("a", truncate=True, wrap="pretty")) == [
            {**plain, **truncated, "textWrap": "pretty"}
        ]
