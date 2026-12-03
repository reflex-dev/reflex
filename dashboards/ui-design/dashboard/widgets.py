"""Pieces shared by several pages."""

import reflex as rx

from .theme import EYEBROW, STATUS_COLORS


def status_badge(status: rx.Var) -> rx.Component:
    """A muted, outlined badge for an order status.

    Args:
        status: The status var.

    Returns:
        The badge.
    """

    def one(name: str) -> rx.Component:
        text, line = STATUS_COLORS[name]
        return rx.ui.badge(
            rx.ui.box(
                style={
                    "width": "6px",
                    "height": "6px",
                    "background_color": "currentColor",
                    "border_radius": "1px",
                }
            ),
            name,
            variant="outline",
            size="1",
            style={
                "color": text,
                "box_shadow": "none",
                "border": f"1px solid {line}",
                "background_color": "transparent",
                "gap": "6px",
                "font_weight": "500",
            },
        )

    return rx.match(
        status,
        *[(name, one(name)) for name in STATUS_COLORS],
        one("Pending"),
    )


def panel(
    title: str, *children: rx.Component, action: rx.Component | None = None, **props
) -> rx.Component:
    """A flat card with a small uppercase title.

    Args:
        title: The card's title.
        *children: Its content.
        action: A control on the title row.
        **props: Extra props for the card.

    Returns:
        The card.
    """
    return rx.ui.card(
        rx.ui.flex(
            rx.ui.heading(title, as_="h2", size="4", weight="medium"),
            action or rx.fragment(),
            justify="between",
            align="center",
            wrap="wrap",
            spacing="2",
            style={"margin_bottom": "16px", "min_height": "32px"},
        ),
        *children,
        size="2",
        **props,
    )


def eyebrow(text: str | rx.Var, **props) -> rx.Component:
    """A small uppercase label.

    Args:
        text: The label.
        **props: Extra props.

    Returns:
        The text.
    """
    return rx.ui.text(text, style=EYEBROW, **props)
