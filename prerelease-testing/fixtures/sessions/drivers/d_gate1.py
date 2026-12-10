"""Gate-1 probe for FINDING-020: one fresh tab behind a balancer, measured the way a user experiences it.

usage: python d_gate1.py <url> [--idle N] [--reloads K] [--ignore-cert] [--tag T]
Steps: open; inc once; reload K times (moves the balancer phase); idle window of N seconds (default 8) counting
/_reflex/session POSTs, socket opens and distinct client tokens (also reported for the first 8 s when N > 8);
then 5 quick clicks (lost clicks = expected - shown); a reload (count/token kept?); navigation to /other and back;
a second tab in the same context (its count/token and its POSTs/sockets over 8 s); every console line and non-2xx.
Prints one JSON object.
"""
import collections
import json
import sys
import time

from playwright.sync_api import sync_playwright

from qa import Rec, token_of, wait_text

URL = sys.argv[1]


def opt(name, default):
    return type(default)(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else default


IDLE = opt("--idle", 8)
K = opt("--reloads", 0)
TAG = opt("--tag", "g1")
IGN = "--ignore-cert" in sys.argv
out = {"url": URL, "idle": IDLE, "reloads": K}


def counts(rec, since_req=0, since_ws=0):
    posts = [r["status"] for r in rec.requests[since_req:] if "/_reflex/session" in r["url"]]
    return {"session_posts": len(posts), "statuses": dict(collections.Counter(posts)), "ws_opened": len(rec.ws) - since_ws}


def num(s):
    try:
        return int(s)
    except Exception:  # noqa: BLE001
        return None


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=["--ignore-certificate-errors"] if IGN else [])
    ctx = b.new_context(ignore_https_errors=IGN)
    rec = Rec(ctx, TAG)
    pg = ctx.new_page()
    t0 = time.time()
    pg.goto(URL)
    out["first_count"] = wait_text(pg, "#count", None, 15)
    time.sleep(1.5)
    pg.click("#inc")
    out["after_first_inc"] = wait_text(pg, "#count", "1", 5)
    for _ in range(K):
        pg.reload()
        wait_text(pg, "#count", None, 10)
        time.sleep(0.3)
    out["count_before_idle"] = pg.inner_text("#count").strip()
    r0, w0 = len(rec.requests), len(rec.ws)
    toks, samples = [], []
    for i in range(IDLE):
        time.sleep(1)
        toks.append(token_of(pg))
        samples.append(pg.inner_text("#count").strip())
        if i == 7 and IDLE > 8:
            out["first8s"] = {**counts(rec, r0, w0), "distinct_tokens": len(set(toks))}
    out["idle_window"] = {**counts(rec, r0, w0), "distinct_tokens": len(set(toks)), "count_samples": samples[:10] + (["..."] if len(samples) > 10 else [])}
    # quick clicks
    c0 = num(pg.inner_text("#count").strip())
    for _ in range(5):
        pg.click("#inc")
        time.sleep(0.3)
    shown = wait_text(pg, "#count", str((c0 or 0) + 5), 6)
    out["clicks"] = {"before": c0, "expected": (c0 or 0) + 5, "shown": shown, "lost": ((c0 or 0) + 5 - (num(shown) or 0)) if c0 is not None else None}
    tok_before = token_of(pg)
    exp = num(shown)
    pg.reload()
    got = wait_text(pg, "#count", str(exp), 10)
    out["reload"] = {"expected": exp, "got": got, "token_same": token_of(pg) == tok_before}
    pg.click("#tolink")
    oc = wait_text(pg, "#ocount", got, 8)
    pg.click("#home")
    hc = wait_text(pg, "#count", got, 8)
    out["nav"] = {"other": oc, "home": hc}
    # second tab in the same context
    r1, w1 = len(rec.requests), len(rec.ws)
    pg2 = ctx.new_page()
    pg2.goto(URL)
    c2 = wait_text(pg2, "#count", None, 15)
    time.sleep(8)
    pg2.click("#inc")
    c2b = wait_text(pg2, "#count", str((num(c2) or 0) + 1), 5)
    out["tab2"] = {"count": c2, "after_inc": c2b, "token_differs_from_tab1": token_of(pg2) != token_of(pg),
                   "tab1_count_now": pg.inner_text("#count").strip(), **counts(rec, r1, w1)}
    out["totals"] = {**counts(rec), "seconds": round(time.time() - t0, 1)}
    out["non2xx"] = [(r["method"], r["url"].split("/", 3)[-1], r["status"]) for r in rec.requests if r["status"] >= 400][:12]
    out["console"] = dict(collections.Counter(m[:220] for m in rec.console if "Hey developer" not in m))
    print(json.dumps(out, indent=1))
    b.close()
