## v0.12.0a2 (2026-12-09)

No significant changes.


## v0.12.0a1 (2026-12-09)

No significant changes.


## v0.10.1a2 (2026-12-08)

### Breaking Changes

- `rx.markdown` now sanitizes raw HTML in markdown that depends on state with `rehype-sanitize`, using GitHub's schema: scripts, event handlers, iframes, `style` attributes and other markup outside it are removed, and element ids gain a `user-content-` prefix. Literal markdown written in the app still renders raw HTML as is. To keep rendering trusted dynamic markdown unchanged, pass `sanitize=False`, e.g. `rx.markdown(State.trusted_markdown, sanitize=False)`; `sanitize=True` sanitizes literal markdown too. ([#8185](https://github.com/reflex-dev/reflex/issues/8185))


## v0.10.1a1 (2026-12-04)

### Bug Fixes

- Ship a `py.typed` marker so type checkers such as mypy read the package's bundled `.pyi` stubs instead of treating it as untyped. ([#7710](https://github.com/reflex-dev/reflex/issues/7710))


## v0.10.0 (2026-10-08)

### Breaking Changes

- Require Python 3.11 or newer; Python 3.10 is no longer supported. ([#7449](https://github.com/reflex-dev/reflex/issues/7449))


## v0.9.4.post1 (2026-09-21)

### Bug Fixes

- Require `reflex-base >= 0.9.12`. The declared floor was older than the `reflex_base.components.tags.CommonTag` import this package relies on, so a resolver was free to pair it with a `reflex-base` that fails at import time with `ImportError: cannot import name 'CommonTag'`. ([#7268](https://github.com/reflex-dev/reflex/issues/7268))


## v0.9.4 (2026-09-21)

### Miscellaneous

- Annotate `_render` overrides as returning `CommonTag`, the new base of every tag class. ([#7121](https://github.com/reflex-dev/reflex/issues/7121))


## v0.9.3 (2026-06-03)

### Miscellaneous

- Updated markdown custom-code collection to use the new `rx.memo` component API instead of the removed `CustomComponent` handling. ([#6517](https://github.com/reflex-dev/reflex/issues/6517))
