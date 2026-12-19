"""The options of a theme as UI SDK's tokens, for UI SDK's look.

UI SDK's stylesheet draws every component from a few custom properties,
``--ui-primary``, ``--ui-background``, ``--ui-radius``, ``--ui-spacing`` and
the like. Under UI SDK's look, a theme element sets them from its options:
the colors are steps of the scales of Radix Themes, written as values, so
that no scale is loaded; the radius and the scaling are lengths.
"""

from __future__ import annotations

import functools
import json
import re
from collections.abc import Mapping
from typing import Any

from reflex_base.vars.base import LiteralVar, Var, VarData

from reflex_components_ui._radix_tokens import MATCHING_GRAY
from reflex_components_ui.constants import JS_SRC
from reflex_components_ui.themes import (
    OPTIONS,
    auto_gray,
    is_custom,
    light_dark,
    palettes,
)

# A step of a scale, as the scale's module defines it.
_STEP = re.compile(
    r'^  "--(?P<name>[a-z]+)-(?P<step>\d+|contrast)": (?:\{\n    default: )?"(?P<value>[^"]+)"',
    re.MULTILINE,
)

# The step of a scale each token of UI SDK takes.
_ACCENT_TOKENS = {
    "--ui-primary": "9",
    "--ui-primary-foreground": "contrast",
    "--ui-ring": "5",
    "--ui-ring-border": "8",
}
_GRAY_TOKENS = {
    "--ui-background": "1",
    "--ui-foreground": "12",
    "--ui-muted": "3",
    "--ui-muted-foreground": "11",
    "--ui-border": "6",
    "--ui-input": "8",
}

# The radius of UI SDK's components at each radius of a theme: the radius
# Radix Themes gives a field, `--radius-3`, at its factor.
RADII = {
    "none": "0px",
    "small": "4.5px",
    "medium": "6px",
    "large": "9px",
    "full": "9px",
}

# UI SDK's room and type, which a theme's scaling multiplies.
_SPACING = 0.25
_FONT_SIZE = 0.8125


@functools.cache
def scale(name: str) -> dict[str, str]:
    """Read the steps of a scale of Radix Themes.

    Args:
        name: The scale, such as ``"blue"``.

    Returns:
        Each step, ``"1"`` to ``"12"`` and ``"contrast"`` for an accent, as
        the color it is in both appearances.
    """
    # The pure gray is defined as the theme of the gray tokens, with no
    # scale of its own, and its contrast is white, as Radix Themes has it.
    paths = (
        [JS_SRC / "themes" / "gray" / "gray.js"]
        if name == "gray"
        else sorted((JS_SRC / "colors" / name).glob("*.stylex.js"))
    )
    source = "".join(path.read_text(encoding="utf-8") for path in paths)
    steps = {"contrast": "white"} if name == "gray" else {}
    return steps | {
        match["step"]: match["value"]
        for match in _STEP.finditer(source)
        if match["name"] == name
    }


def accent_tokens(accent: str) -> dict[str, str]:
    """Get UI SDK's tokens of an accent color.

    Args:
        accent: The accent color.

    Returns:
        The color of each token.
    """
    steps = scale(accent)
    return {token: steps[step] for token, step in _ACCENT_TOKENS.items()}


def gray_tokens(gray: str) -> dict[str, str]:
    """Get UI SDK's tokens of a gray.

    Args:
        gray: The gray.

    Returns:
        The color of each token.
    """
    steps = scale(gray)
    return {token: steps[step] for token, step in _GRAY_TOKENS.items()}


def scaling_tokens(scaling: str) -> dict[str, str]:
    """Get UI SDK's room and type at a scaling.

    Args:
        scaling: The scaling, such as ``"105%"``.

    Returns:
        The spacing and the font size.
    """
    factor = int(scaling.rstrip("%")) / 100
    return {
        "--ui-spacing": f"{_SPACING * factor:g}rem",
        "--ui-font-size": f"{_FONT_SIZE * factor:g}rem",
    }


def _bound(tokens: Mapping[str, Mapping[str, str]], value: Var) -> dict[str, Var]:
    """Choose the tokens of an option bound to state in the browser.

    Args:
        tokens: The tokens of each value of the option.
        value: The option.

    Returns:
        Each token, looked up from the value the state holds.
    """
    names = next(iter(tokens.values()))
    return {
        name: Var(
            f"({json.dumps({key: values[name] for key, values in tokens.items()})}"
            f"[{value!s}])",
            _var_type=str,
            _var_data=value._get_all_var_data(),
        )
        for name in names
    }


def _known(value: Any) -> Any:
    """Read an option that is known while compiling.

    Args:
        value: The option, a value or a Var.

    Returns:
        What a literal Var holds, or the option as given.
    """
    if isinstance(value, LiteralVar) and value._get_all_var_data() is None:
        return value._var_value
    return value


def _option(value: Any, each: Mapping[str, Mapping[str, str]]) -> dict[str, Any]:
    """Get the tokens of one option, known or bound to state.

    Args:
        value: The option, a value or a Var.
        each: The tokens of each of its values.

    Returns:
        Its tokens.
    """
    if isinstance(value, Var):
        return _bound(each, value)
    return dict(each[value])


@functools.cache
def _tables() -> dict[str, dict[str, dict[str, str]]]:
    """Get the tokens of each value of each option, made once.

    Returns:
        The tokens of each value, by the option.
    """
    return {
        "accent_color": {
            accent: accent_tokens(accent) for accent in OPTIONS["accent_color"]
        },
        "gray_color": {gray: gray_tokens(gray) for gray in OPTIONS["gray_color"][1:]},
        "radius": {key: {"--ui-radius": value} for key, value in RADII.items()},
        "scaling": {key: scaling_tokens(key) for key in OPTIONS["scaling"]},
    }


def _custom(
    color: str,
    gray: bool,
    backgrounds: tuple[str, str] | None,
    steps: Mapping[str, str],
) -> dict[str, str]:
    """Get the tokens of a color of the app's own, from the scales made of it.

    Args:
        color: The color.
        gray: Whether it is the gray, rather than the accent.
        backgrounds: The background of each appearance, or None.
        steps: The step each token takes.

    Returns:
        The color of each token, light and dark.
    """
    light, dark = palettes(color, gray, backgrounds)

    def step(palette: Any, name: str) -> str:
        """Pick a step of a palette, or its contrast color.

        Args:
            palette: The palette of one appearance.
            name: The step, ``"1"`` to ``"12"``, or ``"contrast"``.

        Returns:
            The color.
        """
        return palette.contrast if name == "contrast" else palette.steps[int(name) - 1]

    return {
        token: light_dark(step(light, name), step(dark, name))
        for token, name in steps.items()
    }


def theme_tokens(
    accent_color: Any = None,
    gray_color: Any = None,
    radius: Any = None,
    scaling: Any = None,
    has_background: Any = None,
    backgrounds: tuple[str, str] | None = None,
) -> dict[str, Any]:
    """Get the style that sets UI SDK's tokens from the options of a theme.

    An option left out is not set, and the element takes it from the theme
    around it.

    Args:
        accent_color: The accent color.
        gray_color: The gray, ``"auto"`` for the one that matches the accent.
        radius: The radius.
        scaling: The scaling.
        has_background: Whether the element paints the background.
        backgrounds: The background of each appearance, which the scales of a
            color of the app's own are made against.

    Returns:
        The style of the element.
    """
    accent_color, gray_color, radius, scaling, has_background = map(
        _known, (accent_color, gray_color, radius, scaling, has_background)
    )
    tables = _tables()
    style: dict[str, Any] = {}
    if is_custom("accent_color", accent_color):
        style |= _custom(accent_color, False, backgrounds, _ACCENT_TOKENS)
    elif accent_color is not None:
        style |= _option(accent_color, tables["accent_color"])
    if gray_color is not None:
        gray_color = _gray(gray_color, accent_color)
        if is_custom("gray_color", gray_color):
            style |= _custom(gray_color, True, backgrounds, _GRAY_TOKENS)
        elif not (isinstance(gray_color, str) and gray_color == "auto"):
            style |= _option(gray_color, tables["gray_color"])
    if radius is not None:
        style |= _option(radius, tables["radius"])
    if scaling is not None:
        style |= _option(scaling, tables["scaling"])
    if has_background is True:
        style |= _PAINTED
    elif isinstance(has_background, Var):
        # Painted while the state holds True: otherwise the properties are
        # not set, and the element shows what is behind it.
        style |= {
            prop: Var(
                f'({has_background!s} ? "{value}" : undefined)',
                _var_type=str,
                _var_data=has_background._get_all_var_data(),
            )
            for prop, value in _PAINTED.items()
        }
    return style


# The background and the text of an element that paints its background.
_PAINTED = {
    "background_color": "var(--ui-background)",
    "color": "var(--ui-foreground)",
}


def _gray(gray_color: Any, accent_color: Any) -> Any:
    """Resolve the gray "auto" to the one that matches the accent.

    Args:
        gray_color: The gray, a value or a Var.
        accent_color: The accent color, a value, a Var or None.

    Returns:
        The gray: a value where both are known, else a Var that chooses it
        in the browser. "auto" stays where there is no accent to match.
    """
    matching = json.dumps(MATCHING_GRAY)
    if isinstance(gray_color, Var):
        accent = (
            json.dumps(accent_color)
            if isinstance(accent_color, str)
            else "undefined"
            if accent_color is None
            else str(accent_color)
        )
        return Var(
            f'(({gray_color!s}) === "auto" ? {matching}[{accent}] : ({gray_color!s}))',
            _var_type=str,
            _var_data=VarData.merge(
                gray_color._get_all_var_data(),
                Var.create(accent_color)._get_all_var_data(),
            ),
        )
    if gray_color != "auto" or accent_color is None:
        return gray_color
    if isinstance(accent_color, str):
        return auto_gray(accent_color)
    return Var(
        f"({matching}[{accent_color!s}])",
        _var_type=str,
        _var_data=Var.create(accent_color)._get_all_var_data(),
    )
