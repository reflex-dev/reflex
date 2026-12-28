from collections.abc import Callable, Sequence

import reflex as rx
from reflex.utils.format import to_snake_case

from reflex_docs.components.docpage.component_previews import component_preview
from reflex_docs.docgen_pipeline import render_markdown_with_toc
from reflex_docs.pages.docs.metadata import truncate_meta_description
from reflex_docs.templates.docpage import docpage, h1_comp
from reflex_docs.utils.library import get_display_name


def heading_id(text: str) -> str:
    """Build the anchor the page bar links to for a heading.

    Args:
        text: Heading text.

    Returns:
        The heading's id.
    """
    return text.lower().replace(" ", "-")


def browse_page(
    title: str,
    lead: str,
    *children: rx.Component,
    toc: Sequence[tuple[int, str]] = (),
) -> tuple[tuple[list[tuple[int, str]], None], rx.Component]:
    """Lay out an index page: a title, one lead sentence and its lists.

    Args:
        title: Page heading.
        lead: Sentence shown below the heading.
        *children: Page sections.
        toc: Levels and texts of the headings in the sections.

    Returns:
        The headings listed on narrow screens, without a Markdown source, and
        the page body.
    """
    return ([(1, title), *toc], None), rx.el.div(
        h1_comp(text=title),
        rx.el.p(lead, class_name="docs-browse-lead"),
        *children,
        class_name="docs-browse",
    )


def browse_guide(source: str) -> tuple[list[tuple[int, str]], rx.Component]:
    """Render the article shown below an index page's lists.

    Args:
        source: Markdown source.

    Returns:
        The article's headings and its body.
    """
    toc, body = render_markdown_with_toc(source)
    return toc, rx.el.div(body, class_name="docs-browse-guide")


def link_card(
    title: str,
    description: str | rx.Component,
    href: str,
    media: rx.Component,
    heading: Callable[..., rx.Component] = rx.el.h3,
) -> rx.Component:
    """Link to a page with a mark, its name and one sentence.

    Args:
        title: Destination name.
        description: What the destination covers.
        href: Destination URL.
        media: Decorative logo or icon shown above the name.
        heading: The element of the name, one level below the group's own.

    Returns:
        A single focusable card.
    """
    return rx.el.a(
        media,
        heading(
            title,
            rx.icon("arrow-right", size=16, aria_hidden=True),
            class_name="docs-browse-card-title",
        ),
        rx.el.p(description, class_name="docs-browse-card-text"),
        href=href,
        class_name="docs-browse-card",
    )


def component_card(name: str, link: str, section: str) -> rx.Component:
    """Link a drawing of a component to its reference.

    Args:
        name: Component name used to select its drawing and visible label.
        link: Canonical component reference URL.
        section: Library category containing the component.

    Returns:
        A single focusable card with a decorative drawing and readable label.
    """
    from reflex_docs.pages.docs import library_display_titles

    # The HTML category reuses keys such as "text" that name other components.
    label = (
        get_display_name(name)
        if to_snake_case(section) == "html"
        else library_display_titles.get(name, get_display_name(name))
    )
    return rx.el.a(
        rx.el.div(
            component_preview(name, section),
            class_name="docs-library-card-preview",
        ),
        rx.el.span(label, class_name="docs-library-card-name"),
        href=link,
        class_name="docs-library-card",
    )


def component_gallery(
    category: str, components: list, prefix: str = ""
) -> rx.Component:
    """List the components of one library category as cards.

    Args:
        category: Library category, such as ``Data-Display``.
        components: The category's component entries.
        prefix: Route segment between the library and the category.

    Returns:
        A responsive list of component cards.
    """
    from reflex_docs.templates.docpage.sidebar.sidebar_items.component_lib import (
        get_component_link,
        is_html_category,
        sort_html_components,
    )

    if is_html_category(category):
        components = sort_html_components(components)
    return rx.el.ul(
        *[
            rx.el.li(
                component_card(
                    name=component[0],
                    link=get_component_link(category, component, prefix),
                    section=category,
                )
            )
            for component in components
        ],
        class_name="docs-library-gallery",
    )


def get_component_list(component_type: str = "core") -> dict[str, list]:
    """Get the library entries grouped by category.

    Args:
        component_type: ``core`` or ``graphing``.

    Returns:
        Component entries by category.

    Raises:
        ValueError: If the component type is unknown.
    """
    from reflex_docs.pages.docs import component_list, graphing_components

    if component_type == "core":
        return component_list
    elif component_type == "graphing":
        return graphing_components
    else:
        raise ValueError(f"Unknown component type: {component_type}")


CHARTS_GUIDE = """## Choosing a charting library

- **[XY](/docs/xy/)**: a fast charting library built for large datasets. Plot millions of points with responsive pan, zoom, and hover. Use XY when you need to visualize large data, real-time streams, or interactive navigation that stays smooth as your data grows.
- **[Recharts](/docs/library/graphing/charts/)** (built in): declarative charts with a simple API for standard business charts like bar, line, area, and pie. Good for dashboards and reports.
- **[Plotly](/docs/library/graphing/other-charts/plotly/)** (`rx.plotly`): interactive scientific charts with zoom, pan, and hover, including 3D plots, contours, and statistical charts.
- **[Matplotlib](/docs/library/graphing/other-charts/pyplot/)** (`pyplot`): render any `matplotlib.pyplot` figure as a static image. Best when you already have Matplotlib code from notebooks or scripts.
- **AG Charts** (enterprise): high-performance charts with animations and advanced features. See the [AG Charts docs](/docs/enterprise/ag-chart/) for examples.
"""

STATE_LEAD = "Reflex state connects your components to application data."

STATE_GUIDE = """Store values in an `rx.State` class, pass its vars to component props, and update those values from event handlers.

## Start with state and events

- [State overview](/docs/state/overview/): define application state and connect it to your interface.
- [Base vars](/docs/vars/base-vars/): store typed values that components can display.
- [Computed vars](/docs/vars/computed-vars/): derive values from existing state.
- [Events](/docs/events/events-overview/): update state in response to user interactions.

## Build reusable interactive components

Use [component state](/docs/state-structure/component-state/) when each instance needs its own data. Use [conditional rendering](/docs/components/conditional-rendering/) and [rendering iterables](/docs/components/rendering-iterables/) to make your interface respond to state changes.
"""

# Markdown guides shown below a category's component cards.
CATEGORY_GUIDES = {
    "Tables-And-Data-Grids": """## Which table component should I use?

- **`rx.table`**: a composable semantic table. Build headers, rows, and cells yourself for full control over structure and styling. Best for small datasets and custom layouts.
- **`rx.data_table`**: pass a pandas DataFrame or a list of rows and turn on search, sorting, and pagination with `search=True`, `sort=True`, and `pagination=True`. Read-only; best for displaying data from CSV files or database queries.
- **`rx.data_editor`**: a spreadsheet-like grid with cell selection and inline editing. Use it when users edit data directly, as in an admin panel or data entry form.
- **AG Grid** (enterprise): advanced filtering, column pivoting, row grouping, master-detail, tree data, and Excel export. See the [AG Grid docs](/docs/enterprise/ag-grid/) to get started.
""",
    "Charts": CHARTS_GUIDE,
    "Other-Charts": CHARTS_GUIDE,
}


def create_previews(
    path: str,
    description: str,
    component_category: str,
    prefix: str = "",
    type: str = "core",
):
    """Build the overview page of a library category.

    Args:
        path: Category route segment.
        description: Lead sentence, also used as the meta description.
        component_category: Category key, such as ``Data-Display``.
        prefix: Route prefix below the library.
        type: ``core`` or ``graphing``.

    Returns:
        The category page's route.
    """

    @docpage(
        pseudo_right_bar=True,
        set_path=f"/library{prefix.rstrip('/')}/" + path.strip("/") + "/",
        page_title=f"{get_display_name(component_category)} Component Library · Reflex Docs",
        description=truncate_meta_description(description),
        show_breadcrumb=False,
    )
    def page():
        """Render the category's component cards and guide.

        Returns:
            The page's headings and body.
        """
        title = get_display_name(component_category)
        if component_category == "State":
            toc, guide = browse_guide(STATE_GUIDE)
            return browse_page(title, STATE_LEAD, guide, toc=toc)
        gallery = component_gallery(
            component_category, get_component_list(type)[component_category], prefix
        )
        if component_category not in CATEGORY_GUIDES:
            return browse_page(title, description, gallery)
        toc, guide = browse_guide(CATEGORY_GUIDES[component_category])
        return browse_page(title, description, gallery, guide, toc=toc)

    return page


# Core Components
# Notes:
# - For the component_category, each word is capitalized and separated by a dash. Example: Data-Display
core_components_dict = {
    "data-display": {
        "path": "data-display",
        "description": "Tools to show information clearly. These include ways to highlight important details, show user pictures, display lists, indicate progress, and organize data neatly.",
        "component_category": "Data-Display",
    },
    "disclosure": {
        "path": "disclosure",
        "description": "Components for revealing or hiding content, such as tabs and accordions. These are useful for creating expandable sections, organizing information, and improving user interface navigation.",
        "component_category": "Disclosure",
    },
    "dynamic_rendering": {
        "path": "dynamic-rendering",
        "description": "Components that help with dynamic rendering, such as conditional rendering and dynamic components. These are useful for creating responsive and interactive user interfaces.",
        "component_category": "Dynamic-Rendering",
    },
    "forms": {
        "path": "forms",
        "description": "Components for collecting user input, such as text fields, checkboxes, and radio buttons. These are useful for creating interactive forms and user input.",
        "component_category": "Forms",
    },
    "html": {
        "path": "html",
        "description": "Low-level HTML elements exposed through the rx.el namespace. These are useful when you need native browser elements with direct styling control.",
        "component_category": "Html",
    },
    "layout": {
        "path": "layout",
        "description": "Components that help with layout, such as containers, grids, and spacing. These are useful for creating responsive and interactive user interfaces.",
        "component_category": "Layout",
    },
    "media": {
        "path": "media",
        "description": "Components that help with media, such as images, videos, and audio. These are useful for creating responsive and interactive user interfaces.",
        "component_category": "Media",
    },
    "other": {
        "path": "other",
        "description": "Miscellaneous components that don't fit into other categories, such as clipboard, script, skeleton, and theme. These components provide additional functionality and customization options for your application.",
        "component_category": "Other",
    },
    "overlays": {
        "path": "overlay",
        "description": "Components that help with overlays, such as modals, popovers, and tooltips. These are useful for creating responsive and interactive user interfaces.",
        "component_category": "Overlay",
    },
    "tables_and_data_grids": {
        "path": "tables-and-data-grids",
        "description": "Build tables and data grids in Python with Reflex. Use rx.table for simple semantic tables, rx.data_table for searchable pandas DataFrames, rx.data_editor for spreadsheet-style editing, or the enterprise AG Grid component for advanced features like filtering, pivoting, and cell selection. All in pure Python.",
        "component_category": "Tables-And-Data-Grids",
    },
    "typography": {
        "path": "typography",
        "description": "Components that help with typography, such as headings, paragraphs, and lists. These are useful for creating responsive and interactive user interfaces.",
        "component_category": "Typography",
    },
    "state": {
        "path": "state",
        "description": "Connect Reflex components to Python state, typed vars, computed values, and event handlers. Find guides for reusable interactive components and dynamic rendering.",
        "component_category": "State",
    },
}

library_previews = [
    create_previews(
        path=value["path"],
        description=value["description"],
        component_category=value["component_category"],
        type="core",
    )
    for key, value in core_components_dict.items()
]

# Graphing Components
graphing_components_dict = {
    "charts": {
        "path": "charts",
        "description": "Create interactive charts and graphs in Python with Reflex. Build bar, line, area, pie, scatter, radar, and more chart types on top of Recharts for data visualization, all in pure Python with no JavaScript.",
        "component_category": "Charts",
    },
    "general": {
        "path": "general",
        "description": "General-purpose graphing components (axes, legends, tooltips, grids, and more) for customizing your Python charts and data visualizations in Reflex. Combine them to build clear, interactive charts in pure Python.",
        "component_category": "General",
    },
    "other-charts": {
        "path": "other-charts",
        "description": "Additional Python charting options in Reflex, including Plotly and Matplotlib (pyplot). Render interactive Plotly Express figures and any Matplotlib plot in your web app, all in pure Python.",
        "component_category": "Other-Charts",
    },
}

graphing_previews = [
    create_previews(
        path=value["path"],
        description=value["description"],
        component_category=value["component_category"],
        prefix="/graphing",
        type="graphing",
    )
    for key, value in graphing_components_dict.items()
]


components_previews_pages = library_previews + graphing_previews
