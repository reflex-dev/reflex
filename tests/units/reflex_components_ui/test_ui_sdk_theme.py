"""Tests for reflex_components_ui.ui_sdk_theme."""

import json

from reflex_base.vars.base import Var
from reflex_components_ui.themes import OPTIONS
from reflex_components_ui.ui_sdk_theme import scale, theme_tokens

import reflex as rx


class LookState(rx.State):
    """What a theme inside a page binds its accent to."""

    accent: rx.Field[str] = rx.field("ruby")


def test_a_scale_is_read_from_the_javascript_package():
    """Each step of a scale is the color Radix Themes gives it, in both appearances."""
    blue = scale("blue")
    assert sorted(blue, key=lambda step: (not step.isdigit(), step.zfill(2))) == [
        *(str(step) for step in range(1, 13)),
        "contrast",
    ]
    assert (blue["1"], blue["9"], blue["contrast"]) == (
        "light-dark(#fbfdff, #0d1520)",
        "#0090ff",
        "white",
    )
    # The pure gray has no scale of its own: its contrast is white.
    assert (scale("gray")["12"], scale("gray")["contrast"]) == (
        "light-dark(#202020, #eeeeee)",
        "white",
    )


def test_the_options_of_a_theme_are_ui_sdks_tokens():
    """The accent, the gray that matches it, the radius and the scaling set UI SDK's tokens, and a theme that paints its background paints UI SDK's."""
    assert theme_tokens("indigo", "auto", "large", "105%", True) == {
        "--ui-primary": "#3e63dd",
        "--ui-primary-foreground": "white",
        "--ui-ring": "light-dark(#d2deff, #253974)",
        "--ui-ring-border": "light-dark(#8da4ef, #435db1)",
        "--ui-background": "light-dark(#fcfcfd, #111113)",
        "--ui-foreground": "light-dark(#1c2024, #edeef0)",
        "--ui-muted": "light-dark(#f0f0f3, #212225)",
        "--ui-muted-foreground": "light-dark(#60646c, #b0b4ba)",
        "--ui-border": "light-dark(#d9d9e0, #363a3f)",
        "--ui-input": "light-dark(#b9bbc6, #5a6169)",
        "--ui-radius": "9px",
        "--ui-spacing": "0.2625rem",
        "--ui-font-size": "0.853125rem",
        "background_color": "var(--ui-background)",
        "color": "var(--ui-foreground)",
    }
    # An option left out is the one of the theme around.
    assert theme_tokens(radius="none") == {"--ui-radius": "0px"}


def test_an_option_bound_to_state_is_looked_up_in_the_browser():
    """The token of an option the state holds is chosen from the value of each, with the state's Var data."""
    tokens = theme_tokens(accent_color=LookState.accent)
    primary: Var = tokens["--ui-primary"]
    each = {accent: scale(accent)["9"] for accent in OPTIONS["accent_color"]}
    assert str(primary) == f"({json.dumps(each)}[{LookState.accent!s}])"
    assert primary._get_all_var_data() == LookState.accent._get_all_var_data()
