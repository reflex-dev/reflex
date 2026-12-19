"""The controls of the color mode: the icon, the button in each corner, the switch."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import reflex as rx
from ui_parity.contract import NO_JAVASCRIPT, SERVER, Contract, Run
from ui_parity.hydration import IS_HYDRATED
from ui_parity.matrix import ACTIVE, DARK, FOCUS_VISIBLE, HOVER, LIGHT, Matrix
from ui_parity.samples import wait_for_value

KINDS = ["button", "switch", "icon"]
POSITIONS = ["top-left", "top-right", "bottom-left", "bottom-right"]
STATES = ["rest", HOVER, FOCUS_VISIBLE, ACTIVE]


def _control(namespace: Any, props: Mapping[str, Any]) -> Any:
    """Create a control of the color mode.

    Args:
        namespace: ``rx`` or ``rx.ui``.
        props: The props of the cell. ``kind`` names the control; a button
            with a ``position`` is fixed to a corner of a box that fills the
            frame, which is the box a fixed element is placed in.

    Returns:
        The control.
    """
    props = dict(props)
    control = getattr(namespace.color_mode, props.pop("kind"))(**props)
    if "position" not in props:
        return control
    return rx.el.div(control, style={"transform": "translateZ(0)", "height": "100%"})


MATRIX = Matrix(
    component="color_mode",
    render=_control,
    base={"kind": "button"},
    cross={"kind": KINDS, "appearance": [LIGHT, DARK]},
    sweep={
        "position": POSITIONS,
        "allow_system": [True],
        "size": ["1", "3", "4"],
        "variant": ["soft", "outline"],
        "viewport": [520],
    },
    groups=[
        {"kind": ["button", "switch"], "state": STATES, "appearance": [LIGHT, DARK]},
        {"position": POSITIONS, "appearance": [DARK]},
        {"position": ["bottom-right"], "state": STATES},
        # A press on the button of a menu opens the menu: not a state at rest.
        {"allow_system": [True], "state": ["rest", HOVER, FOCUS_VISIBLE]},
        {"kind": ["switch"], "size": ["1", "3"]},
    ],
    stage=(140, 120),
    # The control is the first button or input, or the icon alone.
    target=("button, svg", "button, input, svg"),
    parts={"icon": "button svg"},
    # At a threshold of zero 32 of the 40 cells are equal pixel for pixel. The
    # 8 others differ on at most 3 of 2304 pixels at the edges of the sun,
    # anti-aliased by where it is on the page: the cell of the soft variant,
    # which looks the same, has the pixels of the rx.ui button of the base
    # cell in its Radix frame, and those of the Radix one in its rx.ui frame.
    # At the default threshold 7 cells differ, by one pixel of 2304.
    tolerance=0.0005,
)

CONTRACT = Contract(
    component="color_mode",
    render=lambda namespace: namespace.box(
        namespace.color_mode.button(id="button", position="bottom-right"),
        namespace.color_mode.switch(id="switch"),
        namespace.color_mode.button(id="menu", allow_system=True),
        namespace.box(namespace.color_mode.icon(), id="icon"),
    ),
)


def _mode(run: Run) -> str:
    """Read the color mode the page shows.

    Args:
        run: The step's run.

    Returns:
        ``light`` or ``dark``: the class of the root element.
    """
    return run.page.evaluate(
        "['light', 'dark'].find((mode) => "
        "document.documentElement.classList.contains(mode))"
    )


def _icon(run: Run, element: str) -> str:
    """Name the icon an element shows.

    Args:
        run: The step's run.
        element: The id of the element.

    Returns:
        The icon's name in its Lucide class, ``sun`` or ``moon``.
    """
    return run.page.evaluate(
        f"""[...document.querySelector('#{element} svg').classList]
            .find((name) => name.startsWith('lucide-') && name !== 'lucide-icon')
            .slice('lucide-'.length)"""
    )


@CONTRACT.step("is a button and a switch in the server render", on=SERVER)
def _server_render(run: Run) -> None:
    assert run.server.element("button").tag == "button"
    assert run.server.element("menu").tag == "button"
    assert run.server.element("switch").attributes["role"] == "switch"


@CONTRACT.step("shows the controls with JavaScript disabled", on=NO_JAVASCRIPT)
def _without_javascript(run: Run) -> None:
    for element in ("button", "switch", "menu"):
        assert run.page.locator(f"#{element}").is_visible()
    assert run.page.locator("#icon svg").is_visible()


@CONTRACT.step("the button is fixed in its corner, 2rem from its edges")
def _corner(run: Run) -> None:
    placed = run.page.locator("#button").evaluate(
        """(button) => {
            const style = getComputedStyle(button);
            const box = button.getBoundingClientRect();
            return [style.position, style.zIndex, innerWidth - box.right,
                    innerHeight - box.bottom];
        }"""
    )
    assert placed == ["fixed", "20", 32, 32]


@CONTRACT.step("the button toggles the mode, and the mode survives a reload")
def _toggle(run: Run) -> None:
    assert (_mode(run), _icon(run, "button"), _icon(run, "icon")) == (
        "light",
        "sun",
        "sun",
    )
    assert not run.page.locator("#switch").is_checked()
    run.page.locator("#button").click()
    wait_for_value(
        run.page, "document.documentElement.classList.contains('dark')", True
    )
    assert (_icon(run, "button"), _icon(run, "icon")) == ("moon", "moon")
    assert run.page.locator("#switch").is_checked()
    run.page.reload()
    run.page.wait_for_function(IS_HYDRATED)
    assert (_mode(run), _icon(run, "button")) == ("dark", "moon")
    assert run.page.locator("#switch").is_checked()
    run.page.locator("#button").click()
    wait_for_value(
        run.page, "document.documentElement.classList.contains('light')", True
    )


@CONTRACT.step("the switch toggles the mode, with the keyboard too")
def _switch(run: Run) -> None:
    switch = run.page.locator("#switch")
    switch.focus()
    run.page.keyboard.press("Space")
    wait_for_value(
        run.page, "document.documentElement.classList.contains('dark')", True
    )
    assert switch.is_checked()
    run.page.keyboard.press("Space")
    wait_for_value(
        run.page, "document.documentElement.classList.contains('light')", True
    )
    assert not switch.is_checked()


# The items of a menu that are shown.
_ITEMS_SHOWN = (
    "[...document.querySelectorAll('[role=menuitem]')]"
    ".filter((item) => item.checkVisibility()).length"
)


@CONTRACT.step("a button that allows the system mode chooses it from a menu")
def _system(run: Run) -> None:
    menu = run.page.locator("#menu")
    menu.click()
    items = run.page.get_by_role("menuitem")
    wait_for_value(run.page, _ITEMS_SHOWN, 3)
    assert items.all_inner_texts() == ["Light", "Dark", "System"]
    run.page.get_by_role("menuitem", name="Dark").click()
    wait_for_value(
        run.page, "document.documentElement.classList.contains('dark')", True
    )
    # The menu has closed, and Radix lets the page be pressed again.
    wait_for_value(run.page, _ITEMS_SHOWN, 0)
    wait_for_value(run.page, "getComputedStyle(document.body).pointerEvents", "auto")
    menu.click()
    wait_for_value(run.page, _ITEMS_SHOWN, 3)
    run.page.get_by_role("menuitem", name="System").click()
    wait_for_value(run.page, "localStorage.getItem('theme')", "system")
    # The context of the run prefers light.
    wait_for_value(
        run.page, "document.documentElement.classList.contains('light')", True
    )
