"""Fixed-color demo palettes must remain readable independently of the theme."""

import ast
import re
from pathlib import Path

DOCS = Path(__file__).resolve().parents[2]
PYTHON_BLOCK = re.compile(r"^```python[^\n]*\n(.*?)^```", re.DOTALL | re.MULTILINE)
# sRGB values of the CSS named colors the styling guide's demos use.
NAMED_COLORS = {
    "black": "#000000",
    "lightblue": "#ADD8E6",
    "orange": "#FFA500",
    "red": "#FF0000",
}


def _trees(path: str) -> list[ast.Module]:
    """Parse the Python examples in a documentation page.

    Args:
        path: The page, relative to the docs root.

    Returns:
        One syntax tree per Python code block, in page order.
    """
    return [
        ast.parse(block) for block in PYTHON_BLOCK.findall((DOCS / path).read_text())
    ]


def _contrast(first: str, second: str) -> float:
    """Compute the WCAG contrast ratio of two opaque sRGB colors.

    Args:
        first: A color in ``#RRGGBB`` form.
        second: Another color in ``#RRGGBB`` form.

    Returns:
        The ratio of the lighter color's luminance to the darker one's.
    """

    def luminance(color: str) -> float:
        """Compute the WCAG relative luminance of an opaque sRGB color.

        Args:
            color: A color in ``#RRGGBB`` form.

        Returns:
            The luminance, from 0 for black to 1 for white.
        """
        channels = [int(color[index : index + 2], 16) / 255 for index in (1, 3, 5)]
        linear = [
            value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
            for value in channels
        ]
        return sum(
            value * weight
            for value, weight in zip(linear, (0.2126, 0.7152, 0.0722), strict=True)
        )

    light, dark = sorted((luminance(first), luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def test_foreach_swatch_palette_has_normal_text_contrast():
    """Every literal swatch, including nested dictionaries, supports its white label."""
    trees = _trees("library/dynamic-rendering/foreach.md")
    colors = {
        node.value
        for tree in trees
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and re.fullmatch(r"#[0-9A-Fa-f]{6}", node.value)
    }
    assert colors == {
        "#CE2C31",
        "#008573",
        "#3E63DD",
        "#AD5700",
        "#CC4E00",
        "#8E4EC6",
    }
    helper = next(
        node
        for tree in trees
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "color_swatch"
    )
    foregrounds = [
        ast.literal_eval(keyword.value)
        for node in ast.walk(helper)
        if isinstance(node, ast.Call)
        for keyword in node.keywords
        if keyword.arg == "color"
    ]
    assert foregrounds == ["white"]
    assert {
        color: round(_contrast(color, "#FFFFFF"), 2)
        for color in colors
        if _contrast(color, "#FFFFFF") < 4.5
    } == {}


def test_contrast_matches_wcag_reference_values():
    """The helper reproduces the WCAG extremes and a known mid-range pair."""
    assert _contrast("#000000", "#FFFFFF") == 21.0
    assert _contrast("#FFFFFF", "#FFFFFF") == 1.0
    assert round(_contrast("#FF0000", "#000000"), 2) == 5.25


def test_styling_layout_fixed_backgrounds_pin_readable_text():
    """Every named-color box in the styling guide pins black text at 4.5:1 or more."""
    pairs = []
    for tree in _trees("styling/layout.md"):
        calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)]
        for call in sorted(calls, key=lambda node: (node.lineno, node.col_offset)):
            strings = {
                keyword.arg: keyword.value.value
                for keyword in call.keywords
                if isinstance(keyword.value, ast.Constant)
                and isinstance(keyword.value.value, str)
            }
            background = strings.get("bg", strings.get("background_color"))
            # Theme tokens such as var(--gray-3) adapt; named CSS colors do not.
            if background is not None and re.fullmatch(r"[a-z]+", background):
                pairs.append((background, strings.get("color")))
    assert pairs == [
        ("red", "black"),
        ("orange", "black"),
        ("lightblue", "black"),
        ("orange", "black"),
        ("lightblue", "black"),
    ]
    ratios = {
        (background, foreground): round(
            _contrast(NAMED_COLORS[background], NAMED_COLORS[foreground]), 2
        )
        for background, foreground in pairs
    }
    assert ratios == {
        ("red", "black"): 5.25,
        ("orange", "black"): 10.63,
        ("lightblue", "black"): 13.74,
    }
    assert {pair: ratio for pair, ratio in ratios.items() if ratio < 4.5} == {}
