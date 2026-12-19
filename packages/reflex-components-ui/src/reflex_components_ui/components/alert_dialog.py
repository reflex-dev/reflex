"""An alert dialog: the parts of ``@ui-sdk/react/alert-dialog``, in the look of Radix Themes.

A press outside does not dismiss it: it waits for an answer.
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from reflex_base.components.component import ComponentNamespace, field
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler, no_args_event_spec, passthrough_event_spec
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.el import elements

from reflex_components_ui._ui_sdk_parts import AlertDialogVars
from reflex_components_ui.components._dialog import (
    DialogBackdropBase,
    DialogCloseBase,
    DialogContentBase,
    DialogDescriptionBase,
    DialogRootBase,
    DialogTitleBase,
    DialogTriggerBase,
)
from reflex_components_ui.components._group import descendants
from reflex_components_ui.components._sdk import entry
from reflex_components_ui.event import with_details

LiteralContentSize = Literal["1", "2", "3", "4"]

_LIBRARY = entry("alert-dialog")

# What marks the cancel button, which takes the focus when the dialog opens.
_CANCEL = "data-rx-cancel"


class AlertDialogRoot(DialogRootBase):
    """Contains all the parts of the dialog."""

    library = _LIBRARY

    tag = "AlertDialog"

    open: Var[bool] = field(doc="The controlled open state of the dialog.")

    on_open_change: EventHandler[with_details(passthrough_event_spec(bool))] = field(
        doc="Fired when the open state changes."
    )

    default_open: Var[bool] = field(
        doc="The open state of the dialog when it is initially rendered. Use when you do not need to control its open state."
    )


class AlertDialogTrigger(DialogTriggerBase):
    """Wraps the control that will open the dialog."""

    library = _LIBRARY

    tag = "AlertDialogTrigger"


class AlertDialogOverlay(DialogBackdropBase):
    """What is drawn over the page behind an alert dialog."""

    library = _LIBRARY

    tag = "AlertDialogBackdrop"


class AlertDialogContent(DialogContentBase, elements.Div):
    """Contains the content of the dialog. This component is based on the div element."""

    library = _LIBRARY

    tag = "AlertDialogContent"

    _backdrop: ClassVar[type[DialogBackdropBase] | None] = AlertDialogOverlay

    _sdk_names: ClassVar[dict[str, str]] = {"forceMount": "keepMounted"}

    size: Var[Responsive[LiteralContentSize]] = field(doc="The size of the content.")

    force_mount: Var[bool] = field(doc="Whether to force mount the content on open.")

    on_open_auto_focus: EventHandler[no_args_event_spec] = field(
        doc="Fired when the dialog is opened."
    )

    on_close_auto_focus: EventHandler[no_args_event_spec] = field(
        doc="Fired when the dialog is closed."
    )

    on_escape_key_down: EventHandler[no_args_event_spec] = field(
        doc="Fired when the escape key is pressed."
    )

    def _post_init(self, *args, **kwargs):
        """Initialize the content, and find whether it holds a cancel button.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        super()._post_init(*args, **kwargs)
        self._cancels = next(descendants(self, AlertDialogCancel), None) is not None

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the content, which gives the focus to its cancel button.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag: as in Radix, the cancel button takes the focus when the
            dialog opens, where UI SDK gives it to the first button that
            closes the dialog.
        """
        tag = super()._render(props)
        if not self._cancels:
            return tag
        return tag.add_props(initialFocus=f"[{_CANCEL}]")


class AlertDialogTitle(DialogTitleBase):
    """An accessible title that is announced when the dialog is opened.
    This part is based on the Heading component with a pre-defined font size and
    leading trim on top.
    """

    library = _LIBRARY

    tag = "AlertDialogTitle"


class AlertDialogDescription(DialogDescriptionBase):
    """An optional accessible description that is announced when the dialog is opened.
    This part is based on the Text component with a pre-defined font size.
    """

    library = _LIBRARY

    tag = "AlertDialogDescription"


class AlertDialogAction(DialogCloseBase):
    """Wraps the control that will close the dialog. This should be distinguished
    visually from the Cancel control.
    """

    library = _LIBRARY

    tag = "AlertDialogClose"

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the action, which reports that it confirmed.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, whose value says the dialog was confirmed.
        """
        return super()._render(props).add_props(value="confirm")


class AlertDialogCancel(DialogCloseBase):
    """Wraps the control that will close the dialog. This should be distinguished
    visually from the Action control.
    """

    library = _LIBRARY

    tag = "AlertDialogClose"

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the cancel button, marked for the focus the dialog gives it.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag.
        """
        return super()._render(props).add_props(**{_CANCEL: ""})


class AlertDialog(ComponentNamespace):
    """AlertDialog components namespace."""

    # The CSS variables UI SDK sets on the parts, as values of a style.
    vars = AlertDialogVars

    root = staticmethod(AlertDialogRoot.create)
    trigger = staticmethod(AlertDialogTrigger.create)
    content = staticmethod(AlertDialogContent.create)
    title = staticmethod(AlertDialogTitle.create)
    description = staticmethod(AlertDialogDescription.create)
    action = staticmethod(AlertDialogAction.create)
    cancel = staticmethod(AlertDialogCancel.create)


alert_dialog = AlertDialog()
