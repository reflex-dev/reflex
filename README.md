# Sample apps for the review of reflex-dev/reflex#8037

These are the apps and Playwright drivers behind the review of
[#8037](https://github.com/reflex-dev/reflex/pull/8037) ("rx.ui: compiled
component package and JS shell fixes"). The branch is an orphan: it holds only
these files and is not meant to be merged.

Every result below was observed on PR head `0ca47f3b0`, macOS, Node 24,
Chromium, production builds.

## Setup

```bash
# 1. a checkout of the PR head, synced
git fetch origin pull/8037/head && git worktree add ../reflex-8037 FETCH_HEAD
(cd ../reflex-8037 && uv sync && uv run playwright install chromium)
export REFLEX_REPO=$(cd ../reflex-8037 && pwd)

# 2. this branch, anywhere outside that checkout
git fetch origin masenf/pr-8037-review-apps
git worktree add ../review-apps FETCH_HEAD && cd ../review-apps
mkdir -p logs
drive() { n=$1; shift; uv run --project "$REFLEX_REPO" --no-sync python "drive/$n.py" "$@"; }
```

Node 24 must be on `PATH`. `rx.sh <appdir> <command...>` runs a command inside
an app with the PR checkout's environment, and `drive <name> <url> [tag]` runs
one of the Playwright drivers in `drive/`.

| App | What it is | Start it |
|---|---|---|
| `apps/app1` | `rx` and `rx.ui` kitchen sink, `UIPlugin(theme=violet/large)` | `./rx.sh apps/app1 reflex run --env prod --backend-port 8101` |
| `apps/app2` | Adversarial mixes: overlays nested both ways, styles, forms. Radix theme teal / radius none, default `UIPlugin()` | `./rx.sh apps/app2 reflex run --env prod --backend-port 8103` |
| `apps/app3` | Legacy Radix app with **no** `rx.ui`; toasts come from a helper under `vendor/site-packages` | `./rx.sh apps/app3 reflex run --env prod --backend-port 8104` |
| `apps/app4` | No `rx.State`, `rx.App(enable_state=False)`, `rx.ui` only | `./rx.sh apps/app4 reflex run --env prod --backend-port 8105` |

## Repros

### Toasts fall back to plain notices in an existing app (app3)

```bash
./rx.sh apps/app3 reflex run --env prod --backend-port 8104 > logs/app3.log 2>&1 &
grep -o "refs\['__toast'\][^;]*" apps/app3/.web/app/root.jsx   # refs['__toast'] ??= plainToast
drive app3 http://localhost:8104 prod
```

Observed:

```
   sonner toasts: 0 | plain notices: 1
[warning] The toaster is not part of this build, because no use of rx.toast was found when the app was compiled, so a plain notice is shown instead. Pass toaster=rx.toast.provider() to rx.App to include it.
```

The patterns the scan misses, without a browser:

```bash
(cd probe/toastapp && uv run --project $REFLEX_REPO --no-sync python probe.py)
```

```
h_direct           toaster bundled: True
h_const            toaster bundled: False    # SAVED = rx.toast.success("Saved") at module level
h_const_attr       toaster bundled: False    # notices.SAVED
h_dict             toaster bundled: False    # BY_KIND[kind]("done")
h_partial          toaster bundled: False    # functools.partial(rx.toast.warning, ...)
h_instance_attr    toaster bundled: True
h_alias            toaster bundled: False    # getattr(rx, "to" + "ast")
```

### A click before hydration toggles a native popover twice (app3)

```bash
drive app3_early http://localhost:8104
```

The driver holds back every `assets/*.js` request, clicks, then releases them.
Each tuple is `(hydrated_at_click, popover_open_after_click, count_at_end,
popover_open_at_end)`:

```
click #inc before hydration, cpu x1:  [(False, False, 'count: 1', False), ...]   # replayed once: correct
click #pop-btn before hydration, cpu x1: [(False, True, 'count: 0', False), ...] # opened natively, closed by the replay
```

`#pop-btn` is `<button popovertarget="pop">`. It ended closed in 12 of 12 runs
(CPU x1, x4, x10).

### Radix overlays inside `rx.ui.dialog` ignore the mouse (app2, `/overlays`)

```bash
./rx.sh apps/app2 reflex run --env prod --backend-port 8103 > logs/app2.log 2>&1 &
drive app2_overlays http://localhost:8103 prod
```

```
FAIL A1 radix select inside ui dialog picks and dialog stays      (picked: stays empty)
FAIL A2 radix menu inside ui dialog                               (on_click never fires)
FAIL A3 radix popover input inside ui dialog takes focus/typing   (click times out)
PASS A4 Escape closes radix select only, ui dialog stays
PASS B1 ui select inside radix dialog picks and dialog stays
PASS B2 ui menu inside radix dialog
PASS B3 ui popover input inside radix dialog takes focus/typing
FAIL B4 Escape closes ui select only, radix dialog stays          (the dialog closes too)
PASS B5, C, D1-D4, E, F, G
```

`drive app2_inert http://localhost:8103` prints the `inert` / portal chain for
the Radix option that cannot be clicked.

### A default `UIPlugin()` recolours Radix components (app2, `/styles`)

`rxconfig.py` sets `RadixThemesPlugin(theme=rx.theme(accent_color="teal", radius="none"))`.

```bash
drive app2_styles http://localhost:8103 prod
```

```
ui btn default bg: rgb(0, 144, 255) radius: 4px | radix btn bg: rgb(0, 144, 255) radius: 4px
```

The Radix `rx.button` should be teal with square corners.

### The codemod turns `rx.toast` calls into ones that raise (app3)

```bash
rm -rf apps/app3m && mkdir apps/app3m && cp -R apps/app3/app3 apps/app3/rxconfig.py apps/app3/vendor apps/app3m/
find apps/app3m -name __pycache__ -prune -exec rm -rf {} +
./rx.sh apps/app3m python -m reflex_components_ui.migrate . > logs/migrate.log 2>&1
./rx.sh apps/app3m reflex run --env prod --backend-port 8106 > logs/app3m.log 2>&1 &
drive cmp3                       # needs app3 on 8104 and app3m on 8106; clicks #save in both
grep -n TypeError logs/app3m.log
```

```
TypeError: _options() got an unexpected keyword argument 'close_button'
```

The codemod rewrote
`rx.toast.success(..., close_button=True, action={"label": "Undo", "on_click": ...})`
to `rx.ui.toast.success(...)` and reported nothing about it. The call sits in
`vendor/site-packages/thirdparty_notify`, which also shows the codemod walking
a vendored directory. `logs/migrate.log` repeats the SitemapPlugin warning 38
times.

`cmp3` also prints the geometry and transfer sizes of both apps: identical
boxes, CSS 82,575 B before and 8,218 B after, JS 257,092 B before and
266,408 B after.

### `hasattr(rx, "ui")` raises without the extra

```bash
(cd probe && uv run --project $REFLEX_REPO --no-sync python noextra.py)
```

```
OK   'ui' in dir(rx): True
ERR  hasattr(rx, 'ui'): ModuleNotFoundError: `rx.ui` requires the reflex-components-ui package, which is not installed. Install it with `pip install 'reflex[ui]'`.
ERR  getattr(rx, 'ui', None): ModuleNotFoundError: ...
ERR  hasattr(rx.plugins, 'UIPlugin'): ModuleNotFoundError: No module named 'reflex_components_ui.plugin'; 'reflex_components_ui' is not a package
```

## Things that work

- `drive app1 http://localhost:8101 prod`: all steps pass, console clean.
- `drive app2_rest http://localhost:8103 prod`: forms in both directions
  (`rx.form` with `rx.ui` controls, `rx.ui.form` with Radix controls),
  controlled inputs, a stateless page inside a stateful app.
- `drive app4 http://localhost:8105 prod-nostate`: no websocket; client state,
  both toasts, clipboard, focus, scroll, redirect, colour mode.
- `drive hmr http://localhost:3102 $PWD/apps/app1/app1/app1.py` against
  `./rx.sh apps/app1 reflex run --frontend-port 3102 --backend-port 8102`: hot
  reload compiles new styles and new component kinds, and recovers from a
  `StyleError`. The driver edits `app1.py` and restores it when it exits.
- `(cd probe && uv run --project $REFLEX_REPO --no-sync python p1.py)`: which
  Radix-style props `rx.ui` accepts and the `StyleError` each rejected one gives.

## Notes

- `apps/app2/app2/app2.py` returns `rx.ui.badge(...)` from an `@rx.var` without
  `color_scheme`. With a literal `color_scheme="green"` there, compiling fails
  with `StyleError: rx.ui.badge: color_scheme cannot be applied to a component
  rendered from state`.
- The `css` through spread props issue is not in these apps; the open review
  thread on `templates.py` has its repro.
