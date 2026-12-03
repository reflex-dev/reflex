"""The settings page: profile, notifications and appearance, in tabs."""

import reflex as rx
from dashboard.components import field
from dashboard.layout import CARD_SIZE, layout, page_header
from dashboard.state import SettingsState
from reflex.style import set_color_mode

tokens = rx.ui.tokens
S = SettingsState

TIMEZONES = [
    ("America/Los_Angeles", "Pacific Time (US & Canada)"),
    ("America/Chicago", "Central Time (US & Canada)"),
    ("America/New_York", "Eastern Time (US & Canada)"),
    ("Europe/London", "London"),
    ("Europe/Berlin", "Berlin"),
    ("Asia/Tokyo", "Tokyo"),
]


def section(title: str, description: str, *children: rx.Component) -> rx.Component:
    """A titled group of settings: the title beside the controls on wide screens.

    Args:
        title: The group's heading.
        description: What it is for.
        *children: Its controls.

    Returns:
        The section.
    """
    return rx.ui.grid(
        rx.ui.flex(
            rx.ui.heading(title, as_="h3", size="3"),
            rx.ui.text(description, size="2", color_scheme="gray"),
            direction="column",
            spacing="1",
        ),
        rx.ui.flex(
            *children, direction="column", spacing="4", style={"min_width": "0"}
        ),
        columns=rx.breakpoints(initial="1", md="2"),
        spacing="5",
        style={
            "@media (min-width: 1024px)": {
                "grid_template_columns": "minmax(200px, 1fr) 2fr"
            },
            "padding": f"{tokens.space[5]} 0",
            "border_bottom": f"1px solid {tokens.gray.a[4]}",
        },
    )


def switch_row(label: str, description: str, var: rx.Var, key: str) -> rx.Component:
    """A switch with its label and description.

    Args:
        label: What it turns on.
        description: A line under the label.
        var: The state var it shows.
        key: The field it sets.

    Returns:
        The row.
    """
    control_id = f"setting-{key}"
    return rx.ui.flex(
        rx.ui.flex(
            rx.ui.label(label, html_for=control_id, size="2"),
            rx.ui.text(
                description, size="1", color_scheme="gray", id=f"{control_id}-hint"
            ),
            direction="column",
        ),
        rx.ui.switch(
            id=control_id,
            checked=var,
            on_change=S.set_field(key),
            custom_attrs={"aria-describedby": f"{control_id}-hint"},
        ),
        justify="between",
        align="center",
        spacing="4",
    )


def group_label(text: str, label_id: str) -> rx.Component:
    """The visible name of a radio or checkbox group.

    Args:
        text: The name.
        label_id: The id the group refers to with aria-labelledby.

    Returns:
        The label text.
    """
    return rx.ui.text(text, size="2", weight="medium", id=label_id)


def profile_tab() -> rx.Component:
    """The profile settings.

    Returns:
        The tab's panel content.
    """
    return rx.ui.box(
        section(
            "Personal details",
            "How you appear to your team and on order notes.",
            rx.ui.flex(
                rx.ui.avatar(fallback="JL", size="5", radius="full", variant="solid"),
                rx.ui.flex(
                    rx.ui.text(S.full_name, size="3", weight="bold"),
                    rx.ui.text(S.role, size="2", color_scheme="gray"),
                    direction="column",
                ),
                align="center",
                spacing="4",
            ),
            rx.ui.grid(
                field(
                    "Full name",
                    rx.ui.input(
                        id="setting-name",
                        value=S.full_name,
                        on_change=S.set_field("full_name"),
                        auto_complete="name",
                        custom_attrs={
                            "aria-invalid": rx.cond(S.name_error, "true", "false")
                        },
                    ),
                    "setting-name",
                    S.name_error,
                ),
                field(
                    "Email",
                    rx.ui.input(
                        id="setting-email",
                        type="email",
                        value=S.email,
                        on_change=S.set_field("email"),
                        auto_complete="email",
                        custom_attrs={
                            "aria-invalid": rx.cond(S.email_error, "true", "false")
                        },
                    ),
                    "setting-email",
                    S.email_error,
                ),
                columns=rx.breakpoints(initial="1", xs="2"),
                spacing="4",
            ),
            field(
                "Role",
                rx.ui.input(
                    id="setting-role", value=S.role, on_change=S.set_field("role")
                ),
                "setting-role",
            ),
            field(
                "Bio",
                rx.ui.text_area(
                    id="setting-bio",
                    value=S.bio,
                    on_change=S.set_field("bio"),
                    rows="4",
                    resize="vertical",
                    max_length=280,
                ),
                "setting-bio",
                hint="A sentence or two. Shown on your profile card.",
            ),
        ),
        section(
            "Region",
            "Dates and times in reports use this time zone.",
            field(
                "Time zone",
                rx.ui.select.root(
                    rx.ui.select.trigger(
                        id="setting-timezone", style={"width": "100%"}
                    ),
                    rx.ui.select.content(*[
                        rx.ui.select.item(label, value=value)
                        for value, label in TIMEZONES
                    ]),
                    value=S.timezone,
                    on_change=S.set_field("timezone"),
                ),
                "setting-timezone",
            ),
        ),
    )


def notifications_tab() -> rx.Component:
    """The notification settings.

    Returns:
        The tab's panel content.
    """
    return rx.ui.box(
        section(
            "Email alerts",
            "Choose what lands in your inbox.",
            switch_row(
                "New orders",
                "An email for every order over $500.",
                S.notify_orders,
                "notify_orders",
            ),
            switch_row(
                "Refunds",
                "When a customer is refunded.",
                S.notify_refunds,
                "notify_refunds",
            ),
            switch_row(
                "Weekly digest",
                "A summary of the week, every Monday.",
                S.weekly_digest,
                "weekly_digest",
            ),
        ),
        section(
            "Delivery",
            "Where alerts are sent, and how often summaries go out.",
            rx.ui.flex(
                group_label("Send alerts to", "channels-label"),
                rx.ui.checkbox_group.root(
                    rx.ui.checkbox_group.item("Email", value="email"),
                    rx.ui.checkbox_group.item("SMS", value="sms"),
                    rx.ui.checkbox_group.item("Slack", value="slack"),
                    rx.ui.checkbox_group.item("Push notifications", value="push"),
                    value=S.channels,
                    on_value_change=S.set_field("channels"),
                    custom_attrs={"aria-labelledby": "channels-label"},
                ),
                direction="column",
                spacing="2",
            ),
            rx.ui.flex(
                group_label("Summary frequency", "digest-label"),
                rx.ui.radio_group.root(
                    rx.ui.flex(
                        *[
                            rx.ui.text(
                                rx.ui.flex(
                                    rx.ui.radio_group.item(value=value),
                                    label,
                                    spacing="2",
                                ),
                                as_="label",
                                size="2",
                            )
                            for value, label in [
                                ("realtime", "As it happens"),
                                ("daily", "Daily"),
                                ("weekly", "Weekly"),
                            ]
                        ],
                        direction="column",
                        spacing="2",
                    ),
                    value=S.digest,
                    on_change=S.set_field("digest"),
                    custom_attrs={"aria-labelledby": "digest-label"},
                ),
                direction="column",
                spacing="2",
            ),
        ),
        section(
            "Inventory",
            "Get warned before a product sells out.",
            rx.ui.flex(
                rx.ui.flex(
                    rx.ui.label(
                        "Low-stock threshold", html_for="setting-low-stock", size="2"
                    ),
                    rx.ui.badge(S.low_stock, " units", variant="soft", size="2"),
                    justify="between",
                    align="center",
                ),
                rx.ui.slider(
                    id="setting-low-stock",
                    value=[S.low_stock],
                    on_change=S.set_low_stock,
                    min=0,
                    max=200,
                    step=5,
                    aria_label="Low-stock threshold",
                ),
                rx.ui.text(
                    "Alert when a product has fewer units than this in stock.",
                    size="1",
                    color_scheme="gray",
                ),
                direction="column",
                spacing="3",
            ),
        ),
    )


def theme_choice(value: str, label: str, icon: str) -> rx.Component:
    """One card of the theme choice.

    Args:
        value: The theme.
        label: Its name.
        icon: Its lucide icon.

    Returns:
        The radio card.
    """
    return rx.ui.radio_cards.item(
        rx.ui.flex(rx.icon(icon, size=16), label, align="center", spacing="2"),
        value=value,
    )


def appearance_tab() -> rx.Component:
    """The appearance settings.

    Returns:
        The tab's panel content.
    """
    return rx.ui.box(
        section(
            "Theme",
            "Applied when you save. The sun or moon in the top bar switches it at once.",
            rx.ui.flex(
                group_label("Color mode", "theme-label"),
                rx.ui.radio_cards.root(
                    theme_choice("light", "Light", "sun"),
                    theme_choice("dark", "Dark", "moon"),
                    theme_choice("system", "System", "monitor"),
                    value=S.theme,
                    on_value_change=S.set_field("theme"),
                    columns=rx.breakpoints(initial="1", xs="3"),
                    custom_attrs={"aria-labelledby": "theme-label"},
                ),
                direction="column",
                spacing="2",
            ),
        ),
        section(
            "Layout",
            "How dense tables and lists are.",
            field(
                "Density",
                rx.ui.select.root(
                    rx.ui.select.trigger(id="setting-density", style={"width": "100%"}),
                    rx.ui.select.content(
                        rx.ui.select.item("Comfortable", value="comfortable"),
                        rx.ui.select.item("Compact", value="compact"),
                    ),
                    value=S.density,
                    on_change=S.set_field("density"),
                ),
                "setting-density",
            ),
            switch_row(
                "Reduce motion",
                "Turn off chart and panel animations.",
                S.reduce_motion,
                "reduce_motion",
            ),
        ),
    )


@rx.page(route="/settings", title="Settings · Northwind Ops")
def settings() -> rx.Component:
    """The settings page.

    Returns:
        The page.
    """
    return layout(
        "/settings",
        page_header(
            "Settings", "Manage your profile, alerts and how the console looks."
        ),
        rx.ui.card(
            rx.ui.tabs.root(
                rx.ui.tabs.list(
                    rx.ui.tabs.trigger("Profile", value="profile"),
                    rx.ui.tabs.trigger("Notifications", value="notifications"),
                    rx.ui.tabs.trigger("Appearance", value="appearance"),
                ),
                rx.ui.tabs.content(profile_tab(), value="profile"),
                rx.ui.tabs.content(notifications_tab(), value="notifications"),
                rx.ui.tabs.content(appearance_tab(), value="appearance"),
                default_value="profile",
            ),
            rx.ui.flex(
                rx.ui.text(
                    rx.cond(
                        S.dirty,
                        "You have unsaved changes.",
                        rx.cond(
                            S.saved_at,
                            "All changes saved at " + S.saved_at + ".",
                            "No changes yet.",
                        ),
                    ),
                    size="2",
                    color_scheme="gray",
                    custom_attrs={"aria-live": "polite"},
                ),
                rx.ui.flex(
                    rx.ui.button(
                        "Cancel",
                        variant="soft",
                        color_scheme="gray",
                        on_click=S.cancel,
                        disabled=~S.dirty,
                    ),
                    rx.ui.button(
                        "Save changes",
                        on_click=[S.save, set_color_mode(S.theme.to(str))],
                        disabled=~S.dirty | S.name_error.bool() | S.email_error.bool(),
                    ),
                    spacing="3",
                ),
                justify="between",
                align="center",
                spacing="3",
                wrap="wrap",
                style={"padding_top": tokens.space[4]},
            ),
            size=CARD_SIZE,
        ),
    )
