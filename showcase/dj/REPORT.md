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
playing, a knob and the crossfader by keyboard and by drag (with the audio graph checked
through `window.__dj.state()`), and a hot cue jump, and it requires a console with no
errors or warnings.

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
| Mixer knobs (HI/MID/LOW/FILTER, master, headphones mix/level, browse) | Matched | Drag, wheel and keyboard work, and double-click resets. EQ ranges from a kill to +6 dB. The filter is LPF left of center and HPF right of it, with a dead zone. |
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
  dj/components.py   SDKComponent wrappers (Knob, JogWheel), React wrappers
                     (DeckLive, Stage, Bridge), engine(), client-state helpers
  dj/js/engine.js    the audio engine, its state, and window.__dj.state()
  dj/js/worklet.js   AudioWorklet deck player (source string, loaded via Blob URL)
  dj/js/synth.js     track and sample synthesis
  dj/js/display.js   canvas waveforms
  dj/js/knob.jsx     knob: a UI SDK primitive (definePrimitive + usePrimitive/usePart)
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
- `rx.ui.SDKComponent` wraps the app's own UI SDK primitives, the knob and the jog wheel.
  Both have a slider role and a value, work by pointer drag, wheel and keyboard, and report
  `on_change` and `on_value_commit` to Reflex.

**Custom JS:**

- The engine, the worklet, the synthesizer and the waveform drawing.
- The two primitives.
- Three small React components: `DeckLive` registers an element whose text or canvas the
  engine paints every frame, `Stage` does the scaling, and `Bridge` connects the engine
  and state.
- Delegated listeners for keys that are held (W/O cue preview, A/S/K/L pitch bend, the
  pads, Shift) and for press-and-hold buttons (`data-hold`).

**How a control reaches the sound with no round trip.** `engine("set", "xfader")` in
`components.py` returns a `FunctionStringVar` that imports `dj` from the engine module.
Reflex calls a FunctionVar in an event chain in the browser, with the trigger's arguments
appended. So `rx.ui.slider(on_change=engine("set", "xfader"))` compiles to
`(v, d) => dj.set("xfader", v, d)`. The knob and the jog call the engine from their own
callbacks.

**What state lives where:**

| Where | What |
| --- | --- |
| Engine (`dj` in `engine.js`) | The source of truth for everything that moves: params (knob and fader values), deck positions, cues, loops, sync, shift. |
| Reflex client state (`rx.client_state(..., name=...)`) | Written by the engine (`setClientState`). The rx.ui controls that show it read from here: slider values (`p_xfader`, `p_1_vol`, …), toggle `pressed`, pad `data-lit` and labels, the pad mode, the tab, the library selection, the shift lights. A shortcut that moves the crossfader moves the slider through it. |
| Written straight to the DOM every frame | Times, BPM, pitch, the beat meter and the waveforms (via `DeckLive`), and the jog angle (via the primitive's `live` attributes and a CSS variable). Nothing re-renders at 60 fps. |
| Reflex state (`DJState`) | The library, the track on each deck (the bridge loads it into the engine), and settings kept on release (`commit`) or change (`deck_setting`). They are restored once, at hydration, after a reload. |

## rx.ui friction

These are ordered by how much each cost. Every one is worked around in the app; the
framework is unchanged.

1. **A bound value whose handler refuses the change shows the wrong state for 5 s.** rx.ui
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
   - `rx.ui.tabs.trigger` renders its label twice, the second in an `aria-hidden` span that
     only the look hides. Workaround: `.screen-tab > span[aria-hidden] { display: none }`.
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

6. **Writing a new UI SDK primitive and wrapping it isn't documented.**
   `docs/rx_ui/wrapping_ui_sdk.md` covers wrapping a part UI SDK ships, through
   `SDKComponent.entry(...)`. For the app's own primitive I had to:
   - set `library = f"$/public{rx.asset('js/knob.jsx', shared=True)}"` by hand;
   - add `@ui-sdk/react@<pin>` to `lib_dependencies` myself (`SDKPart` lists only
     `@ui-sdk/core`), importing the pin from `reflex_components_ui.constants`;
   - `rx.asset` every sibling module, including ones Python never imports, or the relative
     imports break.

   An `rx.ui.SDKComponent.local("js/knob.jsx")` helper and a doc section on
   `definePrimitive` + `usePrimitive` would save an hour.

7. **A controlled UI SDK primitive whose value comes from an external store lost updates.**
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

## Metrics

| | |
| --- | --- |
| Python | 1,549 lines: `dj/` 1,532 and `rxconfig.py` 17 (after `ruff format`, which wraps long lines). Tests are another 267 lines. |
| JavaScript | 2,869 lines: engine 1,546, synth 421, knob 252, jog 208, display 178, worklet 152, live 112 |
| CSS | 1,719 lines (`assets/dj.css`) |
| Production JS, gzipped | 270.5 KB in total for the page (the largest chunks are the page at 102.8 KB, `entry.client` at 68.0 KB and the rx.ui components at 40.2 KB) |
| Production CSS, gzipped | 18.2 KB (bundled 10.4 KB + `dj.css` 7.8 KB). Fonts are self-hosted woff2 files from `@fontsource-variable`. |
| Track load | About 0.6 s from page load until both decks are ready (synthesis + analysis) |
| Checks | `ruff check`, `ruff format` and `pyright showcase/dj` are clean. 3 Playwright tests pass in production via `AppHarnessProd` (~17 s) and against the dev server. |
| Time | About 1 h 10 min of wall-clock time in this session, from first opening the reference to the report |
