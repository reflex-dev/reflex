"""A dialog: the parts of ``@ui-sdk/react/dialog``, in the look of Radix Themes.

UI SDK opens the dialog in the top layer, makes the page behind it inert,
keeps the focus inside, closes it on Escape and on a press beside its panel,
and gives the focus back to its trigger.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Any, ClassVar, Literal

from reflex_base.components.component import (
    BaseComponent,
    Component,
    ComponentNamespace,
    field,
)
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler, no_args_event_spec, passthrough_event_spec
from reflex_base.vars.base import Var
from reflex_components_core.base.fragment import Fragment
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.el import elements

from reflex_components_ui.components._group import descendants
from reflex_components_ui.components._sdk import SDKPart, element, entry, on_change
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.dialog import (
    DIALOG_DESCRIPTION,
    DIALOG_TITLE,
    SDK_DIALOG_BACKDROP,
    SDK_DIALOG_CONTENT,
)

_LIBRARY = entry("dialog")

# The events Radix fires on the content of a dialog, which UI SDK says as
# the reason of a change of the dialog.
_EVENTS = (
    "on_open_auto_focus",
    "on_close_auto_focus",
    "on_escape_key_down",
    "on_pointer_down_outside",
    "on_interact_outside",
)

# What the dialog does when it opens or closes, by the reason: as in Radix,
# what dismissed it is said before it closes.
_ON_OPEN_CHANGE = (
    'if (details?.reason === "escape-key") escape?.();'
    ' if (details?.reason === "outside-press") { outside?.(); interact?.(); }'
    " change?.(value);"
    " if (value) openAutoFocus?.(); else closeAutoFocus?.();"
)


# The heading of the first level a title renders as, as in Radix Themes.
_H1 = elements.H1.create()


class DialogRoot(SDKPart):
    """Root component for Dialog."""

    library = _LIBRARY

    tag = "Dialog"

    open: Var[bool] = field(doc="The controlled open state of the dialog.")

    on_open_change: EventHandler[passthrough_event_spec(bool)] = field(
        doc="Fired when the open state changes."
    )

    default_open: Var[bool] = field(
        doc="The open state of the dialog when it is initially rendered. Use when you do not need to control its open state."
    )

    def _post_init(self, *args, **kwargs):
        """Initialize the dialog, and take the events of its content.

        Radix fires them on the content; UI SDK says on the dialog why it
        opens or closes.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        super()._post_init(*args, **kwargs)
        triggers = self.event_triggers
        events = {"change": triggers.pop("on_open_change", None)}
        for content in descendants(self, DialogContent, DialogRoot):
            own = content.event_triggers
            for event in _EVENTS:
                events[event] = own.pop(event, None)
        self._on_open_change = on_change(
            {
                "change": events["change"],
                "openAutoFocus": events.get("on_open_auto_focus"),
                "closeAutoFocus": events.get("on_close_auto_focus"),
                "escape": events.get("on_escape_key_down"),
                "outside": events.get("on_pointer_down_outside"),
                "interact": events.get("on_interact_outside"),
            },
            _ON_OPEN_CHANGE,
        )

    def _get_vars(
        self, include_children: bool = False, ignore_ids: set[int] | None = None
    ) -> Iterator[Var]:
        """Walk all Vars used in the dialog, what it does on a change included.

        Args:
            include_children: Whether to include Vars from children.
            ignore_ids: The ids to ignore.

        Yields:
            Each var referenced by the component.
        """
        yield from super()._get_vars(include_children, ignore_ids)
        if self._on_open_change is not None:
            yield self._on_open_change

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the dialog, which is no element.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, which calls the events of Radix by the reason of a change.
        """
        tag = super()._render(props)
        if self._on_open_change is None:
            return tag
        return tag.add_props(onOpenChange=self._on_open_change)


class DialogTrigger(SDKPart):
    """Trigger an action or event, to open a Dialog modal."""

    library = _LIBRARY

    tag = "DialogTrigger"

    _renders_child: ClassVar[bool] = True


class DialogTitle(SDKPart):
    """Title component to display inside a Dialog modal."""

    library = _LIBRARY

    tag = "DialogTitle"

    styles: ClassVar[ComponentStyles] = DIALOG_TITLE

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the title, a heading of the first level as in Radix Themes.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag.
        """
        return super()._render(props).add_props(render=element(self._heading))

    def _get_components_in_props(self) -> Sequence[BaseComponent]:
        """Get the components in the props, the heading the title renders as included.

        Returns:
            The components.
        """
        return [*super()._get_components_in_props(), self._heading]

    @property
    def _heading(self) -> Component:
        """The heading the title renders as.

        Returns:
            An ``h1`` with nothing of its own.
        """
        return _H1


class DialogOverlay(SDKPart):
    """The backdrop of UI SDK: what is drawn over the page behind a dialog.

    A press on it is a press outside the dialog, which closes it.
    """

    library = _LIBRARY

    tag = "DialogBackdrop"

    styles: ClassVar[ComponentStyles] = SDK_DIALOG_BACKDROP


class DialogContent(SDKPart, elements.Div):
    """Content component to display inside a Dialog modal."""

    library = _LIBRARY

    tag = "DialogContent"

    styles: ClassVar[ComponentStyles] = SDK_DIALOG_CONTENT

    size: Var[Responsive[Literal["1", "2", "3", "4"]]] = field(
        doc='DialogContent size "1" - "4"'
    )

    on_open_auto_focus: EventHandler[no_args_event_spec] = field(
        doc="Fired when the dialog is opened."
    )

    on_close_auto_focus: EventHandler[no_args_event_spec] = field(
        doc="Fired when the dialog is closed."
    )

    on_escape_key_down: EventHandler[no_args_event_spec] = field(
        doc="Fired when the escape key is pressed."
    )

    on_pointer_down_outside: EventHandler[no_args_event_spec] = field(
        doc="Fired when the pointer is down outside the dialog."
    )

    on_interact_outside: EventHandler[no_args_event_spec] = field(
        doc="Fired when the pointer interacts outside the dialog."
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create a DialogContent, after what is drawn over the page behind it.

        Args:
            *children: What the dialog holds.
            **props: The properties of the panel.

        Returns:
            The backdrop, then the panel.
        """
        return Fragment.create(
            DialogOverlay.create(), super().create(*children, **props)
        )


class DialogDescription(SDKPart):
    """Description component to display inside a Dialog modal."""

    library = _LIBRARY

    tag = "DialogDescription"

    styles: ClassVar[ComponentStyles] = DIALOG_DESCRIPTION


class DialogClose(SDKPart):
    """Close button component to close an open Dialog modal."""

    library = _LIBRARY

    tag = "DialogClose"

    _renders_child: ClassVar[bool] = True


class Dialog(ComponentNamespace):
    """Dialog components namespace."""

    root = __call__ = staticmethod(DialogRoot.create)
    trigger = staticmethod(DialogTrigger.create)
    title = staticmethod(DialogTitle.create)
    content = staticmethod(DialogContent.create)
    description = staticmethod(DialogDescription.create)
    close = staticmethod(DialogClose.create)


dialog = Dialog()
