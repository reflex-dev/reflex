"""A two-deck DJ controller, built with rx.ui.

The controls are rx.ui components (sliders, toggles, a toggle group, tabs,
buttons, a select, a dialog and shortcuts) and two UI SDK primitives of the
app's own, a knob and a jog wheel. They act on a Web Audio engine in the
browser; Reflex state keeps the library, what each deck has loaded, and the
settings.
"""

from __future__ import annotations

from typing import Any, Literal

import reflex as rx
from reflex.vars import ObjectVar

from .components import bridge, client, deck_live, deck_state, engine, jog_wheel, stage
from .knob import knob
from .state import DJState

DECK_LETTER = {1: "A", 2: "B"}
PAD_KEYS = {1: ["1", "2", "3", "4"], 2: ["7", "8", "9", "0"]}
TRANSPORT_KEYS = {1: ("Q", "W", "E"), 2: ("P", "O", "I")}
MODES = [
    ("hot-cue", "Hot cue", "In", "Hotcue 5-8"),
    ("auto-loop", "Auto loop", "Out", "Roll"),
    ("manual-loop", "Manual loop", "Exit", "Hotloop"),
    ("sampler", "Sampler", "1/2X", "Bank"),
]
FX_NAMES = {1: ["Echo", "Reverb", "Flanger"], 2: ["Echo", "Reverb", "Phaser"]}

tab = client("tab", "library")
lib_sel = client("lib_sel", 0)
help_open = client("help", False)
outputs = client("outputs", ())
cue_output = client("cue_output", "off")
filter_fade = client("filterfade", False)


def flag(condition: rx.Var) -> rx.Var:
    """A data attribute that is present while a condition holds.

    Args:
        condition: The condition.

    Returns:
        An empty string, or nothing.
    """
    return rx.cond(condition, "", None)


def icon(name: str) -> rx.Component:
    """An inline icon, drawn as the controller prints it.

    Args:
        name: The icon.

    Returns:
        The icon.
    """
    paths = {
        "music": "M9 18V5l12-2v13M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0Zm12-2a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z",
        "plus": "M12 5v14M5 12h14",
        "keyboard": "M3 7h18v10H3zM7 11h.01M11 11h.01M15 11h.01M8 14h8",
        "headphones": "M3 14v-2a9 9 0 0 1 18 0v2M3 14h3v6H3zM18 14h3v6h-3z",
        "play-pause": "M5 5l7 7-7 7zM15 5v14M19 5v14",
        "start": "M6 5v14M18 5l-9 7 9 7z",
        "left": "M15 18l-6-6 6-6",
        "right": "M9 18l6-6-6-6",
    }
    return rx.el.svg(
        rx.el.path(d=paths[name]),
        view_box="0 0 24 24",
        fill="none",
        stroke="currentColor",
        stroke_width="2",
        stroke_linecap="round",
        stroke_linejoin="round",
        aria_hidden="true",
    )


def keycap(key: str) -> rx.Component:
    """The key of a shortcut, printed on its control.

    Args:
        key: The key.

    Returns:
        The keycap.
    """
    return rx.el.kbd(key, class_name="keycap", aria_hidden="true")


def shift_label(text: str | rx.Component, **props: Any) -> rx.Component:
    """A control's second function, lit while shift is held.

    Args:
        text: What it does.
        **props: Other props.

    Returns:
        The label.
    """
    return rx.el.span(text, class_name="shift-label", aria_hidden="true", **props)


def knob_field(
    label: str | None,
    param: str,
    size: str = "md",
    ends: tuple[str, str] | None = ("Min", "Max"),
    **props: Any,
) -> rx.Component:
    """A knob with its printed name and the ends of its scale.

    Args:
        label: Its printed name.
        param: The engine param it turns.
        size: "sm", "md" or "lg".
        ends: What the ends of its scale say.
        **props: The knob's props.

    Returns:
        The knob and its print.
    """
    aria_label = props.pop("aria_label", label)
    return rx.el.div(
        rx.el.span(label, class_name="print") if label else rx.fragment(),
        knob(param, aria_label=aria_label, default=DEFAULT_PARAMS[param], **props),
        rx.el.span(
            rx.el.span(ends[0]),
            rx.el.span(ends[1]),
            class_name="knob-ends print print-dim",
            aria_hidden="true",
        )
        if ends
        else rx.fragment(),
        class_name="knob-field",
        custom_attrs={"data-size": size},
    )


def fader(
    param: str,
    label: str,
    orientation: Literal["vertical", "horizontal"],
    length: int,
    ticks: int,
    fill: bool = True,
    on_change: list[Any] | None = None,
    **props: Any,
) -> rx.Component:
    """A fader: an rx.ui slider that moves an engine param as it slides.

    Its value is client state the engine writes, so a key or a sync that moves
    the param moves the fader too.

    Args:
        param: The engine param.
        label: Its accessible name.
        orientation: "vertical" or "horizontal".
        length: Its travel, in pixels of the design.
        ticks: How many ticks its scale prints.
        fill: Whether its track fills up to the thumb.
        on_change: What else its changes call, before the param is set.
        **props: The slider's other props.

    Returns:
        The fader.
    """
    value = client(f"p_{param.replace('.', '_')}", DEFAULT_PARAMS[param])
    return rx.el.div(
        rx.el.span(class_name="fader-ticks", aria_hidden="true"),
        rx.ui.slider(
            value=[value.value],
            orientation=orientation,
            on_change=[*(on_change or []), engine("set", param)],
            on_value_commit=lambda values: DJState.commit(param, values[0]),
            aria_label=label,
            width=None,
            **props,
        ),
        class_name="fader",
        custom_attrs={
            "data-orientation": orientation,
            "data-fill": "slider" if fill else "none",
        },
        style={"--length": f"{length}px", "--ticks": str(ticks)},
    )


# The engine's defaults (DEFAULTS in js/engine.js), which the controls show
# until the engine writes their client state.
DEFAULT_PARAMS = {
    "xfader": 50,
    "master": 72,
    "hpmix": 50,
    "hplevel": 60,
    "browse": 0,
    **{
        f"{d}.{name}": value
        for d in (1, 2)
        for name, value in {
            "hi": 50,
            "mid": 50,
            "low": 50,
            "filter": 50,
            "vol": 80,
            "tempo": 0,
            "fxlevel": 35,
        }.items()
    },
}


def deck_display(d: int) -> rx.Component:
    """The screen of a deck: its track, tempo, waveforms and status.

    Args:
        d: The deck.

    Returns:
        The display.
    """
    track = DJState.decks[d - 1]
    grid = deck_state(d, "grid", False)
    return rx.el.section(
        rx.el.header(
            rx.el.span(icon("music"), class_name="display-art", aria_hidden="true"),
            rx.el.span(
                rx.el.strong(track["title"]),
                rx.el.span(track["artist"]),
                class_name="display-title",
            ),
            rx.ui.toggle(
                "Grid",
                pressed=grid,
                on_pressed_change=engine("toggleGrid", d),
                aria_label=f"Deck {d} grid edit",
                class_name="grid-toggle",
            ),
            deck_live(
                rx.el.i(),
                rx.el.i(),
                rx.el.i(),
                rx.el.i(),
                deck=d,
                part="beat",
                class_name="beat-meter",
                aria_hidden="true",
                custom_attrs={"data-beat": ""},
            ),
            rx.el.span(
                deck_live("···", deck=d, part="bpm", element="strong"),
                rx.el.span("BPM"),
                class_name="display-bpm",
            ),
            class_name="display-head",
        ),
        deck_live(
            deck=d,
            part="zoom",
            element="canvas",
            class_name="display-zoom",
            aria_hidden="true",
        ),
        deck_live(
            deck=d,
            part="overview",
            element="canvas",
            class_name="display-overview",
            aria_hidden="true",
            custom_attrs={"data-seekable": ""},
        ),
        rx.el.footer(
            deck_live("0:00.0", deck=d, part="time", class_name="display-time"),
            deck_live(
                "−0:00.0",
                deck=d,
                part="remain",
                class_name="display-time display-time-dim",
            ),
            rx.el.span(
                deck_live("+0.00%", deck=d, part="pitch"),
                deck_live("±10", deck=d, part="range", element="em"),
                class_name="display-pill",
            ),
            rx.cond(
                grid,
                rx.el.span(
                    rx.ui.button(
                        icon("left"),
                        aria_label=f"Deck {d} grid earlier",
                        on_click=engine("gridEdit", d, "earlier"),
                        class_name="grid-button",
                    ),
                    rx.ui.button(
                        icon("right"),
                        aria_label=f"Deck {d} grid later",
                        on_click=engine("gridEdit", d, "later"),
                        class_name="grid-button",
                    ),
                    rx.ui.button(
                        "½",
                        aria_label=f"Deck {d} halve tempo",
                        on_click=engine("gridEdit", d, "half"),
                        class_name="grid-button grid-text",
                    ),
                    rx.ui.button(
                        "×2",
                        aria_label=f"Deck {d} double tempo",
                        on_click=engine("gridEdit", d, "double"),
                        class_name="grid-button grid-text",
                    ),
                    class_name="grid-tools",
                ),
                rx.fragment(
                    deck_live("Key", deck=d, part="key", class_name="display-pill"),
                    deck_live("Sync", deck=d, part="sync", class_name="display-pill"),
                    deck_live("Loop", deck=d, part="loop", class_name="display-pill"),
                ),
            ),
            rx.el.span(
                deck_live("FX OFF", deck=d, part="fx"),
                " ",
                deck_live("1/2", deck=d, part="fxbeat", element="em"),
                class_name="display-fx",
            ),
            class_name="display-status",
        ),
        class_name="display",
        aria_label=f"Deck {d} display",
        custom_attrs={
            "data-deck": str(d),
            "data-drop-deck": str(d),
            "data-editing": flag(grid),
        },
    )


def library_row(row: ObjectVar[dict[str, str]], index: rx.Var[int]) -> rx.Component:
    """A track of the library, with a button to load it onto each deck.

    Args:
        row: The track.
        index: Where it is in the list.

    Returns:
        The row.
    """
    chip = lambda d: rx.el.span(  # noqa: E731
        rx.ui.button(
            DECK_LETTER[d],
            on_click=DJState.load(d, row["id"]),
            aria_label=f"Load {row['title']} to deck {DECK_LETTER[d]}",
            title=f"Load to deck {DECK_LETTER[d]}  {'[' if d == 1 else ']'}",
            class_name="load-chip",
            custom_attrs={"data-deck": str(d)},
        ),
        class_name="library-load",
    )
    return rx.el.li(
        chip(1),
        rx.el.span(
            rx.el.span(row["title"], class_name="library-title"),
            rx.el.span(row["artist"], class_name="library-artist"),
            class_name="library-text",
        ),
        rx.el.span(row["bpm"], class_name="library-meta"),
        rx.el.span(row["time"], class_name="library-meta"),
        chip(2),
        on_click=engine("set", "browse", index),
        draggable=True,
        custom_attrs={
            "data-index": index,
            "data-track-id": row["id"],
            "data-selected": flag(lib_sel.value == index),
        },
    )


def fx_unit(d: int) -> rx.Component:
    """A deck's effects: three to turn on, and their level.

    Args:
        d: The deck.

    Returns:
        The unit.
    """
    fx = deck_state(d, "fx", [False, False, False])
    return rx.el.section(
        rx.el.span(f"FX{d}", class_name="fx-unit-title"),
        *[
            rx.el.div(
                rx.el.span(name, class_name="print"),
                rx.ui.toggle(
                    pressed=fx[i],
                    on_pressed_change=engine("toggleFx", d, i),
                    aria_label=f"Deck {d} effect {i + 1}",
                    class_name="led-button",
                ),
                shift_label("Select"),
                class_name="fx-slot",
            )
            for i, name in enumerate(FX_NAMES[d])
        ],
        knob_field(
            "Level",
            f"{d}.fxlevel",
            size="sm",
            ends=None,
            scale="arc",
            aria_label=f"Deck {d} effect level",
            class_name="fx-level",
        ),
        class_name="fx-unit",
        aria_label=f"FX{d}",
        custom_attrs={"data-deck": str(d)},
    )


def browser() -> rx.Component:
    """The center screen: the library, the effects and the audio setup, in tabs.

    Returns:
        The browser.
    """
    return rx.el.section(
        rx.ui.tabs.root(
            rx.el.header(
                rx.ui.tabs.list(
                    rx.ui.tabs.trigger(
                        "Library",
                        rx.el.em(DJState.library.length()),
                        value="library",
                        class_name="screen-tab",
                    ),
                    rx.ui.tabs.trigger(
                        "FX",
                        rx.el.kbd("F", aria_hidden="true"),
                        value="fx",
                        class_name="screen-tab",
                    ),
                    rx.ui.tabs.trigger("Audio", value="setup", class_name="screen-tab"),
                    aria_label="Screen",
                    class_name="screen-tabs",
                ),
                rx.el.span(
                    rx.ui.button(
                        icon("plus"),
                        aria_label="Add tracks",
                        on_click=engine("pickFiles"),
                        class_name="screen-button",
                    ),
                    rx.ui.dialog.trigger(
                        rx.ui.button(
                            icon("keyboard"),
                            aria_label="Keyboard shortcuts",
                            class_name="screen-button",
                            custom_attrs={"aria-keyshortcuts": "Shift+Slash"},
                        ),
                    ),
                    class_name="library-actions",
                ),
                class_name="library-head",
            ),
            rx.ui.tabs.content(
                rx.el.ol(
                    rx.foreach(DJState.rows, library_row), class_name="library-list"
                ),
                value="library",
                class_name="center-panel",
            ),
            rx.ui.tabs.content(
                rx.el.div(fx_unit(1), fx_unit(2), class_name="fx-panel"),
                value="fx",
                class_name="center-panel",
            ),
            rx.ui.tabs.content(
                rx.el.div(
                    rx.el.label(
                        "Headphone cue output",
                        class_name="print print-dim",
                        html_for="cue-output",
                    ),
                    rx.ui.select.root(
                        rx.ui.select.trigger(
                            id="cue-output", class_name="setup-trigger"
                        ),
                        rx.ui.select.content(
                            rx.ui.select.item(
                                "Off (master only)",
                                value="off",
                                class_name="setup-item",
                            ),
                            rx.foreach(
                                outputs.value.to(list[dict[str, str]]),
                                lambda o: rx.ui.select.item(
                                    o["label"], value=o["id"], class_name="setup-item"
                                ),
                            ),
                            class_name="setup-content",
                        ),
                        value=cue_output.value,
                        on_change=[cue_output.set, engine("setCueDevice")],
                    ),
                    rx.ui.button(
                        "Show device names",
                        on_click=engine("listDevices", True),
                        class_name="screen-button screen-button-text",
                    ),
                    rx.el.p(
                        "Pick a second output, like a USB headset, to hear CUE and the "
                        "Headphones knobs. Device names need microphone permission; "
                        "nothing is recorded.",
                        class_name="setup-note",
                    ),
                    class_name="setup",
                ),
                value="setup",
                class_name="center-panel",
            ),
            value=tab.value,
            on_change=engine("setTab"),
            class_name="center-tabs",
        ),
        class_name="display display-center",
        aria_label="Browser",
        custom_attrs={"data-drop-library": "true"},
    )


def pads(d: int) -> rx.Component:
    """A deck's pad modes and its four pads.

    Args:
        d: The deck.

    Returns:
        The pads.
    """
    mode = deck_state(d, "mode", "hot-cue")
    labels = deck_state(d, "labels", ["1", "2", "3", "4"])
    lit = deck_state(d, "pads", [False, False, False, False])
    return rx.el.div(
        rx.ui.toggle_group.root(
            *[
                rx.ui.toggle_group.item(
                    name,
                    value=value,
                    on_click=engine("modeClick", d, value),
                    class_name="mode-button",
                    custom_attrs={"data-mode": value},
                )
                for value, name, _, _ in MODES
            ],
            value=[mode],
            on_value_change=engine("setMode", d),
            deselectable=False,
            aria_label=f"Deck {d} pad mode",
            class_name="pad-modes",
        ),
        *[
            rx.el.div(
                rx.el.span(sub, class_name="print print-dim"),
                shift_label(second),
                class_name="pad-sub",
                aria_hidden="true",
            )
            for _, _, sub, second in MODES
        ],
        *[
            rx.ui.button(
                rx.el.span(labels[i], class_name="pad-label", aria_hidden="true"),
                keycap(PAD_KEYS[d][i]),
                aria_label=f"Deck {d} pad {i + 1}",
                class_name="pad",
                custom_attrs={
                    "data-mode": mode,
                    "data-hold": f"pad:{d}:{i}",
                    "data-pad": f"{d}-{i}",
                    "data-lit": flag(lit[i]),
                    "aria-keyshortcuts": PAD_KEYS[d][i],
                },
            )
            for i in range(4)
        ],
        class_name="pads",
    )


def transport(d: int) -> rx.Component:
    """A deck's play, cue, sync and shift buttons.

    Args:
        d: The deck.

    Returns:
        The transport.
    """
    play_key, cue_key, sync_key = TRANSPORT_KEYS[d]
    shift = client(f"shift{d}", False).value
    return rx.el.div(
        rx.ui.toggle(
            rx.el.span(
                icon("play-pause"), class_name="transport-tag", aria_hidden="true"
            ),
            keycap(play_key),
            pressed=deck_state(d, "playing", False),
            on_pressed_change=engine("play", d),
            aria_label=f"Deck {d} play or pause",
            class_name="transport-button",
            custom_attrs={"data-kind": "play", "aria-keyshortcuts": play_key},
        ),
        rx.ui.button(
            rx.el.span("Cue", class_name="transport-tag", aria_hidden="true"),
            keycap(cue_key),
            rx.el.span(shift_label(icon("start")), class_name="transport-shift"),
            aria_label=f"Deck {d} cue",
            class_name="transport-button",
            custom_attrs={
                "data-kind": "cue",
                "data-hold": f"cue:{d}",
                "data-held": flag(deck_state(d, "cueing", False)),
                "aria-keyshortcuts": cue_key,
            },
        ),
        rx.ui.toggle(
            rx.el.span("Sync", class_name="transport-tag", aria_hidden="true"),
            keycap(sync_key),
            rx.el.span(shift_label("Off"), class_name="transport-shift"),
            pressed=deck_state(d, "synced", False),
            on_pressed_change=engine("sync", d),
            aria_label=f"Deck {d} sync",
            class_name="transport-button",
            custom_attrs={"data-kind": "sync", "aria-keyshortcuts": sync_key},
        ),
        rx.ui.button(
            rx.el.span("Shift", class_name="transport-tag", aria_hidden="true"),
            keycap("⇧"),
            on_click=engine("toggleShift", d),
            aria_label=f"Deck {d} shift",
            class_name="transport-button",
            custom_attrs={
                "data-kind": "shift",
                "aria-pressed": rx.cond(shift, "true", "false"),
                "data-held": flag(shift),
            },
        ),
        class_name="transport",
    )


def deck(d: int) -> rx.Component:
    """A deck: its tempo fader and key lock, jog wheel, pads and transport.

    Args:
        d: The deck.

    Returns:
        The deck.
    """
    side = "left" if d == 1 else "right"
    marks = rx.el.span(
        rx.el.span("+"),
        rx.el.span("0"),
        rx.el.span("−"),
        class_name="tempo-marks",
        aria_hidden="true",
    )
    tempo = fader(
        f"{d}.tempo",
        f"Deck {d} tempo",
        "vertical",
        270,
        16,
        fill=False,
        min=-100,
        max=100,
        step=0.5,
        on_change=[engine("tempoTouched", d)],
    )
    plate = (
        rx.el.div(
            rx.el.span("Performance", class_name="print print-dim"),
            rx.el.span("DJ controller", class_name="print print-dim"),
            rx.el.strong("RX UI DJ"),
            class_name="model-plate",
        )
        if d == 2
        else rx.el.div(class_name="model-plate", aria_hidden="true")
    )
    return rx.el.section(
        rx.el.div(
            rx.el.div(
                rx.el.span("Tempo", class_name="print"),
                rx.el.div(
                    *([marks, tempo] if d == 1 else [tempo, marks]),
                    class_name="tempo-scale",
                ),
                class_name="tempo",
            ),
            rx.el.div(
                rx.el.span("Key lock", class_name="print"),
                rx.ui.toggle(
                    pressed=deck_state(d, "keylock", False),
                    on_pressed_change=engine("keylock", d),
                    aria_label=f"Deck {d} key lock",
                    class_name="led-button",
                ),
                shift_label("Tempo range"),
                class_name="rail-button",
            ),
            rx.el.div(class_name="rail-spacer"),
            plate,
            class_name="deck-rail",
        ),
        rx.el.div(
            rx.el.div(
                rx.el.div(
                    rx.el.span(
                        "− Search +",
                        class_name="jog-label print print-dim",
                        aria_hidden="true",
                        custom_attrs={"data-pos": "search"},
                    ),
                    jog_wheel(
                        deck=d,
                        label=DECK_LETTER[d],
                        aria_label=f"Deck {d} jog wheel",
                        on_value_commit=lambda angle: DJState.commit(f"{d}.jog", angle),
                    ),
                    rx.el.span(
                        "− Rev",
                        class_name="jog-label print print-dim",
                        aria_hidden="true",
                        custom_attrs={"data-pos": "rev"},
                    ),
                    rx.el.span(
                        "Fwd +",
                        class_name="jog-label print print-dim",
                        aria_hidden="true",
                        custom_attrs={"data-pos": "fwd"},
                    ),
                    class_name="jog-frame",
                ),
                class_name="jog-field",
            ),
            rx.el.div(pads(d), transport(d), class_name="deck-perform"),
            class_name="deck-main",
        ),
        class_name="deck",
        aria_label=f"Deck {d}",
        custom_attrs={"data-deck": str(d), "data-side": side, "data-drop-deck": str(d)},
    )


def channel_knobs(d: int) -> rx.Component:
    """A channel's EQ, filter and headphone cue.

    Args:
        d: The deck.

    Returns:
        The channel.
    """
    return rx.el.div(
        knob_field("Hi", f"{d}.hi", center=50, aria_label=f"Channel {d} high"),
        knob_field("Mid", f"{d}.mid", center=50, aria_label=f"Channel {d} mid"),
        knob_field("Low", f"{d}.low", center=50, aria_label=f"Channel {d} low"),
        knob_field(
            "Filter",
            f"{d}.filter",
            center=50,
            scale="spectrum",
            ends=("LPF", "HPF"),
            aria_label=f"Channel {d} filter",
        ),
        rx.el.div(
            rx.el.span(icon("headphones"), "Cue", class_name="print"),
            rx.ui.toggle(
                pressed=deck_state(d, "hpcue", False),
                on_pressed_change=engine("toggleHeadphoneCue", d),
                aria_label=f"Channel {d} headphone cue",
                class_name="led-button",
            ),
            class_name="headphones-cue",
        ),
        class_name="channel",
        custom_attrs={"data-deck": str(d)},
    )


def channel_fader(d: int) -> rx.Component:
    """A channel's number and volume fader.

    Args:
        d: The deck.

    Returns:
        The fader.
    """
    return rx.el.div(
        rx.el.span(str(d), class_name="channel-number"),
        fader(
            f"{d}.vol",
            f"Channel {d} volume",
            "vertical",
            210,
            10,
            min=0,
            max=100,
            step=1,
        ),
        shift_label("Ch fader start"),
        class_name="channel",
        custom_attrs={"data-deck": str(d)},
    )


def load_button(d: int) -> rx.Component:
    """A button that loads the selected track onto a deck.

    Args:
        d: The deck.

    Returns:
        The button and its print.
    """
    key = "[" if d == 1 else "]"
    chevron = icon("left" if d == 1 else "right")
    button = rx.ui.button(
        keycap(key),
        on_click=engine("loadSelected", d),
        aria_label=f"Load to deck {d}",
        class_name="led-button",
        custom_attrs={"data-deck": str(d), "aria-keyshortcuts": key},
    )
    return rx.el.div(
        rx.el.span("Load", class_name="print print-dim"),
        rx.el.span(
            *([chevron, button] if d == 1 else [button, chevron]),
            class_name="load-button",
        ),
        class_name="load",
    )


def mixer() -> rx.Component:
    """The mixer: browse and load, the channels, master and headphones, the faders.

    Returns:
        The mixer.
    """
    return rx.el.section(
        rx.el.div(class_name="rule-v"),
        rx.el.div(
            rx.el.div(
                rx.el.span("Browse", class_name="browse-title print"),
                rx.el.div(
                    load_button(1),
                    rx.el.div(
                        rx.el.span("FX", class_name="print print-dim"),
                        rx.ui.toggle(
                            keycap("F"),
                            pressed=tab.value == "fx",
                            on_pressed_change=engine("toggleFxPanel"),
                            aria_label="Show effects",
                            class_name="led-button fx-toggle",
                            custom_attrs={"aria-keyshortcuts": "F"},
                        ),
                        class_name="load",
                    ),
                    load_button(2),
                    class_name="load-row",
                ),
                class_name="browse",
            ),
            rx.el.div(
                channel_knobs(1),
                rx.el.div(
                    knob_field(
                        None,
                        "browse",
                        size="lg",
                        ends=None,
                        scale="none",
                        max=rx.cond(
                            DJState.library.length() > 1,
                            DJState.library.length() - 1,
                            1,
                        ),
                        aria_label="Browse library",
                    ),
                    rx.el.div(
                        rx.el.span("Back", class_name="print"),
                        rx.ui.button(
                            on_click=engine("back"),
                            aria_label="Back",
                            class_name="led-button",
                        ),
                        shift_label("Panel"),
                        class_name="rail-button",
                    ),
                    rx.el.div(
                        knob_field(
                            "Master level",
                            "master",
                            size="sm",
                            ends=("−∞", "0"),
                            reset=72,
                        ),
                        knob_field(
                            "Headphones mix",
                            "hpmix",
                            size="sm",
                            ends=("Cue", "Master"),
                            center=50,
                        ),
                        knob_field("Headphones level", "hplevel", size="sm", reset=60),
                        class_name="master-well",
                    ),
                    class_name="mixer-center",
                ),
                channel_knobs(2),
                class_name="mixer-grid",
            ),
            rx.el.div(
                channel_fader(1),
                rx.el.div(
                    rx.el.span("RX UI DJ", class_name="brand-name"),
                    rx.el.span(class_name="brand-bar", aria_hidden="true"),
                    class_name="brand",
                ),
                channel_fader(2),
                class_name="faders-row",
            ),
            rx.el.div(
                rx.el.div(
                    rx.el.span("Filter fade", class_name="print"),
                    rx.ui.toggle(
                        pressed=filter_fade.value,
                        on_pressed_change=engine("toggleFilterFade"),
                        aria_label="Filter fade",
                        class_name="led-button",
                        custom_attrs={"data-shape": "round"},
                    ),
                    class_name="rail-button",
                ),
                fader(
                    "xfader",
                    "Crossfader",
                    "horizontal",
                    230,
                    8,
                    fill=False,
                    min=0,
                    max=100,
                    step=1,
                ),
                class_name="crossfader",
            ),
            class_name="mixer-body",
        ),
        rx.el.div(class_name="rule-v"),
        class_name="mixer",
        aria_label="Mixer",
    )


SHORTCUTS = [
    (
        "Deck A",
        [
            ("Play / pause", None, ["Q"]),
            ("Cue", "hold to preview, Shift jumps to start", ["W"]),
            ("Sync", "Shift turns it off", ["E"]),
            ("Pads 1–4", "hot cues, loops or samples", ["1", "2", "3", "4"]),
            ("Pitch bend − / +", "nudge to line up beats", ["A", "S"]),
        ],
    ),
    (
        "Deck B",
        [
            ("Play / pause", None, ["P"]),
            ("Cue", "hold to preview, Shift jumps to start", ["O"]),
            ("Sync", "Shift turns it off", ["I"]),
            ("Pads 1–4", "hot cues, loops or samples", ["7", "8", "9", "0"]),
            ("Pitch bend − / +", "nudge to line up beats", ["K", "L"]),
        ],
    ),
    (
        "Mixer and library",
        [
            ("Crossfader", "Shift moves it further", ["←", "→"]),
            ("Browse the library", None, ["↑", "↓"]),
            ("Load to deck A / B", None, ["[", "]"]),
            ("Show effects", None, ["F"]),
            ("This list", None, ["?"]),
        ],
    ),
    (
        "Mouse",
        [
            ("Turn a knob", "drag up or down, double-click resets", ["Drag"]),
            ("Scratch", "hold the platter and move it", ["Drag"]),
            ("Load a track", "drop a file, or drag a row onto a deck", ["Drop"]),
        ],
    ),
]


def shortcuts_dialog() -> rx.Component:
    """The list of keyboard shortcuts.

    Returns:
        The dialog's content.
    """
    sections = []
    for i, (title, rows) in enumerate(SHORTCUTS):
        items = [
            rx.el.li(
                rx.el.span(name, rx.el.em(note) if note else rx.fragment()),
                rx.el.span(*[rx.el.kbd(k) for k in keys], class_name="shortcut-keys"),
            )
            for name, note, keys in rows
        ]
        attrs = {"data-deck": str(i + 1)} if i < 2 else {}
        sections.append(
            rx.el.section(rx.el.h3(title), rx.el.ul(*items), custom_attrs=attrs)
        )
    return rx.ui.dialog.content(
        rx.el.div(
            rx.ui.dialog.title("Keyboard shortcuts", class_name="shortcuts-title"),
            rx.ui.dialog.close(
                rx.ui.button("Close", class_name="screen-button screen-button-text")
            ),
            class_name="shortcuts-head",
        ),
        rx.ui.dialog.description(
            "The key for each control is printed on it. The small colored labels are each "
            "control's second function: hold the Shift key while you press, or tap a deck's "
            "SHIFT button and then use the control.",
            class_name="shortcuts-description",
        ),
        rx.el.div(*sections, class_name="shortcuts-grid"),
        class_name="shortcuts",
    )


def keyboard() -> rx.Component:
    """The keyboard shortcuts that are presses: the engine handles the held keys.

    Returns:
        The shortcuts.
    """
    return rx.ui.shortcuts({
        "q": engine("togglePlay", 1),
        "p": engine("togglePlay", 2),
        "e": engine("sync", 1),
        "shift+e": engine("sync", 1),
        "i": engine("sync", 2),
        "shift+i": engine("sync", 2),
        "arrowleft": engine("xfaderStep", -5),
        "shift+arrowleft": engine("xfaderStep", -20),
        "arrowright": engine("xfaderStep", 5),
        "shift+arrowright": engine("xfaderStep", 20),
        "arrowup": engine("browse", -1),
        "arrowdown": engine("browse", 1),
        "[": engine("loadSelected", 1),
        "]": engine("loadSelected", 2),
        "f": engine("toggleFxPanel"),
        "shift+?": help_open.set(True),
    })


def index() -> rx.Component:
    """The controller.

    Returns:
        The page.
    """
    return rx.ui.dialog.root(
        stage(
            rx.el.div(
                rx.el.span(class_name="grille", aria_hidden="true"),
                rx.el.div(
                    deck_display(1), browser(), deck_display(2), class_name="screen"
                ),
                deck(1),
                mixer(),
                deck(2),
                class_name="console",
                custom_attrs={
                    "data-shift1": flag(client("shift1", False).value),
                    "data-shift2": flag(client("shift2", False).value),
                },
            ),
        ),
        shortcuts_dialog(),
        bridge(
            tracks=DJState.library,
            decks=DJState.deck_ids,
            settings=DJState.settings,
            hydrated=DJState.is_hydrated,
            on_load=DJState.load,
            on_tracks_added=DJState.add_tracks,
            on_track_analyzed=DJState.track_analyzed,
            on_commit=DJState.commit,
            on_deck_settings=DJState.deck_setting,
        ),
        keyboard(),
        open=help_open.value,
        on_open_change=help_open.set,
    )


app = rx.App(
    stylesheets=["/dj.css"],
    head_components=[
        rx.el.meta(name="color-scheme", content="dark"),
        rx.el.link(rel="icon", href="/favicon.svg", type="image/svg+xml"),
    ],
)
app.add_page(
    index, title="RX UI DJ", description="A two-deck DJ controller built with rx.ui"
)
