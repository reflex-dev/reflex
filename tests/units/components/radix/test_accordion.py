"""Tests for Radix Accordion components."""

import pytest
from reflex_base.vars.base import Var
from reflex_components_radix.primitives.accordion import AccordionItem, accordion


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


@pytest.mark.parametrize(
    ("part", "name"),
    [
        (accordion.item, "AccordionItem"),
        (accordion.header, "AccordionHeader"),
        (accordion.trigger, "AccordionTrigger"),
        (accordion.icon, "AccordionChevron"),
        (accordion.content, "AccordionContent"),
    ],
)
def test_accordion_part_adds_its_name_to_class_name(part, name: str) -> None:
    """Every form of class_name keeps its classes next to the name of the part."""
    var = Var(_js_expr="cls", _var_type=str)

    def class_name_of(**props) -> str:
        return str(Var.create(part(**props).class_name))

    assert class_name_of() == f'"{name}"'
    assert class_name_of(class_name="p-4") == f'"p-4 {name}"'
    assert class_name_of(class_name=f"p-4 {name}") == f'"p-4 {name}"'
    assert class_name_of(class_name=f"p-4 {var}") == f'("p-4 "+cls+" {name}")'
    assert class_name_of(class_name=["p-4", "m-2"]) == f'"p-4 m-2 {name}"'
    assert class_name_of(class_name=("p-4", "m-2")) == f'"p-4 m-2 {name}"'
    assert class_name_of(class_name=var) == f'[cls, "{name}"].join(" ")'
    assert class_name_of(class_name=["p-4", var]) == f'["p-4", cls, "{name}"].join(" ")'
