"""The settings page: profile, notifications and appearance, in tabs."""

import reflex as rx
from dashboard.layout import page
from dashboard.state import SettingsState

tokens = rx.ui.tokens


def row(label: str, hint: str, control: rx.Component, html_id: str | None = None):
    """One setting: its label and hint on the left, its control on the right.

    Args:
        label: The name of the setting.
        hint: What it does.
        control: The control.
        html_id: The id of the control the label is for.

    Returns:
        The setting row.
    """
    return rx.ui.grid(
        rx.ui.box(
            rx.ui.text(
                label,
                as_="label" if html_id else "div",
                html_for=html_id,
                size="2",
                weight="medium",
                id=None if html_id else f"{label.lower().replace(' ', '-')}-label",
            ),
            rx.ui.text(hint, size="1", color_scheme="gray", as_="p"),
        ),
        control,
        columns=rx.breakpoints(initial="1", md="1fr 2fr"),
        spacing="3",
        style={
            "padding": f"{tokens.space[4]} 0",
            "border_top": f"1px solid {tokens.gray.a[4]}",
        },
    )


def switch_row(label: str, hint: str, field: str) -> rx.Component:
    """A setting that is on or off.

    Args:
        label: The name of the setting.
        hint: What it does.
        field: The state var it sets.

    Returns:
        The setting row.
    """
    return rx.ui.flex(
        rx.ui.box(
            rx.ui.text(
                label, as_="label", html_for=f"sw-{field}", size="2", weight="medium"
            ),
            rx.ui.text(hint, size="1", color_scheme="gray", as_="p"),
        ),
        rx.ui.switch(
            id=f"sw-{field}",
            checked=getattr(SettingsState, field),
            on_change=lambda value: SettingsState.set_field(field, value),
        ),
        justify="between",
        align="center",
        spacing="4",
        style={
            "padding": f"{tokens.space[4]} 0",
            "border_top": f"1px solid {tokens.gray.a[4]}",
        },
    )


def text_input(field: str, **props) -> rx.Component:
    """A text input bound to a field of the settings.

    Args:
        field: The state var it edits.
        **props: More props of the input.

    Returns:
        The input.
    """
    return rx.ui.input(
        id=f"in-{field}",
        value=getattr(SettingsState, field),
        on_change=lambda value: SettingsState.set_field(field, value),
        **props,
    )


def profile_tab() -> rx.Component:
    """The profile settings.

    Returns:
        The tab panel's content.
    """
    return rx.ui.box(
        row("Full name", "Shown to your team.", text_input("name"), "in-name"),
        row(
            "Email",
            "Where we send notifications.",
            text_input("email", type="email"),
            "in-email",
        ),
        row(
            "Role",
            "What you do at Northwind.",
            rx.ui.select.root(
                rx.ui.select.trigger(id="in-role", style={"width": "100%"}),
                rx.ui.select.content(
                    *(
                        rx.ui.select.item(r, value=r)
                        for r in [
                            "Operations lead",
                            "Warehouse manager",
                            "Support agent",
                            "Finance",
                        ]
                    )
                ),
                value=SettingsState.role,
                on_change=lambda value: SettingsState.set_field("role", value),
            ),
            "in-role",
        ),
        row(
            "Bio",
            "A sentence or two about you.",
            rx.ui.text_area(
                id="in-bio",
                value=SettingsState.bio,
                on_change=lambda value: SettingsState.set_field("bio", value),
                rows="3",
                resize="vertical",
            ),
            "in-bio",
        ),
    )


def notifications_tab() -> rx.Component:
    """The notification settings.

    Returns:
        The tab panel's content.
    """
    return rx.ui.box(
        switch_row(
            "Email notifications", "Get an email for each alert.", "notify_email"
        ),
        switch_row("Push notifications", "Alerts on your phone.", "notify_push"),
        switch_row("Weekly digest", "A summary every Monday.", "weekly_digest"),
        row(
            "Alert me about",
            "Choose the events that send an alert.",
            rx.ui.checkbox_group.root(
                rx.ui.checkbox_group.item("New orders", value="orders"),
                rx.ui.checkbox_group.item("Refunds", value="refunds"),
                rx.ui.checkbox_group.item("Failed payments", value="failed"),
                rx.ui.checkbox_group.item("Low stock", value="stock"),
                value=SettingsState.topics,
                on_value_change=lambda value: SettingsState.set_field("topics", value),
                aria_labelledby="alert-me-about-label",
            ),
        ),
        row(
            "Low-stock threshold",
            "Alert when a product falls below this many units.",
            rx.ui.flex(
                rx.ui.slider(
                    value=[SettingsState.low_stock],
                    on_change=SettingsState.set_low_stock,
                    min=0,
                    max=100,
                    step=5,
                    aria_label="Low-stock threshold",
                    style={"flex": "1"},
                ),
                rx.ui.badge(
                    SettingsState.low_stock,
                    " units",
                    variant="surface",
                    style={"min_width": "72px", "justify_content": "center"},
                ),
                align="center",
                spacing="4",
            ),
        ),
    )


def appearance_tab() -> rx.Component:
    """The appearance settings.

    Returns:
        The tab panel's content.
    """
    return rx.ui.box(
        row(
            "Theme",
            "Switch between light and dark.",
            rx.ui.flex(
                rx.ui.color_mode.switch(),
                rx.ui.text("Dark mode", size="2"),
                align="center",
                spacing="2",
            ),
        ),
        row(
            "Table density",
            "How much space rows take.",
            rx.ui.radio_group.root(
                rx.ui.flex(
                    *(
                        rx.ui.text(
                            rx.ui.flex(
                                rx.ui.radio_group.item(value=value),
                                label,
                                spacing="2",
                                align="center",
                            ),
                            as_="label",
                            size="2",
                        )
                        for value, label in [
                            ("compact", "Compact"),
                            ("comfortable", "Comfortable"),
                            ("spacious", "Spacious"),
                        ]
                    ),
                    direction="column",
                    spacing="2",
                ),
                value=SettingsState.density,
                on_change=lambda value: SettingsState.set_field("density", value),
                aria_labelledby="table-density-label",
            ),
        ),
        row(
            "Currency",
            "Used for every amount in the dashboard.",
            rx.ui.select.root(
                rx.ui.select.trigger(id="in-currency", style={"width": "100%"}),
                rx.ui.select.content(
                    rx.ui.select.item("US dollar (USD)", value="USD"),
                    rx.ui.select.item("Euro (EUR)", value="EUR"),
                    rx.ui.select.item("British pound (GBP)", value="GBP"),
                    rx.ui.select.item("Japanese yen (JPY)", value="JPY"),
                ),
                value=SettingsState.currency,
                on_change=lambda value: SettingsState.set_field("currency", value),
            ),
            "in-currency",
        ),
    )


@page("Settings", "Manage your profile, alerts and how the dashboard looks.")
def settings() -> rx.Component:
    """The settings page.

    Returns:
        The body of the page.
    """
    return rx.ui.card(
        rx.ui.flex(
            rx.ui.tabs.root(
                rx.ui.tabs.list(
                    rx.ui.tabs.trigger("Profile", value="profile"),
                    rx.ui.tabs.trigger("Notifications", value="notifications"),
                    rx.ui.tabs.trigger("Appearance", value="appearance"),
                ),
                rx.ui.tabs.content(
                    profile_tab(),
                    value="profile",
                    style={"padding_top": tokens.space[2]},
                ),
                rx.ui.tabs.content(
                    notifications_tab(),
                    value="notifications",
                    style={"padding_top": tokens.space[2]},
                ),
                rx.ui.tabs.content(
                    appearance_tab(),
                    value="appearance",
                    style={"padding_top": tokens.space[2]},
                ),
                default_value="profile",
            ),
            rx.cond(
                SettingsState.error != "",
                rx.ui.callout(
                    SettingsState.error, icon="triangle-alert", color_scheme="red"
                ),
            ),
            rx.ui.flex(
                rx.ui.text(
                    rx.cond(
                        SettingsState.dirty,
                        "You have unsaved changes.",
                        rx.cond(
                            SettingsState.saved_at != "",
                            "All changes saved at " + SettingsState.saved_at + ".",
                            "No changes.",
                        ),
                    ),
                    size="2",
                    color_scheme="gray",
                ),
                rx.ui.flex(
                    rx.ui.button(
                        "Cancel",
                        variant="soft",
                        color_scheme="gray",
                        disabled=~SettingsState.dirty,
                        on_click=SettingsState.cancel,
                    ),
                    rx.ui.button(
                        rx.icon("check", size=16),
                        "Save changes",
                        disabled=~SettingsState.dirty,
                        on_click=SettingsState.save,
                    ),
                    spacing="3",
                ),
                justify="between",
                align="center",
                wrap="wrap",
                spacing="3",
                style={
                    "padding_top": tokens.space[4],
                    "border_top": f"1px solid {tokens.gray.a[5]}",
                },
            ),
            direction="column",
            spacing="4",
        ),
        size="3",
        style={"max_width": "880px"},
    )
