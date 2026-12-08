"""Open one fresh tab, stay idle for N seconds, count /_reflex/session POSTs, socket opens, frames, and console lines.
usage: python d_storm.py <url> [seconds] [--ignore-cert] [--frames] [--reloads K]
With --reloads K: inc once, then reload K times before the idle window; counts cover the idle window only."""
import collections
import json
import sys
import time

from playwright.sync_api import sync_playwright

from qa import Rec, token_of, wait_text

URL = sys.argv[1]
N = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 10
IGN = "--ignore-cert" in sys.argv
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=["--ignore-certificate-errors"] if IGN else [])
    ctx = b.new_context(ignore_https_errors=IGN)
    rec = Rec(ctx, "storm")
    pg = ctx.new_page()
    t0 = time.time()
    pg.goto(URL)
    wait_text(pg, "#count", None, 15)
    K = int(sys.argv[sys.argv.index("--reloads") + 1]) if "--reloads" in sys.argv else 0
    if K:
        time.sleep(1.5)
        pg.click("#inc")
        time.sleep(0.5)
        for _ in range(K):
            pg.reload()
            wait_text(pg, "#count", None, 10)
            time.sleep(0.3)
        rec.requests.clear(); rec.ws.clear(); rec.console.clear()
    toks = set()
    counts = []
    for i in range(N):
        time.sleep(1)
        toks.add(token_of(pg))
        counts.append(pg.inner_text("#count").strip())
    pg.click("#inc")
    time.sleep(1)
    after_inc = pg.inner_text("#count").strip()
    posts = [r["status"] for r in rec.requests if "/_reflex/session" in r["url"]]
    print(json.dumps({
        "seconds": N, "session_posts": len(posts), "statuses": dict(collections.Counter(posts)),
        "ws_opened": len(rec.ws), "distinct_tokens_seen": len(toks), "count_samples": counts, "after_inc": after_inc,
        "recv_event_names": dict(collections.Counter(f.split('"')[1] if '"' in f else f[:6] for w in rec.ws for f in w["recv"])),
        "console": dict(collections.Counter(m[:160] for m in rec.console)),
    }, indent=1))
    if "--frames" in sys.argv:
        for w in rec.ws[:2]:
            print("WS", w["url"])
            for f in w["recv"][:12]:
                print("  recv", f[:300])
            for f in w["sent"][:8]:
                print("  sent", f[:300])
    b.close()
