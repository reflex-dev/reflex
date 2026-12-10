#!/usr/bin/env bash
# g_skew.sh VER SKEW : two --backend-only replicas with the SAME key and shared Redis behind rr_proxy (strict round robin);
# replica 2's time.time() is shifted by SKEW seconds (negative = behind; skew/sitecustomize.py). Checks that reload keeps state.
source "$(dirname "$0")/../lib.sh"
v=$1; skew=$2
redis-cli -p 8799 -n ${RDB[$v]} flushdb > /dev/null
for i in 1 2; do s=0; [ $i = 2 ] && s=$skew
  be_def skew${i}_$v $v $W/rep${i}_$v http://127.0.0.1:$((8761+i))/ping PYTHONPATH=$W/skew QA_SKEW=$s REFLEX_DEPLOY_URL=http://localhost:3760 -- run --env prod --backend-only --backend-port $((8761+i))
  be_up skew${i}_$v > /dev/null 2>&1
done
rr_up rrskew_$v $v > /dev/null
(cd $W/drivers && $NOPX $SB/envs/driver/bin/python d_gate1.py http://localhost:3760/ --idle 8 --reloads 2 > $W/out/skew_${v}_$skew.json 2>&1)
$SB/envs/driver/bin/python -I -c "
import json; d=json.load(open('$W/out/skew_${v}_$skew.json'))
print('  clicks', d['clicks'], '| reload', d['reload'], '| nav', d['nav'], '| statuses', d['totals']['statuses'], '| non2xx', d.get('non2xx'))"
rr_down rrskew_$v; be_stop skew1_$v > /dev/null; be_stop skew2_$v > /dev/null
n2=$(cat $W/run/skew2_$v.n); echo "  replica2 skew warnings: $(grep -c 'ahead of this backend' $W/logs/skew2_$v.$n2.log) | replica2 Traceback: $(grep -c Traceback $W/logs/skew2_$v.$n2.log)"
grep -h "ahead of this backend" $W/logs/skew2_$v.$n2.log | head -1 | cut -c1-200
