"""The kitchen sink: every component `rx` and `rx.ui` both have, in one accent.

`page(rx)` renders it with the Radix components and `page(rx.ui)` with the
compiled ones: the props are the same, so the two apps differ by namespace only.
"""

from typing import Any

import reflex as rx

MEMBERS = (
    ("Ada Lovelace", "ada@example.com", "Owner"),
    ("Grace Hopper", "grace@example.com", "Admin"),
    ("Alan Turing", "alan@example.com", "Member"),
)
PLANS = ("Hobby", "Team", "Enterprise")
NOTIFICATIONS = ("Comments", "Mentions", "Releases")


class SettingsState(rx.State):
    """What the settings form keeps."""

    name: str = "Acme"
    saved: int = 0

    @rx.event
    def set_name(self, value: str):
        """Keep the project's name.

        Args:
            value: The name.
        """
        self.name = value

    @rx.event
    def save(self, form: dict[str, Any]):
        """Count a save of the form.

        Args:
            form: The form's data.
        """
        self.saved += 1


def _header(ns: Any) -> rx.Component:
    """The page's header: title, member avatars and the menus.

    Args:
        ns: `rx` or `rx.ui`.

    Returns:
        The header.
    """
    return ns.flex(
        ns.hstack(
            ns.heading("Acme settings", size="6"),
            ns.badge("Beta"),
            align="center",
        ),
        ns.spacer(),
        ns.hstack(
            *(ns.avatar(fallback=name[0], size="2") for name, _, _ in MEMBERS),
            ns.dropdown_menu.root(
                ns.dropdown_menu.trigger(ns.button("Project", variant="soft")),
                ns.dropdown_menu.content(
                    ns.dropdown_menu.item("Rename", shortcut="⌘ R"),
                    ns.dropdown_menu.item("Duplicate", shortcut="⌘ D"),
                    ns.dropdown_menu.separator(),
                    ns.dropdown_menu.item("Archive"),
                ),
            ),
            ns.tooltip(ns.icon_button("?", variant="ghost"), content="Help"),
            align="center",
        ),
        align="center",
        width="100%",
    )


def _general(ns: Any) -> rx.Component:
    """The general settings: a form of every control.

    Args:
        ns: `rx` or `rx.ui`.

    Returns:
        The tab's content.
    """
    return ns.form.root(
        ns.vstack(
            ns.form.field(
                ns.form.label("Project name"),
                ns.text_field(
                    value=SettingsState.name,
                    on_change=SettingsState.set_name,
                    name="name",
                ),
                ns.form.message("A name is required", match="valueMissing"),
                name="name",
            ),
            ns.text("Description", as_="label", size="2", weight="bold"),
            ns.text_area(placeholder="What the project is about", name="about"),
            ns.text("Plan", size="2", weight="bold"),
            ns.select.root(
                ns.select.trigger(),
                ns.select.content(
                    *(ns.select.item(plan, value=plan) for plan in PLANS)
                ),
                default_value="Team",
                name="plan",
            ),
            ns.text("Visibility", size="2", weight="bold"),
            ns.radio_group.root(
                ns.radio_group.item("Private", value="private"),
                ns.radio_group.item("Public", value="public"),
                default_value="private",
                name="visibility",
            ),
            ns.text("Region", size="2", weight="bold"),
            ns.radio_cards.root(
                ns.radio_cards.item("Europe", value="eu"),
                ns.radio_cards.item("Americas", value="us"),
                ns.radio_cards.item("Asia", value="ap"),
                default_value="eu",
                columns="3",
            ),
            ns.text("Theme", size="2", weight="bold"),
            ns.segmented_control.root(
                ns.segmented_control.item("Light", value="light"),
                ns.segmented_control.item("Dark", value="dark"),
                ns.segmented_control.item("System", value="system"),
                default_value="system",
            ),
            ns.text("Notify me about", size="2", weight="bold"),
            ns.checkbox_group.root(
                *(ns.checkbox_group.item(name, value=name) for name in NOTIFICATIONS),
                default_value=["Mentions"],
            ),
            ns.checkbox_cards.root(
                ns.checkbox_cards.item("Email", value="email"),
                ns.checkbox_cards.item("Slack", value="slack"),
                default_value=["email"],
                columns="2",
            ),
            ns.text("Daily digest at", size="2", weight="bold"),
            ns.slider(default_value=[9], min=0, max=23),
            ns.text(
                ns.switch(default_checked=True, name="public_api"),
                " Public API",
                as_="label",
                size="2",
            ),
            ns.text(
                ns.checkbox(default_checked=True, name="terms"),
                " I accept the terms",
                as_="label",
                size="2",
            ),
            ns.hstack(
                ns.radio(["Monthly", "Yearly"], default_value="Yearly"),
            ),
            ns.form.submit(ns.button("Save changes")),
            ns.text("Saved ", SettingsState.saved, " times", size="1", color="gray"),
            align="stretch",
            spacing="3",
        ),
        on_submit=SettingsState.save,
    )


def _members(ns: Any) -> rx.Component:
    """The members: a table and a data list.

    Args:
        ns: `rx` or `rx.ui`.

    Returns:
        The tab's content.
    """
    return ns.vstack(
        ns.table.root(
            ns.table.header(
                ns.table.row(
                    ns.table.column_header_cell("Name"),
                    ns.table.column_header_cell("Email"),
                    ns.table.column_header_cell("Role"),
                )
            ),
            ns.table.body(
                *(
                    ns.table.row(
                        ns.table.row_header_cell(name),
                        ns.table.cell(email),
                        ns.table.cell(ns.badge(role, variant="soft")),
                    )
                    for name, email, role in MEMBERS
                )
            ),
            variant="surface",
            width="100%",
        ),
        ns.data_list.root(
            ns.data_list.item(
                ns.data_list.label("Seats"), ns.data_list.value("3 of 10")
            ),
            ns.data_list.item(
                ns.data_list.label("Billing"),
                ns.data_list.value(ns.link("Manage", href="#billing")),
            ),
        ),
        ns.progress(value=30),
        width="100%",
    )


def _danger(ns: Any) -> rx.Component:
    """The danger zone: dialogs, a drawer and the popups.

    Args:
        ns: `rx` or `rx.ui`.

    Returns:
        The tab's content.
    """
    return ns.vstack(
        ns.callout(
            "Deleting a project cannot be undone.",
            icon="triangle_alert",
        ),
        ns.hstack(
            ns.alert_dialog.root(
                ns.alert_dialog.trigger(ns.button("Delete project")),
                ns.alert_dialog.content(
                    ns.alert_dialog.title("Delete Acme?"),
                    ns.alert_dialog.description("Its apps and data go with it."),
                    ns.flex(
                        ns.alert_dialog.cancel(ns.button("Cancel", variant="soft")),
                        ns.alert_dialog.action(ns.button("Delete")),
                        spacing="3",
                        justify="end",
                    ),
                ),
            ),
            ns.dialog.root(
                ns.dialog.trigger(ns.button("Transfer", variant="outline")),
                ns.dialog.content(
                    ns.dialog.title("Transfer the project"),
                    ns.dialog.description("Choose the new owner."),
                    ns.dialog.close(ns.button("Close", variant="soft")),
                ),
            ),
            ns.drawer.root(
                ns.drawer.trigger(ns.button("Activity", variant="outline")),
                ns.drawer.overlay(),
                ns.drawer.portal(
                    ns.drawer.content(
                        ns.drawer.title("Activity"),
                        ns.drawer.description("What changed this week."),
                        ns.drawer.close(ns.button("Close", variant="soft")),
                    )
                ),
                direction="right",
            ),
            ns.popover.root(
                ns.popover.trigger(ns.button("Share", variant="ghost")),
                ns.popover.content(ns.text("Anyone with the link can view.")),
            ),
            wrap="wrap",
        ),
        ns.context_menu.root(
            ns.context_menu.trigger(
                ns.card(ns.text("Right-click for the project's actions")),
            ),
            ns.context_menu.content(
                ns.context_menu.item("Copy link"),
                ns.context_menu.item("Open in a new tab"),
            ),
        ),
        ns.text(
            "Owned by ",
            ns.hover_card.root(
                ns.hover_card.trigger(ns.link("Ada", href="#ada")),
                ns.hover_card.content(ns.text("Ada Lovelace, owner since 2024")),
            ),
            ". Press ",
            ns.text.kbd("Esc"),
            " to close a dialog.",
        ),
        align="start",
        width="100%",
    )


def _sidebar(ns: Any) -> rx.Component:
    """The sidebar: an accordion of help and a scroll area of changes.

    Args:
        ns: `rx` or `rx.ui`.

    Returns:
        The sidebar.
    """
    return ns.stack(
        ns.card(
            ns.inset(
                ns.aspect_ratio(
                    ns.box(width="100%", height="100%", background="var(--accent-9)"),
                    ratio=16 / 9,
                ),
                side="top",
                pb="current",
            ),
            ns.heading("Getting started", size="3"),
            ns.skeleton(ns.text("Loading the guide"), loading=False),
        ),
        ns.accordion.root(
            ns.accordion.item(
                header="What is a project?",
                content="A project holds apps, members and billing.",
                value="project",
            ),
            ns.accordion.item(
                header="Who can see it?",
                content="Members, and everyone when it is public.",
                value="visibility",
            ),
            collapsible=True,
            type="single",
        ),
        ns.scroll_area(
            ns.list.unordered(
                items=[
                    f"Release 1.{n}: fixes and improvements" for n in range(12, 0, -1)
                ]
            ),
            type="auto",
            scrollbars="vertical",
            style={"height": "160px"},
        ),
        ns.hstack(ns.spinner(), ns.text("Syncing", size="1"), align="center"),
        direction="column",
        spacing="4",
    )


def page(ns: Any) -> rx.Component:
    """The settings page of a project.

    Args:
        ns: `rx` or `rx.ui`.

    Returns:
        The page.
    """
    return ns.container(
        ns.section(
            _header(ns),
            ns.separator(margin="16px 0"),
            ns.grid(
                ns.tabs.root(
                    ns.tabs.list(
                        ns.tabs.trigger("General", value="general"),
                        ns.tabs.trigger("Members", value="members"),
                        ns.tabs.trigger("Danger zone", value="danger"),
                    ),
                    ns.tabs.content(
                        ns.box(_general(ns), padding_top="12px"), value="general"
                    ),
                    ns.tabs.content(
                        ns.box(_members(ns), padding_top="12px"), value="members"
                    ),
                    ns.tabs.content(
                        ns.box(_danger(ns), padding_top="12px"), value="danger"
                    ),
                    default_value="general",
                ),
                _sidebar(ns),
                columns=rx.breakpoints(initial="1", md="2"),
                spacing="6",
            ),
            ns.center(
                ns.blockquote("Settings are saved per project."),
                ns.code("acme.reflex.run"),
                padding="16px",
            ),
            size="2",
        ),
        size="3",
    )
