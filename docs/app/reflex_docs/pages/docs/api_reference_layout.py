"""Shared layout for API reference pages: classes, variables, commands and events."""

import dataclasses
import inspect
import io
import keyword
import re
import textwrap
import tokenize
from collections.abc import Sequence

import reflex as rx
from griffe import Docstring, Parser
from reflex_docgen import (
    FieldDocumentation,
    MethodDocumentation,
    generate_class_documentation,
)
from reflex_docgen.markdown import (
    Block,
    CodeBlock,
    DirectiveBlock,
    Document,
    HeadingBlock,
    ListBlock,
    TextBlock,
    parse_document,
)
from reflex_docgen.markdown._types import BoldSpan, CodeSpan, Span, TextSpan
from reflex_site_shared.components.blocks.code import code_copy_button
from reflex_site_shared.docs.markdown import _render_spans, _spans_to_plaintext

from reflex_docs.component_reference import portable_default
from reflex_docs.components.docpage.guides.renderer import GuideTransformer
from reflex_docs.docgen_pipeline import render_inline_markdown
from reflex_docs.templates.docpage import h1_comp, h2_comp

# How many rows of a long group stay in view above its "Show more" row.
VISIBLE_ROWS = 8

_SHELL_LANGUAGES = {"bash", "console", "shell"}
_CARD_TITLES = {"python": "Python", "dotenv": ".env"} | dict.fromkeys(
    _SHELL_LANGUAGES, "Terminal"
)
# Headings naming an event trigger or a special event, such as on_click or rx.redirect.
_MEMBER_NAME = re.compile(r"on_\w+|rx\.\w+")
# A command option's flags, then its value: a metavar or a bracketed list of choices.
_OPTION = re.compile(r"(?P<name>-.*?)(?: (?P<type>\[[^\]]+\]|[A-Z][A-Z_]*))?")
# From Python 3.12 on, the parts of an f-string are tokens of their own.
_STRING_START = {
    getattr(tokenize, name, None) for name in ("FSTRING_START", "TSTRING_START")
} - {None}
_STRING_END = {
    getattr(tokenize, name, None) for name in ("FSTRING_END", "TSTRING_END")
} - {None}
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")

# Links open every closed group around their target. React Router changes the hash
# without a hashchange event, so clicks are handled before it navigates.
_REVEAL_TARGET = rx.vars.FunctionStringVar.create(
    """(page) => {
        if (!page) return;
        let frame;
        const reveal = hash => {
            let target;
            try { target = document.getElementById(decodeURIComponent(hash.slice(1))); }
            catch { return; }
            if (!target || !page.contains(target)) return;
            for (let el = target.parentElement; el && el !== page; el = el.parentElement) {
                if (el.tagName === 'DETAILS') el.open = true;
            }
            cancelAnimationFrame(frame);
            frame = requestAnimationFrame(() => {
                frame = requestAnimationFrame(() => {
                    page.dataset.revealed = hash;
                    target.scrollIntoView({block: 'start'});
                });
            });
        };
        const onClick = event => {
            if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
            const link = event.target.closest?.('a[href*="#"]');
            if (link?.hash && link.pathname === location.pathname) reveal(link.hash);
        };
        const onNavigate = () => { if (location.hash) reveal(location.hash); };
        if (page.dataset.revealed !== location.hash) onNavigate();
        document.addEventListener('click', onClick, true);
        window.addEventListener('hashchange', onNavigate);
        return () => {
            cancelAnimationFrame(frame);
            document.removeEventListener('click', onClick, true);
            window.removeEventListener('hashchange', onNavigate);
        };
    }"""
)


def reference_page(*children: rx.Component) -> rx.Component:
    """Wrap a reference page so links can reach members inside closed groups.

    Args:
        children: The page's content.

    Returns:
        The styled page body.
    """
    return rx.el.div(
        *children,
        class_name="api-reference-detail min-w-0",
        custom_attrs={"ref": _REVEAL_TARGET},
    )


def _highlight(code: str, language: str) -> list[rx.Component | str]:
    """Color Python code, or mute the prompts of shell commands.

    Args:
        code: The code to color.
        language: The code's language; other languages stay plain.

    Returns:
        The code as text and colored spans.
    """
    if language in _SHELL_LANGUAGES:
        return [
            rx.el.span(part, class_name="api-code-comment") if part == "$ " else part
            for part in re.split(r"(?m)(^\$ )", code)
            if part
        ]
    if language != "python":
        return [code]
    lines = code.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    parts: list[rx.Component | str] = []
    end = 0
    nested = opened = 0
    for token in tokenize.generate_tokens(io.StringIO(code).readline):
        start = offsets[token.start[0] - 1] + token.start[1]
        if token.type in _STRING_START:
            opened = opened if nested else start
            nested += 1
            continue
        if token.type in _STRING_END:
            nested -= 1
            start = opened
        if nested:
            continue
        if token.type in _STRING_END:
            tone = "string"
        elif token.type == tokenize.COMMENT:
            tone = "comment"
        elif token.type == tokenize.STRING:
            tone = "string"
        elif keyword.iskeyword(token.string):
            tone = "keyword"
        else:
            continue
        if start > end:
            parts.append(code[end:start])
        end = offsets[token.end[0] - 1] + token.end[1]
        parts.append(rx.el.span(code[start:end], class_name=f"api-code-{tone}"))
    if end < len(code):
        parts.append(code[end:])
    return parts


def code_card(code: str, language: str = "python", title: str = "") -> rx.Component:
    """Render code on a card, with a file name and copy button when titled.

    Args:
        code: The code to show.
        language: The code's language.
        title: The file or language name above the code.

    Returns:
        The code card.
    """
    header = (
        rx.el.div(
            rx.el.span(title),
            code_copy_button(re.sub(r"(?m)^\$ ", "", code)),
            class_name="api-code-header",
        )
        if title
        else rx.fragment()
    )
    return rx.el.div(
        header,
        rx.el.pre(rx.el.code(*_highlight(code, language))),
        class_name="api-code",
    )


def example_card(code: str, language: str = "python") -> rx.Component:
    """Set a page's opening example on the grain surface.

    Args:
        code: The example, optionally starting with its file name in a comment.
        language: The example's language.

    Returns:
        The example under its file name, or the name of its language.
    """
    title = _CARD_TITLES.get(language, language.title())
    if match := re.match(r"# (\S+\.py)\n", code):
        title = match[1]
        code = code[match.end() :]
    return rx.el.div(
        code_card(code.strip(), language, title), class_name="docs-grain api-example"
    )


def permalink(name: str, slug: str) -> rx.Component:
    """Link to a row whose own name opens and closes it.

    Args:
        name: The row's name.
        slug: The row's anchor.

    Returns:
        A link shown beside the open row while it is hovered or focused.
    """
    return rx.el.a(
        "#", href=f"#{slug}", aria_label=f"Link to {name}", class_name="api-permalink"
    )


def toggle(
    label: str,
    *children: rx.Component,
    summary: rx.Component | None = None,
    size: str = "method",
    level: int = 3,
    is_open: bool = False,
) -> rx.Component:
    """Render a row that opens in place while its content stays in the HTML.

    Args:
        label: The row's name, which a method's or group's anchor is made from.
        children: The content shown when the row is open.
        summary: One line about the row.
        size: ``method`` for a member, ``group`` for a page section, or ``more``
            for the rest of a list.
        level: The heading level of the row's name, unless ``size`` is ``more``.
        is_open: Whether the row starts open.

    Returns:
        A native disclosure.
    """
    if size == "more":
        heading = rx.el.span(
            label, data_markdown_ignore="", class_name="api-toggle-label"
        )
    else:
        slug = label.lower().replace(" ", "-")
        tag = rx.el.h2 if level == 2 else rx.el.h3
        heading = tag(label, id=slug, class_name="api-toggle-label")
        # The summary is a control, so a link inside it would not be announced.
        children = (permalink(label, slug), *children)
    return rx.el.details(
        rx.el.summary(
            rx.el.div(heading, summary or rx.fragment(), class_name="min-w-0 flex-1"),
            rx.icon("plus", size=18, stroke_width=1.6, aria_hidden=True),
            rx.icon("minus", size=18, stroke_width=1.6, aria_hidden=True),
        ),
        rx.el.div(*children, class_name="api-toggle-body"),
        open=is_open,
        class_name=f"api-toggle api-toggle-{size}",
    )


def with_more(rows: Sequence[rx.Component], shown: int, noun: str) -> list:
    """Fold the end of a long list of rows into a "Show more" row.

    Args:
        rows: The rows in display order.
        shown: How many rows stay in view.
        noun: The plural name of what the rows describe.

    Returns:
        The rows in view, followed by the folded rest, if any.
    """
    rest = rows[shown:]
    if len(rest) < 2:
        return list(rows)
    return [
        *rows[:shown],
        toggle(f"Show {len(rest)} more {noun}", *rest, size="more"),
    ]


def reference_description(text: str) -> rx.Component:
    """Render a reference entry's prose.

    Args:
        text: The entry's Markdown description.

    Returns:
        The description.
    """
    return rx.el.div(render_inline_markdown(text), class_name="api-text")


def member_row(
    name: rx.Component | str,
    description: rx.Component | str,
    *,
    type_display: str = "",
    default: str | None = None,
    env_var: str = "",
) -> rx.Component:
    """Set a name and type beside a description and default value.

    Args:
        name: The member's name, or its heading when it has its own anchor.
        description: The member's rendered or Markdown description.
        type_display: The member's type.
        default: The default value as written, left out when it is None.
        env_var: The environment variable that overrides the member.

    Returns:
        The row, stacked on narrow screens.
    """
    if isinstance(name, str):
        name = rx.el.p(name, class_name="api-name")
    if isinstance(description, str):
        description = reference_description(description)
    details = [
        rx.el.div(rx.el.code(text, class_name="api-type"), class_name="api-type")
        for text in (type_display, env_var)
        if text
    ]
    if default is not None:
        description = rx.fragment(
            description,
            rx.el.p(
                rx.el.span("Default ", data_markdown_ignore=""),
                rx.el.code(default),
                class_name="api-default",
            ),
        )
    return rx.el.div(
        rx.el.div(name, *details, class_name="api-row-name"),
        rx.el.div(description, class_name="min-w-0"),
        class_name="api-row",
    )


def field_row(
    field: FieldDocumentation, env_var_prefix: str | None = None
) -> rx.Component:
    """Render a directly linkable class field or environment variable.

    Args:
        field: The documented field.
        env_var_prefix: Prefix of the field's environment variable override.

    Returns:
        The field's row.
    """
    slug = field.name.lower()
    default = portable_default(field.default)
    return member_row(
        rx.el.h3(
            rx.el.a(field.name, href=f"#{slug}"),
            id=slug,
            class_name="api-name",
        ),
        field.description or "",
        type_display=field.type_display,
        default=None if default == "None" else default,
        env_var=""
        if env_var_prefix is None
        else f"{env_var_prefix}{field.name.upper()}",
    )


def field_rows(
    fields: Sequence[FieldDocumentation],
    noun: str,
    *,
    featured: Sequence[str] = (),
    env_var_prefix: str | None = None,
) -> list[rx.Component]:
    """Render fields, keeping the most used ones in view.

    Args:
        fields: The documented fields.
        noun: The plural name of what the fields are.
        featured: Names to show first; without any, the first fields stay in view.
        env_var_prefix: Prefix of the fields' environment variable overrides.

    Returns:
        The field rows, with the rest of a long list folded.
    """
    names = [name for name in featured if any(f.name == name for f in fields)]
    ordered = sorted(
        fields,
        key=lambda f: names.index(f.name) if f.name in names else len(names),
    )
    return with_more(
        [field_row(field, env_var_prefix) for field in ordered],
        len(names) or VISIBLE_ROWS,
        noun,
    )


@dataclasses.dataclass(frozen=True)
class Parameter:
    """One parameter of a displayed signature, with its type and default as written."""

    name: str
    type_display: str = ""
    default: str | None = None


def signature_parts(signature: str) -> tuple[list[Parameter], str]:
    """Split a displayed signature without breaking nested types or strings.

    Args:
        signature: The signature after the method name, such as ``(a: int = 1) -> str``.

    Returns:
        The parameters, bare ``*`` and ``/`` markers included, and the return type.
    """
    parameters = []
    depth = 0
    start = 1
    marks: dict[str, int] = {}
    end = len(signature)
    for token in tokenize.generate_tokens(io.StringIO(signature).readline):
        if token.type != tokenize.OP:
            continue
        position = token.start[1]
        depth += token.string in {"(", "[", "{"}
        if depth == 1 and token.string in {":", "="}:
            marks.setdefault(token.string, position)
        if (depth == 1 and token.string in {",", ")"}) and signature[
            start:position
        ].strip():
            default_at = marks.get("=", position)
            type_at = marks.get(":", default_at)
            parameters.append(
                Parameter(
                    name=signature[start:type_at].strip(),
                    type_display=signature[type_at + 1 : default_at].strip(),
                    default=signature[default_at + 1 : position].strip()
                    if "=" in marks
                    else None,
                )
            )
        if depth == 1 and token.string == ",":
            start = position + 1
            marks = {}
        depth -= token.string in {")", "]", "}"}
        if depth == 0:
            end = position + 1
            break
    return parameters, signature[end:].strip().removeprefix("->").strip()


def compact_signature(name: str, parameters: Sequence[Parameter], returns: str) -> str:
    """Write a call with its parameter names; their types are listed below it.

    Args:
        name: The method's name.
        parameters: The method's parameters.
        returns: The method's return type.

    Returns:
        The call, wrapped to fit a phone.
    """
    arrow = f" -> {returns}" if returns not in {"", "None"} else ""
    names = ", ".join(parameter.name for parameter in parameters)
    if len(name) + len(names) <= 40:
        return f"{name}({names}){arrow}"
    lines = textwrap.fill(
        names + ",", 34, initial_indent="    ", subsequent_indent="    "
    )
    return f"{name}(\n{lines}\n){arrow}"


def detail_group(title: str, *rows: rx.Component) -> rx.Component:
    """Label a method's parameters, results or errors.

    Args:
        title: The group's label.
        rows: The group's entries.

    Returns:
        The labelled group.
    """
    return rx.el.div(rx.el.h4(title, class_name="api-label"), *rows)


def method_details(cls: type, method: MethodDocumentation) -> list[rx.Component]:
    """Render a method's signature, notes, parameters, results and errors.

    Args:
        cls: The class that defines the method.
        method: The method's documentation.

    Returns:
        The details below the method's summary.
    """
    parameters, returns = signature_parts(method.signature)
    sections = {}
    notes = []
    for section in Docstring(inspect.getdoc(getattr(cls, method.name)) or "").parse(
        Parser.google, warn_unknown_params=False, warn_missing_types=False
    ):
        if section.kind.value == "text":
            notes.append(section.value)
        else:
            sections[section.kind.value] = section.value
    described = {
        entry.name.lstrip("*"): entry.description
        for entry in sections.get("parameters", ())
    }
    _, _, note = "\n\n".join(notes).partition("\n\n")
    blocks = [
        code_card(compact_signature(method.name, parameters, returns)),
        *([reference_description(note)] if note else []),
    ]
    if rows := [
        member_row(
            parameter.name,
            described.get(parameter.name.lstrip("*"), ""),
            type_display=parameter.type_display,
            default=parameter.default,
        )
        for parameter in parameters
        if parameter.name not in {"*", "/"}
    ]:
        blocks.append(detail_group("Parameters", *rows))
    for kind, title in (("returns", "Returns"), ("yields", "Yields")):
        if kind in sections:
            blocks.append(
                detail_group(
                    title,
                    *(
                        reference_description(entry.description)
                        for entry in sections[kind]
                    ),
                )
            )
    if "raises" in sections:
        blocks.append(
            detail_group(
                "Raises",
                *(
                    member_row(str(entry.annotation or ""), entry.description)
                    for entry in sections["raises"]
                ),
            )
        )
    return blocks


def method_section(
    cls: type, method: MethodDocumentation, *, is_open: bool = False
) -> rx.Component:
    """Render a method as a row that opens to its documentation.

    Args:
        cls: The class that defines the method.
        method: The method's documentation.
        is_open: Whether the row starts open.

    Returns:
        The method's row.
    """
    summary, _, _ = (method.description or "").partition("\n\n")
    return toggle(
        method.name,
        *method_details(cls, method),
        summary=reference_description(summary) if summary else None,
        is_open=is_open,
    )


def _split_sentence(
    spans: tuple[Span, ...],
) -> tuple[tuple[Span, ...], tuple[Span, ...]]:
    """Split a paragraph after its first sentence.

    Args:
        spans: The paragraph's inline content.

    Returns:
        The first sentence, and the rest of the paragraph.
    """
    for index, span in enumerate(spans):
        if isinstance(span, TextSpan) and (match := _SENTENCE_END.search(span.text)):
            return (
                (*spans[:index], TextSpan(text=span.text[: match.start()])),
                (TextSpan(text=span.text[match.end() :]), *spans[index + 1 :]),
            )
    return spans, ()


def _is_member(block: Block) -> bool:
    """Whether a block is the heading of an event trigger or special event.

    Args:
        block: The block to check.

    Returns:
        True for a heading that only names a member.
    """
    return isinstance(block, HeadingBlock) and bool(
        _MEMBER_NAME.fullmatch(_spans_to_plaintext(block.children))
    )


def group_members(blocks: Sequence[Block]) -> tuple[Block, ...]:
    """Nest each member heading and its content in a directive of its own.

    Members that are the page's own sections start open, since their examples act on
    each other. Below a section, only the first one does, and a long list is folded.

    Args:
        blocks: The document's blocks.

    Returns:
        The blocks in their original order, with members grouped.
    """
    grouped: list[Block] = []
    members: list[DirectiveBlock] = []
    level = 0

    def flush() -> None:
        """Add the current run of members to the document."""
        rest = members[VISIBLE_ROWS:] if level > 2 else []
        if len(rest) > 1:
            del members[VISIBLE_ROWS:]
        else:
            rest = []
        grouped.extend(members)
        if rest:
            grouped.append(
                DirectiveBlock(name="api-more", args=(), children=tuple(rest))
            )
        members.clear()

    for block in blocks:
        if isinstance(block, HeadingBlock) and _is_member(block):
            level = block.level
            args = ("open",) if level <= 2 or not members else ()
            members.append(
                DirectiveBlock(name="api-member", args=args, children=(block,))
            )
        elif members and not (isinstance(block, HeadingBlock) and block.level <= level):
            members[-1] = dataclasses.replace(
                members[-1], children=(*members[-1].children, block)
            )
        else:
            flush()
            grouped.append(block)
    flush()
    return tuple(grouped)


class ReferenceTransformer(GuideTransformer):
    """Render reference Markdown with the rows and cards of class pages."""

    def __init__(self, virtual_filepath: str = "", filename: str = "") -> None:
        """Start before the document's first section.

        Args:
            virtual_filepath: Stable document identity used by executable blocks.
            filename: The source filename included in execution errors.
        """
        super().__init__(virtual_filepath=virtual_filepath, filename=filename)
        self._in_introduction = True

    def transform(self, document: Document) -> rx.Component:
        """Render a document with its members as rows.

        Args:
            document: The parsed document.

        Returns:
            The rendered content.
        """
        return super().transform(
            dataclasses.replace(document, blocks=group_members(document.blocks))
        )

    def heading(self, block: HeadingBlock) -> rx.Component:
        """Render a heading, noting where the introduction ends.

        Args:
            block: The heading.

        Returns:
            The rendered heading.
        """
        self._in_introduction = self._in_introduction and block.level == 1
        return super().heading(block)

    def text_block(self, block: TextBlock) -> rx.Component:
        """Render a paragraph, or a label when it is a single strong phrase.

        Args:
            block: The paragraph.

        Returns:
            The rendered paragraph.
        """
        match block.children:
            case (BoldSpan(children=children),):
                return rx.el.p(*_render_spans(children), class_name="api-label")
            case _:
                return super().text_block(block)

    def code_block(self, block: CodeBlock) -> rx.Component:
        """Set the opening example on grain and other samples on titled cards.

        Args:
            block: The code block.

        Returns:
            The rendered code or demo.
        """
        language = block.language or "text"
        if not block.flags:
            if self._in_introduction:
                self._in_introduction = False
                return example_card(block.content, language)
            if language == "python":
                return code_card(block.content.strip(), title="Python")
            if language in _SHELL_LANGUAGES:
                return code_card(block.content.strip(), language)
        return super().code_block(block)

    def list_block(self, block: ListBlock) -> rx.Component:
        """Render a list of named entries as rows.

        Args:
            block: The list.

        Returns:
            The rows, or an ordinary list.
        """
        rows = [self._entry_row(item.children) for item in block.items]
        if all(rows):
            return rx.el.div(*rows, class_name="api-rows")
        return super().list_block(block)

    def directive(self, block: DirectiveBlock) -> rx.Component:
        """Render the groups made by ``group_members``.

        Args:
            block: The directive.

        Returns:
            The rendered directive.
        """
        match block.name:
            case "api-member":
                return self._member(block)
            case "api-more":
                return toggle(
                    f"Show {len(block.children)} more events",
                    self._render_children(block.children),
                    size="more",
                )
            case _:
                return super().directive(block)

    def _member(self, block: DirectiveBlock) -> rx.Component:
        """Render a member with the first sentence of its text in view.

        Args:
            block: The member's heading and content.

        Returns:
            The member's row.
        """
        self._in_introduction = False
        heading, *body = block.children
        summary = None
        if body and isinstance(body[0], TextBlock):
            sentence, rest = _split_sentence(body[0].children)
            summary = rx.el.p(*_render_spans(sentence), class_name="api-text")
            body[:1] = [TextBlock(children=rest)] if rest else []
        return toggle(
            _spans_to_plaintext(heading.children),
            self._render_children(tuple(body)),
            summary=summary,
            level=heading.level,
            is_open="open" in block.args,
        )

    def _entry_row(self, blocks: tuple[Block, ...]) -> rx.Component | None:
        """Render a list item written as a name, a colon and a description.

        Args:
            blocks: The list item's content.

        Returns:
            The entry's row, or None for any other list item.
        """
        match blocks:
            case (
                TextBlock(
                    children=(
                        CodeSpan() | BoldSpan() as name,
                        TextSpan(text=text),
                        *spans,
                    )
                ),
                *body,
            ) if text.startswith(":"):
                pass
            case _:
                return None
        label = _spans_to_plaintext((name,))
        type_display = ""
        if match := _OPTION.fullmatch(label):
            label = match["name"]
            type_display = (match["type"] or "").strip("[]").replace("|", " | ")
        description = [TextSpan(text=text[1:].lstrip()), *spans]
        default = None
        match description:
            case [*_, TextSpan(text=text), CodeSpan(code=default)] if text.endswith(
                "Default: "
            ):
                description[-2:] = [TextSpan(text=text.removesuffix("Default: "))]
            case _:
                default = None
        return member_row(
            label,
            rx.el.div(
                rx.el.p(*_render_spans(tuple(description))),
                *(self.transform_block(child) for child in body),
                class_name="api-text",
            ),
            type_display=type_display,
            default=default,
        )


class ReferencePageTransformer(ReferenceTransformer):
    """Render a whole Markdown page, such as Event Triggers, in the reference layout."""

    def transform(self, document: Document) -> rx.Component:
        """Render a document as a reference page.

        Args:
            document: The parsed document.

        Returns:
            The rendered page body.
        """
        return reference_page(super().transform(document))


def render_reference(source: str) -> rx.Component:
    """Render reference Markdown that is part of a page.

    Args:
        source: The Markdown source.

    Returns:
        The rendered content.
    """
    return ReferenceTransformer().transform(parse_document(source))


# Members shown first, for classes whose own order starts with rarely used ones.
_FEATURED = {
    rx.App: (
        "style",
        "stylesheets",
        "reset_style",
        "head_components",
        "html_lang",
        "toaster",
        "enable_state",
        "backend_exception_handler",
        "add_page",
        "get_load_events",
        "modify_state",
    )
}


def generate_class_reference(
    cls: type, env_var_prefix: str | None = None, public_name: str = ""
) -> tuple[list[tuple[int, str]], rx.Component]:
    """Build a class page listing every documented member.

    Args:
        cls: The class to document.
        env_var_prefix: Prefix of the class's environment variable overrides.
        public_name: The name users reach the class by, such as ``rx.State``.

    Returns:
        The table of contents, with fields under one entry, and the page body.
    """
    doc = generate_class_documentation(cls)
    featured = _FEATURED.get(cls, ())
    description = doc.description or ""
    toc = [(1, cls.__name__)]
    sections = []
    for title, fields in (("Class Fields", doc.class_fields), ("Fields", doc.fields)):
        if fields:
            toc.append((2, title))
            sections.extend([
                h2_comp(text=title),
                *field_rows(
                    fields, "fields", featured=featured, env_var_prefix=env_var_prefix
                ),
            ])
    if doc.methods:
        methods = sorted(
            doc.methods,
            key=lambda m: (
                featured.index(m.name) if m.name in featured else len(featured)
            ),
        )
        toc.extend([(2, "Methods"), *((3, method.name) for method in methods)])
        sections.extend([
            h2_comp(text="Methods"),
            *(
                method_section(cls, method, is_open=index == 0)
                for index, method in enumerate(methods)
            ),
        ])
    return toc, reference_page(
        h1_comp(text=cls.__name__),
        rx.el.p(doc.name, class_name="api-path"),
        render_reference(description),
        *(
            []
            if "```" in description
            else [example_card(import_example(cls, public_name))]
        ),
        *sections,
    )


def import_example(cls: type, public_name: str = "") -> str:
    """Write the code that brings a class into a module.

    Args:
        cls: The class to import.
        public_name: The name users reach the class by, such as ``rx.State``.

    Returns:
        The import, followed by the class when it is reached through ``rx``.
    """
    if public_name.startswith("rx."):
        return f"import reflex as rx\n\n{public_name}"
    return f"from {cls.__module__} import {cls.__name__}"
