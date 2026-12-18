"""Utility functions for the component docs page."""

import hashlib
import importlib
import re
import textwrap
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import UnionType
from typing import Literal, Union, _GenericAlias, get_args, get_origin

import reflex as rx
import reflex_components_internal as ui
from reflex.components.base.fragment import Fragment
from reflex.components.component import Component
from reflex.components.radix.primitives.base import RadixPrimitiveComponent
from reflex.components.radix.themes.base import RadixThemesComponent
from reflex_components_core.el.elements.base import BaseHTML
from reflex_components_ui._agent_docs import events_markdown
from reflex_components_ui._reference import (
    EventReference,
    PartReference,
    PropReference,
    part_references,
)
from reflex_docgen import PropDocumentation
from reflex_site_shared.components.docs_api import (
    docs_api_cell,
    docs_api_row,
    docs_api_table,
)

from reflex_docs.component_reference import (
    Entry,
    component_documentation,
    component_reference,
    is_plain_html_element,
    prop_entry,
    shared_html_props,
)
from reflex_docs.component_reference import display_name as component_display_name
from reflex_docs.components.docpage.component_reference import (
    event_table,
    property_table,
)
from reflex_docs.docgen_pipeline import (
    get_docgen_toc,
    render_docgen_document,
    render_inline_markdown,
    render_markdown,
)
from reflex_docs.pages.docs.metadata import (
    component_title_name,
    truncate_meta_description,
)
from reflex_docs.pages.docs.ui_differences import differences_markdown
from reflex_docs.templates.docpage import docpage, h2_comp, h3_comp
from reflex_docs.utils.library import prop_value_type


def get_id(identity: str) -> str:
    """Derive a stable state variable name from a property-control identity.

    Args:
        identity: Qualified component, property and control kind.

    Returns:
        A valid state variable name independent of page evaluation order.
    """
    return "a_" + hashlib.sha256(identity.encode()).hexdigest()


class PropDocsState(rx.State):
    """Container for dynamic vars used by the prop docs."""


# The components whose styling props a page can preview with live controls. The
# rx.ui components share the props of these and list them in a compact table.
INTERACTIVE_BASES = (RadixThemesComponent, RadixPrimitiveComponent)


def _ensure_prop_var(name: str, type_: type, default: object) -> None:
    """Register a property-control variable once, including its setter.

    Args:
        name: Stable state variable name.
        type_: Control value type.
        default: Initial control value.
    """
    if name not in PropDocsState.__fields__:
        PropDocsState.add_var(name, type_, default)
        PropDocsState._create_setter(name, getattr(PropDocsState, name))


EXCLUDED_COMPONENTS = [
    "Theme",
    "ThemePanel",
    "DrawerRoot",
    "DrawerTrigger",
    "DrawerOverlay",
    "DrawerPortal",
    "DrawerContent",
    "DrawerClose",
    "Container",
    "Spacer",
    "Skeleton",
    "Section",
    "Tooltip",
]


_PILL_BTN_BASE_CLASS = (
    "docs-api-option inline-flex min-h-10 min-w-10 cursor-pointer items-center "
    "justify-center rounded-full border border-transparent px-3 text-sm font-normal "
    "transition-colors motion-reduce:transition-none focus-visible:outline-2 "
    "focus-visible:outline-offset-2 focus-visible:outline-ring"
)
_PILL_BTN_CLASS = (
    f"{_PILL_BTN_BASE_CLASS} bg-muted text-muted-foreground "
    "hover:bg-accent-hover hover:text-foreground"
)
_PILL_BTN_ACTIVE_CLASS = (
    f"{_PILL_BTN_BASE_CLASS} bg-primary text-primary-foreground hover:bg-primary-hover"
)
# Display names for components whose class name is a Python keyword.

_DEFAULT_EVENT_TRIGGERS_URL = "https://reflex.dev/docs/api-reference/event-triggers/"

OTHER_ELEMENTS_TITLE = "Other elements"

_API_HEADING_CLASS = (
    "docs-heading font-heading text-lg font-medium leading-tight "
    "tracking-[-0.015em] text-foreground"
)


def _pill_button(label: str, active, on_click) -> rx.Component:
    return rx.el.button(
        label,
        type="button",
        aria_pressed=active,
        on_click=on_click,
        class_name=rx.cond(active, _PILL_BTN_ACTIVE_CLASS, _PILL_BTN_CLASS),
    )


def _pill_row(values, var, setter) -> rx.Component:
    return rx.el.div(
        *[_pill_button(v, var == v, setter(v)) for v in values],
        class_name="flex min-w-0 flex-wrap gap-2",
    )


def _bool_pills(var, setter) -> rx.Component:
    return rx.el.div(
        _pill_button("false", ~var, setter(False)),
        _pill_button("true", var, setter(True)),
        class_name="flex min-w-0 flex-wrap gap-2",
    )


def render_select(prop: PropDocumentation, component: type[Component], prop_dict: dict):
    if (
        not safe_issubclass(component, INTERACTIVE_BASES)
        or component.__name__ in EXCLUDED_COMPONENTS
    ):
        return rx.fragment()
    if not safe_issubclass(get_origin(prop.type), rx.Var):
        return rx.fragment()
    type_ = prop_value_type(component, prop)

    try:
        if issubclass(type_, bool) and prop.name not in [
            "open",
            "checked",
            "as_child",
            "default_open",
            "default_checked",
        ]:
            name = get_id(
                f"{component.__module__}.{component.__qualname__}.{prop.name}"
            )
            default = prop.name == "loading" and component.__name__ == "Spinner"
            _ensure_prop_var(name, bool, default)
            var = getattr(PropDocsState, name)
            setter = getattr(PropDocsState, f"set_{name}")
            prop_dict[prop.name] = var
            return _bool_pills(var, setter)
    except TypeError:
        pass

    type_origin = get_origin(type_)
    if not isinstance(type_, (_GenericAlias, UnionType)) or (
        type_origin not in (Literal, Union, UnionType)
    ):
        return rx.fragment()
    # For the Union[Literal, Breakpoints] type
    if type_origin in (Union, UnionType):
        if not all(
            getattr(arg, "__name__", "") in ["Literal", "Breakpoints"]
            for arg in type_.__args__
        ):
            return rx.fragment()
        else:
            # Get the literal values
            literal_values = [
                str(lit_arg)
                for arg in type_.__args__
                if get_origin(arg) is Literal
                for lit_arg in arg.__args__
                if str(lit_arg) != ""
            ]
            option = literal_values[0]
            name = get_id(
                f"{component.__module__}.{component.__qualname__}.{prop.name}"
            )
            _ensure_prop_var(name, str, option)
            var = getattr(PropDocsState, name)
            setter = getattr(PropDocsState, f"set_{name}")
            prop_dict[prop.name] = var
            return _pill_row(literal_values, var, setter)
    # Get the first non-empty option.
    non_empty_args = [a for a in type_.__args__ if str(a) != ""]
    option = non_empty_args[0] if non_empty_args else type_.__args__[0]
    name = get_id(f"{component.__module__}.{component.__qualname__}.{prop.name}")
    _ensure_prop_var(name, str, option)
    var = getattr(PropDocsState, name)
    setter = getattr(PropDocsState, f"set_{name}")
    prop_dict[prop.name] = var

    if prop.name == "color_scheme":
        return ui.popover(
            trigger=rx.el.button(
                rx.el.span(var, class_name="text-sm font-medium"),
                ui.icon("ArrowDown01Icon"),
                type="button",
                class_name=(
                    "inline-flex h-8 w-32 cursor-pointer items-center justify-between "
                    "rounded-md border border-border bg-background px-2.5 text-muted-foreground "
                    "transition-colors hover:border-border hover:bg-muted "
                    "hover:text-foreground focus-visible:outline-none "
                    "focus-visible:ring-2 focus-visible:ring-border-strong"
                ),
            ),
            content=rx.box(
                *[
                    rx.box(
                        rx.icon(
                            "check",
                            size=15,
                            display=rx.cond(var == color, "block", "none"),
                            class_name="text-gray-12 absolute top-1/2 left-1/2 translate-x-[-50%] translate-y-[-50%]",
                        ),
                        bg=f"var(--{color}-9)",
                        on_click=PropDocsState.setvar(f"{name}", color),
                        border=rx.cond(
                            var == color,
                            "2px solid var(--gray-12)",
                            "2px solid transparent",
                        ),
                        class_name="relative shrink-0 rounded-md size-8 cursor-pointer box-border",
                    )
                    for color in list(map(str, type_.__args__))
                    if color != ""
                ],
                class_name="grid grid-cols-[repeat(6,2rem)] gap-3 p-3",
            ),
            align="start",
            class_name="w-fit",
        )
    literal_values = [str(a) for a in type_.__args__ if str(a) != ""]
    return _pill_row(literal_values, var, setter)


def safe_issubclass(cls, class_or_tuple):
    try:
        return issubclass(cls, class_or_tuple)
    except TypeError:
        return False


def generate_props(
    props: tuple[PropDocumentation, ...],
    component: type[Component],
    previews: dict[str, str],
    display_name: str,
    entries: tuple[Entry, ...],
) -> rx.Component:
    prop_list = list(props)
    if not entries:
        return rx.box(
            rx.heading("Props", as_="h4", class_name=_API_HEADING_CLASS),
            rx.text(
                "No component-specific props",
                class_name="text-sm font-normal leading-6 text-muted-foreground",
            ),
            class_name="flex flex-col overflow-x-auto justify-start py-2 w-full",
        )

    prop_dict = {}

    is_interactive = True
    if (
        not issubclass(component, INTERACTIVE_BASES)
        or component.__name__ in EXCLUDED_COMPONENTS
    ):
        is_interactive = False

    styling_props = {
        "variant",
        "size",
        "color_scheme",
        "radius",
        "high_contrast",
        "loading",
        "disabled",
        "weight",
        "align",
        "justify",
        "direction",
        "orientation",
    }

    # Props that a specific component visually ignores (e.g. CSS overrides
    # or deprecated HTML attributes), so we hide them from the interactive
    # controls to avoid confusion.
    per_component_skip = {
        "Center": {"align", "justify"},
        "TableRoot": {"align"},
        "TableCell": {"align"},
        "TableRowHeaderCell": {"align"},
        "TableColumnHeaderCell": {"align"},
        "AccordionRoot": {"orientation"},
        "SegmentedControlRoot": {"color_scheme"},
    }
    skip_props = per_component_skip.get(component.__name__, set())

    # Default props to apply to a component's interactive preview when the user
    # hasn't overridden them via a control. E.g. rx.heading defaults to <h1>;
    # force <h2> so the Heading docs page keeps a single (title) <h1> for SEO.
    preview_prop_defaults = {
        "Heading": {"as_": "h2"},
    }

    interactive_controls: list[tuple[PropDocumentation, rx.Component]] = []
    if is_interactive:
        for prop in prop_list:
            if prop.name.startswith("on_"):
                continue
            if prop.name not in styling_props or prop.name in skip_props:
                continue
            control = render_select(prop, component, prop_dict)
            if not isinstance(control, Fragment):
                interactive_controls.append((prop, control))

    comp: rx.Component
    try:
        if component.__name__ in previews:
            comp = eval(previews[component.__name__])(**prop_dict)

        elif not is_interactive:
            comp = rx.fragment()

        else:
            try:
                defaults = preview_prop_defaults.get(component.__name__, {})
                # prop_dict (user-selected controls) wins over defaults.
                preview_props = {**defaults, **prop_dict}
                comp = rx.vstack(component.create("Preview", **preview_props))
            except Exception:
                comp = rx.fragment()
            if "data" in component.__name__.lower():
                print(
                    "Data components cannot be created without a data source. Skipping interactive example."
                )
                comp = rx.fragment()
    except Exception as e:
        print(f"Failed to create component {component.__name__}, error: {e}")
        comp = rx.fragment()

    if not isinstance(comp, Fragment) and interactive_controls:
        component_call = display_name or f"rx.{component.__name__.lower()}"
        highlighted = {
            "variant",
            "size",
            "color_scheme",
            "radius",
            "high_contrast",
            "loading",
            "disabled",
            "weight",
            "align",
            "justify",
            "direction",
            "orientation",
        }
        bool_excluded = {
            "open",
            "checked",
            "as_child",
            "default_open",
            "default_checked",
        }

        def _is_bool_prop(p: PropDocumentation) -> bool:
            try:
                inner = get_args(p.type)[0]
                return safe_issubclass(inner, bool) and p.name not in bool_excluded
            except Exception:
                return False

        line_class = "font-mono text-sm whitespace-pre"
        kw_class = "text-foreground"
        str_class = "text-orange-11"
        bool_class = "text-blue-11"
        prop_name_class = "text-foreground"
        token_re = re.compile(
            r'(rx\.[\w.]+)|("[^"]*")|(\b(?:True|False|None)\b)|(\b\d+(?:\.\d+)?\b)|(\w+)|(\s+)|(.)'
        )

        def _render_static_line(line: str) -> rx.Component:
            if not line.strip():
                return rx.el.div(class_name=line_class + " min-h-[1em]")
            children: list = []
            for m in token_re.finditer(line):
                kw, s, b, n, ident, ws, other = m.groups()
                if kw is not None:
                    children.append(rx.el.span(kw, class_name=kw_class))
                elif s is not None:
                    children.append(rx.el.span(s, class_name=str_class))
                elif b is not None:
                    children.append(rx.el.span(b, class_name=bool_class))
                elif n is not None:
                    children.append(rx.el.span(n, class_name=bool_class))
                elif ident is not None:
                    children.append(ident)
                elif ws is not None:
                    children.append(ws)
                else:
                    children.append(other)
            return rx.el.div(*children, class_name=line_class)

        def _py_bool(var):
            return rx.cond(var, "True", "False")

        def _render_dynamic_prop(indent: str, p, var) -> rx.Component:
            if _is_bool_prop(p):
                return rx.el.div(
                    indent,
                    rx.el.span(p.name, class_name=prop_name_class),
                    "=",
                    rx.el.span(_py_bool(var), class_name=bool_class),
                    ",",
                    class_name=line_class,
                )
            return rx.el.div(
                indent,
                rx.el.span(p.name, class_name=prop_name_class),
                "=",
                rx.el.span('"', var, '"', class_name=str_class),
                ",",
                class_name=line_class,
            )

        preview_source = previews.get(component.__name__, "")
        code_children: list[rx.Component] = []
        used_preview = False

        if preview_source:
            src = preview_source.strip()
            m = re.match(r"^lambda\s+\*\*props\s*:\s*", src)
            if m:
                src = src[m.end() :]
            src = textwrap.dedent(src).rstrip()
            for line in src.split("\n"):
                if "**props" not in line:
                    code_children.append(_render_static_line(line))
                    continue
                # Split the line around the **props token.
                match = re.search(r"\*\*props\s*,?\s*", line)
                before = line[: match.start()] if match else line
                after = line[match.end() :] if match else ""
                base_indent = len(line) - len(line.lstrip())
                inline = bool(before.strip())
                # Compute prop-line indent: 4 deeper than the line's own
                # indent when the **props was inline; otherwise reuse the
                # line's indent (multi-line preview format).
                prop_indent = " " * (base_indent + 4 if inline else base_indent)
                if inline:
                    trimmed_before = before.rstrip()
                    if not trimmed_before.endswith(","):
                        trimmed_before += ","
                    code_children.append(_render_static_line(trimmed_before))
                for p, _ in interactive_controls:
                    if p.name not in highlighted:
                        continue
                    var = prop_dict.get(p.name)
                    if var is None:
                        continue
                    code_children.append(_render_dynamic_prop(prop_indent, p, var))
                trimmed_after = after.lstrip(", \t")
                if inline and trimmed_after.strip():
                    closing_indent = " " * base_indent
                    code_children.append(
                        _render_static_line(closing_indent + trimmed_after)
                    )
            used_preview = True

        if not used_preview:
            code_children.append(
                rx.el.div(
                    rx.el.span(component_call, class_name=kw_class),
                    "(",
                    class_name=line_class,
                )
            )
            for p, _ in interactive_controls:
                if p.name not in highlighted:
                    continue
                var = prop_dict.get(p.name)
                if var is None:
                    continue
                code_children.append(_render_dynamic_prop("    ", p, var))
            code_children.append(rx.el.div(")", class_name=line_class))

        interactive_component = rx.el.div(
            rx.el.div(
                comp,
                class_name=(
                    "docs-api-preview flex flex-col items-center justify-center p-6 flex-1 "
                    "bg-muted border-b lg:border-b-0 lg:border-r "
                    "border-border-subtle min-w-0 overflow-x-auto"
                ),
            ),
            rx.el.div(
                *code_children,
                class_name="flex-1 p-4 bg-background min-w-0 overflow-x-auto",
            ),
            class_name=(
                "docs-api-playground flex min-w-0 flex-col lg:flex-row w-full rounded-[20px] border "
                "border-border-subtle overflow-hidden"
            ),
        )
    else:
        interactive_component = rx.fragment()

    controls_panel: rx.Component = rx.fragment()
    if not isinstance(comp, Fragment) and interactive_controls:
        controls_panel = rx.el.div(
            *[
                rx.el.div(
                    rx.code(
                        prop.name,
                        class_name="code-style text-nowrap leading-normal text-muted-foreground",
                    ),
                    control,
                    role="group",
                    aria_label=f"{prop.name} options",
                    class_name=(
                        "grid min-w-0 grid-cols-1 items-start gap-3 "
                        "border-b border-border-subtle px-5 py-4 last:border-b-0 "
                        "sm:grid-cols-[8rem_minmax(0,1fr)] sm:gap-4"
                    ),
                )
                for prop, control in interactive_controls
            ],
            class_name=(
                "docs-api-controls mb-4 w-full min-w-0 overflow-hidden rounded-[20px] border "
                "border-border-subtle bg-background"
            ),
        )

    return rx.vstack(
        interactive_component,
        controls_panel,
        rx.heading(
            "Props",
            as_="h4",
            class_name=f"{_API_HEADING_CLASS} mt-4 mb-2 text-left self-start",
        ),
        property_table(f"{display_name} props", entries),
        width="100%",
        align="stretch",
    )


def generate_valid_children(comp: type[Component]) -> rx.Component:
    if not comp._valid_children:
        return rx.text("")

    valid_children = [
        rx.code(child, class_name="code-style leading-normal")
        for child in comp._valid_children
    ]
    return rx.box(
        rx.heading("Valid Children", as_="h4", class_name=_API_HEADING_CLASS),
        rx.box(*valid_children, class_name="flex flex-row gap-2 flex-wrap"),
        class_name="pb-6 w-full items-start flex flex-col gap-4",
    )


def html_attributes_disclosure(label: str, props: tuple[Entry, ...]) -> rx.Component:
    """Collapse a table of HTML attributes behind a disclosure.

    The rows stay in the prerendered page, so they remain searchable.

    Args:
        label: The disclosure summary, followed by the number of attributes.
        props: The attributes to list.

    Returns:
        The disclosure, or an empty fragment when there are no attributes.
    """
    if not props:
        return rx.fragment()
    return rx.el.details(
        rx.el.summary(
            f"{label} ({len(props)})",
            class_name=(
                "cursor-pointer py-2 text-sm font-medium text-foreground "
                "focus-visible:outline-2 focus-visible:outline-offset-2 "
                "focus-visible:outline-ring"
            ),
        ),
        property_table(label, props),
        class_name="docs-html-attributes mb-4 w-full",
    )


def component_docs(
    component_tuple: tuple[type[Component], str],
    previews: dict[str, str],
    shared_props: tuple[PropDocumentation, ...] = (),
) -> rx.Component:
    """Generate the API reference for one component.

    Args:
        component_tuple: The component class and its public name.
        previews: Preview factories for interactive examples, by class name.
        shared_props: HTML attributes listed once for the whole page.

    Returns:
        The component's heading, description, props, children and triggers.
    """
    component = component_tuple[0]
    comp_display_name = component_display_name(component_tuple[1])
    reference = component_reference(comp_display_name, component, shared_props)
    props = generate_props(
        reference.own_fields, component, previews, comp_display_name, reference.props
    )
    triggers = event_table(comp_display_name, reference.events)
    children = generate_valid_children(component)

    return rx.box(
        h3_comp(text=comp_display_name),
        rx.box(render_markdown(reference.description), class_name="pb-2"),
        props,
        html_attributes_disclosure("Global HTML attributes", reference.attributes),
        rx.el.p(
            "Also accepts the ",
            rx.el.a(
                "shared HTML props",
                href="#shared-html-props",
                class_name="docs-text-link underline underline-offset-4",
            ),
            ".",
            class_name="mb-4 text-sm text-muted-foreground",
        )
        if reference.has_shared
        else rx.fragment(),
        children,
        triggers,
        class_name="pb-8 w-full text-left",
    )


_COMPACT_CODE_CLASS = "code-style text-xs [overflow-wrap:anywhere]"
_COMPACT_TEXT_CLASS = "text-sm leading-6 text-muted-foreground"


def ui_props_table(props: Sequence[PropReference]) -> rx.Component:
    """Render the props of an rx.ui part as plain text cells.

    Args:
        props: The props, in display order.

    Returns:
        The props table.
    """
    return docs_api_table(
        *(
            docs_api_row(
                docs_api_cell(
                    rx.el.code(prop.name, class_name=_COMPACT_CODE_CLASS), "w-[20%]"
                ),
                docs_api_cell(
                    rx.el.code(prop.type, class_name=_COMPACT_CODE_CLASS), "w-[25%]"
                ),
                docs_api_cell(
                    rx.el.span(prop.description, class_name=_COMPACT_TEXT_CLASS),
                    "w-[55%]",
                ),
            )
            for prop in props
        )
    )


def ui_events_table(events: Sequence[EventReference]) -> rx.Component:
    """Render the events of an rx.ui part with what their handlers receive.

    Args:
        events: The events, in display order.

    Returns:
        The events table.
    """
    return docs_api_table(
        *(
            docs_api_row(
                docs_api_cell(
                    rx.el.code(event.name, class_name=_COMPACT_CODE_CLASS), "w-[20%]"
                ),
                docs_api_cell(
                    rx.el.code(
                        ", ".join(event.payload) or "nothing",
                        class_name=_COMPACT_CODE_CLASS,
                    ),
                    "w-[25%]",
                ),
                docs_api_cell(
                    rx.el.span(event.description, class_name=_COMPACT_TEXT_CLASS),
                    "w-[55%]",
                ),
            )
            for event in events
        ),
        headers=("Event", "Handler receives", "Fires"),
    )


def ui_part_facts(part: PartReference) -> str:
    """Say what an rx.ui part renders and where what an app passes it lands.

    Args:
        part: The part.

    Returns:
        A Markdown list.
    """
    facts = [f"- **Renders** {part.element}."]
    if part.parents:
        facts.append(
            "- **Goes inside** " + ", ".join(f"`{p}`" for p in part.parents) + "."
        )
    for landing in part.landings:
        names = ", ".join(f"`{name}`" for name in landing.attributes)
        if landing.outcome == "reaches":
            facts.append(f"- {names} reach {', '.join(landing.elements)}.")
        elif landing.outcome == "dropped":
            facts.append(f"- {names} reach no element: they are dropped.")
        else:
            facts.append(f"- {names} are refused: passing them is an error.")
    if part.html_attributes:
        facts.append("- Also takes the global HTML attributes.")
    return "\n".join(facts)


def ui_component_docs(component_tuple: tuple[type[Component], str]) -> rx.Component:
    """Generate the API reference of one rx.ui part, from its reference.

    The same reference renders the agent docs of rx.ui, so both list the same
    props, events and payloads.

    Args:
        component_tuple: The component class and its public name.

    Returns:
        The part's heading, description, what it renders, its props and its
        events.
    """
    _, name = component_tuple
    part = part_references()[name]
    return rx.el.div(
        h3_comp(text=name),
        rx.el.div(render_markdown(part.description), class_name="pb-2"),
        rx.el.div(render_markdown(ui_part_facts(part)), class_name="pb-2"),
        ui_props_table(part.props)
        if part.props
        else rx.el.p("No component specific props.", class_name=_COMPACT_TEXT_CLASS),
        ui_events_table(part.events) if part.events else rx.fragment(),
        class_name="pb-6 w-full text-left",
    )


def api_reference_toc(
    names: Sequence[str], has_shared: bool, has_other_elements: bool = False
) -> list[tuple[int, str]]:
    """List the on-page TOC entries of a library page's API reference.

    Each component, the shared HTML props section and the other elements table
    nest under the "API Reference" heading, matching the h2/h3 levels they
    render with.

    Args:
        names: The public names of the components documented in full.
        has_shared: Whether the page lists shared HTML props.
        has_other_elements: Whether the page lists plain HTML elements in one
            table.

    Returns:
        ``(level, text)`` entries, empty when no component is documented.
    """
    if not names and not has_other_elements:
        return []
    return [
        (2, "API Reference"),
        *((3, name) for name in names),
        *([(3, "Shared HTML props")] if has_shared else []),
        *([(3, OTHER_ELEMENTS_TITLE)] if has_other_elements else []),
    ]


def other_elements_table(component_list: list) -> rx.Component:
    """List plain HTML elements in one table instead of a section apiece.

    Each row keeps the anchor the element's own heading used to have.

    Args:
        component_list: ``(component, name)`` pairs of plain HTML elements.

    Returns:
        The section, or an empty fragment when there are no elements.
    """
    if not component_list:
        return rx.fragment()
    rows = []
    for component, name in component_list:
        display_name = component_display_name(name)
        rows.append(
            rx.el.tr(
                docs_api_cell(
                    rx.el.code(
                        display_name, class_name="code-style text-nowrap leading-normal"
                    ),
                    "w-[30%]",
                ),
                docs_api_cell(
                    render_inline_markdown(
                        component_documentation(component).description or "",
                        class_name="text-sm font-normal text-muted-foreground whitespace-normal leading-6 break-words",
                    ),
                    "w-[70%]",
                ),
                id=display_name.lower(),
                class_name="scroll-mt-32",
            )
        )
    return rx.el.div(
        h3_comp(text=OTHER_ELEMENTS_TITLE),
        rx.el.p(
            "These elements add no props or event triggers of their own. Each "
            "accepts the ",
            rx.el.a(
                "shared HTML props",
                href="#shared-html-props",
                class_name="docs-text-link underline underline-offset-4",
            ),
            " and the ",
            rx.el.a(
                "default event triggers",
                href=_DEFAULT_EVENT_TRIGGERS_URL,
                class_name="docs-text-link underline underline-offset-4",
            ),
            ".",
            class_name="mb-4 text-sm leading-6 text-muted-foreground",
        ),
        docs_api_table(
            *rows, headers=("Element", "Description"), widths=("w-[30%]", "w-[70%]")
        ),
    )


def shared_reference(props: tuple[PropDocumentation, ...]) -> rx.Component:
    """Render the common reference once, retaining it in prerendered HTML.

    Args:
        props: The HTML props shared by the page's components.

    Returns:
        The shared props section, or an empty fragment when there are none.
    """
    if not props:
        return rx.fragment()
    return rx.el.div(
        h3_comp(text="Shared HTML props"),
        rx.el.p(
            "Components linked to this section accept these HTML props. "
            "Component-specific additions and overrides are listed with each "
            "component.",
            class_name="mb-2 text-sm leading-6 text-muted-foreground",
        ),
        html_attributes_disclosure(
            "Shared HTML attributes", tuple(prop_entry(p, BaseHTML) for p in props)
        ),
    )


def api_reference(
    component_list: list, previews: dict[str, str]
) -> tuple[list[tuple[int, str]], list[rx.Component]]:
    """Build a page's API reference and its table of contents entries.

    HTML elements with nothing of their own to document share one table, so a
    page of many such elements is not a heading apiece.

    Args:
        component_list: The ``(component, name)`` pairs the page documents.
        previews: Interactive previews keyed by component name.

    Returns:
        The table of contents entries and the section's components, both empty
        when the page documents no components.
    """
    if not component_list:
        return [], []
    shared = shared_html_props([component for component, _ in component_list])
    detailed, plain = [], []
    for item in component_list:
        (plain if is_plain_html_element(item[0], shared) else detailed).append(item)
    toc = api_reference_toc(
        [component_display_name(name) for _, name in detailed],
        bool(shared),
        bool(plain),
    )
    return toc, [
        h2_comp(text="API Reference"),
        rx.box(
            *(component_docs(item, previews, shared) for item in detailed),
            class_name="flex flex-col",
        ),
        shared_reference(shared),
        other_elements_table(plain),
    ]


@dataclass(frozen=True)
class LibraryComponents:
    """Keep documented classes out of registration and resolve them per page."""

    path: str
    names: tuple[str, ...]
    resolve: Callable[[str], list]

    def load(self) -> list:
        """Resolve and track the documented components during page evaluation.

        Returns:
            The component and name pairs documented by this page.
        """
        items = self.resolve(self.path)
        # A previous page may already have populated a lazy rx attribute.
        # Importing the defining module records it even on a warm lookup.
        for component, _ in items:
            importlib.import_module(component.__module__)
        return items


def ui_api_reference(
    component_list: list,
) -> tuple[list[tuple[int, str]], list[rx.Component]]:
    """Build an rx.ui page's API reference and its table of contents entries.

    Each part lists what it renders, where the attributes an app passes it
    land, its props and its events with what their handlers receive, from
    the reference the agent docs of rx.ui are rendered from.

    Args:
        component_list: The ``(component, name)`` pairs the page documents.

    Returns:
        The table of contents entries and the section's components, both empty
        when the page documents no components.
    """
    if not component_list:
        return [], []
    return api_reference_toc([name for _, name in component_list], False), [
        h2_comp(text="API Reference"),
        rx.el.div(
            *(ui_component_docs(item) for item in component_list),
            class_name="flex flex-col",
        ),
    ]


# The pages of a library doc beside its main one, in the order of the switch
# between them: the file suffix, the route segment, the label and the title
# suffix, and what tells its meta description apart from the main page's. A
# Low Level page lists the parts the main page composes; an rx.ui page
# documents the components of rx.ui that replace the main page's.
# The file suffix of an rx.ui page: the /ui/ variant of a library doc, or the
# page of a component of rx.ui alone.
UI_VARIANT = "-ui"

LIBRARY_VARIANTS = (
    ("-ll", "low", "Low Level", " (Low Level)", " (low-level API reference)"),
    (UI_VARIANT, "ui", "rx.ui", " (rx.ui)", " (rx.ui API reference)"),
)


def library_variant_path(actual_path: str, suffix: str) -> str:
    """Name the file of a library doc's variant page.

    Args:
        actual_path: The main page's markdown file.
        suffix: The variant's file suffix, such as ``"-ui"``.

    Returns:
        The variant's markdown file, which may not exist.
    """
    return actual_path.removesuffix(".md") + suffix + ".md"


def library_variant_route(route: str, segment: str) -> str:
    """Route a library doc's variant page.

    Args:
        route: The main page's route.
        segment: The variant's route segment, such as ``"low"``.

    Returns:
        The variant page's route.
    """
    return route.rstrip("/") + f"/{segment}/"


def variant_switch(path: str, current: str, variants: Sequence[str]) -> rx.Component:
    """Render the switch between the pages of a library doc.

    Args:
        path: The main page's route.
        current: The route segment of the page it is rendered on, ``""`` for
            the main page.
        variants: The route segments of the variant pages that exist.

    Returns:
        The switch, or an empty fragment when the doc has one page.
    """
    if not variants:
        return rx.fragment()
    path = str(path).rstrip("/")
    labels = {variant[1]: variant[2] for variant in LIBRARY_VARIANTS}
    # Beside Low Level the main page is the high-level API; beside rx.ui alone
    # it is the rx component.
    pages = [
        ("", "High Level" if "low" in variants else "rx"),
        *((segment, labels[segment]) for segment in variants),
    ]
    return rx.el.div(
        rx.el.div(class_name="flex-grow"),
        rx.el.div(
            *(
                rx.el.a(
                    rx.el.div(
                        rx.el.span(label),
                        class_name=active_class_name
                        if segment == current
                        else non_active_class_name,
                    ),
                    class_name=link_class_name,
                    **(
                        {"aria_current": "page"}
                        if segment == current
                        else {"href": f"{path}/{segment + '/' if segment else ''}"}
                    ),
                )
                for segment, label in pages
            ),
            class_name="flex items-center justify-center gap-1 rounded-full bg-muted p-1",
        ),
        class_name="flex mb-2",
    )


active_class_name = "flex min-h-10 w-28 items-center justify-center rounded-full bg-primary px-4 py-2 text-center text-sm font-normal text-primary-foreground"

non_active_class_name = "flex min-h-10 w-28 items-center justify-center rounded-full px-4 py-2 text-center text-sm font-normal text-muted-foreground transition-colors hover:bg-accent-hover hover:text-foreground motion-reduce:transition-none"

link_class_name = "rounded-full focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"


UI_DIFFERENCES_HEADING = "Differences from Radix"

UI_EVENTS_HEADING = "Events"


def ui_events_section(names: Sequence[str]) -> tuple[list, list[tuple[int, str]]]:
    """Render the events of an rx.ui page's components in one table.

    The table is the one the agent docs of rx.ui list a component's events
    in: the event, the parts it goes on, and what its handler receives.

    Args:
        names: The public names of the documented components.

    Returns:
        The section and its table of contents entries, both empty when none of
        the components has an event.
    """
    parts = part_references()
    events = events_markdown(parts[name] for name in names)
    if not events:
        return [], []
    return [h2_comp(text=UI_EVENTS_HEADING), render_markdown(events)], [
        (2, UI_EVENTS_HEADING)
    ]


def ui_differences_section(names: Sequence[str]) -> tuple[list, list[tuple[int, str]]]:
    """Render the intended differences of an rx.ui page's components.

    Args:
        names: The public names of the documented components.

    Returns:
        The section and its table of contents entries, both empty when none of
        the components differs.
    """
    differences = differences_markdown(list(names))
    if not differences:
        return [], []
    return [
        h2_comp(text=UI_DIFFERENCES_HEADING),
        render_markdown(
            "Each difference below is checked by the rx.ui parity harness, "
            "which fails when one stops happening. Differences every component "
            "shares are in the [styling guide](/rx-ui/styling/#what-is-not-supported).\n\n"
            + differences
        ),
    ], [(2, UI_DIFFERENCES_HEADING)]


def library_reference(
    actual_path: str, items: list, previews: dict[str, str]
) -> tuple[list[rx.Component], list[tuple[int, str]]]:
    """Build the sections a library page lists after its prose.

    Args:
        actual_path: The page's markdown file.
        items: The ``(component, name)`` pairs the page documents.
        previews: Preview factories for interactive examples, by class name.

    Returns:
        The sections and their table of contents entries.
    """
    # A page of a component of rx.ui alone is a main page: only its file says
    # it documents rx.ui.
    if not actual_path.endswith(f"{UI_VARIANT}.md"):
        api_toc, api_ref_section = api_reference(items, previews)
        return api_ref_section, api_toc
    names = [name for _, name in items]
    events, events_toc = ui_events_section(names)
    differences, differences_toc = ui_differences_section(names)
    api_toc, api_ref_section = ui_api_reference(items)
    return (
        [*events, *differences, *api_ref_section],
        [*events_toc, *differences_toc, *api_toc],
    )


def library_page(
    path: str,
    virtual_path: str,
    components: LibraryComponents,
    previews: dict[str, str],
    current: str,
    variants: Sequence[str],
    source: str | None = None,
):
    """Build the body of one page of a library doc.

    Args:
        path: The main page's route.
        virtual_path: The page's markdown file, as the docs pipeline names it.
        components: The page's markdown file and the components it documents.
        previews: Preview factories for interactive examples, by class name.
        current: The page's route segment, ``""`` for the main page.
        variants: The route segments of the doc's variant pages.
        source: The page's markdown, when the caller has read it.

    Returns:
        A function that renders the page, for ``docpage``.
    """
    actual_path = components.path

    def page():
        """Render the doc page with its table of contents.

        Returns:
            The table of contents and the markdown, then the page's component.
        """
        # Build the reference while the page is evaluated, so registering the
        # page imports none of the components it documents.
        sections, sections_toc = library_reference(
            actual_path, components.load(), previews
        )
        toc = get_docgen_toc(actual_path)
        doc_content = (
            source
            if source is not None
            else Path(actual_path).read_text(encoding="utf-8")
        )
        toc.extend(sections_toc)
        body, faq_script = render_docgen_document(
            virtual_filepath=virtual_path, actual_filepath=actual_path
        )
        return (toc, doc_content), rx.box(
            variant_switch(path, current, variants),
            body,
            *sections,
            *([faq_script] if faq_script is not None else []),
            class_name="flex flex-col w-full",
        )

    return page


def multi_docs(
    path: str,
    virtual_path: str,
    components: LibraryComponents,
    previews: dict[str, str],
    title: str,
    description: str | None = None,
    image: str | None = None,
    variants: dict[str, LibraryComponents] | None = None,
    variant_descriptions: dict[str, str | None] | None = None,
    source: str | None = None,
):
    """Build the pages of a library doc: the main one and each variant beside it.

    Args:
        path: The main page's route.
        virtual_path: The main page's markdown file, as the docs pipeline names it.
        components: The main page's markdown file and the components it documents.
        previews: Preview factories for interactive examples, by class name.
        title: The main page's title.
        description: The main page's meta description.
        image: The doc's social preview image.
        variants: The markdown file and components of each variant page, by
            file suffix.
        variant_descriptions: The meta description of each variant page that
            has its own prose, by file suffix.
        source: The main page's markdown, when the caller has read it.

    Returns:
        The main page, or a tuple of it and its variant pages.
    """
    variants = variants or {}
    variant_descriptions = variant_descriptions or {}
    present = [variant for variant in LIBRARY_VARIANTS if variant[0] in variants]
    segments = [variant[1] for variant in present]

    out = docpage(
        set_path=path,
        t=title,
        description=description,
        image=image,
        source_path=components.path,
        component_name=component_title_name(components.names),
    )(library_page(path, virtual_path, components, previews, "", segments, source))

    pages = [out]
    for suffix, segment, _, title_suffix, description_suffix in present:
        variant = variants[suffix]
        variant_description = variant_descriptions.get(suffix)
        if variant_description is None and description:
            # Differentiate the page's meta description so search engines don't
            # see it as a duplicate of the main page's. Truncate the base first
            # so the differentiating suffix always survives the cap.
            variant_description = (
                truncate_meta_description(
                    description, max_len=155 - len(description_suffix)
                )
                + description_suffix
            )
        pages.append(
            docpage(
                set_path=library_variant_route(path, segment),
                t=title + title_suffix,
                description=variant_description,
                image=image,
                source_path=variant.path,
                component_name=component_title_name(variant.names),
            )(
                library_page(
                    path,
                    library_variant_path(virtual_path, suffix),
                    variant,
                    previews,
                    segment,
                    segments,
                )
            )
        )
    return tuple(pages) if len(pages) > 1 else out
