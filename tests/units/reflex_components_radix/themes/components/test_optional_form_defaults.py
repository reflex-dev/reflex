"""Unit tests for optional default props on Radix form components."""

import logging

import pytest
from reflex_base.vars.base import Var
from reflex_components_radix.themes.components.checkbox import checkbox
from reflex_components_radix.themes.components.select import select
from reflex_components_radix.themes.components.text_area import TextArea


def test_text_area_optional_default_value_does_not_warn(
    caplog: pytest.LogCaptureFixture,
):
    """TextArea accepts an optional default_value without logging a warning."""
    default_value = Var(_js_expr="maybe_text", _var_type=str | None)

    with caplog.at_level(logging.WARNING):
        component = TextArea.create(default_value=default_value)

    assert [record.getMessage() for record in caplog.records] == []
    assert component.render() == {
        "name": "RadixThemesTextArea",
        "props": ["defaultValue:maybe_text"],
        "children": [],
    }


def test_select_optional_default_value_normalizes_null_without_warning(
    caplog: pytest.LogCaptureFixture,
):
    """Select normalizes runtime null to undefined and logs no warning."""
    optional_choice = Var(_js_expr="maybe_choice", _var_type=str | None)
    required_choice = Var(_js_expr="required_choice", _var_type=str)

    with caplog.at_level(logging.WARNING):
        optional_comp = select(["A", "B"], default_value=optional_choice)
        required_comp = select(["A", "B"], default_value=required_choice)

    assert [record.getMessage() for record in caplog.records] == []
    assert optional_comp.render()["props"] == [
        "defaultValue:(!((null?.valueOf?.() === maybe_choice?.valueOf?.())) ? maybe_choice : undefined)"
    ]
    assert required_comp.render()["props"] == ["defaultValue:required_choice"]


def test_checkbox_optional_default_checked_normalizes_null_without_warning(
    caplog: pytest.LogCaptureFixture,
):
    """Checkbox normalizes runtime null to undefined and logs no warning."""
    optional_flag = Var(_js_expr="maybe_enabled", _var_type=bool | None)
    required_flag = Var(_js_expr="required_enabled", _var_type=bool)

    with caplog.at_level(logging.WARNING):
        optional_comp = checkbox("Enabled", default_checked=optional_flag)
        required_comp = checkbox("Enabled", default_checked=required_flag)

    assert [record.getMessage() for record in caplog.records] == []
    optional_checkbox = optional_comp.render()["children"][0]["children"][0]
    required_checkbox = required_comp.render()["children"][0]["children"][0]
    assert optional_checkbox["props"] == [
        "defaultChecked:(!((null?.valueOf?.() === maybe_enabled?.valueOf?.())) ? maybe_enabled : undefined)",
        'size:"2"',
    ]
    assert required_checkbox["props"] == [
        "defaultChecked:required_enabled",
        'size:"2"',
    ]


@pytest.mark.parametrize(
    ("factory", "kwargs"),
    [
        (
            TextArea.create,
            {"default_value": Var(_js_expr="bad", _var_type=int | None)},
        ),
        (
            lambda **kw: select(["A", "B"], **kw),
            {"default_value": Var(_js_expr="bad", _var_type=int | None)},
        ),
        (
            lambda **kw: checkbox("Enabled", **kw),
            {"default_checked": Var(_js_expr="bad", _var_type=str | None)},
        ),
    ],
    ids=["text_area_int", "select_int", "checkbox_str"],
)
def test_radix_optional_default_keeps_type_validation(factory, kwargs):
    """Incompatible optional Var types still raise TypeError."""
    with pytest.raises(TypeError):
        factory(**kwargs)
