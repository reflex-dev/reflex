# github-stats first-load LocalStorage writes: 0.11.0 (prev) vs 0.12.0a1 (new), same flow as seq_gh (fresh drive, then storage_probe on the same profile)
. $W/up/bin/common.sh
Q=$W/q; FP=3492; BP=8492; STUBP=8498; STUB=http://127.0.0.1:$STUBP
export QA_GITHUB_GRAPHQL_URL=$STUB/graphql GITHUB_API_TOKEN=qa-dummy-token
"$DPY" "$U/scripts/github_stub.py" $STUBP > "$Q/logs/gh-stub.log" 2>&1 & STUBPID=$!; sleep 1
for v in prev new; do
  A=$Q/run/gh-$v; rm -rf $A; cp -r $U/apps/github-stats $A; rm -rf $A/.web $A/reflex.lock $A/.states; P=$Q/run/ghprof-$v; rm -rf $P
  $U/bin/run_app.sh $A $SB/envs/$v $FP $BP $Q/logs/ghw-$v.server.log || continue
  $DRV "$U/scripts/drive_github_stats.py" http://localhost:$FP/ $Q/out ghw-$v fresh "$P" $STUB | grep -E '^=='
  $DRV "$U/scripts/storage_probe.py" http://localhost:$FP $Q/out ghw-$v-firstload "$P" --wait 8 --expect-text "alice" --forbid-writes | grep -E "idempotent write|CHANGING"
  $U/bin/stop_app.sh $A $FP $BP
done
kill $STUBPID
