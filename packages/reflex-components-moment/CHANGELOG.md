## v0.10.2a2 (2026-12-09)

No significant changes.


## v0.10.2a1 (2026-12-04)

### Bug Fixes

- Ship a `py.typed` marker so type checkers such as mypy read the package's bundled `.pyi` stubs instead of treating it as untyped, and mark the names the package root imports as re-exported. ([#7710](https://github.com/reflex-dev/reflex/issues/7710))


## v0.10.1 (2026-10-26)

### Bug Fixes

- Expose the `utc`, `calendar`, `from_`, `to`, `ago`, `element`, `fallback`, `filters`, and `renderers` options of `react-moment` 2.x, which previously rendered as CSS, and add `moment_provider` for shared defaults and pooled timers. ([#7591](https://github.com/reflex-dev/reflex/issues/7591))


## v0.10.0 (2026-10-08)

### Breaking Changes

- Require Python 3.11 or newer; Python 3.10 is no longer supported. ([#7449](https://github.com/reflex-dev/reflex/issues/7449))

### Miscellaneous

- Update Moment to 2.31.0, moment-timezone to 0.6.5, and moment-duration-format to 2.3.2. ([#7424](https://github.com/reflex-dev/reflex/issues/7424))


## v0.9.4 (2026-09-11)

### Breaking Changes

- `rx.moment` now fires `on_change` on mount and remount, including for static dates and `interval=0`. Handlers with side effects should account for the initial call and for React Strict Mode invoking it twice in development. ([#7085](https://github.com/reflex-dev/reflex/issues/7085))

### Bug Fixes

- Migrate `rx.moment` to `react-moment` 2.0.2 and include its duration-format dependency. ([#7003](https://github.com/reflex-dev/reflex/issues/7003))
- Keep `rx.moment` locales independent: components without a `locale` render in English even when another component or route imports a different locale. Explicit `locale="en"` also works without importing a nonexistent locale module. ([#7110](https://github.com/reflex-dev/reflex/issues/7110))

### Miscellaneous

- Bump `moment-timezone` to 0.6.3. ([#7019](https://github.com/reflex-dev/reflex/issues/7019))


## v0.9.3 (2026-08-04)

### Bug Fixes

- Make `rx.moment` a `MemoizationLeaf` so a stateful date child is not memo-wrapped, which react-moment parsed like `moment({})` (today at midnight).


## v0.9.2 (2026-06-25)

### Bug Fixes

- `rx.moment` now pins its `moment-timezone` dependency to the exact version `0.6.2` instead of a caret range, keeping frontend installs reproducible. ([#6649](https://github.com/reflex-dev/reflex/issues/6649))
