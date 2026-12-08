export const meta = {
  name: 'prerelease-0-12-0a2-coverage-gaps',
  description: 'Exercise 0.12 upgrade-guide claims and never-run changelog bug fixes on 0.12.0a2 in a browser, then adversarially verify',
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
You share a 4-CPU machine with up to three other agents: run at most one app server set at a time (two only when a test needs two apps). A timeout or slow first compile is load, not a finding: retry once before you record anything.
Baselines: the version under test is ${SB2}/envs/new (0.12.0a2). Anything that looks wrong there must also be run on 0.12.0a1 (${SB2}/envs/ctrl-0.12.0a1) and on 0.11.0 (${SB2}/envs/prev), so every issue carries both 'since' (a2 / a1 / pre-existing) and 'regression' (yes = 0.11.0 behaves correctly; new-feature = the feature does not exist in 0.11.0).
Timebox: about 90 minutes of work. If a sub-test resists debugging for ~10 minutes, record it as an anomaly with logs and move on. Write ${RUN}/${key}/NOTES.md incrementally as you go.
When you finish, also write your structured report as markdown to ${RUN}/reports/${key}.md, then return it via the schema. Every ISSUE's repro must be reproducible by a stranger from NOTES.md and your scripts alone (absolute paths, exact commands, app source in the artifact dir). Do not re-report an a1 finding as a new issue: put it in 'reverified' (still-broken / changed) instead, unless its scope or severity changed materially, in which case also explain in the reverified evidence.
Also in scope: anything adjacent you notice (log warnings, console anomalies, network errors, visual glitches). Record benign-but-surprising observations in NOTES.md and as 'anomaly' tests.

`
const CLUSTERS = [
  {
    key: 'guide_claims_a2', fp: '3700-3719', bp: '8700-8719', vfp: '4020-4029', vbp: '9020-9029',
    fixedIds: [],
    brief: `CLUSTER: the 0.12 upgrade guide's behavior claims that the a1 pass reviewed only on paper. The guide as it stands (PR #8125 head 51c853c14) is ${RUN}/triage/upgrading-to-0-12@51c853c14.md. For each claim below, build it into a real app (one or two apps with several pages is fine), run it on 0.12.0a2 (${SB2}/envs/new) AND 0.11.0 (${SB2}/envs/prev), dev and prod, in Chromium, and check that the guide states both the old and the new behavior exactly as a user sees them (rendered text, browser console, server log, error text). A claim the guide gets wrong, or a 0.12 behavior that is not what the guide or changelog promises, is an issue (docs inaccuracy: low; a behavior bug: by impact). Quote the guide line and give the exact correction.
1. "Var operations follow Python": % sign (#7638), list ordering comparisons (#7656), title()/capitalize() (#8041, #8071), string methods on an optional string var holding None (#7902; and the guide's "+ and f-strings still render None as null"), data-*/aria-* attributes with underscores (#8056). For each: the guide's own example plus 3-4 edge values (negative divisor, float operands, nested/mixed-length lists, unicode titlecase such as "ǆemal", apostrophes, empty string), with the operands both literal and held in state and changed by an event. Compare the browser's rendered result with Python's result for the same expression.
2. "Backend vars in the UI" (#7908): every listed use (comparison, truth test in rx.cond, child, typed prop rx.link(href=...), event handler argument, on_load of app.add_page, var read from a mixin) raises BackendVarFormatError at page build with an error that names the var and the fix; record the exact text; check the three suggested fixes work; 0.11.0 behavior as the guide states (always the same rx.cond branch).
3. og:image (#8006): prerendered HTML in prod for a page without image= and one with an absolute image URL; 0.11.0 comparison; constants.DefaultPage.IMAGE / Page404.IMAGE as stated.
4. Plotly.js 4 (#7408, reflex-components-plotly 0.11.0a1): common figures (scatter, bar, heatmap, pie, a 3D surface, a figure from state updated by an event) render in dev and prod; window.Plotly.version or the bundle says 4.3.x; a Mapbox figure (scattermapbox + layout.mapbox) through rx.plotly keeps rendering with a browser warning; rx.plotly.mapbox's deprecation; rx.plotly.map with a scattermap trace (the sandbox may block tiles: say what renders); on_relayout event data keys; the fixed page crash for a None figure with layout/template set; the guide's "Migrating Mapbox figures" advice works as written. Upgrade in place: an app with a plotly chart on 0.11.0 (plotly component 0.10.x) moved to a2 in the same venv and .web.
5. rx.data_table theming (#8098): appearance="dark" turns it dark; style/class_name/height land on the wrapper div; a td.gridjs-td stylesheet rule needs one more class, as the guide says.
6. Event-argument claims: #7961 (lambda *args, lambda key, **kwargs, keyword-only parameter without a default fails at build with an error that says how to fix it), #7890 (set/frozenset/tuple annotations arrive as that type; rx.match set cases by elements), the form claims (#7540: checkbox submits "on" or nothing, TypedDict bool gives a bool, two-thumb slider range[] arrives as a list for dict/unannotated handlers, rx.form.FormData getlist; compile-time warning for an id without name names the control).
7. Background tasks (#7313/#7713): the guide's code sample exactly as written (0.11 silent change, 0.12 ImmutableStateError with the quoted text), StateProxy imports failing, isinstance check, rx.get_state read-only until async with, await super().handler() in a background override.
8. HTTPX2 (#7970): in a stock pip venv (build your own: pip install 'reflex==0.12.0a2'), import httpx / certifi / httpcore fail as the guide says; "import httpx2 as httpx" works for a basic request through this sandbox's proxy (if the proxy blocks it, say so); SSL_CERT_FILE note.
9. @rx.dynamic (#8079) logs its deprecation at the decorated definition.
Do not redo what the a1 pass already exercised end to end (sessions, result streams, call_script, upload plugin, #7144, #7870): ${RUN1}/FINDINGS.md lists it.`,
  },
  {
    key: 'bugfix_sweep_a2', fp: '3720-3739', bp: '8720-8739', vfp: '4030-4039', vbp: '9030-9039',
    fixedIds: [],
    brief: `CLUSTER: changelog entries of the 0.12 train that no campaign test has run. The list is ${RUN}/triage/bugfix_sweep_entries.md (59 entries: bug fixes and performance changes in reflex, reflex-base and the component packages). Each entry promises a behavior. For each one, build the smallest real scenario (group them into two or three probe apps with a page per area, plus CLI runs), run it on 0.12.0a2 and confirm the promised behavior, and confirm nothing next to it broke. Whenever something is wrong, run the same scenario on 0.12.0a1 (${SB2}/envs/ctrl-0.12.0a1) and 0.11.0 (${SB2}/envs/prev). Record one 'tests' row per entry, named with its PR number, with pass/fail/anomaly/skipped and one line of evidence; skipped needs a reason (e.g. Windows-only).
Priority order (stop at the timebox and list what you did not reach in not_covered):
A. Behavior an existing app would notice after upgrading: #7308 (dataclasses.field), #7714 (exception handler annotations), #7829 (compile after an interrupted dev run), #7849 (backend-only start, bundled libraries json), #7233 (deleted assets), #8042 (export --zip-dest-dir inside the app, twice; --exclude-from-backend), #8048 (stylesheets as rx.asset with frontend_path; shared assets with directories), #7880 (client_ip normalization: X-Forwarded-For with port, IPv6 brackets, ::ffff: mapped, garbage; trusted_proxy_hops 0/1/2), #7892 (websocket origin warning text), #7960 (--loglevel info vs rxconfig loglevel), #7969 (reflex rename imports), #7912 (progress bar), sonner #7824 (toast.provider hotkey list; a str), #7920/#7968 (dev blocking monitor messages).
B. Runtime under load or Redis: #7938 (prod + Redis, two backend instances: an update from instance B right after a client first connects to A arrives), #7777 (queue over a thousand events then cancel: client keeps working), #8054 (REFLEX_OPLOCK_ENABLED with Redis: memory does not grow per token after leases end), #7945 (prod workers freeze the heap: granian with several workers and, if installable in your own venv, uvicorn/gunicorn; app works, gc.get_freeze_count() > 0 in a worker if you can observe it), #6162/#7878/#8074/#7060 (state deltas and validation: correctness of updates for list/dict/set/tuple vars and many types; disk state manager idle writes).
C. Components and vars: #7903 (lifecycle/add_hooks under cond/match/foreach in @rx.memo), #7941 (window_event_listener reads current state), #7944, #7957 (foreach with a bound method), #7884 (data_editor Delete with on_delete), #8051 (fetch_priority), #7914 (Var.range reactive step, zero step), #7917 (rx.cond with client_state.set and None), #7904 (set_focus/blur/set_value with Var ids in foreach), #7946 (ClientStateVar global_value/global_set in call_script), #8022/#7783/#7887 (TypedDict generics, unannotated empty dict/tuple vars), #7866 (split by code points with emoji), #7706 (ChildrenTypeError text), #7759 (upload chunk parse error logged), #7987 (.wasm precompressed sidecars in prod), #7699/#7788/#7823 and the rest.
A promised behavior that does not hold on 0.12.0a2 is an issue (regression: yes if 0.11.0 was correct). A fix that holds but breaks a neighboring case is an issue too.`,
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
