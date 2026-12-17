#!/usr/bin/env bash
# drive.sh <port> <actions-template.json> <tag>  (PORT in the template is replaced by http://localhost:<port>)
SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa; R=$SB/rv/smoke
P=$1; T=$2; TAG=$3; A=$R/ev/$TAG.actions.json
sed "s#PORT#http://localhost:$P#g" "$T" > "$A"
cd $R && NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 $SB/envs/driver/bin/python $R/scripts/drive_app.py "http://localhost:$P/${START_PATH:-}" --actions "$A" --screenshot $R/ev/$TAG.png --report $R/ev/$TAG.json > $R/ev/$TAG.out 2>&1; rc=$?
/usr/bin/python3 -c "import json,sys;d=json.load(open(sys.argv[1]));print(sys.argv[2],'rc=$rc',{k:d[k] for k in ['clean','action_error','page_errors','failed_requests','http_4xx_5xx']},'console=',[c['type']+':'+c['text'][:150] for c in d['console']])" $R/ev/$TAG.json $TAG
