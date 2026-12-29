import logging
from typing import Any

import pytest
from reflex_base.vars.base import Var
from reflex_components_core.el.elements.forms import Input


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
