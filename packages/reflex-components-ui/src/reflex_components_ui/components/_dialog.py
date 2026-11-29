"""What a dialog, an alert dialog and a drawer share: the parts of UI SDK's dialogs.

Each component names its entry point of ``@ui-sdk/react`` in ``library`` and
the export of each part in ``tag``. UI SDK opens the content in the top
layer, makes the page behind it inert, keeps the focus inside, closes it on
Escape and on a press outside, and gives the focus back to its trigger.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, ClassVar

from reflex_base.components.component import BaseComponent, Component
from reflex_base.components.tags import CommonTag
from reflex_components_core.base.fragment import Fragment
from reflex_components_core.el import elements

from reflex_components_ui.components._sdk import (
    PopupContentPart,
    PopupRootPart,
    SDKPart,
    element,
)
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.dialog import (
    DIALOG_DESCRIPTION,
    DIALOG_TITLE,
    SDK_DIALOG_BACKDROP,
    SDK_DIALOG_CONTENT,
)

# The heading of the first level a title renders as, as in Radix Themes.
_H1 = elements.H1.create()


class DialogRootBase(PopupRootPart):
    """The root of a dialog: no element, the context of its parts."""


class DialogTriggerBase(SDKPart):
    """What opens a dialog: its child, which UI SDK makes a trigger."""

    _renders_child: ClassVar[bool] = True


class DialogCloseBase(SDKPart):
    """What closes a dialog: its child, which UI SDK makes a close button."""

    _renders_child: ClassVar[bool] = True


class DialogBackdropBase(SDKPart):
    """What is drawn over the page behind a dialog.

    A press on it is a press outside the dialog.
    """

    styles: ClassVar[ComponentStyles] = SDK_DIALOG_BACKDROP


class DialogContentBase(PopupContentPart):
    """The content of a dialog: its panel, after what is drawn over the page."""

    styles: ClassVar[ComponentStyles] = SDK_DIALOG_CONTENT

    # The part drawn over the page behind the panel, or None for none.
    _backdrop: ClassVar[type[SDKPart] | None] = None

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the content, after what is drawn over the page behind it.

        Args:
            *children: What the dialog holds.
            **props: The properties of the panel.

        Returns:
            The backdrop, then the panel.
        """
        content = super().create(*children, **props)
        if cls._backdrop is None:
            return content
        return Fragment.create(cls._backdrop.create(), content)


class DialogTitleBase(SDKPart):
    """The title of a dialog, which names it: a heading of the first level."""

    styles: ClassVar[ComponentStyles] = DIALOG_TITLE

    def _get_components_in_props(self) -> Sequence[BaseComponent]:
        """Get the components in the props, the heading the title renders as included.

        Returns:
            The components.
        """
        return [*super()._get_components_in_props(), _H1]

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the title as a heading of the first level, as Radix Themes does.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag.
        """
        return super()._render(props).add_props(render=element(_H1))


class DialogDescriptionBase(SDKPart):
    """The description of a dialog, which a screen reader reads with its name."""

    styles: ClassVar[ComponentStyles] = DIALOG_DESCRIPTION
