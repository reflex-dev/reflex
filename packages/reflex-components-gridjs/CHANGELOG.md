## v0.10.1a2 (2026-12-09)

No significant changes.


## v0.10.1a1 (2026-12-04)

### Bug Fixes

- Ship a `py.typed` marker so type checkers such as mypy read the package's bundled `.pyi` stubs instead of treating it as untyped, and mark the names the package root imports as re-exported. ([#7710](https://github.com/reflex-dev/reflex/issues/7710))
- `rx.data_table` now takes its colors from the app's theme, so it turns dark with `appearance="dark"` instead of staying white. `style`, a string `class_name` and sizing props such as `height` now apply to a div around the table, and plain CSS rules for the grid's classes (such as `td.gridjs-td`) need a more specific selector to override the theme; see [Styling](https://reflex.dev/docs/library/tables-and-data-grids/data-table/#styling). ([#8098](https://github.com/reflex-dev/reflex/issues/8098))


## v0.10.0 (2026-10-08)

### Breaking Changes

- Require Python 3.11 or newer; Python 3.10 is no longer supported. ([#7449](https://github.com/reflex-dev/reflex/issues/7449))


## v0.9.2.post1 (2026-09-21)

### Bug Fixes

- Require `reflex-base >= 0.9.12`. The declared floor was older than the `reflex_base.components.tags.CommonTag` import this package relies on, so a resolver was free to pair it with a `reflex-base` that fails at import time with `ImportError: cannot import name 'CommonTag'`. ([#7268](https://github.com/reflex-dev/reflex/issues/7268))


## v0.9.2 (2026-09-21)

### Miscellaneous

- Annotate `_render` overrides as returning `CommonTag`, the new base of every tag class. ([#7121](https://github.com/reflex-dev/reflex/issues/7121))
