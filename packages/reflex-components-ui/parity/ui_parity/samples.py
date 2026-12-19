"""What the matrices of several components render and sweep."""

from __future__ import annotations

import json
from typing import Any

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

import reflex as rx

# Every accent color, for a sweep of `color_scheme`.
ACCENTS: tuple[str, ...] = (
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
    "gold",
    "bronze",
    "gray",
)

# Long enough to wrap over several lines in a frame.
PARAGRAPH = (
    "The quick brown fox jumps over the lazy dog, then naps in the warm afternoon sun."
)

WORDS = ("The", "quick", "brown", "fox", "jumps", "over", "lazy")


def tiles(words: tuple[str, ...] = WORDS) -> list[Any]:
    """Create the children of a layout: boxes with an outline, one per word.

    Args:
        words: The text of each box.

    Returns:
        The boxes, the same elements for both systems.
    """
    return [
        rx.el.div(
            word,
            style={"border": "1px solid currentColor", "padding": "2px 6px"},
        )
        for word in words
    ]


def focused(page: Any) -> str:
    """Read which element of a page has the focus.

    Args:
        page: The page.

    Returns:
        The id of the element.
    """
    return page.evaluate("document.activeElement.id")


# How far apart two lengths an engine computes may be and still be the same:
# well under a device pixel, above what the engines' serialisations differ by.
LENGTH_TOLERANCE = 0.05


def snap_lengths(actual: list[str], expected: list[str]) -> list[str]:
    """Read the lengths among computed values as numbers.

    Each engine serialises a computed length with its own digits, 21.5938px
    in Chromium where Firefox says 21.6px. A length within LENGTH_TOLERANCE
    of the one expected at its place is given as expected; everything else
    stays as read, so comparing the result with what is expected is exact.

    Args:
        actual: The values read, in order.
        expected: The values expected, in the same order.

    Returns:
        The values read, the lengths that match given as expected.
    """
    if len(actual) != len(expected):
        return actual
    return [
        want
        if got.endswith("px")
        and want.endswith("px")
        and _is_number(got[:-2])
        and _is_number(want[:-2])
        and abs(float(got[:-2]) - float(want[:-2])) <= LENGTH_TOLERANCE
        else got
        for got, want in zip(actual, expected, strict=True)
    ]


def _is_number(text: str) -> bool:
    """Say whether a text is a number.

    Args:
        text: The text.

    Returns:
        Whether float() reads it.
    """
    try:
        float(text)
    except ValueError:
        return False
    return True


def wait_for_text(page: Any, element: str, text: str) -> None:
    """Wait until an element of a page holds a text, and say what it held if not.

    Args:
        page: The page.
        element: The id of the element.
        text: Its whole text.
    """
    wait_for_value(
        page,
        f"document.getElementById({json.dumps(element)}).textContent",
        text,
        timeout=30000,
    )


def wait_for_value(
    page: Any, expression: str, expected: Any, timeout: float | None = 5000
) -> None:
    """Wait until a JavaScript expression of a page has a value.

    A step that waits says what it found when the wait ends without it,
    where a timeout alone says nothing of what the component did. The value
    is read before the wait: in Firefox 159 a wait in a page with JavaScript
    disabled never ends, even for a value the page has from the start.

    Args:
        page: The page.
        expression: The expression: what it evaluates to is compared as JSON.
        expected: Its value.
        timeout: How long to wait, in milliseconds, or None for the default
            timeout of the page.

    Raises:
        AssertionError: If the expression does not come to have the value,
            with the value it has.
    """
    if page.evaluate(expression) == expected:
        return
    try:
        page.wait_for_function(
            f"expected => JSON.stringify({expression}) === expected",
            arg=json.dumps(expected, separators=(",", ":"), ensure_ascii=False),
            timeout=timeout,
        )
    except PlaywrightTimeoutError:
        actual = page.evaluate(expression)
        if actual != expected:
            msg = f"{expression} is {actual!r}, not {expected!r}"
            raise AssertionError(msg) from None
