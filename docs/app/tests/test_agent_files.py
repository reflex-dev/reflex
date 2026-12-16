"""Tests for agent-facing static file generation."""

import re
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
    ("deploy_url", "frontend_path", "asset_base"),
    [
        ("https://example.org", "/guide", "https://example.org/guide"),
        ("", "/docs", "https://reflex.dev/docs"),
    ],
)
def test_integration_screenshots_use_public_assets_in_both_exports(
    monkeypatch, tmp_path, deploy_url, frontend_path, asset_base
):
    """Individual and combined Markdown exports load packaged integration images."""
    _patch_config(monkeypatch, deploy_url=deploy_url, frontend_path=frontend_path)
    base = deploy_url + frontend_path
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
    image = f"![Clients]({asset_base}/external/integrations_docs/docs/google_1.webp)\n"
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
        "Base event triggers: https://reflex.dev/docs/api-reference/event-triggers/"
        in content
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
        == '| `variant` | `Literal["classic", "solid", "soft", "surface", "outline", "ghost"]` | - | Variant of button: "solid" \\| "soft" \\| "outline" \\| "ghost". |'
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
        assert source.strip() in files[path]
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
