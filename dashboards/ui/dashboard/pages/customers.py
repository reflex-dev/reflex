"""The customers page: a grid of customer cards with search and a tier filter."""

import reflex as rx
from dashboard import data
from dashboard.layout import page
from dashboard.state import CustomersState

tokens = rx.ui.tokens


def tier_badge(tier: rx.Var) -> rx.Component:
    """A badge colored by the tier of a customer.

    Args:
        tier: The tier.

    Returns:
        The badge.
    """
    return rx.ui.badge(
        rx.icon("award", size=12),
        tier,
        color_scheme=rx.match(tier, *data.TIER_COLORS.items(), "gray"),
        variant="soft",
    )


def customer_card(customer: rx.Var) -> rx.Component:
    """The card of one customer.

    Args:
        customer: The customer.

    Returns:
        The card.
    """
    return rx.ui.card(
        rx.ui.flex(
            rx.ui.flex(
                rx.ui.avatar(
                    fallback=customer.initials, size="4", radius="full", variant="soft"
                ),
                tier_badge(customer.tier),
                justify="between",
                align="start",
            ),
            rx.ui.box(
                rx.ui.heading(customer.name, size="3", as_="h2", trim="start"),
                rx.ui.text(
                    customer.email,
                    size="2",
                    color_scheme="gray",
                    as_="div",
                    style={
                        "overflow": "hidden",
                        "text_overflow": "ellipsis",
                        "white_space": "nowrap",
                    },
                ),
            ),
            rx.ui.separator(size="4"),
            rx.ui.flex(
                rx.ui.box(
                    rx.ui.text(
                        "Lifetime value", size="1", color_scheme="gray", as_="div"
                    ),
                    rx.ui.text(
                        customer.value_label,
                        size="4",
                        weight="bold",
                        as_="div",
                    ),
                ),
                rx.ui.box(
                    rx.ui.text("Orders", size="1", color_scheme="gray", as_="div"),
                    rx.ui.text(customer.orders, size="4", weight="bold", as_="div"),
                    style={"text_align": "right"},
                ),
                justify="between",
            ),
            rx.ui.flex(
                rx.icon("map-pin", size=14),
                rx.ui.text(customer.city, size="1"),
                align="center",
                spacing="1",
                style={"color": tokens.gray[11]},
            ),
            direction="column",
            spacing="3",
        ),
        size="2",
        style={"min_width": "0"},
    )


@page("Customers", "Everyone who has bought from Northwind.")
def customers() -> rx.Component:
    """The customers page.

    Returns:
        The body of the page.
    """
    return rx.ui.flex(
        rx.ui.flex(
            rx.ui.input(
                rx.ui.input.slot(rx.icon("search", size=16)),
                value=CustomersState.search,
                on_change=CustomersState.set_search.debounce(200),
                placeholder="Search by name or email",
                aria_label="Search customers",
                type="search",
                style={"flex": "1", "min_width": "200px", "max_width": "360px"},
            ),
            rx.ui.segmented_control.root(
                *(
                    rx.ui.segmented_control.item(tier, value=tier)
                    for tier in ["All", *data.TIERS]
                ),
                value=CustomersState.tier,
                on_change=CustomersState.set_tier,
                aria_label="Filter by tier",
            ),
            rx.ui.spacer(),
            rx.ui.text(
                CustomersState.shown.length(),
                " customers",
                size="2",
                color_scheme="gray",
            ),
            align="center",
            spacing="3",
            wrap="wrap",
        ),
        rx.cond(
            CustomersState.shown.length() > 0,
            rx.ui.grid(
                rx.foreach(CustomersState.shown, customer_card),
                columns=rx.breakpoints(initial="1", sm="2", lg="3"),
                spacing="4",
            ),
            rx.ui.card(
                rx.ui.flex(
                    rx.icon("user-x", size=28, opacity=0.5),
                    rx.ui.text("No customers match your filters.", color_scheme="gray"),
                    direction="column",
                    align="center",
                    spacing="2",
                    style={"padding": tokens.space[8]},
                ),
            ),
        ),
        direction="column",
        spacing="4",
    )
