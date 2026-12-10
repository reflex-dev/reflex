# The 0.12.0 pre-release cycle (2026-12-04 → 2026-12-10)

reflex 0.12.0 shipped on 2026-12-10 after five alphas and seven QA passes. This page is the cycle's summary; the
passes' own documents are in the sibling `history/2026-12-*` directories, every finding's status is in
`../../REGISTRY.md` section 10, and the release mechanics (waves, dispatch traps) are in `../../RELEASE_RUNBOOK.md`.

## What 0.12 changed

Signed browser sessions (#7364: an HttpOnly session cookie bound to the client token, exchanged at `/_reflex/session`;
`REFLEX_SECRET_KEY`), state locks for background tasks (#7313: `rx.get_state` returns the state, writes outside
`async with self` raise `ImmutableStateError`), name-only form data (#7540), result streams and awaitable
`call_script` (#7761, #7955), Plotly.js 4, and in the later alphas SharedState link hardening (#8180), script-URL
blocking (#8183), state-HTML sanitizing in `rx.html` / `rx.markdown` (#8185) and upload filename rules (#8181).
Most of the cycle's findings are about the sessions: every deployment shape (proxies, replicas, iframes, plain HTTP,
dev forwarders) now has to deliver a cookie and a trusted Origin.

## The passes

| pass | date | method | call |
|---|---|---|---|
| a1 exploration (`2026-12-04-v0.12.0a1`) | 12-04 | 6 clusters × explorer + verifier, guide review | 2 HIGH (plain-HTTP cookie, rxe AG Grid), fix threads started at once |
| a2 re-verification (`2026-12-08-v0.12.0a2`) | 12-08 | 8 clusters × explorer + verifier, Safari/Firefox on a Mac, gap analysis | no release: FINDING-020, 021 HIGH, 023 decided blocking; gate written in GAP_ANALYSIS.md |
| a3 gate (`2026-12-08-v0.12.0a3`) | 12-08 | 3 clusters + verifiers, real nginx and Caddy in parallel | 020/021/023 fixed; FINDING-041 (HIGH) blocked; maintainer chose to fix and cut a4 |
| a4 re-gate (`2026-12-08-v0.12.0a4`) | 12-08/09 | scripted gate against a local build first, then PyPI a4 | a4 fit for final; docs and mechanics left |
| adversarial probes (`2026-12-09-v0.12.0-adversarial`, `2026-12-08-v0.12.0a4/` HTML and upgrade probes) | 12-09 | fan-out probing, investigate only | no security hole; worker-thread writes, Redis pool, linked SharedState and clock skew fixed before the final |
| a5 final verification (`2026-12-09-v0.12.0a5`) | 12-09 | every a5 fix on PyPI wheels + the a4 gate | ship |
| final smoke (`2026-12-10-v0.12.0`) | 12-10 | stock pip, init/dev/prod/export, upgrades from 0.11 and a5, downstream | pass |

## What the QA caught before release

Fixed because a pass found it (PR numbers are reflex unless marked):

- Sessions lost over plain HTTP on a LAN or intranet host (#8132, #8147).
- reflex-enterprise AG Grid empty and its Add dialog storing False (rxe#318), its MCP upload tools read-only (rxe#320).
- Context-less `modify_state` running as SYSTEM (#8141, #8156), and the free-threaded bypass of that fix (#8170).
- Component packages floored at 0.11-era releases, so upgrades missed the toast injection fix (#8130).
- Replicas with different keys looping ~100 requests per second per tab (#8166; rotation docs now three steps).
- TLS-terminating proxy without api_url: no sessions, uploads 403, the repo's own docker recipes included (#8165).
- Proxies that rewrite Host and send X-Forwarded-Host: no sessions (#8186); its review found and closed a fixation path.
- Worker-thread state writes refused (#8209), redis-py 8's 100-connection pool cap (#8212), background reads of a
  linked SharedState clobbering private state (#8213), zero clock-skew leeway between replicas (#8210), a forged http
  Origin on https (#8197), "Application Error" with blocked storage (#8195), GitHub Codespaces sessions (#8214).
- Changelog and docs: the call_script scope change called out as breaking (#8194), session gaps and
  `REFLEX_SECRET_KEY` on the deploy pages (#8211), when to set `sanitize` (#8208), the deprecation version (#8167),
  and the upgrade guide itself (#8125), checked claim by claim against every alpha.

## Left open

See `REGISTRY.md` section 10 for all of them. The ones worth picking up first:

- Filed and open: reflex#6345 (Redis token reassignment after a worker dies; widened by the a3 gate), #8189 (ASGI
  `--workers` each compile), #8191, #8192, #8193, #8196, #8199, #8200, #8203, #8223.
- Not filed yet: issue drafts 15-28 in `../2026-12-08-v0.12.0a2/issue-drafts/QUEUE.md`; the a3 follow-ups
  (SESS-17…19, STATE-42, DOC-18, DOC-19); the probe follow-ups (EVT-21 unknown event name logging Cookie and
  Authorization, STATE-49 Redis TTL per substate, the upload part-count cap in CMP-65, SESS-26…28); STATE-44
  (`state_auto_setters` without a loaded config); STATE-45 (Redis SharedState fan-out under contention).
- Release follow-ups: reflex-otel's minor release; the code fix for `--env dev` in Codespaces (SESS-21) and a check of
  #8214 in a real Codespace (SESS-20); the reflex.dev docs deploy for the upgrade guide link.
- Decisions that were never made: whether to document that bare `state_manager.modify_state` is read-only after an
  event on the memory and disk managers (STATE-41), and whether pinned 0.11 apps should be protected from the 0.12 leaf
  components (PKG-17; it can no longer be done for 0.12's leaves, only next time).

## What to do differently next round

- Commit each run directory to `testing/prerelease` while the pass runs. The a3, a4, a5 and probe runs only reached
  the branch at close-out.
- Number findings from the registry: two passes used FINDING-042…047 for different defects. Continue at FINDING-052.
- Start the deployment-shape sweep (real proxies, replicas, iframes, forwarders, Safari/Firefox) in the a1 pass when
  the release touches sessions, origins or cookies. The HIGH findings of a2 and a3 were present since a1, in shapes a1
  never ran.
- Decide packaging questions that become irreversible at wave 1 (PKG-17) before the final is planned, not during it.
- Run the post-release smoke (`fixtures/release_smoke/`) right after wave 3, and deploy the docs before announcing.
