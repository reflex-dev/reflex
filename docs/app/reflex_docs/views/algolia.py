"""Docs wording for the shared Algolia search component."""

import reflex as rx
from reflex_site_shared.components.algolia import AlgoliaSearch

_START_LISTS = (
    ("Components", "/docs/library/"),
    ("API reference", "/docs/api-reference/"),
)


class DocsSearch(AlgoliaSearch):
    """The shared search dialog with docs labels and no-results links."""

    # Text and accessible name of the search button.
    label: rx.Var[str]

    # Hint shown in the empty search field.
    hint: rx.Var[str]


def docs_search() -> rx.Component:
    """Render the docs search button and its dialog.

    Returns:
        The search control, with page lists offered when a search finds nothing.
    """
    return rx.el.div(
        DocsSearch.create(
            rx.el.p("Try a shorter word, or start from a list."),
            rx.el.div(
                *(
                    rx.el.elements.a(f"{label} →", href=href)
                    for label, href in _START_LISTS
                ),
                class_name="ReflexSearch-emptyLinks",
            ),
            label="Search docs",
            hint="Search docs",
        )
    )
