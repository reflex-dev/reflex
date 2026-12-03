"""The shell every page shares: sidebar, top bar and the drawer on narrow screens."""

import reflex as rx
from dashboard.state import OrdersState, ShellState

tokens = rx.ui.tokens

NAV = [
    ("Overview", "layout-dashboard", "/"),
    ("Orders", "shopping-cart", "/orders"),
    ("Customers", "users", "/customers"),
    ("Settings", "settings", "/settings"),
]

# Breakpoint "sm" is 768px both for style values and for props.
DESKTOP_ONLY = rx.breakpoints(initial="none", sm="flex")
MOBILE_ONLY = rx.breakpoints(initial="inline-flex", sm="none")
CARD_SIZE = rx.breakpoints(initial="2", sm="3")


def brand() -> rx.Component:
    """The logo and name of the app.

    Returns:
        The brand row.
    """
    return rx.ui.flex(
        rx.ui.center(
            rx.icon("boxes", size=18),
            style={
                "width": "32px",
                "height": "32px",
                "border_radius": tokens.radius[3],
                "background_color": tokens.accent[9],
                "color": tokens.accent.contrast,
            },
        ),
        rx.ui.flex(
            rx.ui.text("Northwind Ops", size="3", weight="bold"),
            rx.ui.text("Operations console", size="1", color_scheme="gray"),
            direction="column",
        ),
        align="center",
        spacing="3",
        style={"padding": f"{tokens.space[1]} {tokens.space[2]}"},
    )


def nav_link(label: str, icon: str, href: str, active: bool) -> rx.Component:
    """One link of the navigation.

    Args:
        label: Its text.
        icon: Its lucide icon.
        href: Where it goes.
        active: Whether it is the current page.

    Returns:
        The link.
    """
    return rx.ui.link(
        rx.icon(icon, size=18),
        label,
        href=href,
        underline="none",
        size="2",
        weight="medium",
        custom_attrs={"aria-current": "page"} if active else {},
        on_click=ShellState.set_nav_open(False),
        style={
            "display": "flex",
            "align_items": "center",
            "gap": tokens.space[3],
            "padding": f"{tokens.space[2]} {tokens.space[3]}",
            "border_radius": tokens.radius[3],
            "color": tokens.accent[11] if active else tokens.gray[11],
            "background_color": tokens.accent.a[3] if active else "transparent",
            "_hover": {
                "background_color": tokens.accent.a[4] if active else tokens.gray.a[3],
                "color": tokens.accent[11] if active else tokens.gray[12],
            },
        },
    )


def nav(active: str) -> rx.Component:
    """The brand, links and footer of the sidebar.

    Args:
        active: The route of the current page.

    Returns:
        The contents of the sidebar and of the drawer.
    """
    return rx.ui.flex(
        brand(),
        rx.el.nav(
            rx.ui.flex(
                *[
                    nav_link(label, icon, href, href == active)
                    for label, icon, href in NAV
                ],
                direction="column",
                spacing="1",
            ),
            aria_label="Main",
        ),
        rx.ui.spacer(),
        rx.ui.card(
            rx.ui.flex(
                rx.ui.text("Q4 fulfilment", size="2", weight="medium"),
                rx.ui.text(
                    "82% of orders shipped within 24h", size="1", color_scheme="gray"
                ),
                rx.ui.progress(value=82, size="1", aria_label="Q4 fulfilment"),
                direction="column",
                spacing="2",
            ),
            size="1",
            variant="surface",
        ),
        direction="column",
        spacing="5",
        style={"height": "100%", "padding": tokens.space[4]},
    )


def sidebar(active: str) -> rx.Component:
    """The sidebar of wide screens.

    Args:
        active: The route of the current page.

    Returns:
        The sidebar.
    """
    return rx.el.aside(
        rx.ui.box(
            nav(active),
            style={"height": "100vh", "position": "sticky", "top": "0"},
        ),
        style={
            "display": DESKTOP_ONLY,
            "flex_direction": "column",
            "width": "248px",
            "flex_shrink": "0",
            "border_right": f"1px solid {tokens.gray.a[5]}",
            "background_color": tokens.color.panel_solid,
        },
    )


def mobile_nav(active: str) -> rx.Component:
    """The menu button and drawer of narrow screens.

    Args:
        active: The route of the current page.

    Returns:
        The drawer with its trigger.
    """
    return rx.ui.drawer.root(
        rx.ui.drawer.trigger(
            rx.ui.icon_button(
                rx.icon("menu", size=18),
                variant="ghost",
                color_scheme="gray",
                aria_label="Open navigation",
                style={"display": MOBILE_ONLY},
            ),
        ),
        rx.ui.drawer.overlay(),
        rx.ui.drawer.portal(
            rx.ui.drawer.content(
                rx.ui.visually_hidden(rx.ui.drawer.title("Navigation")),
                rx.ui.drawer.close(
                    rx.ui.icon_button(
                        rx.icon("x", size=18),
                        variant="ghost",
                        color_scheme="gray",
                        aria_label="Close navigation",
                        style={"position": "absolute", "top": "14px", "right": "14px"},
                    ),
                ),
                nav(active),
                style={
                    "width": "min(280px, 85vw)",
                    "height": "100%",
                    "top": "0",
                    "left": "0",
                    "background_color": tokens.color.panel_solid,
                },
            ),
        ),
        direction="left",
        open=ShellState.nav_open,
        on_open_change=ShellState.set_nav_open,
    )


def user_menu() -> rx.Component:
    """The avatar menu of the top bar.

    Returns:
        The dropdown menu.
    """
    return rx.ui.dropdown_menu.root(
        rx.ui.dropdown_menu.trigger(
            rx.ui.button(
                rx.ui.avatar(fallback="JL", size="2", radius="full", variant="solid"),
                rx.ui.flex(
                    rx.ui.text("Jordan Lee", size="2", weight="medium"),
                    rx.ui.text("Ops lead", size="1", color_scheme="gray"),
                    direction="column",
                    align="start",
                    style={"display": DESKTOP_ONLY, "line_height": "1.2"},
                ),
                rx.icon("chevron-down", size=14),
                variant="ghost",
                color_scheme="gray",
                aria_label="Account menu for Jordan Lee",
                style={"height": "auto", "padding": "4px 8px", "gap": tokens.space[2]},
            ),
        ),
        rx.ui.dropdown_menu.content(
            rx.ui.dropdown_menu.label("jordan.lee@northwind.example"),
            rx.ui.dropdown_menu.item(
                rx.icon("user", size=16), "Profile", on_select=rx.redirect("/settings")
            ),
            rx.ui.dropdown_menu.item(
                rx.icon("settings", size=16),
                "Settings",
                on_select=rx.redirect("/settings"),
            ),
            rx.ui.dropdown_menu.separator(),
            rx.ui.dropdown_menu.item(
                rx.icon("log-out", size=16),
                "Sign out",
                color_scheme="red",
                on_select=rx.ui.toast.info(
                    "Signed out", description="(Demo: nothing happened.)"
                ),
            ),
            align="end",
            side_offset=6,
            style={"min_width": "220px"},
        ),
    )


def top_bar(active: str) -> rx.Component:
    """The bar above every page.

    Args:
        active: The route of the current page.

    Returns:
        The header.
    """
    return rx.el.header(
        mobile_nav(active),
        rx.ui.form(
            rx.ui.text_field(
                rx.ui.text_field.slot(rx.icon("search", size=16)),
                name="q",
                type="search",
                placeholder="Search orders…",
                aria_label="Search orders",
                size="2",
                style={"width": "100%"},
            ),
            on_submit=OrdersState.search_from_top_bar,
            role="search",
            style={"flex": "1", "max_width": "420px"},
        ),
        rx.ui.spacer(),
        rx.ui.tooltip(
            rx.ui.color_mode.button(
                variant="ghost", color_scheme="gray", aria_label="Toggle dark mode"
            ),
            content="Toggle light and dark mode",
        ),
        user_menu(),
        style={
            "display": "flex",
            "align_items": "center",
            "gap": tokens.space[3],
            "height": "60px",
            "padding": rx.breakpoints(initial="0 12px", sm="0 24px"),
            "position": "sticky",
            "top": "0",
            "z_index": "10",
            "border_bottom": f"1px solid {tokens.gray.a[5]}",
            "background_color": tokens.color.panel_solid,
        },
    )


def page_header(title: str, subtitle: str, *actions: rx.Component) -> rx.Component:
    """The title row of a page.

    Args:
        title: The page's heading.
        subtitle: A line under it.
        *actions: Buttons at its end.

    Returns:
        The header row.
    """
    return rx.ui.flex(
        rx.ui.flex(
            rx.ui.heading(title, size="6", weight="bold"),
            rx.ui.text(subtitle, size="2", color_scheme="gray"),
            direction="column",
            spacing="1",
        ),
        rx.ui.flex(*actions, spacing="2", align="center"),
        justify="between",
        align=rx.breakpoints(initial="start", sm="end"),
        direction=rx.breakpoints(initial="column", sm="row"),
        spacing="3",
    )


def layout(active: str, *children: rx.Component) -> rx.Component:
    """Wrap a page in the shell.

    Args:
        active: The route of the page.
        *children: The page's content.

    Returns:
        The page.
    """
    return rx.ui.flex(
        sidebar(active),
        rx.ui.flex(
            top_bar(active),
            rx.el.main(
                rx.ui.flex(*children, direction="column", spacing="5"),
                style={
                    "padding": rx.breakpoints(initial="16px", sm="24px", lg="32px"),
                    "max_width": "1320px",
                    "width": "100%",
                    "margin": "0 auto",
                },
            ),
            direction="column",
            style={"flex": "1", "min_width": "0"},
        ),
        rx.ui.toast.region(side="bottom", align="end"),
        style={"min_height": "100vh", "background_color": tokens.gray[2]},
    )
