"""Tests for reflex_components_core.el.elements.forms."""

import logging
from typing import Any, ClassVar

import pytest
from reflex_base.components.component import Component
from reflex_base.vars.base import Var

# The stub of the module leaves its private members out.
from reflex_components_core.el.elements.forms import (
    Input,
    _iter_form_controls,  # pyright: ignore[reportAttributeAccessIssue]
)


class Range(Component):
    """A control that submits two fields, each named where it is given a name."""

    tag = "Range"

    _is_form_control: ClassVar[bool] = True

    # The names of its two ends, None where it is not given one.
    _names: ClassVar[list[Any]] = ["start", None]

    def _form_control_names(self) -> list[Any]:
        """Name the fields it submits.

        Returns:
            The name of each end, or None for one without a name.
        """
        return self._names


def test_a_control_of_several_fields_yields_each_name():
    """Each field is yielded; one without a name takes the name it is rendered with."""
    control = Range.create()
    assert [name for _, name in _iter_form_controls(control)] == ["start", None]
    assert [name for _, name in _iter_form_controls(control, control_name="field")] == [
        "start",
        "field",
    ]


@pytest.mark.parametrize(
    ("props", "var_type", "expected_props"),
    [
        ({}, str | None, ["defaultValue:maybe_default"]),
        (
            {"type": "number"},
            int | None,
            ["defaultValue:maybe_default", 'type:"number"'],
        ),
    ],
    ids=["text", "number"],
)
def test_input_optional_default_value_does_not_warn(
    props: dict[str, Any],
    var_type: type,
    expected_props: list[str],
    caplog: pytest.LogCaptureFixture,
):
    """An optional default_value renders without the None deprecation warning.

    https://github.com/reflex-dev/reflex/issues/2147

    Args:
        props: The other props of the input.
        var_type: The optional type of the default value.
        expected_props: The rendered props.
        caplog: Pytest log capture fixture.
    """
    default_value = Var(_js_expr="maybe_default", _var_type=var_type)

    with caplog.at_level(logging.WARNING):
        component = Input.create(default_value=default_value, **props)

    assert [record.getMessage() for record in caplog.records] == []
    assert component.render() == {
        "name": '"input"',
        "props": expected_props,
        "children": [],
    }
