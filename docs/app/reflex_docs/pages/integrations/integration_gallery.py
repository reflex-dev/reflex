import reflex as rx
import reflex_components_internal as ui
from reflex_site_shared.integrations import get_integration_logo_url

from reflex_docs.pages.library_previews import link_card

from .integration_list import get_integration_path, integration_logo_name
from .integration_request import request_integration_dialog

selected_filter = rx.client_state("All", name="selected_filter")

FilterOptions = [
    {"name": "All"},
    {"name": "AI"},
    {"name": "DevTools"},
    {"name": "Data Infrastructure"},
    {"name": "Authentication"},
    {"name": "Communication"},
]


def integration_filter_button(data: dict) -> rx.Component:
    """Render a pill that shows only one kind of integration.

    Args:
        data: The filter option.

    Returns:
        A toggle button exposing its pressed state.
    """
    return rx.el.button(
        data["name"],
        type="button",
        aria_pressed=selected_filter.value == data["name"],
        class_name="docs-integration-filter",
        on_click=selected_filter.set(data["name"]),
    )


def integration_filters() -> rx.Component:
    """Render the integration filters.

    Returns:
        A wrapping row of filter pills.
    """
    return rx.el.div(
        *[integration_filter_button(data) for data in FilterOptions],
        class_name="docs-integration-filters",
    )


def integration_logo(name: str) -> rx.Component:
    """Render an integration's logo for the current theme.

    Args:
        name: Integration key.

    Returns:
        The logo, falling back to the integration's initial.
    """
    logo = integration_logo_name(name)
    return ui.avatar.root(
        ui.avatar.image(
            src=rx.color_mode_cond(
                get_integration_logo_url(logo, "light"),
                get_integration_logo_url(logo, "dark"),
            ),
            alt=f"{name} logo",
            unstyled=True,
            class_name="size-full object-contain",
        ),
        ui.avatar.fallback(
            name[0],
            class_name="size-full text-foreground text-base uppercase",
            unstyled=True,
        ),
        unstyled=True,
        class_name="size-6 shrink-0 flex items-center justify-center",
    )


def integration_gallery_card(data: dict) -> rx.Component:
    """Link to an integration while its filter is selected.

    Args:
        data: Integration name, title, description, path and tag.

    Returns:
        The integration's card.
    """
    return rx.el.div(
        link_card(
            data["title"],
            rx.fragment(
                data["description"], rx.el.span(" Learn more", class_name="sr-only")
            ),
            data["path"],
            integration_logo(data["name"]),
        ),
        class_name=rx.cond(
            (selected_filter.value == data["tags"]) | (selected_filter.value == "All"),
            "contents",
            "hidden",
        ),
    )


def integration_gallery() -> rx.Component:
    """List every integration as a card.

    Returns:
        A responsive grid of integration cards.
    """
    return rx.el.div(
        *[
            integration_gallery_card(next(iter(item.values())))
            for item in get_integration_path()
        ],
        class_name="docs-browse-cards docs-integration-catalog",
    )


def integration_request_form() -> rx.Component:
    """Invite readers to ask for a missing integration.

    Returns:
        The question and the request dialog's trigger.
    """
    return rx.el.div(
        rx.el.p("Missing an integration?"),
        rx.el.p(
            rx.fragment(
                "Click ", request_integration_dialog(), " to tell us what you need."
            )
        ),
        class_name="flex w-full flex-wrap gap-x-1 pt-6 text-sm leading-5 text-muted-foreground",
    )
