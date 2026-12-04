# Verifier: #8018 toast.dismiss injection on prev (0.11.0) / verify-upgrade-pip (fresh pip graph) / new (all-alpha). dev 4000/9000.
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; V=$SB/apps/verify_upgrade; FP=4000; BP=9000
for v in ${VENVS:-prev verify-upgrade-pip new}; do
  curl -s --noproxy '*' -m 1 -o /dev/null localhost:$FP && { echo "port $FP busy"; exit 1; }
  A=$V/q/run/toast-$v; rm -rf $A; cp -r $V/q/toastapp $A
  out=$($SB/bin/srv_start.sh $SB/envs/$v $A $V/logs/toast-$v.server.log http://localhost:$FP/ -- run --frontend-port $FP --backend-port $BP)
  echo "$out" | head -3; pg=$(echo "$out" | sed -n 's/^PGID=//p')
  echo "$out" | grep -q '^UP' && (cd $V && NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 $SB/envs/driver/bin/python $V/q/drive_toast.py http://localhost:$FP/ toast-$v)
  $SB/bin/srv_stop.sh $pg; rm -rf $A/.web
done
