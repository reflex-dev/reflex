"""Shell layout and shared components."""

from collections.abc import Callable

import reflex as rx

from dashboard.state import OrdersState, UIState

NAV = [
    ("Overview", "/", "layout-dashboard"),
    ("Orders", "/orders", "shopping-cart"),
    ("Customers", "/customers", "users"),
    ("Settings", "/settings", "settings"),
]
STATUS_COLORS = {
    "Paid": "green",
    "Pending": "amber",
    "Refunded": "gray",
    "Failed": "red",
}
TIER_COLORS = {
    "Platinum": "violet",
    "Gold": "amber",
    "Silver": "gray",
    "Bronze": "brown",
}
SIDEBAR_WIDTH = "240px"


def status_badge(status: rx.Var[str]) -> rx.Component:
    """A coloured badge for an order status.

    Args:
        status: The status.

    Returns:
        The badge.
    """
    return rx.badge(
        status,
        color_scheme=rx.match(status, *STATUS_COLORS.items(), "gray"),
        variant="soft",
        radius="full",
    )


def tier_badge(tier: rx.Var[str]) -> rx.Component:
    """A coloured badge for a customer tier.

    Args:
        tier: The tier.

    Returns:
        The badge.
    """
    return rx.badge(
        tier,
        color_scheme=rx.match(tier, *TIER_COLORS.items(), "gray"),
        variant="surface",
    )


def field(
    label: str, control: rx.Component, html_for: str, *extra: rx.Component
) -> rx.Component:
    """A labelled form control.

    Args:
        label: The label text.
        control: The control; its id must be html_for.
        html_for: The control's id.
        extra: Hint or error text shown below the control.

    Returns:
        The labelled control.
    """
    return rx.flex(
        rx.el.label(rx.text(label, size="2", weight="medium"), html_for=html_for),
        control,
        *extra,
        direction="column",
        spacing="1",
        width="100%",
    )


def page_header(title: str, subtitle: str, *actions: rx.Component) -> rx.Component:
    """The title row at the top of a page.

    Args:
        title: The page title.
        subtitle: A short description.
        actions: Buttons shown on the right.

    Returns:
        The header.
    """
    return rx.flex(
        rx.box(
            rx.heading(title, size="7", weight="bold", as_="h1"),
            rx.text(subtitle, size="2", color_scheme="gray"),
        ),
        rx.flex(*actions, spacing="2", align="center"),
        justify="between",
        align=rx.breakpoints(initial="start", sm="end"),
        direction=rx.breakpoints(initial="column", sm="row"),
        spacing="3",
        width="100%",
    )


def _nav_item(label: str, href: str, icon: str) -> rx.Component:
    active = rx.State.router.url.path == href
    return rx.link(
        rx.flex(
            rx.icon(icon, size=18),
            rx.text(label, size="2", weight="medium"),
            align="center",
            spacing="3",
            padding_x="12px",
            padding_y="8px",
            border_radius="var(--radius-3)",
            background=rx.cond(active, rx.color("accent", 3), "transparent"),
            color=rx.cond(active, rx.color("accent", 11), rx.color("gray", 11)),
            _hover={"background": rx.color("gray", 3), "color": rx.color("gray", 12)},
        ),
        href=href,
        underline="none",
        aria_current=rx.cond(active, "page", "false"),
        on_click=UIState.set_nav_open(False),
    )


def _brand() -> rx.Component:
    return rx.flex(
        rx.center(
            rx.icon("package", size=18, color="white"),
            width="32px",
            height="32px",
            border_radius="var(--radius-3)",
            background=rx.color("accent", 9),
        ),
        rx.box(
            rx.text("Northwind Ops", size="3", weight="bold", as_="div"),
            rx.text("Operations", size="1", color_scheme="gray", as_="div"),
        ),
        align="center",
        spacing="3",
    )


def _nav_body() -> rx.Component:
    return rx.flex(
        _brand(),
        rx.el.nav(
            rx.flex(
                *[_nav_item(*item) for item in NAV], direction="column", spacing="1"
            ),
            aria_label="Main",
        ),
        rx.spacer(),
        rx.card(
            rx.flex(
                rx.icon("life-buoy", size=18, color=rx.color("accent", 11)),
                rx.text("Need help?", size="2", weight="medium"),
                spacing="2",
                align="center",
            ),
            rx.text(
                "Ops handbook and on-call contacts.", size="1", color_scheme="gray"
            ),
            variant="surface",
            size="1",
        ),
        direction="column",
        spacing="6",
        padding="20px 16px",
        height="100%",
    )


def sidebar() -> rx.Component:
    """The desktop sidebar, hidden below 768px.

    Returns:
        The sidebar.
    """
    return rx.box(
        rx.box(_nav_body(), height="100vh", position="sticky", top="0"),
        display=["none", "none", "block"],
        width=SIDEBAR_WIDTH,
        flex_shrink="0",
        border_right=f"1px solid {rx.color('gray', 4)}",
        background=rx.color("gray", 2),
    )


def mobile_nav() -> rx.Component:
    """The menu button and navigation drawer shown below 768px.

    Returns:
        The drawer.
    """
    return rx.drawer.root(
        rx.drawer.trigger(
            rx.icon_button(
                rx.icon("menu", size=20),
                variant="ghost",
                color_scheme="gray",
                aria_label="Open navigation",
                display=["inline-flex", "inline-flex", "none"],
                margin="0",
            )
        ),
        rx.drawer.overlay(z_index="40", background="rgba(0, 0, 0, 0.4)"),
        rx.drawer.portal(
            rx.drawer.content(
                rx.drawer.title("Navigation", style=_SR_ONLY),
                rx.drawer.description("Go to a page", style=_SR_ONLY),
                rx.drawer.close(
                    rx.icon_button(
                        rx.icon("x", size=18),
                        variant="ghost",
                        color_scheme="gray",
                        aria_label="Close navigation",
                    ),
                    position="absolute",
                    top="20px",
                    right="16px",
                ),
                _nav_body(),
                position="fixed",
                top="0",
                left="0",
                bottom="0",
                width="280px",
                max_width="85vw",
                z_index="50",
                background=rx.color("gray", 1),
                border_right=f"1px solid {rx.color('gray', 4)}",
                outline="none",
            )
        ),
        direction="left",
        open=UIState.nav_open,
        on_open_change=UIState.set_nav_open,
    )


_SR_ONLY = {
    "position": "absolute",
    "width": "1px",
    "height": "1px",
    "overflow": "hidden",
    "clip": "rect(0 0 0 0)",
    "white_space": "nowrap",
}


def _search() -> rx.Component:
    return rx.form(
        rx.input(
            rx.input.slot(rx.icon("search", size=16)),
            placeholder="Search orders…",
            name="q",
            type="search",
            aria_label="Search orders",
            width="100%",
            size="2",
        ),
        on_submit=OrdersState.global_search,
        reset_on_submit=True,
        width="100%",
        max_width="380px",
        role="search",
    )


def _user_menu() -> rx.Component:
    return rx.dropdown_menu.root(
        rx.dropdown_menu.trigger(
            rx.button(
                rx.avatar(fallback="JA", size="2", radius="full", variant="solid"),
                rx.box(
                    rx.text("Jordan Avery", size="2", weight="medium", as_="div"),
                    rx.text("Admin", size="1", color_scheme="gray", as_="div"),
                    text_align="left",
                    display=["none", "none", "block"],
                ),
                rx.icon("chevron-down", size=14, color=rx.color("gray", 10)),
                variant="ghost",
                color_scheme="gray",
                height="auto",
                padding="4px 8px",
                margin="0",
                aria_label="Open user menu",
            )
        ),
        rx.dropdown_menu.content(
            rx.box(
                rx.text("Jordan Avery", size="2", weight="medium", as_="div"),
                rx.text(
                    "jordan@northwind.example", size="1", color_scheme="gray", as_="div"
                ),
                padding="6px 12px 8px",
            ),
            rx.dropdown_menu.separator(),
            rx.dropdown_menu.item(
                rx.icon("user", size=16), "Profile", on_click=rx.redirect("/settings")
            ),
            rx.dropdown_menu.item(
                rx.icon("settings", size=16),
                "Settings",
                on_click=rx.redirect("/settings"),
            ),
            rx.dropdown_menu.separator(),
            rx.dropdown_menu.item(
                rx.icon("log-out", size=16),
                "Sign out",
                color="red",
                on_click=UIState.sign_out,
            ),
            align="end",
            min_width="220px",
        ),
    )


def topbar() -> rx.Component:
    """The top bar with search, colour mode toggle and user menu.

    Returns:
        The top bar.
    """
    return rx.flex(
        mobile_nav(),
        _search(),
        rx.spacer(),
        rx.icon_button(
            rx.color_mode_cond(rx.icon("moon", size=18), rx.icon("sun", size=18)),
            on_click=rx.toggle_color_mode,
            variant="ghost",
            color_scheme="gray",
            aria_label="Toggle dark mode",
            margin="0",
        ),
        _user_menu(),
        as_="header",
        align="center",
        spacing="3",
        height="64px",
        padding_x=["16px", "16px", "24px"],
        position="sticky",
        top="0",
        z_index="10",
        border_bottom=f"1px solid {rx.color('gray', 4)}",
        background=rx.color("gray", 1),
    )


def shell(content: Callable[[], rx.Component]) -> Callable[[], rx.Component]:
    """Wrap a page in the app shell.

    Args:
        content: The page body function.

    Returns:
        The page function.
    """

    def page() -> rx.Component:
        return rx.flex(
            rx.link(
                "Skip to content",
                href="#main",
                position="absolute",
                left="8px",
                top="-48px",
                z_index="100",
                padding="8px 12px",
                background=rx.color("accent", 9),
                color="white",
                border_radius="var(--radius-2)",
                _focus={"top": "8px"},
            ),
            sidebar(),
            rx.flex(
                topbar(),
                rx.el.main(
                    rx.flex(
                        content(),
                        direction="column",
                        spacing="5",
                        width="100%",
                        max_width="1280px",
                        margin_x="auto",
                    ),
                    id="main",
                    tab_index=-1,
                    padding=["16px", "16px", "24px 32px"],
                    flex="1",
                    outline="none",
                ),
                direction="column",
                flex="1",
                min_width="0",
            ),
            min_height="100vh",
        )

    page.__name__ = content.__name__
    return page
