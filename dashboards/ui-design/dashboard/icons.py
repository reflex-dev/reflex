"""Line icons drawn with rx.el SVG elements (rx.ui ships no icon component)."""

import reflex as rx

# Stroke paths on a 24 by 24 grid.
_PATHS = {
    "overview": ["M3 3h7v9H3z", "M14 3h7v5h-7z", "M14 12h7v9h-7z", "M3 16h7v5H3z"],
    "orders": [
        "M6 2 3 6v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6l-3-4z",
        "M3 6h18",
        "M16 10a4 4 0 0 1-8 0",
    ],
    "customers": [
        "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2",
        "M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z",
        "M22 21v-2a4 4 0 0 0-3-3.87",
        "M16 3.13a4 4 0 0 1 0 7.75",
    ],
    "settings": [
        "M4 21v-7",
        "M4 10V3",
        "M12 21v-9",
        "M12 8V3",
        "M20 21v-5",
        "M20 12V3",
        "M1 14h6",
        "M9 8h6",
        "M17 16h6",
    ],
    "search": ["M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16z", "m21 21-4.3-4.3"],
    "menu": ["M4 6h16", "M4 12h16", "M4 18h16"],
    "more": ["M5 12h.01", "M12 12h.01", "M19 12h.01"],
    "plus": ["M12 5v14", "M5 12h14"],
    "up": ["m18 15-6-6-6 6"],
    "down": ["m6 9 6 6 6-6"],
    "sort": ["m7 15 5 5 5-5", "m7 9 5-5 5 5"],
    "arrow_up": ["M7 17 17 7", "M7 7h10v10"],
    "arrow_down": ["M7 7l10 10", "M17 7v10H7"],
    "chevron": ["m6 9 6 6 6-6"],
    "logo": ["M4 4h16v16H4z", "M4 9h16", "M9 9v11"],
    "check": ["M20 6 9 17l-5-5"],
}


def icon(name: str, size: int = 16, **props) -> rx.Component:
    """Draw a line icon.

    Args:
        name: The icon.
        size: Its width and height in pixels.
        **props: Extra props for the svg element.

    Returns:
        The svg element, hidden from assistive technology.
    """
    return rx.el.svg(
        *[rx.el.path(d=d) for d in _PATHS[name]],
        width=str(size),
        height=str(size),
        view_box="0 0 24 24",
        fill="none",
        stroke="currentColor",
        stroke_width="1.75",
        stroke_linecap="square",
        stroke_linejoin="miter",
        custom_attrs={"aria-hidden": "true", "focusable": "false"},
        style={"flex_shrink": "0", "display": "block"},
        **props,
    )
