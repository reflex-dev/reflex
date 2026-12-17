# Release plan: what blocks 0.12.1 and what gets filed

All fix PRs carry the `release-train` label. Finding numbers refer to `FINDINGS.md`.

## Already in flight
| PR | Covers | Gap check |
|---|---|---|
| #8336 | FINDING-001: rxe AuthPlugin and dynamic-route crash | Doesn't touch FINDING-021 (rxe route-arg render, pre-existing). rxe should still forward `*args, **kwargs` in its own repo. |
| #8329 | FINDING-002: sibling floors | Constrains the release order: base and the 4 leaves, then core, then reflex. Doesn't fix PKG-16. |
| #8334 | FINDING-003: prod group-signal exit 1 | A worker exiting before shutdown starts at all is still a race, the same as on 0.12.0. The gunicorn path is unchanged (FINDING-022). |
| #8328 | FINDING-004: dialog untyped submit (deferred to 0.13) | Not covered: a test with two distinct controls, and prod coverage of the silent-warning path. |
| #8330 | FINDING-005 and FINDING-011 (plus O2, O3): otel | An SDK that imports against a newer API but misbehaves gets no warning; pip already reports that conflict. |
| #8326 | FINDING-006: inline toast theme tokens | The panel background can differ under nested themes that switch appearance; the release note was narrowed. |
| #8327 | FINDING-007: Redis auth fail-fast | Doesn't change FINDING-015 (outage timing). |
| #8331 | FINDING-008: PostCSS pin | none |
| #8332 | FINDING-009: `enable_state` message | none |
| #8333 | FINDING-010: `reflex cloud scan` uploads `.db` | Ships with reflex-hosting-cli, independent of the reflex train. Symlinks are out of scope. |

## Fix before release
### Security
- FINDING-010 (#8333): privacy, because app data went to the vendor unexpectedly. It is pre-existing and outside the train, but trivial. The rubric arms are security and trivially small.

### Confirmed regressions
- FINDING-001 (#8336): HIGH. Breaks typical authenticated rxe apps on `pip install -U reflex`.
- FINDING-002 (#8329): stock upgrades never receive the leaf-package fixes.
- FINDING-003 (#8334): exit codes break CI, scripts and systemd units.
- FINDING-004 (#8328): silent loss of form data, a maintainer decision.
- FINDING-005 and FINDING-011 (#8330): zero telemetry after a normal upgrade.
- FINDING-006 (#8326), FINDING-007 (#8327), FINDING-008 (#8331): low, but regressions, and each fix is small.

### High impact and/or trivially small
- FINDING-009 (#8332): a one-message change that is newly reachable on the upgrade path.
- Release-note edits on the train branch (see "Changelog work on the train branch" below): FINDING-012 (`StringVar.replace` migration sentence, moved under breaking changes) and FINDING-013 (a sentence on the #8252 Redis expiry).

## File as issues, fix after release
### reflex-dev/reflex
- FINDING-014: back-to-back `async with self` blocks with no await. Regression, narrow; the fix touches the drain loop.
- FINDING-015: Redis outage takes about 10 s to fail an event. Needs a shared retry budget for acquire and release.
- FINDING-017: keyspace notifications after a Redis restart. Needs a pubsub connect callback; meanwhile, document the server-side setting.
- FINDING-018: esbuild minifier with Tailwind v4. Docs fix.
- FINDING-019: `path_ops.rm` chmod to 0200.
- FINDING-020: AGENTS.md comes from a feature-branch URL. Point it at the default branch; trivial, and it can land any time.
- Every item in FINDING-022: V2, D1, D2, E3, E4 (a namespace arity guard), H2, PKG-16 (mirror the floor in the pyi hook, and fail the build on import errors), gunicorn orphans, the stale Tailwind postcss config, the "bytes" wording, the plugin head-component error, and config enum validation.
- A diagnostic for an event that holds a client's queue for a long time (from FINDING-013).

### reflex-dev/reflex-enterprise
- Make `_init_cookie_dependencies` forward `*args, **kwargs`. Stop patching the private `_init_var_dependency_dicts`; the `get_skip_vars` guard is always true. Add a reflex upper bound, or run CI against reflex pre-releases.
- FINDING-021: an AuthPlugin dynamic route renders without the route arg (pre-existing).
- Pre-existing anomalies:
  - REST handlers see the raw Cookie header in `router.headers`;
  - MCP `client_ip` is 0.0.0.0;
  - ENT-26 returns 405 for POST `/_reflex/mcp` without a trailing slash.

## Decisions needed from a maintainer
1. **Breaking entries in a patch train.** Three entries are breaking:
   - `path_ops.ln` was removed without a deprecation period (#7704). It has no downstream callers, and the 0.12.0 version was broken anyway.
   - reflex-otel has an `opentelemetry-api>=1.37` floor (#8115).
   - `StringVar.replace` is FINDING-012, if it is listed as breaking as recommended.

   **Decided (maintainer, 2026-12-16): keep all three in 0.12.1**, with `StringVar.replace` listed under breaking changes.
2. **FINDING-014**: a narrow regression. **Decided: keep #8252 in 0.12.1, ship a warning plus docs (#8339), and defer the real fix to a lock-ownership redesign (#8340).** #8338 is parked: both of its designs failed adversarial review.
3. **FINDING-016**: the keyword-partial binding change (#8078) is documented. Confirm that it is intended for a patch release.

## Changelog work on the train branch (before the final)
`collapse_prereleases` reuses the a1 sections verbatim. See `reports/RELEASE_NOTES_TODO.md`:
- radix: remove the "Breaking Changes" entry (#8328).
- sonner: reword the toast entry to match #8326.
- root:
  - list `StringVar.replace` under breaking changes, with the migration sentence;
  - add the Redis expiry sentence to the #8252 entry.
- otel (optional): point the #8115 breaking entry at the SDK upgrade guidance.

When you merge main into the train branch, resolve the modify/delete conflicts on fragments by deleting the fragment and editing the CHANGELOG section.

## Suggested sequencing
1. **Merge order.** All of these can land on main in parallel:
   - #8336 (`reflex/state.py`);
   - #8334 (`reflex/utils/exec.py`);
   - #8332 (`reflex/compiler/compiler.py`);
   - #8327 (`reflex/utils/prerequisites.py` and a new module);
   - #8331 (`reflex_base/constants/installer.py`);
   - #8330 (`packages/reflex-otel`).

   #8326 and #8328 both touch `pyi_hashes.json`: merge one, then regenerate the hashes in the other. #8329 (root `pyproject.toml`) can go any time before the next train cut. #8333 goes with the next hosting-cli patch release.
2. Merge main into `r/pre-2026.12.16-49950470818` and apply the changelog hand-edits.
3. Cut 0.12.1a2 in the same three steps: base and the leaves, then core, then reflex.
4. Phase 7: re-run each finding's original repro against the published a2, using the same scripts:
   - `enterprise/src/dynroute`;
   - `sig_matrix.sh`;
   - the dialog-submit and toast drivers;
   - the otel 1.36 SDK venv;
   - the `pip install -U reflex` floor check;
   - the postcss `npm ls`.

   Run a general smoke as well.
5. Release the finals in the same order. Then run a stock `pip install reflex==0.12.1` with no `--pre`: init, run, open in a browser, and confirm the resolved graph is all-final.
