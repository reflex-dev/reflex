# Fixtures

Reusable inputs for pre-release passes: our own sample apps, Playwright drivers, Python probes, pytest suites and run
scripts, consolidated from eight campaigns (one up-to-date copy of each, superseded copies dropped) and re-validated on
the released **reflex 0.10.0** (+ reflex-enterprise 0.9.7) on 2026-10-09. Each area's README lists every fixture with
the finding IDs it re-verifies (see `../REGISTRY.md`), exact run commands, the expected result on 0.10.0, known-benign
quirks, and which rows were re-run on 0.10.0 versus carried from the a5 records.

Four areas were added after the 0.12.0 cycle and re-run on the released **reflex 0.12.0** on 2026-12-10: `sessions`,
`state_managers` and `release_smoke` (results in their `expected/`), and `webkit`, which needs a Mac and carries its
0.12.0a4 results. Their READMEs follow the same layout.

The 0.12.1 pass (2026-12-16, alphas a1 and a2) added two areas and extended three. Their expected results were
recorded on **0.12.1a2** (the final carries the same fixes; each README says which rows were not re-run on it):
`components/` (dialog untyped submit, toast theme tokens, data grid, color mode: 1210/F-004, F-006, CMP-31, CMP-11);
`otel/` (the older-SDK upgrade path and the instrumentation floors: F-005, F-011); `enterprise/dynroute/`
(AuthPlugin with a dynamic route: F-001, F-021); in `upgrade/`, the prod signal matrix (F-003), the routing /
prerender probe, stock-pip leaf upgrades (F-002), the PostCSS nested-copy check (F-008), the offline `reflex cloud
scan` probe (F-010, never logs in or uploads) and the `path_ops.rm` chmod probe (F-019, open); in `state_managers/`,
Redis auth fail-fast (F-007), a dead or restarted Redis (F-015, F-017, open) and the back-to-back `async with self`
warning with its `sleep(0.01)` workaround (F-013, F-014), in-process and on a prod server. Scripts that start servers
use the shared `bin/srv_start.sh` / `bin/srv_stop.sh` (own process group, works on macOS and Linux).

| area | covers | ports (frontend / backend) | size |
|---|---|---|---|
| [`hydration/`](./hydration/README.md) | browser storage and hydration (F-002, F-003 / cvstore), `sync=True` cross-tab storms and convergence (A3-11, A3-12, A4-03), router data and credential exposure (#7360), auth-package storage checks, reconnect / prenav / Redis-restart probes | 3140-3159 / 8140-8159, 3660-3679 / 8660-8679 | 0.45 MB |
| [`class_state/`](./class_state/README.md) | the state class model: class reads / writes and patching (F-001, F-004, N-005, N-039, A3-01/02/04), `set_default` and copy-at-definition (A5-01…05), add_var / auto-setter collisions (A4-01/02), dev guard (N-008), state-store compatibility (N-004), hot reload, AppHarness, docs samples, downstream greps | 3300-3339 / 8300-8339 | 0.3 MB |
| [`enterprise/`](./enterprise/README.md) | reflex-enterprise: OIDC cross-tab logout (N-032), auth suites, the 36-check auth matrix + MCP, expiry, deep links, protected storage (A3-09, A3-10), cookie sync (N-033), AG Grid (N-025, enterprise#273), demo smoke (dnd, flow, mantine, map, AG Grid), reflex-azure-auth | 3600-3639 / 8600-8639 (Redis 8629, IdP 8638, account stub 8639); `dynroute/` 3610 / 8610 | 0.6 MB |
| [`upgrade/`](./upgrade/README.md) | installs (N-001, F-005, F-006, F-014), in-place upgrades of reflex-examples apps incl. pickled Redis sessions and rollback, `.web/package.json` diffs, third-party sweep and auth-package demos, events suite, `reflex run --json` / signal lifecycle (A3-07, A3-08, F-007), upgrade-guide samples, blank-app smoke; 0.12.1: prod signal matrix, routing / prerender, leaf upgrades, PostCSS, offline cloud scan, `rm` chmod (1210/F-002, F-003, F-008, F-010, F-019) | 3460-3519 / 8460-8519; 0.12.1: 3820-3823 / 8820-8823 | 0.8 MB |
| [`sessions/`](./sessions/README.md) | the 0.12 session / proxy gate: header probes and Chromium through real nginx and Caddy on TLS (Host rewriting + `X-Forwarded-Host`, `trusted_proxy_hops`, the tag's docker-example Caddyfile, split hosts, `backend_path`), the cross-site fixation attempt, replicas with different keys and with skewed clocks behind a round-robin proxy, the plain-HTTP cookie matrix, `fixapp` (#8180-#8183, #8185), `app.modify_state` from threads on 3.14 / 3.14t (SESS-01…22) | 3740-3760 / 8740-8799 (backends 8780 / 8781, replicas 8762 / 8763, Redis 8799); nginx and Caddy on 127.0.0.42 / .43:443 | 0.2 MB |
| [`state_managers/`](./state_managers/README.md) | in-process probes of the memory, disk and Redis managers: writes from threads, the Redis pool default, SharedState linking and background tasks, expiry, pickling (STATE-43…53); 0.12.1: Redis auth / outage / restart probes and the `async with self` hand-off, in-process and on a prod server (1210/F-007, F-013, F-014, F-015, F-017) | Redis 8911-8914; prod 3830 | 0.1 MB |
| [`release_smoke/`](./release_smoke/README.md) | after the final: stock-pip installs and upgrades from PyPI (fresh, `-U` from the previous final and from the last alpha, the previous final today, `reflex[db]`), the smoke app in dev / prod / export, xy and reflex-enterprise on the new reflex (PKG-05, PKG-17, ENT-42, TP-10) | 3700-3711 / 8700-8711 | 0.1 MB |
| [`components/`](./components/README.md) | 0.12.1: `rx.dialog` + `rx.form` untyped submit (58-case matrix against a baseline), sonner toast theme tokens, the plotly / data grid page, color mode (1210/F-004, F-006, CMP-31, CMP-11) | 3800 / 8800, prod 3801 | 0.1 MB |
| [`otel/`](./otel/README.md) | 0.12.1: reflex-otel + reflex-workflow export to a local OTLP receiver, the older-SDK upgrade warning, instrumentation floors (1210/F-005, F-011) | 3840-3849 / 8840-8849 (Postgres 8847, receiver 8848) | 0.03 MB |
| [`webkit/`](./webkit/README.md) | Safari and Firefox on a Mac: the session matrix first party and in same-site / cross-site iframes, plain HTTP and HTTPS behind Caddy, the Host-rewriting proxy, #8183 / #8185 in both browsers, timed renewal / restart / bfcache scenarios (HYD-17, SESS-10, FINDING-027) | on the Mac: 3311-3320 / 8311-8320, Redis 6391, 9399, 9400, 443 / 9443 | 0.2 MB |

The orchestrator's preflight uses 3100-3119 / 8100-8119; independent verifiers take a free range from the area they
verify (e.g. 3320-3339 for class_state, 3660-3679 for hydration).

## Conventions

- **Run from a copy, never from the checkout.** Copy an area to scratch (`cp -r <area> $SB/apps/<area>/src`, or the
  area's own staging script) and run it there; scripts resolve their files from their own location. Python with a reflex
  checkout or worktree as the working directory imports the unreleased source.
- **`SB` is required** (the scratch root holding `envs/`, `apps/`, `downloads/`). Venv names default to what
  `../scripts/bootstrap_envs.sh` builds: `new`, `prev`, `ctrl-<version>`, `new-ent`, `prev-ent`, `driver`; override with
  the area's variables (`NEW`, `PREV`, `CTRL`, `ENT_NEW`, `DRIVER`, …). Areas that need extra test dependencies build
  their own venvs with their `build_*` script (class_state: pytest / pytest-mock; enterprise: a pytest + playwright
  driver venv).
- Every probe and app asserts which venv it runs in (`assert f"/envs/{EXPECT_VENV}/" in reflex.__file__`).
  The 0.12 areas only assert that reflex comes from a venv (`"/envs/" in rx.__file__`), since one app copy runs on
  several labels. `sessions` needs root (nginx and Caddy bind :443 on 127.0.0.42 / .43) and a non-loopback address.
- Client-side commands use `NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1`; the servers never get it.
- Outputs (logs, screenshots, frame dumps, JSON results) go to the area's work dir under `$SB/apps/`, never into the repo.
  The few `expected/` files are small baselines the drivers compare against.

## Inputs that are fetched or supplied at run time (never committed)

- **reflex-examples** at commit `ebe19ff00dfee36f9d67a9a584840c6745950b05`, and the auth demo packages
  (`masenf/reflex-local-auth@a61d50d8`, `masenf/reflex-magic-link-auth@352c675b`, `masenf/reflex-google-auth@753a0298`):
  `upgrade/bin/stage.sh` fetches them with `git archive` and applies our patches from `upgrade/examples/patches/` and
  `upgrade/tp/patches/`.
- **reflex-enterprise**: either a user-supplied offline wheel (`ENT_WHEEL`; it reports enterprise tier and needs no
  account) or the PyPI wheel (`ENT_SPEC`) with `CI=true`. The PyPI wheel refuses `reflex run --env prod` / `reflex export`
  for a logged-out user; `enterprise/account_stub.py` answers the account check on 127.0.0.1 for prod runs (set
  `ENT_ACCOUNT_STUB=0` to skip it with an offline wheel). The enterprise demos and the upstream auth tests come from a
  **reflex-enterprise checkout** at the release tag (`enterprise/grid/bin/fetch_demos.sh`,
  `enterprise/auth/a4auth/fetch_upstream.sh`; default `/home/user/reflex-enterprise`). Never commit the wheel or
  enterprise source.
- The mock OIDC IdP (`oidc-provider-mock`, port 8638) is started by the enterprise scripts; `upgrade/tp/az` reuses it.
- Only dummy credentials appear in the fixtures (`qa-fixture-token`, `qa-dummy-token`, a dummy Google client ID, the mock
  IdP's `az-secret`).

## Known maintenance points

- `class_state/probes/probe_docs.py` embeds 0.10.0 docs text: update its rows when the docs change (`docs_blocks.py`
  diffs every python block of a docs page between versions generically).
- `upgrade/up/scripts/clock_common.py` hardcodes October UTC offsets for the clock app: check after a DST change.
- reflex-examples, the auth demo packages and the enterprise demos are pinned: bump the pins deliberately and re-record
  the expected results when you do.
- `sessions/` checks the docker-example Caddyfile **of the tag under test** (`git show v<version>:docker-example/...`):
  if that file moves, update `drivers/setup_px.sh`. Its driver output names the label (`_new_`): normalize the label
  before diffing against `expected/`.
- `release_smoke/` takes the downstream packages unpinned (xy 0.0.11 and reflex-enterprise 0.9.15 on 2026-12-10) and
  needs the two `--uploaded-prior-to` cutoffs of the cycle under test.
- `webkit/harness/` holds `@S@`, `@LAN@` and `@MACHOST@` placeholders; `localize.sh` fills them in on the Mac.
