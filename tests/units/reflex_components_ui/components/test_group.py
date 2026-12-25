"""Tests for what the items of a group give their input and keep on their label."""

from collections.abc import Callable

import pytest
from reflex_base.components.component import Component

import reflex as rx

ITEMS: dict[str, Callable[..., Component]] = {
    "segmented_control": lambda **props: rx.ui.segmented_control.item(
        "One", value="one", **props
    ),
    "radio_cards": lambda **props: rx.ui.radio_cards.item("One", value="one", **props),
    "checkbox_cards": lambda **props: rx.ui.checkbox_cards.item(
        "One", value="one", **props
    ),
    "radio_group": lambda **props: rx.ui.radio_group.item("One", value="one", **props),
    "checkbox_group": lambda **props: rx.ui.checkbox_group.item(
        "One", value="one", **props
    ),
}


def _input(item: Component) -> Component:
    """Get the input an item holds.

    Args:
        item: The label of an item.

    Returns:
        The input among its children.
    """
    [control] = [child for child in item.children if child.tag == "input"]  # pyright: ignore[reportAttributeAccessIssue]
    return control  # pyright: ignore[reportReturnType]


@pytest.mark.parametrize("make", ITEMS.values(), ids=ITEMS.keys())
def test_item_keeps_what_styles_and_places_it_on_its_label(
    make: Callable[..., Component],
):
    """The class and key of an item are its label's, as for any element; its attributes are its input's.

    Args:
        make: Builds the item with the given props.
    """
    item = make(class_name="mine", key="first", id="one", aria_label="First")
    control = _input(item)
    assert (item.class_name, item.key, item.id) == ("mine", "first", None)
    assert (control.class_name, control.key, control.id) == (None, None, "one")
    assert control.custom_attrs == {"aria-label": "First"}
