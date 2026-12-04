#!/usr/bin/env bash
# usage: up.sh <base_url> <route> <button> <tag> <files...> ; prints a compact summary
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; F=$SB/apps/forms_upload
base=$1; route=$2; btn=$3; tag=$4; shift 4
NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 CHROME_ARGS="$CHROME_ARGS" timeout 240 $SB/envs/driver/bin/python $F/drive_upload.py "$base" "$route" "$btn" $F/out/$tag.json $F/out/$tag "$@" > $F/out/$tag.stdout 2>&1 || { echo "DRIVER FAILED"; tail -3 $F/out/$tag.stdout; exit 1; }
$SB/envs/driver/bin/python -c "
import json; r=json.load(open('$F/out/$tag.json'))
print('$tag', {k:r.get(k) for k in ['selected','status','progress','upload_requests','failed','dialogs','toasts','wait_error']})
print('  cookies', r['cookies'])
print('  console', [c for c in r['console'] if 'Hey developer' not in c and '[vite]' not in c and 'DevTools' not in c])"
