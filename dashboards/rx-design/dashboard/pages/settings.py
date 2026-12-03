"""The settings page."""

import reflex as rx

from ..shell import layout
from ..state import SettingsState
from ..ui import BORDER, MUTED, field_label, label, page_header, panel

CHANNEL_OPTIONS = ["Email", "In-app", "SMS", "Slack"]
CURRENCIES = [("USD", "US dollar"), ("EUR", "Euro"), ("GBP", "Pound sterling")]


def section(title: str, description: str, *fields) -> rx.Component:
    """A settings section: a description on the left, fields on the right.

    Args:
        title: The section's title.
        description: What it configures.
        *fields: Its fields.

    Returns:
        The section.
    """
    return rx.grid(
        rx.box(
            rx.heading(title, as_="h3", size="3", weight="medium"),
            rx.text(description, size="1", color=MUTED, margin_top="4px"),
        ),
        rx.flex(*fields, direction="column", gap="16px"),
        columns=rx.breakpoints(initial="1", md="240px 1fr"),
        gap="16px 32px",
        padding="20px 0",
        border_top=f"1px solid {BORDER}",
        style={"&:first-of-type": {"border_top": "none", "padding_top": "4px"}},
    )


def text_field(field: str, title: str, **props) -> rx.Component:
    """A labelled text input bound to a setting.

    Args:
        field: The setting.
        title: Its label.
        **props: Extra props of the input.

    Returns:
        The field.
    """
    return rx.box(
        field_label(title, f"settings-{field}"),
        rx.input(
            id=f"settings-{field}",
            value=getattr(SettingsState, field),
            on_change=SettingsState.set_field(field),
            **props,
        ),
    )


def switch_row(field: str, title: str, hint: str) -> rx.Component:
    """A labelled switch bound to a setting.

    Args:
        field: The setting.
        title: Its label.
        hint: A line under the label.

    Returns:
        The row.
    """
    return rx.flex(
        rx.box(
            rx.el.label(
                title,
                html_for=f"settings-{field}",
                style={"font_size": "14px", "font_weight": "500", "display": "block"},
            ),
            rx.text(hint, size="1", color=MUTED),
        ),
        rx.switch(
            id=f"settings-{field}",
            checked=getattr(SettingsState, field),
            on_change=SettingsState.set_flag(field),
        ),
        justify="between",
        align="center",
        spacing="4",
    )


def profile_tab() -> rx.Component:
    """The profile settings.

    Returns:
        The tab's content.
    """
    return rx.box(
        section(
            "Profile",
            "How you appear to your team in Northwind Ops.",
            rx.grid(
                text_field("name", "Full name", auto_complete="name"),
                text_field("title", "Job title", auto_complete="organization-title"),
                columns=rx.breakpoints(initial="1", sm="2"),
                gap="16px",
            ),
            rx.box(
                text_field(
                    "email",
                    "Email",
                    type="email",
                    auto_complete="email",
                    aria_invalid=SettingsState.email_error != "",
                    aria_describedby="settings-email-error",
                ),
                rx.cond(
                    SettingsState.email_error != "",
                    rx.text(
                        SettingsState.email_error,
                        id="settings-email-error",
                        size="1",
                        color="var(--red-11)",
                        margin_top="4px",
                    ),
                ),
            ),
            rx.box(
                field_label("Bio", "settings-bio"),
                rx.text_area(
                    id="settings-bio",
                    value=SettingsState.bio,
                    on_change=SettingsState.set_field("bio"),
                    rows="4",
                    resize="vertical",
                ),
                rx.text("Shown on order notes you sign.", size="1", color=MUTED),
            ),
        ),
    )


def notifications_tab() -> rx.Component:
    """The notification settings.

    Returns:
        The tab's content.
    """
    return rx.box(
        section(
            "Alerts",
            "What Northwind Ops tells you about.",
            switch_row(
                "order_alerts",
                "Order alerts",
                "Failed and refunded orders, as they happen.",
            ),
            switch_row(
                "weekly_digest", "Weekly digest", "A summary every Monday at 8:00."
            ),
            switch_row(
                "stock_alerts",
                "Low-stock alerts",
                "When a product falls below the threshold.",
            ),
        ),
        section(
            "Channels",
            "Where alerts are delivered.",
            rx.el.fieldset(
                rx.el.legend("Deliver alerts by", style={"display": "none"}),
                rx.grid(
                    *[
                        rx.text(
                            rx.flex(
                                rx.checkbox(
                                    checked=SettingsState.notify_channels.contains(c),
                                    on_change=SettingsState.toggle_channel(c),
                                ),
                                c,
                                spacing="2",
                                align="center",
                            ),
                            as_="label",
                            size="2",
                        )
                        for c in CHANNEL_OPTIONS
                    ],
                    columns=rx.breakpoints(initial="2", sm="4"),
                    gap="12px",
                ),
                aria_label="Deliver alerts by",
                style={"border": "none", "padding": "0", "margin": "0"},
            ),
        ),
    )


def appearance_tab() -> rx.Component:
    """The appearance and inventory settings.

    Returns:
        The tab's content.
    """
    return rx.box(
        section(
            "Display",
            "Density and formatting of tables and figures.",
            rx.box(
                label("Table density", id="density-label", margin_bottom="8px"),
                rx.radio_group.root(
                    rx.flex(
                        *[
                            rx.text(
                                rx.flex(
                                    rx.radio_group.item(value=v),
                                    rx.box(
                                        rx.text(t, size="2", weight="medium"),
                                        rx.text(h, size="1", color=MUTED),
                                    ),
                                    spacing="2",
                                    align="start",
                                ),
                                as_="label",
                            )
                            for v, t, h in (
                                ("compact", "Compact", "36px rows"),
                                ("comfortable", "Comfortable", "44px rows"),
                                ("spacious", "Spacious", "52px rows"),
                            )
                        ],
                        gap="20px",
                        wrap="wrap",
                    ),
                    value=SettingsState.density,
                    on_change=SettingsState.set_field("density"),
                    aria_labelledby="density-label",
                ),
            ),
            rx.box(
                field_label("Currency", "settings-currency"),
                rx.select.root(
                    rx.select.trigger(id="settings-currency", min_width="220px"),
                    rx.select.content(
                        *[
                            rx.select.item(f"{code} · {name}", value=code)
                            for code, name in CURRENCIES
                        ],
                        position="popper",
                        variant="soft",
                    ),
                    value=SettingsState.currency,
                    on_change=SettingsState.set_field("currency"),
                ),
            ),
        ),
        section(
            "Inventory",
            "When a product counts as low on stock.",
            rx.box(
                rx.flex(
                    label("Low-stock threshold", id="low-stock-label"),
                    rx.text(
                        SettingsState.low_stock,
                        " units",
                        size="2",
                        weight="medium",
                        style={"font_variant_numeric": "tabular-nums"},
                    ),
                    justify="between",
                    align="center",
                    margin_bottom="12px",
                ),
                rx.slider(
                    value=[SettingsState.low_stock],
                    on_change=SettingsState.set_low_stock,
                    min=0,
                    max=100,
                    step=5,
                    aria_labelledby="low-stock-label",
                    size="1",
                ),
                rx.flex(
                    rx.text("0", size="1", color=MUTED),
                    rx.text("100", size="1", color=MUTED),
                    justify="between",
                    margin_top="6px",
                ),
            ),
        ),
    )


def settings() -> rx.Component:
    """The settings page.

    Returns:
        The page.
    """
    return layout(
        rx.box(
            page_header(
                "Settings",
                "Your profile, notifications and how the dashboard looks.",
            ),
            panel(
                rx.tabs.root(
                    rx.tabs.list(
                        rx.tabs.trigger("Profile", value="profile"),
                        rx.tabs.trigger("Notifications", value="notifications"),
                        rx.tabs.trigger("Appearance", value="appearance"),
                        size="2",
                    ),
                    rx.tabs.content(profile_tab(), value="profile", padding_top="16px"),
                    rx.tabs.content(
                        notifications_tab(), value="notifications", padding_top="16px"
                    ),
                    rx.tabs.content(
                        appearance_tab(), value="appearance", padding_top="16px"
                    ),
                    default_value="profile",
                ),
                rx.flex(
                    rx.text(
                        rx.cond(
                            SettingsState.dirty,
                            "You have unsaved changes.",
                            SettingsState.saved_at,
                        ),
                        size="1",
                        color=MUTED,
                        aria_live="polite",
                    ),
                    rx.spacer(),
                    rx.button(
                        "Cancel",
                        variant="outline",
                        color_scheme="gray",
                        on_click=SettingsState.cancel,
                        disabled=~SettingsState.dirty,
                    ),
                    rx.button("Save changes", on_click=SettingsState.save),
                    spacing="2",
                    align="center",
                    border_top=f"1px solid {BORDER}",
                    padding_top="16px",
                    margin_top="4px",
                ),
                max_width="880px",
            ),
        ),
        active="/settings",
    )
