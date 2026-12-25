"""Introduction of the documentation homepage."""

import reflex as rx

from reflex_docs.pages.docs import (
    ai_builder,
    api_reference_index,
    getting_started,
    platform,
)
from reflex_docs.pages.docs_landing.views.mocks import counter_mock, dashboard_mock
from reflex_docs.pages.docs_landing.views.parts import ARROW, cover_link, line_icon


def _path_card(
    title: str,
    description: str,
    short_description: str,
    href: str,
    tone: str,
    preview: rx.Component,
) -> rx.Component:
    """Render one of the two gradient cards that start the documentation.

    Args:
        title: Product name.
        description: What the reader can do with it.
        short_description: The same promise in one line, for phones.
        href: Documentation route.
        tone: Gradient name, either platform or framework.
        preview: Decorative product preview.

    Returns:
        A card that is a single navigation target.
    """
    return rx.el.div(
        rx.el.div(
            rx.el.div(
                rx.el.h2(cover_link(title, href)),
                rx.el.p(
                    rx.el.span(description),
                    custom_attrs={"data-short": short_description},
                ),
                class_name="dl-path-copy",
            ),
            rx.el.span(line_icon(ARROW), class_name="dl-path-arrow"),
            class_name="dl-path-heading",
        ),
        preview,
        data_tone=tone,
        class_name="dl-path-card dl-cover",
    )


def quick_link(icon: str, title: str, description: str, href: str) -> rx.Component:
    """Render a link to a frequently used part of the documentation.

    Args:
        icon: SVG path data.
        title: Destination name.
        description: What the reader finds there.
        href: Documentation route.

    Returns:
        A single navigation target.
    """
    return rx.el.div(
        line_icon(icon),
        rx.el.div(
            rx.el.div(
                cover_link(title, href, line_icon(ARROW)), class_name="dl-quick-title"
            ),
            rx.el.p(description),
        ),
        class_name="dl-quick-link dl-cover",
    )


def hero() -> rx.Component:
    """Render the page title, the two product cards, and the quick links.

    Returns:
        The introduction section.
    """
    return rx.el.section(
        rx.el.div(
            rx.el.h1("Reflex ", rx.el.span("Documentation", class_name="block")),
            rx.el.p(
                "Guides, examples and API reference for the Reflex Platform and Python Framework.",
                class_name="dl-lead",
            ),
            class_name="dl-text dl-split dl-hero-heading",
        ),
        rx.el.div(
            _path_card(
                "Platform",
                "Ask, build and automate with your company’s data.",
                "Ask, build and automate.",
                platform.index.path,
                "platform",
                dashboard_mock(),
            ),
            _path_card(
                "Python Framework",
                "Build full-stack web apps entirely in Python.",
                "Full-stack apps in Python.",
                getting_started.introduction.path,
                "framework",
                counter_mock(),
            ),
            class_name="dl-wide dl-paths",
        ),
        rx.el.nav(
            quick_link(
                "M10 14L14 10M8.5 11.5L6 14A3.5 3.5 0 0 0 11 19L13.5 16.5M10.5 7.5L13 5A3.5 3.5 0 0 1 18 10L15.5 12.5",
                "Integrations",
                "Find a connector for your database or tools.",
                ai_builder.integrations.overview.path,
            ),
            quick_link(
                "M8 7L3 12L8 17M16 7L21 12L16 17M13.5 5L10.5 19",
                "API reference",
                "Look up classes, methods, and parameters.",
                api_reference_index.path,
            ),
            quick_link(
                "M3.5 5H20.5V19H3.5ZM7.5 9.5L10 12L7.5 14.5M12.5 14.5H16.5",
                "AI agent tools",
                "Connect your coding agent to Reflex.",
                ai_builder.integrations.agent_toolkit.path,
            ),
            quick_link(
                "M12 21A9 9 0 1 0 12 3A9 9 0 0 0 12 21ZM12 7V12L15.5 14",
                "Changelog",
                "Check release notes and breaking changes.",
                "/changelog/",
            ),
            aria_label="Quick links",
            custom_attrs={"data-docs-export": "true"},
            class_name="dl-text dl-quick-links",
        ),
        class_name="docs-hero dl-section",
    )
