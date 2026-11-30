"""Fixed-color demo palettes must remain readable independently of the theme."""

import ast
import re
from pathlib import Path

DOCS = Path(__file__).resolve().parents[2]
PYTHON_BLOCK = re.compile(r"^```python[^\n]*\n(.*?)^```", re.DOTALL | re.MULTILINE)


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
    assert len(colors) == 6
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
