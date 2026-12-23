import reflex as rx

from reflex_docs.pages.library_previews import browse_page, heading_id
from reflex_docs.templates.docpage import docpage

# Every slug in apiref.section_order, grouped by task, with what its page covers.
API_REFERENCE_GROUPS = {
    "App": {
        "app": "Configure your app and register its pages.",
        "config": "Configuration fields, defaults and overrides.",
        "environment-variables": "Names, types and defaults.",
        "cli": "Create and manage apps from the terminal.",
        "plugins": "Extend your app while it compiles.",
    },
    "State": {
        "state": "Reactive data, computed values and updates.",
        "statemanager": "Get and manage state for client sessions.",
        "var": "Frontend expressions and typed values.",
        "importvar": "Describe JavaScript imports for components.",
        "var-system": "Operations that run on state in the frontend.",
    },
    "Events": {
        "event-triggers": "Respond to clicks, typing and other actions.",
        "special-events": "Built-in events to trigger or return.",
        "eventhandler": "Wrap Python functions as event handlers.",
        "eventspec": "A call to an event handler, with its arguments.",
        "event": "Event names, payloads and client tokens.",
    },
    "Components": {
        "component": "Create elements and control how they render.",
        "componentstate": "Give a reusable component its own state.",
    },
    "Browser": {
        "browser-storage": "Store state in the browser, such as in cookies.",
        "browser-javascript": "Run JavaScript in the browser.",
    },
    "Monitoring and utilities": {
        "observability": "Traces and metrics with OpenTelemetry.",
        "telemetry": "The anonymized usage data Reflex collects.",
        "utils": "Utility functions for common tasks.",
    },
}


def reference_row(name: str, description: str, href: str) -> rx.Component:
    """Link to a reference page beside a summary of what it covers.

    Args:
        name: Page name.
        description: What the page covers.
        href: Page URL.

    Returns:
        A list item whose whole row follows the link.
    """
    return rx.el.li(
        rx.el.a(name, href=href, class_name="docs-reference-link"),
        rx.el.span(description),
        rx.icon("arrow-right", size=16, aria_hidden=True),
    )


def reference_group(title: str, rows: list[rx.Component]) -> rx.Component:
    """List related reference pages beside their group name.

    Args:
        title: Group name.
        rows: The group's page rows.

    Returns:
        The group's section.
    """
    return rx.el.section(
        rx.el.h2(title, id=heading_id(title)),
        rx.el.ul(*rows),
        class_name="docs-reference-group",
    )


@docpage(
    set_path="/api-reference/",
    t="API Reference",
    pseudo_right_bar=True,
    page_title="Python API Reference · Reflex Docs",
    description="Look up the classes, methods, configuration, events, and command line options of the Reflex framework, and find release notes and upgrade guides.",
    show_breadcrumb=False,
)
def api_reference_index():
    """The API reference index.

    Returns:
        The page's headings and body.
    """
    from reflex_docs.pages.docs import changelog_packages
    from reflex_docs.templates.docpage.sidebar.sidebar_items.reference import (
        api_reference,
        changelog_items,
    )

    names = {item.link: item.names for item in api_reference}
    groups = [
        reference_group(
            title,
            [
                reference_row(
                    names[f"/api-reference/{slug}/"],
                    description,
                    f"/api-reference/{slug}/",
                )
                for slug, description in pages.items()
            ],
        )
        for title, pages in API_REFERENCE_GROUPS.items()
    ]
    return browse_page(
        "API reference",
        "Look up the classes, methods and settings in the Reflex framework.",
        *groups,
        reference_group(
            "Changelog",
            [
                reference_row(
                    "Upgrading",
                    "Move your app to a newer version.",
                    changelog_items[0].children[0].link,
                ),
                reference_row(
                    "Release notes",
                    "What changed in each Reflex package.",
                    changelog_packages["reflex"],
                ),
            ],
        ),
        toc=[(2, title) for title in (*API_REFERENCE_GROUPS, "Changelog")],
    )
