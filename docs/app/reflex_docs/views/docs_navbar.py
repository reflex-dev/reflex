import reflex as rx
import reflex_components_internal as ui
from reflex_site_shared.constants import REFLEX_ASSETS_CDN, REFLEX_URL

from reflex_docs import sections
from reflex_docs.components.docpage.navbar.buttons.actions import (
    demo_button,
    github_button,
)
from reflex_docs.components.docpage.navbar.buttons.sidebar import navbar_sidebar_button
from reflex_docs.components.docpage.navbar.buttons.theme import theme_menu
from reflex_docs.pages.docs import getting_started, platform
from reflex_docs.views.docs_announcement_banner import docs_announcement_banner
from reflex_docs.views.search import search_bar

# The wordmark file's own size, so the browser reserves its ratio before it loads.
WORDMARK_SIZE = {"width": 81, "height": 16}

# DOCS on the wordmark file's own grid: 3-unit pixels, from 1 to 16 down.
_DOCS_LETTERS = (
    "M0 1h9v3h3v9H9v3H0zM3 4v9h6V4z"
    "M15 1h12v15H15zM18 4v9h6V4z"
    "M30 1h9v3h-6v9h6v3h-9z"
    "M42 1h9v3h-6v3h6v9h-9v-3h6v-3h-6z"
)


def logo() -> rx.Component:
    """Link the wordmark and the word Docs to their respective overviews.

    Returns:
        The Reflex wordmark and the word Docs, each its own link.
    """
    focus_class = "rounded-sm focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ring"
    return rx.el.div(
        rx.el.elements.a(
            rx.image(
                src=f"{REFLEX_ASSETS_CDN}logos/light/reflex.svg",
                alt="Reflex Logo",
                custom_attrs=WORDMARK_SIZE,
                class_name="docs-navbar-wordmark block w-auto shrink-0 dark:hidden",
            ),
            rx.image(
                src=f"{REFLEX_ASSETS_CDN}logos/dark/reflex.svg",
                alt="Reflex Logo",
                custom_attrs=WORDMARK_SIZE,
                class_name="docs-navbar-wordmark hidden w-auto shrink-0 dark:block",
            ),
            href=REFLEX_URL,
            aria_label="Reflex home",
            class_name=focus_class,
        ),
        rx.el.a(
            rx.el.svg(
                rx.el.path(d=_DOCS_LETTERS, fill_rule="evenodd"),
                view_box="0 0 51 16",
                fill="currentColor",
                aria_hidden=True,
            ),
            href="/",
            aria_label="Docs overview",
            class_name=ui.cn("docs-navbar-docs", focus_class),
        ),
        class_name="docs-navbar-brand flex shrink-0 flex-row items-center",
    )


def menu_item(
    text: str,
    href: str,
    active: rx.Var[bool] | bool = False,
    external: bool = False,
) -> rx.Component:
    """Render a section link using the docs router or an explicit external URL.

    Args:
        text: Visible section name.
        href: Destination relative to the docs mount, or a complete external path.
        active: Whether the current page belongs to this section.
        external: Whether the destination must bypass the docs router.

    Returns:
        A navigation item containing one focusable link.
    """
    anchor = rx.el.elements.a if external else rx.el.a

    return ui.navigation_menu.item(
        anchor(
            text,
            href=href,
            aria_current=rx.cond(active, "page", None),
            class_name=ui.cn(
                "docs-navbar-link relative inline-flex h-full items-center whitespace-nowrap transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-2 focus-visible:-outline-offset-4 focus-visible:outline-ring",
                rx.cond(
                    active,
                    "font-medium text-foreground",
                    "font-normal text-muted-foreground hover:text-foreground",
                ),
            ),
        ),
        class_name="flex h-full items-center",
    )


def navigation_menu(
    active_tab: rx.Var[str] | str = "",
    nav_sidebar: rx.Var[rx.Component] | rx.Component | None = None,
) -> rx.Component:
    """Render the docs section links, search, and responsive navigation actions.

    Args:
        active_tab: The navbar tab of the current page (see ``reflex_docs.sections``),
            or an empty string when no section is current.
        nav_sidebar: Page navigation of the current section for the phone menu.

    Returns:
        The navigation menu holding the section links and header actions.
    """
    return ui.navigation_menu.root(
        ui.navigation_menu.list(
            menu_item("Overview", "/", active_tab == sections.OVERVIEW),
            menu_item("Platform", platform.index.path, active_tab == sections.PLATFORM),
            menu_item(
                "Framework",
                getting_started.introduction.path,
                active_tab == sections.FRAMEWORK,
            ),
            menu_item(
                "XY Charts",
                sections.XY_DOCS_URL,
                active_tab == sections.XY,
                external=True,
            ),
            class_name="docs-navbar-sections hidden xl:flex m-0 h-full list-none flex-row items-center gap-7",
        ),
        ui.navigation_menu.list(
            ui.navigation_menu.item(
                search_bar(),
                unstyled=True,
                class_name="docs-navbar-search flex items-center",
            ),
            ui.navigation_menu.item(
                rx.el.div(
                    github_button(), theme_menu(), class_name="docs-navbar-joined"
                ),
                unstyled=True,
                class_name="xl:flex hidden",
            ),
            ui.navigation_menu.item(
                demo_button(),
                unstyled=True,
                class_name="xl:flex hidden",
            ),
            ui.navigation_menu.item(
                navbar_sidebar_button(active_tab, nav_sidebar),
                class_name="docs-navbar-mobile xl:hidden flex",
                unstyled=True,
            ),
            class_name="docs-navbar-actions m-0 flex h-full shrink-0 list-none flex-row items-center",
        ),
        unstyled=True,
        class_name="docs-navbar-nav flex h-full min-w-0 w-full flex-row items-center justify-end gap-4 font-sans xl:justify-between",
    )


@rx.memo
def docs_navbar(
    children: rx.Var[rx.Component], active_tab: rx.vars.StringVar[str]
) -> rx.Component:
    """Render the docs header below the announcement strip.

    The current tab is a prop computed per route at build time, so prerendered
    HTML marks it without waiting for the router to hydrate.

    Args:
        children: Page navigation of the current section, shown in the phone menu.
            Pages without a sidebar pass none.
        active_tab: The navbar tab of the current page (see ``reflex_docs.sections``),
            or an empty string when no section is current.

    Returns:
        The fixed header frame with the announcement banner above the navbar.
    """
    return rx.el.div(
        docs_announcement_banner(),
        rx.el.header(
            rx.el.div(
                logo(),
                navigation_menu(active_tab, children),
                class_name="docs-navbar-inner mx-auto flex h-full w-full min-w-0 flex-row items-center justify-between",
            ),
            class_name="docs-navbar-header flex w-full items-center",
        ),
        class_name="docs-nav-frame fixed top-0 z-[9999] flex w-full flex-col self-center",
    )
