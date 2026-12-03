"""Colors as data, computed in the browser with the color helpers of UI SDK.

Each function takes CSS colors, as text or as Vars, and returns a Var that
the browser computes as they change, such as the value of a color picker
written in hex, or its contrast against white::

    rx.ui.text(rx.ui.color.format(State.brand, "hex"))
    rx.ui.text(round(rx.ui.color.contrast_ratio(State.brand, "white"), 2))

Text that isn't a CSS color gives null: an empty text, a ratio of nothing. A
ratio or a distance is a float: round it before showing it, as above. The
server that renders a page first and the browser can differ in its last
digit, and React then renders the page again, as text that does not match.
"""

from __future__ import annotations

from typing import Any, Literal

from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import LiteralVar, Var, VarData
from reflex_base.vars.number import BooleanVar, NumberVar
from reflex_base.vars.sequence import StringVar

from reflex_components_ui.constants import UI_SDK_CORE, UI_SDK_REACT

# The entry of the color helpers, at the version rx.ui pins.
LIBRARY = f"{UI_SDK_REACT}/color"

LiteralColorSpace = Literal[
    "srgb",
    "srgb-linear",
    "display-p3",
    "hsl",
    "hsv",
    "hwb",
    "lab",
    "lch",
    "oklab",
    "oklch",
    "xyz-d65",
    "xyz-d50",
]
LiteralColorFormat = Literal[
    "hex",
    "srgb",
    "srgb-linear",
    "display-p3",
    "hsl",
    "hwb",
    "lab",
    "lch",
    "oklab",
    "oklch",
    "xyz-d65",
    "xyz-d50",
]
LiteralColorGamut = Literal["srgb", "p3"]
LiteralHueInterpolation = Literal["shorter", "longer", "increasing", "decreasing"]


def _js(value: Any) -> Var:
    """Write a Python value or a Var as an argument of a helper.

    Args:
        value: The value; None is ``undefined``, the default of the helper.

    Returns:
        The value as a Var.
    """
    if value is None:
        return Var("undefined")
    return LiteralVar.create(value)


def _call(
    helpers: tuple[str, ...],
    colors: tuple[Any, ...],
    body: str,
    others: tuple[Var, ...],
    var_type: type,
) -> Var:
    """Write an expression over parsed colors, null when one isn't a color.

    Args:
        helpers: The helpers of UI SDK the body calls, parseColor aside.
        colors: The CSS colors, as text or Vars; the body reads them parsed
            as ``c0``, ``c1``...
        body: The expression.
        others: The Vars of the other arguments the body holds.
        var_type: The type of the result.

    Returns:
        The expression, carrying the imports of the helpers.
    """
    texts = [_js(color) for color in colors]
    names = [f"c{index}" for index in range(len(colors))]
    parsed = ", ".join(f"parseColor(String({text!s}))" for text in texts)
    present = " && ".join(f"{name} !== null" for name in names)
    imports = {
        LIBRARY: [ImportVar(tag=tag) for tag in ("parseColor", *helpers)],
        UI_SDK_CORE: [ImportVar(tag=None, render=False)],
    }
    return Var(
        f"(({', '.join(names)}) => ({present} ? {body} : null))({parsed})",
        _var_type=var_type,
        _var_data=VarData.merge(
            VarData(imports=imports),
            *(var._get_all_var_data() for var in (*texts, *others)),
        ),
    ).guess_type()


def _formatted(color: str, to: Any, precision: Any) -> tuple[str, tuple[Var, ...]]:
    """Write a color as CSS, in a format and with a precision.

    Args:
        color: The expression of the color.
        to: The format, or None for the color's own.
        precision: The significant digits of each channel, or None for 5.

    Returns:
        The expression, and the Vars it holds.
    """
    format_, digits = _js(to), _js(precision)
    return (
        f"formatColor({color}, {format_!s}, {{ precision: {digits!s} }})",
        (format_, digits),
    )


def format(
    color: str | Var[str],
    to: LiteralColorFormat | Var[str] | None = None,
    precision: int | Var[int] | None = None,
) -> StringVar:
    """Write a CSS color another way, such as ``"#0ea5e9"`` as ``"rgb(14 165 233)"``.

    Args:
        color: Any CSS color.
        to: The format: ``"hex"``, or a space in its CSS syntax, like
            ``"oklch"``. Without one, the color's own space.
        precision: The significant digits of each channel, 5 by default.

    Returns:
        The color as CSS, or null for text that isn't a color.
    """
    body, others = _formatted("c0", to, precision)
    return _call(("formatColor",), (color,), body, others, str)  # pyright: ignore[reportReturnType]


def convert(
    color: str | Var[str],
    space: LiteralColorSpace | Var[str],
    precision: int | Var[int] | None = None,
) -> StringVar:
    """Write a CSS color in another space, such as red as ``"hsl(0 100% 50%)"``.

    An HSV color, which CSS has no syntax for, is written as HSL.

    Args:
        color: Any CSS color.
        space: The space.
        precision: The significant digits of each channel, 5 by default.

    Returns:
        The color as CSS, or null for text that isn't a color.
    """
    target = _js(space)
    body, others = _formatted(f"convertColor(c0, {target!s})", None, precision)
    return _call(
        ("convertColor", "formatColor"), (color,), body, (target, *others), str
    )  # pyright: ignore[reportReturnType]


def to_gamut(
    color: str | Var[str],
    gamut: LiteralColorGamut | Var[str] = "srgb",
    to: LiteralColorFormat | Var[str] | None = None,
    precision: int | Var[int] | None = None,
) -> StringVar:
    """Get the closest color a screen can show, keeping its lightness and hue.

    Args:
        color: Any CSS color.
        gamut: ``"srgb"``, which every screen shows, or the wider ``"p3"``.
        to: The format it is written in. Without one, the color's own space.
        precision: The significant digits of each channel, 5 by default.

    Returns:
        The color as CSS, or null for text that isn't a color.
    """
    target = _js(gamut)
    body, others = _formatted(f"toGamut(c0, {target!s})", to, precision)
    return _call(("toGamut", "formatColor"), (color,), body, (target, *others), str)  # pyright: ignore[reportReturnType]


def is_in_gamut(
    color: str | Var[str], gamut: LiteralColorGamut | Var[str] = "srgb"
) -> BooleanVar:
    """Say whether a screen can show a color.

    Args:
        color: Any CSS color.
        gamut: ``"srgb"``, which every screen shows, or the wider ``"p3"``.

    Returns:
        Whether the color fits, null for text that isn't a color.
    """
    target = _js(gamut)
    return _call(
        ("isInGamut",), (color,), f"isInGamut(c0, {target!s})", (target,), bool
    )  # pyright: ignore[reportReturnType]


def mix(
    first: str | Var[str],
    second: str | Var[str],
    amount: float | Var[float] = 0.5,
    space: LiteralColorSpace | Var[str] | None = None,
    hue: LiteralHueInterpolation | Var[str] | None = None,
    to: LiteralColorFormat | Var[str] | None = None,
    precision: int | Var[int] | None = None,
) -> StringVar:
    """Mix two colors as CSS ``color-mix()`` does.

    Args:
        first: Any CSS color.
        second: Another one.
        amount: How much of the second color, from 0 to 1.
        space: The space they mix in, Oklab by default, which the result is
            in too.
        hue: Which way the hue goes in a space with one: ``"shorter"``, the
            default, ``"longer"``, ``"increasing"`` or ``"decreasing"``.
        to: The format the mix is written in. Without one, its own space.
        precision: The significant digits of each channel, 5 by default.

    Returns:
        The mix as CSS, or null when either isn't a color.
    """
    share, mixed_in, way = _js(amount), _js(space), _js(hue)
    body, others = _formatted(
        f"mixColor(c0, c1, {share!s}, {{ space: {mixed_in!s}, hue: {way!s} }})",
        to,
        precision,
    )
    return _call(
        ("mixColor", "formatColor"),
        (first, second),
        body,
        (share, mixed_in, way, *others),
        str,
    )  # pyright: ignore[reportReturnType]


def contrast_ratio(first: str | Var[str], second: str | Var[str]) -> NumberVar:
    """Get the WCAG 2 contrast ratio of two colors, from 1 to 21.

    Text needs 4.5 against its background, or 3 when it is large. Alpha
    doesn't count. Round it before showing it, as with ``round(ratio, 2)``:
    the server's and the browser's last digit can differ.

    Args:
        first: Any CSS color.
        second: Another one.

    Returns:
        The ratio, or null when either isn't a color.
    """
    return _call(
        ("contrastRatio",), (first, second), "contrastRatio(c0, c1)", (), float
    )  # pyright: ignore[reportReturnType]


def distance(first: str | Var[str], second: str | Var[str]) -> NumberVar:
    """Get how different two colors look, as their distance in Oklab (ΔEOK).

    About 0.02 is the smallest difference most people notice. Alpha doesn't
    count. Round it before showing it, as a contrast ratio.

    Args:
        first: Any CSS color.
        second: Another one.

    Returns:
        The distance, or null when either isn't a color.
    """
    return _call(
        ("colorDistance",), (first, second), "colorDistance(c0, c1)", (), float
    )  # pyright: ignore[reportReturnType]


def is_color(text: str | Var[str]) -> BooleanVar:
    """Say whether a text is a CSS color.

    Args:
        text: The text.

    Returns:
        Whether it is one.
    """
    value = _js(text)
    return Var(
        f"(parseColor(String({value!s})) !== null)",
        _var_type=bool,
        _var_data=VarData.merge(
            VarData(
                imports={
                    LIBRARY: [ImportVar(tag="parseColor")],
                    UI_SDK_CORE: [ImportVar(tag=None, render=False)],
                }
            ),
            value._get_all_var_data(),
        ),
    ).guess_type()  # pyright: ignore[reportReturnType]
