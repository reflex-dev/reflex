# guide_claims_a2 — 0.12 upgrade guide behavior claims in real apps (0.12.0a2 vs 0.11.0)

CLUSTER: guide_claims_a2
ARTIFACTS: /home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a2/guide_claims_a2/ (NOTES.md has every rerun command)

## Summary
Two apps were built from the guide (PR #8125 @ 51c853c14): `guideapp`, covering var ops, backend vars, og:image, data_table, event arguments, forms, background tasks and @rx.dynamic, and `gplot`, covering Plotly.js 4. Both ran in Chromium on 0.12.0a2 and 0.11.0, dev and prod. A stock-pip a2 venv covered HTTPX2, and a 0.11 to a2 upgrade in place covered plotly. The behavior claims hold as the guide states them, including every error text it quotes. No a2 regression was found.

The deviations are:
- One pre-existing functional bug: in prod, `rx.plotly`'s `on_relayout` never reaches the backend. Dev works. 0.11.0 prod behaves the same.
- Six low items, mostly guide wording:
  - The backend-var truth-test claim is wrong for `rx.cond(State._secret, ...)`.
  - The mixin-var error names a different fix than the guide lists.
  - `title()` still differs from Python for ǆ and ß.
  - "on_relayout data" is not reachable from a stock handler.
  - The StateProxy wording is off ("other names still import", "isinstance ... always false").
  - The 0.11 DOM attribute was `data-urlcode`, not `data-urlCode`.
  - The None-figure plotly fix still warns at compile.

## Issues
1. **rx.plotly `on_relayout` never reaches the backend in a prod build (dev works)**. MEDIUM, regression no, since pre-existing.
   Repro: copy `DEST/gplot`, run it in prod with `guide_claims_a2-new` (`--env prod --frontend-port 3705 --backend-port 3705`), then `drive_gplot.py http://localhost:3705 out.json` and `probe_relayout.py http://localhost:3705 /map p-map`.
   `plotly_relayout` fires in the browser with `map.center, map.zoom, ...`, but the state never changes: `#relayout-keys` stays empty and `rx.plotly.mapbox`'s plain-handler count stays 0. In dev the same gestures give `map.*` keys and counts 2-3. 0.11.0 behaves the same: prod count 0, dev count 2.
   Only map figures (Mapbox/MapLibre) were tested. A button on the same page works in prod.
   Evidence: `DEST/logs/a2-prod-relayout-probe.txt`, `DEST/out/plot/{new-dev,new-prod,new-prod2,prev-prod,upg-before}.json`.
2. **Guide "Backend vars in the UI": the truth-test claim is wrong, and the mixin error names a different fix**. LOW (docs).
   The guide says "comparing it with a value or truth-testing it, which on 0.11 gave a plain `False` or `True`, so `rx.cond` always took the same branch".
   On 0.11.0, `rx.cond(State._secret, ...)` already failed the build with the identical `BackendVarFormatError` (0.11.0 CHANGELOG #7651). Only a Python-level truth test (`rx.text("T") if State._secret else ...`, always `Truthy`) and the comparison (always `No match`) built on 0.11.
   The guide also says "...so does a var read from a mixin state... The error names the var and the fix: a regular state var..., `State._secret.default_value()`..., or `ClassVar[...]`". The mixin case actually prints `Var 'CountMixin.mcount' is declared on a mixin state, which has no frontend vars. Access it through a state that includes the mixin instead. To print or log the field itself in server code, use repr().`
   Correction: "That includes comparing it with a value, which on 0.11 gave a plain `False`, and a Python truth test such as `x if State._secret else y`, which on 0.11 was always true, so the page always showed the same branch." Then: "A var read from a mixin state instead of a state that includes the mixin raises it too, with an error that says to read it through that state."
   Optionally add that on 0.11 `on_load=State._secret` built and then logged `ValueError: Unexpected event type, <class 'reflex_base.vars.base.Field'>.` on every page load.
   Repro: `run_bad.sh guide_claims_a2-new`, `GC_KW=0 run_bad.sh guide_claims_a2-prev`, and `GC_BAD=compare,pytruth,onload` on 0.11 dev with `drive_bad.py`.
3. **`title()` still differs from Python for characters whose title case is not their upper case**. LOW, regression no, since pre-existing.
   - `"ǆemal".title()` renders `Ǆemal`; Python gives `ǅemal`.
   - `"ßa x".title()` renders `SSa X`; Python gives `Ssa X`.

   This holds for literals and for state vars, dev and prod. `capitalize()` matches Python for both strings on a2 (`ǅemal`, `Ssa x`), so the two methods disagree. The a2 docstring of `StringVar.title` admits the ß case; the guide ("Var operations follow Python") does not.
   Correction: add to the title bullet "except characters whose title case differs from their upper case, such as ǆ or ß, which `title()` upper-cases".
   Evidence: `DEST/out/new-dev.json` `varops.mismatches`.
4. **Guide/changelog "`on_relayout` data uses `map.*` keys": a stock handler never gets that data**. LOW (docs), since pre-existing.
   `Plotly.on_relayout` is declared `EventHandler[no_args_event_spec]` on both versions, so a handler receives no event data. The `map.*` keys (0.11: `mapbox.*`) were observable only through a subclass that redeclares `on_relayout: rx.EventHandler[rx.event.passthrough_event_spec(dict[str, Any])]` (`gplot.py` `RelayoutPlotly`), or from JS.
   Correction: "JavaScript that reads `plotly_relayout`, or a component that passes its data to Python, now gets `map.*` keys."
5. **Guide "State locks in background tasks": the StateProxy wording**. LOW (docs).
   - The guide says "its other names still import". The 0.11.0 module also exported `BaseStateToken`, `Event`, `EventContext`, `Field`, `MethodType` and `Sequence`, which no longer import from `reflex.istate.proxy` on a2 or a1.
   - The guide says "`isinstance(self, StateProxy)` ... is always false". Nothing in reflex or reflex_base exports `StateProxy` any more (`from reflex.istate.proxy import StateProxy` gives `ImportError: cannot import name 'StateProxy' from 'reflex_base.state.proxy'`), so the check fails at import and is never reached.

   Correction: "Code that imports them fails with `ImportError`; remove the import, and with it an `isinstance(self, StateProxy)` check used to tell a background task from a handler: nothing replaces it." Evidence: `py/probe_imports.py`.
6. **Guide "data-* and aria-*": the old name**. LOW (docs).
   The guide says it rendered `data-urlCode`. In the 0.11 DOM the attribute is `data-urlcode` (the browser lower-cases React's `data-urlCode`), and the 0.11 dev console logs `React does not recognize the data-urlCode prop ... spell it as lowercase data-urlcode`. The CSS-selector advice is right: `[data-urlCode="en"]` matched on 0.11 and does not match on a2. Correction: "where it rendered `data-urlcode`".
7. **The fixed None-figure case still warns at compile**. LOW, since pre-existing.
   `rx.plotly(data=State.fig)` with `fig: go.Figure | None = None` logs `Warning: Passing None to a Var that is not explicitly marked as Optional (| None) is deprecated. Passed ...fig_none... of type plotly.graph_objs._figure.Figure | None to <class 'plotly.graph_objs._figure.Figure'>.` on a2 and 0.11. This is the case plotly 0.11.0a1 says is fixed. The page itself works on a2. On 0.11 the prod build fails prerendering it: `TypeError: Invalid value used as weak map key` in mergician (`DEST/logs/011-prod-none-prerender.txt`).

## Reverified
None from FINDINGS.md: this cluster checked guide claims, not a1 findings.

## Not covered
- a1 was not run in the browser. Every a2 deviation also reproduced on 0.11.0, and the docs items do not depend on the version.
- Map tiles are blocked by the sandbox. Not exercised: `mapbox://` styles, buttons, sliders and templates with Mapbox paths, MathJax, and Chart Studio.
- `on_relayout` in prod was tested on map figures only.
- No Firefox or WebKit run: Safari's attribute-casing and cookie behavior differ.
