"""What the collections of UI SDK share: a root that hands its look to its parts, parts rendered from their state, and the parts themselves.

A combobox, an autocomplete, a command list, a listbox and a tree are each a
root over parts. The root says the size, the variant and the color of the
whole, and each part takes what it draws of them where it is not given its
own. A part that UI SDK renders from its state, such as the status of a list
or the chips of a selection, takes a function of that state as its child.

The parts that look the same in several of them, such as an item or the
input of a field, are classes here that each component names after its own
export of UI SDK.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import Any, ClassVar, Literal, TypeVar, get_args, get_origin

from reflex_base.components.component import BaseComponent, Component, field
from reflex_base.components.tags import CommonTag
from reflex_base.plugins import get_plugin
from reflex_base.utils import format
from reflex_base.vars.base import Var, VarData
from reflex_base.vars.function import ArgsFunctionOperation
from reflex_base.vars.number import ternary_operation
from reflex_base.vars.object import ObjectVar
from reflex_base.vars.sequence import map_array_operation
from reflex_components_core.base.fragment import Fragment
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.core.foreach import foreach
from reflex_components_core.el import elements

from reflex_components_ui.base import _NO_ELEMENT, Part, UIComponent
from reflex_components_ui.components._group import descendants
from reflex_components_ui.components._sdk import PlacedContent, SDKPart, element
from reflex_components_ui.components._template import argument, hook_reading
from reflex_components_ui.components.async_options import AsyncOptions
from reflex_components_ui.event import with_details
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import ComponentStyles, StyleError
from reflex_components_ui.styles.collection import (
    ARROW,
    FIELD,
    FIELD_BUTTON,
    FIELD_INPUT,
    GROUP,
    GROUP_LABEL,
    INDICATOR,
    ITEM,
    ITEM_ICON,
    ITEM_TEXT,
    LABEL,
    LIST,
    LIST_CONTENT,
    MARK,
    MESSAGE,
    SEPARATOR,
)
from reflex_components_ui.themes import LiteralAccentColor, LiteralRadius

LiteralSize = Literal["1", "2", "3"]
LiteralFieldVariant = Literal["classic", "surface", "soft"]
LiteralListVariant = Literal["solid", "soft"]
LiteralStatus = Literal["idle", "loading", "error"]
LiteralPresentation = Literal["popover", "sheet", "auto"]
LiteralSide = Literal["top", "right", "bottom", "left"]
LiteralAlign = Literal["start", "center", "end"]

# The outlines of the icons, from Radix Icons: on a grid of 15, or of 9 for
# the check and the dash of a list, as Radix Themes draws them.
CHEVRON_DOWN = (
    "M3.13523 6.15803C3.3241 5.95657 3.64052 5.94637 3.84197 6.13523L7.5 9.56464"
    "L11.158 6.13523C11.3595 5.94637 11.6759 5.95657 11.8648 6.15803"
    "C12.0536 6.35949 12.0434 6.67591 11.842 6.86477L7.84197 10.6148"
    "C7.64964 10.7951 7.35036 10.7951 7.15803 10.6148L3.15803 6.86477"
    "C2.95657 6.67591 2.94637 6.35949 3.13523 6.15803Z"
)
CHEVRON_RIGHT = (
    "M6.1584 3.13508C6.35985 2.94621 6.67627 2.95642 6.86514 3.15788L10.6151 7.15788"
    "C10.7954 7.3502 10.7954 7.64949 10.6151 7.84182L6.86514 11.8418"
    "C6.67627 12.0433 6.35985 12.0535 6.1584 11.8646C5.95694 11.6757 5.94673 11.3593"
    " 6.1356 11.1579L9.565 7.49985L6.1356 3.84182C5.94673 3.64036 5.95694 3.32394"
    " 6.1584 3.13508Z"
)
CROSS = (
    "M11.7816 4.03157C12.0062 3.80702 12.0062 3.44295 11.7816 3.2184"
    "C11.5571 2.99385 11.193 2.99385 10.9685 3.2184L7.50005 6.68682L4.03164 3.2184"
    "C3.80708 2.99385 3.44301 2.99385 3.21846 3.2184C2.99391 3.44295 2.99391 3.80702"
    " 3.21846 4.03157L6.68688 7.49999L3.21846 10.9684C2.99391 11.193 2.99391 11.557"
    " 3.21846 11.7816C3.44301 12.0061 3.80708 12.0061 4.03164 11.7816L7.50005 8.31316"
    "L10.9685 11.7816C11.193 12.0061 11.5571 12.0061 11.7816 11.7816"
    "C12.0062 11.557 12.0062 11.193 11.7816 10.9684L8.31322 7.49999L11.7816 4.03157Z"
)
CHECK = (
    "M8.53547 0.62293C8.88226 0.849446 8.97976 1.3142 8.75325 1.66099"
    "L4.5083 8.1599C4.38833 8.34356 4.19397 8.4655 3.9764 8.49358"
    "C3.75883 8.52167 3.53987 8.45309 3.3772 8.30591L0.616113 5.80777"
    "C0.308959 5.52987 0.285246 5.05559 0.563148 4.74844"
    "C0.84105 4.44128 1.31533 4.41757 1.62249 4.69547L3.73256 6.60459"
    "L7.49741 0.840706C7.72393 0.493916 8.18868 0.396414 8.53547 0.62293Z"
)
DASH = "M0.75 4.5C0.75 4.08579 1.08579 3.75 1.5 3.75H7.5C7.91421 3.75 8.25 4.08579 8.25 4.5C8.25 4.91421 7.91421 5.25 7.5 5.25H1.5C1.08579 5.25 0.75 4.91421 0.75 4.5Z"


def icon(part: str, path: str, grid: int = 15) -> Component:
    """Create an icon of Radix Icons as a part of the component it is in.

    Args:
        part: The part of the style table that sizes it.
        path: The outline of the icon.
        grid: The side of the grid it is drawn on.

    Returns:
        The icon, which is nothing to assistive technology.
    """
    return Part.create(
        elements.svg.path(
            d=path, custom_attrs={"fillRule": "evenodd", "clipRule": "evenodd"}
        ),
        part=part,
        tag="svg",
        custom_attrs={
            "viewBox": f"0 0 {grid} {grid}",
            "fill": "currentcolor",
            "xmlns": "http://www.w3.org/2000/svg",
            "aria-hidden": True,
        },
    )


# The value of a collection: one, a list of several, or None.
Selection = TypeVar("Selection", bound=str | Sequence[str] | None)

# The value of the highlighted item: one, or None while none is.
Highlighted = TypeVar("Highlighted", bound=str | None)


def change_events(value_type: Any) -> Callable[..., Any]:
    """Make the event of a change: the value, then the details UI SDK gives.

    A handler takes the value alone, or the details too, a
    ``ChangeDetails`` of the ``reason`` (such as ``"item-press"``) and the
    ``source`` (such as ``"keyboard"``, or ``"agent"`` for a step of the
    agent bridge).

    Args:
        value_type: The type of the value UI SDK calls back with first.

    Returns:
        The spec.
    """

    def value_only(value: Var) -> tuple[Var]:
        """Pass on the value alone.

        Args:
            value: The value.

        Returns:
            The value.
        """
        return (value,)

    value_only.__annotations__ = {
        "value": Var[value_type],
        "return": tuple[Var[value_type]],
    }
    return with_details(value_only)


def highlight_events() -> tuple[Callable[..., Any], Callable[..., Any]]:
    """Make the events of a moved highlight: the value, then the row.

    Returns:
        The spec that passes the value of the highlighted item, or None, and
        its row among the items that show, and the one that passes the value
        alone.
    """

    def value_only(value: Var[Highlighted]) -> tuple[Var[Highlighted]]:
        """Pass on the highlighted value alone.

        Args:
            value: The value of the highlighted item, or None.

        Returns:
            The value.
        """
        return (value,)

    def with_index(
        value: Var[Highlighted], details: ObjectVar
    ) -> tuple[Var[Highlighted], Var[int]]:
        """Pass on the highlighted value, then its row.

        Args:
            value: The value of the highlighted item, or None.
            details: The details UI SDK calls back with.

        Returns:
            The value and its row among the items that show.
        """
        return (value, details.index.to(int))

    return with_index, value_only


def dismiss_event(details: ObjectVar) -> tuple[Var[str]]:
    """Pass why a dismissal was refused.

    Args:
        details: UI SDK's details, whose ``reason`` is the dismissal refused,
            such as ``"escape-key"``.

    Returns:
        The reason.
    """
    return (details.reason.to(str),)


SELECTION_CHANGE = change_events(Selection)

TEXT_CHANGE = change_events(str)
HIGHLIGHT_CHANGE = change_events(Highlighted)
OPEN_CHANGE = change_events(bool)
HIGHLIGHT = highlight_events()

# What the stub of a module with a root imports: the types its events are
# generic in. The other classes of the module add what every stub imports.
STUB_IMPORTS: dict[str, list[str]] = {
    "reflex_components_ui.components._collection": ["Highlighted", "Selection"],
}


def _own_parts(component: BaseComponent) -> Iterator[Part]:
    """Find the parts a component styles from its own table.

    Args:
        component: The component.

    Yields:
        Each part among its children, and the parts of those parts: what
        the component binds to its table, and nothing of another component.
    """
    for child in component.children:
        if isinstance(child, Part):
            yield child
            yield from _own_parts(child)
        elif type(child) in _NO_ELEMENT:
            yield from _own_parts(child)


class Joins(UIComponent):
    """An element of a collection, which takes the look the root gives the whole."""

    # Each prop of the element the root hands it where it is not given one,
    # by the prop of the root it takes.
    _inherits: ClassVar[dict[str, str]] = {}

    def _join(self, root: Component) -> None:
        """Take the look of the root the element is in, where it has none of its own.

        Args:
            root: The root of the collection.
        """
        taken: dict[str, Any] = {}
        for prop, source in self._inherits.items():
            value = getattr(root, source, None)
            if value is None or getattr(self, prop, None) is not None:
                continue
            setattr(self, prop, value)
            taken[prop] = value
        if taken:
            self._take_look(taken.get("color_scheme"), taken.get("radius"))  # pyright: ignore[reportAttributeAccessIssue]
            # The parts take their styles again: the look is one of theirs.
            for part in _own_parts(self):
                part._merged = None  # pyright: ignore[reportAttributeAccessIssue]
            self._merge_styles()  # pyright: ignore[reportAttributeAccessIssue]


class CollectionPart(Joins, SDKPart):
    """A part of a collection of UI SDK."""


class CollectionRoot(SDKPart):
    """The root of a collection, which hands its look to its parts."""

    # The props of the root that are its look, which its parts take: no
    # attribute of the element, or nothing UI SDK is given.
    _look: ClassVar[tuple[str, ...]] = ()

    def _post_init(self, *args, **kwargs):
        """Initialize the root, and give its parts its look.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        super()._post_init(*args, **kwargs)
        for part in descendants(self, Joins, CollectionRoot):
            part._join(self)

    def _exclude_props(self) -> list[str]:
        """Keep the look off the root: its parts take it.

        Returns:
            The props read as styles, and the look.
        """
        return [*super()._exclude_props(), *self._look]


class SearchRoot(CollectionRoot):
    """The root of a list a search filters, which can load its options as the user types.

    ``options=rx.ui.async_options(...)`` gives it its items, its status, no
    filtering of its own and the events that load the options.
    """

    # The event that fires as the text changes, which loads the options.
    _query_trigger: ClassVar[str] = "on_query_change"

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the root, with the props of the options it loads.

        Args:
            *children: The parts of the list.
            **props: The properties of the root, and ``options``, what
                ``rx.ui.async_options`` returns. A prop the root is given wins
                over the one of the options, but a handler of an event the
                options load on runs after their loader.

        Returns:
            The root.
        """
        options = props.pop("options", None)
        if options is not None:
            for prop, value in options.props(cls._query_trigger).items():
                given = props.get(prop)
                if given is None:
                    props[prop] = value
                elif prop.startswith("on_"):
                    # The loader runs, then the app's own handlers.
                    props[prop] = [
                        value,
                        *(given if isinstance(given, (list, tuple)) else (given,)),
                    ]
        return super().create(*children, **props)


class TypedRoot(SearchRoot):
    """A root controlled by its text and its value where state binds them.

    Each bound to state shows what the element last reported until state
    sends it back, on its own, so a fast change of either is not lost: the
    text changes at each key.
    """

    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = (
        (
            "query",
            "query",
            "onQueryChange",
            "on_query_change",
        ),
        (
            "value",
            "value",
            "onValueChange",
            "on_value_change",
        ),
    )


class ElementlessRoot(TypedRoot):
    """The root of a collection that renders no element of its own."""

    # Its parts render its radius and its accent.
    _own_radius: ClassVar[bool] = False

    def _post_init(self, *args, **kwargs):
        """Initialize the root, whose accent its parts carry.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        super()._post_init(*args, **kwargs)
        self._accent = None


def is_render_function(children: Sequence[Any]) -> bool:
    """Say whether a part is given a function of its state as its only child.

    Args:
        children: The children the part is created with.

    Returns:
        Whether the only child is a function, rather than an element, a Var
        or text.
    """
    return (
        len(children) == 1
        and callable(children[0])
        and not isinstance(children[0], (BaseComponent, Var, type))
    )


def render_state(
    function: Callable[..., Any], name: str, display: str
) -> tuple[Component, str]:
    """Call a function of a part's state with a Var that stands for it in the browser.

    Args:
        function: The function, which takes the state, or nothing.
        name: The name of the argument of the function the browser runs:
            one for each part, so that a function inside another reads the
            state of either.
        display: How the part is named in an error, such as
            ``rx.ui.combobox.status``.

    Returns:
        What the function renders, as one component, and the name.

    Raises:
        StyleError: If a hook of what it renders reads the state: the hook
            runs in the component, where the state is not.
    """
    takes = len(inspect.signature(function).parameters)
    rendered = function(Var(name).to(ObjectVar)) if takes else function()
    if not isinstance(rendered, Component):
        rendered = Fragment.create(
            *(rendered if isinstance(rendered, (list, tuple)) else (rendered,))
        )
    if takes and hook_reading(rendered, (name,)) is not None:
        msg = (
            f"{display}: what it renders from its state runs a hook that reads "
            "the state, such as an on_mount handler given it. UI SDK renders it "
            "inside a function, where a hook cannot run: handle an event of the "
            "component instead."
        )
        raise StyleError(msg)
    return rendered, name


# What each kind of part renders from its state by default, rendered once for
# the plugin that compiles it.
_DEFAULT_RENDERS: dict[tuple[type, int], tuple[Component, str]] = {}


class StatePart(CollectionPart):
    """A part that UI SDK renders from its state when its child is a function.

    ``rx.ui.combobox.status(lambda state: rx.cond(state.loading, "Loading", ""))``
    renders the function in the browser each time the state changes. The
    state is an object Var: ``state.count``, ``state.loading`` and the rest
    of what UI SDK documents for the part. The function is called when the
    page renders, once the app is configured, not when the part is created.
    """

    @classmethod
    def _default_render(cls) -> Callable[[ObjectVar], Any] | None:
        """Get what the part renders from its state when it is given no children.

        Returns:
            The function, or None to leave the part to UI SDK.
        """
        return None

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the part, from its children or from a function of its state.

        Args:
            *children: Its children, or one function of its state.
            **props: The properties of the part.

        Returns:
            The part.
        """
        if is_render_function(children):
            function, default = children[0], False
        elif children:
            return super().create(*children, **props)
        else:
            function, default = cls._default_render(), True
            if function is None:
                return super().create(**props)
        part = super().create(**props)
        part._function = function  # pyright: ignore[reportAttributeAccessIssue]
        part._by_default = default  # pyright: ignore[reportAttributeAccessIssue]
        return part

    def _post_init(self, *args, **kwargs):
        """Initialize the part, which renders its children as given.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        # The function of the state the part renders, whether it is the one
        # of its kind of part, and what it renders once it has rendered.
        self._function: Callable[..., Any] | None = None
        self._by_default = False
        self._rendering: tuple[Component, str] | None = None
        super()._post_init(*args, **kwargs)

    @property
    def _rendered(self) -> tuple[Component, str] | None:
        """Render the function of the state, the first time it is asked for.

        Returns:
            What the function renders, and the name of its argument, or None
            for a part given its children.
        """
        if self._rendering is not None or self._function is None:
            return self._rendering
        cls = type(self)
        name = argument(f"{format.to_snake_case(cls.tag or 'part')}_state")
        display = cls._display_name()  # pyright: ignore[reportAttributeAccessIssue]
        if not self._by_default:
            self._rendering = render_state(self._function, name, display)
            return self._rendering
        # What a part renders by default is the same for each of them.
        key = (cls, id(get_plugin(UIPlugin)))
        rendered = _DEFAULT_RENDERS.get(key)
        if rendered is None:
            rendered = _DEFAULT_RENDERS[key] = render_state(
                self._function, name, display
            )
        self._rendering = rendered
        return rendered

    def _get_components_in_props(self) -> Sequence[BaseComponent]:
        """Get the components in the props, what the function renders included.

        Returns:
            The components.
        """
        own = super()._get_components_in_props()
        rendered = self._rendered
        return own if rendered is None else [*own, rendered[0]]

    def _add_style_recursive(self, style: Any, theme: Component | None = None):
        """Add the styles of the app to the part, what the function renders included.

        Args:
            style: A dict from component to styling.
            theme: The theme to apply.

        Returns:
            The part with the additional style.
        """
        result = super()._add_style_recursive(style, theme)
        rendered = self._rendered
        if rendered is not None:
            self._rendering = (
                rendered[0]._add_style_recursive(style, theme),
                rendered[1],
            )
        return result

    def _get_vars(
        self, include_children: bool = False, ignore_ids: set[int] | None = None
    ) -> Iterator[Var]:
        """Walk all Vars used in the part, the function of its state included.

        Args:
            include_children: Whether to include Vars from children.
            ignore_ids: The ids to ignore.

        Yields:
            Each var referenced by the component.
        """
        yield from super()._get_vars(include_children, ignore_ids)
        if self._function is not None and self._rendered is not None:
            rendered = self._rendered[0]
            yield from rendered._get_vars(include_children=True)
            yield Var("", _var_data=VarData(components=(rendered,)))

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the part, with the function of its state as its children.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag.
        """
        tag = super()._render(props)
        if self._rendered is None:
            return tag
        rendered, name = self._rendered
        return tag.add_props(
            children=ArgsFunctionOperation.create((name,), element(rendered))
        )


# What a field takes of its root: its whole look.
FIELD_LOOK: dict[str, str] = {
    "size": "size",
    "variant": "variant",
    "color_scheme": "color_scheme",
    "radius": "radius",
}


class FieldControl(Joins):
    """The box of a field, around its input and its buttons.

    It is no part of UI SDK, which leaves the layout to the page: it draws
    the field of Radix Themes, a text field's, around what it holds.
    """

    tag = "div"

    styles: ClassVar[ComponentStyles] = FIELD

    _inherits: ClassVar[dict[str, str]] = FIELD_LOOK

    # What the box says it is, as UI SDK says of its parts.
    _data_slot: ClassVar[str] = ""

    size: Var[Responsive[LiteralSize]] = field(
        doc='The size of the field: `"1"`, `"2"` (the default) or `"3"`. The root gives it its own.'
    )

    variant: Var[LiteralFieldVariant] = field(
        doc='The look of the field: `"surface"` (the default), `"classic"` or `"soft"`. The root gives it its own.'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the field: its focus ring and, soft, its fill."
    )

    radius: Var[LiteralRadius] = field(doc="The radius of the corners of the field.")

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the box of a field.

        Args:
            *children: The input and the buttons of the field.
            **props: The properties of the box.

        Returns:
            The box, which says its slot as the parts of UI SDK do.
        """
        props.setdefault("custom_attrs", {}).setdefault("data-slot", cls._data_slot)
        return super().create(*children, **props)


class FieldLabel(CollectionPart):
    """The visible label of a field, which names its input."""

    styles: ClassVar[ComponentStyles] = LABEL

    _inherits: ClassVar[dict[str, str]] = {"size": "size"}

    size: Var[Responsive[LiteralSize]] = field(
        doc="The size of the label's text. The root gives it its own."
    )


class FieldInput(CollectionPart):
    """The text field that filters the list."""

    styles: ClassVar[ComponentStyles] = FIELD_INPUT

    placeholder: Var[str] = field(doc="What the input shows while it is empty.")

    auto_focus: Var[bool] = field(doc="Whether the input takes the focus on load.")


class FieldButton(CollectionPart):
    """A button inside a field, which shows an icon when it is given no children."""

    styles: ClassVar[ComponentStyles] = FIELD_BUTTON

    # The icon it shows, and the name it has, when it is given no children.
    _icon_path: ClassVar[str] = CHEVRON_DOWN
    _default_name: ClassVar[str] = ""

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the button.

        Args:
            *children: What it shows, or nothing for its icon.
            **props: The properties of the button.

        Returns:
            The button, named for assistive technology when it shows only
            its icon.
        """
        if not children:
            children = (icon("icon", cls._icon_path),)
            attrs = props.setdefault("custom_attrs", {})
            if not any(key in props for key in ("aria_label", "aria-label")):
                attrs.setdefault("aria-label", cls._default_name)
        return super().create(*children, **props)


class FieldTrigger(FieldButton):
    """The button that opens and closes the list, out of the tab order."""

    _default_name: ClassVar[str] = "Show options"


class FieldClear(FieldButton):
    """The button that empties the field, shown while there is something to clear."""

    _icon_path: ClassVar[str] = CROSS
    _default_name: ClassVar[str] = "Clear"

    keep_mounted: Var[bool] = field(
        doc="Whether the button stays in the page while there is nothing to clear."
    )


class PopupList(Joins, PlacedContent):
    """The popup that holds the list, placed against the field."""

    styles: ClassVar[ComponentStyles] = LIST_CONTENT

    _inherits: ClassVar[dict[str, str]] = {
        "size": "size",
        "color_scheme": "color_scheme",
        "high_contrast": "high_contrast",
    }

    # Where Radix Themes places the list of a select.
    _placement: ClassVar[dict[str, Any]] = {
        "side": "bottom",
        "align": "start",
        "sideOffset": 4,
        "collisionPadding": 10,
    }

    size: Var[Responsive[LiteralSize]] = field(
        doc="The size of the list and its items. The root gives it its own."
    )

    variant: Var[LiteralListVariant] = field(
        doc='How the highlighted item is marked: `"solid"` (the default) in the accent color, or `"soft"`.'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the highlighted item."
    )

    high_contrast: Var[bool] = field(
        doc="Whether the highlighted item is marked in the highest contrast."
    )

    side: Var[LiteralSide] = field(
        doc='Which side of the field the list opens on, flipped where there is no room. Defaults to `"bottom"`.'
    )

    align: Var[LiteralAlign] = field(
        doc='How the list lines up with the field along that side. Defaults to `"start"`.'
    )

    side_offset: Var[int] = field(
        doc="The gap between the field and the list, in pixels. Defaults to 4."
    )

    align_offset: Var[int] = field(doc="The shift along the field, in pixels.")

    collision_padding: Var[int] = field(
        doc="The room kept from the edges of the viewport, in pixels. Defaults to 10."
    )

    arrow_padding: Var[int] = field(
        doc="The room kept between the arrow and the corners of the list, in pixels."
    )

    anchor: Var[str] = field(
        doc="A CSS selector of the element the list is placed against instead of the field."
    )

    keep_mounted: Var[bool] = field(
        doc="Whether the list stays in the page, hidden, while it is closed."
    )


class ListArrow(CollectionPart):
    """An arrow on the edge of the popup that points at the field."""

    styles: ClassVar[ComponentStyles] = ARROW


class ListMessage(StatePart):
    """A message of the list: nothing matches, or how many items do.

    Its child can be a function of its state: ``loading``, ``empty``,
    ``query``, ``count`` and ``status``, as UI SDK gives them.
    """

    styles: ClassVar[ComponentStyles] = MESSAGE


class ListItems(StatePart):
    """The listbox that holds the items.

    Its child can be a function of its state, whose ``items`` are the ones
    that show, for a list given its items as data.
    """

    styles: ClassVar[ComponentStyles] = LIST


class ListGroup(CollectionPart):
    """A group of items, named by its label and hidden while none of them shows."""

    styles: ClassVar[ComponentStyles] = GROUP


class ListGroupLabel(CollectionPart):
    """The heading of a group, which names it."""

    styles: ClassVar[ComponentStyles] = GROUP_LABEL


class ListItemIndicator(CollectionPart):
    """The check of a selected item, in the room before its text.

    Without children it shows the check of Radix Themes.
    """

    styles: ClassVar[ComponentStyles] = INDICATOR

    keep_mounted: Var[bool] = field(
        doc="Whether the check stays in the page while its item is not selected."
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the check.

        Args:
            *children: What it shows, or nothing for the check.
            **props: The properties of the check.

        Returns:
            The check.
        """
        return super().create(*(children or (icon("check", CHECK, 9),)), **props)


class ListItemIcon(CollectionPart):
    """An icon at the start of an item, which screen readers and filtering skip."""

    styles: ClassVar[ComponentStyles] = ITEM_ICON

    mirror: Var[bool] = field(
        doc="Whether the icon flips in right-to-left text, for an icon that points a way."
    )


class _Mark(UIComponent):
    """What the search matched in the text of an item."""

    tag = "mark"

    styles: ClassVar[ComponentStyles] = MARK

    _named_as: ClassVar[str | None] = "item_text"


def _marked(state: ObjectVar) -> Var:
    """Render the text of an item, with what the search matched marked.

    Args:
        state: The state of the text: its ``segments``, each a ``text`` and
            whether it ``match``-ed.

    Returns:
        The pieces of the text, each matched one in a mark keyed by its place.
    """
    segment, index = "segment", "segment_index"
    piece = Var(segment).to(ObjectVar)
    text = piece["text"].to(str)
    return map_array_operation(
        state["segments"].to(list[dict[str, Any]])._or_empty(),
        ArgsFunctionOperation.create(
            (segment, index),
            ternary_operation(
                piece["match"].to(bool),
                element(_Mark.create(text, key=Var(index))),
                text,
            ),
        ),
    )


class ListItemText(StatePart):
    """The text of an item, with what the search matched marked.

    Without children it shows the label of its item, marked in the look of
    Radix Themes. Its child can be a function of its state, whose
    ``segments`` are the pieces of the text, each a ``text`` and whether it
    matched (``match``).
    """

    styles: ClassVar[ComponentStyles] = ITEM_TEXT

    @classmethod
    def _default_render(cls) -> Callable[[ObjectVar], Any] | None:
        """Mark what matched in the look of Radix Themes.

        Returns:
            The function that renders the pieces of the text.
        """
        return _marked


class ListSeparator(CollectionPart):
    """A line between items or groups, hidden from screen readers."""

    styles: ClassVar[ComponentStyles] = SEPARATOR


class ListItem(CollectionPart):
    """An item of a list."""

    styles: ClassVar[ComponentStyles] = ITEM

    # The check it holds when it is given none, in the room before its text.
    _indicator: ClassVar[type[ListItemIndicator] | None] = None

    value: Var[str] = field(doc="The value of the item, unique in the list.")

    label: Var[str] = field(
        doc="The text of the item when its content is not plain text: what typing and the search match, and what a field shows once the item is chosen."
    )

    disabled: Var[bool] = field(
        doc="Whether the item cannot be chosen: the keys and the pointer pass over it."
    )

    index: Var[int] = field(
        doc="The place of the item among all those that show, for a long list that renders only some."
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the item, with the check of a selected one.

        Args:
            *children: What the item shows.
            **props: The properties of the item.

        Returns:
            The item, with its check first unless it is given one.
        """
        indicator = cls._indicator
        if indicator is not None and not any(
            isinstance(child, ListItemIndicator) for child in children
        ):
            children = (indicator.create(), *children)
        return super().create(*children, **props)


class SearchItem(ListItem):
    """An item of a list a search filters."""

    keywords: Var[Sequence[str]] = field(doc="More words the search matches.")


# The props of an item given as data, beside its value and its label, as a
# list a search filters takes them.
SEARCH_FIELDS: dict[str, Any] = {"keywords": list[str], "disabled": bool}


def item_props(item: Any, fields: Mapping[str, Any] = SEARCH_FIELDS) -> dict[str, Any]:
    """Read an item given as data: a value, or a dict of its props.

    Args:
        item: A string, or a dict with a ``value``, and maybe a ``label`` and
            the other fields.
        fields: The other props an item takes, by their type.

    Returns:
        Its props, a ``label`` always: the value where it has none.
    """
    if not isinstance(item, Mapping):
        return {"value": item, "label": item}
    props = {key: item[key] for key in fields if key in item}
    return {"value": item["value"], "label": item.get("label", item["value"]), **props}


def _var_props(item: Var, fields: Mapping[str, Any]) -> dict[str, Any]:
    """Read the props of an item of a Var of dicts, in the browser.

    Args:
        item: The Var of the item.
        fields: The other props an item takes, by their type.

    Returns:
        Its value, its label (its value where it has none) and the other
        props, which are undefined where it has none.
    """
    item = item.to(ObjectVar)
    value = item["value"].to(str)
    label = Var(
        f"({item['label']!s} ?? {value!s})",
        _var_type=str,
        _var_data=item._get_all_var_data(),
    )
    return {
        "value": value,
        "label": label,
        **{key: item[key].to(kind) for key, kind in fields.items()},
    }


def _item_value(item: Var) -> Var:
    """Read the value of an option a loader gave: a string, or a dict of a ``value``.

    Args:
        item: The option.

    Returns:
        Its value.
    """
    return Var(
        f'(typeof {item!s} === "string" ? {item!s} : {item!s}?.value)', _var_type=str
    )


def _item_label(item: Var) -> Var:
    """Read the label of an option a loader gave: a string, or a dict of a ``label``.

    Args:
        item: The option.

    Returns:
        Its label, or its value where it has none.
    """
    return Var(
        f'(typeof {item!s} === "string" ? {item!s} : ({item!s}?.label ?? {item!s}?.value))',
        _var_type=str,
    )


def render_loaded(
    create: Callable[..., Component], fields: Mapping[str, Any] = SEARCH_FIELDS
) -> Callable[[ObjectVar], Var]:
    """Render the options a list holds in its state, as a loader gave them.

    Args:
        create: What creates an item from its props: a ``value``, a
            ``label`` and the other fields.
        fields: The other props an item takes, by their type.

    Returns:
        The function of the list's state that renders its ``items``, each
        keyed by its value.
    """

    def render(state: ObjectVar) -> Var:
        """Render the items of the list's state.

        Args:
            state: The state of the list.

        Returns:
            The rendered items, each keyed by its value.
        """
        item = Var("item").to(ObjectVar)
        value = _item_value(item)
        return map_array_operation(
            state["items"].to(list[Any])._or_empty(),
            ArgsFunctionOperation.create(
                ("item",),
                element(
                    create(
                        value=value,
                        label=_item_label(item),
                        key=value,
                        **{key: item[key].to(kind) for key, kind in fields.items()},
                    )
                ),
            ),
        )

    return render


def render_items(
    items: Sequence[Any] | Var,
    create: Callable[..., Component],
    fields: Mapping[str, Any] = SEARCH_FIELDS,
) -> list[Component]:
    """Render the items of a list given as data.

    Args:
        items: Strings, dicts of the props of each item, or a Var of either.
        create: What creates an item from its props: a ``value``, a
            ``label`` and the other fields.
        fields: The other props an item takes, by their type.

    Returns:
        The items, or a ``foreach`` over a Var.
    """
    if not isinstance(items, Var):
        return [create(**item_props(item, fields)) for item in items]
    args = get_args(items._var_type)
    inner = (get_origin(args[0]) or args[0]) if args else None
    # The index is named, so its key does not hash the bytecode of the lambda,
    # which changes from one Python to the next.
    if isinstance(inner, type) and issubclass(inner, Mapping):
        return [foreach(items, lambda item, index: create(**_var_props(item, fields)))]
    return [foreach(items, lambda item, index: create(value=item, label=item))]


def list_contents(
    items: Any,
    create: Callable[..., Component],
    fields: Mapping[str, Any] = SEARCH_FIELDS,
) -> tuple[tuple[Any, ...], dict[str, Any]]:
    """Read the items of the one-call form of a list: data, a Var, or options it loads.

    Args:
        items: Strings or dicts of the props of each item, a Var of either,
            or what ``rx.ui.async_options`` returns.
        create: What creates an item from its props.
        fields: The other props an item takes, by their type.

    Returns:
        The children of the list, and the props the root takes from options
        it loads: the options of a hook live in the list's own state, which
        renders them.
    """
    if not isinstance(items, AsyncOptions):
        return tuple(render_items(items, create, fields)), {}
    props = {"options": items}
    if items.in_browser:
        return (render_loaded(create, fields),), props
    return tuple(render_items(items.items, create, fields)), props
