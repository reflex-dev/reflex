"""A dialog: the parts of ``@ui-sdk/react/dialog``, in the look of Radix Themes."""

from __future__ import annotations

from typing import ClassVar, Literal

from reflex_base.components.component import ComponentNamespace, field
from reflex_base.event import EventHandler, no_args_event_spec, passthrough_event_spec
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.el import elements

from reflex_components_ui._ui_sdk_parts import DialogVars
from reflex_components_ui.components._dialog import (
    DialogBackdropBase,
    DialogCloseBase,
    DialogContentBase,
    DialogDescriptionBase,
    DialogRootBase,
    DialogTitleBase,
    DialogTriggerBase,
)
from reflex_components_ui.components._sdk import entry
from reflex_components_ui.event import with_details

_LIBRARY = entry("dialog")


class DialogRoot(DialogRootBase):
    """Root component for Dialog."""

    library = _LIBRARY

    tag = "Dialog"

    open: Var[bool] = field(doc="The controlled open state of the dialog.")

    on_open_change: EventHandler[with_details(passthrough_event_spec(bool))] = field(
        doc="Fired when the open state changes."
    )

    default_open: Var[bool] = field(
        doc="The open state of the dialog when it is initially rendered. Use when you do not need to control its open state."
    )


class DialogTrigger(DialogTriggerBase):
    """Trigger an action or event, to open a Dialog modal."""

    library = _LIBRARY

    tag = "DialogTrigger"


class DialogTitle(DialogTitleBase):
    """Title component to display inside a Dialog modal."""

    library = _LIBRARY

    tag = "DialogTitle"


class DialogOverlay(DialogBackdropBase):
    """What is drawn over the page behind a Dialog modal."""

    library = _LIBRARY

    tag = "DialogBackdrop"


class DialogContent(DialogContentBase, elements.Div):
    """Content component to display inside a Dialog modal."""

    library = _LIBRARY

    tag = "DialogContent"

    _backdrop: ClassVar[type[DialogBackdropBase] | None] = DialogOverlay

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


class DialogDescription(DialogDescriptionBase):
    """Description component to display inside a Dialog modal."""

    library = _LIBRARY

    tag = "DialogDescription"


class DialogClose(DialogCloseBase):
    """Close button component to close an open Dialog modal."""

    library = _LIBRARY

    tag = "DialogClose"


class Dialog(ComponentNamespace):
    """Dialog components namespace."""

    # The CSS variables UI SDK sets on the parts, as values of a style.
    vars = DialogVars

    root = __call__ = staticmethod(DialogRoot.create)
    trigger = staticmethod(DialogTrigger.create)
    title = staticmethod(DialogTitle.create)
    content = staticmethod(DialogContent.create)
    description = staticmethod(DialogDescription.create)
    close = staticmethod(DialogClose.create)


dialog = Dialog()
