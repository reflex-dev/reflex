"""Check agent-facing guide content independently of the docs renderer."""

import pytest

from agent_files._markdown import readable_markdown


def test_explain_example_before_setup():
    """Keep prose, warnings and code in reading order without site metadata."""
    source = """---
components:
  - rx.button
---

```python exec
import reflex as rx
```

# Button

Run an event.

```python demo exec
rx.button("Run")
```

````md alert warning
# Avoid duplicate events

```python
rx.button("Save")
```
````

```md faq
# Can I disable it?

Yes.
```"""
    assert (
        readable_markdown(source)
        == """# Button

Run an event.

**Example setup**

```python
import reflex as rx
```

```python
rx.button("Run")
```

**Warning** — Avoid duplicate events

```python
rx.button("Save")
```

### Can I disable it?

Yes."""
    )


def test_preserve_literal_directives():
    """A Markdown tutorial can quote a directive without activating it."""
    source = """````markdown
```md alert
# Example
```
````"""
    assert readable_markdown(source) == source


def test_setup_never_splits_a_fenced_example():
    """A comment in a shell snippet is not a section boundary."""
    snippet = "```bash\n## Start here\nuv run reflex run\n```"
    source = f"```python exec\nimport reflex as rx\n```\n\n# Setup\n\n{snippet}"
    assert readable_markdown(source) == (
        f"# Setup\n\n**Example setup**\n\n```python\nimport reflex as rx\n```\n\n{snippet}"
    )


def test_definition_headings_leave_python_comments_intact():
    """A definition block can contain several terms and a nested example."""
    source = """````md definition
# Children

```python
# Literal comment
rx.text("Hello")
```

# Props
````"""
    assert (
        readable_markdown(source)
        == """### Children

```python
# Literal comment
rx.text("Hello")
```

### Props"""
    )


def test_notest_preserves_preview_label():
    """The browser coverage flag must not affect exported preview code."""
    source = "# Preview\n\n```python eval notest\npreview()\n```"
    expected = "# Preview\n\n**Preview code**\n\n```python\npreview()\n```"
    assert readable_markdown(source) == expected


def test_notest_preserves_render_helper_page():
    """Keep helper-only pages identifiable for post-build rendering."""
    source = (
        "```python exec\nimport demo\n```\n\n```python eval notest\ndemo.page()\n```"
    )
    assert readable_markdown(source) == source


def test_faq_schema_markers_are_not_published():
    """The comments that delimit structured data mean nothing in Markdown."""
    source = (
        "# Page\n\n<!-- faqs-start -->\n<!-- faqs-visible -->\n\n## FAQ\n\nYes.\n\n"
        "<!-- faqs-end -->\n"
    )
    assert readable_markdown(source) == "# Page\n\n## FAQ\n\nYes."


@pytest.mark.parametrize("fence", ["```", "~~~"])
def test_faq_schema_markers_stay_in_code_samples(fence: str):
    """A sample that shows the markers is exported as written."""
    source = f"# Page\n\n{fence}html\n<!-- faqs-start -->\n<p>Hi</p>\n{fence}"
    assert readable_markdown(source) == source
