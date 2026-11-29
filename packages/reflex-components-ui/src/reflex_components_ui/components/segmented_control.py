"""A segmented control: the parts of ``@ui-sdk/react/segmented-control``, drawn as one control.

UI SDK makes its items a group of radio buttons that Tab stops at once and
the arrow keys move through. What marks the chosen item is placed by the
styles of the control, from where the chosen item is among its items, so
that it is in place before the page hydrates.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Any, ClassVar, Literal, cast

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler, passthrough_event_spec
from reflex_base.vars.base import LiteralVar, Var, VarData
from reflex_base.vars.sequence import ArrayVar
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.core.foreach import Foreach

from reflex_components_ui.base import Part
from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.props import style_before
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.segmented_control import (
    COUNT,
    INDEX,
    INDEX_OF_VALUE,
    PLACED,
    SEGMENTED_CONTROL,
    SEGMENTED_CONTROL_ITEM,
    chosen,
)
from reflex_components_ui.themes import LiteralAccentColor

_LIBRARY = entry("segmented-control")

# The keys of an item of Radix that UI SDK, whose items are radio buttons,
# does not have: Enter chooses the item, as Space does, and Home and End go
# to the first and the last one. The arrow keys are UI SDK's.
_KEYS = Var(
    "((event) => { const item = event.target.closest('[role=radio]');"
    " if (!item || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;"
    ' if (event.key === "Enter") { event.preventDefault(); item.click(); return; }'
    ' if (event.key !== "Home" && event.key !== "End") return;'
    " const items = event.currentTarget.querySelectorAll('[role=radio]:not(:disabled)');"
    " event.preventDefault();"
    ' items[event.key === "Home" ? 0 : items.length - 1]?.focus(); })'
)


class SegmentedControlRoot(SDKPart):
    """Root element for a SegmentedControl component."""

    library = _LIBRARY

    tag = "SegmentedControl"

    styles: ClassVar[ComponentStyles] = SEGMENTED_CONTROL

    size: Var[Responsive[Literal["1", "2", "3"]]] = field(
        doc='The size of the segmented control: "1" | "2" | "3"'
    )

    variant: Var[Literal["classic", "surface"]] = field(
        doc='Variant of button: "classic" | "surface"'
    )

    type: Var[Literal["single", "multiple"]] = field(
        doc='The type of the segmented control, either "single" for selecting one option or "multiple" for selecting multiple options.'
    )

    color_scheme: Var[LiteralAccentColor] = field(doc="Override theme color for button")

    radius: Var[Literal["none", "small", "medium", "large", "full"]] = field(
        doc='The radius of the segmented control: "none" | "small" | "medium" | "large" | "full"'
    )

    default_value: Var[str | Sequence[str]] = field(
        doc="The default value of the segmented control."
    )

    value: Var[str | Sequence[str]] = field(
        doc="The current value of the segmented control."
    )

    on_change: EventHandler[passthrough_event_spec(str)] = field(
        doc="Handles the `onChange` event for the SegmentedControl component."
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create a SegmentedControlRoot.

        What marks the chosen item is as wide as one item and moved to it,
        so the control counts its items: while compiling when they are its
        children, and in the browser when a ``foreach`` renders them.

        Args:
            *children: The children of the component.
            **props: The properties of the component.

        Returns:
            The SegmentedControlRoot component.
        """
        placement: dict[str, Any] = {COUNT: len(children)}
        if len(children) == 1 and isinstance(children[0], Foreach):
            foreach = children[0]
            values = cast("ArrayVar", foreach.iterable)
            placement[COUNT] = values.length()
            selected = props.get("value", props.get("default_value"))
            item = foreach.render_fn(foreach.iterable[0])  # pyright: ignore[reportIndexIssue]
            if selected is not None and isinstance(item, SegmentedControlItem):
                # For the items after the ones the style table places.
                index = Var(
                    f"({values.map(lambda element: _value_of(foreach, element))!s}"
                    f".indexOf({Var.create(selected)!s}))",
                    _var_type=int,
                    _var_data=VarData.merge(
                        values._get_all_var_data(),
                        Var.create(selected)._get_all_var_data(),
                    ),
                )
                placement[INDEX_OF_VALUE] = index
        elif len(children) > PLACED:
            placement[INDEX] = {
                chosen(position): position - 1
                for position in range(PLACED + 1, len(children) + 1)
            }
        style_before(props, placement)
        return super().create(
            *children, Part.create(part="indicator", tag="div"), **props
        )

    def _post_init(self, *args, **kwargs):
        """Initialize the control, and take its handler of a change from it.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        super()._post_init(*args, **kwargs)
        change = self.event_triggers.pop("on_change", None)
        handler = None if change is None else LiteralVar.create(change)
        # The arrow keys move the focus without choosing, as in Radix: UI SDK
        # chooses the item they reach, which the control refuses.
        then = "" if handler is None else f" ({handler!s})(value);"
        self._on_value_change = Var(
            f'((value, details) => {{ if (details?.reason === "list-navigation")'
            f" {{ details.cancel(); return; }}{then} }})",
            _var_data=None if handler is None else handler._get_all_var_data(),
        )

    def _get_vars(
        self, include_children: bool = False, ignore_ids: set[int] | None = None
    ) -> Iterator[Var]:
        """Walk all Vars used in the control, its handler of a change included.

        Args:
            include_children: Whether to include Vars from children.
            ignore_ids: The ids to ignore.

        Yields:
            Each var referenced by the component.
        """
        yield from super()._get_vars(include_children, ignore_ids)
        yield self._on_value_change

    def _exclude_props(self) -> list[str]:
        """Keep the props that are styles off the control.

        Returns:
            The props read as styles, and the type: as in Radix Themes, one
            item is chosen whatever it says.
        """
        return [*super()._exclude_props(), "size", "variant", "type"]

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the control.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, which hears a change of its value and the keys of Radix.
        """
        return (
            super()
            ._render(props)
            .add_props(onValueChange=self._on_value_change, onKeyDown=_KEYS)
        )


def _value_of(foreach: Foreach, element: Var) -> Var:
    """Get the value of the item a ``foreach`` renders for an element.

    Args:
        foreach: The ``foreach`` that renders the items of a control.
        element: One of the elements it iterates over.

    Returns:
        The value of the item.
    """
    return cast("SegmentedControlItem", foreach.render_fn(element)).value


class SegmentedControlItem(SDKPart):
    """An item in the SegmentedControl component."""

    library = _LIBRARY

    tag = "SegmentedControlItem"

    styles: ClassVar[ComponentStyles] = SEGMENTED_CONTROL_ITEM

    value: Var[str] = field(doc="The value of the item.")

    _valid_parents: ClassVar[list[str]] = ["SegmentedControlRoot"]

    @classmethod
    def create(cls, *children, **props) -> Component:
        """Create an item: the line before it, and its text.

        Args:
            *children: What the item shows.
            **props: The props of the item.

        Returns:
            The item.
        """
        return super().create(
            Part.create(part="separator", tag="span"),
            Part.create(
                Part.create(*children, part="active", tag="span"),
                Part.create(
                    *children,
                    part="inactive",
                    tag="span",
                    custom_attrs={"aria-hidden": True},
                ),
                part="label",
                tag="span",
            ),
            **props,
        )

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the item.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, marked for the rule that hides the line beside the
            chosen item.
        """
        return super()._render(props).add_props(**{"data-rx-segmented-item": ""})


class SegmentedControl(ComponentNamespace):
    """SegmentedControl components namespace."""

    root = staticmethod(SegmentedControlRoot.create)
    item = staticmethod(SegmentedControlItem.create)


segmented_control = SegmentedControl()
