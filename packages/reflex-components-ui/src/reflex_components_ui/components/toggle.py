"""A toggle, and a group of them: the parts of ``@ui-sdk/react/toggle``.

UI SDK renders a native button that says whether it is pressed with
``aria-pressed``, and in a group shares one value and moves the focus
between the toggles with the arrow keys.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler, passthrough_event_spec
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.core.foreach import foreach

from reflex_components_ui.components._group import descendants
from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.event import with_details
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.toggle import TOGGLE, TOGGLE_GROUP, TOGGLE_ICON
from reflex_components_ui.themes import LiteralAccentColor, LiteralRadius

_LIBRARY = entry("toggle")

LiteralToggleSize = Literal["1", "2", "3"]
LiteralToggleVariant = Literal["soft", "surface", "outline", "ghost"]


class ToggleIcon(SDKPart):
    """The icon of a toggle, hidden from screen readers: the text names the toggle."""

    library = _LIBRARY

    tag = "ToggleIcon"

    styles: ClassVar[ComponentStyles] = TOGGLE_ICON

    mirror: Var[bool] = field(
        doc=(
            "Flips the icon in right-to-left text, for an icon that points a "
            "way, such as an arrow. An icon that pictures a thing stays as it is."
        )
    )


class ToggleRoot(SDKPart):
    """A button that stays pressed until it is pressed again."""

    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = (
        (
            "pressed",
            "pressed",
            "onPressedChange",
            "on_pressed_change",
        ),
    )

    library = _LIBRARY

    tag = "Toggle"

    styles: ClassVar[ComponentStyles] = TOGGLE

    size: Var[Responsive[LiteralToggleSize]] = field(
        doc='The size of the toggle: "1" | "2" | "3". In a group, the group\'s.'
    )

    variant: Var[LiteralToggleVariant] = field(
        doc=(
            'The look of the toggle: "soft" | "surface" | "outline" | "ghost". '
            "Gray at rest and in the accent color while pressed. In a group, "
            "the group's."
        )
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the toggle while it is pressed."
    )

    high_contrast: Var[bool] = field(
        doc="Whether a pressed toggle has text of a higher contrast."
    )

    radius: Var[LiteralRadius] = field(
        doc='The radius of the toggle: "none" | "small" | "medium" | "large" | "full".'
    )

    pressed: Var[bool] = field(
        doc=(
            "Whether the toggle is pressed, to control it with "
            "`on_pressed_change`. In a group, the group's value decides."
        )
    )

    default_pressed: Var[bool] = field(
        doc="Whether the toggle is pressed at first, when it is not controlled."
    )

    value: Var[str] = field(
        doc="What names the toggle in a group, whose value lists the pressed ones."
    )

    disabled: Var[bool] = field(
        doc=(
            "Stops presses. Alone, the toggle is natively disabled; in a group "
            "it stays focusable with `aria-disabled`, so the arrow keys reach it."
        )
    )

    focusable_when_disabled: Var[bool] = field(
        doc=(
            "Keeps a disabled toggle in the tab order with `aria-disabled`, so "
            "it can say why it is disabled. Toggles in a group always are."
        )
    )

    on_pressed_change: EventHandler[with_details(passthrough_event_spec(bool))] = field(
        doc=(
            "Fired when a press presses or unpresses the toggle, with whether it "
            "is now pressed. In a group, before the group's `on_value_change`."
        )
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create a toggle, as wide as it is tall when it holds an icon alone.

        Args:
            *children: What the toggle shows: its text, an icon, or both.
            **props: The props of the toggle.

        Returns:
            The toggle.
        """
        toggle = super().create(*children, **props)
        if len(children) == 1 and isinstance(children[0], ToggleIcon):
            toggle._icon_only = True  # pyright: ignore[reportAttributeAccessIssue]
            toggle._merge_styles()  # pyright: ignore[reportAttributeAccessIssue]
        return toggle

    def _post_init(self, *args, **kwargs):
        """Initialize the toggle, as one that is not only an icon.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        # What the style table reads as a variant.
        self._icon_only = False
        super()._post_init(*args, **kwargs)

    def _join(self, group: ToggleGroupRoot) -> None:
        """Take the look of the group the toggle is in, where it has none of its own.

        Args:
            group: The group.
        """
        for prop in ("size", "variant", "high_contrast"):
            if getattr(self, prop) is None:
                setattr(self, prop, getattr(group, prop))
        self._merge_styles()  # pyright: ignore[reportAttributeAccessIssue]


class ToggleGroupRoot(SDKPart):
    """Toggles that share a value, one tab stop and the arrow keys between them."""

    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = (
        (
            "value",
            "value",
            "onValueChange",
            "on_value_change",
        ),
    )

    library = _LIBRARY

    tag = "ToggleGroup"

    styles: ClassVar[ComponentStyles] = TOGGLE_GROUP

    size: Var[Responsive[LiteralToggleSize]] = field(
        doc='The size of the toggles: "1" | "2" | "3".'
    )

    variant: Var[LiteralToggleVariant] = field(
        doc='The look of the toggles: "soft" | "surface" | "outline" | "ghost".'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The accent color of the pressed toggles."
    )

    high_contrast: Var[bool] = field(
        doc="Whether the pressed toggles have text of a higher contrast."
    )

    radius: Var[LiteralRadius] = field(
        doc='The radius of the toggles: "none" | "small" | "medium" | "large" | "full".'
    )

    value: Var[Sequence[str]] = field(
        doc=(
            "The values of the pressed toggles, to control the group with "
            "`on_value_change`. Always a list, in the toggles' order."
        )
    )

    default_value: Var[Sequence[str]] = field(
        doc="The values of the toggles pressed at first, when it is not controlled."
    )

    multiple: Var[bool] = field(
        doc=(
            "Whether several toggles can be pressed at once. Otherwise "
            "pressing one unpresses the others."
        )
    )

    deselectable: Var[bool] = field(
        doc=(
            "Whether the pressed toggle can be unpressed when only one may be "
            "pressed. With False, one stays pressed once any is."
        )
    )

    disabled: Var[bool] = field(
        doc="Stops every toggle from being pressed. They stay focusable."
    )

    orientation: Var[Literal["horizontal", "vertical"]] = field(
        doc=(
            "Which arrow keys move between the toggles, left and right or up "
            "and down, and which way they are laid out."
        )
    )

    loop: Var[bool] = field(
        doc="Whether the arrow keys go round from the last toggle to the first."
    )

    on_value_change: EventHandler[with_details(passthrough_event_spec(list[str]))] = (
        field(
            doc="Fired when a toggle is pressed or unpressed, with the pressed values."
        )
    )

    def _post_init(self, *args, **kwargs):
        """Initialize the group, and give its toggles its look.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        super()._post_init(*args, **kwargs)
        for toggle in descendants(self, ToggleRoot, ToggleGroupRoot):
            toggle._join(self)

    def _exclude_props(self) -> list[str]:
        """Keep the look of the toggles off the group: its toggles take it.

        Returns:
            The props read as styles, and those of the toggles.
        """
        return [*super()._exclude_props(), "size", "variant", "high_contrast"]

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the group, which hands UI SDK its orientation.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, with the orientation, which is a variant of its style
            table and so not rendered by it.
        """
        tag = super()._render(props)
        if self.orientation is None:
            return tag
        return tag.add_props(orientation=self.orientation)

    def _get_vars(
        self, include_children: bool = False, ignore_ids: set[int] | None = None
    ) -> Iterator[Var]:
        """Walk all Vars used in the group, its orientation included.

        Args:
            include_children: Whether to include Vars from children.
            ignore_ids: The ids to ignore.

        Yields:
            Each var referenced by the component.
        """
        yield from super()._get_vars(include_children, ignore_ids)
        if self.orientation is not None:
            yield self.orientation


class HighLevelToggleGroup(ToggleGroupRoot):
    """A group with a toggle for each of a list of values."""

    @classmethod
    def create(
        cls, items: Sequence[str] | Var[Sequence[str]], **props: Any
    ) -> Component:  # pyright: ignore[reportIncompatibleMethodOverride]
        """Create a group with a toggle for each item, which shows it and is its value.

        Args:
            items: The values.
            **props: The props of the group.

        Returns:
            The group.
        """
        if isinstance(items, Var):
            toggles = [foreach(items, lambda item: ToggleRoot.create(item, value=item))]
        else:
            toggles = [ToggleRoot.create(item, value=item) for item in items]
        return ToggleGroupRoot.create(*toggles, **props)


class Toggle(ComponentNamespace):
    """A button that stays pressed until it is pressed again."""

    root = __call__ = staticmethod(ToggleRoot.create)
    icon = staticmethod(ToggleIcon.create)


class ToggleGroup(ComponentNamespace):
    """Toggles that share a value: one pressed, or several."""

    root = staticmethod(ToggleGroupRoot.create)
    item = staticmethod(ToggleRoot.create)
    __call__ = staticmethod(HighLevelToggleGroup.create)


toggle = Toggle()
toggle_group = ToggleGroup()
