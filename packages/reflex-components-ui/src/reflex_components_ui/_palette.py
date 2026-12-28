"""The scales of an app's own color, made as Radix makes a custom palette.

Radix's palette tool (radix-ui.com/colors/custom) makes the twelve steps of a
scale, and their translucent steps, from any color: it mixes the two scales of
Radix Themes closest to the color, gives the mix the hue and the chroma of the
color, eases its lightness from the background of the page, and puts the color
itself at step 9. This module does the same, in python, while the app
compiles, so that the result is the same at every build and no script runs in
the browser.

A color is held as OKLCH, ``(lightness, chroma, hue)``, the hue NaN for a gray.
The scales are mixed in OKLab, and the step a color is closest to is the one
at the shortest distance in OKLab.
"""

from __future__ import annotations

import functools
import math
import operator
import re
from collections.abc import Callable, Sequence
from typing import NamedTuple

from reflex_components_ui._radix_tokens import SCALES

Oklch = tuple[float, float, float]

# The scales of Radix Themes a palette is mixed from, as Radix's tool has them.
GRAYS = ("gray", "mauve", "slate", "sage", "olive", "sand")
_ACCENTS = (
    "tomato",
    "red",
    "ruby",
    "crimson",
    "pink",
    "plum",
    "purple",
    "violet",
    "iris",
    "indigo",
    "blue",
    "cyan",
    "teal",
    "jade",
    "green",
    "grass",
    "brown",
    "orange",
    "sky",
    "mint",
    "lime",
    "yellow",
    "amber",
)

# The background of the page that Radix Themes has in each appearance.
BACKGROUNDS = ("#ffffff", "#111111")

# How the lightness of a scale eases from the background: a cubic Bézier.
_LIGHT_EASING = (0.0, 2.0, 0.0, 2.0)
_DARK_EASING = (1.0, 0.0, 1.0, 0.0)

# The named colors of CSS, by name.
NAMED_COLORS: dict[str, str] = {
    "aliceblue": "f0f8ff",
    "antiquewhite": "faebd7",
    "aqua": "00ffff",
    "aquamarine": "7fffd4",
    "azure": "f0ffff",
    "beige": "f5f5dc",
    "bisque": "ffe4c4",
    "black": "000000",
    "blanchedalmond": "ffebcd",
    "blue": "0000ff",
    "blueviolet": "8a2be2",
    "brown": "a52a2a",
    "burlywood": "deb887",
    "cadetblue": "5f9ea0",
    "chartreuse": "7fff00",
    "chocolate": "d2691e",
    "coral": "ff7f50",
    "cornflowerblue": "6495ed",
    "cornsilk": "fff8dc",
    "crimson": "dc143c",
    "cyan": "00ffff",
    "darkblue": "00008b",
    "darkcyan": "008b8b",
    "darkgoldenrod": "b8860b",
    "darkgray": "a9a9a9",
    "darkgreen": "006400",
    "darkgrey": "a9a9a9",
    "darkkhaki": "bdb76b",
    "darkmagenta": "8b008b",
    "darkolivegreen": "556b2f",
    "darkorange": "ff8c00",
    "darkorchid": "9932cc",
    "darkred": "8b0000",
    "darksalmon": "e9967a",
    "darkseagreen": "8fbc8f",
    "darkslateblue": "483d8b",
    "darkslategray": "2f4f4f",
    "darkslategrey": "2f4f4f",
    "darkturquoise": "00ced1",
    "darkviolet": "9400d3",
    "deeppink": "ff1493",
    "deepskyblue": "00bfff",
    "dimgray": "696969",
    "dimgrey": "696969",
    "dodgerblue": "1e90ff",
    "firebrick": "b22222",
    "floralwhite": "fffaf0",
    "forestgreen": "228b22",
    "fuchsia": "ff00ff",
    "gainsboro": "dcdcdc",
    "ghostwhite": "f8f8ff",
    "gold": "ffd700",
    "goldenrod": "daa520",
    "gray": "808080",
    "green": "008000",
    "greenyellow": "adff2f",
    "grey": "808080",
    "honeydew": "f0fff0",
    "hotpink": "ff69b4",
    "indianred": "cd5c5c",
    "indigo": "4b0082",
    "ivory": "fffff0",
    "khaki": "f0e68c",
    "lavender": "e6e6fa",
    "lavenderblush": "fff0f5",
    "lawngreen": "7cfc00",
    "lemonchiffon": "fffacd",
    "lightblue": "add8e6",
    "lightcoral": "f08080",
    "lightcyan": "e0ffff",
    "lightgoldenrodyellow": "fafad2",
    "lightgray": "d3d3d3",
    "lightgreen": "90ee90",
    "lightgrey": "d3d3d3",
    "lightpink": "ffb6c1",
    "lightsalmon": "ffa07a",
    "lightseagreen": "20b2aa",
    "lightskyblue": "87cefa",
    "lightslategray": "778899",
    "lightslategrey": "778899",
    "lightsteelblue": "b0c4de",
    "lightyellow": "ffffe0",
    "lime": "00ff00",
    "limegreen": "32cd32",
    "linen": "faf0e6",
    "magenta": "ff00ff",
    "maroon": "800000",
    "mediumaquamarine": "66cdaa",
    "mediumblue": "0000cd",
    "mediumorchid": "ba55d3",
    "mediumpurple": "9370db",
    "mediumseagreen": "3cb371",
    "mediumslateblue": "7b68ee",
    "mediumspringgreen": "00fa9a",
    "mediumturquoise": "48d1cc",
    "mediumvioletred": "c71585",
    "midnightblue": "191970",
    "mintcream": "f5fffa",
    "mistyrose": "ffe4e1",
    "moccasin": "ffe4b5",
    "navajowhite": "ffdead",
    "navy": "000080",
    "oldlace": "fdf5e6",
    "olive": "808000",
    "olivedrab": "6b8e23",
    "orange": "ffa500",
    "orangered": "ff4500",
    "orchid": "da70d6",
    "palegoldenrod": "eee8aa",
    "palegreen": "98fb98",
    "paleturquoise": "afeeee",
    "palevioletred": "db7093",
    "papayawhip": "ffefd5",
    "peachpuff": "ffdab9",
    "peru": "cd853f",
    "pink": "ffc0cb",
    "plum": "dda0dd",
    "powderblue": "b0e0e6",
    "purple": "800080",
    "rebeccapurple": "663399",
    "red": "ff0000",
    "rosybrown": "bc8f8f",
    "royalblue": "4169e1",
    "saddlebrown": "8b4513",
    "salmon": "fa8072",
    "sandybrown": "f4a460",
    "seagreen": "2e8b57",
    "seashell": "fff5ee",
    "sienna": "a0522d",
    "silver": "c0c0c0",
    "skyblue": "87ceeb",
    "slateblue": "6a5acd",
    "slategray": "708090",
    "slategrey": "708090",
    "snow": "fffafa",
    "springgreen": "00ff7f",
    "steelblue": "4682b4",
    "tan": "d2b48c",
    "teal": "008080",
    "thistle": "d8bfd8",
    "tomato": "ff6347",
    "turquoise": "40e0d0",
    "violet": "ee82ee",
    "wheat": "f5deb3",
    "white": "ffffff",
    "whitesmoke": "f5f5f5",
    "yellow": "ffff00",
    "yellowgreen": "9acd32",
}

# The colors a palette is made from, which are known while the app compiles.
COLOR_FORMS = (
    'a hex color such as "#d9480f", a named color, or rgb(), hsl(), oklch() or oklab()'
)

_HEX = re.compile(r"#([0-9a-f]{3}|[0-9a-f]{6})")
_FUNCTION = re.compile(r"(rgba?|hsla?|oklch|oklab)\(\s*([^()]*?)\s*\)")
_NUMBER = r"[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?"
_PART = re.compile(rf"({_NUMBER})(%|deg|turn|rad|grad)?|none")


class PaletteError(ValueError):
    """A color a palette cannot be made from."""


class Palette(NamedTuple):
    """A scale of one appearance, as Radix Themes defines one.

    Attributes:
        steps: Steps 1 to 12, as hex colors.
        alpha: The translucent steps 1 to 12, as hex colors with an alpha,
            which look the same as the steps over the background.
        contrast: The color of text on step 9.
        surface: The color of a surface tinted with the scale.
    """

    steps: tuple[str, ...]
    alpha: tuple[str, ...]
    contrast: str
    surface: str


def _srgb_to_linear(channel: float) -> float:
    """Undo the transfer function of sRGB.

    Args:
        channel: A channel of a color, from 0 to 1.

    Returns:
        The channel in linear light.
    """
    sign = -1.0 if channel < 0 else 1.0
    channel = abs(channel)
    if channel <= 0.04045:
        return sign * channel / 12.92
    return sign * ((channel + 0.055) / 1.055) ** 2.4


def _linear_to_srgb(channel: float) -> float:
    """Apply the transfer function of sRGB.

    Args:
        channel: A channel of a color in linear light.

    Returns:
        The channel as sRGB stores it.
    """
    sign = -1.0 if channel < 0 else 1.0
    channel = abs(channel)
    if channel <= 0.0031308:
        return sign * channel * 12.92
    return sign * (1.055 * channel ** (1 / 2.4) - 0.055)


# From linear sRGB to the cone responses of OKLab, and from their cube roots
# to OKLab, as Björn Ottosson defines it.
_TO_LMS = (
    (0.4122214708, 0.5363325363, 0.0514459929),
    (0.2119034982, 0.6806995451, 0.1073969566),
    (0.0883024619, 0.2817188376, 0.6299787005),
)
_TO_OKLAB = (
    (0.2104542553, 0.7936177850, -0.0040720468),
    (1.9779984951, -2.4285922050, 0.4505937099),
    (0.0259040371, 0.7827717662, -0.8086757660),
)

Matrix = tuple[tuple[float, float, float], ...]


def _apply(matrix: Matrix, vector: Sequence[float]) -> tuple[float, float, float]:
    """Multiply a vector by a 3 by 3 matrix.

    Args:
        matrix: The matrix, by rows.
        vector: The vector.

    Returns:
        The product.
    """
    x, y, z = vector
    first, second, third = (row[0] * x + row[1] * y + row[2] * z for row in matrix)
    return first, second, third


def _inverse(matrix: Matrix) -> Matrix:
    """Invert a 3 by 3 matrix.

    The inverses Ottosson publishes are rounded: inverting the forward
    matrices exactly brings a color back from OKLab where it was, so that a
    channel of 127.5 rounds as it was written.

    Args:
        matrix: The matrix, by rows.

    Returns:
        Its inverse.
    """
    (a, b, c), (d, e, f), (g, h, i) = matrix
    det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
    return (
        ((e * i - f * h) / det, (c * h - b * i) / det, (b * f - c * e) / det),
        ((f * g - d * i) / det, (a * i - c * g) / det, (c * d - a * f) / det),
        ((d * h - e * g) / det, (b * g - a * h) / det, (a * e - b * d) / det),
    )


_FROM_LMS = _inverse(_TO_LMS)
_FROM_OKLAB = _inverse(_TO_OKLAB)


def _oklab_from_srgb(rgb: Sequence[float]) -> tuple[float, float, float]:
    """Convert sRGB to OKLab.

    Args:
        rgb: The channels, from 0 to 1.

    Returns:
        The lightness and the two axes of OKLab.
    """
    lms = _apply(_TO_LMS, [_srgb_to_linear(channel) for channel in rgb])
    return _apply(_TO_OKLAB, [math.copysign(abs(v) ** (1 / 3), v) for v in lms])


def _srgb_from_oklab(lab: Sequence[float]) -> tuple[float, float, float]:
    """Convert OKLab to sRGB.

    Args:
        lab: The lightness and the two axes of OKLab.

    Returns:
        The channels, from 0 to 1 for a color sRGB holds.
    """
    roots = _apply(_FROM_OKLAB, lab)
    r, g, b = _apply(_FROM_LMS, [value**3 for value in roots])
    return _linear_to_srgb(r), _linear_to_srgb(g), _linear_to_srgb(b)


def _to_oklab(color: Oklch) -> tuple[float, float, float]:
    """Convert OKLCH to OKLab.

    Args:
        color: The color.

    Returns:
        Its lightness and the two axes of OKLab: none for a gray.
    """
    lightness, chroma, hue = color
    if math.isnan(hue):
        return lightness, 0.0, 0.0
    radians = math.radians(hue)
    return lightness, chroma * math.cos(radians), chroma * math.sin(radians)


def _from_oklab(lab: Sequence[float]) -> Oklch:
    """Convert OKLab to OKLCH.

    Args:
        lab: The lightness and the two axes of OKLab.

    Returns:
        The color, with no hue when it is a gray.
    """
    lightness, a, b = lab
    chroma = math.hypot(a, b)
    if chroma < 1e-6:
        return lightness, 0.0, math.nan
    return lightness, chroma, math.degrees(math.atan2(b, a)) % 360


def _from_srgb(rgb: Sequence[float]) -> Oklch:
    """Convert sRGB to OKLCH.

    Args:
        rgb: The channels, from 0 to 1.

    Returns:
        The color.
    """
    return _from_oklab(_oklab_from_srgb(rgb))


def _hex_channels(value: str) -> tuple[float, float, float]:
    """Read a hex color without its alpha.

    Args:
        value: Three or six hex digits after the ``#``.

    Returns:
        The channels, from 0 to 1.
    """
    digits = value[1:]
    if len(digits) == 3:
        digits = "".join(digit * 2 for digit in digits)
    return tuple(int(digits[index : index + 2], 16) / 255 for index in (0, 2, 4))  # pyright: ignore[reportReturnType]


def _parts(arguments: str) -> list[tuple[float, str]] | None:
    """Split the arguments of a color function into numbers and their units.

    Args:
        arguments: What is between the parentheses.

    Returns:
        Each number with its unit, ``"none"`` as 0, or None when they are not
        three numbers with an optional alpha of 1.
    """
    words = arguments.replace(",", " ").replace("/", " / ").split()
    if "/" in words:
        index = words.index("/")
        alpha, words = words[index + 1 :], words[:index]
        if len(alpha) != 1 or _alpha(alpha[0]) != 1:
            return None
    elif len(words) == 4:
        if _alpha(words[3]) != 1:
            return None
        words = words[:3]
    if len(words) != 3:
        return None
    parts = []
    for word in words:
        match = _PART.fullmatch(word)
        if match is None:
            return None
        parts.append((0.0, "") if word == "none" else (float(match[1]), match[2] or ""))
    return parts


def _alpha(word: str) -> float | None:
    """Read the alpha of a color function.

    Args:
        word: The alpha as written.

    Returns:
        The alpha from 0 to 1, or None when it is not a number.
    """
    match = _PART.fullmatch(word)
    if match is None or match[1] is None:
        return None
    return float(match[1]) / 100 if match[2] == "%" else float(match[1])


def _degrees(value: float, unit: str) -> float:
    """Read a hue in degrees.

    Args:
        value: The number.
        unit: Its unit: none, ``deg``, ``turn``, ``rad`` or ``grad``.

    Returns:
        The hue in degrees.
    """
    return {"turn": 360.0, "rad": 180 / math.pi, "grad": 0.9}.get(unit, 1.0) * value


def _hsl(hue: float, saturation: float, lightness: float) -> tuple[float, ...]:
    """Convert HSL to sRGB.

    Args:
        hue: The hue, in degrees.
        saturation: From 0 to 1.
        lightness: From 0 to 1.

    Returns:
        The channels, from 0 to 1.
    """

    def channel(n: int) -> float:
        """Compute one channel of the color.

        Args:
            n: 0 for red, 8 for green, 4 for blue.

        Returns:
            The channel, from 0 to 1.
        """
        k = (n + hue / 30) % 12
        amount = saturation * min(lightness, 1 - lightness)
        return lightness - amount * max(-1, min(k - 3, 9 - k, 1))

    return channel(0), channel(8), channel(4)


def parse(value: str) -> Oklch:
    """Read a CSS color, known while the app compiles.

    Args:
        value: A hex color, a named color, or ``rgb()``, ``hsl()``,
            ``oklch()`` or ``oklab()``: opaque, as a scale is.

    Returns:
        The color.

    Raises:
        PaletteError: If the value is no such color.
    """
    text = value.strip().lower()
    if text in NAMED_COLORS:
        return _from_srgb(_hex_channels(f"#{NAMED_COLORS[text]}"))
    if _HEX.fullmatch(text):
        return _from_srgb(_hex_channels(text))
    function = _FUNCTION.fullmatch(text)
    parts = None if function is None else _parts(function[2])
    if function is None or parts is None:
        msg = f'"{value}" is no opaque CSS color: {COLOR_FORMS}.'
        raise PaletteError(msg)
    kind = function[1].rstrip("a")
    (first, first_unit), (second, second_unit), (third, third_unit) = parts
    if kind == "rgb":
        return _from_srgb([
            number / 100 if unit == "%" else number / 255 for number, unit in parts
        ])
    if kind == "hsl":
        return _from_srgb(
            _hsl(
                _degrees(first, first_unit),
                second / 100 if second_unit == "%" or second > 1 else second,
                third / 100 if third_unit == "%" or third > 1 else third,
            )
        )
    lightness = first / 100 if first_unit == "%" else first
    if kind == "oklab":
        scale = 0.4 / 100
        return _from_oklab((
            lightness,
            second * scale if second_unit == "%" else second,
            third * scale if third_unit == "%" else third,
        ))
    chroma = second * 0.4 / 100 if second_unit == "%" else second
    if chroma <= 0:
        return lightness, 0.0, math.nan
    return lightness, chroma, _degrees(third, third_unit) % 360


def _distance(first: Oklch, second: Oklch) -> float:
    """Measure how far apart two colors look: their distance in OKLab.

    Args:
        first: A color.
        second: Another.

    Returns:
        The distance.
    """
    return math.dist(_to_oklab(first), _to_oklab(second))


def _in_gamut(rgb: Sequence[float]) -> bool:
    """Tell whether sRGB holds a color.

    Args:
        rgb: Its channels.

    Returns:
        Whether every channel is from 0 to 1, give or take a rounding.
    """
    return all(-1e-6 <= channel <= 1 + 1e-6 for channel in rgb)


def _clip(rgb: Sequence[float]) -> tuple[float, ...]:
    """Clip the channels of a color to sRGB.

    Args:
        rgb: The channels.

    Returns:
        Each from 0 to 1.
    """
    return tuple(min(1.0, max(0.0, channel)) for channel in rgb)


def _srgb(color: Oklch) -> tuple[float, ...]:
    """Map a color into sRGB, as CSS Color 4 does.

    Its chroma is reduced until it is in sRGB, or until clipping it changes
    it by less than can be seen.

    Args:
        color: The color.

    Returns:
        The channels of the color sRGB shows for it.
    """
    rgb = _srgb_from_oklab(_to_oklab(color))
    if _in_gamut(rgb):
        return _clip(rgb)
    lightness, chroma, hue = color
    if lightness >= 1:
        return (1.0, 1.0, 1.0)
    if lightness <= 0:
        return (0.0, 0.0, 0.0)
    low, high = 0.0, chroma
    clipped = _clip(rgb)
    while high - low > 0.0001:
        middle = (low + high) / 2
        candidate = _srgb_from_oklab(_to_oklab((lightness, middle, hue)))
        if _in_gamut(candidate):
            low = middle
            continue
        clipped = _clip(candidate)
        if _distance(_from_srgb(clipped), (lightness, middle, hue)) < 0.02:
            return clipped
        high = middle
    return clipped


def _bytes(color: Oklch) -> tuple[int, int, int]:
    """Get the channels of a color in sRGB, as a hex color holds them.

    Args:
        color: The color.

    Returns:
        Each channel, from 0 to 255.
    """
    # Half up, as a browser rounds, past what a round trip through OKLab
    # leaves of 127.5 in the last bits.
    r, g, b = (math.floor(channel * 255 + 0.5 + 1e-9) for channel in _srgb(color))
    return r, g, b


def to_hex(color: Oklch) -> str:
    """Write a color as hex, in sRGB.

    Args:
        color: The color.

    Returns:
        The hex color, with six digits.
    """
    return "#{:02x}{:02x}{:02x}".format(*_bytes(color))


@functools.cache
def _scale(name: str, dark: bool) -> tuple[Oklch, ...]:
    """Read the steps of a scale of Radix Themes.

    Args:
        name: The scale.
        dark: Whether its dark steps are read.

    Returns:
        Steps 1 to 12.
    """
    return tuple(
        _from_srgb(_hex_channels(step)) for step in SCALES[name][1 if dark else 0]
    )


def _bezier(x1: float, y1: float, x2: float, y2: float) -> Callable[[float], float]:
    """Make the easing of a cubic Bézier curve from (0, 0) to (1, 1).

    Args:
        x1: The first control point.
        y1: The first control point.
        x2: The second control point.
        y2: The second control point.

    Returns:
        The progress the curve has at a time from 0 to 1.
    """

    def at(t: float, first: float, second: float) -> float:
        """Evaluate one coordinate of the curve.

        Args:
            t: The parameter of the curve, from 0 to 1.
            first: The coordinate of the first control point.
            second: The coordinate of the second control point.

        Returns:
            The coordinate at ``t``.
        """
        return ((1 - 3 * second + 3 * first) * t + (3 * second - 6 * first)) * t * t + (
            3 * first * t
        )

    def ease(x: float) -> float:
        """Find the progress of the curve at a time, by bisection.

        Args:
            x: The time, from 0 to 1.

        Returns:
            The progress.
        """
        if x1 == y1 and x2 == y2:
            return x
        low, high = 0.0, 1.0
        t = x
        for _ in range(60):
            t = (low + high) / 2
            if at(t, x1, x2) < x:
                low = t
            else:
                high = t
        return at(t, y1, y2)

    return ease


def _transpose(
    to: float, lightness: Sequence[float], curve: Sequence[float]
) -> list[float]:
    """Move the start of a progression of lightness, easing the rest after it.

    Args:
        to: Where the progression is to start.
        lightness: The progression.
        curve: How much each step moves: all of it at the start, none at the
            end.

    Returns:
        The progression moved.
    """
    ease = _bezier(*curve)
    last = len(lightness) - 1
    difference = lightness[0] - to
    return [
        value - difference * ease(1 - index / last)
        for index, value in enumerate(lightness)
    ]


def _closest_scales(
    source: Oklch, names: Sequence[str], dark: bool
) -> list[tuple[str, Oklch, float]]:
    """Rank the scales by how close their closest step is to a color.

    Args:
        source: The color.
        names: The scales.
        dark: Whether the dark steps are compared.

    Returns:
        Each scale, with its closest step and the step's distance, the closest
        first.
    """
    closest = []
    for name in names:
        step = min(_scale(name, dark), key=lambda color: _distance(source, color))
        closest.append((name, step, _distance(source, step)))
    closest.sort(key=operator.itemgetter(2))
    return closest


def _mix(first: Oklch, second: Oklch, amount: float) -> Oklch:
    """Mix two colors in OKLab.

    Args:
        first: A color.
        second: Another.
        amount: How much of the second: 0 is the first, 1 the second.

    Returns:
        The mix.
    """
    a, b = _to_oklab(first), _to_oklab(second)
    return _from_oklab([x + (y - x) * amount for x, y in zip(a, b, strict=True)])


def _scale_from_color(
    source: Oklch, names: Sequence[str], background: Oklch, dark: bool
) -> list[Oklch]:
    """Make the twelve steps of a scale around a color.

    Args:
        source: The color.
        names: The scales of Radix Themes to mix it from.
        background: The background of the page.
        dark: Whether the scale is for the dark appearance.

    Returns:
        Steps 1 to 12.
    """
    closest = _closest_scales(source, names, dark)
    # A gray is mixed with a gray only when the color is closest to one.
    if not all(name in GRAYS for name, _, _ in closest) and closest[0][0] in GRAYS:
        closest = [closest[0], *(item for item in closest[1:] if item[0] not in GRAYS)]
    (name_a, color_a, b), (name_b, color_b, a) = closest[0], closest[1]
    # The mix is weighed by where the color falls between the two closest
    # steps, from the angles of the triangle the three of them make.
    c = _distance(color_a, color_b)
    ratio = 0.0
    if a > 0 and b > 0 and c > 0:
        cos_a = max(-1.0, min(1.0, (b**2 + c**2 - a**2) / (2 * b * c)))
        cos_b = max(-1.0, min(1.0, (a**2 + c**2 - b**2) / (2 * a * c)))
        sin_a, sin_b = math.sqrt(1 - cos_a**2), math.sqrt(1 - cos_b**2)
        if sin_a > 0 and sin_b > 0 and cos_b != 0:
            ratio = max(0.0, (cos_a / sin_a) / (cos_b / sin_b)) * 0.5
    scale = [
        _mix(first, second, ratio)
        for first, second in zip(
            _scale(name_a, dark), _scale(name_b, dark), strict=True
        )
    ]
    base = min(scale, key=lambda color: _distance(source, color))
    ratio_c = source[1] / base[1] if base[1] > 0 else 0.0
    scale = [
        (lightness, min(source[1] * 1.5, chroma * ratio_c), source[2])
        for lightness, chroma, _ in scale
    ]
    background_l = max(0.0, min(1.0, background[0]))
    lightness = [color[0] for color in scale]
    if not dark:
        moved = _transpose(background_l, [1.0, *lightness], _LIGHT_EASING)[1:]
    else:
        ease = list(_DARK_EASING)
        ratio_l = background_l / scale[0][0]
        if ratio_l > 1:
            # A background lighter than step 1 moves the dark steps less.
            most = 1.5
            meta = (ratio_l - 1) * (most / (most - 1))
            ease = [0.0 if ratio_l > most else max(0.0, e * (1 - meta)) for e in ease]
        moved = _transpose(background[0], lightness, ease)
    return [
        (value, color[1], color[2]) for value, color in zip(moved, scale, strict=True)
    ]


def _apca(text: Oklch, background: Oklch) -> float:
    """Measure the contrast of text on a background, as APCA does.

    Args:
        text: The color of the text.
        background: The color of the background.

    Returns:
        The lightness contrast, from about -108 to 106.
    """

    def luminance(color: Oklch) -> float:
        """Compute the screen luminance APCA uses.

        Args:
            color: The color.

        Returns:
            Its luminance, from 0 to 1.
        """
        r, g, b = _srgb_from_oklab(_to_oklab(color))
        y = sum(
            weight * math.copysign(abs(channel) ** 2.4, channel)
            for weight, channel in zip(
                (0.2126729, 0.7151522, 0.0721750), (r, g, b), strict=True
            )
        )
        return y if y > 0.022 else y + (0.022 - y) ** 1.414

    y_text, y_background = luminance(text), luminance(background)
    if abs(y_background - y_text) < 0.0005:
        return 0.0
    if y_background > y_text:
        s = (y_background**0.56 - y_text**0.57) * 1.14
        return 0.0 if s < 0.1 else (s - 0.027) * 100
    s = (y_background**0.65 - y_text**0.62) * 1.14
    return 0.0 if s > -0.1 else (s + 0.027) * 100


def _text_color(background: Oklch) -> Oklch:
    """Choose the color of text on a step: white, or a dark tint of the step.

    Args:
        background: The step.

    Returns:
        The color of the text.
    """
    white: Oklch = (1.0, 0.0, math.nan)
    if abs(_apca(background, white)) < 40:
        return 0.25, max(0.08 * background[1], 0.04), background[2]
    return white


def _hover(source: Oklch, scale: Sequence[Oklch]) -> Oklch:
    """Make step 10, the color of a solid button under the pointer, from step 9.

    Args:
        source: Step 9.
        scale: The steps, which lend the step their closest chroma and hue.

    Returns:
        Step 10.
    """
    lightness, chroma, hue = source
    shifted = 0.03 / (lightness + 0.1)
    new_l = lightness - shifted if lightness > 0.4 else lightness + shifted
    new_c = chroma * 0.93 if lightness > 0.4 and not math.isnan(hue) else chroma
    hover = (new_l, new_c, hue)
    closest = min(scale, key=lambda color: _distance(hover, color))
    return new_l, closest[1], closest[2]


def _blend(foreground: int, alpha: float, background: int) -> int:
    """Blend one channel the way a browser overlays a translucent color.

    Args:
        foreground: The channel of the translucent color, from 0 to 255.
        alpha: Its alpha.
        background: The channel under it.

    Returns:
        The channel shown.
    """
    return round(background * (1 - alpha)) + round(foreground * alpha)


def _alpha_color(
    target: Sequence[int], background: Sequence[int], alpha: float | None = None
) -> str:
    """Make the translucent color that shows a color over a background.

    Args:
        target: The color to show, each channel from 0 to 255.
        background: The background.
        alpha: The alpha to use, or None for the least that shows the color.

    Returns:
        The translucent color, as hex with an alpha.
    """
    tr, tg, tb = target
    br, bg, bb = background
    # Over a lighter background the color is darker, so the translucent
    # color is black-ish; over a darker one, white-ish.
    desired = 255 if tr > br or tg > bg or tb > bb else 0

    def ratio(t: int, b: int) -> float:
        """Compute the alpha one channel needs over the background.

        Args:
            t: The channel of the target color, from 0 to 255.
            b: The channel of the background.

        Returns:
            The alpha, or 0 where the background already is the extreme.
        """
        return 0.0 if desired == b else (t - b) / (desired - b)

    alphas = (ratio(tr, br), ratio(tg, bg), ratio(tb, bb))
    if alpha is None and alphas[0] == alphas[1] == alphas[2]:
        return _hex_alpha((desired,) * 3, alphas[0])
    highest = alpha if alpha is not None else max(alphas)
    a = min(255, max(0, math.ceil(highest * 255))) / 255
    if a == 0:
        return _hex_alpha((0, 0, 0), 0)
    channels = [
        math.ceil(min(255, max(0, -((b * (1 - a) - t) / a))))
        for t, b in zip(target, background, strict=True)
    ]
    for index, (t, b) in enumerate(zip(target, background, strict=True)):
        blended = _blend(channels[index], a, b)
        if t == blended:
            continue
        if (desired == 0 and t <= b) or (desired == 255 and t >= b):
            channels[index] += 1 if t > blended else -1
    return _hex_alpha(channels, a)


def _hex_alpha(channels: Sequence[int], alpha: float) -> str:
    """Write a translucent color as hex.

    Args:
        channels: Its channels, from 0 to 255.
        alpha: Its alpha, from 0 to 1.

    Returns:
        Eight hex digits after a ``#``, or six for an opaque color.
    """
    color = "#{:02x}{:02x}{:02x}".format(*(min(255, max(0, c)) for c in channels))
    alpha_byte = round(alpha * 255)
    return color if alpha_byte == 255 else f"{color}{alpha_byte:02x}"


def _hex_bytes(value: str) -> tuple[int, int, int]:
    """Read the channels of a hex color.

    Args:
        value: The color, with six digits.

    Returns:
        Each channel, from 0 to 255.
    """
    return int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16)


def accent_palette(color: Oklch, background: Oklch, dark: bool) -> Palette:
    """Make the accent scale of a color, with the color at step 9.

    Args:
        color: The color.
        background: The background of the page.
        dark: Whether the scale is for the dark appearance.

    Returns:
        The scale.
    """
    scale = _scale_from_color(color, (*GRAYS, *_ACCENTS), background, dark)
    if to_hex(color) in ("#000000", "#ffffff"):
        # Pure black or white tints nothing: the scale is the gray's.
        scale = _scale_from_color(color, GRAYS, background, dark)
    # A color close to the background, such as white on white, would make no
    # button: step 9 stays the mixed one.
    step9 = scale[8] if _distance(color, scale[0]) * 100 < 25 else color
    scale[8] = step9
    scale[9] = _hover(step9, scale)
    # Text is no more saturated than the solid steps.
    limit = max(scale[8][1], scale[7][1])
    for index in (10, 11):
        lightness, chroma, hue = scale[index]
        scale[index] = (lightness, min(limit, chroma), hue)
    return _palette(scale, background, dark, to_hex(_text_color(step9)), accent=True)


def gray_palette(color: Oklch, background: Oklch, dark: bool) -> Palette:
    """Make the gray scale of a color.

    Args:
        color: The color the gray is tinted with.
        background: The background of the page.
        dark: Whether the scale is for the dark appearance.

    Returns:
        The scale.
    """
    scale = _scale_from_color(color, GRAYS, background, dark)
    return _palette(scale, background, dark, "#ffffff", accent=False)


def _palette(
    scale: Sequence[Oklch],
    background: Oklch,
    dark: bool,
    contrast: str,
    *,
    accent: bool,
) -> Palette:
    """Write a scale as the colors of its tokens.

    Args:
        scale: Steps 1 to 12.
        background: The background of the page.
        dark: Whether the scale is for the dark appearance.
        contrast: The color of text on step 9.
        accent: Whether the scale is an accent, whose surface is tinted.

    Returns:
        The scale.
    """
    steps = tuple(to_hex(color) for color in scale)
    under = _bytes(background)
    alpha = tuple(_alpha_color(_hex_bytes(step), under) for step in steps)
    if accent:
        surface = _alpha_color(_hex_bytes(steps[1]), under, 0.5 if dark else 0.8)
    else:
        surface = "rgba(0, 0, 0, 0.05)" if dark else "#ffffffcc"
    return Palette(steps, alpha, contrast, surface)


def closest_scale(color: Oklch) -> str:
    """Name the accent scale of Radix Themes closest to a color.

    Args:
        color: The color.

    Returns:
        The scale whose light steps have the step closest to it.
    """
    return _closest_scales(color, (*_ACCENTS, *GRAYS), dark=False)[0][0]
