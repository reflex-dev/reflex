"""Search bar component for the navbar."""

import reflex as rx

from .algolia import docs_search


@rx.memo
def search_bar() -> rx.Component:
    """Render the navbar search control.

    Returns:
        The docs search button and dialog.
    """
    return docs_search()
