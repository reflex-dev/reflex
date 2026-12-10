# 0.12.0a5 final verification (follows the a4 re-gate: ../2026-12-08-v0.12.0a4/)

Masen, 2026-12-09 21:53 UTC: "the a5 releases are on pypi now, please do a final verification round".
a5 = reflex + reflex-base 0.12.0a5 from train tip 85dc21857 (materialize 5fd08dffb), on top of
reflex-components-markdown 0.12.0a1 (tag on b8ba5b173). Picks since a4: #8194, #8210, #8197, #8211, #8209, #8213,
#8214, #8212, #8195.

## Call

Ship. a5 is fit to become 0.12.0 final. Every a5 fix does what its changelog entry says on the published wheels,
the a4 regression gate is identical to a4, downstream xy 0.0.10 and reflex-enterprise 0.9.15 pass, and stock pip
installs and upgrades resolve cleanly. One new LOW-MEDIUM side effect of #8214 (below, N1); it doesn't block the release.

## What published (`drivers/run_a5.sh` steps 1-5, out/)

- 21/21 train packages published and installable at v0.12.0a5 (`out/versions.txt`).
- Sources match the tags: v0.12.0a4..v0.12.0a5 15 changed files identical; markdown 0.10.1a2..0.12.0a1 has no source
  change (version only); state.js identical to the tag. (The third pair, core a1..a2, reports reflex/reflex.py and
  session_middleware.py as different: a harness artifact, since reflex is installed at a5, not at core a2's commit.
  Every core file matches.)
- .pyi audit: PASS, 122 stubs in wheel and sdist.
- Blank app (`reflex init --template blank`): dev and prod clean, 0 error lines.
- a5 Requires-Dist: reflex-base==0.12.0a5, reflex-components-core>=0.12.0a1, markdown>=0.12.0a1, other leaves at
  their a1 floors.

## Each a5 fix on the published wheels (targeted/)

| PR | Check | a4 | a5 |
|---|---|---|---|
| #8209 | state write from `rx.run_in_thread`, `asyncio.to_thread`, raw executor, `threading.Thread` (t15b.py, memory + redis) | run_in_thread raises ImmutableStateError, write lost | run_in_thread and to_thread write (n=1,2,3); raw executor/Thread still refused, message names run_in_thread/to_thread (as the fragment says) |
| #8213 | bg task `get_state(linked SharedState)` outside the lock (t11, memory/disk/redis) | memory/disk clobber the private copy (99), private writes raise after unlink; redis ReflexRuntimeError | ImmutableStateError "...can only get inside `async with self`" on all three; private copy intact (5), private inc after unlink works (6) |
| #8212 | 400 and 1000 concurrent events, default pool (t14, StateManager.create()) | ConnectionPool 100: 100 ok, 300/900 MaxConnectionsError | BlockingConnectionPool 50: 400/400 and 1000/1000 ok; `REFLEX_REDIS_MAX_CONNECTIONS=10` also 400/400 |
| #8212 | one message to a 240-member SharedState room (t13b) | MaxConnectionsError on fan-out, run crashes | 240 updated, 0 errors |
| #8210 | codec: credential issued N s ahead of the verifier (skew_codec.py) | rejected at 1 s | accepted up to 59 s, rejected at 61 s, logged once |
| #8210 | two replicas, same key, shared Redis, strict round robin, replica 2 clock behind (g_skew.sh) | -5 s: reload 5 -> 0, session 401 | -5 s and -30 s: reload keeps 6, token same; -90 s: reload loses state, one warning "issued 90 seconds ahead" |
| #8197 | http Origin on a request that arrived over https (trusted XFP, hops 1) (p8197*.sh) | gets and reads the plain cookie; forged request uses up the plain-HTTP warning | only the `__Host-` cookie; plain cookie ignored (new sid); warning still fires for the real plain-HTTP page |
| #8214 | `reflex run` with CODESPACES=true (emulated forwarder, nginx TLS vhost qa-3970.app.github.dev) | (FINDING-042: every forwarder shape lost state) | logs "Running in preview mode on one port", one listener; cs_https, cs_http, hostkept keep state across reload/nav/tab2/ctx2, uploads 200; xfh shape (Host rewritten, Origin kept) 403 with an accurate hint |
| #8195 | app in a cross-site iframe, Chromium with third-party cookies blocked (real setting, no shims) | "Application Error" | renders, connects, counts 3; parent reload starts a new session (as documented). Without blocking: partitioned cookie keeps 3 across parent reload |
| #8194/#8211 | changelog entries present and accurate | | yes |

Not emulated: the real Codespaces tunnel (GitHub sign-in, its header rewriting). PR #8214's own checkbox for a real
Codespace check is still unticked; worth 5 minutes before the announcement.

## a4 regression gate on a5 (`drivers/run_a5_gate.sh`, out/gate/)

Identical to a4 on every line:
- Header probes (n_pass/n_xfh/n_min, hops 0/1): same statuses as a4.
- FINDING-041 browser G1a-d: nginx/Caddy hops 1 keep state 3/3/3, restart same token -> 4; hops 0 websocket refused
  (documented); deploy_url works.
- Fixation G2: refused (403 with cors *, preflight 405 by default), no victim cookie.
- FINDING-021 shapes G4a-e: all pass.
- FINDING-020: 2 POSTs, 0 sockets in the first 8 s, 1 token, 0/5 clicks lost (different keys, so reload resets).
- Cookie matrix: identical Set-Cookie strings.
- #8180-#8185 checks (G7/G8): identical to a4 (only a download blob UUID differs).
- Downstream: xy 0.0.10 prod 8/8 PASS; reflex-enterprise 0.9.15 AG Grid dev 7/7 PASS; 0 server errors.

## Installs and upgrades (stock pip, default only-if-needed; out/pip.txt, out/upgrade_paths.txt)

- Fresh `pip install reflex==0.12.0a5`: reflex/base a5, core a2, markdown 0.12.0a1; pip check clean.
- From a real a4 env (core a2, markdown 0.10.1a2): `pip install -U reflex==0.12.0a5` lifts every package (markdown ->
  0.12.0a1 through the new floor).
- From a real a3 env (core a1, markdown 0.10.1a1): markdown lifts, core stays a1 (floor a1) unless
  `--upgrade-strategy eager`. Alpha-only: the final's wave 3 raises reflex's floors to the finals.
- From 0.11.0: `pip install -U --pre reflex` -> full a5 graph; plain `-U reflex` stays on 0.11.0 (expected before final).

## New findings

- N1 (LOW-MEDIUM, regression from #8214): `reflex run --env dev` in a Codespace never connects. #8214 removed the
  Codespaces api_url rewrite, so env.json keeps `ws://localhost:<backend>`, the frontend swaps in the page host with no
  port, and the websocket goes to the Vite port (`wss://qa-3972.app.github.dev/_event/`): count stays 0. a4 connected
  (and lost state on reload, FINDING-042); 0.11 worked. The default (no --env) path is fine. Setting
  `REFLEX_API_URL=https://$CODESPACE_NAME-<backend port>.$GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN` restores the a4
  behavior (verified in the emulation). The reflex-base breaking note says api_url is no longer rewritten but not
  what that does to `--env dev`. DEBUGGING.md's VS Code config runs `run --env dev`.
- N2 (observation, not a regression): a SharedState room on Redis with 240 members where 60+ members send at the same
  instant loses messages: default pool 57/61 stored ("No connection available" after the 2 s pool timeout); an
  uncapped pool is worse (36/61, LockExpiredError); 200 connections 44/61; a burst of 20 is clean (21/21). The disk
  manager stores 241/241. a4 failed even a single message to that room. Candidate for a post-final issue on lock
  contention in shared-state fan-out.
- Harmless noise: with storage denied, React Router's inline scroll-restoration script logs a SecurityError (it
  catches it; upstream).

## Before the final (carried over, unchanged)

- Upgrade guide #8125 still open (head 72a27c6a1). It covers a4's breakers; a5 adds the #8214 breaking note
  (Codespaces api_url, and N1 if it stays) and worker-thread writes (#8209: raw executors and `threading.Thread`
  cannot write state; `rx.run_in_thread`/`asyncio.to_thread` can), which the "State locks" section doesn't mention.
  Its quoted bg-task error message is still exact on a5.
- U-1 (leaf floors vs pinned 0.11 apps) decision before wave 1.
- Safari/Firefox pass on a4/a5 (Mac thread).
- After wave 3: `pip install reflex==0.12.0` stock smoke, all-final graph, rxe/xy on the final, `-U` from a4 env.

## Harness

Same as a4 (`../2026-12-08-v0.12.0a4/`), with `a5` added to `drivers/a4lib.sh` (venv envs/a5, Redis DB 5, Caddyfile
ref v0.12.0a5). The a5 venv pins redis 8.2.0 (blanket `--prerelease=allow` pulled 8.2.1b2) and `httpx<1`.
Targeted scripts in `targeted/scripts/`; the in-process state scripts import `h.py` from
`qa-0.12.0-adversarial/uploads-state-events/statemgr/` (project files) and use Redis on 8911.
