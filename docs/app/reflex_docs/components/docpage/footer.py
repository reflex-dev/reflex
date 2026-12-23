"""Page feedback at the end of an article and the site footer strip."""

from datetime import datetime

import reflex as rx
from reflex_site_shared.backend.status import StatusState
from reflex_site_shared.components.server_status import server_status

from reflex_docs.cookie_consent import cookie_preferences
from reflex_docs.templates.docpage.feedback_state import page_feedback


def docs_page_feedback(issue_href: str, edit_href: rx.Var[str]) -> rx.Component:
    """Ask whether the page helped, beside links to its issue form and source.

    Args:
        issue_href: Prefilled GitHub issue form for the page.
        edit_href: GitHub edit URL of the page's source, or an empty string.

    Returns:
        The row that closes an article.
    """
    return rx.el.footer(
        page_feedback(
            rx.el.a("Report an issue", href=issue_href),
            rx.cond(edit_href, rx.el.a("Edit this page", href=edit_href)),
        ),
    )


def docs_site_footer() -> rx.Component:
    """Render the full-width strip that closes the page frame.

    Returns:
        Copyright, cookie preferences and server status.
    """
    return rx.el.footer(
        rx.el.div(
            rx.el.div(
                rx.el.span(f"© {datetime.now().year} Pynecone, Inc."),
                cookie_preferences(),
            ),
            server_status(StatusState.status),
            class_name="docs-site-footer-row",
        ),
        class_name="docs-site-footer",
    )
