"""Tests for the shared documentation Markdown renderer."""

from pathlib import Path

import pytest
from reflex_base.components.component import BaseComponent
from reflex_docgen.markdown import parse_document
from reflex_site_shared.components.blocks.demo import DeferredDemo, docdemobox
from reflex_site_shared.docs.markdown import (
    DEMO_TEST_ATTR,
    get_docgen_toc,
    get_markdown_toc,
    iter_doc_demos,
    render_docgen_document,
    render_inline_markdown,
    render_markdown,
    render_markdown_with_toc,
    strip_doc_tests,
)

import reflex as rx


def test_render_markdown_executes_demo_block() -> None:
    """Executable demos should render through the shared docgen pipeline."""
    component = render_markdown(
        """```python demo exec
import reflex as rx

def example():
    return rx.text("Shared live example")
```""",
        virtual_filepath="tests/shared-live-example.md",
    )

    assert isinstance(component, rx.Component)
    assert "Shared live example" in str(component)


_DEFERRED_DEMO = """```python demo exec defer
import reflex as rx

def example():
    return rx.text("Activated preview")
```"""


def _deferred_previews(
    component: BaseComponent,
) -> list[DeferredDemo]:
    """Collect the deferred previews in a rendered component tree.

    Args:
        component: The rendered component tree.

    Returns:
        The deferred previews, in no particular order.
    """
    pending = [component]
    previews = []
    while pending:
        child = pending.pop()
        if isinstance(child, DeferredDemo):
            previews.append(child)
        pending.extend(child.children)
    return previews


def test_deferred_demo_preserves_code_and_gates_preview() -> None:
    """Automatic loading must gate the live preview without hiding its code."""
    component = render_markdown(
        _DEFERRED_DEMO, virtual_filepath="tests/deferred-demo.md"
    )
    previews = _deferred_previews(component)

    assert len(previews) == 1
    assert "Activated preview" in str(previews[0])
    assert "rx.text" in str(component)


def test_deferred_demo_id_is_stable_and_unique_per_fence() -> None:
    """Each fence keeps its id across renders, even beside an identical fence."""

    def demo_props(path: str) -> list[str]:
        previews = _deferred_previews(
            render_markdown(
                f"{_DEFERRED_DEMO}\n\n{_DEFERRED_DEMO}", virtual_filepath=path
            )
        )
        return sorted(str(preview.render()["props"]) for preview in previews)

    first, second = demo_props("tests/a.md")
    assert first != second
    assert demo_props("tests/a.md") == [first, second]
    assert set(demo_props("tests/b.md")).isdisjoint({first, second})


def test_render_markdown_covers_core_blocks_and_spans() -> None:
    """Render every core block type with inline span formatting."""
    component = render_markdown(
        """# Top Title

## Section

### Subsection

#### Detail

A paragraph with **bold**, *italic*, ~~struck~~, `inline_code`,
[a link](/docs/target/), and ![alt](/image.png).

- first item
- item with `code` and [link](/somewhere/)

1. ordered one
2. ordered two

> A quoted insight.

| Name | Value |
| ---- | ----- |
| mode | `fast` |

---

```bash
echo "plain code block"
```
""",
        virtual_filepath="tests/kitchen-sink.md",
    )
    rendered = str(component)

    assert "Top Title" in rendered
    assert "Subsection" in rendered
    assert "Detail" in rendered
    assert "inline_code" in rendered
    assert "/docs/target/" in rendered
    assert "first item" in rendered
    assert "ordered two" in rendered
    assert "A quoted insight." in rendered
    assert "mode" in rendered
    assert "plain code block" in rendered


def test_render_markdown_renders_alert_directives() -> None:
    """Render collapsible, title-only, and text-only alert variants."""
    collapsible = str(
        render_markdown(
            "```md alert warning\n# Watch out\n\nDetails inside.\n```\n",
            virtual_filepath="tests/alert-collapsible.md",
        )
    )
    text_only = str(
        render_markdown(
            "```md alert\nJust a note.\n```\n",
            virtual_filepath="tests/alert-text.md",
        )
    )
    title_only = str(
        render_markdown(
            "```md alert success\n# All good\n```\n",
            virtual_filepath="tests/alert-title.md",
        )
    )

    assert "Watch out" in collapsible
    assert "Details inside." in collapsible
    assert "Just a note." in text_only
    assert "All good" in title_only


def test_collapsible_alert_title_is_not_a_heading() -> None:
    """A callout title must not add a level to the page's heading outline."""
    document = render_markdown(
        "```md alert warning\n# Watch out\n\nDetails inside.\n```\n"
    )
    item = document.children[0].children[0].children[0]
    header = item.children[0]

    assert header.tag == "Header"
    assert "asChild:true" in header.render()["props"]
    assert [(type(child).__name__, child.tag) for child in header.children] == [
        ("Div", "div")
    ]
    assert [child.tag for child in header.children[0].children] == ["Trigger"]


def test_list_item_keeps_nested_blocks_inside_it() -> None:
    """A list may only have items as children, so nested lists live in an item."""
    document = render_markdown("- Plain\n- Parent\n  - Child\n")
    items = document.children[0].children
    text, block = items[1].children
    nested = block.children[0]

    assert len(items) == 2
    assert items[1].tag == "li"
    assert (str(text), block.tag) == ('"Parent"', "div")
    assert nested.tag == "ul"
    assert len(nested.children) == 1


def test_title_only_alert_wraps_unbroken_inline_code() -> None:
    """Title-only warnings must wrap long identifiers without an accordion trigger."""
    identifier = "rx.context_menu.an_extremely_long_unbroken_component_identifier"
    document = render_markdown(f"```md alert warning\n# `{identifier}`\n```\n")
    title = document.children[0].children[0].children[1]

    assert isinstance(title, rx.Component)
    assert identifier in str(title)
    assert str(title.style.get("overflowWrap")) == '"anywhere"'


def test_render_markdown_renders_video_quote_and_tabs_directives() -> None:
    """Render the video, quote, and tabs directive shapes."""
    video = str(
        render_markdown(
            "```md video https://example.com/demo.mp4\n# Watch the demo\n```\n",
            virtual_filepath="tests/video.md",
        )
    )
    quote = str(
        render_markdown(
            "```md quote\n- name: Jane\n- role: CEO\nReflex is great.\n```\n",
            virtual_filepath="tests/quote.md",
        )
    )
    tabs = str(
        render_markdown(
            "```md tabs\n## First\n\nFirst body.\n\n## Second\n\nSecond body.\n```\n",
            virtual_filepath="tests/tabs.md",
        )
    )

    assert "https://example.com/demo.mp4" in video
    assert "Watch the demo" in video
    assert "Jane" in quote
    assert "CEO" in quote
    assert "Reflex is great." in quote
    assert "First body." in tabs
    assert "Second body." in tabs


def test_render_markdown_renders_definition_and_section_directives() -> None:
    """Render definition grids and section columns split by headings."""
    definition = str(
        render_markdown(
            "```md definition\n## Term\n\nMeaning.\n```\n",
            virtual_filepath="tests/definition.md",
        )
    )
    section = str(
        render_markdown(
            "```md section\n## Part One\n\nBody one.\n\n## Part Two\n\nBody two.\n```\n",
            virtual_filepath="tests/section.md",
        )
    )
    unknown = str(
        render_markdown(
            "```md mystery\nFallback content.\n```\n",
            virtual_filepath="tests/unknown-directive.md",
        )
    )

    assert "Term" in definition
    assert "Meaning." in definition
    assert "Part One" in section
    assert "Body two." in section
    assert "Fallback content." in unknown


def test_render_markdown_evaluates_exec_and_eval_blocks() -> None:
    """Populate the shared env with exec blocks and evaluate expressions."""
    component = render_markdown(
        """```python exec
import reflex as rx

def eval_target():
    return rx.text("Evaluated output")
```

```python eval
eval_target()
```

```python demo-only exec
import reflex as rx

def demo_only_example():
    return rx.text("Demo only output")
```""",
        virtual_filepath="tests/exec-eval.md",
    )
    rendered = str(component)

    assert "Evaluated output" in rendered
    assert "Demo only output" in rendered


def test_render_markdown_dedent_kwarg_controls_whitespace_normalization() -> None:
    """Allow callers to opt out of dedenting already formatted markdown."""
    source = """        ```python exec
        import reflex as rx

        def answer_component():
            return rx.text(str(6 * 7))
        ```

        ```python eval
        answer_component()
        ```
"""

    dedented = str(render_markdown(source, virtual_filepath="tests/dedent-true.md"))
    not_dedented = str(
        render_markdown(
            source,
            virtual_filepath="tests/dedent-false.md",
            dedent=False,
        )
    )

    assert "42" in dedented
    assert "42" not in not_dedented


def test_toc_helpers_extract_heading_levels() -> None:
    """Extract heading levels and labels from Markdown source."""
    source = "# One\n\n## Two\n\nBody text.\n\n### Three\n"

    assert get_markdown_toc(source) == [(1, "One"), (2, "Two"), (3, "Three")]

    toc, body = render_markdown_with_toc(source)
    assert toc == [(1, "One"), (2, "Two"), (3, "Three")]
    assert "Body text." in str(body)


def test_render_inline_markdown_handles_inline_and_block_content() -> None:
    """Keep short prop descriptions inline and fall back for block content."""
    assert isinstance(render_inline_markdown(""), rx.Fragment)

    inline = render_inline_markdown("Use `mode` or [docs](/docs/).")
    assert "mode" in str(inline)
    assert "/docs/" in str(inline)

    block = str(render_inline_markdown("# Heading\n\nParagraph."))
    assert "Heading" in block
    assert "Paragraph." in block


def test_render_inline_markdown_keeps_style_across_paragraphs() -> None:
    """Every paragraph of a multi-paragraph description keeps the given style."""
    rendered = render_inline_markdown("First.\n\nSecond.", class_name="small")
    assert str(rendered) == str(
        rx.el.div(
            rx.text("First.", class_name="small"),
            rx.text("Second.", class_name="small"),
            class_name="flex flex-col gap-2",
        )
    )


def _anchors(component: rx.Component):
    """Yield every anchor in a rendered tree.

    Args:
        component: The rendered component.

    Yields:
        Each ``a`` component, which renders only its own children.
    """
    if getattr(component, "tag", None) == "a":
        yield component
    for child in getattr(component, "children", ()):
        yield from _anchors(child)


@pytest.mark.parametrize(
    ("source", "markup"),
    [
        (
            "Pass [`run_workflows`](/docs/workers/) here.",
            ["jsx(CodeComp", 'text:"run_workflows"'],
        ),
        (
            "See [the **worker** guide](/docs/workers/) first.",
            ['"the "', 'jsx("strong",{},"worker")', '" guide"'],
        ),
        (
            "Use [`start` and `run`](/docs/workers/) instead.",
            ['text:"start"', '" and "', 'text:"run"'],
        ),
    ],
)
@pytest.mark.parametrize("render", [render_markdown, render_inline_markdown])
def test_link_text_keeps_its_inline_markup(
    render, source: str, markup: list[str]
) -> None:
    """A link whose text is code or emphasis renders that markup inside the link."""
    [link] = _anchors(render(source))
    rendered = str(link)
    for fragment in markup:
        assert fragment in rendered


@pytest.mark.parametrize("level", [1, 2, 3, 4])
def test_heading_keeps_inline_code_and_its_plain_anchor(level: int) -> None:
    """A heading shows its code as code, and its anchor is the plain text's."""
    marks = "#" * level
    rendered = str(render_markdown(f"{marks} Using `rx.cond` here"))
    assert f'as:"h{level}"' in rendered
    assert 'text:"rx.cond"' in rendered
    assert 'slugifyMixedTextHastNode("Using rx.cond here")' in rendered
    # A plain heading compiles exactly as it did.
    plain = str(render_markdown(f"{marks} Using rx.cond here"))
    assert 'text:"Using rx.cond here"' in plain


def test_heading_shows_a_link_as_text_inside_its_own_anchor() -> None:
    """A link in a heading keeps its text and markup but nests no second anchor."""
    heading = render_markdown("## Use [the `match` component](/docs/match/) here")
    rendered = str(heading)
    assert list(_anchors(heading)) == []
    assert 'href:"/docs/match/"' not in rendered
    assert '"the "' in rendered
    assert 'text:"match"' in rendered
    assert 'slugifyMixedTextHastNode("Use the match component here")' in rendered


def test_render_docgen_document_extracts_faq_jsonld(tmp_path: Path) -> None:
    """Strip the FAQ block into JSON-LD and keep it out of the visible body."""
    doc = tmp_path / "faq.md"
    doc.write_text(
        """# FAQ Page

Intro text.

<!-- faqs-start -->

### What is Reflex?

A Python web framework.

### Is it fast?

Yes, quite fast.

<!-- faqs-end -->

Outro text.
""",
        encoding="utf-8",
    )

    body, faq_script = render_docgen_document(doc, doc)

    assert faq_script is not None
    faq_rendered = str(faq_script)
    assert "FAQPage" in faq_rendered
    assert "What is Reflex?" in faq_rendered
    assert "A Python web framework." in faq_rendered

    body_rendered = str(body)
    assert "Intro text." in body_rendered
    assert "What is Reflex?" not in body_rendered

    toc = get_docgen_toc(doc)
    assert (1, "FAQ Page") in toc
    assert all(text != "What is Reflex?" for _, text in toc)


def test_render_docgen_document_without_faq_markers(tmp_path: Path) -> None:
    """Return no JSON-LD script when a document has no FAQ block."""
    doc = tmp_path / "plain.md"
    doc.write_text("# Plain\n\nNo FAQs here.\n", encoding="utf-8")

    body, faq_script = render_docgen_document(doc, doc)

    assert faq_script is None
    assert "No FAQs here." in str(body)


def test_demo_block_reports_source_document_on_errors() -> None:
    """Surface the failing document path when a demo block raises."""
    with pytest.raises(NameError) as error:
        render_markdown(
            "```python demo\nundefined_component()\n```\n",
            virtual_filepath="tests/broken-demo.md",
        )

    assert "tests/broken-demo.md" in "".join(error.value.__notes__)


_TESTED_DEMOS = """```python exec
import reflex as rx
```

```python demo box
rx.button("Boxed")
```

```python test
def test_boxed(demo):
    pass
```

```python test
def test_boxed_again(demo):
    pass
```

```python eval
rx.text("Evaluated")
```

```python test
def test_evaluated(demo):
    pass
```

```python demo
rx.text("Untested")
```

```python eval notest
rx.box(height="1em")
```

````md alert
# Nested

```python demo
rx.text("Nested")
```

```python test
def test_nested(demo):
    pass
```
````
"""


def _tagged(component: BaseComponent) -> dict[str, rx.Component]:
    """Collect the elements tagged as demos, by demo index.

    Args:
        component: The rendered component tree.

    Returns:
        Each tagged element keyed by its demo index.
    """
    pending = [component]
    tagged = {}
    while pending:
        child = pending.pop()
        if isinstance(child, rx.Component) and DEMO_TEST_ATTR in child.custom_attrs:
            tagged[str(child.custom_attrs[DEMO_TEST_ATTR])] = child
        pending.extend(child.children)
    return tagged


def test_iter_doc_demos_pairs_test_blocks_with_the_demo_above() -> None:
    """Test blocks belong to the preceding demo, also inside directives."""
    demos = list(iter_doc_demos(parse_document(_TESTED_DEMOS).blocks))

    assert [demo.block.content for demo in demos] == [
        'rx.button("Boxed")',
        'rx.text("Evaluated")',
        'rx.text("Untested")',
        'rx.box(height="1em")',
        'rx.text("Nested")',
    ]
    assert [len(demo.tests) for demo in demos] == [2, 1, 0, 0, 1]
    assert [demo.untested for demo in demos] == [False, False, True, False, False]


@pytest.mark.parametrize(
    "prefix",
    [
        "",
        "```python exec\nx = 1\n```\n\n",
        "```python demo\nrx.text('a')\n```\n\ntext\n\n",
    ],
)
def test_iter_doc_demos_rejects_test_blocks_without_a_demo(prefix: str) -> None:
    """A test block must directly follow a block rendering a component."""
    source = prefix + "```python test\ndef test_orphan(demo):\n    pass\n```"
    with pytest.raises(ValueError) as err:
        list(iter_doc_demos(parse_document(source).blocks))
    assert str(err.value) == (
        "A `python test` block must directly follow a `python demo`, "
        "`python demo-only` or `python eval` block:\n"
        "def test_orphan(demo):\n    pass"
    )


def test_iter_doc_demos_rejects_test_blocks_after_a_notest_demo() -> None:
    """A demo flagged notest cannot also have tests."""
    source = (
        "```python eval notest\nrx.text('a')\n```\n\n"
        "```python test\ndef test_a(demo):\n    pass\n```"
    )
    with pytest.raises(ValueError) as err:
        list(iter_doc_demos(parse_document(source).blocks))
    assert str(err.value) == (
        "A `notest` demo block must not be followed by `python test` blocks:\n"
        "rx.text('a')"
    )


def test_demos_are_tagged_by_index_and_tests_not_rendered() -> None:
    """Each demo's own component is wrapped by an element carrying its index."""
    component = render_markdown(_TESTED_DEMOS, virtual_filepath="tests/tested.md")
    tagged = _tagged(component)

    assert sorted(tagged) == ["0", "1", "2", "3", "4"]
    # The wrapper takes no part in layout and holds only what the block renders,
    # not the code tabs of the demo box around it.
    assert {str(wrapper.style["display"]) for wrapper in tagged.values()} == {
        '"contents"'
    }
    assert [
        type(wrapper.children[0]).__name__ for _, wrapper in sorted(tagged.items())
    ] == ["Button", "Text", "Text", "Box", "Text"]
    assert all(len(wrapper.children) == 1 for wrapper in tagged.values())
    # Test blocks render as empty fragments.
    assert [type(child).__name__ for child in component.children] == [
        "Fragment",
        "Box",
        "Fragment",
        "Fragment",
        "Div",
        "Fragment",
        "Box",
        "Div",
        "Box",
    ]
    assert [component.children[i].children for i in (2, 3, 5)] == [[], [], []]


_QUOTED_AND_LISTED_TESTS = """
> ```python demo
> rx.text("Quoted")
> ```
>
> ```python test
> def test_quoted(demo):
>     pass
> ```

- ```python demo
  rx.text("Listed")
  ```

  ```python test
  def test_listed(demo):
      pass
  ```
- Next item
"""


def test_strip_doc_tests_removes_only_test_blocks() -> None:
    """Served markdown keeps demos but drops their tests, also when nested."""
    stripped = strip_doc_tests(_TESTED_DEMOS + _QUOTED_AND_LISTED_TESTS)

    assert stripped == (
        "```python exec\nimport reflex as rx\n```\n\n"
        '```python demo box\nrx.button("Boxed")\n```\n\n\n\n'
        '```python eval\nrx.text("Evaluated")\n```\n\n\n'
        '```python demo\nrx.text("Untested")\n```\n\n'
        '```python eval notest\nrx.box(height="1em")\n```\n\n'
        '````md alert\n# Nested\n\n```python demo\nrx.text("Nested")\n```\n\n````\n'
        '\n> ```python demo\n> rx.text("Quoted")\n> ```\n>\n\n'
        '- ```python demo\n  rx.text("Listed")\n  ```\n\n- Next item\n'
    )


@pytest.mark.parametrize(("opening", "closing"), [("~~~", "~~~~"), ("```", "````")])
def test_strip_doc_tests_accepts_longer_closing_fences(
    opening: str, closing: str
) -> None:
    """Remove tests with either Markdown fence style inside a directive."""
    source = f"`````md alert\n{opening}python test\nassert False\n{closing}\n`````\n"
    assert strip_doc_tests(source) == "`````md alert\n`````\n"


@pytest.mark.parametrize("language", ["text", "python", "md", ""])
def test_strip_doc_tests_preserves_literal_examples(language: str) -> None:
    """Ordinary code blocks can document the test syntax."""
    source = f"````{language}\n```python test\nassert False\n```\n````\n"
    assert strip_doc_tests(source) == source


_DEMO = """```python demo
rx.text("Example")
```"""


@pytest.mark.parametrize(
    ("source", "grouped"),
    [
        (f"## Title\n\n{_DEMO}", [2]),
        (f"### Title\n\nOne.\n\nTwo.\n\n{_DEMO}\n\nAfter.", [4, None]),
        (f"## Title\n\nOne.\n\nTwo.\n\nThree.\n\n{_DEMO}", [None] * 5),
        (f"# Title\n\n{_DEMO}", [None, None]),
        (f"## Title\n\n```python exec hidden\nx = 1\n```\n\n{_DEMO}", [3]),
        (f"## Title\n\n- Item\n\n{_DEMO}", [None] * 3),
        ('## Title\n\n```python demo box\nrx.text("Example")\n```', [None, None]),
        ('## Title\n\n```python demo id=here\nrx.text("Example")\n```', [None, None]),
        ("## Title\n\nText.", [None, None]),
    ],
)
def test_demo_joins_the_heading_that_introduces_it(
    source: str, grouped: list[int | None]
) -> None:
    """A heading, up to two paragraphs and a demo render as one section."""
    text = f"```python exec\nimport reflex as rx\n```\n\n{source}"
    _, *blocks = render_markdown(
        text, virtual_filepath="tests/demo-section.md"
    ).children

    assert [
        len(block.children)
        if "docs-demo-section" in str(getattr(block, "class_name", ""))
        else None
        for block in blocks
    ] == grouped


def test_running_demo_is_skipped_by_markdown_comparison_only() -> None:
    """A demo's output is not in the Markdown, but screen readers still need it."""
    hidden = rx.el.div(aria_hidden=True, data_markdown_ignore="")
    preview = docdemobox(rx.text("Hello"))

    assert preview.custom_attrs == {"data-markdown-ignore": ""}
    assert hidden.custom_attrs == {"aria-hidden": True, "data-markdown-ignore": ""}
