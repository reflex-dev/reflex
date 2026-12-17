# reverify-a2 / smoke-upgrade — general smoke + upgrade check of reflex 0.12.1a2 (2026-12-17)

Phase 7 rerun against the a2 train (reflex / reflex-base / radix 0.12.1a2, core 0.12.1a1, sonner 0.10.2a1,
dataeditor 0.10.3a1, plotly 0.11.1a1, hosting-cli 0.2.10). Testing only; no framework code touched.

## Environment
- `SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa`, work dir `R=$SB/rv/smoke`.
- Ports: dev 4220/9220, prod single port 4221, static file servers 4222/4223. One server at a time.
- Node 22 first on PATH (`export PATH=$HOME/.reflex/.nvm/versions/node/v22.22.3/bin:$PATH`), Playwright bundled Chromium from `$SB/envs/driver`.
- Venvs: `a2` (read-only; Python 3.13.0, reflex[db]==0.12.1a2), `new` (0.12.1a1, Python 3.12) as the a1 comparison,
  `prev` (0.12.0). Own venvs (PyPI only, `uv --no-config`):
  - `rv-smoke-py314` (Python 3.14.11) and `rv-smoke-py311` (3.11.18): `reflex==0.12.1a2 'pydantic<2.15' openai`.
  - `rv-smoke-pip` (3.12, stock pip): `pip install reflex==0.12.0`, then `pip install -U --pre reflex`.
  - `rv-smoke-up-{dv,reflexle,upload,local-component,nba,fd}`: 0.12.0 baselines from each app's requirements
    (`build_base_venvs.sh`), upgraded in place to 0.12.1a2 by the sequences.
- What changed a1 -> a2 in the installed wheels (`diff -rq` of site-packages): `reflex/compiler/compiler.py` (enable_state
  message), `reflex/state.py` (`_init_var_dependency_dicts` hook), `reflex/utils/{exec,prerequisites,templates}.py`
  + new `_redis_retry.py`, `reflex_base/constants/installer.py` (react-router 8.5.3 -> 8.5.5, postcss 8.5.30 -> 8.5.35),
  `reflex_base/event/context.py` (sharer warning), radix `themes/base.py(i)` (untyped dialog-close submit restored + dev
  deprecation warning). The frontend templates (`.templates/web`) are byte-identical a1 vs a2: the "router prerender"
  change of #8314 is the react-router 8.5.5 pin.

## Rerun commands
All from a neutral cwd; `R=$SB/rv/smoke`. Scripts are in `scripts/` here (copy to `$R/scripts/`).

1. Fresh blank project on a2 (Python 3.13):
   ```
   mkdir -p $R/fresh/blank && cd $R/fresh/blank && $SB/envs/a2/bin/reflex init --template blank
   cp blank-app/blank/blank.py $R/fresh/blank/blank/blank.py   # generated app + counter, toast at 2, /about page
   $SB/bin/srv_start.sh $SB/envs/a2 $R/fresh/blank $R/logs/blank-dev.log http://localhost:4220/ 400 -- run --frontend-port 4220 --backend-port 9220 --loglevel debug
   $R/scripts/drive.sh 4220 $R/scripts/blank_actions.json blank-dev ; $SB/bin/srv_stop.sh <PGID>
   REFLEX_API_URL=http://localhost:4221 $SB/bin/srv_start.sh $SB/envs/a2 $R/fresh/blank $R/logs/blank-prod.log http://localhost:4221/ 400 -- run --env prod --frontend-port 4221 --backend-port 4221 --loglevel debug
   $R/scripts/drive.sh 4221 $R/scripts/blank_actions.json blank-prod ; $SB/bin/srv_stop.sh <PGID>
   cd $R/fresh/blank && $SB/envs/a2/bin/reflex export      # frontend.zip + backend.zip
   unzip frontend.zip -d fe && python3 -m http.server 4222 --directory fe   # then scripts/static_actions.json via drive.sh 4222
   ```
   a1 comparison of the export: `cp -R blank assets rxconfig.py requirements.txt ../blank-a1 && $SB/envs/new/bin/reflex export --frontend-only`.
2. Remote template + other Pythons:
   ```
   mkdir $R/fresh/tmpl && cd $R/fresh/tmpl && $SB/envs/a2/bin/reflex init --template https://github.com/reflex-dev/reflex-chat
   OPENAI_API_KEY=sk-dummy-not-real $SB/envs/rv-smoke-py314/bin/reflex compile
   OPENAI_API_KEY=sk-dummy-not-real $SB/bin/srv_start.sh $SB/envs/rv-smoke-py314 $R/fresh/tmpl ... -- run --frontend-port 4220 --backend-port 9220
   $R/scripts/drive.sh 4220 $R/scripts/tmpl_actions.json tmpl-py314-dev
   mkdir $R/fresh/py311 && cd $R/fresh/py311 && $SB/envs/rv-smoke-py311/bin/reflex init --template blank && $SB/envs/rv-smoke-py311/bin/reflex compile
   ```
3. pip upgrade path: `uv --no-config venv --seed --python 3.12 $SB/envs/rv-smoke-pip; .../python -m pip install reflex==0.12.0;
   .../python -m pip install -U --pre reflex; pip freeze | grep ^reflex; pip check` (`logs/pip-freeze-{base,up}.txt`).
4. Upgrade regression (the a1 `upgrade` cluster harness, copied to `$R/upgrade` from `$SB/apps/upgrade`; apps re-staged
   fresh from reflex-examples @ ebe19ff0 with the fixture `stage.sh`, nba's `nba_local.csv` copied from the a1 dir):
   ```
   export W=$R/upgrade NEW=a2 PREV=prev VENV_PREFIX=rv-smoke-up
   cd $SB && bash $W/up/bin/build_base_venvs.sh dv:data_visualisation reflexle:reflexle upload:upload local-component:local-component nba:nba
   $R/scripts/run_upgrades.sh     # seq_app.sh upload nba local-component reflexle, then seq_db.sh data_visualisation dv
   $R/scripts/run_fd.sh           # build fd venv, seq_fd.sh, fd_newfull.sh
   ```
   Output: `logs/run_upgrades.out`, `logs/run_fd.out`; per-run driver JSON in `upgrade-out/shots-json.tgz`; freezes in `upgrade-out/freeze/`.
   Note: the harness upgrades with `uv pip install -U 'reflex[...]==0.12.1a2'` (same as the a1 run); step 3 covers stock pip.
5. Routing / prerender probe (`routing-app/`: `/`, `/about`, `/post/[pid]` with on_load, `/files/[[...splat]]` with
   on_load, default 404):
   ```
   cp -R routing-app $R/routing && $R/scripts/run_routing.sh a2 && $R/scripts/run_routing.sh new
   diff <(python3 -m json.tool $R/ev/routing-new-dev.json) <(python3 -m json.tool $R/ev/routing-a2-dev.json)   # same for -prod
   ```
   `drive_routing.py` steps: load /, client nav to /post/1, /post/abc (same route new arg), /about, back, forward,
   /files/a/b/c, /missing/page, back; full loads of /post/42, F5, /post/hello%20world, /files/x/y, /about,
   /missing/page, /post/, /?q=1. Records title / pid / on_load log / router params / 404 per step plus console,
   page errors and HTTP >= 400.

## Cleanup
Every server stopped by PGID (`srv_stop.sh`), static servers by PID; no listener left on 4220–4239 / 9220–9239.
`.web`, `node_modules`, `.states`, export zips deleted under `$R`. Venvs kept: `$SB/envs/rv-smoke-*`.
Timebox note: my first routing attempt used `/files/[...rest]`, which reflex rejects at startup ("Only `[[...splat]]`
is allowed", same on a1 by design); the script was fixed and now bails out when the server fails to come up.
