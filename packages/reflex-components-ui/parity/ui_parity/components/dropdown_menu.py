"""The dropdown menu: closed and open in each size and look, its sub-menus, and its keys."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from playwright.sync_api import Locator, Page

import reflex as rx
from ui_parity.contract import NO_JAVASCRIPT, SERVER, Contract, Run
from ui_parity.look import Point, State
from ui_parity.matrix import DARK, FOCUS_VISIBLE, HOVER, LIGHT, Matrix, in_page
from ui_parity.samples import wait_for_text, wait_for_value

SIZES = ["1", "2"]
VARIANTS = ["solid", "soft"]
SIDES = ["top", "right", "bottom", "left"]
ALIGNS = ["start", "center", "end"]
OPEN = "open"
KEYS = "keys"
SUB = "sub"
# The menus that are open, in either system: Radix renders them at the end
# of the page, rx.ui after what opens them.
SHOWN = ".rt-BaseMenuContent, [role=menu]:popover-open"
# The open menu and its parts, in each system.
_RADIX = ".rt-BaseMenuContent:not(.rt-BaseMenuSubContent)"
_UI = "[role=menu]:popover-open:not([role=menu] *)"
_RADIX_SUB = ".rt-BaseMenuSubContent"
_UI_SUB = "[role=menu] [role=menu]:popover-open"
PARTS = {
    "content": (in_page(_RADIX), _UI),
    "viewport": (in_page(f"{_RADIX} .rt-BaseMenuViewport"), f"{_UI} > div > div"),
    "item": (
        in_page(f"{_RADIX} .rt-BaseMenuItem"),
        f"{_UI} > div > div > [role=menuitem]",
    ),
    "shortcut": (
        in_page(f"{_RADIX} .rt-BaseMenuShortcut"),
        f"{_UI} [role=menuitem] > div",
    ),
    "separator": (in_page(f"{_RADIX} [role=separator]"), f"{_UI} [role=separator]"),
    "sub-trigger": (
        in_page(f"{_RADIX} .rt-BaseMenuSubTrigger"),
        f"{_UI} [aria-haspopup=menu]",
    ),
    "chevron": (
        in_page(f"{_RADIX} .rt-BaseMenuSubTriggerIcon"),
        f"{_UI} [aria-haspopup=menu] svg",
    ),
    "colored": (
        in_page(f"{_RADIX} .rt-BaseMenuItem[data-accent-color]"),
        f"{_UI} > div > div > [role=menuitem]:last-child",
    ),
    "disabled": (
        in_page(f"{_RADIX} .rt-BaseMenuItem[data-disabled]"),
        f"{_UI} [aria-disabled=true]",
    ),
    "highlighted": (
        in_page(f"{_RADIX} .rt-BaseMenuItem[data-highlighted]"),
        f"{_UI} [role^=menuitem]:focus",
    ),
    "sub": (in_page(_RADIX_SUB), _UI_SUB),
    "sub-item": (
        in_page(f"{_RADIX_SUB} .rt-BaseMenuItem"),
        f"{_UI_SUB} [role=menuitem]",
    ),
}


def items(namespace: Any, kind: Any, long: bool = False) -> list[Any]:
    """Create the items of a menu of the matrix.

    Args:
        namespace: ``rx`` or ``rx.ui``.
        kind: The namespace of the menu.
        long: Whether there are more than the viewport has room for.

    Returns:
        Items with shortcuts, a disabled one, a separator, a sub-menu, and
        one of its own color.
    """
    return [
        kind.item("Edit", shortcut="⌘ E"),
        kind.item("Duplicate", shortcut="⌘ D"),
        kind.item("Rename", disabled=True),
        kind.separator(),
        kind.sub(
            kind.sub_trigger("More"),
            kind.sub_content(
                kind.item("Move to project"),
                kind.item("Move to folder"),
                kind.separator(),
                kind.item("Advanced options"),
            ),
        ),
        *(kind.item(f"Item {number}") for number in range(1, 30 if long else 1)),
        kind.separator(),
        kind.item("Delete", shortcut="⌘ ⌫", color_scheme="red"),
    ]


def _menu(namespace: Any, props: Mapping[str, Any]) -> Any:
    """Create a dropdown menu and the button that opens it.

    Args:
        namespace: ``rx`` or ``rx.ui``.
        props: The props of the content. ``long`` asks for more items than
            the page has room for, and ``themed`` for a theme of another
            accent and radius around the menu.

    Returns:
        The menu, with room around its trigger for it to open on any side.
    """
    props = dict(props)
    menu = namespace.dropdown_menu
    long, themed = props.pop("long", False), props.pop("themed", False)
    shown = menu.root(
        menu.trigger(namespace.button("Options", variant="soft", width="100px")),
        menu.content(*items(namespace, menu, long), **props),
    )
    if themed:
        shown = namespace.theme(shown, accent_color="ruby", radius="full")
    return rx.el.div(shown, style={"padding": "260px 0 0 260px"})


def _wait(page: Page, count: int) -> None:
    """Wait until a number of menus are shown.

    Args:
        page: The page.
        count: How many.
    """
    wait_for_value(page, f"document.querySelectorAll('{SHOWN}').length", count)


# Whether each menu of Radix whose items overflow it shows its scrollbar:
# Radix adds it, and the room Radix Themes leaves for it, once it has measured
# the items, after the menu has opened.
_SCROLLBAR_SHOWN = (
    "[...document.querySelectorAll('.rt-BaseMenuContent')].every(menu => {"
    " const viewport = menu.querySelector('.rt-ScrollAreaViewport');"
    " return !viewport || viewport.scrollHeight <= viewport.clientHeight"
    " || !!menu.querySelector(\".rt-ScrollAreaScrollbar[data-orientation='vertical']\"); })"
)


def open_menu(page: Page, target: Locator, point: Point) -> None:
    """Open a menu from its trigger, and wait for it.

    Args:
        page: The page.
        target: The trigger.
        point: The middle of the trigger.
    """
    target.click()
    _wait(page, 1)
    wait_for_value(page, _SCROLLBAR_SHOWN, True)
    # The pointer is not left on the trigger.
    page.mouse.move(1, 1)


def _open_keys(page: Page, target: Locator, point: Point) -> None:
    """Open a menu with the down arrow, which highlights its first item.

    Args:
        page: The page.
        target: The trigger.
        point: The middle of the trigger.
    """
    target.focus()
    page.keyboard.press("ArrowDown")
    _wait(page, 1)
    wait_for_value(page, "document.activeElement.textContent.startsWith('Edit')", True)


def _open_sub(page: Page, target: Locator, point: Point) -> None:
    """Open a menu, and its sub-menu under the pointer.

    Args:
        page: The page.
        target: The trigger.
        point: The middle of the trigger.
    """
    open_menu(page, target, point)
    page.get_by_role("menuitem", name="More").hover()
    _wait(page, 2)


# Waits, at most a second, until the focus is back on the trigger: it is
# there after Escape unless nothing in the menu had it.
_FOCUS_RETURNED = """trigger => new Promise(resolve => {
    const started = performance.now();
    const check = () => document.activeElement === trigger
        || performance.now() - started > 1000
        ? resolve() : requestAnimationFrame(check);
    check();
})"""


def close_menu(page: Page, target: Locator, point: Point) -> None:
    """Close every open menu, and take the focus off whatever has it.

    Args:
        page: The page.
        target: The trigger.
        point: The middle of the trigger.
    """
    page.mouse.move(1, 1)
    # Radix closes every menu on Escape, rx.ui the topmost one.
    for _ in range(page.evaluate(f"document.querySelectorAll('{SHOWN}').length")):
        page.keyboard.press("Escape")
    _wait(page, 0)
    # Radix and UI SDK give the focus back to the trigger once the menu has
    # closed, which may be a task after it is gone: blurring before would
    # leave the focus to come back during the next cell.
    target.evaluate(_FOCUS_RETURNED)
    page.evaluate("document.activeElement.blur()")


# Where the page, the trigger and the first menu shown are, which a failing
# cell reports: what moves a menu, or the page, shows in the log.
_WHERE = f"""trigger => {{
    const rect = element => {{
        if (!element) return null;
        const box = element.getBoundingClientRect();
        return [box.x, box.y, box.width, box.height];
    }};
    const inline = element => element && {{
        position: element.style.position, inset: element.style.inset,
        top: element.style.top, left: element.style.left,
        transform: element.style.transform,
    }};
    const root = element => {{
        const style = getComputedStyle(element);
        return {{
            overflow: style.overflow, paddingRight: style.paddingRight,
            marginRight: style.marginRight, scrollbarGutter: style.scrollbarGutter,
            style: element.getAttribute('style'),
        }};
    }};
    const menu = document.querySelector("{SHOWN}");
    const focused = document.activeElement;
    return JSON.stringify({{
        focused: focused && [
            focused.tagName, focused.id, focused.textContent.slice(0, 40),
            focused === trigger,
        ],
        trigger: [
            trigger.getAttribute('aria-expanded'), trigger.dataset.state ?? null,
            trigger.hasAttribute('data-open'),
        ],
        shown: document.querySelectorAll("{SHOWN}").length,
        scroll: [window.scrollX, window.scrollY],
        inner: [window.innerWidth, window.innerHeight],
        scrollHeight: document.scrollingElement.scrollHeight,
        devicePixelRatio: window.devicePixelRatio,
        triggerBox: rect(trigger),
        menu: rect(menu),
        side: menu?.dataset.side ?? null,
        align: menu?.dataset.align ?? null,
        menuStyle: inline(menu),
        wrapperStyle: inline(menu?.parentElement),
        html: root(document.documentElement),
        body: root(document.body),
    }});
}}"""


def _where(page: Page, target: Locator) -> str:
    """Say where the page, the trigger and the menu are.

    Args:
        page: The page.
        target: The trigger.

    Returns:
        The positions and the styles that move them, as JSON.
    """
    return target.evaluate(_WHERE)


_OPEN_MATCHES = ":is([data-state='open'], [data-open])"

OPENED = State(
    enter=open_menu, leave=close_menu, matches=_OPEN_MATCHES, describe=_where
)

MATRIX = Matrix(
    component="dropdown_menu",
    render=_menu,
    sweep={
        "size": SIZES,
        "variant": VARIANTS,
        "high_contrast": [True],
        "appearance": [DARK],
        "state": [HOVER, FOCUS_VISIBLE, OPEN, KEYS, SUB],
    },
    groups=[
        {"size": SIZES, "variant": VARIANTS, "state": [OPEN, KEYS, SUB]},
        {"variant": VARIANTS, "high_contrast": [True], "state": [KEYS, SUB]},
        {"color_scheme": ["ruby", "gray"], "state": [KEYS]},
        {"variant": VARIANTS, "state": [KEYS, SUB], "appearance": [LIGHT, DARK]},
        {"side": SIDES, "align": ALIGNS, "state": [OPEN]},
        {"side": SIDES, "side_offset": [0, 12], "state": [OPEN]},
        {"themed": [True], "state": [KEYS], "appearance": [LIGHT, DARK]},
        {"long": [True], "state": [OPEN]},
    ],
    stage=(720, 620),
    crop="stage",
    target="button",
    parts=PARTS,
    states={
        OPEN: OPENED,
        KEYS: State(
            enter=_open_keys, leave=close_menu, matches=_OPEN_MATCHES, describe=_where
        ),
        SUB: State(
            enter=_open_sub, leave=close_menu, matches=_OPEN_MATCHES, describe=_where
        ),
    },
    # Not held to a threshold of zero. At zero 49 of the 61 cells are equal
    # pixel for pixel. In the 11 with a sub-menu open, the shadows of the
    # two menus, which overlap, are composited in another order than in
    # Radix: 6,300 to 9,000 pixels of 446,400 differ by 1 or 2 steps of a
    # channel. At the default threshold they are equal. The long menu
    # differs by its scrollbar, which the allowlist explains.
    tolerance=0,
)


class MenuState(rx.State):
    """What the menus of the contract are bound to."""

    shown: rx.Field[bool] = rx.field(False)
    seen: rx.Field[list[str]] = rx.field(default_factory=list)

    @rx.event
    def set_shown(self, value: bool):
        """Follow the bound menu.

        Args:
            value: Whether it is open.
        """
        self.shown = value

    @rx.event
    def see_open(self, value: bool):
        """Keep whether a menu opened or closed.

        Args:
            value: Whether it is open.
        """
        self.seen.append("open" if value else "closed")

    @rx.event
    def see(self, what: str):
        """Keep what happened to a menu.

        Args:
            what: The event.
        """
        self.seen.append(what)

    @rx.event
    def close(self):
        """Close the bound menu from the backend."""
        self.shown = False


def _contract(namespace: Any) -> Any:
    """Create what the contract page shows.

    Args:
        namespace: ``rx`` or ``rx.ui``.

    Returns:
        A menu that says what happens to it, one bound to state, one in a
        dialog, and one in a dark theme.
    """
    menu, dialog, button = namespace.dropdown_menu, namespace.dialog, namespace.button
    return namespace.flex(
        menu.root(
            menu.trigger(button("Options", id="options")),
            menu.content(
                menu.item("Edit", on_select=MenuState.see("edit"), id="edit"),
                menu.item("Duplicate", id="duplicate"),
                menu.item("Delete", disabled=True, id="delete"),
                menu.item("Archive", id="archive"),
                menu.sub(
                    menu.sub_trigger("More", id="more"),
                    menu.sub_content(
                        menu.item("Move", on_select=MenuState.see("move"), id="move"),
                        menu.item("Copy", id="copy"),
                    ),
                ),
                menu.item("Share", id="share"),
                on_escape_key_down=MenuState.see("escape"),
                on_pointer_down_outside=MenuState.see("outside"),
                on_close_auto_focus=MenuState.see("close-focus"),
            ),
            on_open_change=MenuState.see_open,
        ),
        menu.root(
            menu.trigger(button("Bound", id="bound")),
            menu.content(
                menu.item(
                    "Close from the backend", on_select=MenuState.close, id="backend"
                ),
                id="bound-menu",
            ),
            open=MenuState.shown,
            on_open_change=MenuState.set_shown,
        ),
        rx.el.button("Show", id="show", on_click=MenuState.set_shown(True)),
        dialog.root(
            dialog.trigger(button("Dialog", id="dialog-open")),
            dialog.content(
                dialog.title("With a menu"),
                menu.root(
                    menu.trigger(button("Inside", id="inside")),
                    menu.content(menu.item("In a dialog", id="in-dialog")),
                ),
                id="dialog-panel",
            ),
        ),
        namespace.theme(
            menu.root(
                menu.trigger(button("Dark", id="dark")),
                menu.content(menu.item("In the dark", id="dark-item")),
            ),
            appearance="dark",
        ),
        rx.el.span(MenuState.seen.to_string(), id="seen"),
        rx.el.span(MenuState.shown.to_string(), id="shown"),
        spacing="4",
        padding="60px 0 0 60px",
        wrap="wrap",
    )


CONTRACT = Contract(component="dropdown_menu", render=_contract)

# The ids of the menus that are shown.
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


@CONTRACT.step("its trigger is in the server render", on=SERVER)
def _server_render(run: Run) -> None:
    trigger = run.server.element("options")
    assert (trigger.tag, trigger.text) == ("button", "Options")


@CONTRACT.step("opens with JavaScript disabled", on=NO_JAVASCRIPT)
def _without_javascript(run: Run) -> None:
    run.page.locator("#options").click()
    _shown(run, "edit")
    run.page.keyboard.press("Escape")
    _shown(run)


@CONTRACT.step("opens on a press, says so, and Escape closes it back to the trigger")
def _press(run: Run) -> None:
    page = run.page
    page.locator("#options").click()
    _shown(run, "edit")
    assert page.locator("#options").get_attribute("aria-expanded") == "true"
    assert page.get_by_role("menu").count() == 1
    page.keyboard.press("Escape")
    _shown(run)
    _focus(run, "options")
    wait_for_value(page, "document.getElementById('options').ariaExpanded", "false")
    wait_for_text(page, "seen", '["open","escape","closed","close-focus"]')


@CONTRACT.step("Enter, Space and the down arrow open it on its first item")
def _keys_open(run: Run) -> None:
    page = run.page
    for key in ("Enter", " ", "ArrowDown"):
        page.locator("#options").focus()
        page.keyboard.press(key)
        _shown(run, "edit")
        _focus(run, "edit")
        page.keyboard.press("Escape")
        _shown(run)
        _focus(run, "options")


@CONTRACT.step(
    "the arrows, Home, End and typing move through the items, past a disabled one"
)
def _arrows(run: Run) -> None:
    page = run.page
    page.locator("#options").focus()
    page.keyboard.press("Enter")
    _focus(run, "edit")
    for key, item in (
        ("ArrowDown", "duplicate"),
        ("ArrowDown", "archive"),
        ("ArrowUp", "duplicate"),
        ("End", "share"),
        ("ArrowDown", "share"),
        ("Home", "edit"),
        ("ArrowUp", "edit"),
        ("s", "share"),
        ("a", "archive"),
    ):
        if len(key) == 1:
            # What was typed before is forgotten after a second.
            page.wait_for_timeout(1100)
        page.keyboard.press(key)
        _focus(run, item)


@CONTRACT.step("Tab does not leave an open menu")
def _tab(run: Run) -> None:
    page = run.page
    page.locator("#options").focus()
    page.keyboard.press("Enter")
    _focus(run, "edit")
    page.keyboard.press("Tab")
    _shown(run, "edit")
    _focus(run, "edit")


@CONTRACT.step(
    "a choice says so, closes the menu and gives the focus back to the trigger"
)
def _choice(run: Run) -> None:
    page = run.page
    page.locator("#options").focus()
    page.keyboard.press("Enter")
    _focus(run, "edit")
    page.keyboard.press("Enter")
    _shown(run)
    _focus(run, "options")
    wait_for_text(page, "seen", '["open","edit","closed","close-focus"]')
    page.locator("#options").click()
    page.locator("#edit").click()
    _shown(run)
    wait_for_text(
        page,
        "seen",
        '["open","edit","closed","close-focus","open","edit","closed","close-focus"]',
    )


@CONTRACT.step("a press on a disabled item does nothing")
def _disabled(run: Run) -> None:
    page = run.page
    page.locator("#options").click()
    page.locator("#delete").click(force=True)
    page.wait_for_timeout(200)
    _shown(run, "edit")


@CONTRACT.step(
    "the right arrow opens a sub-menu on its first item, the left arrow closes it"
)
def _sub_keys(run: Run) -> None:
    page = run.page
    page.locator("#options").focus()
    page.keyboard.press("Enter")
    _focus(run, "edit")
    page.keyboard.press("End")
    _focus(run, "share")
    page.keyboard.press("ArrowUp")
    _focus(run, "more")
    page.keyboard.press("ArrowRight")
    _shown(run, "edit", "move")
    _focus(run, "move")
    assert page.locator("#more").get_attribute("aria-expanded") == "true"
    page.keyboard.press("ArrowLeft")
    _shown(run, "edit")
    _focus(run, "more")
    page.keyboard.press("Enter")
    _shown(run, "edit", "move")
    _focus(run, "move")


@CONTRACT.step("Escape closes only the sub-menu, and a choice in it closes both")
def _sub_escape(run: Run) -> None:
    page = run.page
    page.locator("#options").focus()
    page.keyboard.press("Enter")
    _focus(run, "edit")
    page.keyboard.press("End")
    _focus(run, "share")
    page.keyboard.press("ArrowUp")
    _focus(run, "more")
    page.keyboard.press("ArrowRight")
    _shown(run, "edit", "move")
    _focus(run, "move")
    page.keyboard.press("Escape")
    _shown(run, "edit")
    _focus(run, "more")
    page.keyboard.press("ArrowRight")
    _shown(run, "edit", "move")
    _focus(run, "move")
    page.keyboard.press("Enter")
    _shown(run)
    _focus(run, "options")
    wait_for_text(page, "seen", '["open","move","closed","close-focus"]')


@CONTRACT.step("the pointer opens a sub-menu, and leaves it for another item")
def _sub_pointer(run: Run) -> None:
    page = run.page
    page.locator("#options").click()
    page.locator("#more").hover()
    _shown(run, "edit", "move")
    page.locator("#move").hover()
    _focus(run, "move")
    page.locator("#share").hover()
    _shown(run, "edit")
    _focus(run, "share")


@CONTRACT.step("a press outside closes it and says so")
def _outside(run: Run) -> None:
    page = run.page
    page.locator("#options").click()
    _shown(run, "edit")
    page.mouse.click(5, 5)
    _shown(run)
    wait_for_value(
        page,
        "JSON.parse(document.getElementById('seen').textContent).slice(0, 3)",
        ["open", "outside", "closed"],
    )


@CONTRACT.step("a menu bound to state follows it, and closes from a backend handler")
def _bound(run: Run) -> None:
    page = run.page
    page.locator("#show").click()
    _shown(run, "backend")
    wait_for_text(page, "shown", "true")
    page.locator("#backend").click()
    _shown(run)
    wait_for_text(page, "shown", "false")
    page.locator("#bound").click()
    _shown(run, "backend")
    wait_for_text(page, "shown", "true")


@CONTRACT.step("a menu in a dialog shows over it, and Escape closes the menu alone")
def _in_dialog(run: Run) -> None:
    page = run.page
    page.locator("#dialog-open").click()
    page.locator("#dialog-panel").wait_for()
    page.locator("#inside").click()
    _shown(run, "in-dialog")
    box = page.locator("#in-dialog").bounding_box()
    assert box is not None
    assert (
        page.evaluate(
            "([x, y]) => document.elementFromPoint(x, y).id",
            [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2],
        )
        == "in-dialog"
    )
    page.keyboard.press("Escape")
    _shown(run)
    page.locator("#dialog-panel").wait_for()
    _focus(run, "inside")


@CONTRACT.step("the dark appearance of a theme around a menu reaches it")
def _themed_dark(run: Run) -> None:
    page = run.page
    page.locator("#dark").click()
    _shown(run, "dark-item")
    page.wait_for_timeout(300)
    assert page.locator("#dark-item").evaluate(
        "item => getComputedStyle(item.closest('[role=menu]')).backgroundColor"
    ) == ("rgb(25, 25, 25)")
