"""A drawer: the parts of ``@ui-sdk/react/drawer``, a panel that slides in from an edge.

UI SDK slides the panel in and out, lets a finger, a mouse or a pen drag it
away, and does what a dialog does: the page behind is inert, the focus is
kept inside, and Escape or a press outside closes it.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler, no_args_event_spec, passthrough_event_spec
from reflex_base.vars.base import Var
from reflex_components_core.base.fragment import Fragment

from reflex_components_ui._ui_sdk_parts import DrawerVars
from reflex_components_ui.base import Part
from reflex_components_ui.components._dialog import (
    DialogBackdropBase,
    DialogCloseBase,
    DialogContentBase,
    DialogRootBase,
    DialogTriggerBase,
)
from reflex_components_ui.components._group import choose, descendants, literal
from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.event import with_details
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.drawer import (
    DRAWER_CONTENT,
    DRAWER_DESCRIPTION,
    DRAWER_HANDLE,
    DRAWER_OVERLAY,
    DRAWER_TITLE,
)

LiteralDirectionType = Literal["top", "bottom", "left", "right"]

_AS_CHILD_DOC = "Change the default rendered element for the one passed as a child."

_LIBRARY = entry("drawer")


def _is_off(flag: Var | None) -> Var | bool:
    """Say whether a flag that is on unless it says otherwise is off.

    Args:
        flag: The flag, or None when it is left out.

    Returns:
        Whether it is off: a bool when it is known while compiling.
    """
    if flag is None:
        return False
    known = literal(flag)
    if not isinstance(known, Var):
        return known is False
    return Var(
        f"({known!s} === false)", _var_type=bool, _var_data=known._get_all_var_data()
    )


class DrawerRoot(DialogRootBase):
    """The Root component of a Drawer, contains all parts of a drawer."""

    library = _LIBRARY

    tag = "Drawer"

    # The edge the drawer comes from, which no style reads: a variant, so that
    # it is not the direction of a flex container.
    styles: ClassVar[ComponentStyles] = {
        "variants": {
            "direction": {side: {} for side in ("top", "bottom", "left", "right")}
        }
    }

    _sdk_names: ClassVar[dict[str, str]] = {"onAnimationEnd": "onOpenChangeComplete"}

    as_child: Var[bool] = field(doc=_AS_CHILD_DOC)

    default_open: Var[bool] = field(
        doc="The open state of the drawer when it is initially rendered. Use when you do not need to control its open state."
    )

    open: Var[bool] = field(doc="Whether the drawer is open or not.")

    on_open_change: EventHandler[with_details(passthrough_event_spec(bool))] = field(
        doc="Fires when the drawer is opened or closed."
    )

    modal: Var[bool] = field(
        doc="When `False`, it allows interaction with elements outside of the drawer without closing it. Defaults to `True`."
    )

    direction: Var[LiteralDirectionType] = field(
        doc='Direction of the drawer. This adjusts the animations and the drag direction. Defaults to `"bottom"`'
    )

    on_animation_end: EventHandler[passthrough_event_spec(bool)] = field(
        doc="Gets triggered after the open or close animation ends, it receives an open argument with the open state of the drawer by the time the function was triggered."
    )

    dismissible: Var[bool] = field(
        doc="When `False`, dragging, clicking outside, pressing esc, etc. will not close the drawer. Use this in combination with the open prop, otherwise you won't be able to open/close the drawer."
    )

    handle_only: Var[bool] = field(
        doc="When `True`, dragging will only be possible by the handle."
    )

    snap_points: Sequence[str | float] | None = field(
        doc="Array of numbers from 0 to 100 that corresponds to % of the screen a given snap point should take up. Should go from least visible. Also Accept px values, which doesn't take screen height into account."
    )

    fade_from_index: Var[int] = field(
        doc="Index of a snapPoint from which the overlay fade should be applied. Defaults to the last snap point."
    )

    scroll_lock_timeout: Var[int] = field(
        doc="Duration for which the drawer is not draggable after scrolling content inside of the drawer. Defaults to 500ms"
    )

    prevent_scroll_restoration: Var[bool] = field(
        doc="When `True`, it prevents scroll restoration. Defaults to `True`."
    )

    should_scale_background: Var[bool] = field(
        doc="Enable background scaling, it requires container element with `vaul-drawer-wrapper` attribute to scale its background."
    )

    close_threshold: Var[float] = field(
        doc="Number between 0 and 1 that determines when the drawer should be closed."
    )

    def _post_init(self, *args, **kwargs):
        """Initialize the drawer, and give its panel the edge it comes from.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        super()._post_init(*args, **kwargs)
        for content in descendants(self, DrawerContent, DialogRootBase):
            content._direction = self.direction
            content._merge_styles()  # pyright: ignore[reportAttributeAccessIssue]
        modeless = _is_off(self.modal)
        for overlay in descendants(self, DrawerOverlay, DialogRootBase):
            overlay._modal = choose(modeless, "false", "true")
            overlay._merge_styles()  # pyright: ignore[reportAttributeAccessIssue]

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the drawer, which hands UI SDK the edge it comes from.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag.
        """
        tag = super()._render(props)
        return tag if self.direction is None else tag.add_props(side=self.direction)

    def _exclude_props(self) -> list[str]:
        """Keep the props UI SDK has no use for off the drawer.

        Returns:
            The props read as styles, and those of vaul that UI SDK does
            without: it drags the panel from anywhere, and moves it by its own
            spring.
        """
        return [
            *super()._exclude_props(),
            "as_child",
            "handle_only",
            "fade_from_index",
            "scroll_lock_timeout",
            "prevent_scroll_restoration",
            "should_scale_background",
            "close_threshold",
        ]


class _DrawerButton(SDKPart):
    """What opens or closes a drawer: its child, or a button around its children."""

    library = _LIBRARY

    as_child: Var[bool] = field(
        default=Var.create(True),
        doc="Defaults to true, if the first child acts as the trigger.",
    )

    def _exclude_props(self) -> list[str]:
        """Keep ``as_child`` off the element.

        Returns:
            The props read as styles, and ``as_child``.
        """
        return [*super()._exclude_props(), "as_child"]


class DrawerTrigger(_DrawerButton, DialogTriggerBase):
    """The button that opens the dialog."""

    tag = "DrawerTrigger"


class DrawerClose(_DrawerButton, DialogCloseBase):
    """A button that closes the drawer."""

    tag = "DrawerClose"


class DrawerPortal(SDKPart):
    """Portals your drawer into the body."""

    as_child: Var[bool] = field(doc=_AS_CHILD_DOC)

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create a DrawerPortal.

        Args:
            *children: What the drawer shows over the page.
            **props: The properties of the component.

        Returns:
            The children: UI SDK puts the drawer in the top layer wherever it is.
        """
        return Fragment.create(*children)


class DrawerOverlay(DialogBackdropBase):
    """What is drawn over the page behind the drawer: UI SDK fades it."""

    library = _LIBRARY

    tag = "DrawerBackdrop"

    styles: ClassVar[ComponentStyles] = DRAWER_OVERLAY

    as_child: Var[bool] = field(doc=_AS_CHILD_DOC)

    def _post_init(self, *args, **kwargs):
        """Initialize the overlay, as the one of a modal drawer.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        # What the style table reads as a variant: the drawer sets it.
        self._modal: Any = None
        super()._post_init(*args, **kwargs)

    def _exclude_props(self) -> list[str]:
        """Keep ``as_child`` off the element.

        Returns:
            The props read as styles, and ``as_child``.
        """
        return [*super()._exclude_props(), "as_child"]


# Based on https://www.radix-ui.com/primitives/docs/components/dialog#content
class DrawerContent(DialogContentBase):
    """The panel of the drawer, which UI SDK places at its edge and slides."""

    library = _LIBRARY

    tag = "DrawerContent"

    styles: ClassVar[ComponentStyles] = DRAWER_CONTENT

    as_child: Var[bool] = field(doc=_AS_CHILD_DOC)

    on_open_auto_focus: EventHandler[no_args_event_spec] = field(
        doc="Fired when the drawer content is opened."
    )

    on_close_auto_focus: EventHandler[no_args_event_spec] = field(
        doc="Fired when the drawer content is closed."
    )

    on_escape_key_down: EventHandler[no_args_event_spec] = field(
        doc="Fired when the escape key is pressed."
    )

    on_pointer_down_outside: EventHandler[no_args_event_spec] = field(
        doc="Fired when the pointer is down outside the drawer content."
    )

    on_interact_outside: EventHandler[no_args_event_spec] = field(
        doc="Fired when interacting outside the drawer content."
    )

    def _post_init(self, *args, **kwargs):
        """Initialize the panel, as one that comes from the bottom.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        # What the style table reads as a variant: the drawer sets it.
        self._direction: Any = None
        super()._post_init(*args, **kwargs)

    def _exclude_props(self) -> list[str]:
        """Keep ``as_child`` off the element.

        Returns:
            The props read as styles, and ``as_child``.
        """
        return [*super()._exclude_props(), "as_child"]


class DrawerTitle(SDKPart):
    """A title for the drawer."""

    library = _LIBRARY

    tag = "DrawerTitle"

    styles: ClassVar[ComponentStyles] = DRAWER_TITLE

    as_child: Var[bool] = field(doc=_AS_CHILD_DOC)

    def _exclude_props(self) -> list[str]:
        """Keep ``as_child`` off the element.

        Returns:
            The props read as styles, and ``as_child``.
        """
        return [*super()._exclude_props(), "as_child"]


class DrawerDescription(DrawerTitle):
    """A description for the drawer."""

    tag = "DrawerDescription"

    styles: ClassVar[ComponentStyles] = DRAWER_DESCRIPTION


class DrawerHandle(DrawerTitle):
    """The handle of the drawer: a bar, which drags it."""

    tag = "DrawerHandle"

    styles: ClassVar[ComponentStyles] = DRAWER_HANDLE

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create a DrawerHandle.

        Args:
            *children: What the handle holds.
            **props: The properties of the component.

        Returns:
            The handle: a bar, with room around it for a finger.
        """
        return super().create(
            Part.create(
                *children,
                part="hitarea",
                tag="span",
                custom_attrs={"aria-hidden": True},
            ),
            **props,
        )


class Drawer(ComponentNamespace):
    """A namespace for Drawer components."""

    # The CSS variables UI SDK sets on the parts, as values of a style.
    vars = DrawerVars

    root = __call__ = staticmethod(DrawerRoot.create)
    trigger = staticmethod(DrawerTrigger.create)
    portal = staticmethod(DrawerPortal.create)
    content = staticmethod(DrawerContent.create)
    overlay = staticmethod(DrawerOverlay.create)
    close = staticmethod(DrawerClose.create)
    title = staticmethod(DrawerTitle.create)
    description = staticmethod(DrawerDescription.create)
    handle = staticmethod(DrawerHandle.create)


drawer = Drawer()
