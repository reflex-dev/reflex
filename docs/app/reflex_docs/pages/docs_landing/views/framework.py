"""Framework guides of the documentation homepage."""

import reflex as rx

from reflex_docs.pages.docs import (
    database,
    enterprise,
    getting_started,
    state,
    styling,
    workflows,
)
from reflex_docs.pages.docs_landing.views.mocks import (
    examples_mock,
    project_mock,
    state_mock,
    style_mock,
)
from reflex_docs.pages.docs_landing.views.parts import (
    arrow_text,
    cover_link,
    line_icon,
    section,
    text_link,
)


def guide_card(
    title: str, description: str, href: str, preview: rx.Component, class_name: str = ""
) -> rx.Component:
    """Render a Framework guide with a decorative preview of its subject.

    Args:
        title: Guide name.
        description: What the reader does in the guide.
        href: Documentation route.
        preview: Decorative preview.
        class_name: Additional classes.

    Returns:
        A card that is a single navigation target.
    """
    return rx.el.div(
        rx.el.div(
            rx.el.h3(cover_link(title, href, arrow_text())),
            rx.el.p(description),
            class_name="dl-guide-copy",
        ),
        preview,
        class_name=f"dl-guide dl-cover {class_name}".strip(),
    )


def _more_link(icon: str, name: str, href: str) -> rx.Component:
    """Render a compact link to another Framework guide.

    Args:
        icon: SVG path data.
        name: Guide name.
        href: Documentation route.

    Returns:
        A list item with a single navigation target.
    """
    return rx.el.li(
        rx.el.a(line_icon(icon), name, arrow_text(), to=href, class_name="dl-more-link")
    )


def framework() -> rx.Component:
    """Render the Framework introduction, guide cards, and further guides.

    Returns:
        The Framework section.
    """
    return section(
        rx.el.div(
            rx.el.h2("Framework"),
            rx.el.div(
                rx.el.p(
                    "Build a full-stack web app in Python. Start with a working example or run your first app locally.",
                    class_name="dl-lead",
                ),
                text_link("Read the introduction", getting_started.introduction.path),
                class_name="dl-split-copy",
            ),
            class_name="dl-text dl-split",
        ),
        rx.el.div(
            guide_card(
                "What You Can Build",
                "Charts, AI chat, and internal tools in Python.",
                getting_started.what_you_can_build.path,
                examples_mock(),
            ),
            guide_card(
                "Installation",
                "Install Reflex, create a project, and run it on your computer.",
                getting_started.installation.path,
                project_mock(),
            ),
            guide_card(
                "State and events",
                "Handle a click, update Python state, and see the page respond.",
                state.overview.path,
                state_mock(),
                "dl-guide-grain",
            ),
            guide_card(
                "Make it your own",
                "Set a theme, restyle any component, or add your own CSS.",
                styling.overview.path,
                style_mock(),
            ),
            rx.el.ul(
                _more_link(
                    "M20 6C20 7.7 16.4 9 12 9S4 7.7 4 6S7.6 3 12 3S20 4.3 20 6ZM4 6V18C4 19.7 7.6 21 12 21S20 19.7 20 18V6M4 12C4 13.7 7.6 15 12 15S20 13.7 20 12",
                    "Database",
                    database.overview.path,
                ),
                _more_link(
                    "M5 10.5H19V20.5H5ZM8 10.5V7.5A4 4 0 0 1 16 7.5V10.5M12 14.5V16.5",
                    "Authentication",
                    enterprise.auth.overview.path,
                ),
                _more_link(
                    "M3.5 4H9.5V10H3.5ZM14.5 14H20.5V20H14.5ZM9.5 7H17.5V14M6.5 10V17H14.5",
                    "Workflows",
                    workflows.overview.path,
                ),
                _more_link(
                    "M12 6.5C10 5 7 4.5 3.5 4.8V18.5C7 18.2 10 18.7 12 20.2C14 18.7 17 18.2 20.5 18.5V4.8C17 4.5 14 5 12 6.5ZM12 6.5V20.2",
                    "Tutorials",
                    getting_started.dashboard_tutorial.path,
                ),
                class_name="dl-more-links",
            ),
            class_name="dl-media dl-guides",
        ),
    )
