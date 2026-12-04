export SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa
export W=$SB/apps/upgrade NEW=new PREV=prev VENV_PREFIX=upgrade REFLEX_TELEMETRY_ENABLED=false
cd $SB
SPECS="uv311:uv:3.11:db uv312:uv:3.12:db uv313:uv:3.13:db uv314:uv:3.14:db pip311:pip:3.11:db pip312:pip:3.12:db pip313:pip:3.13:db pip314:pip:3.14:db f006pip312:pip:3.12:plain" bash $W/inst/bin/n001.sh
bash $W/inst/bin/dbcli.sh uv311 uv312 uv313 uv314 pip311 pip312 pip313 pip314
