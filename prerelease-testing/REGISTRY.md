# Pre-release findings registry

Every finding recorded by the eight pre-release QA campaigns (reflex 0.9.9a1 → 0.10.0a5), deduplicated, with its
status as of the released **reflex 0.10.0** (tag `v0.10.0`, 2026-10-08) and **reflex-enterprise 0.9.7** (tag `v0.9.7`).
Section 10 adds the **0.12.0 cycle** (0.12.0a1 → 0.12.0, 2026-12-04 → 2026-12-10) with statuses as of the released
**reflex 0.12.0** and **reflex-enterprise 0.9.15**, and lists which earlier rows that cycle re-verified. Section 11 adds
the **0.12.1 cycle** (0.12.1a1 → 0.12.1, 2026-12-16 → 2026-12-17) with statuses as of the released **reflex 0.12.1**. The rows of
sections 1-9 were not otherwise re-checked after 0.10.0. The 0.10.1 pass (findings `R101-NN`,
`history/2026-10-23-v0.10.1a1/`) was never folded into rows, and no pass was recorded for 0.11.0.
Issue and PR states were checked on GitHub on 2026-10-09 (reflex-dev/reflex, reflex-dev/reflex-enterprise,
reflex-dev/reflex-chat, plus a search of reflex-dev/reflex-examples). Fix versions come from the `v0.10.0` changelogs
(root, `packages/*/CHANGELOG.md`) and the reflex-enterprise `v0.9.7` changelog.

## Contents

1. [Reading this registry](#reading-this-registry) — ID scheme, campaign keys, status legend
2. [Summary](#summary)
3. [Hydration and browser storage](#1-hydration-and-browser-storage-hyd)
4. [State class model](#2-state-class-model-state)
5. [Events and background tasks](#3-events-and-background-tasks-evt)
6. [Enterprise](#4-enterprise-ent)
7. [Install and packaging](#5-install-and-packaging-pkg)
8. [CLI and lifecycle](#6-cli-and-lifecycle-cli)
9. [Components and compiler](#7-components-and-compiler-cmp)
10. [Third-party packages and example apps](#8-third-party-packages-and-example-apps-tp)
11. [Docs and changelogs](#9-docs-and-changelogs-doc)
12. [The 0.12.0 cycle](#10-the-0120-cycle-reflex-0120a1--0120-2026-12-04--2026-12-10) — SESS area and new rows of every area
13. [The 0.12.1 cycle](#11-the-0121-cycle-reflex-0121a1--0121-2026-12-16--2026-12-17)
14. [Refuted and reclassified claims](#refuted-and-reclassified-claims)
15. [Untriaged cluster observations](#untriaged-cluster-observations)
16. [Harness lessons](#harness-lessons-not-product-findings)
17. [Re-verify on every pass](#re-verify-on-every-pass)

## Reading this registry

**Registry ID.** `AREA-NN` (HYD, STATE, EVT, ENT, PKG, CLI, CMP, TP, DOC). One row per distinct defect; every ID a
campaign gave it is listed as an alias.

**Campaign keys** (used in the *First seen*, *Aliases* and *Repro* columns). Repro paths are relative to the archive
root (the original campaign trees, preserved on branch `claude/reflex-prerelease-testing-t0sd90` at `008ce80ef`);
the top-level documents of each campaign are also copied into `history/<dir>/`.

| key | campaign | archive path prefix | `history/` dir | baseline stable |
|---|---|---|---|---|
| `99` | reflex 0.9.9a1 (+ rxe 0.9.4), 2026-08-27 | `prerelease-testing/2026-08-27-v0.9.9a1/` | `2026-08-27-v0.9.9a1` | 0.9.8 |
| `911` | reflex 0.9.11a1 (+ rxe 0.9.5), 2026-09-10, incl. published-a2 validation | `prerelease-testing/2026-09-10-v0.9.11a1/` | `2026-09-10-v0.9.11a1` | 0.9.10.post2 |
| `912` | reflex 0.9.12a1 (+ rxe 0.9.5 / 0.9.6a1), 2026-09-18, incl. Phase 7 on a2 | `prerelease-testing/2026-09-18-v0.9.12a1/` | `2026-09-18-v0.9.12a1` | 0.9.11.post1 |
| `A1` | 0.10.0a1 exploration (+ rxe 0.9.7a2…a4), 2026-10-05 | `prerelease_testing/2026-10-05/` | `2026-10-05-v0.10.0a1` | 0.9.12 (+ rxe 0.9.6) |
| `F` | 0.10.0a1 gap validation, 2026-10-06 | `prerelease_testing/2026-10-06/` | `2026-10-06-v0.10.0a1-gaps` | 0.9.12 |
| `N` | 0.10.0a2 re-verification, 2026-10-07 | `prerelease_testing/2026-10-07/` | `2026-10-07-v0.10.0a2` | 0.9.12, 0.10.0a1 |
| `A3` | 0.10.0a3 (+ rxe 0.9.7a5), 2026-10-07 | `prerelease_testing/2026-10-07-a3/` | `2026-10-07-v0.10.0a3` | 0.9.12, 0.10.0a2 |
| `A4` | 0.10.0a4, 2026-10-08 | `prerelease_testing/2026-10-08-a4/` | `2026-10-08-v0.10.0a4` | 0.9.12, 0.10.0a3 |
| `A5` | 0.10.0a5 (final pre-release pass), 2026-10-08 | `prerelease_testing/2026-10-08-a5/` | `2026-10-08-v0.10.0a5` | 0.9.12, 0.10.0a4 |

**Alias notation.** `99/F-002` = FINDING-002 of the 0.9.9a1 campaign (likewise `911/…`, `912/…`). `A1-04` = numbered
finding 4 of the 2026-10-05 campaign. `F-0xx` (2026-10-06), `N-0xx` (2026-10-07), `A3-xx`, `A4-xx`, `A5-xx` are the IDs
those passes used. Unnumbered items are written `99/anomaly`, `911/val` (published-a2 validation), `911/preflight`,
`912/unnumbered`, `912/P7` (Phase 7 on a2), `N/obs`, `A4/obs`, `A5/obs`, `A1/obs`. Issue references are
`reflex#N`, `rxe#N` (reflex-enterprise), `chat#N` (reflex-chat), `examples#N` (reflex-examples).

**Severity** is the latest verified severity (a verifier's re-rating wins over the explorer's). The 2026-10-05 campaign
used P1/P2/P3; they are shown as HIGH (P1), MEDIUM (P2), LOW (P3).

**Fixture** names the `fixtures/` area that carries the original repro app or driver (`hydration`, `class_state`,
`enterprise`, `upgrade`), going by the fixture tree's contents on 2026-10-09; `—` means no fixture was confirmed to
carry it. Section 10 adds the areas folded in after 0.12.0: `sessions`, `state_managers`, `webkit` and `release_smoke`.

### Status legend

| tag | meaning |
|---|---|
| **fixed** | Fixed in the named release (PR #). A tracker that is still open is noted. |
| **documented** | Behaviour kept by design and documented (changelog Breaking Changes, upgrade guide, docs page). |
| **moot** | The code path no longer exists or the premise no longer holds (reason given). |
| **filed-open** | Filed upstream; the tracker is open and no fix shipped in 0.10.0 / rxe 0.9.7. |
| **open** | Still present (or last seen present) and not filed upstream, including items deliberately not filed. |
| **unknown** | Never verified, never re-tested after its first sighting, or the evidence does not settle it. |

## Summary

238 distinct findings, deduplicated from the 204 numbered campaign IDs (every one appears below as an alias or in the
refuted table) and the unnumbered items the campaigns recorded; plus 26 refuted or reclassified claims and 11
untriaged observations listed separately.

| Area | fixed | documented | moot | filed-open | open | unknown | total |
|---|---|---|---|---|---|---|---|
| HYD — hydration and browser storage | 5 | 0 | 0 | 7 | 2 | 2 | 16 |
| STATE — state class model | 6 | 3 | 10 | 9 | 8 | 1 | 37 |
| EVT — events and background tasks | 5 | 3 | 0 | 9 | 1 | 0 | 18 |
| ENT — enterprise | 16 | 0 | 0 | 18 | 4 | 3 | 41 |
| PKG — install and packaging | 8 | 0 | 1 | 1 | 5 | 0 | 15 |
| CLI — CLI and lifecycle | 16 | 0 | 3 | 11 | 3 | 4 | 37 |
| CMP — components and compiler | 20 | 1 | 0 | 16 | 10 | 4 | 51 |
| TP — third-party and example apps | 0 | 0 | 0 | 2 | 7 | 0 | 9 |
| DOC — docs and changelogs | 3 | 4 | 1 | 2 | 4 | 0 | 14 |
| **all** | **79** | **11** | **15** | **75** | **44** | **14** | **238** |

Notes on the release state:

- Regressions still open in 0.10.0, all LOW: against 0.9.12 — STATE-24 (F-011 forward-ref error message,
  reflex#7488), STATE-31 (A5-02 error message), CMP-44 (F-018 extra React 19.3 console error), TP-03 (reflex-clerk,
  downstream); against an earlier alpha only — STATE-27 (A4-01, vs a3), STATE-33 (A5-04, vs a4). Every other confirmed
  regression is fixed, documented or moot.
- The one security blocker the 2026-10-05 pass held the release on, A1-15 (ENT-27, rxe#245), is still open.
  ENT-07 (N-033, cookie sync on cold workers, HIGH) is the other high-severity enterprise item still open.
- Shipped as documented breaking changes in 0.10.0: STATE-09 (class-level backend-var read), STATE-20 (0.9/0.10
  state stores), STATE-30 (A5-01 mutable defaults), EVT-18 (inherited writes in background tasks); the class-assignment
  layer behind STATE-11…STATE-18 was removed by #7516.
- The upgrade guide's "was safe on 0.9" sentence (DOC-12, A5-05) is still at
  `docs/changelog/upgrading/upgrading-to-0-10.md:72`.
- **unknown** (14): HYD-07, HYD-14, STATE-37, ENT-06, ENT-23, ENT-41, CLI-30, CLI-33, CLI-34, CLI-36, CMP-09, CMP-24,
  CMP-27, CMP-42.

### 0.12.0 cycle summary

92 distinct findings from the 0.12.0 passes (section 10), deduplicated from FINDING-001…047, the sessions/proxies
probe's own FINDING-042…051, the adversarial probes, the upgrade-path probe and the a4/a5 observations.

| Area | fixed | documented | moot | filed-open | open | unknown | total |
|---|---|---|---|---|---|---|---|
| SESS — sessions, origins, proxies | 9 | 8 | 0 | 5 | 7 | 0 | 29 |
| HYD — hydration and browser storage | 1 | 0 | 0 | 0 | 0 | 0 | 1 |
| STATE — state model and managers | 4 | 1 | 0 | 1 | 11 | 0 | 17 |
| EVT — events | 0 | 1 | 0 | 1 | 6 | 0 | 8 |
| ENT — enterprise | 3 | 0 | 0 | 0 | 3 | 0 | 6 |
| PKG — install and packaging | 0 | 0 | 0 | 0 | 3 | 0 | 3 |
| CLI — CLI and lifecycle | 0 | 1 | 0 | 1 | 2 | 1 | 5 |
| CMP — components, uploads, compiler | 0 | 2 | 0 | 1 | 11 | 0 | 14 |
| TP — third-party and example apps | 0 | 1 | 0 | 0 | 1 | 0 | 2 |
| DOC — docs and changelogs | 3 | 0 | 0 | 1 | 3 | 0 | 7 |
| **all** | **20** | **14** | **0** | **10** | **47** | **1** | **92** |

Notes on the 0.12.0 release state:

- Every HIGH finding of the cycle is fixed in 0.12.0: SESS-01 (plain HTTP), SESS-05 (replica key loop), SESS-06 (TLS
  proxy without api_url), SESS-16 (Host-rewriting proxy, blocked the final), STATE-47 (redis-py 8 pool), ENT-42
  (rxe 0.9.15). So are the MEDIUM regressions STATE-46, STATE-48 and SESS-22, all taken before the final.
- Open MEDIUM items: ENT-45 (rxe AG Grid on a plain-HTTP LAN page), SESS-08 (reflex#6345, Redis token reassignment),
  CLI-40 (reflex#8189), STATE-41, STATE-44, STATE-49, EVT-21 (unknown event name logs Cookie/Authorization), PKG-17
  (pinned 0.11 apps get the 0.12 leaves), and CLI-42 (unknown: `reflex deploy` with a stale pin).
- Regressions vs 0.11.0 still open, all LOW or downstream: SESS-02, SESS-09, SESS-10, SESS-26, STATE-41, STATE-44,
  ENT-45; SESS-21 (Codespaces `--env dev`) is documented with a workaround and awaits a code fix.
- Not verified anywhere: SESS-20 in a real GitHub Codespace (only emulated), and CLI-42.

## 1. Hydration and browser storage (HYD)

| ID | Aliases | Title | Sev | First seen | Regression | Status @ 0.10.0 / rxe 0.9.7 | Repro | Fixture |
|---|---|---|---|---|---|---|---|---|
| HYD-01 | F-002 | First page load writes client-storage **defaults** into localStorage/sessionStorage/cookies (diffed boot delta drops root `is_hydrated`); returning visitors keep stale defaults | HIGH | F (0.10.0a1) | yes vs 0.9.12 (since a1) | **fixed** in 0.10.0 (#7460); re-verified a2, a3, a4, a5 | `[F] hydration/verification/f1-client-storage-defaults/` (app `f1combo`, `drivers/f1_check.py`); `[A3] a3_hydration/scripts/run_f002.sh` | hydration |
| HYD-02 | F-003 | Client-storage var rewritten by a computed var during hydration never reaches the browser (reflex-google-auth bogus-token cleanup) | MEDIUM | F (0.10.0a1) | partial (0.9.12 seed-dependent, a1 always) | **fixed** in 0.10.0 (#7460) | `[F] thirdparty/verification/clientstorage-hydrate/` (app `cvstore`, `drivers/drive_cvstore.py`), `thirdparty/apps/google_auth_demo` | hydration |
| HYD-03 | N-015 | A computed var's state write during an ordinary event or client-side navigation is dropped depending on `PYTHONHASHSEED` | LOW | N (0.10.0a2) | no | **filed-open** reflex#7484 | `[N] reverify_hydration/cv/drivers/drive_cvnav.py` (cvstore, `PYTHONHASHSEED=0`) | hydration |
| HYD-04 | N-016 | Uncached computed var keeps showing its hydration-time value until a full reload (side-effectful computed var only) | LOW | N (0.10.0a2) | unknown | **filed-open** tracked by existing reflex#7253 (open; fix PR #7436 open) | `[N] reverify_hydration/results/f003/` (cvstore variant b) | hydration |
| HYD-05 | F-008 | A client-storage value over the 1 MB socket payload causes an endless reconnect storm, no UI error | MEDIUM | F (0.10.0a1) | no | **filed-open** reflex#7486 | `[F] hydration/hydapp` + `drivers/hyd_driver.py --only s5` | hydration |
| HYD-06 | F-010 | Client-side navigation before the websocket CONNECT runs the left page's `on_load` (an `rx.redirect` from it hijacks the new page) | LOW | F (0.10.0a1) | no (redirect-hijack variant alpha-only) | **filed-open** reflex#7487 | `[F] hydration/drivers/prenav_test.py`, `verification/f6-prenav-onload/` | hydration |
| HYD-07 | F-017 | Redis prod restart once reassigned a new client token after a granian/pyo3 shutdown panic (1/9 stops) | LOW | F (0.10.0a1) | unknown | **unknown** — not reproduced on a2 (0/9) or a3; not filed | `[F] hydration/drivers/reconnect_driver.py --manager redis` | hydration |
| HYD-08 | A3-11 | `sync=True` LocalStorage: #7493's boot echo writes back a stale value; a change during other tabs' boot starts an endless cross-tab ping-pong (~72 % backend CPU) | MEDIUM | A3 (0.10.0a3) | no vs 0.9.12 (also storms); yes vs a2 | **fixed** in 0.10.0 (#7505); 0 storms in 48 a4 runs and on a5 | `[A3] a3_hydration/src/bootecho`, `scripts/run_storm.sh`; verifier scenarios in `a3_hydration/verification/` | hydration |
| HYD-09 | A3-12 | `sync=True` LocalStorage written concurrently by several tabs (on_load stamp, session restore, dev reload) loops forever | MEDIUM | A3 (0.10.0a3) | no (0.9.12, a2, a3 all loop) | **fixed** in 0.10.0 (#7505) | `[A3] a3_hydration/src/syncstamp`, `scripts/run_stamp.sh` | hydration |
| HYD-10 | A3-13 | Storage-dependent computed vars evaluated twice per page load (second boot delta from #7493; reflex-local-auth DB query runs twice) | LOW (perf) | A3 (0.10.0a3) | no (same as 0.9.12; a2 ran once) | **filed-open** reflex#7508 | `[A3] a3_events_tp/events/src/bootdup` | — |
| HYD-11 | A4-03 | Two tabs writing a `sync=True` var within ~1 RTT converge on the **earlier** write (consistent last-storage-writer-wins) | LOW | A4 (0.10.0a4) | no (a3 and 0.9.12 storm instead) | **open** — by design per verifier; the suggested "last writer wins" doc note is not in the v0.10.0 docs; not filed | `[A4] verify_hydration/` (`src/h4v`, `drivers/race.py`, `drivers/bootwin.py`) | hydration |
| HYD-12 | A4/obs | `rx.remove_local_storage` of a synced key makes other tabs sync `null` into a `str` var; a dependent computed var raises `TypeError` and the tab keeps the old value | LOW | A4 (0.10.0a4) | no (same on 0.9.12) | **open** — not filed (no matching issue) | `[A4] a4_hydration` app `h4mix`, check C21 | hydration |
| HYD-13 | reflex#7506 | Several `sync=True` storage vars sharing one storage `name` only sync the last one | LOW | A3 (review of #7505) | no | **filed-open** reflex#7506 | `[A3] a3_hydration/pr7505/NOTES.md` | — |
| HYD-14 | 911/F-004 | Client-storage vars show their defaults after a backend rehydrate until a full reload | MEDIUM (claimed) | 911 (0.9.11a1) | no (claimed) | **unknown** — claim never verified, triaged or filed | `[911] bg_rehydrate/NOTES.md` | — |
| HYD-15 | 911/F-018, 911/val "018" | One unserializable state var drops the **whole** hydrate delta in dev (non-compiling workers lack bundled-library metadata); on 0.9.11a2 the worker died at startup instead | HIGH | 911 (0.9.11a1) | no | **fixed** in 0.9.12 (#7096; reflex#7096 closed) | `[911] ent_aggrid/verification/issue2_hydrate_delta/app`, `scripts/drive_hydrate2.py`; minimal repro in `PUBLISHED_VALIDATION_RESULTS.md` | — |
| HYD-16 | 911/F-036 (reflex half), 912/F-023 | A delta naming a substate the compiled frontend has no dispatcher for latches `backend_state_mismatch`; every later event is discarded for the session | MEDIUM (911 rated HIGH) | 911 (0.9.11a1) | no (deliberate latch since 0.9.9) | **filed-open** reflex#7247 (enterprise trigger fixed separately, ENT-12) | `[912] render_ctx_statemgr` (`renderapp`, `RENDERAPP_EXTRA_STATE=1`); `[911] ent_mantine_highcharts_tickets/scripts/probe_tickets_hydrate.py` | — |

## 2. State class model (STATE)

| ID | Aliases | Title | Sev | First seen | Regression | Status @ 0.10.0 / rxe 0.9.7 | Repro | Fixture |
|---|---|---|---|---|---|---|---|---|
| STATE-01 | 99/F-002, 99/F-006 | PEP 695 alias-annotated vars compile but cannot be assigned (`_isinstance` TypeError); an uncalled alias-annotated handler crashes page compile | HIGH | 99 (0.9.9a1) | no (0.9.8 failed earlier) | **fixed** in 0.9.9 (#6986, completing #6944) | `[99] typing_python/repro_alias_setattr.py`, `repro_alias_event_arg.py`, app `pep695app` | — |
| STATE-02 | 911/F-005 | `hybrid_property` class-level typing degrades to `Any` on pyright ≥ 1.1.412 | MEDIUM | 911 (0.9.11a1) | no | **fixed** in 0.9.11 (#7106) | `[911] orch_probes/hp_types.py` | — |
| STATE-03 | 911/F-010 | A backend var named `_get_was_touched` silently breaks disk/Redis persistence | MEDIUM | 911 (0.9.11a1) | no | **fixed** in 0.9.12 (#7132; #7136 now rejects the name; reflex#7091 closed). Changelog wording: DOC-04 | `[911] event_hotpath/logs/gwt_disk_*.log`; `[912] orch_probes/reserved_names_probe.py` | — |
| STATE-04 | 911/F-011 | State attribute names colliding with BaseState internals are unvalidated (`'int' object is not callable` in `get_delta`) | LOW | 911 (0.9.11a1) | no | **fixed** in 0.9.12 (#7136 reserved-name validation) | `[911] event_hotpath/scripts/probe_names.py` | — |
| STATE-05 | 912/F-001 | `rx.State`'s new `_StateMeta` (#7136) makes any `BaseStateMeta`-derived metaclass conflict; every rxe 0.9.5 AuthPlugin/MCPPlugin/EventHandlerAPIPlugin app dies at startup | CRITICAL | 912 (0.9.12a1) | yes vs 0.9.11.post1 | **fixed** in 0.9.12 (#7215; reflex#7211 closed) and rxe 0.9.6 (#232) | `[912] orch_probes/metaclass_probe.py`, `orch_probes/ent_import_probe.py` | — |
| STATE-06 | 912/F-004 | `deps=["router"]` deprecation is silent in the redundant `auto_deps=True` + router-reading shape | LOW (disputed) | 912 (0.9.12a1) | n/a (new in #7068) | **open** — deliberately not filed (2026-09-22) | `[912] router_vars/scripts/deps_legacy.py`, `router_vars/verification/scripts/v_deps_legacy_matrix.py` | — |
| STATE-07 | 912/F-006 | A substate redeclaring a parent's backend (`_`) var is silently ignored; writes go to the parent | LOW | 912 (0.9.12a1) | no | **moot** — 0.10.0 (#7312) gives a substate its own independent var; reflex#7265 closed ("backend-only vars can be shadowed on 0.10.0+") | `[912] router_vars/verification/scripts/v_backend_shadow_tree.py` | — |
| STATE-08 | 912/unnumbered (reflex#7263) | Decision: `BaseVarShadowsInheritedVarError` (#7077) is a hard error with no opt-out | LOW (decision) | 912 (0.9.12a1) | n/a | **moot** — 0.10.0 (#7312) lets a substate redeclare an inherited var; reflex#7263 still open | `[912] RELEASE_PLAN.md` ("Decisions") | — |
| STATE-09 | F-001 (core half) | Reading a backend var on the state **class** returns its `Field` descriptor; silently rendered as `Field(...)` text | HIGH | F (0.10.0a1) | yes vs 0.9.12 | **documented** — 0.10.0 Breaking Changes (#7312), `BackendVarFormatError` (#7456) with a `default_value()`/`ClassVar` hint (#7496), upgrade guide "Reading a backend var on a state class" | `[F] thirdparty/probes/quick_classattr.py`, `thirdparty/verification/classattr/` (`scripts/derive_a.py`, `e2e_app`) | class_state |
| STATE-10 | N-006 | Backend-var misuse paths still silent or cryptic: `str(S._x)`, `"%s" % S._x`, `f"{S._x!s}"` embed the Field repr; `rx.box(id=S._x)` raises a cryptic TypeError | LOW | N (0.10.0a2) | n/a | **filed-open** reflex#7459 (message part fixed by #7496, reflex#7475 closed) | `[N] reverify_core/scripts/derive_e_format.py` | class_state |
| STATE-11 | F-004 | Class-level assignment to a declared backend var replaces its descriptor (pickling, `reset()`, Redis lose it) | MEDIUM | F (0.10.0a1) | yes vs 0.9.12 | **moot** — fixed in a2 (#7461), then class assignment removed in 0.10.0: `State.x = …` raises `TypeError` (#7516, documented breaking change; use `State.__fields__[name].set_default`, #7519) | `[F] thirdparty/probes/classassign_pickle_probe.py`, `verification/classattr/scripts/derive_b.py`, `derive_b_reset.py` | class_state |
| STATE-12 | N-005 | Assigning a plain default to a LocalStorage/Cookie var (incl. the ComponentState `cls.value = initial` pattern) silently drops browser persistence | MEDIUM | N (0.10.0a2) | no (new #7461 behaviour) | **moot** — fixed in a3 (#7495), layer removed by #7516; `set_default(rx.LocalStorage(…))` keeps storage (a4/a5 e2e 28/28); reflex#7471 closed | `[N] reverify_core/verification/n005-storage-assign/` | class_state |
| STATE-13 | N-039 | `monkeypatch.setattr` / `mock.patch.object` of a var default cannot be undone; the patch leaks into later tests | MEDIUM | N (0.10.0a2) | yes vs a1 and 0.9.12 | **moot** — #7516: class patching raises; patching the field round-trips (170/170 a4, 204/204 a5); reflex#7472 closed | `[N] thirdparty_a2/pytest_probe/min/test_min.py`, `thirdparty_a2/verification/probes/test_min_t1.py` | class_state |
| STATE-14 | N-040 | Class assignment to an unannotated placeholder raises `TypeError`; an assigned zero-arg callable is executed as a factory check | LOW | N (0.10.0a2) | yes vs a1 and 0.9.12 | **moot** — assignment layer removed (#7516); `ClassVar` guidance in the upgrade guide | `[N] thirdparty_a2/probes/` (`none_slot_probe`, `callable_assign_probe`), `verification/probes/min_t2.py` | — |
| STATE-15 | N-009 | Class-default assignment scope surprises (mixin assignment affects only later states; runtime assignment is per worker) | LOW | N (0.10.0a2) | n/a | **moot** — assignment layer removed (#7516) | `[N] reverify_core/scripts/derive_g_assign.py` | — |
| STATE-16 | A3-01 | #7495's undo stack restores the newest entry, not the patch's: a rejected patch, `monkeypatch.delattr` or an assignment inside a patch window loses or leaks a default | LOW | A3 (0.10.0a3) | yes vs a2 (3 of 4 cases) | **moot** — #7516 (PR #7512 closed); class patching now raises | `[A3] a3_class_state/probes/undo_edge/test_undo_edge.py`, `verification/probes/test_v7_undo.py` | class_state |
| STATE-17 | A3-02 | `None` or non-str assigned to a storage var silently drops browser storage | LOW | A3 (0.10.0a3) | yes vs 0.9.12 | **moot** — #7516; reflex#7507 closed not planned | `[A3] a3_class_state/verification/probes/probe_v8_storage.py`, app `clse2e` | class_state |
| STATE-18 | A3-04 | Concurrent class-default assign/restore from threads corrupts the default | LOW | A3 (0.10.0a3) | yes vs 0.9.12 | **moot** — #7516; reflex#7511 closed not planned | `[A3] a3_class_state/probes/adv7495.py` (`thread_stress_assign_restore`) | class_state |
| STATE-19 | N-008 | Dev `SetUndefinedStateVarError` guard accepts any undeclared `_x__y` name (fallout of #7465) | LOW | N (0.10.0a2) | yes vs 0.9.12 and a1 | **fixed** in 0.10.0 (#7495, kept by #7516; reflex#7473 closed) | `[N] reverify_core/scripts/derive_f_dunder.py` | class_state |
| STATE-20 | N-004, A1-16 | 0.9 workers discard state saved by 0.10 (and mixed old/new Redis workers lose backend mutations): rolling deploy or rollback resets sessions | MEDIUM | A1 (0.10.0a1, A1-16) / N (N-004) | yes vs a1 (a1 pickles still loaded on 0.9.12) | **documented** — 0.10.0 Breaking Changes (#7494), Self Hosting note, upgrade guide; reflex#7470 closed not planned; A1-16 withdrawn as an unsupported configuration (forward-only upgrades) | `[N] reverify_core/verification/n004-schema-rollback/` (`fleet_app`, `bin/phase.sh`, `drivers/drive_fleet.py`); `[A1] enterprise/a4/rolling/REPORT.md` | class_state |
| STATE-21 | reflex#7491 | Saved-state schema hash depends on the Python version, so upgrading Python with Reflex resets persisted sessions | unknown | N (found fixing N-004) | unknown | **filed-open** reflex#7491 | reflex#7491 | — |
| STATE-22 | reflex#7498 | A `str`-annotated field whose `default_factory` produces browser storage is never treated as storage | LOW | N (#7495 review) | n/a | **filed-open** reflex#7498 | reflex#7498 | — |
| STATE-23 | reflex#7499 | Hydrating a var annotated with a browser-storage type logs a type error from `Field.__set__` | LOW | N (#7495 review) | n/a | **filed-open** reflex#7499 | reflex#7499 | — |
| STATE-24 | F-011 | Annotation naming an undefined class (`from __future__ import annotations`) gives a cryptic `ForwardRef` TypeError instead of `NameError` | LOW | F (0.10.0a1) | yes vs 0.9.12 | **filed-open** reflex#7488 | `[F] pymatrix_install/apps/fwdref_app`, `scripts/fwdref_tb.py` | — |
| STATE-25 | N-017 | Mutating nested dict entries through `dict.values()` / `.items()` bypasses dirty tracking | MEDIUM | N (0.10.0a2) | no | **filed-open** reflex#7477 | `[N] browser_cache_bundle/verify_inventory/` | — |
| STATE-26 | N-043 | Python 3.14: `state_auto_setters=True` in rxconfig generates no setters in the backend worker | LOW | N (0.10.0a2) | no | **filed-open** reflex#7483 | `[N] thirdparty_a2/apps/cfgprobe`, `drivers/drive_cfgprobe.py` | — |
| STATE-27 | A4-01 | `State.add_var` on a substate for a name an ancestor added via `add_var` raises #7516's TypeError; `Sub.dyn = 5` for an inherited dynamic var slips past the guard | LOW | A4 (0.10.0a4) | yes vs a3 only | **open** — unchanged on a5 / 0.10.0 (message text only, #7519); not filed | `[A4] a4_class_state/probes/probe_internals.py`, `verify_class_state/probe_addvar.py`, app `dynhook` | class_state |
| STATE-28 | A4-02 | Deprecated `state_auto_setters=True`: parent var `set_<x>` plus child var `<x>` fails at class definition with a misleading #7516 message | LOW | A4 (0.10.0a4) | n/a (message quality) | **open** — not filed | `[A4] verify_class_state/probe_autoset2.py` | class_state |
| STATE-29 | A4/obs | `mock.patch.object(Substate, inherited_var, v)` surfaces mock's cleanup error with the assignment error as context (both name the valid fix) | LOW (cosmetic) | A4 (0.10.0a4) | n/a | **open** — not filed | `[A4] FINDINGS.md` "Pre-existing, seen again" | class_state |
| STATE-30 | A5-01 | A mutable class-body default populated after the `class` statement is snapshotted at definition (#7519); later additions silently lost; `rx.field(OPTIONS)` stays live | MEDIUM | A5 (0.10.0a5) | yes vs 0.9.12 and a4 | **documented** — shipped as a 0.10.0 breaking change: CHANGELOG Breaking Changes #7519 entry (commit 80d36782a) and upgrade-guide section "Mutable defaults filled in after the class is defined" (f74469d54) | `[A5] a5_class_state/probes/probe_copydef.py`, app `lateapp` + `bin/drive_late.py`; `verify_class_state5/v1/` | class_state |
| STATE-31 | A5-02 | A frontend var whose default cannot be deep-copied gets an opaque `cannot pickle '_thread.lock'` instead of the `VarTypeError` naming the var | LOW | A5 (0.10.0a5) | yes (message) vs a4 and 0.9.12 | **open** — not filed; consequence of the A5-01 design | `[A5] a5_class_state/run/lockmod/fevar.py` | class_state |
| STATE-32 | A5-03 | A backend var whose default cannot be deep-copied fails at import with a message naming neither the var nor the `ClassVar` fix | LOW | A5 (0.10.0a5) | no (0.9.12 failed in compile) | **open** — not filed | `[A5] verify_class_state5/apps/lockapp`, `a5_class_state/run/lockmod/mystate.py` | class_state |
| STATE-33 | A5-04 | Large mutable class-body defaults are deep-copied once more at import and the snapshot stays resident per worker | LOW (perf) | A5 (0.10.0a5) | yes vs a4 | **open** — not filed; consequence of the A5-01 design | `[A5] a5_class_state/probes/probe_large.py` | class_state |
| STATE-34 | 912/unnumbered (reflex#7264) | #7215 review follow-ups: dead test statement, typed root default, document the `type(rx.State) is BaseStateMeta` contract | LOW | 912 (0.9.12a2) | n/a | **filed-open** reflex#7264 | reflex#7264 | — |
| STATE-35 | 912/P7 | Declaring `get_delta` on a State subclass is rejected; the error does not name the `_override_base_method` opt-in | LOW (cosmetic) | 912 (0.9.12a2) | no | **open** — deliberately not filed | `[912] FINDINGS.md` Phase 7 | — |
| STATE-36 | 912/unnumbered (reflex#7258), A5/obs | An app package without `__init__.py` makes frontend and backend disagree on state names; every event is dropped with only a "no dispatch function" console error | LOW | 912 (0.9.12a1) | no | **filed-open** reflex#7258 | `[912] vars_typing/NOTES.md`; `[A5] a5_hydration_router/src_noinit` | hydration |
| STATE-37 | 911/F-041 | Two same-named `rx.ComponentState` subclasses in different modules crash the compile | MEDIUM | 911 (0.9.11a1) | no | **unknown** — never triaged or re-tested; not filed | `[911] memo_hash/verification/componentstate_name_collision/` | — |

## 3. Events and background tasks (EVT)

| ID | Aliases | Title | Sev | First seen | Regression | Status @ 0.10.0 / rxe 0.9.7 | Repro | Fixture |
|---|---|---|---|---|---|---|---|---|
| EVT-01 | 99/F-003 | A background-task `on_load` is cancelled on navigation (on_load chain supersession #6593) | MEDIUM | 99 (0.9.9a1) | yes vs 0.9.8 | **documented** — 0.9.9 changelog (#6593 entry names background `on_load` cancellation); a "detached events" API is open as reflex#7239 | `[99] routing/drive_routing.py <base> shots bg` (apps `routing_app`, `routing098`) | — |
| EVT-02 | 99/F-004 | `client_error` emitted with no payload raises an unhandled TypeError before every anti-abuse guard (unauthenticated log spam) | MEDIUM (security) | 99 (0.9.9a1) | n/a (new handler) | **fixed** in 0.9.9 (#6984) | `[99] client_error/` (`noarg_unlinked.py`, `abuse2.py`) | — |
| EVT-03 | 99/anomaly (reflex#6982) | A background handler that raises before entering `async with self` gets no compatibility delta flush | LOW | 99 (0.9.9a1) | no | **fixed** in 0.9.11 (#6995; reflex#6982 closed) | `[99] state_concurrency/` (`/noctx` page) | — |
| EVT-04 | 911/F-003 | Prod multi-worker + Redis: forked workers share one `RedisTokenManager.instance_id`, so backend-initiated deltas for another worker's client are dropped | HIGH | 911 (0.9.11a1) | no (baseline worse) | **fixed** in 0.9.11 (#7108) | `[911] bg_rehydrate/verification/` | — |
| EVT-05 | 911/F-030 | State-delta key ordering changed (breaks text snapshots of deltas) | LOW | 911 (0.9.11a1) | behaviour change | **documented** — 0.9.11 Breaking Changes (#7087) | `[911] ent_mcp_oidc/scripts/mcp_drive.py` | — |
| EVT-06 | 912/F-003 | A `@rx.var(cache=False)` withheld from a delivered delta by a `get_delta` override is never re-sent (#6946 recorded "sent" while building) | HIGH | 912 (0.9.12a1) | yes vs 0.9.11.post1 | **fixed** in 0.9.12 (#7216; reflex#7212 closed) | `[912] event_loop/scripts/s_filtered.py` (app `elapp` `/filtered`); `ent_mcp_oidc/verification/2026-09-19-adversarial/pure_delta_memo.py` | — |
| EVT-07 | 912/P7 (reflex#7229) | Writes through `self.router` bypassed background-task locks and read-only proxies (0.9.12a1 regression, not found by QA; QA verified the fix) | unknown | 912 (0.9.12a2 re-verify) | yes vs 0.9.11.post1 | **fixed** in 0.9.12 (#7230) | `[912] FINDINGS.md` Phase 7 table | — |
| EVT-08 | 912/F-016, N-021(b) | A cancelled foreground `supersedes=True` handler loses all its writes under the Redis manager but keeps them in memory | LOW | 912 (0.9.12a1) | no | **filed-open** reflex#7248 (fix PR #7412 open) | `[912] event_loop/elapp` `/supersede`; dev + `REFLEX_REDIS_URL` | — |
| EVT-09 | 912/F-024 | `app.modify_state("<bare token>")` raises `ValueError: Invalid path: ('',)` (bare 500); the `token: str` overload is still un-deprecated | MEDIUM | 912 (0.9.12a1) | no | **filed-open** reflex#7246 (overload still at `reflex/app.py:1822` in v0.10.0) | `[912] render_ctx_statemgr` (`evidence/modify_state_legacy_token_traceback.txt`, `verification/legacy_token_check.py`) | — |
| EVT-10 | 912/unnumbered (reflex#7251) | An `on_load`-started self-chaining loop keeps running after the client disconnects | LOW | 912 (0.9.12a1) | no | **filed-open** reflex#7251 | `[912] event_loop/NOTES.md` | — |
| EVT-11 | 912/unnumbered (reflex#7253) | #6946 dedupe polish: uncached vars re-sent once after hydrate, dict key order defeats dedupe, dead `_UNKEYABLE_VALUE` branch | LOW | 912 (0.9.12a1) | n/a | **filed-open** reflex#7253 (PR #7436 open) | `[912] event_loop/NOTES.md` | — |
| EVT-12 | 912/unnumbered (reflex#7254) | Withholding an async uncached var leaves its coroutine unawaited (`RuntimeWarning`) | LOW | 912 (0.9.12a1) | n/a | **filed-open** reflex#7254 | `[912] ent_mcp_oidc/NOTES.md` | — |
| EVT-13 | F-016 | ty rejects a 0-arg handler as `Callable[[], Any]`; fully applied 5-arg calls fail under pyright and ty | LOW | F (0.10.0a1) | no | **open** — not filed (cosmetic, 2026-10-07 decision) | `[F] pymatrix_install/apps/typing_fixture/handlers_0_5.py` | — |
| EVT-14 | N-019 | A background task completing after session expiry sends only the root delta; substate/ComponentState values stay stale | LOW | N (0.10.0a2) | no | **filed-open** reflex#7478 | `[N] statemgr_perf/verify_expiry/` | — |
| EVT-15 | N-020 | A foreground handler that mutates then raises sends no delta; the change reaches the page only with the next unrelated event (unbounded) | MEDIUM | N (0.10.0a2) | no (since 0.9.0) | **filed-open** reflex#7476 | `[N] events/src/mini` (`bin/start.sh alpha2 dev mini_a2_dev mini`), `driver/drive_mini.py`; verifier `events/verification/` | — |
| EVT-16 | N-021 | Default-config Redis rolls back a failed or superseded event, including changes already delivered to the browser (client/server divergence) | MEDIUM | N (0.10.0a2) | no | **filed-open** as a comment on reflex#6122 (open); related reflex#7248 / PR #7412 | `[N] events/` cases `gen_yield_then_raise`, `sup_split`, `bg_raise_inside` (redis on 8479) | — |
| EVT-17 | N-022 | A superseded (cancelled) handler's changes after its last yield are committed and ride in the superseding call's delta | LOW | N (0.10.0a2; 10-06 lead) | no | **filed-open** as a comment on reflex#6122 (open) | `[N] events/out/mini_*` (`sup.split_cancelled_mutation_surfaces`) | — |
| EVT-18 | N-024, A3-06 | Background task: calling an inherited handler, or writing an inherited var, outside `async with self` now raises `ImmutableStateError` (0.9 wrote without the lock, or lost the write on Redis) | LOW (docs) | N (0.10.0a2) | behaviour change (safer) | **documented** — 0.10.0 Breaking Changes (#7312 entry) and upgrade guide "Calling inherited handlers from background tasks" (#7496, #7513) | `[N] events` evapp `/bind`; `[A3] a3_upgrade/apps/guide`, `a3_events_tp/events/src/n024doc` | class_state |

## 4. Enterprise (ENT)

| ID | Aliases | Title | Sev | First seen | Regression | Status @ 0.10.0 / rxe 0.9.7 | Repro | Fixture |
|---|---|---|---|---|---|---|---|---|
| ENT-01 | 99/F-001, 99/F-021, 99/F-022, 99/F-008 (half) | reflex removed `dynamic.bundled_libraries`; rxe 0.9.4's LambdaVar path (ag-grid python-callable renderers/formatters, non-static dnd lambdas) crashes, masked as `VarAttributeError` | CRITICAL | 99 (0.9.9a1) | yes vs 0.9.8 | **fixed** in 0.9.9 (deprecated shim #6967, removal in 1.0) and rxe 0.9.5 (#219 reads the RegistrationContext) | `[99] ent_aggrid/` (`REPRO_LAMBDA=1`), `ent_map_dnd/repro_finding001_dnd_can_drop.py`, `reverify_a2/` | — |
| ENT-02 | 99/F-023, 99/F-009 (half) | `reflex.page.DECORATED_PAGES` removed without shim; rxe flow demo fails at import with a confusing error | HIGH | 99 (0.9.9a1) | yes vs 0.9.8 | **fixed** in 0.9.9 (deprecated shim #6985, removal in 1.0) | `[99] ent_misc/drive_flow.py` | — |
| ENT-03 | 99/F-025, 911/F-019 (1), 912/unnumbered | Shipped `demos/ag_grid` bundles the stale `$/utils/components` memo path and cannot start | MEDIUM | 99 (0.9.9a1) | no | **fixed** in the rxe 0.9.7 tree (changelog "Fix AgGrid formatter demo exports by bundling memoized cell renderers from their generated module"; the demo's routes load on 0.10.0a1 + rxe 0.9.7a4 in F and N); rxe#225 still open | `[99] ent_aggrid/NOTES.md`; `[911] ent_aggrid/NOTES.md` ISSUE 1 | enterprise |
| ENT-04 | 99/anomaly, 911/F-019 (2), 912/unnumbered | `ModelWrapper` datasource URL percent-encodes `?`; `/model*` fetches 404 with an empty grid | MEDIUM | 99 (0.9.9a1) | no | **fixed** in rxe 0.9.7 ("datasource URL query parameters" fix in the AG Grid 36.2 change); part of rxe#225 (open) | `[911] ent_aggrid/NOTES.md` ISSUE 5 | enterprise |
| ENT-05 | 911/F-019 (3) | rxe pins ag-grid 34.3.1 against ag-charts-enterprise 11.2.4 (integrated charts unusable) | MEDIUM | 911 (0.9.11a1) | no | **fixed** in rxe 0.9.7 (AG Grid 36.2.0 / AG Charts 14.2.0; integrated charts pass in A1) | `[911] ent_aggrid/NOTES.md` ISSUE 4 | enterprise |
| ENT-06 | 911/F-019 (4), 912/unnumbered | `ag_grid.column_def()` silently drops unknown kwargs (`checkbox_selection` in `ag_grid_finance`) | LOW | 911 (0.9.11a1) | no | **unknown** — deliberately not filed (2026-09-22); not re-tested after 0.9.12a1 | `[911] ent_aggrid/NOTES.md` ISSUE 7 | — |
| ENT-07 | 99/F-026, 912/unnumbered (`cookies/sync` 405), N-033 | `/_reflex/cookies/sync` is registered lazily per worker; with several workers a cold worker answers 404/405, so OIDC token cookies are lost after every start/deploy (plus a cross-tab 405 storm) | HIGH | 99 (0.9.9a1) | no | **filed-open** rxe#262 (a3 re-check commented; unchanged on a4/a5) | `[N] ent_auth/scripts/prod_sync_probe.py`, `ent_auth/verification/` (`bin/post_sync.sh`, `drivers/vdrv.py logins/storm`); `[99] ent_misc/NOTES.md` | enterprise |
| ENT-08 | 99/F-029 | rxe error paths call reflex's deprecated `console.*` helpers (DeprecationWarning noise on the login and prod gates) | LOW | 99 (0.9.9a1) | no | **open** — only a Linear draft (`[99] LINEAR_DRAFTS.md` ticket 5); rxe 0.9.7 `app.py` / `utils.py` still call `console.error` (GitHub code search) | `[99] ent_map_dnd/NOTES.md` | — |
| ENT-09 | 911/F-031 | MCP `reflex://state/events/<unknown state>` returns an empty list instead of an error | LOW | 911 (0.9.11a1) | no | **filed-open** rxe#226 | `[911] ent_mcp_oidc/scripts/mcp_drive.py` | — |
| ENT-10 | 911/F-032 | A withheld protected **field** is served to MCP as its default with no signal | LOW | 911 (0.9.11a1) | no | **open** — maintainer: ignore (2026-09-11); not filed | `[911] ent_mcp_oidc/scripts/mcp_auth_probe.py` | — |
| ENT-11 | 911/F-035, 912/P7, N-027 | `EventHandlerAPIPlugin` `/_reflex/events/openapi.yaml` returns 500 on a clean install (PyYAML not declared); index listed as `/index` | MEDIUM | 911 (0.9.11a1) | no | **filed-open** rxe#227 and rxe#267 | `[911] ent_mantine_highcharts_tickets/runpair.sh`; `[N] ent_grid/scripts/api_tickets.py` | enterprise |
| ENT-12 | 911/F-036 (enterprise half) | Importing the rxe auth enforcement module registers unused OIDC substates, so the tickets demo UI never dispatches an event | HIGH | 911 (0.9.11a1) | no | **fixed** in rxe 0.9.6 (#231; tickets UI hydrates on 0.9.12a2 + 0.9.6a1); rxe#228 still open. Reflex-side latch: HYD-16 | `[911] ent_mantine_highcharts_tickets/scripts/probe_tickets_hydrate.py` | — |
| ENT-13 | 911/F-038 | MCP `search_events` advertises a `rest_path` that 404s without `EventHandlerAPIPlugin` | LOW | 911 (0.9.11a1) | no | **filed-open** rxe#229 | `[911] ent_mcp_oidc/scripts/mcp_extra_probe.py` | — |
| ENT-14 | 911/F-039 | Logout from an iframed app never reaches the IdP `end_session_endpoint` | LOW-MEDIUM | 911 (0.9.11a1) | no | **filed-open** rxe#230 | `[911] ent_mcp_oidc/scripts/drive_popup_logout.py` + `idp/fake_idp2.py` | — |
| ENT-15 | 911/F-048, N-029 | Event API: malformed JSON → 500; handler argument errors → HTTP 200 with an error body | LOW | 911 (0.9.11a1) | no | **filed-open** rxe#268 | `[911] ent_mantine_highcharts_tickets/out/tickets_api_a1.json`; `[N] ent_grid/scripts/api_tickets.py` | enterprise |
| ENT-16 | 912/F-011 | After the router split, rxe's REST/MCP `redact_router_session()` silently no-ops: `client_token`/`session_id` disclosed over HTTP | HIGH (security) | 912 (0.9.12a1) | yes vs 0.9.11.post1 | **fixed** in rxe 0.9.6 (#232: redacts both layouts, matches by type); reflex breaking note in #7215; reflex#7214 closed | `[912] ent_map_dnd_flow_mantine/scripts/probe_router_redact.py`, `verification/v_leak_http.py` | — |
| ENT-17 | 912/P7 | rxe 0.9.6a1 imports the removed `reflex.istate.validation._StateMeta` under `TYPE_CHECKING` | LOW | 912 (0.9.12a2) | n/a | **fixed** in rxe 0.9.6 (rxe #235) | `[912] FINDINGS.md` Phase 7 | — |
| ENT-18 | 912/unnumbered | rxe writes the client token into OIDC error log lines | unknown | 912 (0.9.12a1) | unknown | **open** — deliberately not filed (2026-09-22) | `[912] ent_mcp_oidc/NOTES.md` | — |
| ENT-19 | 912/unnumbered | rxe depends on the private reflex helper `_override_base_method` | LOW | 912 (0.9.12a1) | n/a | **open** — deliberately not filed | `[912] RELEASE_PLAN.md` (enterprise list) | — |
| ENT-20 | A1-01 | `rxe.field(…)` no longer becomes a State Var on reflex 0.10 (`ChildrenTypeError`; the auth demo cannot compile) | HIGH (P1) | A1 (0.10.0a1 + rxe 0.9.7a2) | yes vs 0.9.12 | **fixed** in rxe 0.9.7 (0.9.7a3; changelog "auth-field-set-name") | `[A1] enterprise/repro_auth_field.py` | enterprise |
| ENT-21 | A1-02 | `AuthPlugin(extra_scopes=…)` reads the removed `backend_vars`; the app cannot start | HIGH (P1) | A1 (0.10.0a1 + rxe 0.9.7a2) | yes vs 0.9.12 | **fixed** in rxe 0.9.7 ("backend-vars-compat") | `[A1] enterprise/apps/auth_min` (`AUTH_TEST_EXTRA_SCOPES=1`), `repro_oidc_scopes.py` | enterprise |
| ENT-22 | A1-03 | Default OIDC logout raises after partially clearing the session (name/email stay visible) | HIGH (P1) | A1 (0.10.0a1 + rxe 0.9.7a2) | yes vs 0.9.12 | **fixed** in rxe 0.9.7 ("backend-vars-compat") | `[A1] enterprise/repro_logout.py` | enterprise |
| ENT-23 | A1-11 | Rejected Free-tier production/export credentials print a login error but exit 0 | MEDIUM (P2) | A1 (rxe 0.9.7a2) | no (same guard in 0.9.7a1) | **unknown** — not filed; not re-tested after a3; rxe 0.9.7 reworked Free-tier gating (#241) | `[A1] enterprise/free_tier/REPORT.md`, `results.json` | — |
| ENT-24 | A1-12 | A protected async computed var stays a placeholder on a public page reload with reflex 0.10 | HIGH (P1) | A1 (rxe 0.9.7a3) | yes vs 0.9.12 | **fixed** in rxe 0.9.7 (rxe#252 closed; 22/22 on a4) | `[A1] enterprise/a3/auth-stable/README.md`, `a3/auth-alpha/REPORT.md` | enterprise |
| ENT-25 | A1-13 | Combined iframe popup login + pending protected-event replay stalls on `/login` | MEDIUM (P2) | A1 (rxe 0.9.7a3) | no (stable fails too) | **fixed** in rxe 0.9.7 (rxe#253 closed) | `[A1] enterprise/a3/auth-alpha/REPORT.md` | enterprise |
| ENT-26 | A1-14 | Prod `POST /_reflex/mcp` (no trailing slash) returns 405 before authentication | MEDIUM (P2) | A1 (rxe 0.9.7a2) | no (stable too) | **filed-open** rxe#254 (deferred by the user) | `[A1] enterprise/a3/components/REPORT.md` | — |
| ENT-27 | A1-15 | A failing app reset during logout leaves protected state reachable by the next account on the same client session | HIGH (P1, security) | A1 (rxe 0.9.7a4) | unknown | **filed-open** rxe#245 (the 2026-10-05 release-gate HOLD) | `[A1] enterprise/a4/logout-recheck/REPORT.md`, `enterprise/a4/security/REPORT.md` | — |
| ENT-28 | F-001 (enterprise half) | AG Grid `ModelWrapper` reads `__data_source_params_class__` through the class and gets a `Field`; every data request fails | HIGH | F (0.10.0a1 + rxe 0.9.7a4) | yes vs 0.9.12 | **fixed** in 0.10.0 (#7465: double-underscore names are plain attributes; verified a2–a5) | `[F] FINDINGS.md` "Partial clusters" (`ent_demos`, demo `/model`); `[N] ent_grid/scripts/drive_ag_model.py` | enterprise |
| ENT-29 | N-025 | Prod, prerendered route: AG Grid with Var-valued `column_defs` / `detail_cell_renderer_params` renders no columns (boot delta carries only changed substates; `window.__reflex` is set in an effect) | HIGH | N (since 0.10.0a1) | yes vs 0.9.12 | **fixed** in rxe 0.9.7 (0.9.7a5, rxe#260 closed); reflex keeps the boot change (reflex#7468 closed not planned, PR #7492 closed). Needs rxe ≥ 0.9.7 with reflex 0.10 | `[N] ent_grid/apps/aggrid_min` + `scripts/probe_aggrid_min.py`; verifier `ent_grid/verification/` (`entv`, `corev`) | enterprise |
| ENT-30 | N-032 | OIDC: logging out in one tab leaves other tabs signed in (`hydrate_and_load` skipped the `get_delta` token-hash reconciliation) | HIGH (security) | N (since 0.10.0a1) | yes vs 0.9.12 | **fixed** in 0.10.0 (#7493; reflex#7469 closed); rxe#261 still open | `[N] ent_auth/scripts/stale_hash_probe.py`, `xtab_probe.py`; `ent_auth/verification/drivers/vdrv.py away/stale/xtab`, `coregd_app` | enterprise |
| ENT-31 | N-026 | React Flow controlled edits are reverted by a prod reload (mount-time `set_nodes` from prerendered defaults) | MEDIUM | N (0.10.0a2) | no | **filed-open** rxe#269 | `[N] ent_grid/scripts/probe_flow_reload.py` | enterprise |
| ENT-32 | N-030 | ModelWrapper SSRM/infinite text filter leaves "Loading rows…" placeholders; infinite add dialog fails on a datetime field | LOW | N (0.10.0a2; 10-06 lead) | no | **filed-open** rxe#270 | `[N] ent_grid/out/ag_prod_a2/` | enterprise |
| ENT-33 | N-031 | `rxe.mantine.autocomplete` has no `on_change` trigger | LOW | N (0.10.0a2) | no | **filed-open** rxe#271 | `[N] ent_grid/apps/mantine/mantine/qa_mantine.py` | enterprise |
| ENT-34 | N-034 | Background-task deltas on auth-protected states are withheld (placeholders), so the page never updates live | MEDIUM | N (0.10.0a2) | no | **filed-open** rxe#263 | `[N] ent_auth/scripts/bglive_probe.py` | enterprise |
| ENT-35 | N-035 | IdP signing-key rotation breaks every new login until restart (JWKS cached) | MEDIUM | N (0.10.0a2) | no | **filed-open** rxe#264 | `[N] ent_auth/scripts/expiry_matrix.sh` | enterprise |
| ENT-36 | N-036 | Expired (no refresh token) or IdP-revoked access tokens keep authorizing protected events (1800 s userinfo cache) | MEDIUM | N (0.10.0a2) | no | **filed-open** rxe#265 | `[N] ent_auth/logs/expiry-*` (`expiry_matrix.sh`) | enterprise |
| ENT-37 | N-037 | An MCP handler denied by its token-scope check returns success (`is_error=false`) | LOW | N (0.10.0a2) | no | **filed-open** rxe#266 | `[N] ent_auth/scripts/check_mcp_oauth_redis.py` | enterprise |
| ENT-38 | N-038 | `rxe.map`: `LayersControl.BaseLayer`/`Overlay` not exposed (invalid JS, 500s), `on_layeradd` never fires, `id=` sets no DOM id | LOW | N (0.10.0a2) | no | **filed-open** rxe#272 | `[N] ent_auth/scripts/layers_dynimport_check.py`, `layeradd_debug.py` | enterprise |
| ENT-39 | A3-09 | After the #7493 boot reconcile signs a stale tab out, the protected page stays open with blanked values instead of redirecting to login | LOW | A3 (0.10.0a3) | no (0.9.12 redirects only when a race goes its way) | **filed-open** rxe#275 | `[A3] a3_ent_auth` (`vdrv.py stale … 3`), verifier app `vea` | enterprise |
| ENT-40 | A3-10 | Auth + Redis: client-side navigation (or a second `sync=True` tab) overwrites a signed-in user's protected LocalStorage/Cookie values with "" | MEDIUM | A3 (0.10.0a3) | no (0.9.12 + a5 too) | **filed-open** rxe#274 | `[A3] a3_ent_auth/apps/vauthx`, `bin/run_storx.sh`, `drivers/storx_table.py` | enterprise |
| ENT-41 | N/obs (ent_auth) | Garbage token cookies are ignored at boot (read only on cookie sync) | LOW | N (0.10.0a2) | no | **unknown** — recorded as a pre-existing anomaly; never triaged or filed | `[N] ent_auth/NOTES.md` | — |

## 5. Install and packaging (PKG)

| ID | Aliases | Title | Sev | First seen | Regression | Status @ 0.10.0 / rxe 0.9.7 | Repro | Fixture |
|---|---|---|---|---|---|---|---|---|
| PKG-01 | 99/F-016 | `reflex.testing` (AppHarness) needs uvicorn and psutil that the wheel does not declare | LOW | 99 (0.9.9a1) | no | **fixed** in 0.9.11 (`reflex[testing]` extra, #7008; reflex#6974 closed) | `[99] registration_context/NOTES.md`; `[911] orch_probes/` | — |
| PKG-02 | 99/F-014, 911/F-012 | `rx.Model(table=True)` without sqlmodel raises a bare TypeError instead of `reflex[db]` guidance | LOW | 99 (0.9.9a1) | no | **fixed** in 0.9.12 (#7083; reflex#6973 closed) | `[911] orch_probes/logs/probe_smoke.json` | — |
| PKG-03 | 911/F-001 | reflex-otel 0.1.0a1 not published by the release run (no PyPI pending trusted publisher) | PROCESS | 911 (0.9.11a1) | n/a | **moot** — published manually the same day; checklist item for new packages | `[911] packaging/NOTES.md` | — |
| PKG-04 | 911/F-006, 912/unnumbered | `uv` cannot build/install the `reflex` sdist (root pyproject ships `tool.uv.sources` / workspace) | LOW | 911 (0.9.11a1) | no | **filed-open** reflex#7088 | `[911] packaging/logs/sdist_install*.log` | — |
| PKG-05 | 911/F-007, 911/preflight §1, 912/P7 (mixed-version trap), F-006, 121/F-016 | reflex floors its component packages at old versions, so upgrades (and `pip install -U reflex`) never pull the component fixes reflex's changelog advertises | MEDIUM | 911 (0.9.11a1) | no | **fixed** in 0.10.0 (#7464 sibling floors; a stock `pip install reflex==0.10.0a5` resolves the whole train); **regressed** in 0.12.0a1 and fixed again for a2 by #8130 (section 10) | `[F] pymatrix_install/freeze/`, `apps/formapp` + `scripts/drive_form.py` | upgrade |
| PKG-06 | 911/preflight §2 | reflex-otel 0.1.0a2 published with a prerelease floor `reflex-base>=0.9.11a1` | LOW | 911 (0.9.11a2) | n/a | **fixed** — reflex-otel 0.2.0 requires `reflex-base >= 0.10.0` (v0.10.0 pyproject) | `[911] FINAL_RELEASE_PREFLIGHT.md` | — |
| PKG-07 | 911/F-029 | Installing reflex-otel next to an older reflex silently upgrades reflex-base under reflex's exact pin | LOW | 911 (0.9.11a1) | n/a | **open** — accepted as not practically fixable (2026-09-11); reflex-otel 0.2.0 still depends only on reflex-base | `[911] otel/evidence/mixed-env-0910-plus-otel.txt` | — |
| PKG-08 | F-005 | `sqlmodel<0.0.45` cap downgrades fresh-0.9.12 environments; their `UTCDateTime()` migrations fail on a fresh database | MEDIUM | F (0.10.0a1) | yes vs fresh 0.9.12 installs | **fixed** in 0.10.0 (#7462 lifts the cap; Breaking Changes entry on UTC datetimes) | `[F] upgrades_a/verification/sqlmodel-datetime/` (`dt_matrix_probe.py`, `dtapp`), `pymatrix_install/apps/dbmig` | upgrade |
| PKG-09 | N-001 | Fresh `reflex[db]` resolves SQLAlchemy 2.1 without greenlet; `rx.Model` and every `reflex db` command crash | HIGH | N (0.10.0a2) | no (fresh 0.9.12 fails too); yes vs a1 | **fixed** in 0.10.0 (#7466 adds greenlet to the `db` extra). Still broken for stock 0.9.x installs (no 0.9.13; Linear ENG-13207). Related reflex#7421 (lazy import, open; PR #7440 open) | `[N] reverify_db_install/scripts/greenlet_probe.py` | upgrade |
| PKG-10 | A1-10 | Unique UUID callable-default backfill of existing rows fails (`IntegrityError`: every row gets the same evaluated default) | MEDIUM (P2) | A1 (0.10.0a1) | no (0.9.12 fails earlier with CompileError) | **open** — ignored at the user's direction; not filed | `[A1] services/migrations.py --unique`, `services/migrations-unique-*.json` | — |
| PKG-11 | A1/obs | reflex-components-dataeditor 0.9.3 yanked for an incorrect minimum reflex-base requirement | LOW | A1 (0.10.0a1) | n/a | **fixed** — 0.9.3.post1 published 2026-10-06 (dataeditor 0.10.0 in the final train) | `[A1] FINDINGS.md` "Triage and rerun guidance" | — |
| PKG-12 | A1/obs | A fresh Bun install with a neutral `REFLEX_DIR` appends PATH setup to the user's shell profile | LOW | A1 (0.10.0a1) | unknown | **open** — not filed (installer side effect) | `[A1] FINDINGS.md` | — |
| PKG-13 | 912/unnumbered (reflex#7259) | `reflex db init` without the db extra prints a raw click traceback | LOW | 912 (0.9.12a1) | no | **fixed** in 0.10.0 (#7275, #7322; reflex#7259 closed) | `[912] db_optional_imports/bareapp` | — |
| PKG-14 | 912/unnumbered | Generated `package.json` pins `"mergician": "v2.0.2"` (leading `v`) | LOW (cosmetic) | 912 (0.9.12a1) | n/a (new in #6850) | **open** — deliberately not filed; still at `reflex_base/constants/installer.py:151` in v0.10.0 | `[912] up_examples_a/NOTES.md` | — |
| PKG-15 | F-013 | The `rx.Model` deprecation warning location points into pydantic internals | LOW | F (0.10.0a1) | no | **open** — not filed (cosmetic) | `[F] thirdparty/verification/classattr/scripts/derive_d/derive_d.py` | — |

## 6. CLI and lifecycle (CLI)

| ID | Aliases | Title | Sev | First seen | Regression | Status @ 0.10.0 / rxe 0.9.7 | Repro | Fixture |
|---|---|---|---|---|---|---|---|---|
| CLI-01 | 99/F-005 | `REFLEX_ENABLE_FULL_LOGGING`: granian worker's file handler is closed; worker records vanish and plain text leaks into `--json` stdout | MEDIUM | 99 (0.9.9a1) | no | **fixed** in 0.9.9 (#6992) | `[99] logging_cli/` | — |
| CLI-02 | 99/F-011 | `reflex run` hangs forever after a fatal node-version error (npm path) | MEDIUM | 99 (0.9.9a1) | no | **fixed** in 0.9.9 (#6990, #6994) | `[99] prod_export/` (fake node on PATH + `REFLEX_USE_NPM=1`) | — |
| CLI-03 | 99/F-008 (half) | `get_config(reload=True)` raises a bare TypeError after the RegistrationContext move | MEDIUM | 99 (0.9.9a1) | yes vs 0.9.8 | **fixed** in 0.9.9 (#6985 deprecated shim delegating to `reload_config()`, removal in 1.0) | `[99] registration_context/NOTES.md` | — |
| CLI-04 | 99/F-013, 911/F-016 | `reflex run --json`: granian's lifecycle lines are plain text on stdout | LOW | 99 (0.9.9a1) | no | **fixed** in 0.9.12 (#7193; reflex#6972 closed) | `[911] orch_probes/logs/json_backend_*.out` | — |
| CLI-05 | 99/F-018 | A failed `REFLEX_USE_NPM` run persists an inconsistent `reflex.lock` (next bun run fails) | LOW | 99 (0.9.9a1) | no | **fixed** — 0.9.12 (#7129) and 0.10.0 (#7210; reflex#6976 closed); did not reproduce on 0.9.11a1 | `[99] prod_export/` (`oldnode_bun.log`) | — |
| CLI-06 | 99/F-027 | Console warnings print backslash-escaped brackets (`dict\[str, …]`) | LOW | 99 (0.9.9a1) | yes vs 0.9.8 | **fixed** in 0.9.9 (#6989) | `[99] up_counter_todo/` | — |
| CLI-07 | 99/anomaly (reflex#6980), 912/F-018 | `reflex run` without a TTY ignores SIGTERM/SIGINT sent to its pid; only SIGKILL of the group stops it | MEDIUM | 99 (0.9.9a1) | no | **fixed** in 0.10.0 (#7328; reflex#6980 closed). npm path on Linux: CLI-15 | `[912] dev_server_cli/scripts/signal_test.py` | — |
| CLI-08 | 99/anomaly (reflex#6981 part) | A normal SIGTERM shutdown logs "Starting frontend failed with exit code 143" | LOW | 99 (0.9.9a1) | no | **fixed** in 0.9.12 (#6981 entry; reflex#6981 closed) | `[99] state_concurrency/`, `logging_cli/` | — |
| CLI-09 | 99/anomaly (reflex#6981 part), 912/unnumbered, N/obs | Clean shutdown logs granian's `[ERROR] Unexpected exit from worker-1` | LOW | 99 (0.9.9a1) | no | **filed-open** reflex#7266 | `[912] dev_server_cli/` | — |
| CLI-10 | 911/F-008 | `reflex run --backend-only` leaks `.web/nocompile`; the next full run serves a stale frontend | MEDIUM | 911 (0.9.11a1) | no | **fixed** in 0.9.12 (#7089; reflex#7089 closed) | `[911] event_hotpath/logs/repro_nocompile_*.out` | — |
| CLI-11 | 911/F-015 | `reflex cloud regions/vmtypes --json` exit 0 with `[]` after a 403; `cloud config --json` reports success without PyYAML | LOW | 911 (0.9.11a1) | no | **filed-open** reflex#7092 | `[911] orch_probes/logs/cloud_sweep_0911.json` | — |
| CLI-12 | 911/F-021 | One `REFLEX_USE_NPM=1` run silently keeps the project on npm | LOW | 911 (0.9.11a1) | no | **fixed** in 0.10.0 (#7305 logs why and how to switch back with `REFLEX_USE_NPM=0`; reflex#7093 closed) | `[911] orch_probes/logs/{npm_run,bun_after_npm,bun_after_rmlock}.trimmed.log` | — |
| CLI-13 | 911/F-025 | `rx.AdminDash` returns 500 on every `/admin` route (`NoMatchFound`) | MEDIUM-HIGH | 911 (0.9.11a1) | no | **fixed** in 0.9.11 (#7107) | `[911] orch_probes/adminapp/`, `admin_isolate.py` | — |
| CLI-14 | 911/F-028 | The initial dev `reflex.compile` span tree is never exported (worker exits via `os._exit`) | LOW | 911 (0.9.11a1) | n/a (new feature) | **fixed** in 0.9.12 (#7155; reflex#7095 closed) | `[911] otel/evidence/compile-span-loss.txt` | — |
| CLI-15 | F-007 | Linux: `reflex run` under npm is still alive 30 s after SIGTERM with no TTY and orphans the node dev server | MEDIUM | F (0.10.0a1) | no | **filed-open** reflex#7485 (clean on macOS a1/a2) | `[F] pymatrix_install/scripts/npm_sigterm_repro.sh` | — |
| CLI-16 | 912/F-017 | Dev backend port stays bound and swallows connections while no worker can serve (#7114) | MEDIUM | 912 (0.9.12a1) | yes vs 0.9.11.post1 | **fixed** in 0.9.12 (#7217; reflex#7213 closed) | `[912] dev_server_cli/verification/scripts/break_reload_probe.py`, `scripts/sigterm_port_probe.py` | — |
| CLI-17 | 912/F-019 | A non-UTF-8 stateful-pages marker permanently wedges backend startup | LOW | 912 (0.9.12a1) | no (0.9.12a1 strictly better than 0.9.11) | **filed-open** reflex#7245 (v0.10.0 still catches only `FileNotFoundError`/`JSONDecodeError`/`PermissionError`) | `[912] build_prod_export/` (`head -c 64 /dev/urandom > .web/backend/stateful_pages.json`) | — |
| CLI-18 | 912/F-025 | `reflex run` deletes `.states/` at startup in prod too; disk-backed state never survives a restart | LOW | 912 (0.9.12a1) | no | **open** — deliberately not filed; `reset_disk_state_manager()` still called at `reflex/reflex.py:642` in v0.10.0 | `[912] render_ctx_statemgr/logs/disk_verify.log` | — |
| CLI-19 | 912/unnumbered (reflex#7252) | Dev `reflex run` prints "Backend running at …" after the app module failed to import | LOW | 912 (0.9.12a1) | no | **filed-open** reflex#7252 | `[912] ent_mcp_oidc/NOTES.md` ISSUE-1 | — |
| CLI-20 | F-014 | `reflex component …` after its removal prints only "No such command 'component'" with no pointer | LOW | F (0.10.0a1) | n/a | **fixed** in 0.10.0 (#7497; reflex#7490 closed) | `reflex component --help` | upgrade |
| CLI-21 | F-015 | #7093's "Preferring npm" notice is printed twice | LOW | F (0.10.0a1) | no | **open** — not filed (cosmetic) | `[F] pymatrix_install/logs/3a-npm-run2-plain.log` | — |
| CLI-22 | F-019 | A stale frontend left open across an upgrade gets no user-visible version-mismatch signal | LOW | F (0.10.0a1) | no | **filed-open** — tracked by existing reflex#5534 and reflex#5394 (both open) | `[F] upgrades_a/logs/ckprod-up.server.log` | upgrade |
| CLI-23 | F-020 | Upgrading reflex under a running dev server crashes later hot reloads until restart | LOW | F (0.10.0a1) | no | **moot** — not actionable (worker forked from the old process); a restart fixes it | `[F] upgrades_a/` | — |
| CLI-24 | N-003, N-041, A3-05 | AppHarness: the same multi-module app cannot be restarted in one process; a second app sharing a package's states loses its handlers or crashes on first render | LOW | N (0.10.0a2) | no | **filed-open** reflex#7479 (A3-05 symptom and import-first workaround added as a comment) | `[N] reverify_db_install/logs/26-harness-*.log`, `thirdparty_a2/harness/test_two_apps.py`; `[A3] a3_class_state/harness/test_shared_state_harness.py` | class_state |
| CLI-25 | N-018 | npm: source-only hot reloads still reinstall packages (`devDependencies: {}` vs absent key) | LOW | N (0.10.0a2) | no | **filed-open** reflex#7480 | `[N] browser_cache_bundle/reload_cache/minimal_results/` | — |
| CLI-26 | A3-07 | `reflex run --json` ignores SIGINT sent to its pid; under supervisord `stopsignal=INT` the app is orphaned and blocks the restart | LOW | A3 (0.10.0a3) | no | **filed-open** reflex#7509 | `[A3] a3_upgrade/bin/json_matrix.sh a3fast a3 INT-pid:100000` | — |
| CLI-27 | A3-08 | #7428's 30 s drain cap ends the `--json` stream mid-record; a consumer that stops reading blocks shutdown forever | LOW | A3 (0.10.0a3) | no (better than a2) | **filed-open** reflex#7510 | `[A3] a3_upgrade/bin/json_matrix.sh a3 a3 TERM-pid:6` | — |
| CLI-28 | A1-08 | Hosting CLI: an initial rejected token with `--no-interactive` omits the `reflex login` hint the changelog promises | LOW (P3) | A1 (hosting-cli 0.1.73a1) | n/a | **filed-open** reflex#7432 | `[A1] tooling/probe.py`, `tooling/results.json` | — |
| CLI-29 | 911/F-043 | Frontend packages are reinstalled on every run / compile (package.json compared as text), so #7050's claim is not observable | MEDIUM | 911 (0.9.11a1) | no | **fixed** in 0.10.0 (#7236; reflex#7235 closed). npm residual: CLI-25 | `[911] config_assets_cli/NOTES.md` ISSUE-1 | — |
| CLI-30 | 911/F-044 | Multi-process compile of one app directory still aborts one step past the fixed asset link (#7039) | MEDIUM | 911 (0.9.11a1) | no | **unknown** — never triaged or re-tested; not filed | `[911] config_assets_cli/NOTES.md` ISSUE-2 | — |
| CLI-31 | 911/F-045 | `reflex component init` dies with "No module named pip" in a uv venv | LOW | 911 (0.9.11a1) | no | **moot** — `reflex component` removed in 0.10.0 (#6425, #7497) | `[911] config_assets_cli/NOTES.md` ISSUE-3 | — |
| CLI-32 | 911/F-046 | `reflex component build` prints five tracebacks, then reports success | LOW | 911 (0.9.11a1) | no | **moot** — `reflex component` removed in 0.10.0 | `[911] config_assets_cli/NOTES.md` ISSUE-6 | — |
| CLI-33 | 911/F-049 (a) | `reflex run --env prod` logs "Page <name> is being redefined" once per `@rx.page` | LOW | 911 (0.9.11a1) | no | **unknown** — never triaged; not filed | `[911] ent_mantine_highcharts_tickets/NOTES.md` ISSUE-3 | — |
| CLI-34 | 911/F-049 (c) | An unknown route renders the 404 page with HTTP 200 in dev and 404 in prod | LOW | 911 (0.9.11a1) | no | **unknown** — never triaged; not filed | `[911] ent_mantine_highcharts_tickets/NOTES.md` ISSUE-7 | — |
| CLI-35 | 99/anomaly (reflex#6983), 911/F-037, 912/unnumbered (router_vars), 912/P7 | Self-hosted prod serves HTTP 404 (with the SPA body) for valid dynamic-route URLs, and for every route but `/` with `REFLEX_SSR=false` | LOW | 99 (0.9.9a1) | no | **fixed** in 0.10.0 (#6996; reflex#6983 closed). The `REFLEX_SSR=false` variant was not re-tested after the fix | `[99] routing/`; `[911] frontend_path_ssr/probe_routes.sh` | — |
| CLI-36 | N/obs (ent_auth) | `reflex run --backend-only` refuses to start when rxconfig sets `frontend_port` | LOW | N (0.10.0a2) | no | **unknown** — recorded as a pre-existing anomaly; never triaged or filed | `[N] ent_auth/NOTES.md` | — |
| CLI-37 | 911/val | reflex-otel: without `OTEL_EXPORTER_OTLP_PROTOCOL`, the SDK configuration error is logged and swallowed while otel reports enabled (nothing exported) | LOW | 911 (0.9.11a2) | n/a | **open** — out of scope for #7086; not filed | `[911] PUBLISHED_VALIDATION_RESULTS.md` ("Reported separately"; `scripts/min_repro_a2.py --noproto`) | — |

## 7. Components and compiler (CMP)

| ID | Aliases | Title | Sev | First seen | Regression | Status @ 0.10.0 / rxe 0.9.7 | Repro | Fixture |
|---|---|---|---|---|---|---|---|---|
| CMP-01 | 99/F-007 | Upload filename sanitizer returns `..` for all-dots names, escaping the upload dir (500) | MEDIUM (security) | 99 (0.9.9a1) | no | **fixed** in reflex-components-core 0.9.9 (#6971) | `[99] components/` (raw multipart to `/_upload`) | — |
| CMP-02 | 99/F-010 | `library="react-router-dom"` silently installs unpinned RR7 in dev and breaks prod cryptically | MEDIUM | 99 (0.9.9a1) | yes vs 0.9.8 | **fixed** in 0.9.9 (#6991: actionable error) | `[99] prod_export/` | — |
| CMP-03 | 99/F-012, 99/F-015, 99/F-019 | Generated `vite.config.js` passes a rejected `jsx` option and deprecated `advancedChunks` to vite 8.2 (warnings every build) | LOW | 99 (0.9.9a1) | yes vs 0.9.8 | **fixed** in 0.9.9 (#6987) | `[99] memo/`, `prod_export/` (`reflex export` log) | — |
| CMP-04 | 99/F-028 | Template `vite.config.js` imports `vite-plugin-safari-cachebust` without an extension (`configLoader: 'native'` warning) | LOW | 99 (0.9.9a1) | yes vs 0.9.8 | **fixed** in 0.9.9 (#6959) | `[99] up_counter_todo/` | — |
| CMP-05 | 99/F-017, 911/F-022, 911/F-019 (verifier half) | `compile_app()` discards module-scope `bundle_library()` registrations (the error tells you to do what you did); subpath imports never rewritten | MEDIUM | 99 (0.9.9a1) | no (since 0.9.2) | **fixed** in 0.9.11 (#7109; reflex#6975 closed) | `[911] ent_map_dnd_flow/bundlectx/`; `PUBLISHED_VALIDATION_RESULTS.md` rows "022" | — |
| CMP-06 | 99/F-020, 911/F-017 | `rx.plotly` drops `id` (react-plotly.js forwards only `divId`) | LOW | 99 (0.9.9a1) | no | **fixed** in reflex-components-plotly 0.9.7 (reflex#6977 closed) | `[911] orch_probes/NOTES.md` (compile-only check) | — |
| CMP-07 | 99/F-024, 911/F-013, 912/refuted | `CachedVarOperation` masks any `AttributeError` as an unchained `VarAttributeError: … _cached_get_all_var_data` | MEDIUM | 99 (0.9.9a1) | no | **fixed** in 0.9.12 (#7115; reflex#6978 closed) | `[911] orch_probes/probe_reverify.py` | — |
| CMP-08 | 99/anomaly (reflex#6979) | `rx.script(id=…)` inside `App(head_components=…)` crashes compile | LOW | 99 (0.9.9a1) | no | **fixed** in 0.9.10 (#7005) | `[99] components/` | — |
| CMP-09 | 99/anomaly | react-helmet `UNSAFE_componentWillMount` console error on pages with `rx.script` | LOW | 99 (0.9.9a1) | unknown | **unknown** — listed as "worth its own issue"; never filed or re-tested | `[99] components/NOTES.md` | — |
| CMP-10 | 911/F-002 | `rx.moment` `on_change` fires at mount and remount (react-moment 2.0.2) | LOW | 911 (0.9.11a1) | yes vs 0.9.10.post2 | **documented** — reflex-components-moment 0.9.4 Breaking Changes (#7085) and the Moment guide | `[911] up_counter_todo_clock/verification/drive_moment.py` | — |
| CMP-11 | 911/F-033 | One `rx.moment(locale=…)` changes the language of every other moment on the page | MEDIUM | 911 (0.9.11a1) | yes vs 0.9.10.post2 | **fixed** in reflex-components-moment 0.9.4 (#7110) | `[911] components_bumps/leakapp2/`, `scripts/drive_leak.py` | — |
| CMP-12 | 911/F-034 ISSUE-2 | `rx.form.message(force_match=…)` without `match` is always visible and leaks `forceMatch` to the DOM | LOW | 911 (0.9.11a1) | no | **fixed** in reflex-components-radix 0.9.10 (#7133; reflex#7097 closed) | `[911] components_bumps/NOTES.md` | — |
| CMP-13 | 911/F-034 ISSUE-3 | Radix pages emit Emotion `:first-child` SSR console errors in dev | LOW | 911 (0.9.11a1) | no | **filed-open** reflex#7098 | `[911] components_bumps/NOTES.md` | — |
| CMP-14 | 911/F-034 ISSUE-4 | Moment locale imports log duplicate `defineLocale` deprecation warnings | LOW | 911 (0.9.11a1) | no | **filed-open** reflex#7099 | `[911] components_bumps/NOTES.md` | — |
| CMP-15 | 911/F-034 ISSUE-5 | Unsupported `rx.moment` props silently become CSS | LOW | 911 (0.9.11a1) | no | **filed-open** reflex#7100 | `[911] components_bumps/NOTES.md` | — |
| CMP-16 | 911/F-034 ISSUE-6 | Plotly `layout={"title": "…"}` as a plain string renders no title | LOW | 911 (0.9.11a1) | no | **fixed** in reflex-components-plotly 0.10.0 (#7226; reflex#7101 closed) | `[911] components_bumps/results/out_dev/plotly.json` | — |
| CMP-17 | 911/F-034 ISSUE-7 | Recharts props (`tick_formatter`, `stroke_dasharray`) routed into `wrapperStyle` | LOW | 911 (0.9.11a1) | no | **fixed** in reflex-components-recharts 0.9.4 (#6833; reflex#6575 closed) | `[911] components_bumps/NOTES.md` | — |
| CMP-18 | 911/F-034 ISSUE-8 | Adding `rx.toast.provider` renders every toast twice | LOW | 911 (0.9.11a1) | no | **filed-open** reflex#7102 | `[911] components_bumps/NOTES.md` | — |
| CMP-19 | 911/F-034 ISSUE-9 | Toast docs reference `ToastAction` without a usable public import | LOW | 911 (0.9.11a1) | no | **fixed** in 0.10.0 docs (#7327; reflex#7103 closed) | `[911] components_bumps/NOTES.md` | — |
| CMP-20 | 911/F-034 ISSUE-10, 912/F-010 | Form `on_submit` data includes `null` entries for every `id=` on non-input children | LOW | 911 (0.9.11a1) | no | **fixed** in 0.10.0 (#7227; reflex#7104 closed) | `[911] components_bumps/NOTES.md`; `[912] memo_aschild/` | — |
| CMP-21 | 911/F-009 | `frontend_path` is stripped twice for routes beginning with the prefix text (`/app/apple` → 404) | MEDIUM | 911 (0.9.11a1) | no | **fixed** in 0.9.12 (#7153; reflex#7090 closed) | `[911] event_hotpath/logs/pw_routes_*_fp/results.json` | — |
| CMP-22 | 911/F-014 | `frontend_path` validation accepts Win32-trimmed (trailing dot/space) and empty segments | LOW | 911 (0.9.11a1) | no (gap in new #7044 guard) | **fixed** in 0.9.11 (#7105) | `[911] orch_probes/logs/probe_smoke.json` | — |
| CMP-23 | 911/val | `frontend_path` validator still accepts Windows reserved device names (`/con`) | LOW | 911 (0.9.11a2) | no | **open** — not filed | `[911] PUBLISHED_VALIDATION_RESULTS.md` ("Reported separately") | — |
| CMP-24 | 911/F-023 | A hook-bearing component used directly in `rx.foreach` compiles, then throws `ReferenceError` and blanks the page | MEDIUM | 911 (0.9.11a1) | no | **unknown** — maintainer said new ClientStateVar work addresses it; never verified; not filed | `[911] ent_map_dnd_flow/foreachhook/` | — |
| CMP-25 | 911/F-024 | The error boundary fallback logs three invalid-DOM-property errors above the real exception | LOW | 911 (0.9.11a1) | no | **fixed** in reflex-components-core 0.9.10 (#7130; reflex#7094 closed) | `[911] ent_map_dnd_flow/NOTES.md` | — |
| CMP-26 | 911/F-026 | `add_custom_code` touching `window` breaks `reflex export` with an opaque prerender 500 | LOW | 911 (0.9.11a1) | no | **open** — maintainer: ignore (2026-09-11); not filed | `[911] orch_probes/memoapp/` | — |
| CMP-27 | 911/F-040 | Generated memo module names and bodies are not reproducible across identical compiles | MEDIUM | 911 (0.9.11a1) | no | **unknown** — never triaged or re-tested; not filed | `[911] memo_hash/NOTES.md` ISSUE-1 | — |
| CMP-28 | 911/F-042 | `rx._x.client_state(…, global_ref=False)` throws `ReferenceError` once memoization splits reader and writer | MEDIUM | 911 (0.9.11a1) | no | **filed-open** — not filed by QA; the same defect is tracked as reflex#7426 (open; PR #7442 open), related reflex#7309 (open) | `[911] memo_hash/verification/clientstate_global_ref_split/` | — |
| CMP-29 | A1-05, 911/anomaly (up_upload_traversal_quiz) | `rx._x.code_block(use_transformers=True)` emits an empty Shiki transformer list | MEDIUM (P2) | 911 (0.9.11a1) | no | **filed-open** reflex#7430 | `[A1] components/component_probe.py`, `components/evidence/probe-*.json` | — |
| CMP-30 | 912/F-008 | `on_click` on a button inside `rx.dropdown_menu.trigger` never runs (upstream Radix pointer handling) | LOW | 912 (0.9.12a1) | no | **filed-open** reflex#7250 | `[912] memo_aschild/` `/triggers` | — |
| CMP-31 | 912/F-012 | `rx.data_editor` overlay (image-preview carousel) cannot open in prod: the badge app-wrap swallows `#portal` | HIGH (impact) | 912 (0.9.12a1) | no | **fixed** in 0.9.12 (#7218; existing reflex#6143 closed) | `[912] components_bumps/gallery`, `components_bumps/verification/` | — |
| CMP-32 | 912/unnumbered (reflex#7255) | `_app_root` nests every app wrap in the previous one; a wrap ignoring its children swallows all lower-priority wraps (general form of CMP-31) | LOW | 912 (0.9.12a1) | no | **filed-open** reflex#7255 | reflex#7255 | — |
| CMP-33 | 912/F-013 | `rx.vars.use_id()` in an `rx.foreach` body returns one id for every item (docs gap) | LOW | 912 (0.9.12a1) | n/a (new API) | **open** — deliberately not filed (2026-09-22) | `[912] components_bumps/NOTES.md` | — |
| CMP-34 | 912/F-015 | `rx.upload_files()` from a toast action or `call_script` callback throws `filesById is not defined` (the case #7156's changelog names) | MEDIUM | 912 (0.9.12a1) | no | **filed-open** reflex#7244 | `[912] event_loop/elapp` `/callback`; verifier `/upbtn` control | — |
| CMP-35 | 912/F-022 | `frontend_lazy_bundled_libraries=True` added ~65 KB of initial JS on every page of the test app | LOW (perf) | 912 (0.9.12a1) | n/a | **filed-open** reflex#7262 | `[912] build_prod_export/NOTES.md` | — |
| CMP-36 | 912/F-027 | CDN fallback URL for an unbundled sub-path `@rx.dynamic` import is malformed (`…/+esm/dist/esm/icons/bug.mjs`) | LOW | 912 (0.9.12a1) | no | **filed-open** reflex#7249 | `[912] build_prod_export/verification/out/vcheck_prod_new.json` | — |
| CMP-37 | 912/unnumbered (reflex#7256) | `rx.Var.create(x)._replace(_var_data=…)` raises `TypeError` | LOW | 912 (0.9.12a1) | no | **fixed** in 0.10.0 (#7306; reflex#7256 closed) | `[912] vars_typing/NOTES.md` O5 | — |
| CMP-38 | 912/unnumbered (reflex#7257) | Recharts `Axis.tick_formatter` accepts only a literal string; function vars raise | LOW | 912 (0.9.12a1) | no | **fixed** in reflex-components-recharts 0.10.0 (#7366; reflex#7257 closed) | `[912] components_bumps/NOTES.md` | — |
| CMP-39 | 912/P7 | `rx.accordion.root(collapsible=True, type="multiple")` triggers a dev React warning | LOW (cosmetic) | 912 (0.9.12a2) | no | **open** — deliberately not filed | `[912] FINDINGS.md` Phase 7 | — |
| CMP-40 | A1-04 | A 1,500-State app builds but renders blank (React mutation-traversal stack overflow) | MEDIUM (P2) | A1 (0.10.0a1) | unresolved (stable fails at 1,300) | **filed-open** reflex#7429 (fix PR #7441 open) | `[A1] enterprise/many_states/REPORT.md`, `QA_EXTRA_STATES=1500`; `[A1] enterprise/a4/scale/REPORT.md` | — |
| CMP-41 | A1-06 | Primitive Progress updates visually but stays indeterminate to accessibility tools (Root lacks value) | MEDIUM (P2) | A1 (0.10.0a1) | no | **filed-open** reflex#7431 | `[A1] components/component_probe.py` | — |
| CMP-42 | A1/obs | Two Grid.js `TypeError`s logged in an initial dashboard run | LOW | A1 (0.10.0a1) | unknown | **unknown** — not reproduced in narrowed or final reruns | `[A1] components/REPORT.md` | — |
| CMP-43 | F-012 | `PageContext.get()` outside a context raises a bare `LookupError` (ContextVar repr only) | LOW | F (0.10.0a1) | no (type change documented in #6553) | **filed-open** reflex#7489 | `[F] thirdparty/verification/classattr/scripts/derive_c.py` | — |
| CMP-44 | F-018 | React 19.3 logs an extra "script tag while rendering" console error when a route module fails to load | LOW | F (0.10.0a1) | yes (React 19.2.8 → 19.3.0) | **open** — not filed (only seen with reflex-clerk) | `[F] thirdparty/apps/tp_components` `/clerk`, `drivers/debug_page.py` | — |
| CMP-45 | N-010 | DataEditor data callback escapes the `rx.foreach` scope: zero editors render, page falls into the error boundary | MEDIUM | N (0.10.0a2; 10-06 lead) | no | **open** — not filed | `[N] board/findings-inbox/dataeditor-1.md` (`/de-foreach`, `focused_driver.py --groups de_foreach`) | — |
| CMP-46 | N-011 | Starting a DataEditor edit by typing loses the leading characters | MEDIUM | N (0.10.0a2; 10-06 lead) | no | **open** — not filed | `[N] board/findings-inbox/dataeditor-2.md` (`typing_driver.py`) | — |
| CMP-47 | N-012 | DataEditor with `on_delete` bound throws `TypeError: undefined.length` and never clears the cell | MEDIUM | N (0.10.0a2; 10-06 lead) | no | **open** — not filed | `[N] board/findings-inbox/dataeditor-3.md` | — |
| CMP-48 | N-013 | Escape right after opening a single-image preview leaves the carousel open | LOW | N (0.10.0a2) | no | **open** — not filed | `[N] board/findings-inbox/dataeditor-4.md` (`--groups de_overlay`) | — |
| CMP-49 | N-014 | Radix form controls' synthetic clicks throw `undefined[0]` when a DataEditor is on the page | LOW | N (0.10.0a2) | no | **open** — not filed | `[N] board/findings-inbox/dataeditor-5.md` | — |
| CMP-50 | N-023 | String Vars use UTF-16 code units; a split surrogate pair in prerendered HTML triggers React #418 | LOW | N (0.10.0a2) | no | **filed-open** reflex#7481 | `[N] events/` evapp `/emoji-rev` | — |
| CMP-51 | N-028 | `window.onerror` throws when the error event has no Error object (ResizeObserver loop), so nothing reaches `handle_frontend_exception` | LOW | N (0.10.0a2) | no | **filed-open** reflex#7482 | `[N] ent_grid/scripts/probe_mantine_pageerror.py` | — |

## 8. Third-party packages and example apps (TP)

| ID | Aliases | Title | Sev | First seen | Regression | Status @ 0.10.0 / rxe 0.9.7 | Repro | Fixture |
|---|---|---|---|---|---|---|---|---|
| TP-01 | F-009 | reflex-chat `initial_messages` leaks messages across sessions (mutable `Field.default` shared by every instance) | MEDIUM | F (0.10.0a1) | no | **filed-open** chat#61; not re-tested on 0.10.0 final (see upgrade guide on shared `.default`) | `[F] thirdparty/apps/tp_components` `/chat-initial`, `drivers/drive_chat_leak.py` | — |
| TP-02 | N-042 | `reflex run --env prod` fails to build any app with a reflex-monaco, reflex-webcam or reflex-clerk page | LOW | N (0.10.0a2) | no | **open** — not filed (no access to those repos) | `[N] thirdparty_a2/bin/prod_probe.sh`, `logs/tp_components-prod-build-matrix.txt` | — |
| TP-03 | N/obs, A4/obs | reflex-clerk 1.0.3 on 0.10: class-level backend-var read returns `Field` (`set_clerk_session` TypeError) and its class writes raise #7516's TypeError (reflex-dynoselect similar) | LOW (downstream) | N (0.10.0a2) | yes vs 0.9.12 | **open** — not filed; package needs `ClassVar`; candidate for a known-incompatible list | `[N] thirdparty_a2/NOTES.md`; `[A4] a4_class_state/NOTES.md` | — |
| TP-04 | A1-07 | Overkey example: Reset keeps the typed client-state input | LOW (P3) | A1 (0.10.0a1) | no | **filed-open** examples#324 | `[A1] components/upgrades/REPORT.md` | — |
| TP-05 | 99/refuted, 912/unnumbered | form-designer: `/form/<id>` places `rx.form.message` outside `rx.form.field` and crashes; no login auto-redirect | LOW | 99 (0.9.9a1) | no | **open** — not filed (reflex-examples not reachable from the QA sandbox) | `[99] up_lorem_form/NOTES.md`; `[912] up_examples_b/` | — |
| TP-06 | 99/refuted, 912/unnumbered | upload example: dependency-less cached `@rx.var files()` never refreshes | LOW | 99 (0.9.9a1) | no | **open** — not filed | `[99] up_upload_clock/NOTES.md` | — |
| TP-07 | 912/unnumbered | basic_crud, twitter and data_visualisation examples ship no alembic directory | LOW | 912 (0.9.12a1) | no | **open** — not filed | `[912] up_examples_a/`, `up_examples_b/` | — |
| TP-08 | 99/refuted | reflexle example discards its "Invalid word" / "already guessed" toasts | LOW | 99 (0.9.9a1) | no | **open** — not filed (example-app logic) | `[99] up_reflexle_snake/NOTES.md` | — |
| TP-09 | 99/refuted | basic_crud: `GET /products/<missing id>` returns 200 with a serialized HTTPException | LOW | 99 (0.9.9a1) | no | **open** — not filed (example-app bug) | `[99] up_local_basic/NOTES.md` | — |

## 9. Docs and changelogs (DOC)

| ID | Aliases | Title | Sev | First seen | Regression | Status @ 0.10.0 / rxe 0.9.7 | Repro | Fixture |
|---|---|---|---|---|---|---|---|---|
| DOC-01 | 99/F-009 (half) | A second bare `rx.App()` in one process now raises `ReflexRuntimeError`, undocumented | MEDIUM | 99 (0.9.9a1) | yes vs 0.9.8 | **documented** — 0.9.9 Breaking Changes (#6382) | `[99] registration_context/NOTES.md` | — |
| DOC-02 | 911/F-027 | reflex-otel's documented env-var recipe exports nothing (`otlp` resolves to gRPC, recipe installs the HTTP exporter) | MEDIUM | 911 (0.9.11a1) | n/a (new package) | **fixed** in reflex-otel 0.1.0 (#7086 sets `OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf`) | `[911] otel/evidence/run9-readme-env-traceback.txt` | — |
| DOC-03 | 911/F-047 | reflex-base's changelog re-lists the two #6933 entries under three versions | LOW | 911 (0.9.11a1) | n/a | **open** — not filed; v0.10.0 reflex-base CHANGELOG still lists them under v0.9.9.post1, v0.9.10.post1 and v0.9.11 | `git show v0.10.0:packages/reflex-base/CHANGELOG.md` (grep 6933) | — |
| DOC-04 | 912/F-002, 912/unnumbered (#7115 `hasattr`, #7131 wording) | 0.9.12 changelog: the #7132 `_get_was_touched` entry describes unreachable behaviour; #7115's `hasattr`/`getattr` change undocumented; #7131 wording | LOW | 912 (0.9.12a1) | n/a | **filed-open** reflex#7260 | `[912] orch_probes/reserved_names_probe.py` | — |
| DOC-05 | 912/F-021 | `frontend_path` is applied only through `rx.asset()`; a literal `src="/…"` silently 404s; undocumented | LOW | 912 (0.9.12a1) | no | **filed-open** reflex#7261 | `[912] build_prod_export/NOTES.md` | — |
| DOC-06 | 912/unnumbered | `rx.asession()` requires `async_db_url`; nothing in the docs says so | LOW | 912 (0.9.12a1) | no | **open** — deliberately not filed | `[912] db_optional_imports/NOTES.md` | — |
| DOC-07 | 911/anomaly (otel) | PR descriptions of #6899/#6901 describe behaviour the shipped otel code lacks (span kind, endpoint fallback) | LOW | 911 (0.9.11a1) | n/a | **moot** — README and docs are correct; only PR text is wrong | `[911] FINDINGS.md` cluster `otel` | — |
| DOC-08 | A1-09 | Changelogs link wrong targets: the callable-default migration entry links issue #6706 (implementing PR is #6770); rxe's AG Grid entry links a 404 `issues/ag-grid-36` | LOW (P3) | A1 (0.10.0a1) | n/a | **open** — ignored at the user's direction; both links are still in reflex v0.10.0 CHANGELOG ("Database" section) and rxe v0.9.7 CHANGELOG | `[A1] tooling/reference/`, `enterprise/reference/` | — |
| DOC-09 | N-002 | No changelog entry for #7462 (sqlmodel cap removal changes naive-datetime semantics on `uv pip install -U`) | LOW | N (0.10.0a2) | n/a | **fixed** in 0.10.0 (#7496; Breaking Changes entry for #7462) | `[N] reverify_db_install/logs/19-naive-uvU-run.log` | upgrade |
| DOC-10 | N-007 | The documented `State._x.default_value()` is not portable to 0.9.x | LOW | N (0.10.0a2) | n/a | **documented** — upgrade guide gives the portable `get_fields()[name].default_value()` (#7496; reflex#7474 closed) | `[N] reverify_core/` | — |
| DOC-11 | A3-03 | A named storage var's key is shared by every ComponentState instance; the a3 changelog example implied per-instance persistence | LOW | A3 (0.10.0a3) | no (0.9.12 shares too) | **documented** — `docs/state_structure/component_state.md` per-component `name=f"theme_{key}"` (via #7516; PR #7514 closed) | `[A3] a3_class_state` (`csbox`) | hydration |
| DOC-12 | A5-05 | Upgrade guide says assigning `State.__fields__["items"].default = []` "was safe" on 0.9 — false (0.9.12 shared the list across sessions; backend `.default` assignment was ignored) | LOW | A5 (0.10.0a5) | n/a | **open** — not filed; sentence still at `docs/changelog/upgrading/upgrading-to-0-10.md:72` in v0.10.0 (suggested rewording in `[A5] verify_class_state5/NOTES.md`) | `[A5] verify_class_state5/NOTES.md` | class_state |
| DOC-13 | A5/obs | #7360's `State.router.headers.cookie` deprecation named `deprecation_version="0.9.13"` inside 0.10 | LOW | A5 (0.10.0a5) | n/a | **fixed** in 0.10.0 (#7523: `deprecation_version="0.10.0"`, `reflex/istate/data.py:173`) | `[A5] FINDINGS.md` "Pre-existing / informational" | — |
| DOC-14 | A5/obs | #7360's cookie deprecation warns only in the compile/server log; `raw_headers["cookie"]` / `["authorization"]` silently become undefined | LOW | A5 (0.10.0a5) | n/a | **documented** — `docs/utility_methods/router_attributes.md` and 0.10.0 Deprecations/Bug Fixes (#7360) | `[A5] a5_hydration_router/NOTES.md` | — |

## 10. The 0.12.0 cycle (reflex 0.12.0a1 → 0.12.0, 2026-12-04 → 2026-12-10)

Every finding the 0.12.0 passes recorded, deduplicated, with its status as of the released **reflex 0.12.0** (tags on
`main`: wave 1 `57579aa04`, reflex-components-core `b4084463c`, reflex `26ceb7439`, all 2026-12-10) and
**reflex-enterprise 0.9.15** / **xy 0.0.10**. Issue and PR states were checked on GitHub on 2026-12-10. New rows continue
each area's numbering; sessions, origins, proxies and deployment shapes get their own area, **SESS**, because 0.12.0
introduced signed browser sessions (#7364) and most of the cycle's findings are about them.

**Campaign keys of this cycle.** Repro paths are relative to the run directory, which is preserved at commit
`d8652f871` of this branch under `prerelease-testing/runs/<dir>/` (`git show d8652f871:prerelease-testing/runs/<dir>/<path>`);
each pass's top-level documents and item notes are also in `history/<dir>/`.

| key | pass | run / `history/` dir | baseline |
|---|---|---|---|
| `121` | 0.12.0a1 exploration (6 clusters + verifiers), 2026-12-04; FINDING-001…019 | `2026-12-04-v0.12.0a1` | 0.11.0 (+ rxe 0.9.14) |
| `122` | 0.12.0a2 re-verification + gap clusters, 2026-12-08; FINDING-020…040, guide re-check G-1…G-16 | `2026-12-08-v0.12.0a2` | 0.11.0, a1 |
| `123` | 0.12.0a3 release gate (sessions, replicas, proxies), 2026-12-08; FINDING-041…047 | `2026-12-08-v0.12.0a3` | 0.11.0, a2 |
| `124` | 0.12.0a4 re-gate, 2026-12-08/09; observations O1…O3. `124H` = HTML/URL adversarial probe (F1…F4), `124U` = 0.11 → 0.12 upgrade-path probe (U-1…U-13) | `2026-12-08-v0.12.0a4` | a3 |
| `12P` | sessions and proxies adversarial probe on a4, 2026-12-09; its own FINDING-042…051 | `2026-12-09-v0.12.0-adversarial` (`sessions-proxies/`) | 0.11.0 |
| `12S` | uploads, state managers and events adversarial probe on a4, 2026-12-09; A…D + unnumbered | `2026-12-09-v0.12.0-adversarial` (`uploads-state-events/`) | 0.11.0 |
| `125` | 0.12.0a5 final verification, 2026-12-09; N1, N2 | `2026-12-09-v0.12.0a5` | a4 |
| `120` | smoke of the published 0.12.0 finals, 2026-12-10 | `2026-12-10-v0.12.0` | 0.11.0, a5 |

**Numbering collision.** The a3 gate (`123`) and the sessions/proxies probe (`12P`) both numbered findings
FINDING-042…047 for different defects. Always qualify them: `123/F-042` (replica key mismatch, uploads 403) is not
`12P/F-042` (Codespaces). The next pass should continue at **FINDING-052** and check the registry before numbering.

### Earlier registry rows re-verified in this cycle

| Registry ID | Result in the 0.12.0 cycle | Where |
|---|---|---|
| HYD-01, HYD-02 | still fixed on 0.12.0a1 (fixture f1combo and cvstore) | `[121] sessions/NOTES.md` |
| ENT-16, DOC-14 | still fixed / changed: no client token in any URL, log, HTML, DOM or REST body; the session cookie is removed from the headers app code sees | `[121] sessions/`, `enterprise/` |
| EVT-04 | still fixed (prod + Redis, default and 3 workers, 6/6) | `[121] bgstate/out/evt04-*` |
| STATE-05, STATE-11…19 | still fixed (identical to 0.11.0 on all 54 class_state probes) | `[121] bgstate/class_state/` |
| CMP-01, EVT-02 | still fixed (hostile upload names, malformed `client_error`); the 12S probe fuzzed 300k names on top | `[121] forms_upload/`, `[12S] uploads/fuzz.py` |
| ENT-01, ENT-02, CLI-03 | deprecated shims still work with their notices | `[121] enterprise/` |
| ENT-29, ENT-30 | still fixed (prerendered AG Grid column_defs; OIDC cross-tab logout) | `[121] enterprise/out/` |
| PKG-08, PKG-09 | still fixed (fresh `reflex[db]` on 3.11–3.14, pip and uv) | `[121] upgrade/logs/pkg.log` |
| PKG-05 | **regressed** in 0.12.0a1 (121/F-016: reflex floored radix/sonner/plotly/dataeditor at 0.11-era releases, so `pip install -U reflex` missed the #8018 toast injection fix), **fixed** for a2 by #8130; the 0.12.0 wheel floors every sibling at its final | `[122] findings_a2/verify/f016/`, `[120] out/reflex-requires.txt` |
| STATE-20, STATE-21 | changed by design: sessions saved by 0.11.0 reset cleanly on 0.12 (session enforcement), no traceback | `[121] upgrade/NOTES.md` |

### SESS — browser sessions, origins, proxies and deployment shapes

| ID | Aliases | Title | Sev | First seen | Regression | Status @ 0.12.0 / rxe 0.9.15 | Repro | Fixture |
|---|---|---|---|---|---|---|---|---|
| SESS-01 | 121/F-002 (S-4) | Plain HTTP to a non-loopback host (prod on an intranet, dev by LAN address): the browser drops the `Secure` session cookie, state resets on every reload, every upload 403 | HIGH | 121 (a1) | yes vs 0.11.0 | **fixed** in 0.12.0 (#8132, #8147 Safari); re-verified a2–a5 in Chromium, Safari and Firefox | `[121] sessions/NOTES.md` S-4; `[122] sessions_a2/` tests 1-4 | sessions |
| SESS-02 | 121/F-005 (S-3) | Two copies of one app on different ports of one host reset each other's state on every reload when they sign with different keys (the default without `REFLEX_SECRET_KEY`) | LOW | 121 (a1) | yes vs 0.11.0 | **open** — not filed (maintainer: the only fix is too complex); one shared key avoids it | `[121] sessions/NOTES.md` S-3 | — |
| SESS-03 | 121/F-008 (S-1) | `app.modify_state` without a session from a plain thread, executor or `call_soon_threadsafe` ran as `SessionToken.SYSTEM` (fail open) | LOW (security hardening) | 121 (a1) | n/a (new feature) | **fixed** in 0.12.0 (#8141, #8156: context-less code fails closed; SYSTEM for lifespan tasks only) | `[121] sessions/fix-s1/`; `[122] sessions_a2/` f008 | — |
| SESS-04 | 121/F-009 (S-2) | A `REFLEX_SECRET_KEY` shorter than 32 bytes stops `reflex run` with a 30-line raw traceback | LOW | 121 (a1) | n/a | **filed-open** reflex#8200 | `[121] sessions/NOTES.md` S-2 | — |
| SESS-05 | 122/F-020 | Backend replicas signing with different keys (including step 1 of the documented one-step key rotation) put every tab into a ~100 req/s session/socket loop; clicks lost, nothing logged | HIGH | 122 (a2) | n/a (new feature; 0.11.0 replicas work) | **fixed** in 0.12.0 (#8166: no reconnect storm; rotation docs now 3 steps); 0 loops on a3, a4, a5 | `[122] deploy_gaps_a2/NOTES.md` "ISSUES / A"; `[123] replicas_a3/NOTES.md` | sessions |
| SESS-06 | 122/F-021 | Behind a TLS-terminating proxy with no `api_url`/`deploy_url` (the repo's own `docker-example/production*` recipes) the session exchange returns 403: state lost on every reload, uploads 403 | HIGH | 122 (a2; present since a1) | yes vs 0.11.0 | **fixed** in 0.12.0 (#8165); verified with real Caddy and nginx on a3–a5 | `[122] orchestrator/NOTES.md`; `[123] proxies_a3/NOTES.md` | sessions |
| SESS-07 | 122/F-023 | SESS-03's fix bypassed on free-threaded CPython (and `PYTHON_THREAD_INHERIT_CONTEXT=1`): executor threads keep SYSTEM or another request's session | MEDIUM (security hardening) | 122 (a2) | no | **fixed** in 0.12.0 (#8170); a3 refuses all 37 in-process cases, Redis 3 workers and dev | `[122] fix-f023/`; `[123] sessions_a3/NOTES.md` A | — |
| SESS-08 | 122/F-024, 123 (widened) | Redis, several workers: a SIGKILLed worker, a granian SIGTERM panic, a reload during a long event chain, or (a3) even a clean SIGTERM in ~4 of 50 restarts gives open tabs a new client token and drops their state; nothing logged | MEDIUM | 122 (a2) | no (0.11.0 too) | **filed-open** reflex#6345 (repro comment added); `link_token_to_sid` treats a stale socket record as a live tab | `[122] runtime_gaps_a2/NOTES.md` t_kill; `[123] replicas_a3/NOTES.md` VERIFICATION | — |
| SESS-09 | 122/F-026 | Dev with `api_url` on the LAN address and the page opened at localhost: both cookies blocked as cross-site, state resets, uploads 403, nothing logged | LOW | 122 (a2; since a1) | yes vs 0.11.0 | **filed-open** reflex#8191 | `[122] sessions_a2/NOTES.md` ISSUE 2 (`d_cookie_matrix.py`) | sessions |
| SESS-10 | 122/F-027 | App in a cross-site iframe over plain HTTP loses its session on every reload (every engine for a non-loopback app; Safari also for localhost); the upload 403 tells the user to reload | LOW | 122 (a2) | yes vs 0.11.0 (documented) | **filed-open** reflex#8196; unchanged in the a3/a4 Safari and Firefox runs | `[122] webkit/`; `[123] webkit/SAFARI_FIREFOX_REPORT.md` | webkit |
| SESS-11 | 122/F-028 | A forged `Origin: http://…` on an HTTPS-only deployment got the plain cookie and used up the once-per-worker plain-HTTP warning | LOW | 122 (a2) | n/a | **fixed** in 0.12.0 (#8197: an http Origin on a request that arrived over https is ignored); verified on a5 | `[122] sessions_a2/NOTES.md` VERIFICATION ISSUE 2; `[125] targeted/scripts/p8197*.sh` | — |
| SESS-12 | 122/F-029, 12P/F-051 | Without a shared key, workers started by granian/uvicorn reject each other's sessions; the worker log says `REFLEX_SECRET_KEY is not set … when reflex run restarts`, and after a restart the backend blames "different REFLEX_SECRET_KEY values" | LOW | 122 (a2) | n/a | **filed-open** reflex#8199 (the browser side was improved by #8166: prod console prints only the status, the dev hint names the key) | `[122] deploy_gaps_a2/NOTES.md` §1; `[12P] sessions-proxies/lifecycle-NOTES.md` | — |
| SESS-13 | 122/F-038 | A 0.12 page whose socket reaches a 0.11.0 backend (mixed-version rolling deploy, tabs left open across a rollback) looks connected but drops every event | MEDIUM | 122 (a2) | n/a (#8089 moved the token into the CONNECT auth) | **documented** — upgrade guide: upgrade every backend with the frontend, reload tabs after a rollback (G-16); not filed (one-time upgrade issue) | `[122] upgrade_paths_a2/NOTES.md` §1-2, I-2 | — |
| SESS-14 | 122/F-039 | EmbedPlugin with `cors_allowed_origins=["*"]` (valid in 0.11) gets no session: state lost on every host reload, uploads 403, nothing logged | LOW | 122 (a2) | yes in behaviour (intended: `*` is not trusted for sessions) | **documented** in `sessions.md` and the guide; the `cors_allowed_origins` docstring gap is part of reflex#8193 | `[122] upgrade_paths_a2/NOTES.md` I-1 | — |
| SESS-15 | 122/F-040 | Re-upgrading to 0.12 after a rollback within `redis_token_expiration` restores each tab's pre-rollback state | LOW | 122 (a2) | n/a | **documented** — the guide says to clear the store at rollback (G-16) | `[122] upgrade_paths_a2/NOTES.md` I-3 | — |
| SESS-16 | 123/F-041 | A proxy that rewrites `Host` and sends `X-Forwarded-Host`, with `trusted_proxy_hops` as documented (Azure Front Door, Apache defaults, nginx `$proxy_host`), loses every session: state resets, uploads 403 | HIGH | 123 (a3; since a1) | yes vs 0.11.0 | **fixed** in 0.12.0 (#8186; X-Forwarded-Host counts for the session only with `Sec-Fetch-Site: same-origin`); blocked the final, verified on a4/a5 with real nginx and Caddy, Safari and Firefox | `[123] FINDING-041.md`, `proxies_a3/NOTES.md` "ISSUES / X"; `[124] drivers/g_browser.sh` | sessions |
| SESS-17 | 123/F-042 | Replicas with different keys: uploads 403 after a reload, and the page and the troubleshooting entry say to reload, which does not help | LOW | 123 (a3) | n/a (new feature) | **open** — not filed (on the a3 post-release list); the 3-step rotation never creates the state | `[123] replicas_a3/NOTES.md` "ISSUES / 1" | — |
| SESS-18 | 123/F-043 | The refused-origin warning tells an `Origin: null` page to add `null` to deploy_url / cors_allowed_origins, which cannot work and turns off the same-origin websocket | LOW | 123 (a3) | n/a | **open** — not filed | `[123] sessions_a3/NOTES.md` C.1, V.3 | — |
| SESS-19 | 123/F-044 | One forged request uses up the once-per-worker refused-origin warning, so the log names only the forged origin | LOW | 123 (a3) | no (same class as 0.11's websocket warning) | **open** — not filed (#8197 fixed only the plain-HTTP warning, SESS-11) | `[123] sessions_a3/NOTES.md` C.3, V.3 | — |
| SESS-20 | 12P/F-042 | GitHub Codespaces dev mode lost state on every reload: the page origin (`<name>-3000.app.github.dev`) was not trusted for the session exchange | HIGH if real (emulated) | 12P (a4) | yes vs 0.11.0 | **fixed** in 0.12.0 by #8214 (Codespaces run in preview mode on one port); verified in emulation on a5, **never checked in a real Codespace** | `[12P] sessions-proxies/devfwd-NOTES.md`; `[125] targeted/scripts/cs.conf` | — |
| SESS-21 | 125/N1 | `reflex run --env dev` in a Codespace never connects: #8214 removed the api_url rewrite, so the websocket goes to the Vite port | LOW-MEDIUM | 125 (a5) | yes vs a4 and 0.11.0 (from #8214) | **documented** — the #8214 breaking note in reflex-base's 0.12.0 changelog and the guide name `REFLEX_API_URL=https://$CODESPACE_NAME-<backend port>.$GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN`; a code fix was deferred to after 0.12.0, no issue yet | `[125] NOTES.md` "New findings" | — |
| SESS-22 | 12P/F-043 | Clock skew between replicas: the session codec had zero leeway on `iat`, so a replica 1 s behind rejected its peer's credentials (state lost, uploads 403) | MEDIUM | 12P (a4) | yes vs 0.11.0 | **fixed** in 0.12.0 (#8210: `iat` up to 60 s ahead accepted, larger skew logged once per worker); verified on a5 (-5/-30 s keep state, -90 s logs) | `[12P] sessions-proxies/lifecycle-NOTES.md`; `[125] drivers/g_skew.sh`, `targeted/scripts/skew_codec.py` | sessions |
| SESS-23 | 12P/F-044 | A tab without the session cookie loses its state on every websocket reconnect (network blip, proxy reload), not only on reload as documented | MEDIUM | 12P (a4) | yes vs 0.11.0 | **documented** (#8211: docs and the refused-origin warning say "every reload and every reconnect"); resuming an in-band session on reconnect is a possible later fix, not filed | `[12P] sessions-proxies/lifecycle-NOTES.md` | — |
| SESS-24 | 12P/F-045 | A site served on both http and https with `api_url=https://…`: the http page's session POST fails the CORS preflight, state lost on reload | LOW-MEDIUM | 12P (a4) | yes vs 0.11.0 | **documented** (#8211: redirect http to https, or list both origins) | `[12P] sessions-proxies/proxies-NOTES.md` | — |
| SESS-25 | 12P/F-046 | Dev behind a one-hostname-per-port forwarder (Gitpod, VS Code dev tunnels, Coder, two ngrok tunnels) needs `deploy_url` (and api_url, vite allowed hosts) now | MEDIUM | 12P (a4) | yes vs 0.11.0 (with a correct hint) | **documented** (#8211) | `[12P] sessions-proxies/devfwd-NOTES.md` | — |
| SESS-26 | 12P/F-047 | Plain HTTP only: a sibling subdomain or on-path attacker adds a second `reflex_session_<hash>` cookie with `Domain=<parent>`, and the victim has no session until cookies are cleared (DoS only; fixation refused) | LOW | 12P (a4) | yes vs 0.11.0 | **open** — not filed; suggestion: log the duplicate-cookie case once | `[12P] sessions-proxies/attack-NOTES.md` | — |
| SESS-27 | 12P/F-048 | Cold tabs wait on a `navigator.locks` lock for the first tab's exchange; a stalled (not failed) POST leaves other tabs unhydrated with no feedback, up to 10 s each, serially | LOW | 12P (a4) | n/a | **open** — not filed (related, separate: reflex#8225, pages without Web Locks) | `[12P] sessions-proxies/lifecycle-NOTES.md` | — |
| SESS-28 | 12P/F-049 | Session max age is not enforced on a live socket: events keep working after expiry while uploads return 403 (up to 3.5 days at defaults) | LOW | 12P (a4) | n/a | **open** — not filed | `[12P] sessions-proxies/lifecycle-NOTES.md` | — |
| SESS-29 | 12P/F-050 | Behind a Host-rewriting proxy with X-Forwarded-Host, a browser that sends no `Sec-Fetch-Site` (Safari < 16.4, a WAF that strips it, any plain-HTTP page) gets session 403 and needs `deploy_url` | LOW | 12P (a4) | n/a (consequence of SESS-16's fix) | **documented** (#8186's docs) | `[12P] sessions-proxies/proxies-NOTES.md` | — |

### Other areas (rows continue each area's numbering)

| ID | Aliases | Title | Sev | First seen | Regression | Status @ 0.12.0 / rxe 0.9.15 | Repro | Fixture |
|---|---|---|---|---|---|---|---|---|
| HYD-17 | 121/F-007 | Blocked localStorage (or any cross-site iframe with third-party cookies blocked): the whole app shows "Application Error" (pre-existing), and behind it the 0.12 session bootstrap never connects | LOW | 121 (a1) | partly (Application Error since 0.11.0) | **fixed** in 0.12.0 (#8195; reflex#8190 closed); a5: a real third-party-cookie-blocked iframe renders and connects | `[121] streams/NOTES.md`; `[125] targeted/scripts/d_storage_iframe.py` | — |
| STATE-38 | 121/F-010 | Mixin type-mismatch warning goes through the deprecated `console.warn`, adding a deprecation notice that blames the user's class | LOW | 121 (a1) | n/a | **open** — issue draft 23 not filed | `[121] bgstate/logs/p_mixins*.txt` | — |
| STATE-39 | 121/F-011, 122/obs | `ImmutableStateError` hint "Use `async with self`" is wrong for an `rx.get_state` result under Redis; the `SessionAuthorizationError` for an `rx.SharedState` token says "client token" | LOW | 121 (a1) | n/a | **open** — issue draft 16 not filed | `[121] bgstate/verify/` | — |
| STATE-40 | 121/F-012 | `BaseVarShadowsInheritedVarError` deprecation said "deprecated in version 0.11.0" | LOW | 121 (a1) | n/a | **fixed** in 0.12.0 (#8167) | `[123] orchestrator/f012.txt` | — |
| STATE-41 | 121 (rxe MCP root cause) | Bare `app.state_manager.modify_state` on a session that already ran an event is read-only on the memory and disk managers (#7313 tree locks); Redis is unaffected | MEDIUM | 121 (a1) | yes vs 0.11.0 | **open** — rxe fixed its own use (ENT-44); whether to document it for other downstream code was left undecided | `[121] enterprise/NOTES.md` | — |
| STATE-42 | 123/F-045 | Free-threaded 3.14t + Redis + several granian (thread) workers: intermittent "attached to a different loop" on state access (one Redis client shared across loops) | LOW | 123 (a3) | no (0.11.0 on 3.14t too) | **open** — not filed | `[123] sessions_a3/NOTES.md` A.3, V.3 | — |
| STATE-43 | 124/O1, 12S/D (second item) | Server code that still pushes to a SharedState with the 0.11 recipe `rx.BaseStateToken(ident=room, cls=Room)` succeeds silently and writes a state no client sees (#8180 changed the ident) | LOW-MEDIUM | 124 (a4) | yes (documented breaking change, silent) | **documented** (#8180 breaking note, guide "Shared states"); a runtime warning for a SharedState class without the shared prefix was suggested, not filed | `[124] NOTES.md` G7; `[12S] statemgr/t16_shared_legacy_token.py` | state_managers |
| STATE-44 | 124U/U-3 | `state_auto_setters=True` is ignored unless Reflex loaded the config before the State class was defined (direct imports, pytest, notebooks); CLI paths are fine | MEDIUM | 124U (a4) | yes vs 0.11.0 | **open** — not filed, not in the guide; calling `get_config()` first works around it | `[124] upgrade_probe/REPORT.md` U-3 | — |
| STATE-45 | 125/N2 | Redis: a SharedState room of 240 members where 60+ members send at the same instant loses messages (pool timeout / lock expiry; uncapped pool worse); the disk manager keeps all | LOW-MEDIUM | 125 (a5) | no (a4 failed a single message, STATE-47) | **open** — post-final issue candidate, not filed | `[125] targeted/scripts/t13c_fanout_any.py`, `t_msg.py` | state_managers |
| STATE-46 | 12S/A | State writes from a worker thread (`rx.run_in_thread`, `run_in_executor`, `ThreadPoolExecutor`, `threading.Thread`) raised `ImmutableStateError` although the handler held the lock | MEDIUM-HIGH | 12S (a4) | yes vs 0.11.0 | **fixed** in 0.12.0 (#8209: `rx.run_in_thread` and `asyncio.to_thread` write; raw executors and threads are refused with a message naming those two, as the fragment documents) | `[12S] statemgr/t15_executor.py`, `events/t8_threads.py`; `[125] targeted/scripts/t15b.py` | state_managers |
| STATE-47 | 12S/B | redis-py ≥ 8 caps the async pool at 100 connections; Reflex passed no cap, so >100 concurrent events hit `MaxConnectionsError` and SharedState rooms >100 members lost fan-out (0.11.0 on redis-py 8 too) | HIGH (impact) | 12S (a4) | no (dependency change) | **fixed** in 0.12.0 (#8212: `BlockingConnectionPool`, 50 by default, `REFLEX_REDIS_MAX_CONNECTIONS`); a5: 1000/1000 events, 240-member room 0 errors | `[12S] statemgr/t14_redis_pool.py`; `[125] targeted/scripts/t13b_fanout_default.py` | state_managers |
| STATE-48 | 12S/C | Background task `get_state(<linked SharedState>)` outside `async with self` clobbered the client's private copy (memory/disk) or raised `ReflexRuntimeError` (Redis) | MEDIUM | 12S (a4) | yes vs 0.11.0 | **fixed** in 0.12.0 (#8213: `ImmutableStateError` on every manager, private copy intact) | `[12S] statemgr/t11_shared_bg_read.py`, `t10_shared_private_clobber.py` | state_managers |
| STATE-49 | 12S | Redis keeps one TTL per substate key, refreshed only on write: an active session loses substates it only reads (e.g. auth) after `redis_token_expiration`; the disk manager has the same shape through mtime purge | MEDIUM | 12S (a4) | no | **open** — not filed ("good candidate for the next patch") | `[12S] statemgr/t6_partial_expiry.py`, `t12_disk_partial.py` | state_managers |
| STATE-50 | 12S | Redis: a mutable captured outside the lock and mutated inside `async with self` sends a delta but is not saved (one sub-case raised in 0.11, silent in 0.12) | LOW | 12S (a4) | partly | **open** — not filed | `[12S] statemgr/t5_proxy.py` | state_managers |
| STATE-51 | 12S | `SharedState._linked_from` never forgets tokens: each event costs one `is_token_connected` check per token ever linked | LOW (perf) | 12S (a4) | no | **open** — not filed | `[12S] statemgr/t3_linked_from.py` | state_managers |
| STATE-52 | 12S | `app.modify_state` for the handler's own token from inside that handler deadlocks on every manager | LOW | 12S (a4) | no | **open** — not filed | `[12S] statemgr/t1_self_modify.py` | state_managers |
| STATE-53 | 12S | An unpicklable backend var: memory works, disk logs only `Error processing write queue` and loses the tree on restart, Redis raises | LOW | 12S (a4) | no | **open** — not filed | `[12S] statemgr/t7_pickle.py` | state_managers |
| STATE-54 | #8213 review | Substates of a linked SharedState, and computed vars after unlink, show stale values until the next delta or a reload | LOW | review of #8213 | no | **filed-open** reflex#8223 | reflex#8223 | — |
| EVT-19 | 121/F-006 | `rx.call_script` / `rx.call_function` scripts lost 76 module names and `event` changed meaning (#7870), listed only under Performance | LOW | 121 (a1) | yes vs 0.11.0 | **documented** — #8194 calls it out as a breaking change in the 0.12.0 changelog | `[121] streams/NOTES.md`; `[122] findings_a2/` t4_scope | — |
| EVT-20 | 121/F-013, 121 decision 7 | An event payload over 1 MB (e.g. a form with a named file input, whose bytes now ride the websocket) is dropped with no message on either side | LOW | 121 (a1) | partly (named file inputs: 0.11 sent the fakepath string) | **filed-open** reflex#8192 (named `type="file"` inputs keep the 0.11 behaviour there) | `[121] forms_upload/NOTES.md` | — |
| EVT-21 | 12S/D (first item) | An event with an unknown handler name logs the whole Event, including `router_data.headers` (Cookie, Authorization) and the payload | MEDIUM | 12S (a4) | no | **open** — not filed; fix: log the name and txid only | `[12S] events/t6_cookie_log.py` | — |
| EVT-22 | 12S | An event with a non-string `name` leaks one `event_processor._futures` entry each, forever (20k messages: +72 MB), plus a traceback | LOW | 12S (a4) | no | **open** — not filed | `[12S] events/t2_hostile.py` | — |
| EVT-23 | 12S | No per-token event queue cap; a disconnected client's queued events stay queued (50k slow events: 46,757 still queued 8 s after disconnect) | LOW | 12S (a4) | no | **open** — not filed | `[12S] events/t3_flood.py` | — |
| EVT-24 | 12S | python-socketio buffers binary attachments without limit (one socket: 78 → 427 MB) | LOW | 12S (a4) | no (upstream) | **open** — upstream, not filed | `[12S] events/t5_rawws.py` | — |
| EVT-25 | 12S | An awaited `rx.call_script` that starts during a reconnect blip raises `BrowserDisconnectedError` at once, while in-flight calls get the grace period | LOW | 12S (a4) | n/a (new in 0.12) | **open** — not filed | `[12S] events/pw_scriptloop.js` | — |
| EVT-26 | 12S | Queued foreground events start and are then cancelled during shutdown or hot reload | LOW | 12S (a4) | no | **open** — not filed | `[12S] events/t7_shutdown.py` | — |
| ENT-42 | 121/F-001, E-1 | reflex-enterprise 0.9.14 AG Grid ModelWrapper / SSRM show no rows when the backend is on another origin (always in dev): its fetch omitted the new HttpOnly session cookie | HIGH | 121 (a1) | yes (downstream) | **fixed** in rxe 0.9.15 (rxe#318) | `[121] enterprise/NOTES.md`; `[122] downstream_a2/` | enterprise |
| ENT-43 | 121/F-003, E-2 | ModelWrapper's Add dialog stored False for boolean columns (checkbox with an id but no name, #7540) | MEDIUM | 121 (a1) | yes (downstream) | **fixed** in rxe 0.9.15 (rxe#318) | `[122] downstream_a2/verify/logs/add-a2-*.txt` | enterprise |
| ENT-44 | 121 (rxe unit suite) | rxe MCP upload tools failed with "State is read-only" on reflex 0.12 (bare `state_manager.modify_state`, see STATE-41); the `retrieve_state` stale-claim preflight broke the same way | MEDIUM | 121 (a1) | yes (downstream) | **fixed** in rxe 0.9.15 (rxe#320) | `[122] downstream_a2/NOTES.md` | enterprise |
| ENT-45 | 122/F-022, rxe draft E1 | Plain-HTTP prod page from a non-loopback host: a same-origin GET carries no Origin, so it gets no session; rxe AG Grid's `/abstract-wrapper-data` GET returns 403 and the grid is empty | MEDIUM | 122 (a2) | yes vs 0.11.0 + rxe 0.9.15 | **open** — rxe issue draft E1 not filed; reflex behaves as `sessions.md` documents | `[122] sessions_a2/NOTES.md`, `downstream_a2/verify/out/entgrid-v-a2-prod-*` | — |
| ENT-46 | 122/obs, rxe draft E2 | fastmcp logs a full ERROR traceback for an anonymous read of a protected resource (rxe 0.9.14 too) | LOW | 122 (a2) | no | **open** — rxe issue draft E2 not filed | `[122] downstream_a2/NOTES.md` | — |
| ENT-47 | 124U/U-13 | rxe `/_reflex/events/openapi.yaml` returns 500 without pyyaml; a TailwindV4 → V3 switch on an existing `.web` fails the build | LOW | 124U (a4) | no | **open** — not filed | `[124] upgrade_probe/REPORT.md` | — |
| PKG-16 | 121/F-019 | Building `reflex-components-core` from its sdist loses `core/upload.pyi` (the published wheel and sdist are fine: 122 stubs on the final) | LOW | 121 (a1) | n/a | **open** — issue draft 26 not filed; not re-checked on the final | `[121] preflight/NOTES.md` | — |
| PKG-17 | 124U/U-1 | Leaf component finals floor `reflex-base >= 0.10.x` and reflex 0.11.0 / 0.10.1 do not cap them, so a fresh install of a pinned `reflex==0.11.0` app gets markdown 0.12 (sanitizer), plotly 0.11 (Plotly.js 4), gridjs 0.10.1 and radix 0.12 | MEDIUM | 124U (a4) | n/a (packaging) | **open** — shipped as is (no floor raise before wave 1); the final smoke saw `reflex==0.11.0` today resolve those leaves, `pip check` clean, prod 9/9 | `[124] upgrade_probe/REPORT.md` U-1; `[120] out/smoke-pinned011-today-prod.json` | release_smoke |
| PKG-18 | 124U/U-4, U-5 | Reflex-only upgrade commands leave reflex-enterprise 0.9.13/0.9.14 and xy 0.0.9 in place with no warning; `uv sync` after `uv lock --upgrade-package reflex` also drops httpx/certifi/httpcore | LOW | 124U (a4) | n/a | **open** — not filed; the guide gives only the pip command | `[124] upgrade_probe/REPORT.md` U-4, U-5 | — |
| CLI-38 | 121/F-004 | `REFLEX_*` variables the app module loads with `load_dotenv()` no longer reach the config (silent Redis and database fallback) | MEDIUM | 121 (a1) | yes vs 0.11.0 (intended, #7144) | **documented** (upgrade guide; `env_file` is the replacement); no warning added | `[121] guide/NOTES.md` | — |
| CLI-39 | 121/F-017 | The #7958 makemigrations fix lives in the `alembic/env.py` template, so apps initialized before 0.12 keep crashing | LOW | 121 (a1) | n/a | **open** — issue draft 25 not filed | `[121] upgrade/NOTES.md` | — |
| CLI-40 | 122/F-025 | Workers started by an ASGI server's own `--workers` each run the full compile into the shared `.web` (intermittent worker crash, once a 0-byte `bun.lock`) | MEDIUM | 122 (a2) | no | **filed-open** reflex#8189 (maintainer's fix shape in the issue: compile only when the framework sets a flag) | `[122] deploy_gaps_a2/NOTES.md` "ISSUES / C" | — |
| CLI-41 | 122/F-034 | `reflex export --zip-dest-dir` into a new directory packs the previous export's zips into `backend.zip` | LOW | 122 (a2) | no | **open** — issue draft 22 not filed | `[122] bugfix_sweep_a2/NOTES.md` #8042 | — |
| CLI-42 | 124U/U-2 | `reflex deploy` after a local upgrade ships the stale `reflex==0.11.0` requirements pin with a 0.12 frontend (a 0.12 page on a 0.11 backend is SESS-13) | MEDIUM-HIGH if the build honors the pin | 124U (a4) | n/a | **unknown** — what the hosted build installs was never verified | `[124] upgrade_probe/REPORT.md` U-2 | — |
| CMP-52 | 121/F-014, 12S | `/_upload` answers 500 with a traceback for a `files` part that is a plain form field, for a handler without an upload parameter, and for a chunked request without Content-Type | LOW | 121 (a1) | no | **filed-open** reflex#8203 (the first case; the other two are the same family) | `[121] forms_upload/NOTES.md`; `[12S] uploads/t_basic.py` | — |
| CMP-53 | 121/F-015, 124U/U-11 | `rx.upload` used only inside an app wrap, or `rx.get_upload_url` / `get_upload_dir` used only in a handler: a fresh backend-only start does not serve `/_upload` | LOW | 121 (a1) | no | **open** — issue draft 15 not filed | `[121] forms_upload/NOTES.md`; `[124] upgrade_probe/REPORT.md` | — |
| CMP-54 | 121/F-018 | #7905: a reading-getter compile failure is a raw traceback; a type-correct `initial_value=[]` can still fail with IndexError | LOW | 121 (a1) | n/a | **open** — issue draft 24 not filed | `[121] upgrade/NOTES.md` | — |
| CMP-55 | 122/F-030 | `rx.plotly` event handlers never attach when a map figure's tiles fail to load (plotly.js 4 rejects the react promise) | LOW | 122 (a2) | no | **open** — issue draft 19 not filed | `[122] guide_claims_a2/NOTES.md` | — |
| CMP-56 | 122/F-031, 122/obs | `StringVar.title()` differs from Python for ǆ, ß and ligatures; `StringVar.split()` with no argument splits into characters | LOW | 122 (a2) | no | **open** — issue drafts 17 and 18 not filed | `[122] guide_claims_a2/NOTES.md` | — |
| CMP-57 | 122/F-032 | `rx.plotly`'s `on_relayout` passes no data to a Python handler, while the plotly changelog and docs describe its `map.*` keys | LOW (docs) | 122 (a2) | no | **open** — comment for reflex#4532 drafted, not posted | `[122] guide_claims_a2/NOTES.md` | — |
| CMP-58 | 122/F-033 | `rx.plotly(data=<Figure \| None var>)` logs the "Passing None … deprecated" warning for the case the plotly changelog says is fixed | LOW | 122 (a2) | no | **open** — issue draft 21 not filed | `[122] guide_claims_a2/NOTES.md` | — |
| CMP-59 | 124/O2, 12S | A leading `<letter>:` in an upload filename is dropped as a drive prefix on every OS (`9:30 notes.txt` → `30 notes.txt`), while the #8181 fragment says colons become `_` | LOW | 124 (a4) | no (0.11 drops it too) | **open** — not filed | `[124] NOTES.md` G7; `[12S] uploads/fuzz.py` | — |
| CMP-60 | 124/obs | `rx.download(url=<state Var>)` returned from a backend handler downloads a file named after the JS identifier | LOW | 124 (a4) | no (a3 too) | **open** — not filed | `[124] drivers/g7_fix.py` | — |
| CMP-61 | 124H/F1 | `rx.html` built at runtime from state (a computed var returning a component, an event handler) is not sanitized by default: the value is a plain `str` there, so it counts as literal HTML | MEDIUM | 124H (a4) | n/a (#8185 default) | **documented** (#8208: pass `sanitize=True` there) | `[124] adversarial-html-urls/REPORT.md` F1 | — |
| CMP-62 | 124H/F2, F4 | Sanitizing silently strips common safe HTML (inline `style`, `<style>`, `<iframe>`, `target`; in markdown `class`, `<video>`, `<u>`, `<mark>`); `rx.cond` of two literals counts as state HTML | MEDIUM (breakage) | 124H (a4) | yes (documented breaking change) | **documented** (#8185 breaking note, guide section, #8208 `sanitize=False` list); a dev console warning when DOMPurify removes something was suggested, not filed | `[124] adversarial-html-urls/REPORT.md` F2, F4 | — |
| CMP-63 | 124H/F3 | Sanitized `rx.html` still allows forms with external actions, external images, `class` and unprefixed `id`/`name` (DOM clobbering of `#root`, `getBackendURL`) | LOW | 124H (a4) | n/a | **open** — not filed; hardening idea `FORBID_TAGS: ["style", "form"]`, `SANITIZE_NAMED_PROPS` | `[124] adversarial-html-urls/REPORT.md` F3 | — |
| CMP-64 | 124H/obs, 124/obs | `rx.markdown` in `rx.foreach` logs a React hook-order error when the list grows; `rx.markdown` returned from a computed var renders nothing; literal markdown with an inline event handler logs React #231 | LOW | 124H (a4) | no (a3 too) | **open** — not filed | `[124] adversarial-html-urls/REPORT.md` | — |
| CMP-65 | 12S | Uploads: the documented chunked handler keeps one open file per filename and the streaming parser has no part-count cap (20,000 empty parts → `Too many open files`); a chunked body without the closing boundary is accepted; bound upload args are not type-checked; a client disconnect keeps a buffered handler's partial writes | LOW | 12S (a4) | no | **open** — not filed; fix: cap file parts in `_UploadChunkMultipartParser`, close the previous handle in the docs example | `[12S] uploads/t_dos.py`, `t_basic.py`, `t_cmp.py` | — |
| TP-10 | 122/F-037, xy draft X1 | `xy[reflex]` floors reflex ≥ 0.9.6 with no cap, so an xy 0.0.8 app upgraded to reflex 0.12 renders no charts (server-side token error only) | LOW | 122 (a2) | yes (downstream) | **documented** (guide "Upgrading xy": xy ≥ 0.0.10); not filed (one-time upgrade issue) | `[122] downstream_a2/NOTES.md` | — |
| TP-11 | 124U/U-12 | reflex-examples `dalle` breaks on 0.12 (`rx.input(id="prompt_text")` without `name`, #7540) | LOW | 124U (a4) | yes (examples repo) | **open** — fix belongs in reflex-examples, not filed | `[124] upgrade_probe/REPORT.md` | — |
| DOC-15 | 121 GUIDE_REVIEW (6 inaccuracies, 14 missing), 122 G-1…G-16 | The 0.12 upgrade guide (PR #8125) against the alphas: every review and re-check item | MEDIUM | 121 (a1) | n/a | **fixed** — #8125 merged into the train and shipped with 0.12.0 (`docs/changelog/upgrading/upgrading-to-0-12.md`), complete through a5 | `history/2026-12-04-v0.12.0a1/GUIDE_REVIEW.md`, `history/2026-12-08-v0.12.0a2/GUIDE_RECHECK.md` | — |
| DOC-16 | 122/F-035 | The #8115 changelog line did not say that a leveled handler in `rxconfig.py` lowers the `reflex` logger and that NOTSET handlers then get DEBUG records | LOW | 122 (a2) | n/a | **fixed** (#8194 qualifies the fragment) | `[122] findings_a2/` L-1 | — |
| DOC-17 | 122/F-036 | Self-hosting docs: a hand-written proxy must echo `Sec-WebSocket-Protocol`; "drops the port and connects to its own origin" really means port 443 | LOW | 122 (a2) | no | **filed-open** reflex#8193 | `[122] deploy_gaps_a2/NOTES.md` | — |
| DOC-18 | 123/F-046 | nginx's default passive health check with websocket upstreams gives ~10 s of 502s during a rolling restart; self-hosting.md has no upstream example warning about it (`max_fails=0`) | LOW | 123 (a3) | no | **open** — not filed | `[123] replicas_a3/NOTES.md` | — |
| DOC-19 | 123/F-047 | The docker-example Caddyfiles answer unforwarded paths (an app's `/api/*`) with 404.html and HTTP 200 | LOW | 123 (a3) | no | **open** — not filed | `[123] proxies_a3/NOTES.md` | — |
| DOC-20 | 124U/U-6…U-10 | Upgrade notes missing from the guide: `client_token` is now 65 characters without dashes (was a UUID); #8181 filename rewrites; `rx.toast.provider(hotkey=…)` now needs a list; incidental re-exports gone from `reflex.state` / `reflex.app` / `reflex.istate.proxy`; the `@rx.dynamic` deprecation text lacks its version | LOW | 124U (a4) | n/a | **open** — not filed | `[124] upgrade_probe/REPORT.md` | — |
| DOC-21 | 12P (docs gaps) | `scaling.md`, `deploy-to-gcp.md` and `databricks.md` showed multi-replica starts without `REFLEX_SECRET_KEY` | MEDIUM | 12P (a4) | n/a | **fixed** (#8211) | `[12P] sessions-proxies/FINDINGS.md` | — |

## 11. The 0.12.1 cycle (reflex 0.12.1a1 → 0.12.1, 2026-12-16 → 2026-12-17)

Every finding of the 0.12.1 pass, with its status as of the released **reflex 0.12.1** (reflex-base, core and radix
0.12.1, sonner 0.10.2, dataeditor 0.10.3, plotly 0.11.1, otel 0.2.2, reflex-hosting-cli 0.2.10) and **reflex-enterprise
0.10.0**. The baseline was 0.12.0. IDs are this pass's own `FINDING-0NN`; qualify them as `1210/F-0NN`, since earlier
cycles used the same numbers.

**Campaign key.** `1210` is the 0.12.1a1 pass, its a2 re-verification and the final smoke (`history/2026-12-16-v0.12.1/`).
Repro paths are relative to the run directory, preserved at commit `82adb1b12` of this branch under
`prerelease-testing/runs/2026-12-16-v0.12.1a1/` (`git show 82adb1b12:prerelease-testing/runs/2026-12-16-v0.12.1a1/<path>`). A repro that starts with `fixtures/`
is a maintained copy under `prerelease-testing/fixtures/`, made portable, with its run command and the expected result
in that area's README; the run-directory path follows it for the original logs.

| ID | Title | Sev | Regression vs 0.12.0 | Status @ 0.12.1 | Repro |
|---|---|---|---|---|---|
| 1210/F-001 | rxe 0.10.0 AuthPlugin app with a dynamic route crashes at startup (`_init_cookie_dependencies()` TypeError) | HIGH | yes (#8269) | **fixed** (#8336); rxe needs no change | `fixtures/enterprise/dynroute/` (run `enterprise/src/dynroute`, `enterprise/probes/addvar_probe.py`) |
| 1210/F-002 | reflex floors the re-released leaf packages at their old finals, so upgrades keep the old leaves | MEDIUM | yes (PKG-05) | **fixed** (#8329) | `fixtures/upgrade/packaging/pip_upgrades.sh` (run `packaging/NOTES.md`) |
| 1210/F-003 | `reflex run --env prod` stopped by a signal to its process group exits 1 | MEDIUM | yes (#7906) | **fixed** (#8334) | `fixtures/upgrade/lifecycle/bin/sig_matrix.sh` (run `build-plugins-cli/scripts/sig_matrix.sh`, `reverify-a2/runtime/sig/`) |
| 1210/F-004 | untyped submit buttons in `rx.dialog.close` / `alert_dialog.action` stop submitting | MEDIUM | yes (#8233) | **fixed** (#8328): they submit again, with a dev deprecation warning; the break moves to 0.13 | `fixtures/components/` `run.sh dialog` (run `components/apps/dlgapp`, `reverify-a2/components/`) |
| 1210/F-005 | an older opentelemetry-sdk is reported as "not installed", no telemetry | MEDIUM | yes (#8115) | **fixed** (#8330) | `fixtures/otel/sdk136.sh` (run `otel-workflow/NOTES.md`) |
| 1210/F-006 | inline `rx.toast.provider` loses the Radix theme tokens | LOW | yes (#8279) | **fixed** (#8326, sonner 0.10.2) | `fixtures/components/` `run.sh toast` (run `components/apps/vcapp`, `reverify-a2/components/drivers/drive_toast2.py`) |
| 1210/F-007 | Redis authentication errors are retried for about 5 s | LOW | yes (#8138) | **fixed** (#8327) | `fixtures/state_managers/` `run_redis_events.sh auth`, `ev14/run_ev14.sh` (authfail) (run `shared-redis/NOTES.md`) |
| 1210/F-008 | PostCSS pin below Vite 8.3.8's range, a second PostCSS nested under vite | LOW | yes (#8317) | **fixed** (#8331) | `fixtures/upgrade/packaging/postcss_check.sh` (run `upgrade/NOTES.md`) |
| 1210/F-009 | `enable_state=False` compile error asks for an `rx.State` subclass | LOW | newly reachable (#7630) | **fixed** (#8332) | `vars-compiler/NOTES.md` |
| 1210/F-010 | `reflex cloud scan` uploads `reflex.db` | LOW (privacy) | no | **fixed** (#8333, hosting-cli 0.2.10; reflex 0.12.1 requires it) | `fixtures/upgrade/packaging/scan.sh` (offline; run `packaging/NOTES.md`) |
| 1210/F-011 | reflex-otel instrumentation floors unsatisfiable with api>=1.37 | LOW | yes (#8115) | **fixed** (#8330) | `fixtures/otel/floors.sh` (run `packaging/NOTES.md`) |
| 1210/F-012 | `StringVar.replace` no longer expands `$1`/`$&` | LOW | intended (#8136) | **documented**: Breaking entry with migration | `vars-compiler/NOTES.md` |
| 1210/F-013 | a block that never leaves `async with self` stalls the tab; with Redis it ends in `LockExpiredError` | LOW | intended (#8252) | **documented** in the #8252 entry | `fixtures/state_managers/statemgr/e_open_block.py` (run `events-locking/NOTES.md`) |
| 1210/F-014 | back-to-back `async with self` blocks in a task keep the event open | LOW | yes (#8252) | **mitigated**: warning after 10 rounds (#8339); redesign is #8340; #8338 parked | `fixtures/state_managers/` `run_redis_events.sh b2b`, `ev14/` (run `LOW_IMPACT_VALIDATION.md`, `reverify-a2/runtime/`) |
| 1210/F-015 | about 10 s to fail an event during a Redis outage | LOW | yes (#8138) | **filed** #8359 (P2) | `fixtures/state_managers/statemgr/r_dead_modify.py` (run `shared-redis/NOTES.md`) |
| 1210/F-016 | keyword-partial trigger arguments move to the unbound parameters | LOW | intended (#8078) | **closed** as intended: the old rule skipped as many parameters as were bound, so a keyword binding could send the trigger into a bound parameter | `events-locking/NOTES.md` |
| 1210/F-017 | keyspace notifications are not re-enabled after a Redis restart | LOW (MEDIUM with oplock) | no | **filed** #8360 (P3); workaround: `notify-keyspace-events` in the server config | `fixtures/state_managers/statemgr/r_restart_notify.py` (run `shared-redis/drive_redis_restart.py`) |
| 1210/F-018 | the esbuild CSS minifier still loses precision with TailwindV4Plugin | LOW | new setting (#8015) | **filed** #8361 (P2) | `build-plugins-cli/NOTES.md` |
| 1210/F-019 | `path_ops.rm` can leave `.web/node_modules` unreadable | LOW | no | **filed** #8362 (P2) | `fixtures/upgrade/inst/scripts/rm_chmod_probe.py` (run `build-plugins-cli/scripts/rm_chmod_probe.py`) |
| 1210/F-020 | `reflex init` fetches AGENTS.md from a feature-branch URL | LOW | no | **fix PR** #8363: AGENTS.md from the agent-skills `v1` tag; keep the `aditya/agentsmd` branch for released 0.12.1 | `reports/lowimpact-compiler-cli.md` |
| 1210/F-021 | rxe AuthPlugin dynamic route renders without the route arg | LOW | no | **open**; deferred to the AuthPlugin move into this repo | `fixtures/enterprise/dynroute/` (run `enterprise/NOTES.md`) |
| 1210/F-022 | pre-existing lows: `rx.memo` param named `key`, env.py tracebacks, namespace arity tracebacks, gunicorn orphans, stale Tailwind postcss config, oversize-toast "bytes", plugin head ValueError, unvalidated `frontend_css_minifier`, rxe REST/MCP anomalies | LOW | no | **triaged**: filed E3 #8377 (P2), E4 #8378, H2 #8381, PKG-16 #8448, gunicorn #8453, plugin head #8475, `Literal` config #8476 (P3), stale postcss #8459 (P2); "bytes" fixed in PR #8460; V2 (`key`/`ref` memo params) under separate validation; D1/D2 and the rxe anomalies not filed. The informational SQLite `-wal`/`-journal`/`*.sqlite` upload is #8477 (P2) | `FINDINGS.md` FINDING-022 |

Informational, from the a2 re-verification: an alpha reflex floors its leaves at their alphas, so pip keeps an older
alpha leaf in an existing environment (the final floors at finals); the `.db` scan rule is a suffix match shared with
`reflex deploy`, so SQLite `-wal`, `-journal` and `.sqlite` files are still uploaded by both; an `AuthorizationError`
injected into redis-py's async connect is still retried, because redis-py re-wraps it (no real server path raises it
there).

## Refuted and reclassified claims

Claims a verifier refuted or reclassified as not-a-defect. Kept so the next pass does not re-file them; not counted in
the summary. Where a refuted claim exposed a real defect, the defect has its own row.

| Campaign claim | Verdict | Where |
|---|---|---|
| 99: PR #6863 "`import reflex` bootstraps the loggers" is not literal | wording in a PR description only | `[99] FINDINGS.md` "Refuted" |
| 99: transient "incorrect peer dependency react-router@7.18.2" bun warnings during the 0.9.8 → 0.9.9 migration | benign by design | `[99] up_counter_todo/`, `up_local_basic/` |
| 99: fresh prerelease-enabled `reflex[db]` pulls pydantic 2.14.0b1 | same on 0.9.8; resolver flag semantics | `[99] up_lorem_form/` |
| 99: enterprise prod untestable without a paid subscription | licensing behaviour, not a defect | `[99] ent_map_dnd/` |
| 99: MCP plugin `IncompleteFieldDefinitionWarning` (pydantic-settings) | upstream warning | `[99] ent_misc/` |
| 99: form-designer / upload / reflexle / basic_crud example quirks | example-app bugs, not reflex (rows TP-05…TP-09) | `[99] FINDINGS.md` Phase 2 refuted |
| 912/F-005: a narrow `deps=` cannot narrow router dependencies | `deps=[State.router.url], auto_deps=False` narrows; additive by design | `[912] router_vars/verification/scripts/v_narrow_deps.py` |
| 912/F-007: #7136's `REFLEX_STATE_ALLOW_RESERVED_NAMES` escape hatch missing | promised only in the PR description | `[912] FINDINGS.md` |
| 912/F-009: `rx.cond` evaluates both branches eagerly | only raw `rx.Var("<js>")` literals are inlined (JS semantics) | `[912] memo_aschild/verification/app_boomy` |
| 912/F-014: #7124's import path fails | module path works; `from … import code` never did | `[912] components_bumps/` |
| 912/F-020: `@rx.dynamic` never re-renders | delta carries the component; CDN blocked in sandbox (exposed CMP-36) | `[912] build_prod_export/verification/` |
| 912/F-021: literal asset `src` not prefixed with `frontend_path` | by design (`rx.asset()`); docs gap DOC-05 | `[912] build_prod_export/` |
| 912/F-026: #7083 changelog understates the `rx.Model` change | wording covers every subclass | `[912] db_optional_imports/` |
| 912: masked cached-var `AttributeError` still present | fixed by #7115 on 0.9.12a1 (CMP-07) | `[912] ent_aggrid/scripts/probe_masked_attrerror.py` |
| 912: a failing `rx.asession()` in a background task is invisible | an error toast is shown (DOC-06 remains) | `[912] db_optional_imports/verification/shots/` |
| 912: npm stickiness has no way back | `REFLEX_USE_NPM=0` restores bun | `[912] dev_server_cli/verification/scripts/lock_probe.sh` |
| 912: "#6181 halves the on_load render count" | measurement noise (bimodal on every version) | `[912] FINDINGS.md` Phase 7 |
| 912/P7: declaring `get_delta` is rejected | blanket reserved-member guard with a working opt-in (cosmetic message row STATE-35) | `[912] FINDINGS.md` Phase 7 |
| F: "0.9.12 passes the computed-var storage test deterministically" | 0.9.12 is hash-seed dependent (HYD-02 kept, MEDIUM) | `[F] FINDINGS.md` |
| F: pre-connect navigation is a MEDIUM regression | same race on 0.9.12 (HYD-06, LOW) | `[F] FINDINGS.md` |
| F: class-level backend attr change breaks published packages broadly | only reflex-clerk / reflex-dynoselect, both already broken | `[F] FINDINGS.md` |
| F: `uv pip install 'reflex==0.10.0a1'` without `--prerelease=allow` fails | uv prerelease semantics, same on every alpha | `[F] FINDINGS.md` |
| F: `instance._backend_vars` still exists and returns None | reserved `ClassVar[None]` for pickle compatibility | `[F] FINDINGS.md` |
| F partial leads closed by N: `rx.select` id-only payload; nested-dialog form submit propagation; nested event list `TypeError`; `temporal.offline_disconnect`; `api.*` sibling/dataclass checks; failing substate `__init__`; recharts tick-formatter checks; prod master-detail / memo-grid failures | usage, pre-existing by design, passing on rerun, or explained by N-025 (ENT-29) | `[N] FINDINGS.md` "events", "dataeditor", "ent_grid" |
| A3-05 reported as a regression | pre-existing; folded into CLI-24 | `[A3] FINDINGS.md` |
| A4-03 reported as a race defect | consistent last-writer-wins (HYD-11) | `[A4] verify_hydration/NOTES.md` |
| 121: importing the removed `StateProxy` / `ReadOnlyStateProxy` / `ImmutableMutableProxy` gives a bare ImportError | refuted: intended breaking change of #7313, listed in the 0.12 changelog | `[121] FINDINGS.md` "Refuted" |
| 121: a named `<input type=file>` sends raw bytes over the websocket and > 1 MB submits vanish (regression) | reclassified: the size drop is pre-existing; the bytes change follows #7540; see EVT-20 | `[121] forms_upload/NOTES.md` |
| 121: `app.modify_state` runs as SYSTEM "once the request context is lost" | narrowed: only fresh contextvars scopes (plain thread, executor, `call_soon_threadsafe`); see SESS-03 | `[121] sessions/NOTES.md` VERIFICATION |
| 122: same-origin GET without Origin gets no session (HIGH, reflex) | reclassified MEDIUM: reflex behaves as `sessions.md` documents; the break is rxe's (ENT-45) | `[122] sessions_a2/NOTES.md` |
| 122: graceful restart with a yielding background task resets the tab | narrowed: granian's SIGTERM panic, pre-existing (SESS-08) | `[122] runtime_gaps_a2/NOTES.md` |
| 122: ASGI workers crash-loop and truncate `bun.lock` | reclassified: pre-existing and rare; the crash loop was not reproduced (CLI-40) | `[122] deploy_gaps_a2/NOTES.md` |
| 122: `on_relayout` never reaches the backend in prod | narrowed: only when map tiles fail (CMP-55) | `[122] guide_claims_a2/NOTES.md` |
| 122: a DEBUG handler in `rxconfig.py` changes logging (regression) | reclassified: documented #8115 behaviour; changelog wording (DOC-16) | `[122] findings_a2/` |
| 122: EmbedPlugin with `cors_allowed_origins=["*"]` loses state (MEDIUM) | reclassified LOW: intended and documented (SESS-14) | `[122] upgrade_paths_a2/NOTES.md` |
| 123: restarts give tabs a new token (all three clusters) | traced to SESS-08 (pre-existing), not to #8165/#8166 | `[123] FINDINGS.md` "Refuted or narrowed" |
| 120: a static export on another origin gets a websocket 403 without `REFLEX_DEPLOY_URL` | not a regression: 0.11.0 does the same, and the sessions guide documents it | `[120] SMOKE.md` |

## Untriaged cluster observations

Mentioned in cluster summaries but never numbered, verified or filed. Status for all: **unknown**. Not counted in the
summary.

| Campaign | Observation | Where |
|---|---|---|
| 99 | 0.9.9a1 enterprise prod newly required `frontend-port == backend-port` | `[99] ent_map_dnd/NOTES.md` |
| 911 | Stale `__pycache__` after a same-second double save | `[911] hmr_runtime/NOTES.md` |
| 911 | Vite "Could not Fast Refresh" for `context.jsx` | `[911] hmr_runtime/NOTES.md` |
| 911 | Duplicate HMR frames | `[911] hmr_runtime/NOTES.md` |
| 911 | A background task is killed by a dev worker restart | `[911] hmr_runtime/NOTES.md` |
| 911 | One extra reload when toggling `REFLEX_DEV_PROD_REACT` | `[911] hmr_runtime/NOTES.md` |
| 911 | `hybrid_property` error quality: a `None` var function renders nothing / bakes "None" into f-strings; list/dict getters yield plain containers at class level; a `TYPE_CHECKING`-only dataclass annotation hides its attributes; `len(var)` raw TypeError | `[911] hybrid_property/NOTES.md` |
| 911 | First click on a Highcharts point after a fresh load sends no websocket frame | `[911] ent_mantine_highcharts_tickets/NOTES.md` ISSUE-6 (911/F-049 b) |
| N | `REFLEX_FRONTEND_LAZY_BUNDLED_LIBRARIES=true` crashes lambda `cell_renderer` → Radix component with React #130 | `[N] ent_grid/NOTES.md`; `[A3] a3_ent_grid/NOTES.md` |
| A3 | `rx.badge(params.value)` in an AG Grid renderer shows a JSON-quoted value; AG Grid warning #306 for `tooltip_field` (0.9.12 + rxe a5 too) | `[A3] a3_ent_grid/NOTES.md` |
| A3 | Every returning visit rewrites every storage value at boot (cookie `max_age` slides; raw cookies set outside reflex come back URL-encoded) — by design as on 0.9.12; a4 limits it to `sync=False` keys | `[A3] a3_hydration/NOTES.md` |
| 122 | One supersedes burst on a2 + Redis returned `cancelled=true` for a call whose body ran and whose change was kept (1 run, not on the memory manager) | `[122] runtime_gaps_a2/NOTES.md` |
| 122 | glide-data-grid logs `column.type is undefined` ~12 times per load for an unknown column type (#7823 fallback works) | `[122] bugfix_sweep_a2/NOTES.md` |
| 122 | `--json --loglevel warning` still prints the two banner lines; `reflex compile` of an uninitialized app prints the SitemapPlugin warning twice | `[122] FINDINGS.md` "Smaller observations" |
| 123, 12P | nginx `Host $host` (no port) in front of a non-default public TLS port: websocket refused on 0.12 and 0.11 alike; the warning never mentions the port or `$http_host` | `[123] proxies_a3/NOTES.md`; `[12P] sessions-proxies/proxies-NOTES.md` |
| 12P | Open questions: does Reflex Cloud inject one stable `REFLEX_SECRET_KEY` per app across machines and restarts? Does the Databricks Apps proxy keep `Host`? | `[12P] sessions-proxies/FINDINGS.md` |
| review of #8212 | A tab that starts a background event and then clicks can end at 19/20 clicks with no error (seen on main) | not tracked |
| 125 | With storage denied, React Router's inline scroll-restoration script logs a SecurityError (caught; upstream) | `[125] NOTES.md` |

## Harness lessons (not product findings)

Recorded by the campaigns about their own tooling; relevant to anyone reusing the fixtures.

- `[A1] REVIEW.md` 1–4: the runtime browser driver's pass flag ignores console errors and HTTP failures; the ORM
  subprocess does not itself drop `PYTHONPATH`; unexpected failures can discard partial evidence before it is
  written; the Free-tier credential helper checks a lexical path prefix (`..` escapes it).
- Never `pkill -f "reflex run"` (it matches the invoking shell); kill by pid or listening port. Terminating
  `reflex run` can orphan the vite / react-router process that keeps the frontend port bound (`[911] README.md`,
  `[912] README.md`).
- Create venvs from a neutral cwd: inside the reflex checkout uv's `exclude-newer` hides fresh alphas, and the
  checkout's `reflex/` shadows the install. `uv pip install reflex==<alpha>` without `--upgrade` (or without naming the
  component alphas) leaves stable component packages in place.
- Pin `pydantic<2.14` and `sentry-sdk<3` under `--prerelease=allow`; add `greenlet` to any 0.9.x `reflex[db]` venv.
- Enterprise dev needs `CI=true` (or the offline wheel); enterprise prod is behind the paid-tier gate.
- Explorer "regression" claims need a same-machine baseline run on the previous stable; several were refuted because
  that baseline was skipped (912/F-016, F-003's 5/5 claim, A3-05).

0.12.0 cycle:

- Real proxies in the cloud container: `apt-get update && apt-get install -y nginx caddy` (nginx 1.24, Caddy 2.6.2).
  Parallel agents each bind 80/443 on their own loopback IP (127.0.0.x); Caddy's global block
  `admin off; default_bind <ip>; skip_install_trust; auto_https disable_redirects` makes that work. Serve the TLS proxy
  on 443: the frontend drops a non-443 https port for the event URL.
- Chromium needs `--no-proxy-server` (or `--proxy-server=direct://`) and an IP origin to reach loopback vhosts;
  hostnames set through `--host-resolver-rules` get reset by the agent proxy. curl needs `--noproxy '*'`.
- `--prerelease=allow` pulls whatever is newest: httpx 1.0.dev (new API) and redis 8.2.1b2 broke venvs. Pin `httpx<1`
  and `redis==8.2.0`, or pin the alpha packages explicitly with `--prerelease=explicit`.
- Never `pkill -f "reflex run"` without scoping: it also kills the servers of agents running beside you. Start each
  server in its own session and stop that session (`fixtures/sessions/bin/srv_start.sh`, `srv_stop.sh`). Let the
  session leader record its own pid (`setsid bash -c 'echo $$ > pidfile; exec reflex ...'`): `$!` after `setsid` can
  name a parent that already exited when `setsid` had to fork (it did under the agent's background runner), and a
  stop by that pid then misses the server.
- #8176 (`strict = true` dynamic versioning): a shallow clone builds reflex as `0.11.0.dev0` even with tags. Unshallow
  the clone, or set `UV_DYNAMIC_VERSIONING_BYPASS` for a local build. Release workflows use `fetch-depth: 0`.
- `check_wheel_sources.py` (the skill script) still reports false FAILs since #7794 moved the frontend to
  `packages/reflex-frontend` (it ships as `reflex_base/.templates/web`), and it reports reflex files as different when
  the pair compared belongs to a sibling package whose reflex is installed at another version.
- PyPI lag: a stock `pip install` minutes after an upload can still see the old index; retry a minute later. Use
  `--no-cache-dir` (pip) / `--refresh` (uv) so local index caches don't hide the release either.
- pip ≥ 26 `--uploaded-prior-to <ISO time>` rebuilds what a user had before the release (`reflex` as of the day before
  the train, or the last alpha) with stock pip: the cleanest "upgrade from" baseline.
- npm publishing new radix packages mid-run broke fresh bun installs: `XDG_CONFIG_HOME` pointing at a `.bunfig.toml`
  with `[install] minimumReleaseAge = 7200` works around it.
- A Playwright pin newer than `/opt/pw-browsers`: symlink a `chromium*-<wanted build>` dir to the installed one, set
  `PLAYWRIGHT_BROWSERS_PATH`, and run with `--tracing off`.
- The rxe mock IdP failed with authlib 1.10.0b1 in the alpha venv: pin `authlib<1.10` or run the IdP from `prev-ent`.
- `reflex init --template <url>` is blocked in the sandbox (GitHub archives 403); clone reflex-examples / templates.
- Free-threaded venvs: `UV_PROJECT_ENVIRONMENT=<dir> uv sync --python 3.14t --no-dev`.
- Two passes numbered FINDING-042…047 independently (section 10): check this registry and the latest run before
  numbering, and continue at FINDING-052.
- The a3, a4, a5 and probe runs lived only in scratch and a shared folder until close-out. Commit each run directory to
  this branch as the pass goes.

- **1210: dispatching by pending fragments misses fixes.** A fix that only edited an already-materialized news fragment
  (#8326 on sonner) leaves its package with nothing pending, so `continued-prerelease` skipped it and the alpha shipped
  without the fix. Before each dispatch, also list train packages whose source changed since their last tag
  (`git diff --stat <tag> HEAD -- packages/<pkg>/src`).

## Re-verify on every pass

The fixed regressions most likely to come back, in priority order. Run the original repro with the last broken version
as a positive control first.

| # | Registry ID | What to check | Why it can regress | Fixture |
|---|---|---|---|---|
| 1 | HYD-01, HYD-02 | A fresh browser profile gets **nothing** written to localStorage/sessionStorage/cookies on first load; a computed var's hydration-time storage rewrite reaches the browser | Any change to `hydrate_and_load` / the boot delta / `applyClientStorageDelta` (#7460, #7493, #7505 all touched it) | hydration |
| 2 | HYD-08, HYD-09 | `sync=True` LocalStorage with 3+ tabs at ~100 ms RTT, session restore, on_load stamps: 0 storms, all tabs and storage converge | Boot-echo and storage-event handling in `state.js` (#7505) | hydration |
| 3 | ENT-30 | OIDC cross-tab logout (`vdrv.py away/stale/xtab`); a core `get_delta` override sees boot-time storage values | Boot sequence must keep routing client storage through `get_delta` (#7493) | enterprise |
| 4 | ENT-29 | Prod, prerendered route: AG Grid with state-valued `column_defs` and `detail_cell_renderer_params` renders on full load and reload | Depends on rxe ≥ 0.9.7 and on render-before-`window.__reflex` ordering | enterprise |
| 5 | ENT-16, DOC-14 (#7360) | No `client_token`/`session_id` in REST/MCP responses; no cookie or credential header in any websocket frame, prerendered HTML or DOM | Any router-data or serialization rename silently defeats redaction | enterprise |
| 6 | EVT-06 | A `cache=False` var withheld by a `get_delta` override is delivered once the override releases it | Delta dedupe bookkeeping (#6946, #7216) | — |
| 7 | STATE-05 | `type(rx.State) is BaseStateMeta`; a `BaseStateMeta`-derived metaclass on a State subclass constructs; all rxe modules import | Any metaclass/validation refactor | — |
| 8 | STATE-11…19 | `State.x = …` / `mock.patch.object(State, "x", …)` raise the documented TypeError naming the declaring state; patching the field round-trips; dev guard rejects `_x__y` | #7516 / #7519 guard paths | class_state |
| 9 | STATE-20, STATE-21 | Schema hash identical across consecutive builds; previous-alpha pickles load; 0.9 → 0.10 sessions survive | Field/default changes alter the saved-state schema | class_state |
| 10 | PKG-09, PKG-08, PKG-05 | Fresh `reflex[db]` on 3.11–3.14 with pip and uv: greenlet present, migrations apply on a fresh DB; a stock install resolves the whole train | Upstream dependency releases (SQLAlchemy, sqlmodel) and floor changes | upgrade |
| 11 | CLI-16 | Dev backend refuses fast while the app module is broken and after shutdown; stays bound across hot reload | Granian supervisor socket handling (#7114, #7217) | — |
| 12 | EVT-04 | Prod + Redis + default workers: 6/6 backend-initiated deltas delivered | Worker identity assignment at fork (#7108) | — |
| 13 | HYD-15, CMP-05 | Backend-only / prebuilt-frontend workers serialize state referencing bundled libraries; module-scope `bundle_library()` survives compile | Bundled-library registry lifecycle (#7096, #7109) | enterprise |
| 14 | CMP-31 | Prod with the default badge: `#portal` and every lower-priority app wrap reach the DOM; data_editor overlay opens | App-wrap nesting (#7218; general form still open as CMP-32) | components (`run.sh grid`) |
| 15 | CMP-11 | Moment pages: un-localed siblings stay English next to a `locale="fr"` moment; `locale="en"` builds in prod | Component bumps (react-moment) | components (`run.sh grid`) |
| 16 | ENT-01, ENT-02, CLI-03 | `dynamic.bundled_libraries`, `reflex.page.DECORATED_PAGES`, `get_config(reload=True)` still work with a DeprecationWarning | Deprecated shims are scheduled for removal in 1.0; rxe still reading them would break | enterprise |
| 17 | CMP-01, EVT-02 | Hostile upload filenames stay inside the upload dir; `client_error` with no payload is ignored without a traceback | Security fixes in network-facing handlers | — |
| 18 | SESS-01, SESS-09 | Cookie matrix, dev and prod single port, pages on localhost / 127.0.0.1 / a LAN address over plain HTTP: exact `Set-Cookie` strings, state across reload / nav / back, upload 200, a new tab starts fresh | Cookie attributes and the plain-HTTP path (#8132, #8147, #8197) | sessions |
| 19 | SESS-06, SESS-16 | Real nginx and Caddy: TLS proxy that keeps Host with no api_url (docker-example Caddyfiles of the tag), Host-rewriting proxy + X-Forwarded-Host with `trusted_proxy_hops=1`, split deployment, `backend_path`: session 200, upload 200, state across reload, nav, second context and backend restart | Origin trust in `session_middleware.py` (#8165, #8186) | sessions |
| 20 | SESS-16 | Fixation: a cross-site page posting a stolen bootstrap credential with its own `X-Forwarded-Host` through a pass-through proxy under `cors_allowed_origins=["*"]` gets 403 and plants no cookie (positive control: a3 + #8186's first commit) | The `Sec-Fetch-Site` guard of #8186 | sessions |
| 21 | SESS-05 | Replicas with different keys behind strict round robin: about 2 session POSTs and at most 1 socket open per load, 0 clicks lost in a 60 s idle window; the 3-step key rotation as rolling restarts loses no click | Reconnect logic in `state.js` (#8166) | sessions |
| 22 | SESS-22 | Replicas with skewed clocks: -5 s and -30 s keep state, -90 s logs one warning | `_CLOCK_LEEWAY` in the session codec (#8210) | sessions |
| 23 | SESS-03, SESS-07 | `app.modify_state` from a plain thread, an executor and `call_soon_threadsafe` fails closed on CPython 3.12 and on free-threaded 3.14t (and 3.14 with `PYTHON_THREAD_INHERIT_CONTEXT=1`); lifespan tasks still run as SYSTEM | Context propagation for threads (#8141, #8170) | sessions |
| 24 | STATE-46, STATE-47, STATE-48 | Writes from `rx.run_in_thread` / `asyncio.to_thread` succeed, raw threads are refused with the documented message; 1000 concurrent events and a 240-member SharedState room on Redis with the default pool; unlocked `get_state` of a linked SharedState in a background task raises | Lock ownership via contextvars, the Redis pool default, SharedState linking (#8209, #8212, #8213) | state_managers |
| 25 | HYD-17, SESS-10 | Safari and Firefox session matrix on a Mac, first party and in same-site / cross-site iframes, plain HTTP and HTTPS, behind the Host-rewriting proxy; storage denied | Browser cookie partitioning and storage policies change with browser releases | webkit |
| 26 | PKG-05, PKG-17 | After the final: stock pip (no `--pre`) fresh install, `-U` from the previous final and from the last alpha (`--uploaded-prior-to`), `reflex==<previous final>` today, `reflex[db]`: all finals, `pip check` clean, app 9/9 in dev, prod and export | Sibling floors written by the release waves | release_smoke |
| 27 | ENT-42, TP-10 | Current reflex-enterprise (AG Grid state grid, ModelWrapper and SSRM rows) and xy (`xy[reflex]` prod charts) on the new reflex. ENT-43 (the Add dialog) has no fixture yet: re-check it by hand with the repro in its row | Downstream packages depend on session cookies and router data | release_smoke |
| 28 | 1210/F-001 | reflex-enterprise AuthPlugin with a dynamic route, and the `add_var` probe, compile and serve on the new reflex | Changes to `_init_var_dependency_dicts` or `_update_substate_vars` (#8269, #8336) | enterprise (`dynroute/run.sh`) |
| 29 | 1210/F-004 | Dialog submit matrix: untyped, `type="submit"` and `type="button"` buttons in `rx.dialog.close` and `alert_dialog.action`, valid and invalid forms, Cancel on an invalid form, dev and prod, both motion settings | `submitFormBeforeClose` (#8233, #8328); the 0.13 break | components (`run.sh dialog`) |
| 30 | 1210/F-003 | `reflex run --env prod` stopped by group SIGINT/SIGTERM exits 0 with 1 and 2 workers; a second signal forces 130/143 | granian shutdown override (#7906, #8334) | upgrade (`lifecycle/bin/sig_matrix.sh`) |
