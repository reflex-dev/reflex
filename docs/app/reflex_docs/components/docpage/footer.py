"""Compact page feedback and utilities shared by the docs articles."""

from datetime import datetime

import reflex as rx
from reflex_site_shared.backend.status import StatusState
from reflex_site_shared.components.docs_shell import docs_feedback_button
from reflex_site_shared.components.server_status import server_status
from reflex_site_shared.views.footer import dark_mode_toggle

from reflex_docs.cookie_consent import cookie_preferences


def _action(icon: str, label: str, href: str | rx.Var[str]) -> rx.Component:
    """Link an article action to its source or issue form."""
    return rx.el.a(
        rx.icon(icon, size=14, aria_hidden=True),
        label,
        href=href,
        class_name="inline-flex items-center gap-1.5 whitespace-nowrap text-muted-foreground hover:text-foreground",
    )


def docs_page_footer(issue_href: str, edit_href: rx.Var[str]) -> rx.Component:
    """Keep article actions together, followed by the site's utility controls."""
    return rx.el.footer(
        rx.el.div(
            rx.el.div(
                rx.el.span(
                    "Was this page helpful?", class_name="text-sm text-foreground"
                ),
                docs_feedback_button(),
                class_name="flex flex-wrap items-center justify-center gap-x-3 gap-y-2 [&_button]:!px-2.5 [&_button]:!py-1",
            ),
            rx.el.div(
                _action("circle-alert", "Report an issue", issue_href),
                rx.cond(edit_href, _action("pencil", "Edit this page", edit_href)),
                class_name="docs-source-actions flex flex-wrap items-center justify-center gap-x-5",
            ),
            class_name="flex flex-wrap items-center justify-center gap-x-6 gap-y-2 border-b border-border-subtle pt-2 pb-4 sm:justify-between",
        ),
        rx.el.div(
            rx.el.div(
                rx.el.span(f"© {datetime.now().year} Pynecone, Inc."),
                cookie_preferences(),
                class_name="flex flex-wrap items-center justify-center gap-x-4 gap-y-2 [&_button]:!text-xs [&_button]:!font-normal",
            ),
            rx.el.div(
                server_status(StatusState.status),
                rx.el.div(dark_mode_toggle(), class_name="[&>div]:!ml-0"),
                class_name="docs-status-controls flex flex-wrap items-center justify-center gap-x-4 gap-y-2",
            ),
            class_name="flex flex-wrap items-center justify-center gap-x-5 gap-y-3 pt-4 pb-6 text-xs text-muted-foreground sm:justify-between",
        ),
        class_name="docs-page-footer w-full min-w-0",
    )
