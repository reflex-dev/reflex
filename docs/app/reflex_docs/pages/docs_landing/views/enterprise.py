import reflex as rx

from reflex_docs.pages.docs import enterprise as enterprise_page
from reflex_docs.pages.docs_landing.views.layout import SECTION, section_heading
from reflex_docs.pages.docs_landing.views.link_item import link_item


def enterprise_section() -> rx.Component:
    return rx.el.section(
        section_heading(
            "Enterprise",
            "Add sign-in and access controls to your app, or explore advanced components for working with data.",
        ),
        rx.el.div(
            link_item(
                "ShieldUserIcon",
                "Authentication",
                "Set up sign-in and control who can access your app.",
                enterprise_page.auth.overview.path,
            ),
            link_item(
                "MenuSquareIcon",
                "AG Grid",
                "Build a table with sorting, filtering, and pagination in Python.",
                enterprise_page.ag_grid.index.path,
                has_padding_left=True,
            ),
            link_item(
                "SquareLockPasswordIcon",
                "Enterprise Overview",
                "Explore enterprise components, authentication, and access controls.",
                enterprise_page.overview.path,
                has_padding_left=True,
            ),
            class_name="grid grid-cols-1 gap-4 lg:grid-cols-3",
        ),
        class_name=f"{SECTION} border-t border-border-subtle",
    )
