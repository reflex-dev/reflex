"""Drive the DJ controller in Chromium: load, play, turn, fade and cue.

The app is built for production and served by ``AppHarnessProd``, or, with
``DJ_URL`` set, a running instance is used instead. The audio graph is read
through the engine's read-only debug hook, ``window.__dj.state()``.

Run from the repository root::

    uv run pytest showcase/dj/tests --browser chromium
"""

from __future__ import annotations

import math
import os
from collections.abc import Generator
from pathlib import Path

import pytest
from playwright.sync_api import ConsoleMessage, Page, expect
from reflex.testing import AppHarnessProd

APP_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def dj_url() -> Generator[str, None, None]:
    """The URL of the controller.

    Yields:
        The frontend URL.
    """
    if url := os.environ.get("DJ_URL"):
        yield url
        return
    with AppHarnessProd.create(root=APP_ROOT, app_name="dj") as harness:
        assert harness.frontend_url is not None
        yield harness.frontend_url


@pytest.fixture
def console(page: Page) -> Generator[list[str], None, None]:
    """Collect the errors and warnings the page logs; none are allowed.

    Args:
        page: The page.

    Yields:
        The messages, as they come.
    """
    messages: list[str] = []

    def keep(message: ConsoleMessage):
        if message.type in ("error", "warning"):
            messages.append(
                f"{message.type}: {message.text} {message.location.get('url', '')}"
            )

    page.on("console", keep)
    page.on("pageerror", lambda error: messages.append(f"pageerror: {error}"))
    yield messages
    assert messages == []


def state(page: Page) -> dict:
    """Read the engine's state through its debug hook.

    Args:
        page: The page.

    Returns:
        The decks, the params and the audio graph.
    """
    return page.evaluate("window.__dj.state()")


def open_controller(page: Page, url: str):
    """Open the controller and wait for both decks to load their tracks.

    Args:
        page: The page.
        url: The controller's URL.
    """
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(url)
    page.wait_for_function(
        "window.__dj && window.__dj.state().decks.every(d => d.loaded)"
    )


def wait_for(page: Page, expression: str, arg: object = None):
    """Wait until a javascript expression of the engine's state holds.

    Args:
        page: The page.
        expression: A function of the state, as javascript.
        arg: An argument it takes.
    """
    page.wait_for_function(
        f"(arg) => ({expression})(window.__dj.state(), arg)", arg=arg
    )


def eq_db(value: float) -> float:
    """The gain the engine gives an EQ knob, in dB.

    Args:
        value: The knob, 0 to 100.

    Returns:
        The gain.
    """
    return (value - 50) / 50 * 6 if value >= 50 else (50 - value) / 50 * -26


def test_load_a_track_to_each_deck_and_play(
    page: Page, dj_url: str, console: list[str]
):
    """Load a track by its row's button and one by the keyboard, then play deck A."""
    open_controller(page, dj_url)
    page.get_by_role("button", name="Load Low Tide Run to deck A").click()
    # Pressing a row's button selects the row too: browse up from it to the first.
    page.keyboard.press("ArrowUp")
    page.keyboard.press("ArrowUp")
    expect(page.locator(".library-list li[data-selected]")).to_have_attribute(
        "data-track-id", "synth:copper-lines"
    )
    page.keyboard.press("]")
    wait_for(
        page,
        "s => s.decks[0].track === 'synth:low-tide' && s.decks[1].track === 'synth:copper-lines'",
    )
    wait_for(page, "s => s.decks.every(d => d.loaded)")
    expect(
        page.get_by_label("Deck 1 display").locator(".display-title strong")
    ).to_have_text("Low Tide Run")
    expect(
        page.get_by_label("Deck 2 display").locator(".display-title strong")
    ).to_have_text("Copper Lines")
    expect(
        page.get_by_label("Deck 1 display").locator(".display-bpm strong")
    ).to_have_text("98.0")

    page.keyboard.press("q")
    wait_for(page, "s => s.decks[0].playing && s.decks[0].position > 0.5")
    expect(page.get_by_role("button", name="Deck 1 play or pause")).to_have_attribute(
        "aria-pressed", "true"
    )
    first = state(page)["decks"][0]["position"]
    page.wait_for_timeout(1000)
    second = state(page)["decks"][0]
    assert second["position"] - first > 0.8
    assert state(page)["context"] == "running"

    # Paused, the display shows exactly where the deck stopped.
    page.keyboard.press("q")
    wait_for(page, "s => !s.decks[0].playing")
    page.wait_for_timeout(400)
    position = state(page)["decks"][0]["position"]
    minutes, seconds = divmod(position, 60)
    expect(
        page.get_by_label("Deck 1 display").locator(".display-time").first
    ).to_have_text(f"{int(minutes)}:{seconds:04.1f}")
    assert state(page)["decks"][1]["playing"] is False


def test_knob_and_crossfader_by_keyboard_and_drag(
    page: Page, dj_url: str, console: list[str]
):
    """A knob and the crossfader move by key and by drag, and the audio graph follows."""
    open_controller(page, dj_url)
    page.mouse.click(720, 5)
    high = page.get_by_role("slider", name="Channel 1 high")
    face = page.locator('[data-param="1.hi"] .knob')

    def expect_high(value: int):
        expect(high).to_have_value(str(value))
        assert state(page)["params"]["1.hi"] == value
        wait_for(
            page,
            "(s, db) => Math.abs(s.decks[0].graph.highDb - db) < 0.05",
            eq_db(value),
        )

    high.focus()
    page.keyboard.press("ArrowDown")
    page.keyboard.press("PageDown")
    expect_high(39)

    box = face.bounding_box()
    assert box is not None
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x, y - 60, steps=6)
    page.mouse.up()
    # 200px is the whole sweep: 60px up turns it 30 of 100.
    expect_high(69)

    # A wheel notch is a fiftieth of the range, 2; UI SDK's steps first move a
    # value off their grid onto it, so 69 goes to 70. With Shift, a tenth.
    page.mouse.move(x, y)
    page.mouse.wheel(0, -100)
    expect_high(70)
    page.mouse.wheel(0, -100)
    expect_high(72)
    page.keyboard.down("Shift")
    page.mouse.wheel(0, 100)
    page.keyboard.up("Shift")
    expect_high(62)
    # The wheel steps commit nothing on their own: the engine reports them once they settle.
    page.wait_for_timeout(800)

    # A double click puts it back to the center.
    face.dblclick()
    expect_high(50)

    crossfader = page.get_by_role("slider", name="Crossfader")
    page.mouse.click(720, 5)
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Shift+ArrowRight")
    expect(crossfader).to_have_value("75")
    assert state(page)["params"]["xfader"] == 75
    gain_a = math.cos(0.25 * math.pi)
    wait_for(
        page,
        "(s, g) => Math.abs(s.decks[0].graph.crossfaderGain - g) < 0.01 && s.decks[1].graph.crossfaderGain === 1",
        gain_a,
    )

    thumb = page.locator(".crossfader [data-slot='slider-thumb']")
    box = thumb.bounding_box()
    assert box is not None
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(box["x"] - 400, box["y"] + box["height"] / 2, steps=8)
    page.mouse.up()
    expect(crossfader).to_have_value("0")
    assert state(page)["params"]["xfader"] == 0
    wait_for(
        page,
        "s => s.decks[0].graph.crossfaderGain === 1 && Math.abs(s.decks[1].graph.crossfaderGain) < 0.01",
    )


def test_hot_cue_shortcut_jumps_back(page: Page, dj_url: str, console: list[str]):
    """Pad 1's key sets a hot cue, and pressing it again jumps back to it."""
    open_controller(page, dj_url)
    page.mouse.click(720, 5)
    page.keyboard.press("q")
    wait_for(page, "s => s.decks[0].position > 1")
    page.keyboard.press("1")
    wait_for(page, "s => s.decks[0].hotCues[0] !== null")
    cue = state(page)["decks"][0]["hotCues"][0]
    expect(page.get_by_role("button", name="Deck 1 pad 1")).to_have_attribute(
        "data-lit", ""
    )

    wait_for(page, "(s, cue) => s.decks[0].position > cue + 1.5", cue)
    page.keyboard.press("1")
    after = state(page)["decks"][0]
    assert after["playing"] is True
    assert 0 <= after["position"] - cue < 0.25


def test_refused_toggles_show_the_real_state_at_once(
    page: Page, dj_url: str, console: list[str]
):
    """Shift+SYNC and Shift+KEY LOCK refuse what the toggle asks: it shows the truth at once."""
    open_controller(page, dj_url)
    sync = page.get_by_role("button", name="Deck 2 sync")
    key_lock = page.get_by_role("button", name="Deck 1 key lock")

    page.keyboard.down("Shift")
    sync.click()
    # Shift turns sync off: the toggle asked for on, and stays off.
    expect(sync).to_have_attribute("aria-pressed", "false", timeout=300)
    key_lock.click()
    # Shift changes the tempo range instead: key lock stays off.
    expect(key_lock).to_have_attribute("aria-pressed", "false", timeout=300)
    page.keyboard.up("Shift")
    after = state(page)["decks"]
    assert after[1]["synced"] is False
    assert after[0]["keylock"] is False
    assert after[0]["range"] == 16
    expect(
        page.get_by_label("Deck 1 display").locator(".display-pill em")
    ).to_have_text("±16")

    sync.click()
    expect(sync).to_have_attribute("aria-pressed", "true")
    assert state(page)["decks"][1]["synced"] is True
    page.keyboard.down("Shift")
    sync.click()
    expect(sync).to_have_attribute("aria-pressed", "false", timeout=300)
    page.keyboard.up("Shift")
    assert state(page)["decks"][1]["synced"] is False
