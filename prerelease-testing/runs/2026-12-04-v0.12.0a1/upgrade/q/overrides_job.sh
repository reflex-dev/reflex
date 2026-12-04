# #8086: npm overrides. Blank app (init_probe c1 on 0.11.0) run on 0.11.0, then user overrides in reflex.lock/package.json, then 0.12.0a1.
. $W/up/bin/common.sh
Q=$W/q; FP=3484; BP=8484; A=$Q/run/ovr; rm -rf $A; cp -r $Q/run/init-prev/c1/qinit $A; rm -rf $A/.web
show() { echo "  [$1] reflex.lock overrides: $(/usr/bin/python3 -I -c 'import json,sys; print(json.dumps(json.load(open(sys.argv[1])).get("overrides")))' $A/reflex.lock/package.json 2>&1) | .web: $(/usr/bin/python3 -I -c 'import json,sys; print(json.dumps(json.load(open(sys.argv[1])).get("overrides")))' $A/.web/package.json 2>&1)"; }
setov() { /usr/bin/python3 -I -c 'import json,sys; p=sys.argv[1]; d=json.load(open(p)); d["overrides"]=json.loads(sys.argv[2]); json.dump(d, open(p,"w"), indent=2)' $A/reflex.lock/package.json "$1"; }
$U/bin/run_app.sh $A $SB/envs/prev $FP $BP $Q/logs/ovr-prev.log && show prev-run; $U/bin/stop_app.sh $A $FP $BP
setov '{"lodash": "4.17.21"}'; show user-object
$U/bin/run_app.sh $A $SB/envs/new $FP $BP $Q/logs/ovr-new-object.log && show new-object; $U/bin/stop_app.sh $A $FP $BP
grep -iE 'overrides' $Q/logs/ovr-new-object.log | cut -c1-250 | head -3
setov '["bad"]'; show user-list
$U/bin/run_app.sh $A $SB/envs/new $FP $BP $Q/logs/ovr-new-list.log && show new-list; $U/bin/stop_app.sh $A $FP $BP
grep -iE -A2 'overrides' $Q/logs/ovr-new-list.log | grep -v Debug | cut -c1-250 | head -6
