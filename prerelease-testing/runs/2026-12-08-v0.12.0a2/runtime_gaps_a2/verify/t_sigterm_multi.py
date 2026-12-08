"""Verifier: N idle tabs (own browser contexts) spread over the granian workers; SIGTERM the process group,
restart it, and report per tab whether it kept its client token and state, plus the worker thread map (to
attribute the shutdown panic to a worker). Works on 0.11.0 (reads the token from the UI).
usage: t_sigterm_multi.py BASE OUT_JSON N PGID KILL_CMD RESTART_CMD"""

import json
import os
import subprocess
import sys
import time

from rt_lib import CONNECTED, Browser, dump, fire

base, out_path, n, pgid, kill_cmd, restart_cmd = sys.argv[1:7]
b = Browser(base)
tabs = []
for i in range(int(n)):
    p = b.page("/mt", f"T{i}")
    fire(p, "__MT", "whoami", {"tab": f"T{i}"}, "who")
    for _ in range(i + 1):
        fire(p, "__S", "increment", {}, f"inc{_}")
    bg = os.environ.get("QA_BG", "none")  # none | plain (0.11-compatible bg loop) | long (bg task yielding values, 0.12 only)
    if bg == "plain":
        fire(p, "__MT", "bg_plain", {"n": 60}, "bg")
    elif bg == "evt":
        fire(p, "__MT", "bg_evt", {"tab": f"T{i}", "n": 60}, "bg")
    elif bg == "long":
        fire(p, "__MT", "bg_long", {"tab": f"T{i}", "n": 60}, "bg")
    tabs.append(p)
time.sleep(4)
res = {"before": [{"who": p.inner_text("#mt_who"), "counter": p.inner_text("#counter")} for p in tabs]}
res["threads"] = subprocess.run(["bash", "-c", f"ps -L -o pid,lwp,comm -g {pgid}"], capture_output=True, text=True).stdout
res["redis_before"] = subprocess.run(["bash", "-c", "for k in $(redis-cli -p 8959 --scan --pattern 'token_manager_socket_record_*'); do echo $k; done"], capture_output=True, text=True).stdout.split()
T0 = time.time()
subprocess.run(["bash", "-c", kill_cmd])
res["kill_s"] = round(time.time() - T0, 1)
res["redis_after_stop"] = subprocess.run(["bash", "-c", "for k in $(redis-cli -p 8959 --scan --pattern 'token_manager_socket_record_*'); do echo $k $(redis-cli -p 8959 pttl $k); done"], capture_output=True, text=True).stdout.splitlines()
subprocess.Popen(["bash", "-c", restart_cmd], start_new_session=True)
for p in tabs:
    p.wait_for_function(CONNECTED, timeout=300000)
res["reconnected_s"] = round(time.time() - T0, 1)
time.sleep(2)
for i, p in enumerate(tabs):
    fire(p, "__MT", "whoami", {"tab": f"T{i}"}, "who2")
time.sleep(1.5)
res["after"] = [{"who": p.inner_text("#mt_who"), "counter": p.inner_text("#counter")} for p in tabs]
res["kept"] = [a["who"].split("|")[1] == z["who"].split("|")[1] for a, z in zip(res["before"], res["after"])]
res["console"] = [c for c in b.clean_console() if "ERR_CONNECTION_REFUSED" not in c][:30]
b.close()
dump({k: res[k] for k in ("before", "after", "kept", "redis_after_stop", "kill_s")})
open(out_path, "w").write(json.dumps(res, indent=1))
