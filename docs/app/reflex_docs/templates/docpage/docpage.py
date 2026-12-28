"""Template for documentation pages."""

import functools
import os
import sys
from collections.abc import Callable, Collection, Sequence
from pathlib import Path
from urllib.parse import quote

import reflex as rx
import reflex_components_internal as ui
from reflex.utils.format import to_snake_case, to_title_case
from reflex_site_shared.components.blocks.code import *
from reflex_site_shared.components.blocks.demo import *
from reflex_site_shared.components.blocks.headings import *
from reflex_site_shared.components.blocks.typography import *
from reflex_site_shared.components.docs_page_actions import docs_page_actions
from reflex_site_shared.components.docs_shell import docs_feedback_button_toc
from reflex_site_shared.route import Route, get_path
from reflex_site_shared.templates.docs import docs_layout_shell

from reflex_docs.components.docpage.footer import docs_page_feedback, docs_site_footer
from reflex_docs.sections import PLATFORM, navbar_tab
from reflex_docs.utils.acronyms import uppercase_acronyms

_REGISTERED_DOC_ROUTES: set[str] = set()

# The docs app lives at <repo>/docs/app; source files are linked relative to <repo>.
REPO_ROOT = Path(__file__).resolve().parents[5]
# Installed packages may live in a venv inside the checkout; their files are not
# editable on GitHub.
_SYS_PREFIX = Path(sys.prefix).resolve()
GITHUB_REPO_URL = "https://github.com/reflex-dev/reflex"

# Normalized route -> GitHub edit URL used by the page footer.
doc_edit_hrefs: dict[str, str] = {}


def _normalize_doc_route(path: str) -> str:
    """Normalize a docs route to use leading and trailing slashes."""
    route = f"/{path.strip('/')}"
    return "/" if route == "/" else f"{route}/"


def _register_doc_route(path: str) -> None:
    """Track a route registered through the docpage template."""
    _REGISTERED_DOC_ROUTES.add(_normalize_doc_route(path))


def github_edit_url(source_path: str | None) -> str:
    """Build the GitHub edit URL for the file a docs page is generated from.

    Args:
        source_path: Path of the markdown or Python source of the page.

    Returns:
        The edit URL of the file, or an empty string when there is no editable
        source in this checkout (e.g. docs shipped inside an installed package).
        Preview builds can select their source branch with ``DOCS_GITHUB_REF``.
    """
    if source_path is None:
        return ""
    resolved = Path(source_path).resolve()
    if not resolved.is_relative_to(REPO_ROOT) or resolved.is_relative_to(_SYS_PREFIX):
        return ""
    ref = quote(os.environ.get("DOCS_GITHUB_REF") or "main", safe="")
    relative_path = quote(resolved.relative_to(REPO_ROOT).as_posix())
    return f"{GITHUB_REPO_URL}/edit/{ref}/{relative_path}"


def _resolve_breadcrumb_href(
    href: str, registered_routes: Collection[str] | None = None
) -> str | None:
    """Resolve a generated breadcrumb href to a registered docs route.

    Breadcrumbs are built from path segments, but intermediate segments (e.g.
    ``/ai`` or ``/hosting``) are often just categories with no page of their
    own. This returns the matching route, preferring an ``overview`` child when
    the bare path is not itself a page, or ``None`` when no registered route
    exists so the caller can render the segment as non-clickable text instead of
    a broken link.

    Args:
        href: The generated, app-relative breadcrumb href (no ``/docs`` prefix).
        registered_routes: Routes to match against. Defaults to the routes
            registered through the docpage template.

    Returns:
        The resolved route, or ``None`` if no registered route matches.
    """
    routes = _REGISTERED_DOC_ROUTES if registered_routes is None else registered_routes
    route = _normalize_doc_route(href)
    if route in routes:
        return route

    overview_route = _normalize_doc_route(f"{route}overview")
    if overview_route in routes:
        return overview_route

    return None


# Marks the heading being read in both heading lists, names it in the phone page
# bar, and closes that bar the way a menu closes. Runs once per mounted page.
_TRACK_HEADINGS = rx.vars.FunctionStringVar.create(
    r"""(layout) => {
        const lists = [...(layout?.querySelectorAll('[data-docs-toc]') ?? [])];
        if (!lists.length) return;
        const bar = layout.querySelector('.docs-page-bar');
        const label = bar?.querySelector('[data-docs-toc-current]');
        const fragment = (hash) => {
            try { return decodeURIComponent(hash.slice(1)); }
            catch { return hash.slice(1); }
        };
        const links = lists.map((list) => [...list.querySelectorAll('a')]);
        const ids = links[0].map((link) => fragment(link.hash));
        let current = -1;
        let chosen = false;
        let frame = 0;
        const select = (index) => {
            if (index < 0 || index === current) return;
            current = index;
            links.forEach((group, i) => {
                group.forEach((link, j) => {
                    if (j === index) link.setAttribute('aria-current', 'location');
                    else link.removeAttribute('aria-current');
                });
                const list = lists[i];
                const row = group[index].getBoundingClientRect();
                const box = list.getBoundingClientRect();
                if (row.top < box.top) list.scrollTop += row.top - box.top;
                else if (row.bottom > box.bottom) list.scrollTop += row.bottom - box.bottom;
            });
            if (label) label.textContent = links[0][index].textContent;
        };
        const update = () => {
            frame = 0;
            if (chosen) return;
            const line = window.innerHeight * 0.28;
            const atEnd = window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 2;
            let index = 0;
            if (window.scrollY > 0) ids.forEach((id, i) => {
                const heading = document.getElementById(id);
                if (heading && (atEnd || heading.getBoundingClientRect().top <= line)) index = i;
            });
            select(index);
        };
        const onScroll = () => { frame ||= requestAnimationFrame(update); };
        const release = () => { chosen = false; };
        const choose = (hash) => {
            const index = ids.indexOf(fragment(hash));
            if (index < 0) return;
            chosen = true;
            select(index);
        };
        const onHash = () => choose(window.location.hash);
        const close = () => { if (bar) bar.open = false; };
        const onClick = (event) => {
            const link = event.target.closest?.('[data-docs-toc] a');
            if (link && !event.metaKey && !event.ctrlKey && !event.shiftKey) {
                choose(link.hash);
                close();
            } else if (bar?.open && !bar.contains(event.target)) close();
        };
        const onKey = (event) => {
            release();
            if (event.key !== 'Escape' || !bar?.open) return;
            close();
            bar.querySelector('summary').focus();
        };
        update();
        onHash();
        window.addEventListener('scroll', onScroll, {passive: true});
        window.addEventListener('hashchange', onHash);
        window.addEventListener('wheel', release, {passive: true});
        window.addEventListener('touchmove', release, {passive: true});
        window.addEventListener('pointerdown', release);
        window.addEventListener('keydown', onKey);
        document.addEventListener('click', onClick);
        return () => {
            cancelAnimationFrame(frame);
            window.removeEventListener('scroll', onScroll);
            window.removeEventListener('hashchange', onHash);
            window.removeEventListener('wheel', release);
            window.removeEventListener('touchmove', release);
            window.removeEventListener('pointerdown', release);
            window.removeEventListener('keydown', onKey);
            document.removeEventListener('click', onClick);
        };
    }"""
)


def _heading_links(toc: Sequence[tuple[int, str]], path: str, **props) -> rx.Component:
    """List links to a page's headings.

    Args:
        toc: Heading levels and labels.
        path: The page route the fragments belong to.
        **props: Extra props for the list.

    Returns:
        The list of heading links.
    """
    return rx.el.ul(
        *(
            rx.el.li(
                rx.el.a(
                    text,
                    # The heading's own anchor is slugged the same way.
                    href=f"{path}#{text.lower().replace(' ', '-')}",
                ),
                class_name="docs-toc-nested" if level > 2 else "",
            )
            for level, text in toc
        ),
        custom_attrs={"data-docs-toc": ""},
        **props,
    )


def docs_toc(toc: Sequence[tuple[int, str]], path: str) -> rx.Component:
    """Render the desktop column that lists the page's headings.

    Args:
        toc: Heading levels and labels.
        path: The page route.

    Returns:
        The sticky "On this page" column.
    """
    return rx.el.nav(
        rx.el.p("On this page"),
        _heading_links(toc, path, id="toc-navigation"),
        docs_feedback_button_toc(),
        aria_label="On this page",
        class_name="docs-toc sticky",
    )


def docs_page_bar(toc: Sequence[tuple[int, str]], path: str) -> rx.Component:
    """Render the sticky disclosure that lists headings on narrow screens.

    Args:
        toc: Heading levels and labels.
        path: The page route.

    Returns:
        The page bar, naming the heading being read.
    """
    from reflex_docs.templates.docpage.sidebar.sidebar import outline_icon

    # Chrome skips a disclosure that is itself an item of a reading-flow
    # container, so the landmark around it is the grid item.
    return rx.el.nav(
        rx.el.details(
            rx.el.summary(
                rx.el.span("On this page"),
                rx.el.span(toc[0][1], custom_attrs={"data-docs-toc-current": ""}),
                outline_icon("M6 9L12 15L18 9", 18),
            ),
            _heading_links(toc, path),
            class_name="docs-page-bar",
        ),
        aria_label="On this page",
        class_name="docs-page-nav",
    )


DOCS_PROD_BASE = "https://reflex.dev/docs"


@rx.memo
def docpage_feedback(path: rx.Var[str], edit_href: rx.Var[str]) -> rx.Component:
    """Render the feedback row for a Reflex docs route.

    Args:
        path: The route of the current page, without a trailing slash.
        edit_href: GitHub edit URL of the page's source file.

    Returns:
        The feedback row.
    """
    return docs_page_feedback(
        issue_href=(
            f"{GITHUB_REPO_URL}/issues/new"
            "?template=documentation.md"
            "&labels=documentation"
            f"&title=Issue%20with%20{DOCS_PROD_BASE}{path}"
            f"&body=Path:%20{DOCS_PROD_BASE}{path}%0A%0A"
        ),
        edit_href=edit_href,
    )


LLMS_FULL_TXT_PATH = "/llms-full.txt"


def breadcrumb_data(path: str, title: str) -> dict:
    """Build structured breadcrumbs using the visible navigation's route resolver.

    Args:
        path: The app-relative documentation path.
        title: The current page's name.

    Returns:
        A schema.org BreadcrumbList with canonical public URLs.
    """
    base = DOCS_PROD_BASE
    canonical = base + _normalize_doc_route(path)
    items = [
        {
            "@type": "ListItem",
            "position": 1,
            "name": "Documentation",
            "item": base + "/",
        }
    ]
    seen = {base + "/", canonical}
    for label, href in _breadcrumb_items(path)[:-1]:
        if href is None or base + href in seen:
            continue
        items.append({
            "@type": "ListItem",
            "position": len(items) + 1,
            "name": label,
            "item": base + href,
        })
        seen.add(base + href)
    if canonical != base + "/":
        items.append({
            "@type": "ListItem",
            "position": len(items) + 1,
            "name": title,
            "item": canonical,
        })
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": items,
    }


# Route segments whose section goes by another name in the navbar and sidebar.
_SECTION_LABELS = {"hosting": "Cloud", "library": "Components"}


def _breadcrumb_label(segment: str) -> str:
    """Turn a route segment into a breadcrumb label, keeping acronyms uppercase.

    Args:
        segment: A kebab- or snake-case route segment, such as ``api-reference``.

    Returns:
        The section's navigation name for a section segment, such as ``Cloud``
        for ``hosting``; otherwise the title-cased label, such as ``API Reference``.
    """
    if (label := _SECTION_LABELS.get(segment)) is not None:
        return label
    return uppercase_acronyms(to_title_case(to_snake_case(segment), sep=" "))


def _same_letters(label: str, segment: str) -> bool:
    """Whether a label spells a route segment, ignoring case and punctuation.

    Args:
        label: A display name, such as ``Upgrading to 0.11``.
        segment: A route segment, such as ``upgrading-to-0-11``.

    Returns:
        True when both have the same letters and digits in the same order.
    """
    return [c for c in label.lower() if c.isalnum()] == [
        c for c in segment.lower() if c.isalnum()
    ]


def _breadcrumb_items(
    path: str, names: Sequence[str] = ()
) -> list[tuple[str, str | None]]:
    """List the visible breadcrumb labels and their links.

    Args:
        path: The app-relative documentation path.
        names: The current page's display names, such as its title and sidebar
            label. The first one that spells the last route segment labels it, so
            "upgrading-to-0-11" reads "Upgrading to 0.11"; a name with other words
            is skipped and the segment is title-cased like its parents.

    Returns:
        A ``(label, href)`` pair per Platform navigation level or URL segment. ``href`` is None for category
        segments that have no page of their own.
    """
    segments = [segment for segment in path.split("/") if segment and segment != "docs"]
    route = _normalize_doc_route("/".join(segments))
    if navbar_tab(route) == PLATFORM:
        from reflex_docs.templates.docpage.sidebar.sidebar import platform_breadcrumbs

        if trail := platform_breadcrumbs(route):
            return trail
    items = []
    current_path = ""
    for segment in segments:
        current_path += f"/{segment}"
        items.append((
            _breadcrumb_label(segment),
            _resolve_breadcrumb_href(current_path),
        ))
    if items:
        for name in names:
            label = uppercase_acronyms(name)
            if _same_letters(label, segments[-1]):
                items[-1] = (label, items[-1][1])
                break
    return items


def breadcrumb(
    path: str,
    nav_sidebar: rx.Component,
    doc_content: str | None = None,
    names: Sequence[str] = (),
) -> rx.Component:
    """Render the row above a title: section navigation, trail and page actions.

    Args:
        path: The app-relative documentation path.
        nav_sidebar: Sidebar shown in the drawer on narrow screens.
        doc_content: The page's Markdown, when it can be copied.
        names: The current page's display names (see ``_breadcrumb_items``).

    Returns:
        The breadcrumb row.
    """
    from reflex_docs.components.docpage.navbar.buttons.sidebar import (
        docs_sidebar_drawer,
    )
    from reflex_docs.templates.docpage.sidebar.sidebar import outline_icon

    # Category segments (e.g. /ai, /hosting) often have no page of their own, so
    # they stay plain text instead of linking to a 404.
    crumbs = [
        rx.el.li(
            rx.el.span(label) if href is None else rx.el.a(label, href=href),
        )
        for label, href in _breadcrumb_items(path, names)
    ]
    return rx.el.div(
        docs_sidebar_drawer(
            nav_sidebar,
            trigger=rx.el.button(
                outline_icon("M4 7H20M4 12H20M4 17H13", 18),
                type="button",
                aria_label="Open documentation navigation",
                class_name="docs-nav-trigger",
            ),
        ),
        rx.el.nav(rx.el.ol(*crumbs), aria_label="Breadcrumb"),
        docs_page_actions(
            markdown_url=f"{DOCS_PROD_BASE}{path.rstrip('/')}.md",
            llms_full_txt_url=LLMS_FULL_TXT_PATH,
        )
        if doc_content
        else rx.fragment(),
    )


def page_navigation_link(title: str, href: str, *, forward: bool) -> rx.Component:
    """Render the entire adjacent-page block as a single link.

    Args:
        title: Destination page title.
        href: Destination route.
        forward: Whether this is the next page rather than the previous page.

    Returns:
        Padded link containing the direction and destination title.
    """
    arrow = rx.el.span("→" if forward else "←", aria_hidden="true")
    return rx.el.a(
        rx.el.span("Next" if forward else "Back"),
        rx.el.span(*([title, " ", arrow] if forward else [arrow, " ", title])),
        href=href,
        class_name=(
            "-m-3 flex min-w-0 flex-col gap-1 rounded-lg p-3 no-underline "
            "focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring "
            + (
                "col-start-2 items-end text-right"
                if forward
                else "items-start text-left"
            )
        ),
    )


def docpage(
    set_path: str | None = None,
    t: str | None = None,
    right_sidebar: bool = True,
    page_title: str | None = None,
    pseudo_right_bar: bool = False,
    description: str | None = None,
    image: str | None = None,
    source_path: str | None = None,
    show_breadcrumb: bool = True,
    component_name: str | None = None,
):
    """A template that most pages on the reflex.dev site should use.

    This template wraps the webpage with the navbar and footer.

    Args:
        set_path: The path to set for the sidebar.
        t: The title to set for the page.
        right_sidebar: Whether to show the right sidebar.
        page_title: The full title to set for the page. If None, defaults to `{title} · Reflex Docs`.
        pseudo_right_bar: Whether to give the article the width of the headings
            column. Narrow screens still list the headings in the page bar.
        description: The meta description for the page. If None, a descriptive
            fallback derived from the page title is used so the page always has
            a non-empty, page-specific meta description.
        image: Social-preview image (relative path or absolute URL).
        source_path: File the page is generated from, used for the footer's
            "Edit this page" link. Defaults to the Python file defining the page.
        show_breadcrumb: Whether to display the page breadcrumb. Mobile sidebar
            access remains available when the breadcrumb is hidden.
        component_name: The public component name a library page documents,
            used to lead its search title.

    Returns:
        A wrapper function that returns the full webpage.
    """

    def docpage(contents: Callable[[], Route]) -> Route:
        """Wrap a component in a docpage template.

        Args:
            contents: A function that returns a page route.

        Returns:
            The final route with the template applied.
        """
        path = get_path(contents, "reflex-docs/pages") if set_path is None else set_path
        _register_doc_route(path)
        framework_onboarding = path in {
            "/getting-started/introduction/",
            "/getting-started/installation/",
            "/getting-started/basics/",
        }
        # Pages built in Python are edited in the module that defines them.
        edit_href = github_edit_url(
            source_path
            if source_path is not None
            else getattr(getattr(contents, "__code__", None), "co_filename", None)
        )
        doc_edit_hrefs[_normalize_doc_route(path)] = edit_href

        title = contents.__name__.replace("_", " ").title() if t is None else t

        @functools.wraps(contents)
        def wrapper(*args, **kwargs) -> rx.Component:
            """The actual function wrapper.

            Args:
                *args: Args to pass to the contents function.
                **kwargs: Kwargs to pass to the contents function.

            Returns:
                The page with the template applied.
            """
            from reflex_docs.templates.docpage.sidebar import (
                get_prev_next,
                sidebar_label,
            )
            from reflex_docs.templates.docpage.sidebar import sidebar as sb
            from reflex_docs.views.docs_navbar import docs_navbar

            sidebar = sb(url=path)

            nav_sidebar = sb(url=path, container_id="drawer-sidebar-container")

            prev, next = get_prev_next(path)
            links = []

            if prev:
                links.append(
                    page_navigation_link(
                        prev.alt_name_for_next_prev or prev.names,
                        prev.link,
                        forward=False,
                    )
                )
            if next:
                links.append(
                    page_navigation_link(
                        next.alt_name_for_next_prev or next.names,
                        next.link,
                        forward=True,
                    )
                )

            toc = []
            doc_content = None
            if not isinstance(contents, rx.Component):
                comp = contents(*args, **kwargs)
            else:
                comp = contents

            if isinstance(comp, tuple) and len(comp) == 2:
                first, second = comp
                # Check if first is (toc, doc_content) from get_toc
                if isinstance(first, tuple) and len(first) == 2:
                    toc, doc_content = first
                    comp = second
                else:
                    # Legacy format: (toc, comp)
                    toc, comp = first, second

            has_headings = right_sidebar and len(toc) >= 2
            show_toc = has_headings and not pseudo_right_bar
            return docs_layout_shell(
                docs_navbar(
                    sb(url=path, mobile=True),
                    active_tab=navbar_tab(path),
                ),
                # The article comes first so that server HTML opens with it; the grid
                # places the columns and reading-order keeps their keyboard order.
                rx.el.div(
                    rx.el.div(
                        rx.el.div(
                            breadcrumb(
                                path=path if show_breadcrumb else "",
                                nav_sidebar=nav_sidebar,
                                doc_content=doc_content,
                                names=[
                                    name
                                    for name in (title, sidebar_label(path))
                                    if name is not None
                                ],
                            ),
                            class_name="docs-breadcrumb"
                            + ("" if show_breadcrumb else " lg:hidden"),
                        ),
                        rx.el.main(
                            rx.el.article(
                                comp,
                                # A demo's own wrapper (data-docs-demo) takes
                                # no part in layout.
                                class_name="docs-article [&>div]:!p-0"
                                " [&>[data-docs-demo]>div]:!p-0"
                                + (
                                    " [&_.rt-TableRoot]:!border-0 [&_.rt-TableRoot]:!rounded-none"
                                    " [&_.rt-TableCell]:!shadow-none [&_.rt-TableCell]:!border-b [&_.rt-TableCell]:!border-border"
                                    " [&_.rt-TableCell]:!text-sm [&_.rt-TableCell]:!leading-6 [&_.rt-TableCell]:!text-foreground"
                                    " [&_.rt-TableCell_p]:!text-sm [&_.rt-TableCell_p]:!leading-6 [&_.rt-TableCell_p]:!my-0"
                                    if path.startswith("/api-reference/")
                                    else ""
                                ),
                            ),
                        ),
                        rx.el.nav(
                            *links,
                            aria_label="Adjacent documentation pages",
                            class_name="docs-page-navigation",
                        )
                        if links
                        else rx.fragment(),
                        docpage_feedback(path=path.rstrip("/"), edit_href=edit_href),
                        class_name=ui.cn(
                            "docs-reading-column min-w-0",
                            "docs-onboarding"
                            if framework_onboarding
                            or path
                            in {
                                "/platform/",
                                "/platform/connect-data/",
                                "/platform/first-thread/",
                                "/platform/onboard-team/",
                            }
                            else "",
                        ),
                    ),
                    rx.el.nav(
                        sidebar,
                        aria_label="Documentation",
                        class_name="docs-sidebar sticky left-0 hidden lg:block",
                    ),
                    docs_page_bar(toc, path) if has_headings else rx.fragment(),
                    docs_toc(toc, path) if show_toc else rx.fragment(),
                    docs_site_footer(),
                    class_name=ui.cn(
                        "docs-reading-layout",
                        "docs-with-toc" if show_toc else "",
                        "docs-with-page-bar" if has_headings else "",
                    ),
                    custom_attrs={"ref": _TRACK_HEADINGS},
                ),
            )

        from reflex_docs.pages.docs.metadata import docs_metadata

        seo_title, seo_description = docs_metadata(
            path, title, description, component_name
        )
        if page_title:
            seo_title = page_title

        return Route(
            path=path,
            title=seo_title,
            description=seo_description,
            image=image,
            component=wrapper,
        )

    return docpage
