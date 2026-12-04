#!/usr/bin/env bash
# Master sequence for the 0.12.0a1 upgrade pass: one app server set at a time.
export SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa
export W=$SB/apps/upgrade NEW=new PREV=prev VENV_PREFIX=upgrade REFLEX_TELEMETRY_ENABLED=false
cd $SB
step() { echo; echo "######## $* $(date +%T)"; }
step "fd pip build";  UPG_TOOL=pip bash $W/up/bin/build_base_venvs.sh fd:form-designer
step "fd pip seq";    UPG_TOOL=pip bash $W/up/bin/seq_fd.sh
step "nba pip build"; UPG_TOOL=pip bash $W/up/bin/build_base_venvs.sh nba:nba
step "nba pip seq";   UPG_TOOL=pip bash $W/up/bin/seq_app.sh nba
step "upload uv build"; bash $W/up/bin/build_base_venvs.sh upload:upload
step "upload uv seq";   bash $W/up/bin/seq_app.sh upload
step "lorem uv build"; bash $W/up/bin/build_base_venvs.sh lorem-stream:lorem-stream
step "lorem uv seq";   bash $W/up/bin/seq_app.sh lorem-stream
step "done"
