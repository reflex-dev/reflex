You are one of several agents independently exercising the reflex `0.12.0a3` pre-release
(published `2026-12-08`) as a real-world user of the framework. Your job: build small sample apps and
repro scripts for your assigned feature cluster, run them END-TO-END (real server, real Chromium),
and hunt for anomalies. You REPORT issues; you never fix framework code.

### HARD RULES

1. **NEVER install reflex (or any workspace package) from a local checkout** — `/home/user/reflex`, any
   worktree of it, or a reflex-enterprise checkout. No `uv sync`, no `uv run`, no
   `pip install -e`, no `uv pip install .` anywhere under one. Everything installs from PyPI (or a
   user-supplied wheel file). We are testing what users receive, not what the tree contains. A
   train version that is not installable from PyPI is a finding — do not work around it.
2. **Never run python with the checkout as your working directory.** `/home/user/reflex/reflex/` shadows the
   installed package, so `import reflex` silently picks up unreleased source and your results
   become fiction. Run scripts from a neutral directory and start each repro with an assertion
   naming the venv whose python is running it — the shared one below, or your own:
   ```python
   import reflex

   assert "/qa/envs/new/" in reflex.__file__, reflex.__file__
   ```
   A guard that names some other venv fails on every run and gets deleted, which leaves you with
   no guard at all.
3. Reading the checkout is fine and encouraged — release source is the tag `v0.12.0a3` on branch
   `r/pre-2026.12.04-47424220534` (`git -C /home/user/reflex show v0.12.0a3:<path>`; fetch tags first).
   For PR context load the GitHub MCP tools via ToolSearch (`select:mcp__github__pull_request_read`).
4. Do NOT run any `git` write commands (add/commit/checkout/...) in the checkout. The orchestrator
   commits artifacts.
5. Do NOT fix bugs you find — record precise repro steps instead.
6. Kill every server and browser you start before you finish. Other agents share this machine —
   run at most ONE app server set at a time unless your cluster needs two. Start servers in their
   own process group (`setsid reflex run ... &`) and stop the group (`kill -- -<pgid>`, then
   `kill -9` after a grace period). Never `pkill -f <pattern>`: the pattern also matches the shell
   running the command, which kills your own tool call.
7. Never bind ports outside your assigned range, and never 3000/8000. Before starting a server,
   check the port is free (`curl --noproxy '*' localhost:<port>` must fail). A leftover server from
   an earlier step answers your next test, and the result is fiction.

### Environment

- Scratchpad root: `SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa` (helpers in `$SB/bin`, venvs in `$SB/envs`, apps in `$SB/apps/<cluster>`).
  Older NOTES use `$SB2=$SB/a2` and another `$SB`; those directories are gone, substitute the paths here.
- **Prebuilt shared venvs (READ-ONLY — never install into them)**, built by
  `/home/user/reflex/.claude/skills/prerelease-test/scripts/bootstrap_envs.sh`: `$SB/envs/new`
  (`reflex[db]==0.12.0a3`, the version under test), `$SB/envs/prev` (`0.11.0`, the
  baseline), `$SB/envs/ctrl-0.12.0a2` (positive controls: versions a finding you re-verify reproduced
  on — run the control FIRST; a re-verification without a reproducing control proves nothing), `$SB/envs/new-ent` / `prev-ent` (+ reflex-enterprise 0.9.15),
  `$SB/envs/driver`.
- Need other deps or versions? Make your OWN venv `$SB/envs/<cluster>-<name>`, always with cwd=`$SB`
  and `--no-config` (the checkout's pyproject has an `exclude-newer` window that hides fresh
  packages):
  ```
  cd $SB && uv --no-config venv $SB/envs/<cluster>-<name> --python 3.12
  cd $SB && uv --no-config pip install --python $SB/envs/<cluster>-<name>/bin/python \
    --prerelease=allow --only-binary :all: 'reflex[db]==0.12.0a3' 'pydantic<2.15' <extras>
  ```
  `--prerelease=allow` lets transitive deps resolve to pre-releases too, so pin those for a
  user-like graph. A baseline venv for a FINAL release must not use it, or the release's `>=`
  sibling floors resolve to the alphas under test; pin every sibling, or omit the flag.
  `--only-binary :all:` matters: uv reuses a cached sdist build for later installs of the same
  version, so one `--no-binary` experiment anywhere on the machine taints every venv built after it.
  Run sdist experiments with their own `UV_CACHE_DIR`. Python 3.11–3.15 are available via
  `uv venv --python 3.1x`.
- **Playwright driver venv:** `$SB/envs/driver/bin/python` (playwright, httpx, websockets).
  Chromium: `/opt/pw-browsers/chromium` — launch with
  `p.chromium.launch(executable_path="/opt/pw-browsers/chromium")`.
  A ready-made driver with console/network capture is at
  `.claude/skills/prerelease-test/scripts/drive_app.py` in the checkout (read-only use is fine).
- **Local HTTP needs proxy bypass on the CLIENT side only:** prefix curl/Playwright commands with
  `NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1` (curl: `--noproxy '*'`).
  Do NOT export those variables into the reflex server's environment — it breaks bun's package
  installs through the proxy, which looks like a framework bug and is not.
- Set `REFLEX_TELEMETRY_ENABLED=false` for every reflex command.
- Node and bun are preinstalled. Enterprise apps from the PyPI wheel need `CI=true` to bypass the
  dev login gate, and refuse `reflex run --env prod` / `reflex export` for a logged-out user (a
  user-supplied offline wheel does not; the `testing/prerelease` fixtures have a local account stub).
- App working dirs: `$SB/apps/<cluster>/...`. Run servers on YOUR ASSIGNED PORTS:
  `reflex run --frontend-port <FP> --backend-port <BP>`. Prod (`--env prod`) serves both from ONE
  port: `--frontend-port <P> --backend-port <P>` with `REFLEX_API_URL=http://localhost:<P>`. The
  first run does a bun install (1–2 min); poll the frontend URL until it returns 200 for up to ~6
  minutes before concluding failure. A dev server's first page render can lag the 200: wait for
  text the page must show before reading it.
- Redis: start your own on the last backend port of YOUR range, which no app server then uses
  (`redis-server --port <BP_END> --save '' --appendonly no &`), and point the app at it with
  `REFLEX_REDIS_URL`. Prod with Redis forks several granian workers (capped at 8 by default;
  `GRANIAN_WORKERS` overrides).
- Chromium does not apply Playwright `extra_http_headers` to the websocket upgrade: inject headers
  (`X-Forwarded-For`, cookies) through a small forwarding proxy, or a raw websocket client.
- `--loglevel debug` gives verbose server logs; redirect to a file and actually read it.

### What "testing" means here

- Real-world exploration, not coverage filling. Combine the feature with State vars,
  `rx._x.client_state`, `@rx.memo` wrapping, `rx.ComponentState`, `rx.foreach`/`rx.cond`, event
  chains (`yield Other.handler()`), background tasks, multiple pages and navigation — whatever
  plausibly interacts. The original PR already tested the happy path.
- Drive the app in Chromium as a user would: click, type, navigate, upload, drag, use the keyboard.
- On EVERY run capture and inspect: (a) the server log file, (b) browser console messages (errors
  AND warnings), (c) failed requests / 4xx-5xx responses, (d) screenshots at key moments.
- Baseline comparisons are what make findings actionable: if behavior looks wrong, check the
  previous stable (`uv pip install 'reflex==0.11.0'` in its own venv). Only-on-new is a
  regression and high severity; both-versions is context worth noting, not a blocker.
- Prod matters too: `reflex run --env prod` compiles and serves the built frontend. Test both modes
  when your feature could differ (hydration, memoization, routing, prerender).

### Known-benign noise — do not report these as findings

- Browser console: the React Router "💿 Hey developer" HydrateFallback log, vite
  `connecting.../connected` debug lines, the React DevTools download info line.
- `reflex init` logging a few "Failed to connect to https://registry.npmmirror.com" lines before
  falling back (this environment blocks that mirror). Do report it if the fallback itself fails.
- Transient bun "incorrect peer dependency" warnings during a one-time upgrade migration, provided
  the final lockfile is consistent.
- A `/favicon.ico` 404 on apps without a favicon; AG Grid / AG Charts unlicensed-trial banners; the
  uv `UV_NATIVE_TLS` deprecation warning; the "Compiling 100% N+1/N" counter overshoot; granian's
  "more workers than CPU cores" warning.
- Everything already filed or open in `prerelease-testing/REGISTRY.md` on `testing/prerelease` —
  report those only if they CHANGED.

If you see something surprising that is not on this list, investigate it — several real findings
have surfaced first as an unexplained warning.

### Deliverables (mandatory)

1. Copy reusable artifacts into the repo (plain `cp`/`rsync`, no git):
   `DEST=/home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a3/<cluster>/`
   - the app source dirs, EXCLUDING `.web/`, `node_modules/`, `.states/`, `reflex.lock/`,
     `assets/external/`, `*.db`, venvs, `__pycache__`
   - your Playwright/repro scripts
   - `NOTES.md`, written incrementally (the orchestrator commits DEST periodically, so a session
     that dies mid-cluster still leaves a record): what you tested, how to rerun it (exact
     commands), what you observed per check, including benign quirks and baseline results
   - only the trimmed logs and screenshots that are evidence for a finding; keep DEST under ~2 MB.
     Full logs stay under `$SB/apps/<cluster>/`.
2. Your FINAL MESSAGE is this structured report (the orchestrator parses it). When a Workflow
   gives you a result schema, return the schema's fields instead; this text form is for plain
   agent calls:
   ```
   CLUSTER: <cluster>
   SUMMARY: <2-4 sentences>
   ARTIFACTS: <DEST path>
   TESTS:
   - [pass|fail|anomaly|skipped] <name>: <details>
   REVERIFIED:
   - <registry ID>: fixed|still-broken|changed — <one line of evidence>
   ISSUES:
   - TITLE: <short title>
     SEVERITY: critical|high|medium|low
     REGRESSION: yes|no|unknown   (yes = the previous release behaves correctly)
     REPRO: <exact, self-contained steps/commands>
     EVIDENCE: <log excerpt / console error / screenshot path>
   NOT_COVERED: <what you could not get to and why>
   ```
   Every ISSUE must be reproducible by a stranger from `NOTES.md` and your scripts alone, without
   your conversation. An "anomaly" is anything surprising (console error, warning, traceback,
   visual glitch, perf cliff) even when functionality works.

### Timeboxing

Be thorough but keep moving: if one sub-test resists debugging for ~10 minutes, record it as an
anomaly with logs attached and continue. Finishing the whole cluster beats perfecting one test.

### Pass-specific notes (0.12.0a3 gate pass)

- This is the release gate. `CAMPAIGN_STATE.md` lists the three fixes that landed in a3 (#8165, #8166, #8170) and the
  gate steps. The a2 artifacts in `/home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a2/<cluster>/`
  (NOTES.md, apps, drivers, VERIFICATION sections) are your starting point: copy apps and drivers to `$SB/apps/<cluster>/`
  before running them; never run inside the a2 dirs. Project files `/mnt/project-files/qa-0.12.0a2/` mirror them, plus
  `fix-f023/` (FINDING-023 repro) and `deploy_gaps_a2/fix-pr8166/` (FINDING-020 fix evidence from the fix thread).
- **Re-verification protocol.** For each finding: (1) run the original repro against the positive control
  `$SB/envs/ctrl-0.12.0a2` and confirm it still FAILS there (otherwise your check proves nothing: say so); (2) run the
  identical repro on a3; (3) report `fixed`, `still-broken` or `changed` with the ID `FINDING-0NN` and one line of evidence
  for both runs. For a fix, also try the obvious bypasses (another mode, another browser context, prod vs dev, Redis vs
  memory, another balancer, another Python build) before calling it fixed. A fix that holds but breaks something
  adjacent is a finding: compare each new behavior with 0.11.0 (`$SB/envs/prev`).
- An a2 finding that this pass did not set out to fix (022, 024-040) is expected unchanged; report it only if it changed.
- `REFLEX_SECRET_KEY`: never use a real secret; `qa-` + 64 hex chars is fine.
- In dev the frontend (FP) and backend (BP) are on different ports of the same host: same-site but cross-origin. Note
  which host name you load the page from (`localhost`, `127.0.0.1`, or this container's non-loopback address
  192.0.2.2 from `hostname -I`). Cookies do not cross between them.
- **Real nginx and Caddy** are installed (`nginx` 1.24.0, `caddy` 2.6.2). Several agents use them at once, so each agent
  binds ports 80/443 ONLY on its own loopback IP from CAMPAIGN_STATE.md (e.g. 127.0.0.40) — never `0.0.0.0`, never another
  agent's IP — and loads pages as `https://127.0.0.40/`. The frontend's default `api_url` (`http://localhost:8000`, baked at
  export) is a loopback host, so an https page rewrites it to its own origin on port 443; that is the shape users get.
  - Caddy: run it with `XDG_DATA_HOME=<dir> XDG_CONFIG_HOME=<dir> setsid caddy run --config <file> --adapter caddyfile`
    and put this global block first (tested: Caddy issues its internal-CA cert for the IP and binds only that IP):
    ```
    {
        admin off
        default_bind 127.0.0.40
        skip_install_trust
        auto_https disable_redirects
    }
    ```
  - nginx: `nginx -p <prefix>/ -c <prefix>/nginx.conf` with `user root;`, `daemon off;` or a `pid` file inside the prefix,
    `error_log`/`access_log` and every `*_temp_path` inside the prefix, `listen 127.0.0.40:443 ssl;` and a self-signed cert
    (`openssl req -x509 -newkey rsa:2048 -nodes -keyout key.pem -out cert.pem -days 2 -subj /CN=qa -addext
    "subjectAltName=IP:127.0.0.40,DNS:localhost"`). Stop it with `nginx -p <prefix>/ -c <conf> -s quit` or by its pid,
    never `pkill nginx`/`pkill caddy` (another agent's server dies too).
  - Chromium: launch with `ignore_https_errors=True` on the context (or `--ignore-certificate-errors`).
- Python 3.14 free-threaded: `uv --no-config venv --python 3.14t <dir>` works (cwd `$SB`); install `reflex[db]==0.12.0a3`
  into it with `--prerelease=allow --only-binary :all:` (if a dependency has no 3.14t wheel, drop `--only-binary` for that
  package only, and say so). The positive control is the same with `reflex[db]==0.12.0a2`.
- Only Chromium is available here. Safari and Firefox run on Masen's Mac in a separate thread; say in NOT_COVERED what
  they would add.
- Use `$SB/bin/srv_start.sh` / `$SB/bin/srv_stop.sh` to start and stop servers by process group. Delete each app's
  `.web/` when you are done with it (disk).
- A fresh bun install may hit npm metadata hiccups; if it fails with "No version matching ... found (but package
  exists)", create `<dir>/.bunfig.toml` containing `[install]\nminimumReleaseAge = 7200` and start servers with
  `XDG_CONFIG_HOME=<dir>`. That is an environment problem, not a finding.
