"""The parts of the controller that are written in javascript, wrapped for Reflex.

The knob and the jog wheel are UI SDK primitives of the app's own, wrapped with
``rx.ui.SDKComponent``. The deck displays' live parts, the stage and the bridge
are plain React components. ``engine`` calls the audio engine from an event
trigger in the browser, with no round trip to the backend.
"""

from __future__ import annotations

import functools
from typing import Any

import reflex as rx
from reflex.vars.function import FunctionStringVar, FunctionVar
from reflex_base.event import passthrough_event_spec
from reflex_base.utils.imports import ImportVar
from reflex_base.vars import VarData
from reflex_components_ui.constants import UI_SDK_CORE, UI_SDK_REACT
from reflex_components_ui.event import with_details

# Every module is copied into the app; they import each other by relative path.
_JS = {
    name: rx.asset(f"js/{name}", shared=True)
    for name in (
        "engine.js",
        "synth.js",
        "worklet.js",
        "display.js",
        "knob.jsx",
        "jog.jsx",
        "live.jsx",
    )
}
ENGINE = f"$/public{_JS['engine.js']}"
KNOB = f"$/public{_JS['knob.jsx']}"
JOG = f"$/public{_JS['jog.jsx']}"
LIVE = f"$/public{_JS['live.jsx']}"


def engine(method: str, *args: Any) -> FunctionVar:
    """Call a method of the audio engine from an event trigger, in the browser.

    The trigger's own arguments follow the ones given here.

    Args:
        method: The engine's method.
        *args: Its first arguments.

    Returns:
        A function the trigger calls.
    """
    fn = FunctionStringVar.create(
        f"dj.{method}", _var_data=VarData(imports={ENGINE: [ImportVar(tag="dj")]})
    )
    return fn.partial(*args) if args else fn


@functools.cache
def client(name: str, default: Any) -> Any:
    """A piece of client state the engine writes, by its name.

    Args:
        name: Its name, as the engine writes it.
        default: Its value before the engine writes it.

    Returns:
        The client state var.
    """
    return rx.client_state(default, name=name)


def deck_state(deck: int, key: str, default: Any) -> Any:
    """What the engine says of a deck, such as whether it plays.

    Args:
        deck: The deck.
        key: What it says.
        default: The value before it says it.

    Returns:
        The value.
    """
    if isinstance(default, list):
        default = tuple(default)
    return client(f"d{deck}_{key}", default).value


Var = rx.Var

_UI_SDK = [UI_SDK_CORE, UI_SDK_REACT]
_commit_spec = with_details(passthrough_event_spec(float))


class Knob(rx.ui.SDKComponent):
    """A rotary knob: a slider role turned by a drag, the wheel or the keys."""

    library = KNOB
    tag = "Knob"
    lib_dependencies: list[str] = _UI_SDK

    param: Var[str]
    value: Var[float | int]
    default_value: Var[float | int]
    min: Var[float | int]
    max: Var[float | int]
    step: Var[float | int]
    large_step: Var[float | int]
    center: Var[float | int]
    reset_value: Var[float | int]
    scale: Var[str]
    disabled: Var[bool]

    on_change: rx.EventHandler[_commit_spec]
    on_value_commit: rx.EventHandler[_commit_spec]


class JogWheel(rx.ui.SDKComponent):
    """A deck's jog wheel: a slider role whose value is the platter's angle."""

    library = JOG
    tag = "JogWheel"
    lib_dependencies: list[str] = _UI_SDK

    deck: Var[int]
    label: Var[str]
    disabled: Var[bool]

    on_value_commit: rx.EventHandler[_commit_spec]


class DeckLive(rx.Component):
    """An element whose content the engine writes as the deck plays."""

    library = LIVE
    tag = "DeckLive"

    deck: Var[int]
    part: Var[str]
    element: Var[str]


class Stage(rx.Component):
    """The stage that scales the controller to the viewport, in the controller's fonts."""

    library = LIVE
    tag = "Stage"
    lib_dependencies: list[str] = [
        "@fontsource-variable/instrument-sans@5.3.0",
        "@fontsource-variable/geist-mono@5.3.0",
    ]

    def add_imports(self) -> dict[str, list[str]]:
        """Import the fonts' stylesheets.

        Returns:
            The imports.
        """
        return {
            "": [
                "@fontsource-variable/instrument-sans/index.css",
                "@fontsource-variable/geist-mono/index.css",
            ]
        }


def _load_spec(deck: Var[int], track: Var[str]) -> tuple[Var[int], Var[str]]:
    return (deck, track)


def _tracks_spec(tracks: Var[list[dict[str, Any]]]) -> tuple[Var[list[dict[str, Any]]]]:
    return (tracks,)


def _analyzed_spec(track: Var[str], bpm: Var[float]) -> tuple[Var[str], Var[float]]:
    return (track, bpm)


def _commit_param_spec(
    name: Var[str], value: Var[float]
) -> tuple[Var[str], Var[float]]:
    return (name, value)


def _deck_settings_spec(
    deck: Var[int], settings: Var[dict[str, Any]]
) -> tuple[Var[int], Var[dict[str, Any]]]:
    return (deck, settings)


class Bridge(rx.Component):
    """Hands the engine what the state holds, and the state what the engine does."""

    library = LIVE
    tag = "Bridge"

    tracks: Var[list[dict[str, Any]]]
    decks: Var[list[str]]
    settings: Var[dict[str, Any]]
    hydrated: Var[bool]

    on_load: rx.EventHandler[_load_spec]
    on_tracks_added: rx.EventHandler[_tracks_spec]
    on_track_analyzed: rx.EventHandler[_analyzed_spec]
    on_commit: rx.EventHandler[_commit_param_spec]
    on_deck_settings: rx.EventHandler[_deck_settings_spec]


knob = Knob.create
jog_wheel = JogWheel.create
deck_live = DeckLive.create
stage = Stage.create
bridge = Bridge.create
