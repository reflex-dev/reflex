"""The shell around every page: sidebar, top bar, navigation drawer and notices."""

from collections.abc import Callable

import reflex as rx
from dashboard.state import NoticeState, ShellState

tokens = rx.ui.tokens

NAV = [
    ("Overview", "/", "layout-dashboard"),
    ("Orders", "/orders", "shopping-cart"),
    ("Customers", "/customers", "users"),
    ("Settings", "/settings", "settings"),
]

SIDEBAR_WIDTH = "240px"
# In a style, rx.breakpoints names the app breakpoints (sm is 48em = 768px);
# in a prop such as columns it names Radix ones (md is 768px).
MOBILE_ONLY = rx.breakpoints(initial="inline-flex", sm="none")
DESKTOP_ONLY = rx.breakpoints(initial="none", sm="flex")


def brand() -> rx.Component:
    """The logo and name of the app.

    Returns:
        The brand mark.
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
        rx.ui.box(
            rx.ui.text("Northwind Ops", weight="bold", size="3", as_="div"),
            rx.ui.text("Operations", size="1", color_scheme="gray", as_="div"),
        ),
        align="center",
        spacing="3",
        style={"padding": f"{tokens.space[1]} {tokens.space[2]}"},
    )


def nav_link(label: str, href: str, icon: str) -> rx.Component:
    """A link of the navigation that shows when its page is open.

    Args:
        label: What it says.
        href: The page it opens.
        icon: Its Lucide icon.

    Returns:
        The link.
    """
    active = rx.State.router.url.path == href
    return rx.ui.link(
        rx.icon(icon, size=18),
        label,
        href=href,
        underline="none",
        weight="medium",
        size="2",
        aria_current=rx.cond(active, "page", None),
        on_click=ShellState.set_nav_open(False),
        style={
            "display": "flex",
            "align_items": "center",
            "gap": tokens.space[3],
            "padding": f"{tokens.space[2]} {tokens.space[3]}",
            "border_radius": tokens.radius[2],
            "color": rx.cond(active, tokens.accent[11], tokens.gray[11]),
            "background_color": rx.cond(active, tokens.accent.a[3], "transparent"),
            "_hover": {"background_color": tokens.gray.a[3], "color": tokens.gray[12]},
            ":focus-visible": {
                "outline": f"2px solid {tokens.focus[8]}",
                "outline_offset": "-1px",
            },
        },
    )


def nav_links() -> rx.Component:
    """The links of the navigation.

    Returns:
        The navigation landmark.
    """
    return rx.el.nav(
        rx.ui.flex(
            *(nav_link(*item) for item in NAV),
            direction="column",
            spacing="1",
        ),
        aria_label="Main",
    )


def sidebar_body() -> rx.Component:
    """What the sidebar and the drawer show.

    Returns:
        The brand, the links and a help card.
    """
    return rx.ui.flex(
        brand(),
        rx.ui.text(
            "Menu",
            size="1",
            weight="medium",
            color_scheme="gray",
            style={
                "padding": f"0 {tokens.space[3]}",
                "text_transform": "uppercase",
                "letter_spacing": "0.06em",
            },
        ),
        nav_links(),
        rx.ui.spacer(),
        rx.ui.card(
            rx.ui.flex(
                rx.ui.text("Warehouse sync", weight="medium", size="2"),
                rx.ui.text(
                    "Inventory last synced 4 minutes ago.",
                    size="1",
                    color_scheme="gray",
                ),
                rx.ui.progress(value=82, size="1"),
                direction="column",
                spacing="2",
            ),
            size="1",
            variant="surface",
        ),
        direction="column",
        spacing="4",
        style={"height": "100%", "padding": tokens.space[4]},
    )


def sidebar() -> rx.Component:
    """The sidebar of wide screens.

    Returns:
        The fixed sidebar.
    """
    return rx.el.aside(
        rx.ui.box(
            sidebar_body(),
            style={"position": "sticky", "top": "0", "height": "100vh"},
        ),
        style={
            "display": rx.breakpoints(initial="none", sm="block"),
            "width": SIDEBAR_WIDTH,
            "flex_shrink": "0",
            "border_right": f"1px solid {tokens.gray.a[5]}",
            "background_color": tokens.color.panel_solid,
        },
    )


def nav_drawer() -> rx.Component:
    """The menu button and drawer of narrow screens.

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
                rx.ui.drawer.title(
                    "Navigation",
                    style={
                        "position": "absolute",
                        "width": "1px",
                        "height": "1px",
                        "overflow": "hidden",
                        "clip_path": "inset(50%)",
                    },
                ),
                rx.ui.box(sidebar_body(), style={"width": "100%"}),
                rx.ui.drawer.close(
                    rx.ui.icon_button(
                        rx.icon("x", size=18),
                        variant="ghost",
                        color_scheme="gray",
                        aria_label="Close navigation",
                    ),
                    style={
                        "position": "absolute",
                        "top": tokens.space[4],
                        "right": tokens.space[3],
                    },
                ),
                style={
                    "position": "fixed",
                    "top": "0",
                    "left": "0",
                    "bottom": "0",
                    "width": "280px",
                    "max_width": "85vw",
                    "background_color": tokens.color.panel_solid,
                    "box_shadow": tokens.shadow[5],
                    "z_index": "50",
                },
            ),
        ),
        direction="left",
        open=ShellState.nav_open,
        on_open_change=ShellState.set_nav_open,
    )


def user_menu() -> rx.Component:
    """The avatar button and its menu.

    Returns:
        The user menu.
    """
    return rx.ui.dropdown_menu.root(
        rx.ui.dropdown_menu.trigger(
            rx.ui.button(
                rx.ui.avatar(fallback="JA", size="1", radius="full", variant="solid"),
                rx.ui.text(
                    "Jordan Avery",
                    size="2",
                    weight="medium",
                    style={"display": rx.breakpoints(initial="none", xs="inline")},
                ),
                rx.icon("chevron-down", size=14),
                variant="ghost",
                color_scheme="gray",
                aria_label="Account menu",
                style={"gap": tokens.space[2]},
            ),
        ),
        rx.ui.dropdown_menu.content(
            rx.ui.box(
                rx.ui.text("Jordan Avery", size="2", weight="medium", as_="div"),
                rx.ui.text(
                    "jordan@northwind.example", size="1", color_scheme="gray", as_="div"
                ),
                style={
                    "padding": f"{tokens.space[1]} {tokens.space[3]} {tokens.space[2]}"
                },
            ),
            rx.ui.dropdown_menu.separator(),
            rx.ui.dropdown_menu.item(
                rx.icon("user", size=14), "Profile", on_click=rx.redirect("/settings")
            ),
            rx.ui.dropdown_menu.item(
                rx.icon("settings", size=14),
                "Settings",
                on_click=rx.redirect("/settings"),
            ),
            rx.ui.dropdown_menu.separator(),
            rx.ui.dropdown_menu.item(
                rx.icon("log-out", size=14), "Sign out", color_scheme="red"
            ),
            align="end",
            style={"min_width": "220px"},
        ),
    )


def top_bar() -> rx.Component:
    """The bar above every page.

    Returns:
        The search, the color mode toggle and the user menu.
    """
    return rx.el.header(
        nav_drawer(),
        rx.ui.form(
            rx.ui.input(
                rx.ui.input.slot(rx.icon("search", size=16)),
                name="q",
                type="search",
                placeholder="Search…",
                size="2",
                aria_label="Search orders",
                style={"width": "100%"},
            ),
            on_submit=ShellState.search,
            reset_on_submit=True,
            role="search",
            style={"flex": "1", "max_width": "420px"},
        ),
        rx.ui.spacer(),
        rx.ui.color_mode.button(variant="ghost", color_scheme="gray"),
        user_menu(),
        style={
            "position": "sticky",
            "top": "0",
            "z_index": "10",
            "display": "flex",
            "align_items": "center",
            "gap": tokens.space[3],
            "height": "60px",
            "padding": rx.breakpoints(initial="0 12px", sm="0 24px"),
            "border_bottom": f"1px solid {tokens.gray.a[5]}",
            "background_color": tokens.color.panel_solid,
        },
    )


def notice() -> rx.Component:
    """The notice in the corner, while there is one.

    Returns:
        A live region holding the notice.
    """
    return rx.ui.box(
        rx.cond(
            NoticeState.message != "",
            rx.ui.callout.root(
                rx.ui.callout.icon(rx.icon("circle-check", size=16)),
                rx.ui.callout.text(NoticeState.message),
                rx.ui.icon_button(
                    rx.icon("x", size=14),
                    size="1",
                    variant="ghost",
                    color_scheme="gray",
                    aria_label="Dismiss",
                    on_click=NoticeState.dismiss,
                ),
                color_scheme=rx.match(
                    NoticeState.tone, ("red", "red"), ("blue", "blue"), "grass"
                ),
                variant="surface",
                style={
                    "align_items": "center",
                    "box_shadow": tokens.shadow[4],
                    "background_color": tokens.color.panel_solid,
                },
            ),
        ),
        role="status",
        aria_live="polite",
        style={
            "position": "fixed",
            "bottom": "20px",
            "right": "20px",
            "left": rx.breakpoints(initial="20px", xs="auto"),
            "z_index": "100",
            "max_width": "420px",
        },
    )


def page(title: str, subtitle: str, *actions: rx.Component) -> Callable:
    """Wrap a page body in the shell.

    Args:
        title: The heading of the page.
        subtitle: The line under the heading.
        *actions: Buttons beside the heading.

    Returns:
        A decorator that turns a body function into a page function.
    """

    def wrap(body: Callable[[], rx.Component]) -> Callable[[], rx.Component]:
        def render() -> rx.Component:
            return rx.ui.flex(
                sidebar(),
                rx.ui.flex(
                    top_bar(),
                    rx.el.main(
                        rx.ui.flex(
                            rx.ui.flex(
                                rx.ui.box(
                                    rx.ui.heading(title, size="6", as_="h1"),
                                    rx.ui.text(
                                        subtitle, size="2", color_scheme="gray", as_="p"
                                    ),
                                ),
                                rx.ui.flex(*actions, spacing="2"),
                                justify="between",
                                align="end",
                                wrap="wrap",
                                spacing="3",
                            ),
                            body(),
                            direction="column",
                            spacing="5",
                            style={
                                "max_width": "1280px",
                                "margin": "0 auto",
                                "width": "100%",
                            },
                        ),
                        style={
                            "padding": rx.breakpoints(initial="16px", sm="24px 32px"),
                            "flex": "1",
                        },
                    ),
                    direction="column",
                    style={"flex": "1", "min_width": "0"},
                ),
                notice(),
                style={
                    "min_height": "100vh",
                    "background_color": tokens.gray[2],
                },
            )

        render.__name__ = body.__name__
        return render

    return wrap
