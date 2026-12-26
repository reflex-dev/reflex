"""Tests for the progress component."""

from typing import Any

import pytest
from reflex_components_radix.themes.components.progress import Progress


@pytest.mark.parametrize(
    ("props", "expected"),
    [
        ({}, {"width": '"100%"'}),
        ({"width": "20%"}, {"width": '"20%"'}),
        ({"width": None}, {}),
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
    component = Progress.create(**props)

    assert {key: str(value) for key, value in component.style.items()} == expected
