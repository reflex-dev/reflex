"""The customers page."""

import reflex as rx
from reflex.vars import ObjectVar

from ..data import TIERS, Customer
from ..shell import layout
from ..state import CustomersState
from ..ui import BORDER, MUTED, SERIF, label, page_header, panel, segment

TIER_ICONS = {"Platinum": "gem", "Gold": "award", "Silver": "circle-dot"}


def tier_badge(tier: rx.Var[str]) -> rx.Component:
    """A neutral, outlined tier badge.

    Args:
        tier: The customer's tier.

    Returns:
        The badge.
    """
    return rx.badge(
        rx.match(
            tier,
            *[(t, rx.icon(icon, size=11)) for t, icon in TIER_ICONS.items()],
            rx.fragment(),
        ),
        tier,
        variant="outline",
        color_scheme="gray",
        high_contrast=tier == "Platinum",
        style={"box_shadow": f"inset 0 0 0 1px {BORDER}"},
    )


def customer_card(c: ObjectVar[Customer]) -> rx.Component:
    """One customer.

    Args:
        c: The customer.

    Returns:
        The card.
    """
    return panel(
        rx.flex(
            rx.avatar(
                fallback=c.initials,
                size="4",
                radius="small",
                variant="soft",
                color_scheme="gray",
                high_contrast=True,
                style={"font_family": SERIF},
            ),
            rx.box(
                rx.heading(c.name, as_="h2", size="3", weight="medium", truncate=True),
                rx.text(c.company, size="1", color=MUTED, truncate=True),
                min_width="0",
                flex="1",
            ),
            tier_badge(c.tier),
            spacing="3",
            align="start",
        ),
        rx.link(
            rx.icon("mail", size=12),
            c.email,
            href=f"mailto:{c.email}",
            size="1",
            color_scheme="gray",
            underline="hover",
            style={
                "display": "inline-flex",
                "align_items": "center",
                "gap": "6px",
                "margin_top": "12px",
            },
        ),
        rx.grid(
            rx.box(
                label("Lifetime value"),
                rx.text(
                    c.ltv_label,
                    style={
                        "font_family": SERIF,
                        "font_size": "22px",
                        "line_height": "28px",
                        "font_variant_numeric": "tabular-nums lining-nums",
                    },
                ),
            ),
            rx.box(
                label("Orders"),
                rx.text(
                    c.orders,
                    style={
                        "font_family": SERIF,
                        "font_size": "22px",
                        "line_height": "28px",
                        "font_variant_numeric": "tabular-nums lining-nums",
                    },
                ),
            ),
            columns="2",
            gap="12px",
            margin_top="12px",
            padding_top="12px",
            border_top=f"1px solid {BORDER}",
        ),
    )


def customers() -> rx.Component:
    """The customers page.

    Returns:
        The page.
    """
    return layout(
        rx.box(
            page_header(
                "Customers",
                "Accounts ranked by lifetime value.",
            ),
            rx.flex(
                rx.input(
                    rx.input.slot(rx.icon("search", size=14)),
                    value=CustomersState.search,
                    on_change=CustomersState.set_search.debounce(150),
                    placeholder="Search name, company or email",
                    type="search",
                    aria_label="Search customers",
                    width=["100%", "100%", "300px"],
                ),
                rx.segmented_control.root(
                    *[segment(t, t) for t in ["All", *TIERS]],
                    value=CustomersState.tier,
                    on_change=CustomersState.set_tier,
                    aria_label="Filter by tier",
                ),
                rx.spacer(display=["none", "none", "block"]),
                rx.text(
                    CustomersState.visible.length(),
                    " customers",
                    size="1",
                    color=MUTED,
                ),
                spacing="3",
                align="center",
                wrap="wrap",
                margin_bottom="16px",
            ),
            rx.cond(
                CustomersState.visible.length() > 0,
                rx.grid(
                    rx.foreach(CustomersState.visible, customer_card),
                    columns=rx.breakpoints(initial="1", xs="2", lg="3", xl="4"),
                    gap="16px",
                ),
                panel(
                    rx.flex(
                        rx.icon("users", size=20, color=MUTED),
                        rx.text("No customers match.", size="2", color=MUTED),
                        direction="column",
                        align="center",
                        spacing="2",
                        padding="32px 0",
                    ),
                ),
            ),
        ),
        active="/customers",
    )
