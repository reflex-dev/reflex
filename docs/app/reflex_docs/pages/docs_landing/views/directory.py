"""Platform and component library link directories."""

import reflex as rx

from reflex_docs.pages.docs import ai_builder, enterprise, platform
from reflex_docs.pages.docs.library import library
from reflex_docs.pages.docs_landing.views.parts import arrow_text, section, text_link
from reflex_docs.pages.library_previews import core_components_dict


def directory_link(name: str, href: str) -> rx.Component:
    """Render one ruled row of a link directory.

    Args:
        name: Destination name.
        href: Documentation route.

    Returns:
        A list item with a single navigation target.
    """
    return rx.el.li(rx.el.a(name, arrow_text(), to=href, class_name="dl-row-link"))


def _directory(
    title: str,
    description: str,
    overview: tuple[str, str],
    *columns: tuple[tuple[str, str], ...],
) -> rx.Component:
    """Introduce a part of the documentation beside its categories.

    Args:
        title: Section name.
        description: What the reader can do there.
        overview: Label and route of the overview link.
        columns: Category names and routes, one group per column.

    Returns:
        A homepage section.
    """
    return section(
        rx.el.div(
            rx.el.div(
                rx.el.h2(title),
                rx.el.p(description, class_name="dl-lead"),
                text_link(*overview),
                class_name="dl-directory-copy",
            ),
            rx.el.div(
                *[
                    rx.el.ul(*[directory_link(name, href) for name, href in column])
                    for column in columns
                ],
                class_name="dl-directory-links",
            ),
            class_name="dl-text dl-directory",
        ),
    )


def platform_section() -> rx.Component:
    """Render the Platform categories.

    Returns:
        The Platform section.
    """
    return _directory(
        "Platform",
        "Set up your data, ask questions, and turn answers into apps.",
        ("Browse Platform docs", platform.index.path),
        (
            ("Threads", ai_builder.overview.what_is_reflex_build.path),
            ("Data & Context", ai_builder.features.integration_shortcut.path),
            ("Apps", ai_builder.overview.tutorial.path),
        ),
        (
            ("Automations", ai_builder.features.workflows.path),
            ("Deployments", ai_builder.app_lifecycle.deploy_app.path),
            ("Administration", ai_builder.organization.overview.path),
        ),
    )


def components_section() -> rx.Component:
    """Render the component library categories.

    Returns:
        The Component Library section.
    """

    def category(name: str, key: str) -> tuple[str, str]:
        """Pair a category name with its library route.

        Args:
            name: Visible category name.
            key: Key in the component previews index.

        Returns:
            The name and its route.
        """
        return name, f"/library/{core_components_dict[key]['path'].strip('/')}/"

    return _directory(
        "Component Library",
        "Explore examples, props, and events for each component.",
        ("Browse all components", library.path),
        (
            ("AG Grid", enterprise.ag_grid.index.path),
            ("Charts", "/library/graphing/charts/"),
            category("Data Display", "data-display"),
            category("Disclosure", "disclosure"),
            category("Dynamic Rendering", "dynamic_rendering"),
            category("Forms", "forms"),
        ),
        (
            category("Layout", "layout"),
            category("Media", "media"),
            category("Other", "other"),
            category("Overlays", "overlays"),
            category("Tables and Data Grids", "tables_and_data_grids"),
            category("Typography", "typography"),
        ),
    )
