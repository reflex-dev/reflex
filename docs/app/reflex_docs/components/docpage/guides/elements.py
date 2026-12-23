"""Reusable illustrations, asides, and links for the documentation guides."""

import reflex as rx
import reflex_components_internal as ui

from reflex_docs.components.docpage.platform import platform_screenshot

_CALLOUT_ICONS = {
    "tip": "lightbulb",
    "success": "circle-check",
    "note": "info",
    "warning": "triangle-alert",
}


def callout(kind: str, title: str, *children: str | rx.Component) -> rx.Component:
    """Highlight a tip, success check, note, or warning alongside the instructions."""
    return rx.el.aside(
        rx.icon(
            _CALLOUT_ICONS[kind],
            size=18,
            aria_hidden=True,
        ),
        rx.el.div(
            rx.el.div(
                rx.el.span(f"{kind.capitalize()}. ", class_name="sr-only"),
                title,
                class_name="docs-aside-title",
            ),
            rx.el.div(*children, class_name="docs-aside-body"),
        ),
        custom_attrs={"data-kind": kind},
        class_name="docs-aside",
    )


def frame(name: str, alt: str, caption: str, max_width: int = 960) -> rx.Component:
    """Pair a local platform screenshot with a visible caption."""
    return rx.el.figure(
        platform_screenshot(name, alt, max_width),
        rx.el.figcaption(caption),
        class_name="docs-figure",
    )


def guide_card(title: str, description: str, href: str, icon: str) -> rx.Component:
    """Link to a related guide with a short description of the next task."""
    return rx.el.a(
        rx.icon(icon, size=20, stroke_width=1.6, aria_hidden=True),
        rx.el.div(
            title,
            rx.icon("arrow-right", size=16, stroke_width=1.6, aria_hidden=True),
        ),
        rx.el.span(description),
        href=href,
        aria_label=title,
        class_name="docs-link-card",
    )


def guide_link(title: str, description: str, href: str) -> rx.Component:
    """Link to a next step in a list of rows.

    Args:
        title: The name of the page.
        description: What the page covers.
        href: The page's route.

    Returns:
        The linked row.
    """
    return rx.el.a(
        rx.el.span(
            rx.el.span(title, class_name="docs-link-row-title"),
            rx.el.span(description),
        ),
        rx.icon("arrow-right", size=16, stroke_width=1.6, aria_hidden=True),
        href=href,
        aria_label=title,
        class_name="docs-link-row",
    )


def badge(label: str) -> rx.Component:
    """Mark a short attribute such as the required plan."""
    return rx.el.span(label, class_name="docs-badge")


def tooltip(label: str | rx.Component, content: str) -> rx.Component:
    """Explain a term or badge on hover or keyboard focus."""
    return ui.tooltip(
        trigger=rx.el.button(label, type="button", class_name="docs-term"),
        content=rx.el.span(content, class_name="block max-w-64 text-sm font-normal"),
        side="top",
    )
