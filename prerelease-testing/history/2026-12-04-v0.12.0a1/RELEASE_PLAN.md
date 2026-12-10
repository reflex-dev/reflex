# Release plan — what blocks 0.12.0 vs what gets filed

Based on `FINDINGS.md` (reflex 0.12.0a1, 2026-12-04). Rubric from the prerelease-test skill: fix before release when a
finding is a confirmed regression against 0.11.0, security-relevant, or high impact or trivially small. Each entry
names the arm of the rubric that put it there.

## Already in flight
| Work | Covers | Gap check |
|---|---|---|
| #8130 (merged to the train branch for a2) | FINDING-016 / PKG-05: raises every sibling floor to the train, so `pip install -U reflex` gets sonner's #8018 injection fix, radix #7724/#7786 | It also makes `pip -U` pull plotly 0.11 (Plotly.js 4, breaking). See decision 4. Re-verify the resolved graph on a2. |
| Thread "Keep sessions working over plain HTTP" | FINDING-002: per-request cookie security, plain-named non-Secure cookie only on an insecure transport, one warning per origin. Also fixes the dev-by-LAN-address case (S-4) | Other causes of a dropped cookie (third-party cookie blocking, privacy settings) stay silent unless the optional `session_expected` hint is built. Does not touch FINDING-005. Re-verify on the next alpha with the original repro (`guide/drive_http.py`, sessions `d11_lan.py`, `v_lan_upload.py`). |
| Thread "Fix the 0.12 upgrade guide from QA review" (commits to PR #8125) | Docs for FINDING-004 (#7144), FINDING-006 (#7870 scope), FINDING-005 and S-4 cookie notes, FINDING-017 (old `env.py`), and the rest of `GUIDE_REVIEW.md` | The reflex-base changelog still files #7870 under Performance only, and the root changelog has no line for it. Guide line 22 waits on decision 1. |
| Thread "Fix AG Grid ModelWrapper on Reflex 0.12" (reflex-enterprise, being started) | FINDING-001 (`credentials: 'include'` in rxe `utils.fetch`), FINDING-003 (`name=` on the Add dialog checkbox, bool conversion) | Needs an rxe release; until then, rxe 0.9.14 users on reflex 0.12 hit both. See decision 6. |

## Fix before release

### Security
- **FINDING-008** (`app.modify_state` from a plain thread, executor or `call_soon_threadsafe` runs as `SessionToken.SYSTEM`).
  Arm: security-relevant, because authorization fails open for context-less code. It is not a regression (0.11.0 had no
  enforcement). The decision card in the QA thread asks which way to go (decision 1). Fail-closed shape: build the
  processor's root context with no session, and set SYSTEM only for lifespan tasks (`reflex/app.py:1218-1242`,
  `event_processor.py:365`).

### Confirmed regressions
- **FINDING-001** [reflex-enterprise]: in flight (rxe thread). Arm: regression, high impact (AG Grid ModelWrapper empty in dev).
- **FINDING-002**: in flight (plain-HTTP thread). Arm: regression, high impact, silent.
- **FINDING-003** [reflex-enterprise]: in flight (rxe thread). Arm: regression, silent data loss, trivially small.

### High impact and/or trivially small
- **FINDING-007** (blocked localStorage). Arm: trivially small, and it hides a 0.12-only failure. Guard the
  `localStorage` reads in the session bootstrap (`state.js:1657`, `:1557`, `:1944` at v0.12.0a1) and in ThemeProvider
  (`react-theme.js:59-100`), so an app with storage blocked renders and connects instead of "Application Error".
- **FINDING-009** (short `REFLEX_SECRET_KEY` traceback). Arm: trivially small. Report it the way `_run` reports its
  other config errors: a console error and `SystemExit(1)`.
- **FINDING-010** (mixin warning through deprecated `console.warn`). Arm: trivially small. Use `logger.warning` at
  `reflex_base/vars/base.py:5227`.
- **FINDING-011** (`ImmutableStateError` hint for an `rx.get_state` result). Arm: trivially small. Name the right
  state in the hint (`async with <that state>`).
- **FINDING-012** (`BaseVarShadowsInheritedVarError` says "0.11.0"). Arm: trivially small. One string at
  `reflex_base/utils/exceptions.py:390`.

## File as issues, fix after release

### reflex-dev/reflex
- FINDING-013: an event payload over `max_http_buffer_size` (1 MB) is dropped with no message on either side;
  a named file input in a form sends raw bytes. Pre-existing.
- FINDING-014: `/_upload` returns 500 and a traceback for a `files` part without a filename. Pre-existing.
- FINDING-015: `rx.upload` only inside an app wrap is not detected by a fresh backend-only start. Pre-existing;
  workaround `plugins=[rx.plugins.UploadPlugin()]` (guide item in flight).
- FINDING-017: apps initialized before 0.12 keep their old `alembic/env.py`, so #7958 doesn't reach them. Pre-existing
  shape; guide note in flight; see decision 5.
- FINDING-018: #7905 compile failure is a raw traceback that names neither the var nor the fix.
- FINDING-019: building core from its sdist during an alpha train loses `core/upload.pyi`.
- FINDING-005 if decision 3 keeps the current design: a console hint when the cookie belongs to another app instance.

### reflex-dev/reflex-enterprise
- `use_single_port=True` in dev logs `Unable to find the base Starlette app. Proxying will not be enabled.` through
  a deprecated `console.error`, and the shipped ag_grid demo sets it. Same on 0.11.0.
- Not covered by this pass, worth a run before rxe's next release: MCP (anonymous and OAuth), tokens issued before the
  upgrade (guide claim), the shipped demos (dnd, flow, mantine, map, highcharts, tickets, ag_grid).

### Campaign tooling (testing/prerelease branch)
- `check_wheel_sources.py` needs the `packages/reflex-frontend/src` to `reflex_base/.templates/web` mapping (#7794).

## Decisions needed from a maintainer
1. **FINDING-008**: should context-less code (plain threads, executors) run as SYSTEM? Fail closed (recommended) or
   document it. A decision card is open in the QA thread.
2. **FINDING-004**: the #7144 change is intended and in the changelog. Add a warning at `rx.App()` when a `REFLEX_*`
   variable in `os.environ` disagrees with the loaded config, or rely on the guide entry alone?
3. **FINDING-005**: two copies of one `app_name` on one host share a cookie name, and break each other when their keys
   differ (the default without `REFLEX_SECRET_KEY`). It is documented ("use distinct app_name values"), but it is a
   silent regression. Keep the design, mix the backend origin into the cookie name, or at least log a hint?
4. **#8130 and plotly**: with the raised floors, `pip install -U reflex` brings Plotly.js 4, a breaking change. Intended?
5. **FINDING-017**: the 0.11-era changelog says a stock `env.py` from an earlier release is replaced by the next
   `reflex db` command. The stock 0.11 `env.py` is not replaced on 0.12. Should it be?
6. **Release coupling with reflex-enterprise**: should reflex 0.12.0 final wait for an rxe release with FINDING-001 and
   FINDING-003 fixed, or should the guide's enterprise section name the minimum rxe version?
7. **FINDING-013 detail**: a file input whose `id` equals its `name` now submits the file's bytes instead of the
   `C:\fakepath\...` string (a side effect of #7540). Changelog line, or leave it?

## Suggested sequencing
- In parallel now: plain-HTTP fix (`reflex/session_middleware.py`, maybe `state.js` for the optional hint), the rxe
  fixes (separate repo), the guide PR (docs only).
- Small reflex fixes, one PR each off main, can land in parallel: FINDING-009 (`reflex/reflex.py` /
  `reflex_base/session.py`), FINDING-010 (`vars/base.py`), FINDING-011 (state error message), FINDING-012
  (`exceptions.py`).
- FINDING-007 touches `state.js`'s session bootstrap; land it after the plain-HTTP fix if that fix edits `state.js`.
- FINDING-008 after decision 1; it touches `reflex/app.py` and `event_processor.py`, which the plain-HTTP fix does not.
- On a2: re-run the original repros for FINDING-002, PKG-05/FINDING-016 (resolved graph and the toast injection
  probe), and every fix above; FINDING-001/003 against the next rxe release.
