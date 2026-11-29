"""An accordion: the parts of ``@ui-sdk/react/accordion``, drawn as the Radix wrapper draws them.

UI SDK opens and closes the items, keeps an open item open when the
accordion is not collapsible, moves between the triggers with the arrow
keys, and mounts the panel of an item while it is open, as Radix does.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterator, Sequence
from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler
from reflex_base.vars.base import LiteralVar, Var, VarData
from reflex_components_lucide.icon import Icon

from reflex_components_ui.components._group import choose, descendants, either, literal
from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.props import style_before
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.accordion import (
    ACCORDION,
    ACCORDION_CONTENT,
    ACCORDION_HEADER,
    ACCORDION_ITEM,
    ACCORDION_TRIGGER,
    DIVIDER,
    DURATION,
    EASING,
)
from reflex_components_ui.themes import LiteralAccentColor

_LIBRARY = entry("accordion")

LiteralAccordionType = Literal["single", "multiple"]
LiteralAccordionDir = Literal["ltr", "rtl"]
LiteralAccordionOrientation = Literal["vertical", "horizontal"]
LiteralAccordionVariant = Literal["classic", "soft", "surface", "outline", "ghost"]
LiteralRadius = Literal["none", "small", "medium", "large", "full"]

DEFAULT_ANIMATION_DURATION = 250
DEFAULT_ANIMATION_EASING = "cubic-bezier(0.87, 0, 0.13, 1)"

# Numbers the items of an app that are given no value.
_ids = itertools.count(1)


def _is_one_of(values: Sequence[Var | None], wanted: tuple[str, ...]) -> Var | bool:
    """Say whether one of several props has one of the values wanted.

    Args:
        values: The props, any of which may be left out.
        wanted: The values.

    Returns:
        Whether one has: a bool when every prop is known while compiling.
    """
    bound = []
    for value in values:
        known = literal(value)
        if isinstance(known, Var):
            bound.append(known)
        elif known in wanted:
            return True
    if not bound:
        return False
    listed = LiteralVar.create(list(wanted))
    return Var(
        "(" + " || ".join([f"{listed!s}.includes({value!s})" for value in bound]) + ")",
        _var_type=bool,
        _var_data=VarData.merge(*(value._get_all_var_data() for value in bound)),
    )


class AccordionComponent(SDKPart):
    """Base class for the components of an accordion."""

    library = _LIBRARY

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child."
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The color scheme of the component."
    )

    variant: Var[LiteralAccordionVariant] = field(doc="The variant of the component.")

    def _exclude_props(self) -> list[str]:
        """Keep the variant and ``as_child`` off the element.

        Returns:
            The props read as styles, the variant, which selects styles, and
            ``as_child``.
        """
        return [*super()._exclude_props(), "variant", "as_child"]


def on_value_change_handler(value: Var[str | list[str]]) -> tuple[Var[str | list[str]]]:
    """Handle the on_value_change event.

    Args:
        value: The value of the event.

    Returns:
        The value of the event.
    """
    return (value,)


class AccordionRoot(AccordionComponent):
    """An accordion component."""

    tag = "Accordion"

    styles: ClassVar[ComponentStyles] = ACCORDION

    type: Var[LiteralAccordionType] = field(
        doc="The type of accordion (single or multiple)."
    )

    value: Var[str | Sequence[str]] = field(doc="The value of the item to expand.")

    default_value: Var[str | Sequence[str]] = field(
        doc="The default value of the item to expand."
    )

    collapsible: Var[bool] = field(doc="Whether or not the accordion is collapsible.")

    disabled: Var[bool] = field(doc="Whether or not the accordion is disabled.")

    dir: Var[LiteralAccordionDir] = field(
        doc="The reading direction of the accordion when applicable."
    )

    orientation: Var[LiteralAccordionOrientation] = field(
        doc="The orientation of the accordion."
    )

    radius: Var[LiteralRadius] = field(doc="The radius of the accordion corners.")

    duration: Var[int] = field(
        default=LiteralVar.create(DEFAULT_ANIMATION_DURATION),
        doc="The time in milliseconds to animate open and close",
    )

    easing: Var[str] = field(
        default=LiteralVar.create(DEFAULT_ANIMATION_EASING),
        doc="The easing function to use for the animation.",
    )

    show_dividers: Var[bool] = field(doc="Whether to show divider lines between items.")

    _valid_children: ClassVar[list[str]] = ["AccordionItem"]

    on_value_change: EventHandler[on_value_change_handler] = field(
        doc="Fired when the opened the accordions changes."
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create an AccordionRoot.

        Args:
            *children: The items of the accordion.
            **props: The properties of the component.

        Returns:
            The AccordionRoot component, which says how its panels move and
            how thick the line between two items is.
        """
        duration = literal(
            LiteralVar.create(props.get("duration", DEFAULT_ANIMATION_DURATION))
        )
        handed: dict[str, Any] = {
            DURATION: (
                Var(
                    f'({duration!s} + "ms")',
                    _var_type=str,
                    _var_data=duration._get_all_var_data(),
                )
                if isinstance(duration, Var)
                else f"{duration}ms"
            ),
            EASING: props.get("easing", DEFAULT_ANIMATION_EASING),
        }
        if props.get("show_dividers") is not None:
            shown = literal(LiteralVar.create(props["show_dividers"]))
            handed[DIVIDER] = choose(shown, "1px", "0")
        style_before(props, handed)
        return super().create(*children, **props)

    def _post_init(self, *args, **kwargs):
        """Initialize the accordion, and give its items what they share.

        Radix hands the parts of an accordion its props through a context.
        Here the root finds its items while compiling, and gives them what
        they render.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        super()._post_init(*args, **kwargs)
        # The line between two items is as thick as the accordion says, and
        # it says so when asked to, or drawn with an outline.
        self._divided: Var | bool = self.show_dividers is not None or _is_one_of(
            [self.variant], ("outline", "surface")
        )
        multiple = self._multiple
        # The open item of a single accordion stays open unless it is
        # collapsible, as in Radix: UI SDK lets it close by default.
        self._sdk: dict[str, Any] = (
            {} if self.collapsible is not None else {"collapsible": False}
        )
        if multiple is not False:
            self._sdk["multiple"] = multiple
        for prop, name in (("value", "value"), ("default_value", "defaultValue")):
            given = getattr(self, prop)
            if given is not None:
                self._sdk[name] = _listed(given)
        change = self.event_triggers.pop("on_value_change", None)
        if change is not None:
            self._sdk["onValueChange"] = _said(LiteralVar.create(change), multiple)
        for item in descendants(self, AccordionItem, AccordionRoot):
            item._join(self)

    @property
    def _multiple(self) -> Var | bool:
        """Whether several items can be open at once.

        Returns:
            Whether they can: a bool when the type is known while compiling.
        """
        return _is_one_of([self.type], ("multiple",))

    def _exclude_props(self) -> list[str]:
        """Keep the props UI SDK is given otherwise off the accordion.

        Returns:
            The props read as styles, and those the accordion hands UI SDK
            in its own shape, its items, or its styles.
        """
        return [
            *super()._exclude_props(),
            "type",
            "value",
            "default_value",
            "orientation",
            "duration",
            "easing",
            "show_dividers",
        ]

    def _get_vars(
        self, include_children: bool = False, ignore_ids: set[int] | None = None
    ) -> Iterator[Var]:
        """Walk all Vars used in the accordion, those it hands UI SDK included.

        Args:
            include_children: Whether to include Vars from children.
            ignore_ids: The ids to ignore.

        Yields:
            Each var referenced by the component.
        """
        yield from super()._get_vars(include_children, ignore_ids)
        for value in self._sdk.values():
            if isinstance(value, Var):
                yield value

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the accordion.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, with whether several items open, which are open, and
            what to do when they change, in the shape UI SDK takes.
        """
        return super()._render(props).add_props(**self._sdk)


def _said(handler: Var, multiple: Var | bool) -> Var:
    """Hand a handler of a change of an accordion what Radix says changed.

    Args:
        handler: The handler of ``on_value_change``.
        multiple: Whether several items of the accordion open.

    Returns:
        What UI SDK calls with the list of the open items: a single
        accordion of Radix says the value of its open item, or "".
    """
    if multiple is True:
        return handler
    first = f'({handler!s})(value[0] ?? "")'
    if multiple is False:
        return Var(f"((value) => {first})", _var_data=handler._get_all_var_data())
    return Var(
        f"((value) => ({multiple!s}) ? ({handler!s})(value) : {first})",
        _var_data=VarData.merge(
            handler._get_all_var_data(), multiple._get_all_var_data()
        ),
    )


def _listed(value: Var | str | Sequence[str]) -> Any:
    """Put the value of an accordion in the list UI SDK takes.

    Args:
        value: The value of a single accordion, or the values of a multiple
            one.

    Returns:
        The list: a list when the value is known while compiling.
    """
    known = literal(LiteralVar.create(value))
    if not isinstance(known, Var):
        if isinstance(known, str):
            return [known] if known else []
        return list(known)
    return Var(
        f"(Array.isArray({known!s}) ? {known!s} : ({known!s} ? [{known!s}] : []))",
        _var_data=known._get_all_var_data(),
    )


class AccordionItem(AccordionComponent):
    """An accordion component."""

    tag = "AccordionItem"

    styles: ClassVar[ComponentStyles] = ACCORDION_ITEM

    value: Var[str] = field(doc="A unique identifier for the item.")

    disabled: Var[bool] = field(
        doc="When true, prevents the user from interacting with the item."
    )

    header: Var[Component | str] = field(doc="The header of the accordion item.")

    content: Var[Component | str | None] = field(
        default=Var.create(None), doc="The content of the accordion item."
    )

    _valid_children: ClassVar[list[str]] = [
        "AccordionHeader",
        "AccordionTrigger",
        "AccordionContent",
    ]

    _valid_parents: ClassVar[list[str]] = ["AccordionRoot"]

    @classmethod
    def create(
        cls,
        *children,
        **props,
    ) -> Component:
        """Create an accordion item.

        Args:
            *children: The list of children to use if header and content are not provided.
            **props: Additional properties to apply to the accordion item.

        Returns:
            The accordion item.
        """
        header = props.pop("header", None)
        content = props.pop("content", None)

        # The item requires a value to toggle (a name no other item of the
        # app has if not provided).
        value = props.pop("value", None)
        if value is None:
            value = f"rx-accordion-item-{next(_ids)}"

        if "AccordionItem" not in (
            cls_name := props.pop("class_name", "AccordionItem")
        ):
            cls_name = f"{cls_name} AccordionItem"

        color_scheme = props.get("color_scheme")
        variant = props.get("variant")

        if (header is not None) and (content is not None):
            children = [
                AccordionHeader.create(
                    AccordionTrigger.create(
                        header,
                        AccordionIcon.create(
                            color_scheme=color_scheme,
                            variant=variant,
                        ),
                        color_scheme=color_scheme,
                        variant=variant,
                    ),
                    color_scheme=color_scheme,
                    variant=variant,
                ),
                AccordionContent.create(
                    content,
                    color_scheme=color_scheme,
                    variant=variant,
                ),
            ]
        else:
            # A trigger is inside a header, as in Radix: one without a header
            # is given one.
            children = [
                AccordionHeader.create(child)
                if isinstance(child, AccordionTrigger)
                else child
                for child in children
            ]

        return super().create(*children, value=value, **props, class_name=cls_name)

    def _post_init(self, *args, **kwargs):
        """Initialize the item, as one of an accordion without props.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        # What the style table reads as variants: the root around it sets them.
        self._ghost: Any = None
        self._divided: Any = None
        super()._post_init(*args, **kwargs)

    def _join(self, accordion: AccordionRoot) -> None:
        """Take from an accordion what Radix hands its items through a context.

        Args:
            accordion: The accordion the item is in.
        """
        self._ghost = choose(
            _is_one_of([self.variant, accordion.variant], ("ghost",)), "true", "false"
        )
        self._divided = choose(accordion._divided, "true", "false")
        self._merge_styles()  # pyright: ignore[reportAttributeAccessIssue]
        for part in descendants(self, AccordionPart, AccordionRoot):
            part._join(accordion, self)

    def _exclude_props(self) -> list[str]:
        """Keep the props of an item off the element.

        Returns:
            The props read as styles, and the ones its parts render.
        """
        return [*super()._exclude_props(), "header", "content"]

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the item.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, marked for the rule that turns its icon over.
        """
        return super()._render(props).add_props(**{"data-rx-accordion-item": ""})


class AccordionPart(AccordionComponent):
    """A part of an item, which the accordion gives a look."""

    def _post_init(self, *args, **kwargs):
        """Initialize the part, as one of an accordion without props.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        # What the style table reads as variants: the root around it sets them.
        self._classic: Any = None
        self._divided: Any = None
        super()._post_init(*args, **kwargs)

    def _join(self, accordion: AccordionRoot, item: AccordionItem) -> None:
        """Take from an accordion what Radix hands its parts through a context.

        Args:
            accordion: The accordion the part is in.
            item: The item the part is in.
        """
        # A part is classic when it, its item or its accordion is, and an
        # accordion is unless it says otherwise.
        self._classic = choose(
            accordion.variant is None
            or _is_one_of(
                [self.variant, item.variant, accordion.variant], ("classic",)
            ),
            "true",
            "false",
        )
        self._divided = choose(accordion._divided, "true", "false")
        self._merge_styles()  # pyright: ignore[reportAttributeAccessIssue]


class AccordionHeader(AccordionPart):
    """An accordion component."""

    tag = "AccordionHeader"

    styles: ClassVar[ComponentStyles] = ACCORDION_HEADER

    @classmethod
    def create(cls, *children, **props) -> Component:
        """Create the Accordion header component.

        Args:
            *children: The children of the component.
            **props: The properties of the component.

        Returns:
            The Accordion header Component.
        """
        if "AccordionHeader" not in (
            cls_name := props.pop("class_name", "AccordionHeader")
        ):
            cls_name = f"{cls_name} AccordionHeader"

        return super().create(*children, class_name=cls_name, **props)


class AccordionTrigger(AccordionPart):
    """An accordion component."""

    tag = "AccordionTrigger"

    def _join(self, accordion: AccordionRoot, item: AccordionItem) -> None:
        """Take the look of the accordion, and whether the item is disabled.

        Args:
            accordion: The accordion the trigger is in.
            item: The item the trigger is in.
        """
        super()._join(accordion, item)
        # Tab passes the trigger of a disabled item, as in Radix: UI SDK
        # keeps it focusable.
        disabled = either(accordion.disabled, item.disabled)
        self._skipped: Any = (
            None if disabled is None else choose(literal(disabled), -1, None)
        )

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the trigger.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, out of the order of Tab when its item is disabled.
        """
        tag = super()._render(props)
        skipped = getattr(self, "_skipped", None)
        return tag if skipped is None else tag.add_props(tabIndex=skipped)

    styles: ClassVar[ComponentStyles] = ACCORDION_TRIGGER

    @classmethod
    def create(cls, *children, **props) -> Component:
        """Create the Accordion trigger component.

        Args:
            *children: The children of the component.
            **props: The properties of the component.

        Returns:
            The Accordion trigger Component.
        """
        if "AccordionTrigger" not in (
            cls_name := props.pop("class_name", "AccordionTrigger")
        ):
            cls_name = f"{cls_name} AccordionTrigger"

        return super().create(*children, class_name=cls_name, **props)


class AccordionIcon(Icon):
    """An accordion icon component."""

    @classmethod
    def create(cls, *children, **props) -> Component:
        """Create the Accordion icon component.

        Args:
            *children: The children of the component.
            **props: The properties of the component.

        Returns:
            The Accordion icon Component.
        """
        if "AccordionChevron" not in (
            cls_name := props.pop("class_name", "AccordionChevron")
        ):
            cls_name = f"{cls_name} AccordionChevron"

        # A rule of the base stylesheet turns it over in an open item.
        props.setdefault("custom_attrs", {}).setdefault("data-rx-accordion-icon", "")
        return super().create(tag="chevron_down", class_name=cls_name, **props)


class AccordionContent(AccordionPart):
    """An accordion component."""

    tag = "AccordionPanel"

    styles: ClassVar[ComponentStyles] = ACCORDION_CONTENT

    @classmethod
    def create(cls, *children, **props) -> Component:
        """Create the Accordion content component.

        Args:
            *children: The children of the component.
            **props: The properties of the component.

        Returns:
            The Accordion content Component.
        """
        if "AccordionContent" not in (
            cls_name := props.pop("class_name", "AccordionContent")
        ):
            cls_name = f"{cls_name} AccordionContent"

        return super().create(*children, class_name=cls_name, **props)


class Accordion(ComponentNamespace):
    """Accordion component."""

    content = staticmethod(AccordionContent.create)
    header = staticmethod(AccordionHeader.create)
    item = staticmethod(AccordionItem.create)
    icon = staticmethod(AccordionIcon.create)
    root = staticmethod(AccordionRoot.create)
    trigger = staticmethod(AccordionTrigger.create)


accordion = Accordion()
