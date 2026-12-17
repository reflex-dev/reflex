## v0.10.2a2 (2026-12-17)

### Bug Fixes

- An inline toast provider placed inside an `rx.theme` keeps the accent and gray colors, radius, scaling and light or dark appearance of the nearest enclosing theme, so toast styles such as `rx.color("accent", 3)` resolve again. Other CSS variables and styles set on a parent container, including custom styles on the `rx.theme` itself, still do not reach the toasts. ([#8326](https://github.com/reflex-dev/reflex/issues/8326))


## v0.10.2a1 (2026-12-16)

### Bug Fixes

- A toast shown again with the same `id` now shows the title (or Var message) it is given instead of losing it. With a Var message or a description, `title=None` now gives the same toast and fallback alert as leaving `title` out. ([#8249](https://github.com/reflex-dev/reflex/issues/8249))
- Inline toast providers now mount on `<body>` so notifications appear above dialog backdrops. CSS variables defined only on a parent container no longer reach the toasts. ([#8279](https://github.com/reflex-dev/reflex/issues/8279))


## v0.10.1 (2026-12-09)

### Bug Fixes

- Ship a `py.typed` marker so type checkers such as mypy read the package's bundled `.pyi` stubs instead of treating it as untyped, and mark the names the package root imports as re-exported. ([#7710](https://github.com/reflex-dev/reflex/issues/7710))
- Serialize toast action and cancel button styles with the Sonner option names expected by the frontend. ([#7786](https://github.com/reflex-dev/reflex/issues/7786))
- `rx.toast.provider(hotkey=...)` now takes a list of KeyboardEvent keys and codes, such as `["altKey", "KeyT"]`, which is what sonner expects; the previous `str` type was rejected for lists and crashed the page when a string was passed. ([#7824](https://github.com/reflex-dev/reflex/issues/7824))
- `rx.toast.dismiss` now serializes its `id` the same way `rx.toast(id=...)` does. Before, a quote in a string id broke out of the generated JavaScript, so an untrusted id could run script in the browser; an id built from an f-string with a state Var also never matched its toast. ([#8018](https://github.com/reflex-dev/reflex/issues/8018))


## v0.10.0 (2026-10-08)

### Breaking Changes

- Require Python 3.11 or newer; Python 3.10 is no longer supported. ([#7449](https://github.com/reflex-dev/reflex/issues/7449))


## v0.9.4 (2026-09-21)

### Bug Fixes

- Fix `rx.toast` `action` and `cancel` buttons not triggering their `on_click` events when the toast is fired from a frontend event trigger. ([#7157](https://github.com/reflex-dev/reflex/issues/7157))


## v0.9.3 (2026-09-11)

### Miscellaneous

- Bump `sonner` to 2.0.8. ([#7019](https://github.com/reflex-dev/reflex/issues/7019))


## v0.9.2 (2026-08-28)

### Bug Fixes

- Qualify the `dict` return annotation on `ToastProps.dict`, which shadowed the builtin for its own annotation. ([#6846](https://github.com/reflex-dev/reflex/issues/6846))
