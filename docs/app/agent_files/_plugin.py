import inspect
import re
import textwrap
from collections import OrderedDict
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import dataclass
from functools import cache
from html import unescape
from itertools import chain
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urljoin

from griffe import Docstring, Parser
from reflex.constants import Dirs
from reflex_base.config import get_config
from reflex_base.plugins import CommonContext, Plugin
from reflex_components_core.el.elements.base import BaseHTML
from reflex_docgen import FieldDocumentation, MethodDocumentation
from reflex_site_shared.integrations import RAW_DOC_IMAGES_PREFIX
from reflex_site_shared.utils.url import public_url
from typing_extensions import Unpack

from agent_files._markdown import (
    absolute_links,
    readable_markdown,
    without_live_previews,
)
from reflex_docs.changelogs import (
    changelog_page_title,
    normalize_changelog,
    older_releases_name,
    split_changelog,
)
from reflex_docs.component_reference import (
    PLAIN_ELEMENTS_NOTE,
    SHARED_PROPS_NOTE,
    Entry,
    component_reference,
    is_plain_html_element,
    portable_default,
    prop_entry,
    shared_html_props,
)
from reflex_docs.component_reference import display_name as component_display_name
from reflex_docs.playground import playground_code
from reflex_docs.utils.acronyms import uppercase_acronyms

MCP_DOC_PATHS = {
    "ai/integrations/mcp-installation.md",
    "ai/integrations/mcp-overview.md",
}
AGENT_TOOLKIT_DOC_PATHS = {
    "ai/integrations/agent-toolkit.md",
}
LEGACY_MARKDOWN_ALIASES = {
    Path("ai/integrations/ai-onboarding.md"): Path("ai/integrations/agent-toolkit.md"),
    # Build with AI and Cloud merged into the Platform section.
    Path("overview.md"): Path("platform.md"),
    Path("hosting/overview.md"): Path("platform.md"),
    Path("ai/features/security-scanner.md"): Path("hosting/security-scan.md"),
    Path("hosting/project-members.md"): Path("ai/organization/project-access.md"),
}
MCP_DOC_ORDER = {
    "ai/integrations/mcp-overview.md": 0,
    "ai/integrations/mcp-installation.md": 1,
}
SKILLS_DOC_PATHS = {
    "ai/integrations/skills.md",
}

LLMS_TXT_INTRO = """\
# Reflex Documentation

> Ask questions and build apps and automations with Reflex Platform. Build full-stack web apps in Python with Reflex Framework. Use this index to find agent-readable Markdown docs, or see [llms-full.txt]({llms_full_txt_url}) for the complete docs in one file.

## Tools for Coding Agents

- [Agent Toolkit]({agent_toolkit_url}): Set up a coding assistant for Reflex development.
- [Agent Skills]({skills_url}): Install `SKILL.md` guidance for building, running, and debugging Reflex apps.
- [MCP Server]({mcp_url}): Let an assistant search the Reflex docs through tool calls.

## Large App Architecture

For multi-page apps or apps with substantial state, read these guides before choosing module and State boundaries:

1. [Scaling State]({scaling_state_url})
2. [Project Structure (Advanced)]({code_structure_url})
3. [State Structure]({state_structure_url})

## Docs
"""

LLMS_FULL_INTRO = """\
# Reflex Documentation
Source: {docs_home_url}

This file stitches together the full Reflex documentation as Markdown for AI agents and LLM indexing.

If this file is truncated, find individual Markdown pages in [llms.txt]({llms_txt_url}).

For multi-page apps or apps with substantial state, start with [Scaling State]({scaling_state_url}), then review [Project Structure (Advanced)]({code_structure_url}) and [State Structure]({state_structure_url}) before choosing module and State boundaries.
"""

MARKDOWN_DIRECTIVE_PREFIX = "> For AI agents:"
MARKDOWN_DIRECTIVE = (
    MARKDOWN_DIRECTIVE_PREFIX + " the complete documentation index is at "
    "[llms.txt]({llms_txt_url}). For a Markdown version, remove the trailing slash "
    "from the page URL and append `.md`. The docs home is available at "
    "[index.md]({docs_home_markdown_url})."
    " For large or multi-page apps, start with [Scaling State]({scaling_state_url})."
)
PUBLIC_LLMS_TXT_URL = "https://reflex.dev/docs/llms.txt"
PUBLIC_SCALING_STATE_URL = "https://reflex.dev/docs/state-structure/scaling-state.md"
PUBLIC_EVENT_TRIGGERS_URL = "https://reflex.dev/docs/api-reference/event-triggers.md"

# Agents commonly truncate a fetched document past this many characters.
MAX_AGENT_FILE_CHARS = 50_000
# Leaves some of that for a client that counts bytes or adds its own headers.
MAX_LLMS_TXT_CHARS = 49_000
# Room for the directive and title that are added to a page.
SPLIT_PAGE_OVERHEAD = 2_000
# Pages whose title says what they cover; the index lists them without a summary.
SELF_DESCRIBING_PATHS = (
    "ai/integrations/",
    "api-reference/",
    "changelog",
    "enterprise/ag-grid/",
    "enterprise/mantine/",
    "enterprise/react-flow/",
    "hosting/cli/",
    "library/",
    "recipes/",
)

SCALING_STATE_DOC_PATH = Path("state-structure/scaling-state.md")
CODE_STRUCTURE_DOC_PATH = Path("advanced-onboarding/code-structure.md")
STATE_STRUCTURE_DOC_PATH = Path("state-structure/overview.md")
AGENT_TOOLKIT_DOC_PATH = Path("ai/integrations/agent-toolkit.md")
SKILLS_DOC_PATH = Path("ai/integrations/skills.md")
MCP_DOC_PATH = Path("ai/integrations/mcp-overview.md")
ENVIRONMENT_VARIABLES_DOC_PATH = Path("api-reference/environment-variables.md")


@dataclass(frozen=True)
class MarkdownFileEntry:
    """A generated markdown file and its llms.txt metadata."""

    url_path: Path
    source_path: Path
    title: str
    section: str


@dataclass(frozen=True)
class MarkdownIndexEntry:
    """An llms.txt entry for generated markdown content."""

    url_path: Path
    title: str
    section: str
    description: str = ""


def _format_title(value: str) -> str:
    """Format a route or file segment as a title."""
    words = re.split(r"[-_\s]+", value)
    return uppercase_acronyms(" ".join(word.capitalize() for word in words))


def _extract_markdown_title(source: str) -> str | None:
    """Extract the first top-level heading from markdown source."""
    lines = source.strip().splitlines()
    in_frontmatter = bool(lines) and lines[0].strip() == "---"
    in_code_block = False

    for index, line in enumerate(lines):
        stripped = line.strip()
        if in_frontmatter:
            if stripped == "---" and index > 0:
                in_frontmatter = False
            continue
        if stripped.startswith("```"):
            in_code_block = not in_code_block
            continue
        if in_code_block:
            continue
        if stripped.startswith("# "):
            return stripped.removeprefix("# ").strip()
    return None


def _absolute_url(path: str) -> str:
    """Return a full URL for a docs path, even in a build without a deploy URL.

    Args:
        path: The path below the docs mount, starting with ``/``.

    Returns:
        The absolute URL.
    """
    return urljoin(PUBLIC_LLMS_TXT_URL, public_url(path))


def _llms_url_for_path(url_path: Path) -> str:
    """Return the public URL for a generated markdown asset."""
    return _absolute_url(f"/{url_path.as_posix()}")


def _docs_home_url() -> str:
    """Return the public URL for the docs home."""
    return _absolute_url("/")


def _strip_first_heading(source: str) -> str:
    """Remove the first top-level markdown heading from a page body."""
    lines = source.strip().splitlines()
    in_frontmatter = bool(lines) and lines[0].strip() == "---"
    in_code_block = False

    for index, line in enumerate(lines):
        stripped = line.strip()
        if in_frontmatter:
            if stripped == "---" and index > 0:
                in_frontmatter = False
            continue
        if stripped.startswith("```"):
            in_code_block = not in_code_block
            continue
        if in_code_block:
            continue
        if stripped.startswith("# "):
            return "\n".join([*lines[:index], *lines[index + 1 :]]).strip()
    return source.strip()


def _strip_markdown_directive(source: str) -> str:
    """Remove the generated agent discovery directive from markdown content.

    Args:
        source: The markdown content.

    Returns:
        The markdown content without the generated directive.
    """
    if source.startswith(MARKDOWN_DIRECTIVE_PREFIX):
        return source.partition("\n")[2].lstrip()
    return source


def _section_for_path(url_path: Path) -> str:
    """Return the llms.txt section for a generated markdown asset."""
    path = url_path.as_posix()
    if path in AGENT_TOOLKIT_DOC_PATHS:
        return "Agent Toolkit"
    if path in MCP_DOC_PATHS:
        return "MCP"
    if path in SKILLS_DOC_PATHS:
        return "Skills"
    if path.startswith("ai/"):
        return "Platform"
    return _format_title(path.split("/", maxsplit=1)[0].removesuffix(".md"))


def _ordered_sections(
    sections: OrderedDict[str, list[MarkdownIndexEntry]],
) -> list[str]:
    """Return sections in display order."""
    ordered_sections = list(sections)
    if "Platform" in sections and "MCP" in sections:
        ordered_sections.remove("MCP")
        ordered_sections.insert(ordered_sections.index("Platform") + 1, "MCP")
    if "Platform" in sections and "Agent Toolkit" in sections:
        ordered_sections.remove("Agent Toolkit")
        ordered_sections.insert(ordered_sections.index("Platform") + 1, "Agent Toolkit")
    if "MCP" in sections and "Skills" in sections:
        ordered_sections.remove("Skills")
        ordered_sections.insert(ordered_sections.index("MCP") + 1, "Skills")
    elif "Platform" in sections and "Skills" in sections:
        ordered_sections.remove("Skills")
        ordered_sections.insert(ordered_sections.index("Platform") + 1, "Skills")
    return ordered_sections


def _ordered_entries(
    section: str, entries: list[MarkdownIndexEntry]
) -> list[MarkdownIndexEntry]:
    """Return entries in display order within a section."""
    if section == "Platform":
        onboarding = {
            "platform.md": 0,
            "platform/connect-data.md": 1,
            "platform/first-thread.md": 2,
            "platform/onboard-team.md": 3,
        }
        return sorted(
            entries,
            key=lambda entry: onboarding.get(
                entry.url_path.as_posix(), len(onboarding)
            ),
        )
    if section == "MCP":
        return sorted(
            entries,
            key=lambda entry: MCP_DOC_ORDER[entry.url_path.as_posix()],
        )
    if section == "API Reference":
        from reflex_docs.pages.docs.apiref import section_order

        # Grouped as the docs sidebar groups them; a page with no place in
        # section_order keeps its position at the end of the section.
        order = {slug: index for index, slug in enumerate(section_order)}
        return sorted(
            entries,
            key=lambda entry: order.get(entry.url_path.stem, len(order)),
        )
    return entries


def generate_markdown_file_entries() -> tuple[MarkdownFileEntry, ...]:
    """Generate the markdown files exposed to agents and llms.txt."""
    from reflex_docs.pages.docs import (
        all_docs,
        doc_route_from_path,
        doc_title_from_path,
        manual_titles,
    )
    from reflex_docs.whitelist import _check_whitelisted_path

    def markdown_route(virtual_path: str) -> str:
        # The low-level source is a sibling file, but its page lives below /low/.
        if virtual_path.endswith("-ll.md"):
            high = doc_route_from_path(virtual_path.removesuffix("-ll.md") + ".md")
            return high.rstrip("/") + "/low/"
        return doc_route_from_path(virtual_path)

    return tuple([
        MarkdownFileEntry(
            url_path=Path(route.strip("/") + ".md"),
            source_path=resolved,
            title=manual_titles.get(
                virtual_path,
                _extract_markdown_title(resolved.read_text(encoding="utf-8"))
                or _format_title(doc_title_from_path(virtual_path)),
            )
            + (" (low-level)" if virtual_path.endswith("-ll.md") else ""),
            section=_section_for_path(Path(route.strip("/") + ".md")),
        )
        for virtual_path, source_path in sorted(all_docs.items())
        if not virtual_path.endswith("-style.md")
        if _check_whitelisted_path(route := markdown_route(virtual_path))
        if (resolved := Path(source_path)).is_file()
    ])


@cache
def _markdown_paths() -> frozenset[Path]:
    """Return every docs path that has a generated Markdown file."""
    from reflex_docs.pages.docs.apiref import modules as api_modules
    from reflex_docs.pages.docs.cloud_cliref import modules as cli_modules

    return frozenset({
        *(entry.url_path for entry in generate_markdown_file_entries()),
        *LEGACY_MARKDOWN_ALIASES,
        *(Path(f"api-reference/{m.__name__.lower()}.md") for m in api_modules),
        *(Path(f"hosting/cli/{name}.md") for name in cli_modules),
        ENVIRONMENT_VARIABLES_DOC_PATH,
    })


def link_markdown_pages(source: str, paths: Collection[Path] | None = None) -> str:
    """Point the links of a page at absolute URLs, preferring Markdown versions.

    Args:
        source: The markdown content.
        paths: The docs paths that have a Markdown file. Defaults to the ones
            generated before the site is rendered.

    Returns:
        The markdown with no root-relative links outside its code samples.
    """
    known = _markdown_paths() if paths is None else paths

    def docs_url(path: str) -> str:
        markdown = Path(f"{path.strip('/') or 'index'}.md")
        return _absolute_url(
            f"/{markdown.as_posix() if markdown in known else path.lstrip('/')}"
        )

    return absolute_links(source, _absolute_url("/"), docs_url)


def generate_markdown_files() -> tuple[tuple[Path, str], ...]:
    """Generate markdown asset contents for agent-friendly docs pages."""
    return tuple(
        part
        for entry in generate_markdown_file_entries()
        for part in generate_markdown_file_parts(entry)
    )


def _markdown_directive() -> str:
    """Return the standard agent discovery directive for generated markdown.

    Returns:
        The markdown blockquote directive.
    """
    return MARKDOWN_DIRECTIVE.format(
        llms_txt_url=PUBLIC_LLMS_TXT_URL,
        docs_home_markdown_url=_absolute_url("/index.md"),
        scaling_state_url=PUBLIC_SCALING_STATE_URL,
    ).strip()


def _is_changelog(url_path: Path) -> bool:
    """Return whether a docs path is a package changelog, not an upgrade guide."""
    return url_path == Path("changelog.md") or url_path.parent == Path("changelog")


def _older_releases_path(url_path: Path, index: int) -> Path:
    """Return the path of a changelog continuation page.

    Args:
        url_path: The path of the changelog page.
        index: The position of the page, where 0 is the changelog page itself.

    Returns:
        The path the page's Markdown is served from.
    """
    package = "reflex" if url_path == Path("changelog.md") else url_path.stem
    if not index:
        return url_path
    return Path("changelog", f"{older_releases_name(package, index)}.md")


def _changelog_parts(
    url_path: Path, source: str, render: Callable[[str], str]
) -> list[tuple[Path, str]]:
    """Render a changelog as the same pages that the website splits it into.

    Args:
        url_path: The path of the changelog page.
        source: The normalized changelog, starting with its title.
        render: Turns docs Markdown into standalone Markdown.

    Returns:
        Each page's path and body, from the newest releases to the oldest.
    """
    groups = split_changelog(source)
    if len(groups) < 2:
        return [(url_path, render(source))]
    paths = [_older_releases_path(url_path, index) for index in range(len(groups))]
    links = [
        f"[{group.span}]({_llms_url_for_path(path)})"
        for group, path in zip(groups, paths, strict=True)
    ]
    parts = []
    for index, (group, path) in enumerate(zip(groups, paths, strict=True)):
        notice = f"> This page covers {group.span}."
        if older := links[index + 1 :]:
            notice += f" Older releases continue in {', '.join(older)}."
        if newer := links[:index]:
            notice += f" Newer releases are in {', '.join(newer)}."
        parts.append((
            path,
            f"# {group.title}\n\n{notice}\n\n{render(group.releases)}",
        ))
    return parts


def generate_markdown_file_content(entry: MarkdownFileEntry) -> str:
    """Generate a markdown asset body with the agent discovery directive.

    Args:
        entry: The markdown file metadata and source path.

    Returns:
        The generated markdown content of the page itself, without the
        continuation files of a split changelog.
    """
    return generate_markdown_file_parts(entry)[0][1]


def generate_markdown_file_parts(
    entry: MarkdownFileEntry,
) -> tuple[tuple[Path, str], ...]:
    """Generate a page's markdown assets with the agent discovery directive.

    Args:
        entry: The markdown file metadata and source path.

    Returns:
        The path and content of the page, then of any continuation files.
    """
    from reflex_site_shared.docs.markdown import strip_doc_tests

    source = strip_doc_tests(entry.source_path.read_text(encoding="utf-8")).lstrip()
    changelog = _is_changelog(entry.url_path)
    if changelog:
        package = (
            "reflex" if entry.url_path == Path("changelog.md") else entry.url_path.stem
        )
        source = normalize_changelog(source, changelog_page_title(package))
    if RAW_DOC_IMAGES_PREFIX in source:
        # Standalone readers need the full URL of the assets mounted by the site.
        source = source.replace(
            RAW_DOC_IMAGES_PREFIX,
            _absolute_url(f"/{Dirs.EXTERNAL_APP_ASSETS}/integrations_docs/docs/"),
        )
    component_reference = _component_api_reference_markdown(entry.source_path)

    def render(text: str) -> str:
        body = readable_markdown(text)
        if component_reference:
            body = f"{body}\n\n{component_reference}"
        return link_markdown_pages(body)

    if changelog:
        return tuple(
            (path, f"{_markdown_directive()}\n\n{part.rstrip()}\n")
            for path, part in _changelog_parts(entry.url_path, source, render)
        )
    body = render(source)
    if len(body) + SPLIT_PAGE_OVERHEAD > MAX_AGENT_FILE_CHARS:
        # The page shows these demos running, not their source.
        body = render(without_live_previews(source))
    return ((entry.url_path, f"{_markdown_directive()}\n\n{body.rstrip()}\n"),)


def _titled_parts(entry: MarkdownFileEntry) -> Iterator[tuple[Path, str, str]]:
    """Generate a page's markdown assets, each with the title it is listed by.

    Args:
        entry: The markdown file metadata and source path.

    Yields:
        The path, title and content of the page, then of any continuation files.
    """
    for path, content in generate_markdown_file_parts(entry):
        title = entry.title
        if path != entry.url_path:
            title = _extract_markdown_title(content) or title
        yield path, title, content


def _component_from_frontmatter_ref(component_ref: str):
    """Resolve a component reference from a docs frontmatter component entry."""
    import reflex as rx
    from reflex_components_core.core.cond import Cond
    from reflex_pyplot import pyplot as pyplot

    component = (
        Cond
        if component_ref == "rx.cond"
        else eval(component_ref, {"rx": rx, "pyplot": pyplot})
    )
    if isinstance(component, type):
        return component
    if hasattr(component, "__self__"):
        return component.__self__
    if isinstance(component, SimpleNamespace) and hasattr(component, "__call__"):  # noqa: B004
        return component.__call__.__self__
    msg = f"Invalid component: {component}"
    raise ValueError(msg)


def _component_refs_from_source(
    source_path: Path,
) -> tuple[tuple[tuple[type, str], ...], dict[str, str]]:
    """Read the documented components from a markdown source file.

    Args:
        source_path: The docs page source.

    Returns:
        The component classes with their display refs, and the source of the
        page's preview factories by class name.
    """
    from reflex_docgen.markdown import parse_document

    source = source_path.read_text(encoding="utf-8")
    doc = parse_document(source)
    if doc.frontmatter is None:
        return (), {}
    previews = doc.frontmatter
    if source_path.name.endswith("-ll.md"):
        # A low-level page shows the previews that its main page defines.
        main_path = source_path.with_name(
            source_path.name.removesuffix("-ll.md") + ".md"
        )
        previews = parse_document(main_path.read_text(encoding="utf-8")).frontmatter
    return tuple(
        (_component_from_frontmatter_ref(component_ref), component_ref)
        for component_ref in doc.frontmatter.components
    ), {
        preview.name: preview.source
        for preview in (previews.component_previews if previews else ())
    }


def _reference_props(entries: Sequence[Entry]) -> list[str]:
    """Keep the full annotation and default visible in plain Markdown."""
    return _markdown_table(
        ["Prop", "Type", "Default", "Description"],
        [
            (
                f"`{p.name}`",
                f"`{p.label}`",
                f"`{p.default}`" if p.default is not None else "-",
                p.description,
            )
            for p in entries
        ],
    )


def _component_api_reference_markdown(source_path: Path) -> str:
    """Mirror the component sections and shared attributes in the rendered page."""
    components, previews = _component_refs_from_source(source_path)
    if not components:
        return ""

    lines = ["## API Reference", ""]
    shared = shared_html_props([component for component, _ in components])
    plain = []
    for component, component_ref in components:
        name = component_display_name(component_ref)
        reference = component_reference(name, component, shared)
        if is_plain_html_element(component, shared):
            plain.append((f"`{name}`", reference.description))
            continue
        lines.extend([f"### {name}", ""])
        if reference.description:
            lines.extend([reference.description.strip(), ""])
        if sample := playground_code(
            name,
            component,
            reference.own_fields,
            previews.get(component.__name__, ""),
        ):
            lines.extend(["```python", sample, "```", ""])

        props = reference.props
        attrs = reference.attributes
        lines.extend(["#### Props", ""])
        lines.extend(_reference_props(props) or ["No component-specific props"])
        lines.append("")
        if attrs:
            lines.extend([
                f"#### Global HTML attributes ({len(attrs)})",
                "",
                *_reference_props(attrs),
                "",
            ])
        if reference.has_shared:
            lines.extend([
                "Also accepts the [shared HTML props](#shared-html-props).",
                "",
            ])
        if component._valid_children:
            lines.extend([
                "#### Valid Children",
                "",
                ", ".join(f"`{child}`" for child in component._valid_children),
                "",
            ])
        triggers = ", ".join(f"`{event}`" for event in reference.default_events)
        if triggers:
            triggers += ". "
        lines.extend([
            "#### Event Triggers",
            "",
            f"Default event triggers: {triggers}"
            f"[Read the event triggers reference]({PUBLIC_EVENT_TRIGGERS_URL}).",
            "",
        ])
        if reference.events:
            lines.extend(
                _markdown_table(
                    ["Event Trigger", "Arguments", "Description"],
                    [
                        (
                            f"`{h.name}`",
                            f"`{h.label}`" if h.label else "-",
                            h.description,
                        )
                        for h in reference.events
                    ],
                )
            )
            lines.append("")
        examples = [e for e in (*props, *reference.events) if e.example]
        if examples:
            lines.extend(["#### Examples", ""])
            for entry in examples:
                lines.extend([
                    f"##### `{entry.name}`",
                    "",
                    "```python",
                    entry.example or "",
                    "```",
                    "",
                ])

    if shared:
        lines.extend([
            "### Shared HTML props",
            "",
            SHARED_PROPS_NOTE,
            "",
            f"#### Shared HTML attributes ({len(shared)})",
            "",
            *_reference_props([prop_entry(p, BaseHTML) for p in shared]),
            "",
        ])
    if plain:
        lines.extend([
            "### Other elements",
            "",
            f"{PLAIN_ELEMENTS_NOTE} [shared HTML props](#shared-html-props) and the "
            f"[default event triggers]({PUBLIC_EVENT_TRIGGERS_URL}).",
            "",
            *_markdown_table(["Element", "Description"], plain),
            "",
        ])
    return "\n".join(lines).rstrip()


def _escape_table_cell(value: str) -> str:
    """Escape content for a markdown table cell.

    Args:
        value: The cell content.

    Returns:
        The escaped cell content.
    """
    return value.replace("\n", " ").replace("|", "\\|")


def _markdown_table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    """Return a markdown table.

    Args:
        headers: The table headers.
        rows: The table rows.

    Returns:
        The markdown table lines.
    """
    if not rows:
        return []
    escaped_headers = [_escape_table_cell(header) for header in headers]
    escaped_rows = [[_escape_table_cell(cell) for cell in row] for row in rows]

    return [
        "| " + " | ".join(escaped_headers) + " |",
        "| " + " | ".join("---" for _ in escaped_headers) + " |",
        *["| " + " | ".join(row) + " |" for row in escaped_rows],
    ]


def generate_api_reference_markdown_content(
    *,
    title: str,
    class_name: str,
    description: str | None,
    example: str = "",
    class_fields: Sequence[tuple[str, str, str]],
    fields: Sequence[tuple[str, str, str]],
    methods: Sequence[tuple[str, str]],
    method_details: Sequence[tuple[str, str]] = (),
    env_var_prefix: str | None = None,
) -> str:
    """Generate markdown content for a dynamic API reference page.

    Args:
        title: The page title.
        class_name: The documented class name.
        description: The class description.
        example: Python that shows how to reach the class.
        class_fields: The class field rows as name, type, description.
        fields: The field rows as name, type, description.
        methods: The method rows as signature, description.
        method_details: The name and Markdown details of the methods.
        env_var_prefix: If set, add a column listing the environment variable
            (prefix + field name in uppercase) that overrides each field.

    Returns:
        The generated markdown content.
    """
    lines = [
        _markdown_directive(),
        "",
        f"# {title}",
        "",
        f"`{class_name}`",
        "",
    ]
    if description:
        lines.extend([description, ""])
    if example:
        lines.extend(["```python", example, "```", ""])
    for heading, field_rows in (
        ("Class Fields", class_fields),
        ("Fields", fields),
    ):
        if env_var_prefix is not None and heading == "Fields":
            headers = ["Prop", "Environment Variable", "Description"]
            rows = [
                (
                    f"`{name}: {type_display}`",
                    f"`{env_var_prefix}{name.upper()}`",
                    field_description,
                )
                for name, type_display, field_description in field_rows
            ]
        else:
            headers = ["Prop", "Description"]
            rows = [
                (
                    f"`{name}: {type_display}`",
                    field_description,
                )
                for name, type_display, field_description in field_rows
            ]
        table = _markdown_table(headers, rows)
        if table:
            lines.extend([f"## {heading}", "", *table, ""])

    method_table = _markdown_table(
        ["Signature", "Description"],
        [
            (
                f"`{signature}`",
                method_description,
            )
            for signature, method_description in methods
        ],
    )
    if method_table:
        lines.extend(["## Methods", "", *method_table, ""])
    for name, details in method_details:
        lines.extend([f"### {name}", "", details, ""])

    return link_markdown_pages("\n".join(lines).rstrip() + "\n")


def _method_details(cls: type, method: MethodDocumentation) -> str:
    """Return a method's call, notes, parameters, results and errors as Markdown.

    Args:
        cls: The class that defines the method.
        method: The method's documentation.

    Returns:
        The same details that the page shows below the method's summary.
    """
    from reflex_docs.pages.docs.api_reference_layout import (
        compact_signature,
        signature_parts,
    )

    call = compact_signature(method.name, *signature_parts(method.signature))
    groups = [f"```python\n{call}\n```"]
    notes = []
    for section in Docstring(inspect.getdoc(getattr(cls, method.name)) or "").parse(
        Parser.google, warn_unknown_params=False, warn_missing_types=False
    ):
        kind = section.kind.value
        if kind == "text":
            notes.append(section.value)
        if kind not in {"parameters", "returns", "yields", "raises"}:
            continue
        rows = []
        for entry in section.value:
            name = entry.annotation if kind == "raises" else entry.name
            label = f"`{name}`: " if kind in {"parameters", "raises"} else ""
            text = " ".join(entry.description.split())
            rows.append(f"- {label}{text}")
        groups.append(f"**{kind.capitalize()}**\n\n" + "\n".join(rows))
    # The first paragraph is the summary in the table of methods.
    if note := "\n\n".join(notes).partition("\n\n")[2]:
        groups.insert(1, note)
    return "\n\n".join(groups)


def _field_signature(field: FieldDocumentation) -> str:
    """Return a field's type, with its default when that is the same everywhere.

    Args:
        field: The documented field.

    Returns:
        The type and default as they would be written in Python.
    """
    default = portable_default(field.default)
    if default in {None, "None"}:
        return field.type_display
    return f"{field.type_display} = {default}"


def generate_class_api_reference_markdown(
    *,
    url_path: Path,
    title: str,
    cls: type,
    env_var_prefix: str | None = None,
    public_name: str = "",
) -> tuple[Path, str]:
    """Generate a dynamic class API reference markdown asset.

    Args:
        url_path: The public markdown asset path.
        title: The page title.
        cls: The class to document.
        env_var_prefix: If set, list the environment variable that overrides
            each field (prefix + field name in uppercase).
        public_name: The name users reach the class by, such as ``rx.State``.

    Returns:
        The public path and generated markdown content.
    """
    from reflex_docgen import generate_class_documentation

    from reflex_docs.pages.docs.api_reference_layout import import_example

    doc = generate_class_documentation(cls)
    return (
        url_path,
        generate_api_reference_markdown_content(
            title=title,
            class_name=doc.name,
            description=doc.description,
            example=""
            if "```" in (doc.description or "")
            else import_example(cls, public_name),
            class_fields=tuple(
                (field.name, _field_signature(field), field.description or "")
                for field in doc.class_fields
            ),
            fields=tuple(
                (field.name, _field_signature(field), field.description or "")
                for field in doc.fields
            ),
            methods=tuple(
                (
                    method.name + method.signature,
                    (method.description or "").partition("\n\n")[0],
                )
                for method in doc.methods
            ),
            method_details=tuple(
                (method.name, _method_details(cls, method)) for method in doc.methods
            ),
            env_var_prefix=env_var_prefix,
        ),
    )


def generate_environment_variables_markdown() -> tuple[Path, str]:
    """Generate the dynamic environment variables markdown asset.

    Returns:
        The public path and generated markdown content.
    """
    from reflex_base.environment import EnvironmentVariables

    from reflex_docs.pages.docs.env_vars import ENV_VARS_INTRO, EnvVarDocs

    table = _markdown_table(
        ["Name", "Type", "Default", "Description"],
        [
            (
                f"`{field.name}`",
                f"`{field.type_display}`",
                "-" if field.default is None else f"`{field.default}`",
                field.description or "",
            )
            for field in EnvVarDocs.get_documented_fields()
        ],
    )
    lines = [
        _markdown_directive(),
        "",
        "# Environment Variables",
        "",
        f"`{EnvironmentVariables.__module__}.{EnvironmentVariables.__qualname__}`",
        "",
        ENV_VARS_INTRO.strip(),
        "",
        "## Environment Variables",
        "",
        *table,
    ]
    return (
        ENVIRONMENT_VARIABLES_DOC_PATH,
        link_markdown_pages("\n".join(lines) + "\n"),
    )


def generate_dynamic_api_reference_files() -> tuple[tuple[Path, str], ...]:
    """Generate markdown assets for dynamic API reference pages.

    Returns:
        The generated dynamic API reference markdown assets.
    """
    from reflex_docs.pages.docs.apiref import (
        env_var_prefixes,
        modules,
        public_class_name,
    )

    files = []
    for module in modules:
        slug = module.__name__.lower()
        files.append(
            generate_class_api_reference_markdown(
                url_path=Path(f"api-reference/{slug}.md"),
                title=_format_title(slug),
                cls=module,
                env_var_prefix=env_var_prefixes.get(module),
                public_name=public_class_name(module),
            )
        )
    files.append(generate_environment_variables_markdown())
    return tuple(files)


def generate_cloud_cli_markdown_files() -> tuple[tuple[Path, str], ...]:
    """Export the same command Markdown used to render the Cloud CLI pages."""
    from reflex_docs.pages.docs.cloud_cliref import modules

    return tuple(
        (
            Path(f"hosting/cli/{name}.md"),
            link_markdown_pages(
                f"{_markdown_directive()}\n\n# {name.title()} · Reflex CLI\n\n{unescape(source).strip()}\n"
            ),
        )
        for name, source in modules.items()
    )


def dynamic_api_reference_index_entries(
    files: Sequence[tuple[Path, str]],
) -> tuple[MarkdownIndexEntry, ...]:
    """Return llms.txt entries for dynamic API reference markdown assets.

    Args:
        files: The generated dynamic API reference markdown assets.

    Returns:
        The dynamic API reference index entries.
    """
    return tuple(
        MarkdownIndexEntry(
            url_path=path,
            title=_format_title(path.stem),
            section=_section_for_path(path),
        )
        for path, _content in files
    )


def _index_summary(entry: MarkdownIndexEntry, width: int) -> str:
    """Return the text after a page's link in the llms.txt index.

    Args:
        entry: The page.
        width: The most characters to spend on the summary.

    Returns:
        The first sentence that describes the page, shortened to fit, or an
        empty string when there is no room or the title already says what the
        page covers.
    """
    if not width or entry.url_path.as_posix().startswith(SELF_DESCRIBING_PATHS):
        return ""
    sentences = re.split(r"(?<=[.!?]) (?=[A-Z])", entry.description)
    summary = next((s for s in sentences if not s.startswith("New in ")), "")
    summary = textwrap.shorten(summary, width, placeholder="…").rstrip(".")
    return f": {summary}" if summary not in {"", "…"} else ""


def generate_llms_txt(
    markdown_files: Sequence[MarkdownIndexEntry],
) -> tuple[Path, str]:
    """Generate an llms.txt index grouped by docs section.

    Args:
        markdown_files: The pages to list.

    Returns:
        The llms.txt path and content, with page summaries shortened as far as
        needed for an agent to read the whole index in one request.
    """
    content = ""
    for width in range(160, -1, -5):
        content = _llms_txt_content(markdown_files, width)
        if len(content) < MAX_LLMS_TXT_CHARS:
            break
    return (Path("llms.txt"), content)


def _llms_txt_content(markdown_files: Sequence[MarkdownIndexEntry], width: int) -> str:
    """Return the llms.txt index with summaries of a given length.

    Args:
        markdown_files: The pages to list.
        width: The most characters to spend on each summary.

    Returns:
        The index content.
    """
    sections: OrderedDict[str, list[MarkdownIndexEntry]] = OrderedDict()
    for markdown_file in markdown_files:
        sections.setdefault(markdown_file.section, []).append(markdown_file)

    lines = [
        LLMS_TXT_INTRO.format(
            llms_full_txt_url=_llms_url_for_path(Path("llms-full.txt")),
            scaling_state_url=_llms_url_for_path(SCALING_STATE_DOC_PATH),
            code_structure_url=_llms_url_for_path(CODE_STRUCTURE_DOC_PATH),
            state_structure_url=_llms_url_for_path(STATE_STRUCTURE_DOC_PATH),
            agent_toolkit_url=_llms_url_for_path(AGENT_TOOLKIT_DOC_PATH),
            skills_url=_llms_url_for_path(SKILLS_DOC_PATH),
            mcp_url=_llms_url_for_path(MCP_DOC_PATH),
        ).strip(),
        "",
    ]
    for section in _ordered_sections(sections):
        entries = _ordered_entries(section, sections[section])
        lines.extend([f"### {section}", ""])
        lines.extend(
            f"- [{entry.title}]({_llms_url_for_path(entry.url_path)})"
            + _index_summary(entry, width)
            for entry in entries
        )
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def generate_llms_full_txt(
    markdown_files: Sequence[MarkdownFileEntry],
    dynamic_markdown_files: Sequence[tuple[MarkdownIndexEntry, str]] = (),
) -> tuple[Path, str]:
    """Generate an llms-full.txt by stitching all docs markdown together.

    Args:
        markdown_files: Static markdown docs to stitch together.
        dynamic_markdown_files: Generated markdown docs to stitch together.

    Returns:
        The llms-full.txt path and content.
    """
    lines = [
        LLMS_FULL_INTRO.format(
            docs_home_url=_docs_home_url(),
            llms_txt_url=_llms_url_for_path(Path("llms.txt")),
            scaling_state_url=_llms_url_for_path(SCALING_STATE_DOC_PATH),
            code_structure_url=_llms_url_for_path(CODE_STRUCTURE_DOC_PATH),
            state_structure_url=_llms_url_for_path(STATE_STRUCTURE_DOC_PATH),
        ).strip(),
        "",
    ]
    static = (part for entry in markdown_files for part in _titled_parts(entry))
    dynamic = (
        (entry.url_path, entry.title, content)
        for entry, content in dynamic_markdown_files
    )
    for path, title, content in chain(static, dynamic):
        lines.extend([
            f"# {title}",
            f"Source: {_llms_url_for_path(path)}",
            "",
            _strip_first_heading(_strip_markdown_directive(content)),
            "",
        ])

    return (Path("llms-full.txt"), "\n".join(lines).rstrip() + "\n")


def markdown_path_for_trailing_slash_url(path: Path) -> Path:
    """Return the static-asset path that serves the trailing-slash URL variant.

    A request for `<page>/.md` is served from the file at `<page>/.md` on disk,
    making the trailing-slash URL `<page>/` resolve to the same content as the
    no-slash URL `<page>.md`.

    Example:
        >>> markdown_path_for_trailing_slash_url(Path("ai/overview.md"))
        PosixPath('ai/overview/.md')

    Args:
        path: The markdown file path.

    Returns:
        The asset path under which to serve the trailing-slash variant.
    """
    return path.with_suffix("") / ".md"


def generate_agent_files() -> tuple[tuple[Path, str | bytes], ...]:
    markdown_file_entries = generate_markdown_file_entries()
    parts = tuple(
        (MarkdownIndexEntry(path, title, entry.section), content)
        for entry in markdown_file_entries
        for path, title, content in _titled_parts(entry)
    )
    dynamic_api_reference_files = (
        *generate_dynamic_api_reference_files(),
        *generate_cloud_cli_markdown_files(),
    )
    dynamic_api_reference_entries = dynamic_api_reference_index_entries(
        dynamic_api_reference_files
    )
    markdown_files = tuple((entry.url_path, content) for entry, content in parts)
    markdown_files_by_path = dict(markdown_files)
    legacy_markdown_files = tuple(
        (legacy_path, markdown_files_by_path[target_path])
        for legacy_path, target_path in LEGACY_MARKDOWN_ALIASES.items()
        if target_path in markdown_files_by_path
    )

    # Preserve the sibling filename used by the low-level copy button.
    low_level_aliases = [
        (path.parent.with_name(path.parent.name + "-ll.md"), content)
        for path, content in markdown_files
        if path.parts[0] == "library" and path.name == "low.md"
    ]
    all_markdown_files = [
        *markdown_files,
        *low_level_aliases,
        *legacy_markdown_files,
        *dynamic_api_reference_files,
    ]

    return (
        *all_markdown_files,
        # Such that `path/.md` would resolve to the same content as `path.md`
        *[
            (markdown_path_for_trailing_slash_url(path), content)
            for path, content in all_markdown_files
        ],
        generate_llms_txt((
            *(entry for entry, _content in parts),
            *dynamic_api_reference_entries,
        )),
        generate_llms_full_txt(
            (),
            (
                *parts,
                *(
                    (entry, content)
                    for entry, (_path, content) in zip(
                        dynamic_api_reference_entries,
                        dynamic_api_reference_files,
                        strict=True,
                    )
                ),
            ),
        ),
    )


class AgentFilesPlugin(Plugin):
    def post_build(self, **context):
        """Complete agent exports from the final canonical page content."""
        from agent_files._rendered import export_rendered_pages

        export_rendered_pages(context["static_dir"], get_config().frontend_path)

    def get_static_assets(
        self, **context: Unpack[CommonContext]
    ) -> Sequence[tuple[Path, str | bytes]]:
        root = Path(Dirs.PUBLIC)
        if frontend_path := get_config().frontend_path:
            # Make sure the pre-rendered HTML does not get overwritten by md files.
            root = root / frontend_path.lstrip("/")
        return [
            (
                (Path(Dirs.PUBLIC) if path.suffix == ".txt" else root) / path,
                content,
            )
            for path, content in generate_agent_files()
        ]
