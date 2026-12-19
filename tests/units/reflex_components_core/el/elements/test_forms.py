"""Tests for reflex_components_core.el.elements.forms."""

from typing import Any, ClassVar

from reflex_base.components.component import Component

# The stub of the module leaves its private members out.
from reflex_components_core.el.elements.forms import (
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
