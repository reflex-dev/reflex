# RX UI DJ: rebuilding the UI SDK DJ demo with Reflex and rx.ui

## Summary

`showcase/dj` is a Reflex app that rebuilds the two-deck controller of
https://ui-sdk-dj.vercel.app/ on `rx.ui`. It has two decks, each with a display (zoomed
and overview waveforms, BPM, beat meter, time, remaining time, pitch, KEY/SYNC/LOOP, FX),
a jog wheel, a tempo fader, key lock and tempo range, four pad modes and the transport
buttons. The mixer has the library browser with Library, FX and Audio tabs, EQ, filter,
headphone cue, channel faders, master and headphone knobs, and a crossfader with filter fade.
All of the reference's keyboard shortcuts work, and the second functions are reached with
Shift or a deck's SHIFT button.

All of the sound runs in the browser. An AudioWorklet deck player handles variable and
reverse speed, sample-accurate loops and key lock. A Web Audio graph does the 3-band EQ,
LPF/HPF filter, three effects per deck, the sampler, channel faders, a constant-power
crossfader, master with limiter, and a headphone bus. Every control calls this engine
directly. Reflex state holds the library, what each deck has loaded, and the settings that
are reported when a control is let go. Three demo tracks of about 80 s each (112, 124 and
98 BPM) are synthesized in the browser as the page loads.

Visually it is very close to the reference at 1440×900 and 390×844 (see
`screenshots/compare-*.png`). The stage scales with the same formula as the reference. A
Playwright test (`tests/test_dj.py`) runs against the production build. It covers loading,
playing, a knob by keyboard, drag, wheel, Shift+wheel and double-click, the crossfader by
keyboard and by drag (with the audio graph checked through `window.__dj.state()`), a hot
cue jump, and Shift+SYNC and Shift+KEY LOCK showing the real state at once. It requires a
console with no errors or warnings.

**Update, after merging the rx.ui PR (`ccr-5792db6b-a8cwgd`).** The branch now carries the
rx.ui fixes this report asked for, so two workarounds are gone. The knobs are rebuilt in
Python on UI SDK's slider with `rx.ui.primitives`, and `js/knob.jsx` is deleted. See
"The knob on rx.ui primitives" below, and `screenshots/knobs-before-after.png`.

To run it, from `showcase/dj/`: `uv run reflex run`. For a production build,
`uv run reflex export --frontend-only --no-zip`. For the tests, from the repo root:
`uv run pytest showcase/dj/tests --browser chromium`.

## Fidelity

| Area | Status | Notes |
| --- | --- | --- |
| Stage, scaling to the viewport | Matched | Same rule as the reference: the design is 1120 px tall and 1480–2240 px wide, with a padding of `clamp(24, 6% of min(vw, vh), 64)`. At 390×844 the scale is 0.2473, as on the reference. |
| Console shell (noise texture, grille, hairlines, plate) | Matched | |
| Deck display layout, title, Grid toggle, beat meter, BPM | Matched | BPM is the effective tempo. It shows `···` until the track has a tempo. |
| Zoomed waveform | Partly | The playhead stays centered and the played part is dimmed, with a beat grid, cue and hot cue markers and the loop region. Bars are coloured by low/mid/high energy. The shape differs because my tracks are synthetic and drier than the reference's recordings. |
| Overview waveform | Matched | Seeks by press and drag. Shows the played region, the cue, hot cues, the loop and the playhead. |
| Status row (time, remaining, pitch ±range, KEY/SYNC/LOOP, FX name + beat) | Matched | |
| Grid edit | Partly | The toggle makes the grid brighter and shows tools to move the grid ±10 ms and to halve or double the BPM. The reference has a BPM text field instead. |
| Library tab (rows, A/B load chips, selection, count) | Matched | Rows can also be dragged onto a deck. The `+` button adds local audio files, which are decoded and get their BPM estimated. |
| FX tab (Echo/Reverb/Flanger, Echo/Reverb/Phaser, level arc knob, Select) | Matched | Shift+effect cycles the beat fraction (1/4 to 2), shown as "FX … 1/2". |
| Audio tab (headphone cue output select, device names, note) | Partly | It lists outputs and routes the cue mix to the chosen output with `setSinkId`. Not tested with real hardware here. |
| Jog wheel: look, rotation while playing, touch glow | Matched | Rotates at 33⅓ rpm (200°/s) from the deck's real position. |
| Jog wheel: behaviour | Matched | A hand on the platter scratches, backwards too, and holding it still stops the record. The outer ring and the wheel nudge while playing and seek while stopped. Shift is search. Arrows, Page Up/Down and Home/End work as on a slider. |
| Tempo fader, key lock, tempo range | Matched | Ranges are ±6/10/16/50 (Shift+KEY LOCK). Key lock uses an overlap-add time stretch, which sounds a little phasey at large changes. |
| Pad modes and pads (Hot cue, Auto loop, Manual loop, Sampler) | Matched | Hot cue: set, jump, preview while held when paused, Shift deletes, Shift+HOT CUE gives bank 5–8. Auto loop: 1/2/4/8 beats, quantized, Shift+AUTO LOOP gives roll. Manual: In, Out, Reloop, ½× (Shift doubles). Sampler: two banks of four synthesized one-shots. |
| Shift+MANUAL LOOP "Hotloop" | Missing | Printed but does nothing. |
| Transport (Play, Cue, Sync, Shift) | Matched | CUE follows CDJ behaviour: set when paused, preview while held, return on release. Shift+CUE goes to the start. SYNC matches tempo and phase, and the synced deck follows the other deck's tempo. Shift+SYNC turns it off. The play tag shows an icon where the reference prints "▷ / ⏸". |
| Mixer knobs (HI/MID/LOW/FILTER, master, headphones mix/level, browse) | Matched | Drag (200 screen px end to end, as on the reference), wheel (Shift for large steps), keyboard and double-click reset all work. Shift for a finer drag, which the hand-written knob had, is gone: the slider has no such mode. EQ ranges from a kill to +6 dB. The filter is LPF left of center and HPF right of it, with a dead zone. |
| Channel faders, CUE buttons, Ch fader start | Matched | Holding Shift while raising a fader from 0 starts the deck. |
| Crossfader, filter fade | Matched | The curve is constant power with both decks at full in the center. With filter fade on, the deck being faded out gets a high-pass. |
| Browse/Load/FX/Back/Panel row | Matched | |
| Keyboard shortcuts and the shortcuts dialog | Matched | |
| Drag and drop of files and rows onto decks | Partly | Implemented, but not covered by the automated test. |
| Track metadata from files (ID3 title and art) | Missing | The reference parses ID3 tags. This build uses the file name and a generic icon. |
| Added files across a reload | Missing | Their rows stay in state, but the decoded audio lives in the page's memory, so a deck that held one comes back empty. |

## Architecture

```
showcase/dj/
  rxconfig.py        UIPlugin(theme=rx.ui.Theme(look="none", appearance="dark"))
  dj/dj.py           the page, composed from rx.ui and rx.el
  dj/state.py        DJState: library, deck_ids, params, deck_settings
  dj/components.py   SDKComponent wrapper (JogWheel), React wrappers
                     (DeckLive, Stage, Bridge), engine(), client-state helpers
  dj/knob.py         the knobs: rx.ui.primitives.slider parts, drawn as a dial
  dj/js/engine.js    the audio engine, its state, and window.__dj.state()
  dj/js/worklet.js   AudioWorklet deck player (source string, loaded via Blob URL)
  dj/js/synth.js     track and sample synthesis
  dj/js/display.js   canvas waveforms
  dj/js/jog.jsx      jog wheel: a UI SDK primitive (+ @ui-sdk/core/gesture velocity tracker)
  dj/js/live.jsx     DeckLive (parts the engine paints), Stage (scaling), Bridge (state <-> engine)
  assets/dj.css      the skin
  tests/             Playwright test
```

**rx.ui:**

- `rx.ui.slider` for the tempo faders, the channel faders and the crossfader (5 in all).
- `rx.ui.toggle` for play, sync, key lock, the headphone cues, filter fade, grid, the FX
  units and the FX panel.
- `rx.ui.toggle_group` for the pad modes.
- `rx.ui.tabs` for the browser.
- `rx.ui.button` for the pads, CUE, SHIFT, the load buttons, Back, the library chips, the
  screen buttons and the grid tools.
- `rx.ui.select` for the cue output.
- `rx.ui.dialog` for the shortcuts list.
- `rx.ui.shortcuts` for every key that is a press.
- `rx.ui.primitives.slider.create_parts` for the 15 knobs, in Python (`dj/knob.py`). The
  slider gives each knob its keys, drag, ARIA and commit. The track's render function draws
  the dial from the slider's value. A `js.once` controller and a `ref` on the root add the
  wheel, and the focus ring comes from `:has(:focus-visible)`.
- `rx.ui.SDKComponent` wraps the app's own UI SDK primitive, the jog wheel: a slider role
  whose value is the platter's angle, worked by pointer drag, wheel and keyboard, which
  reports `on_value_commit` to Reflex.

**Custom JS:**

- The engine, the worklet, the synthesizer and the waveform drawing.
- The jog wheel primitive.
- Three small React components: `DeckLive` registers an element whose text or canvas the
  engine paints every frame, `Stage` does the scaling, and `Bridge` connects the engine
  and state.
- Delegated listeners for keys that are held (W/O cue preview, A/S/K/L pitch bend, the
  pads, Shift) and for press-and-hold buttons (`data-hold`).

**How a control reaches the sound with no round trip.** `engine("set", "xfader")` in
`components.py` returns a `FunctionStringVar` that imports `dj` from the engine module.
Reflex calls a FunctionVar in an event chain in the browser, with the trigger's arguments
appended. So `rx.ui.slider(on_change=engine("set", "xfader"))` compiles to
`(v, d) => dj.set("xfader", v, d)`. The knobs do the same through their root's
`on_value_change`. The jog calls the engine from its own callbacks.

**What state lives where:**

| Where | What |
| --- | --- |
| Engine (`dj` in `engine.js`) | The source of truth for everything that moves: params (knob and fader values), deck positions, cues, loops, sync, shift. |
| Reflex client state (`rx.client_state(..., name=...)`) | Written by the engine (`setClientState`). The rx.ui controls that show it read from here: fader and knob values (`p_xfader`, `p_1_vol`, `p_1_hi`, …), toggle `pressed`, pad `data-lit` and labels, the pad mode, the tab, the library selection, the shift lights. A shortcut that moves the crossfader moves the slider through it. |
| Written straight to the DOM every frame | Times, BPM, pitch, the beat meter and the waveforms (via `DeckLive`), and the jog angle (via the primitive's `live` attributes and a CSS variable). Nothing re-renders at 60 fps. |
| Reflex state (`DJState`) | The library, the track on each deck (the bridge loads it into the engine), and settings kept on release (`commit`) or change (`deck_setting`). They are restored once, at hydration, after a reload. |

## rx.ui friction

These are ordered by how much each cost. When the report was first written, every one was
worked around in the app and the framework was unchanged. Items 1, 4 (the tabs) and 6 have
since been fixed in rx.ui, and their workarounds are removed (see the update in the
summary).

1. **Fixed in rx.ui (`e300ed51b`): a control bound only to client state is now plainly
   controlled.** `engine.settle()` is gone, and the test checks that Shift+SYNC and
   Shift+KEY LOCK show the real state at once. The original finding: **a bound value whose
   handler refuses the change shows the wrong state for 5 s.** rx.ui
   wraps a value bound to state (client state included) in its `Scoped` runtime, which
   keeps showing the value the component reported until the bound value echoes it, for up
   to 5 s (`scoped-id.js`, `KEPT_FOR`). A DJ controller refuses requests all the time:
   Shift+SYNC turns sync off when the toggle asked for on, and Shift+KEY LOCK changes the
   tempo range and leaves key lock alone. The toggle then stayed lit for 5 s.
   *Workaround:* `engine.settle()` echoes the reported value, then restores the real one
   on the next animation frame. A way to opt out per component, or to answer "refused",
   would help.

2. **No pointer events and no key-up in Reflex's events.** Reflex's DOM triggers have
   `on_mouse_down`/`on_mouse_up` but no `on_pointer_down`/`on_pointer_up`/`on_pointer_cancel`,
   which press-and-hold on touch needs (pads, CUE preview, sampler).
   `rx.ui.shortcuts.shortcut` only has `on_press`, so it can't express holds (cue preview,
   pitch bend, a pad held for roll or hot-cue preview) or a bare modifier (Shift held lights
   every second function). *Workaround:* `rx.ui.button(..., custom_attrs={"data-hold": "pad:1:0"})`
   with delegated `pointerdown`/`pointerup`/`pointercancel` listeners in the engine, plus
   the engine's own `keydown`/`keyup` listeners for held keys. `rx.ui.shortcuts` is used for
   the 16 keys that are presses.

3. **The style system can't express a skin like this one.** The look relies on
   `::before`/`::after` (LEDs, tick scales, tags), `mask` with `mask-composite`,
   multi-layer `background` with conic and repeating gradients, `container-type` and `cqw`,
   and parent-state selectors such as `.console[data-shift1] [data-deck="1"] .shift-label`.
   rx.ui's style dicts reject nested selectors and need `background` split into longhands.
   Pseudo-elements aren't documented. *Workaround:* `Theme(look="none")` plus one unlayered
   stylesheet (`assets/dj.css`, about 1,700 lines) keyed on `class_name` and on UI SDK's
   `data-slot`/`data-pressed`/`data-selected`. Because rx.ui's own CSS is in the
   `reflex-ui` cascade layer, an unlayered sheet always wins, with no specificity fights.

4. **`look="none"` leaves pieces that relied on the look.**
   - `rx.ui.tabs.trigger` rendered its label twice, the second in an `aria-hidden` span that
     only the look hid. This is fixed in rx.ui, and the CSS workaround is removed.
   - The slider still renders `data-size="2" data-variant="surface"`.
   - The dialog and select popups are fully unstyled (expected, but the docs could say so).
   - The slider's thumbs sit in an extra `span` part ("thumbs") rather than in the track
     as in UI SDK's own markup, so CSS written from UI SDK's docs needs adapting.

5. **Vite loads a local module twice in dev.** A module under `$/public` was served under
   two URLs, `engine.js?t=…` and `engine.js?t=…&v=<hash>`. That gave two module instances,
   so two engines. Shortcuts drove one and the debug hook read the other, which looked
   like random breakage. *Workaround:* `globalThis.__djEngine ??= new Engine()`.
   - The first dev load after a new dependency also logs "Invalid hook call" errors while
     Vite re-optimizes; a reload fixes it. The production build has neither problem.

6. **Addressed by rx.ui's primitive layer (`rx.ui.define_primitive`, `rx.ui.primitives`,
   `rx.ui.js.module`).** The knob now uses it; see the next section. The original finding:
   **writing a new UI SDK primitive and wrapping it isn't documented.**
   `docs/rx_ui/wrapping_ui_sdk.md` covers wrapping a part UI SDK ships, through
   `SDKComponent.entry(...)`. For the app's own primitive I had to:
   - set `library = f"$/public{rx.asset('js/knob.jsx', shared=True)}"` by hand;
   - add `@ui-sdk/react@<pin>` to `lib_dependencies` myself (`SDKPart` lists only
     `@ui-sdk/core`), importing the pin from `reflex_components_ui.constants`;
   - `rx.asset` every sibling module, including ones Python never imports, or the relative
     imports break.

   An `rx.ui.SDKComponent.local("js/knob.jsx")` helper and a doc section on
   `definePrimitive` + `usePrimitive` would save an hour.

7. **No longer applies to the knob, which is now UI SDK's slider bound to client state.**
   The original finding: **a controlled UI SDK primitive whose value comes from an external
   store lost updates.**
   With `controlled: ["value"]` + `sync` and the value fed back from the engine through
   `useSyncExternalStore`, fast steps (ArrowDown then PageDown) sometimes left the
   primitive's store on a stale value. This happened while another primitive (the jog) was
   updating its store every frame. *Workaround:* the knob owns its value, follows the
   engine with an api method in a layout effect, takes each step from a `read` option (the
   engine's value), and renders `aria-valuenow` from the engine. I'm not certain this is a
   UI SDK bug rather than a misuse of `createChange` with a store that echoes
   synchronously, but it is easy to hit.

8. **Typing paper cuts.**
   - A `Var[float]` prop rejects an `int` Var (`library.length() - 1`), so the props are
     `Var[float | int]`.
   - `rx.client_state((), name=...)` is typed `tuple[NoReturn, ...]`, and `rx.foreach`
     refuses it until `.to(list[dict[str, str]])`.
   - Plain class annotations on `rx.State` fields are seen by pyright as Python types
     (`list[Track].length()` errors), so `rx.Field[...]` is needed.

9. **FunctionVar handlers append the trigger's arguments.** This is the key feature: it is
   what makes the controls run in the browser with no round trip. But a shortcut's
   `(key, info)` lands in the engine method's later positional parameters, so
   `nudge(name, delta, min, max)` got `min = "arrowleft"`. *Workaround:* dedicated methods
   (`xfaderStep(delta)`). A way to drop the trigger's arguments
   (`.partial(...).ignore_args()`) would help.

10. **Smaller ones:**
    - A prop named `library` on a custom component collides with `Component.library`
      (renamed it `tracks`).
    - `deselectable=False` on `toggle_group` means pressing the current item reports
      nothing, so Shift+current mode (bank 5–8) needed an `on_click` on the item.
    - Restoring settings has to wait for `rx.State.is_hydrated`, because the first render
      uses the defaults and the first later commit would otherwise "restore" over a live
      value.
    - `reflex run --env prod` needs the frontend and backend on one port.
    - The default "Built with Reflex" badge sits over the controller's model plate
      (`show_built_with_reflex=False`).

Not rx.ui, but worth knowing:
- Creating an `AudioContext` before a gesture logs a Chrome warning, so the graph is built
  on the first press, and synthesis and waveforms work without it.
- Rendering a track through `OfflineAudioContext` with thousands of scheduled nodes took
  24.6 s. Plain DSP into `Float32Array`s takes 0.8 s.

## The knob on rx.ui primitives

The 15 knobs are now `rx.ui.primitives.slider.create_parts(root="div", control="div",
track="div", thumb="div", thumb_input="input")`, following "The Knob's Recipe" in
`docs/rx_ui/primitives.md`:
- The control is the face, with `overflow: hidden`.
- The track is the drag length.
- The thumb is twice the track's height, so a press anywhere on the face drags from where
  it lands.
- The dial is drawn by the track's render function from `state.value`.
- `js.once` makes the slider controller and the wheel `ref`, both on the root.
- The wheel listener is non-passive.
- The focus ring uses `.knob:has(:focus-visible)`.

`js/knob.jsx` (252 lines of JS) is replaced by `dj/knob.py` (183 lines of Python). The
behaviour and look are the same (`screenshots/knobs-before-after.png`), with the
exceptions listed below.

What got in the way, most costly first:

1. **The drag length is measured in screen pixels.** The slider maps a drag over its
   track's on-screen height. The controller is drawn at a fixed size and scaled to the
   viewport with a `transform`, so a 200px track in design pixels became a 151-screen-pixel
   sweep at 1440×900: a third more sensitive than before or on the reference. *Workaround:*
   `height: calc(200px / var(--stage-scale))` on the track. A primitive-level "pixels per
   range" (or a `drag_scale` option) would separate the drag length from the drawing.

2. **There is no fine drag, and no way to add one.** The hand-written knob turned five
   times finer with Shift held. The slider has no such mode, and "a primitive can't be
   extended" (its pointer handling isn't reachable through its api), so this is lost.

3. **The recipe's Shift+wheel doesn't work in Chromium.** Chromium sends Shift+wheel as a
   horizontal scroll: `deltaY` is 0 and `deltaX` carries the notch. The recipe reads only
   `delta_y`, so every Shift+wheel notch turns the knob down. *Fix:* the direction is
   `js.cond((event.delta_y < 0) | (event.delta_x < 0), 1, -1)`. The recipe should do the
   same.

4. **A wheel step commits nothing, and the commit has nowhere to go.** The recipe commits
   wheel steps from `on_value_change` by checking `details["reason"] == "wheel"` in a
   backend handler. Here `on_value_change` is a FunctionVar into the engine, because the
   sound mustn't wait for a round trip, and sending every change to the backend just to
   filter it would flood it during a drag. *Workaround:* the engine sees
   `details.reason === "wheel"` and reports the value 400 ms after the last notch.
   `controller.set_value(..., commit=True)` or `controller.commit()` would keep this in
   UI SDK.

5. **The wheel's range can't come from state.** `numbers.step_by` needs `min` and `max`,
   but a function can't read a state var. The browse knob's maximum is the library's length,
   which is in state. *Workaround:* pass `1e9` and let the slider clamp. The wheel also needs
   one `js.once` per configuration, so `wheel_ref` is `functools.cache`d on
   `(min, max, step, large_step)`. Reading the slider's own range from the controller
   (`controller.get_range()`?) would remove both.

6. **`step_by` snaps to the grid first.** With a wheel step of 2, a knob at 69 goes to 70,
   not 71. That's consistent with UI SDK's keys, but it surprised me: the hand-written knob
   added the step.

7. **The double-click reset bypasses the slider.** `on_double_click` on the root is a
   Reflex trigger, which can't reach the controller made by `js.once`. So it calls the
   engine and commits directly, instead of going through `controller.set_value`. A disabled
   knob would still reset. A way to use a `js.once` value from an event trigger, or a
   `js.function` event handler with access to the element's once-values, would fix it.

8. **The face clips its own shadow.** The recipe's `overflow: hidden` on the control, needed
   to clip the double-height thumb, also clips the knob body's drop shadow at its edge.
   This is slightly visible under the large browse knob. The way out would be to clip the
   thumb with a separate wrapper, which the parts don't offer.

9. **Two expression languages in one component.** The definition's functions build
   `rx.ui.js` expressions (`js.cond`, `|`, `event.delta_y`). The track's render function
   gets a Reflex `Var` (`state.value.to(float)`, `rx.cond`, `.to_string() + "deg"`). They
   look alike but don't mix, and the docs don't say which one a given callback receives.
   Placeholder parameters need a type to satisfy ruff's annotation rule:
   `rx.ui.js.Expr` works, but no example shows it.

10. **Smaller ones:**
    - The accessible name and the value move to the hidden range input. Tests read
      `input_value()` instead of `aria-valuenow`, and drag the face element (`.knob`)
      because the input's box is the clipped thumb.
    - The defaults are now duplicated: client state needs one at compile time, so
      `DEFAULT_PARAMS` in `dj.py` mirrors `DEFAULTS` in `engine.js`.
    - After merging, pyright reported `rx.ui.js` / `primitives` / `core` missing until the
      local, untracked `reflex_components_ui/__init__.pyi` was regenerated with
      `scripts/make_pyi.py`. That's a stale stub in a checkout, not a code issue.

## Metrics

| | |
| --- | --- |
| Python | 1,712 lines: `dj/` 1,695 (with `knob.py` 183) and `rxconfig.py` 17 (after `ruff format`, which wraps long lines). Tests are another 321 lines. Before the knob rebuild: 1,549. |
| JavaScript | 2,569 lines: engine 1,498, synth 421, jog 208, display 178, worklet 152, live 112. Before the knob rebuild: 2,869, with `knob.jsx` at 252. |
| CSS | 1,747 lines (`assets/dj.css`) |
| Production JS, gzipped | 277.3 KB after the merge and the knob rebuild (270.5 KB before). The difference includes the merged rx.ui changes, so it isn't all the knob. Before, the total for the page was 270.5 KB (the largest chunks are the page at 102.8 KB, `entry.client` at 68.0 KB and the rx.ui components at 40.2 KB) |
| Production CSS, gzipped | 18.2 KB (bundled 10.4 KB + `dj.css` 7.8 KB). Fonts are self-hosted woff2 files from `@fontsource-variable`. |
| Track load | About 0.6 s from page load until both decks are ready (synthesis + analysis) |
| Checks | `ruff check`, `ruff format` and `pyright showcase/dj` are clean. 4 Playwright tests pass in production, via `AppHarnessProd` (~22 s) and against a running prod server. |
| Time | About 1 h 10 min for the first build and report; about 40 min for the merge, the two removed workarounds and the knob rebuild |
