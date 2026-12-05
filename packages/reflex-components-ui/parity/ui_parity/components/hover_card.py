"""The hover card: in every size, on each side of its trigger, and when it opens and closes."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from playwright.sync_api import Locator, Page

import reflex as rx
from ui_parity.components.tooltip import leave
from ui_parity.contract import NO_JAVASCRIPT, SERVER, Contract, Run
from ui_parity.look import Point, State
from ui_parity.matrix import DARK, FOCUS_VISIBLE, HOVER, LIGHT, Matrix, in_page
from ui_parity.samples import PARAGRAPH, wait_for_text, wait_for_value

SIZES = ["1", "2", "3"]
SIDES = ["top", "right", "bottom", "left"]
ALIGNS = ["start", "center", "end"]
OPEN = "open"
# A hover card that is shown, in either system.
SHOWN = ".rt-HoverCardContent, [data-slot=hover-card-content][data-open]"
# The card that is open, in each system: Radix renders it at the end of the
# page, rx.ui right after its trigger.
CARD = (in_page(".rt-HoverCardContent"), "[data-slot=hover-card-content][data-open]")


def _card(namespace: Any) -> list[Any]:
    """Create what a hover card of the matrix holds.

    Args:
        namespace: ``rx`` or ``rx.ui``.

    Returns:
        A heading, a paragraph and a link.
    """
    return [
        namespace.heading("Radix", size="3", as_="h3"),
        namespace.text(PARAGRAPH, as_="p", size="2"),
        namespace.link("Read more", href="#more", size="2"),
    ]


def _hover_card(namespace: Any, props: Mapping[str, Any]) -> Any:
    """Create a link with a hover card.

    Args:
        namespace: ``rx`` or ``rx.ui``.
        props: The props of the content. ``long`` asks for more than the
            page has room for, ``themed`` for a theme of another accent and
            radius around the card, and ``open_delay`` and ``close_delay``
            go to the root.

    Returns:
        The link, with room around it for its card on any side.
    """
    props = dict(props)
    card = namespace.hover_card
    long, themed = props.pop("long", False), props.pop("themed", False)
    content = _card(namespace)
    if long:
        content = [*content, *(rx.el.p(PARAGRAPH) for _ in range(12))]
    shown = card.root(
        card.trigger(namespace.link("Hover me", href="#hover", width="80px")),
        card.content(
            *content,
            # On the pixel grid wherever it is along its trigger: Radix
            # rounds where it puts a card, and the browser does not.
            width="240px",
            **props,
        ),
        # The cells do not wait for the pointer to rest.
        open_delay=0,
        close_delay=0,
    )
    if themed:
        shown = namespace.theme(shown, accent_color="ruby", radius="full")
    return rx.el.div(shown, style={"padding": "150px 0 0 260px"})


def _show(page: Page, target: Locator, point: Point) -> None:
    """Put the pointer on the trigger of a card, and wait for the card.

    Args:
        page: The page.
        target: The link.
        point: The middle of the link.
    """
    page.mouse.move(*point)
    page.locator(SHOWN).first.wait_for()


def _hide(page: Page, target: Locator, point: Point) -> None:
    """Take the pointer off, and wait until the card is gone.

    Args:
        page: The page.
        target: The link.
        point: The middle of the link.
    """
    leave(page)
    page.locator(SHOWN).first.wait_for(state="detached")


def _focus_card(page: Page, target: Locator, point: Point) -> None:
    """Focus the trigger of a card as the keyboard does, and wait for the card.

    Radix opens the card a task after the focus, rx.ui at once: the capture
    waits for either, as it does for the pointer.

    Args:
        page: The page.
        target: The link.
        point: The middle of the link.
    """
    # A key press makes the keyboard the page's input, so the focus that
    # follows shows its ring.
    page.keyboard.press("Tab")
    target.focus()
    page.locator(SHOWN).first.wait_for()


def _blur_card(page: Page, target: Locator, point: Point) -> None:
    """Take the focus off the trigger, and wait until the card is gone.

    Args:
        page: The page.
        target: The link.
        point: The middle of the link.
    """
    target.blur()
    page.locator(SHOWN).first.wait_for(state="detached")


MATRIX = Matrix(
    component="hover_card",
    render=_hover_card,
    sweep={
        "size": SIZES,
        "appearance": [DARK],
        "state": [HOVER, FOCUS_VISIBLE],
    },
    groups=[
        {"size": SIZES, "state": [OPEN], "appearance": [LIGHT, DARK]},
        {"side": SIDES, "align": ALIGNS, "state": [OPEN]},
        {"side": SIDES, "side_offset": [0, 20], "state": [OPEN]},
        {"align": ["start", "end"], "align_offset": [12], "state": [OPEN]},
        {"themed": [True], "state": [OPEN], "appearance": [LIGHT, DARK]},
        {"long": [True], "state": [OPEN]},
    ],
    stage=(620, 400),
    crop="stage",
    target="a",
    parts={
        "card": CARD,
        "heading": (f"{CARD[0]} h3", f"{CARD[1]} h3"),
        "text": (f"{CARD[0]} p", f"{CARD[1]} p"),
        "link": (f"{CARD[0]} a", f"{CARD[1]} a"),
    },
    states={
        OPEN: State(
            enter=_show, leave=_hide, matches=":is([data-state='open'], [data-open])"
        ),
        FOCUS_VISIBLE: State(
            enter=_focus_card, leave=_blur_card, matches=":focus-visible"
        ),
    },
    # Held to a threshold of zero, and to the long card: the card of rx.ui
    # is no taller than the viewport and scrolls, and the browser draws the
    # round corners of an element that scrolls on a layer of its own, 4
    # pixels of 248000 apart from the corners of the card of Radix, which
    # does not scroll. Nothing else differs in any cell.
    threshold=0,
    tolerance=0.00002,
)


class HoverCardState(rx.State):
    """What the hover cards of the contract are bound to."""

    shown: rx.Field[bool] = rx.field(False)
    seen: rx.Field[list[str]] = rx.field(default_factory=list)

    @rx.event
    def set_shown(self, value: bool):
        """Follow the bound hover card.

        Args:
            value: Whether it is open.
        """
        self.shown = value

    @rx.event
    def see_open(self, value: bool):
        """Keep whether a hover card opened or closed.

        Args:
            value: Whether it is open.
        """
        self.seen.append("open" if value else "closed")

    @rx.event
    def close(self):
        """Close the bound hover card from the backend."""
        self.shown = False


def _contract(namespace: Any) -> Any:
    """Create what the contract page shows.

    Args:
        namespace: ``rx`` or ``rx.ui``.

    Returns:
        Links with a hover card: one that says when it opens and closes,
        one that opens at once, one bound to state, one in a dialog and one
        in a dark theme.
    """
    card, dialog, link = namespace.hover_card, namespace.dialog, namespace.link
    return namespace.flex(
        card.root(
            card.trigger(link("Profile", href="#profile", id="profile")),
            card.content(
                namespace.text("A profile", id="profile-text"),
                link("Follow", href="#follow", id="follow"),
            ),
            on_open_change=HoverCardState.see_open,
        ),
        card.root(
            card.trigger(link("Quick", href="#quick", id="quick")),
            card.content(namespace.text("Opens at once")),
            open_delay=0,
            close_delay=0,
        ),
        card.root(
            card.trigger(link("Bound", href="#bound", id="bound")),
            card.content(
                namespace.text("Follows its state"),
                rx.el.button("Close", id="close", on_click=HoverCardState.close),
            ),
            open=HoverCardState.shown,
            on_open_change=HoverCardState.set_shown,
        ),
        rx.el.button("Show", id="show", on_click=HoverCardState.set_shown(True)),
        dialog.root(
            dialog.trigger(namespace.button("Dialog", id="dialog-open")),
            dialog.content(
                dialog.title("With a hover card"),
                card.root(
                    card.trigger(link("Inside", href="#inside", id="inside")),
                    card.content(namespace.text("In a dialog")),
                    open_delay=0,
                ),
                id="dialog-panel",
            ),
        ),
        namespace.theme(
            card.root(
                card.trigger(link("Dark", href="#dark", id="dark")),
                card.content(namespace.text("In the dark"), id="dark-card"),
                open_delay=0,
            ),
            appearance="dark",
        ),
        rx.el.span(HoverCardState.seen.to_string(), id="seen"),
        rx.el.span(HoverCardState.shown.to_string(), id="shown"),
        spacing="4",
        padding="60px 0 0 0",
        wrap="wrap",
    )


CONTRACT = Contract(component="hover_card", render=_contract)

# The text of each card that is shown.
SHOWING = (
    f"[...document.querySelectorAll('{SHOWN}')]"
    ".map(card => card.querySelector('span, p').textContent)"
)


def _wait_for_shown(run: Run, *texts: str) -> None:
    """Wait until the cards that are shown are the ones expected.

    Args:
        run: The run, on a page.
        *texts: The first text of each card that is to be shown.
    """
    wait_for_value(run.page, SHOWING, list(texts))


def _shown(run: Run) -> list[str]:
    """Read which cards are shown.

    Args:
        run: The run, on a page.

    Returns:
        The first text of each.
    """
    return run.page.evaluate(SHOWING)


@CONTRACT.step("its trigger is in the server render", on=SERVER)
def _server_render(run: Run) -> None:
    link = run.server.element("profile")
    assert (link.tag, link.text) == ("a", "Profile")


@CONTRACT.step(
    "shows nothing and follows its link with JavaScript disabled", on=NO_JAVASCRIPT
)
def _without_javascript(run: Run) -> None:
    page = run.page
    page.locator("#profile").hover()
    page.wait_for_timeout(400)
    assert _shown(run) == []
    page.locator("#profile").click()
    page.wait_for_url("**#profile")


@CONTRACT.step(
    "opens once the pointer has rested on its trigger, and closes when it leaves"
)
def _hover(run: Run) -> None:
    page = run.page
    page.locator("#profile").hover()
    page.wait_for_timeout(100)
    assert _shown(run) == []
    _wait_for_shown(run, "A profile")
    # Radix says the trigger is open in `data-state`, UI SDK in `data-open`.
    assert page.locator("#profile").evaluate(
        "trigger => trigger.matches(\":is([data-state='open'], [data-open])\")"
    )
    leave(page)
    page.wait_for_timeout(50)
    assert _shown(run) == ["A profile"]
    _wait_for_shown(run)
    wait_for_text(page, "seen", '["open","closed"]')


@CONTRACT.step("opens with the focus of the keyboard, and closes when it leaves")
def _focus(run: Run) -> None:
    page = run.page
    page.keyboard.press("Tab")
    page.wait_for_timeout(100)
    assert _shown(run) == []
    _wait_for_shown(run, "A profile")
    page.locator("#quick").focus()
    _wait_for_shown(run, "Opens at once")


@CONTRACT.step("Tab does not reach the links inside it")
def _not_tabbable(run: Run) -> None:
    page = run.page
    page.locator("#profile").focus()
    _wait_for_shown(run, "A profile")
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.id") == "quick"


@CONTRACT.step(
    "the pointer can go from the trigger to the card, and press a link in it"
)
def _hoverable(run: Run) -> None:
    page = run.page
    page.locator("#profile").hover()
    _wait_for_shown(run, "A profile")
    page.locator("#follow").hover()
    page.wait_for_timeout(400)
    assert _shown(run) == ["A profile"]
    page.locator("#follow").click()
    page.wait_for_url("**#follow")


@CONTRACT.step("Escape and a press outside close it")
def _dismiss(run: Run) -> None:
    page = run.page
    page.locator("#quick").hover()
    _wait_for_shown(run, "Opens at once")
    page.keyboard.press("Escape")
    _wait_for_shown(run)
    leave(page)
    page.locator("#quick").hover()
    _wait_for_shown(run, "Opens at once")
    page.mouse.click(5, 5)
    _wait_for_shown(run)


@CONTRACT.step(
    "a hover card bound to state follows it, and closes from a backend handler"
)
def _bound(run: Run) -> None:
    page = run.page
    page.locator("#show").click()
    _wait_for_shown(run, "Follows its state")
    wait_for_text(page, "shown", "true")
    page.locator("#close").click()
    _wait_for_shown(run)
    wait_for_text(page, "shown", "false")
    page.locator("#bound").hover()
    _wait_for_shown(run, "Follows its state")
    wait_for_text(page, "shown", "true")


@CONTRACT.step(
    "a hover card in a dialog shows over it, and Escape closes the card alone"
)
def _in_dialog(run: Run) -> None:
    page = run.page
    page.locator("#dialog-open").click()
    page.locator("#dialog-panel").wait_for()
    page.locator("#inside").hover()
    _wait_for_shown(run, "In a dialog")
    box = page.locator(SHOWN).first.bounding_box()
    assert box is not None
    assert page.evaluate(
        f"([x, y]) => document.elementFromPoint(x, y).closest('{SHOWN}') !== null",
        [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2],
    )
    page.keyboard.press("Escape")
    _wait_for_shown(run)
    page.locator("#dialog-panel").wait_for()


@CONTRACT.step("the dark appearance of a theme around a hover card reaches it")
def _themed_dark(run: Run) -> None:
    page = run.page
    page.locator("#dark").hover()
    _wait_for_shown(run, "In the dark")
    page.wait_for_timeout(300)
    assert page.locator(SHOWN).first.evaluate(
        "element => getComputedStyle(element).backgroundColor"
    ) == ("rgb(25, 25, 25)")
