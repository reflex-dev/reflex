import fnmatch
import os
import re
from collections import defaultdict, namedtuple
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

import reflex as rx
from reflex_components_core.core.cond import Cond
from reflex_components_ui.components.color_mode import (
    ColorModeIconButton,
    ColorModeSwitch,
)
from reflex_docgen.markdown import FrontMatter, parse_document

# External Components
from reflex_pyplot import pyplot as pyplot
from reflex_site_shared.route import Route

from reflex_docs.changelogs import (
    changelog_page_title,
    discover_changelogs,
    normalize_changelog,
)
from reflex_docs.components.docpage.guides.renderer import GuideTransformer
from reflex_docs.docgen_pipeline import (
    get_docgen_toc,
    render_docgen_document,
    render_markdown_with_toc,
)
from reflex_docs.pages.docs.component import (
    LIBRARY_VARIANTS,
    UI_VARIANT,
    LibraryComponents,
    library_variant_path,
    library_variant_route,
    multi_docs,
)
from reflex_docs.pages.docs.metadata import truncate_meta_description
from reflex_docs.pages.library_previews import components_previews_pages
from reflex_docs.templates.docpage import docpage
from reflex_docs.utils.acronyms import uppercase_acronyms
from reflex_docs.whitelist import _check_whitelisted_path

from .apiref import pages as apiref_pages
from .cloud_cliref import pages as cloud_cliref_pages
from .library import library
from .recipes_overview import overview

SPECIAL_COMPONENT_DOCS = {
    "rx.cond": Cond,
    # Static methods of the color mode Var, which name no class of their own.
    "rx.ui.color_mode.button": ColorModeIconButton,
    "rx.ui.color_mode.switch": ColorModeSwitch,
}


def to_title_case(text: str) -> str:
    return " ".join(word.capitalize() for word in text.split("_"))


def build_nested_namespace(
    parent_namespace: SimpleNamespace, path: list, title: str, comp
):
    namespace = rx.utils.format.to_snake_case(path[0])

    if (
        isinstance(parent_namespace, SimpleNamespace)
        and getattr(parent_namespace, namespace, None) is None
    ):
        setattr(parent_namespace, namespace, SimpleNamespace())

    nested_namespace = getattr(parent_namespace, namespace)

    if len(path) == 1:
        setattr(nested_namespace, title, comp)
    else:
        setattr(
            parent_namespace,
            namespace,
            build_nested_namespace(
                nested_namespace,
                path[1:],
                title,
                comp,
            ),
        )
    return parent_namespace


# Share the accepted frontmatter boundary across all page metadata.
_FRONTMATTER_BLOCK_RE = re.compile(r"\A\ufeff?\s*---\r?\n(.*?)\r?\n---\r?\n", re.DOTALL)


@lru_cache(maxsize=None)
def _frontmatter_for(filepath: str) -> FrontMatter | None:
    """Parse a doc's frontmatter once per file (cached for the process lifetime).

    Only the frontmatter block is fed to the parser so this stays cheap even
    when called for every doc at startup; the body is parsed separately by the
    rendering pipeline. Read failures yield None (like docs without
    frontmatter) so a missing/unreadable file can't abort route registration.
    """
    try:
        source = Path(filepath).read_text(encoding="utf-8")
    except OSError:
        return None
    block = _FRONTMATTER_BLOCK_RE.match(source)
    if block is None:
        return None
    return parse_document(block.group(0)).frontmatter


def get_components_from_frontmatter(filepath: str) -> list:
    """Extract component tuples from a doc's frontmatter."""
    fm = _frontmatter_for(filepath)
    if fm is None:
        return []
    components = []
    for comp_str in fm.components:
        if component := SPECIAL_COMPONENT_DOCS.get(comp_str):
            components.append((component, comp_str))
            continue
        component = eval(comp_str)
        if isinstance(component, type):
            components.append((component, comp_str))
        elif hasattr(component, "__self__"):
            components.append((component.__self__, comp_str))
        elif isinstance(component, SimpleNamespace) and hasattr(component, "__call__"):  # noqa: B004
            components.append((component.__call__.__self__, comp_str))
        else:
            raise ValueError(f"Invalid component: {component}")
    return components


def get_previews_from_frontmatter(filepath: str) -> dict[str, str]:
    """Extract component preview sources from a doc's frontmatter."""
    fm = _frontmatter_for(filepath)
    if fm is None:
        return {}
    return {p.name: p.source for p in fm.component_previews}


def get_image_from_frontmatter(filepath: str) -> str | None:
    """Resolve a per-page social preview image from frontmatter, if any."""
    fm = _frontmatter_for(filepath)
    return fm.image if fm is not None else None


def _markdown_files(root: Path) -> list[Path]:
    """Discover documentation sources in registration order.

    Args:
        root: The docs directory containing the app and the Markdown sources.

    Returns:
        Markdown files outside the app and distribution trees.
    """
    sources = []
    for directory, subdirs, files in os.walk(root):
        base = Path(directory)
        if base == root:
            # Prune before scanning so session writes in app/.states never
            # become dependencies shared by every page.
            subdirs[:] = [name for name in subdirs if name not in {"app", "package"}]
        sources.extend(base / name for name in fnmatch.filter(files, "*.md"))
    return sorted(sources)


_docs_dir = Path(__file__).resolve().parents[4]
all_docs = {
    f"docs/{path.relative_to(_docs_dir).as_posix()}": str(path)
    for path in _markdown_files(_docs_dir)
}

# Add integration docs from the installed package
doc_path_mapping: dict[str, str] = {}
from integrations_docs import DOCS_DIR

if DOCS_DIR.exists():
    for integration_doc in DOCS_DIR.glob("*.md"):
        if integration_doc.name == "overview.md":
            continue
        virtual_path = f"docs/ai_builder/integrations/{integration_doc.name}"
        vp = virtual_path.replace("\\", "/")
        actual_path = str(integration_doc).replace("\\", "/")
        if vp not in all_docs:
            doc_path_mapping[vp] = actual_path
            all_docs[vp] = actual_path

graphing_components = defaultdict(list)
component_list = defaultdict(list)
recipes_list = defaultdict(list)
docs_ns = SimpleNamespace()

# Maps a library doc's filename-based key (the first element of its component
# list, e.g. "areachart") to a human-friendly display title from frontmatter
# (e.g. "Area Chart"). The sidebar uses this for labels while still deriving the
# URL from the filename key, so titles read correctly without breaking links.
library_display_titles: dict[str, str] = {}

# The rx.ui page of each library doc that has one, by the doc's filename-based
# key: its route, the doc's display title and the components it documents,
# resolved when the page is evaluated.
ui_library_pages: dict[str, tuple[str, str, LibraryComponents]] = {}

# A component of rx.ui alone has no rx page to sit beside: its rx.ui page is
# the library page of its name.
for _virtual in [
    doc
    for doc in all_docs
    if doc.startswith("docs/library/") and doc.endswith(f"{UI_VARIANT}.md")
]:
    _main = _virtual.removesuffix(f"{UI_VARIANT}.md") + ".md"
    if _main not in all_docs:
        all_docs[_main] = all_docs.pop(_virtual)

doc_markdown_sources: dict[str, str] = {}

# Route -> markdown file rendered there, for every compiled docgen page. The
# docs demo tests collect the `python test` blocks of these files.
doc_page_sources: dict[str, str] = {}


# The heading spells the term with a hyphen, which the filename cannot.
FAN_OUT_DOC = "docs/workflows/fan_out.md"

manual_titles = {
    # Keep public links stable when the Platform guide has outgrown its slug.
    "docs/ai_builder/apis.md": "APIs",
    "docs/ai_builder/figma.md": "Figma References",
    "docs/ai_builder/urls.md": "URLs",
    "docs/ai_builder/overview/what_is_reflex_build.md": "How Threads Work",
    "docs/ai_builder/overview/best_practices.md": "Prompting Best Practices",
    "docs/ai_builder/overview/tutorial.md": "Build Your First App",
    "docs/ai_builder/features/apps_and_threads.md": "Working with Threads",
    "docs/ai_builder/features/connect_to_git_providers.md": "Project Repositories",
    "docs/ai_builder/features/connect_to_github.md": "Connect to GitHub",
    "docs/ai_builder/features/editor_modes.md": "Code and Review",
    "docs/ai_builder/features/file_tree.md": "Code Workspace",
    "docs/ai_builder/features/generation_controls.md": "Generation Controls & Collaboration",
    "docs/ai_builder/features/image_as_prompt.md": "Images and Attachments",
    "docs/ai_builder/features/integration_shortcut.md": "Connect a Source",
    "docs/ai_builder/features/workflows.md": "Automations and Triggers",
    "docs/ai_builder/app_lifecycle/general.md": "General App Settings",
    "docs/ai_builder/app_lifecycle/deploy_app.md": "Publish an App",
    "docs/ai_builder/integrations/agents_md.md": "AGENTS.md and CLAUDE.md",
    "docs/ai_builder/integrations/overview.md": "Browse Integrations",
    "docs/ai_builder/organization/deployment_approvals.md": "Project Approvals",
    "docs/ai_builder/organization/provisioning.md": "Directory Sync (SCIM)",
    "docs/ai_builder/organization/sso.md": "Single Sign-On (SSO)",
    "docs/hosting/deploy-quick-start.md": "Deploy from the CLI",
    "docs/hosting/deploy-with-github-actions.md": "Deploy with GitHub Actions",
    "docs/hosting/tokens.md": "API Tokens",
    "docs/database/overview.md": "Database Overview",
    "docs/workflows/overview.md": "Workflows Overview",
    "docs/workflows/tutorial.md": "Tutorial: Build an Onboarding Workflow",
    "docs/workflows/runs.md": "Starting and Controlling Runs",
    "docs/workflows/events.md": "Waiting for Events",
    FAN_OUT_DOC: "Fan-Out",
    "docs/workflows/concurrency.md": "Concurrency, Rate Limits, and Lanes",
    "docs/workflows/workers.md": "Running Workers",
    "docs/workflows/how_it_works.md": "How Workflows Work",
    "docs/workflows/reference.md": "API Reference",
    "docs/api-routes/overview.md": "API Routes Overview",
    "docs/client_storage/overview.md": "Client Storage Overview",
    "docs/state_structure/overview.md": "State Structure Overview",
    "docs/state/overview.md": "State Overview",
    "docs/styling/overview.md": "Styling Overview",
    "docs/ui/overview.md": "UI Overview",
    "docs/wrapping-react/overview.md": "Wrapping React Overview",
    "docs/library/html/html.md": "HTML Elements",
    "docs/recipes-overview.md": "Recipes Overview",
    "docs/events/special_events.md": "Special Events",
    "docs/library/graphing/general/tooltip.md": "Graphing Tooltip",
    "docs/recipes/content/grid.md": "Grid Recipe",
    "docs/hosting/deploy-to-gcp.md": "Deploy to GCP",
    "docs/enterprise/ag_grid/index.md": "AG Grid in Python: Interactive Data Grid",
    "docs/enterprise/ag_grid/column-defs.md": "AG Grid Column Definitions in Python",
    "docs/enterprise/ag_grid/pivot-mode.md": "AG Grid Pivot Mode in Python",
    "docs/enterprise/ag_grid/cell-selection.md": "AG Grid Cell Selection in Python",
    "docs/enterprise/ag_grid/theme.md": "AG Grid Themes in Python",
    "docs/enterprise/ag_grid/model-wrapper.md": "AG Grid with a Pandas DataFrame in Python",
    "docs/enterprise/ag_grid/value-transformers.md": "AG Grid Value Transformers in Python",
    "docs/enterprise/ag_grid/aligned-grids.md": "AG Grid Aligned Grids in Python",
    "docs/enterprise/ag_grid/tree-data.md": "AG Grid Tree Data in Python",
    "docs/enterprise/ag_grid/master-detail.md": "AG Grid Master Detail in Python",
}


# Short navigation labels for docs whose filename-derived label would misspell
# the term, e.g. "Fan Out" for fan_out.md. Unlike ``manual_titles`` these feed
# the sidebar and the previous/next links, not the page title.
nav_titles = {
    FAN_OUT_DOC: "Fan-Out",
    "docs/rx_ui/theming.md": "Theming and Tokens",
    "docs/rx_ui/wrapping_ui_sdk.md": "Wrapping UI SDK",
    "docs/rx_ui/agent_docs.md": "Built for Agents",
    # The Platform sidebar's Deploy group lists these side by side.
    "docs/ai_builder/app_lifecycle/deploy_app.md": "Publish an App",
    "docs/hosting/deploy-quick-start.md": "Deploy from the CLI",
    "docs/hosting/cloud-providers.md": "Deploy to a Cloud Provider",
}


ResolvedDoc = namedtuple("ResolvedDoc", ["route", "display_title", "category"])


def doc_title_from_path(doc: str) -> str:
    """Extract a snake_case title from a doc path."""
    return rx.utils.format.to_snake_case(os.path.basename(doc).replace(".md", ""))


def doc_route_from_path(doc: str) -> str:
    """Compute the URL route from a doc path.

    Virtual paths are rooted at ``docs/`` (the content directory). The site is
    already served under ``frontend_path`` (e.g. ``/docs``), so the public path
    must not repeat that segment (``/docs/docs/...``).
    """
    doc = doc.replace("\\", "/")
    doc = doc.removeprefix("docs/")
    if doc.startswith("ai_builder/"):
        doc = "ai/" + doc.removeprefix("ai_builder/")
    route = rx.utils.format.to_kebab_case(f"/{doc.replace('.md', '/')}")
    if route.endswith("/index/"):
        route = route[:-7] + "/"
    return route


def standalone_ui_base(doc: str) -> str | None:
    """Find the page an rx.ui page of a component Radix has none of stands in for.

    Args:
        doc: The doc's virtual path, such as ``docs/library/forms/combobox-ui.md``.

    Returns:
        The path of the main page it takes the place of, such as
        ``docs/library/forms/combobox.md``, when the doc is an rx.ui page whose
        component has no rx page; otherwise None.
    """
    if not doc.startswith("docs/library/") or not doc.endswith(f"{UI_VARIANT}.md"):
        return None
    base = doc.removesuffix(f"{UI_VARIANT}.md") + ".md"
    return None if base in all_docs else base


def library_variant_suffix(doc: str) -> str | None:
    """Tell whether a doc is a variant page of a library doc, and which.

    Args:
        doc: The doc's virtual path, such as ``docs/library/forms/button-ui.md``.

    Returns:
        The variant's file suffix, such as ``"-ui"``, or None for any other doc,
        such as the changelog of ``reflex-components-ui``.
    """
    if not doc.startswith("docs/library/") or standalone_ui_base(doc) is not None:
        return None
    return next(
        (suffix for suffix, *_ in LIBRARY_VARIANTS if doc.endswith(f"{suffix}.md")),
        None,
    )


def resolve_doc_route(doc: str, title: str) -> ResolvedDoc | None:
    """Compute route, display title, and category for a doc path.

    Returns None if the doc should be skipped (suffix or whitelist).
    """
    if doc.endswith("-style.md") or library_variant_suffix(doc) is not None:
        return None
    doc = doc.replace("\\", "/")
    route = doc_route_from_path(standalone_ui_base(doc) or doc)
    if not _check_whitelisted_path(route):
        return None
    display_title = manual_titles.get(doc) or uppercase_acronyms(to_title_case(title))
    category = os.path.basename(os.path.dirname(doc)).title()
    return ResolvedDoc(route=route, display_title=display_title, category=category)


def extract_doc_description(
    markdown_text: str | None,
    metadata: dict | None = None,
    max_len: int = 155,
) -> str | None:
    """Derive a meta description for a documentation page.

    Prefers an explicit frontmatter ``meta_description``/``description``;
    otherwise extracts the first prose paragraph of the markdown body. Returns
    None if nothing usable is found (callers fall back to a title-based default).

    Args:
        markdown_text: The raw markdown body of the doc.
        metadata: Parsed frontmatter, if any.
        max_len: Soft maximum length for the description.

    Returns:
        A cleaned, truncated description, or None.
    """
    min_len = 40
    if metadata:
        for key in ("meta_description", "description"):
            value = metadata.get(key)
            # Normalize before the length gate so a whitespace-padded value
            # can't pass min_len yet collapse below it after truncation.
            if isinstance(value, str) and len(" ".join(value.split())) >= min_len:
                return truncate_meta_description(value, max_len=max_len)
    if not markdown_text:
        return None
    try:
        text = markdown_text
        # Handle a leading YAML frontmatter block (--- ... ---): use an explicit
        # description only when it's already long enough; otherwise strip the
        # block and fall through to the body prose, which is usually richer than
        # a short frontmatter field.
        frontmatter = _FRONTMATTER_BLOCK_RE.match(text)
        if frontmatter:
            for fm_line in frontmatter.group(1).splitlines():
                key_value = re.match(
                    r"\s*(?:meta_description|description)\s*:\s*(\S.*)", fm_line
                )
                if key_value:
                    value = key_value.group(1).strip().strip("\"'")
                    if len(value) >= min_len:
                        return truncate_meta_description(value, max_len=max_len)
                    # Too short: keep scanning in case a later key
                    # (e.g. `description:` after a short `meta_description:`)
                    # holds a long-enough value before falling to body prose.
            text = text[frontmatter.end() :]
        # Drop fenced code blocks (```...```), including ```python exec blocks.
        text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
        para_lines: list[str] = []
        skip_prefixes = (
            "#",
            ">",
            "---",
            "import ",
            "from ",
            "|",
            "<",
            "- ",
            "* ",
            "rx.",
            "```",
            *(f"{n}." for n in range(1, 10)),
        )
        # Accumulate prose across paragraph breaks until the description is
        # a useful summary (~40 chars) so a short opening sentence doesn't become a
        # generic meta description. Stop at the first structural line
        # (heading/list/code) once some prose has been collected.
        for raw in text.splitlines():
            line = raw.strip()
            if not line:
                if len(" ".join(para_lines)) >= min_len:
                    break
                continue
            if line.startswith(skip_prefixes):
                # At a structural line (heading/list/code): stop if we already
                # have enough prose (so a later section isn't stitched in),
                # otherwise keep gathering so short openers aren't too short.
                if len(" ".join(para_lines)) >= min_len:
                    break
                continue
            para_lines.append(line)
        if not para_lines:
            return None
        para = " ".join(para_lines)
        para = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", para)  # images
        para = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", para)  # links -> text
        para = re.sub(r"[*`]+|(?<!\w)_+|_+(?!\w)", "", para)  # emphasis / inline code
        # Leading reading-time marker ("3 min read", "~3 min ·"). Require a
        # "read" keyword or a "·" separator so real prose that merely opens with
        # "<n> minutes …" isn't mistaken for a badge and stripped of its subject.
        para = re.sub(r"^~?\s*\d+\s*min(?:ute)?s?\s*(?:read\s*·?|·)\s*", "", para)
        para = re.sub(r"\s+", " ", para).strip()
        # A result shorter than the target length means the page lacks
        # substantial body prose; return None so the caller's title-based
        # fallback (~115 chars) is used instead of a too-short description.
        if len(para) < min_len:
            return None
        return truncate_meta_description(para, max_len=max_len) or None
    except Exception:
        return None


def make_docpage(
    route: str,
    title: str,
    doc_virtual: str,
    render_fn,
    actual_path: str,
    description: str | None = None,
    image: str | None = None,
):
    """Wrap a render function as a docpage, setting module metadata."""
    doc_path = Path(doc_virtual)
    render_fn.__module__ = ".".join(doc_path.parts[:-1])
    render_fn.__name__ = doc_path.stem
    render_fn.__qualname__ = doc_path.stem
    return docpage(
        set_path=route,
        t=title,
        description=description,
        image=image,
        source_path=actual_path,
    )(render_fn)


CHANGELOG_VIRTUAL_PREFIX = "docs/changelog/"


def handle_changelog_doc(doc: str, actual_path: str, resolved: ResolvedDoc):
    """Handle the package changelogs pulled in from outside the docs tree.

    Changelog markdown ships without a meaningful top-level heading, so the
    canonical page title is normalized in and the table of contents is limited
    to version headings.
    """

    def comp(_actual=actual_path, _title=resolved.display_title):
        source = normalize_changelog(Path(_actual).read_text(encoding="utf-8"), _title)
        toc, body = render_markdown_with_toc(source)
        toc = [(level, text) for level, text in toc if level <= 2]
        return ((toc, source), body)

    return make_docpage(resolved.route, resolved.display_title, doc, comp, actual_path)


def _library_components(path: str) -> LibraryComponents:
    """Capture only the public names needed when registering a library page.

    Args:
        path: Markdown source of a high- or low-level reference.

    Returns:
        Reference metadata and its deferred component resolver.
    """
    frontmatter = _frontmatter_for(path)
    names = frontmatter.components if frontmatter is not None else ()
    return LibraryComponents(path, names, get_components_from_frontmatter)


def handle_library_doc(
    doc: str,
    actual_path: str,
    title: str,
    resolved: ResolvedDoc,
):
    """Handle docs/library/** docs — component API reference via multi_docs."""
    components = _library_components(actual_path)
    previews = get_previews_from_frontmatter(actual_path)
    image = get_image_from_frontmatter(actual_path)
    variants: dict[str, LibraryComponents] = {}
    variant_descriptions: dict[str, str | None] = {}
    doc_page_sources[resolved.route] = actual_path
    for suffix, segment, *_ in LIBRARY_VARIANTS:
        variant_path = library_variant_path(actual_path, suffix)
        if not os.path.exists(variant_path):
            continue
        variants[suffix] = _library_components(variant_path)
        doc_page_sources[library_variant_route(resolved.route, segment)] = (
            variant_path
        )
        if suffix == UI_VARIANT:
            # An rx.ui page has prose of its own; a Low Level page shares the
            # main page's description. The description reads its frontmatter
            # itself, so the page is not parsed twice.
            variant_descriptions[suffix] = extract_doc_description(
                Path(variant_path).read_text(encoding="utf-8")
            )
    # Gallery cards and sidebar links only need the filename-based key.
    gallery = (
        graphing_components
        if doc.startswith("docs/library/graphing")
        else component_list
    )
    gallery[resolved.category].append([title])
    # Library docs render via multi_docs (not make_docpage), so without this
    # they'd inherit the generic site-wide meta description and a title-cased
    # filename (e.g. "Barchart"). Derive a page-specific meta description from
    # the doc's frontmatter/body prose, and prefer an explicit frontmatter
    # `title:` for a human-friendly, keyword-rich page title.
    try:
        source: str | None = Path(actual_path).read_text(encoding="utf-8")
        document = parse_document(source)
    except Exception:
        source, document = None, None
    frontmatter = document.frontmatter if document is not None else None
    metadata = dict(frontmatter.metadata) if frontmatter is not None else None
    description = extract_doc_description(source, metadata) if source else None
    display_title = (
        frontmatter.title
        if frontmatter is not None and frontmatter.title
        else resolved.display_title
    )
    if frontmatter is not None and frontmatter.title:
        # The filename-based key the sidebar links from; record the
        # frontmatter title so the sidebar can show it as the label instead.
        library_display_titles[title] = display_title
    if standalone_ui_base(doc) is not None or actual_path.endswith(f"{UI_VARIANT}.md"):
        # The page is the rx.ui page of its component, or of a component of
        # rx.ui alone: there is no other.
        ui_library_pages[title] = (resolved.route, display_title, components)
    elif UI_VARIANT in variants:
        ui_library_pages[title] = (
            library_variant_route(resolved.route, "ui"),
            display_title,
            variants[UI_VARIANT],
        )
    return multi_docs(
        path=resolved.route,
        virtual_path=doc,
        components=components,
        previews=previews,
        title=display_title,
        variants=variants,
        variant_descriptions=variant_descriptions,
        description=description,
        image=image,
        source=source,
    )


def get_component_docgen(virtual_doc: str, actual_path: str, title: str):
    """Build a page component for a doc via reflex_docgen."""
    base = standalone_ui_base(virtual_doc)
    if base is not None:
        # Named after its component, as the main page it stands in for is.
        title = doc_title_from_path(base)
    resolved = resolve_doc_route(virtual_doc, title)
    if resolved is None:
        return None

    if virtual_doc.startswith("docs/library"):
        return handle_library_doc(virtual_doc, actual_path, title, resolved)

    if virtual_doc in changelog_virtual_docs:
        return handle_changelog_doc(virtual_doc, actual_path, resolved)

    # Read the markdown once and reuse it for both the rendered body and the
    # meta description, instead of reading the same file twice during compile.
    try:
        doc_text: str | None = Path(actual_path).read_text(encoding="utf-8")
    except Exception:
        doc_text = None

    def comp(_actual=actual_path, _virtual=virtual_doc, _content=doc_text):
        toc = get_docgen_toc(_actual)
        doc_content = (
            _content
            if _content is not None
            else Path(_actual).read_text(encoding="utf-8")
        )
        body, faq_script = render_docgen_document(
            virtual_filepath=_virtual,
            actual_filepath=_actual,
            transformer_cls=GuideTransformer,
        )
        if faq_script is not None:
            body = rx.fragment(body, faq_script)
        return ((toc, doc_content), body)

    description = extract_doc_description(doc_text)
    image = get_image_from_frontmatter(actual_path)
    frontmatter = _frontmatter_for(actual_path)
    doc_page_sources[resolved.route] = actual_path
    return make_docpage(
        resolved.route,
        frontmatter.title
        if frontmatter and frontmatter.title
        else resolved.display_title,
        virtual_doc,
        comp,
        actual_path,
        description=description,
        image=image,
    )


# Package changelogs live outside the docs tree — the towncrier-managed ones
# at the repo root (CHANGELOG.md and packages/*/CHANGELOG.md) and the
# reflex-enterprise one inside the installed distribution. Reach up and pull
# them in as regular docs under docs/changelog/, with the main reflex
# changelog served at the section index. Other docs under docs/changelog/,
# like the upgrade guides, are ordinary pages.
changelog_packages: dict[str, str] = {}  # package name → route
changelog_virtual_docs: set[str] = set()
for _package, _changelog_path in discover_changelogs(_docs_dir.parent).items():
    _virtual = (
        f"{CHANGELOG_VIRTUAL_PREFIX}index.md"
        if _package == "reflex"
        else f"{CHANGELOG_VIRTUAL_PREFIX}{_package}.md"
    )
    changelog_virtual_docs.add(_virtual)
    all_docs[_virtual] = str(_changelog_path)
    manual_titles[_virtual] = changelog_page_title(_package)
    changelog_packages[_package] = doc_route_from_path(_virtual)

# Build doc_markdown_sources mapping
for _virtual, _actual in all_docs.items():
    if _virtual.endswith("-style.md"):
        continue
    if (_variant := library_variant_suffix(_virtual)) is not None:
        # Register variant docs at /<path>-ll.md and /<path>-ui.md so the copy
        # button can fetch them from the served URL.
        _hl_route = doc_route_from_path(_virtual.removesuffix(f"{_variant}.md") + ".md")
        if not _check_whitelisted_path(_hl_route):
            continue
        doc_markdown_sources[_hl_route.rstrip("/") + _variant] = _actual
        continue
    _route = doc_route_from_path(standalone_ui_base(_virtual) or _virtual)
    if not _check_whitelisted_path(_route):
        continue
    doc_markdown_sources[_route] = _actual

doc_routes = [
    library,
    overview,
    *components_previews_pages,
    *apiref_pages,
    *cloud_cliref_pages,
]

for api_route in apiref_pages:
    title = rx.utils.format.to_snake_case(api_route.title)
    build_nested_namespace(docs_ns, ["api_reference"], title, api_route)

for ref in cloud_cliref_pages:
    title = rx.utils.format.to_snake_case(ref.title)
    build_nested_namespace(docs_ns, ["cloud"], title, ref)


def register_doc(virtual_doc: str, comp):
    """Register a doc into the namespace, doc_routes, and recipes_list."""
    virtual_doc = standalone_ui_base(virtual_doc) or virtual_doc
    path = virtual_doc.split("/")[1:-1]
    title = doc_title_from_path(virtual_doc)
    title2 = nav_titles.get(virtual_doc, to_title_case(title))
    route = doc_route_from_path(virtual_doc)

    build_nested_namespace(
        docs_ns, path, title, Route(path=route, title=title2, component=lambda: "")
    )

    if comp is not None:
        if isinstance(comp, tuple):
            doc_routes.extend(comp)
        else:
            doc_routes.append(comp)

    if "recipes" in virtual_doc:
        recipes_list[virtual_doc.split("/")[2]].append(virtual_doc)


# Alias needed by sidebar — the library page route object.
library_: Route = library  # type: ignore[assignment]


# Process all docs via reflex_docgen pipeline.
for _virtual, _actual in sorted(all_docs.items()):
    register_doc(
        _virtual,
        get_component_docgen(_virtual, _actual, doc_title_from_path(_virtual)),
    )

for name, ns in docs_ns.__dict__.items():
    globals()[name] = ns
