import reflex as rx
from reflex.utils.format import to_snake_case
from reflex_site_shared.constants import REFLEX_ASSETS_CDN

from reflex_docs.docgen_pipeline import render_markdown
from reflex_docs.pages.docs.metadata import truncate_meta_description
from reflex_docs.templates.docpage import docpage, h1_comp, text_comp_2
from reflex_docs.utils.library import get_display_name

HTML_COMPONENT_ORDER = {
    "html": 0,
    "text": 1,
    "layout": 2,
    "forms": 3,
    "media": 4,
    "tables": 5,
    "svg": 6,
}

HTML_CARD_PREVIEWS = {
    "html": ("layout", "box"),
    "text": ("typography", "text"),
    "layout": ("layout", "grid"),
    "forms": ("forms", "input"),
    "media": ("media", "image"),
    "tables": ("tables-and-data-grids", "table"),
    "svg": ("data-display", "icon"),
}


def get_components_for_category(category: str, components: list) -> list:
    if to_snake_case(category) != "html":
        return components
    return sorted(
        components,
        key=lambda component: HTML_COMPONENT_ORDER.get(
            to_snake_case(component[0]), len(HTML_COMPONENT_ORDER)
        ),
    )


# Previews the assets CDN does not serve; both theme variants ship in assets/.
BUNDLED_PREVIEWS = {("charts", "treemap"), ("charts", "sankeychart")}


def get_preview_asset(name: str, section: str) -> tuple[str, str]:
    if to_snake_case(section) == "html":
        return HTML_CARD_PREVIEWS.get(to_snake_case(name), ("layout", "box"))
    return section.lower(), name.lower()


def component_card(name: str, link: str, section: str) -> rx.Component:
    """Link a component preview to its reference without obscuring the artwork.

    Args:
        name: Component name used to select its preview and visible label.
        link: Canonical component reference URL.
        section: Library category containing the preview.

    Returns:
        A single focusable card with a decorative preview and readable label.
    """
    preview_section, preview_name = get_preview_asset(name, section)

    def preview_src(mode: str) -> str:
        """Resolve locally bundled previews or existing CDN artwork.

        Args:
            mode: Color mode for the preview.

        Returns:
            Image asset URL.
        """
        path = f"components_previews/{preview_section}/{mode}/{preview_name}.svg"
        if (preview_section, preview_name) in BUNDLED_PREVIEWS:
            return rx.asset(path)
        return f"{REFLEX_ASSETS_CDN}{path}"

    return rx.el.a(
        rx.el.div(
            rx.image(
                src=preview_src("light"),
                loading="lazy",
                alt="",
                style={"filter": "grayscale(1)"},
                class_name="object-contain object-center h-full w-full dark:hidden",
            ),
            rx.image(
                src=preview_src("dark"),
                loading="lazy",
                alt="",
                style={"filter": "grayscale(1)"},
                class_name="object-contain object-center h-full w-full dark:block hidden",
            ),
            aria_hidden=True,
            class_name="aspect-[320/232] w-full overflow-hidden border-b border-border-subtle bg-muted",
        ),
        rx.el.div(
            rx.el.span(
                get_display_name(name),
                class_name="min-w-0 font-heading text-lg font-normal leading-6 tracking-[-0.02em] text-foreground",
            ),
            rx.icon(
                "arrow-up-right",
                size=16,
                aria_hidden=True,
                class_name="shrink-0 text-muted-foreground",
            ),
            class_name="flex min-h-16 items-center justify-between gap-3 px-5 py-4",
        ),
        href=link,
        class_name="docs-library-card group flex min-w-0 flex-col overflow-hidden rounded-[20px] border border-border-subtle bg-background no-underline transition-colors hover:border-border-strong hover:bg-subtle motion-reduce:transition-none focus-visible:outline-2 focus-visible:-outline-offset-4 focus-visible:outline-ring",
    )


def get_component_list(component_type: str = "core"):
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

# Markdown guides shown between a category's intro and its component cards.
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
    meta_description = truncate_meta_description(description)

    @docpage(
        right_sidebar=False,
        set_path=f"/library{prefix.rstrip('/')}/" + path.strip("/") + "/",
        page_title=f"{get_display_name(component_category)} Component Library · Reflex Docs",
        description=meta_description,
    )
    def page() -> rx.Component:
        from reflex_docs.templates.docpage.sidebar.sidebar_items import (
            get_component_link,
        )

        component_list = get_component_list(type)
        if component_category == "State":
            return rx.el.div(
                h1_comp(text="State"),
                render_markdown(
                    "Reflex state connects your components to application data. "
                    "Store values in an `rx.State` class, pass its vars to component "
                    "props, and update those values from event handlers.\n\n"
                    "## Start with state and events\n\n"
                    "- [State overview](/docs/state/overview/): define application "
                    "state and connect it to your interface.\n"
                    "- [Base vars](/docs/vars/base-vars/): store typed values that "
                    "components can display.\n"
                    "- [Computed vars](/docs/vars/computed-vars/): derive values "
                    "from existing state.\n"
                    "- [Events](/docs/events/events-overview/): update state in "
                    "response to user interactions.\n\n"
                    "## Build reusable interactive components\n\n"
                    "Use [component state](/docs/state-structure/component-state/) "
                    "when each instance needs its own data. Use "
                    "[conditional rendering](/docs/components/conditional-rendering/) "
                    "and [rendering iterables](/docs/components/rendering-iterables/) "
                    "to make your interface respond to state changes."
                ),
                class_name="docs-library flex min-w-0 flex-col w-full mb-10",
            )
        guide = CATEGORY_GUIDES.get(component_category)
        return rx.el.div(
            rx.el.div(
                h1_comp(text=get_display_name(component_category)),
                text_comp_2(
                    text=description,
                ),
                class_name="flex flex-col w-full",
            ),
            *([rx.el.div(render_markdown(guide), class_name="mb-8")] if guide else []),
            rx.el.div(
                *[
                    component_card(
                        name=component[0],
                        link=get_component_link(
                            component_category,
                            component,
                            prefix.strip("/") + "/" if prefix.strip("/") else "",
                        ),
                        section=component_category,
                    )
                    for component in get_components_for_category(
                        component_category, component_list[component_category]
                    )
                ],
                class_name="gap-5 grid min-w-0 grid-cols-1 md:grid-cols-2 xl:grid-cols-3",
            ),
            class_name="docs-library flex min-w-0 flex-col h-full mb-10",
        )

    return page


# Core Components
# Notes:
# - For the component_category, each word is capitalized and separated by a dash. Example: Data-Display
# - The path is used to match the name of the component's images folder inside "assets/components_previews/".
# - The svgs files are snake_case. Example: data_editor.svg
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
        "description": "Create interactive charts and graphs in Python with Reflex. Build bar, line, area, pie, scatter, radar, and more chart types on top of Recharts for data visualization — all in pure Python, no JavaScript.",
        "component_category": "Charts",
    },
    "general": {
        "path": "general",
        "description": "General-purpose graphing components — axes, legends, tooltips, grids, and more — for customizing your Python charts and data visualizations in Reflex. Combine them to build clear, interactive charts in pure Python.",
        "component_category": "General",
    },
    "other-charts": {
        "path": "other-charts",
        "description": "Additional Python charting options in Reflex, including Plotly and Matplotlib (pyplot). Render interactive Plotly Express figures and any Matplotlib plot in your web app — all in pure Python.",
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
