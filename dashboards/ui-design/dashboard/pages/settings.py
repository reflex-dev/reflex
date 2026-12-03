"""The settings page: a tabbed form saved into state."""

import reflex as rx

from ..shell import page
from ..state import SettingsState
from ..theme import EYEBROW, HAIRLINE

TIMEZONES = [
    "Europe/Lisbon",
    "Europe/Berlin",
    "America/New_York",
    "America/Los_Angeles",
    "Asia/Tokyo",
]


def label(text: str, html_for: str) -> rx.Component:
    """A small uppercase label for a control.

    Args:
        text: The label.
        html_for: The id of the control.

    Returns:
        The label element.
    """
    return rx.el.label(text, html_for=html_for, style=EYEBROW)


def row(title: str, hint: str, control: rx.Component) -> rx.Component:
    """A settings row: what it is on the left, its control on the right.

    Args:
        title: The setting.
        hint: A line describing it.
        control: The control.

    Returns:
        The row.
    """
    return rx.ui.grid(
        rx.ui.box(
            rx.ui.text(title, size="2", weight="medium"),
            rx.ui.text(
                hint, size="1", style={"color": "var(--muted)", "margin_top": "2px"}
            ),
        ),
        control,
        spacing="3",
        style={
            "grid_template_columns": rx.breakpoints(
                initial="1fr", sm="minmax(0, 1fr) minmax(0, 1.4fr)"
            ),
            "padding": "16px 0",
            "border_top": {"default": HAIRLINE, ":first-child": "none"},
            "align_items": "start",
        },
    )


def switch_row(
    title: str, hint: str, field: str, value: rx.Var[bool] | bool
) -> rx.Component:
    """A row with a labelled switch.

    Args:
        title: The setting, which also names the switch.
        hint: A line describing it.
        field: The state field the switch sets.
        value: The field's var.

    Returns:
        The row.
    """
    switch_id = f"switch-{field}"
    return rx.ui.flex(
        rx.ui.box(
            rx.el.label(
                title,
                html_for=switch_id,
                style={"font_size": "14px", "font_weight": "500"},
            ),
            rx.ui.text(
                hint, size="1", style={"color": "var(--muted)", "margin_top": "2px"}
            ),
        ),
        rx.ui.switch(
            id=switch_id,
            checked=value,
            on_change=lambda v: SettingsState.set_field(field, v),
        ),
        justify="between",
        align="center",
        spacing="4",
        style={
            "padding": "16px 0",
            "border_top": {"default": HAIRLINE, ":first-child": "none"},
        },
    )


def profile_tab() -> rx.Component:
    """The Profile tab.

    Returns:
        The fields.
    """
    return rx.ui.box(
        row(
            "Name and email",
            "Shown on invoices and in the activity log.",
            rx.ui.grid(
                rx.ui.flex(
                    label("Full name", "set-name"),
                    rx.ui.input(
                        id="set-name",
                        value=SettingsState.name,
                        on_change=lambda v: SettingsState.set_field("name", v),
                    ),
                    direction="column",
                    spacing="1",
                ),
                rx.ui.flex(
                    label("Email", "set-email"),
                    rx.ui.input(
                        id="set-email",
                        type="email",
                        value=SettingsState.email,
                        on_change=lambda v: SettingsState.set_field("email", v),
                    ),
                    direction="column",
                    spacing="1",
                ),
                columns=rx.breakpoints(initial="1", xs="2"),
                spacing="3",
            ),
        ),
        row(
            "Bio",
            "A sentence about your role, visible to your team.",
            rx.ui.flex(
                label("Bio", "set-bio"),
                rx.ui.text_area(
                    id="set-bio",
                    value=SettingsState.bio,
                    on_change=lambda v: SettingsState.set_field("bio", v),
                    rows="3",
                    resize="vertical",
                ),
                direction="column",
                spacing="1",
            ),
        ),
        row(
            "Time zone",
            "Reports and digests follow this clock.",
            rx.ui.flex(
                label("Time zone", "set-tz"),
                rx.ui.select.root(
                    rx.ui.select.trigger(id="set-tz"),
                    rx.ui.select.content(
                        *[
                            rx.ui.select.item(tz.replace("_", " "), value=tz)
                            for tz in TIMEZONES
                        ],
                        position="popper",
                    ),
                    value=SettingsState.timezone,
                    on_change=lambda v: SettingsState.set_field("timezone", v),
                ),
                direction="column",
                spacing="1",
            ),
        ),
    )


def notifications_tab() -> rx.Component:
    """The Notifications tab.

    Returns:
        The fields.
    """
    return rx.ui.box(
        switch_row(
            "Email alerts",
            "Failed payments and refunds, as they happen.",
            "email_alerts",
            SettingsState.email_alerts,
        ),
        switch_row(
            "Push notifications",
            "On your phone, for orders over $1,000.",
            "push_alerts",
            SettingsState.push_alerts,
        ),
        row(
            "Digest contents",
            "What the scheduled digest includes.",
            rx.ui.flex(
                rx.el.span("Include", id="digest-label", style=EYEBROW),
                rx.ui.checkbox_group.root(
                    rx.ui.checkbox_group.item("New orders", value="orders"),
                    rx.ui.checkbox_group.item("Refunds", value="refunds"),
                    rx.ui.checkbox_group.item("Low stock", value="stock"),
                    rx.ui.checkbox_group.item("New customers", value="customers"),
                    value=SettingsState.digest,
                    on_value_change=lambda v: SettingsState.set_field("digest", v),
                    custom_attrs={"aria-labelledby": "digest-label"},
                ),
                direction="column",
                spacing="2",
            ),
        ),
        row(
            "Digest frequency",
            "How often the digest is sent.",
            rx.ui.flex(
                rx.el.span("Frequency", id="freq-label", style=EYEBROW),
                rx.ui.radio_group.root(
                    rx.ui.radio_group.item("Daily", value="daily"),
                    rx.ui.radio_group.item("Weekly", value="weekly"),
                    rx.ui.radio_group.item("Never", value="never"),
                    value=SettingsState.frequency,
                    on_change=lambda v: SettingsState.set_field("frequency", v),
                    custom_attrs={"aria-labelledby": "freq-label"},
                ),
                direction="column",
                spacing="2",
            ),
        ),
        row(
            "Low-stock threshold",
            "Alert when a product's stock falls below this many units.",
            rx.ui.flex(
                rx.ui.flex(
                    rx.el.span("Threshold", id="threshold-label", style=EYEBROW),
                    rx.ui.text(
                        rx.Var.create(SettingsState.threshold).to(str) + " units",
                        size="2",
                        weight="medium",
                        style={"font_variant_numeric": "tabular-nums"},
                    ),
                    justify="between",
                ),
                rx.ui.slider(
                    value=[SettingsState.threshold],
                    on_change=SettingsState.set_threshold,
                    min=0,
                    max=100,
                    step=5,
                    custom_attrs={"aria-labelledby": "threshold-label"},
                ),
                direction="column",
                spacing="3",
            ),
        ),
    )


def appearance_tab() -> rx.Component:
    """The Appearance tab.

    Returns:
        The fields.
    """
    return rx.ui.box(
        row(
            "Color mode",
            "Paper by day, ink by night.",
            rx.ui.flex(
                rx.ui.color_mode.switch(id="set-dark"),
                rx.el.label(
                    "Dark mode", html_for="set-dark", style={"font_size": "14px"}
                ),
                align="center",
                spacing="2",
            ),
        ),
        row(
            "Density",
            "Row height in tables and lists.",
            rx.ui.flex(
                rx.el.span("Density", id="density-label", style=EYEBROW),
                rx.ui.radio_group.root(
                    rx.ui.radio_group.item("Compact", value="compact"),
                    rx.ui.radio_group.item("Comfortable", value="comfortable"),
                    value=SettingsState.density,
                    on_change=lambda v: SettingsState.set_field("density", v),
                    style={"display": "flex", "flex_direction": "row", "gap": "16px"},
                    custom_attrs={"aria-labelledby": "density-label"},
                ),
                direction="column",
                spacing="2",
            ),
        ),
        switch_row(
            "Reduce motion",
            "Turn off chart and panel animations.",
            "reduce_motion",
            SettingsState.reduce_motion,
        ),
    )


def settings() -> rx.Component:
    """The settings page.

    Returns:
        The page.
    """
    return page(
        "Settings",
        "Your profile, alerts and how the dashboard looks.",
        rx.ui.card(
            rx.ui.tabs.root(
                rx.ui.tabs.list(
                    rx.ui.tabs.trigger("Profile", value="profile"),
                    rx.ui.tabs.trigger("Notifications", value="notifications"),
                    rx.ui.tabs.trigger("Appearance", value="appearance"),
                    style={"padding": "0 16px"},
                ),
                rx.ui.box(
                    rx.ui.tabs.content(profile_tab(), value="profile"),
                    rx.ui.tabs.content(notifications_tab(), value="notifications"),
                    rx.ui.tabs.content(appearance_tab(), value="appearance"),
                    style={"padding": "8px 24px 0"},
                ),
                value=SettingsState.tab,
                on_change=SettingsState.set_tab,
            ),
            rx.ui.flex(
                rx.ui.text(
                    rx.cond(
                        SettingsState.dirty,
                        "You have unsaved changes.",
                        rx.cond(
                            SettingsState.saved_at != "",
                            "Saved at " + SettingsState.saved_at,
                            "All changes saved.",
                        ),
                    ),
                    size="2",
                    custom_attrs={"aria-live": "polite"},
                    style={"color": "var(--muted)"},
                ),
                rx.ui.flex(
                    rx.ui.button(
                        "Cancel",
                        variant="outline",
                        color_scheme="gray",
                        on_click=SettingsState.cancel,
                        disabled=~SettingsState.dirty,
                    ),
                    rx.ui.button("Save changes", on_click=SettingsState.save),
                    spacing="2",
                ),
                justify="between",
                align="center",
                wrap="wrap",
                spacing="3",
                style={
                    "padding": "12px 24px",
                    "border_top": HAIRLINE,
                    "background_color": "var(--gray-2)",
                },
            ),
            size="1",
            style={"padding": "0", "max_width": "880px"},
        ),
    )
