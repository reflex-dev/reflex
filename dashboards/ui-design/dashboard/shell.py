"""The app shell: sidebar, drawer, top bar and page frame."""

import reflex as rx
from reflex_components_ui.style import StyleProps, unchecked

from .icons import icon
from .state import ShellState
from .theme import EYEBROW, HAIRLINE, PAPER, TOKENS

NAV = [
    ("Overview", "/", "overview"),
    ("Orders", "/orders", "orders"),
    ("Customers", "/customers", "customers"),
    ("Settings", "/settings", "settings"),
]

_FOCUS: StyleProps = {
    ":focus-visible": {"outline": "2px solid var(--accent-9)", "outline_offset": "-2px"}
}


def nav_link(label: str, href: str, glyph: str) -> rx.Component:
    """One item of the navigation, marked current on its own page.

    Args:
        label: The text.
        href: The route.
        glyph: The icon.

    Returns:
        The link.
    """
    path = rx.State.router.page.path
    active = path == href if href != "/" else (path == "/") | (path == "/index")
    return rx.ui.link(
        icon(glyph, 16),
        label,
        href=href,
        underline="none",
        on_click=ShellState.set_nav_open(False),
        custom_attrs={"aria-current": rx.cond(active, "page", "false")},
        style=unchecked({
            "display": "flex",
            "align_items": "center",
            "gap": "10px",
            "height": "32px",
            "padding": "0 10px",
            "border_radius": "2px",
            "font_size": "14px",
            "font_weight": "500",
            "color": "var(--gray-11)",
            "border_left": "2px solid transparent",
            ":hover": {"background_color": "var(--gray-3)", "color": "var(--ink)"},
            "[aria-current=page]": {
                "color": "var(--accent-11)",
                "background_color": "var(--accent-3)",
                "border_left": "2px solid var(--accent-9)",
            },
            **_FOCUS,
        }),
    )


def brand() -> rx.Component:
    """The app's name and mark.

    Returns:
        The brand row.
    """
    return rx.ui.flex(
        rx.ui.center(
            icon("logo", 16),
            style={
                "width": "28px",
                "height": "28px",
                "background_color": "var(--accent-9)",
                "color": "#FFFFFF",
                "border_radius": "2px",
            },
        ),
        rx.ui.heading("Northwind Ops", as_="p", size="4", weight="medium"),
        align="center",
        spacing="2",
        style={"height": "56px", "padding": "0 16px", "border_bottom": HAIRLINE},
    )


def nav() -> rx.Component:
    """The navigation list with its section labels.

    Returns:
        The nav element.
    """
    return rx.el.nav(
        rx.ui.text("Workspace", style={**EYEBROW, "padding": "0 12px 8px"}),
        *[nav_link(*item) for item in NAV[:3]],
        rx.ui.text("Account", style={**EYEBROW, "padding": "16px 12px 8px"}),
        nav_link(*NAV[3]),
        aria_label="Main",
        style={
            "display": "flex",
            "flex_direction": "column",
            "gap": "2px",
            "padding": "16px 8px",
        },
    )


def sidebar_footer() -> rx.Component:
    """The store the dashboard is for, under the navigation.

    Returns:
        The footer.
    """
    return rx.ui.box(
        rx.ui.text("Store", style=EYEBROW),
        rx.ui.text(
            "Lisbon · EU-West", size="2", weight="medium", style={"margin_top": "4px"}
        ),
        style={"margin_top": "auto", "padding": "16px", "border_top": HAIRLINE},
    )


def sidebar() -> rx.Component:
    """The fixed sidebar of wide screens.

    Returns:
        The sidebar.
    """
    return rx.el.aside(
        rx.ui.flex(
            brand(),
            nav(),
            sidebar_footer(),
            direction="column",
            style={"position": "sticky", "top": "0", "height": "100vh"},
        ),
        style={
            "display": rx.breakpoints(initial="none", sm="block"),
            "border_right": HAIRLINE,
            "background_color": "var(--color-panel-solid)",
        },
    )


def nav_drawer() -> rx.Component:
    """The menu button and drawer that replace the sidebar on narrow screens.

    Returns:
        The drawer.
    """
    return rx.ui.drawer.root(
        rx.ui.drawer.trigger(
            rx.ui.icon_button(
                icon("menu", 18),
                variant="ghost",
                color_scheme="gray",
                aria_label="Open navigation",
                style={"display": rx.breakpoints(initial="inline-flex", sm="none")},
            )
        ),
        rx.ui.drawer.overlay(),
        rx.ui.drawer.portal(
            rx.ui.drawer.content(
                rx.ui.drawer.title(rx.ui.visually_hidden("Navigation")),
                brand(),
                nav(),
                sidebar_footer(),
                style={
                    "width": "260px",
                    "padding": "0",
                    "height": "100%",
                    "display": "flex",
                    "flex_direction": "column",
                    "background_color": "var(--color-panel-solid)",
                    "top": "0",
                    "left": "0",
                    "bottom": "0",
                },
            ),
        ),
        direction="left",
        open=ShellState.nav_open,
        on_open_change=ShellState.set_nav_open,
    )


def search_box() -> rx.Component:
    """The top bar's search, which searches the orders.

    Returns:
        The search form.
    """
    return rx.ui.form(
        rx.ui.text_field(
            rx.ui.text_field.slot(icon("search", 14), side="left"),
            name="q",
            placeholder="Search orders…",
            aria_label="Search orders",
            type="search",
            size="2",
            style={"width": "100%"},
        ),
        on_submit=ShellState.search,
        role="search",
        style={"flex": "1", "max_width": "360px"},
    )


def user_menu() -> rx.Component:
    """The account menu.

    Returns:
        The dropdown menu.
    """
    return rx.ui.dropdown_menu.root(
        rx.ui.dropdown_menu.trigger(
            rx.ui.button(
                rx.ui.avatar(fallback="MR", size="1", radius="small", variant="solid"),
                rx.ui.text(
                    "Morgan Reyes",
                    size="2",
                    style={"display": rx.breakpoints(initial="none", sm="inline")},
                ),
                icon("chevron", 14),
                variant="ghost",
                color_scheme="gray",
                aria_label="Account menu",
                style={"gap": "8px", "padding": "0 6px", "color": "var(--ink)"},
            )
        ),
        rx.ui.dropdown_menu.content(
            rx.ui.dropdown_menu.label("morgan@northwind.example"),
            rx.ui.dropdown_menu.item("Profile", on_select=rx.redirect("/settings")),
            rx.ui.dropdown_menu.item("Settings", on_select=rx.redirect("/settings")),
            rx.ui.dropdown_menu.separator(),
            rx.ui.dropdown_menu.item(
                "Sign out",
                on_select=rx.ui.toast("Signed out", description="See you soon."),
            ),
            align="end",
            style={"min_width": "200px"},
        ),
    )


def top_bar() -> rx.Component:
    """The bar above every page.

    Returns:
        The header.
    """
    return rx.el.header(
        nav_drawer(),
        search_box(),
        rx.ui.spacer(),
        rx.ui.color_mode.button(
            variant="ghost", color_scheme="gray", aria_label="Toggle dark mode"
        ),
        user_menu(),
        style={
            "display": "flex",
            "align_items": "center",
            "gap": "8px",
            "height": "56px",
            "padding": rx.breakpoints(initial="0 12px", sm="0 24px"),
            "border_bottom": HAIRLINE,
            "position": "sticky",
            "top": "0",
            "z_index": "10",
            "background_color": PAPER,
        },
    )


def page(
    title: str,
    subtitle: str,
    *children: rx.Component,
    actions: rx.Component | None = None,
) -> rx.Component:
    """Frame a page in the shell.

    Args:
        title: The page heading.
        subtitle: The line under it.
        *children: The page content.
        actions: Buttons beside the heading.

    Returns:
        The whole page.
    """
    return rx.ui.box(
        rx.el.a(
            "Skip to content",
            href="#main",
            style={
                "position": "absolute",
                "left": "-9999px",
                ":focus": {
                    "left": "8px",
                    "top": "8px",
                    "z_index": "100",
                    "padding": "8px",
                    "background_color": "var(--accent-9)",
                    "color": "#fff",
                },
            },
        ),
        sidebar(),
        rx.ui.box(
            top_bar(),
            rx.el.main(
                rx.ui.flex(
                    rx.ui.box(
                        rx.ui.heading(
                            title,
                            size="7",
                            weight="medium",
                            style={"letter_spacing": "-0.01em"},
                        ),
                        rx.ui.text(
                            subtitle,
                            size="2",
                            style={"color": "var(--muted)", "margin_top": "4px"},
                        ),
                    ),
                    actions or rx.fragment(),
                    justify="between",
                    align="end",
                    wrap="wrap",
                    spacing="3",
                    style={"margin_bottom": "24px"},
                ),
                *children,
                id="main",
                style={
                    "padding": rx.breakpoints(initial="16px", sm="24px 32px"),
                    "max_width": "1360px",
                    "width": "100%",
                    "margin": "0 auto",
                },
            ),
            style={"min_width": "0"},
        ),
        rx.ui.toast.region(side="bottom", align="end"),
        style=[
            TOKENS,
            {
                "display": "grid",
                "grid_template_columns": rx.breakpoints(
                    initial="minmax(0, 1fr)", sm="232px minmax(0, 1fr)"
                ),
                "min_height": "100vh",
                "background_color": PAPER,
                "color": "var(--ink)",
                "font_family": "var(--default-font-family)",
            },
        ],
    )
