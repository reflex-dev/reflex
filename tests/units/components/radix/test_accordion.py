"""Tests for Radix Accordion components."""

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


def test_accordion_data_attributes_are_set_at_creation() -> None:
    """The data attributes come from the props, not from the style pass."""
    root = AccordionRoot.create(
        AccordionItem.create(header="h", content="c", variant="soft"),
        radius="small",
        color_scheme="blue",
    )
    item = root.children[0]
    assert isinstance(item, AccordionItem)

    expected_root = {
        "data-accent-color": '"blue"',
        "data-radius": '"small"',
        "data-variant": "classic",
    }
    assert {k: str(v) for k, v in root.custom_attrs.items()} == expected_root
    assert {k: str(v) for k, v in item.custom_attrs.items()} == {
        "data-variant": '"soft"'
    }

    styled = root._add_style_recursive({})

    assert {k: str(v) for k, v in styled.custom_attrs.items()} == expected_root
    assert {k: str(v) for k, v in root.custom_attrs.items()} == expected_root
