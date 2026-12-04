"""Event-related constants."""

from enum import Enum
from types import SimpleNamespace

# The name of the setvar event handler.
SETVAR = "setvar"


class Endpoint(Enum):
    """Endpoints for the reflex backend API."""

    PING = "ping"
    EVENT = "_event"
    UPLOAD = "_upload"
    AUTH_CODESPACE = "auth-codespace"
    HEALTH = "_health"
    ALL_ROUTES = "_all_routes"

    def __str__(self) -> str:
        """Get the string representation of the endpoint.

        Returns:
            The path for the endpoint.
        """
        return f"/{self.value}"

    def get_url(self) -> str:
        """Get the URL for the endpoint.

        Returns:
            The full URL for the endpoint.
        """
        # Import here to avoid circular imports.
        from reflex_base.config import get_config

        # Get the API URL from the config.
        config = get_config()
        url = "".join([config.api_url, config.prepend_backend_path(str(self))])

        # The event endpoint is a websocket.
        if self == Endpoint.EVENT:
            # Replace the protocol with ws.
            url = url.replace("https://", "wss://").replace("http://", "ws://")

        # Return the url.
        return url


class SocketEvent(SimpleNamespace):
    """Socket events sent by the reflex backend API."""

    PING = "ping"
    EVENT = "event"
    CLIENT_ERROR = "client_error"
    SCHEME_MISMATCH = "scheme_mismatch"
    # Sent by the browser with the result of a call the backend awaits
    # (must match RESULT_EVENT in packages/reflex-frontend/src/utils/state.js).
    RESULT = "result"
    # Sent on connect when the frontend was compiled for another state tree
    # (must match STATE_MISMATCH_EVENT in packages/reflex-frontend/src/utils/state.js).
    STATE_MISMATCH = "state_mismatch"

    def __str__(self) -> str:
        """Get the string representation of the event name.

        Returns:
            The event name string.
        """
        return str(self.value)


class ClientErrorType(SimpleNamespace):
    """Error types reported by the frontend.

    The backend receives them via the client_error socket event, and the
    connection banners read them from the connection errors.
    Must match the ERROR_TYPE_* constants in packages/reflex-frontend/src/utils/state.js.
    """

    DISPATCH_MISSING = "dispatch_function_missing"
    STATE_UPDATE = "state_update_processing_error"
    HYDRATION_PAYLOAD_TOO_LARGE = "hydration_payload_too_large"


class EventTriggers(SimpleNamespace):
    """All trigger names used in Reflex."""

    ON_FOCUS = "on_focus"
    ON_BLUR = "on_blur"
    ON_CANCEL = "on_cancel"
    ON_CLICK = "on_click"
    ON_CHANGE = "on_change"
    ON_CHANGE_END = "on_change_end"
    ON_CHANGE_START = "on_change_start"
    ON_COMPLETE = "on_complete"
    ON_CONTEXT_MENU = "on_context_menu"
    ON_DOUBLE_CLICK = "on_double_click"
    ON_DROP = "on_drop"
    ON_EDIT = "on_edit"
    ON_KEY_DOWN = "on_key_down"
    ON_KEY_UP = "on_key_up"
    ON_MOUSE_DOWN = "on_mouse_down"
    ON_MOUSE_ENTER = "on_mouse_enter"
    ON_MOUSE_LEAVE = "on_mouse_leave"
    ON_MOUSE_MOVE = "on_mouse_move"
    ON_MOUSE_OUT = "on_mouse_out"
    ON_MOUSE_OVER = "on_mouse_over"
    ON_MOUSE_UP = "on_mouse_up"
    ON_OPEN_CHANGE = "on_open_change"
    ON_OPEN_AUTO_FOCUS = "on_open_auto_focus"
    ON_CLOSE_AUTO_FOCUS = "on_close_auto_focus"
    ON_FOCUS_OUTSIDE = "on_focus_outside"
    ON_ESCAPE_KEY_DOWN = "on_escape_key_down"
    ON_POINTER_DOWN_OUTSIDE = "on_pointer_down_outside"
    ON_INTERACT_OUTSIDE = "on_interact_outside"
    ON_SCROLL = "on_scroll"
    ON_SCROLL_END = "on_scroll_end"
    ON_SUBMIT = "on_submit"
    ON_MOUNT = "on_mount"
    ON_UNMOUNT = "on_unmount"
    ON_CLEAR_SERVER_ERRORS = "on_clear_server_errors"
    ON_VALUE_COMMIT = "on_value_commit"
    ON_SELECT = "on_select"
    ON_ANIMATION_START = "on_animation_start"
    ON_ANIMATION_END = "on_animation_end"
