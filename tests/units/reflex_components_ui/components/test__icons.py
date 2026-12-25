"""Tests for reflex_components_ui.components._icons."""

from typing import ClassVar

import pytest
from reflex_components_ui.base import UIComponent
from reflex_components_ui.components._icons import PATHS, icon
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import ComponentStyles, StyleError


class Holder(UIComponent):
    """An element whose style table sizes an icon."""

    styles: ClassVar[ComponentStyles] = {
        "parts": {"glyph": {"base": {"width": "15px", "height": "15px"}}},
    }


def test_icon_is_a_part_hidden_from_assistive_technology(ui_plugin: UIPlugin):
    """An icon is an svg on the grid of Radix Icons, styled by its part."""
    rendered = Holder.create(icon("minus", "glyph", focusable="false")).render()
    assert rendered["children"][0] == {
        "name": '"svg"',
        "props": [
            '"aria-hidden":true',
            "className:sx_f5f80e7179_c",
            'fill:"currentcolor"',
            'focusable:"false"',
            'height:"15"',
            'viewBox:"0 0 15 15"',
            'width:"15"',
            'xmlns:"http://www.w3.org/2000/svg"',
        ],
        "children": [
            {
                "name": '"path"',
                "props": [
                    'clipRule:"evenodd"',
                    f'd:"{PATHS["minus"]}"',
                    'fillRule:"evenodd"',
                ],
                "children": [],
            }
        ],
    }


def test_icon_names_its_part():
    """An icon outside a component that has its part says so."""
    with pytest.raises(StyleError) as error:
        icon("plus", "glyph")._element_styles()  # pyright: ignore[reportAttributeAccessIssue]
    assert str(error.value) == (
        'rx.ui.part: the part "glyph" is not in a component whose style table '
        "has it. Create it as a child of its component, or of another part of it."
    )


def test_every_icon_is_drawn():
    """Each icon has an outline."""
    assert sorted(PATHS) == [
        "cross",
        "eye",
        "eye_dropper",
        "eye_off",
        "file",
        "minus",
        "plus",
        "star",
        "upload",
    ]
