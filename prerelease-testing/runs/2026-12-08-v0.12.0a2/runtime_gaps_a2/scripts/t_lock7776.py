"""#7776: cancel (supersede) an event on a linked SharedState while it waits for the 2nd linked token's lock.

C1 is linked to LockA@ta then LockB@tb (both loaded for LockA events: LockB.a_plus_m reads LockA).
C2 is linked to LockB@tb and holds tb's lock with LockB.hold(HOLD s).
C1 fires LockA.bump_sup twice (supersedes=True): the first waits on tb while holding ta, the second cancels it.
C3 is linked to LockA@ta only and fires LockA.inc: it needs only ta. If ta leaked, C3 waits for lock expiry.
usage: t_lock7776.py BASE OUT_JSON [variant=supersede|raise] [redis_port]
"""

import random
import sys
import time

from rt_lib import Browser, dump, fire, redis_locks, run, wait_runs

base, out_path = sys.argv[1], sys.argv[2]
variant = sys.argv[3] if len(sys.argv) > 3 else "supersede"
rport = int(sys.argv[4]) if len(sys.argv) > 4 else 8339
HOLD = float(sys.argv[5]) if len(sys.argv) > 5 else 3.0
rid = "%06x" % random.randrange(16**6)
ta, tb = f"qa-ta-{rid}", f"qa-tb-{rid}"
b = Browser(base)
res = {"ta": ta, "tb": tb, "variant": variant}
c1 = b.page("/lock", "C1")
c2 = b.page("/lock", "C2")
c3 = b.page("/lock", "C3")
fire(c1, "__LA", "link_both", {"ta": ta, "tb": tb}, "link")
fire(c2, "__LB", "link_b", {"tb": tb}, "link")
fire(c3, "__LA", "link_a", {"ta": ta}, "link")
res["link"] = {n: wait_runs(p, ["link"], 15)["link"]["state"] for n, p in (("C1", c1), ("C2", c2), ("C3", c3))}
time.sleep(1)
T0 = time.time()
fire(c2, "__LB", "hold", {"secs": HOLD}, "hold")
time.sleep(0.7)
fire(c1, "__LA", "bump_sup", {"tag": "first"}, "first")
time.sleep(0.7)
res["redis_locks_while_waiting"] = redis_locks(rport)
if variant == "supersede":
    fire(c1, "__LA", "bump_sup", {"tag": "second"}, "second")
else:
    # navigate C1 away (closing its socket) while its event waits on tb
    c1.goto("about:blank")
time.sleep(0.3)
fire(c3, "__LA", "inc", {"tag": "c3"}, "c3inc")
t_c3 = time.time()
r3 = wait_runs(c3, ["c3inc"], 30)["c3inc"]
res["c3_inc"] = r3
res["c3_inc_latency_s"] = round((r3 or {}).get("ms", -1) / 1000, 2) if r3 and r3.get("ms") is not None else None
res["hold"] = wait_runs(c2, ["hold"], 30)["hold"]
if variant == "supersede":
    res["c1"] = wait_runs(c1, ["first", "second"], 30)
res["redis_locks_after"] = redis_locks(rport)
res["summary"] = {
    "hold_s": HOLD,
    "hold_done_s": round((res["hold"]["t1"] - res["hold"]["t0"]) / 1000, 2) if res["hold"] and res["hold"].get("t1") else None,
    "c3_inc_done_after_hold_start_s": round((r3["t1"] - res["hold"]["t0"]) / 1000, 2) if r3 and r3.get("t1") else None,
}
if variant == "supersede":
    s2 = res["c1"]["second"]
    res["summary"]["c1_second_done_after_hold_start_s"] = round((s2["t1"] - res["hold"]["t0"]) / 1000, 2) if s2 and s2.get("t1") else None
    res["summary"]["c1_first"] = [res["c1"]["first"]["state"], res["c1"]["first"].get("cancelled"), res["c1"]["first"]["vals"]]
# later events on every linked token from every client
time.sleep(0.5)
later = {}
if variant == "supersede":
    fire(c1, "__LA", "inc", {"tag": "later-c1"}, "l1")
fire(c2, "__LB", "inc_m", {"tag": "later-c2"}, "l2")
fire(c3, "__LA", "inc", {"tag": "later-c3"}, "l3")
if variant == "supersede":
    later["c1"] = wait_runs(c1, ["l1"], 25)["l1"]
later["c2"] = wait_runs(c2, ["l2"], 25)["l2"]
later["c3"] = wait_runs(c3, ["l3"], 25)["l3"]
res["later"] = later
time.sleep(1.0)
res["ui"] = {n: [p.inner_text("#lock_n"), p.inner_text("#lock_m"), p.inner_text("#lock_apm")] for n, p in (("C2", c2), ("C3", c3)) + ((("C1", c1),) if variant == "supersede" else ())}
res["unhandled"] = {n: p.evaluate("window.__unhandled") for n, p in (("C2", c2), ("C3", c3))}
res["console"] = b.clean_console()
res["failed"] = b.failed
b.close()
dump(res)
open(out_path, "w").write(__import__("json").dumps(res, indent=1, default=str))
