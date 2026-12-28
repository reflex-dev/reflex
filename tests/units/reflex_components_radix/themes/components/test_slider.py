"""Tests for the slider component."""

from typing import Any

import pytest
from reflex_base.vars.base import Var, VarData
from reflex_components_radix.themes.components.slider import Slider


@pytest.mark.parametrize(
    ("props", "expected"),
    [
        ({}, {"width": '"100%"'}),
        ({"width": "20%"}, {"width": '"20%"'}),
        ({"width": None}, {"width": "null"}),
        ({"style": {"width": "50%"}}, {"width": '"50%"'}),
        ({"style": {"width": "50%"}, "width": "20%"}, {"width": '"20%"'}),
        (
            {"style": [{"width": "50%"}, {"color": "red"}]},
            {"width": '"50%"', "color": '"red"'},
        ),
    ],
)
def test_default_width_yields_to_the_caller(
    props: dict[str, Any], expected: dict[str, str]
):
    """The full default width only applies when the caller sets no width.

    Args:
        props: The props to create the component with.
        expected: The JS of each value in the component's style.
    """
    component = Slider.create(**props)

    assert {key: str(value) for key, value in component.style.items()} == expected


def test_create_leaves_the_given_style_unchanged():
    """A style dict can be reused for another component."""
    style = {"color": "red"}

    Slider.create(style=style)

    assert style == {"color": "red"}


def test_replaced_width_leaves_no_hooks():
    """The hooks of a style value that the prop replaces aren't rendered."""
    kept, replaced = (
        Var(_js_expr=name, _var_data=VarData(hooks={f"const {name} = 1": None}))
        for name in ("kept", "replaced")
    )

    component = Slider.create(style={"color": kept, "width": replaced}, width="20%")

    assert list(component._get_vars_hooks()) == ["const kept = 1"]
