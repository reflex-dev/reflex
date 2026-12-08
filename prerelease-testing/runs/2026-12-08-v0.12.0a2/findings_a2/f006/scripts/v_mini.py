"""Verifier: minimal #7870 repro on /mini (one button per snippet; the callback appends 'key=value' to Mini.out)."""

import json
import sys
import time

from qa_lib import Session

url = sys.argv[1]
s = Session(url)
p = s.page
p.goto(url + "/mini")
p.wait_for_selector("#mini_ready", timeout=60000)
time.sleep(3)
out = {}
noise = ("Hey developer", "vite", "DevTools")
for k in ["env", "cookies", "io", "useeffect", "event_name", "event_what", "token", "env_nocb", "cookies_nocb"]:
    n0 = len(s.console)
    before = p.locator(".mini_out").count()
    p.click("#mini_" + k)
    time.sleep(1.5)
    after = p.locator(".mini_out").all_inner_texts()
    out[k] = {
        "callback_result": after[before:] if len(after) > before else "NO CALLBACK RESULT",
        "console": [c.split("\n")[0] for c in s.console[n0:] if not any(x in c for x in noise)],
    }
print(json.dumps(out, indent=1))
print("unhandled:", s.unhandled())
s.close()
