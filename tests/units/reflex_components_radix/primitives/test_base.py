"""Tests for the base component of the Radix primitives."""

import pytest
from reflex_base.vars.base import Var
from reflex_components_radix.primitives.form import FormRoot


@pytest.mark.parametrize(
    ("props", "expected"),
    [
        ({}, '"Root "'),
        ({"class_name": "p-4"}, '"Root p-4"'),
        ({"class_name": ["p-4", "m-2"]}, '"Root p-4 m-2"'),
        ({"class_name": Var(_js_expr="cls", _var_type=str)}, '("Root "+cls)'),
        (
            {"class_name": ["p-4", Var(_js_expr="cls", _var_type=str)]},
            '("Root "+["p-4", cls].join(" "))',
        ),
    ],
)
def test_primitive_adds_its_name_to_class_name(props: dict, expected: str) -> None:
    """Every form of class_name is rendered next to the name of the primitive."""
    rendered = FormRoot.create(**props).render()["props"]
    assert [prop for prop in rendered if prop.startswith("className:")] == [
        f"className:{expected}"
    ]
