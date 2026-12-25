"""The options and Python source of a component's interactive preview.

The page renders them as controls and live code, the Markdown export as a sample.
"""

import re
import textwrap
from collections.abc import Collection, Sequence
from types import UnionType
from typing import Literal, NamedTuple, Union, _GenericAlias, get_args, get_origin

import reflex as rx
from reflex.components.component import Component
from reflex.components.radix.primitives.base import RadixPrimitiveComponent
from reflex.components.radix.themes.base import RadixThemesComponent
from reflex_base.utils.types import safe_issubclass
from reflex_docgen import PropDocumentation

from reflex_docs.utils.library import prop_value_type

_EXCLUDED_COMPONENTS = frozenset({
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
})

_STYLING_PROPS = frozenset({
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
})

# Props that a specific component visually ignores (e.g. CSS overrides or
# deprecated HTML attributes) would make confusing interactive controls.
_IGNORED_PROPS = {
    "Center": {"align", "justify"},
    "TableRoot": {"align"},
    "TableCell": {"align"},
    "TableRowHeaderCell": {"align"},
    "TableColumnHeaderCell": {"align"},
    "AccordionRoot": {"orientation"},
    "SegmentedControlRoot": {"color_scheme"},
}

# Values a playground opens with, so each preview starts in the site's own style.
_OPENING_VALUES = {
    "size": "3",
    "variant": "solid",
    "color_scheme": "gray",
    "high_contrast": True,
    "radius": "full",
}


# A preview argument that takes the value of one control.
_CONTROL_ARGUMENT = re.compile(
    r"""^(?P<indent>\s*)(?P<name>\w+)=props\.get\("(?P=name)"\),?$"""
)


class PropOptions(NamedTuple):
    """The values a control offers and the one it opens with."""

    values: tuple[object, ...]
    opening: object
    is_bool: bool


class PropLine(NamedTuple):
    """A line of the sample that sets a prop to its control's value."""

    indent: str
    name: str


def _literal_values(type_: object) -> tuple[object, ...]:
    """List a prop's options when it is a choice between literals.

    Args:
        type_: The prop's value type.

    Returns:
        The non-empty options, or nothing when other values are accepted.
    """
    if not isinstance(type_, (_GenericAlias, UnionType)):
        return ()
    origin = get_origin(type_)
    if origin is Literal:
        members = (type_,)
    elif origin in (Union, UnionType) and all(
        getattr(arg, "__name__", "") in ("Literal", "Breakpoints")
        for arg in get_args(type_)
    ):
        members = get_args(type_)
    else:
        return ()
    return tuple(
        value
        for member in members
        if get_origin(member) is Literal
        for value in get_args(member)
        if str(value)
    )


def _default_value(component: type[Component], name: str) -> object:
    """Find the value a component gives a prop that is not passed.

    Args:
        component: The documented component.
        name: The prop's name.

    Returns:
        The value, or None when the component leaves the prop unset.
    """
    field = component.get_fields().get(name)
    default = field.default if field is not None else None
    return default._var_value if isinstance(default, rx.vars.LiteralVar) else default


def prop_options(
    prop: PropDocumentation, component: type[Component]
) -> PropOptions | None:
    """Find the fixed set of values that a control can offer for a prop.

    Args:
        prop: The documented prop.
        component: The component accepting the prop.

    Returns:
        The options, or None when the prop cannot have a control.
    """
    if (
        not issubclass(component, (RadixThemesComponent, RadixPrimitiveComponent))
        or component.__name__ in _EXCLUDED_COMPONENTS
        or not safe_issubclass(get_origin(prop.type), rx.Var)
    ):
        return None
    type_ = prop_value_type(component, prop)
    opening = _OPENING_VALUES.get(prop.name)
    if safe_issubclass(type_, bool) and prop.name not in {
        "open",
        "checked",
        "as_child",
        "default_open",
        "default_checked",
    }:
        is_spinner = prop.name == "loading" and component.__name__ == "Spinner"
        return PropOptions((False, True), opening is True or is_spinner, True)
    values = _literal_values(type_)
    if not values:
        return None
    # A vertical stack opens as a column, not with the first direction there is.
    opening = next(
        (
            value
            for value in (opening, _default_value(component, prop.name))
            if value in values
        ),
        values[0],
    )
    return PropOptions(values, opening, False)


def playground_props(
    component: type[Component], props: Sequence[PropDocumentation]
) -> dict[str, PropOptions]:
    """Choose the props that a component's playground can change.

    Args:
        component: The documented component.
        props: The component's own props, in display order.

    Returns:
        The options by prop name.
    """
    names = _STYLING_PROPS - _IGNORED_PROPS.get(component.__name__, set())
    return {
        prop.name: options
        for prop in props
        if prop.name in names and (options := prop_options(prop, component))
    }


def has_playground(component: type[Component], preview: str) -> bool:
    """Whether a component can be shown without further data.

    Args:
        component: The documented component.
        preview: The source of the page's preview factory, if it has one.

    Returns:
        True when the page can render a preview.
    """
    return bool(preview) or "data" not in component.__name__.lower()


def playground_lines(
    component_call: str, preview: str, names: Collection[str]
) -> list[str | PropLine]:
    """Write the Python that creates the preview with the selected options.

    Args:
        component_call: The component's public name.
        preview: The source of the page's preview factory, if it has one.
        names: The props that have a control.

    Returns:
        The lines, with a marker for each prop that a control sets.
    """

    def props(indent: str) -> list[PropLine]:
        return [PropLine(indent, name) for name in names]

    if not preview:
        return [f"{component_call}(", '    "Preview",', *props("    "), ")"]

    source = re.sub(r"^lambda\s+\*\*props\s*:\s*", "", preview.strip())
    lines: list[str | PropLine] = []
    for line in textwrap.dedent(source).rstrip().split("\n"):
        if argument := _CONTROL_ARGUMENT.match(line):
            # Without a control the preview passes None, the same as leaving it out.
            if argument["name"] in names:
                lines.append(PropLine(argument["indent"], argument["name"]))
            continue
        before, marker, after = line.partition("**props")
        if not marker:
            lines.append(line)
            continue
        indent = line[: len(line) - len(line.lstrip())]
        if not before.strip():
            lines.extend(props(indent))
            continue
        # Inline arguments move to their own lines, one level below the call.
        call, _, arguments = before.strip().removesuffix(",").partition("(")
        if arguments.count("(") == arguments.count(")"):
            lines.append(f"{indent}{call}(")
            if arguments:
                lines.append(f"{indent}    {arguments},")
        else:
            lines.append(before.rstrip())
        lines.extend(props(indent + "    "))
        if closing := after.lstrip(", \t"):
            lines.append(indent + closing)
    return lines


def playground_code(
    component_call: str,
    component: type[Component],
    props: Sequence[PropDocumentation],
    preview: str,
) -> str:
    """Write the sample that the page shows before any option is changed.

    Args:
        component_call: The component's public name.
        component: The documented component.
        props: The component's own props, in display order.
        preview: The source of the page's preview factory, if it has one.

    Returns:
        The Python, or an empty string when the page has no playground.
    """
    options = playground_props(component, props)
    if not options or not has_playground(component, preview):
        return ""
    return "\n".join(
        line
        if isinstance(line, str)
        else f"{line.indent}{line.name}="
        + (
            str(options[line.name].opening)
            if options[line.name].is_bool
            else f'"{options[line.name].opening}"'
        )
        + ","
        for line in playground_lines(component_call, preview, options)
    )
