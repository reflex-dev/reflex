## v0.10.1a2 (2026-12-09)

No significant changes.


## v0.10.1a1 (2026-12-04)

### Bug Fixes

- Ship a `py.typed` marker so type checkers such as mypy read the package's bundled `.pyi` stubs instead of treating it as untyped, and mark the names the package root imports as re-exported. ([#7710](https://github.com/reflex-dev/reflex/issues/7710))


## v0.10.0 (2026-10-08)

### Breaking Changes

- Require Python 3.11 or newer; Python 3.10 is no longer supported. ([#7449](https://github.com/reflex-dev/reflex/issues/7449))


## v0.9.2 (2026-08-28)

### Miscellaneous

- Internal logging migrated from the legacy console helpers to standard python `logging` per-module loggers. ([#6864](https://github.com/reflex-dev/reflex/issues/6864))
