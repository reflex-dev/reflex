"""Tests for reflex_components_ui.color."""

from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import Var
from reflex_base.vars.number import BooleanVar, NumberVar
from reflex_base.vars.sequence import StringVar

import reflex as rx

COLOR = "@ui-sdk/react@0.1.0-beta.17/color"
CORE = ("@ui-sdk/core@0.1.0-beta.17", (ImportVar(tag=None, render=False),))


class ColorState(rx.State):
    """What the colors are bound to."""

    color: str = "#0ea5e9"


BOUND = (
    "reflex___state____state__tests___units___reflex_components_ui___"
    "test_color____color_state.color_rx_state_"
)


def _imports(var: Var, *tags: str) -> None:
    """Check that a Var imports exactly the helpers of UI SDK it calls.

    What a Var bound to state imports to read it is left out.

    Args:
        var: The Var.
        *tags: The helpers, in order.
    """
    var_data = var._get_all_var_data()
    assert var_data is not None
    assert tuple(item for item in var_data.imports if "ui-sdk" in item[0]) == (
        (COLOR, tuple(ImportVar(tag=tag) for tag in tags)),
        CORE,
    )


def test_format():
    """A color is parsed, then written in the format asked for, or null."""
    var = rx.ui.color.format("#0ea5e9", "hsl", precision=3)
    assert isinstance(var, StringVar)
    assert str(var) == (
        '((c0) => (c0 !== null ? formatColor(c0, "hsl", { precision: 3 }) : null))'
        '(parseColor(String("#0ea5e9")))'
    )
    _imports(var, "parseColor", "formatColor")


def test_format_of_a_color_in_state():
    """A color bound to state is formatted in the browser, as it changes."""
    var = rx.ui.color.format(ColorState.color)
    assert str(var) == (
        "((c0) => (c0 !== null ? formatColor(c0, undefined, "
        "{ precision: undefined }) : null))"
        f"(parseColor(String({BOUND})))"
    )
    var_data = var._get_all_var_data()
    assert var_data is not None
    assert var_data.state == ColorState.get_full_name()


def test_convert():
    """A color is converted to a space and written in its syntax."""
    var = rx.ui.color.convert("red", "oklch")
    assert str(var) == (
        '((c0) => (c0 !== null ? formatColor(convertColor(c0, "oklch"), '
        'undefined, { precision: undefined }) : null))(parseColor(String("red")))'
    )
    _imports(var, "parseColor", "convertColor", "formatColor")


def test_to_gamut_and_is_in_gamut():
    """A color is mapped into a gamut, or checked against it."""
    mapped = rx.ui.color.to_gamut("oklch(0.7 0.25 150)", "p3", to="hex")
    inside = rx.ui.color.is_in_gamut("oklch(0.7 0.25 150)")
    assert isinstance(inside, BooleanVar)
    assert (str(mapped), str(inside)) == (
        (
            '((c0) => (c0 !== null ? formatColor(toGamut(c0, "p3"), "hex", '
            "{ precision: undefined }) : null))"
            '(parseColor(String("oklch(0.7 0.25 150)")))'
        ),
        (
            '((c0) => (c0 !== null ? isInGamut(c0, "srgb") : null))'
            '(parseColor(String("oklch(0.7 0.25 150)")))'
        ),
    )
    _imports(mapped, "parseColor", "toGamut", "formatColor")
    _imports(inside, "parseColor", "isInGamut")


def test_mix():
    """Two colors mix with the options of ``color-mix()``, null when either isn't a color."""
    var = rx.ui.color.mix(
        "#2563eb", ColorState.color, 0.25, space="oklch", hue="longer", to="hex"
    )
    assert str(var) == (
        "((c0, c1) => (c0 !== null && c1 !== null ? formatColor(mixColor(c0, c1, "
        '0.25, { space: "oklch", hue: "longer" }), "hex", { precision: undefined }) '
        ': null))(parseColor(String("#2563eb")), '
        f"parseColor(String({BOUND})))"
    )
    _imports(var, "parseColor", "mixColor", "formatColor")


def test_contrast_ratio_and_distance():
    """Two colors compare as numbers, rounded so the server and the browser agree.

    A page renders first on the server, whose JavaScript engine and the
    browser's can differ in a float's last digit: React would then reject the
    page's text. The ratio has two decimals, as WCAG tools report it, and the
    distance four.
    """
    ratio = rx.ui.color.contrast_ratio("#767676", "white")
    apart = rx.ui.color.distance("#767676", "white")
    assert isinstance(ratio, NumberVar)
    assert isinstance(apart, NumberVar)
    assert (str(ratio), str(apart)) == (
        (
            "((c0, c1) => (c0 !== null && c1 !== null ? "
            "Math.round(contrastRatio(c0, c1) * 100) / 100 : null))"
            '(parseColor(String("#767676")), parseColor(String("white")))'
        ),
        (
            "((c0, c1) => (c0 !== null && c1 !== null ? "
            "Math.round(colorDistance(c0, c1) * 10000) / 10000 : null))"
            '(parseColor(String("#767676")), parseColor(String("white")))'
        ),
    )
    _imports(ratio, "parseColor", "contrastRatio")
    _imports(apart, "parseColor", "colorDistance")


def test_is_color():
    """A text is a color when UI SDK parses it."""
    var = rx.ui.color.is_color(ColorState.color)
    assert isinstance(var, BooleanVar)
    assert str(var) == f"(parseColor(String({BOUND})) !== null)"
    _imports(var, "parseColor")
