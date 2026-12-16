"""Asset and example checks for the Platform guides."""

import csv
import re
from datetime import date
from pathlib import Path

DOCS = Path(__file__).parents[2]
ASSETS = DOCS / "app/assets/platform-guides"


def test_platform_example_matches_download():
    """Follow the one-day allowance in the first thread using the sample file."""
    example = (DOCS / "platform/first_thread.md").read_text()
    with (ASSETS / "deliveries.csv").open(newline="") as sample:
        orders = list(csv.DictReader(sample))
    assert len(orders) == 4
    for order in orders:
        promised = date.fromisoformat(order["promised_date"])
        if delivered := order["delivered_date"]:
            days = (date.fromisoformat(delivered) - promised).days
            result = "Late" if days > 1 else "On time"
        else:
            result = "Open"
        assert f"| {order['order_id']} | {order['supplier']} | {result} |" in example


def test_platform_screenshots_are_packaged():
    """Every referenced screenshot should ship with the site and have alt text."""
    names = set()
    for section in ("ai_builder", "hosting", "platform"):
        for page in (DOCS / section).rglob("*.md"):
            contents = page.read_text()
            names.update(
                re.findall(
                    r"!\[[^\]]+\]\(/docs/platform-guides/([^/()]+\.png)\)", contents
                )
            )
            images = re.findall(r'platform_screenshot\("([^"]+)", "([^"]+)"', contents)
            assert len(images) == contents.count("platform_screenshot("), page
            for name, alt in images:
                assert alt.strip(), page
                names.add(f"{name}.png")
    assert names == {image.name for image in ASSETS.glob("*.png")}


def test_first_thread_markdown_export():
    """All choices and answers should remain readable outside the website."""
    from agent_files._plugin import MarkdownFileEntry, generate_markdown_file_content

    entry = MarkdownFileEntry(
        Path("platform/first-thread.md"),
        DOCS / "platform/first_thread.md",
        "First thread",
        "Platform",
    )
    body = generate_markdown_file_content(entry)
    assert "md guide-" not in body
    assert "```text prompt" not in body
    assert body.count("```text") == 5
    assert "### Schedule an agent" in body
    assert "### Why did the agent count a different order?" in body
    assert "/docs/platform-guides/build.png" in body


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
            assert "md guide-" not in body and "```text prompt" not in body, path
            for example in re.findall(
                r"```text prompt(?: copy-only)?\n(.*?)\n```", source, re.DOTALL
            ):
                assert example in body, path
            for title in re.findall(r"^### .+", source, re.MULTILINE):
                assert title in body, path


def test_follow_up_prompt_stays_in_the_current_thread():
    """A follow-up should offer Copy without a link to the new thread composer."""
    from reflex_docgen.markdown import parse_document

    from reflex_docs.components.docpage.guides.renderer import GuideTransformer

    source = (DOCS / "platform/first_thread.md").read_text()
    rendered = str(GuideTransformer().transform(parse_document(source)))
    assert rendered.count("https://build.reflex.dev/builder") == 1
    assert rendered.count("Copy prompt") == 5
