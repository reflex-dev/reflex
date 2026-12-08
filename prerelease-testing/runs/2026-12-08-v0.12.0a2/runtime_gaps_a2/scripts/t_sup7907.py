"""#7907 / supersedes=True result streams. usage: t_sup7907.py BASE OUT_JSON"""

import json
import sys
import time

from rt_lib import Browser, dump, fire, wait_runs

base, out_path = sys.argv[1], sys.argv[2]
b = Browser(base)
p = b.page("/sup", "P")
res = {}


def case(name, steps, keys, settle=12):
    fire(p, "__SUP", "clear", {}, f"{name}-clear")
    wait_runs(p, [f"{name}-clear"], 10)
    for delay, handler, payload, key in steps:
        time.sleep(delay)
        fire(p, "__SUP", handler, payload, key)
    r = wait_runs(p, keys, settle)
    time.sleep(1.5)
    r["ui_runs"] = p.inner_text("#sup_runs")
    r["ui_bg"] = [e.inner_text() for e in p.query_selector_all(".sup_bg")]
    res[name] = r


# (a) three frontend calls 0.3 s apart; each run sleeps 1 s
case("a_three_calls", [(0, "sret", {"n": 1, "secs": 1.0}, "a1"), (0.3, "sret", {"n": 2, "secs": 1.0}, "a2"), (0.3, "sret", {"n": 3, "secs": 1.0}, "a3")], ["a1", "a2", "a3"])
# (b) five sync supersedes calls back to back
case("b_sync_burst", [(0, "sret_sync", {"n": i}, f"b{i}") for i in range(5)], [f"b{i}" for i in range(5)])
# (c) chain: run finishes at once, chained tail takes 1 s; 2nd call 0.3 s later
case("c_chain", [(0, "sret_chain", {"n": 1}, "c1"), (0.3, "sret_chain", {"n": 2}, "c2")], ["c1", "c2"])
# (d) bg task awaits sret(1, 1.0 s); frontend supersedes it mid-run
case("d_bg_await_superseded_midrun", [(0, "bg_await", {"n": 1, "secs": 1.0}, "d_bg"), (0.3, "sret", {"n": 2, "secs": 0.2}, "d_fe")], ["d_bg", "d_fe"])
# (e) bg task awaits sret(1, 0.2 s); frontend calls sret(2) after it finished
case("e_bg_await_finished_before", [(0, "bg_await", {"n": 1, "secs": 0.2}, "e_bg"), (0.8, "sret", {"n": 2, "secs": 0.2}, "e_fe")], ["e_bg", "e_fe"])
# (f) bg task awaits sret_chain(1) (run done at once, chained tail 1 s); frontend supersedes while the chain runs
case("f_bg_await_chain_superseded", [(0, "bg_await_chain", {"n": 1}, "f_bg"), (0.3, "sret_chain", {"n": 2}, "f_fe")], ["f_bg", "f_fe"])
# (g) bg task awaits a sync supersedes run; the frontend calls it again at once (finished-vs-superseded race)
for i in range(3):
    case(f"g_bg_await_sync_race{i}", [(0, "bg_await_sync", {"n": 1}, f"g{i}_bg"), (0.002 * i, "sret_sync", {"n": 2}, f"g{i}_fe")], [f"g{i}_bg", f"g{i}_fe"])
res["unhandled"] = p.evaluate("window.__unhandled")
res["console"] = b.clean_console()
res["failed"] = b.failed
b.close()
dump(res)
open(out_path, "w").write(json.dumps(res, indent=1, default=str))
