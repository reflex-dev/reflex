"""Shared pieces of the documentation homepage."""

from pathlib import Path

import reflex as rx

ARROW = "M5 12H19M13 6L19 12L13 18"
ART_DIR = Path(__file__).with_name("art")


def line_icon(path: str, size: int = 20, class_name: str = "") -> rx.Component:
    """Draw a decorative single-path outline icon in the current text color.

    Args:
        path: SVG path data on a 24 by 24 grid.
        size: Rendered width and height in pixels.
        class_name: Additional classes.

    Returns:
        An SVG hidden from assistive technology.
    """
    return rx.el.svg(
        rx.el.path(d=path),
        view_box="0 0 24 24",
        width=str(size),
        height=str(size),
        fill="none",
        stroke="currentColor",
        stroke_width="1.6",
        stroke_linecap="round",
        stroke_linejoin="round",
        aria_hidden=True,
        class_name=f"shrink-0 {class_name}",
    )


def artwork(name: str, class_name: str = "") -> rx.Component:
    """Inline a trusted local drawing so its colors follow the page theme.

    Args:
        name: File name in the art directory, without its suffix.
        class_name: Additional classes for the wrapper.

    Returns:
        A drawing hidden from assistive technology.
    """
    return rx.html(
        (ART_DIR / f"{name}.svg").read_text(encoding="utf-8"),
        aria_hidden=True,
        class_name=f"dl-art {class_name}",
    )


def arrow_text() -> rx.Component:
    """Render the arrow that follows a link label at the size of its text.

    Returns:
        An arrow hidden from assistive technology.
    """
    return line_icon(ARROW, class_name="dl-arrow")


def text_link(label: str, href: str) -> rx.Component:
    """Render a standalone text link with a trailing arrow.

    Args:
        label: Visible link text.
        href: Documentation route.

    Returns:
        A native navigation link.
    """
    return rx.el.a(label, arrow_text(), to=href, class_name="dl-text-link")


def cover_link(
    label: str, href: str, arrow: rx.Component | None = None
) -> rx.Component:
    """Render a card title link whose click area covers the whole card.

    Args:
        label: Visible link text, also its accessible name.
        href: Documentation route.
        arrow: Optional decorative arrow after the label.

    Returns:
        A native navigation link for a card with the dl-cover class.
    """
    return rx.el.a(
        label,
        *([arrow] if arrow is not None else []),
        to=href,
        class_name="dl-cover-link",
    )


def section(*children: rx.Component, class_name: str = "") -> rx.Component:
    """Render a homepage section between the page rails and corner marks.

    Args:
        children: Section content.
        class_name: Additional classes.

    Returns:
        A section with its divider.
    """
    return rx.el.section(
        *children, class_name=f"dl-section dl-divider {class_name}".strip()
    )
