# Whiteboard proof: what rx.ui's primitives layer did

A whiteboard built on `rx.ui.define_primitive` (`whiteboard_app/board.py`) with
the page and backend state in `whiteboard_app/whiteboard_app.py`. Run it with
`uv run reflex run` from this directory. `verify.js` drives every feature in
Chromium and writes `screenshots/` and `screenshots/results.json`: 31 of 31
checks pass, with no console errors or warnings.

No rx.ui patches were needed.

## 1. Features

Every feature works. Each one uses UI SDK's own behaviour, created in `api`
with `rx.ui.core.*`:

| Feature | Status | UI SDK behaviour | Wiring (board.py) |
| --- | --- | --- | --- |
| Pan: drag (hand tool `H`, or middle button), wheel | works | `createViewport` | `core.create_viewport(context, key="viewport", surface=lambda: context.element("root"))`; root `on={"wheel": ..., "pointerdown": press_surface}`; world `live=core.live(lambda state, part: {"style": part.api.viewport.style(state)})` |
| Zoom: Ctrl+wheel, `+` `-` `0`, toolbar, Fit | works | `createViewport` (`keydown`, `zoomBy`, `fit`) | root `keydown` falls through to `viewport.keydown(event)`; toolbar is an `action` slot whose `press` calls `api.run(part.key)` |
| Dot grid that pans and zooms | works | viewport live state | `grid` slot `live` builds `background-position`/`background-size` from `state.viewport` |
| Move notes, together when selected | works | `createMove` | `core.create_move(context, key="positions", draft="moving", set=..., group=lambda key: js.cond(selected().includes(key), selected(), [key]), scale=lambda: viewport.get().zoom, step=lambda: 4)` |
| Move with the keyboard (Alt+arrows, Shift for larger steps) | works | `createMove.keydown` | card `on={"keydown": card_keydown}` |
| Arrow keys move focus between notes | works | `createRovingFocus` + `spatialMove` | `core.create_roving_focus(context, slot="card", key="focused", move=core.spatial_move())` |
| Resize from 4 edges and 4 corners | works | `createResize` | `handle` slot: `props={"value": "string", "edge": "string", "card": {"kind": "string", "from": "card.value"}}`, `attrs=Object.assign({...}, resize.handle_attrs(edge))`, `pointerdown` calls `resize.pointerdown(event, part.props.card, part.props.edge, part.el)` |
| Click and shift-click selection, Space, Ctrl+A, Escape | works | `createSelection` | `choose` / `toggle` / `toggle_all` in `press_card` and `keydown` |
| Lasso on empty canvas (Shift adds) | works | `createLasso` | `core.create_lasso(context, slot="card", draft="lasso", ...)`; `lasso` slot `live` style |
| Delete selected | works | (app logic) | `commit(cards().filter(...))` |
| Edit in place (double click or Enter; Shift+Enter for a new line; Escape cancels) | works | `createInlineEdit` | `editor` slot with `bind=edit.bind_input`, `input_keydown`, `focusout`; note renders `rx.cond(state["editing"], parts.editor(...), text)` |
| Undo and redo (Ctrl+Z, Ctrl+Shift+Z, toolbar) | works | `createUndoStack` + `matchesShortcut` | `stack.record(cards)` on each commit; `undo` and `redo` restore through the same controlled change |
| Sidebar: Add note, list read from backend state, colour picker | works | controller (`createController`) | `rx.ui.color_picker(on_value_change=Picking.set, on_value_commit=js.function(lambda value, details: js.do(controller.set_color(value))))`; list is `rx.foreach(Board.cards, card_row)` |

## 2. Where the layer was clumsy, missing or buggy

1. **`js.once` can't share a value between components. (missing)** The docs pass a controller made by `js.once(...)` to a root. I passed the same `js.once(create_controller())` to the board root and to the sidebar's handlers. Reflex auto-memoizes the page into separate components, and each one gets its own `const [rx_once_1] = useState(() => createController())`. The compiled page had four controllers, so the sidebar's never reached the board and Add note did nothing. There is no error.
   - Repro: give one `js.once` value to an rx.ui root and to an `on_click=js.function(...)` elsewhere on the page that reads state.
   - Workaround: a module-level `export const boardController = createController()` in `js/controller.js`, read with `js.module(...)`.
   - Suggested fix: a page-level shared value (`js.shared(...)`, emitted once at module scope or in a context above the memo components), or an error when one `once` name lands in more than one memo component.
2. **`Var` methods shadow JS names on `Expr`, with no error. (bug)** `expr.to_string(36)` compiles to `JSON.stringify(...)` and drops the radix. `js.raw("Object").create(None)` compiles to `null`. The same happens with `to`, `bool`, `range`, `equals`, `is_none` and `guess_type`; `length`, `map`, `filter`, `get` and `set` are fine.
   - Suggested fix: make `Expr.__getattribute__` read these names as JS properties, or raise a `JSError` that points to `expr["toString"]`.
   - Test: `str(js.raw("Date").now().to_string(36)) == "Date.now().toString(36)"`.
3. **A Python helper called inline is silently reordered. (pitfall)** `handled(event.prevent_default(), remove(event))` emits `remove`'s statements, including its early `return false`, before `preventDefault()`, because Python evaluates the arguments first. It looks like one expression but compiles to statements in a different order.
   - Workaround: wrap such helpers in `js.const("remove", remove)` and call the constant.
   - Suggested fix: document it under "Functions in Python", or have `js.do` raise when an argument added statements to the body while it was being evaluated.
4. **There are no names for JS globals, spread, `let` or assignment. (missing)**
   - I wrote `js.raw("Object")`, `js.raw("Math")`, `js.raw("JSON")` and `js.raw("new Map()")`.
   - `{...c, x}` had to become `Object.assign({}, c, ...)`, and `Math.min(...xs)` had to become `Math["min"]["apply"](None, xs)`.
   - Mutable state in `api` needs a `Map` or an array mutated through calls.
   - Suggested fix: `js.globals.Object` (or `js.Object`), `js.spread(x)` inside lists, dicts and calls, and `js.let_` with `js.assign`.
5. **The ANN001 lint rule doesn't fit the functions of a primitive. (clumsy)** The repo's ruff rules require annotations on every argument. The nested Python functions that are compiled to JS take only `rx.ui.js.Expr`, which yielded 24 ANN001 errors. I ignored ANN001 for `board.py` in `ruff.toml`.
6. **What worked without friction.** UI SDK's documented patterns, which I tested rather than assumed:
   - `on={"wheel": ...}` does `preventDefault` (`defaultPrevented` is true), so no `bind` with `passive: False` is needed.
   - A render function inside `rx.foreach` mixes slot state (`state["editing"]`) with the loop var (`card.text`).
   - `from: "card.value"` props inherit the enclosing card.
   - `live` styles merge per property with `attrs` styles.

## 3. `rx.client_state`, `dispatch_value` and the primitives together

- **Clean.** Frame-rate state lives in the primitive's store as `live` keys (`viewport`, `moving`, `resizing`, `lasso`) and never reaches React or the backend. There were 0 backend events during any drag, pan or zoom.
  - Committed results leave through one controlled option: `on_cards_change=lambda cards, details: [Board.cards.dispatch_value(cards), Board.save_cards(cards, details)]`.
  - The sidebar list reads `Board.cards` and updates on the same frame as the drop.
  - Selection goes out through `on_selected_change=lambda keys: Selected.set(keys)` to a named `rx.client_state`, which the sidebar rows and the "N selected" label read.
  - The colour picker's frame-rate value is in `rx.client_state` (`Picking`), and only its commit goes through the controller.
- **Backend events per drag: exactly 1** (`save_cards`), for a single move, a group move of two notes and a resize. There were 0 during the drag. Each Alt+arrow nudge, edit, colour, delete, undo and redo is also 1. These are counted from websocket frames in `results.json`.
- **No flash on drop.** `createMove` clears its draft before the controlled value comes back. The commit writes the derived `boxes`/`positions` into the store before calling `change`, and a per-frame trace shows no jump back.
- **Not clean: `dispatch_value` loses to a late backend answer.** With `WHITEBOARD_LATENCY=0.6` (an opt-in sleep in `save_cards`), two quick drags A then B produce this trace:
  - the note shows B at 513 ms;
  - it jumps back to A at 883 ms, when A's backend delta arrives;
  - it returns to B at 1483 ms.

  The sidebar flips the same way. `docs/events/special_events.md` warns about this ("Avoid dispatching a var that slow handlers of earlier events also set"), but the recommended save pattern can't avoid it: every commit sets the same var.
  - The primitive can't hide it: UI SDK runs `onOptions` listeners before it applies `sync`, and re-derives `sync` from the controlled option if a listener changes the store.
  - Each commit also comes back twice (once from the dispatch, once from the backend). Without bookkeeping, the stale board looked like an external change, and my reset-on-external-change wiped the undo history. `board.py` now lists the boards it sent, so history survives, but the jump on screen remains.
  - Suggested fix in Reflex: record, per var, the event sequence number at which it was last dispatched, and ignore backend deltas for that var from events queued before it.
  - Minimal repro without primitives: an input with `on_change=[State.text.dispatch_value(v), State.slow_echo(v)]` where `slow_echo` sleeps one second.
- **One `reflex run` tooling note.** The dev server's hot reload watches the app directory, so writing screenshots into it reconnects the page mid-test. `REFLEX_HOT_RELOAD_EXCLUDE_PATHS=$PWD/screenshots` fixes it.

## 4. rx.ui patches

None. Everything above is either app code or a suggested fix.

## 5. Screenshots

The run captures 13 screenshots at deviceScaleFactor 2 in `screenshots/`, from `01-board.png` to `13-fit.png`: multi-select, dragging, resizing, lasso, deleted, editing, keyboard focus, colour, added note, zoomed and panned, and fit. `results.json` has every check, the event counts per drag and the console log.
