"""The customers page: a filterable grid of customer cards."""

import reflex as rx
from reflex.vars import ObjectVar

from dashboard.components import layout, page_header, tier_badge
from dashboard.data import TIERS, Customer
from dashboard.state import CustomersState

t = rx.ui.tokens


def customer_card(customer: ObjectVar[Customer]) -> rx.Component:
    """One customer.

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
            rx.ui.flex(
                rx.ui.heading(customer.name, as_="h2", size="3", weight="medium"),
                rx.ui.text(
                    customer.email,
                    size="2",
                    color_scheme="gray",
                    style={"overflow_wrap": "anywhere"},
                ),
                direction="column",
                spacing="1",
            ),
            rx.ui.separator(size="4"),
            rx.ui.flex(
                rx.ui.flex(
                    rx.ui.text("Lifetime value", size="1", color_scheme="gray"),
                    rx.ui.text(
                        customer.ltv_label,
                        size="3",
                        weight="bold",
                        style={"font_variant_numeric": "tabular-nums"},
                    ),
                    direction="column",
                ),
                rx.ui.flex(
                    rx.ui.text("Orders", size="1", color_scheme="gray"),
                    rx.ui.text(customer.orders, size="3", weight="bold"),
                    direction="column",
                    align="end",
                ),
                justify="between",
            ),
            direction="column",
            spacing="3",
        ),
        size="2",
    )


def customers() -> rx.Component:
    """The customers page.

    Returns:
        The page.
    """
    return layout(
        page_header("Customers", "Everyone who has ordered from Northwind."),
        rx.ui.flex(
            rx.ui.input(
                rx.ui.input.slot(rx.icon("search", size=16, aria_hidden="true")),
                value=CustomersState.search,
                on_change=CustomersState.set_search.debounce(200),
                placeholder="Search by name or email",
                aria_label="Search customers",
                type="search",
                style={"flex": "1", "min_width": "200px", "max_width": "360px"},
            ),
            rx.ui.box(
                rx.ui.segmented_control.root(
                    *[
                        rx.ui.segmented_control.item(tier, value=tier)
                        for tier in ["All", *TIERS]
                    ],
                    value=CustomersState.tier,
                    on_change=CustomersState.set_tier,
                    size="1",
                    aria_label="Filter by tier",
                ),
                # Five tiers are wider than a 375px phone: let the control scroll.
                style={"max_width": "100%", "overflow_x": "auto"},
            ),
            justify="between",
            align="center",
            wrap="wrap",
            spacing="3",
        ),
        rx.ui.text(
            CustomersState.visible.length(),
            " customers",
            size="2",
            color_scheme="gray",
            aria_live="polite",
        ),
        rx.ui.grid(
            rx.foreach(CustomersState.visible, customer_card),
            columns=rx.breakpoints(initial="1", sm="2", lg="3", xl="4"),
            spacing="4",
        ),
        rx.cond(
            CustomersState.visible.length() == 0,
            rx.ui.card(
                rx.ui.flex(
                    rx.icon("user-x", size=28, aria_hidden="true", color=t.gray[9]),
                    rx.ui.text(
                        "No customers match your filters.",
                        size="2",
                        color_scheme="gray",
                    ),
                    direction="column",
                    align="center",
                    spacing="2",
                    style={"padding": t.space[6]},
                ),
            ),
        ),
    )
