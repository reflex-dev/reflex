"""Tests for reflex_components_ui_sdk.components."""

import reflex_components_ui_sdk as sdk
from reflex_components_ui import tokens
from reflex_components_ui_sdk.plugin import UISDKPlugin


def test_rating(sdk_plugins: UISDKPlugin):
    """UI SDK's rating is composed of its parts and styled by its state attributes."""
    item = sdk.rating_item(
        "★", style={"color": {"default": tokens.gray.a[8], "[data-filled]": "gold"}}
    )
    rating = sdk.rating(
        item,
        default_value=3,
        max=5,
        read_only=True,
    )
    assert rating.render() == {
        "name": "Rating",
        "props": ["defaultValue:3", "max:5", "readOnly:true"],
        "children": [
            {
                "name": "RatingItem",
                "props": ["className:sx_ebe83fa513_c"],
                "children": [{"contents": '"\\u2605"'}],
            }
        ],
    }
    assert item.add_custom_code() == [
        (
            'const sx_ebe83fa513 = stylex.create({ s: {"color": '
            '{"default": "var(--gray-a8)", "[data-filled]": "gold"}} });\n'
            "const sx_ebe83fa513_c = stylex.props(sx_ebe83fa513.s).className;"
        )
    ]
    imports = rating._get_all_imports()
    assert {
        library: sorted(str(tag.tag) for tag in tags if tag.tag)
        for library, tags in imports.items()
        if "ui-sdk" in library
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [],
        "@ui-sdk/react/rating": ["Rating", "RatingItem"],
        "@ui-sdk/react@0.1.0-beta.17": [],
    }


def test_toggle(sdk_plugins: UISDKPlugin):
    """UI SDK's toggle takes its pressed state and the attributes of a button."""
    assert sdk.toggle("Bold", default_pressed=True, title="Bold").render() == {
        "name": "Toggle",
        "props": ["defaultPressed:true", 'title:"Bold"'],
        "children": [{"contents": '"Bold"'}],
    }
