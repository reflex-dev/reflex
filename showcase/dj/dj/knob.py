"""The controller's knobs: UI SDK's slider, drawn as a dial.

The slider gives each knob its keys (arrows, Page Up/Down, Home/End), its drag,
its ARIA and its commit. The knob draws the dial from the slider's value, shows
the focus, turns with the wheel through the slider's controller, and resets on
a double click. Its value is client state the engine writes, and its changes set
the engine's param in the browser, as the faders' do.
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from typing import Any

import reflex as rx

from .components import client, engine
from .state import DJState

js = rx.ui.js
Expr = js.Expr

parts = rx.ui.primitives.slider.create_parts(
    root="div", control="div", track="div", thumb="div", thumb_input="input"
)

# The slider has no wheel: a controller of its own steps it, made once for each
# knob's root, which also holds the wheel's ref.
controller = js.once(rx.ui.core.entry("slider").create_slider_controller())
numbers = rx.ui.core.entry("number")

# The dial sweeps 270 degrees, from -135 to 135.
SWEEP = 270


@functools.cache
def wheel_ref(low: float, high: float, step: float, large_step: float) -> Any:
    """Step a knob with the wheel, Shift for large steps, without scrolling the page.

    Args:
        low: The bottom of the knob's range.
        high: The top of the knob's range, or above it: the slider clamps.
        step: The step of a notch.
        large_step: The step of a notch with Shift.

    Returns:
        A ref, made once for each knob, that listens to the wheel of its root.
    """

    def wheel(el: Expr) -> Callable[[], None]:
        def turn(event: Expr) -> None:
            js.do(event.prevent_default())
            js.do(
                controller.set_value(
                    numbers.step_by(
                        controller.get_value(),
                        {
                            # Chromium sends Shift+wheel as a horizontal scroll.
                            "direction": js.cond(
                                (event.delta_y < 0) | (event.delta_x < 0), 1, -1
                            ),
                            "size": js.cond(event.shift_key, "large", "step"),
                        },
                        {
                            "min": low,
                            "max": high,
                            "step": step,
                            "largeStep": large_step,
                        },
                    ),
                    reason="wheel",
                    event=event,
                )
            )

        listener = js.const("listener", turn)
        js.do(el.add_event_listener("wheel", listener, passive=False))
        return lambda: js.do(el.remove_event_listener("wheel", listener))

    return js.once(wheel)


def knob(
    param: str,
    *,
    aria_label: str,
    default: float,
    min: float = 0,
    max: float | rx.Var[int] = 100,
    step: float = 1,
    center: float | None = None,
    reset: float | None = None,
    scale: str = "ticks",
    wheel_step: float | None = None,
    class_name: str | None = None,
) -> rx.Component:
    """A knob that turns an engine param.

    Args:
        param: The param, as the engine names it.
        aria_label: The knob's accessible name.
        default: The param's value before the engine writes it.
        min: The bottom of its range.
        max: The top of its range.
        step: The step of a key.
        center: The value its arc is lit from, for a knob with a detent.
        reset: The value a double click sets: the center or the default otherwise.
        scale: "ticks", "spectrum", "arc" or "none".
        wheel_step: The step of a wheel notch: a fiftieth of the range by default.
        class_name: A class of the knob's root.

    Returns:
        The knob.
    """
    value = client(f"p_{param.replace('.', '_')}", default).value
    span = (max - min) if isinstance(max, (int, float)) else None
    large = span / 10 if span is not None else step
    reset_to = reset if reset is not None else center if center is not None else default

    def dial(state: Expr) -> rx.Component:
        v = state.value.to(float)
        if span is not None:
            at = (v - min) * (SWEEP / span)
        else:
            at = (v - min) * SWEEP / (rx.Var.create(max).to(float) - min)
        mid = 0 if center is None or span is None else (center - min) * SWEEP / span
        lit_start = rx.cond(at < mid, at, mid).to(float)
        lit_end = rx.cond(at < mid, mid, at).to(float)
        children = [
            rx.el.span(class_name="knob-scale"),
            rx.el.span(rx.el.span(class_name="knob-cap"), class_name="knob-body"),
        ]
        if scale == "spectrum":
            children.append(rx.el.span(class_name="knob-marker"))
        return rx.fragment(
            rx.el.span(
                *children,
                class_name="knob-face",
                aria_hidden="true",
                style={
                    "--knob-angle": (at - SWEEP / 2).to_string() + "deg",
                    "--lit-start": lit_start.to_string() + "deg",
                    "--lit-end": lit_end.to_string() + "deg",
                },
            ),
            # Twice as tall as the track, the thumb covers the knob wherever
            # the value puts it: a press anywhere drags from where it lands.
            parts.thumb(
                parts.thumb_input(aria_label=aria_label), class_name="knob-thumb"
            ),
        )

    return parts.root(
        parts.control(
            parts.track(dial, class_name="knob-track"),
            class_name="knob",
            custom_attrs={"data-scale": scale},
        ),
        class_name=" ".join(filter(None, ["knob-root", class_name])),
        custom_attrs={
            "ref": wheel_ref(
                min,
                max if span is not None else 1e9,
                wheel_step or (span / 50 if span else step),
                large,
            ),
            "data-param": param,
        },
        controller=controller,
        orientation="vertical",
        min=min,
        max=max,
        step=step,
        large_step=large,
        value=value,
        on_value_change=engine("set", param),
        on_value_commit=lambda committed: DJState.commit(param, committed),
        on_double_click=[
            engine("set", param, reset_to),
            DJState.commit(param, reset_to),
        ],
    )
