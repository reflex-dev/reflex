import reflex as rx
from reflex_site_shared.constants import CONTRIBUTING_URL

from reflex_docs.pages.docs_landing.views.layout import SECTION, section_heading
from reflex_docs.pages.docs_landing.views.link_item import link_item


def other_section() -> rx.Component:
    from reflex_docs.pages.docs import wrapping_react

    return rx.el.section(
        section_heading(
            "Extend and contribute",
            "Bring a React component into Python or contribute to the Reflex framework.",
        ),
        rx.el.div(
            link_item(
                "GitCommitIcon",
                "Contributing",
                "Set up a development environment, report an issue, or submit a pull request.",
                CONTRIBUTING_URL,
            ),
            link_item(
                "ReactIcon",
                "Extending with React Components",
                "Wrap a React component and expose its props and events in Python.",
                wrapping_react.overview.path,
                has_padding_left=True,
            ),
            class_name="grid grid-cols-1 gap-4 lg:grid-cols-2",
        ),
        class_name=f"{SECTION} border-t border-border-subtle",
    )
