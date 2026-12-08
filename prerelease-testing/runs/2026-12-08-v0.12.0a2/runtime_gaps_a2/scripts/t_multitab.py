"""Item 4: 5 tabs (3 in one browser context, 2 in their own) on a multi-worker prod+Redis app.
Every result (result stream, yield stream, awaited rx.call_script in a bg task) must reach its own tab.
usage: t_multitab.py BASE OUT_JSON [rounds]"""

import json
import sys
import time

from rt_lib import Browser, dump, fire, wait_runs

base, out_path = sys.argv[1], sys.argv[2]
rounds = int(sys.argv[3]) if len(sys.argv) > 3 else 4
b = Browser(base)
ctxX = b.browser.new_context()
tabs = {}
for i, ctx in enumerate([ctxX, ctxX, ctxX, None, None]):
    name = f"T{i}"
    p = b.page("/mt", name, ctx=ctx)
    p.evaluate(f"window.__tabid = '{name}'")
    tok = p.evaluate("Object.entries(sessionStorage).filter(([k]) => k.endsWith(':token')).map(([k, v]) => v)[0] || null")
    tabs[name] = {"p": p, "tok": tok}
res = {"tokens": {n: (t["tok"] or "")[-6:] for n, t in tabs.items()}, "rounds": [], "violations": []}
pids = {}
for r in range(rounds):
    for n, t in tabs.items():
        fire(t["p"], "__MT", "whoami", {"tab": n}, f"w{r}")
        fire(t["p"], "__MT", "slow_echo", {"tab": n, "secs": 0.2}, f"e{r}")
        fire(t["p"], "__MT", "bg_script", {"tab": n, "delay_ms": 200 + 50 * r}, f"s{r}")
    rr = {}
    for n, t in tabs.items():
        got = wait_runs(t["p"], [f"w{r}", f"e{r}", f"s{r}"], 30)
        own = res["tokens"][n]
        w, e, s = got[f"w{r}"], got[f"e{r}"], got[f"s{r}"]
        rr[n] = {"w": w.get("last"), "e": e.get("vals"), "s": s.get("last"), "states": [w["state"], e["state"], s["state"]]}
        if not (isinstance(w.get("last"), dict) and w["last"].get("tab") == n and w["last"].get("tok") == own):
            res["violations"].append(f"round {r} {n} whoami {w}")
        else:
            pids.setdefault(n, set()).add(w["last"]["pid"])
        if [v.split(":")[0] for v in e.get("vals") or []] != [n] * 5 or any(not v.endswith(own) for v in e.get("vals") or []):
            res["violations"].append(f"round {r} {n} slow_echo {e}")
        if not (isinstance(s.get("last"), str) and s["last"].startswith(f"{n}<-{n}@")):
            res["violations"].append(f"round {r} {n} bg_script {s}")
    res["rounds"].append(rr)
time.sleep(1.5)
for n, t in tabs.items():
    got_ui = [e.inner_text() for e in t["p"].query_selector_all(".mt_got")]
    res.setdefault("ui_got", {})[n] = got_ui
    if got_ui != [f"{n}<-{n}"] * rounds:
        res["violations"].append(f"{n} ui_got {got_ui}")
res["pids_per_tab"] = {n: sorted(v) for n, v in pids.items()}
res["unhandled"] = {n: t["p"].evaluate("window.__unhandled") for n, t in tabs.items()}
res["console"] = b.clean_console()
res["failed"] = b.failed
b.close()
dump({k: v for k, v in res.items() if k != "rounds"})
open(out_path, "w").write(json.dumps(res, indent=1, default=str))
