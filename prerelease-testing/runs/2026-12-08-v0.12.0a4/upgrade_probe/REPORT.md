# Upgrade-path probe, reflex 0.11.0 -> 0.12.0a4 (2026-12-09)

Scope: what breaks when a real 0.11 app upgrades, whether the guide (PR #8125 at d6234481) covers it, sibling
resolution, and the 3-wave final publish. Investigation only: nothing filed, nothing pushed. Findings already in
qa-0.12.0a1..a4 are not repeated. Sandbox paths are under /home/user/up (ephemeral); the repro inputs are copied
next to this file.

Verdict: no new blocker in the 0.12 code. One packaging decision (U-1) should be made before wave 1 is dispatched,
because it cannot be undone after the leaf finals are on PyPI. Two guide additions (U-2, U-3) are cheap.

## U-1 (MEDIUM, decide before wave 1): an app pinned to reflex 0.11.0 gets the 0.12 breaking changes anyway

Wave 1 publishes the leaf component finals. They floor `reflex-base >= 0.10.0` (radix, dataeditor: `>= 0.10.1`), and
reflex 0.11.0 / 0.10.1 floor the leaves with no cap. So from wave 1 on, every fresh install of `reflex==0.11.0`
resolves base 0.11.0 + core 0.11.0 + markdown 0.12.0 + plotly 0.11.0 + gridjs 0.10.1 + radix 0.12.0. `reflex run`
writes `reflex==0.11.0` into requirements.txt, so this is the default state of most 0.11 apps: the next Docker build,
CI run or Reflex Cloud redeploy changes behavior without a reflex upgrade. Between wave 1 and wave 3 it is also what
plain `pip install reflex` gives everyone.

Repro (alphas stand in for the finals):

    uv venv --seed --python 3.12 x
    x/bin/pip install --dry-run --pre 'reflex==0.11.0'      # markdown 0.12.0a1, plotly 0.11.0a1, gridjs 0.10.1a1, radix 0.12.0a1; base/core 0.11.0
    uv pip install -p x reflex==0.11.0 plotly pandas $(cat leafpins.txt)
    # run sink.py as an app, node drive.js http://localhost:<port>/ out.json

Observed on reflex 0.11.0 with the new leaves (out-e11new.json) vs pure 0.11.0 (out-e11.json); reflex 0.10.1 is the
same (out-e10new.json):

- `rx.markdown(State.md)`: `<u>under</u>` becomes `under`, `<span id="x1" style="color: red;">` becomes
  `<span id="user-content-x1">` (the #8185 sanitizer). `rx.html` stays unsanitized, since that half lives in core.
- `window.Plotly.version` 3.7.0 becomes 4.3.0 (the #7408 breaking changes: MathJax 2, Mapbox paths, `mapbox://` styles).
- `rx.data_table` picks up the #8098 theme/wrapper change (shipped in a gridjs patch release).

Everything else in the sink app (forms, toasts, recharts, data_editor, radix widgets, code block, moment) is identical,
no import or build failure, no console error. So nothing crashes; the app just renders differently, and the user who
did not upgrade has no guide entry to find. The second app pass confirmed the markdown change independently.

Options: (a) raise `reflex-base` to `>= 0.12.0a1` in reflex-components-markdown and reflex-components-plotly (and
gridjs if the restyle counts) before wave 1, so 0.10/0.11 pins keep resolving markdown 0.10.0 / plotly 0.10.0 /
gridjs 0.10.0; this needs one more alpha of those leaves or goes straight into the finals. (b) ship as is and add a
changelog/guide note that pinned 0.11 apps must also pin those packages. (a) is the only one that protects users who
do nothing. Not a blocker for the 0.12 code, but irreversible once the finals are up.

## U-2 (MEDIUM-HIGH if the build service honors the pin, unverified): `reflex deploy` after a local upgrade

requirements.txt keeps `reflex==0.11.0` after the env is upgraded (0.12 re-inits `.web`, never touches the pin).
`reflex deploy` builds the frontend locally with 0.12 and ships backend.zip with the old pin. A 0.12 frontend on a
0.11 backend is the known dead page (FINDING-038: clicks ignored, no banner). The CLI's only guard is the generic
interactive "Detected difference in requirements.txt and python env" prompt, which fires for any non-freeze file.
Reproduced locally through `reflex.hosting.prepare_deploy()` + `export_for_deploy()` and a 0.12 `--frontend-only`
against a 0.11 `--backend-only`. Not verified: whether the hosted build installs the pin or the `reflex_version`
field the SDK sends. No reflex code change needed: add "update the reflex / reflex-enterprise / xy pins in
requirements.txt or pyproject before `reflex deploy`" to the guide, and ask the hosting side what the build does.

## U-3 (MEDIUM, guide line or small fix): `state_auto_setters=True` ignored unless Reflex loaded the config

    python -W ignore -c "import reflex as rx; rx.Config(app_name='t', state_auto_setters=True)
    class S(rx.State):
        x: int = 0
    print(hasattr(S,'set_x'))"          # 0.11.0: True   0.12.0a4: False

Same when a module does `from rxconfig import config` before defining states and nothing called `get_config()` first:
`AttributeError: type object 'S' has no attribute 'set_x'` at import. `reflex run`, `reflex compile` and
`--backend-only` are fine (the CLI loads the config first). Breaks pytest suites of state classes, scripts, workers
and notebooks that import the app module directly, in apps that kept auto setters on. Calling
`reflex.config.get_config()` first restores it (verified). Not in guide or changelog. Not a blocker.

## Low

- U-4 Stale siblings: every reflex-only upgrade command (pip -U, uv pip -U, `uv lock --upgrade-package reflex`)
  leaves reflex-enterprise 0.9.13/0.9.14 and xy 0.0.9 in place, `pip check` passes, nothing warns. rxe 0.9.13 on 0.12
  mostly works, but the Event Handler API answers HTTP 200 with `{"error": "... No session authorizes this client
  token ..."}`. The guide has the pip command only; the uv equivalent is
  `uv add "reflex>=0.12.0" "reflex-enterprise>=0.9.15" "xy[reflex]>=0.0.10"`.
- U-5 `httpx`/`certifi`/`httpcore` also disappear on an in-place `uv sync` after `uv lock --upgrade-package reflex`
  (uv removes orphans), not only on a "fresh install" as the guide says.
- U-6 `router.session.client_token` is 65 characters without dashes (0.11: a 36-character UUID). Code that parses it
  as a UUID or stores it in a 36-character column breaks. Not in the guide.
- U-7 Upload filenames with `:`, control characters or Windows device names are rewritten on every platform
  (`report 12:30.pdf` -> `report 12_30.pdf`, #8181). In the core changelog, not the guide.
- U-8 `rx.toast.provider(hotkey="altKey")` raises `TypeError` at build (#7824 wants a list). Changelog only.
- U-9 Incidental re-exports gone from old paths with no shim: `reflex.state` (`ComputedVar`, `StateSerializationError`,
  `build_delta`, ...), `reflex.app` (`upload`, `UploadedFilesHeadersMiddleware`, `StaticFiles`),
  `reflex.testing.js_runtimes`, `reflex.istate.proxy` (`Event`, `BaseStateToken`, ...). None used by 30 third-party
  packages, reflex-examples or templates.
- U-10 The `@rx.dynamic` deprecation text lacks "in version 0.12.0".
- U-11 Pre-existing: an app that only uses `rx.get_upload_dir()`/`rx.get_upload_url()` inside an event handler never
  serves `/_upload` (404, both versions); the guide's `rx.download` paragraph reads as if it works.
- U-12 reflex-examples `dalle` breaks on 0.12 (`rx.input(id="prompt_text")` without `name`); fix in the examples repo.
- U-13 Pre-existing rxe: `/_reflex/events/openapi.yaml` 500 without pyyaml; TailwindV4 -> V3 switch on an existing
  `.web` fails the build.

## Clean

- 36 apps upgraded in place (15 reflex-examples, 21 templates; 16 with scripted flows), plus a 700-line 0.11-style app:
  every difference is one the guide describes. `reflex export`, prod runs, fresh installs from the apps' own
  requirements, and a 0.11 database migrated on 0.12 all pass. The guide's fixes (TypedDict bool, `FormData.getlist`,
  `default_value()`, `sanitize=False`, `env_file`) work as written.
- Public API dump of every `reflex`, `reflex_base`, `reflex_components_*` module: no removed `rx.*` name, component
  prop or event trigger; Config defaults unchanged; CLI help for all 53 subcommands byte-identical; no frontend export
  removed from `utils/state.js`. Disk state pickles read both ways.
- rxe 0.9.15 on 0.12.0a4 matches rxe 0.9.13 on 0.11.0 (dev, prod, export; rxe unit suite 1503 passed); rxe 0.9.15 also
  works on reflex 0.11.0. xy 0.0.10 works on both. Hosting CLI: fresh and in-place installs get 0.2.7, all help loads.
- Waves: at no point does a resolver pick an unimportable set. reflex 0.11.0/0.10.1 pin reflex-base exactly, so core
  0.12.0 is never selected for them. Every component module imports on reflex 0.11.0 and 0.10.1 with the new leaves.

## Not covered

The hosted build service (U-2's open half), a real `reflex deploy`/login, `reflex init --template <url>` (proxy blocks
GitHub archives), Windows/macOS, Redis and multi-worker shapes for these apps, Mapbox figures on the mixed 0.11 graph.
