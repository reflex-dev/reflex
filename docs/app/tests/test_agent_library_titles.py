"""Library titles in the agent index and full Markdown export."""

from agent_files._plugin import _extract_markdown_title, generate_markdown_file_entries


def test_title_skips_metadata_and_code_comments():
    """Skip both commented metadata and Python examples before the first heading."""
    source = """---
components:
  # - rx.recharts.CartesianAxis
---
```python exec
# setup
```
# Cartesian Grid
"""
    assert _extract_markdown_title(source) == "Cartesian Grid"


def test_library_titles_distinguish_low_level_pages():
    """The two levels share a heading but have separate routes in the index."""
    titles = {
        entry.url_path.as_posix(): entry.title
        for entry in generate_markdown_file_entries()
    }
    assert titles["library/forms/form.md"] == "Form"
    assert titles["library/forms/form/low.md"] == "Form (low-level)"
    assert titles["library/graphing/general/cartesiangrid.md"] == "Cartesian Grid"
