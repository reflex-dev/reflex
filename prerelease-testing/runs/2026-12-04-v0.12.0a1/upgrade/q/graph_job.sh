# graph probe app on 0.11.0 (prevgraph), 0.12.0a1 pip-resolved (pipgraph), 0.12.0a1 all-alpha (alphagraph); dev mode, ports 3470/8470
. $W/up/bin/common.sh
Q=$W/q; FP=3470; BP=8470
for v in prevgraph pipgraph alphagraph; do
  A=$Q/run/graphapp-$v; rm -rf $A; mkdir -p $Q/run; cp -r $Q/graphapp $A
  echo "### $v $(date +%T)"
  T=1; [ $v = alphagraph ] || T=0; QA_GRAPH_TYPED=$T $U/bin/run_app.sh $A $SB/envs/upgrade-$v $FP $BP $Q/logs/graph-$v.server.log || { echo "start failed $v"; continue; }
  (cd $Q && $DRV $Q/drive_graph.py http://localhost:$FP/ $Q/out graph-$v)
  $U/bin/stop_app.sh $A $FP $BP
  echo "--- $v server-log warnings:"; logscan $Q/logs/graph-$v.server.log
  grep -c '"dependencies"' $A/.web/package.json >/dev/null && cp $A/.web/package.json $Q/out/graph-$v.package.json
done
