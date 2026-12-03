"""The settings page: a tabbed form."""

import reflex as rx

from dashboard.components import layout, page_header
from dashboard.state import SettingsState

t = rx.ui.tokens
draft = SettingsState.draft


def labelled(
    label: str, control: rx.Component, html_for: str, hint: str = ""
) -> rx.Component:
    """A label above a control.

    Args:
        label: The label.
        control: The control.
        html_for: The id of the control.
        hint: A line under the control.

    Returns:
        The field.
    """
    return rx.ui.flex(
        rx.ui.text(label, as_="label", size="2", weight="medium", html_for=html_for),
        control,
        *([rx.ui.text(hint, size="1", color_scheme="gray")] if hint else []),
        direction="column",
        spacing="2",
    )


def text_input(label: str, key: str, **props) -> rx.Component:
    """A labelled text input bound to the draft.

    Args:
        label: The label.
        key: The setting.
        **props: More props of the input.

    Returns:
        The field.
    """
    return labelled(
        label,
        rx.ui.input(
            value=draft[key].to(str),
            on_change=lambda v: SettingsState.set_text(key, v),
            id=f"set-{key}",
            **props,
        ),
        f"set-{key}",
    )


def switch_row(title: str, description: str, key: str) -> rx.Component:
    """A switch with its title and description.

    Args:
        title: What it turns on.
        description: More about it.
        key: The setting.

    Returns:
        The row.
    """
    return rx.ui.text(
        rx.ui.flex(
            rx.ui.flex(
                rx.ui.text(title, size="2", weight="medium"),
                rx.ui.text(description, size="1", color_scheme="gray"),
                direction="column",
                spacing="1",
            ),
            rx.ui.switch(
                checked=draft[key].to(bool),
                on_change=lambda v: SettingsState.set_flag(key, v),
            ),
            justify="between",
            align="center",
            spacing="4",
        ),
        as_="label",
        style={"display": "block", "cursor": "pointer"},
    )


def section(title: str, description: str, *children: rx.Component) -> rx.Component:
    """A group of settings.

    Args:
        title: The title.
        description: One line about it.
        *children: The fields.

    Returns:
        The section, as a two-column row on wide screens.
    """
    return rx.ui.grid(
        rx.ui.flex(
            rx.ui.heading(title, as_="h2", size="3", weight="medium"),
            rx.ui.text(description, size="2", color_scheme="gray"),
            direction="column",
            spacing="1",
        ),
        rx.ui.flex(*children, direction="column", spacing="4"),
        spacing="5",
        style={
            "grid_template_columns": rx.breakpoints(
                initial="1fr", sm="minmax(0, 1fr) minmax(0, 2fr)"
            )
        },
    )


def profile_tab() -> rx.Component:
    """The profile settings.

    Returns:
        The tab's content.
    """
    return rx.ui.flex(
        section(
            "Personal details",
            "How you appear to the rest of the team.",
            rx.ui.flex(
                rx.ui.avatar(fallback="JR", size="5", radius="full", variant="solid"),
                rx.ui.flex(
                    rx.ui.text(draft["name"].to(str), size="3", weight="medium"),
                    rx.ui.text(draft["role"].to(str), size="2", color_scheme="gray"),
                    direction="column",
                ),
                align="center",
                spacing="4",
            ),
            rx.ui.grid(
                text_input("Full name", "name", auto_complete="name"),
                text_input("Email", "email", type="email", auto_complete="email"),
                columns=rx.breakpoints(initial="1", sm="2"),
                spacing="4",
            ),
            text_input("Role", "role"),
            labelled(
                "Bio",
                rx.ui.text_area(
                    value=draft["bio"].to(str),
                    on_change=lambda v: SettingsState.set_text("bio", v),
                    id="set-bio",
                    rows="4",
                    resize="vertical",
                ),
                "set-bio",
                "A sentence or two shown on your profile.",
            ),
        ),
        rx.ui.separator(size="4"),
        section(
            "Region",
            "Used for dates and amounts across the dashboard.",
            labelled(
                "Time zone",
                rx.ui.box(
                    rx.ui.select(
                        [
                            "Europe/London",
                            "Europe/Berlin",
                            "America/New_York",
                            "America/Los_Angeles",
                            "Asia/Tokyo",
                        ],
                        value=draft["timezone"].to(str),
                        on_change=lambda v: SettingsState.set_text("timezone", v),
                        id="set-timezone",
                    ),
                    style={"max_width": "320px"},
                ),
                "set-timezone",
            ),
        ),
        direction="column",
        spacing="5",
    )


def notifications_tab() -> rx.Component:
    """The notification settings.

    Returns:
        The tab's content.
    """
    return rx.ui.flex(
        section(
            "Channels",
            "Where we reach you when something needs attention.",
            switch_row(
                "Email alerts", "Failed payments and refund requests.", "email_alerts"
            ),
            switch_row(
                "Push notifications", "On your phone, as they happen.", "push_alerts"
            ),
            switch_row(
                "Weekly digest", "A summary of the week's trading.", "weekly_digest"
            ),
        ),
        rx.ui.separator(size="4"),
        section(
            "Topics",
            "What the alerts cover.",
            rx.el.fieldset(
                rx.el.legend(
                    rx.ui.text("Alert me about", size="2", weight="medium"),
                    style={"padding": "0", "margin_bottom": t.space[2]},
                ),
                rx.ui.checkbox_group.root(
                    rx.ui.checkbox_group.item("New orders", value="orders"),
                    rx.ui.checkbox_group.item("Refunds", value="refunds"),
                    rx.ui.checkbox_group.item("Low stock", value="inventory"),
                    rx.ui.checkbox_group.item("New customers", value="customers"),
                    value=draft["topics"].to(list[str]),
                    on_value_change=SettingsState.set_topics,
                ),
                style={"border": "none", "padding": "0", "margin": "0"},
            ),
            rx.el.fieldset(
                rx.el.legend(
                    rx.ui.text("Digest day", size="2", weight="medium"),
                    style={"padding": "0", "margin_bottom": t.space[2]},
                ),
                rx.ui.radio_group(
                    ["Monday", "Wednesday", "Friday"],
                    value=draft["digest_day"].to(str),
                    on_change=lambda v: SettingsState.set_text("digest_day", v),
                    direction="row",
                    spacing="4",
                ),
                style={"border": "none", "padding": "0", "margin": "0"},
            ),
            labelled(
                "Low-stock threshold",
                rx.ui.flex(
                    rx.ui.slider(
                        default_value=[draft["low_stock"].to(int)],
                        key=SettingsState.revision,
                        on_change=SettingsState.set_low_stock,
                        min=0,
                        max=100,
                        step=5,
                        id="set-low_stock",
                        aria_label="Low-stock threshold",
                        style={"flex": "1"},
                    ),
                    rx.ui.badge(
                        draft["low_stock"].to(int),
                        " units",
                        variant="surface",
                        size="2",
                        style={"min_width": "72px", "justify_content": "center"},
                    ),
                    align="center",
                    spacing="4",
                ),
                "set-low_stock",
                "Alert when a product's stock falls below this many units.",
            ),
        ),
        direction="column",
        spacing="5",
    )


def appearance_tab() -> rx.Component:
    """The appearance settings.

    Returns:
        The tab's content.
    """
    return rx.ui.flex(
        section(
            "Theme",
            "Light or dark, for this browser.",
            rx.ui.flex(
                rx.ui.text("Dark mode", size="2", weight="medium"),
                rx.ui.color_mode.switch(aria_label="Dark mode"),
                justify="between",
                align="center",
            ),
        ),
        rx.ui.separator(size="4"),
        section(
            "Layout",
            "How dense tables and lists are.",
            rx.el.fieldset(
                rx.el.legend(
                    rx.ui.text("Density", size="2", weight="medium"),
                    style={"padding": "0", "margin_bottom": t.space[2]},
                ),
                rx.ui.radio_cards.root(
                    rx.ui.radio_cards.item(
                        rx.ui.flex(
                            rx.ui.text("Comfortable", size="2", weight="medium"),
                            rx.ui.text(
                                "More room to breathe", size="1", color_scheme="gray"
                            ),
                            direction="column",
                        ),
                        value="comfortable",
                    ),
                    rx.ui.radio_cards.item(
                        rx.ui.flex(
                            rx.ui.text("Compact", size="2", weight="medium"),
                            rx.ui.text(
                                "More rows on screen", size="1", color_scheme="gray"
                            ),
                            direction="column",
                        ),
                        value="compact",
                    ),
                    value=draft["density"].to(str),
                    on_value_change=lambda v: SettingsState.set_text("density", v),
                    columns=rx.breakpoints(initial="1", sm="2"),
                ),
                style={"border": "none", "padding": "0", "margin": "0"},
            ),
            labelled(
                "Currency",
                rx.ui.box(
                    rx.ui.select(
                        ["USD", "EUR", "GBP", "JPY"],
                        value=draft["currency"].to(str),
                        on_change=lambda v: SettingsState.set_text("currency", v),
                        id="set-currency",
                    ),
                    style={"max_width": "320px"},
                ),
                "set-currency",
            ),
            rx.ui.checkbox(
                "Reduce motion in charts",
                checked=draft["reduce_motion"].to(bool),
                on_change=lambda v: SettingsState.set_flag("reduce_motion", v),
            ),
        ),
        direction="column",
        spacing="5",
    )


def settings() -> rx.Component:
    """The settings page.

    Returns:
        The page.
    """
    return layout(
        page_header("Settings", "Manage your profile, alerts and preferences."),
        rx.cond(
            SettingsState.saved_at != "",
            rx.ui.callout(
                "Settings saved at " + SettingsState.saved_at + ".",
                icon="circle-check",
                color_scheme="grass",
                role="status",
            ),
        ),
        rx.ui.card(
            rx.ui.tabs.root(
                rx.ui.tabs.list(
                    rx.ui.tabs.trigger("Profile", value="profile"),
                    rx.ui.tabs.trigger("Notifications", value="notifications"),
                    rx.ui.tabs.trigger("Appearance", value="appearance"),
                ),
                rx.ui.tabs.content(
                    profile_tab(), value="profile", style={"padding_top": t.space[5]}
                ),
                rx.ui.tabs.content(
                    notifications_tab(),
                    value="notifications",
                    style={"padding_top": t.space[5]},
                ),
                rx.ui.tabs.content(
                    appearance_tab(),
                    value="appearance",
                    style={"padding_top": t.space[5]},
                ),
                default_value="profile",
            ),
            rx.ui.separator(size="4", style={"margin": f"{t.space[5]} 0"}),
            rx.ui.flex(
                rx.cond(
                    SettingsState.dirty,
                    rx.ui.text(
                        "You have unsaved changes.", size="2", color_scheme="amber"
                    ),
                    rx.ui.text("All changes saved.", size="2", color_scheme="gray"),
                ),
                rx.ui.flex(
                    rx.ui.button(
                        "Cancel",
                        variant="soft",
                        color_scheme="gray",
                        on_click=SettingsState.cancel,
                        disabled=~SettingsState.dirty,
                    ),
                    rx.ui.button(
                        "Save changes",
                        on_click=SettingsState.save,
                        disabled=~SettingsState.dirty,
                    ),
                    spacing="3",
                ),
                justify="between",
                align="center",
                wrap="wrap",
                spacing="3",
            ),
            size="3",
        ),
    )
