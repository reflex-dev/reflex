"""The context menu: at the pointer and for the keyboard, in each size and look, with checkbox items."""

from __future__ import annotations

import contextlib
from collections.abc import Mapping
from typing import Any

from playwright.sync_api import Locator, Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

import reflex as rx
from ui_parity.components.dropdown_menu import PARTS, SHOWN, close_menu
from ui_parity.contract import NO_JAVASCRIPT, SERVER, Contract, Run
from ui_parity.look import Point, State
from ui_parity.matrix import DARK, LIGHT, Matrix, in_page
from ui_parity.samples import wait_for_text, wait_for_value

SIZES = ["1", "2"]
VARIANTS = ["solid", "soft"]
OPEN = "open"
KEYS = "keys"
# What the area matches while its menu is open.
KEYS_STATE = ":is([data-state='open'], [data-open])"
SUB = "sub"
_RADIX = ".rt-BaseMenuContent:not(.rt-BaseMenuSubContent)"
_UI = "[role=menu]:popover-open:not([role=menu] *)"


def _area(namespace: Any, props: Mapping[str, Any]) -> Any:
    """Create an area with a context menu.

    Args:
        namespace: ``rx`` or ``rx.ui``.
        props: The props of the content. ``checks`` asks for checkbox items,
            a label and a group, and ``themed`` for a theme of another
            accent and radius around the menu.

    Returns:
        The area, with room beside it for its menu.
    """
    props = dict(props)
    menu = namespace.context_menu
    checks, themed = props.pop("checks", False), props.pop("themed", False)
    extra = (
        [
            menu.separator(),
            menu.label("View"),
            menu.group(
                menu.checkbox("Show grid", checked=True, shortcut="⌘ G"),
                menu.checkbox("Show rulers"),
            ),
        ]
        if checks
        else []
    )
    shown = menu.root(
        menu.trigger(
            rx.el.div(
                "Right-click here",
                tab_index=0,
                style={
                    "width": "200px",
                    "height": "100px",
                    "border": "1px dashed gray",
                },
            )
        ),
        menu.content(
            menu.item("Copy", shortcut="⌘ C"),
            menu.item("Paste", shortcut="⌘ V", disabled=True),
            menu.sub(
                menu.sub_trigger("Share"),
                menu.sub_content(menu.item("Email"), menu.item("Messages")),
            ),
            *extra,
            menu.separator(),
            menu.item("Delete", color_scheme="red"),
            **props,
        ),
    )
    if themed:
        shown = namespace.theme(shown, accent_color="ruby", radius="full")
    return rx.el.div(shown, style={"padding": "60px 0 0 60px"})


def _wait(page: Page, count: int) -> None:
    """Wait until a number of menus are shown.

    Args:
        page: The page.
        count: How many.
    """
    wait_for_value(page, f"document.querySelectorAll('{SHOWN}').length", count)


def _right_click(page: Page, target: Locator, point: Point) -> None:
    """Open the context menu with a right click near the corner of its area.

    Args:
        page: The page.
        target: The area.
        point: The middle of the area.
    """
    page.mouse.click(point[0] - 80, point[1] - 30, button="right")
    _wait(page, 1)
    page.mouse.move(1, 1)


def open_from_keyboard(page: Page, area: Locator) -> None:
    """Ask for the context menu of a focused area from the keyboard.

    Shift+F10 asks for it, and so does the context-menu key. The keys
    Playwright presses in Firefox and WebKit send no ``contextmenu``, so where
    neither opens a menu the area is sent the ``contextmenu`` a browser sends
    for them: of the main button, as from no pointer, at its middle.

    Args:
        page: The page.
        area: The area.
    """
    area.focus()
    shown = f"document.querySelectorAll('{SHOWN}').length > 0"
    for key in ("Shift+F10", "ContextMenu"):
        page.keyboard.press(key)
        try:
            # Long enough for a page under load to open the menu: another
            # key would ask for another one.
            page.wait_for_function(shown, timeout=2000)
        except PlaywrightTimeoutError:
            continue
        return
    box = area.bounding_box()
    assert box is not None
    area.dispatch_event(
        "contextmenu",
        {
            "clientX": box["x"] + box["width"] / 2,
            "clientY": box["y"] + box["height"] / 2,
        },
    )


def _keys(page: Page, target: Locator, point: Point) -> None:
    """Open the context menu from the keyboard, which highlights its first item.

    Args:
        page: The page.
        target: The area.
        point: The middle of the area.
    """
    # Nothing of the menu is under the pointer the cell before left.
    page.mouse.move(1, 1)
    open_from_keyboard(page, target)
    _wait(page, 1)
    wait_for_value(page, "document.activeElement.textContent.startsWith('Copy')", True)
    # The area says it is open by the time the capture reads it: where it
    # does not, the capture says which system did not.
    with contextlib.suppress(PlaywrightTimeoutError):
        target.and_(page.locator(KEYS_STATE)).wait_for(timeout=5000)


def _open_sub(page: Page, target: Locator, point: Point) -> None:
    """Open the context menu, and its sub-menu under the pointer.

    Args:
        page: The page.
        target: The area.
        point: The middle of the area.
    """
    _right_click(page, target, point)
    page.get_by_role("menuitem", name="Share").hover()
    _wait(page, 2)


MATRIX = Matrix(
    component="context_menu",
    render=_area,
    sweep={
        "size": SIZES,
        "variant": VARIANTS,
        "high_contrast": [True],
        "checks": [True],
        "appearance": [DARK],
        "state": [OPEN, KEYS, SUB],
    },
    groups=[
        {"size": SIZES, "variant": VARIANTS, "state": [OPEN, KEYS, SUB]},
        {"checks": [True], "size": SIZES, "state": [OPEN, KEYS]},
        {"variant": VARIANTS, "high_contrast": [True], "state": [KEYS]},
        {"variant": VARIANTS, "state": [KEYS, SUB], "appearance": [LIGHT, DARK]},
        {"themed": [True], "state": [KEYS], "appearance": [LIGHT, DARK]},
    ],
    stage=(560, 420),
    crop="stage",
    target="div[tabindex]",
    parts={
        **{name: PARTS[name] for name in ("content", "viewport", "separator", "sub")},
        "item": (
            in_page(f"{_RADIX} .rt-BaseMenuItem"),
            f"{_UI} > div > div > [role=menuitem]",
        ),
        "highlighted": PARTS["highlighted"],
        "label": (
            in_page(f"{_RADIX} .rt-BaseMenuLabel"),
            f"{_UI} > div > div > div:not([role])",
        ),
        "checked": (
            in_page(f"{_RADIX} [role=menuitemcheckbox][aria-checked=true]"),
            f"{_UI} [role=menuitemcheckbox][aria-checked=true]",
        ),
        "indicator": (
            in_page(f"{_RADIX} .rt-BaseMenuItemIndicator"),
            f"{_UI} [role=menuitemcheckbox][aria-checked=true] > span",
        ),
    },
    states={
        OPEN: State(enter=_right_click, leave=close_menu, matches=KEYS_STATE),
        KEYS: State(enter=_keys, leave=close_menu, matches=KEYS_STATE),
        SUB: State(enter=_open_sub, leave=close_menu, matches=KEYS_STATE),
    },
    # Not held to a threshold of zero. At zero 18 of the 39 cells are equal
    # pixel for pixel. In the 9 with a sub-menu open, the shadows of the two
    # menus, which overlap, are composited in another order than in Radix:
    # 6,200 to 10,800 pixels of 235,200 differ by 1 or 2 steps of a channel.
    # The translucent highlight of the soft variant differs by 1 step over
    # some 60 pixels, and 1 or 2 pixels of others by 1. At the default
    # threshold all but 8 cells are equal, and those differ by 1 pixel of
    # 235,200, 3 or 4 steps apart: the dashed border of the area under the
    # menu, or an edge of a letter, which the browser draws by where they are.
    tolerance=0.00001,
)


class ContextMenuState(rx.State):
    """What the context menus of the contract say."""

    seen: rx.Field[list[str]] = rx.field(default_factory=list)
    grid: rx.Field[bool] = rx.field(True)

    @rx.event
    def see(self, what: str):
        """Keep what happened to a menu.

        Args:
            what: The event.
        """
        self.seen.append(what)

    @rx.event
    def see_open(self, value: bool):
        """Keep whether a menu opened or closed.

        Args:
            value: Whether it is open.
        """
        self.seen.append("open" if value else "closed")

    @rx.event
    def set_grid(self, value: bool):
        """Follow the checkbox item bound to state.

        Args:
            value: Whether it is checked.
        """
        self.grid = value
        self.seen.append(f"grid:{value}")


def _contract(namespace: Any) -> Any:
    """Create what the contract page shows.

    Args:
        namespace: ``rx`` or ``rx.ui``.

    Returns:
        An area with a context menu that says what happens to it, and one
        that is disabled.
    """
    menu = namespace.context_menu
    return rx.el.div(
        menu.root(
            menu.trigger(
                rx.el.div(
                    "Right-click here",
                    id="area",
                    tab_index=0,
                    style={"width": "300px", "height": "150px"},
                )
            ),
            menu.content(
                menu.item("Copy", on_select=ContextMenuState.see("copy"), id="copy"),
                menu.item("Paste", disabled=True, id="paste"),
                menu.checkbox(
                    "Show grid",
                    checked=ContextMenuState.grid,
                    on_change=ContextMenuState.set_grid,
                    id="grid",
                ),
                menu.checkbox("Show rulers", id="rulers"),
                menu.sub(
                    menu.sub_trigger("Share", id="share"),
                    menu.sub_content(menu.item("Email", id="email")),
                ),
                on_escape_key_down=ContextMenuState.see("escape"),
            ),
            on_open_change=ContextMenuState.see_open,
        ),
        menu.root(
            menu.trigger(
                rx.el.div("Not here", id="off", style={"width": "100px"}),
                disabled=True,
            ),
            menu.content(menu.item("Never", id="never")),
        ),
        rx.el.span(ContextMenuState.seen.to_string(), id="seen"),
        style={"padding": "40px"},
    )


CONTRACT = Contract(component="context_menu", render=_contract)

SHOWING = f"[...document.querySelectorAll('{SHOWN}')].map(menu => menu.querySelector('[role^=menuitem]').id)"


def _shown(run: Run, *first: str) -> None:
    """Wait until the menus shown are the ones expected.

    Args:
        run: The run, on a page.
        *first: The id of the first item of each.
    """
    wait_for_value(run.page, SHOWING, list(first))


def _focus(run: Run, item: str) -> None:
    """Wait until an element has the focus.

    Args:
        run: The run, on a page.
        item: Its id.
    """
    wait_for_value(run.page, "document.activeElement.id", item)


@CONTRACT.step("its area is in the server render", on=SERVER)
def _server_render(run: Run) -> None:
    area = run.server.element("area")
    assert (area.tag, area.text) == ("div", "Right-click here")


@CONTRACT.step(
    "shows the menu of the browser with JavaScript disabled", on=NO_JAVASCRIPT
)
def _without_javascript(run: Run) -> None:
    prevented = run.page.evaluate(
        "() => { const event = new MouseEvent('contextmenu', {bubbles: true, cancelable: true});"
        " return !document.getElementById('area').dispatchEvent(event); }"
    )
    assert prevented is False
    _shown(run)


@CONTRACT.step("opens at the pointer on a right click, and Escape closes it")
def _right(run: Run) -> None:
    page = run.page
    box = page.locator("#area").bounding_box()
    assert box is not None
    x, y = box["x"] + 40, box["y"] + 30
    page.mouse.click(x, y, button="right")
    _shown(run, "copy")
    menu = page.get_by_role("menu").bounding_box()
    assert menu is not None
    # Beside the pointer, its first item at the height of the pointer.
    assert abs(menu["x"] - x) <= 4
    assert abs(menu["y"] - y) <= 10
    page.keyboard.press("Escape")
    _shown(run)
    wait_for_text(page, "seen", '["open","escape","closed"]')


@CONTRACT.step("opens from the keyboard on its first item")
def _keyboard(run: Run) -> None:
    page = run.page
    open_from_keyboard(page, page.locator("#area"))
    _shown(run, "copy")
    _focus(run, "copy")
    page.keyboard.press("ArrowDown")
    _focus(run, "grid")


@CONTRACT.step(
    "a checkbox item says whether it is checked, and hands over the new state"
)
def _checkbox(run: Run) -> None:
    page = run.page
    checked = "document.getElementById('{}')?.getAttribute('aria-checked') ?? null"
    page.locator("#area").click(button="right")
    _shown(run, "copy")
    assert page.locator("#grid").get_attribute("role") == "menuitemcheckbox"
    wait_for_value(page, checked.format("grid"), "true")
    page.locator("#grid").click()
    _shown(run)
    wait_for_text(page, "seen", '["open","grid:False","closed"]')
    page.locator("#area").click(button="right")
    _shown(run, "copy")
    wait_for_value(page, checked.format("grid"), "false")
    wait_for_value(page, checked.format("rulers"), "false")


@CONTRACT.step("a choice says so and closes the menu")
def _choice(run: Run) -> None:
    page = run.page
    page.locator("#area").click(button="right")
    page.locator("#copy").click()
    _shown(run)
    wait_for_text(page, "seen", '["open","copy","closed"]')


@CONTRACT.step("the right arrow opens a sub-menu, and the left arrow closes it")
def _sub(run: Run) -> None:
    page = run.page
    open_from_keyboard(page, page.locator("#area"))
    _focus(run, "copy")
    page.keyboard.press("End")
    _focus(run, "share")
    page.keyboard.press("ArrowRight")
    _shown(run, "copy", "email")
    _focus(run, "email")
    page.keyboard.press("ArrowLeft")
    _shown(run, "copy")
    _focus(run, "share")


@CONTRACT.step("a disabled area keeps the menu of the browser")
def _disabled(run: Run) -> None:
    prevented = run.page.evaluate(
        "() => { const event = new MouseEvent('contextmenu', {bubbles: true, cancelable: true});"
        " return !document.getElementById('off').dispatchEvent(event); }"
    )
    assert prevented is False
    _shown(run)
