"""Helpers for listening to postMessage events from the browser window.

This module exposes a lightweight Reflex component that embeds a small
frontend script to forward window.postMessage events into Reflex event
handlers. It defines a `WindowMessage` type and the `message_listener`
factory for creating the component.
"""

from typing import Any, TypedDict

import reflex as rx
from reflex.event import passthrough_event_spec
from reflex_auth.message_listener.funcs import (
    CLOSE_POPUP,
    POST_MESSAGE_AND_CLOSE_POPUP,
    WINDOW_OPEN,
)


class WindowMessage(TypedDict):
    """Type describing a message forwarded from the browser.

    Attributes:
        origin: The origin string of the message sender.
        data: The payload sent in the message.
        timestamp: A numeric timestamp included by the sender (if any).
    """

    origin: str
    data: Any
    timestamp: float


class MessageListener(rx.Component):
    """Reflex component embedding a small JS listener for window.postMessage.

    Use the `message_listener` factory to instantiate the component. The
    component accepts `allowed_origin` to restrict messages and an `on_message`
    event handler that receives a `WindowMessage` payload.
    """

    tag = "MessageListener"

    allowed_origin: str | None = None
    on_message: rx.EventHandler[passthrough_event_spec(WindowMessage)]
    # If supplied, only call on_message if the value of corresponding keys in the event data matches all regexes provided.
    filter_attributes: rx.Var[dict[str, str]]

    @classmethod
    def create(cls, *children: Any, **props: Any) -> rx.Component:
        """Create the component, linking the shared JS asset.

        ``rx.asset`` calls ``get_config()`` and symlinks into
        ``Path.cwd()/assets``, so it must not run at import time: importing this
        module from ``rxconfig.py`` (e.g. via an OIDC state subclass) would
        re-enter config loading mid-import and surface a misleading error.
        Resolving the asset here keeps import side-effect-free and also re-links
        for any app compiled later in the process (test harnesses, hot reload).

        Args:
            *children: The component children.
            **props: The component props.

        Returns:
            The MessageListener component.
        """
        props.setdefault(
            "library", rx.asset("messageListener.js", shared=True).importable_path
        )
        return super().create(*children, **props)


message_listener = MessageListener.create

__all__ = [
    "CLOSE_POPUP",
    "POST_MESSAGE_AND_CLOSE_POPUP",
    "WINDOW_OPEN",
    "MessageListener",
    "WindowMessage",
    "message_listener",
]
