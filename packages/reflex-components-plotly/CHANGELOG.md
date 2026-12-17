## v0.11.1a1 (2026-12-16)

### Bug Fixes

- `rx.plotly` no longer logs the "Passing None to a Var that is not explicitly marked as Optional" warning when it gets an optional figure from state, such as `go.Figure | None`. ([#8253](https://github.com/reflex-dev/reflex/issues/8253))


## v0.11.0 (2026-12-09)

### Breaking Changes

- Upgrade Plotly.js and locales to 4.3. MathJax 2, Chart Studio options and source-reference attributes are removed. Mapbox figures keep rendering until Reflex 1.0, but Mapbox paths in buttons, sliders and templates no longer act, `on_relayout` data uses `map.*` keys, and Mapbox-hosted styles no longer load. See the [migration guide](https://reflex.dev/docs/library/graphing/other-charts/plotly/) for the changes to make. ([#7408](https://github.com/reflex-dev/reflex/issues/7408))

### Deprecations

- Deprecate `rx.plotly.mapbox` and Mapbox figures in Reflex 0.12.0 in favor of `rx.plotly.map` with MapLibre traces and `layout.map`. Until removal in Reflex 1.0, `rx.plotly`, `rx.plotly.map` and `rx.plotly.mapbox` render existing Mapbox figures on Plotly.js 4 by renaming their trace types, subplot references and `layout.mapbox` keys, and log a browser warning. ([#7408](https://github.com/reflex-dev/reflex/issues/7408))

### Features

- Add `rx.plotly.map` for MapLibre maps using `scattermap`, `choroplethmap` and `densitymap` traces without a Mapbox access token. ([#7408](https://github.com/reflex-dev/reflex/issues/7408))

### Bug Fixes

- Fix a page crash when `rx.plotly` receives a `None` figure from state while `layout` or the default template is set. ([#7408](https://github.com/reflex-dev/reflex/issues/7408))
- Ship a `py.typed` marker so type checkers such as mypy read the package's bundled `.pyi` stubs instead of treating it as untyped, and mark the names the package root imports as re-exported. ([#7710](https://github.com/reflex-dev/reflex/issues/7710))


## v0.10.0 (2026-10-08)

### Breaking Changes

- Require Python 3.11 or newer; Python 3.10 is no longer supported. ([#7449](https://github.com/reflex-dev/reflex/issues/7449))

### Bug Fixes

- Normalize string Plotly layout titles to the `{"title": {"text": "..."}}` format required by Plotly.js. ([#7226](https://github.com/reflex-dev/reflex/issues/7226))


## v0.9.7 (2026-09-21)

### Bug Fixes

- `rx.plotly(..., id="...")` now reaches the DOM: the `id` prop is rendered as react-plotly.js's `divId`, which is the only id prop the library forwards to its container div. ([#6977](https://github.com/reflex-dev/reflex/issues/6977))

### Miscellaneous

- Avoid redundant frontend dependency installation when using Plotly components. ([#6850](https://github.com/reflex-dev/reflex/issues/6850))


## v0.9.6 (2026-09-11)

### Miscellaneous

- Bump `react-plotly.js` to 4.1.0. ([#7019](https://github.com/reflex-dev/reflex/issues/7019))


## v0.9.5 (2026-08-28)

### Features

- The generated client-only wrapper for each plotly component now carries the component's name, so React DevTools shows `ClientSide(Plot)` instead of an anonymous wrapper. ([#6945](https://github.com/reflex-dev/reflex/issues/6945))

### Miscellaneous

- Internal logging migrated from the legacy console helpers to standard python `logging` per-module loggers. ([#6864](https://github.com/reflex-dev/reflex/issues/6864))


## v0.9.4 (2026-08-04)

### Miscellaneous

- Bumped `react-plotly.js` 2.6.0 → 4.0.0, with `plotly.js` (and its dist-min / locale variants) 3.5.x → 3.7.0. ([#6678](https://github.com/reflex-dev/reflex/issues/6678))


## v0.9.3 (2026-06-25)

### Features

- `rx.plotly` (and its dist variants like `rx.plotly.basic`) now accept a `locale` prop to localize Plotly's number/date formatting and modebar labels. The matching locale data from `plotly.js-locales` is resolved and merged into the chart config at render time, so per-chart locales work without any manual setup. ([#6428](https://github.com/reflex-dev/reflex/issues/6428))
