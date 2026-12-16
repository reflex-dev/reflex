"""Responsive property and event tables for component library pages."""

import reflex as rx
import reflex_components_internal as ui

from reflex_docs.component_reference import Entry
from reflex_docs.docgen_pipeline import render_inline_markdown


def _table(label: str, field: str, *rows: rx.Component) -> rx.Component:
    """Keep names and types together so descriptions stay visible on phones."""
    return rx.el.div(
        rx.el.table(
            rx.el.thead(
                rx.el.tr(
                    rx.el.th(
                        field,
                        scope="col",
                        class_name="w-[44%] sm:w-[32%]"
                        if field == "Prop"
                        else "w-[44%] sm:w-[40%]",
                    ),
                    rx.el.th(
                        "Type",
                        scope="col",
                        class_name="hidden sm:table-cell sm:w-[20%]",
                    )
                    if field == "Prop"
                    else rx.fragment(),
                    rx.el.th("Description", scope="col"),
                ),
                class_name="bg-muted/60 text-xs text-foreground",
            ),
            rx.el.tbody(*rows),
            aria_label=label,
            class_name="w-full table-fixed border-collapse text-left [&_th]:font-medium [&_th]:align-top [&_td]:align-top [&_:is(th,td)]:px-2.5 [&_:is(th,td)]:py-2 sm:[&_:is(th,td)]:px-3 [overflow-wrap:anywhere]",
        ),
        class_name="w-full mb-5 overflow-hidden rounded-lg border border-border",
    )


_BADGE = "inline-block max-w-full rounded-md bg-muted px-1.5 py-0.5 font-mono text-[11px] leading-4 text-muted-foreground"


def _type_badge(label: str) -> rx.Component:
    """Expose the complete annotation for abbreviated types."""
    short = (
        label.partition("[")[0]
        if label.startswith(("Sequence[", "Literal[", "dict[", "list["))
        else label
    )
    if short == label:
        return rx.el.span(label, class_name=_BADGE)
    return ui.tooltip(
        trigger=rx.el.button(
            short,
            type="button",
            aria_label=label,
            class_name=_BADGE
            + " cursor-help focus-visible:outline-2 focus-visible:outline-ring",
        ),
        content=rx.el.code(
            label, class_name="block max-w-64 text-xs [overflow-wrap:anywhere]"
        ),
        side="top",
    )


def _entry(entry: Entry, *, prop: bool = False) -> rx.Component:
    """Keep each definition and its optional example together."""
    name, label = entry.name, entry.label
    default, example = entry.default, entry.example
    # Large literal sets (e.g. Code Block languages) cannot fit in a tooltip.
    disclose = prop and len(label) > 100
    badge = label.partition("[")[0] if disclose else label
    return rx.el.tr(
        rx.el.th(
            rx.el.div(
                rx.el.code(
                    name,
                    class_name="min-w-0 font-mono text-xs leading-5 text-foreground",
                ),
                rx.el.span(badge, class_name=_BADGE + (" sm:hidden" if prop else ""))
                if label
                else rx.fragment(),
                class_name="flex flex-wrap items-center gap-x-2 gap-y-1",
            ),
            scope="row",
        ),
        rx.el.td(
            _type_badge(badge), class_name="hidden sm:table-cell text-xs leading-5"
        )
        if prop
        else rx.fragment(),
        rx.el.td(
            render_inline_markdown(
                entry.description, class_name="inline text-[13px] leading-5"
            )
            if "`" in entry.description or "](" in entry.description
            else entry.description,
            rx.el.span(
                f" Default · {default}", class_name="text-xs text-muted-foreground"
            )
            if default is not None
            else rx.fragment(),
            rx.el.details(
                rx.el.summary(
                    "Full type",
                    class_name="cursor-pointer text-xs font-medium text-muted-foreground hover:text-foreground",
                ),
                rx.el.code(
                    label,
                    class_name="mt-1 block whitespace-normal text-xs [overflow-wrap:anywhere]",
                ),
                custom_attrs={"data-type-details": "true"},
                class_name="mt-1",
            )
            if disclose
            else rx.fragment(),
            rx.el.details(
                rx.el.summary(
                    "Example",
                    class_name="cursor-pointer text-xs font-medium text-muted-foreground hover:text-foreground",
                ),
                rx.el.pre(
                    rx.el.code(example),
                    class_name="mt-2 rounded-lg bg-muted p-3 text-sm whitespace-pre-wrap text-foreground",
                ),
                class_name="mt-1",
            )
            if example
            else rx.fragment(),
            class_name="text-[13px] leading-5 text-foreground/75",
        ),
        class_name="border-t border-border hover:bg-muted/40",
    )


def property_table(label: str, entries: tuple[Entry, ...]) -> rx.Component:
    """Render configurable properties or a group of HTML attributes."""
    return _table(label, "Prop", *[_entry(p, prop=True) for p in entries])


def event_table(name: str, handlers: tuple[Entry, ...]) -> rx.Component:
    """Show component events and link to the inherited event triggers."""
    return rx.el.section(
        rx.heading(
            "Event Triggers",
            as_="h4",
            class_name="docs-heading mb-2 text-lg font-medium",
        ),
        _table(f"{name} events", "Event", *[_entry(h) for h in handlers])
        if handlers
        else rx.fragment(),
        rx.el.a(
            "Default event triggers",
            href="/docs/api-reference/event-triggers/",
            class_name="text-sm font-medium hover:underline",
        ),
        class_name="mt-6",
    )
