export const meta = {
  name: 'prerelease-0-12-0a2-reverify',
  description: 'Re-verify every 0.12.0a1 finding on 0.12.0a2, attack the new a2 code, fill a1 coverage gaps, then adversarially verify',
  phases: [{ title: 'Explore' }, { title: 'Verify' }],
}

const SB = '/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa'
const SB2 = SB + '/a2'
const RUN = '/home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a2'
const RUN1 = '/home/user/reflex-testing/prerelease-testing/runs/2026-12-04-v0.12.0a1'

const FINDINGS_SCHEMA = {
  type: 'object',
  required: ['cluster', 'summary', 'tests', 'issues', 'reverified', 'artifacts_dir', 'not_covered'],
  properties: {
    cluster: { type: 'string' },
    summary: { type: 'string' },
    tests: {
      type: 'array',
      items: {
        type: 'object',
        required: ['name', 'status', 'details'],
        properties: {
          name: { type: 'string' },
          status: { type: 'string', enum: ['pass', 'fail', 'anomaly', 'skipped'] },
          details: { type: 'string' },
        },
      },
    },
    reverified: {
      type: 'array',
      items: {
        type: 'object',
        required: ['id', 'result', 'control', 'evidence'],
        properties: {
          id: { type: 'string' },
          result: { type: 'string', enum: ['fixed', 'still-broken', 'changed', 'not-run'] },
          control: { type: 'string', description: 'positive control: which venv, and whether it still reproduced there' },
          evidence: { type: 'string' },
        },
      },
    },
    issues: {
      type: 'array',
      items: {
        type: 'object',
        required: ['title', 'severity', 'repro', 'regression'],
        properties: {
          title: { type: 'string' },
          severity: { type: 'string', enum: ['critical', 'high', 'medium', 'low'] },
          repro: { type: 'string' },
          evidence: { type: 'string' },
          regression: { type: 'string', enum: ['yes', 'no', 'unknown', 'new-feature'] },
          since: { type: 'string', enum: ['a2', 'a1', 'pre-existing', 'unknown'], description: 'a2 = new in 0.12.0a2 (a1 behaves correctly); a1 = present since 0.12.0a1; pre-existing = also on 0.11.0' },
        },
      },
    },
    not_covered: { type: 'string' },
    artifacts_dir: { type: 'string' },
  },
}

const VERDICTS_SCHEMA = {
  type: 'object',
  required: ['verdicts', 'fixed_checks'],
  properties: {
    verdicts: {
      type: 'array',
      items: {
        type: 'object',
        required: ['index', 'title', 'verdict', 'regression', 'severity', 'notes'],
        properties: {
          index: { type: 'integer' },
          title: { type: 'string' },
          verdict: { type: 'string', enum: ['confirmed', 'narrowed', 'reclassified', 'refuted', 'not-reproduced'] },
          regression: { type: 'string', enum: ['yes', 'no', 'unknown', 'new-feature'] },
          severity: { type: 'string', enum: ['critical', 'high', 'medium', 'low', 'none'] },
          notes: { type: 'string' },
          root_cause_guess: { type: 'string' },
        },
      },
    },
    fixed_checks: {
      type: 'array',
      description: 'one entry per FIXED claim you were asked to check',
      items: {
        type: 'object',
        required: ['id', 'verdict', 'notes'],
        properties: {
          id: { type: 'string' },
          verdict: { type: 'string', enum: ['fix-holds', 'fix-incomplete', 'not-checked'] },
          notes: { type: 'string' },
        },
      },
    },
  },
}

const PREAMBLE = (key, fp, bp) => `FIRST read ${RUN}/CAMPAIGN_STATE.md, then ${RUN}/AGENT_BRIEF.md, and follow every rule in it (isolated PyPI-only installs, never install from or run python inside a checkout; end-to-end browser testing in real Chromium; artifact + NOTES.md deliverables; kill every process you start by process group).
This is the 0.12.0a2 RE-VERIFICATION pass. The a1 pass's findings are in ${RUN1}/FINDINGS.md (FINDING-001 ... FINDING-019) and its cluster dirs in ${RUN1}/<cluster>/ hold the original apps, drivers and exact commands. Re-use them: copy, don't rebuild.
Your cluster key: "${key}". Working dir: ${SB2}/apps/${key}/. Artifact destination: ${RUN}/${key}/.
Your RESERVED ports: frontend ${fp}, backend ${bp}. Always pass them explicitly, never bind outside them, never use 3000/8000.
You share a 4-CPU machine with one other agent: run at most one app server set at a time (two only when a test needs two apps).
Baselines: the version under test is ${SB2}/envs/new (0.12.0a2). Anything that looks wrong there must also be run on 0.12.0a1 (${SB2}/envs/ctrl-0.12.0a1) and on 0.11.0 (${SB2}/envs/prev), so every issue carries both 'since' (a2 / a1 / pre-existing) and 'regression' (yes = 0.11.0 behaves correctly; new-feature = the feature does not exist in 0.11.0).
Timebox: about 90 minutes of work. If a sub-test resists debugging for ~10 minutes, record it as an anomaly with logs and move on. Write ${RUN}/${key}/NOTES.md incrementally as you go.
When you finish, also write your structured report as markdown to ${RUN}/reports/${key}.md, then return it via the schema. Every ISSUE's repro must be reproducible by a stranger from NOTES.md and your scripts alone (absolute paths, exact commands, app source in the artifact dir). Do not re-report an a1 finding as a new issue: put it in 'reverified' (still-broken / changed) instead, unless its scope or severity changed materially, in which case also explain in the reverified evidence.
Also in scope: anything adjacent you notice (log warnings, console anomalies, network errors, visual glitches). Record benign-but-surprising observations in NOTES.md and as 'anomaly' tests.

`

const CLUSTERS = [
  {
    key: 'sessions_a2', fp: '3140-3159', bp: '8140-8159', vfp: '3900-3919', vbp: '8900-8919',
    fixedIds: ['FINDING-002', 'FINDING-008'],
    brief: `CLUSTER: browser sessions on 0.12.0a2: re-verify a1 findings 002, 005, 007, 008, 009, then attack the session code that changed in a2.
Changelog lines new in a2 (verbatim):
- reflex #8132: "Browser sessions now work on a page served over plain HTTP, such as a LAN address, or localhost in Safari. The backend also sends such a page a session cookie without Secure (with SameSite=Lax and no __Host- prefix), and reads it only for a page served over plain HTTP whose Secure cookie is missing, so state survives a reload and uploads no longer return 403. Each worker logs a warning the first time a page on a host other than a loopback address uses it. See Origins, cookies, and embedding for the limits."
- reflex #8141: "app.modify_state and event enqueueing in code that the server runs outside any request or event, such as a plain thread, an executor, or a coroutine that one of them schedules onto the event loop, no longer run as SessionToken.SYSTEM. That code has no session, so under enforce it raises SessionAuthorizationError for a client token. Trusted code passes session_token=SessionToken.SYSTEM; lifespan tasks still run as SYSTEM."
- reflex #8156: "app.modify_state in a process that does not run the server, such as a worker script, no longer skips the session check. Under enforce it raises SessionAuthorizationError for a client token unless it is given the session that owns the token, or session_token=SessionToken.SYSTEM for trusted work."
- reflex-base #8141: "The event processor's root context ... has no session instead of SessionToken.SYSTEM ... Only the context that starts the processor, where the server runs its lifespan tasks, runs as SYSTEM. SessionAuthorizationError for a missing session now says how to pass one."
Read: git -C /home/user/reflex show v0.12.0a2:docs/api-routes/sessions.md (sections "Origins, cookies, and embedding" and "Server-side state access") and v0.12.0a2:reflex/session_middleware.py. Try the guide's samples as written.
Re-verify (positive control first, then a2; see CAMPAIGN_STATE.md for controls):
- FINDING-002: ${RUN1}/guide/NOTES.md row "plain-HTTP prod on a non-loopback host" (apps/gapp, drive_http.py) and ${RUN1}/sessions/NOTES.md VERIFICATION S-4 (d11_lan.py, v_lan_upload.py: dev by LAN IP, uploads). Use this container's non-loopback IP from hostname -I.
- FINDING-008: ${RUN1}/sessions/NOTES.md VERIFICATION S-1 (sessapp_verifier.py /api/variants?how= for create_task, to_thread, thread_ctxcopy, executor, thread, call_soon_threadsafe_from_thread, plus webhook). Expected on a2: the context-less variants now raise SessionAuthorizationError (record the exact new message), create_task/to_thread/copy_context still raise, SessionToken.SYSTEM works, lifespan tasks still run as SYSTEM. Also #8156: a separate python process (worker script) that imports the app and calls app.modify_state with Redis: raises without a session, works with SYSTEM.
- FINDING-005 (S-3 two copies, d7_two_apps.py), FINDING-007 (${RUN1}/streams/NOTES.md VERIFICATION ISSUE 1: v_ls_only.py, and the ThemeProvider-patched experiment showing 0.12 never connects), FINDING-009 (short key traceback).
Then attack the new code (adversarial, dev AND prod, memory AND Redis):
1. Plain-HTTP cookie as issued: exact Set-Cookie attributes for plain-HTTP pages vs localhost vs https; state survives reload, new tab and navigation over plain HTTP in prod + Redis with GRANIAN_WORKERS=3; uploads succeed; the warning: exact text, once per worker, not for loopback.
2. Downgrade and fixation: can a cookie planted over plain HTTP be used on an HTTPS request? Build a small TLS-terminating reverse proxy (python ssl + a self-signed cert generated with openssl; Chromium with --ignore-certificate-errors) in front of prod on the same host, configure trusted_proxy_hops as the docs say, and try: (a) attacker obtains their own plain cookie, plants it in the victim's jar over http://<host>, victim then uses https://<host>: which session does the server use? (b) both Secure and plain cookies present; (c) spoofed X-Forwarded-Proto: http and Origin: http://... from a client that is not a trusted proxy; (d) a plain cookie from app A's name presented to app B. Any path where an attacker-chosen plain cookie is read on an HTTPS page, or a victim's session is bound to an attacker's, is a security finding.
3. #8141 realism: a background event handler that does blocking work in loop.run_in_executor and then calls app.modify_state for its own token; an API route that hands off to a thread pool; a webhook signed by a trusted sender. What does a user see, is the error message actionable, and does the documented fix (pass the session / SYSTEM) work? Any first-party path that used to work and now raises (e.g. something reflex itself runs in a thread or executor, rx.App lifespan, on_load, background tasks, upload handlers, call_script awaits) is a regression: hunt for one.
4. Hidden behavior changes: compare the a2 session_middleware against a1 for cookie paths you can exercise (renewal POSTs, cookie Max-Age after renewal, cross-tab).`,
  },
  {
    key: 'downstream_a2', fp: '3600-3639', bp: '8600-8639', vfp: '3980-3999', vbp: '8980-8999',
    fixedIds: ['FINDING-001', 'FINDING-003', 'rxe MCP'],
    brief: `CLUSTER: downstream packages on reflex 0.12.0a2: reflex-enterprise 0.9.15 (${SB2}/envs/new-ent; baseline rxe 0.9.15 on 0.11.0: ${SB2}/envs/prev-ent; controls: rxe 0.9.14 on a1 = ${SB}/envs/new-ent and ${SB}/envs/enterprise-demo-new), xy 0.0.10, reflex-workflow 0.2.0, reflex-otel 0.2.1. rxe source at tags: /home/user/reflex-enterprise (git -C ... show v0.9.15:<path>); xy: /home/user/xy. Enterprise apps from the PyPI wheel need CI=true.
Re-verify (control first):
- FINDING-001 and FINDING-003: ${RUN1}/enterprise/NOTES.md "Repro recipe for E-1 / E-2" and VERIFICATION (entgrid app, drivers drive_entgrid.py and drive_add.py). Build your own demo venv from new-ent plus the demo deps (see recipe). Dev and prod. Also the case the a1 verifier only inferred: an exported frontend served on a different origin from the backend. Also run drivers/drive_edit.py (ModelWrapper inline cell edit through the queueEvents value_setter), which a1 never ran.
- rxe MCP (#320): on a1 rxe main's tests in plugins/mcp_auth/test_oauth_flow.py failed with "State is read-only" (bare state_manager.modify_state in MCP upload tools and the retrieve_state stale-claim preflight). Drive the MCP plugin end to end on a2: anonymous and OAuth (oidc-provider-mock), list tools, call a tool that reads state, one that writes state, and an upload tool; memory, disk and Redis state managers. And the Event Handler API REST path: token grant, events, retrieve_state (and its stale-claim preflight; per #320 it returns 503 when its userinfo preflight raises).
Gaps a1 left open (fill them):
1. Upgrade with live credentials: guide claim "each API token and MCP grant is bound to a signed Reflex session ... tokens and grants issued before the upgrade stop working once. Clients request a new token or re-run the authorization flow." Issue an Event Handler API token (and an MCP grant if you can) on reflex 0.11.0 + rxe 0.9.14 (${SB}/envs/prev-ent) with Redis, then swap the same app dir and Redis to 0.12.0a2 + rxe 0.9.15: exact status/body for the old token, a new token works, and nothing worse (500s, tracebacks, a token that keeps working).
2. Shipped rxe demos at tag v0.9.15 (/home/user/reflex-enterprise/demos: ag_grid, dnd, flow, mantine, map, highcharts, tickets, whatever exists): compile and run each in dev on a2, drive a basic interaction, read console and server log; compare any failure on 0.11.0.
3. OIDC: re-run ${RUN1}/enterprise auth fixture (vauth) login/logout/cookie sync on a2 (rxe #319 changed OIDC token verification). Use the IdP from prev-ent if the new-ent authlib pre-release breaks the mock (a1 note).
4. xy 0.0.10 on reflex 0.12.0a2: an app with @rxy.data / @rxy.figure state charts (follow xy's own docs/tutorials in /home/user/xy) renders and updates on events in dev and prod. Positive control: xy 0.0.8 on a2 failed with "cannot build a valid xyd1 token". Also xy 0.0.10 on 0.11.0 still works.
5. reflex-workflow 0.2.0 and reflex-otel 0.2.1: do they resolve together with reflex 0.12.0a2 (pip and uv)? A minimal workflow and the otel log bridge (console exporter) work? Note any floor that excludes a2 or the coming 0.12.0 final.`,
  },
  {
    key: 'findings_a2', fp: '3220-3239', bp: '8220-8239', vfp: '3960-3979', vbp: '8960-8979',
    fixedIds: ['FINDING-016'],
    brief: `CLUSTER: re-verify the remaining a1 findings on 0.12.0a2 and test a2's compile and logging changes.
Re-verify (original repro on a2; control where one exists; most are expected unchanged, so report the exact output either way):
- FINDING-004 (#7144 load_dotenv): ${RUN1}/guide/NOTES.md row "load_dotenv() in the app module" (apps/denv, drive_denv.py; venvs with python-dotenv: build your own from ${SB2}/envs/new's freeze plus python-dotenv). Note whether a2 added any warning.
- FINDING-006 (#7870 call_script scope): ${RUN1}/streams/NOTES.md VERIFICATION ISSUE 0 (t4_scope.py, v_mini.py, /mini page).
- FINDING-010, FINDING-011: ${RUN1}/bgstate/NOTES.md VERIFICATION (p_mixins2.py; the get_state + Redis hint repro).
- FINDING-012: ${RUN1}/guide/py/probe_static.py (BaseVarShadowsInheritedVarError warning text).
- FINDING-013, 014, 015: ${RUN1}/forms_upload/NOTES.md VERIFICATION (fxnoid / bigfile probes, sec_upload.py empty filename, wrapapp backend-only).
- FINDING-016: ${RUN1}/upgrade/NOTES.md PKG section + VERIFICATION (toastapp + toast_job.sh: rx.toast.dismiss injection; graphapp TypedDict form.field compile), run in a pip -U graph built fresh on a2 (${SB2}/envs/pip-upgrade is the orchestrator's: copy its approach into your own venv), control ${SB}/envs/pip-upgrade (a1 graph, radix 0.11.0, sonner 0.10.0). Also /mnt/project-files/qa-0.12.0a1/form_field_warning/README.md (false "has no name" warning in rx.form.field under radix skew): a2 pip graph must print no warning.
- FINDING-017 (upgrade/q/mig_upgrade.sh prev new), FINDING-018 (upgrade/q/cvapp), FINDING-019 (core sdist rebuild stub count; core was not re-released, so only confirm quickly).
New a2 code:
1. #8030 ("Compiling no longer rescans the growing component trees in automatic full garbage collections, and reflex compile and reflex export no longer spend their exit collecting the compiled app"): generate a large app (150+ pages with state, rx.foreach, rx.cond, @rx.memo, ComponentState, dynamic routes) and compare a2 vs ctrl-0.12.0a1: reflex compile and reflex export succeed, the exported frontend files are identical (diff the trees / zip listing and contents), wall time and peak RSS (/usr/bin/time -v), and a dev hot-reload loop (touch the app 5 times) does not grow memory without bound or fail. Also a compile that raises (a bad component) still reports the error cleanly and exits non-zero.
2. Logging (#8115, #8117, #8160): with reflex run at --loglevel warning, info, debug, and the --json log option (find it in reflex run --help on a2): the terminal must not print records below the CLI level; --json lines: keys for reflex's own loggers vs granian's; a user's own logging handlers on logging.getLogger('myapp') and on the 'reflex' logger behave as on 0.11.0 (no duplicate or missing lines, no level change). Compare a1 and 0.11.0.`,
  },
  {
    key: 'runtime_gaps_a2', fp: '3300-3339', bp: '8300-8339', vfp: '3940-3959', vbp: '8940-8959',
    fixedIds: [],
    brief: `CLUSTER: runtime behaviors the a1 pass left untested (see the "Not covered" lines in ${RUN1}/FINDINGS.md cluster summaries and ${RUN1}/reports/*.md). Copy apps from ${RUN1}/streams, ${RUN1}/bgstate and ${RUN1}/upgrade rather than starting over. Run on a2; compare a1 and 0.11.0 for anything odd.
1. #7776 SharedState linked-lock leak when an event is cancelled while it takes linked locks: find a deterministic trigger in prod + Redis (e.g. a handler on a linked SharedState that a client disconnect, a supersede or a raised exception cancels mid-acquire; many tabs hammering one shared token). Check afterwards that nothing stays locked (later events on every linked token still run; Redis lock keys expire as configured).
2. #7907 supersedes=True: a handler with supersedes=True whose result streams to the frontend: the superseded call's stream settles (no hang), the last one gets its value, no unhandled rejection.
3. Backend killed (SIGKILL) and restarted mid-stream, prod + Redis: an open event result stream, an awaited rx.call_script in a background task, a long yield stream: what does the page show, do streams reject or settle, does the app recover after the restart without a reload loop?
4. Awaitable rx.call_script, result streams and background tasks in prod + Redis with GRANIAN_WORKERS=3 and 5 tabs: every result reaches its own tab, none crosses tabs.
5. Upgrade rollback: a reflex-examples app (from ${RUN1}/upgrade) in prod + Redis on 0.12.0a2 with live state, then the same app dir and Redis rolled back to 0.11.0 (in place, as a user would revert), then forward again: no pickle errors, tracebacks or error loops; what state survives. Also two backends of different versions (0.11.0 and 0.12.0a2) on one Redis behind a round-robin proxy, if time allows: record what happens (likely unsupported; say whether it is safe or corrupts state).
6. Prod runs (a1 covered dev only) of the upgraded reflex-examples apps nba, upload and lorem-stream on a2, and the tp_components app (reflex-global-hotkey, reflex-chat) end to end beyond import.
7. #7583 render-count reduction in a prod build, if you can instrument it (e.g. React Profiler in a production-profiling build, or console counters injected via a component); skip with a reason if not feasible.`,
  },
  {
    key: 'deploy_gaps_a2', fp: '3460-3519', bp: '8460-8519', vfp: '4000-4019', vbp: '9000-9019',
    fixedIds: [],
    brief: `CLUSTER: deployment shapes for browser sessions that the a1 pass left untested, on 0.12.0a2 (compare 0.11.0 where the shape existed). Read git -C /home/user/reflex show v0.12.0a2:docs/api-routes/sessions.md and the self-hosting docs (git -C /home/user/reflex ls-tree -r --name-only v0.12.0a2 docs | grep -i -E "host|deploy|prod") and follow them as a user would.
1. Backend started outside reflex run: granian (and uvicorn if installable in your own venv) with 3 workers, serving the app's ASGI app the way the docs describe, with and without REFLEX_SECRET_KEY. The sessions guide says each worker then generates its own key: what does a user see (state flaps between workers? reload loops? warnings?), and is it documented where a user would look?
2. Multi-replica: two backends (reflex run --env prod --backend-only on two ports, or two granian processes) sharing one Redis and one REFLEX_SECRET_KEY, behind a round-robin reverse proxy you write (aiohttp or starlette; it must proxy websocket upgrades and /_reflex/session and /_upload), with the frontend exported and served statically. State continuity across reloads, session renewal, uploads, and background tasks across replicas. Then give the replicas different keys: what does the user see and what is logged?
3. HTTPS behind a TLS-terminating proxy (self-signed cert via openssl; Chromium with --ignore-certificate-errors) in front of prod: the __Host- Secure cookie is issued, X-Forwarded-Proto honored only through trusted_proxy_hops as documented, uploads and reloads work. A proxy that does not forward /_reflex/session (#8061 behavior) on a2.
4. Embedding: the app inside a cross-site iframe (parent page on http://localhost:<p1>, app on http://127.0.0.1:<p2> or the container's LAN IP), with and without rx's EmbedPlugin if it exists in a2 (check docs): does the session cookie (Partitioned) work in Chromium, does state survive reload inside the iframe? Then with third-party cookies blocked (Chromium flag --test-third-party-cookie-phaseout or a content-settings policy): what happens, and is it reported to the user or developer anywhere?
5. Background and hidden tabs: with a short session_token_ttl / refresh interval, freeze or hide a tab (CDP Page.setWebLifecycleState frozen, or Emulation APIs) past the refresh interval and past the TTL, then resume: does the session renew or reset, and is state kept? Also session_token_max_age rollover (a1 saw renewal POSTs sometimes doubled after rollover: re-check).
6. REFLEX_SECRET_KEY rotation (new,old) with Redis and GRANIAN_WORKERS=3 on a2: quick re-run of the a1 rotation matrix (${RUN1}/sessions/NOTES.md).`,
  },
]

const verifyBrief = (c, res) => {
  const issues = (res.issues || []).map((iss, i) => `--- ISSUE ${i}: ${iss.title}\nseverity claimed: ${iss.severity}; regression claimed: ${iss.regression}; since: ${iss.since || 'unknown'}\nREPRO:\n${iss.repro}\nEVIDENCE:\n${iss.evidence || '(none)'}`).join('\n\n')
  const fixed = (res.reverified || []).filter(r => r.result === 'fixed' && c.fixedIds.some(id => (r.id || '').includes(id)))
  const fixedText = fixed.length ? fixed.map(r => `--- FIXED CLAIM ${r.id}\ncontrol: ${r.control}\nevidence: ${r.evidence}`).join('\n\n') : '(none)'
  return `FIRST read ${RUN}/CAMPAIGN_STATE.md, then ${RUN}/AGENT_BRIEF.md, and follow every rule in it.
You are an independent ADVERSARIAL VERIFIER for the "${c.key}" cluster of the reflex 0.12.0a2 re-verification pass. You have two jobs.
JOB 1, claimed issues (below, if any). For EACH, reproduce it from the written repro and the artifacts in ${RUN}/${c.key}/ (NOTES.md, scripts, app sources) ALONE, in your OWN working dir ${SB2}/apps/verify_${c.key}/ (copy the apps there; never reuse the reporter's processes or .web dirs), and actively try to REFUTE it: environment quirk (proxy, sandbox, ports, localhost vs 127.0.0.1, missing CI=true), API misuse the docs warn against, behavior documented as intended in a 0.12 changelog line or guide, pre-existing on 0.11.0 (${SB2}/envs/prev) or present since a1 (${SB2}/envs/ctrl-0.12.0a1), or a genuine defect? Run the baselines yourself. Narrow the scope when it only happens in some modes, and correct the severity. Verdicts: confirmed, narrowed (say exactly what), reclassified (say what), refuted (say why), not-reproduced (say what you tried). Give root_cause_guess with file:line in the release source (git -C /home/user/reflex show v0.12.0a2:<path>, or installed site-packages).
JOB 2, fixed claims (below, if any). The reporter says these a1 findings are fixed on a2. Try to break each fix: run the positive control yourself and confirm it still fails there, re-run the original repro on a2, then try the obvious bypasses (another mode: dev/prod; another state manager: memory/disk/Redis; another host name; another browser context; a raw client instead of the browser). Verdict per claim: fix-holds, fix-incomplete (say what still fails and how), not-checked (say why).
Your RESERVED ports: frontend ${c.vfp}, backend ${c.vbp} (Redis on the last backend port). Never bind outside them. Kill every process you start by process group. Timebox about 50 minutes in total; spend it on the highest-severity items first.
Append a "## VERIFICATION (independent)" section to ${RUN}/${c.key}/NOTES.md with your verdict per item and the exact commands you ran, and copy any new small evidence (<500 KB) to ${RUN}/${c.key}/verify/. Return verdicts via the schema (verdicts: index = the ISSUE number below; fixed_checks: one per FIXED CLAIM).

CLAIMED ISSUES:
${issues || '(none)'}

FIXED CLAIMS TO BREAK:
${fixedText}`
}

phase('Explore')
const results = await pipeline(
  CLUSTERS,
  (c) => agent(PREAMBLE(c.key, c.fp, c.bp) + c.brief, { label: `explore:${c.key}`, phase: 'Explore', schema: FINDINGS_SCHEMA }),
  async (res, c) => {
    if (!res) return { cluster: c.key, agent_died: true }
    const n = (res.issues || []).length
    const nf = (res.reverified || []).filter(r => r.result === 'fixed' && c.fixedIds.some(id => (r.id || '').includes(id))).length
    if (!n && !nf) { log(`${c.key}: nothing to verify`); return res }
    log(`${c.key}: ${n} issue(s), ${nf} fixed claim(s) to verify`)
    const v = await agent(verifyBrief(c, res), { label: `verify:${c.key}`, phase: 'Verify', schema: VERDICTS_SCHEMA })
    return v ? { ...res, verification: v } : { ...res, verifier_died: true }
  },
)
return results.filter(Boolean)
