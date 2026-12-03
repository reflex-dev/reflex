"""Customers page."""

import reflex as rx

from dashboard.components import TIER_COLORS, page_header, shell, tier_badge
from dashboard.data import Customer
from dashboard.state import CustomersState

ELLIPSIS = {"white_space": "nowrap", "overflow": "hidden", "text_overflow": "ellipsis"}


def _card(c: Customer) -> rx.Component:
    return rx.card(
        rx.flex(
            rx.flex(
                rx.avatar(
                    fallback=c.initials,
                    size="4",
                    radius="full",
                    color_scheme=rx.match(c.tier, *TIER_COLORS.items(), "gray"),
                ),
                rx.box(
                    rx.text(c.name, size="3", weight="bold", as_="div", **ELLIPSIS),
                    rx.text(
                        c.email, size="2", color_scheme="gray", as_="div", **ELLIPSIS
                    ),
                    min_width="0",
                    flex="1",
                ),
                align="center",
                spacing="3",
            ),
            rx.separator(size="4"),
            rx.flex(
                rx.box(
                    rx.text("Lifetime value", size="1", color_scheme="gray", as_="div"),
                    rx.text(c.ltv_label, size="4", weight="bold", as_="div"),
                ),
                tier_badge(c.tier),
                justify="between",
                align="end",
            ),
            rx.flex(
                rx.text(c.orders, " orders", size="1", color_scheme="gray"),
                rx.text("Customer since ", c.since, size="1", color_scheme="gray"),
                justify="between",
            ),
            direction="column",
            spacing="3",
        ),
    )


@shell
def customers() -> rx.Component:
    """The customers page body.

    Returns:
        The page.
    """
    return rx.fragment(
        page_header("Customers", "Everyone who has bought from Northwind."),
        rx.flex(
            rx.input(
                rx.input.slot(rx.icon("search", size=16)),
                placeholder="Search by name or email",
                value=CustomersState.search,
                on_change=CustomersState.set_search,
                aria_label="Search customers",
                width=["100%", "100%", "320px"],
            ),
            rx.box(
                rx.segmented_control.root(
                    *[
                        rx.segmented_control.item(t, value=t)
                        for t in ["All", "Platinum", "Gold", "Silver", "Bronze"]
                    ],
                    value=CustomersState.tier,
                    on_change=CustomersState.set_tier,
                    aria_label="Filter by tier",
                ),
                overflow_x="auto",
                max_width="100%",
            ),
            justify="between",
            spacing="3",
            wrap="wrap",
            width="100%",
        ),
        rx.text(
            CustomersState.count_label,
            size="2",
            color_scheme="gray",
            aria_live="polite",
        ),
        rx.grid(
            rx.foreach(CustomersState.visible, _card),
            columns=rx.breakpoints(initial="1", xs="2", md="3", lg="4"),
            spacing="4",
            width="100%",
        ),
        rx.cond(
            CustomersState.visible.length() == 0,
            rx.callout(
                "No customers match your search.", icon="info", color_scheme="gray"
            ),
        ),
    )
