from pathlib import Path

import reflex as rx

from reflex_docs.pages.library_previews import browse_page, heading_id, link_card
from reflex_docs.templates.docpage import docpage, h2_comp
from reflex_docs.utils.library import get_display_name

RECIPE_ICONS = {
    "login_form": "log-in",
    "signup_form": "user-plus",
    "forms": "text-cursor-input",
    "grid": "layout-grid",
    "multi_column_row": "columns-3",
    "stats": "chart-no-axes-column",
    "top_banner": "megaphone",
    "footer": "panel-bottom",
    "navbar": "panel-top",
    "sidebar": "panel-left",
    "chat": "message-square",
    "checkboxes": "list-checks",
    "chips": "tags",
    "dark_mode_toggle": "moon",
    "pricing_cards": "credit-card",
    "speed_dial": "circle-plus",
}

RECIPE_QUALITIES = (
    ("Portable", "Easy to copy and integrate into your next Reflex project."),
    ("Themed", "Automatically adapts to the theme of your Reflex project."),
    (
        "Customizable",
        "Every aspect of the components can be customized to fit your needs.",
    ),
)


def recipe_card(category: str, doc: str) -> rx.Component:
    """Link to a recipe using the first sentence of its own introduction.

    Args:
        category: Recipe category.
        doc: Virtual path of the recipe's Markdown source.

    Returns:
        The recipe's card.
    """
    from reflex_docs.pages.docs import all_docs, extract_doc_description

    name = Path(doc).stem
    summary = extract_doc_description(Path(all_docs[doc]).read_text(encoding="utf-8"))
    sentence, stop, _ = (summary or "").partition(". ")
    return link_card(
        get_display_name(name),
        sentence + stop.strip(),
        f"/recipes/{category}/{name.replace('_', '-')}/",
        rx.icon(RECIPE_ICONS.get(name, "shapes"), size=20, aria_hidden=True),
        heading=rx.el.h4,
    )


@docpage(set_path="/recipes/", pseudo_right_bar=True, show_breadcrumb=False)
def overview():
    """The recipes index.

    Returns:
        The page's headings and body.
    """
    from reflex_docs.pages.docs import recipes_list

    return browse_page(
        "Recipes",
        "Recipes are a collection of common patterns and components that can be used to build Reflex applications. Each recipe is a self-contained component that can be easily copied and pasted into your project.",
        rx.el.ul(
            *[
                rx.el.li(rx.el.strong(quality), rx.el.p(explanation))
                for quality, explanation in RECIPE_QUALITIES
            ],
            class_name="docs-recipe-qualities",
        ),
        h2_comp(text="Categories"),
        *[
            rx.el.section(
                rx.el.h3(
                    get_display_name(category),
                    id=heading_id(get_display_name(category)),
                    class_name="docs-browse-group-title",
                ),
                rx.el.div(
                    *[recipe_card(category, doc) for doc in docs],
                    class_name="docs-browse-cards",
                ),
                class_name="docs-library-group",
            )
            for category, docs in recipes_list.items()
        ],
        toc=[
            (2, "Categories"),
            *((3, get_display_name(category)) for category in recipes_list),
        ],
    )
