"""Render shared documentation with the Reflex docgen Markdown pipeline."""

# Transformer overrides inherit their contracts from DocumentTransformer.
# ruff: noqa: D102, D107, DOC201

import dataclasses
import json
import re
import sys
import textwrap
import types
from collections.abc import Iterator
from pathlib import Path
from typing import TypeGuard

from reflex_base.constants.colors import ColorType
from reflex_docgen.markdown import (
    Block,
    CodeBlock,
    DirectiveBlock,
    Document,
    HeadingBlock,
    ListBlock,
    QuoteBlock,
    TableBlock,
    TextBlock,
    ThematicBreakBlock,
    parse_document,
)
from reflex_docgen.markdown._types import (
    BoldSpan,
    CodeSpan,
    FrontMatter,
    ImageSpan,
    ItalicSpan,
    LineBreakSpan,
    LinkSpan,
    ListItem,
    Span,
    StrikethroughSpan,
    TableCell,
    TableRow,
    TextSpan,
)
from reflex_docgen.markdown.transformer import DocumentTransformer

import reflex as rx
from reflex_site_shared.components.blocks.code import code_block
from reflex_site_shared.components.blocks.collapsible import collapsible_box
from reflex_site_shared.components.blocks.demo import (
    DeferredDemo,
    docdemo,
    docdemobox,
    docgraphing,
)
from reflex_site_shared.components.blocks.headings import (
    doc_image,
    h1_comp_xd,
    h2_comp_xd,
    h3_comp_xd,
    h4_comp_xd,
    heading_comp,
)
from reflex_site_shared.components.blocks.typography import (
    DOCS_BODY_CLASS,
    code_comp,
    doclink2,
    list_comp,
    text_comp,
)
from reflex_site_shared.constants import REFLEX_ASSETS_CDN
from reflex_site_shared.integrations import rewrite_integration_doc_images_in_source

# One in-memory module per file — all exec blocks within a doc accumulate
# into the same namespace, so later definitions shadow earlier ones cleanly.
_file_modules: dict[str, types.ModuleType] = {}
_executed_blocks: set[tuple[str, str]] = set()

# Register the parent package so pickle can resolve child modules.
_PARENT_PKG = "_docgen_exec"
if _PARENT_PKG not in sys.modules:
    _pkg = types.ModuleType(_PARENT_PKG)
    _pkg.__path__ = []  # package needs __path__ for submodule imports
    _pkg.__package__ = _PARENT_PKG
    sys.modules[_PARENT_PKG] = _pkg


def _make_module_name(filename: str) -> str:
    """Create a valid Python module name from a filepath."""
    import re

    slug = re.sub(r"[^a-zA-Z0-9]", "_", filename)
    return f"{_PARENT_PKG}.{slug}"


def _last_defined_name(content: str) -> str | None:
    """Return the name of the last top-level definition in *content*.

    Considers functions, async functions, classes, and simple/annotated
    assignments with a value.

    Args:
        content: A string of Python source code.

    Returns:
        The name of the last top-level definition, or None if there are none.
    """
    import ast

    last: str | None = None
    for node in ast.parse(content).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            last = node.name
        elif isinstance(node, ast.Assign):
            target = node.targets[0]
            if isinstance(target, ast.Name):
                last = target.id
        elif (
            isinstance(node, ast.AnnAssign)
            and node.value is not None
            and isinstance(node.target, ast.Name)
        ):
            last = node.target.id
    return last


def _exec_code(content: str, env: dict, filename: str) -> None:
    """Execute a ``python exec`` code block via an in-memory module.

    All exec blocks within the same file share one module so that State
    subclass redefinitions shadow correctly.  When the same block is
    encountered a second time (e.g. the frontend is evaluated twice —
    once for compilation and once on the backend), skip re-execution and
    just populate *env* from the cached module namespace.
    """
    key = (filename, content)
    if key in _executed_blocks:
        env.update(_file_modules[filename].__dict__)
        return

    if filename not in _file_modules:
        mod_name = _make_module_name(filename)
        module = types.ModuleType(mod_name)
        module.__package__ = _PARENT_PKG
        sys.modules[mod_name] = module
        setattr(sys.modules[_PARENT_PKG], mod_name.split(".")[-1], module)
        _file_modules[filename] = module

    module = _file_modules[filename]
    module.__dict__.update(env)

    exec(compile(content, filename or "<docgen-exec>", "exec"), module.__dict__)

    env.update(module.__dict__)
    _executed_blocks.add(key)


def _render_spans(
    spans: tuple[Span, ...], links: bool = True
) -> list[rx.Component | str]:
    """Convert a sequence of spans into a list of Reflex children.

    Args:
        spans: The spans to render.
        links: Whether links render as anchors. Where the spans are already
            inside an anchor, such as a heading's link to itself, a link
            renders as its text instead, since anchors cannot nest.

    Returns:
        The rendered children.
    """
    out: list[rx.Component | str] = []
    for span in spans:
        match span:
            case TextSpan(text=text):
                out.append(text)
            case BoldSpan(children=children):
                out.append(rx.el.strong(*_render_spans(children, links)))
            case ItalicSpan(children=children):
                out.append(rx.el.em(*_render_spans(children, links)))
            case StrikethroughSpan(children=children):
                inner = "".join(
                    c if isinstance(c, str) else ""
                    for c in _render_spans(children, links)
                )
                out.append(rx.text("~" + inner + "~", as_="span"))
            case CodeSpan(code=code):
                out.append(code_comp(text=code))
            case LinkSpan(children=children, target=target):
                if links:
                    out.append(_render_link(children, target))
                else:
                    out.extend(_render_spans(children, links))
            case ImageSpan(src=src):
                out.append(doc_image(src))
            case LineBreakSpan(soft=soft):
                out.append("\n" if soft else rx.el.br())
    return out


def _render_link(children: tuple[Span, ...], target: str) -> rx.Component:
    """Render a link, keeping inline markup such as code inside its text.

    Args:
        children: The spans that make up the link text.
        target: The link destination.

    Returns:
        The link, with plain text kept as a string so plain links render as before.
    """
    parts = _render_spans(children)
    text = (
        "".join(parts)
        if all(isinstance(part, str) for part in parts)
        else rx.fragment(*parts)
    )
    return doclink2(text=text, href=target)


def _spans_to_plaintext(spans: tuple[Span, ...]) -> str:
    """Extract plain text from spans (for headings, etc.)."""
    parts: list[str] = []
    for span in spans:
        match span:
            case TextSpan(text=text):
                parts.append(text)
            case (
                BoldSpan(children=children)
                | ItalicSpan(children=children)
                | StrikethroughSpan(children=children)
                | LinkSpan(children=children)
            ):
                parts.append(_spans_to_plaintext(children))
            case CodeSpan(code=code):
                parts.append(code)
            case _:
                pass
    return "".join(parts)


# Flag marking a ``python test`` block: browser tests for the demo above it.
TEST_FLAG = "test"
# Flag marking a demo block as deliberately untested, e.g. a screenshot or spacer.
NO_TEST_FLAG = "notest"
# DOM attribute holding a demo's index among the demos of its document, on an
# element wrapping the rendered component, so tests can scope a locator to it.
DEMO_TEST_ATTR = "data-docs-demo"
# Drops the bottom margin of a container's last block, also when that block is
# a demo's wrapper, which takes no part in layout.
_LAST_CHILD_FLUSH = (
    f"[&>div>*:last-child]:mb-0 [&>div>[{DEMO_TEST_ATTR}]:last-child>*]:mb-0"
)
# Flags of the python code blocks that render a component a test can target.
_DEMO_FLAGS = frozenset({"demo", "demo-only", "eval"})
# A fenced block, also one indented, quoted (``> ``) or opening a list item.
_FENCED_BLOCK_RE = re.compile(
    r"^(?P<open>(?:[ \t>]|[-*+][ \t]|\d+[.)][ \t])*"
    r"(?P<fence>(?P<marker>[`~])(?P=marker){2,}+)(?P<info>[^\n]*)\n)"
    r"(?P<body>.*?)(?P<close>^[ \t>]*(?P=fence)(?P=marker)*[ \t]*(?:\n|\Z))",
    re.MULTILINE | re.DOTALL,
)


def _tag_demo(comp: rx.Component, index: int | None) -> rx.Component:
    """Wrap a demo's rendered component in an element carrying its index.

    Args:
        comp: The component the demo block renders.
        index: The demo's index among its document's demos, if known.

    Returns:
        The component, wrapped by an element that takes no part in layout.
    """
    if index is None:
        return comp
    return rx.el.div(
        comp, custom_attrs={DEMO_TEST_ATTR: str(index)}, style={"display": "contents"}
    )


def _is_test_block(block: Block) -> TypeGuard[CodeBlock]:
    """Whether a block holds browser tests for the demo above it.

    Args:
        block: The block to check.

    Returns:
        True for a ``python test`` code block.
    """
    return (
        isinstance(block, CodeBlock)
        and block.language == "python"
        and TEST_FLAG in block.flags
    )


def _is_demo_block(block: Block) -> bool:
    """Whether a block renders a component that tests can target.

    Args:
        block: The block to check.

    Returns:
        True for a ``python demo``, ``demo-only`` or ``eval`` code block.
    """
    return (
        isinstance(block, CodeBlock)
        and block.language == "python"
        and not _DEMO_FLAGS.isdisjoint(block.flags)
    )


@dataclasses.dataclass(frozen=True, slots=True)
class DocDemo:
    """A code block that renders a component, with the test blocks that follow it.

    Attributes:
        block: The ``python demo``/``demo-only``/``eval`` block.
        tests: The ``python test`` blocks directly following ``block``.
    """

    block: CodeBlock
    tests: tuple[CodeBlock, ...]

    @property
    def untested(self) -> bool:
        """Whether the demo lacks tests without being flagged ``notest``.

        Returns:
            True if the demo has no test blocks and no ``notest`` flag.
        """
        return not self.tests and NO_TEST_FLAG not in self.block.flags


def _doc_demo(block: CodeBlock, tests: list[CodeBlock]) -> DocDemo:
    """Pair a demo block with the test blocks following it.

    Args:
        block: The demo block.
        tests: The test blocks directly following it.

    Returns:
        The demo with its tests.

    Raises:
        ValueError: If the demo is flagged ``notest`` but has tests.
    """
    if tests and NO_TEST_FLAG in block.flags:
        msg = (
            f"A `{NO_TEST_FLAG}` demo block must not be followed by `python test` "
            f"blocks:\n{block.content[:200]}"
        )
        raise ValueError(msg)
    return DocDemo(block=block, tests=tuple(tests))


def iter_doc_demos(blocks: tuple[Block, ...]) -> Iterator[DocDemo]:
    """Yield every demo block in document order, paired with its test blocks.

    A ``python test`` block belongs to the demo block directly before it in the
    same block sequence; consecutive test blocks all belong to that demo. A
    demo's position in this order is the value of its :data:`DEMO_TEST_ATTR`.

    Args:
        blocks: The block sequence to search, including nested blocks.

    Yields:
        Each demo block with the test blocks that follow it.

    Raises:
        ValueError: If a test block does not follow a demo block, or follows a
            ``notest`` one.
    """
    demo: CodeBlock | None = None
    tests: list[CodeBlock] = []
    for block in blocks:
        if _is_test_block(block):
            if demo is None:
                msg = (
                    "A `python test` block must directly follow a `python demo`, "
                    f"`python demo-only` or `python eval` block:\n{block.content[:200]}"
                )
                raise ValueError(msg)
            tests.append(block)
            continue
        if demo is not None:
            yield _doc_demo(demo, tests)
            demo, tests = None, []
        match block:
            case CodeBlock() if _is_demo_block(block):
                demo = block
            case DirectiveBlock() | QuoteBlock():
                yield from iter_doc_demos(block.children)
            case ListBlock():
                for item in block.items:
                    yield from iter_doc_demos(item.children)
            case _:
                pass
    if demo is not None:
        yield _doc_demo(demo, tests)


def strip_doc_tests(source: str) -> str:
    """Remove ``python test`` blocks from markdown source, e.g. before serving it.

    Args:
        source: The markdown source.

    Returns:
        The source without its test blocks.
    """

    def replace(match: re.Match[str]) -> str:
        """Strip test blocks while preserving surrounding Markdown fences.

        Args:
            match: A fenced block matched by ``_FENCED_BLOCK_RE``.

        Returns:
            An empty string for a Python test block, a Markdown directive
            with nested tests removed, or the original block otherwise.
        """
        language, *flags = match["info"].split() or [""]
        if language == "python" and TEST_FLAG in flags:
            return ""
        if language != "md" or not flags:
            return match[0]
        return match["open"] + strip_doc_tests(match["body"]) + match["close"]

    return _FENCED_BLOCK_RE.sub(replace, source)


def _demo_section_end(blocks: tuple[Block, ...], start: int) -> int:
    """Find the end of the blocks to render together from a position.

    A heading, up to two paragraphs and the demo they introduce form a section,
    so a site can place the demo's tabs beside the heading.

    Args:
        blocks: The document's blocks.
        start: The position to start from.

    Returns:
        The position after the demo, or after the first block when it does not
        open such a section.
    """
    heading = blocks[start]
    if not isinstance(heading, HeadingBlock) or heading.level == 1:
        return start + 1
    paragraphs = 0
    for position in range(start + 1, len(blocks)):
        match blocks[position]:
            case TextBlock() if paragraphs < 2:
                paragraphs += 1
            case CodeBlock(language="python", flags=flags) if "demo" in flags:
                # A box has no tabs, and an anchored demo keeps its own frame.
                if "box" in flags or any(flag.startswith("id=") for flag in flags):
                    break
                return position + 1
            case CodeBlock(language="python", flags=flags) if "exec" in flags:
                pass
            case _:
                break
    return start + 1


class ReflexDocTransformer(DocumentTransformer[rx.Component]):
    """Transforms a reflex_docgen Document into Reflex components.

    Mirrors the rendering that the reflex_docgen pipeline produces, so docs from
    the parent docs directory look identical to the locally-authored ones.
    """

    def __init__(self, virtual_filepath: str = "", filename: str = "") -> None:
        self.virtual_filepath = virtual_filepath
        self.filename = filename
        self.env: dict = {}
        self.deferred_demos = 0
        # The index of each demo block among the document's demos, by block id.
        self._demo_indexes: dict[int, int] = {}

    # ------------------------------------------------------------------
    # Top-level
    # ------------------------------------------------------------------

    def transform(self, document: Document) -> rx.Component:
        if document.frontmatter is not None:
            # Populate env with component preview metadata.
            for preview in document.frontmatter.component_previews:
                self.env[preview.name] = preview.source
            self.env["REFLEX_ASSETS_CDN"] = REFLEX_ASSETS_CDN
        self._demo_indexes = {
            id(demo.block): index
            for index, demo in enumerate(iter_doc_demos(document.blocks))
        }

        blocks = document.blocks
        children: list[rx.Component] = []
        start = 0
        while start < len(blocks):
            end = _demo_section_end(blocks, start)
            rendered = [self.transform_block(block) for block in blocks[start:end]]
            if end - start > 1:
                rendered = [rx.el.section(*rendered, class_name="docs-demo-section")]
            children.extend(rendered)
            start = end

        return rx.fragment(*children)

    # ------------------------------------------------------------------
    # Blocks
    # ------------------------------------------------------------------

    def frontmatter(self, block: FrontMatter) -> rx.Component:
        return rx.fragment()

    def heading(self, block: HeadingBlock) -> rx.Component:
        text = _spans_to_plaintext(block.children)
        if not all(isinstance(span, TextSpan) for span in block.children):
            # Shown with its markup, and anchored on the same plain text, so a
            # link to the heading does not change. The heading is itself a
            # link to that anchor, so a link inside it shows as its text.
            content = rx.fragment(*_render_spans(block.children, links=False))
            return heading_comp(text, block.level, content)
        match block.level:
            case 1:
                return h1_comp_xd(text=text)
            case 2:
                return h2_comp_xd(text=text)
            case 3:
                return h3_comp_xd(text=text)
            case _:
                return h4_comp_xd(text=text)

    def text_block(self, block: TextBlock) -> rx.Component:
        children = _render_spans(block.children)
        if len(children) == 1 and isinstance(children[0], str):
            return text_comp(text=children[0])
        return rx.text(
            *children,
            class_name=DOCS_BODY_CLASS,
        )

    def code_block(self, block: CodeBlock) -> rx.Component:
        flags = set(block.flags)
        language = block.language or "plain"

        # ``python test`` — browser tests for the demo above, not rendered.
        if _is_test_block(block):
            return rx.fragment()

        index = self._demo_indexes.get(id(block))

        # ``python demo`` or ``python demo exec``
        if language == "python" and "demo" in flags:
            return self._render_demo(block.content, flags, index)

        # ``python demo-only`` or ``python demo-only exec``
        if language == "python" and "demo-only" in flags:
            return self._render_demo_only(block.content, flags, index)

        # ``python exec`` only — execute code, produce nothing visible.
        if language == "python" and "exec" in flags:
            _exec_code(block.content, self.env, self.virtual_filepath)
            return rx.fragment()

        # ``python eval`` (standalone) — eval and return the component directly.
        if language == "python" and "eval" in flags:
            return _tag_demo(eval(block.content, self.env, self.env), index)

        # Regular code block (includes unknown flags like ``python box``).

        return code_block(code=block.content, language=language)

    def directive(self, block: DirectiveBlock) -> rx.Component:
        """Handle ```md <directive>``` blocks (alert, video, etc.)."""
        match block.name:
            case "faq-section":
                return self._render_faq_section(block)
            case "tutorial-intro":
                return self._render_tutorial_intro(block)
            case "faq":
                return self._render_faq(block)
            case "alert":
                return self._render_alert(block)
            case "video":
                return self._render_video(block)
            case "quote":
                return self._render_quote_directive(block)
            case "tabs":
                return self._render_tabs(block)
            case "definition":
                return self._render_definition(block)
            case "section":
                return self._render_section(block)
            case _:
                return self._render_children(block.children)

    def _render_faq_section(self, block: DirectiveBlock) -> rx.Component:
        """Render FAQ questions as native disclosures with answers in the DOM."""
        children: list[rx.Component] = []
        question: HeadingBlock | None = None
        answer: list[Block] = []

        def flush() -> None:
            if question is not None:
                children.append(
                    rx.el.details(
                        rx.el.summary(
                            rx.el.span(*_render_spans(question.children)),
                            rx.icon(
                                "chevron-down",
                                size=20,
                                aria_hidden=True,
                                class_name="shrink-0 transition-transform group-open:rotate-180",
                            ),
                            class_name="flex cursor-pointer list-none items-center justify-between gap-4 px-5 py-4 font-medium text-foreground [&::-webkit-details-marker]:hidden focus-visible:outline-2 focus-visible:outline-offset-2 rounded-xl",
                        ),
                        rx.el.div(
                            self._render_children(tuple(answer)),
                            class_name="px-5 pb-4 " + _LAST_CHILD_FLUSH,
                        ),
                        class_name="docs-faq group my-4 rounded-xl border border-border bg-background",
                    )
                )

        for child in block.children:
            if isinstance(child, HeadingBlock) and child.level == 3:
                flush()
                question, answer = child, []
            elif question is None:
                children.append(self.transform_block(child))
            else:
                answer.append(child)
        flush()
        return rx.fragment(*children)

    def list_block(self, block: ListBlock) -> rx.Component:
        items = [self.transform_list_item(item) for item in block.items]
        if block.ordered:
            return rx.list.ordered(*items, class_name="mb-6")
        return rx.list.unordered(*items, class_name="mb-6")

    @staticmethod
    def _list_item_from_spans(spans: tuple[Span, ...]) -> rx.Component:
        """Render a list item, preserving inline code/links when present."""
        if all(isinstance(s, TextSpan) for s in spans):
            return list_comp(text=_spans_to_plaintext(spans))
        return rx.list_item(
            *_render_spans(spans),
            class_name=DOCS_BODY_CLASS,
        )

    def transform_list_item(self, item: ListItem) -> rx.Component:
        """Render one list item, keeping nested lists and code inside it.

        Args:
            item: The parsed item and its blocks.

        Returns:
            A single list item, the only child a list element may have.
        """
        match item.children:
            case (TextBlock(children=spans),):
                return self._list_item_from_spans(spans)
            case (TextBlock(children=spans), *blocks):
                text = _render_spans(spans)
            case blocks:
                text = []
        return rx.list_item(
            *text,
            rx.el.div(
                *(self.transform_block(block) for block in blocks),
                class_name="docs-list-block mt-4",
            ),
            class_name=DOCS_BODY_CLASS,
        )

    def quote(self, block: QuoteBlock) -> rx.Component:
        children = [self.transform_block(b) for b in block.children]
        return rx.box(
            *children,
            class_name="docs-quote border-l-[3px] border-border-subtle pl-6 mt-2 mb-6",
        )

    def table(self, block: TableBlock) -> rx.Component:
        header_cells = [
            rx.table.column_header_cell(
                *_render_spans(cell.children),
                class_name="font-small text-foreground font-bold",
            )
            for cell in block.header.cells
        ]
        rows = []
        for row in block.rows:
            cells = [
                rx.table.cell(
                    *_render_spans(cell.children),
                    class_name="font-small text-muted-foreground",
                )
                for cell in row.cells
            ]
            rows.append(rx.table.row(*cells))

        return rx.table.root(
            rx.table.header(rx.table.row(*header_cells)),
            rx.table.body(*rows),
            variant="surface",
            size="1",
            class_name="docs-markdown-table w-full border border-border-subtle mb-4",
        )

    def transform_table_row(self, row: TableRow) -> rx.Component:
        cells = [self.transform_table_cell(cell) for cell in row.cells]
        return rx.table.row(*cells)

    def transform_table_cell(self, cell: TableCell) -> rx.Component:
        return rx.table.cell(*_render_spans(cell.children))

    def thematic_break(self, block: ThematicBreakBlock) -> rx.Component:
        return rx.separator(class_name="my-6")

    # ------------------------------------------------------------------
    # Spans (not used directly by DocumentTransformer dispatch, but
    # kept for completeness if someone calls transform_span)
    # ------------------------------------------------------------------

    def text_span(self, span: TextSpan) -> rx.Component:
        return rx.text(span.text, as_="span")

    def bold(self, span: BoldSpan) -> rx.Component:
        return rx.el.strong(*self.transform_spans(span.children))

    def italic(self, span: ItalicSpan) -> rx.Component:
        return rx.el.em(*self.transform_spans(span.children))

    def strikethrough(self, span: StrikethroughSpan) -> rx.Component:
        return rx.text("~", *self.transform_spans(span.children), "~", as_="span")

    def code_span(self, span: CodeSpan) -> rx.Component:
        return code_comp(text=span.code)

    def link(self, span: LinkSpan) -> rx.Component:
        return _render_link(span.children, span.target)

    def image(self, span: ImageSpan) -> rx.Component:
        return doc_image(span.src)

    def line_break(self, span: LineBreakSpan) -> rx.Component:
        return rx.fragment()

    # ------------------------------------------------------------------
    # Demo / exec helpers
    # ------------------------------------------------------------------

    def _exec_and_get_last_callable(self, content: str):
        """Run _exec_code and return the last callable defined by the block."""
        _exec_code(content, self.env, self.virtual_filepath)
        last_name = _last_defined_name(content)
        if last_name is None:
            msg = "Exec block defines no function or class"
            raise RuntimeError(msg)
        last = self.env[last_name]
        if not callable(last):
            msg = f"Last defined name {last_name!r} is not callable"
            raise TypeError(msg)
        return last()

    def _render_demo(
        self, content: str, flags: set[str], index: int | None
    ) -> rx.Component:
        """Render a ``python demo`` block — code + live component."""
        comp_id = None
        for flag in flags:
            if flag.startswith("id="):
                comp_id = flag.split("=", 1)[1]

        try:
            if "exec" in flags:
                comp = self._exec_and_get_last_callable(content)
            elif "graphing" in flags:
                comp = _tag_demo(self._exec_and_get_last_callable(content), index)
                before, sep, after = content.rpartition("\ndef ")
                data, code = (before, "def " + after) if sep else ("", content)
                return docgraphing(code, comp=comp, data=data)
            elif "box" in flags:
                comp = eval(content, self.env, self.env)
                return rx.box(
                    docdemobox(_tag_demo(comp, index)), margin_y="1.5em", id=comp_id
                )
            else:
                comp = eval(content, self.env, self.env)
        except Exception as e:
            e.add_note(
                f"While rendering demo block in {self.virtual_filepath}:\n{content[:200]}"
            )
            raise

        if "defer" in flags:
            self.deferred_demos += 1
            comp = DeferredDemo.create(
                comp, demo_id=f"{self.virtual_filepath}#{self.deferred_demos}"
            )
        comp = _tag_demo(comp, index)

        demobox_props: dict = {}
        for flag in flags:
            k, sep, v = flag.partition("=")
            if sep:
                demobox_props[k] = v
        return docdemo(content, comp=comp, demobox_props=demobox_props, id=comp_id)

    def _render_demo_only(
        self, content: str, flags: set[str], index: int | None
    ) -> rx.Component:
        """Render a ``python demo-only`` block — component only, no code."""
        comp_id = None
        for flag in flags:
            if flag.startswith("id="):
                comp_id = flag.split("=", 1)[1]

        try:
            if "exec" in flags:
                comp = self._exec_and_get_last_callable(content)
            elif "graphing" in flags:
                comp = _tag_demo(self._exec_and_get_last_callable(content), index)
                before, sep, after = content.rpartition("\ndef ")
                data, code = (before, "def " + after) if sep else ("", content)
                return docgraphing(code, comp=comp, data=data)
            elif "box" in flags:
                comp = eval(content, self.env, self.env)
            else:
                comp = eval(content, self.env, self.env)
        except Exception as e:
            e.add_note(
                f"While rendering demo-only block in {self.virtual_filepath}:\n{content[:200]}"
            )
            raise

        return rx.box(_tag_demo(comp, index), margin_y="1.5em", id=comp_id)

    def _render_children(self, blocks: tuple[Block, ...]) -> rx.Component:
        """Render a sequence of parsed blocks into a single component."""
        rendered = [self.transform_block(b) for b in blocks]
        return rx.fragment(*rendered) if len(rendered) != 1 else rendered[0]

    def _split_children_by_heading(
        self, blocks: tuple[Block, ...]
    ) -> list[tuple[str, tuple[Block, ...]]]:
        """Split directive children into (title, blocks) by top-level headings.

        Only headings matching the level of the first heading are used as
        section delimiters — deeper headings stay inside their section.
        """
        split_level: int | None = None
        sections: list[tuple[str, list[Block]]] = []
        for child in blocks:
            if isinstance(child, HeadingBlock):
                if split_level is None:
                    split_level = child.level
                if child.level == split_level:
                    sections.append((_spans_to_plaintext(child.children), []))
                    continue
            if sections:
                sections[-1][1].append(child)
        return [(title, tuple(body)) for title, body in sections]

    def _render_alert(self, block: DirectiveBlock) -> rx.Component:
        """Render a ``md alert`` directive."""
        status = block.args[0] if block.args else "info"
        colors: dict[str, ColorType] = {
            "info": "slate",
            "success": "grass",
            "warning": "amber",
            "error": "red",
        }
        color: ColorType = colors.get(status, "slate")
        background_shade = 2 if status == "info" else 3
        # For "info" alerts, use semantic muted surface and border tokens so the
        # card matches codeblock styling instead of rx.color("slate", ...).
        is_info = status == "info"
        foreground_override = "var(--muted-foreground)" if is_info else None
        bg_override = "var(--muted)" if is_info else None
        border_override = "var(--border-subtle)" if is_info else None

        def foreground_color() -> str:
            return foreground_override or f"{rx.color(color, 11)}"

        # First child may be a heading used as the alert title.
        children = block.children
        title_spans: tuple[Span, ...] = ()
        if children and isinstance(children[0], HeadingBlock):
            title_spans = children[0].children
            children = children[1:]

        icon_map = {
            "info": "info",
            "success": "circle_check",
            "warning": "triangle_alert",
            "error": "ban",
        }
        icon_tag = icon_map.get(status, "info")

        def title_comp() -> rx.Component:
            return rx.box(
                *_render_spans(title_spans),
                class_name="font-[475]",
                color=foreground_color(),
                flex="1",
                min_width="0",
                overflow_wrap="anywhere",
                text_wrap="balance",
            )

        trigger: list[rx.Component] = [
            rx.box(
                rx.icon(tag=icon_tag, size=18),
                color=foreground_color(),
                flex_shrink="0",
                margin_top="4px",
            ),
        ]

        if children and title_spans:
            # Has heading + body — render as collapsible accordion.
            trigger.append(title_comp())
            body = rx.accordion.content(
                self._render_children(children),
                padding="0px",
                margin_top="16px",
            )
            return collapsible_box(
                trigger,
                body,
                color,
                background_shade=background_shade,
                background_override=bg_override,
                border_override=border_override,
                foreground_override=foreground_override,
            )

        # Title only, or text-only (no heading) — simple non-collapsible box.
        if title_spans:
            trigger.append(title_comp())
        elif children:
            # Render inline spans directly — avoid text_block's mb-4 margin.
            spans: list[rx.Component | str] = []
            for child in children:
                if isinstance(child, TextBlock):
                    spans.extend(_render_spans(child.children))
                else:
                    spans.append(self.transform_block(child))
            trigger.append(
                rx.box(
                    *spans,
                    class_name="font-[475]",
                    color=foreground_color(),
                ),
            )
        return rx.vstack(
            rx.hstack(
                *trigger,
                align_items="start",
                width="100%",
                spacing="3",
                padding=["16px", "24px"],
            ),
            border=f"1px solid {border_override or rx.color(color, 4)}",
            background_color=f"{bg_override or rx.color(color, background_shade)}",
            border_radius="12px",
            margin_bottom="16px",
            margin_top="16px",
            width="100%",
            class_name="docs-callout",
        )

    def _render_tutorial_intro(self, block: DirectiveBlock) -> rx.Component:
        """Style a tutorial lead, duration, and prerequisites without hiding text."""
        children = block.children
        duration = block.args[0] if block.args else "20"
        return rx.el.section(
            rx.el.div(
                self._render_children(children[:1]),
                class_name="[&_p]:!text-lg [&_p]:!leading-8 [&_p]:!mb-0 text-foreground",
            ),
            rx.el.div(
                rx.el.span(
                    rx.icon("clock", size=15, aria_hidden=True),
                    f"About {duration} minutes",
                    class_name="inline-flex items-center gap-2 rounded-full border border-border px-3 py-1.5 text-sm text-foreground",
                ),
                rx.el.span(
                    "Hands-on tutorial",
                    class_name="inline-flex items-center rounded-full bg-secondary-3 px-3 py-1.5 text-sm text-foreground",
                ),
                class_name="flex flex-wrap gap-2 my-5",
            ),
            rx.el.div(
                self._render_children(children[1:]),
                class_name="border-l-2 border-border pl-4 [&_p]:!text-sm [&_p]:!leading-6 [&_p]:!mb-0 text-muted-foreground",
            ),
            class_name="docs-tutorial-intro mb-8 pb-7 border-b border-border",
        )

    def _render_faq(self, block: DirectiveBlock) -> rx.Component:
        """Render a native disclosure with its answer kept in the document."""
        children = block.children
        if not children or not isinstance(children[0], HeadingBlock):
            return self._render_children(children)
        return rx.el.details(
            rx.el.summary(
                rx.el.span(*_render_spans(children[0].children)),
                rx.icon(
                    "chevron-down",
                    size=20,
                    aria_hidden=True,
                    class_name="shrink-0 transition-transform group-open:rotate-180",
                ),
                class_name=(
                    "flex cursor-pointer list-none items-center justify-between gap-4 "
                    "px-5 py-4 font-medium text-foreground "
                    "[&::-webkit-details-marker]:hidden focus-visible:outline-2 "
                    "focus-visible:outline-primary focus-visible:-outline-offset-2 rounded-xl"
                ),
            ),
            rx.box(
                self._render_children(children[1:]),
                class_name="px-5 pb-4 " + _LAST_CHILD_FLUSH,
            ),
            class_name="docs-faq group my-4 rounded-xl border border-border bg-background",
        )

    def _render_video(self, block: DirectiveBlock) -> rx.Component:
        """Render a ``md video`` directive — accordion-wrapped."""
        url = block.args[0] if block.args else ""
        # First child heading is the video title.
        children = block.children
        title = "Video Description"
        if children and isinstance(children[0], HeadingBlock):
            title = _spans_to_plaintext(children[0].children)

        color: ColorType = "blue"
        trigger = [
            rx.text(
                title,
                class_name="font-[475]",
                color=f"{rx.color(color, 12)}",
                flex="1",
                min_width="0",
            ),
        ]
        body = rx.accordion.content(
            rx.video(
                src=url,
                width="100%",
                height="500px",
                border_radius="10px",
                overflow="hidden",
            ),
            margin_top="16px",
            padding="0px",
        )
        return collapsible_box(
            trigger,
            body,
            color,
            item_border_radius="0px",
            foreground_override=str(rx.color(color, 12)),
        )

    def _render_quote_directive(self, block: DirectiveBlock) -> rx.Component:
        """Render a ``md quote`` directive."""
        quote_parts: list[rx.Component | str] = []
        name = ""
        role = ""
        for child in block.children:
            if isinstance(child, TextBlock):
                quote_parts.extend(_render_spans(child.children))
            elif isinstance(child, ListBlock):
                for item in child.items:
                    for sub in item.children:
                        if isinstance(sub, TextBlock):
                            text = _spans_to_plaintext(sub.children)
                            if text.startswith("name:"):
                                name = text.split(":", 1)[1].strip()
                            elif text.startswith("role:"):
                                role = text.split(":", 1)[1].strip()

        return rx.box(
            rx.text(
                '"',
                *quote_parts,
                '"',
                class_name="text-muted-foreground font-base italic",
            ),
            rx.box(
                rx.text(name, class_name="text-muted-foreground font-base"),
                rx.text(role, class_name="text-subtle-foreground font-base"),
                class_name="flex flex-col gap-0.5",
            ),
            class_name="docs-quote flex flex-col gap-4 border-l-[3px] border-border-subtle pl-6 mt-2 mb-6",
        )

    def _render_tabs(self, block: DirectiveBlock) -> rx.Component:
        """Render a ``md tabs`` directive. Sections split by ``##`` headings."""
        sections = self._split_children_by_heading(block.children)
        triggers = []
        contents = []
        for i, (title, body_blocks) in enumerate(sections):
            value = f"tab{i + 1}"
            triggers.append(
                rx.tabs.trigger(
                    title,
                    value=value,
                    class_name="pill-tab",
                )
            )
            contents.append(
                rx.tabs.content(
                    self._render_children(body_blocks),
                    value=value,
                    # Radix leaves inactive panels empty unless they are mounted.
                    force_mount=True,
                    class_name="pt-6 data-[state=inactive]:hidden",
                ),
            )

        return rx.tabs.root(
            rx.tabs.list(*triggers, class_name="pill-tab-list mt-2"),
            *contents,
            default_value="tab1",
        )

    def _render_definition(self, block: DirectiveBlock) -> rx.Component:
        """Render a ``md definition`` directive."""
        from reflex_site_shared.components.blocks.typography import definition

        sections = self._split_children_by_heading(block.children)
        defs = [
            definition(title, self._render_children(body)) for title, body in sections
        ]
        return rx.fragment(
            rx.mobile_only(rx.vstack(*defs)),
            rx.tablet_and_desktop(
                rx.grid(
                    *[rx.box(d) for d in defs],
                    columns="2",
                    width="100%",
                    gap="1rem",
                    margin_bottom="1em",
                )
            ),
        )

    def _render_section(self, block: DirectiveBlock) -> rx.Component:
        """Render a ``md section`` directive."""
        sections = self._split_children_by_heading(block.children)
        return rx.el.div(
            rx.el.div(
                *[
                    rx.el.div(
                        rx.el.div(
                            header,
                            style={
                                "fontWeight": "500",
                                "color": "var(--foreground)",
                                "fontSize": "1.0625rem",
                                "lineHeight": "1.5rem",
                                "letterSpacing": "-0.015em",
                            },
                        ),
                        rx.el.div(
                            self._render_children(body),
                            style={"width": "100%"},
                            class_name="[&>p:last-child]:mb-0",
                        ),
                        style={
                            "display": "flex",
                            "flexDirection": "column",
                            "gap": "0.25rem",
                            "width": "100%",
                        },
                    )
                    for header, body in sections
                ],
                style={
                    "display": "flex",
                    "flexDirection": "column",
                    "gap": "1.5rem",
                    "width": "100%",
                    "paddingLeft": "1.5rem",
                    "borderLeft": "1px solid var(--border)",
                },
            ),
            style={"width": "100%", "margin": "1.5rem 0"},
            class_name="docs-section-list",
        )


def _parse_doc(filepath: str | Path) -> Document:
    source = Path(filepath).read_text(encoding="utf-8")
    return parse_document(source)


FAQS_START_MARKER = "<!-- faqs-start -->"
FAQS_END_MARKER = "<!-- faqs-end -->"
FAQS_VISIBLE_MARKER = "<!-- faqs-visible -->"


def _extract_faqs_jsonld(source: str) -> tuple[str, rx.Component | None]:
    """Strip an FAQ section from the source and return a JSON-LD script for it.

    Looks for content between :data:`FAQS_START_MARKER` and :data:`FAQS_END_MARKER`.
    Inside that block, each H3 (``### Question``) heading is treated as a question
    and the following text blocks (until the next H3) make up the answer. The
    pairs are emitted as a single ``<script type="application/ld+json">`` element
    using the schema.org ``FAQPage`` shape.

    Include :data:`FAQS_VISIBLE_MARKER` inside the section to retain its content
    in the visible page as well, using one source for the FAQ and its schema.

    Returns ``(stripped_source, jsonld_script_or_none)``. The script is ``None``
    if either marker is missing or no question/answer pairs were found.
    """
    if FAQS_START_MARKER not in source or FAQS_END_MARKER not in source:
        return source, None
    before, _, rest = source.partition(FAQS_START_MARKER)
    faq_chunk, _, after = rest.partition(FAQS_END_MARKER)
    visible_faq = ""
    if FAQS_VISIBLE_MARKER in faq_chunk:
        content = faq_chunk.replace(FAQS_VISIBLE_MARKER, "").strip()
        fence = "`" * max(3, 1 + max(map(len, re.findall(r"`+", content)), default=0))
        visible_faq = f"\n{fence}md faq-section\n{content}\n{fence}\n"
    stripped = before + visible_faq + after

    doc = parse_document(faq_chunk)
    faqs: list[tuple[str, str]] = []
    current_q: str | None = None
    current_a_parts: list[str] = []

    def flush() -> None:
        if current_q is not None:
            answer = " ".join(p.strip() for p in current_a_parts if p.strip())
            if answer:
                faqs.append((current_q, answer))

    for block in doc.blocks:
        if isinstance(block, HeadingBlock) and block.level == 3:
            flush()
            current_q = _spans_to_plaintext(block.children)
            current_a_parts = []
        elif current_q is not None and isinstance(block, TextBlock):
            current_a_parts.append(_spans_to_plaintext(block.children))
    flush()

    if not faqs:
        return stripped, None

    schema = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": q,
                "acceptedAnswer": {"@type": "Answer", "text": a},
            }
            for q, a in faqs
        ],
    }
    jsonld = json.dumps(schema, ensure_ascii=False)
    return stripped, rx.el.script(jsonld, type="application/ld+json")


def render_docgen_document(
    virtual_filepath: str | Path,
    actual_filepath: str | Path,
    *,
    transformer_cls: type[ReflexDocTransformer] = ReflexDocTransformer,
) -> tuple[rx.Component, rx.Component | None]:
    """Render a doc file as ``(body, faq_jsonld)``.

    The FAQ section (between :data:`FAQS_START_MARKER` and
    :data:`FAQS_END_MARKER`, if present) is returned as a JSON-LD ``<script>``
    component for SEO. It is also kept in the visible body when the section
    contains :data:`FAQS_VISIBLE_MARKER`; otherwise it is stripped.
    ``faq_jsonld`` is ``None`` if no FAQ block is found.
    """
    source = Path(actual_filepath).read_text(encoding="utf-8")
    source = rewrite_integration_doc_images_in_source(source)
    source, faq_script = _extract_faqs_jsonld(source)
    transformer = transformer_cls(
        virtual_filepath=str(virtual_filepath), filename=str(actual_filepath)
    )
    return transformer.transform(parse_document(source)), faq_script


def get_docgen_toc(filepath: str | Path) -> list[tuple[int, str]]:
    """Extract TOC headings as (level, text) tuples.

    The FAQ block (between :data:`FAQS_START_MARKER` and
    :data:`FAQS_END_MARKER`) is stripped before extraction so its headings do
    not appear in the TOC — they live only in the emitted JSON-LD.
    """
    source = Path(filepath).read_text(encoding="utf-8")
    source, _ = _extract_faqs_jsonld(source)
    doc = parse_document(source)
    return [(h.level, _spans_to_plaintext(h.children)) for h in doc.headings]


def get_markdown_toc(text: str) -> list[tuple[int, str]]:
    """Extract heading levels and labels from Markdown source.

    Args:
        text: Markdown source.

    Returns:
        Heading ``(level, text)`` tuples in document order.
    """
    doc = parse_document(text)
    return [
        (heading.level, _spans_to_plaintext(heading.children))
        for heading in doc.headings
    ]


def render_markdown(
    text: str,
    *,
    virtual_filepath: str = "",
    filename: str = "",
    dedent: bool = True,
) -> rx.Component:
    """Render a Markdown string into Reflex components.

    Args:
        text: Markdown source to render.
        virtual_filepath: Stable document identity used by executable blocks.
        filename: Optional source filename included in execution errors.
        dedent: If True, remove common leading whitespace from the source.

    Returns:
        The rendered component tree.
    """
    if dedent:
        text = textwrap.dedent(text)
    doc = parse_document(text)
    transformer = ReflexDocTransformer(
        virtual_filepath=virtual_filepath,
        filename=filename,
    )
    return transformer.transform(doc)


def render_markdown_with_toc(text: str) -> tuple[list[tuple[int, str]], rx.Component]:
    """Render a plain markdown text string, also extracting its TOC headings.

    Args:
        text: The markdown source.

    Returns:
        A ``(toc, body)`` tuple where ``toc`` is a list of ``(level, text)``
        heading tuples and ``body`` is the rendered component.
    """
    doc = parse_document(text)
    toc = [(h.level, _spans_to_plaintext(h.children)) for h in doc.headings]
    return toc, ReflexDocTransformer().transform(doc)


def render_inline_markdown(text: str, class_name: str = "") -> rx.Component:
    """Render a short markdown string inline (links, code spans, emphasis).

    Intended for places like prop-table descriptions where the source contains
    inline markdown (e.g. ``[Foo](/path)``, `` `code` ``) but the surrounding
    layout expects styled text nodes, not the full body-text treatment. Each
    paragraph takes ``class_name``. Other block-level markdown (headings,
    lists, code fences) falls back to the full transformer.

    Args:
        text: The markdown source.
        class_name: Classes for each rendered paragraph.

    Returns:
        One paragraph, several stacked paragraphs, or the full rendering.
    """
    if not text:
        return rx.fragment()
    doc = parse_document(text)
    if not all(isinstance(block, TextBlock) for block in doc.blocks):
        return ReflexDocTransformer().transform(doc)
    # Paragraphs keep the caller's style rather than the body-text style.
    paragraphs = [
        rx.text(*_render_spans(block.children), class_name=class_name)
        for block in doc.blocks
    ]
    if len(paragraphs) == 1:
        return paragraphs[0]
    return rx.el.div(*paragraphs, class_name="flex flex-col gap-2")
