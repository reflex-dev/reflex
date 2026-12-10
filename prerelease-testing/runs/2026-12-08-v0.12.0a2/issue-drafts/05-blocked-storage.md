<!-- target: new issue in reflex-dev/reflex; labels: release-train, priority: P2 -->
# Blocked localStorage (or a cross-site iframe with third-party cookies blocked) shows "Application Error", and behind it the session bootstrap never connects

## Problem

When the browser denies site storage, reading `window.localStorage` throws a `SecurityError`, and a Reflex app renders only "Application Error":

```
SecurityError: Failed to read the 'localStorage' property from 'Window': Access is denied for this document.
The above error occurred in the <ThemeProvider> component
```

The common trigger is an embedded app. In Chromium with "block third-party cookies" on, a Reflex app in a cross-site iframe gets no storage at all, so every viewer with that setting (or a browser that blocks third-party cookies by default) sees "Application Error" in the frame. Nothing reaches the developer: no server log line, only the frame's own console. A site-data block for the app's own origin does the same.

Not a regression: 0.11.0 shows the same "Application Error". But 0.12 adds a second failure behind it. With ThemeProvider's storage calls guarded, 0.11.0 renders and connects, while 0.12 renders with no error or banner and its socket never connects: `on_mount` scripts never run and no events go through. The session bootstrap in `connect()` reads `window.localStorage` unguarded, and the error is swallowed.

## Repro (0.12.0a2, Chromium)

1. Export an app and serve it on `http://127.0.0.1:3460/` with its backend.
2. Embed it in an iframe on a page served from another origin: a parent page on `http://localhost:3461/` whose iframe loads `http://127.0.0.1:3460/`.
3. Turn on "Block third-party cookies" in the browser profile and load the parent page. The frame shows "Application Error".

Without an iframe: make the `window.localStorage` getter throw a `SecurityError` in an init script and load the app. Drivers (`t5_7794.py`, `d_iframe.py`) and screenshots: [streams/NOTES.md (0.12.0a1)](https://github.com/reflex-dev/reflex/blob/70a69e60ed2706f03434859a3943afbb94736739/prerelease-testing/runs/2026-12-04-v0.12.0a1/streams/NOTES.md) "ISSUES 1", and [deploy_gaps_a2/NOTES.md](https://github.com/reflex-dev/reflex/blob/70a69e60ed2706f03434859a3943afbb94736739/prerelease-testing/runs/2026-12-08-v0.12.0a2/deploy_gaps_a2/NOTES.md) section 4.

## Cause

- `utils/react-theme.js`: `ThemeProvider` calls `localStorage.getItem` / `setItem` in its effects without a try/catch (the same in 0.11.0).
- `utils/state.js`: the session bootstrap reads and writes `window.localStorage` for the session refresh time without a guard (`sessionRefreshStorageKey()` reads around lines 392, 1575, 1675, writes at 1960 and 1979 on main). Synced `rx.LocalStorage` vars also call `localStorage` directly.

## Fix direction

- Wrap storage access in one helper that returns `null` and skips the write when storage is unavailable, and use it in ThemeProvider and the session bootstrap.
- When storage is unavailable, keep the app running without persistence: theme falls back to the default, the session refresh time stays in memory, and `rx.LocalStorage` vars behave like plain state.
- Add a vitest case that makes the `localStorage` getter throw and asserts that `connect()` still connects.
