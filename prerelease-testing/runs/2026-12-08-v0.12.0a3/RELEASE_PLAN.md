# Release plan and call: reflex 0.12.0 after 0.12.0a3 (2026-12-08)

Based on `FINDINGS.md` (this directory) and the gate in `../2026-12-08-v0.12.0a2/GAP_ANALYSIS.md`. Rubric as before: fix before
release when a finding is a confirmed regression against 0.11.0 with real impact, security-relevant, or trivially small.

## Gate status
| gate step | result |
|---|---|
| 1. Original repros with the a2 control: FINDING-020, 021 (hand proxy, real Caddy, real nginx), 023 (3.14t, 3.14 + env) | **all fixed**, each confirmed by an independent verifier; every control still failed |
| 2. Session regression sweep (cookie matrix, replica and rotation drivers incl. the 3-step rotation, 022/026/027/028) | **no regression**; 022/026/027/028 unchanged; the 3-step rotation loses no click (occasional single-tab resets come from pre-existing FINDING-024) |
| 3. Second deployment-shape sweep with real nginx and Caddy, vs 0.11.0 | all shapes pass except **FINDING-041 (HIGH)** |
| 4. Safari and Firefox on the Mac | separate thread |
| 5. Final stock-install smoke | after the final is published |
| 6. CI on the release code | a3 code green at main `e765af91a`; at `c9d55370b` unit tests green on re-run, integration green except the known `reflex-docs-macos (3.11)` prerender flake |

The a2 gap analysis said: if step 1, 2 or 3 turns up another HIGH, the call is no release. Step 3 did.

## The call
- **0.12.0a3 as published: no release**, because of FINDING-041, unless Masen decides it does not block (decision card,
  2026-12-08). It is the FINDING-021 failure for the other documented proxy shape: a regression vs 0.11.0 that loses every
  session and upload. It is narrower than 021 (only proxies that rewrite `Host`), not a security issue, has a one-setting
  workaround, and a3's backend log names that setting.
- **If it blocks:** merge PR #8186, cherry-pick it onto the train, publish 0.12.0a4 (reflex only; the fix is in `reflex/`).
  The a4 gate is narrow: FINDING-041's repro with real nginx and Caddy (a3 as the control), the websocket origin check in the same
  shapes (#8186 moves it into `session_middleware.py`), the FINDING-021 shapes, the cookie matrix, and the FINDING-020 loop count.
  #8186 (head 92ec76e) counts `X-Forwarded-Host` only on a request with `Sec-Fetch-Site: same-origin`, after its review found a
  fixation path through a pass-through proxy under wildcard CORS. So also check: a cross-site page that fetches
  `/_reflex/session` with its own `X-Forwarded-Host` under `cors_allowed_origins=["*"]` gets 403; and a browser without Fetch
  Metadata behind a Host-rewriting proxy needs `deploy_url` (documented). The drivers are scripted; about an hour. If that
  passes, release.
- **If it does not block:** release from a3's code. Before announcing, say in self-hosting.md, configuration.md and the upgrade
  guide that a proxy which rewrites `Host` needs `REFLEX_DEPLOY_URL` on the backend, and ship #8186 in 0.12.1.
- Everything else found here is LOW and goes to the post-release list.

## Before the final (no code)
- Merge the upgrade guide PR #8125 (open, review-blocked). It says nothing about Host-rewriting proxies; add the FINDING-041 note
  if 0.12.0 ships without #8186.
- a2 docs items still open: FINDING-036 (self-hosting.md "drops the port and connects to its own origin" means port 443),
  FINDING-035 (#8115 wording), a1 FINDING-006 (#7870 missing from the root changelog), decision 7 (file input `id` = `name`).
- Release mechanics (simulated, `orchestrator/NOTES.md`): `release-from-prerelease` ships the train in three waves, each a PR
  merge, a pypi approval and tags before the next dispatch: (1) reflex-base and the 12 leaf components plus reflex-docgen and
  reflex-release, (2) reflex-components-core (its `reflex-base >= 0.12.0a1` needs base final), (3) reflex. Leave reflex-otel
  unselected (its changelog is not alpha-topped).
- After wave 3: `pip install reflex==0.12.0` with no prerelease flag, `init`, `run` dev and prod in Chromium, an all-final graph,
  rxe 0.9.15 and xy 0.0.10 on the final.

## File after the release (add to `../2026-12-08-v0.12.0a2/OUTSTANDING_ISSUES.md`)
- FINDING-042 replicas with mismatched keys: upload 403 after reload; the page says "Your session has expired. Reload" and the
  troubleshooting entry says reload. Add "and uploads return 403" to the `Unrecognized session signing key` entry.
- FINDING-024 (existing draft in OUTSTANDING_ISSUES, #6345): widen it. A clean graceful SIGTERM also leaves a socket record in
  Redis (`on_disconnect` does not await the DEL), so a rolling restart resets an open tab now and then (4 of 50 restarts).
- FINDING-043 `Origin: null` warning advice; FINDING-044 forged request uses up the warning.
- FINDING-045 free-threaded + Redis + granian thread workers share one Redis client across loops (pre-existing).
- FINDING-046 nginx `max_fails` with websocket upstreams (docs example).
- FINDING-047 docker-example Caddyfiles soft 404 (recipe).
