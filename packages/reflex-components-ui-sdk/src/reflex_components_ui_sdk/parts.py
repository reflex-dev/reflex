"""The base of every Reflex component of a part of UI SDK."""

from __future__ import annotations

import functools
from typing import Any, ClassVar, TypedDict, TypeVar

from reflex_base.plugins import get_plugin
from reflex_base.utils.exceptions import ConfigError
from reflex_base.utils.imports import ImportDict
from reflex_base.vars.base import Var
from reflex_components_ui.base import UIComponent

from reflex_components_ui_sdk.constants import DEPENDENCIES
from reflex_components_ui_sdk.plugin import UISDKPlugin

MISSING_PLUGIN_ERROR = (
    "UI SDK parts need UISDKPlugin() from reflex_components_ui_sdk in "
    "rxconfig.py plugins."
)


# The value of a change, typed by the handler that receives it.
VALUE = TypeVar("VALUE")


class ChangeDetails(TypedDict):
    """What a change of UI SDK reports, as an event handler receives it.

    Attributes:
        reason: What asked for the change, such as ``"item-press"``.
        source: How: ``"mouse"``, ``"keyboard"``, ``"touch"``, ``"pen"``,
            ``"virtual"``, ``"programmatic"`` or ``"agent"``.
    """

    reason: str
    source: str


def change_event(
    value: Var[Any], details: Var[Any]
) -> tuple[Var[Any], Var[ChangeDetails]]:
    """Pass a change to an event handler: the value and its details.

    ``cancel()`` and the DOM event stay in the browser: a controlled value
    refuses a change by not taking it.

    Args:
        value: The requested value.
        details: The details of the change.

    Returns:
        The value, and the reason and source of the change.
    """
    return value, Var(
        _js_expr=f"({{ reason: {details!s}?.reason, source: {details!s}?.source }})",
        _var_type=ChangeDetails,
    )


def value_event(value: Var[VALUE]) -> tuple[Var[VALUE]]:
    """Pass a change to an event handler that takes only the value.

    Args:
        value: The requested value.

    Returns:
        The value.
    """
    return (value,)


class SDKPart(UIComponent):
    """A part of UI SDK, styled through StyleX as any rx.ui element.

    The class names of its style reach the part's element through
    ``className``, which every part of UI SDK joins with its own. Its state
    is in the attributes it renders (``data-slot``, ``aria-*``, ``data-*``),
    which a style selects: ``{"[data-filled]": {"color": ...}}``.
    """

    _is_tag_in_global_scope: ClassVar[bool] = False

    lib_dependencies: list[str] = list(DEPENDENCIES)

    # What an error calls the part.
    _part_name: ClassVar[str] = "ui_sdk.part"

    @classmethod
    @functools.cache
    def _display_name(cls) -> str:
        """Get the name an app refers to the part by.

        Returns:
            The name.
        """
        return cls._part_name

    def add_imports(self) -> ImportDict | list[ImportDict]:
        """Get the imports of the part's styles.

        Returns:
            The imports.

        Raises:
            ConfigError: If the app has not opted in to UI SDK.
        """
        if get_plugin(UISDKPlugin) is None:
            raise ConfigError(MISSING_PLUGIN_ERROR)
        return super().add_imports()
