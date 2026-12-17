"""Check agent-facing guide content independently of the docs renderer."""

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
