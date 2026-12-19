"""The Python API of every rx.ui component is the Radix component's.

``rx.button(...)`` becomes ``rx.ui.button(...)`` with the same arguments. An
intended difference is an ``[[api]]`` entry of the parity allowlist, with the
reason the migration guide gives for it.
"""

import functools
import types
from collections.abc import Callable
from typing import Any, Literal

import pytest
import reflex_components_ui
from reflex_base.components.component import Component, ComponentNamespace
from reflex_base.event import EventHandler, no_args_event_spec
from reflex_base.vars.base import Var
from reflex_components_core.core.debounce import DebounceInput
from reflex_components_core.el import elements
from reflex_components_core.el.elements.base import BaseHTML
from reflex_components_ui.base import UIComponent
from reflex_components_ui.layout.box import Box
from reflex_components_ui.style import StyleError
from ui_parity import allowlist
from ui_parity.allowlist import Allowlist, ApiEntry
from ui_parity.api import (
    ApiDifference,
    component_class,
    diff_api,
    type_shape,
    unexplained,
)

import reflex as rx


def members(namespace: ComponentNamespace) -> list[str]:
    """List the components a namespace creates beside the one it is called for.

    Args:
        namespace: A namespace of components, such as ``rx.text``.

    Returns:
        The names of its members, sorted.
    """
    return sorted(
        name
        for name in dir(namespace)
        if not name.startswith("_")
        and isinstance(getattr(namespace, name), types.MethodType)
    )


def var_members(namespace: Var) -> list[str]:
    """List the components a Var that is also a namespace creates.

    ``rx.color_mode`` is the color mode, and holds its controls.

    Args:
        namespace: The Var.

    Returns:
        The names of its members, sorted.
    """
    return sorted(
        name
        for name, member in vars(type(namespace)).items()
        if isinstance(member, staticmethod)
    )


# The components of UI SDK that have no Radix counterpart in rx: their API is
# UI SDK's, so nothing here compares them. `rx.toast` is sonner's, which
# rx.ui.toast does not mirror.
UI_SDK_ONLY = frozenset({
    "carousel",
    "collapsible",
    "image_cropper",
    "menubar",
    "navigation_menu",
    "pagination",
    "preferences",
    "resizable",
    "shortcuts",
    "timeline",
    "toast",
    "toolbar",
    "trigger_menu",
    "waterfall",
})


def component_names() -> list[str]:
    """List the names of rx.ui that create a component.

    A theme of the plugin and the design tokens are no components, and a
    component of UI SDK alone has no Radix counterpart to compare. A
    namespace is its own name when it is called, then each of its members:
    ``text``, ``text.em``. The color mode is a Var with members:
    ``color_mode.button``.

    Returns:
        The names, sorted.
    """
    names = []
    for name in reflex_components_ui.__all__:
        if name in UI_SDK_ONLY:
            continue
        value = getattr(reflex_components_ui, name)
        if isinstance(value, types.MethodType):
            names.append(name)
        elif isinstance(value, ComponentNamespace):
            # A namespace that is not called has members only.
            if callable(value):
                names.append(name)
            names.extend(f"{name}.{member}" for member in members(value))
        elif isinstance(value, Var):
            names.extend(f"{name}.{member}" for member in var_members(value))
    return sorted(names)


# The namespaces of rx.ui that rx has no counterpart of: components UI SDK
# gives behaviour to that Radix Themes does not have, and the helper that
# hides content from the page alone.
UI_ONLY = frozenset((
    "autocomplete",
    "calendar",
    "color_picker",
    "combobox",
    "command",
    "date_input",
    "date_picker",
    "file_input",
    "label",
    "listbox",
    "meter",
    "number_input",
    "otp_input",
    "password_input",
    "rating",
    "time_input",
    "toggle",
    "toggle_group",
    "token_input",
    "tree",
    "visually_hidden",
))

# The components compared with their rx counterpart.
COMPONENTS = [name for name in component_names() if name.split(".")[0] not in UI_ONLY]


# The parts rx.ui adds to a namespace of rx, and the component of rx with
# their API: a dropdown menu takes a label and a group, as a context menu does.
COUNTERPARTS = {
    "dropdown_menu.group": "context_menu.group",
    "dropdown_menu.label": "context_menu.label",
    "menu.group": "context_menu.group",
    "menu.label": "context_menu.label",
}


def counterpart(component: str) -> str:
    """Name the component of rx that a component of rx.ui has the API of.

    Args:
        component: The name of the component of rx.ui.

    Returns:
        The name in rx, the same unless rx.ui adds the component.
    """
    return COUNTERPARTS.get(component, component)


def resolve(namespace: Any, component: str) -> Any:
    """Find a component by its name in a namespace.

    Args:
        namespace: ``rx`` or ``rx.ui``.
        component: The name, dotted for a member of a namespace.

    Returns:
        What creates the component.
    """
    return functools.reduce(getattr, component.split("."), namespace)


def differences(component: str) -> list[ApiDifference]:
    """Compare a component of rx.ui with the one of the same name in rx.

    Args:
        component: The name of the component.

    Returns:
        The differences of their APIs.
    """
    return diff_api(
        component,
        component_class(resolve(rx, counterpart(component))),
        component_class(resolve(reflex_components_ui, component)),
    )


def test_every_wave_is_in_the_namespace():
    assert COMPONENTS == [
        "accordion.content",
        "accordion.header",
        "accordion.icon",
        "accordion.item",
        "accordion.root",
        "accordion.trigger",
        "alert_dialog.action",
        "alert_dialog.cancel",
        "alert_dialog.content",
        "alert_dialog.description",
        "alert_dialog.root",
        "alert_dialog.title",
        "alert_dialog.trigger",
        "aspect_ratio",
        "avatar",
        "badge",
        "blockquote",
        "box",
        "button",
        "callout",
        "callout.icon",
        "callout.root",
        "callout.text",
        "card",
        "center",
        "checkbox",
        "checkbox_cards.item",
        "checkbox_cards.root",
        "checkbox_group.item",
        "checkbox_group.root",
        "code",
        "color_mode.button",
        "color_mode.icon",
        "color_mode.switch",
        "container",
        "context_menu.checkbox",
        "context_menu.content",
        "context_menu.group",
        "context_menu.item",
        "context_menu.label",
        "context_menu.radio",
        "context_menu.radio_group",
        "context_menu.root",
        "context_menu.separator",
        "context_menu.sub",
        "context_menu.sub_content",
        "context_menu.sub_trigger",
        "context_menu.trigger",
        "data_list.item",
        "data_list.label",
        "data_list.root",
        "data_list.value",
        "dialog",
        "dialog.close",
        "dialog.content",
        "dialog.description",
        "dialog.root",
        "dialog.title",
        "dialog.trigger",
        "divider",
        "drawer",
        "drawer.close",
        "drawer.content",
        "drawer.description",
        "drawer.handle",
        "drawer.overlay",
        "drawer.portal",
        "drawer.root",
        "drawer.title",
        "drawer.trigger",
        "dropdown_menu.content",
        "dropdown_menu.group",
        "dropdown_menu.item",
        "dropdown_menu.label",
        "dropdown_menu.root",
        "dropdown_menu.separator",
        "dropdown_menu.sub",
        "dropdown_menu.sub_content",
        "dropdown_menu.sub_trigger",
        "dropdown_menu.trigger",
        "flex",
        "form",
        "form.control",
        "form.field",
        "form.label",
        "form.message",
        "form.root",
        "form.submit",
        "form.validity_state",
        "grid",
        "heading",
        "hover_card",
        "hover_card.content",
        "hover_card.root",
        "hover_card.trigger",
        "hstack",
        "icon_button",
        "input",
        "input.slot",
        "inset",
        "link",
        "list",
        "list.item",
        "list.ordered",
        "list.unordered",
        "list_item",
        "menu.content",
        "menu.group",
        "menu.item",
        "menu.label",
        "menu.root",
        "menu.separator",
        "menu.sub",
        "menu.sub_content",
        "menu.sub_trigger",
        "menu.trigger",
        "ordered_list",
        "popover.close",
        "popover.content",
        "popover.root",
        "popover.trigger",
        "progress",
        "radio",
        "radio.item",
        "radio.root",
        "radio_cards.item",
        "radio_cards.root",
        "radio_group",
        "radio_group.item",
        "radio_group.root",
        "scroll_area",
        "section",
        "segmented_control.item",
        "segmented_control.root",
        "select",
        "select.content",
        "select.group",
        "select.item",
        "select.label",
        "select.root",
        "select.separator",
        "select.trigger",
        "separator",
        "skeleton",
        "slider",
        "spacer",
        "spinner",
        "stack",
        "switch",
        "table.body",
        "table.cell",
        "table.column_header_cell",
        "table.header",
        "table.root",
        "table.row",
        "table.row_header_cell",
        "tabs",
        "tabs.content",
        "tabs.list",
        "tabs.root",
        "tabs.trigger",
        "text",
        "text.em",
        "text.kbd",
        "text.quote",
        "text.span",
        "text.strong",
        "text_area",
        "text_field",
        "text_field.slot",
        "theme",
        "theme_panel",
        "tooltip",
        "unordered_list",
        "vstack",
    ]


def test_collections_are_in_the_namespace():
    collections = {"autocomplete", "combobox", "command", "listbox", "tree"}
    assert [
        name for name in component_names() if name.split(".")[0] in collections
    ] == [
        "autocomplete",
        *(
            f"autocomplete.{part}"
            for part in (
                "arrow", "clear", "content", "control", "empty", "group",
                "group_label", "input", "item", "item_icon", "item_text",
                "label", "list", "root", "separator", "status", "trigger",
            )
        ),
        "combobox",
        *(
            f"combobox.{part}"
            for part in (
                "arrow", "chip", "chip_remove", "chips", "chips_overflow", "clear",
                "content", "control", "create_option", "empty", "group",
                "group_label", "input", "item", "item_icon", "item_indicator",
                "item_text", "label", "list", "root", "select_all", "separator",
                "status", "trigger", "value", "value_icon",
            )
        ),
        "command",
        *(
            f"command.{part}"
            for part in (
                "empty", "group", "group_label", "input", "item", "item_icon",
                "item_text", "list", "page", "root", "separator", "shortcut",
                "status",
            )
        ),
        "listbox",
        *(
            f"listbox.{part}"
            for part in (
                "group", "group_label", "item", "item_icon", "item_indicator",
                "root", "separator",
            )
        ),
        "tree",
        *(
            f"tree.{part}"
            for part in (
                "group", "item", "item_checkbox", "item_indicator", "item_label",
                "root",
            )
        ),
    ]  # fmt: skip


def test_components_without_a_radix_counterpart_are_not_in_rx():
    """A namespace listed as rx.ui's own has no counterpart in rx, so nothing to compare."""
    assert sorted(name for name in UI_ONLY if hasattr(rx, name)) == []


@pytest.mark.parametrize(
    "namespace",
    [
        "accordion",
        "alert_dialog",
        "callout",
        "checkbox",
        "context_menu",
        "data_list",
        "dialog",
        "drawer",
        "dropdown_menu",
        "form",
        "hover_card",
        "input",
        "list",
        "menu",
        "popover",
        "radio",
        "radio_group",
        "segmented_control",
        "table",
        "tabs",
        "text",
        "text_field",
    ],
)
def test_namespace_has_the_members_of_its_radix_counterpart(namespace: str):
    added = [
        name.removeprefix(f"{namespace}.")
        for name in COUNTERPARTS
        if name.startswith(f"{namespace}.")
    ]
    assert members(getattr(reflex_components_ui, namespace)) == sorted([
        *members(getattr(rx, namespace)),
        *added,
    ])


def test_color_mode_has_the_members_of_its_radix_counterpart():
    assert var_members(reflex_components_ui.color_mode) == var_members(rx.color_mode)


def test_every_component_has_the_api_of_its_radix_counterpart():
    found = [item for name in COMPONENTS for item in differences(name)]
    # The style keywords rx passes on as CSS keys and rx.ui refuses, on every
    # component that does not declare them, as the next test holds them to.
    found += [
        ApiDifference("*", "style", shorthand, "a CSS key", None)
        for shorthand in SPACING_SHORTHANDS
    ]
    found.append(
        ApiDifference("*", "style", UNITLESS_LENGTH, "dropped by the browser", None)
    )
    # The components whose element takes no children, which rx drops.
    found += [
        ApiDifference(component, "children", "*children", "dropped", None)
        for component in REFUSES_CHILDREN
    ]
    unlisted, stale = unexplained(found, allowlist.load())
    assert unlisted == [], (
        "rx.ui differs from rx: match the Radix component, or list the "
        "difference under [[api]] in allowlist.toml with its reason."
    )
    assert stale == [], "These [[api]] names are differences no more: remove them."


# The margin and padding props of Radix Themes, and the style each one stands
# for. An rx component that does not declare one passes it on as a CSS key,
# which the browser ignores, so the parity of props cannot see it.
SPACING_SHORTHANDS = {
    "m": "margin",
    "mx": "margin_x",
    "my": "margin_y",
    "mt": "margin_top",
    "mr": "margin_right",
    "mb": "margin_bottom",
    "ml": "margin_left",
    "p": "padding",
    "px": "padding_x",
    "py": "padding_y",
    "pt": "padding_top",
    "pr": "padding_right",
    "pb": "padding_bottom",
    "pl": "padding_left",
}

# What a component needs to be created at all.
ARGUMENTS: dict[str, tuple[Any, ...]] = {
    "callout": ("Text",),
    "context_menu.radio": (["a"],),
    "drawer.close": (rx.ui.button("Close"),),
    "drawer.trigger": (rx.ui.button("Open"),),
    "icon_button": ("menu",),
    "radio": (["a"],),
    "radio_group": (["a"],),
    "select": (["a"],),
}


# The element that takes the styles of a component that is not one element,
# and that an error names, where it is not the one the component is named for.
STYLED = {
    "callout": "rx.ui.callout.root",
    "checkbox": "rx.ui.checkbox",
    "context_menu.radio": "rx.ui.radio_group.root",
    "radio": "rx.ui.radio_group.root",
    "radio_group": "rx.ui.radio_group.root",
    "select": "rx.ui.select.trigger",
}

# The components rx.ui does not style: an icon and a portal, which pass what
# they are given on, or drop it, as their rx counterparts do.
NOT_STYLED = ("accordion.icon", "drawer.portal")

# The components that take no props at all, in either namespace: the icon of
# the color mode is a condition between two components.
NO_PROPS = ("color_mode.icon",)


# The element that takes a style key, where it is not the one STYLED names.
STYLED_BY_KEY = {
    ("checkbox", "gap"): "rx.ui.flex",
}


def _check_css_keywords(
    component: str, keywords: dict[str, Any], message: Callable[[str, str], str]
) -> None:
    """Hold a component to what rx does with keywords it passes on to CSS.

    Each is a prop where the Radix component declares it, and otherwise an
    error of rx.ui, unless rx.ui does not style the component.

    Args:
        component: The name of the component.
        keywords: The value to give each keyword.
        message: The error of a keyword, from the name of the element that
            takes it and the keyword.
    """
    reference = component_class(resolve(rx, counterpart(component))).get_fields()
    candidate = component_class(resolve(reflex_components_ui, component))
    create = resolve(reflex_components_ui, component)
    arguments = ARGUMENTS.get(component, ())
    if component in NO_PROPS:
        for namespace in (rx, reflex_components_ui):
            for key, value in keywords.items():
                with pytest.raises(TypeError):
                    resolve(namespace, component)(*arguments, **{key: value})
        return
    for key, value in keywords.items():
        if key in reference:
            assert key in candidate.get_fields()
            continue
        if component in NOT_STYLED:
            assert not isinstance(create(*arguments, **{key: value}), UIComponent)
            continue
        name = (
            STYLED_BY_KEY.get((component, key))
            or STYLED.get(component)
            # The stub of the base class leaves its private members out.
            or candidate._display_name()  # pyright: ignore[reportAttributeAccessIssue]
        )
        with pytest.raises(StyleError) as error:
            create(*arguments, **{key: value})
        assert str(error.value) == message(name, key)


@pytest.mark.parametrize("component", COMPONENTS)
def test_spacing_props_are_props_or_name_the_style_to_use(ui_plugin, component: str):
    """A margin or padding prop is one where Radix declares it, else an error.

    Args:
        ui_plugin: The configured plugin.
        component: The name of the component.
    """
    _check_css_keywords(
        component,
        dict.fromkeys(SPACING_SHORTHANDS, "2"),
        lambda name, key: (
            f'{name}: "{key}" is not a CSS property, and '
            f"{name.replace('rx.ui.', 'rx.', 1)} ignores it too. Use "
            f'{SPACING_SHORTHANDS[key]}="var(--space-2)" (or rx.ui.tokens.space[2]) '
            f'for the spacing Radix\'s {key}="2" means.'
        ),
    )


# A length written as a number without a unit, as rx passes it on to CSS.
UNITLESS_LENGTH = "length without a unit"
# The length styles a layout is given most, each as such a number.
LENGTHS = ("gap", "padding", "margin", "width")


@pytest.mark.parametrize("component", COMPONENTS)
def test_unitless_lengths_are_props_or_name_the_units_to_use(ui_plugin, component: str):
    """A length without a unit is a prop where Radix declares it, else an error.

    Args:
        ui_plugin: The configured plugin.
        component: The name of the component.
    """
    _check_css_keywords(
        component,
        dict.fromkeys(LENGTHS, "3"),
        lambda name, key: (
            f'{name}: {key}="3" is a number without a unit, which the browser '
            f"drops: {name.replace('rx.ui.', 'rx.', 1)} ignores it too. Use "
            f'{key}="3px" for pixels, or {key}="var(--space-3)" '
            "(rx.ui.tokens.space[3]) for step 3 of the spacing scale."
        ),
    )


@pytest.mark.parametrize("component", COMPONENTS)
def test_every_tag_as_can_select_has_its_attributes(component: str):
    """An element ``as_`` renders as another tag takes the attributes of that tag.

    The tags are those the component renders: as in Radix Themes, ``as_``
    names others that render the default tag.

    Args:
        component: The name of the component.
    """
    candidate = component_class(resolve(reflex_components_ui, component))
    if not issubclass(candidate, UIComponent):
        return
    fields = candidate.get_fields()
    common = set(BaseHTML.get_fields())
    missing = {
        tag: sorted(
            set(getattr(elements, tag.capitalize()).get_fields()) - common - set(fields)
        )
        for tag in sorted(candidate._as_tags)  # pyright: ignore[reportAttributeAccessIssue]
    }
    assert {tag: names for tag, names in missing.items() if names} == {}


class ControlState(rx.State):
    """What a control is bound to."""

    text: str = ""

    @rx.event
    def set_text(self, text: str):
        """Follow the control.

        Args:
            text: Its text.
        """
        self.text = text


# The props of the wrapper rx puts around a control bound to state that are
# its own, not the control's, and what each renders as.
DEBOUNCE_PROPS = {
    "debounce_timeout": (1000, "debounceTimeout:1000"),
    "force_notify_by_enter": (True, "forceNotifyByEnter:true"),
    "force_notify_on_blur": (True, "forceNotifyOnBlur:true"),
}


def _debounce_wrapper(rendered: dict[str, Any]) -> dict[str, Any] | None:
    """Find the wrapper of a control in a rendered tree.

    Args:
        rendered: The render of a component.

    Returns:
        The render of the wrapper, or None.
    """
    if rendered.get("name") == "DebounceInput":
        return rendered
    for child in rendered.get("children", ()):
        if (found := _debounce_wrapper(child)) is not None:
            return found
    return None


def test_the_debounce_props_are_the_wrapper_s_own():
    copied = {"value", "element", "input_ref", "min_length", "on_change"}
    assert sorted(set(DebounceInput.get_props()) - copied) == sorted(DEBOUNCE_PROPS)


def test_controls_take_the_props_of_the_wrapper_rx_puts_them_in(ui_plugin):
    """Where rx wraps a control bound to state, rx.ui takes the wrapper's props.

    They are no fields of the rx component: its create passes them on.

    Args:
        ui_plugin: The configured plugin.
    """
    bound = {"value": ControlState.text, "on_change": ControlState.set_text}
    wrapped = []
    for component in COMPONENTS:
        try:
            reference = resolve(rx, counterpart(component))(**bound)
        except Exception:  # A component that needs other arguments.
            continue
        if not isinstance(reference, DebounceInput):
            continue
        wrapped.append(component)
        candidate = resolve(reflex_components_ui, component)(
            **bound, **{prop: value for prop, (value, _) in DEBOUNCE_PROPS.items()}
        )
        wrapper = _debounce_wrapper(candidate.render())
        assert wrapper is not None
        rendered = {prop.partition(":")[0]: prop for prop in wrapper["props"]}
        assert [
            rendered.get(expected.partition(":")[0])
            for _, expected in DEBOUNCE_PROPS.values()
        ] == [expected for _, expected in DEBOUNCE_PROPS.values()]
    assert wrapped == ["input", "text_area", "text_field"]


def wrapper(without: str | None = None) -> type[Component]:
    """Fork the Radix box as a wave does: a wrapper with the same props.

    Args:
        without: A prop to leave out of the wrapper.

    Returns:
        The wrapper.
    """
    reference = component_class(rx.box)
    fields = reference.get_fields()
    return type(
        "Box",
        (UIComponent,),
        {
            "__annotations__": {
                name: fields[name].annotated_type
                for name in reference.get_props()
                if name != without
            },
            "__module__": __name__,
        },
    )


def test_box_wrapper_with_every_prop_has_no_difference():
    assert diff_api("box", component_class(rx.box), wrapper()) == []


def test_removing_a_prop_from_the_wrapper_is_a_difference():
    found = diff_api("box", component_class(rx.box), wrapper(without="title"))
    assert found == [
        ApiDifference(
            component="box",
            kind="prop",
            name="title",
            reference="Var[str]",
            candidate=None,
        )
    ]
    # The parity test fails on it: nothing lists the difference.
    assert unexplained(found, Allowlist()) == (found, [])


def test_box_has_the_props_of_the_radix_box_and_nothing_is_allowlisted():
    assert differences("box") == []
    assert [entry for entry in allowlist.load().api if entry.component == "box"] == []


class Reference(Component):
    """A component as Radix has it."""

    size: Var[Literal["1", "2", "3"]]
    variant: Var[Literal["solid", "soft"]]
    loading: Var[bool]
    on_open_change: EventHandler[no_args_event_spec]


class Candidate(Component):
    """Its fork: a size less, a renamed prop, another trigger."""

    size: Var[Literal["2", "1"]]
    variant: Var[Literal["soft", "solid"]]
    busy: Var[bool]
    on_toggle: EventHandler[no_args_event_spec]


def test_diff_api_finds_props_types_and_event_triggers():
    assert diff_api("thing", Reference, Candidate) == [
        ApiDifference("thing", "event", "on_open_change", "trigger", None),
        ApiDifference("thing", "event", "on_toggle", None, "trigger"),
        ApiDifference("thing", "prop", "busy", None, "Var[bool]"),
        ApiDifference("thing", "prop", "loading", "Var[bool]", None),
        ApiDifference(
            "thing",
            "type",
            "size",
            "Var[Literal['1', '2', '3']]",
            "Var[Literal['1', '2']]",
        ),
    ]


def test_unexplained_separates_the_unlisted_from_the_stale():
    found = diff_api("thing", Reference, Candidate)
    listed = ApiEntry(
        component="thing",
        kind="prop",
        names=("busy", "loading", "color"),
        reason="Renamed.",
    )
    other = ApiEntry(
        component="other", kind="event", names=("on_toggle",), reason="Another."
    )
    assert unexplained(found, Allowlist(api=(listed, other))) == (
        [found[0], found[1], found[4]],
        [(listed, "color"), (other, "on_toggle")],
    )


def test_type_shape_ignores_where_a_type_is_defined_and_its_order():
    responsive: Any = Var[Literal["2", "1"] | dict[str, Literal["1", "2"]]]
    assert type_shape(responsive) == (
        "Var[Literal['1', '2'] | dict[str, Literal['1', '2']]]"
    )
    assert type_shape(Var[int | None]) == "Var[None | int]"
    assert type_shape(Box) == "Box"


def test_component_class_reads_a_factory_and_a_namespace():
    assert component_class(rx.ui.box) is Box
    assert component_class(rx.select).__name__ == "HighLevelSelect"


@pytest.mark.parametrize("component", COMPONENTS)
def test_errors_name_the_component_and_its_rx_counterpart_as_an_app_writes_them(
    component: str,
):
    """The name of a component in its errors is a public name, in both namespaces.

    Args:
        component: The name of the component.
    """
    cls = component_class(resolve(reflex_components_ui, component))
    if not issubclass(cls, UIComponent):
        return
    # The stub of the base class leaves its private members out.
    shown = cls._display_name()  # pyright: ignore[reportAttributeAccessIssue]
    assert shown.startswith("rx.ui.")
    public = shown.removeprefix("rx.ui.")
    assert component_class(resolve(reflex_components_ui, public)) is cls
    resolve(rx, counterpart(public))


# The elements that take no children: React refuses a child of one with an
# error that takes the page down.
VOID_ELEMENTS = frozenset((
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
    "source", "track", "wbr",
))  # fmt: skip

# The components rendered as a void element that rx gives a child to drop,
# where rx.ui refuses it.
REFUSES_CHILDREN = ("color_mode.switch", "switch")


def _refused_children(component: str) -> str:
    """Write the error of a switch given the text "label" as a child.

    Args:
        component: The name of the component.

    Returns:
        The error.
    """
    name = f"rx.ui.{component}"
    return (
        f"{name}: the switch is a native input, which takes no children, and "
        f"rx.{component} drops them. Put the text beside it in a label: "
        f'rx.ui.text(rx.ui.flex({name}(), "label", spacing="2"), as_="label").'
    )


def _void_elements_with_children(component: Component) -> list[str]:
    """Find the void elements a component renders with children.

    Args:
        component: The component.

    Returns:
        The type of each, in the order of the tree.
    """
    found = [
        type(component).__name__
        for _ in [None]
        if component.tag in VOID_ELEMENTS and component.children
    ]
    for child in component.children:
        if isinstance(child, Component):
            found += _void_elements_with_children(child)
    return found


@pytest.mark.parametrize("component", COMPONENTS)
def test_a_text_child_is_rendered_or_refused(ui_plugin, component: str):
    """A text child renders where the element takes one, and is refused elsewhere.

    Args:
        ui_plugin: The configured plugin.
        component: The name of the component.
    """
    create = resolve(reflex_components_ui, component)
    arguments = (*ARGUMENTS.get(component, ()), "label")
    if component in REFUSES_CHILDREN:
        with pytest.raises(StyleError) as error:
            create(*arguments)
        assert str(error.value) == _refused_children(component)
        return
    try:
        created = create(*arguments)
    except (StyleError, TypeError, ValueError):
        # Refused while compiling, with an error of its own.
        return
    assert _void_elements_with_children(created) == []
