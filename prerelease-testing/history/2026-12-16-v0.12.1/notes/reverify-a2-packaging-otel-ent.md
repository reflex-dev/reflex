# Re-verify on 0.12.1a2: packaging / otel / enterprise (2026-12-17, macOS)

Scope: FINDING-001, -002, -005/-011, -008, -010, plus the `.pyi` audit on the a2 artifacts. Testing only: no framework
code was changed, nothing was uploaded and nobody logged in.

```
SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa
RUN=$SB/../tp/prerelease-testing/runs/2026-12-16-v0.12.1a1
G=$SB/rv/pkgotelent          # work dir (scripts here are copied to ./scripts)
C=/Users/masenf/.t3/worktrees/reflex/t3-3447aeb4-ce92a5063179c17e   # read-only checkout (tags v0.12.1a2 etc. present)
export PATH=$HOME/.reflex/.nvm/versions/node/v22.22.3/bin:$PATH; REFLEX_TELEMETRY_ENABLED=false; CI=true for rxe apps
```
Ports: dynroute 4180/9180, rxe demos 4181/9181, otel app 4182/9182 with OTLP receiver 9198 and Postgres 9197, fresh apps 4184/9184.

## Environments
- Shared, read-only: `a2` (reflex[db] 0.12.1a2: base 0.12.1a2, core 0.12.1a1, radix 0.12.1a2, sonner 0.10.2a1,
  hosting-cli 0.2.10), `a2-ent` (+ reflex-enterprise 0.10.0), `new` / `new-ent` (0.12.1a1, the control), `prev-ent`
  (0.12.0 baseline), `driver` (Playwright), `otel-new` (runs only the OTLP receiver and `summarize.py`, which need
  opentelemetry-proto).
- My own venvs (`$SB/envs/rv-*`, PyPI only):
  - `rv-pkg-pipupg`, `rv-pkg-pippin`, `rv-pkg-ctrl-a1`, `rv-pkg-pipa1`, `rv-pkg-radixa1`: stdlib `venv` + pip, Python 3.12.
  - `rv-pkg-radixa1-uv`: the uv version of `rv-pkg-radixa1`.
  - `rv-pkg-hcli-0.2.9` / `-0.2.10`: reflex-hosting-cli only.
  - `rv-otel-sdk136-a1` / `-a2`: stock pip. Install: `reflex[db]==0.12.1a2 reflex-otel==0.2.1 reflex-workflow
    opentelemetry-sdk==1.36.0 opentelemetry-exporter-otlp-proto-http==1.36.0 psycopg[binary] pydantic<2.15`. reflex-workflow
    resolves to 0.2.1, the latest on PyPI (`pip index versions`). Both start on reflex a2, so the only variable is reflex-otel.
  - `rv-otel-lowest-*`, `rv-otel-floor-*`, `rv-otel-lowestall-0.2.2a2`: uv resolution checks.

## 1. FINDING-001: rxe AuthPlugin with a dynamic route (#8336)
```
cp -R $RUN/enterprise/src/dynroute $G/ent/dynroute_<venv>; cp -R $SB/../tp/prerelease-testing/fixtures/enterprise/auth/src/vauthd $G/ent/vauthd_<venv>
cd <copy> && CI=true $SB/envs/<venv>/bin/reflex compile --dry          # venv = new-ent (control), a2-ent
cd $G/ent && CI=true $SB/envs/<venv>/bin/python -I addvar_probe.py <venv>   # venv = new-ent, a2-ent, prev-ent
```
| check | new-ent (a1) | a2-ent | prev-ent |
|---|---|---|---|
| dynroute `compile --dry` | rc=1 `TypeError: _init_cookie_dependencies() takes 1 positional argument but 2 ...` | rc=0 Success (27/27) | (Success in original run) |
| vauthd `compile --dry` | rc=1, same TypeError | rc=0 Success (31/31) | (Success in original run) |
| addvar probe | add_var FAIL, setup_dynamic_args FAIL (TypeError) | add_var OK, setup_dynamic_args OK | both OK |

Runtime, dev mode (`$SB/bin/srv_start.sh <venv> <copy> <log> http://localhost:4180/ 400 -- run --frontend-port 4180 --backend-port 9180`,
then `scripts/drive_dynroute.py http://localhost:4180 <label> 123 <shots>`, which loads `/post/123` directly and then
clicks the `/post/7` link from `/`):
- a2-ent with AuthPlugin: the server starts, has 0 tracebacks, and serves `/post/123`. The page has 0 page errors and
  0 HTTP >= 400; the console holds only benign noise. `#title` renders `"post"` both directly and after client-side navigation.
- a2-ent with `DYN_AUTH=0` (no AuthPlugin): `"post 123"` directly, `"post 7"` after navigation.
- prev-ent (0.12.0) with AuthPlugin: `"post"` / `"post"`, the same as a2.
- The missing route arg under AuthPlugin is FINDING-021 (pre-existing, downstream). It is unchanged, not a regression of a2.

Other rxe 0.10.0 demos on a2-ent in dev (`scripts/demo.sh a2-ent <demo> a2`; QA drivers copied from `$SB/apps/enterprise/fx/grid/scripts`):
dnd 27/27, mantine 23/23, map 4/4, highcharts 13/13, each with 0 server tracebacks. These are the same counts as a1 dev
in `enterprise/NOTES.md` §4. Output: `demo-out/`.

## 2. FINDING-002: leaf floors (#8329), plus the `.pyi` audit
`scripts/pip_upgrades.sh` and `scripts/pip_upgrades2.sh` (`python3.12 -m venv`, `pip install -U pip`, then
`pip install reflex==0.12.0`, which also brings that era's leaves radix 0.12.0, sonner 0.10.1, dataeditor 0.10.2 and
plotly 0.11.0). Log: `logs/pip_upgrades*.txt`.
- **a1 control:** `pip install --pre reflex==0.12.1a1` installs reflex/base/core 0.12.1a1 but leaves radix 0.12.0,
  sonner 0.10.1, dataeditor 0.10.2 and plotly 0.11.0. Reproduces.
- **a2:** `pip install -U --pre reflex` gives reflex 0.12.1a2, base 0.12.1a2, core 0.12.1a1, **radix 0.12.1a2, sonner 0.10.2a1,
  dataeditor 0.10.3a1, plotly 0.11.1a1**. `pip check` is clean.
- **a2, pinned:** `pip install --pre reflex==0.12.1a2` gives the same graph. `pip check` is clean.
- Requires-Dist of the reflex 0.12.1a2 wheel (`logs/requires_dist_a2.txt`): `reflex-base==0.12.1a2`,
  `reflex-components-core>=0.12.1a1`, `radix>=0.12.1a1`, `sonner>=0.10.2a1`, `dataeditor>=0.10.3a1`, `plotly>=0.11.1a1`,
  `reflex-hosting-cli>=0.2.3`. Other leaves are unchanged (code>=0.11.1, gridjs>=0.10.1, lucide>=1.1.3, markdown>=0.12.0,
  moment>=0.10.2, react-player>=0.10.1, recharts>=0.10.1).
- **Informational, a venv already holding radix 0.12.1a1** (`rv-pkg-radixa1`: reflex/base/radix pinned to a1):
  - pip: `pip install -U --pre reflex` gives reflex 0.12.1a2 and **keeps radix 0.12.1a1**. pip's default
    `only-if-needed` strategy is satisfied by `>=0.12.1a1`. Radix a1→a2 carries #8328 (dialog-close submit
    compatibility, FINDING-004), so such a user keeps the a1 dialog behaviour until they upgrade radix explicitly.
  - uv: `uv pip install -U --prerelease=allow reflex` upgrades radix to 0.12.1a2, because `-U` means upgrade-all in uv.
  - Only alpha testers are affected, and materialization at the final lifts the floor.
- Likewise, `reflex-hosting-cli>=0.2.3` does not pull the 0.2.10 FINDING-010 fix into an existing venv. Every fresh
  install here got 0.2.10 because it is the newest release.

`.pyi` audit: `cd $SB && uv run --no-config --script $C/.claude/skills/prerelease-test/scripts/audit_pyi.py --repo $C
--manifest-ref v0.12.1a2 --keep $G/pkg/dl reflex==0.12.1a2 reflex-base==0.12.1a2 reflex-components-radix==0.12.1a2
reflex-otel==0.2.2a2 reflex-components-core==0.12.1a1`, rc=0. Result: reflex 3/3, base 0/0, radix 65/65, otel 0/0,
core 36/36. "PASS: 104 stubs ship correctly in both wheel and sdist; no foreign stubs." (`logs/audit_pyi_a2.log`).
PKG-16 (core sdist rebuild) was not re-checked: core was not re-released.

## 3. FINDING-005 / FINDING-011: reflex-otel (#8330)
App and tools: `$RUN/otel-workflow/{app,tools}` copied to `$G/otel`, with ports remapped by sed
(8558→9198, 8557→9197, 3540→4182, 8540→9182). reflex-workflow needs Postgres. Docker was not running, so I used a
local Postgres 17: `initdb -U qa --auth=trust`, then `postgres -p 9197 -k '' -h 127.0.0.1` (the Unix socket path was
too long), then `createdb qa`. Run: `EXPECT_VENV=<venv> tools/quickrun.sh <venv> <run> "<steps>" --` (copied as
`scripts/otel_quickrun.sh`).
- **a1 control** (`rv-otel-sdk136-a1`, then `pip install --pre reflex-otel==0.2.2a1`): pip gives api 1.46.2 + sdk 1.36.0
  and prints the conflict. At startup: `OTEL_... are set but opentelemetry-sdk is not installed; nothing is exported.`,
  followed by the contradictory logger-provider warning. Summary: only browser spans, **0 backend spans, 0 metrics,
  0 logs**. Reproduces (`otel-runs/m2-a1-sdk136`).
- **a2** (`rv-otel-sdk136-a2`, then `pip install -U --pre reflex-otel`, which gives 0.2.2a2, api 1.46.2, sdk 1.36.0). Exact terminal output:
  ```
  Warning: OTEL_TRACES_EXPORTER / OTEL_METRICS_EXPORTER / OTEL_LOGS_EXPORTER are
  set but opentelemetry-sdk 1.36.0 does not load with opentelemetry-api 1.46.2 (No
  module named 'opentelemetry._events'); nothing is exported. Install the
  opentelemetry-sdk release matching the API together with its exporters, e.g. pip
  install -U opentelemetry-sdk opentelemetry-exporter-otlp.
  ```
  The warning names both versions and the import error and gives the correct advice. The contradictory logger-provider
  warning is gone. As expected, nothing is exported in this broken environment (`otel-runs/m2-a2-sdk136`). The single
  traceback in the log is the app's intentional `boom` handler, also present in a1.
- **Following the advice** (`pip install -U opentelemetry-sdk opentelemetry-exporter-otlp`, giving sdk 1.46.2 and
  `pip check` clean), with the full drive `ping warn boom start_job deliver split doomed small big`
  (`otel-runs/r-a2-cursdk`), these export:
  - Backend traces: event CONSUMER spans, ASGI SERVER spans and compile stages. reflex-workflow contributes
    `start/deliver qa_job` PRODUCER and `qa_job.*` CONSUMER spans, with `work` attempt 1 and `doomed` as ERROR.
  - Metrics: `reflex.*`, `http.server.*` and all `reflex.workflow.*`.
  - Logs: `reflex.*`, `reflex_workflow.attempts` and the backend exception.
  - The browser big event is refused with the "too large" message.
  - This also covers "reflex-otel with reflex-workflow (latest = 0.2.1) on a2": it works.
- **FINDING-011**:
  - `uv pip install --resolution lowest-direct --pre reflex-otel==<v>`: both 0.2.2a1 and 0.2.2a2 resolve and import.
    lowest-direct lowers only reflex-otel itself, so it never exercises the instrumentation floors (transitives resolve
    to 1.46.2 / 0.67b2).
  - Floor check, pinning each version's declared floors exactly (`opentelemetry-api==1.37.0` plus
    `opentelemetry-instrumentation(-asgi)==<declared floor>`):
    - 0.2.2a1 with 0.49b0: **unsatisfiable**, because semconv 0.49b0 needs api 1.28.0. Control reproduces.
    - 0.2.2a2 with 0.58b0: resolves, `import OK`.
    - 0.2.2a2 with 0.57b0: correctly refused by the new floor.
  - `uv pip install --resolution lowest --prerelease=allow reflex-otel==0.2.2a2` (every dependency lowest) gives api 1.37.0,
    instrumentation 0.58b0 and reflex-base 0.12.0a2, and `import OK`.
  - Logs: `logs/lowest_*.log`, `logs/floor_*.log`, `logs/lowestall_a2.log`.

## 4. FINDING-008: postcss (#8331)
`reflex init --template blank` in an empty dir with `new` and with `a2`. init does not install node_modules, so each
app was then started once in dev (`srv_start.sh ... -- run --frontend-port 4184 --backend-port 9184`, curl 200, stop).
`logs/postcss_check.txt`:
| | a1 | a2 |
|---|---|---|
| `.web/package.json` postcss | 8.5.30 | **8.5.35** |
| top-level `node_modules/postcss` | 8.5.30 | **8.5.35** |
| `node_modules/vite` (requires) | 8.3.8 (`^8.5.32`) | 8.3.8 (`^8.5.32`) |
| `node_modules/vite/node_modules/postcss` | 8.5.35 (nested) | **absent** |
| postcss copies in node_modules | 2 | 1 |
| `bun.lock` `vite/postcss` entry | present | absent (only the unrelated `@tailwindcss/postcss` remains) |

## 5. FINDING-010: `reflex cloud scan` and `*.db` (hosting-cli 0.2.10, #8333)
Offline only, with no login and no network. `scripts/scan_zip_probe.py` (the original repro) calls
`reflex_cli.v2.scan._zip_app_source` on a sample tree and lists the archive. Run:
`cd $G/pkg && $SB/envs/rv-pkg-hcli-<ver>/bin/python -I scan_zip_probe.py $G/pkg/scan_<ver>`.
- 0.2.9 (control): `reflex.db` archived. Reproduces.
- 0.2.10: `reflex.db` **not** archived. Everything else is unchanged: dotfiles, `.web` and `node_modules` stay
  skipped, and `env/`, `*.pem`, `secrets.json` and symlink targets are still archived, which matches `reflex deploy`.
- Source: `reflex_cli/v2/scan.py:84` has `if name.startswith(".") or name.endswith(".db"):`. That is the same rule as
  reflex's `utils/build.py:139` `_zip` (`not subfile_name.endswith(".db")`), so parity with `reflex deploy` holds.
- Edge cases (`scripts/scan_db_edge.py`, `logs/scan_db_edge.txt`):
  - 0.2.10 skips `data/app.db` (nested) as well.
  - 0.2.10 still archives `UPPER.DB`, `reflex.db-wal`, `reflex.db-journal`, `*.sqlite` and `*.sqlite3`. `reflex deploy`'s
    rule is the same suffix match, so this is informational, not a regression.

## Cleanup
- Stopped every server I started by PGID (`srv_stop.sh`), and Postgres by its process group.
- `lsof` on 4180-4199 / 9180-9199 is empty.
- Deleted `.web`, `node_modules`, `.states`, `reflex.lock` and the Postgres data dir under `$G`.
- Venvs `$SB/envs/rv-pkg-*` and `rv-otel-*` are kept for reruns.
