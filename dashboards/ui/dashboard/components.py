"""Small pieces the pages share."""

import reflex as rx

STATUS_COLORS = {
    "Paid": "green",
    "Pending": "amber",
    "Refunded": "gray",
    "Failed": "red",
}
STATUS_ICONS = {
    "Paid": "circle-check",
    "Pending": "clock",
    "Refunded": "undo-2",
    "Failed": "circle-x",
}
TIER_COLORS = {
    "Platinum": "violet",
    "Gold": "amber",
    "Silver": "gray",
    "Bronze": "orange",
}


def _badge_match(
    value: rx.Var, colors: dict[str, str], icons: dict[str, str] | None = None
):
    """A badge whose color follows a value, one literal color per case.

    A literal ``color_scheme`` per case imports one scale each, where a
    ``color_scheme`` bound to state would import all 26.

    Args:
        value: The value the badge shows.
        colors: The color of each value.
        icons: The icon of each value, if any.

    Returns:
        The badge.
    """
    return rx.match(
        value,
        *[
            (
                key,
                rx.ui.badge(
                    *([rx.icon(icons[key], size=12)] if icons else []),
                    key,
                    color_scheme=color,
                    variant="soft",
                    radius="full",
                ),
            )
            for key, color in colors.items()
        ],
        rx.ui.badge(value, variant="soft", radius="full"),
    )


def status_badge(status: rx.Var) -> rx.Component:
    """The badge of an order's status.

    Args:
        status: The status.

    Returns:
        The badge.
    """
    return _badge_match(status, STATUS_COLORS, STATUS_ICONS)


def tier_badge(tier: rx.Var) -> rx.Component:
    """The badge of a customer's tier.

    Args:
        tier: The tier.

    Returns:
        The badge.
    """
    return _badge_match(tier, TIER_COLORS)


def card_header(title: str, subtitle: str, *actions: rx.Component) -> rx.Component:
    """The title row of a card.

    Args:
        title: The card's heading.
        subtitle: A line under it.
        *actions: Controls at its end.

    Returns:
        The header row.
    """
    return rx.ui.flex(
        rx.ui.flex(
            rx.ui.heading(title, as_="h2", size="4"),
            rx.ui.text(subtitle, size="2", color_scheme="gray"),
            direction="column",
            spacing="1",
        ),
        *actions,
        justify="between",
        align="start",
        spacing="3",
    )


def field(
    label: str,
    control: rx.Component,
    control_id: str,
    error: rx.Var | str = "",
    hint: str = "",
) -> rx.Component:
    """A labelled form control with an optional hint and error.

    Args:
        label: The label's text.
        control: The control, whose id is ``control_id``.
        control_id: The id the label names.
        error: The error to show under it, "" for none.
        hint: A hint under the control.

    Returns:
        The field.
    """
    return rx.ui.flex(
        rx.ui.label(label, html_for=control_id, size="2"),
        control,
        rx.cond(
            error,
            rx.ui.text(
                rx.icon("circle-alert", size=14),
                error,
                size="1",
                color_scheme="red",
                id=f"{control_id}-error",
                role="alert",
                style={"display": "flex", "align_items": "center", "gap": "4px"},
            ),
            rx.ui.text(hint, size="1", color_scheme="gray") if hint else rx.fragment(),
        ),
        direction="column",
        spacing="1",
    )
