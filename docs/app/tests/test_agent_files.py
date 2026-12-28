"""Tests for agent-facing static file generation."""

import re
import textwrap
from dataclasses import dataclass
from html import unescape
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from reflex_base.environment import EnvironmentVariables

from agent_files._plugin import (
    MarkdownFileEntry,
    MarkdownIndexEntry,
    dynamic_api_reference_index_entries,
    generate_agent_files,
    generate_dynamic_api_reference_files,
    generate_llms_full_txt,
    generate_llms_txt,
    generate_markdown_file_content,
    generate_markdown_file_parts,
    markdown_path_for_trailing_slash_url,
)

AGENT_DIRECTIVE = (
    "> For AI agents: the complete documentation index is at "
    "[llms.txt](https://reflex.dev/docs/llms.txt). For a Markdown version, "
    "remove the trailing slash from the page URL and append `.md`. "
    "The docs home is available at [index.md]({base}/index.md). "
    "For large or multi-page apps, start with [Scaling State]"
    "(https://reflex.dev/docs/state-structure/scaling-state.md).\n\n"
)


def _patch_config(monkeypatch, deploy_url: str, frontend_path: str = "/docs"):
    """Patch the site config everywhere it is read.

    Public URLs are built via ``reflex_site_shared.utils.url.public_url``, which
    reads the config through its own module-level ``get_config`` import, so
    patching only ``agent_files._plugin.get_config`` is not enough.
    """
    config = SimpleNamespace(deploy_url=deploy_url, frontend_path=frontend_path)
    monkeypatch.setattr("agent_files._plugin.get_config", lambda: config)
    monkeypatch.setattr("reflex_site_shared.utils.url.get_config", lambda: config)


def test_generate_llms_txt_groups_docs_at_public_root(monkeypatch):
    """The docs mount exposes public-root llms.txt as /docs/llms.txt."""
    _patch_config(monkeypatch, deploy_url="https://reflex.dev")

    path, content = generate_llms_txt([
        MarkdownIndexEntry(
            url_path=Path("components/props.md"),
            title="Props",
            section="Components",
        ),
        MarkdownIndexEntry(
            url_path=Path("components/rendering-iterables.md"),
            title="Rendering Iterables",
            section="Components",
        ),
        MarkdownIndexEntry(
            url_path=Path("state/overview.md"),
            title="State Overview",
            section="State",
        ),
        MarkdownIndexEntry(
            url_path=Path("ai/overview/best-practices.md"),
            title="Prompting Best Practices",
            section="Platform",
        ),
        MarkdownIndexEntry(
            url_path=Path("ai/integrations/resend.md"),
            title="Resend Integration",
            section="Platform",
        ),
        MarkdownIndexEntry(
            url_path=Path("ai/integrations/mcp-overview.md"),
            title="Overview",
            section="MCP",
        ),
        MarkdownIndexEntry(
            url_path=Path("ai/integrations/agent-toolkit.md"),
            title="Agent Toolkit",
            section="Agent Toolkit",
        ),
        MarkdownIndexEntry(
            url_path=Path("ai/integrations/mcp-installation.md"),
            title="Installation",
            section="MCP",
        ),
        MarkdownIndexEntry(
            url_path=Path("ai/integrations/skills.md"),
            title="Skills",
            section="Skills",
        ),
        MarkdownIndexEntry(
            url_path=Path("ai/features/editor-modes.md"),
            title="Code and Review",
            section="Platform",
        ),
        MarkdownIndexEntry(
            url_path=Path("platform/onboard-team.md"),
            title="Onboard Your Team",
            section="Platform",
        ),
        MarkdownIndexEntry(
            url_path=Path("platform/first-thread.md"),
            title="First Thread",
            section="Platform",
        ),
        MarkdownIndexEntry(
            url_path=Path("platform/connect-data.md"),
            title="Connect Data",
            section="Platform",
        ),
        MarkdownIndexEntry(
            url_path=Path("platform.md"),
            title="Platform Overview",
            section="Platform",
        ),
    ])

    assert path == Path("llms.txt")
    assert content == (
        "# Reflex Documentation\n\n"
        "> Ask questions and build apps and automations with Reflex Platform. "
        "Build full-stack web apps in Python with Reflex Framework. "
        "Use this index to find agent-readable Markdown docs, or see "
        "[llms-full.txt](https://reflex.dev/docs/llms-full.txt) for the "
        "complete docs in one file.\n\n"
        "## Tools for Coding Agents\n\n"
        "- [Agent Toolkit]"
        "(https://reflex.dev/docs/ai/integrations/agent-toolkit.md): "
        "Set up a coding assistant for Reflex development.\n"
        "- [Agent Skills](https://reflex.dev/docs/ai/integrations/skills.md): "
        "Install `SKILL.md` guidance for building, running, and debugging Reflex "
        "apps.\n"
        "- [MCP Server](https://reflex.dev/docs/ai/integrations/mcp-overview.md): "
        "Let an assistant search the Reflex docs through tool calls.\n\n"
        "## Large App Architecture\n\n"
        "For multi-page apps or apps with substantial state, read these guides "
        "before choosing module and State boundaries:\n\n"
        "1. [Scaling State]"
        "(https://reflex.dev/docs/state-structure/scaling-state.md)\n"
        "2. [Project Structure (Advanced)]"
        "(https://reflex.dev/docs/advanced-onboarding/code-structure.md)\n"
        "3. [State Structure]"
        "(https://reflex.dev/docs/state-structure/overview.md)\n\n"
        "## Docs\n\n"
        "### Components\n\n"
        "- [Props](https://reflex.dev/docs/components/props.md)\n"
        "- [Rendering Iterables](https://reflex.dev/docs/components/rendering-iterables.md)\n\n"
        "### State\n\n"
        "- [State Overview](https://reflex.dev/docs/state/overview.md)\n\n"
        "### Platform\n\n"
        "- [Platform Overview](https://reflex.dev/docs/platform.md)\n"
        "- [Connect Data](https://reflex.dev/docs/platform/connect-data.md)\n"
        "- [First Thread](https://reflex.dev/docs/platform/first-thread.md)\n"
        "- [Onboard Your Team](https://reflex.dev/docs/platform/onboard-team.md)\n"
        "- [Prompting Best Practices](https://reflex.dev/docs/ai/overview/best-practices.md)\n"
        "- [Resend Integration](https://reflex.dev/docs/ai/integrations/resend.md)\n"
        "- [Code and Review](https://reflex.dev/docs/ai/features/editor-modes.md)\n\n"
        "### Agent Toolkit\n\n"
        "- [Agent Toolkit](https://reflex.dev/docs/ai/integrations/agent-toolkit.md)\n\n"
        "### MCP\n\n"
        "- [Overview](https://reflex.dev/docs/ai/integrations/mcp-overview.md)\n"
        "- [Installation](https://reflex.dev/docs/ai/integrations/mcp-installation.md)\n\n"
        "### Skills\n\n"
        "- [Skills](https://reflex.dev/docs/ai/integrations/skills.md)\n"
    )


def test_generate_markdown_file_content_adds_agent_directive(monkeypatch, tmp_path):
    """Generated markdown pages advertise the docs index and markdown access."""
    _patch_config(monkeypatch, deploy_url="http://localhost:3000")
    source = tmp_path / "overview.md"
    source.write_text(
        "# Overview\n\nBuild full-stack apps in Python.\n",
        encoding="utf-8",
    )

    content = generate_markdown_file_content(
        MarkdownFileEntry(
            url_path=Path("getting-started/overview.md"),
            source_path=source,
            title="Overview",
            section="Getting Started",
        )
    )

    assert content.startswith(
        AGENT_DIRECTIVE.format(base="http://localhost:3000/docs") + "# Overview"
    )


@pytest.mark.parametrize(
    ("deploy_url", "frontend_path", "base"),
    [
        ("https://example.org", "/guide", "https://example.org/guide"),
        ("", "/docs", "https://reflex.dev/docs"),
    ],
)
def test_integration_screenshots_use_public_assets_in_both_exports(
    monkeypatch, tmp_path, deploy_url, frontend_path, base
):
    """Individual and combined Markdown exports load packaged integration images."""
    _patch_config(monkeypatch, deploy_url=deploy_url, frontend_path=frontend_path)
    source = tmp_path / "google.md"
    source.write_text(
        "# Google\n\n![Clients](https://raw.githubusercontent.com/reflex-dev/"
        "integrations-docs/refs/heads/main/images/docs/google_1.webp)\n",
        encoding="utf-8",
    )
    entry = MarkdownFileEntry(
        url_path=Path("ai/integrations/google.md"),
        source_path=source,
        title="Google",
        section="Platform",
    )
    image = f"![Clients]({base}/external/integrations_docs/docs/google_1.webp)\n"
    assert generate_markdown_file_content(entry) == (
        AGENT_DIRECTIVE.format(base=base) + f"# Google\n\n{image}"
    )
    assert generate_llms_full_txt([entry]) == (
        Path("llms-full.txt"),
        f"# Reflex Documentation\nSource: {base}/\n\n"
        "This file stitches together the full Reflex documentation as Markdown "
        "for AI agents and LLM indexing.\n\n"
        "If this file is truncated, find individual Markdown pages in "
        f"[llms.txt]({base}/llms.txt).\n\n"
        "For multi-page apps or apps with substantial state, start with "
        f"[Scaling State]({base}/state-structure/scaling-state.md), then review "
        f"[Project Structure (Advanced)]({base}/advanced-onboarding/code-structure.md) "
        f"and [State Structure]({base}/state-structure/overview.md) before choosing "
        "module and State boundaries.\n\n"
        f"# Google\nSource: {base}/ai/integrations/google.md\n\n"
        f"{image}",
    )


def test_generate_markdown_file_content_appends_component_props_table(
    monkeypatch, tmp_path
):
    """Component docs markdown includes generated API reference props tables."""
    _patch_config(monkeypatch, deploy_url="https://reflex.dev")
    source = tmp_path / "button.md"
    source.write_text(
        "---\n"
        "components:\n"
        "  - rx.button\n"
        "---\n\n"
        "# Button\n\n"
        "Buttons trigger actions.\n",
        encoding="utf-8",
    )

    content = generate_markdown_file_content(
        MarkdownFileEntry(
            url_path=Path("library/forms/button.md"),
            source_path=source,
            title="Button",
            section="Library",
        )
    )

    assert "## API Reference\n\n### rx.button" in content
    assert "#### Props" in content
    assert "#### Event Triggers" in content
    assert (
        "[Read the event triggers reference]"
        "(https://reflex.dev/docs/api-reference/event-triggers.md)." in content
    )
    props_table = content.split("#### Props\n\n", maxsplit=1)[1].split(
        "\n\n", maxsplit=1
    )[0]
    props_rows = props_table.splitlines()
    assert props_rows[0].startswith("| Prop")
    assert "Type" in props_rows[0]
    assert "Default" in props_rows[0]
    assert "Description" in props_rows[0]
    assert props_rows[1] == "| --- | --- | --- | --- |"
    assert "Literal[...]" not in props_table
    # Escaped unions retain the displayed Python type without adding table cells.
    rows = _reference_rows(props_table)
    assert all(len(re.split(r"(?<!\\)\|", row)) == 6 for row in props_rows)
    assert (
        rows["value"]
        == "| `value` | `str \\| int \\| float` | - | Value of the button, used when sending form data. |"
    )
    assert (
        rows["variant"]
        == '| `variant` | `Literal["classic", "solid", "soft", "surface", "outline", "ghost"]` | - | Controls the visual style of the button. |'
    )
    assert not any(row.split("|")[1].strip() == "" for row in props_rows[2:])


def test_generate_dynamic_api_reference_files(monkeypatch):
    """Dynamic API reference pages have generated markdown assets."""
    _patch_config(monkeypatch, deploy_url="https://reflex.dev")

    raw_files = generate_dynamic_api_reference_files()
    files = dict(raw_files)

    assert Path("api-reference/var.md") in files
    assert files[Path("api-reference/var.md")].startswith(
        AGENT_DIRECTIVE.format(base="https://reflex.dev/docs") + "# Var\n\n"
    )
    assert "## Methods" in files[Path("api-reference/var.md")]
    assert "`reflex_base.vars.base.Var`" in files[Path("api-reference/var.md")]
    assert Path("api-reference/var-system.md") not in files

    # Dynamic API markdown files match the existing lowercase page routes.
    assert Path("api-reference/eventhandler.md") in files
    assert files[Path("api-reference/eventhandler.md")].startswith(
        AGENT_DIRECTIVE.format(base="https://reflex.dev/docs") + "# Eventhandler\n\n"
    )
    assert Path("api-reference/event-handler.md") not in files
    assert Path("api-reference/componentstate.md") in files
    assert Path("api-reference/statemanager.md") in files
    assert Path("api-reference/importvar.md") in files

    env_vars = files[Path("api-reference/environment-variables.md")]
    assert env_vars.startswith(
        AGENT_DIRECTIVE.format(base="https://reflex.dev/docs")
        + "# Environment Variables\n\n"
    )
    assert (
        f"`{EnvironmentVariables.__module__}.{EnvironmentVariables.__qualname__}`"
        in env_vars
    )
    assert "`reflex.config.EnvironmentVariables`" not in env_vars

    # Dynamic API-reference pages must land in the llms.txt index.
    _, llms_txt = generate_llms_txt(dynamic_api_reference_index_entries(raw_files))
    assert "### API Reference" in llms_txt
    assert "[Var](https://reflex.dev/docs/api-reference/var.md)" in llms_txt
    assert (
        "[Eventhandler](https://reflex.dev/docs/api-reference/eventhandler.md)"
        in llms_txt
    )


@pytest.mark.parametrize(
    ("segment", "expected"),
    [
        ("url", "URL"),
        ("urls", "URLs"),
        ("ag_grid", "AG Grid"),
        ("deploy-with-github-actions", "Deploy With GitHub Actions"),
        ("deploy-to-gcp", "Deploy To GCP"),
    ],
)
def test_format_title_keeps_acronyms_and_brand_names(segment, expected):
    """llms.txt titles spell acronyms like the breadcrumbs and sidebar."""
    from agent_files._plugin import _format_title

    assert _format_title(segment) == expected


def test_section_for_root_level_markdown_strips_extension():
    """Root-level docs (e.g. the changelog index) get a clean section name."""
    from agent_files._plugin import _section_for_path

    assert _section_for_path(Path("changelog.md")) == "Changelog"
    assert _section_for_path(Path("changelog/reflex-base.md")) == "Changelog"


def test_generate_llms_full_txt_stitches_markdown_docs(monkeypatch, tmp_path):
    """llms-full.txt contains full Markdown page bodies with source URLs."""
    _patch_config(monkeypatch, deploy_url="https://reflex.dev")
    introduction = tmp_path / "introduction.md"
    introduction.write_text(
        "# Introduction\n\nBuild full-stack apps in Python.\n",
        encoding="utf-8",
    )
    props = tmp_path / "props.md"
    props.write_text(
        "# Props\n\nUse props to configure components.\n",
        encoding="utf-8",
    )

    path, content = generate_llms_full_txt(
        [
            MarkdownFileEntry(
                url_path=Path("getting-started/introduction.md"),
                source_path=introduction,
                title="Introduction",
                section="Getting Started",
            ),
            MarkdownFileEntry(
                url_path=Path("components/props.md"),
                source_path=props,
                title="Props",
                section="Components",
            ),
        ],
        [
            (
                MarkdownIndexEntry(
                    url_path=Path("api-reference/eventhandler.md"),
                    title="Eventhandler",
                    section="API Reference",
                ),
                AGENT_DIRECTIVE.format(base="https://reflex.dev/docs")
                + "# Eventhandler\n\n"
                "`reflex_base.event.EventHandler`\n",
            )
        ],
    )

    assert path == Path("llms-full.txt")
    assert content.startswith(
        "# Reflex Documentation\n"
        "Source: https://reflex.dev/docs/\n\n"
        "This file stitches together the full Reflex documentation as Markdown"
    )
    assert "[llms.txt](https://reflex.dev/docs/llms.txt)" in content
    assert (
        "[Scaling State](https://reflex.dev/docs/state-structure/scaling-state.md)"
        in content
    )
    assert (
        "[Project Structure (Advanced)]"
        "(https://reflex.dev/docs/advanced-onboarding/code-structure.md)" in content
    )
    assert (
        "[State Structure](https://reflex.dev/docs/state-structure/overview.md)"
        in content
    )
    assert (
        "# Introduction\n"
        "Source: https://reflex.dev/docs/getting-started/introduction.md\n\n"
        "Build full-stack apps in Python."
    ) in content
    assert (
        "# Props\n"
        "Source: https://reflex.dev/docs/components/props.md\n\n"
        "Use props to configure components."
    ) in content
    assert (
        "# Eventhandler\n"
        "Source: https://reflex.dev/docs/api-reference/eventhandler.md\n\n"
        "`reflex_base.event.EventHandler`"
    ) in content
    assert "For AI agents: the complete documentation index" not in content


def test_markdown_path_for_trailing_slash_url():
    """The trailing-slash variant nests `.md` under the page name."""
    assert markdown_path_for_trailing_slash_url(Path("ai/overview.md")) == Path(
        "ai/overview/.md"
    )
    assert markdown_path_for_trailing_slash_url(Path("api-reference/var.md")) == Path(
        "api-reference/var/.md"
    )


def test_generate_agent_files_emits_trailing_slash_variants():
    """Every markdown asset has a trailing-slash twin with identical content."""
    files = dict(generate_agent_files())

    markdown_paths = [
        path for path in files if path.suffix == ".md" and path.name != ".md"
    ]
    assert markdown_paths, "expected at least one markdown asset"
    assert (
        files[Path("ai/integrations/ai-onboarding.md")]
        == files[Path("ai/integrations/agent-toolkit.md")]
    )

    low = files[Path("library/forms/input/low.md")]
    assert low == files[Path("library/forms/input-ll.md")]
    assert re.findall(r"^### (.+)$", low, re.MULTILINE) == ["rx.input.slot"]
    html = files[Path("library/html/layout.md")]
    assert re.findall(r"^### (.+)$", html, re.MULTILINE) == [
        "rx.el.blockquote",
        "rx.el.del_",
        "rx.el.details",
        "rx.el.dialog",
        "rx.el.html",
        "rx.el.link",
        "rx.el.ol",
        "rx.el.script",
        "rx.el.title",
        "Shared HTML props",
        "Other elements",
    ]
    clipboard = _reference_rows(files[Path("library/other/clipboard.md")])
    assert (
        clipboard["on_paste_event_actions"]
        == "| `on_paste_event_actions` | `dict[str, bool \\| int]` | - | Save the original event actions for the on_paste event. |"
    )

    # Compare each public component page to its own section of the full export.
    full = files[Path("llms-full.txt")]
    index = files[Path("llms.txt")]
    assert isinstance(full, str) and isinstance(index, str)
    urls = {
        urlsplit(url).path: url
        for url in re.findall(r"^- \[.+?\]\((.+?)\)$", index, re.MULTILINE)
    }
    sections = re.split(r"^# [^\n]+\nSource: (.+)\n\n", full, flags=re.MULTILINE)
    by_url = dict(zip(sections[1::2], sections[2::2], strict=True))
    for path in markdown_paths:
        if path.parts[0] != "library" or path.name.endswith("-ll.md"):
            continue
        content = files[path]
        assert isinstance(content, str)
        _, marker, reference = content.rpartition("\n## API Reference\n")
        if marker:
            url = urls[f"/docs/{path.as_posix()}"]
            assert (
                by_url[url].rpartition("\n## API Reference\n")[2].strip()
                == reference.strip()
            ), path

    for path in markdown_paths:
        twin = markdown_path_for_trailing_slash_url(path)
        assert twin in files, f"missing trailing-slash twin for {path}"
        assert files[twin] == files[path], f"content mismatch for {twin}"


def test_agent_directive_only_advertises_static_markdown():
    """Static builds must not promise unsupported content negotiation."""
    from agent_files._plugin import MARKDOWN_DIRECTIVE

    assert "Accept:" not in MARKDOWN_DIRECTIVE
    assert "trailing slash" in MARKDOWN_DIRECTIVE


def test_cloud_cli_markdown_matches_published_commands():
    """CLI Markdown and the agent index must include the rendered command source."""
    from agent_files._plugin import generate_agent_files
    from reflex_docs.pages.docs.cloud_cliref import modules

    files = dict(generate_agent_files())
    for name, source in modules.items():
        path = Path(f"hosting/cli/{name}.md")
        assert path in files
        assert unescape(source).strip() in files[path]
        assert f"/docs/{path}" in files[Path("llms.txt")]


def test_txt_assets_do_not_duplicate_frontend_mount(monkeypatch):
    """TXT files are served beneath the frontend mount exactly once."""
    from agent_files._plugin import AgentFilesPlugin

    _patch_config(monkeypatch, "https://reflex.dev")
    monkeypatch.setattr(
        "agent_files._plugin.generate_agent_files",
        lambda: ((Path("llms.txt"), "index"), (Path("llms-full.txt"), "full")),
    )
    assets = dict(AgentFilesPlugin().get_static_assets())
    assert assets == {
        Path("public/llms.txt"): "index",
        Path("public/llms-full.txt"): "full",
    }


def test_dynamic_api_reference_files_match_the_generated_pages(monkeypatch):
    """The markdown assets mirror the reference pages the docs site builds."""
    _patch_config(monkeypatch, deploy_url="https://reflex.dev")

    from reflex_docs.pages.docs.apiref import pages

    files = dict(generate_dynamic_api_reference_files())
    assert {Path(page.path.strip("/") + ".md") for page in pages} == set(files)


def test_llms_txt_orders_api_reference_like_the_sidebar(monkeypatch):
    """The llms.txt API reference index follows apiref.section_order."""
    _patch_config(monkeypatch, deploy_url="https://reflex.dev")

    from reflex_docs.pages.docs.apiref import section_order

    _, llms_txt = generate_llms_txt([
        MarkdownIndexEntry(
            url_path=Path(f"api-reference/{slug}.md"),
            title=slug,
            section="API Reference",
        )
        for slug in reversed(section_order)
    ])

    assert re.findall(r"api-reference/([\w-]+)\.md\)", llms_txt) == list(section_order)


def _reference_rows(text: str) -> dict[str, str]:
    """Index complete Markdown rows by their first code-formatted cell."""
    return {
        match[1]: line
        for line in text.splitlines()
        if (match := re.match(r"^\| `([^`]+)` \|", line))
    }


def test_data_editor_reference_matches_both_agent_exports(monkeypatch):
    """Preserve the editor's full annotations, boolean props and hidden examples."""
    _patch_config(monkeypatch, deploy_url="https://reflex.dev")
    entry = MarkdownFileEntry(
        url_path=Path("library/tables-and-data-grids/data-editor.md"),
        source_path=Path(__file__).resolve().parents[2]
        / "library/tables-and-data-grids/data_editor.md",
        title="Data Editor",
        section="Library",
    )
    reference = (
        generate_markdown_file_content(entry).split("## API Reference", 1)[1].strip()
    )
    _, full = generate_llms_full_txt([entry])
    assert full.rpartition("\n## API Reference\n")[2].strip() == reference
    rows = _reference_rows(reference)
    assert (
        rows["columns"]
        == "| `columns` | `Sequence[dict[str, Any]]` | - | Column titles and types in display order. For a pandas DataFrame, define the columns explicitly and pass df.values.tolist() as data. |"
    )
    assert (
        rows["rows"]
        == "| `rows` | `int` | `len(data)` | Total number of rows in the grid. |"
    )
    assert (
        rows["data"]
        == "| `data` | `Sequence[Sequence[Any]]` | - | One sequence per row, in column order. |"
    )
    assert (
        rows["on_paste"]
        == "| `on_paste` | `bool` | `False` | Enable pasting from the clipboard. |"
    )
    assert (
        rows["custom_renderers"]
        == "| `custom_renderers` | `Any` | - | Custom cell renderers for the grid. Set extended_cell_types=True to use the bundled renderers instead. |"
    )
    assert (
        rows["on_cell_edited"]
        == "| `on_cell_edited` | `(position, cell)` | Receive the zero-based column and row indexes and the edited cell. Update the corresponding value in state to keep the change. |"
    )
    assert "get_cell_content" not in rows
    assert (
        reference.rpartition("##### `on_cell_edited`\n\n")[2]
        == """```python
@rx.event
def edit_cell(self, position: tuple[int, int], cell: dict):
    column, row = position
    self.data[row][column] = cell["data"]
```"""
    )


def test_select_reference_keeps_defaults_separate_from_usage_notes():
    """The quoted default belongs in the badge and the rest in the description."""
    from agent_files._plugin import _component_from_frontmatter_ref
    from reflex_docs.component_reference import component_reference

    reference = component_reference(
        "rx.select", _component_from_frontmatter_ref("rx.select")
    )
    props = {row.name: row for row in reference.props}
    assert props["placeholder"].default == '""'
    assert (
        props["placeholder"].description
        == 'The text shown in the trigger button when no option has been selected. The placeholder is automatically hidden once `value` or `default_value` is set, so it only appears in the initial empty state. Use placeholders to guide the user toward the right choice (e.g., "Choose a country…" or "Pick a category").'
    )
    assert props["disabled"].default == "False"
    assert (
        props["disabled"].description
        == "When `True`, the user cannot interact with the select. The trigger appears in a muted style and clicking has no effect. Useful for forms where a field shouldn't be editable based on other state, like a confirmation step, a permission-restricted view, or a field that's locked while data is loading. To disable individual options instead of the entire select, use the [low-level Select API](/docs/library/forms/select/low) and set `disabled` on specific `rx.select.item` components."
    )
    assert {event.name: event.label for event in reference.events}[
        "on_change"
    ] == "(str)"


@pytest.mark.parametrize("deploy_url", ["https://reflex.dev", ""])
def test_page_links_are_absolute_and_prefer_markdown(monkeypatch, tmp_path, deploy_url):
    """Agents can follow every link of a page without knowing the site's origin."""
    _patch_config(monkeypatch, deploy_url=deploy_url)
    source = tmp_path / "links.md"
    source.write_text(
        "# Links\n\n"
        "[Scaling](/docs/state-structure/scaling-state/#pick-a-boundary), "
        "[Low](/docs/library/forms/form/low), [XY](/docs/xy/), "
        "[Config](https://reflex.dev/docs/api-reference/config/), "
        "[Pricing](/pricing), [Here](#links), [Mail](mailto:a@example.com), "
        "[Old](/docs/overview/)\n\n"
        '![Shot](/docs/shot.png?v=1 "Title")\n\n'
        "[next]: </docs/xy/>\n\n"
        "`[Code](/docs/xy/)`\n\n"
        "- Item:\n\n  ```md\n  [Fenced](/docs/xy/)\n  ```\n",
        encoding="utf-8",
    )
    entry = MarkdownFileEntry(
        url_path=Path("getting-started/links.md"),
        source_path=source,
        title="Links",
        section="Getting Started",
    )
    assert generate_markdown_file_content(entry) == (
        AGENT_DIRECTIVE.format(base="https://reflex.dev/docs") + "# Links\n\n"
        "[Scaling](https://reflex.dev/docs/state-structure/scaling-state.md"
        "#pick-a-boundary), "
        "[Low](https://reflex.dev/docs/library/forms/form/low.md), "
        "[XY](https://reflex.dev/docs/xy/), "
        "[Config](https://reflex.dev/docs/api-reference/config.md), "
        "[Pricing](https://reflex.dev/pricing), [Here](#links), "
        "[Mail](mailto:a@example.com), "
        "[Old](https://reflex.dev/docs/overview.md)\n\n"
        '![Shot](https://reflex.dev/docs/shot.png?v=1 "Title")\n\n'
        "[next]: <https://reflex.dev/docs/xy/>\n\n"
        "`[Code](/docs/xy/)`\n\n"
        "- Item:\n\n  ```md\n  [Fenced](/docs/xy/)\n  ```\n"
    )


def test_long_changelog_continues_in_linked_files(monkeypatch, tmp_path):
    """A changelog too long for one request says where its older releases are."""
    _patch_config(monkeypatch, deploy_url="https://reflex.dev")
    note = f"- {'x' * 29_990}\n\n"
    source = tmp_path / "CHANGELOG.md"
    source.write_text(
        "".join(f"## v{version} (2026-01-01)\n\n{note}" for version in (4, 3, 2))
        + "## v1 (2025-01-01)\n\n- First.\n",
        encoding="utf-8",
    )
    entry = MarkdownFileEntry(
        url_path=Path("changelog/reflex-base.md"),
        source_path=source,
        title="reflex-base Changelog",
        section="Changelog",
    )
    directive = AGENT_DIRECTIVE.format(base="https://reflex.dev/docs")
    url = "https://reflex.dev/docs/changelog/reflex-base"
    parts = generate_markdown_file_parts(entry)
    assert parts == (
        (
            Path("changelog/reflex-base.md"),
            f"{directive}# reflex-base Changelog\n\n"
            "> This page covers v4. Older releases continue in "
            f"[v3]({url}-older.md), [v2 to v1]({url}-older-2.md).\n\n"
            f"## v4 (2026-01-01)\n\n{note.strip()}\n",
        ),
        (
            Path("changelog/reflex-base-older.md"),
            f"{directive}# reflex-base Changelog: v3\n\n"
            "> This page covers v3. Older releases continue in "
            f"[v2 to v1]({url}-older-2.md). Newer releases are in [v4]({url}.md).\n\n"
            f"## v3 (2026-01-01)\n\n{note.strip()}\n",
        ),
        (
            Path("changelog/reflex-base-older-2.md"),
            f"{directive}# reflex-base Changelog: v2 to v1\n\n"
            "> This page covers v2 to v1. Newer releases are in "
            f"[v4]({url}.md), [v3]({url}-older.md).\n\n"
            f"## v2 (2026-01-01)\n\n{note}## v1 (2025-01-01)\n\n- First.\n",
        ),
    )


def test_upgrade_guide_is_not_a_changelog(monkeypatch, tmp_path):
    """Upgrade guides sit below the changelogs but keep their own title."""
    _patch_config(monkeypatch, deploy_url="https://reflex.dev")
    source = tmp_path / "upgrading.md"
    source.write_text("---\ntitle: Upgrading\n---\n# Upgrading\n\nSteps.\n")
    path = Path("changelog/upgrading/upgrading-to-0-12.md")
    assert generate_markdown_file_parts(
        MarkdownFileEntry(path, source, "Upgrading", "Changelog")
    ) == (
        (
            path,
            AGENT_DIRECTIVE.format(base="https://reflex.dev/docs")
            + "# Upgrading\n\nSteps.\n",
        ),
    )


def test_long_page_drops_the_source_of_running_demos(monkeypatch, tmp_path):
    """A page that is too long keeps every sample that its readers see."""
    _patch_config(monkeypatch, deploy_url="https://reflex.dev")
    source = tmp_path / "tutorial.md"
    entry = MarkdownFileEntry(
        url_path=Path("getting-started/tutorial.md"),
        source_path=source,
        title="Tutorial",
        section="Getting Started",
    )
    directive = AGENT_DIRECTIVE.format(base="https://reflex.dev/docs")
    shown = "```python\nshown()\n```"

    def page(preview: str) -> str:
        source.write_text(
            f"# Tutorial\n\n```python eval\n{preview}\n```\n\n{shown}\n",
            encoding="utf-8",
        )
        return generate_markdown_file_content(entry)

    assert page("preview()") == (
        f"{directive}# Tutorial\n\n**Preview code**\n\n"
        f"```python\npreview()\n```\n\n{shown}\n"
    )
    assert page(f"preview({'x' * 50_000})") == (
        f"{directive}# Tutorial\n\n\n\n{shown}\n"
    )


def test_llms_txt_shortens_summaries_to_stay_readable(monkeypatch):
    """The index keeps every page and trims the summaries as the docs grow."""
    _patch_config(monkeypatch, deploy_url="https://reflex.dev")

    def lines(count: int) -> list[str]:
        _, content = generate_llms_txt([
            MarkdownIndexEntry(
                url_path=Path(f"{section}/page-{index}.md"),
                title=f"Page {index}",
                section="Docs",
                description=(
                    "New in v1. Declare tables in a Reflex app, then run "
                    f"their migrations. Second sentence {index}."
                ),
            )
            for section in ("database", "library")
            for index in range(count)
        ])
        assert len(content) < 50_000
        return content.partition("### Docs\n\n")[2].splitlines()

    url = "https://reflex.dev/docs"
    assert lines(1) == [
        f"- [Page 0]({url}/database/page-0.md): "
        "Declare tables in a Reflex app, then run their migrations",
        f"- [Page 0]({url}/library/page-0.md)",
    ]
    many = lines(350)
    assert len(many) == 700
    assert many[0] == f"- [Page 0]({url}/database/page-0.md): Declare tables…"
    # Links alone can outgrow the limit; every page stays listed.
    monkeypatch.setattr("agent_files._plugin.MAX_LLMS_TXT_CHARS", 0)
    assert lines(1) == [
        f"- [Page 0]({url}/database/page-0.md)",
        f"- [Page 0]({url}/library/page-0.md)",
    ]


def test_generated_files_fit_in_one_agent_request(monkeypatch):
    """No generated page is cut off by a client that reads 50,000 characters."""
    _patch_config(monkeypatch, deploy_url="https://reflex.dev")
    assert {
        path.as_posix(): len(content)
        for path, content in generate_agent_files()
        if path != Path("llms-full.txt") and len(content) > 50_000
    } == {}


def test_class_reference_documents_defaults_and_method_details(monkeypatch):
    """Class pages say what each parameter, result and error means."""
    from agent_files._plugin import generate_class_api_reference_markdown

    _patch_config(monkeypatch, deploy_url="https://reflex.dev")

    @dataclass
    class Cache:
        """A cache.

        Attributes:
            size: The most entries to keep.
            folder: Where entries are stored.
        """

        size: int = 10
        folder: Path = Path("/build/machine")

        def get(self, key: str) -> int:
            """Read an entry.

            Reading keeps it fresh.

            Args:
                key: The entry's
                    name.

            Returns:
                The entry.

            Raises:
                KeyError: If the entry is missing.
            """
            raise KeyError(key)

        def clear(self) -> None:
            """Remove every entry."""

    path = Path("api-reference/cache.md")
    assert generate_class_api_reference_markdown(
        url_path=path, title="Cache", cls=Cache
    ) == (
        path,
        AGENT_DIRECTIVE.format(base="https://reflex.dev/docs") + "# Cache\n\n"
        f"`{Cache.__module__}.{Cache.__qualname__}`\n\nA cache.\n\n"
        f"```python\nfrom {Cache.__module__} import Cache\n```\n\n"
        "## Fields\n\n| Prop | Description |\n| --- | --- |\n"
        "| `size: int = 10` | The most entries to keep. |\n"
        "| `folder: Path` | Where entries are stored. |\n\n"
        "## Methods\n\n| Signature | Description |\n| --- | --- |\n"
        "| `get(key: str) -> int` | Read an entry. |\n"
        "| `clear() -> None` | Remove every entry. |\n\n"
        "### get\n\n```python\nget(key) -> int\n```\n\nReading keeps it fresh.\n\n"
        "**Parameters**\n\n- `key`: The entry's name.\n\n"
        "**Returns**\n\n- The entry.\n\n"
        "**Raises**\n\n- `KeyError`: If the entry is missing.\n\n"
        "### clear\n\n```python\nclear()\n```\n",
    )


@pytest.mark.parametrize(
    ("preview", "expected"),
    [
        ("", 'rx.spinner(\n    "Preview",\n    size="3",\n    loading=True,\n)'),
        (
            "lambda **props: rx.hstack(\n"
            "    rx.spinner(**props),\n"
            '    rx.text("Loading", **props),\n'
            ")",
            "rx.hstack(\n"
            "    rx.spinner(\n"
            '        size="3",\n'
            "        loading=True,\n"
            "    ),\n"
            "    rx.text(\n"
            '        "Loading",\n'
            '        size="3",\n'
            "        loading=True,\n"
            "    ),\n"
            ")",
        ),
    ],
)
def test_component_markdown_includes_the_preview_code(tmp_path, preview, expected):
    """The Markdown has the sample that the page writes under its preview."""
    from agent_files._plugin import _component_api_reference_markdown

    frontmatter = "components:\n  - rx.spinner\n"
    if preview:
        frontmatter += "\nSpinner: |\n" + textwrap.indent(preview, "  ") + "\n"
    source = tmp_path / "spinner.md"
    source.write_text(f"---\n{frontmatter}---\n\n# Spinner\n", encoding="utf-8")

    reference = _component_api_reference_markdown(source)
    before_props = reference.partition("#### Props")[0]
    sample = before_props.partition("```python\n")[2].partition("\n```")[0]
    assert sample == expected
