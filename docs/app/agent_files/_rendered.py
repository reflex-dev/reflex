"""Export navigation and generated page content from prerendered HTML."""

from __future__ import annotations

import re
import textwrap
from dataclasses import dataclass, field
from html.parser import HTMLParser
from itertools import pairwise
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}
_SITE_WIDGETS = re.compile(
    r"^(?:\*\*Example setup\*\*\n+)?(?P<ticks>`{3,})python\n(?:(?!(?P=ticks)).)*?"
    r"^from reflex_docs\.\S+ import (?P<names>\([^)]*\)|[^\n]*)\n(?:(?!(?P=ticks)).)*?(?P=ticks)\n+",
    re.MULTILINE | re.DOTALL,
)
# A code sample, whose comments can look like headings, or a heading.
_SAMPLE_OR_HEADING = re.compile(
    r"^(?:[ \t>]|[-*+][ \t]|\d+[.)][ \t])*(?P<fence>`{3,}|~{3,})[^\n]*\n(?:.*?^[ \t>]*(?P=fence)[`~]*[ \t]*$|.*\Z)"
    r"|^(?P<level>#{1,6}) +(?P<title>[^\n]*)",
    re.MULTILINE | re.DOTALL,
)
SKIP_TAGS = {"script", "style", "nav", "footer", "button", "svg", "form"}


@dataclass
class Element:
    """A small HTML tree retaining semantic elements and text."""

    tag: str
    attrs: dict[str, str | None] = field(default_factory=dict)
    children: list[Element | str] = field(default_factory=list)

    def find_all(self, tag: str) -> list[Element]:
        """Return descendants matching a tag in document order."""
        return ([self] if self.tag == tag else []) + [
            node
            for child in self.children
            if isinstance(child, Element)
            for node in child.find_all(tag)
        ]

    def text(self) -> str:
        """Return plain text without losing whitespace inside code."""
        return "".join(
            child if isinstance(child, str) else child.text() for child in self.children
        )


class Document(HTMLParser):
    """Parse prerendered HTML without executing scripts or loading resources."""

    def __init__(self, html: str):
        super().__init__(convert_charrefs=True)
        self.root = Element("document")
        self.stack = [self.root]
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        """Append an element and track non-void parents."""
        element = Element(tag, dict(attrs))
        self.stack[-1].children.append(element)
        if tag not in VOID_TAGS:
            self.stack.append(element)

    def handle_endtag(self, tag):
        """Close the nearest matching parent."""
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        """Preserve text for conversion."""
        self.stack[-1].children.append(data)


def _link_markdown(node: Element, content: str, destination: str, page_url: str) -> str:
    """Convert a link, whose content is already Markdown, to Markdown."""
    headings = [
        heading for level in range(1, 7) for heading in node.find_all(f"h{level}")
    ]
    if headings:
        # Keep heading permalink wrappers and linked workflow cards readable.
        if destination.split("#")[0] == page_url and "#" in destination:
            return content
        label = node.attrs.get("aria-label") or headings[0].text().strip()
        return f"{content}\n\n[{label}]({destination})\n\n"
    label = " ".join(content.split()) or node.attrs.get("aria-label")
    link = f"[{label}]({destination})" if label else ""
    return f"\n\n{link}\n\n" if "\n" in content else link + " "


def _table_markdown(node: Element, page_url: str) -> str:
    """Convert a table to Markdown, padding its short rows."""
    rows = [
        [
            " ".join(to_markdown(cell, page_url).split()).replace("|", r"\|")
            for cell in row.children
            if isinstance(cell, Element) and cell.tag in {"th", "td"}
        ]
        for row in node.find_all("tr")
    ]
    rows = [row for row in rows if row]
    if not rows:
        return ""
    width = max(map(len, rows))
    rows = [row + [""] * (width - len(row)) for row in rows]
    lines = ["| " + " | ".join(row) + " |" for row in rows]
    lines.insert(1, "| " + " | ".join(["---"] * width) + " |")
    return "\n\n" + "\n".join(lines) + "\n\n"


def to_markdown(node: Element | str, page_url: str) -> str:
    """Convert semantic HTML to Markdown, retaining code, tables and destinations."""
    if isinstance(node, str):
        return re.sub(r"\s+", " ", node)
    if (
        (node.tag in SKIP_TAGS and node.attrs.get("data-docs-export") != "true")
        or node.attrs.get("aria-hidden") == "true"
        or "hidden" in node.attrs
        or node.attrs.get("data-slot") == "avatar"
    ):
        return ""
    if "sr-only" in (node.attrs.get("class") or "").split():
        return ""
    if command := node.attrs.get("data-command"):
        return f"\n\n```bash\n{command}\n```\n\n"
    if node.tag == "pre":
        code = node.text().strip("\n")
        fence = "`" * max(
            3, max((len(run) + 1 for run in re.findall(r"`+", code)), default=0)
        )
        return f"\n\n{fence}\n{code}\n{fence}\n\n"
    content = ""
    previous = None
    for child in node.children:
        rendered = to_markdown(child, page_url)
        # Adjacent labels are spaced by CSS, which the text does not carry.
        if (
            isinstance(child, Element)
            and isinstance(previous, Element)
            and child.tag == previous.tag == "span"
            and node.tag != "code"
            and (content[-1:].isalnum() or content.endswith(("?", "!", ".")))
            and rendered[:1].isalnum()
        ):
            content += " "
        content += rendered
        previous = child
    if node.tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
        return f"\n\n{'#' * int(node.tag[1])} {content.strip()}\n\n"
    if node.tag == "a" and (href := node.attrs.get("href")):
        return _link_markdown(node, content, urljoin(page_url, href), page_url)
    if node.tag == "img" and (src := node.attrs.get("src")):
        alt = node.attrs.get("alt") or ""
        return (
            f"![{alt}]({urljoin(page_url, src)})"
            if alt and not alt.startswith("Image preview of")
            else ""
        )
    if node.tag == "code":
        delimiter = "`" * max(
            1, max((len(run) + 1 for run in re.findall(r"`+", content)), default=0)
        )
        return f"{delimiter}{content}{delimiter}"
    if node.tag == "li":
        # Blocks after the first line stay in the item only when indented.
        return f"\n- {textwrap.indent(content.strip(), '  ').lstrip()}\n"
    if node.tag == "nav" and (label := node.attrs.get("aria-label")):
        # Without its landmark, the links would belong to the heading before it.
        return f"\n\n## {label}\n\n{content.strip()}\n\n"
    if node.tag == "br":
        return "\n"
    if node.tag == "table":
        return _table_markdown(node, page_url)
    if node.tag in {"p", "div", "section", "article", "main", "ul", "ol", "blockquote"}:
        return f"\n\n{content.strip()}\n\n" if content.strip() else ""
    return content


def rendered_content(html: str, page_url: str) -> tuple[str, str]:
    """Extract the page answer while excluding shared navigation and controls."""
    document = Document(html).root
    roots = document.find_all("article") or document.find_all("main")
    if not roots or not (headings := roots[0].find_all("h1")):
        raise ValueError(f"Missing main content or heading: {page_url}")
    # A link ends in a space, in case the next element touches it.
    content = re.sub(
        r"(\]\([^)\s]+\)) +(?=[\s.,;:)|]|$)", r"\1", to_markdown(roots[0], page_url)
    )
    return headings[0].text().strip(), re.sub(r"\n{3,}", "\n\n", content).strip() + "\n"


def _headings(source: str) -> list[re.Match[str]]:
    """Find the headings of a document outside its code samples.

    Args:
        source: The Markdown.

    Returns:
        A match for each heading, with its level and title.
    """
    return [match for match in _SAMPLE_OR_HEADING.finditer(source) if match["level"]]


def fill_site_widgets(source: str, html: str, page_url: str) -> str:
    """Replace the code of a docs-app widget with what the widget displays.

    Args:
        source: The page's generated Markdown.
        html: The prerendered page.
        page_url: The public URL of the page.

    Returns:
        The Markdown with each section that calls a widget taken from the page.
    """
    setup = _SITE_WIDGETS.search(source)
    if not setup:
        return source
    names = re.findall(r"\w+", setup["names"])
    rendered = rendered_content(html, page_url)[1]
    shown = _headings(rendered)
    source = source[: setup.start()] + source[setup.end() :]
    starts = [match.start() for match in _headings(source)]
    sections = [source[start:end] for start, end in pairwise([0, *starts, len(source)])]
    for index, section in enumerate(sections):
        if not any(f"{name}(" in section for name in names):
            continue
        heading = section.partition("\n")[0].rstrip()
        found = next((i for i, match in enumerate(shown) if match[0] == heading), None)
        if found is None:
            msg = f"Missing the section that shows a site widget: {heading}"
            raise ValueError(msg)
        level = len(shown[found]["level"])
        following = "".join(sections[index + 1 : index + 2]).partition("\n")[0]
        end = next(
            (
                match.start()
                for match in shown[found + 1 :]
                if len(match["level"]) <= level or match[0] == following.rstrip()
            ),
            len(rendered),
        )
        body = rendered[shown[found].end() : end]
        sections[index] = f"{heading}\n\n{body.strip()}\n\n"
    return "".join(sections)


def export_rendered_pages(static_dir: Path, frontend_path: str) -> None:
    """Complete canonical-page exports and discovery files after prerendering."""
    from agent_files._plugin import (
        MARKDOWN_DIRECTIVE_PREFIX,
        MarkdownIndexEntry,
        _extract_markdown_title,
        _markdown_directive,
        _section_for_path,
        _strip_markdown_directive,
        generate_llms_full_txt,
        generate_llms_txt,
        link_markdown_pages,
        markdown_path_for_trailing_slash_url,
    )

    base = static_dir / frontend_path.strip("/")
    sitemap = static_dir / "sitemap.xml"
    if not sitemap.exists():
        sitemap = base / "sitemap.xml"
    pages = {}
    for loc in ElementTree.parse(sitemap).iter():
        if loc.tag.endswith("loc") and loc.text:
            relative = urlsplit(loc.text).path.removeprefix(frontend_path).strip("/")
            pages[Path(f"{relative or 'index'}.md")] = (relative, loc.text)
    # Includes pages that have Markdown but stay out of the sitemap.
    markdown_paths = pages.keys() | {
        file.relative_to(base) for file in base.rglob("*.md") if file.name != ".md"
    }
    entries = []
    full_entries = []
    for path, (relative, url) in pages.items():
        html = (base / relative / "index.html").read_text()
        target = base / path
        existing = target.read_text() if target.exists() else ""
        # Eval-only source files expose a rendering function, not their answer.
        prose = re.sub(
            r"^```python (?:exec|eval)[^\n]*\n.*?^```\s*$",
            "",
            existing,
            flags=re.MULTILINE | re.DOTALL,
        )
        prose = re.sub(
            rf"^{re.escape(MARKDOWN_DIRECTIVE_PREFIX)}.*$",
            "",
            prose,
            flags=re.MULTILINE,
        ).strip()
        prose = re.sub(
            r"\A---\s*\n.*?\n---(?:\n|$)",
            "",
            prose,
            count=1,
            flags=re.DOTALL,
        ).strip()
        title = None
        if not prose:
            title, content = rendered_content(html, url)
            existing = f"{_markdown_directive()}\n\n{content}"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(existing)
        if title is None:
            title = _extract_markdown_title(existing)
            if not title:
                # Package changelogs start with version headings in the source.
                title = Document(html).root.find_all("h1")[0].text().strip()
                body = _strip_markdown_directive(existing)
                existing = f"{_markdown_directive()}\n\n# {title}\n\n{body}\n"
                target.write_text(existing)
        linked = link_markdown_pages(
            fill_site_widgets(existing, html, url), markdown_paths
        )
        if linked != existing:
            existing = linked
            target.write_text(existing)
        twin = base / markdown_path_for_trailing_slash_url(path)
        twin.parent.mkdir(parents=True, exist_ok=True)
        twin.write_text(existing)
        if path.name == "low.md" and path.parts[0] == "library":
            title += " (low-level)"
        head = Document(html.partition("</head>")[0]).root
        description = next(
            (
                tag.attrs.get("content")
                for tag in head.find_all("meta")
                if tag.attrs.get("name") == "description"
            ),
            None,
        )
        entry = MarkdownIndexEntry(
            path, title, _section_for_path(path), " ".join((description or "").split())
        )
        entries.append(entry)
        full_entries.append((entry, existing))
    for name, content in (
        generate_llms_txt(entries),
        generate_llms_full_txt((), full_entries),
    ):
        (base / name).write_text(content)
