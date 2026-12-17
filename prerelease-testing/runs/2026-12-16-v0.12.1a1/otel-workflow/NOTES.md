# otel-workflow — reflex-otel 0.2.2a1 + reflex-workflow 0.2.1 on reflex 0.12.1a1

Cluster key `otel-workflow`, ports 3540-3559 / 8540-8559 (receiver 8558, Postgres 8557, Redis 8549).
Extra venvs: `otel-sdk136` (stock pip, see below), `otel-distro` (+ opentelemetry-distro; `$SB/envs/otel-oi/bin/reflex` is a shim = `tools/otel-instrument-shim.sh`), `otel-mix` (reflex 0.12.0 + reflex-otel 0.2.2a1).

## Environment

- `$SB/envs/otel-new`: `reflex[db]==0.12.1a1 reflex-otel==0.2.2a1 reflex-workflow==0.2.1 opentelemetry-sdk opentelemetry-exporter-otlp 'pydantic<2.15'` + `psycopg[binary]`
  → reflex 0.12.1a1, reflex-base 0.12.1a1, opentelemetry-api/sdk 1.46.1, instrumentation 0.67b1, pydantic 2.14.4.
- `$SB/envs/otel-prev` (baseline): `reflex[db]==0.12.0 reflex-base==0.12.0 reflex-components-core==0.12.0 reflex-components-radix==0.12.0 reflex-otel==0.2.1 reflex-workflow opentelemetry-sdk opentelemetry-exporter-otlp 'pydantic<2.15'` + psycopg.
  **reflex-workflow resolves to 0.2.1 with 0.12.0 too** (it only needs reflex-base); the baseline therefore uses the same workflow version, so differences are reflex/reflex-otel.
- Build: `cd $SB && uv --no-config venv --python 3.12 $SB/envs/otel-new && uv --no-config pip install --python $SB/envs/otel-new/bin/python --prerelease=allow --refresh-package reflex-otel <specs>`.
- Postgres (reflex-workflow requires it): `docker run -d --name qa-otel-pg -e POSTGRES_PASSWORD=qa -e POSTGRES_USER=qa -e POSTGRES_DB=qa -p 127.0.0.1:8557:5432 postgres:17-alpine`.
- OTLP receiver: `tools/otlp_receiver.py` (python, decodes OTLP/HTTP protobuf and JSON, answers CORS) on 8558, writes `traces/metrics/logs.jsonl`. `tools/summarize.py <rundir> [--logs-all] [--spans-detail NAME]` prints counts per (service, scope, name, kind, status), metric names, every log record.
- Env config = README's env-var recipe (`tools/otel_env.sh`): `OTEL_{TRACES,METRICS,LOGS}_EXPORTER=otlp`, `OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf`, endpoint `http://localhost:8558`, short export intervals. Node 22 on PATH.

## App (`app/`)

`otelwf`: `ReflexInstrumentor().instrument()` in the app module (README style), `OtelPlugin(endpoint="http://localhost:8558/v1/traces")` in rxconfig, a reflex-workflow table `qa_job`
(DeclarativeBase, `run_workflows` in a lifespan task, tables created with `create_all`) with steps: `begin → work` (fails once, `retries=2`) `→ wait_for(approve)`, `split → fan_out(2× leaf) → joined`, `doomed` (always raises).
Buttons: `ping` (INFO + DEBUG on `reflex.qa`, WARNING on the app's own `qaapp` logger), `warn` (3× deduped warning + one with `otel.event.name`), `boom` (handler raises), `start_job`, `deliver` (key=`evt-…`), `split`, `doomed`, `small` (1 KB arg), `big` (1.1 MB arg).
Probes: WARNING records in the lifespan startup/teardown, and in two `atexit` hooks registered before and after `instrument()`.
`QA_MODE=providers|providers+logger|global-tracer` switches the provider setup (explicit SDK providers with `service.name=otelwf-explicit`; or only a global tracer provider set by the app).

Note (not a finding of this train): reflex-workflow's README "In a Reflex app" builds `async_sessionmaker(get_async_engine(None))`, which raises `ValueError: No async database url configured` unless `async_db_url` is set in rxconfig too; the README does not mention it.

## Rerun

```
SB=...; W=$SB/apps/otel-workflow   # copy app/ and tools/ from this directory there
tools/quickrun.sh <venv> <run-name> "<drive steps>" -- [reflex run args]   # dev on 3540/8540; QA_PROD=1 → prod on 3541
# examples
OTEL_PYTHON_REFLEX_WORKFLOW_IDENTIFIERS=true tools/quickrun.sh otel-new r2 "ping warn start_job deliver split" -- --loglevel warning
QA_PROD=1 tools/quickrun.sh otel-new r5 "ping warn boom start_job deliver split doomed small big" --
REFLEX_REDIS_URL=redis://localhost:8549 GRANIAN_WORKERS=3 QA_PROD=1 tools/quickrun.sh otel-new r6 "ping ping ping warn start_job split" --
EXPECT_VENV=otel-prev tools/quickrun.sh otel-prev b1 "..." --
```
quickrun starts the receiver, the app (`$SB/bin/srv_start.sh`), drives Chromium (`tools/drive.py`), sends SIGINT to the app's process group (Ctrl-C), stops the receiver and writes `runs/<name>/summary.txt`.

## Results (runs/<name>/summary.txt, server.trimmed.log, browser.json)

| run | setup | result |
|---|---|---|
| r1-new-dev | dev, env config, default loglevel | **pass**. Backend traces (event CONSUMER spans, ASGI, compile + stages, workflow `start/deliver` PRODUCER + `qa_job.<step>` CONSUMER, `qa_job.work` attempt 1 ERROR "retry" with exception event, `doomed` ERROR), browser spans (PRODUCER per event, socket.connect, web vitals), metrics (reflex.*, http.server.*, and all reflex.workflow.* incl. claim.delay/claims/operations/run.count/step.*). Browser PRODUCER span and backend CONSUMER span share the trace id (backend span has a parent). Logs: `reflex.*`, `reflex_workflow.attempts` (event name `reflex.workflow.attempt`, carries trace ids), `reflex_workflow.engine.handles` warning, `[Reflex Backend Exception]`/`[Reflex Frontend Exception]` ERRORs. DEBUG not exported; `qaapp` (app logger) not exported (documented). Deduped warning (logged 3×) exported once and printed once. `otel.event.name` extra → OTLP `eventName` **and** attribute (#8117). |
| r1 big event | 1.1 MB arg, dev | **pass** (#8234): toast "The data is too large to send.", frontend PRODUCER span `…state.big` STATUS_CODE_ERROR with the RangeError message and an `exception` event; no backend span for it; the following `handle_frontend_exception` is traced normally. |
| r1 shutdown | Ctrl-C | **pass**: clean "Reflex app stopped.", no "already shutdown"/export errors. |
| r2-new-dev-warn-ids | `--loglevel warning`, `OTEL_PYTHON_REFLEX_WORKFLOW_IDENTIFIERS=true` | **pass**. Terminal shows no `Info:` lines; INFO records (`ping 1`, job begin, workflow attempts) still exported. Identifiers on every attempt span and attempt log record: `reflex.workflow.run` `[6]`, `event.key` `evt-1-…` on approve, `parent.table/parent.run` on fan-out leaves. Off in r1 (no identifier attrs). Lifespan teardown WARNING and the after-instrument atexit WARNING exported; the before-instrument atexit WARNING prints to the terminal only (bridge detached) and produces no error. |
| r3-new-dev-bridge-debug | `OTEL_PYTHON_REFLEX_LOG_LEVEL=DEBUG`, default loglevel | **pass**: DEBUG records exported (`ping debug 1`, lifespan/compiler/disk-manager debug), terminal still at INFO (no `Debug:` lines). |
| r4-new-dev-cli-debug | `--loglevel debug`, default bridge | **pass**: terminal prints `Debug: ping debug 1` and `Info: qa_job.* attempt …`; export stays INFO+ (0 DEBUG records), no duplicates. |
| r5-new-prod | `--env prod`, one port 3541, identifiers on | **pass**: same traces/metrics/logs as dev; prod error toast text; browser big-event span ERROR; `/assets/` excluded (only `GET /` server span); teardown + `Reflex app stopped.` exported. |
| r6-new-prod-redis3 | prod, Redis, `GRANIAN_WORKERS=3` | **pass**: one startup/teardown record per worker, each ping exported once, workflow attempts exported once each across workers. (`work` needed 3 attempts because the app's fail-once counter is per process — app artifact.) |
| r7-new-dev-providers | explicit tracer+meter providers, `OTEL_LOGS_EXPORTER=otlp` | **pass**: warning printed (text below); no logs exported; **workflow metrics go through the passed meter provider** (#8111). Warning printed twice in dev (compile process + backend worker), like every import-time message in dev. |
| r8-new-dev-providers-logger | + `logger_provider=` | **pass**: no warning; logs exported under the explicit provider's resource. |
| r9-new-dev-global-tracer | app sets only a global SDK tracer provider, `instrument()` with no args | **anomaly (low)**: nothing backend-side exported at all (the SDK-from-env path is skipped because a tracer provider exists — documented), and the logs warning fires with an explanation that does not fit: "instrument() configures the SDK from OTEL_* only when given no provider" — it *was* given no provider. `OTEL_METRICS_EXPORTER` is ignored silently (pre-existing). |
| b1-prev-dev | baseline 0.12.0 + reflex-otel 0.2.1, same drive | traces/metrics in parity with r1 (same span names/kinds/statuses, same metric set incl. workflow metrics via the global provider) → **no regression**. No log records at all (0.2.1 had no bridge). Big event: no browser refusal; the server drops the transport → `socket.disconnect` ERROR + reconnect, the event's PRODUCER span is UNSET (the bug #8234 fixed). `OTEL_PYTHON_REFLEX_WORKFLOW_IDENTIFIERS=true` has no effect on 0.2.1 (expected, new in 0.2.2a1). |
| b2-prev-dev-providers | baseline, explicit providers | workflow metrics **absent** from the passed meter provider (only reflex.* / http.server.*) — confirms #8111 is a behaviour change. No logs warning (0.2.1). |

Warning text (r7, exact, as the terminal wraps it):
```
Warning: OTEL_LOGS_EXPORTER is set but no OpenTelemetry logger provider is; 
Reflex log records are not exported until one is. instrument() configures the 
SDK from OTEL_* only when given no provider: pass logger_provider= as well, or 
set the global logger provider.
```

Adjacent observation (events cluster owns #8234): the too-large message and toast name the event by its internal mangled name
(`reflex___state____state.otelwf___otelwf____state.big`), the same name the otel spans use.

## More runs

| run | setup | result |
|---|---|---|
| r10-new-dev-logs-only | only `OTEL_LOGS_EXPORTER=otlp` (traces/metrics exporters unset) | **pass**: logs exported (incl. workflow attempts), no traces/metrics: `OTEL_LOGS_EXPORTER` on its own configures the SDK. |
| r11-new-dev-ids-kwarg-false | env `…_WORKFLOW_IDENTIFIERS=true` + `instrument(workflow_identifiers=False)` | **pass**: kwarg wins, no identifier attrs. |
| r12-new-dev-ids-env-upper | env `=TRUE` | **pass**: case-insensitive, identifiers on. |
| r13-otel-instrument-dev | `opentelemetry-instrument reflex run` (distro 0.67b1) + `OTEL_PYTHON_LOGGING_AUTO_INSTRUMENTATION_ENABLED=true`, app's own `instrument()` is the silent second call | **pass**: traces/metrics/logs exported, each record once; records logged before the CLI cut propagation (`REFLEX_SECRET_KEY` warning) exported too. **Doc nit (pre-existing, same text in 0.12.0's README):** SDK 1.46 prints `OTEL_PYTHON_LOGGING_AUTO_INSTRUMENTATION_ENABLED is no longer supported. To export standard library logs, install opentelemetry-instrumentation-logging …`, but reflex-otel's README "Logs" section still recommends that variable for the app's own loggers. |
| r14-new-dev-bad-level | `OTEL_PYTHON_REFLEX_LOG_LEVEL=LOUD` | **pass**: `Warning: Unknown log level 'LOUD' for the Reflex log bridge; it exports INFO.`; INFO exported. |
| x1-reflex0120-otel022a1 | reflex 0.12.0 + reflex-otel 0.2.2a1 (allowed by `reflex-base>=0.12.0a2`) | **pass**: traces, metrics, log bridge all work; no #8234 refusal on 0.12.0 (big event → disconnect/reconnect as before), its span UNSET. |
| m1-new-reflex-otel021-sdk136 | stock pip: reflex 0.12.1a1 + reflex-otel **0.2.1** + sdk 1.36.0 (`pip check` clean) | **pass**: an un-upgraded reflex-otel works on the new reflex: traces + metrics exported; big event refused with toast, its browser span UNSET (old otel.js has no `onEventRejected`; state.js calls it optionally, no error). No logs (0.2.1 has no bridge). |
| m2-otel022a1-sdk136 | same env, then `pip install --pre reflex-otel==0.2.2a1` | **FAIL (issue 1)**: pip upgrades opentelemetry-api to **1.46.1** (+ semconv 0.67b1), leaves sdk 1.36.0, prints the conflict. At run: `Warning: OTEL_TRACES_EXPORTER / OTEL_METRICS_EXPORTER / OTEL_LOGS_EXPORTER are set but opentelemetry-sdk is not installed; nothing is exported.` followed by the logger-provider warning. **No backend traces, no metrics, no logs** (only browser spans). Real cause: `from opentelemetry.sdk._configuration import _OTelSDKConfigurator` → `ModuleNotFoundError: No module named 'opentelemetry._events'` (api 1.46 removed it; sdk 1.36 imports it), which reflex-otel's `except ImportError` reports as "sdk is not installed". |
| m3-api137-sdk136 | same env with api forced to 1.37.0 | Matches the changelog's description: traces + metrics export, every log export raises `Exception while exporting Log. … AttributeError: 'LogRecord' object has no attribute 'resource'` (traceback printed per batch in the terminal). pip never picks 1.37 by itself, so this is not what a user gets. |

Rerun m1→m2 (stock pip):
```
cd $SB && uv --no-config venv --seed --python 3.12 $SB/envs/otel-sdk136
$SB/envs/otel-sdk136/bin/pip install --pre 'reflex[db]==0.12.1a1' 'reflex-otel==0.2.1' 'reflex-workflow==0.2.1' 'opentelemetry-sdk==1.36.0' 'opentelemetry-exporter-otlp-proto-http==1.36.0' 'psycopg[binary]' 'pydantic<2.15'
EXPECT_VENV=otel-sdk136 tools/quickrun.sh otel-sdk136 m1 "ping warn boom start_job small big" --
$SB/envs/otel-sdk136/bin/pip install --pre 'reflex-otel==0.2.2a1'
EXPECT_VENV=otel-sdk136 tools/quickrun.sh otel-sdk136 m2 "ping warn boom start_job small big" --
# minimal: $SB/envs/otel-sdk136/bin/python -I -c "from opentelemetry.sdk._configuration import _OTelSDKConfigurator"
```

## Issues

1. **MEDIUM** — After the documented upgrade path with an older SDK, reflex-otel 0.2.2a1 turns off *all* backend telemetry and blames a missing SDK.
   Regression: yes vs reflex-otel 0.2.1 in the same env (m1 exported traces+metrics). The breaking entry says only that older SDKs "fail to export the records the `reflex` logger bridge emits"; what pip actually produces (api 1.46.1 + sdk 1.36.0) fails earlier: the SDK configurator cannot be imported, nothing is configured, and the warning says `opentelemetry-sdk is not installed` (it is). The second warning then says the logger provider is missing, which contradicts the first. A user reading the terminal reinstalls nothing (pip says sdk is installed) and sees no hint that the SDK must be upgraded. Suggested: report the ImportError's text / "opentelemetry-sdk X is too old for opentelemetry-api Y; upgrade opentelemetry-sdk to >=1.37", and/or declare an SDK floor via an extra (`reflex-otel[sdk]`), and state in the changelog that `pip install -U opentelemetry-sdk` is required.
2. **LOW** — Logs warning gives an explanation that does not fit when the app installed a global tracer provider itself and called `instrument()` with no providers (r9): "instrument() configures the SDK from OTEL_* only when given no provider" — it was given none; the skip is because a global tracer provider exists. `OTEL_METRICS_EXPORTER` is silently ignored in that setup too (pre-existing). Not a regression (warning is new).
3. **LOW (doc, pre-existing)** — README "Logs" recommends `OTEL_PYTHON_LOGGING_AUTO_INSTRUMENTATION_ENABLED=true`, which current SDKs (1.46) reject as no longer supported (r13).

No problems found in: #8111, #8115 (levels, dedupe, detach at exit, prod, multi-worker, opentelemetry-instrument), #8117, #8118, #8234 span; no regression vs 0.12.0/0.2.1 in existing traces/metrics.

## Cleanup
Stopped every server/receiver/redis by process group (verified ports 3540/3541/8540/8549/8558 free), removed the Postgres container `qa-otel-pg`, deleted `app/.web`.
Venvs left in `$SB/envs`: otel-new, otel-prev, otel-sdk136 (now api 1.37.0, see m3), otel-distro, otel-oi (shim), otel-mix.
