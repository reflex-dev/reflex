"""Item 3 control: an IDLE tab (no event in flight) across a backend restart. Does it keep its token and state?
usage: t_restart_idle.py BASE OUT_JSON KILL_CMD RESTART_CMD"""

import json
import subprocess
import sys
import time

from rt_lib import CONNECTED, Browser, dump, fire

base, out_path, kill_cmd, restart_cmd = sys.argv[1:5]
b = Browser(base)
p = b.page("/mt", "P")
p.evaluate("window.__tabid = 'I'")
fire(p, "__MT", "whoami", {"tab": "I"}, "who")
fire(p, "__S", "increment", {}, "inc1")
fire(p, "__S", "increment", {}, "inc2")
time.sleep(1.5)
res = {"who_before": p.inner_text("#mt_who"), "counter_before": p.inner_text("#counter")}
time.sleep(1)
subprocess.run(["bash", "-c", kill_cmd])
subprocess.Popen(["bash", "-c", restart_cmd], start_new_session=True)
T0 = time.time()
time.sleep(2)
p.wait_for_function(CONNECTED, timeout=300000)
res["reconnected_after_s"] = round(time.time() - T0, 1)
time.sleep(2)
res["counter_after_reconnect"] = p.inner_text("#counter")
fire(p, "__MT", "whoami", {"tab": "I"}, "who2")
time.sleep(1.5)
res["who_after"] = p.inner_text("#mt_who")
res["same_token"] = res["who_before"].split("|")[1] == res["who_after"].split("|")[1]
p.reload()
p.wait_for_function(CONNECTED, timeout=60000)
time.sleep(1.5)
res["counter_after_reload"] = p.inner_text("#counter")
res["unhandled"] = p.evaluate("window.__unhandled")
res["console"] = [c for c in b.clean_console() if "ERR_CONNECTION_REFUSED" not in c]
b.close()
dump(res)
open(out_path, "w").write(json.dumps(res, indent=1))
