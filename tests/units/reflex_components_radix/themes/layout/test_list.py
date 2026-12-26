"""Tests for the list components."""

from collections.abc import Callable

import pytest
from reflex_base.components.component import Component
from reflex_base.vars.base import Var, VarData
from reflex_components_radix.themes.layout.list import (
    OrderedList,
    UnorderedList,
    ordered_list,
    unordered_list,
)


@pytest.mark.parametrize(
    ("create", "list_style_type"),
    [(unordered_list, '"disc"'), (ordered_list, '"decimal"')],
)
def test_create_accepts_a_list_of_styles(
    create: Callable[..., Component], list_style_type: str
):
    """The styles of a list are merged with the ones the component adds.

    Args:
        create: The list component to create.
        list_style_type: The JS of the default list style type.
    """
    component = create("item", style=[{"color": "red"}, {"color": "blue"}], gap="1rem")

    assert {key: str(value) for key, value in component.style.items()} == {
        "color": '"blue"',
        "direction": '"column"',
        "gap": '"1rem"',
        "listStyleType": list_style_type,
        "marginLeft": '"1.5rem"',
    }


def test_list_style_overrides_the_default_list_style_type():
    """The list_style shorthand comes after the type, so that it wins in CSS."""
    keys = list(UnorderedList.create("item", list_style="none").style)

    assert keys.index("listStyleType") < keys.index("listStyle")


def test_list_style_type_prop_overrides_the_style():
    """A prop wins over the same key in the style."""
    component = UnorderedList.create(
        "item", style={"list_style_type": "square"}, list_style_type="circle"
    )

    assert str(component.style["listStyleType"]) == '"circle"'


@pytest.mark.parametrize("list_component", [UnorderedList, OrderedList])
def test_create_leaves_the_given_style_unchanged(
    list_component: type[UnorderedList | OrderedList],
):
    """A style dict can be reused for another component.

    Args:
        list_component: The list component to create.
    """
    style = {"color": "red"}

    list_component.create("item", style=style, gap="1rem")

    assert style == {"color": "red"}


def test_replaced_list_style_type_leaves_no_hooks():
    """The hooks of a style value that the prop replaces aren't rendered."""
    kept, replaced = (
        Var(_js_expr=name, _var_data=VarData(hooks={f"const {name} = 1": None}))
        for name in ("kept", "replaced")
    )

    component = UnorderedList.create(
        "item", style={"color": kept, "list_style_type": replaced}
    )

    assert list(component._get_vars_hooks()) == ["const kept = 1"]
