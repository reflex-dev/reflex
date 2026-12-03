"""The customers page: a searchable grid of customer cards."""

import reflex as rx
from dashboard.components import tier_badge
from dashboard.data import TIERS, Customer
from dashboard.layout import layout, page_header
from dashboard.state import CustomersState

tokens = rx.ui.tokens
TRUNCATE = {"overflow": "hidden", "text_overflow": "ellipsis", "white_space": "nowrap"}


def customer_card(customer: Customer) -> rx.Component:
    """One customer card.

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
                rx.ui.flex(
                    rx.ui.heading(customer.name, as_="h2", size="3", style=TRUNCATE),
                    rx.ui.text(
                        customer.email, size="2", color_scheme="gray", style=TRUNCATE
                    ),
                    rx.ui.text(
                        rx.icon("map-pin", size=12),
                        customer.location,
                        size="1",
                        color_scheme="gray",
                        style={
                            "display": "flex",
                            "align_items": "center",
                            "gap": "4px",
                        },
                    ),
                    direction="column",
                    spacing="1",
                    style={"min_width": "0", "flex": "1"},
                ),
                tier_badge(customer.tier),
                align="start",
                spacing="3",
            ),
            rx.ui.separator(size="4"),
            rx.ui.grid(
                rx.ui.flex(
                    rx.ui.text("Lifetime value", size="1", color_scheme="gray"),
                    rx.ui.text(
                        f"${customer.lifetime_value:,.2f}",
                        size="4",
                        weight="bold",
                        style={"font_variant_numeric": "tabular-nums"},
                    ),
                    direction="column",
                ),
                rx.ui.flex(
                    rx.ui.text("Orders", size="1", color_scheme="gray"),
                    rx.ui.text(customer.orders, size="4", weight="bold"),
                    direction="column",
                ),
                columns="2",
                spacing="3",
            ),
            direction="column",
            spacing="3",
        ),
        size="2",
    )


@rx.page(route="/customers", title="Customers · Northwind Ops")
def customers() -> rx.Component:
    """The customers page.

    Returns:
        The page.
    """
    return layout(
        "/customers",
        page_header("Customers", "Everyone who has ordered, by lifetime value."),
        rx.ui.flex(
            rx.ui.text_field(
                rx.ui.text_field.slot(rx.icon("search", size=16)),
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
                        rx.ui.segmented_control.item(t, value=t)
                        for t in ["All", *TIERS]
                    ],
                    value=CustomersState.tier,
                    on_change=CustomersState.set_tier,
                    aria_label="Filter by tier",
                    size=rx.breakpoints(initial="1", sm="2"),
                ),
                style={"max_width": "100%", "overflow_x": "auto"},
            ),
            align="center",
            spacing="3",
            wrap="wrap",
            justify="between",
        ),
        rx.ui.text(
            CustomersState.filtered.length(),
            " customers",
            size="2",
            color_scheme="gray",
            custom_attrs={"aria-live": "polite"},
        ),
        rx.cond(
            CustomersState.filtered.length() > 0,
            rx.ui.grid(
                rx.foreach(CustomersState.filtered, customer_card),
                columns=rx.breakpoints(initial="1", xs="2", md="3", xl="4"),
                spacing="4",
            ),
            rx.ui.callout(
                "No customers match your search.",
                icon="search-x",
                color_scheme="gray",
                variant="surface",
            ),
        ),
    )
