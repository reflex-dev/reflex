"""Deployment and extension topics of the documentation homepage."""

import reflex as rx

from reflex_docs.pages.docs import enterprise, hosting, wrapping_react
from reflex_docs.pages.docs_landing.views.parts import (
    arrow_text,
    artwork,
    cover_link,
    section,
)


def topic(title: str, description: str, href: str, art: str) -> rx.Component:
    """Render a topic under its line drawing.

    Args:
        title: Topic name.
        description: What the reader can do there.
        href: Documentation route.
        art: Drawing name.

    Returns:
        A cell that is a single navigation target.
    """
    return rx.el.div(
        artwork(art),
        rx.el.h3(cover_link(title, href, arrow_text())),
        rx.el.p(description),
        class_name="dl-topic dl-cover",
    )


def deploy_section() -> rx.Component:
    """Render the deployment and extension topics.

    Returns:
        The Deploy and extend section.
    """
    return section(
        rx.el.h2("Deploy and extend your app", class_name="dl-text"),
        rx.el.div(
            topic(
                "Deploy",
                "Publish on Reflex",
                hosting.deploy_quick_start.path,
                "deploy",
            ),
            topic(
                "Self-Hosting",
                "Run on your infrastructure",
                hosting.self_hosting.path,
                "self_hosting",
            ),
            topic(
                "Enterprise",
                "Add sign-in and access",
                enterprise.overview.path,
                "enterprise",
            ),
            topic(
                "Extend",
                "Bring in React components",
                wrapping_react.overview.path,
                "extend",
            ),
            class_name="dl-text dl-topics",
        ),
    )
