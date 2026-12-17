#!/usr/bin/env bash
# usage: recv_start.sh <outdir>   — start the OTLP receiver on 8558 in its own process group; prints PGID
SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa
D=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$1"
/usr/bin/python3 -c 'import os,sys; os.setsid(); os.execv(sys.argv[1], sys.argv[1:])' $SB/envs/otel-new/bin/python -I $D/otlp_receiver.py 8558 "$1" > "$1/receiver.log" 2>&1 < /dev/null &
echo "RPGID=$!"
