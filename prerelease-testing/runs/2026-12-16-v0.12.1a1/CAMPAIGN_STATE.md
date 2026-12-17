# Campaign state — 0.12.1a1 pass on the reflex 0.12.1 train (2026-12-16)

## What is under test
- **reflex 0.12.1a1 + reflex-base 0.12.1a1 + reflex-components-core 0.12.1a1**, released from
  `r/pre-2026.12.16-49950470818` at `1ab833f30` (tag `v0.12.1a1`). The train was materialized in three steps
  (base and leaves → core → reflex), so three `r/pre-2026.12.16*` branches exist; the tagged head above is the one under test.
- Other packages re-released on this train: reflex-components-radix 0.12.1a1, reflex-components-sonner 0.10.2a1,
  reflex-components-dataeditor 0.10.3a1, reflex-components-plotly 0.11.1a1, reflex-otel 0.2.2a1.
  Released as finals from main just before (not alphas, but new since 0.12.0): reflex-hosting-cli 0.2.9,
  reflex-workflow 0.2.1, reflex-feedback 0.1.0. Everything else is unchanged.
- `check_release_versions.py --ref v0.12.1a1`: **22/22 published** (wheel + sdist).
- Preflight (orchestrator): all 64 changed Python source files byte-identical between the tag and `$SB/envs/new`; the
  7 changed `reflex-frontend/src` files are byte-identical to `reflex_base/.templates/web/` in the wheel. Blank app
  smoke clean in dev and prod (Chromium, 4 channels).
- Published `reflex` wheel pins `reflex-base==0.12.1a1` and `reflex-components-core>=0.12.1a1`, but keeps OLD floors on
  the other re-released siblings: `radix>=0.12.0`, `sonner>=0.10.1`, `dataeditor>=0.10.2`, `plotly>=0.11.0`.
  `reflex-components-radix 0.12.1a1` requires only `reflex-base>=0.10.1`, `reflex-components-core>=0.10.1`.
  Mixed graphs (new leaf on old base, old leaf on new base) are therefore installable: the `packaging` item tests them.
- **reflex-enterprise 0.10.0** from PyPI (`new-ent`, `prev-ent`; run its apps with `CI=true`).

## What changed since 0.12.0
Read the top entry of every CHANGELOG.md at the tag (`git -C <checkout> show v0.12.1a1:CHANGELOG.md`,
`packages/<pkg>/CHANGELOG.md`). Breaking entries in a PATCH train (maintainer attention):
- `reflex.utils.path_ops.ln` removed (#7704) with no deprecation period.
- radix: buttons inside `rx.dialog.close` / `rx.alert_dialog.action` now need `type="submit"` to submit a form (#8233).
- reflex-otel: `opentelemetry-api>=1.37` floor (#8115).

Highest-risk changes (what to hunt):
| PR | Change | Risk |
|---|---|---|
| #8187 | `router.session.backend_url` (client-reported), `BackendEndpointVar`, backend resolves `rx.download`/`rx.redirect` URLs; frontend `_download` no longer parses upload URLs | Client-controlled URL used server-side (open redirect / injection / SSRF-ish), exported frontends, proxies, enterprise REST/MCP parity |
| #8252 | tasks spawned by a regular handler can `async with self` under its lock; event result waits for them | Deadlocks, lost updates, ordering, background tasks, Redis lock |
| #8224 | linked `rx.SharedState` substates sync; private values on `_unlink()` | Leaking private values across clients, missed updates, Redis |
| #6126 | `rx.get_token_manager().when_token_disconnects()` / `when_session_disconnects()` | Never fires / fires early / leaks waiters, Redis token manager, multiple tabs |
| #8234 | oversized events refused in browser with toast | False positives near 1 MB, uploads, paste, otel span |
| #8011 | raising frontend computed var no longer breaks hydration | Error reporting storms, `on_load` ordering, is_hydrated |
| #8269 | computed var dependency on route args via `get_state`; perf of dynamic routes | Missed or extra recomputes |
| #8078 | `EventCallback` passed through state events; partial by keyword | Arg binding regressions for existing handlers |
| #8271 | pointer events pass `detail` | Existing handlers with fixed arity, `rx.memo`, lambdas |
| #8233 | dialog close submits form | Existing apps relying on close-without-submit; validation; reduced motion |
| #8175 | one shared RadixThemesColorModeProvider | Color mode toggling, memo, multiple pages |
| #8279/#8249 | sonner inline toasts portal to `<body>`; same-id title | Styling (CSS vars), dialogs, z-order |
| #8138/#8105/#8085 | redis retry/backoff, oplock ident, disk manager atomic writes | Failover, restarts, Windows-style paths |
| #8015/#8016/#8296/#8049 | css minifier, scroll restoration, plugin head components, re-exports | Prod builds, export, plugin ordering |
| #8136/#8205/#8264/#8284/#8285 | StringVar replace/title/strip, mapping error, deterministic compile | Behavior changes in rendered strings |
| #7882/#7630/#8237/#8307 | duplicate route rejection, enable_state=False check, stale marker, init while running | False positives rejecting valid apps |
| #7874/#7891/#8268 | db metadata merge, alembic hints, makemigrations | Valid multi-base apps refused |
| #7906/#7886/#8221/#8219/#8218/#8265/#8216/#8217 | CLI/lifecycle/session messages and redirects | Message accuracy, proxies (Codespaces) |
| #7780/#8292 | AppHarness stop/freeze | Downstream test suites |
| #8317 | Vite 8.3.8 | `.web/package.json`, dev/prod builds |

## Findings to re-verify (from `REGISTRY.md`'s "Re-verify on every pass"; positive control first where one exists)
Assigned per item below. Known-open rows in REGISTRY.md are NOT re-reported unless they changed.

## Items and ports (explore *i* = 3100+40i…+19 / 8100+40i…+19; its verifier = 3600+40i…+19 / 8600+40i…+19)
| i | item | covers | model |
|---|---|---|---|
| 0 | `sessions-urls` | #8187 #8216 #8217 #8218 #8219 #8221 #8265; re-verify SESS-01/09, SESS-06/16 (caddy), SESS-16 fixation | Fable |
| 1 | `events-locking` | #8252 #6126 #8276 #8078 #8271 #8234 #8242; re-verify STATE-46/47, EVT-06, EVT-02 | Fable |
| 2 | `shared-redis` | #8224 #8138 #8105 #8085; re-verify EVT-04, STATE-48, SESS-05 | Opus high |
| 3 | `hydration-computed` | #8011 #8269 #8029; re-verify HYD-01/02, HYD-08/09 | Opus high |
| 4 | `vars-compiler` | #8136 #8205 #8264 #8284 #8285 #7630 #7882 #7897 #8260 #8270 #8259 #6722; re-verify STATE-05, STATE-11..19 | Opus medium |
| 5 | `components` | radix #8233 #8175, sonner #8249 #8279, dataeditor #8040 #8059, plotly #8253; re-verify CMP-31, CMP-11 | Opus high |
| 6 | `build-plugins-cli` | #8015 #8016 #8296 #8049 #8317 #8237 #8307 #7906 #7886 #8272; export; re-verify CLI-16 | Opus medium |
| 7 | `db-harness-breaking` | #7874 #7891 #8268 #7780 #8292 #7704 (breaking surface, downstream grep); re-verify PKG-09/08 | Opus medium |
| 8 | `upgrade` | reflex-examples 0.12.0 → 0.12.1a1 in place + cold; third-party packages | Opus high |
| 9 | `enterprise` | rxe 0.10.0 demos on new vs prev; name grep; backend_url/session parity on REST/MCP; re-verify ENT-16, ENT-29, ENT-30, ENT-42 | Opus high |
| 10 | `packaging` | `.pyi` audit, sdist rebuilds, mixed sibling graphs, stock pip, hosting-cli 0.2.9, feedback 0.1.0 / workflow 0.2.1 on the new reflex | Opus medium |
| 11 | `otel-workflow` | reflex-otel 0.2.2a1 (#8115 #8111 #8117 #8118 #8234 span) with reflex-workflow 0.2.1 | Opus medium |
Orchestrator smoke: 3050–3059 / 8050–8059.

## Environment
- `SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa`
- Venvs (READ-ONLY): `new` (reflex[db]==0.12.1a1), `prev` (0.12.0, every sibling held to 0.12.0's upload time — verified
  all-0.12.0-era), `driver` (playwright 1.66, httpx, websockets), `new-ent` / `prev-ent` (+ reflex-enterprise[mcp]==0.10.0).
- Helpers: `$SB/bin/srv_start.sh`, `$SB/bin/srv_stop.sh` (see the macOS section of AGENT_BRIEF.md).
- Checkout for reading: `/Users/masenf/.t3/worktrees/reflex/t3-3447aeb4-ce92a5063179c17e` (tags fetched).
- Fixtures/registry: `$SB/../tp/prerelease-testing/` (= worktree of branch `testing/prerelease`).
- Artifacts: `$SB/../tp/prerelease-testing/runs/2026-12-16-v0.12.1a1/<item>/`.
