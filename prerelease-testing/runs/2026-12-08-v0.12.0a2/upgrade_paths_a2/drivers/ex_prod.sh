#!/usr/bin/env bash
# ex_prod.sh <app> [venv-name] : prod single-port run (3750) of an upgraded reflex-examples app with its a1 upgrade driver.
#   nba -> drive_nba.py (QA_NBA_EXTRAS=1); upload -> drive_upload.py <uploaded_files> <fixtures> (QA_UPLOAD_EXTRAS=1); lorem-stream -> drive_lorem.py
set -u
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; SB2=$SB/a2; W=$SB2/apps/upgrade_paths_a2
APP=$1; VN=${2:-upgrade_paths_a2-ex}; A=$W/ex/$APP; P=3750; S=$W/shots/ex/$APP-$VN; mkdir -p $S $W/ex/run/upload-fixtures
EXTRA=(); case $APP in nba) D=drive_nba.py; export QA_NBA_EXTRAS=1;; upload) D=drive_upload.py; export QA_UPLOAD_EXTRAS=1; EXTRA=($A/uploaded_files $W/ex/run/upload-fixtures);; lorem-stream) D=drive_lorem.py;; esac
curl -s --noproxy '*' -o /dev/null localhost:$P/ping && { echo "PORT $P BUSY"; exit 2; }
out=$(QA_EXPECT_VENV=$VN REFLEX_API_URL=http://localhost:$P REFLEX_SECRET_KEY=qa-3333333333333333333333333333333333333333333333333333333333333333 \
  $SB/bin/srv_start.sh $SB2/envs/$VN $A $W/logs/ex-$APP-$VN-prod.log http://localhost:$P/ping -- run --env prod --frontend-port $P --backend-port $P --loglevel debug)
echo "$out" | tail -2; G=$(echo "$out" | sed -n 's/^PGID=//p')
for i in $(seq 1 60); do [ "$(curl -s --noproxy '*' -o /dev/null -w '%{http_code}' localhost:$P/)" = 200 ] && break; sleep 2; done
(cd $W/ex && env NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 timeout 900 $SB2/envs/driver/bin/python $W/ex/scripts/$D http://localhost:$P/ $S $APP-prod-$VN ${EXTRA[@]+"${EXTRA[@]}"}) > $W/logs/ex-$APP-$VN-drive.log 2>&1
echo "driver rc=$?"; grep -E '^\[(FAIL|ANOMALY)|^== |UNEXPECTED|PAGE ERROR|BAD REQ|verdict|VERDICT|SUMMARY|summary|pass' $W/logs/ex-$APP-$VN-drive.log | cut -c1-260 | tail -25
kill -TERM -- -$G 2>/dev/null; sleep 4; kill -9 -- -$G 2>/dev/null
echo "--- server log warnings:"; grep -iE 'warn|error|traceback|exception|deprecat|mismatch' $W/logs/ex-$APP-$VN-prod.log | grep -v -E 'incorrect peer|npmmirror' | sed -E 's/[0-9a-f]{32}\.[0-9a-f]{32}/<tok>/g' | cut -c1-200 | sort | uniq -c | sort -rn | head -12
