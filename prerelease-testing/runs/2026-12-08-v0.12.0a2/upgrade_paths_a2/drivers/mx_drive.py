"""Mixed-version backends driver (upgrade_paths_a2): 3 tabs (own contexts) through reload/inc/upload/bg rounds behind rr_proxy.

usage: python mx_drive.py <url> <out.json> <rounds> [--pidmap pid=label,...]
Per round and tab: reload, wait for #count, record (count, tok, pid of the last event's worker, ticks);
inc once, record; every 2nd round upload a file; round 2 starts the long bg task in tab T0 and reloads all tabs right after.
Checks: count never jumps to another tab's value, tokens never shared between tabs, expected-vs-seen per tab.
"""

import json
import os
import sys
import time

from qa import Rec, launch, sync_playwright

URL, OUT, ROUNDS = sys.argv[1], sys.argv[2], int(sys.argv[3])
PIDMAP = {}
if "--pidmap" in sys.argv:
    PIDMAP = dict(x.split("=") for x in sys.argv[sys.argv.index("--pidmap") + 1].split(","))
UPFILE = "/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa/a2/apps/upgrade_paths_a2/run/up.txt"
os.makedirs(os.path.dirname(UPFILE), exist_ok=True)
open(UPFILE, "w").write("y" * 2345)


def txt(pg, sel):
    try:
        return pg.inner_text(sel, timeout=800).strip()
    except Exception as e:  # noqa: BLE001
        return f"<{type(e).__name__}>"


def wait_sel(pg, sel, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        t = txt(pg, sel)
        if not t.startswith("<"):
            return t
        time.sleep(0.3)
    return None


def snap(pg):
    d = {k: txt(pg, f"#{k}") for k in ("count", "tok", "pid", "lt", "ltruns", "uploaded", "items")}
    d["tok"] = d["tok"][:12]
    d["be"] = PIDMAP.get(d["pid"], d["pid"])
    return d


RES = {"rounds": [], "problems": []}
with sync_playwright() as p:
    b = launch(p)
    ctxs = [b.new_context() for _ in range(3)]
    recs = [Rec(c, f"T{i}") for i, c in enumerate(ctxs)]
    pages = [c.new_page() for c in ctxs]
    for pg in pages:
        pg.goto(URL)
        wait_sel(pg, "#count")
    time.sleep(2)
    model = [0, 0, 0]  # expected count if state survived
    for r in range(ROUNDS):
        rr = {"round": r, "tabs": []}
        for i, pg in enumerate(pages):
            t = {"tab": i}
            if r > 0:
                pg.reload()
                wait_sel(pg, "#count")
                time.sleep(1.5)
            t["after_reload"] = snap(pg)
            pg.click("#inc")
            time.sleep(1.2)
            t["after_inc"] = snap(pg)
            try:
                c_before, c_after = int(t["after_reload"]["count"]), int(t["after_inc"]["count"])
            except ValueError:
                c_before = c_after = None
            if c_before is not None and c_before not in (0, model[i]):
                RES["problems"].append(f"r{r} T{i}: count after reload {c_before}, expected {model[i]} or 0 (foreign value?)")
            if c_before is not None and c_before == 0 and model[i]:
                t["reset"] = True
            if c_after is None or c_before is None or c_after != c_before + 1:
                RES["problems"].append(f"r{r} T{i}: inc lost/odd: {c_before} -> {c_after} (be {t['after_inc']['be']})")
            model[i] = c_after if c_after is not None else model[i]
            if r % 2 == 1:
                try:
                    pg.set_input_files("#up1 input[type=file]", UPFILE)
                    time.sleep(0.3)
                    pg.click("#send")
                    time.sleep(2)
                    t["upload"] = txt(pg, "#uploaded")
                    if t["upload"] != "up.txt:2345":
                        RES["problems"].append(f"r{r} T{i}: upload shows {t['upload']!r}")
                except Exception as e:  # noqa: BLE001
                    t["upload"] = f"ERR {e}"
            rr["tabs"].append(t)
        if r == 1:
            pages[0].click("#long")
            time.sleep(3)
            rr["bg_started"] = snap(pages[0])
        toks = [x["after_inc"]["tok"] for x in rr["tabs"]]
        if len(set(toks)) != len(toks):
            RES["problems"].append(f"r{r}: shared token between tabs {toks}")
        RES["rounds"].append(rr)
        print(json.dumps(rr), flush=True)
    time.sleep(5)
    RES["final"] = [snap(pg) for pg in pages]
    RES["console"] = [[c for c in rec.console if "ERR_CONNECTION_REFUSED" not in c] for rec in recs]
    RES["bad_requests"] = [[f"{x['method']} {x['url']} {x['status']}" for x in rec.requests if x["status"] >= 400] for rec in recs]
    RES["session_posts"] = [[x["status"] for x in rec.requests if "/_reflex/session" in x["url"]] for rec in recs]
    RES["ws_opened"] = [len(rec.ws) for rec in recs]
    RES["failed"] = [rec.failed[-10:] for rec in recs]
    b.close()
with open(OUT, "w") as f:
    json.dump(RES, f, indent=1, default=str)
print("PROBLEMS", json.dumps(RES["problems"], indent=1))
print("FINAL", RES["final"], "ws", RES["ws_opened"], "posts", RES["session_posts"])
