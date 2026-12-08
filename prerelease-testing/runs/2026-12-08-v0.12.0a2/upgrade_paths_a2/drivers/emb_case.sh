#!/usr/bin/env bash
# emb_case.sh <venv-name> <appdir> <mode> <label> <host_url> [--ignore-cert] : restart the embed app with the current QA_CORS and drive it once.
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; SB2=$SB/a2; W=$SB2/apps/upgrade_paths_a2
[ -f $W/run/pgid.emb ] && $W/drivers/emb_srv.sh stop > /dev/null
$W/drivers/emb_srv.sh start $SB2/envs/$1 $2 $W/logs/emb-$4.log $3 || exit 1
cd $W/drivers && NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 timeout 200 $SB2/envs/driver/bin/python emb_drive.py $5 $W/out/emb-$4.json $W/shots/emb/$4.png ${@:6} \
 | $SB2/envs/driver/bin/python -c "import json,sys; d=json.loads(sys.stdin.read()); [print(' ',k,':',v) for k,v in d.items() if k not in ('host','host_title_kept','failed')]"
echo "  server log (after App Running, minus INFO):"; sed -n '/App Running/,$p' $W/logs/emb-$4.log | grep -v "^\[INFO\]\|App Running\|App running" | tr -s ' ' | cut -c1-260 | head -12
