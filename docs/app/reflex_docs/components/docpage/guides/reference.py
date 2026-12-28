"""Copyable language examples and API request/response pairs."""

import re

import reflex as rx
from reflex_site_shared.components.blocks.code import code_block

from reflex_docs.components.docpage.guides.disclosure import tabs


def _example(source: str, language: str, *, fold: bool = True) -> rx.Component:
    """Keep horizontal scrolling inside the example on narrow screens."""
    return rx.el.div(
        code_block(code=source, language=language, fold=fold),
        class_name="docs-code-example",
    )


def code_group(*items: tuple[str, str, str], label: str) -> rx.Component:
    """Present alternatives such as Python and cURL in one tab group.

    Args:
        items: Triples of syntax language, tab title and code, such as
            ``("bash", "cURL", "curl https://example.com")``.
        label: An accessible name unique to this page, also used for anchors.

    Returns:
        A tabbed group using the docs' standard code blocks.

    Raises:
        ValueError: The label has no usable anchor characters.
    """
    prefix = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")
    if not prefix:
        raise ValueError("A code group label must contain a letter or digit")
    return tabs(
        *(
            (f"code-{prefix}-{index}", title, _example(source, language))
            for index, (language, title, source) in enumerate(items, start=1)
        ),
        label=label,
        heading_aliases=False,
        class_name="docs-code-group",
    )


def code_sample(
    source: str, language: str, title: str, *, fold: bool = True
) -> rx.Component:
    """Show a whole file in one card headed by its name.

    Args:
        source: The file's code.
        language: The syntax highlighting language.
        title: The file name.
        fold: Whether a long file starts collapsed.

    Returns:
        The captioned code block.
    """
    return rx.el.figure(
        rx.el.figcaption(title),
        _example(source, language, fold=fold),
        class_name="docs-code-titled",
    )


def api_example(request: str, response: str, language: str = "bash") -> rx.Component:
    """Show a request and JSON response together, stacking in narrow columns.

    Args:
        request: Request code to display and copy.
        response: Example JSON response to display and copy.
        language: Syntax highlighting language for the request.

    Returns:
        Two captioned code blocks that fit the available reading width.
    """
    return rx.el.div(
        *(
            code_sample(source, syntax, caption)
            for caption, source, syntax in (
                ("Request", request, language),
                ("Response", response, "json"),
            )
        ),
        class_name="docs-api-example",
    )
