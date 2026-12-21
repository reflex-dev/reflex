import pytest
from reflex_components_core.core.clipboard import Clipboard

import reflex as rx
from reflex.event import EventChain
from reflex.state import BaseState


class ClipboardState(BaseState):
    """State with paste handlers for the clipboard tests."""

    @rx.event
    def handle_paste(self, data: list[tuple[str, str]]):
        """Receive the pasted data.

        Args:
            data: The pasted (mime_type, data) pairs.
        """

    @rx.event
    def track_paste(self):
        """Record that something was pasted."""

    @rx.event(prevent_default=False, stop_propagation=True)
    def allow_paste(self):
        """Let the browser paste, but keep the event from bubbling."""


def _paste_hooks(on_paste) -> list[str]:
    """Render the hooks of a clipboard bound to a fixed target.

    Args:
        on_paste: The on_paste event trigger.

    Returns:
        The rendered hooks.
    """
    clipboard = Clipboard.create(
        rx.text("paste here"), targets=["paste-area"], on_paste=on_paste
    )
    return [str(hook) for hook in clipboard.add_hooks()]


def _handle_paste_event(event_actions: str = "({  })") -> str:
    """Render the handle_paste event receiving the pasted data.

    Args:
        event_actions: The rendered event actions of the event.

    Returns:
        The rendered addEvents call.
    """
    state = ClipboardState.get_full_name()
    return (
        f'(addEvents([(ReflexEvent("{state}.handle_paste", ({{ ["data"] : _ev_0 }}), '
        f"{event_actions}))], [_ev_0], ({{  }})))"
    )


NO_ACTIONS = "({  })"
PREVENT_DEFAULT = '({ ["preventDefault"] : true })'
STOP_PROPAGATION = '({ ["stopPropagation"] : true })'


def _track_paste_event() -> str:
    """Render the track_paste event, which takes no arguments.

    Returns:
        The rendered addEvents call.
    """
    state = ClipboardState.get_full_name()
    return (
        f'(addEvents([(ReflexEvent("{state}.track_paste", ({{  }}), ({{  }})))], '
        "[_ev_0], ({  })))"
    )


@pytest.mark.parametrize(
    ("on_paste", "hook_actions", "expected_handler"),
    [
        pytest.param(
            [ClipboardState.handle_paste, ClipboardState.track_paste],
            NO_ACTIONS,
            f"((_ev_0) => {{{_handle_paste_event()};{_track_paste_event()};}})",
            id="list",
        ),
        pytest.param(
            [ClipboardState.handle_paste.prevent_default, ClipboardState.track_paste],
            PREVENT_DEFAULT,
            f"((_ev_0) => {{{_handle_paste_event(PREVENT_DEFAULT)};"
            f"{_track_paste_event()};}})",
            id="list_prevent_default",
        ),
        pytest.param(
            lambda data: ClipboardState.handle_paste(data),
            NO_ACTIONS,
            f"((_ev_0) => {_handle_paste_event()})",
            id="lambda",
        ),
        pytest.param(
            lambda data: ClipboardState.handle_paste(data).prevent_default,
            PREVENT_DEFAULT,
            f"((_ev_0) => {_handle_paste_event(PREVENT_DEFAULT)})",
            id="lambda_prevent_default",
        ),
        pytest.param(
            ClipboardState.handle_paste.prevent_default,
            PREVENT_DEFAULT,
            f"((_ev_0) => {_handle_paste_event(PREVENT_DEFAULT)})",
            id="handler_prevent_default",
        ),
        pytest.param(
            lambda data: ClipboardState.handle_paste(data).stop_propagation,
            STOP_PROPAGATION,
            f"((_ev_0) => {_handle_paste_event(STOP_PROPAGATION)})",
            id="lambda_stop_propagation",
        ),
        pytest.param(
            rx.Var("onPaste").to(EventChain),
            NO_ACTIONS,
            "((_ev_0) => (onPaste(_ev_0)))",
            id="chain_var",
        ),
    ],
)
def test_clipboard_applies_event_actions_of_on_paste(
    on_paste, hook_actions: str, expected_handler: str
):
    """Handler lists and lambdas work, and their event actions reach the native paste."""
    assert _paste_hooks(on_paste) == [
        f'usePasteHandler(["paste-area"], {hook_actions}, {expected_handler})'
    ]


@pytest.mark.parametrize("props", [{}, {"on_paste": None}])
def test_clipboard_without_handler(props):
    """An optional paste handler can be omitted without registering a listener."""
    clipboard = Clipboard.create(rx.text("paste here"), **props)
    assert clipboard.add_hooks() == []


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("action", ["preventDefault", "stopPropagation"])
def test_native_actions_apply_in_either_order(action, reverse):
    """An explicit false on a sibling cannot undo a native paste action."""
    import dataclasses

    handlers = [
        dataclasses.replace(handler, event_actions={action: enabled})
        for handler, enabled in (
            (ClipboardState.handle_paste, True),
            (ClipboardState.track_paste, False),
        )
    ]
    if reverse:
        handlers.reverse()
    assert _paste_hooks(handlers)[0].startswith(
        f'usePasteHandler(["paste-area"], ({{ ["{action}"] : true }}), '
    )


@pytest.mark.parametrize(
    ("handlers", "hook_actions"),
    [
        pytest.param(
            [ClipboardState.handle_paste.prevent_default, ClipboardState.allow_paste],
            '({ ["preventDefault"] : true, ["stopPropagation"] : true })',
            id="prevent_default_first",
        ),
        pytest.param(
            [ClipboardState.allow_paste, ClipboardState.handle_paste.prevent_default],
            '({ ["stopPropagation"] : true, ["preventDefault"] : true })',
            id="prevent_default_last",
        ),
    ],
)
def test_native_actions_combine_across_handlers(handlers, hook_actions: str):
    """Each handler's native paste actions apply, whatever the handler order."""
    assert _paste_hooks(handlers)[0].startswith(
        f'usePasteHandler(["paste-area"], {hook_actions}, '
    )


@pytest.mark.parametrize(
    ("chain_actions", "hook_actions"),
    [
        pytest.param(
            {"preventDefault": False},
            '({ ["preventDefault"] : false, ["stopPropagation"] : true })',
            id="allow_default",
        ),
        pytest.param(
            {"stopPropagation": False},
            '({ ["preventDefault"] : true, ["stopPropagation"] : false })',
            id="allow_propagation",
        ),
    ],
)
def test_chain_event_actions_override_handlers(chain_actions, hook_actions: str):
    """Explicit event actions on the chain itself override the handlers'."""
    import dataclasses

    chain = EventChain.create(
        [ClipboardState.handle_paste.prevent_default, ClipboardState.allow_paste],
        args_spec=Clipboard.get_event_triggers()["on_paste"],
    )
    chain = dataclasses.replace(chain, event_actions=chain_actions)
    assert _paste_hooks(chain)[0].startswith(
        f'usePasteHandler(["paste-area"], {hook_actions}, '
    )
