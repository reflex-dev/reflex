"""Docs-specific primary navigation for compact screens."""

import reflex as rx
from reflex_site_shared.views.sidebar import docs_sidebar_drawer

from reflex_docs import sections
from reflex_docs.components.docpage.navbar.buttons.actions import (
    demo_button,
    github_button,
)
from reflex_docs.components.docpage.navbar.buttons.theme import stroke_icon, theme_row

# A native disclosure ignores Escape; close it and return focus to the toggle,
# since the focused link would otherwise be hidden.
_CLOSE_ON_ESCAPE = rx.vars.FunctionStringVar.create(
    "(event) => {"
    " const menu = event.currentTarget;"
    ' if (event.key !== "Escape" || !menu.open) return;'
    " menu.open = false;"
    ' menu.querySelector("summary").focus();'
    " }"
)

_CLOSE_ON_FOCUS_LEAVE = rx.vars.FunctionStringVar.create(
    "(event) => { if (event.relatedTarget && "
    "!event.currentTarget.contains(event.relatedTarget)) "
    "event.currentTarget.open = false; }"
)

# Links to the page already open do not reload it, so close the menu for them.
_CLOSE_ON_LINK = rx.vars.FunctionStringVar.create(
    '(event) => { if (event.target.closest("a")) event.currentTarget.open = false; }'
)


def navbar_sidebar_button(
    active_tab: rx.Var[str] | str = "",
    nav_sidebar: rx.Var[rx.Component] | rx.Component | None = None,
) -> rx.Component:
    """Render a native disclosure with the same destinations as desktop docs.

    Args:
        active_tab: The navbar tab of the current page (see ``reflex_docs.sections``),
            or an empty string when no section is current.
        nav_sidebar: Page navigation of the current section. It mounts only while
            the menu is open, so prerendered pages do not repeat the sidebar.

    Returns:
        A keyboard-accessible docs navigation menu.
    """
    # The pages package imports this module, so its routes load at call time.
    from reflex_docs.pages.docs import getting_started, platform

    is_open = rx.client_state(False, prefix="docsMenu")
    track_open = rx.vars.FunctionStringVar.create(
        "(event) => { if (event.target === event.currentTarget)"
        f" {is_open.set!s}(event.currentTarget.open); }}",
        _var_data=is_open.set._get_all_var_data(),
    )
    has_pages = (
        nav_sidebar.bool()
        if isinstance(nav_sidebar, rx.Var)
        else nav_sidebar is not None
    )
    return rx.el.details(
        rx.el.summary(
            stroke_icon("M4 8H20M4 16H20", "size-[22px] group-open/docs-menu:hidden"),
            stroke_icon(
                "M6 6L18 18M18 6L6 18",
                "hidden size-[22px] group-open/docs-menu:block",
            ),
            aria_label="Toggle navigation menu",
            class_name="docs-navbar-menu-trigger",
        ),
        rx.el.div(
            rx.el.div(
                *(
                    rx.el.elements.a(
                        label,
                        href=href,
                        aria_current=rx.cond(active_tab == tab, "page", None),
                        class_name="docs-navbar-mobile-link",
                    )
                    for label, href, tab in (
                        ("Overview", "/docs/", sections.OVERVIEW),
                        ("Platform", f"/docs{platform.index.path}", sections.PLATFORM),
                        (
                            "Framework",
                            f"/docs{getting_started.introduction.path}",
                            sections.FRAMEWORK,
                        ),
                        ("XY Charts", sections.XY_DOCS_URL, sections.XY),
                    )
                ),
                class_name="docs-navbar-mobile-tabs",
            ),
            rx.el.div(
                rx.cond(
                    is_open.value,
                    rx.fragment() if nav_sidebar is None else nav_sidebar,
                    rx.fragment(),
                ),
                class_name=rx.cond(
                    has_pages, "docs-navbar-mobile-nav", "docs-navbar-no-pages"
                ),
            ),
            rx.el.div(
                theme_row(),
                rx.el.div(
                    github_button(),
                    demo_button(),
                    class_name="flex items-center justify-between",
                ),
                class_name="docs-navbar-mobile-footer",
            ),
            aria_label="Documentation navigation",
            role="navigation",
            class_name="docs-navbar-mobile-panel",
        ),
        class_name="docs-navbar-menu group/docs-menu",
        custom_attrs={
            "onBlur": _CLOSE_ON_FOCUS_LEAVE,
            "onKeyDown": _CLOSE_ON_ESCAPE,
            "onClick": _CLOSE_ON_LINK,
            "onToggle": track_open,
        },
    )


__all__ = ["docs_sidebar_drawer", "navbar_sidebar_button"]
