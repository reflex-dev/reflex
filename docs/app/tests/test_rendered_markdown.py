"""Regression coverage for canonical-page Markdown exports."""

from types import SimpleNamespace

import pytest

from agent_files import AgentFilesPlugin


@pytest.mark.parametrize("frontmatter", ["", "---\ntitle: Build with AI\n---\n\n"])
def test_post_build_exports_missing_pages_and_preserves_authored_markdown(
    tmp_path, monkeypatch, frontmatter
):
    """Catalog links and answers survive export without replacing authored code."""
    monkeypatch.setattr(
        "agent_files._plugin.get_config",
        lambda: SimpleNamespace(frontend_path="/docs", deploy_url="https://reflex.dev"),
    )
    monkeypatch.setattr(
        "reflex_site_shared.utils.url.get_config",
        lambda: SimpleNamespace(frontend_path="/docs", deploy_url="https://reflex.dev"),
    )
    root = tmp_path / "docs"
    for route, body in {
        "": '<h1>Reflex Docs</h1><p>Choose a workflow.</p><a href="/docs/ai/">Build with AI</a>',
        "ai/": '<h1>Build with AI</h1><h2>Use Reflex Build</h2><p>Recommended workflow.</p><a href="/docs/ai/guide/">Read the guide</a>',
        "ai/guide/": "<h1>Guide</h1><p>Rendered example.</p>",
    }.items():
        page = root / route / "index.html"
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(
            f"<html><head><title>Docs</title><meta name='description' content='Apps &amp; data.'></head><body><nav>Global navigation</nav><main><article>{body}<footer>Copyright</footer></article></main></body></html>"
        )
    authored = '# Guide\n\n```python\nprint("keep original code")\n```\n'
    (root / "ai/guide.md").write_text(authored)
    (root / "ai.md").write_text(
        "> For AI agents: old directive\n\n"
        + frontmatter
        + "```python exec\nfrom example import page\n```\n\n```python eval\npage()\n```\n"
    )
    (tmp_path / "sitemap.xml").write_text(
        "<urlset>"
        + "".join(
            f"<url><loc>https://reflex.dev/docs/{route}</loc></url>"
            for route in ("", "ai/", "ai/guide/")
        )
        + "</urlset>"
    )
    plugin = AgentFilesPlugin()
    plugin.post_build(static_dir=tmp_path)
    assert (root / "index.md").is_file()
    generated = (root / "ai.md").read_text()
    assert "# Build with AI" in generated
    assert "Recommended workflow." in generated
    assert "[Read the guide](https://reflex.dev/docs/ai/guide.md)" in generated
    assert "Global navigation" not in generated and "Copyright" not in generated
    assert "python eval" not in generated and "from example" not in generated
    assert (root / "ai/guide.md").read_text() == authored
    assert "https://reflex.dev/docs/index.md" in (root / "llms.txt").read_text()
    assert [
        line
        for line in (root / "llms.txt").read_text().splitlines()
        if line.startswith("- [Build with AI]")
    ] == ["- [Build with AI](https://reflex.dev/docs/ai.md): Apps & data"]
    combined = (root / "llms-full.txt").read_text()
    assert (
        "Recommended workflow." in combined
        and 'print("keep original code")' in combined
    )
    plugin.post_build(static_dir=tmp_path)
    assert (root / "llms-full.txt").read_text() == combined


def test_rendered_markdown_retains_code_tables_and_links():
    """Fallback exports preserve the answer and handle Markdown delimiters."""
    from agent_files._rendered import rendered_content

    title, content = rendered_content(
        '<main><a href="#reference"><h1>Reference</h1></a><pre><code>def example():\n    return "```"</code></pre>'
        "<table><thead><tr><th>Prop</th><th>Type</th></tr></thead><tbody>"
        "<tr><td><code>color</code></td><td>str | None</td></tr></tbody></table>"
        '<p><a href="/docs/guide/?a=1&amp;b=2#example">Guide</a></p>'
        '<button>Copy</button><span aria-hidden="true">Decoration</span></main>',
        "https://reflex.dev/docs/reference/",
    )
    assert title == "Reference"
    assert content.startswith("# Reference\n")
    assert '````\ndef example():\n    return "```"\n````' in content
    assert "| `color` | str \\| None |" in content
    assert "https://reflex.dev/docs/guide/?a=1&b=2#example" in content
    assert "Copy" not in content and "Decoration" not in content


def test_linked_cards_keep_their_content_and_destination():
    """Heading wrappers and empty overlay links must not discard navigation."""
    from agent_files._rendered import rendered_content

    _, content = rendered_content(
        '<main><h1>Build with AI</h1><a href="/docs/build/" aria-label="Use Build">'
        "<h2>Use Build</h2><p>Recommended workflow.</p></a>"
        '<a href="/docs/agents/" aria-label="Agent Toolkit"></a></main>',
        "https://reflex.dev/docs/ai/",
    )
    assert "## Use Build" in content and "Recommended workflow." in content
    assert "[Use Build](https://reflex.dev/docs/build/)" in content
    assert "[Agent Toolkit](https://reflex.dev/docs/agents/)" in content


def test_starting_points_export_without_global_navigation():
    """Preserve the homepage's task links while skipping global menus."""
    from agent_files._rendered import rendered_content

    assert rendered_content(
        '<main><h1>Docs</h1><nav><a href="/">Home</a></nav>'
        '<nav data-docs-export="true"><h2>Find your next step</h2>'
        '<a href="/docs/platform/connect-data/"><div><span>Connect your data</span>'
        "<p>Upload sample orders.</p></div></a></nav></main>",
        "https://reflex.dev/docs/",
    ) == (
        "Docs",
        "# Docs\n\n## Find your next step\n\n"
        "[Connect your data Upload sample orders.](https://reflex.dev/docs/platform/connect-data/)\n",
    )


def test_adjacent_labels_and_links_are_spaced_like_the_page():
    """Labels that CSS separates stay apart, and punctuation follows a link."""
    from agent_files._rendered import rendered_content

    assert rendered_content(
        "<main><h1>Projects</h1><p><span>Late orders?</span><span>Thread</span></p>"
        '<p>See <a href="/docs/a/">A</a>, then <a href="/docs/b/">B</a>.</p>'
        "<p><code><span>rx</span><span>box</span></code></p></main>",
        "https://reflex.dev/docs/projects/",
    ) == (
        "Projects",
        "# Projects\n\nLate orders? Thread\n\n"
        "See [A](https://reflex.dev/docs/a/), then [B](https://reflex.dev/docs/b/).\n\n"
        "`rxbox`\n",
    )


@pytest.mark.parametrize("fence", ["```", "````"])
def test_site_widgets_show_their_output(fence: str):
    """A section that calls into the docs app exports what the page displays."""
    from agent_files._rendered import fill_site_widgets

    intro = "# Integrations\n\nPick **one**.\n\n"
    faq = "## FAQ\n\nYes, **always**.\n"
    source = (
        f"{intro}## Browse\n\n**Example setup**\n\n{fence}python\nimport reflex as rx\n"
        f"from reflex_docs.gallery import (\n    gallery,\n)\n{fence}\n\n"
        f"**Preview code**\n\n{fence}python\nrx.box(gallery())\n{fence}\n\n{faq}"
    )
    html = (
        "<main><h1>Integrations</h1><p>Pick one.</p><h2>Browse</h2>"
        "<h3>Box</h3><p>Share files.</p><h2>FAQ</h2><p>Yes, always.</p></main>"
    )
    url = "https://reflex.dev/docs/integrations/"
    assert fill_site_widgets(source, html, url) == (
        f"{intro}## Browse\n\n### Box\n\nShare files.\n\n{faq}"
    )
    assert fill_site_widgets(intro + faq, html, url) == intro + faq


def test_controls_that_carry_content_are_exported():
    """A command, a word that opens a dialog and a landmark's name keep their place."""
    from agent_files._rendered import rendered_content

    assert rendered_content(
        "<main><h1>Docs</h1><h2>Python Framework</h2>"
        '<nav aria-label="Quick links" data-docs-export="true">'
        '<a href="/docs/a/">A</a></nav>'
        '<p>Request it <button data-docs-export="true">here</button>.</p>'
        '<div><button data-docs-export="true" data-command="pip install reflex">'
        '<span>pip install reflex</span></button><a href="/docs/b/">B</a></div></main>',
        "https://reflex.dev/docs/",
    ) == (
        "Docs",
        "# Docs\n\n## Python Framework\n\n## Quick links\n\n"
        "[A](https://reflex.dev/docs/a/)\n\nRequest it here.\n\n"
        "```bash\npip install reflex\n```\n\n[B](https://reflex.dev/docs/b/)\n",
    )


def test_list_items_keep_their_blocks():
    """A paragraph after an item's first line is indented, so it stays in the item."""
    from agent_files._rendered import rendered_content

    assert rendered_content(
        "<main><h1>Recipes</h1><ul><li><strong>Portable</strong><p>Easy to copy.</p>"
        "</li><li>Themed</li></ul></main>",
        "https://reflex.dev/docs/recipes/",
    ) == (
        "Recipes",
        "# Recipes\n\n- Portable\n\n  Easy to copy.\n\n- Themed\n",
    )


def test_site_widgets_ignore_headings_in_code_samples():
    """A comment is not a heading, and a widget can sit under the page's title."""
    from agent_files._rendered import fill_site_widgets

    source = (
        "```python\nfrom reflex_docs.gallery import gallery\n```\n\n"
        "# Integrations\n\n```python\n# Show all\ngallery()\n```\n\n## FAQ\n\nYes.\n"
    )
    html = (
        "<main><h1>Integrations</h1><pre># Show all\n# FAQ</pre><p>Box</p>"
        "<h2>FAQ</h2><p>Yes.</p></main>"
    )
    assert fill_site_widgets(source, html, "https://reflex.dev/docs/") == (
        "# Integrations\n\n```\n# Show all\n# FAQ\n```\n\nBox\n\n## FAQ\n\nYes.\n"
    )


def test_samples_can_open_on_a_list_marker():
    """The closing fence of such a sample does not open another one."""
    from agent_files._markdown import absolute_links
    from agent_files._rendered import fill_site_widgets

    # The blank line keeps the sample from also reading as an inline code span.
    sample = "- ```python\n  # Run\n\n  ```\n\n"
    source = (
        f"{sample}# Integrations\n\n```python\nfrom reflex_docs.gallery import gallery\n```\n\n"
        "```python\ngallery()\n```\n\n## FAQ\n\nYes.\n"
    )
    html = "<main><h1>Integrations</h1><p>Box</p><h2>FAQ</h2><p>Yes.</p></main>"
    assert fill_site_widgets(source, html, "https://reflex.dev/docs/") == (
        f"{sample}# Integrations\n\nBox\n\n## FAQ\n\nYes.\n"
    )
    exported = absolute_links(
        f"{sample}[Home](/docs/)\n",
        "https://reflex.dev/docs/a/",
        lambda path: f"https://reflex.dev/docs{path}",
    )
    assert exported == f"{sample}[Home](https://reflex.dev/docs/)\n"


@pytest.mark.parametrize("url", ["https://[cdn]/shot.png", "//[cdn]/shot.png"])
def test_a_malformed_address_is_exported_as_written(url: str):
    """One bad address does not stop the export of every page."""
    from agent_files._markdown import absolute_links

    source = f"![Shot]({url})\n"
    assert absolute_links(source, "https://reflex.dev/docs/a/", str) == source
