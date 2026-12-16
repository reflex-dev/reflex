"""Logic for the sidebar component."""

from __future__ import annotations

import functools
from collections.abc import Sequence

import reflex as rx
from reflex.vars import VarData
from reflex_base.utils.imports import ImportVar
from reflex_site_shared.components.docs_shell import (
    docs_left_sidebar,
    docs_sidebar_group,
    docs_sidebar_section,
)
from reflex_site_shared.components.docs_shell import (
    docs_sidebar_category as sidebar_category,
)
from reflex_site_shared.components.docs_shell import docs_sidebar_leaf as sidebar_leaf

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


def _normalize_route_js(pathname: str) -> str:
    """Build the JS expression normalizing a route as docpage routes are registered.

    Drops the /docs frontend path, folds component "/low" pages onto their
    parent, and ends the route with a single trailing slash.

    Args:
        pathname: A JS expression evaluating to the browser's pathname.

    Returns:
        A JS expression evaluating to the normalized app-relative route.
    """
    return (
        f"({pathname}"
        r'.replace(/\/+$/, "").replace(/^\/docs(?=\/|$)/, "")'
        r'.replace(/^(\/library(?=\/).*)\/low$/, "$1") + "/")'
    )


_SIDEBAR_URL_HOOK = (
    f"const docsSidebarUrl = {_normalize_route_js('useLocation().pathname')};"
)

# Groups render open for the route the sidebar first mounted on and the prop
# never changes after that, so React never collapses a group the reader opened
# or closed by hand. Navigation only ever opens groups, from this effect.
_SIDEBAR_INITIAL_URL_HOOK = (
    "const docsSidebarInitialUrl = useRef(docsSidebarUrl).current;"
)

# Open the groups around the active link, then scroll it into view only when it
# falls outside the sidebar's viewport, so clicking a visible link never moves
# the sidebar.
_SIDEBAR_SCROLL_HOOK = """useEffect(() => {
  for (const scroller of document.querySelectorAll(".docs-sidebar-scroll")) {
    const active = scroller.querySelector('a[aria-current="page"]');
    if (!active) continue;
    for (let group = active.closest("details"); group; group = group.parentElement.closest("details")) {
      group.open = true;
    }
    const link = active.getBoundingClientRect();
    const box = scroller.getBoundingClientRect();
    const offset = link.top < box.top ? link.top - box.top : Math.max(0, link.bottom - box.bottom);
    if (offset) scroller.scrollBy({ top: offset, behavior: "instant" });
  }
}, [docsSidebarUrl]);"""

_SIDEBAR_VAR_DATA = VarData(
    imports={
        "react": [ImportVar(tag="useEffect"), ImportVar(tag="useRef")],
        "react-router": [ImportVar(tag="useLocation")],
    },
    hooks={
        _SIDEBAR_URL_HOOK: None,
        _SIDEBAR_INITIAL_URL_HOOK: None,
        _SIDEBAR_SCROLL_HOOK: None,
    },
)

# The current route, for marking the active link.
SIDEBAR_URL: rx.vars.StringVar[str] = rx.Var(
    _js_expr="docsSidebarUrl", _var_type=str, _var_data=_SIDEBAR_VAR_DATA
).to(str)

# The route the sidebar mounted on, for the initial state of each group.
SIDEBAR_INITIAL_URL: rx.vars.StringVar[str] = rx.Var(
    _js_expr="docsSidebarInitialUrl", _var_type=str, _var_data=_SIDEBAR_VAR_DATA
).to(str)

# Either copy can mount hidden: the drawer until it opens, the desktop sidebar
# below its breakpoint, where _SIDEBAR_SCROLL_HOOK has nothing to measure.
# Watch selection and visibility on the mounted rail and reveal the current
# page once it shows, without targeting the hidden copy.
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


def sidebar_link(*children, **props):
    """Create a sidebar link."""
    return rx.link(
        *children,
        underline="none",
        **props,
    )


@rx.memo
def sidebar_leaf_outer(
    item_names: rx.vars.StringVar[str],
    item_link: rx.vars.StringVar[str],
    is_active: rx.vars.BooleanVar,
    guide_margin_class: rx.vars.StringVar[str],
) -> rx.Component:
    """Get the leaf node of the sidebar."""
    return rx.el.li(
        sidebar_link(
            rx.flex(
                rx.text(
                    item_names,
                    margin="0.5em 0.5em 0.2em 0.5em",
                    width="100%",
                    class_name=rx.cond(
                        is_active,
                        "m-0 transition-color text-primary-hover",
                        "m-0 transition-color text-muted-foreground hover:text-foreground",
                    ),
                ),
            ),
            href=item_link,
            aria_current=rx.cond(is_active, "page", "false"),
            class_name="block w-full",
        ),
        class_name="m-0 p-0 !overflow-visible w-full list-none",
    )


def _descendant_links(item: SideBarBase) -> list[str]:
    """Collect the links of every leaf below an item.

    Args:
        item: The sidebar item whose descendants to walk.

    Returns:
        The links of every leaf nested anywhere below ``item``, in sidebar order.
    """
    links = []
    for child in item.children:
        if child.children:
            links.extend(_descendant_links(child))
        elif child.link:
            links.append(child.link)
    return links


def sidebar_item_comp(
    item: SideBarItem,
    url: rx.vars.StringVar[str],
    guide_margin_class: str = "ml-[2.5rem]",
) -> rx.Component:
    """Render an item in the sidebar, recursing into its children."""
    if not item.children:
        if item.outer:
            return sidebar_leaf_outer(
                item_names=item.names,
                item_link=item.link,
                is_active=(url == item.link),
                guide_margin_class=guide_margin_class,
            )
        else:
            return sidebar_leaf(
                title=item.names,
                href=item.link,
                active=(url == item.link),
                guide_margin_class=guide_margin_class,
            )

    if len(item.children) == 1 and not item.children[0].children:
        child = item.children[0]
        return rx.el.li(
            sidebar_link(
                rx.el.p(
                    item.names,
                    class_name="docs-sidebar-group-label m-0 text-sm font-[475] text-foreground",
                ),
                href=child.link,
                aria_current=rx.cond(url == child.link, "page", "false"),
                class_name="flex min-h-8 w-auto ml-[1.5rem] items-center rounded-lg py-1 pl-4 text-foreground hover:!text-foreground transition-colors [&[aria-current=page]]:bg-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
            ),
            class_name="m-0 p-0 w-full list-none",
        )

    return docs_sidebar_group(
        item.names,
        *(
            sidebar_item_comp(item=child, url=url, guide_margin_class="ml-[2.5rem]")
            for child in item.children
        ),
        open_=rx.Var.create(_descendant_links(item)).contains(SIDEBAR_INITIAL_URL),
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
    """Get the previous and next links in the sidebar."""
    url = url.strip("/")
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
    url: rx.vars.StringVar[str],
    connected_line: bool = False,
    guide_margin_class: str = "ml-[2.5rem]",
) -> rx.Component:
    """Render a titled section of the sidebar.

    A SideBarSection among the items stands for the section's landing page: it
    gets no row of its own, so the heading is marked as the current page there.

    Args:
        section_title: The section heading.
        section_url: The section's landing route.
        items: The section's items.
        url: The normalized route of the current page.
        connected_line: Whether to draw the shared vertical guide.
        guide_margin_class: Indentation aligned with the section guide.

    Returns:
        The sidebar section.
    """
    landing = next((item for item in items if isinstance(item, SideBarSection)), None)
    items = filter_out_non_sidebar_items(items)
    return docs_sidebar_section(
        section_title,
        section_url,
        *(
            sidebar_item_comp(item=item, url=url, guide_margin_class=guide_margin_class)
            for item in items
        ),
        connected_line=connected_line,
        active=url == landing.link if landing is not None else False,
    )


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


def _platform_category_index(url: rx.vars.StringVar[str]) -> rx.Var[int]:
    """Pick the Platform category to show for a route in the browser.

    Args:
        url: Normalized route of the current page.

    Returns:
        The index of the first category listing the route, else 0.
    """
    index: rx.Var[int] = rx.Var.create(0)
    for i in reversed(range(1, len(platform_items))):
        index = rx.cond(
            rx.Var.create(_descendant_links(platform_items[i])).contains(url),
            i,
            index,
        )
    return index


def _platform_sections(
    category: SideBarItem,
    url: rx.vars.StringVar[str],
) -> rx.Component:
    """Render the selected Platform category using Framework's section layout.

    Args:
        category: The category with its sections and collapsible groups.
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
                url,
            )
            for section in category.children
        ),
        class_name="m-0 p-0 flex flex-col items-start gap-8  w-full list-none list-style-none",
    )


@rx.memo
def sidebar_comp() -> rx.Component:
    """Render the docs sidebar for the current client-side route.

    The sidebar reads the route from react-router rather than from props, and
    derives its section from it (see ``reflex_docs.sections``), so a single
    mounted instance follows navigation without being rebuilt per page.

    Returns:
        The scrollable sidebar navigation for the active docs section.
    """
    from reflex_docs.pages.docs import enterprise, getting_started, state, ui
    from reflex_docs.pages.docs import workflows as workflows_pages
    from reflex_docs.pages.docs.library import library
    from reflex_docs.pages.docs.recipes_overview import overview

    url = SIDEBAR_URL
    section = sections.docs_section_var(url)
    is_platform = section == sections.PLATFORM
    is_library = section == sections.COMPONENTS
    is_api_reference = section == sections.API_REFERENCE
    is_enterprise = section == sections.ENTERPRISE
    is_default_docs = section == sections.FRAMEWORK

    category_index = _platform_category_index(url)
    platform_categories = rx.el.ul(
        *(
            sidebar_category(
                category.names,
                _first_link(category),
                icon,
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
        class_name="flex flex-col items-start gap-2 w-full list-none",
    )
    platform_content = rx.match(
        category_index,
        *(
            (i, _platform_sections(category, url))
            for i, category in enumerate(platform_items)
        ),
        rx.fragment(),
    )

    docs_categories = rx.el.ul(
        sidebar_category(
            "Framework",
            getting_started.introduction.path,
            "graduation-cap",
            is_default_docs,
        ),
        sidebar_category(
            "Components",
            library.path,
            "layout-panel-left",
            is_library,
        ),
        sidebar_category(
            "API Reference",
            api_reference[0].link,
            "book-text",
            is_api_reference,
        ),
        sidebar_category(
            "Enterprise",
            enterprise.overview.path,
            "building-2",
            is_enterprise,
        ),
        class_name="flex flex-col items-start gap-2 w-full list-none",
    )
    library_content = rx.el.ul(
        create_sidebar_section(
            "Core",
            library.path,
            component_lib,
            url,
        ),
        create_sidebar_section(
            "Graphing",
            library.path,
            graphing_libs,
            url,
        ),
        create_sidebar_section(
            "Other",
            "/library/html/",
            html_lib,
            url,
        ),
        class_name="m-0 p-0 flex flex-col items-start gap-8  w-full list-none list-style-none",
    )
    api_reference_content = rx.el.ul(
        create_sidebar_section(
            "Reference",
            api_reference[0].link,
            api_reference,
            url,
            guide_margin_class="ml-[1.5rem] [&_.pointer-events-none]:hidden",
        ),
        create_sidebar_section(
            "Changelog",
            "/changelog/",
            changelog_items,
            url,
            guide_margin_class="ml-[1.5rem] [&_.pointer-events-none]:hidden",
        ),
        class_name="m-0 p-0 flex flex-col items-start gap-8  w-full list-none list-style-none",
    )
    enterprise_content = rx.el.ul(
        create_sidebar_section(
            "Enterprise Usage",
            enterprise.overview.path,
            enterprise_usage_items,
            url,
        ),
        create_sidebar_section(
            "Components",
            enterprise.components.path,
            enterprise_component_items,
            url,
        ),
        class_name="m-0 p-0 flex flex-col items-start gap-8  w-full list-none list-style-none",
    )
    default_docs_content = rx.el.ul(
        create_sidebar_section(
            "Onboarding",
            getting_started.introduction.path,
            learn,
            url,
        ),
        create_sidebar_section(
            "User Interface",
            ui.overview.path,
            frontend,
            url,
        ),
        create_sidebar_section(
            "State",
            state.overview.path,
            backend,
            url,
        ),
        create_sidebar_section(
            "Workflows",
            workflows_pages.overview.path,
            workflows,
            url,
        ),
        create_sidebar_section(
            "Recipes",
            overview.path,
            recipes,
            url,
        ),
        class_name="m-0 p-0 flex flex-col items-start gap-8  w-full list-none list-style-none",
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
        style={
            "&::-webkit-scrollbar-thumb": {
                "background_color": "transparent",
            },
            "&::-webkit-scrollbar": {
                "background_color": "transparent",
            },
        },
        class_name="docs-sidebar-scroll flex flex-col pb-24 gap-8 items-start h-full pt-8 pr-4 scroll-p-4 overflow-y-scroll overflow-x-hidden hidden-scrollbar w-full 3xl:pl-0 pl-6",
    )


def sidebar(*, mobile: bool = False) -> rx.Component:
    """Render the sidebar navigation for the current route.

    Args:
        mobile: Whether this is the navbar drawer's copy.

    Returns:
        The sidebar container wrapping the sidebar navigation.
    """
    return rx.el.div(
        sidebar_comp(),
        custom_attrs={
            "id": "mobile-sidebar-container" if mobile else "sidebar-container",
            "ref": _REVEAL_CURRENT_PAGE,
        },
        class_name="flex justify-end w-full h-full",
    )


def persistent_sidebar() -> rx.Component:
    """Render the desktop sidebar once, outside of every page's route component.

    Mounted as an app wrap, it survives client-side navigation, so it keeps its
    scroll position and expanded groups instead of being rebuilt per page. It
    overlays the ``docs-sidebar-slot`` spacer each docpage reserves, and CSS
    hides it on pages without that slot.

    Returns:
        The fixed desktop sidebar overlay, for use as an app wrap.
    """
    return rx.fragment(
        rx.el.div(
            rx.el.div(
                docs_left_sidebar(sidebar()),
                class_name="docs-persistent-sidebar-frame mx-auto flex w-full [&_.docs-sidebar]:pointer-events-auto",
            ),
            class_name="docs-persistent-sidebar pointer-events-none fixed inset-x-0 top-[var(--docs-header-height)] z-10",
        )
    )
