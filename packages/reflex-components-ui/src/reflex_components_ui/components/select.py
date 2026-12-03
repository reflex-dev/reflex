"""A select: the parts of ``@ui-sdk/react/select``, in the look of Radix Themes.

UI SDK opens the list in the top layer beside its trigger, moves through
the options with the keys and by typing, shows the chosen option in the
trigger, in the page the server sends too, and keeps the value in an input
a form submits.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler, no_args_event_spec, passthrough_event_spec
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.core.foreach import foreach
from reflex_components_core.el import elements

from reflex_components_ui._ui_sdk_parts import SelectVars
from reflex_components_ui.base import Part
from reflex_components_ui.components._group import descendants, literal
from reflex_components_ui.components._sdk import (
    PlacedContent,
    PopupRootPart,
    SDKPart,
    entry,
)
from reflex_components_ui.event import with_details
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.select import (
    SELECT_CONTENT,
    SELECT_ITEM,
    SELECT_LABEL,
    SELECT_SEPARATOR,
    SELECT_TRIGGER,
)
from reflex_components_ui.themes import LiteralAccentColor

_LIBRARY = entry("select")

_CHEVRON = (
    "M0.135232 3.15803C0.324102 2.95657 0.640521 2.94637 0.841971 3.13523"
    "L4.5 6.56464L8.158 3.13523C8.3595 2.94637 8.6759 2.95657 8.8648 3.15803"
    "C9.0536 3.35949 9.0434 3.67591 8.842 3.86477L4.84197 7.6148"
    "C4.64964 7.7951 4.35036 7.7951 4.15803 7.6148L0.158031 3.86477"
    "C-0.0434285 3.67591 -0.0536285 3.35949 0.135232 3.15803Z"
)
_CHECK = (
    "M8.53547 0.62293C8.88226 0.849446 8.97976 1.3142 8.75325 1.66099"
    "L4.5083 8.1599C4.38833 8.34356 4.19397 8.4655 3.9764 8.49358"
    "C3.75883 8.52167 3.53987 8.45309 3.3772 8.30591L0.616113 5.80777"
    "C0.308959 5.52987 0.285246 5.05559 0.563148 4.74844"
    "C0.84105 4.44128 1.31533 4.41757 1.62249 4.69547L3.73256 6.60459"
    "L7.49741 0.840706C7.72393 0.493916 8.18868 0.396414 8.53547 0.62293Z"
)


def _icon(part: str, path: str, **attributes: Any) -> Component:
    """Create one of the icons Radix Themes draws in a select.

    Args:
        part: The part of the style table that sizes it.
        path: The outline of the icon.
        **attributes: The attributes of the path.

    Returns:
        The icon, which is nothing to assistive technology.
    """
    return Part.create(
        elements.svg.path(d=path, custom_attrs=attributes),
        part=part,
        tag="svg",
        custom_attrs={
            "width": "9",
            "height": "9",
            "viewBox": "0 0 9 9",
            "fill": "currentcolor",
            "xmlns": "http://www.w3.org/2000/svg",
            "aria-hidden": True,
        },
    )


class SelectRoot(PopupRootPart):
    """Displays a list of options for the user to pick from, triggered by a button."""

    # The value: what an app binds most, and the open state a select keeps.
    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = (
        (
            "value",
            "value",
            "onValueChange",
            "on_change",
        ),
    )

    # A form finds the name this submits under, for a handler that types it.
    _is_form_control: ClassVar[bool] = True

    library = _LIBRARY

    tag = "Select"

    _sdk_names: ClassVar[dict[str, str]] = {"onChange": "onValueChange"}

    # The arrow keys stop at the ends, as in Radix: UI SDK goes round.
    _defaults: ClassVar[dict[str, Any]] = {"loop": False}

    size: Var[Responsive[Literal["1", "2", "3"]]] = field(
        doc=(
            'The size of the select trigger. Defaults to `"2"` (medium). '
            'Use `"1"` for compact UIs like data tables, toolbars, or dense forms '
            'with many fields. Use `"3"` for prominent calls-to-action or main '
            "page elements where the dropdown is the primary focus."
        )
    )

    default_value: Var[str] = field(
        doc=(
            "The value that's selected when the dropdown first renders. Use this "
            "when you want the select to start with a specific option but don't "
            "need to track the user's choice in app state. The value must match "
            "one of the options in the list. If both `value` and `default_value` "
            "are provided, `value` takes precedence."
        )
    )

    value: Var[str] = field(
        doc=(
            "The currently selected value of the dropdown. When set, the component "
            "reflects this value and you must update it via an `on_change` event "
            "handler. Use this when you need the selected value to drive other "
            "parts of your app, like filtering a table, updating a chart, or "
            "saving to a database. For a simpler pattern where you only need to "
            "set the initial value, use `default_value` instead."
        )
    )

    default_open: Var[bool] = field(
        doc=(
            "Whether the dropdown menu is open when the component first renders. "
            "Defaults to `False`. Useful for guided onboarding flows, tutorial "
            "overlays, or when you want the menu visible immediately on page load "
            "to draw user attention."
        )
    )

    open: Var[bool] = field(
        doc=(
            "Controls whether the dropdown menu is currently open. When set, you "
            "must update this prop via an `on_open_change` event handler. Use "
            "this to programmatically open or close the dropdown. For example, "
            "opening it automatically when a user clicks a related button "
            "elsewhere on the page, or closing it after a successful selection "
            "in a multi-step form."
        )
    )

    name: Var[str] = field(
        doc=(
            "The name attribute used when the select is submitted as part of an "
            "HTML form. This becomes the key in the submitted form data. If "
            "omitted, the select's value won't be included in form submissions. "
            "See [Forms](/docs/library/forms/form) for more on integrating "
            "selects with form validation and submission."
        )
    )

    disabled: Var[bool] = field(
        doc=(
            "When `True`, the user cannot interact with the select. The trigger "
            "appears in a muted style and clicking has no effect. Defaults to "
            "`False`. Useful for forms where a field shouldn't be editable based "
            "on other state, like a confirmation step, a permission-restricted "
            "view, or a field that's locked while data is loading. To disable "
            "individual options instead of the entire select, use the "
            "[low-level Select API](/docs/library/forms/select/low) and set "
            "`disabled` on specific `rx.select.item` components."
        )
    )

    required: Var[bool] = field(
        doc=(
            "When `True` and the select is inside an `rx.form.root`, the form "
            "cannot be submitted until the user selects a value. Defaults to "
            "`False`. Pairs with `name` to enforce required form fields. Note: "
            "this does not affect the select's visual appearance. For visual "
            "indication that a field is required, add a label with an asterisk "
            "yourself."
        )
    )

    on_change: EventHandler[with_details(passthrough_event_spec(str))] = field(
        doc=(
            "Fires when the user selects a different option from the dropdown. "
            "The handler receives the new value as a string. Use this with "
            "`value` to create a fully reactive select bound to state. The event "
            "also fires when the value is updated programmatically via state, so "
            "it's a reliable signal for any value change, not just user clicks."
        )
    )

    on_open_change: EventHandler[with_details(passthrough_event_spec(bool))] = field(
        doc=(
            "Fires when the dropdown menu opens or closes. The handler receives "
            "a boolean, `True` when opening, `False` when closing. Useful for "
            "triggering analytics events, prefetching data for the dropdown "
            "options when the menu opens, or animating related UI elements "
            "(like a sidebar or tooltip) when the menu appears."
        )
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create a select, which chooses nothing for a value of ``""``, as Radix does.

        UI SDK chooses nothing only for null: an empty value is sent as null,
        and stays controlled, and an empty default is no default.

        Args:
            *children: The trigger and the list.
            **props: The properties of the select.

        Returns:
            The select.
        """
        if "value" in props:
            value = literal(props["value"])
            if isinstance(value, Var):
                props["value"] = Var(
                    f"({value!s} || null)",
                    _var_type=value._var_type,
                    _var_data=value._get_all_var_data(),
                )
            elif value == "":
                props["value"] = Var("null", _var_type=str)
        default = literal(props.get("default_value"))
        if not isinstance(default, Var) and default == "":
            del props["default_value"]
        return super().create(*children, **props)

    def _post_init(self, *args, **kwargs):
        """Initialize the select, and give its trigger and its list its size.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        super()._post_init(*args, **kwargs)
        for part in descendants(self, (SelectTrigger, SelectContent)):  # pyright: ignore[reportArgumentType]
            part._join(self)

    def _exclude_props(self) -> list[str]:
        """Keep the size off the select, which is no element: its parts take it.

        Returns:
            The props read as styles, and the size.
        """
        return [*super()._exclude_props(), "size"]


class _SelectShown(SDKPart, Part):
    """What the trigger shows: the chosen option, or the placeholder."""

    library = _LIBRARY

    tag = "SelectValue"

    _named_as: ClassVar[str | None] = "select.trigger"

    placeholder: Var[str] = field(doc="What the trigger shows while nothing is chosen.")


class SelectTrigger(SDKPart):
    """The button that toggles the select."""

    library = _LIBRARY

    tag = "SelectTrigger"

    styles: ClassVar[ComponentStyles] = SELECT_TRIGGER

    variant: Var[Literal["classic", "surface", "soft", "ghost"]] = field(
        doc=(
            "The visual style of the trigger. Same options and behavior as the "
            "`variant` prop on `rx.select.root`. Setting it here allows "
            "different visual styles between the trigger and content when "
            "composing custom selects."
        )
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc=(
            "The text color of the trigger label. Accepts any Reflex color "
            "token. Use to make the trigger text stand out. For example, a red "
            "trigger color for an error state, or muted gray for a "
            "placeholder-like appearance."
        )
    )

    radius: Var[Literal["none", "small", "medium", "large", "full"]] = field(
        doc=(
            "The border radius of the trigger. Same behavior as the `radius` "
            "prop on `rx.select.root`, but scoped to just the trigger button "
            "when using the low-level API."
        )
    )

    placeholder: Var[str] = field(
        doc=(
            "The text displayed in the trigger button when no option is "
            "selected. Same behavior as the `placeholder` prop on "
            "`rx.select.root`, but set on the trigger directly in the low-level "
            "API. Hidden automatically once a value is selected."
        )
    )

    _valid_parents: ClassVar[list[str]] = ["SelectRoot"]

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create a SelectTrigger.

        Args:
            *children: What the trigger shows in place of the chosen option.
            **props: The properties of the component.

        Returns:
            The SelectTrigger component: a button around what it shows and
            the icon of a select.
        """
        if children:
            shown = Part.create(*children, part="shown", tag="span")
        else:
            placeholder = props.get("placeholder")
            shown = _SelectShown.create(
                part="shown",
                **({} if placeholder is None else {"placeholder": placeholder}),
            )
        return super().create(shown, _icon("icon", _CHEVRON), **props)

    def _post_init(self, *args, **kwargs):
        """Initialize the trigger, with the look of a select without props.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        # What the style table reads as a variant: the select sets it.
        self._size: Any = None
        super()._post_init(*args, **kwargs)

    def _join(self, select: SelectRoot) -> None:
        """Take the size of the select the trigger is in.

        Args:
            select: The select.
        """
        self._size = select.size
        # The parts take their styles again: the size is one of theirs.
        for part in descendants(self, Part):
            part._merged = None  # pyright: ignore[reportAttributeAccessIssue]
        self._merge_styles()  # pyright: ignore[reportAttributeAccessIssue]

    def _exclude_props(self) -> list[str]:
        """Keep the placeholder off the button: what it shows says it.

        Returns:
            The props read as styles, and the placeholder.
        """
        return [*super()._exclude_props(), "placeholder"]


class SelectContent(PlacedContent):
    """The component that pops out when the select is open."""

    library = _LIBRARY

    tag = "SelectContent"

    styles: ClassVar[ComponentStyles] = SELECT_CONTENT

    # Where Radix Themes places the list of a select.
    _placement: ClassVar[dict[str, Any]] = {
        "side": "bottom",
        "align": "start",
        "sideOffset": 4,
        "collisionPadding": 10,
    }

    variant: Var[Literal["solid", "soft"]] = field(
        doc=(
            "The visual style of the dropdown menu surface. Defaults to "
            '`"solid"`. Use `"soft"` for a more subtle, translucent menu '
            "background. Particularly effective on colored or image backgrounds."
        )
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc=(
            "Overrides the theme's accent color for the dropdown menu "
            "specifically. Affects the highlight color when hovering or "
            "arrow-key-navigating through items. Can differ from the trigger's "
            "`color_scheme` for stylistic effect."
        )
    )

    high_contrast: Var[bool] = field(
        doc=(
            "When `True`, increases the contrast inside the dropdown menu. "
            "Particularly useful when the menu opens over a busy background. "
            "Defaults to `False`."
        )
    )

    position: Var[Literal["item-aligned", "popper"]] = field(
        doc=(
            "Controls how the dropdown menu positions itself relative to the "
            "trigger. Same behavior as `position` on `rx.select.root`. Defaults "
            'to `"item-aligned"`. Set to `"popper"` when placing the select '
            "inside a Drawer, Dialog, or Popover."
        )
    )

    side: Var[Literal["top", "right", "bottom", "left"]] = field(
        doc=(
            "Which side of the trigger the dropdown should appear on when using "
            '`position="popper"`. Defaults to `"bottom"`. Useful when the '
            "trigger is near the bottom of the viewport and the default "
            "placement would cause the menu to be clipped."
        )
    )

    side_offset: Var[int] = field(
        doc=(
            "The distance in pixels between the trigger and the dropdown menu "
            'when `position="popper"`. Defaults to `0`. Increase for visual '
            "separation between the trigger and menu."
        )
    )

    align: Var[Literal["start", "center", "end"]] = field(
        doc=(
            "Horizontal alignment of the dropdown menu relative to the trigger "
            'when `position="popper"`. Defaults to `"start"`. Use `"end"` for '
            "right-aligned dropdowns in RTL layouts or when the trigger is on "
            "the right side of a container."
        )
    )

    align_offset: Var[int] = field(
        doc=(
            'Pixel offset for the alignment when `position="popper"`. Defaults '
            "to `0`. Use to fine-tune the dropdown's horizontal position."
        )
    )

    on_close_auto_focus: EventHandler[no_args_event_spec] = field(
        doc="Fired when the select content is closed."
    )

    on_escape_key_down: EventHandler[no_args_event_spec] = field(
        doc="Fired when the escape key is pressed."
    )

    on_pointer_down_outside: EventHandler[no_args_event_spec] = field(
        doc="Fired when a pointer down event happens outside the select content."
    )

    def _post_init(self, *args, **kwargs):
        """Initialize the list, with the look of a select without props.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        # What the style table reads as a variant: the select sets it.
        self._size: Any = None
        super()._post_init(*args, **kwargs)

    def _join(self, select: SelectRoot) -> None:
        """Take the size of the select the list is in.

        Args:
            select: The select.
        """
        self._size = select.size
        self._merge_styles()  # pyright: ignore[reportAttributeAccessIssue]

    def _exclude_props(self) -> list[str]:
        """Keep the position off the list: UI SDK says it otherwise.

        Returns:
            The props read as styles, and the position.
        """
        return [*super()._exclude_props(), "position"]

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the list, over its trigger where it is aligned with it.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag: a list of ``position="item-aligned"`` lies over its
            trigger with the chosen option on it, as UI SDK's
            ``alignItemWithTrigger`` does.
        """
        tag = super()._render(props)
        position = literal(self.position)
        if isinstance(position, Var):
            return tag.add_props(
                alignItemWithTrigger=Var(
                    f'({position!s} === "item-aligned")',
                    _var_type=bool,
                    _var_data=position._get_all_var_data(),
                )
            )
        if position is None or position == "popper":
            return tag
        return tag.add_props(alignItemWithTrigger=True)


class SelectGroup(SDKPart):
    """Used to group multiple items."""

    library = _LIBRARY

    tag = "SelectGroup"

    _valid_parents: ClassVar[list[str]] = ["SelectContent"]


class _SelectIndicator(SDKPart, Part):
    """The check of the chosen option."""

    library = _LIBRARY

    tag = "SelectItemIndicator"

    _named_as: ClassVar[str | None] = "select.item"


class SelectItem(SDKPart):
    """The component that contains the select items."""

    library = _LIBRARY

    tag = "SelectItem"

    styles: ClassVar[ComponentStyles] = SELECT_ITEM

    value: Var[str] = field(
        doc=(
            "The value associated with this option. Required. When this item is "
            "selected, the select's `on_change` handler receives this value. "
            "The display label is set via the item's children. Separating value "
            "from label is the main reason to use the low-level Select API "
            "instead of the high-level `rx.select`."
        )
    )

    disabled: Var[bool] = field(
        doc=(
            "When `True`, this specific item cannot be selected. It appears "
            "muted and clicking does nothing. Defaults to `False`. Useful for "
            "showing options that exist conceptually but aren't currently "
            "available (e.g., out-of-stock products, locked features behind a "
            "paywall, or options requiring elevated permissions)."
        )
    )

    _valid_parents: ClassVar[list[str]] = ["SelectGroup", "SelectContent"]

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create a SelectItem.

        Args:
            *children: What the option shows.
            **props: The properties of the component.

        Returns:
            The SelectItem component: the check of the chosen option, and
            what the option shows.
        """
        return super().create(
            _SelectIndicator.create(
                _icon("check", _CHECK, fillRule="evenodd", clipRule="evenodd"),
                part="indicator",
            ),
            elements.span(*children),
            **props,
        )


class SelectLabel(SDKPart):
    """Used to render the label of a group, it isn't focusable using arrow keys."""

    library = _LIBRARY

    tag = "SelectGroupLabel"

    styles: ClassVar[ComponentStyles] = SELECT_LABEL

    _valid_parents: ClassVar[list[str]] = ["SelectGroup"]


class SelectSeparator(SDKPart):
    """Used to visually separate items in the Select."""

    library = _LIBRARY

    tag = "SelectSeparator"

    styles: ClassVar[ComponentStyles] = SELECT_SEPARATOR


# What the root of a select keeps: what it is given as the root of UI SDK,
# and what Reflex reads from any component.
_ROOT_PROPS = frozenset({
    *(SelectRoot.get_fields().keys() - SDKPart.get_fields().keys()),
    "key",
    "on_mount",
    "on_unmount",
})


class HighLevelSelect(SelectRoot):
    """High level wrapper for the Select component."""

    items: Var[Sequence[str]] = field(doc="The items of the select.")

    placeholder: Var[str] = field(
        doc=(
            "The text shown in the trigger button when no option has been "
            "selected. Defaults to an empty string. The placeholder is "
            "automatically hidden once `value` or `default_value` is set, so it "
            "only appears in the initial empty state. Use placeholders to guide "
            'the user toward the right choice (e.g., "Choose a country…" or '
            '"Pick a category").'
        )
    )

    label: Var[str] = field(doc="The label of the select.")

    color_scheme: Var[LiteralAccentColor] = field(
        doc=(
            "Overrides the theme's accent color for this specific select. "
            'Accepts any Reflex color token (`"blue"`, `"green"`, `"red"`, '
            '`"purple"`, `"crimson"`, `"orange"`, etc.). Useful for '
            "status-specific dropdowns. For example, a destructive action "
            'select in `"red"`, or a success-state filter in `"green"`. Affects '
            "the focus ring, active item highlight, and the dropdown arrow icon."
        )
    )

    high_contrast: Var[bool] = field(
        doc=(
            "When `True`, increases the contrast between the select's text and "
            "background for better readability. Defaults to `False`. Useful for "
            "accessibility compliance (WCAG AA/AAA) or for selects placed on "
            "busy or colored backgrounds where the default contrast may be "
            "insufficient."
        )
    )

    variant: Var[Literal["classic", "surface", "soft", "ghost"]] = field(
        doc=(
            'The visual style of the trigger button. Defaults to `"surface"`. '
            'Options: `"classic"` for a bordered button with a subtle '
            'background, `"surface"` for a filled background with a thin '
            'border, `"soft"` for a tinted background with no border, `"ghost"` '
            "for minimal chrome that only appears on hover. Match the variant "
            "to the visual weight you want the select to have in the "
            "surrounding UI."
        )
    )

    radius: Var[Literal["none", "small", "medium", "large", "full"]] = field(
        doc=(
            "The border radius of the trigger button. Inherits from the theme "
            'by default. Use `"none"` for sharp corners, `"full"` for a '
            "pill-shaped trigger, or pick a specific value to match your app's "
            "design system. Doesn't affect the dropdown menu radius, only the "
            "trigger button."
        )
    )

    width: Var[str] = field(doc="The width of the select.")

    position: Var[Literal["item-aligned", "popper"]] = field(
        doc=(
            "Controls how the dropdown menu positions itself relative to the "
            'trigger. Defaults to `"item-aligned"`, which aligns the currently '
            'selected option with the trigger button. Use `"popper"` when '
            "placing the select inside a [Drawer](/docs/library/overlay/drawer), "
            "[Dialog](/docs/library/overlay/dialog), "
            "[Popover](/docs/library/overlay/popover), or any portal-based "
            "container. This prevents the menu from being clipped or misaligned "
            "by the overlay."
        )
    )

    @classmethod
    def create(cls, items: list[str] | Var[list[str]], **props) -> Component:
        """Create a select component.

        Args:
            items: The items of the select.
            **props: Additional properties to apply to the select component.

        Returns:
            The select component.
        """
        content_props = {
            prop: props.pop(prop)
            for prop in ["high_contrast", "position"]
            if prop in props
        }
        color_scheme = props.pop("color_scheme", None)
        label = props.pop("label", None)
        # UI SDK's root renders no element: what reaches the page goes on the
        # trigger, the button that stands for the select.
        trigger_props = {
            prop: props.pop(prop) for prop in list(props) if prop not in _ROOT_PROPS
        }

        if color_scheme is not None:
            content_props["color_scheme"] = color_scheme
            trigger_props["color_scheme"] = color_scheme

        if isinstance(items, Var):
            child = [foreach(items, lambda item: SelectItem.create(item, value=item))]
        else:
            child = [SelectItem.create(item, value=item) for item in items]

        return SelectRoot.create(
            SelectTrigger.create(
                **trigger_props,
            ),
            SelectContent.create(
                SelectGroup.create(
                    *([] if label is None else [SelectLabel.create(label)]),
                    *child,
                ),
                **content_props,
            ),
            **props,
        )


class Select(ComponentNamespace):
    """Select components namespace."""

    # The CSS variables UI SDK sets on the parts, as values of a style.
    vars = SelectVars

    root = staticmethod(SelectRoot.create)
    trigger = staticmethod(SelectTrigger.create)
    content = staticmethod(SelectContent.create)
    group = staticmethod(SelectGroup.create)
    item = staticmethod(SelectItem.create)
    separator = staticmethod(SelectSeparator.create)
    label = staticmethod(SelectLabel.create)
    __call__ = staticmethod(HighLevelSelect.create)


select = Select()
