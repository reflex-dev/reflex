"""A whiteboard on rx.ui's primitives layer: a proof, not a product.

The canvas is the `whiteboard` primitive of `board.py`, made of UI SDK's
behaviours. This module renders its parts, holds the committed board in
`Board`, and puts a sidebar beside it that reads the same backend state.
"""

from __future__ import annotations

import asyncio
import dataclasses
import os
import time
from collections.abc import Callable

import reflex as rx

from whiteboard_app.board import EDGES, js, parts

INK = "#1f2328"
MUTED = "#6b7280"
LINE = "#e7e5e0"
ACCENT = "#4f46e5"
# Seconds each save waits, to see the board as a distant user would.
LATENCY = float(os.environ.get("WHITEBOARD_LATENCY", "0"))
PALETTE = ["#fde68a", "#fbcfe8", "#bfdbfe", "#bbf7d0", "#ddd6fe", "#fed7aa", "#e5e7eb"]


@dataclasses.dataclass
class Card:
    """A sticky note, as the backend keeps it."""

    id: str
    x: float
    y: float
    width: float
    height: float
    text: str
    color: str


SEED = [
    Card("a", 80, 80, 240, 168, "Ship the whiteboard proof", "#fde68a"),
    Card(
        "b",
        380,
        120,
        220,
        150,
        "Pan: drag empty space or scroll\nZoom: Ctrl+wheel, + and -",
        "#bfdbfe",
    ),
    Card("c", 140, 320, 220, 150, "Double click to edit me", "#fbcfe8"),
    Card("d", 460, 340, 240, 160, "Shift-click or lasso to select many", "#bbf7d0"),
]


class Board(rx.State):
    """The committed board: what a drop, a resize, an edit or a colour saves."""

    cards: list[Card] = SEED
    # Every save that reached the backend, and the reason of the last one.
    saves: int = 0
    last_reason: str = ""
    last_saved_at: str = ""

    @rx.event
    async def save_cards(self, cards: list[dict], details: dict | None = None):
        """Save the board the canvas committed.

        Args:
            cards: The cards.
            details: The details of the change, whose reason is shown.
        """
        if LATENCY:
            await asyncio.sleep(LATENCY)
        self.cards = [Card(**card) for card in cards]
        self.saves += 1
        self.last_reason = (details or {}).get("reason", "")
        self.last_saved_at = time.strftime("%H:%M:%S")

    @rx.event
    def reset_board(self):
        """Put the seed notes back."""
        self.cards = list(SEED)
        self.saves += 1
        self.last_reason = "reset"


# Which notes the canvas has selected: the browser's, never the backend's.
Selected = rx.client_state([], name="selected")
# The colour shown while the picker is dragged, before it is committed.
Picking = rx.client_state("#fde68a", name="picking")
# One controller for the canvas and the sidebar. `js.once` would make one per
# memoized component of the page, which never reach each other.
controller = js.module("js/controller.js").board_controller


def icon(name: str, size: int = 16) -> rx.Component:
    """A lucide icon.

    Args:
        name: Its name.
        size: Its size in pixels.

    Returns:
        The icon.
    """
    return rx.icon(name, size=size, stroke_width=1.8)


def note(card: Card) -> rx.Component:
    """A note on the canvas: its text, or the editor while it is edited, and its handles.

    Args:
        card: The card, a var of `Board.cards`.

    Returns:
        The note.
    """
    return parts.card(
        lambda state: rx.fragment(
            rx.cond(
                state["editing"],
                parts.editor(
                    width="100%",
                    height="100%",
                    resize="none",
                    border="none",
                    outline="none",
                    background_color="transparent",
                    font="inherit",
                    color="inherit",
                    padding="0",
                ),
                rx.el.div(
                    card.text,
                    white_space="pre-wrap",
                    overflow="hidden",
                    height="100%",
                ),
            ),
            *[
                parts.handle(
                    value=card.id + ":" + edge,
                    edge=edge,
                    class_name=f"handle handle-{edge}",
                )
                for edge in EDGES
            ],
        ),
        value=card.id,
        aria_label=card.text,
        class_name="note",
        background_color=card.color,
    )


def toolbar_button(
    value: str, label: str, glyph: str, part: Callable[..., rx.Component] = parts.action
) -> rx.Component:
    """A button of the floating toolbar.

    Args:
        value: The action or tool it runs.
        label: Its accessible name and tooltip.
        glyph: Its icon.
        part: The part it renders: an action or a tool.

    Returns:
        The button.
    """
    return part(
        icon(glyph), value=value, aria_label=label, title=label, class_name="tb"
    )


def toolbar() -> rx.Component:
    """The floating toolbar of the canvas: tools, history and zoom.

    Returns:
        The toolbar.
    """
    return rx.el.div(
        toolbar_button("select", "Select (V)", "mouse-pointer-2", parts.tool),
        toolbar_button("pan", "Pan (H)", "hand", parts.tool),
        rx.el.div(class_name="tb-sep"),
        toolbar_button("undo", "Undo (Ctrl+Z)", "undo-2"),
        toolbar_button("redo", "Redo (Ctrl+Shift+Z)", "redo-2"),
        rx.el.div(class_name="tb-sep"),
        toolbar_button("zoom-out", "Zoom out (-)", "minus"),
        parts.zoom(
            lambda state: rx.el.span(state["zoom"], "%"),
            class_name="tb-zoom",
        ),
        toolbar_button("zoom-in", "Zoom in (+)", "plus"),
        toolbar_button("fit", "Fit to notes", "scan"),
        class_name="toolbar",
    )


def canvas() -> rx.Component:
    """The canvas: the whiteboard primitive's frame, grid, world and lasso.

    Returns:
        The canvas.
    """
    return parts.root(
        parts.grid(class_name="grid"),
        parts.world(
            rx.foreach(Board.cards, note),
            position="absolute",
            left="0",
            top="0",
        ),
        parts.lasso(class_name="lasso"),
        toolbar(),
        cards=Board.cards,
        on_cards_change=lambda cards, details: [
            Board.cards.dispatch_value(cards),
            Board.save_cards(cards, details),
        ],
        on_selected_change=lambda keys: Selected.set(keys),
        controller=controller,
        class_name="board",
    )


def card_row(card: Card) -> rx.Component:
    """A row of the sidebar's list, read from the backend state.

    Args:
        card: The card.

    Returns:
        The row.
    """
    return rx.el.button(
        rx.el.span(class_name="swatch", background_color=card.color),
        rx.el.span(
            rx.el.span(card.text, class_name="row-title"),
            rx.el.span(
                card.x.to(int),
                ", ",
                card.y.to(int),
                " · ",
                card.width.to(int),
                "×",
                card.height.to(int),
                class_name="row-meta",
            ),
            class_name="row-text",
        ),
        class_name="row",
        data_selected=Selected.value.contains(card.id),
        on_click=js.function(lambda event: js.do(controller.select(card.id))),
    )


def sidebar() -> rx.Component:
    """The sidebar: add a note, the list of notes, and the colour of the selection.

    Returns:
        The sidebar.
    """
    return rx.el.aside(
        rx.el.div(
            rx.el.div(
                rx.el.div(icon("sticky-note", 18), class_name="logo"),
                rx.el.div(
                    rx.el.div("Planning board", class_name="title"),
                    rx.el.div("rx.ui primitives proof", class_name="subtitle"),
                ),
                class_name="brand",
            ),
            rx.ui.button(
                icon("plus"),
                "Add note",
                class_name="add",
                on_click=js.function(
                    lambda event: js.do(controller.add("New note", Picking.value))
                ),
            ),
            class_name="side-head",
        ),
        rx.el.div(
            rx.el.div(
                "Notes",
                rx.el.span(Board.cards.length(), class_name="count"),
                class_name="section-title",
            ),
            rx.el.div(rx.foreach(Board.cards, card_row), class_name="rows"),
            class_name="section grow",
        ),
        rx.el.div(
            rx.el.div(
                "Colour",
                rx.el.span(
                    rx.cond(
                        Selected.value.length() > 0,
                        Selected.value.length().to_string() + " selected",
                        "nothing selected",
                    ),
                    class_name="count",
                ),
                class_name="section-title",
            ),
            rx.ui.color_picker(
                value=Picking.value,
                on_value_change=Picking.set,
                on_value_commit=js.function(
                    lambda value, details: js.do(controller.set_color(value))
                ),
                presets=PALETTE,
                size="1",
                aria_label="Note colour",
                class_name="picker",
            ),
            class_name="section",
        ),
        rx.el.div(
            rx.el.div("Backend", class_name="section-title"),
            rx.el.div(
                rx.el.span("Saves", class_name="stat-label"),
                rx.el.span(Board.saves, id="saves", class_name="stat-value"),
                class_name="stat",
            ),
            rx.el.div(
                rx.el.span("Last", class_name="stat-label"),
                rx.el.span(
                    Board.last_reason,
                    " ",
                    Board.last_saved_at,
                    id="last-reason",
                    class_name="stat-value",
                ),
                class_name="stat",
            ),
            rx.el.button("Reset board", class_name="link", on_click=Board.reset_board),
            class_name="section stats",
        ),
        class_name="sidebar",
    )


def index() -> rx.Component:
    """The page: the sidebar and the canvas.

    Returns:
        The page.
    """
    return rx.el.main(sidebar(), canvas(), class_name="app")


app = rx.App(stylesheets=["/board.css"])
app.add_page(index, title="Whiteboard · rx.ui primitives")
