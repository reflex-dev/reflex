"""Tests for reflex_components_ui.components._render."""

import pytest
from reflex_base.vars.base import Var
from reflex_components_ui.components._render import (
    state_child,
    state_function,
    state_text,
    text_template,
)
from reflex_components_ui.style import StyleError

import reflex as rx


class TemplateState(rx.State):
    """What a template is bound to."""

    template: str = "{value} of {max}"
    seen: str = ""

    @rx.event
    def see(self, label: str):
        """Record a label.

        Args:
            label: The label.
        """
        self.seen = label


def test_text_template_fills_each_name_with_its_argument():
    """A literal template is replaced name by name, as text."""
    assert str(text_template("{value} of {max}", ("value", "max"))) == (
        '((value, max) => String("{value} of {max}")'
        '.replaceAll("{value}", String(value))'
        '.replaceAll("{max}", String(max)))'
    )


def test_text_template_bound_to_state_reads_it():
    """A template in state is filled as it is in the browser, and carries the state."""
    function = text_template(TemplateState.template, ("value",))
    assert str(function) == (
        "((value) => String(reflex___state____state__tests___units___"
        "reflex_components_ui___components___test__render____template_state"
        '.template_rx_state_).replaceAll("{value}", String(value)))'
    )
    var_data = function._get_all_var_data()
    assert var_data is not None
    assert var_data.state == (
        "reflex___state____state.tests___units___reflex_components_ui___"
        "components___test__render____template_state"
    )


def test_state_function_renders_its_children_from_the_parameter():
    """The children are the body of an arrow function of the state."""
    assert str(
        state_function(
            "token",
            rx.el.span(state_text("token.label")),
            owner="rx.ui.x",
            reads="token",
        )
    ) == ('((token) => (jsx(Fragment, ({}), (jsx("span", ({}), token.label)))))')


def test_state_child_is_the_function_itself():
    """The only child of a part is the function, rendered as an expression."""
    assert state_child(
        "item", state_text("item.file.name"), owner="rx.ui.x", reads="file"
    ).render() == {"contents": "((item) => (jsx(Fragment, ({}), item.file.name)))"}


def test_state_function_refuses_a_hook_that_reads_its_parameter():
    """A hook runs in the component, outside the function, where its parameter is not: one that reads it is refused, one that does not stays."""
    label = Var("token.label", _var_type=str)
    with pytest.raises(StyleError) as error:
        state_function(
            "token",
            rx.el.span(on_mount=TemplateState.see(label)),
            owner="rx.ui.token_input.root",
            reads="token",
        )
    assert str(error.value) == (
        "rx.ui.token_input.root: what it renders for each token runs a hook "
        "that reads the token, such as an on_mount handler given it. UI SDK "
        "renders it inside a function, where a hook cannot run: handle an "
        "event of the component instead."
    )
    with pytest.raises(StyleError) as error:
        state_child(
            "item",
            rx.el.span(
                on_mount=TemplateState.see(Var("item.file.name", _var_type=str))
            ),
            owner="rx.ui.file_input.item",
            reads="file",
        )
    assert str(error.value) == (
        "rx.ui.file_input.item: what it renders for each file runs a hook "
        "that reads the file, such as an on_mount handler given it. UI SDK "
        "renders it inside a function, where a hook cannot run: handle an "
        "event of the component instead."
    )
    # A hook that names something else, or reads the parameter in a string only, stays.
    state_function(
        "token",
        rx.el.span(label, on_mount=TemplateState.see("token")),
        owner="rx.ui.token_input.root",
        reads="token",
    )
