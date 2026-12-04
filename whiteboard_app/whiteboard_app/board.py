"""The whiteboard primitive: UI SDK's canvas behaviours composed in Python.

Every behaviour is UI SDK's own: `createViewport` pans and zooms, `createMove`
drags notes, `createResize` sizes them from their edges, `createSelection` and
`createLasso` choose them, `createInlineEdit` edits their text, and
`createUndoStack` steps back through the committed boards. This module only
wires them together, with `rx.ui.define_primitive` and `rx.ui.js`.

State flows in two directions:

- What changes every frame stays in the primitive's own store, as live state:
  the viewport, the move and resize drafts and the lasso rectangle.
- A committed board (a drop, a resize, an edit, a colour, a delete, an undo)
  goes out through the controlled `cards` option, once per commit, so the app
  can show it at once with `dispatch_value` and save it on the backend.
"""

from __future__ import annotations

import reflex as rx

js = rx.ui.js
core = rx.ui.core

# JavaScript's globals, which `rx.ui.js` has no name for.
OBJECT = js.raw("Object")
MATH = js.raw("Math")
JSON = js.raw("JSON")

# The handles of a note, by UI SDK's compass names.
EDGES = ("n", "e", "s", "w", "ne", "nw", "se", "sw")


def boxes_of(cards: js.Expr) -> js.Expr:
    """Index the boxes of the cards by id, as `createResize` reads them.

    Args:
        cards: The cards.

    Returns:
        ``{id: {x, y, width, height}}``.
    """
    return OBJECT.from_entries(
        cards.map(
            lambda c: [
                c.id,
                {"x": c.x, "y": c.y, "width": c.width, "height": c.height},
            ]
        )
    )


def positions_of(cards: js.Expr) -> js.Expr:
    """Index the positions of the cards by id, as `createMove` reads them.

    Args:
        cards: The cards.

    Returns:
        ``{id: {x, y}}``.
    """
    return OBJECT.from_entries(cards.map(lambda c: [c.id, {"x": c.x, "y": c.y}]))


def layout_of(cards: js.Expr) -> dict:
    """The state the behaviours read from the cards.

    Args:
        cards: The cards.

    Returns:
        The boxes and positions of the cards.
    """
    return {"boxes": boxes_of(cards), "positions": positions_of(cards)}


def merged(cards: js.Expr, fields: js.Expr) -> js.Expr:
    """Merge fields into the cards that have them, by id.

    Args:
        cards: The cards.
        fields: The fields of each card to change, by id.

    Returns:
        The new cards.
    """
    return cards.map(lambda c: OBJECT.assign({}, c, fields[c.id]))


def board_api(context: js.Expr) -> dict:
    """Create the behaviours of a board and the methods its parts and controller call.

    Args:
        context: The primitive's context.

    Returns:
        The api.
    """
    store = context.store
    change = js.const("change", core.create_change(context))
    initial = js.const("initial", js.coalesce(context.options().cards, []))
    stack = js.const("stack", core.create_undo_stack(initial))
    # The boards sent to the app, as JSON, each listed twice: the app passes
    # each back twice, once from `dispatch_value` and once from the backend.
    # Only a board nobody here sent starts the history over.
    pending = js.const("pending", [])
    latest = js.const("latest", js.raw("new Map()"))
    js.do(latest.set("cards", initial), latest.set("json", JSON.stringify(initial)))

    def history() -> None:
        js.do(
            store.set({"history": {"undo": stack.can_undo(), "redo": stack.can_redo()}})
        )

    sync_history = js.const("syncHistory", history)

    def send_cards(cards, details):
        json = js.const("json", JSON.stringify(cards))
        # The layout is shown at once, so a dropped note doesn't flash back
        # to where it was while the app passes the new cards back.
        js.do(
            store.set(layout_of(cards)),
            pending.push(json, json),
            pending.splice(0, MATH.max(0, pending["length"] - 40)),
            latest.set("cards", cards),
            latest.set("json", json),
            sync_history(),
        )
        return change("cards", cards, details)

    send = js.const("send", send_cards)

    def commit_cards(cards, details):
        js.do(stack.record(cards))
        return send(cards, details)

    commit = js.const("commit", commit_cards)
    restore_cards = js.const(
        "restore", lambda cards, reason: send(cards, {"reason": reason})
    )

    def passed_back(options):
        js.if_(options.cards == js.undefined, lambda: js.undefined)
        json = js.const("json", JSON.stringify(options.cards))
        at = js.const("at", pending.index_of(json))
        # A board this primitive sent: a late one is the backend's answer to
        # an older commit, which Reflex shows over the newer dispatched board
        # until the newer answer lands. UI SDK applies `sync` after this
        # listener, so the primitive can't keep the newer one on screen; it
        # only keeps the history.
        js.if_(at >= 0, lambda: js.do(pending.splice(at, 1)) or True)
        # A board nobody here sent, such as the backend's first state or
        # another tab's: the history starts over from it.
        js.if_(
            json != latest.get("json"),
            lambda: js.do(
                pending.splice(0),
                latest.set("cards", options.cards),
                latest.set("json", json),
                stack.reset(options.cards),
                sync_history(),
            ),
        )

    js.do(context.on_options(passed_back))

    def cards() -> js.Expr:
        return store.get().cards

    def selected() -> js.Expr:
        return store.get().selected

    text_of = js.const(
        "textOf",
        lambda id: js.coalesce(cards().find(lambda c: c.id == id), {}).text,
    )

    viewport = js.const(
        "viewport",
        core.create_viewport(
            context,
            key="viewport",
            surface=lambda: context.element("root"),
            min_zoom=lambda: 0.2,
            max_zoom=lambda: 3,
        ),
    )
    selection = js.const(
        "selection",
        core.create_selection(
            context,
            key="selected",
            set=lambda value, details: change("selected", value, details),
            order=lambda: cards().map(lambda c: c.id),
            multiple=lambda: True,
        ),
    )
    roving = js.const(
        "roving",
        core.create_roving_focus(
            context, slot="card", key="focused", move=core.spatial_move()
        ),
    )
    move = js.const(
        "move",
        core.create_move(
            context,
            key="positions",
            draft="moving",
            set=lambda value, details: commit(merged(cards(), value), details),
            group=lambda key: js.cond(selected().includes(key), selected(), [key]),
            scale=lambda: viewport.get().zoom,
            step=lambda: 4,
            label=text_of,
        ),
    )
    resize = js.const(
        "resize",
        core.create_resize(
            context,
            boxes=lambda state: state.boxes,
            draft="resizing",
            set=lambda value, details: commit(merged(cards(), value), details),
            min=lambda: {"width": 140, "height": 96},
            scale=lambda: viewport.get().zoom,
            step=lambda: 4,
            label=text_of,
        ),
    )
    lasso = js.const(
        "lasso",
        core.create_lasso(
            context,
            slot="card",
            draft="lasso",
            selected=selected,
            set=lambda keys, details: change("selected", keys, details),
        ),
    )
    edit = js.const(
        "edit",
        core.create_inline_edit(
            context,
            key="editing",
            value=text_of,
            commit=lambda id, text, details: commit(
                cards().map(
                    lambda c: js.cond(
                        c.id == id, OBJECT.assign({}, c, {"text": text}), c
                    )
                ),
                details,
            ),
        ),
    )

    def press_card(event, key, el):
        # A press in the editor or on a handle is theirs, not a drag of the note.
        js.if_(
            (store.get().editing == key)
            | (event.button != 0)
            | event.target.closest("[data-resize-handle]"),
            lambda: js.undefined,
        )
        js.if_(
            event.shift_key | event.meta_key | event.ctrl_key,
            lambda: js.do(selection.toggle(key, reason="item-press", event=event)),
            lambda: js.if_(
                ~selection.is_selected(key),
                lambda: js.do(selection.choose(key, reason="item-press", event=event)),
            ),
        )
        js.do(move.pointerdown(event, key, el))

    def press_surface(event, el):
        js.if_(event.target != el, lambda: js.undefined)
        js.do(el.focus(prevent_scroll=True))
        js.if_(
            (store.get().tool == "pan") | (event.button == 1),
            lambda: js.do(viewport.pointerdown(event)),
            lambda: js.do(
                js.cond(
                    event.shift_key,
                    False,
                    change("selected", [], reason="outside-press", event=event),
                ),
                lasso.pointerdown(event, el),
            ),
        )

    def remove(event):
        chosen = js.const("chosen", selected())
        js.if_(chosen["length"] == 0, lambda: False)
        js.do(
            commit(
                cards().filter(lambda c: ~chosen.includes(c.id)),
                reason="delete-key",
                event=event,
            ),
            change("selected", [], reason="delete-key", event=event),
        )
        return True

    def undo(event):
        previous = js.const("previous", stack.undo())
        js.if_(previous == js.undefined, lambda: False)
        return restore_cards(previous, "undo")

    def redo(event):
        following = js.const("following", stack.redo())
        js.if_(following == js.undefined, lambda: False)
        return restore_cards(following, "redo")

    remove_fn = js.const("remove", remove)
    undo_fn = js.const("undo", undo)
    redo_fn = js.const("redo", redo)

    def handled(*statements) -> bool:
        js.do(*statements)
        return True

    def keydown(event):
        # Keys typed into the editor are the editor's.
        js.if_(
            event.default_prevented | (store.get().editing != None),  # noqa: E711
            lambda: js.undefined,
        )
        js.if_(
            core.matches_shortcut(event, "mod+shift+z")
            | core.matches_shortcut(event, "mod+y"),
            lambda: handled(event.prevent_default(), redo_fn(event)),
        )
        js.if_(
            core.matches_shortcut(event, "mod+z"),
            lambda: handled(event.prevent_default(), undo_fn(event)),
        )
        js.if_(
            core.matches_shortcut(event, "mod+a"),
            lambda: handled(
                event.prevent_default(),
                selection.toggle_all(reason="list-navigation", event=event),
            ),
        )
        js.if_(
            (event.key == "Delete") | (event.key == "Backspace"),
            lambda: handled(event.prevent_default(), remove_fn(event)),
        )
        js.if_(
            event.key == "Escape",
            lambda: handled(change("selected", [], reason="escape-key", event=event)),
        )
        js.if_(
            (event.key == "v") | (event.key == "h"),
            lambda: handled(
                store.set({"tool": js.cond(event.key == "h", "pan", "select")})
            ),
        )
        js.do(viewport.keydown(event))

    def card_keydown(event, key, el):
        js.if_(
            event.default_prevented | (store.get().editing != None),  # noqa: E711
            lambda: js.undefined,
        )
        js.if_(move.keydown(event, key), lambda: True)
        js.if_(
            event.key == " ",
            lambda: handled(
                event.prevent_default(),
                selection.toggle(key, reason="item-press", event=event),
            ),
        )
        js.if_(
            (event.key == "Enter") | (event.key == "F2"),
            lambda: handled(edit.keydown(event, key)),
        )
        js.do(roving.keydown(event, el))

    def add(text, color):
        view = js.const("view", viewport.visible())
        id_ = js.const("id", "n" + js.raw("Date.now().toString(36)"))
        card = {
            "id": id_,
            "x": MATH.round((view.left + view.right) / 2 - 110),
            "y": MATH.round((view.top + view.bottom) / 2 - 80),
            "width": 220,
            "height": 160,
            "text": text,
            "color": color,
        }
        js.do(
            commit(cards().concat([card]), reason="imperative"),
            change("selected", [id_], reason="imperative"),
            edit.start(id_),
        )
        return id_

    def set_color(color):
        chosen = js.const("chosen", selected())
        js.if_(chosen["length"] == 0, lambda: False)
        return commit(
            cards().map(
                lambda c: js.cond(
                    chosen.includes(c.id), OBJECT.assign({}, c, {"color": color}), c
                )
            ),
            reason="color-pick",
        )

    def select(id):
        js.do(selection.choose(id, reason="imperative"))
        el = js.const("el", context.element("card", id))
        js.if_(
            el,
            lambda: js.do(
                viewport.reveal(viewport.rect_of(el), padding=48),
                el.focus(prevent_scroll=True),
            ),
        )

    def fit():
        all_cards = js.const("all", cards())
        js.if_(all_cards["length"] == 0, lambda: False)
        return viewport.fit(
            {
                "left": MATH["min"]["apply"](None, all_cards.map(lambda c: c.x)),
                "top": MATH["min"]["apply"](None, all_cards.map(lambda c: c.y)),
                "right": MATH["max"]["apply"](
                    None, all_cards.map(lambda c: c.x + c.width)
                ),
                "bottom": MATH["max"]["apply"](
                    None, all_cards.map(lambda c: c.y + c.height)
                ),
            },
            padding=64,
            max_zoom=1,
        )

    fit_fn = js.const("fit", fit)

    def run(action, event):
        js.if_(action == "undo", lambda: handled(undo_fn(event)))
        js.if_(action == "redo", lambda: handled(redo_fn(event)))
        js.if_(action == "zoom-in", lambda: handled(viewport.zoom_by(1.25)))
        js.if_(action == "zoom-out", lambda: handled(viewport.zoom_by(0.8)))
        js.if_(action == "fit", lambda: handled(fit_fn()))
        js.if_(
            action == "reset",
            lambda: handled(viewport.set_viewport({"x": 0, "y": 0, "zoom": 1})),
        )

    return {
        "viewport": viewport,
        "selection": selection,
        "roving": roving,
        "move": move,
        "resize": resize,
        "lasso": lasso,
        "edit": edit,
        "press_card": press_card,
        "press_surface": press_surface,
        "keydown": keydown,
        "card_keydown": card_keydown,
        "run": run,
        "undo": undo_fn,
        "redo": redo_fn,
        "remove": remove_fn,
        "add": add,
        "set_color": set_color,
        "select": select,
        "fit": fit_fn,
        "zoom_by": lambda factor: viewport.zoom_by(factor),
    }


def _join_styles(*styles: js.Expr) -> js.Expr:
    """Join `style` attributes of behaviours, each of which may be undefined.

    Args:
        *styles: The styles.

    Returns:
        The declarations of them all, or undefined when none has any.
    """
    joined = js.raw(f"[{', '.join(str(s) for s in styles)}]").filter(js.raw("Boolean"))
    return js.cond(joined["length"], joined.join(";"))


whiteboard = rx.ui.define_primitive(
    "whiteboard",
    options={
        "cards": "value",
        "on_cards_change": "callback",
        "on_selected_change": "callback",
        "controller": "value",
    },
    controlled=["cards"],
    sync=lambda options: js.cond(
        options.cards == js.undefined,
        {},
        {"cards": options.cards, **layout_of(options.cards)},
    ),
    state=lambda options: {
        "cards": js.coalesce(options.cards, []),
        **layout_of(js.coalesce(options.cards, [])),
        "selected": [],
        "focused": None,
        "editing": None,
        "tool": "select",
        "history": {"undo": False, "redo": False},
        "viewport": {"x": 0, "y": 0, "zoom": 1},
        "moving": None,
        "resizing": None,
        "lasso": None,
    },
    live=["viewport", "moving", "resizing", "lasso"],
    api=board_api,
    slots={
        "root": rx.ui.slot(
            attrs=lambda state: {
                "tabindex": "0",
                "aria-label": "Whiteboard",
                "aria-roledescription": "canvas",
                "data-tool": state.tool,
            },
            on={
                "pointerdown": lambda event, part: part.api.press_surface(
                    event, part.el
                ),
                "keydown": lambda event, part: part.api.keydown(event),
                "wheel": lambda event, part: part.api.viewport.wheel(event),
            },
        ),
        # The dot grid, which pans and zooms with the board.
        "grid": rx.ui.slot(
            attrs=lambda: {"aria-hidden": "true"},
            live=core.live(
                lambda state: {
                    "style": "background-position:"
                    + state.viewport.x
                    + "px "
                    + state.viewport.y
                    + "px;background-size:"
                    + state.viewport.zoom * 24
                    + "px "
                    + state.viewport.zoom * 24
                    + "px"
                }
            ),
        ),
        "world": rx.ui.slot(
            live=core.live(
                lambda state, part: {"style": part.api.viewport.style(state)}
            ),
        ),
        "card": rx.ui.slot(
            props={"value": "string"},
            focus="roving",
            attrs=lambda state, part: {
                "tabindex": part.api.roving.tab_index(state, part),
                "aria-roledescription": "sticky note",
                "data-selected": js.cond(state.selected.includes(part.key), ""),
                "data-editing": js.cond(state.editing == part.key, ""),
                "style": part.api.resize.box_style(state, part.key),
            },
            state=lambda state, part: {"editing": state.editing == part.key},
            live=core.live(
                lambda state, part: {
                    "data-dragging": js.cond(
                        part.api.move.dragging(state, part.key)
                        | part.api.resize.dragging(state, part.key),
                        "",
                    ),
                    "data-lassoed": js.cond(
                        part.api.lasso.touches(state, part.key), ""
                    ),
                    "style": _join_styles(
                        part.api.move.style(state, part.key),
                        part.api.resize.style(state, part.key),
                    ),
                }
            ),
            on={
                "pointerdown": lambda event, part: part.api.press_card(
                    event, part.key, part.el
                ),
                "keydown": lambda event, part: part.api.card_keydown(
                    event, part.key, part.el
                ),
                "dblclick": lambda event, part: part.api.edit.dblclick(event, part.key),
            },
            bind=lambda el, part: part.api.roving.bind(el, part),
        ),
        "handle": rx.ui.slot(
            props={
                "value": "string",
                "edge": "string",
                "card": {"kind": "string", "from": "card.value"},
            },
            attrs=lambda state, part: OBJECT.assign(
                {
                    "type": "button",
                    "tabindex": "-1",
                    "aria-label": "Resize " + part.props.edge,
                },
                part.api.resize.handle_attrs(part.props.edge),
            ),
            on={
                "pointerdown": lambda event, part: part.api.resize.pointerdown(
                    event, part.props.card, part.props.edge, part.el
                ),
                "keydown": lambda event, part: part.api.resize.keydown(
                    event, part.props.card, part.props.edge
                ),
            },
        ),
        "editor": rx.ui.slot(
            attrs=lambda: {"aria-label": "Note text"},
            on={
                "keydown": lambda event, part: part.api.edit.input_keydown(event),
                "focusout": lambda event, part: part.api.edit.end("focus-out", event),
            },
            bind=lambda el, part: part.api.edit.bind_input(el),
        ),
        "lasso": rx.ui.slot(
            attrs=lambda: {"aria-hidden": "true"},
            live=core.live(lambda state, part: {"style": part.api.lasso.style(state)}),
        ),
        "zoom": rx.ui.slot(
            state=lambda state: {"zoom": MATH.round(state.viewport.zoom * 100)},
        ),
        "action": rx.ui.slot(
            props={"value": "string"},
            role="button",
            focus="native",
            attrs=lambda state, part: {
                "type": "button",
                "disabled": js.cond(
                    ((part.key == "undo") & ~state.history.undo)
                    | ((part.key == "redo") & ~state.history.redo),
                    True,
                ),
            },
            press=lambda part, event: part.api.run(part.key, event),
        ),
        "tool": rx.ui.slot(
            props={"value": "string"},
            role="button",
            focus="native",
            attrs=lambda state, part: {
                "type": "button",
                "aria-pressed": js.string(state.tool == part.key),
            },
            press=lambda part, event: part.store.set({"tool": part.key}),
        ),
    },
)

parts = whiteboard.create_parts(
    root="div",
    grid="div",
    world="div",
    card="div",
    handle="button",
    editor="textarea",
    lasso="div",
    zoom="span",
    action="button",
    tool="button",
)
