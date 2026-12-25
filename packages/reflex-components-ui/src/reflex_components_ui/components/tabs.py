"""Tabs: a list of buttons, and the panel of the selected one.

The parts are those of ``@ui-sdk/react/tabs``: UI SDK selects a tab, moves
the focus with the arrow keys and names each tab and its panel.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler, passthrough_event_spec
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive

from reflex_components_ui._ui_sdk_parts import TabsVars
from reflex_components_ui.base import Part, current_look
from reflex_components_ui.components._group import descendants
from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.event import with_details
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.tabs import TABS, TABS_CONTENT, TABS_LIST, TABS_TRIGGER
from reflex_components_ui.themes import LiteralAccentColor

_LIBRARY = entry("tabs")


class TabsRoot(SDKPart):
    """Set of content sections to be displayed one at a time."""

    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = (
        (
            "value",
            "value",
            "onValueChange",
            "on_change",
        ),
    )

    library = _LIBRARY

    tag = "Tabs"

    styles: ClassVar[ComponentStyles] = TABS

    _sdk_names: ClassVar[dict[str, str]] = {
        "onChange": "onValueChange",
        "activationMode": "activation",
    }

    default_value: Var[str] = field(
        doc="The value of the tab that should be active when initially rendered. Use when you do not need to control the state of the tabs."
    )

    value: Var[str] = field(
        doc="The controlled value of the tab that should be active. Use when you need to control the state of the tabs."
    )

    orientation: Var[Literal["horizontal", "vertical"]] = field(
        doc="The orientation of the tabs."
    )

    dir: Var[Literal["ltr", "rtl"]] = field(doc="Reading direction of the tabs.")

    activation_mode: Var[Literal["automatic", "manual"]] = field(
        doc='The mode of activation for the tabs. "automatic" will activate the tab when focused. "manual" will activate the tab when clicked.'
    )

    on_change: EventHandler[with_details(passthrough_event_spec(str))] = field(
        doc="Fired when the value of the tabs changes."
    )

    def _post_init(self, *args, **kwargs):
        """Initialize the tabs, and give their parts the orientation.

        The orientation selects a variant of the style of each part, which
        is read while compiling: the root hands it to the parts below it.
        Whether the arrow keys go round is a prop of the list in Radix and
        of the root in UI SDK.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        super()._post_init(*args, **kwargs)
        self._loop: Var | None = None
        for part in descendants(self, TabsPart, TabsRoot):
            part._orientation = self.orientation
            part._merge_styles()  # pyright: ignore[reportAttributeAccessIssue]
            if isinstance(part, TabsList) and part.loop is not None:
                self._loop = part.loop

    def _get_vars(
        self, include_children: bool = False, ignore_ids: set[int] | None = None
    ) -> Iterator[Var]:
        """Walk all Vars used in the tabs, whether their keys go round included.

        Args:
            include_children: Whether to include Vars from children.
            ignore_ids: The ids to ignore.

        Yields:
            Each var referenced by the component.
        """
        yield from super()._get_vars(include_children, ignore_ids)
        if self._loop is not None:
            yield self._loop

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the tabs.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, with the orientation the style reads too.
        """
        tag = super()._render(props)
        if self.orientation is not None:
            tag = tag.add_props(orientation=self.orientation)
        if self._loop is not None:
            tag = tag.add_props(loop=self._loop)
        return tag


class TabsPart(SDKPart):
    """A part of tabs, which its root gives an orientation."""

    library = _LIBRARY

    def _post_init(self, *args, **kwargs):
        """Initialize the part, as the one of horizontal tabs.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        # What the style table reads as a variant, set by the root.
        self._orientation: Any = None
        super()._post_init(*args, **kwargs)


class TabsList(TabsPart):
    """Contains the triggers that sit alongside the active content."""

    tag = "TabsList"

    styles: ClassVar[ComponentStyles] = TABS_LIST

    size: Var[Responsive[Literal["1", "2"]]] = field(doc='Tabs size "1" - "2"')

    loop: Var[bool] = field(doc="When true, the tabs will loop when reaching the end.")

    def _exclude_props(self) -> list[str]:
        """Keep whether the keys go round off the list: its root takes it.

        Returns:
            The props read as styles, and ``loop``.
        """
        return [*super()._exclude_props(), "loop"]

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the list, which says its orientation as Radix does.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag: UI SDK says only a vertical orientation, ARIA's default
            being horizontal.
        """
        orientation = "horizontal" if self._orientation is None else self._orientation
        return super()._render(props).add_props(**{"aria-orientation": orientation})

    def _get_vars(
        self, include_children: bool = False, ignore_ids: set[int] | None = None
    ) -> Iterator[Var]:
        """Walk all Vars used in the list, its orientation included.

        Args:
            include_children: Whether to include Vars from children.
            ignore_ids: The ids to ignore.

        Yields:
            Each var referenced by the component.
        """
        yield from super()._get_vars(include_children, ignore_ids)
        if isinstance(self._orientation, Var):
            yield self._orientation


class TabsTrigger(TabsPart):
    """The button that activates its associated content."""

    tag = "TabsTab"

    styles: ClassVar[ComponentStyles] = TABS_TRIGGER

    value: Var[str] = field(doc="The value of the tab. Must be unique for each tab.")

    disabled: Var[bool] = field(doc="Whether the tab is disabled")

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The color of the line under the tab when active."
    )

    _valid_parents: ClassVar[list[str]] = ["TabsList"]

    @classmethod
    def create(cls, *children, **props) -> Component:
        """Create a TabsTrigger component.

        Args:
            *children: The children of the component.
            **props: The properties of the component.

        Returns:
            The TabsTrigger Component: a button around its text, twice under
            Radix's look.
        """
        inner = Part.create(*children, part="inner", tag="span")
        if current_look() != "radix":
            # Only Radix's look holds the trigger's room with a hidden copy.
            return super().create(inner, **props)
        return super().create(
            inner,
            # The text in the weight of a selected tab, which keeps the tab as
            # wide when it is selected. Out of the text of the tab, which an
            # agent reads as its label, as it is out of the accessibility tree
            # by its visibility.
            Part.create(
                *children,
                part="hidden",
                tag="span",
                custom_attrs={"aria-hidden": True},
            ),
            **props,
        )


class TabsContent(TabsPart):
    """Contains the content associated with each trigger."""

    tag = "TabsPanel"

    styles: ClassVar[ComponentStyles] = TABS_CONTENT

    _sdk_names: ClassVar[dict[str, str]] = {"forceMount": "keepMounted"}

    value: Var[str] = field(doc="The value of the tab. Must be unique for each tab.")

    force_mount: Var[bool] = field(
        doc="Used to force mounting when more control is needed. Useful when controlling animation with React animation libraries."
    )


class Tabs(ComponentNamespace):
    """Set of content sections to be displayed one at a time."""

    # The CSS variables UI SDK sets on the parts, as values of a style.
    vars = TabsVars

    root = __call__ = staticmethod(TabsRoot.create)
    list = staticmethod(TabsList.create)
    trigger = staticmethod(TabsTrigger.create)
    content = staticmethod(TabsContent.create)


tabs = Tabs()
