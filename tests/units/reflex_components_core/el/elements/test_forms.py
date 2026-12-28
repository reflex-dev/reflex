"""Unit tests for optional form element defaults."""

import logging
from typing import Any

import pytest
from reflex_base.vars.base import Var
from reflex_components_core.el.elements.forms import Input, Select, Textarea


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


@pytest.mark.parametrize(
    ("factory", "prop_name", "var_type", "expected_name", "expected_props"),
    [
        (
            Textarea.create,
            "default_value",
            str | None,
            '"textarea"',
            ["defaultValue:maybe_default"],
        ),
        (
            Select.create,
            "default_value",
            str | None,
            '"select"',
            ["defaultValue:maybe_default"],
        ),
        (
            lambda **kw: Input.create(type="checkbox", **kw),
            "default_checked",
            bool | None,
            '"input"',
            ["defaultChecked:maybe_default", 'type:"checkbox"'],
        ),
    ],
    ids=["textarea", "select", "checkbox_input"],
)
def test_el_optional_default_does_not_warn(
    factory: Any,
    prop_name: str,
    var_type: type,
    expected_name: str,
    expected_props: list[str],
    caplog: pytest.LogCaptureFixture,
):
    """Optional default props on raw form elements render without None warnings.

    Args:
        factory: Component factory function.
        prop_name: Default prop name to pass.
        var_type: Optional Var type annotation.
        expected_name: Expected rendered element tag name.
        expected_props: Expected rendered prop strings.
        caplog: Pytest log capture fixture.
    """
    default_var = Var(_js_expr="maybe_default", _var_type=var_type)

    with caplog.at_level(logging.WARNING):
        component = factory(**{prop_name: default_var})

    assert [record.getMessage() for record in caplog.records] == []
    assert component.render() == {
        "name": expected_name,
        "props": expected_props,
        "children": [],
    }


@pytest.mark.parametrize(
    ("factory", "prop_name", "bad_type"),
    [
        (Textarea.create, "default_value", int | None),
        (Select.create, "default_value", int | None),
        (Input.create, "default_checked", str | None),
    ],
    ids=["textarea_int", "select_int", "checkbox_str"],
)
def test_el_invalid_optional_default_type_raises(
    factory: Any,
    prop_name: str,
    bad_type: type,
):
    """Incompatible optional Var types still fail component type validation."""
    bad_var = Var(_js_expr="bad_default", _var_type=bad_type)

    with pytest.raises(TypeError):
        factory(**{prop_name: bad_var})
