"""The app shell: sidebar, top bar and the mobile drawer."""

import reflex as rx

from .state import OrdersState
from .ui import ACCENT, HAIRLINE, LABEL_STYLE, MUTED, SERIF, SR_ONLY

NAV = [
    ("Overview", "/", "layout-dashboard"),
    ("Orders", "/orders", "receipt-text"),
    ("Customers", "/customers", "users"),
    ("Settings", "/settings", "settings-2"),
]
SIDEBAR_WIDTH = "232px"
MOBILE_ONLY = ["flex", "flex", "none"]
DESKTOP_ONLY = ["none", "none", "flex"]


def brand() -> rx.Component:
    """The app's name and mark.

    Returns:
        The brand row.
    """
    return rx.flex(
        rx.box(
            rx.text("N", style={"font_family": SERIF, "font_weight": "600"}),
            width="28px",
            height="28px",
            display="grid",
            place_items="center",
            background=ACCENT,
            color="white",
            border_radius="2px",
            font_size="16px",
        ),
        rx.box(
            rx.text(
                "Northwind Ops",
                style={
                    "font_family": SERIF,
                    "font_size": "18px",
                    "font_weight": "500",
                    "line_height": "20px",
                },
            ),
            rx.text("Operations", style={**LABEL_STYLE, "font_size": "10px"}),
        ),
        gap="10px",
        align="center",
    )


def nav_item(label: str, href: str, icon: str, active: bool) -> rx.Component:
    """One navigation link.

    Args:
        label: The link's text.
        href: Its route.
        icon: Its lucide icon.
        active: Whether it is the current page.

    Returns:
        The link.
    """
    return rx.link(
        rx.icon(icon, size=16, color=ACCENT if active else MUTED),
        rx.text(label, size="2", weight="medium" if active else "regular"),
        href=href,
        underline="none",
        aria_current="page" if active else None,
        style={
            "display": "flex",
            "align_items": "center",
            "gap": "10px",
            "height": "32px",
            "padding": "0 10px",
            "border_radius": "2px",
            "color": "var(--gray-12)",
            "background": "var(--accent-a3)" if active else "transparent",
            "box_shadow": f"inset 2px 0 0 {ACCENT}" if active else "none",
            "_hover": {
                "background": "var(--accent-a3)" if active else "var(--gray-a3)",
            },
        },
    )


def sidebar_content(active: str) -> rx.Component:
    """The sidebar's content, shared by the sidebar and the drawer.

    Args:
        active: The current route.

    Returns:
        The content.
    """
    return rx.flex(
        brand(),
        rx.el.nav(
            rx.text("Workspace", style=LABEL_STYLE, padding="0 10px 8px"),
            rx.flex(
                *[nav_item(*item, active=item[1] == active) for item in NAV],
                direction="column",
                gap="2px",
            ),
            aria_label="Main",
            margin_top="32px",
        ),
        rx.spacer(),
        rx.box(
            rx.text("Store", style=LABEL_STYLE),
            rx.text("Northwind · Main", size="2", margin_top="4px"),
            rx.text("Fiscal week 49", size="1", color=MUTED),
            border_top=HAIRLINE,
            padding="16px 10px 0",
        ),
        direction="column",
        height="100%",
        padding="20px 12px",
    )


def sidebar(active: str) -> rx.Component:
    """The desktop sidebar.

    Args:
        active: The current route.

    Returns:
        The sidebar, hidden below 768px.
    """
    return rx.box(
        rx.box(
            sidebar_content(active),
            height="100vh",
            width="100%",
            position="sticky",
            top="0",
        ),
        display=DESKTOP_ONLY,
        width=SIDEBAR_WIDTH,
        flex_shrink="0",
        border_right=HAIRLINE,
        background="var(--color-panel-solid)",
    )


def mobile_nav(active: str) -> rx.Component:
    """The menu button and the navigation sheet shown below 768px.

    rx.drawer (vaul) reads `document` while rendering, which breaks the
    production prerender, so the sheet is a dialog pinned to the left edge.

    Args:
        active: The current route.

    Returns:
        The dialog with its trigger.
    """
    return rx.dialog.root(
        rx.dialog.trigger(
            rx.icon_button(
                rx.icon("menu", size=18),
                variant="ghost",
                color_scheme="gray",
                aria_label="Open navigation",
            ),
        ),
        rx.dialog.content(
            rx.dialog.title("Navigation", style=SR_ONLY),
            rx.dialog.description("Pages of Northwind Ops", style=SR_ONLY),
            rx.box(
                rx.dialog.close(
                    rx.icon_button(
                        rx.icon("x", size=16),
                        variant="ghost",
                        color_scheme="gray",
                        aria_label="Close navigation",
                    ),
                ),
                position="absolute",
                top="18px",
                right="12px",
            ),
            sidebar_content(active),
            style={
                "position": "fixed",
                "top": "0",
                "left": "0",
                "bottom": "0",
                "width": "272px",
                "max_width": "85vw",
                "max_height": "100vh",
                "padding": "0",
                "margin": "0",
                "border_radius": "0",
                "border": "none",
                "border_right": HAIRLINE,
            },
        ),
    )


def color_mode_toggle() -> rx.Component:
    """The light/dark toggle.

    Returns:
        An icon button.
    """
    return rx.icon_button(
        rx.color_mode_cond(
            light=rx.icon("moon", size=16), dark=rx.icon("sun", size=16)
        ),
        on_click=rx.toggle_color_mode,
        variant="outline",
        color_scheme="gray",
        aria_label="Toggle light and dark mode",
        title="Toggle light and dark mode",
    )


def user_menu() -> rx.Component:
    """The user menu.

    Returns:
        A dropdown menu on the user's avatar.
    """
    return rx.menu.root(
        rx.menu.trigger(
            rx.button(
                rx.avatar(fallback="ME", size="1", radius="small", variant="solid"),
                rx.text("Mara Ellison", size="2", display=DESKTOP_ONLY),
                rx.icon("chevron-down", size=14, color=MUTED),
                variant="ghost",
                color_scheme="gray",
                aria_label="User menu for Mara Ellison",
                style={"padding_left": "4px", "margin_right": "0"},
            ),
        ),
        rx.menu.content(
            rx.box(
                rx.text("Mara Ellison", size="2", weight="medium"),
                rx.text("mara@northwind.example", size="1", color=MUTED),
                padding="6px 8px 8px",
            ),
            rx.menu.separator(),
            rx.menu.item(
                rx.icon("user", size=14), "Profile", on_select=rx.redirect("/settings")
            ),
            rx.menu.item(
                rx.icon("settings-2", size=14),
                "Settings",
                on_select=rx.redirect("/settings"),
            ),
            rx.menu.separator(),
            rx.menu.item(
                rx.icon("log-out", size=14),
                "Sign out",
                on_select=rx.toast.info("Signed out (demo)"),
            ),
            align="end",
            variant="soft",
            size="2",
            min_width="208px",
        ),
    )


def search_field() -> rx.Component:
    """The top bar's search: submitting shows the matching orders.

    Returns:
        A search form.
    """
    return rx.form(
        rx.input(
            rx.input.slot(rx.icon("search", size=14)),
            name="q",
            placeholder="Search orders, customers…",
            type="search",
            aria_label="Search orders",
            width="100%",
        ),
        on_submit=OrdersState.search_from_topbar,
        reset_on_submit=True,
        role="search",
        flex="1",
        max_width="360px",
    )


def topbar(active: str) -> rx.Component:
    """The top bar.

    Args:
        active: The current route.

    Returns:
        The bar.
    """
    return rx.flex(
        rx.box(mobile_nav(active), display=MOBILE_ONLY),
        search_field(),
        rx.spacer(),
        color_mode_toggle(),
        user_menu(),
        align="center",
        spacing="3",
        height="56px",
        padding_x=["16px", "16px", "24px"],
        border_bottom=HAIRLINE,
        position="sticky",
        top="0",
        z_index="10",
        background="var(--color-background)",
    )


def layout(content: rx.Component, active: str) -> rx.Component:
    """Wrap a page in the shell.

    Args:
        content: The page's content.
        active: The page's route.

    Returns:
        The page in the shell.
    """
    return rx.flex(
        sidebar(active),
        rx.box(
            topbar(active),
            rx.el.main(
                content,
                padding=["20px 16px 40px", "20px 16px 40px", "28px 32px 48px"],
                max_width="1280px",
                width="100%",
            ),
            flex="1",
            min_width="0",
        ),
        min_height="100vh",
        background="var(--color-background)",
    )
