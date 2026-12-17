# Results: packaging / otel / enterprise, re-verified on 0.12.1a2

Rerun commands and environments are in `NOTES.md`; evidence paths are relative to this directory.

| finding | original repro | a1 (control) | a2 result | verdict | evidence path |
|---|---|---|---|---|---|
| FINDING-001 (#8336) | rxe 0.10.0 `dynroute`, `vauthd` `reflex compile --dry`; `addvar_probe.py` | TypeError `_init_cookie_dependencies()` in all 3 (reproduces) | both compile (Success); add_var + setup_dynamic_args OK; dev server serves `/post/123` with 0 tracebacks, 0 page errors, 0 HTTP>=400; rxe demos dnd 27/27, mantine 23/23, map 4/4, highcharts 13/13 (= a1) | FIXED | `logs/compile_*`, `logs/addvar_*`, `logs/dynroute_dev_*`, `demo-out/`, `shots/dynroute-*` |
| FINDING-002 (#8329) | venv with 0.12.0 + 0.12.0-era leaves, then upgrade reflex with pip | `pip install --pre reflex==0.12.1a1` leaves radix 0.12.0 / sonner 0.10.1 / dataeditor 0.10.2 / plotly 0.11.0 (reproduces) | `pip install -U --pre reflex` and `pip install --pre reflex==0.12.1a2` both give radix 0.12.1a2, sonner 0.10.2a1, dataeditor 0.10.3a1, plotly 0.11.1a1; `pip check` clean. Wheel floors: radix>=0.12.1a1, sonner>=0.10.2a1, dataeditor>=0.10.3a1, plotly>=0.11.1a1 | FIXED | `logs/pip_upgrades.txt`, `logs/pip_upgrades2.txt`, `logs/requires_dist_a2.txt` |
| `.pyi` audit (a2 wheels + sdists) | `audit_pyi.py` | (a1 passed) | reflex 3/3, base 0/0, radix 65/65, otel 0/0, core 0.12.1a1 36/36: PASS, rc=0 | PASS | `logs/audit_pyi_a2.log` |
| FINDING-005 (#8330) | SDK + exporter 1.36.0, then upgrade reflex-otel with pip (api becomes 1.46.2), run app with OTEL_* exporters | "opentelemetry-sdk is not installed", plus a contradictory logger-provider warning; 0 backend spans/metrics/logs (reproduces) | warning names sdk 1.36.0, api 1.46.2 and `No module named 'opentelemetry._events'`, advises `pip install -U opentelemetry-sdk opentelemetry-exporter-otlp`; logger-provider warning gone. After the advice: backend traces, metrics (incl. reflex.workflow.*) and logs export, with reflex-workflow 0.2.1 (latest) | FIXED | `otel-runs/m2-a1-sdk136`, `otel-runs/m2-a2-sdk136`, `otel-runs/r-a2-cursdk` |
| FINDING-011 (#8330) | declared instrumentation floors vs api>=1.37 | floors 0.49b0 + api 1.37.0 unsatisfiable (reproduces) | floors 0.58b0 + api 1.37.0 resolve and import; 0.57b0 refused; `--resolution lowest` (all deps) gives api 1.37.0 / instr 0.58b0 and imports; `--resolution lowest-direct` resolves and imports (does not exercise the floors, and a1 also passes it) | FIXED | `logs/floor_*.log`, `logs/lowestall_a2.log`, `logs/lowest_*.log` |
| FINDING-008 (#8331) | fresh app; check postcss in `.web/node_modules` | top-level postcss 8.5.30, nested `vite/node_modules/postcss` 8.5.35 (reproduces) | package.json + top-level postcss 8.5.35, no nested copy, no `vite/postcss` lock entry | FIXED | `logs/postcss_check.txt` |
| FINDING-010 (#8333, hosting-cli 0.2.10) | `scan_zip_probe.py` calls `reflex_cli.v2.scan._zip_app_source` offline | 0.2.9 archives `reflex.db` (reproduces) | 0.2.10 skips `reflex.db` and nested `*.db`; rule `name.endswith(".db")` (scan.py:84) matches reflex deploy's `_zip` | FIXED | `logs/scan_zip_0.2.9.txt`, `logs/scan_zip_0.2.10.txt`, `logs/scan_db_edge.txt` |

## New problems
None that block the release. Informational notes:

1. **Alpha-to-alpha pip upgrade keeps radix 0.12.1a1** (informational, alpha users only).
   - Repro: `python -m venv v && v/bin/pip install --pre reflex==0.12.1a1 reflex-components-radix==0.12.1a1 reflex-base==0.12.1a1 && v/bin/pip install -U --pre reflex`.
   - Result: reflex 0.12.1a2 with radix still 0.12.1a1, so #8328 (FINDING-004's dialog-close fix) is missing.
   - Cause: the floor `>=0.12.1a1` is satisfied, and pip's default `only-if-needed` strategy does not upgrade satisfied dependencies.
   - uv (`uv pip install -U`) upgrades radix to 0.12.1a2.
   - 0.12.0 cannot behave the same way: the case only exists between alphas. It goes away when materialization lifts the floors at the final.
2. **`reflex>=…` keeps `reflex-hosting-cli>=0.2.3`** (informational). `pip install -U reflex` in an existing venv
   with hosting-cli older than 0.2.10 keeps that version, together with the FINDING-010 behaviour. Fresh installs get
   0.2.10. The same floor exists on 0.12.0.
3. **The scan `.db` rule is suffix-exact** (informational, hosting-cli 0.2.10). `UPPER.DB`, `reflex.db-wal`,
   `reflex.db-journal`, `*.sqlite` and `*.sqlite3` are still archived. `reflex deploy` uses the same
   `endswith(".db")` rule, so the parity the changelog promises holds. Repro: `scripts/scan_db_edge.py`.
4. **FINDING-021 is unchanged** (known, pre-existing). With AuthPlugin, `/post/123` renders "post", the same as on 0.12.0.
   Without AuthPlugin it renders "post 123" on a2.
