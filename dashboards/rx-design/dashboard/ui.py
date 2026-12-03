"""Ledger building blocks shared by the pages."""

from typing import Literal

import reflex as rx

# Colors come from the Radix tokens ledger.css sets, so they follow light/dark.
BORDER = "var(--gray-a6)"
HAIRLINE = f"1px solid {BORDER}"
MUTED = "var(--gray-11)"
PANEL = "var(--color-panel-solid)"
ACCENT = "var(--accent-9)"
SERIF = "var(--heading-font-family)"

LABEL_STYLE = {
    "font_size": "11px",
    "font_weight": "600",
    "letter_spacing": "0.08em",
    "text_transform": "uppercase",
    "color": MUTED,
    "line_height": "16px",
}

SR_ONLY = {
    "position": "absolute",
    "width": "1px",
    "height": "1px",
    "overflow": "hidden",
    "clip": "rect(0 0 0 0)",
    "white_space": "nowrap",
}

STATUS_COLORS: dict[str, Literal["grass", "amber", "slate", "red"]] = {
    "Paid": "grass",
    "Pending": "amber",
    "Refunded": "slate",
    "Failed": "red",
}


def label(text: str | rx.Var, **props) -> rx.Component:
    """A small uppercase label.

    Args:
        text: The label's text.
        **props: Extra props of the text.

    Returns:
        The label.
    """
    return rx.text(text, as_="div", style=LABEL_STYLE, **props)


def field_label(text: str, html_for: str, required: bool = False) -> rx.Component:
    """A form control's label.

    Args:
        text: The label's text.
        html_for: The id of the control it labels.
        required: Whether to mark the field as required.

    Returns:
        A label element.
    """
    return rx.el.label(
        text,
        rx.el.span(" *", aria_hidden="true", color=ACCENT) if required else None,
        html_for=html_for,
        style={**LABEL_STYLE, "display": "block", "margin_bottom": "6px"},
    )


def panel(*children, **props) -> rx.Component:
    """A flat card with a hairline border.

    Args:
        *children: The card's content.
        **props: Extra props of the card.

    Returns:
        The card.
    """
    return rx.card(
        *children,
        variant="surface",
        size="2",
        **props,
    )


def panel_header(
    title: str, *right, subtitle: rx.Component | str | None = None
) -> rx.Component:
    """The header row of a panel.

    Args:
        title: The panel's heading.
        *right: Controls aligned to the right.
        subtitle: An optional line under the heading.

    Returns:
        The header.
    """
    return rx.flex(
        rx.box(
            rx.heading(title, as_="h2", size="4", weight="medium"),
            rx.text(subtitle, size="1", color=MUTED) if subtitle is not None else None,
        ),
        *right,
        justify="between",
        align="center",
        spacing="3",
        wrap="wrap",
        margin_bottom="16px",
    )


def status_badge(status: rx.Var[str] | str) -> rx.Component:
    """A muted, outlined status badge.

    Args:
        status: Paid, Pending, Refunded or Failed (a var or a str).

    Returns:
        The badge.
    """
    return rx.match(
        status,
        *[
            (
                name,
                rx.badge(
                    rx.box(
                        width="6px",
                        height="6px",
                        border_radius="1px",
                        background=rx.color(color, 9),
                    ),
                    name,
                    color_scheme="gray" if color == "slate" else color,
                    variant="outline",
                    style={
                        "color": rx.color(color, 11),
                        "box_shadow": f"inset 0 0 0 1px {rx.color(color, 7)}",
                    },
                ),
            )
            for name, color in STATUS_COLORS.items()
        ],
        rx.badge(status, variant="outline", color_scheme="gray"),
    )


def page_header(title: str, subtitle: str, *actions) -> rx.Component:
    """A page's title row.

    Args:
        title: The page's title.
        subtitle: A line under it.
        *actions: Buttons on the right.

    Returns:
        The header.
    """
    return rx.flex(
        rx.box(
            rx.heading(
                title,
                as_="h1",
                size="7",
                weight="regular",
                style={"letter_spacing": "-0.01em"},
            ),
            rx.text(subtitle, size="2", color=MUTED, margin_top="4px"),
        ),
        rx.flex(*actions, spacing="2", align="center"),
        justify="between",
        align="end",
        spacing="3",
        wrap="wrap",
        margin_bottom="24px",
    )


def segment(text: str, value: str) -> rx.Component:
    """A segmented control item whose selected state is ink on signal orange.

    Args:
        text: The item's label.
        value: Its value.

    Returns:
        The item.
    """
    return rx.segmented_control.item(
        text,
        value=value,
        style={"&[data-state='on']": {"color": "var(--accent-contrast)"}},
    )
