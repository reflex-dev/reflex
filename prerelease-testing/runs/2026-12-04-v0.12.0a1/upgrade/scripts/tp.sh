export SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa
export W=$SB/apps/upgrade NEW=new PREV=prev VENV_PREFIX=upgrade REFLEX_TELEMETRY_ENABLED=false
cd $SB
TP_EXTRA='pydantic<2.15' bash $W/tp/bin/build_venv.sh
$SB/envs/upgrade-tp/bin/python -I $W/tp/probes/import_sweep.py upgrade-tp > $W/tp/logs/import_sweep.json
$SB/envs/driver/bin/python -I $W/tp/bin/cmp_sweep.py $W/tp/expected/import_sweep.json $W/tp/logs/import_sweep.json
