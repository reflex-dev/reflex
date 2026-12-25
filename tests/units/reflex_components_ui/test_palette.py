"""Tests for reflex_components_ui._palette."""

import pytest
from reflex_components_ui._palette import (
    BACKGROUNDS,
    Palette,
    PaletteError,
    _blend,
    _bytes,
    _hex_bytes,
    accent_palette,
    closest_scale,
    gray_palette,
    parse,
    to_hex,
)

# The scales of #d9480f, an orange, against the backgrounds of Radix Themes.
ORANGE_LIGHT = Palette(
    steps=(
        "#fffcfb",
        "#fff8f5",
        "#ffebe5",
        "#ffdcd1",
        "#ffcdbe",
        "#febda9",
        "#f5a992",
        "#eb9074",
        "#d9480f",
        "#c73d00",
        "#ce4002",
        "#5a2a1b",
    ),
    alpha=(
        "#ff400004",
        "#ff4d000a",
        "#ff3b001a",
        "#ff3d002e",
        "#ff3b0041",
        "#fd3c0056",
        "#e836006d",
        "#db34008b",
        "#d73d00f0",
        "#c73d00",
        "#ce3e00fd",
        "#471100e4",
    ),
    contrast="#ffffff",
    surface="#fff6f3cc",
)
ORANGE_DARK = Palette(
    steps=(
        "#160f0d",
        "#1e1512",
        "#38180e",
        "#4d1706",
        "#5d1f0a",
        "#6d2b17",
        "#843c26",
        "#aa4f33",
        "#d9480f",
        "#c83c00",
        "#fd997a",
        "#fad4c8",
    ),
    alpha=(
        "#e6000006",
        "#fe5a240e",
        "#fe3c002a",
        "#fd290041",
        "#fd3c0052",
        "#fe542163",
        "#fd693c7c",
        "#ff7246a4",
        "#fe520fd7",
        "#fe4900c5",
        "#ff9a7bfd",
        "#ffd8ccfa",
    ),
    contrast="#ffffff",
    surface="#2b191380",
)

# The gray of #8b8d98, Radix's own slate 9, which the scale keeps close to.
SLATE_LIGHT = Palette(
    steps=(
        "#fcfcfd",
        "#f9f9fb",
        "#f0f0f3",
        "#e7e8ec",
        "#e0e1e6",
        "#d8d9e0",
        "#cdced6",
        "#b9bbc6",
        "#8b8d98",
        "#81838d",
        "#62636c",
        "#1e1f24",
    ),
    alpha=(
        "#00005503",
        "#00005506",
        "#0000330f",
        "#000b3618",
        "#0009321f",
        "#00073527",
        "#00062e32",
        "#00083046",
        "#00051d74",
        "#0005197e",
        "#0002119d",
        "#000107e1",
    ),
    contrast="#ffffff",
    surface="#ffffffcc",
)
SLATE_DARK = Palette(
    steps=(
        "#111113",
        "#19191b",
        "#222225",
        "#292a2e",
        "#303136",
        "#393a40",
        "#47484f",
        "#5e606a",
        "#6c6e79",
        "#797b86",
        "#b1b3bd",
        "#eeeef0",
    ),
    alpha=(
        "#1111bb03",
        "#cbcbf90b",
        "#d6d6f916",
        "#d1d9f920",
        "#d7ddfd28",
        "#d9defc33",
        "#dee2fd43",
        "#dde3fd60",
        "#e0e4fd70",
        "#e3e7fd7e",
        "#edf0feb9",
        "#fdfdffef",
    ),
    contrast="#ffffff",
    surface="rgba(0, 0, 0, 0.05)",
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("#D9480F", "#d9480f"),
        ("#fa0", "#ffaa00"),
        ("rebeccapurple", "#663399"),
        ("  Navy ", "#000080"),
        ("rgb(217 72 15)", "#d9480f"),
        ("rgb(217, 72, 15)", "#d9480f"),
        ("rgba(217, 72, 15, 1)", "#d9480f"),
        ("rgb(100% 0% 50% / 100%)", "#ff0080"),
        ("hsl(120 100% 25%)", "#008000"),
        ("hsl(0.5turn, 100%, 50%)", "#00ffff"),
        ("oklch(0.6 0.19 40)", "#d84a00"),
        ("oklch(60% 0 0)", "#808080"),
        ("oklab(0.6 0.1 0.1)", "#c3602e"),
    ],
)
def test_parse_reads_the_opaque_colors_known_while_compiling(value: str, expected: str):
    """A hex color, a named color and the color functions of sRGB and OKLab read alike."""
    assert to_hex(parse(value)) == expected


@pytest.mark.parametrize(
    "value",
    [
        "#zzz",
        "#d9480f80",
        "var(--brand)",
        "currentColor",
        "rgb(1 2 3 / 0.5)",
        "lab(50 10 10)",
    ],
)
def test_parse_refuses_a_color_unknown_or_translucent(value: str):
    """A palette is made while compiling, of an opaque color."""
    with pytest.raises(PaletteError) as error:
        parse(value)
    assert str(error.value) == (
        f'"{value}" is no opaque CSS color: a hex color such as "#d9480f", a '
        "named color, or rgb(), hsl(), oklch() or oklab()."
    )


def test_accent_palette_puts_the_color_at_step_9():
    """The accent scale is mixed around the color, which is its step 9, with white text on it."""
    color = parse("#d9480f")
    assert [
        accent_palette(color, parse(background), bool(dark))
        for dark, background in enumerate(BACKGROUNDS)
    ] == [ORANGE_LIGHT, ORANGE_DARK]


def test_gray_palette_is_mixed_from_the_grays():
    """A gray is mixed from the grays alone, its step 9 left where the mix puts it."""
    color = parse("#8b8d98")
    assert [
        gray_palette(color, parse(background), bool(dark))
        for dark, background in enumerate(BACKGROUNDS)
    ] == [SLATE_LIGHT, SLATE_DARK]


@pytest.mark.parametrize(
    "color", ["#d9480f", "#0ea5e9", "rebeccapurple", "#ffe629", "oklch(0.7 0.25 150)"]
)
def test_light_alpha_steps_show_the_steps_over_the_background(color: str):
    """Over white, each translucent step blends to its step, as a browser blends it."""
    palette = accent_palette(parse(color), parse("#ffffff"), False)
    background = _bytes(parse("#ffffff"))
    shown = []
    for alpha in palette.alpha:
        opacity = int(alpha[7:9], 16) / 255 if len(alpha) == 9 else 1.0
        shown.append(
            "#{:02x}{:02x}{:02x}".format(
                *(
                    _blend(channel, opacity, under)
                    for channel, under in zip(
                        _hex_bytes(alpha), background, strict=True
                    )
                )
            )
        )
    assert shown == list(palette.steps)
    assert palette.steps[8] == to_hex(parse(color))


def test_text_on_a_light_step_9_is_a_dark_tint_of_it():
    """Text on a color white is not legible on, by APCA, is a dark tint of the color."""
    yellow = accent_palette(parse("#ffe629"), parse("#ffffff"), False)
    assert (yellow.steps[8], yellow.contrast) == ("#ffe629", "#262209")


def test_a_color_close_to_the_background_keeps_the_mixed_step_9():
    """White on white would be no button: step 9 is the gray the mix has there."""
    light = accent_palette(parse("#ffffff"), parse("#ffffff"), False)
    dark = accent_palette(parse("#ffffff"), parse("#111111"), True)
    assert [(p.steps[8], p.contrast) for p in (light, dark)] == [
        ("#8c8c8c", "#ffffff"),
        ("#ffffff", "#222222"),
    ]


def test_closest_scale_names_the_scale_of_radix_themes_nearest_a_color():
    """The gray that matches a color of the app's own is that of its closest scale."""
    assert [
        closest_scale(parse(color)) for color in ("#d9480f", "#0ea5e9", "#8b8d98")
    ] == [
        "tomato",
        "cyan",
        "slate",
    ]
