#!/usr/bin/env bash
# usage: run_mix.sh <venv-name> <dev|prod> ; runs mixapp in $SB/envs/<venv> and drives it
set -u
SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa
W=$SB/apps/packaging; V=$1; MODE=$2; APP=$W/run/$V
export PATH=$HOME/.reflex/.nvm/versions/node/v22.22.3/bin:$PATH REFLEX_TELEMETRY_ENABLED=false EXPECT_VENV=$V
mkdir -p $W/run $W/out; [ -d $APP ] || cp -r $W/src/mixapp $APP
if [ $MODE = dev ]; then FP=3500; BP=8500; URL=http://localhost:3500/; ARGS="--frontend-port 3500 --backend-port 8500"
else FP=3501; BP=3501; URL=http://localhost:3501/; export REFLEX_API_URL=http://localhost:3501; ARGS="--env prod --frontend-port 3501 --backend-port 3501"; fi
OUTP=$($SB/bin/srv_start.sh $SB/envs/$V $APP $W/logs/srv-$V-$MODE.log $URL 420 -- run $ARGS --loglevel info)
echo "$OUTP"; PG=$(echo "$OUTP" | sed -n 's/PGID=//p')
sleep 3
NO_PROXY=localhost,127.0.0.1 $SB/envs/driver/bin/python $W/scripts/drive_mix.py $URL $V-$MODE $W/out > /dev/null 2>$W/logs/drive-$V-$MODE.err
$SB/bin/srv_stop.sh $PG
sleep 2; curl --noproxy '*' -s -o /dev/null -w "after-stop %{http_code}\n" $URL; curl --noproxy '*' -s -o /dev/null -w "after-stop-backend %{http_code}\n" http://localhost:$BP/ping
python3 -c "import json;d=json.load(open('$W/out/$V-$MODE.json'));print(json.dumps(d,indent=1))"
