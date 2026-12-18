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
_FOCUS = (
    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
)


def callout(kind: str, title: str, *children: str | rx.Component) -> rx.Component:
    """Highlight a tip, success check, note, or warning alongside the instructions."""
    return rx.el.aside(
        rx.icon(
            _CALLOUT_ICONS[kind],
            size=17,
            aria_hidden=True,
            class_name="mt-0.5 shrink-0 text-foreground",
        ),
        rx.el.div(
            rx.el.div(
                rx.el.span(f"{kind.capitalize()}. ", class_name="sr-only"),
                title,
                class_name="font-medium text-foreground",
            ),
            rx.el.div(*children, class_name="text-muted-foreground [&>p]:my-0"),
            class_name="min-w-0 space-y-1",
        ),
        class_name="mb-5 flex items-start gap-3 rounded-xl border border-border bg-muted/40 p-4 text-sm leading-5",
    )


def frame(name: str, alt: str, caption: str, max_width: int = 960) -> rx.Component:
    """Pair a local platform screenshot with a visible caption."""
    return rx.el.figure(
        platform_screenshot(name, alt, max_width),
        rx.el.figcaption(
            caption,
            class_name="mt-2 text-center text-sm leading-5 text-muted-foreground",
        ),
        class_name="m-0 mb-6 w-full [&_img]:mb-0",
    )


def guide_card(title: str, description: str, href: str, icon: str) -> rx.Component:
    """Link to a related guide with a short description of the next task."""
    return rx.el.a(
        rx.el.div(
            rx.icon(icon, size=17, aria_hidden=True, class_name="shrink-0"),
            title,
            rx.icon(
                "arrow-right",
                size=15,
                aria_hidden=True,
                class_name="ml-auto shrink-0 text-muted-foreground",
            ),
            class_name="flex items-center gap-2 text-base font-medium text-foreground [overflow-wrap:anywhere]",
        ),
        rx.el.span(description, class_name="text-sm leading-5 text-muted-foreground"),
        href=href,
        aria_label=title,
        class_name="flex min-w-0 flex-col gap-2 rounded-xl border border-border bg-card p-4 no-underline hover:bg-muted "
        + _FOCUS,
    )


def badge(label: str) -> rx.Component:
    """Mark a short attribute such as the required plan."""
    return ui.badge(label, color="gray", variant="soft", size="sm")


def tooltip(label: str | rx.Component, content: str) -> rx.Component:
    """Explain a term or badge on hover or keyboard focus."""
    return ui.tooltip(
        trigger=rx.el.button(
            label,
            type="button",
            class_name="cursor-help rounded-sm underline decoration-dotted underline-offset-4 "
            + _FOCUS,
        ),
        content=rx.el.span(content, class_name="block max-w-64 text-sm font-normal"),
        side="top",
    )
