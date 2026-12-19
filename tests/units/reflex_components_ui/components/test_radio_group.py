"""Tests for reflex_components_ui.components.radio_group."""

import re
from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin

import reflex as rx
from tests.units.compiler.test_memoize_plugin import _foreach_memo_parts
from tests.units.reflex_components_ui.render import tree


class RadioState(rx.State):
    """What a radio group is bound to."""

    picked: str = "a"
    sizes: list[str] = ["s", "m"]

    @rx.event
    def pick(self, picked: str):
        """Follow the group.

        Args:
            picked: The value of the checked item.
        """
        self.picked = picked


def test_radio_group_from_parts(
    ui_plugin: UIPlugin,
    declared_styles: Callable[[Any], list[dict[str, Any]]],
):
    """The items of a group are native radio buttons with its name, its look and its state; one with children is in a label."""
    component = rx.ui.radio.root(
        rx.ui.radio.item("One", value="1", id="one", margin="1px"),
        rx.ui.radio.item(value="2", disabled=True),
        rx.el.div(rx.ui.radio.item(value="3")),
        default_value="2",
        name="pick",
        size="3",
        variant="soft",
        high_contrast=True,
        color_scheme="ruby",
        id="group",
    )
    assert component.render() == {
        "name": '"div"',
        "props": [
            'className:sx_a088d40a93_c + " " + reflexUIClasses_e201574881',
            'id:"group"',
            "ref:ref_group",
            'role:"radiogroup"',
        ],
        "children": [
            {
                "name": '"label"',
                "props": ["className:sx_ab61f35f5f_c"],
                "children": [
                    {
                        "name": '"input"',
                        "props": [
                            "className:sx_1929c3a89b_c",
                            'id:"one"',
                            'name:"pick"',
                            "ref:ref_one",
                            'type:"radio"',
                            'value:"1"',
                        ],
                        "children": [],
                    },
                    {
                        "name": '"span"',
                        "props": ["className:sx_1107ef58c5_c"],
                        "children": [{"contents": '"One"'}],
                    },
                ],
            },
            {
                "name": '"input"',
                "props": [
                    "className:sx_1929c3a89b_c",
                    "defaultChecked:true",
                    "disabled:true",
                    'name:"pick"',
                    'type:"radio"',
                    'value:"2"',
                ],
                "children": [],
            },
            {
                "name": '"div"',
                "props": [],
                "children": [
                    {
                        "name": '"input"',
                        "props": [
                            "className:sx_1929c3a89b_c",
                            'name:"pick"',
                            'type:"radio"',
                            'value:"3"',
                        ],
                        "children": [],
                    }
                ],
            },
        ],
    }
    assert declared_styles(component) == [
        {
            "boxSizing": "border-box",
            "display": "flex",
            "flexDirection": "column",
            "rowGap": "var(--space-1)",
            "columnGap": "var(--space-1)",
        },
        {
            "marginTop": "1px",
            "marginRight": "1px",
            "marginBottom": "1px",
            "marginLeft": "1px",
            "lineHeight": "var(--line-height, var(--default-line-height))",
            "letterSpacing": "var(--letter-spacing, inherit)",
            "fontSize": "var(--font-size-3)",
            "--line-height": "var(--line-height-3)",
            "--letter-spacing": "var(--letter-spacing-3)",
            "WebkitTapHighlightColor": {"@media (pointer: coarse)": "transparent"},
            "outlineWidth": {"@media (pointer: coarse)": {":active": "0.75em"}},
            "outlineStyle": {"@media (pointer: coarse)": {":active": "solid"}},
            "outlineColor": {"@media (pointer: coarse)": {":active": "var(--gray-a4)"}},
            "outlineOffset": {"@media (pointer: coarse)": {":active": "-0.6em"}},
        },
        {
            "appearance": "none",
            "marginTop": "0",
            "marginRight": "0",
            "marginBottom": "0",
            "marginLeft": "0",
            "paddingTop": "0",
            "paddingRight": "0",
            "paddingBottom": "0",
            "paddingLeft": "0",
            "borderTopWidth": "0",
            "borderRightWidth": "0",
            "borderBottomWidth": "0",
            "borderLeftWidth": "0",
            "borderTopStyle": "none",
            "borderRightStyle": "none",
            "borderBottomStyle": "none",
            "borderLeftStyle": "none",
            "backgroundColor": {
                "default": "transparent",
                "::before": {
                    "default": "var(--accent-a4)",
                    ":disabled": "var(--gray-a3)",
                },
                "::after": {
                    "default": "var(--accent-12)",
                    ":disabled": "var(--gray-a8)",
                },
            },
            "backgroundImage": "none",
            "boxSizing": "border-box",
            "color": "inherit",
            "fontSize": "inherit",
            "lineHeight": "inherit",
            "letterSpacing": "inherit",
            "fontWeight": "normal",
            "fontStyle": "normal",
            "textIndent": "initial",
            "outlineStyle": {
                "default": "none",
                "::before": {":focus-visible": "solid"},
            },
            "outlineWidth": {
                "default": "medium",
                "::before": {":focus-visible": "2px"},
            },
            "outlineColor": {
                "default": "currentcolor",
                "::before": {":focus-visible": "var(--accent-a8)"},
            },
            "outlineOffset": {"default": "0", "::before": {":focus-visible": "2px"}},
            "WebkitTapHighlightColor": "transparent",
            "position": {"default": "relative", "::after": "absolute"},
            "display": {"default": "inline-flex", "::before": "block"},
            "alignItems": "center",
            "justifyContent": "center",
            "verticalAlign": "top",
            "flexShrink": 0,
            "cursor": {
                "default": "var(--cursor-radio)",
                ":disabled": "var(--cursor-disabled)",
            },
            "height": {
                "default": "var(--line-height, var(--radio-size))",
                "::before": "var(--radio-size)",
                "::after": "var(--radio-size)",
            },
            "content": {"::before": "''", "::after": {":checked": "''"}},
            "width": {"::before": "var(--radio-size)", "::after": "var(--radio-size)"},
            "borderTopLeftRadius": {"::before": "100%", "::after": "100%"},
            "borderTopRightRadius": {"::before": "100%", "::after": "100%"},
            "borderBottomRightRadius": {"::before": "100%", "::after": "100%"},
            "borderBottomLeftRadius": {"::before": "100%", "::after": "100%"},
            "pointerEvents": {"::after": "none"},
            "transform": {"::after": "scale(0.4)"},
            "--radio-size": "calc(var(--space-4) * 1.25)",
        },
        {"minWidth": 0},
        {
            "appearance": "none",
            "marginTop": "0",
            "marginRight": "0",
            "marginBottom": "0",
            "marginLeft": "0",
            "paddingTop": "0",
            "paddingRight": "0",
            "paddingBottom": "0",
            "paddingLeft": "0",
            "borderTopWidth": "0",
            "borderRightWidth": "0",
            "borderBottomWidth": "0",
            "borderLeftWidth": "0",
            "borderTopStyle": "none",
            "borderRightStyle": "none",
            "borderBottomStyle": "none",
            "borderLeftStyle": "none",
            "backgroundColor": {
                "default": "transparent",
                "::before": {
                    "default": "var(--accent-a4)",
                    ":disabled": "var(--gray-a3)",
                },
                "::after": {
                    "default": "var(--accent-12)",
                    ":disabled": "var(--gray-a8)",
                },
            },
            "backgroundImage": "none",
            "boxSizing": "border-box",
            "color": "inherit",
            "fontSize": "inherit",
            "lineHeight": "inherit",
            "letterSpacing": "inherit",
            "fontWeight": "normal",
            "fontStyle": "normal",
            "textIndent": "initial",
            "outlineStyle": {
                "default": "none",
                "::before": {":focus-visible": "solid"},
            },
            "outlineWidth": {
                "default": "medium",
                "::before": {":focus-visible": "2px"},
            },
            "outlineColor": {
                "default": "currentcolor",
                "::before": {":focus-visible": "var(--accent-a8)"},
            },
            "outlineOffset": {"default": "0", "::before": {":focus-visible": "2px"}},
            "WebkitTapHighlightColor": "transparent",
            "position": {"default": "relative", "::after": "absolute"},
            "display": {"default": "inline-flex", "::before": "block"},
            "alignItems": "center",
            "justifyContent": "center",
            "verticalAlign": "top",
            "flexShrink": 0,
            "cursor": {
                "default": "var(--cursor-radio)",
                ":disabled": "var(--cursor-disabled)",
            },
            "height": {
                "default": "var(--line-height, var(--radio-size))",
                "::before": "var(--radio-size)",
                "::after": "var(--radio-size)",
            },
            "content": {"::before": "''", "::after": {":checked": "''"}},
            "width": {"::before": "var(--radio-size)", "::after": "var(--radio-size)"},
            "borderTopLeftRadius": {"::before": "100%", "::after": "100%"},
            "borderTopRightRadius": {"::before": "100%", "::after": "100%"},
            "borderBottomRightRadius": {"::before": "100%", "::after": "100%"},
            "borderBottomLeftRadius": {"::before": "100%", "::after": "100%"},
            "pointerEvents": {"::after": "none"},
            "transform": {"::after": "scale(0.4)"},
            "--radio-size": "calc(var(--space-4) * 1.25)",
        },
        {
            "appearance": "none",
            "marginTop": "0",
            "marginRight": "0",
            "marginBottom": "0",
            "marginLeft": "0",
            "paddingTop": "0",
            "paddingRight": "0",
            "paddingBottom": "0",
            "paddingLeft": "0",
            "borderTopWidth": "0",
            "borderRightWidth": "0",
            "borderBottomWidth": "0",
            "borderLeftWidth": "0",
            "borderTopStyle": "none",
            "borderRightStyle": "none",
            "borderBottomStyle": "none",
            "borderLeftStyle": "none",
            "backgroundColor": {
                "default": "transparent",
                "::before": {
                    "default": "var(--accent-a4)",
                    ":disabled": "var(--gray-a3)",
                },
                "::after": {
                    "default": "var(--accent-12)",
                    ":disabled": "var(--gray-a8)",
                },
            },
            "backgroundImage": "none",
            "boxSizing": "border-box",
            "color": "inherit",
            "fontSize": "inherit",
            "lineHeight": "inherit",
            "letterSpacing": "inherit",
            "fontWeight": "normal",
            "fontStyle": "normal",
            "textIndent": "initial",
            "outlineStyle": {
                "default": "none",
                "::before": {":focus-visible": "solid"},
            },
            "outlineWidth": {
                "default": "medium",
                "::before": {":focus-visible": "2px"},
            },
            "outlineColor": {
                "default": "currentcolor",
                "::before": {":focus-visible": "var(--accent-a8)"},
            },
            "outlineOffset": {"default": "0", "::before": {":focus-visible": "2px"}},
            "WebkitTapHighlightColor": "transparent",
            "position": {"default": "relative", "::after": "absolute"},
            "display": {"default": "inline-flex", "::before": "block"},
            "alignItems": "center",
            "justifyContent": "center",
            "verticalAlign": "top",
            "flexShrink": 0,
            "cursor": {
                "default": "var(--cursor-radio)",
                ":disabled": "var(--cursor-disabled)",
            },
            "height": {
                "default": "var(--line-height, var(--radio-size))",
                "::before": "var(--radio-size)",
                "::after": "var(--radio-size)",
            },
            "content": {"::before": "''", "::after": {":checked": "''"}},
            "width": {"::before": "var(--radio-size)", "::after": "var(--radio-size)"},
            "borderTopLeftRadius": {"::before": "100%", "::after": "100%"},
            "borderTopRightRadius": {"::before": "100%", "::after": "100%"},
            "borderBottomRightRadius": {"::before": "100%", "::after": "100%"},
            "borderBottomLeftRadius": {"::before": "100%", "::after": "100%"},
            "pointerEvents": {"::after": "none"},
            "transform": {"::after": "scale(0.4)"},
            "--radio-size": "calc(var(--space-4) * 1.25)",
        },
    ]


def test_radio_group_classic(
    ui_plugin: UIPlugin,
    declared_styles: Callable[[Any], list[dict[str, Any]]],
):
    """The classic variant, which a group has unless it is given another."""
    component = rx.ui.radio.root(rx.ui.radio.item(value="1"), name="pick")
    assert declared_styles(component) == [
        {
            "boxSizing": "border-box",
            "display": "flex",
            "flexDirection": "column",
            "rowGap": "var(--space-1)",
            "columnGap": "var(--space-1)",
        },
        {
            "appearance": "none",
            "marginTop": "0",
            "marginRight": "0",
            "marginBottom": "0",
            "marginLeft": "0",
            "paddingTop": "0",
            "paddingRight": "0",
            "paddingBottom": "0",
            "paddingLeft": "0",
            "borderTopWidth": "0",
            "borderRightWidth": "0",
            "borderBottomWidth": "0",
            "borderLeftWidth": "0",
            "borderTopStyle": "none",
            "borderRightStyle": "none",
            "borderBottomStyle": "none",
            "borderLeftStyle": "none",
            "backgroundColor": {
                "default": "transparent",
                "::before": {
                    "default": "var(--color-surface)",
                    ":checked:not(:disabled)": "var(--accent-indicator)",
                    ":disabled": "var(--gray-a3)",
                },
                "::after": {
                    "default": "var(--accent-contrast)",
                    ":disabled": "var(--gray-a8)",
                },
            },
            "backgroundImage": {
                "default": "none",
                "::before": {
                    "default": "none",
                    ":checked:not(:disabled)": "linear-gradient(to bottom, var(--white-a3), transparent, var(--black-a3))",
                },
            },
            "boxSizing": "border-box",
            "color": "inherit",
            "fontSize": "inherit",
            "lineHeight": "inherit",
            "letterSpacing": "inherit",
            "fontWeight": "normal",
            "fontStyle": "normal",
            "textIndent": "initial",
            "outlineStyle": {
                "default": "none",
                "::before": {":focus-visible": "solid"},
            },
            "outlineWidth": {
                "default": "medium",
                "::before": {":focus-visible": "2px"},
            },
            "outlineColor": {
                "default": "currentcolor",
                "::before": {":focus-visible": "var(--focus-8)"},
            },
            "outlineOffset": {"default": "0", "::before": {":focus-visible": "2px"}},
            "WebkitTapHighlightColor": "transparent",
            "position": {"default": "relative", "::after": "absolute"},
            "display": {"default": "inline-flex", "::before": "block"},
            "alignItems": "center",
            "justifyContent": "center",
            "verticalAlign": "top",
            "flexShrink": 0,
            "cursor": {
                "default": "var(--cursor-radio)",
                ":disabled": "var(--cursor-disabled)",
            },
            "height": {
                "default": "var(--line-height, var(--radio-size))",
                "::before": "var(--radio-size)",
                "::after": "var(--radio-size)",
            },
            "content": {"::before": "''", "::after": {":checked": "''"}},
            "width": {"::before": "var(--radio-size)", "::after": "var(--radio-size)"},
            "borderTopLeftRadius": {"::before": "100%", "::after": "100%"},
            "borderTopRightRadius": {"::before": "100%", "::after": "100%"},
            "borderBottomRightRadius": {"::before": "100%", "::after": "100%"},
            "borderBottomLeftRadius": {"::before": "100%", "::after": "100%"},
            "pointerEvents": {"::after": "none"},
            "transform": {"::after": "scale(0.4)"},
            "--radio-size": "var(--space-4)",
            "boxShadow": {
                "::before": {
                    "default": "inset 0 0 0 1px var(--gray-7), var(--shadow-1)",
                    ":checked:not(:disabled)": "inset 0 0.5px 0.5px var(--white-a4), inset 0 -0.5px 0.5px var(--black-a4)",
                    ":disabled": "var(--shadow-1)",
                }
            },
        },
    ]


def test_radio_group_required_and_disabled(
    ui_plugin: UIPlugin,
):
    """A group that is required or disabled says so on each of its items, and to the accessibility tree."""
    component = rx.ui.radio_group.root(
        rx.ui.radio_group.item(value="1"),
        rx.ui.radio_group.item(value="2", required=False, disabled=False),
        name="pick",
        required=True,
        disabled=True,
    )
    assert component.render() == {
        "name": '"div"',
        "props": [
            '"aria-disabled":true',
            '"aria-required":true',
            "className:sx_a088d40a93_c",
            'role:"radiogroup"',
        ],
        "children": [
            {
                "name": '"input"',
                "props": [
                    "className:sx_8f60d95144_c",
                    "disabled:true",
                    'name:"pick"',
                    "required:true",
                    'type:"radio"',
                    'value:"1"',
                ],
                "children": [],
            },
            {
                "name": '"input"',
                "props": [
                    "className:sx_8f60d95144_c",
                    "disabled:true",
                    'name:"pick"',
                    "required:true",
                    'type:"radio"',
                    'value:"2"',
                ],
                "children": [],
            },
        ],
    }


def test_radio_group_not_a_list(ui_plugin: UIPlugin):
    """The items of a group are a list."""
    with pytest.raises(TypeError) as error:
        rx.ui.radio("a")
    assert (
        str(error.value)
        == "The radio group component takes in a list, got <class 'str'> instead"
    )


def test_radio_group_unknown_variant(ui_plugin: UIPlugin):
    """A variant a group does not have is an error that lists the ones it has."""
    with pytest.raises(TypeError) as error:
        rx.ui.radio.root(variant="solid")  # pyright: ignore[reportArgumentType]
    assert (
        str(error.value)
        == "Invalid var passed for prop RadioGroupRoot.variant, expected type typing.Literal['classic', 'surface', 'soft'], got value 'solid' of type <class 'str'>."
    )


def test_radio_group_bound_to_state(ui_plugin: UIPlugin):
    """A bound group checks the item of its value, and a change hands over the value."""
    component = rx.ui.radio.root(
        rx.ui.radio.item(value="a"),
        rx.ui.radio.item(value="b"),
        value=RadioState.picked,
        on_change=RadioState.pick,
        name="pick",
    )
    state = (
        "tests___units___reflex_components_ui___components___test_radio_group"
        "____radio_state"
    )
    picked = f"reflex___state____state__{state}.picked_rx_state_"
    assert component.render() == {
        "name": '"div"',
        "props": [
            "className:sx_a088d40a93_c",
            (
                'onChange:((_e) => (addEvents([(ReflexEvent("reflex___state____state.'
                f'{state}.pick", ({{ ["picked"] : _e?.["target"]?.["value"] }}), '
                "({  })))], [_e], ({  }))))"
            ),
            'role:"radiogroup"',
        ],
        "children": [
            {
                "name": '"input"',
                "props": [
                    f'checked:({picked} === "{value}")',
                    "className:sx_8f60d95144_c",
                    'name:"pick"',
                    "readOnly:true",
                    'type:"radio"',
                    f'value:"{value}"',
                ],
                "children": [],
            }
            for value in ("a", "b")
        ],
    }
    # The compiler finds the state an item reads through its group.
    item = component.children[0]
    assert [str(var) for var in item._get_vars()] == [  # pyright: ignore[reportAttributeAccessIssue]
        '"a"',
        '"pick"',
        f'({picked} === "a")',
    ]


def test_radio_group_without_a_name(ui_plugin: UIPlugin):
    """A group without a name owns a scope, whose id its radio buttons take as their name; a given name is kept."""
    unnamed = rx.ui.radio.root(rx.ui.radio.item(value="1"), rx.ui.radio.item(value="2"))
    named = rx.ui.radio.root(rx.ui.radio.item(value="1"), name="pick")
    assert tree(unnamed.render()) == (
        "ReflexUIScoped",
        [
            "className:sx_a088d40a93_c",
            'role:"radiogroup"',
            'rxAs:"div"',
            "rxScope:true",
        ],
        [
            (
                "ReflexUIScoped",
                [
                    "className:sx_8f60d95144_c",
                    'rxAs:"input"',
                    'rxIds:({ ["name"] : "" })',
                    'type:"radio"',
                    f'value:"{value}"',
                ],
                [],
            )
            for value in "12"
        ],
    )
    assert tree(named.render()) == (
        '"div"',
        ["className:sx_a088d40a93_c", 'role:"radiogroup"'],
        [
            (
                '"input"',
                [
                    "className:sx_8f60d95144_c",
                    'name:"pick"',
                    'type:"radio"',
                    'value:"1"',
                ],
                [],
            )
        ],
    )
    assert {
        module: names
        for module, names in unnamed._get_all_imports().items()
        if "scoped" in module
    } == {"$/reflex-ui/scoped-id.js": [ImportVar(tag="ReflexUIScoped")]}
    assert "$/reflex-ui/scoped-id.js" not in named._get_all_imports()


def _normalized(code: str) -> str:
    """Name the generated identifiers of compiled code by what they are.

    Args:
        code: The code.

    Returns:
        The code, with the hash of each index and wrapper replaced.
    """
    code = re.sub(r"index_?[0-9a-fA-F]{32}", "INDEX", code)
    return re.sub(r"(\w+?_\w+?)_[0-9a-f]{32}", r"\1", code)


def test_radio_group_without_a_name_in_a_list_is_named_for_each_row(
    ui_plugin: UIPlugin,
):
    """Each row puts its group under a scope of its own, which names an item rendered apart, by its own hooks, too."""
    wrappers, foreach = _foreach_memo_parts(
        lambda: rx.foreach(
            ["one", "two"],
            lambda row: rx.ui.radio.root(
                rx.ui.radio.item(value="up", on_mount=rx.console_log(row)),
                rx.ui.radio.item(value="down"),
            ),
        )
    )
    assert _normalized(wrappers.partition("\nimport ")[0]) == (
        "Radiogroupitem_input = /*#__PURE__*/ (() => {\n"
        "const Radiogroupitem_input = memo(({children, rowRxState:row_rx_state_, ...rest}) => {\n"
        "    \n"
        "                useEffect(() => {\n"
        '                    ((...args) => (addEvents([(ReflexEvent("_call_function", ({ ["function"] : (() => (console?.["log"](row_rx_state_))), ["callback"] : null }), ({  })))], args, ({  }))))()\n'
        "                    return () => {\n"
        "                        \n"
        "                    }\n"
        "                }, []);\n"
        "    return(\n"
        '        jsx(ReflexUIScoped,{...mergeSlotProps(rest, ({ className:sx_8f60d95144_c, rxAs:"input", rxIds:({ ["name"] : "" }), type:"radio", value:"up" }))},)\n'
        "    )\n"
        "});\n"
        'Radiogroupitem_input.displayName = "RadioGroupItem";\n'
        "return Radiogroupitem_input;\n"
        "})();\n"
    )
    assert _normalized(foreach) == (
        "Foreach_comp = /*#__PURE__*/ (() => {\n"
        "const Foreach_comp = memo(({children}) => {\n"
        "    \n"
        "    return(\n"
        '        Array.prototype.map.call(["one", "two"] ?? [],((row_rx_state_,INDEX)=>(jsx(ReflexUIScoped,{className:sx_a088d40a93_c,key:INDEX,role:"radiogroup",rxAs:"div",rxScope:true},jsx(Radiogroupitem_input,{rowRxState:row_rx_state_},),jsx(ReflexUIScoped,{className:sx_8f60d95144_c,rxAs:"input",rxIds:({ ["name"] : "" }),type:"radio",value:"down"},)))))\n'
        "    )\n"
        "});\n"
        'Foreach_comp.displayName = "Foreach";\n'
        "return Foreach_comp;\n"
        "})();\n"
    )


def test_radio_group_without_a_name_names_items_of_a_loop_inside_it(
    ui_plugin: UIPlugin,
):
    """The items of a loop inside the group run their hooks in the loop, and read the name of the group's scope."""
    wrappers, foreach = _foreach_memo_parts(
        lambda: rx.ui.radio.root(
            rx.foreach(
                ["x", "y"],
                lambda option: rx.ui.radio.item(
                    value=option, on_mount=rx.console_log(option)
                ),
            )
        )
    )
    assert _normalized(wrappers.partition("\nimport ")[0]) == (
        "Radiogroupitem_input = /*#__PURE__*/ (() => {\n"
        "const Radiogroupitem_input = memo(({children, optionRxState:option_rx_state_, INDEX:INDEX, ...rest}) => {\n"
        "    \n"
        "                useEffect(() => {\n"
        '                    ((...args) => (addEvents([(ReflexEvent("_call_function", ({ ["function"] : (() => (console?.["log"](option_rx_state_))), ["callback"] : null }), ({  })))], args, ({  }))))()\n'
        "                    return () => {\n"
        "                        \n"
        "                    }\n"
        "                }, []);\n"
        "    return(\n"
        '        jsx(ReflexUIScoped,{...mergeSlotProps(rest, ({ className:sx_8f60d95144_c, key:INDEX, rxAs:"input", rxIds:({ ["name"] : "" }), type:"radio", value:option_rx_state_ }))},)\n'
        "    )\n"
        "});\n"
        'Radiogroupitem_input.displayName = "RadioGroupItem";\n'
        "return Radiogroupitem_input;\n"
        "})();\n"
    )
    assert _normalized(foreach) == (
        "Foreach_comp = /*#__PURE__*/ (() => {\n"
        "const Foreach_comp = memo(({children}) => {\n"
        "    \n"
        "    return(\n"
        '        Array.prototype.map.call(["x", "y"] ?? [],((option_rx_state_,INDEX)=>(jsx(Radiogroupitem_input,{INDEX:INDEX,key:INDEX,optionRxState:option_rx_state_},))))\n'
        "    )\n"
        "});\n"
        'Foreach_comp.displayName = "Foreach";\n'
        "return Foreach_comp;\n"
        "})();\n"
    )


def test_radio_group_inside_another(ui_plugin: UIPlugin):
    """The items below another group are the ones of that group."""
    inner = rx.ui.radio.root(rx.ui.radio.item(value="1"), name="inner", size="1")
    rx.ui.radio.root(rx.ui.radio.item(value="2"), inner, name="outer", size="3")
    item = inner.children[0]
    assert item._group == {"name": inner.name}  # pyright: ignore[reportAttributeAccessIssue]
    assert item._element_styles().style.style["--radio-size"] == (  # pyright: ignore[reportAttributeAccessIssue]
        "calc(var(--space-4) * 0.875)"
    )


def test_radio_group_from_items(ui_plugin: UIPlugin):
    """A list of items is a row of labels, each around a radio button of the group."""
    component = rx.ui.radio(
        ["a", "b"], default_value="a", name="pick", direction="column", spacing="4"
    )
    rendered = component.render()
    items = rendered["children"][0]["children"][0]
    items["iterable"] = str(items["iterable"])
    value = (
        '(((typeof(value_rx_state_))?.valueOf?.() === "string"?.valueOf?.()) ? '
        "value_rx_state_ : (JSON.stringify(value_rx_state_)))"
    )
    # Named after the bytecode of the function that renders an item, which
    # differs from one Python version to the next.
    index = items["index_var_name"]
    assert re.fullmatch(r"index_[0-9a-f]{32}", index)
    assert rendered == {
        "name": '"div"',
        "props": ["className:sx_a088d40a93_c", 'role:"radiogroup"'],
        "children": [
            {
                "name": '"div"',
                "props": ["className:sx_29f00bc870_c"],
                "children": [
                    {
                        "name": "",
                        "props": [],
                        "children": [
                            {
                                "name": '"label"',
                                "props": ["className:sx_d1083f6dbf_c", f"key:{index}"],
                                "children": [
                                    {
                                        "name": '"div"',
                                        "props": ["className:sx_1362d43b5f_c"],
                                        "children": [
                                            {
                                                "name": '"input"',
                                                "props": [
                                                    "className:sx_8f60d95144_c",
                                                    f'defaultChecked:("a" === {value})',
                                                    "disabled:false",
                                                    'name:"pick"',
                                                    'type:"radio"',
                                                    f"value:{value}",
                                                ],
                                                "children": [],
                                            },
                                            {"contents": value},
                                        ],
                                    }
                                ],
                            }
                        ],
                        "iterable": '["a", "b"]',
                        "arg_var_name": "value_rx_state_",
                        "index_var_name": index,
                        "iterable_state": '["a", "b"]',
                        "arg_name": "value_rx_state_",
                        "arg_index": index,
                    }
                ],
            }
        ],
    }


def test_radio_group_root_lays_its_items_out_and_takes_a_name(
    ui_plugin: UIPlugin,
    declared_styles: Callable[[Any], list[dict[str, Any]]],
):
    """The root lays its items out by ``direction`` and ``spacing``, and is named by ``aria_label``.

    An item given children is a label around its radio button and its text,
    which a press on the text checks.
    """
    component = rx.ui.radio_group.root(
        rx.ui.radio_group.item("Express", value="express"),
        direction="row",
        spacing="4",
        aria_label="Shipping speed",
        aria_labelledby="speed-label",
        name="speed",
    )
    assert tree(component.render()) == (
        '"div"',
        [
            '"aria-label":"Shipping speed"',
            '"aria-labelledby":"speed-label"',
            "className:sx_c6539b7fd3_c",
            'role:"radiogroup"',
        ],
        [
            (
                '"label"',
                ["className:sx_d1083f6dbf_c"],
                [
                    (
                        '"input"',
                        [
                            "className:sx_8f60d95144_c",
                            'name:"speed"',
                            'type:"radio"',
                            'value:"express"',
                        ],
                        [],
                    ),
                    ('"span"', ["className:sx_1107ef58c5_c"], ['"Express"']),
                ],
            )
        ],
    )
    assert declared_styles(component)[0] == {
        "boxSizing": "border-box",
        "display": "flex",
        "flexDirection": "row",
        "rowGap": "var(--space-4)",
        "columnGap": "var(--space-4)",
    }
