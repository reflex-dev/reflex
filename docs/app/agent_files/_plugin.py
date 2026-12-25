import re
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urljoin

from reflex.constants import Dirs
from reflex_base.config import get_config
from reflex_base.plugins import CommonContext, Plugin
from reflex_components_core.el.elements.base import BaseHTML
from reflex_site_shared.integrations import RAW_DOC_IMAGES_PREFIX
from reflex_site_shared.utils.url import public_url
from typing_extensions import Unpack

from agent_files._markdown import readable_markdown
from reflex_docs.changelogs import changelog_page_title, normalize_changelog
from reflex_docs.component_reference import (
    Entry,
    component_reference,
    is_plain_html_element,
    prop_entry,
    shared_html_props,
)
from reflex_docs.component_reference import display_name as component_display_name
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
PUBLIC_EVENT_TRIGGERS_URL = "https://reflex.dev/docs/api-reference/event-triggers/"

SCALING_STATE_DOC_PATH = Path("state-structure/scaling-state.md")
CODE_STRUCTURE_DOC_PATH = Path("advanced-onboarding/code-structure.md")
STATE_STRUCTURE_DOC_PATH = Path("state-structure/overview.md")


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


def _llms_url_for_path(url_path: Path) -> str:
    """Return the public URL for a generated markdown asset."""
    return public_url(f"/{url_path.as_posix()}")


def _docs_home_url() -> str:
    """Return the public URL for the docs home."""
    return public_url("/")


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
        library_variant_suffix,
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
        # A low-level page has its own Markdown; an rx.ui page has none yet.
        if library_variant_suffix(virtual_path) in {None, "-ll"}
        if _check_whitelisted_path(route := markdown_route(virtual_path))
        if (resolved := Path(source_path)).is_file()
    ])


def generate_markdown_files() -> tuple[tuple[Path, str], ...]:
    """Generate markdown asset contents for agent-friendly docs pages."""
    return tuple(
        (entry.url_path, generate_markdown_file_content(entry))
        for entry in generate_markdown_file_entries()
    )


def _markdown_directive() -> str:
    """Return the standard agent discovery directive for generated markdown.

    Returns:
        The markdown blockquote directive.
    """
    return MARKDOWN_DIRECTIVE.format(
        llms_txt_url=PUBLIC_LLMS_TXT_URL,
        docs_home_markdown_url=public_url("/index.md"),
        scaling_state_url=PUBLIC_SCALING_STATE_URL,
    ).strip()


def generate_markdown_file_content(entry: MarkdownFileEntry) -> str:
    """Generate a markdown asset body with the agent discovery directive.

    Args:
        entry: The markdown file metadata and source path.

    Returns:
        The generated markdown content.
    """
    from reflex_site_shared.docs.markdown import strip_doc_tests

    source = strip_doc_tests(entry.source_path.read_text(encoding="utf-8")).lstrip()
    if entry.url_path == Path("changelog.md") or entry.url_path.parent == Path(
        "changelog"
    ):
        package = (
            "reflex" if entry.url_path == Path("changelog.md") else entry.url_path.stem
        )
        source = normalize_changelog(source, changelog_page_title(package))
    if RAW_DOC_IMAGES_PREFIX in source:
        # Standalone readers need the full URL of the assets mounted by the site.
        source = source.replace(
            RAW_DOC_IMAGES_PREFIX,
            urljoin(
                PUBLIC_LLMS_TXT_URL,
                public_url(f"/{Dirs.EXTERNAL_APP_ASSETS}/integrations_docs/docs/"),
            ),
        )
    component_reference = _component_api_reference_markdown(entry.source_path)
    body = readable_markdown(source)
    if component_reference:
        body = f"{body}\n\n{component_reference}"
    return f"{_markdown_directive()}\n\n{body.rstrip()}\n"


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


def _component_refs_from_source(source_path: Path) -> tuple[tuple[type, str], ...]:
    """Return component classes and display refs from a markdown source file."""
    from reflex_docgen.markdown import parse_document

    source = source_path.read_text(encoding="utf-8")
    doc = parse_document(source)
    if doc.frontmatter is None:
        return ()
    component_refs = getattr(doc.frontmatter, "components", ()) or ()
    return tuple(
        (_component_from_frontmatter_ref(component_ref), component_ref)
        for component_ref in component_refs
    )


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
    components = _component_refs_from_source(source_path)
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

        props = reference.props
        attrs = reference.attributes
        lines.extend(["#### Props", ""])
        lines.extend(_reference_props(props) or ["No component-specific props"])
        lines.append("")
        if attrs:
            lines.extend([
                "#### Global HTML attributes",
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
        lines.extend([
            "#### Event Triggers",
            "",
            f"Base event triggers: {PUBLIC_EVENT_TRIGGERS_URL}",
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
            *_reference_props([prop_entry(p, BaseHTML) for p in shared]),
            "",
        ])
    if plain:
        lines.extend([
            "### Other elements",
            "",
            "These elements accept the [shared HTML props](#shared-html-props) and the "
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
    class_fields: Sequence[tuple[str, str, str]],
    fields: Sequence[tuple[str, str, str]],
    methods: Sequence[tuple[str, str]],
    env_var_prefix: str | None = None,
) -> str:
    """Generate markdown content for a dynamic API reference page.

    Args:
        title: The page title.
        class_name: The documented class name.
        description: The class description.
        class_fields: The class field rows as name, type, description.
        fields: The field rows as name, type, description.
        methods: The method rows as signature, description.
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

    return "\n".join(lines).rstrip() + "\n"


def generate_class_api_reference_markdown(
    *,
    url_path: Path,
    title: str,
    cls: type,
    env_var_prefix: str | None = None,
) -> tuple[Path, str]:
    """Generate a dynamic class API reference markdown asset.

    Args:
        url_path: The public markdown asset path.
        title: The page title.
        cls: The class to document.
        env_var_prefix: If set, list the environment variable that overrides
            each field (prefix + field name in uppercase).

    Returns:
        The public path and generated markdown content.
    """
    from reflex_docgen import generate_class_documentation

    doc = generate_class_documentation(cls)
    return (
        url_path,
        generate_api_reference_markdown_content(
            title=title,
            class_name=doc.name,
            description=doc.description,
            class_fields=tuple(
                (field.name, field.type_display, field.description or "")
                for field in doc.class_fields
            ),
            fields=tuple(
                (field.name, field.type_display, field.description or "")
                for field in doc.fields
            ),
            methods=tuple(
                (method.name + method.signature, method.description or "")
                for method in doc.methods
            ),
            env_var_prefix=env_var_prefix,
        ),
    )


def generate_environment_variables_markdown() -> tuple[Path, str]:
    """Generate the dynamic environment variables markdown asset.

    Returns:
        The public path and generated markdown content.
    """
    import inspect

    from reflex_base.environment import EnvironmentVariables

    env_vars = [
        (name, var)
        for name, var in inspect.getmembers(EnvironmentVariables)
        if not name.startswith("_")
        if hasattr(var, "name")
        if not getattr(var, "internal", False)
    ]
    env_vars.sort(key=lambda item: item[0])
    source_code = inspect.getsource(EnvironmentVariables)
    source_lines = source_code.splitlines()

    def env_var_docstring(name: str) -> str:
        """Return comments documenting an environment variable."""
        for index, line in enumerate(source_lines):
            if f"{name}:" not in line or "EnvVar" not in line:
                continue
            comments = []
            comment_index = index - 1
            while comment_index >= 0 and source_lines[comment_index].strip().startswith(
                "#"
            ):
                comments.insert(0, source_lines[comment_index].strip()[1:].strip())
                comment_index -= 1
            return "\n".join(comments)
        return ""

    table = _markdown_table(
        ["Name", "Type", "Default", "Description"],
        [
            (
                f"`{var.name}`",
                f"`{getattr(var.type_, '__name__', str(var.type_))}`",
                f"`{var.default}`",
                env_var_docstring(name),
            )
            for name, var in env_vars
        ],
    )
    lines = [
        _markdown_directive(),
        "",
        "# Environment Variables",
        "",
        f"`{EnvironmentVariables.__module__}.{EnvironmentVariables.__qualname__}`",
        "",
        "Reflex provides a number of environment variables that can be used to configure the behavior of your application.",
        "These environment variables can be set in your shell environment or in a `.env` file.",
        "",
        "This page documents the environment variables that are not config parameters. Environment variables that override `rx.Config` parameters (e.g. `REFLEX_FRONTEND_PORT`) are listed in the [config reference](/docs/api-reference/config/).",
        "",
        "## Environment Variables",
        "",
        *table,
        "",
    ]
    return (
        Path("api-reference/environment-variables.md"),
        "\n".join(lines).rstrip() + "\n",
    )


def generate_dynamic_api_reference_files() -> tuple[tuple[Path, str], ...]:
    """Generate markdown assets for dynamic API reference pages.

    Returns:
        The generated dynamic API reference markdown assets.
    """
    from reflex_docs.pages.docs.apiref import env_var_prefixes, modules

    files = []
    for module in modules:
        slug = module.__name__.lower()
        files.append(
            generate_class_api_reference_markdown(
                url_path=Path(f"api-reference/{slug}.md"),
                title=_format_title(slug),
                cls=module,
                env_var_prefix=env_var_prefixes.get(module),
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
            f"{_markdown_directive()}\n\n# {name.title()} · Reflex CLI\n\n{source.strip()}\n",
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


def generate_llms_txt(
    markdown_files: Sequence[MarkdownIndexEntry],
) -> tuple[Path, str]:
    """Generate an llms.txt index grouped by docs section."""
    sections: OrderedDict[str, list[MarkdownIndexEntry]] = OrderedDict()
    for markdown_file in markdown_files:
        sections.setdefault(markdown_file.section, []).append(markdown_file)

    lines = [
        LLMS_TXT_INTRO.format(
            llms_full_txt_url=_llms_url_for_path(Path("llms-full.txt")),
            scaling_state_url=_llms_url_for_path(SCALING_STATE_DOC_PATH),
            code_structure_url=_llms_url_for_path(CODE_STRUCTURE_DOC_PATH),
            state_structure_url=_llms_url_for_path(STATE_STRUCTURE_DOC_PATH),
        ).strip(),
        "",
    ]
    for section in _ordered_sections(sections):
        entries = _ordered_entries(section, sections[section])
        lines.extend([f"### {section}", ""])
        lines.extend(
            f"- [{entry.title}]({_llms_url_for_path(entry.url_path)})"
            + (f": {entry.description}" if entry.description else "")
            for entry in entries
        )
        lines.append("")

    return (Path("llms.txt"), "\n".join(lines).rstrip() + "\n")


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
    for entry in markdown_files:
        source = _strip_first_heading(
            _strip_markdown_directive(generate_markdown_file_content(entry))
        )
        lines.extend([
            f"# {entry.title}",
            f"Source: {_llms_url_for_path(entry.url_path)}",
            "",
            source,
            "",
        ])

    for entry, content in dynamic_markdown_files:
        source = _strip_first_heading(_strip_markdown_directive(content))
        lines.extend([
            f"# {entry.title}",
            f"Source: {_llms_url_for_path(entry.url_path)}",
            "",
            source,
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
    markdown_index_entries = tuple(
        MarkdownIndexEntry(
            url_path=entry.url_path,
            title=entry.title,
            section=entry.section,
        )
        for entry in markdown_file_entries
    )
    dynamic_api_reference_files = (
        *generate_dynamic_api_reference_files(),
        *generate_cloud_cli_markdown_files(),
    )
    dynamic_api_reference_entries = dynamic_api_reference_index_entries(
        dynamic_api_reference_files
    )
    markdown_files = tuple(
        (entry.url_path, generate_markdown_file_content(entry))
        for entry in markdown_file_entries
    )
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
            *markdown_index_entries,
            *dynamic_api_reference_entries,
        )),
        generate_llms_full_txt(
            markdown_file_entries,
            tuple(
                (entry, content)
                for entry, (_path, content) in zip(
                    dynamic_api_reference_entries,
                    dynamic_api_reference_files,
                    strict=True,
                )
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
