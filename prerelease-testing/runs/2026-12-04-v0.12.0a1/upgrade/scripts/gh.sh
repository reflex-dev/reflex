export SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa
export W=$SB/apps/upgrade NEW=new PREV=prev VENV_PREFIX=upgrade REFLEX_TELEMETRY_ENABLED=false
cd $SB
UPG_TOOL=pip bash $W/up/bin/build_base_venvs.sh gh:github-stats
UPG_TOOL=pip bash $W/up/bin/seq_gh.sh
