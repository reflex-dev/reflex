"""Utility functions for the component docs page."""

import hashlib
import importlib
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import reflex as rx
import reflex_components_internal as ui
from reflex.components.base.fragment import Fragment
from reflex.components.component import Component
from reflex_components_core.el.elements.base import BaseHTML
from reflex_docgen import PropDocumentation

from reflex_docs.component_reference import (
    PLAIN_ELEMENTS_NOTE,
    SHARED_PROPS_NOTE,
    Entry,
    component_documentation,
    component_reference,
    form_attribute_names,
    is_plain_html_element,
    prop_entry,
    shared_html_props,
)
from reflex_docs.component_reference import display_name as component_display_name
from reflex_docs.components.docpage.component_reference import (
    disclosure,
    event_table,
    property_table,
    reference_heading,
    reference_table,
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
from reflex_docs.playground import (
    has_playground,
    playground_lines,
    playground_props,
    prop_options,
)
from reflex_docs.templates.docpage import docpage, h2_comp, h3_comp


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


_DEFAULT_EVENT_TRIGGERS_URL = "https://reflex.dev/docs/api-reference/event-triggers/"

OTHER_ELEMENTS_TITLE = "Other elements"

# Props a preview needs beyond its controls. rx.heading defaults to <h1>, but
# the page keeps a single (title) <h1> for SEO.
_PREVIEW_PROPS = {"Heading": {"as_": "h2"}}

_FEATURED_COLORS = ("gray", "tomato", "blue", "grass")

_CODE_TOKEN = re.compile(
    r'(?P<string>"[^"]*")|(?P<keyword>\b(?:True|False|None|\d+(?:\.\d+)?)\b)'
)
_CODE_COLORS = {
    "string": "text-[var(--code-string)]",
    "keyword": "text-[var(--code-keyword)]",
}

# Copy the rendered sample, which already reflects the selected options.
_COPY_CODE = rx.vars.FunctionStringVar.create(
    """async (event) => {
        const button = event.currentTarget;
        const label = button.querySelector('[data-copy-label]');
        const code = button.closest('.docs-playground-code').querySelector('pre');
        const attempt = button.attempt = Symbol();
        clearTimeout(button.resetTimer);
        let copied = false;
        try {
            await navigator.clipboard.writeText(code.textContent);
            copied = true;
        } catch {}
        // A delayed permission response must not overwrite a newer copy.
        if (button.attempt !== attempt) return;
        button.dataset.copyState = copied ? 'copied' : 'failed';
        label.textContent = copied ? 'Copied' : 'Try again';
        button.resetTimer = setTimeout(() => {
            delete button.dataset.copyState;
            label.textContent = 'Copy';
        }, 2000);
    }"""
)


def _option(
    label: str, active: rx.Var[bool], on_click: rx.event.EventSpec
) -> rx.Component:
    """Render one choice of a playground control.

    Args:
        label: The option's text.
        active: Whether the option is selected.
        on_click: The event that selects the option.

    Returns:
        A toggle button.
    """
    return rx.el.button(
        label,
        type="button",
        aria_pressed=active,
        on_click=on_click,
        class_name="docs-playground-option",
    )


def _options(*options: rx.Component) -> rx.Component:
    """Group the choices of a playground control.

    Args:
        options: The choices.

    Returns:
        The wrapping row.
    """
    return rx.el.div(*options, class_name="docs-playground-options")


def _color_options(
    colors: list[str], var: rx.Var[str], setter: Callable[[str], rx.event.EventSpec]
) -> rx.Component:
    """Show a few colors as options and the rest in a menu of swatches.

    Args:
        colors: Every color the component accepts.
        var: The selected color.
        setter: Creates the event that selects a color.

    Returns:
        The control.
    """
    featured = [color for color in _FEATURED_COLORS if color in colors]
    others = [color for color in colors if color not in featured]
    is_featured = rx.Var.create(featured).contains(var)
    return _options(
        *[_option(color, var == color, setter(color)) for color in featured],
        ui.popover(
            trigger=rx.el.button(
                rx.cond(is_featured, f"{len(others)} more", var),
                ui.icon("ArrowDown01Icon", size=14),
                type="button",
                aria_label=rx.cond(
                    is_featured,
                    f"{len(others)} more colors",
                    f"{var}, {len(others)} more colors",
                ),
                custom_attrs={
                    "data-selected": rx.cond(is_featured, "false", "true"),
                },
                class_name="docs-playground-option",
            ),
            content=rx.el.div(
                *[
                    rx.el.button(
                        rx.el.span(
                            style={"background": f"var(--{color}-9)"},
                            class_name="size-3.5 shrink-0 rounded-full",
                        ),
                        color,
                        type="button",
                        aria_pressed=var == color,
                        on_click=setter(color),
                        class_name="docs-playground-color",
                    )
                    for color in others
                ],
                role="group",
                aria_label="More colors",
                class_name="grid grid-cols-3 gap-1",
            ),
            align="start",
            class_name="docs-playground-menu w-fit",
        ),
    )


def render_select(
    prop: PropDocumentation,
    component: type[Component],
    prop_dict: dict[str, rx.Var],
) -> rx.Component:
    """Create the playground control for a prop with a fixed set of values.

    Args:
        prop: The documented prop.
        component: The component accepting the prop.
        prop_dict: Receives the state variable behind the control.

    Returns:
        The control, or an empty fragment when the prop cannot have one.
    """
    options = prop_options(prop, component)
    if options is None:
        return rx.fragment()
    name = get_id(f"{component.__module__}.{component.__qualname__}.{prop.name}")
    _ensure_prop_var(name, bool if options.is_bool else str, options.opening)
    var = getattr(PropDocsState, name)
    setter = getattr(PropDocsState, f"set_{name}")
    prop_dict[prop.name] = var

    if options.is_bool:
        return _options(
            _option("false", ~var, setter(False)), _option("true", var, setter(True))
        )
    labels = [str(value) for value in options.values]
    if prop.name == "color_scheme":
        return _color_options(labels, var, setter)
    return _options(*[_option(label, var == label, setter(label)) for label in labels])


def _highlight(line: str) -> list[rx.Component | str]:
    """Color the strings, numbers and constants in a line of Python.

    Args:
        line: The source line.

    Returns:
        The line's plain and colored parts.
    """
    parts: list[rx.Component | str] = []
    end = 0
    for match in _CODE_TOKEN.finditer(line):
        parts.append(line[end : match.start()])
        parts.append(
            rx.el.span(match[0], class_name=_CODE_COLORS[match.lastgroup or ""])
        )
        end = match.end()
    return [part for part in (*parts, line[end:]) if part != ""]


def _selected_prop(indent: str, name: str, var: rx.Var) -> list[rx.Component | str]:
    """Write a keyword argument that follows a playground control.

    Args:
        indent: The leading whitespace.
        name: The prop's name.
        var: The control's state variable.

    Returns:
        The line's parts.
    """
    if isinstance(var, rx.vars.BooleanVar):
        value = rx.el.span(
            rx.cond(var, "True", "False"), class_name=_CODE_COLORS["keyword"]
        )
    else:
        value = rx.el.span('"', var, '"', class_name=_CODE_COLORS["string"])
    return [f"{indent}{name}=", value, ","]


def _playground_code(lines: list[list[rx.Component | str]]) -> rx.Component:
    """Show the generated Python with a copy button.

    Args:
        lines: The parts of each line.

    Returns:
        The code card.
    """
    parts = [part for line in lines for part in (*line, "\n")]
    return rx.el.div(
        rx.el.div(
            rx.el.span("Python"),
            rx.el.button(
                *[
                    ui.icon(icon, size=14, custom_attrs={"data-copy-icon": state})
                    for icon, state in (
                        ("Copy01Icon", "idle"),
                        ("Tick02Icon", "copied"),
                        ("AlertCircleIcon", "failed"),
                    )
                ],
                rx.el.span(
                    "Copy", aria_live="polite", custom_attrs={"data-copy-label": ""}
                ),
                type="button",
                custom_attrs={"onClick": _COPY_CODE},
            ),
            class_name="docs-playground-file",
        ),
        rx.el.pre(rx.el.code(*parts[:-1]), tab_index=0, aria_label="Python code"),
        class_name="docs-playground-code docs-card",
    )


def _playground(
    component: type[Component],
    props: tuple[PropDocumentation, ...],
    previews: dict[str, str],
    display_name: str,
) -> tuple[rx.Component, rx.Component]:
    """Build a live preview whose options also write the matching Python.

    Args:
        component: The documented component.
        props: The component's props.
        previews: Preview factories for interactive examples, by class name.
        display_name: The component's public name.

    Returns:
        The playground and its code, both empty when there is nothing to change.
    """
    empty = rx.fragment(), rx.fragment()
    preview_source = previews.get(component.__name__, "")
    names = playground_props(component, props)
    if not names or not has_playground(component, preview_source):
        return empty
    selected: dict[str, rx.Var] = {}
    controls = [
        (prop.name, render_select(prop, component, selected))
        for prop in props
        if prop.name in names
    ]

    try:
        if preview_source:
            preview = eval(preview_source)(**selected)
        else:
            preview = rx.vstack(
                component.create(
                    "Preview",
                    **{**_PREVIEW_PROPS.get(component.__name__, {}), **selected},
                )
            )
    except Exception as e:
        print(f"Failed to create component {component.__name__}, error: {e}")
        return empty
    if isinstance(preview, Fragment):
        return empty

    playground = rx.el.div(
        rx.el.div(
            rx.el.div(
                preview,
                class_name=(
                    "docs-api-preview flex min-h-52 flex-col items-center "
                    "justify-center overflow-x-auto p-6"
                ),
            ),
            class_name="docs-playground-stage docs-grain",
        ),
        *[
            rx.el.div(
                rx.el.code(name),
                control,
                role="group",
                aria_label=f"{name} options",
                class_name="docs-playground-row",
            )
            for name, control in controls
        ],
        data_markdown_ignore="",
        class_name="docs-playground docs-card",
    )
    return playground, _playground_code([
        _highlight(line)
        if isinstance(line, str)
        else _selected_prop(line.indent, line.name, selected[line.name])
        for line in playground_lines(display_name, preview_source, selected)
    ])


def generate_props(
    props: tuple[PropDocumentation, ...],
    component: type[Component],
    previews: dict[str, str],
    display_name: str,
    entries: tuple[Entry, ...],
    *,
    anchored: bool = False,
) -> rx.Component:
    """Render a component's playground, generated code and props.

    Args:
        props: The component's documented props.
        component: The component class.
        previews: Preview factories for interactive examples, by class name.
        display_name: The component's public name.
        entries: The rows of the props table.
        anchored: Whether the page's table of contents links to the props.

    Returns:
        The section, ending with the props table.
    """
    heading = reference_heading("Props", anchored=anchored)
    if not entries:
        return rx.el.div(
            heading,
            rx.el.p("No component-specific props", class_name="docs-reference-empty"),
        )
    collapsed = form_attribute_names(component, entries)
    form_entries = tuple(entry for entry in entries if entry.name in collapsed)
    return rx.el.div(
        *_playground(component, props, previews, display_name),
        heading,
        rx.el.div(
            property_table(
                f"{display_name} props",
                tuple(entry for entry in entries if entry.name not in collapsed),
            ),
            html_attributes_disclosure(
                f"Show {len(form_entries)} form props",
                f"{display_name} form props",
                form_entries,
            ),
        ),
    )


def generate_valid_children(comp: type[Component]) -> rx.Component:
    """List the components a component accepts as children.

    Args:
        comp: The component class.

    Returns:
        The section, or an empty fragment when any child is accepted.
    """
    if not comp._valid_children:
        return rx.fragment()
    return rx.el.section(
        reference_heading("Valid Children"),
        rx.el.div(
            *[
                rx.el.code(child, class_name="code-style leading-normal")
                for child in comp._valid_children
            ],
            class_name="flex flex-wrap gap-2",
        ),
        class_name="docs-reference-section",
    )


def html_attributes_disclosure(
    label: str, table_label: str, props: tuple[Entry, ...]
) -> rx.Component:
    """Collapse a table of HTML attributes behind a disclosure.

    Args:
        label: The disclosure's text.
        table_label: The table's accessible name.
        props: The attributes to list.

    Returns:
        The disclosure, or an empty fragment when there are no attributes.
    """
    if not props:
        return rx.fragment()
    return disclosure(label, property_table(table_label, props))


def component_docs(
    component_tuple: tuple[type[Component], str],
    previews: dict[str, str],
    shared_props: tuple[PropDocumentation, ...] = (),
    *,
    anchored: bool = False,
) -> rx.Component:
    """Generate the API reference for one component.

    Args:
        component_tuple: The component class and its public name.
        previews: Preview factories for interactive examples, by class name.
        shared_props: HTML attributes listed once for the whole page.
        anchored: Whether the page's table of contents links to the props and
            event triggers.

    Returns:
        The component's heading, description, props, children and triggers.
    """
    component = component_tuple[0]
    comp_display_name = component_display_name(component_tuple[1])
    reference = component_reference(comp_display_name, component, shared_props)
    props = generate_props(
        reference.own_fields,
        component,
        previews,
        comp_display_name,
        reference.props,
        anchored=anchored,
    )
    triggers = event_table(
        comp_display_name,
        reference.events,
        reference.default_events,
        anchored=anchored,
    )
    children = generate_valid_children(component)

    return rx.box(
        h3_comp(text=comp_display_name),
        rx.el.div(
            render_markdown(reference.description),
            class_name="docs-reference-description",
        ),
        props,
        html_attributes_disclosure(
            f"Global HTML attributes ({len(reference.attributes)})",
            "Global HTML attributes",
            reference.attributes,
        ),
        rx.el.p(
            "Also accepts the ",
            rx.el.a(
                "shared HTML props",
                href="#shared-html-props",
            ),
            ".",
            class_name="docs-reference-note",
        )
        if reference.has_shared
        else rx.fragment(),
        children,
        triggers,
        class_name="docs-component-reference",
    )


def low_level_route(route: str) -> str:
    """Return the route of a component's low-level docs page.

    Args:
        route: The route of the component's high-level docs page.

    Returns:
        The low-level page route.
    """
    return route.rstrip("/") + "/low/"


def api_reference_toc(
    names: Sequence[str],
    has_shared: bool,
    has_other_elements: bool = False,
    *,
    anchored: bool = False,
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
        anchored: Whether the component's props and event triggers have anchors.

    Returns:
        ``(level, text)`` entries, empty when no component is documented.
    """
    if not names and not has_other_elements:
        return []
    return [
        (2, "API Reference"),
        *((3, name) for name in names),
        *([(3, "Props"), (3, "Event Triggers")] if anchored else []),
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
                rx.el.th(rx.el.code(display_name), scope="row"),
                rx.el.td(
                    render_inline_markdown(
                        component_documentation(component).description or "",
                        class_name="inline",
                    )
                ),
                id=display_name.lower(),
                class_name="scroll-mt-32",
            )
        )
    return rx.el.div(
        h3_comp(text=OTHER_ELEMENTS_TITLE),
        rx.el.p(
            f"{PLAIN_ELEMENTS_NOTE} ",
            rx.el.a(
                "shared HTML props",
                href="#shared-html-props",
            ),
            " and the ",
            rx.el.a(
                "default event triggers",
                href=_DEFAULT_EVENT_TRIGGERS_URL,
            ),
            ".",
            class_name="docs-reference-note",
        ),
        reference_table(OTHER_ELEMENTS_TITLE, ("Element", "Description"), rows),
        class_name="docs-component-reference docs-shared-reference",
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
            SHARED_PROPS_NOTE,
            class_name="docs-reference-note",
        ),
        html_attributes_disclosure(
            f"Shared HTML attributes ({len(props)})",
            "Shared HTML attributes",
            tuple(prop_entry(prop, BaseHTML) for prop in props),
        ),
        class_name="docs-component-reference docs-shared-reference",
    )


def api_reference(
    component_list: list,
    previews: dict[str, str],
    article_toc: Sequence[tuple[int, str]] = (),
) -> tuple[list[tuple[int, str]], list[rx.Component]]:
    """Build a page's API reference and its table of contents entries.

    HTML elements with nothing of their own to document share one table, so a
    page of many such elements is not a heading apiece. Props and event triggers
    are listed for a page's only component, because each anchor must be unique.

    Args:
        component_list: The ``(component, name)`` pairs the page documents.
        previews: Interactive previews keyed by component name.
        article_toc: The entries of the headings above the reference.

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
    anchored = len(detailed) == 1 and not any(
        text in {"Props", "Event Triggers"} for _, text in article_toc
    )
    toc = api_reference_toc(
        [component_display_name(name) for _, name in detailed],
        bool(shared),
        bool(plain),
        anchored=anchored,
    )
    return toc, [
        h2_comp(text="API Reference"),
        *(
            component_docs(item, previews, shared, anchored=anchored)
            for item in detailed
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


def _level_switch(path: str, low_level: bool) -> rx.Component:
    """Link a component's high-level and low-level pages.

    Args:
        path: The route of the high-level page.
        low_level: Whether the low-level page is the current one.

    Returns:
        The switch.
    """
    return rx.el.nav(
        *[
            rx.el.a(
                label,
                href=href,
                aria_current="page" if current else None,
                custom_attrs={"data-state": "active"} if current else {},
            )
            for label, href, current in (
                ("High Level", path.rstrip("/") + "/", not low_level),
                ("Low Level", low_level_route(path), low_level),
            )
        ],
        aria_label="API level",
        class_name="docs-segment docs-level-switch",
    )


def _reference_section(section: list[rx.Component]) -> rx.Component:
    """Set the API reference apart from the article.

    Args:
        section: The components built by ``api_reference``.

    Returns:
        The section, or an empty fragment when nothing is documented.
    """
    if not section:
        return rx.fragment()
    return rx.el.section(*section, class_name="docs-reference")


def multi_docs(
    path: str,
    virtual_path: str,
    components: LibraryComponents,
    previews: dict[str, str],
    title: str,
    description: str | None = None,
    image: str | None = None,
    ll_components: LibraryComponents | None = None,
    source: str | None = None,
):
    actual_path = components.path
    ll_actual_path = actual_path.replace(".md", "-ll.md")
    ll_doc_exists = ll_components is not None
    ll_list = ll_components if ll_components is not None else components

    @docpage(
        set_path=path,
        t=title,
        description=description,
        image=image,
        source_path=actual_path,
        component_name=component_title_name(components.names),
    )
    def out():
        # Build prop docs during page eval so imports stay cheap.
        toc = get_docgen_toc(actual_path)
        api_toc, api_ref_section = api_reference(components.load(), previews, toc)
        # Reuse the source already read by the caller to avoid a second read.
        doc_content = (
            source
            if source is not None
            else Path(actual_path).read_text(encoding="utf-8")
        )
        toc.extend(api_toc)
        body, faq_script = render_docgen_document(
            virtual_filepath=virtual_path, actual_filepath=actual_path
        )
        return (toc, doc_content), rx.box(
            _level_switch(path, low_level=False) if ll_doc_exists else rx.fragment(),
            body,
            _reference_section(api_ref_section),
            *([faq_script] if faq_script is not None else []),
            class_name="flex flex-col w-full",
        )

    # Differentiate the low-level page's meta description so search engines
    # don't see it as a duplicate of the high-level page's description. Truncate
    # the base first so the differentiating suffix always survives the cap.
    ll_suffix = " (low-level API reference)"
    ll_description = (
        f"{truncate_meta_description(description, max_len=155 - len(ll_suffix))}{ll_suffix}"
        if description
        else None
    )

    @docpage(
        set_path=low_level_route(path),
        t=title + " (Low Level)",
        description=ll_description,
        image=image,
        source_path=ll_actual_path,
        component_name=component_title_name(ll_list.names),
    )
    def ll():
        ll_virtual = virtual_path.replace(".md", "-ll.md")
        toc = get_docgen_toc(ll_actual_path)
        ll_api_toc, ll_api_ref_section = api_reference(ll_list.load(), previews, toc)
        doc_content = Path(ll_actual_path).read_text(encoding="utf-8")
        toc.extend(ll_api_toc)
        body, faq_script = render_docgen_document(
            virtual_filepath=ll_virtual, actual_filepath=ll_actual_path
        )
        return (toc, doc_content), rx.box(
            _level_switch(path, low_level=True),
            body,
            _reference_section(ll_api_ref_section),
            *([faq_script] if faq_script is not None else []),
            class_name="flex flex-col w-full",
        )

    if ll_doc_exists:
        return (out, ll)
    else:
        return out
