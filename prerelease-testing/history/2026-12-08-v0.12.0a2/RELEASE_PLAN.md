# Release plan: what blocks 0.12.0 after a2, and what gets filed

Based on `FINDINGS.md` (0.12.0a2, 2026-12-08) and `GAP_ANALYSIS.md`. The rubric is the skill's: fix before release when
a finding is a confirmed regression against 0.11.0 with real impact, security-relevant, or trivially small. Each entry
names the arm that put it there. The a1 plan is `../2026-12-04-v0.12.0a1/RELEASE_PLAN.md`.

## The call
- **No release at 0.12.0a2.** FINDING-020 and FINDING-021 are HIGH, verified, and in documented production setups.
- **Release after the next build** passes the re-verification gate in `GAP_ANALYSIS.md`:
  - the original repros, with real Caddy and nginx;
  - the session regression sweep, in Chromium, Safari and Firefox;
  - a second deployment-shape sweep;
  - the final's stock-install smoke.

## Fix before release (in flight)
| finding | arm | work | gap check |
|---|---|---|---|
| FINDING-021: TLS proxy without `api_url`/`deploy_url` → session 403, uploads 403 | regression, high impact (the repository's own docker examples; self-hosting.md says it works) | [PR #8165](https://github.com/reflex-dev/reflex/pull/8165) "Keep sessions behind a TLS-terminating proxy without api_url". Its thread ran the real Caddy and nginx shapes: 200, state kept, console empty. | FINDING-028 (a forged `http://` Origin uses up the plain-HTTP warning on an HTTPS deployment) has the same cause, the trusted `X-Forwarded-Proto` being ignored. Check whether #8165 covers `session_middleware.py:218` too. sessions.md "Set `api_url` ... including when TLS terminates at a reverse proxy" should match whatever #8165 makes true. |
| FINDING-020: replicas with different keys (and rotation step 1) loop ~100 session requests/s per tab | regression vs 0.11.0 replicas, high impact (lost clicks, silent) | [PR #8166](https://github.com/reflex-dev/reflex/pull/8166) "Stop the session reconnect loop between backends with different keys" | The rotation procedure in sessions.md ("Changing the key") and the guide's key bullet must describe a sequence that does not trip the loop (GUIDE_RECHECK G-14). |
| FINDING-023: free-threaded CPython (and `PYTHON_THREAD_INHERIT_CONTEXT=1`) executor threads keep SYSTEM or another request's session | security; Masen chose to block on it (decision card, 2026-12-08 06:47 UTC) | fix thread requested through the coordinator: one PR off main, regression test first | Cover executor workers and plain threads started inside a request or lifespan task. sessions.md's free-threaded caveat must match the fix. Re-verify on 3.14t prod with `sessions_a2` "FIXED CLAIM FINDING-008". |

The PRs are open, and none is in a published build, so none is verified by this campaign yet.

## Decisions for Masen
Decided 2026-12-08 06:47 UTC on the card "Should anything besides the two HIGH fixes block 0.12.0?": also block on
FINDING-023, nothing else. So FINDING-022 and the a1 small items do not block (items 1 and 4 below).

1. **FINDING-022** (plain-HTTP prod page from a non-loopback host: rxe AG Grid's same-origin GET carries no Origin, gets
   no session, grid empty). Regression vs 0.11.0 + rxe 0.9.15; reflex behaves as sessions.md documents.
   **Recommend:** not blocking reflex 0.12.0. Fix in rxe: have `utils.fetch` send a request that carries `Origin`, or let
   rxe's data route read the plain cookie. Ship that in rxe 0.9.16. The guide already says to serve production over HTTPS.
2. **FINDING-023** (FINDING-008's fail-closed check is bypassed on free-threaded CPython and with
   `PYTHON_THREAD_INHERIT_CONTEXT=1`: executor threads keep SYSTEM or another request's session). Security arm, but not a
   regression: 0.11.0 and a1 ran all such code as SYSTEM on every build.
   - It needs app code that calls `app.modify_state` for a request-chosen token inside an executor, on an experimental
     interpreter.
   - **Recommend:** document it precisely now (sessions.md already has a free-threaded caveat; add that a thread created
     by a lifespan task keeps SYSTEM).
   - Fix in 0.12.1 by not trusting an inherited session context in a thread other than the one it was set in.
   - Make it a blocker only if you want the fail-closed guarantee to hold on 3.14t at launch.
   - **Decided: blocks the final** (moved to the table above).
3. **Guide item G-4**, pending since 2026-12-07: a bare `app.state_manager.modify_state` after an event is read-only
   on the memory and disk managers. **Recommend:** one line in the guide. (G-5, xy 0.0.10, is already in the guide PR as an
   "Upgrading xy" section; FINDING-037 is the same issue from the xy side.)
4. **a1's "trivially small" items that never landed**: FINDING-007 (storage blocked → "Application Error"), 009 (short
   key traceback), 010 (`console.warn`), 011 (`ImmutableStateError` hint), 012 ("0.11.0" in a deprecation).
   - None is a regression. FINDING-007 reproduces on 0.11.0 once its scope widened.
   - **Recommend:** post-release. They are in `OUTSTANDING_ISSUES.md` (#9, #10, #14, #21, #22). Landing them now adds
     re-verification work and fixes nothing a 0.11 user relies on.
5. **a1 decisions still open**:
   - Decision 3, FINDING-005 (two copies of one app on one host). **Recommend** keeping the design; the guide documents it.
   - Decision 5, FINDING-017 (an old `alembic/env.py` is not replaced). **Recommend** leaving it; the guide note shipped.
   - Decision 7 (a file input whose `id` equals its `name` now submits bytes, not `C:\fakepath`). **Recommend** a
     changelog line before the final is materialized.

## Docs and changelog before the final (no code)
- `GUIDE_RECHECK.md` G-1 to G-14: G-1 to G-3 and G-5 to G-12 are on the open guide PR #8125 (7d57457c, 8a5c345f). G-4
  waits on decision 3; G-13 and G-14 follow #8165 and #8166. Outside the guide, `plotly.md:276` repeats G-12's sentence
  and `self-hosting.md` needs G-13 if #8165 does not land.
- G-15 (EmbedPlugin hosts must be listed, not matched by `*`, FINDING-039) and G-16 (upgrade every backend together;
  after a rollback clear the store and have users reload, FINDING-038 and 040) were sent to the guide thread on 2026-12-08.
- FINDING-036 (`self-hosting.md`): a hand-written proxy must echo `Sec-WebSocket-Protocol`, and "drops the port" really
  means it connects to 443.
- FINDING-035: the #8115 wording on handlers attached in `rxconfig.py`. a1 FINDING-006: #7870 is only under Performance in
  reflex-base and missing from the root changelog. Both are fixed by editing news fragments before materializing.

## File as issues after the release
`OUTSTANDING_ISSUES.md` holds the drafts: 31 for reflex, 3 for reflex-enterprise, 1 for xy. Two of them are comments on
open issues (#6345, #7263), not new issues. Nothing is filed yet; filing waits for your go.

## Sequencing
1. Merge #8165 and #8166 to main. Update the guide PR with the G items.
2. Merge main into the train branch and publish the next pre-release (a3 or rc1).
3. Run the gate in `GAP_ANALYSIS.md` on that build, with Safari and Firefox on the Mac.
4. If the gate is clean, materialize the final. Then run the stock-install smoke on the published final.
