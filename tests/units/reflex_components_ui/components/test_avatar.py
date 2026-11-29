"""Tests for reflex_components_ui.components.avatar."""

from collections.abc import Callable
from typing import Any

from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin

import reflex as rx
from tests.units.reflex_components_ui.render import tree


class AvatarState(rx.State):
    """What an avatar is bound to."""

    initials: str = "AB"


def test_avatar_fallback_alone(ui_plugin: UIPlugin):
    """An avatar without an image is the parts of UI SDK, and its fallback alone."""
    component = rx.ui.avatar(fallback="R", size="5", variant="solid")
    assert tree(component.render()) == (
        "UISDKAvatar",
        ["className:sx_119fa60175_c"],
        [("UISDKAvatarFallback", ["className:sx_9cf1bef94d_c"], ['"R"'])],
    )


def test_avatar_image_and_its_fallback(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """An avatar with an image has its fallback, which UI SDK shows until the image has loaded, then the image, which is all there is once it has."""
    component = rx.ui.avatar(src="/me.png", fallback="RX", alt="Me", radius="full")
    assert tree(component.render()) == (
        "UISDKAvatar",
        ['className:sx_eecdbf58c4_c + " " + reflexUIClasses_4c7cd6a7ce'],
        [
            ("UISDKAvatarFallback", ["className:sx_46859d4f4b_c"], ['"RX"']),
            (
                "UISDKAvatarImage",
                ['alt:"Me"', "className:sx_9b569d2d23_c", 'src:"/me.png"'],
                [],
            ),
        ],
    )
    *_, image = declared_styles(component)
    assert image == {
        "boxSizing": "border-box",
        "display": "block",
        "maxWidth": "100%",
        "width": "100%",
        "height": "100%",
        "objectFit": "cover",
        "borderTopLeftRadius": "inherit",
        "borderTopRightRadius": "inherit",
        "borderBottomRightRadius": "inherit",
        "borderBottomLeftRadius": "inherit",
    }


def test_avatar_fallback_bound_to_state(ui_plugin: UIPlugin):
    """The letters of a fallback bound to state are counted by the page, which sizes them by their number."""
    component = rx.ui.avatar(fallback=AvatarState.initials)
    initials = f"{AvatarState.initials!s}"
    assert tree(component.render()) == (
        "UISDKAvatar",
        ["className:sx_eecdbf58c4_c"],
        [
            (
                "UISDKAvatarFallback",
                [
                    "className:sx_cc3b8d15e3_c",
                    f'"data-letters":pyStrLength({initials})',
                ],
                [initials],
            )
        ],
    )


def test_avatar_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with an avatar imports its parts from UI SDK, pinned, and no script."""
    component = rx.ui.avatar(src="/me.png", fallback="RX")
    assert {
        module: names
        for module, names in component._get_all_imports().items()
        if "ui-sdk" in module or "behaviors" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        "@ui-sdk/react@0.1.0-beta.17/avatar": [
            ImportVar(tag="Avatar", alias="UISDKAvatar"),
            ImportVar(tag="AvatarFallback", alias="UISDKAvatarFallback"),
            ImportVar(tag="AvatarImage", alias="UISDKAvatarImage"),
        ],
    }
