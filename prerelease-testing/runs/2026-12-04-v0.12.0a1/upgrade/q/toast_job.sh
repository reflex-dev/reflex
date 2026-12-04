# #8018 toast.dismiss id injection on 0.11.0 / 0.12.0a1 pip graph (sonner 0.10.0) / all-alpha (sonner 0.10.1a1); dev 3488/8488
. $W/up/bin/common.sh
Q=$W/q; FP=3488; BP=8488
for v in prevgraph pipgraph alphagraph; do
  A=$Q/run/toastapp-$v; rm -rf $A; cp -r $Q/toastapp $A
  $U/bin/run_app.sh $A $SB/envs/upgrade-$v $FP $BP $Q/logs/toast-$v.server.log || continue
  (cd $Q && $DRV $Q/drive_toast.py http://localhost:$FP/ toast-$v)
  $U/bin/stop_app.sh $A $FP $BP
done
