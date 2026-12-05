"""Tests for reflex_components_ui.components.label."""

from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx


def test_label(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """A label is UI SDK's, pointing at its control, of the second size and medium weight."""
    component = rx.ui.label("Email", html_for="email")
    assert component.render() == {
        "name": "UISDKLabel",
        "props": ["className:sx_90a232dabd_c", 'htmlFor:"email"'],
        "children": [{"contents": '"Email"'}],
    }
    assert declared_styles(component) == [
        {
            "marginTop": "0",
            "marginRight": "0",
            "marginBottom": "0",
            "marginLeft": "0",
            "lineHeight": "var(--line-height, var(--default-line-height))",
            "letterSpacing": "var(--letter-spacing, inherit)",
            "display": "inline-flex",
            "alignItems": "center",
            "rowGap": "var(--space-2)",
            "columnGap": "var(--space-2)",
            "cursor": "default",
            "fontSize": "var(--font-size-2)",
            "--line-height": "var(--line-height-2)",
            "--letter-spacing": "var(--letter-spacing-2)",
            "fontWeight": "var(--font-weight-medium)",
        }
    ]


def test_label_with_a_size_a_weight_and_a_color(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """The size, the weight and the color are variants of its look; its attributes reach the element."""
    component = rx.ui.label(
        "Plan",
        size="3",
        weight="bold",
        color_scheme="ruby",
        high_contrast=True,
        id="plan-label",
        aria_hidden=False,
    )
    assert component.render() == {
        "name": "UISDKLabel",
        "props": [
            '"aria-hidden":false',
            'className:sx_9694d8f394_c + " " + reflexUIClasses_e201574881',
            'id:"plan-label"',
            "ref:ref_plan_label",
        ],
        "children": [{"contents": '"Plan"'}],
    }
    assert declared_styles(component) == [
        {
            "marginTop": "0",
            "marginRight": "0",
            "marginBottom": "0",
            "marginLeft": "0",
            "lineHeight": "var(--line-height, var(--default-line-height))",
            "letterSpacing": "var(--letter-spacing, inherit)",
            "display": "inline-flex",
            "alignItems": "center",
            "rowGap": "var(--space-2)",
            "columnGap": "var(--space-2)",
            "cursor": "default",
            "color": "var(--accent-12)",
            "fontSize": "var(--font-size-3)",
            "--line-height": "var(--line-height-3)",
            "--letter-spacing": "var(--letter-spacing-3)",
            "fontWeight": "var(--font-weight-bold)",
            "--rx-accent-text": "var(--accent-12)",
        }
    ]


def test_label_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a label imports UI SDK's label, pinned."""
    imports = rx.ui.label("Email")._get_all_imports()
    assert {
        module: names for module, names in imports.items() if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        "@ui-sdk/react@0.1.0-beta.17/label": [
            ImportVar(tag="Label", alias="UISDKLabel")
        ],
    }


def test_label_refuses_a_size_it_does_not_have(ui_plugin: UIPlugin):
    """A label has the three sizes of a control's text."""
    with pytest.raises(StyleError) as error:
        rx.ui.label("Email", size="4")  # pyright: ignore[reportArgumentType]
    assert str(error.value) == (
        'rx.ui.label: unknown size "4". The values are "1", "2", "3".'
    )
