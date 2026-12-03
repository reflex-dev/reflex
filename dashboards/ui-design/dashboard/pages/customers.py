"""The customers page: a filterable grid of customer cards."""

import reflex as rx
from reflex.vars import ObjectVar

from .. import data
from ..icons import icon
from ..shell import page
from ..state import CustomersState
from ..theme import KPI_VALUE, ld
from ..widgets import eyebrow

TIER_STYLE = {
    "Gold": (ld("#8A5A00", "#E2B357"), ld("#E2C98C", "#5C4515")),
    "Silver": (ld("#4A5563", "#A7B0BD"), ld("#BAC2CD", "#3A414C")),
    "Bronze": (ld("#7A4A2A", "#D29A72"), ld("#D9B59A", "#5A3A26")),
}


def tier_badge(tier: rx.Var) -> rx.Component:
    """An outlined badge for a customer's tier.

    Args:
        tier: The tier var.

    Returns:
        The badge.
    """

    def one(name: str) -> rx.Component:
        text, line = TIER_STYLE[name]
        return rx.ui.badge(
            name,
            variant="outline",
            size="1",
            style={
                "color": text,
                "box_shadow": "none",
                "border": f"1px solid {line}",
                "background_color": "transparent",
            },
        )

    return rx.match(tier, *[(name, one(name)) for name in TIER_STYLE], one("Bronze"))


def customer_card(customer: ObjectVar) -> rx.Component:
    """One customer.

    Args:
        customer: The customer.

    Returns:
        The card.
    """
    return rx.ui.card(
        rx.ui.flex(
            rx.ui.avatar(
                fallback=customer["initials"].to(str),
                size="4",
                radius="small",
                variant="soft",
                color_scheme="gray",
                style={"font_family": "var(--heading-font-family)"},
            ),
            rx.ui.box(
                rx.ui.heading(
                    customer["name"].to(str), as_="h3", size="3", weight="medium"
                ),
                rx.ui.text(
                    customer["email"].to(str),
                    size="1",
                    style={
                        "color": "var(--muted)",
                        "overflow": "hidden",
                        "text_overflow": "ellipsis",
                        "white_space": "nowrap",
                    },
                ),
                style={"min_width": "0", "flex": "1"},
            ),
            tier_badge(customer["tier"]),
            align="start",
            spacing="3",
        ),
        rx.ui.flex(
            rx.ui.box(
                eyebrow("Lifetime value"),
                rx.ui.text(
                    customer["ltv_label"].to(str),
                    style={**KPI_VALUE, "font_size": "20px", "margin_top": "2px"},
                ),
            ),
            rx.ui.box(
                eyebrow("Orders"),
                rx.ui.text(
                    customer["orders"].to(str),
                    style={
                        **KPI_VALUE,
                        "font_size": "20px",
                        "margin_top": "2px",
                        "text_align": "right",
                    },
                ),
            ),
            justify="between",
            align="end",
            style={
                "margin_top": "16px",
                "padding_top": "12px",
                "border_top": "1px solid var(--line)",
            },
        ),
        size="2",
    )


def customers() -> rx.Component:
    """The customers page.

    Returns:
        The page.
    """
    return page(
        "Customers",
        "Accounts ranked by lifetime value.",
        rx.ui.flex(
            rx.ui.text_field(
                rx.ui.text_field.slot(icon("search", 14), side="left"),
                value=CustomersState.query,
                on_change=CustomersState.set_query,
                placeholder="Search by name or email",
                aria_label="Search customers",
                type="search",
                style={"flex": "1", "min_width": "200px", "max_width": "360px"},
            ),
            rx.ui.segmented_control.root(
                *[
                    rx.ui.segmented_control.item(t, value=t)
                    for t in ["All", *data.TIERS]
                ],
                value=CustomersState.tier,
                on_change=CustomersState.set_tier,
                aria_label="Tier",
            ),
            justify="between",
            align="center",
            wrap="wrap",
            spacing="3",
            style={"margin_bottom": "16px"},
        ),
        rx.ui.text(
            CustomersState.customers.length().to(str) + " customers",
            size="2",
            custom_attrs={"aria-live": "polite"},
            style={"color": "var(--muted)", "margin_bottom": "12px"},
        ),
        rx.ui.grid(
            rx.foreach(CustomersState.customers, customer_card),
            columns=rx.breakpoints(initial="1", xs="2", md="3", lg="4"),
            spacing="4",
        ),
    )
