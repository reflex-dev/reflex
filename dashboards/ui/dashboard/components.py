"""The shell of the dashboard and the pieces the pages share."""

import reflex as rx
from reflex_components_ui.style import StyleProps

from dashboard.state import OrdersState, UIState

t = rx.ui.tokens

NAV = [
    ("Overview", "/", "layout-dashboard"),
    ("Orders", "/orders", "shopping-bag"),
    ("Customers", "/customers", "users"),
    ("Settings", "/settings", "settings"),
]
SIDEBAR_WIDTH = "240px"

STATUS_COLORS = {
    "Paid": "grass",
    "Pending": "amber",
    "Refunded": "gray",
    "Failed": "red",
}
TIER_COLORS = {
    "Platinum": "violet",
    "Gold": "amber",
    "Silver": "gray",
    "Bronze": "bronze",
}

FOCUS_RING: StyleProps = {
    ":focus-visible": {
        "outline": f"2px solid {t.focus[8]}",
        "outline_offset": "2px",
    }
}


def status_badge(status: rx.Var[str]) -> rx.Component:
    """A badge coloured by order status.

    Each status renders its own badge with a literal colour, so only the four
    colour scales it uses are imported.

    Args:
        status: The status.

    Returns:
        The badge.
    """
    return rx.match(
        status,
        *[
            (name, rx.ui.badge(name, color_scheme=color, variant="soft", radius="full"))  # pyright: ignore[reportArgumentType]
            for name, color in STATUS_COLORS.items()
        ],
        rx.ui.badge(status, color_scheme="gray", variant="soft", radius="full"),
    )


def tier_badge(tier: rx.Var[str]) -> rx.Component:
    """A badge coloured by customer tier.

    Args:
        tier: The tier.

    Returns:
        The badge.
    """
    return rx.match(
        tier,
        *[
            (name, rx.ui.badge(name, color_scheme=color, variant="surface"))  # pyright: ignore[reportArgumentType]
            for name, color in TIER_COLORS.items()
        ],
        rx.ui.badge(tier, variant="surface"),
    )


def nav_link(label: str, href: str, icon: str) -> rx.Component:
    """One item of the navigation.

    Args:
        label: The text.
        href: The route.
        icon: The lucide icon name.

    Returns:
        The link, highlighted on its own page.
    """
    base: StyleProps = {
        "display": "flex",
        "align_items": "center",
        "gap": t.space[3],
        "padding": f"{t.space[2]} {t.space[3]}",
        "border_radius": t.radius[3],
        "font_size": t.font_size[2],
        "font_weight": t.font_weight.medium,
        "text_decoration": "none",
        **FOCUS_RING,
    }
    content = [rx.icon(icon, size=18, aria_hidden="true"), label]
    return rx.cond(
        rx.State.router.url.path == href,
        rx.ui.link(
            *content,
            href=href,
            aria_current="page",
            underline="none",
            on_click=UIState.set_nav_open(False),
            style={**base, "color": t.accent[11], "background_color": t.accent.a[3]},
        ),
        rx.ui.link(
            *content,
            href=href,
            underline="none",
            on_click=UIState.set_nav_open(False),
            style={
                **base,
                "color": t.gray[11],
                "_hover": {"color": t.gray[12], "background_color": t.gray.a[3]},
            },
        ),
    )


def brand() -> rx.Component:
    """The logo and name of the app.

    Returns:
        The brand mark.
    """
    return rx.ui.flex(
        rx.ui.center(
            rx.icon("package-2", size=18, color="white", aria_hidden="true"),
            style={
                "width": "32px",
                "height": "32px",
                "border_radius": t.radius[3],
                "background_color": t.accent[9],
                "flex_shrink": 0,
            },
        ),
        rx.ui.flex(
            rx.ui.text("Northwind Ops", size="3", weight="bold"),
            rx.ui.text("Operations", size="1", color_scheme="gray"),
            direction="column",
        ),
        align="center",
        spacing="3",
    )


def sidebar_body() -> rx.Component:
    """What the sidebar and the mobile drawer both show.

    Returns:
        The navigation column.
    """
    return rx.ui.flex(
        rx.ui.box(brand(), style={"padding": f"{t.space[2]} {t.space[2]}"}),
        rx.el.nav(
            rx.ui.flex(
                *[nav_link(*item) for item in NAV],
                direction="column",
                spacing="1",
            ),
            aria_label="Main",
        ),
        rx.ui.spacer(),
        rx.ui.card(
            rx.ui.flex(
                rx.ui.text("Fulfilment SLA", size="2", weight="medium"),
                rx.ui.progress(value=92, size="1", aria_label="SLA 92%"),
                rx.ui.text(
                    "92% shipped within 24h this week", size="1", color_scheme="gray"
                ),
                direction="column",
                spacing="2",
            ),
            variant="surface",
            size="1",
        ),
        direction="column",
        spacing="5",
        style={"height": "100%", "padding": t.space[4]},
    )


def sidebar() -> rx.Component:
    """The fixed sidebar of wide screens.

    Returns:
        The sidebar, hidden below 768px.
    """
    return rx.el.aside(
        rx.ui.box(
            sidebar_body(),
            style={"position": "sticky", "top": "0", "height": "100vh"},
        ),
        style={
            "display": rx.breakpoints(initial="none", sm="block"),
            "align_self": "stretch",
            "flex_shrink": "0",
            "width": SIDEBAR_WIDTH,
            "border_right": f"1px solid {t.gray.a[5]}",
            "background_color": t.color.panel_solid,
            "z_index": "10",
        },
    )


def mobile_nav() -> rx.Component:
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
                        "clip": "rect(0 0 0 0)",
                    },
                ),
                rx.ui.drawer.close(
                    rx.ui.icon_button(
                        rx.icon("x", size=18),
                        variant="ghost",
                        color_scheme="gray",
                        aria_label="Close navigation",
                    ),
                    style={
                        "position": "absolute",
                        "top": t.space[4],
                        "right": t.space[4],
                    },
                ),
                sidebar_body(),
                style={
                    "top": "0",
                    "left": "0",
                    "right": "auto",
                    "height": "100%",
                    "width": "280px",
                    "max_width": "85vw",
                    "background_color": t.color.panel_solid,
                    "border_right": f"1px solid {t.gray.a[5]}",
                },
            ),
        ),
        direction="left",
        open=UIState.nav_open,
        on_open_change=UIState.set_nav_open,
    )


def user_menu() -> rx.Component:
    """The avatar button and its menu.

    Returns:
        The dropdown menu.
    """
    return rx.ui.dropdown_menu.root(
        rx.ui.dropdown_menu.trigger(
            rx.ui.button(
                rx.ui.avatar(fallback="JR", size="2", radius="full", variant="solid"),
                rx.ui.text(
                    "Jordan",
                    size="2",
                    weight="medium",
                    style={"display": rx.breakpoints(initial="none", xs="inline")},
                ),
                rx.icon("chevron-down", size=14, aria_hidden="true"),
                variant="ghost",
                color_scheme="gray",
                aria_label="Account menu for Jordan Rivera",
                style={
                    "padding": f"{t.space[1]} {t.space[2]}",
                    "gap": t.space[2],
                    "height": "auto",
                },
            ),
        ),
        rx.ui.dropdown_menu.content(
            rx.ui.box(
                rx.ui.text("Jordan Rivera", size="2", weight="medium", as_="div"),
                rx.ui.text(
                    "jordan@northwind.example", size="1", color_scheme="gray", as_="div"
                ),
                style={"padding": f"{t.space[2]} {t.space[3]}"},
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
                rx.icon("log-out", size=14),
                "Sign out",
                color_scheme="red",
                on_click=rx.redirect("/"),
            ),
            align="end",
            style={"min_width": "220px"},
        ),
    )


def topbar() -> rx.Component:
    """The bar above every page.

    Returns:
        The header with search, color mode and user menu.
    """
    return rx.el.header(
        rx.ui.flex(
            rx.ui.box(
                mobile_nav(),
                style={"display": rx.breakpoints(initial="block", sm="none")},
            ),
            rx.el.form(
                rx.ui.input(
                    rx.ui.input.slot(rx.icon("search", size=16, aria_hidden="true")),
                    name="q",
                    type="search",
                    placeholder="Search orders…",
                    aria_label="Search orders",
                    variant="soft",
                    color_scheme="gray",
                    style={"width": "100%"},
                ),
                role="search",
                on_submit=OrdersState.submit_global_search,
                reset_on_submit=True,
                style={"flex": "1", "min_width": "0", "max_width": "420px"},
            ),
            rx.ui.spacer(),
            rx.ui.flex(
                rx.ui.color_mode.button(aria_label="Toggle dark mode"),
                rx.ui.separator(orientation="vertical", size="1"),
                user_menu(),
                align="center",
                spacing="3",
            ),
            align="center",
            spacing="3",
            style={"height": "100%"},
        ),
        style={
            "position": "sticky",
            "top": "0",
            "z_index": "5",
            "height": "60px",
            "padding": rx.breakpoints(initial=f"0 {t.space[4]}", sm=f"0 {t.space[6]}"),
            "border_bottom": f"1px solid {t.gray.a[5]}",
            "background_color": t.color.panel_solid,
        },
    )


def page_header(title: str, description: str, *actions: rx.Component) -> rx.Component:
    """The heading of a page with optional actions on the right.

    Args:
        title: The page title.
        description: One line under it.
        *actions: Buttons beside it.

    Returns:
        The header row.
    """
    return rx.ui.flex(
        rx.ui.flex(
            rx.ui.heading(title, as_="h1", size="6", weight="bold"),
            rx.ui.text(description, size="2", color_scheme="gray"),
            direction="column",
            spacing="1",
        ),
        rx.ui.flex(*actions, spacing="2", align="center"),
        justify="between",
        align="end",
        wrap="wrap",
        spacing="3",
    )


def section_title(title: str, subtitle: rx.Var | str = "") -> rx.Component:
    """The title of a card.

    Args:
        title: The title.
        subtitle: A line under it.

    Returns:
        The title block.
    """
    return rx.ui.flex(
        rx.ui.heading(title, as_="h2", size="3", weight="medium"),
        *(
            [rx.ui.text(subtitle, size="1", color_scheme="gray")]
            if isinstance(subtitle, rx.Var) or subtitle
            else []
        ),
        direction="column",
        spacing="1",
    )


def layout(*children: rx.Component) -> rx.Component:
    """Wrap a page in the shell.

    Args:
        *children: The page content.

    Returns:
        The page with its sidebar and top bar.
    """
    return rx.ui.box(
        rx.el.a(
            "Skip to content",
            href="#main",
            style={
                "position": "absolute",
                "left": "-9999px",
                "z_index": "100",
                "padding": t.space[2],
                "background_color": t.color.panel_solid,
                ":focus": {"left": t.space[2], "top": t.space[2]},
            },
        ),
        sidebar(),
        rx.ui.box(
            topbar(),
            rx.el.main(
                rx.ui.flex(
                    *children,
                    direction="column",
                    spacing="5",
                    style={"max_width": "1280px", "margin": "0 auto"},
                ),
                id="main",
                tab_index=-1,
                style={
                    "padding": rx.breakpoints(initial=t.space[4], sm=t.space[6]),
                    "outline": "none",
                },
            ),
            style={"flex": "1", "min_width": "0", "min_height": "100vh"},
        ),
        style={
            "display": "flex",
            "align_items": "flex-start",
            "min_height": "100vh",
            "background_color": t.gray[2],
        },
    )
