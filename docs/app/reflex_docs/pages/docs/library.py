import reflex as rx

from reflex_docs.pages.library_previews import (
    browse_guide,
    browse_page,
    component_card,
    component_gallery,
    heading_id,
)
from reflex_docs.templates.docpage import docpage, h2_comp
from reflex_docs.utils.library import get_display_name

# Categories listed after the rest, which keep their alphabetical order.
LAST_CATEGORIES = ("Html", "Other")

# Common components pictured on phones, where the categories are plain lists.
FEATURED_COMPONENTS = (
    ("Forms", "button"),
    ("Forms", "input"),
    ("Forms", "select"),
    ("Tables-And-Data-Grids", "data_table"),
    ("Overlay", "dialog"),
    ("graphing/Charts", "linechart"),
)


def featured_components() -> rx.Component:
    """Picture a few common components above the phone lists.

    Returns:
        A two-column card grid shown only on small screens.
    """
    from reflex_docs.templates.docpage.sidebar.sidebar_items.component_lib import (
        get_component_link,
    )

    return rx.el.nav(
        *[
            component_card(
                name=name,
                link=get_component_link(category, [name]),
                section=category.rpartition("/")[2],
            )
            for category, name in FEATURED_COMPONENTS
        ],
        aria_label="Common components",
        class_name="docs-library-featured",
    )


def ordered_categories(components: dict[str, list]) -> list[str]:
    """Order the categories shown on the index.

    Args:
        components: Component entries by category.

    Returns:
        Category keys, ending with LAST_CATEGORIES.
    """
    return sorted(
        components,
        key=lambda name: (
            LAST_CATEGORIES.index(name) + 1 if name in LAST_CATEGORIES else 0
        ),
    )


def category_sections(components: dict[str, list], heading, prefix: str = "") -> list:
    """List each category's components under a heading linking to its overview.

    Args:
        components: Component entries by category.
        heading: Heading element for the category names.
        prefix: Route segment between the library and the category.

    Returns:
        One section per category.
    """
    return [
        rx.el.section(
            heading(
                rx.el.a(
                    get_display_name(category),
                    rx.icon("arrow-right", size=16, aria_hidden=True),
                    href=f"/library/{prefix}{category.lower()}/",
                ),
                id=heading_id(get_display_name(category)),
                class_name="docs-browse-group-title",
            ),
            component_gallery(category, components[category], prefix),
            class_name="docs-library-group",
        )
        for category in ordered_categories(components)
    ]


LIBRARY_GUIDE = """Reflex provides 100+ UI components that work entirely in Python, with no HTML, CSS, or JavaScript required. Build forms, tables, data grids, charts, and complete web interfaces using familiar Python syntax. Each component is fully documented with examples and integrates directly with your Python state.

## How Reflex components compare

Like Streamlit widgets, Reflex components are written in Python, but Reflex gives you full control over layout and styling. Instead of rerunning the whole script on each interaction as Streamlit does, Reflex runs event handlers that update state, and only the parts of the UI that depend on that state re-render. NiceGUI and Gradio also build web UIs in Python. Reflex's library covers forms, layouts, overlays, data tables, a spreadsheet-style data editor, and charts, with enterprise AG Grid and AG Charts components for data-heavy apps.

## Frequently asked questions

### Can I use Reflex components without learning React?

Yes. Reflex components compile to React on the frontend, but you write everything in Python. You never touch JavaScript, JSX, or React hooks.

### Do Reflex components work with pandas DataFrames?

Yes. [`rx.data_table`](/docs/library/tables-and-data-grids/data-table/) takes a pandas DataFrame directly, with built-in search, sorting, and pagination. For editable grids, use [`rx.data_editor`](/docs/library/tables-and-data-grids/data-editor/) or the enterprise [AG Grid](/docs/enterprise/ag-grid/) component.

### Can I style Reflex components with custom CSS?

Yes. Every component accepts style props and a `class_name` prop. With the [Tailwind plugin](/docs/styling/tailwind/) enabled, you can pass Tailwind utility classes to `class_name`. For animations, keyframes, or other global styles, add [custom stylesheets](/docs/styling/custom-stylesheets/).

### Are Reflex components accessible?

Many core components are built on Radix UI primitives, which follow WAI-ARIA patterns and include keyboard navigation, focus management, and screen reader support.

### Can I wrap my own React components?

Yes. Reflex can wrap any React component from npm: declare its props and events in Python and Reflex generates the bindings. See the [wrapping React guide](/docs/wrapping-react/overview/).

### Do I need to install components separately?

No. All core components are included when you install Reflex. For enterprise components like AG Grid and AG Charts, install the `reflex-enterprise` package.
"""


@docpage(
    set_path="/library/",
    pseudo_right_bar=True,
    page_title="Python UI Component Library · Reflex Docs",
    show_breadcrumb=False,
)
def library():
    """The component library index.

    Returns:
        The page's headings and body.
    """
    from reflex_docs.pages.docs import component_list, graphing_components

    guide_toc, guide = browse_guide(LIBRARY_GUIDE)

    return browse_page(
        "Component library",
        "Build forms, tables, charts and complete interfaces in Python.",
        featured_components(),
        *category_sections(component_list, rx.el.h2),
        rx.el.div(
            h2_comp(text="Graphing Components"),
            rx.el.p(
                "Discover our range of components for building interactive charts and data visualizations. Create clear, informative, and visually engaging representations of your data with ease.",
                class_name="docs-browse-lead",
            ),
            class_name="docs-library-part",
        ),
        *category_sections(graphing_components, rx.el.h3, "graphing/"),
        guide,
        rx.el.p(
            "Connect your components to data and events with the ",
            rx.el.a("state guides", href="/library/state/"),
            ".",
            class_name="docs-prose",
        ),
        toc=[
            *(
                (2, get_display_name(name))
                for name in ordered_categories(component_list)
            ),
            (2, "Graphing Components"),
            *(
                (3, get_display_name(name))
                for name in ordered_categories(graphing_components)
            ),
            *guide_toc,
        ],
    )
