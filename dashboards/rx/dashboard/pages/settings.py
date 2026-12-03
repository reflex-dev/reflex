"""Settings page."""

import reflex as rx

from dashboard.components import field
from dashboard.components import page_header, shell
from dashboard.state import TOPICS, SettingsState

TIMEZONES = [
    "America/Los_Angeles",
    "America/New_York",
    "Europe/London",
    "Europe/Berlin",
    "Asia/Tokyo",
]


def _section(title: str, description: str, *children: rx.Component) -> rx.Component:
    return rx.flex(
        rx.box(
            rx.heading(title, size="4", as_="h2"),
            rx.text(description, size="2", color_scheme="gray"),
        ),
        *children,
        direction="column",
        spacing="5",
        padding_top="20px",
        max_width="640px",
    )


def _switch_row(key: str, label: str, hint: str) -> rx.Component:
    return rx.flex(
        rx.box(
            rx.el.label(rx.text(label, size="2", weight="medium"), html_for=f"s-{key}"),
            rx.text(hint, size="1", color_scheme="gray", as_="div"),
        ),
        rx.switch(
            id=f"s-{key}",
            checked=getattr(SettingsState, key),
            on_change=lambda v: SettingsState.update(key, v),
        ),
        justify="between",
        align="center",
        spacing="4",
    )


def _text(key: str, label: str, **props) -> rx.Component:
    return field(
        label,
        rx.input(
            id=f"s-{key}",
            value=getattr(SettingsState, key),
            on_change=lambda v: SettingsState.update(key, v),
            **props,
        ),
        f"s-{key}",
    )


def _profile() -> rx.Component:
    return _section(
        "Profile",
        "How you appear to the rest of the team.",
        rx.grid(
            _text("full_name", "Full name", auto_complete="name"),
            _text("email", "Email", type="email", auto_complete="email"),
            columns=rx.breakpoints(initial="1", sm="2"),
            spacing="4",
        ),
        _text("company", "Company", auto_complete="organization"),
        field(
            "Bio",
            rx.text_area(
                id="s-bio",
                value=SettingsState.bio,
                on_change=lambda v: SettingsState.update("bio", v),
                rows="4",
                resize="vertical",
            ),
            "s-bio",
            rx.text(
                "Shown on your profile. Up to 280 characters.",
                size="1",
                color_scheme="gray",
            ),
        ),
        field(
            "Time zone",
            rx.select.root(
                rx.select.trigger(id="s-timezone", width="100%"),
                rx.select.content(*[
                    rx.select.item(tz.replace("_", " "), value=tz) for tz in TIMEZONES
                ]),
                value=SettingsState.timezone,
                on_change=lambda v: SettingsState.update("timezone", v),
            ),
            "s-timezone",
        ),
    )


def _notifications() -> rx.Component:
    return _section(
        "Notifications",
        "Choose how and when Northwind Ops reaches you.",
        rx.card(
            rx.flex(
                _switch_row(
                    "email_alerts", "Email alerts", "Send alerts to your inbox."
                ),
                rx.separator(size="4"),
                _switch_row(
                    "push_alerts",
                    "Push notifications",
                    "Notify this browser in real time.",
                ),
                rx.separator(size="4"),
                _switch_row(
                    "weekly_digest", "Weekly digest", "A Monday summary of last week."
                ),
                direction="column",
                spacing="4",
            ),
            variant="surface",
        ),
        rx.el.fieldset(
            rx.el.legend(
                rx.text("Notify me about", size="2", weight="medium"),
                margin_bottom="8px",
            ),
            rx.flex(
                *[
                    rx.checkbox(
                        label,
                        checked=SettingsState.topics.contains(key),
                        on_change=lambda v, key=key: SettingsState.toggle_topic(key, v),
                    )
                    for key, label in TOPICS.items()
                ],
                direction="column",
                spacing="3",
            ),
            border="none",
            padding="0",
            margin="0",
        ),
    )


def _appearance() -> rx.Component:
    return _section(
        "Appearance",
        "Layout and dashboard defaults.",
        rx.el.fieldset(
            rx.el.legend(
                rx.text("Density", size="2", weight="medium"), margin_bottom="8px"
            ),
            rx.radio_group.root(
                rx.flex(
                    *[
                        rx.el.label(
                            rx.flex(
                                rx.radio_group.item(value=value),
                                rx.box(
                                    rx.text(
                                        title, size="2", weight="medium", as_="div"
                                    ),
                                    rx.text(
                                        hint, size="1", color_scheme="gray", as_="div"
                                    ),
                                ),
                                spacing="2",
                                align="start",
                            )
                        )
                        for value, title, hint in [
                            ("comfortable", "Comfortable", "More room between rows."),
                            ("compact", "Compact", "Fit more rows on screen."),
                        ]
                    ],
                    direction="column",
                    spacing="3",
                ),
                value=SettingsState.density,
                on_change=lambda v: SettingsState.update("density", v),
                aria_label="Density",
            ),
            border="none",
            padding="0",
            margin="0",
        ),
        field(
            "Default overview range",
            rx.select.root(
                rx.select.trigger(id="s-range", width="200px"),
                rx.select.content(
                    rx.select.item("Last 7 days", value="7"),
                    rx.select.item("Last 30 days", value="30"),
                    rx.select.item("Last 90 days", value="90"),
                ),
                value=SettingsState.default_range,
                on_change=lambda v: SettingsState.update("default_range", v),
            ),
            "s-range",
        ),
        rx.flex(
            rx.flex(
                rx.text(
                    "Low-stock threshold",
                    size="2",
                    weight="medium",
                    id="s-low-stock-label",
                ),
                rx.badge(SettingsState.low_stock, " units", variant="soft"),
                justify="between",
                align="center",
            ),
            rx.slider(
                value=[SettingsState.low_stock],
                on_change=SettingsState.set_low_stock,
                min=0,
                max=100,
                step=5,
                aria_labelledby="s-low-stock-label",
            ),
            rx.text(
                "Warn when an item falls below this many units.",
                size="1",
                color_scheme="gray",
            ),
            direction="column",
            spacing="3",
        ),
    )


@shell
def settings() -> rx.Component:
    """The settings page body.

    Returns:
        The page.
    """
    return rx.fragment(
        page_header("Settings", "Manage your profile, notifications and preferences."),
        rx.card(
            rx.tabs.root(
                rx.tabs.list(
                    rx.tabs.trigger("Profile", value="profile"),
                    rx.tabs.trigger("Notifications", value="notifications"),
                    rx.tabs.trigger("Appearance", value="appearance"),
                ),
                rx.tabs.content(_profile(), value="profile"),
                rx.tabs.content(_notifications(), value="notifications"),
                rx.tabs.content(_appearance(), value="appearance"),
                default_value="profile",
            ),
            rx.separator(size="4", margin_y="24px"),
            rx.flex(
                rx.cond(
                    SettingsState.dirty,
                    rx.text(
                        "You have unsaved changes.", size="2", color_scheme="amber"
                    ),
                    rx.cond(
                        SettingsState.saved_at != "",
                        rx.flex(
                            rx.icon(
                                "circle-check", size=16, color=rx.color("green", 10)
                            ),
                            rx.text(
                                "Saved at ",
                                SettingsState.saved_at,
                                size="2",
                                color_scheme="green",
                            ),
                            spacing="2",
                            align="center",
                        ),
                        rx.text("All changes saved.", size="2", color_scheme="gray"),
                    ),
                ),
                rx.flex(
                    rx.button(
                        "Cancel",
                        variant="soft",
                        color_scheme="gray",
                        on_click=SettingsState.cancel,
                        disabled=~SettingsState.dirty,
                    ),
                    rx.button(
                        "Save changes",
                        on_click=SettingsState.save,
                        disabled=~SettingsState.dirty,
                    ),
                    spacing="3",
                ),
                justify="between",
                align="center",
                spacing="3",
                wrap="wrap",
                aria_live="polite",
            ),
            size="3",
        ),
    )
