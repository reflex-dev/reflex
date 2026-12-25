"""Reference content shared by the component library and its Markdown exports."""

import functools
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path
from typing import TypeVar, get_args, get_origin, get_type_hints

import reflex as rx
from reflex.components.component import Component
from reflex_components_core.el.elements.base import BaseHTML
from reflex_components_core.el.elements.forms import Button as HTMLButton
from reflex_docgen import PropDocumentation, generate_documentation

from reflex_docs.utils.component_types import type_label
from reflex_docs.utils.library import prop_value_type

# The repr of an enum member, or of flags that are combined with "|".
_ENUM_MEMBER = re.compile(r"<(\w+\.\w+(?:\|\w+)*): .*>", re.DOTALL)
# The repr of an object or an absolute path, which differs between computers.
_MACHINE_VALUE = re.compile(r"""<|(?:Posix|Windows)Path\(['"](?:/|\w:)""")


def portable_default(default: object) -> str | None:
    """Return a default value unless it only describes the building computer.

    Args:
        default: The default value, or its representation.

    Returns:
        The value as text, or None for an object or an absolute path.
    """
    if default is None or (isinstance(default, Path) and default.is_absolute()):
        return None
    text = repr(default) if isinstance(default, Enum) else str(default)
    if member := _ENUM_MEMBER.fullmatch(text):
        return member[1]
    if isinstance(default, Enum):
        return str(default)
    return None if _MACHINE_VALUE.match(text) else text


SHARED_PROPS_NOTE = (
    "Components linked to this section accept these HTML props. Component-specific "
    "additions and overrides are listed with each component."
)
PLAIN_ELEMENTS_NOTE = (
    "These elements add no props or event triggers of their own. Each accepts the"
)

component_documentation = functools.cache(generate_documentation)


def display_name(name: str) -> str:
    """Map Python-safe frontmatter names to their public documentation labels."""
    return "rx.el.del_" if name == "rx.el.Del" else name


@dataclass(frozen=True)
class Entry:
    """A property or event and its complete type or parameter list."""

    name: str
    label: str
    description: str
    default: str | None = None
    example: str | None = None


@dataclass(frozen=True)
class ComponentReference:
    """Content independent of table layout and interactive controls."""

    description: str
    props: tuple[Entry, ...]
    events: tuple[Entry, ...]
    own_fields: tuple[PropDocumentation, ...]
    attributes: tuple[Entry, ...]
    has_shared: bool
    default_events: tuple[str, ...]


_PROP_DESCRIPTIONS = {
    "as_child": "Apply the component’s behavior to its child instead of rendering a wrapper.",
}
_EVENT_DESCRIPTIONS = {
    "on_drop": "Called when files are dropped or selected.",
    "on_animation_start": "Called when the animation starts.",
    "on_animation_end": "Called when the animation finishes.",
}


def _event_label(spec: object) -> str:
    """Read the arguments sent to Python from each event adapter's return type."""
    signatures = []
    for adapter in spec if isinstance(spec, tuple) else (spec,):
        if not callable(adapter):
            continue
        try:
            result = get_type_hints(adapter).get("return")
        except (NameError, TypeError):
            continue
        if get_origin(result) not in (tuple, list):
            continue
        payload = []
        for arg in get_args(result):
            origin = get_origin(arg)
            if not isinstance(origin, type) or not issubclass(origin, rx.Var):
                break
            value = get_args(arg)[0]
            if isinstance(value, TypeVar):
                break
            payload.append(type_label(value))
        else:
            signatures.append(f"({', '.join(payload)})")
    return " or ".join(dict.fromkeys(signatures))


def prop_entry(prop: PropDocumentation, component: type[Component]) -> Entry:
    """Keep the complete type even when a visual chip uses a shorter label.

    Args:
        prop: The documented prop.
        component: The component declaring or inheriting the prop, whose
            annotations fix the order of the type's members.

    Returns:
        The prop's reference entry.
    """
    annotation = prop_value_type(component, prop)
    description = prop.description or _PROP_DESCRIPTIONS.get(prop.name, "")
    default = prop.default_value
    # Some field docs continue with usage advice after a quoted default.
    if default and default.startswith("an empty string. "):
        description += " " + default.removeprefix("an empty string. ").rstrip(".") + "."
        default = '""'
    if default and default.startswith("`"):
        value, end, trailing = default[1:].partition("`")
        if end:
            default = value
            if note := trailing.lstrip(",. "):
                description = (
                    f"{description} {note[0].upper() + note[1:].rstrip('.')}.".strip()
                )
    return Entry(prop.name, type_label(annotation), description, default)


def component_reference(
    name: str, component: type[Component], shared: tuple[PropDocumentation, ...] = ()
) -> ComponentReference:
    """Create the same public entries for the HTML and agent renderers."""
    doc = component_documentation(component)
    own, inherited = split_props(component, doc.props)
    attrs = tuple(
        prop_entry(prop, component) for prop in inherited if prop not in shared
    )
    triggers = component.get_event_triggers()
    reference = ComponentReference(
        (doc.description or "").strip(),
        tuple(prop_entry(prop, component) for prop in own),
        tuple(
            Entry(
                handler.name,
                _event_label(triggers[handler.name]),
                handler.description
                or (
                    "Called when the selected range changes."
                    if (name, handler.name) == ("rx.recharts.Brush", "on_change")
                    else _EVENT_DESCRIPTIONS.get(handler.name, "")
                ),
            )
            for handler in doc.event_handlers
            if not handler.is_inherited
        ),
        own_fields=own,
        attributes=attrs,
        has_shared=len(attrs) < len(inherited),
        default_events=tuple(
            handler.name for handler in doc.event_handlers if handler.is_inherited
        ),
    )
    if name == "rx.select":
        return replace(
            reference,
            description="Use rx.select to create a dropdown from a list of options.",
        )
    if name == "rx.button":
        # The Literal type already enumerates every supported variant.
        return replace(
            reference,
            props=tuple(
                replace(prop, description="Controls the visual style of the button.")
                if prop.name == "variant"
                else prop
                for prop in reference.props
            ),
        )
    if name == "rx.data_editor":
        return _data_editor(reference)
    return reference


_DESCRIPTIONS = {
    "group_header_height": "Sets the height of the group header row.",
    "custom_renderers": "Custom cell renderers for the grid. Set extended_cell_types=True to use the bundled renderers instead.",
    "rows": "Total number of rows in the grid.",
    "columns": "Column titles and types in display order. For a pandas DataFrame, define the columns explicitly and pass df.values.tolist() as data.",
    "data": "One sequence per row, in column order.",
    "get_cells_for_selection": "Allow users to copy a range of selected cells.",
    "on_paste": "Enable pasting from the clipboard.",
    "freeze_columns": "Keep this many leading columns visible while scrolling horizontally. Row markers do not count.",
    "theme": "Customize grid colors, fonts and spacing with a theme object or dictionary.",
    "grid_selection": "Set the selected rows, columns and cell range. Update this value when handling on_grid_selection_change.",
    "on_grid_selection_change": "Receive the new selection and save it to the state variable bound to grid_selection.",
    "on_cell_edited": "Receive the zero-based column and row indexes and the edited cell. Update the corresponding value in state to keep the change.",
    "on_column_resize": "Receive the resized column and its new width in pixels.",
}
_DEFAULTS = {
    "rows": "len(data)",
    "get_cells_for_selection": "True",
    "on_paste": "False",
}
_EXAMPLES = {
    "columns": 'columns=[{"title": "Product", "type": "str"}, {"title": "Stock", "type": "int"}]',
    "data": 'data=[["Notebook", 12], ["Pencil", 48]]',
    "freeze_columns": "freeze_columns=1",
    "on_cell_edited": """@rx.event
def edit_cell(self, position: tuple[int, int], cell: dict):
    column, row = position
    self.data[row][column] = cell["data"]""",
}
_ARGUMENTS = {
    "on_cell_activated": "position",
    "on_cell_clicked": "position",
    "on_cell_context_menu": "position",
    "on_cell_edited": "position, cell",
    "on_group_header_clicked": "position, cell",
    "on_group_header_context_menu": "column, event",
    "on_group_header_renamed": "old_name, new_name",
    "on_header_clicked": "position",
    "on_header_context_menu": "position",
    "on_header_menu_click": "column, bounds",
    "on_item_hovered": "position",
    "on_delete": "selection",
    "on_finished_editing": "cell, movement",
    "on_row_appended": "",
    "on_grid_selection_change": "selection",
    "on_selection_cleared": "",
    "on_column_resize": "column, width",
    "on_search_close": "",
}


def _data_editor(reference: ComponentReference) -> ComponentReference:
    """Document the defaults and event arguments supplied by DataEditor.create."""

    def enrich(entry: Entry) -> Entry:
        return replace(
            entry,
            label=f"({_ARGUMENTS[entry.name]})"
            if entry.name in _ARGUMENTS
            else entry.label,
            description=_DESCRIPTIONS.get(entry.name, entry.description),
            default=_DEFAULTS.get(entry.name, entry.default),
            example=_EXAMPLES.get(entry.name),
        )

    return replace(
        reference,
        description="Display and edit tabular data in a spreadsheet-style grid. Define the columns, supply rows of data and handle edits in Python.",
        # DataEditor.create generates this callback and discards user overrides.
        props=tuple(enrich(p) for p in reference.props if p.name != "get_cell_content"),
        events=tuple(enrich(h) for h in reference.events),
    )


def shared_html_props(
    components: list[type[Component]],
) -> tuple[PropDocumentation, ...]:
    """Find inherited HTML props shared unchanged by at least two components."""
    if len(components) < 2:
        return ()
    props_by_component = [
        {prop.name: prop for prop in component_documentation(component).props}
        for component in components
    ]
    return tuple(
        prop
        for prop in generate_documentation(BaseHTML).props
        if sum(props.get(prop.name) == prop for props in props_by_component) >= 2
    )


def split_props(
    component: type[Component], props: Sequence[PropDocumentation]
) -> tuple[tuple[PropDocumentation, ...], tuple[PropDocumentation, ...]]:
    """Order a component's own props first and set its global HTML attributes apart.

    Each prop is ranked by the class in the component's MRO that declares it: the
    component and its non-HTML ancestors come first, nearest first, followed by
    attributes of the HTML element it renders. Global attributes that BaseHTML
    declares and the component does not override are returned separately.

    Args:
        component: The documented component.
        props: The component's props, in declaration order.

    Returns:
        The ordered own props and the inherited global HTML attributes.
    """
    mro = component.__mro__
    owners: dict[str, int] = {}
    for index, cls in enumerate(mro):
        for name in vars(cls).get("_own_fields", ()):
            owners.setdefault(name, index)

    ranked: list[tuple[bool, int, PropDocumentation]] = []
    global_props: list[PropDocumentation] = []
    for prop in props:
        index = owners[prop.name]
        owner = mro[index]
        if owner is BaseHTML:
            global_props.append(prop)
        else:
            # HTML ancestors' attributes follow the nearest non-HTML declarations.
            ranked.append((
                owner is not component and issubclass(owner, BaseHTML),
                index,
                prop,
            ))
    ranked.sort(key=lambda entry: entry[:2])
    return tuple(prop for _, _, prop in ranked), tuple(global_props)


def form_attribute_names(
    component: type[Component], entries: Sequence[Entry]
) -> frozenset[str]:
    """Find the HTML form attributes that a props table can collapse.

    Attributes such as ``form_action`` only matter to submit buttons, where they
    would outnumber the component's own props.

    Args:
        component: The documented component.
        entries: The component's props.

    Returns:
        The names to collapse, empty when there are too few to be worth hiding.
    """
    is_button = issubclass(component, HTMLButton)
    names = frozenset(
        entry.name
        for entry in entries
        if entry.name == "form"
        or entry.name.startswith("form_")
        or (is_button and entry.name in {"name", "type", "value"})
    )
    return names if len(names) > 2 else frozenset()


def is_plain_html_element(
    component: type[Component], shared_props: tuple[PropDocumentation, ...]
) -> bool:
    """Whether an HTML element has nothing to document beyond its description.

    Args:
        component: The component class.
        shared_props: HTML props documented once for the whole page.

    Returns:
        True for an HTML element with no props beyond the page's shared HTML
        props, and no event triggers or valid-children rules of its own.
    """
    if not shared_props or not issubclass(component, BaseHTML):
        return False
    doc = component_documentation(component)
    own_props, global_props = split_props(component, doc.props)
    return (
        not own_props
        and not component._valid_children
        and all(prop in shared_props for prop in global_props)
        and all(handler.is_inherited for handler in doc.event_handlers)
    )
