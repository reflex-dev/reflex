"""Logic for the sidebar component."""

from __future__ import annotations

import functools
import re
from collections.abc import Sequence

import reflex as rx

from reflex_docs import sections

from .sidebar_items.component_lib import component_lib, graphing_libs, html_lib
from .sidebar_items.enterprise import (
    enterprise_component_items,
    enterprise_items,
    enterprise_usage_items,
)
from .sidebar_items.learn import backend, frontend, learn, workflows
from .sidebar_items.platform import platform_items
from .sidebar_items.recipes import recipes
from .sidebar_items.reference import api_reference, changelog_items
from .state import SideBarBase, SideBarItem, SideBarSection

# Each rail owns its scroll position. Observe route selection on the mounted
# rail so opening the drawer cannot target the hidden desktop copy.
_REVEAL_CURRENT_PAGE = rx.vars.FunctionStringVar.create(
    """(rail) => {
        if (!rail) return;
        let lastPage;
        let frame;
        const reveal = () => {
            const link = rail.querySelector('a[aria-current="page"]');
            const scroller = rail.firstElementChild;
            if (!link || !scroller || !scroller.clientHeight || !link.getClientRects().length) {
                lastPage = undefined;
                return;
            }
            if (lastPage === link.href) return;
            lastPage = link.href;
            const bounds = scroller.getBoundingClientRect();
            const row = link.getBoundingClientRect();
            if (row.top < bounds.top) scroller.scrollTop += row.top - bounds.top;
            else if (row.bottom > bounds.bottom) scroller.scrollTop += row.bottom - bounds.bottom;
        };
        const schedule = () => {
            cancelAnimationFrame(frame);
            frame = requestAnimationFrame(reveal);
        };
        const selection = new MutationObserver(schedule);
        selection.observe(rail, {
            subtree: true, childList: true, attributeFilter: ['aria-current', 'href']
        });
        const visibility = new ResizeObserver(schedule);
        visibility.observe(rail);
        schedule();
        return () => {
            cancelAnimationFrame(frame);
            selection.disconnect();
            visibility.disconnect();
        };
    }"""
)


# Outline paths of the four framework areas, drawn on a 24px grid.
_AREA_ICON_PATHS = {
    sections.FRAMEWORK: "M3 9L12 5L21 9L12 13ZM7 11V16C10 18.5 14 18.5 17 16V11",
    sections.COMPONENTS: "M4 4H10V10H4ZM14 4H20V10H14ZM4 14H10V20H4ZM14 14H20V20H14Z",
    sections.API_REFERENCE: "M6 3H18V21H6ZM9 8H15M9 12H15M9 16H12",
    sections.ENTERPRISE: "M4 21V4H14V21M14 9H20V21M2.5 21H21.5M8 8H10M8 12H10M8 16H10",
}


def outline_icon(path: str, size: int, **props) -> rx.Component:
    """Draw a decorative outline icon in the current text color.

    Args:
        path: SVG path data on a 24px grid.
        size: Rendered width and height in pixels.
        **props: Extra props for the svg element.

    Returns:
        The icon.
    """
    return rx.el.svg(
        rx.el.path(d=path),
        width=str(size),
        height=str(size),
        view_box="0 0 24 24",
        fill="none",
        stroke="currentColor",
        stroke_width="1.6",
        stroke_linecap="round",
        stroke_linejoin="round",
        custom_attrs={"aria-hidden": "true"},
        **props,
    )


def sidebar_category(
    name: str, href: str, icon: rx.Component, active: rx.Var[bool] | bool
) -> rx.Component:
    """Render a top-level area link.

    Args:
        name: Visible area name.
        href: Area landing route.
        icon: Icon shown left of the name.
        active: Whether the current page belongs to the area.

    Returns:
        The area row.
    """
    return rx.el.li(
        rx.el.a(
            icon,
            rx.el.h3(name),
            href=href,
            aria_current=rx.cond(active, "true", "false"),
            custom_attrs={"aria-label": f"Navigate to {name}"},
            class_name="docs-nav-area",
        ),
    )


@rx.memo
def sidebar_leaf(
    title: rx.vars.StringVar[str],
    href: rx.vars.StringVar[str],
    active: rx.vars.BooleanVar,
) -> rx.Component:
    """Render a page link.

    Args:
        title: Visible page label.
        href: Page route.
        active: Whether this is the current page.

    Returns:
        The page row.
    """
    return rx.el.li(
        rx.el.a(
            rx.el.p(title),
            href=href,
            aria_current=rx.cond(active, "page", "false"),
        ),
    )


def sidebar_item_comp(
    item_index: int,
    item: SideBarItem,
    index: rx.vars.ArrayVar[list[int]],
    url: rx.vars.StringVar[str],
) -> rx.Component:
    """Render an item in the sidebar, recursing into its children.

    Args:
        item_index: The item's position among its siblings.
        item: The item to render.
        index: The path of open groups leading to the current page.
        url: The normalized route of the current page.

    Returns:
        A page link, a direct link for a single-page group, or a disclosure.
    """
    if not item.children:
        return sidebar_leaf(title=item.names, href=item.link, active=url == item.link)

    if len(item.children) == 1 and not item.children[0].children:
        child = item.children[0]
        return rx.el.li(
            rx.el.a(
                rx.el.p(item.names, class_name="docs-sidebar-group-label"),
                href=child.link,
                aria_current=rx.cond(url == child.link, "page", "false"),
                class_name="docs-nav-row",
            ),
        )

    is_open = (index.length() > 0) & (index[0] == item_index)
    nested_index = rx.cond(is_open, index[1:], []).to(list[int])
    return rx.el.li(
        rx.el.details(
            rx.el.summary(
                rx.el.p(item.names, class_name="docs-sidebar-group-label"),
                outline_icon("M6 9L12 15L18 9", 14),
                class_name="docs-nav-row",
            ),
            rx.el.ul(
                *(
                    sidebar_item_comp(child_index, child, nested_index, url)
                    for child_index, child in enumerate(item.children)
                ),
            ),
            open=is_open,
            class_name="docs-nav-group",
        ),
    )


def calculate_index(sidebar_items, url: str) -> list[int]:
    sidebar_items = (
        sidebar_items if isinstance(sidebar_items, list) else [sidebar_items]
    )
    index_list = []

    if not url:
        return index_list

    url = url.rstrip("/") + "/"
    sub = 0
    for i, item in enumerate(sidebar_items):
        if isinstance(item, SideBarSection):
            sub += 1
        if item.link == url:
            return [i - sub]
        index = calculate_index(item.children, url)
        if index:
            return [i - sub, *index]

    return index_list


def append_to_items(items, flat_items):
    for item in items:
        if not item.children and not item.exclude_from_prev_next:
            flat_items.append(item)
        append_to_items(item.children, flat_items)


framework_pages = []
append_to_items(
    learn
    + frontend
    + backend
    + workflows
    + component_lib
    + graphing_libs
    + html_lib
    + recipes
    + api_reference
    + changelog_items
    + enterprise_items,
    framework_pages,
)
platform_pages = []
append_to_items(platform_items, platform_pages)
flat_items = framework_pages + platform_pages


def get_prev_next(url):
    """Get the previous and next links in the sidebar.

    A page with older releases has the links of the changelog it continues.
    """
    url = _OLDER_CHANGELOG.sub(r"\1", f"/{url.strip('/')}").strip("/")
    pages = (
        platform_pages
        if sections.docs_section(url) == sections.PLATFORM
        else framework_pages
    )
    for i, item in enumerate(pages):
        if item.link.strip("/") == url:
            prev_link = pages[i - 1] if i > 0 else None
            next_link = pages[i + 1] if i < len(pages) - 1 else None
            return prev_link, next_link
    return None, None


@functools.cache
def _labels_by_route() -> dict[str, str]:
    """Map each sidebar link, without slashes, to its first sidebar label.

    Returns:
        The label of each linked page.
    """
    labels: dict[str, str] = {}
    for item in flat_items:
        labels.setdefault(item.link.strip("/"), item.names)
    return labels


def sidebar_label(url: str) -> str | None:
    """Get the sidebar label of a docs page.

    Args:
        url: The page's app-relative route.

    Returns:
        The label the sidebar shows for the page, or None if it has no entry.
    """
    return _labels_by_route().get(url.strip("/"))


def filter_out_non_sidebar_items(items: Sequence[SideBarBase]) -> list[SideBarItem]:
    """Filter out non-sidebar items making sure only SideBarItems are present.

    Args:
        items: The items to filter.

    Return:
        The filtered side bar items.
    """
    return [item for item in items if isinstance(item, SideBarItem)]


def create_sidebar_section(
    section_title: str,
    section_url: str,
    items: Sequence[SideBarBase],
    index: rx.vars.ArrayVar[list[int]],
    url: rx.vars.StringVar[str],
) -> rx.Component:
    """Render a titled section of the sidebar.

    A SideBarSection among the items stands for the section's landing page: it
    gets no row of its own, so the heading is marked as the current page there.

    Args:
        section_title: The section heading.
        section_url: The section's landing route.
        items: The section's items.
        index: The path of open groups leading to the current page.
        url: The normalized route of the current page.

    Returns:
        The sidebar section.
    """
    landing = next((item for item in items if isinstance(item, SideBarSection)), None)
    items = filter_out_non_sidebar_items(items)
    active = url == landing.link if landing is not None else False
    return rx.el.li(
        rx.el.a(
            rx.el.h2(section_title),
            href=section_url,
            aria_current=rx.cond(active, "page", "false"),
            class_name="docs-nav-caption",
        ),
        rx.el.ul(
            *(
                sidebar_item_comp(item_index, item, index, url)
                for item_index, item in enumerate(items)
            ),
        ),
    )


# The pages that continue a changelog; the main one has no package in its route.
_OLDER_CHANGELOG = re.compile(r"^(/changelog(?:/.+(?=-older))?)[/-]older(?:-\d+)?$")


def normalize_url(url: str | None) -> str:
    """Normalize a docs route for static sidebar selection."""
    if not url:
        return "/"
    path = str(url).split("#", 1)[0].split("?", 1)[0]
    if not path.startswith("/"):
        path = f"/{path}"
    path = path.rstrip("/")
    if path == "/docs":
        path = "/"
    elif path.startswith("/docs/"):
        path = path.removeprefix("/docs")
    if path.startswith("/library/") and path.endswith("/low"):
        path = path.removesuffix("/low")
    path = _OLDER_CHANGELOG.sub(r"\1", path)
    return path.rstrip("/") + "/"


def _first_link(item: SideBarItem) -> str:
    """Return the first guide's route for a category or section heading."""
    while item.children:
        item = item.children[0]
    return item.link


def platform_breadcrumbs(url: str) -> list[tuple[str, str | None]]:
    """Use sidebar labels for Platform pages that retain their old URLs.

    Args:
        url: Normalized app-relative path.

    Returns:
        Category, optional section and current page, or an empty list if unlisted.
    """
    index = calculate_index(platform_items, url)
    if not index:
        return []
    category_idx, section_idx, group_idx, page_idx = index
    category = platform_items[category_idx]
    section = category.children[section_idx]
    page = section.children[group_idx].children[page_idx]
    landing = _first_link(category)
    if url == landing:
        return [(category.names, landing)]
    items: list[tuple[str, str | None]] = [(category.names, landing)]
    if _first_link(section) != landing:
        items.append((section.names, None))
    items.append((page.names, url))
    return items


def _platform_sections(
    category: SideBarItem,
    index: rx.vars.ArrayVar[list[int]],
    url: rx.vars.StringVar[str],
) -> rx.Component:
    """Render the selected Platform category using Framework's section layout.

    Args:
        category: The category with its sections and collapsible groups.
        index: Selected section, group and page within the category.
        url: Normalized route of the current page.

    Returns:
        The sidebar sections for the category.
    """
    return rx.el.ul(
        *(
            create_sidebar_section(
                section.names,
                _first_link(section),
                section.children,
                rx.cond(index[0] == i, index[1:], []).to(list[int]),
                url,
            )
            for i, section in enumerate(category.children)
        ),
    )


@rx.memo
def sidebar_comp(
    url: rx.vars.StringVar[str],
    section: rx.vars.StringVar[str],
    learn_index: rx.vars.ArrayVar[list[int]],
    component_lib_index: rx.vars.ArrayVar[list[int]],
    frontend_index: rx.vars.ArrayVar[list[int]],
    backend_index: rx.vars.ArrayVar[list[int]],
    workflows_index: rx.vars.ArrayVar[list[int]],
    html_lib_index: rx.vars.ArrayVar[list[int]],
    graphing_libs_index: rx.vars.ArrayVar[list[int]],
    api_reference_index: rx.vars.ArrayVar[list[int]],
    changelog_index: rx.vars.ArrayVar[list[int]],
    recipes_index: rx.vars.ArrayVar[list[int]],
    enterprise_usage_index: rx.vars.ArrayVar[list[int]],
    enterprise_component_index: rx.vars.ArrayVar[list[int]],
    platform_index: rx.vars.ArrayVar[list[int]],
) -> rx.Component:
    """Render the docs sidebar.

    The function is decorated with ``rx.memo`` so the rendered tree compiles
    to a single React component that receives the runtime ``url`` and per-section
    indices as props. ``url`` is expected to be pre-normalized by the caller
    (see ``sidebar`` below), which also computes the route's ``section`` (see
    ``reflex_docs.sections``).
    """
    from reflex_docs.pages.docs import enterprise, getting_started, state, ui
    from reflex_docs.pages.docs import workflows as workflows_pages
    from reflex_docs.pages.docs.library import library
    from reflex_docs.pages.docs.recipes_overview import overview

    is_platform = section == sections.PLATFORM
    is_library = section == sections.COMPONENTS
    is_api_reference = section == sections.API_REFERENCE
    is_enterprise = section == sections.ENTERPRISE
    is_default_docs = section == sections.FRAMEWORK

    category_index = rx.cond(platform_index.length() > 0, platform_index[0], 0)
    platform_categories = rx.el.ul(
        *(
            sidebar_category(
                category.names,
                _first_link(category),
                rx.icon(icon, size=18, stroke_width=1.6, aria_hidden=True),
                category_index == i,
            )
            for i, (category, icon) in enumerate(
                zip(
                    platform_items,
                    ("layers", "plug", "building-2"),
                    strict=True,
                )
            )
        ),
    )
    platform_content = rx.match(
        category_index,
        *(
            (i, _platform_sections(category, platform_index[1:], url))
            for i, category in enumerate(platform_items)
        ),
        rx.fragment(),
    )

    docs_categories = rx.el.ul(
        sidebar_category(
            "Framework",
            getting_started.introduction.path,
            outline_icon(_AREA_ICON_PATHS[sections.FRAMEWORK], 18),
            is_default_docs,
        ),
        sidebar_category(
            "Components",
            library.path,
            outline_icon(_AREA_ICON_PATHS[sections.COMPONENTS], 18),
            is_library,
        ),
        sidebar_category(
            "API Reference",
            "/api-reference/",
            outline_icon(_AREA_ICON_PATHS[sections.API_REFERENCE], 18),
            is_api_reference,
        ),
        sidebar_category(
            "Enterprise",
            enterprise.overview.path,
            outline_icon(_AREA_ICON_PATHS[sections.ENTERPRISE], 18),
            is_enterprise,
        ),
    )
    library_content = rx.el.ul(
        create_sidebar_section(
            "Core",
            library.path,
            component_lib,
            component_lib_index,
            url,
        ),
        create_sidebar_section(
            "Graphing",
            library.path,
            graphing_libs,
            graphing_libs_index,
            url,
        ),
        create_sidebar_section(
            "Other",
            "/library/html/",
            html_lib,
            html_lib_index,
            url,
        ),
    )
    api_reference_content = rx.el.ul(
        create_sidebar_section(
            "Reference",
            "/api-reference/",
            api_reference,
            api_reference_index,
            url,
        ),
        create_sidebar_section(
            "Changelog",
            "/changelog/",
            changelog_items,
            changelog_index,
            url,
        ),
    )
    enterprise_content = rx.el.ul(
        create_sidebar_section(
            "Enterprise Usage",
            enterprise.overview.path,
            enterprise_usage_items,
            enterprise_usage_index,
            url,
        ),
        create_sidebar_section(
            "Components",
            enterprise.components.path,
            enterprise_component_items,
            enterprise_component_index,
            url,
        ),
    )
    default_docs_content = rx.el.ul(
        create_sidebar_section(
            "Onboarding",
            getting_started.introduction.path,
            learn,
            learn_index,
            url,
        ),
        create_sidebar_section(
            "User Interface",
            ui.overview.path,
            frontend,
            frontend_index,
            url,
        ),
        create_sidebar_section(
            "State",
            state.overview.path,
            backend,
            backend_index,
            url,
        ),
        create_sidebar_section(
            "Workflows",
            workflows_pages.overview.path,
            workflows,
            workflows_index,
            url,
        ),
        create_sidebar_section(
            "Recipes",
            overview.path,
            recipes,
            recipes_index,
            url,
        ),
    )
    docs_content = rx.cond(
        is_library,
        library_content,
        rx.cond(
            is_api_reference,
            api_reference_content,
            rx.cond(
                is_enterprise,
                enterprise_content,
                default_docs_content,
            ),
        ),
    )

    return rx.box(
        rx.cond(is_platform, platform_categories, docs_categories),
        rx.cond(is_platform, platform_content, docs_content),
        class_name="docs-nav hidden-scrollbar overflow-y-scroll",
    )


def sidebar(
    url=None, *, mobile: bool = False, container_id: str | None = None
) -> rx.Component:
    """Render the sidebar.

    ``sidebar`` stays as a regular function (rather than a memo) because its
    body invokes Python-only helpers like ``normalize_url`` and
    ``calculate_index`` that aren't expressible as Var operations.

    Args:
        url: The current page's path.
        mobile: Whether this copy is the header menu on narrow screens.
        container_id: Element id for a further narrow-screen copy on the same page.

    Returns:
        The section navigation, scrolled to the current page.
    """
    normalized_url = normalize_url(url)
    return rx.box(
        sidebar_comp(
            url=normalized_url,
            section=sections.docs_section(normalized_url),
            learn_index=calculate_index(learn, normalized_url),
            component_lib_index=calculate_index(component_lib, normalized_url),
            frontend_index=calculate_index(frontend, normalized_url),
            backend_index=calculate_index(backend, normalized_url),
            workflows_index=calculate_index(workflows, normalized_url),
            html_lib_index=calculate_index(html_lib, normalized_url),
            graphing_libs_index=calculate_index(graphing_libs, normalized_url),
            api_reference_index=calculate_index(api_reference, normalized_url),
            changelog_index=calculate_index(changelog_items, normalized_url),
            recipes_index=calculate_index(recipes, normalized_url),
            enterprise_usage_index=calculate_index(
                enterprise_usage_items, normalized_url
            ),
            enterprise_component_index=calculate_index(
                enterprise_component_items, normalized_url
            ),
            platform_index=calculate_index(platform_items, normalized_url),
        ),
        custom_attrs={
            "id": container_id
            or ("mobile-sidebar-container" if mobile else "sidebar-container"),
            "ref": _REVEAL_CURRENT_PAGE,
        },
        class_name="w-full h-full"
        + (" docs-nav-touch" if mobile or container_id else ""),
    )
