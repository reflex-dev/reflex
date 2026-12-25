"""Render guide directives while keeping guide content in Markdown."""

import re
from collections.abc import Callable
from dataclasses import replace
from typing import ClassVar

import reflex as rx
from reflex_docgen.markdown import (
    CodeBlock,
    DirectiveBlock,
    HeadingBlock,
    ImageSpan,
    LinkSpan,
    TableBlock,
    TextBlock,
    TextSpan,
)
from reflex_site_shared.docs.markdown import ReflexDocTransformer

from reflex_docs.components.docpage.guides.disclosure import accordion, tabs
from reflex_docs.components.docpage.guides.elements import (
    callout,
    frame,
    guide_card,
    guide_link,
)
from reflex_docs.components.docpage.guides.prompts import prompt
from reflex_docs.components.docpage.guides.reference import code_group, code_sample


class GuideTransformer(ReflexDocTransformer):
    """Add interactive guides to the standard docs renderer."""

    def _results(self, table: TableBlock) -> rx.Component:
        """Add delivery status labels to the sample results table."""
        tones = {"On time": "success", "Late": "late", "Open": "open"}
        headers = table.header.cells
        rows = []
        for row in table.rows:
            cells = []
            for header, cell in zip(headers, row.cells, strict=True):
                match header.children, cell.children:
                    case (TextSpan(text="Result"),), (TextSpan(text=label),) if (
                        label in tones
                    ):
                        cells.append(
                            rx.el.td(
                                rx.el.span(
                                    label, custom_attrs={"data-delivery": tones[label]}
                                )
                            )
                        )
                    case _:
                        cells.append(rx.el.td(*self.transform_spans(cell.children)))
            rows.append(rx.el.tr(*cells))
        return rx.el.div(
            rx.el.table(
                rx.el.thead(
                    rx.el.tr(
                        *(
                            rx.el.th(*self.transform_spans(h.children), scope="col")
                            for h in headers
                        )
                    )
                ),
                rx.el.tbody(*rows),
            ),
            class_name="docs-markdown-table",
        )

    def code_block(self, block: CodeBlock) -> rx.Component:
        """Render prompt actions only for explicitly marked text blocks."""
        if block.language == "text" and block.flags in {
            ("prompt",),
            ("prompt", "copy-only"),
        }:
            return prompt(block.content, copy_only="copy-only" in block.flags)
        return super().code_block(block)

    def _guide_results(self, block: DirectiveBlock) -> rx.Component:
        """Render a table with delivery status labels."""
        match block.children:
            case (TableBlock() as table,):
                return self._results(table)
            case _:
                raise ValueError("A results block needs one table")

    def _guide_code_group(self, block: DirectiveBlock) -> rx.Component:
        """Render one example in several languages."""
        examples = []
        for child in block.children:
            if not isinstance(child, CodeBlock) or not child.language:
                raise ValueError("A code group needs fenced language examples")
            lang = child.language
            title = " ".join(child.flags) or {
                "bash": "Shell",
                "json": "JSON",
                "javascript": "JavaScript",
                "typescript": "TypeScript",
            }.get(lang, lang.capitalize())
            examples.append((lang, title, child.content))
        return code_group(*examples, label=" ".join(block.args))

    def _guide_code(self, block: DirectiveBlock) -> rx.Component:
        """Render one code sample with its title."""
        match block.children:
            case (CodeBlock(language=str(language), content=content),):
                return code_sample(content, language, " ".join(block.args), fold=False)
        raise ValueError(f"Invalid code sample in {self.virtual_filepath}")

    def _guide_meta(self, block: DirectiveBlock) -> rx.Component:
        """Render the line of details below a page title."""
        match block.children:
            case (TextBlock(children=spans),):
                return rx.el.p(
                    *self.transform_spans(spans), class_name="docs-page-meta"
                )
        raise ValueError(f"Invalid page detail in {self.virtual_filepath}")

    def _guide_timeline(self, block: DirectiveBlock) -> rx.Component:
        """Render steps along a timeline."""
        return rx.el.div(
            self._render_children(block.children), class_name="docs-timeline"
        )

    def _guide_links(self, block: DirectiveBlock) -> rx.Component:
        """Render rows that link to other pages."""
        links = []
        for pair in zip(block.children[::2], block.children[1::2], strict=True):
            match pair:
                case (
                    TextBlock(
                        children=(
                            LinkSpan(children=(TextSpan(text=title),), target=href),
                        )
                    ),
                    TextBlock(children=(TextSpan(text=description),)),
                ):
                    links.append(
                        guide_link(title, description, href.removeprefix("/docs"))
                    )
                case _:
                    raise ValueError(f"Invalid link in {self.virtual_filepath}")
        return rx.el.div(*links, class_name="docs-link-rows")

    def _guide_download(self, block: DirectiveBlock) -> rx.Component:
        """Render a link that downloads a guide's file."""
        match block.children:
            case (
                TextBlock(
                    children=(LinkSpan(children=(TextSpan(text=label),), target=href),)
                ),
            ):
                if file := re.fullmatch(r"/docs/platform-guides/([\w.-]+)", href):
                    return rx.el.a(
                        rx.icon("download", size=16, aria_hidden=True),
                        label,
                        href=href.removeprefix("/docs"),
                        download=file[1],
                        class_name="docs-pill",
                    )
        raise ValueError(f"Invalid download in {self.virtual_filepath}")

    def _titled_sections(self, sections) -> list[tuple[str, str, rx.Component]]:
        """Render sections with an id made from each title."""
        return [
            (
                re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-"),
                title,
                self._render_children(body),
            )
            for title, body in sections
        ]

    def _guide_tabs(self, block: DirectiveBlock) -> rx.Component:
        """Render each section as a tab."""
        # A tab's title is not a heading, so the headings in it move up.
        sections = [
            (
                title,
                tuple(
                    replace(child, level=child.level - 1)
                    if isinstance(child, HeadingBlock)
                    else child
                    for child in body
                ),
            )
            for title, body in self._split_children_by_heading(block.children)
        ]
        return tabs(*self._titled_sections(sections), label=" ".join(block.args))

    def _guide_accordion(self, block: DirectiveBlock) -> rx.Component:
        """Render each section as a row that opens."""
        sections = self._split_children_by_heading(block.children)
        return accordion(*self._titled_sections(sections))

    def _guide_callout(self, block: DirectiveBlock) -> rx.Component:
        """Render a titled note."""
        ((title, body),) = self._split_children_by_heading(block.children)
        return callout(block.args[0], title, self._render_children(body))

    def _guide_frame(self, block: DirectiveBlock) -> rx.Component:
        """Render a framed screenshot with its caption."""
        match block.children:
            case (
                TextBlock(
                    children=(ImageSpan(children=(TextSpan(text=alt),), src=src),)
                ),
                TextBlock(children=(TextSpan(text=caption),)),
            ):
                if image := re.fullmatch(r"/docs/platform-guides/([\w-]+)\.png", src):
                    return frame(
                        image[1],
                        alt,
                        caption,
                        int(block.args[0]) if block.args else 960,
                    )
        raise ValueError(f"Invalid frame in {self.virtual_filepath}")

    def _cards(self, block: DirectiveBlock) -> list[rx.Component]:
        """Render a card for each pair of a link and its description."""
        cards = []
        pairs = zip(block.children[::2], block.children[1::2], strict=True)
        for icon, pair in zip(block.args, pairs, strict=True):
            match pair:
                case (
                    TextBlock(
                        children=(
                            LinkSpan(children=(TextSpan(text=title),), target=href),
                        )
                    ),
                    TextBlock(children=(TextSpan(text=description),)),
                ):
                    cards.append(
                        guide_card(title, description, href.removeprefix("/docs"), icon)
                    )
                case _:
                    raise ValueError(f"Invalid card in {self.virtual_filepath}")
        return cards

    def _guide_card(self, block: DirectiveBlock) -> rx.Component:
        """Render a single card."""
        (card,) = self._cards(block)
        return card

    def _guide_cards(self, block: DirectiveBlock) -> rx.Component:
        """Render a grid of cards."""
        return rx.el.div(*self._cards(block), class_name="docs-link-cards")

    _GUIDE_BLOCKS: ClassVar[
        dict[str, Callable[["GuideTransformer", DirectiveBlock], rx.Component]]
    ] = {
        "guide-results": _guide_results,
        "guide-code-group": _guide_code_group,
        "guide-code": _guide_code,
        "guide-meta": _guide_meta,
        "guide-timeline": _guide_timeline,
        "guide-links": _guide_links,
        "guide-download": _guide_download,
        "guide-tabs": _guide_tabs,
        "guide-accordion": _guide_accordion,
        "guide-callout": _guide_callout,
        "guide-frame": _guide_frame,
        "guide-card": _guide_card,
        "guide-cards": _guide_cards,
    }

    def directive(self, block: DirectiveBlock) -> rx.Component:
        """Render guide blocks and delegate ordinary directives to the shared renderer."""
        render = self._GUIDE_BLOCKS.get(block.name)
        return render(self, block) if render else super().directive(block)
