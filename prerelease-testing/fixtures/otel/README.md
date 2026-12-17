# otel: reflex-otel export end to end, the older-SDK upgrade path, and the instrumentation floors

Added for the 0.12.1 train (1210/F-005, 1210/F-011, both fixed by #8330 in reflex-otel 0.2.2). An app that uses
reflex-otel's `OtelPlugin` (browser spans) and the reflex-otel README's `OTEL_*` env-var setup (backend traces, metrics
and logs over OTLP/HTTP), plus reflex-workflow jobs (which need Postgres). A small stdlib OTLP/HTTP receiver records
what arrives, and `tools/summarize.py` turns it into a per-run summary.

Ports: dev **3840/8840**, prod single port **3841** (`QA_PROD=1`), Postgres **8847** (`QA_PG_PORT`), OTLP receiver
**8848** (`QA_OTLP_PORT`). The range 3840-3849 / 8840-8849 is reserved for this area. Database credentials are dummy
local ones (`qa:qa`, trust auth).

## Files

| file | what |
|---|---|
| `lib.sh` | sourced by every script: `SB` (required), `W` (default `$SB/apps/otel`), venv prefix `P` (default `otel`), the ports above, `DRIVER` (default `driver`) |
| `build_envs.sh` | `$SB/envs/$P-recv` (opentelemetry-proto, for the receiver) and `$SB/envs/$P-new` (`reflex[db]==$NEW_VERSION`, latest reflex-otel, reflex-workflow, opentelemetry-sdk / -exporter-otlp, psycopg), with uv, from `$SB` |
| `pg.sh start\|stop` | Postgres on 127.0.0.1:8847: docker `postgres:17-alpine` when docker runs, otherwise a local `initdb` / `postgres` in `$W/pgdata` (Unix socket off: a scratch path is too long for one) |
| `quickrun.sh <venv> <run> "<steps>" [-- reflex args]` | copies `app/` to `$W/app`, starts the receiver and the app (dev, or prod with `QA_PROD=1`), drives Chromium through `tools/drive.py` (steps: `ping warn boom start_job deliver split doomed small big`), Ctrl-C to the app's process group, writes `$W/runs/<run>/{server.log,drive.out,browser.json,summary.txt}` |
| `sdk136.sh` | **F-005**: stock `python -m venv` + pip. m1 = `reflex[db]==$NEW_VERSION`, `reflex-otel==0.2.1` (`OLD_OTEL`), opentelemetry-sdk and -exporter-otlp-proto-http 1.36.0. m2 = `pip install -U [$PIP_PRE] reflex-otel` (pip raises the API, keeps the SDK). m3 = the warning's advice, `pip install -U opentelemetry-sdk opentelemetry-exporter-otlp`. A quickrun after each step |
| `floors.sh <reflex-otel> <floor> [lower]` | **F-011**: uv, `opentelemetry-api==1.37.0` plus `opentelemetry-instrumentation(-asgi)==<floor>` (must resolve and import), `==<lower>` (must be refused), and `--resolution lowest` of every dependency (must resolve and import). Venvs `$SB/envs/$P-floor-*` |
| `app/` | the `otelwf` app: `OtelPlugin` unless `QA_NO_BROWSER_OTEL=1`, Postgres `db_url`, handlers `ping`, `warn`, `boom` (an intentional backend exception), reflex-workflow jobs (`start_job`, `deliver`, `split`, `doomed`), `small` / `big` browser events (`big` must be refused as too large) |
| `tools/` | `otlp_receiver.py` (needs opentelemetry-proto), `summarize.py` (stdlib), `drive.py` (Playwright, from `$SB/envs/driver`), `otel_env.sh` (the README's `OTEL_*` variables pointed at the receiver) |

## Run

```bash
export SB=<scratch>
NEW_VERSION=0.12.1 bash build_envs.sh            # PRE=--prerelease=allow for an alpha
bash pg.sh start
bash quickrun.sh otel-new full "ping warn boom start_job deliver split doomed small big"
NEW_VERSION=0.12.1 bash sdk136.sh                 # PIP_PRE=--pre for an alpha reflex-otel; ~6 min
bash floors.sh 0.2.2 0.58b0 0.57b0                # PRE=--prerelease=allow for an alpha
bash pg.sh stop
```

`PYDANTIC_PIN='pydantic<2.15'` adds that pin to the app venvs if the current pydantic breaks a dependency. Every
server is started and stopped by process group (`../bin/srv_start.sh`, `../bin/srv_stop.sh`).

## Expected

Recorded on **0.12.1a2 with reflex-otel 0.2.2a2** (opentelemetry-api 1.46.2). reflex-otel 0.2.2 final carries the same
fix, but this area was not re-run on the final.

- `sdk136.sh` m1 (0.2.1): backend traces and metrics export.
- m2: pip reports the api/sdk conflict, and the server prints exactly:
  ```
  Warning: OTEL_TRACES_EXPORTER / OTEL_METRICS_EXPORTER / OTEL_LOGS_EXPORTER are
  set but opentelemetry-sdk 1.36.0 does not load with opentelemetry-api 1.46.2 (No
  module named 'opentelemetry._events'); nothing is exported. Install the
  opentelemetry-sdk release matching the API together with its exporters, e.g. pip
  install -U opentelemetry-sdk opentelemetry-exporter-otlp.
  ```
  There is no logger-provider warning, and nothing backend-side is exported (browser spans only). The one traceback
  in `server.log` is the app's intentional `boom`. Positive control 0.2.2a1: `... are set but opentelemetry-sdk is not
  installed; nothing is exported.`, then a contradictory logger-provider warning, and 0 backend spans, metrics and logs.
- m3 (sdk 1.46.2, `pip check` clean): backend traces (event CONSUMER spans, ASGI SERVER spans, compile stages,
  reflex-workflow `start/deliver qa_job` PRODUCER and `qa_job.*` CONSUMER spans with `doomed` as ERROR), metrics
  (`reflex.*`, `http.server.*`, every `reflex.workflow.*`) and logs (`reflex.*`, `reflex_workflow.attempts`, the
  backend exception). The browser `big` event is refused with the "too large" message.
- `floors.sh 0.2.2a2 0.58b0 0.57b0`: `floor` resolves and prints `import OK`; `below` is `NOT resolvable`; `lowest`
  resolves to api 1.37.0, instrumentation 0.58b0 and imports. Positive control `floors.sh 0.2.2a1 0.49b0`:
  `floor` is not resolvable (semconv 0.49b0 needs api 1.28.0).

Known quirks: the first quickrun on a fresh `$W/app` installs `node_modules` (about a minute). `--resolution
lowest-direct` lowers only reflex-otel itself, so it never tests the floors; use `floors.sh`.
