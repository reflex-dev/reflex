"""Tests for Radix Accordion components."""

from reflex_base.vars.base import Var
from reflex_components_radix.primitives.accordion import AccordionItem, AccordionRoot


def test_accordion_item_uses_ssr_safe_first_item_selector() -> None:
    """Use Emotion-safe selectors for the first accordion item."""
    style = AccordionItem.create().add_style()

    assert style is not None
    assert "&:first-of-type" in style
    assert not any(":first-child" in selector for selector in style)
    assert any(
        "data-variant='ghost'" in selector and ":first-of-type" in selector
        for selector in style
    )


def _data_attributes(component) -> dict[str, str]:
    return {
        name: str(value)
        for name, value in component._render().props.items()
        if name.startswith("data-")
    }


def test_accordion_data_attributes_follow_the_props() -> None:
    """The data attributes render from the current props, copies included."""
    root = AccordionRoot.create(
        AccordionItem.create(header="h", content="c", variant="soft"),
        radius="small",
        color_scheme="blue",
    )
    item = root.children[0]
    assert isinstance(item, AccordionItem)

    assert _data_attributes(root) == {
        "data-accent-color": '"blue"',
        "data-radius": '"small"',
        "data-variant": '"classic"',
    }
    assert _data_attributes(item) == {"data-variant": '"soft"'}
    assert _data_attributes(root.copy_with(variant=Var.create("outline"))) == {
        "data-accent-color": '"blue"',
        "data-radius": '"small"',
        "data-variant": '"outline"',
    }
    assert root.custom_attrs == {}
