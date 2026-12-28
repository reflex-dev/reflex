"""Asset and example checks for the Platform guides."""

import csv
import re
from datetime import date
from pathlib import Path

import pytest

DOCS = Path(__file__).parents[2]
ASSETS = DOCS / "app/assets/platform-guides"


def test_platform_example_matches_download():
    """Follow the one-day allowance in the first thread using the sample file."""
    example = (DOCS / "platform/first_thread.md").read_text()
    with (ASSETS / "deliveries.csv").open(newline="") as sample:
        orders = list(csv.DictReader(sample))
    assert len(orders) == 4
    expected = []
    for order in orders:
        promised = date.fromisoformat(order["promised_date"])
        if delivered := order["delivered_date"]:
            days = (date.fromisoformat(delivered) - promised).days
            result = "Late" if days > 1 else "On time"
        else:
            result = "Open"
        expected.append((order["order_id"], order["supplier"], result))
    assert (
        re.findall(r"^\| (PO-\d+) \| ([^|]+) \| ([^|]+) \|", example, re.MULTILINE)
        == expected
    )


def test_platform_screenshots_are_packaged():
    """Every referenced screenshot should ship with the site and have alt text."""
    names = set()
    for section in ("ai_builder", "hosting", "platform"):
        for page in (DOCS / section).rglob("*.md"):
            contents = page.read_text()
            for alt, filename in re.findall(
                r"!\[([^\]]*)\]\(/docs/platform-guides/([^/()]+\.png)\)", contents
            ):
                assert alt.strip(), page
                names.add(filename)
    assert names == {image.name for image in ASSETS.glob("*.png")}


def test_guide_export(tmp_path):
    """Keep group labels, prompts and code examples in downloaded Markdown."""
    from agent_files._plugin import (
        MarkdownFileEntry,
        _markdown_directive,
        generate_markdown_file_content,
    )

    path = tmp_path / "guide.md"
    path.write_text("""# Thread

````md guide-tabs Next steps
### Ask
```text prompt copy-only
Continue
```
````

````md guide-code-group Get a generation
```bash
curl example
```
````
""")
    entry = MarkdownFileEntry(Path(path.name), path, "Thread", "Platform")
    assert (
        generate_markdown_file_content(entry)
        == f"""{_markdown_directive()}

# Thread

**Next steps**

### Ask
```text
Continue
```

**Get a generation**

```bash
curl example
```
"""
    )


def test_article_blocks():
    """Render the file card, timeline, detail and link rows an article uses."""
    from reflex_docgen.markdown import parse_document

    from reflex_docs.components.docpage.guides.renderer import GuideTransformer

    source = "\n".join(f"line_{index} = {index}" for index in range(30))
    body = GuideTransformer().transform(
        parse_document(f"""````md guide-code counter.py
```python
{source}
```
````

```md guide-meta
About 5 minutes
```

```md guide-timeline
1. Click
2. Update
```

```md guide-links
[Installation](/docs/getting-started/installation/)

Set up Reflex.

[Basics](/docs/getting-started/basics/)

Learn the parts.
```
""")
    )
    file_card, meta, timeline, links = body.children
    assert (file_card.tag, str(file_card.children[0].children[0].contents)) == (
        "figure",
        '"counter.py"',
    )
    # A whole file is shown in full, however long it is.
    (code,) = file_card.children[1].children
    assert str(code.tag).partition("_")[0] == "PlainCodeBlock"
    assert (meta.tag, str(meta.children[0].children[0].contents)) == (
        "p",
        '"About 5 minutes"',
    )
    assert [child.tag for child in timeline.children] == ["ol"]
    assert re.findall(r'"?(?:href|to)"?:"([^"]+)"', str(links)) == [
        "/getting-started/installation/",
        "/getting-started/basics/",
    ]


def test_code_group_and_api_example():
    """Match the labelled tabs to their panels and check API example order."""
    from reflex_docs.components.docpage.guides import api_example, code_group

    group = code_group(
        ("bash", "Shell", "curl example"),
        ("python", "Python", "get()"),
        label="Get a generation",
    )
    tablist, *panels = group.children
    assert tablist.custom_attrs["aria-label"] == "Get a generation"
    assert [tab.id for tab in tablist.children] == [
        "code-get-a-generation-1",
        "code-get-a-generation-2",
    ]
    assert [str(panel.value) for panel in panels] == [
        str(tab.value) for tab in tablist.children
    ]
    pair = api_example("curl example", "{}")
    assert [
        (
            figure.tag,
            str(figure.children[0].children[0].contents),
            figure.children[1].tag,
        )
        for figure in pair.children
    ] == [("figure", '"Request"', "div"), ("figure", '"Response"', "div")]


@pytest.mark.parametrize("label", ["", "?!"])
def test_invalid_code_group_label(label):
    """Reject labels that would generate anonymous tabs."""
    from reflex_docs.components.docpage.guides import code_group

    with pytest.raises(ValueError) as error:
        code_group(("bash", "Shell", "curl example"), label=label)
    assert str(error.value) == "A code group label must contain a letter or digit"


def test_platform_guide_exports():
    """Keep guide syntax out of plain Markdown, including nested prompt examples."""
    from integrations_docs import DOCS_DIR

    from agent_files._plugin import MarkdownFileEntry, generate_markdown_file_content

    for root in (DOCS / "platform", DOCS / "hosting", DOCS / "ai_builder", DOCS_DIR):
        for path in root.rglob("*.md"):
            source = path.read_text()
            if "md guide-" not in source and "text prompt" not in source:
                continue
            entry = MarkdownFileEntry(Path(path.name), path, path.stem, "Platform")
            body = generate_markdown_file_content(entry)
            assert (
                re.findall(r"^````md guide-.*|^```text prompt.*", body, re.MULTILINE)
                == []
            ), path
            for pattern in (
                r"^### .+",
                r"^```text(?: prompt(?: copy-only)?)?\n([\s\S]*?)\n```$",
            ):
                assert re.findall(pattern, body, re.MULTILINE) == re.findall(
                    pattern, source, re.MULTILINE
                ), path


@pytest.mark.parametrize(
    ("guide", "standalone", "total"),
    [
        ("platform/first_thread.md", 1, 5),
        ("ai_builder/features/planning.md", 0, 1),
        ("ai_builder/features/design_systems.md", 0, 1),
        ("ai_builder/features/workflows.md", 1, 4),
    ],
)
def test_follow_up_prompt_stays_in_the_current_thread(guide, standalone, total):
    """A follow-up should offer Copy without a link to the new thread composer."""
    from reflex_docgen.markdown import parse_document

    from reflex_docs.components.docpage.guides.renderer import GuideTransformer

    source = (DOCS / guide).read_text()
    rendered = GuideTransformer().transform(parse_document(source))

    def actions(node):
        """Read each action in document order, including inactive tab panels."""
        attrs = getattr(node, "custom_attrs", {})
        if "data-prompt-copy" in attrs:
            yield (node.tag, attrs["aria-label"])
        if "data-prompt-open" in attrs:
            yield (node.tag, str(node.to))
        for child in node.children:
            yield from actions(child)

    copy = ("button", "Copy prompt")
    open_thread = ("Link", '"https://build.reflex.dev/builder"')
    assert list(actions(rendered)) == [copy, open_thread] * standalone + [copy] * (
        total - standalone
    )


def test_platform_screenshot_reserves_intrinsic_size():
    """Reserve each PNG's aspect ratio before lazy loading at a capped width."""
    from PIL import Image

    from reflex_docs.components.docpage.platform import platform_screenshot

    for path in ASSETS.glob("*.png"):
        screenshot = platform_screenshot(path.stem, "Example", max_width=528)
        with Image.open(path) as image:
            assert screenshot.custom_attrs == {
                "width": image.width,
                "height": image.height,
            }
        assert str(screenshot.width) == "528"


def test_panel_fragment_destinations():
    """Expose owner slugs so links to nested headings reveal the correct panels."""
    import reflex as rx

    from reflex_docs.components.docpage.guides import accordion, tabs

    items = (
        ("docs", "Docs", rx.el.p("Docs")),
        ("setup", "Setup", rx.el.h4("Preferred setup", id="preferred-setup")),
    )
    tab_panels = tabs(*items, label="Skills").children[1:]
    sections = [item.children[1] for item in accordion(*items).children]
    for panels in (tab_panels, sections):
        assert [panel.custom_attrs["data-guide-panel"] for panel in panels] == [
            "docs",
            "setup",
        ]


def test_tab_headings_follow_the_section_above_the_tabs():
    """Tab titles are not headings, so the ones below them move up a level."""
    from reflex_docgen.markdown import HeadingBlock, TextSpan, parse_document

    from reflex_docs.components.docpage.guides.renderer import GuideTransformer

    transformer = GuideTransformer()
    page = transformer.transform(
        parse_document(
            "````md guide-tabs Tools\n### One\n\n#### Setup\n\nRun it.\n````\n"
        )
    )
    heading = transformer.heading(
        HeadingBlock(level=3, children=(TextSpan(text="Setup"),))
    )
    assert str(heading) in str(page)
