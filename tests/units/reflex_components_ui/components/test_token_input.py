"""Tests for reflex_components_ui.components.token_input."""

from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.components.memo import create_passthrough_component_memo
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.components._icons import PATHS
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx
from reflex.compiler.utils import compile_experimental_component_memo

TOKEN_INPUT = "@ui-sdk/react@0.1.0-beta.17/token-input"

STATE = "reflex___state____state.tests___units___reflex_components_ui___components___test_token_input____token_input_state"

# The value of a token input, as an event hands it to Python: a submit's, and
# a change's, which comes with its details.
VALUE, CHANGED = (
    f'({name}).map(((piece) => typeof piece === "string" ? piece : {{ type: '
    "piece.type, value: piece.value, label: piece.label, id: piece.id, status: "
    "piece.status }))"
    for name in ("_value", "_ev_0")
)


class TokenInputState(rx.State):
    """What a token input is bound to."""

    value: list[Any] = []

    @rx.event
    def change(self, value: list[Any]):
        """Follow the token input.

        Args:
            value: The text and the tokens.
        """
        self.value = value


def test_token_input_parts(ui_plugin: UIPlugin):
    """The root renders no element and takes UI SDK's options; its token is how each token renders.

    The token moves from the children into ``renderToken``, a function of
    the token, which its helpers read.
    """
    component = rx.ui.token_input.root(
        rx.ui.token_input.editor(
            placeholder="Ask",
            size="3",
            variant="soft",
            color_scheme="green",
            radius="large",
            id="prompt",
            aria_label="Prompt",
        ),
        rx.ui.token_input.token(
            rx.ui.token_input.token_type(),
            ": ",
            rx.ui.token_input.token_label(),
            rx.ui.token_input.token_value(),
            rx.ui.token_input.token_remove("x"),
        ),
        value=["Hi"],
        submit_shortcut="mod+enter",
        token_deletion="select",
        copy="label",
        disabled=False,
        read_only=True,
        required=True,
        name="prompt",
        form="f",
        history_group_delay=200,
        on_value_change=TokenInputState.change,
    )
    assert component.render() == {
        "name": "UISDKTokenInput",
        "props": [
            'copy:"label"',
            "disabled:false",
            'form:"f"',
            'history:({ ["groupDelay"] : 200 })',
            'name:"prompt"',
            (
                "onValueChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("
                f'"{STATE}.change", ({{ ["value"] : {CHANGED} }}), ({{  }})))], '
                "[_ev_0, _ev_1], ({  }))))"
            ),
            "readOnly:true",
            (
                "renderToken:((tokenInputToken) => (jsx(Fragment, ({}), "
                "(jsx(UISDKTokenInputToken, ({className:sx_5b011b49f0_c}), "
                'tokenInputToken.type, ": ", tokenInputToken.label, '
                "tokenInputToken.value, (jsx(UISDKTokenInputTokenRemove, "
                '({className:sx_b10531ab65_c}), "x")))))))'
            ),
            "required:true",
            'submitShortcut:"mod+enter"',
            'tokenDeletion:"select"',
            'value:["Hi"]',
        ],
        "children": [
            {
                "name": "UISDKTokenInputEditor",
                "props": [
                    '"aria-label":"Prompt"',
                    (
                        'className:sx_122a387310_c + " " + reflexUIClasses_e970788578 '
                        '+ " " + reflexUIClasses_1df0c09a3a'
                    ),
                    'id:"prompt"',
                    'placeholder:"Ask"',
                    "ref:ref_prompt",
                ],
                "children": [],
            }
        ],
    }


def test_token_input_with_its_editor(ui_plugin: UIPlugin):
    """The one-call form gives the props of the root to it and every other one to the editor.

    Without a token child, a token shows its label and a cross that removes
    it, and the description of a token is a template of it.
    """
    component = rx.ui.token_input(
        default_value=["Ask ", {"type": "mention", "value": "ada", "label": "Ada"}],
        token_description="{type} {value}",
        history_limit=5,
        on_submit=TokenInputState.change,
        placeholder="Write",
        id="message",
    )
    cross = (
        '(jsx("svg", ({"aria-hidden":true,className:sx_ba0675bf6c_c,'
        'fill:"currentcolor",viewBox:"0 0 15 15",'
        'xmlns:"http://www.w3.org/2000/svg"}), (jsx("path", ({clipRule:"evenodd",'
        f'd:"{PATHS["cross"]}",fillRule:"evenodd"}}))))'
    )
    assert component.render() == {
        "name": "UISDKTokenInput",
        "props": [
            (
                'defaultValue:["Ask ", ({ ["type"] : "mention", ["value"] : "ada", '
                '["label"] : "Ada" })]'
            ),
            (
                'getTokenDescription:((tokenInputToken) => String("{type} {value}")'
                '.replaceAll("{type}", String(tokenInputToken.type))'
                '.replaceAll("{value}", String(tokenInputToken.value))'
                '.replaceAll("{label}", String(tokenInputToken.label)))'
            ),
            'history:({ ["limit"] : 5 })',
            (
                f'onSubmit:((_value) => (addEvents([(ReflexEvent("{STATE}.change", '
                f'({{ ["value"] : {VALUE} }}), ({{  }})))], [_value], ({{  }}))))'
            ),
            (
                "renderToken:((tokenInputToken) => (jsx(Fragment, ({}), "
                "(jsx(UISDKTokenInputToken, ({className:sx_5b011b49f0_c}), "
                "tokenInputToken.label, (jsx(UISDKTokenInputTokenRemove, "
                f"({{className:sx_b10531ab65_c}}), {cross}))))))))"
            ),
        ],
        "children": [
            {
                "name": "UISDKTokenInputEditor",
                "props": [
                    "className:sx_527a99b80c_c",
                    'id:"message"',
                    'placeholder:"Write"',
                    "ref:ref_message",
                ],
                "children": [],
            }
        ],
    }


def test_token_input_declares_the_styles_of_its_tokens(ui_plugin: UIPlugin):
    """The module a compile moves a token input into declares the styles of its tokens."""
    _, definition = create_passthrough_component_memo(
        rx.ui.token_input.root(rx.ui.token_input.editor())
    )
    compiled, _ = compile_experimental_component_memo(definition)
    assert list(compiled["custom_code"]) == [
        (
            'const sx_5b011b49f0 = stylex.create({ s: {"boxSizing": "border-box", "di'
            'splay": "inline-flex", "alignItems": "center", "rowGap": "2px", "columnG'
            'ap": "2px", "verticalAlign": "baseline", "height": "var(--rx-token-input'
            '-token-height)", "paddingLeft": "var(--rx-token-input-token-padding)", "'
            'paddingRight": "var(--rx-token-input-token-padding)", "borderRadius": "v'
            'ar(--rx-token-input-token-radius)", "fontSize": "var(--rx-token-input-to'
            'ken-font-size)", "lineHeight": "1", "fontWeight": "var(--font-weight-med'
            'ium)", "whiteSpace": "nowrap", "color": {"default": "var(--accent-a11)",'
            ' "[data-disabled]": "var(--gray-a11)"}, "backgroundColor": {"default": "'
            'var(--accent-a3)", "[data-selected]": "var(--accent-a5)", "[data-disable'
            'd]": "var(--gray-a3)"}, "boxShadow": {"[data-selected]": "inset 0 0 0 1p'
            'x var(--accent-a8)", "[data-unresolved]": "inset 0 0 0 1px var(--gray-a8'
            ')"}, "outlineStyle": {"[data-unresolved]": "dashed"}, "outlineWidth": {"'
            '[data-unresolved]": "1px"}, "outlineColor": {"[data-unresolved]": "var(-'
            '-accent-a8)"}, "outlineOffset": {"[data-unresolved]": "-1px"}, "opacity"'
            ': {"[data-pending]": 0.6}} });\nconst sx_5b011b49f0_c = stylex.props(sx_5'
            "b011b49f0.s).className;"
        ),
        (
            'const sx_b10531ab65 = stylex.create({ s: {"boxSizing": "border-box", "di'
            'splay": {"default": "inline-flex", ":is([data-disabled], [data-readonly]'
            ')": "none"}, "alignItems": "center", "justifyContent": "center", "margin'
            'Right": "-2px", "borderRadius": "var(--rx-token-input-token-radius)", "c'
            'ursor": "default", "opacity": {"default": 0.7, ":hover": 1}, "background'
            'Color": {":hover": "var(--accent-a4)"}} });\nconst sx_b10531ab65_c = styl'
            "ex.props(sx_b10531ab65.s).className;"
        ),
        (
            'const sx_ba0675bf6c = stylex.create({ s: {"width": "1em", "height": "1em'
            '", "flexShrink": 0} });\nconst sx_ba0675bf6c_c = stylex.props(sx_ba0675bf'
            "6c.s).className;"
        ),
    ]


def test_token_input_imports_its_parts(ui_plugin: UIPlugin):
    """A page with a token input imports what it renders from UI SDK's entry."""
    imports = rx.ui.token_input()._get_all_imports()
    assert {
        module: names for module, names in imports.items() if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        TOKEN_INPUT: [
            ImportVar(tag="TokenInput", alias="UISDKTokenInput"),
            ImportVar(tag="TokenInputToken", alias="UISDKTokenInputToken"),
            ImportVar(tag="TokenInputTokenRemove", alias="UISDKTokenInputTokenRemove"),
            ImportVar(tag="TokenInputEditor", alias="UISDKTokenInputEditor"),
        ],
    }


@pytest.mark.parametrize(
    "props",
    [{"id": "x"}, {"class_name": "x"}, {"margin": "1px"}, {"aria_label": "x"}],
)
def test_token_input_root_renders_no_element(ui_plugin: UIPlugin, props: dict):
    """What only an element takes is refused on the root, which renders none.

    Args:
        ui_plugin: The configured plugin.
        props: What the root is given.
    """
    with pytest.raises(StyleError) as error:
        rx.ui.token_input.root(rx.ui.token_input.editor(), **props)
    assert str(error.value) == (
        "rx.ui.token_input.root renders no element: give its id, class_name, "
        "styles and attributes to rx.ui.token_input.editor."
    )


def test_token_input_renders_each_token_one_way(ui_plugin: UIPlugin):
    """Two tokens among the children are refused: each token renders as one of them."""
    with pytest.raises(StyleError) as error:
        rx.ui.token_input.root(rx.ui.token_input.token(), rx.ui.token_input.token())
    assert str(error.value) == (
        "rx.ui.token_input.root: each token renders as one "
        "rx.ui.token_input.token, not 2."
    )


def test_token_input_editor_shows_its_placeholder_while_empty(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """The placeholder is UI SDK's ``aria-placeholder``, drawn before an empty editor."""
    style = declared_styles(rx.ui.token_input.editor())[0]
    assert (style["content"], style["color"], style["outlineColor"]) == (
        {"::before": {"[data-empty]": "attr(aria-placeholder)"}},
        {
            "default": "var(--gray-12)",
            ":is([data-disabled], [data-readonly])": "var(--gray-a11)",
            "::before": {"[data-empty]": "var(--gray-a10)"},
        },
        {
            ":focus:not(:is([data-disabled], [data-readonly]))": "var(--focus-8)",
            ":focus:is([data-disabled], [data-readonly])": "var(--gray-8)",
        },
    )


def test_token_input_size_reaches_the_tokens_through_custom_properties(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """A token renders where no prop of its editor reaches: the editor's size sets what it reads."""
    style = declared_styles(rx.ui.token_input.editor(size="1"))[0]
    assert {key: value for key, value in style.items() if key.startswith("--")} == {
        "--rx-token-input-token-height": "calc(var(--line-height-1) - 2px)",
        "--rx-token-input-token-padding": "var(--space-1)",
        "--rx-token-input-token-radius": "max(var(--radius-1), var(--radius-full))",
        "--rx-token-input-token-font-size": "var(--font-size-1)",
        "--rx-token-input-border-width": "1px",
    }


def test_token_input_refuses_a_hook_that_reads_the_token(ui_plugin: UIPlugin):
    """What each token renders is inside a function: a hook of it that reads the token is refused."""
    with pytest.raises(StyleError) as error:
        rx.ui.token_input.root(
            rx.ui.token_input.token(
                rx.el.span(
                    on_mount=rx.console_log(rx.ui.token_input.token_label().contents)  # pyright: ignore[reportAttributeAccessIssue]
                )
            )
        )
    assert str(error.value) == (
        "rx.ui.token_input.root: what it renders for each token runs a hook "
        "that reads the token, such as an on_mount handler given it. UI SDK "
        "renders it inside a function, where a hook cannot run: handle an "
        "event of the component instead."
    )
