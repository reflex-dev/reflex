"""Item 3: SIGKILL the backend mid-stream, then (optionally) restart it.
Open streams: S.slow(30 s) result stream, MT.bg_script awaiting a 20 s rx.call_script, MT.bg_long yield stream (1/s).
mode=worker: SIGKILL only the granian worker serving the tab (granian main stays up).
mode=full:   run KILL_CMD (kill -9 the whole process group), then RESTART_CMD in the background, wait for the page to reconnect.
usage: t_kill.py BASE OUT_JSON SHOTDIR mode [KILL_CMD RESTART_CMD]"""

import json
import os
import signal
import subprocess
import sys
import time

from rt_lib import Browser, dump, fire, run

base, out_path, shots, mode = sys.argv[1:5]
kill_cmd = sys.argv[5] if len(sys.argv) > 5 else ""
restart_cmd = sys.argv[6] if len(sys.argv) > 6 else ""
os.makedirs(shots, exist_ok=True)
b = Browser(base)
p = b.page("/mt", "P")
navs = []
p.on("framenavigated", lambda f: f == p.main_frame and navs.append((round(time.time(), 1), f.url)))
p.evaluate("window.__tabid = 'K'")
fire(p, "__MT", "clear", {}, "clear")
time.sleep(0.5)
fire(p, "__MT", "whoami", {"tab": "K"}, "who")
time.sleep(0.5)
who = run(p, "who")
if not isinstance(who.get("last"), dict):  # 0.11.0: no result streams; read the UI
    t_, tok_, pid_ = p.inner_text("#mt_who").split("|")
    who["last"] = {"tab": t_, "tok": tok_, "pid": int(pid_)}
res = {"mode": mode, "who": who}
# S.slow holds the token lock for 30 s, so it runs in its own tab (q); the bg streams run in p.
q = b.page("/mt", "Q")
fire(q, "__MT", "whoami", {"tab": "Q"}, "qwho")
time.sleep(0.5)
q_who0 = q.inner_text("#mt_who")
PLAIN = os.environ.get("QA_PLAIN") == "1"  # 0.11-compatible handlers (no yielded values, no awaited call_script)
if PLAIN:
    fire(q, "__MT", "slow_plain", {"secs": 30}, "slow")
    fire(p, "__MT", "bg_plain", {"n": 40}, "script")
    fire(p, "__MT", "bg_plain", {"n": 40}, "long")
else:
    ONLY = os.environ.get("QA_ONLY", "slow,script,long").split(",")  # bisect which open stream matters
    if "slow" in ONLY:
        fire(q, "__S", "slow", {"secs": 30}, "slow")
    else:
        fire(q, "__MT", "whoami", {"tab": "Q"}, "slow")
    if "script" in ONLY:
        fire(p, "__MT", "bg_script", {"tab": "K", "delay_ms": 20000}, "script")
    else:
        fire(p, "__MT", "whoami", {"tab": "K"}, "script")
    if "long" in ONLY:
        fire(p, "__MT", "bg_long", {"tab": "K", "n": 40}, "long")
    else:
        fire(p, "__MT", "whoami", {"tab": "K"}, "long")
time.sleep(3)
keys = ["slow", "script", "long"]
snap = lambda: {k: (lambda r: {"state": r["state"], "n": len(r["vals"]), "err": r["err"], "last": r.get("last")})(run(q if k == "slow" else p, k)) for k in keys}
res["before_kill"] = snap()
res["ticks_before"] = p.inner_text("#mt_ticks")
T0 = time.time()
if mode == "worker":
    os.kill(int(who["last"]["pid"]), signal.SIGKILL)
else:
    subprocess.run(["bash", "-c", kill_cmd])
timeline = []
for t in (0.5, 2, 5, 10):
    while time.time() - T0 < t:
        time.sleep(0.1)
    timeline.append({"t": t, "streams": snap(), "connected": p.evaluate("(window.__sock.current || window.__sock).connected"), "q_connected": q.evaluate("(window.__sock.current || window.__sock).connected"), "body": p.inner_text("body")[:300]})
    if t == 2:
        p.screenshot(path=f"{shots}/{mode}-down-2s.png")
res["timeline_down"] = timeline
restart = None
if mode != "worker" and restart_cmd:
    restart = subprocess.Popen(["bash", "-c", restart_cmd], start_new_session=True)
    res["restart_started_s"] = round(time.time() - T0, 1)
# wait for reconnect (up to 6 min)
t_rc = None
while time.time() - T0 < 360:
    try:
        if p.evaluate("(window.__sock.current || window.__sock).connected"):
            t_rc = round(time.time() - T0, 1)
            break
    except Exception as e:  # page navigating
        res.setdefault("eval_errors", []).append(str(e)[:200])
    time.sleep(0.5)
res["reconnected_after_s"] = t_rc
time.sleep(3)
res["after_reconnect"] = snap()
p.screenshot(path=f"{shots}/{mode}-after-reconnect.png")
# is the page usable? the same page (no reload) dispatches a fresh event
try:
    fire(p, "__MT", "whoami", {"tab": "K"}, "who2")
    t1 = time.time()
    while time.time() - t1 < 15 and run(p, "who2")["state"] == "pending":
        time.sleep(0.2)
    res["who_after"] = run(p, "who2")
    time.sleep(1)
    res["who_after_ui"] = p.inner_text("#mt_who")
    fire(q, "__MT", "whoami", {"tab": "Q"}, "qwho2")
    time.sleep(1)
    res["q_who_after_ui"] = q.inner_text("#mt_who")
except Exception as e:
    res["who_after"] = f"EXC {e}"
# watch for 25 s: reload loop? late results?
time.sleep(25)
res["final_streams"] = snap()
res["ticks_after"] = p.inner_text("#mt_ticks")
res["ui_got"] = [e.inner_text() for e in p.query_selector_all(".mt_got")]
res["navigations"] = navs
res["q_body"] = q.inner_text("body")[:200]
res["q_who_before_after"] = [q_who0, q.inner_text("#mt_ticks")]
res["unhandled"] = p.evaluate("window.__unhandled")
res["console"] = b.clean_console()[:60]
res["failed"] = b.failed[:40]
p.screenshot(path=f"{shots}/{mode}-final.png")
b.close()
dump(res)
open(out_path, "w").write(json.dumps(res, indent=1, default=str))
if restart:
    print("RESTART_PID", restart.pid)
