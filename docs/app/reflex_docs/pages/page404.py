"""Missing-page view with the docs header, a search field, and common pages."""

import reflex as rx
from reflex_site_shared.route import Route

_ICON_PROPS = {
    "view_box": "0 0 24 24",
    "fill": "none",
    "stroke": "currentColor",
    "stroke_width": "1.6",
    "stroke_linecap": "round",
    "stroke_linejoin": "round",
    "aria_hidden": True,
}

_COMMON_PAGES = (
    (
        "Introduction",
        "Build a counter app in Python.",
        "/docs/getting-started/introduction/",
        "M4 5H10Q12 5 12 7V20Q12 18 10 18H4ZM20 5H14Q12 5 12 7V20Q12 18 14 18H20Z",
    ),
    (
        "Installation",
        "Set up Reflex on your computer.",
        "/docs/getting-started/installation/",
        "M12 4V15M7 10.5L12 15.5L17 10.5M4 20H20",
    ),
    (
        "Components",
        "Browse examples, props and events.",
        "/docs/library/",
        "M4 4H10V10H4ZM14 4H20V10H14ZM4 14H10V20H4ZM14 14H20V20H14Z",
    ),
    (
        "API reference",
        "Look up classes and methods.",
        "/docs/api-reference/",
        "M8 7L3 12L8 17M16 7L21 12L16 17M13.5 5L10.5 19",
    ),
)

_BROKEN_LINK_URL = (
    "https://github.com/reflex-dev/reflex/issues/new"
    "?template=documentation.md&labels=documentation&title=Broken%20docs%20link"
)

# The prerendered page knows neither the missing address nor the keyboard.
_FILL_CLIENT_TEXT = """
document.getElementById('docs-404-address').textContent = window.location.pathname;
if (!/Mac|iPhone|iPad|iPod/.test(navigator.userAgent)) {
  document.getElementById('docs-404-shortcut').textContent = 'Ctrl K';
}
"""
_OPEN_SEARCH = "document.querySelector('.ReflexSearch-button')?.click()"


def _run_in_browser(script: str) -> rx.Var:
    """Build a handler that runs without waiting for the backend connection.

    Args:
        script: JavaScript statements to run.

    Returns:
        The browser-only event handler.
    """
    return rx.Var(f"(() => {{ {script} }})").to(rx.EventChain)


def _icon(path: str) -> rx.Component:
    """Draw one decorative line icon in the current text color.

    Args:
        path: SVG path data on a 24px grid.

    Returns:
        The icon.
    """
    return rx.el.svg(rx.el.path(d=path), **_ICON_PROPS)


def _illustration() -> rx.Component:
    """Draw a base with the outline of the block that is missing from it.

    Returns:
        The decorative illustration.
    """
    return rx.el.svg(
        rx.el.path(
            d="M104.3 37.5L234.8 106.3L135.7 158.5L5.2 89.7Z",
            class_name="docs-404-ground",
        ),
        rx.el.path(d="M31.7 83.6L132.1 136.5V144.5L31.7 91.6Z"),
        rx.el.path(d="M208.3 96.4L132.1 136.5V144.5L208.3 104.4Z"),
        rx.el.path(d="M107.9 43.5L208.3 96.4L132.1 136.5L31.7 83.6Z"),
        rx.el.path(d="M120 62.6L172 90L120 117.4L68 90Z", class_name="docs-404-socket"),
        rx.el.path(
            d="M120 24.6L172 52L120 79.4L68 52ZM68 52V90M172 52V90M120 79.4V117.4M120 24.6V62.6",
            class_name="docs-404-block",
        ),
        view_box="0 0 240 180",
        aria_hidden=True,
        class_name="docs-404-illustration",
    )


def _message() -> rx.Component:
    """Name the missing address and offer search, the docs home, and a report link.

    Returns:
        The message column.
    """
    return rx.el.div(
        rx.el.p(
            id="docs-404-address",
            on_mount=_run_in_browser(_FILL_CLIENT_TEXT),
        ),
        rx.el.h1("Page not found"),
        rx.el.p(
            "This page may have moved, or the address may be wrong. Try searching for it.",
            class_name="docs-404-lead",
        ),
        rx.el.button(
            _icon("M17 17L21 21M19 11A8 8 0 1 1 3 11A8 8 0 1 1 19 11"),
            rx.el.span("Search docs"),
            rx.el.kbd("⌘ K", id="docs-404-shortcut", aria_hidden=True),
            type="button",
            aria_haspopup="dialog",
            on_click=_run_in_browser(_OPEN_SEARCH),
            class_name="docs-404-search",
        ),
        rx.el.div(
            rx.el.elements.a("Go to docs home →", href="/docs/"),
            rx.el.elements.a(
                "Report a broken link",
                href=_BROKEN_LINK_URL,
                target="_blank",
                rel="noopener noreferrer",
            ),
            class_name="docs-404-actions",
        ),
        class_name="docs-404-message",
    )


def not_found() -> rx.Component:
    """Render a recovery path inside the current documentation design.

    Returns:
        Docs navigation, missing-page message, common pages, and the site footer strip.
    """
    # These views depend on the page registry, so load them after registration.
    from reflex_docs.components.docpage.footer import docs_site_footer
    from reflex_docs.views.docs_navbar import docs_navbar

    return rx.el.div(
        # A missing page belongs to no section, so no tab is marked current.
        docs_navbar(active_tab=""),
        rx.el.main(
            rx.el.div(_message(), _illustration(), class_name="docs-404-hero"),
            rx.el.nav(
                *(
                    rx.el.elements.a(
                        _icon(path),
                        rx.el.span(
                            rx.el.strong(f"{title} →"),
                            rx.el.span(description),
                        ),
                        href=href,
                    )
                    for title, description, href, path in _COMMON_PAGES
                ),
                aria_label="Common pages",
                class_name="docs-404-pages",
            ),
            class_name="docs-404-content",
        ),
        docs_site_footer(),
        class_name="docs-not-found",
    )


page404 = Route(
    path="/404",
    title="Page Not Found · Reflex Docs",
    component=not_found,
    meta=[{"name": "robots", "content": "noindex"}],
    add_as_page=False,
)
