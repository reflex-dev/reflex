"""Render guide directives while keeping guide content in Markdown."""

import re
from dataclasses import replace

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

    def directive(self, block: DirectiveBlock) -> rx.Component:
        """Render guide blocks and delegate ordinary directives to the shared renderer."""
        if block.name == "guide-results":
            match block.children:
                case (TableBlock() as table,):
                    return self._results(table)
                case _:
                    raise ValueError("A results block needs one table")
        if block.name == "guide-code-group":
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
        if block.name == "guide-code":
            match block.children:
                case (CodeBlock(language=str(language), content=content),):
                    return code_sample(
                        content, language, " ".join(block.args), fold=False
                    )
            raise ValueError(f"Invalid code sample in {self.virtual_filepath}")
        if block.name == "guide-meta":
            match block.children:
                case (TextBlock(children=spans),):
                    return rx.el.p(
                        *self.transform_spans(spans), class_name="docs-page-meta"
                    )
            raise ValueError(f"Invalid page detail in {self.virtual_filepath}")
        if block.name == "guide-timeline":
            return rx.el.div(
                self._render_children(block.children), class_name="docs-timeline"
            )
        if block.name == "guide-links":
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
        if block.name == "guide-download":
            match block.children:
                case (
                    TextBlock(
                        children=(
                            LinkSpan(children=(TextSpan(text=label),), target=href),
                        )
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
        if block.name in {"guide-tabs", "guide-accordion", "guide-callout"}:
            sections = self._split_children_by_heading(block.children)
            if block.name == "guide-tabs":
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
                    for title, body in sections
                ]
            if block.name == "guide-callout":
                ((title, body),) = sections
                return callout(block.args[0], title, self._render_children(body))
            items = [
                (
                    re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-"),
                    title,
                    self._render_children(body),
                )
                for title, body in sections
            ]
            if block.name == "guide-tabs":
                return tabs(*items, label=" ".join(block.args))
            return accordion(*items)
        if block.name == "guide-frame":
            match block.children:
                case (
                    TextBlock(
                        children=(ImageSpan(children=(TextSpan(text=alt),), src=src),)
                    ),
                    TextBlock(children=(TextSpan(text=caption),)),
                ):
                    if image := re.fullmatch(
                        r"/docs/platform-guides/([\w-]+)\.png", src
                    ):
                        return frame(
                            image[1],
                            alt,
                            caption,
                            int(block.args[0]) if block.args else 960,
                        )
            raise ValueError(f"Invalid frame in {self.virtual_filepath}")
        if block.name in {"guide-card", "guide-cards"}:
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
                            guide_card(
                                title, description, href.removeprefix("/docs"), icon
                            )
                        )
                    case _:
                        raise ValueError(f"Invalid card in {self.virtual_filepath}")
            if block.name == "guide-card":
                (card,) = cards
                return card
            return rx.el.div(*cards, class_name="docs-link-cards")
        return super().directive(block)
