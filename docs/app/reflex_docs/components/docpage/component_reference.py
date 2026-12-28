"""Responsive property and event tables for component library pages."""

import math

import reflex as rx
import reflex_components_internal as ui

from reflex_docs.component_reference import Entry
from reflex_docs.docgen_pipeline import render_inline_markdown

_MONO_CHARACTER_WIDTH = 7.8
_COLUMN_GAP = 16


def reference_heading(text: str, *, anchored: bool = False) -> rx.Component:
    """Render a heading inside one component's reference.

    Args:
        text: The heading's text.
        anchored: Whether the page's table of contents links to the heading.

    Returns:
        The heading, one level below the component's name.
    """
    return rx.el.h4(
        text,
        id=text.lower().replace(" ", "-") if anchored else None,
        class_name="docs-heading docs-reference-title",
    )


def disclosure(label: str, *children: rx.Component) -> rx.Component:
    """Collapse secondary reference content behind a full-width row.

    The content stays in the prerendered page, so it remains searchable.

    Args:
        label: The row's text.
        children: The content to reveal.

    Returns:
        A native disclosure, operable from the keyboard.
    """
    return rx.el.details(
        rx.el.summary(label),
        *children,
        class_name="docs-disclosure",
    )


def _column_width(texts: list[str], smallest: int, largest: int) -> str:
    """Fit a column to its longest unbreakable monospace word.

    Args:
        texts: The column's cell texts.
        smallest: The narrowest width, in pixels.
        largest: The widest width, in pixels.

    Returns:
        The column's CSS width.
    """
    longest = max((len(word) for text in texts for word in text.split()), default=0)
    width = math.ceil(longest * _MONO_CHARACTER_WIDTH) + _COLUMN_GAP
    return f"{min(max(width, smallest), largest)}px"


def reference_table(
    label: str,
    headers: tuple[str, ...],
    rows: list[rx.Component],
    name_width: str = "152px",
    type_width: str = "96px",
) -> rx.Component:
    """Render open rows separated by hairlines, stacked on phones.

    Args:
        label: The table's accessible name.
        headers: The column headings, ending with the description.
        rows: The body rows.
        name_width: The first column's width on wide screens.
        type_width: The middle column's width on wide screens.

    Returns:
        The table.
    """
    return rx.el.table(
        rx.el.thead(rx.el.tr(*[rx.el.th(header, scope="col") for header in headers])),
        rx.el.tbody(*rows),
        aria_label=label,
        style={"--docs-name-width": name_width, "--docs-type-width": type_width},
        class_name="docs-reference-table",
    )


def _short_type(label: str) -> str:
    """Abbreviate container and literal types, alone or in a union, to their names.

    Args:
        label: The complete type.

    Returns:
        The names outside the brackets, or an event's arguments unchanged.
    """
    if label.startswith("("):
        return label
    names, depth = "", 0
    for character in label:
        depth += character == "["
        if not depth:
            names += character
        depth -= character == "]"
    return names


def _is_disclosed(label: str) -> bool:
    """Whether a type, such as every Code Block language, cannot fit in a tooltip.

    Args:
        label: The complete type.

    Returns:
        True when the type needs its own disclosure at every width.
    """
    return len(label) > 100


def _type(label: str) -> rx.Component:
    """Show a type's short name and expose the complete annotation.

    Args:
        label: The complete type.

    Returns:
        The type, with a tooltip when it is abbreviated.
    """
    short = _short_type(label)
    if short == label or _is_disclosed(label):
        return rx.el.span(short, class_name="docs-reference-type")
    return ui.tooltip(
        trigger=rx.el.button(
            short,
            type="button",
            aria_label=label,
            class_name="docs-reference-type",
        ),
        content=rx.el.code(
            label, class_name="block max-w-64 text-xs [overflow-wrap:anywhere]"
        ),
        side="top",
    )


def _detail(
    label: str, content: rx.Component, class_name: str = "", **attrs: str
) -> rx.Component:
    """Collapse supporting detail inside a description.

    Args:
        label: The toggle's text.
        content: The detail to reveal.
        class_name: Extra classes for the disclosure.
        attrs: Data attributes for the disclosure.

    Returns:
        The inline disclosure.
    """
    return rx.el.details(
        rx.el.summary(label),
        content,
        custom_attrs=attrs,
        class_name=f"docs-reference-detail {class_name}".strip(),
    )


def _entry(entry: Entry, *, typed: bool) -> rx.Component:
    """Keep each definition with its default, complete type and example.

    Name, type, description and default are separate blocks, so text extracted
    from the page keeps them apart.

    Args:
        entry: The property or event.
        typed: Whether the table has a type column.

    Returns:
        The table row.
    """
    label = entry.label
    disclosed = _is_disclosed(label)
    # Tooltips need hover, so phones get literal options from a disclosure.
    literal = "Literal[" in label
    return rx.el.tr(
        rx.el.th(
            rx.el.code(entry.name),
            rx.el.div(
                _short_type(label) if literal or disclosed else label,
                data_markdown_ignore="",
                class_name="docs-reference-type sm:hidden",
            )
            if label
            else rx.fragment(),
            scope="row",
        ),
        rx.el.td(
            _type(label) if label else rx.fragment(),
            class_name="docs-reference-type-cell",
        )
        if typed
        else rx.fragment(),
        rx.el.td(
            render_inline_markdown(entry.description, class_name="inline")
            if "`" in entry.description or "](" in entry.description
            else entry.description,
            rx.el.div(
                rx.el.span("Default · ", data_markdown_ignore=""),
                rx.el.code(entry.default),
                class_name="docs-reference-default",
            )
            if entry.default is not None
            else rx.fragment(),
            _detail(
                "Full type",
                rx.el.code(label),
                "" if disclosed else "sm:hidden",
                **{"data-type-details": "true"},
            )
            if disclosed or literal
            else rx.fragment(),
            _detail("Example", rx.el.pre(rx.el.code(entry.example)))
            if entry.example
            else rx.fragment(),
        ),
    )


def _entry_table(
    label: str, headers: tuple[str, str], entries: tuple[Entry, ...]
) -> rx.Component:
    """Lay out properties or events with columns sized to their names.

    Args:
        label: The table's accessible name.
        headers: The headings of the name and type columns.
        entries: The rows.

    Returns:
        The table, without a type column when no entry has one.
    """
    typed = any(entry.label for entry in entries)
    return reference_table(
        label,
        (*(headers if typed else headers[:1]), "Description"),
        [_entry(entry, typed=typed) for entry in entries],
        _column_width([entry.name for entry in entries], 152, 240),
        _column_width([_short_type(entry.label) for entry in entries], 96, 136),
    )


def property_table(label: str, entries: tuple[Entry, ...]) -> rx.Component:
    """Render configurable properties or a group of HTML attributes.

    Args:
        label: The table's accessible name.
        entries: The properties.

    Returns:
        The table.
    """
    return _entry_table(label, ("Prop", "Type"), entries)


def event_table(
    name: str,
    handlers: tuple[Entry, ...],
    default_events: tuple[str, ...],
    *,
    anchored: bool = False,
) -> rx.Component:
    """Show component events and collapse the inherited event triggers.

    Args:
        name: The component's public name.
        handlers: The events specific to the component.
        default_events: The names of the inherited event triggers.
        anchored: Whether the page's table of contents links to the section.

    Returns:
        The event triggers section.
    """
    return rx.el.section(
        reference_heading("Event Triggers", anchored=anchored),
        _entry_table(f"{name} events", ("Event", "Arguments"), handlers)
        if handlers
        else rx.fragment(),
        disclosure(
            "Default event triggers",
            rx.el.div(
                *[rx.el.div(rx.el.code(event)) for event in default_events],
                class_name="docs-default-events",
            )
            if default_events
            else rx.fragment(),
            rx.el.a(
                "Read the event triggers reference",
                href="/api-reference/event-triggers/",
                class_name="docs-disclosure-link",
            ),
        ),
        class_name="docs-reference-section",
    )
